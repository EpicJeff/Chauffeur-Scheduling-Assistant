"""Measure compact chart resampling and finite-range lights in Cycles."""
from functools import partial
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baked_cycles_fixture import BAKER, fixture, launch, panel, source

sys.path.insert(0, str(BAKER))


def chart_error(need):
    from surface_samples import BASE_SAMPLES, MIN_DISPLAY_ERROR

    return (BASE_SAMPLES + need) / BASE_SAMPLES * (.75 * MIN_DISPLAY_ERROR)**2


def sample_budget():
    from itertools import permutations
    from surface_samples import ChartCandidate, chart_batches

    def row(chart_id, need, texels=20, *, bake_texels=None, setup=0):
        return ChartCandidate(chart_id, texels, texels if bake_texels is None else bake_texels,
                              chart_error(need), setup)

    candidates = [row(1, 511), row(2, 513), row(3, 2047), row(4, 2049), row(0, 511, 600), row(5, 20_000)]
    assert chart_batches(candidates) == ([(512, [0, 1]), (2048, [2, 3]), (8192, [4, 5])], 0)
    assert chart_batches([]) == ([], 0)

    # The first chart wins on error times area, even with lower error per texel.
    # Equal gains are decided by id. Chart 2 can only rise partway, and charts
    # 3 and 4 keep their floors. Charge both target setup and bake area.
    candidates = [row(1, 4096, 100, bake_texels=130_000, setup=20_000_000),
                  row(2, 8192, 40, bake_texels=150_000, setup=20_000_000),
                  row(3, 8192, 40, bake_texels=150_000, setup=20_000_000),
                  row(4, 8192, 30, bake_texels=150_000, setup=20_000_000)]

    def allocation(candidates, passes):
        rows = {row.id: row for row in candidates}
        ids = [i for _, batch in passes for i in batch]
        assert len(ids) == len(set(ids))
        assert [tier for tier, _ in passes] == sorted({tier for tier, _ in passes})
        assert all(batch == sorted(batch) for _, batch in passes)
        cost = sum(samples * rows[i].bake_texels + rows[i].setup_cost for samples, batch in passes for i in batch)
        assert cost <= (24 - .75 - 1.75 * len(passes)) * 90_000_000
        return len(candidates) - len(ids)

    for order in permutations(candidates):
        passes, over_budget = chart_batches(order)
        assert (passes, over_budget) == ([(512, [3, 4]), (2048, [2]), (8192, [1])], 3)
        assert allocation(candidates, passes) == 0

    # A new pass that looks cheap on rays alone must still pay dispatch.
    first = row(0, 4096, 100, bake_texels=200_000)
    costly = row(1, 512, bake_texels=1, setup=150_000_000)
    assert chart_batches([first, costly]) == ([(512, [1]), (2048, [0])], 1)
    # The last promotion closes the floor, refunding its dispatch and the
    # chart's lower-tier work. Here the top tier fits by less than either cost.
    assert chart_batches([row(0, 4096, bake_texels=236_000)]) == ([(8192, [0])], 0)
    # A floor that does not fit leaves room for a cheaper one later in the order.
    costly = row(1, 500, 100, bake_texels=1, setup=1_940_000_000)
    assert chart_batches([row(0, 500, bake_texels=1), costly]) == ([(512, [0])], 1)
    # When either floor can fit by itself, the higher gain wins even when
    # its id is higher, and equal gains favor the lower id.
    floor_limited = [row(i, 500, texels, setup=1_000_000_000)
                     for i, texels in enumerate((10, 20, 20))]
    for order in permutations(floor_limited):
        assert chart_batches(order) == ([(512, [1])], 2)

    # Too noisy to show its samples even at the top tier, a chart rises after
    # those that can, whatever its gain. A tiny chart shows them at any noise.
    hopeless = [row(i, 40_000, 1000, bake_texels=100_000) for i in range(2)]
    passing = [row(i, 6000, 100, bake_texels=100_000) for i in range(2, 4)]
    assert chart_batches(hopeless + passing) == ([(512, [0, 1]), (8192, [2, 3])], 2)
    tiny = [row(i, 40_000, 36, bake_texels=100_000) for i in range(2, 4)]
    assert chart_batches(hopeless + tiny) == ([(512, [0, 1]), (8192, [2, 3])], 2)
    larger = [row(i, 40_000, 37, bake_texels=100_000) for i in range(2, 4)]
    assert chart_batches(hopeless + larger) == ([(512, [2, 3]), (8192, [0, 1])], 2)

    def review_row(chart_id, old_need, texels, *, bake_texels=None, setup=0):
        return ChartCandidate(chart_id, texels, texels if bake_texels is None else bake_texels,
                              old_need * (3 / 255)**2 / 64, setup)

    large = [review_row(i, 9000, 1000) for i in range(300)]
    mixed = []
    for i in range(1500):
        texels = 30 + 73 * i % 1171
        slots = 2 if i % 7 == 0 else 1
        mixed.append(review_row(i, 500 + 251 * i % 8501, texels, bake_texels=slots * texels, setup=4096))
    cases = [
        ('300 at 1000 texels', large),
        ('300 at 1000 plus 200 at 30', large + [review_row(i, 9000, 30) for i in range(300, 500)]),
        ('600 at 500 texels', [review_row(i, 3000, 500) for i in range(600)]),
        ('1500 mixed', mixed),
    ]
    for name, candidates in cases:
        passes, over_budget = chart_batches(candidates)
        left_out = allocation(candidates, passes)
        counts = {samples: len(ids) for samples, ids in passes}
        assert left_out == 0 and counts[8192] > 0 and over_budget > 0, (name, counts, over_budget)
        assert chart_batches(candidates[::-1]) == (passes, over_budget)
        print(f'{name}: by tier {counts}, left out {left_out}, below target {over_budget}')
    print('Small chart sample tiers, priority, floor and budget checks passed.')


