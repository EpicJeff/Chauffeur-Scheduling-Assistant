"""Client look contract tests for Argyle on the phone (static/argyle_character_home.js
+ static/argyle_orb.js + /api/argyle/look/pictures auth).

Runs the real scripts under Node with DOM/WebGL2/loader/fetch stubs (and FastAPI
TestClient for auth-enforced picture loading) — no source-text grepping.

Covers:
  - First paint per member from per-member localStorage cache, with chfAuthUrl
  - Never a flash of the default Drop when custom pictures are missing or uncached
  - Default pictures stand in ONLY where no live character can run (reduced motion / no WebGL)
  - argyle_parts.js loaded ONLY when something is worn (fetch before import)
  - Failed part load leaves Argyle undressed, remembers nothing, retries next home open
  - Look changes in place (editor save, chat look_key / argyle_outcome, home reopen) with 1 context
  - Idle-time 16-picture upload once and only when missing (including household look) & quiet retry
  - Member switch never leaks the previous member's look or stills
  - Auth-enforced picture URLs load 200 via ?member_token= (chfAuthUrl) and 401 without it

Run from chauffeur/ with HA_BASE_URL unset:
  python tests/test_argyle_look_client.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

from harness import check  # noqa: E402


def read(rel):
    with open(os.path.join(ROOT, *rel.split('/')), encoding='utf-8') as fh:
        return fh.read()


def run_node(script):
    node = shutil.which('node')
    if not node:
        raise RuntimeError('node is not installed')
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, 'look_client_test.js')
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(script)
        out = subprocess.run([node, p], capture_output=True, text=True, timeout=30)
    check(out.returncode == 0, 'node test failed: ' + (out.stderr or out.stdout).strip()[:1500])
    lines = [l for l in out.stdout.strip().splitlines() if l.strip()]
    return json.loads(lines[-1])


CLIENT_HARNESS = r"""
function makeClientHarness(opts) {
  opts = opts || {};
  const stats = {
    webgl2Contexts: 0,
    webgl2Calls: 0,
    fetches: [],
    imports: [],
    setLooks: [],
    setParts: [],
    partLoads: [],
    partDisposes: 0,
    recolors: 0,
    picturePosts: [],
    renders: 0,
    offscreenRenders: [],
    rtReads: 0,
    rtOpts: [],
    rtResolvedBeforeRead: [],
    webgl2Disposes: 0,
  };
  const storageMap = new Map(Object.entries(opts.storage || {}));
  let nowMs = 1000;
  let nextRaf = 1, nextRic = 1, nextTimer = 1;
  const rafQueue = [], ricQueue = [], timers = [];
  const winListeners = {};
  const docListeners = {};
  let reducedMotion = !!opts.reducedMotion;
  let dark = !!opts.dark;
  let authToken = opts.authToken || 'tok-member-1';
  let lookMeHandler = opts.lookMeHandler || null;
  let picturesPostStatus = opts.picturesPostStatus || 200;
  let failPartsFetchCount = opts.failPartsFetchCount || 0;
  let failPartsLoadCount = opts.failPartsLoadCount || 0;
  let deferPartsLoad = !!opts.deferPartsLoad;
  const deferredLookMe = [];
  const deferredPartLoads = [];
  let lastWebgl2Canvas = null;
  let lastWebgl2Ctx = null;
  let activeCharRef = null;

  function makeClassList(el) {
    return {
      add(...cs) {
        const s = new Set((el.className || '').split(/\s+/).filter(Boolean));
        cs.forEach(c => s.add(c));
        el.className = [...s].join(' ');
      },
      remove(...cs) {
        const s = new Set((el.className || '').split(/\s+/).filter(Boolean));
        cs.forEach(c => s.delete(c));
        el.className = [...s].join(' ');
      },
      contains(c) { return (el.className || '').split(/\s+/).includes(c); },
      toggle(c, f) { const on = f === undefined ? !this.contains(c) : !!f; if (on) this.add(c); else this.remove(c); return on; }
    };
  }
  function matchSel(el, sel) {
    if (!el || !sel) return false;
    for (const part of String(sel).split(',').map(s => s.trim()).filter(Boolean)) {
      if (part.startsWith('#')) { if ((el.id || el.attrs.id) === part.slice(1)) return true; }
      else if (part.startsWith('.')) { if ((el.className || '').split(/\s+/).includes(part.slice(1))) return true; }
      else if (el.tagName === part.toUpperCase()) return true;
    }
    return false;
  }
  function findDesc(root, sel, out) {
    for (const c of root.children) { if (matchSel(c, sel)) out.push(c); findDesc(c, sel, out); }
    return out;
  }
  function makeEl(tag) {
    const el = {
      tagName: String(tag).toUpperCase(),
      attrs: {},
      dataset: {},
      style: { _p: {}, setProperty(k, v) { this._p[k] = String(v); }, getPropertyValue(k) { return this._p[k] || ''; } },
      children: [],
      parentNode: null,
      isConnected: true,
      hidden: false,
      width: 0, height: 0, _cssSize: 96,
      _listeners: {},
      setAttribute(k, v) { el.attrs[k] = String(v); if (k === 'id') el.id = String(v); },
      getAttribute(k) { return Object.prototype.hasOwnProperty.call(el.attrs, k) ? el.attrs[k] : null; },
      removeAttribute(k) { delete el.attrs[k]; if (k === 'src') delete el._src; },
      addEventListener(ev, fn) { (el._listeners[ev] = el._listeners[ev] || []).push(fn); },
      dispatchEvent(ev) {
        const type = typeof ev === 'string' ? ev : (ev && ev.type);
        const evt = typeof ev === 'string' ? { type, preventDefault() {} } : ev;
        for (const fn of (el._listeners[type] || []).slice()) fn(evt);
      },
      appendChild(ch) {
        if (ch.parentNode) ch.parentNode.removeChild(ch);
        el.children.push(ch); ch.parentNode = el; return ch;
      },
      insertBefore(ch, ref) {
        if (ch.parentNode) ch.parentNode.removeChild(ch);
        const i = ref ? el.children.indexOf(ref) : -1;
        if (i >= 0) el.children.splice(i, 0, ch); else el.children.unshift(ch);
        ch.parentNode = el; return ch;
      },
      removeChild(ch) {
        const i = el.children.indexOf(ch);
        if (i >= 0) el.children.splice(i, 1);
        if (ch.parentNode === el) ch.parentNode = null;
        return ch;
      },
      remove() { if (el.parentNode) el.parentNode.removeChild(el); },
      closest(sel) { let c = el; while (c) { if (matchSel(c, sel)) return c; c = c.parentNode; } return null; },
      querySelector(sel) { return findDesc(el, sel, [])[0] || null; },
      querySelectorAll(sel) { return findDesc(el, sel, []); },
      contains(other) { let c = other; while (c) { if (c === el) return true; c = c.parentNode; } return false; },
      getBoundingClientRect() { return { width: el._cssSize, height: el._cssSize, left: 0, top: 0, right: el._cssSize, bottom: el._cssSize }; },
      get firstChild() { return el.children[0] || null; },
      get src() { return el._src || el.attrs.src || ''; },
      set src(v) { el._src = String(v); el.attrs.src = String(v); },
      toDataURL(mime) { return 'data:' + (mime || 'image/png') + ';base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII='; },
      getContext(kind) {
        if (kind === 'webgl2') {
          stats.webgl2Calls++;
          if (opts.noWebGL2) return null;
          stats.webgl2Contexts++;
          let lost = false;
          const ctx = {
            _setLost(v) { lost = !!v; },
            isContextLost: () => lost,
            getExtension(name) {
              if (name === 'WEBGL_lose_context') return { loseContext() { lost = true; stats.webgl2Disposes++; } };
              return null;
            },
          };
          lastWebgl2Canvas = el;
          lastWebgl2Ctx = ctx;
          return ctx;
        }
        if (kind === '2d') {
          return {
            createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4), width: w, height: h }),
            putImageData() {},
            clearRect() {},
            drawImage() {},
          };
        }
        if (kind === 'webgl') return null;
        return null;
      }
    };
    el.classList = makeClassList(el);
    return el;
  }

  const docEl = makeEl('html');
  docEl.setAttribute('data-theme', dark ? 'dark' : 'light');
  const bodyEl = makeEl('body');

  const doc = {
    documentElement: docEl,
    body: bodyEl,
    baseURI: 'http://localhost:8000/api/hassio_ingress/tok/app',
    hidden: false,
    visibilityState: 'visible',
    createElement: makeEl,
    addEventListener(ev, fn) { (docListeners[ev] = docListeners[ev] || []).push(fn); },
    getElementById(id) { return findDesc(bodyEl, '#' + id, [])[0] || null; },
    querySelectorAll(sel) { return findDesc(bodyEl, sel, []); },
  };

  const localStorageObj = {
    getItem(k) { return storageMap.has(k) ? storageMap.get(k) : null; },
    setItem(k, v) { storageMap.set(k, String(v)); },
    removeItem(k) { storageMap.delete(k); },
  };

  global.window = global;
  global.document = doc;
  global.localStorage = localStorageObj;
  global.navigator = { onLine: true };
  global.devicePixelRatio = 2;
  global.performance = { now: () => nowMs };
  global.apiBase = opts.apiBase !== undefined ? opts.apiBase : '/api/hassio_ingress/tok/';
  global.chfAuthUrl = (u) => {
    if (!authToken) return u;
    return u + (u.includes('?') ? '&' : '?') + 'member_token=' + encodeURIComponent(authToken);
  };
  global.matchMedia = (q) => ({
    matches: q.includes('reduced-motion') ? reducedMotion : (q.includes('dark') ? dark : false),
    addEventListener() {},
    removeEventListener() {},
  });
  global.requestAnimationFrame = (fn) => { const id = nextRaf++; rafQueue.push({ id, fn }); return id; };
  global.cancelAnimationFrame = (id) => { const i = rafQueue.findIndex(x => x.id === id); if (i >= 0) rafQueue.splice(i, 1); };
  global.requestIdleCallback = (fn) => { const id = nextRic++; ricQueue.push({ id, fn }); return id; };
  global.cancelIdleCallback = (id) => { const i = ricQueue.findIndex(x => x.id === id); if (i >= 0) ricQueue.splice(i, 1); };
  global.setTimeout = (fn, ms) => { const id = nextTimer++; timers.push({ id, fn, due: nowMs + (Number(ms) || 0) }); return id; };
  global.clearTimeout = (id) => { const i = timers.findIndex(x => x.id === id); if (i >= 0) timers.splice(i, 1); };
  global.addEventListener = (ev, fn) => { (winListeners[ev] = winListeners[ev] || []).push(fn); };
  global.dispatchWindowEvent = (ev) => { for (const fn of (winListeners[ev] || []).slice()) fn({ type: ev }); };

  const fakeThree = {
    SRGBColorSpace: 'srgb',
    NoToneMapping: 0,
    RGBAFormat: 1023,
    UnsignedByteType: 1009,
    Scene: class { add() {} },
    PerspectiveCamera: class {
      constructor() {
        this.position = { set() {}, clone() { return { x: 0, y: 0, z: 3 }; }, copy() {} };
        this.quaternion = { clone() { return {}; }, copy() {} };
        this.fov = 30; this.aspect = 1;
      }
      updateProjectionMatrix() {}
      lookAt() {}
      updateMatrixWorld() {}
    },
    WebGLRenderTarget: class {
      constructor(w, h, rtOpts) { this.w = w; this.h = h; this.samples = (rtOpts && rtOpts.samples) || 0; stats.rtOpts.push({ w, h, ...(rtOpts || {}) }); }
      dispose() {}
    },
    WebGLRenderer: class {
      constructor() {
        this._rt = null;
        this.capabilities = { maxSamples: 4 };
        this.info = { render: { calls: 4, triangles: 13110 }, programs: [{}, {}] };
      }
      setClearColor() {}
      setPixelRatio() {}
      setSize() {}
      setRenderTarget(rt) { this._rt = rt; }
      getRenderTarget() { return this._rt; }
      clear() {}
      render() {
        stats.renders++;
        if (this._rt && activeCharRef) {
          const p = activeCharRef.getParts();
          stats.offscreenRenders.push({
            partsTag: p ? p._tag : null,
            lookTint: activeCharRef._look ? activeCharRef._look.tint : null,
          });
        }
      }
      readRenderTargetPixels(rt, x, y, w, h, buf) { stats.rtReads++; stats.rtResolvedBeforeRead.push(this._rt !== rt); buf[3] = 0; buf[7] = 255; }
      compileAsync() { return Promise.resolve(); }
      dispose() {}
    },
  };

  const fakeCharMod = {
    HOME_CAMERA: { az: 11, el: 6, dist: 2.88, targetY: 0.54, fov: 30 },
    SMALL_CAMERA: { az: 8, el: 5, dist: 2.18, targetY: 0.50, fov: 30 },
    build(THREE, buildOpts) {
      let curParts = null;
      let curState = 'idle';
      let curDark = !!(buildOpts && buildOpts.dark);
      let curLook = buildOpts && buildOpts.look ? JSON.parse(JSON.stringify(buildOpts.look)) : null;
      if (curLook) stats.setLooks.push(JSON.parse(JSON.stringify(curLook)));
      const groundMesh = { visible: true };
      const inst = {
        get _look() { return curLook; },
        root: { getObjectByName(n) { return n === 'ground_contact' ? groundMesh : null; } },
        setDark(d) { curDark = !!d; },
        setLook(lk) { curLook = JSON.parse(JSON.stringify(lk)); stats.setLooks.push(JSON.parse(JSON.stringify(lk))); },
        setParts(p, opt) {
          const disp = !opt || opt.disposePrevious !== false;
          if (curParts && disp && curParts.dispose) curParts.dispose();
          curParts = p || null;
          stats.setParts.push(p ? p._tag : null);
        },
        getParts() { return curParts; },
        setState(s) { curState = s; },
        setLevel() {},
        pose(s) { curState = s; },
        update() {},
        snapshotState() { return { curState, curDark, gv: groundMesh.visible }; },
        restoreState(s) { curState = s.curState; curDark = s.curDark; groundMesh.visible = s.gv; },
        warm() { return Promise.resolve(); },
        dispose() { if (curParts && curParts.dispose) curParts.dispose(); if (activeCharRef === inst) activeCharRef = null; },
      };
      activeCharRef = inst;
      return inst;
    },
  };

  const fakePartsMod = {
    async loadParts(THREE, sel, meta, partOpts) {
      stats.partLoads.push({
        hat: sel && sel.hat ? sel.hat.id : null,
        glasses: sel && sel.glasses ? sel.glasses.id : null,
        scarf: sel && sel.scarf ? sel.scarf.id : null,
      });
      if (deferPartsLoad) {
        await new Promise(resolve => deferredPartLoads.push(resolve));
      }
      if (failPartsLoadCount > 0) {
        failPartsLoadCount--;
        throw new Error('part bin failed');
      }
      if (partOpts && partOpts.url && sel && sel.hat) partOpts.url('hat_' + sel.hat.id + '.bin');
      const tag = JSON.stringify({ hat: sel.hat, glasses: sel.glasses, scarf: sel.scarf });
      const curIds = [
        sel && sel.hat ? sel.hat.id : '',
        sel && sel.glasses ? sel.glasses.id : '',
        sel && sel.scarf ? sel.scarf.id : '',
      ].join('|');
      return {
        _tag: tag,
        mesh: { name: 'argyle_parts' },
        triangles: 2400,
        hidesTip: true,
        recolor(nextSel) {
          const nextIds = [
            nextSel && nextSel.hat ? nextSel.hat.id : '',
            nextSel && nextSel.glasses ? nextSel.glasses.id : '',
            nextSel && nextSel.scarf ? nextSel.scarf.id : '',
          ].join('|');
          if (nextIds !== curIds) return false;
          stats.recolors++;
          return true;
        },
        setDark() {},
        setArmPose() {},
        dispose() { stats.partDisposes++; },
      };
    },
  };

  global.fetch = async (url, init) => {
    const s = String(url);
    const method = (init && init.method) || 'GET';
    stats.fetches.push({ url: s, method });
    if (s.includes('api/argyle/look/me')) {
      if (opts.deferLookMe) {
        return new Promise(resolve => deferredLookMe.push(resolve));
      }
      const res = lookMeHandler ? lookMeHandler(s) : { status: 200, body: {
        status: 'success', own: null,
        look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null },
        key: '0000000000000000', pictures: false, chosen: false,
        household: { look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null }, key: '0000000000000000', pictures: false, chosen: false, description: '' },
        can_set_household: true,
      }};
      return { ok: res.status >= 200 && res.status < 300, status: res.status, async json() { return res.body; } };
    }
    if (s.includes('api/argyle/look/pictures') && method === 'POST') {
      const body = JSON.parse(init.body);
      stats.picturePosts.push({ url: s, key: body.key, scope: body.scope, names: Object.keys(body.pictures || {}).sort(), sample: body.pictures && body.pictures.idle_light });
      const ok = picturesPostStatus >= 200 && picturesPostStatus < 300;
      return { ok, status: picturesPostStatus, async json() { return { status: ok ? 'success' : 'error', pictures: ok }; } };
    }
    if (s.includes('argyle_parts.js')) {
      if (failPartsFetchCount > 0) {
        failPartsFetchCount--;
        return { ok: false, status: 503, async arrayBuffer() { return new ArrayBuffer(0); } };
      }
      return { ok: true, status: 200, async arrayBuffer() { return new ArrayBuffer(16); } };
    }
    return { ok: true, status: 200, async arrayBuffer() { return new ArrayBuffer(16); } };
  };

  global.ArgyleCharacterConfig = {
    version: 'v-test',
    threeCoreUrl: 'static/vendor/three-r187/three.core.js',
    threeUrl: 'static/vendor/three-r187/three.module.js',
    moduleUrl: 'static/argyle_character.js',
    meshUrl: 'static/argyle_character.mesh.bin',
    partsUrl: 'static/argyle_parts.js',
    stills: {
      idle_light: 'static/argyle_stills/idle_light.webp',
      idle_dark: 'static/argyle_stills/idle_dark.webp',
      small_light: 'static/argyle_stills/small_light.webp',
      small_dark: 'static/argyle_stills/small_dark.webp',
    },
    _import: async (rel) => {
      stats.imports.push(rel);
      if (rel.includes('three')) return fakeThree;
      if (rel.includes('argyle_parts')) return fakePartsMod;
      return fakeCharMod;
    },
  };

  function makeSlots() {
    const hero = makeEl('button'); hero.classList.add('argyle-orb', 'ah-orb-hero');
    const tab = makeEl('button'); tab.setAttribute('id', 'tab-argyle'); tab.classList.add('argyle-orb');
    const tile = makeEl('span'); tile.classList.add('pwa-feature-icon', 'ah-more-orb-tile');
    bodyEl.appendChild(hero); bodyEl.appendChild(tab); bodyEl.appendChild(tile);
    return { hero, tab, tile };
  }

  async function flushAll(maxSteps = 40, stepMs = 35) {
    for (let i = 0; i < maxSteps; i++) {
      nowMs += stepMs;
      for (const item of rafQueue.splice(0)) item.fn(nowMs);
      for (const item of ricQueue.splice(0)) item.fn({ timeRemaining: () => 50 });
      const readyTimers = [];
      for (let j = timers.length - 1; j >= 0; j--) {
        if (timers[j].due <= nowMs) readyTimers.unshift(timers.splice(j, 1)[0]);
      }
      for (const item of readyTimers) item.fn();
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    }
  }

  return {
    stats, storageMap, makeSlots, flushAll,
    advanceMs(ms) { nowMs += ms; },
    dispatchOnline() { global.dispatchWindowEvent('online'); },
    setAuthToken(t) { authToken = t; },
    setLookMeHandler(fn) { lookMeHandler = fn; },
    setPicturesPostStatus(code) { picturesPostStatus = code; },
    resolveDeferredLookMe(body, status = 200) {
      while (deferredLookMe.length) {
        deferredLookMe.shift()({ ok: status >= 200 && status < 300, status, async json() { return body; } });
      }
    },
    async flushMicrotasks() { for (let i = 0; i < 10; i++) await Promise.resolve(); },
    runOneIdle() { if (ricQueue.length) { ricQueue.shift().fn({ timeRemaining: () => 50 }); return true; } return false; },
    get ricCount() { return ricQueue.length; },
    setDeferPartsLoad(v) { deferPartsLoad = !!v; },
    resolveNextPartLoad() { if (deferredPartLoads.length) { deferredPartLoads.shift()(); return true; } return false; },
    resolveAllPartLoads() { while (deferredPartLoads.length) deferredPartLoads.shift()(); },
    get pendingPartLoadsCount() { return deferredPartLoads.length; },
    setDocumentHidden(v) {
      doc.hidden = !!v;
      doc.visibilityState = v ? 'hidden' : 'visible';
      for (const fn of (docListeners.visibilitychange || []).slice()) fn({ type: 'visibilitychange' });
    },
    triggerContextLoss() {
      if (lastWebgl2Ctx) lastWebgl2Ctx._setLost(true);
      if (lastWebgl2Canvas) lastWebgl2Canvas.dispatchEvent({ type: 'webglcontextlost', preventDefault() {} });
    },
    triggerContextRestored() {
      if (lastWebgl2Ctx) lastWebgl2Ctx._setLost(false);
      if (lastWebgl2Canvas) lastWebgl2Canvas.dispatchEvent({ type: 'webglcontextrestored' });
    },
  };
}
"""


def _load_scripts():
    return read('static/argyle_orb.js') + '\n' + read('static/argyle_character_home.js') + '\n'


def scenario_first_paint_per_member_from_cache_and_chf_auth_url():
    cached = {
        'own': {'tint': '#4f8fd6', 'iris': '#2f9e6b', 'finish': 'pearl', 'eyes': 'almond',
                'hat': {'id': 'beanie', 'color': '#d65f5f'}, 'glasses': None, 'scarf': None},
        'look': {'tint': '#4f8fd6', 'iris': '#2f9e6b', 'finish': 'pearl', 'eyes': 'almond',
                 'hat': {'id': 'beanie', 'color': '#d65f5f'}, 'glasses': None, 'scarf': None},
        'key': 'a1b2c3d4e5f60718',
        'pictures': True,
        'chosen': True,
        'household': {'look': {'tint': '#8866c6', 'iris': '#8454f0', 'finish': 'clear', 'eyes': 'round', 'hat': None, 'glasses': None, 'scarf': None},
                      'key': '1111111111111111', 'pictures': False, 'chosen': False, 'description': ''},
        'can_set_household': True,
    }
    storage = {
        'chauffeur_member_id': 'alice',
        'chauffeur_argyle_look::alice': json.dumps(cached),
    }
    tail = r"""
