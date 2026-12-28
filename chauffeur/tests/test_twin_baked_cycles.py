"""Opt-in Cycles calibration on invented geometry. Set BLENDER to Blender 5.3."""
import json
from functools import partial
from pathlib import Path
import subprocess
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parent))

from baked_cycles_fixture import BAKER, ROOT, fixture as scene_fixture, launch, panel, source
from baked_point_inset_fixture import check_point_insets


def check_cli(cmd, path, env, started):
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


def calibrate(folder):
    import math
    import numpy as np

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BAKER))
    from bake_layers import CyclesBake, SceneExport, bake_folder, bake_layers, lamp_sources
    from unittest.mock import Mock, patch
    from pack_layers import clip_layer, pack_layer

    fixture = partial(scene_fixture, folder)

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
    from pack_layers import BakeFolder, detail_ratio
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

    fake = Mock(last_readback={}, last_surface_resample={}, resampled=frozenset({0}), data=scene,
                solid_bvh=None, solid=None)
    fake.surface_layer.side_effect = lambda *args, **kwargs: CyclesBake.surface_layer(fake, *args, **kwargs)
    fake._resample_surface.return_value = set()
    fake._resample_dim_surface.return_value = set()
    fake.surface.side_effect = read_surface
    fake.points.return_value = np.full((64 * 64, 3), 4, np.float32)
    fake.fill.return_value = tuple((np.ones((1, 64, 64, 3), np.float32),
                                    np.ones((1, 64, 64, 3), np.float32)) for _ in range(2))
    packed = BakeFolder(path, folder / 'controlled', scene.info)
    with patch('bake_layers.CyclesBake', return_value=fake), \
            patch('bake_layers.detail_ratio', wraps=detail_ratio) as ratio:
        bake_layers(scene, packed)
    assert ratio.call_args.kwargs['level'] == {0}, 'detail keeps the light of charts with extra sky samples'
    assert high_calls == ['color', 'combined', 'raw']
    scales = {layer['kind']: layer['scale'] for layer in packed.manifest['layers']}
    assert scales['sky'] == scales['fill'] == scales['fill-env'] == scales['detail'] == 1
    assert [layer['kind'] for layer in packed.manifest['layers']][-4:] == ['sky', 'fill', 'fill-env', 'detail']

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
    fake.data = bright_scene
    with patch('bake_layers.CyclesBake', return_value=fake):
        bake_layers(bright_scene, packed)
    layer = packed.manifest['layers'][0]
    assert layer['scale'] == 16, layer['scale']
    assert layer['glow']['bulbs'] == []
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

    # Exercise the production pack and progress path. With a bad second
    # source, lamp-000 can be packed but the manifest must never appear.
    smothered = dict(id='smothered', samples=[source([0, -2, 0], 7)])
    off = dict(id='off', samples=[source([0, 2, 0], 0)])
    path = fixture('cli', panel(0, 0, 0, .05), [(0, 4, 4)], lamps=[lamps[0], smothered, off], suns=[[0, -1, 0]])
    import io
    stream = io.StringIO()
    with patch('bake_layers.PROGRESS', stream):
        bake_folder(path, folder / 'baked')
    steps = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert any(step.get('layer') == 'lamp-001' and step.get('warning') for step in steps)
    completed = json.loads((folder / 'baked' / 'baked.json').read_text())
    by_id = {layer['id']: layer for layer in completed['layers']}
    assert by_id['lamp-000']['glow']['bulbs'] == [dict(position=[0, 2, 0], walls=[])]
    assert 'glow' not in by_id['lamp-002']
    glow_step = next(index for index, step in enumerate(steps) if step['step'] == 'bake lamp glow')
    first_lamp = next(index for index, step in enumerate(steps) if step.get('layer') == 'lamp-000')
    assert glow_step < first_lamp
    assert steps[glow_step]['bulbs'] == 2
    assert next(layer for layer in completed['layers'] if layer['id'] == 'sun-00')['bytes'] == 0
    assert (folder / 'baked' / 'baked.json').is_file()
    manifest = json.loads((path / 'scene.json').read_text())
    manifest['lamps'].append(dict(id='invented-private-id', samples=[source(None, 1)]))
    (path / 'scene.json').write_text(json.dumps(manifest))
    check_point_insets(folder)


if __name__ == '__main__':
    if '--' in sys.argv:
        calibrate(Path(sys.argv[sys.argv.index('--') + 1]))
    else:
        launch(__file__, check_cli)
