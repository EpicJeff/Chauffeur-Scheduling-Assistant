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
        expected = fit_stair_width(b, s)
        positions = {j['id']: j['at'] for j in b['joints']}
        b['walls'] = [{**w, 'from': positions[w['joints'][0]], 'to': positions[w['joints'][1]]} for w in b['walls']]
        cases.append({'building': b, 'stair': s, 'expected': expected})
    code, output = run_node(PRELUDE + DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix(), 'cases': cases})
    assert code == 0, output
    print(output)


DRIVER = r'''
const {fitStairWidth}=await import(file('static/twin/twin_stairs.js'));
const {stairShelf}=await import(file('static/twin/editor/stair_shelf.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of input.cases){const before=structuredClone(c);assert.deepEqual(fitStairWidth(c.building,c.stair),c.expected);
 assert.equal(fitStairWidth(c.building,{...c.stair,...c.expected}),null);assert.deepEqual(c,before);}
assert.equal(input.cases[5].expected,null,'Under 2 ft must leave the stair unchanged');
const b=structuredClone(input.cases[0].building),s={...input.cases[0].stair,...input.cases[0].expected,id:'s',width_auto:true,rise_to:9,risers:15};
b.stairs=[s];const plan={buildings:[b],site:{}};
const host=document.createElement('section');document.body.append(host);const calls=[];
const shelf=stairShelf(host,s,b,{canEdit:()=>true,change:(...args)=>calls.push(args),report:assert.fail});
const field=label=>host.querySelector(`[aria-label="${label}"]`);
assert.equal(field('Auto width').checked,true);
field('Width (ft)').value='4';await fire(field('Width (ft)'),'change');
assert.deepEqual(calls.at(-1),['width',4]);assert.equal(field('Auto width').checked,false);
field('Auto width').checked=true;await fire(field('Auto width'),'change');assert.deepEqual(calls.at(-1),['width','auto']);
assert.equal(Number(field('Width (ft)').value),3.5,'Checking Auto shows the fitted number immediately');
const lhost=document.createElement('section');stairShelf(lhost,{...s,path:[[0,0],[8,0],[8,9]]},b,{canEdit:()=>true,change:assert.fail,report:assert.fail});
const disabled=lhost.querySelector('[aria-label="Auto width"]');assert.equal(disabled.disabled,true);assert.equal(disabled.title,'Auto width works on straight stairs only.');
const local=applyLocal(plan,{op:'update_stair',building:b.id,id:'s',width:'auto'});
assert.equal(local.plan.buildings[0].stairs[0].width,3.5);
assert.equal(applyLocal(local.plan,{op:'update_stair',building:b.id,id:'s',width:3}).plan.buildings[0].stairs[0].width_auto,undefined);
const move={op:'move_wall',building:b.id,wall:'w1',by:[0,.5]};
const moved=applyLocal(plan,move);assert.ok(moved,'Wall moves keep an optimistic preview');
assert.equal(moved.plan.buildings[0].stairs[0].width,4);assert.deepEqual(moved.plan.buildings[0].stairs[0].from,[0,.25]);
assert.equal(plan.buildings[0].stairs[0].width,3.5,'Preview leaves its input unchanged');
const batched=applyLocal(plan,{op:'batch',ops:[move,{op:'update_stair',building:b.id,id:'s',width_auto:false}]});
assert.equal(batched.plan.buildings[0].stairs[0].width,4);assert.equal(batched.plan.buildings[0].stairs[0].width_auto,undefined);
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
