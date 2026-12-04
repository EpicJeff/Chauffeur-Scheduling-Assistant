"""CPU geometry proof for Task 12; Chromium input/round gates stay in t12 live.

Reuse Task 11's renderer and DOM doubles, with real household geometry and
three.js camera rays. Scratch files are direct children of system temp.
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_twin_drag_js import DRIVER as DRAG_DRIVER

DRIVER = DRAG_DRIVER.split('const {createDrag, piecesOnMovedJoints}')[0] + r"""
const {createDrag} = await import(file('static/twin/editor/drag.js'));
const {createHandles} = await import(file('static/twin/editor/handles.js'));
const {mountTwin} = await import(file('static/twin/twin_view.js'));
const {hostPoint} = await import(file('static/twin/twin_hosts.js'));
const THREE = await import(three);
let passed = 0;
const ok = text => {passed++; console.log('  ok ' + text);};
const B = 'pool-house', K = 'room:5d7de10ca48340ae85c407d22337c6f7';
const W = 'wall:9adea4c38eb2430697cf47d4ddee9d2a';
const WEST = 'wall:17ec2a8dad9e47d0aefbfe143524c1c2~2', NORTH = 'wall:d60289b4c26b487db5145bdeb22d530e';
const O = 'opening:4009c0058fbc4f09bd0edbc4b2b0e4b5';
const building = flat.buildings.find(b => b.id === B);
building.anchors.push({id:'switch:t12',kind:'switch',offset:0,host:{wall:WEST,side:'left',at:2.5,z:4}});
building.items.push({id:'chair:t12',kind:'chair',offset:0,host:{floor:K,u:.25,v:.4}});
const host = new Element(), view = await mountTwin(host,{plan:flat,kit,tier:'low',preserveCamera:true});
view.showAnchors = true;
await view.setEditableLevel(B + ':L1'); view.setView(B + ':L1');
const abort = new AbortController(), ops = [];
let selected, handles, refuse = false, enabled = true;
const select = (kind,id) => {selected={kind,id,building:B,level:'L1',room:K};};
const commit = op => {ops.push(op);if(refuse)throw Error('server refused');};
const drag = createDrag({view,model:()=>flat,onPreview:p=>handles.show(p),onCommit:commit});
handles = createHandles({view,getPlan:()=>flat,getSelection:()=>selected,canEdit:()=>enabled,
  drag,onCommit:commit,signal:abort.signal});
function world(p) {
  const a=(building.rotation||0)*Math.PI/180,b=building.position||[0,0];
  return new THREE.Vector3((Math.cos(a)*p[0]-Math.sin(a)*p[1]+b[0])*.3048,
    (p[2]+(building.base||0))*.3048,-(Math.sin(a)*p[0]+Math.cos(a)*p[1]+b[1])*.3048);
}
function look(eye,target) {
  view.camera.position.copy(world(eye)); view.camera.lookAt(world(target)); view.camera.updateMatrixWorld(true);
}
function event(p) {
  const point=world(p).project(view.camera);
  return {clientX:(point.x+1)*720,clientY:(1-point.y)*450};
}
function down(p){assert.ok(handles.begin(event(p)),'handle answers its exact model point: '+p);}
async function reset(){await view.rebuild(flat);view.setView(B+':L1');ops.length=0;handles.show(null);}
const near=(a,b,tol=.01)=>assert.ok(Math.abs(a-b)<tol,`${a} is near ${b}`);

select('wall',W);
const wall=building.walls.find(w=>w.id===W), mid=wall.from.map((v,i)=>(v+wall.to[i])/2);
look([mid[0],mid[1]-.01,90],[...mid,0]);
assert.equal(handles.handles().filter(h=>h.kind==='wall').length,1);
assert.equal(handles.handles().filter(h=>h.kind==='joint').length,building.rooms.find(r=>r.id===K).joints.length);
down([...mid,0]); handles.update(event([mid[0],mid[1]-2,0]));
assert.equal(ops.length,0); near(view.plan.buildings.find(b=>b.id===B).walls.find(w=>w.id===W).from[1],mid[1]-2);
await handles.finish(); assert.equal(ops.length,1);assert.equal(ops[0].op,'move_wall');near(ops[0].by[1],-2);
ok('wall handle at floor level previews connected geometry and posts once on release');

