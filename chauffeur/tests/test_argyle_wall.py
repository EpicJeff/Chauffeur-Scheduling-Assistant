"""Contract tests for live Argyle (Drop) on the wall panel (?panel=true).

Runs the real scripts (static/argyle_orb.js + static/argyle_character_home.js +
templates/components/control_center.html wall wiring) under Node, plus real
FastAPI TestClient template rendering — no source-text grepping.

Covers Part B of Task 20 (second half):
  - Household look only (GET api/argyle/look), never personal look/me even with a PIN
  - First paint from cached household look (through chfAuthUrl) or shipped default still
  - No download of argyle_character_home.js without ?panel=true; _up climb + |ver
  - Delayed live start (>= 1.5 s after load, settled and idle)
  - Every stopped state (hidden, #panel-screensaver, html[data-twin-idle],
    .panel-chat-hidden, covering overlay) draws 0 frames and returns cleanly
  - Never beside another 3D/WebGL scene (detected by page contents, not only path names)
  - Slow-panel protection (> 12 ms median over 2 s -> DPR step down -> 15 fps -> still;
    never remembered as broken)
  - No WebGL2 and reduced motion stay on still, never empty space
  - Wall moods from chfPanelGlow / chfPanelTalk / submitChat; tap still opens chat
  - ?perf=1 readout only when ?perf=1 is present

Run from chauffeur/ with HA_BASE_URL unset:
  python tests/test_argyle_wall.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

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
        p = os.path.join(tmp, 'wall_test.js')
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(script)
        out = subprocess.run([node, p], capture_output=True, text=True, timeout=30)
    check(out.returncode == 0, 'node test failed: ' + (out.stderr or out.stdout).strip()[:1800])
    lines = [l for l in out.stdout.strip().splitlines() if l.strip()]
    return json.loads(lines[-1])


WALL_HARNESS = r"""
function makeWallHarness(opts) {
  opts = opts || {};
  const stats = {
    webgl1Contexts: 0,
    webgl2Contexts: 0,
    webgl2Calls: 0,
    webgl2Disposes: 0,
    fetches: [],
    imports: [],
    renders: 0,
    renderTimes: [],
    pixelRatios: [],
    setLooks: [],
    setParts: [],
    states: [],
    intervals: 0,
  };
  const storageMap = new Map(Object.entries(opts.storage || {}));
  let nowMs = 1000;
  let nextRaf = 1, nextRic = 1, nextTimer = 1, nextInterval = 1;
  const rafQueue = [], ricQueue = [], timers = [];
  const winListeners = {}, docListeners = {};
  const observers = [];
  let reducedMotion = !!opts.reducedMotion;
  let dark = opts.dark !== undefined ? !!opts.dark : true;
  let deviceToken = opts.deviceToken !== undefined ? opts.deviceToken : 'dev-wall-tok';
  let memberToken = opts.memberToken || '';
  let lookHandler = opts.lookHandler || null;
  let renderCostMs = opts.renderCostMs || 0;
  let hitElementOverride = null;

  function notifyObservers(target, type, detail) {
    for (const obs of observers.slice()) {
      for (const reg of obs._regs) {
        if (reg.target !== target) continue;
        if (type === 'attributes' && reg.opts && reg.opts.attributes) {
          if (!reg.opts.attributeFilter || reg.opts.attributeFilter.includes(detail)) {
            obs._cb([{ type: 'attributes', target, attributeName: detail }]);
          }
        }
        if (type === 'childList' && reg.opts && reg.opts.childList) {
          obs._cb([{ type: 'childList', target }]);
        }
      }
    }
  }

  function makeClassList(el) {
    const sync = (next) => {
      if (el.className === next) return;
      el.className = next;
      el.attrs['class'] = next;
      notifyObservers(el, 'attributes', 'class');
    };
    return {
      add(...cs) {
        const s = new Set((el.className || '').split(/\s+/).filter(Boolean));
        cs.forEach(c => s.add(c));
        sync([...s].join(' '));
      },
      remove(...cs) {
        const s = new Set((el.className || '').split(/\s+/).filter(Boolean));
        cs.forEach(c => s.delete(c));
        sync([...s].join(' '));
      },
      contains(c) { return (el.className || '').split(/\s+/).includes(c); },
      toggle(c, f) { const on = f === undefined ? !this.contains(c) : !!f; if (on) this.add(c); else this.remove(c); return on; },
    };
  }

  function matchSingle(el, sel) {
    if (!el || !sel) return false;
    sel = sel.trim();
    if (!sel) return false;
    if (sel.includes(':not(')) {
      const m = /^([^:]+)((?::not\([^)]+\))+)$/.exec(sel);
      if (m) {
        if (!matchSingle(el, m[1])) return false;
        const negs = [...m[2].matchAll(/:not\(([^)]+)\)/g)].map(x => x[1]);
        return negs.every(n => !matchSingle(el, n));
      }
    }
    if (sel.startsWith('#')) return (el.id || el.attrs.id) === sel.slice(1);
    if (sel.startsWith('.')) return (el.className || '').split(/\s+/).includes(sel.slice(1));
    if (sel.startsWith('[')) {
      const m = /^\[([^=\]]+)(?:="([^"]*)")?\]$/.exec(sel);
      if (!m) return false;
      if (!Object.prototype.hasOwnProperty.call(el.attrs, m[1])) return false;
      return m[2] === undefined || el.attrs[m[1]] === m[2];
    }
    const attrM = /^([a-z0-9_-]+)\[([^=\]]+)(?:="([^"]*)")?\]$/i.exec(sel);
    if (attrM) {
      if (el.tagName !== attrM[1].toUpperCase()) return false;
      if (!Object.prototype.hasOwnProperty.call(el.attrs, attrM[2])) return false;
      return attrM[3] === undefined || el.attrs[attrM[2]] === attrM[3];
    }
    return el.tagName === sel.toUpperCase();
  }

  function matchSel(el, sel) {
    if (!el || !sel) return false;
    for (const part of String(sel).split(',').map(s => s.trim()).filter(Boolean)) {
      if (part.includes(' ')) {
        const segs = part.split(/\s+/);
        if (!matchSingle(el, segs[segs.length - 1])) continue;
        let p = el.parentNode;
        let idx = segs.length - 2;
        while (p && idx >= 0) {
          if (matchSingle(p, segs[idx])) idx--;
          p = p.parentNode;
        }
        if (idx < 0) return true;
      } else if (matchSingle(el, part)) {
        return true;
      }
    }
    return false;
  }

  function findDesc(root, sel, out) {
    for (const c of root.children) {
      if (matchSel(c, sel)) out.push(c);
      findDesc(c, sel, out);
    }
    return out;
  }

  function makeEl(tag) {
    const el = {
      tagName: String(tag).toUpperCase(),
      attrs: {},
      dataset: {},
      className: '',
      textContent: '',
      innerHTML: '',
      style: {
        _p: {},
        setProperty(k, v) { this._p[k] = String(v); },
        getPropertyValue(k) { return this._p[k] || ''; },
      },
      children: [],
      parentNode: null,
      _hidden: false,
      width: 0, height: 0, _cssSize: 76,
      _listeners: {},
      get isConnected() {
        let cur = el;
        while (cur) { if (cur === docEl || cur === bodyEl || cur === headEl) return true; cur = cur.parentNode; }
        return false;
      },
      get hidden() { return el._hidden; },
      set hidden(v) {
        el._hidden = !!v;
        if (v) el.attrs.hidden = ''; else delete el.attrs.hidden;
        notifyObservers(el, 'attributes', 'hidden');
      },
      setAttribute(k, v) {
        el.attrs[k] = String(v);
        if (k === 'id') el.id = String(v);
        if (k === 'class') el.className = String(v);
        notifyObservers(el, 'attributes', k);
      },
      getAttribute(k) { return Object.prototype.hasOwnProperty.call(el.attrs, k) ? el.attrs[k] : null; },
      hasAttribute(k) { return Object.prototype.hasOwnProperty.call(el.attrs, k); },
      removeAttribute(k) {
        delete el.attrs[k];
        if (k === 'src') delete el._src;
        notifyObservers(el, 'attributes', k);
      },
      addEventListener(ev, fn) { (el._listeners[ev] = el._listeners[ev] || []).push(fn); },
      dispatchEvent(ev) {
        const type = typeof ev === 'string' ? ev : (ev && ev.type);
        const evt = typeof ev === 'string' ? { type, preventDefault() {}, stopPropagation() {} } : ev;
        for (const fn of (el._listeners[type] || []).slice()) fn(evt);
      },
      appendChild(ch) {
        if (ch.parentNode) ch.parentNode.removeChild(ch);
        el.children.push(ch); ch.parentNode = el;
        notifyObservers(el, 'childList');
        return ch;
      },
      insertBefore(ch, ref) {
        if (ch.parentNode) ch.parentNode.removeChild(ch);
        const i = ref ? el.children.indexOf(ref) : -1;
        if (i >= 0) el.children.splice(i, 0, ch); else el.children.unshift(ch);
        ch.parentNode = el;
        notifyObservers(el, 'childList');
        return ch;
      },
      removeChild(ch) {
        const i = el.children.indexOf(ch);
        if (i >= 0) el.children.splice(i, 1);
        if (ch.parentNode === el) ch.parentNode = null;
        notifyObservers(el, 'childList');
        return ch;
      },
      remove() { if (el.parentNode) el.parentNode.removeChild(el); },
      closest(sel) { let c = el; while (c) { if (matchSel(c, sel)) return c; c = c.parentNode; } return null; },
      querySelector(sel) { return findDesc(el, sel, [])[0] || null; },
      querySelectorAll(sel) { return findDesc(el, sel, []); },
      contains(other) { let c = other; while (c) { if (c === el) return true; c = c.parentNode; } return false; },
      getBoundingClientRect() {
        return { width: el._cssSize, height: el._cssSize, left: 922, top: 880, right: 922 + el._cssSize, bottom: 880 + el._cssSize };
      },
      get firstChild() { return el.children[0] || null; },
      get src() { return el._src || el.attrs.src || ''; },
      set src(v) { el._src = String(v); el.attrs.src = String(v); },
      focus() {},
      blur() {},
      getContext(kind) {
        if (kind === 'webgl2') {
          stats.webgl2Calls++;
          if (opts.noWebGL2) return null;
          stats.webgl2Contexts++;
          let lost = false;
          return {
            isContextLost: () => lost,
            getExtension(name) {
              if (name === 'WEBGL_lose_context') return { loseContext() { lost = true; stats.webgl2Disposes++; } };
              return null;
            },
          };
        }
        if (kind === 'webgl') { stats.webgl1Contexts++; return null; }
        return null;
      },
    };
    el.classList = makeClassList(el);
    return el;
  }

  const docEl = makeEl('html');
  docEl.setAttribute('data-panel', '');
  docEl.setAttribute('data-panel-theme', dark ? 'dark' : 'light');
  const headEl = makeEl('head');
  const bodyEl = makeEl('body');
  docEl.children.push(headEl, bodyEl);
  headEl.parentNode = docEl;
  bodyEl.parentNode = docEl;

  const pathname = opts.pathname || '/home';
  const search = opts.search !== undefined ? opts.search : '?panel=true&kiosk=true';
  const doc = {
    documentElement: docEl,
    head: headEl,
    body: bodyEl,
    baseURI: 'http://localhost:8000' + pathname + search,
    readyState: opts.readyState || 'loading',
    hidden: false,
    visibilityState: 'visible',
    createElement: makeEl,
    addEventListener(ev, fn) { (docListeners[ev] = docListeners[ev] || []).push(fn); },
    dispatchEvent(ev) {
      const type = typeof ev === 'string' ? ev : (ev && ev.type);
      const evt = typeof ev === 'string' ? { type } : ev;
      for (const fn of (docListeners[type] || []).slice()) fn(evt);
    },
    getElementById(id) { return findDesc(docEl, '#' + id, [])[0] || null; },
    querySelector(sel) { return findDesc(docEl, sel, [])[0] || null; },
    querySelectorAll(sel) { return findDesc(docEl, sel, []); },
    elementFromPoint() {
      if (hitElementOverride !== null) return hitElementOverride;
      return findDesc(docEl, '#panel-chat-orb', [])[0] || bodyEl;
    },
  };

  const localStorageObj = {
    getItem(k) { return storageMap.has(k) ? storageMap.get(k) : null; },
    setItem(k, v) { storageMap.set(k, String(v)); },
    removeItem(k) { storageMap.delete(k); },
  };

  global.MutationObserver = class {
    constructor(cb) { this._cb = cb; this._regs = []; observers.push(this); }
    observe(target, o) { this._regs.push({ target, opts: o || {} }); }
    disconnect() { this._regs.length = 0; }
  };

  global.window = global;
  global.document = doc;
  global.localStorage = localStorageObj;
  global.navigator = { onLine: true };
  global.location = { pathname, search, href: 'http://localhost:8000' + pathname + search, origin: 'http://localhost:8000' };
  global.devicePixelRatio = opts.dpr !== undefined ? opts.dpr : 2;
  global.performance = { now: () => nowMs };
  global.chfBase = opts.chfBase !== undefined ? opts.chfBase : '';
  global.chfAuthUrl = (u) => {
    const q = memberToken ? ('member_token=' + encodeURIComponent(memberToken))
      : (deviceToken ? ('device_token=' + encodeURIComponent(deviceToken)) : '');
    if (!q) return u;
    return u + (u.includes('?') ? '&' : '?') + q;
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
  global.setInterval = (fn, ms) => { stats.intervals++; return nextInterval++; };
  global.clearInterval = () => {};
  global.addEventListener = (ev, fn) => { (winListeners[ev] = winListeners[ev] || []).push(fn); };
  global.dispatchWindowEvent = (ev) => {
    const type = typeof ev === 'string' ? ev : ev.type;
    for (const fn of (winListeners[type] || []).slice()) fn({ type });
  };

  const fakeThree = {
    SRGBColorSpace: 'srgb',
    NoToneMapping: 0,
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
    WebGLRenderer: class {
      constructor() {
        this.capabilities = { maxSamples: 4 };
        this.info = { render: { calls: 4, triangles: 13110 }, programs: [{}, {}] };
      }
      setClearColor() {}
      setPixelRatio(pr) { stats.pixelRatios.push(pr); }
      setSize() {}
      render() {
        stats.renders++;
        stats.renderTimes.push(nowMs);
        if (renderCostMs > 0) nowMs += renderCostMs;
      }
      compileAsync() { return Promise.resolve(); }
      dispose() {}
    },
  };

  const fakeCharMod = {
    HOME_CAMERA: { az: 11, el: 6, dist: 2.88, targetY: 0.54, fov: 30 },
    SMALL_CAMERA: { az: 8, el: 5, dist: 2.18, targetY: 0.50, fov: 30 },
    build(THREE, buildOpts) {
      let curParts = null;
      if (buildOpts && buildOpts.look) stats.setLooks.push(JSON.parse(JSON.stringify(buildOpts.look)));
      return {
        root: { getObjectByName() { return null; } },
        setDark() {},
        setLook(lk) { stats.setLooks.push(JSON.parse(JSON.stringify(lk))); },
        setParts(p) { curParts = p || null; stats.setParts.push(p ? p._tag : null); },
        getParts() { return curParts; },
        setState(s) { stats.states.push(s); },
        setLevel() {},
        pose() {},
        update() {},
        warm() { return Promise.resolve(); },
        dispose() { if (curParts && curParts.dispose) curParts.dispose(); },
      };
    },
  };

  const fakePartsMod = {
    async loadParts(THREE, sel) {
      return {
        _tag: JSON.stringify({ hat: sel.hat, glasses: sel.glasses, scarf: sel.scarf }),
        mesh: { name: 'argyle_parts' },
        triangles: 2400,
        recolor() { return false; },
        setDark() {},
        dispose() {},
      };
    },
  };

  global.fetch = async (url, init) => {
    const s = String(url);
    const method = (init && init.method) || 'GET';
    stats.fetches.push({ url: s, method });
    if (s.includes('api/argyle/look/me')) {
      return { ok: false, status: 403, async json() { return { detail: 'wall forbidden' }; } };
    }
    if (s.endsWith('api/argyle/look') || s.includes('api/argyle/look?')) {
      const res = lookHandler ? lookHandler(s) : {
        status: 200,
        body: {
          look: { tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round', hat: null, glasses: null, scarf: null },
          key: '0000000000000000',
          pictures: false,
          chosen: false,
          description: '',
        },
      };
      return { ok: res.status >= 200 && res.status < 300, status: res.status, async json() { return res.body; } };
    }
    return { ok: true, status: 200, async arrayBuffer() { return new ArrayBuffer(16); } };
  };

  const up = opts.chfBase || '';
  global.ArgyleCharacterConfig = {
    mode: 'wall',
    apiBase: up,
    version: 'v-wall-test',
    threeCoreUrl: up + 'static/vendor/three-r187/three.core.js?v=1',
    threeUrl: up + 'static/vendor/three-r187/three.module.js?v=1',
    moduleUrl: up + 'static/argyle_character.js?v=1',
    meshUrl: up + 'static/argyle_character.mesh.bin?v=1',
    partsUrl: up + 'static/argyle_parts.js?v=1',
    stills: {
      idle_light: up + 'static/argyle_stills/idle_light.webp?v=1',
      idle_dark: up + 'static/argyle_stills/idle_dark.webp?v=1',
      listening_light: up + 'static/argyle_stills/listening_light.webp?v=1',
      listening_dark: up + 'static/argyle_stills/listening_dark.webp?v=1',
      thinking_light: up + 'static/argyle_stills/thinking_light.webp?v=1',
      thinking_dark: up + 'static/argyle_stills/thinking_dark.webp?v=1',
      speaking_light: up + 'static/argyle_stills/speaking_light.webp?v=1',
      speaking_dark: up + 'static/argyle_stills/speaking_dark.webp?v=1',
    },
    _import: async (rel) => {
      stats.imports.push(rel);
      if (rel.includes('three')) return fakeThree;
      if (rel.includes('argyle_parts')) return fakePartsMod;
      return fakeCharMod;
    },
  };

  async function step(ms) {
    nowMs += ms;
    const readyTimers = [];
    for (let j = timers.length - 1; j >= 0; j--) {
      if (timers[j].due <= nowMs) readyTimers.unshift(timers.splice(j, 1)[0]);
    }
    for (const item of readyTimers) item.fn();
    for (const item of ricQueue.splice(0)) item.fn({ timeRemaining: () => 50 });
    for (const item of rafQueue.splice(0)) item.fn(nowMs);
    for (let k = 0; k < 6; k++) await Promise.resolve();
  }

  async function advance(totalMs, stepMs = 34) {
    let rem = totalMs;
    while (rem > 0) {
      const d = Math.min(rem, stepMs);
      rem -= d;
      await step(d);
    }
  }

  function fireLoad() {
    doc.readyState = 'complete';
    global.dispatchWindowEvent('load');
  }

  function setHidden(v) {
    doc.hidden = !!v;
    doc.visibilityState = v ? 'hidden' : 'visible';
    doc.dispatchEvent('visibilitychange');
  }

  return {
    stats, storageMap, doc, docEl, headEl, bodyEl, makeEl,
    step, advance, fireLoad, setHidden,
    setRenderCostMs(v) { renderCostMs = v; },
    setHitElement(el) { hitElementOverride = el; },
    setLookHandler(fn) { lookHandler = fn; },
    get nowMs() { return nowMs; },
  };
}
"""


def _load_scripts():
    return read('static/argyle_orb.js') + '\n' + read('static/argyle_character_home.js') + '\n'


def scenario_wall_household_look_only_never_personal_even_with_pin():
    personal = {
        'own': {'tint': '#ff0000', 'iris': '#ff0000', 'finish': 'pearl', 'eyes': 'almond',
                'hat': {'id': 'crown', 'color': '#e2b23c'}, 'glasses': None, 'scarf': None},
        'look': {'tint': '#ff0000', 'iris': '#ff0000', 'finish': 'pearl', 'eyes': 'almond',
                 'hat': {'id': 'crown', 'color': '#e2b23c'}, 'glasses': None, 'scarf': None},
        'key': '9999999999999999', 'pictures': True, 'chosen': True,
    }
    household = {
        'look': {'tint': '#2fa79a', 'iris': '#2f7fd8', 'finish': 'milky', 'eyes': 'round',
                 'hat': {'id': 'wizard', 'color': '#4a4aa8'}, 'glasses': None, 'scarf': None},
        'key': '1234567890abcdef', 'pictures': True, 'chosen': True, 'description': 'teal wizard',
    }
    storage = {
        'chauffeur_member_id': 'alice',
        'chauffeur_member_token': 'pin-token-alice',
        'chauffeur_argyle_look::alice': json.dumps(personal),
    }
    tail = r"""
(async () => {
  h.setLookHandler(() => ({ status: 200, body: HH }));
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(2200, 100);
  const lookMeCalls = h.stats.fetches.filter(f => f.url.includes('look/me')).length;
  const hhCalls = h.stats.fetches.filter(f => f.url.endsWith('../api/argyle/look'));
  const picPosts = h.stats.fetches.filter(f => f.url.includes('look/pictures') && f.method === 'POST').length;
  const cachedWall = JSON.parse(localStorage.getItem('chauffeur_argyle_wall_look') || 'null');
  console.log(JSON.stringify({
    lookMeCalls,
    hhCallCount: hhCalls.length,
    picPosts,
    appliedTint: h.stats.setLooks[h.stats.setLooks.length - 1]?.tint,
    appliedKey: window.ArgyleCharacter._stats().lookKey,
    cachedKey: cachedWall && cachedWall.key,
    stillSrc: orb.querySelector('.argyle-char-still-img').src,
  }));
})();
""".replace('HH', json.dumps(household))
    got = run_node(
        WALL_HARNESS
        + '\nconst h = makeWallHarness({ pathname: "/board/kitchen", chfBase: "../", storage: '
        + json.dumps(storage) + ', memberToken: "pin-token-alice" });\n'
        + _load_scripts() + tail
    )
    check(got['lookMeCalls'] == 0, f'wall called look/me: {got}')
    check(got['hhCallCount'] >= 1, f'wall did not call ../api/argyle/look on /board/kitchen: {got}')
    check(got['picPosts'] == 0, f'wall tried to POST pictures: {got}')
    check(got['appliedTint'] == '#2fa79a' and got['appliedKey'] == '1234567890abcdef',
          f'wall did not wear household look: {got}')
    check(got['cachedKey'] == '1234567890abcdef', f'wall did not cache household look: {got}')
    check('9999999999999999' not in got['stillSrc'], f'wall leaked personal look still: {got}')


def scenario_wall_first_paint_from_saved_cache_and_refresh_without_new_timer():
    cached_hh = {
        'look': {'tint': '#4f8fd6', 'iris': '#2f9e6b', 'finish': 'pearl', 'eyes': 'almond',
                 'hat': {'id': 'beanie', 'color': '#d65f5f'}, 'glasses': None, 'scarf': None},
        'key': 'aabbccdd11223344', 'pictures': True, 'chosen': True, 'description': 'sky beanie',
    }
    updated_hh = {
        'look': {'tint': '#e07f4f', 'iris': '#8454f0', 'finish': 'clear', 'eyes': 'round',
                 'hat': {'id': 'wizard', 'color': '#4a4aa8'}, 'glasses': None, 'scarf': None},
        'key': 'eeff001122334455', 'pictures': True, 'chosen': True, 'description': 'amber wizard',
    }
    storage = {'chauffeur_argyle_wall_look': json.dumps(cached_hh)}
    tail = r"""
(async () => {
  let cur = CACHED;
  h.setLookHandler(() => ({ status: 200, body: cur }));
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  const firstPaintSrc = orb.querySelector('.argyle-char-still-img').src;
  const firstPaintHidden = orb.querySelector('.argyle-char-still-img').hidden;
  const contextsAtFirstPaint = h.stats.webgl2Contexts;
  h.fireLoad();
  await h.advance(2200, 100);
  const intervalsCreated = h.stats.intervals;

  // Look changed on a phone -> wall's regular refresh hook updates it in place (still 1 context, 0 intervals)!
  cur = UPDATED;
  await window.ArgyleCharacter.onWallRefresh();
  await h.advance(100, 50);
  const updatedSrc = orb.querySelector('.argyle-char-still-img').src;
  const updatedKey = window.ArgyleCharacter._stats().lookKey;
  const contextsAfterUpdate = h.stats.webgl2Contexts;

  // Image load error on household picture falls back to glass orb still (argyle-char-calm), never wrong character or empty
  orb.querySelector('.argyle-char-still-img').dispatchEvent('error');
  const fallbackSrc = orb.querySelector('.argyle-char-still-img').src;
  const fallbackHidden = orb.querySelector('.argyle-char-still-img').hidden;
  const fallbackCalm = orb.classList.contains('argyle-char-calm');

  console.log(JSON.stringify({
    firstPaintSrc, firstPaintHidden, contextsAtFirstPaint, intervalsCreated,
    updatedSrc, updatedKey, contextsAfterUpdate, fallbackSrc, fallbackHidden, fallbackCalm,
  }));
})();
""".replace('CACHED', json.dumps(cached_hh)).replace('UPDATED', json.dumps(updated_hh))
    got = run_node(
        WALL_HARNESS
        + '\nconst h = makeWallHarness({ storage: ' + json.dumps(storage) + ' });\n'
        + _load_scripts() + tail
    )
    check(not got['firstPaintHidden'] and 'aabbccdd11223344/idle_dark.webp' in got['firstPaintSrc']
          and 'device_token=dev-wall-tok' in got['firstPaintSrc'],
          f'first paint did not use cached household still via chfAuthUrl: {got}')
    check(got['contextsAtFirstPaint'] == 0, f'created context at first paint: {got}')
    check(got['intervalsCreated'] == 0, f'wall created its own setInterval timer: {got}')
    check(got['updatedKey'] == 'eeff001122334455' and 'eeff001122334455' in got['updatedSrc'],
          f'onWallRefresh did not apply updated household look: {got}')
    check(got['contextsAfterUpdate'] == 1, f'look swap created second context: {got}')
    check(got['fallbackCalm'] and got['fallbackHidden'] and got['fallbackSrc'] == '',
          f'broken chosen household picture did not fall back to calm glass orb still: {got}')


def scenario_wall_no_download_without_panel_true_and_assets_climb_with_ver():
    from fastapi.testclient import TestClient
    import main
    client = TestClient(main.app)

    # Desktop (no ?panel=true): MUST download nothing new!
    for path in ('/home', '/chores', '/calendar'):
        r = client.get(path)
        check(r.status_code == 200, f'GET {path} failed: {r.status_code}')
        check('argyle_character_home.js' not in r.text, f'{path} without ?panel=true downloaded argyle_character_home.js!')
        check('ArgyleCharacterConfig' not in r.text, f'{path} without ?panel=true emitted ArgyleCharacterConfig!')

    # Wall (?panel=true): loads argyle_character_home.js with _up climb and |ver
    r_home = client.get('/home?panel=true')
    check(r_home.status_code == 200, f'GET /home?panel=true failed: {r_home.status_code}')
    check('static/argyle_character_home.js?v=' in r_home.text, '/home?panel=true missing versioned argyle_character_home.js')
    check("mode: 'wall'" in r_home.text or '"mode": "wall"' in r_home.text, '/home?panel=true missing wall mode config')

    # Nested board route (/board/...) must climb with ../
    r_board = client.get('/board/home?panel=true')
    if r_board.status_code == 200:
        check('../static/argyle_character_home.js?v=' in r_board.text, '/board/... missing ../ climb for argyle_character_home.js')
        check('../static/argyle_stills/idle_dark.webp?v=' in r_board.text, '/board/... missing ../ climb for stills')

    # /house/twin?panel=true climbs with ../ (FastAPI redirects /house/twin/ -> /house/twin)
    r_twin = client.get('/house/twin?panel=true')
    if r_twin.status_code == 200:
        check('../static/argyle_character_home.js?v=' in r_twin.text, '/house/twin missing ../ climb')
        check('../static/argyle_stills/idle_dark.webp?v=' in r_twin.text, '/house/twin missing ../ climb for stills')

    # Verify trailing-slash /house/twin/ template climb produces ../../ (e.g., under HA ingress proxy)
    from types import SimpleNamespace
    fake_req = SimpleNamespace(
        url=SimpleNamespace(path='/api/hassio_ingress/tok/house/twin/'),
        query_params={'panel': 'true'},
    )
    rendered_nav = main.templates.get_template('nav.html').render(request=fake_req)
    check('../../static/argyle_character_home.js?v=' in rendered_nav, '/house/twin/ missing ../../ climb')
    check('../../static/argyle_stills/idle_dark.webp?v=' in rendered_nav, '/house/twin/ missing ../../ climb for stills')


def scenario_wall_starts_late_after_load_and_idle():
    tail = r"""
(async () => {
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  // Before load: nothing downloaded, 0 contexts
  await h.advance(2000, 100);
  const beforeLoad = { ctx: h.stats.webgl2Contexts, imports: h.stats.imports.length, live: orb.classList.contains('argyle-char-live') };

  // Load fires -> wait 1400ms (< 1.5s): STILL nothing downloaded, 0 contexts!
  h.fireLoad();
  await h.advance(1400, 100);
  const at1400 = { ctx: h.stats.webgl2Contexts, imports: h.stats.imports.length, live: orb.classList.contains('argyle-char-live') };

  // Past 1500ms + idle -> boots 1 context and fades in live!
  await h.advance(500, 100);
  const afterBoot = { ctx: h.stats.webgl2Contexts, imports: h.stats.imports.length, live: orb.classList.contains('argyle-char-live') };

  // Measure resting cadence over 1000ms -> must be <= 30 fps!
  const beforeRenders = h.stats.renders;
  await h.advance(1000, 16); // simulate 60Hz rAF ticks
  const rendersIn1s = h.stats.renders - beforeRenders;
  console.log(JSON.stringify({ beforeLoad, at1400, afterBoot, rendersIn1s }));
})();
"""
    got = run_node(WALL_HARNESS + '\nconst h = makeWallHarness();\n' + _load_scripts() + tail)
    check(got['beforeLoad']['ctx'] == 0 and got['beforeLoad']['imports'] == 0 and not got['beforeLoad']['live'],
          f'booted before load: {got}')
    check(got['at1400']['ctx'] == 0 and got['at1400']['imports'] == 0 and not got['at1400']['live'],
          f'booted before 1.5s post-load delay: {got}')
    check(got['afterBoot']['ctx'] == 1 and got['afterBoot']['live'], f'did not boot after 1.5s + idle: {got}')
    check(15 <= got['rendersIn1s'] <= 31, f'resting fps out of 30fps cap: {got}')


def scenario_wall_stopped_states_and_return_zero_frames():
    tail = r"""
(async () => {
  const chat = h.makeEl('div'); chat.setAttribute('id', 'chat-overlay-container'); document.body.appendChild(chat);
  const flyout = h.makeEl('div'); flyout.setAttribute('id', 'panel-shelf-flyout'); flyout.classList.add('hidden'); document.body.appendChild(flyout);
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(2000, 100);

  async function checkPause(name, enter, leave) {
    enter();
    await h.advance(40, 20);
    const canvasKeptWhilePaused = orb.classList.contains('argyle-char-live');
    const loopRunningWhilePaused = window.ArgyleCharacter._stats().loopRunning;
    const r0 = h.stats.renders;
    await h.advance(600, 34);
    const framesWhilePaused = h.stats.renders - r0;
    leave();
    await h.advance(40, 20);
    const r1 = h.stats.renders;
    await h.advance(400, 34);
    const framesAfterResume = h.stats.renders - r1;
    const liveAfterResume = orb.classList.contains('argyle-char-live');
    return { name, canvasKeptWhilePaused, loopRunningWhilePaused, framesWhilePaused, framesAfterResume, liveAfterResume };
  }

  const results = [];
  // 1. Page hidden
  results.push(await checkPause('hidden', () => h.setHidden(true), () => h.setHidden(false)));
  // 2. Photo screensaver (#panel-screensaver)
  let ss = null;
  results.push(await checkPause('screensaver',
    () => { window._chfSsActive = true; ss = h.makeEl('div'); ss.setAttribute('id', 'panel-screensaver'); document.body.appendChild(ss); },
    () => { window._chfSsActive = false; if (ss) ss.remove(); ss = null; }));
  // 3. Twin idle (html[data-twin-idle])
  results.push(await checkPause('twin-idle',
    () => document.documentElement.setAttribute('data-twin-idle', ''),
    () => document.documentElement.removeAttribute('data-twin-idle')));
  // 4. Chat open (.panel-chat-hidden) + closing fade-out where #chat-overlay-container still intercepts elementFromPoint
  results.push(await checkPause('chat-open',
    () => { chat.classList.add('panel-chat-open'); orb.classList.add('panel-chat-hidden'); h.setHitElement(chat); },
    () => { chat.classList.remove('panel-chat-open'); orb.classList.remove('panel-chat-hidden'); /* hit still chat during fade! */ }));
  h.setHitElement(orb);
  // 5. Overlay covering it (shelf flyout unhidden)
  results.push(await checkPause('overlay-flyout',
    () => flyout.classList.remove('hidden'),
    () => flyout.classList.add('hidden')));
  // 6. Arbitrary covering overlay detected via elementFromPoint
  const modal = h.makeEl('div'); modal.setAttribute('role', 'dialog'); document.body.appendChild(modal);
  results.push(await checkPause('overlay-hit',
    () => { h.setHitElement(modal); document.dispatchEvent('pointerdown'); },
    () => { h.setHitElement(orb); modal.remove(); document.dispatchEvent('pointerdown'); }));

  console.log(JSON.stringify({ results, contexts: h.stats.webgl2Contexts }));
})();
"""
    got = run_node(WALL_HARNESS + '\nconst h = makeWallHarness();\n' + _load_scripts() + tail)
    check(got['contexts'] == 1, f'pauses created extra contexts: {got}')
    for r in got['results']:
        check(r['canvasKeptWhilePaused'] and not r['loopRunningWhilePaused'] and r['framesWhilePaused'] == 0,
              f'{r["name"]} did not keep last frame or stop drawing while paused: {r}')
        check(r['liveAfterResume'] and r['framesAfterResume'] > 0,
              f'{r["name"]} did not resume after leaving pause: {r}')


def scenario_wall_no_context_on_3d_pages_detected_by_page_contents():
    # Every detection signal works EVEN AT A NEUTRAL URL (/custom-page)!
    cases = [
        ('importmap-three', 'const s = h.makeEl("script"); s.setAttribute("type", "importmap"); s.textContent = JSON.stringify({imports:{three:"/static/three.js"}}); h.headEl.appendChild(s);'),
        ('script-three', 'const s = h.makeEl("script"); s.setAttribute("src", "static/vendor/three.min.js"); h.bodyEl.appendChild(s);'),
        ('global-three', 'window.THREE = { WebGLRenderer() {} };'),
        ('twin-canvas', 'const c = h.makeEl("main"); c.setAttribute("id", "twin-canvas"); h.bodyEl.appendChild(c);'),
        ('editor-scene', 'const c = h.makeEl("div"); c.setAttribute("id", "editor-scene"); h.bodyEl.appendChild(c);'),
        ('material-library', 'const c = h.makeEl("main"); c.setAttribute("id", "material-library"); h.bodyEl.appendChild(c);'),
        ('family-map', 'const c = h.makeEl("div"); c.setAttribute("id", "family-map"); h.bodyEl.appendChild(c);'),
        ('room-3d', 'const c = h.makeEl("div"); c.setAttribute("id", "room"); h.bodyEl.appendChild(c);'),
        ('maplibre-canvas', 'const c = h.makeEl("canvas"); c.classList.add("maplibregl-canvas"); h.bodyEl.appendChild(c);'),
    ]
    for label, setup in cases:
        tail = f"""
(async () => {{
  {setup}
  const orb = window.ArgyleOrb.create({{ id: 'panel-chat-orb', label: 'Ask Argyle' }});
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(2500, 100);
  const img = orb.querySelector('.argyle-char-still-img');
  console.log(JSON.stringify({{
    label: {json.dumps(label)},
    ctx: h.stats.webgl2Calls,
    imports: h.stats.imports.length,
    live: orb.classList.contains('argyle-char-live'),
    stillSrc: img ? img.src : '',
    stillHidden: img ? img.hidden : true,
  }}));
}})();
"""
        got = run_node(WALL_HARNESS + '\nconst h = makeWallHarness({ pathname: "/custom-page" });\n' + _load_scripts() + tail)
        check(got['ctx'] == 0 and got['imports'] == 0 and not got['live'],
              f'3D page ({label}) created context or imported three.js: {got}')
        check(not got['stillHidden'] and 'idle_dark.webp' in got['stillSrc'],
              f'3D page ({label}) did not show still: {got}')

    # Also test dynamic MapLibre canvas added AFTER boot -> disposes context immediately!
    tail_dyn = r"""
(async () => {
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(2200, 100);
  const liveBefore = orb.classList.contains('argyle-char-live');
  const mapCvs = h.makeEl('canvas'); mapCvs.classList.add('maplibregl-canvas');
  document.body.appendChild(mapCvs);
  await h.advance(100, 50);
  console.log(JSON.stringify({
    liveBefore,
    liveAfter: orb.classList.contains('argyle-char-live'),
    disposes: h.stats.webgl2Disposes,
    ready: window.ArgyleCharacter._stats().ready,
  }));
})();
"""
    got_dyn = run_node(WALL_HARNESS + '\nconst h = makeWallHarness();\n' + _load_scripts() + tail_dyn)
    check(got_dyn['liveBefore'] and not got_dyn['liveAfter'] and got_dyn['disposes'] >= 1 and not got_dyn['ready'],
          f'dynamic 3D canvas did not dispose Argyle context: {got_dyn}')


def scenario_wall_slow_panel_steps_down_and_never_remembers():
    tail = r"""
(async () => {
  // Even on dpr=1, wall starts at pr=2; CPU > 12ms stays a second signal (after 3s warmup, 2 slow windows per step).
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(1800, 100);
  const startPr = window.ArgyleCharacter._stats().pixelRatio;

  // Helper advancing exact simulated ms (renderCostMs also advances h.nowMs inside render())
  async function advanceSim(ms, stepMs) {
    const end = h.nowMs + ms;
    while (h.nowMs < end) await h.step(stepMs);
  }

  h.setRenderCostMs(16);
  // Warmup (first 3s live) must not demote
  await advanceSim(2800, 20);
  const prAfterWarmup = window.ArgyleCharacter._stats().pixelRatio;
  // Finish warmup (~300ms) + 2 slow 2s windows -> 2 -> 1.5
  await advanceSim(4500, 20);
  const prAfter1 = window.ArgyleCharacter._stats().pixelRatio;
  await advanceSim(4300, 20);
  const prAfter2 = window.ArgyleCharacter._stats().pixelRatio;
  await advanceSim(4300, 20);
  const prAfter3 = window.ArgyleCharacter._stats().pixelRatio;
  await advanceSim(4300, 20);
  const fpsCapAfter = window.ArgyleCharacter._stats().wallFpsCap;
  const rBefore15 = h.stats.renders;
  await advanceSim(1000, 20);
  const rendersAt15 = h.stats.renders - rBefore15;
  await advanceSim(4600, 30);
  const afterStill = {
    live: orb.classList.contains('argyle-char-live'),
    ready: window.ArgyleCharacter._stats().ready,
    pauseReason: window.ArgyleCharacter._stats().wallPauseReason,
    disposes: h.stats.webgl2Disposes,
    storedFallback: localStorage.getItem('chauffeur_argyle_char_fallback'),
  };
  const rAfterStill = h.stats.renders;
  await advanceSim(1000, 34);
  const framesAfterStill = h.stats.renders - rAfterStill;
  console.log(JSON.stringify({ startPr, prAfterWarmup, prAfter1, prAfter2, prAfter3, fpsCapAfter, rendersAt15, afterStill, framesAfterStill }));
})();
"""
    got = run_node(WALL_HARNESS + '\nconst h = makeWallHarness({ dpr: 1 });\n' + _load_scripts() + tail)
    check(got['startPr'] == 2 and got['prAfterWarmup'] == 2,
          f'did not start at pr 2 or demoted during warmup: {got}')
    check(got['prAfter1'] == 1.5 and got['prAfter2'] == 1 and got['prAfter3'] == 0.75,
          f'slow panel did not step DPR down 2->1.5->1->0.75: {got}')
    check(got['fpsCapAfter'] == 15 and got['rendersAt15'] <= 16,
          f'slow panel did not step down to 15 fps: {got}')
    check(not got['afterStill']['live'] and not got['afterStill']['ready']
          and got['afterStill']['disposes'] >= 1 and got['framesAfterStill'] == 0,
          f'slow panel did not drop to still and dispose: {got}')
    check(got['afterStill']['storedFallback'] is None,
          f'slow panel remembered itself as broken in localStorage: {got}')


def scenario_wall_late_frames_guard_warmup_consecutive_and_recovery():
    tail = r"""
(async () => {
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(1800, 100);
  const startPr = window.ArgyleCharacter._stats().pixelRatio;

  // Fast CPU render (1 ms) but frames arrive late (55 ms gap vs 31 ms target)
  h.setRenderCostMs(1);
  await h.advance(2900, 55); // within 3s warmup -> no demote
  const prWarmup = window.ArgyleCharacter._stats().pixelRatio;
  await h.advance(2300, 55); // 1 slow window
  await h.advance(2300, 34); // followed by 1 healthy window -> resets streak, no demote
  const prOneSlow = window.ArgyleCharacter._stats().pixelRatio;
  await h.advance(4600, 55); // 2 slow windows -> 1.5
  const pr1 = window.ArgyleCharacter._stats().pixelRatio;
  await h.advance(4600, 55); // -> 1
  await h.advance(4600, 55); // -> 0.75
  await h.advance(4600, 55); // -> 15 fps
  const cap15 = window.ArgyleCharacter._stats().wallFpsCap;
  await h.advance(5000, 95); // at 15 fps (63 ms target), 95 ms gap -> still
  const deg1 = window.ArgyleCharacter._stats().wallDegradedToStill;

  // Recovery from still: 15 min first, then 60 min, then hourly, nothing stored
  await h.advance(10 * 60 * 1000, 60000);
  const stillAt10m = window.ArgyleCharacter._stats().wallDegradedToStill;
  await h.advance(5 * 60 * 1000 + 2000, 60000);
  await h.advance(200, 50);
  const liveAt15m = window.ArgyleCharacter._stats().ready && !window.ArgyleCharacter._stats().wallDegradedToStill;

  // Demote again -> next wait is 60 min (not 15 min)
  await h.advance(3100, 55);
  await h.advance(20000, 55);
  await h.advance(6000, 95);
  const deg2 = window.ArgyleCharacter._stats().wallDegradedToStill;
  await h.advance(20 * 60 * 1000, 60000);
  const stillAt20m = window.ArgyleCharacter._stats().wallDegradedToStill;
  await h.advance(40 * 60 * 1000 + 2000, 60000);
  await h.advance(200, 50);
  const liveAt60m = window.ArgyleCharacter._stats().ready && !window.ArgyleCharacter._stats().wallDegradedToStill;
  console.log(JSON.stringify({
    startPr, prWarmup, prOneSlow, pr1, cap15, deg1, stillAt10m, liveAt15m, deg2, stillAt20m, liveAt60m,
    stored: localStorage.getItem('chauffeur_argyle_char_fallback'),
  }));
})();
"""
    got = run_node(WALL_HARNESS + '\nconst h = makeWallHarness({ dpr: 1 });\n' + _load_scripts() + tail)
    check(got['startPr'] == 2 and got['prWarmup'] == 2 and got['prOneSlow'] == 2, f'warmup/single-window check failed: {got}')
    check(got['pr1'] == 1.5 and got['cap15'] == 15 and got['deg1'], f'late-frame step-down failed: {got}')
    check(got['stillAt10m'] and got['liveAt15m'], f'15m recovery failed: {got}')
    check(got['deg2'] and got['stillAt20m'] and got['liveAt60m'] and got['stored'] is None, f'60m recovery failed: {got}')


def scenario_wall_frame_zero_dom_and_layout_and_late_detection():
    tail = r"""
(async () => {
  const counts = { qs: 0, qsa: 0, gebi: 0, efp: 0, rect: 0 };
  const oQS = h.doc.querySelector.bind(h.doc);
  const oQSA = h.doc.querySelectorAll.bind(h.doc);
  const oGEBI = h.doc.getElementById.bind(h.doc);
  const oEFP = h.doc.elementFromPoint.bind(h.doc);
  h.doc.querySelector = s => { counts.qs++; return oQS(s); };
  h.doc.querySelectorAll = s => { counts.qsa++; return oQSA(s); };
  h.doc.getElementById = id => { counts.gebi++; return oGEBI(id); };
  h.doc.elementFromPoint = (x, y) => { counts.efp++; return oEFP(x, y); };

  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  const oRect = orb.getBoundingClientRect.bind(orb);
  orb.getBoundingClientRect = () => { counts.rect++; return oRect(); };
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(2000, 100);

  counts.qs = counts.qsa = counts.gebi = counts.efp = counts.rect = 0;
  const r0 = h.stats.renders;
  for (let i = 0; i < 10; i++) await h.step(34);
  const frames = h.stats.renders - r0;
  const perFrame = { ...counts };

  // Late overlay and late 3D scene still noticed within 1 second
  const modal = h.makeEl('div');
  h.setHitElement(modal);
  await h.advance(1050, 50);
  const overlayPause = window.ArgyleCharacter._stats().wallPauseReason;
  h.setHitElement(orb);
  await h.advance(1050, 50);
  const overlayResume = window.ArgyleCharacter._stats().wallPauseReason;
  window.THREE = { WebGLRenderer() {} };
  await h.advance(1050, 50);
  const late3d = window.ArgyleCharacter._stats().wallPauseReason;
  const late3dReady = window.ArgyleCharacter._stats().ready;
  console.log(JSON.stringify({ frames, perFrame, overlayPause, overlayResume, late3d, late3dReady }));
})();
"""
    got = run_node(WALL_HARNESS + '\nconst h = makeWallHarness();\n' + _load_scripts() + tail)
    check(got['frames'] >= 8 and all(v == 0 for v in got['perFrame'].values()),
          f'steady-state frames did DOM/layout work: {got}')
    check(got['overlayPause'] == 'overlay' and got['overlayResume'] is None,
          f'late overlay not noticed within 1s: {got}')
    check(got['late3d'] == '3d-page' and not got['late3dReady'],
          f'late 3D scene not noticed within 1s: {got}')


def scenario_wall_pause_keeps_outfit_and_handles_theme_change():
    hh = {
        'look': {'tint': '#2fa79a', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round',
                 'hat': {'id': 'wizard', 'color': '#4a4aa8'}, 'glasses': None, 'scarf': None},
        'key': 'aabbccdd11223344', 'pictures': False, 'chosen': True, 'description': 'teal wizard',
    }
    tail = r"""
(async () => {
  const darkLog = [];
  const origImport = global.ArgyleCharacterConfig._import;
  global.ArgyleCharacterConfig._import = async (rel) => {
    const mod = await origImport(rel);
    if (rel.includes('argyle_character')) {
      return { ...mod, build(T, o) { const inst = mod.build(T, o); return { ...inst, setDark(d) { darkLog.push(!!d); inst.setDark(d); } }; } };
    }
    return mod;
  };
  h.setLookHandler(() => ({ status: 200, body: HH }));
  const flyout = h.makeEl('div'); flyout.setAttribute('id', 'panel-shelf-flyout'); flyout.classList.add('hidden'); document.body.appendChild(flyout);
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  // Before live: chosen household look without pictures shows glass orb still (calm), never plain purple Drop
  const beforeCalm = orb.classList.contains('argyle-char-calm');
  const beforeImgHidden = orb.querySelector('.argyle-char-still-img').hidden;
  h.fireLoad();
  await h.advance(2000, 100);
  // Open menu overlay -> keeps canvas frame, 0 animation frames, theme change repaints 1 static frame
  flyout.classList.remove('hidden');
  await h.advance(40, 20);
  const keptLiveOnMenu = orb.classList.contains('argyle-char-live');
  const r0 = h.stats.renders;
  await h.advance(400, 34);
  const animFramesOnMenu = h.stats.renders - r0;
  document.documentElement.setAttribute('data-panel-theme', 'light');
  await h.advance(40, 20);
  const themeFrameOnMenu = h.stats.renders - r0;
  const loopAfterTheme = window.ArgyleCharacter._stats().loopRunning;
  const lastDark = darkLog[darkLog.length - 1];
  console.log(JSON.stringify({ beforeCalm, beforeImgHidden, keptLiveOnMenu, animFramesOnMenu, themeFrameOnMenu, loopAfterTheme, lastDark }));
})();
""".replace('HH', json.dumps(hh))
    got = run_node(WALL_HARNESS + '\nconst h = makeWallHarness({ storage: {"chauffeur_argyle_wall_look": ' + json.dumps(json.dumps(hh)) + '} });\n' + _load_scripts() + tail)
    check(got['beforeCalm'] and got['beforeImgHidden'], f'chosen look without pictures showed wrong character: {got}')
    check(got['keptLiveOnMenu'] and got['animFramesOnMenu'] == 0, f'overlay pause did not keep canvas or stop loop: {got}')
    check(got['themeFrameOnMenu'] == 1 and not got['loopAfterTheme'] and got['lastDark'] is False,
          f'theme change during pause not handled: {got}')


def scenario_wall_download_retry_and_distant_context_losses():
    # Download failure retries on onWallRefresh, online, and visibility return; real build failure stays final;
    # two context losses days apart do not count as two in a row.
    for trigger in ('refresh', 'online', 'visible'):
        tail = f"""
(async () => {{
  let failOnce = 1;
  const origFetch = global.fetch;
  global.fetch = async (u, init) => {{
    if (failOnce > 0 && String(u).includes('three')) {{ failOnce--; return {{ ok: false, status: 503, async arrayBuffer() {{ return new ArrayBuffer(0); }} }}; }}
    return origFetch(u, init);
  }};
  const orb = window.ArgyleOrb.create({{ id: 'panel-chat-orb', label: 'Ask Argyle' }});
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(2000, 100);
  const readyFail = window.ArgyleCharacter._stats().ready;
  if ({json.dumps(trigger)} === 'refresh') await window.ArgyleCharacter.onWallRefresh();
  else if ({json.dumps(trigger)} === 'online') global.dispatchWindowEvent('online');
  else {{ h.setHidden(true); await h.advance(50, 50); h.setHidden(false); }}
  await h.advance(300, 50);
  console.log(JSON.stringify({{ trigger: {json.dumps(trigger)}, readyFail, readyOk: window.ArgyleCharacter._stats().ready }}));
}})();
"""
        got = run_node(WALL_HARNESS + '\nconst h = makeWallHarness();\n' + _load_scripts() + tail)
        check(not got['readyFail'] and got['readyOk'], f'download failure did not retry on {trigger}: {got}')

    # Real build failure stays final for the page
    tail_build = r"""
(async () => {
  const origImport = global.ArgyleCharacterConfig._import;
  global.ArgyleCharacterConfig._import = async (rel) => {
    const mod = await origImport(rel);
    if (rel.includes('argyle_character')) {
      return { ...mod, build(T, o) { const inst = mod.build(T, o); return { ...inst, warm() { return Promise.reject(new Error('compile fail')); } }; } };
    }
    return mod;
  };
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(2000, 100);
  const c1 = h.stats.webgl2Contexts;
  await window.ArgyleCharacter.onWallRefresh();
  global.dispatchWindowEvent('online');
  await h.advance(300, 50);
  console.log(JSON.stringify({ c1, c2: h.stats.webgl2Contexts, ready: window.ArgyleCharacter._stats().ready }));
})();
"""
    got_b = run_node(WALL_HARNESS + '\nconst h = makeWallHarness();\n' + _load_scripts() + tail_build)
    check(got_b['c1'] == 1 and got_b['c2'] == 1 and not got_b['ready'], f'real build failure retried: {got_b}')

    # Two context losses 2 days apart (even while hidden) do NOT count as two in a row
    tail_ctx = r"""
(async () => {
  let lastCanvas = null;
  const origCreate = h.doc.createElement.bind(h.doc);
  h.doc.createElement = tag => {
    const el = origCreate(tag);
    const ogc = el.getContext.bind(el);
    el.getContext = k => { const c = ogc(k); if (k === 'webgl2' && c) lastCanvas = el; return c; };
    return el;
  };
  let offset = 0;
  const baseNow = Date.now();
  Date.now = () => baseNow + h.nowMs + offset;
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(2000, 100);
  lastCanvas.dispatchEvent({ type: 'webglcontextlost', preventDefault() {} });
  await h.advance(50, 50);
  lastCanvas.dispatchEvent({ type: 'webglcontextrestored' });
  await h.advance(100, 50);
  h.setHidden(true);
  offset += 2 * 86400 * 1000;
  h.setHidden(false);
  await h.advance(50, 50);
  lastCanvas.dispatchEvent({ type: 'webglcontextlost', preventDefault() {} });
  await h.advance(50, 50);
  const cnt = window.ArgyleCharacter._stats().contextLossCount;
  lastCanvas.dispatchEvent({ type: 'webglcontextrestored' });
  await h.advance(100, 50);
  console.log(JSON.stringify({ cnt, ready: window.ArgyleCharacter._stats().ready }));
})();
"""
    got_c = run_node(WALL_HARNESS + '\nconst h = makeWallHarness();\n' + _load_scripts() + tail_ctx)
    check(got_c['cnt'] == 1 and got_c['ready'], f'context losses 2 days apart counted as two in a row: {got_c}')


def scenario_wall_no_webgl_and_reduced_motion_keep_still():
    for flag in ('noWebGL2', 'reducedMotion'):
        tail = r"""
(async () => {
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(2500, 100);
  const img = orb.querySelector('.argyle-char-still-img');
  console.log(JSON.stringify({
    owned: orb.classList.contains('argyle-char-owned'),
    live: orb.classList.contains('argyle-char-live'),
    stillHidden: img ? img.hidden : true,
    stillSrc: img ? img.src : '',
    webgl1: h.stats.webgl1Contexts,
    webgl2: h.stats.webgl2Contexts,
    imports: h.stats.imports.length,
    storedFallback: localStorage.getItem('chauffeur_argyle_char_fallback'),
  }));
})();
"""
        got = run_node(WALL_HARNESS + f'\nconst h = makeWallHarness({{ {flag}: true }});\n' + _load_scripts() + tail)
        check(got['owned'] and not got['live'] and not got['stillHidden'] and 'idle_dark.webp' in got['stillSrc'],
              f'{flag}: wall did not keep visible still: {got}')
        check(got['webgl1'] == 0 and got['webgl2'] == 0 and got['imports'] == 0,
              f'{flag}: created context or downloaded three.js: {got}')
        check(got['storedFallback'] is None, f'{flag}: wrote fallback to localStorage: {got}')


def scenario_wall_moods_and_tap_opens_chat():
    import test_control_grant_js as cc_js
    # Run the real control_center.html wall scripts alongside argyle_orb.js + argyle_character_home.js
    blocks = cc_js._cc_blocks()
    # Pick the glow, talk, and panel-chat-orb DOMContentLoaded blocks from control_center.html
    tail = r"""
(async () => {
  const chat = h.makeEl('div'); chat.setAttribute('id', 'chat-overlay-container'); document.body.appendChild(chat);
  const input = h.makeEl('textarea'); input.setAttribute('id', 'chat-input'); chat.appendChild(input);
  const submit = h.makeEl('button'); submit.setAttribute('id', 'chat-submit-btn'); chat.appendChild(submit);
  const talkBtn = h.makeEl('button'); talkBtn.setAttribute('id', 'chat-talk-btn'); talkBtn.classList.add('hidden'); chat.appendChild(talkBtn);
  const glowEl = h.makeEl('div'); glowEl.setAttribute('id', 'panel-talk-glow'); glowEl.classList.add('hidden'); document.body.appendChild(glowEl);
  window.showGlobalAlert = () => {};

  const realFetch = global.fetch;
  let talkState = 'idle';
  global.fetch = async (url, init) => {
    if (String(url).includes('api/panel/talk')) {
      return { ok: true, status: 200, async json() { return { available: true, state: talkState, glow: true }; } };
    }
    return realFetch(url, init);
  };

  // Load real control_center.html scripts (glow, talk, panel orb open/close)
  CC_SCRIPTS

  document.dispatchEvent('DOMContentLoaded');
  h.fireLoad();
  await h.advance(2200, 100);

  const orb = document.getElementById('panel-chat-orb');
  const exists = !!orb && orb.classList.contains('argyle-char-owned');

  // Satellite listening -> processing -> responding -> idle sets Argyle's mood!
  talkState = 'listening'; await window.chfPanelGlow.tick();
  const moodListen = window.ArgyleOrb.getState(orb).state;
  talkState = 'processing'; await window.chfPanelGlow.tick();
  const moodThink = window.ArgyleOrb.getState(orb).state;
  talkState = 'responding'; await window.chfPanelGlow.tick();
  const moodSpeak = window.ArgyleOrb.getState(orb).state;
  talkState = 'idle'; await window.chfPanelGlow.tick();
  const moodIdle = window.ArgyleOrb.getState(orb).state;

  // Tap orb -> opens chat & hides orb (0 frames while open); Escape -> closes chat & resumes!
  orb.dispatchEvent('click');
  await h.advance(40, 20);
  const chatOpen = chat.classList.contains('panel-chat-open');
  const orbHidden = orb.classList.contains('panel-chat-hidden');
  const r0 = h.stats.renders;
  await h.advance(400, 34);
  const framesWhileChatOpen = h.stats.renders - r0;

  document.dispatchEvent({ type: 'keydown', key: 'Escape' });
  await h.advance(40, 20);
  const chatClosed = !chat.classList.contains('panel-chat-open') && !orb.classList.contains('panel-chat-hidden');

  console.log(JSON.stringify({
    exists, moodListen, moodThink, moodSpeak, moodIdle,
    chatOpen, orbHidden, framesWhileChatOpen, chatClosed,
  }));
})();
"""
    # Include the three relevant script blocks from control_center.html: glow, talk, and chat-orb DOMContentLoaded
    wanted_blocks = [b for b in blocks if any(k in b for k in ('window.chfPanelGlow', 'window.chfPanelTalk', 'panel-chat-orb'))]
    cc_src = '\n'.join(wanted_blocks)
    got = run_node(WALL_HARNESS + '\nconst h = makeWallHarness();\n' + _load_scripts() + tail.replace('CC_SCRIPTS', cc_src))
    check(got['exists'], f'control_center did not create wall character orb: {got}')
    check((got['moodListen'], got['moodThink'], got['moodSpeak'], got['moodIdle']) == ('listening', 'thinking', 'speaking', 'idle'),
          f'wall satellite states did not set Argyle moods: {got}')
    check(got['chatOpen'] and got['orbHidden'] and got['framesWhileChatOpen'] == 0 and got['chatClosed'],
          f'tap did not open/close chat or pause frames: {got}')


def scenario_wall_perf_readout_only_with_perf_1():
    # Without ?perf=1 -> no readout element
    tail_off = r"""
(async () => {
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  h.fireLoad();
  await h.advance(2500, 100);
  console.log(JSON.stringify({ readout: !!document.getElementById('argyle-wall-perf') }));
})();
"""
    got_off = run_node(WALL_HARNESS + '\nconst h = makeWallHarness({ search: "?panel=true&kiosk=true" });\n' + _load_scripts() + tail_off)
    check(got_off['readout'] is False, f'perf readout created without ?perf=1: {got_off}')

    # With ?perf=1 -> shows metrics while live, and explains why still when paused
    tail_on = r"""
(async () => {
  const orb = window.ArgyleOrb.create({ id: 'panel-chat-orb', label: 'Ask Argyle' });
  document.body.appendChild(orb);
  const beforeLoadText = document.getElementById('argyle-wall-perf')?.textContent || '';
  h.fireLoad();
  await h.advance(2800, 34);
  const liveText = document.getElementById('argyle-wall-perf')?.textContent || '';
  orb.classList.add('panel-chat-hidden');
  await h.advance(60, 30);
  const pausedText = document.getElementById('argyle-wall-perf')?.textContent || '';
  console.log(JSON.stringify({ beforeLoadText, liveText, pausedText }));
})();
"""
    got_on = run_node(WALL_HARNESS + '\nconst h = makeWallHarness({ search: "?panel=true&kiosk=true&perf=1" });\n' + _load_scripts() + tail_on)
    check('still' in got_on['beforeLoadText'].lower(), f'perf readout did not say why still before boot: {got_on}')
    for needle in ('/ 30 fps', 'gap', 'cpu', 'full', 'med', 'worst', 'pr', 'draws', 'tri'):
        check(needle in got_on['liveText'].lower(), f'perf readout missing {needle}: {got_on["liveText"]!r}')
    check('still' in got_on['pausedText'].lower() and 'chat' in got_on['pausedText'].lower(),
          f'perf readout did not explain chat-open pause: {got_on["pausedText"]!r}')


def scenario_look_event_refreshes_still_on_3d_page():
    tail = r"""
(async () => {
  const scene = h.makeEl('main'); scene.setAttribute('id', 'twin-canvas'); h.bodyEl.appendChild(scene);
  const orb = window.ArgyleOrb.create({id:'panel-chat-orb'});
  document.body.appendChild(orb); h.fireLoad(); await h.advance(2800,100);
  h.setLookHandler(() => ({status:200,body:{look:{tint:'#123456'},key:'abcdef0123456789',picture_key:'h-abcdef0123456789',chosen:true,pictures:true}}));
  document.dispatchEvent('chf-argyle-look'); await h.advance(200,100);
  console.log(JSON.stringify({key:window.ArgyleCharacter._stats().lookKey,src:orb.querySelector('.argyle-char-still-img')?.src,contexts:h.stats.webgl2Contexts}));
})();
"""
    got = run_node(WALL_HARNESS + '\nconst h = makeWallHarness({search:"?panel=true&kiosk=true"});\n' + _load_scripts() + tail)
    check(got['key'] == 'abcdef0123456789' and 'h-abcdef0123456789' in got['src'], f'3D wall missed household look event: {got}')
    check(got['contexts'] == 0, f'3D page opened a second context: {got}')


SCENARIOS = [v for k, v in sorted(globals().items()) if k.startswith('scenario_')]

if __name__ == '__main__':
    for fn in SCENARIOS:
        fn()
        print('  ok   ', fn.__name__)
    print(f'PASSED {len(SCENARIOS)} argyle wall scenarios')
