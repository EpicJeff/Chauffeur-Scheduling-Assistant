// A bake has its own, material-independent receiving topology. These providers
// are lazy for the house and prepared with the yard's asynchronous build. They
// never join the drawn scene or add a draw call/material program.
import * as THREE from '../../vendor/three-r187/three.module.js';
import { filterAlphaSourceSteps, staticMesh } from './alpha_source.js';
// The building's neutral material build uses the desk's existing defaults.
// Yard terrain keeps its viewer tier; only pool receiving batches are canonical.
export const BAKE_SOURCE_TIER = 'high';
const providers = new WeakMap(), sources = new WeakMap(), canonicalSources = new WeakMap(), madeRoots = new WeakSet();
const pendingSources = new WeakMap(), pendingCanonicalSources = new WeakMap(), releases = new WeakMap(), retiredSources = new WeakMap();
const clonedGeometry = new WeakSet(), beforeAtlas = new WeakMap();
let geometryReplacement;
// Meshes can move intact between provider roots during building reuse.
const authoredByMesh = new WeakMap();
const authoredGlow = new WeakMap();
const lightingMaterials = new WeakMap();
export const lightingMaterialSource = material => lightingMaterials.get(material) ?? material;
export function rememberLightingMaterial(material, source) {
  lightingMaterials.set(material, lightingMaterialSource(source));
}
export function bakeAuthoredGlow(material) {
  if (!authoredGlow.has(material)) {
    const rgb = material.emissive?.toArray().map(value => value * (material.emissiveIntensity ?? 1));
    authoredGlow.set(material, rgb || [0, 0, 0]);
  }
  return authoredGlow.get(material);
}
// A drawn provider root and the neutral root it made are the same place. Receiver
// matching names meshes relative to it (bindings.js domain), never by the drawn
// parents above it: the yard is drawn under the twin's 'site' group, while its
// neutral copy sits directly in the bake source.
export const isBakeRoot = node => providers.has(node) || madeRoots.has(node);
// The editor binds physical finishes against a detached, viewer-shaped house.
// Its focused/cut/selected scene is presentation, not a physical material input.
export function bakeReceiverRoots(root) {
  const receiverRoots = providers.get(root)?.receiverRoots;
  const roots = [...(receiverRoots?.() || [root]), ...extraReceiverRoots(root)];
  for (const node of roots) { if (node !== root) madeRoots.add(node); node.updateMatrixWorld(true); }
  return roots;
}
function extraReceiverRoots(root) {
  const roots = [];
  root.updateMatrixWorld(true);
  root.traverse(node => {
    const extra = providers.get(node)?.extraReceivers?.();
    if (extra) roots.push(extra);
  });
  return roots;
}
// The neutral receiving topology deliberately has no kit models. The editor
// supplies its separate physical build, only after its imports have settled.
export const bakeModelRoot = root => providers.get(root)?.modelRoot?.() || null;
export const prepareBakeModels = async root => { await providers.get(root)?.modelReady?.(); };
// Default kit finishes already have the neutral topology. Reuse their buffers
// through detached clones instead of generating a second house on a cold bake.
export function defaultBuildingFinishes(plan,kit) {
  const sameDefaults=refs=>Object.entries(refs||{}).every(([role,ref])=>!ref?.id ||
    (kit.materials?.[ref.id]?.id||kit.materials?.[ref.id]?.asset||ref.id)===(kit.materials?.[role]?.id||kit.materials?.[role]?.asset||role));
  const populated=v=>v&&typeof v==='object'?Object.values(v).some(populated):!!v;
  const hasSlots=v=>Array.isArray(v)?v.some(hasSlots):v&&typeof v==='object'&&Object.entries(v).some(([k,x])=>
    (['materials','material','plane_materials','floor_material','ceiling_material','wall_material','faces'].includes(k)&&populated(x))||hasSlots(x));
  return sameDefaults(plan.materials)&&(plan.buildings||[]).every(b=>{
    const {materials,...geometry}=b;return sameDefaults(materials)&&!hasSlots(geometry);
  });
}
function cloneAuthoredGeometry(geometry) {
  const original = beforeAtlas.get(geometry)?.geometry || geometry;
  clonedGeometry.add(original);
  return original.clone();
}

