"""Exercise elevation drawing, controls and drag invalidation through the real editor."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_terrain_tools_js import DRIVER as EDITOR

ROOT = Path(__file__).resolve().parents[1]
PREFIX = EDITOR.split('terrain.show();const card=')[0].replace(
    'ops.push(operation);', '''ops.push(operation);
  if(operation.op==='add_grade_mark')plan.site.grade_marks=[...(plan.site.grade_marks||[]),{id:'mark-'+ops.length,...operation}];
  if(operation.op==='update_grade_mark')plan.site.grade_marks=plan.site.grade_marks.map(m=>m.id===operation.id?{...m,...operation}:m);
  if(operation.op==='delete_grade_mark')plan.site.grade_marks=plan.site.grade_marks.filter(m=>m.id!==operation.id);''')
DRIVER = PREFIX + r"""
terrain.show();const card=descendants(shell).find(n=>n.id==='terrain-card');
const tick=()=>new Promise(r=>setTimeout(r,0));
const rows=()=>descendants(card).filter(n=>n.dataset.markPoint!==undefined);
const group=()=>descendants(card).find(n=>n.dataset.keepPlace==='mark-points');
const button=(host,text)=>{const b=descendants(host).find(n=>n.tag==='button'&&(n['aria-label']||n.textContent)===text);assert.ok(b,text);return b;};
const click=async(host,text)=>{button(host,text).dispatchEvent(new Event('click'));await tick();};
const change=async(host,title,value)=>{const n=descendants(host).find(n=>n['aria-label']===title);assert.ok(n,title);n.value=String(value);n.dispatchEvent(new Event('change'));await tick();};
const event=(p,height=0)=>{view.camera.updateMatrixWorld(true);const v=new THREE.Vector3(p[0]*.3048,height*.3048,-p[1]*.3048).project(view.camera);return {button:0,pointerId:1,clientX:(v.x+1)*720,clientY:(1-v.y)*450,shiftKey:true};};
const place=async p=>{const e=event(p);assert.ok(terrain.pointerDown(e));terrain.pointerUp(e,false);await tick();};
const {groundAt}=await import(file('static/twin/twin_ground.js'));
plan.site.terraces=[{id:'base',polygon:[[1,1],[10,1],[10,10],[1,10]],height:1.26,blend:0}];
await click(card,'Add elevation point');await place([5,5]);
assert.equal(ops.at(-1).op,'add_grade_mark');assert.deepEqual(ops.at(-1).heights,[1.3]);assert.deepEqual(ops.at(-1).blends,[6]);assert.equal(ops.at(-1).require_inside,true);
assert.equal(rows().length,1);assert.ok(rows()[0].open);
terrain.show();await click(card,'Add elevation point');await change(card,'Height (ft)',2.5);await change(card,'Blend (ft)',8);await place([15,15]);assert.deepEqual(ops.at(-1).heights,[2.5]);assert.deepEqual(ops.at(-1).blends,[8]);
plan.site.grade_marks=[];terrain.show();await click(card,'Draw elevation line');
for(const p of [[15,20],[20,20],[25,20]])await place(p);
const beforeFinish=ops.length;await click(card,'Finish');assert.equal(ops.length,beforeFinish+1);assert.equal(ops.at(-1).points.length,3);assert.equal(ops.at(-1).kind,'line');
const lineId=plan.site.grade_marks.at(-1).id;
await change(rows()[1],'Point 2 Height (ft)',3);assert.deepEqual(ops.at(-1).heights,[0,3,0]);
await change(rows()[1],'Point 2 Blend (ft)',9);assert.deepEqual(ops.at(-1).blends,[6,9,6]);
await click(rows()[1],'Point 2 Up 0.5 ft');assert.deepEqual(ops.at(-1).heights,[0,3.5,0]);
await click(rows()[1],'Point 2 Down 0.5 ft');assert.deepEqual(ops.at(-1).heights,[0,3,0]);
let h=terrain.handles().find(h=>h.mark&&h.id===lineId&&!h.insert&&h.index===1);
let e={button:0,pointerId:4,clientX:h.screen[0],clientY:h.screen[1],shiftKey:true};
assert.ok(terrain.pointerDown(e));terrain.pointerUp(e,false);assert.ok(rows()[1].open);
const old=plan.site.grade_marks,oldMark=old.find(m=>m.id===lineId),beforeDrag=ops.length;
assert.ok(terrain.pointerDown(e));terrain.pointerMove({...e,clientX:e.clientX+100});
assert.notEqual(plan.site.grade_marks,old);assert.notEqual(plan.site.grade_marks.find(m=>m.id===lineId),oldMark);
const moved=plan.site.grade_marks.find(m=>m.id===lineId).points[1];assert.notDeepEqual(moved,oldMark.points[1]);
assert.ok(Math.abs(groundAt(plan,...moved)-3)<.001,'ground reads the replaced mark during drag');
terrain.pointerUp(e,false);await tick();assert.equal(ops.length,beforeDrag+1);assert.deepEqual(Object.keys(ops.at(-1)).sort(),['id','op','points']);
const saved=structuredClone(plan.site.grade_marks);
h=terrain.handles().find(h=>h.mark&&h.id===lineId&&!h.insert&&h.index===1);e={button:0,pointerId:4,clientX:h.screen[0],clientY:h.screen[1],shiftKey:true};
assert.ok(terrain.pointerDown(e));terrain.pointerMove({...e,clientX:e.clientX+70});terrain.pointerUp(e,true);
assert.deepEqual(plan.site.grade_marks,saved,'cancel restores ground and points');assert.equal(ops.length,beforeDrag+1);
terrain.choose('grade_marks',lineId);
h=terrain.handles().find(h=>h.mark&&h.id===lineId&&h.insert&&h.index===0);e={button:0,pointerId:5,clientX:h.screen[0],clientY:h.screen[1]};
assert.ok(terrain.pointerDown(e));terrain.pointerUp(e,false);await tick();assert.deepEqual(ops.at(-1).heights,[0,1.5,3,0]);assert.deepEqual(ops.at(-1).blends,[6,7.5,9,6]);
for(let count=4;count>=2;count--){
 h=terrain.handles().find(h=>h.mark&&h.id===lineId&&!h.insert&&h.index===0);e={button:0,pointerId:6,clientX:h.screen[0],clientY:h.screen[1],altKey:true};
 const before=ops.length;assert.ok(terrain.pointerDown(e));terrain.pointerUp(e,false);await tick();
 assert.equal(plan.site.grade_marks.find(m=>m.id===lineId).points.length,Math.max(2,count-1));if(count===2)assert.equal(ops.length,before);
}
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
const menuHandle=terrain.handles().find(h=>h.mark&&h.id==='l'&&!h.insert&&h.index===1);
e={button:0,pointerId:10,clientX:menuHandle.screen[0],clientY:menuHandle.screen[1]};assert.ok(terrain.pointerDown(e));terrain.pointerUp(e,false);assert.ok(rows()[1].open,'yard handle chooses line and focuses point');
terrain.show();await click(card,'Grade');
const geo=new THREE.BufferGeometry().setAttribute('position',new THREE.Float32BufferAttribute([0,1,0,1,2,0,0,3,1],3));
const mesh=new THREE.Mesh(geo,new THREE.MeshBasicMaterial());mesh.userData.terrain=true;view.groups.site.add(mesh);
view.renderer3.domElement.parentElement.dispatchEvent(new Event('twinyardrebuilt'));
assert.ok(geo.attributes.color&&geo.attributes.color.getX(0)<1,'replacement terrain is retinted');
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
abort.abort();view.dispose();console.log('Passed: elevation drawing, full-array edits, handle focus, immutable drag, insert/delete, grouping, list and limits');
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': kit})
    print(output)
    sys.exit(code or 0)
