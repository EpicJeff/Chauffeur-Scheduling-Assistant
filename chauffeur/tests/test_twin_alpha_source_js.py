"""Header-only glTF alpha-source decisions (no image decoding)."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const {imageCanCarryAlpha, blobImageCanCarryAlpha, opaqueGltfMaterials, opaqueSourcePartKeys, forgetAlphaSources} = await import(file('static/twin/alpha_source.js'));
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

finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
