"""Garage geometry, slots, poses and the schema-driven card through real modules."""
import sys
from test_twin_untouched_house_js import COMMON, ROOT, run_node

DRIVER = COMMON + r"""
const D=await import(file('static/twin/garage_door.js'));
const {drawObjectShelf}=await import(file('static/twin/editor/object_shelf.js'));
const {materialLines}=await import(file('static/twin/editor/library.js'));
window.twinObjectSchema=JSON.parse(readFileSync(new URL(file('static/twin/object_schema.json'))));
const material=part=>new THREE.MeshStandardMaterial({name:part});
const flush=()=>new Promise(r=>setImmediate(r));
const spec=width=>({id:'garage',kind:'garage',width,sill:0,head:7});
const finite=door=>door.traverse(o=>{if(o.isMesh)assert.ok([...o.geometry.attributes.position.array].every(Number.isFinite));});
const moving=out=>{const rows=[];out.root.traverse(o=>{if(o.userData.garageOpening)rows.push(o);});return rows;};
for(const width of [8,16])for(const style of ['raised','flat','carriage','full_view'])for(const lites of ['none','top']){
 await test(`build:${width}:${style}:${lites}`,async()=>{
  const door=D.buildGarageDoor({...spec(width),style,lites},{material});finite(door);
  assert.equal(door.userData.garageOpening.sections,4);assert.equal(door.userData.garageOpening.columns,width/4);
  const glass=style==='full_view'||lites==='top';assert.equal(door.children.length,glass?2:1);
  assert.ok(door.children.length<=3);assert.equal(new Set(door.children.map(o=>o.material.name)).size,door.children.length);
  for(const o of door.children){assert.equal(o.material.name,o.userData.part);assert.ok(o.geometry.userData.bakeExcluded);assert.ok(o.userData.garageDoor);}
  assert.equal(door.children.some(o=>o.material.name==='pane'),glass);
  assert.ok(door.children.some(o=>o.material.name===(style==='full_view'?'window_frame':'garage_door')));
  const bounds=new THREE.Box3().setFromObject(door);assert.ok(bounds.min.y>=0&&bounds.max.y<=7);
 });
}
await test('defaults_and_authored_columns_and_sections',async()=>{
 const a=D.buildGarageDoor(spec(16),{material}),b=D.buildGarageDoor({...spec(16),style:'raised',lites:'none'},{material});
 assert.deepEqual(a.children.map(o=>hash(o.geometry.attributes.position)),b.children.map(o=>hash(o.geometry.attributes.position)));
 for(const panels of [undefined,1,3,6])assert.equal(D.buildGarageDoor({...spec(16),panels},{material}).userData.garageOpening.columns,panels>1?panels:4);
 for(const height of [3,8,10])assert.equal(D.buildGarageDoor({...spec(8),head:height},{material}).userData.garageOpening.sections,Math.max(3,Math.round(height/(21/12))));
 const glass=lites=>D.buildGarageDoor({...spec(8),style:'full_view',lites},{material}).children.map(o=>hash(o.geometry.attributes.position));
 assert.deepEqual(glass('top'),glass('none'),'full view ignores lites');
});
await test('generator_slots_follow_item_level_house_then_door_role',async()=>{
 const p=fixture(),b=p.buildings[0],o=b.openings.find(o=>o.id==='garage');o.lites='top';
 const get=out=>moving(out).find(g=>g.userData.garageOpening.building==='a').children;
 b.materials.door={id:'blend'};
 assert.equal(get(await build(p)).find(o=>o.userData.part==='garage_door').material.userData.materialId,'blend');
 b.materials.garage_door={id:'choice'};
 assert.equal(get(await build(p))[0].material.userData.materialId,'choice');
 b.levels[0].materials={garage_door:{id:'blend'}};
 assert.equal(get(await build(p))[0].material.userData.materialId,'blend');
 o.materials={garage_door:{id:'choice'},pane:{id:'blend'}};
 const out=await build(p);const door=get(out);assert.equal(door[0].material.userData.materialId,'choice');
 assert.equal(door.find(o=>o.userData.part==='pane').material.userData.materialId,'blend');
 for(const mesh of door){assert.ok(mesh.parent);assert.ok(!mesh.userData.merged);assert.equal(A.atlasMesh(mesh),false);}
 const S=await import(file('static/twin/surface_kinds.js'));assert.ok(S.ITEM_PARTS.opening.includes('garage_door'));
 const rows=materialLines({kind:'opening',piece:o,building:b},p,kit());
 assert.deepEqual(rows.map(l=>l.target.part),['garage_door','pane','window_frame','casing']);assert.equal(rows[0].label,'Garage door');
 o.lites='none';assert.deepEqual(materialLines({kind:'opening',piece:o,building:b},p,kit()).map(l=>l.target.part),['garage_door','window_frame','casing']);
 assert.deepEqual(o.materials.pane,{id:'blend'});o.style='full_view';assert.ok(materialLines({kind:'opening',piece:o,building:b},p,kit()).some(l=>l.target.part==='pane'));
});
await test('library_model_replaces_generated_door',async()=>{
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const p=fixture(),b=p.buildings[0],o=b.openings.find(o=>o.id==='garage');
 rememberImport({id:'import-garage',kind:'door',revision:1,model:'door.gltf',files:{'door.gltf':true}});o.model='import-garage';
 const vertices=new Float32Array([-1,0,-.1,1,0,-.1,0,2,.1]);
 const gltf={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],
  buffers:[{uri:'data:application/octet-stream;base64,'+Buffer.from(vertices.buffer).toString('base64'),byteLength:36}],
  bufferViews:[{buffer:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-1,0,-.1],max:[1,2,.1]}]};
 const oldFetch=globalThis.fetch;window.location=location;
 globalThis.ProgressEvent=class {constructor(type,values){this.type=type;Object.assign(this,values);}};
 globalThis.fetch=async url=>String(typeof url==='string'?url:url.url).startsWith('data:')?oldFetch(url):new Response(JSON.stringify(gltf));
 try{const out=await build(p);assert.ok(!moving(out).some(g=>g.userData.garageOpening.building==='a'));
 assert.ok(piece(out,'garage').some(o=>!o.userData.pendingImport),'real glTF replaces placeholder');
 assert.ok(piece(out,'garage').every(o=>!o.userData.pendingImport));}finally{globalThis.fetch=oldFetch;}
});
await test('viewer_keeps_one_moving_group_per_opening_across_wall_variants',async()=>{
 const p=fixture();for(const b of p.buildings)b.openings.find(o=>o.kind==='garage').lites='top';
 const out=G.buildTwin(p,kit(),'low',{viewing:true});await out.ready;
 const doors=moving(out);assert.equal(doors.length,2);
 for(const door of doors){assert.equal(door.children.length,2);
  for(let parent=door.parent;parent;parent=parent.parent)assert.ok(!parent.userData.viewingWalls);
 }
});
await test('closed_equals_bind_pose_and_skinning_invariants',async()=>{
 const approx=(a,b,eps=1e-6)=>assert.ok(Math.abs(a-b)<=eps,`expected ${a} ≈ ${b} (diff ${Math.abs(a-b)})`);
 for(const style of ['raised','flat','carriage','full_view']){
  const door=D.buildGarageDoor({...spec(16),style,lites:'top'},{material,inward:-1,setback:.41});
  const {sections,skeleton,bones,track}=door.userData.garageOpening;
  assert.equal(bones.length,sections);assert.equal(skeleton.bones.length,sections);
  approx(track.sectionHeight,(7-.16)/sections);
  const boneBounds=Array.from({length:sections},()=>({minY:Infinity,maxY:-Infinity}));
  for(const mesh of door.children){
   assert.equal(mesh.isSkinnedMesh,true,'part is a SkinnedMesh');
   assert.equal(mesh.frustumCulled,true,'frustum culling enabled on garage SkinnedMesh');
   assert.equal(mesh.skeleton,skeleton,'parts share one Skeleton');
   const pos=mesh.geometry.attributes.position,si=mesh.geometry.attributes.skinIndex,sw=mesh.geometry.attributes.skinWeight;
   assert.equal(si.itemSize,4);assert.equal(sw.itemSize,4);
   assert.equal(si.count,pos.count);assert.equal(sw.count,pos.count);
   const v=new THREE.Vector3(),bind=new THREE.Vector3();
   for(let i=0;i<pos.count;i++){
    const b=si.getX(i);assert.ok(b>=0&&b<sections&&Number.isInteger(b));
    assert.deepEqual([si.getY(i),si.getZ(i),si.getW(i)],[0,0,0]);
    assert.deepEqual([sw.getX(i),sw.getY(i),sw.getZ(i),sw.getW(i)],[1,0,0,0]);
    // Every box (36 non-indexed vertices) belongs to one bone only.
    if(i%36===0){for(let j=i+1;j<i+36;j++)assert.equal(si.getX(j),b,'box never spans two bones');}
    bind.fromBufferAttribute(pos,i);mesh.getVertexPosition(i,v);
    approx(v.x,bind.x);approx(v.y,bind.y);approx(v.z,bind.z);
    boneBounds[b].minY=Math.min(boneBounds[b].minY,bind.y);
    boneBounds[b].maxY=Math.max(boneBounds[b].maxY,bind.y);
   }
  }
  // N3: each geometry row is centred on its own bone segment [bot, top].
  for(let k=0;k<sections;k++){
   const bot=bones[k].position.y,top=bot+track.sectionHeight;
   assert.ok(boneBounds[k].minY>=bot-1e-6&&boneBounds[k].maxY<=top+1e-6,`row ${k} fits inside its bone segment`);
   approx((boneBounds[k].minY+boneBounds[k].maxY)/2,(bot+top)/2,1e-5);
  }
  const closed=new THREE.Box3().setFromObject(door);
  const xInset=style==='raised'||style==='full_view'?.0125:0;
  approx(closed.min.x,-8+.08+xInset);approx(closed.max.x,8-.08-xInset);
  approx(closed.min.y,.08+(style==='carriage'?0:.0125));approx(closed.max.y,7-.08-(style==='carriage'?0:.0125));
  approx(closed.min.z,-1/12);approx(closed.max.z,1/12+(style==='carriage'?.07:0));
  D.garagePose(door,1);D.garagePose(door,0);
  const back=new THREE.Box3().setFromObject(door);
  for(const axis of ['x','y','z']){approx(back.min[axis],closed.min[axis]);approx(back.max[axis],closed.max[axis]);}
 }
});
await test('open_pose_on_horizontal_track_both_inward_signs',async()=>{
 const approx=(a,b,eps=1e-6)=>assert.ok(Math.abs(a-b)<=eps,`expected ${a} ≈ ${b}`);
 for(const inward of [-1,1])for(const setback of [.41,2]){
  const door=D.buildGarageDoor({...spec(16),lites:'top'},{material,inward,setback});
  const ids=door.children.map(o=>[o.uuid,o.geometry.uuid]),closed=new THREE.Box3().setFromObject(door);
  assert.ok(closed.min.z<0&&closed.max.z>0);
  D.garagePose(door,true);
  const open=new THREE.Box3().setFromObject(door);
  assert.ok(inward===-1?open.max.z<-setback:open.min.z>setback,'whole door clears wall and setback');
  assert.ok(Math.abs(open.max.y-open.min.y)<.25,'overhead, flat under the ceiling');
  // Bottom edge sits nearest the opening; top section (pane lites) is furthest inward.
  const pane=door.children.find(o=>o.userData.part==='pane');
  const paneBox=new THREE.Box3().setFromObject(pane);
  const bottomDist=inward===-1?-open.max.z:open.min.z;
  const topDist=inward===-1?-paneBox.min.z:paneBox.max.z;
  const expectedBottom=Math.max(1.25,setback);
  assert.ok(Math.abs(bottomDist-expectedBottom)<.2,'bottom edge sits at the header end of the horizontal track');
  assert.ok(topDist>bottomDist+5,'top section with lites is furthest inward');
  // Rigid rolling up-and-back turns the inside face down (y < -0.99) and the outside face up (y > 0.99).
  for(const bone of door.userData.garageOpening.bones){
   const insideNormal=new THREE.Vector3(0,0,inward).applyQuaternion(bone.quaternion);
   const outsideNormal=new THREE.Vector3(0,0,-inward).applyQuaternion(bone.quaternion);
   assert.ok(insideNormal.y<-.99,`inside face points down (${insideNormal.y})`);
   assert.ok(outsideNormal.y>.99,`outside face points up (${outsideNormal.y})`);
  }
  assert.deepEqual(door.children.map(o=>[o.uuid,o.geometry.uuid]),ids);
  D.garagePose(door,false);
  const restored=new THREE.Box3().setFromObject(door);
  for(const axis of ['x','y','z']){approx(restored.min[axis],closed.min[axis]);approx(restored.max[axis],closed.max[axis]);}
 }
});
await test('garageTrack_rollers_on_path_and_no_overlap',async()=>{
 const R=1.25,height=7,sections=4,L=height/sections;
 const distToTrack=(y,z,inward)=>{
  const dir=inward<0?-1:1;
  // Vertical leg: z=0, y in [-height, 0]
  const dVert=Math.hypot(y-Math.max(-height,Math.min(0,y)),z);
  // Quarter arc: centre (0, dir*R), radius R, y>=0, dir*z in [0, R]
  const dy=y,dz=z-dir*R,dArc=y>=0&&dir*z>=0&&dir*z<=R?Math.abs(Math.hypot(dy,dz)-R):Infinity;
  // Horizontal leg: y=R, dir*z >= R
  const zH=dir*Math.max(R,dir*z),dHoriz=Math.hypot(y-R,z-zH);
  return Math.min(dVert,dArc,dHoriz);
 };
 for(const inward of [-1,1])for(const setback of [.41,2]){
  const track=D.garageTrack({height,sections,inward,setback});
  for(const t of [0,.25,.5,.75,1]){
   const poses=track.pose(t);assert.equal(poses.length,sections);
   for(let k=0;k<sections;k++){
    const [by,bz]=poses[k].position,angle=poses[k].angle;
    const ty=by+L*Math.cos(angle),tz=bz+L*Math.sin(angle);
    assert.ok(distToTrack(by,bz,inward)<1e-6,`bottom roller off track at t=${t} k=${k}`);
    assert.ok(distToTrack(ty,tz,inward)<1e-6,`top roller off track at t=${t} k=${k}`);
    if(k+1<sections){
     const [ny,nz]=poses[k+1].position;
     assert.ok(Math.hypot(ty-ny,tz-nz)<1e-6,`adjacent rollers must coincide at t=${t} k=${k}`);
    }
   }
  }
  const p0=track.pose(0),p1=track.pose(1);
  for(let k=0;k<sections;k++){assert.equal(p0[k].position[1],0);assert.equal(p0[k].angle,0);}
  for(let k=0;k<sections;k++){
   assert.ok(Math.abs(p1[k].position[0]-R)<1e-6,'open on horizontal leg');
   assert.ok(Math.abs(p1[k].angle-inward*Math.PI/2)<1e-6,'open rotated inward');
  }
  assert.ok(inward===-1?p1[sections-1].position[1]<p1[0].position[1]:p1[sections-1].position[1]>p1[0].position[1],'top section furthest inward');
 }
});
await test('low_ceiling_headroom_clamps_radius_and_frustum_bounds_follow_pose',async()=>{
 const approx=(a,b,eps=1e-5)=>assert.ok(Math.abs(a-b)<=eps,`expected ${a} ≈ ${b}`);
 // S1: 7 ft door under 8 ft ceiling (headroom = 1 ft) stays below ceiling when open.
 const low=D.buildGarageDoor({...spec(16),lites:'top'},{material,inward:-1,setback:.41,headroom:1});
 approx(low.userData.garageOpening.track.radius,1-1/12-.05);
 const lowClosed=new THREE.Box3().setFromObject(low);
 D.garagePose(low,1);
 const lowOpen=new THREE.Box3().setFromObject(low);
 assert.ok(lowOpen.max.y<=8,`open door max.y (${lowOpen.max.y}) must stay <= 8 ft ceiling`);
 D.garagePose(low,0);
 const lowBack=new THREE.Box3().setFromObject(low);
 for(const axis of ['x','y','z']){approx(lowBack.min[axis],lowClosed.min[axis]);approx(lowBack.max[axis],lowClosed.max[axis]);}
 // Tall ceiling keeps R = GARAGE_TRACK_RADIUS (1.25 ft).
 const tall=D.buildGarageDoor(spec(16),{material,inward:-1,setback:.41,headroom:3});
 assert.equal(tall.userData.garageOpening.track.radius,D.GARAGE_TRACK_RADIUS);
 // Very small headroom clamps to 0.5 ft minimum.
 const tiny=D.buildGarageDoor(spec(16),{material,inward:-1,setback:.41,headroom:.2});
 assert.equal(tiny.userData.garageOpening.track.radius,.5);
 // Generator passes headroom from level ceiling / wall top minus opening head.
 const p=fixture(),b=p.buildings[0],o=b.openings.find(x=>x.id==='garage');
 b.levels[0].ceiling=8;for(const w of b.walls)w.height=8;o.sill=0;o.head=7;
 const out=await build(p);const genDoor=moving(out).find(g=>g.userData.garageOpening.building==='a');
 assert.ok(genDoor.userData.garageOpening.track.radius<D.GARAGE_TRACK_RADIUS);
 D.garagePose(genDoor,1);
 const genBox=new THREE.Box3().setFromObject(genDoor);
 const ceilingY=((b.base||0)+(b.levels[0].elevation||0)+8)*.3048;
 assert.ok(genBox.max.y<=ceilingY+1e-5,`generated 7ft door under 8ft ceiling stays <= ceiling (${genBox.max.y/.3048} ft vs ${ceilingY/.3048} ft)`);
 // Frustum culling: bounds after garagePose(g, 1) contain the open door and intersect an overhead frustum.
 const door=D.buildGarageDoor({...spec(16),lites:'top'},{material,inward:-1,setback:.41});
 for(const t of [0,.5,1]){
  D.garagePose(door,t);
  for(const mesh of door.children){
   assert.equal(mesh.frustumCulled,true);
   assert.equal(mesh.boundingBox,null);assert.equal(mesh.boundingSphere,null);
   mesh.computeBoundingBox();mesh.computeBoundingSphere();
   const pos=mesh.geometry.attributes.position,v=new THREE.Vector3();
   for(let i=0;i<pos.count;i++){
    mesh.getVertexPosition(i,v);
    assert.ok(mesh.boundingBox.containsPoint(v),`boundingBox contains vertex ${i} at t=${t}`);
    assert.ok(mesh.boundingSphere.distanceToPoint(v)<=1e-4,`boundingSphere contains vertex ${i} at t=${t}`);
   }
  }
 }
 // Camera looking only at the open overhead door (inward z = -5, y = 8.25) sees it; looking away culls it.
 D.garagePose(door,1);
 const cam=new THREE.PerspectiveCamera(40,1,.1,50);
 cam.position.set(0,8.25,-12);cam.lookAt(0,8.25,-5);cam.updateMatrixWorld(true);
 const frustum=new THREE.Frustum().setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse));
 for(const mesh of door.children)assert.equal(frustum.intersectsObject(mesh),true,'open door visible in overhead frustum');
 cam.position.set(0,8.25,20);cam.lookAt(0,8.25,40);cam.updateMatrixWorld(true);
 frustum.setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse));
 for(const mesh of door.children)assert.equal(frustum.intersectsObject(mesh),false,'door culled when behind camera');
 // N4: unused garageEntity export is removed.
 assert.equal('garageEntity' in D,false);
});
await test('low_ceiling_headroom_clears_ceiling_for_all_styles_and_inward_signs',async()=>{
 const approx=(a,b,eps=1e-5)=>assert.ok(Math.abs(a-b)<=eps,`expected ${a} ≈ ${b}`);
 for(const style of ['raised','flat','carriage','full_view']){
  for(const lites of style==='full_view'?['none']:['top','none']){
   for(const inward of [-1,1]){
    const door=D.buildGarageDoor({...spec(16),style,lites},{material,inward,setback:.41,headroom:1});
    D.garagePose(door,1);
    let maxY=-Infinity;
    const v=new THREE.Vector3();
    for(const mesh of door.children){
     const pos=mesh.geometry.attributes.position;
     for(let i=0;i<pos.count;i++){
      mesh.getVertexPosition(i,v);
      v.applyMatrix4(mesh.matrixWorld);
      if(v.y>maxY)maxY=v.y;
     }
    }
    assert.ok(maxY<=8,`${style} lites=${lites} inward=${inward}: open max y (${maxY}) must stay <= 8 ft`);
    assert.ok(maxY-door.position.y<=1,`${style} lites=${lites} inward=${inward}: max y relative to head (${maxY-door.position.y}) must stay <= 1.0 ft`);
    approx(maxY,7.95,1e-5);
    const expectedUp=1/12+(style==='carriage'&&inward<0?.07:0);
    approx(door.userData.garageOpening.track.radius,1-expectedUp-.05);
   }
  }
 }
 // Min (0.5 ft) and max (1.25 ft) radius clamps still apply to carriage doors.
 assert.equal(D.buildGarageDoor({...spec(16),style:'carriage',lites:'top'},{material,inward:-1,setback:.41,headroom:.2}).userData.garageOpening.track.radius,.5);
 assert.equal(D.buildGarageDoor({...spec(16),style:'carriage',lites:'top'},{material,inward:-1,setback:.41,headroom:3}).userData.garageOpening.track.radius,D.GARAGE_TRACK_RADIUS);
});
await test('garageDriver_travel_reverse_jump_and_rest',async()=>{
 const door=D.buildGarageDoor({...spec(16),lites:'top'},{material,inward:-1,setback:.41});
 const driver=D.garageDriver(door);
 assert.equal(D.GARAGE_TRAVEL_S,12);
 assert.equal(driver.t,0);assert.equal(driver.step(1),false,'at rest initially');
 driver.set(true,{animate:false});assert.equal(driver.t,1);assert.equal(driver.step(1),false,'at rest after jump open');
 driver.set(false,{animate:false});assert.equal(driver.t,0);assert.equal(driver.step(1),false,'at rest after jump closed');
 driver.set(true,{animate:true});
 assert.equal(driver.step(6),true,'moving at halfway');assert.ok(Math.abs(driver.t-.5)<1e-9);
 // Reverse mid-travel from 0.5 back toward 0.
 driver.set(false,{animate:true});
 assert.equal(driver.step(3),true,'reversing from 0.5');assert.ok(Math.abs(driver.t-.25)<1e-9);
 assert.equal(driver.step(3),false,'reaches closed and stops');assert.equal(driver.t,0);
 assert.equal(driver.step(1),false,'remains at rest');
});
await test('card_selects_and_single_ops_and_device_hint',async()=>{
 const operations=[],b=fixture().buildings[0],garage=b.openings.find(o=>o.id==='garage');
 const options={canEdit:()=>true,queue:f=>Promise.resolve().then(f),op:async op=>operations.push(op),report:e=>{throw e;}};
 globalThis.fetch=async url=>new Response(JSON.stringify(String(url).endsWith('domain=cover')?[{entity_id:'cover.g',name:'Garage cover',state:'closed'}]:[]));
 const draw=(piece,devices=[])=>{const host=document.createElement('div');document.body.append(host);drawObjectShelf(host,{kind:'opening',piece,building:b},{...options,devices});return host;};
 const host=draw(garage);assert.ok(host.textContent.includes('Not linked. Pick a sensor, or drag a garage door device onto it.'));
 assert.ok(host.querySelector('[aria-label="Open/closed from"]'));
 for(const [label,value,field] of [['Door style','carriage','style'],['Windows','top','lites']]){
  const select=host.querySelector(`[aria-label="${label}"]`);assert.ok(select);select.value=value;fire(select,'change');await new Promise(r=>setImmediate(r));
  assert.equal(operations.length,field==='style'?1:2);assert.deepEqual(operations.at(-1),{op:'set_object',building:b.id,id:garage.id,properties:{[field]:value}});
 }
 const labels=host.querySelector('[aria-label="Door style"]').children.map(o=>o.textContent);assert.deepEqual(labels,['Raised panel','Flat panel','Carriage','Full view glass']);
 for(const kind of ['window','slider','passage']){const card=draw({...garage,kind});assert.equal(card.querySelector('[aria-label="Door style"]'),null);assert.equal(card.querySelector('[aria-label="Windows"]'),null);assert.equal(card.querySelector('[aria-label="Home Assistant"]'),null);}
 const doorCard=draw({...garage,kind:'door'}),doorStyle=doorCard.querySelector('[aria-label="Door style"]');
 assert.ok(doorStyle);assert.equal(doorStyle.value,'six_panel');
 doorStyle.value='two_panel';fire(doorStyle,'change');await flush();
 assert.deepEqual(operations.at(-1),{op:'set_object',building:b.id,id:garage.id,properties:{door_style:'two_panel'}});
 b.devices=[{device:'g',host:{opening:garage.id}}];
 const linked=draw(garage,[{device_id:'g',kind:'garage',entity_id:'cover.g'}]);
 assert.equal(linked.querySelector('[aria-live="polite"]').textContent,'Follows cover.g (placed on this door)');
 assert.ok(!linked.textContent.includes('Unavailable'));
 await flush();
 assert.equal(linked.querySelector('[aria-live="polite"]').textContent,'Follows Garage cover (placed on this door) · Closed');
});
await test('garageLink_precedence_and_legacy_markers',async()=>{
 const p=fixture(),b=p.buildings[0],o=b.openings.find(o=>o.id==='garage');
 const cover={building:b.id,host:{opening:o.id},device_id:'g',kind:'garage',entity_id:'cover.g'};
 const sensor={...cover,device_id:'s',kind:'contact',entity_id:'binary_sensor.x'};
 o.entity='binary_sensor.picked';
 assert.deepEqual(D.garageLink({devices:[cover]},p,b.id,o.id),{entity:o.entity,source:'picked',device:null});
 delete o.entity;
 assert.deepEqual(D.garageLink({devices:[cover,sensor]},p,b.id,o.id),{entity:'cover.g',source:'placed',device:'g'});
 assert.deepEqual(D.garageLink({devices:[sensor]},p,b.id,o.id),{entity:'binary_sensor.x',source:'placed',device:'s'});
 assert.deepEqual(D.garageLink({markers:[sensor]},p,b.id,o.id),{entity:'binary_sensor.x',source:'placed',device:'s'});
 const none={entity:null,source:null,device:null};
 assert.deepEqual(D.garageLink(null,null,b.id,o.id),none);
 assert.deepEqual(D.garageLink(undefined,undefined,b.id,o.id),none);
 assert.deepEqual(D.garageLink({devices:[{...cover,kind:'blind'},{...cover,entity_id:'light.x'}, {...sensor,building:'other'}, {...sensor,host:{opening:'other'}}]},p,b.id,o.id),none);
 assert.deepEqual(D.garageLink({},p,b.id,o.id),none);
 o.entity='';assert.deepEqual(D.garageLink({},p,b.id,o.id),none);
 assert.deepEqual(D.garageLink({devices:[{...sensor,device_id:undefined}]},{},b.id,o.id),{entity:'binary_sensor.x',source:'placed',device:null});
 // N1: placed binary_sensor must be door-like (garage_door, door, opening, or missing device_class); picked is always trusted.
 const motion={...sensor,device_id:'m',entity_id:'binary_sensor.motion',device_class:'motion'};
 assert.deepEqual(D.garageLink({devices:[motion]},p,b.id,o.id),none,'placed motion sensor does not drive');
 for(const dc of ['garage_door','door','opening',undefined,null,'']){
  const ok={...sensor,device_id:'ok',entity_id:'binary_sensor.ok',device_class:dc};
  assert.deepEqual(D.garageLink({devices:[ok]},p,b.id,o.id),{entity:'binary_sensor.ok',source:'placed',device:'ok'},`placed ${dc} drives`);
 }
 o.entity='binary_sensor.motion';
 assert.deepEqual(D.garageLink({devices:[motion]},p,b.id,o.id),{entity:'binary_sensor.motion',source:'picked',device:null},'picked motion sensor still drives');
});
await test('garageTarget_state_mapping',async()=>{
 for(const [entity,state,open,moving] of [
  ['cover.g','open',true,false],['cover.g','opening',true,true],['cover.g','closing',false,true],['cover.g','closed',false,false],
  ['binary_sensor.x','on',true,false],['binary_sensor.x','off',false,false],['binary_sensor.x','open',false,false],
  ['cover.g','unavailable',false,false],['binary_sensor.x','unavailable',false,false],['cover.g','unknown',false,false],['light.x','on',false,false],
  [null,'open',false,false],['cover.g',null,false,false]]){
  assert.deepEqual(D.garageTarget(entity,state===null?undefined:{state}),{open,moving});
 }
});
const garageRows=[{entity_id:'cover.blind',name:'A blind',state:'closed',device_class:'shade'},
 {entity_id:'cover.g',name:'Garage cover',state:'opening',device_class:'garage'},
 {entity_id:'binary_sensor.other',name:'Other sensor',state:'on'},
 {entity_id:'binary_sensor.x',name:'Door sensor',state:'on',device_class:'door'}];
async function garageCard({entity,model=null,placed=false,editable=true,rows=garageRows,fail=false,saveError=null,waitForSave=null}={}){
 const operations=[],errors=[],b=fixture().buildings[0],piece={...b.openings.find(o=>o.id==='garage'),entity,model};
 b.openings=b.openings.map(o=>o.id===piece.id?piece:o);
 if(placed)b.devices=[{device:'g',host:{opening:piece.id}}];
 const urls=[];globalThis.fetch=async url=>{urls.push(String(url));const ha=String(url).includes('domain=');if(fail&&ha)throw new Error('offline');return new Response(JSON.stringify(ha?rows.filter(r=>r.entity_id.startsWith(String(url).split('domain=')[1]+'.')):[]));};
 const host=document.createElement('div');document.body.append(host);
 drawObjectShelf(host,{kind:'opening',piece,building:b},{canEdit:()=>editable,queue:f=>Promise.resolve().then(f),op:async op=>{operations.push(op);if(waitForSave)await waitForSave;if(saveError)throw saveError;},report:e=>{if(saveError)errors.push(e);else throw e;},devices:[{device_id:'g',kind:'garage',entity_id:'cover.g'}]});
 await flush();return {host,operations,b,piece,urls,errors};
}
await test('garage_card_trims_typed_id_and_clears_whitespace',async()=>{
 const {host,operations}=await garageCard();const input=host.querySelector('[aria-label="Open/closed from"]');
 input.value='  binary_sensor.x  ';await fire(input,'change');await flush();
 assert.equal(operations.at(-1).properties.entity,'binary_sensor.x');assert.equal(input.value,'binary_sensor.x');
 assert.equal(host.querySelector('[aria-live="polite"]').textContent,'Follows Door sensor (picked here) · Open');
 input.value='   ';await fire(input,'change');await flush();
 assert.equal(operations.at(-1).properties.entity,null);assert.equal(input.value,'');
 assert.ok(host.querySelector('[aria-label="Clear open/closed entity"]').hidden);
});
await test('garage_card_waits_for_save_before_changing_status',async()=>{
 let settle;const waitForSave=new Promise(resolve=>{settle=resolve;});
 const {host}=await garageCard({placed:true,waitForSave});
 const input=host.querySelector('[aria-label="Open/closed from"]'),status=host.querySelector('[aria-live="polite"]'),clear=host.querySelector('[aria-label="Clear open/closed entity"]');
 input.value='binary_sensor.x';await fire(input,'change');await flush();
 assert.equal(status.textContent,'Follows Garage cover (placed on this door) · Open');assert.ok(clear.hidden);
 settle();await flush();
 assert.equal(status.textContent,'Follows Door sensor (picked here) · Open');assert.equal(clear.hidden,false);
});
await test('garage_card_refused_save_restores_saved_link_and_input',async()=>{
 for(const options of [{entity:'binary_sensor.x',placed:true},{placed:true},{}]){
  const saveError=new Error('Refused');const {host,errors}=await garageCard({...options,saveError});
  const input=host.querySelector('[aria-label="Open/closed from"]'),status=host.querySelector('[aria-live="polite"]'),clear=host.querySelector('[aria-label="Clear open/closed entity"]');
  const before=status.textContent,hidden=clear.hidden;
  input.value='light.garage';await fire(input,'change');await flush();
  assert.equal(status.textContent,before);assert.equal(input.value,options.entity||'');assert.equal(clear.hidden,hidden);
  await click(clear);await flush();
  assert.equal(status.textContent,before);assert.equal(input.value,options.entity||'');assert.equal(clear.hidden,hidden);
  assert.deepEqual(errors,options.entity?[saveError,saveError]:[saveError]);
 }
});
await test('garage_card_pick_clear_empty_and_suggestion_order',async()=>{
 const {host,operations,b,piece,urls}=await garageCard();const input=host.querySelector('[aria-label="Open/closed from"]');
 assert.equal(input.type,'text');assert.equal(input.parentElement.localName,'label');assert.ok(input.parentElement.textContent.includes('Open/closed from'));
 assert.deepEqual(host.querySelector('datalist').children.map(o=>o.value),['cover.g','binary_sensor.x','cover.blind','binary_sensor.other']);
 assert.ok(urls.some(u=>u.endsWith('domain=cover'))&&urls.some(u=>u.endsWith('domain=binary_sensor')));
 const clear=host.querySelector('[aria-label="Clear open/closed entity"]');assert.ok(clear.hidden);
 input.value='binary_sensor.x';await fire(input,'change');await flush();
 const expected=entity=>({op:'set_object',building:b.id,id:piece.id,properties:{entity}});
 assert.deepEqual(operations,[expected('binary_sensor.x')]);assert.equal(clear.hidden,false);
 assert.equal(host.querySelector('[aria-live="polite"]').textContent,'Follows Door sensor (picked here) · Open');
 // N7: unchanged trimmed value sends no op.
 input.value='  binary_sensor.x  ';await fire(input,'change');await flush();
 assert.deepEqual(operations,[expected('binary_sensor.x')]);assert.equal(input.value,'binary_sensor.x');
 await click(clear);await flush();assert.deepEqual(operations.at(-1),expected(null));assert.equal(input.value,'');assert.ok(clear.hidden);
 input.value='   ';await fire(input,'change');await flush();assert.deepEqual(operations,[expected('binary_sensor.x'),expected(null)]);assert.equal(input.value,'');
});
await test('garage_card_library_model_appends_note_and_keeps_picker',async()=>{
 const note=' · A Library model does not open; clear the model to animate.';
 const linked=await garageCard({entity:'binary_sensor.x',model:'import-garage'});
 assert.equal(linked.host.querySelector('[aria-live="polite"]').textContent,'Follows Door sensor (picked here) · Open'+note);
 const input=linked.host.querySelector('[aria-label="Open/closed from"]');assert.ok(input&&!input.disabled);
 input.value='cover.g';await fire(input,'change');await flush();
 assert.equal(linked.operations.at(-1).properties.entity,'cover.g');
 assert.equal(linked.host.querySelector('[aria-live="polite"]').textContent,'Follows Garage cover (picked here) · Open'+note);
 const unlinked=await garageCard({model:'import-garage'});
 assert.equal(unlinked.host.querySelector('[aria-live="polite"]').textContent,'Not linked. Pick a sensor, or drag a garage door device onto it.'+note);
});
await test('garage_card_status_and_offline_and_readonly',async()=>{
 for(const [options,text] of [
  [{entity:'binary_sensor.x',placed:true},'Follows Door sensor (picked here) · Open'],
  [{placed:true},'Follows Garage cover (placed on this door) · Open'],
  [{},'Not linked. Pick a sensor, or drag a garage door device onto it.'],
  [{entity:'cover.missing'},'Follows cover.missing (picked here) · Unavailable'],
  [{entity:'cover.blind'},'Follows A blind (picked here) · Closed'],
  [{entity:'binary_sensor.x',rows:[]},'Home Assistant is not connected.'],
  [{entity:'binary_sensor.x',fail:true},'Home Assistant is not connected.']]){
  const {host}=await garageCard(options);assert.equal(host.querySelector('[aria-live="polite"]').textContent,text);
  if(options.entity)assert.equal(host.querySelector('[aria-label="Open/closed from"]').value,options.entity);
 }
 const {host,operations}=await garageCard({entity:'binary_sensor.x',editable:false});
 const input=host.querySelector('[aria-label="Open/closed from"]'),clear=host.querySelector('[aria-label="Clear open/closed entity"]');assert.ok(input.disabled&&clear.disabled);
 input.value='cover.g';await fire(input,'change');await click(clear);await flush();assert.deepEqual(operations,[]);
});
await test('garage_card_offline_save_and_clear_reveals_placed_link',async()=>{
 const offline=await garageCard({fail:true});const input=offline.host.querySelector('[aria-label="Open/closed from"]');
 input.value='binary_sensor.typed';await fire(input,'change');await flush();
 assert.equal(offline.operations.at(-1).properties.entity,'binary_sensor.typed');assert.equal(input.value,'binary_sensor.typed');
 assert.equal(offline.host.querySelector('[aria-live="polite"]').textContent,'Home Assistant is not connected.');
 const linked=await garageCard({entity:'binary_sensor.x',placed:true});
 await click(linked.host.querySelector('[aria-label="Clear open/closed entity"]'));await flush();
 assert.equal(linked.host.querySelector('[aria-live="polite"]').textContent,'Follows Garage cover (placed on this door) · Open');
});
await test('live_modes_follow_picked_sensor_placed_sensor_and_existing_cover',async()=>{
 const {mountModes}=await import(file('static/twin/live/modes.js'));
 for(const picked of [true,false])for(const entity of ['cover.g','binary_sensor.x']){
  const p=fixture(),b=p.buildings[0],o=b.openings.find(o=>o.id==='garage');if(picked)o.entity=entity;
  const scene=new THREE.Scene(),door=D.buildGarageDoor(o,{material});
  door.position.set(2,3,4);door.rotation.y=.4;door.scale.setScalar(.3048);
  Object.assign(door.userData.garageOpening,{building:b.id,opening:o.id});scene.add(door);
  const canvas=document.createElement('canvas');document.body.append(canvas);
  const frameSteps=new Set();
  const step=s=>{for(const fn of [...frameSteps])fn(s);};
  const view={scene,tier:'low',frameSteps,renderer3:{domElement:canvas},camera:new THREE.PerspectiveCamera(),controls:{target:new THREE.Vector3()},groups:{levels:{}},plan:p};
  let stale=false;const states={[entity]:{state:entity.startsWith('cover.')?'opening':'on'},'cover.other':{state:'closed'}};
  const placed={building:b.id,host:{opening:o.id},at:[1,1,1],device_id:'g',kind:entity.startsWith('cover.')?'garage':'contact',entity_id:picked?'cover.other':entity};
  const live={layout:()=>({markers:[placed],rooms:[]}),peek:()=>states,state:id=>states[id],stale:()=>stale,rooms:()=>[],subscribe:()=>()=>{},energy:()=>({}),setMode(){},getMode:()=> 'all'};
  const reference=door.clone();reference.updateWorldMatrix(true,true);
  const soundCentre=new THREE.Box3().setFromObject(reference).getCenter(new THREE.Vector3());
  const modes=mountModes(view,live);
  const travel=()=>door.userData.garageOpening.travel;
  const sound=view.garageSoundPoints(),row=sound[0],at=row.at;
  try{
   assert.equal(row.id,`garage:${b.id}:${o.id}`);assert.equal(row.type,'garage_door');assert.equal(row.size_ft,o.width);assert.equal(row.t,0);assert.equal(row.indoor,false);
   for(const [i,value] of [soundCentre.x/.3048,-soundCentre.z/.3048,soundCentre.y/.3048].entries())
    assert.ok(Math.abs(row.at[i]-value)<1e-6);
   assert.equal(travel(),1,'first update after mount jumps to initial state');
   assert.equal(frameSteps.size,0,'no frame step after initial jump');
   stale=true;modes.update();assert.equal(travel(),0,'stale jumps closed');assert.equal(frameSteps.size,0);
   stale=false;modes.update();assert.equal(travel(),1,'recovery after stale jumps to current state');assert.equal(frameSteps.size,0);
   states[entity].state=entity.startsWith('cover.')?'closing':'off';modes.update();
   assert.equal(travel(),1,'fresh -> fresh change animates');assert.equal(frameSteps.size,1);
   step(6);assert.ok(Math.abs(travel()-.5)<1e-6);assert.equal(frameSteps.size,1);
   assert.equal(view.garageSoundPoints(),sound);assert.equal(sound[0],row);assert.equal(row.at,at);assert.equal(row.t,1);
   step(6);assert.equal(travel(),0);assert.equal(frameSteps.size,0,'deregisters when at rest');assert.equal(row.t,0);
   states[entity].state=entity.startsWith('cover.')?'open':'on';modes.update();
   assert.equal(travel(),0,'opening animates');assert.equal(frameSteps.size,1);
   step(6);assert.ok(Math.abs(travel()-.5)<1e-6);
   assert.equal(row.t,1);
   states[entity].state=entity.startsWith('cover.')?'closing':'off';modes.update();
   step(3);assert.ok(Math.abs(travel()-.25)<1e-6,'reverses mid-travel');
   states[entity].state='unavailable';modes.update();assert.equal(frameSteps.size,1);
   step(12);assert.equal(travel(),0);assert.equal(frameSteps.size,0);
   // Mid-travel stop() jumps closed and removes the frame step.
   states[entity].state=entity.startsWith('cover.')?'open':'on';modes.update();step(3);
   assert.ok(travel()>0&&frameSteps.size===1);
   stale=true;modes.update();assert.equal(row.t,0,'stale snaps silently');
   stale=false;modes.update();states[entity].state=entity.startsWith('cover.')?'closed':'off';modes.update();step(3);
   assert.ok(travel()>0&&frameSteps.size===1&&row.t===1,'stop still exercises a moving door');
  }finally{modes.stop();canvas.remove();}
  assert.equal(travel(),0,'stop jumps closed');
  assert.equal(frameSteps.size,0,'stop removes frame step');
  assert.equal(view.garageSoundPoints,undefined);assert.equal(sound.length,0);assert.equal(row.t,0);
 }
});
await test('live_modes_recollects_garage_doors_on_twinrebuilt_and_removes_listener_on_stop',async()=>{
 const {mountModes}=await import(file('static/twin/live/modes.js'));
 const p=fixture(),b=p.buildings[0],o=b.openings.find(o=>o.id==='garage');o.entity='cover.g';
 const scene=new THREE.Scene();
 const makeDoor=()=>{const d=D.buildGarageDoor(o,{material});Object.assign(d.userData.garageOpening,{building:b.id,opening:o.id});return d;};
 const first=makeDoor();scene.add(first);
 const host=document.createElement('main'),canvas=document.createElement('canvas');host.append(canvas);document.body.append(host);
 const frameSteps=new Set();
 const step=s=>{for(const fn of [...frameSteps])fn(s);};
 const view={scene,tier:'low',frameSteps,renderer3:{domElement:canvas},camera:new THREE.PerspectiveCamera(),controls:{target:new THREE.Vector3()},groups:{levels:{}},plan:p};
 const states={'cover.g':{state:'closed'}};
 const live={layout:()=>({markers:[],rooms:[]}),peek:()=>states,state:id=>states[id],stale:()=>false,rooms:()=>[],subscribe:()=>()=>{},energy:()=>({}),setMode(){},getMode:()=>'all'};
 const modes=mountModes(view,live);
 try{
  // Start opening so a frameStep is active when twinrebuilt fires.
  states['cover.g'].state='open';modes.update();step(3);
  assert.ok(first.userData.garageOpening.travel>0&&frameSteps.size===1);
  const travelBeforeYard=first.userData.garageOpening.travel;
  host.dispatchEvent(new Event('twinyardrebuilt'));
  assert.equal(first.userData.garageOpening.travel,travelBeforeYard,'yard rebuild does not snap a moving door');
  assert.equal(frameSteps.size,1,'yard rebuild retains the active animation');
  step(1);assert.ok(first.userData.garageOpening.travel>travelBeforeYard,'door continues moving after yard rebuild');
  // Simulate viewer rebuild replacing the door group.
  scene.remove(first);const rebuilt=makeDoor(),parent=new THREE.Group();
  parent.position.set(4,2,-6);parent.rotation.y=.6;parent.scale.setScalar(.3048);
  parent.add(rebuilt);scene.add(parent);
  const reference=parent.clone();reference.updateWorldMatrix(true,true);
  const centre=new THREE.Box3().setFromObject(reference).getCenter(new THREE.Vector3());
  assert.equal(rebuilt.userData.garageOpening.travel,0,'fresh rebuilt door starts closed');
  host.dispatchEvent(new Event('twinrebuilt'));
  for(const [i,value] of [centre.x/.3048,-centre.z/.3048,centre.y/.3048].entries())
   assert.ok(Math.abs(view.garageSoundPoints()[0].at[i]-value)<1e-6,
    'cold rebuilt parent transform reaches the sound position before a render');
  assert.equal(rebuilt.userData.garageOpening.travel,1,'twinrebuilt jumps new door to current target');
  assert.equal(frameSteps.size,0,'twinrebuilt drops old animation step');
  // Later fresh change animates the rebuilt door.
  states['cover.g'].state='closed';modes.update();
  assert.equal(frameSteps.size,1);step(6);
  assert.ok(Math.abs(rebuilt.userData.garageOpening.travel-.5)<1e-6,'rebuilt door animates on next change');
 }finally{modes.stop();host.remove();}
 // Listener removed in stop(): dispatching twinrebuilt after stop must not touch a new door.
 const afterStop=makeDoor();scene.add(afterStop);states['cover.g'].state='open';
 host.dispatchEvent(new Event('twinrebuilt'));
 assert.equal(afterStop.userData.garageOpening.travel,0,'stop() removed twinrebuilt listener');
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'editable': True}, timeout=180)
    print(output)
    sys.exit(code or 0)
