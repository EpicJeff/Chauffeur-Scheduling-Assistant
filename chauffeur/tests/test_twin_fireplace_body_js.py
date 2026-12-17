"""Frozen fireplace mesh fingerprints for every porch geometry fixture.

The existing executable geometry corpus supplies the plans, including real model
inserts, roof clearance boundaries, battens, and flat/vaulted ceilings. Capture
each completed build before that corpus mutates or disposes it.
"""
import json
import os
from pathlib import Path
import sys
import tempfile

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_twin_porch_fireplace_geometry_js import DRIVER as CORPUS
from twin_live_node_rig import run

FIXTURE = ROOT / 'tests/fixtures/fireplace_body_fingerprint.json'

CAPTURE = r"""
const fingerprints = {};
const descriptions = {};
let fingerprintIndex = 0;
function captureFireplace(out, label, plan, buildKit = kit) {
  const rows = [];
  const rounded = v => Math.round(v * 1e5) / 1e5 || 0;
  out.root.traverse(o => {
    if (!o.isMesh || o.layers.isEnabled(31) || o.userData.effectFixture) return;
    const g = o.geometry, data = o.userData;
    const ranges = data.snapRanges || [{start:0, count:g.attributes.position.count,
      part:data.bakePart || data.partKey || g.userData.partKey, ...data}];
    for (const r of ranges) {
      const part = r.bakePart || r.part || data.bakePart || r.partKey || data.partKey;
      if (!(String(part).startsWith('porch-fireplace') || r.kind === 'porch_fireplace')) continue;
      const sums = ['position','normal','uv'].map(name => {
        const attr = g.attributes[name];
        if (!attr) return null;
        const result = Array(attr.itemSize).fill(0);
        for (let i=r.start; i<r.start+r.count; i++)
          for (let j=0;j<attr.itemSize;j++) result[j] += attr.array[i*attr.itemSize+j];
        return result.map(rounded);
      });
      const material = Array.isArray(o.material) ? o.material.map(m=>m.name) : o.material.name;
      rows.push([part, r.partKey || data.partKey || g.userData.partKey || null,
        r.materialRef || data.materialRef || null, material, r.count, ...sums]);
    }
  });
  rows.sort((a,b)=>JSON.stringify(a).localeCompare(JSON.stringify(b)));
  // The rain receiver must be the very shed top frozen above, in plan XYZ.
  // Check the actual receiver registry rather than only the emitted streams.
  const receiverRows = [];
  for (const b of plan.buildings) {
    const ids = new Set((b.porches||[]).flatMap(p=>(p.fireplaces||[])
      .map((fp,i)=>`${b.id}:${fp.id||`pfire:${p.id}:${i}`}`)));
    for (const [key,receiver] of out.roofSurfaces.get(b.id)?.eaveAttachmentParts || []) {
      if (!ids.has(key)) continue;
      const sums = [0,0,0];
      receiver.positions.forEach((v,i)=>sums[i%3]+=v);
      receiverRows.push([receiver.positions.length/3,sums.map(rounded)]);
    }
  }
  const tops = rows.filter(r=>r[0]==='porch-fireplace-roof')
    .map(r=>[r[4],[r[5][0],-r[5][2]||0,r[5][1]]]);
  const order = list=>list.sort((a,b)=>JSON.stringify(a).localeCompare(JSON.stringify(b)));
  assert.deepEqual(order(receiverRows),order(tops),'shed rain receiver matches frozen top geometry');
  // Roof surfaces feed the rain receiver/eave system as well as drawing.
  const streams = eaveInstances(plan, out.roofSurfaces, buildKit).instances;
  const rain = {count:streams.length, digest:createHash('sha256').update(JSON.stringify(streams)).digest('hex')};
  fingerprints[label] = {meshes:rows, rain:JSON.parse(JSON.stringify(rain))};
  descriptions[label] = plan.buildings.flatMap(b=>(b.porches||[]).flatMap(p=>(p.fireplaces||[])
    .map(fp=>({at:fp.at,placement:fp.placement||'inset',mantel:fp.mantel||null,hearth:fp.hearth||null}))));
}
"""

