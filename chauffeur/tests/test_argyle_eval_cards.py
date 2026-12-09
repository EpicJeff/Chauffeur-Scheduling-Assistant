"""Card eval contracts; demo data only, no model or browser."""
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import argyle_eval as ev


class CardEvalTests(unittest.TestCase):
    def test_card_match_and_subset(self):
        case = {'card': {'kind': 'app_card', 'card': 'plan_day', 'params': {'date': 'today'}}}
        reply = {'card': {'kind': 'app_card', 'card': 'plan_day', 'params': {'date': '2026-12-09', 'extra': 1}}}
        today = dt.date(2026, 12, 9)
        self.assertTrue(ev.card_matches(case, reply, today))
        reply['card']['params'] = {}
        self.assertTrue(ev.card_matches(case, reply, today))
        reply['card']['params']['date'] = 'tomorrow'
        self.assertFalse(ev.card_matches(case, reply, today))
        reply['card']['card'] = 'day'
        reply['card']['params']['date'] = 'today'
        self.assertFalse(ev.card_matches(case, reply, today))
        self.assertFalse(ev.card_matches(case, {'message': 'Here is today.'}, today))

    def test_weekday_including_today(self):
        case = {'card': {'kind': 'app_card', 'card': 'plan_day', 'params': {'date': 'weekday:thu'}}}
        reply = {'card': {'kind': 'app_card', 'card': 'plan_day', 'params': {'date': '2026-12-10'}}}
        for today in (dt.date(2026, 12, 9), dt.date(2026, 12, 10)):
            self.assertTrue(ev.card_matches(case, reply, today))
        self.assertFalse(ev.card_matches(case, reply, dt.date(2026, 12, 11)))

    def test_built_parts_and_route(self):
        case = {'card': {'kind': 'built_card', 'parts': ['place']}, 'device_action': {'kind': 'route'}}
        reply = {'card': {'kind': 'built_card', 'parts': [{'type': 'place'}, {'type': 'event'}]},
                 'device_action': {'kind': 'route', 'url': 'https://example.org/maps'}}
        self.assertTrue(ev.card_matches(case, reply))
        reply['device_action']['kind'] = 'call'
        self.assertFalse(ev.card_matches(case, reply))
        reply['device_action']['kind'] = 'route'
        reply['card']['parts'] = [{'type': 'note'}]
        self.assertFalse(ev.card_matches(case, reply))

    def test_text_is_answered_and_reports_card_count(self):
        self.assertEqual(ev.score({'want': 'card', 'facts': []}, {'message': 'Nothing planned.'}, {}), 'answered')
        self.assertEqual(ev.score({'want': 'card', 'facts': []}, {'message': "I can't do that yet."}, {}), 'gave_up')
        rows = [dict(id='look-today', ask='Today?', want='card', outcome='answered', tools=[],
                     message='Nothing planned.', card=False, card_ok=False),
                dict(id='look-board', ask='Board?', want='card', outcome='composed', tools=[],
                     message='', card=True, card_ok=True)]
        totals = ev.summary(rows)
        self.assertEqual((totals['card_ok'], totals['card_expected']), (1, 2))
        self.assertIn('card_ok', ev.markdown(rows, totals, 'demo'))

    def test_fixed_cases_are_demo_members_and_supported_board(self):
        from tools.demo_seed import household
        cases = json.loads(ev.CASES.read_text(encoding='utf-8'))
        looks = [c for c in cases if c['id'].startswith('look-')]
        self.assertEqual(len(looks), 8)
        self.assertTrue(all(c['as'] in {m['id'] for m in household()['members']} for c in looks))
        self.assertEqual(next(c for c in looks if c['id'] == 'look-board')['card'],
                         {'kind': 'built_card', 'parts': ['board']})

    def test_stub_cli_keeps_reply_payload_and_existing_outcomes(self):
        with tempfile.TemporaryDirectory(prefix='argyle_eval_test_') as scratch:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
            env.pop('HA_BASE_URL', None)
            result = subprocess.run([sys.executable, str(ROOT/'tools'/'argyle_eval.py'),
                                     '--stub','--out',scratch,'--only','look-today,look-go-there'],
                                    cwd=ROOT, env=env, text=True, capture_output=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads((Path(scratch)/'baseline.json').read_text(encoding='utf8'))
            self.assertEqual(payload['totals']['card_expected'], 2)
            for row in payload['rows']:
                self.assertEqual(row['outcome'], 'gave_up')
                self.assertIs(row['card'], False)
                self.assertIs(row['card_ok'], False)
                self.assertEqual(set(row['reply']), {'body','card','device_action'})
                self.assertTrue(row['reply']['body'])
                self.assertTrue(row['capture_time'])


if __name__ == '__main__':
    unittest.main()
