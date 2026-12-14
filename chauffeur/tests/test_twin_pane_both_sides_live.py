"""Live Chromium proof that every window and half-glass door pane is clear from both sides.

Run from chauffeur/: python tests/test_twin_pane_both_sides_live.py
Optional flags:
  --shots-dir <dir>   Directory for outside/inside PNGs (default: chauffeur/shots/glass)
  --prefix <text>     Filename prefix for screenshots (e.g. 'before' or 'after')
  --report-only       Print full raycast and pixel diagnostics without failing on blocked panes
"""
import argparse
import io
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_pane_both_sides_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from PIL import Image  # noqa: E402
from live_app import live_app  # noqa: E402

GPU_ARGS = ['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist']
STATE = {}
SERVED = None


def _rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _centred_wall(wid, level, p0, p1, height, thickness=0.5, exterior=True, extra=None):
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = (dx * dx + dy * dy) ** 0.5
    nx, ny = -dy / length * thickness / 2, dx / length * thickness / 2
    row = {
        'id': wid,
        'level': level,
        'from': list(p0),
        'to': list(p1),
        'height': height,
        'thickness': thickness,
        'exterior': exterior,
        'state': 'settled',
        'footprint': [
            [p0[0] + nx, p0[1] + ny],
            [p1[0] + nx, p1[1] + ny],
            [p1[0] - nx, p1[1] - ny],
            [p0[0] - nx, p0[1] - ny],
        ],
    }
    if extra:
        row.update(extra)
    return row


