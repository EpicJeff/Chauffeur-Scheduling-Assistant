// Clone a material while preserving shader defines (e.g. PLANT_CARD_INSTANCING)
// and non-enumerable captured plant card surface/shadow textures.
export function cloneMaterial(source, next = source.clone()) {
  if (source?.defines) next.defines = { ...next.defines, ...source.defines };
  if (source?.userData) {
    for (const key of ['plantSurfaceMap', 'plantTopShadowMap']) {
      if (source.userData[key]) {
        Object.defineProperty(next.userData, key, { value: source.userData[key], configurable: true });
      }
    }
  }
  return next;
}