ENDS_FIXTURES = r"""
for (const [label, options] of [
  ['corner-post', {columns:[{at:[-.15,-5.5],size:.5}], fireplaces:[{at:[3,-8],mantel:{},hearth:{}}]}],
  ['open-edge', {columns:[],fireplaces:[{at:[3,-8],mantel:{},hearth:{}}]}],
  ['mid-side', {columns:[],fireplaces:[{at:[8,-8],mantel:{},hearth:{}}]}],
]) {
  const plan=makePlan(options);
  const out=buildTwin(plan,kit,'low',{editableLevel:'b:L1'});await out.ready;
  captureFireplace(out,label,plan);
}
console.log('FIREPLACE_FINGERPRINTS=' + JSON.stringify(fingerprints));
console.log('FIREPLACE_DESCRIPTIONS=' + JSON.stringify(descriptions));
"""

ENDS_CHECKS = r"""
const {fireplaceEnds} = await import(file('static/twin/fireplace_body.js'));
assert.deepEqual(fireplaceEnds(3, 2/12, []), {left:2/12,right:2/12});
const gaps = [{side:'left',gap:.08},{side:'left',gap:.04},{side:'right',gap:-.1}];
const beforeGaps = JSON.stringify(gaps);
assert.deepEqual(fireplaceEnds(3,2/12,gaps),{left:.04,right:0});
assert.equal(JSON.stringify(gaps),beforeGaps,'pure ends leaves caller gaps intact');

// Measure actual mesh bounds in its local frame, independently of gap setup.
async function checkEnds(options, expectedMantel, expectedHearth=[4/12,4/12]) {
  const plan=makePlan(options), b=plan.buildings[0], fp=b.porches[0].fireplaces[0];
  if (options.houseSide) b.walls.push({id:'side-wall',level:'L1',from:[0,0],to:[0,-8],height:9,thickness:.5,exterior:true});
  const f=porchFireplaceFrame(b,b.rooms[0],fp);
  const out=buildTwin(plan,kit,'low',{editableLevel:'b:L1'}); await out.ready;
  const axis=[-f.inward[1],f.inward[0]];
  for (const [slot,half,ends] of [['mantel',f.length/2,expectedMantel],['hearth',f.firebox.width_ft/2,expectedHearth]]) {
    const mesh=fireplacePartObjects(out).find(o=>o.userData.bakePart==='porch-fireplace-'+slot);
    const p=mesh.geometry.attributes.position;
    const xs=Array.from({length:p.count},(_,i)=>(p.getX(i)-f.face[0])*axis[0]+(-p.getZ(i)-f.face[1])*axis[1]);
    near(Math.min(...xs),-half-ends[0],1e-5,slot+' left end');
    near(Math.max(...xs),half+ends[1],1e-5,slot+' right end');
  }
}
const fireplace=(at,placement='inset')=>({at,placement,mantel:{},hearth:{}});
await checkEnds({columns:[],fireplaces:[fireplace([8,-8])]},[2/12,2/12]);
await checkEnds({columns:[],fireplaces:[fireplace([3,-8])]},[2/12,0]);
await checkEnds({columns:[],fireplaces:[fireplace([13,-8])]},[0,2/12]);
// Body left=0.12; post near face=0.10, so the left end retains exactly 0.02 ft.
await checkEnds({columns:[{at:[-.15,-5.5],size:.5}],fireplaces:[fireplace([3.12,-8])]},[2/12,.02]);
await checkEnds({columns:[],sides:{type:'screened'},fireplaces:[fireplace([3.12,-8])]},[2/12,.12-1.5/24]);
await checkEnds({columns:[],sides:{type:'screened'},fireplaces:[fireplace([3.12,-8],'bump_out')]},[2/12,.12-1.5/24]);
// A railing below the mantel cannot cut it; a low mantel in that band does.
await checkEnds({columns:[],sides:{type:'railing'},fireplaces:[fireplace([3.12,-8],'bump_out')]},[2/12,2/12]);
const lowMantel=fireplace([3.12,-8],'bump_out');lowMantel.mantel={height_in:30};
await checkEnds({columns:[],sides:{type:'railing'},fireplaces:[lowMantel]},[2/12,.12-1.5/24]);
// Post behind the mantel's depth band cannot cut it; the polygon alone leaves .12.
await checkEnds({columns:[{at:[-.15,-7.75],size:.5}],fireplaces:[fireplace([3.12,-8])]},[2/12,.12]);
await checkEnds({columns:[{at:[6,-5.5],size:.5}],fireplaces:[fireplace([8,-8])]},[2/12,2/12],[4/12,.25]);
// Perpendicular fireplace uses the same local x rule.
await checkEnds({columns:[],fireplaces:[fireplace([16,-5])]},[2/12,0]);

// The narrow body forces the full mantel's legs outside its old shelf width.
// Measure every projection against the existing wall/post gap rule.
for(const [label,options,gap] of [
 // This post intersects the two-inch leg depth (the shelf-only post below does not).
 ['post',{columns:[{at:[-.15,-5.75],size:.5}]},.02],
 ['open boundary',{columns:[]},.12],
 ['house wall',{columns:[],houseSide:true},0],
]) {
 const fp={at:[options.houseSide ? 1.5 : 1.62,-8],width_ft:3,band_in:4,mantel:{style:'full'}};
 const p=makePlan({...options,fireplaces:[fp]}),b=p.buildings[0];
 if(options.houseSide)b.walls.push({id:'side-wall',level:'L1',from:[0,0],to:[0,-8],height:9,thickness:.5,exterior:true});
 const f=porchFireplaceFrame(b,b.rooms[0],fp),o=buildTwin(p,kit,'low',{editableLevel:'b:L1'});await o.ready;
 const axis=[-f.inward[1],f.inward[0]],parts=fireplacePartObjects(o);
 const m=parts.find(m=>m.userData.bakePart==='porch-fireplace-mantel').geometry.attributes.position;
 const rows=Array.from({length:m.count},(_,i)=>({x:(m.getX(i)-f.face[0])*axis[0]+(-m.getZ(i)-f.face[1])*axis[1],y:m.getY(i),d:(m.getX(i)-f.face[0])*f.inward[0]+(-m.getZ(i)-f.face[1])*f.inward[1]}));
 const legs=rows.filter(v=>v.y<3+46/12-1e-4 && Math.abs(v.d-2/12)<1e-4);
 assert.ok(legs.length,label+' has real legs');
 if(gap)near(Math.max(...legs.map(v=>v.x)),1.5+gap,1e-4,label+' leg obeys ends');
 else {assert.ok(legs.every(v=>v.x<=-1.5+1e-4),'no room for right leg: omit clamped zero-width leg');near(Math.max(...rows.map(v=>v.x)),1.5,1e-4,'shelf ends at wall');}
 near(Math.min(...legs.map(v=>v.x)),-2,1e-4,'unobstructed leg retains six inch width');
 near(Math.min(...rows.map(v=>v.x)),-2-2/12,1e-4,'shelf grows and overhangs full leg');
 const band=parts.find(m=>m.userData.bakePart==='porch-fireplace-surround').geometry.attributes.position;
 assert.ok(Array.from({length:band.count},(_,i)=>band.getY(i)).every(y=>y>=3-1e-4&&y<=3+2.5+4/12+1e-4),'band spans opening sides and top');
}
console.log('PASS full mantel legs at post, house wall and open boundary; band extents; growing shelf');

console.log('PASS fireplace ends: post gap, screen, open edge, mid-side, right side, perpendicular frame, hearth, depth bands');

// Keep these independent so the red run reports every reviewed scenario.
const endFailures=[];
async function endCase(label,check) {
  try { await check(); console.log('PASS '+label); }
  catch(error) { endFailures.push(label+': '+error.message); }
}
await endCase('null obstacles',()=>assert.deepEqual(fireplaceEnds(3,2/12,null),{left:2/12,right:2/12}));
for (const [label,y] of [['behind face',-6.25],['in front of mantel',-6+8/12+.25]])
  await endCase('boundary touch '+label,()=>checkEnds({columns:[{at:[4.75,y],size:.5}],fireplaces:[fireplace([8,-8])]},[2/12,2/12]));
const kneeMantel=fireplace([3.15,-8],'bump_out');kneeMantel.mantel={height_in:34,thick_in:8};
await endCase('low mantel clears full knee wall depth',()=>checkEnds({columns:[],sides:{type:'screened',lower:'knee_wall',rail_in:36},fireplaces:[kneeMantel]},[2/12,.15-3.5/24]));
await endCase('high mantel clears only screen frame',()=>checkEnds({columns:[],sides:{type:'screened',lower:'knee_wall',rail_in:36},fireplaces:[fireplace([3.15,-8],'bump_out')]},[2/12,.15-1.5/24]));
const raisedHearth=fireplace([3.12,-8],'bump_out');raisedHearth.firebox={width_in:72};raisedHearth.hearth={raise_in:18};
await endCase('raised hearth clears full knee wall depth',()=>checkEnds({columns:[],sides:{type:'screened',lower:'knee_wall',rail_in:36},fireplaces:[raisedHearth]},[2/12,.12-1.5/24],[4/12,.12+4/12-3.5/24]));
raisedHearth.hearth={raise_in:0};
await endCase('flush hearth below knee wall',()=>checkEnds({columns:[],sides:{type:'screened',lower:'knee_wall',rail_in:36},fireplaces:[raisedHearth]},[2/12,.12-1.5/24]));
await endCase('bump out beside house wall',()=>checkEnds({columns:[],houseSide:true,fireplaces:[fireplace([3,-8],'bump_out')]},[2/12,0]));
await endCase('bump out beside open edge',()=>checkEnds({columns:[],fireplaces:[fireplace([3,-8],'bump_out')]},[2/12,2/12]));
// Inspect the actual emitted vertices in fireplace-local feet.
async function fullParts(fp,options={}) {
 const p=makePlan({columns:[],...options,fireplaces:[fp]}),b=p.buildings[0],f=porchFireplaceFrame(b,b.rooms[0],fp);
 const o=buildTwin(p,kit,'low',{editableLevel:'b:L1'});await o.ready;
 const axis=[-f.inward[1],f.inward[0]],rows=slot=>fireplacePartObjects(o).filter(m=>m.userData.bakePart==='porch-fireplace-'+slot).flatMap(m=>{
  const a=m.geometry.attributes.position;
  return Array.from({length:a.count},(_,i)=>{const dx=a.getX(i)-f.face[0],dy=-a.getZ(i)-f.face[1];return [dx*axis[0]+dy*axis[1],a.getY(i),dx*f.inward[0]+dy*f.inward[1]];});
 });
 return {rows,f};
}
await endCase('hearth clipped beyond leg depth drops only the unsupported leg to floor',async()=>{
 const fp={at:[8,-8],width_ft:6,band_in:4,mantel:{style:'full'},hearth:{raise_in:18}};
 // Local x=2.1..2.3, depth=.4.. .6: hits hearth, clear of two-inch legs.
 const {rows}=await fullParts(fp,{columns:[{at:[5.8,-5.5],size:.2}]});
 const h=rows('hearth'),m=rows('mantel'),legs=m.filter(v=>Math.abs(v[2]-2/12)<1e-4);
 near(Math.max(...h.map(v=>v[0])),2.1);
 near(Math.min(...legs.filter(v=>v[0]>0).map(v=>v[1])),3);
 near(Math.min(...legs.filter(v=>v[0]<0).map(v=>v[1])),4.5);
});
await endCase('post five inches forward trims shelf without trimming legs',async()=>{
 const fp={at:[8,-8],width_ft:3,band_in:4,mantel:{style:'full'}};
 // Local x=1.55..1.75 and nearest depth=5 in.
 const {rows}=await fullParts(fp,{columns:[{at:[6.35,-6+5/12+.1],size:.2}]});
 const m=rows('mantel'),legs=m.filter(v=>Math.abs(v[2]-2/12)<1e-4);
 const shelf=m.filter(v=>v[1]>3+46/12+1e-4);
 near(Math.max(...legs.map(v=>v[0])),2);near(Math.max(...shelf.map(v=>v[0])),1.55);
});
for(const band_in of [4,6])await endCase(`battens clear full mantel legs and frieze band ${band_in}`,async()=>{
 const fp={at:[8,-8],width_ft:6,band_in,mantel:{style:'full'},hearth:{}};
 const {rows}=await fullParts(fp),v=rows('upper'),inner=1.5+band_in/12,outer=inner+.5,bot=3.125,mBot=3+46/12,friezeBot=5.625+band_in/12;
 const battens=v.filter(p=>p[2]>.01&&p[2]<.1);assert.ok(battens.length,'real upper battens');
 const boxes=[[-outer,-inner,bot,mBot],[inner,outer,bot,mBot],[-inner,inner,friezeBot,mBot]];
 for(const [x0,x1,y0,y1] of boxes)assert.ok(!battens.some(([x,y])=>x>x0+1e-4&&x<x1-1e-4&&y>y0+1e-4&&y<y1-1e-4),'no batten vertex inside a mantel box');
 // Each front batten triangle must also avoid crossing a box between vertices.
 const all=rows('upper');for(let i=0;i<all.length;i+=3){const t=all.slice(i,i+3);if(!t.every(p=>p[2]>.01&&p[2]<.1))continue;
  for(const [x0,x1,y0,y1] of boxes)assert.ok(Math.min(...t.map(v=>v[0]))>=x1-1e-4||Math.max(...t.map(v=>v[0]))<=x0+1e-4||Math.min(...t.map(v=>v[1]))>=y1-1e-4||Math.max(...t.map(v=>v[1]))<=y0+1e-4,'no batten triangle crossing a mantel box');
 }
});
assert.deepEqual(endFailures,[],'reviewed fireplace end regressions');
"""

