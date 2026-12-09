"""Self-only kept cards refresh from reads, with no model."""
import unittest
import os
import subprocess
import sys
import tempfile
from unittest.mock import patch

from harness import check  # noqa: F401
from fastapi.testclient import TestClient
import main
from services import agent_router, agent_tools_v2 as tools, auth, built_cards, chat_actions, mind, storage


def card():
    return {'header': {'title': 'Tasks'},
            'parts': [{'type': 'number', 'value': '3', 'bind': '0:count'}],
            'sources': [{'tool': 'get_household_tasks', 'args': {}}]}


class KeptCardsTests(unittest.TestCase):
    def setUp(self):
        for table in (storage.members_table, storage.kept_cards_table, storage.agent_action_proposals_table):
            table.truncate()
        members = (('keeper', 'adult'), ('other', 'parent'), ('kid', 'child'),
                   ('helper', 'helper'), ('guest', 'guest'))
        for mid, role in members:
            storage.add_member({'id': mid, 'name': mid, 'role': role})
        p = patch.object(storage, 'get_settings', return_value={'auth_enforce': True})
        p.start(); self.addCleanup(p.stop)
        self.headers = {mid: {'X-Member-Token': storage.create_member_token(
            mid, proof='password', minted_on='personal')} for mid, _ in members}
        self.client = TestClient(main.app, headers={
            'x-ingress-path': '/api/hassio_ingress/test', 'x-forwarded-for': '192.0.2.10'})

    def keep(self, value=None, actor='keeper'):
        r = self.client.post('/api/me/kept_cards', json={'card': value or card()}, headers=self.headers[actor])
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_keep_list_delete_own_newest_first(self):
        first = self.keep()
        second = self.keep()
        self.keep(actor='other')
        r = self.client.get('/api/me/kept_cards?member_id=other', headers=self.headers['keeper'])
        self.assertEqual(r.status_code, 200, r.text)
        rows = r.json()['cards']
        self.assertEqual([r['id'] for r in rows], [second['id'], first['id']])
        self.assertEqual(set(rows[0]), {'id', 'card', 'open_count', 'last_opened_at'})
        self.assertEqual(rows[0]['open_count'], 0)
        self.assertIsNone(rows[0]['last_opened_at'])
        url = '/api/me/kept_cards/' + first['id']
        for suffix, method in (('', 'delete'), ('/refresh', 'post')):
            r = getattr(self.client, method)(url + suffix, headers=self.headers['other'])
            self.assertEqual(r.status_code, 404, r.text)
        r = self.client.delete(url, headers=self.headers['keeper'])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(storage.get_kept_card(first['id']))

    def test_rich_parts_are_refreshed_and_server_data_can_be_kept(self):
        value = card()
        value['parts'].append({'type': 'event', 'id': 'demo-event'})
        with patch('services.rich_parts.event', return_value={'title': 'unused'}):
            # Dispatch table owns the actual resolver, so patch that boundary.
            with patch.dict(built_cards.RICH_RESOLVERS, event=lambda part, viewer: {'title': 'Before'}):
                composed = tools.handle_compose_card({'card': value, 'line': 'Your event.'}, actor=storage.get_member('keeper'))
                kept = self.keep(composed['card'])
            with patch.dict(built_cards.RICH_RESOLVERS, event=lambda part, viewer: {'title': 'After'}), \
                    patch.dict(tools.TOOL_HANDLERS, get_household_tasks=lambda args: {'count': 4}):
                r = self.client.post('/api/me/kept_cards/' + kept['id'] + '/refresh', headers=self.headers['keeper'])
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()['card']['parts'][1]['data']['title'], 'After')

    def test_non_list_parts_is_bad_request(self):
        for parts in (123, 'event', {'type': 'event'}, None):
            r = self.client.post('/api/me/kept_cards', json={'card': {
                'kind': 'built_card', 'header': {'title': 'Invalid'}, 'parts': parts}},
                headers=self.headers['keeper'])
            self.assertEqual(r.status_code, 400, r.text)

    def test_list_rechecks_rich_data_without_refreshing_or_rewriting(self):
        value = card()
        value['parts'].append({'type': 'event', 'id': 'demo-event'})
        with patch.dict(built_cards.RICH_RESOLVERS, event=lambda part, viewer: {'title': 'Before'}):
            kept = self.keep(value)
        for data in ({'title': 'After'}, None):
            with patch.dict(built_cards.RICH_RESOLVERS, event=lambda part, viewer: data):
                r = self.client.get('/api/me/kept_cards', headers=self.headers['keeper'])
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()['cards'][0]['card']['parts'][1]['data'], data)
        self.assertEqual(storage.get_kept_card(kept['id'])['card']['parts'][1]['data']['title'], 'Before')

    def test_keep_rich_card_in_fresh_process(self):
        script = '''
import sys
sys.path.insert(0, 'tests')
import harness
import main
from services import built_cards, storage
from fastapi.testclient import TestClient
from unittest.mock import patch
assert 'services.agent_tools_v2' not in sys.modules
assert 'services.rich_parts' not in sys.modules
storage.add_member({'id': 'fresh', 'name': 'Fresh adult', 'role': 'adult'})
token = storage.create_member_token('fresh', proof='password', minted_on='personal')
raw = {'kind': 'built_card', 'header': {'title': 'Event'},
       'parts': [{'type': 'number', 'value': '1', 'bind': '0:count'},
                 {'type': 'event', 'id': 'fresh-event', 'data': {'title': 'Untrusted'}}],
       'sources': [{'tool': 'get_household_tasks', 'args': {}}]}
with patch.object(storage, 'get_settings', return_value={'auth_enforce': True}), \\
     patch.object(storage, 'get_cached_schedule', return_value={'events': [
         {'id': 'fresh-event', 'title': 'Fresh event', 'start': '2026-12-10T17:00:00'}]}):
    client = TestClient(main.app, headers={'x-ingress-path': '/api/hassio_ingress/test',
                                         'x-forwarded-for': '192.0.2.10'})
    response = client.post('/api/me/kept_cards', json={'card': raw}, headers={'X-Member-Token': token})
    assert response.status_code == 200, response.text
    assert response.json()['card']['parts'][1]['data']['title'] == 'Fresh event', response.text
'''
        with tempfile.TemporaryDirectory() as scratch:
            env = {**os.environ, 'CHAUFFEUR_DATA_DIR': scratch, 'PYTHONDONTWRITEBYTECODE': '1'}
            run = subprocess.run([sys.executable, '-c', script], env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_keep_compose_card_with_offer_stores_only_refreshable_card(self):
        result = tools.handle_compose_card({'card': card(), 'line': 'Your tasks.', 'offer': {
            'label': 'Make the change?', 'action_type': 'ask_deal',
            'summary': 'Ask about the task', 'payload': {}}}, actor=storage.get_member('keeper'))
        self.assertEqual(result['status'], 'success', result)
        self.assertIn('offer', result['card'])
        kept = self.keep(result['card'])
        self.assertNotIn('offer', kept['card'])
        self.assertNotIn('offer', storage.get_kept_card(kept['id'])['card'])
        self.assertIn('offer', result['card'])

    def test_auth_and_non_adults_on_every_route(self):
        cid = self.keep()['id']
        for method, route, body in (
            ('GET', '/api/me/kept_cards', None), ('POST', '/api/me/kept_cards', {'card': card()}),
            ('DELETE', '/api/me/kept_cards/' + cid, None),
            ('POST', '/api/me/kept_cards/' + cid + '/refresh', None),
            ('POST', '/api/me/card_proposal', {'action_type': 'drop_tables'})):
            template = route.replace(cid, '{card_id}')
            self.assertEqual(auth.resolve(method, template), auth.SIGNED_IN)
            self.assertEqual(auth.resolve_facet(method, template), 'chat.agent')
            for actor, status in ((None, 401), ('kid', 403), ('helper', 403), ('guest', 403)):
                with self.subTest(method=method, route=route, actor=actor):
                    r = self.client.request(method, route, json=body, headers=self.headers.get(actor, {}))
                    self.assertEqual(r.status_code, status, r.text)
            # The adult-only endpoint check also holds when facet enforcement is off.
            with patch.object(auth, 'enforcing', return_value=False):
                for actor in ('kid', 'helper', 'guest'):
                    r = self.client.request(method, route, json=body, headers=self.headers[actor])
                    self.assertEqual(r.status_code, 403, r.text)
                    self.assertEqual(r.json()['detail'], 'Built cards are for adults.')
        with patch.object(auth, 'enforcing', return_value=False):
            r = self.client.get('/api/me/kept_cards')
        self.assertEqual(r.status_code, 401)

    def test_parent_and_adult_can_use_every_route(self):
        body = {'action_type': sorted(chat_actions.ADMIN_ACTIONS)[0], 'summary': 'Make the change'}
        for actor in ('keeper', 'other'):
            with self.subTest(actor=actor):
                cid = self.keep(actor=actor)['id']
                for method, route, payload in (
                    ('GET', '/api/me/kept_cards', None),
                    ('POST', f'/api/me/kept_cards/{cid}/refresh', None),
                    ('POST', '/api/me/card_proposal', body),
                    ('DELETE', f'/api/me/kept_cards/{cid}', None)):
                    with patch.dict(tools.TOOL_HANDLERS, get_household_tasks=lambda args: {'count': 4}):
                        r = self.client.request(method, route, json=payload, headers=self.headers[actor])
                    self.assertEqual(r.status_code, 200, r.text)

    def test_real_chore_compose_keep_refresh_and_complete(self):
        storage.chores_table.truncate()
        storage.add_chore({'id': 'chore_robin', 'title': 'Water the fern', 'state': 'open',
                           'points': 1, 'eligible_member_ids': []})
        source = tools.handle_list_chores({})
        row = source['chores'][0]
        self.assertEqual(row['id'], 'chore_robin')
        value = {'header': {'title': 'Chores'}, 'parts': [{
            'type': 'list', 'items': [{'text': row['title'], 'ref': {'kind': 'chore', 'id': row['id']}}],
            'each': {'from': '0:open_chores', 'text': 'title', 'ref_kind': 'chore', 'ref_id': 'id'}}],
            'sources': [{'tool': 'list_chores', 'args': {}}]}
        result = tools.handle_compose_card({'card': value, 'line': 'Your chores.'})
        self.assertEqual(result['status'], 'success')
        cid = self.keep(result['card'])['id']
        def refresh():
            with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=AssertionError('model called')), \
                    patch.object(mind, '_pool_call', side_effect=AssertionError('model called')):
                r = self.client.post(f'/api/me/kept_cards/{cid}/refresh', headers=self.headers['keeper'])
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()['card']['parts'][0]['items']
        self.assertEqual(refresh(), [{'text': 'Water the fern', 'ref': {'kind': 'chore', 'id': 'chore_robin'}}])
        r = self.client.post('/api/chores/chore_robin/claim', json={'member_id': 'keeper'},
                             headers=self.headers['keeper'])
        self.assertEqual(r.status_code, 200, r.text)
        with patch.object(main, '_notify_chore_event'):
            r = self.client.post('/api/chores/chore_robin/done', json={'member_id': 'keeper'},
                                 headers=self.headers['keeper'])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(tools.handle_list_chores({})['chores'][0]['done'])
        self.assertEqual(refresh(), [])

    def test_validation_and_limit(self):
        for bad in ({'header': {'title': '<script>'}, 'parts': []},
                    {'header': {'title': 'Note'}, 'parts': [{'type': 'note', 'text': 'Static'}]},
                    {**card(), 'parts': [{'type': 'people', 'members': ['unknown']}]},
                    {**card(), 'unexpected': True}):
            r = self.client.post('/api/me/kept_cards', json={'card': bad}, headers=self.headers['keeper'])
            self.assertEqual(r.status_code, 400, r.text)
            self.assertIsInstance(r.json()['detail'], str)
        # Real messages carry server-owned metadata; the endpoint revalidates their content.
        self.keep(built_cards.validate(card()))
        for _ in range(11):
            self.keep()
        r = self.client.post('/api/me/kept_cards', json={'card': card()}, headers=self.headers['keeper'])
        self.assertEqual(r.status_code, 400, r.text)
        self.assertEqual(r.json()['detail'], 'You can keep up to 12 cards. Remove one first.')
        self.keep(actor='other')

    def test_refresh_has_actor_and_no_model_and_updates_storage(self):
        cid = self.keep()['id']
        previous = tools._calendar_viewer.get()
        def source(args, actor=None):
            self.assertEqual(actor['id'], 'keeper')
            self.assertEqual(tools._calendar_viewer.get()['id'], 'keeper')
            return {'count': 8}
        with patch.dict(tools.TOOL_HANDLERS, get_household_tasks=source), \
                patch.object(agent_router, 'call_gemma_with_fallback', side_effect=AssertionError('model called')), \
                patch.object(mind, '_pool_call', side_effect=AssertionError('model called')), \
                patch('services.llm._call_llm_json', side_effect=AssertionError('model called')), \
                patch('services.model_pools.call_pool_json', side_effect=AssertionError('model called')):
            r = self.client.post(f'/api/me/kept_cards/{cid}/refresh', headers=self.headers['keeper'])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['card']['parts'][0]['value'], '8')
        row = storage.get_kept_card(cid)
        self.assertEqual(row['card'], r.json()['card'])
        self.assertEqual(row['open_count'], 1)
        self.assertIsNotNone(row['last_opened_at'])
        self.assertEqual(tools._calendar_viewer.get(), previous)
        for result in (RuntimeError('source unavailable'), [], None):
            stub = (lambda args: (_ for _ in ()).throw(result)) if isinstance(result, Exception) else lambda args: result
            with patch.dict(tools.TOOL_HANDLERS, get_household_tasks=stub):
                r = self.client.post(f'/api/me/kept_cards/{cid}/refresh', headers=self.headers['keeper'])
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()['card']['parts'][0]['value'], built_cards.MISSING)
        self.assertEqual(storage.get_kept_card(cid)['open_count'], 4)

    def test_proposal_creates_as_actor_and_refuses_bad_button(self):
        body = {'action_type': sorted(chat_actions.ADMIN_ACTIONS)[0], 'summary': 'Make the change', 'payload': {'a': 1}}
        r = self.client.post('/api/me/card_proposal?member_id=other', json=body, headers=self.headers['keeper'])
        self.assertEqual(r.status_code, 200, r.text)
        proposal = storage.get_action_proposal(r.json()['proposal_id'])
        self.assertEqual(proposal['created_by_member_id'], 'keeper')
        self.assertEqual(proposal['payload'], {'a': 1})
        self.assertEqual(r.json()['card']['proposal_id'], proposal['id'])
        for bad in ({**body, 'action_type': 'drop_tables'}, {**body, 'summary': '<b>x</b>'},
                    {**body, 'action_type': []},
                    {**body, 'payload': ['bad']}, {**body, 'payload': 'bad'},
                    {**body, 'kind': 'propose'}, {**body, 'kind': 'reply'}, {**body, 'extra': True}):
            r = self.client.post('/api/me/card_proposal', json=bad, headers=self.headers['keeper'])
            self.assertEqual(r.status_code, 400, r.text)

    def test_refresh_real_adapters_keep_private_reads_personal_and_source_order(self):
        value = card()
        value['sources'] = [
            {'tool': 'get_calendar_events', 'args': {'actor': {'id': 'other'}, 'focus_key': 'voice:fake'}},
            {'tool': 'get_shopping_list_items', 'args': {'list_name': 'My list', 'acting_member': {'id': 'other'}}}]
        value['parts'].append({'type': 'number', 'value': '0', 'bind': '1:count'})
        cid = self.keep(value)['id']
        seen = []
        def calendar(start, end):
            self.assertEqual(tools._calendar_viewer.get()['id'], 'keeper')
            seen.append('calendar')
            return {'count': 2}
        def shopping(name, acting_member=None):
            self.assertEqual(acting_member['id'], 'keeper')
            self.assertEqual(name, 'My list')
            seen.append('shopping')
            return {'count': 7}
        with patch.object(tools, 'get_calendar_events', side_effect=calendar), \
                patch.object(tools, 'get_shopping_list_items', side_effect=shopping):
            r = self.client.post(f'/api/me/kept_cards/{cid}/refresh', headers=self.headers['keeper'])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(seen, ['calendar', 'shopping'])
        self.assertEqual([p['value'] for p in r.json()['card']['parts']], ['2', '7'])


if __name__ == '__main__':
    unittest.main()
