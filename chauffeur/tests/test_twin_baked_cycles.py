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
        assert (path / 'failed-cli' / 'lamp-000.png').exists()
        assert not (path / 'failed-cli' / 'baked.json').exists()
        print(f'Cycles calibration and command failure passed in {perf_counter() - started:.1f} s.')


def calibrate(folder):
    import math
    import numpy as np

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BAKER))
    from bake_layers import CyclesBake, SceneExport, bake_folder, lamp_sources, point_burial
    from pack_layers import correct_surface, repair_points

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
    bake = CyclesBake(scene)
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

    # A horizontal white sun lights the vertical reflector at x=0. The
    # receiver at x=1 faces it and sees the analytic finite-square form factor.
    def vertical(radius, x, toward):
        return panel(0, x, 0, radius, down=not toward)[..., [1, 2, 0]]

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

    cover_path = fixture('cover', np.concatenate([panel(0, 0, 0, .06), panel(3, 0, 0, .3)]),
                         [(0, 4, 4), (2, 20, 4, 40)], covers=panel(0, .5, 0, .06), colors=[0, 0, 0, 0, 1, 1])
    cover = CyclesBake(SceneExport(cover_path))
    cover.light('lamp', dict(id='bright', samples=[source([0, 2, 0], 7), source([3, .15, 0], 3)]))
    high, mask = cover.surface(64, 'combined')
    color, _ = cover.surface(1, 'color')
    np.testing.assert_allclose(color[0, 6:10, 6:10], .8, rtol=.01)
    raw, _ = cover.surface(16)
    reference, _ = cover.surface(1024)
    np.divide(high, color, out=high, where=color > 0)
    energy = correct_surface(high, raw, mask)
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
    light = np.array([[0, 0, 0], [1, 1, 1], [3, 3, 3]], np.float32)
    repair_points(light, np.array([[0, 1, 2]]), buried)
    np.testing.assert_allclose(light[0], 2)

    # Exercise the production pack and progress path. With a bad second
    # source, lamp-000 can be packed but the manifest must never appear.
    path = fixture('cli', panel(0, 0, 0, .05), [(0, 4, 4)], lamps=lamps[:1], suns=[[0, 1, 0]])
    bake_folder(path, folder / 'baked')
    assert (folder / 'baked' / 'baked.json').is_file()
    manifest = json.loads((path / 'scene.json').read_text())
    manifest['lamps'].append(dict(id='bad', samples=[source(None, 1)]))
    (path / 'scene.json').write_text(json.dumps(manifest))


if __name__ == '__main__':
    if '--' in sys.argv:
        calibrate(Path(sys.argv[sys.argv.index('--') + 1]))
    else:
        launch()
