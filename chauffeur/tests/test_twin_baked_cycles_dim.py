"""Calibrate compact bounced-light passes against a high-sample Cycles bake."""
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from baked_cycles_fixture import BAKER, fixture, launch, panel, source
from test_twin_baked_cycles_charts import placement, y_up

sys.path.insert(0, str(BAKER))


def check_cpu():
    import numpy as np
    from surface_samples import ChartCandidate, bounce_batches, bounce_visibility, rim_level

    mask = np.ones((50, 47), bool)
    mask[18:30, 19:30] = False
    raw = np.full(mask.shape + (3,), .05, np.float32)
    raw[~mask] = 0
    covered = np.ones_like(mask)
    rim = mask & ~np.lib.stride_tricks.sliding_window_view(np.pad(mask, 2), (5, 5)).all(axis=(-2, -1))
    clean = raw.copy()
    darkened = ~np.lib.stride_tricks.sliding_window_view(np.pad(mask, 6), (13, 13)).all(axis=(-2, -1))
    clean[darkened] *= .7
    clean[~mask] = .02
    rim_level(clean, raw, covered)
    np.testing.assert_allclose(clean[rim], .05, rtol=.02)
    np.testing.assert_array_equal(clean[~mask], 0)
    clean = raw.copy()
    clean[rim] *= .5
    rim_level(clean, clean.copy(), covered)
    np.testing.assert_allclose(clean[rim], .025, rtol=.02)

    def candidate(chart, texels, error):
        return ChartCandidate(chart, texels, texels, error, 0)

    noisy = [.04, .03, .02]
    rows = [candidate(i, 150_000, error) for i, error in enumerate(noisy)]
    assert bounce_batches(rows[::-1], indirect=False) == (320, [0, 1, 2])
    # What does not fit is the least visible, and one chart does not decide for all.
    rows.append(candidate(3, 150_000, .001))
    assert bounce_batches(rows[::-1], indirect=False) == (320, [0, 1, 2])
    assert bounce_batches([candidate(1, 2000, .0101), candidate(2, 400_000, .01)], indirect=False)[1] == [1, 2]
    assert bounce_batches([candidate(4, 630_000, .01)], indirect=False) == (0, [])
    samples, ids = bounce_batches([candidate(5, 560_000, .01)], indirect=False)
    assert (samples, ids) == (256, [5]), (samples, ids)
    assert bounce_batches([candidate(7, 1500, 0)], indirect=True) == (0, [])
    assert bounce_visibility(raw, raw, covered) == 0
    assert bounce_visibility(raw * .01, raw * .02, covered) == 0
    noise = np.random.default_rng(2).uniform(.4, 1.6, mask.shape)[..., None]
    assert bounce_visibility(raw * noise, raw, covered) > 0

    # Light that few paths reach: no black texels, no lifted neighbours.
    def level(rgb):
        return 255 * (rgb[..., 0] / (rgb[..., 0] + .18))**(1 / 2.2)

    random = np.random.default_rng(3)
    whole = np.ones((100, 100), bool)
    whole[40:60, 40:60] = False
    everywhere = np.ones_like(whole)
    flat = np.full(whole.shape + (3,), .02, np.float32)
    # .2 and .4 are what charts with .05 paths a texel at 64 samples get from 256 and 512.
    for paths, limit in ((.2, 16), (.4, 10), (1, 6), (2, 4), (5, 3)):
        sparse = np.repeat(random.poisson(paths, whole.shape)[..., None] * whole[..., None] * .02 / paths, 3, 2).astype(np.float32)
        clean = flat.copy()
        rim_level(clean, sparse, everywhere)
        # Only the edge of the unlit block may be a few texels off.
        assert np.mean(clean[whole] == 0) < .005, (paths, np.mean(clean[whole] == 0))
        np.testing.assert_array_equal(clean[:36] > 0, True)
        np.testing.assert_array_equal(clean[64:] > 0, True)
        error = level(clean)[whole] - level(flat)[whole]
        assert np.sqrt(np.mean(error[clean[whole][..., 0] > 0]**2)) < limit, (paths, np.sqrt(np.mean(error[clean[whole][..., 0] > 0]**2)))
        np.testing.assert_array_equal(clean[45:55, 45:55], 0)
    # Sparse and dense light on one wall, and unlit strips at its border.
    mixed = np.repeat(np.where(np.arange(100) < 50, random.poisson(.4, whole.shape) / .4, random.poisson(8, whole.shape) / 8)[..., None] * .02, 3, 2).astype(np.float32)
    mixed[:, 97:] = 0
    clean = flat.copy()
    rim_level(clean, mixed, everywhere)
    np.testing.assert_array_equal(clean[:, :97] > 0, True)
    np.testing.assert_array_equal(clean[2:-2, 97:], 0)
    assert bounce_batches([], indirect=False) == (0, [])
    # The mottling of one path in twenty texels is the worst of all, not a clean chart.
    sparse = np.repeat(random.poisson(.05, whole.shape)[..., None] * .4, 3, 2).astype(np.float32)
    assert bounce_visibility(sparse, flat, everywhere) > bounce_visibility(raw * noise, raw, covered)
    # A denoised halo beside a hard shadow edge is no sparse light.
    half = flat.copy()
    half[:, 50:] = 0
    halo = half.copy()
    halo[:, 50:53] = .01
    assert bounce_visibility(half, halo, everywhere) == 0
    # One stray path, 50 times too bright: 63 levels without the cap.
    stray = np.full((40, 40, 3), .05, np.float32)
    stray[0, 20] = 2.5
    clean = np.full_like(stray, .05)
    rim_level(clean, stray, np.ones((40, 40), bool))
    assert level(clean).max() - level(np.full((1, 1, 3), .05))[0, 0] < 30, level(clean).max()

    print('Dim chart budget, visibility and rim checks passed.')


