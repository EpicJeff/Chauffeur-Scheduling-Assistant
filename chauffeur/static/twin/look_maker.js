import * as THREE from 'three';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { clone as cloneSkeletons } from 'three/addons/utils/SkeletonUtils.js';
import { bakeMatrix } from './objects.js';
import { authoredLookPart, lookKitMaterial, lookKitSource } from './twin_library.js';
import { BUILTIN_LOOKS, keepLookMaterialApart } from './builtin_looks.js';
import { AUTO_DENSITY, AUTO_MAX_SIDE, LOOK_VERSION, lookKey } from './model_looks.js';
import { METRES_PER_FOOT } from './model_sizing.js';
import { bakeLook } from './look_worker.js';

const TIMEOUT = 120000;
const MAPS = ['map','roughnessMap','metalnessMap','normalMap'];
const cancellation = () => Object.assign(new Error('Making the model look was cancelled.'), {name:'AbortError',cancelled:true});
const check = signal => { if (signal?.aborted) throw cancellation(); };

function slices(signal) {
  let started = performance.now();
  return async (force = false) => {
    check(signal);
    if (!force && performance.now() - started < 8) return;
    if (globalThis.scheduler?.yield) await globalThis.scheduler.yield();
    else await new Promise(resolve => setTimeout(resolve,0));
    check(signal);
    started = performance.now();
  };
}

function untilAbort(operation,signal,timeout = TIMEOUT,retryable = true) {
  check(signal);
  return new Promise((resolve,reject) => {
    const finish = (callback,value) => {
      clearTimeout(timer); signal?.removeEventListener('abort',abort); callback(value);
    };
    const abort = () => finish(reject,cancellation());
    const timer = timeout == null ? null
      : setTimeout(() => finish(reject,Object.assign(new Error('Making the model look timed out.'), {retryable})),timeout);
    signal?.addEventListener('abort',abort,{once:true});
    Promise.resolve().then(() => { check(signal); return operation(); }).then(
      result => finish(resolve,result), error => finish(reject,error));
  });
}

let workerTail = Promise.resolve();
function runInWorker(input,signal) {
  const job = workerTail.then(async () => {
    check(signal);
    if (!globalThis.Worker) return bakeLook(input,{releaseSources:true});
    const worker = new Worker(new URL('./look_worker.js',import.meta.url),{type:'module',name:'model-look'});
    try {
      return await untilAbort(() => new Promise((resolve,reject) => {
        worker.onmessage = ({data}) => data.error ? reject(new Error(data.error)) : resolve(data.result);
        worker.onerror = worker.onmessageerror = () => reject(new Error('The model look worker failed.'));
        const buffers = new Set();
        for (const part of input.parts) {
          for (const array of [part.position,part.normal,part.tangent,part.colors,part.index,...Object.values(part.uvs)]) {
            if (array) buffers.add(array.buffer);
          }
          for (const map of part.maps) if (map) buffers.add(map.pixels.buffer);
        }
        worker.postMessage(input,[...buffers]);
      }),signal,TIMEOUT,false);
    } finally { worker.terminate(); }
  });
  workerTail = job.catch(() => {});
  return job;
}

async function attribute(attr,stride,pause) {
  if (!attr) return null;
  const values = new Float32Array(attr.count*stride);
  for (let offset=0; offset<attr.count; offset+=16384) {
    await pause();
    for (let i=offset; i<Math.min(offset+16384,attr.count); i++)
      for (let c=0; c<stride; c++) values[i*stride+c] = attr.getComponent(i,c);
  }
  return values;
}