def _demo_plan(room_wall_mat_id, room_ceil_mat_id, cladding_mat_id):
    # Building 1: covers exterior window, interior window, room-finished window,
    # cladding + board-and-batten window, half-glass door, and L2 gable end walls
    # (flush + 1 ft jog) on a building that also has a small L3 attic level.
    b1_l1_outline = _rect(0, 0, 36, 26)
    b1_l2_outline = [[0, 7], [10, 7], [10, 6], [24, 6], [24, 20], [0, 20]]
    b1_l3_outline = _rect(0, 10, 8, 16)
    b1_walls = [
        # L1 perimeter
        _centred_wall('wall:l1-south', 'L1', [0, 0], [36, 0], 10, 0.5, True),
        _centred_wall('wall:l1-east', 'L1', [36, 0], [36, 26], 10, 0.5, True),
        _centred_wall('wall:l1-north', 'L1', [36, 26], [0, 26], 10, 0.5, True),
        _centred_wall('wall:l1-west', 'L1', [0, 26], [0, 0], 10, 0.5, True, {
            'cladding_split': {'material': {'id': cladding_mat_id}, 'height_ft': 4.5},
        }),
        # L1 interior partition
        _centred_wall('wall:l1-interior', 'L1', [18, 0.5], [18, 25.5], 10, 0.5, False),
        # L2 perimeter (with 1 ft jog on the front gable end)
        _centred_wall('wall:l2-front-jog', 'L2', [0, 7], [10, 7], 9, 0.5, True),
        _centred_wall('wall:l2-jog-return', 'L2', [10, 7], [10, 6], 9, 0.5, True),
        _centred_wall('wall:l2-front-main', 'L2', [10, 6], [24, 6], 9, 0.5, True),
        _centred_wall('wall:l2-right', 'L2', [24, 6], [24, 20], 9, 0.5, True),
        _centred_wall('wall:l2-back', 'L2', [24, 20], [0, 20], 9, 0.5, True),
        _centred_wall('wall:l2-left', 'L2', [0, 20], [0, 7], 9, 0.5, True),
        # L3 small attic enclosure
        _centred_wall('wall:l3-south', 'L3', [0, 10], [8, 10], 8, 0.5, True),
        _centred_wall('wall:l3-east', 'L3', [8, 10], [8, 16], 8, 0.5, True),
        _centred_wall('wall:l3-north', 'L3', [8, 16], [0, 16], 8, 0.5, True),
        _centred_wall('wall:l3-west', 'L3', [0, 16], [0, 10], 8, 0.5, True),
    ]
    b1_openings = [
        {'id': 'opening:ext-win', 'wall': 'wall:l1-south', 'kind': 'window', 'at': 7.0, 'width': 3.5, 'sill': 2.5, 'head': 7.5},
        {'id': 'opening:half-door', 'wall': 'wall:l1-south', 'kind': 'door', 'glass': 'half', 'at': 27.0, 'width': 3.0, 'sill': 0.0, 'head': 7.0},
        {'id': 'opening:int-win', 'wall': 'wall:l1-interior', 'kind': 'window', 'at': 12.5, 'width': 3.5, 'sill': 2.5, 'head': 7.5},
        {'id': 'opening:room-win', 'wall': 'wall:l1-east', 'kind': 'window', 'at': 13.0, 'width': 3.5, 'sill': 2.5, 'head': 7.5},
        {'id': 'opening:cladding-win', 'wall': 'wall:l1-west', 'kind': 'window', 'at': 13.0, 'width': 3.5, 'sill': 2.5, 'head': 7.5},
        {'id': 'opening:l2-jog-win', 'wall': 'wall:l2-front-jog', 'kind': 'window', 'at': 5.0, 'width': 3.0, 'sill': 2.5, 'head': 7.5},
        {'id': 'opening:l2-front-win', 'wall': 'wall:l2-front-main', 'kind': 'window', 'at': 7.0, 'width': 3.0, 'sill': 2.5, 'head': 7.5},
        {'id': 'opening:l2-back-win', 'wall': 'wall:l2-back', 'kind': 'window', 'at': 12.0, 'width': 3.0, 'sill': 2.5, 'head': 7.5},
    ]
    b1 = {
        'id': 'demo-house',
        'name': 'Demo House',
        'base': 0,
        'position': [0, 0],
        'rotation': 0,
        'materials': {'siding': {'id': 'siding'}},
        'levels': [
            {'id': 'L1', 'name': 'Ground', 'elevation': 0, 'ceiling': 10, 'outline': b1_l1_outline},
            {'id': 'L2', 'name': 'Upper', 'elevation': 11, 'ceiling': 9, 'outline': b1_l2_outline},
            {'id': 'L3', 'name': 'Attic', 'elevation': 21, 'ceiling': 8, 'outline': b1_l3_outline},
        ],
        'walls': b1_walls,
        'rooms': [
            {
                'id': 'room:l1-living',
                'name': 'Living',
                'level': 'L1',
                'polygon': _rect(18, 0, 36, 26),
                'wall_material': {'id': room_wall_mat_id},
                'ceiling_material': {'id': room_ceil_mat_id},
            },
            {
                'id': 'room:l2-suite',
                'name': 'Suite',
                'level': 'L2',
                'polygon': b1_l2_outline,
                'wall_material': {'id': room_wall_mat_id},
                'ceiling_material': {'id': room_ceil_mat_id},
            },
        ],
        'openings': b1_openings,
        'roof': {
            'sections': [
                {'id': 'roof:l2-main', 'level': 'L2', 'kind': 'gable', 'ridge': 'y', 'rect': [0, 6, 24, 20], 'plate': 20, 'pitch': 8, 'overhang': 1},
                {'id': 'roof:l1-front-left', 'level': 'L1', 'kind': 'gable', 'ridge': 'y', 'rect': [0, 0, 10, 7], 'plate': 10, 'pitch': 8, 'overhang': 1},
                {'id': 'roof:l1-front-right', 'level': 'L1', 'kind': 'gable', 'ridge': 'y', 'rect': [10, 0, 24, 6], 'plate': 10, 'pitch': 8, 'overhang': 1},
                {'id': 'roof:l1-back', 'level': 'L1', 'kind': 'gable', 'ridge': 'y', 'rect': [0, 20, 24, 26], 'plate': 10, 'pitch': 8, 'overhang': 1},
                {'id': 'roof:l1-east', 'level': 'L1', 'kind': 'gable', 'ridge': 'x', 'rect': [24, 0, 36, 26], 'plate': 10, 'pitch': 6, 'overhang': 1},
            ],
            'extensions': [],
        },
        'porches': [], 'stairs': [], 'fixtures': [], 'items': [], 'anchors': [], 'lights': [],
    }

    # Building 2: pure 2-storey house (no L3) with L2 end walls under a gable end
    # and abutting L1 lower roofs, testing both centred connected walls and a 1 ft jog.
    b2_l1_outline = _rect(0, 0, 24, 26)
    b2_l2_outline = [[0, 7], [10, 7], [10, 6], [24, 6], [24, 20], [0, 20]]
    b2_walls = [
        _centred_wall('wall:b2-l1-s', 'L1', [0, 0], [24, 0], 10, 0.5, True),
        _centred_wall('wall:b2-l1-e', 'L1', [24, 0], [24, 26], 10, 0.5, True),
        _centred_wall('wall:b2-l1-n', 'L1', [24, 26], [0, 26], 10, 0.5, True),
        _centred_wall('wall:b2-l1-w', 'L1', [0, 26], [0, 0], 10, 0.5, True),
        _centred_wall('wall:b2-l2-jog', 'L2', [0, 7], [10, 7], 9, 0.5, True),
        _centred_wall('wall:b2-l2-ret', 'L2', [10, 7], [10, 6], 9, 0.5, True),
        _centred_wall('wall:b2-l2-front', 'L2', [10, 6], [24, 6], 9, 0.5, True),
        _centred_wall('wall:b2-l2-e', 'L2', [24, 6], [24, 20], 9, 0.5, True),
        _centred_wall('wall:b2-l2-back', 'L2', [24, 20], [0, 20], 9, 0.5, True),
        _centred_wall('wall:b2-l2-w', 'L2', [0, 20], [0, 7], 9, 0.5, True),
    ]
    b2 = {
        'id': 'demo-two-storey',
        'name': 'Demo Two Storey',
        'base': 0,
        'position': [50, 0],
        'rotation': 0,
        'materials': {},
        'levels': [
            {'id': 'L1', 'name': 'Ground', 'elevation': 0, 'ceiling': 10, 'outline': b2_l1_outline},
            {'id': 'L2', 'name': 'Upper', 'elevation': 11, 'ceiling': 9, 'outline': b2_l2_outline},
        ],
        'walls': b2_walls,
        'rooms': [
            {'id': 'room:b2-l2', 'name': 'Bedroom', 'level': 'L2', 'polygon': b2_l2_outline,
             'wall_material': {'id': room_wall_mat_id}},
        ],
        'openings': [
            {'id': 'opening:b2-l2-jog', 'wall': 'wall:b2-l2-jog', 'kind': 'window', 'at': 5.0, 'width': 3.0, 'sill': 2.5, 'head': 7.5},
            {'id': 'opening:b2-l2-back', 'wall': 'wall:b2-l2-back', 'kind': 'window', 'at': 12.0, 'width': 3.0, 'sill': 2.5, 'head': 7.5},
        ],
        'roof': {
            'sections': [
                {'id': 'roof:b2-l2', 'level': 'L2', 'kind': 'gable', 'ridge': 'y', 'rect': [0, 6, 24, 20], 'plate': 20, 'pitch': 8, 'overhang': 1},
                {'id': 'roof:b2-l1-fl', 'level': 'L1', 'kind': 'gable', 'ridge': 'y', 'rect': [0, 0, 10, 7], 'plate': 10, 'pitch': 8, 'overhang': 1},
                {'id': 'roof:b2-l1-fr', 'level': 'L1', 'kind': 'gable', 'ridge': 'y', 'rect': [10, 0, 24, 6], 'plate': 10, 'pitch': 8, 'overhang': 1},
                {'id': 'roof:b2-l1-bk', 'level': 'L1', 'kind': 'gable', 'ridge': 'y', 'rect': [0, 20, 24, 26], 'plate': 10, 'pitch': 8, 'overhang': 1},
            ],
            'extensions': [],
        },
        'porches': [], 'stairs': [], 'fixtures': [], 'items': [], 'anchors': [], 'lights': [],
    }

    # Building 3: L2 low-plate bonus-room gable where section.plate sits near
    # L2.elevation (<= elevation + 0.5, so excluded from L2 storeyRoofs) and a
    # flush 0.33 ft solid exterior end wall stops at w.height (9 ft) below the
    # gable peak, matching the east-end arrangement.
    b3_l1_outline = _rect(0, 0, 24, 30)
    b3_l2_outline = _rect(0, 4, 24, 26)
    b3_walls = [
        _centred_wall('wall:b3-l1-s', 'L1', [0, 0], [24, 0], 10, 0.5, True),
        _centred_wall('wall:b3-l1-e', 'L1', [24, 0], [24, 30], 10, 0.5, True),
        _centred_wall('wall:b3-l1-n', 'L1', [24, 30], [0, 30], 10, 0.5, True),
        _centred_wall('wall:b3-l1-w', 'L1', [0, 30], [0, 0], 10, 0.5, True),
        _centred_wall('wall:b3-l2-s', 'L2', [0, 4], [24, 4], 4.5, 0.33, True),
        _centred_wall('wall:b3-l2-east', 'L2', [24, 4], [24, 26], 9, 0.33, True),
        _centred_wall('wall:b3-l2-n', 'L2', [24, 26], [0, 26], 7, 0.33, True),
        _centred_wall('wall:b3-l2-w', 'L2', [0, 26], [0, 4], 9, 0.33, True),
    ]
    b3 = {
        'id': 'demo-low-plate',
        'name': 'Demo Low Plate Gable',
        'base': 0,
        'position': [0, 40],
        'rotation': 0,
        'materials': {},
        'levels': [
            {'id': 'L1', 'name': 'Ground', 'elevation': 0, 'ceiling': 10, 'outline': b3_l1_outline},
            {'id': 'L2', 'name': 'Upper', 'elevation': 11, 'ceiling': 9, 'outline': b3_l2_outline},
        ],
        'walls': b3_walls,
        'rooms': [
            {'id': 'room:b3-l2', 'name': 'Bonus', 'level': 'L2', 'polygon': b3_l2_outline,
             'wall_material': {'id': room_wall_mat_id}},
        ],
        'openings': [
            {'id': 'opening:b3-l2-east-1', 'wall': 'wall:b3-l2-east', 'kind': 'window', 'at': 7.0, 'width': 4.0, 'sill': 2.0, 'head': 7.5},
            {'id': 'opening:b3-l2-east-2', 'wall': 'wall:b3-l2-east', 'kind': 'window', 'at': 15.0, 'width': 4.0, 'sill': 2.0, 'head': 7.5},
        ],
        'roof': {
            'sections': [
                {'id': 'roof:b3-l2-bonus', 'level': 'L2', 'kind': 'gable', 'ridge': 'x', 'rect': [0, 0, 24, 30], 'plate': 11.1, 'pitch': 10, 'overhang': 1},
            ],
            'extensions': [],
        },
        'porches': [], 'stairs': [], 'fixtures': [], 'items': [], 'anchors': [], 'lights': [],
    }
    return {
        'schema': 'chauffeur.twin.plan/2',
        'units': 'ft',
        'site': {'lot': _rect(-15, -15, 90, 85)},
        'materials': {},
        'buildings': [b1, b2, b3],
    }


