"""Street picking executes against real THREE geometry, including all renderers."""
from pathlib import Path
import json
from test_twin_neighbourhood_view_js import DRIVER as VIEW
from twin_live_node_rig import run as run_live
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const THREE=await import('three');
const {createHousePicker}=await import(file('static/twin/neighbourhood/house_pick.js'));
const group=new THREE.Group(),scene=new THREE.Scene();scene.add(group);
const picker=createHousePicker(group),material=new THREE.MeshBasicMaterial();
const ray=new THREE.Raycaster(new THREE.Vector3(0,0,10),new THREE.Vector3(0,0,-1));
function plain(id,z=0){const m=new THREE.Mesh(new THREE.BoxGeometry(2,2,2),material);m.position.z=z;
 m.userData.shellRanges=[{house:id,start:0,count:m.geometry.index.count}];m.userData.typed=new Set();group.add(m);return m;}
const a=plain('near'),b=plain('far',-5);picker.changed();
assert.equal(picker.houseAt(ray).id,'near');assert.equal(picker.houseBox('near').max.z,1);
a.userData.typed.add('near');picker.changed();assert.equal(picker.houseAt(ray).id,'far');
b.visible=false;picker.changed();assert.equal(picker.houseAt(ray),null);
group.clear();
const low=plain('low');low.userData={houseRanges:[{house:'low',first:0,vertices:low.geometry.attributes.position.count}]};
picker.changed();assert.equal(picker.houseAt(ray).id,'low');group.clear();
const batch=new THREE.BatchedMesh(4,100,200,material),g=new THREE.BoxGeometry(2,2,2);
const gid=batch.addGeometry(g),instance=batch.addInstance(gid);
batch.setMatrixAt(instance,new THREE.Matrix4().makeScale(-1,1,1));
batch.userData.instances=[{house:'mirror',id:instance,geometryId:gid}];group.add(batch);picker.changed();
assert.equal(picker.houseAt(ray).id,'mirror');batch.setVisibleAt(instance,false);assert.equal(picker.houseAt(ray),null);
batch.setVisibleAt(instance,true);
const hill=new THREE.Mesh(new THREE.BoxGeometry(4,4,1),material);hill.name='neighbourhood-terrain';hill.position.z=5;group.add(hill);picker.changed();
assert.equal(picker.houseAt(ray),null);hill.name='tree';picker.changed();assert.equal(picker.houseAt(ray).id,'mirror');

