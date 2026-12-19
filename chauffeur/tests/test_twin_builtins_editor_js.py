"""Built-in paths through the mounted editor."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_porch_posts_editor_js import DRIVER as POSTS_DRIVER

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DRIVER = POSTS_DRIVER.split('// ---------------------------------------------------------------------------\n// 1.')[0] + r"""
location.search='?test=1&tier=high';
const roomPlan=()=>structuredClone(input.roomPlan);
const withRun=(elements=[{type:'base'}],at=8)=>{const p=roomPlan();p.buildings[0].runs=[{id:'run:0',host:{wall:'middle',side:'left'},at,elements}];return p;};
const card=()=>document.getElementById('piece-card');
const change=async(label,value)=>{const el=card().querySelector(`[aria-label="${label}"]`);assert.ok(el,label);if(el.type==='checkbox')el.checked=value;else el.value=String(value);fire(el,'change');await flush();};
const press=async(text,host=card())=>{const b=[...host.querySelectorAll('button')].find(b=>b.textContent===text);assert.ok(b,text);fire(b,'click');await flush();};
await test('Built-in tool offers alcoves only with a fireplace, adds preset as one undo step and Escape cancels picker',async()=>{
 const p=roomPlan();
 const h=await mountRealEditor(p);let draw;try{
  const menu=document.createElement('details');menu.id='editor-structure-menu';const summary=document.createElement('summary');
  menu.append(summary,document.getElementById('rail-add-built-in'));document.body.append(menu);
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
  const wall=()=>h.getPlan().buildings[0].walls.find(w=>w.id==='middle');
  draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,visibility:h.visibility,
   panel:{message(){}},gesture:fn=>fn(),
   op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());h.tools.refresh();},
   surfaceAt:()=>({kind:'wall',piece:wall(),building:h.getPlan().buildings[0],side:'left',point:[10,8,4]})});
  const clickWall=async()=>{
   document.getElementById('rail-add-built-in').click();await flush();
   assert.equal(summary.getAttribute('aria-pressed'),'true');
   const [clientX,clientY]=h.view.screenOfFloor(10,8,'demo:ground');
   draw.pointerDown({pointerId:9,clientX,clientY});draw.pointerUp({pointerId:9,clientX,clientY},false);await flush();
  };
  await clickWall();
  const picker=()=>document.querySelector('#built-in-preset-picker');
  assert.ok(picker(),'preset picker opens');
  assert.equal(picker().getAttribute('role'),'menu');
  assert.equal(picker().getAttribute('aria-labelledby'),'built-in-preset-title');
  assert.equal(picker().getAttribute('aria-label'),null);
  const heading=picker().querySelector('#built-in-preset-title');
  assert.ok(heading&&heading.getAttribute('role')==='presentation');
  const names=()=>[...picker().querySelectorAll('button')].map(b=>b.textContent);
  assert.deepEqual(names(),['Bookcase wall','Mudroom bench','Laundry wall','Nook bench','Window seat','Desk','Hook rail']);
  fire(document.body,'keydown',{key:'Escape'});await flush();
  assert.equal(picker(),null,'Escape cancels the picker');assert.equal(h.ops.length,0);
  assert.equal(document.activeElement,document.getElementById('rail-add-built-in'),'Escape restores focus to Built-in button');
  // Outside pointerdown closes the picker and cancels the pending wall.
  await clickWall();
  assert.ok(picker(),'picker reopens');
  fire(document.body,'pointerdown',{pointerId:11});await flush();
  assert.equal(picker(),null,'outside pointerdown closes picker');
  assert.equal(document.getElementById('draw-note').textContent,'Click a wall inside a room where the built-in goes.');
  assert.equal(h.ops.length,0);
  // Direct canvas pointerDown while picker is open closes it without re-opening on release.
  await clickWall();
  assert.ok(picker());
  const [cx,cy]=h.view.screenOfFloor(10,8,'demo:ground');
  draw.pointerDown({pointerId:12,clientX:cx,clientY:cy});draw.pointerUp({pointerId:12,clientX:cx,clientY:cy},false);await flush();
  assert.equal(picker(),null,'canvas pointerDown dismisses picker without reopening');
  assert.equal(h.ops.length,0);
  // Trusted events run a microtask checkpoint between document capture and
  // the canvas listener. The closing press must still be swallowed then.
  await clickWall();assert.ok(picker());
  const closing=makeEvent('pointerdown',{pointerId:13,clientX:cx,clientY:cy});
  document.body.dispatchEvent(closing);await Promise.resolve();
  assert.equal(picker(),null);
  draw.pointerDown(closing);draw.pointerUp({...closing,type:'pointerup'},false);await flush();
  assert.equal(picker(),null,'microtasks cannot clear the dismissed-press marker');assert.equal(h.ops.length,0);
  // Add a fireplace on the face: Fireplace alcoves now appears and adds two runs in one op.
  const withFp=roomPlan();withFp.buildings[0].fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8}];
  await h.setPlan(withFp);h.tools.refresh();
  await clickWall();
  assert.deepEqual(names(),['Bookcase wall','Fireplace alcoves','Mudroom bench','Laundry wall','Nook bench','Window seat','Desk','Hook rail']);
  await press('Fireplace alcoves',picker());
  assert.equal(picker(),null);assert.equal(h.ops.length,1,'single undo step for two runs');
  assert.equal(document.activeElement,document.getElementById('rail-add-built-in'),'picking a preset restores focus to Built-in button');
  assert.equal(h.ops[0].op,'add_run');assert.equal(h.ops[0].kind,'built_in');assert.equal(h.ops[0].preset,'fireplace_alcoves');
  assert.equal(h.getPlan().buildings[0].runs.length,2);
  assert.equal(h.tools.selected().pieceId,'run:0','selects the first added run');
 }finally{draw?.cancel();h.dispose();}
});
for(const side of ['left','right']){
await test(`Built-in tool clamps non-fill presets to the ${side} face and preserves window seat centring`,async()=>{
 const {runFit}=await import(file('static/twin/kitchen_runs.js'));
  const h=await mountRealEditor(roomPlan());let draw;try{
   h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
   const wall=()=>h.getPlan().buildings[0].walls.find(w=>w.id==='middle');
   let point=[10,side==='left'?1.25:14.75,4];
   draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,visibility:h.visibility,
    panel:{message(){}},gesture:fn=>fn(),
    op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());h.tools.refresh();},
    surfaceAt:()=>({kind:'wall',piece:wall(),building:h.getPlan().buildings[0],side,point})});
   const pickPreset=async label=>{
    document.getElementById('rail-add-built-in').click();await flush();
    const [clientX,clientY]=h.view.screenOfFloor(point[0],point[1],'demo:ground');
    draw.pointerDown({pointerId:9,clientX,clientY});draw.pointerUp({pointerId:9,clientX,clientY},false);await flush();
    await press(label,document.querySelector('#built-in-preset-picker'));
   };
   // Mudroom bench (48 in = 4 ft) clicked 1 ft from the right end clamps fully onto the face.
   await pickPreset('Mudroom bench');
   const placed=h.getPlan().buildings[0].runs[0];
   near(h.ops.at(-1).at,side==='left'?4.25:11.75);
   assert.deepEqual(runFit(h.getPlan().buildings[0],placed),[],'clamped mudroom bench has no wall_end issue');
   // Clicking on the already-occupied end drops at so the op falls back to a free span.
   await pickPreset('Mudroom bench');
   assert.equal('at' in h.ops.at(-1),false,'blocked non-fill preset drops at');
   assert.deepEqual(runFit(h.getPlan().buildings[0],h.getPlan().buildings[0].runs[1]),[]);
   // Window seat with a window on the face passes raw click at so builtInPreset centres under the clicked window.
   const withWin=roomPlan();
   withWin.buildings[0].openings=[{id:'win:0',wall:'middle',kind:'window',at:8,width:4,sill:2,head:7}];
   await h.setPlan(withWin);h.tools.refresh();
   point=[10,side==='left'?1.25:14.75,4];
   await pickPreset('Window seat');
   near(h.ops.at(-1).at,point[1]);
   near(h.getPlan().buildings[0].runs[0].at,side==='left'?10:6);
   // Two windows on the face: clicking near the second window seats the run under that window.
   const twoWin=roomPlan();
   twoWin.buildings[0].openings=[
    {id:'win:0',wall:'middle',kind:'window',at:4,width:3,sill:2,head:7},
    {id:'win:1',wall:'middle',kind:'window',at:12,width:3,sill:2,head:7},
   ];
   await h.setPlan(twoWin);h.tools.refresh();
   point=[10,13.5,4];
   await pickPreset('Window seat');
   near(h.ops.at(-1).at,13.5);
   near(h.getPlan().buildings[0].runs[0].at,side==='left'?14:10);
   point=[10,2.5,4];
   await pickPreset('Window seat');
   near(h.ops.at(-1).at,2.5);
   near(h.getPlan().buildings[0].runs[1].at,side==='left'?6:2);
  }finally{draw?.cancel();h.dispose();}
});
}
await test('Built-in card shows built-in types, Auto width, Top, vaulted note, Face frame, slots and cost wording',async()=>{
 const {runSpan}=await import(file('static/twin/kitchen_runs.js'));
 const p=roomPlan(),b=p.buildings[0];
 b.runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:8,fill:true,
  elements:[{type:'bookcase'},{type:'media',width_in:60,upper:{type:'panel'}},{type:'bookcase'}]}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.equal(card().querySelector('section').getAttribute('aria-label'),'Built-in');
  assert.equal(card().querySelector('h3').textContent,'Built-in');
  assert.equal(card().querySelector('[aria-label="Uppers"]'),null);
  assert.equal(card().querySelector('[aria-label="Corner"]'),null);
  const fill=card().querySelector('[aria-label="Fill space"]');assert.ok(fill&&fill.checked);
  assert.ok(card().querySelector('[aria-label="Top"]').value==='ceiling');
  assert.ok(card().querySelector('[aria-label="Face frame"]').checked);
  for(const slot of ['Box','Doors','Top','Back','Seat','Hardware','Appliance'])
   assert.ok(card().querySelector(`[data-material-slot="${slot}"]`),slot);
  assert.equal(card().querySelector('[data-material-slot="Counter"]'),null);
  const cost=card().querySelector('[data-run-cost]');
  assert.ok(cost.textContent.includes('for all kitchens, islands and built-ins in the house'),cost.textContent);
  // Bookcase has only none upper -> upper control hidden; media has upper control with built-in uppers.
  assert.equal(card().querySelector('[aria-label="Element 1 upper"]'),null);
  const mediaUpper=card().querySelector('[aria-label="Element 2 upper"]');
  assert.ok(mediaUpper);assert.ok([...mediaUpper.children].some(o=>o.value==='lockers')&&[...mediaUpper.children].some(o=>o.value==='stacked'));
  // Element 1 has no width_in -> Auto shown once in placeholder from runSpan, no repeated <small>.
  const span=runSpan(h.getPlan().buildings[0],h.getPlan().buildings[0].runs[0]);
  const w1=card().querySelector('[aria-label="Element 1 width (in)"]');
  assert.equal(w1.value,'');assert.equal(w1.placeholder,`Auto (${Math.round(span.widths_in[0]*10)/10} in)`);
  assert.equal(card().querySelector('[data-run-auto]'),null,'no repeated Auto small tag');
  // Typing a width sets it; clearing it returns it to shared.
  await change('Element 1 width (in)','30');assert.equal(h.ops.at(-1).elements[0].width_in,30);
  await change('Element 1 width (in)','');assert.equal('width_in' in h.ops.at(-1).elements[0],false);
  // Top switch to fixed height and Face frame toggle.
  await change('Top','custom');assert.equal(typeof h.ops.at(-1).top,'object');
  await change('Top height (in)',84);assert.equal(h.ops.at(-1).top.height_in,84);
  await change('Face frame',false);assert.equal(h.ops.at(-1).style.face_frame,false);
  // Vaulted room adds "Top follows the roof here" when Top is ceiling.
  await change('Top','ceiling');
  const vaulted=structuredClone(h.getPlan());vaulted.buildings[0].rooms.find(r=>r.id==='left').flat_ceiling=false;
  await h.setPlan(vaulted);h.tools.refresh();
  assert.ok(card().textContent.includes('Top follows the roof here'));
 }finally{h.dispose();}
});
await test('Turning Fill space off writes start at and shared element widths rounded down to 0.5 in and clamped',async()=>{
 const {runSpan,runFit}=await import(file('static/twin/kitchen_runs.js'));
 // Span [0.25, 10.97] = 10.72 ft = 128.64 in; media 60 in -> shared bookcases 34.32 in -> rounded down to 34 in.
 const p=roomPlan(),b=p.buildings[0];
 b.openings=[{id:'d:0',wall:'middle',kind:'door',at:12.47,width:3,sill:0,head:7}];
 b.runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:5,fill:true,
  elements:[{type:'bookcase'},{type:'media',width_in:60,upper:{type:'panel'}},{type:'bookcase'}]}];
 const origSpan=runSpan(b,b.runs[0]);
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Fill space',false);
  const op=h.ops.at(-1);
  assert.equal(op.op,'update_run');assert.equal(op.fill,false);
  near(op.at,origSpan.hi_ft);
  assert.deepEqual(op.elements.map(e=>e.width_in),[34,60,34]);
  const afterB=h.getPlan().buildings[0],afterRun=afterB.runs[0],afterSpan=runSpan(afterB,afterRun);
  assert.deepEqual(runFit(afterB,afterRun),[],'fill off produces no fit issues');
  assert.ok(afterSpan.lo_ft>=origSpan.lo_ft-1e-6&&afterSpan.hi_ft<=origSpan.hi_ft+1e-6,'covered span sits inside original filled span');
  // Right-side fill off uses lo_ft as start at and keeps covered span inside the original filled span.
  const rightP=roomPlan(),rb=rightP.buildings[0];
  rb.openings=[{id:'d:0',wall:'middle',kind:'door',at:12.47,width:3,sill:0,head:7}];
  rb.runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'right'},at:5,fill:true,
   elements:[{type:'bookcase'},{type:'media',width_in:60,upper:{type:'panel'}},{type:'bookcase'}]}];
  const rightOrig=runSpan(rb,rb.runs[0]);
  await h.setPlan(rightP);h.tools.refresh();h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Fill space',false);
  near(h.ops.at(-1).at,rightOrig.lo_ft);
  assert.deepEqual(h.ops.at(-1).elements.map(e=>e.width_in),[34,60,34]);
  const rAfterB=h.getPlan().buildings[0],rAfterSpan=runSpan(rAfterB,rAfterB.runs[0]);
  assert.deepEqual(runFit(rAfterB,rAfterB.runs[0]),[],'right-side fill off produces no fit issues');
  assert.ok(rAfterSpan.lo_ft>=rightOrig.lo_ft-1e-6&&rAfterSpan.hi_ft<=rightOrig.hi_ft+1e-6);
  // Full 15.5 ft span (186 in) -> shared bookcases 63 in -> clamped to bookcase max 48 in.
  const wide=roomPlan();
  wide.buildings[0].runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:8,fill:true,
   elements:[{type:'bookcase'},{type:'media',width_in:60,upper:{type:'panel'}},{type:'bookcase'}]}];
  const wideOrig=runSpan(wide.buildings[0],wide.buildings[0].runs[0]);
  await h.setPlan(wide);h.tools.refresh();h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Fill space',false);
  near(h.ops.at(-1).at,wideOrig.hi_ft);
  assert.deepEqual(h.ops.at(-1).elements.map(e=>e.width_in),[48,60,48]);
  const wideAfterB=h.getPlan().buildings[0],wideAfterSpan=runSpan(wideAfterB,wideAfterB.runs[0]);
  assert.deepEqual(runFit(wideAfterB,wideAfterB.runs[0]),[]);
  assert.ok(wideAfterSpan.lo_ft>=wideOrig.lo_ft-1e-6&&wideAfterSpan.hi_ft<=wideOrig.hi_ft+1e-6);
  // Tiny span clamps shared elements to their minimums, including 54 in for side_by_side laundry.
  const tight=roomPlan();
  tight.buildings[0].fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8,width_ft:6}];
  tight.buildings[0].runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:8,fill:true,
   elements:[{type:'bookcase'},{type:'laundry',variant:'side_by_side'}]}];
  await h.setPlan(tight);h.tools.refresh();h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Fill space',false);
  near(h.ops.at(-1).at,8);
  assert.deepEqual(h.ops.at(-1).elements.map(e=>e.width_in),[12,54]);
  // Fireplace alcove on the high side (span [11, 15.75]) anchors at the fireplace end (lo=11) when Fill turns off.
  const alcove=roomPlan();
  alcove.buildings[0].fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8,width_ft:6}];
  alcove.buildings[0].runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:13,fill:true,
   elements:[{type:'cabinet'}]}];
  await h.setPlan(alcove);h.tools.refresh();h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Fill space',false);
  // Span is 4.75 ft = 57 in -> clamped to cabinet max 48 in = 4 ft; anchored at lo=11 -> at = 11 + 4 = 15 (covers [11, 15], snug to breast).
  near(h.ops.at(-1).at,15);
  assert.deepEqual(h.ops.at(-1).elements.map(e=>e.width_in),[48]);
 }finally{h.dispose();}
});
await test('Laundry variant switch drops upper for stacked and raises width to 54 for side_by_side',async()=>{
 const p=roomPlan(),b=p.buildings[0];
 b.runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:10,
  elements:[{type:'laundry',width_in:60,variant:'side_by_side',upper:{type:'cabinet'}}]}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.ok(card().querySelector('[aria-label="Element 1 upper"]'));
  await change('Element 1 variant','stacked');
  assert.equal(h.ops.at(-1).elements[0].variant,'stacked');
  assert.equal(h.ops.at(-1).elements[0].upper?.type??'none','none');
  assert.equal(card().querySelector('[aria-label="Element 1 upper"]'),null);
  await change('Element 1 width (in)',30);assert.equal(h.ops.at(-1).elements[0].width_in,30);
  await change('Element 1 variant','side_by_side');
  assert.equal(h.ops.at(-1).elements[0].variant,'side_by_side');
  assert.equal(h.ops.at(-1).elements[0].width_in,54);
  const variants=card().querySelector('[aria-label="Element 1 variant"]');
  assert.deepEqual([...variants.children].map(o=>[o.value,o.textContent]),[['side_by_side','Side by side'],['stacked','Stacked'],['single','Single unit']]);
  await change('Element 1 variant','single');
  assert.equal(h.ops.at(-1).elements[0].width_in,27,'single snaps an out-of-range opening');
  let width=card().querySelector('[aria-label="Element 1 width (in)"]');
  assert.equal(width.min,'24');assert.equal(width.max,'36');
  await change('Element 1 width (in)',32);
  await change('Element 1 variant','stacked');
  await change('Element 1 variant','single');
  assert.equal(h.ops.at(-1).elements[0].width_in,32,'single keeps an opening in range');
 }finally{h.dispose();}
});
await test('Single laundry Auto and Fill off retain opening inches and label its footprint',async()=>{
 const {runSpan}=await import(file('static/twin/kitchen_runs.js'));
 const p=roomPlan(),b=p.buildings[0],r={id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:8,fill:true,elements:[{type:'laundry',variant:'single'}]};b.runs=[r];
 const span=runSpan(b,r),fixed=((span.hi_ft-span.lo_ft)*12-28.5)/2;
 r.elements.push({type:'filler',width_in:fixed},{type:'filler',width_in:fixed});
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.equal(card().querySelector('[aria-label="Element 1 width (in)"]').placeholder,'Auto (27 in)');
  assert.ok(card().querySelector('[data-run-element="0"]').textContent.includes('28.5 in with panels'));
  await change('Fill space',false);
  assert.equal(h.ops.at(-1).elements[0].width_in,27,'panels are subtracted before saving the opening');
 }finally{h.dispose();}
});
await test('Scene Built-in row, search, crumbs, locked hint, single and multi-delete wording',async()=>{
 const p=roomPlan(),b=p.buildings[0];
 b.runs=[
  {id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:6,elements:[{type:'bookcase',width_in:30}]},
  {id:'run:1',kind:'built_in',host:{wall:'middle',side:'left'},at:12,elements:[{type:'seat',width_in:48}]},
 ];
 const h=await mountRealEditor(p);try{
  const {propertyPath}=await import(file('static/twin/editor/dock.js'));
  assert.deepEqual(propertyPath(findPiece(h.getPlan(),'run:0','demo')).crumbs,['left','Built-in']);
  const {selectionSummary}=await import(file('static/twin/editor/selection_card.js'));
  const summary=selectionSummary(h.getPlan(),[{pieceId:'run:0',buildingId:'demo'}])[0];
  assert.equal(summary.kind,'built_in');assert.equal(summary.label,'built-in');assert.ok(summary.text.startsWith('1 built-in'));
  const rows=sceneRows(h.getPlan()),row=rows.find(r=>r.id==='run:0');
  assert.equal(row.name,'Built-in');assert.equal(row.parent.id,'left');
  const {sceneSearch}=await import(file('static/twin/editor/scene_tree.js'));
  for(const word of ['built-in','bookcase','bench','shelves','laundry','desk'])
   assert.ok(sceneSearch(rows,word).matches.has(row.key),word);
  h.visibility.lock('left');h.view.pickAll=()=>[{id:'run:0',kind:'run',building:'demo'}];h.view.pick=()=>null;
  h.clickCanvas(400,400);await flush();
  assert.match(document.getElementById('editor-status').textContent,/This built-in is locked/);
  h.visibility.unlock('left');
  // Multi-delete two built-ins says "built-ins".
  h.tools.selectionStore.set(b.runs.map(r=>({pieceId:r.id,buildingId:'demo',kind:'run'})));
  fire(document.body,'keydown',{key:'Delete'});await flush();
  assert.equal(h.confirms.at(-1)[0],'Delete 2 selected built-ins?');
  // Multi-delete mix of kitchen and built-in says "pieces".
  const mix=roomPlan();
  mix.buildings[0].runs=[
   {id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:6,elements:[{type:'bookcase',width_in:30}]},
   {id:'run:1',kind:'kitchen',host:{wall:'middle',side:'left'},at:12,elements:[{type:'base',width_in:24}]},
  ];
  await h.setPlan(mix);h.tools.refresh();
  h.tools.selectionStore.set(mix.buildings[0].runs.map(r=>({pieceId:r.id,buildingId:'demo',kind:'run'})));
  fire(document.body,'keydown',{key:'Delete'});await flush();
  assert.equal(h.confirms.at(-1)[0],'Delete 2 selected pieces?');
  // Single delete built-in wording.
  const single=roomPlan();
  single.buildings[0].runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:6,elements:[{type:'bookcase',width_in:30}]}];
  await h.setPlan(single);h.tools.refresh();
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await press('Delete');
  assert.deepEqual(h.confirms.at(-1),['Delete this built-in?','Undo restores the built-in.','Delete','Cancel']);
 }finally{h.dispose();}
});
await test('Fill run with no free span draws nothing but is selectable from scene tree and shows fill issue',async()=>{
 const p=roomPlan(),b=p.buildings[0];
 b.fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8,width_ft:6}];
 b.runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:8,fill:true,elements:[{type:'cabinet'}]}];
 const h=await mountRealEditor(p);try{
  const stats=h.view.kitchenStats('demo','run:0');
  assert.equal(stats.triangles,0,'unpickable fill run draws nothing');
  // Expand tree to the Built-in row and click it.
  const tree=document.getElementById('scene-tree');
  const expand=id=>{const row=tree.querySelector(`[data-scene-id="${id}"]`);const btn=row?.querySelector('[data-row-disclosure]');if(btn&&btn.getAttribute('aria-expanded')==='false')fire(btn,'click');};
  expand('demo');expand('ground');expand('left');
  const runRow=tree.querySelector('[data-scene-id="run:0"]');assert.ok(runRow,'fill run row exists in tree');
  assert.equal(runRow.getAttribute('aria-label'),'Built-in');
  fire(runRow.querySelector('[data-scene-select]'),'click');await flush();
  assert.equal(h.tools.selected().pieceId,'run:0');
  const fit=card().querySelector('[data-run-fit]');
  assert.ok(fit.textContent.includes('No free span'),fit.textContent);
  assert.ok(fit.querySelector('[data-danger]'));
  // Owner can delete it from the card.
  await press('Delete');assert.equal(h.getPlan().buildings[0].runs.length,0);
 }finally{h.dispose();}
});
finish();
"""

if __name__ == '__main__':
    from test_twin_runs_contract import joined_building
    from test_twin_room_fireplaces_contract import building
    from services import twin_model, twin_model_bridge as bridge, twin_model_ops
    model = twin_model.normalize(dict(schema=twin_model.SCHEMA, units='ft', site={}, buildings=[building()]))[0]
    plan = bridge.flatten(model)
    joined_plan=bridge.flatten(twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[joined_building()]))[0])
    model = twin_model_ops.apply(model, dict(op='add_run', building='demo', wall='middle', side='left', at=8, elements=[dict(type='base')]))[0]
    server_plan = bridge.flatten(twin_model_ops.apply(model, dict(op='update_run', building='demo', run='run:0', at=9.125))[0])
    kit = json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8')); kit['manifest'] = {}
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(),roomPlan=plan,joinedPlan=joined_plan,serverPlan=server_plan,patioPlan=plan,household={},kit=kit), timeout=120)
    if code:
        print(output)
    else:
        # Three dumps entire geometries for each bad bound. Keep successful
        # runs readable while still reporting every diagnostic's count; failed
        # assertions retain the complete output above.
        print('\n'.join(line for line in output.splitlines() if line.startswith('  ok ') or line.endswith('passed')))
        warnings = output.count('Computed min/max have NaN')
        if warnings:
            print(f'  warning: {warnings} Three NaN-bound diagnostics during default-run generation')
    sys.exit(code or (1 if 'Computed min/max have NaN' in output else 0))
