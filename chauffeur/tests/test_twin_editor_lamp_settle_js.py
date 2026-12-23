"""The editor's own save queue keeps every lamp where a cold bake build signs it.

Plan keys round to 0.001 ft and a light is signed with exact coordinates, so an edit or an answer can look
equal and still move a lamp. Real editor, real queue, real view and yard; the server, the renderer and the
bake controller are doubled.

Run from chauffeur/:  python tests/test_twin_editor_lamp_settle_js.py
"""
from pathlib import Path
import gc
import json
import shutil
import sys

from test_twin_release_patch_js import DRIVER as RELEASE, PREFIX, STUBS, template_ids, DATA_DIR
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]


def between(source, start, end):
    a = source.index(start)
    return source[a:source.index(end, a)]


# The editor boots the way the release test boots it: same stubs, same template ids.
BOOT = between(RELEASE, "assert.ok(input.stubs.includes('CARDS_URL')", 'let shown=before')
assert "['./api.js'," in BOOT
BOOT = BOOT.replace("['./api.js',", "['./scene_search_target.js','../bed_plants.js','./bed_card.js','./slow_frame_guard.js','./view_mode.js','./api.js',")
# Modules the shared stubs do not name yet.
STUBS = '\n'.join([STUBS, *(f'export const {name}=()=>({value});' for name, value in {
    'mountGameView': '{}', 'mountLightPreview': '{refresh(){},dispose(){},onChange(){}}'}.items() if f'const {name}' not in STUBS)])
# The editor's own reason for blocking the Bake button.
assert 'mountTwin=async()=>globalThis.editorView' in STUBS
STUBS = STUBS.replace('mountTwin=async()=>globalThis.editorView',
                      'mountTwin=async(host,options)=>{globalThis.editorBakeBlocked=options.bake.blocked;return globalThis.editorView;}')
# Closing the page disposes the chip first.
assert 'createStatusChip=()=>({update(){}})' in STUBS
STUBS = STUBS.replace('createStatusChip=()=>({update(){}})', 'createStatusChip=()=>({update(){},dispose(){}})')

