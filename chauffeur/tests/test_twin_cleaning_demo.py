"""The opt-in cleaning shot uses real adapters over invented, isolated data."""
import sys
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from tools import demo_seed as seed, demo_capture as demo
from tools.demo_isolation import fixed_clock
from twin_live_node_rig import run
assert 'twin-cleaning-mode' in demo.OPT_IN_SHOTS
assert 'twin-cleaning-mode' not in demo.SHOTS
assert 'twin-cleaning-mode' in demo.SURFACE_LABELS
with demo.isolated_data():
    _, fake = seed.seed()
    try:
        seed.seed_cleaning_mode(fake)
        from services import twin_store, twin_objects, ha_api, cleaner_adapters
        import main
        model = twin_store.current_model()
        published = twin_store.published_model()
        assert published == model, 'viewer must receive the cleaning house, not the stock house'
        interior = [w for w in model['buildings'][0]['walls'] if not w.get('exterior')]
        assert len(interior) >= 4, 'interior walls distinguish the three rooms'
        robots = [o for o in twin_objects.placed_objects(model) if o.get('object_kind') in twin_objects.CLEANER_KINDS]
        assert len(robots) == 2 and all(o['dock'] for o in robots)
        parked_driver = r"""
const {buildTwin,mergeStatic}=await import(file('static/twin/twin_generator.js'));
const {mountCleaners}=await import(file('static/twin/live/cleaners.js'));
const t=await rig({devices:[]});t.live.stop();let controller;
try {
 const plan=config.plan,b=plan.buildings[0],hall=b.rooms.find(r=>r.id==='clean-hall');
 const model=buildTwin(plan,{materials:{}},'low',{viewing:true});await model.ready;mergeStatic(model.root);
 t.view.plan=plan;t.view.scene.clear();t.view.scene.add(model.root);
 controller=mountCleaners({view:t.view,live:{layout:()=>({available:false}),peek:()=>({}),stale:()=>true}});
 const nodes={};model.root.traverse(o=>{if(o.userData.twinRobot)nodes[o.userData.pieceId]=o;});
 // These wall faces come from the seeded plan, not the desired dock positions.
 const face=(axis,value)=>{
  const wall=b.walls.find(w=>w.from[axis]===value && w.to[axis]===value);
  assert.ok(wall);return wall.thickness/2;
 };
 const xs=hall.polygon.map(p=>p[0]),ys=hall.polygon.map(p=>p[1]);
 const minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
 const loX=(minX+face(0,minX))*FT,hiX=(maxX-face(0,maxX))*FT;
 const loZ=-(maxY-face(1,maxY))*FT,hiZ=-(minY+face(1,minY))*FT;
 for(const robot of b.items.filter(o=>['robot_vacuum','robot_mop'].includes(o.object_kind))){
  const node=nodes[robot.id],dock=nodes[robot.dock];assert.ok(node && dock);
  const box=new THREE.Box3().setFromObject(node),dockBox=new THREE.Box3().setFromObject(dock);
  assert.ok(box.min.x>loX && box.max.x<hiX && box.min.z>loZ && box.max.z<hiZ,'parked '+robot.id+' strictly inside Hall wall faces');
  assert.ok(box.min.z>dockBox.max.z,'whole robot parks on the Hall side of its dock');
  assert.ok(dockBox.min.z>loZ,'dock back plate clears the north wall');
 }
 console.log('ok seeded robot world bounds and room-facing docks');
}finally{controller?.stop();t.cleanup();}
"""
        from services.twin_model_bridge import flatten
        assert run(parked_driver, {'plan': flatten(model)}) == 0
        vacuum = next(o for o in robots if o['object_kind'] == 'robot_vacuum')
        rooms = twin_objects.cleaner_rooms(model, vacuum)
        assert {r['name'] for r in rooms} == {'Kitchen', 'Family room', 'Hall'}
        adapter = cleaner_adapters.adapter_for(vacuum['vacuum_entity'], ha_api.get_entity_registry())
        assert adapter.clean_support(vacuum['vacuum_entity'], ha_api.get_states(), ha_api.get_entity_registry())['supported']
        assert set(adapter.last_cleaned(vacuum['vacuum_entity'], ha_api.get_states(), ha_api.get_entity_registry())) == {'demo-clean-kitchen', 'demo-clean-hall'}
        assert adapter.current_area(vacuum['vacuum_entity'], ha_api.get_states(), ha_api.get_entity_registry()) == 'demo-clean-family'
        from fastapi.testclient import TestClient
        from services import storage
        headers = {'X-Member-Token': storage.create_member_token('avery')}
        with fixed_clock(seed.demo_morning()), __import__('unittest.mock', fromlist=['patch']).patch.object(twin_store, 'published_model', return_value=model):
            response = TestClient(main.app).get('/api/house/twin/cleaners/demo-cleaner-vacuum/rooms', headers=headers)
            assert response.status_code == 200, response.text
            info = response.json()
            assert info['done'] == 2 and info['of'] == 3, info
            assert sorted(r['state'] for r in info['rooms']) == ['done', 'done', 'now'], info
        assert not fake.calls
    finally:
        fake.uninstall()
print('ok cleaning demo seed and actual rooms endpoint')

# Execute the readiness predicate and the capture's actual async-room wait.
import ast
tree = ast.parse(Path(demo.__file__).read_text(encoding='utf-8'))
capture = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == '_capture_pages')
shot = next(n for n in ast.walk(capture) if isinstance(n, ast.If) and isinstance(n.test, ast.Compare)
            and isinstance(n.test.left, ast.Constant) and n.test.left.value == 'twin-cleaning-mode')
waits = [n for n in ast.walk(shot) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
         and n.func.attr == 'wait_for_function' and n.args and isinstance(n.args[0], ast.Constant)]
loaded_wait = next(n for n in waits if 'cleaned ' in n.args[0].value)
clicks = [n for n in ast.walk(shot) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'click']
assert all(loaded_wait.lineno < n.lineno for n in clicks), 'await /rooms before selecting chips'
driver = r"""
const surface=eval('('+config.surface+')'),loaded=eval('('+config.loaded+')');
const canvas={getClientRects:()=>[{}],style:{}};
const card={...canvas};
let labels=[];
document.querySelector=selector=>selector==='canvas' ? canvas : selector==='[data-cleaner-card="demo-cleaner-vacuum"]' ? card
 : selector==='[data-mode="cleaning"]' ? {getAttribute:()=> 'true'} : null;
document.querySelectorAll=selector=>selector==='.twin-climate-labels span' ? labels
 : selector.includes('[aria-pressed="true"]') ? [{},{}] : [];
window.__twin={ready:true,plan:{buildings:[{id:'synth-house'}]},stats:()=>({triangles:500}),live:{},cleaners:{}};
assert.equal(surface({shot:'twin-cleaning-mode'}).ready,true,'initial ready does not depend on its previous false value');
assert.equal(loaded(),false,'synthetic room chips are not readiness');
assert.equal(surface({shot:'twin-cleaning-mode',final:true}).ready,false);
await wait(0);labels=[{textContent:'Kitchen · cleaned 7:42'},{textContent:'Hall · cleaned 7:42'},{textContent:'Family room · cleaning now'}];
assert.equal(loaded(),true);assert.equal(surface({shot:'twin-cleaning-mode',final:true}).ready,true);
console.log('ok executed initial/final cleaning capture readiness and async room predicate');
"""
raise SystemExit(run(driver, {'surface': demo.SURFACE_STATE, 'loaded': loaded_wait.args[0].value}))
