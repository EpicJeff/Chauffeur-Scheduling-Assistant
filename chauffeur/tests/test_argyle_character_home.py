"""Contract tests for Drop on Argyle home (static/argyle_character_home.js +
static/argyle_orb.js seam + templates/app.html wiring), running the real
scripts under Node with DOM/WebGL2/loader stubs — no browser required.

Run from chauffeur/ with HA_BASE_URL unset:
  python tests/test_argyle_character_home.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from harness import check  # noqa: E402


def read(rel):
    path = os.path.join(ROOT, *rel.split('/'))
    if not os.path.exists(path):
        return ''
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def run_node_script(script):
    node = shutil.which('node')
    if not node:
        raise RuntimeError('node is not installed')
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'char_home_test.js')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(script)
        out = subprocess.run([node, path], capture_output=True, text=True, timeout=30)
    check(out.returncode == 0, 'node test threw: ' + (out.stderr or out.stdout).strip()[:1200])
    lines = [l for l in out.stdout.strip().splitlines() if l.strip()]
    return json.loads(lines[-1])


NODE_HARNESS = r"""
function makeHarness(opts) {
  opts = opts || {};
  const stats = {
    webgl1Contexts: 0,
    webgl2Contexts: 0,
    webgl2Calls: 0,
    ctx2dContexts: 0,
    orbDrawArrays: 0,
    charRenders: 0,
    charBuilds: 0,
    charWarms: 0,
    charDisposes: 0,
    rendererDisposes: 0,
    imports: [],
    fetches: [],
    rafQueue: [],
    ricQueue: [],
    timeouts: [],
    pixelRatios: [],
    darkChanges: [],
    statesApplied: [],
    posesApplied: [],
    levelsApplied: [],
    loseContextCalls: 0,
  };
  const allEls = [];
  const webgl2Canvases = [];
  const storageMap = new Map(Object.entries(opts.storage || {}));
  let nowMs = opts.startMs || 1000;
  let nextRafId = 1;
  let nextRicId = 1;
  let nextTimerId = 1;

  function makeClassList(el) {
    return {
      add(...cs) {
        const cur = new Set((el.className || '').split(/\s+/).filter(Boolean));
        cs.forEach(c => cur.add(c));
        el.className = [...cur].join(' ');
      },
      remove(...cs) {
        const cur = new Set((el.className || '').split(/\s+/).filter(Boolean));
        cs.forEach(c => cur.delete(c));
        el.className = [...cur].join(' ');
      },
      contains(c) {
        return (el.className || '').split(/\s+/).includes(c);
      },
      toggle(c, force) {
        const has = this.contains(c);
        const on = force === undefined ? !has : !!force;
        if (on) this.add(c); else this.remove(c);
        return on;
      }
    };
  }

  function matchSel(el, sel) {
    if (!el || !sel) return false;
    for (const part of String(sel).split(',').map(s => s.trim()).filter(Boolean)) {
      if (part.startsWith('#')) {
        if ((el.id || el.attrs.id) === part.slice(1)) return true;
      } else if (part.startsWith('.')) {
        const cls = part.slice(1);
        if ((el.className || '').split(/\s+/).includes(cls)) return true;
      } else if (part.startsWith('[')) {
        const m = /^\[([^=\]]+)(?:="([^"]*)")?\]$/.exec(part);
        if (m && Object.prototype.hasOwnProperty.call(el.attrs, m[1])) {
          if (m[2] === undefined || el.attrs[m[1]] === m[2]) return true;
        }
      } else if (el.tagName === part.toUpperCase()) {
        return true;
      }
    }
    return false;
  }

  function findDescendants(root, sel, out) {
    for (const c of root.children) {
      if (matchSel(c, sel)) out.push(c);
      findDescendants(c, sel, out);
    }
    return out;
  }

  function makeEl(tag) {
    const el = {
      tagName: String(tag).toUpperCase(),
      attrs: {},
      dataset: {},
      style: {
        _props: {},
        setProperty(k, v) { this._props[k] = String(v); },
        removeProperty(k) { delete this._props[k]; },
        getPropertyValue(k) { return this._props[k] || ''; },
      },
      children: [],
      parentNode: null,
      isConnected: true,
      hidden: false,
      width: 0,
      height: 0,
      _cssSize: opts.defaultSize || 96,
      _innerHTML: '',
      _listeners: {},
      setAttribute(k, v) { el.attrs[k] = String(v); },
      getAttribute(k) { return Object.prototype.hasOwnProperty.call(el.attrs, k) ? el.attrs[k] : null; },
      removeAttribute(k) { delete el.attrs[k]; },
      addEventListener(ev, fn) { (el._listeners[ev] = el._listeners[ev] || []).push(fn); },
      removeEventListener(ev, fn) {
        el._listeners[ev] = (el._listeners[ev] || []).filter(f => f !== fn);
      },
      appendChild(child) {
        if (child.parentNode && child.parentNode !== el) {
          child.parentNode.removeChild(child);
        } else if (child.parentNode === el) {
          el.children = el.children.filter(c => c !== child);
        }
        el.children.push(child);
        child.parentNode = el;
        return child;
      },
      insertBefore(child, ref) {
        if (child.parentNode) child.parentNode.removeChild(child);
        const idx = ref ? el.children.indexOf(ref) : -1;
        if (idx >= 0) el.children.splice(idx, 0, child);
        else el.children.unshift(child);
        child.parentNode = el;
        return child;
      },
      removeChild(child) {
        const idx = el.children.indexOf(child);
        if (idx >= 0) el.children.splice(idx, 1);
        if (child.parentNode === el) child.parentNode = null;
        return child;
      },
      remove() {
        if (el.parentNode) el.parentNode.removeChild(el);
      },
      matches(sel) { return matchSel(el, sel); },
      closest(sel) {
        let cur = el;
        while (cur) {
          if (matchSel(cur, sel)) return cur;
          cur = cur.parentNode;
        }
        return null;
      },
      querySelector(sel) { return findDescendants(el, sel, [])[0] || null; },
      querySelectorAll(sel) { return findDescendants(el, sel, []); },
      getBoundingClientRect() {
        if (el.hidden) return { width: 0, height: 0, left: 0, top: 0, right: 0, bottom: 0 };
        const s = el._cssSize;
        return { width: s, height: s, left: 0, top: 0, right: s, bottom: s };
      },
      get firstChild() { return el.children[0] || null; },
      get firstElementChild() { return el.children[0] || null; },
      getContext(kind) {
        if (kind === 'webgl2') {
          stats.webgl2Calls++;
          if (opts.noWebGL2 || (opts.refuseReplacement && stats.webgl2Calls > 1)) return null;
          stats.webgl2Contexts++;
          webgl2Canvases.push(el);
          let lost = false;
          const ctx = {
            _lost: false,
            isContextLost: () => lost,
            _setLost: (v) => { lost = !!v; ctx._lost = lost; },
            getError: () => 0,
            NO_ERROR: 0,
            getExtension(name) {
              if (name === 'WEBGL_lose_context') {
                return {
                  loseContext() {
                    stats.loseContextCalls++;
                    lost = true;
                    // Async context lost event, like real browsers
                    Promise.resolve().then(() => {
                      const ev = { preventDefault() {}, defaultPrevented: false };
                      for (const fn of (el._listeners['webglcontextlost'] || []).slice()) fn(ev);
                    });
                  }
                };
              }
              return null;
            },
          };
          el._gl2 = ctx;
          if (webgl2Canvases.filter(c => c._gl2 && !c._gl2.isContextLost()).length > 1) throw Error('two live character contexts');
          return ctx;
        }
        if (kind === 'webgl' || kind === 'experimental-webgl') {
          if (opts.noWebGL1) return null;
          stats.webgl1Contexts++;
          return {
            VERTEX_SHADER: 35633, FRAGMENT_SHADER: 35632, COMPILE_STATUS: 35713,
            LINK_STATUS: 35714, ARRAY_BUFFER: 34962, STATIC_DRAW: 35044,
            FLOAT: 5126, TRIANGLES: 4, COLOR_BUFFER_BIT: 16384, SCISSOR_TEST: 3089,
            createShader: () => ({}), shaderSource: () => {}, compileShader: () => {},
            getShaderParameter: () => true, getShaderInfoLog: () => '',
            createProgram: () => ({}), attachShader: () => {}, linkProgram: () => {},
            getProgramParameter: () => true, getProgramInfoLog: () => '', useProgram: () => {},
            createBuffer: () => ({}), bindBuffer: () => {}, bufferData: () => {},
            getAttribLocation: () => 0, enableVertexAttribArray: () => {},
            vertexAttribPointer: () => {}, getUniformLocation: (_, n) => n,
            uniform1f: () => {}, uniform2f: () => {}, enable: () => {},
            viewport: () => {}, scissor: () => {}, clearColor: () => {}, clear: () => {},
            drawArrays: () => { stats.orbDrawArrays++; },
            getExtension: () => null,
            deleteShader: () => {}, deleteProgram: () => {}, deleteBuffer: () => {},
          };
        }
        if (kind === '2d') {
          stats.ctx2dContexts++;
          return { clearRect: () => {}, drawImage: () => {} };
        }
        return null;
      },
    };
    el.classList = makeClassList(el);
    Object.defineProperty(el, 'id', { set(v) { el.attrs.id = v; }, get() { return el.attrs.id || ''; } });
    Object.defineProperty(el, 'type', { set(v) { el.attrs.type = v; }, get() { return el.attrs.type || ''; } });
    Object.defineProperty(el, 'src', {
      set(v) { el.attrs.src = String(v); },
      get() { return el.attrs.src || ''; },
    });
    Object.defineProperty(el, 'innerHTML', {
      set(v) {
        el._innerHTML = String(v);
        el.children = [];
        if (el._innerHTML.includes('<svg')) {
          const svg = makeEl('svg');
          el.children.push(svg);
        }
      },
      get() { return el._innerHTML; },
    });
    allEls.push(el);
    return el;
  }

  const reducedMql = {
    media: '(prefers-reduced-motion: reduce)',
    matches: !!opts.reducedMotion,
    _listeners: [],
    addEventListener(ev, fn) { if (ev === 'change') this._listeners.push(fn); },
    removeEventListener(ev, fn) { if (ev === 'change') this._listeners = this._listeners.filter(f => f !== fn); },
  };
  const schemeMql = {
    media: '(prefers-color-scheme: dark)',
    matches: !!opts.prefersDark,
    _listeners: [],
    addEventListener(ev, fn) { if (ev === 'change') this._listeners.push(fn); },
    removeEventListener(ev, fn) { if (ev === 'change') this._listeners = this._listeners.filter(f => f !== fn); },
  };
  const ioInstances = [];
  const roInstances = [];
  const moInstances = [];
  const docListeners = {};

  global.window = global;
  global.devicePixelRatio = opts.dpr || 3;
  global.performance = { now: () => nowMs };
  global.localStorage = {
    getItem(k) { return storageMap.has(k) ? storageMap.get(k) : null; },
    setItem(k, v) { storageMap.set(k, String(v)); },
    removeItem(k) { storageMap.delete(k); },
  };
  global.matchMedia = q => {
    if (String(q).includes('prefers-reduced-motion')) return reducedMql;
    if (String(q).includes('prefers-color-scheme: dark')) return schemeMql;
    return { media: String(q), matches: true, addEventListener() {}, removeEventListener() {} };
  };
  global.requestAnimationFrame = fn => {
    const id = nextRafId++;
    stats.rafQueue.push({ id, fn });
    return id;
  };
  global.cancelAnimationFrame = id => {
    stats.rafQueue = stats.rafQueue.filter(x => x.id !== id);
  };
  global.requestIdleCallback = fn => {
    const id = nextRicId++;
    stats.ricQueue.push({ id, fn });
    return id;
  };
  global.cancelIdleCallback = id => {
    stats.ricQueue = stats.ricQueue.filter(x => x.id !== id);
  };
  global.IntersectionObserver = class {
    constructor(cb) { this.cb = cb; this.observed = []; ioInstances.push(this); }
    observe(target) {
      if (!this.observed.includes(target)) this.observed.push(target);
      this.cb([{ target, isIntersecting: target._visible !== false }]);
    }
    unobserve(target) { this.observed = this.observed.filter(t => t !== target); }
    disconnect() { this.observed = []; }
  };
  global.ResizeObserver = class {
    constructor(cb) { this.cb = cb; this.observed = []; roInstances.push(this); }
    observe(target) { if (!this.observed.includes(target)) this.observed.push(target); }
    unobserve(target) { this.observed = this.observed.filter(t => t !== target); }
    disconnect() { this.observed = []; }
  };
  global.MutationObserver = class {
    constructor(cb) { this.cb = cb; this.targets = []; moInstances.push(this); }
    observe(target, init) { this.targets.push({ target, init }); }
    disconnect() { this.targets = []; }
  };

  const htmlEl = makeEl('html');
  htmlEl.className = opts.htmlClass || '';
  for (const [k, v] of Object.entries(opts.htmlAttrs || {})) htmlEl.setAttribute(k, v);
  const bodyEl = makeEl('body');
  global.document = {
    hidden: false,
    visibilityState: 'visible',
    documentElement: htmlEl,
    body: bodyEl,
    baseURI: 'http://localhost:8000/api/hassio_ingress/tok/app',
    createElement: makeEl,
    addEventListener(ev, fn) { (docListeners[ev] = docListeners[ev] || []).push(fn); },
    removeEventListener(ev, fn) { docListeners[ev] = (docListeners[ev] || []).filter(f => f !== fn); },
    getElementById(id) { return allEls.find(e => e.isConnected !== false && (e.id === id || e.attrs.id === id)) || null; },
    querySelector(sel) { return allEls.find(e => e.isConnected !== false && matchSel(e, sel)) || null; },
    querySelectorAll(sel) { return allEls.filter(e => e.isConnected !== false && matchSel(e, sel)); },
  };
  global.addEventListener = () => {};
  global.removeEventListener = () => {};

  let pendingImports = [];
  let pendingWarm = null;

  const mockThree = {
    SRGBColorSpace: 'srgb',
    NoToneMapping: 0,
    Scene: class { constructor() { this.children = []; } add(o) { this.children.push(o); } remove(o) { this.children = this.children.filter(c => c !== o); } },
    PerspectiveCamera: class {
      constructor(fov, aspect, near, far) {
        this.fov = fov; this.aspect = aspect; this.near = near; this.far = far;
        this.position = { set() {} };
      }
      updateProjectionMatrix() {}
      lookAt() {}
      updateMatrixWorld() {}
    },
    WebGLRenderer: class {
      constructor(cfg) {
        this.domElement = cfg.canvas;
        this._gl = cfg.context;
        this._pr = 1;
        this.info = { render: { calls: 4, triangles: 13108 }, programs: [{}, {}] };
      }
      setClearColor() {}
      setPixelRatio(pr) { this._pr = pr; stats.pixelRatios.push(pr); }
      getPixelRatio() { return this._pr; }
      setSize(w, h) {
        this.domElement.width = Math.round(w * this._pr);
        this.domElement.height = Math.round(h * this._pr);
      }
      render() {
        stats.charRenders++;
        if (opts.frameDelayMs) nowMs += opts.frameDelayMs;
      }
      dispose() { stats.rendererDisposes++; }
    },
  };

  const mockCharMod = {
    HOME_CAMERA: { az: 11, el: 6, dist: 2.88, targetY: 0.54, fov: 30 },
    VALID_STATES: ['idle', 'listening', 'thinking', 'speaking', 'done', 'couldnt', 'asking'],
    build(THREE, cfg) {
      stats.charBuilds++;
      let state = 'idle';
      let dark = !!cfg.dark;
      let level = 0;
      stats.darkChanges.push(dark);
      return {
        root: { name: 'argyle_drop' },
        setDark(d) { dark = !!d; stats.darkChanges.push(dark); },
        setState(s) { state = s; stats.statesApplied.push(s); },
        setLevel(l) { level = l; stats.levelsApplied.push(l); },
        pose(s, t, l) { state = s; level = l; stats.posesApplied.push({ s, t, l }); },
        update(dt) {},
        warm(renderer, camera) {
          stats.charWarms++;
          if (opts.failWarm) return Promise.reject(new Error('compile failed'));
          if (opts.deferWarm) {
            return new Promise((res, rej) => { pendingWarm = { res, rej }; });
          }
          return Promise.resolve();
        },
        dispose() { stats.charDisposes++; },
      };
    },
  };

  const pendingFetches = [];
  const failedImports = new Set();
  const fetchFailures = {...(opts.fetchFailures || {})};
  global.fetch = (url) => {
    stats.fetches.push(url);
    const key = Object.keys(fetchFailures).find(k => String(url).includes(k));
    if ((key && fetchFailures[key]-- > 0) || (opts.failMesh && String(url).includes('.mesh.bin'))) return Promise.resolve({ok:false,status:503});
    if (opts.deferFetch) return new Promise((res,rej) => pendingFetches.push(fail => fail ? rej(new Error('fetch failed')) : res({ok:true,arrayBuffer:async()=>new ArrayBuffer(4)})));
    return Promise.resolve({
      ok: true,
      status: 200,
      arrayBuffer: () => Promise.resolve(new Uint8Array([0x44, 0x52, 0x50, 0x32]).buffer),
    });
  };

  const stills = {};
  for (const st of ['idle', 'listening', 'thinking', 'speaking', 'done', 'couldnt', 'asking']) {
    stills[st + '_light'] = 'static/argyle_stills/' + st + '_light.webp?v=1';
    stills[st + '_dark'] = 'static/argyle_stills/' + st + '_dark.webp?v=1';
  }
  stills.small_light = 'static/argyle_stills/small_light.webp?v=1';
  stills.small_dark = 'static/argyle_stills/small_dark.webp?v=1';

  global.ArgyleCharacterConfig = {
    version: opts.version || 'v1',
    threeUrl: 'static/vendor/three-r187/three.module.js?v=1',
    threeCoreUrl: 'static/vendor/three-r187/three.core.js?v=1',
    moduleUrl: 'static/argyle_character.js?v=1',
    meshUrl: 'static/argyle_character.mesh.bin?v=1',
    stills,
    _import(url) {
      stats.imports.push(url);
      if (failedImports.has(url)) return Promise.reject(new Error('cached import failure'));
      if (opts.failThree && String(url).includes('three.module.js')) { failedImports.add(url); return Promise.reject(new Error('three 404')); }
      if (opts.failModule && String(url).includes('argyle_character.js')) { failedImports.add(url); return Promise.reject(new Error('mod 404')); }
      const val = String(url).includes('three.module.js') ? mockThree : mockCharMod;
      if (opts.deferImport) {
        return new Promise((res, rej) => { pendingImports.push({ url, val, res, rej }); });
      }
      return Promise.resolve(val);
    },
  };

  function flushIdle() {
    const batch = stats.ricQueue.splice(0, stats.ricQueue.length);
    for (const item of batch) item.fn({ didTimeout: false, timeRemaining: () => 50 });
  }

  function stepFrames(n, stepMs) {
    for (let i = 0; i < n; i++) {
      nowMs += (stepMs || 16.67);
      const batch = stats.rafQueue.splice(0, stats.rafQueue.length);
      for (const item of batch) item.fn(nowMs);
    }
  }

  function resolveImports(fail) {
    if (opts.deferImport && !pendingImports.length) { setTimeout(() => { if(pendingImports.length) resolveImports(fail); }, 0); return; }
    const batch = pendingImports.splice(0, pendingImports.length);
    for (const item of batch) { if(fail) { failedImports.add(item.url); item.rej(new Error('late download failure')); } else item.res(item.val); }
  }

  function resolveWarm(fail) {
    if (pendingWarm) { const p = pendingWarm; pendingWarm = null; fail ? p.rej(new Error('late warm failure')) : p.res(); }
  }
  function takeWarm() { const p = pendingWarm; pendingWarm = null; return p; }

  function fireVisibility(hidden) {
    global.document.hidden = !!hidden;
    global.document.visibilityState = hidden ? 'hidden' : 'visible';
    for (const fn of (docListeners['visibilitychange'] || []).slice()) fn();
  }

  function fireIntersection(el, isIntersecting) {
    el._visible = !!isIntersecting;
    for (const io of ioInstances) {
      if (io.observed.includes(el)) io.cb([{ target: el, isIntersecting: !!isIntersecting }]);
    }
  }

  function setReducedMotion(on) {
    reducedMql.matches = !!on;
    for (const fn of reducedMql._listeners.slice()) fn({ matches: reducedMql.matches });
  }

  function setHtml(cls, attrs) {
    const records = [];
    if (cls !== undefined && cls !== null) {
      htmlEl.className = cls;
      records.push({ type: 'attributes', target: htmlEl, attributeName: 'class' });
    }
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null) htmlEl.removeAttribute(k); else htmlEl.setAttribute(k, v);
      records.push({ type: 'attributes', target: htmlEl, attributeName: k });
    }
    for (const mo of moInstances) {
      const mine = records.filter(r => mo.targets.some(t => t.target === htmlEl
        && (!t.init.attributeFilter || t.init.attributeFilter.includes(r.attributeName))));
      if (mine.length) mo.cb(mine, mo);
    }
  }

  function dispatchWebGL2Event(type) {
    const canvas = webgl2Canvases[webgl2Canvases.length - 1];
    if (!canvas) return null;
    let prevented = false;
    const ev = { preventDefault() { prevented = true; }, get defaultPrevented() { return prevented; } };
    if (type === 'webglcontextlost' && canvas._gl2) canvas._gl2._setLost(true);
    if (type === 'webglcontextrestored' && canvas._gl2) canvas._gl2._setLost(false);
    for (const fn of (canvas._listeners[type] || []).slice()) fn(ev);
    return { prevented };
  }

  function flushMicrotasks() {
    return new Promise(r => setTimeout(r, 10));
  }

  function makeHomeDom() {
    const home = makeEl('section');
    home.id = 'pwa-home';
    home.className = 'ah-shell';
    const hero = makeEl('button');
    hero.className = 'argyle-orb ah-orb-hero';
    hero._cssSize = 96;
    const compact = makeEl('button');
    compact.className = 'argyle-orb ah-orb-compact';
    compact._cssSize = 48;
    compact.hidden = true;
    const listening = makeEl('button');
    listening.className = 'argyle-orb ah-orb-listening';
    listening._cssSize = 96;
    listening.hidden = true;
    home.appendChild(hero);
    home.appendChild(compact);
    home.appendChild(listening);
    bodyEl.appendChild(home);
    return { home, hero, compact, listening };
  }

  return {
    resolveFetches(fail) { const batch=pendingFetches.splice(0); for(const res of batch) res(fail); if(!fail) opts.deferFetch=false; },
    stats, makeEl, makeHomeDom, flushIdle, stepFrames, resolveImports, resolveWarm, takeWarm,
    fireVisibility, fireIntersection, setReducedMotion, setHtml,
    dispatchWebGL2Event, flushMicrotasks, storageMap, webgl2Canvases,
  };
}
"""


def _load_both():
    orb_js = read('static/argyle_orb.js')
    char_js = read('static/argyle_character_home.js')
    check(orb_js, 'static/argyle_orb.js is missing')
    check(char_js, 'static/argyle_character_home.js is missing')
    return orb_js + '\n' + char_js


def scenario_nothing_runs_at_load_or_before_greeting_and_idle():
    """Loading the script does zero work; attaching home orbs shows the still
    immediately and downloads NOTHING until after greeting is drawn AND idle."""
    src = _load_both()
    tail = """