DRIVER = PREFIX + r"""
try {
setTimeout(()=>{console.error('LAMP SETTLE TIMEOUT');process.exit(1);},280000);
Object.assign(kit,input.houseKit);kit.manifest={'test-lamp':{model:'model.gltf',files:{'model.gltf':true}}};
const notices=[];window.showGlobalAlert=text=>notices.push(text);window.promptConfirm=async()=>true;
globalThis.__THREE_MESH=T.Mesh;globalThis.__THREE_BOX=T.BoxGeometry;globalThis.__THREE_STD=T.MeshStandardMaterial;
const {bakeLights}=await import(file('static/twin/bake/runtime.js'));
const {lampRecordStats}=await import(file('static/twin/lamp_records.js'));
const {buildTwin:coldTwin}=await import(file('static/twin/twin_generator.js'));
const {buildYard}=await import(file('static/twin/twin_yard.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const rect=[[0,0],[12,0],[12,10],[0,10]];
const lamp=(id,host,extra={})=>({id,asset:'test-lamp',object_kind:'lamp',emissive:true,rotation:0,scale:.2,state:'settled',host,...extra});
const base={units:'ft',materials:{},
 site:{lot:[[-40,-40],[40,-40],[40,40],[-40,40]],terraces:[],fence:[{id:'fence:0',type:'panel',height:6,polyline:[[0,-30],[8,-30]]}],
  furniture:[lamp('yard',{piece:{kind:'fence',id:'fence:0',site:true,segment:0},at:[2,.02,3],normal:[0,1,0]},{at:[2,0]})]},
 buildings:[{id:'b',position:[10.3,20.7],rotation:35,base:2.1,levels:[{id:'L1',elevation:0,ceiling:9,outline:rect}],
  walls:rect.map((from,i)=>({id:'w'+i,level:'L1',from,to:rect[(i+1)%4],joints:['j'+i,'j'+(i+1)%4],thickness:.5,height:9,exterior:true,state:'settled'})),
  joints:rect.map((at,i)=>({id:'j'+i,level:'L1',at})),rooms:[{id:'r1',level:'L1',polygon:rect,state:'settled'}],
  openings:[],roof:{sections:[]},anchors:[],
  runs:[{id:'run:0',host:{wall:'w0',side:'left'},at:8,state:'settled',elements:[{type:'base',width_in:36}],style:{door:'shaker',hardware:'bar'}}],
  items:[lamp('cabinet',{piece:{kind:'run',id:'run:0'},at:[-.75,1.9791666666666667,1.5],normal:[0,1,0]},{offset:.1}),
   lamp('wall',{wall:'w0',side:'left',at:3,z:5.5},{offset:.1}),lamp('floor',{floor:'r1',u:.3,v:.7}),lamp('free',undefined,{position:[4,5],level:'L1'})]}]};
const before=applyLocal(base,{op:'batch',ops:[]}).plan;
const signedOf=(root,plan)=>Object.fromEntries(bakeLights({markers:[]},root,plan).filter(l=>l.absolute).map(l=>[l.device,l]));
async function cold(plan){
 plan=structuredClone(plan);
 const twin=coldTwin(plan,kit,'max',{viewing:true}),yard=await buildYard(plan,kit,'max',{viewing:true,skyCover:twin.skyCover});
 twin.groups.site.add(yard.group);await twin.ready;
 try{return signedOf(twin.root,plan);}finally{disposeObject(twin.root);}
}
const ids=input.ids;for(const id of ids){if(!document.getElementById(id)){const n=document.createElement('div');n.id=id;document.body.append(n);}}
// The view keeps its bake plan as it does for the owner. Only the controller is doubled: it holds the plan object it
// was started for, and signs from that. `starts` counts the restarts, `adopted` the plans taken over without one.
let starts=0,adopted=0;
function mountBakeDouble(view){
 const blocked=()=>globalThis.editorBakeBlocked?.()||'';
 let stopped=false,round=view.bakePlan;starts++;
 view.bake={stop(){stopped=true;},active:()=>!stopped&&view.bakePlan===round,refresh:async()=>{},state:()=>({}),blocked:blocked(),
  syncBlocked(){this.blocked=blocked();},
  adopt(next){if(stopped||view.bakePlan!==round)return false;round=view.bakePlan=next;adopted++;return true;}};
}
location.search='?test=1';const shell=new Element(),sceneHost=new Element();shell.className='editor-shell';shell.append(sceneHost);
const v=await mountTwin(sceneHost,{plan:before,kit,tier:'low',bake:{mount:mountBakeDouble}});
v.afterNextRender=async()=>{};globalThis.editorView=v;await idle(v);
""" + BOOT + r"""
let shown=before,round=0,answer=p=>p,gate=null,arrived=0,refuse=false;
const response=body=>({ok:true,status:200,text:async()=>JSON.stringify(body),json:async()=>structuredClone(body)});
const state=()=>({plan:shown,model:shown,rounds:[{id:round}],round,cost:{},build:null});
globalThis.fetch=window.fetch=async(url,init={})=>{
 const path=String(url).split('api/house/')[1]||'';
 if(path.startsWith('editor/state'))return response(state());
 if(path==='editor/session')return response({});
 if(path==='editor/sheets')return response({sources:[],page_roles:[],place:{buildings:[]}});
 if(path==='materials'||path==='editor/library')return response([]);
 if(path==='twin/weather-state')return response({lawn:{grass_type:'cool'}});
 if(path==='twin/kit/modern_farmhouse')return response(kit);
 if(path==='editor/op'){
  const op=JSON.parse(init.body).op;await gate;
  if(refuse){arrived++;const body={detail:'Too far from the surface'};return {ok:false,status:422,text:async()=>JSON.stringify(body),json:async()=>body};}
  shown=answer(structuredClone(applyLocal(shown,op).plan));round++;arrived++;return response({...state(),words:'Saved',summary:'Saved'});
 }
 return {ok:false,status:404,json:async()=>({}),text:async()=>''};
};
const {boot}=await import(file('static/twin/editor/editor.js'));await boot();
assert.ok(window.__editor.ready,'real editor boot: '+notices);
const settles=[],settle=v.settle.bind(v);
// `during` runs once, while the next settle is generating; what it returns runs as that settle gives its answer.
let calls=0,during=null;
v.settle=async(...args)=>{calls++;const work=settle(...args),hook=during;during=null;const end=hook?.(),r=await work;settles.push(r.path);end?.();return r;};
let rebuilds=0;const rebuild=v.rebuild.bind(v);v.rebuild=(...args)=>{rebuilds++;return rebuild(...args);};
async function quiet(){
 for(let i=0,still=0;i<4000&&still<12;i++){await wait(5);still=window.__editor.editRefreshIdle()&&!v.yardSettling?still+1:0;}
 assert.equal(v.yardError,null);
}
// One operation through the editor's queue: the settles it caused, once everything has come to rest.
async function send(op,reply=p=>p){
 answer=reply;const from=settles.length,built=rebuilds,written=lampRecordStats.written;
 await window.__twinEditor.op(op);await quiet();answer=p=>p;
 return {settles:settles.slice(from),rebuilds:rebuilds-built,written:lampRecordStats.written-written};
}
async function agrees(label){
 // What a bake started now would sign, and what the runner signs for the saved house. The bake plan is read as the
 // editor left it: a poll would repair it only a minute later.
 assert.equal(JSON.stringify(v.bakePlan),JSON.stringify(shown),label+': the bake reads the saved house');
 assert.equal(v.bake.active(),true,label+': the bake is running for that plan');
 assert.equal(v.bake.blocked,'',label+': the Bake button is free');
 const want=await cold(shown),have=signedOf(v.scene,v.bakePlan);
 assert.deepEqual(Object.keys(have).sort(),Object.keys(want).sort(),label+': the same lamps');
 for(const id of Object.keys(want))assert.equal(JSON.stringify(have[id]),JSON.stringify(want[id]),label+', '+id);
}
const offset=(id,value)=>({op:'move_hosted',building:'b',id,offset:value});
const only=async(name,fn)=>{
 try{await fn();console.log('  ok   '+name);passed++;}catch(error){failed++;console.log('  FAIL '+name+' '+error.stack);}
};
let passed=0,failed=0;
await quiet();
await only('the opened house signs the cold seats',()=>agrees('opened'));
await only('a cabinet lamp moved by less than the plan keys show is settled once',async()=>{
 const r=await send(offset('cabinet',.1004));
 assert.equal(shown.buildings[0].items[0].offset,.1004);await agrees('0.1 to 0.1004');
 assert.deepEqual(r.settles,['patch']);assert.equal(r.rebuilds,0);
});
await only('an ordinary save with nothing moved settles and rebuilds nothing',async()=>{
 for(const id of ['cabinet','wall']){
  const r=await send(offset(id,shown.buildings[0].items.find(i=>i.id===id).offset));
  assert.deepEqual(r,{settles:[],rebuilds:0,written:0},id);
 }
 // The server stamps who made the change, nothing else.
 const r=await send(offset('wall',.1),p=>{p.buildings[0].items[1].src={person:true};return p;});
 assert.deepEqual(r,{settles:[],rebuilds:0,written:0},'provenance');await agrees('nothing moved');
});
await only('a wall, a floor and a free lamp moved by less than the plan keys show sign the saved plan without a settle',async()=>{
 for(const id of ['wall','floor']){
  const r=await send(offset(id,.1004));assert.deepEqual(r,{settles:id==='wall'?[]:['deform'],rebuilds:0,written:r.written},id);await agrees(id);
 }
 const r=await send(offset('floor',.1002));assert.deepEqual(r.settles,[]);await agrees('floor again');
 // The server's answer rounds a free lamp's place.
 const answered=await send(offset('wall',.1004),p=>{p.buildings[0].items.find(i=>i.id==='free').position=[4.0003,5];return p;});
 assert.deepEqual(answered.settles,[]);await agrees('free');
});
await only('the bake reads an exact edit, an exact answer and a provenance-only answer as soon as they are saved',async()=>{
 await send(offset('wall',.1));await send(offset('floor',.1));await agrees('start');
 for(const [id,value] of [['wall',.1004],['floor',.1002]]){
  const r=await send(offset(id,value));assert.deepEqual([r.settles,r.rebuilds],[[],0],id);await agrees(id);
 }
 const from=[starts,adopted];
 const r=await send(offset('wall',.1004),p=>{p.buildings[0].items[1].src={person:'again'};return p;});
 assert.deepEqual(r,{settles:[],rebuilds:0,written:0},'provenance');await agrees('provenance');
 assert.deepEqual([starts-from[0],adopted-from[1]],[0,1],'who made a change never restarts the bake');
 await send(offset('wall',.1004));assert.deepEqual([starts-from[0],adopted-from[1]],[0,1],'an equal save does nothing');
});
await only('an answer that moves a fence lamp in its last digits is settled once, and its repeat is not',async()=>{
 const deeper=p=>{const f=p.site.furniture[0];f.host.at[1]+=1e-9;f.src={person:true};return p;};
 const first=await send(offset('wall',.1004),deeper);assert.equal(first.settles.length,1,'one correction');assert.equal(first.rebuilds,0);await agrees('fence');
 assert.deepEqual((await send(offset('wall',.1004))).settles,[],'the same answer again');await agrees('fence again');
});
await only('an answer that moves a cabinet lamp in its last digits is settled once',async()=>{
 const deeper=p=>{const i=p.buildings[0].items[0];i.host.at[1]+=1e-9;i.src={person:true};return p;};
 assert.deepEqual((await send(offset('wall',.1004),deeper)).settles,['patch']);await agrees('cabinet answer');
 assert.deepEqual((await send(offset('wall',.1004))).settles,[]);
});
await only('an answer that moves only the cabinet or the fence under a lamp in its last digits is settled once',async()=>{
 const nudge={cabinet:p=>{p.buildings[0].runs[0].elements[0].forward_in=.0004;return p;},
  fence:p=>{p.site.fence[0].polyline[0][1]=p.site.fence[0].polyline[1][1]=-30.0004;return p;}};
 for(const [name,move] of Object.entries(nudge)){
  assert.equal((await send(offset('wall',.1004),move)).settles.length,1,name);await agrees(name);
  assert.deepEqual((await send(offset('wall',.1004))).settles,[],name+' again');
 }
});
await only('an answer during a gesture waits, then settles once',async()=>{
 let dragging=false,open;globalThis.editorTestDragging=()=>dragging;
 for(const move of [p=>{p.buildings[0].items[0].host.at[1]+=1e-9;return p;},p=>{p.site.furniture[0].host.at[1]+=1e-9;return p;}]){
  gate=new Promise(r=>open=r);answer=move;const from=settles.length,seen=arrived;
  const save=window.__twinEditor.op(offset('wall',.1004));await wait(60);
  dragging=true;open();gate=null;await save;await wait(80);assert.equal(arrived,seen+1);
  assert.equal(settles.length,from,'nothing under the pointer');
  dragging=false;answer=p=>p;const up=new Event('pointerup');up.pointerId=7;document.dispatchEvent(up);await sceneOptions.onGestureEnd();
  await quiet();assert.equal(settles.length,from+1,'the gesture end pays once');await agrees('after the gesture');
 }
});
await only('a small correction received during a gesture is accepted when the gesture ends without an edit',async()=>{
 let dragging=false,open;globalThis.editorTestDragging=()=>dragging;
 for(const [x,cancelled] of [[4.0001,false],[4.0002,true]]){
  gate=new Promise(r=>open=r);answer=p=>{p.buildings[0].items.find(i=>i.id==='free').position=[x,5];return p;};
  const from=settles.length,save=window.__twinEditor.op(offset('wall',.1004));await wait(60);
  dragging=true;const start=v.plan;
  if(cancelled){const moved=structuredClone(start);moved.buildings[0].items.find(i=>i.id==='wall').host.at=5;v.rebuildLevel('b','L1',moved,{items:['wall']});}
  open();gate=null;await save;await wait(80);
  assert.equal(settles.length,from,'nothing under the pointer');
  if(cancelled)v.rebuildLevel('b','L1',start,{items:['wall']});
  dragging=false;answer=p=>p;const up=new Event('pointerup');up.pointerId=7;document.dispatchEvent(up);await sceneOptions.onGestureEnd();
  await quiet();assert.equal(shown.buildings[0].items.find(i=>i.id==='free').position[0],x);
  assert.equal(JSON.stringify(v.plan),JSON.stringify(shown),x+': the drawn plan is the saved one');await agrees('free lamp at '+x);
  assert.equal(settles.length,from,x+': nothing to settle');
 }
});
// A save answered under a gesture that ends without an edit. `drag` is what the pointer does to the drawn plan.
async function answeredUnder(reply,{drag=()=>{},end}){
 let dragging=false,open;globalThis.editorTestDragging=()=>dragging;
 gate=new Promise(r=>open=r);answer=reply;const from=settles.length,built=rebuilds,save=window.__twinEditor.op(offset('wall',.1004));await wait(60);
 dragging=true;drag();open();gate=null;await save;await wait(80);answer=p=>p;
 try{assert.deepEqual(settles.slice(from),[],'nothing under the pointer');await end(()=>{dragging=false;});}finally{dragging=false;}
 await quiet();return {settles:settles.slice(from),rebuilds:rebuilds-built};
}
const dragWall=()=>{const moved=structuredClone(v.plan);moved.buildings[0].items.find(i=>i.id==='wall').host.at=5;v.rebuildLevel('b','L1',moved,{items:['wall']});};
// gizmo3d.js finish(): the pointer is let go first, then the plan of the queue is drawn again for the dragged piece.
const gizmoCancel=async free=>{free();v.rebuildLevel('b','L1',sceneOptions.getPlan(),{items:['wall']});await sceneOptions.onGestureEnd();};
const fromDocument=type=>async free=>{free();const e=new Event(type);e.pointerId=9;e.key='Escape';document.dispatchEvent(e);await wait(20);};
const freeAt=x=>p=>{p.buildings[0].items.find(i=>i.id==='free').position=[x,5];return p;};
// A local edit drops an offset of 0, so an answer must not send one.
const cabinetBy=inches=>p=>{const e=p.buildings[0].runs[0].elements[0];if(inches)e.forward_in=inches;else delete e.forward_in;return p;};
await only('a gizmo drag cancelled onto the corrected plan leaves the view, the bake and the button on it',async()=>{
 for(const x of [4.0003,4.0002]){
  const r=await answeredUnder(freeAt(x),{drag:dragWall,end:gizmoCancel});
  assert.equal(shown.buildings[0].items.find(i=>i.id==='free').position[0],x);await agrees('free lamp at '+x);
  assert.deepEqual(r,{settles:[],rebuilds:0},'nothing to settle');
 }
});
await only('a gizmo drag cancelled onto a plan that moved the cabinet under another lamp settles that lamp once',async()=>{
 const r=await answeredUnder(cabinetBy(.0002),{drag:dragWall,end:gizmoCancel});await agrees('cabinet');
 assert.deepEqual(r,{settles:['patch'],rebuilds:0});
 assert.deepEqual((await send(offset('wall',.1004))).settles,[],'and not again');
});
await only('a cabinet that really moved under a cancelled gizmo drag is drawn where it is saved',async()=>{
 const reach=root=>{
  let low=Infinity,high=-Infinity;const p=new T.Vector3();root.updateMatrixWorld(true);
  root.traverse(o=>{
   if(!o.isMesh)return;const at=o.geometry.attributes.position,index=o.geometry.index;
   for(const s of o.userData.snapRanges||[{...o.userData,start:0,count:index?.count??at.count}])if(s.pieceId==='run:0')
    for(let i=s.start;i<s.start+s.count;i++){p.fromBufferAttribute(at,index&&!o.userData.snapRanges?index.getX(i):i).applyMatrix4(o.matrixWorld);low=Math.min(low,p.x+p.z);high=Math.max(high,p.x+p.z);}
  });return [low,high];};
 for(const inches of [3,0]){
  await answeredUnder(cabinetBy(inches),{drag:dragWall,end:gizmoCancel});await agrees('cabinet by '+inches);
  const twin=coldTwin(structuredClone(shown),kit,'low',{viewing:false});await twin.ready;
  try{const want=reach(twin.root),have=reach(v.scene);assert.ok(Number.isFinite(want[0]));want.forEach((n,i)=>assert.ok(Math.abs(n-have[i])<1e-3,`${inches} in: ${have} not ${want}`));}
  finally{disposeObject(twin.root);}
 }
});
await only('a library row let go off the canvas, or cancelled, pays from the document events alone',async()=>{
 for(const [type,x] of [['pointerup',4.0001],['pointercancel',4.0002],['keyup',4.0003]]){
  const r=await answeredUnder(freeAt(x),{end:fromDocument(type)});await agrees(type);assert.deepEqual(r,{settles:[],rebuilds:0},type);
 }
 const r=await answeredUnder(cabinetBy(.0004),{end:fromDocument('pointerup')});await agrees('cabinet');assert.equal(r.settles.length,1,'one settle');
 const who=await answeredUnder(p=>{p.buildings[0].items[1].src={person:'under a drag'};return p;},{end:fromDocument('pointerup')});
 await agrees('provenance');assert.deepEqual(who,{settles:[],rebuilds:0},'who made a change generates nothing');
});
// A refusal answered at once lands while the local patch is still building: the plan it restores is the one last drawn.
await only('a refusal that lands before the local patch is drawn leaves the view, the bake and the button on the saved house',async()=>{
 const warn=window.showGlobalAlert,keep=shown.buildings[0].items[0].offset,saved=JSON.stringify(shown);
 // The last value moves the lamp by less than the plan keys show.
 for(const value of [100001,.4,keep+.0004]){
  const from=settles.length;let drawn=-1;window.showGlobalAlert=()=>{drawn=settles.length-from;};refuse=true;
  try{await assert.rejects(window.__twinEditor.op(offset('cabinet',value)),/Too far/);await quiet();}
  finally{refuse=false;window.showGlobalAlert=warn;}
  assert.equal(drawn,0,value+': the refusal came first');assert.equal(JSON.stringify(shown),saved,'the server kept its house');
  assert.equal(JSON.stringify(v.plan),saved,value+': the drawn plan is the saved one');await agrees('refused '+value);
  assert.deepEqual(settles.slice(from),['patch','patch'],value+': drawn once and taken back once');
 }
 assert.deepEqual((await send(offset('wall',.1004))).settles,[],'an ordinary save still settles nothing');
});
const lampBy=value=>p=>{p.buildings[0].items[0].offset=value;return p;};
await only('a correction that gave way to a gesture is tried again when the gesture ended while it was generating',async()=>{
 let dragging=false;globalThis.editorTestDragging=()=>dragging;
 during=()=>{dragging=true;return ()=>{dragging=false;};};
 const r=await send(offset('wall',.1004),lampBy(.3));
 assert.deepEqual(r.settles,['superseded','patch']);await agrees('tried again');
});
await only('closing the page during a correction ends the scene work, also what was queued behind it',async()=>{
 let closed=-1,begun=0;
 during=()=>{
  window.__twinEditor.op(offset('cabinet',.2)).catch(()=>{});
  window.dispatchEvent(new Event('pagehide'));closed=calls;begun=starts;
 };
 answer=lampBy(.5);window.__twinEditor.op(offset('wall',.1004)).catch(()=>{});
 for(let i=0;i<400&&closed<0;i++)await wait(5);
 assert.ok(closed>0,'the page closed during the correction');
 const over=()=>settles.filter(p=>p==='superseded').length;
 for(let i=0;i<400&&over()<2;i++)await wait(5);
 assert.equal(settles.at(-1),'superseded','the disposed view gave up');
 for(let i=0;i<40;i++)await wait(5);
 assert.equal(calls,closed,'no settle starts after the page closed');assert.equal(starts,begun,'and no bake');
});
assert.deepEqual(escaped,[],'no asynchronous errors');assert.deepEqual(domErrors,[]);assert.deepEqual(notices,[]);
console.log(`${passed}/${passed+failed} passed`);
process.exit(failed?1:0);
}catch(error){console.error(error);process.exit(1);}
"""

