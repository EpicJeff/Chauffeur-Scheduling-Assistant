"""Invented cameras and opening marks for the porch camera solve."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_photo_metrology as metrology


SIZE = (1440, 920)


def opening(name, x, z, width=3.25, *, side=False):
    points = [[x, 0, z], [x + width, 0, z], [x + width, 0, z + 4.75], [x, 0, z + 4.75]]
    if side:
        points = [[0, -a, c] for a, _, c in points]
    return {'id': name, 'corners': points, 'normal': [-1, 0] if side else [0, -1]}


REFERENCES = [opening('a', 3, 1), opening('b', 13, 1.5), opening('c', 8, 11),
              opening('d', 19, 10), opening('e', -14, 1, side=True),
              opening('f', -8, 11, side=True)]


class CameraSolve(unittest.TestCase):
    def test_noisy_positions(self):
        rng = np.random.default_rng(917)
        covered = []
        for trial in range(200):
            case = trial % 3
            params = ([1.1, 12, -49, 6, 0, .04, .013],
                      [1.18, 34, -48, 6, -.41, .06, -.017],
                      [1.03, -32, -42, 7, .68, .08, .023])[case]
            refs = REFERENCES if case == 2 else REFERENCES[:4]
            marks = [metrology.project(params, ref['corners'], SIZE) + rng.uniform(-2, 2, (4, 2))
                     for ref in refs]
            camera = metrology.solve_camera(refs, marks, SIZE, ground=0)
            shaft = metrology.project(params, [[9, -6, 1], [9, -6, 7]], SIZE)
            shaft += rng.uniform(-2, 2, shaft.shape)
            hit = metrology.row_hit(camera, shaft, [0, -6], [22, -6])
            covered.append(abs(hit['position'] - 9) <= hit['error'])
        print(f'Post error interval coverage: {sum(covered)}/{len(covered)}')
        self.assertGreaterEqual(sum(covered), 190)

    def test_wrong_id_and_wrong_size_are_rejected(self):
        params = [1.1, -27, -46, 7, .62, .07, .02]
        marks = [metrology.project(params, ref['corners'], SIZE) for ref in REFERENCES]
        refs = [*REFERENCES[:4], opening('wrong-id', -24, 1, side=True),
                opening('wrong-size', -8, 11, width=8, side=True)]
        camera = metrology.solve_camera(refs, marks, SIZE, ground=0)
        self.assertEqual(camera.rejected, ['wrong-id', 'wrong-size'])


if __name__ == '__main__':
    unittest.main()
