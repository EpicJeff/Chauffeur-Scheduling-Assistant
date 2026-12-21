"""Python/JS fitting parity and real editor controls/drawing."""
from pathlib import Path
from test_twin_stair_auto_width import fixture, addition, _b
from twin_editor_dom import PRELUDE, run_node


def run():
    from services.twin_stairs import fit_stair_width
    cases = []
    for sides, upper in [((-2, 2), False), ((2,), False), ((), False), ((-4.75, 4.75), False), ((-2, 2), True), ((-1, 1), False)]:
        model = fixture(sides, upper)
        b, s = _b(model), {**addition(model), 'width': 3}
        cases.append({'building': b, 'stair': s})
    for sides, y, thickness in [((0, 4), 0, .5), ((0, 44/12), 1.75, .33), ((11.75,), 0, .5), ((3.75,), 0, None)]:
        model = fixture(sides)
        b = _b(model)
        for w in b['walls']:
            w['thickness'] = thickness
        cases.append({'building': b, 'stair': {**addition(model), 'width': 3, 'from': [0, y], 'to': [14, y]}})
    model = fixture((4,))
    b = _b(model)
    b['joints'][0]['at'] = [-100, -6]
    cases.append({'building': b, 'stair': {**addition(model), 'width': 3}})
    for y in [1, 3.75]:
        model = fixture((y,))
        cases.append({'building': _b(model), 'stair': {**addition(model), 'width': 3, 'from': [0, 0], 'to': [14, 0]}})
    for case in cases:
        b, s = case['building'], case['stair']
        case['expected'] = fit_stair_width(b, s)
        positions = {j['id']: j['at'] for j in b['joints']}
        b['walls'] = [{**w, 'from': positions[w['joints'][0]], 'to': positions[w['joints'][1]]} for w in b['walls']]
    code, output = run_node(PRELUDE + DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix(), 'cases': cases})
    assert code == 0, output
    print(output)


