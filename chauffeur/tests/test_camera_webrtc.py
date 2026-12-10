"""Camera relay contract against a held, fake HA websocket; plain-script runner."""
import json
import queue
import sys
import threading
import time
import traceback
from unittest.mock import call, patch

from test_twin_camera_route import Ctx, check, cr
from services import camera_webrtc as relay, auth

URL = '/api/house/camera/camera.porch/webrtc'
SDP = 'v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=mid:0\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\na=mid:1\r\n'


class Socket:
    def __init__(self, events):
        self.messages = queue.Queue()
        self.messages.put({'type': 'auth_required'})
        self.messages.put({'type': 'auth_ok'})
        for event in events:
            self.messages.put({'type': 'event', 'event': event})
        self.closed = False
        self.sent = []

    def send(self, value):
        self.sent.append(json.loads(value))

    def recv(self, timeout):
        if self.closed:
            raise RuntimeError('closed')
        try:
            return json.dumps(self.messages.get(timeout=timeout))
        except queue.Empty:
            raise TimeoutError from None

    def close(self):
        self.closed = True


class Rig:
    def __init__(self, events=None):
        self.events = events if events is not None else [{'type': 'answer', 'answer': SDP}]
        self.sockets = []

    def connect(self, *args, **kwargs):
        sock = Socket(self.events)
        self.sockets.append(sock)
        return sock

    def __enter__(self):
        self.patches = [patch.object(relay, 'connect', self.connect),
                        patch.object(relay, 'ANSWER_SECONDS', .06),
                        patch.object(relay, 'CANDIDATE_FOLD_SECONDS', .01)]
        for p in self.patches:
            p.start()
        self.ctx = Ctx().__enter__()
        return self

    def __exit__(self, *exc):
        for session in list(relay._sessions.values()):
            relay.close(session.entity_id, session.id)
        self.ctx.__exit__(*exc)
        for p in reversed(self.patches):
            p.stop()

    def call(self, method='POST', suffix='', **kwargs):
        return self.ctx.client.request(method, URL + suffix, headers=self.ctx.panel, **kwargs)

    def open(self):
        return self.call(json={'offer': 'v=0'})


def test_answer_candidates_and_delete():
    events = [{'type': 'session', 'session': 'ha-session'},
              {'type': 'candidate', 'candidate': 'candidate:audio'},
              {'type': 'answer', 'answer': SDP},
              {'type': 'candidate', 'candidate': {'candidate': 'candidate:video', 'sdpMLineIndex': 1}}]
    with Rig(events) as r:
        got = r.open()
        check(got.status_code == 200, got.text)
        answer = got.json()['answer']
        check(answer.index('a=candidate:audio') < answer.index('m=video') < answer.index('a=candidate:video'), answer)
        check(answer.count('a=end-of-candidates') == 2, answer)
        check(r.sockets[0].sent[-1]['type'] == 'camera/webrtc/offer', 'offer sent')
        sid = got.json()['session']
        check(r.call('DELETE', '/' + sid).status_code == 200, 'delete')
        check(r.sockets[0].closed, 'socket closed')
        check(r.call('DELETE', '/' + sid).status_code == 404, 'unknown')


def test_timeout_and_ha_error():
    for events, status in [([], 504), ([{'type': 'error', 'message': 'Camera offline'}], 502)]:
        with Rig(events) as r:
            got = r.open()
            check(got.status_code == status, got.text)
            check(r.sockets[0].closed, 'failed session closed')


def test_limit_keep_expiry_and_entity_binding():
    now = [100.]
    with Rig() as r, patch.object(relay, '_clock', lambda: now[0]):
        ids = [r.open().json()['session'] for _ in range(8)]
        check(r.open().status_code == 429, 'ninth refused')
        now[0] += 20
        check(r.call(suffix='/' + ids[0] + '/keep').status_code == 200, 'keep')
        other = r.ctx.client.delete(URL.replace('camera.porch', 'camera.other') + '/' + ids[0], headers=r.ctx.panel)
        check(other.status_code == 404, 'entity binding')
        now[0] += 11
        # The socket reader reaps without a new API request or a reaper thread.
        deadline = time.monotonic() + 1
        while not all(s.closed for s in r.sockets[1:]) and time.monotonic() < deadline:
            time.sleep(.01)
        check(not r.sockets[0].closed and all(s.closed for s in r.sockets[1:]), 'keep extends only its session')
        now[0] += 20
        relay._reap()
        check(r.sockets[0].closed, 'expires')
        check(r.call(suffix='/' + ids[0] + '/keep').status_code == 404, 'expired keep')


