"""Cook-only fallback pieces use saved light and independent lamp ranges."""
from test_twin_baked_layout_js import run
SCRIPT = r"""
const {unpackPack}=await import(file('tests/cooked_helpers.js'));
const {writeCookedScene}=await import(file('static/twin/cooked/writer.js'));
const {readArray,validateScene}=await import(file('static/twin/cooked/format.js'));
const {rebuildMaterial}=await import(file('static/twin/cooked/materials.js'));
const {rebuildDraws}=await import(file('static/twin/cooked/viewer.js'));
const {rebuildLamps}=await import(file('static/twin/cooked/light.js'));
const {cookLowPiece,frozenLight,underwaterColour,trueOpacity}=await import(file('static/twin/cooked/low_pieces.js'));
const {underwaterMaterial}=await import(file('static/twin/effects/underwater.js'));
const {ownGlow}=await import(file('static/twin/own_glow.js'));
const host=new THREE.Scene(),nodes=[];
function piece(name,material=new THREE.MeshStandardMaterial(),geometry=new THREE.PlaneGeometry()) {const mesh=new THREE.Mesh(geometry,material);mesh.name=name;host.add(mesh);nodes.push(mesh);return mesh;}
const m=()=>new THREE.MeshStandardMaterial();
const opaque=m();opaque.transparent=true;opaque.userData={viewingOpaque:true,baseOpacity:1};piece('solar',opaque);
const pane=m();pane.transparent=true;pane.opacity=.3;pane.userData={viewingOpaque:true,paneBaseOpacity:.3};
const cross=new THREE.BufferGeometry().setAttribute('position',new THREE.Float32BufferAttribute([-2,0,0,0,1,0,0,-1,0,2,0,0],3));cross.setIndex([0,1,2,1,3,2]);cross.computeVertexNormals();piece('pane',pane,cross);
for(const name of ['bottles','vent','fire glass','robot','floor','screen']) {const mat=m();if(name==='screen'){mat.emissive.setRGB(.2,.4,.6);mat.emissiveIntensity=2;mat.userData={fixtureModelGlow:'screen'};ownGlow(mat);}piece(name,mat);}
const top=piece('cap',m());top.material.name='viewing_wall_top';top.visible=false;
const water=underwaterMaterial(m(),{height:10},{tier:'low'});const pool=piece('pool',water.material);pool.rotateX(-Math.PI/2);pool.position.y=1;
const flame=piece('flame',new THREE.ShaderMaterial());flame.userData.fireFlame=true;const smoke=piece('smoke',new THREE.ShaderMaterial());smoke.userData.fireSmoke=true;
const sprite=new THREE.Sprite();sprite.name='marker';host.add(sprite);
const granite=m();granite.onBeforeCompile=()=>{};granite.customProgramCacheKey=()=> 'granite-neutral-light-1';piece('granite',granite);
const unknown=m();unknown.onBeforeCompile=()=>{};unknown.customProgramCacheKey=()=> 'unknown hook';piece('unknown',unknown);
const diffuse=m();diffuse.userData={fixtureModelGlow:'a',fixtureModelGlowIds:['a','b']};diffuse.emissive.setRGB(1,.5,.2);diffuse.emissiveIntensity=2;
const diffuser=piece('diffuser',diffuse,cross);diffuser.userData.snapRanges=[{fixtureId:'a',start:0,count:1},{fixtureId:'b',start:1,count:3}];
const skinGeo=new THREE.PlaneGeometry();skinGeo.setAttribute('skinIndex',new THREE.Uint16BufferAttribute(new Uint16Array(16),4));skinGeo.setAttribute('skinWeight',new THREE.Float32BufferAttribute([1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0],4));
const skin=new THREE.SkinnedMesh(skinGeo,pane),bone=new THREE.Bone();skin.add(bone);skin.bind(new THREE.Skeleton([bone],[new THREE.Matrix4()]));bone.position.x=5;host.add(skin);nodes.push(skin);
const lamp=(id,members)=>({id,members,name:id,on:true,rgb:[1,.5,.2],onRgb:[1,.5,.2],glow:{rgb:[1,.5,.2],level:1}});
const source={scene:host,frame:{color:[],depth:[],plantNodes:[],nodes},look:{sun:{direction:[0,1,0],rgb:[3,3,3]},fill:{top:[.4,.5,.6],side:[.2,.3,.4],bottom:[.1,.2,.3]},sky:[0,0,0]},lamps:[lamp('group',['entity.a','other']),lamp('b',['entity.b'])],glowState:{bulbs:[{key:'a',layer:'group',level:2,onLevel:2},{key:'b',layer:'b',level:1,onLevel:1}]},reflections:{placeForPoint:p=>p.x<0?1:2,places:[{index:1,slot:2,avg:new THREE.Vector3(.1,.2,.3)},{index:2,slot:1,avg:new THREE.Vector3(.4,.5,.6)}]},beforeRender(){host.updateMatrixWorld(true);}};
const camera={position:[0,4,9],target:[0,0,0],up:[0,1,0],fov:40,near:.1,far:100};
const snapshot=()=>nodes.map(n=>({g:n.geometry,m:n.material,attrs:Object.entries(n.geometry.attributes).map(([key,a])=>[key,a,[...a.array]]),visible:n.visible}));let final;
const views=[{name:'overview',camera,show(){top.visible=false;}},{name:'cut',camera,show(){top.visible=true;final=snapshot();}}];
const {scene,packer}=await writeCookedScene({source,views,pause:async()=>{}});assert.deepEqual(snapshot(),final);
const packed=await unpackPack(await packer.finish(scene,{baked:'a'.repeat(32),round:1}));
for(const r of scene.report){assert.deepEqual(r.left.filter(x=>x.reason!=='light writer').map(x=>x.name).sort(),['flame','marker','smoke','unknown']);assert(r.left.find(x=>x.name==='flame').reason.startsWith('not in this test'));assert(r.left.find(x=>x.name==='unknown').reason.includes('hook'));}
assert.equal(scene.report[1].triangles-scene.report[0].triangles,2);
const glass=scene.draws.find(d=>scene.materials[d.show[0]?.material]?.options.rich==='glass');assert(glass);
const places=readArray(scene.geometries[glass.geometry].attributes.bakedPlace,packed.files);assert(places.includes(1)&&places.includes(2));assert.deepEqual([...places.slice(0,3)],[2,2,2],'place indices resolve to saved reflection slots');assert.equal(scene.materials[glass.show[0].material].options.kind,'glass');
assert.equal(readArray(glass.show[0].index,packed.files).length,6);assert.equal(scene.draws.filter(d=>d.show[0]&&scene.materials[d.show[0].material].options.rich==='glass').reduce((n,d)=>n+readArray(d.show[0].index,packed.files).length,0),12);assert.equal(trueOpacity(opaque),1);assert.equal(trueOpacity(pane),.3);
assert.equal(scene.geometries[glass.geometry].attributes.position.length/3,6,'shared glass corners split');
const glassPositions=scene.draws.filter(d=>d.show[0]&&scene.materials[d.show[0].material].options.rich==='glass').flatMap(d=>[...readArray(scene.geometries[d.geometry].attributes.position,packed.files)]);assert(glassPositions.some(v=>v>4),'skin current pose reaches world positions');
const fadedGlow=diffuse.clone();fadedGlow.transparent=true;fadedGlow.opacity=.4;
const glowProbe=new THREE.Mesh(new THREE.PlaneGeometry(),fadedGlow);
const glowCook=await cookLowPiece(glowProbe,{material:fadedGlow,start:0,end:6},source,camera,async()=>{});
assert(glowCook.geometry.attributes.color);assert(glowCook.userData.cookedDiffusers.length);assert(glowCook.material.isMeshBasicMaterial);
const emission=m();emission.color.setRGB(.5,.5,.5);emission.emissive.setRGB(.2,.3,.4);emission.emissiveIntensity=2;
const e=piece('emission probe',emission);e.position.x=-2;host.updateMatrixWorld(true);
const frozen=await cookLowPiece(e,{material:emission,start:0,end:6},source,camera,async()=>{});
const colour=frozen.geometry.attributes.color;for(let c=0;c<3;c++)assert(Math.abs(colour.array[c]-([.2,.4,.6][c]*.5+[.2,.3,.4][c]*2))<1e-6);
const slope=piece('sloped pool probe',water.material);slope.rotation.x=.8;host.updateMatrixWorld(true);
const submerged=await cookLowPiece(slope,{material:water.material,start:0,end:6},source,camera,async()=>{});assert(submerged.geometry.attributes.position.count>6,'depth-varying triangles subdivided');
assert.deepEqual(frozenLight(source,1,new THREE.Vector3(0,1,0)),[.2,.4,.6]);assert.deepEqual(frozenLight(source,2,new THREE.Vector3(0,1,0)),[.8,1,1.2]);
const up=frozenLight(source,0,new THREE.Vector3(0,1,0)),down=frozenLight(source,0,new THREE.Vector3(0,-1,0));assert(up.every((v,i)=>v>down[i]));
assert.deepEqual(frozenLight({look:{sun:{rgb:[0,0,0]},sky:[0,0,0]}},0,new THREE.Vector3(0,1,0)),[0,0,0]);
const shallow=underwaterColour([3,3,3],new THREE.Vector3(0,2.8,0),new THREE.Vector3(0,10,0),water.uniforms),deep=underwaterColour([3,3,3],new THREE.Vector3(0,0,0),new THREE.Vector3(0,10,0),water.uniforms);assert(deep[0]<shallow[0]);assert(deep[2]/deep[0]>shallow[2]/shallow[0]);
const materials=scene.materials.map(row=>rebuildMaterial(row,{bindings:scene.bindings}));assert(new Set(materials.map(m=>m.customProgramCacheKey())).size<=3);
const rebuilt=await rebuildDraws(scene,{files:packed.files,readArray,materials,scene:new THREE.Scene(),pause:async()=>{}});
const control=rebuildLamps({lamps:source.lamps},{sum:{setLamp(){}},diffusers:rebuilt.diffusers});assert(rebuilt.diffusers.length>=4);
const ranges=rebuilt.diffusers,a=ranges.find(r=>r.lamps.includes('group')),b=ranges.find(r=>r.lamps.includes('b'));
const sample=r=>[...r.attribute.array.slice(r.start*3,r.start*3+3)];const beforeB=sample(b);
control.setLamps([{id:'other',on:false}]);assert.deepEqual(sample(a),[...a.base.slice(0,3)]);assert.deepEqual(sample(b),beforeB);
control.setLamps([{id:'group',on:true,rgb:[0,0,1]}]);assert(sample(a)[2]>a.base[2]);assert.equal(sample(a)[0],a.base[0]);
const draw=scene.draws.find(d=>d.diffusers?.length),saved=structuredClone(draw.diffusers);
for(const mutate of [r=>r.count=999999,r=>r.base.itemSize=1,r=>r.gain=-1,r=>r.lamps=[],r=>r.extra=1]){draw.diffusers=structuredClone(saved);mutate(draw.diffusers[0]);assert.throws(()=>validateScene(scene,packed.cook),/diffuser/i);}draw.diffusers=saved;validateScene(scene,packed.cook);
const alpha=m();alpha.alphaMap=new THREE.DataTexture(new Uint8Array([255,128,255,255]),1,1);alpha.transparent=true;
const alphaHost=new THREE.Scene(),alphaMesh=new THREE.Mesh(new THREE.PlaneGeometry(),alpha);alphaHost.add(alphaMesh);
const alphaSource={...source,scene:alphaHost,frame:{color:[],depth:[],plantNodes:[],nodes:[alphaMesh]}};
const alphaCook=await writeCookedScene({source:alphaSource,views:[{name:'alpha',camera,show(){}}],pause:async()=>{}});
const alphaPacked=await unpackPack(await alphaCook.packer.finish(alphaCook.scene,{baked:'a'.repeat(32),round:1}));
const {rebuildTextures}=await import(file('static/twin/cooked/materials.js'));
const alphaTextures=await rebuildTextures(alphaCook.scene,alphaPacked.files,{readArray});
const alphaSaved=alphaCook.scene.materials.find(m=>m.options.kind==='glass');assert(alphaSaved);assert.equal(alphaSaved.maps.alphaMap,0);
assert.equal(rebuildMaterial(alphaSaved,{textures:alphaTextures}).alphaMap,alphaTextures[0]);
// The owner's house: real bulb keys, a panel with its live pulse, a picture screen.
const realSource={...source,glowState:{bulbs:[{key:'fixture:lamp-1#light-1',layer:'group',level:2,onLevel:2,on:true,rgb:[1,1,1],onRgb:[1,1,1]},{key:'fixture:lamp-12',layer:'b',level:2,onLevel:2,on:true,rgb:[1,1,1],onRgb:[1,1,1]}]}};
const shade=m();shade.userData={fixtureModelGlowIds:['lamp-1']};shade.emissive.setRGB(1,1,1);
const shadeCook=await cookLowPiece(new THREE.Mesh(new THREE.PlaneGeometry(),shade),{material:shade,start:0,end:6},realSource,camera,async()=>{});
assert.deepEqual(shadeCook.userData.cookedDiffusers.map(r=>r.lamps),[['group']],'a fixture finds its own lamp only');
const modelShade=await cookLowPiece(new THREE.Mesh(new THREE.PlaneGeometry(),shade),{material:shade,start:0,end:6},{...realSource,glowState:{bulbs:[{...realSource.glowState.bulbs[0],key:'fixture:other'}]},fixtures:{'fixture:other':['lamp-1']}},camera,async()=>{});
assert.deepEqual(modelShade.userData.cookedDiffusers.map(r=>r.lamps),[['group']],'a lamp model is found by its own id');
const trim=pane.clone(),trimMesh=new THREE.Mesh(new THREE.PlaneGeometry(),trim);trimMesh.userData.snapRanges=[{fixtureId:'lamp-1',start:0,count:4}];
assert.deepEqual((await cookLowPiece(trimMesh,{material:trim,start:0,end:6},realSource,camera,async()=>{})).userData.cookedDiffusers,[],'glass beside the shade does not glow');
// Finding 11: snapRanges fixtureId applies only to its triangles and does not leak to later triangles.
const leakMat=m();leakMat.userData={fixtureModelGlowIds:['lamp-1','lamp-12']};leakMat.emissive.setRGB(1,1,1);
const leakMesh=new THREE.Mesh(cross,leakMat);leakMesh.userData.snapRanges=[{fixtureId:'lamp-1',start:0,count:1}];
const leakCook=await cookLowPiece(leakMesh,{material:leakMat,start:0,end:6},realSource,camera,async()=>{});
assert.deepEqual(leakCook.userData.cookedDiffusers.map(r=>r.lamps),[['group'],['group','b']],'later triangles without fixtureId keep default lamps');
const leakNoneMat=m();leakNoneMat.userData={fixtureModelGlowIds:['unmatched']};leakNoneMat.emissive.setRGB(1,1,1);
const leakNoneMesh=new THREE.Mesh(cross,leakNoneMat);leakNoneMesh.userData.snapRanges=[{fixtureId:'lamp-1',start:0,count:1}];
const leakNoneCook=await cookLowPiece(leakNoneMesh,{material:leakNoneMat,start:0,end:6},realSource,camera,async()=>{});
assert.deepEqual(leakNoneCook.userData.cookedDiffusers.map(r=>[r.lamps,r.count]),[[['group'],3]],'triangles after fixtureId range with no default lamp do not inherit lamps');
const attic=new THREE.Group();attic.name='main-house:roof';const onRoof=new THREE.Mesh(new THREE.PlaneGeometry(),m());attic.add(onRoof);
const roofCook=await cookLowPiece(onRoof,{material:onRoof.material,start:0,end:6},{...source,reflections:{...source.reflections,placeForPoint:()=>1}},camera,async()=>{});
const outside=frozenLight(source,0,new THREE.Vector3(0,0,1));assert([...roofCook.geometry.attributes.color.array.slice(0,3)].every((v,i)=>Math.abs(v-outside[i])<1e-6),'roof pieces take the light outside');
const {solarWave}=await import(file('static/twin/live/energy.js'));
const panel=m();panel.transparent=true;panel.userData={viewingOpaque:true,baseOpacity:1};solarWave(panel);
const parkedPlane=new THREE.Plane(new THREE.Vector3(0,-1,0),304800);panel.clippingPlanes=[parkedPlane];
const screenMap=new THREE.DataTexture(new Uint8Array([255,0,0,255]),1,1),picture=m();picture.map=new THREE.DataTexture(new Uint8Array(4),1,1);picture.emissiveMap=screenMap;picture.emissive.setRGB(1,1,1);picture.emissiveIntensity=.5;picture.userData={objectLight:true};
const extraHost=new THREE.Scene(),extra=[panel,picture].map(mat=>{const x=new THREE.Mesh(new THREE.PlaneGeometry(),mat);extraHost.add(x);return x;});
const extraCook=await writeCookedScene({source:{...source,scene:extraHost,frame:{color:[],depth:[],plantNodes:[],nodes:extra}},views:[{name:'extra',camera,show(){}}],pause:async()=>{}});
assert.deepEqual(extraCook.scene.report[0].left.filter(x=>x.reason!=='light writer'),[]);
const rows=extraCook.scene.materials,panelRow=rows.find(r=>!Object.keys(r.maps).length),screenRow=rows.find(r=>r.maps.map!==undefined);
assert.equal(panelRow.params.transparent,false,'an opaque piece is drawn opaque');assert.equal(panelRow.params.clippingPlanes,null,'a parked cut plane is not saved');assert.deepEqual(panel.clippingPlanes,[parkedPlane]);
const extraPacked=await unpackPack(await extraCook.packer.finish(extraCook.scene,{baked:'a'.repeat(32),round:1}));
const screenDraw=extraCook.scene.draws.find(d=>d.show[0].material===rows.indexOf(screenRow));
assert.deepEqual([...readArray(extraCook.scene.geometries[screenDraw.geometry].attributes.color,extraPacked.files).slice(0,3)],[.5,.5,.5],'a screen shows only its picture');
assert.deepEqual([...readArray(extraCook.scene.textures[screenRow.maps.map].source,extraPacked.files)],[255,0,0,255]);
// The bulbs lamps show: their own draw, on or off with the lamp, none on a hidden floor.
const bulbHost=new THREE.Scene(),bulbAt=(x,on)=>{const b=new THREE.Mesh(new THREE.PlaneGeometry(),new THREE.MeshBasicMaterial({color:0xff0000,toneMapped:false}));b.position.x=x;b.visible=on;b.renderOrder=3;bulbHost.add(b);return b;};
const lit=[bulbAt(1,true),bulbAt(2,true)],dark=bulbAt(3,false);let upstairs=true;bulbHost.updateMatrixWorld(true);
const state=(key,layer,on)=>({key,layer,on,rgb:[1,1,1],level:on?1:0,onRgb:[1,1,1],onLevel:1});
const shape=(node,key,layer)=>({node,key,layer,placed:node!==dark||upstairs,rgb:[0,.5,2]});
const bulbCook=await writeCookedScene({source:{...source,scene:bulbHost,frame:{color:[],depth:[],plantNodes:[],nodes:[]},
 glowState:{items:[],bulbs:[state('a1','group',true),state('a2','group',true),state('b1','b',false)]},
 bulbShapes:()=>[shape(lit[0],'a1','group'),shape(lit[1],'a2','group'),shape(dark,'b1','b')]},
 views:[{name:'all',camera,show(){upstairs=true;}},{name:'down',camera,show(){upstairs=false;}}],pause:async()=>{}});
assert.deepEqual(bulbCook.scene.report.map(r=>r.draws),[2,1]);
const bulbPacked=await unpackPack(await bulbCook.packer.finish(bulbCook.scene,{baked:'a'.repeat(32),round:1}));
const bulbDraws=await rebuildDraws(bulbCook.scene,{files:bulbPacked.files,readArray,materials:bulbCook.scene.materials.map(row=>rebuildMaterial(row,{bindings:bulbCook.scene.bindings})),scene:new THREE.Scene(),pause:async()=>{}});
const drawn=()=>bulbDraws.rows.filter(r=>r.mesh.visible).map(r=>r.bulb);
const bulbLamps=rebuildLamps({lamps:source.lamps,glow:{items:[],bulbs:[state('a1','group',true),state('a2','group',true),state('b1','b',false)]}},{sum:{setLamp(){}}});
bulbDraws.show(0);bulbDraws.setBulbs(bulbLamps.bulbs);assert.deepEqual(drawn(),['a1'],'only the lit lamp shows its bulbs');
bulbLamps.setLamps([{id:'group',on:false},{id:'b',on:true}]);bulbDraws.setBulbs(bulbLamps.bulbs);assert.deepEqual(drawn(),['b1']);
bulbDraws.show(1);assert.deepEqual(drawn(),[],'no bulb of a hidden floor, and an unlit one stays dark in another view');
const darkRow=bulbDraws.rows.find(r=>r.bulb==='b1').variants[0].geometry.attributes;assert.deepEqual([...darkRow.color.array.slice(0,3)],[0,.5,2]);assert.equal(darkRow.position.array[0],2.5);
bulbCook.scene.draws[0].bulb='';assert.throws(()=>validateScene(bulbCook.scene,bulbPacked.cook),/unknown bulb/);
console.log('PASS fallback ledger, glass places/pose, light, pool, independent lamp ranges/groups, caps, metadata, immutability and <=3 builders; draws',scene.report.map(r=>r.draws));
"""
if __name__ == '__main__':
    run(SCRIPT)
    from test_twin_cooked_viewer_js import FIXTURE
    run(FIXTURE + r"""
const f=await fixture(undefined,undefined,true);
assert(f.scene.draws.some(d=>d.diffusers?.length));
assert(f.scene.materials.some(m=>m.type==='baked'&&m.options.kind==='glass'));
assert(f.scene.materials.some(m=>m.type==='low'&&m.params.vertexColors));
assert.equal(f.referenceDiffusers.length,1);
const baseFixture=await fixture();assert.deepEqual(f.scene.report.map((r,i)=>r.draws-baseFixture.scene.report[i].draws),[2,2]);
console.log('PASS GPU fixture writes and finishes in Node: 2 added draws per view for glass, vertex light and diffuser');
""")