await reset();select('room',K);
const corner=building.joints.find(j=>Math.hypot(j.at[0]-17.75,j.at[1]-17.333333333333332)<.01);
look([17.75,17.32,90],[17.75,17.33,0]);
down([...corner.at,0]);handles.update(event([corner.at[0]+1.5,corner.at[1]-1,0]));await handles.finish();
assert.equal(ops.length,1);assert.equal(ops[0].op,'move_joint');assert.equal(ops[0].joint,corner.id);
near(ops[0].to[0],corner.at[0]+1.5,.3);near(ops[0].to[1],corner.at[1]-1,.3);
ok('focused room corner dot gives move_joint without a selecting click');

await reset();select('room',K);look([8,7.99,90],[8,8,0]);
view.pick=()=>({kind:'room',id:K,building:B});
down([8,8,0]);handles.update(event([8,6,0]));await handles.finish();
assert.equal(ops.length,1);assert.equal(ops[0].op,'move_room');near(ops[0].by[1],-2);
ok('an open floor point gives one move_room');

await reset();select('opening',O);view.pick=()=>null;
const opening=building.openings.find(o=>o.id===O), west=building.walls.find(w=>w.id===WEST);
const at=a=>[0,west.from[1]-a,(opening.head+opening.sill)/2];
look([-25,at(opening.at)[1],at(opening.at)[2]+1],at(opening.at));
assert.deepEqual(handles.handles().filter(h=>h.kind.startsWith('opening')).map(h=>h.kind).sort(),
  ['opening_middle','opening_edge_left','opening_edge_right','opening_edge_top','opening_edge_bottom'].sort());
for(const [kind,start,end,field,amount] of [
  ['middle',at(opening.at),at(opening.at+2),'at',opening.at+2],
  ['left',at(opening.at-opening.width/2),at(opening.at-opening.width/2-1),'width',opening.width+1],
  ['right',at(opening.at+opening.width/2),at(opening.at+opening.width/2-1),'width',opening.width-1],
  ['top',[...at(opening.at).slice(0,2),opening.head],[...at(opening.at).slice(0,2),opening.head+.5],'head',opening.head+.5],
  ['bottom',[...at(opening.at).slice(0,2),opening.sill],[...at(opening.at).slice(0,2),opening.sill-.5],'sill',opening.sill-.5],
]) {
  ops.length=0;down(start);handles.update(event(end));assert.equal(ops.length,0);await handles.finish();
  assert.equal(ops.length,1);assert.equal(ops[0].op,kind==='middle'?'move_hosted':'resize_opening');near(ops[0][field],amount);
  if(kind==='left')near(ops[0].at+ops[0].width/2,opening.at+opening.width/2);
  if(kind==='right')near(ops[0].at-ops[0].width/2,opening.at-opening.width/2);
  await view.rebuild(flat);view.setView(B+':L1');
}
ok('five exact opening points slide, keep opposite edges fixed, and change head/sill');
// Pointer bursts recut once per frame, and release flushes the final preview.
select('opening',O);look([-25,at(opening.at)[1],at(opening.at)[2]+1],at(opening.at));
const originalRebuildLevel=view.rebuildLevel.bind(view);let recuts=0;
view.rebuildLevel=(...args)=>{++recuts;return originalRebuildLevel(...args);};
down(at(opening.at));
handles.update(event(at(opening.at+.5)));handles.update(event(at(opening.at+1)));
assert.equal(recuts,0,'no synchronous recut for pointer bursts');
// This harness has no rAF: the timer fallback must also coalesce deterministically.
await new Promise(resolve=>setTimeout(resolve,0));
assert.equal(recuts,1);near(view.plan.buildings.find(b=>b.id===B).openings.find(o=>o.id===O).at,opening.at+1);
handles.update(event(at(opening.at+1.5)));await handles.finish();
assert.equal(recuts,2,'release flushes latest preview exactly once');
await new Promise(resolve=>setTimeout(resolve,0));assert.equal(recuts,2,'cancelled callback cannot recut after release');
view.rebuildLevel=originalRebuildLevel;await reset();
ok('opening pointer bursts coalesce and release flushes the latest preview');