hill.name='neighbourhood-roads';picker.changed();assert.equal(picker.houseAt(ray),null,'roads occlude too');
hill.name='neighbourhood-terrain';hill.rotation.x=.3;hill.rotation.y=.2;picker.changed();
for(let i=0;i<80;i++){
 const origin=new THREE.Vector3(Math.sin(i)*8,Math.cos(i*.7)*8,12),target=new THREE.Vector3(0,0,0);
 const r=new THREE.Raycaster(origin,target.sub(origin).normalize());
 const hits=r.intersectObject(batch,false),groundHits=r.intersectObject(hill,false);
 const expected=hits[0]&&(!groundHits[0]||hits[0].distance<=groundHits[0].distance);
 assert.equal(!!picker.houseAt(r),!!expected,'ground cell traversal agrees at ray '+i);
}
hill.name='tree';picker.changed();
ray.ray.origin.x=100;assert.equal(picker.houseAt(ray),null);
group.clear();for(let i=0;i<465;i++)plain('dense'+i,-i*4).position.x=(i%15)*4;picker.changed();ray.ray.origin.x=0;
for(let i=0;i<30;i++)picker.houseAt(ray);
const start=performance.now();for(let i=0;i<100;i++)picker.houseAt(ray);
const ms=(performance.now()-start)/100;console.log('dense street tap ms',ms);assert.ok(ms<8);
assert.equal(picker.houseBox('gone'),null);
console.log('PASS street house picker');
"""

INTEGRATION = VIEW.split('// VIEW_CHECKS:')[0] + r"""
for(const [name,options] of [['plain',{tier:'high'}],['merged',{tier:'low'}],['High',{tier:'high',kit:{}}],['Low',{tier:'low',kit:{}}]])await check('actual '+name,async()=>{
 const d=fixture();d.cover=[];d.houses=Array.from({length:name==='merged'?16:3},(_,i)=>house(-250+i*35,-100,'gable',0,30,24));
 if(name==='merged')d.houses.forEach((h,i)=>h.finish.cladding='wall_'+i);
 if(options.kit)d.mix=[{kit:'suburban_1990s',weight:1}];
 globalThis.testBake=()=>{throw Error('use light');};const v=mount(d,options);
 try{await v.ready;for(const h of d.houses){const box=v.houseBox(h.id);assert.ok(box,'world box '+h.id);
 const at=box.getCenter(new THREE.Vector3()),ray=new THREE.Raycaster(at.clone().add(new THREE.Vector3(0,100,0)),new THREE.Vector3(0,-1,0));
 assert.equal(v.houseAt(ray)?.id,h.id,name+' real range owns its triangles');}
 if(name==='Low')assert.ok(v.group.children.some(m=>m.userData.houseRanges?.length));
 let oldResolve,fetching=false;const old=new Promise(r=>oldResolve=r);
 // A held edit survives both a fetch and acknowledgement, with no snapback.
 const id=d.houses[0].id;v.setHousePicks(id,{colours:{wall:'#ff0000'}});
 d.house_colours={stamp:'fetch',houses:{[id]:{colours:{wall:'#000000'}}}};await v.reload();assert.equal(v.housePicks(id).colours.wall,'#ff0000');
 await v.acceptHouseColours({stamp:'save',houses:{[id]:{colours:{wall:'#ff0000'}}}});v.releaseHousePicks(id);assert.equal(v.housePicks(id).colours.wall,'#ff0000');
 }finally{v.dispose();delete globalThis.testBake;}
});
await check('dense actual street timing',async()=>{
 const d=fixture();d.cover=[];d.houses=Array.from({length:465},(_,i)=>house(-410+(i%25)*34,-470+Math.floor(i/25)*40,'gable',0,30,24));
 const v=mount(d,{stage:{...stage,radius:850}});try{await v.ready;const first=performance.now(),box=v.houseBox(d.houses[100].id);console.log('465-house first index ms',performance.now()-first);const at=box.getCenter(new THREE.Vector3());
 const ray=new THREE.Raycaster(at.clone().add(new THREE.Vector3(0,100,0)),new THREE.Vector3(0,-1,0));
 for(let i=0;i<30;i++)v.houseAt(ray);const times=[];for(let i=0;i<100;i++){const start=performance.now();assert.ok(v.houseAt(ray));times.push(performance.now()-start);}
 times.sort((a,b)=>a-b);console.log('465-house actual tap ms',JSON.stringify({median:times[50],p95:times[95],max:times[99]}));assert.ok(times[95]<8);
 }finally{v.dispose();}
});