export function readUnpremultipliedPixels(image,width,height) {
  let gl, texture, framebuffer;
  try {
    gl = new OffscreenCanvas(1,1).getContext('webgl2',{premultipliedAlpha:false});
    if (!gl || Math.max(width,height) > gl.getParameter(gl.MAX_TEXTURE_SIZE)) return null;
    texture = gl.createTexture();
    framebuffer = gl.createFramebuffer();
    if (!texture || !framebuffer) return null;
    gl.bindTexture(gl.TEXTURE_2D,texture);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL,gl.NONE);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,gl.RGBA,gl.UNSIGNED_BYTE,image);
    gl.bindFramebuffer(gl.FRAMEBUFFER,framebuffer);
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,texture,0);
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) return null;
    // With unpack flipping off, the top source row is GL row zero.
    // readPixels starts at that same row, so the result matches the 2D canvas.
    const pixels = new Uint8Array(width*height*4);
    gl.readPixels(0,0,width,height,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
    return gl.getError() === gl.NO_ERROR ? pixels : null;
  } catch {
    return null;
  } finally {
    if (gl) {
      if (framebuffer) gl.deleteFramebuffer(framebuffer);
      if (texture) gl.deleteTexture(texture);
      gl.getExtension('WEBGL_lose_context')?.loseContext();
    }
  }
}

export async function texturePixels(texture,pause) {
  const image = texture.image, width = image?.naturalWidth || image?.videoWidth || image?.width;
  const height = image?.naturalHeight || image?.videoHeight || image?.height;
  if (!(width > 0 && height > 0)) throw new Error(`Texture ${texture.name || '(unnamed)'} did not load.`);
  if (image.data) {
    const channels = image.data.length/(width*height), pixels = new Uint8Array(width*height*4);
    if (channels !== 3 && channels !== 4) throw new Error('Look textures need RGB or RGBA image data.');
    const floating = image.data instanceof Float32Array || image.data instanceof Float64Array;
    for (let offset=0; offset<width*height; offset+=16384) {
      await pause();
      for (let i=offset; i<Math.min(offset+16384,width*height); i++) {
        for (let c=0; c<3; c++) pixels[i*4+c] = floating
          ? Math.round(255*Math.max(0,Math.min(1,image.data[i*channels+c]))) : image.data[i*channels+c];
        pixels[i*4+3] = 255;
      }
    }
    return {width,height,pixels};
  }
  try {
    const canvas = new OffscreenCanvas(width,height), context = canvas.getContext('2d',{willReadFrequently:true});
    context.drawImage(image,0,0);
    const pixels = new Uint8Array(context.getImageData(0,0,width,height).data);
    const translucent = pixels.some((value,index) => (index & 3) === 3 && value < 255);
    return {width,height,pixels:translucent ? readUnpremultipliedPixels(image,width,height) || pixels : pixels};
  } catch (error) {
    throw new Error(`Could not read texture ${texture.name || '(unnamed)'} for the model look.`,{cause:error});
  }
}

async function describeMap(texture,cache,pause) {
  if (!texture) return null;
  if (cache.has(texture)) return cache.get(texture);
  const matrix = texture.matrixAutoUpdate ? new THREE.Matrix3().setUvTransform(
    texture.offset.x,texture.offset.y,texture.repeat.x,texture.repeat.y,texture.rotation,texture.center.x,texture.center.y)
    : texture.matrix;
  await pause(true);
  const map = {...await texturePixels(texture,pause),matrix:matrix.toArray(),channel:texture.channel || 0,
    wrapS:texture.wrapS,wrapT:texture.wrapT,flipY:texture.flipY,srgb:texture.colorSpace === THREE.SRGBColorSpace};
  cache.set(texture,map);
  return map;
}

export function lookMeshRanges(mesh) {
  const {geometry,material} = mesh, count = geometry.index?.count ?? geometry.attributes.position?.count ?? 0;
  const materials = [].concat(material), groups = Array.isArray(material) ? geometry.groups : [{start:0,count,materialIndex:0}];
  return groups.flatMap(group => {
    const start = Math.max(group.start,geometry.drawRange.start);
    const end = Math.min(group.start+group.count,geometry.drawRange.start+geometry.drawRange.count,count);
    const length = Math.floor((end-start)/3)*3, material = materials[group.materialIndex];
    if (length <= 0 || !material || material.visible === false) return [];
    const key = (Array.isArray(mesh.material) ? material.userData.partKey : mesh.userData.partKey) || material.userData.partKey;
    return [{start,length,material,key}];
  });
}