def measure_shelf(folder):
    import numpy as np
    from bake_layers import CyclesBake, SceneExport
    from pack_layers import pack_layer
    from surface_samples import display, rect_slice

    shelf = panel(0, 0, 0, .6, down=True)
    shelf[..., 2] *= 2 / 3
    reflector = panel(0, -2.2, 0, .2)
    data = SceneExport(fixture(folder, 'shelf underside', shelf, [(0, 4, 4, 30)], blockers=reflector))
    data.uv[:2, :, 1] = (data.uv[:2, :, 1] - 4 / 64) * (2 / 3) + 4 / 64
    chart = data.info['charts'][0]
    chart['rect'][3] = 24
    bake = CyclesBake(data)
    albedo, covered = bake.surface(1, 'color')
    region = rect_slice(chart)
    lit = covered[region]
    assert 570 <= np.count_nonzero(lit) <= 660
    spot = source([0, -.5, 0], 100, axis=[0, -1, 0], inner=.975, outer=.88)
    bake.light('lamp', dict(samples=[spot]))

    cycles = bake.scene.cycles
    seed = cycles.seed
    cycles.seed = seed ^ 128
    reference, _ = bake.surface(4096, indirect=True)
    cycles.seed = seed
    level = float(reference[region][lit].mean())
    assert .02 <= level <= .1, level
    # With one chart of this size, the previous sampler always used 512.
    with patch('bake_layers.chart_batches', return_value=([(512, [0])], 0)):
        before, _ = bake.surface_layer('shelf at 512 samples', albedo, indirect=True)
    after, _ = bake.surface_layer('shelf', albedo, indirect=True)
    stats = bake.last_surface_resample
    repeat, _ = bake.surface_layer('shelf repeat', albedo, indirect=True)
    packed, repeated = pack_layer(after), pack_layer(repeat)
    assert packed[:3] == repeated[:3] and packed[3].tobytes() == repeated[3].tobytes()

    def blotch(values):
        error = 255 * (display(values[region]) - display(reference[region])).mean(axis=-1)
        # Average overlapping patches wholly inside the chart. This keeps
        # spatially coherent error and suppresses single-texel sampling grain.
        windows = np.lib.stride_tricks.sliding_window_view(error, (7, 7))
        inside = np.lib.stride_tricks.sliding_window_view(lit, (7, 7)).all(axis=(-2, -1))
        return float(np.sqrt(np.mean(windows[inside].mean(axis=(-2, -1))**2)))

    old, new = blotch(before), blotch(after)
    print(json.dumps(dict(check='lamp bounce shelf blotch', texels=int(lit.sum()), level=level, before=old, after=new,
                          **stats)), flush=True)
    assert stats['passes'] and stats['passes'][0]['samples'] > 512, stats
    assert new <= .5 * old, (old, new)


