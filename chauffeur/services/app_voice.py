"""Personal phone turns: typed authority, conservative audible output, no biometrics."""
from contextvars import ContextVar
from dataclasses import dataclass, field
import re
import threading
import time

from services import storage

current = ContextVar('chauffeur_phone_voice', default=None)
_lock = threading.RLock()
_turns = {}
DISPLAY_ONLY = 'I put that on your screen.'
# Six seconds is a latency target, not a cutoff for a two-round tool lookup.
# Reserve room for lite siblings when a provider stalls, without slow escalation.
MODEL_ATTEMPT_TIMEOUT = 10
RESPONSE_TIMEOUT = 30


class Stopped(Exception):
    pass


def personal(headers):
    from tinydb import Query
    from services import scope
    token = headers.get('x-member-token', '')
    member = storage.get_member_by_token(token)
    row = storage.member_tokens_table.get(Query().token == token) if token else None
    if not member or member.get('system') or not row or row.get('house_session'):
        raise PermissionError('Sign in on your personal device to talk to Argyle.')
    if not scope.can_see(member, 'chat.agent'):
        raise PermissionError('Argyle chat is not available to this account.')
    return member, token


def _credential(text):
    from services.voice_identity import normalize_pin
    digits = normalize_pin(text)
    return bool(digits and 4 <= len(digits) <= 8) or bool(
        re.search(r"\b(?:my\s+)?(?:pin|password|passcode)\s+(?:is|=)|\b(?:my\s+)?pin\b", text, re.I))


@dataclass
class Turn:
    id: str
    member: dict
    token: str = field(repr=False)
    channel: dict
    context: dict | None = None
    expires: float = field(default_factory=lambda: time.monotonic() + 600)
    stopped: bool = False
    stage: str = 'capture'
    transcript: str = ''
    credential: bool = False
    speech_safe: bool = True
    tools: list = field(default_factory=list)
    response: dict | None = None
    deadline: float = 0
    had_safe_history: bool = False
    message_id: str | None = None

    def check(self):
        from services import scope
        member = storage.get_member_by_token(self.token)
        if self.stopped or self.expires <= time.monotonic() or not member \
                or member.get('id') != self.member['id'] or member.get('role') != self.member.get('role') \
                or not scope.can_see(member, 'chat.agent'):
            raise Stopped('This voice turn ended. Tap to start again.')
        channel = storage.get_channel(self.channel['id'])
        if not channel or channel.get('archived') or set(channel.get('member_ids', [])) != {self.member['id'], 'argyle'}:
            raise Stopped('This conversation is no longer available.')

    def remaining(self):
        self.check()
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise Stopped('The voice response took too long. Try again or use text.')
        return remaining

    def before_tool(self, name, args):
        self.check()  # immediately before dispatch; not only before the model call
        from services.voice_tools import TOOLS, row_checks_before
        self.tools.append(name)
        if name in ('show_card', 'compose_card'):
            return  # Echoes the line; an earlier unsafe tool still keeps speech off.
        if name not in TOOLS or name == 'prepare_voice_approval':
            self.speech_safe = False
        elif not row_checks_before(name, args, self.member):
            self.speech_safe = False

    def tool_result(self, result):
        if not isinstance(result, dict) or result.get('error') or result.get('status') not in ('success', 'ok'):
            self.speech_safe = False
        from services.voice_tools import row_checks_after
        # Digest row gating is satellite-only; retain the phone's existing policy.
        if self.tools and not row_checks_after(self.tools[-1], result, check_drive_digest=False):
            self.speech_safe = False

    def audible(self, result):
        return self.speech_safe and (bool(self.tools) or self.had_safe_history) \
            and not result.get('error') and result.get('status') == 'success'

    def text(self, text):
        self.check()
        with _lock:
            if self.stage != 'capture':
                raise ValueError('This voice turn already has a transcript.')
            if not isinstance(text, str) or not text.strip() or len(text) > 4000:
                raise ValueError('No usable speech was recognized. Try again.')
            self.credential = _credential(text)
            self.transcript = '[Credential withheld]' if self.credential else text.strip()
            self.stage = 'ready'
        return {'transcript': self.transcript, 'credential': self.credential}


