"""Which strip of a narrow face is measured. The geometry part needs Blender."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baked_cycles_fixture import BAKER, launch
sys.path.insert(0, str(BAKER))
from narrow_charts import choose_strip


def test_choice():
    for light in (lambda t: 1, lambda t: 0):
        assert choose_strip(light) == (0., 1.)
    for reverse in (False, True):
        def light(t):
            return float((1-t if reverse else t) < 6/19)
        lower, upper = choose_strip(light)
        expected = (0., .33125) if not reverse else (.66875, 1.)
        assert all(abs(a-b) < 1e-12 for a,b in zip((lower,upper), expected)), (lower,upper)
        assert (lower, upper) == choose_strip(light)
    assert choose_strip(lambda t: .5 if t < .2 else 1) == (0., 1.), 'inner corner stays'
    np_run = choose_strip(lambda t: 1 if .3 < t < .7 else 0)
    assert all(abs(a-b) < 1e-12 for a,b in zip(np_run, (.33125, .66875))), np_run
    calls = []
    assert choose_strip(lambda t: calls.append(t) or 1) == (0., 1.)
    assert len(calls) == 3


if __name__ == '__main__':
    test_choice()
    print('narrow chart choice passed')
    if '--' not in sys.argv:
        launch(__file__)
    else:
        import numpy as np
        from types import SimpleNamespace
        from time import perf_counter
        from glow_patches import solid_tree
        from narrow_charts import trim_narrow_charts

        def geometry(count, both=False, reverse=False):
            corners = np.array([[0, 0, 0], [.019, 0, 0], [.019, .1, 0], [0, .1, 0]])
            positions = np.tile(corners[[[0, 1, 2], [0, 2, 3]]], (count, 1, 1))
            offsets = np.column_stack((np.arange(count) % 200 * .3, np.arange(count)//200 * .3, np.zeros(count)))
            positions += np.repeat(offsets, 2, axis=0)[:, None]
            uv = np.array([[[0, 0], [1, 0], [1, 1]], [[0, 0], [1, 1], [0, 1]]], float)
            if reverse:
                uv[..., 0] = 1-uv[..., 0]
            uv = np.tile((uv * [.25, .25 if both else 4] + [4.375, 4.375 if both else 4])/64, (count, 1, 1))
            data = SimpleNamespace(pos=positions, uv=uv.astype(np.float32), nor=np.zeros_like(positions),
                                   page=64, mat=np.zeros(count*2, int), chart=np.zeros(count*2, int),
                                   chart_ids=np.repeat(np.arange(count), 2), point=np.full((count*2,3), -1),
                                   areas=np.full(count*2, .019*.1), info={'materials': [{'side': 0}]})
            blocker = np.array([[.006, -.05, .003], [.12, -.05, .003], [.12, .15, .003], [.006, .15, .003]])
            blocks = np.tile(blocker[[[0, 1, 2], [0, 2, 3]]], (count, 1, 1))
            blocks += np.repeat(offsets, 2, axis=0)[:, None]
            return data, [{i: np.array([2*i, 2*i+1]) for i in range(count)}, {}], solid_tree(np.concatenate((positions, blocks)))

        for both in (False, True):
            for reverse in (False, True):
                data, groups, tree = geometry(1, both, reverse)
                original = data.uv.copy()
                looked, moved = trim_narrow_charts(data, groups, tree)
                assert (looked, moved) == (1, 1)
                np.testing.assert_array_equal(data.uv[:2], original)
                new = groups[1][0]
                assert not groups[0]
                np.testing.assert_allclose(data.uv[new].min(axis=(0,1)), original.min(axis=(0,1)))
                np.testing.assert_allclose(data.uv[new].max(axis=(0,1)), original.max(axis=(0,1)))
                np.testing.assert_allclose(data.pos[new,...,0].max(), .019*.44375, atol=1e-7)
                np.testing.assert_allclose(data.areas[new].sum()/2/.1, .019*.44375, atol=1e-7)
                assert (data.point[new] == -1).all()
                count = len(data.pos)
                trim_narrow_charts(data, groups, tree)
                assert len(data.pos) == count
                np.testing.assert_array_equal(groups[1][0], new)
                again, groups, tree = geometry(1, both, reverse)
                trim_narrow_charts(again, groups, tree)
                np.testing.assert_array_equal(data.uv, again.uv)
                np.testing.assert_array_equal(data.pos, again.pos)
        # The clipping primitive treats either axis identically, including a
        # second cut on the already clipped first result and interpolated normals.
        from narrow_charts import clip_strip
        data, _, _ = geometry(1, both=True)
        pos, nor, uv, mat = data.pos, data.pos.copy(), data.uv, data.mat
        for axis in (0, 1):
            pos, nor, uv, mat = clip_strip(pos, nor, uv, mat, axis, 0, .25)
            np.testing.assert_allclose(pos, nor)
        cross = np.cross(pos[:,1]-pos[:,0], pos[:,2]-pos[:,0])
        np.testing.assert_allclose(np.linalg.norm(cross, axis=1).sum()/2, .019*.1/16)
        np.testing.assert_allclose(uv.min(axis=(0,1)), data.uv.min(axis=(0,1)))
        np.testing.assert_allclose(uv.max(axis=(0,1)), data.uv.max(axis=(0,1)))
        # Times are printed, not limited: they depend on what else the PC does.
        for covered in (True, False):
            data, groups, tree = geometry(2_500)
            if not covered:
                tree = solid_tree(data.pos)
            started = perf_counter()
            looked, moved = trim_narrow_charts(data, groups, tree)
            seconds = perf_counter()-started
            print(dict(seconds=seconds, chartsLookedAt=looked, chartsTrimmed=moved), flush=True)
            assert looked == 2_500 and moved == (2_500 if covered else 0)