# The original test remains untouched. Only its old whole-scene budgets and
# digests are excluded from this fixture replay; this test freezes fireplace
# geometry directly. All other corpus assertions continue to run.
CORPUS_ASSERT = r"""
const historicalSceneBaselines = new Set([
  'inset: draw and material counts match the pre-fix demo baseline',
  'bump_out: draw and material counts match the pre-fix demo baseline',
  'smooth inset keeps pre-batten shape and framing',
  'pre-Outside bump-out shape and framing preserved',
  'inset editable battens, Outside and firebox finish baseline',
  'inset merged battens, Outside and firebox finish baseline',
]);
const fixtureAssert = new Proxy(assert, {get(target,key) {
  const value = target[key];
  if (!['equal','deepEqual'].includes(key)) return value;
  return (...args) => {
    if (historicalSceneBaselines.has(args[2])) return;
    return value(...args);
  };
}});
"""
CORPUS = CORPUS_ASSERT + CORPUS.replace('assert.', 'fixtureAssert.')
DRIVER = CAPTURE + CORPUS.replace('  await out.ready;\n  return out;',
    "  await out.ready;\n  captureFireplace(out, 'corpus-' + String(++fingerprintIndex).padStart(3,'0'), plan, buildKit);\n  return out;") + ENDS_FIXTURES