(async () => {
  const atLoad = {
    webgl1: h.stats.webgl1Contexts,
    webgl2: h.stats.webgl2Contexts,
    imports: h.stats.imports.length,
    fetches: h.stats.fetches.length,
    raf: h.stats.rafQueue.length,
  };
  const { hero, compact, listening } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.attach(compact);
  window.ArgyleOrb.attach(listening);
  h.stepFrames(3, 17);
  const afterAttach = {
    webgl1: h.stats.webgl1Contexts,
    webgl2: h.stats.webgl2Contexts,
    imports: h.stats.imports.length,
    fetches: h.stats.fetches.length,
    heroStill: hero.querySelector('.argyle-char-still-img')?.src || '',
    heroOwned: hero.classList.contains('argyle-char-owned'),
    orbAttached: window.ArgyleOrb._stats().attachedOrbs,
  };
  // Greeting drawn -> still nothing downloaded until idle callback fires
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17);
  const beforeIdle = {
    imports: h.stats.imports.length,
    fetches: h.stats.fetches.length,
  };
  h.flushIdle();
  await h.flushMicrotasks();
  h.stepFrames(1, 17);
  const afterIdle = {
    webgl1: h.stats.webgl1Contexts,
    webgl2: h.stats.webgl2Contexts,
    imports: h.stats.imports.slice(),
    fetches: h.stats.fetches.slice(),
    charBuilds: h.stats.charBuilds,
    charWarms: h.stats.charWarms,
    charRenders: h.stats.charRenders,
    heroLive: hero.classList.contains('argyle-char-live'),
  };
  console.log(JSON.stringify({ atLoad, afterAttach, beforeIdle, afterIdle }));
})();
"""
    got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness();\n' + src + '\n' + tail)
    check(got['atLoad'] == {'webgl1': 0, 'webgl2': 0, 'imports': 0, 'fetches': 0, 'raf': 0},
          f'script did work at load time: {got["atLoad"]}')
    check(got['afterAttach']['webgl1'] == 0 and got['afterAttach']['webgl2'] == 0
          and got['afterAttach']['imports'] == 0 and got['afterAttach']['fetches'] == 0
          and got['afterAttach']['orbAttached'] == 0
          and got['afterAttach']['heroOwned']
          and 'idle_light.webp' in got['afterAttach']['heroStill'],
          f'attach started downloads or ran glass orb: {got["afterAttach"]}')
    check(got['beforeIdle'] == {'imports': 0, 'fetches': 0},
          f'downloads started before idle: {got["beforeIdle"]}')
    check(got['afterIdle']['webgl1'] == 0
          and got['afterIdle']['webgl2'] == 1
          and len(got['afterIdle']['imports']) == 2
          and len(got['afterIdle']['fetches']) == 4
          and got['afterIdle']['charBuilds'] == 1
          and got['afterIdle']['charWarms'] == 1
          and got['afterIdle']['charRenders'] >= 1
          and got['afterIdle']['heroLive'],
          f'boot after greeting+idle did not complete cleanly: {got["afterIdle"]}')


def scenario_state_kept_while_loading_and_get_state_semantics():
    """States set before boot finishes are preserved so Drop enters already in
    the current state; getState returns set names including done/couldnt/asking;
    unknown names normalize to idle."""
    src = _load_both()
    tail = """
