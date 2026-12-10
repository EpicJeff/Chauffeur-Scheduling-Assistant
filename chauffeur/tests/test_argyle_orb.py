"""The Argyle orb is one component: one stylesheet, one WebGL1 glass shader
renderer, one factory; the wall and the phone both use it.

Run from chauffeur/:  python tests/test_argyle_orb.py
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

from harness import check  # noqa: E402

GLYPH = 'M13 10V3L4 14h7v7l9-11h-7z'


def read(rel):
    path = os.path.join(ROOT, *rel.split('/'))
    if not os.path.exists(path):
        return ''
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def rule(css, selector):
    """The declarations of the first `selector {` block, or '' when absent."""
    key = selector + ' {'
    if key not in css:
        return ''
    block = css[css.index(key) + len(key):]
    return block[:block.index('}')]


def run_node_script(script):
    node = shutil.which('node')
    if not node:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'orb_test.js')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(script)
        out = subprocess.run([node, path], capture_output=True, text=True)
    check(out.returncode == 0, 'node test threw: ' + out.stderr.strip()[:800])
    lines = [l for l in out.stdout.strip().splitlines() if l.strip()]
    return json.loads(lines[-1])


NODE_DOM_HARNESS = r"""
function makeHarness(opts) {
  opts = opts || {};
  const stats = {
    webglContexts: 0,
    ctx2dContexts: 0,
    drawArraysCalls: 0,
    drawImageCalls: 0,
    programsCreated: 0,
    texturesCreated: 0,
    loseContextCalls: 0,
    contextLostDispatched: 0,
    rafScheduled: 0,
    rafQueue: [],
    listeners: {},
    lastUniforms: {},
  };
  const allEls = [];
  const webglCanvases = [];
  let nowMs = opts.startMs || 1000;
  let nextRafId = 1;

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

  function makeEl(tag) {
    const el = {
      tagName: String(tag).toUpperCase(),
      attrs: {},
      dataset: {},
      style: {},
      children: [],
      isConnected: true,
      width: 0,
      height: 0,
      _cssSize: opts.defaultSize || 76,
      _innerHTML: '',
      _listeners: {},
      setAttribute(k, v) { el.attrs[k] = String(v); },
      getAttribute(k) { return el.attrs[k]; },
      removeAttribute(k) { delete el.attrs[k]; },
      addEventListener(ev, fn) { (el._listeners[ev] = el._listeners[ev] || []).push(fn); },
      removeEventListener(ev, fn) {
        el._listeners[ev] = (el._listeners[ev] || []).filter(f => f !== fn);
      },
      appendChild(child) {
        el.children.push(child);
        child.parentNode = el;
        return child;
      },
      insertBefore(child, ref) {
        const idx = ref ? el.children.indexOf(ref) : -1;
        if (idx >= 0) el.children.splice(idx, 0, child);
        else el.children.unshift(child);
        child.parentNode = el;
        return child;
      },
      querySelector(sel) {
        if (sel.startsWith('.')) {
          const cls = sel.slice(1);
          return el.children.find(c => (c.className || '').split(/\s+/).includes(cls)) || null;
        }
        if (sel === 'canvas') return el.children.find(c => c.tagName === 'CANVAS') || null;
        if (sel === 'svg') return el.children.find(c => c.tagName === 'SVG') || null;
        return null;
      },
      querySelectorAll(sel) {
        if (sel.startsWith('.')) {
          const cls = sel.slice(1);
          return el.children.filter(c => (c.className || '').split(/\s+/).includes(cls));
        }
        return [];
      },
      getBoundingClientRect() {
        const s = el._cssSize;
        return { width: s, height: s, left: 0, top: 0, right: s, bottom: s };
      },
      get firstChild() { return el.children[0] || null; },
      get firstElementChild() { return el.children[0] || null; },
      getContext(kind) {
        if (kind === 'webgl' || kind === 'experimental-webgl') {
          if (opts.noWebGL) return null;
          stats.webglContexts++;
          webglCanvases.push(el);
          return {
            VERTEX_SHADER: 35633,
            FRAGMENT_SHADER: 35632,
            COMPILE_STATUS: 35713,
            LINK_STATUS: 35714,
            ARRAY_BUFFER: 34962,
            STATIC_DRAW: 35044,
            FLOAT: 5126,
            TRIANGLES: 4,
            COLOR_BUFFER_BIT: 16384,
            SCISSOR_TEST: 3089,
            createShader: () => ({}),
            shaderSource: () => {},
            compileShader: () => { if (opts.compileDelayMs) nowMs += opts.compileDelayMs; },
            getShaderParameter: () => true,
            getShaderInfoLog: () => '',
            createProgram: () => { stats.programsCreated++; return {}; },
            attachShader: () => {},
            linkProgram: () => {},
            getProgramParameter: () => true,
            getProgramInfoLog: () => '',
            useProgram: () => {},
            createBuffer: () => ({}),
            bindBuffer: () => {},
            bufferData: () => {},
            getAttribLocation: () => 0,
            enableVertexAttribArray: () => {},
            vertexAttribPointer: () => {},
            getUniformLocation: (_, n) => n,
            uniform1f: (loc, v) => { stats.lastUniforms[loc] = v; },
            uniform2f: () => {},
            enable: () => {},
            viewport: () => {},
            scissor: () => {},
            clearColor: () => {},
            clear: () => {},
            drawArrays: () => {
              stats.drawArraysCalls++;
              if (opts.frameDelayMs) nowMs += opts.frameDelayMs;
            },
            createTexture: () => { stats.texturesCreated++; return {}; },
            getExtension: (name) => {
              if (name === 'WEBGL_lose_context') {
                return {
                  loseContext() {
                    stats.loseContextCalls++;
                    setTimeout(() => {
                      stats.contextLostDispatched++;
                      let prevented = false;
                      const ev = {
                        preventDefault() { prevented = true; },
                        get defaultPrevented() { return prevented; },
                      };
                      for (const fn of (el._listeners['webglcontextlost'] || []).slice()) fn(ev);
                    }, 0);
                  },
                };
              }
              return null;
            },
            deleteShader: () => {},
            deleteProgram: () => {},
            deleteBuffer: () => {},
          };
        }
        if (kind === '2d') {
          stats.ctx2dContexts++;
          return {
            clearRect: () => {},
            drawImage: () => { stats.drawImageCalls++; },
          };
        }
        return null;
      },
    };
    el.classList = makeClassList(el);
    Object.defineProperty(el, 'id', { set(v) { el.attrs.id = v; }, get() { return el.attrs.id; } });
    Object.defineProperty(el, 'type', { set(v) { el.attrs.type = v; }, get() { return el.attrs.type; } });
    Object.defineProperty(el, 'innerHTML', {
      set(v) {
        el._innerHTML = String(v);
        el.children = [];
        if (el._innerHTML.includes('<svg')) {
          const svg = makeEl('svg');
          el.children.push(svg);
        }
      },
      get() { return el._innerHTML; }
    });
    allEls.push(el);
    return el;
  }

  const reducedMql = {
    media: '(prefers-reduced-motion: reduce)',
    matches: !!opts.reducedMotion,
    _listeners: [],
    addEventListener(ev, fn) {
      if (ev === 'change') this._listeners.push(fn);
      (stats.listeners['mql:' + ev] = stats.listeners['mql:' + ev] || []).push(fn);
    },
    removeEventListener(ev, fn) {
      if (ev === 'change') this._listeners = this._listeners.filter(f => f !== fn);
    },
  };
  const dprMqls = [];
  const ioInstances = [];
  const roInstances = [];

  global.window = global;
  global.devicePixelRatio = opts.dpr || 2;
  global.performance = { now: () => nowMs };
  global.addEventListener = (ev, fn) => {
    (stats.listeners['win:' + ev] = stats.listeners['win:' + ev] || []).push(fn);
  };
  global.removeEventListener = (ev, fn) => {
    stats.listeners['win:' + ev] = (stats.listeners['win:' + ev] || []).filter(f => f !== fn);
  };
  const schemeMql = {
    media: '(prefers-color-scheme: dark)',
    matches: !!opts.prefersDark,
    _listeners: [],
    addEventListener(ev, fn) { if (ev === 'change') this._listeners.push(fn); },
    removeEventListener(ev, fn) { if (ev === 'change') this._listeners = this._listeners.filter(f => f !== fn); },
  };
  const mutationObservers = [];
  global.matchMedia = query => {
    if (String(query).includes('prefers-reduced-motion')) return reducedMql;
    if (String(query).includes('prefers-color-scheme: dark')) return schemeMql;
    const m = {
      media: String(query),
      matches: true,
      _listeners: [],
      addEventListener(ev, fn) { if (ev === 'change') this._listeners.push(fn); },
      removeEventListener(ev, fn) { if (ev === 'change') this._listeners = this._listeners.filter(f => f !== fn); },
    };
    dprMqls.push(m);
    return m;
  };
  global.requestAnimationFrame = fn => {
    stats.rafScheduled++;
    const id = nextRafId++;
    stats.rafQueue.push({ id, fn });
    return id;
  };
  global.cancelAnimationFrame = id => {
    stats.rafQueue = stats.rafQueue.filter(x => x.id !== id);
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
  if (!opts.noResizeObserver) {
    global.ResizeObserver = class {
      constructor(cb) { this.cb = cb; this.observed = []; roInstances.push(this); }
      observe(target) {
        if (!this.observed.includes(target)) this.observed.push(target);
      }
      unobserve(target) { this.observed = this.observed.filter(t => t !== target); }
      disconnect() { this.observed = []; }
    };
  } else {
    delete global.ResizeObserver;
  }
  global.MutationObserver = class {
    constructor(cb) { this.cb = cb; this.targets = []; mutationObservers.push(this); }
    observe(target, init) { this.targets.push({ target, init }); }
    disconnect() { this.targets = []; }
  };
  const htmlEl = makeEl('html');
  htmlEl.className = opts.htmlClass || '';
  for (const [k, v] of Object.entries(opts.htmlAttrs || {})) htmlEl.setAttribute(k, v);
  global.document = {
    hidden: false,
    visibilityState: 'visible',
    documentElement: htmlEl,
    createElement: makeEl,
    addEventListener(ev, fn) { (stats.listeners['doc:' + ev] = stats.listeners['doc:' + ev] || []).push(fn); },
    querySelectorAll(sel) {
      const s = String(sel || '').trim();
      const m = /^\[([^=\]]+)(?:="([^"]*)")?\]$/.exec(s);
      if (m) {
        const attr = m[1];
        const val = m[2];
        return allEls.filter(e => {
          if (e.isConnected === false) return false;
          if (!Object.prototype.hasOwnProperty.call(e.attrs, attr)) return false;
          return val === undefined ? true : e.attrs[attr] === val;
        });
      }
      if (s.startsWith('.')) {
        const cls = s.slice(1);
        return allEls.filter(e => e.isConnected !== false && (e.className || '').split(/\s+/).includes(cls));
      }
      return [];
    },
  };

  function stepFrames(n, stepMs) {
    for (let i = 0; i < n; i++) {
      nowMs += (stepMs || 16.67);
      const batch = stats.rafQueue.splice(0, stats.rafQueue.length);
      for (const item of batch) item.fn(nowMs);
    }
  }

  function resizeEl(el, size) {
    el._cssSize = size;
    const canvas = el.querySelector('.argyle-orb-gl');
    if (canvas) canvas._cssSize = size;
    if (roInstances.length) {
      for (const ro of roInstances) {
        if (ro.observed.includes(el)) ro.cb([{ target: el }]);
      }
    } else {
      for (const fn of (stats.listeners['win:resize'] || []).slice()) fn();
    }
  }

  function setDpr(dpr) {
    global.devicePixelRatio = dpr;
    for (const m of dprMqls.slice()) {
      if (m._listeners.length) {
        m.matches = false;
        for (const fn of m._listeners.slice()) fn({ matches: false });
      }
    }
  }

  function setReducedMotion(on, silent) {
    reducedMql.matches = !!on;
    if (!silent) {
      for (const fn of reducedMql._listeners.slice()) fn({ matches: reducedMql.matches });
    }
  }

  // Changes <html> the way a page does, and tells the observers watching it.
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
    for (const mo of mutationObservers) {
      const mine = records.filter(r => mo.targets.some(t => t.target === htmlEl
        && (!t.init.attributeFilter || t.init.attributeFilter.includes(r.attributeName))));
      if (mine.length) mo.cb(mine, mo);
    }
  }

  function setPrefersDark(on) {
    schemeMql.matches = !!on;
    for (const fn of schemeMql._listeners.slice()) fn({ matches: schemeMql.matches });
  }

  function themeWatchers() {
    return {
      observers: mutationObservers.reduce((s, mo) => s + mo.targets.filter(t => t.target === htmlEl).length, 0),
      schemeListeners: schemeMql._listeners.length,
    };
  }

  function fireVisibility(hidden) {
    global.document.hidden = !!hidden;
    global.document.visibilityState = hidden ? 'hidden' : 'visible';
    for (const fn of (stats.listeners['doc:visibilitychange'] || []).slice()) fn();
  }

  function dispatchContextLost(idx) {
    const canvas = idx === undefined ? webglCanvases[webglCanvases.length - 1] : webglCanvases[idx];
    if (!canvas) return false;
    stats.contextLostDispatched++;
    let prevented = false;
    const ev = {
      preventDefault() { prevented = true; },
      get defaultPrevented() { return prevented; },
    };
    for (const fn of (canvas._listeners['webglcontextlost'] || []).slice()) fn(ev);
    return true;
  }

  function flushAsync(ms) {
    return new Promise(r => setTimeout(r, ms === undefined ? 15 : ms));
  }

  function fireIntersection(el, isIntersecting) {
    for (const io of ioInstances) {
      if (io.observed.includes(el)) io.cb([{ target: el, isIntersecting }]);
    }
  }

  function observedCount() {
    return {
      io: ioInstances.reduce((s, o) => s + o.observed.length, 0),
      ro: roInstances.reduce((s, o) => s + o.observed.length, 0),
    };
  }

  return {
    stats, makeEl, stepFrames, resizeEl, setDpr, setReducedMotion,
    fireIntersection, fireVisibility, dispatchContextLost, flushAsync, observedCount,
    webglCanvases, setHtml, setPrefersDark, themeWatchers,
    setNow: v => { nowMs = v; }, getNow: () => nowMs,
  };
}
"""


def scenario_the_orb_look_lives_in_one_stylesheet():
    """One stylesheet holds the glass orb look (still background + soft lavender
    halo, no old blue/indigo gradient or breathe keyframes); the wall keeps only
    its position."""
    css = read('static/argyle_orb.css')
    check(css, 'static/argyle_orb.css is missing')
    still_path = os.path.join(ROOT, 'static', 'argyle_orb_still.png')
    check(os.path.exists(still_path), 'static/argyle_orb_still.png is missing')
    still_size = os.path.getsize(still_path)
    check(0 < still_size < 40 * 1024, f'static/argyle_orb_still.png size {still_size} must be >0 and <40KB')

    look = rule(css, '.argyle-orb')
    check('argyle_orb_still.png' in look, 'the orb background does not use argyle_orb_still.png')
    check('radial-gradient' not in look and '#2563eb' not in css, 'the old blue/indigo gradient is still in argyle_orb.css')
    check('rgb(79 70 229' not in css and 'rgb(99 102 241' not in css, 'the old indigo shadow is still in argyle_orb.css')
    check('box-shadow' in look, 'the orb lost its soft lavender halo shadow')
    check('var(--argyle-orb-size, 3.25rem)' in look, 'the orb size is not a variable with the wall default')
    check('border-radius' in look and '999px' in look, 'the orb is not round')
    check('@keyframes argyle-orb-breathe' not in css, 'the old breathe keyframes are still in argyle_orb.css')
    check('prefers-reduced-motion' in css, 'the stylesheet lost its reduced-motion rule')
    check('.argyle-orb-gl' in css, 'the stylesheet has no rule for .argyle-orb-gl canvas')
    check('0.6' in css and '0.25' in css, 'the glyph idle (0.6) and active (0.25) opacity rules are missing')
    hidden = rule(css, '.argyle-orb-hidden')
    check('opacity: 0' in hidden or 'opacity:0' in hidden, 'the hidden state does not fade')
    check('visibility: hidden' in hidden or 'visibility:hidden' in hidden, 'the hidden state stays tappable')
    check('var(--argyle-orb-base-transform, translate(0))' in hidden and 'scale(0.72)' in hidden,
          'the hidden state does not compose the base transform with the shrink')

    theme = read('templates/ha_theme.html')
    orb = rule(theme, '#panel-chat-orb')
    check(orb, 'the wall lost its orb rule')
    check('radial-gradient' not in orb and 'box-shadow' not in orb and 'border-radius' not in orb,
          'the wall still paints its own orb')
    check('left: 50%' in orb and 'translateX(-50%)' in orb, 'the wall lost its centring')
    check('--argyle-orb-base-transform: translateX(-50%)' in orb,
          'the wall does not hand its centring to the shared hidden state')
    check('argyle-orb-breathe' not in theme, 'the wall still owns a breathe animation')
    check("'static/argyle_orb.css'|ver" in read('templates/nav.html'),
          'the wall does not load the shared look')


def scenario_the_factory_builds_the_button():
    """One script builds the button and attaches the glass canvas, so the wall
    and the phone cannot drift on the glyph, aria label, or renderer."""
    js = read('static/argyle_orb.js')
    check(js, 'static/argyle_orb.js is missing')
    check('window.ArgyleOrb' in js, 'the factory is not exported on window')
    check('glyph' in js and 'create' in js and 'attach' in js and 'setState' in js,
          'the module lacks glyph(), create(), attach(), or setState()')
    check(GLYPH in js, 'the glyph path is not the wall glyph')
    check("'button'" in js or '"button"' in js, 'the factory does not set type=button')
    check('aria-label' in js or 'ariaLabel' in js, 'the factory does not label the button')
    check('argyle-orb' in js, 'the factory does not stamp the shared class')

    cc = read('templates/components/control_center.html')
    check('ArgyleOrb.create(' in cc, 'the wall does not build its orb through the factory')
    check("id: 'panel-chat-orb'" in cc, 'the wall orb lost its id')
    check("orb.innerHTML = '<svg" not in cc, 'the wall still hand-draws the glyph')
    check("'static/argyle_orb.js'|ver" in cc or "'static/argyle_orb.js'|ver" in read('templates/nav.html'),
          'the wall does not load the factory')


def scenario_the_factory_runs_in_node():
    """The factory is plain script with no DOM at load time, so a minimal
    document stub is enough to prove create() returns the right element."""
    js = read('static/argyle_orb.js')
    check(js, 'static/argyle_orb.js is missing')
    stub = """
