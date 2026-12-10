"""Waiting cards use viewer authority and announce completed board rounds once."""
import asyncio
import unittest
from unittest.mock import patch

from harness import check  # noqa: F401
from fastapi.testclient import TestClient
import main
from services import storage, situations, boards
from test_planned_missions import _fresh, _planned_mission, _interviewed
from test_subjects import MOM, AUNT, KID


class WaitingTests(unittest.TestCase):
    def setUp(self):
        _fresh()
        storage.boards_table.truncate()
        storage.projects_table.truncate()
        storage.app_state_table.truncate()

    def test_board_finish_signals_only_after_write(self):
        from services import argyle_waiting
        from test_boards import seed, MISSION
        fields, error = boards.build_from_present(seed(), MISSION)
        self.assertIsNone(error)
        with patch.object(argyle_waiting, 'LAST_WAITING_AT', 0.0):
            boards.create(fields)
            self.assertEqual(argyle_waiting.LAST_WAITING_AT, 0)
            with patch.object(boards.time, 'time', return_value=100):
                board = boards.create(fields, search_finished=True)
            self.assertEqual(argyle_waiting.LAST_WAITING_AT, 100)
            self.assertEqual(boards.get(board['id'])['search_finished_at'], 100)
            with patch.object(boards.time, 'time', return_value=101):
                boards.append_round(board['id'], fields, MISSION)
            self.assertEqual(argyle_waiting.LAST_WAITING_AT, 101)
            self.assertEqual(boards.get(board['id'])['search_finished_at'], 101)
            with patch.object(boards, 'update', side_effect=RuntimeError('write failed')):
                with self.assertRaises(RuntimeError):
                    boards.append_round(board['id'], fields, MISSION)
            self.assertEqual(argyle_waiting.LAST_WAITING_AT, 101)

    def test_mission_signals_only_on_entering_waiting(self):
        from services import argyle_waiting, missions
        mid = storage.add_mission({'goal': 'Demo plan', 'status': 'running'})
        with patch.object(argyle_waiting, 'LAST_WAITING_AT', 0.0):
            with patch.object(missions.time, 'time', return_value=100):
                missions._close(mid, 'waiting_user')
            self.assertEqual(argyle_waiting.LAST_WAITING_AT, 100)
            with patch.object(missions.time, 'time', return_value=101):
                missions._close(mid, 'waiting_user')
            self.assertEqual(argyle_waiting.LAST_WAITING_AT, 100)

    def test_stream_yields_waiting_after_hello(self):
        from services import argyle_waiting

        async def drive():
            response = await main.stream_events()
            stream = response.body_iterator
            try:
                self.assertTrue((await anext(stream)).startswith('data: hello:'))
                argyle_waiting.signal_waiting()
                with patch.object(main.asyncio, 'sleep', side_effect=[None, AssertionError('no waiting event')]):
                    self.assertEqual(await anext(stream), 'data: waiting\n\n')
            finally:
                await stream.aclose()

        with patch.object(argyle_waiting, 'LAST_WAITING_AT', 0.0):
            asyncio.run(drive())

    def test_waiting_plan_reuses_options_and_checks_authority(self):
        mid = _planned_mission()
        s = situations.view('mission', mid, dict(MOM))
        ask = s['mission_ask']
        self.assertEqual(ask['ask'], 'plan')
        self.assertEqual(ask['options'], [o for o in s['options'] if o['verb'] in
                         ('answer', 'release', 'submit', 'verify', 'approve_plan', 'run_stage')])
        self.assertEqual(ask['mission_id'], mid)
        from services import access
        self.assertNotIn('mission_ask', situations.view('mission', mid, access.HOUSE) or {})
        self.assertIn('mission_ask', situations.view('mission', mid, dict(AUNT)) or {})
        # Link to a parents-only subject: the same adult now cannot read it.
        storage.update_mission(mid, {'subject_kind': 'occasion', 'subject_id': 'o1'})
        self.assertNotIn('mission_ask', situations.view('mission', mid, dict(AUNT)) or {})
        self.assertNotIn('mission_ask', situations.view('mission', mid, dict(KID)) or {})
        storage.update_mission(mid, {'status': 'running'})
        self.assertNotIn('mission_ask', situations.view('mission', mid, dict(MOM)))

    def test_interview_has_existing_answer_form_data(self):
        mid = _interviewed(template=None)
        ask = situations.view('mission', mid, dict(MOM))['mission_ask']
        self.assertEqual(ask['ask'], 'interview')
        self.assertTrue(ask['questions'])

    def test_keeper_gets_no_ask_words(self):
        mid = _planned_mission()
        storage.update_mission(mid, {'created_by': 'aunt', 'subject_kind': 'occasion', 'subject_id': 'o1'})
        s = situations.view('mission', mid, dict(AUNT))
        self.assertIsNotNone(s)
        self.assertNotIn('mission_ask', s)

    def test_board_presentation_stamps_each_completed_round(self):
        from test_boards import seed, MISSION
        from test_mission_subject import _mission, _plan, _step
        action = seed()
        mid = _mission(project_id=MISSION['project_id'])
        storage.lookups_table.update({'mission_id': mid}, lambda row: True)
        _plan({'action': 'present', **action})
        _step(mid)
        b = boards.get(storage.get_mission(mid)['board_id'])
        self.assertGreater(b['search_finished_at'], 0)
        fields, error = boards.build_from_present(seed(), MISSION, b)
        self.assertIsNone(error)
        storage.boards_table.insert(b)  # seed() clears its fixture tables
        with patch.object(boards.time, 'time', return_value=b['search_finished_at']+1):
            updated = boards.append_round(b['id'], fields, MISSION)
        self.assertGreater(updated['search_finished_at'], b['search_finished_at'])

    def test_private_copy_preserves_completion_without_announcing(self):
        from services import argyle_waiting
        from test_boards import build, MISSION
        for stamp in (120, None, 135):
            with self.subTest(stamp=stamp):
                b = build()
                storage.projects_table.truncate()
                storage.projects_table.insert({'id': MISSION['project_id'], 'title': 'Demo options',
                    'owner_member_id': MOM['id'], 'audience': 'household', 'state': 'active'})
                b = boards.update(b['id'], b['version'], lambda row: row.update(search_finished_at=stamp))
                storage.set_app_state('argyle_home:mom', {'last_opened_at': 130, 'announced': {}})
                with patch.object(boards.time, 'time', return_value=140):
                    copied = boards.copy_to_private(b, dict(MOM))
                # A source finished since the last open is announced; its copy never is.
                ids = [r['board_id'] for r in argyle_waiting.home_open(dict(MOM), now=150)]
                self.assertEqual(ids, [b['id']] if stamp == 135 else [])
                self.assertEqual(copied.get('search_finished_at'), stamp)

    def board(self, bid='board', audience='household', **fields):
        storage.projects_table.insert({'id': bid+'-project', 'title': 'Demo dinner',
            'owner_member_id': 'mom', 'audience': audience, 'state': 'active'})
        b = {'id': bid, 'title': 'Demo dinner', 'project_id': bid+'-project',
             'rounds': [], **fields}
        storage.boards_table.insert(b)
        return b

    def test_finished_since_per_member_and_announced_once(self):
        from services import argyle_waiting
        b = self.board(search_finished_at=120)
        storage.set_app_state('argyle_home:mom', {'last_opened_at': 100, 'announced': {}})
        first = argyle_waiting.home_open(dict(MOM), now=130)
        self.assertEqual(first, [{'project_id': b['project_id'], 'board_id': b['id'], 'title': b['title']}])
        storage.set_app_state('argyle_home:aunt', {'last_opened_at': 100, 'announced': {}})
        self.assertEqual(argyle_waiting.home_open(dict(AUNT), now=135), first)
        self.assertEqual(argyle_waiting.home_open(dict(MOM), now=140), [])
        self.assertEqual(storage.get_app_state('argyle_home:mom')['last_opened_at'], 140)
        # A later round on the same board is a new completion.
        storage.boards_table.update({'search_finished_at': 150}, lambda r: r['id'] == b['id'])
        self.assertEqual(len(argyle_waiting.home_open(dict(MOM), now=160)), 1)

    def test_only_background_completions_and_visible_boards(self):
        from services import argyle_waiting
        self.board('old', search_finished_at=90)
        self.board('future', search_finished_at=200)
        self.board('private', audience='private', shared_with=['mom'], search_finished_at=120)
        storage.set_app_state('argyle_home:aunt', {'last_opened_at': 100, 'announced': {}})
        self.assertEqual(argyle_waiting.home_open(dict(AUNT), now=130), [])
        self.assertEqual(argyle_waiting.home_open(dict(KID), now=130), [])
        # First ever visit establishes a baseline instead of announcing old boards.
        self.assertEqual(argyle_waiting.home_open(dict(MOM), now=130), [])

    def test_board_source_mission_visibility_is_respected(self):
        from services import argyle_waiting
        mid = _planned_mission()
        storage.update_mission(mid, {'subject_kind': 'occasion', 'subject_id': 'o1'})
        self.board('private-source', mission_id=mid, search_finished_at=120)
        storage.set_app_state('argyle_home:aunt', {'last_opened_at':100, 'announced':{}})
        self.assertEqual(argyle_waiting.home_open(dict(AUNT), now=130), [])

    def test_open_route_uses_token_and_preserves_kept_cards(self):
        self.board(search_finished_at=120)
        storage.set_app_state('argyle_home:mom', {'last_opened_at': 100, 'announced': {}})
        headers = {m['id']: {'X-Member-Token': storage.create_member_token(
            m['id'], proof='password', minted_on='personal')} for m in (MOM, AUNT, KID)}
        client = TestClient(main.app, headers={'x-ingress-path': '/api/hassio_ingress/test',
                                               'x-forwarded-for': '192.0.2.10'})
        with patch.object(storage, 'get_settings', return_value={'auth_enforce': True}), \
                patch('services.argyle_waiting.time.time', return_value=130):
            r = client.post('/api/me/argyle_home/open?member_id=aunt', headers=headers['mom'])
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(len(r.json()['ready_boards']), 1)
            self.assertIn('cards', r.json())
            self.assertEqual(client.post('/api/me/argyle_home/open', headers=headers['mom']).json()['ready_boards'], [])
            self.assertEqual(client.post('/api/me/argyle_home/open', headers=headers['kid']).status_code, 403)
            self.assertEqual(client.post('/api/me/argyle_home/open').status_code, 401)


if __name__ == '__main__':
    unittest.main()