(async () => {
  const { hero, tab, tile } = h.makeSlots();
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.attach(tab);
  window.ArgyleOrb.attach(tile);
  console.log(JSON.stringify({
    heroSrc: hero.querySelector('.argyle-char-still-img').src,
    tabSrc: tab.querySelector('.argyle-char-still-img').src,
    tileSrc: tile.querySelector('.argyle-char-still-img').src,
    fetchesBefore: h.stats.fetches.length,
  }));
})();
"""
    got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness({ storage: ' + json.dumps(storage) + ', authToken: "tok-alice" });\n' + _load_scripts() + tail)
    check(got['fetchesBefore'] == 0, f'should paint from cache synchronously: {got}')
    for slot_key, expected_name in (('heroSrc', 'idle_light.webp'), ('tabSrc', 'small_light.webp'), ('tileSrc', 'small_light.webp')):
        src = got[slot_key]
        check('/api/hassio_ingress/tok/api/argyle/look/pictures/a1b2c3d4e5f60718/' + expected_name in src, f'{slot_key} wrong url: {src}')
        check('member_token=tok-alice' in src, f'{slot_key} missed chfAuthUrl: {src}')
        check('argyle_stills' not in src, f'{slot_key} flashed default still: {src}')


def scenario_no_flash_of_default_when_pictures_missing_or_uncached():
    cached_no_pics = {
        'own': {'tint': '#d65f86', 'iris': '#8454f0', 'finish': 'milky', 'eyes': 'round', 'hat': {'id': 'crown', 'color': '#e2b23c'}, 'glasses': None, 'scarf': None},
        'look': {'tint': '#d65f86', 'iris': '#8454f0', 'finish': 'milky', 'eyes': 'round', 'hat': {'id': 'crown', 'color': '#e2b23c'}, 'glasses': None, 'scarf': None},
        'key': 'deadbeef12345678',
        'pictures': False,
        'chosen': True,
        'household': {'look': {'tint': '#8866c6', 'iris': '#8454f0', 'finish': 'clear', 'eyes': 'round', 'hat': None, 'glasses': None, 'scarf': None},
                      'key': '0000000000000000', 'pictures': False, 'chosen': False, 'description': ''},
        'can_set_household': False,
    }
    storage = {
        'chauffeur_member_id': 'bob',
        'chauffeur_argyle_look::bob': json.dumps(cached_no_pics),
    }
    tail = r"""