function kept(mesh,range,apart) {
  const m = range.material;
  return apart.has(range.key) || mesh.isSkinnedMesh || mesh.isInstancedMesh
    || keepLookMaterialApart({builtIn:m.userData.bakeMaterialId,role:lookKitSource(m).role})
    || Object.keys(mesh.geometry.morphAttributes).length > 0 || m.transparent || m.alphaTest > 0
    || m.transmission > 0 || m.emissiveMap || m.emissive?.getHex() > 0 || m.side === THREE.BackSide
    || !m.isMeshStandardMaterial;
}

async function sourceMeshes(model,apart,pause) {
  const sources = new Map(), matrices = new Map(), nodes = [model];
  while (nodes.length) {
    const node = nodes.pop();
    if (node.visible === false) continue;
    await pause();
    const matrix = new THREE.Matrix4();
    if (node !== model) {
      if (node.matrixAutoUpdate) matrix.compose(node.position,node.quaternion,node.scale);
      else matrix.copy(node.matrix);
      matrix.premultiply(matrices.get(node.parent));
    }
    matrices.set(node,matrix);
    for (let i=node.children.length-1; i>=0; i--) nodes.push(node.children[i]);
    if (node.isMesh) {
      const draw = lookMeshRanges(node);
      sources.set(node,{matrix,draw,keep:draw.filter(range => kept(node,range,apart))});
    }
  }
  return sources;
}

function takeIndices(geometry,start,length) {
  return Uint32Array.from({length},(_,i) => geometry.index?.getX(start+i) ?? start+i);
}

async function mergeInput(mesh, source, range, material, maps, pause) {
  const geometry = mesh.geometry.clone();
  // Use only this draw's indices. In particular drawRange can start partway
  // through a source group, so winding must flip in that range's own triples.
  geometry.setIndex(new THREE.BufferAttribute(takeIndices(geometry,range.start,range.length),1));
  try {
    for (const [name,size] of [['position',3],['normal',3],['tangent',4]]) {
      const original = geometry.attributes[name];
      if (original && (original.isInterleavedBufferAttribute || original.normalized || !(original.array instanceof Float32Array))) {
        geometry.setAttribute(name,new THREE.BufferAttribute(await attribute(original,size,pause),size));
      }
    }
    if (!geometry.attributes.normal) geometry.computeVertexNormals();
    bakeMatrix(geometry,source.matrix);
    const uvs = {};
    for (const map of maps) {
      if (!map || uvs[map.channel]) continue;
      const uv = geometry.attributes[map.channel ? `uv${map.channel}` : 'uv'];
      if (!uv) throw new Error(`Part ${range.key || '(unnamed)'} is missing texture coordinates for channel ${map.channel}.`);
      uvs[map.channel] = await attribute(uv,2,pause);
    }
    return {position:geometry.attributes.position.array,normal:geometry.attributes.normal.array,
      tangent:geometry.attributes.tangent?.array,colors:material.vertexColors ? await attribute(geometry.attributes.color,3,pause) : null,
      index:geometry.index.array,uvs,maps,color:material.color?.toArray() || [1,1,1],
      roughness:material.roughness ?? 1,metalness:material.metalness ?? 0,
      normalScale:material.normalScale?.toArray() || [1,1],flat:!!material.flatShading,side:range.material.side};
  } finally { geometry.dispose(); }
}

