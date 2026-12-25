import { BUILTIN_LOOKS } from './builtin_looks.js';
import { resolveSurfaceMaterial } from './surface_material.js';

export function slotLibraryAsset(value, defaultRole, refs, known) {
  if (!value) return refs[defaultRole]?.asset;
  const id = value.id || defaultRole;
  if (Object.hasOwn(BUILTIN_LOOKS, id) || known[id]?.household) return undefined;
  return refs[id] ? refs[id].asset : id;
}

export function resolveMaterialSlot(value, defaultRole, refs, known) {
  const slot = value.id;
  if (Object.hasOwn(BUILTIN_LOOKS, slot)) return { builtIn:slot, role:defaultRole };
  const named = refs[slot];
  const id = known[slot]?.household ? slot : named?.id || named?.asset;
  if (known[id]?.household) {
    return { role:defaultRole, ref:{ ...named, id, color:value.color || named?.color }, household:true };
  }
  const asset = slotLibraryAsset(value, defaultRole, refs, known);
  const role = named ? slot : Object.keys(refs).find(key => refs[key].asset === asset);
  const ref = named || (role && refs[role]) || { asset, color:known[slot]?.params?.tint || '#b8b0a4' };
  if (role && (!value.color || value.color === ref.color)) return { role, ref, named, reuseRole:true };
  return { role:role || 'material', named,
    ref:{ ...ref, asset:ref.asset || slot, color:value.color || ref.color, tint:true } };
}

export function modelMaterialSlot(id, refs, known) {
  const named = Object.hasOwn(refs, id) && !known[id]?.household && !Object.hasOwn(BUILTIN_LOOKS, id);
  const defaultRole = named ? id : Object.keys(refs).find(role =>
    (refs[role].id || refs[role].asset) === id && !refs[role].color) || 'material';
  const slotRefs = named || refs[defaultRole]?.asset === id && !known[id]?.household
    ? refs : { ...refs, [defaultRole]:{id} };
  return { refs:slotRefs, defaultRole, ...resolveMaterialSlot({id}, defaultRole, slotRefs, known) };
}

export function hasModelMaterial(id, refs, known) {
  if (!id || known[id]?.archived) return false;
  if (Object.hasOwn(BUILTIN_LOOKS, id)) return true;
  const { ref } = modelMaterialSlot(id, refs, known);
  return !!(known[id] || Object.hasOwn(refs, id)) && !known[ref.id || ref.asset]?.archived;
}

export function materialKitWithRefs(kit, refs, known) {
  const materials = { ...kit.materials };
  for (const [role, ref] of Object.entries(refs || {})) {
    const source = kit.materials?.[ref.id] || kit.materials?.[role];
    const household = known[ref.id]?.household;
    materials[role] = { ...source, color:ref.color || (household ? undefined : source?.color),
      asset:known[ref.id] ? ref.id : source?.asset };
    if (household) materials[role].id = ref.id;
    else if (known[ref.id]) delete materials[role].id;
  }
  return {...kit, materials};
}

export function yardMaterialRefs(plan) {
  return Object.fromEntries(Object.entries(plan.materials || {}).filter(([role]) =>
    role !== 'water' && !role.startsWith('pool_')));
}

export function buildingMaterialRefs(plan, building, kit) {
  return Object.fromEntries([...new Set([...Object.keys(plan.materials || {}), ...Object.keys(building.materials || {})])]
    .map(role => [role, resolveSurfaceMaterial(plan, {role, building, kit}).ref]));
}