const els = [];
global.window = global;
global.document = { createElement(tag) {
  const e = { tagName: tag.toUpperCase(), attrs: {}, classList: { add(c) { e.className = ((e.className || '') + ' ' + c).trim(); } },
    setAttribute(k, v) { e.attrs[k] = String(v); }, getAttribute(k) { return e.attrs[k]; } };
  Object.defineProperty(e, 'id', { set(v) { e.attrs.id = v; }, get() { return e.attrs.id; } });
  Object.defineProperty(e, 'type', { set(v) { e.attrs.type = v; }, get() { return e.attrs.type; } });
  els.push(e); return e; } };
"""
    tail = """
const b = window.ArgyleOrb.create({ id: 'tab-argyle', label: 'Ask Argyle' });
console.log(JSON.stringify({ tag: b.tagName, id: b.id || b.attrs.id, type: b.type || b.attrs.type,
  cls: b.className, label: b.attrs['aria-label'] || b.ariaLabel, html: b.innerHTML || '',
  glyph: window.ArgyleOrb.glyph() }));
"""
    got = run_node_script(stub + js + tail)
    if got is None:
        print('  skip  node is not installed')
        return
    check(got['tag'] == 'BUTTON', 'create() did not return a button')
    check(got['id'] == 'tab-argyle', 'create() ignored the id')
    check(got['type'] == 'button', 'create() did not set type=button')
    check('argyle-orb' in (got['cls'] or '').split(), 'create() did not stamp .argyle-orb')
    check(got['label'] == 'Ask Argyle', 'create() ignored the label')
    check(GLYPH in got['html'], 'create() did not draw the glyph')
    check('<svg' in got['glyph'] and GLYPH in got['glyph'], 'glyph() is not the SVG markup')


def scenario_attach_is_idempotent_and_adds_one_canvas():
    """attach(el) inserts one <canvas class="argyle-orb-gl" aria-hidden="true">
    behind the glyph and calling it repeatedly does not add a second canvas."""
    js = read('static/argyle_orb.js')
    head = 'const h = makeHarness({ defaultSize: 76 });\n'
    tail = """