async function collect(look,sources,signal,pause) {
  const loaded = new Map(), ready = new Set(), temporary = new Set(), images = new Map(), parts = [];
  try {
    for (const source of sources.values()) for (const range of source.draw) {
      if (source.keep.includes(range)) continue;
      await pause();
      const entry = look.parts?.[range.key];
      const normal = entry?.normal ?? !!look.normals;
      const material = entry?.material && entry.picture && !Object.hasOwn(BUILTIN_LOOKS,entry.material)
        ? lookKitMaterial(entry.material,entry.picture,range.material,normal) : range.material;
      loaded.set(range,{material,normal});
      if (material.userData.ready) ready.add(material.userData.ready);
      if (material !== range.material) temporary.add(material);
    }
    await untilAbort(() => Promise.all(ready),signal);
    for (const [mesh,source] of sources) for (const range of source.draw) {
      if (source.keep.includes(range)) continue;
      await pause();
      const {material,normal} = loaded.get(range);
      if (material.userData.assetFailed || material.userData.lookMaps?.some(name => !material[name])) {
        throw Object.assign(new Error(`A texture did not load for model part ${range.key || material.name || '(unnamed)'}.`), {retryable:true});
      }
      const maps = [];
      for (const name of MAPS) maps.push(name !== 'normalMap' || normal
        ? await describeMap(material[name],images,pause) : null);
      await pause();
      if (maps[3] && material.normalMapType !== THREE.TangentSpaceNormalMap) {
        throw new Error(`Part ${range.key || '(unnamed)'} uses an unsupported object-space normal map.`);
      }
      parts.push(await mergeInput(mesh,source,range,material,maps,pause));
    }
    return parts;
  } finally { temporary.forEach(material => material.dispose()); }
}

function copyTransform(to,from) {
  to.name = from.name;
  to.position.copy(from.position); to.quaternion.copy(from.quaternion); to.scale.copy(from.scale);
  to.matrix.copy(from.matrix); to.matrixAutoUpdate = from.matrixAutoUpdate;
}

async function cloneKept(model,sources,owned,pause) {
  if (![...sources.values()].some(source => source.keep.length)) return null;
  const hierarchy = cloneSkeletons(model), originals = [], clones = [];
  model.traverse(node => originals.push(node)); hierarchy.traverse(node => clones.push(node));
  for (let i=clones.length-1; i>=0; i--) {
    const node = clones[i], original = originals[i], source = sources.get(original);
    if (!node.isMesh) continue;
    await pause();
    if (source?.keep.length) {
      const authored = authoredLookPart(original);
      if (!Array.isArray(original.material) && source.keep.length === 1) {
        node.geometry = authored.geometry.clone();
        const {start,length} = source.keep[0];
        if (start || length !== (node.geometry.index?.count ?? node.geometry.attributes.position.count)) {
          node.geometry.setIndex(new THREE.BufferAttribute(takeIndices(authored.geometry,start,length),1));
          node.geometry.setDrawRange(0,Infinity);
        }
        node.material = keptMaterial(authored.material,owned);
        node.userData.partKey = source.keep[0].key;
        owned.add(node.geometry);
        continue;
      }
      // A GLB primitive gets its own node so the part key survives independently.
      const parts = source.keep.map(range => {
        const part = node.clone(false);
        part.position.set(0,0,0); part.quaternion.identity(); part.scale.setScalar(1);
        part.matrix.identity();
        part.geometry = authored.geometry.clone();
        part.geometry.setIndex(new THREE.BufferAttribute(takeIndices(authored.geometry,range.start,range.length),1));
        part.geometry.clearGroups(); part.geometry.setDrawRange(0,Infinity);
        part.material = keptMaterial(range.material,owned);
        part.userData.partKey = range.key;
        owned.add(part.geometry);
        return part;
      });
      node.add(...parts);
    }
    // Keep transform-only ancestors and bones needed by the retained meshes.
    if (node.children.length) {
      const group = new THREE.Group();
      copyTransform(group,node);
      group.add(...node.children.slice());
      if (node === hierarchy) return group;
      node.parent.add(group);
    }
    node.removeFromParent();
  }
  return hierarchy.isMesh && !sources.get(model)?.keep.length ? null : hierarchy;
}