await check('acknowledgements reject old fetches and preserve other houses',async()=>{
 const d=fixture();d.cover=[];d.houses=[house(0,-100,'gable',0,30,24),house(60,-100,'gable',0,30,24)];
 let hold=false,release;const gate=new Promise(r=>release=r);
 const v=mount(d,{fetchData:async()=>{const answer=structuredClone(d);if(hold){answer.stamp='refreshed';await gate;}return answer;}});
 try{await v.ready;const [a,b]=d.houses.map(h=>h.id);hold=true;const old=v.reload();
 v.setHousePicks(a,{colours:{wall:'#ff0000'}});
 await v.acceptHouseColours({stamp:'a',houses:{[a]:{colours:{wall:'#ff0000'}}}},a);v.releaseHousePicks(a);
 await v.acceptHouseColours({stamp:'b',houses:{[a]:{colours:{wall:'#000000'}},[b]:{colours:{wall:'#00ff00'}}}},b);
 assert.equal(v.housePicks(a).colours.wall,'#ff0000','late snapshot for another house never undoes this acknowledgement');
 assert.equal(v.housePicks(b).colours.wall,'#00ff00');release();await old;assert.equal(v.data.stamp,'refreshed','the map that was loading still arrives');assert.equal(v.housePicks(a).colours.wall,'#ff0000');assert.equal(v.housePicks(b).colours.wall,'#00ff00');
 hold=false;d.house_colours={stamp:'later',houses:{}};await v.reload();assert.equal(v.housePicks(a),null,'a later fetch is the truth again');
 }finally{release();v.dispose();}
});
console.log(`${passed}/${passed+failed} passed`);if(failed)process.exit(1);
"""

TAPS = r"""
const {streetHouseAt,canEditStreetHouse}=liveModule;
const t=await rig({devices:[{device_id:'lamp',entity_id:'light.lamp',kind:'light',state:'off'}],layoutExtra:{can_edit_house:true}});
try{
 const v=t.view,n={housesReady:true,houseAt:()=>({id:'street',distance:10,point:new THREE.Vector3()}),houseLook:()=>({parts:['wall','roof'],colours:{wall:'#ffffff',roof:'#444444'},materials:{wall:'lap_siding',roof:'asphalt_shingle'}}),housePicks:()=>null,houseBox:()=>new THREE.Box3(new THREE.Vector3(),new THREE.Vector3(1,1,1))};
 v.neighbourhood=n;v.neighbourhoodEnabled=true;v.neighbourhoodBusy=false;v.levels={snapshot:()=>({level:'house'}),tap:()=>false};
 const event={clientX:1200,clientY:800},ray=new THREE.Raycaster();
 v.pick=()=>null;assert.equal(streetHouseAt(v,event,ray,true).id,'street');
 for(const kind of ['house','room','planting','yard']){v.pick=()=>({kind});assert.equal(streetHouseAt(v,event,ray,true),null,kind+' wins');}
 v.pick=()=>null;v.lotGroundAt=()=>({distance:2});assert.equal(streetHouseAt(v,event,ray,true),null);v.lotGroundAt=()=>({distance:20});assert.ok(streetHouseAt(v,event,ray,true));
 for(const level of ['building','floor','room']){v.levels.snapshot=()=>({level});assert.equal(streetHouseAt(v,event,ray,true),null);}
 v.levels.snapshot=()=>({level:'house'});assert.equal(streetHouseAt(v,event,ray,false),null);
 for(const flag of ['panel','kiosk','tabs']){window.location={search:'?'+flag+'=1'};assert.equal(canEditStreetHouse(v,{can_edit_house:true}),false);}
 window.location={search:''};assert.equal(canEditStreetHouse(v,{can_edit_house:false}),false);v.editor=true;assert.equal(canEditStreetHouse(v,{can_edit_house:true}),false);v.editor=false;
 n.housesReady=false;assert.equal(streetHouseAt(v,event,ray,true),null);n.housesReady=true;v.neighbourhoodEnabled=false;assert.equal(streetHouseAt(v,event,ray,true),null);v.neighbourhoodEnabled=true;
 v.neighbourhoodBusy=true;assert.equal(streetHouseAt(v,event,ray,true),null);v.neighbourhoodBusy=false;
 // Exercise the real ring's drag filter and the real tapScene, not a source check.
 await t.tapAt([1200,800]);assert.equal(t.live.houseCard().current(),'street');
 v.pick=()=>({kind:'house'});await t.tapAt([1200,800]);assert.equal(t.live.houseCard().current(),null);
 v.pick=()=>null;t.pointer('pointerdown',[1200,800]);t.pointer('pointermove',[1250,850]);t.pointer('pointerup',[1250,850]);await wait(60);assert.equal(t.live.houseCard().current(),null,'drag never taps');
 await t.tapAt([1200,800]);assert.equal(t.live.houseCard().current(),'street');v.levels=undefined;await t.tap('lamp');assert.equal(t.live.houseCard().current(),null,'marker closes card');
 v.levels={snapshot:()=>({level:'house'}),tap:()=>false};n.houseAt=()=>null;await t.tapAt([1200,800]);assert.equal(t.live.houseCard().current(),null,'empty scenery closes');
 assert.deepEqual(domErrors,[]);console.log('PASS street tap precedence and drag');
}finally{t.cleanup();}
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    assert code == 0
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {k: {**v, 'files': {}} for k, v in manifest.items()}
    code, output = run_node(INTEGRATION, {'root': ROOT.as_posix(), 'kit': kit})
    print(output)
    assert code == 0
    assert run_live(TAPS) == 0