const el = window.ArgyleOrb.create({ id: 'hero', label: 'Ask Argyle' });
window.ArgyleOrb.attach(el);
window.ArgyleOrb.attach(el);
const canvases = el.querySelectorAll('.argyle-orb-gl');
const firstTag = el.children[0] ? el.children[0].tagName : null;
const secondTag = el.children[1] ? el.children[1].tagName : null;
console.log(JSON.stringify({
  count: canvases.length,
  ariaHidden: canvases[0] ? canvases[0].getAttribute('aria-hidden') : null,
  firstTag,
  secondTag,
}));
"""
    got = run_node_script(NODE_DOM_HARNESS + '\n' + head + js + '\n' + tail)
    if got is None:
        print('  skip  node is not installed')
        return
    check(got['count'] == 1, f'expected 1 .argyle-orb-gl canvas after repeated attach(), got {got["count"]}')
    check(got['ariaHidden'] == 'true', f'canvas missing aria-hidden="true", got {got["ariaHidden"]!r}')
    check(got['firstTag'] == 'CANVAS' and got['secondTag'] == 'SVG',
          f'canvas must sit behind glyph (CANVAS before SVG), got {got["firstTag"]} then {got["secondTag"]}')


def scenario_set_state_accepts_four_states_and_clamps_level():
    """setState accepts idle|listening|thinking|speaking, defaults unknown states
    to idle, and clamps level into [0, 1]."""
    js = read('static/argyle_orb.js')
    head = 'const h = makeHarness({ defaultSize: 76 });\n'
    tail = """
const el = window.ArgyleOrb.create({ id: 'hero', label: 'Ask Argyle' });
const out = {};
for (const st of ['idle', 'listening', 'thinking', 'speaking']) {
  window.ArgyleOrb.setState(el, st);
  out[st] = { attr: el.dataset.orbState, state: window.ArgyleOrb.getState(el) };
}
window.ArgyleOrb.setState(el, 'bogus');
out.unknown = { attr: el.dataset.orbState, state: window.ArgyleOrb.getState(el) };
window.ArgyleOrb.setState(el, 'listening', 2.5);
out.hi = window.ArgyleOrb.getState(el);
window.ArgyleOrb.setState(el, 'speaking', -0.4);
out.lo = window.ArgyleOrb.getState(el);
window.ArgyleOrb.setState(el, 'listening', 0.42);
out.mid = window.ArgyleOrb.getState(el);
window.ArgyleOrb.setState(el, 'listening');
out.omitted = window.ArgyleOrb.getState(el);
console.log(JSON.stringify(out));
"""
    got = run_node_script(NODE_DOM_HARNESS + '\n' + head + js + '\n' + tail)
    if got is None:
        print('  skip  node is not installed')
        return
    for st in ('idle', 'listening', 'thinking', 'speaking'):
        check(got[st]['attr'] == st and got[st]['state']['state'] == st, f'state {st} failed: {got[st]}')
    check(got['unknown']['attr'] == 'idle' and got['unknown']['state']['state'] == 'idle',
          f'unknown state did not fall back to idle: {got["unknown"]}')
    check(got['hi']['level'] == 1, f'level 2.5 did not clamp to 1: {got["hi"]}')
    check(got['lo']['level'] == 0, f'level -0.4 did not clamp to 0: {got["lo"]}')
    check(abs(got['mid']['level'] - 0.42) < 1e-6, f'level 0.42 not preserved: {got["mid"]}')
    check(got['omitted']['level'] is None, f'omitted level should be null (auto voiceLevel), got {got["omitted"]}')


def scenario_reduced_motion_and_no_webgl_take_still_path():
    """prefers-reduced-motion: reduce and missing WebGL both stay on the still
    path with zero WebGL contexts, zero draws, and no running rAF loop."""
    js = read('static/argyle_orb.js')
    for mode, opts in (('reduced_motion', '{ reducedMotion: true, defaultSize: 76 }'),
                       ('no_webgl', '{ noWebGL: true, defaultSize: 76 }')):
        head = f'const h = makeHarness({opts});\n'
        tail = """
const el = window.ArgyleOrb.create({ id: 'hero', label: 'Ask Argyle' });
window.ArgyleOrb.setState(el, 'listening', 0.7);
h.stepFrames(5, 16.67);
console.log(JSON.stringify({
  webglContexts: h.stats.webglContexts,
  drawArraysCalls: h.stats.drawArraysCalls,
  rafQueueLen: h.stats.rafQueue.length,
  liveClass: el.classList.contains('argyle-orb-live'),
  attr: el.dataset.orbState,
}));
"""
        got = run_node_script(NODE_DOM_HARNESS + '\n' + head + js + '\n' + tail)
        if got is None:
            print('  skip  node is not installed')
            return
        check(got['webglContexts'] == 0, f'{mode}: expected 0 webgl contexts, got {got["webglContexts"]}')
        check(got['drawArraysCalls'] == 0, f'{mode}: expected 0 draw calls, got {got["drawArraysCalls"]}')
        check(got['rafQueueLen'] == 0, f'{mode}: rAF loop still scheduled on still path')
        check(not got['liveClass'], f'{mode}: .argyle-orb-live should not be set on still path')
        check(got['attr'] == 'listening', f'{mode}: data-orb-state should still track active state for glyph opacity')


def scenario_one_shared_context_across_multiple_orbs():
    """However many orbs attach, only ONE WebGL1 context and ONE program exist,
    zero textures are created, and each drawn orb issues 1 drawArrays call."""
    js = read('static/argyle_orb.js')
    head = 'const h = makeHarness({ defaultSize: 76 });\n'
    tail = """
const orbs = [0, 1, 2, 3].map(i => window.ArgyleOrb.create({ id: 'orb-' + i, label: 'Orb ' + i }));
h.stepFrames(1, 40);
console.log(JSON.stringify({
  webglContexts: h.stats.webglContexts,
  programsCreated: h.stats.programsCreated,
  texturesCreated: h.stats.texturesCreated,
  drawArraysCalls: h.stats.drawArraysCalls,
  drawImageCalls: h.stats.drawImageCalls,
  allLive: orbs.every(o => o.classList.contains('argyle-orb-live')),
}));
"""
    got = run_node_script(NODE_DOM_HARNESS + '\n' + head + js + '\n' + tail)
    if got is None:
        print('  skip  node is not installed')
        return
    check(got['webglContexts'] == 1, f'expected 1 shared WebGL context for 4 orbs, got {got["webglContexts"]}')
    check(got['programsCreated'] == 1, f'expected 1 shader program, got {got["programsCreated"]}')
    check(got['texturesCreated'] == 0, f'expected 0 textures, got {got["texturesCreated"]}')
    check(got['drawArraysCalls'] == 4, f'expected 4 drawArrays calls (1 per orb), got {got["drawArraysCalls"]}')
    check(got['drawImageCalls'] == 4, f'expected 4 drawImage copies (1 per orb), got {got["drawImageCalls"]}')
    check(got['allLive'], 'not all 4 orbs entered live state')


def scenario_idle_small_orb_draws_once_and_loop_stops():
    """An idle orb under 56 CSS px (e.g. 44 px tab bar orb) draws one frame and
    holds, stopping the rAF loop until its state becomes active."""
    js = read('static/argyle_orb.js')
    head = 'const h = makeHarness({ defaultSize: 44 });\n'
    tail = """
const tabOrb = window.ArgyleOrb.create({ id: 'tab-argyle', label: 'Ask Argyle' });
h.stepFrames(1, 16.67);
const afterFirst = {
  draws: h.stats.drawArraysCalls,
  rafQueueLen: h.stats.rafQueue.length,
  live: tabOrb.classList.contains('argyle-orb-live'),
};
h.stepFrames(5, 34);
const afterWait = {
  draws: h.stats.drawArraysCalls,
  rafQueueLen: h.stats.rafQueue.length,
};
// Activating wakes the loop again
window.ArgyleOrb.setState(tabOrb, 'listening', 0.5);
h.stepFrames(2, 16.67);
const afterActive = {
  draws: h.stats.drawArraysCalls,
  rafQueueLen: h.stats.rafQueue.length,
};
console.log(JSON.stringify({ afterFirst, afterWait, afterActive }));
"""
    got = run_node_script(NODE_DOM_HARNESS + '\n' + head + js + '\n' + tail)
    if got is None:
        print('  skip  node is not installed')
        return
    check(got['afterFirst']['draws'] == 1, f'small idle orb should draw once, got {got["afterFirst"]["draws"]}')
    check(got['afterFirst']['live'], 'small idle orb did not mark itself live after drawing')
    check(got['afterFirst']['rafQueueLen'] == 0, 'rAF loop did not stop after drawing small idle orb')
    check(got['afterWait']['draws'] == 1, f'small idle orb kept drawing: {got["afterWait"]["draws"]}')
    check(got['afterActive']['draws'] > 1 and got['afterActive']['rafQueueLen'] > 0,
          f'activating small orb did not resume rAF loop: {got["afterActive"]}')


def scenario_small_idle_orb_wakes_on_resize_and_dpr_change():
    """A 52 px idle orb draws once and stops; resizing to 76 px wakes it,
    updates its backing canvas and resumes idle ~30 fps drift; resizing back
    under 56 px draws one frame and stops again; DPR changes also wake it."""
    js = read('static/argyle_orb.js')
    head = 'const h = makeHarness({ defaultSize: 52, dpr: 2 });\n'
    tail = """
