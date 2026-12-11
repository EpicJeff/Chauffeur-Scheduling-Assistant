"""Pure anchor helpers: suggestions, enclosure check, id allocation, list edits and unit conversion."""
from pathlib import Path
import sys

from twin_live_node_rig import run


DRIVER = r'''
const anchorsMod = await import(file('static/twin/model_anchors.js'));
const m = await import(file('static/twin/library_page/anchors.js'));

const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) <= eps, `${a} != ${b}`);
const nearV = (a, b, eps = 1e-6) => b.forEach((v, i) => near(a[i], v, eps));

// directions_and_units
assert.deepEqual(m.DIRECTIONS, {
  down: [0, -1, 0],
  up: [0, 1, 0],
  out: [0, 0, 1],
  back: [0, 0, -1],
  left: [-1, 0, 0],
  right: [1, 0, 0],
});
near(m.inchesToMetres(12), 0.3048);
near(m.metresToInches(0.3048), 12);
near(m.inchesToMetres(-4), -0.1016);
near(m.metresToInches(-0.1016), -4);
console.log('ok directions_and_units');

// A deep non-firebox keeps the bottom mount.
{
  const model = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(.4, .6, .9), new THREE.MeshStandardMaterial());
  body.position.y = .3; model.add(body);
  const suggested = m.suggestAnchors(model, {name:'Deep cabinet',kind:'furniture',size:[.4,.6,.9],fix:{}});
  const mount = suggested.find(a => a.kind === 'mount');
  nearV(mount.at, [0,0,0]); nearV(mount.dir, [0,-1,0]);
  console.log('ok non_firebox_deep_box_keeps_down_mount');
}

// All firebox-eligible kinds use the displayed copy's back, including after a size/turn fix.
for (const turn of [0,90,270]) {
  for (const eligible of [{kind:'firebox'}, {kind:'fireplace'},
    {kind:'decor',anchors:[{kind:'effect',effect:'fire'}]}]) {
    const record = {...eligible, size:[.4,.6,.9], fix:{turn,height_m:1.2}};
    const model = new THREE.Group();
    const body = new THREE.Mesh(new THREE.BoxGeometry(.4,.6,.9),new THREE.MeshStandardMaterial());
    body.position.y=.3; model.add(body); model.scale.setScalar(2); model.rotation.y=turn*Math.PI/180;
    const mount=m.suggestAnchors(model,record).find(a=>a.kind==='mount');
    const expected=anchorsMod.copyBackMount(record);
    nearV(mount.at,expected.at);nearV(mount.dir,expected.dir);
  }
}
console.log('ok firebox_suggestion_matches_copy_back_mount');

// sconce_bulb_name_and_back_mount
{
  const sconce = new THREE.Group();
  const body = new THREE.Mesh(
    new THREE.BoxGeometry(0.3, 0.4, 0.1),
    new THREE.MeshStandardMaterial({ name: 'Brass' }),
  );
  body.name = 'Backplate';
  body.position.set(0, 0.2, 0);
  const bulb = new THREE.Mesh(
    new THREE.SphereGeometry(0.03, 8, 8),
    new THREE.MeshStandardMaterial({ name: 'Glass' }),
  );
  bulb.name = 'Bulb';
  bulb.position.set(0, 0.3, 0.02);
  sconce.add(body, bulb);

  const suggested = m.suggestAnchors(sconce, { name: 'Wall Sconce', kind: 'lamp', fix: {}, size: [0.3, 0.4, 0.1] });
  assert.equal(suggested.length, 2);
  const light = suggested.find(a => a.kind === 'light');
  const mount = suggested.find(a => a.kind === 'mount');
  assert.equal(light.id, 'light-1');
  assert.equal(light.name, 'Light');
  assert.equal(light.cone_deg, undefined);
  nearV(light.at, [0, 0.3, 0.02], 1e-5);
  nearV(light.dir, [0, -1, 0]);
  assert.equal(mount.id, 'mount');
  assert.equal(mount.name, 'Mount');
  nearV(mount.at, [0, 0.2, -0.05], 1e-5);
  nearV(mount.dir, [0, 0, -1]);
  console.log('ok sconce_bulb_name_and_back_mount');
}

// pendant_top_mount_by_name_or_kind
{
  const model = new THREE.Group();
  const body = new THREE.Mesh(
    new THREE.BoxGeometry(0.4, 0.8, 0.4),
    new THREE.MeshStandardMaterial({ name: 'Fabric' }),
  );
  body.position.set(0, 0.4, 0);
  model.add(body);

  for (const record of [
    { name: 'Kitchen Pendant', kind: 'lamp', fix: {}, size: [0.4, 0.8, 0.4] },
    { name: 'Dining Fixture', kind: 'pendant', fix: {}, size: [0.4, 0.8, 0.4] },
    { name: 'Chandelier', kind: 'lamp', fix: {}, size: [0.4, 0.8, 0.4] },
    { name: 'Ceiling Flush', kind: 'lamp', fix: {}, size: [0.4, 0.8, 0.4] },
    { name: 'Hanging Lantern', kind: 'lamp', fix: {}, size: [0.4, 0.8, 0.4] },
  ]) {
    const suggested = m.suggestAnchors(model, record);
    const mount = suggested.find(a => a.kind === 'mount');
    nearV(mount.at, [0, 0.8, 0], 1e-5);
    nearV(mount.dir, [0, 1, 0]);
  }
  console.log('ok pendant_top_mount_by_name_or_kind');
}

// floor_lamp_fallback_bounds_centre_and_bottom_mount
{
  const floorLamp = new THREE.Group();
  floorLamp.name = 'Tall Floor Lamp';
  const pole = new THREE.Mesh(
    new THREE.BoxGeometry(0.4, 1.6, 0.4),
    new THREE.MeshStandardMaterial({ name: 'Steel' }),
  );
  pole.name = 'Stand';
  pole.position.set(0, 0.8, 0);
  floorLamp.add(pole);

  const suggested = m.suggestAnchors(floorLamp, { name: 'Floor Lamp', kind: 'lamp', fix: {}, size: [0.4, 1.6, 0.4] });
  const light = suggested.find(a => a.kind === 'light');
  const mount = suggested.find(a => a.kind === 'mount');
  nearV(light.at, [0, 0.8, 0], 1e-5);
  nearV(light.dir, [0, -1, 0]);
  nearV(mount.at, [0, 0, 0], 1e-5);
  nearV(mount.dir, [0, -1, 0]);
  console.log('ok floor_lamp_fallback_bounds_centre_and_bottom_mount');
}

// emissive_found_without_name_hint_and_glow_wins
{
  const lamp = new THREE.Group();
  const base = new THREE.Mesh(
    new THREE.BoxGeometry(0.4, 0.6, 0.4),
    new THREE.MeshStandardMaterial({ name: 'Metal' }),
  );
  base.name = 'Frame';
  base.position.set(0, 0.3, 0);
  base.userData.partKey = 'Metal';

  const core = new THREE.Mesh(
    new THREE.BoxGeometry(0.1, 0.1, 0.1),
    new THREE.MeshStandardMaterial({ name: 'Core', emissive: new THREE.Color('#ffdd99'), emissiveIntensity: 1.5 }),
  );
  core.name = 'EmitterPiece';
  core.position.set(0.1, 0.45, 0);
  core.userData.partKey = 'Core';

  const shade = new THREE.Mesh(
    new THREE.BoxGeometry(0.2, 0.2, 0.2),
    new THREE.MeshStandardMaterial({ name: 'Shade' }),
  );
  shade.name = 'Outer';
  shade.position.set(-0.1, 0.7, 0);
  shade.userData.partKey = 'Shade';

  lamp.add(base, core, shade);

  // Without record.glow: emissive material wins over plain meshes (no name hint needed).
  const byEmissive = m.suggestAnchors(lamp, { name: 'Table Fixture', kind: 'lamp', fix: {}, size: [0.4, 0.8, 0.4] });
  nearV(byEmissive.find(a => a.kind === 'light').at, [0.1, 0.45, 0], 1e-5);

  // Emissive with emissiveIntensity === 0 does not count as emissive.
  core.material.emissiveIntensity = 0;
  const noEmissive = m.suggestAnchors(lamp, { name: 'Table Fixture', kind: 'lamp', fix: {}, size: [0.4, 0.8, 0.4] });
  const fullCentre = new THREE.Box3().setFromObject(lamp).getCenter(new THREE.Vector3()).toArray();
  nearV(noEmissive.find(a => a.kind === 'light').at, fullCentre, 1e-5);
  core.material.emissiveIntensity = 1.5;

  // With record.glow naming 'Shade': glowing part wins over emissive material.
  const byGlow = m.suggestAnchors(lamp, {
    name: 'Table Fixture',
    kind: 'lamp',
    fix: {},
    size: [0.4, 0.8, 0.4],
    glow: ['Shade'],
    parts: [{ key: 'Metal', name: 'Metal' }, { key: 'Core', name: 'Core' }, { key: 'Shade', name: 'Shade' }],
  });
  nearV(byGlow.find(a => a.kind === 'light').at, [-0.1, 0.7, 0], 1e-5);
  console.log('ok emissive_found_without_name_hint_and_glow_wins');
}

// fix_height_2x_and_turn_90_round_trips_through_copy_point
{
  // Copy-frame sconce: 0.6 w, 0.8 h, 0.2 d (represents original 0.3 x 0.4 x 0.1 scaled 2x and turned 90 deg).
  const copyModel = new THREE.Group();
  const body = new THREE.Mesh(
    new THREE.BoxGeometry(0.6, 0.8, 0.2),
    new THREE.MeshStandardMaterial({ name: 'Brass' }),
  );
  body.position.set(0, 0.4, 0);
  const bulb = new THREE.Mesh(
    new THREE.BoxGeometry(0.1, 0.1, 0.1),
    new THREE.MeshStandardMaterial({ name: 'Bulb' }),
  );
  bulb.position.set(0.12, 0.6, 0.04);
  copyModel.add(body, bulb);

  const record = {
    name: 'Wall Sconce',
    kind: 'lamp',
    size: [0.1, 0.4, 0.3],
    fix: { height_m: 0.8, turn: 90 },
  };
  const suggested = m.suggestAnchors(copyModel, record);
  const light = suggested.find(a => a.kind === 'light');
  const mount = suggested.find(a => a.kind === 'mount');

  // Suggested anchors live in model frame (not copy frame), and copyPoint/copyDir land on the copy-frame points.
  assert.ok(Math.abs(light.at[1] - 0.3) < 1e-5, `expected model-frame y=0.3, got ${light.at[1]}`);
  nearV(anchorsMod.copyPoint(record, light.at).toArray(), [0.12, 0.6, 0.04], 1e-5);
  nearV(anchorsMod.copyDir(record, light.dir).toArray(), [0, -1, 0], 1e-5);
  nearV(anchorsMod.copyPoint(record, mount.at).toArray(), [0, 0.4, -0.1], 1e-5);
  nearV(anchorsMod.copyDir(record, mount.dir).toArray(), [0, 0, -1], 1e-5);
  console.log('ok fix_height_2x_and_turn_90_round_trips_through_copy_point');
}

// point_inside_box_outside_and_skipped_glowing_shade
{
  const mat = new THREE.MeshStandardMaterial({ name: 'Shade', side: THREE.FrontSide });
  const box = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.4, 0.4), mat);
  box.position.set(0, 0.2, 0);
  box.userData.partKey = 'Shade';
  const root = new THREE.Group();
  root.add(box);

  // Centre of a closed FrontSide box is inside; shared material side stays untouched.
  assert.equal(m.pointInside(root, new THREE.Vector3(0, 0.2, 0)), true);
  assert.equal(mat.side, THREE.FrontSide, 'pointInside never mutates shared material side');

  // Array point accepted as well; just outside is not inside.
  assert.equal(m.pointInside(root, [0, 0.2, 0.21]), false);
  assert.equal(m.pointInside(root, [0.21, 0.2, 0]), false);
  assert.equal(m.pointInside(root, [0, 0.41, 0]), false);

  // Inside a glowing shade is NOT inside when its part key is skipped.
  assert.equal(m.pointInside(root, new THREE.Vector3(0, 0.2, 0), { skipParts: ['Shade'] }), false);
  assert.equal(m.pointInside(root, new THREE.Vector3(0, 0.2, 0), { skipParts: new Set(['Shade']) }), false);
  assert.equal(m.pointInside(root, new THREE.Vector3(0, 0.2, 0), { skipParts: ['Other'] }), true);
  console.log('ok point_inside_box_outside_and_skipped_glowing_shade');
}

// id_allocation_and_pure_list_edits
{
  assert.equal(m.newAnchorId('light', []), 'light-1');
  assert.equal(m.newAnchorId('mount', []), 'mount');

  const existing = [
    { id: 'light-1', kind: 'light', name: 'Light 1', at: [0, 0.5, 0], dir: [0, -1, 0], share: 1 },
    { id: 'light-2', kind: 'light', name: 'Light 2', at: [0.1, 0.5, 0], dir: [0, -1, 0], share: 1 },
    { id: 'mount', kind: 'mount', name: 'Mount', at: [0, 0, 0], dir: [0, -1, 0] },
  ];
  assert.equal(m.newAnchorId('light', existing), 'light-3');
  // Deleting light-1 leaves light-2; newAnchorId never reuses light-2.
  const withoutFirst = m.withoutAnchor(existing, 'light-1');
  assert.equal(existing.length, 3, 'withoutAnchor is pure');
  assert.deepEqual(withoutFirst.map(a => a.id), ['light-2', 'mount']);
  const nextLightId = m.newAnchorId('light', withoutFirst);
  assert.notEqual(nextLightId, 'light-2');
  assert.equal(withoutFirst.some(a => a.id === nextLightId), false);
  // Existing mount id is never reused either.
  const nextMountId = m.newAnchorId('mount', existing);
  assert.notEqual(nextMountId, 'mount');
  assert.equal(existing.some(a => a.id === nextMountId), false);

  // withAnchor: adding a second mount replaces the first, without mutating input.
  const newMount = { id: 'mount-new', kind: 'mount', name: 'Top Mount', at: [0, 1, 0], dir: [0, 1, 0] };
  const replaced = m.withAnchor(existing, newMount);
  assert.equal(existing.length, 3, 'withAnchor is pure');
  assert.equal(existing.find(a => a.kind === 'mount').id, 'mount');
  assert.equal(replaced.filter(a => a.kind === 'mount').length, 1);
  assert.equal(replaced.find(a => a.kind === 'mount').id, 'mount-new');
  nearV(replaced.find(a => a.kind === 'mount').at, [0, 1, 0]);

  // movedAnchor: updates target purely, strips cone_deg when cleared.
  const withSpot = m.movedAnchor(existing, 'light-1', { at: [0.2, 0.6, 0], cone_deg: 45 });
  assert.equal(existing[0].cone_deg, undefined, 'movedAnchor is pure');
  nearV(withSpot[0].at, [0.2, 0.6, 0]);
  assert.equal(withSpot[0].cone_deg, 45);
  const clearedSpot = m.movedAnchor(withSpot, 'light-1', { cone_deg: null });
  assert.equal('cone_deg' in clearedSpot[0], false);
  console.log('ok id_allocation_and_pure_list_edits');
}
'''


if __name__ == '__main__':
    sys.exit(run(DRIVER, {}, prefix='.model_anchor_suggest_', timeout=60))