(async () => {
  const { hero, tab } = h.makeSlots();
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.attach(tab);
  const heroImg = hero.querySelector('.argyle-char-still-img');
  const tabImg = tab.querySelector('.argyle-char-still-img');
  console.log(JSON.stringify({
    heroHidden: heroImg.hidden, heroSrc: heroImg.src, heroCalm: hero.classList.contains('argyle-char-calm'),
    tabHidden: tabImg.hidden, tabSrc: tabImg.src,
  }));
})();
"""
    # Live can run: must stay calm, never flash default Drop!
    got_live = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness({ storage: ' + json.dumps(storage) + ' });\n' + _load_scripts() + tail)
    check(got_live['heroHidden'] and got_live['heroSrc'] == '' and got_live['heroCalm'], f'flashed default when live can run: {got_live}')
    check(got_live['tabHidden'] and got_live['tabSrc'] == '', f'tab flashed default when live can run: {got_live}')

    # No WebGL2: hero falls back to glass orb, and still slot (tab bar) stands in default pictures!
    got_nowebgl = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness({ storage: ' + json.dumps(storage) + ', noWebGL2: true });\n' + _load_scripts() + r"""
(async () => {
  const { hero, tab } = h.makeSlots();
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.attach(tab);
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(10);
  const tabImg = tab.querySelector('.argyle-char-still-img');
  console.log(JSON.stringify({
    heroFallback: !hero.querySelector('.argyle-char-stage') && window.ArgyleCharacter._stats().fallbackReason === 'no-webgl2',
    tabHidden: tabImg.hidden, tabSrc: tabImg.src,
  }));
})();
""")
    check(got_nowebgl['heroFallback'], f'no-WebGL2 hero did not fall back to glass orb: {got_nowebgl}')
    check(not got_nowebgl['tabHidden'] and 'argyle_stills/small_light.webp' in got_nowebgl['tabSrc'],
          f'no-WebGL2 tab must stand in default: {got_nowebgl}')

    # Reduced motion WITH WebGL2: stays calm (glass orb) at first, then quietly draws 16 stills,
    # updates slots to the person's own custom look, uploads, and disposes WebGL2!
    got_rm = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness({ storage: ' + json.dumps(storage) + ', reducedMotion: true });\n' + _load_scripts() + r"""
(async () => {
  const { hero, tab } = h.makeSlots();
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.attach(tab);
  const beforeCalm = hero.classList.contains('argyle-char-calm');
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(35);
  const heroImg = hero.querySelector('.argyle-char-still-img');
  const tabImg = tab.querySelector('.argyle-char-still-img');
  console.log(JSON.stringify({
    beforeCalm,
    heroHidden: heroImg.hidden, heroSrc: heroImg.src,
    tabHidden: tabImg.hidden, tabSrc: tabImg.src,
    posts: h.stats.picturePosts.length,
    contexts: h.stats.webgl2Contexts,
    disposes: h.stats.webgl2Disposes,
    readyAfter: window.ArgyleCharacter._stats().ready,
  }));
})();
""")
    check(got_rm['beforeCalm'], f'reduced motion with WebGL2 should stay calm before capture: {got_rm}')
    check(got_rm['posts'] == 1 and got_rm['contexts'] == 1 and got_rm['disposes'] == 1 and not got_rm['readyAfter'],
          f'reduced motion should draw 16 stills quietly once and release context: {got_rm}')
    check('deadbeef12345678' in got_rm['heroSrc'] and 'deadbeef12345678' in got_rm['tabSrc'],
          f'reduced motion slots did not update to custom look: {got_rm}')

    # Uncached member while look/me is still in flight: must stay calm until look/me arrives!
    tail_inflight = r"""
(async () => {
  const { hero } = h.makeSlots();
  window.ArgyleCharacter.setMember('charlie');
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(6);
  const beforeLive = hero.classList.contains('argyle-char-live');
  const beforeSrc = hero.querySelector('.argyle-char-still-img').src;
  h.resolveDeferredLookMe({
    status: 'success',
    own: { tint: '#2fa79a', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null },
    look: { tint: '#2fa79a', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null },
    key: 'fedcba9876543210', pictures: false, chosen: true,
    household: { look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null }, key: '0000000000000000', pictures: false, chosen: false, description: '' },
    can_set_household: false,
  });
  await h.flushAll(10);
  console.log(JSON.stringify({
    beforeLive, beforeSrc,
    afterLive: hero.classList.contains('argyle-char-live'),
    appliedTint: h.stats.setLooks[h.stats.setLooks.length - 1]?.tint,
  }));
})();
"""
    got_wait = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness({ deferLookMe: true });\n' + _load_scripts() + tail_inflight)
    check(not got_wait['beforeLive'] and got_wait['beforeSrc'] == '', f'flashed default before look/me arrived: {got_wait}')
    check(got_wait['afterLive'] and got_wait['appliedTint'] == '#2fa79a', f'did not show member look after arrival: {got_wait}')


def scenario_parts_loaded_only_when_needed():
    tail = r"""
