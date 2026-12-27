"""Contract tests for Argyle character directions under Node + vendored three.js r187.

Covers:
  - Mochi and Lantern (unchanged Task 13 contract)
  - Drop v2 (Task 14 contract):
      * baked binary loads, <= 150 KB, matches fresh bake byte-for-byte
      * build(THREE, { dark, look, mesh }) + new interface (anchors, setLook,
        setState, setLevel, warm, pose, update, dispose)
      * all 7 states pure through pose()
      * rapid setState() changes (every 200 ms) keep every transform & uniform
        finite and continuous (bounded per-frame change, no popping)
      * setLook() accepts missing/partial keys without changing shader sources
        or compiling a new program; tip=false hides tip mesh
      * anchors (hat, glasses, scarf) follow the body through every state
      * budgets (draws <= 6, triangles <= 15k, programs <= 2, textures <= 4,
        download <= 250 KB raw)
      * dispose() releases every geometry, material, and texture

Run from chauffeur/ with HA_BASE_URL unset:
  python tests/test_argyle_character.py
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DRIVER = r'''
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const config = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const { root } = config;
const fileUrl = p => pathToFileURL(root + '/' + p).href;

const THREE = await import(fileUrl('static/vendor/three-r187/three.module.js'));

const POSES = ['idle', 'listening', 'thinking', 'speaking', 'done', 'couldnt', 'asking'];
const MAX_DRAWS = 6;
const MAX_TRIANGLES = 15000;
const MAX_PROGRAMS = 2;
const MAX_TEXTURES = 4;
const MAX_EXTRA_BYTES = 250 * 1024;
const MAX_BAKED_BYTES = 150 * 1024;

function snapshot(rootObj) {
  rootObj.updateMatrixWorld(true);
  const out = [];
  rootObj.traverse((obj) => {
    const entry = {
      name: obj.name || '',
      type: obj.type,
      pos: obj.position.toArray(),
      rot: [obj.rotation.x, obj.rotation.y, obj.rotation.z],
      scale: obj.scale.toArray(),
      visible: obj.visible,
    };
    if (obj.material && obj.material.uniforms) {
      const u = {};
      for (const [k, v] of Object.entries(obj.material.uniforms)) {
        const val = v && v.value;
        if (typeof val === 'number' || typeof val === 'boolean' || typeof val === 'string') {
          u[k] = val;
        } else if (val && typeof val.toArray === 'function') {
          u[k] = val.toArray();
        }
      }
      entry.uniforms = u;
    }
    out.push(entry);
  });
  return JSON.stringify(out);
}

function assertAllFinite(rootObj, label) {
  rootObj.updateMatrixWorld(true);
  rootObj.traverse((obj) => {
    for (const v of obj.position.toArray()) assert.ok(Number.isFinite(v), `${label}: non-finite pos on ${obj.name}`);
    for (const v of obj.scale.toArray()) assert.ok(Number.isFinite(v), `${label}: non-finite scale on ${obj.name}`);
    assert.ok(Number.isFinite(obj.rotation.x) && Number.isFinite(obj.rotation.y) && Number.isFinite(obj.rotation.z),
      `${label}: non-finite rot on ${obj.name}`);
    for (const v of obj.matrixWorld.elements) assert.ok(Number.isFinite(v), `${label}: non-finite matrixWorld on ${obj.name}`);
    if (obj.material && obj.material.uniforms) {
      for (const [k, u] of Object.entries(obj.material.uniforms)) {
        const val = u && u.value;
        if (typeof val === 'number') assert.ok(Number.isFinite(val), `${label}: non-finite uniform ${k}`);
        else if (val && typeof val.toArray === 'function') {
          for (const n of val.toArray()) assert.ok(Number.isFinite(n), `${label}: non-finite vec uniform ${k}`);
        }
      }
    }
  });
}

function collectResources(rootObj, label) {
  const meshes = [];
  const geos = new Set();
  const mats = new Set();
  const texs = new Set();
  const programs = new Set();
  let texUnits = 0;
  let triangles = 0;

  rootObj.traverse((obj) => {
    if (!obj.isMesh) return;
    meshes.push(obj);
    assert.ok(obj.geometry, `${label}: mesh has geometry`);
    geos.add(obj.geometry);
    const idx = obj.geometry.index;
    const pos = obj.geometry.attributes.position;
    assert.ok(pos && pos.count > 0, `${label}: geometry has vertices`);
    triangles += (idx ? idx.count : pos.count) / 3;
    const matList = Array.isArray(obj.material) ? obj.material : [obj.material];
    for (const m of matList) {
      assert.ok(m, `${label}: mesh has material`);
      mats.add(m);
      if (m.isShaderMaterial) {
        programs.add(`${m.vertexShader}\n---\n${m.fragmentShader}`);
        for (const u of Object.values(m.uniforms || {})) {
          if (u && u.value && u.value.isTexture) {
            texs.add(u.value);
            texUnits++;
          }
        }
      } else {
        programs.add(m.type);
      }
    }
  });

  // Deduplicate texture unit count per unique shader material
  let uniqueTexUnits = 0;
  for (const m of mats) {
    if (m.isShaderMaterial && m.uniforms) {
      for (const u of Object.values(m.uniforms)) {
        if (u && u.value && u.value.isTexture) uniqueTexUnits++;
      }
    }
  }

  return { meshes, geos, mats, texs, programs, texUnits: uniqueTexUnits, triangles };
}

function verifyDispose(ch, res, label) {
  const disposedGeos = new Set();
  const disposedMats = new Set();
  const disposedTexs = new Set();
  for (const g of res.geos) {
    const orig = g.dispose.bind(g);
    g.dispose = () => { disposedGeos.add(g); return orig(); };
  }
  for (const m of res.mats) {
    const orig = m.dispose.bind(m);
    m.dispose = () => { disposedMats.add(m); return orig(); };
  }
  for (const t of res.texs) {
    const orig = t.dispose.bind(t);
    t.dispose = () => { disposedTexs.add(t); return orig(); };
  }
  ch.dispose();
  assert.equal(disposedGeos.size, res.geos.size,
    `${label}: dispose() released ${disposedGeos.size}/${res.geos.size} geometries`);
  assert.equal(disposedMats.size, res.mats.size,
    `${label}: dispose() released ${disposedMats.size}/${res.mats.size} materials`);
  assert.equal(disposedTexs.size, res.texs.size,
    `${label}: dispose() released ${disposedTexs.size}/${res.texs.size} textures`);
}

const commonSize = readFileSync(root + '/tools/argyle_character/common.js').length;

// ---------------------------------------------------------------------------
// 1. Drop v2: Baked Mesh Determinism, Size, Full Task 14 Interface & Continuity
// ---------------------------------------------------------------------------
{
  const dropJsPath = root + '/static/argyle_character.js';
  const dropBinPath = root + '/static/argyle_character.mesh.bin';
  const dropJsSize = readFileSync(dropJsPath).length;
  const bakedDisk = new Uint8Array(readFileSync(dropBinPath));

  assert.ok(
    bakedDisk.byteLength > 1000 && bakedDisk.byteLength <= MAX_BAKED_BYTES,
    `drop: baked mesh ${bakedDisk.byteLength} bytes must be within 1..${MAX_BAKED_BYTES}`,
  );
  assert.ok(
    dropJsSize + bakedDisk.byteLength <= MAX_EXTRA_BYTES,
    `drop: raw bundle ${dropJsSize + bakedDisk.byteLength} exceeds ${MAX_EXTRA_BYTES} bytes`,
  );

  // Fresh deterministic bake must match argyle_character.mesh.bin byte-for-byte
  const baker = await import(fileUrl('tools/argyle_character/bake.mjs'));
  const fresh = baker.bakeDropBinary();
  assert.equal(fresh.bytes.byteLength, bakedDisk.byteLength, 'drop: fresh bake byte length differs from argyle_character.mesh.bin');
  let diffAt = -1;
  for (let i = 0; i < bakedDisk.length; i++) {
    if (fresh.bytes[i] !== bakedDisk[i]) { diffAt = i; break; }
  }
  assert.equal(diffAt, -1, `drop: fresh bake differs from argyle_character.mesh.bin at byte ${diffAt}`);

  // Verify static/argyle_character.js is Drop alone: no SDF mesher, no common.js, no Mochi/Lantern
  const dropSrc = readFileSync(dropJsPath, 'utf8');
  assert.ok(!dropSrc.includes('buildSdfMesh'), 'argyle_character.js must not import or run buildSdfMesh');
  assert.ok(!dropSrc.includes('common.js'), 'argyle_character.js must be self-contained without common.js');
  assert.ok(!/mochi|lantern/i.test(dropSrc), 'argyle_character.js must not contain Mochi or Lantern code');

  const dropMod = await import(fileUrl('static/argyle_character.js'));
  assert.equal(typeof dropMod.build, 'function', 'drop: exports build');
  assert.equal(typeof dropMod.decodeMesh, 'function', 'drop: exports decodeMesh');

  // Verify decode speed is fast (well under 50 ms budget)
  const d0 = performance.now();
  const decoded = dropMod.decodeMesh(bakedDisk);
  const decodeMs = performance.now() - d0;
  assert.ok(decodeMs < 50, `drop: decodeMesh took ${decodeMs.toFixed(2)} ms (> 50 ms budget)`);

  for (const dark of [false, true]) {
    const ch = dropMod.build(THREE, { dark, mesh: bakedDisk });
    assert.ok(ch.root instanceof THREE.Group, 'drop: root is THREE.Group');
    assert.equal(typeof ch.setDark, 'function', 'drop: has setDark');
    assert.equal(typeof ch.setLook, 'function', 'drop: has setLook');
    assert.equal(typeof ch.setState, 'function', 'drop: has setState');
    assert.equal(typeof ch.setLevel, 'function', 'drop: has setLevel');
    assert.equal(typeof ch.pose, 'function', 'drop: has pose');
    assert.equal(typeof ch.update, 'function', 'drop: has update');
    assert.equal(typeof ch.warm, 'function', 'drop: has warm');
    assert.equal(typeof ch.dispose, 'function', 'drop: has dispose');
    assert.ok(ch.anchors && ch.anchors.hat instanceof THREE.Object3D, 'drop: anchors.hat is Object3D');
    assert.ok(ch.anchors.glasses instanceof THREE.Object3D, 'drop: anchors.glasses is Object3D');
    assert.ok(ch.anchors.scarf instanceof THREE.Object3D, 'drop: anchors.scarf is Object3D');

    // warm() returns a Promise and calls compileAsync when available
    let compiledAsync = false;
    const mockRenderer = {
      async compileAsync(target, cam) {
        assert.ok(target && cam, 'drop: warm passes target and camera to compileAsync');
        compiledAsync = true;
      },
    };
    const pWarm = ch.warm(mockRenderer, new THREE.PerspectiveCamera());
    assert.ok(pWarm && typeof pWarm.then === 'function', 'drop: warm() returns a Promise');
    await pWarm;
    assert.ok(compiledAsync, 'drop: warm() uses renderer.compileAsync');

    // Budgets
    ch.pose('idle', 0, 0);
    ch.root.updateMatrixWorld(true);
    const res = collectResources(ch.root, 'drop');
    assert.ok(res.meshes.length >= 1 && res.meshes.length <= MAX_DRAWS,
      `drop: draws ${res.meshes.length} outside 1..${MAX_DRAWS}`);
    assert.ok(res.triangles > 200 && res.triangles <= MAX_TRIANGLES,
      `drop: triangles ${res.triangles} outside 200..${MAX_TRIANGLES}`);
    assert.ok(res.programs.size >= 1 && res.programs.size <= MAX_PROGRAMS,
      `drop: programs ${res.programs.size} exceeds ${MAX_PROGRAMS}`);
    assert.ok(res.texUnits <= MAX_TEXTURES,
      `drop: texture units ${res.texUnits} exceeds ${MAX_TEXTURES}`);

    // Ground standing & ~1 unit tall
    const box = new THREE.Box3().setFromObject(ch.root);
    assert.ok(box.min.y >= -0.006 && box.min.y <= 0.006,
      `drop (dark=${dark}): minY=${box.min.y.toFixed(4)} must stand on y = 0`);
    const height = box.max.y - box.min.y;
    assert.ok(height >= 0.85 && height <= 1.15,
      `drop (dark=${dark}): height=${height.toFixed(4)} must be ~1 unit`);

    // Pure pose() across ALL 7 states
    const stateSnaps = {};
    for (const s of POSES) {
      ch.pose(s, 0.42, s === 'speaking' ? 0.75 : 0.25);
      assertAllFinite(ch.root, `drop pose ${s}`);
      stateSnaps[s] = snapshot(ch.root);
    }
    // Re-checking in reverse order gives byte-identical snapshots
    for (const s of [...POSES].reverse()) {
      ch.pose(s, 0.42, s === 'speaking' ? 0.75 : 0.25);
      assert.equal(snapshot(ch.root), stateSnaps[s], `drop: pose('${s}') must be pure`);
    }
    // Distinct states produce distinct outputs
    assert.notEqual(stateSnaps.listening, stateSnaps.asking, 'drop: asking must differ from listening');
    assert.notEqual(stateSnaps.speaking, stateSnaps.idle, 'drop: speaking must differ from idle');
    assert.notEqual(stateSnaps.thinking, stateSnaps.idle, 'drop: thinking must differ from idle');
    assert.notEqual(stateSnaps.done, stateSnaps.idle, 'drop: done must differ from idle');
    assert.notEqual(stateSnaps.couldnt, stateSnaps.idle, 'drop: couldnt must differ from idle');

    // setLook(): accepts missing/partial keys, updates uniforms without changing shader program source
    const programsBefore = [...res.programs].join('\n===\n');
    ch.setLook();
    ch.setLook({});
    ch.setLook({ tint: '#3aa89d' });
    ch.setLook({ milk: '#dcfff8', finish: 0.9 });
    ch.setLook({ iris: '#2758d4', eyeShape: 'almond' });
    const tipMesh = ch.root.getObjectByName('drop_tip');
    assert.ok(tipMesh, 'drop: tip is its own named mesh');
    assert.equal(tipMesh.visible, true, 'drop: tip visible by default');
    ch.setLook({ tip: false });
    assert.equal(tipMesh.visible, false, 'drop: tip=false hides tip mesh');
    ch.setLook({ tip: true });
    assert.equal(tipMesh.visible, true, 'drop: tip=true restores tip mesh');
    const resAfterLook = collectResources(ch.root, 'drop-after-look');
    assert.equal([...resAfterLook.programs].join('\n===\n'), programsBefore,
      'drop: setLook must not alter shader programs');

    // Anchors follow the body through every state (checked against bodyRig transform & movement!)
    const bodyRig = ch.root.getObjectByName('drop_body_rig');
    assert.ok(bodyRig, 'drop: has drop_body_rig');
    const anchorIdlePos = {};
    ch.pose('idle', 0, 0);
    ch.root.updateMatrixWorld(true);
    for (const k of ['hat', 'glasses', 'scarf']) {
      anchorIdlePos[k] = new THREE.Vector3();
      ch.anchors[k].getWorldPosition(anchorIdlePos[k]);
    }
    for (const s of ['done', 'asking', 'couldnt', 'thinking', 'listening']) {
      const tVal = s === 'done' ? 0.40 : s === 'couldnt' ? 1.1 : 0.40;
      ch.pose(s, tVal, 0.5);
      ch.root.updateMatrixWorld(true);
      let moved = false;
      for (const k of ['hat', 'glasses', 'scarf']) {
        const wPos = new THREE.Vector3();
        ch.anchors[k].getWorldPosition(wPos);
        const expected = ch.anchors[k].position.clone().applyMatrix4(bodyRig.matrixWorld);
        assert.ok(wPos.distanceTo(expected) < 1e-5,
          `drop: anchor.${k} detached from bodyRig in state ${s}`);
        if (wPos.distanceTo(anchorIdlePos[k]) > 0.005) moved = true;
      }
      assert.ok(moved, `drop: anchors did not move with body in state ${s}`);
    }

    // Rapid setState changes every 200 ms: every transform & uniform stays finite & continuous!
    ch.pose('idle', 0, 0);
    const dt = 1 / 60;
    const rapidSeq = ['listening', 'thinking', 'speaking', 'done', 'asking', 'couldnt', 'idle', 'done', 'asking'];
    const prevAnchorPos = {};
    ch.root.updateMatrixWorld(true);
    for (const k of ['hat', 'glasses', 'scarf']) {
      prevAnchorPos[k] = new THREE.Vector3();
      ch.anchors[k].getWorldPosition(prevAnchorPos[k]);
    }
    let prevRot = [bodyRig.rotation.x, bodyRig.rotation.y, bodyRig.rotation.z];
    let prevScaleY = bodyRig.scale.y;
    let maxAnchorStep = 0;
    let maxRotStep = 0;
    let maxScaleStep = 0;

    for (let step = 0; step < rapidSeq.length * 12; step++) {
      if (step % 12 === 0) {
        // Every 12 frames at 60 fps = exactly 200 ms!
        const nextSt = rapidSeq[Math.floor(step / 12) % rapidSeq.length];
        ch.setState(nextSt);
        ch.setLevel(nextSt === 'speaking' ? 0.85 : 0.15);
      }
      ch.update(dt);
      assertAllFinite(ch.root, `drop rapid step ${step}`);

      for (const k of ['hat', 'glasses', 'scarf']) {
        const wp = new THREE.Vector3();
        ch.anchors[k].getWorldPosition(wp);
        const d = wp.distanceTo(prevAnchorPos[k]);
        if (d > maxAnchorStep) maxAnchorStep = d;
        prevAnchorPos[k].copy(wp);
      }
      const rNow = [bodyRig.rotation.x, bodyRig.rotation.y, bodyRig.rotation.z];
      const rd = Math.max(Math.abs(rNow[0] - prevRot[0]), Math.abs(rNow[1] - prevRot[1]), Math.abs(rNow[2] - prevRot[2]));
      if (rd > maxRotStep) maxRotStep = rd;
      prevRot = rNow;

      const sd = Math.abs(bodyRig.scale.y - prevScaleY);
      if (sd > maxScaleStep) maxScaleStep = sd;
      prevScaleY = bodyRig.scale.y;
    }

    // Bounded change per 1/60s frame proves smooth easing with zero popping!
    assert.ok(maxAnchorStep < 0.045, `drop: anchor jumped ${maxAnchorStep.toFixed(4)} in one 60fps frame`);
    assert.ok(maxRotStep < 0.055, `drop: rotation jumped ${maxRotStep.toFixed(4)} rad in one 60fps frame`);
    assert.ok(maxScaleStep < 0.045, `drop: scale jumped ${maxScaleStep.toFixed(4)} in one 60fps frame`);

    // Every frame of idle -> done -> idle and asking -> couldnt -> idle is bounded (anchors, rig & face uniforms)
    const bodyMat = ch.root.getObjectByName('drop_body').material;
    const vecDelta = (a, b) => Math.max(...a.map((v, idx) => Math.abs(v - b[idx])));
    for (const seq of [
      { init: 'idle', initT: 0.0, plan: [[0, 'done'], [58, 'idle']], total: 100, tag: 'idle-done-idle' },
      { init: 'asking', initT: 0.35, plan: [[0, 'couldnt'], [70, 'idle']], total: 105, tag: 'asking-couldnt-idle' },
    ]) {
      ch.pose(seq.init, seq.initT, 0);
      ch.root.updateMatrixWorld(true);
      let prevEye = bodyMat.uniforms.uEyePose.value.toArray();
      let prevFace = bodyMat.uniforms.uFacePose.value.toArray();
      let prevArm = bodyMat.uniforms.uArmPose.value.toArray();
      let prevHat = new THREE.Vector3();
      ch.anchors.hat.getWorldPosition(prevHat);
      for (let f = 0; f < seq.total; f++) {
        for (const [at, st] of seq.plan) {
          if (f === at) ch.setState(st);
        }
        ch.update(dt);
        assertAllFinite(ch.root, `drop ${seq.tag} frame ${f}`);
        const curEye = bodyMat.uniforms.uEyePose.value.toArray();
        const curFace = bodyMat.uniforms.uFacePose.value.toArray();
        const curArm = bodyMat.uniforms.uArmPose.value.toArray();
        const curHat = new THREE.Vector3();
        ch.anchors.hat.getWorldPosition(curHat);
        assert.ok(curHat.distanceTo(prevHat) < 0.045, `drop ${seq.tag} f=${f}: hat anchor jumped`);
        assert.ok(vecDelta(curEye, prevEye) < 0.25, `drop ${seq.tag} f=${f}: uEyePose jumped`);
        assert.ok(vecDelta(curFace, prevFace) < 0.25, `drop ${seq.tag} f=${f}: uFacePose jumped`);
        assert.ok(vecDelta(curArm, prevArm) < 0.30, `drop ${seq.tag} f=${f}: uArmPose jumped`);
        prevEye = curEye; prevFace = curFace; prevArm = curArm; prevHat = curHat;
      }
    }

    // Expressive contracts: warm rest smile, normal speech opening (0.3..0.6), sorry look down -> up, asking arm high
    ch.pose('idle', 0, 0);
    assert.ok(bodyMat.uniforms.uFacePose.value.w >= 0.45, 'drop: idle must have a warm visible resting smile');
    ch.pose('speaking', 0.35, 0.45);
    assert.ok(bodyMat.uniforms.uFacePose.value.z >= 0.50, 'drop: speaking must open clearly at normal speech level 0.45');
    ch.pose('couldnt', 0.40, 0);
    assert.ok(bodyMat.uniforms.uEyePose.value.w >= 0.70, 'drop: couldnt must activate sorry sympathy eyes');
    assert.ok(bodyMat.uniforms.uFacePose.value.w < 0, 'drop: couldnt mouth must curve down');
    assert.ok(bodyMat.uniforms.uMouthMeta.value.z >= 0.50, 'drop: couldnt mouth must wobble');
    assert.ok(bodyMat.uniforms.uFacePose.value.y < -0.25, 'drop: couldnt must look down first');
    ch.pose('couldnt', 1.25, 0);
    assert.ok(bodyMat.uniforms.uFacePose.value.y > 0.15, 'drop: couldnt must look up at viewer afterwards');
    ch.pose('asking', 0.35, 0);
    assert.ok(bodyMat.uniforms.uArmPose.value.x >= 1.20, 'drop: asking must raise arm high');

    // Tip base silhouette integrity: bottom tip ring must never protrude above the orb surface
    {
      const tipPart = decoded.parts.find((p) => p.matId === 2);
      const [ocx, ocy, ocz] = decoded.meta.orbCenter;
      const [orx, ory, orz] = decoded.meta.orbRadii;
      // First 17 vertices are ring j=0 (segR=16 -> 17 cols)
      for (let i = 0; i <= 16; i++) {
        const vx = tipPart.pos[i * 3], vy = tipPart.pos[i * 3 + 1], vz = tipPart.pos[i * 3 + 2];
        const u2 = ((vx - ocx) / orx) ** 2 + ((vz - ocz) / orz) ** 2;
        const orbTopY = ocy + ory * Math.sqrt(Math.max(1 - u2, 0));
        assert.ok(vy <= orbTopY + 0.002,
          `drop: tip base vertex ${i} protrudes above orb crown (${vy.toFixed(4)} > ${orbTopY.toFixed(4)})`);
      }
    }

    // setDark
    ch.pose('idle', 0, 0);
    const snapBeforeDark = snapshot(ch.root);
    ch.setDark(!dark);
    assert.notEqual(snapshot(ch.root), snapBeforeDark, 'drop: setDark must update uniforms');
    ch.setDark(dark);

    // dispose()
    verifyDispose(ch, res, 'drop');

    // Frame-sliced warm() + mid-warm dispose cancellation safety
    if (!dark) {
      let frameSlices = 0;
      const origSetTimeout = globalThis.setTimeout;
      globalThis.setTimeout = (fn, ms, ...args) => {
        frameSlices++;
        return origSetTimeout(fn, ms, ...args);
      };
      try {
        const ch2 = dropMod.build(THREE, { dark: false, mesh: bakedDisk });
        await ch2.warm(mockRenderer, new THREE.PerspectiveCamera());
        assert.ok(frameSlices >= 4, `drop: warm() should split decode/textures/compile over frames (got ${frameSlices})`);
        ch2.dispose();
        const ch3 = dropMod.build(THREE, { dark: false, mesh: bakedDisk });
        const pCancel = ch3.warm(mockRenderer, new THREE.PerspectiveCamera());
        ch3.dispose();
        await pCancel;
      } finally {
        globalThis.setTimeout = origSetTimeout;
      }
    }

    if (!dark) {
      console.log(
        `PASS drop: draws=${res.meshes.length} triangles=${Math.round(res.triangles)} ` +
        `programs=${res.programs.size} textures=${res.texUnits} height=${height.toFixed(3)} ` +
        `minY=${box.min.y.toFixed(4)} bakedBytes=${bakedDisk.byteLength} decodeMs=${decodeMs.toFixed(2)} ` +
        `maxAnchorStep=${maxAnchorStep.toFixed(4)} maxRotStep=${maxRotStep.toFixed(4)}`,
      );
    }
  }
}

// ---------------------------------------------------------------------------
// 2. Mochi and Lantern remain untouched and passing their original contract
// ---------------------------------------------------------------------------
for (const name of ['mochi', 'lantern']) {
  const modPath = root + '/tools/argyle_character/' + name + '.js';
  const modSize = readFileSync(modPath).length;
  assert.ok(
    commonSize + modSize <= MAX_EXTRA_BYTES,
    `${name}: raw bundle ${commonSize + modSize} exceeds ${MAX_EXTRA_BYTES} bytes`,
  );

  const mod = await import(fileUrl(`tools/argyle_character/${name}.js`));
  assert.equal(typeof mod.build, 'function', `${name}: exports build(THREE, opts)`);

  for (const dark of [false, true]) {
    const ch = mod.build(THREE, { dark });
    assert.ok(ch.root instanceof THREE.Group, `${name}: root is THREE.Group`);
    ch.pose('idle', 0, 0);
    ch.root.updateMatrixWorld(true);

    const res = collectResources(ch.root, name);
    assert.ok(res.meshes.length >= 1 && res.meshes.length <= MAX_DRAWS, `${name}: draws ${res.meshes.length}`);
    assert.ok(res.triangles > 200 && res.triangles <= MAX_TRIANGLES, `${name}: triangles ${res.triangles}`);
    assert.ok(res.programs.size >= 1 && res.programs.size <= MAX_PROGRAMS, `${name}: programs ${res.programs.size}`);
    assert.ok(res.texUnits <= MAX_TEXTURES, `${name}: textures ${res.texUnits}`);

    const box = new THREE.Box3().setFromObject(ch.root);
    assert.ok(box.min.y >= -0.005 && box.min.y <= 0.006, `${name}: minY=${box.min.y.toFixed(4)}`);
    const height = box.max.y - box.min.y;
    assert.ok(height >= 0.85 && height <= 1.15, `${name}: height=${height.toFixed(4)}`);

    ch.pose('idle', 0.4, 0);
    const snapA = snapshot(ch.root);
    for (const pName of POSES) ch.pose(pName, 1.75, pName === 'speaking' ? 0.72 : 0.2);
    ch.pose('idle', 0.4, 0);
    assert.equal(snapshot(ch.root), snapA, `${name}: pose must be pure`);

    ch.setDark(!dark);
    ch.setDark(dark);
    ch.update(1 / 30);
    verifyDispose(ch, res, name);

    if (!dark) {
      console.log(
        `PASS ${name}: draws=${res.meshes.length} triangles=${Math.round(res.triangles)} ` +
        `programs=${res.programs.size} textures=${res.texUnits} height=${height.toFixed(3)} ` +
        `minY=${box.min.y.toFixed(4)} bytes=${commonSize + modSize}`,
      );
    }
  }
}

console.log('ALL ARGYLE CHARACTER CONTRACT CHECKS PASSED');
'''


def main() -> int:
    node = shutil.which('node')
    if not node:
        print('ERROR: node executable not found on PATH', file=sys.stderr)
        return 1
    tmp_dir = Path(tempfile.mkdtemp(prefix='argyle_char_test_'))
    try:
        driver_path = tmp_dir / 'driver.mjs'
        cfg_path = tmp_dir / 'config.json'
        driver_path.write_text(DRIVER, encoding='utf-8')
        cfg_path.write_text(json.dumps({'root': ROOT.as_posix()}), encoding='utf-8')
        proc = subprocess.run([node, str(driver_path), str(cfg_path)], capture_output=True, text=True, timeout=60)
        if proc.stdout:
            print(proc.stdout, end='')
        if proc.stderr:
            print(proc.stderr, end='', file=sys.stderr)
        return proc.returncode
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