(async () => {
  const { hero } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.setState(hero, 'thinking');
  const whileLoading = window.ArgyleOrb.getState(hero);
  window.ArgyleOrb.setState(hero, 'done');
  const doneState = window.ArgyleOrb.getState(hero);
  window.ArgyleOrb.setState(hero, 'couldnt');
  const couldntState = window.ArgyleOrb.getState(hero);
  window.ArgyleOrb.setState(hero, 'asking');
  const askingState = window.ArgyleOrb.getState(hero);
  window.ArgyleOrb.setState(hero, 'totally_bogus_state');
  const bogusState = window.ArgyleOrb.getState(hero);
  // Now set listening with level before imports finish
  window.ArgyleOrb.setState(hero, 'listening', 0.65);
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17);
  h.flushIdle();
  h.resolveImports();
  await h.flushMicrotasks();
  h.stepFrames(1, 17);
  console.log(JSON.stringify({
    whileLoading, doneState, couldntState, askingState, bogusState,
    afterBoot: window.ArgyleOrb.getState(hero),
    firstPose: h.stats.posesApplied[0] || null,
    heroLive: hero.classList.contains('argyle-char-live'),
  }));
})();
"""
    got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness({ deferImport: true });\n' + src + '\n' + tail)
    check(got['whileLoading']['state'] == 'thinking', f'thinking not kept: {got["whileLoading"]}')
    check(got['doneState']['state'] == 'done', f'done not kept: {got["doneState"]}')
    check(got['couldntState']['state'] == 'couldnt', f'couldnt not kept: {got["couldntState"]}')
    check(got['askingState']['state'] == 'asking', f'asking not kept: {got["askingState"]}')
    check(got['bogusState']['state'] == 'idle', f'unknown state did not normalize to idle: {got["bogusState"]}')
    check(got['afterBoot']['state'] == 'listening' and abs(got['afterBoot']['level'] - 0.65) < 1e-6,
          f'state lost across boot: {got["afterBoot"]}')
    check(got['firstPose'] and got['firstPose']['s'] == 'listening' and abs(got['firstPose']['l'] - 0.65) < 1e-6,
          f'character did not enter already in listening state: {got["firstPose"]}')
    check(got['heroLive'], 'hero did not go live')


def scenario_one_canvas_moved_and_one_context():
    """Only one WebGL2 context and one canvas exist, moved cleanly between
    hero, compact, and listening slots."""
    src = _load_both()
    tail = """