CASES = [
    ('ext_window', 'demo-house', 'opening:ext-win'),
    ('int_window', 'demo-house', 'opening:int-win'),
    ('room_window', 'demo-house', 'opening:room-win'),
    ('cladding_batten_window', 'demo-house', 'opening:cladding-win'),
    ('half_glass_door', 'demo-house', 'opening:half-door'),
    ('l2_gable_end', 'demo-house', 'opening:l2-back-win'),
    ('l2_gable_front', 'demo-house', 'opening:l2-front-win'),
    ('l2_gable_jog', 'demo-house', 'opening:l2-jog-win'),
    ('l2_two_storey_back', 'demo-two-storey', 'opening:b2-l2-back'),
    ('l2_two_storey_jog', 'demo-two-storey', 'opening:b2-l2-jog'),
    ('l2_low_plate_gable', 'demo-low-plate', 'opening:b3-l2-east-1'),
    ('l2_low_plate_gable_2', 'demo-low-plate', 'opening:b3-l2-east-2'),
]


def _seed():
    from services import storage, twin_library, twin_materials, twin_store
    from test_twin_view_live import _stub_urlopen
    twin_library._urlopen = _stub_urlopen
    storage.patch_settings({'auth_enforce': True})
    storage.add_member({'id': 'alpha-parent', 'name': 'Pat', 'role': 'parent', 'email': 'pat@example.com'})
    storage.set_member_password('alpha-parent', 'correct horse battery staple')
    STATE['token'] = storage.create_member_token('alpha-parent')
    room_wall = twin_materials.create(
        {'name': 'Warm Plaster', 'params': {'tint': '#dfd6c8', 'roughness': 0.85}}, 'alpha-parent')['id']
    room_ceil = twin_materials.create(
        {'name': 'Matte Ceiling', 'params': {'tint': '#f3f1ec', 'roughness': 0.9}}, 'alpha-parent')['id']
    cladding_mat = twin_materials.create(
        {'name': 'Lower Brick', 'params': {'tint': '#9e5c47', 'roughness': 0.88}}, 'alpha-parent')['id']
    plan = _demo_plan(room_wall, room_ceil, cladding_mat)
    twin_store.push_round(plan, 'build')
    twin_store.publish(twin_store.current_id())


