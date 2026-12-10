"""Phone playback telemetry validates input without logging reply text."""
import unittest
import uuid
from unittest.mock import patch

from harness import check  # isolate storage in TEMP
from fastapi.testclient import TestClient
import main
from services import app_voice, auth, storage


class SpeechResultTests(unittest.TestCase):
    def setUp(self):
        for table in (storage.members_table, storage.member_tokens_table,
                      storage.chat_channels_table, storage.chat_messages_table):
            table.truncate()
        app_voice._turns.clear()
        self.actor = {'id': 'speech-parent', 'name': 'Test parent', 'role': 'parent'}
        storage.add_member(self.actor)
        self.token = storage.create_member_token(self.actor['id'])
        self.turn = app_voice.begin(self.actor, self.token, uuid.uuid4().hex)
        self.turn.stopped = True  # telemetry is accepted after playback/session ends
        self.client = TestClient(main.app)
        stub = patch.object(auth, 'enforcing', return_value=True)
        stub.start()
        self.addCleanup(stub.stop)

    def post(self, body, token=None):
        return self.client.post(f'/api/app-voice/{self.turn.id}/speech-result', json=body,
                                headers={'X-Member-Token': token or self.token})

    def test_valid_and_log_contains_only_fixed_fields(self):
        for body in ({'outcome': 'played', 'path': 'element', 'error': None, 'first_audio_ms': 123},
                     {'outcome': 'played', 'path': 'context', 'error': None, 'first_audio_ms': 0},
                     {'outcome': 'failed', 'path': None, 'error': 'NotAllowedError', 'first_audio_ms': None},
                     {'outcome': 'failed', 'path': None, 'error': 'NotAllowedError',
                      'fallback_error': 'EncodingError', 'first_audio_ms': None},
                     {'outcome': 'failed', 'path': None, 'error': 'SpeechUnavailable',
                      'fallback_error': None, 'first_audio_ms': None}):
            with self.subTest(body=body), patch.object(main.logger, 'info') as log:
                response = self.post(body)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {'status': 'ok'})
                log.assert_called_once_with('phone speech %s path=%s error=%s fallback_error=%s first_audio_ms=%s',
                    body['outcome'], body['path'], body['error'], body.get('fallback_error'), body['first_audio_ms'])

    def test_rejects_invalid_and_arbitrary_text_without_logging(self):
        good = {'outcome': 'played', 'path': 'element', 'error': None, 'first_audio_ms': 123}
        bad = [{}, [], None, dict(good, reply='do not log this')]
        for key, values in (('outcome', ['other', None]), ('path', ['speaker', 1]),
                            ('error', ['Error with reply text', 'A' * 41, 'Error\n', 3]),
                            ('fallback_error', ['Error with reply text', 'A' * 41, 'Error\n', 3, True, {}]),
                            ('first_audio_ms', [-1, True, 1.5, '1'])):
            bad.extend(dict(good, **{key: value}) for value in values)
        for body in bad:
            with self.subTest(body=body), patch.object(main.logger, 'info') as log:
                self.assertEqual(self.post(body).status_code, 400)
                log.assert_not_called()

    def test_personal_session_ownership(self):
        storage.add_member({'id': 'other-parent', 'name': 'Other parent', 'role': 'parent'})
        other = storage.create_member_token('other-parent')
        body = {'outcome': 'failed', 'path': None, 'error': 'Error', 'first_audio_ms': None}
        self.assertEqual(self.post(body, other).status_code, 403)
        self.assertIn(self.post(body, 'invalid').status_code, (401, 403))
        house = storage.create_member_token(self.actor['id'], house_session=True)
        self.assertEqual(self.post(body, house).status_code, 403)


class SpeechDecisionTests(unittest.TestCase):
    def test_shared_decision_preserves_phone_policy_without_storage_writes(self):
        cases = [
            ({'tools': ['get_weather']}, {'status': 'success'}, 'Screen answer.', True),
            ({'tools': ['get_weather']}, {'status': 'success', 'spoken': 'Spoken answer.'}, 'Spoken answer.', True),
            ({'tools': ['get_weather'], 'private': True}, {'status': 'error'}, app_voice.PRIVATE_LINE, False),
            ({'tools': ['get_weather']}, {'status': 'error'}, app_voice.FAILED_LINE, False),
            ({'tools': ['get_weather'], 'speech_safe': False}, {'status': 'success'}, "That's on your screen.", False),
            ({'tools': ['open_on_phone'], 'directions_ready': True},
             {'status': 'success', 'spoken': 'Never read the address.'}, 'Directions are ready on your phone.', True),
            ({}, {'status': 'success'}, app_voice.PRIVATE_LINE, False),
            ({'had_safe_history': True}, {'status': 'success'}, 'Screen answer.', True),
            ({'credential': True, 'speech_safe': False}, {}, 'Use the PIN control on your screen.', False),
        ]
        with patch.object(storage, 'update_phone_message_speech', side_effect=AssertionError('history write')):
            for fields, result, expected, eligible in cases:
                with self.subTest(fields=fields, result=result):
                    turn = app_voice.Turn('dry-test', {'id': 'test'}, '', {}, **fields)
                    self.assertEqual(app_voice.decide_speech(turn, 'Screen answer.', result), (expected, eligible))


if __name__ == '__main__':
    unittest.main()
