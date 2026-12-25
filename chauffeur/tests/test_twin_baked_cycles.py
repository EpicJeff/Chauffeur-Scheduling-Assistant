"""Opt-in Cycles calibration on invented geometry. Set BLENDER to Blender 5.3."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
BAKER = ROOT / 'tools' / 'bake_runner' / 'baked'


def launch():
    blender = os.environ.get('BLENDER')
    if not blender:
        print('SKIP: set BLENDER to the Blender executable to run the Cycles calibration.')
        return
    with TemporaryDirectory() as folder:
        started = perf_counter()
        cmd = [blender, '--background', '--factory-startup', '--python-exit-code', '1',
               '--python', str(Path(__file__).resolve()), '--', folder]
        env = {**os.environ, 'OPTIX_CACHE_PATH': folder, 'PYTHONDONTWRITEBYTECODE': '1'}
        report = subprocess.run(cmd, cwd=ROOT, env=env, timeout=58, capture_output=True, text=True, errors='replace')
        print(report.stdout, end='')
        print(report.stderr, end='', file=sys.stderr)
        assert report.returncode == 0, report.returncode
        path = Path(folder)
        cmd[cmd.index('--python') + 1:] = [str(BAKER / 'bake_layers.py'), '--', '--scene', str(path / 'cli'),
                                           '--out', str(path / 'failed-cli')]
        failure = subprocess.run(cmd, cwd=ROOT, env=env, timeout=max(1, 58 - (perf_counter() - started)),
                                 capture_output=True, text=True, errors='replace')
        print(failure.stdout, end='')
        assert failure.returncode != 0
        steps = [json.loads(line) for line in failure.stdout.splitlines() if line.strip()]
        assert steps[-1]['step'] == 'failed' and 'invalid source position' in steps[-1]['error']
        assert 'invented-private-id' not in failure.stdout
        assert 'invented-private-id' in (path / 'failed-cli' / 'bake-details.json').read_text(encoding='utf-8')
        assert (path / 'failed-cli' / 'lamp-000.png').exists()
        assert not (path / 'failed-cli' / 'baked.json').exists()
        retry = subprocess.run(cmd, cwd=ROOT, env=env, timeout=max(1, 58 - (perf_counter() - started)),
                               capture_output=True, text=True, errors='replace')
        assert retry.returncode != 0
        retry_steps = [json.loads(line) for line in retry.stdout.splitlines() if line.strip()]
        assert retry_steps[-1]['step'] == 'failed' and 'may contain a failed bake' in retry_steps[-1]['error']
        assert not (path / 'failed-cli' / 'baked.json').exists()
        print(f'Cycles calibration and command failure passed in {perf_counter() - started:.1f} s.')


def calibrate(folder):
    import math
    import numpy as np

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BAKER))
    from bake_layers import CyclesBake, SceneExport, bake_folder, bake_layers, lamp_sources, point_burial
    from unittest.mock import Mock, patch
    from pack_layers import clip_layer, copy_receivers, correct_surface, pack_layer, receiver_copy_map, repair_points
    from point_light import filter_point_light

    def panel(x, y, z, radius, down=False):
        corners = np.array([[x-radius, y, z-radius], [x-radius, y, z+radius],
                            [x+radius, y, z+radius], [x+radius, y, z-radius]])
        order = [[0, 1, 2], [0, 2, 3]] if not down else [[2, 1, 0], [3, 2, 0]]
        return corners[order]

    def source(origin, cd, weight=1, **fields):
        return dict(origin=origin, cd=cd, weight=weight, **fields)

    def fixture(name, surfaces, charts, models=(), blockers=(), owners=(), lamps=(), suns=(),
                covers=(), colors=None):
        path = folder / name
        path.mkdir()
        groups, positions = [], []
        for group, faces in [('receivers', surfaces), ('covers', covers), ('models', models), ('blockers', blockers)]:
            groups.append(dict(name=group, first=len(positions), count=len(faces)))
            positions.extend(faces)
        count = len(positions)
        uv = np.full((count, 3, 2), -1, np.float32)
        chart_rows = np.full((count, 2), -1, np.int32)
        chart_specs = []
        for i, (first, x, y, *size) in enumerate(charts):
            width = size[0] if size else 8
            uv[first:first+2] = (np.array([[[0, 0], [0, 1], [1, 1]], [[0, 0], [1, 1], [1, 0]]]) * width + [x, y])/64
            chart_rows[first:first+2] = [i, 0]
            chart_specs.append(dict(id=i, page=0, rect=[x-2, y-2, width+4, width+4]))
        if len(covers):
            first = len(surfaces)
            uv[first:first+len(covers)] = uv[:len(covers)]
            chart_rows[first:first+len(covers)] = chart_rows[:len(covers)]
        point = np.full((count, 3), -1, np.int32)
        point_first = len(surfaces) + len(covers)
        if len(models):
            point[point_first:point_first+len(models)] = np.arange(len(models)*3).reshape(-1, 3)
        materials = np.zeros(count, np.uint16) if colors is None else np.array(colors, np.uint16)
        for filename, values in [('pos.f32', np.array(positions, '<f4')), ('nor.f32', np.zeros((count, 3, 3), '<f4')),
                                 ('uv.f32', uv), ('mat.u16', materials), ('chart.i32', chart_rows), ('point.i32', point)]:
            values.tofile(path / filename)
        manifest = dict(page=64, pages=1, vertexPages=int(bool(len(models))), triangles=count,
                        models=[], points=None, groups=groups, owners=list(owners), charts=chart_specs,
                        materials=[dict(rgb=[.5, .5, .5], side=0), dict(rgb=[.8, .8, .8], side=0)],
                        inputs='b'*32, layout='fixture', lamps=list(lamps), suns=list(suns))
        (path / 'scene.json').write_text(json.dumps(manifest), encoding='utf-8')
        return path

    # A chart with actual geometric/UV area requires coverage even when it
    # also has copies. A repeated corner, with or without a face, does not.
    from bake_layers import BakeError, check_chart_coverage
    slivers = SceneExport(fixture('chart-area', panel(0, 0, 0, 1), [(0, 4, 4)]))
    slivers.chart_ids[:] = [0, 1]
    slivers.areas[1] = 0
    degenerate = (np.array([[25.839, 4.497], [25.636, 4.498], [25.636, 4.498]]) / 64).ravel()
    slivers.info['receiverCopies'] = [[i, 0, degenerate, degenerate] for i in (0, 1, 2)]
    real_copy = (np.array([[30, 10], [33, 10], [30, 13]]) / 64).ravel()
    slivers.info['receiverCopies'].append([3, 0, real_copy, real_copy])
    slivers.info['charts'] += [dict(id=1, page=0, rect=[22, 4, 34, 2]),
                               dict(id=2, page=0, rect=[24, 4, 3, 2]),
                               dict(id=3, page=0, rect=[30, 10, 3, 3])]
    assert slivers.required_charts() == {0, 3}
    with np.testing.assert_raises(BakeError) as missing:
        check_chart_coverage(slivers.info['charts'], np.zeros((1, 64, 64), bool), slivers.required_charts(), 1)
    assert missing.exception.diagnostic['missingCharts'] == [0, 3]

    # A float32 step near the far edge of a 2048 map is about .00012 texels.
    # Even a long triangle with this width can miss every texel centre.
    slivers.page = 2048
    slivers.chart_ids[:] = [4, 5]
    slivers.areas[:] = 1
    narrow = np.float32(.9)
    slivers.uv[:] = [[[narrow, .5], [np.nextafter(narrow, np.float32(1)), .5],
                      [narrow, .515625]],
                     [[narrow, .5], [narrow + .02 / 2048, .5], [narrow, .515625]]]
    slivers.info['receiverCopies'] = [[i, 0, uv.ravel().tolist(), []]
                                      for i, uv in enumerate(slivers.uv, 6)]
    assert slivers.required_charts() == {5, 7}

    # A sparse receiver-only pass shares the full coverage budget, and the
    # bad texels on both passes count against that budget.
    coverage_data = SceneExport(fixture('readback-budget', np.concatenate([
        panel(0, 0, 0, 1), panel(3, 0, 0, .1)]), [(0, 2, 2, 50), (2, 55, 4, 3)]))
    coverage_data.info['receiverOnly'] = 2
    budget_bake = CyclesBake(coverage_data)
    normal = np.zeros((1, 64, 64), bool)
    normal[:, 2:52, 2:52] = True
    isolated = np.zeros_like(normal)
    isolated[:, 4:7, 55:58] = True
    def readback(obj, *args, **kwargs):
        extra = obj is budget_bake.receiver_only
        mask = isolated if extra else normal
        count = 2 if extra else bad_primary
        budget_bake.last_readback = dict(repaired=count)
        return np.repeat(mask[..., None], 3, axis=3).astype(np.float32), mask.copy()

    with patch.object(budget_bake, '_bake', side_effect=readback):
        bad_primary = 0
        budget_bake.surface(1, 'color')
        bad_primary = 1
        with np.testing.assert_raises_regex(BakeError, '3.*non-finite'):
            budget_bake.surface(1)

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

    lamps = [dict(id='point', samples=[source([0, 2, 0], 7, weight=.5), source([0, 2, 0], 7, weight=.5)]),
             dict(id='spot', samples=[source([0, 2, 0], 7, axis=[0, -1, 0], outer=.7, inner=.9)]),
             dict(id='rect', samples=[source([0, 2, 0], 7, normal=[0, -1, 0],
                                            piece=dict(u=[.02, 0, 0], v=[0, 0, .02]))]),
             dict(id='pair', samples=[source([0, 2, 0], 7), source([0, 3, 0], 7)])]
    x = 2 * math.sqrt(1/.8**2 - 1)
    positions = np.concatenate([panel(0, 0, 0, .008), panel(x, 0, 0, .008)])
    model_faces = np.concatenate([panel(.06, 0, 0, .008), panel(.06, 3, 0, .008, down=True)])
    path = fixture('units', positions, [(0, 4, 4), (2, 20, 4)], models=model_faces, lamps=lamps)
    scene = SceneExport(path)

    # Check the production ordering and packing with controlled readback values.
    from pack_layers import BakeFolder
    colors = []
    high_calls = []
    def read_surface(samples, mode='raw', *, high=False, indirect=False):
        size = 128 if high else 64
        if high:
            high_calls.append(mode)
        if mode == 'color':
            colors.append(high)
        else:
            assert colors == [False, True], 'Both resolutions must be checked before the first lamp'
        return (np.full((1, size, size, 3), 1.5 if high and mode != 'color' else 1, np.float32),
                np.ones((1, size, size), bool))

    fake = Mock(last_readback={})
    fake.surface.side_effect = read_surface
    fake.points.return_value = np.full((64 * 64, 3), 4, np.float32)
    packed = BakeFolder(path, folder / 'controlled', scene.info)
    with patch('bake_layers.CyclesBake', return_value=fake):
        bake_layers(scene, packed)
    assert high_calls == ['color', 'combined', 'raw']
    scales = {layer['kind']: layer['scale'] for layer in packed.manifest['layers']}
    assert scales['sky'] == scales['detail'] == 1

    # A 600 cd spot gives a near wall >16 and a grazing/far face .01.
    # Use a controlled readback to test the actual storage path and coloured decoding.
    lamp = dict(id='bright', samples=[source([0, .5, 0], 600, axis=[0, -1, 0], outer=.7, inner=.9)])
    # The deliberately distant wall stays on-axis and beyond the near wall's shadow.
    far = math.sqrt(600 / (math.pi * .01) - 12**2)
    bright_positions = np.concatenate([panel(0, 0, 0, .008), panel(12, .5-far, 0, .03)])
    bright_path = fixture('bright', bright_positions, [(0, 4, 4), (2, 20, 4)], lamps=[lamp])
    bright_scene = SceneExport(bright_path)
    packed = BakeFolder(bright_path, folder / 'bright-pack', bright_scene.info)
    def bright_surface(samples, mode='raw', *, high=False, indirect=False):
        size = 128 if high else 64
        values = np.ones((1, size, size, 3), np.float32)
        if not high and mode != 'color':
            values[:, 2:14, 2:14] = 600 / (math.pi * .5**2)
            values[:, 2:14, 18:30] = [.01, .008, .006]
        return values, np.ones(values.shape[:-1], bool)

    fake.surface.side_effect = bright_surface
    with patch('bake_layers.CyclesBake', return_value=fake):
        bake_layers(bright_scene, packed)
    layer = packed.manifest['layers'][0]
    assert layer['scale'] == 16, layer['scale']
    import struct
    import zlib
    png = (folder / 'bright-pack' / 'lamp-000.png').read_bytes()
    size = struct.unpack_from('>I', png, 33)[0]
    rows = np.frombuffer(zlib.decompress(png[41:41 + size]), np.uint8).reshape(64, 193)
    decoded = (rows[8, 73:76] / 255.)**layer['power'] * layer['scale']
    np.testing.assert_allclose(decoded, [.01, .008, .006], rtol=.05)
    bright_bake = CyclesBake(bright_scene)
    bright_bake.light('lamp', lamp)
    measurements, _ = bright_bake.surface(256)
    assert measurements[0, 6:10, 6:10].mean() > 16
    np.testing.assert_allclose(measurements[0, 6:10, 22:26].mean(), .01, rtol=.05)
    clipped = clip_layer(measurements, 16)
    assert clipped >= 64
    scale, _, _, picture = pack_layer(measurements, layer['power'])
    dim = (picture[6:10, 22:26] / 255.)**layer['power'] * scale
    np.testing.assert_allclose(dim.mean(), .01, rtol=.05)
    np.testing.assert_array_equal(dim[..., 0], dim[..., 1])
    np.testing.assert_array_equal(dim[..., 1], dim[..., 2])
    print(json.dumps(dict(check='600 cd spot', clipped=clipped, decoded=float(dim.mean()))), flush=True)

    def fail_progress(step, *args, **kwargs):
        if step == 'writing manifest':
            raise OSError('progress stream closed')

    output = folder / 'failed-progress'
    with patch('bake_layers.bake_layers'), patch('bake_layers.progress', side_effect=fail_progress):
        with np.testing.assert_raises_regex(OSError, 'progress stream closed'):
            bake_folder(path, output)
    assert not (output / 'baked.json').exists()

    bake = CyclesBake(scene)
    invalid_spot = dict(id='directionless', samples=[source([0, 2, 0], 7, outer=.7, inner=.9)])
    with np.testing.assert_raises_regex(ValueError, 'aim direction'):
        lamp_sources(invalid_spot)
    assert len(lamp_sources(lamps[0])) == 1
    expected = [7/(math.pi*4), 7/(math.pi*4), 7/(math.pi*4), 7/math.pi*(1/4 + 1/9)]
    for i, lamp in enumerate(lamps):
        bake.light('lamp', lamp)
        surface, _ = bake.surface(256)
        active = surface[0, 6:10, 6:10].mean()
        np.testing.assert_allclose(active, expected[i], rtol=.02, err_msg=lamp['id'])
        print(json.dumps(dict(check=lamp['id'], area=float(active), expected=expected[i])), flush=True)
        if i == 1:
            spot = surface[0, 6:10, 22:26].mean()
            np.testing.assert_allclose(spot, 7/math.pi * .8**3/4 * .5, rtol=.05)
            print(json.dumps(dict(check='cone', area=float(spot), expected=7/math.pi*.8**3/8)), flush=True)
        if i == 0:
            point = bake.points()[:12, 0]
            np.testing.assert_allclose(point[:6], expected[0], rtol=.02)
            np.testing.assert_allclose(point[6:], 7/math.pi, rtol=.02)
            print(json.dumps(dict(check='lamp points', measured=point.tolist())), flush=True)
    bake.light('sky')
    surface, _ = bake.surface(256)
    sky_area, sky_points = surface[0, 6:10, 6:10].mean(), bake.points()[:12].mean()
    print(json.dumps(dict(check='sky', area=float(sky_area), points=float(sky_points))), flush=True)
    np.testing.assert_allclose([sky_area, sky_points], 1, rtol=.02)
    with patch('bake_layers.bpy', wraps=__import__('bpy')) as patched_bpy:
        patched_bpy.ops = Mock()
        patched_bpy.ops.object.bake.return_value = {'CANCELLED'}
        with np.testing.assert_raises_regex(ValueError, 'finish'):
            bake.surface(1, 'color')
    with patch.object(bake, '_bake', return_value=(np.zeros((1, 64, 64, 3)), np.zeros((1, 64, 64), bool))):
        with np.testing.assert_raises_regex(ValueError, 'point.*coverage'):
            bake.points()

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

    def capture_mean(pixels, edges, half_difference):
        nonlocal unfiltered
        unfiltered = pixels[:len(coords)].mean(axis=1)
        filter_point_light(pixels, edges, half_difference)

    started = perf_counter()
    with patch('bake_layers.filter_point_light', side_effect=capture_mean):
        filtered = door.points(indirect=True)[:len(coords)].mean(axis=1)
    filtered_seconds = perf_counter() - started
    delta = (noisy - reference) / reference
    relative_diagonal = (reference[cell] + reference[cell+5] - reference[cell+1] - reference[cell+4]) / (
        .5 * (reference[cell] + reference[cell+5] + reference[cell+1] + reference[cell+4]))
    filtered_error = filtered / reference - 1
    print(json.dumps(dict(check='bounce door', noiseRms=float(np.sqrt(np.mean(delta**2))),
                          noiseMax=float(np.max(np.abs(delta))),
                          diagonalRms=float(np.sqrt(np.mean(relative_diagonal**2))),
                          diagonalMax=float(np.max(np.abs(relative_diagonal))),
                          splitRawRms=float(np.sqrt(np.mean((unfiltered / reference - 1)**2))),
                          filteredRms=float(np.sqrt(np.mean(filtered_error**2))),
                          filteredMax=float(np.max(np.abs(filtered_error))), rawSeconds=raw_seconds,
                          filteredSeconds=filtered_seconds, **door.last_readback)), flush=True)
    np.testing.assert_allclose(filtered, reference, rtol=.03)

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
    with patch('bake_layers.BVHTree') as bvh:
        bvh.FromPolygons.return_value = tree
        assert not point_burial(np.array([[0, 0, 0]]), np.array([[0, 1, 0]]), sheet, np.array([2, 2]))[0]
    light = np.array([[0, 0, 0], [1, 1, 1], [3, 3, 3]], np.float32)
    repair_points(light, np.array([[0, 1, 2]]), buried)
    np.testing.assert_allclose(light[0], 2)

    # Exercise the production pack and progress path. With a bad second
    # source, lamp-000 can be packed but the manifest must never appear.
    smothered = dict(id='smothered', samples=[source([0, -2, 0], 7)])
    path = fixture('cli', panel(0, 0, 0, .05), [(0, 4, 4)], lamps=[lamps[0], smothered], suns=[[0, -1, 0]])
    import io
    stream = io.StringIO()
    with patch('bake_layers.PROGRESS', stream):
        bake_folder(path, folder / 'baked')
    steps = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert any(step.get('layer') == 'lamp-001' and step.get('warning') for step in steps)
    completed = json.loads((folder / 'baked' / 'baked.json').read_text())
    assert next(layer for layer in completed['layers'] if layer['id'] == 'sun-00')['bytes'] == 0
    assert (folder / 'baked' / 'baked.json').is_file()
    manifest = json.loads((path / 'scene.json').read_text())
    manifest['lamps'].append(dict(id='invented-private-id', samples=[source(None, 1)]))
    (path / 'scene.json').write_text(json.dumps(manifest))


if __name__ == '__main__':
    if '--' in sys.argv:
        calibrate(Path(sys.argv[sys.argv.index('--') + 1]))
    else:
        launch()