await reset();select('anchor','switch:t12');
look([7,11,5],[.5,16.6,4]);
const switchPiece=building.anchors.find(a=>a.id==='switch:t12'), p=hostPoint(building,switchPiece.host);
down(p);handles.update(event([.25,west.from[1]-1,4]));await handles.finish();
assert.equal(ops.length,1);assert.equal(ops[0].op,'move_hosted');assert.equal(ops[0].host.wall,WEST);
assert.equal(ops[0].host.side,'left');near(ops[0].host.at,1);near(ops[0].host.z,4);
ok('hosted handle slides on the actual wall face');

await reset();select('anchor','switch:t12');look([7,11,5],[.5,16.6,4]);
down(p);
for(const point of [[.25,west.from[1]-.45,4],[.6,west.from[1]-.25,4],[1.5,west.from[1]-.25,4]])handles.update(event(point));
await handles.finish();assert.equal(ops.length,1);assert.equal(ops[0].host.wall,NORTH);
assert.equal(ops[0].host.side,'right');near(ops[0].host.at,1.5);near(ops[0].host.z,4);
assert.equal(building.anchors.find(a=>a.id==='switch:t12').host.wall,WEST,'source stays immutable');
ok('camera ray crossing the inside corner rehosts the same switch to the adjacent face');

await reset();select('item','chair:t12');
const chair=building.items.find(i=>i.id==='chair:t12'), chairAt=hostPoint(building,chair.host);
look([chairAt[0],chairAt[1]-.01,60],chairAt);
down(chairAt);handles.update(event([chairAt[0]+1,chairAt[1]+1,chairAt[2]]));await handles.finish();
assert.equal(ops.length,1);assert.equal(ops[0].op,'move_hosted');assert.equal(ops[0].host.floor,K);
const movedChair=hostPoint(building,ops[0].host);near(movedChair[0],chairAt[0]+1);near(movedChair[1],chairAt[1]+1);near(movedChair[2],chairAt[2]);
ok('hosted floor item slides in plan and retains its floor height');

await reset();select('opening',O);look([-25,at(opening.at)[1],at(opening.at)[2]+1],at(opening.at));
down(at(opening.at));handles.update(event(at(opening.at+1)));await handles.finish(true);
assert.equal(ops.length,0);assert.equal(view.plan,flat);assert.equal(selected.id,O);
refuse=true;down(at(opening.at));handles.update(event(at(opening.at+1)));
await assert.rejects(handles.finish(),/server refused/);assert.equal(ops.length,1);assert.equal(view.plan,flat);assert.equal(selected.id,O);
enabled=false;assert.deepEqual(handles.handles(),[]);assert.equal(handles.begin(event(at(opening.at))),false);
ok('cancel posts nothing, server refusal rolls back, selection persists, and read-only hides handles');

enabled=true;refuse=true;ops.length=0;
const left=at(opening.at-opening.width/2), inverted=at(opening.at+opening.width);
down(left);handles.update(event(inverted));
view.scene.traverse(o=>{const p=o.geometry?.attributes.position;if(p)for(const v of p.array)assert.ok(Number.isFinite(v));});
await assert.rejects(handles.finish(),/server refused/);assert.equal(ops.length,1);assert.ok(ops[0].width<0);
assert.equal(view.plan,flat);
ok('an invalid edge release still posts to the server while drawable buffers stay finite');

