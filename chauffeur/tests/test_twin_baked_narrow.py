"""Which strip of a narrow face is measured. The geometry part needs Blender."""
from pathlib import Path
import os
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
    assert choose_strip(lambda t: None) == (0., 1.)
    assert choose_strip(lambda t: None if .3 < t < .7 else 1) == (0., 1.)
    # Both ends are open; keep the room-facing end with the better peak.
    assert choose_strip(lambda t: .6 if t < .3 else (1 if t > .7 else .01)) == (.66875, 1.)


if __name__ == '__main__':
    test_choice()
    print('narrow chart choice passed')
    if '--' not in sys.argv:
        launch(__file__, timeout=180)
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
            data = SimpleNamespace(pos=positions.astype(np.float32), uv=uv.astype(np.float32), nor=np.zeros_like(positions),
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
                assert 0 < data.pos[new,...,0].max() < .012
                np.testing.assert_allclose(data.areas[new].sum()/2/.1, data.pos[new,...,0].max(), atol=1e-7)
                assert (data.areas[new] > 1e-12).all()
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
        pos, nor, uv, mat = data.pos.astype(float), data.pos.astype(float), data.uv.astype(float), data.mat
        for axis in (0, 1):
            pos, nor, uv, mat = clip_strip(pos, nor, uv, mat, axis, 0, .25)
            np.testing.assert_allclose(pos, nor)
        cross = np.cross(pos[:,1]-pos[:,0], pos[:,2]-pos[:,0])
        np.testing.assert_allclose(np.linalg.norm(cross, axis=1).sum()/2, .019*.1/16)
        np.testing.assert_allclose(uv.min(axis=(0,1)), data.uv.min(axis=(0,1)))
        np.testing.assert_allclose(uv.max(axis=(0,1)), data.uv.max(axis=(0,1)))

        def shape_data(coords):
            coords = np.asarray(coords, float)
            positions = np.concatenate((coords * [.019, .1], np.zeros((*coords.shape[:2], 1))), axis=2)
            count = len(coords)
            return SimpleNamespace(pos=positions.astype(np.float32), nor=np.zeros_like(positions),
                uv=((coords * [.25, .25] + [4.375, 4.375])/64).astype(np.float32),
                page=64, mat=np.zeros(count, int), chart=np.zeros(count, int), chart_ids=np.zeros(count, int),
                areas=np.ones(count), point=np.full((count, 3), -1), info={'materials': [{'side': 0}]})

        def quad(x0, y0, x1, y1):
            return [[[x0,y0], [x1,y0], [x1,y1]], [[x0,y0], [x1,y1], [x0,y1]]]

        shapes = [
            [[[0,0], [1,0], [0,1]]],
            [[[0,0], [1,.5], [0,1]]],
            quad(0,0,1,.2) + quad(0,.2,.2,1),
            quad(0,0,1,.2) + quad(0,.8,1,1) + quad(0,.2,.2,.8) + quad(.8,.2,1,.8),
        ]
        for shape in shapes:
            data = shape_data(shape)
            original = data.pos.copy()
            groups = [{0: np.arange(len(data.pos))}, {}]
            assert trim_narrow_charts(data, groups, solid_tree(data.pos)) == (1, 0)
            np.testing.assert_array_equal(data.pos, original)

        # A 20 cm closed cavity behind a central panel has free space, but its
        # short paths must lose to the room in front. Reverse UVs too.
        def box(low, high):
            x0,y0,z0 = low; x1,y1,z1 = high
            vertices = [(x,y,z) for x in (x0,x1) for y in (y0,y1) for z in (z0,z1)]
            faces = [(0,1,3,2), (4,6,7,5), (0,4,5,1), (2,3,7,6), (0,2,6,4), (1,5,7,3)]
            return np.asarray([[vertices[i] for i in tri] for a,b,c,d in faces for tri in ((a,b,c),(a,c,d))])

        for reverse in (False, True):
            data, groups, _ = geometry(1, reverse=reverse)
            # Depth is x; face points toward +z, cavity occupies x < .006.
            blockers = box((-.194,-.02,-.01), (.006,.12,.20))
            # Remove the near x wall: the central panel closes this cavity.
            blockers = np.concatenate((blockers[:2], blockers[4:]))
            panel = box((.006,-.02,-.001), (.013,.12,.20))
            tree = solid_tree(np.concatenate((data.pos, blockers, panel)))
            assert trim_narrow_charts(data, groups, tree) == (1, 1)
            assert data.pos[groups[1][0],...,0].min() > .012

        # A wholly enclosed face and a face beside a single inner-corner wall
        # keep their complete geometry.
        for enclosure in (box((-.01,-.01,-.01), (.03,.11,.03)),
                          box((.02,-1,-1), (.03,1,1))):
            data, groups, _ = geometry(1)
            assert trim_narrow_charts(data, groups, solid_tree(np.concatenate((data.pos, enclosure)))) == (1, 0)

        from narrow_charts import keeps_centres
        # Restoring the narrow span of a taper can lose centre texels.
        original = np.array([[[4.375,4], [4.625,4], [4.375,8]]])
        cropped = original.copy(); cropped[0,2,1] = 5
        assert not keeps_centres(original, cropped)
        data = shape_data([[[0,0], [1,0], [0,1]]])
        data.uv[...,1] = (4 + np.array([[0,0,1]])*4)/64
        groups = [{0: np.array([0])}, {}]
        from unittest.mock import patch
        with patch('narrow_charts.choose_strip', return_value=(.75, 1.)):
            assert trim_narrow_charts(data, groups, solid_tree(data.pos)) == (1, 0)
        assert len(data.pos) == 1, 'keep the taper when its centre texels would be lost'
        assert data.narrow_refused == 1, 'the bake log counts it'

        # Cutting the high-x end of a triangle shortens y. The second-axis
        # midpoint must be recomputed on that result, where it has a face.
        data = shape_data([[[0,0], [1,0], [0,1]]])
        groups = [{0: np.array([0])}, {}]
        calls = []
        def second_axis(score):
            calls.append(score(.5))
            return (.6, 1.) if len(calls) == 1 else (0., 1.)
        with patch('narrow_charts.choose_strip', side_effect=second_axis):
            trim_narrow_charts(data, groups, solid_tree(data.pos))
        assert len(calls) == 2 and calls[1] is not None

        # Border-adjacent float32 vertices used to append zero-area strips.
        collapsed = 0
        for offset in (0, 25, 100):
            for steps in range(-3, 4):
                border = np.float32(.33125)
                for _ in range(abs(steps)):
                    border = np.nextafter(border, np.float32(np.inf if steps > 0 else -np.inf))
                data = shape_data([[[0,0], [border,0], [1,1]],
                                   [[border,0], [1,0], [1,1]], [[0,0], [1,1], [0,1]]])
                data.pos += offset
                data.uv[...,1] = (4 + np.asarray([[[0,0], [border,0], [1,1]],
                    [[border,0], [1,0], [1,1]], [[0,0], [1,1], [0,1]]])[...,1]*4)/64
                raw = clip_strip(data.pos.astype(float), data.nor, data.uv.astype(float)*64,
                                 data.mat, 0, 0., .33125)[0].astype(np.float32)
                area = np.linalg.norm(np.cross(raw[:,1]-raw[:,0], raw[:,2]-raw[:,0]), axis=1)
                collapsed += np.count_nonzero(area <= 1e-12)
                groups = [{0: np.arange(len(data.pos))}, {}]
                with patch('narrow_charts.choose_strip', return_value=(0., .33125)):
                    trim_narrow_charts(data, groups, solid_tree(data.pos))
                assert np.isfinite(data.pos).all()
                assert (data.areas[groups[1][0]] > 1e-12).all()
        assert collapsed > 0, 'fixture must exercise triangles collapsed by float32'
        data, groups, tree = geometry(1)
        with patch('narrow_charts.choose_strip', return_value=(0., .33125)), patch(
                'narrow_charts.clip_strip', return_value=(np.zeros_like(data.pos), data.nor, data.uv*64, data.mat)):
            assert trim_narrow_charts(data, groups, tree) == (1, 0)
        assert len(data.pos) == 2 and not groups[1]
        # Times are printed, not limited: they depend on what else the PC does.
        benchmark_count = int(os.environ.get('NARROW_BENCHMARK_CHARTS', '2500'))
        for covered in (True, False):
            data, groups, tree = geometry(benchmark_count)
            if not covered:
                tree = solid_tree(data.pos)
            started = perf_counter()
            looked, moved = trim_narrow_charts(data, groups, tree)
            seconds = perf_counter()-started
            print(dict(seconds=seconds, chartsLookedAt=looked, chartsTrimmed=moved), flush=True)
            assert looked == benchmark_count and moved == (benchmark_count if covered else 0)
