"""Held HA WebRTC subscriptions. Media travels directly from HA to the viewer."""
import json
import threading
import time
import uuid
from dataclasses import dataclass, field

from websockets.sync.client import connect
from services import ha_api

MAX_SESSIONS = 8
ANSWER_SECONDS = 8
CANDIDATE_FOLD_SECONDS = 1.5
KEEP_SECONDS = 30
_clock = time.monotonic
_lock = threading.RLock()
_sessions = {}


class TooMany(Exception):
    pass


class NoAnswer(Exception):
    pass


class CameraError(Exception):
    pass


class UnknownSession(Exception):
    pass


def client_config(entity_id):
    try:
        capabilities = ha_api.ws_command('camera/capabilities', entity_id=entity_id, timeout=4)
        if not isinstance(capabilities, dict):
            return {'ice_servers': [], 'stream_types': []}
        stream_types = capabilities.get('frontend_stream_types', [])
        if 'web_rtc' not in stream_types:
            return {'ice_servers': [], 'stream_types': stream_types}
        config = ha_api.ws_command('camera/webrtc/get_client_config', entity_id=entity_id, timeout=4)
        config = config if isinstance(config, dict) else {}
        return {'ice_servers': (config.get('configuration') or {}).get('iceServers') or config.get('ice_servers', []),
                'stream_types': stream_types}
    except Exception:
        return {'ice_servers': [], 'stream_types': []}


def _fold(answer, candidates):
    sections = []
    header = []
    for line in answer.replace('\r\n', '\n').splitlines():
        if line.startswith('m='):
            sections.append([])
        (sections[-1] if sections else header).append(line)
    for candidate in candidates:
        data = candidate if isinstance(candidate, dict) else {'candidate': candidate}
        value = data.get('candidate')
        if not isinstance(value, str) or not value.strip() or '\n' in value or '\r' in value:
            continue
        index = data.get('sdpMLineIndex', 0)
        index = 0 if index is None else index
        if not isinstance(index, int) or not 0 <= index < len(sections):
            continue
        line = value if value.startswith('a=') else 'a=' + value
        if line.startswith('a=candidate:') and line not in sections[index]:
            sections[index].append(line)
    for section in sections:
        if 'a=end-of-candidates' in section:
            section.remove('a=end-of-candidates')
        section.append('a=end-of-candidates')
    return '\r\n'.join(header + [line for section in sections for line in section]) + '\r\n'


@dataclass
class _Session:
    entity_id: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    kept: float = field(default_factory=lambda: _clock())
    socket: object = None
    closed: bool = False
    ready: threading.Event = field(default_factory=threading.Event)
    answer: str = None
    error: Exception = None


def _detach(session):
    # Caller holds the registry lock; socket I/O must happen after releasing it.
    session.closed = True
    _sessions.pop(session.id, None)
    socket = session.socket
    session.socket = None
    return socket


def _close_socket(socket):
    if socket is not None:
        try:
            socket.close()
        except Exception:
            pass


def _dispose(session):
    with _lock:
        socket = _detach(session)
    _close_socket(socket)


def _reap():
    with _lock:
        expired = [s for s in _sessions.values() if _clock() - s.kept >= KEEP_SECONDS]
        sockets = [_detach(session) for session in expired]
    for socket in sockets:
        _close_socket(socket)


def _run(session, offer):
    deadline = time.monotonic() + ANSWER_SECONDS
    try:
        url, token = ha_api._ws_url_and_token()
        if not url:
            raise CameraError('Camera unavailable')
        socket = connect(url, open_timeout=ANSWER_SECONDS, close_timeout=1, max_size=None)
        with _lock:
            closed = session.closed
            if not closed:
                session.socket = socket
        if closed:
            _close_socket(socket)
            return

        def receive(until):
            remaining = until - time.monotonic()
            if remaining <= 0:
                raise NoAnswer('Camera did not answer')
            return json.loads(socket.recv(timeout=remaining))

        for _ in range(3):
            message = receive(deadline)
            if message.get('type') == 'auth_required':
                socket.send(json.dumps({'type': 'auth', 'access_token': token}))
            elif message.get('type') == 'auth_ok':
                break
            elif message.get('type') == 'auth_invalid':
                raise CameraError('Camera unavailable')
        else:
            raise CameraError('Camera unavailable')
        socket.send(json.dumps({'id': 1, 'type': 'camera/webrtc/offer',
                                'entity_id': session.entity_id, 'offer': offer}))
        answer, candidates, fold_until = None, [], None
        while not session.closed:
            until = fold_until if answer is not None else deadline
            try:
                message = receive(until)
            except (TimeoutError, NoAnswer):
                if answer is None:
                    raise NoAnswer('Camera did not answer') from None
                break
            if message.get('type') == 'result' and message.get('success') is False:
                raise CameraError('Camera unavailable')
            event = message.get('event') or {}
            kind = event.get('type')
            if kind == 'error':
                raise CameraError('Camera unavailable')
            if kind == 'answer' and answer is None:
                answer = event.get('answer')
                if not isinstance(answer, str) or not answer:
                    raise CameraError('Camera unavailable')
                fold_until = time.monotonic() + CANDIDATE_FOLD_SECONDS
            elif kind == 'candidate':
                candidate = event.get('candidate')
                if isinstance(candidate, str):
                    candidate = {'candidate': candidate, 'sdpMLineIndex': event.get('sdpMLineIndex')}
                candidates.append(candidate)
        if session.closed:
            return
        session.answer = _fold(answer, candidates)
        session.ready.set()
        # This socket thread also reaps expired registry entries. There is no
        # heartbeat/reaper thread per viewer, and idle sessions expire on time.
        while not session.closed:
            _reap()
            if session.closed:
                break
            try:
                socket.recv(timeout=.25)
            except TimeoutError:
                pass
    except Exception as error:
        session.error = error if isinstance(error, (NoAnswer, CameraError)) else CameraError('Camera unavailable')
    finally:
        _dispose(session)
        session.ready.set()


def open_session(entity_id, offer_sdp):
    _reap()
    with _lock:
        if len(_sessions) >= MAX_SESSIONS:
            raise TooMany()
        session = _Session(entity_id)
        _sessions[session.id] = session
    threading.Thread(target=_run, args=(session, offer_sdp), daemon=True, name='camera-webrtc').start()
    if not session.ready.wait(ANSWER_SECONDS + CANDIDATE_FOLD_SECONDS + .5):
        _dispose(session)
        raise NoAnswer('Camera did not answer')
    if session.error:
        raise session.error
    with _lock:
        if session.closed or not session.answer:
            raise CameraError('Camera unavailable')
        session.kept = _clock()
        return {'session': session.id, 'answer': session.answer}


def keep(entity_id, session):
    _reap()
    with _lock:
        entry = _sessions.get(session)
        if entry is None or entry.entity_id != entity_id:
            raise UnknownSession()
        entry.kept = _clock()


def close(entity_id, session):
    _reap()
    with _lock:
        entry = _sessions.get(session)
        if entry is None or entry.entity_id != entity_id:
            raise UnknownSession()
    _dispose(entry)
