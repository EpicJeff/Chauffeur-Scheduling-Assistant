"""Offline store -> shared SSE and authenticated revision contract."""
import asyncio
import unittest
from unittest.mock import patch
from test_twin_store import _plan, _fresh
from services import twin_store as ts, twin_stage, storage, ha_api, auth
from fastapi.testclient import TestClient
import main


class LivePlanRefresh(unittest.TestCase):
    def setUp(self):
        _fresh()
        self.round = ts.push_round(_plan(), 'draft')
        storage.add_member(dict(id='refresh-parent', name='Test parent', role='parent'))
        self.headers = {'X-Member-Token': storage.create_member_token('refresh-parent')}
        self.client = TestClient(main.app)

    def revision(self):
        response = self.client.get('/api/house/twin/revision', headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_hand_edit_emits_only_twin(self):
        self.assertTrue(hasattr(main, 'LAST_TWIN_TIME'))
        async def run():
            response = await main.stream_events()
            stream = response.body_iterator
            self.assertIn('hello:', await anext(stream))
            before = main.LAST_UPDATE_TIME
            ts.save_hand_edit(_plan(), 'A hand edit', self.round)
            real_sleep = asyncio.sleep
            async def sleep(_):
                await real_sleep(0)
            with patch.object(main.asyncio, 'sleep', sleep):
                self.assertEqual(await asyncio.wait_for(anext(stream), 2), 'data: twin\n\n')
            self.assertEqual(main.LAST_UPDATE_TIME, before)
            await stream.aclose()
        asyncio.run(run())

    def test_callbacks_after_outer_lock_and_exceptions_do_not_break_save(self):
        calls = []
        def listener():
            calls.append(ts._LOCK._is_owned())
            raise ValueError('injected listener failure')
        remove = ts.add_change_listener(listener)
        try:
            with self.assertLogs(ts.logger, level='ERROR'):
                with ts._LOCK:
                    ts.save_hand_edit(_plan(), 'A hand edit', self.round)
                    self.assertEqual(calls, [])
            self.assertEqual(calls, [False])
            self.assertNotEqual(ts.current_id(), self.round)
        finally:
            remove()

    def test_revision_is_cheap_and_independent_of_ha(self):
        with patch.object(main, '_house_fixture_response', side_effect=AssertionError('fixtures attached')), \
             patch.object(ts, 'current', side_effect=AssertionError('plan loaded')), \
             patch.object(ts, '_read_round', side_effect=AssertionError('round file read')):
            before = self.revision()
            with patch.object(ha_api, 'get_states', return_value=[{'state': 'changed'}]):
                self.assertEqual(self.revision(), before)
        ts.save_hand_edit(_plan(), 'Another edit', self.round)
        self.assertEqual(self.revision()['round'], before['round'], 'draft edits do not move the live revision')
        ts.publish(ts.current_id())
        after = self.revision()
        self.assertNotEqual(after['round'], before['round'])
        ts.set_front_bearing(90)
        self.assertNotEqual(self.revision()['site'], after['site'])
        before = self.revision()
        twin_stage.save({'radius': 200})
        self.assertNotEqual(self.revision()['stage'], before['stage'])
        self.assertEqual(self.revision()['round'], before['round'])

    def test_plan_carries_the_same_full_revision(self):
        # The body read may migrate the legacy place, so compare after it returns.
        with patch('services.twin_site.start_bearing_job'):
            response = self.client.get('/api/house/twin', headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        snapshot = response.json()
        self.assertEqual(snapshot['revision'], self.revision())
        self.assertEqual(snapshot['revision']['round'], snapshot['round'])
        self.assertEqual(snapshot['revision']['kit_id'], snapshot['kit_id'])
        ts.set_front_bearing(125)
        with patch('services.twin_site.start_bearing_job'):
            updated = self.client.get('/api/house/twin', headers=self.headers).json()
        self.assertEqual(updated['revision'], self.revision())
        self.assertNotEqual(updated['revision']['site'], snapshot['revision']['site'])

    def test_revision_does_not_take_lifecycle_lock(self):
        with patch.object(ts, 'LIFECYCLE') as lifecycle:
            lifecycle.__enter__.side_effect = AssertionError('revision waits on lifecycle')
            self.revision()

    def test_stage_and_reset_notify_without_dashboard_update(self):
        calls = []
        remove = ts.add_change_listener(lambda: calls.append(1))
        before = main.LAST_UPDATE_TIME
        try:
            twin_stage.save({'radius': 210})
            twin_stage.save_mirror({'mirror_still_hz': 5})
            twin_stage.save_probe_cloud({'probe_cloud_s': 10})
            ts.set_front_bearing(100)
            ts.revert(self.round)
            ts.start_over()
            self.assertEqual(len(calls), 6)
            self.assertIsNone(self.revision()['round'])
            self.assertEqual(main.LAST_UPDATE_TIME, before)
        finally:
            remove()

    def test_place_writers_and_stale_round(self):
        # Warm the legacy place migration before counting actual edits.
        ts.place()
        calls = []
        remove = ts.add_change_listener(lambda: calls.append(ts._LOCK._is_owned()))
        try:
            for write in (
                lambda: ts.set_front_bearing(90),
                ts.clear_front_bearing_override,
                lambda: ts.set_map_bearing({'bearing_deg': 80, 'source': 'street'}),
                lambda: ts.set_lot({**ts.place()['lot'], 'front_bearing_deg': 100}),
                lambda: ts.add_building('Test shed', 'other'),
            ):
                n = len(calls); write(); self.assertEqual(len(calls), n + 1)
            shed = next(b for b in ts.place()['buildings'] if b['name'] == 'Test shed')
            ts.update_building(shed['id'], {'name': 'Renamed shed'})
            ts.remove_building(shed['id'])
            n = len(calls)
            ts.push_round(_plan(), 'draft', base=self.round + 999)
            self.assertEqual(len(calls), n, 'a stale result never signals a displayed plan change')
            self.assertFalse(any(calls))
        finally:
            remove()

    def test_auth_matches_plan(self):
        rule = next(r for r in auth.RULES if r[1] == '/api/house/twin')
        self.assertIn(('GET', '/api/house/twin/revision', rule[2], rule[3]), auth.RULES)
        for headers in ({}, {'X-Member-Token': 'invalid'}, self.headers):
            with patch('services.twin_site.start_bearing_job'):
                a = self.client.get('/api/house/twin', headers=headers)
                b = self.client.get('/api/house/twin/revision', headers=headers)
            self.assertEqual(a.status_code, b.status_code)


if __name__ == '__main__':
    unittest.main()