(async () => {
  const { hero, compact, listening } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.attach(compact);
  window.ArgyleOrb.attach(listening);
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17);
  h.flushIdle();
  await h.flushMicrotasks();
  h.stepFrames(1, 17);

  const c1 = hero.querySelector('.argyle-char-canvas');
  hero.hidden = true;
  compact.hidden = false;
  window.ArgyleCharacter.setActiveSlot(compact);
  const c2 = compact.querySelector('.argyle-char-canvas');
  const heroHasAfterCompact = !!hero.querySelector('.argyle-char-canvas');

  compact.hidden = true;
  listening.hidden = false;
  window.ArgyleCharacter.setActiveSlot(listening);
  const c3 = listening.querySelector('.argyle-char-canvas');

  console.log(JSON.stringify({
    same12: !!c1 && c1 === c2,
    same23: !!c2 && c2 === c3,
    heroHasAfterCompact,
    webgl2: h.stats.webgl2Contexts,
    webgl1: h.stats.webgl1Contexts,
    totalCanvases: document.querySelectorAll('.argyle-char-canvas').length,
  }));
})();
"""
    got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness();\n' + src + '\n' + tail)
    check(got['same12'] and got['same23'], f'canvas was recreated instead of moved: {got}')
    check(not got['heroHasAfterCompact'], 'old slot still held canvas')
    check(got['webgl2'] == 1 and got['webgl1'] == 0 and got['totalCanvases'] == 1,
          f'expected 1 WebGL2 context, 0 WebGL1, 1 canvas: {got}')


def scenario_loop_stops_when_hidden_covered_offscreen_or_home_closed():
    """The rAF loop stops when document is hidden, covered (sheet open),
    scrolled off screen, or home is closed — and resumes when clear."""
    src = _load_both()
    tail = """
(async () => {
  const { home, hero } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17);
  h.flushIdle();
  await h.flushMicrotasks();
  h.stepFrames(2, 35);
  const runningInitially = window.ArgyleCharacter._stats().loopRunning;

  // 1. Document hidden
  h.fireVisibility(true);
  const whenHidden = window.ArgyleCharacter._stats().loopRunning;
  h.fireVisibility(false);
  const afterVisible = window.ArgyleCharacter._stats().loopRunning;

  // 2. Covered (sheet open)
  window.ArgyleCharacter.setCovered(true);
  const whenCovered = window.ArgyleCharacter._stats().loopRunning;
  window.ArgyleCharacter.setCovered(false);
  const afterUncovered = window.ArgyleCharacter._stats().loopRunning;

  // 3. Off screen (IntersectionObserver)
  h.fireIntersection(hero, false);
  const whenOffscreen = window.ArgyleCharacter._stats().loopRunning;
  h.fireIntersection(hero, true);
  const afterOnscreen = window.ArgyleCharacter._stats().loopRunning;

  // 4. Home closed
  home.hidden = true;
  window.ArgyleCharacter.onHomeClosed();
  const whenClosed = window.ArgyleCharacter._stats().loopRunning;
  const rendersAtClose = h.stats.charRenders;
  h.stepFrames(10, 35);
  const rendersAfterClose = h.stats.charRenders;

  console.log(JSON.stringify({
    runningInitially, whenHidden, afterVisible, whenCovered, afterUncovered,
    whenOffscreen, afterOnscreen, whenClosed,
    extraRendersAfterClose: rendersAfterClose - rendersAtClose,
  }));
})();
"""
    got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness();\n' + src + '\n' + tail)
    check(got['runningInitially'], f'loop not running initially: {got}')
    check(not got['whenHidden'] and got['afterVisible'], f'hidden pause/resume failed: {got}')
    check(not got['whenCovered'] and got['afterUncovered'], f'covered pause/resume failed: {got}')
    check(not got['whenOffscreen'] and got['afterOnscreen'], f'offscreen pause/resume failed: {got}')
    check(not got['whenClosed'] and got['extraRendersAfterClose'] == 0,
          f'home close left loop running: {got}')


def scenario_reduced_motion_never_imports_and_switches_both_ways():
    """Reduced motion shows per-state stills with zero three.js imports;
    toggling reduced motion off -> live works, and live -> reduced tears down
    to stills cleanly."""
    src = _load_both()
    tail = """