export const authoredBakeGeometry = geometry => beforeAtlas.get(geometry);

export function withBakeGeometryReplacement(observer, run) {
  const previous = geometryReplacement;
  geometryReplacement = observer;
  try { return run(); }
  finally { geometryReplacement = previous; }
}

export function replaceBakeGeometry(mesh, geometry, ranges = mesh.geometry.userData.snapRanges ?? mesh.userData.snapRanges) {
  const old = mesh.geometry;
  const authored = beforeAtlas.get(old) ?? {geometry: old, ranges};
  const original = authored.geometry;
  geometryReplacement?.(mesh, geometry, authored);
  if (clonedGeometry.has(original)) {
    // Share byte-identical arrays with the drawn mesh. Only buffers changed by
    // atlas preparation need a separate CPU allocation for a future remount.
    for (const [name, attribute] of Object.entries(geometry.attributes)) {
      const authored = original.attributes[name]?.array, drawn = attribute.array;
      if (authored?.constructor === drawn.constructor && authored.length === drawn.length &&
          drawn.every((value, i) => Object.is(value, authored[i]))) attribute.array = authored;
    }
    beforeAtlas.set(geometry, authored);
    geometry.addEventListener('dispose', () => beforeAtlas.delete(geometry));
  }
  mesh.geometry = geometry;
  old.dispose();
}

// The yard brings its own neutral copy, so omit providers nested in the house.
function cloneWithoutProviders(node) {
  const copy=node.clone(false);if(copy.geometry)copy.geometry=cloneAuthoredGeometry(copy.geometry);
  for(const child of node.children)if(!providers.has(child))copy.add(cloneWithoutProviders(child));
  return copy;
}
export function cloneBakeGeometry(root,children=root.children) {
  const group=new THREE.Group();
  for(const child of new Set(children))if(child.parent===root && !providers.has(child))group.add(cloneWithoutProviders(child));
  return group;
}
export function captureBakeMaterials(root) {
  root.traverse(mesh => {
    if (mesh.isMesh && mesh.material && !authoredByMesh.has(mesh)) {
      authoredByMesh.set(mesh, mesh.material);
      for (const material of [].concat(mesh.material)) if (material) bakeAuthoredGlow(material);
    }
  });
}
export function bakeAuthoredMaterial(root, mesh) { return authoredByMesh.get(mesh); }
export function registerBakeSource(root, make, {makeCanonical,makeSteps=null,makeCanonicalSteps=null,signature=null,extras=true,children=root.children,receiverRoots=null,extraReceivers=null,alphaRoots=null,modelRoot=null,modelReady=null,dispose=null,retainMaterials=null}={}) {
  // Classify only captured model materials. Re-registering a provider after a
  // deform must never adopt selection, focus, faint or Unlit presentation.
  const alphaClasses = new WeakMap();
  root.traverse(mesh => {
    const m = authoredByMesh.get(mesh);
    if (!mesh.isMesh || !m || Array.isArray(m)) return;
    const mode = m.userData.alphaMode;
    alphaClasses.set(mesh, mode ? mode !== 'opaque' : !!(m.name === 'glass' || m.alphaTest > 0 || m.transparent && !m.userData.viewingOpaque));
  });
  providers.set(root, {make,makeCanonical,makeSteps,makeCanonicalSteps,signature,extras,receiverRoots,extraReceivers,alphaRoots,modelRoot,modelReady,dispose,retainMaterials,alphaClasses,children:new Set(children)});
}
// Editor presentation may partition a batch into several material groups.
// Baking always sees the captured authored material and original group layout.
// This is synchronous: the displayed presentation is restored before returning.
export function withAuthoredMaterials(root, run) {
  const saved = new Map();
  root.traverse(mesh => {
    const material = authoredByMesh.get(mesh);
    if (!material || material === mesh.material) return;
    saved.set(mesh, mesh.material);
    mesh.dispatchEvent({ type: 'bakepresentationstart' });
    mesh.material = material;
  });
  try { return run(); }
  finally {
    for (const [mesh, material] of saved) {
      mesh.material = material;
      mesh.dispatchEvent({ type: 'bakepresentationend' });
    }
  }
}

