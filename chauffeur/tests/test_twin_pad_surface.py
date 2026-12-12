"""Sloped pad surface contract: JS and Python agree, corners exact, edges linear, planes reproduced."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.pop('HA_BASE_URL', None)
from services import twin_pad_surface as surface
from services.twin_terrain import inside

SQUARE = [[0, 0], [20, 0], [20, 12], [0, 12]]
ELL = [[0, 0], [16, 0], [16, 6], [6, 6], [6, 14], [0, 14]]
PADS = {
    'flat': {'polygon': SQUARE, 'height': 1.5, 'blend': 6},
    'zero rise': {'polygon': SQUARE, 'height': 1.5, 'rise_ft': [0, 0, 0, 0]},
    'square': {'polygon': SQUARE, 'height': 1, 'rise_ft': [0, 2, 3.5, -1], 'blends': [6, 2, 0, 10]},
    'square cw': {'polygon': SQUARE[::-1], 'height': 1, 'rise_ft': [-1, 3.5, 2, 0]},
    'ell': {'polygon': ELL, 'height': -2, 'rise_ft': [0, 1, 4, 2, 0.5, 3], 'blend': 4},
    'ell cw': {'polygon': ELL[::-1], 'height': -2, 'rise_ft': [3, 0.5, 2, 4, 1, 0]},
}
PLANE = lambda p: 0.3 + 0.1*p[0] - 0.25*p[1]


def samples(poly):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    points = [[x/2, y/2] for x in range(int(min(xs))*2, int(max(xs))*2+1) for y in range(int(min(ys))*2, int(max(ys))*2+1)]
    points = [p for p in points if inside(poly, p)]
    for i, a in enumerate(poly):
        b = poly[(i+1) % len(poly)]
        points += [[a[k]+(b[k]-a[k])*t for k in (0, 1)] for t in (0, .13, .5, .87)]
    return points


def js_values(cases):
    node = shutil.which('node')
    assert node, 'node is required for the JS half of this contract'
    script = r"""
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const m = await import(pathToFileURL(process.argv[1]).href);
const cases = JSON.parse(readFileSync(0, 'utf8'));
const out = cases.map(({pad, points, edges}) => ({
  surface: points.map(([x, y]) => m.padSurfaceAt(pad, x, y)),
  edges: edges.map(([i, t]) => m.padEdgeAt(pad, i, t)),
  range: m.padHeightRange(pad), reach: m.padMaxBlend(pad), sloped: m.padSloped(pad),
}));
process.stdout.write(JSON.stringify(out));
"""
    result = subprocess.run([node, '--input-type=module', '-e', script, str(ROOT / 'static/twin/pad_surface.js')],
                            input=json.dumps(cases), capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def near(a, b, tol=1e-9):
    assert abs(a-b) <= tol, f'{a} != {b}'


def run():
    plane = {'polygon': ELL, 'height': 0, 'rise_ft': [PLANE(p) for p in ELL]}
    cases = []
    for name, pad in list(PADS.items()) + [('plane', plane)]:
        edges = [[i, t] for i in range(len(pad['polygon'])) for t in (0, .25, 1)]
        cases.append({'name': name, 'pad': pad, 'points': samples(pad['polygon']), 'edges': edges})
    js = js_values(cases)
    for case, out in zip(cases, js):
        pad, name = case['pad'], case['name']
        py = [surface.surface_at(pad, p) for p in case['points']]
        for a, b in zip(py, out['surface']):
            near(a, b, 1e-9)
        for (i, t), e in zip(case['edges'], out['edges']):
            h, bl = surface.edge_at(pad, i, t)
            near(h, e['height']); near(bl, e['blend'])
        assert list(surface.height_range(pad)) == out['range'], name
        assert surface.max_blend(pad) == out['reach'], name
        assert surface.sloped(pad) == out['sloped'], name
        poly = pad['polygon']
        for i, c in enumerate(poly):
            near(surface.surface_at(pad, c), surface.corner_height(pad, i))
        for i, a in enumerate(poly):
            b = poly[(i+1) % len(poly)]
            for t in (.1, .5, .9):
                near(surface.surface_at(pad, [a[k]+(b[k]-a[k])*t for k in (0, 1)]), surface.edge_at(pad, i, t)[0], 1e-7)
        if not surface.sloped(pad):
            assert all(v == pad['height'] for v in py + out['surface']), name
    for p in samples(ELL):
        near(surface.surface_at(plane, p), PLANE(p), 1e-7)
    for name in ('square', 'ell'):
        flipped = PADS[name + ' cw']
        for p in samples(PADS[name]['polygon']):
            near(surface.surface_at(PADS[name], p), surface.surface_at(flipped, p), 1e-7)
    assert surface.max_blend(PADS['square']) == 10 and surface.max_blend(PADS['flat']) == 6

    ok = {'polygon': SQUARE, 'height': 1, 'rise_ft': [0, 1, 2, 3], 'blends': [0, 1, 2, 50]}
    assert surface.slope_error(ok) is None
    zero = {'polygon': SQUARE, 'height': 1, 'rise_ft': [0, 0, 0, 0]}
    assert surface.slope_error(zero) is None and 'rise_ft' not in zero
    # Both relative rise and absolute corner height have their own bounds.
    for height,rise in ((-20,60),(20,-60)):
        assert surface.slope_error({'polygon': SQUARE, 'height': height, 'rise_ft': [rise]*4})
    for height,rise in ((-20,50),(20,-50)):
        assert surface.slope_error({'polygon': SQUARE, 'height': height, 'rise_ft': [rise]*4}) is None
    validation = [
        {'polygon': SQUARE, 'height': h, 'rise_ft': [r]*4}
        for h,r in ((-20,60),(20,-60),(-20,50),(20,-50),(1,50),(1,0))]
    script = r"""
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const {padSlopeError}=await import(pathToFileURL(process.argv[1]).href);
console.log(JSON.stringify(JSON.parse(readFileSync(0,'utf8')).map(pad=>({error:padSlopeError(pad),pad}))));
"""
    result = subprocess.run([shutil.which('node'),'--input-type=module','-e',script,
                            str(ROOT/'static/twin/pad_surface.js')],input=json.dumps(validation),
                            capture_output=True,text=True,timeout=60)
    assert result.returncode == 0, result.stderr
    for pad,actual in zip(validation,json.loads(result.stdout)):
        assert surface.slope_error(pad) == actual['error']
        assert pad == actual['pad']
    for change in ({'rise_ft': [0, 1, 2]}, {'rise_ft': [0, 1, 2, math.nan]}, {'rise_ft': [0, 0, 0, 50]},
                   {'rise_ft': 'x'}, {'rise_ft': [0, 0, 0, True]}, {'blends': [1, 2, 3]}, {'blends': [1, 2, 3, -1]},
                   {'blends': [1, 2, 3, 51]}, {'blends': [1, 2, 3, None]}):
        bad = {'polygon': SQUARE, 'height': 1, **change}
        assert surface.slope_error(bad), change
    print('pad surface contract ok')


if __name__ == '__main__':
    run()