(async () => {
  const { hero } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17);
  h.flushIdle();
  await h.flushMicrotasks();
  window.ArgyleOrb.setState(hero, 'thinking');
  const whileReduced = {
    imports: h.stats.imports.length,
    fetches: h.stats.fetches.length,
    webgl2: h.stats.webgl2Contexts,
    still: hero.querySelector('.argyle-char-still-img')?.src || '',
    live: hero.classList.contains('argyle-char-live'),
  };
  // Switch reduced motion OFF while open -> boots live
  h.setReducedMotion(false);
  h.stepFrames(1, 17);
  h.flushIdle();
  await h.flushMicrotasks();
  h.stepFrames(1, 17);
  const afterOff = {
    imports: h.stats.imports.length,
    webgl2: h.stats.webgl2Contexts,
    live: hero.classList.contains('argyle-char-live'),
    loop: window.ArgyleCharacter._stats().loopRunning,
  };
  // Switch reduced motion ON while live -> tears down without fallback
  window.ArgyleOrb.setState(hero, 'asking');
  h.setReducedMotion(true);
  await h.flushMicrotasks();
  const afterOn = {
    live: hero.classList.contains('argyle-char-live'),
    loop: window.ArgyleCharacter._stats().loopRunning,
    fallback: window.ArgyleCharacter._stats().fallbackReason,
    still: hero.querySelector('.argyle-char-still-img')?.src || '',
    disposes: h.stats.charDisposes,
  };
  console.log(JSON.stringify({ whileReduced, afterOff, afterOn }));
})();
"""
    got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness({ reducedMotion: true });\n' + src + '\n' + tail)
    wr = got['whileReduced']
    check(wr['imports'] == 0 and wr['fetches'] == 0 and wr['webgl2'] == 0 and not wr['live']
          and 'thinking_light.webp' in wr['still'],
          f'reduced motion imported or showed wrong still: {wr}')
    ao = got['afterOff']
    check(ao['imports'] == 2 and ao['webgl2'] == 1 and ao['live'] and ao['loop'],
          f'switching reduced motion off did not boot live: {ao}')
    an = got['afterOn']
    check(not an['live'] and not an['loop'] and an['fallback'] is None
          and 'asking_light.webp' in an['still'] and an['disposes'] >= 1,
          f'switching reduced motion back on failed: {an}')


def scenario_each_failure_falls_back_and_remembers_only_for_this_version():
    """No WebGL2 or a real visible warm/compile failure
    fall back to the glass orb and remember the failure for this version only;
    a new app version clears the remembered failure and tries again."""
    src = _load_both()
    for name, opts in (
        ('no_webgl2', '{ noWebGL2: true }'),
        ('fail_warm', '{ failWarm: true }'),
    ):
        tail = """
(async () => {
  const { hero } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleOrb.setState(hero, 'thinking');
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17);
  h.flushIdle();
  await h.flushMicrotasks();
  h.stepFrames(2, 35);
  console.log(JSON.stringify({
    fallbackReason: window.ArgyleCharacter._stats().fallbackReason,
    ownsHero: window.ArgyleCharacter.owns(hero),
    orbAttached: window.ArgyleOrb._stats().attachedOrbs,
    orbDraws: h.stats.orbDrawArrays,
    heroState: window.ArgyleOrb.getState(hero),
    stored: global.localStorage.getItem('chauffeur_argyle_char_fallback'),
  }));
})();
"""
        got = run_node_script(NODE_HARNESS + f'\nconst h = makeHarness({opts});\n' + src + '\n' + tail)
        check(got['fallbackReason'] is not None, f'{name}: did not enter fallback: {got}')
        check(not got['ownsHero'], f'{name}: still owns hero after fallback: {got}')
        check(got['orbAttached'] >= 1 and got['orbDraws'] >= 1, f'{name}: glass orb did not take over: {got}')
        check(got['heroState']['state'] == 'thinking', f'{name}: state lost on fallback: {got["heroState"]}')
        stored = json.loads(got['stored'] or '{}')
        check(stored.get('v') == 'v1' and stored.get('reason'), f'{name}: failure not remembered for v1: {stored}')

    # Remembered failure for SAME version starts straight on glass orb with 0 imports
    tail_same = """
(async () => {
  const { hero } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17);
  h.flushIdle();
  await h.flushMicrotasks();
  h.stepFrames(2, 35);
  console.log(JSON.stringify({
    imports: h.stats.imports.length,
    webgl2: h.stats.webgl2Contexts,
    orbAttached: window.ArgyleOrb._stats().attachedOrbs,
    fallback: window.ArgyleCharacter._stats().fallbackReason,
  }));
})();
"""
    remembered = json.dumps({'v': 'v1', 'reason': 'compile-failed'})
    got_same = run_node_script(
        NODE_HARNESS + f"\nconst h = makeHarness({{ version: 'v1', storage: {{ chauffeur_argyle_char_fallback: {json.dumps(remembered)} }} }});\n" + src + '\n' + tail_same
    )
    check(got_same['imports'] == 0 and got_same['webgl2'] == 0
          and got_same['orbAttached'] == 1 and got_same['fallback'] is not None,
          f'remembered failure did not start straight on glass orb: {got_same}')

    # Updated app version (v2) clears remembered v1 failure and boots Drop cleanly
    got_new = run_node_script(
        NODE_HARNESS + f"\nconst h = makeHarness({{ version: 'v2', storage: {{ chauffeur_argyle_char_fallback: {json.dumps(remembered)} }} }});\n" + src + '\n' + tail_same
    )
    check(got_new['imports'] == 2 and got_new['webgl2'] == 1
          and got_new['orbAttached'] == 0 and got_new['fallback'] is None,
          f'new version did not clear remembered failure: {got_new}')


def scenario_context_lost_once_restores_twice_falls_back():
    """First webglcontextlost calls preventDefault and restores cleanly on
    webglcontextrestored; second loss falls back to glass orb for the session."""
    src = _load_both()
    tail = """
