"""Opt-in Cycles tests for indirect light, model points, and occluders."""
import json
from functools import partial
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parent))

from baked_cycles_fixture import BAKER, fixture as scene_fixture, launch, panel, source


def calibrate(folder):
    import math
    import numpy as np

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BAKER))
    from bake_layers import CyclesBake, SceneExport, point_burial
    from unittest.mock import Mock, patch
    from pack_layers import copy_receivers, correct_surface, receiver_copy_map, repair_points
    from point_light import filter_point_light

    fixture = partial(scene_fixture, folder)
    x = 2 * math.sqrt(1/.8**2 - 1)
    positions = np.concatenate([panel(0, 0, 0, .008), panel(x, 0, 0, .008)])

    # Coplanar panels abut in world space and have separate charts with
    # uncovered texels around them. Compare the edge with its own interior
    # and with the other panel at the seam.
    max_seam = {1: 0., 2: 0.}
    for width in (2, 3, 4, 5, 6, 20):
        panels = np.concatenate([panel(-1, 0, 0, 1), panel(1, 0, 0, 1)])
        seam = CyclesBake(SceneExport(fixture(f'seam-{width}', panels, [(0, 3, 3, width), (2, 33, 3, width)])))
        seam.light('sky')
        charts = seam.data.info['charts']
        for factor in (1, 2):
            high = factor == 2
            albedo, _ = seam.surface(1, 'color', high=high)
            clean, covered = seam.surface(64, 'combined', high=high)
            np.divide(clean, albedo, out=clean, where=albedo > 0)
            raw, _ = seam.surface(16, high=high)
            correct_surface(clean, raw, covered, factor, charts=charts)
            rows = slice(3 * factor, (3 + width) * factor)
            left, right = (3 + width) * factor - 1, 33 * factor
            levels = clean[0, rows][:, [left-1, left, right, right+1], :].mean(axis=(0, 2))
            seam_step = float(levels.max() / levels.min() - 1)
            max_seam[factor] = max(max_seam[factor], seam_step)
            assert seam_step <= .03, (width, factor, levels)
    print(json.dumps(dict(check='sky seams', maxStep=max_seam)), flush=True)

    # A horizontal white sun lights the vertical reflector at x=0. The
    # receiver at x=1 faces it and sees the analytic finite-square form factor.
    def vertical(radius, x, toward):
        return panel(0, x, 0, radius, down=not toward)[..., [1, 2, 0]]

    full = vertical(.008, 0, True)
    cut = vertical(.008, .001, True)
    cut[..., 1] *= .5  # Only the middle of the original full wall has a cut twin.
    cap = vertical(.0005, .002, True)
    twin_lamp = dict(id='wall', samples=[source([.5, 0, 0], 1)])
    old_path = fixture('old-twins', np.concatenate([full, cut]), [(0, 4, 4), (2, 20, 4)])
    old = CyclesBake(SceneExport(old_path))
    old.light('lamp', twin_lamp)
    old_light, _ = old.surface(64)
    expected_wall = 1 / (math.pi * .5**2)
    assert old_light[0, 6:10, 6:10].mean() < expected_wall * .5, 'the cut twin shadows the full wall'
    np.testing.assert_allclose(old_light[0, [4, 11], 6:10].mean(), expected_wall, rtol=.02)

    twin_path = fixture('wall-twins', np.concatenate([full, cap]), [(0, 4, 4), (2, 36, 4)])
    twin_scene = SceneExport(twin_path)
    twin_scene.info['receiverOnly'] = 2
    twin_scene.info['charts'].append(dict(id=2, page=0, rect=[18, 2, 12, 12]))
    for uv in twin_scene.uv[:2]:
        twin_scene.info.setdefault('receiverCopies', []).append([2, 0, (uv + [16/64, 0]).ravel().tolist(), uv.ravel().tolist()])
    twins = CyclesBake(twin_scene)
    _, coverage = twins.surface(1, 'color')
    coverage, mapping = receiver_copy_map(twin_scene.info['receiverCopies'], twin_scene.info['charts'], coverage, 1)
    twins.light('lamp', twin_lamp)
    twin_light, _ = twins.surface(64)
    copy_receivers(twin_light, mapping)
    lit_wall, lit_twin = twin_light[0, 4:12, 4:12], twin_light[0, 4:12, 20:28]
    np.testing.assert_allclose(lit_wall, expected_wall, rtol=.02)
    np.testing.assert_array_equal(lit_wall, lit_twin)
    assert coverage[0, 4:12, 20:28].all() and twin_light[0, 6:10, 38:42].mean() > 1
    print(json.dumps(dict(check='wall twins', before=float(old_light[0, 6:10, 6:10].mean()),
                          full=float(lit_wall.mean()), cut=float(lit_twin.mean()),
                          variation=float(np.ptp(lit_wall) / lit_wall.mean()))), flush=True)

    reflector = vertical(.5, 0, True)
    receiver = vertical(.008, 1, False)
    sun_path = fixture('sun', receiver, [(0, 4, 4)], models=vertical(.002, 1, False) + [0, .02, 0], blockers=reflector)
    sun = CyclesBake(SceneExport(sun_path))
    sun.light('sun', [1, 0, 0])
    area, _ = sun.surface(1024, indirect=True)
    # Midpoint integration of cos(theta)^2 / r^2 over the reflector.
    grid = (np.arange(1000) + .5)/1000 - .5
    expected_sun = .5 / math.pi**2 * np.mean((1 + grid[:, None]**2 + grid**2)**-2)
    measured_sun = area[0, 5:11, 5:11].mean()
    sun_points = sun.points(indirect=True)[:6].mean()
    print(json.dumps(dict(check='sun bounce', area=float(measured_sun), points=float(sun_points), expected=expected_sun)), flush=True)
    np.testing.assert_allclose([measured_sun, sun_points], expected_sun, rtol=.02)
    # Flat door-sized slab with one-foot point spacing, lit through bounce
    # from an opposing diffuse panel. Reuse both diagonal interpolants at
    # cell centres to isolate triangle pattern from low-sample lighting noise.
    coords = np.array([[2.5, height * .3048, side * .3048]
                       for height in range(8) for side in range(4)])
    cell = np.arange(len(coords)).reshape(8, 4)[:-1, :-1].ravel()
    tris = np.concatenate([np.column_stack([cell, cell+1, cell+5]),
                           np.column_stack([cell, cell+5, cell+4])])
    door_path = fixture('bounce-door', [], [], models=coords[tris],
                        blockers=vertical(2.5, 0, True) + [0, 1.05, .45])
    saved_ids = np.full((len(tris) + 2, 3), -1, dtype='<i4')
    saved_ids[:len(tris)] = tris
    saved_ids.tofile(door_path / 'point.i32')
    door = CyclesBake(SceneExport(door_path))
    door.light('sun', [1, 0, 0])
    def probes(samples):
        values, _ = door._bake(door.probe, door.probe_images, 64, samples, 'raw', True,
                               expected=door.point_coverage)
        return values.reshape(-1, 3)[:len(coords)].mean(axis=1)

    started = perf_counter()
    noisy = probes(256)
    raw_seconds = perf_counter() - started
    reference = probes(4096)
    unfiltered = None

    def capture_mean(pixels, edges, half_difference, *, noise):
        nonlocal unfiltered
        unfiltered = pixels[:len(coords)].mean(axis=1)
        filter_point_light(pixels, edges, half_difference, noise=noise)

    started = perf_counter()
    with patch('bake_layers.filter_point_light', side_effect=capture_mean):
        filtered = door.points(indirect=True)[:len(coords)].mean(axis=1)
    filtered_seconds = perf_counter() - started
    delta = (noisy - reference) / reference
    relative_diagonal = (reference[cell] + reference[cell+5] - reference[cell+1] - reference[cell+4]) / (
        .5 * (reference[cell] + reference[cell+5] + reference[cell+1] + reference[cell+4]))
    filtered_error = filtered / reference - 1
    split_raw_rms = float(np.sqrt(np.mean((unfiltered / reference - 1)**2)))
    filtered_rms = float(np.sqrt(np.mean(filtered_error**2)))
    print(json.dumps(dict(check='bounce door', noiseRms=float(np.sqrt(np.mean(delta**2))),
                          noiseMax=float(np.max(np.abs(delta))),
                          diagonalRms=float(np.sqrt(np.mean(relative_diagonal**2))),
                          diagonalMax=float(np.max(np.abs(relative_diagonal))),
                          splitRawRms=split_raw_rms, filteredRms=filtered_rms,
                          filteredMax=float(np.max(np.abs(filtered_error))), rawSeconds=raw_seconds,
                          filteredSeconds=filtered_seconds, **door.last_readback)), flush=True)
    assert filtered_rms < split_raw_rms, (filtered_rms, split_raw_rms)
    assert filtered_rms <= .03, filtered_rms

    # A small lamp over a flat tabletop has steep, real illumination gradients.
    table_coords = coords[:, [1, 0, 2]].copy()
    table_coords[:, 1] = 0
    table_path = fixture('lamp-table', [], [], models=table_coords[tris])
    saved_ids[:len(tris)].tofile(table_path / 'point.i32')
    table = CyclesBake(SceneExport(table_path))
    table.light('lamp', dict(id='pendant', samples=[source([1.0668, .8, .4572], 7)]))
    def table_points(samples):
        values, _ = table._bake(table.probe, table.probe_images, 64, samples, 'raw',
                                expected=table.point_coverage)
        return values.reshape(-1, 3)[:len(table_coords)].mean(axis=1)

    table_ref = table_points(4096)
    table_raw = table_points(256)
    with patch('bake_layers.filter_point_light', side_effect=capture_mean):
        table_filtered = table.points()[:len(table_coords)].mean(axis=1)

    def rms(values):
        return float(np.sqrt(np.mean((values / table_ref - 1)**2)))

    assert table_ref.max() > 3 * table_ref.min() > 0
    print(json.dumps(dict(check='pendant table', rawRms=rms(table_raw),
                          splitRawRms=rms(unfiltered),
                          filteredRms=rms(table_filtered))), flush=True)
    assert rms(table_filtered) <= rms(unfiltered) + 1e-6

    no_bounce_path = fixture('clear-sun', receiver, [(0, 4, 4)], blockers=reflector,
                             owners=[dict(id='clear', first=2, count=2, casts=False, box=None)])
    no_bounce = CyclesBake(SceneExport(no_bounce_path))
    no_bounce.light('sun', [1, 0, 0])
    clear_area, _ = no_bounce.surface(64, indirect=True)
    assert not clear_area.any()

    shade = panel(0, 1, 0, .1, down=False)  # Its back faces the receiver and must still block.
    unshadowed = panel(1.5, 1, 0, .1)
    shade_owners = [dict(id='fixture:shade', first=4, count=2, casts=True, box=[-.1, .9, -.1, .1, 2.1, .1]),
                    dict(id='furniture:clear', first=6, count=2, casts=False, box=[1.4, 1, -.1, 1.6, 1, .1])]
    shade_path = fixture('shade', positions, [(0, 4, 4), (2, 20, 4)], blockers=np.concatenate([shade, unshadowed]),
                         owners=shade_owners)
    shadow = CyclesBake(SceneExport(shade_path))
    shadow.light('lamp', dict(id='exempt', samples=[source([0, 2, 0], 7), source([1.5, 2, 0], 7)]))
    exempt, _ = shadow.surface(64)
    shadow.light('lamp', dict(id='owned', samples=[source([0, 2, 0], 7, fixture='shade'), source([1.5, 2, 0], 7)]))
    owned, _ = shadow.surface(64)
    left, right = np.s_[0, 6:10, 6:10], np.s_[0, 6:10, 22:26]
    print(json.dumps(dict(check='shadow links', exempt=float(exempt[left].mean()),
                          own=float(owned[left].mean()), noShadow=float(owned[right].mean()))), flush=True)
    assert exempt[left].mean() > .65 and .25 < owned[left].mean() < .32
    assert owned[right].mean() > .80
    shadow.light('sky')
    sky, _ = shadow.surface(256)
    assert sky[right].mean() > .98
    # A large no-shadow model hangs over a receiver. It still gets its own
    # point lighting and contributes neither a sky shadow nor a sun bounce.
    roof = panel(0, .25, 0, 2)
    roof_path = fixture('roof', panel(0, 0, 0, .01), [(0, 4, 4)], models=roof,
                        owners=[dict(id='roof', first=2, count=2, casts=False, box=None)])
    no_shadow = CyclesBake(SceneExport(roof_path))
    no_shadow.light('sky')
    rgb, _ = no_shadow.surface(256)
    np.testing.assert_allclose(rgb[left].mean(), 1, rtol=.02)
    np.testing.assert_allclose(no_shadow.points()[:6], 1, rtol=.02)

    cover_path = fixture('cover', np.concatenate([panel(0, 0, 0, .06), panel(3, 0, 0, .3)]),
                         [(0, 4, 4), (2, 20, 4, 40)], covers=panel(0, .5, 0, .06), colors=[0, 0, 0, 0, 1, 1])
    cover = CyclesBake(SceneExport(cover_path))
    cover.light('lamp', dict(id='bright', samples=[source([0, 2, 0], 7), source([3, .15, 0], 3)]))
    high, mask = cover.surface(64, 'combined')
    color, _ = cover.surface(1, 'color')
    with patch.object(cover, '_bake', return_value=(high, ~mask)):
        with np.testing.assert_raises_regex(ValueError, 'Surface bake coverage'):
            cover.surface(16)
    np.testing.assert_allclose(color[0, 6:10, 6:10], .8, rtol=.01)
    raw, _ = cover.surface(16)
    reference, _ = cover.surface(1024)
    np.divide(high, color, out=high, where=color > 0)
    energy = correct_surface(high, raw, mask, charts=cover.data.info['charts'])
    values = high[mask]
    np.testing.assert_allclose(reference[left].mean(), 7/math.pi/(1.5**2), rtol=.02)
    np.testing.assert_allclose(values, values.mean(axis=1, keepdims=True) * np.ones((1, 3)), rtol=.01)
    brightest = max(1, math.ceil(len(values) * .01))
    reference_values = reference[mask].mean(axis=1)
    top = np.argpartition(reference_values, -brightest)[-brightest:]
    np.testing.assert_allclose([values.mean(), values[top].mean()],
                               [reference_values.mean(), reference_values[top].mean()], rtol=.03)
    print(json.dumps(dict(check='cover and energy', area=float(reference[left].mean()),
                          reference=float(reference_values.mean()), referenceTop=float(reference_values[top].mean()),
                          **energy)), flush=True)

    # Closed cube with outward winding, with one point inside and its two
    # neighbours outside the cube. Only the enclosed point is repaired.
    cube = np.concatenate([panel(0, .1, 0, .1), panel(0, -.1, 0, .1, down=True)])
    cube = np.concatenate([cube, cube[..., [1, 2, 0]], cube[..., [2, 0, 1]]])
    buried = point_burial(np.array([[0, 0, 0], [0, .2, 0], [0, -.2, 0]]),
                          np.array([[0, 1, 0], [0, 1, 0], [0, -1, 0]]), cube)
    np.testing.assert_array_equal(buried, [True, False, False])
    sheet = panel(0, .05, 0, .5)
    assert not point_burial(np.array([[0, 0, 0]]), np.array([[0, 1, 0]]),
                            sheet, np.full(len(sheet), 2))[0]
    tree = Mock()
    def skip_sheet(origin, ray):
        assert tree.ray_cast.call_count <= 3 * 65, 'Burial must stop skipping two-sided hits'
        return origin, ray.normalized(), 0, 0

    tree.ray_cast.side_effect = skip_sheet
    with patch('glow_patches.BVHTree') as bvh:
        bvh.FromPolygons.return_value = tree
        assert not point_burial(np.array([[0, 0, 0]]), np.array([[0, 1, 0]]), sheet, np.array([2, 2]))[0]
    light = np.array([[0, 0, 0], [1, 1, 1], [3, 3, 3]], np.float32)
    repair_points(light, np.array([[0, 1, 2]]), buried)
    np.testing.assert_allclose(light[0], 2)


if __name__ == '__main__':
    if '--' in sys.argv:
        calibrate(Path(sys.argv[sys.argv.index('--') + 1]))
    else:
        launch(__file__)
