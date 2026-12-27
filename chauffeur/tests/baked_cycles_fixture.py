"""Shared launcher and invented geometry for the Cycles calibration scripts."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
BAKER = ROOT / 'tools' / 'bake_runner' / 'baked'


def launch(script, check_cli=None, *, timeout=58):
    blender = os.environ.get('BLENDER')
    if not blender:
        print('SKIP: set BLENDER to the Blender executable to run the Cycles calibration.')
        return
    with TemporaryDirectory() as folder:
        started = perf_counter()
        cmd = [blender, '--background', '--factory-startup', '--python-exit-code', '1',
               '--python', str(Path(script).resolve()), '--', folder]
        env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}
        env['OPTIX_CACHE_PATH'] = folder
        report = subprocess.run(cmd, cwd=ROOT, env=env, timeout=timeout, capture_output=True, text=True, errors='replace')
        print(report.stdout, end='')
        print(report.stderr, end='', file=sys.stderr)
        assert report.returncode == 0, report.returncode
        if check_cli is not None:
            check_cli(cmd, Path(folder), env, started)
        print(f'{Path(script).stem} passed in {perf_counter() - started:.1f} s.')


def panel(x, y, z, radius, down=False):
    import numpy as np

    corners = np.array([[x-radius, y, z-radius], [x-radius, y, z+radius],
                        [x+radius, y, z+radius], [x+radius, y, z-radius]])
    order = [[0, 1, 2], [0, 2, 3]] if not down else [[2, 1, 0], [3, 2, 0]]
    return corners[order]


def source(origin, cd, weight=1, **fields):
    return dict(origin=origin, cd=cd, weight=weight, **fields)


def fixture(folder, name, surfaces, charts, models=(), blockers=(), owners=(), lamps=(), suns=(),
            covers=(), colors=None):
    import numpy as np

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
