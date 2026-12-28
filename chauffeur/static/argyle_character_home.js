/* Argyle Character (Drop) host for Argyle home, phone still slots, personal
 * look caching/swapping, lazy wardrobe parts loading, idle-time 16-still
 * capture, and single-renderer borrowing for the dressing editor.
 * Classic script, zero extra downloads at start for a default look. */
(function () {
    if (window.ArgyleCharacter) return;

    const FALLBACK_KEY = 'chauffeur_argyle_char_fallback';
    const LOOK_CACHE_PREFIX = 'chauffeur_argyle_look::';
    const WALL_LOOK_CACHE_KEY = 'chauffeur_argyle_wall_look';
    const VALID_STATES = new Set(['idle', 'listening', 'thinking', 'speaking', 'done', 'couldnt', 'asking']);
    const ACTIVE_STATES = new Set(['listening', 'thinking', 'speaking', 'done', 'couldnt']);
    const IDLE_FRAME_MS = 31;          // ~30 fps at rest (phone)
    const WALL_IDLE_FRAME_MS = 31;     // steady <= 30 fps at rest (wall; 2 vblanks at 60 Hz, 4 at 120 Hz)
    const WALL_SLOW_FPS_MS = 63;       // steady <= 15 fps when stepped down on slow panel (4 vblanks at 60 Hz)
    const ACTIVE_FRAME_MS = 14.5;      // ~60 fps while active or easing
    const EASE_WINDOW_MS = 400;        // keep 60 fps during state blend
    const SLOW_FRAME_MS = 10;          // step pixel ratio down if median exceeds 10 ms (phone)
    const SLOW_FRAME_WINDOW = 12;
    const PR_LADDER = [3, 2, 1.5];
    const WALL_INITIAL_PR = 2;         // tiny wall canvas: always start at 2x regardless of screen DPR; guard steps down
    const WALL_PR_LADDER = [2, 1.5, 1, 0.75];
    const WALL_BOOT_DELAY_MS = 1500;
    const WALL_LIVE_WARMUP_MS = 3000;  // ignore the first 3 s live so page load / solve bursts never demote
    const WALL_SLOW_MS = 12;           // > 12 ms median CPU draw time (second signal)
    const WALL_SLOW_GAP_RATIO = 1.35;  // median inter-frame gap > 1.35x asked cadence (41.9 ms @ 31, 19.6 @ 14.5, 85.1 @ 63)
    const WALL_SLOW_WINDOW_MS = 2000;
    const WALL_MIN_SLOW_SAMPLES = 4;
    const WALL_CONSECUTIVE_SLOW_NEEDED = 2; // require two consecutive slow windows for each step down
    const WALL_STILL_RETRY_FIRST_MS = 15 * 60 * 1000; // try live again from still after 15 min
    const WALL_STILL_RETRY_LATER_MS = 60 * 60 * 1000; // then after 60 min, then hourly (in memory only)
    const WALL_PAUSE_RECHECK_MS = 1000; // at most one periodic pause-reason recheck per second
    const CONTEXT_LOSS_WINDOW_MS = 5 * 60 * 1000; // two losses > 5 min apart do not count as two in a row
    const STAGE_SCALE = 1.92;          // matches .argyle-char-stage width/height: 192%

    const DEFAULT_CAMERA = { az: 11, el: 6, dist: 2.88, targetY: 0.54, fov: 30 };
    const SMALL_CAMERA_DEF = { az: 8, el: 5, dist: 2.18, targetY: 0.50, fov: 30 };
    const EDITOR_CAMERA = { az: 11, el: 6, dist: 3.00, targetY: 0.54, fov: 30 };
    const THUMB_CAMERAS = {
        hat:     { az: 12, el: 6, dist: 2.26, targetY: 0.65, fov: 30 },
        glasses: { az: 8,  el: 4, dist: 2.02, targetY: 0.52, fov: 30 },
        scarf:   { az: 10, el: 5, dist: 2.14, targetY: 0.43, fov: 30 },
    };
    const LOOK_HOLD_MAX_MS = 1500;
    const MAX_SESSION_PICTURES = 6;

    const DEFAULT_PLAIN_LOOK = Object.freeze({
        tint: '#8866c6',
        iris: '#8454f0',
        finish: 'clear',
        eyes: 'round',
        hat: null,
        glasses: null,
        scarf: null,
    });

    const CAPTURE_SPECS = [
        { name: 'idle_light',      size: 256, dark: false, pose: 'idle',      t: 0.00, level: 0.00, small: false },
        { name: 'idle_dark',       size: 256, dark: true,  pose: 'idle',      t: 0.00, level: 0.00, small: false },
        { name: 'listening_light', size: 256, dark: false, pose: 'listening', t: 0.40, level: 0.35, small: false },
        { name: 'listening_dark',  size: 256, dark: true,  pose: 'listening', t: 0.40, level: 0.35, small: false },
        { name: 'thinking_light',  size: 256, dark: false, pose: 'thinking',  t: 0.55, level: 0.00, small: false },
        { name: 'thinking_dark',   size: 256, dark: true,  pose: 'thinking',  t: 0.55, level: 0.00, small: false },
        { name: 'speaking_light',  size: 256, dark: false, pose: 'speaking',  t: 0.35, level: 0.48, small: false },
        { name: 'speaking_dark',   size: 256, dark: true,  pose: 'speaking',  t: 0.35, level: 0.48, small: false },
        { name: 'done_light',      size: 256, dark: false, pose: 'done',      t: 0.40, level: 0.00, small: false },
        { name: 'done_dark',       size: 256, dark: true,  pose: 'done',      t: 0.40, level: 0.00, small: false },
        { name: 'couldnt_light',   size: 256, dark: false, pose: 'couldnt',   t: 1.25, level: 0.00, small: false },
        { name: 'couldnt_dark',    size: 256, dark: true,  pose: 'couldnt',   t: 1.25, level: 0.00, small: false },
        { name: 'asking_light',    size: 256, dark: false, pose: 'asking',    t: 0.35, level: 0.00, small: false },
        { name: 'asking_dark',     size: 256, dark: true,  pose: 'asking',    t: 0.35, level: 0.00, small: false },
        { name: 'small_light',     size: 128, dark: false, pose: 'idle',      t: 0.00, level: 0.00, small: true  },
        { name: 'small_dark',      size: 128, dark: true,  pose: 'idle',      t: 0.00, level: 0.00, small: true  },
    ];

    const homeOrbs = new Set();
    const stillSlots = new Set();
    const lookListeners = new Set();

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
    let bootPromise = null;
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
    let PARTS_MOD = null;
    let partsModInFlight = null;
    let charInst = null;
    let ready = false;
    let contextLost = false;
    let contextLossCount = 0;
    let lastContextLossPerfMs = 0;
    let lastContextLossWallMs = 0;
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
    let slotSizeDirty = true;

    // Personal look & parts state
    let memberInitialized = false;
    let currentMemberId = null;
    let explicitApiBase = null;
    let lookState = null;       // { own, look, key, pictures, chosen, household, can_set_household }
    let lookFetchGen = 0;
    let lookFetchPending = false;
    let lookFetchInFlightPromise = null;
    let lookFetchInFlightMember = null;
    let lookFetchedForMember = null;
    let lookFetchHoldTimer = null;
    let lookFetchHoldExpired = false;
    let lookDenied = false;
    let lookApplying = false;
    let personalApplyGen = 0;
    let partsLoadGen = 0;
    let partsLoadInFlight = false;
    let partsRetryPending = false;
    let appliedPartsSig = '';
    let appliedPartsIdSig = '';
    let pendingPartsReq = null;
    let pendingPartsResolvers = [];
    let recolorCount = 0;
    let partsBuildCount = 0;

    // Wall panel (?panel=true) state — reuses the same host & renderer, never personal look/me
    let wallOrb = null;
    let wallCacheInitialized = false;
    let wallLookState = null;   // { look, key, pictures, chosen, description }
    let wallLookFetchPromise = null;
    let wallLookFetchGen = 0;
    let wallLookLastFetchAt = 0;
    const wallBrokenPictureKeys = new Set();
    let wallLoadFired = false;
    let wallDelayElapsed = false;
    let wallDelayTimer = null;
    let wallFpsCap = 30;
    let wallDegradedToStill = false;
    let wallWebglUnavailable = false;
    let wallWebglFailed = false;
    let wallDownloadFailed = false;
    let wallLiveSinceMs = 0;
    let wallSlowSamples = [];
    let wallSlowWindowStart = 0;
    let wallConsecutiveSlowWindows = 0;
    let wallStepReason = '';
    let wallStillRetryCount = 0;
    let wallStillRetryTimer = null;
    let wallStillRetryAtMs = 0;
    let wallStillRetryDue = false;
    let wallCachedPauseReason = null;
    let wallPauseReasonComputed = false;
    let wallLastPauseCheckMs = 0;
    let wallLastPauseReason = null;
    let wallSyncing = false;
    let wallNeedsRepaintOnResume = false;
    let wallPeriodicRecheckTimer = null;
    let wallObserversBound = false;
    let wallBodyObserver = null;
    let wallAttrObserver = null;
    let wallPerfChecked = false;
    let wallPerfEnabled = false;
    let wallPerfEl = null;
    let wallPerfSamples = [];
    let wallPerfGapSamples = [];
    let wallPerfTimestamps = [];
    let wallPerfTargetFps = 30;
    let wallPerfLastPaint = 0;

    // Offscreen capture & idle 16-still upload state
    const renderTargets = new Map();
    let offscreenSrcCanvas = null;
    let offscreenDstCanvas = null;
    let captureGen = 0;
    let captureIdleId = null;
    let captureIdleUsesTimeout = false;
    let captureBootIdleId = null;
    let captureBootIdleUsesTimeout = false;
    let captureRetryTimer = null;
    let captureActive = false;
    const capturedKeys = new Set();
    const repairedPictureKeys = new Set();
    const failedCaptureKeys = new Set();
    const sessionPictures = new Map();
    let extraCaptureQueue = []; // [{ key, look }] e.g. parent saved household look while wearing own look
    let lastPictureCaptureMs = 0;
    let lastPictureRenderMs = 0;
    let lastPictureCount = 0;

    // Editor borrow state (one renderer & one context for the whole app)
    let editorBorrowed = false;
    let editorHostEl = null;
    let editorLease = null;
    let editorRafId = null;
    let editorLastTickMs = 0;
    let editorLastDrawMs = 0;
    let editorCurrentLook = null;
    let editorMood = 'idle';
    let editorDark = null;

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
        return (typeof window !== 'undefined' && window.ArgyleCharacterConfig) || {};
    }

    function isWallOrb(el) {
        if (!el) return false;
        const id = el.id || (typeof el.getAttribute === 'function' ? el.getAttribute('id') : '');
        if (id !== 'panel-chat-orb') return false;
        if (getConfig().mode === 'wall') return true;
        const root = typeof document !== 'undefined' ? document.documentElement : null;
        return !!(root && typeof root.hasAttribute === 'function' && root.hasAttribute('data-panel'));
    }

    function isWallMode() {
        return getConfig().mode === 'wall' || !!wallOrb;
    }

    function resolveApiBase() {
        if (typeof explicitApiBase === 'string') return explicitApiBase;
        const cfg = getConfig();
        if (isWallMode()) {
            if (typeof cfg.apiBase === 'string') return cfg.apiBase;
            if (typeof window !== 'undefined' && typeof window.chfBase === 'string') return window.chfBase;
        }
        if (typeof window !== 'undefined' && typeof window.apiBase === 'string') return window.apiBase;
        try {
            if (typeof apiBase === 'string') return apiBase;
        } catch (_) { /* ReferenceError if undeclared */ }
        if (typeof cfg.apiBase === 'string') return cfg.apiBase;
        if (typeof window !== 'undefined' && typeof window.chfBase === 'string') return window.chfBase;
        if (typeof window !== 'undefined' && window.location && typeof window.location.pathname === 'string') {
            return window.location.pathname.endsWith('/') ? '../' : '';
        }
        return '';
    }

    function authUrl(url) {
        if (typeof window !== 'undefined' && typeof window.chfAuthUrl === 'function') {
            return window.chfAuthUrl(url);
        }
        return url;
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

    function cloneLook(look) {
        if (!look || typeof look !== 'object') return { ...DEFAULT_PLAIN_LOOK };
        return {
            tint: typeof look.tint === 'string' ? look.tint : DEFAULT_PLAIN_LOOK.tint,
            iris: typeof look.iris === 'string' ? look.iris : DEFAULT_PLAIN_LOOK.iris,
            finish: typeof look.finish === 'string' ? look.finish : DEFAULT_PLAIN_LOOK.finish,
            eyes: typeof look.eyes === 'string' ? look.eyes : DEFAULT_PLAIN_LOOK.eyes,
            hat: look.hat && typeof look.hat === 'object' && look.hat.id
                ? { id: String(look.hat.id), color: look.hat.color || undefined } : null,
            glasses: look.glasses && typeof look.glasses === 'object' && look.glasses.id
                ? { id: String(look.glasses.id), color: look.glasses.color || undefined } : null,
            scarf: look.scarf && typeof look.scarf === 'object' && look.scarf.id
                ? { id: String(look.scarf.id), color: look.scarf.color || undefined } : null,
        };
    }

    function lookHasWornParts(look) {
        return !!(look && (
            (look.hat && look.hat.id)
            || (look.glasses && look.glasses.id)
            || (look.scarf && look.scarf.id)
        ));
    }

    function partsSignature(look) {
        if (!lookHasWornParts(look)) return '';
        return JSON.stringify({
            hat: look.hat && look.hat.id ? { id: look.hat.id, color: look.hat.color || '' } : null,
            glasses: look.glasses && look.glasses.id ? { id: look.glasses.id, color: look.glasses.color || '' } : null,
            scarf: look.scarf && look.scarf.id ? { id: look.scarf.id, color: look.scarf.color || '' } : null,
        });
    }

    function partsIdSignature(look) {
        if (!lookHasWornParts(look)) return '';
        return [
            look.hat && look.hat.id ? String(look.hat.id) : '',
            look.glasses && look.glasses.id ? String(look.glasses.id) : '',
            look.scarf && look.scarf.id ? String(look.scarf.id) : '',
        ].join('|');
    }

    function clearLookFetchHold() {
        if (lookFetchHoldTimer !== null) {
            clearTimeout(lookFetchHoldTimer);
            lookFetchHoldTimer = null;
        }
        lookFetchHoldExpired = false;
    }

    function startLookFetchHold() {
        clearLookFetchHold();
        lookFetchHoldExpired = false;
        lookFetchHoldTimer = setTimeout(() => {
            lookFetchHoldTimer = null;
            if (lookFetchPending && !lookState) {
                lookFetchHoldExpired = true;
                updateAllStills();
                if (ready && !contextLost && !editorBorrowed && homeOpen && activeSlot
                    && !activeSlot.classList.contains('argyle-char-live')) {
                    mountCanvasInto(activeSlot);
                    if (canRunLoop()) scheduleLoop();
                }
            }
        }, LOOK_HOLD_MAX_MS);
    }

    function isHoldingForFetch() {
        return lookApplying || !!(currentMemberId && !lookState && lookFetchPending && !lookFetchHoldExpired);
    }

    function storeSessionPictures(key, pictures) {
        if (!key || !pictures) return;
        if (sessionPictures.has(key)) sessionPictures.delete(key);
        sessionPictures.set(key, pictures);
        while (sessionPictures.size > MAX_SESSION_PICTURES) {
            const oldest = sessionPictures.keys().next().value;
            sessionPictures.delete(oldest);
        }
    }

    function normalizeLookPayload(raw) {
        if (!raw || typeof raw !== 'object' || typeof raw.key !== 'string') return null;
        return {
            own: raw.own ? cloneLook(raw.own) : null,
            look: cloneLook(raw.look),
            key: String(raw.key),
            picture_key: String(raw.picture_key || raw.key),
            pictures: !!raw.pictures,
            chosen: !!raw.chosen,
            household: raw.household && typeof raw.household === 'object' ? {
                look: cloneLook(raw.household.look),
                key: String(raw.household.key || ''),
                picture_key: String(raw.household.picture_key || raw.household.key || ''),
                pictures: !!raw.household.pictures,
                chosen: !!raw.household.chosen,
                description: String(raw.household.description || ''),
            } : null,
            can_set_household: !!raw.can_set_household,
        };
    }

    function readMemberCache(memberId) {
        if (!memberId || typeof localStorage === 'undefined') return null;
        try {
            const raw = localStorage.getItem(LOOK_CACHE_PREFIX + memberId);
            if (!raw) return null;
            return normalizeLookPayload(JSON.parse(raw));
        } catch (_) {
            return null;
        }
    }

    function writeMemberCache(memberId, state) {
        if (!memberId || !state || typeof localStorage === 'undefined') return;
        try {
            localStorage.setItem(LOOK_CACHE_PREFIX + memberId, JSON.stringify(state));
        } catch (_) { /* ignore quota / private mode */ }
    }

    function initMemberFromStorage() {
        if (isWallMode()) {
            initWallFromStorage();
            return;
        }
        if (memberInitialized) return;
        memberInitialized = true;
        if (typeof localStorage === 'undefined') return;
        try {
            const storedId = localStorage.getItem('chauffeur_member_id');
            if (storedId) {
                currentMemberId = String(storedId);
                lookState = readMemberCache(currentMemberId);
                lookFetchPending = !lookState;
                if (lookFetchPending) startLookFetchHold();
                else clearLookFetchHold();
            }
        } catch (_) { /* ignore */ }
    }

    function normalizeHouseholdLookPayload(raw) {
        if (!raw || typeof raw !== 'object' || typeof raw.key !== 'string') return null;
        return {
            look: cloneLook(raw.look),
            key: String(raw.key),
            picture_key: String(raw.picture_key || ('h-' + raw.key)),
            pictures: !!raw.pictures,
            chosen: !!raw.chosen,
            description: String(raw.description || ''),
        };
    }

    function readWallCache() {
        if (typeof localStorage === 'undefined') return null;
        try {
            const raw = localStorage.getItem(WALL_LOOK_CACHE_KEY);
            if (!raw) return null;
            return normalizeHouseholdLookPayload(JSON.parse(raw));
        } catch (_) { return null; }
    }

    function writeWallCache(state) {
        if (!state || typeof localStorage === 'undefined') return;
        try {
            localStorage.setItem(WALL_LOOK_CACHE_KEY, JSON.stringify(state));
        } catch (_) { /* ignore */ }
    }

    function initWallFromStorage() {
        if (wallCacheInitialized) return;
        wallCacheInitialized = true;
        wallLookState = readWallCache();
    }

    function notifyLookListeners() {
        for (const fn of lookListeners) {
            try { fn(lookState, { memberId: currentMemberId, denied: lookDenied }); } catch (_) { /* ignore */ }
        }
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

    function canLiveCharacterRun() {
        checkRememberedFallback();
        return !fallbackReason && !isReducedMotion();
    }

    // Still capture only draws static pictures (not motion), so it can run whenever WebGL2 works,
    // even when Argyle home is closed or reduced motion is enabled.
    function canCapturePictures() {
        checkRememberedFallback();
        return !fallbackReason;
    }

    function isBusyForBackgroundCapture() {
        if (currentState === 'listening') return true;
        if (typeof window !== 'undefined' && window.ChauffeurPhoneVoice) {
            const vst = window.ChauffeurPhoneVoice.state;
            if (vst === 'starting' || vst === 'listening') return true;
        }
        if (typeof document !== 'undefined') {
            if (document.body && document.body.dataset && document.body.dataset.houseScene) return true;
            if (typeof document.getElementById === 'function'
                && (document.getElementById('house-twin-canvas') || document.getElementById('twin-canvas'))) {
                return true;
            }
        }
        if (typeof window !== 'undefined' && window.location && typeof window.location.pathname === 'string') {
            if (window.location.pathname.indexOf('/twin') !== -1) return true;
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

    function defaultStillUrl(state, dark) {
        const stills = getConfig().stills || {};
        const suffix = dark ? 'dark' : 'light';
        const base = isWallMode() ? resolveApiBase() : '';
        if (state === 'small') {
            return stills['small_' + suffix] || (base + 'static/argyle_stills/small_' + suffix + '.webp');
        }
        const st = VALID_STATES.has(state) ? state : 'idle';
        return stills[st + '_' + suffix] || (base + 'static/argyle_stills/' + st + '_' + suffix + '.webp');
    }

    function lookPictureUrl(key, state, dark) {
        const suffix = dark ? 'dark' : 'light';
        const name = state === 'small' ? ('small_' + suffix) : ((VALID_STATES.has(state) ? state : 'idle') + '_' + suffix);
        const raw = resolveApiBase() + 'api/argyle/look/pictures/' + encodeURIComponent(key) + '/' + encodeURIComponent(name) + '.webp';
        return authUrl(raw);
    }

    function stillUrl(state, dark) {
        if (isWallMode()) {
            initWallFromStorage();
            const defUrl = defaultStillUrl(state, dark);
            if (wallLookState && wallLookState.chosen) {
                if (wallLookState.pictures && wallLookState.key && !wallBrokenPictureKeys.has(wallLookState.key)) {
                    return lookPictureUrl(wallLookState.picture_key, state, dark);
                }
                // Chosen household look has no usable pictures yet: show the glass orb's still image,
                // never the plain purple character.
                return null;
            }
            return defUrl;
        }
        initMemberFromStorage();
        const defUrl = defaultStillUrl(state, dark);
        if (!currentMemberId && !lookState) {
            return defUrl;
        }
        if (lookState) {
            if (!lookState.chosen) return defUrl;
            const suffix = dark ? 'dark' : 'light';
            const picName = state === 'small'
                ? ('small_' + suffix)
                : ((VALID_STATES.has(state) ? state : 'idle') + '_' + suffix);
            if (lookState.pictures && lookState.key) {
                return lookPictureUrl(lookState.picture_key, state, dark);
            }
            if (lookState.key && sessionPictures.has(lookState.picture_key)) {
                const mem = sessionPictures.get(lookState.picture_key);
                if (mem && mem[picName]) return mem[picName];
            }
            // Custom look whose pictures are not ready yet: hold default back (show calm glass orb)
            // while WebGL2 can draw them; default pictures stand in only when WebGL2 cannot run.
            return canCapturePictures() ? null : defUrl;
        }
        // No known custom look: only an in-flight request (for at most 1.5 s) holds default back.
        if (lookFetchPending && !lookFetchHoldExpired) return null;
        return defUrl;
    }

    function onStillImageError(img) {
        if (!img) return;
        const src = (typeof img.getAttribute === 'function' ? img.getAttribute('src') : img.src) || '';
        if (src.indexOf('api/argyle/look/pictures/') === -1) return;
        if (isWallMode()) {
            if (wallLookState && wallLookState.key && src.indexOf('/' + wallLookState.picture_key + '/') !== -1) {
                wallBrokenPictureKeys.add(wallLookState.key);
                updateAllStills();
            }
            return;
        }
        if (lookState && lookState.pictures && src.indexOf('/' + lookState.picture_key + '/') !== -1) {
            if (lookState.picture_key.startsWith('h-')) {
                if (!repairedPictureKeys.has(lookState.picture_key)) {
                    repairedPictureKeys.add(lookState.picture_key);
                    capturedKeys.delete(lookState.picture_key);
                }
                if (lookState.household) lookState.household.pictures = false;
                // A child can draw a personal fallback, never publish a wall set.
                if (!lookState.can_set_household) lookState.picture_key = lookState.key;
            }
            lookState.pictures = false;
            if (currentMemberId) writeMemberCache(currentMemberId, lookState);
            updateAllStills();
            maybeSchedulePictureCapture();
        }
    }

    function updateStillImage(el, state) {
        if (!el) return;
        const img = typeof el.querySelector === 'function' ? el.querySelector('.argyle-char-still-img') : null;
        if (!img) return;
        const want = stillUrl(state, (darkTarget !== null ? darkTarget : readPageDark()) === 1);
        if (want === null) {
            img.hidden = true;
            if (typeof img.removeAttribute === 'function') img.removeAttribute('src');
            else img.src = '';
            if (el.classList && !el.classList.contains('argyle-char-calm')) el.classList.add('argyle-char-calm');
        } else {
            if (el.classList && el.classList.contains('argyle-char-calm')) el.classList.remove('argyle-char-calm');
            img.hidden = false;
            const cur = typeof img.getAttribute === 'function' ? img.getAttribute('src') : img.src;
            if (cur !== want) img.src = want;
        }
    }

    function updateAllStills() {
        const homeState = (isReducedMotion() || !ready || contextLost || (isWallMode() && wallPauseReason() !== null)) ? currentState : 'idle';
        for (const el of homeOrbs) updateStillImage(el, homeState);
        for (const el of stillSlots) updateStillImage(el, 'small');
    }

    function onThemeChange() {
        const next = readPageDark();
        if (next === darkTarget) return;
        darkTarget = next;
        updateAllStills();
        if (charInst && ready && !contextLost) {
            if (editorBorrowed) {
                if (editorDark === null) {
                    charInst.setDark(next === 1);
                    renderEditorFrame(0);
                }
            } else {
                charInst.setDark(next === 1);
                if (canRunLoop()) {
                    renderFrame(0);
                    scheduleLoop();
                } else if (isWallMode() && wallOrb && wallOrb.classList.contains('argyle-char-live')) {
                    const r = wallPauseReason();
                    if (r === 'overlay') {
                        // Canvas stays visible behind/beside an open menu: update the frozen frame without starting the loop.
                        renderFrame(0);
                    } else if (r === 'hidden' || r === 'screensaver' || r === 'chat-open') {
                        // Hidden / covered: draw 0 frames while paused, repaint immediately on resume.
                        wallNeedsRepaintOnResume = true;
                    }
                }
            }
        }
    }

    function bindListeners() {
        if (darkTarget === null) {
            darkTarget = readPageDark();
            const root = typeof document !== 'undefined' ? document.documentElement : null;
            if (root && typeof MutationObserver === 'function') {
                try {
                    themeObserver = new MutationObserver(() => {
                        onThemeChange();
                        if (isWallMode()) syncWallRunState();
                    });
                    themeObserver.observe(root, {
                        attributes: true,
                        attributeFilter: ['class', 'data-theme', 'data-panel-theme', 'data-twin-idle'],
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
                    stopEditorLoop();
                    cancelPictureCapture();
                    releaseRendererIfQuietCaptureOnly();
                    clearWallPeriodicRecheck();
                    if (isWallMode()) syncWallRunState();
                } else {
                    retryOnReturn = false;
                    if (editorBorrowed && contextLost) void recoverEditorPreview();
                    else recoverLostContext();
                    if (isWallMode()) {
                        if (wallDownloadFailed) wallDownloadFailed = false;
                        if (wallStillRetryDue) attemptWallStillRecovery();
                        syncWallRunState();
                        void refreshWallLook();
                    } else {
                        maybeScheduleBoot();
                    }
                    lastTickMs = 0;
                    if (editorBorrowed) {
                        editorLastTickMs = 0;
                        if (canRunEditorLoop()) scheduleEditorLoop();
                    } else if (canRunLoop()) {
                        scheduleLoop();
                    }
                    maybeSchedulePictureCapture();
                }
            });
            document.addEventListener('chf-server-update', () => {
                if (isWallMode() && !isDocumentHidden()) {
                    retryWallDownloadIfNeeded();
                    void refreshWallLook();
                }
            });
            document.addEventListener('chf-argyle-look', () => {
                if (isWallMode()) void refreshWallLook({ force: true });
            });
        }
        if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
            window.addEventListener('offline', () => { if (bootInFlight) bootInterrupted = true; });
            window.addEventListener('online', () => {
                failedCaptureKeys.clear();
                retryOnReturn = false;
                if (!isDocumentHidden()) {
                    if (isWallMode()) {
                        retryWallDownloadIfNeeded();
                        syncWallRunState();
                        void refreshWallLook();
                    } else {
                        maybeScheduleBoot();
                        maybeSchedulePictureCapture();
                    }
                }
            });
            window.addEventListener('resize', () => { slotSizeDirty = true; });
        }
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
                if (item.target === activeSlot && ready && !contextLost && !editorBorrowed) {
                    slotSizeDirty = true;
                    if (syncCanvasSize(true) && canRunLoop()) {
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

    function createStillImg() {
        const img = document.createElement('img');
        img.className = 'argyle-char-still-img';
        img.setAttribute('alt', '');
        img.setAttribute('decoding', 'async');
        img.setAttribute('aria-hidden', 'true');
        if (typeof img.addEventListener === 'function') {
            img.addEventListener('error', () => onStillImageError(img));
        }
        return img;
    }

    function ensureHomeSlotDom(el) {
        if (!el || typeof document === 'undefined') return;
        el.classList.add('argyle-char-owned');
        let stage = typeof el.querySelector === 'function' ? el.querySelector('.argyle-char-stage') : null;
        if (!stage) {
            stage = document.createElement('span');
            stage.className = 'argyle-char-stage';
            stage.setAttribute('aria-hidden', 'true');
            stage.appendChild(createStillImg());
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
            img = createStillImg();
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
        if (isWallMode()) {
            prIdx = 0;
            currentPixelRatio = WALL_INITIAL_PR;
            slotSizeDirty = true;
            return currentPixelRatio;
        }
        const dpr = (typeof window !== 'undefined' && Number(window.devicePixelRatio)) || 1;
        prIdx = 0;
        while (prIdx < PR_LADDER.length - 1 && PR_LADDER[prIdx] > dpr) prIdx++;
        currentPixelRatio = Math.min(dpr, PR_LADDER[prIdx]);
        slotSizeDirty = true;
        return currentPixelRatio;
    }

    function syncCanvasSize(force = false) {
        if (!renderer || !activeSlot || editorBorrowed) return false;
        if (!force && !slotSizeDirty && lastCanvasCss > 0 && currentPixelRatio === lastCanvasPr) return false;
        const stageEl = typeof activeSlot.querySelector === 'function' ? activeSlot.querySelector('.argyle-char-stage') : null;
        const measuredStage = stageEl ? measureSlotCss(stageEl) : 0;
        const btnCss = measureSlotCss(activeSlot);
        if (btnCss <= 0 && measuredStage <= 0) return false;
        slotSizeDirty = false;
        const stageCss = Math.max(48, Math.round(measuredStage > btnCss ? measuredStage : (btnCss * STAGE_SCALE)));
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
        if (!el || !canvas || !ready || contextLost || fallbackReason || isReducedMotion() || editorBorrowed) return false;
        if (isWallMode()) {
            if (wallPauseReason() !== null) return false;
        } else if (isHoldingForFetch()) {
            // If a member is set with no cached look and fetch is still within its 1.5 s hold, wait before flashing default live.
            return false;
        }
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
        applyCameraPreset(camera, (CHAR_MOD && CHAR_MOD.HOME_CAMERA) || DEFAULT_CAMERA);
        lastCanvasCss = 0; // force size sync on new slot
        slotSizeDirty = true;
        syncCanvasSize(true);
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
        if (editorBorrowed) return false;
        if (isWallMode()) {
            if (!ready || !wallOrb || wallOrb.isConnected === false || !activeVisible || contextLost) return false;
            if (wallPauseReason() !== null) return false;
            return true;
        }
        if (!ready || !homeOpen || covered || !activeVisible || contextLost || fallbackReason) return false;
        if (isDocumentHidden() || isReducedMotion()) return false;
        if (!activeSlot || activeSlot.isConnected === false) return false;
        if (isHoldingForFetch()) return false;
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
                slotSizeDirty = true;
                syncCanvasSize(true);
            }
        }
    }

    function clearWallStillRetry() {
        if (wallStillRetryTimer !== null) {
            clearTimeout(wallStillRetryTimer);
            wallStillRetryTimer = null;
        }
        wallStillRetryAtMs = 0;
        wallStillRetryDue = false;
    }

    function attemptWallStillRecovery() {
        if (!isWallMode() || !wallDegradedToStill) return;
        if (isDocumentHidden()) {
            wallStillRetryDue = true;
            return;
        }
        clearWallStillRetry();
        wallStillRetryCount++;
        wallDegradedToStill = false;
        wallFpsCap = 30;
        wallPerfTargetFps = 30;
        wallStepReason = '';
        wallConsecutiveSlowWindows = 0;
        wallSlowSamples.length = 0;
        wallSlowWindowStart = 0;
        syncWallRunState();
    }

    function scheduleWallStillRetry() {
        clearWallStillRetry();
        if (!isWallMode() || !wallDegradedToStill) return;
        const delayMs = wallStillRetryCount === 0 ? WALL_STILL_RETRY_FIRST_MS : WALL_STILL_RETRY_LATER_MS;
        wallStillRetryAtMs = nowMs() + delayMs;
        wallStillRetryTimer = setTimeout(() => {
            wallStillRetryTimer = null;
            attemptWallStillRecovery();
        }, delayMs);
    }

    function maybeStepDownWallPerf(cpuMs, gapMs, askedIntervalMs, tNow) {
        if (!isWallMode() || wallDegradedToStill) return;
        // Ignore the first 3 seconds live so page-load or solve bursts never demote.
        if (wallLiveSinceMs > 0 && (tNow - wallLiveSinceMs) < WALL_LIVE_WARMUP_MS) return;
        if (wallStillRetryCount > 0 && wallLiveSinceMs > 0 && (tNow - wallLiveSinceMs) >= 300000) {
            wallStillRetryCount = 0;
        }
        if (wallSlowWindowStart === 0) wallSlowWindowStart = tNow;
        const gapRatio = (gapMs > 0 && askedIntervalMs > 0) ? (gapMs / askedIntervalMs) : 0;
        wallSlowSamples.push({ cpu: cpuMs, gap: gapMs, ratio: gapRatio });
        if ((tNow - wallSlowWindowStart) < WALL_SLOW_WINDOW_MS || wallSlowSamples.length < WALL_MIN_SLOW_SAMPLES) return;

        const cpus = wallSlowSamples.map(s => s.cpu).sort((a, b) => a - b);
        const ratios = wallSlowSamples.filter(s => s.ratio > 0).map(s => s.ratio).sort((a, b) => a - b);
        wallSlowSamples.length = 0;
        wallSlowWindowStart = tNow;

        const medCpu = cpus[cpus.length >>> 1];
        const medRatio = ratios.length ? ratios[ratios.length >>> 1] : 0;
        const gapSlow = medRatio > WALL_SLOW_GAP_RATIO;
        const cpuSlow = medCpu > WALL_SLOW_MS;

        if (!gapSlow && !cpuSlow) {
            wallConsecutiveSlowWindows = 0;
            return;
        }
        wallConsecutiveSlowWindows++;
        if (wallConsecutiveSlowWindows < WALL_CONSECUTIVE_SLOW_NEEDED) return;
        wallConsecutiveSlowWindows = 0;

        wallStepReason = (gapSlow && cpuSlow) ? 'late frames & slow draw'
            : (gapSlow ? 'late frames' : 'slow draw');

        // Step 1: lower pixel ratio along WALL_PR_LADDER (2 -> 1.5 -> 1 -> 0.75)
        const nextPr = WALL_PR_LADDER.find(v => v < currentPixelRatio - 1e-6);
        if (nextPr !== undefined) {
            currentPixelRatio = nextPr;
            slotSizeDirty = true;
            syncCanvasSize(true);
            updateWallPerfReadout(true, tNow);
            return;
        }
        // Step 2: cap frame rate to 15 fps
        if (wallFpsCap > 15) {
            wallFpsCap = 15;
            wallPerfTargetFps = 15;
            updateWallPerfReadout(true, tNow);
            return;
        }
        // Step 3: switch to still and schedule recovery (15m, then 60m, then hourly; nothing stored)
        wallDegradedToStill = true;
        bootGen++;
        cancelPendingBoot();
        disposeRenderer();
        refreshWallPauseReason();
        updateAllStills();
        scheduleWallStillRetry();
        updateWallPerfReadout(true, tNow);
    }

    function renderFrame(dtSec, frameMeta) {
        if (!renderer || !scene || !camera || !charInst || contextLost || editorBorrowed) return;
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
        if (!isWallMode() || wallPerfEnabled) {
            frameTimes.push(elapsed);
            if (frameTimes.length > 60) frameTimes.shift();
            frameTimestamps.push(t0);
            if (frameTimestamps.length > 60) frameTimestamps.shift();
        }
        if (isWallMode()) {
            const gapMs = (frameMeta && frameMeta.gapMs > 0) ? frameMeta.gapMs : 0;
            const askedMs = (frameMeta && frameMeta.askedIntervalMs > 0) ? frameMeta.askedIntervalMs : WALL_IDLE_FRAME_MS;
            if (wallPerfEnabled && dtSec > 0) {
                wallPerfSamples.push(elapsed);
                if (wallPerfSamples.length > 60) wallPerfSamples.shift();
                if (gapMs > 0) {
                    wallPerfGapSamples.push(gapMs);
                    if (wallPerfGapSamples.length > 60) wallPerfGapSamples.shift();
                }
                wallPerfTimestamps.push(t0);
                if (wallPerfTimestamps.length > 60) wallPerfTimestamps.shift();
                updateWallPerfReadout(false, t0);
            }
            if (dtSec > 0) maybeStepDownWallPerf(elapsed, gapMs, askedMs, t0);
        } else if (dtSec > 0) {
            maybeStepDownPixelRatio(elapsed);
        }
    }

    function tick(now) {
        rafId = null;
        if (isWallMode()) {
            // Read the cached pause reason only — zero DOM queries or layout per frame.
            if (wallPauseReason() !== null) return;
        }
        if (!canRunLoop()) return;
        const tNow = (typeof now === 'number' && Number.isFinite(now)) ? now : nowMs();
        let minInterval;
        let targetFps = 30;
        if (isWallMode()) {
            if (wallFpsCap <= 15) { minInterval = WALL_SLOW_FPS_MS; targetFps = 15; }
            else if (isActiveCadence(tNow)) { minInterval = ACTIVE_FRAME_MS; targetFps = 60; }
            else { minInterval = WALL_IDLE_FRAME_MS; targetFps = 30; }
            wallPerfTargetFps = targetFps;
        } else {
            minInterval = isActiveCadence(tNow) ? ACTIVE_FRAME_MS : IDLE_FRAME_MS;
        }
        if (lastDrawMs > 0 && (tNow - lastDrawMs) < minInterval) {
            scheduleLoop();
            return;
        }
        const gapMs = lastDrawMs > 0 ? Math.max(0, tNow - lastDrawMs) : 0;
        const dt = lastTickMs > 0 ? Math.min(0.05, Math.max(0.001, (tNow - lastTickMs) / 1000)) : (1 / 60);
        lastTickMs = tNow;
        lastDrawMs = tNow;
        syncCanvasSize();
        renderFrame(dt, { gapMs, askedIntervalMs: minInterval, targetFps });
        if (canRunLoop()) scheduleLoop();
    }

    function scheduleLoop() {
        if (rafId !== null || !canRunLoop()) return;
        if (typeof requestAnimationFrame !== 'function') return;
        rafId = requestAnimationFrame(tick);
    }

    function disposeRenderTargets() {
        for (const rt of renderTargets.values()) {
            try { rt.dispose(); } catch (_) { /* ignore */ }
        }
        renderTargets.clear();
    }

    // Single owner for superseding any in-flight parts download/build (member change,
    // renderer dispose, context loss, or undressing): advances the generation, clears the
    // in-flight flag and queued request, and settles every waiting promise.
    function supersedePartsLoad(settleValue = false) {
        partsLoadGen++;
        partsLoadInFlight = false;
        pendingPartsReq = null;
        const waiters = pendingPartsResolvers.splice(0);
        for (const r of waiters) r(!!settleValue);
    }

    function disposeRenderer() {
        stopLoop();
        stopEditorLoop();
        cancelPictureCapture();
        disposeRenderTargets();
        ready = false;
        contextLost = false;
        appliedPartsSig = '';
        appliedPartsIdSig = '';
        supersedePartsLoad(false);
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
        editorLease?.onAvailabilityChange?.(false);
        if (remember) rememberFallback(fallbackReason);
        bootGen++;
        cancelPendingBoot();
        disposeRenderer();

        const handed = Array.from(homeOrbs);
        homeOrbs.clear();
        activeSlot = null;

        for (const el of handed) {
            unobserveSlot(el);
            el.classList.remove('argyle-char-owned', 'argyle-char-live', 'argyle-char-calm');
            const stage = typeof el.querySelector === 'function' ? el.querySelector('.argyle-char-stage') : null;
            if (stage && typeof stage.remove === 'function') stage.remove();
            if (el.isConnected !== false && typeof window !== 'undefined' && window.ArgyleOrb) {
                window.ArgyleOrb.attach(el);
                window.ArgyleOrb.setState(el, currentState, currentLevel !== null ? currentLevel : undefined);
            }
        }
        // Still slots (tab bar, More tile) fall back to default pictures if custom pictures aren't on the server.
        updateAllStills();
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

    function partFileUrl(name) {
        const cfg = getConfig();
        const mapped = cfg.partFiles && cfg.partFiles[name];
        const base = isWallMode() ? resolveApiBase() : '';
        return resolveRelativeUrl(mapped || (base + 'static/argyle_parts/' + name));
    }

    // Fetch argyle_parts.js before import(): Chromium never repeats a failed import.
    async function ensurePartsModule() {
        if (PARTS_MOD) return PARTS_MOD;
        if (partsModInFlight) return partsModInFlight;
        const cfg = getConfig();
        const partsUrl = cfg.partsUrl || 'static/argyle_parts.js';
        partsModInFlight = (async () => {
            const resp = await fetch(resolveRelativeUrl(partsUrl));
            if (!resp || !resp.ok) {
                throw new Error('Argyle parts download failed');
            }
            if (typeof resp.arrayBuffer === 'function') {
                await resp.arrayBuffer();
            } else if (typeof resp.text === 'function') {
                await resp.text();
            }
            const mod = await dynamicImport(partsUrl);
            if (!mod || typeof mod.loadParts !== 'function') {
                throw new Error('Argyle parts module invalid');
            }
            PARTS_MOD = mod;
            return PARTS_MOD;
        })();
        try {
            return await partsModInFlight;
        } finally {
            partsModInFlight = null;
        }
    }

    function canRenderStaticWallOverlay() {
        return isWallMode() && wallPauseReason() === 'overlay' && wallOrb && wallOrb.classList.contains('argyle-char-live');
    }

    async function applyLookToCharacter(look, { forEditor = false, renderNow = true } = {}) {
        if (!charInst || contextLost) return false;
        const target = cloneLook(look);
        if (typeof charInst.setLook === 'function') {
            charInst.setLook({
                tint: target.tint,
                iris: target.iris,
                finish: target.finish,
                eyes: target.eyes,
            });
        }
        const sig = partsSignature(target);
        const idSig = partsIdSignature(target);
        if (!sig) {
            supersedePartsLoad(false);
            partsRetryPending = false;
            if (appliedPartsSig !== '' && typeof charInst.setParts === 'function') {
                charInst.setParts(null);
            }
            appliedPartsSig = '';
            appliedPartsIdSig = '';
            if (renderNow) {
                if (forEditor) renderEditorFrame(0);
                else if (canRunLoop() || canRenderStaticWallOverlay()) renderFrame(0);
            }
            return true;
        }
        if (sig === appliedPartsSig && !partsLoadInFlight) {
            partsRetryPending = false;
            if (renderNow) {
                if (forEditor) renderEditorFrame(0);
                else if (canRunLoop() || canRenderStaticWallOverlay()) renderFrame(0);
            }
            return true;
        }
        // Fast path: when only worn-part colour(s) changed, recolour existing vertex buffer in place
        // (zero fetch, zero mesh rebuild, zero shader recompile).
        if (!partsLoadInFlight && idSig === appliedPartsIdSig) {
            const curParts = typeof charInst.getParts === 'function' ? charInst.getParts() : null;
            if (curParts && typeof curParts.recolor === 'function' && curParts.recolor(target)) {
                appliedPartsSig = sig;
                partsRetryPending = false;
                recolorCount++;
                if (renderNow) {
                    if (forEditor) renderEditorFrame(0);
                    else if (canRunLoop() || canRenderStaticWallOverlay()) renderFrame(0);
                }
                return true;
            }
        }
        // Coalesce concurrent requests: at most ONE loadParts build in flight with the latest look queued next.
        if (partsLoadInFlight) {
            pendingPartsReq = { look: target, forEditor, renderNow };
            if (renderNow) {
                if (forEditor) renderEditorFrame(0);
                else if (canRunLoop() || canRenderStaticWallOverlay()) renderFrame(0);
            }
            return new Promise(resolve => { pendingPartsResolvers.push(resolve); });
        }

        const myGen = ++partsLoadGen;
        partsLoadInFlight = true;
        let ok = false;
        try {
            const pMod = await ensurePartsModule();
            if (myGen !== partsLoadGen || !charInst || contextLost) return false;
            partsBuildCount++;
            const partsObj = await pMod.loadParts(THREE_REF, target, null, { url: partFileUrl });
            if (myGen !== partsLoadGen || !charInst || contextLost) {
                try { if (partsObj && typeof partsObj.dispose === 'function') partsObj.dispose(); } catch (_) { /* ignore */ }
                return false;
            }
            if (typeof charInst.setParts === 'function') {
                charInst.setParts(partsObj);
            }
            appliedPartsSig = sig;
            appliedPartsIdSig = idSig;
            partsRetryPending = false;
            if (partsObj && partsObj.mesh && renderer && camera && typeof renderer.compileAsync === 'function') {
                try { await renderer.compileAsync(partsObj.mesh, camera); } catch (_) { /* ignore */ }
            }
            if (myGen !== partsLoadGen || !charInst || contextLost) return false;
            ok = true;
            if (renderNow) {
                if (forEditor) renderEditorFrame(0);
                else if (canRunLoop() || canRenderStaticWallOverlay()) renderFrame(0);
            }
        } catch (_) {
            if (myGen === partsLoadGen) {
                if (appliedPartsSig !== '' && charInst && typeof charInst.setParts === 'function') {
                    try { charInst.setParts(null); } catch (_2) { /* ignore */ }
                }
                appliedPartsSig = '';
                appliedPartsIdSig = '';
                // Never remember parts failure as broken; retry on next home open.
                partsRetryPending = true;
                if (renderNow) {
                    if (forEditor) renderEditorFrame(0);
                    else if (canRunLoop() || canRenderStaticWallOverlay()) renderFrame(0);
                }
            }
        } finally {
            if (myGen === partsLoadGen) {
                partsLoadInFlight = false;
                const nextReq = pendingPartsReq;
                pendingPartsReq = null;
                if (nextReq && charInst && !contextLost) {
                    const nextResolvers = pendingPartsResolvers.splice(0);
                    void applyLookToCharacter(nextReq.look, {
                        forEditor: nextReq.forEditor,
                        renderNow: nextReq.renderNow,
                    }).then(res => {
                        for (const r of nextResolvers) r(res);
                    });
                } else {
                    for (const r of pendingPartsResolvers.splice(0)) r(ok);
                }
            }
        }
        return ok;
    }

    // -----------------------------------------------------------------------
    // Offscreen PNG rendering on the ONE shared renderer (zero flicker!)
    // -----------------------------------------------------------------------

    function getOrCreateRenderTarget(rtSize) {
        if (!THREE_REF || typeof THREE_REF.WebGLRenderTarget !== 'function') return null;
        if (renderTargets.has(rtSize)) return renderTargets.get(rtSize);
        const maxSamples = (renderer && renderer.capabilities && typeof renderer.capabilities.maxSamples === 'number')
            ? renderer.capabilities.maxSamples : 4;
        const samples = Math.min(4, Math.max(0, maxSamples));
        const rt = new THREE_REF.WebGLRenderTarget(rtSize, rtSize, {
            format: THREE_REF.RGBAFormat,
            type: THREE_REF.UnsignedByteType,
            depthBuffer: true,
            stencilBuffer: false,
            samples,
        });
        renderTargets.set(rtSize, rt);
        return rt;
    }

    function encodePixelsToPngDataUrl(pixels, srcSize, dstSize) {
        if (typeof document === 'undefined') return null;
        if (!offscreenSrcCanvas) offscreenSrcCanvas = document.createElement('canvas');
        if (offscreenSrcCanvas.width !== srcSize || offscreenSrcCanvas.height !== srcSize) {
            offscreenSrcCanvas.width = srcSize;
            offscreenSrcCanvas.height = srcSize;
        }
        const srcCtx = typeof offscreenSrcCanvas.getContext === 'function' ? offscreenSrcCanvas.getContext('2d') : null;
        if (!srcCtx || typeof srcCtx.createImageData !== 'function') {
            return typeof offscreenSrcCanvas.toDataURL === 'function' ? offscreenSrcCanvas.toDataURL('image/png') : null;
        }
        const imgData = srcCtx.createImageData(srcSize, srcSize);
        const out = imgData.data;
        const rowStride = srcSize * 4;
        for (let y = 0; y < srcSize; y++) {
            const srcRow = (srcSize - 1 - y) * rowStride;
            const dstRow = y * rowStride;
            for (let x = 0; x < rowStride; x += 4) {
                const a = pixels[srcRow + x + 3];
                if (a === 0) {
                    out[dstRow + x] = 0;
                    out[dstRow + x + 1] = 0;
                    out[dstRow + x + 2] = 0;
                    out[dstRow + x + 3] = 0;
                } else if (a === 255) {
                    out[dstRow + x] = pixels[srcRow + x];
                    out[dstRow + x + 1] = pixels[srcRow + x + 1];
                    out[dstRow + x + 2] = pixels[srcRow + x + 2];
                    out[dstRow + x + 3] = 255;
                } else {
                    const inv = 255 / a;
                    out[dstRow + x] = Math.min(255, Math.round(pixels[srcRow + x] * inv));
                    out[dstRow + x + 1] = Math.min(255, Math.round(pixels[srcRow + x + 1] * inv));
                    out[dstRow + x + 2] = Math.min(255, Math.round(pixels[srcRow + x + 2] * inv));
                    out[dstRow + x + 3] = a;
                }
            }
        }
        srcCtx.putImageData(imgData, 0, 0);
        if (srcSize === dstSize) {
            return offscreenSrcCanvas.toDataURL('image/png');
        }
        if (!offscreenDstCanvas) offscreenDstCanvas = document.createElement('canvas');
        if (offscreenDstCanvas.width !== dstSize || offscreenDstCanvas.height !== dstSize) {
            offscreenDstCanvas.width = dstSize;
            offscreenDstCanvas.height = dstSize;
        }
        const dstCtx = offscreenDstCanvas.getContext('2d');
        dstCtx.clearRect(0, 0, dstSize, dstSize);
        dstCtx.imageSmoothingEnabled = true;
        dstCtx.imageSmoothingQuality = 'high';
        dstCtx.drawImage(offscreenSrcCanvas, 0, 0, srcSize, srcSize, 0, 0, dstSize, dstSize);
        return offscreenDstCanvas.toDataURL('image/png');
    }

    async function renderOffscreenPng({ size, dark, pose, t, level, small, hideGround = false, cameraPreset, supersample = 1, overrideLook = null, overrideParts = undefined }) {
        if (!renderer || !scene || !camera || !charInst || contextLost) return null;
        const snap = typeof charInst.snapshotState === 'function' ? charInst.snapshotState() : null;
        const prevDark = (darkTarget !== null ? darkTarget : readPageDark()) === 1;
        const prevCamPos = camera.position ? camera.position.clone() : null;
        const prevCamQuat = camera.quaternion ? camera.quaternion.clone() : null;
        const prevFov = camera.fov;
        const prevAspect = camera.aspect;
        const prevTarget = typeof renderer.getRenderTarget === 'function' ? renderer.getRenderTarget() : null;

        const gMesh = charInst.root && typeof charInst.root.getObjectByName === 'function'
            ? charInst.root.getObjectByName('ground_contact') : null;
        const prevGroundVis = gMesh ? gMesh.visible : true;
        const prevLiveLook = overrideLook ? cloneLook(editorBorrowed ? editorCurrentLook : (lookState && lookState.look)) : null;
        const prevLiveParts = overrideParts !== undefined && typeof charInst.getParts === 'function' ? charInst.getParts() : undefined;

        const rtSize = (supersample > 1 && size <= 256) ? size * supersample : size;
        const rt = getOrCreateRenderTarget(rtSize);

        let dataUrl = null;
        let pixels = null;
        let useAsyncRead = false;
        const tSync0 = nowMs();
        try {
            if (overrideLook && typeof charInst.setLook === 'function') {
                charInst.setLook({ tint: overrideLook.tint, iris: overrideLook.iris, finish: overrideLook.finish, eyes: overrideLook.eyes });
            }
            if (overrideParts !== undefined && typeof charInst.setParts === 'function') {
                charInst.setParts(overrideParts, { disposePrevious: false });
            }
            const cam = cameraPreset || (small
                ? ((CHAR_MOD && CHAR_MOD.SMALL_CAMERA) || SMALL_CAMERA_DEF)
                : ((CHAR_MOD && CHAR_MOD.HOME_CAMERA) || DEFAULT_CAMERA));
            applyCameraPreset(camera, cam);
            charInst.setDark(!!dark);
            if (gMesh) gMesh.visible = !(small || hideGround);
            charInst.pose(pose || 'idle', t || 0, level || 0);

            if (rt && typeof renderer.setRenderTarget === 'function'
                && (typeof renderer.readRenderTargetPixelsAsync === 'function' || typeof renderer.readRenderTargetPixels === 'function')) {
                renderer.setRenderTarget(rt);
                renderer.setClearColor(0x000000, 0);
                if (typeof renderer.clear === 'function') renderer.clear(true, true, true);
                renderer.render(scene, camera);
                // Switch render target BEFORE reading so Three.js resolves the multisampled (samples: 4) FBO.
                renderer.setRenderTarget(prevTarget);
                pixels = new Uint8Array(rtSize * rtSize * 4);
                if (typeof renderer.readRenderTargetPixelsAsync === 'function') {
                    useAsyncRead = true;
                } else {
                    renderer.readRenderTargetPixels(rt, 0, 0, rtSize, rtSize, pixels);
                }
            } else {
                // Minimal test-stub fallback (no WebGLRenderTarget in mock)
                renderer.render(scene, camera);
                if (canvas && typeof canvas.toDataURL === 'function') {
                    dataUrl = canvas.toDataURL('image/png');
                }
            }
        } finally {
            if (typeof renderer.setRenderTarget === 'function') {
                try { renderer.setRenderTarget(prevTarget); } catch (_) { /* ignore */ }
            }
            if (prevLiveLook && typeof charInst.setLook === 'function') {
                charInst.setLook({ tint: prevLiveLook.tint, iris: prevLiveLook.iris, finish: prevLiveLook.finish, eyes: prevLiveLook.eyes });
            }
            if (prevLiveParts !== undefined && typeof charInst.setParts === 'function') {
                charInst.setParts(prevLiveParts, { disposePrevious: false });
            }
            if (prevCamPos && camera.position) camera.position.copy(prevCamPos);
            if (prevCamQuat && camera.quaternion) camera.quaternion.copy(prevCamQuat);
            if (prevFov !== undefined) camera.fov = prevFov;
            if (prevAspect !== undefined) camera.aspect = prevAspect;
            if (typeof camera.updateProjectionMatrix === 'function') camera.updateProjectionMatrix();
            if (typeof camera.updateMatrixWorld === 'function') camera.updateMatrixWorld();
            if (snap && typeof charInst.restoreState === 'function') {
                charInst.restoreState(snap);
            } else {
                if (gMesh) gMesh.visible = prevGroundVis;
                charInst.setDark(prevDark);
                charInst.pose(currentState, 0, currentLevel || 0);
            }
        }
        recordBlock(nowMs() - tSync0);

        if (useAsyncRead && pixels) {
            try {
                await renderer.readRenderTargetPixelsAsync(rt, 0, 0, rtSize, rtSize, pixels);
            } catch (_) {
                if (!renderer || contextLost) return null;
                try { renderer.readRenderTargetPixels(rt, 0, 0, rtSize, rtSize, pixels); } catch (_2) { return null; }
            }
            if (!renderer || contextLost) return null;
        }
        if (pixels) {
            const tEnc0 = nowMs();
            dataUrl = encodePixelsToPngDataUrl(pixels, rtSize, size);
            recordBlock(nowMs() - tEnc0);
        }
        return dataUrl;
    }

    // -----------------------------------------------------------------------
    // Idle-time 16-picture capture & upload
    // -----------------------------------------------------------------------

    function clearCaptureRetryTimer() {
        if (captureRetryTimer !== null) {
            clearTimeout(captureRetryTimer);
            captureRetryTimer = null;
        }
    }

    function scheduleCaptureRetryWhenFree() {
        if (isWallMode() || captureRetryTimer !== null || fallbackReason || editorBorrowed) return;
        if (isDocumentHidden() || !currentMemberId || !nextCaptureJob()) return;
        captureRetryTimer = setTimeout(() => {
            captureRetryTimer = null;
            if (isWallMode() || fallbackReason || editorBorrowed || isDocumentHidden() || !currentMemberId) return;
            if (!nextCaptureJob()) return;
            if (isBusyForBackgroundCapture()) {
                scheduleCaptureRetryWhenFree();
                return;
            }
            maybeSchedulePictureCapture();
        }, 1200);
    }

    function cancelPictureCapture() {
        captureGen++;
        captureActive = false;
        clearCaptureRetryTimer();
        if (captureIdleId !== null) {
            if (captureIdleUsesTimeout) clearTimeout(captureIdleId);
            else if (typeof cancelIdleCallback === 'function') cancelIdleCallback(captureIdleId);
            captureIdleId = null;
        }
        if (captureBootIdleId !== null) {
            if (captureBootIdleUsesTimeout) clearTimeout(captureBootIdleId);
            else if (typeof cancelIdleCallback === 'function') cancelIdleCallback(captureBootIdleId);
            captureBootIdleId = null;
        }
    }

    function scheduleCaptureSlice(fn) {
        if (typeof requestIdleCallback === 'function') {
            captureIdleUsesTimeout = false;
            captureIdleId = requestIdleCallback(() => {
                captureIdleId = null;
                fn();
            }, { timeout: 1500 });
        } else {
            captureIdleUsesTimeout = true;
            captureIdleId = setTimeout(() => {
                captureIdleId = null;
                fn();
            }, 32);
        }
    }

    function nextCaptureJob() {
        const hh = lookState && lookState.household;
        if (lookState && lookState.can_set_household && hh && hh.chosen && !hh.pictures && hh.picture_key.startsWith('h-')
            && hh.picture_key && !capturedKeys.has(hh.picture_key) && !failedCaptureKeys.has(hh.picture_key)
            && !extraCaptureQueue.some(j => j.key === hh.picture_key)) {
            extraCaptureQueue.push({ key: hh.picture_key, look: hh.look });
        }
        while (extraCaptureQueue.length) {
            const job = extraCaptureQueue[0];
            if (!job || !job.key || capturedKeys.has(job.key) || failedCaptureKeys.has(job.key)
                || (job.key.startsWith('h-') && !(lookState && lookState.can_set_household))) {
                extraCaptureQueue.shift();
                continue;
            }
            return { key: job.key, look: job.look, isExtra: true };
        }
        if (lookState && lookState.chosen && !lookState.pictures && lookState.key
            && (!lookState.picture_key.startsWith('h-') || lookState.can_set_household)
            && !capturedKeys.has(lookState.picture_key) && !failedCaptureKeys.has(lookState.picture_key)) {
            return { key: lookState.picture_key, look: lookState.look, isExtra: false };
        }
        return null;
    }

    function queuePictureCapture(key, look) {
        if (!key || !look || capturedKeys.has(key) || failedCaptureKeys.has(key)) return;
        if (!extraCaptureQueue.some(j => j.key === key)) {
            extraCaptureQueue.push({ key: String(key), look: cloneLook(look) });
        }
        maybeSchedulePictureCapture();
    }

    function releaseRendererIfQuietCaptureOnly() {
        if (isWallMode()) return;
        if (!editorBorrowed && ready && (!homeOpen || isReducedMotion())) {
            disposeRenderer();
            updateAllStills();
        }
    }

    function uploadCapturedPictures(job, pictures, uploadGen) {
        const uploadMember = currentMemberId;
        return fetch(resolveApiBase() + 'api/argyle/look/pictures', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ key: job.key.startsWith('h-') ? job.key.slice(2) : job.key,
                scope: job.key.startsWith('h-') ? 'household' : 'me', pictures }),
        }).then(res => {
            if (uploadMember !== currentMemberId) return;
            if (res && res.ok) {
                capturedKeys.add(job.key);
                sessionPictures.delete(job.key);
                extraCaptureQueue = extraCaptureQueue.filter(j => j.key !== job.key);
                if (uploadMember === currentMemberId && lookState) {
                    let changed = false;
                    if (lookState.picture_key === job.key) {
                        lookState.pictures = true;
                        changed = true;
                    }
                    if (lookState.household && lookState.household.picture_key === job.key) {
                        lookState.household.pictures = true;
                        if (!lookState.own && lookState.key === lookState.household.key) {
                            lookState.picture_key = job.key;
                            lookState.pictures = true;
                        }
                        changed = true;
                    }
                    if (changed) {
                        writeMemberCache(currentMemberId, lookState);
                        updateAllStills();
                        notifyLookListeners();
                    }
                }
            } else if (uploadGen === captureGen) {
                failedCaptureKeys.add(job.key);
            }
        }).catch(() => {
            if (uploadGen === captureGen) failedCaptureKeys.add(job.key);
        });
    }

    function scheduleBackgroundCaptureBoot() {
        if (captureBootIdleId !== null || bootInFlight || ready || editorBorrowed || fallbackReason) return;
        if (isDocumentHidden() || isBusyForBackgroundCapture()) return;
        const runBoot = () => {
            captureBootIdleId = null;
            if (editorBorrowed || ready || bootInFlight || fallbackReason || isDocumentHidden() || isBusyForBackgroundCapture()) return;
            const job = nextCaptureJob();
            if (!job || sessionPictures.has(job.key)) {
                if (job && sessionPictures.has(job.key)) maybeSchedulePictureCapture();
                return;
            }
            const gen = ++bootGen;
            void bootCharacter(gen, { forCapture: true }).then(ok => {
                if (ok && !editorBorrowed) maybeSchedulePictureCapture();
            });
        };
        if (typeof requestIdleCallback === 'function') {
            captureBootIdleUsesTimeout = false;
            captureBootIdleId = requestIdleCallback(runBoot, { timeout: 1500 });
        } else {
            captureBootIdleUsesTimeout = true;
            captureBootIdleId = setTimeout(runBoot, 120);
        }
    }

    function maybeSchedulePictureCapture() {
        if (isWallMode()) return;
        if (captureActive || editorBorrowed || fallbackReason) return;
        if (isDocumentHidden() || !currentMemberId) return;
        if (partsLoadInFlight || partsRetryPending) return;
        const job = nextCaptureJob();
        if (!job) {
            clearCaptureRetryTimer();
            releaseRendererIfQuietCaptureOnly();
            return;
        }
        if (isBusyForBackgroundCapture()) {
            releaseRendererIfQuietCaptureOnly();
            scheduleCaptureRetryWhenFree();
            return;
        }
        clearCaptureRetryTimer();
        // If we already drew the 16 pictures this session (e.g. retrying after a failed upload),
        // upload directly without needing to boot WebGL2 again.
        if (sessionPictures.has(job.key)) {
            const myGen = ++captureGen;
            captureActive = true;
            void uploadCapturedPictures(job, sessionPictures.get(job.key), myGen).finally(() => {
                if (myGen === captureGen) {
                    captureActive = false;
                    maybeSchedulePictureCapture();
                }
            });
            return;
        }
        if (ready && !contextLost) {
            void runPictureCapture(job);
        } else if (!bootInFlight && !contextLost) {
            scheduleBackgroundCaptureBoot();
        }
    }

    async function runPictureCapture(job) {
        const myGen = ++captureGen;
        captureActive = true;
        const pictures = {};
        let idx = 0;
        const tStart = nowMs();
        let renderSum = 0;

        // Every picture in this set is tied strictly to job.look.
        // An extra job (e.g. household look) ALWAYS owns its own tempParts when wearing parts
        // (independent of whatever live outfit is currently worn or changes to midway).
        // A non-extra job uses the live character ONLY while live look + appliedPartsSig match
        // job.look on every single slice; if that cannot be held, the partial set is dropped.
        let tempParts = null;
        const jobSig = partsSignature(job.look);
        const ownsTempParts = !!job.isExtra;
        if (ownsTempParts && jobSig) {
            try {
                const pMod = await ensurePartsModule();
                if (myGen !== captureGen || !ready || contextLost || editorBorrowed || isDocumentHidden() || isBusyForBackgroundCapture()) {
                    const busy = isBusyForBackgroundCapture();
                    captureActive = false;
                    releaseRendererIfQuietCaptureOnly();
                    if (busy) scheduleCaptureRetryWhenFree();
                    return;
                }
                tempParts = await pMod.loadParts(THREE_REF, job.look, null, { url: partFileUrl });
                if (myGen !== captureGen || !ready || contextLost || editorBorrowed || isDocumentHidden() || isBusyForBackgroundCapture()) {
                    const busy = isBusyForBackgroundCapture();
                    if (tempParts && typeof tempParts.dispose === 'function') {
                        try { tempParts.dispose(); } catch (_) { /* ignore */ }
                    }
                    tempParts = null;
                    captureActive = false;
                    releaseRendererIfQuietCaptureOnly();
                    if (busy) scheduleCaptureRetryWhenFree();
                    return;
                }
            } catch (_) {
                failedCaptureKeys.add(job.key);
                captureActive = false;
                releaseRendererIfQuietCaptureOnly();
                return;
            }
        }

        const cleanupTemp = () => {
            if (tempParts && typeof tempParts.dispose === 'function') {
                try { tempParts.dispose(); } catch (_) { /* ignore */ }
            }
            tempParts = null;
        };

        const liveMatchesJob = () => {
            if (!lookState || lookState.key !== job.key || lookState.pictures) return false;
            if (partsLoadInFlight || partsRetryPending) return false;
            if (appliedPartsSig !== jobSig) return false;
            const curParts = charInst && typeof charInst.getParts === 'function' ? charInst.getParts() : null;
            if (jobSig ? !curParts : !!curParts) return false;
            return true;
        };

        const step = async () => {
            if (myGen !== captureGen || !ready || contextLost || fallbackReason || editorBorrowed) {
                cleanupTemp();
                captureActive = false;
                return;
            }
            if (isDocumentHidden() || isBusyForBackgroundCapture()) {
                const busy = !isDocumentHidden() && isBusyForBackgroundCapture();
                cleanupTemp();
                captureActive = false;
                releaseRendererIfQuietCaptureOnly();
                if (busy) scheduleCaptureRetryWhenFree();
                return;
            }
            if (ownsTempParts) {
                if (jobSig && !tempParts) {
                    cleanupTemp();
                    captureActive = false;
                    releaseRendererIfQuietCaptureOnly();
                    return;
                }
            } else if (!liveMatchesJob()) {
                cleanupTemp();
                captureActive = false;
                releaseRendererIfQuietCaptureOnly();
                return;
            }

            const spec = CAPTURE_SPECS[idx];
            const tSlice0 = nowMs();
            const png = await renderOffscreenPng({
                ...spec,
                overrideLook: ownsTempParts ? job.look : null,
                overrideParts: ownsTempParts ? (jobSig ? tempParts : null) : undefined,
            });
            if (myGen !== captureGen || !ready || contextLost || fallbackReason || editorBorrowed) {
                cleanupTemp();
                captureActive = false;
                return;
            }
            if (isDocumentHidden() || isBusyForBackgroundCapture()) {
                const busy = !isDocumentHidden() && isBusyForBackgroundCapture();
                cleanupTemp();
                captureActive = false;
                releaseRendererIfQuietCaptureOnly();
                if (busy) scheduleCaptureRetryWhenFree();
                return;
            }
            if (!ownsTempParts && !liveMatchesJob()) {
                cleanupTemp();
                captureActive = false;
                releaseRendererIfQuietCaptureOnly();
                return;
            }
            renderSum += nowMs() - tSlice0;

            if (!png || typeof png !== 'string' || !png.startsWith('data:image/')) {
                failedCaptureKeys.add(job.key);
                cleanupTemp();
                captureActive = false;
                releaseRendererIfQuietCaptureOnly();
                return;
            }
            pictures[spec.name] = png;
            idx++;
            if (idx < CAPTURE_SPECS.length) {
                scheduleCaptureSlice(step);
                return;
            }

            cleanupTemp();
            lastPictureCaptureMs = Math.round((nowMs() - tStart) * 100) / 100;
            lastPictureRenderMs = Math.round(renderSum * 100) / 100;
            lastPictureCount = CAPTURE_SPECS.length;

            // Keep in memory for this session immediately so slots update at once and survive a failed upload.
            storeSessionPictures(job.key, pictures);
            updateAllStills();
            notifyLookListeners();

            // Release the renderer immediately if it was only alive for quiet capture (home closed or reduced motion)
            // and no other queued job still needs WebGL rendering.
            const moreNeedRender = extraCaptureQueue.some(j =>
                j && j.key && j.key !== job.key && !capturedKeys.has(j.key) && !failedCaptureKeys.has(j.key) && !sessionPictures.has(j.key));
            if (!moreNeedRender) {
                releaseRendererIfQuietCaptureOnly();
            }

            // Capture post-release generation (disposeRenderer increments captureGen when releasing WebGL2).
            const uploadGen = captureGen;
            captureActive = true;
            // Upload all 16 PNGs in one POST in the background.
            uploadCapturedPictures(job, pictures, uploadGen).finally(() => {
                if (uploadGen === captureGen) {
                    captureActive = false;
                    maybeSchedulePictureCapture();
                }
            });
        };

        scheduleCaptureSlice(step);
    }

    // -----------------------------------------------------------------------
    // Context lifecycle & WebGL2 boot
    // -----------------------------------------------------------------------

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
            if (isWallMode()) {
                wallWebglFailed = true;
                bootGen++;
                cancelPendingBoot();
                disposeRenderer();
                refreshWallPauseReason();
                updateAllStills();
                updateWallPerfReadout(true);
            } else {
                enterFallback('context-lost-twice');
            }
        });
        cvs.addEventListener('webglcontextrestored', () => {
            if (intentionalDispose || cvs !== canvas || fallbackReason || (isReducedMotion() && !editorBorrowed)) return;
            if (isWallMode() && (wallWebglFailed || wallDegradedToStill || hasOther3DScene())) return;
            contextLost = false;
            if (isWallMode()) refreshWallPauseReason();
            void rebuildAfterRestore(bootGen);
        });
    }

    function noteContextLoss() {
        if (contextLost) return;
        stopLoop();
        stopEditorLoop();
        cancelPictureCapture();
        supersedePartsLoad(false);
        contextLost = true;
        const tPerf = nowMs();
        const tWall = Date.now();
        if (contextLossCount > 0 && (
            (lastContextLossPerfMs > 0 && (tPerf - lastContextLossPerfMs) >= CONTEXT_LOSS_WINDOW_MS)
            || (lastContextLossWallMs > 0 && (tWall - lastContextLossWallMs) >= CONTEXT_LOSS_WINDOW_MS)
        )) {
            contextLossCount = 0;
        }
        lastContextLossPerfMs = tPerf;
        lastContextLossWallMs = tWall;
        contextLossCount++;
        healthyDrawMs = 0;
        for (const el of homeOrbs) el.classList.remove('argyle-char-live');
        if (isWallMode()) refreshWallPauseReason();
        updateAllStills();
        if (isWallMode()) updateWallPerfReadout(true);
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
        if (isWallMode()) {
            if (error?.contextLoss || contextIsLost()) {
                if (!error?.contextLoss) noteContextLoss();
                if (contextLossCount >= 2) {
                    wallWebglFailed = true;
                    bootGen++;
                    cancelPendingBoot();
                    disposeRenderer();
                    refreshWallPauseReason();
                    updateAllStills();
                } else {
                    recoverLostContext(true);
                }
            } else {
                wallWebglFailed = true;
                bootGen++;
                cancelPendingBoot();
                disposeRenderer();
                refreshWallPauseReason();
                updateAllStills();
            }
            updateWallPerfReadout(true);
            return;
        }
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

    async function buildAndWarmOnContext(gen, { forEditor = false, forCapture = false, forWall = false } = {}) {
        const allowOffHome = forEditor || forCapture || forWall;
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
        applyCameraPreset(camera, forEditor ? EDITOR_CAMERA : (CHAR_MOD.HOME_CAMERA || DEFAULT_CAMERA));

        const activeSourceLook = forWall
            ? (wallLookState && wallLookState.look)
            : (forEditor ? (editorCurrentLook || (lookState && lookState.look)) : (lookState && lookState.look));
        const initialLook = activeSourceLook ? cloneLook(activeSourceLook) : undefined;
        const buildOpts = {
            dark: (darkTarget !== null ? darkTarget : readPageDark()) === 1,
            mesh: MESH_BUF,
        };
        if (initialLook) {
            buildOpts.look = {
                tint: initialLook.tint,
                iris: initialLook.iris,
                finish: initialLook.finish,
                eyes: initialLook.eyes,
            };
        }

        charInst = CHAR_MOD.build(THREE_REF, buildOpts);
        const lvl = currentLevel !== null ? currentLevel : (currentState === 'speaking' ? 0.45 : (currentState === 'listening' ? 0.25 : 0));
        charInst.pose((forEditor || forCapture) ? 'idle' : currentState, 0, (forEditor || forCapture) ? 0 : lvl);
        scene.add(charInst.root);
        recordBlock(nowMs() - tBuild0);

        pickInitialPixelRatio();
        try {
            const lost = new Promise((_, reject) => {
                rejectLostWarm = () => reject(Object.assign(new Error('context lost during warm'), { contextLoss: true }));
            });
            await Promise.race([charInst.warm(renderer, camera), lost]);
        } finally {
            rejectLostWarm = null;
        }

        if (gen !== bootGen || (!allowOffHome && (!homeOpen || isReducedMotion())) || fallbackReason
            || (forWall && (hasOther3DScene() || wallDegradedToStill || wallWebglFailed || isReducedMotion()))) {
            disposeRenderer();
            return false;
        }
        if (contextIsLost()) {
            buildFailed('compile-failed');
            return false;
        }

        // Load worn parts BEFORE revealing live Drop so there is never a bare-Drop flash.
        const activeLook = forWall
            ? (wallLookState && wallLookState.look)
            : (forEditor ? editorCurrentLook : (lookState && lookState.look));
        {
            // The member may have changed while shaders warmed. Always reset
            // colours and parts too when the latest member has no cached look.
            await applyLookToCharacter(activeLook || DEFAULT_PLAIN_LOOK, { forEditor, renderNow: false });
            if (gen !== bootGen || (!allowOffHome && (!homeOpen || isReducedMotion())) || fallbackReason
                || (forWall && (hasOther3DScene() || wallDegradedToStill || wallWebglFailed || isReducedMotion()))) {
                disposeRenderer();
                return false;
            }
            if (contextIsLost()) {
                buildFailed('compile-failed');
                return false;
            }
        }

        ready = true;
        if (forWall) {
            wallDownloadFailed = false;
            wallLiveSinceMs = nowMs();
            wallSlowSamples.length = 0;
            wallSlowWindowStart = 0;
            wallConsecutiveSlowWindows = 0;
            wallPerfSamples.length = 0;
            wallPerfGapSamples.length = 0;
            wallPerfTimestamps.length = 0;
            wallStepReason = '';
            wallNeedsRepaintOnResume = false;
            syncWallRunState();
            updateWallPerfReadout(true);
            return true;
        }
        if (!forEditor && !editorBorrowed) {
            if (homeOpen && !isReducedMotion()) {
                const slot = pickVisibleHomeSlot();
                if (slot) mountCanvasInto(slot);
                lastTickMs = 0;
                lastDrawMs = 0;
                scheduleLoop();
            }
            maybeSchedulePictureCapture();
        }
        return true;
    }

    async function rebuildAfterRestore(gen) {
        if (bootInFlight || !THREE_REF || !CHAR_MOD || !MESH_BUF || !canvas || !gl) return;
        bootInFlight = true;
        bootInterrupted = isDocumentHidden() || (typeof navigator !== 'undefined' && navigator.onLine === false);
        try {
            if (charInst) { try { charInst.dispose(); } catch (_) { /* ignore */ } charInst = null; }
            if (renderer) { try { renderer.dispose(); } catch (_) { /* ignore */ } renderer = null; }
            disposeRenderTargets();
            appliedPartsSig = '';
            appliedPartsIdSig = '';
            ready = false;
            await buildAndWarmOnContext(gen, { forEditor: editorBorrowed, forWall: isWallMode() });
            if (ready && editorBorrowed && editorHostEl) {
                mountCanvasForEditor(editorHostEl);
            }
        } catch (error) {
            if (gen !== bootGen || (!editorBorrowed && !isWallMode() && (!homeOpen || isReducedMotion()))) disposeRenderer();
            else buildFailed('restore-failed', error);
        } finally {
            bootInFlight = false;
            if (gen !== bootGen) {
                if (isWallMode()) maybeScheduleWallBoot();
                else maybeScheduleBoot();
            }
        }
    }

    async function bootCharacter(gen, { forEditor = false, forCapture = false, forWall = false } = {}) {
        const allowOffHome = forEditor || forCapture || forWall;
        if (bootInFlight || ready || fallbackReason || gen !== bootGen) return false;
        if (forWall && (hasOther3DScene() || wallDegradedToStill || wallWebglUnavailable || wallWebglFailed || wallDownloadFailed || isReducedMotion())) return false;
        if (!allowOffHome && (isReducedMotion() || !homeOpen)) return false;
        bootInFlight = true;
        bootInterrupted = isDocumentHidden() || (typeof navigator !== 'undefined' && navigator.onLine === false);
        const run = (async () => {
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
                    if (forWall) {
                        wallWebglUnavailable = true;
                        refreshWallPauseReason();
                        updateAllStills();
                        updateWallPerfReadout(true);
                    } else if (canRememberFailure()) {
                        enterFallback('no-webgl2', !hadWebGL2);
                    } else {
                        retryOnReturn = true;
                    }
                    return false;
                }
                hadWebGL2 = true;
                canvas = cvs;
                gl = ctx2;
                intentionalDispose = false;
                contextLost = false;
                bindContextEvents(canvas);

                const cfg = getConfig();
                const base = forWall ? resolveApiBase() : '';
                const threeUrl = cfg.threeUrl || (base + 'static/vendor/three-r187/three.module.js');
                const threeCoreUrl = cfg.threeCoreUrl || (base + 'static/vendor/three-r187/three.core.js');
                const moduleUrl = cfg.moduleUrl || (base + 'static/argyle_character.js');
                const meshUrl = cfg.meshUrl || (base + 'static/argyle_character.mesh.bin');

                let threeMod = THREE_REF, charMod = CHAR_MOD, meshBuf = MESH_BUF;
                if (!threeMod || !charMod || !meshBuf) {
                    try {
                        const buffers = await Promise.all([threeUrl, threeCoreUrl, moduleUrl, meshUrl].map(async url => {
                            const response = await fetch(resolveRelativeUrl(url));
                            if (!response || !response.ok) throw new Error('character download failed');
                            return response.arrayBuffer();
                        }));
                        if (gen !== bootGen || (!allowOffHome && (!homeOpen || isReducedMotion())) || fallbackReason
                            || (forWall && (hasOther3DScene() || wallDegradedToStill || wallWebglFailed || isReducedMotion()))) {
                            disposeRenderer();
                            return false;
                        }
                        const [tMod, cMod] = await Promise.all([dynamicImport(threeUrl), dynamicImport(moduleUrl)]);
                        meshBuf = buffers[3];
                        threeMod = tMod;
                        charMod = cMod;
                    } catch (_) {
                        if (gen !== bootGen || (!allowOffHome && (!homeOpen || isReducedMotion()))) {
                            disposeRenderer();
                            return false;
                        }
                        if (forWall) {
                            // Transient download failure (e.g. app restart): do NOT end live until reload;
                            // retry on regular refresh, online, or page return.
                            wallDownloadFailed = true;
                            disposeRenderer();
                            refreshWallPauseReason();
                            updateAllStills();
                            updateWallPerfReadout(true);
                            return false;
                        }
                        downloadFailures++;
                        if (downloadFailures >= 3 && canRememberFailure()) enterFallback('download-failed');
                        else { retryOnReturn = true; disposeRenderer(); updateAllStills(); }
                        return false;
                    }
                }

                if (gen !== bootGen || (!allowOffHome && (!homeOpen || isReducedMotion())) || fallbackReason
                    || (forWall && (hasOther3DScene() || wallDegradedToStill || wallWebglFailed || isReducedMotion()))) {
                    disposeRenderer();
                    return false;
                }

                THREE_REF = threeMod;
                CHAR_MOD = charMod;
                MESH_BUF = meshBuf;

                if (contextIsLost()) { buildFailed('compile-failed'); return false; }

                try {
                    return await buildAndWarmOnContext(gen, { forEditor, forCapture, forWall });
                } catch (error) {
                    if (gen !== bootGen || (!allowOffHome && (!homeOpen || isReducedMotion()))) {
                        disposeRenderer();
                        return false;
                    }
                    buildFailed('compile-failed', error);
                    return false;
                }
            } finally {
                bootInFlight = false;
                bootPromise = null;
                if (gen !== bootGen && !editorBorrowed) {
                    if (isWallMode()) maybeScheduleWallBoot();
                    else maybeScheduleBoot();
                }
            }
        })();
        bootPromise = run;
        return run;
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
        if (editorBorrowed || ready || bootScheduled || bootInFlight || retryOnReturn || fallbackReason || isReducedMotion()) return;
        if (!homeOpen || !greetingReady || !homeOrbs.size) return;
        if (isDocumentHidden()) return;
        bootScheduled = true;
        const gen = bootGen;
        const afterPaint = () => {
            bootRafId = null;
            if (!homeOpen || gen !== bootGen || fallbackReason || isReducedMotion() || editorBorrowed) {
                bootScheduled = false;
                return;
            }
            scheduleIdle(() => {
                bootScheduled = false;
                if (!homeOpen || gen !== bootGen || fallbackReason || isReducedMotion() || editorBorrowed) return;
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
        if (isWallMode()) {
            syncWallRunState();
            return;
        }
        if (isReducedMotion()) {
            if (editorBorrowed) {
                stopEditorLoop();
                if (charInst && ready && !contextLost) {
                    charInst.pose('idle', 0, 0);
                    renderEditorFrame(0);
                }
            } else {
                bootGen++;
                cancelPendingBoot();
                if (ready || renderer || canvas) {
                    disposeRenderer();
                }
            }
            updateAllStills();
        } else if (!fallbackReason) {
            updateAllStills();
            if (editorBorrowed) {
                editorLastTickMs = 0;
                if (canRunEditorLoop()) scheduleEditorLoop();
            } else if (homeOpen && greetingReady) {
                maybeScheduleBoot();
            }
        }
    }

    // -----------------------------------------------------------------------
    // Wall panel (?panel=true): household look, 3D-page guard, pause states,
    // delayed idle boot, and ?perf=1 readout
    // -----------------------------------------------------------------------

    function hasOther3DScene() {
        if (typeof window !== 'undefined') {
            if (window.THREE || window.twinManifest || window.HOUSE_STATE_URL
                || window.KITCHEN_STATE_URL || window.STUDY_EMBED_MODE || window.maplibregl) {
                return true;
            }
        }
        if (typeof document !== 'undefined') {
            const root = document.documentElement;
            const body = document.body;
            if (root && typeof root.hasAttribute === 'function' && root.hasAttribute('data-twin-wall')) return true;
            if (body) {
                if (typeof body.hasAttribute === 'function' && body.hasAttribute('data-twin-editor')) return true;
                if (body.dataset && body.dataset.houseScene) return true;
            }
            if (typeof document.getElementById === 'function') {
                for (const id of ['twin-canvas', 'house-twin-canvas', 'twin-status', 'editor-scene', 'material-library', 'family-map', 'room']) {
                    if (document.getElementById(id)) return true;
                }
            }
            if (typeof document.querySelector === 'function') {
                if (document.querySelector('.maplibregl-canvas, .mapboxgl-canvas')) return true;
            }
            if (typeof document.querySelectorAll === 'function') {
                const scripts = document.querySelectorAll('script');
                for (const s of scripts) {
                    const type = (typeof s.getAttribute === 'function' ? s.getAttribute('type') : s.type) || '';
                    if (type === 'importmap') {
                        const txt = s.textContent || '';
                        if (txt.indexOf('"three"') !== -1 || txt.indexOf("'three'") !== -1) return true;
                    }
                    const src = (typeof s.getAttribute === 'function' ? s.getAttribute('src') : s.src) || '';
                    if (src && /(?:^|\/)(?:three(?:\.min|\.module)?\.js|twin_view\.js|house\.js|kitchen\.js|study\.js|maplibre-gl)/i.test(src)) {
                        return true;
                    }
                }
            }
        }
        if (typeof window !== 'undefined' && window.location && typeof window.location.pathname === 'string') {
            const p = window.location.pathname;
            if (!/\/board\/[^/]+\/?$/i.test(p)
                && /(?:^|\/)(?:house(?:\/(?:twin|editor|library))?|kitchen|study|map)\/?$/i.test(p)) {
                return true;
            }
        }
        return false;
    }

    function isWallScreensaverUp() {
        if (typeof window !== 'undefined' && window._chfSsActive === true) return true;
        if (typeof document === 'undefined') return false;
        const root = document.documentElement;
        if (root && typeof root.hasAttribute === 'function' && root.hasAttribute('data-twin-idle')) return true;
        const ss = typeof document.getElementById === 'function' ? document.getElementById('panel-screensaver') : null;
        if (ss && ss.isConnected !== false && (!ss.style || ss.style.opacity !== '0')) return true;
        return false;
    }

    function isWallChatHidingOrb() {
        if (wallOrb && wallOrb.classList
            && (wallOrb.classList.contains('panel-chat-hidden') || wallOrb.classList.contains('argyle-orb-hidden'))) {
            return true;
        }
        if (typeof document !== 'undefined' && typeof document.getElementById === 'function') {
            const chat = document.getElementById('chat-overlay-container');
            if (chat && chat.classList && chat.classList.contains('panel-chat-open')) return true;
        }
        return false;
    }

    function isElementVisibleModal(el) {
        if (!el || el.isConnected === false || el.hidden) return false;
        if (el.classList && el.classList.contains('hidden')) return false;
        if (el.style && (el.style.display === 'none' || el.style.visibility === 'hidden' || el.style.opacity === '0')) return false;
        return true;
    }

    function isWallCoveredByOverlay() {
        if (typeof document === 'undefined') return false;
        if (typeof document.getElementById === 'function') {
            for (const id of ['panel-shelf-flyout', 'cc-confirm-modal', 'cc-alert-modal', 'cc-input-modal', 'cc-choice-modal', 'chat-help-modal', 'panel-enrol-overlay']) {
                const el = document.getElementById(id);
                if (isElementVisibleModal(el)) return true;
            }
        }
        if (typeof document.querySelectorAll === 'function') {
            const dialogs = document.querySelectorAll('dialog[open], [aria-modal="true"]');
            for (const d of dialogs) {
                if (isElementVisibleModal(d)) return true;
            }
        }
        if (wallOrb && typeof wallOrb.getBoundingClientRect === 'function' && typeof document.elementFromPoint === 'function') {
            try {
                const r = wallOrb.getBoundingClientRect();
                if (r && r.width > 0 && r.height > 0) {
                    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
                    if (hit && hit !== wallOrb && hit !== document.body && hit !== document.documentElement
                        && !(typeof wallOrb.contains === 'function' && wallOrb.contains(hit))) {
                        // A closing chat bar fades out over 220 ms; ignore it once .panel-chat-open is gone.
                        const chatEl = typeof document.getElementById === 'function' ? document.getElementById('chat-overlay-container') : null;
                        if (chatEl && !(chatEl.classList && chatEl.classList.contains('panel-chat-open'))
                            && (hit === chatEl || (typeof chatEl.contains === 'function' && chatEl.contains(hit)))) {
                            return false;
                        }
                        return true;
                    }
                }
            } catch (_) { /* ignore */ }
        }
        return false;
    }

    function computeWallPauseReason() {
        if (hasOther3DScene()) return '3d-page';
        if (isReducedMotion()) return 'reduced-motion';
        if (wallWebglUnavailable) return 'webgl-unavailable';
        if (wallWebglFailed) return 'webgl-failed';
        if (wallDownloadFailed) return 'download-failed';
        if (wallDegradedToStill) return 'slow-panel';
        if (isDocumentHidden()) return 'hidden';
        if (isWallScreensaverUp()) return 'screensaver';
        if (isWallChatHidingOrb()) return 'chat-open';
        if (isWallCoveredByOverlay()) return 'overlay';
        if (contextLost) return 'context-lost';
        return null;
    }

    function refreshWallPauseReason() {
        wallCachedPauseReason = computeWallPauseReason();
        wallPauseReasonComputed = true;
        wallLastPauseCheckMs = nowMs();
        return wallCachedPauseReason;
    }

    function wallPauseReason() {
        if (!wallPauseReasonComputed) return refreshWallPauseReason();
        return wallCachedPauseReason;
    }

    function isWallRendererGoneReason(reason) {
        return reason === '3d-page' || reason === 'reduced-motion' || reason === 'slow-panel'
            || reason === 'webgl-unavailable' || reason === 'webgl-failed'
            || reason === 'download-failed' || reason === 'context-lost';
    }

    function retryWallDownloadIfNeeded() {
        if (!isWallMode() || !wallDownloadFailed) return;
        wallDownloadFailed = false;
        syncWallRunState();
    }

    function wallPauseLabel(reason) {
        switch (reason) {
            case '3d-page': return '3D page';
            case 'reduced-motion': return 'reduced motion';
            case 'webgl-unavailable': return 'WebGL unavailable';
            case 'webgl-failed': return 'WebGL failed';
            case 'download-failed': return 'download failed, retrying';
            case 'slow-panel': return 'slow panel';
            case 'hidden': return 'page hidden';
            case 'screensaver': return 'screensaver';
            case 'chat-open': return 'chat open';
            case 'overlay': return 'overlay';
            case 'context-lost': return 'context lost';
            case 'waiting': return 'waiting for idle';
            default: return reason || 'still';
        }
    }

    function wallStepInfo(reason) {
        if (reason !== null || !ready || !wallOrb) {
            const why = reason !== null ? reason : 'waiting';
            let detail = wallPauseLabel(why);
            if (why === 'slow-panel' && wallStepReason) {
                const mins = wallStillRetryAtMs > 0
                    ? Math.max(1, Math.round((wallStillRetryAtMs - nowMs()) / 60000))
                    : (wallStillRetryCount === 0 ? 15 : 60);
                detail = 'slow panel: ' + wallStepReason + ', retry ' + mins + 'm';
            }
            return { step: 'still', reason: detail };
        }
        if (wallFpsCap <= 15) {
            return { step: '15 a second', reason: wallStepReason || 'slow panel' };
        }
        if (currentPixelRatio < WALL_INITIAL_PR - 1e-6) {
            return { step: 'lower resolution', reason: wallStepReason || 'slow panel' };
        }
        return { step: 'full', reason: 'within target' };
    }

    function checkWallPerfEnabled() {
        if (wallPerfChecked) return wallPerfEnabled;
        wallPerfChecked = true;
        try {
            if (typeof window !== 'undefined' && window.location && typeof URLSearchParams === 'function') {
                wallPerfEnabled = new URLSearchParams(window.location.search || '').get('perf') === '1';
            }
        } catch (_) { wallPerfEnabled = false; }
        return wallPerfEnabled;
    }

    function ensureWallPerfEl() {
        if (!checkWallPerfEnabled() || typeof document === 'undefined' || !document.body) return null;
        if (wallPerfEl && wallPerfEl.isConnected !== false) return wallPerfEl;
        const el = document.createElement('output');
        el.id = 'argyle-wall-perf';
        el.setAttribute('aria-label', 'Argyle render performance');
        el.style.cssText = 'position:fixed;left:50%;top:8px;transform:translateX(-50%);z-index:9999;font:12px/1.4 ui-monospace,Consolas,monospace;'
            + 'color:#fff;background:rgba(0,0,0,.78);padding:8px 10px;border-radius:8px;white-space:pre;pointer-events:none;text-align:center;';
        document.body.appendChild(el);
        wallPerfEl = el;
        return wallPerfEl;
    }

    function updateWallPerfReadout(force = false, tNow = nowMs()) {
        if (!isWallMode() || !checkWallPerfEnabled()) return;
        if (!force && (tNow - wallPerfLastPaint) < 500) return;
        wallPerfLastPaint = tNow;
        const el = ensureWallPerfEl();
        if (!el) return;
        const reason = wallPauseReason();
        const info = wallStepInfo(reason);
        const sortedCpu = wallPerfSamples.slice().sort((a, b) => a - b);
        const cpuMed = sortedCpu.length ? sortedCpu[sortedCpu.length >>> 1] : 0;
        const cpuWorst = sortedCpu.length ? sortedCpu[sortedCpu.length - 1] : 0;
        const sortedGap = wallPerfGapSamples.slice().sort((a, b) => a - b);
        const gapMed = sortedGap.length ? sortedGap[sortedGap.length >>> 1] : 0;
        const gapWorst = sortedGap.length ? sortedGap[sortedGap.length - 1] : 0;
        let fps = 0;
        if (wallPerfTimestamps.length >= 2) {
            const span = wallPerfTimestamps[wallPerfTimestamps.length - 1] - wallPerfTimestamps[0];
            if (span > 0) fps = ((wallPerfTimestamps.length - 1) * 1000) / span;
        }
        const draws = renderer && renderer.info && renderer.info.render ? (renderer.info.render.calls || 0) : 0;
        const tris = renderer && renderer.info && renderer.info.render ? (renderer.info.render.triangles || 0) : 0;
        if (reason !== null || !ready || !wallOrb || !wallOrb.classList.contains('argyle-char-live')) {
            const lines = ['Argyle still · ' + info.step + ' (' + info.reason + ')'];
            if (wallPerfTimestamps.length >= 2 || wallDegradedToStill) {
                lines.push(fps.toFixed(1) + ' / ' + wallPerfTargetFps + ' fps · gap med ' + gapMed.toFixed(1) + ' ms  worst ' + gapWorst.toFixed(1) + ' ms');
                lines.push('cpu draw med ' + cpuMed.toFixed(1) + ' ms  worst ' + cpuWorst.toFixed(1) + ' ms');
                lines.push('pr ' + currentPixelRatio + ' · ' + draws + ' draws · ' + tris + ' tri');
            }
            el.textContent = lines.join('\n');
            return;
        }
        el.textContent = [
            'Argyle live · ' + info.step + ' (' + info.reason + ')',
            fps.toFixed(1) + ' / ' + wallPerfTargetFps + ' fps · gap med ' + gapMed.toFixed(1) + ' ms  worst ' + gapWorst.toFixed(1) + ' ms',
            'cpu draw med ' + cpuMed.toFixed(1) + ' ms  worst ' + cpuWorst.toFixed(1) + ' ms',
            'pr ' + currentPixelRatio + ' · ' + draws + ' draws · ' + tris + ' tri',
        ].join('\n');
    }

    function clearWallPeriodicRecheck() {
        if (wallPeriodicRecheckTimer !== null) {
            clearTimeout(wallPeriodicRecheckTimer);
            wallPeriodicRecheckTimer = null;
        }
    }

    function scheduleWallPeriodicRecheck() {
        if (!isWallMode() || !wallOrb || isDocumentHidden()) {
            clearWallPeriodicRecheck();
            return;
        }
        if (wallCachedPauseReason === '3d-page' || wallCachedPauseReason === 'webgl-unavailable'
            || wallCachedPauseReason === 'webgl-failed' || wallCachedPauseReason === 'slow-panel'
            || wallCachedPauseReason === 'reduced-motion' || wallCachedPauseReason === 'download-failed') {
            clearWallPeriodicRecheck();
            return;
        }
        if (wallPeriodicRecheckTimer !== null) return;
        wallPeriodicRecheckTimer = setTimeout(() => {
            wallPeriodicRecheckTimer = null;
            if (!isWallMode() || !wallOrb || isDocumentHidden()) return;
            const since = nowMs() - wallLastPauseCheckMs;
            if (since >= WALL_PAUSE_RECHECK_MS - 50) {
                syncWallRunState();
            } else {
                wallPeriodicRecheckTimer = setTimeout(() => {
                    wallPeriodicRecheckTimer = null;
                    if (isWallMode() && wallOrb && !isDocumentHidden()) syncWallRunState();
                }, Math.max(50, WALL_PAUSE_RECHECK_MS - since));
                return;
            }
            scheduleWallPeriodicRecheck();
        }, WALL_PAUSE_RECHECK_MS);
    }

    function syncWallRunState() {
        if (!isWallMode() || !wallOrb || wallSyncing) return;
        wallSyncing = true;
        try {
            const prevReason = wallLastPauseReason;
            const reason = refreshWallPauseReason();
            wallLastPauseReason = reason;
            if (reason !== null) {
                stopLoop();
                wallSlowSamples.length = 0;
                wallSlowWindowStart = 0;
                wallConsecutiveSlowWindows = 0;
                if (isWallRendererGoneReason(reason)) {
                    if (wallOrb.classList && wallOrb.classList.contains('argyle-char-live')) {
                        wallOrb.classList.remove('argyle-char-live');
                    }
                    if (reason !== 'context-lost') {
                        bootGen++;
                        cancelPendingBoot();
                        if (ready || renderer || canvas) disposeRenderer();
                    }
                    updateAllStills();
                } else if (!ready || contextLost || !canvas || !wallOrb.classList.contains('argyle-char-live')) {
                    // Renderer not yet live: keep still in sync. When renderer IS alive (soft pause:
                    // chat, overlay, screensaver, hidden), keep the last drawn canvas frame on screen!
                    updateAllStills();
                }
                scheduleWallPeriodicRecheck();
                if (reason !== prevReason) updateWallPerfReadout(true);
                return;
            }
            scheduleWallPeriodicRecheck();
            if (ready && !contextLost && !editorBorrowed) {
                if (!wallOrb.classList.contains('argyle-char-live')) {
                    mountCanvasInto(wallOrb);
                    wallNeedsRepaintOnResume = false;
                    lastTickMs = 0;
                    lastDrawMs = 0;
                } else if (wallNeedsRepaintOnResume) {
                    wallNeedsRepaintOnResume = false;
                    renderFrame(0);
                    lastTickMs = 0;
                    lastDrawMs = 0;
                } else if (prevReason !== null) {
                    lastTickMs = 0;
                    lastDrawMs = 0;
                }
                scheduleLoop();
                if (prevReason !== null) updateWallPerfReadout(true);
            } else {
                maybeScheduleWallBoot();
                if (prevReason !== null || !wallDelayElapsed) updateWallPerfReadout(true);
            }
        } finally {
            wallSyncing = false;
        }
    }

    function maybeScheduleWallBoot() {
        if (!isWallMode() || !wallOrb || !wallDelayElapsed || ready || bootScheduled || bootInFlight) return;
        if (wallPauseReason() !== null) {
            updateWallPerfReadout(true);
            return;
        }
        bootScheduled = true;
        const gen = bootGen;
        scheduleIdle(() => {
            bootScheduled = false;
            if (!isWallMode() || !wallOrb || gen !== bootGen || wallPauseReason() !== null) {
                updateWallPerfReadout(true);
                return;
            }
            void bootCharacter(gen, { forWall: true });
        });
    }

    function armWallDelayedBoot() {
        if (wallDelayElapsed || wallDelayTimer !== null) return;
        const startDelay = () => {
            if (wallLoadFired) return;
            wallLoadFired = true;
            if (refreshWallPauseReason() === '3d-page' || isReducedMotion()) {
                updateWallPerfReadout(true);
                return;
            }
            wallDelayTimer = setTimeout(() => {
                wallDelayTimer = null;
                wallDelayElapsed = true;
                syncWallRunState();
            }, WALL_BOOT_DELAY_MS);
        };
        if (typeof document !== 'undefined' && document.readyState === 'complete') {
            startDelay();
        } else if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
            window.addEventListener('load', startDelay);
        } else {
            startDelay();
        }
    }

    function observeWallOverlayAttrs(el) {
        if (!el || !wallAttrObserver) return;
        try {
            wallAttrObserver.observe(el, { attributes: true, attributeFilter: ['class', 'hidden', 'style', 'open'] });
        } catch (_) { /* ignore */ }
    }

    function bindWallObservers() {
        if (wallObserversBound) return;
        wallObserversBound = true;
        if (typeof MutationObserver === 'function') {
            try {
                wallAttrObserver = new MutationObserver(() => syncWallRunState());
                if (wallOrb) observeWallOverlayAttrs(wallOrb);
                if (typeof document !== 'undefined' && typeof document.getElementById === 'function') {
                    for (const id of ['chat-overlay-container', 'panel-shelf-flyout', 'cc-confirm-modal', 'cc-alert-modal', 'cc-input-modal', 'cc-choice-modal', 'chat-help-modal', 'panel-enrol-overlay']) {
                        observeWallOverlayAttrs(document.getElementById(id));
                    }
                }
                if (typeof document !== 'undefined' && document.body) {
                    wallBodyObserver = new MutationObserver(() => {
                        if (typeof document.getElementById === 'function') {
                            for (const id of ['chat-overlay-container', 'panel-shelf-flyout']) {
                                observeWallOverlayAttrs(document.getElementById(id));
                            }
                        }
                        syncWallRunState();
                    });
                    wallBodyObserver.observe(document.body, { childList: true });
                }
            } catch (_) { /* ignore */ }
        }
        if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
            const recheck = () => {
                if (!isWallMode()) return;
                if (typeof queueMicrotask === 'function') queueMicrotask(syncWallRunState);
                else setTimeout(syncWallRunState, 0);
            };
            document.addEventListener('pointerdown', recheck, true);
            document.addEventListener('click', recheck, true);
            document.addEventListener('keydown', recheck, true);
            document.addEventListener('transitionend', recheck, true);
        }
    }

    async function refreshWallLook({ force = false } = {}) {
        if (!isWallMode()) return null;
        if (wallLookFetchPromise && !force) return wallLookFetchPromise;
        const now = nowMs();
        if (!force && wallLookLastFetchAt > 0 && (now - wallLookLastFetchAt) < 1000) {
            return wallLookState;
        }
        wallLookLastFetchAt = now;
        const fetchGen = ++wallLookFetchGen;
        const p = (async () => {
            try {
                const res = await fetch(resolveApiBase() + 'api/argyle/look');
                if (!res || !res.ok) return wallLookState;
                const data = await res.json();
                if (fetchGen !== wallLookFetchGen) return wallLookState;
                const norm = normalizeHouseholdLookPayload(data);
                if (!norm) return wallLookState;
                const prevKey = wallLookState ? wallLookState.key : null;
                wallLookState = norm;
                if (norm.pictures && norm.key) wallBrokenPictureKeys.delete(norm.key);
                writeWallCache(wallLookState);
                updateAllStills();
                notifyLookListeners();
                if (ready && !contextLost && !editorBorrowed && (prevKey !== wallLookState.key || partsRetryPending)) {
                    const r = wallPauseReason();
                    const renderNow = canRunLoop() || (r === 'overlay' && wallOrb && wallOrb.classList.contains('argyle-char-live'));
                    if (!renderNow && (r === 'hidden' || r === 'screensaver' || r === 'chat-open')) {
                        wallNeedsRepaintOnResume = true;
                    }
                    void applyLookToCharacter(wallLookState.look, { forEditor: false, renderNow });
                }
                return wallLookState;
            } catch (_) {
                return wallLookState;
            }
        })();
        wallLookFetchPromise = p;
        try {
            return await p;
        } finally {
            if (wallLookFetchPromise === p) wallLookFetchPromise = null;
        }
    }

    function onWallRefresh() {
        if (!isWallMode() || isDocumentHidden()) return Promise.resolve(null);
        retryWallDownloadIfNeeded();
        return refreshWallLook();
    }

    // -----------------------------------------------------------------------
    // Personal look fetch & in-place updates
    // -----------------------------------------------------------------------

    function applyLookState(payload, { memberId } = {}) {
        const targetMember = memberId !== undefined ? (memberId ? String(memberId) : null) : currentMemberId;
        if (memberId !== undefined && targetMember !== currentMemberId) return false;
        const normalized = normalizeLookPayload(payload);
        if (!normalized) return false;
        if (!normalized.pictures && normalized.key && capturedKeys.has(normalized.picture_key)) {
            normalized.pictures = true;
        }
        if (normalized.household && !normalized.household.pictures && normalized.household.key && capturedKeys.has(normalized.household.picture_key)) {
            normalized.household.pictures = true;
        }
        const prevKey = lookState ? lookState.key : null;
        lookState = normalized;
        lookFetchPending = false;
        clearLookFetchHold();
        lookDenied = false;
        if (currentMemberId) writeMemberCache(currentMemberId, lookState);
        if (lookState.pictures && lookState.key) capturedKeys.add(lookState.picture_key);
        if (lookState.household && lookState.household.pictures && lookState.household.key) {
            capturedKeys.add(lookState.household.picture_key);
        }
        updateAllStills();
        notifyLookListeners();

        if (ready && !contextLost && !editorBorrowed) {
            const lookChanged = prevKey !== lookState.key || partsRetryPending;
            if (lookChanged) {
                const memberAtApply = currentMemberId;
                const applyGen = ++personalApplyGen;
                lookApplying = true;
                stopLoop();
                for (const el of homeOrbs) el.classList.remove('argyle-char-live');
                void applyLookToCharacter(lookState.look, { forEditor: false, renderNow: false }).then(ok => {
                    if (applyGen !== personalApplyGen || memberAtApply !== currentMemberId) return;
                    lookApplying = false;
                    if (!editorBorrowed && homeOpen && !isReducedMotion() && activeSlot && !activeSlot.classList.contains('argyle-char-live')) {
                        mountCanvasInto(activeSlot);
                        if (canRunLoop()) scheduleLoop();
                    }
                    if (ok) maybeSchedulePictureCapture();
                }).catch(() => {
                    if (applyGen === personalApplyGen && memberAtApply === currentMemberId) lookApplying = false;
                });
            } else {
                if (homeOpen && !isReducedMotion() && activeSlot && !activeSlot.classList.contains('argyle-char-live')) {
                    mountCanvasInto(activeSlot);
                    if (canRunLoop()) scheduleLoop();
                }
                maybeSchedulePictureCapture();
            }
        } else if (!editorBorrowed) {
            // Even when Argyle home is closed or reduced motion is enabled, quietly draw missing pictures once.
            maybeSchedulePictureCapture();
        }
        return true;
    }

    async function refreshLook({ force = false } = {}) {
        if (isWallMode()) return refreshWallLook({ force });
        initMemberFromStorage();
        if (!currentMemberId && !force) return null;
        const myMember = currentMemberId;
        if (!force && lookFetchInFlightPromise && lookFetchInFlightMember === myMember) {
            return lookFetchInFlightPromise;
        }
        const myGen = ++lookFetchGen;
        if (!lookState) {
            lookFetchPending = true;
            startLookFetchHold();
        }
        lookFetchedForMember = myMember;
        const p = (async () => {
            try {
                const res = await fetch(resolveApiBase() + 'api/argyle/look/me');
                if (myGen !== lookFetchGen || myMember !== currentMemberId) return null;
                if (!res) throw new Error('network');
                if (res.status === 401 || res.status === 403) {
                    lookFetchPending = false;
                    clearLookFetchHold();
                    lookDenied = true;
                    updateAllStills();
                    notifyLookListeners();
                    return null;
                }
                if (!res.ok) throw new Error('HTTP ' + res.status);
                const data = await res.json();
                if (myGen !== lookFetchGen || myMember !== currentMemberId) return null;
                applyLookState(data, { memberId: myMember });
                return lookState;
            } catch (_) {
                if (myGen === lookFetchGen && myMember === currentMemberId) {
                    lookFetchPending = false;
                    lookFetchedForMember = null;
                    clearLookFetchHold();
                    updateAllStills();
                    if (ready && !contextLost && !editorBorrowed && homeOpen && activeSlot
                        && !activeSlot.classList.contains('argyle-char-live')) {
                        mountCanvasInto(activeSlot);
                        if (canRunLoop()) scheduleLoop();
                    }
                }
                return null;
            }
        })();
        lookFetchInFlightPromise = p;
        lookFetchInFlightMember = myMember;
        try {
            return await p;
        } finally {
            if (lookFetchInFlightPromise === p) {
                lookFetchInFlightPromise = null;
                lookFetchInFlightMember = null;
            }
        }
    }

    function setMember(memberId, opts = {}) {
        if (isWallMode()) return Promise.resolve(wallLookState);
        memberInitialized = true;
        if (opts && typeof opts.apiBase === 'string') explicitApiBase = opts.apiBase;
        const nextId = memberId ? String(memberId) : null;
        const changed = nextId !== currentMemberId;
        if (changed) {
            if (typeof window !== 'undefined' && window.ArgyleEditor && typeof window.ArgyleEditor.forceClose === 'function') {
                window.ArgyleEditor.forceClose();
            }
            lookFetchGen++;
            personalApplyGen++;
            lookApplying = false;
            stopLoop();
            // Detach before the next paint: removing the live class alone cross-fades the old frame.
            if (canvas && canvas.parentNode) canvas.parentNode.removeChild(canvas);
            for (const el of homeOrbs) el.classList.remove('argyle-char-live');
            lookFetchInFlightPromise = null;
            lookFetchInFlightMember = null;
            lookFetchedForMember = null;
            supersedePartsLoad(false);
            cancelPictureCapture();
            extraCaptureQueue = [];
            failedCaptureKeys.clear();
            sessionPictures.clear();
            capturedKeys.clear();
            currentMemberId = nextId;
            lookDenied = false;
            partsRetryPending = false;
            lookState = nextId ? readMemberCache(nextId) : null;
            lookFetchPending = !!(nextId && !lookState);
            if (lookFetchPending) startLookFetchHold();
            else clearLookFetchHold();
            if (ready && !contextLost && !editorBorrowed) {
                // Reset synchronously, including outstanding part loads, before
                // any hold can expire or a cached outfit can start loading.
                void applyLookToCharacter(DEFAULT_PLAIN_LOOK, { forEditor: false, renderNow: false }).catch(() => {});
                if (lookState) {
                    const applyGen = ++personalApplyGen;
                    lookApplying = true;
                    void applyLookToCharacter(lookState.look, { renderNow: false }).then(() => {
                        if (applyGen !== personalApplyGen || currentMemberId !== nextId) return;
                        lookApplying = false;
                        if (homeOpen && activeSlot && !editorBorrowed) {
                            mountCanvasInto(activeSlot);
                            if (canRunLoop()) scheduleLoop();
                        }
                    }).catch(() => {
                        if (applyGen === personalApplyGen && currentMemberId === nextId) lookApplying = false;
                    });
                }
            }
            updateAllStills();
            notifyLookListeners();
            if (lookState && lookState.chosen && !lookState.pictures) {
                maybeSchedulePictureCapture();
            }
        }
        if (nextId && !(opts && opts.skipFetch)) {
            return refreshLook();
        }
        return Promise.resolve(lookState);
    }

    function onChatReply(msg) {
        if (!msg || typeof msg !== 'object') return;
        initMemberFromStorage();
        if (!currentMemberId) return;
        if (typeof msg.look_key === 'string' && msg.look_key) {
            if (!lookState || lookState.key !== msg.look_key) {
                void refreshLook();
            }
            return;
        }
        // Fallback when the server message carries argyle_outcome='done' (every look set/reset does).
        if (msg.argyle_outcome === 'done') {
            void refreshLook();
        }
    }

    // -----------------------------------------------------------------------
    // Editor borrow / return (ONE renderer and ONE WebGL2 context for the app)
    // -----------------------------------------------------------------------

    function stopEditorLoop() {
        if (editorRafId !== null) {
            if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(editorRafId);
            editorRafId = null;
        }
    }

    function canRunEditorLoop() {
        if (!editorBorrowed || !ready || contextLost || fallbackReason) return false;
        if (isDocumentHidden() || isReducedMotion()) return false;
        if (!editorHostEl || editorHostEl.isConnected === false) return false;
        return true;
    }

    function syncEditorCanvasSize() {
        if (!renderer || !editorHostEl) return false;
        const size = Math.max(120, Math.round(measureSlotCss(editorHostEl) || 240));
        const dpr = Math.min((typeof window !== 'undefined' && Number(window.devicePixelRatio)) || 1, 2);
        if (size === lastCanvasCss && dpr === lastCanvasPr) return false;
        lastCanvasCss = size;
        lastCanvasPr = dpr;
        renderer.setPixelRatio(dpr);
        renderer.setSize(size, size, false);
        if (camera) {
            camera.aspect = 1;
            camera.updateProjectionMatrix();
        }
        return true;
    }

    function renderEditorFrame(dtSec) {
        if (!editorBorrowed || !renderer || !scene || !camera || !charInst || contextLost) return;
        const t0 = nowMs();
        if (dtSec > 0 && !isReducedMotion()) {
            const lv = editorMood === 'speaking'
                ? effectiveLevel('speaking', null, t0 / 1000)
                : (editorMood === 'listening' ? effectiveLevel('listening', null, t0 / 1000) : 0);
            charInst.setLevel(lv);
            charInst.update(dtSec);
        }
        renderer.render(scene, camera);
        recordBlock(nowMs() - t0);
    }

    function editorTick(now) {
        editorRafId = null;
        if (!canRunEditorLoop()) return;
        const tNow = (typeof now === 'number' && Number.isFinite(now)) ? now : nowMs();
        const active = ACTIVE_STATES.has(editorMood);
        const minInterval = active ? ACTIVE_FRAME_MS : IDLE_FRAME_MS;
        if (editorLastDrawMs > 0 && (tNow - editorLastDrawMs) < minInterval) {
            scheduleEditorLoop();
            return;
        }
        const dt = editorLastTickMs > 0 ? Math.min(0.05, Math.max(0.001, (tNow - editorLastTickMs) / 1000)) : (1 / 60);
        editorLastTickMs = tNow;
        editorLastDrawMs = tNow;
        syncEditorCanvasSize();
        renderEditorFrame(dt);
        if (canRunEditorLoop()) scheduleEditorLoop();
    }

    function scheduleEditorLoop() {
        if (editorRafId !== null || !canRunEditorLoop()) return;
        if (typeof requestAnimationFrame !== 'function') return;
        editorRafId = requestAnimationFrame(editorTick);
    }

    function mountCanvasForEditor(hostEl) {
        if (!hostEl || !canvas || !ready || contextLost) return;
        for (const el of homeOrbs) el.classList.remove('argyle-char-live');
        if (canvas.parentNode !== hostEl) {
            hostEl.appendChild(canvas);
        }
        applyCameraPreset(camera, EDITOR_CAMERA);
        lastCanvasCss = 0;
        syncEditorCanvasSize();
        const isDark = editorDark !== null ? editorDark : ((darkTarget !== null ? darkTarget : readPageDark()) === 1);
        charInst.setDark(isDark);
        if (isReducedMotion()) {
            charInst.pose('idle', 0, 0);
        } else {
            charInst.pose(editorMood, 0, editorMood === 'speaking' ? 0.45 : (editorMood === 'listening' ? 0.25 : 0));
        }
        renderEditorFrame(0);
        if (canRunEditorLoop()) scheduleEditorLoop();
    }

    async function recoverEditorPreview() {
        const lease = editorLease;
        if (!lease || lease.recovering) return;
        lease.recovering = true;
        try {
            recoverLostContext();
            if (bootInFlight && bootPromise) await bootPromise;
            if (editorLease !== lease) return;
            if (!ready && !fallbackReason) await bootCharacter(++bootGen, { forEditor: true });
            if (editorLease !== lease) return;
            if (ready && !contextLost && editorHostEl) {
                await applyLookToCharacter(editorCurrentLook, { forEditor: true, renderNow: false });
                if (editorLease === lease) mountCanvasForEditor(editorHostEl);
            }
        } catch (_) { /* The editor keeps its draft and can save with the summary. */ }
        finally {
            lease.recovering = false;
            if (editorLease === lease && lease.onAvailabilityChange) {
                lease.onAvailabilityChange(!!(ready && !contextLost && !fallbackReason));
            }
        }
    }

    async function acquireForEditor(hostEl, { initialLook, signal, onAvailabilityChange } = {}) {
        checkRememberedFallback();
        bindListeners();
        initMemberFromStorage();

        if (fallbackReason) {
            return { webglAvailable: false, reason: fallbackReason, release() {} };
        }
        if (signal && signal.aborted) return { webglAvailable: false, release() {} };
        if (editorLease) editorLease.release();
        const lease = { onAvailabilityChange, recovering: false, release: null };
        editorLease = lease;
        let released = false;
        const cancelled = () => released || editorLease !== lease || (signal && signal.aborted);
        const unavailable = () => {
            if (!editorBorrowed && !homeOpen && !captureActive) disposeRenderer();
            return { webglAvailable: false, reason: 'cancelled', release() {} };
        };
        const abort = () => lease.release();
        lease.release = () => {
            if (released || editorLease !== lease) return;
            released = true;
            editorLease = null;
            if (signal) signal.removeEventListener('abort', abort);
            stopEditorLoop();
            editorBorrowed = false;
            editorHostEl = null;
            editorDark = null;
            supersedePartsLoad(false);
            if (canvas && canvas.parentNode === hostEl) canvas.remove();
            if (!homeOpen && !bootInFlight && !captureActive) disposeRenderer();
            if (ready && !contextLost) {
                void applyLookToCharacter((lookState && lookState.look) || DEFAULT_PLAIN_LOOK, { renderNow: false }).then(() => {
                    if (!editorBorrowed && homeOpen && activeSlot && !isHoldingForFetch()) {
                        mountCanvasInto(activeSlot);
                        if (canRunLoop()) scheduleLoop();
                    }
                });
            }
        };
        if (signal) signal.addEventListener('abort', abort, { once: true });

        // Pause home loop & idle picture capture while the editor borrows the renderer.
        editorBorrowed = true;
        editorHostEl = hostEl;
        editorCurrentLook = cloneLook(initialLook || (lookState && lookState.look));
        editorMood = 'idle';
        editorDark = null;
        stopLoop();
        cancelPictureCapture();

        if (bootInFlight && bootPromise) {
            try { await bootPromise; } catch (_) { /* ignore */ }
        }
        if (cancelled()) return unavailable();
        if (!ready && !fallbackReason) {
            cancelPendingBoot();
            retryOnReturn = false;
            const gen = ++bootGen;
            await bootCharacter(gen, { forEditor: true });
        }
        if (cancelled()) return unavailable();
        if (!ready || fallbackReason || !charInst || !renderer) {
            lease.release();
            return { webglAvailable: false, reason: fallbackReason || 'no-webgl2', release() {} };
        }

        // Apply the editor's initial look and mount the ONE shared canvas into the editor.
        await applyLookToCharacter(editorCurrentLook, { forEditor: true, renderNow: false });
        if (cancelled()) return unavailable();
        mountCanvasForEditor(hostEl);

        let thumbInFlight = Promise.resolve();

        const controller = {
            get webglAvailable() { return !cancelled() && ready && !contextLost && !fallbackReason; },
            async setLook(nextLook) {
                if (cancelled()) return false;
                editorCurrentLook = cloneLook(nextLook);
                if (!ready || contextLost) return false;
                const willDrawOnRaf = editorRafId !== null && !isReducedMotion();
                const ok = await applyLookToCharacter(editorCurrentLook, { forEditor: true, renderNow: !willDrawOnRaf });
                if (isReducedMotion() && charInst) {
                    charInst.pose('idle', 0, 0);
                    renderEditorFrame(0);
                }
                return ok;
            },
            setMood(stateName) {
                if (cancelled()) return;
                const norm = normalizeState(stateName);
                editorMood = norm;
                if (!ready || contextLost || !charInst) return;
                if (isReducedMotion()) {
                    charInst.pose('idle', 0, 0);
                    renderEditorFrame(0);
                    return;
                }
                charInst.setState(norm);
                editorLastTickMs = 0;
                renderEditorFrame(0.016);
                scheduleEditorLoop();
            },
            setDark(d) {
                if (released || !ready || contextLost || !charInst) return;
                editorDark = d === null ? null : !!d;
                charInst.setDark(editorDark !== null ? editorDark : ((darkTarget !== null ? darkTarget : readPageDark()) === 1));
                renderEditorFrame(0);
            },
            renderOnce() {
                if (released || !ready || contextLost) return;
                syncEditorCanvasSize();
                renderEditorFrame(0);
            },
            renderThumbnail(thumbLook, size = 160, thumbOpts = {}) {
                // Serialize thumbnail renders on the ONE shared renderer so parts/poses never race.
                const task = thumbInFlight.then(async () => {
                    if (released || !ready || contextLost || !charInst || !renderer) return null;
                    const tLook = cloneLook(thumbLook);
                    const liveLook = cloneLook(editorCurrentLook);
                    const liveSig = partsSignature(liveLook);
                    const tSig = partsSignature(tLook);
                    let tempParts = null;
                    if (tSig && tSig !== liveSig) {
                        try {
                            const pMod = await ensurePartsModule();
                            if (released || !ready || contextLost) return null;
                            tempParts = await pMod.loadParts(THREE_REF, tLook, null, { url: partFileUrl });
                        } catch (_) {
                            return null;
                        }
                    }
                    if (released || !ready || contextLost) {
                        if (tempParts && typeof tempParts.dispose === 'function') tempParts.dispose();
                        return null;
                    }
                    let png = null;
                    try {
                        const isDark = editorDark !== null ? editorDark : ((darkTarget !== null ? darkTarget : readPageDark()) === 1);
                        const groupCam = (thumbOpts && thumbOpts.group && THUMB_CAMERAS[thumbOpts.group]) || EDITOR_CAMERA;
                        png = await renderOffscreenPng({
                            size,
                            dark: isDark,
                            pose: 'idle',
                            t: 0,
                            level: 0,
                            small: false,
                            hideGround: true,
                            cameraPreset: groupCam,
                            supersample: 1,
                            overrideLook: tLook,
                            overrideParts: tSig !== liveSig ? tempParts : undefined,
                        });
                    } finally {
                        if (tempParts && typeof tempParts.dispose === 'function') {
                            try { tempParts.dispose(); } catch (_) { /* ignore */ }
                        }
                    }
                    return png;
                });
                thumbInFlight = task.catch(() => null);
                return task;
            },
            getStats: _stats,
            release(releaseOpts = {}) {
                if (released || editorLease !== lease) return;
                released = true;
                editorLease = null;
                if (signal) signal.removeEventListener('abort', abort);
                stopEditorLoop();
                editorBorrowed = false;
                editorHostEl = null;
                editorDark = null;
                if (canvas && canvas.parentNode) {
                    canvas.remove();
                }
                const jobs = Array.isArray(releaseOpts && releaseOpts.captureJobs) ? releaseOpts.captureJobs : [];
                for (const j of jobs) {
                    if (j && j.key && j.look && !capturedKeys.has(j.key) && !failedCaptureKeys.has(j.key)) {
                        if (!extraCaptureQueue.some(q => q.key === j.key)) {
                            extraCaptureQueue.push({ key: String(j.key), look: cloneLook(j.look) });
                        }
                    }
                }
                const hasCaptureWork = !!nextCaptureJob();
                if (isReducedMotion() || !homeOpen) {
                    if (hasCaptureWork && ready && !contextLost && charInst && renderer) {
                        // Draw the 16 pictures on the already-warm renderer in idle slices before letting it go.
                        maybeSchedulePictureCapture();
                    } else {
                        bootGen++;
                        disposeRenderer();
                        updateAllStills();
                    }
                    return;
                }
                if (ready && !contextLost && charInst) {
                    const savedLook = (lookState && lookState.look) || DEFAULT_PLAIN_LOOK;
                    charInst.setDark((darkTarget !== null ? darkTarget : readPageDark()) === 1);
                    applyCameraPreset(camera, (CHAR_MOD && CHAR_MOD.HOME_CAMERA) || DEFAULT_CAMERA);
                    charInst.pose(currentState, 0, currentLevel || 0);
                    void applyLookToCharacter(savedLook, { forEditor: false, renderNow: false }).then(() => {
                        if (editorBorrowed || !ready || contextLost) return;
                        if (homeOpen) {
                            const slot = pickVisibleHomeSlot();
                            if (slot) mountCanvasInto(slot);
                            lastTickMs = 0;
                            lastDrawMs = 0;
                            scheduleLoop();
                        }
                        maybeSchedulePictureCapture();
                    });
                }
            },
        };
        lease.release = controller.release;
        return controller;
    }

    // -----------------------------------------------------------------------
    // Public API (used by argyle_orb.js seam, pwa_home.js, app.html, editor)
    // -----------------------------------------------------------------------

    function owns(el) {
        if (!el) return false;
        if (isWallOrb(el)) return true;
        initMemberFromStorage();
        checkRememberedFallback();
        if (isHomeOrb(el)) return !fallbackReason;
        if (isStillSlot(el)) return true;
        return false;
    }

    function attach(el) {
        if (!el) return el;
        if (isWallOrb(el)) {
            wallOrb = el;
            initWallFromStorage();
            bindListeners();
            homeOrbs.add(el);
            activeSlot = el;
            activeVisible = true;
            ensureHomeSlotDom(el);
            const stored = readElementState(el);
            storeElementState(el, stored.state, stored.level);
            observeSlot(el);
            bindWallObservers();
            refreshWallPauseReason();
            scheduleWallPeriodicRecheck();
            updateWallPerfReadout(true);
            void refreshWallLook();
            armWallDelayedBoot();
            return el;
        }
        initMemberFromStorage();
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
        if (ready && !contextLost && !isReducedMotion() && !editorBorrowed && el === activeSlot) {
            mountCanvasInto(el);
            scheduleLoop();
        }
        return el;
    }

    function setState(el, state, level) {
        if (!el) return;
        const wall = isWallOrb(el);
        if (!wall) checkRememberedFallback();
        bindListeners();
        if (isStillSlot(el)) return;
        if (!wall && (!isHomeOrb(el) || fallbackReason)) return;
        if (!homeOrbs.has(el)) attach(el);
        const prevState = currentState;
        const norm = normalizeState(state);
        const normLvl = normalizeLevel(level);
        currentState = norm;
        currentLevel = normLvl;
        lastStateChangeAt = nowMs();
        storeElementState(el, norm, normLvl);
        if (!wall) syncListenRingLevel(el, norm, normLvl);
        if (isReducedMotion() || !ready || contextLost || (wall && wallPauseReason() !== null)) {
            updateStillImage(el, norm);
        }
        if (charInst && ready && !contextLost && !isReducedMotion() && !editorBorrowed && (!wall || wallPauseReason() === null)) {
            charInst.setState(norm);
            charInst.setLevel(effectiveLevel(norm, normLvl, nowMs() / 1000));
            if (canRunLoop()) scheduleLoop();
        }
        if (!wall && prevState === 'listening' && norm !== 'listening') {
            maybeSchedulePictureCapture();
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
            el.classList.remove('argyle-char-still-slot', 'argyle-char-calm');
            const img = typeof el.querySelector === 'function' ? el.querySelector('.argyle-char-still-img') : null;
            if (img && typeof img.remove === 'function') img.remove();
            return;
        }
        if (homeOrbs.has(el)) {
            homeOrbs.delete(el);
            unobserveSlot(el);
            el.classList.remove('argyle-char-owned', 'argyle-char-live', 'argyle-char-calm');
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
        initMemberFromStorage();
        checkRememberedFallback();
        if (fallbackReason) return;
        bindListeners();
        homeOpen = true;
        retryOnReturn = false;
        covered = false;
        activeVisible = true;
        failedCaptureKeys.clear();
        recoverLostContext();
        maybeScheduleBoot();
        const slot = pickVisibleHomeSlot();
        if (slot) activeSlot = slot;
        if (ready && !contextLost && !isReducedMotion() && !editorBorrowed && activeSlot) {
            mountCanvasInto(activeSlot);
            lastTickMs = 0;
            scheduleLoop();
            if (partsRetryPending && lookState && lookHasWornParts(lookState.look)) {
                void applyLookToCharacter(lookState.look, { forEditor: false, renderNow: true }).then(ok => {
                    if (ok) maybeSchedulePictureCapture();
                });
            } else {
                maybeSchedulePictureCapture();
            }
        }
        if (currentMemberId && (lookFetchedForMember !== currentMemberId || !lookState)) {
            void refreshLook();
        }
    }

    function onGreetingReady() {
        initMemberFromStorage();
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
            maybeSchedulePictureCapture();
            return;
        }
        if (ready && !contextLost && !editorBorrowed && activeSlot) {
            mountCanvasInto(activeSlot);
            lastTickMs = 0;
            scheduleLoop();
            maybeSchedulePictureCapture();
            return;
        }
        maybeScheduleBoot();
    }

    function onHomeClosed() {
        homeOpen = false;
        greetingReady = false;
        covered = false;
        lookFetchedForMember = null;
        if (!editorBorrowed) {
            if (!captureActive) {
                bootGen++;
                cancelPendingBoot();
                stopLoop();
            } else {
                stopLoop();
            }
        }
        for (const el of homeOrbs) syncListenRingLevel(el, 'idle', 0);
    }

    function setActiveSlot(el) {
        if (!el || !isHomeOrb(el) || fallbackReason) return;
        if (!homeOrbs.has(el)) attach(el);
        activeSlot = el;
        activeVisible = el._visible !== false;
        observeSlot(el);
        if (ready && !contextLost && !isReducedMotion() && !editorBorrowed && homeOpen) {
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

    function canEditLook() {
        initMemberFromStorage();
        return !lookDenied;
    }

    function getLookState() {
        initMemberFromStorage();
        return lookState;
    }

    function getMemberId() {
        initMemberFromStorage();
        return currentMemberId;
    }

    function getStillUrl(state = 'small') {
        initMemberFromStorage();
        return stillUrl(state, (darkTarget !== null ? darkTarget : readPageDark()) === 1);
    }

    function onLookChange(fn) {
        if (typeof fn !== 'function') return () => {};
        lookListeners.add(fn);
        return () => lookListeners.delete(fn);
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
        const sortedGap = wallPerfGapSamples.slice().sort((a, b) => a - b);
        const gapMedMs = sortedGap.length ? sortedGap[sortedGap.length >>> 1] : 0;
        const gapWorstMs = sortedGap.length ? sortedGap[sortedGap.length - 1] : 0;
        const stepInfo = isWallMode() ? wallStepInfo(wallPauseReason()) : null;
        return {
            fallbackReason,
            reducedMotion: isReducedMotion(),
            homeOpen,
            greetingReady,
            covered,
            visible: activeVisible,
            ready,
            loopRunning: rafId !== null,
            editorBorrowed,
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
            memberId: isWallMode() ? null : currentMemberId,
            lookKey: isWallMode() ? (wallLookState ? wallLookState.key : null) : (lookState ? lookState.key : null),
            lookChosen: isWallMode() ? !!(wallLookState && wallLookState.chosen) : (lookState ? !!lookState.chosen : false),
            lookPictures: isWallMode() ? !!(wallLookState && wallLookState.pictures) : (lookState ? !!lookState.pictures : false),
            lookDenied,
            wallMode: isWallMode(),
            wallFpsCap,
            wallTargetFps: wallPerfTargetFps,
            wallGapMedianMs: Math.round(gapMedMs * 100) / 100,
            wallGapWorstMs: Math.round(gapWorstMs * 100) / 100,
            wallStep: stepInfo ? stepInfo.step : null,
            wallStepReason: stepInfo ? stepInfo.reason : null,
            wallConsecutiveSlowWindows,
            wallStillRetryCount,
            wallDownloadFailed,
            wallPauseReason: isWallMode() ? wallPauseReason() : null,
            wallDegradedToStill,
            partsLoaded: !!PARTS_MOD,
            appliedPartsSig,
            appliedPartsIdSig,
            partsRetryPending,
            recolorCount,
            partsBuildCount,
            failedCaptureKeysCount: failedCaptureKeys.size,
            sessionPicturesCount: sessionPictures.size,
            lastPictureCaptureMs,
            lastPictureRenderMs,
            lastPictureCount,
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
        setMember,
        refreshLook,
        onWallRefresh,
        applyLookState,
        onChatReply,
        canEditLook,
        getLookState,
        getMemberId,
        getStillUrl,
        onLookChange,
        queuePictureCapture,
        acquireForEditor,
        _stats,
    };
})();
