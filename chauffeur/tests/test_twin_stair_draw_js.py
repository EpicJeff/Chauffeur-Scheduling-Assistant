"""Task 9: pure shape rules and real draw, shelf and landing gestures."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r'''
const THREE=await import(three);
const {stairShapePath,stairShape,stairTurn,dragStairLanding,stairFlights,stairPathProblem}=await import(file('static/twin/stair_path.js'));
const {createDraw}=await import(file('static/twin/editor/draw.js'));
const {stairShelf}=await import(file('static/twin/editor/stair_shelf.js'));
const {createCards}=await import(file('static/twin/editor/cards.js'));
const {createHandles}=await import(file('static/twin/editor/handles.js'));
const straight={id:'s',level:'L1',from:[0,0],to:[14,0],width:3,rise_to:9,risers:15,style:'closed'};
const b={id:'b',levels:[{id:'L1',elevation:0,ceiling:9},{id:'L2',elevation:9,ceiling:9}],stairs:[],walls:[],rooms:[],joints:[],anchors:[],openings:[],items:[]};
const plan={buildings:[b],site:{}};
const candidate=(s,path)=>({...s,path:path.length>2?path:null,from:path[0],to:path.at(-1)});
const run=s=>stairFlights(s,0).flights.reduce((n,f)=>n+f.length,0);
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-9,`${a} != ${b}`);
await test('shape conversion preserves foot, first direction and flight run',()=>{
 for(const shape of ['L','U'])for(const turn of ['left','right']){
  const path=stairShapePath(straight,shape,turn,0),s=candidate(straight,path);
  assert.equal(stairShape(s),shape);assert.equal(stairTurn(s),turn);
  assert.deepEqual(path[0],[0,0]);near(path[1][1],0);near(run(s),14);
  assert.equal(stairPathProblem(s,0),null);
  const back=stairShapePath(s,'straight',turn,0);assert.deepEqual(back,[[0,0],[14,0]]);
 }
 const path=[[0,0],[10,0],[10,7]],s=candidate(straight,path);
 assert.deepEqual(stairShapePath(s,'L','right',0),[[0,0],[10,0],[10,-7]]);
 const well=candidate(straight,[[0,0],[8,0],[8,6],[0,6]]);
 assert.deepEqual(stairShapePath(well,'U','right',0),[[0,0],[8,0],[8,-6],[0,-6]]);
 const angle=.37,c=Math.cos(angle),t=Math.sin(angle),rot=p=>[3+c*p[0]-t*p[1],2+t*p[0]+c*p[1]];
 const rotated={...straight,from:rot([0,0]),to:rot([14,0])};
 near(run(candidate(rotated,stairShapePath(rotated,'U','left',0))),14);
});
await test('shape conversion refuses a zero first leg before copying or reflecting',()=>{
 const malformed=candidate(straight,[[0,0],[0,0],[0,8]]);
 for(const turn of ['left','right'])assert.equal(stairShapePath(malformed,'L',turn,0),null);
});
await test('landing drag projects onto incoming leg and keeps right angles',()=>{
 const l=[[0,0],[8,0],[8,6]];
 assert.deepEqual(dragStairLanding(l,1,[2,99]),[[0,0],[10,0],[10,6]]);
 assert.deepEqual(dragStairLanding(l,1,[0,99]),l);assert.deepEqual(l,[[0,0],[8,0],[8,6]]);
 const u=[[0,0],[8,0],[8,6],[0,6]],next=dragStairLanding(u,2,[99,2]);
 assert.deepEqual(next,[[0,0],[8,0],[8,8],[0,8]]);
 for(let i=2;i<next.length;i++)near((next[i][0]-next[i-1][0])*(next[i-1][0]-next[i-2][0])+(next[i][1]-next[i-1][1])*(next[i-1][1]-next[i-2][1]),0);
});
const canvas=document.createElement('canvas');document.body.append(canvas);
const controls=new THREE.EventDispatcher();controls.enabled=true;
const camera=new THREE.PerspectiveCamera(50,1440/900,.01,1000);
camera.position.set(8*.3048,28*.3048,-6*.3048);camera.lookAt(new THREE.Vector3(8*.3048,0,-5*.3048));camera.updateMatrixWorld(true);
const view={renderer3:{domElement:canvas},controls,camera,groups:{levels:{}},floorAt:(x,y)=>[x/20,y/20],screenOfFloor:(x,y)=>[x*20,y*20]};
const calls=[],errors=[];window.showGlobalAlert=m=>errors.push(m);
let saveGate=null;
const abort=new AbortController(),settle=()=>new Promise(r=>setTimeout(r,0));
const tools={floor:()=>({building:b,level:b.levels[0],key:'b:L1'}),selection:()=>({}),select(){},setTool(){}};
const draw=createDraw({view,tools,getPlan:()=>plan,canEdit:()=>true,op:async o=>{calls.push(o);await saveGate;},gesture:f=>f(),signal:abort.signal,panel:{message:assert.fail}});
const start=()=>fire(document.getElementById('rail-add-stair'),'click');
const clickAt=async(x,y)=>{draw.pointerDown({pointerId:1,clientX:x*20,clientY:y*20});draw.pointerUp({pointerId:1,clientX:x*20,clientY:y*20},false);await settle();};
const finishDraw=()=>fire(canvas,'dblclick');
const card=document.getElementById('piece-card'),field=label=>card.querySelector(`[aria-label="${label}"]`);
await test('L drawing, perpendicular snap, duplicate double click and disabled draft Shape',async()=>{
 await start();assert.equal(document.getElementById('draw-note').textContent,'Click the foot of the stair on this floor.');
 assert.equal(field('Shape').disabled,true);assert.equal(field('Shape').title,'Click turns while drawing to make an L or U.');
 await clickAt(0,0);assert.equal(document.getElementById('draw-note').textContent,'Click each turn, then double-click the head of the stair.');
 await clickAt(8,0);await clickAt(10,8);await clickAt(10,8);
 assert.equal(calls.length,0);assert.equal(field('Shape').value,'L');await finishDraw();
 assert.equal(calls.length,1);assert.deepEqual(calls[0].path,[[0,0],[8,0],[8,8]]);
 assert.deepEqual(calls[0].from,[0,0]);assert.deepEqual(calls[0].to,[8,8]);
});
await test('two points finish a straight operation on double click or Enter',async()=>{
 for(const enter of [false,true]){
  await start();await clickAt(0,0);await clickAt(14,0);await clickAt(14,0);
  const before=calls.length;if(enter)await fire(document,'keydown',{key:'Enter'});else await finishDraw();
  assert.equal(calls.length,before+1);
  assert.deepEqual(calls.at(-1),{op:'add_stair',building:'b',level:'L1',width:3,to_level:'L2',style:'closed',opening:'headroom',rail:'both',railing:{look:'wood_spindles',left:'auto',right:'auto',guard:true},from:[0,0],to:[14,0]});
 }
});
await test('straight double click tolerates one or two pixels of cursor jitter',async()=>{
 for(const pixels of [1,2]){
  await start();const before=calls.length;
  await clickAt(0,0);await clickAt(14,0);await clickAt(14,pixels/20);await finishDraw();
  assert.equal(calls.length,before+1);
  assert.equal(calls.at(-1).op,'add_stair');assert.ok(!('path' in calls.at(-1)));
  assert.deepEqual(calls.at(-1).from,[0,0]);assert.deepEqual(calls.at(-1).to,[14,0]);
 }
});
await test('off-axis snapped L double click tolerates one or two pixels of cursor jitter',async()=>{
 for(const pixels of [1,2]){
  await start();const before=calls.length;
  await clickAt(0,0);await clickAt(8,0);await clickAt(10,8);await clickAt(10+pixels/20,8);await finishDraw();
  assert.equal(calls.length,before+1);assert.deepEqual(calls.at(-1).path,[[0,0],[8,0],[8,8]]);
 }
});
await test('refused fifth point restores the draft and a valid fifth point saves',async()=>{
 await start();const before=calls.length,path=[[0,0],[6,0],[6,5],[11,5]];
 for(const p of path)await clickAt(...p);
 const outline=document.getElementById('editor-drag-outline'),priorOutline=outline.getAttribute('points'),priorShape=field('Shape').value;
 await clickAt(11,6);
 assert.equal(calls.length,before);assert.match(document.getElementById('draw-note').textContent,/longer than its landings/);
 assert.equal(outline.getAttribute('points'),priorOutline);assert.equal(field('Shape').value,priorShape);
 draw.pointerMove({clientX:11*20,clientY:11*20});
 assert.equal(outline.getAttribute('points').split(' ').length,5,'only four accepted points and a fifth preview');
 await clickAt(11,11);
 assert.equal(calls.length,before+1);assert.deepEqual(calls.at(-1).path,[...path,[11,11]]);
});
await test('refused fifth point still allows Enter, double click or Escape on four points',async()=>{
 for(const finishWith of ['Enter','double click','Escape']){
  await start();const before=calls.length,path=[[0,0],[8,0],[8,6],[0,6]];
  for(const p of path)await clickAt(...p);
  await clickAt(0,5);
  assert.match(document.getElementById('draw-note').textContent,/longer than its landings/);
  if(finishWith==='double click'){await clickAt(0,6);await finishDraw();}
  else await fire(document,'keydown',{key:finishWith});
  assert.equal(calls.length,before+(finishWith==='Escape'?0:1));assert.equal(card.hidden,true);
  if(finishWith!=='Escape')assert.deepEqual(calls.at(-1).path,path);
 }
});
await test('a fifth point waiting to save never previews a sixth leg',async()=>{
 await start();let releaseSave;saveGate=new Promise(resolve=>{releaseSave=resolve;});
 try{
  for(const p of [[0,0],[6,0],[6,5],[11,5],[11,11]])await clickAt(...p);
  draw.pointerMove({clientX:15*20,clientY:11*20});
  assert.equal(document.getElementById('editor-drag-outline').getAttribute('points').split(' ').length,5);
 }finally{releaseSave();saveGate=null;await settle();await settle();}
});
await test('fifth point finishes and invalid drafts stay open with a message',async()=>{
 await start();for(const p of [[0,0],[6,0],[6,5],[11,5],[11,11]])await clickAt(...p);
 assert.equal(calls.at(-1).path.length,5);
 await start();const before=calls.length;await clickAt(0,0);await clickAt(2,0);await finishDraw();
 assert.equal(calls.length,before);assert.match(document.getElementById('draw-note').textContent,/maximum pitch/);
 await clickAt(2,9);await finishDraw();assert.equal(calls.length,before,'invalid first flight remains refused');
 await fire(document,'keydown',{key:'Escape'});assert.equal(card.hidden,true);
});
await test('Shape and Turn each send one compound update; refusals restore values',async()=>{
 b.stairs=[structuredClone(straight)];const sent=[];
 const cards=createCards({getPlan:()=>plan,getLabel:()=> 'Stair',canEdit:()=>true,edit:assert.fail,
  op:async o=>{sent.push(o);Object.assign(b.stairs[0],o);if(o.path){b.stairs[0].from=o.path[0];b.stairs[0].to=o.path.at(-1);}},ask(){},select(){}});
 cards.draw({pieceId:'s',buildingId:'b'});
 field('Shape').value='L';await fire(field('Shape'),'change');await cards.queue(async()=>{});
 assert.deepEqual(sent,[{op:'update_stair',building:'b',id:'s',path:[[0,0],[8.5,0],[8.5,8.5]]}]);
 field('Turn').value='right';await fire(field('Turn'),'change');await cards.queue(async()=>{});
 assert.deepEqual(sent.at(-1).path,[[0,0],[8.5,0],[8.5,-8.5]]);
 field('Shape').value='straight';await fire(field('Shape'),'change');await cards.queue(async()=>{});
 assert.deepEqual(sent.at(-1),{op:'update_stair',building:'b',id:'s',path:null,from:[0,0],to:[14,0]});
 assert.equal(field('Turn').parentElement.hidden,true);
 field('Shape').value='U';await fire(field('Shape'),'change');await cards.queue(async()=>{});
 assert.deepEqual(sent.at(-1),{op:'update_stair',building:'b',id:'s',path:[[0,0],[8.5,0],[8.5,3],[0,3]]});
 const host=document.createElement('div'),path=[[0,0],[5,0],[5,4],[10,4],[10,9]];
 stairShelf(host,candidate(straight,path),b,{canEdit:()=>true,change:assert.fail,report:assert.fail});
 assert.equal(host.querySelector('[aria-label="Shape"]').value,'custom');
 const refused=document.createElement('div');
 stairShelf(refused,{...straight,ceiling:'sloped'},b,{canEdit:()=>true,change:assert.fail,report:e=>errors.push(e.message)});
 const shape=refused.querySelector('[aria-label="Shape"]');shape.value='L';await fire(shape,'change');
 assert.equal(shape.value,'straight');assert.match(errors.pop(),/straight stairs only/);
});
await test('landing handles have landing height, commit one path, reject invalid, endpoints move rigidly',async()=>{
 const path=[[0,0],[8,0],[8,6],[0,6]];b.stairs=[candidate(straight,path)];
 const sent=[],previews=[];
 const handles=createHandles({view,getPlan:()=>plan,getSelection:()=>({kind:'stair',id:'s',building:'b',level:'L1'}),canEdit:()=>true,
  drag:{},onPreview:p=>previews.push(structuredClone(p)),onCommit:async o=>sent.push(o),signal:abort.signal});
 const landings=handles.handles().filter(h=>h.kind==='stair_landing');assert.equal(landings.length,2);
 const top=stairFlights(b.stairs[0],0).landings[0].top;
 for(const [i,h] of landings.entries()){assert.equal(h.index,i+1);assert.deepEqual(h.at,[...path[i+1],top]);}
 const event=at=>{const p=new THREE.Vector3(at[0]*.3048,at[2]*.3048,-at[1]*.3048).project(camera);return {clientX:(p.x+1)*720,clientY:(1-p.y)*450};};
 const at=landings[1].at;assert.ok(handles.begin(event(at)));handles.update(event([at[0]+2,at[1]+1,top]));await handles.finish();
 assert.deepEqual(sent,[{op:'update_stair',building:'b',id:'s',path:[[0,0],[8,0],[8,7],[0,7]]}]);
 assert.ok(previews.some(p=>p.buildings[0].stairs[0].path[2][1]===7));
 const status=document.getElementById('editor-status'),priorStatus='Selected stair';status.textContent=priorStatus;
 assert.ok(handles.begin(event(landings[0].at)));handles.update(event([1,0,top]));
 const refusal=status.textContent;assert.match(refusal,/longer than its landings/);
 await handles.finish();
 assert.equal(status.textContent,priorStatus);assert.equal(sent.length,1);assert.equal(errors.at(-1),refusal);errors.length=0;
 const foot=[0,0,0];assert.ok(handles.begin(event(foot)));handles.update(event([1,1,0]));await handles.finish();
 assert.deepEqual(sent.at(-1),{op:'update_stair',building:'b',id:'s',from:[1,1],to:[1,7]});
 assert.ok(previews.some(p=>JSON.stringify(p.buildings[0].stairs[0].path)===JSON.stringify([[1,1],[9,1],[9,7],[1,7]])));
});
abort.abort();finish();
'''

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code or 0)
