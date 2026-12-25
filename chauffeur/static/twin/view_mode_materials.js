import * as THREE from 'three';
import { EDITOR_LAYER, GIZMO_LAYER } from './view_modes.js';
import { PICK_LAYER } from './twin_generator.js';
import { SOURCE_LAYER } from './fixture_models.js';

const WIREFRAME_COLOR = 0xc8d0d8;
const LITWIRE_COLOR = 0x161c24;
const LITWIRE_OPACITY = 0.58;
const CLAY_LINEAR = 0.5;
const CLAY_ROUGHNESS = 0.8;

const LITWIRE_PROJECT_VERTEX = `
vec4 mvPosition = vec4( transformed, 1.0 );
#ifdef USE_BATCHING
  mvPosition = batchingMatrix * mvPosition;
#endif
#ifdef USE_INSTANCING
  mvPosition = instanceMatrix * mvPosition;
#endif
mvPosition = modelViewMatrix * mvPosition;
if ( projectionMatrix[3][3] > 0.5 ) {
  mvPosition.z += 0.025;
} else {
  float lwDist = max( -mvPosition.z, 1e-4 );
  float lwBias = min( lwDist * 0.0018, 0.045 );
  mvPosition.xyz *= max( 0.0, 1.0 - lwBias / lwDist );
}
gl_Position = projectionMatrix * mvPosition;`;

const CLAY_CUTOUT_MAP_FRAGMENT = `
#ifdef USE_MAP
  diffuseColor.a *= texture2D( map, vMapUv ).a;
#endif`;

function patchLitWireBias(shader) {
  if (!shader.vertexShader.includes('#include <project_vertex>')) {
    throw new Error('Lit wireframe shader missing project_vertex anchor');
  }
  shader.vertexShader = shader.vertexShader.replace('#include <project_vertex>', LITWIRE_PROJECT_VERTEX);
}

function patchClayCutoutMap(shader) {
  if (!shader.fragmentShader.includes('#include <map_fragment>')) {
    throw new Error('Clay cutout shader missing map_fragment anchor');
  }
  shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>', CLAY_CUTOUT_MAP_FRAGMENT);
}

export function patchLeafyCardAtlas(shader) {
  const anchor = '#include <uv_vertex>';
  if (!shader.vertexShader.includes(anchor)) {
    throw new Error('Plant card atlas shader missing uv_vertex anchor');
  }
  shader.vertexShader = shader.vertexShader.replace(anchor, `${anchor}
#ifdef USE_MAP
  vMapUv.x *= 0.5;
#endif`);
}

export function shouldSkipModeObject(object) {
  if (!object?.isMesh || !object.material) return true;
  return object.layers.mask === (1 << EDITOR_LAYER)
    || object.layers.isEnabled(EDITOR_LAYER)
    || object.layers.isEnabled(GIZMO_LAYER)
    || object.layers.isEnabled(PICK_LAYER)
    || object.layers.isEnabled(SOURCE_LAYER);
}

export function sameMaterialSlots(a, b) {
  return a === b || (Array.isArray(a) && Array.isArray(b)
    && a.length === b.length && a.every((m, i) => m === b[i]));
}

