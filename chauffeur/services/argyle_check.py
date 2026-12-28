"""A personal Argyle DM turn with household actions disabled, and no post."""
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
import time
import uuid

active = ContextVar('argyle_check', default=None)

from services import agent_tools_v2, missions


# These three deliberately have no mission registry entry (REGISTRY_EXCEPTIONS).
# Keep that invariant: they run through the DM's existing chat dispatch instead.
CHAT_TOOLS = frozenset({'open_on_phone', 'show_card', 'compose_card'})
CHECK_TOOLS = (missions.READ_TOOLS | CHAT_TOOLS | {
    'get_weather', 'get_drive_digest', 'get_eating_plan', 'get_week_dinners',
    'get_household_status', 'get_tonights_plate', 'fun', 'look',
}) & (agent_tools_v2.TOOL_HANDLERS.keys() | CHAT_TOOLS)


def allows_tool(name, args):
    if name == 'look':
        return isinstance(args, dict) and args.get('action', 'show') == 'show'
    return name in CHECK_TOOLS and (name != 'fun' or (
        isinstance(args, dict) and args.get('action', 'ideas') in ('ideas', 'list')))


@dataclass
class Recorder:
    tools: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    app_state: dict = field(default_factory=dict)
    default_list: dict | None = None

    def record(self, name, args, ran, result):
        status = (result.get('status') or ('error' if result.get('error') else 'ok')) \
            if isinstance(result, dict) else 'error'
        self.tools.append({'name': name, 'args': deepcopy(args), 'ran': ran, 'status': status})

    def skip(self, name, args):
        self.skipped.append({'name': name, 'args': deepcopy(args)})
        result = {'status': 'error',
                  'message': f'The check skipped {name}. It was not tried and did not fail.'}
        self.record(name, args, False, result)
        return result


def run_check(ask: str, actor: dict, voice=False) -> dict:
    from services import storage, app_voice, app_voice_audio
    from services.agent_router import process_agent_request
    from main import _argyle_dm_arguments, _argyle_query, _argyle_reply

    started = time.monotonic()
    recorder = Recorder()
    token = active.set(recorder)
    phone_token = None
    turn = None
    error = None
    try:
        # Match get_or_create_dm's key without ensuring Argyle, creating a DM,
        # or listing channels (that read archives old event threads).
        key = ':'.join(sorted([actor['id'], storage.ARGYLE_MEMBER_ID]))
        with storage.db_lock:
            rows = storage.chat_channels_table.search(storage.Query().dm_key == key)
        channel = dict(rows[0]) if rows else None
        if voice:
            class CheckTurn(app_voice.Turn):
                def check(self):
                    # A dry check owns no live turn/channel and posts nothing.
                    pass
            turn = CheckTurn(id='check-' + str(uuid.uuid4()), member=actor, token='',
                             channel=channel or {'id': 'check-dm', 'kind': 'dm',
                                 'member_ids': [actor['id'], storage.ARGYLE_MEMBER_ID]},
                             transcript=ask, stage='running', deadline=time.monotonic() + app_voice.RESPONSE_TIMEOUT,
                             had_safe_history=False)
            phone_token = app_voice.current.set(turn)
        # proven is False in checks; it only feeds house/music, which checks skip.
        result = process_agent_request(_argyle_query(ask), **_argyle_dm_arguments(
            channel, actor, personal_dm=True, history=[])) or {}
        if result.get('status') == 'error' or result.get('error'):
            error = 'Agent could not complete this request.'
        body, card = _argyle_reply(result, personal_dm=True)
    except Exception:
        # The same exception fallback as the DM worker. Do not expose internal
        # exception text, which can contain household data or provider details.
        body, card = _argyle_reply({}, personal_dm=True, failed=True)
        result = {}
        error = 'Agent request failed.'
    finally:
        if phone_token is not None:
            app_voice.current.reset(phone_token)
        active.reset(token)
    output = {
        'reply': {'body': body, 'card': card, 'device_action': result.get('device_action'),
                  'sender_member_id': 'argyle', 'id': 'check-' + str(uuid.uuid4())},
        'tools': recorder.tools, 'skipped': recorder.skipped,
        'elapsed_ms': max(0, int((time.monotonic() - started) * 1000)),
        **({'error': error} if error else {}),
    }
    if voice and turn is not None:
        speech, eligible = app_voice.decide_speech(turn, result.get('message') or app_voice.EMPTY_REPLY, result)
        output['voice'] = {'speech': speech, 'eligible': eligible}
        try:
            audio, kind = app_voice_audio.speak(speech)
            output['voice'].update(audio_type=kind, audio_bytes=len(audio))
        except ValueError:
            output['voice']['audio_error'] = 'Speech unavailable'
        except Exception:
            output['voice']['audio_error'] = 'Speech failed'
    return output