(async () => {
  const { hero } = h.makeSlots();
  window.ArgyleCharacter.setMember('dana');
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(15);
  const barePartsFetches = h.stats.fetches.filter(f => f.url.includes('argyle_parts.js')).length;
  const barePartsImports = h.stats.imports.filter(i => i.includes('argyle_parts.js')).length;
  const bareCtx = h.stats.webgl2Contexts;

  // Now dress Argyle with a beanie — argyle_parts.js must be fetched BEFORE import, still 1 context!
  window.ArgyleCharacter.applyLookState({
    status: 'success',
    own: { tint: '#4f8fd6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: { id: 'beanie', color: '#d65f5f' }, glasses: null, scarf: null },
    look: { tint: '#4f8fd6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: { id: 'beanie', color: '#d65f5f' }, glasses: null, scarf: null },
    key: '1234567890abcdef', pictures: true, chosen: true,
    household: { look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null }, key: '0000000000000000', pictures: false, chosen: false, description: '' },
    can_set_household: true,
  });
  await h.flushAll(15);
  const dressedPartsFetches = h.stats.fetches.filter(f => f.url.includes('argyle_parts.js')).length;
  const dressedPartsImports = h.stats.imports.filter(i => i.includes('argyle_parts.js')).length;
  console.log(JSON.stringify({
    barePartsFetches, barePartsImports, bareCtx,
    dressedPartsFetches, dressedPartsImports,
    finalCtx: h.stats.webgl2Contexts,
    partLoads: h.stats.partLoads,
  }));
})();
"""
    got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail)
    check(got['barePartsFetches'] == 0 and got['barePartsImports'] == 0, f'default look loaded argyle_parts.js: {got}')
    check(got['dressedPartsFetches'] == 1 and got['dressedPartsImports'] == 1, f'dressed look did not fetch+import parts: {got}')
    check(got['bareCtx'] == 1 and got['finalCtx'] == 1, f'opened second WebGL2 context: {got}')
    check(got['partLoads'][0]['hat'] == 'beanie', f'did not load beanie: {got}')


def scenario_failed_part_load_undressed_and_retries_on_next_open():
    dressed_resp = {
        'status': 'success',
        'own': {'tint': '#58a85f', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round', 'hat': {'id': 'cap', 'color': '#3f6fb5'}, 'glasses': None, 'scarf': None},
        'look': {'tint': '#58a85f', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round', 'hat': {'id': 'cap', 'color': '#3f6fb5'}, 'glasses': None, 'scarf': None},
        'key': 'cafebabe00112233', 'pictures': False, 'chosen': True,
        'household': {'look': {'tint': '#8866c6', 'iris': '#8454f0', 'finish': 'clear', 'eyes': 'round', 'hat': None, 'glasses': None, 'scarf': None},
                      'key': '0000000000000000', 'pictures': False, 'chosen': False, 'description': ''},
        'can_set_household': False,
    }
    tail = r"""
(async () => {
  const { hero } = h.makeSlots();
  h.setLookMeHandler(() => ({ status: 200, body: DRESSED }));
  window.ArgyleCharacter.setMember('eli');
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(25);

  const afterFail = {
    stats: window.ArgyleCharacter._stats(),
    partsImports: h.stats.imports.filter(i => i.includes('argyle_parts.js')).length,
    storedFallback: localStorage.getItem('chauffeur_argyle_char_fallback'),
    picturePosts: h.stats.picturePosts.length,
    live: hero.classList.contains('argyle-char-live'),
  };

  // Next home opening: fetch now succeeds, parts attach, and pictures upload!
  window.ArgyleCharacter.onHomeClosed();
  window.ArgyleCharacter.onHomeOpened();
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(40);

  console.log(JSON.stringify({
    afterFail,
    afterRetry: {
      stats: window.ArgyleCharacter._stats(),
      partsImports: h.stats.imports.filter(i => i.includes('argyle_parts.js')).length,
      partLoads: h.stats.partLoads,
      picturePosts: h.stats.picturePosts.length,
    },
  }));
})();
""".replace('DRESSED', json.dumps(dressed_resp))
    got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness({ failPartsFetchCount: 1 });\n' + _load_scripts() + tail)
    af = got['afterFail']
    ar = got['afterRetry']
    check(af['partsImports'] == 0, f'imported argyle_parts.js despite failed fetch (Chromium poison!): {af}')
    check(af['live'] and af['stats']['ready'] and af['stats']['fallbackReason'] is None, f'failed parts broke live character: {af}')
    check(af['storedFallback'] is None, f'remembered parts failure in localStorage: {af}')
    check(af['stats']['partsRetryPending'] is True, f'did not mark retry pending: {af}')
    check(af['picturePosts'] == 0, f'uploaded undressed pictures under dressed key: {af}')
    check(ar['partsImports'] == 1 and ar['partLoads'][0]['hat'] == 'cap', f'did not retry parts on next home open: {ar}')
    check(ar['stats']['partsRetryPending'] is False, f'retry pending stayed true after success: {ar}')
    check(ar['picturePosts'] == 1, f'did not upload pictures once dressed: {ar}')


def scenario_look_change_in_place_from_editor_chat_and_reopen():
    tail = r"""
(async () => {
  const { hero } = h.makeSlots();
  let currentBody = {
    status: 'success', own: null,
    look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null },
    key: '1111111111111111', pictures: true, chosen: false,
    household: { look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null }, key: '1111111111111111', pictures: true, chosen: false, description: '' },
    can_set_household: true,
  };
  h.setLookMeHandler(() => ({ status: 200, body: currentBody }));
  window.ArgyleCharacter.setMember('fiona');
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(15);
  const lookGetsAfterStart = h.stats.fetches.filter(f => f.url.includes('api/argyle/look/me')).length;

  // Same look_key on chat reply -> zero extra fetch!
  window.ArgyleCharacter.onChatReply({ id: 'm1', look_key: '1111111111111111', argyle_outcome: 'done' });
  await h.flushAll(5);
  const lookGetsSameKey = h.stats.fetches.filter(f => f.url.includes('api/argyle/look/me')).length;

  // Different look_key on chat reply -> fetches look/me and swaps in place!
  currentBody = {
    ...currentBody,
    own: { tint: '#e07f4f', iris: '#8454f0', finish: 'milky', eyes: 'almond', hat: { id: 'wizard', color: '#4a4aa8' }, glasses: null, scarf: null },
    look: { tint: '#e07f4f', iris: '#8454f0', finish: 'milky', eyes: 'almond', hat: { id: 'wizard', color: '#4a4aa8' }, glasses: null, scarf: null },
    key: '2222222222222222', pictures: true, chosen: true,
  };
  window.ArgyleCharacter.onChatReply({ id: 'm2', look_key: '2222222222222222' });
  await h.flushAll(15);
  const afterChatKey = window.ArgyleCharacter._stats().lookKey;

  // Fallback chat reply without look_key but with argyle_outcome='done' -> refreshes!
  currentBody = {
    ...currentBody,
    own: { tint: '#2fa79a', iris: '#2f9e6b', finish: 'pearl', eyes: 'round', hat: null, glasses: { id: 'star', color: '#e2b23c' }, scarf: null },
    look: { tint: '#2fa79a', iris: '#2f9e6b', finish: 'pearl', eyes: 'round', hat: null, glasses: { id: 'star', color: '#e2b23c' }, scarf: null },
    key: '3333333333333333', pictures: true, chosen: true,
  };
  window.ArgyleCharacter.onChatReply({ id: 'm3', argyle_outcome: 'done' });
  await h.flushAll(15);
  const afterOutcomeKey = window.ArgyleCharacter._stats().lookKey;

  // Home reopen refreshes look/me too!
  currentBody = {
    ...currentBody,
    own: { tint: '#d9a62e', iris: '#b9772a', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: { id: 'bowtie', color: '#b8384f' } },
    look: { tint: '#d9a62e', iris: '#b9772a', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: { id: 'bowtie', color: '#b8384f' } },
    key: '4444444444444444', pictures: true, chosen: true,
  };
  window.ArgyleCharacter.onHomeClosed();
  window.ArgyleCharacter.onHomeOpened();
  await h.flushAll(15);
  const afterReopenKey = window.ArgyleCharacter._stats().lookKey;

  console.log(JSON.stringify({
    lookGetsAfterStart, lookGetsSameKey,
    afterChatKey, afterOutcomeKey, afterReopenKey,
    contexts: h.stats.webgl2Contexts,
    lastTint: h.stats.setLooks[h.stats.setLooks.length - 1]?.tint,
  }));
})();
"""
    got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail)
    check(got['lookGetsSameKey'] == got['lookGetsAfterStart'], f'same look_key triggered redundant fetch: {got}')
    check(got['afterChatKey'] == '2222222222222222', f'chat look_key did not swap in place: {got}')
    check(got['afterOutcomeKey'] == '3333333333333333', f'chat argyle_outcome did not refresh: {got}')
    check(got['afterReopenKey'] == '4444444444444444' and got['lastTint'] == '#d9a62e', f'reopen did not refresh: {got}')
    check(got['contexts'] == 1, f'swapping looks created extra WebGL2 context: {got}')


def scenario_picture_upload_once_and_only_when_missing_including_household():
    hh_body = {
        'status': 'success',
        'own': None,
        'look': {'tint': '#4f8fd6', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round', 'hat': None, 'glasses': None, 'scarf': None},
        'key': 'abcd1234abcd1234',
        'pictures': False,
        'chosen': True,
        'household': {
            'look': {'tint': '#4f8fd6', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round', 'hat': None, 'glasses': None, 'scarf': None},
            'key': 'abcd1234abcd1234', 'pictures': False, 'chosen': True, 'description': 'sky clear glass',
        },
        'can_set_household': False,
    }
    tail = r"""
