"""Click real editor model triangles, including merged/atlas and fixture batches."""
import sys
import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from test_twin_yard_reuse_js import PREFIX
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
window.location=globalThis.location;
globalThis.ProgressEvent=class {constructor(type,values){Object.assign(this,values);}};
globalThis.FileReader=class {readAsArrayBuffer(blob){blob.arrayBuffer().then(v=>{this.result=v;this.onloadend?.();});}};
const T=await import('three');
const {GLTFExporter}=await import('three/addons/exporters/GLTFExporter.js');
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {createLibrary}=await import(file('static/twin/editor/library.js'));
const {createFixtureEditor}=await import(file('static/twin/editor/fixtures.js'));
const {rememberImport}=await import(file('static/twin/twin_library.js'));
const {prepareReceivers}=await import(file('static/twin/bake/atlas.js'));
const {prepareBakeModels,bakeModelRoot,isBakeRoot}=await import(file('static/twin/bake/source.js'));
const {createVisibility}=await import(file('static/twin/editor/visibility.js'));
const {fixtureModelHit}=await import(file('static/twin/fixture_models.js'));
const {pointAnchor}=await import(file('static/twin/editor/point_snap.js'));
const {createFixtureGlow}=await import(file('static/twin/live/fixture_glow.js'));
const source=new T.Group(),material=new T.MeshStandardMaterial({name:'screen'});
material.userData.partKey='screen';
source.add(new T.Mesh(new T.BoxGeometry(1,.5,.2),material));
const bytes=await new GLTFExporter().parseAsync(source,{binary:true});
const heavySource=new T.Mesh(new T.BoxGeometry(1,.5,.2,30,30,30),material);
const heavyBytes=await new GLTFExporter().parseAsync(heavySource,{binary:true});
const asset='import-'+'57'.repeat(16),record={id:asset,kind:'furniture',model:'original.glb',files:{'original.glb':true},lods:[],revision:1,
 parts_version:1,parts:[{key:'screen',name:'Screen',triangles:12,has_uv:true,opaque:true}],size:[1,.5,.2]};