function sourceInputs(root, canonical) {
  const entries=[];
  root.updateMatrixWorld(true);
  root.traverse(node=>{if(providers.has(node))entries.push(node);});
  // The long-lived cache follows provider/extras identity only. Presentation
  // transforms and atlas geometry replacements never invalidate its topology.
  const signature=[];
  for(const node of entries){
    signature.push(node);
    const provider=providers.get(node);
    for(const child of node.children)if(provider.extras && !provider.children.has(child) && !providers.has(child))signature.push(child);
  }
  return {entries,signature,cache:canonical && entries.some(n=>providers.get(n).makeCanonical) ? canonicalSources : sources};
}
function pendingSignature(root, inputs) {
  const signature=[];
  for(const node of inputs.entries){
    const provider=providers.get(node);
    signature.push(node,provider,provider.signature?.(),...node.matrixWorld.elements);
    for(const child of node.children)if(provider.extras && !provider.children.has(child) && !providers.has(child))
      signature.push(child,...child.matrixWorld.elements);
  }
  // These are the authored receivers read by alpha and weather sampling.
  // Moving doors, late imports, fixtures and other presentation are excluded.
  const authored=providers.get(root)?.alphaRoots;
  const receivers=authored ? [...authored(),...extraReceiverRoots(root)] : bakeReceiverRoots(root);
  const seen=new Set();
  withAuthoredMaterials(root,()=>{for(const receiver of new Set([root,...receivers]))receiver.traverse(node=>{
    if(seen.has(node) || !staticMesh(node))return;
    seen.add(node);
    const g=beforeAtlas.get(node.geometry)?.geometry || node.geometry;
    signature.push(node,g,g.attributes.position,g.attributes.position?.version,...node.matrixWorld.elements);
  });});
  return signature;
}