(async () => {
  const { hero } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17);
  h.flushIdle();
  await h.flushMicrotasks();
  h.stepFrames(1, 17);

  // First context loss
  const ev1 = h.dispatchWebGL2Event('webglcontextlost');
  const afterLoss1 = {
    prevented: ev1.prevented,
    live: hero.classList.contains('argyle-char-live'),
    loop: window.ArgyleCharacter._stats().loopRunning,
    fallback: window.ArgyleCharacter._stats().fallbackReason,
  };
  // Context restored
  h.dispatchWebGL2Event('webglcontextrestored');
  await h.flushMicrotasks();
  h.stepFrames(2, 35);
  const afterRestore = {
    live: hero.classList.contains('argyle-char-live'),
    loop: window.ArgyleCharacter._stats().loopRunning,
    fallback: window.ArgyleCharacter._stats().fallbackReason,
    builds: h.stats.charBuilds,
  };
  // Second context loss -> falls back to orb
  h.dispatchWebGL2Event('webglcontextlost');
  await h.flushMicrotasks();
  h.stepFrames(2, 35);
  const afterLoss2 = {
    fallback: window.ArgyleCharacter._stats().fallbackReason,
    ownsHero: window.ArgyleCharacter.owns(hero),
    orbAttached: window.ArgyleOrb._stats().attachedOrbs,
    orbDraws: h.stats.orbDrawArrays,
    stored: global.localStorage.getItem('chauffeur_argyle_char_fallback'),
  };
  console.log(JSON.stringify({ afterLoss1, afterRestore, afterLoss2 }));
})();
"""
    got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness();\n' + src + '\n' + tail)
    check(got['afterLoss1']['prevented'] and not got['afterLoss1']['live']
          and not got['afterLoss1']['loop'] and got['afterLoss1']['fallback'] is None,
          f'first context loss misbehaved: {got["afterLoss1"]}')
    check(got['afterRestore']['live'] and got['afterRestore']['loop']
          and got['afterRestore']['fallback'] is None and got['afterRestore']['builds'] >= 2,
          f'context restore did not bring character back: {got["afterRestore"]}')
    check(got['afterLoss2']['fallback'] is not None and not got['afterLoss2']['ownsHero']
          and got['afterLoss2']['orbAttached'] == 1 and got['afterLoss2']['orbDraws'] >= 1
          and got['afterLoss2']['stored'] is None,
          f'second context loss did not fall back to glass orb: {got["afterLoss2"]}')


def scenario_late_load_after_home_closed_does_nothing():
    """If home closes while downloads or warm() are still in flight, resolving
    them later disposes cleanly, starts no loop, and does not touch the DOM."""
    src = _load_both()
    tail = """
(async () => {
  const { home, hero } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17);
  h.flushIdle();
  // Home closes while imports are still in flight!
  home.hidden = true;
  window.ArgyleCharacter.onHomeClosed();
  h.resolveImports();
  await h.flushMicrotasks();
  h.stepFrames(5, 35);
  console.log(JSON.stringify({
    live: hero.classList.contains('argyle-char-live'),
    loop: window.ArgyleCharacter._stats().loopRunning,
    renders: h.stats.charRenders,
    builds: h.stats.charBuilds,
    fallback: window.ArgyleCharacter._stats().fallbackReason,
  }));
})();
"""
    got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness({ deferImport: true });\n' + src + '\n' + tail)
    check(not got['live'] and not got['loop'] and got['renders'] == 0
          and got['builds'] == 0 and got['fallback'] is None,
          f'late load after home closed did work: {got}')


def scenario_slow_frames_step_pixel_ratio_down_and_theme_updates_live():
    """Slow frames step pixel ratio down along 3 -> 2 -> 1.5; theme flips update
    setDark live and swap still sources."""
    src = _load_both()
    tail = """
(async () => {
  const { hero } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17);
  h.flushIdle();
  await h.flushMicrotasks();
  // Step enough slow frames (18 ms each) to trigger 3 -> 2 -> 1.5
  window.ArgyleOrb.setState(hero, 'speaking', 0.6);
  h.stepFrames(40, 20);
  const prAfterSlow = window.ArgyleCharacter._stats().pixelRatio;
  h.setHtml('dark');
  const darkAfter = {
    darkChanges: h.stats.darkChanges.slice(),
    still: hero.querySelector('.argyle-char-still-img')?.src || '',
  };
  console.log(JSON.stringify({ prHistory: h.stats.pixelRatios, prAfterSlow, darkAfter }));
})();
"""
    got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness({ dpr: 3, frameDelayMs: 18 });\n' + src + '\n' + tail)
    check(got['prAfterSlow'] == 1.5, f'pixel ratio did not step down to 1.5: {got}')
    check(3 in got['prHistory'] and 2 in got['prHistory'] and 1.5 in got['prHistory'],
          f'pixel ratio ladder did not step 3 -> 2 -> 1.5: {got["prHistory"]}')
    check(got['darkAfter']['darkChanges'][-1] is True and '_dark.webp' in got['darkAfter']['still'],
          f'theme change did not update character & still live: {got["darkAfter"]}')


def scenario_wall_orb_and_small_stills_and_template_contract():
    """Wall panel orb is untouched (stays on glass orb, never owned by
    ArgyleCharacter); tab bar & More tile use stills without WebGL; app.html
    uses relative |ver URLs and locks three.core.js in step with three.module.js."""
    src = _load_both()
    tail = """
(async () => {
  const wall = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  const tab = h.makeEl('button');
  tab.id = 'tab-argyle';
  tab.className = 'argyle-orb';
  const tile = h.makeEl('span');
  tile.className = 'pwa-feature-icon ah-more-orb-tile';
  document.body.appendChild(wall);
  document.body.appendChild(tab);
  document.body.appendChild(tile);

  window.ArgyleOrb.attach(tab);
  window.ArgyleOrb.attach(tile);
  h.stepFrames(2, 35);

  console.log(JSON.stringify({
    wallOwnedByChar: window.ArgyleCharacter.owns(wall),
    wallLiveOrb: wall.classList.contains('argyle-orb-live'),
    orbAttached: window.ArgyleOrb._stats().attachedOrbs,
    webgl1: h.stats.webgl1Contexts,
    webgl2: h.stats.webgl2Contexts,
    imports: h.stats.imports.length,
    tabClass: tab.className,
    tileClass: tile.className,
    tabStill: tab.querySelector('.argyle-char-still-img')?.src || '',
    tileStill: tile.querySelector('.argyle-char-still-img')?.src || '',
  }));
})();
"""
    got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness();\n' + src + '\n' + tail)
    check(not got['wallOwnedByChar'] and got['wallLiveOrb'] and got['orbAttached'] == 1,
          f'wall orb was touched by ArgyleCharacter: {got}')
    check(got['webgl2'] == 0 and got['imports'] == 0,
          f'small stills spun up WebGL2 or downloaded three.js: {got}')
    check('small_light.webp' in got['tabStill'] and 'small_light.webp' in got['tileStill'],
          f'tab bar or More tile missing small Drop still: {got}')

    # Template & wall checks
    app = read('templates/app.html')
    check("'static/argyle_character_home.js'|ver" in app, 'app.html missing versioned argyle_character_home.js')
    check("'static/argyle_character.js'|ver" in app, 'app.html missing versioned argyle_character.js')
    check("'static/argyle_character.mesh.bin'|ver" in app, 'app.html missing versioned argyle_character.mesh.bin')
    check("'static/vendor/three-r187/three.module.js'|ver" in app, 'app.html missing versioned three.module.js')
    check("'static/vendor/three-r187/three.core.js'|ver" in app, 'app.html missing versioned three.core.js lockstep')
    check('type="importmap"' in app, 'app.html missing importmap for three.core.js lockstep')
    # Relative addresses only in ArgyleCharacterConfig (never starting with '/')
    cfg_m = re.search(r'window\.ArgyleCharacterConfig\s*=\s*\{(.*?)\};', app, re.S)
    check(cfg_m, 'app.html missing window.ArgyleCharacterConfig')
    check("'/static/" not in cfg_m.group(0) and '"/static/' not in cfg_m.group(0),
          'ArgyleCharacterConfig contains root-relative /static/ path (breaks HA ingress)')

    # Wall panel (?panel=true) loads argyle_character_home.js ONLY inside the ?panel=true guard in nav.html;
    # control_center.html still stays on the ArgyleOrb seam without referencing argyle_character.
    nav_txt = read('templates/nav.html')
    check("if _qp.get('panel') == 'true'" in nav_txt and 'argyle_character_home.js' in nav_txt,
          'nav.html must gate argyle_character_home.js behind ?panel=true')
    check(nav_txt.index("if _qp.get('panel') == 'true'") < nav_txt.index('argyle_character_home.js'),
          'argyle_character_home.js in nav.html must sit inside the ?panel=true block')
    cc_txt = read('templates/components/control_center.html')
    check('argyle_character' not in cc_txt, 'templates/components/control_center.html must use the ArgyleOrb seam')


def scenario_reopen_during_restore_does_not_dispose_replacement():
    tail = r"""