(async () => {
  const { hero, tab } = h.makeSlots();
  h.setLookMeHandler(() => ({ status: 200, body: HH_BODY }));
  // First attempt: server fails quietly (500) -> no alert, retries on next home open!
  h.setPicturesPostStatus(500);
  window.ArgyleCharacter.setMember('greg');
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.attach(tab);
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(30);
  const postsAfterFail = h.stats.picturePosts.length;
  const picsAfterFail = window.ArgyleCharacter._stats().lookPictures;

  // Next home open: server succeeds (200) -> uploads all 16 PNGs ONCE!
  h.setPicturesPostStatus(200);
  window.ArgyleCharacter.onHomeClosed();
  window.ArgyleCharacter.onHomeOpened();
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(35);
  const postsAfterOk = h.stats.picturePosts.length;
  const postPayload = h.stats.picturePosts[h.stats.picturePosts.length - 1];
  const picsAfterOk = window.ArgyleCharacter._stats().lookPictures;
  const tabSrcAfterOk = tab.querySelector('.argyle-char-still-img').src;

  // Opening home again must NOT upload again!
  h.setLookMeHandler(() => ({ status: 200, body: { ...HH_BODY, pictures: true, household: { ...HH_BODY.household, pictures: true } } }));
  window.ArgyleCharacter.onHomeClosed();
  window.ArgyleCharacter.onHomeOpened();
  await h.flushAll(25);
  const postsAfterSecondOpen = h.stats.picturePosts.length;

  console.log(JSON.stringify({
    postsAfterFail, picsAfterFail,
    postsAfterOk, picsAfterOk, tabSrcAfterOk,
    postsAfterSecondOpen,
    namesCount: postPayload.names.length,
    samplePrefix: postPayload.sample.slice(0, 22),
    postUrl: postPayload.url,
    contexts: h.stats.webgl2Contexts,
  }));
})();
""".replace('HH_BODY', json.dumps(hh_body))
    got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail)
    # Failed upload still keeps pictures in memory for this session, and online event retries without redraw!
    check(got['postsAfterFail'] == 1 and not got['picsAfterFail'], f'failed upload did not stay false: {got}')
    check(got['postsAfterOk'] == 2 and got['picsAfterOk'], f'retry after home open did not upload: {got}')
    check(got['namesCount'] == 16, f'did not upload all 16 pictures: {got}')
    check(got['samplePrefix'] == 'data:image/png;base64,', f'must upload PNG data URLs for Safari: {got}')
    check(got['postUrl'] == '/api/hassio_ingress/tok/api/argyle/look/pictures', f'must use apiBase: {got}')
    check('abcd1234abcd1234/small_light.webp' in got['tabSrcAfterOk'] and 'member_token=' in got['tabSrcAfterOk'],
          f'tab bar did not switch to uploaded pictures: {got}')
    check(got['postsAfterSecondOpen'] == 2, f'uploaded a second time when pictures already exist: {got}')
    check(got['contexts'] == 1, f'picture capture opened second context: {got}')


def scenario_finished_error_and_inflight_timeout_fall_back_to_default():
    # Item 6: finished look request without answer (401/403/500/offline) returns default stills, never null forever;
    # in-flight request holds default back for at most 1.5 seconds.
    for status_code in (401, 403, 500):
        tail = r"""
(async () => {
  const { hero, tab, tile } = h.makeSlots();
  h.setLookMeHandler(() => ({ status: STATUS, body: { detail: 'nope' } }));
  window.ArgyleCharacter.setMember('err-user');
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.attach(tab);
  window.ArgyleOrb.attach(tile);
  await h.flushAll(6);
  console.log(JSON.stringify({
    tabHidden: tab.querySelector('.argyle-char-still-img').hidden,
    tabSrc: tab.querySelector('.argyle-char-still-img').src,
    tileSrc: tile.querySelector('.argyle-char-still-img').src,
    heroSrc: hero.querySelector('.argyle-char-still-img').src,
  }));
})();
""".replace('STATUS', str(status_code))
        got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail)
        check(not got['tabHidden'] and 'argyle_stills/small_light.webp' in got['tabSrc'],
              f'HTTP {status_code} left tab bar blank: {got}')
        check('argyle_stills/small_light.webp' in got['tileSrc'], f'HTTP {status_code} left grid tile blank: {got}')

    # In-flight request holds back at t < 1500ms, then falls back to default at t >= 1500ms
    tail_timeout = r"""
(async () => {
  const { tab } = h.makeSlots();
  window.ArgyleCharacter.setMember('slow-user');
  window.ArgyleOrb.attach(tab);
  const earlyHidden = tab.querySelector('.argyle-char-still-img').hidden;
  const earlyCalm = tab.classList.contains('argyle-char-calm');
  await h.flushAll(2, 1000); // advance 2000ms (> 1500ms cap)
  const afterHidden = tab.querySelector('.argyle-char-still-img').hidden;
  const afterSrc = tab.querySelector('.argyle-char-still-img').src;
  const afterCalm = tab.classList.contains('argyle-char-calm');
  console.log(JSON.stringify({ earlyHidden, earlyCalm, afterHidden, afterSrc, afterCalm }));
})();
"""
    got_to = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness({ deferLookMe: true });\n' + _load_scripts() + tail_timeout)
    check(got_to['earlyHidden'] and got_to['earlyCalm'], f'should hold default briefly while in flight: {got_to}')
    check(not got_to['afterHidden'] and not got_to['afterCalm'] and 'argyle_stills/small_light.webp' in got_to['afterSrc'],
          f'in-flight hold exceeded 1.5s cap: {got_to}')


def scenario_tabs_only_capture_session_pictures_online_retry_msaa_and_recolor():
    # Items 7, 10, 11, 14:
    # - Tabs-only user (Argyle home NEVER opened) gets a custom look with pictures=false:
    #   quietly boots 1 renderer, draws 16 MSAA stills (samples=4, resolved before read),
    #   keeps them in sessionPictures even when POST fails (500), disposes WebGL2,
    #   and retries POST when window 'online' fires (without needing to redraw!).
    # - Busy guard: skips background capture while listening or on house twin.
    # - In-place recolor avoids loadParts rebuilds when only worn-part colour changes.
    custom = {
        'status': 'success',
        'own': {'tint': '#2fa79a', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round',
                'hat': {'id': 'beanie', 'color': '#d65f5f'}, 'glasses': None, 'scarf': None},
        'look': {'tint': '#2fa79a', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round',
                 'hat': {'id': 'beanie', 'color': '#d65f5f'}, 'glasses': None, 'scarf': None},
        'key': '5555666677778888', 'pictures': False, 'chosen': True,
        'household': {'look': {'tint': '#8866c6', 'iris': '#8454f0', 'finish': 'clear', 'eyes': 'round', 'hat': None, 'glasses': None, 'scarf': None},
                      'key': '0000000000000000', 'pictures': False, 'chosen': False, 'description': ''},
        'can_set_household': False,
    }
    tail = r"""
(async () => {
  const { tab, tile } = h.makeSlots();
  h.setPicturesPostStatus(500);
  h.setLookMeHandler(() => ({ status: 200, body: CUSTOM }));
  // Tabs-only: attach ONLY tab bar & More tile — NEVER open Argyle home!
  window.ArgyleOrb.attach(tab);
  window.ArgyleOrb.attach(tile);
  await window.ArgyleCharacter.setMember('tabs-only');
  await h.flushAll(35);

  const afterFail = {
    tabSrc: tab.querySelector('.argyle-char-still-img').src,
    tabHidden: tab.querySelector('.argyle-char-still-img').hidden,
    posts: h.stats.picturePosts.length,
    contexts: h.stats.webgl2Contexts,
    disposes: h.stats.webgl2Disposes,
    ready: window.ArgyleCharacter._stats().ready,
    failedKeys: window.ArgyleCharacter._stats().failedCaptureKeysCount,
    sessionPics: window.ArgyleCharacter._stats().sessionPicturesCount,
    rtSamples: h.stats.rtOpts.map(o => o.samples),
    resolvedBeforeRead: h.stats.rtResolvedBeforeRead.every(Boolean),
  };

  // Come back online -> clears failedCaptureKeys and uploads cached sessionPictures WITHOUT booting WebGL2 again!
  h.setPicturesPostStatus(200);
  h.dispatchOnline();
  await h.flushAll(10);
  const afterOnline = {
    posts: h.stats.picturePosts.length,
    contexts: h.stats.webgl2Contexts,
    failedKeys: window.ArgyleCharacter._stats().failedCaptureKeysCount,
    lookPictures: window.ArgyleCharacter._stats().lookPictures,
    tabSrc: tab.querySelector('.argyle-char-still-img').src,
  };

  // Acquire for editor, test in-place recolor vs part-ID rebuild
  const stage = document.createElement('div');
  const ctrl = await window.ArgyleCharacter.acquireForEditor(stage, { initialLook: CUSTOM.look });
  const loadsBefore = h.stats.partLoads.length;
  await ctrl.setLook({ ...CUSTOM.look, hat: { id: 'beanie', color: '#112233' } });
  await ctrl.setLook({ ...CUSTOM.look, hat: { id: 'beanie', color: '#445566' } });
  await ctrl.setLook({ ...CUSTOM.look, hat: { id: 'beanie', color: '#778899' } });
  const loadsAfterRecolor = h.stats.partLoads.length;
  const recolorsAfter = h.stats.recolors;
  ctrl.release();

  console.log(JSON.stringify({ afterFail, afterOnline, loadsBefore, loadsAfterRecolor, recolorsAfter }));
})();
""".replace('CUSTOM', json.dumps(custom))
    got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail)
    af = got['afterFail']
    ao = got['afterOnline']
    check(af['posts'] == 1 and af['contexts'] == 1 and af['disposes'] == 1 and not af['ready'],
          f'tabs-only quiet capture should draw once and release WebGL2: {af}')
    check(not af['tabHidden'] and af['tabSrc'].startswith('data:image/png;base64,') and af['sessionPics'] == 1,
          f'failed upload did not keep pictures in session memory: {af}')
    check(af['failedKeys'] == 1, f'failed upload not tracked: {af}')
    check(all(s == 4 for s in af['rtSamples']) and af['resolvedBeforeRead'],
          f'render target must use samples=4 and resolve before read: {af}')
    check(ao['posts'] == 2 and ao['failedKeys'] == 0 and ao['lookPictures'] and ao['contexts'] == 1,
          f'online event did not clear failedCaptureKeys and retry without rebooting WebGL2: {ao}')
    check('5555666677778888/small_light.webp' in ao['tabSrc'], f'tab did not switch to server url after online retry: {ao}')
    check(got['loadsAfterRecolor'] == got['loadsBefore'] and got['recolorsAfter'] == 3,
          f'colour drag on worn part rebuilt mesh instead of recolouring in place: {got}')

    # Busy guard: no background capture while listening or on house twin
    tail_busy = r"""
