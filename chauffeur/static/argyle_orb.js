/* Shared Argyle glass fluid orb: glyph, button factory, and shared WebGL1 renderer.
 * No DOM or WebGL work at script load time. */
(function () {
    if (window.ArgyleOrb) return;

    const VS = 'attribute vec2 a; void main(){ gl_Position = vec4(a, 0.0, 1.0); }';
    const FS = `
precision highp float;
uniform vec2 uRes; uniform float uTime, uLevel, uSwirl, uRipple, uGlow, uDark;
float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p){ vec2 i = floor(p), f = fract(p); vec2 u = f*f*(3.0-2.0*f);
  return mix(mix(hash(i), hash(i+vec2(1,0)), u.x), mix(hash(i+vec2(0,1)), hash(i+vec2(1,1)), u.x), u.y); }
float fbm(vec2 p){ float v = 0.0, a = 0.5; for (int i = 0; i < 4; i++){ v += a*noise(p); p = p*2.03 + 7.1; a *= 0.5; } return v; }
mat2 rot(float a){ float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

// Page backdrop seen through / reflected by the glass (light or dark sky), plus two studio softboxes.
vec3 backdrop(vec3 d){
  vec3 topL = vec3(0.58, 0.5575, 0.55), botL = vec3(0.52, 0.5475, 0.6025);
  vec3 topD = vec3(0.075, 0.07, 0.10), botD = vec3(0.05, 0.06, 0.10);
  float h = clamp(d.y*0.5 + 0.5, 0.0, 1.0);
  vec3 c = mix(mix(botL, topL, h), mix(botD, topD, h), uDark);
  // floor below the horizon reads brighter in light, deeper in dark: gives the split line seen in real glass balls
  c *= mix(1.0, mix(0.93, 0.8, uDark), smoothstep(0.02, -0.08, d.y));
  return c;
}
float softbox(vec3 d, vec3 c, vec2 size){
  vec3 z = normalize(c), x = normalize(cross(vec3(0,1,0), z)), y = cross(z, x);
  float k = dot(d, z); if (k <= 0.0) return 0.0;
  vec2 uv = vec2(dot(d, x), dot(d, y)) / k;
  vec2 q = abs(uv) - size;
  return 1.0 - smoothstep(0.0, 0.06, max(q.x, q.y));
}
vec3 env(vec3 d){
  vec3 c = backdrop(d);
  float s = softbox(d, vec3(-0.55, 0.55, 0.65), vec2(0.42, 0.26)) + 0.8*softbox(d, vec3(0.7, 0.35, 0.6), vec2(0.18, 0.34));
  return c + vec3(1.0)*s*mix(1.0, 1.25, uDark);
}

void main(){
  vec2 p = (gl_FragCoord.xy - 0.5*uRes) / (0.5*min(uRes.x, uRes.y));
  float t = uTime, r = length(p), a = atan(p.y, p.x);
  float R = 0.58 + 0.008*sin(t*0.9)
          + 0.03*uLevel*(0.6*sin(a*5.0 + t*3.1) + 0.4*sin(a*3.0 - t*2.3))
          + 0.012*uSwirl*(noise(vec2(cos(a), sin(a))*1.6 + vec2(t*0.7, t*0.4)) - 0.5);
  float d = r / R;
  vec3 col = vec3(0.0); float alpha = 0.0;
  if (d < 1.0) {
    vec2 s2 = p / R;
    float z = sqrt(max(1.0 - d*d, 0.0));
    vec3 e = vec3(s2, z);                                   // entry point on unit sphere
    // surface ripples travelling outward bend the refraction (the "fluid" read)
    float rip = sin(d*22.0 - t*7.0) * (1.0 - d) * uRipple * 0.06
              + (noise(s2*3.0 + t*0.6) - 0.5) * 0.03 * (uRipple + uSwirl);
    vec3 n = normalize(e + vec3(normalize(s2 + 1e-4)*rip, 0.0));
    vec3 I = vec3(0.0, 0.0, -1.0);
    float eta = 1.0/1.5;
    vec3 t1 = refract(I, n, eta);
    float sLen = -2.0*dot(e, t1);                            // chord length through the ball
    vec3 x2 = e + sLen*t1;
    vec3 t2 = refract(t1, -normalize(x2), 1.5);
    if (dot(t2, t2) < 1e-4) t2 = reflect(t1, -normalize(x2));
    vec3 trans = env(t2);
    // lavender glass: Beer absorption, green absorbed most; on dark, a deeper amethyst
    vec3 absorb = mix(vec3(0.10, 0.24, 0.04), vec3(0.30, 0.85, 0.10), uDark);
    trans *= exp(-absorb * sLen);
    // light scattered in the lavender body: milky on light, a thin deep glow on dark
    vec3 body = mix(vec3(0.80, 0.70, 0.96), vec3(0.52, 0.34, 0.92), uDark);
    float scat = mix(0.465, 0.34, uDark) * (0.55 + 0.45*sLen*0.5) * mix(1.0, 0.45, smoothstep(0.72, 1.0, d));
    vec3 bodyLit = mix(body*vec3(0.86, 0.80, 0.97), body*1.08, smoothstep(0.5, -0.7, s2.y));
    trans = mix(trans, bodyLit * mix(0.9, 1.0, uDark), scat);
    // dark: the softboxes refracted through the ball light its lower half
    trans += body * smoothstep(0.2, -0.9, s2.y) * 0.2 * uDark;
    // focused light: a bright crescent inside the lower rim, as light gathers through a glass ball
    float cres = smoothstep(0.62, 0.9, d) * (1.0 - smoothstep(0.9, 0.985, d)) * smoothstep(-0.15, -0.75, s2.y);
    trans += mix(vec3(0.98, 0.92, 1.0), vec3(0.88, 0.66, 1.0), uDark) * cres * mix(0.32, 0.6, uDark);
    // liquid inside the glass: milky lavender wisps along the chord, swirling when thinking
    vec3 m = e + 0.5*sLen*t1;
    vec2 q = rot(t*0.15 + uSwirl*(1.2 - length(m.xy))*2.4) * (m.xy*1.6);
    float sp = 0.08 + 0.45*uSwirl;
    vec2 w = vec2(fbm(q + vec2(t*sp, m.z)), fbm(q + vec2(3.1, -t*sp)));
    float f = fbm(q*1.3 + 2.0*w);
    float milk = smoothstep(0.45, 0.85, f) * (0.10 + 0.35*uSwirl + 0.25*uGlow + 0.2*uLevel);
    vec3 milkCol = mix(mix(vec3(0.80, 0.70, 1.0), vec3(0.95, 0.88, 1.0), uGlow),
                       mix(vec3(0.66, 0.48, 1.0), vec3(0.85, 0.72, 1.0), uGlow), uDark);
    trans = mix(trans, milkCol, milk);
    // speaking: soft inner light from the core
    trans += vec3(0.75, 0.6, 1.0) * uGlow * mix(0.22, 0.4, uDark) * (0.6 + 0.4*uLevel) * pow(1.0 - d, 1.5);
    // reflection with Schlick fresnel
    vec3 rf = reflect(I, n);
    float F = 0.04 + 0.96*pow(1.0 - max(dot(n, vec3(0,0,1)), 0.0), 5.0);
    vec3 refl = env(rf);
    col = mix(trans, refl, F);
    // window reflections stay crisp across the face, as on polished crystal
    float sb = softbox(rf, vec3(-0.5, 0.6, 0.62), vec2(0.62, 0.30)) + 0.8*softbox(rf, vec3(0.75, 0.3, 0.6), vec2(0.14, 0.5));
    col += vec3(1.0) * sb * (mix(0.16, 0.55, uDark) + mix(0.6, 0.9, uDark)*F);
    // crisp rim of thick glass
    col += vec3(1.0, 0.97, 1.0) * smoothstep(0.955, 0.99, d) * (1.0 - smoothstep(0.99, 1.0, d)) * mix(0.35, 0.6, uDark);
    alpha = 1.0 - smoothstep(0.988, 1.0, d);
  }
  // halo + outgoing rings while listening; faint lavender bloom on light, a wider violet glow on dark
  float out_ = max(r - R, 0.0);
  float halo = exp(-out_*mix(12.0, 6.0, uDark)) * (mix(0.10, 0.16, uDark) + 0.35*uLevel + 0.15*uSwirl + 0.25*uGlow);
  float rings = max(sin((r - R)*26.0 - t*5.0), 0.0) * exp(-out_*5.5) * uRipple * 0.35;
  vec3 haloCol = mix(vec3(0.70, 0.58, 1.0), vec3(0.50, 0.30, 1.0), uDark);
  float ha = (halo + rings) * (1.0 - alpha) * step(R, r) * smoothstep(0.98, 0.78, r);
  col = col*alpha + haloCol*ha;
  gl_FragColor = vec4(col, alpha + ha);
}`;

    const TARGETS = {
        idle:      { swirl: 0,    ripple: 0,    glow: 0   },
        listening: { swirl: 0.15, ripple: 1,    glow: 0.2 },
        thinking:  { swirl: 1,    ripple: 0.15, glow: 0.6 },
        speaking:  { swirl: 0.3,  ripple: 0.35, glow: 1   },
    };
    const KNOWN_STATES = new Set(['idle', 'listening', 'thinking', 'speaking', 'done', 'couldnt', 'asking']);
    function isGlassActive(state) {
        return state === 'listening' || state === 'thinking' || state === 'speaking';
    }
    function charOwns(el) {
        return !!(el && typeof window !== 'undefined' && window.ArgyleCharacter
            && typeof window.ArgyleCharacter.owns === 'function'
            && window.ArgyleCharacter.owns(el));
    }
    const SMALL_IDLE_PX = 56;
    const ACTIVE_FRAME_MS = (1000 / 60) - 2; // ~60 fps cap with 2 ms slack
    const IDLE_FRAME_MS = 32; // ~30 fps
    const COMPILE_BUDGET_MS = 50;
    const FRAME_BUDGET_MS = 4;
    const FRAME_BUDGET_SAMPLES = 30;
    const MAX_CANVAS_PX = 512;
    const DARK_EASE_S = 0.3; // a theme flip crossfades the glass over ~300 ms

    const entries = new Map();
    const ioObserved = new Set();
    const roObserved = new Set();
    let sharedCanvas = null;
    let sharedCanvasLossHandler = null;
    let gl = null;
    let program = null;
    let vsShader = null;
    let fsShader = null;
    let uniforms = null;
    let parallelExt = null;
    let programReady = false;
    let fallbackReason = null;
    let hadReducedOrbs = false;
    let rafId = null;
    let io = null;
    let ro = null;
    let listenersBound = false;
    let reducedMotionMql = null;
    let dprMql = null;
    let budgetSamples = [];
    let budgetChecked = false;
    let darkTarget = null; // 0 light, 1 dark; null until the first orb binds the watchers
    let themeObserver = null;
    let schemeMql = null;
    const stats = {
        contexts: 0,
        programs: 0,
        textures: 0,
        compileMs: 0,
        drawsTotal: 0,
        framesTotal: 0,
        lastFrameDraws: 0,
        frameTimestamps: [],
    };

    function nowMs() {
        return (typeof performance !== 'undefined' && typeof performance.now === 'function')
            ? performance.now() : Date.now();
    }

    function isReducedMotion() {
        if (reducedMotionMql) return !!reducedMotionMql.matches;
        if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
            try {
                reducedMotionMql = window.matchMedia('(prefers-reduced-motion: reduce)');
                if (typeof reducedMotionMql.addEventListener === 'function') {
                    reducedMotionMql.addEventListener('change', onReducedMotionChange);
                } else if (typeof reducedMotionMql.addListener === 'function') {
                    reducedMotionMql.addListener(onReducedMotionChange);
                }
                return !!reducedMotionMql.matches;
            } catch (_) { return false; }
        }
        return false;
    }

    function markOrb(el) {
        if (!el) return;
        if (typeof el.setAttribute === 'function') el.setAttribute('data-argyle-orb', '1');
        if (el.dataset) el.dataset.argyleOrb = '1';
    }

    function unmarkOrb(el) {
        if (!el) return;
        if (typeof el.removeAttribute === 'function') el.removeAttribute('data-argyle-orb');
        if (el.dataset) delete el.dataset.argyleOrb;
    }

    function storeState(el, norm) {
        if (!el) return;
        if (el.dataset) el.dataset.orbState = norm;
        if (typeof el.setAttribute === 'function') el.setAttribute('data-orb-state', norm);
    }

    function storeLevel(el, normLvl) {
        if (!el) return;
        if (normLvl === null) {
            if (el.dataset) delete el.dataset.orbLevel;
            if (typeof el.removeAttribute === 'function') el.removeAttribute('data-orb-level');
        } else {
            const s = String(normLvl);
            if (el.dataset) el.dataset.orbLevel = s;
            if (typeof el.setAttribute === 'function') el.setAttribute('data-orb-level', s);
        }
    }

    function readStoredState(el) {
        let rawState = el && el.dataset ? el.dataset.orbState : undefined;
        if (rawState === undefined && el && typeof el.getAttribute === 'function') {
            rawState = el.getAttribute('data-orb-state');
        }
        let rawLevel = el && el.dataset ? el.dataset.orbLevel : undefined;
        if (rawLevel === undefined && el && typeof el.getAttribute === 'function') {
            rawLevel = el.getAttribute('data-orb-level');
        }
        const state = normalizeState(rawState);
        const parsed = (rawLevel !== undefined && rawLevel !== null && rawLevel !== '')
            ? Number(rawLevel) : NaN;
        const level = Number.isFinite(parsed) ? normalizeLevel(parsed) : null;
        return { state, level };
    }

    function currentDpr() {
        return Math.min((typeof window !== 'undefined' && Number(window.devicePixelRatio)) || 1, 2);
    }

    function computeBackingSize(entry, orbCss, dpr) {
        const cSize = measureCanvasCss(entry.canvas, orbCss);
        return {
            pxW: Math.min(MAX_CANVAS_PX, Math.max(1, Math.round(cSize.w * dpr))),
            pxH: Math.min(MAX_CANVAS_PX, Math.max(1, Math.round(cSize.h * dpr))),
        };
    }

    function invalidateIfChanged(entry) {
        const orbCss = measureOrbCss(entry.el);
        if (orbCss <= 0) return false;
        const dpr = currentDpr();
        const { pxW, pxH } = computeBackingSize(entry, orbCss, dpr);
        const changed = orbCss !== entry.lastOrbCss
            || dpr !== entry.lastDpr
            || !entry.canvas
            || entry.canvas.width !== pxW
            || entry.canvas.height !== pxH;
        if (!changed) return false;
        if (entry.drawnIdleSmall || rafId === null) entry.lastTick = 0;
        entry.drawnIdleSmall = false;
        entry.lastDraw = 0;
        return true;
    }

    function disarmDprWatcher() {
        if (!dprMql) return;
        try {
            if (typeof dprMql.removeEventListener === 'function') {
                dprMql.removeEventListener('change', onDprChange);
            } else if (typeof dprMql.removeListener === 'function') {
                dprMql.removeListener(onDprChange);
            }
        } catch (_) { /* ignore */ }
        dprMql = null;
    }

    function armDprWatcher() {
        disarmDprWatcher();
        if (fallbackReason || isReducedMotion() || !entries.size) return;
        if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
        const rawDpr = Number(window.devicePixelRatio) || 1;
        try {
            const mql = window.matchMedia(`(resolution: ${rawDpr}dppx)`);
            if (!mql) return;
            if (typeof mql.addEventListener === 'function') {
                dprMql = mql;
                dprMql.addEventListener('change', onDprChange);
            } else if (typeof mql.addListener === 'function') {
                dprMql = mql;
                dprMql.addListener(onDprChange);
            }
        } catch (_) { /* ignore */ }
    }

    function onDprChange() {
        pruneDisconnected(true);
        if (isReducedMotion()) {
            enterReducedMotion();
            return;
        }
        if (fallbackReason || !entries.size) {
            disarmDprWatcher();
            return;
        }
        armDprWatcher();
        let woke = false;
        for (const entry of entries.values()) {
            if (invalidateIfChanged(entry)) woke = true;
        }
        if (woke) schedule();
    }

    function onViewportResize() {
        pruneDisconnected(true);
        if (isReducedMotion()) {
            enterReducedMotion();
            return;
        }
        if (fallbackReason || !entries.size) return;
        let woke = false;
        for (const entry of entries.values()) {
            if (invalidateIfChanged(entry)) woke = true;
        }
        if (woke) schedule();
    }

    function enterReducedMotion() {
        hadReducedOrbs = true;
        if (entries.size || gl || rafId !== null || dprMql || ioObserved.size || roObserved.size) {
            dropAllEntries(false);
        }
    }

    function restoreMountedOrbs() {
        if (fallbackReason || isReducedMotion()) return;
        hadReducedOrbs = false;
        if (typeof document === 'undefined' || typeof document.querySelectorAll !== 'function') return;
        let nodes;
        try {
            nodes = document.querySelectorAll('[data-argyle-orb="1"]');
        } catch (_) { return; }
        for (const el of nodes) {
            if (!el || el.isConnected === false) continue;
            if (entries.has(el)) {
                const entry = entries.get(el);
                entry.drawnIdleSmall = false;
                entry.lastTick = 0;
                entry.lastDraw = 0;
            } else {
                attach(el);
            }
        }
        if (entries.size) {
            armDprWatcher();
            schedule();
        }
    }

    function onReducedMotionChange() {
        if (isReducedMotion()) {
            enterReducedMotion();
        } else if (!fallbackReason) {
            restoreMountedOrbs();
        }
    }

    function isDocumentHidden() {
        return typeof document !== 'undefined'
            && (document.hidden === true || document.visibilityState === 'hidden');
    }

    function prefersDark() {
        if (schemeMql === null) {
            schemeMql = false;
            if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
                try {
                    const mql = window.matchMedia('(prefers-color-scheme: dark)');
                    if (mql) {
                        schemeMql = mql;
                        if (typeof mql.addEventListener === 'function') {
                            mql.addEventListener('change', onThemeChange);
                        } else if (typeof mql.addListener === 'function') {
                            mql.addListener(onThemeChange);
                        }
                    }
                } catch (_) { schemeMql = false; }
            }
        }
        return !!(schemeMql && schemeMql.matches);
    }

    // 1 on a dark page, 0 on a light one. The wall keeps class="dark" on <html>
    // in every theme and states the real one in data-panel-theme, so that wins
    // where present; then Tailwind's `dark` class, then the PWA's data-theme;
    // a page with none of them follows the OS. argyle_orb.css matches this.
    function readPageDark() {
        const root = typeof document !== 'undefined' ? document.documentElement : null;
        const attr = name => (root && typeof root.getAttribute === 'function'
            ? root.getAttribute(name) : null);
        const panel = attr('data-panel-theme');
        if (typeof panel === 'string') {
            if (panel === 'auto') return prefersDark() ? 1 : 0;
            return panel === 'dark' ? 1 : 0;
        }
        if (root && root.classList && typeof root.classList.contains === 'function'
            && root.classList.contains('dark')) return 1;
        const theme = attr('data-theme');
        if (theme === 'dark') return 1;
        if (theme === 'light') return 0;
        return prefersDark() ? 1 : 0;
    }

    function onThemeChange() {
        const next = readPageDark();
        if (next === darkTarget) return;
        darkTarget = next;
        if (fallbackReason || !entries.size) return;
        // Held small orbs redraw until the crossfade settles, then hold again.
        for (const entry of entries.values()) {
            if (entry.drawnIdleSmall || rafId === null) entry.lastTick = 0;
            entry.drawnIdleSmall = false;
        }
        schedule();
    }

    function bindThemeWatch() {
        if (darkTarget !== null) return;
        darkTarget = readPageDark();
        const root = typeof document !== 'undefined' ? document.documentElement : null;
        if (!root || typeof MutationObserver !== 'function') return;
        try {
            themeObserver = new MutationObserver(onThemeChange);
            themeObserver.observe(root, {
                attributes: true,
                attributeFilter: ['class', 'data-theme', 'data-panel-theme'],
            });
        } catch (_) { themeObserver = null; }
    }

    function bindGlobalListeners() {
        bindThemeWatch();
        if (listenersBound) return;
        listenersBound = true;
        if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
            document.addEventListener('visibilitychange', () => {
                if (isDocumentHidden()) {
                    stopLoop();
                } else {
                    pruneDisconnected(true);
                    if (isReducedMotion()) {
                        enterReducedMotion();
                        return;
                    }
                    if (fallbackReason) return;
                    if (hadReducedOrbs) {
                        restoreMountedOrbs();
                        return;
                    }
                    if (!entries.size) return;
                    let needsWake = false;
                    for (const entry of entries.values()) {
                        entry.lastTick = 0;
                        if (invalidateIfChanged(entry) || !entry.drawnIdleSmall
                            || isGlassActive(entry.state) || isEasing(entry)) {
                            needsWake = true;
                        }
                    }
                    if (needsWake) schedule();
                }
            });
        }
        if (typeof ResizeObserver !== 'function'
            && typeof window !== 'undefined'
            && typeof window.addEventListener === 'function') {
            window.addEventListener('resize', onViewportResize);
        }
    }

    function unobserveEl(el) {
        if (!el) return;
        if (io && ioObserved.has(el)) {
            try { io.unobserve(el); } catch (_) { /* ignore */ }
            ioObserved.delete(el);
        }
        if (ro && roObserved.has(el)) {
            try { ro.unobserve(el); } catch (_) { /* ignore */ }
            roObserved.delete(el);
        }
    }

    function ensureObserver() {
        if (io || typeof IntersectionObserver !== 'function') return io;
        io = new IntersectionObserver(list => {
            pruneDisconnected(true);
            let woke = false;
            for (const item of list) {
                const el = item.target;
                if (el && el.isConnected === false) {
                    detach(el);
                    continue;
                }
                const entry = entries.get(el);
                if (!entry) {
                    unobserveEl(el);
                    continue;
                }
                const vis = !!item.isIntersecting;
                if (vis !== entry.visible) {
                    entry.visible = vis;
                    if (vis) {
                        entry.lastTick = 0;
                        if (invalidateIfChanged(entry) || !entry.drawnIdleSmall
                            || isGlassActive(entry.state) || isEasing(entry)) {
                            woke = true;
                        }
                    }
                }
            }
            if (woke) schedule();
        });
        return io;
    }

    function ensureResizeObserver() {
        if (ro || typeof ResizeObserver !== 'function') return ro;
        ro = new ResizeObserver(list => {
            pruneDisconnected(true);
            if (isReducedMotion()) {
                enterReducedMotion();
                return;
            }
            if (fallbackReason) return;
            let woke = false;
            for (const item of list) {
                const el = item.target;
                if (el && el.isConnected === false) {
                    detach(el);
                    continue;
                }
                const entry = entries.get(el);
                if (!entry) {
                    unobserveEl(el);
                    continue;
                }
                if (invalidateIfChanged(entry)) woke = true;
            }
            if (woke) schedule();
        });
        return ro;
    }

    function observeEl(el) {
        const obs = ensureObserver();
        if (obs && !ioObserved.has(el)) {
            ioObserved.add(el);
            obs.observe(el);
        }
        if (!entries.has(el)) return;
        const robs = ensureResizeObserver();
        if (robs && !roObserved.has(el)) {
            roObserved.add(el);
            robs.observe(el);
        }
    }

    function pruneDisconnected(forceAll) {
        if (!entries.size) return;
        let removed = false;
        for (const [el, entry] of entries) {
            if (el.isConnected === true) {
                entry.pendingMount = false;
            } else if (el.isConnected === false && (forceAll || !entry.pendingMount)) {
                unobserveEl(el);
                if (entry.canvas) {
                    entry.canvas.width = 0;
                    entry.canvas.height = 0;
                }
                entry.ctx2d = null;
                entry.canvas = null;
                entries.delete(el);
                removed = true;
            }
        }
        if (removed && !entries.size) {
            stopLoop();
            disarmDprWatcher();
        }
    }

    function detach(el) {
        if (!el) return;
        if (charOwns(el)) {
            window.ArgyleCharacter.detach(el);
            return;
        }
        const entry = entries.get(el);
        unobserveEl(el);
        unmarkOrb(el);
        storeLevel(el, null);
        if (entry) {
            if (entry.canvas) {
                entry.canvas.width = 0;
                entry.canvas.height = 0;
            }
            entry.ctx2d = null;
            entry.canvas = null;
            entries.delete(el);
        }
        el.classList?.remove?.('argyle-orb-live');
        if (!entries.size) {
            stopLoop();
            disarmDprWatcher();
        }
    }

    function voiceLevel(t) {
        const env = Math.max(0, Math.sin(t * 6.3)) * (0.55 + 0.45 * Math.sin(t * 1.7 + 1.0));
        return Math.min(1, env * (0.7 + 0.3 * Math.abs(Math.sin(t * 13.0))));
    }

    function isEasing(entry) {
        return entry.swirl > 0.004 || entry.ripple > 0.004
            || entry.glow > 0.004 || entry.level > 0.004
            || (darkTarget !== null && entry.dark !== darkTarget);
    }

    function stopLoop() {
        if (rafId !== null) {
            if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(rafId);
            rafId = null;
        }
    }

    function releaseGL(keepContextLost) {
        const retiredCanvas = sharedCanvas;
        const retiredHandler = sharedCanvasLossHandler;
        const retiredGl = gl;
        sharedCanvas = null;
        sharedCanvasLossHandler = null;
        gl = null;
        program = null;
        vsShader = null;
        fsShader = null;
        uniforms = null;
        parallelExt = null;
        programReady = false;

        if (retiredCanvas) {
            retiredCanvas._argyleDisposed = true;
            if (retiredHandler && typeof retiredCanvas.removeEventListener === 'function') {
                try { retiredCanvas.removeEventListener('webglcontextlost', retiredHandler); } catch (_) { /* ignore */ }
            }
        }
        if (retiredGl && !keepContextLost) {
            try {
                const lose = typeof retiredGl.getExtension === 'function' ? retiredGl.getExtension('WEBGL_lose_context') : null;
                if (lose && typeof lose.loseContext === 'function') lose.loseContext();
            } catch (_) { /* ignore */ }
        }
        if (retiredCanvas) {
            retiredCanvas.width = 0;
            retiredCanvas.height = 0;
        }
    }

    function dropAllEntries(keepContextLost) {
        stopLoop();
        disarmDprWatcher();
        for (const [el, entry] of entries) {
            el.classList?.remove?.('argyle-orb-live');
            if (entry.canvas) {
                entry.canvas.width = 0;
                entry.canvas.height = 0;
            }
            entry.ctx2d = null;
            entry.canvas = null;
            unobserveEl(el);
        }
        entries.clear();
        for (const el of Array.from(ioObserved)) unobserveEl(el);
        for (const el of Array.from(roObserved)) unobserveEl(el);
        stats.frameTimestamps.length = 0;
        releaseGL(keepContextLost);
    }

    function enterFallback(reason) {
        fallbackReason = reason;
        dropAllEntries(reason === 'context-lost');
    }

    function finishProgramSetup() {
        if (!gl || !program) return false;
        const ok = !!(gl.getProgramParameter(program, gl.LINK_STATUS)
            && gl.getShaderParameter(vsShader, gl.COMPILE_STATUS)
            && gl.getShaderParameter(fsShader, gl.COMPILE_STATUS));
        if (!ok) {
            enterFallback('shader-error');
            return false;
        }
        gl.useProgram(program);
        const buf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
        const loc = gl.getAttribLocation(program, 'a');
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
        const U = n => gl.getUniformLocation(program, n);
        uniforms = {
            res: U('uRes'), time: U('uTime'), level: U('uLevel'),
            swirl: U('uSwirl'), ripple: U('uRipple'), glow: U('uGlow'), dark: U('uDark'),
        };
        programReady = true;
        return true;
    }

    function initSharedGL() {
        if (fallbackReason || isReducedMotion()) return false;
        if (gl) return true;
        if (typeof document === 'undefined' || typeof document.createElement !== 'function') {
            enterFallback('no-dom');
            return false;
        }
        const canvas = document.createElement('canvas');
        sharedCanvas = canvas;
        sharedCanvas.width = 64;
        sharedCanvas.height = 64;
        const onContextLost = e => {
            if (e && typeof e.preventDefault === 'function') e.preventDefault();
            if (canvas !== sharedCanvas || canvas._argyleDisposed) return;
            enterFallback('context-lost');
        };
        sharedCanvasLossHandler = onContextLost;
        if (typeof sharedCanvas.addEventListener === 'function') {
            sharedCanvas.addEventListener('webglcontextlost', onContextLost);
        }
        const attrs = {
            premultipliedAlpha: true,
            alpha: true,
            antialias: false,
            depth: false,
            stencil: false,
            preserveDrawingBuffer: false,
        };
        try {
            gl = typeof sharedCanvas.getContext === 'function'
                ? (sharedCanvas.getContext('webgl', attrs) || sharedCanvas.getContext('experimental-webgl', attrs))
                : null;
        } catch (_) { gl = null; }
        if (!gl) {
            enterFallback('no-webgl');
            return false;
        }
        stats.contexts++;

        try {
            parallelExt = typeof gl.getExtension === 'function'
                ? gl.getExtension('KHR_parallel_shader_compile') : null;
            const t0 = nowMs();
            vsShader = gl.createShader(gl.VERTEX_SHADER);
            gl.shaderSource(vsShader, VS);
            gl.compileShader(vsShader);
            fsShader = gl.createShader(gl.FRAGMENT_SHADER);
            gl.shaderSource(fsShader, FS);
            gl.compileShader(fsShader);
            program = gl.createProgram();
            stats.programs++;
            gl.attachShader(program, vsShader);
            gl.attachShader(program, fsShader);
            gl.linkProgram(program);

            let syncOk = true;
            if (!parallelExt) {
                syncOk = !!(gl.getShaderParameter(vsShader, gl.COMPILE_STATUS)
                    && gl.getShaderParameter(fsShader, gl.COMPILE_STATUS)
                    && gl.getProgramParameter(program, gl.LINK_STATUS));
            }
            const compileMs = nowMs() - t0;
            stats.compileMs = compileMs;
            if (!syncOk) {
                enterFallback('shader-error');
                return false;
            }
            if (compileMs > COMPILE_BUDGET_MS) {
                enterFallback('compile-budget');
                return false;
            }
            if (!parallelExt) {
                return finishProgramSetup();
            }
            return true;
        } catch (_) {
            enterFallback('init-error');
            return false;
        }
    }

    function measureOrbCss(el) {
        if (typeof el.getBoundingClientRect === 'function') {
            const r = el.getBoundingClientRect();
            if (r && (r.width > 0 || r.height > 0)) return Math.max(r.width, r.height);
        }
        if (el.offsetWidth > 0 || el.offsetHeight > 0) {
            return Math.max(el.offsetWidth || 0, el.offsetHeight || 0);
        }
        return 0;
    }

    function measureCanvasCss(canvas, orbCss) {
        if (canvas && typeof canvas.getBoundingClientRect === 'function') {
            const r = canvas.getBoundingClientRect();
            if (r && r.width > 0 && r.height > 0) return { w: r.width, h: r.height };
        }
        return { w: orbCss, h: orbCss };
    }

    function renderEntry(entry, pxW, pxH) {
        if (!gl || !programReady || !uniforms || !entry.ctx2d) return false;
        if (sharedCanvas.width < pxW) sharedCanvas.width = pxW;
        if (sharedCanvas.height < pxH) sharedCanvas.height = pxH;
        if (entry.canvas.width !== pxW || entry.canvas.height !== pxH) {
            entry.canvas.width = pxW;
            entry.canvas.height = pxH;
        }
        gl.enable(gl.SCISSOR_TEST);
        gl.viewport(0, 0, pxW, pxH);
        gl.scissor(0, 0, pxW, pxH);
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.uniform2f(uniforms.res, pxW, pxH);
        gl.uniform1f(uniforms.time, entry.time);
        gl.uniform1f(uniforms.level, entry.level);
        gl.uniform1f(uniforms.swirl, entry.swirl);
        gl.uniform1f(uniforms.ripple, entry.ripple);
        gl.uniform1f(uniforms.glow, entry.glow);
        gl.uniform1f(uniforms.dark, entry.dark);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
        stats.drawsTotal++;

        entry.ctx2d.clearRect(0, 0, pxW, pxH);
        const sy = sharedCanvas.height - pxH;
        entry.ctx2d.drawImage(sharedCanvas, 0, sy, pxW, pxH, 0, 0, pxW, pxH);
        entry.el.classList?.add?.('argyle-orb-live');
        return true;
    }

    function advanceEntry(entry, now) {
        const dt = entry.lastTick ? Math.min(0.05, Math.max(0, (now - entry.lastTick) / 1000)) : 0;
        entry.lastTick = now;
        const tg = TARGETS[entry.state] || TARGETS.idle;
        const k = 1 - Math.exp(-dt * 3.5);
        entry.swirl += (tg.swirl - entry.swirl) * k;
        entry.ripple += (tg.ripple - entry.ripple) * k;
        entry.glow += (tg.glow - entry.glow) * k;
        let lvl = 0;
        if (entry.state === 'listening' || entry.state === 'speaking') {
            lvl = entry.targetLevel !== null
                ? entry.targetLevel
                : voiceLevel((now - entry.stateStart) / 1000);
        }
        entry.level += (lvl - entry.level) * (1 - Math.exp(-dt * 12));
        entry.time += dt * (1 + 1.6 * entry.swirl);
        if (darkTarget !== null && entry.dark !== darkTarget) {
            const step = dt / DARK_EASE_S;
            entry.dark = entry.dark < darkTarget
                ? Math.min(darkTarget, entry.dark + step)
                : Math.max(darkTarget, entry.dark - step);
        }
        if (!isGlassActive(entry.state) && !isEasing(entry)) {
            entry.swirl = 0;
            entry.ripple = 0;
            entry.glow = 0;
            entry.level = 0;
        }
    }

    function recordBudget(frameMs) {
        if (budgetChecked) return;
        budgetSamples.push(frameMs);
        if (budgetSamples.length >= FRAME_BUDGET_SAMPLES) {
            budgetChecked = true;
            const sorted = budgetSamples.slice().sort((a, b) => a - b);
            const mid = Math.floor(sorted.length / 2);
            const med = sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
            if (med > FRAME_BUDGET_MS) {
                enterFallback('frame-budget');
            }
        }
    }

    function tick(now) {
        rafId = null;
        if (fallbackReason) return;
        if (isReducedMotion()) {
            enterReducedMotion();
            return;
        }
        if (isDocumentHidden() || !entries.size) return;

        pruneDisconnected(true);
        if (!entries.size) return;

        if (!gl && !initSharedGL()) return;

        if (!programReady) {
            if (parallelExt && gl && program) {
                if (!gl.getProgramParameter(program, parallelExt.COMPLETION_STATUS_KHR)) {
                    schedule();
                    return;
                }
                if (!finishProgramSetup()) return;
            } else {
                return;
            }
        }

        const tNow = typeof now === 'number' && Number.isFinite(now) ? now : nowMs();
        const dpr = currentDpr();
        const tickStart = nowMs();
        let drewThisFrame = 0;
        let needsLoop = false;

        for (const entry of entries.values()) {
            if (!entry.visible) continue;
            const orbCss = measureOrbCss(entry.el);
            if (orbCss <= 0) continue;

            const active = isGlassActive(entry.state) || isEasing(entry);
            const smallIdle = !active && orbCss < SMALL_IDLE_PX;

            // Detect resize/DPR change on small idle orbs so they redraw once at the new size
            const { pxW, pxH } = computeBackingSize(entry, orbCss, dpr);
            if (entry.drawnIdleSmall && (entry.canvas.width !== pxW || entry.canvas.height !== pxH
                || orbCss !== entry.lastOrbCss || dpr !== entry.lastDpr)) {
                entry.drawnIdleSmall = false;
            }

            if (smallIdle && entry.drawnIdleSmall) continue;

            const minFrameMs = active ? ACTIVE_FRAME_MS : IDLE_FRAME_MS;
            if (!smallIdle && entry.lastDraw > 0 && (tNow - entry.lastDraw) < minFrameMs) {
                needsLoop = true;
                continue;
            }

            advanceEntry(entry, tNow);
            if (renderEntry(entry, pxW, pxH)) {
                drewThisFrame++;
                entry.lastDraw = tNow;
                entry.lastOrbCss = orbCss;
                entry.lastDpr = dpr;
            }

            const stillActive = isGlassActive(entry.state) || isEasing(entry);
            if (!stillActive && orbCss < SMALL_IDLE_PX) {
                entry.drawnIdleSmall = true;
            } else {
                needsLoop = true;
            }
        }

        if (drewThisFrame > 0) {
            stats.framesTotal++;
            stats.lastFrameDraws = drewThisFrame;
            stats.frameTimestamps.push(tNow);
            if (stats.frameTimestamps.length > 60) stats.frameTimestamps.shift();
            recordBudget(nowMs() - tickStart);
        }

        if (needsLoop && !fallbackReason && !isDocumentHidden()) {
            if (isReducedMotion()) {
                enterReducedMotion();
            } else {
                schedule();
            }
        }
    }

    function schedule() {
        if (rafId !== null || fallbackReason || isDocumentHidden()) return;
        if (isReducedMotion()) {
            enterReducedMotion();
            return;
        }
        if (!entries.size) return;
        if (typeof requestAnimationFrame !== 'function') return;
        rafId = requestAnimationFrame(tick);
    }

    function normalizeState(state) {
        return KNOWN_STATES.has(state) ? state : 'idle';
    }

    function normalizeLevel(level) {
        if (typeof level === 'number' && Number.isFinite(level)) {
            return Math.max(0, Math.min(1, level));
        }
        return null;
    }

    function glyph() {
        return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"'
            + ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
            + '<path d="M13 10V3L4 14h7v7l9-11h-7z"/></svg>';
    }

    function attach(el) {
        if (!el) return el;
        if (charOwns(el)) {
            if (entries.has(el)) {
                const old = entries.get(el);
                unobserveEl(el);
                if (old && old.canvas) { old.canvas.width = 0; old.canvas.height = 0; }
                entries.delete(el);
                el.classList?.remove?.('argyle-orb-live');
            }
            return window.ArgyleCharacter.attach(el);
        }
        pruneDisconnected();
        bindGlobalListeners();
        markOrb(el);
        const reduced = isReducedMotion();
        if (reduced || fallbackReason) {
            const stored = readStoredState(el);
            storeState(el, stored.state);
            el.classList?.remove?.('argyle-orb-live');
            // The media change event may not have arrived yet: tear down here too.
            if (reduced) enterReducedMotion();
            return el;
        }
        if (hadReducedOrbs) restoreMountedOrbs();
        const canMount = typeof el.insertBefore === 'function' || typeof el.appendChild === 'function';
        if (!canMount || typeof document === 'undefined' || typeof document.createElement !== 'function') {
            return el;
        }
        let entry = entries.get(el);
        if (entry) {
            // Re-insert canvas behind glyph if caller replaced innerHTML
            const existing = typeof el.querySelector === 'function' ? el.querySelector('.argyle-orb-gl') : null;
            if (!existing && entry.canvas) {
                if (typeof el.insertBefore === 'function') el.insertBefore(entry.canvas, el.firstChild || null);
                else el.appendChild(entry.canvas);
            }
            observeEl(el);
            if (!dprMql) armDprWatcher();
            schedule();
            return el;
        }

        let canvas = typeof el.querySelector === 'function' ? el.querySelector('.argyle-orb-gl') : null;
        if (!canvas) {
            canvas = document.createElement('canvas');
            canvas.className = 'argyle-orb-gl';
            canvas.setAttribute('aria-hidden', 'true');
            if (typeof el.insertBefore === 'function') el.insertBefore(canvas, el.firstChild || null);
            else el.appendChild(canvas);
        }

        let ctx2d = null;
        try {
            ctx2d = typeof canvas.getContext === 'function' ? canvas.getContext('2d') : null;
        } catch (_) { ctx2d = null; }

        const stored = readStoredState(el);
        entry = {
            el,
            canvas,
            ctx2d,
            state: stored.state,
            targetLevel: stored.level,
            stateStart: nowMs(),
            time: 1.5,
            level: 0,
            swirl: 0,
            ripple: 0,
            glow: 0,
            dark: darkTarget || 0,
            lastTick: 0,
            lastDraw: 0,
            lastOrbCss: 0,
            lastDpr: 0,
            drawnIdleSmall: false,
            pendingMount: el.isConnected === false,
            visible: typeof IntersectionObserver !== 'function',
        };
        storeState(el, stored.state);
        storeLevel(el, stored.level);
        entries.set(el, entry);
        observeEl(el);
        if (entry.pendingMount && typeof queueMicrotask === 'function') {
            queueMicrotask(() => {
                if (entries.get(el) === entry) {
                    entry.pendingMount = false;
                    if (el.isConnected === false) detach(el);
                }
            });
        }
        if (!dprMql && entries.size) armDprWatcher();
        if (!isReducedMotion() && !fallbackReason) schedule();
        return el;
    }

    function setState(el, state, level) {
        if (!el) return;
        if (charOwns(el)) {
            if (entries.has(el)) {
                const old = entries.get(el);
                unobserveEl(el);
                if (old && old.canvas) { old.canvas.width = 0; old.canvas.height = 0; }
                entries.delete(el);
                el.classList?.remove?.('argyle-orb-live');
            }
            window.ArgyleCharacter.setState(el, state, level);
            return;
        }
        pruneDisconnected();
        bindGlobalListeners();
        markOrb(el);
        const norm = normalizeState(state);
        const normLvl = normalizeLevel(level);
        storeState(el, norm);
        storeLevel(el, normLvl);
        const reduced = isReducedMotion();
        if (reduced || fallbackReason) {
            // The media change event may not have arrived yet: tear down here too.
            if (reduced) enterReducedMotion();
            return;
        }
        if (hadReducedOrbs) restoreMountedOrbs();
        if (!entries.has(el)) attach(el);
        const entry = entries.get(el);
        if (!entry) return;
        const stateChanged = entry.state !== norm;
        entry.state = norm;
        entry.targetLevel = normLvl;
        if (stateChanged) {
            entry.stateStart = nowMs();
            entry.drawnIdleSmall = false;
            entry.lastTick = 0;
        }
        if (isGlassActive(norm) || isEasing(entry)) {
            entry.drawnIdleSmall = false;
            schedule();
        } else if (!entry.drawnIdleSmall) {
            schedule();
        }
    }

    function getState(el) {
        if (charOwns(el)) return window.ArgyleCharacter.getState(el);
        const entry = entries.get(el);
        if (!entry) return readStoredState(el);
        return { state: entry.state, level: entry.targetLevel };
    }

    function create({ id, label } = {}) {
        const el = document.createElement('button');
        el.type = 'button';
        el.id = id;
        el.className = 'argyle-orb';
        el.setAttribute('aria-label', label);
        el.innerHTML = glyph();
        attach(el);
        return el;
    }

    function _stats() {
        let visible = 0;
        let active = 0;
        for (const e of entries.values()) {
            if (e.visible && measureOrbCss(e.el) > 0) visible++;
            if (isGlassActive(e.state) || isEasing(e)) active++;
        }
        const ts = stats.frameTimestamps;
        let fps = 0;
        if (ts.length >= 2) {
            const span = ts[ts.length - 1] - ts[0];
            if (span > 0) fps = ((ts.length - 1) * 1000) / span;
        }
        const observed = new Set([...ioObserved, ...roObserved]);
        return {
            fallbackReason,
            reducedMotion: isReducedMotion(),
            darkTarget,
            contexts: gl ? 1 : 0,
            contextsCreated: stats.contexts,
            programs: program ? 1 : 0,
            textures: stats.textures,
            compileMs: stats.compileMs,
            drawsTotal: stats.drawsTotal,
            framesTotal: stats.framesTotal,
            lastFrameDraws: stats.lastFrameDraws,
            attachedOrbs: entries.size,
            observedTargets: observed.size,
            observedIntersection: ioObserved.size,
            observedResize: roObserved.size,
            visibleOrbs: visible,
            activeOrbs: active,
            loopRunning: rafId !== null,
            recentFps: Math.round(fps * 10) / 10,
        };
    }

    window.ArgyleOrb = { glyph, create, attach, detach, setState, getState, _stats };
})();
