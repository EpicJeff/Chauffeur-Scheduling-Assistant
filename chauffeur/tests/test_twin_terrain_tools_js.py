"""Exercise the new editor entry point and fields under Node, without Chromium."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_twin_drag_js import DRIVER as BASE

# Match OrbitControls: change fires after lookAt, before the renderer updates
# the camera's world matrix. The old double masked stale overlay projections.
DRIVER = BASE.split('const {createDrag, piecesOnMovedJoints}')[0].replace(
    'this.object.lookAt(this.target);this.object.updateMatrixWorld();',
    "this.object.lookAt(this.target);this.dispatchEvent({type:'change'});"
).replace(
    "if (spec === 'three')",
    "if (spec === '@dgreenheck/ez-tree') return {url:data(`import {Group} from '${three}'; export class Tree extends Group {}`),shortCircuit:true};\n  if (spec === 'three')"
) + r"""
const THREE=await import(three);
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {createTerrainTools,snapPadPoint}=await import(file('static/twin/editor/terrain_tools.js'));
const {foundationShelf}=await import(file('static/twin/editor/foundation_shelf.js'));
const {createSceneTools}=await import(file('static/twin/editor/scene_tools.js'));
const {createLibrary}=await import(file('static/twin/editor/library.js'));
const nodes=new Map(),shell=new Element();
const descendants=n=>n.children.flatMap(c=>[c,...descendants(c)]);
document.createElement=tag=>{const n=new Element();n.tag=tag;n.tagName=tag;n.isConnected=true;return n;};
document.getElementById=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
document.querySelector=selector=>selector==='.editor-shell'?shell:null;
document.querySelectorAll=()=>[];
Element.prototype.querySelectorAll=function(selector){return descendants(this).filter(n=>selector.split(',').includes(n.tag));};
Element.prototype.querySelector=function(selector){return descendants(this).find(n=>n['aria-label']===selector.match(/aria-label="([^"]+)"/)?.[1])||null;};
Element.prototype.getAttribute=function(k){return this[k];};
Element.prototype.setPointerCapture=function(id){this.capture=id;};
Element.prototype.hasPointerCapture=function(id){return this.capture===id;};
Element.prototype.releasePointerCapture=function(){this.capture=null;};
Element.prototype.prepend=function(...nodes){this.children.unshift(...nodes);for(const n of nodes)n.parentElement=this;};
Element.prototype.closest=()=>null;
Element.prototype.contains=function(node){return descendants(this).includes(node);};
Element.prototype.focus=function(){document.activeElement=this;};
window.showGlobalAlert=text=>{throw Error(text);};window.promptConfirm=async()=>true;
// The library's import panel (main, v2.499.813) reads its settings when the editor mounts.
// This rig has no server: answer those reads, so a real alert still fails the test.
const realFetch=globalThis.fetch;
globalThis.fetch=async(input,init)=>{const url=String(typeof input==='string'?input:input?.url||'');
  if(/api\/house\/editor\/import-settings/.test(url))return new Response(JSON.stringify({limit_mb:50,unpacked_limit_mb:200}),{status:200,headers:{'content-type':'application/json'}});
  if(/api\/house\/(editor|twin)\/imports/.test(url))return new Response('[]',{status:200,headers:{'content-type':'application/json'}});
  if(/api\/house\/(editor\/library|materials)$/.test(url))return new Response(JSON.stringify({materials:[{id:'red_brick_03',name:'Red brick',color:'#aa3322'}],items:[]}),{status:200,headers:{'content-type':'application/json'}});
  return realFetch(input,init);};
const plan={buildings:[],site:{lot:[[0,0],[40,0],[40,40],[0,40]],terraces:[],beds:[{id:'bed',polygon:[[5,5],[10,5],[10,10],[5,10]]}]},materials:{}};
// Terrain tools live in the editor: mount inside an editor shell, so the viewer's levels
// camera (slice 2c) never takes over the scene.
const editorHost=new Element();editorHost.closest=selector=>selector==='.editor-shell'?editorHost:null;
const view=await mountTwin(editorHost,{plan,kit,tier:'low',preserveCamera:true});
view.setCameraState({position:[20*.3048,80*.3048,-19.999*.3048],target:[20*.3048,0,-20*.3048]});
const abort=new AbortController(),ops=[];let writable=true;
const op=async operation=>{ops.push(operation);if(operation.op==='add_pad')plan.site.terraces.push({id:'pad',...operation,edges:operation.polygon.map(()=>({edge:'slope'}))});
  if(operation.op==='add_site_shape'){const value=plan.site[operation.list],created={id:'drawn-'+ops.length,...operation};
    if(Array.isArray(value))value.push(created);else plan.site[operation.list]=value?[value,created]:created;}
  if(operation.op==='update_pad')Object.assign(plan.site.terraces[0],operation);
  if(operation.op==='reorder_pad'){const from=plan.site.terraces.findIndex(p=>p.id===operation.id);plan.site.terraces.splice(operation.to,0,plan.site.terraces.splice(from,1)[0]);}
  if(operation.op==='delete_pad')plan.site.terraces=[];
};
let library;
const tools=createSceneTools({view,getPlan:()=>plan,getModel:()=>plan,getKit:()=>kit,getSheets:()=>({}),op,edit:op,
  panel:{clearSelection(){},focusSelection(){}},canEdit:()=>writable,signal:abort.signal,pickSite:(x,y)=>library?.pickSite(x,y),padHits:(x,y)=>terrain.padHits?.(x,y)||[]});
library=createLibrary({view,kit,getPlan:()=>plan,tools,op,canEdit:()=>writable,signal:abort.signal});
const slotListeners=new Set();let slotSelection=null;
const slotLibrary={selected:()=>slotSelection,onSelect:fn=>{slotListeners.add(fn);return()=>slotListeners.delete(fn);},reveal:async()=>{}};
let terrainPlan=plan;
const terrain=createTerrainTools({view,tools,library:slotLibrary,getPlan:()=>terrainPlan,op,canEdit:()=>writable,signal:abort.signal});
try{
 for(const pending of [null,{}]){
  terrainPlan=pending;
  assert.doesNotThrow(()=>view.controls.dispatchEvent({type:'change'}),'camera/ground updates before the site loads are safe');
  assert.deepEqual(terrain.handles(),[],'no ground handles before the site loads');
 }
}finally{terrainPlan=plan;}
console.log('PASS camera/ground path before the plan or site loads');
terrain.show();const card=descendants(shell).find(n=>n.id==='terrain-card');
let fieldHost=card;
const click=text=>{const b=descendants(card).find(n=>n.textContent===text);assert.ok(b,text);b.dispatchEvent(new Event('click'));};
const change=(title,value)=>{const input=descendants(fieldHost).find(n=>n['aria-label']===title);assert.ok(input,title);input.value=String(value);input.dispatchEvent(new Event('change'));};
click('Add pad');change('Pad height (ft)',-4);change('Blend (ft)',8);
const event=p=>{view.camera.updateMatrixWorld(true);const v=new THREE.Vector3(p[0]*.3048,0,-p[1]*.3048).project(view.camera);return {button:0,pointerId:1,clientX:(v.x+1)*720,clientY:(1-v.y)*450};};
for(const p of [[15,15],[25,15],[25,25],[15,25]]){assert.ok(terrain.pointerDown(event(p)));terrain.pointerUp(event(p),false);}
click('Finish pad');await new Promise(r=>setTimeout(r,0));
assert.equal(ops[0].op,'add_pad');assert.equal(ops[0].height,-4);assert.equal(ops[0].blend,8);assert.equal(ops[0].polygon.length,4);
terrain.choose('terraces','pad');change('Edge 1','sharp');await new Promise(r=>setTimeout(r,0));
assert.equal(ops.at(-1).edges[0].edge,'sharp');
change('Edge 1 Type','wall');await new Promise(r=>setTimeout(r,0));
assert.deepEqual(ops.at(-1).edges[0].wall,{material:'block',thickness_in:8,above_in:0});
const toggle=async(title,value)=>{const n=descendants(card).find(n=>n['aria-label']===title);assert.ok(n,title);n.checked=value;n.dispatchEvent(new Event('change'));await new Promise(r=>setTimeout(r,0));};
const has=title=>descendants(card).some(n=>n['aria-label']===title);
await toggle('Edge 1 Wall cap',true);
assert.deepEqual(ops.at(-1).edges[0].wall.cap,{thickness_in:2,overhang_in:1});
const edgeRows=()=>descendants(card).filter(n=>n.tag==='details'&&n.dataset.edge!==undefined);
const savedRAF=globalThis.requestAnimationFrame,frames=[],scrolled=[];
globalThis.requestAnimationFrame=fn=>{frames.push(fn);return frames.length;};
Element.prototype.scrollIntoView=function(options){scrolled.push({row:this,options});};
const flushFrames=()=>{while(frames.length)frames.shift()();};
terrain.choose('terraces','pad',{edge:2});
flushFrames();assert.equal(scrolled.length,1,'choosing an edge scrolls it into view');
scrolled.length=0;
terrain.refresh();assert.equal(frames.length,0,'unchanged refresh schedules no scroll');
// A routine field save redraws the card through keepPlace, without scrolling
// back to the focused edge. Only keepPlace's restoration frame is requested.
click('Up 0.5 ft');await new Promise(r=>setTimeout(r,0));
assert.equal(frames.length,1,'routine redraw schedules only keepPlace restore');
flushFrames();assert.equal(scrolled.length,0,'routine redraw preserves scroll');
click('Down 0.5 ft');await new Promise(r=>setTimeout(r,0));flushFrames();
assert.equal(edgeRows().length,4);
assert.deepEqual(edgeRows().map(n=>!!n.open),[false,false,true,false]);
assert.deepEqual(edgeRows().map(n=>n['aria-current']==='true'),[false,false,true,false]);
assert.deepEqual(terrain.handles().filter(h=>h.focused).map(h=>h.index),[2,3]);
assert.ok(view.scene.children.some(group=>group.children.some(line=>line.isLine&&line.renderOrder===11&&line.material.color.getHexString()==='22d3ee')),'accent edge overlay');
assert.ok(descendants(edgeRows()[0]).some(n=>n.tag==='summary'&&n.textContent==='Edge 1 \u00b7 Wall, cap'));
const handleClick=terrain.handles().find(h=>h.index===1&&!h.insert),beforeFocus=ops.length;
const focusEvent={button:0,pointerId:7,clientX:handleClick.screen[0],clientY:handleClick.screen[1]};
assert.ok(terrain.pointerDown(focusEvent));terrain.pointerUp(focusEvent,false);
assert.equal(ops.length,beforeFocus,'corner focus saves nothing');
assert.ok(edgeRows().every(n=>!n.open));
const cornerRows=()=>descendants(card).filter(n=>n.tag==='details'&&n.dataset.corner!==undefined);
assert.deepEqual(cornerRows().map(n=>!!n.open),[false,true,false,false]);
assert.equal(cornerRows()[1]['aria-current'],'true');
flushFrames();assert.equal(scrolled.length,1,'corner focus scrolls once');assert.equal(scrolled[0].row,cornerRows()[1]);scrolled.length=0;
const cornerChildren=[...card.children];terrain.refresh();
assert.deepEqual(card.children,cornerChildren,'corner click records the current card signature');
assert.equal(frames.length,0);
edgeRows()[3].open=true;edgeRows()[3].dispatchEvent(new Event('toggle'));
assert.deepEqual(edgeRows().map(n=>!!n.open),[false,false,false,true]);
const toggledChildren=[...card.children];terrain.refresh();
assert.ok(card.children.every((child,i)=>child===toggledChildren[i]),'manual toggle keeps card node identity on refresh');
assert.equal(frames.length,0,'manual toggle refresh requests no scroll');
// Even a later redraw must preserve the manually chosen focus and scroll.
click('Up 0.5 ft');await new Promise(r=>setTimeout(r,0));flushFrames();
assert.equal(scrolled.length,0,'manual focus is already rendered');
click('Down 0.5 ft');await new Promise(r=>setTimeout(r,0));flushFrames();
edgeRows()[3].open=false;edgeRows()[3].dispatchEvent(new Event('toggle'));
assert.ok(edgeRows().every(n=>!n.open&&n['aria-current']!=='true'));
terrain.choose('terraces','pad',{edge:2});terrain.choose('terraces','pad');
assert.ok(edgeRows().every(n=>!n.open),'body selection clears edge focus');
flushFrames();globalThis.requestAnimationFrame=savedRAF;
// Inactive wall/stair payloads must not mislabel a slope row.
for(const kind of ['wall','stair']) {
  plan.site.terraces[0].edges[3]={edge:'slope',[kind]:{cap:{},rail:{}}};terrain.refresh();
  assert.equal(descendants(edgeRows()[3]).find(n=>n.tag==='summary').textContent,'Edge 4 \u00b7 Slope');
}
plan.site.terraces[0].edges[3]={edge:'slope'};terrain.refresh();
assert.ok(has('Edge 1 Cap thickness (in)')&&has('Edge 1 Cap overhang (in)'));
change('Edge 1 Cap thickness (in)',3);await new Promise(r=>setTimeout(r,0));
assert.equal(ops.at(-1).edges[0].wall.cap.thickness_in,3);
await toggle('Edge 1 Wall cap',false);assert.ok(!has('Edge 1 Cap thickness (in)'));
change('Edge 1 Railing','cable');await new Promise(r=>setTimeout(r,0));
assert.ok(has('Edge 1 Railing height (in)')&&has('Show the edge 1 railing material material in the Library'));
change('Edge 1 Railing height (in)',42);await new Promise(r=>setTimeout(r,0));
assert.deepEqual(ops.at(-1).edges[0].wall.rail,{style:'cable',height_in:42});
change('Edge 1 Type','stair');await new Promise(r=>setTimeout(r,0));
assert.deepEqual(ops.at(-1).edges[0],{edge:'sharp',stair:{riser_in:7,tread_in:11,treads:true}});
assert.ok(has('Edge 1 Step height (in)')&&has('Edge 1 Top above pad (in)')&&has('Edge 1 Tread depth (in)'));
assert.ok(descendants(card).some(n=>n.textContent==='Stair'),'stair badge');
assert.equal(descendants(edgeRows()[0]).find(n=>n['aria-label']==='Edge 1 Top above pad (in)').value,0);
assert.ok(descendants(edgeRows()[0]).some(n=>n.textContent==='Auto \u00b7 flush'),'auto flush note');
assert.ok(!descendants(edgeRows()[0]).some(n=>n.tag==='button'&&n.textContent==='Auto'),'no Auto button when already Auto');
assert.equal(descendants(edgeRows()[0]).find(n=>n.tag==='summary').textContent,'Edge 1 \u00b7 Stair, treads');
plan.site.hardscape=[{id:'pad-patio',polygon:[[15,15],[25,15],[25,25],[15,25]],material:'concrete'}];terrain.refresh();
assert.equal(descendants(edgeRows()[0]).find(n=>n['aria-label']==='Edge 1 Top above pad (in)').value,3.6);
assert.ok(descendants(edgeRows()[0]).some(n=>n.textContent==='Auto \u00b7 3.6 in (patio)'),'auto patio note');
assert.equal(descendants(edgeRows()[0]).find(n=>n.tag==='summary').textContent,'Edge 1 \u00b7 Stair, treads, top +3.6 in');
change('Edge 1 Top above pad (in)',12);await new Promise(r=>setTimeout(r,0));
assert.equal(ops.at(-1).edges[0].stair.above_in,12);
assert.ok(!descendants(edgeRows()[0]).some(n=>n.textContent?.startsWith('Auto \u00b7')),'manual hides Auto note');
assert.ok(descendants(edgeRows()[0]).some(n=>n.tag==='button'&&n.textContent==='Auto'),'manual shows Auto button');
assert.equal(descendants(edgeRows()[0]).find(n=>n.tag==='summary').textContent,'Edge 1 \u00b7 Stair, treads, top +12 in');
writable=false;terrain.refresh();
assert.equal(descendants(edgeRows()[0]).find(n=>n['aria-label']==='Edge 1 Top above pad (in)').value,12);
assert.ok(!descendants(edgeRows()[0]).some(n=>n.tag==='button'&&n.textContent==='Auto'),'read-only hides Auto button');
writable=true;terrain.refresh();
descendants(edgeRows()[0]).find(n=>n.tag==='button'&&n.textContent==='Auto').dispatchEvent(new Event('click'));await new Promise(r=>setTimeout(r,0));
assert.ok(!('above_in' in ops.at(-1).edges[0].stair),'Auto button removes above_in');
assert.ok(descendants(edgeRows()[0]).some(n=>n.textContent==='Auto \u00b7 3.6 in (patio)'),'back to Auto patio note');
plan.site.hardscape=[];terrain.refresh();
await toggle('Edge 1 Treads',false);assert.equal(ops.at(-1).edges[0].stair.treads,false);
assert.ok(!has('Show the edge 1 treads material material in the Library'));
await toggle('Edge 1 Treads',true);assert.ok(has('Show the edge 1 treads material material in the Library'));
change('Edge 1 Step height (in)',6);await new Promise(r=>setTimeout(r,0));
change('Edge 1 Tread depth (in)',12);await new Promise(r=>setTimeout(r,0));
change('Edge 1 Railing','panel');await new Promise(r=>setTimeout(r,0));
assert.deepEqual(ops.at(-1).edges[0].stair,{riser_in:6,tread_in:12,treads:true,rail:{style:'panel'}});
change('Edge 1 Railing','');await new Promise(r=>setTimeout(r,0));assert.ok(!has('Edge 1 Railing height (in)'));
assert.ok(!('rail' in ops.at(-1).edges[0].stair),'clearing pad rails removes the key for the server validator');
change('Edge 1 Type','wall');await new Promise(r=>setTimeout(r,0));
// Existing enum values survive edits, though the Type control no longer selects them.
plan.site.terraces[0].edges[0].wall.material='timber';terrain.refresh();
change('Edge 1 Thickness (in)',12);await new Promise(r=>setTimeout(r,0));
change('Edge 1 Above ground (in)',9);await new Promise(r=>setTimeout(r,0));
const authoredWall={material:'timber',thickness_in:12,above_in:9};
assert.deepEqual(ops.at(-1).edges[0].wall,authoredWall);
change('Edge 2','sharp');await new Promise(r=>setTimeout(r,0));
assert.deepEqual(ops.at(-1).edges[0].wall,authoredWall,'editing another edge preserves wall');
change('Edge 2 Type','wall');await new Promise(r=>setTimeout(r,0));
change('Edge 2','slope');await new Promise(r=>setTimeout(r,0));
assert.ok(!ops.at(-1).edges[1].wall);assert.deepEqual(ops.at(-1).edges[0].wall,authoredWall);
change('Edge 1 Type','');await new Promise(r=>setTimeout(r,0));assert.ok(!ops.at(-1).edges[0].wall);
assert.ok(!descendants(card).some(n=>n['aria-label']==='Edge 1 Thickness (in)'));
// An undo/server refresh restores the same fields and values.
plan.site.terraces[0].edges[0].wall={...authoredWall};terrain.refresh();
assert.equal(descendants(card).find(n=>n['aria-label']==='Edge 1 Type').value,'wall');
assert.equal(descendants(card).find(n=>n['aria-label']==='Edge 1 Above ground (in)').value,9);
// The wall face takes a Library material through the shared slot: one update_pad per change.
{
  const face=()=>descendants(card).find(n=>n.dataset?.librarySlot==='Edge 1 Wall face');
  assert.ok(face(),'a wall face slot under a built wall');
  assert.ok(descendants(card).some(n=>n.textContent==='House default: Retaining timber'),'the default is the resolved wall kind');
  slotSelection={kind:'material',id:'red_brick_03',name:'Red brick'};for(const fn of slotListeners)fn();
  const brick=descendants(face()).find(n=>Object.hasOwn(n.dataset,'slotUse'));assert.ok(brick,'the shared row offers Use Red brick');
  brick.dispatchEvent(new Event('click'));await new Promise(r=>setTimeout(r,20));
  assert.deepEqual(ops.at(-1).edges[0].wall,{...authoredWall,materials:{face:{id:'red_brick_03'}}});
  plan.site.terraces[0].edges[0].wall={...authoredWall,materials:{face:{id:'red_brick_03'}}};terrain.refresh();
  descendants(face()).find(n=>Object.hasOwn(n.dataset,'slotClear')).dispatchEvent(new Event('click'));await new Promise(r=>setTimeout(r,20));
  assert.deepEqual(ops.at(-1).edges[0].wall,authoredWall,'Clear drops the slot');
  plan.site.terraces[0].edges[0].wall={...authoredWall};terrain.refresh();
}
click('Up 0.5 ft');await new Promise(r=>setTimeout(r,0));assert.equal(ops.at(-1).height,-3.5);
const h=terrain.handles()[0];assert.ok(h);
const drag={button:0,pointerId:2,clientX:h.screen[0],clientY:h.screen[1]};
const beforeClick=ops.length;assert.ok(terrain.pointerDown(drag));terrain.pointerUp(drag,false);assert.equal(ops.length,beforeClick,'a corner click creates no history round');
const dragMaterials=new THREE.MeshStandardMaterial().id;
assert.ok(terrain.pointerDown(drag));terrain.pointerMove({...drag,clientX:drag.clientX+15});
assert.equal(terrain.dragging(),true,'terrain vertex drag blocks scene work');
assert.equal(new THREE.MeshStandardMaterial().id,dragMaterials+1,'wall-bearing pad drag creates no material');
terrain.pointerUp({...drag,clientX:drag.clientX+15},false);
assert.equal(terrain.dragging(),false);
await new Promise(r=>setTimeout(r,0));assert.equal(ops.at(-1).op,'update_pad');assert.notDeepEqual(ops.at(-1).polygon,ops[0].polygon);
plan.site.terraces.push({id:'upper',polygon:[[14,14],[27,14],[27,27],[14,27]],height:0,blend:6},
  {id:'distant',polygon:[[32,32],[36,32],[36,36],[32,36]],height:2,blend:0});
terrain.refresh();
const control=text=>descendants(card).find(n=>n.textContent===text);
assert.ok(control('Layer 1 of 3'));assert.equal(control('Send back').disabled,true);assert.equal(control('Bring forward').disabled,false);
const labels=descendants(view.renderer3.domElement.parentElement).filter(n=>n.className==='editor-terrain-label');
assert.equal(labels[0].textContent,'0 ft','a covered pad label follows the resulting surface');
click('Bring forward');await new Promise(r=>setTimeout(r,0));
assert.deepEqual(ops.at(-1),{op:'reorder_pad',id:'pad',to:1});assert.equal(plan.site.terraces[1].id,'pad');assert.ok(control('Layer 2 of 3'));
click('Bring forward');await new Promise(r=>setTimeout(r,0));assert.equal(plan.site.terraces[2].id,'pad');assert.equal(control('Bring forward').disabled,true);
click('Send back');await new Promise(r=>setTimeout(r,0));assert.deepEqual(ops.at(-1),{op:'reorder_pad',id:'pad',to:1});
// The pads list reads like drawing-app layers: top first, stored order reversed.
const savedPads=plan.site.terraces;
plan.site.terraces=[{...savedPads[1],height:-4},{...savedPads[0],height:0},{...savedPads[2],height:3}];
terrain.choose('terraces','pad');
const padRows=()=>descendants(card).filter(n=>n.dataset.padId);
const grips=()=>descendants(card).filter(n=>n.className==='editor-pad-grip');
const rowText=row=>descendants(row).filter(n=>n.tag==='span').map(n=>n.textContent).join(' ');
assert.deepEqual(padRows().map(n=>n.dataset.padId),['distant','upper','pad']);
assert.ok(rowText(padRows()[0]).includes('Pad 3 · +3 ft'));
assert.ok(rowText(padRows()[1]).includes('Pad 2 · 0 ft'));
assert.ok(rowText(padRows()[2]).includes('Pad 1 · −4 ft'));
assert.ok(rowText(padRows()[2]).includes('Wall'),'wall badge follows any wall-bearing edge');
assert.ok(!rowText(padRows()[0]).includes('Wall'));
assert.deepEqual(padRows().map(n=>n['aria-pressed']),['false','false','true']);
padRows()[0].dispatchEvent(new Event('click'));
assert.deepEqual(padRows().map(n=>n['aria-pressed']),['true','false','false']);
assert.equal(descendants(card).find(n=>n['aria-label']==='Pad height (ft)').value,3);
assert.equal(grips().length,3);
const tick=()=>new Promise(r=>setTimeout(r,0));
const listPointer=(row,type,y,extra={})=>{const e=new Event(type,{cancelable:true});Object.assign(e,{button:0,pointerId:31,pointerType:'mouse',clientX:30,clientY:y,...extra});row.dispatchEvent(e);return e;};
const layoutRows=()=>padRows().map((row,i)=>{row.getBoundingClientRect=()=>({top:i*50,bottom:i*50+44,height:44});return row;});
let rows=layoutRows(),beforeList=ops.length;
listPointer(rows[0],'pointerdown',22);assert.equal(rows[0].capture,31);
listPointer(rows[0],'pointermove',149);
assert.equal(terrain.dragging(),true,'pad reorder drag also blocks scene work');
assert.equal(ops.length,beforeList,'moving previews only');
assert.equal(descendants(card).find(n=>n.className==='editor-pad-drop').hidden,false,'visible drop line');
listPointer(rows[0],'pointerup',149);await tick();
assert.equal(terrain.dragging(),false);
assert.deepEqual(ops.slice(beforeList),[{op:'reorder_pad',id:'distant',to:0}],'one drop, one history operation');
assert.deepEqual(plan.site.terraces.map(p=>p.id),['distant','pad','upper']);
rows=layoutRows();beforeList=ops.length;
listPointer(rows[0],'pointerdown',22);listPointer(rows[0],'pointermove',40);listPointer(rows[0],'pointerup',40);await tick();
assert.equal(ops.length,beforeList,'drop in place creates no history');
listPointer(rows[0],'pointerdown',22);listPointer(rows[0],'pointermove',149);listPointer(rows[0],'pointercancel',149);await tick();
assert.equal(terrain.dragging(),false,'cancel clears drag activity');
assert.equal(ops.length,beforeList,'cancel creates no history');assert.equal(rows[0].capture,null);
// Reverse-direction drag and a synthesized post-drag click must also be safe.
listPointer(rows[2],'pointerdown',122);listPointer(rows[2],'pointermove',0);listPointer(rows[2],'pointerup',0);
rows[2].dispatchEvent(new Event('click'));await tick();
assert.deepEqual(ops.slice(beforeList),[{op:'reorder_pad',id:'distant',to:2}]);
assert.equal(padRows()[0]['aria-pressed'],'true','drag does not change the selected pad');
const rowKey=(row,key,altKey=true)=>{row.focus();const e=new Event('keydown',{cancelable:true});Object.assign(e,{key,altKey});row.dispatchEvent(e);return e;};
beforeList=ops.length;assert.equal(rowKey(padRows()[0],'ArrowDown').defaultPrevented,true);await tick();
assert.deepEqual(ops.slice(beforeList),[{op:'reorder_pad',id:'distant',to:1}]);
assert.equal(document.activeElement,padRows()[1],'keyboard focus follows the moved pad');
beforeList=ops.length;rowKey(padRows()[1],'ArrowUp');await tick();
assert.deepEqual(ops.slice(beforeList),[{op:'reorder_pad',id:'distant',to:2}]);
beforeList=ops.length;rowKey(padRows()[0],'ArrowUp');rowKey(padRows()[0],'ArrowDown',false);await tick();
assert.equal(ops.length,beforeList,'boundary and plain arrows create no history');
// Touch starts only on the grip, leaving row text available for scrolling.
rows=layoutRows();listPointer(rows[0],'pointerdown',22,{pointerType:'touch'});assert.equal(rows[0].capture,undefined);
const touchGrip=grips()[0];touchGrip.closest=selector=>selector==='.editor-pad-grip'?touchGrip:null;
const touchStart=new Event('pointerdown',{cancelable:true});Object.assign(touchStart,{button:0,pointerId:32,pointerType:'touch',clientX:30,clientY:22});
Object.defineProperty(touchStart,'target',{value:touchGrip});rows[0].dispatchEvent(touchStart);assert.equal(rows[0].capture,32);
listPointer(rows[0],'pointermove',149,{pointerId:32,pointerType:'touch'});
writable=false;terrain.refresh();assert.equal(rows[0].capture,null,'permission refresh cancels a drag');
assert.equal(grips().length,0);assert.equal(padRows().length,3);
rows=layoutRows();beforeList=ops.length;rowKey(rows[0],'ArrowDown');
listPointer(rows[0],'pointerdown',22);listPointer(rows[0],'pointermove',149);listPointer(rows[0],'pointerup',149);await tick();
assert.equal(ops.length,beforeList,'read-only list cannot reorder');
rows[2].dispatchEvent(new Event('click'));assert.equal(padRows()[2]['aria-pressed'],'true','read-only selection works');
writable=true;plan.site.terraces=savedPads;terrain.choose('terraces','pad');
console.log('Pads list labels, selection, pointer ordering, no-ops, cancel, keyboard focus and read-only passed');
writable=false;terrain.refresh();assert.equal(control('Send back').disabled,true);assert.equal(control('Bring forward').disabled,true);
const wallField=descendants(card).find(n=>n['aria-label']==='Edge 1 Type');assert.ok(wallField.disabled);
const beforeWallReadOnly=ops.length;change('Edge 1 Type','stair');await new Promise(r=>setTimeout(r,0));assert.equal(ops.length,beforeWallReadOnly);
const beforeReadOnly=ops.length;click('Send back');await new Promise(r=>setTimeout(r,0));assert.equal(ops.length,beforeReadOnly);
writable=true;terrain.refresh();click('Send back');await new Promise(r=>setTimeout(r,0));assert.equal(control('Send back').disabled,true);
terrain.choose('beds','bed');assert.equal(tools.selection().id,'bed');assert.equal(card.hidden,true,'yard selection uses the shared piece card');
fieldHost=document.getElementById('piece-card');change('Move east (ft)',3);await new Promise(r=>setTimeout(r,0));assert.deepEqual(ops.at(-1),{op:'move_site_item',list:'beds',index:0,by:[3,0]});
assert.deepEqual(snapPadPoint([.4,12],plan),[0,12]);
writable=false;const count=ops.length;change('Move east (ft)',5);assert.equal(ops.length,count);writable=true;
plan.site.hardscape=[{id:'path',polygon:[[12,5],[14,5],[14,10],[12,10]]}];
plan.site.edges=[{id:'edge',points:[[28,5],[32,5]]}];
plan.site.pool={polygon:[[5,28],[10,28],[10,32],[5,32]]};
plan.site.fire_pit={at:[30,30],radius:2};plan.site.fence={polyline:[[35,5],[35,15]]};
for(const [kind,id,point] of [['beds','bed',[7,7]],['hardscape','path',[13,7]],['edges','edge',[30,5]],['pool','pool:0',[7,30]],['fire_pit','fire_pit:0',[30,30]],['fence','fence:0',[35,10]]]) {
  terrain.choose(kind,id);assert.equal(tools.selection().id,id);
  change('Move north (ft)',2);await new Promise(r=>setTimeout(r,0));assert.deepEqual(ops.at(-1),{op:'move_site_item',list:kind,index:0,by:[0,2]});
  const p=event(point),picked=library.pickSite(p.clientX,p.clientY);assert.equal(picked?.kind,kind,kind+' footprint pick');
  const handle=tools.handles().find(h=>h.kind==='site_move');assert.ok(handle,kind+' move handle');
  const key=new Event('keydown');key.key='ArrowRight';document.dispatchEvent(key);await new Promise(r=>setTimeout(r,0));
  assert.equal(ops.at(-1).op,'move_site_item');assert.equal(ops.at(-1).list,kind);assert.deepEqual(ops.at(-1).by,[1,0]);
  const start=event(handle.at),canvas=view.renderer3.domElement;
  const pointer=(type,dx)=>{const e=new Event(type);Object.assign(e,{...start,clientX:start.clientX+dx});canvas.dispatchEvent(e);};
  pointer('pointerdown',0);pointer('pointermove',20);pointer('pointerup',20);await new Promise(r=>setTimeout(r,0));
  assert.equal(ops.at(-1).op,'move_site_item');assert.equal(ops.at(-1).list,kind);
  const del=new Event('keydown');del.key='Delete';document.dispatchEvent(del);await new Promise(r=>setTimeout(r,0));
  assert.equal(ops.at(-1).op,'delete_site_item');assert.equal(ops.at(-1).list,kind);assert.equal(tools.selection().id,null);
}
// Exercise the shared drawer's real pointer and keyboard entry points too.
terrain.show();click('Draw bed');const drawStart=ops.length,matStart=new THREE.MeshStandardMaterial().id;
for(const p of [[18,28],[22,28],[24,31],[22,34],[18,33]]){terrain.pointerDown({...event(p),shiftKey:true});terrain.pointerUp(event(p),false);}
terrain.pointerMove({...event([17,30]),shiftKey:true});
assert.ok(descendants(view.renderer3.domElement.parentElement).some(n=>n.textContent?.includes('sq ft')),'live area label');
assert.equal(ops.length,drawStart);assert.equal(new THREE.MeshStandardMaterial().id,matStart+1,'draw preview reuses its material');
let key=new Event('keydown');key.key='Enter';document.dispatchEvent(key);await new Promise(r=>setTimeout(r,0));
assert.equal(ops.length,drawStart+1);assert.equal(ops.at(-1).op,'add_site_shape');assert.equal(ops.at(-1).polygon.length,5);
terrain.show();click('Draw patio / hard surface');
for(const p of [[1,20],[4,24]]){terrain.pointerDown({...event(p),shiftKey:true});terrain.pointerUp(event(p),false);}
click('Rectangle');await new Promise(r=>setTimeout(r,0));assert.equal(ops.at(-1).polygon.length,4);assert.equal(ops.at(-1).list,'hardscape');
terrain.show();click('Paver path');
for(const p of [[18,20],[24,20],[24,24]]){terrain.pointerDown({...event(p),shiftKey:true});terrain.pointerUp(event(p),false);}
key=new Event('keydown');key.key='Backspace';document.dispatchEvent(key);click('Finish');await new Promise(r=>setTimeout(r,0));
assert.equal(ops.at(-1).points.length,2);assert.equal(ops.at(-1).width,3);assert.equal(ops.at(-1).corner,'rounded');
terrain.show();click('Draw bed');const cancelStart=ops.length;
terrain.pointerDown(event([20,20]));terrain.pointerUp(event([20,20]),false);
key=new Event('keydown');key.key='Escape';document.dispatchEvent(key);assert.equal(ops.length,cancelStart);assert.equal(card.hidden,true);
fieldHost=card;
for(const shape of ['round','square','rect','outline']) {
 terrain.show();click('Add fire pit');change('Shape',shape);
 const before=ops.length,materials=new THREE.MeshStandardMaterial().id;
 terrain.pointerMove({...event([20,20]),shiftKey:true});
 const points=shape==='outline'?[[17,17],[23,17],[23,21],[17,21]]:[[20,20]];
 for(const p of points){terrain.pointerDown({...event(p),shiftKey:true});assert.equal(ops.length,before);terrain.pointerUp(event(p),false);}
 assert.equal(new THREE.MeshStandardMaterial().id,materials+1,'pit placement/drawing uses the shared preview material');
 if(shape==='outline'){assert.equal(ops.length,before);key=new Event('keydown');key.key='Enter';document.dispatchEvent(key);}
 await new Promise(r=>setTimeout(r,0));assert.equal(ops.length,before+1);assert.equal(ops.at(-1).shape,shape);
 if(shape==='round')assert.equal(ops.at(-1).radius,2);
 if(shape==='square')assert.equal(ops.at(-1).side,4);
 if(shape==='rect'){assert.equal(ops.at(-1).width,4);assert.equal(ops.at(-1).depth,6);}
}
plan.site.fence.style='wood';plan.site.fence.type='metal';terrain.show();click('Draw fence');const beforeFence=ops.length, fenceMaterial=new THREE.MeshStandardMaterial().id;
change('Height (ft)',7);change('Style','rail');
for(const p of [[28,20],[32,20],[32,24]]){terrain.pointerDown({...event(p),shiftKey:true});terrain.pointerUp(event(p),false);}
assert.equal(ops.length,beforeFence);assert.equal(new THREE.MeshStandardMaterial().id,fenceMaterial+1);
key=new Event('keydown');key.key='Enter';document.dispatchEvent(key);await new Promise(r=>setTimeout(r,0));
assert.equal(ops.length,beforeFence+1);assert.equal(ops.at(-1).list,'fence');assert.equal(ops.at(-1).polyline.length,3);assert.equal(ops.at(-1).height,7);assert.equal(ops.at(-1).style,'rail');
assert.equal(ops.at(-1).type,'metal','draw tool inherits type alongside free text style');
delete plan.site.fence;terrain.show();click('Draw fence');
for(const p of [[26,26],[30,26]]){terrain.pointerDown({...event(p),shiftKey:true});terrain.pointerUp(event(p),false);}
click('Finish');await new Promise(r=>setTimeout(r,0));assert.equal(ops.at(-1).list,'fence');
assert.ok(!('type' in ops.at(-1))&&!('style' in ops.at(-1)),'first fence omits optional type and style');
const host=new Element(), building={id:'b',base:0,foundation:{mode:'fixed',offset_ft:0,thickness_ft:1}};
let preview;
foundationShelf(host,building,{getPlan:()=>({buildings:[building]}),canEdit:()=>true,queue:fn=>Promise.resolve().then(fn),op,report:error=>{throw error;},preview:async plan=>{preview=plan;}});
const mode=descendants(host).find(n=>n['aria-label']==='Foundation mode');mode.value='auto';mode.dispatchEvent(new Event('change'));
await new Promise(r=>setTimeout(r,0));assert.deepEqual(ops.at(-1),{op:'set_foundation',building:'b',foundation:{mode:'auto',offset_ft:0,thickness_ft:1}});
const offset=descendants(host).find(n=>n['aria-label']==='Offset (ft)');offset.value='2';offset.dispatchEvent(new Event('input'));
await new Promise(r=>setTimeout(r,210));assert.equal(preview.buildings[0].foundation.offset_ft,2,'foundation input runs a live preview without mutating the model');assert.equal(building.foundation.offset_ft,0);
abort.abort();view.dispose();console.log('Terrain editor draw, edge, nudge, vertex drag, yard move, read-only and foundation fields passed');
"""


PICKING_DRIVER = DRIVER.split('terrain.show();const card=')[0] + r"""
tools.setTool('select');
tools.delegate({handleSources:[terrain],pointerArmedDown:event=>terrain.pointerArmedDown?.(event),
  selectPick:hit=>hit?.kind==='terraces'&&(terrain.choose('terraces',hit.id,{edge:hit.edge}),true),
  pointerDown:terrain.pointerDown,pointerMove:terrain.pointerMove,pointerUp:terrain.pointerUp});
const tick=()=>new Promise(r=>setTimeout(r,0)),canvas=view.renderer3.domElement;
const pixel=(p,height=0)=>{view.camera.updateMatrixWorld(true);const v=new THREE.Vector3(p[0]*.3048,height*.3048,-p[1]*.3048).project(view.camera);return [(v.x+1)*720,(1-v.y)*450];};
const fire=(type,p,extra={})=>{const e=new Event(type);Object.assign(e,{button:0,pointerId:1,clientX:p[0],clientY:p[1],buttons:type==='pointerdown'?1:0,...extra});canvas.dispatchEvent(e);};
let passed=0,failed=0;
async function test(name,body){try{terrain.cancel();tools.select(null);await body();passed++;console.log('  ok '+name);}catch(error){failed++;console.error('  FAIL '+name+'\n'+error.stack);}finally{fire('pointercancel',[0,0]);}}
plan.site.terraces=[{id:'pick-pad',polygon:[[15,15],[25,15],[25,25],[15,25]],height:2,blend:0}];
await test('pad_click_selects_through_picker',async()=>{
  const p=pixel([20,15],2),before=ops.length;
  fire('pointerdown',p);assert.equal(terrain.handles().length,0,'no selection on press');assert.equal(view.controls.enabled,true);
  fire('pointerup',p);assert.equal(terrain.handles().length,8,'picker chooses pad on release');assert.equal(ops.length,before);
  terrain.cancel();fire('pointerdown',p);fire('pointermove',[p[0]+40,p[1]]);fire('pointerup',[p[0]+40,p[1]]);
  assert.equal(terrain.handles().length,0,'outline drag leaves nothing chosen');assert.equal(view.controls.enabled,true);assert.equal(ops.length,before);
});
await test('pad_filled_area_and_top_surface_distance',async()=>{
  const p=pixel([20,20],2),hit=terrain.padHits(...p)[0];
  assert.equal(hit.id,'pick-pad');assert.equal(hit.kind,'terraces');
  const top=new THREE.Vector3(20*.3048,2*.3048,-20*.3048);
  assert.ok(Math.abs(hit.distance-view.camera.position.distanceTo(top))<.001,'distance is to the top surface in ray units');
  fire('pointerdown',p);fire('pointerup',p);assert.equal(terrain.handles().length,8,'filled area selects through picker');
});
await test('pad_handle_radius_is_16',async()=>{
  terrain.choose('terraces','pick-pad');const h=terrain.handles()[0],before=ops.length;
  assert.ok(terrain.hit({button:0,clientX:h.screen[0]+15,clientY:h.screen[1]}));
  assert.equal(terrain.hit({button:0,clientX:h.screen[0]+17,clientY:h.screen[1]}),null);
  assert.equal(ops.length,before);
});
await test('camera_change_projects_focused_handles_before_render',async()=>{
  terrain.choose('terraces','pick-pad',{edge:2});
  // setCameraState dispatches change before render. This observer runs just
  // after terrain's change handler and checks that intermediate state.
  let checked=false;
  const check=()=>{
    const focused=terrain.handles().filter(h=>h.focused),rect=canvas.getBoundingClientRect();
    const labels=descendants(canvas.parentElement).filter(n=>n.classList.contains('is-focused'));
    assert.equal(focused.length,2);assert.equal(labels.length,2);
    view.camera.updateMatrixWorld(true);
    for(const [i,h] of focused.entries()) {
      const expected=pixel(h.at,2.08);
      assert.ok(h.screen[0]>rect.left&&h.screen[0]<rect.right&&h.screen[1]>rect.top&&h.screen[1]<rect.bottom,'focused handle inside canvas');
      assert.ok(Math.hypot(h.screen[0]-expected[0],h.screen[1]-expected[1])<1e-6,'matches fresh corner projection');
      assert.equal(parseFloat(labels[i].style.left),h.screen[0]);
      assert.equal(parseFloat(labels[i].style.top),h.screen[1]);
    }
    checked=true;
  };
  view.controls.addEventListener('change',check);
  try{view.setCameraState({position:[40*.3048,30*.3048,5*.3048],target:[20*.3048,2*.3048,-20*.3048]});}
  finally{view.controls.removeEventListener('change',check);
    view.setCameraState({position:[20*.3048,80*.3048,-19.999*.3048],target:[20*.3048,0,-20*.3048]});}
  assert.equal(checked,true,'checked during controls change, before render');
});
await test('corner_click_through_scene_handle_dispatch',async()=>{
  terrain.choose('terraces','pick-pad',{edge:2});
  const h=terrain.handles().find(h=>!h.insert&&h.index===1),before=ops.length;
  fire('pointerdown',h.screen);assert.equal(view.controls.enabled,false,'scene_tools begins terrain handle gesture');
  fire('pointerup',h.screen);
  const card=descendants(shell).find(n=>n.id==='terrain-card');
  const rows=descendants(card).filter(n=>n.tag==='details'&&n.dataset.corner!==undefined);
  assert.deepEqual(rows.map(row=>!!row.open),[false,true,false,false]);
  assert.equal(rows[1]['aria-current'],'true');assert.equal(ops.length,before,'production corner click saves nothing');
});
await test('real_flush_wall_and_stair_apron_hits',async()=>{
  const {buildYard}=await import(file('static/twin/twin_yard.js'));
  const pad=plan.site.terraces[0];
  pad.edges=[{edge:'slope'},{edge:'sharp',wall:{material:'block',thickness_in:8,above_in:0}},
    {edge:'sharp',stair:{riser_in:7,tread_in:12,treads:true}},{edge:'slope'}];
  const {group}=await buildYard(plan,kit,'low');view.groups.site.add(group);
  const camera=view.cameraState();
  const aim=(p,height,offset)=>view.setCameraState({position:[(p[0]+offset[0])*.3048,(height+Math.tan(40*Math.PI/180)*20)*.3048,-(p[1]+offset[1])*.3048],target:[p[0]*.3048,height*.3048,-p[1]*.3048]});
  try {
    for(const [name,p,height,edge,offset] of [
      ['flush wall top',[24.8,20],2,1,[20,0]],
      ['upper wall outer face',[25.04,20],1.85,1,[20,0]],
      ['top stair tread within apron',[20,25.3],2,2,[0,20]],
      ['middle of pad',[20,20],2,undefined,[20,0]],
    ]) {
      aim(p,height,offset);
      const hit=terrain.padHits(...pixel(p,height)).find(h=>h.id===pad.id);
      assert.ok(hit,name+' hits pad');assert.equal(hit.edge,edge,name+' focuses only real edge geometry');
      const point=new THREE.Vector3(p[0]*.3048,height*.3048,-p[1]*.3048);
      assert.ok(Math.abs(hit.distance-view.camera.position.distanceTo(point))<1e-4,name+' reaches intended surface');
    }
  } finally {group.removeFromParent();view.setCameraState(camera);}
});
await test('pad_edge_mesh_distance_visibility_and_picker_focus',async()=>{
  const mesh=new THREE.Mesh(new THREE.BoxGeometry(2,.2,2),new THREE.MeshBasicMaterial());
  mesh.position.set(20,4,-20);
  mesh.userData={yardPart:'retaining_walls',kind:'retaining_wall',pieceId:'pick-pad',bakePart:'edge:2:tread'};
  view.groups.site.add(mesh);const p=pixel([20,20],2);
  let hit=terrain.padHits(...p).find(h=>h.id==='pick-pad');
  assert.equal(hit.edge,2,'nearer edge mesh wins over pad plane');
  fire('pointerdown',p);fire('pointerup',p);
  const card=descendants(shell).find(n=>n.id==='terrain-card');
  assert.equal(descendants(card).find(n=>n.tag==='details'&&n.open).dataset.edge,'2');
  mesh.visible=false;hit=terrain.padHits(...p).find(h=>h.id==='pick-pad');assert.equal(hit.edge,undefined,'invisible mesh leaves plane hit');
  mesh.visible=true;mesh.position.y=0;hit=terrain.padHits(...p).find(h=>h.id==='pick-pad');assert.equal(hit.edge,undefined,'nearer plane wins over mesh');
  const hidden=view.isPieceHidden,pickable=view.isPiecePickable;
  view.isPieceHidden=()=>true;assert.equal(terrain.padHits(...p).length,0);
  view.isPieceHidden=()=>false;view.isPiecePickable=()=>false;assert.equal(terrain.padHits(...p).length,0);
  view.isPieceHidden=hidden;view.isPiecePickable=pickable;
  mesh.removeFromParent();mesh.geometry.dispose();mesh.material.dispose();
});
await test('armed_pad_drawing_keeps_its_press',async()=>{
  terrain.startDrawing('terraces');const p=pixel([30,30]);fire('pointerdown',p);
  assert.equal(view.controls.enabled,false);fire('pointerup',p);assert.equal(view.controls.enabled,true);
  assert.equal(terrain.handles().length,0);assert.equal(ops.length,0);
});
await test('sloped_concave_pad_surface_distance',async()=>{
 const pad=plan.site.terraces[0],saved=structuredClone(pad),camera=view.cameraState();
 Object.assign(pad,{polygon:[[10,10],[26,10],[26,16],[16,16],[16,24],[10,24]],height:-2,
  rise_ft:[0,1,4,2,.5,3],blends:[2,4,3,6,8,4]});delete pad.edges;
 const {padSurfaceAt}=await import(file('static/twin/pad_surface.js'));
 try {
  for(const p of [[12,12],[22,13],[13,21]])for(const offset of [[20,20,20],[-20,4,-20],[0,30,.01]]){
   const height=padSurfaceAt(pad,...p),top=new THREE.Vector3(p[0]*.3048,height*.3048,-p[1]*.3048);
   view.setCameraState({position:[top.x+offset[0]*.3048,top.y+offset[1]*.3048,top.z+offset[2]*.3048],target:top.toArray()});
   const hit=terrain.padHits(...pixel(p,height)).find(h=>h.id===pad.id);
   assert.ok(hit,'surface hit '+JSON.stringify({p,offset}));
   const [x,y,z]=hit.point;
   assert.ok(Math.abs(y/.3048-padSurfaceAt(pad,x/.3048,-z/.3048))<1e-5,'hit lies on the sloped surface');
   assert.ok(hit.distance<=view.camera.position.distanceTo(top)+1e-4,'the nearest hill can occlude the aimed point');
  }
 } finally {for(const k of Object.keys(pad))delete pad[k];Object.assign(pad,saved);view.setCameraState(camera);terrain.cancel();}
});
await test('sloped_pad_pick_and_corner_insert_remove_arrays',async()=>{
 const pad=plan.site.terraces[0],saved=structuredClone(pad),camera=view.cameraState();
 Object.assign(pad,{height:-8,rise_ft:[10,12,14,12],blends:[2,4,8,6]});
 try {
  const {padSurfaceAt}=await import(file('static/twin/pad_surface.js'));
  view.setCameraState({position:[40*.3048,20*.3048,5*.3048],target:[20*.3048,4*.3048,-20*.3048]});
  const height=padSurfaceAt(pad,20,20),hit=terrain.padHits(...pixel([20,20],height)).find(h=>h.id===pad.id);
  assert.ok(hit,'surface above base-height plane is pickable');
  assert.ok(Math.abs(hit.distance-view.camera.position.distanceTo(new THREE.Vector3(20*.3048,height*.3048,-20*.3048)))<1e-4);
  view.setCameraState(camera);
  terrain.choose('terraces',pad.id);let h=terrain.handles().find(h=>h.insert&&h.index===0);
  fire('pointerdown',h.screen);fire('pointerup',h.screen);await tick();
  assert.deepEqual(ops.at(-1).rise_ft,[10,11,12,14,12]);
  assert.deepEqual(ops.at(-1).blends,[2,3,4,8,6]);
  assert.equal(ops.at(-1).polygon.length,5);assert.equal(ops.at(-1).edges.length,5);
  h=terrain.handles().find(h=>!h.insert&&h.index===1);
  fire('pointerdown',h.screen,{altKey:true});fire('pointerup',h.screen,{altKey:true});await tick();
  assert.deepEqual(ops.at(-1).rise_ft,[10,12,14,12]);assert.deepEqual(ops.at(-1).blends,[2,4,8,6]);
  assert.equal(ops.at(-1).polygon.length,4);assert.equal(ops.at(-1).edges.length,4);
  pad.rise_ft=[0,3,2,1];
  view.setCameraState({position:[40*.3048,20*.3048,5*.3048],target:[20*.3048,-6*.3048,-20*.3048]});
  terrain.choose('terraces',pad.id);
  h=terrain.handles().find(h=>!h.insert&&h.index===1);
  const beforeDrag=structuredClone(pad.polygon);
  const onPlane=(screen,height)=>{
   const r=new THREE.Raycaster(),at=new THREE.Vector3();
   r.setFromCamera(new THREE.Vector2(screen[0]/720-1,1-screen[1]/450),view.camera);
   r.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),-height*.3048),at);
   return [at.x/.3048,-at.z/.3048];
  };
  const movedScreen=[h.screen[0]+20,h.screen[1]],cornerHeight=pad.height+3;
  const dragStart=onPlane(h.screen,cornerHeight),dragEnd=onPlane(movedScreen,cornerHeight);
  fire('pointerdown',h.screen,{shiftKey:true});
  fire('pointermove',movedScreen,{shiftKey:true});
  const movedCorner=terrain.handles().find(h=>!h.insert&&h.index===1).at;
  for(let j=0;j<2;j++)assert.ok(Math.abs(movedCorner[j]-(beforeDrag[1][j]+dragEnd[j]-dragStart[j]))<1e-6,'corner drag uses its raised plane');
  fire('pointermove',h.screen,{shiftKey:true});fire('pointerup',h.screen,{shiftKey:true});await tick();
  for(let i=0;i<beforeDrag.length;i++)for(let j=0;j<2;j++)
   assert.ok(Math.abs(pad.polygon[i][j]-beforeDrag[i][j])<1e-6,'raised corner returned to its screen point must not move');
  // The apron follows the edge height; never evaluate concave MVC outside.
  view.setCameraState({position:[20*.3048,40*.3048,-14.5*.3048],target:[20*.3048,0,-14.5*.3048]});
  const apronHeight=pad.height+1.5;
  const apron=terrain.padHits(...pixel([20,14.5],apronHeight)).find(h=>h.id===pad.id);
  assert.ok(apron&&!apron.inside,'sloped pad retains the flat 0.6 ft edge tolerance');
  assert.ok(Math.abs(apron.point[1]/.3048-apronHeight)<1e-6,'apron height interpolates the edge');
  assert.ok(!terrain.padHits(...pixel([20,14.39],apronHeight)).some(h=>h.id===pad.id),'outside the apron still misses');
 } finally {for(const k of Object.keys(pad))delete pad[k];Object.assign(pad,saved);view.setCameraState(camera);terrain.cancel();}
});
await test('alt_pad_drag_navigates_but_alt_click_still_removes_a_corner',async()=>{
  terrain.choose('terraces','pick-pad',{edge:2});let p=terrain.handles()[0].screen;const before=ops.length,shape=structuredClone(plan.site.terraces[0]);
  fire('pointerdown',p,{altKey:true});assert.equal(view.controls.enabled,true);
  fire('pointermove',[p[0]+20,p[1]],{altKey:true});fire('pointermove',p,{altKey:true});fire('pointerup',p,{altKey:true});await tick();
  assert.equal(ops.length,before);assert.deepEqual(plan.site.terraces[0],shape);
  p=terrain.handles()[0].screen;fire('pointerdown',p,{altKey:true});assert.equal(ops.length,before,'removal waits for a click release');
  fire('pointerup',p,{altKey:true});await tick();assert.equal(ops.length,before+1);assert.equal(ops.at(-1).op,'update_pad');
  assert.equal(plan.site.terraces[0].polygon.length,3);assert.equal(view.controls.enabled,true);
  const card=descendants(shell).find(n=>n.id==='terrain-card');
  assert.ok(descendants(card).filter(n=>n.tag==='details').every(n=>!n.open),'changed corner count clears focus');
});
abort.abort();view.dispose();console.log(`${passed}/${passed+failed} pad picking tests passed`);if(failed)process.exitCode=1;
"""


def run():
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    with tempfile.TemporaryDirectory(prefix='chauffeur_ground_tools_') as directory:
        driver, data = Path(directory) / 'driver.mjs', Path(directory) / 'input.json'
        data.write_text(json.dumps({'root': ROOT.as_posix(), 'flat': {}, 'kit': kit}), encoding='utf-8')
        errors = []
        for source in (PICKING_DRIVER, DRIVER):
            driver.write_text(source, encoding='utf-8')
            result = subprocess.run([shutil.which('node'), str(driver), str(data)], capture_output=True, text=True, timeout=300)
            print(result.stdout, end='')
            if result.returncode:
                errors.append(result.stderr)
        assert not errors, '\n'.join(errors)


if __name__ == '__main__':
    run()
