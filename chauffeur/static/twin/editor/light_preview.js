import * as THREE from 'three';
import { FT } from '../twin_light_math.js';
import { resolveEmitters } from '../live/emitters.js';
import { createRealLights } from '../live/real_lights.js';
import { createFixtureGlow } from '../live/fixture_glow.js';
import { screenColour } from '../own_glow.js';

// An editor-only sink for the shared live lighting primitives. No transport,
// saved preferences, bake ownership or plan mutations belong here.
export function mountLightPreview(view, { getPlan, getLayout, signal }) {
  const switches = new Set(), listeners = new Set(), glows = new Map(), originals = new Map();
  let available = new Set(), entities = new Map(), lamps = [], materials = new Map(), geometries = new Map();
  let rig = null, stopped = false, ready = false, contentKey = null, lastCandidates = null, lastCamera = null;
  let excess = [], revision = 0;
  let warming = Promise.resolve();
  const gain = view.emitterGain ?? 1;
  const notify = () => { for (const fn of listeners) fn(); };
  const owner = e => e.model_fixture_id || e.fixture_id;
  const isAll = () => available.size > 0 && [...available].every(id => switches.has(id));
  function restore(material) {
    const old = originals.get(material);
    if (!old) return;
    material.emissive.copy(old.color); material.emissiveIntensity = old.intensity;
    originals.delete(material);
  }
  function bindMaterials() {
    for (const material of [...originals.keys()]) restore(material);
    materials = new Map();
    geometries = new Map();
    view.scene.traverse(mesh => {
      for (const material of [].concat(mesh.material || [])) {
        if (!material.emissive) continue;
        if (material.userData?.ownGlow) {
          if (!geometries.has(material)) geometries.set(material, new Set());
          geometries.get(material).add(mesh.geometry);
        }
        for (const id of material.userData?.fixtureModelGlowIds || [material.userData?.fixtureModelGlow]) if (id) {
          if (!materials.has(id)) materials.set(id, new Set());
          materials.get(id).add(material);
        }
      }
    });
    for (const lamp of lamps) bindLamp(lamp);
  }
  function bindLamp(lamp) {
    lamp.materials = new Set([...(materials.get(lamp.key) || []), ...(materials.get(owner(lamp.emitter)) || [])]);
    lamp.screenMaterial = [...lamp.materials].find(material => material.userData?.ownGlow);
    lamp.screenGeometry = [...(geometries.get(lamp.screenMaterial) || [])];
    return lamp;
  }
  function pool() {
    if (rig) return;
    rig = createRealLights(view, { tier: view.tier, fixtures: true });
    if (typeof view.renderer3?.compileAsync !== 'function') { ready = true; return; }
    const pending = [];
    rig.show(true);
    try { rig.warm(() => pending.push(view.renderer3.compileAsync(view.scene, view.camera))); }
    catch { /* A renderer without async compilation can still render normally. */ }
    finally { rig.show(false); }
    warming = Promise.allSettled(pending).then(() => {
      if (stopped) return;
      ready = true; rig.show(switches.size > 0); lastCandidates = null; frame();
    });
  }
  function resolve() {
    const plan = getPlan() || {}, layout = getLayout() || {};
    const states = Object.fromEntries([...entities].filter(([id]) => switches.has(id))
      .map(([, entity]) => [entity, { state: 'on', attributes: { brightness: 255 } }]));
    lamps = switches.size ? resolveEmitters(layout, states, plan, { firePits: false })
      .filter(e => switches.has(owner(e)) && !e.fire_pit && !e.fire_effect)
      .map(emitter => {
        const position = new THREE.Vector3(...emitter.position);
        return bindLamp({ emitter, key: emitter.fixture_id, position, distance: emitter.range * FT,
          marker: { ...emitter, at: [position.x / FT, -position.z / FT, position.y / FT] },
          intensity: emitter.on ? emitter.brightness * (emitter.intensityScale ?? 1) : 0,
          rgb: emitter.rgb, palette: emitter.palette });
      }) : [];
    const keys = new Set(lamps.filter(lamp => ['line', 'area'].includes(lamp.emitter.shape)).map(lamp => lamp.key));
    for (const [key, row] of glows) if (!keys.has(key)) { row.glow.stop(); glows.delete(key); }
    for (const lamp of lamps) if (['line', 'area'].includes(lamp.emitter.shape)) {
      const key = JSON.stringify(lamp.emitter), old = glows.get(lamp.key);
      if (old?.key !== key) {
        old?.glow.stop();
        glows.set(lamp.key, { key, glow: createFixtureGlow(view.scene, lamp.emitter, gain) });
      }
    }
    revision++; lastCandidates = null;
  }
  function frame() {
    if (stopped || !rig || !switches.size) return;
    // Retry unloaded textures before the idle-camera fast path; successful samples are cached.
    for (const lamp of lamps) if (lamp.emitter.glow_part && !lamp.emitter.explicitColour) {
      const rgb = lamp.screenMaterial ? screenColour(lamp.screenMaterial, lamp.screenGeometry) : lamp.emitter.rgb;
      if (rgb.some((v, i) => v !== lamp.rgb[i])) { lamp.rgb = rgb; revision++; }
    }
    const visible = lamps.filter(lamp => lamp.intensity > 0 &&
      view.groups?.levels?.[`${lamp.marker.building}:${lamp.marker.level}`]?.visible !== false);
    const key = `${revision}|${visible.map(lamp => lamp.key).join('|')}`;
    const p = view.camera.position, camera = [p.x / FT, -p.z / FT, p.y / FT];
    if (key === lastCandidates && lastCamera && Math.hypot(...camera.map((v, i) => v - lastCamera[i])) <= .5) return;
    lastCandidates = key; lastCamera = camera;
    // Even a fresh baked fixture needs a real light: editor materials have no lightmaps.
    const selected = rig.update(visible.map(lamp => ({ device: lamp.key, at: lamp.marker.at, ...lamp })), camera, []);
    rig.show(ready);
    const lit = new Set(visible.filter(lamp => selected.has(lamp.key)).map(lamp => owner(lamp.emitter)));
    const next = [...new Set(visible.map(lamp => owner(lamp.emitter)))].filter(id => !lit.has(id));
    const touched = new Set();
    for (const lamp of lamps) {
      const shown = visible.includes(lamp);
      glows.get(lamp.key)?.glow.update(lamp.rgb, lamp.intensity, shown, lamp.palette);
      if (!shown) continue;
      for (const material of lamp.materials) {
        if (!originals.has(material)) originals.set(material, { color: material.emissive.clone(), intensity: material.emissiveIntensity });
        const rgb = material.userData.ownGlow && !lamp.emitter.explicitColour ? [255, 255, 255] : lamp.rgb;
        material.emissive.setRGB(...rgb.map(v => v / 255), THREE.SRGBColorSpace);
        material.emissiveIntensity = lamp.intensity * (material.userData.ownGlow ? 1 : gain);
        touched.add(material);
      }
    }
    for (const material of [...originals.keys()]) if (!touched.has(material)) restore(material);
    if (JSON.stringify(excess) !== JSON.stringify(next)) { excess = next; notify(); }
  }
  function sync() {
    if (switches.size) {
      // The first switch after an idle stretch binds the scene as it is now.
      if (contentKey === null) { contentKey = keyOf(getLayout() || {}, getPlan() || {}); bindMaterials(); }
      pool(); view.frameSteps.add(frame);
    }
    else {
      view.frameSteps.delete(frame); rig?.show(false); rig?.update([], [0, 0, 0], []);
      for (const material of [...originals.keys()]) restore(material);
      excess = [];
    }
    resolve(); frame(); notify();
  }
  const keyOf = (layout, plan) => JSON.stringify([layout.light_fixtures, layout.light_fixtures_meta, plan.buildings, plan.site]);
  function refresh() {
    if (stopped) return;
    const layout = getLayout() || {}, plan = getPlan() || {};
    entities = new Map(Object.entries(layout.light_fixtures || {}).flatMap(([entity, rows]) => rows
      .filter(f => ['point', 'spot', 'line', 'area', 'model'].includes(f.shape) && !f.fire_pit && !f.fire_effect)
      .map(f => [f.id, entity])));
    available = new Set(entities.keys());
    // Nothing previewed: edits pay only for the fixture list above.
    if (!switches.size) { contentKey = null; return; }
    // Placement references include hosts, terrain and model frames. Ignore round,
    // selection and other editor bookkeeping that cannot change a fixture.
    const key = keyOf(layout, plan);
    if (key === contentKey) return;
    contentKey = key;
    for (const id of switches) if (!available.has(id)) switches.delete(id);
    bindMaterials(); sync();
  }
  function rebuilt() { if (!switches.size) return; bindMaterials(); lastCandidates = null; frame(); }
  const host = view.renderer3?.domElement?.parentElement;
  host?.addEventListener('twinrebuilt', rebuilt);
  host?.addEventListener('twinyardrebuilt', rebuilt);
  view.scene.addEventListener('twinfixturemodelsrebuilt', rebuilt);
  function stop() {
    if (stopped) return;
    stopped = true; view.frameSteps.delete(frame);
    rig?.stop(); for (const row of glows.values()) row.glow.stop(); glows.clear();
    for (const material of [...originals.keys()]) restore(material);
    switches.clear(); lamps = []; excess = [];
    host?.removeEventListener('twinrebuilt', rebuilt);
    host?.removeEventListener('twinyardrebuilt', rebuilt);
    view.scene.removeEventListener('twinfixturemodelsrebuilt', rebuilt);
    signal?.removeEventListener('abort', stop); notify(); listeners.clear();
  }
  const api = {
    set(id, on) {
      if (stopped) return;
      refresh();
      if (!available.has(id) || switches.has(id) === !!on) return;
      if (on) switches.add(id); else switches.delete(id);
      sync();
    },
    all(on) {
      if (stopped) return;
      refresh(); switches.clear(); if (on) for (const id of available) switches.add(id); sync();
    },
    on: id => switches.has(id), isAll, overflow: () => [...excess], refresh, stop, whenReady: () => warming,
    onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  };
  if (signal?.aborted) stop(); else { signal?.addEventListener('abort', stop, { once: true }); refresh(); }
  return api;
}
