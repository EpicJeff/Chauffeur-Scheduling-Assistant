"""Inset stair tops through the shared flight and real porch/pad entry points."""
import json
import sys
from pathlib import Path

from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const THREE = await import(three);
const {createHash} = await import('node:crypto');
const {buildTwin, buildingKey} = await import(file('static/twin/twin_generator.js'));
const {buildPadEdge, stairFlight, stairTopLift} = await import(file('static/twin/pad_edge_geometry.js'));
const {porchStairFrame, openSpans, isHouseSide, sideHandleEdges, defaultSideStair} = await import(file('static/twin/porch_stairs.js'));
const {groundAt, buildingBase} = await import(file('static/twin/twin_ground.js'));
const square = (x,y,X,Y) => [[x,y],[X,y],[X,Y],[x,Y]];
const near = (a,b) => assert.ok(Math.abs(a-b)<3e-5, `${a} != ${b}`);
const hash = value => createHash('sha256').update(value).digest('hex');
const geometryRow = g => ({attributes:Object.fromEntries(Object.keys(g.attributes).sort().map(k =>
  [k,Array.from(g.attributes[k].array)])), index:g.index ? Array.from(g.index.array) : null});
const fixture = (floor=3) => {
  const polygon=square(0,-6,12,0);
  // Pin the pre-ceiling porch geometry so this golden isolates the stairs feature.
  const room={id:'patio',kind:'porch',level:'L1',polygon, floor_offset_ft:0,flat_ceiling:false};
  const po={id:'patio',level:'L1',polygon,floor,columns:[{at:[1,-5],size:.5}],foundation:{type:'solid'}};
  const b={id:'b',position:[0,0],rotation:0,base:0,levels:[{id:'L1',elevation:floor,ceiling:9,outline:square(0,0,12,10)}],
    walls:[],rooms:[room],openings:[],roof:{sections:[]},porches:[po],stairs:[],anchors:[],items:[],fixtures:[]};
  return {units:'ft',materials:{},buildings:[b],site:{terraces:[]}};
};
const build = async (p,edit=false) => {
  const out=buildTwin(p,input.kit,'low',edit ? {editableLevel:'b:L1'} : {}); await out.ready; return out;
};
const snapshot = out => {
  const meshes=[]; out.root.traverse(o=>{if(o.isMesh)meshes.push({geometry:geometryRow(o.geometry),
    material:o.material.name,position:o.position.toArray(),rotation:o.rotation.toArray(),scale:o.scale.toArray()});});
  return {count:meshes.length,digest:hash(JSON.stringify(meshes))};
};
const padCases = () => [
  {}, {treads:false}, {rail:{style:'pickets',height_in:36}}, {rail:{style:'cable'}},
  {rail:{style:'panel',materials:{rail:{id:'wood_floor'}}},materials:{riser:{id:'base'},tread:{id:'floor'}},above_in:4}
].map((stair,i)=>{
  const polygon=i%2 ? square(1,2,9,8).reverse() : square(1,2,9,8);
  const pad={id:'pad',polygon,height:3,edges:polygon.map((_,j)=>j ? {edge:'sharp'} : {edge:'sharp',stair})};
  const plan={site:{terraces:[{polygon:square(-10,-10,20,20),height:-.5,blend:0}]}};
  return {plan,pad};
});
const collectPad = (plan,pad,flight=false) => {
  const rows=[],tops=[];
  const emit=(g,part,role,slot)=>{rows.push({part,role,slot,geometry:geometryRow(g)});g.dispose();};
  const emitTop=(polygon,top)=>tops.push({polygon,top});
  if(flight){
    const a=pad.polygon[0],b=pad.polygon[1],length=Math.hypot(b[0]-a[0],b[1]-a[1]);
    const axis=[(b[0]-a[0])/length,(b[1]-a[1])/length];
    const sign=Math.sign(pad.polygon.reduce((s,p,i)=>{const q=pad.polygon[(i+1)%pad.polygon.length];return s+p[0]*q[1]-p[1]*q[0];},0));
    stairFlight(plan,{a,axis,out:[axis[1]*sign,-axis[0]*sign],length},
      pad.height+stairTopLift(plan,pad,0).inches/12,pad.edges[0].stair,emit,emitTop,pad.height,{topBody:true});
  } else buildPadEdge(plan,pad,0,emit,emitTop);
  return {rows,tops};
};
{
  const room={kind:'porch',level:'L1',polygon:square(0,0,16,8)};
  const b={walls:[{level:'L1',kind:'solid',from:[0,0],to:[10,0]}]};
  assert.deepEqual(openSpans(b,room,0),[[10,16]]);
  assert.ok(sideHandleEdges(b,room).includes(0));
  assert.equal(isHouseSide(b,room,0),false);
  assert.deepEqual(defaultSideStair(b,{stairs:[]},room,0),{at:[13,0],width_ft:4});
  assert.equal(porchStairFrame(b,room,{at:[5,0],width_ft:4}),null,'wall-covered point has no open attachment');
  const frame=porchStairFrame(b,room,{at:[15,0],width_ft:4});
  assert.equal(frame.start,12);assert.equal(frame.length,4);assert.deepEqual(frame.span,[10,16]);
  const wide=porchStairFrame(b,room,{at:[13,0],width_ft:30});
  assert.equal(wide.length,6);assert.equal(wide.start,10);
  b.walls[0].to=[14.5,0];
  assert.deepEqual(openSpans(b,room,0),[]);assert.equal(isHouseSide(b,room,0),true);
  console.log('PASS partial house side exposes only its six-foot stair span; narrow remnants stay closed');
}
const vertices = row => {
  const p=row.geometry.attributes.position, result=[];
  for(let i=0;i<p.length;i+=3)result.push([p[i],-p[i+2],p[i+1]]);
  return result;
};
const limits = (row, axis) => {
  const values=vertices(row).map(p=>p[axis]);return [Math.min(...values),Math.max(...values)];
};
// Exercise both callers before comparing goldens: the surface owns the top step.
for(const direct of [false,true])for(const treads of [true,false]) {
  const stair={treads,materials:{tread:{id:'floor'}}},length=8,top0=3,riser=.5,tread=11/12;
  const pad={polygon:square(0,0,length,8),height:top0,edges:[{edge:'sharp',stair}]};
  const {rows,tops}=collectPad({},pad,direct),blocks=rows.filter(r=>r.part==='riser'&&limits(r,1)[0]<-1e-6);
  assert.equal(blocks.length,5,'six risers leave five outside blocks');
  const body=rows.find(r=>r.part==='riser'&&limits(r,1)[0]>=-1e-6);
  assert.ok(body,'pad closes its face with an inset riser body');
  near(limits(body,0)[0],0);near(limits(body,0)[1],length);
  near(limits(body,1)[0],0);near(limits(body,1)[1],tread);
  near(limits(body,2)[0],-.5);near(limits(body,2)[1],top0+.25/12-(treads?1.5/12:0));
  assert.equal(body.role,'patio_concrete');assert.equal(body.slot,stair.materials.riser);
  if(!treads) assert.ok(tops.some(t=>Math.abs(t.top-(top0+.25/12))<1e-6),'plain flush body emits its top');
  near(limits(blocks[0],1)[1],0,'first block starts at the edge');
  near(limits(blocks.at(-1),1)[0],-5*tread,'shortened run');
  for(const row of rows)for(const [u,y,h] of vertices(row))if(h>=top0-riser+1e-6)
    assert.ok(-y<=1e-6,'no top-height solid outside the edge');
  const inset=rows.filter(r=>r.part==='tread'&&limits(r,2)[1]>top0);
  assert.equal(inset.length,treads?1:0,'treads off omits inset slab');
  if(treads) {
    const row=inset[0];near(limits(row,0)[0],0);near(limits(row,0)[1],length);
    near(limits(row,1)[0],0);near(limits(row,1)[1],tread);
    near(limits(row,2)[1],top0+.25/12);near(limits(row,2)[1]-limits(row,2)[0],1.5/12);
    assert.equal(row.role,'patio_concrete');assert.deepEqual(row.slot,stair.materials.tread);
    const top=tops.find(t=>t.top>top0);near(top.top,top0+.25/12);
    assert.deepEqual(top.polygon,[[0,tread],[length,tread],[length,0],[0,0]]);
  }
}
for(const top0 of [0,.5])for(const treads of [false,true]) {
  const pad={polygon:square(0,0,8,8),height:top0,edges:[{edge:'sharp',stair:{treads,rail:{style:'pickets'}}}]};
  for(const direct of [false,true]) {
    const {rows,tops}=collectPad({},pad,direct);
    assert.equal(rows.length,treads?2:1,'one riser has only its inset pad body and optional tread, no rail');
    assert.equal(tops.length,1);
    for(const row of rows)for(const p of vertices(row))assert.ok(p.every(Number.isFinite),'zero-run footing is finite');
  }
}
for(const treads of [true,false]) {
  const stair={treads,above_in:12,materials:{riser:{id:'base'}}};
  const pad={polygon:square(0,0,8,8),height:3,edges:[{edge:'sharp',stair}]};
  const {rows,tops}=collectPad({},pad),body=rows[0];
  assert.equal(body.part,'riser');assert.deepEqual(body.slot,stair.materials.riser);
  near(limits(body,2)[1],(treads?4-1.5/12:3)+.25/12);
  assert.equal(tops.filter(t=>t.top>4-4/7).length,treads?1:0,'lifted plain body does not emit a patio-height top');
}
{
  const rows=[];
  stairFlight({}, {a:[0,0],axis:[1,0],out:[0,-1],length:8},.5,{treads:false},
    (g,part)=>{rows.push(part);g.dispose();});
  assert.deepEqual(rows,[],'shared flight leaves the inset body off by default for porches');
}
{
  const rows=[];
  stairFlight({}, {a:[0,0],axis:[1,0],out:[0,-1],length:8},3,{rail:{style:'pickets'}},
    (g,part)=>{rows.push({part,geometry:geometryRow(g)});g.dispose();});
  const firstPost=rows.find(r=>r.part==='rail');
  // The post embeds by one riser below its seating height, 2.5 ft.
  const uphill=vertices(firstPost).filter(p=>-p[1]<=1.5/12).map(p=>p[2]);
  near(Math.min(...uphill)+.5,2.5);near(Math.max(...uphill),2.5+3);
  near((limits(firstPost,1)[0]+limits(firstPost,1)[1])/2,-1.5/12);
}
const stairMeshes=(out,id='pstair:patio:0')=>(out.pickObjects.get(`b:${id}`)?.userData.partObjects||[]).map(p=>p.object);
for(const slotted of [false,true])for(const treads of [false,true]) {
  const plan=fixture(),stair={at:[6,-6],treads,...(slotted?{materials:{tread:{id:'floor'}}}:{})};
  plan.buildings[0].porches[0].stairs=[stair];
  const rows=stairMeshes(await build(plan));
  const inset=rows.filter(o=>{o.geometry.computeBoundingBox();return o.geometry.boundingBox.max.y>3;});
  assert.equal(inset.length,slotted&&treads?1:0,'porch draws top slab only with its own tread finish');
  assert.equal(rows.length,5*(treads?2:1)+(slotted&&treads?1:0));
}
console.log('PASS inset top bounds/height/material, shortened blocks, zero run, rail seat and real porch tread opt-in');
const noStairs=fixture(), baseline=await build(noStairs,true);
const observed={noStairs:snapshot(baseline),key:hash(buildingKey(noStairs,noStairs.buildings[0],input.kit,'low',{editableLevel:'b:L1'})),
  pads:padCases().map(({plan,pad})=>hash(JSON.stringify(collectPad(plan,pad))))};
{
  assert.deepEqual(observed,input.baseline,'stair-free meshes/positions/key unchanged and inset pad geometry pinned');
  for(const {plan,pad} of padCases())assert.deepEqual(collectPad(plan,pad,true),collectPad(plan,pad),'shared flight equals pad path');
  console.log('PASS shared pad parity (five fixtures), inset goldens and stair-free generator count/positions/key');
  const stairsOf=out=>[...out.pieces].filter(([key])=>key.startsWith('b:pstair:'));
  // The picker retains the exact source parts after static material batching.
  const triangles=rows=>rows.reduce((n,o)=>n+(o.geometry.index?.count ?? o.geometry.attributes.position.count)/3,0);
  const renderMeshes=out=>{let n=0;out.root.traverse(o=>{if(o.isMesh&&!o.layers.isEnabled(31))n++;});return n;};
  for(const [height,count] of [[3,6],[0,1]]){
    const plan=fixture(height), po=plan.buildings[0].porches[0]; po.stairs=[{at:[6,-6]}];
    const out=await build(plan,true), rows=stairMeshes(out);
    assert.equal(rows.length,(count-1)*2,'one body and tread per outer step, floor is the top step');
    assert.equal(triangles(rows),(count-1)*24,'12 triangles per box, two boxes per outer step');
    assert.equal(renderMeshes(out),renderMeshes(await build(fixture(height),true)),'default joins porch batch even in edit mode');
    assert.equal(out.pickObjects.has('b:pstair:patio:0'),count>1,'pick proxy exists when flight has solids');
    for(const o of rows){assert.equal(o.userData.kind,'porch_stair');assert.equal(o.userData.parentPieceId,'patio');assert.equal(o.userData.part,'stair');}
    console.log(`PASS ${height} ft drop: ${count} steps, ${triangles(rows)} triangles, tags/pick and zero added default draws`);
  }
  {
    const plan=fixture();plan.buildings[0].porches[0].stairs=[{at:[6,-9]}];
    const out=await build(plan);assert.equal(stairsOf(out).length,0);assert.equal(out.pickObjects.has('b:pstair:patio:0'),false);
    assert.deepEqual(snapshot(out),snapshot(await build(fixture())),'lost stair emits nothing');
    console.log('PASS lost stair draws nothing');
  }
  {
    const plan=fixture(2.5),b=plan.buildings[0],po=b.porches[0],room=b.rooms[0];
    b.position=[37,23];b.rotation=37;b.base=1.25;room.floor_offset_ft=.5;
    po.stairs=[{id:'pstair:patio:named',at:[6,-6],treads:false}];
    // The moved porch sits over a raised lot pad; local-origin sampling would see zero.
    plan.site.terraces=[{id:'ground',polygon:square(20,-10,65,50),height:1.25,blend:0}];
    const out=await build(plan),rows=stairMeshes(out,po.stairs[0].id); assert.equal(rows.length,5);
    const frame=porchStairFrame(b,room,po.stairs[0]),angle=b.rotation*Math.PI/180;
    const world=p=>[b.position[0]+Math.cos(angle)*p[0]-Math.sin(angle)*p[1],b.position[1]+Math.sin(angle)*p[0]+Math.cos(angle)*p[1]];
    out.root.updateMatrixWorld(true);const invRoot=out.root.matrixWorld.clone().invert();
    const stairGroup=out.pickObjects.get(`b:${po.stairs[0].id}`).parent;
    const point=(o,i)=>new THREE.Vector3().fromBufferAttribute(o.geometry.attributes.position,i).applyMatrix4(stairGroup.matrixWorld).applyMatrix4(invRoot);
    const top=buildingBase(plan,b)+po.floor+room.floor_offset_ft;
    const first=rows[0], p=first.geometry.attributes.position;let topEdge=0;
    for(let i=0;i<p.count;i++){
      const w=point(first,i),start=world(frame.a),d=[w.x-start[0],-w.z-start[1]];
      const outWorld=[Math.cos(angle)*frame.out[0]-Math.sin(angle)*frame.out[1],Math.sin(angle)*frame.out[0]+Math.cos(angle)*frame.out[1]];
      if(Math.abs(d[0]*outWorld[0]+d[1]*outWorld[1])<3e-5&&Math.abs(w.y-(top-.5))<3e-5)topEdge++;
    }
    assert.ok(topEdge>=2,'first block meets transformed porch side one riser below floor');
    for(const o of rows){o.geometry.computeBoundingBox();near(o.geometry.boundingBox.min.y+buildingBase(plan,b),.75);}
    const foot=world(frame.a.map((v,i)=>v+frame.axis[i]*frame.length/2+frame.out[i]*5*11/12));
    const last=rows.at(-1);last.geometry.computeBoundingBox();
    near(last.geometry.boundingBox.max.y+buildingBase(plan,b)-.5,groundAt(plan,...foot));
    console.log('PASS moved/rotated building, nonzero base and room offset, lot ground and buried footing');
  }
  {
    const plan=fixture(),b=plan.buildings[0],po=b.porches[0];
    b.rooms[0].floor_material={id:'floor',color:'#cbb8a1'};
    po.foundation.materials={solid:{id:'base',color:'#665544'}};
    const before=await build(plan,true);po.stairs=[{at:[6,-6]}];
    const after=await build(plan,true),parts=stairMeshes(after);
    assert.equal(renderMeshes(after),renderMeshes(before),'inherited porch finishes add no draws');
    const porchMaterials=new Set(before.pieces.get('b:patio').map(o=>o.material.name+o.material.color.getHexString()));
    assert.ok(parts.every(o=>porchMaterials.has(o.material.name+o.material.color.getHexString())));
    console.log('PASS unslotted stairs share authored porch foundation and slab finishes');
  }
  {
    const plan=fixture(),po=plan.buildings[0].porches[0];
    po.stairs=[{at:[6,-6],materials:{riser:{id:'granite',color:'#725439'},tread:{id:'floor',uv:{u:.25,v:.5,rotation:20}}},rail:{style:'cable'}}];
    const out=await build(plan),rows=stairMeshes(out);
    assert.ok(rows.some(o=>o.material.name==='black_metal'),'rails use existing black metal role');
    const first=rows[1],tread=rows[2];assert.notEqual(first.material,tread.material,'authored slots use distinct existing material paths');
    assert.notEqual(first.material,out.materials.get('patio_concrete'));
    const oldKey=buildingKey(plan,plan.buildings[0],input.kit,'low');
    po.stairs[0].riser_in=6;assert.notEqual(buildingKey(plan,plan.buildings[0],input.kit,'low'),oldKey,'stair geometry invalidates key');
    console.log('PASS explicit material slots, rails and stair geometry cache invalidation');
    const railKit=structuredClone(input.kit);railKit.materials.black_metal={...railKit.materials.black_metal,color:'#123456'};
    assert.notEqual(buildingKey(plan,plan.buildings[0],railKit,'low'),buildingKey(plan,plan.buildings[0],input.kit,'low'),
      'rail kit material participates in retained-building key');
    const slotKit=structuredClone(input.kit);slotKit.materials.granite={...slotKit.materials.granite,color:'#102030'};
    assert.notEqual(buildingKey(plan,plan.buildings[0],slotKit,'low'),buildingKey(plan,plan.buildings[0],input.kit,'low'),
      'stair slot kit material participates in retained-building key');
    // A narrow terrain strip at the foot lies outside the building/porch bounds.
    plan.site.terraces=[{id:'foot',polygon:square(0,-12,12,-10),height:-2,blend:0}];
    const footKey=buildingKey(plan,plan.buildings[0],input.kit,'low');
    plan.site.terraces[0].height=-3;
    assert.notEqual(buildingKey(plan,plan.buildings[0],input.kit,'low'),footKey,'terrain under flight invalidates footing');
    const far={id:'far',polygon:square(1000,1000,1010,1010),height:0,blend:0};
    plan.site.terraces.push(far);
    const farKey=buildingKey(plan,plan.buildings[0], input.kit,'low');
    far.height=1;
    assert.equal(buildingKey(plan,plan.buildings[0],input.kit,'low'),farKey,'far terrace must not invalidate stair house');
    far.height=-1;
    assert.equal(buildingKey(plan,plan.buildings[0],input.kit,'low'),farKey,'remote lower terrain within existing bound stays unrelated');
    console.log('PASS rail/slot material and outlying flight terrain cache invalidation');
  }
  {
    const plan=fixture(),po=plan.buildings[0].porches[0];
    po.stairs=[{at:[3,-6],rail:{style:'pickets'}}];
    const one=await build(plan,true),parts=stairMeshes(one);
    console.log(`COST default six-riser flight: 120 triangles; picket rails: ${triangles(parts)-120} additional triangles`);
    po.stairs.push({id:'pstair:patio:second',at:[9,-6],rail:{style:'pickets'}});
    const two=await build(plan,true);
    assert.equal(renderMeshes(two),renderMeshes(one),'second flight rails join the existing porch metal batch');
    for(const id of ['pstair:patio:0','pstair:patio:second']){
      assert.ok(two.pickObjects.has(`b:${id}`));
      assert.ok(stairMeshes(two,id).every(o=>o.userData.parentPieceId==='patio'),'parent restored between stairs');
    }
    const legacy=fixture();legacy.buildings[0].rooms=[];legacy.buildings[0].porches[0].stairs=[{at:[6,-6]}];
    assert.equal(stairMeshes(await build(legacy)).length,10,'legacy porch without matching room still draws stairs');
    console.log('PASS multiple stairs, shared rail batch and legacy porch');
  }
}
"""


if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    # Stair-free output retained; pad goldens repinned after inset body and real yard closure checks passed.
    baseline = {
        'noStairs': {'count': 6, 'digest': 'fe275bcd8af6a3bc60d613673005d7824393f9b5a7f829efd6ff4ff62deaf731'},
        # The key includes the fixture's explicit flat-ceiling opt-out.
        'key': '1321b2672e5cb8fd0935088ba15577fa0f7e93520d971a379114bf0bdb79edba',
        'pads': [
            '029924cb4e497e09c78ca77ee5eae0ab18528bc2345026b5d6a2912ae5428617',
            '1d748c6b1c452f5f1cb07b20e907cb18f9cb73a525105c7047bb28f37d3d9969',
            '5e40c5f5050bc3da1b7bc029e9ee20f69fb77460d6fa3a4b4f28adf9892ec816',
            'c0ce14031508c44b1bc8ec3fbb90367e3e8c8b3334d71365761748ee996f32e7',
            'c753e6ff3e1551848342482e8ab2ff706b26f3c1b992c03cce4fafc23f2d4682',
        ],
    }
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': kit,
                                   'baseline': baseline})
    print(output)
    sys.exit(code or 0)