def pooled_tiers():
    import numpy as np
    from surface_samples import (BASE_SAMPLES, DISPLAY_FLOOR, GRAIN_LIMIT, MIN_DISPLAY_ERROR,
                                 ChartCandidate, chart_batches, use_pooled)

    rng = np.random.default_rng(50)
    texels, draws = 640, 300
    pattern = np.sin(np.arange(texels) * (2 * np.pi / texels)) * (3 * np.sqrt(2) / 255)

    def linear(level):
        return np.repeat(np.square(level + np.sqrt(DISPLAY_FLOOR))[:, None], 3, axis=1)

    clean = linear(.5 + pattern)
    for need in (500, 520, 2000, 2100, 5000, 8000):
        error = chart_error(need)
        (samples, _), = chart_batches([ChartCandidate(0, texels, texels, error, 0)])[0]
        shown = grain_only = 0
        for _ in range(draws):
            base = rng.normal(.5, np.sqrt(error), texels)
            extra = rng.normal(.5, np.sqrt(error * BASE_SAMPLES / samples), texels)
            pooled = use_pooled(clean, linear(base), linear(extra), samples)
            shown += pooled
            grain = np.square(base - extra) * BASE_SAMPLES * samples / (BASE_SAMPLES + samples)**2
            grain_only += (not pooled and grain.mean() <= MIN_DISPLAY_ERROR**2
                           and grain.max() > GRAIN_LIMIT * MIN_DISPLAY_ERROR**2)
        print(f'Gaussian need {need}: tier {samples}, shown {shown}/{draws}, grain-only rejection {grain_only}')
        assert shown >= .94 * draws, (need, samples, shown)


