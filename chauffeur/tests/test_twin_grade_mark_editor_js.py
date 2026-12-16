"""Exercise elevation drawing, controls and drag invalidation through the real editor."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_terrain_tools_js import DRIVER as EDITOR

ROOT = Path(__file__).resolve().parents[1]
PREFIX = EDITOR.split('terrain.show();const card=')[0].replace(
    'ops.push(operation);', '''ops.push(operation);
  if(globalThis.refuseMark && operation.op==='update_grade_mark')throw Error('Elevation points must stay inside the lot.');
  if(operation.op==='add_grade_mark')plan.site.grade_marks=[...(plan.site.grade_marks||[]),{id:'mark-'+ops.length,...operation}];
  if(operation.op==='update_grade_mark')plan.site.grade_marks=plan.site.grade_marks.map(m=>m.id===operation.id?{...m,...operation}:m);
  if(operation.op==='delete_grade_mark')plan.site.grade_marks=plan.site.grade_marks.filter(m=>m.id!==operation.id);''')
GRAPHICS_PREFIX = PREFIX.replace(
    "return url.startsWith('file:')",
    """if (url.endsWith('/twin_ground.js')) {
    const loaded=next(url,{...ctx,format:'module'});
    return {...loaded,format:'module',source:String(loaded.source).replace(
      'export function groundAt(plan, x, y) {',
      'export function groundAt(plan, x, y) { globalThis.groundCalls=(globalThis.groundCalls||0)+1;')};
  }
  return url.startsWith('file:')"""
).replace('const terrain=createTerrainTools', '''let graphics;
const addListener=view.controls.addEventListener;
view.controls.addEventListener=function(type,fn){if(type==='change'&&fn.name==='graphics')graphics=fn;return addListener.call(this,type,fn);};
const terrain=createTerrainTools''')
DRIVER = GRAPHICS_PREFIX + r"""
terrain.show();const card=descendants(shell).find(n=>n.id==='terrain-card');
assert.ok(!descendants(card).some(n=>n.textContent==='Elevation points and lines'),'no empty heading in card');
const tick=()=>new Promise(r=>setTimeout(r,0));
const rows=()=>descendants(card).filter(n=>n.dataset.markPoint!==undefined);
const group=()=>descendants(card).find(n=>n.dataset.keepPlace==='mark-points');
const button=(host,text)=>{const b=descendants(host).find(n=>n.tag==='button'&&(n['aria-label']||n.textContent)===text);assert.ok(b,text);return b;};
const click=async(host,text)=>{button(host,text).dispatchEvent(new Event('click'));await tick();};
const change=async(host,title,value)=>{const n=descendants(host).find(n=>n['aria-label']===title);assert.ok(n,title);n.value=String(value);n.dispatchEvent(new Event('change'));await tick();};
const event=(p,height=0)=>{view.camera.updateMatrixWorld(true);const v=new THREE.Vector3(p[0]*.3048,height*.3048,-p[1]*.3048).project(view.camera);return {button:0,pointerId:1,clientX:(v.x+1)*720,clientY:(1-v.y)*450,shiftKey:true};};
const place=async p=>{const e=event(p);assert.ok(terrain.pointerDown(e));terrain.pointerUp(e,false);await tick();};
const {groundAt}=await import(file('static/twin/twin_ground.js'));
// Invalid drawing heights are refused locally before a point or line op.
const heightAlerts=[],oldHeightAlert=window.showGlobalAlert;
window.showGlobalAlert=text=>heightAlerts.push(text);
for(const kind of ['Add elevation point','Draw elevation line']) {
 for(const value of [-50.01,50.01]) {
  terrain.show();await click(card,kind);
  const before=ops.length;
  await change(card,'Height (ft)',value);
  assert.equal(heightAlerts.pop(),'Choose elevation heights from -50 to 50 feet.');
  let e=event([15,25]);assert.equal(terrain.pointerDown(e),false);await tick();
  assert.equal(heightAlerts.pop(),'Choose elevation heights from -50 to 50 feet.');
  assert.equal(ops.length,before,'out-of-range height never sends an op');
 }
 for(const value of [-50,50]) {
  terrain.show();await click(card,kind);await change(card,'Height (ft)',value);
  await place([15,25]);
  if(kind==='Draw elevation line') {
   await place([20,25]);
   // Also check Finish/Enter without a field blur after valid line points.
   const height=descendants(card).find(n=>n['aria-label']==='Height (ft)');
   height.value='51';const before=ops.length;await click(card,'Finish');
   assert.equal(ops.length,before);assert.equal(heightAlerts.pop(),'Choose elevation heights from -50 to 50 feet.');
   await change(card,'Height (ft)',value);await click(card,'Finish');
  }
  assert.ok(ops.at(-1).heights.every(h=>h===value),'inclusive height boundary is accepted');
 }
}
assert.deepEqual(heightAlerts,[]);window.showGlobalAlert=oldHeightAlert;terrain.show();

