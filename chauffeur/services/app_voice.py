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
PRIVATE_LINE = "That one's private, so it's on your screen."
FAILED_LINE = "That didn't go through. The details are on your screen."
EMPTY_REPLY = 'I could not finish that request. Try again or use text.'
# Six seconds is a latency target, not a cutoff for a two-round tool lookup.
# Reserve room for lite siblings when a provider stalls, without slow escalation.
MODEL_ATTEMPT_TIMEOUT = 10
RESPONSE_TIMEOUT = 30


class Stopped(Exception):
    pass


def spoken_line(reply, *, spoken=None, card=False) -> str:
    """A short, plain spoken answer, independent of screen markup and rows.

    Card/board replies are already their tool's line; their payload is never
    passed here. A model's optional spoken version takes priority over it.
    """
    def plain(text):
        if not isinstance(text, str):
            return ''
        text = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', text)
        text = re.sub(r'https?://\S+|www\.\S+', '', text, flags=re.I)
        text = re.sub(r'^\s*#+\s+', '', text, flags=re.M)
        text = text.replace('`', '')
        lines = []
        for line in text.splitlines():
            item = re.match(r'^\s*(?:[-+*]\s+|\d+[.)]\s+)(.*)', line)
            if item:
                line = item.group(1).strip()
                if line and line[-1] not in '.!?':
                    line += '.'
            lines.append(line)
        text = '\n'.join(lines)
        for _ in range(3):
            text = re.sub(r'(?<!\w)(\*\*|__|\*|_)(.*?)\1(?!\w)', r'\2', text)
        text = text.replace('*', '')
        text = re.sub(r'\s+', ' ', text).strip()
        return text if text.strip('*_`# ') else ''

    text = plain(spoken) or plain(reply)
    sentences = re.split(r'(?<=[.!?])\s+', text)
    if len(sentences) > 2 or (not card and len(text) > 240):
        text = ' '.join(sentences[:2])
    if len(text) > 300:
        prefix = text[:300]
        endings = list(re.finditer(r'[.!?](?=\s|$)', prefix))
        if endings:
            text = prefix[:endings[-1].end()]
        elif text[300].isspace():
            text = prefix
        else:
            text = prefix.rsplit(' ', 1)[0] if ' ' in prefix else ''
    return text.strip() or "That's on your screen."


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
    private: bool = False
    tools: list = field(default_factory=list)
    directions_ready: bool = False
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
        from services.voice_tools import SPEAKABLE, PRIVATE, row_checks_before
        self.tools.append(name)
        if name in ('show_card', 'compose_card', 'open_on_phone'):
            return  # Routes get a fixed line; earlier unsafe tools still veto speech.
        if name in PRIVATE or name not in SPEAKABLE or name == 'prepare_voice_approval' \
                or not row_checks_before(name, args, self.member):
            self.speech_safe = False
            self.private = True

    def tool_result(self, result):
        if not isinstance(result, dict) or result.get('error') or result.get('status') not in ('success', 'ok'):
            self.speech_safe = False
        elif self.tools and self.tools[-1] == 'open_on_phone':
            action = result.get('device_action')
            if isinstance(action, dict) and action.get('kind') == 'route':
                self.directions_ready = True
        from services.voice_tools import row_checks_after
        # Phone and house speech both check the digest's source rows.
        if self.tools and not row_checks_after(self.tools[-1], result, phone_member=self.member):
            self.speech_safe = False
            self.private = True

    def history(self, rows, *, pending=False):
        """Keep the DM rail's safe history, with replies bound to their ask.

        A fresh conversation is clean. An excluded typed/private message in
        the five-message context window still bars a context-only answer;
        an independent successful shared-tool read can speak as before.
        """
        safe = []
        ask_safe = False
        for row in rows:
            own_safe = row.get('phone_speech_safe') is True and not row.get('edited_ts')
            if row.get('sender_member_id') == self.member['id']:
                ask_safe = own_safe
                safe.append(own_safe)
            else:
                # Proactive Argyle posts do not inherit a preceding ask's
                # safety: both the reply and its ask must be flagged safe.
                safe.append(bool(ask_safe and own_safe))
        self.had_safe_history = all(safe[-5:])
        if pending:
            used = rows[-2:]
            self.had_safe_history = all(safe[-2:])
            if not self.had_safe_history:
                self.private = True
                self.speech_safe = False
            return used
        return [row for row, shared in zip(rows, safe) if shared]

    def audible(self, result):
        return self.speech_safe and not self.private and (bool(self.tools) or self.had_safe_history) \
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


def decide_speech(turn, reply, result):
    """The phone speech policy, shared with dry checks; never synthesize here."""
    if not turn.tools and not turn.had_safe_history and not turn.credential:
        turn.private = True
        turn.speech_safe = False
    eligible = turn.audible(result)
    if eligible:
        # Route labels can contain a private event's place. Keep that on screen,
        # even when the model supplies its own spoken version of the answer.
        if turn.directions_ready:
            speech = 'Directions are ready on your phone.'
        else:
            speech = spoken_line(reply, spoken=result.get('spoken'),
                                 card=bool(result.get('card')) or any(
                                     name in ('show_card', 'compose_card', 'open_on_phone') or name.startswith('board_')
                                     for name in turn.tools))
    elif turn.private:
        speech = PRIVATE_LINE
    elif result.get('error') or result.get('status') != 'success':
        speech = FAILED_LINE
    else:
        speech = "That's on your screen."
    if turn.credential:
        speech = 'Use the PIN control on your screen.'
    return speech, eligible


def run(turn, worker):
    from services.agent_tools_v2 import _post_chat_message
    from services import triage, voice_conversation
    with _lock, storage.db_lock:
        turn.check()
        if turn.stage != 'ready':
            raise ValueError('This voice request has already run or has no transcript.')
        turn.stage = 'running'
        turn.deadline = time.monotonic() + RESPONSE_TIMEOUT
        # Ordinary phone turns use shared voice history. The worker can also
        # resume a pending DM clarification, withholding speech if its context
        # was typed or private. Independent shared queries remain audible.
        turn.speech_safe = not turn.credential and not triage.get_focus('channel:' + turn.channel['id'])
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
    reply = result.get('message') or EMPTY_REPLY
    speech, eligible = decide_speech(turn, reply, result)
    if not turn.credential:
        storage.update_phone_message_speech(turn.channel['id'], turn.id, eligible)
    conversation_mode = storage.get_settings().get('voice_conversation_mode', True) is not False
    keep_listening = not turn.credential and (not voice_conversation.is_sign_off(turn.transcript)
                                             if conversation_mode else reply.rstrip().endswith('?'))
    turn.response = {'reply': reply, 'speech': speech, 'speech_safe': eligible,
                     'continue_conversation': bool(keep_listening),
                     'channel_id': turn.channel['id'], 'request_id': turn.id}
    turn.stage = 'complete'
    return turn.response
