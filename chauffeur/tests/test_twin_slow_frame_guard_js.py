"""Slow-frame guard numbers, real DOM actions and mounted render-loop seams in Node."""
import json
import sys
from twin_editor_dom import PRELUDE, run_node
from test_twin_editor_ortho_js import BASE_DRIVER, ROOT

DRIVER = PRELUDE + r"""
const {createSlowFrameDetector,lawnCostKey,estimateLawnDensity,rankCosts,mountSlowFrameGuard}=
 await import(file('static/twin/editor/slow_frame_guard.js'));
const flags={busy:false,visible:true};
const slow=(d,start=0,end=3000)=>{let hits=0;for(let t=start;t<=end;t+=125)hits+=+d.frame(t,flags);return hits;};
await test('slideshow_frames_count_but_suspend_gaps_reset',()=>{
 const d=createSlowFrameDetector();assert.equal(d.frame(0,flags),false);
 assert.equal(d.frame(1500,flags),false);assert.equal(d.frame(3000,flags),true);
 d.reset();slow(d,0,2500);assert.equal(d.frame(12500,flags),false);
 assert.equal(slow(d,12625,15375),0);assert.equal(d.frame(15500,flags),true);
});
await test('fast_to_slow_uses_one_short_smoothing_span',()=>{
 const d=createSlowFrameDetector();
 for(let t=0;t<=3000;t+=1000/60)assert.equal(d.frame(t,flags),false);
 let hit=null;
 for(let t=3125;t<=9000;t+=125)if(d.frame(t,flags)){hit=t-3000;break;}
 assert.ok(hit>=3000&&hit<=3800,`drop triggered after ${hit} ms`);
});
await test('one_post_grace_hitch_then_eleven_fps_never_triggers',()=>{
 const d=createSlowFrameDetector();d.frame(0,{...flags,busy:true});
 d.frame(125,flags);d.frame(1125,flags);d.frame(1925,flags);
 for(let i=1;i<=44;i++)assert.equal(d.frame(1925+i*1000/11,flags),false);
});
await test('fresh_nine_fps_triggers_at_about_three_seconds',()=>{
 const d=createSlowFrameDetector();let hit=null;
 for(let i=0;i<40;i++)if(d.frame(i*1000/9,flags)){hit=i*1000/9;break;}
 assert.ok(hit>=3000&&hit<=3250,`fresh 9 fps triggered at ${hit} ms`);
});
await test('smoothing_span_is_required_before_judging',()=>{
 const d=createSlowFrameDetector({windowMs:250});
 for(let t=0;t<750;t+=125)assert.equal(d.frame(t,flags),false);
});
let d=createSlowFrameDetector();assert.equal(slow(d,0,2875),0);assert.equal(d.frame(3000,flags),true);
assert.equal(d.frame(3125,flags),false);d.reset();assert.equal(slow(d),1);
d=createSlowFrameDetector();for(let i=0;i<100;i++)assert.equal(d.frame(i*1000/11,flags),false);
for(const block of [{busy:true,visible:true},{busy:false,visible:false}]) {
 d=createSlowFrameDetector();slow(d,0,2500);assert.equal(d.frame(2625,block),false);
 for(let t=2750;t<6750;t+=125)assert.equal(d.frame(t,flags),false,'reset and one second grace');
 assert.equal(d.frame(6750,flags),true);
}
d=createSlowFrameDetector();slow(d,0,2500);assert.equal(d.frame(12500,flags),false);
assert.equal(slow(d,12625,15375),0);assert.equal(d.frame(15500,flags),true);
// A short hitch followed by sustained fast drawing must not trigger.
d=createSlowFrameDetector();d.frame(0,flags);d.frame(500,flags);
for(let t=516;t<6000;t+=16)assert.equal(d.frame(t,flags),false);
assert.equal(estimateLawnDensity({frameMs:120,lawnTriangles:300,totalTriangles:300,density:600}),170);
assert.equal(estimateLawnDensity({frameMs:120,lawnTriangles:240,totalTriangles:300,density:600}),58);
assert.equal(estimateLawnDensity({frameMs:120,lawnTriangles:150,totalTriangles:300,density:600}),25);
assert.equal(estimateLawnDensity({frameMs:120,lawnTriangles:20,totalTriangles:100,density:600}),null);
assert.equal(estimateLawnDensity({frameMs:34,lawnTriangles:100,totalTriangles:100,density:600}),null);
assert.equal(estimateLawnDensity({frameMs:120,lawnTriangles:100,totalTriangles:100,density:25}),null);
assert.equal(estimateLawnDensity({frameMs:NaN,lawnTriangles:100,totalTriangles:100,density:600}),null);
const look={blades_per_sqft:600,width_mm:3,blades_near_ft:12,blades_far_ft:140};
for(const [key,value] of Object.entries({blades_per_sqft:700,width_mm:4,blades_near_ft:15,blades_far_ft:200}))
 assert.notEqual(lawnCostKey({...look,[key]:value},'high'),lawnCostKey(look,'high'));
assert.notEqual(lawnCostKey(look,'max'),lawnCostKey(look,'high'));
assert.equal(lawnCostKey({},'high'),lawnCostKey(look,'high'),'effective Auto values');
await test('cost_key_uses_canonical_species_even_with_explicit_width',()=>{
 assert.notEqual(lawnCostKey({...look,type:'fine_fescue'},'high'),lawnCostKey({...look,type:'st_augustine'},'high'));
 for(const [alias,type] of Object.entries({lawn:'kentucky_bluegrass',fine:'fine_fescue',thick:'st_augustine',meadow:'perennial_ryegrass',tall:'tall_fescue'}))
  assert.equal(lawnCostKey({...look,type:alias},'high'),lawnCostKey({...look,type},'high'));
 for(const type of [undefined,'invalid',null])assert.equal(lawnCostKey({...look,type},'high'),lawnCostKey({...look,type:'kentucky_bluegrass'},'high'));
});
const stats={drawCalls:412,triangles:3400000,fps:8},grass={drawnNow:2100000,triangles:3000000,tier:'high'};
assert.deepEqual(rankCosts({grass,stats}),[{id:'lawn',label:'Lawn',detail:'2.1M blades in view'},
 {id:'scene',label:'Scene',detail:'412 draws, 3.4M triangles'}]);
assert.deepEqual(rankCosts({grass:{...grass,triangles:1},stats}).map(x=>x.id),['scene']);
assert.deepEqual(rankCosts({grass:{...grass,triangles:1},kitchens:{draws:5,triangles:1000000},stats}).map(x=>x.id),['kitchens','scene']);
assert.deepEqual(rankCosts({kitchens:{draws:5,triangles:1},stats}).map(x=>x.id),['scene']);
assert.equal(rankCosts({kitchens:{draws:5,triangles:1000000},stats})[0].detail,'5 draws, 1M triangles');
function fixture(edit=true,g=grass,failure=null,kitchens=null) {
 const host=document.createElement('div');document.body.append(host);let timing,pauses=0,resumes=0,opened=0;
 const origin=document.createElement('button');document.body.append(origin);origin.focus();
 const plan={site:{look:{lawn:{...look}}}},ops=[];
 const view={tier:'high',renderer3:{domElement:{parentElement:host}},stats:()=>stats,grassStats:()=>g,kitchenStats:()=>kitchens,
  pauseRendering(){this.renderingPaused=true;pauses++;},resumeRendering(){this.renderingPaused=false;resumes++;},
  onFrameTiming(fn){timing=fn;return ()=>{timing=null;};}};
 const guard=mountSlowFrameGuard({view,getPlan:()=>plan,canEdit:()=>edit,op:async o=>{if(failure)throw new Error(failure);ops.push(o);},openLawnCard:()=>opened++});
 const frames=(start,end)=>{for(let t=start;t<=end;t+=125)timing(t,flags);};
 const buttons=()=>[...host.querySelectorAll('button')];
 const click=async text=>{const button=buttons().find(b=>b.textContent.startsWith(text));assert.ok(button,text);
  const e=makeEvent('click');button.dispatchEvent(e);await Promise.all(e._promises);};
 return {host,origin,plan,ops,view,guard,frames,buttons,click,counts:()=>({pauses,resumes,opened})};
}
let m=fixture();m.frames(0,3000);assert.equal(m.view.renderingPaused,true);
assert.equal(document.activeElement,m.buttons().find(b=>b.textContent==='Resume'),'opening focuses Resume');
assert.match(m.host.textContent,/The picture dropped under 10 frames a second, so drawing is paused\./);
await m.click('Resume');assert.equal(document.activeElement,m.origin,'Resume restores focus');
assert.equal(m.host.children.length,0);m.frames(3125,10000);assert.equal(m.counts().pauses,1);
m.plan.site.look.lawn.width_mm=4;m.frames(10125,14000);assert.equal(m.counts().pauses,2);
await m.click('Lower lawn density to');assert.equal(m.ops.length,1);
assert.deepEqual(m.ops[0],{op:'set_yard_look',part:'lawn',values:{blades_per_sqft:100}});
assert.equal(m.view.renderingPaused,false);m.guard.dispose();m.host.remove();
m=fixture();m.frames(0,3000);await m.click('Open lawn card');assert.equal(m.counts().opened,1);
assert.equal(m.view.renderingPaused,false);m.guard.dispose();m.host.remove();
m=fixture(false);m.frames(0,3000);assert.deepEqual(m.buttons().map(b=>b.textContent),['Resume']);
const escape=makeEvent('keydown',{key:'Escape'});document.dispatchEvent(escape);
assert.equal(escape.defaultPrevented,true);assert.equal(m.view.renderingPaused,false);m.guard.dispose();m.host.remove();
assert.equal(document.activeElement,m.origin,'Escape restores focus');
await test('scene_only_panel_offers_resume_only',()=>{
 const m=fixture(true,null);try {m.frames(0,3000);assert.deepEqual(m.buttons().map(b=>b.textContent),['Resume']);}
 finally {m.guard.dispose();m.host.remove();m.origin.remove();}
});
await test('kitchen_costs_reach_the_paused_panel',()=>{
 const m=fixture(true,null,null,{draws:5,triangles:1000000});try{
  m.frames(0,3000);assert.match(m.host.textContent,/Kitchens and built-ins: 5 draws, 1M triangles/);
  assert.deepEqual(m.buttons().map(b=>b.textContent),['Resume']);
 }finally{m.guard.dispose();m.host.remove();m.origin.remove();}
});
await test('qualifying_lawn_with_no_density_estimate_still_opens_card',async()=>{
 const m=fixture();try {m.plan.site.look.lawn.blades_per_sqft=25;m.frames(0,3000);
  assert.deepEqual(m.buttons().map(b=>b.textContent),['Resume','Open lawn card']);
  await m.click('Open lawn card');assert.equal(m.counts().opened,1);
 } finally {m.guard.dispose();m.host.remove();m.origin.remove();}
});
await test('rejected_density_op_keeps_panel_pause_and_error',async()=>{
 const m=fixture(true,grass,'Density save refused');try {m.frames(0,3000);
  await m.click('Lower lawn density to');assert.match(m.host.textContent,/Density save refused/);
  assert.equal(m.host.children.length,1);assert.equal(m.view.renderingPaused,true);
  assert.equal(m.buttons()[0].disabled,false);assert.equal(m.ops.length,0);
 } finally {m.guard.dispose();m.host.remove();m.origin.remove();}
});
m=fixture(true,null);m.frames(0,3000);
await m.click('Resume');m.frames(3125,10000);assert.equal(m.counts().pauses,1);
stats.triangles*=2;m.frames(10125,14000);assert.equal(m.counts().pauses,2);m.guard.dispose();
assert.equal(m.view.renderingPaused,false,'dispose releases the pause');m.host.remove();
await test('generic_sources_rank_shares_then_draws_and_keep_scene_last',async()=>{
 const {costSources,rankCosts}=await import(file('static/twin/editor/slow_frame_guard.js'));
 const ranked=rankCosts(costSources,{stats:{triangles:1000,drawCalls:40},grass:{drawnNow:100,triangles:300,draws:2},
  plants:{placed:30,drawnNow:20,triangles:400,draws:8},kitchens:{triangles:300,draws:5},look:{},tier:'high'});
 assert.deepEqual(ranked.map(c=>c.id),['plants','kitchens','lawn','scene']);assert.ok(ranked.every(c=>Array.isArray(c.fixes)));
 const custom=()=>({id:'future',label:'Future',share:.9,draws:1,detail:'Future cost',fixes:[]});
 assert.equal(rankCosts([...costSources,custom],{stats:{triangles:1000}})[0].id,'future');
});
await test('plant_fill_estimate_floor_rounding_and_null_cases',async()=>{
 const {estimatePlantFill}=await import(file('static/twin/editor/slow_frame_guard.js'));
 assert.equal(estimatePlantFill({frameMs:120,plantTriangles:100,totalTriangles:100,fill:1}),.3);
 assert.equal(estimatePlantFill({frameMs:120,plantTriangles:80,totalTriangles:100,fill:.8}),.1);
 for(const args of [{frameMs:120,plantTriangles:20,totalTriangles:100,fill:.8},{frameMs:34,plantTriangles:100,totalTriangles:100,fill:.8},
  {frameMs:120,plantTriangles:100,totalTriangles:100,fill:.1},{frameMs:NaN,plantTriangles:100,totalTriangles:100,fill:1}])assert.equal(estimatePlantFill(args),null);
});
await test('measured_low_plants_rank_first_and_select_all_thousand_hand_plants',async()=>{
 const {costSources}=await import(file('static/twin/editor/slow_frame_guard.js'));
 const measured={drawCalls:2075,triangles:49000,fps:8};
 const plants={placed:1017,hand:1000,bed:17,drawnNow:1017,triangles:4068,draws:2034};
 const hands=Array.from({length:1000},(_,i)=>({id:`hand-${i}`,kind:'planting',look:'Bush 1',label:'Bush 1',triangles:4,draws:2}));
 const groups=[...hands,{id:'bed-a',kind:'beds',label:'Front bed',placed:17,fill:1,reducible:true,triangles:68,draws:34}];
 const costs=rankCosts(costSources,{stats:measured,plants,plantGroups:groups,frameMs:125,
  grass:{drawnNow:100,triangles:30000,draws:1},kitchens:{triangles:14000,draws:5}});
 assert.deepEqual(costs.map(c=>c.id),['plants','lawn','kitchens','scene']);
 assert.equal(costs[0].share,2034/2075);
 assert.equal(costs[0].detail,'2,034 draws · 1,017 placed · 4.07k triangles');
 const expected=hands.map(g=>({kind:'planting',pieceId:g.id}));
 assert.deepEqual(costs[0].fixes.find(f=>f.label==='Select Bush 1').select,expected);
 const host=document.createElement('div');document.body.append(host);let timing,paused=false;const selected=[];
 const view={tier:'low',renderer3:{domElement:{parentElement:host}},stats:()=>measured,grassStats:()=>null,
  plantStats:()=>plants,plantCostGroups:()=>groups,onFrameTiming:fn=>(timing=fn,()=>{}),
  pauseRendering(){paused=true;},resumeRendering(){paused=false;}};
 const guard=mountSlowFrameGuard({view,getPlan:()=>({site:{}}),canEdit:()=>true,select:refs=>selected.push(refs)});
 try{
  for(let t=0;t<=3000;t+=125)timing(t,flags);
  assert.equal(paused,true);assert.match(host.querySelector('li').textContent,/^Plants: 2,034 draws/);
  const button=host.querySelectorAll('button').find(b=>b.textContent==='Select Bush 1');assert.ok(button);
  button.dispatchEvent(makeEvent('click'));assert.deepEqual(selected,[expected]);assert.equal(paused,false);
 }finally{guard.dispose();host.remove();}
});
await test('low_hand_group_ranks_before_three_higher_triangle_groups',async()=>{
 const {plantsSource}=await import(file('static/twin/editor/slow_frame_guard.js'));
 const hands=Array.from({length:1000},(_,i)=>({id:`hand-${i}`,kind:'planting',look:'Bush 1',label:'Bush 1',triangles:4,draws:2}));
 const source=plantsSource({stats:{triangles:50000,drawCalls:2080},tier:'low',frameMs:125,
  plants:{placed:1003,triangles:24000,draws:2004},plantGroups:[
   {id:'imported',kind:'planting',look:'Imported model',label:'Imported model',triangles:8000,draws:2},
   {id:'bed-a',kind:'beds',label:'Bed A',triangles:7000,draws:1},
   {id:'bed-b',kind:'beds',label:'Bed B',triangles:5000,draws:1},...hands]});
 const selects=source.fixes.filter(f=>f.select);
 assert.equal(selects[0].label,'Select Bush 1');
 assert.deepEqual(selects[0].select,hands.map(g=>({kind:'planting',pieceId:g.id})));
 assert.deepEqual(selects.map(f=>f.label),['Select Bush 1','Select Imported model','Select Bed A']);
});
await test('fill_targets_bed_with_largest_reducible_binding_share',async()=>{
 const {plantsSource}=await import(file('static/twin/editor/slow_frame_guard.js'));
 const groups=[{id:'bed-a',kind:'beds',label:'Bed A',fill:.8,reducible:true,triangles:6000,draws:2},
  {id:'bed-b',kind:'beds',label:'Bed B',fill:.8,reducible:true,triangles:2000,draws:800}];
 const context={stats:{triangles:30000,drawCalls:1333},tier:'low',frameMs:125,
  plants:{placed:1000,triangles:8000,draws:802},plantGroups:groups};
 const fill=plantsSource(context).fixes.find(f=>f.op);
 assert.ok(fill,'draw-bound Bed B offers Lower fill');
 assert.equal(fill.label,'Lower fill on Bed B to 10%');
 assert.deepEqual(fill.op,{op:'set_bed_plants',list:'beds',id:'bed-b',plants:{fill:.1}});
 // A bed with more total draws loses when most of its plants are pinned.
 const pinned={...groups[0],draws:1000,reducibleTriangles:60};
 assert.equal(plantsSource({...context,plantGroups:[pinned,groups[1]]}).fixes.find(f=>f.op).op.id,'bed-b');
 // Equal reducible shares keep the group ranking (triangles break this tie).
 const tied={...groups[0],draws:800};
 assert.equal(plantsSource({...context,plantGroups:[groups[1],tied]}).fixes.find(f=>f.op).op.id,'bed-a');
});
await test('draw_only_stats_estimate_fill_without_nan_or_missing_placed',async()=>{
 const {estimatePlantFill,plantsSource}=await import(file('static/twin/editor/slow_frame_guard.js'));
 const source=plantsSource({stats:{drawCalls:100},tier:'low',frameMs:120,
  plants:{triangles:4,draws:80},plantGroups:[
   {id:'draw-bed',kind:'beds',label:'Draw bed',fill:.8,reducible:true,triangles:4,draws:80}]});
 const fill=source.fixes.find(f=>f.op);
 assert.ok(fill,'draw-only stats still offer Lower fill');
 assert.equal(fill.op.plants.fill,.1);assert.ok(Number.isFinite(fill.op.plants.fill));
 assert.equal(source.detail,'80 draws · 0 placed · 4 triangles');
 assert.equal(source.share,.8);assert.doesNotMatch(source.detail,/NaN|Infinity|undefined/);
 assert.equal(estimatePlantFill({frameMs:120,plantTriangles:4,plantDraws:80,totalDrawCalls:100,fill:.8}),.1);
});
await test('all_sources_use_draw_share_and_triangle_bound_lawn_stays_unchanged',async()=>{
 const {costSources,lawnSource}=await import(file('static/twin/editor/slow_frame_guard.js'));
 for(const triangles of [0,1000]){
  const ranked=rankCosts(costSources,{stats:{triangles,drawCalls:100},grass:{drawnNow:100,triangles:1,draws:25},
   plants:{placed:1,draws:60,triangles:1},kitchens:{draws:40,triangles:1}});
  assert.deepEqual(ranked.map(c=>c.id),['plants','kitchens','lawn','scene']);
  assert.deepEqual(ranked.slice(0,3).map(c=>c.share),[.6,.4,.25]);
 }
 const lawnStats={drawCalls:412,triangles:3400000};
 const lawn=lawnSource({grass,stats:lawnStats,look,tier:'high',frameMs:125});
 assert.equal(lawn.share,grass.triangles/lawnStats.triangles);assert.equal(lawn.detail,'2.1M blades in view');
 assert.deepEqual(lawn.fixes,[{label:'Lower lawn density to 100',op:{op:'set_yard_look',part:'lawn',values:{blades_per_sqft:100}}},
  {label:'Open lawn card',select:'lawn'}]);
});
await test('draw_bound_bed_gets_fill_estimate_and_preserves_null_rules',async()=>{
 const {estimatePlantFill,plantsSource}=await import(file('static/twin/editor/slow_frame_guard.js'));
 const args={frameMs:120,plantTriangles:4,totalTriangles:1000,plantDraws:80,totalDrawCalls:100,fill:.8};
 assert.equal(estimatePlantFill(args),.1);
 assert.equal(estimatePlantFill({...args,plantDraws:100,fill:1}),.3);
 assert.equal(estimatePlantFill({...args,totalTriangles:0}),.1);
 for(const extra of [{plantDraws:20},{frameMs:30},{fill:.1},{plantDraws:NaN},{totalDrawCalls:NaN}])
  assert.equal(estimatePlantFill({...args,...extra}),null);
 const source=plantsSource({stats:{triangles:1000,drawCalls:100},plants:{draws:80,triangles:4,placed:20},frameMs:120,
  plantGroups:[{id:'draw-bed',kind:'beds',label:'Draw bed',fill:.8,reducible:true,triangles:4,draws:80}]});
 assert.deepEqual(source.fixes[0].op,{op:'set_bed_plants',list:'beds',id:'draw-bed',plants:{fill:.1}});
 const pinned=plantsSource({stats:{triangles:1000,drawCalls:100},plants:{draws:80,triangles:4,placed:20},frameMs:120,
  plantGroups:[{id:'pinned-bed',kind:'beds',label:'Pinned bed',fill:.8,reducible:true,reducibleTriangles:.4,triangles:4,draws:80}]});
 assert.ok(pinned.fixes.every(f=>!f.op),'pinned plants do not count toward reducible draws');
});
await test('zero_draw_calls_uses_triangles_without_nan_or_infinity',async()=>{
 const {costSources,estimatePlantFill}=await import(file('static/twin/editor/slow_frame_guard.js'));
 const context={stats:{triangles:1000,drawCalls:0},grass:{drawnNow:1,triangles:300,draws:50},
  plants:{placed:1,triangles:400,draws:100},kitchens:{triangles:500,draws:75}};
 assert.deepEqual(rankCosts(costSources,context).map(c=>c.id),['kitchens','plants','lawn','scene']);
 assert.ok(rankCosts(costSources,context).every(c=>Number.isFinite(c.share)));
 assert.equal(estimatePlantFill({frameMs:120,plantTriangles:100,totalTriangles:100,plantDraws:10,totalDrawCalls:0,fill:1}),.3);
 assert.deepEqual(rankCosts(costSources,{...context,stats:{triangles:0,drawCalls:0}}).map(c=>c.id),['scene']);
});
await test('plants_fix_uses_bed_op_and_selects_top_three_groups',async()=>{
 const groups=[{id:'bed-a',kind:'beds',label:'Front bed',fill:.8,reducible:true,triangles:2800000,draws:5},
  {id:'hand-a',kind:'planting',look:'Bush 1',label:'Bush 1',triangles:100000,draws:2},
  {id:'hand-b',kind:'planting',look:'Bush 1',label:'Bush 1',triangles:50000,draws:2},
  {id:'bed-b',kind:'beds',label:'Side bed',fill:.5,reducible:true,triangles:40000,draws:1},
  {id:'bed-c',kind:'beds',label:'Back bed',fill:.5,reducible:true,triangles:10000,draws:1}];
 const {plantsSource}=await import(file('static/twin/editor/slow_frame_guard.js'));
 const source=plantsSource({plants:{placed:1000,drawnNow:900,triangles:3000000,draws:11},plantGroups:groups,stats,frameMs:125});
 assert.deepEqual(source.fixes.map(f=>f.label),['Lower fill on Front bed to 10%','Select Front bed','Select Bush 1','Select Side bed']);
 assert.deepEqual(source.fixes[2].select,[{kind:'planting',pieceId:'hand-a'},{kind:'planting',pieceId:'hand-b'}]);
 const {groupRecord}=await import(file('static/twin/editor/group_transform.js'));
 const {createSelection}=await import(file('static/twin/editor/selection.js'));
 const selection=createSelection();selection.set(source.fixes[1].select);
 assert.ok(groupRecord({site:{beds:[{id:'bed-a'}]}},selection.primary()));
 const host=document.createElement('div');document.body.append(host);let timing,paused=false;const selected=[],ops=[];
 const view={tier:'high',renderer3:{domElement:{parentElement:host}},stats:()=>stats,grassStats:()=>null,
  plantStats:()=>({placed:1000,drawnNow:900,triangles:3000000,draws:11}),plantCostGroups:()=>groups,
  onFrameTiming:fn=>(timing=fn,()=>{}),pauseRendering(){paused=true;},resumeRendering(){paused=false;}};
 const guard=mountSlowFrameGuard({view,getPlan:()=>({site:{}}),canEdit:()=>true,op:async o=>ops.push(o),select:refs=>selected.push(refs)});
 const frames=()=>{for(let t=0;t<=3000;t+=125)timing(t,flags);};
 const click=async label=>{const control=host.querySelectorAll('button').find(b=>b.textContent===label);assert.ok(control,label);const event=makeEvent('click');control.dispatchEvent(event);await Promise.all(event._promises);};
 try{frames();assert.ok(paused);await click('Select Bush 1');assert.deepEqual(selected[0],source.fixes[2].select);assert.equal(paused,false);}
 finally{guard.dispose();host.remove();}
 const m=fixture(true,null);m.view.plantStats=view.plantStats;m.view.plantCostGroups=view.plantCostGroups;
 try{m.frames(0,3000);await m.click('Lower fill on Front bed');assert.deepEqual(m.ops[0],{op:'set_bed_plants',list:'beds',id:'bed-a',plants:{fill:.1}});}
 finally{m.guard.dispose();m.host.remove();m.origin.remove();}
 const pinned=plantsSource({plants:{placed:100,drawnNow:100,triangles:3000000,draws:1},plantGroups:[{...groups[0],reducible:false}],stats,frameMs:125});
 assert.ok(pinned.fixes.every(f=>!f.op));
});
await test('zero_scene_triangles_never_qualify_cost_sources',async()=>{
 const {costSources}=await import(file('static/twin/editor/slow_frame_guard.js'));
 assert.deepEqual(rankCosts(costSources,{stats:{triangles:0},grass:{drawnNow:1,triangles:100},plants:{draws:1,triangles:100},kitchens:{draws:1,triangles:100}}).map(c=>c.id),['scene']);
});
await test('plants_resume_survives_small_camera_nudge',async()=>{
 const m=fixture(true,null),groups=[{id:'bed-a',kind:'beds',label:'Bed',fill:.8,reducible:true,triangles:3000000,draws:5,placed:100}];
 m.plan.site.beds=[{id:'bed-a',plants:{fill:.8}}];
 m.view.plantStats=()=>({placed:100,hand:0,bed:100,drawnNow:90,triangles:groups[0].triangles,draws:5});m.view.plantCostGroups=()=>groups;
 try{m.frames(0,3000);await m.click('Resume');groups[0].triangles-=1000;groups[0].draws--;m.frames(3125,10000);assert.equal(m.counts().pauses,1);}
 finally{m.guard.dispose();m.host.remove();}
});
console.log('PASS guard detector, estimates, costs, keys, actions, suppression and cleanup');
finish();
"""