const orb = window.ArgyleOrb.create({ id: 'hero', label: 'Ask Argyle' });
const canvas = orb.querySelector('.argyle-orb-gl');
h.stepFrames(1, 16.67);
const at52 = {
  draws: h.stats.drawArraysCalls,
  w: canvas.width,
  h: canvas.height,
  loop: window.ArgyleOrb._stats().loopRunning,
};
// Unchanged resize notification and waiting draw zero extra frames
h.resizeEl(orb, 52);
h.stepFrames(5, 34);
const still52 = {
  draws: h.stats.drawArraysCalls,
  loop: window.ArgyleOrb._stats().loopRunning,
};
// Grow to 76 px after stop -> backing size updates and resumes 30 fps idle drift
h.resizeEl(orb, 76);
h.stepFrames(1, 16.67);
const grewFirst = {
  draws: h.stats.drawArraysCalls,
  w: canvas.width,
  h: canvas.height,
  loop: window.ArgyleOrb._stats().loopRunning,
};
const drawsBeforeDrift = h.stats.drawArraysCalls;
h.stepFrames(60, 1000 / 60);
const driftDraws = h.stats.drawArraysCalls - drawsBeforeDrift;
const driftLoop = window.ArgyleOrb._stats().loopRunning;
// Shrink back to 52 px -> draws one frame at new size, then stops
h.resizeEl(orb, 52);
const drawsBeforeShrink = h.stats.drawArraysCalls;
h.stepFrames(1, 16.67);
const shrunkFirst = {
  addedDraws: h.stats.drawArraysCalls - drawsBeforeShrink,
  w: canvas.width,
  h: canvas.height,
  loop: window.ArgyleOrb._stats().loopRunning,
};
h.stepFrames(10, 34);
const shrunkWaitAdded = h.stats.drawArraysCalls - drawsBeforeShrink;
// DPR change while held (2 -> 1 -> 2) wakes once per change and re-arms
const drawsBeforeDpr1 = h.stats.drawArraysCalls;
h.setDpr(1);
h.stepFrames(1, 16.67);
const afterDpr1 = {
  addedDraws: h.stats.drawArraysCalls - drawsBeforeDpr1,
  w: canvas.width,
  h: canvas.height,
  loop: window.ArgyleOrb._stats().loopRunning,
};
const drawsBeforeDpr2 = h.stats.drawArraysCalls;
h.setDpr(2);
h.stepFrames(1, 16.67);
const afterDpr2 = {
  addedDraws: h.stats.drawArraysCalls - drawsBeforeDpr2,
  w: canvas.width,
  h: canvas.height,
  loop: window.ArgyleOrb._stats().loopRunning,
};
console.log(JSON.stringify({
  at52, still52, grewFirst, driftDraws, driftLoop,
  shrunkFirst, shrunkWaitAdded, afterDpr1, afterDpr2,
}));
"""
    got = run_node_script(NODE_DOM_HARNESS + '\n' + head + js + '\n' + tail)
    if got is None:
        print('  skip  node is not installed')
        return
    check(got['at52']['draws'] == 1 and not got['at52']['loop'] and got['at52']['w'] == 104,
          f'52 px orb did not draw once at 104px and stop: {got["at52"]}')
    check(got['still52']['draws'] == 1 and not got['still52']['loop'],
          f'unchanged 52 px orb drew extra frames: {got["still52"]}')
    check(got['grewFirst']['draws'] == 2 and got['grewFirst']['w'] == 152 and got['grewFirst']['loop'],
          f'resizing to 76 px did not wake and update backing size: {got["grewFirst"]}')
    check(27 <= got['driftDraws'] <= 33 and got['driftLoop'],
          f'76 px idle drift expected ~30 draws/s, got {got["driftDraws"]} (loop={got["driftLoop"]})')
    check(got['shrunkFirst']['addedDraws'] == 1 and got['shrunkFirst']['w'] == 104 and not got['shrunkFirst']['loop'],
          f'resizing back to 52 px should draw 1 frame at 104px and stop: {got["shrunkFirst"]}')
    check(got['shrunkWaitAdded'] == 1,
          f'shrunk 52 px orb kept drawing: added {got["shrunkWaitAdded"]} frames')
    check(got['afterDpr1']['addedDraws'] == 1 and got['afterDpr1']['w'] == 52 and not got['afterDpr1']['loop'],
          f'DPR 2->1 did not redraw once at 52px and stop: {got["afterDpr1"]}')
    check(got['afterDpr2']['addedDraws'] == 1 and got['afterDpr2']['w'] == 104 and not got['afterDpr2']['loop'],
          f'DPR 1->2 (re-armed) did not redraw once at 104px and stop: {got["afterDpr2"]}')

    # Fallback without ResizeObserver uses window resize
    head_fb = 'const h = makeHarness({ defaultSize: 52, dpr: 2, noResizeObserver: true });\n'
    tail_fb = """
const orb = window.ArgyleOrb.create({ id: 'hero', label: 'Ask Argyle' });
const canvas = orb.querySelector('.argyle-orb-gl');
h.stepFrames(1, 16.67);
const stopped = !window.ArgyleOrb._stats().loopRunning;
h.resizeEl(orb, 76);
h.stepFrames(1, 16.67);
console.log(JSON.stringify({
  stopped,
  w: canvas.width,
  loop: window.ArgyleOrb._stats().loopRunning,
}));
"""
    got_fb = run_node_script(NODE_DOM_HARNESS + '\n' + head_fb + js + '\n' + tail_fb)
    check(got_fb['stopped'] and got_fb['w'] == 152 and got_fb['loop'],
          f'window resize fallback did not wake held orb: {got_fb}')


def scenario_pruning_and_detach_leave_zero_leaks_across_modes():
    """Attaching and disconnecting 100 orbs in reduced-motion, no-WebGL and
    live-after-loop-stopped modes returns entries and observed targets to 0."""
    js = read('static/argyle_orb.js')

    # 1. Reduced-motion mode
    tail_rm = """
for (let i = 0; i < 100; i++) {
  const el = window.ArgyleOrb.create({ id: 'rm-' + i, label: 'Orb' });
  el.isConnected = false;
}
console.log(JSON.stringify({ stats: window.ArgyleOrb._stats(), obs: h.observedCount() }));
"""
    got_rm = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ reducedMotion: true, defaultSize: 44 });\n' + js + '\n' + tail_rm
    )
    if got_rm is None:
        print('  skip  node is not installed')
        return
    check(got_rm['stats']['attachedOrbs'] == 0 and got_rm['stats']['observedTargets'] == 0
          and got_rm['obs']['io'] == 0 and got_rm['obs']['ro'] == 0,
          f'reduced-motion leaked entries/observers: {got_rm}')

    # 2. No-WebGL mode (initial fallback drops existing entries, later attaches store nothing)
    tail_nw = """
const first = window.ArgyleOrb.create({ id: 'nw-init', label: 'Orb' });
h.stepFrames(1, 16.67);
first.isConnected = false;
for (let i = 0; i < 100; i++) {
  const el = window.ArgyleOrb.create({ id: 'nw-' + i, label: 'Orb' });
  el.isConnected = false;
}
console.log(JSON.stringify({ stats: window.ArgyleOrb._stats(), obs: h.observedCount() }));
"""
    got_nw = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ noWebGL: true, defaultSize: 44 });\n' + js + '\n' + tail_nw
    )
    check(got_nw['stats']['attachedOrbs'] == 0 and got_nw['stats']['observedTargets'] == 0
          and got_nw['obs']['io'] == 0 and got_nw['obs']['ro'] == 0,
          f'no-WebGL mode leaked entries/observers: {got_nw}')

    # 3. Live-after-loop-stopped mode: 50 pruned on attach/IO, 50 via explicit detach()
    tail_live = """
const seed = window.ArgyleOrb.create({ id: 'seed', label: 'Seed' });
h.stepFrames(1, 16.67);
const stoppedBefore = !window.ArgyleOrb._stats().loopRunning;
seed.isConnected = false;
let last = null;
for (let i = 0; i < 50; i++) {
  const el = window.ArgyleOrb.create({ id: 'live-a-' + i, label: 'Orb' });
  el.isConnected = false;
  last = el;
}
// Disconnect notification via IntersectionObserver prunes the last one without rAF
h.fireIntersection(last, false);
const midStats = window.ArgyleOrb._stats();
const midObs = h.observedCount();
for (let i = 0; i < 50; i++) {
  const el = window.ArgyleOrb.create({ id: 'live-b-' + i, label: 'Orb' });
  window.ArgyleOrb.detach(el);
  el.isConnected = false;
}
// Also verify dynamic switch into reduced-motion drops live entries & observers
const dyn = window.ArgyleOrb.create({ id: 'dyn', label: 'Dyn' });
h.stepFrames(1, 16.67);
h.setReducedMotion(true);
console.log(JSON.stringify({
  stoppedBefore,
  midStats,
  midObs,
  afterDetach: window.ArgyleOrb._stats(),
  obs: h.observedCount(),
  dynLive: dyn.classList.contains('argyle-orb-live'),
}));
"""
    got_live = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ defaultSize: 44 });\n' + js + '\n' + tail_live
    )
    check(got_live['stoppedBefore'], 'seed 44 px orb did not stop loop before churn test')
    check(got_live['midStats']['attachedOrbs'] == 0 and got_live['midStats']['observedTargets'] == 0
          and got_live['midObs']['io'] == 0 and got_live['midObs']['ro'] == 0,
          f'live-after-loop-stopped leaked after 50 attach+IO prunes: {got_live["midStats"]} {got_live["midObs"]}')
    check(got_live['afterDetach']['attachedOrbs'] == 0 and got_live['afterDetach']['observedTargets'] == 0
          and got_live['obs']['io'] == 0 and got_live['obs']['ro'] == 0 and not got_live['dynLive'],
          f'live detach / dynamic reduced-motion leaked: {got_live}')


def scenario_active_rendering_capped_at_60_fps_with_real_time_easing():
    """Active/easing orbs cap draws at ~60 fps on 120 Hz displays while
    preserving 60 draws/s at 60 Hz and matching real-time easing speed."""
    js = read('static/argyle_orb.js')
    def run_rate(callbacks, step_ms):
        head = 'const h = makeHarness({ defaultSize: 76 });\n'
        tail = f"""