def test_client_config_success_and_failures():
    with patch.object(relay.ha_api, 'ws_command', side_effect=[{'frontend_stream_types':['web_rtc']}, {'configuration':{'iceServers':[{'urls':'stun:fake'}]}, 'getCandidatesUpfront': True}]) as command:
        check(relay.client_config('camera.porch') == {'ice_servers':[{'urls':'stun:fake'}], 'stream_types':['web_rtc']}, 'config mapping')
        check(command.call_args_list == [call('camera/capabilities', entity_id='camera.porch', timeout=4),
                                        call('camera/webrtc/get_client_config', entity_id='camera.porch', timeout=4)], 'capabilities first, bounded calls')
    with patch.object(relay.ha_api, 'ws_command', side_effect=[{'frontend_stream_types':['web_rtc']}, {'ice_servers':[{'urls':'stun:legacy'}]}]):
        check(relay.client_config('camera.porch')['ice_servers'] == [{'urls':'stun:legacy'}], 'legacy fallback')
    with patch.object(relay.ha_api, 'ws_command', return_value={'frontend_stream_types':['hls']}) as command:
        check(relay.client_config('camera.porch') == {'ice_servers':[], 'stream_types':['hls']}, 'no WebRTC')
        check(command.call_count == 1, 'unsupported cameras never ask for client config')
    with patch.object(relay.ha_api, 'ws_command', side_effect=[{'frontend_stream_types':['web_rtc']}, RuntimeError('offline')]):
        check(relay.client_config('camera.porch')['stream_types'] == [], 'capability exception degrades')


def test_answer_starts_a_fresh_keep_window():
    now = [100.]
    with patch.object(relay, '_clock', lambda: now[0]), Rig() as r:
        original = relay._fold
        def delayed_answer(*args):
            now[0] += 9
            return original(*args)
        with patch.object(relay, '_fold', delayed_answer):
            sid = r.open().json()['session']
        check(relay._sessions[sid].kept == 109., 'keep window starts when answer is handed back')
        now[0] += 29
        check(r.call(suffix='/' + sid + '/keep').status_code == 200, 'full keep window after answer')


def test_slow_socket_close_does_not_hold_registry_lock():
    closing = threading.Event()
    class SlowSocket:
        def close(self):
            closing.set()
            time.sleep(.5)
    now = 100.
    expired = relay._Session('camera.porch', kept=0, socket=SlowSocket())
    active = relay._Session('camera.other', kept=now)
    with patch.object(relay, '_clock', lambda: now):
        with relay._lock:
            relay._sessions.update({s.id: s for s in (expired, active)})
        worker = threading.Thread(target=relay._reap)
        worker.start()
        try:
            check(closing.wait(1), 'slow close started')
            start = time.monotonic()
            relay.keep(active.entity_id, active.id)
            check(time.monotonic() - start < .2, 'keep is not blocked by another socket closing')
            check(worker.is_alive(), 'keep finished while close is sleeping')
        finally:
            worker.join(2)
            relay._dispose(expired)
            relay._dispose(active)


def test_gates_validation_config_and_auth():
    with Rig() as r, patch.object(relay.ha_api, 'ws_command', return_value=None) as command:
        check(r.call('GET', '/config').json() == {'ice_servers': [], 'stream_types': []}, 'config failure degrades')
        command.reset_mock()
        rules = cr.default_rules({})
        rules['places']['panel']['other'] = 'no'
        r.ctx.extra = {'ha_control': rules}
        for method, suffix in [('GET', '/config'), ('POST', ''), ('POST', '/unknown/keep'), ('DELETE', '/unknown')]:
            got = r.call(method, suffix, **({'json': {'offer': 'v=0'}} if not suffix else {}))
            check(got.status_code == 403, got.text)
        check(not r.sockets and not command.called and not r.ctx.ha.calls, 'no HA contact on refusal')
        r.ctx.extra = {}
        for offer in ('', 'x' * 65537, 7):
            check(r.call(json={'offer': offer}).status_code == 400, 'invalid offer')
        for body in ('[]', 'null', '"offer"', '7', '{broken'):
            check(r.ctx.client.post(URL, content=body, headers={**r.ctx.panel, 'Content-Type':'application/json'}).status_code == 400, 'non-object or malformed offer is 400')
        check(not r.sockets, 'invalid JSON never opens an HA session')
        r.ctx.configured = False
        check(r.open().status_code == 404, 'no HA')
        check(r.ctx.client.post(URL.replace('camera.porch', 'light.bad'), json={'offer':'v=0'}, headers=r.ctx.panel).status_code == 400, 'bad entity first')
    for method, suffix in [('GET', '/config'), ('POST', ''), ('POST', '/{session}/keep'), ('DELETE', '/{session}')]:
        check(auth.resolve(method, '/api/house/camera/{entity_id}/webrtc' + suffix) == auth.WALL_OR_SERVICE, 'auth rule')


if __name__ == '__main__':
    tests = [v for k, v in list(globals().items()) if k.startswith('test_')]
    failed = 0
    for test in tests:
        try:
            test()
            print('ok', test.__name__)
        except Exception:
            failed += 1
            traceback.print_exc()
    sys.exit(bool(failed))
