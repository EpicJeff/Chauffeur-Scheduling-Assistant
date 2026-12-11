"""Pure job reconstruction: no HA, FastAPI, storage, or network imports."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import mower_jobs


def iso(second):
    return f'2026-12-10T12:{second // 60:02}:{second % 60:02}+00:00'


class Jobs(unittest.TestCase):
    def test_latest_job_and_intermediate_states(self):
        history = [(iso(t), s) for t, s in [(0, 'docked'), (1, 'returning'), (2, 'mowing'),
                   (4, 'paused'), (6, 'mowing'), (8, 'returning'), (10, 'docked')]]
        job = mower_jobs.latest_job(history)
        self.assertEqual(job, {'start': iso(2), 'end': iso(10)})
        rows = [(iso(t), 40 + t / 100000, 0) for t in range(12)]
        runs = mower_jobs.job_runs(history, rows, job)
        self.assertEqual([len(r) for r in runs], [2, 2])
        self.assertEqual(runs[0][0][1:], [40.00002, 0])
        self.assertEqual(mower_jobs.latest_job(history + [(iso(11), 'mowing')]),
                         {'start': iso(11), 'end': None})
        self.assertIsNone(mower_jobs.latest_job([(iso(0), 'paused'), (iso(2), 'mowing')]))

    def test_thinning_resets_at_gaps_and_has_no_cap(self):
        history = [(iso(0), 'docked'), (iso(1), 'mowing'), (iso(4), 'paused'), (iso(5), 'mowing')]
        rows = [(iso(1), 40, 0), (iso(2), 40.00000001, 0), (iso(3), 40.000002, 0),
                (iso(5), 40.000002, 0)]
        self.assertEqual([len(r) for r in mower_jobs.job_runs(history, rows, mower_jobs.latest_job(history))], [2, 1])
        rows = [(iso(1), 40 + i / 100000, 0) for i in range(10000)]
        self.assertEqual(len(mower_jobs.job_runs(history[:2], rows, mower_jobs.latest_job(history[:2]))[0]), 10000)


if __name__ == '__main__':
    unittest.main()