def _serve():
    global SERVED
    if SERVED is None:
        SERVED = live_app(_seed)
    return SERVED


def _mean_centre_rgb(png_bytes, radius=10):
    img = Image.open(io.BytesIO(png_bytes)).convert('RGB')
    cx, cy = img.width // 2, img.height // 2
    crop = img.crop((cx - radius, cy - radius, cx + radius + 1, cy + radius + 1))
    pixels = list(crop.get_flattened_data()) if hasattr(crop, 'get_flattened_data') else list(crop.getdata())
    return [round(sum(p[i] for p in pixels) / len(pixels), 1) for i in range(3)]


PROBE_JS = r"""async ({buildingId, openingId, side, beaconVisible}) => {
  const THREE = await import('three');
  const v = window.__twin;
  const FT = 0.3048;
  const b = v.plan.buildings.find(x => x.id === buildingId);
  const o = b.openings.find(x => x.id === openingId);
  const w = b.walls.find(x => x.id === o.wall);
  const l = b.levels.find(x => x.id === w.level);
  const dx = w.to[0] - w.from[0], dy = w.to[1] - w.from[1], len = Math.hypot(dx, dy);
  const cx = w.from[0] + dx * o.at / len, cy = w.from[1] + dy * o.at / len;
  const cz = l.elevation + (o.kind === 'door' ? o.sill + (o.head - o.sill) * 0.75 : (o.sill + o.head) / 2);

  // Determine outward normal for exterior walls (point away from level outline interior).
  let nx = dy / len, ny = -dx / len;
  const inPoly = (poly, x, y) => {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const xi = poly[i][0], yi = poly[i][1], xj = poly[j][0], yj = poly[j][1];
      if (((yi > y) !== (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi) + xi)) inside = !inside;
    }
    return inside;
  };
  if (w.exterior && l.outline?.length >= 3 && inPoly(l.outline, cx + nx * 0.6, cy + ny * 0.6)) {
    nx = -nx; ny = -ny;
  }

  const base = b.base || 0;
  const ang = (b.rotation || 0) * Math.PI / 180;
  const pos = b.position || [0, 0];
  const toWorld = (x, y, z) => new THREE.Vector3(
    (Math.cos(ang) * x - Math.sin(ang) * y + pos[0]) * FT,
    (z + base) * FT,
    -(Math.sin(ang) * x + Math.cos(ang) * y + pos[1]) * FT
  );
  const sign = side === 'outside' ? 1 : -1;
  // Camera stands 2.8 ft on `side`; bright neon magenta beacon stands 2.6 ft on the opposite side.
  const camPos = toWorld(cx + sign * nx * 2.8, cy + sign * ny * 2.8, cz);
  const target = toWorld(cx, cy, cz);
  const beaconPos = toWorld(cx - sign * nx * 2.6, cy - sign * ny * 2.6, cz);

  if (!window.__glassBeacon) {
    const geo = new THREE.BoxGeometry(2.2 * FT, 2.2 * FT, 2.2 * FT);
    const mat = new THREE.MeshBasicMaterial({ color: 0xff00ff, toneMapped: false });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.name = 'test-glass-beacon';
    mesh.userData.reflectionExclude = true;
    v.scene.add(mesh);
    window.__glassBeacon = mesh;
  }
  window.__glassBeacon.position.copy(beaconPos);
  window.__glassBeacon.visible = !!beaconVisible;
  window.__glassBeacon.updateMatrixWorld(true);

  const c = v.controls;
  if (c) { c.minDistance = 0; c.maxDistance = Infinity; c.minPolarAngle = 0; c.maxPolarAngle = Math.PI; }
  v.scene.traverse(obj => { if (obj.name === 'level-targets') obj.visible = false; });
  v.setCameraState({ position: camPos.toArray(), target: target.toArray() });
  v.scene.updateMatrixWorld(true);
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

  // Raycast along camera -> target through the pane (offset slightly along wall to avoid exact box diagonal tie).
  const tx = dx / len, ty = dy / len;
  const rayStart = toWorld(cx + sign * nx * 2.2 + tx * 0.07, cy + sign * ny * 2.2 + ty * 0.07, cz + 0.05);
  const rayEnd = toWorld(cx - sign * nx * 2.2 + tx * 0.07, cy - sign * ny * 2.2 + ty * 0.07, cz + 0.05);
  const rayDir = rayEnd.clone().sub(rayStart);
  const rayDist = rayDir.length();
  rayDir.normalize();

  const shown = o => { for (let p = o; p; p = p.parent) if (!p.visible) return false; return true; };
  const meshes = [];
  v.scene.traverse(obj => {
    if (!obj.isMesh || obj.layers.isEnabled(31) || obj === window.__glassBeacon || !shown(obj)) return;
    meshes.push(obj);
  });
  const hits = new THREE.Raycaster(rayStart, rayDir, 0, rayDist).intersectObjects(meshes, false).map(h => {
    const m = Array.isArray(h.object.material) ? h.object.material[0] : h.object.material;
    const chain = [];
    for (let p = h.object; p; p = p.parent) if (p.name) chain.push(p.name);
    let range = '';
    if (h.object.userData?.snapRanges && h.faceIndex != null) {
      const vi = h.faceIndex * 3;
      const r = h.object.userData.snapRanges.find(r => vi >= r.start && vi < r.start + r.count);
      if (r) range = `${r.kind}:${r.pieceId}`;
    }
    return {
      distFt: +(h.distance / FT).toFixed(3),
      material: m?.name || '',
      transparent: !!m?.transparent,
      opacity: m?.opacity ?? 1,
      side: m?.side ?? 0,
      reflection: m?.userData?.reflection?.kind || '',
      chain: chain.slice(0, 4).join(' < '),
      range,
    };
  });
  return { hits, reflectionInfo: v.reflectionInfo?.() || null };
}"""