function keptMaterial(source,owned) {
  const material = source.clone();
  for (const key of Object.keys(source)) if (source[key]?.isTexture) {
    material[key] = source[key].clone();
    owned.add(material[key]);
  }
  owned.add(material);
  return material;
}

async function encodeImage({width,height,pixels}) {
  const canvas = new OffscreenCanvas(width,height);
  canvas.getContext('2d').putImageData(new ImageData(new Uint8ClampedArray(pixels),width,height),0,0);
  try {
    const webp = await canvas.convertToBlob({type:'image/webp',quality:1});
    if (webp.type === 'image/webp') return webp;
  } catch { /* A PNG works on browsers without a WebP encoder. */ }
  return canvas.convertToBlob({type:'image/png'});
}

function atlasTexture(image,kind,owned) {
  if (!image) return null;
  const texture = new THREE.DataTexture(image.pixels,image.width,image.height);
  texture.name = kind; texture.colorSpace = kind === 'color' ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  texture.minFilter = THREE.LinearMipmapLinearFilter; texture.magFilter = THREE.LinearFilter;
  texture.generateMipmaps = true; texture.needsUpdate = true;
  owned.add(texture);
  return texture;
}

function exporterFor(encoded, normal, exportedNormal, pause) {
  const exporter = new GLTFExporter();
  exporter.register(writer => {
    for (const name of ['processMeshAsync','processTextureAsync']) {
      const process = writer[name].bind(writer);
      writer[name] = async (...args) => { await pause(); return process(...args); };
    }
    const processImage = writer.processImage.bind(writer);
    writer.processImage = (image, ...args) => {
      const blob = encoded.get(image);
      if (!blob) return processImage(image,...args);
      const json = writer.json;
      json.images ||= [];
      const definition = {mimeType:blob.type};
      writer.pending.push(writer.processBufferViewImage(blob).then(index => { definition.bufferView = index; }));
      return json.images.push(definition)-1;
    };
    const buildNormal = writer.buildNormalMapTextureAsync.bind(writer);
    writer.buildNormalMapTextureAsync = (texture,x,y) =>
      texture === normal && !x && y ? exportedNormal : buildNormal(texture,x,y);
    return {};
  });
  return exporter;
}

function textureBytes(texture) {
  if (!texture) return 0;
  let {width,height} = texture.image, bytes = 0;
  while (true) {
    bytes += width*height*4;
    if (width === 1 && height === 1) return bytes;
    width = Math.max(1,width/2); height = Math.max(1,height/2);
  }
}

/**
 * Bake a loaded, material-resolved Low model in its own frame.
 * The optional encoder accepts an RGBA image and returns a PNG or WebP Blob.
 * A worker replacement receives the same payload as bakeLook.
 */
