/* Argyle Character (Drop) host for Argyle home and phone still slots.
 * Classic script, zero work at load time. Defers downloads until after the
 * greeting is drawn and the page is idle; manages one WebGL2 context and one
 * canvas moved between hero, compact, and listening orbs; handles reduced
 * motion stills, theme updates, slow-frame DPR step-down, context loss/restore,
 * and session/version-scoped fallback to window.ArgyleOrb. */
(function () {
    if (window.ArgyleCharacter) return;

    const FALLBACK_KEY = 'chauffeur_argyle_char_fallback';
    const VALID_STATES = new Set(['idle', 'listening', 'thinking', 'speaking', 'done', 'couldnt', 'asking']);
    const ACTIVE_STATES = new Set(['listening', 'thinking', 'speaking', 'done', 'couldnt']);
    const IDLE_FRAME_MS = 31;          // ~30 fps at rest
    const ACTIVE_FRAME_MS = 14.5;      // ~60 fps while active or easing
    const EASE_WINDOW_MS = 400;        // keep 60 fps during state blend
    const SLOW_FRAME_MS = 10;          // step pixel ratio down if median exceeds 10 ms
    const SLOW_FRAME_WINDOW = 12;
    const PR_LADDER = [3, 2, 1.5];
    const STAGE_SCALE = 1.92;          // matches .argyle-char-stage width/height: 192%

    const DEFAULT_CAMERA = { az: 11, el: 6, dist: 2.88, targetY: 0.54, fov: 30 };

    const homeOrbs = new Set();
    const stillSlots = new Set();

    let rememberedChecked = false;
    let fallbackReason = null;
    let homeOpen = false;
    let greetingReady = false;
    let covered = false;
    let activeSlot = null;
    let activeVisible = true;

    let currentState = 'idle';
    let currentLevel = null;
    let lastStateChangeAt = 0;

    let bootGen = 0;
    let bootScheduled = false;
    let bootInFlight = false;
    let bootInterrupted = false;
    let downloadFailures = 0;
    let retryOnReturn = false;
    let hadWebGL2 = false;
    let bootRafId = null;
    let bootIdleId = null;
    let bootIdleUsesTimeout = false;

    let canvas = null;
    let gl = null;
    let renderer = null;
    let scene = null;
    let camera = null;
    let THREE_REF = null;
    let CHAR_MOD = null;
    let MESH_BUF = null;
    let charInst = null;
    let ready = false;
    let contextLost = false;
    let contextLossCount = 0;
    let healthyDrawMs = 0;
    let rejectLostWarm = null;
    let intentionalDispose = false;

    let rafId = null;
    let lastTickMs = 0;
    let lastDrawMs = 0;
    let prIdx = 0;
    let currentPixelRatio = 1;
    let lastCanvasCss = 0;
    let lastCanvasPr = 0;

    let listenersBound = false;
    let darkTarget = null;
    let themeObserver = null;
    let schemeMql = null;
    let reducedMql = null;
    let io = null;
    let ro = null;
    const ioObserved = new Set();
    const roObserved = new Set();

    let slowSamples = [];
    let frameTimes = [];
    let frameTimestamps = [];
    let longestBlockMs = 0;

    function nowMs() {
        return (typeof performance !== 'undefined' && typeof performance.now === 'function')
            ? performance.now() : Date.now();
    }

    function recordBlock(ms) {
        if (Number.isFinite(ms) && ms > longestBlockMs) longestBlockMs = ms;
    }

    function getConfig() {
        const cfg = (typeof window !== 'undefined' && window.ArgyleCharacterConfig) || {};
        return cfg;
    }

    function normalizeState(state) {
        return VALID_STATES.has(state) ? state : 'idle';
    }

    function normalizeLevel(level) {
        if (typeof level === 'number' && Number.isFinite(level)) {
            return Math.max(0, Math.min(1, level));
        }
        return null;
    }

    function isHomeOrb(el) {
        if (!el || !el.classList) return false;
        return el.classList.contains('ah-orb-hero')
            || el.classList.contains('ah-orb-compact')
            || el.classList.contains('ah-orb-listening');
    }

    function isStillSlot(el) {
        if (!el) return false;
        if ((el.id || (typeof el.getAttribute === 'function' && el.getAttribute('id'))) === 'tab-argyle') return true;
        return !!(el.classList && el.classList.contains('ah-more-orb-tile'));
    }

    function checkRememberedFallback() {
        if (rememberedChecked) return !!fallbackReason;
        rememberedChecked = true;
        if (typeof localStorage === 'undefined') return false;
        try {
            const raw = localStorage.getItem(FALLBACK_KEY);
            if (!raw) return false;
            const parsed = JSON.parse(raw);
            const curVer = getConfig().version || '';
            if (parsed && parsed.v && curVer && parsed.v === curVer
                && ['no-webgl2', 'compile-failed', 'restore-failed'].includes(parsed.reason)) {
                fallbackReason = String(parsed.reason);
                return true;
            }
            // Stale failure from an earlier app version: clear it and try again.
            localStorage.removeItem(FALLBACK_KEY);
        } catch (_) {
            try { localStorage.removeItem(FALLBACK_KEY); } catch (_2) { /* ignore */ }
        }
        return false;
    }

    function rememberFallback(reason) {
        if (typeof localStorage === 'undefined') return;
        const curVer = getConfig().version || '';
        if (!curVer) return;
        try {
            localStorage.setItem(FALLBACK_KEY, JSON.stringify({ v: curVer, reason: String(reason || 'failed') }));
        } catch (_) { /* ignore quota / private mode */ }
    }

    function isDocumentHidden() {
        return typeof document !== 'undefined'
            && (document.hidden === true || document.visibilityState === 'hidden');
    }

    function isReducedMotion() {
        if (reducedMql) return !!reducedMql.matches;
        if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
            try {
                reducedMql = window.matchMedia('(prefers-reduced-motion: reduce)');
                if (reducedMql) {
                    if (typeof reducedMql.addEventListener === 'function') {
                        reducedMql.addEventListener('change', onReducedMotionChange);
                    } else if (typeof reducedMql.addListener === 'function') {
                        reducedMql.addListener(onReducedMotionChange);
                    }
                    return !!reducedMql.matches;
                }
            } catch (_) { return false; }
        }
        return false;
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

    // Mirrors argyle_orb.js dark-mode resolution exactly.
    function readPageDark() {
        const root = typeof document !== 'undefined' ? document.documentElement : null;
        const attr = name => (root && typeof root.getAttribute === 'function' ? root.getAttribute(name) : null);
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

    function stillUrl(state, dark) {
        const stills = getConfig().stills || {};
        const suffix = dark ? 'dark' : 'light';
        if (state === 'small') {
            return stills['small_' + suffix] || ('static/argyle_stills/small_' + suffix + '.webp');
        }
        const st = VALID_STATES.has(state) ? state : 'idle';
        return stills[st + '_' + suffix] || ('static/argyle_stills/' + st + '_' + suffix + '.webp');
    }

    function updateStillImage(el, state) {
        if (!el) return;
        const img = typeof el.querySelector === 'function' ? el.querySelector('.argyle-char-still-img') : null;
        if (!img) return;
        const want = stillUrl(state, (darkTarget !== null ? darkTarget : readPageDark()) === 1);
        if (img.getAttribute('src') !== want) img.src = want;
    }

    function updateAllStills() {
        const homeState = (isReducedMotion() || !ready || contextLost) ? currentState : 'idle';
        for (const el of homeOrbs) updateStillImage(el, homeState);
        for (const el of stillSlots) updateStillImage(el, 'small');
    }

    function onThemeChange() {
        const next = readPageDark();
        if (next === darkTarget) return;
        darkTarget = next;
        updateAllStills();
        if (charInst && ready && !contextLost) {
            charInst.setDark(next === 1);
            if (canRunLoop()) {
                renderFrame(0);
                scheduleLoop();
            }
        }
    }

    function bindListeners() {
        if (darkTarget === null) {
            darkTarget = readPageDark();
            const root = typeof document !== 'undefined' ? document.documentElement : null;
            if (root && typeof MutationObserver === 'function') {
                try {
                    themeObserver = new MutationObserver(onThemeChange);
                    themeObserver.observe(root, {
                        attributes: true,
                        attributeFilter: ['class', 'data-theme', 'data-panel-theme'],
                    });
                } catch (_) { themeObserver = null; }
            }
        }
        if (listenersBound) return;
        listenersBound = true;
        isReducedMotion();
        if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
            document.addEventListener('visibilitychange', () => {
                if (isDocumentHidden()) {
                    if (bootInFlight) bootInterrupted = true;
                    stopLoop();
                } else {
                    retryOnReturn = false;
                    recoverLostContext();
                    maybeScheduleBoot();
                    lastTickMs = 0;
                    if (canRunLoop()) scheduleLoop();
                }
            });
        }
        window.addEventListener('offline', () => { if (bootInFlight) bootInterrupted = true; });
    }

    function ensureIO() {
        if (io || typeof IntersectionObserver !== 'function') return io;
        io = new IntersectionObserver(list => {
            for (const item of list) {
                if (item.target === activeSlot) {
                    const vis = !!item.isIntersecting;
                    if (vis !== activeVisible) {
                        activeVisible = vis;
                        if (vis) {
                            lastTickMs = 0;
                            if (canRunLoop()) scheduleLoop();
                        } else {
                            stopLoop();
                        }
                    }
                }
            }
        });
        return io;
    }

    function ensureRO() {
        if (ro || typeof ResizeObserver !== 'function') return ro;
        ro = new ResizeObserver(list => {
            for (const item of list) {
                if (item.target === activeSlot && ready && !contextLost) {
                    if (syncCanvasSize() && canRunLoop()) {
                        renderFrame(0);
                    }
                }
            }
        });
        return ro;
    }

    function observeSlot(el) {
        if (!el) return;
        const i = ensureIO();
        if (i && !ioObserved.has(el)) {
            ioObserved.add(el);
            i.observe(el);
        }
        const r = ensureRO();
        if (r && !roObserved.has(el)) {
            roObserved.add(el);
            r.observe(el);
        }
    }

    function unobserveSlot(el) {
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

    function storeElementState(el, state, level) {
        if (!el) return;
        if (el.dataset) el.dataset.orbState = state;
        if (typeof el.setAttribute === 'function') el.setAttribute('data-orb-state', state);
        if (level === null) {
            if (el.dataset) delete el.dataset.orbLevel;
            if (typeof el.removeAttribute === 'function') el.removeAttribute('data-orb-level');
        } else {
            const s = String(level);
            if (el.dataset) el.dataset.orbLevel = s;
            if (typeof el.setAttribute === 'function') el.setAttribute('data-orb-level', s);
        }
    }

    function readElementState(el) {
        if (!el) return { state: currentState, level: currentLevel };
        let rawState = el.dataset ? el.dataset.orbState : undefined;
        if (rawState === undefined && typeof el.getAttribute === 'function') {
            rawState = el.getAttribute('data-orb-state');
        }
        let rawLevel = el.dataset ? el.dataset.orbLevel : undefined;
        if (rawLevel === undefined && typeof el.getAttribute === 'function') {
            rawLevel = el.getAttribute('data-orb-level');
        }
        const state = rawState !== undefined && rawState !== null && rawState !== ''
            ? normalizeState(rawState) : currentState;
        const parsed = (rawLevel !== undefined && rawLevel !== null && rawLevel !== '') ? Number(rawLevel) : NaN;
        const level = Number.isFinite(parsed) ? normalizeLevel(parsed) : null;
        return { state, level };
    }

    function syncListenRingLevel(el, state, level) {
        const rings = (el && typeof el.closest === 'function' && el.closest('.ah-orb-rings')) || el;
        if (!rings || !rings.style || typeof rings.style.setProperty !== 'function') return;
        if (state === 'listening') {
            const lv = level !== null ? level : 0.25;
            rings.style.setProperty('--ah-listen-level', String(lv));
        } else {
            rings.style.setProperty('--ah-listen-level', '0');
        }
    }

    function ensureHomeSlotDom(el) {
        if (!el || typeof document === 'undefined') return;
        el.classList.add('argyle-char-owned');
        let stage = typeof el.querySelector === 'function' ? el.querySelector('.argyle-char-stage') : null;
        if (!stage) {
            stage = document.createElement('span');
            stage.className = 'argyle-char-stage';
            stage.setAttribute('aria-hidden', 'true');
            const img = document.createElement('img');
            img.className = 'argyle-char-still-img';
            img.setAttribute('alt', '');
            img.setAttribute('decoding', 'async');
            img.setAttribute('aria-hidden', 'true');
            stage.appendChild(img);
            if (typeof el.insertBefore === 'function') el.insertBefore(stage, el.firstChild || null);
            else if (typeof el.appendChild === 'function') el.appendChild(stage);
        }
        updateStillImage(el, (isReducedMotion() || !ready || contextLost) ? currentState : 'idle');
    }

    function ensureStillSlotDom(el) {
        if (!el || typeof document === 'undefined') return;
        el.classList.add('argyle-char-still-slot');
        let img = typeof el.querySelector === 'function' ? el.querySelector('.argyle-char-still-img') : null;
        if (!img) {
            img = document.createElement('img');
            img.className = 'argyle-char-still-img';
            img.setAttribute('alt', '');
            img.setAttribute('decoding', 'async');
            img.setAttribute('aria-hidden', 'true');
            if (typeof el.insertBefore === 'function') el.insertBefore(img, el.firstChild || null);
            else if (typeof el.appendChild === 'function') el.appendChild(img);
        }
        updateStillImage(el, 'small');
    }

    function measureSlotCss(el) {
        if (!el) return 0;
        if (typeof el.getBoundingClientRect === 'function') {
            const r = el.getBoundingClientRect();
            if (r && (r.width > 0 || r.height > 0)) return Math.max(r.width, r.height);
        }
        if (el.offsetWidth > 0 || el.offsetHeight > 0) return Math.max(el.offsetWidth || 0, el.offsetHeight || 0);
        return 96;
    }

    function pickInitialPixelRatio() {
        const dpr = (typeof window !== 'undefined' && Number(window.devicePixelRatio)) || 1;
        prIdx = 0;
        while (prIdx < PR_LADDER.length - 1 && PR_LADDER[prIdx] > dpr) prIdx++;
        currentPixelRatio = Math.min(dpr, PR_LADDER[prIdx]);
        return currentPixelRatio;
    }

    function syncCanvasSize() {
        if (!renderer || !activeSlot) return false;
        const btnCss = measureSlotCss(activeSlot);
        if (btnCss <= 0) return false;
        const stageCss = Math.max(48, Math.round(btnCss * STAGE_SCALE));
        if (stageCss === lastCanvasCss && currentPixelRatio === lastCanvasPr) return false;
        lastCanvasCss = stageCss;
        lastCanvasPr = currentPixelRatio;
        renderer.setPixelRatio(currentPixelRatio);
        renderer.setSize(stageCss, stageCss, false);
        if (camera) {
            camera.aspect = 1;
            camera.updateProjectionMatrix();
        }
        return true;
    }

    function applyCameraPreset(camObj, preset) {
        const p = preset || DEFAULT_CAMERA;
        const az = (p.az * Math.PI) / 180;
        const el = (p.el * Math.PI) / 180;
        camObj.fov = p.fov;
        camObj.aspect = 1;
        camObj.updateProjectionMatrix();
        camObj.position.set(
            Math.sin(az) * Math.cos(el) * p.dist,
            p.targetY + Math.sin(el) * p.dist,
            Math.cos(az) * Math.cos(el) * p.dist,
        );
        camObj.lookAt(0, p.targetY, 0);
        camObj.updateMatrixWorld();
    }

    function pickVisibleHomeSlot() {
        if (activeSlot && activeSlot.isConnected !== false && !activeSlot.hidden && homeOrbs.has(activeSlot)) {
            return activeSlot;
        }
        for (const el of homeOrbs) {
            if (el.isConnected !== false && !el.hidden) return el;
        }
        for (const el of homeOrbs) {
            if (el.isConnected !== false) return el;
        }
        return null;
    }

    function mountCanvasInto(el) {
        if (!el || !canvas || !ready || contextLost || fallbackReason || isReducedMotion()) return false;
        const stage = typeof el.querySelector === 'function' ? el.querySelector('.argyle-char-stage') : null;
        if (!stage) return false;
        for (const other of homeOrbs) {
            if (other !== el) other.classList.remove('argyle-char-live');
        }
        if (canvas.parentNode !== stage) {
            stage.appendChild(canvas);
        }
        activeSlot = el;
        observeSlot(el);
        lastCanvasCss = 0; // force size sync on new slot
        syncCanvasSize();
        renderFrame(0);
        el.classList.add('argyle-char-live');
        return true;
    }

    function effectiveLevel(state, lvl, tSec) {
        if (lvl !== null) return lvl;
        if (state === 'speaking') {
            const env = Math.max(0, Math.sin(tSec * 6.3)) * (0.55 + 0.45 * Math.sin(tSec * 1.7 + 1.0));
            return Math.min(1, env * (0.7 + 0.3 * Math.abs(Math.sin(tSec * 13.0))));
        }
        if (state === 'listening') {
            return 0.16 + 0.10 * Math.sin(tSec * 3.0);
        }
        return 0;
    }

    function isActiveCadence(now) {
        return ACTIVE_STATES.has(currentState) || (now - lastStateChangeAt) < EASE_WINDOW_MS;
    }

    function canRunLoop() {
        if (!ready || !homeOpen || covered || !activeVisible || contextLost || fallbackReason) return false;
        if (isDocumentHidden() || isReducedMotion()) return false;
        if (!activeSlot || activeSlot.isConnected === false) return false;
        return true;
    }

    function stopLoop() {
        if (rafId !== null) {
            if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(rafId);
            rafId = null;
        }
    }

    function cancelPendingBoot() {
        bootScheduled = false;
        if (bootRafId !== null) {
            if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(bootRafId);
            bootRafId = null;
        }
        if (bootIdleId !== null) {
            if (bootIdleUsesTimeout) clearTimeout(bootIdleId);
            else if (typeof cancelIdleCallback === 'function') cancelIdleCallback(bootIdleId);
            bootIdleId = null;
        }
    }

    function maybeStepDownPixelRatio(frameMs) {
        slowSamples.push(frameMs);
        if (slowSamples.length < SLOW_FRAME_WINDOW) return;
        const sorted = slowSamples.slice().sort((a, b) => a - b);
        slowSamples.length = 0;
        const med = sorted[sorted.length >>> 1];
        if (med > SLOW_FRAME_MS && prIdx < PR_LADDER.length - 1) {
            prIdx++;
            const dpr = (typeof window !== 'undefined' && Number(window.devicePixelRatio)) || 1;
            const nextPr = Math.min(dpr, PR_LADDER[prIdx]);
            if (nextPr < currentPixelRatio) {
                currentPixelRatio = nextPr;
                syncCanvasSize();
            }
        }
    }

    function renderFrame(dtSec) {
        if (!renderer || !scene || !camera || !charInst || contextLost) return;
        const t0 = nowMs();
        if (dtSec > 0) {
            charInst.setLevel(effectiveLevel(currentState, currentLevel, t0 / 1000));
            charInst.update(dtSec);
        }
        renderer.render(scene, camera);
        if (contextLossCount && dtSec > 0) {
            healthyDrawMs += dtSec * 1000;
            if (healthyDrawMs >= 300000) { contextLossCount = 0; healthyDrawMs = 0; }
        }
        const elapsed = nowMs() - t0;
        recordBlock(elapsed);
        frameTimes.push(elapsed);
        if (frameTimes.length > 60) frameTimes.shift();
        frameTimestamps.push(t0);
        if (frameTimestamps.length > 60) frameTimestamps.shift();
        if (dtSec > 0) maybeStepDownPixelRatio(elapsed);
    }

    function tick(now) {
        rafId = null;
        if (!canRunLoop()) return;
        const tNow = (typeof now === 'number' && Number.isFinite(now)) ? now : nowMs();
        const minInterval = isActiveCadence(tNow) ? ACTIVE_FRAME_MS : IDLE_FRAME_MS;
        if (lastDrawMs > 0 && (tNow - lastDrawMs) < minInterval) {
            scheduleLoop();
            return;
        }
        const dt = lastTickMs > 0 ? Math.min(0.05, Math.max(0.001, (tNow - lastTickMs) / 1000)) : (1 / 60);
        lastTickMs = tNow;
        lastDrawMs = tNow;
        syncCanvasSize();
        renderFrame(dt);
        if (canRunLoop()) scheduleLoop();
    }

    function scheduleLoop() {
        if (rafId !== null || !canRunLoop()) return;
        if (typeof requestAnimationFrame !== 'function') return;
        rafId = requestAnimationFrame(tick);
    }

    function disposeRenderer() {
        stopLoop();
        ready = false;
        contextLost = false;
        const prevChar = charInst;
        const prevRenderer = renderer;
        const prevGl = gl;
        const prevCanvas = canvas;
        charInst = null;
        renderer = null;
        scene = null;
        camera = null;
        gl = null;
        canvas = null;
        lastCanvasCss = 0;
        lastCanvasPr = 0;

        intentionalDispose = true;
        try { if (prevChar) prevChar.dispose(); } catch (_) { /* ignore */ }
        try { if (prevRenderer) prevRenderer.dispose(); } catch (_) { /* ignore */ }
        if (prevGl) {
            try {
                const ext = typeof prevGl.getExtension === 'function' ? prevGl.getExtension('WEBGL_lose_context') : null;
                if (ext && typeof ext.loseContext === 'function') ext.loseContext();
            } catch (_) { /* ignore */ }
        }
        if (prevCanvas) {
            if (typeof prevCanvas.remove === 'function') prevCanvas.remove();
            prevCanvas.width = 0;
            prevCanvas.height = 0;
        }
        for (const el of homeOrbs) el.classList.remove('argyle-char-live');
    }

    function enterFallback(reason, remember = false) {
        if (fallbackReason) return;
        fallbackReason = String(reason || 'failed');
        if (remember) rememberFallback(fallbackReason);
        bootGen++;
        cancelPendingBoot();
        disposeRenderer();

        const handed = Array.from(homeOrbs);
        homeOrbs.clear();
        activeSlot = null;

        for (const el of handed) {
            unobserveSlot(el);
            el.classList.remove('argyle-char-owned', 'argyle-char-live');
            const stage = typeof el.querySelector === 'function' ? el.querySelector('.argyle-char-stage') : null;
            if (stage && typeof stage.remove === 'function') stage.remove();
            if (el.isConnected !== false && typeof window !== 'undefined' && window.ArgyleOrb) {
                window.ArgyleOrb.attach(el);
                window.ArgyleOrb.setState(el, currentState, currentLevel !== null ? currentLevel : undefined);
            }
        }
    }

    function resolveRelativeUrl(rel) {
        if (typeof URL === 'function' && typeof document !== 'undefined' && document.baseURI) {
            try { return new URL(rel, document.baseURI).href; } catch (_) { /* ignore */ }
        }
        return rel;
    }

    function dynamicImport(rel) {
        const cfg = getConfig();
        if (typeof cfg._import === 'function') return cfg._import(rel);
        const full = resolveRelativeUrl(rel);
        return import(full);
    }

    function bindContextEvents(cvs) {
        if (!cvs || typeof cvs.addEventListener !== 'function') return;
        cvs.addEventListener('webglcontextlost', e => {
            if (intentionalDispose || cvs !== canvas) return;
            noteContextLoss();
            if (rejectLostWarm) rejectLostWarm();
            if (contextLossCount === 1) {
                if (e && typeof e.preventDefault === 'function') e.preventDefault();
                return;
            }
            enterFallback('context-lost-twice');
        });
        cvs.addEventListener('webglcontextrestored', () => {
            if (intentionalDispose || cvs !== canvas || fallbackReason || isReducedMotion()) return;
            contextLost = false;
            void rebuildAfterRestore(bootGen);
        });
    }

    function noteContextLoss() {
        if (contextLost) return;
        stopLoop();
        contextLost = true;
        contextLossCount++;
        healthyDrawMs = 0;
        for (const el of homeOrbs) el.classList.remove('argyle-char-live');
        updateAllStills();
    }

    function recoverLostContext(force = false) {
        if (!contextLost && !force) return;
        bootGen++;
        cancelPendingBoot();
        disposeRenderer();
        updateAllStills();
    }

    function contextIsLost() {
        return contextLost || (gl && typeof gl.isContextLost === 'function' && gl.isContextLost());
    }

    function canRememberFailure() {
        return !bootInterrupted && !isDocumentHidden()
            && !(typeof navigator !== 'undefined' && navigator.onLine === false);
    }

    function buildFailed(reason, error) {
        if (error?.contextLoss || contextIsLost()) {
            if (!error?.contextLoss) noteContextLoss();
            if (contextLossCount >= 2) enterFallback('context-lost-twice');
            else recoverLostContext(true);
        } else if (canRememberFailure() && gl) {
            enterFallback(reason, true);
        } else {
            retryOnReturn = true;
            disposeRenderer();
            updateAllStills();
        }
    }

    async function buildAndWarmOnContext(gen) {
        const tBuild0 = nowMs();
        renderer = new THREE_REF.WebGLRenderer({
            canvas,
            context: gl,
            alpha: true,
            antialias: true,
            stencil: false,
            premultipliedAlpha: true,
        });
        renderer.setClearColor(0x000000, 0);
        renderer.outputColorSpace = THREE_REF.SRGBColorSpace;
        renderer.toneMapping = THREE_REF.NoToneMapping;

        scene = new THREE_REF.Scene();
        camera = new THREE_REF.PerspectiveCamera(30, 1, 0.05, 50);
        applyCameraPreset(camera, CHAR_MOD.HOME_CAMERA || DEFAULT_CAMERA);

        charInst = CHAR_MOD.build(THREE_REF, {
            dark: (darkTarget !== null ? darkTarget : readPageDark()) === 1,
            mesh: MESH_BUF,
        });
        const lvl = currentLevel !== null ? currentLevel : (currentState === 'speaking' ? 0.45 : (currentState === 'listening' ? 0.25 : 0));
        charInst.pose(currentState, 0, lvl);
        scene.add(charInst.root);
        recordBlock(nowMs() - tBuild0);

        pickInitialPixelRatio();
        try {
            // Some drivers never settle compileAsync after a context loss.
            const lost = new Promise((_, reject) => {
                rejectLostWarm = () => reject(Object.assign(new Error('context lost during warm'), {contextLoss: true}));
            });
            await Promise.race([charInst.warm(renderer, camera), lost]);
        } finally {
            rejectLostWarm = null;
        }

        if (gen !== bootGen || !homeOpen || isReducedMotion() || fallbackReason) {
            disposeRenderer();
            return false;
        }
        if (contextIsLost()) {
            buildFailed('compile-failed');
            return false;
        }

        ready = true;
        const slot = pickVisibleHomeSlot();
        if (slot) mountCanvasInto(slot);
        lastTickMs = 0;
        lastDrawMs = 0;
        scheduleLoop();
        return true;
    }

    async function rebuildAfterRestore(gen) {
        if (bootInFlight || !THREE_REF || !CHAR_MOD || !MESH_BUF || !canvas || !gl) return;
        bootInFlight = true;
        bootInterrupted = isDocumentHidden() || (typeof navigator !== 'undefined' && navigator.onLine === false);
        try {
            if (charInst) { try { charInst.dispose(); } catch (_) { /* ignore */ } charInst = null; }
            if (renderer) { try { renderer.dispose(); } catch (_) { /* ignore */ } renderer = null; }
            ready = false;
            await buildAndWarmOnContext(gen);
        } catch (error) {
            if (gen !== bootGen || !homeOpen || isReducedMotion()) disposeRenderer();
            else buildFailed('restore-failed', error);
        } finally {
            bootInFlight = false;
            if (gen !== bootGen) maybeScheduleBoot();
        }
    }

    async function bootCharacter(gen) {
        if (bootInFlight || ready || fallbackReason || isReducedMotion() || !homeOpen || gen !== bootGen) return;
        bootInFlight = true;
        bootInterrupted = isDocumentHidden() || (typeof navigator !== 'undefined' && navigator.onLine === false);
        try {
            // Check WebGL2 capability BEFORE downloading three.js!
            const cvs = document.createElement('canvas');
            cvs.className = 'argyle-char-canvas';
            cvs.setAttribute('aria-hidden', 'true');
            let ctx2 = null;
            try {
                ctx2 = typeof cvs.getContext === 'function' ? cvs.getContext('webgl2', {
                    alpha: true,
                    antialias: true,
                    depth: true,
                    stencil: false,
                    premultipliedAlpha: true,
                    powerPreference: 'default',
                }) : null;
            } catch (_) { ctx2 = null; }
            if (!ctx2) {
                if (canRememberFailure()) enterFallback('no-webgl2', !hadWebGL2);
                else retryOnReturn = true;
                return;
            }
            hadWebGL2 = true;
            canvas = cvs;
            gl = ctx2;
            intentionalDispose = false;
            contextLost = false;
            bindContextEvents(canvas);

            const cfg = getConfig();
            const threeUrl = cfg.threeUrl || 'static/vendor/three-r187/three.module.js';
            const threeCoreUrl = cfg.threeCoreUrl || 'static/vendor/three-r187/three.core.js';
            const moduleUrl = cfg.moduleUrl || 'static/argyle_character.js';
            const meshUrl = cfg.meshUrl || 'static/argyle_character.mesh.bin';

            let threeMod, charMod, meshBuf;
            try {
                const buffers = await Promise.all([threeUrl, threeCoreUrl, moduleUrl, meshUrl].map(async url => {
                    const response = await fetch(resolveRelativeUrl(url));
                    if (!response || !response.ok) throw new Error('character download failed');
                    return response.arrayBuffer();
                }));
                if (gen !== bootGen || !homeOpen || isReducedMotion() || fallbackReason) {
                    disposeRenderer();
                    return;
                }
                const [tMod, cMod] = await Promise.all([dynamicImport(threeUrl), dynamicImport(moduleUrl)]);
                meshBuf = buffers[3];
                threeMod = tMod;
                charMod = cMod;
            } catch (_) {
                if (gen !== bootGen || !homeOpen || isReducedMotion()) {
                    disposeRenderer();
                    return;
                }
                downloadFailures++;
                if (downloadFailures >= 3 && canRememberFailure()) enterFallback('download-failed');
                else { retryOnReturn = true; disposeRenderer(); updateAllStills(); }
                return;
            }

            if (gen !== bootGen || !homeOpen || isReducedMotion() || fallbackReason) {
                disposeRenderer();
                return;
            }

            THREE_REF = threeMod;
            CHAR_MOD = charMod;
            MESH_BUF = meshBuf;

            if (contextIsLost()) { buildFailed('compile-failed'); return; }

            try {
                await buildAndWarmOnContext(gen);
            } catch (error) {
                if (gen !== bootGen || !homeOpen || isReducedMotion()) {
                    disposeRenderer();
                    return;
                }
                buildFailed('compile-failed', error);
            }
        } finally {
            bootInFlight = false;
            // A close/reopen or reduced-motion toggle can invalidate this load
            // while the next greeting waits behind it. Keep loads serialized:
            // the stale load finishes disposal before a new one owns the canvas.
            if (gen !== bootGen) maybeScheduleBoot();
        }
    }

    function scheduleIdle(fn) {
        if (typeof requestIdleCallback === 'function') {
            bootIdleUsesTimeout = false;
            bootIdleId = requestIdleCallback(() => {
                bootIdleId = null;
                fn();
            }, { timeout: 1500 });
        } else {
            bootIdleUsesTimeout = true;
            bootIdleId = setTimeout(() => {
                bootIdleId = null;
                fn();
            }, 120);
        }
    }

    function maybeScheduleBoot() {
        if (ready || bootScheduled || bootInFlight || retryOnReturn || fallbackReason || isReducedMotion()) return;
        if (!homeOpen || !greetingReady || !homeOrbs.size) return;
        if (isDocumentHidden()) return;
        bootScheduled = true;
        const gen = bootGen;
        const afterPaint = () => {
            bootRafId = null;
            if (!homeOpen || gen !== bootGen || fallbackReason || isReducedMotion()) {
                bootScheduled = false;
                return;
            }
            scheduleIdle(() => {
                bootScheduled = false;
                if (!homeOpen || gen !== bootGen || fallbackReason || isReducedMotion()) return;
                void bootCharacter(gen);
            });
        };
        if (typeof requestAnimationFrame === 'function') {
            bootRafId = requestAnimationFrame(afterPaint);
        } else {
            afterPaint();
        }
    }

    function onReducedMotionChange() {
        if (isReducedMotion()) {
            bootGen++;
            cancelPendingBoot();
            if (ready || renderer || canvas) {
                disposeRenderer();
            }
            updateAllStills();
        } else if (!fallbackReason) {
            updateAllStills();
            if (homeOpen && greetingReady) {
                maybeScheduleBoot();
            }
        }
    }

    // -----------------------------------------------------------------------
    // Public API (used by argyle_orb.js seam and pwa_home.js lifecycle hooks)
    // -----------------------------------------------------------------------

    function owns(el) {
        if (!el) return false;
        checkRememberedFallback();
        if (isHomeOrb(el)) return !fallbackReason;
        if (isStillSlot(el)) return true;
        return false;
    }

    function attach(el) {
        if (!el) return el;
        checkRememberedFallback();
        bindListeners();
        if (isStillSlot(el)) {
            stillSlots.add(el);
            ensureStillSlotDom(el);
            return el;
        }
        if (!isHomeOrb(el) || fallbackReason) return el;
        homeOrbs.add(el);
        if (el.isConnected !== false && !el.hidden) homeOpen = true;
        ensureHomeSlotDom(el);
        const stored = readElementState(el);
        storeElementState(el, stored.state, stored.level);
        if (!activeSlot && !el.hidden) {
            activeSlot = el;
            observeSlot(el);
        }
        if (ready && !contextLost && !isReducedMotion() && el === activeSlot) {
            mountCanvasInto(el);
            scheduleLoop();
        }
        return el;
    }

    function setState(el, state, level) {
        if (!el) return;
        checkRememberedFallback();
        bindListeners();
        if (isStillSlot(el)) return;
        if (!isHomeOrb(el) || fallbackReason) return;
        if (!homeOrbs.has(el)) attach(el);
        const norm = normalizeState(state);
        const normLvl = normalizeLevel(level);
        currentState = norm;
        currentLevel = normLvl;
        lastStateChangeAt = nowMs();
        storeElementState(el, norm, normLvl);
        syncListenRingLevel(el, norm, normLvl);
        if (isReducedMotion() || !ready || contextLost) {
            updateStillImage(el, norm);
        }
        if (charInst && ready && !contextLost && !isReducedMotion()) {
            charInst.setState(norm);
            charInst.setLevel(effectiveLevel(norm, normLvl, nowMs() / 1000));
            if (canRunLoop()) scheduleLoop();
        }
    }

    function getState(el) {
        if (!el) return { state: currentState, level: currentLevel };
        return readElementState(el);
    }

    function detach(el) {
        if (!el) return;
        if (stillSlots.has(el)) {
            stillSlots.delete(el);
            el.classList.remove('argyle-char-still-slot');
            const img = typeof el.querySelector === 'function' ? el.querySelector('.argyle-char-still-img') : null;
            if (img && typeof img.remove === 'function') img.remove();
            return;
        }
        if (homeOrbs.has(el)) {
            homeOrbs.delete(el);
            unobserveSlot(el);
            el.classList.remove('argyle-char-owned', 'argyle-char-live');
            if (activeSlot === el) {
                activeSlot = null;
                if (canvas && canvas.parentNode && el.contains && el.contains(canvas)) {
                    canvas.remove();
                }
                stopLoop();
            }
        }
    }

    function onHomeOpened() {
        checkRememberedFallback();
        if (fallbackReason) return;
        bindListeners();
        homeOpen = true;
        retryOnReturn = false;
        covered = false;
        activeVisible = true;
        recoverLostContext();
        maybeScheduleBoot();
        const slot = pickVisibleHomeSlot();
        if (slot) activeSlot = slot;
        if (ready && !contextLost && !isReducedMotion() && activeSlot) {
            mountCanvasInto(activeSlot);
            lastTickMs = 0;
            scheduleLoop();
        }
    }

    function onGreetingReady() {
        checkRememberedFallback();
        if (fallbackReason) return;
        bindListeners();
        homeOpen = true;
        greetingReady = true;
        const slot = pickVisibleHomeSlot();
        if (slot && !activeSlot) {
            activeSlot = slot;
            observeSlot(slot);
        }
        if (isReducedMotion()) {
            updateAllStills();
            return;
        }
        if (ready && !contextLost && activeSlot) {
            mountCanvasInto(activeSlot);
            lastTickMs = 0;
            scheduleLoop();
            return;
        }
        maybeScheduleBoot();
    }

    function onHomeClosed() {
        homeOpen = false;
        greetingReady = false;
        covered = false;
        bootGen++;
        cancelPendingBoot();
        stopLoop();
        for (const el of homeOrbs) syncListenRingLevel(el, 'idle', 0);
    }

    function setActiveSlot(el) {
        if (!el || !isHomeOrb(el) || fallbackReason) return;
        if (!homeOrbs.has(el)) attach(el);
        activeSlot = el;
        activeVisible = el._visible !== false;
        observeSlot(el);
        if (ready && !contextLost && !isReducedMotion() && homeOpen) {
            mountCanvasInto(el);
            lastTickMs = 0;
            scheduleLoop();
        } else {
            updateStillImage(el, (isReducedMotion() || !ready || contextLost) ? currentState : 'idle');
        }
    }

    function setCovered(isCovered) {
        const next = !!isCovered;
        if (next === covered) return;
        covered = next;
        if (covered) {
            stopLoop();
        } else {
            lastTickMs = 0;
            if (canRunLoop()) scheduleLoop();
        }
    }

    function _stats() {
        let draws = 0, triangles = 0, programs = 0, textureUnits = 0;
        if (renderer && renderer.info) {
            draws = renderer.info.render ? (renderer.info.render.calls || 0) : 0;
            triangles = renderer.info.render ? (renderer.info.render.triangles || 0) : 0;
            const progs = renderer.info.programs || [];
            programs = progs.length;
            if (gl && typeof gl.getProgramParameter === 'function' && gl.ACTIVE_UNIFORMS) {
                for (const p of progs) {
                    if (!p || !p.program) continue;
                    try {
                        const uCount = gl.getProgramParameter(p.program, gl.ACTIVE_UNIFORMS);
                        let pTex = 0;
                        for (let i = 0; i < uCount; i++) {
                            const info = gl.getActiveUniform(p.program, i);
                            if (info && (info.type === gl.SAMPLER_2D || info.type === gl.SAMPLER_CUBE || info.type === gl.SAMPLER_3D)) {
                                pTex += info.size;
                            }
                        }
                        if (pTex > textureUnits) textureUnits = pTex;
                    } catch (_) { /* ignore */ }
                }
            }
        }
        const sortedFt = frameTimes.slice().sort((a, b) => a - b);
        const medianMs = sortedFt.length ? sortedFt[sortedFt.length >>> 1] : 0;
        const p95Ms = sortedFt.length ? sortedFt[Math.min(sortedFt.length - 1, Math.floor(sortedFt.length * 0.95))] : 0;
        let fps = 0;
        if (frameTimestamps.length >= 2) {
            const span = frameTimestamps[frameTimestamps.length - 1] - frameTimestamps[0];
            if (span > 0) fps = ((frameTimestamps.length - 1) * 1000) / span;
        }
        return {
            fallbackReason,
            reducedMotion: isReducedMotion(),
            homeOpen,
            greetingReady,
            covered,
            visible: activeVisible,
            ready,
            loopRunning: rafId !== null,
            state: currentState,
            level: currentLevel,
            dark: (darkTarget !== null ? darkTarget : readPageDark()) === 1,
            pixelRatio: currentPixelRatio,
            draws,
            triangles,
            programs,
            textureUnits,
            frameTimeMedianMs: Math.round(medianMs * 100) / 100,
            frameTimeP95Ms: Math.round(p95Ms * 100) / 100,
            recentFps: Math.round(fps * 10) / 10,
            longestBlockMs: Math.round(longestBlockMs * 100) / 100,
            contextLossCount,
        };
    }

    window.ArgyleCharacter = {
        owns,
        attach,
        detach,
        setState,
        getState,
        onHomeOpened,
        onGreetingReady,
        onHomeClosed,
        setActiveSlot,
        setCovered,
        _stats,
    };
})();