const el = window.ArgyleOrb.create({{ id: 'hero', label: 'Ask Argyle' }});
window.ArgyleOrb.setState(el, 'listening', 0.6);
h.stepFrames({callbacks}, {step_ms});
console.log(JSON.stringify({{
  draws: h.stats.drawArraysCalls,
  uTime: h.stats.lastUniforms.uTime,
  uRipple: h.stats.lastUniforms.uRipple,
  loop: window.ArgyleOrb._stats().loopRunning,
}}));
"""
        return run_node_script(NODE_DOM_HARNESS + '\n' + head + js + '\n' + tail)

    got_120 = run_rate(120, '1000 / 120')
    if got_120 is None:
        print('  skip  node is not installed')
        return
    got_60 = run_rate(60, '1000 / 60')
    check(57 <= got_120['draws'] <= 62, f'120 Hz active expected ~60 draws/s, got {got_120["draws"]}')
    check(57 <= got_60['draws'] <= 62, f'60 Hz active expected ~60 draws/s, got {got_60["draws"]}')
    check(abs(got_120['uTime'] - got_60['uTime']) < 0.05,
          f'120 Hz vs 60 Hz uTime drifted: {got_120["uTime"]} vs {got_60["uTime"]}')
    check(abs(got_120['uRipple'] - got_60['uRipple']) < 0.02,
          f'120 Hz vs 60 Hz easing drifted: {got_120["uRipple"]} vs {got_60["uRipple"]}')

    # Small orb easing back to idle at 120 Hz stays capped <= 60 fps and still stops
    tail_ease = """
const el = window.ArgyleOrb.create({ id: 'tab-argyle', label: 'Ask Argyle' });
window.ArgyleOrb.setState(el, 'thinking');
h.stepFrames(12, 1000 / 120);
window.ArgyleOrb.setState(el, 'idle');
const before = h.stats.drawArraysCalls;
h.stepFrames(120, 1000 / 120);
const drawsIn1s = h.stats.drawArraysCalls - before;
h.stepFrames(240, 1000 / 120);
console.log(JSON.stringify({ drawsIn1s, loop: window.ArgyleOrb._stats().loopRunning }));
"""
    got_ease = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ defaultSize: 44 });\n' + js + '\n' + tail_ease
    )
    check(got_ease['drawsIn1s'] <= 62 and not got_ease['loop'],
          f'small orb easing at 120 Hz expected <=62 draws/s and stop, got {got_ease}')


def scenario_runtime_budget_fallback_takes_still_path():
    """Compile over 50 ms or median of first 30 drawn frames over 4 ms CPU-side
    both fall back to the still and stop the loop."""
    js = read('static/argyle_orb.js')
    head_compile = 'const h = makeHarness({ defaultSize: 76, compileDelayMs: 60 });\n'
    tail_compile = """
const el = window.ArgyleOrb.create({ id: 'hero', label: 'Ask Argyle' });
h.stepFrames(3, 16.67);
console.log(JSON.stringify({
  draws: h.stats.drawArraysCalls,
  rafQueueLen: h.stats.rafQueue.length,
  live: el.classList.contains('argyle-orb-live'),
}));
"""
    got_c = run_node_script(NODE_DOM_HARNESS + '\n' + head_compile + js + '\n' + tail_compile)
    if got_c is None:
        print('  skip  node is not installed')
        return
    check(got_c['draws'] == 0 and got_c['rafQueueLen'] == 0 and not got_c['live'],
          f'compile > 50 ms did not fall back to still: {got_c}')

    head_frame = 'const h = makeHarness({ defaultSize: 76, frameDelayMs: 5 });\n'
    tail_frame = """
const el = window.ArgyleOrb.create({ id: 'hero', label: 'Ask Argyle' });
window.ArgyleOrb.setState(el, 'thinking');
h.stepFrames(35, 16.67);
console.log(JSON.stringify({
  draws: h.stats.drawArraysCalls,
  rafQueueLen: h.stats.rafQueue.length,
  live: el.classList.contains('argyle-orb-live'),
}));
"""
    got_f = run_node_script(NODE_DOM_HARNESS + '\n' + head_frame + js + '\n' + tail_frame)
    check(got_f['draws'] == 30 and got_f['rafQueueLen'] == 0 and not got_f['live'],
          f'median > 4 ms over first 30 frames did not fall back to still: {got_f}')


def scenario_intentional_disposal_vs_spontaneous_context_loss():
    """Intentional WebGL disposal on reduced-motion teardown must not trigger
    permanent context-lost fallback even when WEBGL_lose_context.loseContext()
    dispatches webglcontextlost asynchronously; spontaneous context loss still
    enters permanent fallbackReason='context-lost'."""
    js = read('static/argyle_orb.js')

    # 1. live -> reduce (async webglcontextlost flushed) -> live recovers cleanly
    tail_recover = """
(async () => {
  const orb = window.ArgyleOrb.create({ id: 'hero', label: 'Ask Argyle' });
  h.stepFrames(2, 40);
  const before = {
    draws: h.stats.drawArraysCalls,
    contexts: h.stats.webglContexts,
    stats: window.ArgyleOrb._stats(),
    live: orb.classList.contains('argyle-orb-live'),
  };
  h.setReducedMotion(true);
  await h.flushAsync();
  const whileReduced = {
    loseCalls: h.stats.loseContextCalls,
    lostEvents: h.stats.contextLostDispatched,
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
    live: orb.classList.contains('argyle-orb-live'),
  };
  h.setReducedMotion(false);
  const drawsBeforeResume = h.stats.drawArraysCalls;
  h.stepFrames(3, 40);
  const afterResume = {
    addedDraws: h.stats.drawArraysCalls - drawsBeforeResume,
    webglContexts: h.stats.webglContexts,
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
    live: orb.classList.contains('argyle-orb-live'),
  };
  // Quick toggle: reduce -> live before async loseContext event lands
  h.setReducedMotion(true);
  h.setReducedMotion(false);
  h.stepFrames(1, 40);
  await h.flushAsync();
  const drawsBeforeLate = h.stats.drawArraysCalls;
  h.stepFrames(2, 40);
  const afterRace = {
    addedDraws: h.stats.drawArraysCalls - drawsBeforeLate,
    stats: window.ArgyleOrb._stats(),
    live: orb.classList.contains('argyle-orb-live'),
  };
  console.log(JSON.stringify({ before, whileReduced, afterResume, afterRace }));
})();
"""
    got = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ defaultSize: 76 });\n' + js + '\n' + tail_recover
    )
    if got is None:
        print('  skip  node is not installed')
        return
    check(got['before']['draws'] >= 2 and got['before']['live'] and got['before']['stats']['fallbackReason'] is None,
          f'initial live render failed: {got["before"]}')
    check(got['whileReduced']['loseCalls'] == 1 and got['whileReduced']['lostEvents'] == 1,
          f'expected loseContext() to run and dispatch async webglcontextlost: {got["whileReduced"]}')
    check(got['whileReduced']['stats']['fallbackReason'] is None,
          f'intentional teardown tripped fallbackReason: {got["whileReduced"]["stats"]}')
    check(got['whileReduced']['stats']['attachedOrbs'] == 0
          and got['whileReduced']['stats']['observedTargets'] == 0
          and got['whileReduced']['obs']['io'] == 0 and got['whileReduced']['obs']['ro'] == 0
          and not got['whileReduced']['live'],
          f'reduced motion did not clear entries/observers/live: {got["whileReduced"]}')
    check(got['afterResume']['addedDraws'] >= 2 and got['afterResume']['live']
          and got['afterResume']['stats']['fallbackReason'] is None
          and got['afterResume']['webglContexts'] == 2
          and got['afterResume']['stats']['contexts'] == 1
          and got['afterResume']['stats']['loopRunning'],
          f'live -> reduce -> live did not recover with fresh shared context: {got["afterResume"]}')
    check(got['afterRace']['addedDraws'] >= 2 and got['afterRace']['live']
          and got['afterRace']['stats']['fallbackReason'] is None,
          f'late webglcontextlost from retired canvas broke new live context: {got["afterRace"]}')

    # 2. Spontaneous context loss on active shared canvas stays permanent still fallback
    tail_spontaneous = """
