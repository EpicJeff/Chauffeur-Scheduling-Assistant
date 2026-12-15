"""History and time are supplied; storage is isolated and faked."""
from datetime import datetime, timedelta
import unittest
from unittest.mock import patch
from harness import check  # noqa: F401
from services import cleaner_runs, storage

EID = 'vacuum.test_robot'
NOW = datetime.fromisoformat('2026-12-14T15:00:00-05:00')
def stamp(hour, minute=0): return NOW.replace(hour=hour, minute=minute).isoformat()


class CleanerRuns(unittest.TestCase):
    def setUp(self):
        self.data = {}
        p = patch.object(storage, 'get_app_state', side_effect=lambda key, default=None: self.data.get(key, default))
        p.start(); self.addCleanup(p.stop)
        p = patch.object(storage, 'set_app_state', side_effect=lambda key, value: self.data.update({key: value}))
        p.start(); self.addCleanup(p.stop)

    def test_recorded_finished_and_error(self):
        cleaner_runs.record_start(EID, ['studio'], stamp(9))
        rows = [(stamp(9), 'cleaning'), (stamp(9, 5), 'idle')]
        result = cleaner_runs.rooms_today(EID, rows, ['studio', 'hall'], NOW)
        self.assertEqual(result['studio'], dict(state='done', at=stamp(9, 5)))
        self.assertEqual(result['hall'], dict(state='not_yet', at=None))
        rows[-1] = (stamp(9, 40), 'error')
        rows.append((stamp(9, 45), 'docked'))
        self.assertEqual(cleaner_runs.rooms_today(EID, rows, ['studio'], NOW)['studio']['state'], 'not_yet')

    def test_external_duration_yesterday_pauses_and_repeat_cleaning(self):
        for duration, expected in [(19, 'not_yet'), (20, 'done')]:
            rows = [(stamp(9), 'cleaning'), (stamp(9, 10), 'cleaning'), (stamp(9, duration), 'returning')]
            self.assertEqual(cleaner_runs.rooms_today(EID, rows, ['hall'], NOW)['hall']['state'], expected)
        yesterday = (NOW - timedelta(days=1)).isoformat()
        self.assertEqual(cleaner_runs.rooms_today(EID, [(yesterday, 'cleaning'), (yesterday, 'docked')], ['hall'], NOW)['hall']['state'], 'not_yet')
        rows = [(stamp(9), 'cleaning'), (stamp(9, 10), 'paused'), (stamp(9, 15), 'cleaning'), (stamp(9, 30), 'docked')]
        self.assertEqual(cleaner_runs.rooms_today(EID, rows, ['hall'], NOW)['hall']['state'], 'done')

    def test_terminal_updates_before_cleaning_preserve_recorded_targets(self):
        cleaner_runs.record_start(EID, ['studio', 'hall'], stamp(9))
        for waiting in ('docked', 'idle'):
            with self.subTest(waiting=waiting):
                rows = [(stamp(9, 1), waiting), (stamp(9, 2), 'cleaning')]
                result = cleaner_runs.rooms_today(EID, rows, ['studio', 'hall', 'other'], NOW)
                self.assertEqual([result[a]['state'] for a in ('studio', 'hall', 'other')], ['now', 'now', 'not_yet'])
                rows.append((stamp(9, 5), 'docked'))
                result = cleaner_runs.rooms_today(EID, rows, ['studio', 'hall', 'other'], NOW)
                for area in ('studio', 'hall'):
                    self.assertEqual(result[area], dict(state='done', at=stamp(9, 5)))
                self.assertEqual(result['other']['state'], 'not_yet')

    def test_adapter_times_win_and_now_is_only_while_cleaning(self):
        cleaner_runs.record_start(EID, ['studio', 'hall'], stamp(9))
        rows = [(stamp(9), 'cleaning'), (stamp(9, 30), 'docked'), (stamp(14), 'cleaning')]
        result = cleaner_runs.rooms_today(EID, rows, ['studio', 'hall'], NOW,
                                         last_cleaned={'studio': stamp(8)}, current_area='hall')
        self.assertEqual(result['studio'], dict(state='done', at=stamp(8)))
        self.assertEqual(result['hall']['state'], 'now')
        # A previous run's recorded targets must never leak into an external run.
        self.assertEqual(cleaner_runs.rooms_today(EID, rows, ['studio', 'hall'], NOW)['hall']['state'], 'done')
        cleaner_runs.record_start(EID, ['studio'], stamp(14))
        self.assertEqual(cleaner_runs.rooms_today(EID, rows, ['studio'], NOW)['studio']['state'], 'now')
        rows.append((stamp(14, 5), 'paused'))
        self.assertEqual(cleaner_runs.rooms_today(EID, rows, ['studio'], NOW, current_area='studio')['studio']['state'], 'done')

    def test_local_midnight_retention_and_future(self):
        cleaner_runs.record_start(EID, None, (NOW - timedelta(days=8)).isoformat())
        cleaner_runs.record_start('vacuum.other', ['hall'], stamp(8))
        cleaner_runs.record_start(EID, ['studio', 'studio'], stamp(9))
        self.assertEqual(len(self.data['twin_cleaner_runs'][EID]), 1)
        rows = [('2026-12-14T03:00:00+00:00', 'cleaning'), ('2026-12-14T04:00:00+00:00', 'idle')]
        result = cleaner_runs.rooms_today(EID, rows, ['studio'], NOW, last_cleaned={'studio': stamp(16)})
        self.assertEqual(result['studio']['state'], 'not_yet')

    def test_all_rooms_start_and_overnight_finish(self):
        cleaner_runs.record_start(EID, None, stamp(9))
        result = cleaner_runs.rooms_today(EID, [(stamp(9), 'cleaning'), (stamp(9, 30), 'idle')], ['studio', 'hall'], NOW)
        self.assertTrue(all(v['state'] == 'done' for v in result.values()))
        yesterday = (NOW - timedelta(days=1)).replace(hour=23).isoformat()
        result = cleaner_runs.rooms_today('vacuum.external', [(yesterday, 'cleaning'), (stamp(0, 5), 'docked')], ['studio'], NOW)
        self.assertEqual(result['studio'], dict(state='done', at=stamp(0, 5)))


if __name__ == '__main__': unittest.main()