def begin(member, token, request_id, channel_id=None, *, context=None):
    if not isinstance(request_id, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{16,80}', request_id):
        raise ValueError('A new voice request ID is required.')
    storage.ensure_argyle_member()
    channel = storage.get_channel(channel_id) if channel_id else storage.get_or_create_dm(member['id'], 'argyle')
    if not channel or channel.get('kind') != 'dm' or channel.get('archived') \
            or set(channel.get('member_ids', [])) != {member['id'], 'argyle'}:
        raise PermissionError('Use your own conversation with Argyle.')
    from services import card_talk
    context = card_talk.screen_context(
        context, member_ids={m['id'] for m in storage.get_all_members()
                             if not m.get('system') and storage.member_has_access(m)})
    from tinydb import Query
    with _lock, storage.db_lock:
        for key, row in list(_turns.items()):
            if row.expires <= time.monotonic():
                del _turns[key]
        key = (member['id'], request_id)
        if key in _turns or storage.chat_messages_table.get((Query().channel_id == channel['id']) &
                (Query().phone_request_id == request_id)):
            raise ValueError('This request was already accepted. Start a new turn.')
        if len(_turns) >= 256:
            raise ValueError('Voice is busy. Try again shortly.')
        for row in _turns.values():
            if row.member['id'] == member['id'] and row.channel['id'] == channel['id']:
                row.stopped = True
        turn = Turn(request_id, member, token, channel, context=context)
        _turns[key] = turn
    return turn


def get(member, token, request_id, *, active=True):
    with _lock:
        turn = _turns.get((member['id'], request_id))
    if not turn or turn.token != token:
        raise PermissionError('This voice turn belongs to another session or has ended.')
    if active:
        turn.check()
    return turn


def run(turn, worker):
    from services.agent_tools_v2 import _post_chat_message
    from services import triage, voice_conversation
    with _lock, storage.db_lock:
        turn.check()
        if turn.stage != 'ready':
            raise ValueError('This voice request has already run or has no transcript.')
        turn.stage = 'running'
        turn.deadline = time.monotonic() + RESPONSE_TIMEOUT
        history = [m for m in storage.get_channel_messages(turn.channel['id'], limit=5)
                   if m.get('phone_speech_safe') is True and not m.get('edited_ts')]
        # Ordinary phone turns use shared voice history. The worker can also
        # resume a pending DM clarification, withholding speech if its context
        # was typed or private. Independent shared queries remain audible.
        turn.speech_safe = not turn.credential and not triage.get_focus('channel:' + turn.channel['id'])
        turn.had_safe_history = bool(history) and turn.speech_safe
        message = None
        if not turn.credential:
            message = _post_chat_message(turn.channel, turn.member, turn.transcript, context=turn.context,
                               phone_request_id=turn.id, phone_speech_safe=False)
        turn.message_id = message['id'] if message else None
    if turn.credential:
        result = {'message': 'Use the PIN control on your screen. Your spoken credential was withheld.'}
        _post_chat_message(turn.channel, storage.ensure_argyle_member(), result['message'],
                           shown_live_to=turn.member['id'])
    else:
        token = current.set(turn)
        try:
            result = worker(turn.channel, turn.member, turn.transcript) or {}
        finally:
            current.reset(token)
    reply = result.get('message') or 'I could not finish that request. Try again or use text.'
    eligible = turn.audible(result)
    if not turn.credential:
        storage.update_phone_message_speech(turn.channel['id'], turn.id, eligible)
    speech = reply[:1200] if eligible else DISPLAY_ONLY
    if turn.credential:
        speech = 'Use the PIN control on your screen.'
    conversation_mode = storage.get_settings().get('voice_conversation_mode', True) is not False
    keep_listening = not turn.credential and (not voice_conversation.is_sign_off(turn.transcript)
                                             if conversation_mode else reply.rstrip().endswith('?'))
    turn.response = {'reply': reply, 'speech': speech, 'speech_safe': eligible,
                     'continue_conversation': bool(keep_listening),
                     'channel_id': turn.channel['id'], 'request_id': turn.id}
    turn.stage = 'complete'
    return turn.response
