"""Header-only glTF alpha-source decisions (no image decoding)."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const {imageCanCarryAlpha, blobImageCanCarryAlpha, opaqueGltfMaterials, opaqueSourcePartKeys, forgetAlphaSources} = await import(file('static/twin/alpha_source.js'));
await test('PC bake glTF reads only base maps that may carry alpha', async () => {
  const THREE = await import('three');
  globalThis.self ??= globalThis;
  globalThis.ProgressEvent ??= class extends Event {
    constructor(type, init) { super(type); Object.assign(this, init); }
  };
  const {modelLoader} = await import(file('static/twin/import_loaders.js'));
  const before = THREE.TextureLoader.prototype.load;
  const reads = [];
  THREE.TextureLoader.prototype.load = function(url, done) {
    reads.push(url);
    const texture = new THREE.Texture({width:1,height:1});
    queueMicrotask(() => done(texture));
    return texture;
  };
  const bytes = Buffer.from(new Float32Array([0,0,0, 1,0,0, 0,1,0]).buffer);
  const json = {
    asset:{version:'2.0'}, scene:0, scenes:[{nodes:[0]}], nodes:[{mesh:0}],
    buffers:[{uri:'data:application/octet-stream;base64,'+bytes.toString('base64'),byteLength:bytes.length}],
    bufferViews:[{buffer:0,byteLength:bytes.length}],
    accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[0,0,0],max:[1,1,0]}],
    meshes:[{primitives:[0,1].map(material=>({attributes:{POSITION:0},material}))}],
    images:['paint.png','normal.png','cutout.png'].map(uri=>({uri})),
    textures:[0,1,2].map(source=>({source})),
    materials:[
      {name:'Paint',pbrMetallicRoughness:{baseColorTexture:{index:0},baseColorFactor:[.5,.6,.7,1]},
        normalTexture:{index:1}},
      {name:'Cutout',alphaMode:'MASK',alphaCutoff:.42,pbrMetallicRoughness:{baseColorTexture:{index:2}}},
    ],
  };
  const summarize = ({scene}) => {
    const meshes = [];
    scene.traverse(o=>{if(o.isMesh)meshes.push([o.material.name,o.material.color.toArray(),
      o.material.alphaTest,o.material.transparent,o.material.opacity,[...o.geometry.attributes.position.array]])});
    return meshes;
  };
  try {
    const load = bakeOnly => modelLoader('chair.gltf',new THREE.LoadingManager(),{}, {bakeOnly})
      .parseAsync(JSON.stringify(json),'https://example.invalid/');
    const ordinary = await load(false);
    assert.deepEqual(reads.splice(0).sort(), ['cutout.png','normal.png','paint.png'].map(name=>'https://example.invalid/'+name));
    const unattended = await load(true);
    assert.deepEqual(reads, ['https://example.invalid/cutout.png']);
    assert.deepEqual(summarize(ordinary),summarize(unattended));
    assert.ok(unattended.scene.children[0].children.find(o=>o.material.name==='Cutout').material.map);
  } finally { THREE.TextureLoader.prototype.load = before; }
});
function png(type, trns = false) {
  const chunk = (name, data) => { const b = Buffer.alloc(12 + data.length); b.writeUInt32BE(data.length); b.write(name, 4); data.copy(b, 8); return b; };
  const header = Buffer.alloc(13); header.writeUInt32BE(1); header.writeUInt32BE(1, 4); header[8] = 8; header[9] = type;
  return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]), chunk('IHDR', header),
    ...(trns ? [chunk('tRNS', Buffer.alloc(6))] : []), chunk('IDAT', Buffer.from([0])), chunk('IEND', Buffer.alloc(0))]);
}
await test('image_headers', async () => {
  for (const [type, expected] of [[0,false], [2,false], [3,true], [4,true], [6,true]])
    assert.equal(imageCanCarryAlpha({bytes: png(type)}), expected, 'PNG type ' + type);
  assert.equal(imageCanCarryAlpha({bytes: png(2,true)}), true);
  assert.equal(imageCanCarryAlpha({mimeType:'image/jpeg'}), false);
  assert.equal(imageCanCarryAlpha({uri:'textures/a.JPG?x=1'}), false);
  assert.equal(imageCanCarryAlpha({mimeType:'image/webp', bytes:Buffer.from('RIFFxxxxWEBP')}), null);
  for (const n of [0, 8, 25, 32, 38]) assert.equal(imageCanCarryAlpha({mimeType:'image/png', bytes:png(2).subarray(0,n)}), null);
});
await test('resolver_cache_and_conservative_guards', async () => {
  let reads = 0; const urls = [], original = globalThis.fetch;
  const json = {materials:[{alphaMode:'MASK',pbrMetallicRoughness:{baseColorTexture:{index:0}}}],
    textures:[{source:0}], images:[{uri:'colour.png'}]};
  const parser = {json, options:{path:'https://example.invalid/nested/',manager:{resolveURL(url) { urls.push(url); return url + '?test=1'; }}}};
  globalThis.fetch = async url => { reads++; assert.equal(url,'https://example.invalid/nested/colour.png?test=1'); return new Response(png(2)); };
  try {
    assert.deepEqual([...await opaqueGltfMaterials({parser})], [0]);
    assert.deepEqual([...await opaqueGltfMaterials({parser})], [0]); assert.equal(reads,1);
    json.textures[0].extensions = {EXT_texture_webp:{source:0}};
    assert.equal((await opaqueGltfMaterials({parser})).size,0);
    delete json.textures[0].extensions;
    json.meshes = [{primitives:[{material:0,attributes:{COLOR_0:0}}]}]; json.accessors=[{type:'VEC4'}];
    assert.equal((await opaqueGltfMaterials({parser})).size,0);
    assert.ok(urls.length >= 1);
  } finally { globalThis.fetch = original; }
});

await test('embedded_png_and_metadata_only_glb', async () => {
  const image=png(2);
  const json={asset:{version:'2.0'},scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{material:0,attributes:{POSITION:0}}]}],
    accessors:[{count:3,type:'VEC3'}],materials:[{name:'Stone',alphaMode:'MASK'}]};
  assert.deepEqual([...await opaqueGltfMaterials({parser:{json}})],[0]);
  json.materials[0].pbrMetallicRoughness={baseColorTexture:{index:0}};
  json.textures=[{source:0}];json.images=[{bufferView:0,mimeType:'image/png'}];
  json.buffers=[{byteLength:image.length}];json.bufferViews=[{buffer:0,byteLength:image.length}];
  let dependencies=0;
  assert.deepEqual([...await opaqueGltfMaterials({parser:{json,async getDependency(kind,i){assert.equal(kind,'bufferView');assert.equal(i,0);dependencies++;return image;}}})],[0]);
  assert.equal(dependencies,1);
  const text=Buffer.from(JSON.stringify(json)), j=Buffer.concat([text,Buffer.alloc((4-text.length%4)%4,32)]),bin=Buffer.concat([image,Buffer.alloc((4-image.length%4)%4)]);
  const h=Buffer.alloc(20),b=Buffer.alloc(8);h.write('glTF');h.writeUInt32LE(2,4);h.writeUInt32LE(28+j.length+bin.length,8);h.writeUInt32LE(j.length,12);h.writeUInt32LE(0x4e4f534a,16);b.writeUInt32LE(bin.length);b.writeUInt32LE(0x004e4942,4);
  const real=globalThis.fetch;globalThis.fetch=async()=>new Response(Buffer.concat([h,j,b,bin]));
  try {
    assert.deepEqual([...await opaqueSourcePartKeys('source.glb','',{resolveURL:url=>url})],['Stone']);
    json.buffers[0].uri='DATA:application/octet-stream;BASE64,'+image.toString('base64');
    globalThis.fetch=async()=>Response.json(json);
    assert.deepEqual([...await opaqueSourcePartKeys('inline-case.gltf','',{resolveURL:url=>url})],['Stone']);
  }
  finally {globalThis.fetch=real;}
});

await test('png_prefix_cancels_stream_and_blob_slices_before_pixels', async () => {
  const original=globalThis.fetch;let reads=0,canceled=0,pulls=0;
  const json={materials:[{alphaMode:'MASK',pbrMetallicRoughness:{baseColorTexture:{index:0}}}],textures:[{source:0}],images:[{uri:'stone.png'}]};
  const parser={json,options:{path:'https://example.invalid/import-prefix/',manager:{resolveURL:url=>url}}};
  const header=png(2).subarray(0,41);
  globalThis.fetch=async()=>{reads++;return new Response(new ReadableStream({
    pull(controller){pulls++;controller.enqueue(header);},cancel(){canceled++;}
  },{highWaterMark:0}));};
  try {
    assert.deepEqual([...await opaqueGltfMaterials({parser})],[0]);
    assert.deepEqual([...await opaqueGltfMaterials({parser})],[0]);
    assert.equal(reads,1);assert.equal(canceled,1);assert.equal(pulls,1,'no pixel chunks requested');
    forgetAlphaSources('import-prefix');await opaqueGltfMaterials({parser});assert.equal(reads,2);
    for(const trns of [false,true]){
      const bytes=Buffer.concat([png(2,trns),Buffer.alloc(1024*1024)]),ends=[];
      const blob={slice(start,end){assert.equal(start,0);ends.push(end);return new Blob([bytes.subarray(start,end)]);}};
      assert.equal(await blobImageCanCarryAlpha({mimeType:'image/png'},blob),trns);
      assert.equal(Math.max(...ends),41,'classification ends at IDAT or tRNS header');
    }
  }finally{globalThis.fetch=original;forgetAlphaSources('import-prefix');}
});

await test('failed_image_and_source_reads_retry_and_external_bin_is_scoped', async () => {
  const original=globalThis.fetch,manager={resolveURL:url=>url};let failures=0,binReads=0;
  const json={scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{material:0,attributes:{POSITION:0}}]}],accessors:[{count:3}],
    materials:[{name:'Stone',alphaMode:'MASK',pbrMetallicRoughness:{baseColorTexture:{index:0}}}],textures:[{source:0}],images:[{uri:'stone.png'}]};
  globalThis.fetch=async url=>{
    if(String(url).endsWith('source.gltf'))return Response.json(json);
    if(failures++===0)return new Response('',{status:503});
    return new Response(png(2));
  };
  const source='https://example.invalid/import-retry/source.gltf';
  try {
    await assert.rejects(opaqueSourcePartKeys(source,'https://example.invalid/import-retry/',manager));
    assert.deepEqual([...await opaqueSourcePartKeys(source,'https://example.invalid/import-retry/',manager)],['Stone']);assert.equal(failures,2);
    json.images=[{bufferView:0,mimeType:'image/png'}];json.buffers=[{uri:'geometry.bin',byteLength:png(2).length}];json.bufferViews=[{buffer:0,byteLength:png(2).length}];
    globalThis.fetch=async url=>{
      if(String(url).endsWith('source.gltf'))return Response.json(json);
      binReads++;return new Response(png(binReads===1?2:6)); // Server without Range support.
    };
    forgetAlphaSources('import-retry');
    assert.deepEqual([...await opaqueSourcePartKeys(source,'https://example.invalid/import-retry/',manager)],['Stone']);
    forgetAlphaSources('import-retry');
    assert.deepEqual([...await opaqueSourcePartKeys(source,'https://example.invalid/import-retry/',manager)],[]);
    assert.equal(binReads,2,'external bin bytes never survive a source decision');
  }finally{globalThis.fetch=original;forgetAlphaSources('import-retry');}
});

await test('loaded_parser_keeps_known_material_decisions_when_one_image_fails', async () => {
  const original=globalThis.fetch;
  const parser={json:{materials:[{alphaMode:'MASK'}, {alphaMode:'MASK',pbrMetallicRoughness:{baseColorTexture:{index:0}}}],
    textures:[{source:0}],images:[{uri:'failed.png'}]},options:{path:'https://example.invalid/import-partial/',manager:{resolveURL:url=>url}}};
  const failures=[];globalThis.fetch=async()=>new Response('',{status:503});
  try {
    assert.deepEqual([...await opaqueGltfMaterials({parser},{onError:error=>failures.push(error)})],[0]);
    assert.equal(failures.length,1);assert.equal(failures[0].status,503);
  } finally {globalThis.fetch=original;forgetAlphaSources('import-partial');}
});

await test('permanent_sources_settle_and_transport_or_auth_failures_retry', async () => {
  const original=globalThis.fetch, manager={resolveURL:url=>url};
  const json={scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{material:0,attributes:{POSITION:0}}]}],
    accessors:[{count:3}],materials:[{name:'Stone',alphaMode:'MASK'}]};
  try {
    for(const [label,response] of [
      ['404',()=>new Response('',{status:404})],['bad-json',()=>new Response('{')],
      ['unknown',()=>Response.json({})],['malformed-layout',()=>Response.json({materials:{}})],
    ]) {
      let reads=0;globalThis.fetch=async()=>{reads++;return response();};
      const url='permanent-'+label+'.gltf';
      const first=await opaqueSourcePartKeys(url,'',manager);
      assert.equal(first.size,0,label);
      assert.equal(await opaqueSourcePartKeys(url,'',manager),first,label+' cached empty decision');
      assert.equal(reads,1,label+' never refetched');
    }
    for(const status of [401,408,429,503,'network','body']) {
      let reads=0;
      globalThis.fetch=async()=>{
        if(reads++===0) {
          if(status==='network')throw new TypeError('network down');
          if(status==='body')return new Response(new ReadableStream({start(c){c.error(new TypeError('connection lost'));}}));
          return new Response('',{status});
        }
        return Response.json(json);
      };
      const url='retry-'+status+'.gltf';
      await assert.rejects(opaqueSourcePartKeys(url,'',manager),error=>status===401?error.status===401:!!error.transient);
      assert.deepEqual([...await opaqueSourcePartKeys(url,'',manager)],['Stone']);assert.equal(reads,2,String(status));
    }
    let reads=0;globalThis.fetch=async()=>{reads++;return Response.json(json);};
    const first=await opaqueSourcePartKeys('https://example.invalid/import-token/source.gltf?v=1&member_token=first','',manager);
    assert.equal(await opaqueSourcePartKeys('https://example.invalid/import-token/source.gltf?v=1&device_token=second','',manager),first);
    assert.equal(reads,1,'auth refresh shares source decision');
    await opaqueSourcePartKeys('https://example.invalid/import-token/source.gltf?v=2&member_token=third','',manager);
    assert.equal(reads,2,'revision remains part of the key');
  } finally {globalThis.fetch=original;forgetAlphaSources('import-token');}
});

await test('glb_walks_unknown_chunks_and_reads_one_png_range', async () => {
  const image=png(2), json={scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{material:0,attributes:{POSITION:0}}]}],
    accessors:[{count:3}],materials:[{name:'Stone',alphaMode:'MASK',pbrMetallicRoughness:{baseColorTexture:{index:0}}}],
    textures:[{source:0}],images:[{bufferView:0,mimeType:'image/png'}],buffers:[{byteLength:128*1024}],
    bufferViews:[{buffer:0,byteLength:128*1024}]};
  const chunk=(kind,data)=>{const h=Buffer.alloc(8);h.writeUInt32LE(data.length);h.writeUInt32LE(kind,4);return Buffer.concat([h,data]);};
  const text=Buffer.from(JSON.stringify(json)),j=chunk(0x4e4f534a,Buffer.concat([text,Buffer.alloc((4-text.length%4)%4,32)]));
  const bin=Buffer.alloc(128*1024);image.copy(bin);
  const unknown=chunk(0x12345678,Buffer.alloc(12)), binary=chunk(0x004e4942,bin),original=globalThis.fetch;
  try {
    for(const [label,chunks] of [['before',[j,unknown,binary]],['after',[j,binary,unknown]],['both',[j,unknown,binary,unknown]]]) {
      const h=Buffer.alloc(12);h.write('glTF');h.writeUInt32LE(2,4);h.writeUInt32LE(12+chunks.reduce((n,b)=>n+b.length,0),8);
      const bytes=Buffer.concat([h,...chunks]),ranges=[];
      globalThis.fetch=async(url,options)=>{
        const range=new Headers(options.headers).get('Range'),[,a,b]=range.match(/^bytes=(\d+)-(\d+)$/),start=Number(a),end=Number(b);
        ranges.push([start,end+1]);return new Response(bytes.subarray(start,end+1),{status:206,headers:{'Content-Range':`bytes ${start}-${end}/${bytes.length}`}});
      };
      assert.deepEqual([...await opaqueSourcePartKeys('chunks-'+label+'.glb','',{resolveURL:url=>url})],['Stone'],label);
      const start=12+j.length+(label==='after'?0:unknown.length)+8;
      assert.deepEqual(ranges.filter(([a])=>a===start),[[start,start+64*1024]],'one contiguous PNG prefix');
      assert.equal(ranges.length,4+chunks.length-2,'header, JSON, each chunk header and one PNG range');
    }
  } finally {globalThis.fetch=original;}
});

finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