plan.site.terraces=[{id:'base',polygon:[[1,1],[10,1],[10,10],[1,10]],height:1.26,blend:0}];
await click(card,'Add elevation point');await place([5,5]);
assert.equal(ops.at(-1).op,'add_grade_mark');assert.deepEqual(ops.at(-1).heights,[1.3]);assert.deepEqual(ops.at(-1).blends,[6]);assert.equal(ops.at(-1).require_inside,true);
assert.equal(rows().length,1);assert.ok(rows()[0].open);
terrain.show();await click(card,'Add elevation point');
for(const [title,value] of [['Height (ft)','2.5'],['Blend (ft)','8']]) {
 const input=descendants(card).find(n=>n['aria-label']===title);input.value=value;input.dispatchEvent(new Event('input'));
}
await place([15,15]);assert.deepEqual(ops.at(-1).heights,[2.5]);assert.deepEqual(ops.at(-1).blends,[8]);
terrain.show();await click(card,'Add elevation point');
const blendAlerts=[],previousAlert=window.showGlobalAlert;window.showGlobalAlert=text=>blendAlerts.push(text);
const drawingBlend=()=>descendants(card).find(n=>n['aria-label']==='Blend (ft)');
drawingBlend().value='9';drawingBlend().dispatchEvent(new Event('input'));
drawingBlend().value='0';drawingBlend().dispatchEvent(new Event('input'));
assert.equal(blendAlerts.length,0,'mid-keystroke blend is skipped, not refused');assert.equal(drawingBlend().value,'0','typing is left alone');
drawingBlend().value='0.2';drawingBlend().dispatchEvent(new Event('change'));
assert.equal(blendAlerts.pop(),'Blend is at least 0.5 ft.');assert.equal(Number(drawingBlend().value),9,'invalid blend restores last valid value');
await place([16,15]);assert.deepEqual(ops.at(-1).blends,[9]);
terrain.show();await click(card,'Add elevation point');drawingBlend().value='0.5';drawingBlend().dispatchEvent(new Event('input'));
await place([17,15]);assert.deepEqual(ops.at(-1).blends,[.5]);assert.equal(blendAlerts.length,0);window.showGlobalAlert=previousAlert;
terrain.show();await click(card,'Add elevation point');
descendants(card).find(n=>n['aria-label']==='Height (ft)').value='3.25';
descendants(card).find(n=>n['aria-label']==='Blend (ft)').value='7';
await place([18,15]);assert.deepEqual(ops.at(-1).heights,[3.25]);assert.deepEqual(ops.at(-1).blends,[7],'pointerdown reads live fields even before input/change');
plan.site.grade_marks=[];terrain.show();await click(card,'Draw elevation line');
for(const p of [[15,20],[20,20],[25,20]])await place(p);
const beforeFinish=ops.length;await click(card,'Finish');assert.equal(ops.length,beforeFinish+1);assert.equal(ops.at(-1).points.length,3);assert.equal(ops.at(-1).kind,'line');
const lineId=plan.site.grade_marks.at(-1).id;
await change(rows()[1],'Point 2 Height (ft)',3);assert.deepEqual(ops.at(-1).heights,[0,3,0]);
await change(rows()[1],'Point 2 Blend (ft)',9);assert.deepEqual(ops.at(-1).blends,[6,9,6]);
await click(rows()[1],'Point 2 Up 0.5 ft');assert.deepEqual(ops.at(-1).heights,[0,3.5,0]);
await click(rows()[1],'Point 2 Down 0.5 ft');assert.deepEqual(ops.at(-1).heights,[0,3,0]);
await change(rows()[1],'Point 2 Height (ft)',.0006);await click(rows()[1],'Point 2 Up 0.5 ft');assert.equal(ops.at(-1).heights[1],.501);
await change(rows()[1],'Point 2 Height (ft)',3);
let h=terrain.handles().find(h=>h.mark&&h.id===lineId&&!h.insert&&h.index===1);
let e={button:0,pointerId:4,clientX:h.screen[0],clientY:h.screen[1],shiftKey:true};
assert.ok(terrain.pointerDown(e));terrain.pointerUp(e,false);assert.ok(rows()[1].open);
const old=plan.site.grade_marks,oldMark=old.find(m=>m.id===lineId),beforeDrag=ops.length;
assert.ok(terrain.pointerDown(e));terrain.pointerMove({...e,clientX:e.clientX+100});
assert.notEqual(plan.site.grade_marks,old);assert.notEqual(plan.site.grade_marks.find(m=>m.id===lineId),oldMark);
const moved=plan.site.grade_marks.find(m=>m.id===lineId).points[1];assert.notDeepEqual(moved,oldMark.points[1]);
assert.ok(Math.abs(groundAt(plan,...moved)-3)<.001,'ground reads the replaced mark during drag');
terrain.pointerUp(e,false);await tick();assert.equal(ops.length,beforeDrag+1);assert.deepEqual(Object.keys(ops.at(-1)).sort(),['id','op','points','require_inside']);assert.equal(ops.at(-1).require_inside,true);
const saved=structuredClone(plan.site.grade_marks);
h=terrain.handles().find(h=>h.mark&&h.id===lineId&&!h.insert&&h.index===1);e={button:0,pointerId:4,clientX:h.screen[0],clientY:h.screen[1],shiftKey:true};
assert.ok(terrain.pointerDown(e));terrain.pointerMove({...e,clientX:e.clientX+70});terrain.pointerUp(e,true);
assert.deepEqual(plan.site.grade_marks,saved,'cancel restores ground and points');assert.equal(ops.length,beforeDrag+1);
terrain.choose('grade_marks',lineId);
const alerts=[],realAlert=window.showGlobalAlert;window.showGlobalAlert=text=>alerts.push(text);globalThis.refuseMark=true;
h=terrain.handles().find(h=>h.mark&&h.id===lineId&&!h.insert&&h.index===1);e={button:0,pointerId:4,clientX:h.screen[0],clientY:h.screen[1],shiftKey:true};
assert.ok(terrain.pointerDown(e));terrain.pointerMove({...e,clientX:e.clientX+100});assert.notDeepEqual(plan.site.grade_marks,saved);
terrain.pointerUp(e,false);await tick();assert.deepEqual(plan.site.grade_marks,saved,'refused drag restores the original ground');assert.equal(alerts.pop(),'Elevation points must stay inside the lot.');globalThis.refuseMark=false;
h=terrain.handles().find(h=>h.mark&&h.id===lineId&&h.insert&&h.index===0);e={button:0,pointerId:5,clientX:h.screen[0],clientY:h.screen[1]};
assert.ok(terrain.pointerDown(e));terrain.pointerUp(e,false);await tick();assert.deepEqual(ops.at(-1).heights,[0,1.5,3,0]);assert.deepEqual(ops.at(-1).blends,[6,7.5,9,6]);assert.equal(ops.at(-1).require_inside,true);
for(let count=4;count>=2;count--){
 h=terrain.handles().find(h=>h.mark&&h.id===lineId&&!h.insert&&h.index===0);e={button:0,pointerId:6,clientX:h.screen[0],clientY:h.screen[1],altKey:true};
 const before=ops.length;assert.ok(terrain.pointerDown(e));terrain.pointerUp(e,false);await tick();
 assert.equal(plan.site.grade_marks.find(m=>m.id===lineId).points.length,Math.max(2,count-1));if(count===2){assert.equal(ops.length,before);assert.equal(alerts.pop(),'A line keeps at least two points.');}else assert.equal(ops.at(-1).require_inside,true);
}
h=terrain.handles().find(h=>h.mark&&h.id===lineId&&h.insert);e={button:0,pointerId:7,clientX:h.screen[0],clientY:h.screen[1],altKey:true};
const beforeAltInsert=ops.length;assert.ok(terrain.begin(e,h));terrain.pointerUp(e,false);await tick();
assert.equal(ops.length,beforeAltInsert);assert.deepEqual(alerts,[],'Alt on insert handle is quiet even for two-point line');
const long={id:'long',kind:'line',points:Array.from({length:13},(_,i)=>[12+i,30]),heights:Array(13).fill(1),blends:Array(13).fill(6)};
plan.site.grade_marks=[long];terrain.choose('grade_marks','long');assert.ok(group()&&!group().open);assert.ok(rows().every(r=>r.parentElement===group()));
terrain.choose('grade_marks','long',{point:1});assert.ok(group().open&&rows()[1].open);
group().open=false;group().dispatchEvent(new Event('toggle'));terrain.refresh();assert.ok(!group().open);
writable=false;terrain.refresh();assert.ok(rows().every(r=>descendants(r).filter(n=>['input','button'].includes(n.tag)).every(n=>n.disabled)));writable=true;
terrain.show();await click(card,'Draw elevation line');await place([15,25]);const beforeCancel=ops.length;
const esc=new Event('keydown');Object.assign(esc,{key:'Escape'});document.dispatchEvent(esc);await tick();assert.equal(ops.length,beforeCancel);
plan.site.grade_marks=[{id:'p',kind:'point',points:[[15,15]],heights:[2],blends:[6]},{id:'l',kind:'line',points:[[15,20],[25,20]],heights:[1,3],blends:[6,6]}];terrain.show();
assert.ok(descendants(card).some(n=>n.textContent==='Elevation point \u00b7 +2.0 ft'));
assert.ok(descendants(card).some(n=>n.textContent==='Elevation line \u00b7 +1 to +3 ft'));
assert.ok(descendants(card).some(n=>n.tag==='h3'&&n.textContent==='Elevation points and lines'));
assert.ok(descendants(card).filter(n=>n.dataset.markId).every(n=>n.className==='editor-pad-row'));
// Camera changes re-project both point and insertion handles without sampling
// the terrain. Any mark or pad replacement invalidates the shared ground data.
const originalPads=plan.site.terraces;plan.site.terraces=[];terrain.choose('grade_marks','l');
const projected=terrain.handles().map(h=>h.screen);
globalThis.groundCalls=0;view.camera.position.x+=.1;view.controls.update();
assert.equal(globalThis.groundCalls,0,'camera change reuses mark and midpoint ground');assert.notDeepEqual(terrain.handles().map(h=>h.screen),projected,'camera change re-projects');
plan.site.grade_marks=[...plan.site.grade_marks];globalThis.groundCalls=0;graphics();assert.equal(globalThis.groundCalls,4,'array replacement samples every point and selected midpoint');
plan.site.grade_marks[0]={...plan.site.grade_marks[0],heights:[4]};globalThis.groundCalls=0;graphics();assert.equal(globalThis.groundCalls,4,'record replacement invalidates all influenced marks');
const realHidden=view.isPieceHidden;view.isPieceHidden=piece=>piece.kind==='pad';
plan.site.terraces=[{id:'cache-pad',polygon:[[10,10],[30,10],[30,30],[10,30]],height:5,blend:0}];
globalThis.groundCalls=0;graphics();assert.equal(globalThis.groundCalls,4,'pad array replacement invalidates ground');
const cachedHandle=terrain.handles().find(h=>h.id==='p'),expectedMarkHeight=event([15,15],34/9+.08);
assert.deepEqual(cachedHandle.screen,[expectedMarkHeight.clientX,expectedMarkHeight.clientY],'cached sample follows ordered marks over pad surface');
plan.site.terraces[0]={...plan.site.terraces[0],height:7};globalThis.groundCalls=0;graphics();assert.equal(globalThis.groundCalls,4,'pad record replacement invalidates ground');
assert.deepEqual(terrain.handles().find(h=>h.id==='p').screen,cachedHandle.screen,'mark centre keeps its projected height when the pad changes');
globalThis.groundCalls=0;graphics();assert.equal(globalThis.groundCalls,0,'unchanged pad ground stays cached');
view.isPieceHidden=realHidden;plan.site.terraces=originalPads;
plan.site.grade_marks[0]={...plan.site.grade_marks[0],heights:[2]};terrain.show();
plan.site.terraces=[];terrain.show();assert.ok(!descendants(card).some(n=>n.className==='editor-pad-list'),'no empty pad list');
plan.site.terraces=[{id:'base',polygon:[[1,1],[10,1],[10,10],[1,10]],height:1.26,blend:0}];terrain.choose('terraces','base');
assert.equal(terrain.handles().filter(h=>h.mark).length,3,'marks remain pickable while a pad is chosen');
const pointHandle=terrain.handles().find(h=>h.mark&&h.id==='p');e={button:0,pointerId:9,clientX:pointHandle.screen[0],clientY:pointHandle.screen[1],altKey:true};
assert.ok(terrain.pointerDown(e));assert.equal(alerts.pop(),'Delete removes an elevation point.');window.showGlobalAlert=realAlert;
terrain.show();
const menuHandle=terrain.handles().find(h=>h.mark&&h.id==='l'&&!h.insert&&h.index===1);
e={button:0,pointerId:10,clientX:menuHandle.screen[0],clientY:menuHandle.screen[1]};assert.ok(terrain.pointerDown(e));terrain.pointerUp(e,false);assert.ok(rows()[1].open,'yard handle chooses line and focuses point');
terrain.show();await click(card,'Grade');
const geo=new THREE.BufferGeometry().setAttribute('position',new THREE.Float32BufferAttribute([0,1,0,1,2,0,0,3,1],3));
const mesh=new THREE.Mesh(geo,new THREE.MeshBasicMaterial());mesh.userData.terrain=true;view.groups.site.add(mesh);
view.renderer3.domElement.parentElement.dispatchEvent(new Event('twinyardrebuilt'));
assert.ok(geo.attributes.color&&geo.attributes.color.getX(0)<1,'replacement terrain is retinted');
await click(card,'Grade');terrain.cancel();const color=geo.attributes.color;const beforeRebuild=renders;
view.renderer3.domElement.parentElement.dispatchEvent(new Event('twinyardrebuilt'));
assert.equal(geo.attributes.color,color,'closed tool with Grade off does not allocate a new tint');assert.equal(renders,beforeRebuild,'closed rebuild does not render');terrain.show();
await click(card,'Elevation point \u00b7 +2.0 ft');await click(card,'Delete');assert.equal(plan.site.grade_marks.length,1);
plan.site.grade_marks=Array.from({length:60},(_,i)=>({id:'p'+i,kind:'point',points:[[15,15]],heights:[0],blends:[6]}));terrain.show();
assert.ok(button(card,'Add elevation point').disabled&&button(card,'Draw elevation line').disabled);
assert.ok(descendants(card).some(n=>n.textContent==='A lot can have at most 60 elevation points and lines.'));
writable=false;plan.site.grade_marks=[];terrain.show();assert.ok(button(card,'Add elevation point').disabled&&button(card,'Draw elevation line').disabled);assert.ok(descendants(card).some(n=>n.textContent==='Ground and yard is read-only.'));writable=true;
await click(card,'Draw elevation line');for(const p of [[12,25],[16,25],[20,25]])await place(p);
const key=key=>{const ev=new Event('keydown');Object.assign(ev,{key});document.dispatchEvent(ev);};
key('Backspace');key('Enter');await tick();assert.equal(ops.at(-1).points.length,2,'Backspace and Enter use the drawing driver');
terrain.show();await click(card,'Draw elevation line');for(let i=0;i<51;i++)await place([12+i*.3,28]);
await click(card,'Finish');assert.equal(ops.at(-1).points.length,50,'line drawing is capped at 50 points');
abort.abort();
const dockAbort=new AbortController();plan.site.grade_marks=[];
const dockTerrain=createTerrainTools({view,tools,getPlan:()=>plan,op,canEdit:()=>writable,signal:dockAbort.signal,dock:{properties:{render(){},clear(){}}}});
dockTerrain.show();const yard=document.getElementById('scene-yard');
const markHeading=()=>descendants(yard).filter(n=>n.tag==='h3'&&n.textContent==='Elevation points and lines');
assert.equal(markHeading().length,0,'no empty heading in dock scene-yard');
plan.site.grade_marks=[{id:'dock-mark',kind:'point',points:[[15,15]],heights:[0],blends:[6]}];dockTerrain.refresh();assert.equal(markHeading().length,1);
plan.site.grade_marks=[];dockTerrain.refresh();assert.equal(markHeading().length,0,'dock removes heading after last mark deleted');
dockAbort.abort();view.dispose();console.log('Passed: elevation drawing, full-array edits, handle focus, immutable drag, cached ground, insert/delete, grouping, lists and limits');
"""

# Opt-in CPU/DOM-double measurement of the actual graphics callback. No GPU or
# browser layout timing is implied. Scratch is managed by run_node under TEMP.
BENCHMARK = GRAPHICS_PREFIX + r"""
plan.site.terraces=[];
plan.site.grade_marks=Array.from({length:60},(_,i)=>({id:'bench-'+i,kind:'line',
 points:Array.from({length:50},(_,j)=>[2+j*36/49,2+i*36/59]),heights:Array(50).fill(1),blends:Array(50).fill(6)}));