def packing():
    import numpy as np
    from surface_samples import pack_rects, rect_slice, use_pooled

    # Grain shows on anything larger than a few texels, so there the samples
    # only correct the denoised light, unless they have no visible grain.
    def direct(light, noise, denoised):
        noisy = light * (1 + noise * np.where(np.arange(len(light)) % 2, 1, -1))[:, None]
        return use_pooled(denoised, noisy, light, 512)

    flat = np.full((64, 3), .2)
    assert direct(flat[:36], .3, flat[:36] * 1.5)
    assert not direct(flat, .3, flat * 1.5)
    assert direct(flat, .01, flat * 1.5)
    # The correction cannot rebuild an edge or change a level by 4 times.
    assert direct(flat, .3, flat * 4)
    edge = flat * (np.arange(64) % 8 > 3)[:, None]
    smeared = np.stack([np.convolve(row, np.ones(5) / 5, 'same') for row in np.pad(
        edge[:, 0].reshape(8, 8), ((0, 0), (2, 2)), 'edge')])[:, 2:-2].reshape(-1, 1).repeat(3, 1)
    assert direct(edge, .3, smeared)
    assert direct(flat, .3, flat * 0), 'there is no light to scale'
    # One stray bright path is a spot on the wall, not proof of missing light.
    for level in (.1, 0.):
        wall = np.full((400, 3), level)
        stray = wall.copy()
        stray[7] += .2
        assert not use_pooled(wall + 1e-4, wall, stray, 512)
    # A small bright spot in both passes is real, if the denoiser smears it.
    room = np.full((30, 30), .05)
    room[10:12, 10:12] = 1.5
    blurred = room.copy()
    blurred[9:13, 9:13] = room[9:13, 9:13].mean()
    speckle = np.where(np.indices(room.shape).sum(0) % 2, 1.15, .85)
    spot, blurred, first = (np.repeat(x.reshape(-1, 1), 3, 1) for x in (room, blurred, room * speckle))
    assert use_pooled(blurred, first, spot, 512)
    # The same with noise in both passes and a spot the denoiser removed.
    rng = np.random.default_rng(1)
    def draw(light, samples, noise=.3):
        shape = samples / 64 / noise**2
        return np.repeat((light * rng.gamma(shape, 1 / shape, light.shape)).reshape(-1, 1), 3, 1)
    for level in (.05, .002, 0.):
        room[room < 1] = level
        kept = sum(use_pooled(np.full_like(spot, level), draw(room, 64), draw(room, 512), 512) for _ in range(40))
        assert kept >= 38, (level, kept)
    # A strong stray path must not set the level the denoised light is judged at.
    wall = np.full((14, 14), .05)
    for _ in range(40):
        stray = draw(wall, 512, .15)
        stray[7] = 5
        assert not use_pooled(np.full((196, 3), .05), draw(wall, 64, .15), stray, 512)

    charts = [dict(id=i, page=i // 4, rect=[32 * (i % 2), 32 * (i % 4 // 2), 28, 30])
              for i in range(13)]
    size, packed = pack_rects(charts, 64)
    assert size == 64 and max(chart['page'] for chart in packed) > 0
    # Rounding can cover one row past a rect, which must not be a neighbour's.
    owner = np.zeros((4, size + 1, size + 1), int)
    for target in packed:
        x, y, w, h = target['rect']
        assert x + w <= size and y + h <= size
        owner[target['page'], y:y+h+1, x:x+w+1] += 1
    assert owner.max() == 1
    assert pack_rects([dict(id=0, page=0, rect=[0, 0, 64, 64])], 64)[1][0]['rect'] == (0, 0, 64, 64)
    original = np.arange(4 * 64**2).reshape(4, 64, 64)
    compact = np.full((4, size, size), -1)
    restored = np.full_like(original, -1)
    for chart, target in zip(charts, packed):
        region = compact[rect_slice(target)]
        assert (region == -1).all()
        region[:] = original[rect_slice(chart)]
    for chart, target in zip(charts, packed):
        restored[rect_slice(chart)] = compact[rect_slice(target)]
        np.testing.assert_array_equal(restored[rect_slice(chart)], original[rect_slice(chart)])


def vertical(x, y, z, radius, right=True):
    return panel(0, x, 0, radius, down=not right)[..., [1, 2, 0]] + [0, y, z]


def placement():
    """Turn the room off the axes, as in a real house. Positions then round,
    and a copy of a surface can lie a hair behind the surface itself."""
    import numpy as np
    a, b = -.37, .21
    turn = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    tilt = np.array([[np.cos(b), -np.sin(b), 0], [np.sin(b), np.cos(b), 0], [0, 0, 1]])
    return turn @ tilt, np.array([13.7, 2.9, -8.3])


def y_up(point):
    # Meshes are already in Blender's axes, lights still come in the export's.
    return [float(point[0]), float(point[2]), -float(point[1])]


def bounce_scene(folder):
    import numpy as np
    from bake_layers import SceneExport

    surfaces, specs, uv, ids = [], [], [], []
    for i in range(63):
        width = (1, 2, 3, 4, 5, 6)[i % 6] if i < 60 else (4, 4, 36)[i - 60]
        page, slot = divmod(i, 25)
        x, y = 2 + (slot % 5) * 12, 2 + (slot // 5) * 12
        if i == 62:
            page, x, y = 3, 3, 3
        coords = range(width) if i in (5, 11, 17) else (0,)
        step = 1 if i in (5, 11, 17) else width
        cy, cz = (i // 9 - 3) * .027, (i % 9 - 4) * .027
        for row in coords:
            for col in coords:
                if step == 1 and 1 <= row <= 4 and 1 <= col <= 4:
                    continue
                surfaces.extend(vertical(2.5, cy + .023 * ((col + step / 2) / width - .5),
                                         cz + .023 * ((row + step / 2) / width - .5),
                                         .0115 * step / width, right=i == 60))
                texels = np.array([[[0, 0], [0, 1], [1, 1]], [[0, 0], [1, 1], [1, 0]]])
                # Real charts start on integer texel edges, where rounding
                # decides whether Cycles covers an extra row and column. Keep
                # some of those, and inset the others to hold their size.
                local = texels * step + [col, row]
                inset = 0 if i % 6 in (1, 3) else .2
                uv.extend((local * (1 - 2 * inset / width) + [x + inset, y + inset]) / 64)
                ids.extend([(i, page)] * 2)
        specs.append(dict(id=i, page=page, rect=[x-2, y-2, width+4, width+4]))
    # Sun along +x lights the diffuse reflector. The receiver wall is measured
    # with the indirect pass, so its light must have bounced off that reflector.
    scene = SceneExport(fixture(folder, 'bounce wall', surfaces, [], blockers=vertical(0, 0, 0, .59)))
    scene.info.update(charts=specs, pages=4, receiverOnly=2)
    scene.pages = 4
    # Receiver-only triangles come last in the export. Move the small
    # receiver there and keep the >1200-texel comparison chart ordinary.
    order = np.r_[np.arange(len(ids) - 4), np.arange(len(ids) - 2, len(ids)),
                  np.arange(len(ids) - 4, len(ids) - 2)]
    for values in (scene.pos, scene.nor, scene.areas):
        values[:len(ids)] = values[order]
    ids, uv = np.asarray(ids)[order], np.asarray(uv)[order]
    scene.chart_ids[:len(ids)], scene.chart[:len(ids)] = ids.T
    scene.uv[:len(uv)] = uv
    turn, shift = placement()
    scene.pos = (scene.pos.astype(np.float64) @ turn.T + shift).astype(np.float32)
    scene.nor = (scene.nor.astype(np.float64) @ turn.T).astype(np.float32)
    return scene


def check_fallbacks(bake, albedo, coverage):
    """Charts that keep the denoised light, and optional passes that fail."""
    import numpy as np
    import bake_layers
    from pack_layers import correct_surface

    charts, original = bake.data.info['charts'], bake.surface
    reads = [original(64, mode, indirect=True)[0] for mode in ('combined', 'raw')]
    np.divide(reads[0], albedo, out=reads[0], where=albedo > 0)

    def corrected(raw):
        light = reads[0].copy()
        correct_surface(light, raw, coverage, charts=charts)
        return light

    def finished():
        # The same buffers every time, as separate GPU runs differ in rounding.
        passes = iter([reads[0] * np.where(albedo > 0, albedo, 1), reads[1].copy()])
        with patch.object(bake, 'surface', side_effect=lambda *args, **kwargs: (next(passes), coverage.copy())):
            return bake.surface_layer('fallback', albedo, indirect=True)[0]

    # Keeping the denoised light means correcting it, against all the samples.
    seen = []
    def correct(clean, raw, *args, **kwargs):
        seen.append(raw.copy())
        return correct_surface(clean, raw, *args, **kwargs)
    with patch.object(bake_layers, 'use_pooled', return_value=False), \
            patch.object(bake_layers, 'correct_surface', side_effect=correct):
        kept = finished()
    stats = bake.last_surface_resample
    assert stats['pooledCharts'] == 0 and stats['resampledCharts'] >= 55, stats
    assert np.abs(seen[0] - reads[1]).max() > .01, 'the extra samples reach the correction'
    np.testing.assert_allclose(kept, corrected(seen[0]), rtol=1e-5, atol=1e-6)

    # One bad texel in the optional pass must not end the bake, whether it
    # is over the limit for so few texels or was repaired.
    real = bake_layers.repair_readback
    def spoil(rgb, *args, limit, **kwargs):
        rgb[tuple(np.argwhere(args[0])[0])] = np.nan
        kwargs['check_limit'] = limit
        return real(rgb, *args, **kwargs)
    for limit in (True, False):
        with patch.object(bake_layers, 'check_readback_limit'), \
                patch('pack_layers.check_readback_limit', side_effect=ValueError('over the limit')), \
                patch.object(bake_layers, 'repair_readback', side_effect=partial(spoil, limit=limit)):
            spoiled = finished()
        stats = bake.last_surface_resample
        assert stats['resampledCharts'] == 0 and stats['failedPasses'] >= 1, stats
        assert bool(bake.last_readback['repaired']) == (not limit)
        np.testing.assert_allclose(spoiled, corrected(reads[1]), rtol=1e-5, atol=1e-6)

    for error in (RuntimeError('Operator failed.'), bake_layers.BakeError('Optional bake failed.')):
        with patch.object(bake, '_compact_surface', side_effect=error) as compact:
            fallback = finished()
        stats = bake.last_surface_resample
        assert compact.call_count and stats['failedPasses'] == compact.call_count, stats
        assert stats['resampledCharts'] == stats['pooledCharts'] == 0, stats
        np.testing.assert_allclose(fallback, corrected(reads[1]), rtol=1e-5, atol=1e-6)


def measure_bounce(folder):
    import numpy as np
    from bake_layers import CyclesBake
    from pack_layers import correct_surface, pack_layer
    from surface_samples import rect_slice

    scene = bounce_scene(folder)
    bake = CyclesBake(scene)
    turn, shift = placement()
    bake.light('sun', y_up(turn @ [1, 0, 0]))
    bake.lights[0].data.energy = 8
    cycles = bake.scene.cycles
    albedo, coverage = bake.surface(1, 'color')
    reads = []
    original_surface = bake.surface

    def capture(*args, **kwargs):
        result = original_surface(*args, **kwargs)
        reads.append(result[0].copy())
        return result

    # Isolate the small-chart pass for the large-chart baseline comparison.
    with patch.object(bake, '_resample_dim_surface', return_value=set()):
        with patch.object(bake, 'surface', side_effect=capture):
            new, mask = bake.surface_layer('test-sun', albedo, indirect=True)
            timing = bake.last_surface_resample
        again, _ = bake.surface_layer('another-name', albedo, indirect=True)
        check_fallbacks(bake, albedo, coverage)
    # Compare against today's correction fed the same Cycles buffers. An
    # independent raw GPU invocation can differ in floating-point summation.
    old, raw = reads
    np.divide(old, albedo, out=old, where=albedo > 0)
    correct_surface(old, raw, coverage, charts=scene.info['charts'])
    assert timing['coverageMismatches'] == 0 and timing['resampledCharts'] >= 55, timing
    np.testing.assert_array_equal(mask, coverage)
    assert cycles.seed == 0
    baked, repeated = pack_layer(new), pack_layer(again)
    # The same bake can differ in a float's last digits on the GPU.
    np.testing.assert_allclose(baked[0], repeated[0], rtol=1e-4)
    assert baked[1:3] == repeated[1:3]
    np.testing.assert_allclose(baked[3].astype(int), repeated[3].astype(int), atol=1)
    print(json.dumps(dict(check='bounce repeat', maxFloatDifference=float(np.max(np.abs(new - again))),
                          firstScale=baked[0], secondScale=repeated[0])), flush=True)
    cycles.seed = 73
    reference, _ = bake.surface(8192, indirect=True)
    cycles.seed = 0
    regions = [rect_slice(chart) for chart in scene.info['charts']]
    counts = [int(np.count_nonzero(mask[rect])) for rect in regions[:60]]
    holes = [counts[i] for i in (5, 11, 17)]
    print(json.dumps(dict(check='fixture coverage', counts=sorted(set(counts)), holeCounts=holes)), flush=True)
    assert all(1 <= count <= 36 for count in counts), counts
    assert all(count < counts[23] for count in holes)
    for region in regions[:62]:
        np.testing.assert_allclose(new[region], again[region], atol=1e-3)
    np.testing.assert_array_equal(new[regions[62]], old[regions[62]])
    assert not new[regions[60]].any()
    assert reference[regions[61]][mask[regions[61]]].mean() > .02

    def measurements(values, group):
        parts = [values[rect][mask[rect]].mean(axis=1) for rect in group]
        expected = [reference[rect][mask[rect]].mean(axis=1) for rect in group]
        display = lambda levels: 255 * np.sqrt(np.maximum(levels, 0))
        errors = [display(actual) - display(target) for actual, target in zip(parts, expected)]
        return float(np.std([error.mean() for error in errors])), float(np.sqrt(np.mean(np.concatenate(errors)**2)))

    bins = {'1-8': (1, 8), '9-16': (9, 16), '17-36': (17, 36)}
    measured = {key: [measurements(values, [rect for rect, count in zip(regions, counts) if low <= count <= high])
                      for values in (old, new)] for key, (low, high) in bins.items()}
    before, after = (measurements(values, regions[:60]) for values in (old, new))
    def part_spread(values):
        return float(np.std([255 * np.sqrt(values[rect][mask[rect]]).mean() for rect in regions[:60]]))

    spread = [part_spread(values) for values in (old, new, reference)]
    print(json.dumps(dict(check='bounce chart noise', before=before, after=after, sizes=measured,
                          partSpread=spread, **timing)), flush=True)
    assert all(actual <= baseline * .5 for baseline, actual in zip(before, after)), (before, after)
    assert spread[1] <= .5 * spread[0], spread
    bake.light('lamp', sources=[])
    with patch.object(bake, '_bake', wraps=bake._bake) as passes:
        empty, _ = bake.surface_layer('unlit', albedo, indirect=True)
    assert not empty.any() and bake.last_surface_resample['resampledCharts'] == 0
    assert passes.call_count == 4, 'only the base and receiver-only denoised and raw bakes'

    def bounce_level(**fields):
        bake.light('lamp', dict(samples=[source(y_up(turn @ [1, 0, 0] + shift), 30, **fields)]))
        lit, _ = bake.surface(2048, indirect=True)
        rect = regions[61]
        return lit[rect][mask[rect]].mean()

    full, finite, cutoff = (bounce_level(**fields) for fields in ({}, {'range': 2}, {'range': .9}))
    print(json.dumps(dict(check='lamp bounce fade', full=float(full), ratio=float(finite / full),
                          cutoff=float(cutoff))), flush=True)
    # The reflector is 1 to 1.31 m from the lamp. Ignore the second and
    # later bounces here, where the very small receivers subtend little area.
    assert full > .02 and .77 < finite / full < .89
    assert cutoff == 0


def measure_shadow(folder):
    import numpy as np
    from bake_layers import CyclesBake, SceneExport

    faces = np.concatenate([panel(0, 0, 0, .5), panel(2, 0, 0, .1), panel(3, 0, 0, .1, down=True)])
    blocker = panel(-.5, .15, 0, .5)
    scene = SceneExport(fixture(folder, 'shadow edge', faces, [(0, 4, 4, 6), (2, 20, 4, 4), (4, 36, 4, 4)],
                                blockers=blocker))
    scene.info['receiverOnly'] = 3
    bake = CyclesBake(scene)
    bake.light('sun', [0, 1, 0])
    albedo, _ = bake.surface(1, 'color')
    new, _ = bake.surface_layer('shadow', albedo)
    assert bake.last_surface_resample['resampledCharts'] > 0
    repeated, _ = bake.surface_layer('shadow-repeat', albedo)
    np.testing.assert_array_equal(new, repeated)
    bake.scene.cycles.seed = 73
    reference, _ = bake.surface(4096)
    profiles = [values[0, 4:10, 4:10].mean(axis=(0, 2)) for values in (new, reference)]
    print(json.dumps(dict(check='shadow edge', profile=profiles[0].tolist(), reference=profiles[1].tolist())), flush=True)
    for profile in profiles:
        assert profile[:2].max() < .1 * profile[-2:].min(), profile
    np.testing.assert_allclose(np.ptp(profiles[0]), np.ptp(profiles[1]), rtol=.10)
    assert abs(np.argmax(np.diff(profiles[0])) - np.argmax(np.diff(profiles[1]))) <= .1 * len(profiles[0])
    np.testing.assert_allclose(new[0, 4:8, 20:24], reference[0, 4:8, 20:24], rtol=.02)
    assert not new[0, 4:8, 36:40].any()

    bake.light('sky')
    bake.surface_layer('sky under cover', albedo)
    stats = bake.last_surface_resample
    print(json.dumps(dict(check='sky samples', **stats)), flush=True)
    assert stats['resampledCharts'] > 0, stats


def measure_fade(folder):
    import numpy as np
    from bake_layers import BakeError, CyclesBake, SceneExport, lamp_sources
    from pack_layers import pack_layer

    distances = np.array([.3, .6, .9, 1.05])
    faces = np.concatenate([panel(0, -2 * d, 0, .008) for d in distances])
    # Separate the faces just enough to avoid mutual shadows while preserving
    # the sampled distance ratios to within a fraction of one percent.
    for i, face in enumerate(faces.reshape(-1, 2, 3, 3)):
        face[..., 0] += (.016 * i)
    bake = CyclesBake(SceneExport(fixture(folder, 'lamp range', faces, [(i * 2, 4 + 14 * i, 4, 4) for i in range(4)])))
    for kind, fields in [('point', {}), ('spot', dict(axis=[0, -1, 0], outer=.7, inner=.9)),
                         ('area', dict(normal=[0, -1, 0], piece=dict(u=[.005, 0, 0], v=[0, 0, .005])))]:
        def levels(**options):
            bake.light('lamp', dict(samples=[source([0, 0, 0], 7, **fields, **options)]))
            pixels, _ = bake.surface(512)
            return np.array([pixels[0, 4:8, 4+14*i:8+14*i].mean() for i in range(4)])

        baseline = levels()
        faded = levels(range=2)
        expected = np.maximum(0, 1 - distances**4)**2
        print(json.dumps(dict(check=f'{kind} fade', ratios=(faded / baseline).tolist())), flush=True)
        np.testing.assert_allclose(faded[:3] / baseline[:3], expected[:3], atol=.025, rtol=.03)
        assert faded[-1] == 0 and baseline[-1] > 0
        if kind == 'point':
            for reach in (0, -1):
                np.testing.assert_allclose(levels(range=reach), baseline, rtol=3e-6)
    assert len(lamp_sources(dict(samples=[source([0, 0, 0], 1, range=r) for r in (2, 3)]))) == 2
    for invalid in (float('inf'), float('nan'), 10**400, 'far'):
        with np.testing.assert_raises_regex(BakeError, 'range'):
            lamp_sources(dict(samples=[source([0, 0, 0], 1, range=invalid)]))

    albedo, _ = bake.surface(1, 'color')
    original = dict(samples=[source([0, 0, 0], 7, range=2)])
    different = dict(samples=[source([0, 0, 0], 10), source([0, 1, 0], 2)])

    def light_layer(lamp, name):
        bake.light('lamp', lamp)
        for obj in bake.lights:
            obj.data.shadow_soft_size = 0
        return bake.surface_layer(name, albedo)[0]

    first = light_layer(original, 'lamp-000')
    light_layer(different, 'lamp-001')
    shifted = light_layer(original, 'lamp-002')
    np.testing.assert_array_equal(first, shifted)
    first_packed, shifted_packed = (pack_layer(values, power=5) for values in (first, shifted))
    assert first_packed[:3] == shifted_packed[:3]
    np.testing.assert_array_equal(first_packed[3], shifted_packed[3])
    print(json.dumps(dict(check='lamp order', firstScale=first_packed[0], secondScale=shifted_packed[0],
                          maxFloatDifference=float(np.max(np.abs(first - shifted))))), flush=True)


if __name__ == '__main__':
    if '--' in sys.argv:
        folder = Path(sys.argv[-1])
        measure_fade(folder)
        measure_bounce(folder)
        measure_shadow(folder)
    else:
        sample_budget()
        pooled_tiers()
        packing()
        launch(__file__)