// R42: a CPU scene count, explicitly excluding the stubbed yard and GPU passes.
building.anchors=building.anchors.filter(a=>a.id!=='switch:t12');
building.items=building.items.filter(i=>i.id!=='chair:t12');
await view.rebuild(flat);view.setView(B+':L1');
const {createSelection}=await import(file('static/twin/editor/selection.js'));
createSelection({view,getModel:()=>flat}).focusRoom(K,B);
let submissions=0;
view.scene.traverse(o=>{
  if(!(o.isMesh||o.isLine)||!o.layers.test(view.camera.layers))return;
  for(let p=o;p;p=p.parent)if(!p.visible)return;
  submissions+=Array.isArray(o.material)?o.geometry.groups.length:1;
});
console.log(`Focused household CPU house mesh/line submissions (yard stubbed): ${submissions}`);
// Roof-plane handles use actual perspective rays and inch snapping.
refuse=false;
const {solarPoint}=await import(file('static/twin/twin_solar.js'));
building.solar_zones=[{id:'solar:test',roof:'roof:test',plane:[0,.5,15],rect:[5,5,15,15]}];
select('solar_zone','solar:test');selected.room=null;view.setView('ext');
look([10,-40,60],solarPoint([0,.5,15],[10,10]));handles.show(null);ops.length=0;
assert.equal(handles.handles().filter(h=>h.kind.startsWith('solar_')).length,5);
down(solarPoint([0,.5,15],[10,10],.15));handles.update(event(solarPoint([0,.5,15],[11.13,12.14],.15)));await handles.finish();
assert.equal(ops.at(-1).op,'update_solar_zone');near(ops.at(-1).rect[0],6+2/12);near(ops.at(-1).rect[1],7+2/12);
ops.length=0;handles.show(null);down(solarPoint([0,.5,15],[15,10],.15));handles.update(event(solarPoint([0,.5,15],[17,10],.15)));await handles.finish();
near(ops[0].rect[2],17);near(ops[0].rect[0],5);
ok('five solar handles move and resize in roof coordinates with inch snapping');
abort.abort();view.dispose();
console.log(`${passed}/${passed} passed`);
"""


WIDTH_DRIVER = DRAG_DRIVER.split('const {createDrag, piecesOnMovedJoints}')[0] + r"""
const THREE=await import(three);
const {createHandles}=await import(file('static/twin/editor/handles.js'));
const {mountTwin}=await import(file('static/twin/twin_view.js'));
flat.buildings=[];flat.site={hardscape:[]};
const abort=new AbortController(),ops=[];
let passed=0,selected;
const ok=text=>{passed++;console.log('  ok '+text);};
const near=(a,b,tolerance=1e-6)=>assert.ok(Math.abs(a-b)<tolerance,`${a} near ${b}`);
const view=await mountTwin(new Element(),{plan:flat,kit,tier:'low',preserveCamera:true});
const handles=createHandles({view,getPlan:()=>flat,getSelection:()=>selected,canEdit:()=>true,
 drag:{},onCommit:op=>ops.push(op),signal:abort.signal});
