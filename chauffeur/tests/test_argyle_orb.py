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
    rafScheduled: 0,
    rafQueue: [],
    listeners: {},
  };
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
            uniform1f: () => {},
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
            getExtension: () => null,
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
    return el;
  }

  const mql = {
    matches: !!opts.reducedMotion,
    addEventListener(ev, fn) { (stats.listeners['mql:' + ev] = stats.listeners['mql:' + ev] || []).push(fn); },
  };

  global.window = global;
  global.devicePixelRatio = opts.dpr || 2;
  global.performance = { now: () => nowMs };
  global.matchMedia = () => mql;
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
    constructor(cb) { this.cb = cb; this.observed = []; }
    observe(target) {
      this.observed.push(target);
      this.cb([{ target, isIntersecting: target._visible !== false }]);
    }
    unobserve(target) { this.observed = this.observed.filter(t => t !== target); }
    disconnect() { this.observed = []; }
  };
  global.document = {
    hidden: false,
    visibilityState: 'visible',
    createElement: makeEl,
    addEventListener(ev, fn) { (stats.listeners['doc:' + ev] = stats.listeners['doc:' + ev] || []).push(fn); },
  };

  function stepFrames(n, stepMs) {
    for (let i = 0; i < n; i++) {
      nowMs += (stepMs || 16.67);
      const batch = stats.rafQueue.splice(0, stats.rafQueue.length);
      for (const item of batch) item.fn(nowMs);
    }
  }

  return { stats, makeEl, stepFrames, setNow: v => { nowMs = v; }, getNow: () => nowMs };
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
