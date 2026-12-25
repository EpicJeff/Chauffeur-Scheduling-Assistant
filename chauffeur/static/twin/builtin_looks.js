// Code-side looks: these retain the generator and yard's existing defaults.
export const BUILTIN_LOOKS = {
  glass: { color: '#b9d7db', transparent: true, opacity: 0.26, roughness: 0.1, depthWrite: false },
  screen: { color: '#59615d', transparent: true, opacity: 0.3, depthWrite: false, doubleSide: true },
  water: { color: '#7fd0e6', transparent: true, opacity: 0.65, roughness: 0.12, depthWrite: false },
  chain_link: { color: '#9da5a8', opacity: 1, roughness: 0.45, metalness: 0.65, alphaTest: 0.5, doubleSide: true },
  // Powder coat is a paint film over the metal, so it shades as a dielectric.
  black_metal: { color: '#1b1c1e', opacity: 1, roughness: 0.42, metalness: 0 },
  satin_nickel: { color: '#b8b6b0', opacity: 1, roughness: 0.35, metalness: 1 },
  mirror: { color: '#fafbfc', opacity: 1, roughness: 0.03, metalness: 1 },
};

export const builtinAlphaMode = id => BUILTIN_LOOKS[id].alphaTest > 0 ? 'cutout' : BUILTIN_LOOKS[id].transparent ? 'blend' : 'opaque';

export function keepLookMaterialApart({ builtIn, role, ref, entry }) {
  return role === 'granite' || ref?.pattern === 'lattice'
    || (Object.hasOwn(BUILTIN_LOOKS, builtIn)
      ? builtIn === 'mirror' || builtinAlphaMode(builtIn) !== 'opaque'
      : ['blend','cutout'].includes(entry?.params?.alpha_mode));
}
