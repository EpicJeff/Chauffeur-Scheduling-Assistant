"""Live phone replies stay in history without notifying the waiting member."""
import os
import tempfile
import unittest
import uuid
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_voice_quiet_')
from harness import check  # noqa: F401 (isolates storage and imports the app)
from services import app_voice, agent_router, family_digest, ha_api, storage
from services.agent_tools_v2 import _post_chat_message
import main


class VoiceReplyQuietTests(unittest.TestCase):
    def setUp(self):
        for table in (storage.members_table, storage.member_tokens_table,
                      storage.chat_channels_table, storage.chat_messages_table,
                      storage.channel_reads_table, storage.app_state_table):
            table.truncate()
        app_voice._turns.clear()
        self.addCleanup(app_voice._turns.clear)
        storage.add_member({
            'id': 'asker', 'name': 'Vela', 'role': 'parent',
            'notify_service': 'notify.phone_vela', 'notify_lanes': 'all'})
        self.member = storage.get_member('asker')
        storage.add_member({'id': 'other', 'name': 'Bex', 'role': 'adult',
                            'notify_service': 'notify.phone_bex', 'notify_lanes': 'all'})
        self.token = storage.create_member_token('asker')
        self.argyle = storage.ensure_argyle_member()
        self.channel = storage.get_or_create_dm('asker', 'argyle')
        self.patch(storage, 'get_settings', return_value={
            'auth_enforce': False, 'calendar_ids': [], 'ha_base_url': ''})
        # Posts still store real messages, but queued fan-out is exercised
        # synchronously below so no background work escapes the test patches.
        self.patch(main, '_push_message_event')
        self.patch(main.threading, 'Thread')
        self.patch(main, '_public_origin', return_value='')
        self.quiet = self.patch(family_digest, 'in_member_quiet_hours', return_value=False)
        self.push = self.patch(main, 'send_push_to_member')
        self.ha = self.patch(ha_api, 'call_service')

    def patch(self, target, name, **kwargs):
        mocker = patch.object(target, name, **kwargs)
        result = mocker.start()
        self.addCleanup(mocker.stop)
        return result

    def turn(self, text='Calendar please'):
        turn = app_voice.begin(self.member, self.token, uuid.uuid4().hex)
        turn.text(text)
        return turn

    def run_reply(self, *, stop=False, check_error=False):
        turn = self.turn()

        def process(*args, **kwargs):
            self.assertIs(app_voice.current.get(), turn)
            if stop:
                turn.stopped = True
            if check_error:
                turn.check = lambda: (_ for _ in ()).throw(RuntimeError('check unavailable'))
            return {'status': 'success', 'message': 'ok'}

        with patch.object(agent_router, 'process_agent_request', side_effect=process) as worker:
            app_voice.run(turn, main._run_argyle_mention)
        worker.assert_called_once()
        messages = storage.get_channel_messages(self.channel['id'])
        self.assertEqual(len(messages), 2)
        reply = messages[-1]
        self.assertEqual(reply['sender_member_id'], 'argyle')
        self.assertEqual(reply['body'], 'ok')
        return reply

    def fanout(self, reply, channel=None):
        main._fanout_message_notifications(channel or self.channel, reply)

    def assert_read(self, reply):
        reads = [r for r in storage.channel_reads_table.all()
                 if r['channel_id'] == reply['channel_id'] and r['member_id'] == 'asker']
        self.assertEqual(len(reads), 1)
        self.assertGreaterEqual(reads[0]['last_read_ts'], reply['ts'])
        self.assertEqual(storage.get_unread_counts('asker')[reply['channel_id']], 0)

    def assert_asker_notified(self):
        self.assertEqual([c.args[0] for c in self.push.call_args_list], ['asker'])
        self.assertEqual([c.args[:2] for c in self.ha.call_args_list],
                         [('notify', 'phone_vela')])

    def test_live_voice_reply_is_stored_quiet_and_read(self):
        reply = self.run_reply()
        self.assertEqual(reply.get('shown_live_to'), 'asker')
        self.fanout(reply)
        self.push.assert_not_called()
        self.ha.assert_not_called()
        self.assert_read(reply)

    def test_stopped_voice_reply_still_notifies(self):
        reply = self.run_reply(stop=True)
        self.assertNotIn('shown_live_to', reply)
        self.fanout(reply)
        self.assert_asker_notified()

    def test_failed_live_check_still_posts_and_notifies(self):
        reply = self.run_reply(check_error=True)
        self.assertNotIn('shown_live_to', reply)
        self.fanout(reply)
        self.assert_asker_notified()

    def test_typed_dm_reply_still_notifies(self):
        request = _post_chat_message(self.channel, self.member, 'Calendar please')
        with patch.object(agent_router, 'process_agent_request', return_value={
                'status': 'success', 'message': 'ok'}):
            main._run_argyle_mention(self.channel, self.member, request['body'], request['id'])
        reply = storage.get_channel_messages(self.channel['id'])[-1]
        self.assertNotIn('shown_live_to', reply)
        self.fanout(reply)
        self.assert_asker_notified()

    def group_reply(self):
        channel = {'id': 'group', 'kind': 'group', 'title': 'Test group',
                   'member_ids': ['asker', 'other', 'argyle']}
        storage.chat_channels_table.insert(channel)
        reply = _post_chat_message(channel, self.argyle, 'ok', shown_live_to='asker')
        return channel, reply

    def test_group_reply_only_quiets_the_marked_member(self):
        channel, reply = self.group_reply()
        self.assertEqual(storage.get_chat_message(reply['id'])['shown_live_to'], 'asker')
        # The queued envelope is stale; the stored mark governs fan-out.
        envelope = dict(reply, shown_live_to='other')
        self.fanout(envelope, channel)
        self.assertEqual([c.args[0] for c in self.push.call_args_list], ['other'])
        self.assertEqual([c.args[:2] for c in self.ha.call_args_list],
                         [('notify', 'phone_bex')])
        self.assert_read(reply)

    def test_read_failure_does_not_stop_other_recipients(self):
        channel, reply = self.group_reply()
        with patch.object(storage, 'set_last_read', side_effect=RuntimeError('read failed')) as read:
            self.fanout(reply, channel)
        read.assert_called_once_with(channel['id'], 'asker', reply['ts'], forward_only=True)
        self.assertEqual([c.args[0] for c in self.push.call_args_list], ['other'])
        self.assertEqual([c.args[1] for c in self.ha.call_args_list], ['phone_bex'])

    def test_live_reply_is_read_before_fanout(self):
        reply = self.run_reply()
        self.assert_read(reply)

    def test_late_fanout_never_rewinds_the_read_cursor(self):
        reply = self.run_reply()
        storage.set_last_read(self.channel['id'], 'asker', reply['ts'] + 5)
        self.fanout(reply)
        row = [r for r in storage.channel_reads_table.all() if r['member_id'] == 'asker'][0]
        self.assertEqual(row['last_read_ts'], reply['ts'] + 5)

    def test_live_reply_is_read_even_during_quiet_hours(self):
        reply = self.run_reply()
        self.quiet.return_value = True
        self.fanout(reply)
        self.push.assert_not_called()
        self.ha.assert_not_called()
        self.assert_read(reply)

    def test_unmarked_recipient_still_obeys_quiet_hours(self):
        channel, reply = self.group_reply()
        self.quiet.return_value = True
        self.fanout(reply, channel)
        self.push.assert_not_called()
        self.ha.assert_not_called()
        self.assert_read(reply)

    def test_unmarked_recipient_still_checks_message_currency(self):
        channel, reply = self.group_reply()
        with patch.object(main, '_notification_message_current', return_value=False) as current:
            self.fanout(reply, channel)
        current.assert_called_once()
        self.push.assert_not_called()
        self.ha.assert_not_called()

    def test_withheld_credential_reply_is_quiet_and_read(self):
        turn = self.turn('My PIN is 4321')
        with patch.object(main, '_run_argyle_mention') as worker:
            app_voice.run(turn, worker)
        worker.assert_not_called()
        messages = storage.get_channel_messages(self.channel['id'])
        self.assertEqual(len(messages), 1)
        reply = messages[0]
        self.assertEqual(reply.get('shown_live_to'), 'asker')
        self.fanout(reply)
        self.push.assert_not_called()
        self.ha.assert_not_called()
        self.assert_read(reply)


if __name__ == '__main__':
    unittest.main(verbosity=2)
