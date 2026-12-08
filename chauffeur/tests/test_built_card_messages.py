"""Adult composition never puts built-card payloads in another audience's reads."""
import unittest
from unittest.mock import patch
from harness import check
from fastapi.testclient import TestClient
import main
from services import access, agent_router, built_cards, storage


class MessageAudienceTests(unittest.TestCase):
    def setUp(self):
        for table in (storage.members_table, storage.chat_channels_table, storage.chat_messages_table):
            table.truncate()
        self.roles = {'m_robin': 'parent', 'm_sam': 'adult', 'm_kit': 'child',
                      'm_lee': 'helper', 'm_ash': 'guest'}
        for mid, role in self.roles.items():
            storage.add_member({'id': mid, 'name': mid, 'role': role})
        self.headers = {mid: {'X-Member-Token': storage.create_member_token(
            mid, proof='password', minted_on='personal')} for mid in self.roles}
        self.client = TestClient(main.app, headers={
            'x-ingress-path': '/api/hassio_ingress/test', 'x-forwarded-for': '192.0.2.10'})
        p = patch.object(storage, 'get_settings', return_value={'auth_enforce': True})
        p.start(); self.addCleanup(p.stop)

    def test_real_mention_and_all_message_boundaries(self):
        card = {'header': {'title': 'The household'}, 'parts': [{'type': 'note', 'text': 'Details'}]}
        args = {'card': card, 'line': 'Here is the household.'}
        for kind in ('family', 'group'):
            channel = {'id': 'channel_' + kind, 'kind': kind, 'member_ids': list(self.roles), 'title': 'Invented chat'}
            storage.chat_channels_table.insert(channel)
            with patch.object(agent_router, 'call_gemma_with_fallback', return_value={
                    'tool_calls': [{'name': 'compose_card', 'arguments': args}]}), \
                    patch.object(main, '_fanout_message_notifications'), patch.object(main, '_push_message_event'):
                main._run_argyle_mention(channel, storage.get_member('m_robin'), '@argyle household')
            stored = storage.get_channel_messages(channel['id'])[-1]
            self.assertEqual(stored['card']['kind'], 'built_card')
            for mid, role in self.roles.items():
                adult = role in ('parent', 'adult')
                with self.subTest(kind=kind, role=role):
                    r = self.client.get(f"/api/channels/{channel['id']}/messages", headers=self.headers[mid])
                    self.assertEqual(r.status_code, 200, r.text)
                    message = r.json()[-1]
                    self.assertEqual(message['body'], args['line'])
                    self.assertEqual(bool(message.get('card')), adult)
                    r = self.client.get('/api/channels', params={'member_id': mid}, headers=self.headers[mid])
                    self.assertEqual(r.status_code, 200, r.text)
                    preview = next(c['last_message'] for c in r.json() if c['id'] == channel['id'])
                    self.assertEqual(preview['body'], args['line'])
                    self.assertEqual(bool(preview.get('card')), adult)
                    r = self.client.post(f"/api/messages/{stored['id']}/react", json={
                        'member_id': mid, 'emoji': 'x'}, headers=self.headers[mid])
                    self.assertEqual(r.status_code, 200, r.text)
                    self.assertEqual(bool(r.json().get('card')), adult)
            self.assertEqual(storage.get_chat_message(stored['id'])['card']['kind'], 'built_card')
        for viewer in (None, access.HOUSE, access.HOUSE_PARENT):
            self.assertIsNone(built_cards.message_for_viewer(stored, viewer)['card'])
        # The helper is also used on edit responses, even for previously stored built cards.
        storage.chat_messages_table.update({'sender_member_id': 'm_lee'}, storage.Query().id == stored['id'])
        r = self.client.patch(f"/api/messages/{stored['id']}", json={
            'member_id': 'm_lee', 'body': 'Edited body'}, headers=self.headers['m_lee'])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['body'], 'Edited body')
        self.assertIsNone(r.json()['card'])


if __name__ == '__main__':
    unittest.main()
