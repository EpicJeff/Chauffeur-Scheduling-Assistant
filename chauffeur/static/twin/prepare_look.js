import { disposeObject, loadModel, modelMaterialKit, releaseLookSource } from './twin_library.js';

const MB = 1024 * 1024;
const LOOK_LIMIT_MB = 50;
export const HALVED_LOOK = 'Halved to fit this device.';

export function lookSizeWarning(bytes) {
  if (bytes <= LOOK_LIMIT_MB * MB) return '';
  const size = Math.ceil(bytes / MB);
  return `This merged model is ${size} MB. The limit is ${LOOK_LIMIT_MB} MB. Lower its texture resolution.`;
}

// An injected loader or encoder may finish even after cancellation. Release
// its result on arrival without holding the lock or the queue open.
export function interrupted(work, signal, release = () => {}) {
  return new Promise((resolve,reject) => {
    const abort = () => reject(signal.reason);
    if (signal.aborted) abort();
    else signal.addEventListener('abort',abort,{once:true});
    Promise.resolve(work).then(value => {
      if (signal.aborted) release(value);
      else resolve(value);
    },reject).finally(() => signal.removeEventListener('abort',abort));
  });
}

export async function prepareLook(look, {kit, record, signal, partMaterials, maxTextureSize,
  load = loadModel, make,
}) {
  signal.throwIfAborted();
  const cache = new Map(), materials = new Map(), dressedKit = modelMaterialKit(kit,'low',materials,() => null);
  const releaseModel = model => { if (model) disposeObject(model,{keepMaterials:new Set(materials.values()),ownedPartSources:true}); };
  const releaseResult = result => { if (result?.root) disposeObject(result.root); };
  let model, result;
  try {
    model = await interrupted(load(look.asset,dressedKit,undefined,{tier:'low',signal,
      lookSource:{record,cache,signal,materials:partMaterials}}),
    signal,releaseModel);
    if (!model || model.userData.heavyStandIn) {
      throw Object.assign(new Error('The Low model did not arrive in time.'), {retryable:!model});
    }
    const {lookMeshRanges,makeLook} = await interrupted(import('./look_maker.js'),signal);
    const modelMaterials = new Set(materials.values());
    let originalDraws = 0;
    model.traverseVisible(node => {
      if (node.isMesh) originalDraws += lookMeshRanges(node).length;
    });
    model.traverse(node => {
      for (const material of [].concat(node.material || [])) modelMaterials.add(material);
    });
    await interrupted(Promise.all([...modelMaterials].map(material => material.userData.ready)),signal);
    if ([...modelMaterials].some(material => material.userData.assetFailed))
      throw Object.assign(new Error('A model texture did not load.'), {retryable:true});
    result = await interrupted((make || makeLook)(model,look,{signal,maxTextureSize}),signal,releaseResult);
    signal.throwIfAborted();
    result.info.originalDraws = originalDraws;
    const finished = result;
    result = null;
    return finished;
  } finally {
    releaseResult(result); releaseModel(model);
    for (const material of materials.values()) material.dispose();
    releaseLookSource(cache);
  }
}
