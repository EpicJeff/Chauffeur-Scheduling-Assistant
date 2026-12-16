"""Real click/double-click add tool, shared card, and endpoint handle gestures in Node."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const THREE=await import(three);
const {createDraw}=await import(file('static/twin/editor/draw.js'));
const {createCards}=await import(file('static/twin/editor/cards.js'));
const {createHandles}=await import(file('static/twin/editor/handles.js'));
const errors=[],calls=[];window.showGlobalAlert=message=>errors.push(message);
const b={id:'b',position:[0,0],rotation:0,base:0,
 levels:[{id:'L1',elevation:0,ceiling:9},{id:'L2',elevation:9,ceiling:9},{id:'L3',elevation:10,ceiling:9}],
 rooms:[],walls:[],joints:[],openings:[],anchors:[],items:[],stairs:[]};
for(const l of b.levels)l.outline=[[-10,-10],[30,-10],[30,30],[-10,30]];
const plan={buildings:[b],site:{}};let writable=true,selected={kind:'stair',id:'s',building:'b',level:'L1'};
const canvas=document.createElement('canvas');document.body.append(canvas);
const camera=new THREE.PerspectiveCamera(50,1440/900,.01,1000);
camera.position.set(8*.3048,28*.3048,-6*.3048);camera.lookAt(new THREE.Vector3(8*.3048,0,-5*.3048));camera.updateMatrixWorld(true);
const controls=new THREE.EventDispatcher();controls.enabled=true;
const view={renderer3:{domElement:canvas},controls,camera,groups:{levels:{}},
 floorAt:(x,y)=>[x/20,y/20],screenOfFloor:(x,y)=>[x*20,y*20]};
const op=async operation=>{
 calls.push(operation);
 if(operation.op==='add_stair')b.stairs.push({...operation,id:'s',rise_to:9,risers:15});
 else Object.assign(b.stairs[0],operation);
};
const tools={floor:()=>({building:b,level:b.levels[0],key:'b:L1'}),selection:()=>({}),setTool(){},select(){}};
const abort=new AbortController();
const draw=createDraw({view,tools,getPlan:()=>plan,canEdit:()=>writable,op,gesture:f=>f(),signal:abort.signal,panel:{message:assert.fail}});
const settle=()=>new Promise(resolve=>setTimeout(resolve,0));
const clickPoint=async(x,y)=>{draw.pointerDown({pointerId:1,clientX:x*20,clientY:y*20});draw.pointerUp({pointerId:1,clientX:x*20,clientY:y*20},false);await settle();};
const card=document.getElementById('piece-card');
const field=title=>card.querySelector(`[aria-label="${title}"]`);
const cards=createCards({getPlan:()=>plan,getLabel:()=> 'Stair',canEdit:()=>writable,edit:assert.fail,op,ask(){},select(){}});
await fire(document.getElementById('rail-add-stair'),'click');await settle();
cards.draw(null);assert.equal(card.hidden,false,'selection polling preserves the Add stair card');
assert.equal(field('Shape').disabled,true,'selection polling keeps draft Shape informative');
assert.equal(card.hidden,false);assert.equal(field('Railing').value,'wood_spindles');
assert.equal(field('Left side').value,'auto');assert.equal(field('Right side').value,'auto');assert.equal(field('Guard upstairs').value,'true');
assert.deepEqual(field('Railing').querySelectorAll('option').map(o=>[o.value,o.textContent]),[['posts','Simple posts'],['wood_spindles','Wood spindles'],['metal_spindles','Metal spindles'],['knee_wall','Knee wall']]);
assert.equal(field('Left side').getAttribute('title'),'Left is your left hand walking up the stairs.');
// Draft callers must keep the entire object, including changes made before drawing.
field('Railing').value='metal_spindles';await fire(field('Railing'),'change');await settle();
field('Guard upstairs').value='false';await fire(field('Guard upstairs'),'change');await settle();
assert.equal(field('Style').value,'closed','new stair draft defaults to closed');
assert.equal(field('Opening above').value,'headroom');
assert.deepEqual(field('Opening above').querySelectorAll('option').map(o=>[o.value,o.textContent]),[['headroom','Head clearance'],['full','Full length']]);
assert.deepEqual(field('Style').querySelectorAll('option').map(o=>[o.value,o.textContent]),[['closed','Closed'],['solid','Solid'],['open','Open']]);
assert.equal(field('Ceiling').value,'flat');
field('Style').value='open';await fire(field('Style'),'change');await settle();
field('Ceiling').value='sloped';await fire(field('Ceiling'),'change');await settle();
await clickPoint(2,4);assert.equal(calls.length,0);
await clickPoint(14,4);assert.equal(calls.length,0);
await fire(canvas,'dblclick');assert.equal(calls.length,1);
assert.deepEqual(calls[0],{op:'add_stair',building:'b',level:'L1',width:3,to_level:'L2',style:'open',opening:'headroom',ceiling:'sloped',rail:'both',railing:{look:'metal_spindles',left:'auto',right:'auto',guard:false},from:[2,4],to:[14,4]});
cards.draw({pieceId:'s',buildingId:'b'});
assert.ok(card.querySelector('[aria-label="Head clearance"]').textContent.includes('ft'));
assert.ok(card.querySelector('[aria-label="Head clearance"]').classList.contains('editor-warning'),'low clearance warning');
for(const [title,value,key] of [['Width (ft)','4','width'],['To level','L3','to_level'],['Style','closed','style'],['Style','solid','style'],['Ceiling','sloped','ceiling'],['Ceiling','flat','ceiling']]){
 const before=calls.length;field(title).value=value;await fire(field(title),'change');await settle();await cards.queue(async()=>{});
 assert.equal(calls.length,before+1);assert.deepEqual(calls.at(-1),{op:'update_stair',building:'b',id:'s',[key]:key==='width'?4:value});
}
for(const [title,value,key] of [['Left side','wall','left'],['Right side','none','right'],['Railing','wood_spindles','look'],['Guard upstairs','true','guard']]){
 const expected={...b.stairs[0].railing,[key]:key==='guard'?true:value};
 field(title).value=value;await fire(field(title),'change');await settle();await cards.queue(async()=>{});
 assert.deepEqual(calls.at(-1),{op:'update_stair',building:'b',id:'s',railing:expected});
}
const {stairShelf}=await import(file('static/twin/editor/stair_shelf.js'));
for(const rail of ['none','left','right','both']){
 const host=document.createElement('div'),sent=[],legacy={...b.stairs[0],rail};delete legacy.railing;
 stairShelf(host,legacy,b,{canEdit:()=>true,report:assert.fail,change:(...args)=>sent.push(args)});
 const field=title=>host.querySelector(`[aria-label="${title}"]`);
 assert.equal(field('Railing').value,'posts');assert.equal(field('Guard upstairs').value,'false');
 assert.equal(field('Left side').value,['left','both'].includes(rail)?'open':'none');
 assert.equal(field('Right side').value,['right','both'].includes(rail)?'open':'none');
 field('Railing').value='knee_wall';await fire(field('Railing'),'change');await settle();
 assert.deepEqual(sent,[['railing',{look:'knee_wall',left:['left','both'].includes(rail)?'open':'none',right:['right','both'].includes(rail)?'open':'none',guard:false}]]);
}
for(const [to,expected] of [[[14,5.5],'Auto: wall'],[[8,5.5],'Auto: wall, then open'],[[2,12],'Auto: open']]){
 const host=document.createElement('div');
 stairShelf(host,{...b.stairs[0],railing:{left:'auto',right:'none'}},{...b,walls:[{id:'side',level:'L1',from:[2,5.5],to,thickness:.5,height:30}]},{canEdit:()=>true,report:assert.fail,change(){}});
 assert.equal(host.querySelector('[aria-label="Left side"] option').textContent,expected);
}
// Slow selection-card operations must not discard a second field edit.
{
 const host=document.createElement('div');
 stairShelf(host,{...b.stairs[0],risers:1,railing:{left:'auto',right:'auto'}},b,{canEdit:()=>true,report:assert.fail,change(){}});
 assert.equal(host.querySelector('[aria-label="Left side"] option').textContent,'Auto');
}
{
 const saved={walls:b.walls,openings:b.openings,railing:b.stairs[0].railing};
 b.stairs[0].railing={left:'auto',right:'none',guard:false};
 cards.draw({pieceId:'s',buildingId:'b'});
 assert.equal(field('Left side').querySelector('option').textContent,'Auto: open');
 b.walls=[{id:'label-wall',level:'L1',from:[2,5.5],to:[14,5.5],thickness:.5,height:30}];
 cards.draw({pieceId:'s',buildingId:'b'});
 assert.equal(field('Left side').querySelector('option').textContent,'Auto: wall','wall-only edit refreshes selected card');
 b.openings=[{id:'label-door',wall:'label-wall',at:6,width:3,sill:0,head:20}];
 cards.draw({pieceId:'s',buildingId:'b'});
 assert.equal(field('Left side').querySelector('option').textContent,'Auto: wall, then open, then wall','opening-only edit preserves ordered stretches');
 b.walls=saved.walls;b.openings=saved.openings;b.stairs[0].railing=saved.railing;
 cards.draw({pieceId:'s',buildingId:'b'});
}
{
 const host=document.createElement('div'),sent=[];let release;
 stairShelf(host,{...b.stairs[0],railing:{look:'posts',left:'none',right:'none',guard:false}},b,
  {canEdit:()=>true,report:assert.fail,change:(_field,value)=>{sent.push(value);return new Promise(r=>{release=r;});}});
 const look=host.querySelector('[aria-label="Railing"]'),guard=host.querySelector('[aria-label="Guard upstairs"]');
 look.value='wood_spindles';await fire(look,'change');await settle();const firstRelease=release;
 guard.value='true';await fire(guard,'change');await settle();
 assert.deepEqual(sent.at(-1),{look:'wood_spindles',left:'none',right:'none',guard:true});firstRelease();release();await settle();
}
field('Width (ft)').value='1';await fire(field('Width (ft)'),'change');await settle();
assert.ok(errors.pop().includes('2 to 8'));
// Camera rays hit the real start and upper endpoint, on their own horizontal planes.
const handles=createHandles({view,getPlan:()=>plan,getSelection:()=>selected,canEdit:()=>writable,
 drag:{lastDragFrameMs:null},onCommit:op,signal:abort.signal});
const event=at=>{const p=new THREE.Vector3(at[0]*.3048,at[2]*.3048,-at[1]*.3048).project(camera);
 return {clientX:(p.x+1)*720,clientY:(1-p.y)*450};};
assert.equal(handles.handles().length,2);
for(const [end,z] of [['to',9],['from',0]]){
 const start=[...b.stairs[0][end],z],destination=[start[0]+1,start[1]+1,z],before=calls.length;
 assert.ok(handles.begin(event(start)));handles.update(event(destination));handles.update(event(destination));
 assert.equal(calls.length,before);await handles.finish();assert.equal(calls.length,before+1);
 assert.deepEqual(calls.at(-1),{op:'update_stair',building:'b',id:'s',[end]:destination.slice(0,2)});
}
let before=calls.length;
assert.ok(handles.begin(event([...b.stairs[0].from,0])));await handles.finish();assert.equal(calls.length,before,'click without move is no op');
assert.ok(handles.begin(event([...b.stairs[0].to,9])));handles.update(event([19,6,9]));await handles.finish(true);assert.equal(calls.length,before,'cancel is no op');
writable=false;cards.draw();assert.equal(handles.handles().length,0);
assert.equal(handles.begin(event([...b.stairs[0].to,9])),false);
assert.ok(card.querySelectorAll('input, select').every(n=>n.disabled));
field('Style').value='open';await fire(field('Style'),'change');await settle();await cards.queue(async()=>{});assert.equal(calls.length,before);
await fire(document.getElementById('rail-add-stair'),'click');await settle();assert.equal(draw.pointerDown({clientX:20,clientY:20,pointerId:1}),false);
assert.deepEqual(errors,[]);
const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
const styleRow=selectionFields(plan,[{kind:'stair',id:'s',building:'b'}]).find(r=>r.key==='style');
assert.deepEqual(styleRow.choices.map(c=>c.value),['closed','solid','open']);
assert.deepEqual(styleRow.operations(styleRow.parse('closed')),[{op:'update_stair',building:'b',id:'s',style:'closed'}]);
const {stairProblem}=await import(file('static/twin/editor/local_ops.js'));
const valid={...b.stairs[0],from:[2,4],to:[14,4],rise_to:9};
for(const railing of [{},{look:'posts'},{look:'wood_spindles',left:'wall',right:'none',guard:false},{look:'metal_spindles'},{look:'knee_wall'},null])
 assert.equal(stairProblem(b,{...valid,railing}),null);
for(const railing of [false,true,0,'',[],'posts',{look:'glass'},{left:'both'},{right:null},{guard:1},{guard:'true'},{extra:'wall'},{look:[]},{left:{}},{right:false},undefined])
 assert.equal(stairProblem(b,{...valid,railing}),'Choose a railing look and sides.');
for(const style of ['closed','solid','open'])assert.equal(stairProblem(b,{...valid,style}),null);
for(const style of ['spiral',null,'',true])assert.equal(stairProblem(b,{...valid,style}),'Choose solid, closed or open stairs.');
assert.equal(stairProblem(b,{...valid,style:undefined}),'Choose solid, closed or open stairs.');
const legacy={...valid};delete legacy.style;assert.equal(stairProblem(b,legacy),null);
for(const opening of ['full','headroom'])assert.equal(stairProblem(b,{...valid,opening}),null);
for(const opening of [null,'',true,'partial'])assert.equal(stairProblem(b,{...valid,opening}),'Choose a full or head-clearance opening.');
const ceilingRow=selectionFields(plan,[{kind:'stair',id:'s',building:'b'}]).find(r=>r.key==='ceiling');
const openingRow=selectionFields(plan,[{kind:'stair',id:'s',building:'b'}]).find(r=>r.key==='opening');
assert.equal(openingRow.label,'Opening above');assert.equal(openingRow.value,'headroom');
assert.deepEqual(openingRow.choices.map(c=>c.value),['headroom','full']);
assert.deepEqual(openingRow.operations(openingRow.parse('full')),[{op:'update_stair',building:'b',id:'s',opening:'full'}]);
const clearanceRow=selectionFields(plan,[{kind:'stair',id:'s',building:'b'}]).find(r=>r.key==='head_clearance');
assert.equal(clearanceRow.type,'readonly');assert.ok(clearanceRow.display.includes('ft'));assert.equal(clearanceRow.warning,true);
const {drawSelectionCard}=await import(file('static/twin/editor/selection_card.js'));
const sharedHost=document.createElement('section');document.body.append(sharedHost);
const refs=[{kind:'stair',pieceId:'s',buildingId:'b'}];
const shared=drawSelectionCard(sharedHost,{refs,getPlan:()=>plan,getKit:()=>({}),
 selectionStore:{members:()=>refs,kinds:()=>new Map([['stair',refs]]),clear(){},set(){},narrow(){}},
 canEdit:()=>false,ownSlot(){},applyBatch:assert.fail,report:assert.fail,onSaved(){},removeSelection(){}});
assert.equal(sharedHost.querySelector('[aria-label="Opening above"]').value,'headroom');
assert.equal(sharedHost.querySelector('[aria-label="Opening above"]').disabled,true);
assert.ok(sharedHost.querySelector('[aria-label="Head clearance"]').classList.contains('editor-warning'));
// Exercise both non-warning readouts in the real shelf and selection cards.
const savedStair=structuredClone(b.stairs[0]),savedLevels=b.levels;
Object.assign(b.stairs[0],{from:[2,4],to:[14,4],width:3,style:'closed',opening:'headroom',rise_to:9,risers:15});
b.levels=b.levels.map(l=>l.id==='L3'?{...l,elevation:18}:l);
for(const [levels,expected] of [[b.levels,'6 ft 8 in'],[[b.levels[0]],'Unobstructed']]){
 b.levels=levels;cards.draw({pieceId:'s',buildingId:'b'});
 const shelfClearance=field('Head clearance');
 assert.equal(shelfClearance.textContent,expected);assert.equal(shelfClearance.classList.contains('editor-warning'),false);
 const host=document.createElement('section');document.body.append(host);
 drawSelectionCard(host,{refs,getPlan:()=>plan,getKit:()=>({}),
  selectionStore:{members:()=>refs,kinds:()=>new Map([['stair',refs]]),clear(){},set(){},narrow(){}},
  canEdit:()=>false,ownSlot(){},applyBatch:assert.fail,report:assert.fail,onSaved(){},removeSelection(){}});
 const selectionClearance=host.querySelector('[aria-label="Head clearance"]');
 assert.equal(selectionClearance.textContent,expected);assert.equal(selectionClearance.classList.contains('editor-warning'),false);
}
b.levels=savedLevels;Object.assign(b.stairs[0],savedStair);
delete b.stairs[0].opening;cards.draw({pieceId:'s',buildingId:'b'});
assert.equal(field('Opening above').value,'full');
assert.equal(selectionFields(plan,[{kind:'stair',id:'s',building:'b'}]).find(r=>r.key==='opening').value,'full');
assert.equal(ceilingRow.type,'select');assert.equal(ceilingRow.value,'flat');
assert.deepEqual(ceilingRow.choices.map(c=>c.value),['flat','sloped']);
assert.deepEqual(ceilingRow.operations(ceilingRow.parse('sloped')),[{op:'update_stair',building:'b',id:'s',ceiling:'sloped'}]);
console.log('Passed: clicks plus double-click one add op, shared defaults/card updates, validation, both endpoint drags one op, cancel/no-op, read-only fields and no handles');
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code or 0)
