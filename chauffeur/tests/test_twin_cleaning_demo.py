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
        assert 'twin-cleaning-live' in demo.OPT_IN_SHOTS
        assert 'twin-cleaning-live' in demo.SURFACE_LABELS
        fake.devices.clear(); fake.states.clear(); fake.areas.clear()
        seed.seed_cleaning_live(fake)
        from services import twin_store, ha_api
        from services.twin_model_bridge import flatten
        import main
        from fastapi.testclient import TestClient
        from services import storage
        from unittest.mock import patch
        model = twin_store.current_model()
        headers = {'X-Member-Token': storage.create_member_token('avery')}
        with fixed_clock(seed.demo_morning()), patch.object(twin_store, 'published_model', return_value=model):
            client = TestClient(main.app)
            path = client.get('/api/house/twin/cleaners/demo-cleaner-vacuum/path', headers=headers).json()
            rooms = client.get('/api/house/twin/cleaners/demo-cleaner-vacuum/rooms', headers=headers).json()
        assert len(path['points']) == 15, path
        robot = next(p for p in model['buildings'][0]['items'] if p['id'] == 'demo-cleaner-vacuum')
        assert all(abs(a-b) < 1e-9 for a,b in zip(path['points'][0][1:], [robot['map_anchor']['x'], robot['map_anchor']['y']]))
        live_state = next(s for s in ha_api.get_states() if s['entity_id'] == 'device_tracker.demo_cleaner_pose')
        assert path['points'][-1][1:] == [live_state['attributes'][axis] * .001 for axis in ('x_mm', 'y_mm')]
        assert not any(r['state'] == 'done' for r in rooms['rooms']), rooms
        from services import twin_ha
        source = twin_ha.cleaner_sources(model, {'available': True, 'devices': []}, ha_api.get_states())['demo-cleaner-vacuum']['position']
        live_driver = r"""
const {buildTwin,mergeStatic}=await import(file('static/twin/twin_generator.js'));
const {mountCleaners}=await import(file('static/twin/live/cleaners.js'));
const t=await rig({devices:[]});t.live.stop();let c;
try{
 const model=buildTwin(config.plan,{materials:{}},'low',{viewing:true});await model.ready;mergeStatic(model.root);
 t.view.plan=config.plan;t.view.scene.clear();t.view.scene.add(model.root);
 const live={layout:()=>({available:true,cleaner_sources:{'demo-cleaner-vacuum':{position:config.source}}}),peek:()=>config.states,stale:()=>false};
 c=mountCleaners({view:t.view,live,now:()=>Date.parse(config.now),request:async path=>path.includes('/path')?config.path:config.rooms});
 c.draw(new Set(['cleaning']));await wait(0);c.draw(new Set(['cleaning']));
 const pose=c.pose('demo-cleaner-vacuum');assert.equal(pose.tracking,true);assert.ok(Math.abs(pose.x-22)<.01 && Math.abs(pose.y-12)<.01,JSON.stringify(pose));
 assert.ok(c.room({building:'synth-house',room:'clean-kitchen'}).label.includes('cleaned '),'Kitchen done from path');
 assert.ok(c.room({building:'synth-house',room:'clean-hall'}).label.includes('not yet'));
 c.open('demo-cleaner-vacuum');await wait(0);assert.ok(document.querySelector('[data-cleaner-card]').textContent.includes('1 of 3 rooms done today'));
 const line=t.view.scene.children.find(o=>o.userData.cleanerPath);assert.ok(line.visible);assert.equal(line.geometry.drawRange.count,15);
 const tail=line.geometry.attributes.position,tailIndex=line.geometry.drawRange.count-1;
 assert.ok(Math.abs(tail.getX(tailIndex)/FT-pose.x)<1e-5 && Math.abs(-tail.getZ(tailIndex)/FT-pose.y)<1e-5,'history/live line ends at robot');
 // Use r187's real shader-key calculator; this is CPU proof, not a GPU count.
 registerHooks({load(url,ctx,next){if(url.endsWith('three.module.js?cleaner-keys'))return {format:'module',shortCircuit:true,source:readFileSync(new URL(url),'utf8')+'\nexport {WebGLPrograms};'};return next(url,ctx);}});
 const {WebGLPrograms}=await import(file('static/vendor/three-r187/three.module.js')+'?cleaner-keys');
 const renderer={outputColorSpace:THREE.SRGBColorSpace,state:{buffers:{depth:{getReversed:()=>false}}},getRenderTarget:()=>null,shadowMap:{enabled:false},toneMapping:THREE.NoToneMapping};
 const clipping={numPlanes:0,numIntersection:0},programs=WebGLPrograms(renderer,{get:()=>null},{has:()=>false},{precision:'highp',getMaxPrecision:()=> 'highp'},{},clipping);
 const names=['sun','directional','point','spot','spotLightMap','rectArea','hemi','sunShadowMap','directionalShadowMap','pointShadowMap','spotShadowMap'];
 const lights=Object.fromEntries(names.map(k=>[k,[]]));lights.numSpotLightShadowsWithMaps=0;lights.numLightProbes=0;
 const shader=o=>programs.getProgramCacheKey(programs.getParameters(o.material,lights,[],t.view.scene,o,[]));
 const collect=()=>{const keys=new Set();let draws=0;t.view.scene.traverseVisible(o=>{if(o.geometry && o.material && o.geometry.drawRange.count>0){draws++;if(!Array.isArray(o.material))keys.add(shader(o));}});return {keys,draws};};
 line.visible=false;const before=collect();line.visible=true;const after=collect();assert.equal(after.keys.size,before.keys.size+1);assert.equal(after.draws,before.draws+1);
 const warmed=new Set(before.keys);for(const o of c.warmObjects())warmed.add(shader(o));
 assert.ok(after.keys.values().every(key=>warmed.has(key)),'viewer warm hook compiles the path before it is shown');
 console.log('CPU viewer Cleaning fixture: keys '+before.keys.size+' -> '+after.keys.size+', draws '+before.draws+' -> '+after.draws+'; upfront warmed keys '+warmed.size+' -> '+new Set([...warmed,...after.keys]).size+' (no editor outline seed)');


 const robot=t.view.plan.buildings[0].items.find(o=>o.id==='demo-cleaner-vacuum');robot.map_rotation_deg=null;t.host.dispatchEvent(new Event('twinrebuilt'));c.draw(new Set(['cleaning']));
 assert.ok(c.room({building:'synth-house',room:'clean-kitchen'}).label.includes('not yet'),'guessed rotation never marks a room done');
 console.log('ok live demo endpoint, robot pose, floor path, fixed-only coverage card and labels');
}finally{c?.stop();t.cleanup();}
"""
        assert run(live_driver, {'plan':flatten(model), 'path':path, 'rooms':rooms, 'source':source,
                                'states':{s['entity_id']:s for s in ha_api.get_states()}, 'now':seed.demo_morning().isoformat()}) == 0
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