rememberImport(record);window.twinManifest={[asset]:record};
const heavyAsset='import-'+'58'.repeat(16),heavyRecord={...record,id:heavyAsset,model:'heavy.glb',files:{'heavy.glb':true}};
rememberImport(heavyRecord);window.twinManifest[heavyAsset]=heavyRecord;
const nativeFetch=fetch;
globalThis.fetch=async(input,opts)=>{
 const url=typeof input==='string'?input:input.url;
 if(url.endsWith('/api/house/twin/plants'))return new Response(JSON.stringify({revision:0,species:{}}));
 if(/^(data:|blob:)/.test(url))return nativeFetch(input,opts);
 if(url.endsWith('/materials/manifest'))return new Response(JSON.stringify({revision:0,entries:{}}));
 if(url.includes('/models/'))return new Response(JSON.stringify(url.includes(heavyAsset)?heavyRecord:record));
 if(url.endsWith('heavy.glb'))return new Response(heavyBytes);
 if(url.endsWith('.glb'))return new Response(bytes);
 throw Error('Unexpected request '+url);
};
const square=(x,y,w=12)=>[[x,y],[x+w,y],[x+w,y+w],[x,y+w]];
const saved=[];
function planFor(kind){
 const b={id:'house',position:[0,0],base:0,rotation:0,
  levels:[{id:'L1',elevation:0,ceiling:9,outline:square(0,0)},{id:'L2',elevation:11,ceiling:9,outline:square(0,0)}],
  joints:[],walls:[],rooms:[{id:'room',kind:'room',level:'L1',polygon:square(0,0),state:'settled'},
   {id:'porch',kind:'porch',level:'L1',polygon:square(20,0),state:'settled'}],
  items:[],openings:[],roof:{sections:[]}};
 const plan={units:'ft',buildings:[b],materials:{},site:{lot:square(-50,-50,100),furniture:[],planting:[]},light_fixtures:{}};
 if(['door','window','gable-window'].includes(kind)){
  b.joints=[{id:'j0',level:'L1',at:[0,0]},{id:'j1',level:'L1',at:[12,0]}];
  b.walls=[{id:'wall',from:[0,0],to:[12,0],joints:['j0','j1'],level:'L1',height:9,thickness:.5,exterior:true,state:'settled'}];
  if(kind==='gable-window')b.roof.sections=[{id:'gable',kind:'gable',ridge:'y',rect:[0,0,12,12],plate:9,pitch:6,overhang:0,level:'L1'}];
  b.openings=[{id:'host',model:asset,kind:kind==='door'?'door':'window',width:3,sill:kind==='door'?0:2,head:7,state:'settled',
   ...(kind==='gable-window'?{section:'gable',gable:'front',x:6,sill:1,head:3}:{wall:'wall',at:6})}];
 }else if(kind==='yard')plan.site.furniture=[{id:'host',asset,at:[40,0],elevation:2}];
 else if(kind.startsWith('lamp'))plan.light_fixtures={'light.host':[{id:'host',shape:'model',model:kind==='lamp-heavy'?heavyAsset:asset,at:[6,6,3],ref:'absolute',mount_normal:[0,0,1],model_frame:{anchors:[],glow:[]}}]};
 else b.items=[{id:'host',asset,object_kind:'furniture',state:'settled',level:kind==='upper'?'L2':'L1',
  host:{floor:kind==='porch'?'porch':'room',u:.5,v:.5},...(kind==='upper'?{host:undefined,at:[6,6,13]}:{})}];
 if(b.items.length)b.items.push({...b.items[0],id:'peer',host:undefined,at:[10,10,kind==='upper'?13:0]});
 if(plan.site.furniture.length)plan.site.furniture.push({...plan.site.furniture[0],id:'peer',at:[45,0]});
 if(kind.startsWith('lamp'))plan.light_fixtures['light.host'].push({...plan.light_fixtures['light.host'][0],id:'peer',at:[10,10,3]});
 return plan;
}
async function setup(kind){
 const plan=planFor(kind),shell=new Element(),host=new Element();shell.className='editor-shell';shell.append(host);document.body.append(shell);
 const view=await mountTwin(host,{plan,kit:{materials:{},manifest:{[asset]:record,[heavyAsset]:heavyRecord}},tier:'low',bake:{},preserveCamera:true});
 while(!view.ready)await new Promise(r=>setTimeout(r,1));
 // A floor cutaway is the normal editor mode while placing room fixtures.
 await view.setEditableLevel('house:'+(kind==='upper'?'L2':'L1'));
 const visibility=createVisibility({storage:null});view.isPiecePickable=visibility.isPickable;
 const signal=new AbortController(),sent=[],errors=[],tools={setTool(){},select(){},selection:()=>({}),haLink:{state:()=>({devices:[]})}};
 const common={view,getPlan:()=>plan,tools,op:async o=>{sent.push(o);},canEdit:()=>true,signal:signal.signal};
 const library=createLibrary({...common,kit:{materials:{}}});
 const editor=createFixtureEditor({...common,library,report:e=>errors.push(String(e))});
 return {kind,view,plan,library,editor,sent,errors,dispose(){signal.abort();view.dispose();shell.remove();}};
}
// Locate a genuinely drawn triangle, with the same range/fixture identity used
// by production selection. Aim an actual camera/ray at its upper face.
function aim(s){
 const rows=[];s.view.scene.updateMatrixWorld(true);
 s.view.scene.traverse(mesh=>{
  if(!mesh.isMesh || !mesh.layers.isEnabled(0))return;
  for(let p=mesh;p;p=p.parent)if(!p.visible)return;
  const g=mesh.geometry,pos=g.attributes.position;if(!pos)return;
  for(let i=0;i<(g.index?.count || pos.count);i+=3){
   const data=(mesh.userData.snapRanges || g.userData.snapRanges)?.find(r=>i>=r.start&&i<r.start+r.count) || mesh.userData;
   const owner=fixtureModelHit({object:mesh,faceIndex:i/3}) || data;
   if(!['host','fixture:host'].includes(owner.pieceId))continue;
   if(g.userData.bakeExcluded || owner.kind==='light_fixture'){
    assert.equal(data.partKey,'screen','every drawn model triangle retains its part');
    if(!s.kind.startsWith('lamp') && s.kind!=='yard')assert.equal(data.buildingId,'house');
   }
   if(!data.partKey && owner.kind!=='light_fixture')continue;
   const ps=[0,1,2].map(j=>new T.Vector3().fromBufferAttribute(pos,g.index?g.index.getX(i+j):i+j).applyMatrix4(mesh.matrixWorld));
   const normal=ps[1].clone().sub(ps[0]).cross(ps[2].clone().sub(ps[0])).normalize();
   if(['door','window','gable-window'].includes(s.kind)?normal.z>-.9:normal.y<.9)continue;
   rows.push({point:ps[0].add(ps[1]).add(ps[2]).divideScalar(3),normal,data});
  }
 });
 assert.ok(rows.length,'real builder emitted host triangles');
 const {point,normal,data}=rows[0];assert.equal(data.partKey || data.kind==='light_fixture'&&'screen','screen');
 s.view.camera.position.copy(point).addScaledVector(normal,.8);s.view.camera.up.set(0,normal.y>.9?0:1,normal.y>.9?-1:0);s.view.camera.lookAt(point);s.view.camera.zoom=4;s.view.camera.updateProjectionMatrix();s.view.camera.updateMatrixWorld(true);
 const rect=s.view.renderer3.domElement.getBoundingClientRect();
 return {event:{clientX:rect.left+rect.width/2,clientY:rect.top+rect.height/2,button:0,pointerId:1,altKey:true},point,normal};
}
function assertHit(s,event){
 const hit=s.library.surfaceAt(event);
 assert.equal(hit?.kind,'model-part',JSON.stringify(hit));assert.equal(hit.pieceId,'host');assert.equal(hit.asset,s.kind==='lamp-heavy'?heavyAsset:asset);assert.equal(hit.partKey,'screen');
 assert.equal(hit.point.length,3);assert.equal(hit.normal.length,3);assert.equal(hit.worldPoint.length,3);
 return hit;
}
async function placeAll(s,event){
 for(const shape of ['point','spot','line','area']){
  s.editor.add('media_player.demo',shape);
  s.editor.pointerDown(event);
  if(shape==='area')s.editor.pointerMove({...event,clientX:event.clientX+20,clientY:event.clientY+20});
  await s.editor.pointerUp(shape==='area'?{...event,clientX:event.clientX+20,clientY:event.clientY+20}:event);
  if(shape==='line'){
   const end={...event,clientX:event.clientX+80};s.editor.pointerDown(end);await s.editor.pointerUp(end);await fire(document,'keydown',{key:'Enter'});
  }
  if(shape==='area')await click(document.getElementById('device-tools').querySelectorAll('button').find(b=>textOf(b)==='Finish'));
  const fixture=s.sent.at(-1)?.fixture;assert.equal(fixture?.shape,shape,JSON.stringify(s.errors));
  fixture.id='fixture:'+crypto.randomUUID();
  const anchors=shape==='line'?fixture.anchors:[fixture.anchor];assert.ok(anchors?.every(a=>a?.host.id==='host'),'saved '+shape+' has model host');
  if(shape==='area')assert.equal(fixture.glow_part,'screen');
 }
 assert.deepEqual(s.errors,[]);
 saved.push({kind:s.kind,plan:s.plan,fixtures:structuredClone(s.sent.map(o=>o.fixture))});
 s.plan.light_fixtures['media_player.demo']=s.sent.map(o=>o.fixture);
 await s.view.rebuild(s.plan);
 const glow=[];s.view.scene.traverse(o=>{for(const m of [].concat(o.material || []))if(m.userData.fixtureModelGlow===s.sent.at(-1).fixture.id)glow.push(m);});
 assert.ok(glow.length,'saved area owns a real glowing model material');assert.ok(glow.every(m=>m.userData.ownGlow));
}
for(const kind of ['room','door','window','gable-window','yard','porch','lamp','lamp-heavy','upper'])for(const atlas of [false,true])await test(kind+(atlas?' after bake models and atlas preparation':' editor batches'),async()=>{
 const s=await setup(kind);try{
  if(atlas){
   const root=s.view.scene.children.find(isBakeRoot);assert.ok(root,'editor registered its real bake source');
   await prepareBakeModels(root);assert.ok(bakeModelRoot(root),'physical model build is ready');
   assert.ok(prepareReceivers(s.view.scene,s.plan).length,'atlas prepared drawn receiving geometry');
  }
  const {event}=aim(s);assertHit(s,event);await placeAll(s,event);
 }finally{s.dispose();}
});
for(const proxy of [true,false])for(const obstruction of ['transparent','untagged','preview','markers','glow','wall','hidden wall','roof','roof group hidden','gutter','terrain','terrain flag'])await test(obstruction+' in front of a model '+(proxy?'with proxy':'without proxy'),async()=>{
 const s=await setup('room');try{
  const {event,point,normal}=aim(s);
  if(!proxy)s.view.pick=()=>null;
  if(obstruction==='preview'){
   // Exercise the actual shape preview while its rectangle is under the ray.
   s.editor.add('media_player.demo','area');s.editor.pointerDown(event);
   s.editor.pointerMove({...event,clientX:event.clientX+3,clientY:event.clientY+3});assertHit(s,event);
   await s.editor.pointerUp({...event,clientX:event.clientX+3,clientY:event.clientY+3});
   await click(document.getElementById('device-tools').querySelectorAll('button').find(b=>textOf(b)==='Finish'));
   assert.equal(s.sent.at(-1)?.fixture?.anchor?.host.id,'host');return;
  }
  if(obstruction==='markers'){
   s.plan.light_fixtures['light.marker']=[{id:'marker',shape:'point',ref:'absolute',at:[point.x/.3048,-point.z/.3048,point.y/.3048+.2]}];
   s.editor.refresh();assert.ok(s.view.scene.getObjectByName('editor-light-fixtures').children.length);assertHit(s,event);return;
  }
  if(obstruction==='glow'){
   const glow=createFixtureGlow(s.view.scene,{shape:'area',fixture_id:'test-glow',at:[point.x/.3048,-point.z/.3048,point.y/.3048+.2],size_ft:[2,2],normal:[0,0,1]});
   try{glow.update([255,255,255],1,true);assert.ok(glow.mesh.visible);assertHit(s,event);}finally{glow.stop();}return;
  }
  const mesh=new T.Mesh(new T.BoxGeometry(1,.02,1),new T.MeshStandardMaterial({transparent:obstruction==='transparent',opacity:obstruction==='transparent'?.4:1}));
  mesh.position.copy(point).addScaledVector(normal,.2);
  if(obstruction.includes('wall')){
   mesh.userData={kind:'wall',pieceId:'blocker',buildingId:'house'};
   s.plan.buildings[0].walls.push({id:'blocker',from:[0,0],to:[12,0],level:'L1',thickness:.5});
   if(obstruction==='hidden wall'){const original=s.view.isPiecePickable;s.view.isPiecePickable=p=>p.id==='blocker'?false:original(p);}
  }
  if(['roof','gutter','terrain'].includes(obstruction))mesh.userData={kind:obstruction,pieceId:'record-less',buildingId:'house'};
  if(obstruction==='terrain flag')mesh.userData={terrain:true};
  s.view.scene.add(mesh);
  if(obstruction==='roof group hidden'){
   mesh.userData={kind:'roof',pieceId:'record-less',buildingId:'house'};
   s.view.groups.roof.add(mesh);s.view.groups.roof.visible=false;
  }
  if(['roof','gutter','terrain','terrain flag'].includes(obstruction)){
   const hit=s.library.surfaceAt(event);
   if(proxy)assert.notEqual(hit?.kind,'model-part','a nearer record-less structure wins over a model proxy');
   else assert.equal(hit,null,'a record-less structure blocks model clicks without a proxy');
  }
  else if(obstruction==='wall')assert.notEqual(s.library.surfaceAt(event)?.kind,'model-part','a nearer real wall wins even over a model proxy');
  else assertHit(s,event);
 }finally{s.dispose();}
});
for(const ref of ['absolute','floor'])for(const normal of [[0,0,1],[1,0,0],[0,0,-1],[.2,.3,.9]])await test('lamp host frame '+ref+' '+normal,async()=>{
 const plan=planFor('lamp'),f=plan.light_fixtures['light.host'][0];f.mount_normal=normal;f.rotation_deg=37;f.offset_ft=.7;
 if(ref==='floor'){Object.assign(plan.buildings[0],{position:[10,20],base:3,rotation:29});Object.assign(f,{ref,building:'house',level:'L2'});}
 const point=[7,8,9],anchor=pointAnchor(plan,{kind:'fixture',id:'host'},point);assert.ok(anchor);
 console.log('FRAME '+JSON.stringify({plan,point,anchor}));
});
console.log('SAVED '+JSON.stringify(saved));
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    assert 'Plant species read failed' not in output, 'mounted fixture must serve the species catalogue'
    print('\n'.join(line for line in output.splitlines() if not line.startswith(('SAVED ', 'FRAME '))))
    if code == 0:
        sys.path.insert(0, str(ROOT))
        from services import twin_fixtures as tf
        for case in json.loads(next(line[6:] for line in output.splitlines() if line.startswith('SAVED '))):
            with patch('services.twin_model_records.get', return_value={'parts': [{'key': 'screen'}]}):
                plan = deepcopy(case['plan'])
                plan['light_fixtures'].pop('media_player.demo', None)
                for fixture in case['fixtures']:
                    assert tf._context_error(plan, tf.validate(fixture)) is None, case['kind']
                    tf.apply_op(plan, {'op': 'add_light_fixture', 'entity_id': 'media_player.demo', 'fixture': fixture})
                    assert plan['light_fixtures']['media_player.demo'][-1]['id'] == fixture['id']
        for line in output.splitlines():
            if not line.startswith('FRAME '):
                continue
            case = json.loads(line[6:])
            frame = tf._anchor_frame(case['plan'], case['anchor']['host'])
            recovered = tf._anchor_transform(case['anchor']['local'], frame[1])
            assert all(abs(a - b) < 1e-7 for a, b in zip(recovered, case['point'])), (recovered, case['point'])
            for change in ('move', 'turn', 'tilt', 'scale', 'delete'):
                before = deepcopy(case['plan'])
                child = tf.validate({'id': 'fixture:00000000-0000-4000-8000-000000000001', 'shape': 'point',
                                     'at': case['point'], 'ref': 'absolute', 'anchor': case['anchor']})
                before['light_fixtures']['light.child'] = [child]
                after = deepcopy(before)
                parent = after['light_fixtures']['light.host'][0]
                if change == 'move':
                    parent['at'][0] += 4
                elif change == 'turn':
                    parent['rotation_deg'] += 90
                elif change == 'tilt':
                    parent['mount_normal'] = [0, 1, 0]
                elif change == 'scale':
                    parent['scale'] = 2
                else:
                    after['light_fixtures']['light.host'] = []
                if change not in ('scale', 'delete'):
                    expected = tf._anchor_transform(case['anchor']['local'], tf._anchor_frame(after, case['anchor']['host'])[1])
                tf.follow_host_moves(before, after)
                child = after['light_fixtures']['light.child'][0]
                if change in ('scale', 'delete'):
                    assert 'anchor' not in child and child['at'] == case['point']
                else:
                    assert child.get('anchor') and all(abs(a-b)<1e-7 for a,b in zip(child['at'],expected)), change
        print('72 saved shapes accepted by server ops; 8 lamp frames agree with Python and follow move/turn/tilt or detach on scale/delete')
    sys.exit(code if code is not None else 1)