(async () => {
  const {hero} = h.makeHomeDom();
  window.ArgyleOrb.attach(hero); window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1,17); h.flushIdle(); await h.flushMicrotasks();
  h.resolveWarm(); await h.flushMicrotasks();
  h.dispatchWebGL2Event('webglcontextlost'); h.dispatchWebGL2Event('webglcontextrestored');
  const oldWarm = h.takeWarm();
  window.ArgyleCharacter.onHomeClosed(); window.ArgyleCharacter.onHomeOpened();
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1,17); h.flushIdle(); await h.flushMicrotasks();
  oldWarm.res(); await h.flushMicrotasks();
  h.stepFrames(1,17); h.flushIdle(); await h.flushMicrotasks();
  h.resolveWarm(); await h.flushMicrotasks(); h.stepFrames(3,35);
  console.log(JSON.stringify({state:window.ArgyleCharacter._stats(),live:hero.classList.contains('argyle-char-live')}));
})();
"""
    for fail in (False, True):
        script = tail.replace('oldWarm.res();', "oldWarm.rej(new Error('late restore failure'));" if fail else 'oldWarm.res();')
        got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness({deferWarm:true});\n' + _load_both() + script)
        check(got['state']['ready'] and got['state']['loopRunning'] and got['live']
              and got['state']['fallbackReason'] is None, f'old restore disposed replacement: {got}')


def scenario_reopen_during_load_restarts():
    for reduced, warm, fail in ((False, False, False), (True, False, False),
                               (False, True, False), (True, True, False),
                               (False, False, True), (False, True, True)):
        tail = r"""
(async () => {
  const { hero } = h.makeHomeDom();
  window.ArgyleOrb.attach(hero);
  window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1, 17); h.flushIdle();
  await h.flushMicrotasks();
  INVALIDATE
  h.resolveFetches(FAIL); h.resolveWarm(FAIL); await h.flushMicrotasks();
  h.stepFrames(1, 17); h.flushIdle();
  h.resolveFetches(); await h.flushMicrotasks();
  h.resolveWarm(); await h.flushMicrotasks();
  console.log(JSON.stringify(window.ArgyleCharacter._stats()));
})();
"""
        invalidate = ('h.setReducedMotion(true); h.setReducedMotion(false);' if reduced else
                      'window.ArgyleCharacter.onHomeClosed(); window.ArgyleCharacter.onHomeOpened(); window.ArgyleCharacter.onGreetingReady();')
        options = '{ deferWarm: true }' if warm else '{ deferFetch: true }'
        got = run_node_script(NODE_HARNESS + '\nconst h = makeHarness(' + options + ');\n'
                              + _load_both() + tail.replace('INVALIDATE', invalidate).replace('FAIL', str(fail).lower()))
        check(got['ready'] and got['fallbackReason'] is None, f'reopen stalled: {got}')


def scenario_downloads_retry_and_only_three_failures_use_session_orb():
    for failure in ('failThree', 'failModule', 'failMesh'):
        tail = r'''
(async()=>{
  const {hero}=h.makeHomeDom(); window.ArgyleOrb.attach(hero);
  for(let i=1;i<=3;i++) {
    window.ArgyleCharacter.onHomeOpened(); window.ArgyleCharacter.onGreetingReady();
    h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();
    if(i<3) { for(let redraw=0;redraw<3;redraw++) { window.ArgyleCharacter.onGreetingReady();h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks(); } if(h.stats.fetches.length!==i*4) throw Error('redraw consumed retries'); }
    if(localStorage.getItem('chauffeur_argyle_char_fallback')) throw Error('stored a download failure');
    if(i<3 && (!window.ArgyleCharacter.owns(hero)||window.ArgyleCharacter._stats().ready)) throw Error('must keep still until next open');
  }
  console.log(JSON.stringify({state:window.ArgyleCharacter._stats(),orb:window.ArgyleOrb._stats().attachedOrbs,imports:h.stats.imports.length}));
})();
'''
        got = run_node_script(NODE_HARNESS + '\nconst h=makeHarness({' + failure + ':true});\n' + _load_both() + tail)
        check(got['state']['fallbackReason'] == 'download-failed' and got['orb'] == 1 and got['imports'] == (0 if failure == 'failMesh' else 6),
              f'download retries/session fallback: {got}')


def scenario_hidden_offline_failures_are_retryable():
    for kind in ('download', 'compile'):
        for interruption in ('hidden', 'hidden_then_visible', 'offline'):
            tail = r'''
(async()=>{
  const {hero}=h.makeHomeDom();window.ArgyleOrb.attach(hero);window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();
  INTERRUPT
  h.resolveFetches(true);h.resolveWarm(true);await h.flushMicrotasks();
  const before={...window.ArgyleCharacter._stats()};
  if(before.fallbackReason||localStorage.getItem('chauffeur_argyle_char_fallback')) throw Error('transient failure remembered');
  const callsBefore=h.stats.webgl2Calls;
  for(let r=0;r<2;r++){window.ArgyleCharacter.onGreetingReady();h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();}
  if(h.stats.webgl2Calls!==callsBefore) throw Error('offline/hidden failure requested new context on onGreetingReady');
  h.fireVisibility(true);Object.defineProperty(global,'navigator',{value:{onLine:true},configurable:true});h.fireVisibility(false);
  h.stepFrames(1,17);h.flushIdle();h.resolveFetches();await h.flushMicrotasks();h.resolveWarm();await h.flushMicrotasks();
  console.log(JSON.stringify({state:window.ArgyleCharacter._stats(),disposals:h.stats.loseContextCalls,contexts:h.stats.webgl2Contexts}));
})();
'''
            interrupt = {'hidden': 'h.fireVisibility(true);', 'hidden_then_visible': 'h.fireVisibility(true);h.fireVisibility(false);',
                         'offline': "Object.defineProperty(global,'navigator',{value:{onLine:false},configurable:true});"}[interruption]
            opts = '{deferFetch:true}' if kind == 'download' else '{deferWarm:true}'
            got = run_node_script(NODE_HARNESS + '\nconst h=makeHarness(' + opts + ');\n' + _load_both() + tail.replace('INTERRUPT', interrupt))
            check(got['state']['ready'] and got['state']['loopRunning'] and got['contexts'] == 2 and got['disposals'] >= 1,
                  f'{kind}/{interruption} did not retry cleanly: {got}')


def scenario_lost_context_stills_reopen_and_reduced_motion_recover():
    for recover in ('reopen', 'visible', 'reduced'):
        tail = r'''
(async()=>{
  const {hero}=h.makeHomeDom();window.ArgyleOrb.attach(hero);window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();
  h.dispatchWebGL2Event('webglcontextlost');window.ArgyleOrb.setState(hero,'speaking');
  if(!hero.querySelector('.argyle-char-still-img').src.includes('speaking_')) throw Error('lost still stuck idle');
  RECOVER
  h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();h.stepFrames(3,35);
  console.log(JSON.stringify({state:window.ArgyleCharacter._stats(),live:hero.classList.contains('argyle-char-live'),contexts:h.stats.webgl2Contexts,disposals:h.stats.loseContextCalls}));
})();
'''
        action = {'reopen': 'window.ArgyleCharacter.onHomeClosed();window.ArgyleCharacter.onHomeOpened();window.ArgyleCharacter.onGreetingReady();',
                  'visible': 'h.fireVisibility(true);h.fireVisibility(false);', 'reduced': 'h.setReducedMotion(true);h.setReducedMotion(false);'}[recover]
        got = run_node_script(NODE_HARNESS + '\nconst h=makeHarness();\n' + _load_both() + tail.replace('RECOVER', action))
        check(got['state']['ready'] and got['state']['loopRunning'] and got['live'] and got['contexts'] == 2 and got['disposals'] == 1,
              f'{recover} left a stale context: {got}')


def scenario_warmup_loss_reloads_once_and_no_stale_flag():
    tail = r'''
(async()=>{
  const {hero}=h.makeHomeDom();window.ArgyleOrb.attach(hero);window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();
  h.dispatchWebGL2Event('webglcontextlost');h.resolveWarm();await h.flushMicrotasks();
  h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();h.resolveWarm();await h.flushMicrotasks();h.stepFrames(3,35);
  console.log(JSON.stringify({state:window.ArgyleCharacter._stats(),live:hero.classList.contains('argyle-char-live'),contexts:h.stats.webgl2Contexts,stored:localStorage.getItem('chauffeur_argyle_char_fallback')}));
})();
'''
    got = run_node_script(NODE_HARNESS + '\nconst h=makeHarness({deferWarm:true});\n' + _load_both() + tail)
    check(got['state']['ready'] and got['state']['loopRunning'] and got['live'] and got['contexts'] == 2
          and got['state']['contextLossCount'] == 1 and got['stored'] is None, f'warm loss did not recover: {got}')

    closed = tail.replace("h.dispatchWebGL2Event('webglcontextlost');h.resolveWarm();", "h.dispatchWebGL2Event('webglcontextlost');window.ArgyleCharacter.onHomeClosed();h.resolveWarm();")
    closed = closed.replace('h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();h.resolveWarm();',
                            'window.ArgyleCharacter.onHomeOpened();window.ArgyleCharacter.onGreetingReady();h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();h.resolveWarm();')
    got = run_node_script(NODE_HARNESS + '\nconst h=makeHarness({deferWarm:true});\n' + _load_both() + closed)
    check(got['state']['ready'] and got['state']['loopRunning'] and got['live'] and got['contexts'] == 2,
          f'closed warm loss left contextLost stuck: {got}')

    never_settled = tail.replace("h.dispatchWebGL2Event('webglcontextlost');h.resolveWarm();",
                                "const abandoned=h.takeWarm();h.dispatchWebGL2Event('webglcontextlost');")
    got = run_node_script(NODE_HARNESS + '\nconst h=makeHarness({deferWarm:true});\n' + _load_both() + never_settled)
    check(got['state']['ready'] and got['state']['loopRunning'] and got['contexts'] == 2,
          f'lost warm promise blocked replacement: {got}')


def scenario_healthy_drawing_forgets_loss_and_asking_rests():
    tail = r'''
(async()=>{
  const {hero}=h.makeHomeDom();window.ArgyleOrb.attach(hero);window.ArgyleCharacter.onGreetingReady();
  h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();
  h.dispatchWebGL2Event('webglcontextlost');h.dispatchWebGL2Event('webglcontextrestored');await h.flushMicrotasks();
  h.stepFrames(8600,35);
  if(window.ArgyleCharacter._stats().contextLossCount!==0) throw Error('loss not forgotten after five minutes drawing');
  h.dispatchWebGL2Event('webglcontextlost');h.dispatchWebGL2Event('webglcontextrestored');await h.flushMicrotasks();
  window.ArgyleOrb.setState(hero,'asking');h.stepFrames(30,17);
  const start=h.stats.charRenders;h.stepFrames(60,1000/60);
  console.log(JSON.stringify({state:window.ArgyleCharacter._stats(),draws:h.stats.charRenders-start}));
})();
'''
    got = run_node_script(NODE_HARNESS + '\nconst h=makeHarness();\n' + _load_both() + tail)
    check(got['state']['ready'] and got['draws'] == 30, f'asking must rest after easing: {got}')


def scenario_listening_ring_styles_are_owned_and_reduced_motion_is_still():
    css = read('static/pwa_shell.css')
    for match in re.finditer(r'([^{}]+)\{([^{}]+)\}', css):
        selectors, body = match.groups()
        if '--ah-listen-level' in body:
            check(':has(.argyle-char-owned)' in selectors, 'fallback rings still depend on character level')
    reduced = css[css.index('@media (prefers-reduced-motion: reduce)', css.index('.argyle-char-stage')):]
    check(re.search(r'\.ah-ring\s*\{[^}]*transform:\s*none\s*!important', reduced), 'reduced motion rings still scale')



def scenario_prefetch_retry_gating_and_replacement_context():
    for address in ('three.module.js', 'three.core.js', 'argyle_character.js', '.mesh.bin'):
        for return_kind in ('open', 'visible'):
            tail = r"""
