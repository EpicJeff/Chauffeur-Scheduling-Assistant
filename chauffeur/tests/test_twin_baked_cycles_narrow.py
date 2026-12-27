"""A recessed 19 mm door reveal compared with its visible 6 mm at high density."""
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baked_cycles_fixture import BAKER, fixture, launch, panel, source
sys.path.insert(0, str(BAKER))


def measure(folder):
    import numpy as np
    from bake_layers import CyclesBake, SceneExport, check_chart_coverage
    from pack_layers import fill_gutter, pack_layer, detail_ratio, receiver_copy_map, copy_receivers

    def box(low, high):
        vertices = [(x,y,z) for x in (low[0],high[0]) for y in (low[1],high[1]) for z in (low[2],high[2])]
        faces = [(0,1,3,2), (4,6,7,5), (0,4,5,1), (2,3,7,6), (0,2,6,4), (1,5,7,3)]
        return np.asarray([[vertices[i] for i in tri] for a,b,c,d in faces for tri in ((a,b,c),(a,c,d))])

    def scene(name, reference=False, cavity=False, reverse=False):
        depth = .006 if reference else .019
        side = panel(0, 0, depth/2, depth/2, down=True)
        side[..., 0] *= .3 / depth
        wide = panel(1, 0, .1, .15, down=True)
        blocker = panel(0, -.003, .106, .1)
        blocker[..., 0] *= 3
        if cavity:
            blocker = np.concatenate((box((-.18,-.203,.006), (.18,.001,.013)),
                                      box((-.18,-.203,.013), (.18,.001,.213))))
        faces = np.concatenate((side, wide, blocker))
        data = SceneExport(fixture(folder, name, faces[:4], [(0, 4, 4, 4), (2, 40, 4, 4)],
                                   blockers=faces[4:]))
        # Fixture inputs use Blender axes here; lights below use export axes.
        data.pos[:] = faces
        u = (faces[:2, :, 2] / depth)
        if reverse:
            u = 1-u
        v = (faces[:2, :, 0] + .15) / .3
        width = 24 if reference else .019 * 4 / .3048
        data.uv[:2, :, 0] = (4 + (0 if reference else .5-width/2) + u*width) / 64
        data.uv[:2, :, 1] = (4 + v*4) / 64
        data.info['charts'][0]['rect'] = [2, 2, 28 if reference else 6, 8]
        if not reference:
            data.info['charts'].append(dict(id=2, page=0, rect=[18, 2, 6, 8]))
            data.info['receiverCopies'] = [
                [2, 0, (uv + [16/64, 0]).ravel().tolist(), uv.ravel().tolist()]
                for uv in data.uv[:2].copy()]
        return data

    def read(data, old=False):
        original = data.uv.copy()
        import copy
        copies = copy.deepcopy(data.info.get("receiverCopies", []))
        if old:
            with patch('bake_layers.trim_narrow_charts', return_value=(0, 0)):
                bake = CyclesBake(data)
        else:
            bake = CyclesBake(data)
        assert data.info.get("receiverCopies", []) == copies
        assert data.required_charts() == ({0, 1, 2} if copies else {0, 1})
        bake.light('lamp', dict(samples=[source([0, -.5, 1], 10)]))
        albedo, mask = bake.surface(1, 'color')
        fine_albedo, fine_mask = bake.surface(1, 'color', high=True)
        for coverage, factor in ((mask, 1), (fine_mask, 2)):
            check_chart_coverage(data.info['charts'], coverage, {0, 1}, factor)
        light, covered = bake.surface_layer('door', albedo)
        np.testing.assert_array_equal(mask, covered)
        # Compact passes re-use the clipped geometry; they must cover exactly
        # the same coarse texels, and the wide comparison must be untouched.
        np.testing.assert_array_equal(data.uv[:len(original)], original)
        fine, fine_covered = bake.surface_layer('door detail', fine_albedo, high=True)
        np.testing.assert_array_equal(fine_mask, fine_covered)
        coarse = light.copy()
        fill_gutter(coarse, mask, data.info['charts'])
        fill_gutter(fine, fine_mask, data.info['charts'], factor=2)
        detail = detail_ratio(fine, coarse, fine_mask, data.info['charts'], clamp=False)
        region = np.s_[0, 9:15, 8:10]
        ratios = detail[region][fine_mask[region]]
        if not old and len(data.pos) > len(original):
            print(dict(stripDetailMin=float(ratios.min()), stripDetailMax=float(ratios.max())), flush=True)
            np.testing.assert_allclose(ratios, 1, atol=.25)
        if copies:
            for rgb, coverage, factor in ((light, mask, 1), (fine, fine_mask, 2)):
                copied_coverage, mapping = receiver_copy_map(data.info['receiverCopies'], data.info['charts'], coverage, factor)
                assert mapping is not None
                transferred = rgb.copy()
                copy_receivers(transferred, mapping)
                destination = transferred.reshape(-1,3)[mapping[0]]
                assert destination.min() > 0
                source_region = np.s_[0, 4*factor:8*factor, 4*factor:5*factor]
                np.testing.assert_allclose(destination.mean(), rgb[source_region][coverage[source_region]].mean(), rtol=.15)
                check_chart_coverage(data.info['charts'], copied_coverage, {0,1,2}, factor)
        fill_gutter(light, mask, data.info['charts'])
        scale, _, _, packed = pack_layer(light, power=5)
        # Decode the stored byte codes, rather than comparing only float reads.
        decoded = (packed.astype(float)/255)**5 * scale
        def level(x, width):
            region = np.s_[0, 4:8, x:x+width]
            return float(light[region][mask[region]].mean())
        width = 24 if data.info['charts'][0]['rect'][2] == 28 else 2
        region = np.s_[0, 4:8, 4:4+width]
        # This fixture fits in its sole 64x64 stored tile.
        stored = float(decoded[4:8, 4:4+width][mask[region]].mean())
        return stored, level(40, 4), mask, fine_mask, scale, packed

    old, wide_old, old_mask, old_fine, _, _ = read(scene('middle'), old=True)
    actual, wide, mask, fine_mask, scale, packed = read(scene('exposed'))
    expected = read(scene('reference', True))[0]
    print(dict(old=old, exposed=actual, reference=expected, wide=wide, wideOld=wide_old), flush=True)
    np.testing.assert_array_equal(mask, old_mask)
    np.testing.assert_array_equal(fine_mask, old_fine)
    np.testing.assert_allclose(wide, wide_old, rtol=.01)
    again, _, again_mask, again_fine, again_scale, again_packed = read(scene('repeat'))
    np.testing.assert_allclose(scale, again_scale, rtol=1e-4)
    np.testing.assert_allclose(packed.astype(int), again_packed.astype(int), atol=1)
    np.testing.assert_array_equal(mask, again_mask)
    np.testing.assert_array_equal(fine_mask, again_fine)
    assert old < .75 * expected, 'fixture must fail with the middle-depth rule'
    assert abs(actual/expected - 1) <= .25, (actual, expected)

    for reverse in (False, True):
        data = scene(f'cavity-{reverse}', cavity=True, reverse=reverse)
        measured, _, cavity_mask, cavity_fine, _, _ = read(data)
        reference = read(scene(f'cavity-reference-{reverse}', reference=True, cavity=True, reverse=reverse))[0]
        print(dict(cavityReverse=reverse, exposed=measured, reference=reference), flush=True)
        assert abs(measured/reference - 1) <= .25, (measured, reference)
        new = data.narrow_replacements[0]
        assert data.pos[new,...,2].max() < .007, 'the room-facing end is measured'
        np.testing.assert_array_equal(cavity_mask, old_mask)
        np.testing.assert_array_equal(cavity_fine, old_fine)


if __name__ == '__main__':
    if '--' in sys.argv:
        measure(Path(sys.argv[-1]))
    else:
        launch(__file__, timeout=300)