DRIVER = r'''
const {fitStairWidth}=await import(file('static/twin/twin_stairs.js'));
const {stairShelf}=await import(file('static/twin/editor/stair_shelf.js'));
const {applyLocal,stairProblem}=await import(file('static/twin/editor/local_ops.js'));
const {createDrag}=await import(file('static/twin/editor/drag.js'));
for(const c of input.cases){const before=structuredClone(c);assert.deepEqual(fitStairWidth(c.building,c.stair),c.expected);
 assert.equal(fitStairWidth(c.building,{...c.stair,...c.expected}),null);assert.deepEqual(c,before);}
assert.equal(stairProblem(input.cases[10].building,{...input.cases[10].stair,...input.cases[10].expected,rise_to:9,risers:15}),null);
assert.equal(input.cases[10].expected.from[1],1.02193,'Clip to the overlapping run and use its closest clearance');
assert.equal(input.cases[11].expected.from[1],-.75,'An inward wall still pushes the stair clear');
assert.equal(input.cases[12].expected.from[1],2,'A wall two feet beyond the edge snugs');
assert.equal(input.cases[8].expected,null,'A wall 10 feet beyond the edge is out of reach');
assert.equal(input.cases[9].expected.from[1],2.085,'Null thickness uses the interior default');
assert.equal(input.cases[5].expected,null,'Under 2 ft must leave the stair unchanged');
const b=structuredClone(input.cases[0].building),s={...input.cases[0].stair,...input.cases[0].expected,id:'s',width_auto:true,rise_to:9,risers:15};
b.stairs=[s];const plan={buildings:[b],site:{}};
const host=document.createElement('section');document.body.append(host);const calls=[];
const shelf=stairShelf(host,s,b,{canEdit:()=>true,change:(...args)=>calls.push(args),report:assert.fail});
const field=label=>host.querySelector(`[aria-label="${label}"]`);
assert.equal(field('Auto width').checked,true);
assert.equal(field('Auto width').parentElement.className,'editor-material-line');
field('Width (ft)').value='4';await fire(field('Width (ft)'),'change');
assert.deepEqual(calls.at(-1),['width',4]);assert.equal(field('Auto width').checked,false);
field('Auto width').checked=true;await fire(field('Auto width'),'change');assert.deepEqual(calls.at(-1),['width','auto']);
assert.equal(Number(field('Width (ft)').value),3.5,'Checking Auto shows the fitted number immediately');
const lhost=document.createElement('section');stairShelf(lhost,{...s,path:[[0,0],[8,0],[8,9]]},b,{canEdit:()=>true,change:assert.fail,report:assert.fail});
const disabled=lhost.querySelector('[aria-label="Auto width"]');assert.equal(disabled.disabled,true);assert.equal(disabled.title,'Auto width works on straight stairs only.');
assert.equal(disabled.parentElement.title,disabled.title);
assert.equal(disabled.parentElement.style.color,'var(--editor-muted)');
const readonly=document.createElement('section');stairShelf(readonly,s,b,{canEdit:()=>false,change:assert.fail,report:assert.fail});
const locked=readonly.querySelector('[aria-label="Auto width"]');assert.ok(locked.disabled&&locked.title);
assert.equal(locked.parentElement.style.color,'var(--editor-muted)');
const local=applyLocal(plan,{op:'update_stair',building:b.id,id:'s',width:'auto'});
assert.equal(local.plan.buildings[0].stairs[0].width,3.5);
assert.equal(applyLocal(local.plan,{op:'update_stair',building:b.id,id:'s',width:3}).plan.buildings[0].stairs[0].width_auto,undefined);
const move={op:'move_wall',building:b.id,wall:'w1',by:[0,.5]};
const moved=applyLocal(plan,move);assert.ok(moved,'Wall moves keep an optimistic preview');
assert.equal(moved.plan.buildings[0].stairs[0].width,4);assert.deepEqual(moved.plan.buildings[0].stairs[0].from,[0,.25]);
assert.deepEqual(moved.touched.stairs,['s']);assert.equal(moved.level,null);
assert.equal(plan.buildings[0].stairs[0].width,3.5,'Preview leaves its input unchanged');
// Execute the real editor commit gate with rebuildLevel's real plan mutation.
// A stair fallback is deferred by hasPendingPreview({release:true}); only a
// different view.plan makes this gate settle the stair and both floor openings.
const {planContentKey}=await import(file('static/twin/scene_parity.js'));
const editorSource=readFileSync(new URL(file('static/twin/editor/editor.js')),'utf8').replace(/\r\n/g,'\n');
const gate=editorSource.slice(editorSource.indexOf('        const signature = planContentKey(localPlan);'),
 editorSource.indexOf('\n      });\n      // The caller owns',editorSource.indexOf('        const signature = planContentKey(localPlan);')));
const commitGate=new Function('localPlan','view','settleView','planContentKey',
 'let deferredAnswer=false,deferredFallback=false,lastScene,selection=null,info={};const gestureActive=()=>false;'+gate);
const releaseFrames=[],commits=[],settled=[],previews=[];
const releaseView={plan,hasPendingPreview:()=>false,
 screenOfFloor:(x,y)=>[20*x,20*y],floorAt:(x,y)=>[x/20,y/20],
 rebuildLevel(building,level,p,touched){this.plan=p;releaseFrames.push({level,touched,plan:p});}};
const drag=createDrag({model:()=>plan,view:releaseView,onPreview:p=>previews.push(p),
 onCommit:(o,{local})=>{commits.push({o,local});return commitGate(local,releaseView,
  p=>{settled.push(p);releaseView.plan=p;},planContentKey);}});
assert.ok(drag.begin({kind:'wall',id:'w1',building:b.id},[7,2]));
assert.ok(drag.update([7,2.5],{free:true}));await drag.finish();
assert.equal(commits.length,1);
assert.equal(commits[0].local.buildings[0].stairs[0].width,4);
assert.ok(releaseFrames.every(f=>f.plan!==commits[0].local),'Do not stamp the release plan through rebuildLevel');
assert.deepEqual(settled,[commits[0].local],'The actual editor gate must settle with the release plan');
assert.equal(previews.at(-1),commits[0].local);
// Elevation is server-only locally. Inject just that primitive at the existing
// applyOneUnfollowed seam to exercise the real refit wrapper on before/after.
registerHooks({load(url,ctx,next){
 if(!url.endsWith('local_ops.js?elevation-test'))return next(url,ctx);
 const r=next(url.split('?')[0],ctx);return {...r,source:String(r.source).replace(
  /function applyOneUnfollowed\([^)]*\) \{/,
  `$&\n if(operation.op==='test_elevation'){const p=structuredClone(plan);p.buildings[0].levels[1].elevation=9;return {plan:p,building:p.buildings[0].id,level:'L2',touched:{}};}`)};
}});
const elevationOps=await import(file('static/twin/editor/local_ops.js')+'?elevation-test');
const risePlan=structuredClone(plan),rb=risePlan.buildings[0];
rb.levels[1].elevation=10;rb.walls=structuredClone(input.cases[4].building.walls);
rb.stairs=[{...s,width:3,from:[0,.25],to:[14,.25]}];delete rb.stairs[0].to_level;
const matched=elevationOps.applyLocal(risePlan,{op:'test_elevation',building:b.id});
assert.equal(matched.plan.buildings[0].stairs[0].width,3.5);
assert.deepEqual(matched.plan.buildings[0].stairs[0].from,[0,0]);
const batched=applyLocal(plan,{op:'batch',ops:[move,{op:'update_stair',building:b.id,id:'s',width_auto:false}]});
assert.equal(batched.plan.buildings[0].stairs[0].width,4);assert.equal(batched.plan.buildings[0].stairs[0].width_auto,undefined);
// Rejected selected-card saves restore both controls, including the fitted width.
for(const wasAuto of [false,true])for(const label of ['Auto width','Width (ft)']){
 const h=document.createElement('section'),errors=[];
 const original={...s,width:3};if(!wasAuto)delete original.width_auto;
 stairShelf(h,original,b,{canEdit:()=>true,change:()=>Promise.reject(new Error('refused')),report:e=>errors.push(e)});
 const control=h.querySelector(`[aria-label="${label}"]`);
 if(label==='Auto width')control.checked=!wasAuto;else control.value='4';
 await fire(control,'change');await new Promise(r=>setTimeout(r,0));
 assert.equal(h.querySelector('[aria-label="Auto width"]').checked,wasAuto);
 assert.equal(Number(h.querySelector('[aria-label="Width (ft)"]').value),3);assert.equal(errors.length,1);
}
// A fractional-inch wall move must retain the fit rather than roll it back.
const frac=structuredClone(input.cases[7].building),fs={...s,from:[0,2],to:[14,2],width:3.67};
frac.walls[1].from[1]=4;frac.walls[1].to[1]=4;
for(const j of frac.joints.filter(j=>j.id.startsWith('w1')))j.at[1]=4;
frac.stairs=[fs];
const fractional=applyLocal({buildings:[frac],site:{}},{op:'move_wall',building:frac.id,wall:'w1',by:[0,44/12-4]});
assert.equal(fractional.plan.buildings[0].stairs[0].width,3.336666);
const stale=structuredClone(plan);stale.buildings[0].stairs[0].width=3;
const unrelated=applyLocal(stale,{op:'move_building',building:b.id,to:[2,0]});
assert.equal(unrelated.plan.buildings[0].stairs[0].width,3);
const THREE=await import(three),{createDraw}=await import(file('static/twin/editor/draw.js'));
const canvas=document.createElement('canvas');document.body.append(canvas);
const controls=new THREE.EventDispatcher();controls.enabled=true;const camera=new THREE.PerspectiveCamera(50,1,.01,1000);
const view={renderer3:{domElement:canvas},controls,camera,groups:{levels:{}},floorAt:(x,y)=>[x/20,y/20],screenOfFloor:(x,y)=>[x*20,y*20]};
const saved=[],tools={floor:()=>({building:b,level:b.levels[0],key:`${b.id}:L1`}),selection:()=>({}),select(){},setTool(){}};
const draw=createDraw({view,tools,getPlan:()=>plan,canEdit:()=>true,op:async o=>saved.push(o),gesture:f=>f(),signal:new AbortController().signal,panel:{message:assert.fail}});
const clickAt=async(x,y)=>{draw.pointerDown({pointerId:1,clientX:x*20,clientY:y*20});draw.pointerUp({pointerId:1,clientX:x*20,clientY:y*20},false);await new Promise(r=>setTimeout(r,0));};
for(const both of [true,false]){
 b.stairs=[];b.walls=input.cases[both?0:1].building.walls;
 await fire(document.getElementById('rail-add-stair'),'click');await clickAt(0,.25);await clickAt(14,.25);
 const card=document.getElementById('piece-card');assert.equal(card.querySelector('[aria-label="Auto width"]').checked,both);
 assert.equal(Number(card.querySelector('[aria-label="Width (ft)"]').value),both?3.5:3);
 await fire(document,'keydown',{key:'Enter'});assert.equal(saved.at(-1).width,both?'auto':3);
 if(both)assert.deepEqual(saved.at(-1).from,[0,0]);
}
// Draw through finish with the inch-snapped stairwell from finding 1.
b.walls=structuredClone(input.cases[7].building.walls);
await fire(document.getElementById('rail-add-stair'),'click');await clickAt(0,1.75);await clickAt(14,1.75);
const prior=saved.length;await fire(document,'keydown',{key:'Enter'});assert.equal(saved.length,prior+1);
assert.equal(saved.at(-1).width,'auto');
// Explicit numeric widths survive point 2's automatic default.
b.walls=input.cases[0].building.walls;await fire(document.getElementById('rail-add-stair'),'click');
let manual=document.getElementById('piece-card').querySelector('[aria-label="Width (ft)"]');
manual.value='2.5';await fire(manual,'change');await clickAt(0,.25);await clickAt(14,.25);
assert.equal(manual.value,'2.5');assert.equal(document.getElementById('piece-card').querySelector('[aria-label="Auto width"]').checked,false);
await fire(document,'keydown',{key:'Enter'});assert.equal(saved.at(-1).width,2.5);
// Target changes re-fit a two-point preview against the new upper storey's walls.
b.levels.push({id:'L3',elevation:18,ceiling:8});
b.walls=structuredClone(input.cases[4].building.walls);
b.walls.push(...b.walls.map(w=>({...w,id:w.id+'L3',level:'L3',from:[w.from[0],Math.sign(w.from[1])*1.75],to:[w.to[0],Math.sign(w.to[1])*1.75]})));
await fire(document.getElementById('rail-add-stair'),'click');await clickAt(0,.25);await clickAt(14,.25);
const target=document.getElementById('piece-card').querySelector('[aria-label="To level"]');
target.value='L3';await fire(target,'change');
assert.equal(Number(document.getElementById('piece-card').querySelector('[aria-label="Width (ft)"]').value),3);
// An explicit draft choice also works before either point exists.
b.walls=[];await fire(document.getElementById('rail-add-stair'),'click');
let card=document.getElementById('piece-card'),auto=card.querySelector('[aria-label="Auto width"]');
auto.checked=true;await fire(auto,'change');await clickAt(0,.25);await clickAt(14,.25);
assert.equal(auto.checked,true);await fire(document,'keydown',{key:'Enter'});assert.equal(saved.at(-1).width,'auto');
// Turning a fitted first flight into an L drops Auto but keeps its fitted width.
b.walls=input.cases[0].building.walls;await fire(document.getElementById('rail-add-stair'),'click');
await clickAt(0,.25);await clickAt(14,.25);await clickAt(14,9);
card=document.getElementById('piece-card');auto=card.querySelector('[aria-label="Auto width"]');
assert.equal(auto.checked,false);assert.equal(auto.disabled,true);assert.equal(Number(card.querySelector('[aria-label="Width (ft)"]').value),3.5);
console.log('PASS fit parity, idempotence, Auto shelf, local update and two/one-wall drawing');
'''
if __name__ == '__main__':
    run()