export async function makeLook(model, look, {signal,maxTextureSize = 4096,encode = encodeImage,runWorker = runInWorker} = {}) {
  check(signal);
  if (!model || model.userData.heavyStandIn) throw new Error('Load the Low model before making its look.');
  if (model.userData.modelTextureFailed)
    throw Object.assign(new Error('A texture in the original model did not load.'), {retryable:true});
  const owned = new Set(), pause = slices(signal);
  try {
    await pause(true);
    const sources = await sourceMeshes(model,new Set(look.apart),pause);
    const parts = await collect(look,sources,signal,pause);
    const auto = look.density == null || look.density === 'auto';
    const perFoot = (look.scale ?? 1)/METRES_PER_FOOT;
    const density = (auto ? AUTO_DENSITY : look.density)*perFoot;
    if (!(density>0) || !Number.isFinite(density)) throw new Error('The model look needs a finite, positive texture density.');
    const result = await untilAbort(() => runWorker({parts,density,maxSide:maxTextureSize,auto,autoSide:AUTO_MAX_SIDE},signal),
      signal,runWorker === runInWorker ? null : TIMEOUT,false);
    const {color,normal,roughMetal,values,geometry} = result;
    const map = atlasTexture(color,'color',owned), rm = atlasTexture(roughMetal,'roughness-metalness',owned);
    const normalMap = atlasTexture(normal,'normal',owned);
    let exportedNormal;
    if (normalMap) {
      // GLTFLoader negates normalScale.y for meshes without tangents. Bake
      // that green-channel flip into the GLB, keeping the returned root native.
      const pixels = normal.pixels.slice();
      for (let offset=1; offset<pixels.length; offset+=65536) {
        await pause();
        for (let i=offset; i<Math.min(offset+65536,pixels.length); i+=4) pixels[i] = 255-pixels[i];
      }
      exportedNormal = atlasTexture({...normal,pixels},'normal',owned);
    }
    const encoded = new Map();
    for (const texture of [map,rm,exportedNormal]) if (texture) {
      await pause(true);
      const {data:pixels,width,height} = texture.image;
      const blob = await untilAbort(() => encode({width,height,pixels,kind:texture.name},signal),signal);
      if (!(blob instanceof Blob) || !blob.size || !['image/png','image/webp'].includes(blob.type)) {
        throw new Error('The model look encoder did not produce a supported image.');
      }
      texture.userData.mimeType = blob.type; encoded.set(texture.image,blob);
    }
    const root = new THREE.Group();
    copyTransform(root,model);
    const keptRoot = await cloneKept(model,sources,owned,pause);
    if (keptRoot) {
      keptRoot.position.set(0,0,0); keptRoot.quaternion.identity(); keptRoot.scale.setScalar(1); keptRoot.matrix.identity();
      for (const key of ['modelRecord','modelTier','modelSize','modelOffset','modelParts','modelMaterialKey']) delete keptRoot.userData[key];
      root.add(keptRoot);
    }
    for (const group of geometry) {
      await pause();
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position',new THREE.BufferAttribute(group.position,3));
      geo.setAttribute('normal',new THREE.BufferAttribute(group.normal,3));
      geo.setAttribute('uv',new THREE.BufferAttribute(group.uv,2));
      const index = group.position.length/3 > 65535 ? group.index : Uint16Array.from(group.index);
      geo.setIndex(new THREE.BufferAttribute(index,1));
      const material = new THREE.MeshStandardMaterial({map,normalMap,side:group.side,
        roughness:rm ? 1 : values[0],metalness:rm ? 1 : values[1],roughnessMap:rm,metalnessMap:rm});
      const mesh = new THREE.Mesh(geo,material);
      mesh.userData.partKey = material.userData.partKey = '@look';
      root.add(mesh); owned.add(geo); owned.add(material);
    }
    const meta = model.userData, effectiveLook = normalMap || !look.normals ? look : {...look,normals:false};
    root.userData.modelLook = structuredClone({
      version:LOOK_VERSION,key:lookKey(effectiveLook),asset:look.asset,
      size:meta.modelSize ?? null,offset:meta.modelOffset ?? null,parts:meta.modelParts || [],
      materialKey:meta.modelMaterialKey || [look.asset,look.file ?? null,look.revision ?? 0],
    });
    let draws = 0, triangles = 0;
    root.traverseVisible(mesh => {
      if (mesh.isMesh) for (const range of lookMeshRanges(mesh)) { draws++; triangles += range.length/3; }
    });
    await pause(true);
    const bytes = await untilAbort(() => exporterFor(encoded,normalMap,exportedNormal,pause).parseAsync(root,
      {binary:true,onlyVisible:true}),signal);
    if (exportedNormal) exportedNormal.dispose();
    return {root,bytes,info:{width:color.width,height:color.height,triangles,draws,
      density:result.density/perFoot,textureBytes:textureBytes(map)+textureBytes(rm)+textureBytes(normalMap),
      normalBytes:textureBytes(normalMap),halved:result.halved}};
  } catch (error) {
    owned.forEach(resource => resource.dispose());
    throw error;
  }
}