(async () => {
  const orb = window.ArgyleOrb.create({ id: 'hero', label: 'Ask Argyle' });
  h.stepFrames(2, 40);
  const drawsBefore = h.stats.drawArraysCalls;
  h.dispatchContextLost();
  const afterLoss = {
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
    live: orb.classList.contains('argyle-orb-live'),
  };
  // Toggling reduced motion or re-attaching cannot undo unexpected context loss
  h.setReducedMotion(true);
  h.setReducedMotion(false);
  window.ArgyleOrb.attach(orb);
  window.ArgyleOrb.setState(orb, 'listening', 0.5);
  h.stepFrames(3, 40);
  const afterRetry = {
    addedDraws: h.stats.drawArraysCalls - drawsBefore,
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
    live: orb.classList.contains('argyle-orb-live'),
  };
  console.log(JSON.stringify({ afterLoss, afterRetry }));
})();
"""
    got_sp = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ defaultSize: 76 });\n' + js + '\n' + tail_spontaneous
    )
    check(got_sp['afterLoss']['stats']['fallbackReason'] == 'context-lost'
          and got_sp['afterLoss']['stats']['attachedOrbs'] == 0
          and got_sp['afterLoss']['stats']['observedTargets'] == 0
          and got_sp['afterLoss']['obs']['io'] == 0 and got_sp['afterLoss']['obs']['ro'] == 0
          and not got_sp['afterLoss']['live'],
          f'spontaneous context loss did not enter permanent fallback: {got_sp["afterLoss"]}')
    check(got_sp['afterRetry']['addedDraws'] == 0
          and got_sp['afterRetry']['stats']['fallbackReason'] == 'context-lost'
          and not got_sp['afterRetry']['live']
          and got_sp['afterRetry']['stats']['attachedOrbs'] == 0,
          f'spontaneous context loss did not stay permanent: {got_sp["afterRetry"]}')


def scenario_reduced_motion_recovery_restores_mounted_orbs():
    """Leaving reduced motion rediscovers connected marked orbs and restores
    their state/level in both live->reduce->live and initially-reduced->live
    flows, while still mode retains zero entries and zero observed targets."""
    js = read('static/argyle_orb.js')

    # 1. live -> reduce -> live with hero (active + level), small idle, detached, disconnected
    tail_lrl = """
(async () => {
  const hero = window.ArgyleOrb.create({ id: 'hero', label: 'Hero' });
  hero._cssSize = 76;
  const small = window.ArgyleOrb.create({ id: 'tab-argyle', label: 'Tab' });
  small._cssSize = 44;
  const detached = window.ArgyleOrb.create({ id: 'gone-detach', label: 'Detached' });
  detached._cssSize = 76;
  const disc = window.ArgyleOrb.create({ id: 'gone-disc', label: 'Disconnected' });
  disc._cssSize = 76;
  window.ArgyleOrb.detach(detached);
  disc.isConnected = false;
  window.ArgyleOrb.setState(hero, 'listening', 0.65);
  h.stepFrames(2, 40);
  const liveBefore = {
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
    heroState: window.ArgyleOrb.getState(hero),
  };

  h.setReducedMotion(true);
  await h.flushAsync();
  // Mutate state while reduced; must remain zero entries / zero observers
  window.ArgyleOrb.setState(hero, 'speaking', 0.4);
  const reduced = {
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
    heroLive: hero.classList.contains('argyle-orb-live'),
    smallLive: small.classList.contains('argyle-orb-live'),
    heroState: window.ArgyleOrb.getState(hero),
  };

  const drawsBefore = h.stats.drawArraysCalls;
  h.setReducedMotion(false);
  h.stepFrames(2, 40);
  const resumed = {
    addedDraws: h.stats.drawArraysCalls - drawsBefore,
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
    heroLive: hero.classList.contains('argyle-orb-live'),
    smallLive: small.classList.contains('argyle-orb-live'),
    detachedLive: detached.classList.contains('argyle-orb-live'),
    discLive: disc.classList.contains('argyle-orb-live'),
    heroState: window.ArgyleOrb.getState(hero),
    smallState: window.ArgyleOrb.getState(small),
  };
  console.log(JSON.stringify({ liveBefore, reduced, resumed }));
})();
"""
    got_lrl = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ defaultSize: 76 });\n' + js + '\n' + tail_lrl
    )
    if got_lrl is None:
        print('  skip  node is not installed')
        return
    check(got_lrl['liveBefore']['stats']['attachedOrbs'] == 2
          and got_lrl['liveBefore']['obs']['io'] == 2 and got_lrl['liveBefore']['obs']['ro'] == 2,
          f'liveBefore expected 2 mounted orbs observed: {got_lrl["liveBefore"]}')
    check(got_lrl['reduced']['stats']['attachedOrbs'] == 0
          and got_lrl['reduced']['stats']['observedTargets'] == 0
          and got_lrl['reduced']['obs']['io'] == 0 and got_lrl['reduced']['obs']['ro'] == 0
          and not got_lrl['reduced']['heroLive'] and not got_lrl['reduced']['smallLive']
          and got_lrl['reduced']['heroState']['state'] == 'speaking'
          and abs(got_lrl['reduced']['heroState']['level'] - 0.4) < 1e-6,
          f'reduced state retained entries/observers or lost state: {got_lrl["reduced"]}')
    check(got_lrl['resumed']['addedDraws'] >= 3
          and got_lrl['resumed']['stats']['fallbackReason'] is None
          and got_lrl['resumed']['stats']['attachedOrbs'] == 2
          and got_lrl['resumed']['stats']['observedTargets'] == 2
          and got_lrl['resumed']['obs']['io'] == 2 and got_lrl['resumed']['obs']['ro'] == 2
          and got_lrl['resumed']['heroLive'] and got_lrl['resumed']['smallLive']
          and not got_lrl['resumed']['detachedLive'] and not got_lrl['resumed']['discLive']
          and got_lrl['resumed']['heroState']['state'] == 'speaking'
          and abs(got_lrl['resumed']['heroState']['level'] - 0.4) < 1e-6
          and got_lrl['resumed']['smallState']['state'] == 'idle',
          f'live->reduce->live did not restore mounted orbs accurately: {got_lrl["resumed"]}')

    # 2. Small idle orb alone: live -> reduce -> live draws once then loop stops
    tail_small_lrl = """
(async () => {
  const small = window.ArgyleOrb.create({ id: 'tab-argyle', label: 'Tab' });
  h.stepFrames(1, 16.67);
  h.setReducedMotion(true);
  await h.flushAsync();
  const drawsBefore = h.stats.drawArraysCalls;
  h.setReducedMotion(false);
  h.stepFrames(1, 16.67);
  const afterFirst = {
    addedDraws: h.stats.drawArraysCalls - drawsBefore,
    live: small.classList.contains('argyle-orb-live'),
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
  };
  h.stepFrames(5, 34);
  const afterWait = {
    addedDraws: h.stats.drawArraysCalls - drawsBefore,
    loop: window.ArgyleOrb._stats().loopRunning,
  };
  console.log(JSON.stringify({ afterFirst, afterWait }));
})();
"""
    got_slrl = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ defaultSize: 44 });\n' + js + '\n' + tail_small_lrl
    )
    check(got_slrl['afterFirst']['addedDraws'] == 1 and got_slrl['afterFirst']['live']
          and not got_slrl['afterFirst']['stats']['loopRunning']
          and got_slrl['afterFirst']['stats']['observedTargets'] == 1
          and got_slrl['afterFirst']['obs']['io'] == 1 and got_slrl['afterFirst']['obs']['ro'] == 1,
          f'small idle orb live->reduce->live should draw once and stop: {got_slrl["afterFirst"]}')
    check(got_slrl['afterWait']['addedDraws'] == 1 and not got_slrl['afterWait']['loop'],
          f'small idle orb kept drawing after recovery: {got_slrl["afterWait"]}')

    # 3. Initially reduced -> live (via matchMedia change event): large active + small idle
    tail_init = """
(async () => {
  const hero = window.ArgyleOrb.create({ id: 'hero', label: 'Hero' });
  hero._cssSize = 76;
  const small = window.ArgyleOrb.create({ id: 'tab-argyle', label: 'Tab' });
  small._cssSize = 44;
  const detached = window.ArgyleOrb.create({ id: 'gone', label: 'Gone' });
  window.ArgyleOrb.detach(detached);
  const disc = window.ArgyleOrb.create({ id: 'disc', label: 'Disc' });
  disc.isConnected = false;
  window.ArgyleOrb.setState(hero, 'thinking');
  h.stepFrames(3, 40);
  const whileInitReduced = {
    webglContexts: h.stats.webglContexts,
    draws: h.stats.drawArraysCalls,
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
  };
  h.setReducedMotion(false);
  h.stepFrames(2, 40);
  const afterLive = {
    webglContexts: h.stats.webglContexts,
    draws: h.stats.drawArraysCalls,
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
    heroLive: hero.classList.contains('argyle-orb-live'),
    smallLive: small.classList.contains('argyle-orb-live'),
    detachedLive: detached.classList.contains('argyle-orb-live'),
    discLive: disc.classList.contains('argyle-orb-live'),
    heroState: window.ArgyleOrb.getState(hero),
    heroFirstTag: hero.children[0] ? hero.children[0].tagName : null,
  };
  console.log(JSON.stringify({ whileInitReduced, afterLive }));
})();
"""
    got_init = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ reducedMotion: true, defaultSize: 76 });\n' + js + '\n' + tail_init
    )
    check(got_init['whileInitReduced']['webglContexts'] == 0
          and got_init['whileInitReduced']['draws'] == 0
          and got_init['whileInitReduced']['stats']['attachedOrbs'] == 0
          and got_init['whileInitReduced']['stats']['observedTargets'] == 0
          and got_init['whileInitReduced']['obs']['io'] == 0
          and got_init['whileInitReduced']['obs']['ro'] == 0,
          f'initially reduced leaked contexts/entries/observers: {got_init["whileInitReduced"]}')
    check(got_init['afterLive']['webglContexts'] == 1
          and got_init['afterLive']['draws'] >= 3
          and got_init['afterLive']['stats']['attachedOrbs'] == 2
          and got_init['afterLive']['stats']['observedTargets'] == 2
          and got_init['afterLive']['obs']['io'] == 2 and got_init['afterLive']['obs']['ro'] == 2
          and got_init['afterLive']['heroLive'] and got_init['afterLive']['smallLive']
          and not got_init['afterLive']['detachedLive'] and not got_init['afterLive']['discLive']
          and got_init['afterLive']['heroState']['state'] == 'thinking'
          and got_init['afterLive']['heroFirstTag'] == 'CANVAS',
          f'initially reduced -> live did not restore mounted orbs: {got_init["afterLive"]}')

    # 4. Initially reduced -> live with small idle orb only (draws once then stops)
    #    AND silent change discovered on first live opportunity (visibilitychange)
    tail_init_small = """
