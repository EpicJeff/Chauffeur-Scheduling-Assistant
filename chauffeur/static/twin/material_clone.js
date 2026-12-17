// Clone a material while preserving shader defines (e.g. PLANT_CARD_INSTANCING).
export function cloneMaterial(source, next = source.clone()) {
  if (source?.defines) next.defines = { ...next.defines, ...source.defines };
  return next;
}
