"""Library page Models tab event paths, levels, parts, conflicts, ownership and preview."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
globalThis.ProgressEvent = class { constructor(type, values) { Object.assign(this, values); } };
globalThis.FileReader = class {
  readAsArrayBuffer(blob) { blob.arrayBuffer().then(value => { this.result = value; this.onloadend?.(); }); }
  readAsDataURL(blob) {
    blob.arrayBuffer().then(value => {
      this.result = 'data:' + blob.type + ';base64,' + Buffer.from(value).toString('base64');
      this.onloadend?.();
    });
  }
};
globalThis.self = globalThis;
globalThis.requestIdleCallback = fn => setTimeout(fn, 0);
globalThis.cancelIdleCallback = clearTimeout;
window.location = globalThis.location;

const THREE = await import('three');
const { GLTFExporter } = await import('three/addons/exporters/GLTFExporter.js');
THREE.TextureLoader.prototype.load = function(url, done) {
  const t = new THREE.Texture({ width: 32, height: 32 });
  queueMicrotask(() => done(t));
  return t;
};

// Same four-part test model generator as tests/test_model_parts_pipeline_js.py.
async function makeFourPartGlb() {
  const source = new THREE.Group();
  for (const [i, name] of ['Wood', '', 'Wood', 'Glass'].entries()) {
    const g = new THREE.SphereGeometry(.2, 12, 12);
    if (i === 1) g.deleteAttribute('uv');
    const m = new THREE.MeshStandardMaterial({ name, transparent: name === 'Glass', opacity: name === 'Glass' ? .4 : 1 });
    const mesh = new THREE.Mesh(g, m);
    mesh.position.set(i * .5, .2, 0);
    source.add(mesh);
  }
  const bytes = await new GLTFExporter().parseAsync(source, { binary: true });
  return { source, bytes };
}

const { bytes: FOUR_PART_BYTES } = await makeFourPartGlb();
const FOUR_PARTS = [
  { key: 'Wood', name: 'Wood', triangles: 264, has_uv: true, opaque: true },
  { key: 'unnamed', name: 'unnamed', triangles: 264, has_uv: false, opaque: true },
  { key: 'Wood~2', name: 'Wood', triangles: 264, has_uv: true, opaque: true },
  { key: 'Glass', name: 'Glass', triangles: 264, has_uv: true, opaque: false },
];

const lib = await import(file('static/twin/twin_library.js'));
const { frameThumbnailCamera } = await import(file('static/twin/model_thumbnails.js'));
const { modelPoint, copyPoint } = await import(file('static/twin/model_anchors.js'));
const { suggestAnchors } = await import(file('static/twin/library_page/anchors.js'));
const { mountLibraryPage } = await import(file('static/twin/library_page/page.js'));
const { mountModels } = await import(file('static/twin/library_page/models.js'));


await test('alpha_sources_on_real_load_model_and_old_levels', async () => {
  const {stampParts} = await import(file('static/twin/model_levels.js'));
  const {imageCanCarryAlpha} = await import(file('static/twin/alpha_source.js'));
  const zlib = await import('node:zlib');
  const png = type => {
    const chunk = (name, data) => { const b = Buffer.alloc(12 + data.length); b.writeUInt32BE(data.length); b.write(name,4); data.copy(b,8); b.writeUInt32BE(zlib.crc32(b.subarray(4,-4)),b.length-4); return b; };
    const h = Buffer.alloc(13); h.writeUInt32BE(1); h.writeUInt32BE(1,4); h[8]=8; h[9]=type;
    return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',h),chunk('IDAT',zlib.deflateSync(Buffer.from(type===6?[0,120,90,60,255]:[0,120,90,60]))),chunk('IEND',Buffer.alloc(0))]);
  };
  assert.equal(imageCanCarryAlpha({bytes:png(2)}),false);
  const originalFetch = globalThis.fetch;
  try {
    for (const [label, mode, type, alpha, extra, expected] of [
      ['rgb','MASK',2,1,{},true], ['jpeg','MASK','jpeg',1,{},true], ['rgba','MASK',6,1,{},false],
      ['low-mask','MASK',2,.3,{},false], ['blend','BLEND',2,1,{},true], ['soft','BLEND',2,.8,{},false],
      ['glass','BLEND',2,1,{transmission:true},false], ['vertex','MASK',2,1,{vertex:true},false],
      ['lod','MASK',2,1,{lod:true},true],
      ['lod-cutout','MASK',6,1,{lod:true},false],
      ['lod-missing','MASK',2,1,{lod:true,missing:true},false],
      ['lod-external','MASK',2,1,{lod:true,external:true},true],
      ['lod-mixed','MASK',2,1,{lod:true,mixed:true},true],
    ]) {
      const id = 'import-alpha-' + label;
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial({name:'Stone'}));
      if (extra.vertex) mesh.geometry.setAttribute('color',new THREE.BufferAttribute(new Float32Array(mesh.geometry.attributes.position.count*4).fill(1),4));
      const root=extra.mixed?new THREE.Group().add(mesh,new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshPhysicalMaterial({name:'ClearPane',transmission:1}))):mesh;
      const json = await new GLTFExporter().parseAsync(root, {binary:false});
      const material = json.materials[0]; material.alphaMode=mode;
      material.pbrMetallicRoughness.baseColorFactor=[1,1,1,alpha]; material.pbrMetallicRoughness.baseColorTexture={index:0};
      const mime = type==='jpeg'?'image/jpeg':'image/png';
      json.images=[{uri:'data:'+mime+';base64,'+(type==='jpeg'?Buffer.from([255,216,255]):png(type)).toString('base64')}];
      json.textures=[{source:0}];
      if (extra.transmission) { material.extensions={KHR_materials_transmission:{transmissionFactor:1}}; json.extensionsUsed=['KHR_materials_transmission']; }
      const toGlb = json => {
        const text=Buffer.from(JSON.stringify(json)), body=Buffer.concat([text,Buffer.alloc((4-text.length%4)%4,32)]);
        const head=Buffer.alloc(20); head.write('glTF'); head.writeUInt32LE(2,4); head.writeUInt32LE(20+body.length,8);
        head.writeUInt32LE(body.length,12); head.writeUInt32LE(0x4e4f534a,16); return Buffer.concat([head,body]);
      };
      const level=structuredClone(json); level.materials[0].extras={partKey:'Stone'};
      if(extra.mixed) level.materials[1].extras={partKey:'ClearPane'};
      if(extra.missing) level.materials[0].extras.partKey='Absent';
      level.images[0].uri='data:image/png;base64,'+png(6).toString('base64');
      if(extra.external) json.images[0].uri='../textures/stone.png';
      const sourceName=extra.external?'nested/source.gltf':'source.gltf';
      const record={id, model:sourceName,files:{[sourceName]:true,'lod1.glb':true,...(extra.external?{'textures/stone.png':true}:{})},parts:[{key:'Stone',opaque:false,has_uv:true}],parts_version:1,lods:[]};
      lib.rememberImport(record);
      globalThis.fetch=async input => {
        const url=String(input.url||input);
        if (url.startsWith('data:')) return originalFetch(input);
        if (url.includes('/api/house/models/')) return Response.json(record);
        if (url.endsWith('/textures/stone.png')) return new Response(png(2));
        return url.includes('lod1.glb') ? new Response(toGlb(level)) : Response.json(json);
      };
      const {modelRecords,copyInputs,occluderHash}=await import(file('static/twin/bake/model_occluders.js'));
      const catalog=()=>modelRecords(async()=>Response.json({models:[record]}));
      const before=await catalog(), beforeKey=copyInputs(before)({asset:id});
      const copy={id:'item',asset:id,at:[0,0,0],rot:[0,0,0],scale:[1,1,1],castsShadow:true};
      const hash=records=>occluderHash([copy],{x:0,y:0,z:0},6,copyInputs(records));
      const beforeHash=hash(before);
      assert.equal(record.parts[0].opaque,false,'snapshot does not mutate catalog');
      const loaded=await lib.loadModel(id,{},undefined,extra.lod?{editor:true,lodName:'lod1.glb'}:{editor:true,source:true});
      assert.ok(loaded,label+' loaded');
      const mats=[]; loaded.traverse(o=>{if(o.isMesh)mats.push(...[].concat(o.material));});
      const m=mats[0]; assert.ok(m,label+' material');
      if(extra.mixed) {
        assert.equal(mats[1].transparent,true,'unrelated transmission material keeps its single-pass glass');
        assert.equal(mats[1].depthWrite,false);
        assert.equal(loaded.userData.modelParts.find(p=>p.key==='ClearPane').opaque,true,'unrelated part keeps its original pre-conversion stamp');
      }
      if(expected) { assert.equal(m.alphaTest,0,label); assert.equal(m.transparent,false,label); assert.equal(m.depthWrite,true,label); assert.equal(m.opacity,1,label); assert.equal(m.userData.alphaMode,'opaque',label); assert.equal(stampParts(loaded)[0].opaque,true,label); }
      else if(mode==='MASK') assert.equal(m.alphaTest,.5,label);
      else { assert.equal(m.transparent,true,label); if(extra.transmission) assert.equal(m.transmission||0,0); else assert.equal(m.opacity,alpha,label); }
      if (expected) {
        const after=await catalog(), afterKey=copyInputs(after)({asset:id});
        assert.equal(beforeKey,afterKey,label+' key is independent of page model load');
        assert.equal(beforeHash,hash(after),label+' lamp hash is independent of page model load');
        assert.notEqual(beforeHash,hash({[id]:record}),label+' corrected model re-keys once');
        assert.equal(JSON.parse(afterKey).shadow,'1',label+' source answer beats old stamp');
        assert.notEqual(copyInputs(after)({asset:id,model_materials:{Stone:{material:'glass'}}}),afterKey,label+' glass override changes hash');
      }
      if (expected && !extra.lod) {
        const map=m.map; m.map=null;
        const exported=await new GLTFExporter().parseAsync(loaded,{binary:false}); m.map=map;
        assert.ok(!exported.materials[0].alphaMode || exported.materials[0].alphaMode==='OPAQUE',label+' exports opaque');
      }
      lib.disposeObject(loaded); lib.forgetImport(id);
    }
  } finally { globalThis.fetch=originalFetch; }
});


await test('metadata_part_keys_match_loader_variants_and_glb', async () => {
  const {opaqueSourcePartKeys}=await import(file('static/twin/alpha_source.js'));
  const root=new THREE.Group(), shared=new THREE.MeshStandardMaterial({name:'Stone',alphaTest:.5});
  for (const [i,material] of [shared,shared,new THREE.MeshStandardMaterial({name:'Stone',alphaTest:.5}),new THREE.MeshStandardMaterial({alphaTest:.5})].entries()) {
    const g=new THREE.BoxGeometry(); if(i===1) g.deleteAttribute('normal'); root.add(new THREE.Mesh(g,material));
  }
  const json=await new GLTFExporter().parseAsync(root,{binary:false});
  const loader=new (await import('three/addons/loaders/GLTFLoader.js')).GLTFLoader();
  const parsed=await loader.parseAsync(JSON.stringify(json),'');
  const {stampParts}=await import(file('static/twin/model_levels.js'));
  const expected=stampParts(parsed.scene).map(p=>p.key);
  assert.deepEqual(expected,['Stone','Stone~2','Stone~3','unnamed']);
  const original=globalThis.fetch;
  try {
    for(const binary of [false,true]) {
      const text=Buffer.from(JSON.stringify(json)), padded=Buffer.concat([text,Buffer.alloc((4-text.length%4)%4,32)]);
      const head=Buffer.alloc(20); head.write('glTF'); head.writeUInt32LE(2,4); head.writeUInt32LE(20+padded.length,8); head.writeUInt32LE(padded.length,12); head.writeUInt32LE(0x4e4f534a,16);
      globalThis.fetch=async()=>new Response(binary?Buffer.concat([head,padded]):text);
      assert.deepEqual([...await opaqueSourcePartKeys('variants-'+binary,'',new THREE.LoadingManager())],expected);
      json.nodes[0].extensions={EXT_mesh_gpu_instancing:{attributes:{}}};
      globalThis.fetch=async()=>Response.json(json);
      assert.equal((await opaqueSourcePartKeys('instanced-'+binary,'',new THREE.LoadingManager())).size,0);
      delete json.nodes[0].extensions;
    }
  } finally {globalThis.fetch=original; lib.disposeObject(parsed.scene);lib.disposeObject(root);}
});

await test('zero_count_primitive_keeps_repeated_material_number', async () => {
  const {opaqueSourcePartKeys}=await import(file('static/twin/alpha_source.js'));
  const json={asset:{version:'2.0'},scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[
    {material:0,attributes:{POSITION:0}},{material:1,attributes:{POSITION:1}}]}],
    materials:[{name:'Stone',alphaMode:'MASK',pbrMetallicRoughness:{baseColorFactor:[1,1,1,.3]}},
      {name:'Stone',alphaMode:'MASK'}],
    buffers:[{byteLength:36,uri:'data:application/octet-stream;base64,'+Buffer.alloc(36).toString('base64')}],
    bufferViews:[{buffer:0,byteLength:36}],accessors:[0,3].map(count=>({bufferView:0,count,type:'VEC3',componentType:5126,min:[0,0,0],max:[0,0,0]}))};
  const loader=new (await import('three/addons/loaders/GLTFLoader.js')).GLTFLoader();
  const parsed=await loader.parseAsync(JSON.stringify(json),'');
  const {stampParts}=await import(file('static/twin/model_levels.js'));
  assert.deepEqual(stampParts(parsed.scene).map(p=>p.key),['Stone','Stone~2']);
  const original=globalThis.fetch;
  globalThis.fetch=async()=>Response.json(json);
  try { assert.deepEqual([...await opaqueSourcePartKeys('zero-count.gltf','',new THREE.LoadingManager())],['Stone~2']); }
  finally {globalThis.fetch=original;lib.disposeObject(parsed.scene);}
});

await test('unreadable_source_does_not_settle_bake_snapshot_and_retries', async () => {
  const {modelRecords}=await import(file('static/twin/bake/model_occluders.js'));
  const id='import-retry-alpha', record={id,model:'source.gltf',files:{'source.gltf':true,'stone.png':true},parts:[{key:'Stone',opaque:false}]};
  const json={scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{material:0,attributes:{POSITION:0}}]}],accessors:[{count:3}],
    materials:[{name:'Stone',alphaMode:'MASK',pbrMetallicRoughness:{baseColorTexture:{index:0}}}],textures:[{source:0}],images:[{uri:'stone.png'}]};
  const original=globalThis.fetch;let imageReads=0,sourceReads=0;
  globalThis.fetch=async url=>{
    if(String(url).endsWith('source.gltf')) {sourceReads++;return Response.json(json);}
    imageReads++;
    const png=Buffer.alloc(41);Buffer.from([137,80,78,71,13,10,26,10]).copy(png);png.writeUInt32BE(13,8);png.write('IHDR',12);png[25]=2;png.write('IDAT',37);
    return imageReads===1?new Response('',{status:503}):new Response(png);
  };
  try {
    const api=async()=>Response.json({models:[record]});
    assert.equal(await modelRecords(api),null,'failed image read leaves catalog unconfirmed');
    assert.equal((await modelRecords(api))[id].parts[0].opaque,true,'next snapshot retries source and failed image');
    assert.equal(sourceReads,2);assert.equal(imageReads,2);
    lib.forgetImport(id);
    await modelRecords(api);assert.equal(sourceReads,3);assert.equal(imageReads,3,'forgetImport clears image classification too');
  } finally {globalThis.fetch=original;lib.forgetImport(id);}
});

await test('permanent_cutout_sources_keep_snapshot_and_key_and_auth_surfaces', async () => {
  const {modelRecords,copyInputs,occluderHash}=await import(file('static/twin/bake/model_occluders.js'));
  const original=globalThis.fetch;
  try {
    for(const missingFile of [false,true]) {
      const id='import-missing-cutout-'+missingFile,record={id,model:'source.glb',files:missingFile?{}:{'source.glb':true},
        parts:[{key:'Leaves',opaque:false}],parts_version:1};
      let reads=0;globalThis.fetch=async()=>{reads++;return new Response('',{status:404});};
      const api=async()=>Response.json({models:[record]}),copy={id:'tree',asset:id,at:[0,0,0],rot:[0,0,0],scale:[1,1,1],castsShadow:true};
      const hash=records=>occluderHash([copy],{x:0,y:0,z:0},6,copyInputs(records));
      for(let i=0;i<2;i++) {
        const snapshot=await modelRecords(api);assert.ok(snapshot,'missing source must not block all house baking');
        assert.equal(snapshot[id].parts[0].opaque,false);
        assert.equal(copyInputs(snapshot)(copy),copyInputs({[id]:record})(copy),'stored part input is unchanged');
        assert.equal(hash(snapshot),hash({[id]:record}),'old bake key is unchanged');
      }
      assert.equal(reads,missingFile?0:1,'permanent failure is not refetched');lib.forgetImport(id);
    }
    const id='import-source-auth',record={id,model:'source.gltf',files:{'source.gltf':true},parts:[{key:'Stone',opaque:false}]};
    globalThis.fetch=async()=>new Response('',{status:401});
    await assert.rejects(modelRecords(async()=>Response.json({models:[record]})),error=>error.status===401);
    lib.forgetImport(id);
  } finally {globalThis.fetch=original;}
});

await test('corrected_record_identity_survives_snapshots_and_token_refresh', async () => {
  const original=globalThis.fetch,auth=window.chfAuthUrl;
  const id='import-stable-alpha-copy',record={id,model:'source.gltf',files:{'source.gltf':true},parts:[{key:'Stone',opaque:false}]};
  const json={scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{material:0,attributes:{POSITION:0}}]}],
    accessors:[{count:3}],materials:[{name:'Stone',alphaMode:'MASK'}]};
  let reads=0,token='first';window.chfAuthUrl=url=>url+(url.includes('?')?'&':'?')+'member_token='+token;
  globalThis.fetch=async()=>{reads++;return Response.json(json);};
  try {
    const first=await lib.occluderModelRecord(record);assert.notEqual(first,record);assert.equal(first.parts[0].opaque,true);
    assert.equal(await lib.occluderModelRecord(record),first,'same record gets same corrected copy');
    token='refreshed';assert.equal(await lib.occluderModelRecord(record),first);assert.equal(reads,1);
    assert.equal(record.parts[0].opaque,false,'catalog is not mutated');
  } finally {globalThis.fetch=original;window.chfAuthUrl=auth;lib.forgetImport(id);}
});

await test('non_level_mask_keeps_loader_material_and_high_tier_reuses_source_parser', async () => {
  const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
  const original=globalThis.fetch;
  const mesh=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial({name:'Leaves',alphaTest:.73,opacity:.37,side:THREE.DoubleSide}));
  const json=await new GLTFExporter().parseAsync(mesh,{binary:false});
  const raw=await new GLTFLoader().parseAsync(JSON.stringify(json),'');
  let expected;raw.scene.traverse(o=>{if(o.isMesh)expected=o.material;});
  const id='import-raw-mask-state',record={id,model:'source.gltf',files:{'source.gltf':true},parts:[{key:'Leaves',opaque:false}]};
  lib.rememberImport(record);
  globalThis.fetch=async input=>String(input.url||input).startsWith('data:')?original(input)
    :String(input.url||input).includes('/api/house/models/')?Response.json(record):Response.json(json);
  try {
    const loaded=await lib.loadModel(id,{},undefined,{editor:true,source:true});assert.ok(loaded);
    let actual;loaded.traverse(o=>{if(o.isMesh)actual=o.material;});
    for(const key of ['alphaTest','opacity','transparent','depthWrite','side','forceSinglePass','alphaToCoverage','premultipliedAlpha'])
      assert.equal(actual[key],expected[key],key+' stays as loaded for an uncorrected source MASK');
    assert.equal(actual.userData.alphaMode,expected.userData.alphaMode);
    lib.disposeObject(loaded);lib.forgetImport(id);
    json.materials[0].pbrMetallicRoughness.baseColorFactor[3]=1;
    const source=JSON.stringify(json),level=structuredClone(json);level.materials[0].extras={partKey:'Leaves'};
    const text=Buffer.from(JSON.stringify(level)),body=Buffer.concat([text,Buffer.alloc((4-text.length%4)%4,32)]);
    const h=Buffer.alloc(20);h.write('glTF');h.writeUInt32LE(2,4);h.writeUInt32LE(20+body.length,8);h.writeUInt32LE(body.length,12);h.writeUInt32LE(0x4e4f534a,16);
    const highId='import-high-parser-reuse',high={...record,id:highId,files:{'source.gltf':true,'lod1.glb':true,'lod2.glb':true},
      lod_percent:[100,25,5],lods:[{name:'lod1.glb',percent:25},{name:'lod2.glb',percent:5}]};lib.rememberImport(high);
    let sourceReads=0;
    globalThis.fetch=async(input,options)=>{
      const url=String(input.url||input);
      if(url.startsWith('data:'))return original(input,options);
      if(url.includes('/api/house/models/'))return Response.json(high);
      if(url.includes('source.gltf')){sourceReads++;return new Response(source);}
      return new Response(Buffer.concat([h,body]));
    };
    const loadedHigh=await lib.loadModel(highId,{});assert.ok(loadedHigh?.isLOD);
    loadedHigh.traverse(o=>{if(o.isMesh)assert.equal(o.material.alphaTest,0,'all levels share source answer');});
    assert.equal(sourceReads,1,'level zero source is downloaded and parsed once');
    assert.equal((await lib.occluderModelRecord(high)).parts[0].opaque,true);assert.equal(sourceReads,1,'bake reuses parsed source decision');
    lib.disposeObject(loadedHigh);lib.forgetImport(highId);
  } finally {globalThis.fetch=original;lib.forgetImport(id);lib.forgetImport('import-high-parser-reuse');lib.disposeObject(raw.scene);lib.disposeObject(mesh);}
});

await test('level_source_ranges_bytes_and_parallel_start', async () => {
  const toGlb=(json,bin)=>{
    const text=Buffer.from(JSON.stringify(json)),j=Buffer.concat([text,Buffer.alloc((4-text.length%4)%4,32)]);
    const h=Buffer.alloc(20);h.write('glTF');h.writeUInt32LE(2,4);h.writeUInt32LE(20+j.length+(bin?8+bin.length:0),8);
    h.writeUInt32LE(j.length,12);h.writeUInt32LE(0x4e4f534a,16);
    if(!bin)return Buffer.concat([h,j]);
    const b=Buffer.alloc(8);b.writeUInt32LE(bin.length);b.writeUInt32LE(0x004e4942,4);return Buffer.concat([h,j,b,bin]);
  };
  const mesh=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial({name:'Stone',alphaTest:.5}));
  const level=await new GLTFExporter().parseAsync(mesh,{binary:false});level.materials[0].extras={partKey:'Stone'};
  const levelBytes=toGlb(level);
  const image=Buffer.alloc(41);Buffer.from([137,80,78,71,13,10,26,10]).copy(image);image.writeUInt32BE(13,8);image.write('IHDR',12);image[25]=2;
  image.writeUInt32BE(1000000,33);image.write('IDAT',37);
  const bin=Buffer.alloc(2*1024*1024),imageAt=1024*1024;image.copy(bin,imageAt);
  const source={asset:{version:'2.0'},scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{material:0,attributes:{POSITION:0}}]}],
    accessors:[{count:3,type:'VEC3'}],materials:[{name:'Stone',alphaMode:'MASK',pbrMetallicRoughness:{baseColorTexture:{index:0}}}],
    textures:[{source:0}],images:[{bufferView:0,mimeType:'image/png'}],buffers:[{byteLength:bin.length}],
    bufferViews:[{buffer:0,byteOffset:imageAt,byteLength:1000045}]};
  const original=globalThis.fetch;
  try {
    for(const format of ['glb','gltf','glb-no-range']) {
      const id='import-level-bytes-'+format,name='source.'+(format==='gltf'?'gltf':'glb');
      const json=structuredClone(source);if(format==='gltf')json.buffers[0].uri='data:application/octet-stream;base64,'+bin.toString('base64');
      const sourceBytes=format==='gltf'?Buffer.from(JSON.stringify(json)):toGlb(json,bin);
      const record={id,model:name,files:{[name]:true,'lod1.glb':true},parts:[{key:'Stone',opaque:false}]};lib.rememberImport(record);
      let sourceRead=0,levelRead=0,sourceStarted=false,levelStarted=false,release;
      const gate=new Promise(resolve=>release=resolve),ranges=[];
      globalThis.fetch=async(input,options={})=>{
        const url=String(input.url||input);
        if(url.startsWith('data:'))return original(input,options);
        if(url.includes('lod1.glb')){levelStarted=true;levelRead+=levelBytes.length;return new Response(levelBytes);}
        sourceStarted=true;await gate;
        const range=new Headers(options.headers).get('Range');ranges.push(range);
        if(range&&format!=='glb-no-range'){
          const [,a,b]=range.match(/^bytes=(\d+)-(\d+)$/),start=Number(a),end=Number(b);
          const bytes=sourceBytes.subarray(start,end+1);sourceRead+=bytes.length;
          return new Response(bytes,{status:206,headers:{'Content-Range':`bytes ${start}-${end}/${sourceBytes.length}`}});
        }
        sourceRead+=sourceBytes.length;return new Response(sourceBytes);
      };
      const pending=lib.loadModel(id,{},undefined,{editor:true,lodName:'lod1.glb'});
      for(let i=0;i<100&&(!sourceStarted||!levelStarted);i++)await new Promise(resolve=>setImmediate(resolve));
      assert.ok(sourceStarted&&levelStarted,'source decision and level fetch start before either source finishes');release();
      const loaded=await pending;assert.ok(loaded);
      let material;loaded.traverse(o=>{if(o.isMesh)material=o.material;});assert.equal(material.alphaTest,0);
      if(format==='glb'){
        assert.equal(ranges[0],'bytes=0-19');
        const jsonSize=sourceBytes.readUInt32LE(12);assert.equal(ranges[1],`bytes=20-${19+jsonSize}`);
        assert.equal(sourceRead,20+jsonSize+8+64*1024,'only GLB headers, JSON and one 64 KiB PNG prefix');
        assert.equal(ranges.length,4,'one request each for header, JSON, BIN header and PNG prefix');
      }else assert.equal(sourceRead,sourceBytes.length,'JSON embedding or range fallback reads whole source once');
      console.log(`  measured ${format}: source=${sourceRead} level=${levelRead} total=${sourceRead+levelRead} full_source=${sourceBytes.length}`);
      const before=sourceRead;await lib.occluderModelRecord(record);assert.equal(sourceRead,before,'bake snapshot shares level source cache');
      lib.disposeObject(loaded);lib.forgetImport(id);
      if(format==='glb'){
        lib.rememberImport(record);
        const goodFetch=globalThis.fetch;let fail=true;
        globalThis.fetch=async(input,options)=>{
          if(!String(input.url||input).includes('lod1.glb')&&fail){fail=false;return new Response('',{status:503});}
          return goodFetch(input,options);
        };
        const first=await lib.loadModel(id,{},undefined,{editor:true,lodName:'lod1.glb'});
        let firstMaterial;first.traverse(o=>{if(o.isMesh)firstMaterial=o.material;});assert.equal(firstMaterial.alphaTest,.5,'failed source leaves level MASK');
        const levelBefore=levelRead;
        const second=await lib.loadModel(id,{},undefined,{editor:true,lodName:'lod1.glb'});
        let secondMaterial;second.traverse(o=>{if(o.isMesh)secondMaterial=o.material;});assert.equal(secondMaterial.alphaTest,0,'next level load retries failed source');
        assert.equal(levelRead,levelBefore,'retry also works with cached level geometry');
        lib.disposeObject(first);lib.disposeObject(second);lib.forgetImport(id);
        lib.rememberImport(record);
        let releaseLate,deliver;
        const lateGate=new Promise(resolve=>releaseLate=resolve),delivered=new Promise(resolve=>deliver=resolve);
        globalThis.fetch=async(input,options)=>{
          if(!String(input.url||input).includes('lod1.glb'))await lateGate;
          return goodFetch(input,options);
        };
        const originalTimer=globalThis.setTimeout;
        globalThis.setTimeout=(fn,ms,...args)=>originalTimer(fn,ms===15000?1:ms,...args);
        try{
          const initial=await lib.loadModel(id,{},deliver,{editor:true,lodName:'lod1.glb'});
          assert.equal(initial,null,'readiness deadline releases while source is pending');releaseLate();
          const late=await delivered;
          assert.ok(late.isObject3D,'late delivery resolves the async copy before notifying its owner');
          let lateMaterial;late.traverse(o=>{if(o.isMesh)lateMaterial=o.material;});assert.equal(lateMaterial.alphaTest,0);
          lib.disposeObject(late);
        }finally{globalThis.setTimeout=originalTimer;releaseLate();lib.forgetImport(id);}
      }
    }
  }finally{globalThis.fetch=original;lib.disposeObject(mesh);}
});

const clone = x => structuredClone(x);
const publicModel = ({ _lod_revisions, ...record }) => clone(record);
const pause = ms => new Promise(r => setTimeout(r, ms));
const edit = (input, type, fields) => { Object.assign(input, fields); return fire(input, type); };

const MODEL_ID = 'import-' + 'a1'.repeat(16);
const MODEL_B_ID = 'import-' + 'e5'.repeat(16);
const LEGACY_ID = 'import-' + 'b2'.repeat(16);
const BUILTIN_ID = 'mid_century_lounge_chair';
const IMPORTED_ID = 'import-' + 'c3'.repeat(16);

const matParams = { tint: '#a87c4f', roughness: .7, metalness: 0, normal_scale: 1, normal_convention: 'gl',
  ao_intensity: 1, tile_ft: [4, 4], rotation_deg: 0, random_offset: false, alpha_mode: 'opaque', opacity: 1, alpha_cutoff: .5 };
const makeMaterial = (id, name, tint = '#a87c4f') => ({
  id, name, source: 'user', revision: 1, maps: {}, params: { ...clone(matParams), tint }, licence: 'CC0',
});
const makeModel = (id, overrides = {}) => ({
  id, name: 'Test chair', kind: 'furniture', builtin: false, revision: 3,
  model: 'original.glb', files: { 'original.glb': true, 'lod1.glb': true, 'lod2.glb': true },
  size: [1.9, .4, .4], triangles: 1056,
  lod_percent: [100, 25, 5],
  lods: [
    { name: 'lod1.glb', triangles: 264, bytes: 12000, percent: 25, revision: 1 },
    { name: 'lod2.glb', triangles: 64, bytes: 4800, percent: 5, revision: 1 },
  ],
  fix: { turn: 0 },
  materials: {},
  parts: clone(FOUR_PARTS),
  parts_version: 1,
  ...overrides,
});

function createHarness({ initialSearch = '?model=' + MODEL_ID, models: seedModels, extraManifest = {}, hooks = {} } = {}) {
  const host = document.createElement('main');
  document.body.append(host);
  const calls = [], alerts = [];
  const materials = new Map([
    ['material-oak', makeMaterial('material-oak', 'Oak', '#a87c4f')],
    ['material-walnut', makeMaterial('material-walnut', 'Walnut', '#5c3d28')],
  ]);
  const models = new Map((seedModels || [
    makeModel(MODEL_ID),
    makeModel(BUILTIN_ID, {
      name: 'Mid-century lounge chair', builtin: true, revision: 1,
      model: 'chair.gltf', files: { 'chair.gltf': true }, lods: [],
    }),
  ]).map(m => [m.id, clone(m)]));
  const history = new Map();
  const lowDefaults = {texture_density:null,keep_materials:false,normal_maps:false};
  const snap = r => ({lod_percent:clone(r.lod_percent),lod_reduce:clone(r.lod_reduce),fix:clone(r.fix),
    materials:clone(r.materials),glow:clone(r.glow || []),anchors:clone(r.anchors || []),
    ...Object.fromEntries(Object.entries(lowDefaults).map(([key,value])=>[key,r[key] ?? value]))});
  for (const id of models.keys()) history.set(id, { undo: [], redo: [] });
  window.twinManifest = {
    ...Object.fromEntries([...materials.values()].map(m => [
      m.id, { kind: 'material', household: true, revision: m.revision, params: clone(m.params), maps: { base_color: `materials/${m.id}/base.png` } },
    ])),
    ...clone(extraManifest),
  };
  window.twinKit = { materials: {}, manifest: window.twinManifest };
  window.showGlobalAlert = msg => alerts.push(msg);
  window.promptConfirm = async () => true;
  window.promptChoice = async () => '0';
  for (const name of ['alert', 'confirm', 'prompt']) window[name] = () => { throw Error('browser dialog'); };

  const uploads = new Map();
  const uploadedBytes = new Map();
  let uploadSeq = 0;

  globalThis.fetch = async (input) => {
    const url = typeof input === 'string' ? input : input.url;
    const m = url.match(/\/api\/house\/models\/([^/?]+)$/);
    if (m) {
      const rec = models.get(decodeURIComponent(m[1]));
      return new Response(JSON.stringify(rec || { detail: 'No such model.' }), { status: rec ? 200 : 404 });
    }
    const imp = url.match(/\/api\/house\/twin\/imports\/([^/]+)\//);
    if (imp) {
      const bytes = uploadedBytes.get(decodeURIComponent(imp[1]));
      if (bytes) return new Response(bytes, { status: 200, headers: { 'Content-Length': String(bytes.byteLength) } });
    }
    return new Response(FOUR_PART_BYTES, { status: 200, headers: { 'Content-Length': String(FOUR_PART_BYTES.byteLength) } });
  };

  const api = async (path, method = 'GET', body) => {
    calls.push({ path, method, body: body instanceof Blob ? body : clone(body) });
    if (hooks.api) {
      const overridden = await hooks.api(path, method, body, { models, materials, uploads });
      if (overridden !== undefined) return overridden;
    }
    if (path === 'materials' && method === 'GET') {
      // Real GET /api/house/materials returns summary rows without maps/params and omits archived materials.
      return { materials: [...materials.values()].map(m => ({ id: m.id, name: m.name, source: m.source, revision: m.revision, color: m.params.tint, builtin: m.source === 'builtin' })) };
    }
    if (path === 'materials' && method === 'POST') {
      const entry = makeMaterial('material-gltf-new', body.name || 'Wood');
      materials.set(entry.id, entry);
      return clone(entry);
    }
    if (path.startsWith('materials/') && method === 'GET') {
      return clone(materials.get(decodeURIComponent(path.slice(10))));
    }
    if (path.startsWith('materials/') && method === 'PATCH') {
      const id = decodeURIComponent(path.slice(10)), mat = materials.get(id);
      if (hooks.materialPatch) await hooks.materialPatch(id, body, mat);
      mat.params = { ...mat.params, ...body.params };
      if (body.name) mat.name = body.name;
      mat.revision += 1;
      return clone(mat);
    }
    if (path === 'models' && method === 'GET') {
      return { models: [...models.values()].map(publicModel) };
    }
    const modelAction = path.match(/^models\/([^/]+)\/(undo|redo|reset)$/);
    if (modelAction && method === 'POST') {
      const id = decodeURIComponent(modelAction[1]), op = modelAction[2];
      const rec = models.get(id);
      if (body?.revision !== rec.revision) {
        throw Object.assign(new Error('This model changed in another tab.'), { status: 409, record: clone(rec) });
      }
      const h = history.get(id) || { undo: [], redo: [] };
      if (op === 'undo') {
        const prev = h.undo.pop();
        if (!prev) throw Object.assign(new Error('No model undo is available.'), { status: 400 });
        h.redo.push(snap(rec));
        Object.assign(rec, prev);
      } else if (op === 'redo') {
        const next = h.redo.pop();
        if (!next) throw Object.assign(new Error('No model redo is available.'), { status: 400 });
        h.undo.push(snap(rec));
        Object.assign(rec, next);
      } else if (op === 'reset') {
        h.undo.push(snap(rec)); h.redo = [];
        rec.lod_percent = [100, 25, 5]; delete rec.lod_reduce; rec.fix = { turn: 0 }; rec.materials = {}; rec.glow = []; rec.anchors = []; Object.assign(rec, lowDefaults);
      }
      rec.revision += 1;
      return clone(rec);
    }
    const modelPath = path.match(/^models\/([^/]+)$/);
    if (modelPath) {
      const id = decodeURIComponent(modelPath[1]), rec = models.get(id);
      if (!rec) throw Object.assign(new Error('No such model.'), { status: 404 });
      if (method === 'GET') return publicModel(rec);
      if (method === 'PATCH') {
        if (hooks.patch) {
          const custom = await hooks.patch(id, body, rec);
          if (custom !== undefined) return custom;
        }
        if (body.revision !== rec.revision) {
          throw Object.assign(new Error('This model changed in another tab. Reload its current record.'), { status: 409, record: publicModel(rec) });
        }
        const h = history.get(id) || { undo: [], redo: [] };
        h.undo.push(snap(rec));
        h.redo = [];
        if ('parts' in body) rec.parts = clone(body.parts);
        if ('parts_version' in body) rec.parts_version = body.parts_version;
        if ('lod_percent' in body) {
          const old = rec.lod_percent;
          rec.lod_percent = clone(body.lod_percent);
          ['lod0.glb', 'lod1.glb', 'lod2.glb'].forEach((name, i) => {
            if (old[i] !== rec.lod_percent[i] || (i === 0 && rec.lod_percent[0] === 100)) {
              rec.lods = rec.lods.filter(l => l.name !== name);
              if (i === 0 && rec.lod_percent[0] === 100) delete rec.files['lod0.glb'];
            }
          });
        }
        if ('lod_reduce' in body) {
          const {lodReduce, sameLodReduce} = await import(file('static/twin/model_parts.js'));
          const old = [0,1,2].map(i => lodReduce(rec,i));
          rec.lod_reduce = clone(body.lod_reduce);
          rec.lods = rec.lods.filter(lod => sameLodReduce(old[Number(lod.name[3])],lodReduce(rec,Number(lod.name[3]))));
        }
        if ('fix' in body) rec.fix = clone(body.fix);
        if ('materials' in body) rec.materials = clone(body.materials);
        if ('glow' in body) rec.glow = clone(body.glow);
        if ('anchors' in body) rec.anchors = clone(body.anchors);
        for (const key of ['texture_density','keep_materials','normal_maps']) if (key in body) rec[key] = body[key];
        rec.revision += 1;
        return publicModel(rec);
      }
    }
    if (path === 'editor/imports/uploads' && method === 'POST') {
      const uid = 'up-' + (++uploadSeq);
      uploads.set(uid, { meta: clone(body), chunks: [] });
      return { upload_id: uid, chunk_bytes: 4 * 1024 * 1024 };
    }
    const chunkPath = path.match(/^editor\/imports\/uploads\/([^/]+)\/(\d+)$/);
    if (chunkPath && method === 'PUT') {
      uploads.get(chunkPath[1])?.chunks.push(body);
      return { ok: true };
    }
    const finishPath = path.match(/^editor\/imports\/uploads\/([^/]+)\/finish$/);
    if (finishPath && method === 'POST') {
      const up = uploads.get(finishPath[1]);
      if (hooks.finishUpload) {
        const custom = await hooks.finishUpload(up.meta, models);
        if (custom !== undefined) return custom;
      }
      if (up.meta.lod && up.meta.asset_id) {
        const rec = models.get(up.meta.asset_id);
        const idx = ['lod0.glb', 'lod1.glb', 'lod2.glb'].indexOf(up.meta.lod);
        const {lodReduce, sameLodReduce} = await import(file('static/twin/model_parts.js'));
        if (rec.lod_percent[idx] !== up.meta.percent || !sameLodReduce(lodReduce(rec,idx),up.meta.reduce)) {
          throw Object.assign(new Error('These detail percentages changed. Rebuild the current level.'), { status: 409, record: publicModel(rec) });
        }
        const prevRev = rec.lods.find(l => l.name === up.meta.lod)?.revision || 0;
        rec.lods = rec.lods.filter(l => l.name !== up.meta.lod);
        rec.lods.push({ name: up.meta.lod, triangles: Math.max(12, Math.round(1056 * up.meta.percent / 100)), bytes: up.meta.size || 2048, percent: up.meta.percent, reduce: up.meta.reduce, reduce_result: up.meta.reduce_result, revision: prevRev + 1 });
        rec.files[up.meta.lod] = true;
        (rec._lod_revisions ||= {})[up.meta.lod] = prevRev + 1;
        rec.revision += 1;
        return publicModel(rec);
      }
      const id = IMPORTED_ID + (models.has(IMPORTED_ID) ? '-' + (++uploadSeq) : '');
      if (up.chunks.length) {
        const parts = await Promise.all(up.chunks.map(ch => ch.arrayBuffer()));
        const total = parts.reduce((n, b) => n + b.byteLength, 0);
        const merged = new Uint8Array(total);
        let off = 0;
        for (const b of parts) { merged.set(new Uint8Array(b), off); off += b.byteLength; }
        uploadedBytes.set(id, merged.buffer);
      }
      const created = makeModel(id, {
        name: up.meta.name || 'Imported', revision: 1, lods: [], parts: [], parts_version: undefined,
        files: { 'original.glb': true },
      });
      models.set(created.id, created);
      history.set(created.id, { undo: [], redo: [] });
      return clone(created);
    }
    const cancelPath = path.match(/^editor\/imports\/uploads\/([^/]+)$/);
    if (cancelPath && method === 'DELETE') { uploads.delete(cancelPath[1]); return { ok: true }; }
    const importPath = path.match(/^editor\/imports\/([^/]+)$/);
    if (importPath && method === 'PATCH') {
      const id = decodeURIComponent(importPath[1]), rec = models.get(id);
      if (body.name) rec.name = body.name;
      if (body.kind) rec.kind = body.kind;
      if (body.size) rec.size = body.size;
      if (body.triangles != null) rec.triangles = body.triangles;
      if (body.thumbnail) { rec.thumbnail = '.thumbnail.png'; rec.files['.thumbnail.png'] = true; }
      rec.revision += 1;
      return clone(rec);
    }
    if (importPath && method === 'DELETE') {
      models.delete(decodeURIComponent(importPath[1]));
      return { ok: true };
    }
    throw Object.assign(new Error(`Unhandled test route: ${method} ${path}`), { status: 404 });
  };

  for (const id of [MODEL_ID, MODEL_B_ID, LEGACY_ID, BUILTIN_ID, IMPORTED_ID]) lib.forgetImport(id);
  location.search = initialSearch;
  return { host, api, calls, alerts, models, materials, cleanup(page) { page?.stop(); host.remove(); } };
}

await test('tab_and_deeplink', async () => {
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  assert.equal(c.host.querySelector('[data-library-tab="models"]').getAttribute('aria-selected'), 'true');
  assert.equal(c.host.querySelector('[data-library-tab="materials"]').getAttribute('aria-selected'), 'false');
  assert.equal(c.host.querySelector(`[data-model="${MODEL_ID}"]`).getAttribute('aria-pressed'), 'true');
  assert.equal(window.twinManifest['material-oak'].maps.base_color, 'materials/material-oak/base.png', 'summary rows preserve manifest maps');
  await click(c.host.querySelector('[data-library-tab="materials"]'));
  await pause(30);
  assert.equal(c.host.querySelector('[data-library-tab="materials"]').getAttribute('aria-selected'), 'true');
  assert.ok(c.host.querySelector('[data-material="material-oak"]'), 'Materials tab shows materials grid');
  c.cleanup(page);
});

await test('import_on_models_tab', async () => {
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  const glbFile = new File([FOUR_PART_BYTES], 'new_chair.glb', { type: 'model/gltf-binary' });
  const right = c.host.querySelector('.library-properties');
  assert.ok(right, 'Models right panel exists');
  await fire(right, 'drop', { dataTransfer: { files: [glbFile], types: ['Files'] } });
  // FOUR_PART_BYTES has four sibling meshes, so the piece grid opens; Keep as one model keeps the single-model path.
  for (let i = 0; i < 40 && !c.host.querySelector('[data-action="keep-whole"]'); i++) {
    tick();
    await pause(10);
  }
  const keepWhole = c.host.querySelector('[data-action="keep-whole"]');
  assert.ok(keepWhole, 'multi-piece GLB opens piece grid with Keep as one model');
  assert.equal(c.host.querySelectorAll('[data-piece-row]').length, 4, 'four piece rows shown');
  await click(keepWhole);
  for (let i = 0; i < 80 && (c.models.get(IMPORTED_ID)?.lods?.length || 0) < 2; i++) {
    tick();
    await pause(15);
  }
  assert.ok(c.calls.some(x => x.path === 'editor/imports/uploads' && x.method === 'POST'), 'chunked upload started');
  assert.ok(c.calls.some(x => x.path.startsWith('editor/imports/uploads/') && x.method === 'PUT'), 'chunk uploaded');
  assert.ok(c.calls.some(x => x.path === `models/${IMPORTED_ID}` && x.method === 'PATCH' && x.body.parts_version === 1), 'parts stamped via buildLevels');
  assert.equal(c.models.get(IMPORTED_ID).lods.length, 2, 'mid and far levels uploaded');

  await click(c.host.querySelector('[data-library-tab="materials"]'));
  await pause(30);
  c.calls.length = 0;
  const matRight = c.host.querySelector('.library-properties');
  await fire(matRight, 'drop', { dataTransfer: { files: [glbFile], types: ['Files'] } });
  await pause(40);
  assert.ok(c.calls.some(x => x.path === 'materials' && x.method === 'POST'), 'Materials tab drop calls importGltf');
  assert.equal(c.calls.some(x => x.path === 'editor/imports/uploads'), false, 'Materials tab drop does not call model chunked upload');
  c.cleanup(page);
});

for (const outcome of ['success','cancel','fix-failure']) await test('online_import_early_card_' + outcome, async () => {
  const c = createHarness({ hooks: { patch(id,body) {
    if(outcome==='fix-failure' && id===IMPORTED_ID && body.fix) throw Object.assign(new Error('Fix write failed'),{status:500});
  } } });
  const originalFetch = globalThis.fetch;
  let finishDownload;
  const source = {site:'sketchfab',author:'Invented artist',licence:{label:'CC BY',url:'https://example.org/licence'},page:'https://example.org/model'};
  const row = {source:'sketchfab',source_id:'door',name:'Catalogue Door',author:source.author,
    licence:source.licence,thumbnail:'api/thumb',page:source.page,tags:['door']};
  globalThis.fetch = async (input,opts={}) => {
    const url=typeof input==='string'?input:input.url;
    const json=x=>new Response(JSON.stringify(x));
    if(url.endsWith('/token'))return json({set:true});
    if(url.includes('/sources/') && opts.method==='POST') return new Promise(resolve=>{finishDownload=()=>resolve(json({job:'online-job'}));});
    if(url.endsWith('/online/jobs/online-job'))return json({state:'done',files:[{name:'door.glb'}]});
    if(url.includes('/files/door.glb'))return new Response(FOUR_PART_BYTES);
    if(url.includes('/sources/'))return json({results:[row],cursor:null});
    return originalFetch(input,opts);
  };
  const api=async(path,method,body)=>{
    const result=await c.api(path,method,body);
    if(path===`editor/imports/${IMPORTED_ID}`&&method==='PATCH'&&body.online_job){
      c.models.get(IMPORTED_ID).source=source; result.source=source;
    }
    return result;
  };
  const page=mountLibraryPage(c.host,{api});
  try {
    await page.ready; await pause(30);
    const online=c.host.querySelector('[data-models-online]');online.open=true;await fire(online,'toggle');await pause(10);
    const adding=click(online.querySelector('[data-action="online-add"]'));
    const card=c.host.querySelector('[data-online-import]');assert.ok(card,'opens before POST answers');
    const kind=card.querySelector('select');kind.value='door';await fire(kind,'change');
    card.querySelector('input').value='My catalogue door';
    finishDownload();
    for(let i=0;i<100&&card.querySelector('[type="submit"]').disabled;i++){tick();await pause(10);}
    assert.equal(c.host.querySelector('[data-piece-grid]'),null,'four pieces stay whole online');
    assert.equal(card.querySelector('[type="submit"]').disabled,false,'geometry finished loading');
    if(outcome==='cancel') {
      await click(card.querySelector('[data-action="cancel-online-import"]'));await adding;
      assert.ok(c.calls.some(x=>x.path==='models/online/jobs/online-job'&&x.method==='DELETE'),'DELETE staged online job');
      assert.ok(c.calls.some(x=>x.path===`editor/imports/${IMPORTED_ID}`&&x.method==='DELETE'),'DELETE unaccepted import');
      assert.equal(c.models.has(IMPORTED_ID),false);
      assert.equal(c.host.querySelector('[data-online-import]'),null);
      assert.ok(textOf(online).includes('Import cancelled.'));
      return;
    }
    assert.ok(card.querySelector('[data-size-fix]'),'door height gets a fix: '+textOf(card)+' alerts='+c.alerts.join(';')+' panel='+textOf(online));
    await click(card.querySelector('[data-size-fix]')); await fire(card,'submit');await adding;
    const confirmation=c.calls.find(x=>x.path===`editor/imports/${IMPORTED_ID}`&&x.body?.online_job);
    assert.equal(confirmation.body.name,'My catalogue door'); assert.equal(confirmation.body.kind,'door');
    assert.equal(confirmation.body.online_job,'online-job');
    if(outcome==='fix-failure') {
      const message='Model added, but the size fix could not be saved. Set its height in Properties.';
      assert.ok(textOf(online).includes(message),'panel receives the clear fix failure');
      assert.equal(c.host.querySelector('[role="status"]').textContent,message,'page status matches');
      assert.ok(c.models.has(IMPORTED_ID),'confirmed model stays in the library');
      assert.ok(c.calls.some(x=>x.path===`editor/imports/${IMPORTED_ID}`&&x.body?.thumbnail),'thumbnail still saved');
      for(let i=0;i<100&&(c.models.get(IMPORTED_ID).lods.length<2);i++){tick();await pause(10);}
      assert.equal(c.models.get(IMPORTED_ID).lods.length,2,'lighter versions started and completed after failed fix');
      assert.ok(!c.calls.some(x=>x.path===`editor/imports/${IMPORTED_ID}`&&x.method==='DELETE'));
      assert.equal(c.host.querySelector('[data-online-import]'),null);
      return;
    }
    assert.ok(Math.abs(c.models.get(IMPORTED_ID).fix.height_m-2.032)<1e-8);
    assert.ok(textOf(c.host.querySelector('.library-properties')).includes('From Sketchfab, by Invented artist'));
    assert.ok(c.host.querySelector('.library-properties a[href="https://example.org/licence"]'));
  } finally {c.cleanup(page);}
});

await test('last_percent_wins', async () => {
  // Schedule two edits 10 ms apart independently of build progress, with a stale 409 from the first build.
  let stale409Count = 0;
  const c = createHarness({
    initialSearch: '?model=' + MODEL_ID,
    hooks: {
      async finishUpload(meta, models) {
        if (meta.lod === 'lod1.glb' && meta.percent === 40) {
          await pause(40);
          stale409Count++;
          const rec = models.get(meta.asset_id);
          throw Object.assign(new Error('These detail percentages changed. Rebuild the current level.'), { status: 409, record: clone(rec) });
        }
        return undefined;
      },
    },
  });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  const midInput = c.host.querySelector('[data-lod-percent="1"]');
  assert.ok(midInput, 'Mid percentage input exists');
  // Fire edit 1, pause 10 ms (independent of build progress), fire edit 2.
  const firstEdit = edit(midInput, 'change', { value: '40' });
  await pause(10);
  const secondEdit = edit(midInput, 'change', { value: '30' });
  await Promise.all([firstEdit, secondEdit]);
  for (let i = 0; i < 80 && c.models.get(MODEL_ID).lods.find(l => l.name === 'lod1.glb')?.percent !== 30; i++) {
    tick();
    await pause(15);
  }
  assert.deepEqual(c.models.get(MODEL_ID).lod_percent, [100, 30, 5]);
  assert.equal(c.models.get(MODEL_ID).lods.find(l => l.name === 'lod1.glb')?.percent, 30);
  assert.equal(c.alerts.length, 0, 'stale 409 from superseded percent build is silently ignored');
  // Switch to Mid and verify the final displayed level reflects the 30% level.
  await click(c.host.querySelector('[data-model-level="1"]'));
  await pause(30);
  assert.match(c.host.querySelector('[data-level-stats]').textContent, /Mid \(30%\)/);
  assert.equal(page.modelsView.preview.currentModel.userData.modelMaterialKey[1], 'lod1.glb');
  assert.ok(stale409Count <= 1);
  c.cleanup(page);
});

await test('conflict_reloads', async () => {
  let rejectOnce = true;
  const c = createHarness({
    initialSearch: '?model=' + MODEL_ID,
    hooks: {
      async patch(id, body, rec) {
        if (rejectOnce) {
          rejectOnce = false;
          rec.revision += 1;
          rec.fix = { turn: 180 };
          throw Object.assign(new Error('This model changed in another tab. Reload its current record.'), { status: 409, record: clone(rec) });
        }
        return undefined;
      },
    },
  });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  await click(c.host.querySelector('[data-turn="90"]'));
  await pause(40);
  assert.equal(c.alerts.length, 1, 'calls showGlobalAlert once on 409');
  assert.equal(c.host.querySelector('[data-turn="180"]').getAttribute('aria-pressed'), 'true', 'reloaded record applied to UI');
  c.cleanup(page);
});

await test('mirror_glass_in_part_palette_applies_builtin_look', async () => {
  const c = createHarness();
  c.materials.set('mirror', {...makeMaterial('mirror','Mirror glass','#fafbfc'), source:'builtin', revision:0});
  const page = mountLibraryPage(c.host, {api:c.api});
  try {
    await page.ready; await pause(30);
    const choice=c.host.querySelector('[data-palette-material="mirror"]');
    assert.ok(choice); assert.ok(choice.textContent.includes('Mirror glass'));
    await click(choice);
    await click(c.host.querySelector('[data-model-part="Glass"] [data-slot-use]')); await pause(40);
    assert.equal(c.models.get(MODEL_ID).materials.Glass.material,'mirror');
  } finally { c.cleanup(page); }
});

await test('part_rows', async () => {
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  const rows = c.host.querySelectorAll('[data-model-part]');
  assert.equal(rows.length, 4, 'four rows for four-part fixture');
  const woodRow = c.host.querySelector('[data-model-part="Wood"]');
  const noUvRow = c.host.querySelector('[data-model-part="unnamed"]');
  assert.equal(noUvRow.querySelector('[data-part-texture="model"]').disabled, true, 'no-uv row has Models own disabled');
  assert.equal(woodRow.querySelector('[data-part-texture="model"]').disabled, false, 'uv row enables Models own');
  assert.equal(shown(woodRow.querySelector('[data-part-tiles]')), false, 'Tiles hidden in Real size mode');
  await click(c.host.querySelector('[data-palette-material="material-oak"]'));
  await click(woodRow.querySelector('[data-slot-use]'));
  await pause(40);
  assert.equal(c.models.get(MODEL_ID).materials.Wood.material, 'material-oak');
  assert.equal(shown(woodRow.querySelector('[data-part-tiles]')), false, 'Tiles still hidden in Real size');
  await click(woodRow.querySelector('[data-part-texture="model"]'));
  await pause(40);
  assert.equal(c.models.get(MODEL_ID).materials.Wood.texture, 'model');
  assert.equal(shown(woodRow.querySelector('[data-part-tiles]')), true, 'Tiles shown in Models own');
  await click(woodRow.querySelector('[data-slot-clear]'));
  await pause(40);
  assert.equal('Wood' in c.models.get(MODEL_ID).materials, false, 'Clear sends materials without that key');
  c.cleanup(page);
});

await test('size_and_turn', async () => {
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  const axis = c.host.querySelector('[data-fix-axis]');
  const feet = c.host.querySelector('[data-fix-feet]');
  const inches = c.host.querySelector('[data-fix-inches]');
  axis.value = 'height_m';
  feet.value = '2';
  await edit(inches, 'change', { value: '6' });
  await pause(40);
  const fixPatch = c.calls.filter(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH' && x.body.fix).at(-1);
  assert.ok(Math.abs(fixPatch.body.fix.height_m - 0.762) < 1e-6, '2 ft 6 in height PATCHes height_m 0.762');
  await click(c.host.querySelector('[data-action="turn-90"]'));
  await pause(40);
  const turnPatch = c.calls.filter(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH' && x.body.fix).at(-1);
  assert.equal(turnPatch.body.fix.turn, 90, 'quarter turn sends turn: 90');
  c.cleanup(page);
});

await test('builtin_no_levels', async () => {
  const c = createHarness({ initialSearch: '?model=' + BUILTIN_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  const levelsSection = c.host.querySelector('[data-model-levels]');
  assert.ok(!levelsSection || !shown(levelsSection), 'built-in hides Detail levels');
  const delBtn = c.host.querySelector('[data-action="delete"]');
  assert.ok(!delBtn || !shown(delBtn), 'built-in hides Delete');
  assert.ok(shown(c.host.querySelector('[data-model-parts]')), 'built-in shows Parts');
  assert.ok(shown(c.host.querySelector('[data-model-fix]')), 'built-in shows Size');
  c.cleanup(page);
});

await test('old_import_regenerates', async () => {
  const legacy = makeModel(LEGACY_ID, {
    name: 'Legacy chair', revision: 1, parts: [], parts_version: undefined,
    lods: [{ name: 'lod1.glb', triangles: 264, bytes: 12000, percent: 25, revision: 0 }],
  });
  const c = createHarness({ initialSearch: '?model=' + LEGACY_ID, models: [legacy] });
  let buildCalls = 0;
  const progressSeen = [];
  const host = document.createElement('div'); document.body.append(host);
  const view = mountModels(host, {
    api: c.api,
    initialModelId: LEGACY_ID,
    buildLevels: async (rec, src, opts) => {
      buildCalls++;
      opts.progress('Making lighter versions… 1 of 2');
      progressSeen.push(host.querySelector('[data-model-progress]')?.textContent || '');
      return await opts.patch({ parts: clone(FOUR_PARTS), parts_version: 1 });
    },
  });
  await view.ready;
  await pause(40);
  assert.equal(buildCalls, 1, 'calls buildLevels once for record without parts_version');
  assert.ok(progressSeen.some(t => /Making lighter versions/.test(t)), 'shows rebuild progress');
  assert.equal(host.querySelectorAll('[data-model-part]').length, 4, 'parts appear after stamp');
  view.stop(); host.remove(); c.host.remove();
});

await test('undo_redo_reset_buttons', async () => {
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  await click(c.host.querySelector('[data-turn="90"]'));
  await pause(40);
  const revAfterTurn = c.models.get(MODEL_ID).revision;
  await click(c.host.querySelector('[data-action="undo"]'));
  await pause(40);
  const undoCall = c.calls.find(x => x.path === `models/${MODEL_ID}/undo` && x.method === 'POST');
  assert.deepEqual(undoCall.body, { revision: revAfterTurn });
  assert.equal(c.host.querySelector('[data-turn="0"]').getAttribute('aria-pressed'), 'true');
  const revAfterUndo = c.models.get(MODEL_ID).revision;
  await click(c.host.querySelector('[data-action="redo"]'));
  await pause(40);
  const redoCall = c.calls.find(x => x.path === `models/${MODEL_ID}/redo` && x.method === 'POST');
  assert.deepEqual(redoCall.body, { revision: revAfterUndo });
  assert.equal(c.host.querySelector('[data-turn="90"]').getAttribute('aria-pressed'), 'true');
  const revAfterRedo = c.models.get(MODEL_ID).revision;
  await click(c.host.querySelector('[data-action="reset"]'));
  await pause(40);
  const resetCall = c.calls.find(x => x.path === `models/${MODEL_ID}/reset` && x.method === 'POST');
  assert.deepEqual(resetCall.body, { revision: revAfterRedo });
  assert.equal(c.host.querySelector('[data-turn="0"]').getAttribute('aria-pressed'), 'true');
  c.cleanup(page);
});

await test('thumbnail_rerenders', async () => {
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  // Spy on canvas.toDataURL so we prove the captured preview thumbnail (not the constant fallback) is sent.
  const canvas = c.host.querySelector('.library-preview canvas');
  let captureCount = 0;
  canvas.toDataURL = () => `data:image/png;base64,SPIED_CAPTURE_${++captureCount}`;

  c.calls.length = 0;
  await click(c.host.querySelector('[data-turn="90"]'));
  await pause(60);
  const thumbPatch = c.calls.find(x => x.path === `editor/imports/${MODEL_ID}` && x.method === 'PATCH' && x.body?.thumbnail);
  assert.ok(thumbPatch, 'fix change sends new thumbnail through PATCH editor/imports/{id}');
  assert.equal(thumbPatch.body.thumbnail, 'data:image/png;base64,SPIED_CAPTURE_1', 'spied preview capture sent for fix');

  c.calls.length = 0;
  await click(c.host.querySelector('[data-palette-material="material-oak"]'));
  await click(c.host.querySelector('[data-model-part="Wood"] [data-slot-use]'));
  await pause(60);
  const thumbPatch2 = c.calls.find(x => x.path === `editor/imports/${MODEL_ID}` && x.method === 'PATCH' && x.body?.thumbnail);
  assert.ok(thumbPatch2, 'parts change sends new thumbnail through PATCH editor/imports/{id}');
  assert.equal(thumbPatch2.body.thumbnail, 'data:image/png;base64,SPIED_CAPTURE_2', 'spied preview capture sent for part change');
  c.cleanup(page);
});

await test('preview_part_at_highlight_wireframe_and_drop', async () => {
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);
  tick();
  const preview = page.modelsView.preview;
  const canvas = c.host.querySelector('.library-preview canvas');
  const pt = preview.partScreenPoint('Wood');
  assert.ok(pt && Number.isFinite(pt.x) && Number.isFinite(pt.y), 'partScreenPoint resolves Wood');
  assert.equal(preview.partAt(pt.x, pt.y), 'Wood', 'partAt raycasts the Wood part');

  preview.setWireframe(true);
  assert.equal(preview.isWireframe(), true);
  preview.setWireframe(false);

  // Dispatch real dragstart -> dragover (highlight) -> drop (override saved) on the canvas.
  const store = {};
  const dt = {
    types: ['application/x-chauffeur-material'],
    setData(k, v) { store[k] = v; },
    getData(k) { return store[k] || ''; },
  };
  const oakTile = c.host.querySelector('[data-palette-material="material-oak"]');
  await fire(oakTile, 'dragstart', { dataTransfer: dt });
  await fire(canvas, 'dragover', { clientX: pt.x, clientY: pt.y, dataTransfer: dt });
  assert.equal(preview.highlightedPart(), 'Wood', 'dragover highlights Wood part');
  await fire(canvas, 'drop', { clientX: pt.x, clientY: pt.y, dataTransfer: dt });
  await fire(oakTile, 'dragend', { dataTransfer: dt });
  await pause(50);
  assert.equal(preview.highlightedPart(), null, 'drop clears highlight');
  assert.equal(c.models.get(MODEL_ID).materials.Wood?.material, 'material-oak', 'drop saves Oak on Wood');
  c.cleanup(page);
});

// Regression 1: percentage edits immediately reconcile displayed level (including 60% -> 100% Full).
await test('percent_edit_reconciles_preview', async () => {
  const full60 = makeModel(MODEL_ID, {
    lod_percent: [60, 25, 5],
    files: { 'original.glb': true, 'lod0.glb': true, 'lod1.glb': true, 'lod2.glb': true },
    lods: [
      { name: 'lod0.glb', triangles: 630, bytes: 24000, percent: 60, revision: 1 },
      { name: 'lod1.glb', triangles: 264, bytes: 12000, percent: 25, revision: 1 },
      { name: 'lod2.glb', triangles: 64, bytes: 4800, percent: 5, revision: 1 },
    ],
  });
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [full60] });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);
  assert.equal(page.modelsView.preview.currentModel.userData.modelMaterialKey[1], 'lod0.glb', 'initially displays lod0.glb at 60%');

  // Change Full from 60% back to 100%: server removes lod0.glb and no build runs; preview must immediately switch to original.glb.
  const fullInput = c.host.querySelector('[data-lod-percent="0"]');
  await edit(fullInput, 'change', { value: '100' });
  await pause(50);
  assert.equal(page.modelsView.preview.currentModel.userData.modelMaterialKey[1], 'original.glb', '100% Full immediately reloads original.glb');

  // Switch to Mid (25%), then edit Mid to 40%: preview must immediately fall back to valid Full while Mid rebuilds.
  await click(c.host.querySelector('[data-model-level="1"]'));
  await pause(40);
  assert.equal(page.modelsView.preview.currentModel.userData.modelMaterialKey[1], 'lod1.glb');
  const midInput = c.host.querySelector('[data-lod-percent="1"]');
  await edit(midInput, 'change', { value: '40' });
  await pause(40);
  assert.equal(c.host.querySelector('[data-model-level="0"]').getAttribute('aria-pressed'), 'true', 'falls back to Full while Mid rebuilds');
  assert.equal(page.modelsView.preview.currentModel.userData.modelMaterialKey[1], 'original.glb');
  c.cleanup(page);
});

// Regression 2: archived household material present in page_manifest (without archived flag) falls back to original and warns once.
await test('archived_material_falls_back_and_warns_once', async () => {
  const archivedId = 'material-archived-oak';
  const rec = makeModel(MODEL_ID, {
    materials: { Wood: { material: archivedId, texture: 'real' } },
  });
  const c = createHarness({
    initialSearch: '?model=' + MODEL_ID,
    models: [rec],
    // Mirror services/twin_materials.py:page_manifest(), which omits archived:true on archived household materials.
    extraManifest: {
      [archivedId]: { kind: 'material', household: true, revision: 1, params: clone(matParams), maps: {} },
    },
  });
  const warns = [];
  const origWarn = console.warn;
  console.warn = (...args) => warns.push(args.join(' '));
  try {
    const page = mountLibraryPage(c.host, { api: c.api });
    await page.ready;
    await pause(40);
    const woodMesh = () => {
      let found = null;
      page.modelsView.preview.currentModel.traverse(o => { if (o.isMesh && o.userData.partKey === 'Wood') found = o; });
      return found;
    };
    assert.equal(woodMesh().material.name, 'Wood', 'archived override falls back to original material');
    // Reload via Mid level and verify original stays and warning fires only once total.
    await click(c.host.querySelector('[data-model-level="1"]'));
    await pause(40);
    assert.equal(woodMesh().material.name, 'Wood', 'repeated load keeps original material');
    assert.equal(warns.filter(w => w.includes('Wood')).length, 1, 'warns once across repeated loads');
    c.cleanup(page);
  } finally {
    console.warn = origWarn;
  }
});

// Regression 3: preview disposes every preview-owned geometry on swap/stop and never disposes shared cache materials while live.
await test('preview_disposes_owned_resources_and_keeps_shared_cache', async () => {
  const recA = makeModel(MODEL_ID, { thumbnail: '.thumbnail.png', materials: { Wood: { material: 'material-oak', texture: 'real' } } });
  const recB = makeModel(MODEL_B_ID, { name: 'Second chair', thumbnail: '.thumbnail.png' });
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [recA, recB] });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);

  const trackedGeos = new Set(), disposedGeos = new Set();
  const trackCurrent = () => {
    const m = page.modelsView.preview.currentModel;
    assert.ok(m, 'current model loaded');
    m.traverse(o => {
      if (o.isMesh && o.geometry && !trackedGeos.has(o.geometry)) {
        trackedGeos.add(o.geometry);
        o.geometry.addEventListener('dispose', () => disposedGeos.add(o.geometry));
      }
    });
  };
  let sharedMat = null, sharedMatDisposedBeforeStop = 0, sharedMatDisposedTotal = 0;
  page.modelsView.preview.currentModel.traverse(o => {
    if (o.isMesh && o.userData.partKey === 'Wood') sharedMat = o.material;
  });
  assert.ok(sharedMat, 'Wood uses shared material from cache');
  sharedMat.addEventListener('dispose', () => { sharedMatDisposedTotal++; });

  trackCurrent(); // Full of A (4 geometries)
  await click(c.host.querySelector('[data-model-level="1"]'));
  await pause(40);
  trackCurrent(); // Mid of A (4 more geometries)
  sharedMatDisposedBeforeStop = sharedMatDisposedTotal;
  assert.equal(sharedMatDisposedBeforeStop, 0, 'shared cache material not disposed while swapping levels');

  await click(c.host.querySelector(`[data-model="${MODEL_B_ID}"]`));
  await pause(40);
  trackCurrent(); // Full of B (4 more geometries)
  assert.equal(sharedMatDisposedTotal, 0, 'shared cache material not disposed while switching models');
  assert.equal(trackedGeos.size, 12, '12 preview geometries tracked across Full -> Mid -> Model B');

  c.cleanup(page);
  assert.equal(disposedGeos.size, trackedGeos.size, 'every preview-owned geometry disposed by stop');
  assert.equal(sharedMatDisposedTotal, 1, 'shared cache material disposed cleanly on teardown');
});

// Regression R1-1: refreshing a material while a Mid preview load is in flight ends on the new revision
// and disposes every retired material (including any late material allocated by the superseded load).
await test('material_refresh_during_preview_load_uses_new_revision_and_disposes_retired', async () => {
  const rec = makeModel(MODEL_ID, {
    thumbnail: '.thumbnail.png',
    materials: { Wood: { material: 'material-oak', texture: 'real' } },
  });
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [rec] });
  // Set Oak revision 1 to brown.
  c.materials.get('material-oak').params.tint = '#8b4513';
  window.twinManifest['material-oak'].params.tint = '#8b4513';

  let releaseHeldMid, heldMidStarted = false;
  const heldMidGate = new Promise(r => { releaseHeldMid = r; });
  const createdMaterials = new Set(), disposedMaterials = new Set();
  const trackMaterials = obj => {
    obj?.traverse(o => {
      const mat = o.isMesh ? o.material : null;
      if (mat && !createdMaterials.has(mat)) {
        createdMaterials.add(mat);
        mat.addEventListener('dispose', () => disposedMaterials.add(mat));
      }
    });
  };
  let midLoadCount = 0;
  const host = document.createElement('div'); document.body.append(host);
  const view = mountModels(host, {
    api: c.api,
    initialModelId: MODEL_ID,
    materials: [...c.materials.values()].map(clone),
    loadModel: async (id, kit, onLate, opts) => {
      if (opts?.lodName === 'lod1.glb' && ++midLoadCount === 1) {
        heldMidStarted = true;
        await heldMidGate;
      }
      const loaded = await lib.loadModel(id, kit, onLate, opts);
      trackMaterials(loaded);
      return loaded;
    },
  });
  await view.ready;
  await pause(40);
  trackMaterials(view.preview.currentModel);
  const woodMat = () => {
    let mat = null;
    view.preview.currentModel?.traverse(o => { if (o.isMesh && o.userData.partKey === 'Wood') mat = o.material; });
    return mat;
  };
  assert.equal(woodMat().userData.materialRevision, 1, 'initial Full uses Oak rev 1');

  // Start Mid load (held in flight with rev 1 brown kit).
  const midClick = click(host.querySelector('[data-model-level="1"]'));
  for (let i = 0; i < 30 && !heldMidStarted; i++) await pause(10);
  assert.equal(heldMidStarted, true, 'first Mid load is held in flight');

  // Refresh Oak to revision 2 (green) while the first Mid load is still pending.
  const oakRev2 = { ...clone(c.materials.get('material-oak')), revision: 2, params: { ...clone(matParams), tint: '#22aa44' }, maps: {} };
  window.twinManifest['material-oak'] = { kind: 'material', household: true, revision: 2, params: clone(oakRev2.params), maps: {} };
  view.setMaterials([oakRev2, clone(c.materials.get('material-walnut'))]);
  await pause(50);
  trackMaterials(view.preview.currentModel);
  assert.equal(woodMat().userData.materialRevision, 2, 'restarted Mid load renders Oak rev 2');
  assert.equal(woodMat().color.getHexString(), '22aa44', 'preview shows rev 2 green');

  // Now release the stale held Mid load from rev 1.
  releaseHeldMid();
  await midClick;
  await pause(50);
  assert.equal(woodMat().userData.materialRevision, 2, 'late rev 1 load must not revert preview');
  assert.equal(woodMat().color.getHexString(), '22aa44', 'preview stays on rev 2 green');

  // Every retired rev-1 material and rev-2 material must be disposed by stop().
  view.stop();
  host.remove();
  c.host.remove();
  assert.ok(createdMaterials.size >= 4, 'tracked multiple materials across loads');
  assert.equal(disposedMaterials.size, createdMaterials.size, 'every retired and active material disposed by stop');
});

// Regression R2-1 (inverse completion order): holding both the first rev-1 Mid load and the restarted
// rev-2 Mid load, then releasing the stale rev-1 Mid load first, must not dispose any material of the
// displayed Full mesh while Full is still on screen; rev-1 disposes once Mid rev-2 replaces Full.
await test('material_refresh_inverse_completion_keeps_displayed_materials_alive', async () => {
  const rec = makeModel(MODEL_ID, {
    thumbnail: '.thumbnail.png',
    materials: { Wood: { material: 'material-oak', texture: 'real' } },
  });
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [rec] });
  c.materials.get('material-oak').params.tint = '#8b4513';
  window.twinManifest['material-oak'].params.tint = '#8b4513';

  let releaseFirstMid, releaseSecondMid, firstMidStarted = false, secondMidStarted = false;
  const firstMidGate = new Promise(r => { releaseFirstMid = r; });
  const secondMidGate = new Promise(r => { releaseSecondMid = r; });
  const createdMaterials = new Set(), disposedMaterials = new Set();
  const trackMaterials = obj => {
    obj?.traverse(o => {
      const mat = o.isMesh ? o.material : null;
      if (mat && !createdMaterials.has(mat)) {
        createdMaterials.add(mat);
        mat.addEventListener('dispose', () => disposedMaterials.add(mat));
      }
    });
  };
  const liveMaterialsOf = obj => {
    const out = new Set();
    obj?.traverse(o => { if (o.isMesh && o.material) out.add(o.material); });
    return out;
  };
  let midLoadCount = 0;
  const host = document.createElement('div'); document.body.append(host);
  const view = mountModels(host, {
    api: c.api,
    initialModelId: MODEL_ID,
    materials: [...c.materials.values()].map(clone),
    loadModel: async (id, kit, onLate, opts) => {
      if (opts?.lodName === 'lod1.glb') {
        const n = ++midLoadCount;
        if (n === 1) { firstMidStarted = true; await firstMidGate; }
        else if (n === 2) { secondMidStarted = true; await secondMidGate; }
      }
      const loaded = await lib.loadModel(id, kit, onLate, opts);
      trackMaterials(loaded);
      return loaded;
    },
  });
  await view.ready;
  await pause(40);
  const initialFull = view.preview.currentModel;
  trackMaterials(initialFull);
  const woodMat = () => {
    let mat = null;
    view.preview.currentModel?.traverse(o => { if (o.isMesh && o.userData.partKey === 'Wood') mat = o.material; });
    return mat;
  };
  const rev1Wood = woodMat();
  assert.equal(rev1Wood.userData.materialRevision, 1, 'initial Full uses Oak rev 1');

  // Hold first Mid load (rev 1), refresh Oak to rev 2, and hold restarted Mid load (rev 2).
  const midClick = click(host.querySelector('[data-model-level="1"]'));
  for (let i = 0; i < 30 && !firstMidStarted; i++) await pause(10);
  assert.equal(firstMidStarted, true, 'first Mid load held');

  const oakRev2 = { ...clone(c.materials.get('material-oak')), revision: 2, params: { ...clone(matParams), tint: '#22aa44' }, maps: {} };
  window.twinManifest['material-oak'] = { kind: 'material', household: true, revision: 2, params: clone(oakRev2.params), maps: {} };
  view.setMaterials([oakRev2, clone(c.materials.get('material-walnut'))]);
  for (let i = 0; i < 30 && !secondMidStarted; i++) await pause(10);
  assert.equal(secondMidStarted, true, 'restarted Mid load held');

  // Release stale rev-1 Mid load BEFORE restarted rev-2 Mid load finishes.
  releaseFirstMid();
  await midClick;
  await pause(40);
  assert.equal(view.preview.currentModel, initialFull, 'original Full remains displayed while replacement Mid is pending');
  for (const mat of liveMaterialsOf(initialFull)) {
    assert.equal(disposedMaterials.has(mat), false, 'no displayed mesh material may be disposed while Full is on screen');
  }
  assert.equal(disposedMaterials.has(rev1Wood), false, 'displayed Oak rev-1 material stays undisposed');

  // Now release the restarted rev-2 Mid load: Full detaches, Mid rev-2 displays, and retired rev-1 disposes.
  releaseSecondMid();
  await pause(50);
  trackMaterials(view.preview.currentModel);
  assert.notEqual(view.preview.currentModel, initialFull, 'Mid rev-2 replaced Full');
  const rev2Wood = woodMat();
  assert.equal(rev2Wood.userData.materialRevision, 2, 'preview moved to Oak rev 2');
  assert.equal(rev2Wood.color.getHexString(), '22aa44', 'preview shows rev 2 green');
  assert.equal(disposedMaterials.has(rev2Wood), false, 'active rev 2 material stays undisposed');
  assert.equal(disposedMaterials.has(rev1Wood), true, 'retired rev 1 material disposed once Full detached');

  view.stop();
  host.remove();
  c.host.remove();
  assert.equal(disposedMaterials.size, createdMaterials.size, 'every created material disposed by stop');
});

// Regression R2-1 (replacement failure variants): if the restarted replacement load throws, is cancelled,
// or returns null after the stale rev-1 load finishes, the displayed Full mesh stays undisposed and usable
// until stop(), when every material is disposed cleanly.
await test('material_refresh_replacement_failure_keeps_displayed_mesh_usable_and_disposes_at_stop', async () => {
  for (const mode of ['throw', 'cancelled', 'null']) {
    const rec = makeModel(MODEL_ID, {
      thumbnail: '.thumbnail.png',
      materials: { Wood: { material: 'material-oak', texture: 'real' } },
    });
    const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [rec] });
    c.materials.get('material-oak').params.tint = '#8b4513';
    window.twinManifest['material-oak'].params.tint = '#8b4513';

    let releaseFirstMid, releaseSecondMid, firstMidStarted = false, secondMidStarted = false;
    const firstMidGate = new Promise(r => { releaseFirstMid = r; });
    const secondMidGate = new Promise(r => { releaseSecondMid = r; });
    const createdMaterials = new Set(), disposedMaterials = new Set();
    const trackMaterials = obj => {
      obj?.traverse(o => {
        const mat = o.isMesh ? o.material : null;
        if (mat && !createdMaterials.has(mat)) {
          createdMaterials.add(mat);
          mat.addEventListener('dispose', () => disposedMaterials.add(mat));
        }
      });
    };
    const liveMaterialsOf = obj => {
      const out = new Set();
      obj?.traverse(o => { if (o.isMesh && o.material) out.add(o.material); });
      return out;
    };
    let midLoadCount = 0;
    const host = document.createElement('div'); document.body.append(host);
    const view = mountModels(host, {
      api: c.api,
      initialModelId: MODEL_ID,
      materials: [...c.materials.values()].map(clone),
      loadModel: async (id, kit, onLate, opts) => {
        if (opts?.lodName === 'lod1.glb') {
          const n = ++midLoadCount;
          if (n === 1) { firstMidStarted = true; await firstMidGate; }
          else if (n === 2) {
            secondMidStarted = true;
            await secondMidGate;
            if (mode === 'throw') throw new Error('replacement mid load failed');
            if (mode === 'cancelled') throw Object.assign(new Error('cancelled'), { cancelled: true });
            return null;
          }
        }
        const loaded = await lib.loadModel(id, kit, onLate, opts);
        trackMaterials(loaded);
        return loaded;
      },
    });
    await view.ready;
    await pause(40);
    const initialFull = view.preview.currentModel;
    trackMaterials(initialFull);
    const woodMat = () => {
      let mat = null;
      view.preview.currentModel?.traverse(o => { if (o.isMesh && o.userData.partKey === 'Wood') mat = o.material; });
      return mat;
    };
    const rev1Wood = woodMat();
    assert.equal(rev1Wood.userData.materialRevision, 1, `${mode}: initial Full uses Oak rev 1`);

    const midClick = click(host.querySelector('[data-model-level="1"]'));
    for (let i = 0; i < 30 && !firstMidStarted; i++) await pause(10);
    assert.equal(firstMidStarted, true, `${mode}: first Mid load held`);

    const oakRev2 = { ...clone(c.materials.get('material-oak')), revision: 2, params: { ...clone(matParams), tint: '#22aa44' }, maps: {} };
    window.twinManifest['material-oak'] = { kind: 'material', household: true, revision: 2, params: clone(oakRev2.params), maps: {} };
    view.setMaterials([oakRev2, clone(c.materials.get('material-walnut'))]);
    for (let i = 0; i < 30 && !secondMidStarted; i++) await pause(10);
    assert.equal(secondMidStarted, true, `${mode}: restarted Mid load held`);

    // Release stale rev-1 Mid load first, then settle the replacement with the failure mode.
    releaseFirstMid();
    await midClick;
    await pause(30);
    releaseSecondMid();
    await pause(50);

    assert.equal(view.preview.currentModel, initialFull, `${mode}: original Full stays displayed`);
    assert.equal(woodMat(), rev1Wood, `${mode}: Full Wood mesh still holds its rev-1 material`);
    for (const mat of liveMaterialsOf(initialFull)) {
      assert.equal(disposedMaterials.has(mat), false, `${mode}: displayed mesh materials remain undisposed`);
    }
    // Displayed mesh remains interactive/usable (wireframe toggle + part hit-testing).
    view.preview.setWireframe(true);
    assert.equal(view.preview.isWireframe(), true, `${mode}: preview remains usable`);
    view.preview.setWireframe(false);

    // Everything is disposed cleanly at stop().
    view.stop();
    host.remove();
    c.host.remove();
    assert.equal(disposedMaterials.has(rev1Wood), true, `${mode}: displayed rev-1 material disposed at stop`);
    assert.equal(disposedMaterials.size, createdMaterials.size, `${mode}: all tracked materials disposed at stop`);
  }
});

// Regression R1-3: projected bounds of wide, tall, long-thin and four-part models fill 70%-95% of the limiting dimension.
await test('thumbnail_framing_fills_70_to_95_percent', () => {
  const shapes = [
    ['wide', [4, 0.4, 0.5]],
    ['tall', [0.4, 4, 0.5]],
    ['long_thin', [6, 0.15, 0.15]],
    ['four_part', [1.94, 0.44, 0.44]],
  ];
  for (const [aspectW, aspectH] of [[112, 96], [160, 128]]) {
    for (const [label, [w, h, d]] of shapes) {
      const box = new THREE.Box3(new THREE.Vector3(-w / 2, 0, -d / 2), new THREE.Vector3(w / 2, h, d / 2));
      const camera = new THREE.PerspectiveCamera(36, aspectW / aspectH, 0.01, 100);
      const metrics = frameThumbnailCamera(box, camera);
      assert.ok(metrics.limiting >= 0.70 && metrics.limiting <= 0.95,
        `${label} (${aspectW}x${aspectH}) fills ${Math.round(metrics.limiting * 100)}% (want 70%-95%)`);
      assert.ok(metrics.maxAbs <= 0.98, `${label} stays inside viewport (maxAbs=${metrics.maxAbs.toFixed(3)})`);
    }
  }
});

// Regression 4: quick consecutive part edits preserve both overrides inside writeChain.
await test('quick_part_edits_preserve_both', async () => {
  let releaseFirst;
  const firstGate = new Promise(r => { releaseFirst = r; });
  let patchCount = 0;
  const c = createHarness({
    initialSearch: '?model=' + MODEL_ID,
    hooks: {
      async patch(id, body) {
        if (++patchCount === 1) await firstGate;
        return undefined;
      },
    },
  });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  await click(c.host.querySelector('[data-palette-material="material-oak"]'));
  // Click Use selected on Wood (delayed), then immediately click Use selected on Glass while Wood's PATCH is in flight.
  const firstClick = click(c.host.querySelector('[data-model-part="Wood"] [data-slot-use]'));
  await pause(10);
  const secondClick = click(c.host.querySelector('[data-model-part="Glass"] [data-slot-use]'));
  await pause(10);
  releaseFirst();
  await Promise.all([firstClick, secondClick]);
  await pause(50);
  assert.equal(c.models.get(MODEL_ID).materials.Wood?.material, 'material-oak', 'first override preserved');
  assert.equal(c.models.get(MODEL_ID).materials.Glass?.material, 'material-oak', 'second override preserved');
  assert.equal(c.alerts.length, 0);
  c.cleanup(page);
});

// Regression 5: a late PATCH reply for model A does not re-select A or overwrite model B's properties.
await test('late_reply_does_not_reselect_old_model', async () => {
  let releaseTurnA;
  const gateA = new Promise(r => { releaseTurnA = r; });
  const recA = makeModel(MODEL_ID, { name: 'Chair A', fix: { turn: 0 } });
  const recB = makeModel(MODEL_B_ID, { name: 'Chair B', fix: { turn: 180 } });
  const c = createHarness({
    initialSearch: '?model=' + MODEL_ID,
    models: [recA, recB],
    hooks: {
      async patch(id) {
        if (id === MODEL_ID) await gateA;
        return undefined;
      },
    },
  });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  // Start a delayed turn PATCH on A, then select B before A's reply returns.
  const turnA = click(c.host.querySelector('[data-turn="90"]'));
  await pause(10);
  await click(c.host.querySelector(`[data-model="${MODEL_B_ID}"]`));
  await pause(30);
  assert.equal(c.host.querySelector(`[data-model="${MODEL_B_ID}"]`).getAttribute('aria-pressed'), 'true');
  assert.equal(c.host.querySelector('[data-model-field="name"]').value, 'Chair B');
  releaseTurnA();
  await turnA;
  await pause(50);
  assert.equal(c.host.querySelector(`[data-model="${MODEL_B_ID}"]`).getAttribute('aria-pressed'), 'true', 'B stays selected');
  assert.equal(c.host.querySelector(`[data-model="${MODEL_ID}"]`).getAttribute('aria-pressed'), 'false', 'A is not re-selected');
  assert.equal(c.host.querySelector('[data-model-field="name"]').value, 'Chair B', 'B properties stay intact');
  assert.equal(c.host.querySelector('[data-turn="180"]').getAttribute('aria-pressed'), 'true', 'B turn stays 180');
  assert.equal(c.models.get(MODEL_ID).fix.turn, 90, 'A change still saved on server');
  c.cleanup(page);
});

// Regression 6: rapid Materials -> Models -> Materials tab switch while a material PATCH is delayed ends on Materials.
await test('tab_switch_race_keeps_latest_tab', async () => {
  let releaseMatPatch;
  const matGate = new Promise(r => { releaseMatPatch = r; });
  const c = createHarness({
    initialSearch: '?material=material-oak',
    hooks: {
      async materialPatch() { await matGate; },
    },
  });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  // Edit material so flush(context) has a pending PATCH that blocks switchTab('models').
  await edit(c.host.querySelector('[data-param="normal_scale"][type="number"]'), 'input', { value: '2' });
  const toModels = click(c.host.querySelector('[data-library-tab="models"]'));
  await pause(10);
  const backToMaterials = click(c.host.querySelector('[data-library-tab="materials"]'));
  await pause(10);
  releaseMatPatch();
  await Promise.all([toModels, backToMaterials]);
  await pause(40);
  assert.equal(c.host.querySelector('[data-library-tab="materials"]').getAttribute('aria-selected'), 'true');
  assert.ok(c.host.querySelector('[data-material="material-oak"]'), 'Materials grid is attached');
  assert.equal(c.host.querySelector('[data-model-grid]'), null, 'Models grid is not attached');
  c.cleanup(page);
});

// Regression 7: built-ins render thumbnails locally and refresh on visual edits without saving to the server.
await test('builtin_thumbnail_generated_and_refreshed_without_server_save', async () => {
  const origRender = Renderer.prototype.render;
  let thumbRenderCount = 0;
  Renderer.prototype.render = function(scene, camera) {
    if (this.domElement && !this.domElement.toDataURL) {
      this.domElement.toDataURL = () => `data:image/png;base64,GENERATED_THUMB_${++thumbRenderCount}`;
    }
    return origRender.call(this, scene, camera);
  };
  try {
    const c = createHarness({ initialSearch: '?model=' + BUILTIN_ID });
    const page = mountLibraryPage(c.host, { api: c.api });
    await page.ready;
    await pause(50);
    const canvas = c.host.querySelector('.library-preview canvas');
    canvas.toDataURL = () => `data:image/png;base64,BUILTIN_LIVE_${++thumbRenderCount}`;
    const builtinImg = () => c.host.querySelector(`[data-model="${BUILTIN_ID}"] img`);
    // Initial thumbnail generated on the detached canvas (or live preview) for the built-in with no saved thumbnail.
    const initialSrc = builtinImg().src || '';
    assert.match(initialSrc, /^data:image\/png;base64,/, 'built-in card has generated thumbnail');
    // Edit built-in turn -> refreshes its card thumbnail locally WITHOUT calling PATCH editor/imports/...
    c.calls.length = 0;
    await click(c.host.querySelector('[data-turn="90"]'));
    await pause(50);
    const updatedSrc = builtinImg().src || '';
    assert.match(updatedSrc, /^data:image\/png;base64,BUILTIN_LIVE_/, 'built-in thumbnail refreshed after visual edit');
    assert.notEqual(updatedSrc, initialSrc);
    assert.equal(c.calls.some(x => x.path.startsWith('editor/imports/')), false, 'never saves generated built-in thumbnail to server');
    c.cleanup(page);
  } finally {
    Renderer.prototype.render = origRender;
  }
});

await test('import_multi_piece_select_and_cancel', async () => {
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  const glbFile = new File([FOUR_PART_BYTES], 'lamp_pack.glb', { type: 'model/gltf-binary' });
  const right = c.host.querySelector('.library-properties');
  await fire(right, 'drop', { dataTransfer: { files: [glbFile], types: ['Files'] } });
  for (let i = 0; i < 40 && !c.host.querySelector('[data-piece-grid]'); i++) { tick(); await pause(10); }
  assert.equal(c.host.querySelectorAll('[data-piece-row]').length, 4);

  // Keep 2 of 4 pieces with custom names and kind.
  c.host.querySelector('[data-piece-name="0"]').value = 'Lamp Alpha';
  c.host.querySelector('[data-piece-kind="0"]').value = 'lamp';
  c.host.querySelector('[data-piece-name="1"]').value = 'Lamp Beta';
  c.host.querySelector('[data-piece-kind="1"]').value = 'lamp';
  c.host.querySelector('[data-piece-check="2"]').checked = false;
  c.host.querySelector('[data-piece-check="3"]').checked = false;
  await click(c.host.querySelector('[data-action="import-selected"]'));

  for (let i = 0; i < 120; i++) {
    tick();
    const added = [...c.models.values()].filter(m => m.name === 'Lamp Alpha' || m.name === 'Lamp Beta');
    if (added.length === 2 && added.every(m => (m.lods?.length || 0) >= 2)) break;
    await pause(15);
  }
  const added = [...c.models.values()].filter(m => m.name === 'Lamp Alpha' || m.name === 'Lamp Beta');
  assert.equal(added.length, 2, 'two kept pieces imported');
  assert.ok(added.every(m => m.kind === 'lamp'), 'edited kind persisted');
  assert.ok(added.every(m => (m.lods?.length || 0) === 2), 'each imported piece built its LODs');
  assert.equal(c.models.has(IMPORTED_ID), false, 'original multi-piece upload deleted after split');

  // Cancel deletes original upload and adds nothing.
  const countBeforeCancel = c.models.size;
  await fire(right, 'drop', { dataTransfer: { files: [glbFile], types: ['Files'] } });
  for (let i = 0; i < 40 && !c.host.querySelector('[data-piece-grid]'); i++) { tick(); await pause(10); }
  await click(c.host.querySelector('[data-action="cancel"]'));
  await pause(40);
  assert.equal(c.models.size, countBeforeCancel, 'Cancel deletes the temporary upload');
  c.cleanup(page);
});

await test('import_multi_piece_partial_failure_builds_accepted_and_reports_status', async () => {
  let nonDerivedUploads = 0;
  const c = createHarness({
    initialSearch: '?model=' + MODEL_ID,
    hooks: {
      async finishUpload(meta) {
        if (!meta.asset_id) {
          nonDerivedUploads++;
          // Upload 1 is the pack, upload 2 is piece 1, upload 3 is piece 2 -> fail piece 2.
          if (nonDerivedUploads === 3) {
            throw Object.assign(new Error('Upload quota reached'), { status: 500 });
          }
        }
        return undefined;
      },
    },
  });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);
  const glbFile = new File([FOUR_PART_BYTES], 'lamp_pack.glb', { type: 'model/gltf-binary' });
  const right = c.host.querySelector('.library-properties');
  await fire(right, 'drop', { dataTransfer: { files: [glbFile], types: ['Files'] } });
  for (let i = 0; i < 40 && !c.host.querySelector('[data-piece-grid]'); i++) { tick(); await pause(10); }
  assert.equal(c.host.querySelectorAll('[data-piece-row]').length, 4);

  c.host.querySelector('[data-piece-name="0"]').value = 'Lamp One';
  c.host.querySelector('[data-piece-name="1"]').value = 'Lamp Two';
  c.host.querySelector('[data-piece-name="2"]').value = 'Lamp Three';
  c.host.querySelector('[data-piece-check="3"]').checked = false;
  await click(c.host.querySelector('[data-action="import-selected"]'));

  for (let i = 0; i < 120; i++) {
    tick();
    const one = [...c.models.values()].find(m => m.name === 'Lamp One');
    if (one && one.parts_version === 1 && (one.lods?.length || 0) >= 2) break;
    await pause(15);
  }
  const one = [...c.models.values()].find(m => m.name === 'Lamp One');
  assert.ok(one, 'accepted piece 1 remains in catalogue');
  assert.equal(one.parts_version, 1, 'accepted piece 1 still gets its parts stamped');
  assert.equal(one.lods.length, 2, 'accepted piece 1 still gets its LODs built');
  assert.equal([...c.models.values()].some(m => m.name === 'Lamp Two' || m.name === 'Lamp Three'), false, 'later pieces not added');
  assert.equal(c.models.has(IMPORTED_ID), false, 'temporary pack upload deleted');
  const statusText = c.host.querySelector('[role="status"]').textContent;
  assert.match(statusText, /1 of 3 pieces added/, 'status reports partial success count');
  assert.match(statusText, /Lamp Two/, 'status names failed piece');
  assert.match(statusText, /Upload quota reached/, 'status includes failure reason');
  c.cleanup(page);
});

await test('split_existing_model_keeps_original_and_hides_on_builtin', async () => {
  const c = createHarness({ initialSearch: '?model=' + BUILTIN_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);
  assert.equal(c.host.querySelector('[data-action="split-pieces"]'), null, 'built-in never renders Split into pieces');

  await click(c.host.querySelector(`[data-model="${MODEL_ID}"]`));
  for (let i = 0; i < 40 && !shown(c.host.querySelector('[data-action="split-pieces"]')); i++) {
    tick();
    await pause(15);
  }
  const splitBtn = c.host.querySelector('[data-action="split-pieces"]');
  assert.ok(shown(splitBtn), 'Split into pieces appears on imported multi-piece model');

  const splitPromise = click(splitBtn);
  for (let i = 0; i < 40 && !c.host.querySelector('[data-piece-grid]'); i++) { tick(); await pause(10); }
  assert.equal(c.host.querySelectorAll('[data-piece-row]').length, 4);
  assert.equal(c.host.querySelector('[data-action="keep-whole"]'), null, 'Split omits Keep as one model');
  c.host.querySelector('[data-piece-name="0"]').value = 'Split Part A';
  c.host.querySelector('[data-piece-check="1"]').checked = false;
  c.host.querySelector('[data-piece-check="2"]').checked = false;
  c.host.querySelector('[data-piece-check="3"]').checked = false;
  await click(c.host.querySelector('[data-action="import-selected"]'));
  await splitPromise;
  for (let i = 0; i < 80 && ![...c.models.values()].some(m => m.name === 'Split Part A'); i++) {
    tick();
    await pause(15);
  }
  assert.ok(c.models.has(MODEL_ID), 'original model stays after Split into pieces');
  assert.ok([...c.models.values()].some(m => m.name === 'Split Part A'), 'split piece added beside original');
  c.cleanup(page);
});

await test('imported_multi_mesh_piece_shows_split_into_pieces', async () => {
  const packRoot = new THREE.Group();
  const lamp = new THREE.Group();
  lamp.name = 'TableLamp';
  const base = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.2, 0.4, 8), new THREE.MeshStandardMaterial({ name: 'Brass' }));
  base.name = 'Base';
  const shade = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.35, 0.3, 8), new THREE.MeshStandardMaterial({ name: 'Linen' }));
  shade.name = 'Shade';
  shade.position.y = 0.4;
  lamp.add(base, shade);
  const stool = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.45, 0.4), new THREE.MeshStandardMaterial({ name: 'Oak' }));
  stool.name = 'Stool';
  stool.position.x = 1;
  packRoot.add(lamp, stool);
  const packBytes = await new GLTFExporter().parseAsync(packRoot, { binary: true });

  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);

  const right = c.host.querySelector('.library-properties');
  await fire(right, 'drop', { dataTransfer: { files: [new File([packBytes], 'room_pack.glb', { type: 'model/gltf-binary' })], types: ['Files'] } });
  for (let i = 0; i < 40 && !c.host.querySelector('[data-piece-grid]'); i++) { tick(); await pause(10); }
  assert.equal(c.host.querySelectorAll('[data-piece-row]').length, 2, 'pack has two top-level pieces (TableLamp and Stool)');
  await click(c.host.querySelector('[data-action="import-selected"]'));

  for (let i = 0; i < 120; i++) {
    tick();
    const lampRec = [...c.models.values()].find(m => m.name === 'TableLamp');
    const stoolRec = [...c.models.values()].find(m => m.name === 'Stool');
    if (lampRec && stoolRec && c.host.querySelector(`[data-model="${lampRec.id}"]`)?.getAttribute('aria-pressed') === 'true') break;
    await pause(15);
  }
  await pause(40);
  const lampRec = [...c.models.values()].find(m => m.name === 'TableLamp');
  const stoolRec = [...c.models.values()].find(m => m.name === 'Stool');
  assert.ok(lampRec && stoolRec, 'both pieces imported');
  assert.equal(shown(c.host.querySelector('[data-action="split-pieces"]')), true, 'Split into pieces shows for imported two-mesh lamp group');

  await click(c.host.querySelector(`[data-model="${stoolRec.id}"]`));
  await pause(40);
  assert.equal(shown(c.host.querySelector('[data-action="split-pieces"]')), false, 'Split into pieces stays hidden for single-mesh stool');
  c.cleanup(page);
});

await test('part_glows_when_on_toggle', async () => {
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(30);

  const glassRow = c.host.querySelector('[data-model-part="Glass"]');
  const woodRow = c.host.querySelector('[data-model-part="Wood"]');
  const glassBox = glassRow.querySelector('[data-part-glow]');
  const woodBox = woodRow.querySelector('[data-part-glow]');
  assert.ok(glassBox && woodBox, 'each part row has a Glows when on checkbox');
  assert.equal(glassBox.type, 'checkbox');
  assert.match(glassBox.closest('label').textContent, /Glows when on/);
  assert.equal(glassBox.checked, false);

  const revBefore = c.models.get(MODEL_ID).revision;
  c.calls.length = 0;
  await edit(glassBox, 'change', { checked: true });
  await pause(40);
  const firstPatch = c.calls.find(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH');
  assert.deepEqual(firstPatch.body, { revision: revBefore, glow: ['Glass'] });
  assert.equal(glassBox.checked, true, 'checkbox stays checked after response');

  // Ticking an earlier part keeps record.parts order (Wood before Glass).
  const revAfterGlass = c.models.get(MODEL_ID).revision;
  c.calls.length = 0;
  await edit(woodBox, 'change', { checked: true });
  await pause(40);
  const secondPatch = c.calls.find(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH');
  assert.deepEqual(secondPatch.body, { revision: revAfterGlass, glow: ['Wood', 'Glass'] });
  assert.equal(woodBox.checked, true);
  assert.equal(glassBox.checked, true);

  // Unticking both sends glow: [] on the last untick.
  await edit(woodBox, 'change', { checked: false });
  await pause(40);
  const revBeforeEmpty = c.models.get(MODEL_ID).revision;
  c.calls.length = 0;
  await edit(glassBox, 'change', { checked: false });
  await pause(40);
  const clearPatch = c.calls.find(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH');
  assert.deepEqual(clearPatch.body, { revision: revBeforeEmpty, glow: [] });
  assert.equal(glassBox.checked, false);

  // Built-in model also supports Glows when on.
  await click(c.host.querySelector(`[data-model="${BUILTIN_ID}"]`));
  await pause(40);
  const builtinGlass = c.host.querySelector('[data-model-part="Glass"] [data-part-glow]');
  assert.ok(builtinGlass, 'built-in part row also has Glows when on');
  const builtinRev = c.models.get(BUILTIN_ID).revision;
  c.calls.length = 0;
  await edit(builtinGlass, 'change', { checked: true });
  await pause(40);
  const builtinPatch = c.calls.find(x => x.path === `models/${BUILTIN_ID}` && x.method === 'PATCH');
  assert.deepEqual(builtinPatch.body, { revision: builtinRev, glow: ['Glass'] });
  assert.equal(builtinGlass.checked, true);
  c.cleanup(page);
});

await test('anchors_place_light_in_model_frame_and_ignore_drag', async () => {
  // Record with height 2x (size[1]=0.4 -> height_m=0.8) and turn 90.
  const fixedModel = makeModel(MODEL_ID, {
    size: [1.9, 0.4, 0.4],
    fix: { height_m: 0.8, turn: 90 },
    anchors: [],
  });
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [fixedModel] });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);

  const preview = page.modelsView.preview;
  const canvas = c.host.querySelector('.library-preview canvas');
  const hitCopyPoint = new THREE.Vector3(0.4, 0.6, -0.2);
  let nextHit = null;
  preview.hitAt = () => nextHit;

  // Enter light placing state.
  await click(c.host.querySelector('[data-action="add-light-anchor"]'));
  assert.equal(shown(c.host.querySelector('[data-anchor-placing]')), true, 'placing banner shown');
  assert.match(textOf(c.host.querySelector('[data-anchor-placing]')), /Click the model to place the light point/);

  // A drag (pointer moved 20 px) does NOT place.
  c.calls.length = 0;
  nextHit = { point: hitCopyPoint.clone(), normal: new THREE.Vector3(0, 0, 1) };
  await fire(canvas, 'pointerdown', { pointerId: 1, button: 0, clientX: 100, clientY: 100 });
  await fire(canvas, 'pointermove', { pointerId: 1, button: 0, clientX: 120, clientY: 100 });
  await fire(canvas, 'pointerup', { pointerId: 1, button: 0, clientX: 120, clientY: 100 });
  await fire(canvas, 'click', { clientX: 120, clientY: 100 });
  await pause(30);
  assert.equal(c.calls.filter(x => x.method === 'PATCH').length, 0, '20 px drag must not place anchor');
  assert.equal(shown(c.host.querySelector('[data-anchor-placing]')), true, 'still in placing state after drag');

  // A click that misses the model does nothing and stays in placing state.
  nextHit = null;
  await fire(canvas, 'pointerdown', { pointerId: 2, button: 0, clientX: 100, clientY: 100 });
  await fire(canvas, 'pointerup', { pointerId: 2, button: 0, clientX: 101, clientY: 100 });
  await pause(30);
  assert.equal(c.calls.filter(x => x.method === 'PATCH').length, 0, 'miss must not place anchor');
  assert.equal(shown(c.host.querySelector('[data-anchor-placing]')), true, 'miss stays in placing state');

  // A real click on the model places the light in the model frame (un-turned -90 deg, un-scaled 1/2).
  const revBefore = c.models.get(MODEL_ID).revision;
  nextHit = { point: hitCopyPoint.clone(), normal: new THREE.Vector3(0, 0, 1) };
  await fire(canvas, 'pointerdown', { pointerId: 3, button: 0, clientX: 200, clientY: 200 });
  await fire(canvas, 'pointerup', { pointerId: 3, button: 0, clientX: 202, clientY: 201 });
  await pause(40);

  const patch = c.calls.find(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH');
  assert.ok(patch, 'click sent PATCH');
  assert.equal(patch.body.revision, revBefore, 'revision sent');
  assert.equal(patch.body.anchors.length, 1, 'one light anchor saved');
  const placed = patch.body.anchors[0];
  assert.equal(placed.kind, 'light');
  const expectedAt = modelPoint(fixedModel, hitCopyPoint);
  for (let i = 0; i < 3; i++) {
    assert.ok(Math.abs(placed.at[i] - expectedAt[i]) < 1e-6, `axis ${i}: ${placed.at[i]} != ${expectedAt[i]}`);
  }
  assert.ok(Math.abs(placed.at[1] - 0.3) < 1e-6, 'height 2x un-scaled to model frame y=0.3');
  assert.deepEqual(placed.dir.map(v => Math.round(v * 1e6) / 1e6), [0, -1, 0], 'light defaults to dir down');
  assert.equal(shown(c.host.querySelector('[data-anchor-placing]')), false, 'placing state exited after placement');

  // Esc cancels placing state.
  await click(c.host.querySelector('[data-action="add-light-anchor"]'));
  assert.equal(shown(c.host.querySelector('[data-anchor-placing]')), true);
  await fire(document, 'keydown', { key: 'Escape' });
  assert.equal(shown(c.host.querySelector('[data-anchor-placing]')), false, 'Escape exits placing state');
  c.cleanup(page);
});

await test('anchors_add_mount_replaces_existing_and_snaps_normal', async () => {
  const existingMount = { id: 'mount', kind: 'mount', name: 'Mount', at: [0, 0, 0], dir: [0, -1, 0] };
  const rec = makeModel(MODEL_ID, { anchors: [existingMount] });
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [rec] });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);

  const addMountBtn = c.host.querySelector('[data-action="add-mount-anchor"]');
  assert.match(addMountBtn.title, /replace/i, 'button title says adding a mount replaces existing');

  const preview = page.modelsView.preview;
  const canvas = c.host.querySelector('.library-preview canvas');
  // Normal 10 deg off Back [0, 0, -1] -> snaps to exact [0, 0, -1].
  const nearBack = new THREE.Vector3(Math.sin(10 * Math.PI / 180), 0, -Math.cos(10 * Math.PI / 180));
  preview.hitAt = () => ({ point: new THREE.Vector3(0, 0.2, -0.1), normal: nearBack });

  c.calls.length = 0;
  await click(addMountBtn);
  await fire(canvas, 'pointerdown', { pointerId: 1, button: 0, clientX: 150, clientY: 150 });
  await fire(canvas, 'pointerup', { pointerId: 1, button: 0, clientX: 150, clientY: 150 });
  await pause(40);

  const patch = c.calls.find(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH');
  assert.ok(patch, 'mount placement sent PATCH');
  const mounts = patch.body.anchors.filter(a => a.kind === 'mount');
  assert.equal(mounts.length, 1, 'exactly one mount after replacing');
  assert.ok(Math.abs(mounts[0].at[2] - (-0.1)) < 1e-6);
  assert.deepEqual(mounts[0].dir.map(v => Math.round(v * 1e6) / 1e6), [0, 0, -1], 'normal within 20 deg snapped to Back');
  c.cleanup(page);
});

await test('anchors_edit_inches_spot_share_and_delete', async () => {
  const initial = [
    { id: 'light-1', kind: 'light', name: 'Main bulb', at: [0, 0.254, 0], dir: [0, -1, 0], share: 1 },
    { id: 'mount', kind: 'mount', name: 'Mount', at: [0, 0, 0], dir: [0, -1, 0] },
  ];
  const rec = makeModel(MODEL_ID, { anchors: initial });
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [rec] });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);

  const lightRow = c.host.querySelector('[data-anchor-row="light-1"]');
  assert.ok(lightRow, 'light row rendered');
  const xInput = lightRow.querySelector('[data-anchor-axis="0"]');
  const yInput = lightRow.querySelector('[data-anchor-axis="1"]');
  assert.equal(xInput.value, '0.0', 'x shown in inches with one decimal');
  assert.equal(yInput.value, '10.0', '0.254 m shown as 10.0 in');

  // Selecting row highlights its marker (selectedId) and keeps row element intact across saves.
  await click(lightRow);
  assert.equal(lightRow.getAttribute('aria-selected'), 'true');
  const marker = page.modelsView.preview.anchorGroup.children.find(g => g.userData.anchorId === 'light-1');
  assert.equal(marker?.userData.selected, true, 'selecting row highlights its marker');

  // Edit X in inches: 12 in -> 0.3048 m.
  c.calls.length = 0;
  await edit(xInput, 'change', { value: '12' });
  await pause(40);
  const xPatch = c.calls.find(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH');
  assert.ok(xPatch, 'editing X sent PATCH');
  assert.ok(Math.abs(xPatch.body.anchors[0].at[0] - 0.3048) < 1e-6, '12 in saved as 0.3048 m');
  assert.equal(c.host.querySelector('[data-anchor-row="light-1"]'), lightRow, 'save syncs in place without rebuilding row');

  // Spot on sends cone_deg: 60; off removes cone_deg.
  const spotBox = lightRow.querySelector('[data-anchor-spot]');
  assert.equal(spotBox.checked, false);
  assert.equal(shown(lightRow.querySelector('[data-anchor-cone]')), false, 'cone input hidden while spot off');
  c.calls.length = 0;
  await edit(spotBox, 'change', { checked: true });
  await pause(40);
  const spotOnPatch = c.calls.find(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH');
  assert.equal(spotOnPatch.body.anchors[0].cone_deg, 60, 'Spot on sends cone_deg: 60');
  assert.equal(shown(lightRow.querySelector('[data-anchor-cone]')), true, 'cone input shown while spot on');

  c.calls.length = 0;
  await edit(spotBox, 'change', { checked: false });
  await pause(40);
  const spotOffPatch = c.calls.find(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH');
  assert.equal('cone_deg' in spotOffPatch.body.anchors[0], false, 'Spot off removes cone_deg');

  // Delete removes the row.
  c.calls.length = 0;
  await click(lightRow.querySelector('[data-action="delete-anchor"]'));
  await pause(40);
  const delPatch = c.calls.find(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH');
  assert.equal(delPatch.body.anchors.length, 1);
  assert.equal(delPatch.body.anchors[0].id, 'mount');
  assert.equal(c.host.querySelector('[data-anchor-row="light-1"]'), null, 'deleted row removed from DOM');
  c.cleanup(page);
});

await test('anchors_suggestion_shown_never_saved_until_clicked', async () => {
  const rec = makeModel(MODEL_ID, { anchors: [] });
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [rec] });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(50);

  const suggestBox = c.host.querySelector('[data-anchor-suggestion]');
  assert.equal(shown(suggestBox), true, 'suggestion block shown when model has no anchors');
  assert.match(textOf(suggestBox), /Suggested: one light point and a mount/);
  assert.equal(c.calls.filter(x => x.method === 'PATCH').length, 0, 'nothing saved before clicking Use suggestion');
  const dimmedMarkers = page.modelsView.preview.anchorGroup.children;
  assert.equal(dimmedMarkers.length, 2, 'suggested markers drawn');
  assert.equal(dimmedMarkers.every(g => g.userData.dimmed === true), true, 'suggested markers are dimmed');

  const expected = suggestAnchors(page.modelsView.preview.currentModel, c.models.get(MODEL_ID));
  await click(c.host.querySelector('[data-action="use-anchor-suggestion"]'));
  await pause(40);

  const patch = c.calls.find(x => x.path === `models/${MODEL_ID}` && x.method === 'PATCH');
  assert.ok(patch, 'Use suggestion sent PATCH');
  assert.deepEqual(patch.body.anchors, expected, 'saves exactly what suggestAnchors returns');
  assert.equal(shown(suggestBox), false, 'suggestion block hides once anchors exist');
  assert.equal(page.modelsView.preview.anchorGroup.children.every(g => g.userData.dimmed === false), true, 'saved markers are no longer dimmed');
  c.cleanup(page);
});

await test('anchors_inside_warning_toggles_with_glow', async () => {
  // Build a closed box GLB with part 'Shade' around (0, 0.2, 0).
  const boxScene = new THREE.Group();
  const shade = new THREE.Mesh(
    new THREE.BoxGeometry(0.4, 0.4, 0.4),
    new THREE.MeshStandardMaterial({ name: 'Shade' }),
  );
  shade.position.set(0, 0.2, 0);
  boxScene.add(shade);
  const boxBytes = await new GLTFExporter().parseAsync(boxScene, { binary: true });

  const boxModel = makeModel(MODEL_ID, {
    size: [0.4, 0.4, 0.4],
    parts: [{ key: 'Shade', name: 'Shade', triangles: 12, has_uv: true, opaque: true }],
    glow: [],
    anchors: [{ id: 'light-1', kind: 'light', name: 'Bulb', at: [0, 0.2, 0], dir: [0, -1, 0], share: 1 }],
  });
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [boxModel] });
  const origFetch = globalThis.fetch;
  globalThis.fetch = async (input) => {
    const url = typeof input === 'string' ? input : input.url;
    if (url.includes(MODEL_ID) && !url.includes('/api/house/models/')) {
      return new Response(boxBytes, { status: 200, headers: { 'Content-Length': String(boxBytes.byteLength) } });
    }
    return origFetch(input);
  };

  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(60);

  const warning = c.host.querySelector('[data-anchor-row="light-1"] [data-anchor-inside-warning]');
  assert.ok(warning, 'inside warning element exists');
  assert.equal(shown(warning), true, 'inside warning shows for light inside closed box part');
  assert.match(textOf(warning), /This light point is inside the model\. Light will be blocked unless the part around it glows\./);

  // Mark Shade as glowing -> warning hides.
  const glowBox = c.host.querySelector('[data-model-part="Shade"] [data-part-glow]');
  await edit(glowBox, 'change', { checked: true });
  await pause(40);
  assert.equal(shown(warning), false, 'inside warning hides when surrounding part glows');
  c.cleanup(page);
});

await test('preview_set_anchors_helpers_ignored_by_part_at_and_disposed', async () => {
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);
  tick();

  const preview = page.modelsView.preview;
  const pt = preview.partScreenPoint('Wood');
  assert.ok(pt, 'Wood part screen point resolved');
  const woodHit = preview.hitAt(pt.x, pt.y);
  assert.ok(woodHit && woodHit.point && woodHit.normal, 'hitAt returns point and world normal');
  assert.ok(Math.abs(woodHit.normal.length() - 1) < 1e-5, 'hitAt normal is unit length');

  // Place a spot light marker directly at the Wood hit point and a mount beside it.
  preview.setAnchors([
    { id: 'light-1', kind: 'light', name: 'Spot', at: woodHit.point.toArray(), dir: [0, -1, 0], cone_deg: 60, share: 1 },
    { id: 'mount', kind: 'mount', name: 'Mount', at: [0, 0, 0], dir: [0, 0, -1] },
  ], { frame: c.models.get(MODEL_ID), dimmed: false, selectedId: 'light-1' });

  const ag = preview.anchorGroup;
  assert.equal(ag.userData.helper, true, 'anchorGroup tagged helper');
  assert.equal(ag.children.length, 2, 'two marker groups added');
  const firstGeos = new Set(), firstMats = new Set(), disposedGeos = new Set(), disposedMats = new Set();
  ag.traverse(o => {
    assert.equal(o.userData.helper, true, 'every anchor object tagged helper');
    if (o.geometry && !firstGeos.has(o.geometry)) {
      firstGeos.add(o.geometry);
      o.geometry.addEventListener('dispose', () => disposedGeos.add(o.geometry));
    }
    if (o.material) {
      for (const m of [].concat(o.material)) {
        if (!firstMats.has(m)) {
          firstMats.add(m);
          assert.equal(m.depthTest, false, 'marker material has depthTest: false');
          m.addEventListener('dispose', () => disposedMats.add(m));
        }
      }
    }
  });
  assert.ok(firstGeos.size >= 4 && firstMats.size >= 4, 'marker geometries and materials tracked');

  // partAt and hitAt still pick the Wood mesh and ignore anchor markers.
  assert.equal(preview.partAt(pt.x, pt.y), 'Wood', 'partAt ignores anchor helper objects');
  const hitAfter = preview.hitAt(pt.x, pt.y);
  assert.ok(hitAfter && hitAfter.point.distanceTo(woodHit.point) < 1e-4, 'hitAt ignores anchor helper objects');

  // Redraw disposes every previous marker geometry and material.
  preview.setAnchors([
    { id: 'light-2', kind: 'light', name: 'Point', at: [0, 0.2, 0], dir: [0, 1, 0], share: 1 },
  ], { frame: c.models.get(MODEL_ID), dimmed: false, selectedId: null });
  assert.equal(disposedGeos.size, firstGeos.size, 'redraw disposes all old marker geometries');
  assert.equal(disposedMats.size, firstMats.size, 'redraw disposes all old marker materials');

  // Track second batch and confirm preview.dispose() disposes them too.
  const secondGeos = new Set(), secondMats = new Set(), disposed2G = new Set(), disposed2M = new Set();
  ag.traverse(o => {
    if (o.geometry && !secondGeos.has(o.geometry)) {
      secondGeos.add(o.geometry);
      o.geometry.addEventListener('dispose', () => disposed2G.add(o.geometry));
    }
    if (o.material) for (const m of [].concat(o.material)) if (!secondMats.has(m)) {
      secondMats.add(m);
      m.addEventListener('dispose', () => disposed2M.add(m));
    }
  });
  c.cleanup(page);
  assert.equal(disposed2G.size, secondGeos.size, 'preview dispose frees marker geometries');
  assert.equal(disposed2M.size, secondMats.size, 'preview dispose frees marker materials');
});

// Finding 1 regression: placing an anchor while a 90-degree turn save is still in flight
// converts the hit with the unturned frame actually displayed, not the pending turned record.
await test('anchors_place_uses_displayed_frame_during_delayed_turn', async () => {
  let releaseTurn;
  const turnGate = new Promise(r => { releaseTurn = r; });
  const unturned = makeModel(MODEL_ID, {
    size: [1.9, 0.4, 0.4],
    fix: { turn: 0 },
    anchors: [],
  });
  const c = createHarness({
    initialSearch: '?model=' + MODEL_ID,
    models: [unturned],
    hooks: {
      async patch(id, body) {
        if (id === MODEL_ID && body.fix?.turn === 90) await turnGate;
        return undefined;
      },
    },
  });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);
  tick();

  const preview = page.modelsView.preview;
  const canvas = c.host.querySelector('.library-preview canvas');
  const pt = preview.partScreenPoint('Wood');
  assert.ok(pt, 'Wood screen point resolved on unturned preview');
  const displayedHit = preview.hitAt(pt.x, pt.y);
  assert.ok(displayedHit && displayedHit.point, 'hitAt hits displayed unturned Wood mesh');
  const expectedAt = modelPoint(unturned, displayedHit.point);
  const wrongTurnedAt = modelPoint({ ...unturned, fix: { turn: 90 } }, displayedHit.point);
  assert.ok(
    Math.hypot(expectedAt[0] - wrongTurnedAt[0], expectedAt[2] - wrongTurnedAt[2]) > 0.3,
    'unturned and turned-90 conversions are clearly distinct',
  );

  // Start a delayed 90-degree turn save while preview still shows the unturned model.
  const turnClick = click(c.host.querySelector('[data-turn="90"]'));
  await pause(15);

  // Enter light placing mode and click the still-displayed unturned model.
  await click(c.host.querySelector('[data-action="add-light-anchor"]'));
  await fire(canvas, 'pointerdown', { pointerId: 1, button: 0, clientX: pt.x, clientY: pt.y });
  await fire(canvas, 'pointerup', { pointerId: 1, button: 0, clientX: pt.x, clientY: pt.y });
  await pause(15);

  releaseTurn();
  await turnClick;
  await pause(60);

  const saved = c.models.get(MODEL_ID);
  assert.equal(saved.fix.turn, 90, '90-degree turn saved');
  assert.equal(saved.anchors.length, 1, 'placed light saved');
  for (let i = 0; i < 3; i++) {
    assert.ok(
      Math.abs(saved.anchors[0].at[i] - expectedAt[i]) < 1e-5,
      `axis ${i}: saved ${saved.anchors[0].at[i]} != displayed-frame ${expectedAt[i]}`,
    );
  }
  c.cleanup(page);
});

// Finding 2 regression: while replacement model B is still loading (preview still shows A),
// placement is disabled and clicking A's visible surface sends no PATCH to B.
await test('anchors_block_placement_while_replacement_model_loads', async () => {
  const recA = makeModel(MODEL_ID, { name: 'Chair A', thumbnail: '.thumbnail.png', anchors: [] });
  const recB = makeModel(MODEL_B_ID, { name: 'Chair B', thumbnail: '.thumbnail.png', anchors: [] });
  const c = createHarness({ initialSearch: '?model=' + MODEL_ID, models: [recA, recB] });

  let releaseB, bLoadStarted = false;
  const bGate = new Promise(r => { releaseB = r; });
  const host = document.createElement('div');
  document.body.append(host);
  const view = mountModels(host, {
    api: c.api,
    initialModelId: MODEL_ID,
    materials: [...c.materials.values()].map(clone),
    loadModel: async (id, kit, onLate, opts) => {
      if (id === MODEL_B_ID && !opts?.source) {
        bLoadStarted = true;
        await bGate;
      }
      return lib.loadModel(id, kit, onLate, opts);
    },
  });
  await view.ready;
  await pause(40);
  tick();

  const canvas = host.querySelector('.library-preview canvas');
  const pt = view.preview.partScreenPoint('Wood');
  assert.ok(pt && view.preview.hitAt(pt.x, pt.y), 'A surface is visible and hittable');

  // Switch to B while holding B's 3D load.
  const selectB = click(host.querySelector(`[data-model="${MODEL_B_ID}"]`));
  for (let i = 0; i < 30 && !bLoadStarted; i++) await pause(10);
  assert.equal(bLoadStarted, true, 'model B load is held in flight');
  assert.equal(host.querySelector('[data-model-field="name"]').value, 'Chair B', 'B properties are active while B preview loads');

  c.calls.length = 0;
  const addLightBtn = host.querySelector('[data-action="add-light-anchor"]');
  const addMountBtn = host.querySelector('[data-action="add-mount-anchor"]');
  assert.equal(addLightBtn.disabled, true, 'Add light point disabled while B loads');
  assert.equal(addMountBtn.disabled, true, 'Add mount point disabled while B loads');

  // Even if click events fire while B is loading, clicking A's visible surface must not PATCH B.
  await click(addLightBtn);
  assert.match(host.querySelector('[role="status"]').textContent, /Wait for the model to load/);
  await fire(canvas, 'pointerdown', { pointerId: 1, button: 0, clientX: pt.x, clientY: pt.y });
  await fire(canvas, 'pointerup', { pointerId: 1, button: 0, clientX: pt.x, clientY: pt.y });
  await pause(40);

  assert.equal(
    c.calls.filter(x => x.path === `models/${MODEL_B_ID}` && x.method === 'PATCH').length,
    0,
    'no PATCH to B while B is loading',
  );
  assert.equal((c.models.get(MODEL_B_ID).anchors || []).length, 0, 'B still has no anchors');

  // Once B finishes loading, placement re-enables for B.
  releaseB();
  await selectB;
  await pause(40);
  assert.equal(addLightBtn.disabled, false, 'Add light point enabled once B loads');
  assert.equal(addMountBtn.disabled, false, 'Add mount point enabled once B loads');
  view.stop();
  host.remove();
  c.host.remove();
});

// Finding 3 regression: clicking Use suggestion on A while A's glow PATCH is held,
// then selecting turned-180 model B before releasing, never uses B's geometry for A.
await test('anchors_use_suggestion_bound_to_clicked_model', async () => {
  let releaseGlowA;
  const glowGate = new Promise(r => { releaseGlowA = r; });
  const recA = makeModel(MODEL_ID, { name: 'Lamp A', fix: { turn: 0 }, glow: [], anchors: [] });
  const recB = makeModel(MODEL_B_ID, { name: 'Lamp B', fix: { turn: 180 }, glow: [], anchors: [] });
  const c = createHarness({
    initialSearch: '?model=' + MODEL_ID,
    models: [recA, recB],
    hooks: {
      async patch(id, body) {
        if (id === MODEL_ID && 'glow' in body) await glowGate;
        return undefined;
      },
    },
  });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(50);

  const expectedA = suggestAnchors(page.modelsView.preview.currentModel, c.models.get(MODEL_ID));
  const expectedLightX = expectedA.find(a => a.kind === 'light').at[0];

  // Delay a glow save on A, click A's Use suggestion, then select B (turned 180) before releasing.
  const glowClick = edit(c.host.querySelector('[data-model-part="Glass"] [data-part-glow]'), 'change', { checked: true });
  await pause(15);
  const suggestClick = click(c.host.querySelector('[data-action="use-anchor-suggestion"]'));
  await pause(15);
  await click(c.host.querySelector(`[data-model="${MODEL_B_ID}"]`));
  await pause(50);

  releaseGlowA();
  await Promise.all([glowClick, suggestClick]);
  await pause(60);

  assert.equal((c.models.get(MODEL_B_ID).anchors || []).length, 0, 'B receives no anchors');
  const savedA = c.models.get(MODEL_ID).anchors || [];
  if (savedA.length > 0) {
    const lightA = savedA.find(a => a.kind === 'light');
    assert.ok(lightA, 'A has light anchor');
    assert.ok(
      Math.abs(lightA.at[0] - expectedLightX) < 1e-5,
      `A saved light x=${lightA.at[0]} must match A's own ${expectedLightX}, never B's turned geometry`,
    );
  }
  c.cleanup(page);
});

// Finding 4 regression: Spot on with a held PATCH response, then Spot off,
// captures spotInput.checked in the handler so the final saved light has no cone_deg.
await test('anchors_spot_toggle_captures_value_during_held_patch', async () => {
  let releaseFirst, patchNum = 0;
  const firstGate = new Promise(r => { releaseFirst = r; });
  const initial = [
    { id: 'light-1', kind: 'light', name: 'Main bulb', at: [0, 0.254, 0], dir: [0, -1, 0], share: 1 },
  ];
  const rec = makeModel(MODEL_ID, { anchors: initial });
  const c = createHarness({
    initialSearch: '?model=' + MODEL_ID,
    models: [rec],
    hooks: {
      async patch(id, body) {
        if (id === MODEL_ID && 'anchors' in body && ++patchNum === 1) await firstGate;
        return undefined;
      },
    },
  });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);

  const spotBox = c.host.querySelector('[data-anchor-row="light-1"] [data-anchor-spot]');
  assert.equal(spotBox.checked, false, 'Spot starts off');

  // Toggle Spot on (PATCH held), then immediately toggle Spot off before the first reply arrives.
  const onClick = edit(spotBox, 'change', { checked: true });
  await pause(15);
  const offClick = edit(spotBox, 'change', { checked: false });
  await pause(15);

  releaseFirst();
  await Promise.all([onClick, offClick]);
  await pause(60);

  const savedLight = c.models.get(MODEL_ID).anchors.find(a => a.id === 'light-1');
  assert.ok(savedLight, 'light anchor still present');
  assert.equal('cone_deg' in savedLight, false, 'final saved light must have no cone_deg after Spot on -> off');
  assert.equal(spotBox.checked, false, 'Spot checkbox ends unchecked');
  c.cleanup(page);
});

// Finding 4 (preset capture): clicking a direction preset while a 90-degree turn save is held
// converts with the displayed unturned frame, not the pending turned record.
await test('anchors_direction_preset_captures_displayed_frame_during_delayed_turn', async () => {
  let releaseTurn;
  const turnGate = new Promise(r => { releaseTurn = r; });
  const initial = [
    { id: 'light-1', kind: 'light', name: 'Main bulb', at: [0, 0.254, 0], dir: [0, -1, 0], share: 1 },
  ];
  const rec = makeModel(MODEL_ID, { fix: { turn: 0 }, anchors: initial });
  const c = createHarness({
    initialSearch: '?model=' + MODEL_ID,
    models: [rec],
    hooks: {
      async patch(id, body) {
        if (id === MODEL_ID && body.fix?.turn === 90) await turnGate;
        return undefined;
      },
    },
  });
  const page = mountLibraryPage(c.host, { api: c.api });
  await page.ready;
  await pause(40);

  // Start delayed 90-degree turn save, then click Out ([0, 0, 1] in displayed unturned copy frame).
  const turnClick = click(c.host.querySelector('[data-turn="90"]'));
  await pause(15);
  const outClick = click(c.host.querySelector('[data-anchor-row="light-1"] [data-anchor-dir="out"]'));
  await pause(15);

  releaseTurn();
  await Promise.all([turnClick, outClick]);
  await pause(60);

  const savedLight = c.models.get(MODEL_ID).anchors.find(a => a.id === 'light-1');
  assert.deepEqual(
    savedLight.dir.map(v => Math.round(v * 1e6) / 1e6),
    [0, 0, 1],
    'Out preset captured displayed unturned frame direction [0, 0, 1]',
  );
  c.cleanup(page);
});

await test('anchor_rotation_fields_and_six_quick_buttons',async()=>{
 const rec=makeModel(MODEL_ID,{fix:{turn:0},anchors:[{id:'light-1',kind:'light',at:[0,.3,0],dir:[0,-1,0]}]});
 const c=createHarness({initialSearch:'?model='+MODEL_ID,models:[rec]}),page=mountLibraryPage(c.host,{api:c.api});
 await page.ready;await pause(40);
 const row=c.host.querySelector('[data-anchor-row="light-1"]');await click(row);
 for(const [key,dir] of [['down',[0,-1,0]],['up',[0,1,0]],['out',[0,0,1]],['back',[0,0,-1]],['left',[-1,0,0]],['right',[1,0,0]]]){
  await click(row.querySelector(`[data-anchor-dir="${key}"]`));await pause(40);
  const anchor=c.models.get(MODEL_ID).anchors[0];assert.ok(anchor.rotation_deg);anchor.dir.forEach((v,i)=>assert.ok(Math.abs(v-dir[i])<1e-6));
 }
 await edit(row.querySelector('[data-anchor-rotation="2"]'),'change',{value:'541'});await pause(40);
 assert.equal(c.models.get(MODEL_ID).anchors[0].rotation_deg[2],-179);
 assert.ok(page.modelsView.preview.gizmoView.scene.getObjectByName('editor-gizmo3d'),'selected anchor mounts shared gizmo');
 c.cleanup(page);
});
await test('unrelated_anchor_edit_prunes_a_removed_area_glow_part',async()=>{
 const anchors=[{id:'screen',kind:'light',name:'Screen',shape:'area',size:[1,1],at:[0,.5,0],dir:[0,-1,0],glow_part:'Removed'},
  {id:'mount',kind:'mount',name:'Mount',at:[0,0,0],dir:[0,-1,0]}];
 const c=createHarness({initialSearch:'?model='+MODEL_ID,models:[makeModel(MODEL_ID,{anchors})]}),page=mountLibraryPage(c.host,{api:c.api});
 try{await page.ready;await pause(40);
  const row=c.host.querySelector('[data-anchor-row="mount"]');await click(row);
  const name=row.querySelector('[data-anchor-field="name"]');assert.ok(name);
  await edit(name,'change',{value:'New mount name'});await pause(60);
  const saved=c.models.get(MODEL_ID).anchors;
  assert.ok(!('glow_part' in saved[0]));assert.equal(saved[1].name,'New mount name');
 }finally{c.cleanup(page);}
});
await test('area_line_anchor_controls_preview_and_glow_part_pick',async()=>{
 const rec=makeModel(MODEL_ID,{fix:{turn:0},anchors:[{id:'light-1',kind:'light',at:[0,.3,0],dir:[0,-1,0]}]});
 const c=createHarness({initialSearch:'?model='+MODEL_ID,models:[rec]}),page=mountLibraryPage(c.host,{api:c.api});
 try{await page.ready;await pause(40);const row=c.host.querySelector('[data-anchor-row="light-1"]');await click(row);
 const shape=row.querySelector('[aria-label="Light shape"]');assert.deepEqual(shape.children.map(o=>o.value),['point','spot','area','line']);
 await edit(shape,'change',{value:'area'});await pause(40);
 await edit(row.querySelector('[aria-label="Width in inches"]'),'change',{value:'48'});await pause(40);
 let a=c.models.get(MODEL_ID).anchors[0];assert.ok(Math.abs(a.size[0]-1.2192)<1e-6);
 const glow=row.querySelector('[aria-label="Glow part"]');assert.ok(glow.children.some(o=>o.value==='Wood'));
 await edit(glow,'change',{value:'Wood'});await pause(40);assert.equal(c.models.get(MODEL_ID).anchors[0].glow_part,'Wood');
 await edit(glow,'change',{value:'Glass'});await pause(40);assert.equal(c.models.get(MODEL_ID).anchors[0].glow_part,'Glass');
 const preview=page.modelsView.preview;const point=preview.partScreenPoint('Wood');assert.ok(point);assert.equal(preview.hitAt(point.x,point.y)?.partKey,'Wood');
 await click(row.querySelector('[data-action="pick-anchor-glow"]'));
 await fire(c.host.querySelector('.library-preview canvas'),'pointerdown',{clientX:point.x,clientY:point.y,pointerId:7,button:0});
 await fire(c.host.querySelector('.library-preview canvas'),'pointerup',{clientX:point.x,clientY:point.y,pointerId:7,button:0});await pause(60);
 assert.equal(c.models.get(MODEL_ID).anchors[0].glow_part,'Wood');
 await edit(glow,'change',{value:''});await pause(40);assert.ok(!('glow_part' in c.models.get(MODEL_ID).anchors[0]));
 assert.ok(preview.anchorGroup.children[0].children.some(o=>o.isLine),'area rectangle preview');
 await edit(shape,'change',{value:'line'});await pause(40);
 await edit(row.querySelector('[aria-label="End X in inches"]'),'change',{value:'24'});await pause(40);
 a=c.models.get(MODEL_ID).anchors[0];assert.equal(a.to[0],.6096);assert.ok(!a.size);assert.ok(!a.glow_part);
 assert.ok(preview.anchorGroup.children[0].children.some(o=>o.isLine),'line preview');
 }finally{c.cleanup(page);}
});

await test('reducer_controls_save_three_rows_and_undo_one_edit', async () => {
  const c = createHarness();
  const page = mountLibraryPage(c.host,{api:c.api});
  const control = (field,level=1) => c.host.querySelector(`[data-lod-${field}="${level}"]`);
  try {
    await page.ready;
    assert.equal(control('doubled').disabled,true);
    assert.equal(control('doubled').checked,false);
    control('drift').focus();
    await edit(control('drift'),'change',{value:'10.1'});
    assert.equal(control('drift').value,'1');
    assert.match(c.alerts.pop(),/0.1 to 10/);
    await Promise.all([edit(control('percent'),'change',{value:'30'}),edit(control('method'),'change',{value:'merge'})]);
    await pause(60);
    assert.deepEqual(c.models.get(MODEL_ID).lod_percent,[100,30,5]);
    assert.equal(control('doubled').disabled,false);
    await edit(control('drift'),'change',{value:'1.7'});
    control('doubled').checked=true;
    await fire(control('doubled'),'change');
    await pause(60);
    const patches=c.calls.filter(call=>call.method==='PATCH'&&call.body.lod_reduce);
    const careful={method:'careful',drift:1,doubled:false};
    assert.equal(patches.length,3);
    assert.deepEqual(patches[2].body.lod_reduce,[careful,{method:'merge',drift:1.7,doubled:true},careful]);
    await click(c.host.querySelector('[data-action="undo"]'));await pause(30);
    assert.deepEqual(c.models.get(MODEL_ID).lod_reduce[1],{method:'merge',drift:1.7,doubled:false});
    await page.modelsView.select(BUILTIN_ID);
    assert.equal(c.host.querySelector('[data-model-levels]'),null);
    assert.equal(c.host.querySelector('[data-action="compare"]').hidden,true);
  } finally {c.cleanup(page);}
});

await test('level_results_and_generated_full', async () => {
  const {levelResult}=await import(file('static/twin/library_page/detail_levels.js'));
  const result=(method,drift,extra={})=>levelResult({triangles:120,percent:20,...extra},500,{method,drift});
  assert.match(result('careful',1),/goal 100.*try Merge first or Crude/);
  assert.match(result('merge',1),/try Crude, or allow more drift/);
  assert.match(result('crude',1),/over goal, try Merge first or allow more drift$/);
  assert.match(result('crude',10),/over goal, try Merge first$/);
  assert.doesNotMatch(result('crude',10,{triangles:110}),/over goal/);
  assert.doesNotMatch(result('crude',10,{percent:100,goal:1}),/over goal/);
  assert.match(result('careful',1,{goal:95}),/goal 95/);
  assert.match(result('merge',1,{building:true}),/Making this level/);
  const reduce={method:'merge',drift:1,doubled:false}, model=makeModel(MODEL_ID);
  model.lod_reduce=[reduce,null,null];
  model.lods.push({name:'lod0.glb',triangles:741,bytes:2048,percent:100,reduce,revision:1});
  model.files['lod0.glb']=true;
  const c=createHarness({models:[model]}), page=mountLibraryPage(c.host,{api:c.api});
  try {
    await page.ready;
    assert.match(c.host.querySelector('[data-model-level="0"]').textContent,/741 tris/);
    assert.equal(page.modelsView.preview.currentModel.userData.modelMaterialKey[1],'lod0.glb');
  } finally {c.cleanup(page);}
});

await test('compare_draws_and_restores_one_renderer_and_camera', async () => {
  const {createPreview}=await import(file('static/twin/library_page/preview.js'));
  const {compareCaption}=await import(file('static/twin/library_page/model_comparison.js'));
  const canvas=document.createElement('canvas');canvas.clientWidth=700;canvas.clientHeight=400;
  const preview=createPreview(canvas);
  const {camera,controls,renderer3:renderer}=preview.gizmoView;
  const mesh=new THREE.Mesh(new THREE.BoxGeometry(2,2,2),new THREE.MeshStandardMaterial());
  mesh.userData.partKey='block';
  const source=mesh.clone();
  preview.setModel(mesh,{refit:true});
  const cameraState=()=>[...camera.position.toArray(),...controls.target.toArray(),camera.fov,camera.near,camera.far,controls.minDistance,controls.maxDistance];
  const initial=cameraState(), draws=[];
  renderer.render=(scene,view)=>{scene.updateMatrixWorld(true);draws.push([scene,view,renderer.viewport.toArray(),source.parent?.visible]);};
  const frame=()=>{draws.length=0;tick();return draws.length;};
  try {
    assert.equal(frame(),1);
    renderer.setViewport(1,2,3,4);renderer.setScissor(4,3,2,1);
    preview.setComparison(source);
    assert.equal(frame(),2);
    assert.equal(draws[0][0],draws[1][0]);
    assert.equal(draws[0][1],camera);assert.equal(draws[1][1],camera);
    assert.deepEqual(draws.map(draw=>draw[2]),[[0,0,350,400],[350,0,350,400]]);
    assert.deepEqual(renderer.viewport.toArray(),[1,2,3,4]);
    assert.deepEqual(renderer.scissor.toArray(),[4,3,2,1]);
    assert.equal(renderer.scissorTest,false);
    preview.setWireframe(true);
    assert.equal(source.parent.children.find(child=>child!==source).children.length,1,'original has a wire overlay');
    draws.length=0;
    preview.captureThumbnail();
    assert.equal(draws.find(draw=>draw[1]!==camera)[3],false,'thumbnail omits the original');
    const point=preview.partScreenPoint('block'), rect=canvas.getBoundingClientRect();
    assert.equal(preview.partAt(point.x,point.y),'block');
    assert.equal(preview.partAt(point.x-rect.width/2,point.y),null);
    for (const span of [.1,30]) {
      source.scale.setScalar(span/2);
      const radius=Math.sqrt(3)*span/2;
      for (const width of [400,700]) {
        canvas.clientWidth=width;preview.resize();
        for (const [level,k] of [4,8,24].entries()) {
          preview.setComparison(source,{distance:'use',level});
          const expected=2*Math.atan(Math.tan(19*Math.PI/180)*(width===400?200:400)/1080)*180/Math.PI;
          assert.ok(Math.abs(camera.position.distanceTo(controls.target)-k*radius)<1e-8);
          assert.ok(Math.abs(camera.fov-expected)<1e-8);
          assert.equal(controls.enableZoom,false);assert.equal(controls.minDistance,controls.maxDistance);
          assert.ok(camera.near<(k-1)*radius && camera.far>(k+1)*radius);
          if (span===30 && level===2) {
            assert.ok(camera.near>100,'Far uses a tighter depth range');
            const direction=camera.position.clone().sub(controls.target).normalize();
            const scene=preview.gizmoView.scene;
            for (const object of [scene.getObjectByName('6 ft scale figure'),scene.children.find(o=>o.geometry?.type==='PlaneGeometry')]) {
              const {min,max}=new THREE.Box3().setFromObject(object);
              const nearest=new THREE.Vector3(direction.x>=0?max.x:min.x,direction.y>=0?max.y:min.y,direction.z>=0?max.z:min.z);
              assert.ok(camera.position.clone().sub(nearest).dot(direction)>camera.near);
            }
          }
        }
      }
    }
    assert.match(compareCaption(0,1),/High and Medium.*26.2 ft/);
    assert.match(compareCaption(1,1),/26.2 to 78.7 ft; Medium/);
    assert.match(compareCaption(2,1),/78.7 ft; Low uses it at every distance/);
    preview.setComparison(null);
    assert.equal(frame(),1);
    assert.deepEqual(cameraState(),initial);
  } finally {preview.dispose();mesh.geometry.dispose();mesh.material.dispose();}
});

await test('compare_source_released_on_toggle_switch_stop_and_failure', async () => {
  const {mountModels}=await import(file('static/twin/library_page/models.js'));
  const c=createHarness();
  let pending,mode='ok',loads=0,releases=0;
  const loadModel=async(id,kit,late,options)=>{
    if (!options.source||!late) return lib.loadModel(id,kit,late,options);
    loads++;
    if(mode==='fail')return null;
    if(mode==='pending')await new Promise(resolve=>{pending=resolve;});
    const object=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),new THREE.MeshStandardMaterial());
    object.geometry.addEventListener('dispose',()=>releases++);
    return object;
  };
  const page=mountModels(c.host,{api:c.api,initialModelId:MODEL_ID,loadModel});
  const button=()=>c.host.querySelector('[data-action="compare"]');
  try {
    await page.ready;assert.equal(loads,0);
    await click(button());await pause(10);assert.equal(loads,1);
    await click(c.host.querySelector('[data-action="compare-in-use"]'));
    await click(c.host.querySelector('[data-model-level="1"]'));await pause(10);assert.equal(loads,1);
    await click(button());assert.equal(releases,1);
    mode='pending';const loading=click(button());await pause(10);
    await page.select(BUILTIN_ID);pending();await loading;await pause(10);
    assert.equal(releases,2);
    await page.select(MODEL_ID);
    mode='fail';await click(button());await pause(10);
    assert.match(c.alerts.at(-1),/original model could not be loaded/);
    assert.equal(button().getAttribute('aria-pressed'),'false');
    mode='ok';await click(button());await pause(10);page.stop();assert.equal(releases,3);
  } finally {c.cleanup(page);}
});

await test('stale build after a reducer edit cannot attach or report a conflict', async () => {
  const {mountModels}=await import(file('static/twin/library_page/models.js'));
  const c=createHarness();
  let releaseOld, oldSignal, resultingJob;
  const buildLevels=async(record,source,job)=>{
    const method=record.lod_reduce?.[1].method;
    if(method==='merge'){
      oldSignal=job.signal;
      await new Promise(resolve=>{releaseOld=resolve;});
      await job.levelReady(source,1,{...record,name:'Stale result'});
      throw Object.assign(new Error('Stale reducer'),{status:409,record});
    }
    if(method==='crude')resultingJob=record;
    return record;
  };
  const page=mountModels(c.host,{api:c.api,initialModelId:MODEL_ID,buildLevels});
  try {
    await page.ready;
    const mid=c.host.querySelector('[data-lod-method="1"]');
    await edit(mid,'change',{value:'merge'});
    for(let i=0;i<20&&!releaseOld;i++)await pause(10);
    assert.ok(releaseOld);
    assert.match(c.host.querySelector('[data-lod-result="1"]').textContent,/Making this level/);
    await edit(mid,'change',{value:'crude'});
    for(let i=0;i<20&&!oldSignal.aborted;i++)await pause(10);
    assert.equal(oldSignal.aborted,true);
    releaseOld();
    for(let i=0;i<20&&!resultingJob;i++)await pause(10);
    assert.equal(resultingJob.lod_reduce[1].method,'crude');
    assert.equal(c.alerts.length,0);
    assert.doesNotMatch(c.host.textContent,/Stale result/);
  } finally {c.cleanup(page);}
});
const compareControl = (host, name = 'compare') => host.querySelector(`[data-action="${name}"]`);
const midButton = host => host.querySelector('[data-model-level="1"]');
const waitFor = async (check, message) => {
  for (let i=0; i<100 && !check(); i++) await pause(10);
  assert.ok(check(),message);
};

for (const scenario of ['redo','undo','late upload','other tab','500']) await test(`resume cancelled build after ${scenario}`, async () => {
  const {mountModels}=await import(file('static/twin/library_page/models.js'));
  const jobs=[];
  let release, request, editRequests=0;
  const c=createHarness({models:[makeModel(MODEL_ID,{lods:[],files:{'original.glb':true},_lod_revisions:{'lod1.glb':1}})],hooks:{
    api(path,method,body,{models}) {
      if (scenario==='undo' && path.endsWith('/undo')) {
        const record=models.get(MODEL_ID);
        record.name='External edit'; record.revision++;
        throw Object.assign(new Error('External conflict'),{status:409,record:clone(record)});
      }
    },
    patch(id,body,record) {
      if (!body.lod_reduce) return;
      editRequests++;
      if (scenario==='500') throw Object.assign(new Error('Could not save'),{status:500});
      if (['late upload','other tab'].includes(scenario) && editRequests===1) {
        record._lod_revisions['lod1.glb']=2;
        record.lods.push({name:'lod1.glb',percent:25,triangles:264,revision:2});
        record.files['lod1.glb']=true; record.revision++;
        if (scenario==='other tab') record.name='External edit';
      }
    },
  }});
  const page=mountModels(c.host,{api:c.api,initialModelId:MODEL_ID,async buildLevels(record, source, job) {
    jobs.push({record,job});
    if (jobs.length===1) await new Promise(resolve=>{release=resolve;});
    return record;
  }});
  try {
    await page.ready; await waitFor(()=>release,'first build');
    if (['late upload','other tab'].includes(scenario)) {
      await click(compareControl(c.host,'turn-90'));
      await waitFor(()=>c.models.get(MODEL_ID).thumbnail,'thumbnail saved through the import route');
    }
    const method=c.host.querySelector('[data-lod-method="1"]');
    request=scenario==='undo'||scenario==='redo'
      ? click(compareControl(c.host,scenario)) : edit(method,'change',{value:'crude'});
    await waitFor(()=>jobs[0].job.signal.aborted,'write cancelled first build');
    await request;
    release();
    await waitFor(()=>jobs.length===2,'replacement build');
    if (scenario==='late upload') {
      assert.equal(editRequests,2);
      assert.equal(jobs[1].record.lod_reduce[1].method,'crude');
      assert.deepEqual(c.alerts,[]);
    } else if (scenario==='other tab') {
      assert.equal(editRequests,1);
      assert.equal(jobs[1].record.name,'External edit');
      assert.match(c.alerts.at(-1),/changed in another tab/);
    } else {
      assert.match(c.alerts.at(-1),scenario==='undo'?/External conflict/:scenario==='redo'?/No model redo/:/Could not save/);
      if (scenario==='undo') assert.equal(jobs[1].record.name,'External edit');
    }
  } finally { release?.(); c.cleanup(page); }
});

await test('Compare cannot open while the next model record is pending',async()=>{
  const {mountModels}=await import(file('static/twin/library_page/models.js'));
  let resolveRecord, originalLoads=0;
  const c=createHarness({models:[makeModel(MODEL_ID),makeModel(MODEL_B_ID,{name:'Second'})],hooks:{
    api(path,method) { if (method==='GET' && path===`models/${MODEL_B_ID}`) return new Promise(resolve=>{resolveRecord=resolve;}); },
  }});
  const page=mountModels(c.host,{api:c.api,initialModelId:MODEL_ID,loadModel(id,kit,late,options) {
    if (options.source && late) originalLoads++;
    return lib.loadModel(id,kit,late,options);
  }});
  try {
    await page.ready;
    const selection=page.select(MODEL_B_ID), button=compareControl(c.host);
    await click(button);
    resolveRecord(c.models.get(MODEL_B_ID)); await selection;
    assert.equal(originalLoads,0);
    assert.equal(button.getAttribute('aria-pressed'),'false');
    assert.equal(button.textContent,'Compare');
  } finally { c.cleanup(page); }
});

for (const next of ['opens', 'fails', 'both fail']) await test(`delete during a pending selection that ${next}`, async () => {
  const {mountModels} = await import(file('static/twin/library_page/models.js'));
  let finishDelete, replyToSelection;
  const c = createHarness({models: [
    makeModel(LEGACY_ID, {name: 'First'}),
    makeModel(MODEL_ID, {name: 'Shown'}),
    makeModel(MODEL_B_ID, {name: 'Requested'}),
  ], hooks: {
    async api(path, method) {
      if (method === 'DELETE' && path === `editor/imports/${MODEL_ID}`) {
        await new Promise(resolve => { finishDelete = resolve; });
      }
      if (method === 'GET' && path === `models/${MODEL_B_ID}`) {
        return new Promise((resolve, reject) => {
          replyToSelection = () => next === 'opens' ? resolve(c.models.get(MODEL_B_ID)) : reject(new Error('Requested model unavailable'));
        });
      }
      if (next === 'both fail' && method === 'GET' && path === `models/${LEGACY_ID}`) {
        throw new Error('Fallback model unavailable');
      }
    },
  }});
  const page = mountModels(c.host, {api: c.api, initialModelId: MODEL_ID});
  const tile = id => c.host.querySelector(`[data-model="${id}"]`);
  try {
    await page.ready;
    const deletion = click(c.host.querySelector('[data-action="delete"]'));
    await waitFor(() => finishDelete, 'delete is in flight');
    const selection = page.select(MODEL_B_ID);
    const settledSelection = next === 'opens' ? selection : assert.rejects(selection, /Requested model unavailable/);
    await waitFor(() => replyToSelection, 'selection is in flight');
    finishDelete();
    await waitFor(() => !tile(MODEL_ID), 'deleted model removed from grid');
    const startedFallbackEarly = c.calls.some(call => call.method === 'GET' && call.path === `models/${LEGACY_ID}`);
    replyToSelection();
    await settledSelection;
    await deletion;
    if (next === 'both fail') {
      assert.equal(tile(LEGACY_ID).getAttribute('aria-pressed'), 'false');
    } else {
      assert.equal(tile(next === 'opens' ? MODEL_B_ID : LEGACY_ID).getAttribute('aria-pressed'), 'true');
    }
    assert.equal(c.calls.filter(call => call.method === 'GET' && call.path === `models/${LEGACY_ID}`).length,
      next === 'opens' ? 0 : 1, 'fallback runs at most once, after a failed selection');
    assert.equal(startedFallbackEarly, false, 'fallback waits for the requested model to fail');
  } finally { c.cleanup(page); }
});

for (const pending of ['preview','turn edit','refused turn edit']) await test(`failed selection during ${pending} restores the first model`,async()=>{
  const {mountModels}=await import(file('static/twin/library_page/models.js'));
  let releasePreview, releaseEdit;
  const c=createHarness({models:[makeModel(MODEL_ID),makeModel(MODEL_B_ID,{name:'Second'})],hooks:{
    api(path,method) {
      if (method==='GET' && path===`models/${MODEL_B_ID}`) throw new Error('Second model unavailable');
    },
    async patch(id,body) {
      if (!body.fix) return;
      if (pending==='refused turn edit') throw new Error('Edit refused');
      await new Promise(resolve=>{releaseEdit=resolve;});
    },
  }});
  const statusText = () => c.host.querySelector('output[role="status"]').textContent;
  const page=mountModels(c.host,{api:c.api,initialModelId:MODEL_ID,async loadModel(id,kit,late,options) {
    if (pending==='preview' && id===MODEL_ID && options.lodName===null && !releasePreview) {
      await new Promise(resolve=>{releasePreview=resolve;});
    }
    return lib.loadModel(id,kit,late,options);
  }});
  try {
    if (pending==='preview') {
      await waitFor(()=>releasePreview,'initial preview request');
    } else {
      await page.ready;
      await click(compareControl(c.host,'turn-90'));
      if (pending==='turn edit') await waitFor(()=>releaseEdit,'turn write in flight');
      else await waitFor(()=>statusText()==='Save failed','turn write refused');
    }
    await assert.rejects(page.select(MODEL_B_ID),/Second model unavailable/);
    if (pending==='preview') assert.ok(page.preview.currentModel,'recovery loads the preview before the stale request returns');
    if (pending==='turn edit') assert.equal(statusText(),'Saving…');
    if (pending==='refused turn edit') assert.equal(statusText(),'Save failed');
    releasePreview?.();
    releaseEdit?.();
    await page.ready;
    if (pending==='turn edit') {
      await waitFor(()=>c.calls.some(call=>call.body?.thumbnail),'thumbnail after failed selection');
      assert.equal(c.host.querySelector('[data-turn="90"]').getAttribute('aria-pressed'),'true');
      await pause(30);
      assert.equal(c.calls.filter(call=>call.body?.thumbnail).length,1);
    }
    assert.ok(page.preview.currentModel);
    assert.equal(compareControl(c.host).disabled,false);
    assert.equal(statusText(), pending==='refused turn edit' ? 'Save failed' : 'Saved');
  } finally { releasePreview?.(); releaseEdit?.(); await page.ready; c.cleanup(page); }
});

await test('select replaces an aborted build still unwinding',async()=>{
  const {mountModels}=await import(file('static/twin/library_page/models.js'));
  let release, refuse, redo;
  const jobs=[];
  const c=createHarness({models:[makeModel(MODEL_ID,{lods:[]})],hooks:{
    api(path) { if (path.endsWith('/redo')) return new Promise((_,reject)=>{refuse=reject;}); },
  }});
  const page=mountModels(c.host,{api:c.api,initialModelId:MODEL_ID,async buildLevels(record,source,job){
    jobs.push(job);
    if (jobs.length===1) await new Promise(resolve=>{release=resolve;});
    return record;
  }});
  try {
    await page.ready; await waitFor(()=>release,'first job');
    redo=click(compareControl(c.host,'redo'));
    await waitFor(()=>refuse,'pending redo');
    assert.equal(jobs[0].signal.aborted,true);
    await page.select(MODEL_ID);
    release();
    await waitFor(()=>jobs.length===2,'select starts a new job before the redo responds');
  } finally { release?.(); refuse?.(new Error('Redo refused')); await redo; c.cleanup(page); }
});

await test('Compare original splits material groups and projects each node at its own scale',async()=>{
  const group=new THREE.Group(), shared=new THREE.BoxGeometry(1,1,1);
  const materials=['first','second'].map(partKey=>{
    const material=new THREE.MeshStandardMaterial(); material.userData.partKey=partKey; return material;
  });
  const multi=new THREE.BoxGeometry(1,1,1);
  for (const range of multi.groups) range.materialIndex%=2;
  group.add(new THREE.Mesh(multi,materials));
  for (const [x,scale] of [[2,1],[6,3]]) {
    const mesh=new THREE.Mesh(shared,materials[0]); mesh.position.x=x; mesh.scale.setScalar(scale); group.add(mesh);
  }
  const c=createHarness(), {mountModels}=await import(file('static/twin/library_page/models.js'));
  const record=c.models.get(MODEL_ID);
  record.parts=materials.map(m=>({key:m.userData.partKey,has_uv:false}));
  record.materials={first:{material:'material-oak'},second:{material:'material-oak'}};
  const page=mountModels(c.host,{api:c.api,initialModelId:MODEL_ID,loadModel:(id,kit,late,opts)=>
    opts.source&&late ? Promise.resolve(group) : lib.loadModel(id,kit,late,opts)});
  try {
    await page.ready; await click(compareControl(c.host));
    const meshes=[];
    page.preview.gizmoView.scene.traverse(obj=>{if (obj.parent===group || obj.userData.partKey==='first'||obj.userData.partKey==='second') if(obj.isMesh) meshes.push(obj);});
    assert.equal(meshes.length,4);
    assert.ok(meshes.every(m=>!Array.isArray(m.material)&&m.material!==materials[0]&&m.material!==materials[1]));
    const span=mesh=>{
      const uv=mesh.geometry.attributes.uv;
      const values=Array.from({length:3},(_,i)=>uv.getX(i));
      return Math.max(...values)-Math.min(...values);
    };
    const spans=meshes.filter(m=>m.geometry.attributes.position.count===36).map(span).sort((a,b)=>a-b);
    assert.equal(spans.length,2);
    assert.ok(Math.abs(spans[1]/spans[0]-3)<1e-5);
  } finally { c.cleanup(page); }
});

for (const fails of [false,true]) await test(`Compare handles a ${fails?'failed':'pending'} replacement level`,async()=>{
  const {mountModels}=await import(file('static/twin/library_page/models.js'));
  const c=createHarness(); let release;
  const captures=[];
  const {createPreview}=await import(file('static/twin/library_page/preview.js'));
  const page=mountModels(c.host,{api:c.api,initialModelId:MODEL_ID,createPreview(canvas,options){
    const preview=createPreview(canvas,options), capture=preview.captureThumbnail;
    preview.captureThumbnail=()=>{
      const box=new THREE.Box3().setFromObject(preview.currentModel);
      captures.push({lod:preview.currentModel.userData.modelMaterialKey, size:box.getSize(new THREE.Vector3())});
      return capture();
    };
    return preview;
  },async buildLevels(record,source,job){
    await new Promise(resolve=>{release=resolve;});
    if (fails) throw new Error('Build refused');
    const fresh=c.models.get(MODEL_ID);
    fresh.lods.push({name:'lod1.glb',percent:25,triangles:123,revision:2}); fresh.revision++;
    await job.levelReady(source,1,clone(fresh));
    return {...clone(fresh),revision:record.revision,fix:record.fix};
  }});
  try {
    await page.ready; await click(midButton(c.host)); await click(compareControl(c.host));
    await edit(c.host.querySelector('[data-lod-method="1"]'),'change',{value:'crude'});
    await waitFor(()=>release,'replacement build');
    captures.length=0;
    if (!fails) {
      await edit(c.host.querySelector('[data-fix-feet]'),'change',{value:'12'});
      await waitFor(()=>c.models.get(MODEL_ID).fix.height_m,'new real size');
      await click(compareControl(c.host,'turn-90'));
      await waitFor(()=>c.models.get(MODEL_ID).fix.turn===90,'new turn');
      await pause(40);
      assert.equal(c.calls.filter(c=>c.body?.thumbnail).length,0);
      assert.deepEqual(captures,[]);
      assert.match(c.host.querySelector('.library-compare-labels').textContent,/Mid · Making this level/);
    }
    release();
    if (fails) {
      await waitFor(()=>/could not be made/i.test(c.host.textContent),'failed level message');
      const {scene,renderer3}=page.preview.gizmoView;
      const visibility=[];
      renderer3.render=()=>visibility.push(scene.getObjectByName('library-model-holder').visible);
      tick();
      assert.deepEqual(visibility,[false,false],'neither pane renders the stale level');
      page.setActive(false);
      assert.equal(midButton(c.host).getAttribute('aria-pressed'),'false');
    } else {
      await waitFor(()=>c.calls.some(c=>c.body?.thumbnail),'deferred thumbnail');
      await pause(30);
      assert.equal(c.calls.filter(c=>c.body?.thumbnail).length,1);
      assert.equal(captures.length,1);
      assert.deepEqual(captures[0].lod.slice(1),['lod1.glb',2]);
      assert.ok(Math.abs(captures[0].size.y-12*.3048)<1e-5);
    }
  } finally { release?.(); c.cleanup(page); }
});

for (const typed of [true,false]) await test(`rebuilding a focused detail field, typed=${typed}`,async()=>{
  const {mountModels}=await import(file('static/twin/library_page/models.js'));
  const c=createHarness({models:[makeModel(MODEL_ID,{lods:[]})]});
  let patchParts;
  const page=mountModels(c.host,{api:c.api,initialModelId:MODEL_ID,async buildLevels(record,source,job){
    if (!patchParts) await new Promise(resolve=>{patchParts=()=>resolve();});
    if (record.parts.length===4) return job.patch({
      parts:record.parts.slice(0,3), lod_reduce:[null,{method:'careful',drift:2,doubled:false},null],
    });
    return record;
  }});
  try {
    await page.ready; await waitFor(()=>patchParts,'parts update ready');
    const drift=()=>c.host.querySelector('[data-lod-drift="1"]');
    const original=drift(); original.focus();
    if (typed) await edit(original,'input',{value:'1.8'});
    patchParts(); await waitFor(()=>drift()!==original,'card rebuilt');
    const replacement=drift(); assert.equal(replacement.value,typed?'1.8':'2');
    replacement.blur(); await fire(replacement,'blur');
    if (typed) await waitFor(()=>c.models.get(MODEL_ID).lod_reduce?.[1]?.drift===1.8,'restored draft saved on blur');
    await fire(replacement,'blur');
    assert.equal(c.calls.filter(call=>call.body?.lod_reduce && !call.body.parts).length,typed?1:0);
    assert.equal(c.models.get(MODEL_ID).lod_reduce[1].drift,typed?1.8:2);
  } finally { patchParts?.(); c.cleanup(page); }
});

await test('failed reducer saves restore focused method and checkbox',async()=>{
  const c=createHarness({hooks:{patch(id,body){ if(body.lod_reduce) throw new Error('Save refused'); }}});
  const record=c.models.get(MODEL_ID);
  record.lod_reduce=[null,{method:'merge',drift:1,doubled:false},null];
  const page=mountLibraryPage(c.host,{api:c.api});
  try {
    await page.ready;
    const method=c.host.querySelector('[data-lod-method="1"]'), doubled=c.host.querySelector('[data-lod-doubled="1"]');
    method.focus(); await edit(method,'change',{value:'crude'});
    await waitFor(()=>c.alerts.length===1,'method refusal');
    assert.equal(method.value,'merge');
    doubled.focus(); await edit(doubled,'change',{checked:true});
    await waitFor(()=>c.alerts.length===2,'checkbox refusal');
    assert.equal(doubled.checked,false);
  } finally { c.cleanup(page); }
});

for (const distance of ['close','in-use']) await test(`real size refits Compare ${distance}`,async()=>{
  const c=createHarness(), page=mountLibraryPage(c.host,{api:c.api});
  try {
    await page.ready; await click(compareControl(c.host));
    const {camera,controls}=page.modelsView.preview.gizmoView;
    const initial=controls.maxDistance;
    assert.match(c.host.textContent,/Scroll or pinch to zoom/);
    assert.match(c.host.textContent,/turn it off if a colour changes or flickers/);
    if (distance==='in-use') {
      await click(compareControl(c.host,'compare-in-use'));
      assert.doesNotMatch(c.host.textContent,/Scroll or pinch to zoom/);
    }
    await edit(c.host.querySelector('[data-fix-feet]'),'change',{value:'90'});
    await waitFor(()=>c.calls.some(call=>call.body?.thumbnail),'size preview');
    if (distance==='in-use') await click(compareControl(c.host,'compare-close'));
    assert.ok(controls.maxDistance>initial*2);
    assert.ok(camera.position.distanceTo(controls.target)>10);
  } finally { c.cleanup(page); }
});
await test('built-in models expose undoable Low defaults', async () => {
  const c = createHarness({initialSearch:'?model=' + BUILTIN_ID});
  const page = mountLibraryPage(c.host,{api:c.api});
  try {
    await page.ready;
    const density = c.host.querySelector('[data-look-field="texture_density"]');
    await edit(density,'change',{value:'64'});
    await waitFor(()=>c.models.get(BUILTIN_ID).texture_density===64,'built-in density');
    await click(c.host.querySelector('[data-action="undo"]'));
    await waitFor(()=>c.models.get(BUILTIN_ID).texture_density==null && density.value==='','undone to Auto');
  } finally { c.cleanup(page); }
});

finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