(async () => {
  const { tab } = h.makeSlots();
  window.ChauffeurPhoneVoice = { state: 'listening' };
  h.setLookMeHandler(() => ({ status: 200, body: CUSTOM }));
  window.ArgyleOrb.attach(tab);
  await window.ArgyleCharacter.setMember('busy-user');
  await h.flushAll(20);
  const ctxDuringListen = h.stats.webgl2Contexts;
  window.ChauffeurPhoneVoice.state = 'idle';
  document.body.dataset.houseScene = 'exterior';
  window.ArgyleCharacter.onHomeClosed();
  h.dispatchOnline();
  await h.flushAll(20);
  const ctxDuringTwin = h.stats.webgl2Contexts;
  console.log(JSON.stringify({ ctxDuringListen, ctxDuringTwin }));
})();
""".replace('CUSTOM', json.dumps(custom))
    got_busy = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail_busy)
    check(got_busy['ctxDuringListen'] == 0 and got_busy['ctxDuringTwin'] == 0,
          f'background capture ran during listening or house twin: {got_busy}')


def scenario_member_switch_isolates_cache_and_never_leaks():
    alice = {
        'own': {'tint': '#d65f86', 'iris': '#8454f0', 'finish': 'pearl', 'eyes': 'almond', 'hat': {'id': 'crown', 'color': '#e2b23c'}, 'glasses': None, 'scarf': None},
        'look': {'tint': '#d65f86', 'iris': '#8454f0', 'finish': 'pearl', 'eyes': 'almond', 'hat': {'id': 'crown', 'color': '#e2b23c'}, 'glasses': None, 'scarf': None},
        'key': 'aaaaaaaaaaaaaaaa', 'pictures': True, 'chosen': True,
        'household': {'look': {'tint': '#8866c6', 'iris': '#8454f0', 'finish': 'clear', 'eyes': 'round', 'hat': None, 'glasses': None, 'scarf': None},
                      'key': '0000000000000000', 'pictures': False, 'chosen': False, 'description': ''},
        'can_set_household': True,
    }
    bob = {
        'own': {'tint': '#2fa79a', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round', 'hat': None, 'glasses': None, 'scarf': None},
        'look': {'tint': '#2fa79a', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round', 'hat': None, 'glasses': None, 'scarf': None},
        'key': 'bbbbbbbbbbbbbbbb', 'pictures': True, 'chosen': True,
        'household': alice['household'],
        'can_set_household': False,
    }
    storage = {
        'chauffeur_member_id': 'alice',
        'chauffeur_argyle_look::alice': json.dumps(alice),
        'chauffeur_argyle_look::bob': json.dumps(bob),
    }
    tail = r"""
(async () => {
  const { hero, tab } = h.makeSlots();
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.attach(tab);
  const aliceSrc = tab.querySelector('.argyle-char-still-img').src;

  // Switch to Bob (cached): must immediately show Bob, never Alice!
  h.setAuthToken('tok-bob');
  window.ArgyleCharacter.setMember('bob', { skipFetch: true });
  const bobSrc = tab.querySelector('.argyle-char-still-img').src;

  // Switch to Eve (uncached): must NEVER show Bob or Alice!
  h.setAuthToken('tok-eve');
  window.ArgyleCharacter.setMember('eve', { skipFetch: true });
  const eveImg = tab.querySelector('.argyle-char-still-img');
  console.log(JSON.stringify({
    aliceSrc, bobSrc, eveHidden: eveImg.hidden, eveSrc: eveImg.src,
  }));
})();
"""
    got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness({ storage: ' + json.dumps(storage) + ', authToken: "tok-alice" });\n' + _load_scripts() + tail)
    check('aaaaaaaaaaaaaaaa' in got['aliceSrc'] and 'tok-alice' in got['aliceSrc'], f'alice wrong: {got}')
    check('bbbbbbbbbbbbbbbb' in got['bobSrc'] and 'tok-bob' in got['bobSrc'], f'bob wrong: {got}')
    check('aaaaaaaaaaaaaaaa' not in got['bobSrc'], f'leaked alice to bob: {got}')
    check(got['eveHidden'] and got['eveSrc'] == '', f'leaked previous member to uncached eve: {got}')


def scenario_picture_route_with_auth_enforced_uses_member_token():
    from argyle_look_helpers import LookFixture, images
    from fastapi.testclient import TestClient
    from services import argyle_look as looks, storage
    import main

    fx = LookFixture()
    fx.setUp()
    try:
        fx.settings['auth_enforce'] = True
        token = storage.create_member_token('look-test')
        look_key = looks.key({'tint': '#4f8fd6'})
        client = TestClient(main.app)
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            looks.save_pictures(look_key, images())
            unauth = client.get(f'/api/argyle/look/pictures/{look_key}/idle_light.webp')
            check(unauth.status_code in (401, 403), f'expected 401/403 without token under auth_enforce, got {unauth.status_code}')
            authed = client.get(f'/api/argyle/look/pictures/{look_key}/idle_light.webp?member_token={token}')
            check(authed.status_code == 200 and authed.headers.get('content-type') == 'image/webp',
                  f'chfAuthUrl member_token query failed: {authed.status_code} {authed.headers}')
    finally:
        fx.tearDown()


def scenario_parts_in_flight_superseded_all_four_ways():
    """Part A #1: superseding an in-flight part download via member change, dispose,
    context loss, or undressing must clear partsLoadInFlight, settle every waiting
    promise, and let the next requested outfit be worn."""
    def make_look(hat_id, tint='#4f8fd6'):
        return {
            'tint': tint, 'iris': '#8454f0', 'finish': 'clear', 'eyes': 'round',
            'hat': ({'id': hat_id, 'color': '#d65f5f'} if hat_id else None),
            'glasses': None, 'scarf': None,
        }

    def make_payload(key, look):
        return {
            'status': 'success', 'own': look, 'look': look, 'key': key,
            'pictures': True, 'chosen': True,
            'household': {'look': make_look(None, '#8866c6'), 'key': '0000000000000000', 'pictures': True, 'chosen': False, 'description': ''},
            'can_set_household': True,
        }

    # 1a. Member change during a held part download + queued outfit -> new member wears new outfit
    tail_member = r"""
(async () => {
  const { hero } = h.makeSlots();
  window.ArgyleCharacter.setMember('alice', { skipFetch: true });
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(15);

  // Start a held part download for alice (beanie), and queue another (crown) via editor/applyLookState
  h.setDeferPartsLoad(true);
  window.ArgyleCharacter.applyLookState(BEANIE_A);
  await h.flushMicrotasks();
  const heldCount = h.pendingPartLoadsCount;

  // Also grab a waiting promise via editor acquire? Better: use setMember while beanie is held,
  // then ask for wizard hat for bob — must NOT hang behind alice's held beanie!
  h.setDeferPartsLoad(false);
  window.ArgyleCharacter.setMember('bob', { skipFetch: true });
  window.ArgyleCharacter.applyLookState(WIZARD_B);
  await h.flushAll(15);
  const bobSigBeforeOldResolves = window.ArgyleCharacter._stats().appliedPartsIdSig;

  // Now alice's old held beanie finally resolves -> must dispose itself and NOT clobber bob's wizard!
  const disposedBefore = h.stats.partDisposes;
  h.resolveAllPartLoads();
  await h.flushAll(10);
  const bobSigAfterOldResolves = window.ArgyleCharacter._stats().appliedPartsIdSig;
  const disposedAfter = h.stats.partDisposes;

  // Also verify waiting promises settle when setMember supersedes a queued editor look
  const stage = document.createElement('div');
  const ctrl = await window.ArgyleCharacter.acquireForEditor(stage, { initialLook: BARE_LOOK });
  h.setDeferPartsLoad(true);
  const p1 = ctrl.setLook(BEANIE_A.look);
  await h.flushMicrotasks();
  let p2Settled = false;
  const p2 = ctrl.setLook(CROWN_A.look).then(v => { p2Settled = true; return v; });
  window.ArgyleCharacter.setMember('carol', { skipFetch: true });
  await h.flushMicrotasks();
  h.resolveAllPartLoads();
  await p1;
  const p2Val = await p2;
  ctrl.release();

  console.log(JSON.stringify({ heldCount, bobSigBeforeOldResolves, bobSigAfterOldResolves, disposedBefore, disposedAfter, p2Settled, p2Val }));
})();
""".replace('BEANIE_A', json.dumps(make_payload('aaaa1111aaaa1111', make_look('beanie')))) \
   .replace('CROWN_A', json.dumps(make_payload('aaaa2222aaaa2222', make_look('crown')))) \
   .replace('WIZARD_B', json.dumps(make_payload('bbbb3333bbbb3333', make_look('wizard', '#2fa79a')))) \
   .replace('BARE_LOOK', json.dumps(make_look(None)))
    got_m = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail_member)
    check(got_m['heldCount'] == 1, f'part load was not held: {got_m}')
    check(got_m['bobSigBeforeOldResolves'] == 'wizard||', f'member change stuck partsLoadInFlight: {got_m}')
    check(got_m['bobSigAfterOldResolves'] == 'wizard||' and got_m['disposedAfter'] > got_m['disposedBefore'],
          f'stale beanie clobbered bob or leaked: {got_m}')
    check(got_m['p2Settled'] is True, f'queued promise did not settle on setMember: {got_m}')

    # 1b. Dispose during a held part download -> waiting promise settles & next outfit wears cleanly
    tail_dispose = r"""
(async () => {
  const stage = document.createElement('div');
  const ctrl = await window.ArgyleCharacter.acquireForEditor(stage, { initialLook: BARE_LOOK });
  h.setDeferPartsLoad(true);
  const p1 = ctrl.setLook(BEANIE_A.look);
  await h.flushMicrotasks();
  let p2Settled = false;
  const p2 = ctrl.setLook(CROWN_A.look).then(v => { p2Settled = true; return v; });
  // Release while home is closed -> disposes renderer!
  ctrl.release();
  await h.flushMicrotasks();
  const settledOnDispose = p2Settled;

  // Re-open editor immediately with a new outfit while old beanie is STILL held
  h.setDeferPartsLoad(false);
  const ctrl2 = await window.ArgyleCharacter.acquireForEditor(stage, { initialLook: WIZARD_B.look });
  await h.flushAll(10);
  const wornAfterReboot = window.ArgyleCharacter._stats().appliedPartsIdSig;
  h.resolveAllPartLoads();
  await p1;
  await p2;
  ctrl2.release();
  console.log(JSON.stringify({ settledOnDispose, wornAfterReboot }));
})();
""".replace('BEANIE_A', json.dumps(make_payload('aaaa1111aaaa1111', make_look('beanie')))) \
   .replace('CROWN_A', json.dumps(make_payload('aaaa2222aaaa2222', make_look('crown')))) \
   .replace('WIZARD_B', json.dumps(make_payload('bbbb3333bbbb3333', make_look('wizard')))) \
   .replace('BARE_LOOK', json.dumps(make_look(None)))
    got_d = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail_dispose)
    check(got_d['settledOnDispose'] is True and got_d['wornAfterReboot'] == 'wizard||',
          f'dispose left partsLoadInFlight stuck or promise unsettled: {got_d}')

    # 1c. Context loss during a held part download -> waiting promise settles & restored renderer wears new outfit
    tail_ctx = r"""