// Path width handles: one per drawn point at left normal * half, drag snaps & clamps, insert/remove keep widths in step.
const outlineNode = new Element();
const oldGetById = document.getElementById;
document.getElementById = id => id === 'editor-drag-outline' ? outlineNode : oldGetById(id);
const worldSite = p => new THREE.Vector3(p[0]*.3048, (p[2]||0)*.3048, -p[1]*.3048);
const lookSite = (eye, target) => {
  view.camera.position.copy(worldSite(eye)); view.camera.lookAt(worldSite(target)); view.camera.updateMatrixWorld(true);
};
const eventSite = p => {
  const pt = worldSite(p).project(view.camera);
  return {clientX:(pt.x+1)*720, clientY:(1-pt.y)*450};
};
const downSite = (p, extra={}) => assert.ok(handles.begin({...eventSite(p), ...extra}), 'site handle answers its model point: '+p);
flat.site.hardscape = [{id:'path:widths', kind:'path', points:[[0,0],[10,0],[10,10]], width:4, material:'patio_concrete'}];
selected = {kind:'hardscape', id:'path:widths', building:null};
lookSite([5,5,80], [5,5,0]); handles.show(null); ops.length = 0;
let pw = handles.handles().filter(h => h.kind === 'path_width');
assert.equal(pw.length, 3, 'one path_width handle per drawn point');
near(pw[0].at[0], 0); near(pw[0].at[1], 2);
const invSq2 = 1 / Math.SQRT2;
near(pw[1].at[0], 10 - 2*invSq2); near(pw[1].at[1], 2*invSq2);
near(pw[2].at[0], 8); near(pw[2].at[1], 10);
ok('path_width handles sit one per point at point + left normal * half');
// Regression checks collect both defects before failing, with a clean source per case.
const widthFailures=[];
async function widthCheck(name,work){try{await work();ok(name);}catch(e){widthFailures.push(name+': '+e.message);await handles.finish(true);}}
for(const widths of [undefined,[null,6,null]])await widthCheck('sub-inch width jitter preserves inherited width '+JSON.stringify(widths),async()=>{
 const p=flat.site.hardscape[0];if(widths)p.widths=widths;else delete p.widths;
 ops.length=0;handles.show(null);
 const grip=handles.handles().find(h=>h.kind==='path_width'&&h.index===0);
 downSite(grip.at);handles.update(eventSite([grip.at[0],grip.at[1]+.01,grip.at[2]]));await handles.finish();
 assert.equal(ops.length,0,'no effective width change posts no override or history operation');
});
delete flat.site.hardscape[0].widths;
await widthCheck('sub-inch width jitter preserves non-inch inherited width',async()=>{
 const p=flat.site.hardscape[0];p.width=3.3;
 try {
  ops.length=0;handles.show(null);
  const grip=handles.handles().find(h=>h.kind==='path_width'&&h.index===0);
  downSite(grip.at);handles.update(eventSite([grip.at[0],grip.at[1]+.01,grip.at[2]]));await handles.finish();
  assert.equal(ops.length,0,'non-inch effective width jitter posts no override or history operation');
 } finally {p.width=4;}
});
const {pathBoundaries,pathSamples,pathWidthAt}=await import(file('static/twin/path_shapes.js'));
for(const turn of [1,-1])await widthCheck('rounded corner grip lies on drawn edge and measures from arc '+turn,async()=>{
 const p=flat.site.hardscape[0];p.points=[[0,0],[10,0],[10,turn*10]];p.corner='rounded';p.radius=3;
 ops.length=0;handles.show(null);
 const grip=handles.handles().find(h=>h.kind==='path_width'&&h.index===1);
 const edge=pathBoundaries(p).left.reduce((a,b)=>Math.hypot(a[0]-grip.at[0],a[1]-grip.at[1])<Math.hypot(b[0]-grip.at[0],b[1]-grip.at[1])?a:b);
 assert.ok(Math.hypot(edge[0]-grip.at[0],edge[1]-grip.at[1])<.01,'grip within 0.01 ft of left edge');
 downSite(grip.at);handles.update(eventSite([...edge,grip.at[2]]));await handles.finish();
 assert.equal(ops.length,0,'dragging to drawn edge reads unchanged path width');
 const origin=pathSamples(p).find(sample=>Math.abs(sample.s-pathWidthAt(p).stations[1])<1e-8).at;
 downSite(grip.at);handles.update(eventSite([origin[0]+2*(grip.at[0]-origin[0]),origin[1]+2*(grip.at[1]-origin[1]),grip.at[2]]));await handles.finish();
 assert.equal(ops.length,1);near(ops[0].widths[1],8);
});
flat.site.hardscape[0].points=[[0,0],[10,0],[10,10]];delete flat.site.hardscape[0].corner;delete flat.site.hardscape[0].radius;
await widthCheck('interior averaged-normal drag posts a normal history operation',async()=>{
 ops.length=0;handles.show(null);const grip=handles.handles().find(h=>h.kind==='path_width'&&h.index===1);
 downSite(grip.at);handles.update(eventSite([10-3*invSq2,3*invSq2,0]));await handles.finish();
 assert.deepEqual(ops,[{op:'update_site_shape',list:'hardscape',index:0,widths:[null,6,null]}]);
});
assert.deepEqual(widthFailures,[]);
ops.length=0;handles.show(null);
// Dragging point 0 handle on a path without widths initializes [value, null, null], snaps to inch, previews outline, posts once.
outlineNode.points = '';
downSite(pw[0].at);
handles.update(eventSite([0, 3.04, 0])); // 2 * 3.04 = 6.08 -> snaps to 6 + 1/12 = 6.083333...
assert.equal(ops.length, 0);
assert.ok(outlineNode.points && outlineNode.points.length > 0, 'path_width drag previews outline');
await handles.finish();
assert.equal(ops.length, 1);
assert.equal(ops[0].op, 'update_site_shape');
assert.equal(ops[0].list, 'hardscape');
assert.equal(ops[0].widths.length, 3);
near(ops[0].widths[0], 6 + 1/12, 1e-6);
assert.equal(ops[0].widths[1], null);
assert.equal(ops[0].widths[2], null);
// Clamping: below 1 clamps to 1, above 30 clamps to 30.
ops.length = 0; handles.show(null);
downSite(pw[0].at); handles.update(eventSite([0, 0.1, 0])); await handles.finish();
assert.equal(ops[0].widths[0], 1, 'clamps min to 1 ft');
ops.length = 0; handles.show(null);
downSite(pw[0].at); handles.update(eventSite([0, 25, 0])); await handles.finish();
assert.equal(ops[0].widths[0], 30, 'clamps max to 30 ft');
ok('path_width drag posts snapped, clamped widths once on release and previews outline');
// Insert and remove on a path WITHOUT widths post no widths field.
ops.length = 0; handles.show(null);
const insPlain = handles.handles().find(h => h.kind === 'site_insert');
downSite(insPlain.at); await handles.finish();
assert.equal(ops.length, 1); assert.equal(ops[0].points.length, 4);
assert.equal('widths' in ops[0], false, 'insert on plain path sends no widths');
ops.length = 0; handles.show(null);
const vtxPlain = handles.handles().find(h => h.kind === 'site_vertex');
downSite(vtxPlain.at, {altKey:true}); await handles.finish();
assert.equal(ops.length, 1); assert.equal(ops[0].points.length, 2);
assert.equal('widths' in ops[0], false, 'remove on plain path sends no widths');
// Insert and remove on a path WITH widths post matching widths; vertex move keeps widths unchanged.
flat.site.hardscape[0].widths = [4, 6, 10];
flat.site.hardscape[0].width_blend = 'straight';
ops.length = 0; handles.show(null);
pw = handles.handles().filter(h => h.kind === 'path_width');
near(pw[2].at[0], 5); near(pw[2].at[1], 10); // width 10 -> half 5 along [-1, 0]
const insWeighted = handles.handles().find(h => h.kind === 'site_insert');
downSite(insWeighted.at); await handles.finish();
assert.equal(ops.length, 1); assert.equal(ops[0].points.length, 4); assert.equal(ops[0].widths.length, 4);
near(ops[0].widths[0], 4); near(ops[0].widths[1], 5); near(ops[0].widths[2], 6); near(ops[0].widths[3], 10);
ops.length = 0; handles.show(null);
const vtxWeighted = handles.handles().filter(h => h.kind === 'site_vertex')[1];
downSite(vtxWeighted.at, {altKey:true}); await handles.finish();
assert.equal(ops.length, 1); assert.equal(ops[0].points.length, 2); assert.deepEqual(ops[0].widths, [4, 10]);
ops.length = 0; handles.show(null);
downSite(vtxWeighted.at); handles.update(eventSite([11, 0, 0])); await handles.finish();
assert.equal(ops.length, 1); assert.equal('widths' in ops[0], false, 'moving a vertex leaves widths untouched');
ok('insert and remove keep widths in step and omit widths on plain paths');
document.getElementById = oldGetById;
abort.abort();view.dispose();
console.log(`${passed}/${passed} passed`);
"""

# Match the editor's order: mount an empty scene, attach its tools, then load
# the model. This runs in a separate Node process with a hard deadline.
BOOT_DRIVER = DRAG_DRIVER.split('const {createDrag, piecesOnMovedJoints}')[0] + r"""
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {createSceneTools}=await import(file('static/twin/editor/scene_tools.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
const B='pool-house', K='room:5d7de10ca48340ae85c407d22337c6f7', W='wall:17ec2a8dad9e47d0aefbfe143524c1c2~2';
const nodes=new Map();
Element.prototype.setPointerCapture=function(id){this.capture=id;};
Element.prototype.hasPointerCapture=function(id){return this.capture===id;};
Element.prototype.releasePointerCapture=function(){this.capture=null;};
Element.prototype.getAttribute=function(k){return this[k];};
Element.prototype.querySelectorAll=function(){return [];};
Element.prototype.querySelector=function(){return null;};
const doc=new Element();
doc.createElement=tag=>{const node=new Element();if(tag==='button')node.getBoundingClientRect=()=>({width:47,height:44});return node;};
doc.getElementById=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
doc.querySelector=()=>null;doc.querySelectorAll=()=>[];globalThis.document=doc;
const b=flat.buildings.find(b=>b.id===B);
b.rooms.find(r=>r.id===K).name="Emma's Room";
b.anchors.push({id:'anchor:t12-switch',kind:'switch',offset:0,device:null,host:{wall:W,side:'left',at:2.5,z:4}});
const empty={buildings:[],site:{},materials:{}};
let current=empty;
const view=await mountTwin(new Element(),{plan:empty,kit,tier:'high',preserveCamera:true});
view.showAnchors=true;
const abort=new AbortController();let gestureEnds=0;
const tools=createSceneTools({view,getPlan:()=>current,getModel:()=>current,getSheets:()=>({}),edit:()=>{},op:()=>{},
  onGestureEnd(){assert.equal(tools.dragging(),false,'gesture owner is cleared before notification');gestureEnds++;},
  panel:{clearSelection(){},focusSelection(){}},canEdit:()=>true,signal:abort.signal});
current=flat;await view.rebuild(current);tools.refresh();
assert.ok(view.pieceIds(B).includes('anchor:t12-switch'));
const point=hostPoint(b,b.anchors.find(a=>a.id==='anchor:t12-switch').host);
assert.ok(point.every(Number.isFinite));
const THREE=await import(three);
const world=p=>{
  const angle=(b.rotation||0)*Math.PI/180, pos=b.position||[0,0];
  return new THREE.Vector3((Math.cos(angle)*p[0]-Math.sin(angle)*p[1]+pos[0])*.3048,
    (p[2]+(b.base||0))*.3048,-(Math.sin(angle)*p[0]+Math.cos(angle)*p[1]+pos[1])*.3048);
};
const descendants=node=>node.children.flatMap(child=>[child,...descendants(child)]);
const waitReady=async()=>{while(!view.ready)await new Promise(r=>setTimeout(r,1));};
descendants(nodes.get('editor-floors')).find(n=>n.textContent==='All floors').dispatchEvent(new Event('click'));
await waitReady();
view.setCameraState({position:world([15.5,-60,30]).toArray(),target:world([15.5,11,8]).toArray()});
const target=world([15.5,11,8]).project(view.camera);
const canvas=view.renderer3.domElement;
for(const type of ['pointerdown','pointerup']) {
  const event=new Event(type,{bubbles:true});
  Object.assign(event,{pointerId:1,button:0,clientX:(target.x+1)*720,clientY:(1-target.y)*450});
  canvas.dispatchEvent(event);
}
assert.equal(tools.selection().kind,'building');assert.equal(tools.selection().id,B);
assert.equal(nodes.get('piece-card').children[0].textContent,b.name);
const floorButton=descendants(nodes.get('editor-floors')).find(n=>n.dataset.floor===B+':L1');
floorButton.dispatchEvent(new Event('click'));await waitReady();
assert.equal(tools.selection().kind,'level');assert.equal(tools.selection().id,'L1');
assert.equal(nodes.get('piece-card').children[0].textContent,b.levels.find(l=>l.id==='L1').name);
console.log('  ok exterior pointer tap and the actual Floors button open their building and level cards');
view.controls.dispatchEvent({type:'change'});
tools.select({pieceId:K,buildingId:B});
while(!view.ready)await new Promise(r=>setTimeout(r,1));
const project=view.screenOfFloor.bind(view),projections=[];
view.screenOfFloor=(x,y,key,height=0)=>{projections.push({x,y,key,height});return project(x,y,key,height);};
view.setCameraState({position:world([20,10,90]).toArray(),target:world([20,10,0]).toArray()});
projections.length=0;
tools.select({pieceId:W,buildingId:B});
const wall=b.walls.find(w=>w.id===W);
const assertTopProjected=()=>assert.ok(projections.some(p=>p.key===B+':L1'&&p.height===wall.height&&p.x===wall.from[0]&&p.y===wall.from[1]),
  'selected wall top is projected by dimensions.position()');
assert.equal(tools.selection().id,W);assertTopProjected();
const labels=()=>descendants(canvas.parentElement).filter(n=>n.dataset.dimension);
assert.ok(labels().some(n=>!n.hidden&&Number.isFinite(parseFloat(n.style.left))),'selection change positions rendered dimension buttons');
for(const node of labels())node.style.left='stale';
projections.length=0;await view.rebuild(current);assertTopProjected();
assert.ok(labels().every(n=>n.hidden||nodePositioned(n)),'real twinrebuilt event repositions retained buttons');
function nodePositioned(node){return node.style.left!=='stale'&&Number.isFinite(parseFloat(node.style.left));}
console.log('  ok actual wall selection and twinrebuilt both run height-aware dimension positioning');
// No preview or operation is needed to notify the editor of a completed press.
doc.closest=()=>null;
for(const ending of ['pointerup','Escape','lostpointercapture']){
 tools.select({pieceId:W,buildingId:B});
 const handle=tools.handles().find(h=>h.kind==='wall'&&h.id===W);assert.ok(handle);
 const p=world(handle.at).project(view.camera),before=gestureEnds;
 const pointer=type=>{const e=new Event(type);Object.assign(e,{pointerId:1,button:0,clientX:(p.x+1)*720,clientY:(1-p.y)*450});(type==='pointerup'?doc:canvas).dispatchEvent(e);};
 pointer('pointerdown');assert.equal(tools.dragging(),true);
 if(ending==='Escape'){const e=new Event('keydown',{cancelable:true});e.key='Escape';doc.dispatchEvent(e);}
 else pointer(ending);
 assert.equal(gestureEnds,before+1,ending+' notifies once without a preview');
 pointer('pointerup');pointer('lostpointercapture');
 assert.equal(gestureEnds,before+1,'duplicate terminal events never notify twice');
}
console.log('  ok no-op handle presses notify after pointerup, Escape and lost capture exactly once');
view.setCameraState({position:world([7,11,5]).toArray(),target:world([.5,16.6,4]).toArray()});
const projected=world(point).project(view.camera);
assert.equal(view.pick((projected.x+1)*720,(1-projected.y)*450)?.id,'anchor:t12-switch',
  'the switch wins over its hosting wall on a real perspective ray');
// A room selection no longer enters room focus. The contextual title below
// needs the same explicit focus action used by the room card in the editor.
tools.focusRoom({id:K,building:B});
tools.select({pieceId:'anchor:t12-switch',buildingId:B});
view.controls.dispatchEvent({type:'change'});tools.handles();
assert.equal(tools.selection().id,'anchor:t12-switch');
tools.select({pieceId:'opening:4009c0058fbc4f09bd0edbc4b2b0e4b5',buildingId:B});
assert.equal(nodes.get('piece-card').children[0].textContent,"Window, emma's room north wall");
abort.abort();view.dispose();
console.log('  ok high-tier editor startup with a wall switch, scene tools, camera change, hosted selection and R46 title form terminates');
"""


def run():
    if not shutil.which('node'):
        print('SKIP node is unavailable')
        return
    from services.twin_model_bridge import assemble, flatten
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    flat = flatten(assemble(fixture)[0])
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    paths = []
    try:
        for suffix, content in [('.mjs', DRIVER), ('.json', json.dumps({'root': ROOT.as_posix(), 'flat': flat, 'kit': kit}))]:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix=suffix, prefix='chauffeur_handles_', delete=False) as f:
                paths.append(Path(f.name))
                f.write(content)
        for driver, timeout in [(WIDTH_DRIVER, 60), (DRIVER, 180), (BOOT_DRIVER, 60)]:
            paths[0].write_text(driver, encoding='utf-8')
            result = subprocess.run([shutil.which('node'), str(paths[0]), str(paths[1])], capture_output=True, text=True, timeout=timeout)
            print(result.stdout, end='')
            if result.returncode:
                raise AssertionError(result.stderr)
    finally:
        for path in paths:
            path.unlink(missing_ok=True)


if __name__ == '__main__':
    run()