def calibrate(folder):
    import numpy as np
    from bake_layers import CyclesBake, ReadbackError, SceneExport
    from pack_layers import pack_layer
    from surface_samples import rect_slice

    turn, shift = placement()

    def scene(name, covered_wall, *, reflective=True):
        wall = panel(0, 0, 0, 1)
        small = panel(1.3, 0, .3, .15)
        blockers = [panel(0, 2.2, 0, .36, down=True)] if reflective else []
        if covered_wall:
            blockers.append(panel(-.46, .002, 0, .30))
        path = fixture(folder, name, np.concatenate([wall, small]), [(0, 3, 3, 46), (2, 54, 4)],
                       blockers=np.concatenate(blockers))
        data = SceneExport(path)
        data.pos = (data.pos.astype(np.float64) @ turn.T + shift).astype(np.float32)
        return CyclesBake(data)

    def lamp(strength, *, bounce=True):
        spot = dict(axis=y_up(turn @ [0, 0, 1]), inner=.975, outer=.88) if bounce else {}
        position = [0, 0, .5] if bounce else [0, 0, 1.6]
        return source(y_up(turn @ position + shift), strength, **spot)

    def compare(bake, name, albedo, *, indirect=False, check_failure=False):
        base_reads, small_reads = [], []
        surface, compact = bake.surface, bake._compact_surface

        def capture_surface(*args, **kwargs):
            values, mask = surface(*args, **kwargs)
            base_reads.append((values.copy(), mask.copy()))
            return values, mask

        def capture_compact(*args, **kwargs):
            result = compact(*args, **kwargs)
            if not kwargs.get('split'):
                values, mask, packed = result
                small_reads.append((values.copy(), mask.copy(), packed))
            return result

        started = perf_counter()
        with patch.object(bake, 'surface', side_effect=capture_surface), \
                patch.object(bake, '_compact_surface', side_effect=capture_compact):
            after, actual = bake.surface_layer(name, albedo, indirect=indirect)
        stats = bake.last_dim_resample.copy()
        print(json.dumps(dict(check=name, layerSeconds=perf_counter()-started, **stats)), flush=True)

        # Reuse the actual 64-sample images and small-chart reads so the
        # comparison isolates chart replacement from GPU summation order.
        def replay(fail=False):
            small = iter(small_reads)

            def replay_compact(*args, **kwargs):
                if kwargs.get('split'):
                    raise ReadbackError('Optional target readback failed.')
                values, mask, packed = next(small)
                return values.copy(), mask.copy(), packed

            with patch.object(bake, 'surface', side_effect=[(values.copy(), mask.copy()) for values, mask in base_reads]), \
                    patch.object(bake, '_compact_surface', side_effect=replay_compact):
                if fail:
                    return bake.surface_layer('fallback', albedo, indirect=indirect)
                with patch.object(bake, '_resample_dim_surface', return_value=set()):
                    return bake.surface_layer('baseline', albedo, indirect=indirect)

        before, covered = replay()
        if check_failure:
            fallback, _ = replay(fail=True)
            assert bake.last_dim_resample['failedPasses'] == 1
            np.testing.assert_array_equal(fallback, before)
        np.testing.assert_array_equal(actual, covered)
        small = rect_slice(bake.data.info['charts'][1])
        np.testing.assert_array_equal(before[small], after[small])
        return before, after, covered, stats

    def reference(bake, indirect=False):
        cycles = bake.scene.cycles
        seed = cycles.seed
        try:
            cycles.seed = seed ^ 128
            return bake.surface(4096, indirect=indirect)[0]
        finally:
            cycles.seed = seed

    def code(rgb):
        level = np.maximum(rgb.mean(axis=-1), 0)
        return 255 * (level / (level + .18))**(1 / 2.2)

    def blur(values, sigma, lit):
        radius = int(3 * sigma + .5)
        offsets = np.arange(-radius, radius + 1) / sigma
        weights = np.exp(-.5 * offsets**2)

        def filtered(image):
            for axis in (0, 1):
                image = np.apply_along_axis(lambda row: np.convolve(np.pad(row, radius), weights, 'valid'),
                                            axis, image)
            return image

        return filtered(values * lit) / np.maximum(filtered(lit), 1e-10)

    bake = scene('dim room', False)
    spot = lamp(50)  # Lamps keep half of their bounced light.
    bake.light('lamp', dict(id='bounce', samples=[spot]))
    albedo, _ = bake.surface(1, 'color')
    wall = rect_slice(bake.data.info['charts'][0])
    ref = reference(bake, indirect=True)[wall]
    before, after, covered, stats = compare(bake, 'bounce only wall', albedo, indirect=True, check_failure=True)
    lit = covered[wall] & (ref.mean(axis=-1) > 0)
    interior = np.zeros_like(lit)
    interior[7:-7, 7:-7] = lit[7:-7, 7:-7]
    level = float(ref[interior].mean())
    assert .02 <= level <= .1, level

    def blotch(rgb):
        error = code(rgb[wall]) - code(ref)
        band = blur(error, 3, lit) - blur(error, 8, lit)
        return float(np.sqrt(np.mean(band[interior]**2)))

    old, new = blotch(before), blotch(after)
    print(json.dumps(dict(check='blotch error', level=level, before=old, after=new)), flush=True)
    assert new <= .65 * old, (old, new)
    assert stats['charts'] == 1, stats
    first = after

    bake.light('lamp', dict(id='below floor', samples=[lamp(.005)]))
    before, after, _, stats = compare(bake, 'below floor', albedo)
    assert stats['samples'] == 0
    np.testing.assert_array_equal(before, after)
    bake.light('lamp', dict(id='bounce', samples=[spot]))
    again, _ = bake.surface_layer('bounce after another lamp', albedo, indirect=True)
    np.testing.assert_array_equal(again[wall], first[wall])
    first_packed, again_packed = pack_layer(first), pack_layer(again)
    assert first_packed[:3] == again_packed[:3]
    np.testing.assert_array_equal(first_packed[3], again_packed[3])

    bake = scene('dim room with furniture', True)
    bake.light('lamp', dict(id='bounce', samples=[spot]))
    albedo, _ = bake.surface(1, 'color')
    ref = reference(bake)[wall]
    before, after, covered, _ = compare(bake, 'furniture rim', albedo)
    lit = covered[wall] & (ref.mean(axis=-1) > 0)
    deep = np.lib.stride_tricks.sliding_window_view(np.pad(lit, 2), (5, 5)).all(axis=(-2, -1))
    rim = lit & ~deep

    def rim_error(rgb):
        return float(np.abs(blur(code(rgb[wall]) - code(ref), 1, lit)[rim]).mean())

    dark = covered[wall] & ~lit
    old, new = rim_error(before), rim_error(after)
    print(json.dumps(dict(check='rim error', before=old, after=new, dark=int(dark.sum()))), flush=True)
    assert dark.any() and new <= .6 * old, (dark.sum(), old, new)
    np.testing.assert_array_equal(after[wall][dark], 0)

    bounce, direct = spot, lamp(1.4, bounce=False)
    bake.light('lamp', dict(id='direct plus bounce', samples=[bounce, direct]))
    reference_mixed = reference(bake)[wall]
    _, mixed, _, stats = compare(bake, 'mixed shadow', albedo)
    assert stats['charts'] == 1, stats

    def edge(rgb):
        profile = rgb[19:31, 11:33].mean(axis=(0, 2))
        low, high = profile[:5].mean(), profile[-5:].mean()
        right = int(np.flatnonzero(profile >= .5 * (low + high))[0])
        assert right > 0 and high > low
        step = (high + low) / 2 - profile[right-1]
        return right - 1 + step / (profile[right] - profile[right-1]), high - low

    expected, actual = edge(reference_mixed), edge(mixed[wall])
    print(json.dumps(dict(check='direct shadow', reference=expected, actual=actual), default=float), flush=True)
    np.testing.assert_allclose(actual, expected, rtol=.05)
    bake = scene('direct light only', True, reflective=False)
    albedo, _ = bake.surface(1, 'color')
    bake.light('lamp', dict(id='direct only', samples=[direct]))
    # A point source, as the grain of a soft shadow can rightly start a pass.
    bake.lights[0].data.shadow_soft_size = 0
    before, after, _, stats = compare(bake, 'direct only', albedo)
    assert stats['samples'] == 0
    np.testing.assert_array_equal(before, after)


if __name__ == '__main__':
    if '--' in sys.argv:
        folder = Path(sys.argv[-1])
        measure_shelf(folder)
        calibrate(folder)
    else:
        check_cpu()
        launch(__file__)