const sameSignature=(a,b)=>a.length===b.length && a.every((v,i)=>Object.is(v,b[i]));
function* makeBakeSourceSteps(root, canonical, inputs, owned, due=()=>false) {
  const {entries}=inputs;
  if(!entries.length)return root;
  const source=owned.source=new THREE.Group();
  for(const node of entries) {
    const provider=providers.get(node),steps=canonical && provider.makeCanonicalSteps || (!canonical || !provider.makeCanonical) && provider.makeSteps;
    const geometry=steps ? yield* steps() : withAuthoredMaterials(root,()=> (canonical && provider.makeCanonical || provider.make)());
    geometry.matrixAutoUpdate=false;geometry.matrix.copy(node.matrixWorld);
    madeRoots.add(geometry);source.add(geometry);
    yield 'source-provider';
    for(const child of node.children)if(provider.extras && !provider.children.has(child) && !providers.has(child)){
      const copy=withAuthoredMaterials(root,()=>child.clone(true));copy.traverse(o=>{if(o.geometry)o.geometry=cloneAuthoredGeometry(o.geometry);});
      copy.matrixAutoUpdate=false;copy.matrix.copy(child.matrixWorld);source.add(copy);
      yield 'source-extra';
    }
  }
  source.updateMatrixWorld(true);
  const authored=providers.get(root)?.alphaRoots;
  for(const receivers of authored ? [...authored(),...extraReceiverRoots(root)] : bakeReceiverRoots(root)){
    const steps=filterAlphaSourceSteps(source,receivers,authored ? providers.get(receivers)?.alphaClasses : null);
    try {
      let step;
      do {
        withAuthoredMaterials(root,()=>{
          do {step=steps.next();}while(!step.done && !due());
        });
        if(!step.done)yield step.value;
      }while(!step.done);
    } finally {steps.return();}
    yield 'source-alpha';
  }
  return source;
}
function disposeSource(root, source, signature=[], disposed={materials:new Set(),geometries:new Set()}) {
  if(!source || source===root)return;
  const retained=new Set(),shared=new Set();
  root.traverse(o=>{if(o.geometry)shared.add(o.geometry);for(const m of [...[].concat(o.material||[]),...[].concat(authoredByMesh.get(o)||[])])retained.add(m);for(const m of providers.get(o)?.retainMaterials?.() || [])retained.add(m);});
  for(const node of signature)for(const m of providers.get(node)?.retainMaterials?.() || [])retained.add(m);
  const materials=new Set(),geometries=new Set();
  const collect=o=>{
    if(o.userData.disposeResources){o.userData.disposeResources({keepMaterials:retained});return;}
    o.userData.disposed=true;o.userData.onDispose?.();
    if(o.geometry)geometries.add(o.geometry);for(const m of [].concat(o.material||[]))materials.add(m);
    for(const child of o.children)collect(child);
  };collect(source);
  geometries.forEach(g=>{if(!shared.has(g)&&!disposed.geometries.has(g)){disposed.geometries.add(g);g.dispose();}});
  materials.forEach(m=>{if(!retained.has(m)&&!disposed.materials.has(m)){disposed.materials.add(m);m.dispose();}});
}
function retireSource(root,saved) {
  if(!saved)return;
  let retired=retiredSources.get(root);if(!retired)retiredSources.set(root,retired=[]);
  retired.push(saved);
}
export function evictBakeSource(root,source) {
  for(const cache of [sources,canonicalSources])if(cache.get(root)?.source===source){retireSource(root,cache.get(root));cache.delete(root);}
}
function cacheSource(root,cache,source,signature,physical) {
  // An applied atlas may still own the previous source. Preserve its lifetime.
  if(cache.get(root)?.source!==source)retireSource(root,cache.get(root));
  cache.set(root,{source,signature,physical});
}
export function bakeSource(root, canonical=false) {
  return withAuthoredMaterials(root,()=>{
    const inputs=sourceInputs(root,canonical),saved=inputs.cache.get(root);
    if(saved && sameSignature(saved.signature,inputs.signature))return saved.source;
    const physical=pendingSignature(root,inputs);
    const owned={},steps=makeBakeSourceSteps(root,canonical,inputs,owned);
    try {
      let step;do {step=steps.next();}while(!step.done);
      if(step.value!==root)cacheSource(root,inputs.cache,step.value,inputs.signature,physical);
      return step.value;
    } catch(error){steps.return();disposeSource(root,owned.source,inputs.signature);throw error;}
  });
}
// A single pending build per root and topology. Synchronous readers may win:
// the unfinished copy is discarded and the synchronous cache becomes authoritative.
export function bakeSourceAsync(root,{canonical=false,pause,signal}={}) {
  if(signal?.aborted)return Promise.reject(new Error('Atlas cancelled.'));
  const pendingCache=canonical?pendingCanonicalSources:pendingSources;
  const join=record=>{
    if(signal?.aborted)return Promise.reject(new Error('Atlas cancelled.'));
    const caller={signal,pause};record.callers.add(caller);
    return new Promise((resolve,reject)=>{
      const abort=()=>{record.callers.delete(caller);reject(new Error('Atlas cancelled.'));};
      signal?.addEventListener('abort',abort,{once:true});
      record.promise.then(resolve,reject).finally(()=>{record.callers.delete(caller);signal?.removeEventListener('abort',abort);});
    });
  };
  const pending=pendingCache.get(root);
  const token=releases.get(root)||0;
  if(pending && pending.token===token && [...pending.callers].some(c=>!c.signal?.aborted))return join(pending);
  let pauseOwner={signal,pause};
  const record={token,callers:new Set([pauseOwner])};
  const check=()=>{if(![...record.callers].some(c=>!c.signal?.aborted) || root.userData.disposed || (releases.get(root)||0)!==token)throw new Error('Atlas cancelled.');};
  let buildPause=pause || (()=>new Promise(resolve=>setTimeout(resolve,0)));
  const promise=(async()=>{
    for(let attempt=0;attempt<2;attempt++){
      check();
      const inputs=sourceInputs(root,canonical),saved=inputs.cache.get(root);
      if(saved && sameSignature(saved.signature,inputs.signature))return saved.source;
      const physical=pendingSignature(root,inputs);
      const owned={},steps=makeBakeSourceSteps(root,canonical,inputs,owned,()=>!buildPause.due || buildPause.due());
      let adopted=false;
      try {
        let step;
        while(!(step=steps.next()).done){
          if(!buildPause.due || buildPause.due()){
            for(;;){try{await buildPause(step.value);break;}
            catch(error){
              check();
              if(!pauseOwner.signal?.aborted)throw error;
              pauseOwner=[...record.callers].find(c=>!c.signal?.aborted && c.pause) || [...record.callers].find(c=>!c.signal?.aborted);
              buildPause=pauseOwner.pause || (()=>new Promise(resolve=>setTimeout(resolve,0)));
            }}
            check();
            const winner=inputs.cache.get(root);
            if(winner && sameSignature(winner.signature,sourceInputs(root,canonical).signature))return winner.source;
          }
          check();
        }
        check();
        const after=sourceInputs(root,canonical);
        if(!sameSignature(physical,pendingSignature(root,after)))continue;
        const winner=inputs.cache.get(root);
        if(winner && sameSignature(winner.signature,after.signature))return winner.source;
        if(step.value!==root)cacheSource(root,inputs.cache,step.value,inputs.signature,physical);
        adopted=true;return step.value;
      } catch(error) {
        check();throw error;
      } finally {
        steps.return();
        if(!adopted)disposeSource(root,owned.source,inputs.signature);
      }
    }
    check();return bakeSource(root,canonical);
  })();
  record.callers.clear();record.promise=promise;pendingCache.set(root,record);
  promise.then(()=>{if(pendingCache.get(root)===record)pendingCache.delete(root);},()=>{if(pendingCache.get(root)===record)pendingCache.delete(root);});
  return join(record);
}

// Used by transport too: a receiver can change after source construction,
// while its copied buffers are being hashed.
export function bakeSourceGuard(root,source) {
  const inputs=sourceInputs(root,false),signature=pendingSignature(root,inputs),token=releases.get(root)||0;
  const check=()=>{if(root.userData.disposed || (releases.get(root)||0)!==token)throw new Error('Atlas cancelled.');};
  const valid=()=>{check();const built=sources.get(root);return (source===root || built?.source===source && !!built.physical && sameSignature(built.physical,signature)) && sameSignature(signature,pendingSignature(root,sourceInputs(root,false)));};
  valid.check=check;
  return valid;
}

export function releaseBakeSource(root) {
  releases.set(root,(releases.get(root)||0)+1);
  const saved = [sources.get(root), canonicalSources.get(root), ...(retiredSources.get(root)||[])].filter(Boolean);
  sources.delete(root);canonicalSources.delete(root);retiredSources.delete(root);
  const disposed={materials:new Set(),geometries:new Set()};
  for(const entry of new Map(saved.map(entry=>[entry.source,entry])).values())disposeSource(root,entry.source,entry.signature,disposed);
  providers.get(root)?.dispose?.();
}