(async () => {
  const small = window.ArgyleOrb.create({ id: 'tab-argyle', label: 'Tab' });
  h.stepFrames(2, 16.67);
  const reducedObs = h.observedCount();
  const reducedAttached = window.ArgyleOrb._stats().attachedOrbs;
  // Flip preference without firing matchMedia change, then return to visible tab
  h.setReducedMotion(false, true);
  h.fireVisibility(true);
  h.fireVisibility(false);
  h.stepFrames(1, 16.67);
  const afterFirst = {
    draws: h.stats.drawArraysCalls,
    live: small.classList.contains('argyle-orb-live'),
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
  };
  h.stepFrames(5, 34);
  const afterWait = {
    draws: h.stats.drawArraysCalls,
    loop: window.ArgyleOrb._stats().loopRunning,
  };
  console.log(JSON.stringify({ reducedObs, reducedAttached, afterFirst, afterWait }));
})();
"""
    got_is = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ reducedMotion: true, defaultSize: 44 });\n' + js + '\n' + tail_init_small
    )
    check(got_is['reducedAttached'] == 0 and got_is['reducedObs']['io'] == 0 and got_is['reducedObs']['ro'] == 0,
          f'initially reduced small orb retained entries/observers: {got_is}')
    check(got_is['afterFirst']['draws'] == 1 and got_is['afterFirst']['live']
          and not got_is['afterFirst']['stats']['loopRunning']
          and got_is['afterFirst']['stats']['observedTargets'] == 1
          and got_is['afterFirst']['obs']['io'] == 1 and got_is['afterFirst']['obs']['ro'] == 1,
          f'initially reduced small orb -> first live opportunity should draw once and stop: {got_is["afterFirst"]}')
    check(got_is['afterWait']['draws'] == 1 and not got_is['afterWait']['loop'],
          f'initially reduced small orb kept drawing after first frame: {got_is["afterWait"]}')

    # 5. Blink/Chromium race: rAF tick reads reducedMql.matches === true before
    #    a matchMedia change event fires; tick must still run full teardown so
    #    the still shows and recovery builds a fresh shared context cleanly.
    tail_tick_race = """
(async () => {
  const hero = window.ArgyleOrb.create({ id: 'hero', label: 'Hero' });
  h.stepFrames(2, 40);
  // Flip reduced motion silently (simulating Blink reading .matches in tick before change event)
  h.setReducedMotion(true, true);
  h.stepFrames(1, 40);
  await h.flushAsync();
  const afterTickReduce = {
    loseCalls: h.stats.loseContextCalls,
    lostEvents: h.stats.contextLostDispatched,
    live: hero.classList.contains('argyle-orb-live'),
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
  };
  const drawsBefore = h.stats.drawArraysCalls;
  h.setReducedMotion(false);
  h.stepFrames(2, 40);
  const afterRecover = {
    addedDraws: h.stats.drawArraysCalls - drawsBefore,
    webglContexts: h.stats.webglContexts,
    live: hero.classList.contains('argyle-orb-live'),
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
  };
  console.log(JSON.stringify({ afterTickReduce, afterRecover }));
})();
"""
    got_tr = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ defaultSize: 76 });\n' + js + '\n' + tail_tick_race
    )
    check(got_tr['afterTickReduce']['loseCalls'] == 1
          and got_tr['afterTickReduce']['lostEvents'] == 1
          and not got_tr['afterTickReduce']['live']
          and got_tr['afterTickReduce']['stats']['fallbackReason'] is None
          and got_tr['afterTickReduce']['stats']['attachedOrbs'] == 0
          and got_tr['afterTickReduce']['stats']['contexts'] == 0
          and got_tr['afterTickReduce']['obs']['io'] == 0
          and got_tr['afterTickReduce']['obs']['ro'] == 0,
          f'tick seeing reduced motion did not tear down cleanly: {got_tr["afterTickReduce"]}')
    check(got_tr['afterRecover']['addedDraws'] >= 2
          and got_tr['afterRecover']['webglContexts'] == 2
          and got_tr['afterRecover']['live']
          and got_tr['afterRecover']['stats']['fallbackReason'] is None
          and got_tr['afterRecover']['stats']['contexts'] == 1
          and got_tr['afterRecover']['obs']['io'] == 1
          and got_tr['afterRecover']['obs']['ro'] == 1,
          f'recovery after tick-driven teardown failed: {got_tr["afterRecover"]}')

    # 6. The same silent change with the loop already stopped (small idle orb,
    #    no tick pending): setState and attach must tear down themselves, and
    #    recovery must use the state stored while reduced.
    tail_stopped_race = """
(async () => {
  const small = window.ArgyleOrb.create({ id: 'tab-argyle', label: 'Tab' });
  small._cssSize = 44;
  h.stepFrames(2, 40);
  const stoppedBefore = !window.ArgyleOrb._stats().loopRunning;
  h.setReducedMotion(true, true);
  window.ArgyleOrb.setState(small, 'listening', 0.6);
  await h.flushAsync();
  h.stepFrames(60, 17);
  const viaSetState = {
    stats: window.ArgyleOrb._stats(),
    obs: h.observedCount(),
    live: small.classList.contains('argyle-orb-live'),
  };
  h.setReducedMotion(false);
  h.stepFrames(10, 17);
  const recovered = { state: window.ArgyleOrb.getState(small), live: small.classList.contains('argyle-orb-live') };

  h.setReducedMotion(true, true);
  const other = window.ArgyleOrb.create({ id: 'send', label: 'Send' });
  other._cssSize = 40;
  await h.flushAsync();
  const viaAttach = { stats: window.ArgyleOrb._stats(), obs: h.observedCount() };
  console.log(JSON.stringify({ stoppedBefore, viaSetState, recovered, viaAttach }));
})();
"""
    got_sr = run_node_script(
        NODE_DOM_HARNESS + '\nconst h = makeHarness({ defaultSize: 44 });\n' + js + '\n' + tail_stopped_race
    )
    check(got_sr['stoppedBefore'], f'small idle orb loop did not stop before the silent change: {got_sr}')
    vs = got_sr['viaSetState']
    check(vs['stats']['attachedOrbs'] == 0 and vs['stats']['contexts'] == 0
          and vs['obs']['io'] == 0 and vs['obs']['ro'] == 0 and not vs['live']
          and vs['stats']['fallbackReason'] is None,
          f'setState seeing reduced motion with a stopped loop kept live state: {vs}')
    rec = got_sr['recovered']
    check(rec['live'] and rec['state']['state'] == 'listening' and abs((rec['state']['level'] or 0) - 0.6) < 1e-6,
          f'recovery lost the state set while reduced: {rec}')
    va = got_sr['viaAttach']
    check(va['stats']['attachedOrbs'] == 0 and va['stats']['contexts'] == 0
          and va['obs']['io'] == 0 and va['obs']['ro'] == 0,
          f'attach seeing reduced motion with a stopped loop kept live state: {va}')


def scenario_the_glass_follows_the_page_theme():
    """The renderer reads the page theme from <html> (one observer plus the OS
    scheme), eases its own dark value to the target over ~300 ms, and writes
    that value to uDark; a held small orb wakes to redraw and then holds."""
    js = read('static/argyle_orb.js')
    check('uniforms.dark, 0.5' not in js, 'the dark uniform is still hard-wired to 0.5')
    head = "const h = makeHarness({ defaultSize: 44, htmlClass: '' });\n"
    tail = """