# The same editor before the first house is saved: there is no plan to draw, and every edit is refused.
EMPTY = DRIVER[:DRIVER.index("await quiet();\nawait only('the opened house")]
for old, new in (('{plan:before,kit,', "{plan:{schema:'chauffeur.twin.plan/2',units:'ft',buildings:[],site:{},materials:{}},kit,"), ('let shown=before,', 'let shown=null,'),
                 ('Too far from the surface', 'Build a house before editing it.'), ('status:422', 'status:400')):
    assert EMPTY.count(old) == 1, old
    EMPTY = EMPTY.replace(old, new)
EMPTY += r"""
await quiet();
await only('an edit refused before the first house is saved gives the server\'s reason once and settles nothing',async()=>{
 refuse=true;let error=null;
 try{await window.__twinEditor.op({op:'add_effect_fixture',kind:'fire',id:'fx',at:[1,2]});}catch(e){error=e;}
 await quiet();
 assert.equal(error?.refused,true,'the refusal reaches the caller: '+error?.stack);
 assert.equal(calls,0,'nothing to settle');
 assert.equal(notices.length,1,'one notice: '+notices);assert.match(notices[0],/Build a house before editing it/);
 assert.match(document.getElementById('editor-status').textContent,/Build a house before editing it/);
});
assert.deepEqual(escaped,[],'no asynchronous errors');assert.deepEqual(domErrors,[]);
console.log(`${passed}/${passed+failed} passed without a house`);
process.exit(failed?1:0);
}catch(error){console.error(error);process.exit(1);}
"""


if __name__ == '__main__':
    try:
        kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
        failed = False
        for driver in (EMPTY, DRIVER):
            code, output = run_node(driver, {'root': ROOT.as_posix(), 'houseKit': kit, 'ids': template_ids(), 'stubs': STUBS}, timeout=300)
            print(output, flush=True)
            failed |= code != 0
        sys.exit(failed)
    finally:
        from services import storage
        storage.db.close()
        gc.collect()
        shutil.rmtree(DATA_DIR)