(async()=>{
 const {hero}=h.makeHomeDom();ArgyleOrb.attach(hero);
 async function attempt(){ArgyleCharacter.onGreetingReady();h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();}
 await attempt();
 if(h.stats.imports.length || ArgyleCharacter._stats().ready || !ArgyleCharacter.owns(hero) || h.storageMap.size) throw Error('failed prefetch imported or lost still');
 await attempt();await attempt();
 if(h.stats.fetches.length!==4 || ArgyleCharacter._stats().fallbackReason) throw Error('redraw retried');
 RETURN
 await attempt();
 console.log(JSON.stringify({state:ArgyleCharacter._stats(),stored:h.storageMap.size,fetches:h.stats.fetches}));
})();
"""
            action = 'ArgyleCharacter.onHomeClosed();ArgyleCharacter.onHomeOpened();' if return_kind == 'open' else 'h.fireVisibility(true);h.fireVisibility(false);'
            got = run_node_script(NODE_HARNESS+'\nconst h=makeHarness({fetchFailures:{'+json.dumps(address)+':1}});\n'+_load_both()+tail.replace('RETURN',action))
            check(got['state']['ready'] and not got['stored'], f'{address}/{return_kind}: {got}')
            check(all(u.startswith('http://localhost:8000/api/hassio_ingress/tok/static/') for u in got['fetches']), 'prefetch address differs from resolved imports')
    tail=r"""
(async()=>{
 const {hero}=h.makeHomeDom();ArgyleOrb.attach(hero);ArgyleCharacter.onGreetingReady();h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();
 ArgyleCharacter.onHomeClosed();h.resolveFetches();await h.flushMicrotasks();
 if(h.stats.imports.length || hero.querySelector('.argyle-char-canvas')) throw Error('stale prefetch imported or left canvas');
 ArgyleCharacter.onHomeOpened();ArgyleCharacter.onGreetingReady();h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();
 console.log(JSON.stringify(ArgyleCharacter._stats()));
})();
"""
    got=run_node_script(NODE_HARNESS+'\nconst h=makeHarness({deferFetch:true});\n'+_load_both()+tail)
    check(got['ready'], f'closed prefetch did not recover: {got}')
    tail=r"""
(async()=>{
 const {hero}=h.makeHomeDom();ArgyleOrb.attach(hero);ArgyleCharacter.onGreetingReady();h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();
 h.dispatchWebGL2Event('webglcontextlost');h.fireVisibility(true);h.fireVisibility(false);h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();
 console.log(JSON.stringify({state:ArgyleCharacter._stats(),stored:h.storageMap.size}));
})();
"""
    got=run_node_script(NODE_HARNESS+'\nconst h=makeHarness({refuseReplacement:true});\n'+_load_both()+tail)
    check(got['state']['fallbackReason']=='no-webgl2' and not got['stored'],f'replacement refusal remembered: {got}')
    offline_no_ctx=r"""
(async()=>{
 Object.defineProperty(global,'navigator',{value:{onLine:false},configurable:true});
 const {hero}=h.makeHomeDom();ArgyleOrb.attach(hero);
 ArgyleCharacter.onGreetingReady();h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();
 const callsBefore=h.stats.webgl2Calls;
 if(callsBefore!==1 || ArgyleCharacter._stats().fallbackReason || h.storageMap.size) throw Error('offline missing context fell back');
 for(let r=0;r<2;r++){ArgyleCharacter.onGreetingReady();h.stepFrames(1,17);h.flushIdle();await h.flushMicrotasks();}
 if(h.stats.webgl2Calls!==callsBefore) throw Error('offline missing context requested new context on onGreetingReady');
 console.log(JSON.stringify({calls:h.stats.webgl2Calls,state:ArgyleCharacter._stats(),stored:h.storageMap.size}));
})();
"""
    got=run_node_script(NODE_HARNESS+'\nconst h=makeHarness({noWebGL2:true});\n'+_load_both()+offline_no_ctx)
    check(got['calls'] == 1 and got['state']['fallbackReason'] is None and not got['stored'], f'offline missing-context retried: {got}')
    app=read('templates/app.html')
    check(re.search(r"threeCoreUrl:\s*\{\{ 'static/vendor/three-r187/three.core.js'\|ver\|tojson \}\}",app), 'missing relative versioned core config')

SCENARIOS = [v for k, v in sorted(globals().items()) if k.startswith('scenario_')]

if __name__ == '__main__':
    for fn in SCENARIOS:
        fn()
        print(f'  ok  {fn.__name__}')
    print(f'\n{len(SCENARIOS)}/{len(SCENARIOS)} argyle-character-home scenarios passed')