if '--record' not in sys.argv:
    DRIVER += ENDS_CHECKS

if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='chauffeur_fireplace_body_') as scratch:
        os.environ['CHAUFFEUR_DATA_DIR'] = scratch
        from tools.demo_seed import porch_fireplace_demo_model
        from services.twin_model_bridge import flatten
        kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
        kit['manifest'] = {}
        code, output = run(DRIVER, {'kit':kit, 'demoPlan':flatten(porch_fireplace_demo_model())},
                           capture=True, timeout=120)
        if code:
            print('\n'.join(line for line in output.splitlines() if not line.startswith('FIREPLACE_')))
            sys.exit(code)
        marker = 'FIREPLACE_FINGERPRINTS='
        line = next((line for line in output.splitlines() if line.startswith(marker)), None)
        assert line, output
        actual = json.loads(line[len(marker):])
        if '--record' in sys.argv:
            FIXTURE.parent.mkdir(exist_ok=True)
            FIXTURE.write_text(json.dumps(actual,indent=2) + '\n',encoding='utf-8')
            print(f'Recorded {len(actual)} fireplace fingerprints')
        else:
            expected = json.loads(FIXTURE.read_text(encoding='utf-8'))
            changed = [k for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k)]
            if changed:
                descriptions = json.loads(next(line.split('=',1)[1] for line in output.splitlines() if line.startswith('FIREPLACE_DESCRIPTIONS=')))
                for label in sorted(changed):
                    print(label, descriptions.get(label))
            assert not changed, f'Fireplace fingerprints changed: {changed}'
            print(f'PASS {len(actual)} fireplace fingerprints (meshes, slots, position/normal/uv, rain)')