(async () => {
  const stage = document.createElement('div');
  const ctrl = await window.ArgyleCharacter.acquireForEditor(stage, { initialLook: BARE_LOOK });
  h.setDeferPartsLoad(true);
  const p1 = ctrl.setLook(BEANIE_A.look);
  await h.flushMicrotasks();
  let p2Settled = false;
  const p2 = ctrl.setLook(CROWN_A.look).then(v => { p2Settled = true; return v; });
  h.triggerContextLoss();
  await h.flushMicrotasks();
  const settledOnLoss = p2Settled;

  h.setDeferPartsLoad(false);
  h.triggerContextRestored();
  await h.flushAll(15);
  await ctrl.setLook(WIZARD_B.look);
  await h.flushAll(10);
  const wornAfterRestore = window.ArgyleCharacter._stats().appliedPartsIdSig;
  h.resolveAllPartLoads();
  await p1;
  await p2;
  ctrl.release();
  console.log(JSON.stringify({ settledOnLoss, wornAfterRestore }));
})();
""".replace('BEANIE_A', json.dumps(make_payload('aaaa1111aaaa1111', make_look('beanie')))) \
   .replace('CROWN_A', json.dumps(make_payload('aaaa2222aaaa2222', make_look('crown')))) \
   .replace('WIZARD_B', json.dumps(make_payload('bbbb3333bbbb3333', make_look('wizard')))) \
   .replace('BARE_LOOK', json.dumps(make_look(None)))
    got_c = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail_ctx)
    check(got_c['settledOnLoss'] is True and got_c['wornAfterRestore'] == 'wizard||',
          f'context loss left partsLoadInFlight stuck or promise unsettled: {got_c}')

    # 1d. Undressing during a held part download -> waiting promise settles, bare applied, next outfit wears cleanly
    tail_undress = r"""
(async () => {
  const stage = document.createElement('div');
  const ctrl = await window.ArgyleCharacter.acquireForEditor(stage, { initialLook: BARE_LOOK });
  h.setDeferPartsLoad(true);
  const p1 = ctrl.setLook(BEANIE_A.look);
  await h.flushMicrotasks();
  let p2Settled = false;
  const p2 = ctrl.setLook(CROWN_A.look).then(v => { p2Settled = true; return v; });
  await ctrl.setLook(BARE_LOOK);
  await h.flushMicrotasks();
  const settledOnUndress = p2Settled;
  const sigAfterUndress = window.ArgyleCharacter._stats().appliedPartsIdSig;

  h.setDeferPartsLoad(false);
  await ctrl.setLook(WIZARD_B.look);
  await h.flushAll(10);
  const wornAfterUndress = window.ArgyleCharacter._stats().appliedPartsIdSig;
  h.resolveAllPartLoads();
  await p1;
  await p2;
  ctrl.release();
  console.log(JSON.stringify({ settledOnUndress, sigAfterUndress, wornAfterUndress }));
})();
""".replace('BEANIE_A', json.dumps(make_payload('aaaa1111aaaa1111', make_look('beanie')))) \
   .replace('CROWN_A', json.dumps(make_payload('aaaa2222aaaa2222', make_look('crown')))) \
   .replace('WIZARD_B', json.dumps(make_payload('bbbb3333bbbb3333', make_look('wizard')))) \
   .replace('BARE_LOOK', json.dumps(make_look(None)))
    got_u = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail_undress)
    check(got_u['settledOnUndress'] is True and got_u['sigAfterUndress'] == '' and got_u['wornAfterUndress'] == 'wizard||',
          f'undressing left partsLoadInFlight stuck or promise unsettled: {got_u}')


def scenario_quiet_capture_interrupted_by_busy_or_hidden_releases_and_retries():
    """Part A #2: quiet background capture interrupted by listening, twin, or hidden
    must release the renderer when home is closed and automatically retry when free."""
    custom = {
        'status': 'success',
        'own': {'tint': '#2fa79a', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round',
                'hat': {'id': 'beanie', 'color': '#d65f5f'}, 'glasses': None, 'scarf': None},
        'look': {'tint': '#2fa79a', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round',
                 'hat': {'id': 'beanie', 'color': '#d65f5f'}, 'glasses': None, 'scarf': None},
        'key': '7777888899990000', 'pictures': False, 'chosen': True,
        'household': {'look': {'tint': '#8866c6', 'iris': '#8454f0', 'finish': 'clear', 'eyes': 'round', 'hat': None, 'glasses': None, 'scarf': None},
                      'key': '0000000000000000', 'pictures': True, 'chosen': False, 'description': ''},
        'can_set_household': False,
    }
    for mode in ('listening', 'twin', 'hidden'):
        tail = r"""
(async () => {
  const { tab } = h.makeSlots();
  h.setLookMeHandler(() => ({ status: 200, body: CUSTOM }));
  window.ArgyleOrb.attach(tab);
  await window.ArgyleCharacter.setMember('quiet-user');
  // Boot quiet capture and run 2 slices (not all 16)
  h.runOneIdle(); // boots WebGL2
  await h.flushMicrotasks();
  h.runOneIdle(); // slice 0
  await h.flushMicrotasks();
  h.runOneIdle(); // slice 1
  await h.flushMicrotasks();
  const readyMid = window.ArgyleCharacter._stats().ready;
  const disposesBefore = h.stats.webgl2Disposes;

  // Interrupt mid-capture!
  if (MODE === 'listening') {
    window.ChauffeurPhoneVoice = { state: 'listening' };
    h.runOneIdle(); // step sees busy
  } else if (MODE === 'twin') {
    document.body.dataset.houseScene = 'exterior';
    h.runOneIdle(); // step sees busy
  } else {
    h.setDocumentHidden(true);
  }
  await h.flushMicrotasks();
  const readyAfterInterrupt = window.ArgyleCharacter._stats().ready;
  const disposesAfterInterrupt = h.stats.webgl2Disposes;
  const postsDuringInterrupt = h.stats.picturePosts.length;

  // Now phone is free again -> capture MUST restart, finish all 16, upload, and dispose!
  if (MODE === 'listening') {
    window.ChauffeurPhoneVoice.state = 'idle';
  } else if (MODE === 'twin') {
    delete document.body.dataset.houseScene;
  } else {
    h.setDocumentHidden(false);
  }
  await h.flushAll(60, 100);
  console.log(JSON.stringify({
    mode: MODE,
    readyMid, readyAfterInterrupt,
    disposesBefore, disposesAfterInterrupt,
    postsDuringInterrupt,
    postsAfterFree: h.stats.picturePosts.length,
    readyAfterDone: window.ArgyleCharacter._stats().ready,
    lookPictures: window.ArgyleCharacter._stats().lookPictures,
  }));
})();
""".replace('CUSTOM', json.dumps(custom)).replace('MODE', json.dumps(mode))
        got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail)
        check(got['readyMid'] is True, f'{mode}: quiet capture did not boot before interrupt: {got}')
        check(got['readyAfterInterrupt'] is False and got['disposesAfterInterrupt'] > got['disposesBefore'],
              f'{mode}: renderer stayed alive after interrupt with home closed: {got}')
        check(got['postsDuringInterrupt'] == 0, f'{mode}: uploaded during interrupt: {got}')
        check(got['postsAfterFree'] == 1 and got['lookPictures'] is True and got['readyAfterDone'] is False,
              f'{mode}: capture did not restart and finish once free: {got}')


def scenario_extra_capture_job_keeps_own_outfit_when_live_changes():
    """Part A #3: an extra capture job (household look) must render ALL 16 pictures
    with its own outfit even if the live character's outfit changes midway."""
    crown_look = {'tint': '#d65f86', 'iris': '#8454f0', 'finish': 'pearl', 'eyes': 'round',
                  'hat': {'id': 'crown', 'color': '#e2b23c'}, 'glasses': None, 'scarf': None}
    bare_look = {'tint': '#2fa79a', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round',
                 'hat': None, 'glasses': None, 'scarf': None}
    beanie_look = {'tint': '#4f8fd6', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round',
                   'hat': {'id': 'beanie', 'color': '#d65f5f'}, 'glasses': None, 'scarf': None}
    start_payload = {
        'status': 'success', 'own': crown_look, 'look': crown_look, 'key': '1111aaaa1111aaaa',
        'pictures': True, 'chosen': True,
        'household': {'look': crown_look, 'key': 'hh00crown0000001', 'pictures': False, 'chosen': True, 'description': ''},
        'can_set_household': True,
    }
    bare_payload = {
        'status': 'success', 'own': bare_look, 'look': bare_look, 'key': '2222bbbb2222bbbb',
        'pictures': True, 'chosen': True,
        'household': {'look': crown_look, 'key': 'hh00crown0000001', 'pictures': False, 'chosen': True, 'description': ''},
        'can_set_household': True,
    }
    beanie_payload = {
        'status': 'success', 'own': beanie_look, 'look': beanie_look, 'key': '3333cccc3333cccc',
        'pictures': True, 'chosen': True,
        'household': {'look': crown_look, 'key': 'hh00crown0000001', 'pictures': False, 'chosen': True, 'description': ''},
        'can_set_household': True,
    }
    tail = r"""
(async () => {
  const { hero } = h.makeSlots();
  window.ArgyleCharacter.setMember('parent-a', { skipFetch: true });
  window.ArgyleCharacter.applyLookState(START_PAYLOAD);
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(15);

  // Queue household extra job whose parts sig INITIALLY matches live (both wear crown!)
  h.stats.offscreenRenders.length = 0;
  window.ArgyleCharacter.queuePictureCapture('hh00crown0000001', CROWN_LOOK);
  await h.flushMicrotasks();
  // Run first 3 slices while live wears crown
  for (let i = 0; i < 3; i++) { h.runOneIdle(); await h.flushMicrotasks(); }
  // Midway, live character undresses to bare!
  window.ArgyleCharacter.applyLookState(BARE_PAYLOAD);
  await h.flushMicrotasks();
  for (let i = 0; i < 3; i++) { h.runOneIdle(); await h.flushMicrotasks(); }
  // Midway again, live character puts on beanie!
  window.ArgyleCharacter.applyLookState(BEANIE_PAYLOAD);
  await h.flushAll(35);

  const hhPost = h.stats.picturePosts.find(p => p.key === 'hh00crown0000001');
  const renderedHats = h.stats.offscreenRenders.map(r => r.partsTag ? JSON.parse(r.partsTag).hat?.id : null);
  const renderedTints = h.stats.offscreenRenders.map(r => r.lookTint);
  console.log(JSON.stringify({
    posted: !!hhPost,
    renderCount: h.stats.offscreenRenders.length,
    allCrown: renderedHats.length === 16 && renderedHats.every(id => id === 'crown'),
    allCrownTint: renderedTints.length === 16 && renderedTints.every(t => t === '#d65f86'),
    renderedHats,
  }));
})();
""".replace('START_PAYLOAD', json.dumps(start_payload)) \
   .replace('BARE_PAYLOAD', json.dumps(bare_payload)) \
   .replace('BEANIE_PAYLOAD', json.dumps(beanie_payload)) \
   .replace('CROWN_LOOK', json.dumps(crown_look))
    got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail)
    check(got['posted'] and got['allCrown'] and got['allCrownTint'],
          f'extra job rendered wrong/undressed outfit when live changed midway: {got}')