// Per-material swap for editor view modes (wireframe, litwire, clay).
// Follows unlit.js's apply/restore/dispose contract: objects on EDITOR_LAYER
// and pick/source proxies are never touched, and restore() always returns
// the exact original material references and shadow flags.
export function createModeMaterials() {
  const swapped = new Map();
  const shared = { wireframe: new Map(), litwire: new Map(), clay: new Map() };
  const perSource = { wireframe: new Map(), litwire: new Map(), clay: new Map() };
  let activeMode = null;

  function makeWireframe(side, { litwire = false, hook = null, uniforms = null, fade = null, plantWind = null } = {}) {
    const material = new THREE.MeshBasicMaterial({
      name: litwire ? 'mode:litwire' : 'mode:wireframe',
      color: litwire ? LITWIRE_COLOR : WIREFRAME_COLOR,
      wireframe: true,
      fog: false,
      toneMapped: false,
      side,
      ...(litwire ? {
        transparent: true,
        opacity: fade ? LITWIRE_OPACITY * fade.opacity : LITWIRE_OPACITY,
        depthTest: true,
        depthWrite: false,
      } : fade ? {
        transparent: true,
        opacity: fade.opacity,
        depthWrite: false,
      } : {}),
    });
    if (litwire && hook) {
      material.onBeforeCompile = (shader, renderer) => { hook.hook(shader, renderer); patchLitWireBias(shader); };
      material.customProgramCacheKey = () => `${hook.key()}|litwire-bias-1`;
    } else if (litwire) {
      material.onBeforeCompile = shader => patchLitWireBias(shader);
      material.customProgramCacheKey = () => 'mode-litwire-bias-1';
    } else if (hook) {
      material.onBeforeCompile = hook.hook;
      material.customProgramCacheKey = hook.key;
    }
    if (uniforms) material.uniforms = uniforms;
    if (fade) material.userData.styledFade = true;
    if (plantWind) material.userData.plantWind = plantWind;
    return material;
  }

  function makeClay(side, { alphaTest = 0, alphaMap = null, map = null, hook = null, uniforms = null, fade = null, plantWind = null, cardAtlas = false } = {}) {
    const cutout = alphaTest > 0;
    const material = new THREE.MeshStandardMaterial({
      name: 'mode:clay',
      color: new THREE.Color().setRGB(CLAY_LINEAR, CLAY_LINEAR, CLAY_LINEAR),
      roughness: CLAY_ROUGHNESS,
      metalness: 0,
      fog: true,
      side,
      transparent: !!fade,
      opacity: fade ? fade.opacity : 1,
      depthWrite: !fade,
      depthTest: true,
      alphaTest: cutout ? alphaTest : 0,
      alphaMap: cutout ? alphaMap : null,
      map: cutout ? map : null,
    });
    if (cutout) {
      material.onBeforeCompile = (shader, renderer) => {
        hook?.hook(shader, renderer);
        if (cardAtlas) patchLeafyCardAtlas(shader);
        patchClayCutoutMap(shader);
      };
      material.customProgramCacheKey = () => {
        const key = hook ? `${hook.key()}|clay-cutout-map-1` : 'mode-clay-cutout-map-1';
        return cardAtlas ? `${key}|clay-leafy-atlas-1` : key;
      };
    } else if (hook) {
      material.onBeforeCompile = hook.hook;
      material.customProgramCacheKey = hook.key;
    }
    if (uniforms) material.uniforms = uniforms;
    if (fade) material.userData.styledFade = true;
    if (plantWind) material.userData.plantWind = plantWind;
    return material;
  }

  function sharedFor(mode, side) {
    const pool = shared[mode];
    if (!pool.has(side)) {
      pool.set(side, mode === 'clay' ? makeClay(side) : makeWireframe(side, { litwire: mode === 'litwire' }));
    }
    return pool.get(side);
  }

  function needsPerSource(source, mode) {
    if (!source) return false;
    if (source.uniforms) return true;
    if (source.userData?.styledFade) return true;
    if (mode === 'clay') {
      return (source.alphaTest > 0) || !!source.userData?.clayHook || !!source.userData?.plantWind;
    }
    return !!source.userData?.wireHook || (mode === 'litwire' && !!source.userData?.plantWind);
  }

  function syncPerSource(record, source, mode) {
    const target = record.material;
    let changed = false;
    if (target.side !== source.side) { target.side = source.side; changed = true; }
    if (source.userData?.styledFade) {
      const nextOpacity = mode === 'litwire' ? LITWIRE_OPACITY * source.opacity : source.opacity;
      if (target.opacity !== nextOpacity) { target.opacity = nextOpacity; }
    }
    if (mode === 'clay' && source.alphaTest > 0) {
      if (target.alphaTest !== source.alphaTest) { target.alphaTest = source.alphaTest; changed = true; }
      const nextAlphaMap = source.alphaMap || null;
      if (target.alphaMap !== nextAlphaMap) { target.alphaMap = nextAlphaMap; changed = true; }
      const nextMap = source.map || null;
      if (target.map !== nextMap) { target.map = nextMap; changed = true; }
    }
    if (changed) target.needsUpdate = true;
    return target;
  }

  function replacement(source, mode) {
    if (!source) return source;
    const side = source.side ?? THREE.FrontSide;
    if (!needsPerSource(source, mode)) return sharedFor(mode, side);
    const cache = perSource[mode];
    let record = cache.get(source);
    if (!record) {
      const fade = source.userData?.styledFade ? { opacity: source.opacity } : null;
      const plantWind = source.userData?.plantWind || null;
      const material = mode === 'clay'
        ? makeClay(side, {
          alphaTest: source.alphaTest || 0,
          alphaMap: source.alphaMap || null,
          map: source.map || null,
          hook: source.userData?.clayHook || null,
          uniforms: source.uniforms || null,
          fade,
          plantWind,
          cardAtlas: source.userData?.seasonCardAtlas > 0,
        })
        : makeWireframe(side, {
          litwire: mode === 'litwire',
          hook: source.userData?.wireHook || null,
          uniforms: source.uniforms || null,
          fade,
          plantWind: mode === 'litwire' ? plantWind : null,
        });
      const dispose = () => {
        material.dispose();
        source.removeEventListener('dispose', dispose);
        cache.delete(source);
      };
      source.addEventListener('dispose', dispose);
      record = { material, dispose };
      cache.set(source, record);
    }
    return syncPerSource(record, source, mode);
  }

  function restore() {
    for (const [object, record] of swapped) {
      if (object.material === record.next) object.material = record.source;
      if (record.shadowCleared) {
        object.castShadow = record.cast;
        object.receiveShadow = record.receive;
      }
    }
    swapped.clear();
    activeMode = null;
  }

  return {
    apply(root, mode) {
      if (mode !== 'wireframe' && mode !== 'litwire' && mode !== 'clay') {
        restore();
        return;
      }
      if (activeMode && activeMode !== mode) restore();
      activeMode = mode;
      const refreshed = new Map();
      const sync = source => {
        if (!refreshed.has(source)) refreshed.set(source, replacement(source, mode));
        return refreshed.get(source);
      };
      const clearShadows = mode === 'wireframe';
      root?.traverse?.(object => {
        if (shouldSkipModeObject(object)) return;
        const previous = swapped.get(object);
        if (previous && object.material === previous.next) {
          if (Array.isArray(previous.source)) previous.source.forEach(sync);
          else sync(previous.source);
          return;
        }
        const source = object.material;
        const next = Array.isArray(source) ? source.map(sync) : sync(source);
        swapped.set(object, {
          source,
          next,
          cast: previous?.cast ?? object.castShadow,
          receive: previous?.receive ?? object.receiveShadow,
          shadowCleared: clearShadows,
        });
        object.material = next;
        if (clearShadows) object.castShadow = object.receiveShadow = false;
      });
    },
    replacement,
    sourceOf(object) {
      const record = swapped.get(object);
      return record && object.material === record.next ? record.source : null;
    },
    replaceSource(object, expected, next) {
      const record = swapped.get(object);
      if (!record || !activeMode || object.material !== record.next) return false;
      if (!sameMaterialSlots(record.source, expected)) return false;
      const displayed = Array.isArray(next)
        ? next.map(source => replacement(source, activeMode))
        : replacement(next, activeMode);
      record.source = next;
      record.next = displayed;
      object.material = displayed;
      return true;
    },
    mode() { return activeMode; },
    restore,
    dispose() {
      restore();
      for (const pool of Object.values(shared)) {
        for (const material of pool.values()) material.dispose();
        pool.clear();
      }
      for (const cache of Object.values(perSource)) {
        for (const record of [...cache.values()]) record.dispose();
        cache.clear();
      }
    },
  };
}