def run_suite(shots_dir=None, prefix='', report_only=False):
    served = _serve()
    if served is None:
        raise AssertionError('Playwright is required for live pane visibility verification')
    from playwright.sync_api import sync_playwright

    if shots_dir:
        Path(shots_dir).mkdir(parents=True, exist_ok=True)

    failures = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', args=GPU_ARGS)
        try:
            for tier in ('high', 'medium'):
                context = browser.new_context(viewport={'width': 960, 'height': 640}, color_scheme='dark')
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('console', lambda m: m.type == 'error' and errors.append(m.text))
                page.add_init_script(
                    "if (location.protocol.startsWith('http')) { try {"
                    f"localStorage.setItem('chauffeur_admin_token', {json.dumps(STATE['token'])});"
                    "localStorage.setItem('chauffeur_admin_token_for', 'alpha-parent');"
                    "} catch (e) {} }"
                )
                try:
                    page.goto(served.url(f'house/twin?tier={tier}&test=1&neighbourhood=0'))
                    page.wait_for_function('() => window.__twin?.ready === true', timeout=90000, polling=500)
                    page.add_style_tag(content='.twin-level-targets { display: none !important; }')
                    # Pin sunny midday so exterior reflections and lighting are bright and deterministic.
                    page.evaluate("() => { window.__twin.setClock('2026-06-21T16:00:00Z', {shadows: true}); }")
                    # Wait for exterior reflection probes to finish their initial capture (debounce is 1.5s).
                    page.wait_for_function(
                        """() => {
                            const info = window.__twin?.reflectionInfo?.();
                            if (!info || !info.probes?.length) return true;
                            return !info.pending && info.probes.every(p => p.fresh && p.captures > 0);
                        }""",
                        timeout=30000,
                        polling=500,
                    )

                    canvas = page.locator('canvas').first
                    for case_name, building_id, opening_id in CASES:
                        for side in ('outside', 'inside'):
                            # Sample with beacon hidden, then beacon visible.
                            page.evaluate(PROBE_JS, {
                                'buildingId': building_id, 'openingId': opening_id,
                                'side': side, 'beaconVisible': False,
                            })
                            rgb_off = _mean_centre_rgb(canvas.screenshot())

                            res = page.evaluate(PROBE_JS, {
                                'buildingId': building_id, 'openingId': opening_id,
                                'side': side, 'beaconVisible': True,
                            })
                            png_on = canvas.screenshot()
                            rgb_on = _mean_centre_rgb(png_on)

                            if shots_dir and tier == 'high':
                                fname = f'{prefix + "-" if prefix else ""}{case_name}-{side}.png'
                                (Path(shots_dir) / fname).write_bytes(png_on)

                            hits = res['hits']
                            non_glass = [h for h in hits if h['material'] != 'glass']
                            glass_hits = [h for h in hits if h['material'] == 'glass']
                            # Beacon is pure magenta (#ff00ff): looking through clear glass shifts R & B
                            # strongly upward relative to G and relative to the no-beacon baseline.
                            magenta_gain = ((rgb_on[0] - rgb_off[0]) + (rgb_on[2] - rgb_off[2])) / 2.0 - (rgb_on[1] - rgb_off[1])
                            magenta_dominance = min(rgb_on[0], rgb_on[2]) - rgb_on[1]

                            ok_rays = len(non_glass) == 0 and len(glass_hits) >= 1
                            ok_pixels = magenta_gain > 30 and magenta_dominance > 30
                            status = 'OK  ' if (ok_rays and ok_pixels) else 'FAIL'
                            print(
                                f'{status} tier={tier:<6} case={case_name:<22} side={side:<7} '
                                f'off={rgb_off} on={rgb_on} gain={magenta_gain:5.1f} dom={magenta_dominance:5.1f} '
                                f'hits={[(h["material"], h["distFt"], h["chain"], h["range"]) for h in hits]}',
                                flush=True,
                            )
                            if not ok_rays or not ok_pixels:
                                failures.append((tier, case_name, side, rgb_off, rgb_on, hits))
                    unexpected = [e for e in errors if not e.startswith('Failed to load resource')]
                    if unexpected:
                        failures.append((tier, 'page-errors', '', None, None, unexpected))
                finally:
                    context.close()
        finally:
            browser.close()
    served.stop()

    if failures and not report_only:
        raise AssertionError(f'{len(failures)} pane visibility failures: {failures[:5]}')
    return failures


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--shots-dir', default=str(ROOT / 'shots' / 'glass'))
    parser.add_argument('--prefix', default='')
    parser.add_argument('--report-only', action='store_true')
    args = parser.parse_args()
    failures = run_suite(shots_dir=args.shots_dir, prefix=args.prefix, report_only=args.report_only)
    print(f'Summary: {len(failures)} failures')
    sys.exit(0 if (args.report_only or not failures) else 1)