const orb = window.ArgyleOrb.create({ id: 'tab-argyle', label: 'Ask Argyle' });
h.stepFrames(3, 17);
const snap = () => ({
  target: window.ArgyleOrb._stats().darkTarget,
  u: h.stats.lastUniforms.uDark,
  draws: h.stats.drawArraysCalls,
  queued: h.stats.rafQueue.length,
});
const out = { watchers: h.themeWatchers(), light: snap() };
h.setHtml('dark');
out.flipped = snap();
h.stepFrames(9, 17);
out.mid = snap();
h.stepFrames(25, 17);
out.dark = snap();
h.stepFrames(5, 17);
out.held = snap();
h.setHtml('');
h.stepFrames(30, 17);
out.backLight = snap();
// No class and no data-theme: the OS decides.
h.setPrefersDark(true);
h.stepFrames(30, 17);
out.osDark = snap();
h.setPrefersDark(false);
h.stepFrames(30, 17);
out.osLight = snap();
// The PWA pins light with data-theme while the OS is dark.
h.setHtml('', { 'data-theme': 'light' });
h.setPrefersDark(true);
h.stepFrames(30, 17);
out.pinnedLight = snap();
h.setHtml(null, { 'data-theme': null });
h.setPrefersDark(false);
// The wall keeps class="dark" in every theme; data-panel-theme is the truth.
h.setHtml('dark', { 'data-panel-theme': 'light' });
h.stepFrames(30, 17);
out.panelLight = snap();
h.setHtml(null, { 'data-panel-theme': 'dark' });
h.stepFrames(30, 17);
out.panelDark = snap();
h.setHtml(null, { 'data-panel-theme': 'auto' });
h.stepFrames(30, 17);
out.panelAutoLight = snap();
h.setPrefersDark(true);
h.stepFrames(30, 17);
out.panelAutoDark = snap();
// A second orb mounted on a dark page starts dark, without a fade.
const big = window.ArgyleOrb.create({ id: 'hero', label: 'Ask Argyle' });
big._cssSize = 76;
h.stepFrames(1, 17);
out.mountedDark = h.stats.lastUniforms.uDark;
out.watchersAfter = h.themeWatchers();
console.log(JSON.stringify(out));
"""
    got = run_node_script(NODE_DOM_HARNESS + '\n' + head + js + '\n' + tail)
    if got is None:
        print('  skip  node is not installed')
        return
    check(got['watchers']['observers'] == 1, f'expected one observer on <html>: {got["watchers"]}')
    light = got['light']
    check(light['target'] == 0 and light['u'] == 0 and light['queued'] == 0,
          f'a light page did not draw light and hold: {light}')
    check(got['flipped']['target'] == 1 and got['flipped']['queued'] > 0,
          f'html.dark did not set the target to 1 and wake the held orb: {got["flipped"]}')
    mid = got['mid']['u']
    check(0 < mid < 1, f'the dark uniform did not ease (expected strictly between 0 and 1): {got["mid"]}')
    check(got['dark']['u'] == 1 and got['dark']['target'] == 1,
          f'the dark uniform did not settle at 1 within ~300 ms: {got["dark"]}')
    check(got['held']['queued'] == 0 and got['held']['draws'] == got['dark']['draws'],
          f'the small orb kept drawing after the crossfade settled: {got["held"]} vs {got["dark"]}')
    check(got['backLight']['target'] == 0 and got['backLight']['u'] == 0,
          f'removing html.dark did not ease back to 0: {got["backLight"]}')
    check(got['osDark']['target'] == 1 and got['osDark']['u'] == 1,
          f'prefers-color-scheme: dark did not drive a page with no class: {got["osDark"]}')
    check(got['osLight']['target'] == 0 and got['osLight']['u'] == 0,
          f'prefers-color-scheme: light did not drive a page with no class: {got["osLight"]}')
    check(got['pinnedLight']['target'] == 0, f'data-theme="light" lost to the OS: {got["pinnedLight"]}')
    check(got['panelLight']['target'] == 0 and got['panelLight']['u'] == 0,
          f'the wall in light (class dark, data-panel-theme light) drew dark: {got["panelLight"]}')
    check(got['panelDark']['target'] == 1 and got['panelDark']['u'] == 1,
          f'the wall in dark did not draw dark: {got["panelDark"]}')
    check(got['panelAutoLight']['target'] == 0 and got['panelAutoDark']['target'] == 1
          and got['panelAutoDark']['u'] == 1,
          f'the wall on auto did not follow the OS: {got["panelAutoLight"]} / {got["panelAutoDark"]}')
    check(got['mountedDark'] == 1, f'an orb mounted on a dark page faded in from light: {got["mountedDark"]}')
    check(got['watchersAfter']['observers'] == 1 and got['watchersAfter']['schemeListeners'] == 1,
          f'theme watchers were bound more than once: {got["watchersAfter"]}')


DARK_PAGE = ('html[data-panel-theme="dark"]', 'html.dark:not([data-panel-theme])',
             'html[data-theme="dark"]:not([data-panel-theme])')


def dark_blocks(css):
    """Declarations of every rule that only applies on a dark page: selectors
    naming a dark theme, plus everything inside @media (prefers-color-scheme: dark)."""
    import re
    blocks = []
    media_key = '@media (prefers-color-scheme: dark)'
    rest = css
    while media_key in rest:
        start = rest.index(media_key)
        i = rest.index('{', start) + 1
        depth = 1
        j = i
        while depth:
            if rest[j] == '{':
                depth += 1
            elif rest[j] == '}':
                depth -= 1
            j += 1
        inner = rest[i:j - 1]
        blocks += [(sel.strip(), body) for sel, body in re.findall(r'([^{}]+)\{([^{}]*)\}', inner)]
        rest = rest[:start] + rest[j:]
    for sel, body in re.findall(r'([^{}]+)\{([^{}]*)\}', rest):
        if any(d in sel for d in DARK_PAGE):
            blocks.append((sel.strip(), body))
    return blocks


def scenario_dark_pages_get_a_dark_still_and_no_ring():
    """Dark pages swap the still for argyle_orb_still_dark.png, drop the pale
    ring shadow for a soft violet glow and lift the glyph; light rules are untouched."""
    import re
    path = os.path.join(ROOT, 'static', 'argyle_orb_still_dark.png')
    check(os.path.exists(path), 'static/argyle_orb_still_dark.png is missing')
    size = os.path.getsize(path)
    check(0 < size < 40 * 1024, f'static/argyle_orb_still_dark.png size {size} must be >0 and <40KB')
    with open(path, 'rb') as fh:
        head = fh.read(24)
    check(head[:8] == b'\x89PNG\r\n\x1a\n', 'argyle_orb_still_dark.png is not a PNG')
    light_path = os.path.join(ROOT, 'static', 'argyle_orb_still.png')
    with open(light_path, 'rb') as fh:
        light_head = fh.read(24)
    check(head[16:24] == light_head[16:24], 'the dark still is not the light still\'s pixel size')

    for rel, still_sel, ring_sel in (
            ('static/argyle_orb.css', '.argyle-orb', '.argyle-orb'),
            ('static/pwa_shell.css', '.ah-more-orb-tile', '.ah-more-orb-tile')):
        css = read(rel)
        blocks = dark_blocks(css)
        check(blocks, f'{rel} has no dark-page rules')
        stills = [sel for sel, body in blocks if 'argyle_orb_still_dark.png' in body and still_sel in sel]
        check(stills, f'{rel}: no dark rule for {still_sel} uses argyle_orb_still_dark.png')
        check(all(':not(.argyle-orb-live)' in sel for sel in stills),
              f'{rel}: the dark still would paint behind the live canvas: {stills}')
        media_stills = [sel for sel in stills if 'data-panel-theme="auto"' in sel]
        check(media_stills, f'{rel}: the OS-dark (auto) case has no dark still')
        for sel, body in blocks:
            check(not re.search(r'0\s+0\s+0\s+\d+px', body), f'{rel}: a dark rule keeps a ring shadow: {sel}')
        glows = [body for sel, body in blocks if ring_sel in sel and 'box-shadow' in body]
        check(glows, f'{rel}: no dark glow replaces the ring on {ring_sel}')
        glyph = [body for sel, body in blocks if ring_sel in sel and sel.rstrip().endswith('svg')
                 and 'opacity: 0.85' in body]
        check(glyph, f'{rel}: the dark glyph is not lifted to 0.85 opacity')
    # The listening stage orb's 8px ring goes too.
    listen = [sel for sel, body in dark_blocks(read('static/pwa_shell.css'))
              if '.ah-orb-listening' in sel and 'box-shadow' in body]
    check(listen, 'the listening orb keeps its pale ring on dark pages')
    # Light rules are unchanged.
    css = read('static/argyle_orb.css')
    check('0 0 0 4px rgb(172 146 242 / .12)' in rule(css, '.argyle-orb'), 'the light orb ring changed')
    check("url('argyle_orb_still.png')" in rule(css, '.argyle-orb'), 'the light still changed')


def scenario_the_phone_bar_ends_with_the_orb():
    """The adult tab bar's last slot is the orb, built from the same assets
    the wall loads, in an evenly spaced row of equal slots, and every surface
    attaches the glass renderer."""
    app = read('templates/app.html')
    check('id="tab-argyle"' in app, 'the phone has no orb button')
    check(app.index('id="tab-more"') < app.index('id="tab-argyle"'), 'the orb is not after the More tab')
    check('class="argyle-orb"' in app[app.index('id="tab-argyle"') - 200:app.index('id="tab-argyle"') + 200],
          'the phone orb does not wear the shared class')
    check("'static/argyle_orb.css'|ver" in app and "'static/argyle_orb.js'|ver" in app,
          'the phone does not load the shared orb assets')
    css = read('static/pwa_shell.css')
    check('justify-content: space-between' in css, 'the tab bar is not an evenly spaced row')
    check('#tab-argyle' in css, 'the tab bar has no slot rule for the orb')
    check('[data-audience="child"] #tab-argyle' in css, 'kid bars are not kept clear of the orb')
    js = read('static/pwa_shell.js')
    check('function pwaOrbAllowed' in js and "scopeOf('chat.agent')" in js,
          'the orb does not read the chat.agent facet')
    check('alert(' not in js.replace('showGlobalAlert(', ''), 'a browser dialog crept into the shell')
    tag_start = app.rindex('<', 0, app.index('id="tab-argyle"'))
    tag = app[tag_start:app.index('>', app.index('id="tab-argyle"')) + 1]
    check('onclick="pwaOpenArgyle()"' not in tag and 'onclick=' not in tag,
          'the orb still opens the DM from an inline onclick: ' + tag)
    check("'static/pwa_argyle.js'|ver" in app, 'the phone does not load the Argyle overlay')
    check('function pwaOpenArgyle' in js, 'the overlay hint has no path to the Messages thread')
    check('function pwaArgyleBindOrb' in js, 'the orb has no tap/hold gesture binding')
    for name, src in (('templates/app.html', app), ('static/pwa_shell.js', js)):
        check('toggleKioskChat' not in src, name + ' still carries the Ask Argyle popup (toggleKioskChat)')
        check('kiosk-chat-popup' not in src, name + ' still carries #kiosk-chat-popup')
    overlay = read('static/pwa_argyle.js')
    check(overlay, 'static/pwa_argyle.js is missing')
    check('window.PwaArgyle' in overlay, 'the overlay module does not export window.PwaArgyle')

    # Every orb surface calls ArgyleOrb.attach; home and overlay drive states.
    home = read('static/pwa_home.js')
    check('ArgyleOrb.attach' in js or 'ArgyleOrb?.attach' in js, 'pwa_shell.js does not attach ArgyleOrb')
    check('ArgyleOrb.attach' in overlay or 'ArgyleOrb?.attach' in overlay, 'pwa_argyle.js does not attach ArgyleOrb')
    check('ArgyleOrb.setState' in overlay or 'ArgyleOrb?.setState' in overlay, 'pwa_argyle.js does not drive orb states')
    check('ArgyleOrb.attach' in home or 'ArgyleOrb?.attach' in home, 'pwa_home.js does not attach ArgyleOrb')
    check('ArgyleOrb.setState' in home or 'ArgyleOrb?.setState' in home, 'pwa_home.js does not drive orb states')


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('scenario_') and callable(fn):
            fn()
            print('  ok  ' + name)