live_shot = next(n for n in ast.walk(capture) if isinstance(n, ast.If) and isinstance(n.test, ast.Compare)
                 and isinstance(n.test.left, ast.Constant) and n.test.left.value == 'twin-cleaning-live')
live_waits = [n.args[0].value for n in ast.walk(live_shot) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
              and n.func.attr == 'wait_for_function' and n.args and isinstance(n.args[0], ast.Constant)]
pose_wait = next(s for s in live_waits if 'pathLoaded' in s)
driver += r"""
const poseReady=eval('('+config.poseWait+')');let pose={tracking:true,pathLoaded:false,points:14,x:22,y:12};
window.__twin.cleaners={pose:()=>pose};window.__twin.scene={traverse:fn=>fn({visible:true,userData:{cleanerPath:'demo-cleaner-vacuum'},geometry:{drawRange:{count:14}}})};
labels=[{textContent:'Kitchen \u00b7 cleaned 7:42'}];
assert.equal(poseReady(),false);assert.equal(surface({shot:'twin-cleaning-live',final:true}).ready,false);
pose.pathLoaded=true;assert.equal(poseReady(),true);assert.equal(surface({shot:'twin-cleaning-live',final:true}).ready,true);
pose.x=0;assert.equal(poseReady(),false,'capture waits for actual robot pose');
console.log('ok live shot waits for robot pose, path and coverage label');
"""
raise SystemExit(run(driver, {'surface': demo.SURFACE_STATE, 'loaded': loaded_wait.args[0].value, 'poseWait':pose_wait}))