const createElement=document.createElement;let spans=0;
document.createElement=tag=>{if(tag==='span')spans++;return createElement(tag);};
for(const selected of [false,true]) {
 if(selected)terrain.choose('grade_marks','bench-0');else terrain.show();
 for(const row of ['ground changed','camera change only']) {
  const samples=[];
  for(let i=0;i<25;i++) {
   // Warm a first call on a new plan, then measure its second, camera-only
   // call. Cold rows measure the first call after an immutable ground edit.
   plan.site.grade_marks=[...plan.site.grade_marks];
   if(row==='camera change only')graphics();
   view.camera.position.x+=.0001;view.camera.lookAt(view.controls.target);
   spans=0;globalThis.groundCalls=0;const start=performance.now();graphics();const ms=performance.now()-start;
   if(i>=5)samples.push(ms);
   assert.equal(globalThis.groundCalls,row==='camera change only'?0:3000,'camera-only second call must reuse ground');assert.equal(spans,selected?3050:3000);
  }
  samples.sort((a,b)=>a-b);
  console.log(JSON.stringify({row,marks:60,points_per_mark:50,selected,spans,ground_calls:globalThis.groundCalls,
   samples:samples.length,median_ms:(samples[9]+samples[10])/2,min_ms:samples[0],max_ms:samples.at(-1)}));
 }
}
abort.abort();view.dispose();
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(BENCHMARK if '--benchmark' in sys.argv else DRIVER, {'root': ROOT.as_posix(), 'kit': kit})
    print(output)
    sys.exit(code or 0)
