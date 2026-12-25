from twin_live_node_rig import run

DRIVER = r"""
{
const {crc32, deflateSync, inflateSync} = await import('node:zlib');
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const {makeLook} = await import(file('static/twin/look_maker.js'));
const {bakeLook} = await import(file('static/twin/look_worker.js'));
{
  const {createHash} = await import('node:crypto');
  let smallSamples = 0;
  const map = {width:1,height:1,channel:0,matrix:[1,0,0,0,1,0,0,0,1],
    get pixels(){ smallSamples++; return new Uint8Array([155,89,230,255]); }};
  const part = (span,x,texture) => ({position:new Float32Array([x,0,0,x+span,0,0,x,span,0]),
    flat:true,side:0,index:new Uint32Array([0,1,2]),uvs:[new Float32Array([0,0,1,0,0,1])],
    maps:[texture,null,null,null],color:[1,1,1],roughness:.5,metalness:0});
  const broad = {...map,pixels:map.pixels};
  const parts = [part(4,0,broad),part(4,6,broad),part(1,12,map)];
  smallSamples = 0;
  const baked = bakeLook({parts,density:1,maxSide:16});
  // Two 9x9 charts fit by area but cannot share the 16x16 atlas at density 1.
  assert.equal(baked.density,.5);
  const digest = createHash('sha256').update(JSON.stringify(baked,(_,v)=>ArrayBuffer.isView(v)?Array.from(v):v)).digest('hex');
  assert.equal(digest,'6410cf293b5547a99c6dae64ce65bc8a638849f56c62c2e017c417c301487bfd',
    'the packed image bytes, geometry and UVs match the original output');
  assert.equal(smallSamples,1,'the small chart is sampled only at the density that can pack');
}
globalThis.FileReader = class {
  readAsArrayBuffer(blob) { blob.arrayBuffer().then(data => { this.result = data; this.onloadend(); }); }
};
globalThis.ProgressEvent ??= class extends Event {
  constructor(type,init) { super(type); Object.assign(this,init); }
};
const chunk = (type,data) => {
  const tag = Buffer.from(type), length = Buffer.alloc(4), crc = Buffer.alloc(4);
  length.writeUInt32BE(data.length); crc.writeUInt32BE(crc32(Buffer.concat([tag,data])));
  return Buffer.concat([length,tag,data,crc]);
};
const encode = ({width,height,pixels}) => {
  const stride = 4*width+1, rows = Buffer.alloc(stride*height), header = Buffer.alloc(13);
  for (let y=0; y<height; y++) rows.set(pixels.subarray(4*width*y,4*width*(y+1)),y*stride+1);
  header.writeUInt32BE(width); header.writeUInt32BE(height,4); header[8]=8; header[9]=6;
  return new Blob([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',header),
    chunk('IDAT',deflateSync(rows)),chunk('IEND',Buffer.alloc(0))],{type:'image/png'});
};
globalThis.self = globalThis;
globalThis.createImageBitmap = async blob => {
  const png = Buffer.from(await blob.arrayBuffer()), width = png.readUInt32BE(16), height = png.readUInt32BE(20);
  const rows = inflateSync(png.subarray(41,41+png.readUInt32BE(33))), data = new Uint8Array(width*height*4);
  for (let y=0; y<height; y++) data.set(rows.subarray(y*(width*4+1)+1,(y+1)*(width*4+1)),y*width*4);
  return {width,height,data,close(){}};
};
const make = (model,look,options) => makeLook(model,look,{encode,runWorker:bakeLook,...options});
const model = new THREE.Group();
for (const [i,color] of ['#b13422','#b13422','#395ba5'].entries()) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial({color,roughness:.65}));
  mesh.userData.partKey = `part-${i}`;
  mesh.position.x = i * 2;
  model.add(mesh);
}
model.userData.modelSize = [5,1,1];
const look = {asset:'import-test',density:8,scale:1,parts:{},apart:[],normals:false};
{
  const timer = setTimeout, previousWorker = globalThis.Worker;
  let terminated = false;
  globalThis.setTimeout = (fn, ms, ...args) => timer(fn, ms === 120000 ? 10 : ms, ...args);
  globalThis.Worker = class {
    postMessage() {}
    terminate() { terminated = true; }
  };
  try {
    await assert.rejects(makeLook(model, look, {encode}), error => {
      assert.match(error.message, /timed out/);
      assert.ok(!error.retryable, 'a worker deadline is a permanent build failure');
      return true;
    });
    assert.equal(terminated, true);
  } finally {
    globalThis.Worker = previousWorker;
    globalThis.setTimeout = timer;
  }
}
{
  let builds = 0;
  const pixels = new Uint8Array(16 * 16 * 4).fill(128);
  const makePart = () => ({
    position:new Float32Array([2,0,0, 2.001,0,0, 2,.001,0, 0,0,0, 1,0,0, 0,1,0]),
    index:new Uint16Array([0,1,2,3,4,5]),
    uvs:{0:new Float32Array([0,0,1,0,0,1,0,0,1,0,0,1])},
    maps:[{width:16,height:16,channel:0,matrix:[1,0,0,0,1,0,0,0,1],
      get pixels() { builds++; return pixels; }}],
    color:[1,1,1],roughness:1,metalness:0,flat:true,
  });
  const parts = Array.from({length:3}, makePart);
  const baked = bakeLook({parts,density:64,maxSide:64,auto:true},{releaseSources:true});
  assert.ok(baked.density < 64 * 2**(-1/4), 'Auto tried several densities');
  assert.equal(builds, 6, 'each map builds once for swatches and once for final rasterization');
  assert.ok(parts.every(part => part.maps.every(map => map === null)));
}
{
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Int16BufferAttribute([-32767,0,0,32767,0,0,-32767,32767,0],3,true));
  geometry.setAttribute('normal',new THREE.Int16BufferAttribute([0,0,32767,0,0,32767,0,0,32767],3,true));
  geometry.setAttribute('tangent',new THREE.Int16BufferAttribute([32767,0,0,32767,32767,0,0,32767,32767,0,0,32767],4,true));
  const scene = new THREE.Group(), mesh = new THREE.Mesh(geometry,new THREE.MeshStandardMaterial());
  scene.add(mesh); mesh.position.x=4;
  for (const mirror of [false,true]) {
    mesh.scale.x=mirror?-7:7;
    await make(scene,look,{runWorker:input=>{
      const part=input.parts[0];
      assert.deepEqual([...part.position].filter((_,i)=>i%3===0),mirror?[11,-3,11]:[-3,11,-3]);
      assert.deepEqual([...part.index],mirror?[2,1,0]:[0,1,2]);
      assert.equal(part.normal[2],1);
      assert.equal(part.tangent[0],mirror?-1:1);
      return bakeLook(input);
    }});
  }
}
{
  const {texturePixels}=await import(file('static/twin/look_maker.js'));
  let rgba=[0,0,0,0], color=[255,0,63,0], calls=[], limit=4, contextAvailable=true;
  const gl = {
    NO_ERROR:0, getError:()=>0, MAX_TEXTURE_SIZE:1, TEXTURE_2D:2, UNPACK_FLIP_Y_WEBGL:3, UNPACK_PREMULTIPLY_ALPHA_WEBGL:4,
    UNPACK_COLORSPACE_CONVERSION_WEBGL:5, NONE:0, RGBA8:6, RGBA:7, UNSIGNED_BYTE:8,
    FRAMEBUFFER:9, COLOR_ATTACHMENT0:10, FRAMEBUFFER_COMPLETE:11,
    getParameter:()=>limit, createTexture:()=>({}), createFramebuffer:()=>({}), bindTexture(){},
    pixelStorei:(key,value)=>calls.push([key,value]), texImage2D(){},
    bindFramebuffer(){}, framebufferTexture2D(){}, checkFramebufferStatus:()=>11,
    readPixels:(x,y,w,h,format,type,bytes)=>bytes.set(color),
    deleteFramebuffer(){}, deleteTexture(){},
    getExtension:()=>({loseContext:()=>calls.push('released')}),
  };
  globalThis.OffscreenCanvas=class {
    getContext(kind) {
      if (kind==='webgl2') return contextAvailable ? gl : null;
      return {drawImage(){},getImageData:()=>({data:rgba})};
    }
  };
  const read=async()=>[...(await texturePixels({image:{width:1,height:1}},async()=>{})).pixels];
  assert.deepEqual(await read(),color);
  assert.deepEqual(calls,[[3,false],[4,false],[5,0],'released']);
  rgba=[1,2,3,255];calls=[];
  assert.deepEqual(await read(),rgba);assert.deepEqual(calls,[]);
  rgba=[0,0,0,0];limit=0;
  assert.deepEqual(await read(),rgba);assert.deepEqual(calls,['released']);
  contextAvailable=false;
  assert.deepEqual(await read(),rgba);
  delete globalThis.OffscreenCanvas;
}
{
  const scene = model.clone();
  const tex = new THREE.DataTexture(new Uint8Array([127,43,96,255]),1,1);
  for (const mesh of scene.children) mesh.material=new THREE.MeshStandardMaterial({map:tex});
  await make(scene,look,{runWorker:input=>{
    assert.ok(input.parts.every(part=>part.maps[0]===input.parts[0].maps[0]));
    const expected=bakeLook(input);
    const released=bakeLook(input,{releaseSources:true});
    assert.deepEqual(released,expected);
    assert.ok(input.parts.every(part=>part.maps.every(map=>map===null)));
    return released;
  }});
}
const plain = await make(model,look);
assert.equal(plain.info.draws,1);
assert.equal(plain.info.triangles,36);
assert.ok(plain.info.width <= 8 && plain.info.height <= 8);
assert.ok(Math.abs(plain.root.children[0].material.roughness-.65) < 1e-6);
assert.equal(plain.root.children[0].material.normalMap,null);
assert.equal(plain.root.userData.modelLook.asset,look.asset);
assert.equal(new DataView(plain.bytes).getUint32(0,true),0x46546c67);
const reloaded = await new GLTFLoader().parseAsync(plain.bytes,'');
assert.deepEqual(reloaded.scene.children[0].userData.modelLook,JSON.parse(JSON.stringify(plain.root.userData.modelLook)));
const loadedMesh = reloaded.scene.children[0].children[0];
assert.equal(loadedMesh.geometry.index.count,plain.root.children[0].geometry.index.count);
assert.equal(loadedMesh.material.map.image.width,plain.info.width);
const again = await make(model,{...look,normals:true});
assert.deepEqual(plain.bytes,again.bytes);
const canvasCalls = [];
globalThis.ImageData = class {
  constructor(pixels,width,height) { Object.assign(this,{pixels,width,height}); }
};
globalThis.OffscreenCanvas = class {
  getContext() { return {putImageData: image => { this.image = image; }}; }
  async convertToBlob(options) {
    canvasCalls.push(options);
    // Use the test's PNG pixel transport behind the WebP MIME type. This
    // exercises encoder options and the real GLB export/loader extension.
    return new Blob([encode(this.image)],{type:options.type});
  }
};
const encodedScene = model.clone();
encodedScene.children[1].material = new THREE.MeshStandardMaterial({
  roughness:.2,metalness:.7,normalMap:new THREE.DataTexture(new Uint8Array([128,128,255,255]),1,1),
});
const webp = await make(encodedScene,{...look,normals:true},{encode:undefined});
assert.deepEqual(canvasCalls,Array.from({length:3},() => ({type:'image/webp',quality:1})));
const view = new DataView(webp.bytes);
const glb = JSON.parse(new TextDecoder().decode(new Uint8Array(webp.bytes,20,view.getUint32(12,true))));
assert.equal(glb.images.length,3);
assert.ok(glb.images.every(image => image.mimeType === 'image/webp'));
assert.ok(glb.textures.every(texture => texture.extensions?.EXT_texture_webp));
const webpMesh = (await new GLTFLoader().parseAsync(webp.bytes,'')).scene.children[0].children[0];
assert.deepEqual(webpMesh.material.map.image.data,webp.root.children[0].material.map.image.data);
assert.ok(webpMesh.material.normalMap);
assert.equal(webpMesh.material.roughnessMap,webpMesh.material.metalnessMap);
OffscreenCanvas.prototype.convertToBlob = async function () { return encode(this.image); };
const png = await make(model,look,{encode:undefined});
assert.equal(png.root.children[0].material.map.userData.mimeType,'image/png');
delete globalThis.OffscreenCanvas;
delete globalThis.ImageData;
assert.equal(model.children[1].position.x,2);
assert.equal(model.children[0].geometry.attributes.uv.count,24);
const controller = new AbortController();
await assert.rejects(make(model,look,{signal:controller.signal,runWorker:() => {
  controller.abort();
  return new Promise(() => {});
}}), {name:'AbortError'});

const texture = (width,height,pixel,srgb = false) => {
  const data = Uint8Array.from(Array.from({length:width*height},(_,i) => pixel(i%width,i/width|0)).flat());
  const map = new THREE.DataTexture(data,width,height);
  map.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  return map;
};
const solid = (r,g,b) => texture(4,4,() => [r,g,b,255]);
const read = (map,uv) => {
  const {width,height,data} = map.image, coordinates = uv.clone().applyMatrix3(map.matrix);
  const x = coordinates.x*width-.5, y = (map.flipY ? 1-coordinates.y : coordinates.y)*height-.5;
  const ix = Math.floor(x), iy = Math.floor(y);
  const index = (n,size,mode) => {
    if (mode === THREE.RepeatWrapping) return THREE.MathUtils.euclideanModulo(n,size);
    if (mode === THREE.MirroredRepeatWrapping) {
      const k = THREE.MathUtils.euclideanModulo(n,2*size);
      return k < size ? k : 2*size-1-k;
    }
    return THREE.MathUtils.clamp(n,0,size-1);
  };
  const at = (i,j,c) => data[4*(index(j,height,map.wrapT)*width+index(i,width,map.wrapS))+c];
  const mix = THREE.MathUtils.lerp;
  return [0,1,2].map(c => mix(mix(at(ix,iy,c),at(ix+1,iy,c),x-ix),
    mix(at(ix,iy+1,c),at(ix+1,iy+1,c),x-ix),y-iy));
};
let seed = 9437;
const random = () => (seed = (Math.imul(seed,1664525)+1013904223)>>>0)/2**32;
const hit = (root,point,normal) => new THREE.Raycaster(point.clone().addScaledVector(normal,2),normal.clone().negate())
  .intersectObject(root,true)[0];
const checkColors = (source,result,points) => {
  source.updateMatrixWorld(true); result.root.updateMatrixWorld(true);
  for (const {point,normal,expected} of points) {
    const a = hit(source,point,normal), b = hit(result.root,point,normal);
    assert.ok(a && b,'both meshes cover the point');
    const target = expected(a), actual = read(b.object.material.map,b.uv);
    for (let i=0; i<3; i++) assert.ok(Math.abs(actual[i]-target[i]) <= 2,JSON.stringify({actual,target}));
  }
};

const box = new THREE.Group();
const boxMaps = Array.from({length:6},(_,face) => texture(8,8,(x,y) =>
  [x<4 ? 210 : 25,y<4 ? 42 : 180,28+38*face,255],true));
box.add(new THREE.Mesh(new THREE.BoxGeometry(),boxMaps.map(map => new THREE.MeshStandardMaterial({map}))));
const bakedBox = await make(box,{...look,density:32});
const points = [];
const faceAxes = [[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]];
for (const axis of faceAxes) for (let i=0; i<18; i++) {
  const coordinate = () => (random()<.5 ? -1 : 1)*(.18+random()*.13);
  points.push({point:new THREE.Vector3(...axis.map(n => n ? n*.5 : coordinate())),normal:new THREE.Vector3(...axis),
    expected:a => read(boxMaps[a.face.materialIndex],a.uv)});
}
checkColors(box,bakedBox,points);

const surface = (material,w=1,h=1) => new THREE.Mesh(new THREE.PlaneGeometry(w,h),material);
for (const flipY of [false,true]) {
  const map = texture(8,8,(x,y) => [31*x,29*y,70,255]);
  map.channel = 1; map.flipY = flipY; map.wrapS = THREE.MirroredRepeatWrapping; map.wrapT = THREE.RepeatWrapping;
  map.rotation = .24; map.repeat.set(1.6,1.4); map.offset.set(.22,-.27); map.updateMatrix();
  const mesh = surface(new THREE.MeshStandardMaterial({map}));
  const uv1 = mesh.geometry.attributes.uv.clone();
  for (let i=0; i<uv1.count; i++) uv1.setXY(i,uv1.getX(i)*.8+.1,uv1.getY(i)*.8+.05);
  mesh.geometry.setAttribute('uv1',uv1);
  const group = new THREE.Group(); group.add(mesh);
  const result = await make(group,{...look,density:64});
  const comparisons = [];
  for (let i=0; i<70; i++) {
    const point = new THREE.Vector3(random()*.7-.35,random()*.7-.35,0);
    const u = point.x+.5, v = point.y+.5;
    const coords = new THREE.Vector2(u*.8+.1,v*.8+.05);
    const sampled = coords.clone().applyMatrix3(map.matrix);
    if (Math.abs(8*sampled.x-Math.round(8*sampled.x-.5)-.5)<.12 ||
        Math.abs(8*sampled.y-Math.round(8*sampled.y-.5)-.5)<.12) continue;
    comparisons.push({point,normal:new THREE.Vector3(0,0,1),
      expected:() => read(map,coords).map(value => 255*(value/255<=.0031308 ? 12.92*value/255 : 1.055*(value/255)**(1/2.4)-.055))});
  }
  checkColors(group,result,comparisons);
}

const parts = new THREE.Group(), gray = new THREE.MeshStandardMaterial();
const mirror = surface(gray); mirror.scale.x = -1; parts.add(mirror);
const twoSided = surface(new THREE.MeshStandardMaterial({side:THREE.DoubleSide,roughness:.5,metalness:.8}));
twoSided.position.x=2; parts.add(twoSided);
const thinGlass = surface(new THREE.MeshStandardMaterial({transparent:true,opacity:.3}));
thinGlass.userData.partKey='glass'; parts.add(thinGlass);
const glow = surface(new THREE.MeshStandardMaterial());
glow.userData.partKey='glow'; parts.add(glow);
const merged = await make(parts,{...look,apart:['glow','glass']});
assert.equal(merged.info.draws,4);
assert.equal(merged.info.triangles,8);
const atlasMeshes = merged.root.children.filter(child => child.userData.partKey === '@look');
assert.equal(atlasMeshes[0].material.map,atlasMeshes[1].material.map);
assert.equal(atlasMeshes[0].material.roughnessMap,atlasMeshes[0].material.metalnessMap);
const [a,b,c] = Array.from(atlasMeshes[0].geometry.index.array.slice(0,3),i =>
  new THREE.Vector3().fromBufferAttribute(atlasMeshes[0].geometry.attributes.position,i));
assert.ok(b.clone().sub(a).cross(c.clone().sub(a)).z>0);
const retained = [];
merged.root.traverse(node => {if (node.userData.partKey === 'glass' || node.userData.partKey === 'glow') retained.push(node);});
assert.deepEqual(retained.map(node => node.userData.partKey),['glass','glow']);

const vertexGroup = new THREE.Group(), painted = surface(new THREE.MeshStandardMaterial({vertexColors:true}));
painted.geometry.setAttribute('color',new THREE.Float32BufferAttribute([1,0,0, 0,1,0, 0,0,1, 1,1,1],3));
vertexGroup.add(painted);
let vertexLook = await make(vertexGroup,{...look,density:24});
assert.ok(vertexLook.info.width >= 32);
painted.geometry.attributes.color.array.fill(.5);
vertexLook = await make(vertexGroup,look);
assert.equal(vertexLook.info.width,4);
assert.ok(Math.abs(vertexLook.root.children[0].material.map.image.data[0]-188)<=1);
const tiny = surface(new THREE.MeshStandardMaterial({map:boxMaps[0]}),.002,.002);
const tinyGroup = new THREE.Group(); tinyGroup.add(tiny);
const thumb = await make(tinyGroup,look), thumbData = thumb.root.children[0].material.map.image.data;
assert.equal(thumb.info.width,4);
assert.ok(thumbData.every((value,i) => i%4===3 || value>0),'no dark empty texels reach the smallest mip');

// Two neighboring triangles continue into a folded-over shell. Their faces
// point within the chart cone but the later layer covers the first in UV.
const overlay = new THREE.Group();
const sheet = new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshStandardMaterial({map:boxMaps[1]}));
sheet.geometry.setAttribute('position',new THREE.Float32BufferAttribute([
  0,0,0, 2,0,0, 0,2,0, 2,2,0, 4,2,0, 4,4,0, 0,4,0, 0,-1,.2, 2,-1,.2,
],3));
sheet.geometry.setAttribute('uv',new THREE.Float32BufferAttribute([0,0,.5,0,0,.5,.5,.5,1,.5,1,1,0,1,0,0,.5,0],2));
sheet.geometry.setIndex([0,1,2, 1,3,2, 1,4,3, 3,4,5, 3,5,6, 2,3,6, 6,3,7, 3,8,7]);
overlay.add(sheet);
const shell = await make(overlay,{...look,density:12});
function assertNoOverlap(result) {
  const chartTriangles = result.root.children[0].geometry;
  const coordinates = chartTriangles.attributes.uv;
  const coverage = new Uint8Array(result.info.width*result.info.height);
  const low = new THREE.Vector2(), high = new THREE.Vector2();
  for (let i=0; i<chartTriangles.index.count; i+=3) {
    const triangle = Array.from({length:3},(_,j) => new THREE.Vector2().fromBufferAttribute(coordinates,chartTriangles.index.getX(i+j)));
    low.set(Infinity,Infinity); high.set(-Infinity,-Infinity);
    triangle.forEach(p => {low.min(p); high.max(p);});
    const [p,q,r] = triangle;
    const signed = (a,b,x,y) => (b.x-a.x)*(y-a.y)-(b.y-a.y)*(x-a.x);
    for (let y=Math.floor(low.y*result.info.height); y<=high.y*result.info.height; y++) {
      for (let x=Math.floor(low.x*result.info.width); x<=high.x*result.info.width; x++) {
        const u=(x+.5)/result.info.width,v=(y+.5)/result.info.height;
        if ([signed(p,q,u,v),signed(q,r,u,v),signed(r,p,u,v)].every(value => value>1e-10)) {
          assert.equal(coverage[y*result.info.width+x]++,0,'projected triangles do not double-cover a texel');
        }
      }
    }
  }
  assert.ok(coverage.some(Boolean));
}
assertNoOverlap(shell);
const helix = new THREE.Group(), strip = new THREE.BufferGeometry();
const hp=[], hu=[], hi=[];
for (let step=0; step<=48; step++) {
  const turn=step*Math.PI/12;
  for (const radius of [1,1.6]) hp.push(radius*Math.cos(turn),radius*Math.sin(turn),step*.012);
  hu.push(step/48,0,step/48,1);
  if (step) {
    const a=(step-1)*2,b=step*2;
    hi.push(a,a+1,b,b,a+1,b+1);
  }
}
strip.setAttribute('position',new THREE.Float32BufferAttribute(hp,3));
strip.setAttribute('uv',new THREE.Float32BufferAttribute(hu,2)); strip.setIndex(hi);
helix.add(new THREE.Mesh(strip,new THREE.MeshStandardMaterial({map:boxMaps[1]})));
assertNoOverlap(await make(helix,{...look,density:14}));

const shaderNormal = (intersection) => {
  const {object,face,uv} = intersection, material = object.material, map = material.normalMap;
  const ids = [face.a,face.b,face.c], geo = object.geometry;
  const [a,b,c] = ids.map(i => new THREE.Vector3().fromBufferAttribute(geo.attributes.position,i).applyMatrix4(object.matrixWorld));
  const n = new THREE.Vector3(0,0,1);
  if (geo.attributes.tangent) {
    const tangent = new THREE.Vector4().fromBufferAttribute(geo.attributes.tangent,face.a);
    const t = new THREE.Vector3(tangent.x,tangent.y,tangent.z).transformDirection(object.matrixWorld);
    const b = n.clone().cross(t).multiplyScalar(tangent.w);
    const [x,y,z] = read(map,uv).map(value => value/127.5-1);
    return n.multiplyScalar(z).addScaledVector(t,x*material.normalScale.x)
      .addScaledVector(b,y*material.normalScale.y).normalize();
  }
  const e1 = b.sub(a), e2 = c.sub(a);
  const winding = Math.sign(e1.clone().cross(e2).dot(n));
  const q1 = e2.cross(n), q0 = n.clone().cross(e1);
  const [p,q,r] = ids.map(i => new THREE.Vector2().fromBufferAttribute(geo.attributes.uv,i).applyMatrix3(map.matrix));
  q.sub(p); r.sub(p);
  const t = q1.clone().multiplyScalar(q.x).addScaledVector(q0,r.x);
  const bitangent = q1.multiplyScalar(q.y).addScaledVector(q0,r.y);
  const divisor = Math.max(t.length(),bitangent.length()) || 1;
  const [x,y,z] = read(map,uv).map(value => value/127.5-1);
  return n.multiplyScalar(z).addScaledVector(t,winding*x*material.normalScale.x/divisor)
    .addScaledVector(bitangent,winding*y*material.normalScale.y/divisor).normalize();
};
for (const [rotation,repeat,mirrorUV,reflect,dx,tangents] of [
  [0,1,false,false,false], [.57,1.8,false,false,false],
  [0,1,true,false,false], [0,1,false,true,false], [.41,2,true,true,true],
  [.41,2,true,true,true,true],
]) {
  const normalMap = solid(193,70,224);
  normalMap.rotation=rotation; normalMap.repeat.set(repeat,repeat); normalMap.updateMatrix();
  const normalMaterial = new THREE.MeshStandardMaterial({normalMap,normalScale:new THREE.Vector2(.5,dx ? -.5 : .5)});
  const normalSource = new THREE.Group(), samplePlane = surface(normalMaterial,2,1);
  if (reflect) samplePlane.scale.x=-1;
  if (mirrorUV) {
    const uvs = samplePlane.geometry.attributes.uv;
    for (let i=0; i<uvs.count; i++) uvs.setX(i,1-uvs.getX(i));
  }
  if (tangents) samplePlane.geometry.computeTangents();
  normalSource.add(samplePlane);
  const baked = await make(normalSource,{...look,normals:true,density:35});
  const off = await make(normalSource,{...look,normals:false});
  assert.equal(off.info.normalBytes,0);
  assert.ok(baked.info.normalBytes>0);
  assert.deepEqual(baked.root.children[0].material.normalScale.toArray(),[1,1]);
  normalSource.updateMatrixWorld(true); baked.root.updateMatrixWorld(true);
  const decoded = await new GLTFLoader().parseAsync(baked.bytes,'');
  decoded.scene.updateMatrixWorld(true);
  for (let i=0; i<25; i++) {
    const point = new THREE.Vector3(random()*1.4-.7,random()*.6-.3,0), dir = new THREE.Vector3(0,0,1);
    const source = shaderNormal(hit(normalSource,point,dir));
    for (const root of [baked.root,decoded.scene]) {
      const actual = shaderNormal(hit(root,point,dir));
      assert.ok(source.angleTo(actual) < Math.PI/90, `Normal mismatch ${source.toArray()} / ${actual.toArray()}`);
    }
  }
}

const {applyPartMaterials,kitMaterial,modelMaterialKit} = await import(file('static/twin/twin_library.js'));
const {copyLook} = await import(file('static/twin/model_looks.js'));
const {builtinMaterial} = await import(file('static/twin/surface_kinds.js'));
const finishes = {
  manifest:{painted_trim:{kind:'geometry'},untinted:{kind:'geometry'},tinted:{params:{tint:'#734923'}},
    paint:{household:true,params:{roughness:.54,metalness:.38}},stone:{kind:'geometry'}},
  materials:{trim:{asset:'painted_trim',color:'#a24c31',roughness:.64,metalness:.22},
    panels:{id:'paint',color:'#789aab'},stainless:{color:'#aabbcc'},roof:{color:'#664422'},
    granite:{asset:'stone',color:'#333333'}},
};
const sharedSlots = new Map();
const firstTrim = modelMaterialKit(finishes,'low',sharedSlots,() => null).modelMaterial('painted_trim');
const blueTrim = {...finishes,materials:{...finishes.materials,trim:{...finishes.materials.trim,color:'#2266aa'}}};
const secondTrim = modelMaterialKit(blueTrim,'low',sharedSlots,() => null).modelMaterial('painted_trim');
assert.equal(firstTrim.color.getHexString(),'a24c31');
assert.equal(secondTrim.color.getHexString(),'2266aa');
for (const [id,role,ref] of [
  ['painted_trim','trim',finishes.materials.trim], ['trim','trim',finishes.materials.trim],
  ['untinted','material',{asset:'untinted',color:'#b8b0a4',tint:true}],
  ['tinted','material',{asset:'tinted',color:'#734923',tint:true}],
  ['panels','panels',finishes.materials.panels], ['stainless','stainless',finishes.materials.stainless],
  ['roof','roof',finishes.materials.roof], ['black_metal'], ['satin_nickel'],
]) {
  const scene = new THREE.Group();
  scene.userData.modelTier = 'low';
  const parts = ['a','b'].map(key => ({key,opaque:true,has_uv:true}));
  for (const {key} of parts) {
    const mesh = surface(new THREE.MeshStandardMaterial());
    mesh.userData.partKey = key;
    scene.add(mesh);
  }
  const record = {model:'model.glb',parts_version:1,parts,materials:{a:{material:id},b:{material:id}}};
  const {look:planned} = copyLook({asset:'import-test',piece:{normal_maps:true}},record,finishes.manifest,{},finishes);
  assert.ok(planned,id);
  applyPartMaterials(scene,record,{},finishes);
  const high = role ? kitMaterial(role,{...finishes,materials:{[role]:ref}},'high') : builtinMaterial(id);
  const baked = await make(scene,planned);
  const material = baked.root.children[0].material;
  const expected = high.color.clone().convertLinearToSRGB().toArray().map(c => Math.round(255*c));
  assert.deepEqual(Array.from(material.map.image.data.slice(0,3)),expected,id);
  assert.ok(Math.abs(material.roughness-high.roughness) < 1e-6,id);
  assert.ok(Math.abs(material.metalness-high.metalness) < 1e-6,id);
  assert.equal(baked.info.draws,1,id);
}
const graniteScene = model.clone();
graniteScene.userData.modelTier = 'low';
const graniteRecord = {parts:[{key:'part-0',has_uv:true}],materials:{'part-0':{material:'granite'}}};
applyPartMaterials(graniteScene,graniteRecord,{},finishes);
assert.equal(graniteScene.children[0].material.name,'granite');
assert.equal((await make(graniteScene,look)).info.draws,2,'the maker keeps a granite shader in a separate draw');
const kits = [], loadImage = THREE.TextureLoader.prototype.load;
THREE.TextureLoader.prototype.load = (url,onLoad,_progress,onError) => {
  kits.push(url);
  queueMicrotask(() => url.includes('missing') ? onError() : onLoad(url.includes('rough')
    ? solid(0,204,0) : url.includes('normal') ? solid(200,128,225) : solid(255,255,255)));
};
try {
  const set = {household:true, kind:'material',maps:{base_color:'materials/test/color.png',
    roughness:'materials/test/rough.png',normal:'materials/test/normal.png',ao:'materials/test/ao.png'},
    params:{roughness:.5,normal_scale:.5,normal_convention:'dx'}};
  const scene = new THREE.Group(), fixture = surface(new THREE.MeshStandardMaterial());
  scene.add(fixture); scene.userData.modelTier='low'; fixture.userData.partKey='kit';
  const record = {parts:[{key:'kit',has_uv:true}],materials:{kit:{material:'test',texture:'model'}}};
  applyPartMaterials(scene,record,{}, {manifest:{test:set}});
  await fixture.material.userData.ready;
  assert.equal(kits.length,1);
  assert.equal(fixture.material.roughnessMap,null);
  assert.equal(fixture.material.normalMap,null);
  const baked = await make(scene,{...look,normals:true,parts:{kit:{material:'test',picture:set}}});
  assert.ok(Math.abs(baked.root.children[0].material.roughness-.4)<.004);
  assert.ok(baked.info.normalBytes>0);
  assert.equal(kits.filter(url => url.includes('ao.png')).length,0);
  assert.equal(fixture.material.roughnessMap,null);
  const mixed = new THREE.Group();
  const shared = new THREE.MeshStandardMaterial({normalMap:solid(193,70,224)});
  for (const [key,x,material] of [['own',-2,shared],['kit',0,shared],['flat',2,shared]]) {
    const mesh = surface(material);
    mesh.userData.partKey = key;
    mesh.position.x = x;
    mixed.add(mesh);
  }
  const mixedRecord = {model:'model.glb',parts_version:1,
    parts:[{key:'own',has_normal_map:true},{key:'kit',has_uv:true},{key:'flat',has_normal_map:false}],
    materials:{kit:{material:'test',texture:'model'}}};
  const mixedSet = {...set,maps:{base_color:'materials/mixed/color.png',normal:'materials/mixed/normal.png'}};
  const {look:mixedLook} = copyLook({asset:'import-test',piece:{}},mixedRecord,{test:mixedSet});
  assert.equal(mixedLook.parts.own.normal,true);
  assert.equal(mixedLook.parts.kit.normal,false);
  const previousLoads = kits.length;
  const {root:mixedRoot,info:mixedInfo} = await make(mixed,mixedLook);
  assert.ok(mixedInfo.normalBytes > 0);
  assert.ok(kits.slice(previousLoads).some(url => url.includes('color')));
  assert.ok(!kits.slice(previousLoads).some(url => url.includes('normal')));
  mixedRoot.updateMatrixWorld(true);
  const normalAt = x => {
    const {object,uv} = hit(mixedRoot,new THREE.Vector3(x+.1,.1,0),new THREE.Vector3(0,0,1));
    return read(object.material.normalMap,uv);
  };
  assert.ok(normalAt(-2).slice(0,2).some(channel => Math.abs(channel-128)>15));
  for (const x of [0,2]) assert.deepEqual(normalAt(x).map(Math.round),[128,128,255]);

  const legacy = new THREE.Group();
  for (const [key,x] of [['a',-2],['b',2]]) {
    const mesh = surface(new THREE.MeshStandardMaterial());
    mesh.userData.partKey = key;
    mesh.position.x = x;
    legacy.add(mesh);
  }
  const {look:legacyLook} = copyLook({asset:'import-test',piece:{}},
    {model:'model.glb',parts_version:1,parts:[{key:'a',triangles:2},{key:'b',triangles:2}]});
  assert.equal(legacyLook.normals,true);
  assert.equal((await make(legacy,legacyLook)).info.normalBytes,0);
  const broken = {...set,maps:{...set.maps,roughness:'materials/test/missing.png'}};
  await assert.rejects(make(scene,{...look,normals:true,parts:{kit:{material:'test',picture:broken}}}),/texture did not load/);
} finally { THREE.TextureLoader.prototype.load = loadImage; }

{
const {disposeObject,loadModel,releaseLookSource} = await import(file('static/twin/twin_library.js'));
const {planLooks,lookKey} = await import(file('static/twin/model_looks.js'));
const {GLTFExporter} = await import('three/addons/exporters/GLTFExporter.js');
const {buildTwin,buildingKey} = await import(file('static/twin/twin_generator.js'));
const {resolveLooks} = await import(file('static/twin/look_set.js'));
const {placementFrame} = await import(file('static/twin/objects.js'));
const {bakeSource} = await import(file('static/twin/bake/source.js'));
const modelFetch=globalThis.fetch, downloads=new Map(), stored=new Map(), records=new Map(), requested=[], decoded=[];
window.chfBase='http://localhost/';
globalThis.fetch=async (input,init)=>{
  const href=typeof input==='string'?input:input.url;
  if (/^(data:|blob:)/.test(href)) return modelFetch(input,init);
  const path=new URL(href).pathname, segments=path.split('/');
  if (segments.at(-2)==='denied-cabinet') return new Response('',{status:403});
  if (path.endsWith('/twin/imports')) return Response.json([...records.values()].filter(r=>r.id.startsWith('import-')));
  if (path.includes('/models/')) return Response.json(records.get(segments.at(-1)));
  if (path.includes('/looks/')) {
    const key=segments.at(-1).split('.')[0]; requested.push(key);
    return stored.has(key)?new Response(stored.get(key)):new Response('',{status:404});
  }
  const bytes=downloads.get(segments.at(-2));
  if (bytes) { decoded.push(segments.at(-2)); return new Response(bytes); }
  throw new Error(`Unexpected model request ${href}`);
};
const modelKit={manifest:{},materials:{}};
const drawStats=root=>{
  let draws=0,triangles=0;
  root.traverseVisible(o=>{
    if (!o.isMesh||!o.layers.isEnabled(0)) return;
    draws+=Array.isArray(o.material)?o.geometry.groups.length:1;
    triangles+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3;
  });
  return {draws,triangles};
};
const outline=[[0,0],[32,0],[32,20],[0,20]];
const house={units:'ft',site:{terraces:[]},buildings:[{id:'house',position:[0,0],levels:[{id:'ground',elevation:0,ceiling:9,outline}],
  walls:[{id:'wall',level:'ground',from:[0,0],to:[32,0],height:9,thickness:.5}],rooms:[{id:'room',level:'ground',polygon:outline}],
  roof:{sections:[]},items:[{id:'chair-a',asset:'import-chair',at:[5,5],level:'ground'},
    {id:'chair-b',asset:'import-chair',at:[8,5],level:'ground'},
    {id:'cabinet',asset:'library-cabinet',at:[10,9],level:'ground'}],
  runs:[{id:'run:0',at:15,host:{wall:'wall',side:'left'},elements:[{type:'range',model:'import-range',upper:{type:'none'}}]}]}]};
for (const asset of ['import-chair','library-cabinet','import-range']) {
  const scene=new THREE.Group(), leaf=new THREE.Group();
  leaf.position.set(.3,.12,.08); leaf.rotation.y=.24; scene.add(leaf);
  const parts=Array.from({length:6},(_,i)=>({key:`finish_${i}`,opaque:i!==5,has_uv:true}));
  for (const [i,part] of parts.entries()) {
    const material=new THREE.MeshStandardMaterial({name:part.key,color:new THREE.Color(.1+i*.12,.4,.3),
      transparent:!part.opaque,opacity:part.opaque?1:.6,side:THREE.DoubleSide});
    const mesh=new THREE.Mesh(new THREE.BoxGeometry(.1,.6,.2),material);
    mesh.position.set(i*.1,.3,0); leaf.add(mesh);
  }
  records.set(asset,{id:asset,model:'model.glb',files:{'model.glb':{}},parts_version:1,parts,
    materials:{finish_5:{material:'mirror'}},...(asset.startsWith('import-')&&{fix:{turn:90,height_m:.5}})});
  downloads.set(asset,await new GLTFExporter().parseAsync(scene,{binary:true}));
}
const planned=planLooks(house,{kit:modelKit,records});
assert.equal(planned.byCopy.get('house:chair-a'),planned.byCopy.get('house:chair-b'));
assert.ok(planned.byCopy.has('house:run:0:element:0'));
{
  const asset='library-cabinet', cache=new Map(), signal=new AbortController().signal;
  const lookSource={record:records.get(asset),cache,signal};
  const first=await loadModel(asset,modelKit,undefined,{tier:'low',signal,lookSource});
  assert.ok(first);assert.equal(cache.size,1);
  disposeObject(first,{ownedPartSources:true});releaseLookSource(cache);
  assert.equal(cache.size,0);
  const foreground=await loadModel(asset,modelKit,undefined,{tier:'low'});
  assert.ok(foreground);
  assert.equal(decoded.filter(id=>id===asset).length,2,'look-only decode leaves no foreground cache entry');
  const borrowed=await loadModel(asset,modelKit,undefined,{tier:'low',signal,lookSource});
  assert.ok(borrowed);assert.equal(cache.size,0,'look borrows a foreground decode');
  disposeObject(borrowed,{ownedPartSources:true});disposeObject(foreground);
  releaseLookSource(cache);
  await assert.rejects(loadModel('denied-cabinet',modelKit,undefined,{tier:'low',signal,lookSource}),
    error=>error.status===403);
  releaseLookSource(cache);
}
for (const [key,row] of planned.looks) {
  const normal=await loadModel(row.asset,modelKit,undefined,{tier:'low'});
  stored.set(key,(await make(normal,{...row,normals:true})).bytes);
  const merged=await loadModel(row.asset,modelKit,undefined,{tier:'low',look:key});
  assert.ok(merged?.userData.modelLook,row.asset);
  assert.notEqual(merged.userData.modelLook.key,lookKey({...row,normals:true}));
  assert.equal(merged.userData.modelMaterialKey.at(-1),key);
  for (const field of ['modelSize','modelOffset','modelParts'])
    assert.deepEqual(merged.userData[field]??null,normal.userData[field]??null);
  assert.deepEqual(placementFrame(merged),placementFrame(normal));
  const bounds=root=>new THREE.Box3().setFromObject(root);
  assert.ok(bounds(merged).min.distanceTo(bounds(normal).min)<1e-6);
  assert.ok(bounds(merged).max.distanceTo(bounds(normal).max)<1e-6);
  const kept=root=>root.getObjectsByProperty('isMesh',true).find(o=>o.userData.partKey==='finish_5');
  assert.equal(kept(merged).material.name,kept(normal).material.name);
  assert.deepEqual(kept(merged).material.color,kept(normal).material.color);
  const uv=root=>kept(root).geometry.attributes.uv.array;
  assert.ok(uv(merged).every((value,i)=>Math.abs(value-uv(normal)[i])<1e-6));
  assert.ok(merged.getObjectsByProperty('isMesh',true).every(m=>m.geometry.userData.bakeExcluded&&m.castShadow&&m.receiveShadow));
  assert.equal(drawStats(merged).triangles,drawStats(normal).triangles);
  assert.equal(drawStats(normal).draws,6);
  assert.equal(drawStats(merged).draws,2);
}
const display=resolveLooks(house,modelKit,{keys:new Set(stored.keys()),records});
const buildLow=async (options={})=>{
  const twin=buildTwin(house,modelKit,'low',{viewing:true,...options});
  await twin.ready; return twin;
};
const normalHouse=await buildLow(), mergedHouse=await buildLow({looks:display});
const ordinary=drawStats(normalHouse.root), mergedDraws=drawStats(mergedHouse.root);
console.log(`Synthetic Low house: ${ordinary.draws} -> ${mergedDraws.draws} draws, ${ordinary.triangles} -> ${mergedDraws.triangles} triangles`);
assert.equal(mergedDraws.triangles,ordinary.triangles);
assert.ok(mergedDraws.draws<ordinary.draws);
const chairBatches=mergedHouse.root.getObjectsByProperty('isMesh',true).filter(mesh=>{
  const ids=new Set(mesh.userData.snapRanges?.map(row=>row.pieceId));
  return mesh.material.userData?.partKey==='@look'&&ids.has('chair-a')&&ids.has('chair-b');
});
assert.equal(chairBatches.length,1,'copies with the same look share one merged draw');
const retained=opts=>buildingKey(house,house.buildings[0],modelKit,'low',{viewing:true,...opts});
assert.notEqual(retained({looks:display}),retained({}));
assert.equal(retained({looks:display,bakeSource:true}),retained({bakeSource:true}));
assert.deepEqual(drawStats(bakeSource(mergedHouse.root)),drawStats(bakeSource(normalHouse.root)));
const previousWarn=console.warn, warnings=[];
console.warn=(...args)=>warnings.push(args);
try {
  const good=planned.byCopy.get('house:chair-a'), missingLook='a'.repeat(32), badLook='b'.repeat(32), slowLook='c'.repeat(32);
  stored.set(badLook,new Uint8Array([1,2,3]));
  let failed=0;
  for (const look of [missingLook,badLook]) {
    const fallback=await loadModel('import-chair',modelKit,undefined,{tier:'low',look,onFailure:()=>failed++});
    assert.equal(drawStats(fallback).draws,6);
  }
  const fetchLook=globalThis.fetch, timer=setTimeout;
  let deliver;
  globalThis.fetch=(input,init)=>String(input).includes(slowLook)?new Promise(resolve=>{deliver=resolve;}):fetchLook(input,init);
  globalThis.setTimeout=(fn,ms,...args)=>timer(fn,ms===15000?1:ms,...args);
  try {
    let arrived;
    const late = new Promise(resolve => { arrived=resolve; });
    const start = await loadModel('import-chair',modelKit,arrived,
      {tier:'low',look:slowLook,onFailure:()=>failed++});
    assert.equal(start,null);
    let secondArrived;
    const secondLate = new Promise(resolve => { secondArrived = resolve; });
    let freshTimers = 0;
    globalThis.setTimeout = (fn,ms,...args) => {
      if (ms === 15000) freshTimers++;
      return timer(fn,ms===15000?1:ms,...args);
    };
    assert.equal(await loadModel('import-chair',modelKit,secondArrived,{tier:'low',look:slowLook}),null);
    assert.equal(freshTimers,0,'a later caller reuses the expired deadline');
    deliver(new Response(stored.get(good)));
    const result = await late;
    assert.notEqual(await secondLate,result);
    assert.equal(drawStats(result).draws,2);
    assert.equal(result.userData.modelMaterialKey.at(-1),slowLook);
    const failedLate='d'.repeat(32);
    let failLook, gotFallback;
    const lateFallback = new Promise(resolve=>{gotFallback=resolve;});
    globalThis.fetch=(input,init)=>String(input).includes(failedLate)
      ? new Promise(resolve=>{failLook=resolve;}) : fetchLook(input,init);
    assert.equal(await loadModel('import-chair',modelKit,gotFallback,
      {tier:'low',look:failedLate,onFailure:()=>failed++}),null);
    failLook(new Response(null,{status:404}));
    assert.equal(drawStats(await lateFallback).draws,6);
    const coldLook='1'.repeat(32), coldId='cold-look-fallback';
    records.set(coldId,{...records.get('import-chair'),id:coldId});
    let ordinaryRequests=0, ordinaryArrives, showCold;
    const cold = new Promise(resolve=>{showCold=resolve;});
    globalThis.fetch=(input,init)=>{
      const path=new URL(typeof input==='string'?input:input.url).pathname;
      if(path.endsWith(`/looks/${coldLook}.glb`)) return Promise.resolve(new Response(null,{status:404}));
      if(path.endsWith(`/${coldId}/model.glb`)){
        ordinaryRequests++;
        return new Promise(resolve=>{ordinaryArrives=resolve;});
      }
      return fetchLook(input,init);
    };
    assert.equal(await loadModel(coldId,modelKit,showCold,{tier:'low',look:coldLook,onFailure:()=>failed++}),null);
    assert.equal(ordinaryRequests,1);
    ordinaryArrives(new Response(downloads.get('import-chair')));
    assert.equal(drawStats(await cold).draws,6);
    assert.equal(ordinaryRequests,1);

    const abortedLook='2'.repeat(32), cancelled=new AbortController();
    let deliverAborted;
    globalThis.fetch=(input,init)=>String(input).includes(abortedLook)
      ? new Promise(resolve=>{deliverAborted=resolve;}) : fetchLook(input,init);
    assert.equal(await loadModel('import-chair',modelKit,()=>assert.fail('aborted look was displayed'),
      {tier:'low',look:abortedLook,signal:cancelled.signal,onFailure:()=>failed++}),null);
    cancelled.abort();
    deliverAborted(new Response(stored.get(good)));
    const unstable='e'.repeat(32);
    let attempts=0;
    globalThis.setTimeout=(fn,ms,...args)=>timer(fn,ms===2000?1:ms,...args);
    globalThis.fetch=(input,init)=>String(input).includes(unstable)
      ? (++attempts===1 ? Promise.resolve(new Response(null,{status:502}))
        : Promise.resolve(new Response(stored.get(good)))) : fetchLook(input,init);
    assert.equal(drawStats(await loadModel('import-chair',modelKit,undefined,{tier:'low',look:unstable})).draws,2);
    assert.equal(attempts,2);
  } finally {globalThis.fetch=fetchLook;globalThis.setTimeout=timer;}
  assert.equal(failed,0); assert.equal(warnings.length,4);
  const count=requested.length;
  for (const options of [{tier:'high'},{tier:'low',editor:true},{tier:'low',source:true}])
    await loadModel('import-chair',modelKit,undefined,{...options,look:good});
  await loadModel('import-chair',{...modelKit,bakeOnly:true},undefined,{tier:'low',look:good});
  assert.equal(requested.length,count);
} finally { console.warn=previousWarn; globalThis.fetch=modelFetch; }
}

const big = new THREE.Group(), many = new THREE.Mesh(new THREE.PlaneGeometry(8,4,100,60),
  new THREE.MeshStandardMaterial({map:boxMaps[0]}));
big.add(many);
let started = performance.now();
const benchmark = await make(big,{...look,density:'auto'});
assert.equal(benchmark.info.triangles,12000);
assert.equal(Math.max(benchmark.info.width,benchmark.info.height),1024);
console.log(`12,000 triangles, ${benchmark.info.width}x${benchmark.info.height}, ${Math.round(performance.now()-started)} ms`);
const limited = await make(big,{...look,density:16},{maxTextureSize:64});
assert.ok(limited.info.halved && limited.info.density<16);
const automatic = await make(big,{...look,density:'auto',scale:8});
assert.ok(automatic.info.density<32 && !automatic.info.halved);
const nearLimit = new THREE.Group();
nearLimit.add(new THREE.Mesh(new THREE.PlaneGeometry(10,1),new THREE.MeshStandardMaterial({map:boxMaps[0]})));
const nearAuto = await make(nearLimit,{...look,density:'auto'});
assert.ok(nearAuto.info.density >= .7 * 30.9 && nearAuto.info.density < 32);
assert.equal((await make(nearLimit,{...look,density:32},{maxTextureSize:1024})).info.density,16);
}
"""

if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