VIEW_DRIVER = BASE_DRIVER.replace('setAnimationLoop(fn){this.loop=fn;},',
    'setAnimationLoop(fn){this.loop=fn;}, compileAsync(){return globalThis.__slowCompile || Promise.resolve();},') + r"""
await test('plantStats_1200_plants_lazy_cached_by_frame_camera_and_refresh',async()=>{
 const {createPlantCosts}=await import(file('static/twin/plant_cost.js'));
 const yard=view.scene.getObjectByName('yard'),saved=yard.userData.plantCosts,root=new THREE.Group();yard.add(root);
 const geometry=new THREE.BoxGeometry(1,2,1),material=new THREE.MeshBasicMaterial(),planting=[];
 for(let i=0;i<1000;i++){
  const piece={id:'hand-'+i,preset:'Bush 1',at:[i%40,Math.floor(i/40)]};planting.push(piece);
  const mesh=new THREE.Mesh(geometry,material);mesh.position.set(...[piece.at[0],1,-piece.at[1]]);Object.assign(mesh.userData,{kind:'planting',pieceId:piece.id,yardPart:'plants'});root.add(mesh);
 }
 const bed={id:'bench-bed',name:'Benchmark bed',plants:{fill:.6}},holder=new THREE.Group();Object.assign(holder.userData,{bedPlantsFor:bed.id,yardPart:'plants'});root.add(holder);
 const plants=Array.from({length:200},(_,i)=>({at:[i%20,Math.floor(i/20)],size:[1,1,2],look:{preset:'Bush 1'},pinned:false}));
 for(const p of plants){const mesh=new THREE.Mesh(geometry,material);mesh.position.set(p.at[0],1,-p.at[1]);holder.add(mesh);}
 const p={site:{planting,beds:[bed]}},costs=createPlantCosts(root,p,[{bed,mix:{fill:1},plants}],'high');yard.userData.plantCosts=costs;
 const savedPosition=view.camera.position.clone(),savedQuaternion=view.camera.quaternion.clone();
 const original=THREE.Frustum.prototype.intersectsSphere;let checks=0;
 THREE.Frustum.prototype.intersectsSphere=function(...args){checks++;return original.apply(this,args);};
 try{
  view.camera.position.set(6,60,-4);view.camera.lookAt(6,0,-4);
  const start=realNow(),s=view.plantStats(),ms=realNow()-start;
  console.log('PLANT_STATS_1200_MS '+ms.toFixed(3));assert.ok(ms<250,`plantStats took ${ms} ms`);assert.equal(s.placed,1200);assert.equal(s.drawnNow,1200);
  const first=checks;assert.ok(first>0);view.plantStats();view.plantCostGroups();assert.equal(checks,first,'one pass per frame');
  view.render();assert.equal(checks,first,'render never measures plants');view.plantStats();assert.ok(checks>first);
  const second=checks;view.camera.position.x+=.01;view.plantStats();assert.ok(checks>second,'camera change invalidates same-frame cache');
  const third=checks;costs.refresh();view.plantStats();assert.ok(checks>third,'late arrivals invalidate same-frame cache');
 }finally{THREE.Frustum.prototype.intersectsSphere=original;yard.userData.plantCosts=saved;root.removeFromParent();geometry.dispose();material.dispose();view.camera.position.copy(savedPosition);view.camera.quaternion.copy(savedQuaternion);}
});
await test('viewer_and_wall_panel_ignore_pause',async()=>{
 for(const search of ['?test=1','?panel=true&kiosk=true']) {
  location.search=search;const savedClock=clock;clock=null;
  const v=await mountTwin(new Element(),{plan,kit,tier:'low',bake:false});clock=savedClock;
  v.pauseRendering();assert.equal(v.renderingPaused,false);v.resumeRendering();assert.equal(v.renderingPaused,false);v.dispose();
 }location.search='?test=1';
});
await test('paused_loop_keeps_timing_but_skips_all_frame_work_and_allows_explicit_draw',()=>{
 let renders=0,steps=0,timings=0,last;
 const original=view.renderer3.render;view.renderer3.render=()=>renders++;
 const remove=view.onFrameTiming((now,flags)=>{timings++;last={...flags};});
 const step=()=>steps++;view.frameSteps.add(step);
 try {
  view.pauseRendering();assert.equal(view.renderingPaused,true);frame(125);
  assert.equal(renders,0);assert.equal(steps,0);assert.equal(timings,1);assert.equal(last.visible,true);
  view.render();assert.ok(renders>0,'edits can explicitly draw while paused');renders=0;
  view.resumeRendering();frame(125);assert.ok(renders>0);assert.equal(steps,1);assert.equal(last.busy,false);
  view.ready=false;frame(125);assert.equal(last.busy,true);view.ready=true;
  document.hidden=true;frame(125);assert.equal(last.visible,false);document.hidden=false;
  remove();const before=timings;frame(125);assert.equal(timings,before);
 } finally {remove();view.resumeRendering();view.frameSteps.delete(step);view.renderer3.render=original;view.ready=true;document.hidden=false;}
});
await test('compile_hold_rebuild_and_probe_are_busy_at_timing_hook',async()=>{
 let last,release;
 const remove=view.onFrameTiming((now,flags)=>last={...flags});
 try {
  globalThis.__slowCompile=new Promise(resolve=>release=resolve);
  const compiling=view.renderer3.compileAsync(view.scene,view.camera);frame(125);assert.equal(last.busy,true,'compile hold');release();await compiling;
  delete globalThis.__slowCompile;
  frame(125);assert.equal(last.busy,false);
  const rebuilding=view.rebuild(structuredClone(plan));frame(125);assert.equal(last.busy,true,'rebuild');await rebuilding;
  frame(125);assert.equal(last.busy,false);
  const probing=view.runProbe(.001);frame(125);
  assert.equal(last.busy,true,'probe');frame(2500);await probing;
 } finally {delete globalThis.__slowCompile;remove();}
});
await test('paused_group_preview_draws_and_resolves_afterNextRender',async()=>{
 let renders=0;const original=view.renderer3.render;view.renderer3.render=()=>renders++;
 try {view.pauseRendering();assert.equal(view.looping,true);
  let painted=false;view.afterNextRender().then(()=>painted=true);
  view.previewSelectionGroup([]);tick();await Promise.resolve();
  assert.ok(renders>0);assert.equal(painted,true);
 } finally {view.resumeRendering();view.renderer3.render=original;}
});
await test('paused_deferred_yard_adoption_draws_and_resolves_afterNextRender',async()=>{
 const el=new Element(),editorShell=new Element();editorShell.className='editor-shell';editorShell.append(el);
 const savedClock=clock;clock=null;const v=await mountTwin(el,{plan:structuredClone(plan),kit,tier:'low',bake:false});clock=savedClock;
 const changed=structuredClone(v.plan);changed.site={...changed.site,lot:[[-5,-5],[5,-5],[5,5],[-5,5]]};
 let renders=0,painted=false;v.renderer3.render=()=>renders++;
 try {v.pauseRendering();assert.equal(v.looping,true);await v.rebuild(changed,{yardLater:true});
  assert.equal(v.yardSettling,true);renders=0;
  v.afterNextRender().then(()=>painted=true);
  for(let i=0;i<400&&v.yardSettling;i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(v.yardSettling,false);assert.equal(v.yardError,null);
  tick();await Promise.resolve();
  assert.ok(renders>0,'adoption explicitly draws while loop is paused');assert.equal(painted,true);
 } finally {v.dispose();}
});
await test('exposure_settling_reaches_timing_hook_as_busy',()=>{
 const descriptor=Object.getOwnPropertyDescriptor(view,'exposureSettling');let last;
 const remove=view.onFrameTiming((now,flags)=>last={...flags});
 try {Object.defineProperty(view,'exposureSettling',{configurable:true,get:()=>true});
  frame(125);assert.equal(last.busy,true,'exposure work is busy');
  Object.defineProperty(view,'exposureSettling',{configurable:true,get:()=>false});
  frame(125);assert.equal(last.busy,false);
 } finally {Object.defineProperty(view,'exposureSettling',descriptor);remove();}
});
assert.equal(ops.length,0);abort.abort();view.dispose();finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    guard_code = code
    from services.twin_model_bridge import assemble, flatten
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(VIEW_DRIVER, {'root': ROOT.as_posix(), 'flat': flatten(assemble(fixture)[0]), 'kit': kit}, timeout=240)
    print(output)
    sys.exit(guard_code or code)
