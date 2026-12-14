"""A sunken room must not release slab bands beneath distant surviving roofs."""
import json
import os
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const THREE = await import('three');
const {roofBounds, heightAt} = await import(file('static/twin/twin_roof.js'));
const {roofPoint, isSupported} = await import(file('static/twin/roof_supports.js'));
const {polygonsOverlap} = await import(file('static/twin/twin_ceilings.js'));
const {ROOF_THICKNESS} = await import(file('static/twin/trim_dims.js'));
const {disposeBuiltTwin} = await import(file('static/twin/neighbourhood/bake.js'));
registerHooks({load(url, ctx, next) {
  if (url.endsWith('twin_generator.js?lowered=off')) {
    let source = readFileSync(new URL(url.split('?')[0]), 'utf8');
    const anchor = 'return loweredRoomRoofs.get(s);';
    assert.ok(source.includes(anchor), 'negative-control load hook still disables the lowered-room predicate');
    source = source.replace(anchor, 'return false;');
    return {format:'module', source, shortCircuit:true};
  }
  return next(url, ctx);
}});
const head = await import(file('static/twin/twin_generator.js'));
const off = await import(file('static/twin/twin_generator.js') + '?lowered=off');
const rectangle = r => [[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]];
const covered = (s, p) => {
  const q = roofPoint(s, p, true), r = roofBounds({...s, roof_frame:null});
  return q[0] >= r[0]-1e-5 && q[0] <= r[2]+1e-5 && q[1] >= r[1]-1e-5 && q[1] <= r[3]+1e-5;
};
// Retain exact local position bytes per wall, independently of material batching.
function walls(root, building) {
  root.updateMatrixWorld(true);
  const result = new Map();
  root.traverse(m => {
    if (!m.isMesh || m.layers.isEnabled(31) || !m.geometry?.attributes?.position) return;
    let level = m.parent;
    while (level && !(level.userData?.buildingId && 'levelKey' in level.userData)) level = level.parent;
    if (!level || level.userData.buildingId !== building.id) return;
    const matrix = level.matrixWorld.clone().invert().multiply(m.matrixWorld);
    const pos = m.geometry.attributes.position;
    for (const range of m.userData.snapRanges || [{...m.userData,start:0,count:pos.count}]) {
      if (range.kind !== 'wall') continue;
      const row = result.get(range.pieceId) || {bytes:[], points:[]};
      row.bytes.push(Buffer.from(pos.array.buffer, pos.array.byteOffset+range.start*12, range.count*12).toString('hex'));
      for (let i=range.start; i<range.start+range.count; i++) {
        const p = new THREE.Vector3().fromBufferAttribute(pos,i).applyMatrix4(matrix);
        row.points.push([p.x,-p.z,p.y]);
      }
      result.set(range.pieceId,row);
    }
  });
  return result;
}
const key = p => p.map(v => v.toFixed(5)).join(',');
let failures = [];
for (const [roomId, offset] of input.cases) {
  const plan = structuredClone(input.plan), b = plan.buildings[0];
  const room = b.rooms.find(r => r.id === roomId);
  assert.ok(room, 'fixture contains regression room'); room.floor_offset_ft = offset;
  const roofs = b.roof.sections.filter(s => s.level === room.level && !isSupported(s));
  const released = roofs.filter(s => polygonsOverlap(rectangle(s.rect).map(p => roofPoint(s,p)),room.polygon));
  assert.ok(released.length && released.length < roofs.length, 'case releases only part of the storey');
  // Run the cold wall builder with the complete household context, omitting
  // unrelated roof/floor/item output so both cases stay a fast regression gate.
  const build = mod => {
    const p = structuredClone(plan), b = p.buildings[0], walls = new Set(b.walls.map(w => w.id));
    return mod.buildStructurePatch(p,b,{owners:walls,walls,children:new Set(),rooms:new Set(),
      floors:new Set(),roofs:new Set(),porches:new Set()},input.kit,'high');
  };
  const a = build(head); await a.ready;
  const c = build(off); await c.ready;
  try {
    const actual = walls(a.root,b), baseline = walls(c.root,b);
    let outside = 0, checked = 0;
    for (const w of b.walls.filter(w => w.level === room.level && w.kind !== 'separator' && w.state !== 'ghost')) {
      const row = actual.get(w.id), before = baseline.get(w.id);
      assert.ok(row && before, `built wall ${w.id}`);
      const old = new Set(before.points.map(key));
      const added = row.points.filter(p => !old.has(key(p)));
      const elevation = b.levels.find(l => l.id === w.level).elevation;
      const next = b.levels.filter(l => l.elevation > elevation).sort((a,c) => a.elevation-c.elevation)[0];
      // Slab fill ends at the slab underside; cap-release slopes within the
      // sunken roof's own coverage are a separate, intentionally retained rule.
      for (const p of added.filter(p => p[2] > elevation+w.height+.001
          && next && Math.abs(p[2]-(next.elevation-.8)) < 1e-4)) {
        for (const s of roofs.filter(s => !released.includes(s) && covered(s,p))) {
          const underside = heightAt([s],p[0],p[1]);
          checked++;
          if (underside !== null && p[2] > underside-ROOF_THICKNESS+.001)
            failures.push(`room ${offset}: filled wall ${w.id} at ${key(p)} pierces surviving roof ${s.id}`);
        }
      }
      // Preserve distant roof-capped walls byte for byte. Fully uncovered walls
      // may gain the continuing slab band, as the garage/body contact test proves.
      if (before.points.every(p => !released.some(s => covered(s,p)))
          && roofs.some(s => !released.includes(s) && before.points.every(p => covered(s,p)))) {
        outside++;
        if (JSON.stringify(row.bytes) !== JSON.stringify(before.bytes))
          failures.push(`room ${offset}: distant wall ${w.id} changed outside released coverage`);
      }
    }
    assert.ok(outside >= 10, 'checks many distant walls, not only the sunken-room junction');
    console.log(`sunken room ${offset} ft: ${outside} distant walls checked; ${checked} added vertices tested under surviving roofs`);
  } finally {disposeBuiltTwin(a); disposeBuiltTwin(c);}
}
assert.equal(failures.length,0, [...new Set(failures)].slice(0,12).join('\n'));
console.log('ok both household sunken-room regressions');
"""

if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    sys.path.insert(0, str(ROOT))
    from services.twin_model_bridge import assemble, flatten
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root':ROOT.as_posix(), 'plan':flatten(assemble(fixture)[0]), 'kit':kit,
        'cases':[['room:942bc5d1218848bcac98523057e20e11',-1],
                 ['room:14e8bce101b54e1aba698138e2a56ddb',-.5]]}, timeout=30)
    print(output)
    sys.exit(code if code is not None else 1)
