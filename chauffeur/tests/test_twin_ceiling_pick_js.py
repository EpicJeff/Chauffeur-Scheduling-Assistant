"""Ceiling pick & lamp fixture placement tests (real twin_view + library + fixtures in node)."""
import os
import sys
from pathlib import Path

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from twin_editor_dom import PRELUDE, run_node  # noqa: E402

DRIVER = PRELUDE + r"""
const THREE = await import('three');
const { mountTwin } = await import(file('static/twin/twin_view.js'));
const { contains, FT } = await import(file('static/twin/twin_generator.js'));
const { createLibrary } = await import(file('static/twin/editor/library.js'));
const { createFixtureEditor } = await import(file('static/twin/editor/fixtures.js'));

const square = (x, y, w, h = w) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
const wallsFor = (level, x, y, w, h, height) => square(x, y, w, h).map((from, i, p) => ({
  id: `${level}w${i}`, level, from, to: p[(i + 1) % 4], height, thickness: 0.5, exterior: true, state: 'settled',
}));
const kit = () => ({
  materials: Object.fromEntries(['floor', 'patio_concrete', 'siding', 'interior_wall', 'roof', 'trim',
    'window_frame', 'door', 'porch_ceiling', 'base', 'lattice', 'counter', 'stainless', 'lawn', 'paving']
    .map(role => [role, { asset: role, color: '#ccddee' }])),
  manifest: {},
});

function planFlat1({ ceiling = true, flat = true } = {}) {
  const mat = ceiling ? { ceiling: { id: 'interior_wall' } } : {};
  return {
    materials: mat,
    buildings: [{
      id: 'h', position: [0, 0], rotation: 0, base: 0, materials: mat,
      levels: [{ id: 'L1', elevation: 0, ceiling: 9, outline: square(0, 0, 20, 16) }],
      rooms: [{ id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled',
        ...(flat ? {} : { flat_ceiling: false }),
        ...(ceiling ? { ceiling_material: { id: 'interior_wall' } } : {}) }],
      walls: wallsFor('L1', 0, 0, 20, 16, 9),
      openings: [],
      roof: { sections: [{ id: 'rf1', kind: 'flat', rect: [0, 0, 20, 16], plate: 9, pitch: 0, ridge: 'x', overhang: 1, level: 'L1' }], flags: [], extensions: [] },
      roofs: [], dormers: [], porches: [], stairs: [], fixtures: [], items: [], anchors: [], lights: [],
    }],
    site: { lot: square(-20, -20, 60, 56), hardscape: [], planting: [], furniture: [], terraces: [] },
    light_fixtures: { 'light.a': [] },
  };
}

function planOpenPlanTwoRooms({ r1Ceiling = true, r2Ceiling = true, r1Flat = true, r2Flat = true } = {}) {
  const p = planFlat1({ ceiling: false });
  p.buildings[0].rooms = [
    { id: 'r1', level: 'L1', polygon: square(0, 0, 10, 16), state: 'settled',
      ...(r1Flat ? {} : { flat_ceiling: false }),
      ...(r1Ceiling ? { ceiling_material: { id: 'interior_wall' } } : {}) },
    { id: 'r2', level: 'L1', polygon: square(10, 0, 10, 16), state: 'settled',
      ...(r2Flat ? {} : { flat_ceiling: false }),
      ...(r2Ceiling ? { ceiling_material: { id: 'interior_wall' } } : {}) },
  ];
  return p;
}

function planVault1({ ceiling = true, flat = false } = {}) {
  const p = planFlat1({ ceiling, flat });
  p.buildings[0].roof.sections = [{
    id: 'rf1', kind: 'gable', rect: [0, 0, 20, 16], plate: 9, pitch: 6, ridge: 'x', overhang: 1, level: 'L1',
  }];
  return p;
}

function planTwoStorey({ partial = false, r1Ceiling = true, r2Ceiling = true } = {}) {
  const w1 = partial ? 28 : 20, w2 = partial ? 16 : 20;
  const sections = partial
    ? [{ id: 'rf_hi', kind: 'gable', rect: [0, 0, 16, 16], plate: 17, pitch: 6, ridge: 'x', overhang: 1, level: 'L2' },
       { id: 'rf_lo', kind: 'gable', rect: [16, 0, 28, 16], plate: 9, pitch: 6, ridge: 'x', overhang: 1, level: 'L1' }]
    : [{ id: 'rf1', kind: 'gable', rect: [0, 0, 20, 16], plate: 17, pitch: 6, ridge: 'x', overhang: 1, level: 'L2' }];
  return {
    materials: {},
    buildings: [{
      id: 'h', position: [0, 0], rotation: 0, base: 0, materials: {},
      levels: [
        { id: 'L1', elevation: 0, ceiling: 9, outline: square(0, 0, w1, 16) },
        { id: 'L2', elevation: 9, ceiling: 8, outline: square(0, 0, w2, 16) },
      ],
      rooms: [
        { id: 'r1', level: 'L1', polygon: square(0, 0, w1, 16), state: 'settled',
          ...(r1Ceiling ? { ceiling_material: { id: 'interior_wall' } } : {}) },
        { id: 'r2', level: 'L2', polygon: square(0, 0, w2, 16), state: 'settled',
          ...(r2Ceiling ? { ceiling_material: { id: 'interior_wall' } } : {}) },
      ],
      walls: [...wallsFor('L1', 0, 0, w1, 16, 9), ...wallsFor('L2', 0, 0, w2, 16, 8)],
      openings: [],
      roof: { sections, flags: [], extensions: [] },
      roofs: [], dormers: [], porches: [], stairs: [], fixtures: [], items: [], anchors: [], lights: [],
    }],
    site: { lot: square(-20, -20, 70, 56), hardscape: [], planting: [], furniture: [], terraces: [] },
    light_fixtures: { 'light.a': [] },
  };
}

async function mountScene(plan, { editor = true } = {}) {
  const shell = new Element(); if (editor) shell.className = 'editor-shell';
  const host = new Element(); shell.append(host); document.body.append(shell);
  const view = await mountTwin(host, { plan, kit: kit(), tier: 'low', bake: false });
  const signal = new AbortController();
  const tools = { selection: () => ({}), setTool() {}, select() {}, haLink: { state: () => ({ devices: [] }) } };
  const library = createLibrary({ view, kit: kit(), getPlan: () => plan, tools, op: async () => {}, canEdit: () => true, signal: signal.signal });
  const centerEvent = () => {
    const r = view.renderer3.domElement.getBoundingClientRect();
    return { clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, button: 0, pointerId: 1 };
  };
  const look = (camFt, tgtFt) => {
    view.controls.minPolarAngle = 0;
    view.controls.maxPolarAngle = Math.PI;
    view.camera.aspect = 1440 / 900;
    view.camera.updateProjectionMatrix();
    view.setCameraState({
      position: [camFt[0] * FT, camFt[2] * FT, -camFt[1] * FT],
      target: [tgtFt[0] * FT, tgtFt[2] * FT, -tgtFt[1] * FT],
    });
  };
  return {
    view, library, tools, signal, centerEvent, look,
    dispose() { signal.abort(); view.dispose(); shell.remove(); },
  };
}

const near = (a, b, tol = 0.05, msg = '') => assert.ok(Math.abs(a - b) <= tol, `${msg}: ${a} not within ${tol} of ${b}`);

await test('model_part_hit_has_point_and_normal',async()=>{
 for(const site of [false,true]){
  const plan=planFlat1(),s=await mountScene(plan),b=plan.buildings[0];
  try{
   b.position=[30,10];b.rotation=90;b.base=2;
   const piece={id:'cube-host',asset:'cube',level:'L1',at:[4,5,12]};
   if(site)plan.site.furniture=[piece];else b.items=[piece];
   const centre=site?[4,5,12]:[25,14,14];
   const mesh=new THREE.Mesh(new THREE.BoxGeometry(2*FT,2*FT,2*FT),new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));
   mesh.position.set(centre[0]*FT,centre[2]*FT,-centre[1]*FT);
   mesh.userData={kind:site?'furniture':'item',pieceId:piece.id,buildingId:site?null:b.id,partKey:'body'};s.view.scene.add(mesh);
   s.view.pick=()=>({kind:mesh.userData.kind,id:piece.id,building:site?null:b.id});
   for(const side of [false,true]){
    s.look([centre[0]+(side?5:0),centre[1],centre[2]+(side?0:5)],centre);
    s.view.camera.position.set((centre[0]+(side?5:0))*FT,(centre[2]+(side?0:5))*FT,-centre[1]*FT);
    s.view.camera.up.set(...(side?[0,1,0]:[0,0,-1]));
    s.view.camera.lookAt(centre[0]*FT,centre[2]*FT,-centre[1]*FT);s.view.camera.updateMatrixWorld(true);
    const hit=s.library.surfaceAt(s.centerEvent());assert.equal(hit?.kind,'model-part');
    const expected=site?[5,5,12]:[4,4,12];
    if(!side){if(site)expected.splice(0,3,4,5,13);else expected.splice(0,3,4,5,13);}
    hit.point.forEach((v,i)=>near(v,expected[i],1e-6,'local point'));
    near(Math.hypot(...hit.normal),1,1e-6);hit.normal.forEach((v,i)=>near(v,(side?[1,0,0]:[0,0,1])[i],1e-6));
    assert.equal(hit.worldPoint.length,3);
   }
   assert.equal(s.library.surfaceAt(s.centerEvent(),{skip:[mesh.userData.kind]}),null);
  }finally{s.dispose();}
 }
});

await test('two_storey_lower_room_upward_ray_resolves_to_lower_ceiling', async () => {
  for (const partial of [false, true]) {
    const plan = planTwoStorey({ partial, r1Ceiling: true, r2Ceiling: true });
    const s = await mountScene(plan);
    try {
      const cx = partial ? 8 : 10, cy = 8;
      // Steep and shallow rays from inside lower room r1 looking up at its ceiling (z = 8.18)
      const rays = [
        [[cx, cy - 1.5, 4], [cx, cy, 8.18]],
        [[cx, cy + 1.5, 4], [cx, cy, 8.18]],
        [[cx - 1.5, cy, 4], [cx, cy, 8.18]],
        [[cx + 1.5, cy, 4], [cx, cy, 8.18]],
        [[cx, cy - 5.5, 4], [cx, cy + 4.0, 8.18]],
        [[cx - 5.5, cy, 4], [cx + 4.0, cy, 8.18]],
      ];
      for (const [cam, tgt] of rays) {
        s.look(cam, tgt);
        const surf = s.library.surfaceAt(s.centerEvent(), { modelParts: false });
        assert.ok(surf, `partial=${partial} ray ${cam}->${tgt} should hit lower ceiling`);
        assert.equal(surf.kind, 'room', `partial=${partial}`);
        assert.equal(surf.piece.id, 'r1', `partial=${partial}: must pick lower room r1, not ${surf.piece.id}`);
        assert.equal(surf.level, 'L1');
        assert.equal(surf.surface, 'ceiling');
        near(surf.point[2], 8.18, 0.05, `partial=${partial} ceiling z`);
      }
    } finally { s.dispose(); }
  }
});

await test('shallow_upward_rays_from_four_directions_never_land_outside_room_polygon', async () => {
  // Test both cutaway (no visible ceiling mesh -> plane fallback) and un-ceilinged room
  for (const [label, plan, setupView] of [
    ['flat_no_ceiling', planFlat1({ ceiling: false }), () => {}],
    ['flat_level_cutaway', planFlat1({ ceiling: true }), v => v.setView('h:L1')],
    ['two_storey_level_cutaway', planTwoStorey({ partial: true }), v => v.setView('h:L1')],
  ]) {
    const s = await mountScene(plan);
    try {
      setupView(s.view);
      const room = plan.buildings[0].rooms[0];
      // Remove exterior walls temporarily on a plane-only check OR aim very shallow so ray exits room box
      // First test through real walls/proxies from 4 directions at very shallow upward angles
      const dirs = [
        ['N', [10, 14, 7.5], [10, 26, 8.2]],
        ['S', [10, 2, 7.5], [10, -10, 8.2]],
        ['E', [18, 8, 7.5], [30, 8, 8.2]],
        ['W', [2, 8, 7.5], [-10, 8, 8.2]],
      ];
      for (const [dir, cam, tgt] of dirs) {
        s.look(cam, tgt);
        // Skip walls so the ray hits the room proxy side directly (as happens through a window or open doorway)
        const surf = s.library.surfaceAt(s.centerEvent(), { skip: ['wall'], modelParts: false });
        if (surf) {
          assert.equal(surf.kind, 'room', `${label} ${dir}`);
          assert.equal(surf.surface, 'ceiling', `${label} ${dir}`);
          assert.ok(contains(room.polygon, [surf.point[0], surf.point[1]]),
            `${label} ${dir}: point [${surf.point[0].toFixed(2)}, ${surf.point[1].toFixed(2)}] must stay inside room polygon`);
        }
      }
    } finally { s.dispose(); }
  }
});

await test('vaulted_sloped_ceiling_beats_roof_proxy_from_inside', async () => {
  const plan = planVault1();
  const s = await mountScene(plan);
  try {
    // Look at the sloped portion of the vaulted ceiling from N and S (off the y=8 ridge)
    // At y = 12, roof top = 9 + (16-12)*0.5 = 11.0, drawn ceiling = 11.0 - 0.25 - 0.02 = 10.73
    for (const [cam, tgt, expZ] of [
      [[10, 3, 4], [10, 12, 10.73], 10.73],
      [[10, 13, 4], [10, 4, 10.73], 10.73],
      [[10, 6.5, 4], [10, 8, 12.73], 12.73],
    ]) {
      s.look(cam, tgt);
      const surf = s.library.surfaceAt(s.centerEvent(), { modelParts: false });
      assert.ok(surf, `vaulted ray ${cam}->${tgt} should hit ceiling`);
      assert.equal(surf.kind, 'room', `must pick room ceiling, not ${surf.kind}`);
      assert.equal(surf.piece.id, 'r1');
      assert.equal(surf.surface, 'ceiling');
      near(surf.point[2], expZ, 0.08, `vaulted ceiling z for ${cam}->${tgt}`);
    }
    // Looking down from outside at the roof ridge still picks roof, not room ceiling
    s.look([10, -15, 25], [10, 8, 13]);
    const extHit = s.view.pick(s.centerEvent().clientX, s.centerEvent().clientY);
    assert.equal(extHit?.kind, 'roof', 'exterior roof pick must remain unchanged');
  } finally { s.dispose(); }
});

await test('floor_slab_hit_from_below_resolves_to_ceiling_of_room_beneath', async () => {
  // Lower room r1 has NO ceiling (flat_ceiling: false, no material); upper room r2 HAS floor slab at z=8.2..9.0.
  const plan = planTwoStorey({ partial: false, r1Ceiling: false, r2Ceiling: true });
  plan.buildings[0].rooms[0].flat_ceiling = false;
  const s = await mountScene(plan);
  try {
    s.look([10, 6.5, 4], [10, 8, 8.2]);
    const surf = s.library.surfaceAt(s.centerEvent(), { modelParts: false });
    assert.ok(surf, 'slab hit from below must resolve');
    assert.equal(surf.kind, 'room');
    assert.equal(surf.piece.id, 'r1', `must resolve to lower room r1, not ${surf.piece.id}`);
    assert.equal(surf.level, 'L1');
    assert.equal(surf.surface, 'ceiling');
    near(surf.point[2], 8.2, 0.05, 'slab underside height');

    // Also when a `floor:L2` slab mesh is hit directly from below, resolve to the room beneath.
    const origPick = s.view.pick;
    s.view.pick = () => ({ kind: 'floor', id: 'floor:L2', pieceId: 'floor:L2', building: 'h', buildingId: 'h', level: 'L2', point: [10 * FT, 8.2 * FT, -8 * FT] });
    try {
      const floorSurf = s.library.surfaceAt(s.centerEvent(), { modelParts: false });
      assert.ok(floorSurf, 'floor slab hit from below must resolve');
      assert.equal(floorSurf.kind, 'room');
      assert.equal(floorSurf.piece.id, 'r1');
      assert.equal(floorSurf.level, 'L1');
      assert.equal(floorSurf.surface, 'ceiling');
      near(floorSurf.point[2], 8.2, 0.05, 'floor slab underside height');
    } finally { s.view.pick = origPick; }
  } finally { s.dispose(); }
});

await test('vaulted_ceiling_with_roof_group_hidden_returns_drawn_height_while_cutaway_stays_unpickable', async () => {
  const plan = planVault1();
  const s = await mountScene(plan);
  try {
    // Roof group hidden while in whole-house view (ceiling mesh still visible, not cutaway)
    s.view.groups.roof.visible = false;
    s.look([10, 6.5, 4], [10, 8, 12.73]);
    const picked = s.view.pick(s.centerEvent().clientX, s.centerEvent().clientY);
    assert.equal(picked?.kind, 'room');
    assert.equal(picked?.part, 'ceiling', 'drawn ceiling stays pickable when only parent roof group is hidden');
    const surf = s.library.surfaceAt(s.centerEvent(), { modelParts: false });
    assert.ok(surf);
    assert.equal(surf.surface, 'ceiling');
    near(surf.point[2], 12.73, 0.05, 'drawn vaulted ridge height, not nominal level.ceiling 9.0');

    // In floor cutaway (setView('h:L1')), ceiling IS hidden by the view -> stays unpickable as drawn part
    s.view.setView('h:L1');
    s.look([10, 6.5, 4], [10, 8, 12.73]);
    const cutPick = s.view.pick(s.centerEvent().clientX, s.centerEvent().clientY);
    assert.notEqual(cutPick?.part, 'ceiling', 'ceiling hidden in floor cutaway must stay unpickable');
  } finally { s.dispose(); }
});

await test('fixtures_surface_rejected_ceiling_click_places_nothing_and_sets_note', async () => {
  const plan = planFlat1({ ceiling: false });
  const s = await mountScene(plan);
  const sent = [], errors = [];
  const bar = document.getElementById('device-tools'); bar.replaceChildren();
  const done = document.createElement('button'); done.id = 'device-cancel';
  const note = document.getElementById('device-note');
  bar.append(note, done);
  // Wrap library so ground() would return a point if accidentally called!
  let groundCalls = 0;
  const wrappedLib = {
    surfaceAt: ev => s.library.surfaceAt(ev, { skip: ['wall'], modelParts: false }),
    ceilingAt: (ev, fromBelow) => s.library.ceilingAt(ev, fromBelow),
    ground: () => { groundCalls++; return [5, 5]; },
  };
  const editor = createFixtureEditor({
    view: s.view, tools: s.tools, library: wrappedLib, getPlan: () => plan,
    op: async o => { sent.push(o); }, canEdit: () => true, signal: s.signal.signal,
    report: e => errors.push(e),
  });
  try {
    // Shallow upward click from inside r1 that misses r1's ceiling polygon
    s.look([18, 8, 7.5], [30, 8, 8.2]);
    const ev = s.centerEvent();
    editor.add('light.a', 'point');
    assert.equal(editor.pointerDown(ev), true);
    await editor.pointerUp(ev);
    assert.equal(sent.length, 0, 'rejected ceiling click must send no op');
    assert.equal(groundCalls, 0, 'rejected ceiling click must not fall through to ground placement');
    assert.equal(document.getElementById('device-note').textContent, 'Click a ceiling, wall or floor');
    assert.deepEqual(errors, []);
  } finally { s.dispose(); }
});

await test('floor_hit_from_above_stays_floor', async () => {
  const plan = planTwoStorey({ partial: false, r1Ceiling: true, r2Ceiling: true });
  const s = await mountScene(plan);
  try {
    // Camera inside r2 looking down at r2's floor (z=9)
    s.look([10, 6, 14], [10, 8, 9]);
    const surf = s.library.surfaceAt(s.centerEvent(), { modelParts: false });
    assert.ok(surf);
    assert.equal(surf.kind, 'room');
    assert.equal(surf.piece.id, 'r2');
    assert.equal(surf.level, 'L2');
    assert.equal(surf.surface, 'floor');
    near(surf.point[2], 9.0, 0.05, 'floor z');
  } finally { s.dispose(); }
});

await test('open_plan_two_room_adjoining_ceiling_is_picked_and_places_fixture_on_L1', async () => {
  const plan = planOpenPlanTwoRooms({ r1Ceiling: true, r2Ceiling: true });
  const s = await mountScene(plan);
  const sent = [], errors = [];
  const bar = document.getElementById('device-tools'); bar.replaceChildren();
  const done = document.createElement('button'); done.id = 'device-cancel';
  const note = document.getElementById('device-note');
  bar.append(note, done);
  const editor = createFixtureEditor({
    view: s.view, tools: s.tools, library: s.library, getPlan: () => plan,
    op: async o => { sent.push(o); }, canEdit: () => true, signal: s.signal.signal,
    report: e => errors.push(e),
  });
  try {
    // Camera inside r1 looking across the open boundary at r2's drawn ceiling (z = 8.73)
    s.look([5, 8, 4], [15, 8, 8.73]);
    const ev = s.centerEvent();

    const picked = s.view.pick(ev.clientX, ev.clientY);
    assert.ok(picked, 'pick should hit r2 ceiling');
    assert.equal(picked.kind, 'room');
    assert.equal(picked.id, 'r2', `expected adjoining room r2, got ${picked.id}`);
    assert.equal(picked.part, 'ceiling', `expected part ceiling, got ${picked.part}`);
    assert.equal(picked.level, 'L1');

    const surf = s.library.surfaceAt(ev, { modelParts: false });
    assert.ok(surf, 'surfaceAt should resolve on adjoining room ceiling');
    assert.equal(surf.kind, 'room');
    assert.equal(surf.piece.id, 'r2');
    assert.equal(surf.level, 'L1');
    assert.equal(surf.surface, 'ceiling');
    near(surf.point[0], 15, 0.1, 'r2 ceiling x');
    near(surf.point[1], 8, 0.1, 'r2 ceiling y');
    near(surf.point[2], 8.73, 0.05, 'r2 drawn ceiling z');

    editor.add('light.a', 'point');
    assert.equal(editor.pointerDown(ev), true);
    await editor.pointerUp(ev);
    assert.equal(sent.length, 1, `expected exactly 1 add op, got ${sent.length}`);
    assert.equal(sent[0].op, 'add_light_fixture');
    assert.equal(sent[0].fixture.level, 'L1');
    near(sent[0].fixture.at[0], 15, 0.1, 'fixture x');
    near(sent[0].fixture.at[1], 8, 0.1, 'fixture y');
    near(sent[0].fixture.at[2], 8.73 - 1 / 12, 0.05, 'fixture z (1 in below drawn ceiling)');
    assert.deepEqual(errors, []);
  } finally { s.dispose(); }
});

await test('room_ranking_preserves_nearest_proxy_without_drawn_hit_and_overlapping_upper_ceiling', async () => {
  // 1) No room has any drawn hit (cutaway hides both ceilings): nearest proxy (r1) still wins.
  const open = planOpenPlanTwoRooms({ r1Ceiling: true, r2Ceiling: true });
  const s1 = await mountScene(open);
  try {
    s1.view.setView('h:L1');
    s1.look([5, 8, 4], [15, 8, 8.73]);
    const ev = s1.centerEvent();
    const cutPick = s1.view.pick(ev.clientX, ev.clientY);
    assert.equal(cutPick?.kind, 'room');
    assert.equal(cutPick?.id, 'r1', 'when no room has a drawn hit, nearest proxy stays selected');
    assert.equal(cutPick?.part, undefined);
  } finally { s1.dispose(); }

  // 2) Partial two-storey: camera inside L2 r2 (also inside L1 r1's tall vaulted proxy box)
  // looking up at r2's vaulted ceiling must pick r2's drawn ceiling, not r1's empty proxy exit.
  const partial = planTwoStorey({ partial: true, r1Ceiling: true, r2Ceiling: true });
  const s2 = await mountScene(partial);
  try {
    s2.look([8, 6.5, 10], [8, 8, 20.73]);
    const ev = s2.centerEvent();
    const picked = s2.view.pick(ev.clientX, ev.clientY);
    assert.equal(picked?.kind, 'room');
    assert.equal(picked?.id, 'r2', `expected upper room r2 ceiling, got ${picked?.id}`);
    assert.equal(picked?.part, 'ceiling');
    assert.equal(picked?.level, 'L2');
  } finally { s2.dispose(); }

  // 3) Solid floor slab from below (r2 on L2) still intercepts the ray even when an
  // adjoining L1 room (r1b) has a drawn ceiling farther along the same ray.
  const stacked = planTwoStorey({ partial: true, r1Ceiling: false, r2Ceiling: true });
  stacked.buildings[0].rooms = [
    { id: 'r1a', level: 'L1', polygon: square(0, 0, 16, 16), state: 'settled', flat_ceiling: false },
    { id: 'r1b', level: 'L1', polygon: square(16, 0, 12, 16), state: 'settled', flat_ceiling: false, ceiling_material: { id: 'interior_wall' } },
    { id: 'r2', level: 'L2', polygon: square(0, 0, 16, 16), state: 'settled', ceiling_material: { id: 'interior_wall' } },
  ];
  const s3 = await mountScene(stacked);
  try {
    // From inside r1a looking up toward r1b's vaulted ceiling, ray hits r2's solid slab bottom at x~14.2, z=8.2 first.
    s3.look([8, 8, 4], [20, 8, 12.1]);
    const ev = s3.centerEvent();
    const surf = s3.library.surfaceAt(ev, { modelParts: false });
    assert.ok(surf, 'slab from below must still intercept ray');
    assert.equal(surf.kind, 'room');
    assert.equal(surf.piece.id, 'r1a', `solid L2 slab must resolve to lower room r1a, not ${surf.piece.id}`);
    assert.equal(surf.level, 'L1');
    assert.equal(surf.surface, 'ceiling');
    near(surf.point[2], 8.2, 0.05, 'slab underside z');
  } finally { s3.dispose(); }
});

await test('missed_vaulted_ceiling_never_falls_back_to_nominal_plane_while_cutaway_still_does', async () => {
  const plan = planOpenPlanTwoRooms({ r1Ceiling: true, r2Ceiling: false, r1Flat: false, r2Flat: false });
  plan.buildings[0].roof.sections = [{
    id: 'rf1', kind: 'gable', rect: [0, 0, 20, 16], plate: 9, pitch: 6, ridge: 'x', overhang: 1, level: 'L1',
  }];
  const s = await mountScene(plan);
  const sent = [], errors = [];
  const bar = document.getElementById('device-tools'); bar.replaceChildren();
  const done = document.createElement('button'); done.id = 'device-cancel';
  const note = document.getElementById('device-note');
  bar.append(note, done);
  const editor = createFixtureEditor({
    view: s.view, tools: s.tools, library: s.library, getPlan: () => plan,
    op: async o => { sent.push(o); }, canEdit: () => true, signal: s.signal.signal,
    report: e => errors.push(e),
  });
  try {
    // Review Repro 1 exact camera: leaves r1 open side at x=10, z=10.67 below the 12.73 ft vaulted ceiling.
    s.look([2, 8, 4], [8, 8, 9]);
    const ev = s.centerEvent();

    // (a) Roof visible: pick hits the roof deck behind r2 (never r1's missed ceiling); fixture click refuses.
    const pickedRoof = s.view.pick(ev.clientX, ev.clientY);
    assert.equal(pickedRoof?.kind, 'roof', `expected roof behind open side, got ${pickedRoof?.kind}:${pickedRoof?.id}`);
    const surfRoof = s.library.surfaceAt(ev, { modelParts: false });
    assert.equal(surfRoof?.kind, 'roof', 'surfaceAt must not invent r1 nominal ceiling at z=9');

    editor.add('light.a', 'point');
    assert.equal(editor.pointerDown(ev), true);
    await editor.pointerUp(ev);
    assert.equal(sent.length, 0, 'missed vaulted ceiling with roof behind must emit 0 ops');
    assert.equal(document.getElementById('device-note').textContent, 'Click a ceiling, wall or floor');

    // (b) Roof hidden in whole-house view: pick returns r1 proxy without ceiling part; surfaceAt MUST return null.
    s.view.groups.roof.visible = false;
    const pickedRoom = s.view.pick(ev.clientX, ev.clientY);
    assert.equal(pickedRoom?.kind, 'room');
    assert.equal(pickedRoom?.id, 'r1');
    assert.equal(pickedRoom?.part, undefined);
    assert.equal(s.library.surfaceAt(ev, { modelParts: false }), null,
      'missed drawn vaulted ceiling must not fall back to nominal level ceiling plane');

    // Even with r1 selected, implicit fromBelow ceilingAt must not invent the nominal plane while ceiling is drawn.
    s.tools.selection = () => ({ kind: 'room', id: 'r1', building: 'h' });
    editor.add('light.a', 'point');
    assert.equal(editor.pointerDown(ev), true);
    await editor.pointerUp(ev);
    assert.equal(sent.length, 0, 'missed drawn vaulted ceiling with roof hidden must emit 0 ops');
    assert.equal(document.getElementById('device-note').textContent, 'Click a ceiling, wall or floor');

    // (c) Deliberate floor cutaway keeps the bounded nominal-plane fallback when ceiling is not drawn.
    s.view.setView('h:L1');
    s.look([2, 8, 4], [8, 8, 9]);
    const cutSurf = s.library.surfaceAt(s.centerEvent(), { modelParts: false });
    assert.ok(cutSurf, 'cutaway view keeps bounded nominal-plane fallback');
    assert.equal(cutSurf.kind, 'room');
    assert.equal(cutSurf.piece.id, 'r1');
    assert.equal(cutSurf.surface, 'ceiling');
    near(cutSurf.point[0], 8, 0.1, 'cutaway nominal x');
    near(cutSurf.point[1], 8, 0.1, 'cutaway nominal y');
    near(cutSurf.point[2], 9, 0.05, 'cutaway nominal z');
    assert.deepEqual(errors, []);
  } finally { s.dispose(); }
});

await test('solid_wall_occludes_farther_room_ceiling_on_same_ray', async () => {
  const plan = planOpenPlanTwoRooms();
  plan.buildings[0].rooms = [
    { id: 'r1', level: 'L1', polygon: square(0, 0, 10, 16), state: 'settled', ceiling_material: { id: 'interior_wall' } },
    { id: 'hall', level: 'L1', polygon: square(10, 0, 4, 16), state: 'settled', ceiling_material: { id: 'interior_wall' } },
    { id: 'r3', level: 'L1', polygon: square(14, 0, 6, 16), state: 'settled', ceiling_material: { id: 'interior_wall' } },
  ];
  plan.buildings[0].walls.push({
    id: 'middle', level: 'L1', from: [14, 0], to: [14, 16], height: 9, thickness: 0.5, exterior: false, state: 'settled',
  });
  const s = await mountScene(plan);
  const sent = [], errors = [];
  const bar = document.getElementById('device-tools'); bar.replaceChildren();
  const done = document.createElement('button'); done.id = 'device-cancel';
  const note = document.getElementById('device-note');
  bar.append(note, done);
  const editor = createFixtureEditor({
    view: s.view, tools: s.tools, library: s.library, getPlan: () => plan,
    op: async o => { sent.push(o); }, canEdit: () => true, signal: s.signal.signal,
    report: e => errors.push(e),
  });
  try {
    // Review Repro 2 exact camera: looks through open r1/hall boundary into solid wall at x=14 before r3's ceiling.
    s.look([5, 8, 4], [18, 8, 8.73]);
    const ev = s.centerEvent();

    const picked = s.view.pick(ev.clientX, ev.clientY);
    assert.ok(picked, 'pick must hit the intervening wall');
    assert.equal(picked.kind, 'wall', `nearer solid wall must occlude r3 ceiling, got ${picked.kind}:${picked.id}`);
    assert.equal(picked.id, 'middle');

    const surf = s.library.surfaceAt(ev, { modelParts: false });
    assert.ok(surf);
    assert.equal(surf.kind, 'wall');
    assert.equal(surf.piece.id, 'middle');

    editor.add('light.a', 'point');
    assert.equal(editor.pointerDown(ev), true);
    await editor.pointerUp(ev);
    assert.equal(sent.length, 1);
    assert.equal(sent[0].op, 'add_light_fixture');
    // Fixture lands on the near face of wall `middle` (x = 14 - 0.25 - 1/12 = 13.67), never on r3's ceiling (x ~ 18).
    near(sent[0].fixture.at[0], 14 - 0.25 - 1 / 12, 0.1, 'fixture must land on wall middle, not r3 ceiling');
    assert.ok(sent[0].fixture.at[0] < 14, 'no fixture past the solid wall on r3');
    assert.deepEqual(errors, []);
  } finally { s.dispose(); }
});

await test('upward_click_on_roof_from_inside_room_refuses_while_outside_roof_click_still_places', async () => {
  const plan = planFlat1({ ceiling: false, flat: false });
  const s = await mountScene(plan);
  const sent = [], errors = [];
  const bar = document.getElementById('device-tools'); bar.replaceChildren();
  const done = document.createElement('button'); done.id = 'device-cancel';
  const note = document.getElementById('device-note');
  bar.append(note, done);
  const editor = createFixtureEditor({
    view: s.view, tools: s.tools, library: s.library, getPlan: () => plan,
    op: async o => { sent.push(o); }, canEdit: () => true, signal: s.signal.signal,
    report: e => errors.push(e),
  });
  try {
    // Review Repro 3 exact camera: inside unceilinged r1 looking up at flat roof rf1 (plate 9).
    s.look([10, 8, 4], [10, 8, 9]);
    const ev = s.centerEvent();

    const picked = s.view.pick(ev.clientX, ev.clientY);
    assert.equal(picked?.kind, 'roof');
    assert.equal(picked?.id, 'rf1');

    const surf = s.library.surfaceAt(ev, { modelParts: false });
    assert.equal(surf?.kind, 'roof');
    assert.equal(surf?.piece.id, 'rf1');

    editor.add('light.a', 'point');
    assert.equal(editor.pointerDown(ev), true);
    await editor.pointerUp(ev);
    assert.equal(sent.length, 0, 'upward roof click from inside room must emit 0 ops');
    assert.equal(document.getElementById('device-note').textContent, 'Click a ceiling, wall or floor');

    // Positive control: clicking the same roof rf1 from outside still places on the roof.
    s.look([10, -15, 25], [10, 8, 9]);
    const extEv = s.centerEvent();
    const extPick = s.view.pick(extEv.clientX, extEv.clientY);
    assert.equal(extPick?.kind, 'roof');
    assert.equal(extPick?.id, 'rf1');
    const extSurf = s.library.surfaceAt(extEv, { modelParts: false });
    assert.equal(extSurf?.kind, 'roof');

    editor.add('light.a', 'point');
    assert.equal(editor.pointerDown(extEv), true);
    await editor.pointerUp(extEv);
    assert.equal(sent.length, 1, 'clicking the same roof from outside must still place a fixture');
    assert.equal(sent[0].op, 'add_light_fixture');
    assert.equal(sent[0].fixture.building, 'h');
    assert.equal(sent[0].fixture.level, 'L1');
    near(sent[0].fixture.at[0], 10, 0.2, 'exterior roof fixture x');
    near(sent[0].fixture.at[1], 8, 0.2, 'exterior roof fixture y');
    near(sent[0].fixture.at[2], 9, 0.1, 'exterior roof fixture z');
    assert.deepEqual(errors, []);
  } finally { s.dispose(); }
});

await test('default_flat_ceiling_pick_cutaway_and_roof_fade', async () => {
  // 1) Default flat ceiling (no ceiling_material, flat_ceiling omitted) under a gable roof:
  // upward click from inside lands on the flat ceiling at z = 9.0, not vaulted 12.73 or roof.
  const plan = planVault1({ ceiling: false, flat: true });
  const s = await mountScene(plan);
  const sent = [], errors = [];
  const bar = document.getElementById('device-tools'); bar.replaceChildren();
  const done = document.createElement('button'); done.id = 'device-cancel';
  const note = document.getElementById('device-note');
  bar.append(note, done);
  const editor = createFixtureEditor({
    view: s.view, tools: s.tools, library: s.library, getPlan: () => plan,
    op: async o => { sent.push(o); }, canEdit: () => true, signal: s.signal.signal,
    report: e => errors.push(e),
  });
  try {
    s.look([10, 6, 4], [10, 8, 9]);
    const ev = s.centerEvent();
    const picked = s.view.pick(ev.clientX, ev.clientY);
    assert.equal(picked?.kind, 'room');
    assert.equal(picked?.id, 'r1');
    assert.equal(picked?.part, 'ceiling', 'click lands on the default flat ceiling');
    const surf = s.library.surfaceAt(ev, { modelParts: false });
    assert.equal(surf?.kind, 'room');
    assert.equal(surf?.surface, 'ceiling');
    near(surf.point[2], 9.0, 0.05, 'flat ceiling z at level.ceiling');

    editor.add('light.a', 'point');
    assert.equal(editor.pointerDown(ev), true);
    await editor.pointerUp(ev);
    assert.equal(sent.length, 1);
    near(sent[0].fixture.at[2], 9.0 - 1 / 12, 0.05, 'lamp placed 1 in below flat ceiling');
    assert.deepEqual(errors, []);

    // Single-floor cutaway hides the flat ceiling and makes it unpickable
    s.view.setView('h:L1');
    const cs = [];
    s.view.scene.traverse(o => { if (o.isMesh && o.userData.part === 'ceiling') cs.push(o); });
    assert.equal(cs.length, 1);
    const shown = o => { for (let p = o; p; p = p.parent) if (!p.visible) return false; return true; };
    assert.ok(!shown(cs[0]), 'single-floor cutaway hides flat ceiling');
    s.look([10, 6, 4], [10, 8, 9]);
    const cutPick = s.view.pick(s.centerEvent().clientX, s.centerEvent().clientY);
    assert.notEqual(cutPick?.part, 'ceiling', 'flat ceiling hidden in cutaway stays unpickable');
  } finally { s.dispose(); }

  // 2) Viewer mode (viewing enabled): roof fade hides and unpicks top-floor flat ceiling
  const v = await mountScene(plan, { editor: false });
  try {
    const cs = [];
    v.view.scene.traverse(o => { if (o.isMesh && o.userData.part === 'ceiling') cs.push(o); });
    assert.equal(cs.length, 1);
    assert.ok(v.view.groups.roof.children.includes(cs[0].parent), 'top-floor flat ceiling is in roof group');
    // Select L1 in viewing mode -> fades roof; test both partial fade (0 < alpha < 0.5) and full fade (alpha = 0)
    const realNow = performance.now;
    try {
      let fakeNow = realNow.call(performance);
      performance.now = () => fakeNow;
      v.view.setView('h:L1');
      // Step to partial fade where roofAlpha is between 0.001 and 0.5 (roof group still visible, but faded)
      fakeNow += 60;
      v.view.render();
      if (v.view.roofShown('h')) { fakeNow += 40; v.view.render(); }
      assert.ok(!v.view.roofShown('h'), 'roof faded below 0.5');
      v.look([10, 6, 4], [10, 8, 9]);
      const partialPick = v.view.pick(v.centerEvent().clientX, v.centerEvent().clientY);
      assert.notEqual(partialPick?.part, 'ceiling', 'top-floor flat ceiling unpickable even while roof is partially faded (<0.5)');

      // Complete fade -> roof group hidden
      fakeNow += 400;
      v.view.render();
      assert.ok(!v.view.roofShown('h'), 'roof faded out');
      assert.ok(!cs[0].parent.visible, 'top-floor flat ceiling hidden when roof fades out');
      v.look([10, 6, 4], [10, 8, 9]);
      const fadedPick = v.view.pick(v.centerEvent().clientX, v.centerEvent().clientY);
      assert.notEqual(fadedPick?.part, 'ceiling', 'top-floor flat ceiling unpickable when roof is faded');
    } finally { performance.now = realNow; }
  } finally { v.dispose(); }
});

finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    sys.exit(code if code is not None else 1)