def scenario_cold_start_makes_single_look_me_request():
    """Part A #4: cold start (setMember followed by onHomeOpened) must make ONE
    GET api/argyle/look/me request, not two identical ones."""
    # Case A: onHomeOpened called synchronously while setMember's look/me is still in flight
    tail_a = r"""
(async () => {
  const { hero } = h.makeSlots();
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.setMember('cold-a');
  window.ArgyleCharacter.onHomeOpened();
  h.resolveDeferredLookMe({
    status: 'success', own: null,
    look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null },
    key: '0000000000000000', pictures: true, chosen: false,
    household: { look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null }, key: '0000000000000000', pictures: true, chosen: false, description: '' },
    can_set_household: true,
  });
  await h.flushAll(10);
  const coldCalls = h.stats.fetches.filter(f => f.url.includes('api/argyle/look/me')).length;
  // Closing and reopening home later SHOULD refresh look/me again
  window.ArgyleCharacter.onHomeClosed();
  window.ArgyleCharacter.onHomeOpened();
  h.resolveDeferredLookMe({
    status: 'success', own: null,
    look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null },
    key: '0000000000000000', pictures: true, chosen: false,
    household: { look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null }, key: '0000000000000000', pictures: true, chosen: false, description: '' },
    can_set_household: true,
  });
  await h.flushAll(10);
  const reopenCalls = h.stats.fetches.filter(f => f.url.includes('api/argyle/look/me')).length;
  console.log(JSON.stringify({ coldCalls, reopenCalls }));
})();
"""
    got_a = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness({ deferLookMe: true });\n' + _load_scripts() + tail_a)
    check(got_a['coldCalls'] == 1, f'cold start fired duplicate in-flight look/me requests: {got_a}')
    check(got_a['reopenCalls'] == 2, f'home reopen did not refresh look/me: {got_a}')

    # Case B: setMember's look/me finishes before first onHomeOpened (still cold start -> 1 request!)
    tail_b = r"""
(async () => {
  const { hero } = h.makeSlots();
  window.ArgyleOrb.attach(hero);
  await window.ArgyleCharacter.setMember('cold-b');
  window.ArgyleCharacter.onHomeOpened();
  await h.flushAll(10);
  const coldCalls = h.stats.fetches.filter(f => f.url.includes('api/argyle/look/me')).length;
  console.log(JSON.stringify({ coldCalls }));
})();
"""
    got_b = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail_b)
    check(got_b['coldCalls'] == 1, f'cold start fired duplicate look/me after setMember settled: {got_b}')


def scenario_child_channel_list_shows_argyle_sender_name():
    """Part A #5: renderChannelList() must preview Argyle's last message to a child as
    'Argyle: Hi Pip!' rather than '?: Hi Pip!'."""
    import re
    app_src = read('templates/app.html')
    m = re.search(r'function renderChannelList\(\)\s*\{.*?\n        \}', app_src, re.S)
    check(bool(m), 'could not locate renderChannelList in templates/app.html')
    script = r"""
const listEl = { innerHTML: '' };
const searchInput = { value: '' };
global.window = global;
global.document = {
  getElementById(id) { return id === 'channel-list' ? listEl : null; },
  querySelector(sel) { return sel === '.pwa-conversation-search input' ? searchInput : null; },
};
let selectedMemberId = 'pip';
let membersData = [{ id: 'pip', name: 'Pip' }, { id: 'mom', name: 'Avery' }];
let channelsData = [{
  id: 'dm_argyle', kind: 'dm', member_ids: ['pip', 'argyle'], unread: 1,
  last_message: { sender_member_id: 'argyle', body: 'Hi Pip!', ts: 1700000000 },
}, {
  id: 'dm_mom', kind: 'dm', member_ids: ['pip', 'mom'], unread: 0,
  last_message: { sender_member_id: 'mom', body: 'Dinner soon', ts: 1700000000 },
}];
function pwaIsAdult() { return false; }
function channelDisplay(c) { return { name: c.id === 'dm_argyle' ? 'Argyle' : 'Avery', color: '#8866c6', avatar: null }; }
function avatarInner() { return '<span>A</span>'; }
function mfEscape(s) { return String(s || ''); }
function momentPreviewLabel() { return 'Photo'; }
function pwaFilterConversations() {}
""" + m.group(0) + r"""
renderChannelList();
console.log(JSON.stringify({ html: listEl.innerHTML }));
"""
    got = run_node(script)
    check('Argyle: Hi Pip!' in got['html'], f'Argyle preview missing in child channel list: {got["html"]}')
    check('?: Hi Pip!' not in got['html'], f'Argyle preview still showed "?:" to child: {got["html"]}')


def scenario_household_pictures_have_separate_capture_address_and_parent_only():
    tail = r"""
(async () => {
  const {hero,tab} = h.makeSlots();
  const look={tint:'#2fa79a',hat:{id:'crown',color:'#d9ab42'}};
  const data={look,key:'aaaa1111aaaa1111',picture_key:'aaaa1111aaaa1111',pictures:true,chosen:true,own:null,
    household:{look,key:'aaaa1111aaaa1111',picture_key:'h-aaaa1111aaaa1111',pictures:false,chosen:true},can_set_household:IS_PARENT};
  h.setLookMeHandler(() => ({status:200,body:data}));
  window.ArgyleOrb.attach(hero);window.ArgyleOrb.attach(tab);
  await window.ArgyleCharacter.setMember('tester');
  window.ArgyleCharacter.onGreetingReady(); await h.flushAll(100);
  console.log(JSON.stringify({posts:h.stats.picturePosts,src:tab.querySelector('.argyle-char-still-img').src}));
})();
"""
    for parent in (False, True):
        got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail.replace('IS_PARENT', json.dumps(parent)))
        if parent:
            check(len(got['posts']) == 1 and got['posts'][0]['scope'] == 'household', f'parent did not draw household set after voice change: {got}')
            check('/h-aaaa1111aaaa1111/' in got['src'], f'parent kept personal picture address: {got}')
        else:
            check(not got['posts'], f'child attempted household publication: {got}')


def scenario_editor_pending_borrow_cancellation_and_context_recovery():
    tail = r"""
(async () => {
  const { hero, tile } = h.makeSlots();
  const ac = new AbortController();
  const first = window.ArgyleCharacter.acquireForEditor(tile, {initialLook:{tint:'#123456',hat:{id:'crown',color:'#aabbcc'}}, signal:ac.signal});
  await h.flushMicrotasks();
  ac.abort();
  const bc = new AbortController();
  const second = window.ArgyleCharacter.acquireForEditor(hero, {initialLook:{tint:'#654321'}, signal:bc.signal});
  await h.flushAll(30);
  const b = await second;
  const a = await first;
  a.release();
  const stillBorrowed = window.ArgyleCharacter._stats().editorBorrowed;
  b.setMood('thinking');
  h.setDocumentHidden(true); h.triggerContextLoss(); h.setDocumentHidden(false);
  await h.flushAll(50);
  const recovered = await b.setLook({tint:'#654321'});
  const available = b.webglAvailable;
  b.release();
  console.log(JSON.stringify({stillBorrowed,recovered,available,borrowed:window.ArgyleCharacter._stats().editorBorrowed, canvases:hero.querySelectorAll('canvas').length}));
})();
"""
    got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness();\n' + _load_scripts() + tail)
    check(got['stillBorrowed'], f'stale borrow released new editor: {got}')
    check(got['recovered'] or not got['available'], f'lost editor preview stayed falsely available: {got}')
    check(not got['borrowed'] and got['canvases'] == 0, f'editor retained shared canvas: {got}')


def scenario_uncached_member_resets_live_outfit_before_hold_expires():
    tail = r"""
(async () => {
  const { hero } = h.makeSlots();
  window.ArgyleCharacter.setMember('a', {skipFetch:true});
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(30);
  window.ArgyleCharacter.applyLookState({look:{tint:'#123456',hat:{id:'crown',color:'#aabbcc'}},key:'aaaaaaaaaaaaaaaa',chosen:true,pictures:true});
  await h.flushAll(20);
  window.ArgyleCharacter.onHomeClosed();
  window.ArgyleCharacter.setMember('b');
  window.ArgyleCharacter.onHomeOpened();
  window.ArgyleCharacter.onGreetingReady();
  await h.flushAll(30,100);
  console.log(JSON.stringify({look:h.stats.setLooks.at(-1), sig:window.ArgyleCharacter._stats().appliedPartsIdSig, live:hero.classList.contains('argyle-char-live')}));
})();
"""
    got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness({deferLookMe:true});\n' + _load_scripts() + tail)
    check(got['look']['tint'] == '#8866c6' and got['sig'] == '', f'old member outfit survived timeout: {got}')


SCENARIOS = [v for k, v in sorted(globals().items()) if k.startswith('scenario_')]

if __name__ == '__main__':
    for fn in SCENARIOS:
        fn()
        print('  ok   ', fn.__name__)
    print(f'PASSED {len(SCENARIOS)} argyle look client scenarios')
