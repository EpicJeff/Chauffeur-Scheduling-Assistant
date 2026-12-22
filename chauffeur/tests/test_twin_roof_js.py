"""Roof surfaces for the house editor (spec docs/superpowers/specs/
2026-11-07-house-editor-design.md section 8; plan
docs/superpowers/plans/2026-11-07-house-editor-slice-1.md Task 3): section
heights, the envelope that makes valleys and hips where sections meet, and a
mesh whose every triangle lies on that envelope. Runs static/twin/twin_roof.js
under node (copied to a temp .mjs so node loads it as a module).

Skips (rather than fails) when node is unavailable.

Run from chauffeur/:  python tests/test_twin_roof_js.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULE = os.path.join(ROOT, 'static', 'twin', 'twin_roof.js')
LOT58 = os.path.join(ROOT, 'tests', 'fixtures', 'twin_lot58_roof.json')

HIP = {'kind': 'hip', 'rect': [0, 0, 40, 20], 'ridge': 'x', 'pitch': 12, 'plate': 10, 'overhang': 0}
GABLE_X = {**HIP, 'kind': 'gable'}
CROSS = {'kind': 'gable', 'rect': [15, 15, 25, 35], 'ridge': 'y', 'pitch': 12, 'plate': 10, 'overhang': 0}
SHED = {'kind': 'shed', 'rect': [0, 0, 10, 20], 'low_side': 'x1', 'pitch': 3, 'plate': 9, 'overhang': 1}
FLAT = {'kind': 'flat', 'rect': [0, 0, 10, 10], 'pitch': 0, 'plate': 9, 'overhang': 0.5}
UNEVEN = {'kind': 'hip', 'rect': [0, 0, 40, 20], 'ridge': 'x', 'pitch': 12, 'plate': 10, 'overhang': 0,
          'pitches': {'y0': 6, 'y1': 12, 'x0': 12, 'x1': 12}}


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def close(a, b, tol=1e-6):
    return len(a) == len(b) and all(x is not None and abs(x - y) <= tol for x, y in zip(a, b))


DRIVER = r"""
import * as roof from './twin_roof.mjs';
const job = JSON.parse(process.argv[2]);
if (job.cover) {
  const sections = job.cover, mesh = roof.roofMesh(sections), p = mesh.positions, n = p.length / 9;
  const pts = job.points || [];
  if (!job.points) for (const s of sections) {
    const [x0, y0, x1, y1] = s.rect;
    for (let x = x0 + 0.25; x < x1; x += 0.5) for (let y = y0 + 0.25; y < y1; y += 0.5) pts.push([x, y]);
  }
  let holes = 0, wrong = 0;
  const holeSamples = [];
  for (const [x, y] of pts) {
    let hit = null;
    for (let i = 0; i < n && hit === null; i++) {
      const ax = p[i*9], ay = p[i*9+1], bx = p[i*9+3], by = p[i*9+4], cx = p[i*9+6], cy = p[i*9+7];
      const d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy);
      if (Math.abs(d) < 1e-12) continue;
      const l1 = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / d;
      const l2 = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / d;
      const l3 = 1 - l1 - l2;
      if (l1 >= -1e-9 && l2 >= -1e-9 && l3 >= -1e-9) hit = l1 * p[i*9+2] + l2 * p[i*9+5] + l3 * p[i*9+8];
    }
    const h = roof.heightAt(sections, x, y);
    if (hit === null) { holes++; if (holeSamples.length < 5) holeSamples.push([x, y]); }
    else if (Math.abs(hit - h) > 0.01) wrong++;
  }
  console.log(JSON.stringify({points: pts.length, holes, wrong, holeSamples}));
} else if (job.steps) {
  // stepFaces(sections): triangles in plan feet, z up, nine floats each.
  const q = roof.stepFaces(job.steps);
  console.log(JSON.stringify({float32: q instanceof Float32Array, positions: Array.from(q)}));
} else if (job.raw) {
  // roofMesh(sections) as plain arrays: roof triangles and every gable end's triangles.
  const mesh = roof.roofMesh(job.raw);
  console.log(JSON.stringify({positions: Array.from(mesh.positions), section: Array.from(mesh.section),
    gables: (mesh.gables || []).map(g => ({section: g.section, positions: Array.from(g.positions)}))}));
} else if (job.call) {
  console.log(JSON.stringify(job.args.map(a => roof[job.call](...a))));
} else {
  const sections = job.mesh;
  const mesh = roof.roofMesh(sections);
  const p = mesh.positions, n = p.length / 9;
  let maxError = 0, buried = 0, uncovered = 0;
  for (let i = 0; i < n; i++) {
    const cx = (p[i*9] + p[i*9+3] + p[i*9+6]) / 3, cy = (p[i*9+1] + p[i*9+4] + p[i*9+7]) / 3,
          cz = (p[i*9+2] + p[i*9+5] + p[i*9+8]) / 3;
    const h = roof.heightAt(sections, cx, cy);
    if (h === null) { uncovered++; continue; }
    maxError = Math.max(maxError, Math.abs(cz - h));
    if (cz < h - 0.01) buried++;
  }
  let gableAbove = 0;
  for (const g of mesh.gables || []) {
    const q = g.positions;
    for (let i = 0; i < q.length / 9; i++) {
      const cx = (q[i*9] + q[i*9+3] + q[i*9+6]) / 3, cy = (q[i*9+1] + q[i*9+4] + q[i*9+7]) / 3,
            cz = (q[i*9+2] + q[i*9+5] + q[i*9+8]) / 3;
      const h = roof.heightAt(sections, cx, cy);
      if (h !== null && cz > h + 0.01) gableAbove++;
    }
  }
  const area = (q, i) => {
    const ax = q[i*9+3]-q[i*9], ay = q[i*9+4]-q[i*9+1], az = q[i*9+5]-q[i*9+2];
    const bx = q[i*9+6]-q[i*9], by = q[i*9+7]-q[i*9+1], bz = q[i*9+8]-q[i*9+2];
    const cx = ay*bz-az*by, cy = az*bx-ax*bz, cz = ax*by-ay*bx;
    return [Math.hypot(cx, cy, cz) / 2, cz];
  };
  let downward = 0;
  for (let i = 0; i < n; i++) if (area(p, i)[1] <= 0) downward++;
  const gableAreas = (mesh.gables || []).map(g => {
    let a = 0; for (let i = 0; i < g.positions.length / 9; i++) a += area(g.positions, i)[0]; return a;
  });
  const gableTriangles = (mesh.gables || []).reduce((t, g) => t + g.positions.length / 9, 0);
  console.log(JSON.stringify({triangles: n, sectionOf: mesh.section.length, maxError, buried, uncovered, gableAbove,
                              downward, gableAreas, gableTriangles}));
}
"""


class Node:
    def __init__(self):
        self.node = shutil.which('node')
        self.dir = tempfile.mkdtemp(prefix='twin_roof_js_')
        shutil.copy(MODULE, os.path.join(self.dir, 'twin_roof.mjs'))
        shutil.copy(os.path.join(os.path.dirname(MODULE), 'roof_supports.js'), self.dir)
        shutil.copy(os.path.join(os.path.dirname(MODULE), 'trim_dims.js'), self.dir)
        with open(os.path.join(self.dir, 'driver.mjs'), 'w', encoding='utf-8') as f:
            f.write(DRIVER)

    def run(self, job):
        out = subprocess.run([self.node, os.path.join(self.dir, 'driver.mjs'), json.dumps(job)],
                             capture_output=True, text=True, timeout=60, cwd=self.dir)
        if out.returncode != 0:
            raise AssertionError(out.stderr[-2000:])
        return json.loads(out.stdout.strip().splitlines()[-1])

    def call(self, name, *args):
        return self.run({'call': name, 'args': [list(a) for a in args]})

    def mesh(self, sections):
        return self.run({'mesh': sections})


def scenario_section_heights(js):
    h = js.call('sectionHeight', [HIP, 20, 10], [HIP, 5, 10], [HIP, 20, 2], [GABLE_X, 5, 10], [HIP, 50, 50])
    check(h[:4] == [20, 15, 12, 20] and h[4] is None, h)


def scenario_shed_flat_and_overhang(js):
    h = js.call('sectionHeight', [SHED, 10, 5], [SHED, 0, 5], [SHED, 10.5, 5], [FLAT, 5, 5], [FLAT, 10.4, 5])
    check(close(h, [9, 11.5, 8.875, 9, 9]), h)


def scenario_uneven_pitches(js):
    h = js.call('sectionHeight', [UNEVEN, 20, 2], [UNEVEN, 20, 18])
    check(close(h, [11, 12]), h)   # front slope 6:12 two feet in, rear slope 12:12 two feet in


def scenario_envelope_makes_the_valley(js):
    h = js.call('heightAt', [[HIP, CROSS], 20, 18], [[HIP, CROSS], 16, 18], [[HIP, CROSS], 20, 30],
                [[HIP, CROSS], 100, 100])
    check(close(h[:3], [15, 12, 15]) and h[3] is None, h)


def scenario_every_triangle_lies_on_the_envelope(js):
    with open(LOT58, encoding='utf-8') as f:
        lot58 = json.load(f)['sections']
    for name, sections in (('hip', [HIP]), ('gable', [GABLE_X]), ('cross', [HIP, CROSS]),
                           ('shed', [SHED]), ('lot58', lot58)):
        r = js.mesh(sections)
        check(r['triangles'] > 0 and r['sectionOf'] == r['triangles'], (name, r))
        check(r['maxError'] < 0.01 and r['uncovered'] == 0, (name, r))


def scenario_the_roof_has_no_holes(js):
    # Review finding (Codex, 2026-11-07): subtracting another section's whole
    # footprint instead of its active face removes valid surface; at (16, 18)
    # the HIP is 12 and the CROSS 11, but the CROSS's far plane extended is 19.
    r = js.run({'cover': [HIP, CROSS], 'points': [[16, 18], [20, 18], [16, 10], [20, 30], [24, 16]]})
    check(r['holes'] == 0 and r['wrong'] == 0, r)
    with open(LOT58, encoding='utf-8') as f:
        lot58 = json.load(f)['sections']
    for name, sections in (('hip', [HIP]), ('cross', [HIP, CROSS]), ('shed', [SHED]), ('lot58', lot58)):
        r = js.run({'cover': sections})
        check(r['points'] > 0 and r['holes'] == 0 and r['wrong'] == 0, (name, r))


def scenario_nothing_hides_under_another_section(js):
    with open(LOT58, encoding='utf-8') as f:
        lot58 = json.load(f)['sections']
    for name, sections in (('cross', [HIP, CROSS]), ('lot58', lot58)):
        r = js.mesh(sections)
        check(r['buried'] == 0 and r['gableAbove'] == 0, (name, r))


def scenario_gable_ends_exist_and_face_out(js):
    # Review finding: gableAbove == 0 passes when no gable ends are produced.
    r = js.mesh([GABLE_X])
    check(r['gableTriangles'] == 2 and abs(sum(r['gableAreas']) - 200) < 1e-3, r)   # two ends of 20 x 10 / 2
    flat_over = {'kind': 'flat', 'rect': [-5, -5, 3, 25], 'pitch': 0, 'plate': 12, 'overhang': 0}
    gable = {'kind': 'gable', 'rect': [0, 0, 40, 20], 'ridge': 'x', 'pitch': 12, 'plate': 10, 'overhang': 0}
    r = js.mesh([gable, flat_over])
    check(abs(sum(r['gableAreas']) - (100 + 64)) < 1e-3, r)   # far end whole (100); near end only above z=12: 8 high x 16 wide / 2 = 64


def scenario_every_roof_triangle_faces_up(js):
    with open(LOT58, encoding='utf-8') as f:
        lot58 = json.load(f)['sections']
    for name, sections in (('hip', [HIP]), ('cross', [HIP, CROSS]), ('shed', [SHED]), ('lot58', lot58)):
        r = js.mesh(sections)
        check(r['downward'] == 0, (name, r))


# ---- step faces (plan docs/superpowers/plans/2026-11-08-house-editor-whole-building-draft.md, Task 3)

STEP_A = {'kind': 'hip', 'rect': [0, 0, 20, 20], 'ridge': 'x', 'pitch': 6, 'plate': 10, 'overhang': 0}
STEP_B = {'kind': 'hip', 'rect': [20, 5, 30, 15], 'ridge': 'x', 'pitch': 6, 'plate': 8, 'overhang': 0}


def _triangles(flat):
    return [flat[i:i + 9] for i in range(0, len(flat) - 8, 9)]


def _normal(t):
    """Unit normal (by winding) and area of one triangle of nine floats."""
    u = [t[3] - t[0], t[4] - t[1], t[5] - t[2]]
    v = [t[6] - t[0], t[7] - t[1], t[8] - t[2]]
    n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
    a = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5
    return ([c / a for c in n] if a > 1e-12 else [0, 0, 0]), a / 2


def _in_triangle_2d(p, a, b, c, eps=1e-6):
    d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
    if abs(d) < 1e-12:
        return False
    l1 = ((b[1] - c[1]) * (p[0] - c[0]) + (c[0] - b[0]) * (p[1] - c[1])) / d
    l2 = ((c[1] - a[1]) * (p[0] - c[0]) + (a[0] - c[0]) * (p[1] - c[1])) / d
    return l1 >= -eps and l2 >= -eps and 1 - l1 - l2 >= -eps


def test_step_face_between_overlapping_hips(js):
    """Hip A (plate 10) meets the lower hip B (plate 8) along x = 20, both
    pitch 6, no overhang. The step faces fill the vertical gap there: their
    area is within 2% of the integral of (A - B) over the shared boundary
    (y 5..15, where both sections stand), they lie in the plane x = 20, cover
    every point of the gap, and face +x: outward from the upper section
    towards the lower one, as gable ends face out of theirs. A's other edges
    drop to nothing (free eaves), which is not a step, so they add no area."""
    ys = [5 + (i + 0.5) * 10 / 100 for i in range(100)]
    a = js.call('sectionHeight', *[[STEP_A, 20, y] for y in ys])
    b = js.call('sectionHeight', *[[STEP_B, 20, y] for y in ys])
    integral = sum(ha - hb for ha, hb in zip(a, b)) * 10 / 100
    check(abs(integral - 20) < 1e-6, ('fixture: A is 10 and B is 8 along x = 20, y 5..15', integral))
    r = js.run({'steps': [STEP_A, STEP_B]})
    check(r['float32'], 'stepFaces must return a Float32Array')
    flat = r['positions']
    check(flat and len(flat) % 9 == 0, ('no step faces', len(flat)))
    tris = _triangles(flat)
    area = sum(_normal(t)[1] for t in tris)
    check(abs(area - integral) <= 0.02 * integral, ('step face area', round(area, 4), 'want', integral))
    off_plane = [t for t in tris if any(abs(t[i] - 20) > 1e-3 for i in (0, 3, 6))]
    check(not off_plane, ('step triangles off the x = 20 plane', off_plane[:3]))
    inward = [t for t in tris if _normal(t)[1] > 1e-9 and _normal(t)[0][0] < 0.99]
    check(not inward, ('step triangles must face +x (towards the lower section)', inward[:3]))
    holes = []
    for i in range(20):
        y = 5.25 + i * 0.5
        for z in (8.05, 8.5, 9.0, 9.5, 9.95):
            if not any(_in_triangle_2d((y, z), (t[1], t[2]), (t[4], t[5]), (t[7], t[8])) for t in tris):
                holes.append((y, z))
    check(not holes, (f'{len(holes)}/100 points of the gap are open (y, z)', holes[:8]))


def test_no_step_where_continuous(js):
    """Two coplanar sections that touch give no step faces, with their
    overhangs reaching over each other (a drop to nothing at a free edge is
    not a step either)."""
    flat_a = {'kind': 'flat', 'rect': [0, 0, 10, 10], 'pitch': 0, 'plate': 9, 'overhang': 0.5}
    flat_b = {**flat_a, 'rect': [10, 0, 20, 10]}
    gable_a = {'kind': 'gable', 'rect': [0, 0, 20, 20], 'ridge': 'x', 'pitch': 9, 'plate': 10, 'overhang': 1}
    gable_b = {**gable_a, 'rect': [20, 0, 40, 20]}
    for name, sections in (('flats', [flat_a, flat_b]), ('gables', [gable_a, gable_b])):
        r = js.run({'steps': sections})
        check(r['float32'], 'stepFaces must return a Float32Array')
        area = sum(_normal(t)[1] for t in _triangles(r['positions']))
        check(area < 1e-6, (name, 'step faces where the roof is continuous', len(r['positions']) // 9, round(area, 4)))


# ---- per-end roof ends (.superpowers/sdd/2026-11-08-house-editor-roofs-from-photos task 2):
# a gable or hip section may carry ends {<end>: 'gable'|'hip'|'clip'}; ridge x has
# ends x0 and x1, ridge y has y0 and y1. Absent ends: a gable has gable ends and a
# hip hipped ends. A clip end is a gable end whose top third of the rise is a small hip.

def _gable_tris(raw):
    return [t for g in raw['gables'] for t in _triangles(g['positions'])]


def _tris_on_plane(tris, axis, value, tol=1e-3):
    """Triangles whose three vertices all lie on the vertical plane axis = value
    (axis 0 is x, 1 is y)."""
    return [t for t in tris if all(abs(t[i + axis] - value) <= tol for i in (0, 3, 6))]


def test_mixed_ends_gable_then_hip(js):
    """Ridge-x gable 40 x 20, 12:12, plate 10, rise 10: ends x0 gable, x1 hip.
    The x0 end is a vertical gable triangle (plane x = 0, 20 wide x 10 high);
    the x1 end slopes like a hip, so near x1 at mid-depth the roof is below
    the ridge, and no gable stands at x = 40."""
    section = {**GABLE_X, 'ends': {'x0': 'gable', 'x1': 'hip'}}
    h = js.call('heightAt', [[section], 39, 10], [[section], 38, 10], [[section], 1, 10],
                [[section], 20, 10], [[section], 20, 3])
    check(close(h, [11, 12, 20, 20, 13]), ('x1 hips down at 12:12; x0 keeps the ridge to the wall', h))
    raw = js.run({'raw': [section]})
    tris = _gable_tris(raw)
    at_x0, at_x1 = _tris_on_plane(tris, 0, 0), _tris_on_plane(tris, 0, 40)
    check(len(at_x0) == len(tris) and tris, ('every gable triangle stands in the plane x = 0', len(tris), len(at_x0)))
    check(not at_x1, ('no gable end at the hipped x1 end', at_x1[:2]))
    check(abs(sum(_normal(t)[1] for t in at_x0) - 100) < 1e-3, ('x0 gable is the whole 20 x 10 triangle',
                                                              sum(_normal(t)[1] for t in at_x0)))
    outward = [t for t in at_x0 if _normal(t)[0][0] > -0.99]
    check(not outward, ('the x0 gable faces -x, out of the section', outward[:2]))
    r = js.mesh([section])
    check(r['maxError'] < 0.01 and r['uncovered'] == 0 and r['downward'] == 0 and r['gableAbove'] == 0, r)
    r = js.run({'cover': [section]})
    check(r['points'] > 0 and r['holes'] == 0 and r['wrong'] == 0, r)
    # the same on a ridge-y section: y1 gable, y0 hip
    ridge_y = {'kind': 'gable', 'rect': [0, 0, 20, 40], 'ridge': 'y', 'pitch': 12, 'plate': 10, 'overhang': 0,
               'ends': {'y0': 'hip', 'y1': 'gable'}}
    h = js.call('heightAt', [[ridge_y], 10, 1], [[ridge_y], 10, 39])
    check(close(h, [11, 20]), ('ridge y: y0 hips down, y1 keeps the ridge to the wall', h))
    tris = _gable_tris(js.run({'raw': [ridge_y]}))
    check(tris and len(_tris_on_plane(tris, 1, 40)) == len(tris), ('ridge y: only a gable at y = 40', len(tris)))


def test_a_hip_can_end_in_a_gable(js):
    """A hip with ends {x0: 'gable'} keeps its x1 hip and stands a gable at x0."""
    section = {**HIP, 'ends': {'x0': 'gable'}}
    h = js.call('heightAt', [[section], 1, 10], [[section], 39, 10])
    check(close(h, [20, 11]), ('x0 now a gable, x1 still a hip', h))
    tris = _gable_tris(js.run({'raw': [section]}))
    check(tris and len(_tris_on_plane(tris, 0, 0)) == len(tris), ('a gable at x = 0 only', len(tris)))


def test_clip_end_is_a_wall_to_two_thirds_then_slopes(js):
    """Ridge-x gable 40 x 20, 12:12, plate 10, rise 10, ends x0 clip. The x0 end
    is a vertical wall up to plate + 2/3 rise = 16.667 and slopes above it: at
    the wall line mid-depth the roof is 16.667 and it climbs to the ridge (20)
    going in; where the rake is below 16.667 it is the plain gable slope. The
    x0 gable is the 100 sq ft triangle less its top third (3.333 high, 6.667
    wide: 11.11), so 88.89; the x1 gable stays whole (100)."""
    top = 10 + 10 * 2 / 3
    section = {**GABLE_X, 'ends': {'x0': 'clip'}}
    h = js.call('heightAt', [[section], 0, 10], [[section], 0, 3], [[section], 0.5, 10],
                [[section], 20, 10], [[section], 40, 10])
    check(abs(h[0] - top) < 0.01, ('the clip wall tops out at two-thirds of the rise', h[0], top))
    check(abs(h[1] - 13) < 1e-6, ('below the clip the end is the plain gable rake', h[1]))
    check(top < h[2] < 20, ('above the wall the clip slopes up towards the ridge', h[2]))
    check(abs(h[3] - 20) < 1e-6 and abs(h[4] - 20) < 1e-6, ('ridge intact; x1 still a full gable', h))
    raw = js.run({'raw': [section]})
    tris = _gable_tris(raw)
    at_x0, at_x1 = _tris_on_plane(tris, 0, 0), _tris_on_plane(tris, 0, 40)
    check(len(at_x0) + len(at_x1) == len(tris), ('gable triangles are vertical, at x = 0 or x = 40', len(tris)))
    a0 = sum(_normal(t)[1] for t in at_x0)
    a1 = sum(_normal(t)[1] for t in at_x1)
    check(abs(a0 - (100 - 100 / 9)) < 0.01, ('clipped gable area', a0, 'want', 100 - 100 / 9))
    check(abs(a1 - 100) < 1e-3, ('the plain x1 gable is whole', a1))
    zmax = max(t[i] for t in at_x0 for i in (2, 5, 8))
    check(abs(zmax - top) < 0.01, ('the clipped gable wall stops at two-thirds of the rise', zmax))
    r = js.mesh([section])
    check(r['maxError'] < 0.01 and r['uncovered'] == 0 and r['downward'] == 0 and r['gableAbove'] == 0, r)
    r = js.run({'cover': [section]})
    check(r['points'] > 0 and r['holes'] == 0 and r['wrong'] == 0, r)


def _canonical(flat, nd=3):
    """Order-independent form of a triangle list: vertices rounded, each
    triangle rotated (winding kept) to start at its smallest vertex, sorted."""
    out = []
    for t in _triangles(flat):
        v = [tuple(round(c, nd) + 0.0 for c in t[i:i + 3]) for i in (0, 3, 6)]
        k = v.index(min(v))
        out.append(v[k:] + v[:k])
    return sorted(out)


def test_coplanar_rake_keeps_one_skin(js):
    main = dict(id='main', kind='gable', rect=[-10, 0, 10, 20], ridge='y', plate=10, pitch=8, overhang=1)
    # The narrower gable meets the main rake at y=20. Their right slopes
    # coincide because they share the right eave and pitch.
    rear = {**main, 'id': 'rear', 'rect': [-8, 20, 10, 35]}
    raw = js.run({'raw': [main, rear]})
    x, y = 4.123, 20.37  # Inside the rake strip, away from triangle borders.
    hits = []
    for ax, ay, az, bx, by, bz, cx, cy, cz in _triangles(raw['positions']):
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(det) < 1e-12:
            continue
        a = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / det
        b = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / det
        c = 1 - a - b
        if min(a, b, c) >= -1e-9:
            hits.append(a * az + b * bz + c * cz)
    check(len(hits) == 1, ('coplanar rake must have one roof skin', hits))
    check(close(hits, [10 + (10 - x) * 8 / 12]), hits)


def _mesh_digest(js, sections):
    import hashlib
    raw = js.run({'raw': sections})
    body = json.dumps({'roof': _canonical(raw['positions']),
                       'gables': sorted((g['section'], _canonical(g['positions'])) for g in raw['gables'])})
    return hashlib.sha256(body.encode()).hexdigest()[:16], len(raw['positions']) // 9


_NO_ENDS_DIGESTS = {
    # Recorded 2026-11-08 from twin_roof.js before per-end support (commit 213cf85a).
    'gable_x': '6edc33826ab12030',
    'hip': '362b091e6acac903',
    'hip_cross': '0202616e36183dd5',
    'uneven': '8fff4b69eade93c1',
    'ridge_y_overhang': 'd3111f06ec4ffe0c',
    'lot58': '4a78c3fb07546dd6',
}


def _no_ends_cases():
    with open(LOT58, encoding='utf-8') as f:
        lot58 = json.load(f)['sections']
    ridge_y = {'kind': 'gable', 'rect': [0, 0, 20, 40], 'ridge': 'y', 'pitch': 9, 'plate': 10, 'overhang': 1.5}
    return {'gable_x': [GABLE_X], 'hip': [HIP], 'hip_cross': [HIP, CROSS], 'uneven': [UNEVEN],
            'ridge_y_overhang': [ridge_y], 'lot58': lot58}


def test_no_ends_is_unchanged(js):
    """Without ends every mesh (roof and gable triangles) is exactly today's, and
    ends that only restate the default (gable ends on a gable, hip ends on a hip)
    change nothing."""
    cases = _no_ends_cases()
    for name, sections in cases.items():
        digest, n = _mesh_digest(js, sections)
        check(digest == _NO_ENDS_DIGESTS[name], (name, 'mesh changed without ends', digest, n))
    default_ends = {'x': ('x0', 'x1'), 'y': ('y0', 'y1')}
    for name, sections in cases.items():
        restated = [{**s, 'ends': {e: s['kind'] for e in default_ends[s['ridge']]}}
                    if s['kind'] in ('gable', 'hip') else s for s in sections]
        check(_mesh_digest(js, restated)[0] == _NO_ENDS_DIGESTS[name], (name, 'default ends changed the mesh'))


def test_solid_roof_clipping(js):
    s = {**GABLE_X, 'rect': [0, 0, 10, 10], 'plate': 9, 'overhang': 0.5}
    footprint = [[2, -.2], [3, -.2], [3, .8], [2, .8]]
    check(js.call('roofsOver', [[s], footprint, 0])[0] == [s], 'roof over full footprint')
    check(js.call('roofsOver', [[s], footprint, 12])[0] == [], 'roof below base is not cover')
    check(js.call('roofsUnder', [[s], footprint, 10, 18])[0] == [s], 'lower roof supports upper wall')
    check(js.call('roofsUnder', [[s], footprint, 0, 18])[0] == [], 'roof overhead is not support')
    slope_footprint = [[2, 3], [3, 3], [3, 7], [2, 7]]
    check(js.call('roofsOver', [[s], slope_footprint, 10.5])[0] == [s], 'slope above base covers even when its plate is below base')
    check(js.call('roofsUnder', [[s], slope_footprint, 10.5, 18])[0] == [], 'plate below base cannot make an overhead slope a support')
    tri = [2, -.2, 0, 3, -.2, 12, 3, .8, 12]
    below = js.call('clipTrianglesBelowRoofs', [tri, [s]])[0]
    above = js.call('clipTrianglesAboveRoofTops', [tri, [s]])[0]
    check(below and above, 'both clipping directions retain geometry')
    for i in range(0, len(below), 3):
        x, y, z = below[i:i+3]
        check(z <= 9 + y - .25 + .05 + 1e-6, 'kept below sloped underside')
    for i in range(0, len(above), 3):
        x, y, z = above[i:i+3]
        check(z >= 9 + y - 1e-6, 'kept above sloped top')
    outside = [-3, -3, 20, -2, -3, 20, -2, -2, 20]
    check(js.call('clipTrianglesBelowRoofs', [outside, [s]])[0] == outside, 'outside passes unchanged')
    vertical = [2, 0, 0, 2, 0, 15, 2, 1, 15]
    check(js.call('clipTrianglesBelowRoofs', [vertical, [s], {'thickness': 1, 'tuck': 0}])[0], 'vertical face clipping')
    for kind in ('hip', 'shed', 'flat'):
        cover = {**s, 'kind': kind, 'low_side': 'y0'}
        check(js.call('clipTrianglesBelowRoofs', [tri, [cover]])[0], kind + ' clipping')
    check(js.call('roofsOver', [[s], [[30,30],[31,30],[31,31],[30,31]], 0])[0] == [], 'bounded footprint')
    line = [[2, 0], [3, 0], [3, 0], [2, 0]]
    check(js.call('roofsOver', [[s], line, 0])[0] == [s], 'vertical siding has a line footprint')
    check(js.call('roofsOver', [[s], list(reversed(footprint)), 0])[0] == [s], 'clockwise footprint')
    check(js.call('roofsOver', [[s], [2, -.2, 3, .8], 0])[0] == [s], 'bounds footprint')
    check(js.call('clipTrianglesBelowRoofs', [tri, []])[0] == tri, 'empty cover preserves bytes')
    check(js.call('clipTrianglesAboveRoofTops', [outside, [s]])[0] == outside, 'outside support preserves bytes')
    low = {**s, 'kind': 'flat', 'plate': 6}
    result = js.call('clipTrianglesBelowRoofs', [tri, [s, low]])[0]
    check(result and all(result[i] <= 5.8 + 1e-6 for i in range(2, len(result), 3)), 'lowest covering solid wins')
    result = js.call('clipTrianglesAboveRoofTops', [tri, [s, low]])[0]
    check(result and all(result[i+2] >= 9 + result[i+1] - 1e-6 for i in range(0, len(result), 3)), 'highest support wins')
    check(js.call('roofsUnder', [[s], footprint, 10, 5])[0] == [], 'roof above entire piece is not a support')
    rotated = {**s, 'roof_frame': {'origin': [0, 0], 'angle': 1.5707963267948966}}
    rotated_footprint = [[-y, x] for x, y in footprint]
    check(js.call('roofsOver', [[rotated], rotated_footprint, 0])[0] == [rotated], 'turned roof footprint')


if __name__ == '__main__':
    if not shutil.which('node'):
        print('  ..  skipped (node not available)')
    else:
        js = Node()
        failed = []
        for fn in (test_solid_roof_clipping, scenario_section_heights,
                   scenario_shed_flat_and_overhang,
                   scenario_uneven_pitches,
                   scenario_envelope_makes_the_valley,
                   scenario_every_triangle_lies_on_the_envelope,
                   scenario_the_roof_has_no_holes,
                   scenario_nothing_hides_under_another_section,
                   scenario_gable_ends_exist_and_face_out,
                   scenario_every_roof_triangle_faces_up,
                   test_coplanar_rake_keeps_one_skin,
                   test_step_face_between_overlapping_hips,
                   test_no_step_where_continuous,
                   test_mixed_ends_gable_then_hip,
                   test_a_hip_can_end_in_a_gable,
                   test_clip_end_is_a_wall_to_two_thirds_then_slopes,
                   test_no_ends_is_unchanged):
            try:
                fn(js)
            except Exception:
                failed.append(fn.__name__)
                print('  FAIL', fn.__name__)
                traceback.print_exc()
            else:
                print('  ok ', fn.__name__)
        sys.exit(1 if failed else 0)
