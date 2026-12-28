/* Argyle Look Editor — lazy-loaded ES module (zero download at start for default look).
 * Borrows the ONE shared renderer/WebGL2 context from window.ArgyleCharacter, renders
 * lazy real-Drop thumbnails into memory as tiles scroll into view, supports Yours and
 * Household (parent only), Surprise me, Undo, Start over, explicit Save, unsaved prompt,
 * reduced motion, keyboard navigation, and no-WebGL graceful fallback. */

const GROUPS = [
    { id: 'colour',  label: 'Colour' },
    { id: 'eyes',    label: 'Eyes' },
    { id: 'finish',  label: 'Finish' },
    { id: 'hat',     label: 'Hat' },
    { id: 'glasses', label: 'Glasses' },
    { id: 'scarf',   label: 'Scarf' },
];

const PART_GROUP_KEY = {
    hat: 'hats',
    glasses: 'glasses',
    scarf: 'scarves',
};

const FINISH_DESCRIPTIONS = {
    clear: 'Translucent blown glass with a bright inner glow',
    milky: 'Soft frosted glass with gentle colour throughout',
    pearl: 'Iridescent mother-of-pearl sheen that catches the light',
};

const MOOD_CYCLE = ['idle', 'done', 'listening', 'thinking', 'speaking', 'asking', 'couldnt'];
const MOOD_LABELS = {
    idle: 'Tap to see Argyle move',
    done: 'Happy',
    listening: 'Listening',
    thinking: 'Thinking',
    speaking: 'Speaking',
    asking: 'Asking',
    couldnt: 'Sorry',
};

const MAX_UNDO = 40;

let catalogueCache = null;
let cssLoaded = false;

let root = null;
let isOpen = false;
let closing = false;
let saving = false;
let activeGroup = 'colour';
let scope = 'me'; // 'me' | 'household'
let moodIdx = 0;

let sessionGen = 0;
let openedMemberId = null;
let serverData = null;     // latest GET/POST look/me response
let baseline = null;       // { look, followingHousehold, resetHousehold }
let draft = null;          // { look, followingHousehold, resetHousehold }
let undoStack = [];
let pickerUndoCaptured = false;

let controller = null;     // borrowed from ArgyleCharacter.acquireForEditor
let previewAbort = null;
let webglAvailable = false;
let openerEl = null;
let fallbackOpenerEl = null;
let inertSaved = [];
let pushedHistory = false;
let pendingPopCount = 0;
let popstateBound = false;
let keydownBound = false;
let themeObserver = null;
let currentDark = false;
let previewSyncRaf = null;
let partThumbSettleTimer = null;

// Lazy in-memory thumbnail cache & queue
const thumbCache = new Map();
let thumbIo = null;
let thumbQueue = [];
let thumbQueueRunning = false;
let thumbSessionGen = 0;
let lastGroupThumbMs = 0;
let lastGroupThumbCount = 0;
let lastGroupThumbName = '';
let groupThumbStartMs = 0;
let groupThumbPending = 0;

function nowMs() {
    return (typeof performance !== 'undefined' && typeof performance.now === 'function')
        ? performance.now() : Date.now();
}

function getConfig() {
    return (typeof window !== 'undefined' && window.ArgyleCharacterConfig) || {};
}

function resolveApiBase() {
    if (typeof window !== 'undefined' && typeof window.apiBase === 'string') return window.apiBase;
    try {
        if (typeof apiBase === 'string') return apiBase;
    } catch (_) { /* ignore */ }
    const cfg = getConfig();
    if (typeof cfg.apiBase === 'string') return cfg.apiBase;
    if (typeof window !== 'undefined' && window.location && typeof window.location.pathname === 'string') {
        return window.location.pathname.endsWith('/') ? '../' : '';
    }
    return '';
}

function resolveAssetUrl(rel) {
    if (typeof URL === 'function' && typeof document !== 'undefined' && document.baseURI) {
        try { return new URL(rel, document.baseURI).href; } catch (_) { /* ignore */ }
    }
    return rel;
}

function isReducedMotion() {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
    try { return !!window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (_) { return false; }
}

function readPageDark() {
    const html = typeof document !== 'undefined' ? document.documentElement : null;
    if (!html) return false;
    if (html.classList && html.classList.contains('dark')) return true;
    const t = html.getAttribute && html.getAttribute('data-theme');
    if (t === 'dark') return true;
    if (t === 'light') return false;
    if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
        try { return !!window.matchMedia('(prefers-color-scheme: dark)').matches; } catch (_) { return false; }
    }
    return false;
}

function cloneLook(look, cat) {
    const def = (cat && cat.default) || {
        tint: '#8866c6', iris: '#8454f0', finish: 'clear', eyes: 'round',
        hat: null, glasses: null, scarf: null,
    };
    const src = look && typeof look === 'object' ? look : def;
    const normPart = (slot, groupKey) => {
        if (!slot || typeof slot !== 'object' || !slot.id) return null;
        const rows = (cat && cat[groupKey]) || [];
        const row = rows.find(r => r.id === slot.id);
        if (rows.length && !row) return null;
        const col = typeof slot.color === 'string' && /^#[0-9a-fA-F]{6}$/.test(slot.color)
            ? slot.color.toLowerCase()
            : (row ? row.color : '#8866c6');
        return { id: String(slot.id), color: col };
    };
    return {
        tint: typeof src.tint === 'string' && /^#[0-9a-fA-F]{6}$/.test(src.tint) ? src.tint.toLowerCase() : def.tint,
        iris: typeof src.iris === 'string' && /^#[0-9a-fA-F]{6}$/.test(src.iris) ? src.iris.toLowerCase() : def.iris,
        finish: typeof src.finish === 'string' ? src.finish : def.finish,
        eyes: typeof src.eyes === 'string' ? src.eyes : def.eyes,
        hat: normPart(src.hat, 'hats'),
        glasses: normPart(src.glasses, 'glasses'),
        scarf: normPart(src.scarf, 'scarves'),
    };
}

function cloneSnapshot(snap, cat) {
    return {
        look: cloneLook(snap.look, cat),
        followingHousehold: !!snap.followingHousehold,
        resetHousehold: !!snap.resetHousehold,
    };
}

function snapshotsEqual(a, b) {
    if (!a || !b) return false;
    return a.followingHousehold === b.followingHousehold
        && a.resetHousehold === b.resetHousehold
        && JSON.stringify(a.look) === JSON.stringify(b.look);
}

function isDirty() {
    return !snapshotsEqual(draft, baseline);
}

function ensureCssLoaded() {
    if (cssLoaded || typeof document === 'undefined' || !document.head) return;
    const cfg = getConfig();
    const href = cfg.editorCssUrl || 'static/argyle_editor.css';
    if (document.querySelector('link[data-argyle-editor-css="1"]')) {
        cssLoaded = true;
        return;
    }
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = href;
    link.setAttribute('data-argyle-editor-css', '1');
    document.head.appendChild(link);
    cssLoaded = true;
}

async function loadCatalogue() {
    if (catalogueCache) return catalogueCache;
    const cfg = getConfig();
    if (cfg._catalogue) {
        catalogueCache = cfg._catalogue;
        return catalogueCache;
    }
    const url = cfg.partsMetaUrl || 'static/argyle_parts.json';
    const res = await fetch(resolveAssetUrl(url));
    if (!res || !res.ok) throw new Error('Could not load Argyle wardrobe catalogue.');
    catalogueCache = await res.json();
    return catalogueCache;
}

async function loadServerLook() {
    const res = await fetch(resolveApiBase() + 'api/argyle/look/me');
    if (!res) throw new Error('Could not reach Argyle.');
    if (res.status === 401 || res.status === 403) {
        const err = new Error('Sign in to customize Argyle.');
        err.denied = true;
        throw err;
    }
    if (!res.ok) throw new Error('Could not load your Argyle (HTTP ' + res.status + ').');
    return res.json();
}

function buildBaselineForScope(targetScope, data, cat) {
    if (targetScope === 'household') {
        const hh = (data && data.household) || {};
        const look = cloneLook(hh.look, cat);
        return { look, followingHousehold: false, resetHousehold: !hh.chosen };
    }
    const following = !data || data.own === null;
    const look = cloneLook(data && data.look, cat);
    return { look, followingHousehold: following, resetHousehold: false };
}

function pushUndo() {
    if (!draft) return;
    undoStack.push(cloneSnapshot(draft, catalogueCache));
    if (undoStack.length > MAX_UNDO) undoStack.shift();
}

function setError(msg) {
    if (!root) return;
    const el = root.querySelector('.ale-error');
    if (!el) return;
    if (msg) {
        el.textContent = String(msg);
        el.hidden = false;
    } else {
        el.textContent = '';
        el.hidden = true;
    }
}

function q(sel) {
    return root ? root.querySelector(sel) : null;
}

function getCurrentMemberId() {
    if (typeof window !== 'undefined' && window.ArgyleCharacter && typeof window.ArgyleCharacter.getMemberId === 'function') {
        const id = window.ArgyleCharacter.getMemberId();
        if (id) return String(id);
    }
    if (typeof localStorage !== 'undefined') {
        try {
            const stored = localStorage.getItem('chauffeur_member_id');
            if (stored) return String(stored);
        } catch (_) { /* ignore */ }
    }
    return null;
}

function setPageInert(enable) {
    if (typeof document === 'undefined' || !document.body) return;
    if (enable) {
        if (inertSaved.length) return;
        for (const child of Array.from(document.body.children)) {
            if (!child || child === root) continue;
            if (child.classList && child.classList.contains('pwa-prompt-overlay')) continue;
            inertSaved.push({
                el: child,
                hadInert: typeof child.hasAttribute === 'function' ? child.hasAttribute('inert') : !!child.inert,
                prevAriaHidden: typeof child.getAttribute === 'function' ? child.getAttribute('aria-hidden') : null,
            });
            try { child.inert = true; } catch (_) { /* ignore */ }
            if (typeof child.setAttribute === 'function') {
                child.setAttribute('inert', '');
                child.setAttribute('aria-hidden', 'true');
            }
        }
    } else {
        for (const entry of inertSaved.splice(0)) {
            const el = entry.el;
            if (!el) continue;
            if (!entry.hadInert) {
                try { el.inert = false; } catch (_) { /* ignore */ }
                if (typeof el.removeAttribute === 'function') el.removeAttribute('inert');
            }
            if (entry.prevAriaHidden === null) {
                if (typeof el.removeAttribute === 'function') el.removeAttribute('aria-hidden');
            } else if (typeof el.setAttribute === 'function') {
                el.setAttribute('aria-hidden', entry.prevAriaHidden);
            }
        }
    }
}

function getFocusableElements() {
    if (!root) return [];
    const sel = 'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])';
    const list = Array.from(root.querySelectorAll(sel));
    return list.filter(el => {
        if (!el || el.hidden) return false;
        if (typeof el.closest === 'function' && el.closest('[hidden]')) return false;
        if (typeof window !== 'undefined' && typeof window.getComputedStyle === 'function') {
            try {
                const cs = window.getComputedStyle(el);
                if (cs && (cs.display === 'none' || cs.visibility === 'hidden')) return false;
            } catch (_) { /* ignore */ }
        }
        return true;
    });
}

function isElementFocusable(el) {
    if (!el || !el.isConnected || typeof el.focus !== 'function') return false;
    if (typeof el.closest === 'function' && el.closest('[hidden], [inert], dialog:not([open])')) return false;
    if (typeof window !== 'undefined' && typeof window.getComputedStyle === 'function') {
        try {
            for (let n = el; n && n !== document.body; n = n.parentElement) {
                const cs = window.getComputedStyle(n);
                if (cs && (cs.display === 'none' || cs.visibility === 'hidden')) return false;
            }
        } catch (_) { /* ignore */ }
    }
    return true;
}

function syncPreviewLive({ immediate = true } = {}) {
    if (immediate) {
        if (previewSyncRaf !== null) {
            if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(previewSyncRaf);
            previewSyncRaf = null;
        }
        if (controller && webglAvailable && draft) {
            void controller.setLook(draft.look);
        }
    } else if (previewSyncRaf === null) {
        const run = () => {
            previewSyncRaf = null;
            if (isOpen && controller && webglAvailable && draft) {
                void controller.setLook(draft.look);
            }
        };
        if (typeof requestAnimationFrame === 'function') {
            previewSyncRaf = requestAnimationFrame(run);
        } else {
            run();
        }
    }
    if (!webglAvailable) syncNoWebglSummary();
}

function syncNoWebglSummary() {
    if (!root || !draft || !catalogueCache) return;
    const box = q('.ale-nowebgl-summary');
    if (!box) return;
    const look = draft.look;
    const finishRow = (catalogueCache.finishes || []).find(f => f.id === look.finish);
    const eyesRow = (catalogueCache.eyes || []).find(e => e.id === look.eyes);
    const worn = [];
    for (const part of ['hat', 'glasses', 'scarf']) {
        if (look[part]) {
            const row = (catalogueCache[PART_GROUP_KEY[part]] || []).find(r => r.id === look[part].id);
            worn.push(row ? row.label : look[part].id);
        }
    }
    box.replaceChildren();
    const mkChip = (text, colorHex) => {
        const span = document.createElement('span');
        if (colorHex) {
            const dot = document.createElement('span');
            dot.className = 'ale-nowebgl-dot';
            dot.style.backgroundColor = colorHex;
            span.append(dot, ' ');
        }
        span.append(document.createTextNode(text));
        return span;
    };
    box.append(
        mkChip(finishRow ? finishRow.label : look.finish, look.tint),
        document.createTextNode(' · '),
        mkChip((eyesRow ? eyesRow.label : look.eyes) + ' eyes', look.iris),
    );
    if (worn.length) {
        box.append(document.createTextNode(' · ' + worn.join(', ')));
    }
}

function syncHeaderAndActions() {
    if (!root || !draft) return;
    const isHousehold = scope === 'household';
    const titleEl = q('#ale-title');
    if (titleEl) titleEl.textContent = isHousehold ? 'Household Argyle' : 'Your Argyle';

    const subEl = q('.ale-subtitle');
    if (subEl) {
        if (isHousehold) {
            subEl.textContent = draft.resetHousehold ? 'Default Drop' : 'Shared household look';
        } else {
            subEl.textContent = draft.followingHousehold ? 'Same as the household' : 'Personal look';
        }
    }

    const saveBtn = q('.ale-save-btn');
    if (saveBtn) {
        saveBtn.textContent = saving ? 'Saving…' : (isHousehold ? 'Save household' : 'Save');
        saveBtn.setAttribute('aria-label', isHousehold ? 'Save the household Argyle' : 'Save your Argyle');
        saveBtn.classList.toggle('ale-save-household', isHousehold);
        saveBtn.disabled = saving || !isDirty();
    }

    const scopeWrap = q('.ale-scope-wrap');
    if (scopeWrap) {
        const canHousehold = !!(serverData && serverData.can_set_household);
        scopeWrap.hidden = !canHousehold;
        if (canHousehold) {
            scopeWrap.querySelectorAll('.ale-scope-btn').forEach(btn => {
                btn.setAttribute('aria-pressed', String(btn.dataset.scope === scope));
            });
            const banner = q('.ale-household-banner');
            if (banner) banner.hidden = !isHousehold;
        }
    }

    const undoBtn = q('[data-ale-action="undo"]');
    if (undoBtn) undoBtn.disabled = undoStack.length === 0 || saving;

    const sameBtn = q('[data-ale-action="same-household"]');
    if (sameBtn) {
        const showSame = scope === 'me' && (!draft.followingHousehold || (serverData && serverData.own !== null));
        sameBtn.hidden = !showSame;
        sameBtn.disabled = draft.followingHousehold || saving;
    }

    const startOverBtn = q('[data-ale-action="start-over"]');
    if (startOverBtn) startOverBtn.disabled = saving;

    const surpriseBtn = q('[data-ale-action="surprise"]');
    if (surpriseBtn) surpriseBtn.disabled = saving;

    // Update tab selection & worn-part indicator dots
    root.querySelectorAll('.ale-tab').forEach(tab => {
        const gid = tab.dataset.group;
        const selected = gid === activeGroup;
        tab.setAttribute('aria-selected', String(selected));
        tab.setAttribute('tabindex', selected ? '0' : '-1');
        let dot = tab.querySelector('.ale-tab-dot');
        const hasWorn = (gid === 'hat' || gid === 'glasses' || gid === 'scarf') && !!(draft.look && draft.look[gid]);
        if (hasWorn && !dot) {
            dot = document.createElement('span');
            dot.className = 'ale-tab-dot';
            dot.setAttribute('aria-hidden', 'true');
            tab.append(dot);
        } else if (!hasWorn && dot) {
            dot.remove();
        }
    });
}

// ---------------------------------------------------------------------------
// Lazy Real-Drop Thumbnails (drawn on the ONE shared renderer into memory)
// ---------------------------------------------------------------------------

function clearThumbObserver() {
    if (thumbIo) {
        try { thumbIo.disconnect(); } catch (_) { /* ignore */ }
        thumbIo = null;
    }
    thumbQueue = [];
    thumbQueueRunning = false;
    thumbSessionGen++;
    groupThumbPending = 0;
}

function makeThumbKey(baseLook, partKind, partId, partColor, dark) {
    return [
        baseLook.tint, baseLook.iris, baseLook.finish, baseLook.eyes,
        dark ? 'd' : 'l',
        partKind, partId || 'none', partColor || '',
    ].join('|');
}

function buildThumbLook(baseLook, partKind, partId, partColor) {
    const lk = {
        tint: baseLook.tint,
        iris: baseLook.iris,
        finish: baseLook.finish,
        eyes: baseLook.eyes,
        hat: null,
        glasses: null,
        scarf: null,
    };
    if (partId) {
        lk[partKind] = { id: partId, color: partColor };
    }
    return lk;
}

function pumpThumbQueue() {
    if (thumbQueueRunning || !thumbQueue.length) return;
    if (!isOpen || !controller || !webglAvailable) {
        thumbQueue = [];
        return;
    }
    thumbQueueRunning = true;
    const myGen = thumbSessionGen;
    const next = () => {
        if (!isOpen || myGen !== thumbSessionGen || !controller || !webglAvailable || !thumbQueue.length) {
            thumbQueueRunning = false;
            return;
        }
        const job = thumbQueue.shift();
        if (!job || !job.img || job.img.isConnected === false) {
            scheduleThumbFrame(next);
            return;
        }
        if (thumbCache.has(job.cacheKey)) {
            applyThumbImg(job.img, job.fallback, thumbCache.get(job.cacheKey));
            finishGroupThumbTick(job.groupName);
            scheduleThumbFrame(next);
            return;
        }
        controller.renderThumbnail(job.look, 160, { group: job.groupName }).then(dataUrl => {
            if (!isOpen || myGen !== thumbSessionGen) {
                thumbQueueRunning = false;
                return;
            }
            if (dataUrl) {
                thumbCache.set(job.cacheKey, dataUrl);
                if (job.img && job.img.isConnected !== false) {
                    applyThumbImg(job.img, job.fallback, dataUrl);
                }
            }
            finishGroupThumbTick(job.groupName);
            scheduleThumbFrame(next);
        }).catch(() => {
            finishGroupThumbTick(job.groupName);
            if (myGen === thumbSessionGen) scheduleThumbFrame(next);
            else thumbQueueRunning = false;
        });
    };
    scheduleThumbFrame(next);
}

function finishGroupThumbTick(groupName) {
    if (groupThumbPending > 0) {
        groupThumbPending--;
        if (groupThumbPending === 0 && groupThumbStartMs > 0) {
            lastGroupThumbMs = Math.round((nowMs() - groupThumbStartMs) * 100) / 100;
            lastGroupThumbName = groupName || lastGroupThumbName;
            groupThumbStartMs = 0;
        }
    }
}

function scheduleThumbFrame(fn) {
    if (typeof requestAnimationFrame === 'function') {
        requestAnimationFrame(() => fn());
    } else {
        setTimeout(fn, 0);
    }
}

function applyThumbImg(img, fallback, dataUrl) {
    img.src = dataUrl;
    img.hidden = false;
    if (fallback) fallback.hidden = true;
}

function enqueueThumbTile(tileEl, img, fallback, groupName, lookObj, cacheKey, { priority = false } = {}) {
    if (thumbCache.has(cacheKey)) {
        applyThumbImg(img, fallback, thumbCache.get(cacheKey));
        return;
    }
    if (!controller || !webglAvailable) return;
    if (groupThumbPending === 0) {
        groupThumbStartMs = nowMs();
        lastGroupThumbCount = 0;
        lastGroupThumbName = groupName;
    }
    groupThumbPending++;
    lastGroupThumbCount++;
    const job = { tileEl, img, fallback, groupName, look: lookObj, cacheKey };
    if (priority) thumbQueue.unshift(job);
    else thumbQueue.push(job);
    pumpThumbQueue();
}

// ---------------------------------------------------------------------------
// Group Panel Rendering (Colour, Eyes, Finish, Hat, Glasses, Scarf)
// ---------------------------------------------------------------------------

function makeColorPickerRow({ id, label, value, onPick, resetLabel, resetDisabled, onReset }) {
    const row = document.createElement('div');
    row.className = 'ale-picker-row';

    const lbl = document.createElement('label');
    lbl.className = 'ale-picker-label';
    lbl.setAttribute('for', id);

    const input = document.createElement('input');
    input.type = 'color';
    input.id = id;
    input.className = 'ale-color-input';
    input.value = value;
    input.setAttribute('aria-label', label);

    const text = document.createElement('span');
    text.textContent = label;

    const hexTag = document.createElement('span');
    hexTag.className = 'ale-hex-tag';
    hexTag.textContent = value.toUpperCase();

    pickerUndoCaptured = false;
    input.addEventListener('input', () => {
        const hex = String(input.value || '').toLowerCase();
        if (!/^#[0-9a-f]{6}$/.test(hex)) return;
        hexTag.textContent = hex.toUpperCase();
        onPick(hex, !pickerUndoCaptured, { dragging: true });
        pickerUndoCaptured = true;
    });
    input.addEventListener('change', () => {
        const hex = String(input.value || '').toLowerCase();
        if (!/^#[0-9a-f]{6}$/.test(hex)) return;
        hexTag.textContent = hex.toUpperCase();
        onPick(hex, !pickerUndoCaptured, { dragging: false });
        pickerUndoCaptured = false;
    });

    lbl.append(input, text, hexTag);
    row.append(lbl);

    if (resetLabel && typeof onReset === 'function') {
        const resetBtn = document.createElement('button');
        resetBtn.type = 'button';
        resetBtn.className = 'ale-reset-color-btn';
        resetBtn.dataset.aleResetColor = '1';
        resetBtn.textContent = resetLabel;
        resetBtn.disabled = !!resetDisabled;
        resetBtn.addEventListener('click', onReset);
        row.append(resetBtn);
    }
    return row;
}

function mutateDraft(fn, { recordUndo = true, coalesced = false } = {}) {
    if (!draft) return;
    if (recordUndo) pushUndo();
    const wasFollowing = !!draft.followingHousehold;
    const wasReset = !!draft.resetHousehold;
    draft.followingHousehold = false;
    draft.resetHousehold = false;
    fn(draft.look);
    if (!coalesced) setError('');
    syncPreviewLive({ immediate: !coalesced });
    if (coalesced && !wasFollowing && !wasReset) {
        const saveBtn = q('.ale-save-btn');
        if (saveBtn && saveBtn.disabled && !saving) {
            saveBtn.disabled = !isDirty();
        }
        return;
    }
    syncHeaderAndActions();
}

function renderColourPanel(panel) {
    const cat = catalogueCache;
    const h = document.createElement('p');
    h.className = 'ale-section-label';
    h.textContent = 'Glass colour';
    panel.append(h);

    const grid = document.createElement('div');
    grid.className = 'ale-swatch-grid';
    grid.setAttribute('role', 'group');
    grid.setAttribute('aria-label', 'Drop colour swatches');
    for (const row of (cat.tints || [])) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ale-swatch-btn';
        btn.dataset.tint = row.id;
        btn.setAttribute('aria-pressed', String(draft.look.tint === row.id));
        btn.setAttribute('aria-label', row.label);
        const dot = document.createElement('span');
        dot.className = 'ale-swatch-dot';
        dot.style.backgroundColor = row.id;
        const name = document.createElement('span');
        name.className = 'ale-swatch-name';
        name.textContent = row.label;
        btn.append(dot, name);
        btn.addEventListener('click', () => {
            if (draft.look.tint === row.id && !draft.followingHousehold && !draft.resetHousehold) return;
            mutateDraft(lk => { lk.tint = row.id; });
            renderActivePanel();
        });
        grid.append(btn);
    }
    panel.append(grid);

    panel.append(makeColorPickerRow({
        id: 'ale-tint-picker',
        label: 'Any colour',
        value: draft.look.tint,
        onPick: (hex, push, meta) => {
            mutateDraft(lk => { lk.tint = hex; }, { recordUndo: push, coalesced: !!(meta && meta.dragging) });
            grid.querySelectorAll('.ale-swatch-btn').forEach(b => {
                b.setAttribute('aria-pressed', String(b.dataset.tint === hex));
            });
        },
    }));
}

function renderEyesPanel(panel) {
    const cat = catalogueCache;
    const hShape = document.createElement('p');
    hShape.className = 'ale-section-label';
    hShape.textContent = 'Eye shape';
    panel.append(hShape);

    const shapeRow = document.createElement('div');
    shapeRow.className = 'ale-choice-row';
    shapeRow.setAttribute('role', 'group');
    shapeRow.setAttribute('aria-label', 'Eye shape');
    for (const row of (cat.eyes || [])) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ale-choice-card';
        btn.dataset.eyes = row.id;
        btn.setAttribute('aria-pressed', String(draft.look.eyes === row.id));
        const title = document.createElement('span');
        title.className = 'ale-choice-title';
        title.textContent = row.label;
        btn.append(title);
        btn.addEventListener('click', () => {
            if (draft.look.eyes === row.id && !draft.followingHousehold && !draft.resetHousehold) return;
            mutateDraft(lk => { lk.eyes = row.id; });
            renderActivePanel();
        });
        shapeRow.append(btn);
    }
    panel.append(shapeRow);

    const hIris = document.createElement('p');
    hIris.className = 'ale-section-label';
    hIris.textContent = 'Eye colour';
    panel.append(hIris);

    const grid = document.createElement('div');
    grid.className = 'ale-swatch-grid';
    grid.setAttribute('role', 'group');
    grid.setAttribute('aria-label', 'Eye colour swatches');
    for (const row of (cat.irises || [])) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ale-swatch-btn';
        btn.dataset.iris = row.id;
        btn.setAttribute('aria-pressed', String(draft.look.iris === row.id));
        btn.setAttribute('aria-label', row.label);
        const dot = document.createElement('span');
        dot.className = 'ale-swatch-dot';
        dot.style.backgroundColor = row.id;
        const name = document.createElement('span');
        name.className = 'ale-swatch-name';
        name.textContent = row.label;
        btn.append(dot, name);
        btn.addEventListener('click', () => {
            if (draft.look.iris === row.id && !draft.followingHousehold && !draft.resetHousehold) return;
            mutateDraft(lk => { lk.iris = row.id; });
            renderActivePanel();
        });
        grid.append(btn);
    }
    panel.append(grid);

    panel.append(makeColorPickerRow({
        id: 'ale-iris-picker',
        label: 'Any eye colour',
        value: draft.look.iris,
        onPick: (hex, push, meta) => {
            mutateDraft(lk => { lk.iris = hex; }, { recordUndo: push, coalesced: !!(meta && meta.dragging) });
            grid.querySelectorAll('.ale-swatch-btn').forEach(b => {
                b.setAttribute('aria-pressed', String(b.dataset.iris === hex));
            });
        },
    }));
}

function renderFinishPanel(panel) {
    const cat = catalogueCache;
    const h = document.createElement('p');
    h.className = 'ale-section-label';
    h.textContent = 'Glass finish';
    panel.append(h);

    const list = document.createElement('div');
    list.className = 'ale-finish-list';
    list.setAttribute('role', 'group');
    list.setAttribute('aria-label', 'Glass finish');
    for (const row of (cat.finishes || [])) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ale-choice-card';
        btn.dataset.finish = row.id;
        btn.setAttribute('aria-pressed', String(draft.look.finish === row.id));
        const title = document.createElement('span');
        title.className = 'ale-choice-title';
        title.textContent = row.label;
        const desc = document.createElement('span');
        desc.className = 'ale-choice-desc';
        desc.textContent = FINISH_DESCRIPTIONS[row.id] || '';
        btn.append(title, desc);
        btn.addEventListener('click', () => {
            if (draft.look.finish === row.id && !draft.followingHousehold && !draft.resetHousehold) return;
            mutateDraft(lk => { lk.finish = row.id; });
            renderActivePanel();
        });
        list.append(btn);
    }
    panel.append(list);
}

function renderPartPanel(panel, partKind) {
    const cat = catalogueCache;
    const groupKey = PART_GROUP_KEY[partKind];
    const items = cat[groupKey] || [];
    const worn = draft.look[partKind];
    const wornRow = worn ? items.find(r => r.id === worn.id) : null;

    // Compact header row with quick jump to colour controls when worn
    const hdrRow = document.createElement('div');
    hdrRow.className = 'ale-part-header-row';
    const secLbl = document.createElement('p');
    secLbl.className = 'ale-section-label';
    secLbl.textContent = partKind === 'glasses' ? 'Glasses' : (partKind === 'hat' ? 'Hats' : 'Scarves');
    hdrRow.append(secLbl);

    let colorBox = null;
    if (worn && wornRow) {
        const jumpBtn = document.createElement('button');
        jumpBtn.type = 'button';
        jumpBtn.className = 'ale-part-color-jump';
        jumpBtn.setAttribute('aria-label', 'Jump to ' + wornRow.label + ' colour');
        const jDot = document.createElement('span');
        jDot.className = 'ale-part-color-jump-dot';
        jDot.style.backgroundColor = worn.color;
        jumpBtn.append(jDot, document.createTextNode(wornRow.label + ' colour ↓'));
        jumpBtn.addEventListener('click', () => {
            if (colorBox && typeof colorBox.scrollIntoView === 'function') {
                colorBox.scrollIntoView({ behavior: isReducedMotion() ? 'auto' : 'smooth', block: 'nearest' });
            }
        });
        hdrRow.append(jumpBtn);
    }
    panel.append(hdrRow);

    const grid = document.createElement('div');
    grid.className = 'ale-part-grid';
    grid.setAttribute('role', 'group');
    grid.setAttribute('aria-label', partKind.charAt(0).toUpperCase() + partKind.slice(1) + ' choices');

    const observedJobs = new Map();
    const useIo = webglAvailable && typeof IntersectionObserver === 'function';
    if (useIo) {
        thumbIo = new IntersectionObserver(entries => {
            for (const entry of entries) {
                if (!entry.isIntersecting) continue;
                const job = observedJobs.get(entry.target);
                if (!job) continue;
                observedJobs.delete(entry.target);
                try { thumbIo.unobserve(entry.target); } catch (_) { /* ignore */ }
                enqueueThumbTile(entry.target, job.img, job.fallback, partKind, job.look, job.cacheKey);
            }
        }, { root: panel, rootMargin: '80px' });
    }

    const addTile = ({ id, label, color, isNone }) => {
        const selected = isNone ? !worn : !!(worn && worn.id === id);
        const tile = document.createElement('button');
        tile.type = 'button';
        tile.className = 'ale-part-tile';
        tile.dataset.partKind = partKind;
        tile.dataset.partId = isNone ? 'none' : id;
        tile.setAttribute('aria-pressed', String(selected));
        tile.setAttribute('aria-label', isNone ? ('No ' + partKind) : label);

        const wrap = document.createElement('span');
        wrap.className = 'ale-part-thumb-wrap';
        wrap.setAttribute('aria-hidden', 'true');

        const img = document.createElement('img');
        img.className = 'ale-part-thumb-img';
        img.setAttribute('alt', '');
        img.hidden = true;

        const fallback = document.createElement('span');
        fallback.className = 'ale-part-thumb-fallback';
        if (isNone) {
            fallback.textContent = '∅';
        } else {
            fallback.style.backgroundColor = color;
        }
        wrap.append(img, fallback);

        const lbl = document.createElement('span');
        lbl.className = 'ale-part-label';
        lbl.textContent = label;

        tile.append(wrap, lbl);
        tile.addEventListener('click', () => {
            if (isNone) {
                if (!draft.look[partKind] && !draft.followingHousehold && !draft.resetHousehold) return;
                mutateDraft(lk => { lk[partKind] = null; });
            } else {
                const cur = draft.look[partKind];
                if (cur && cur.id === id && !draft.followingHousehold && !draft.resetHousehold) return;
                const nextColor = (cur && cur.id === id) ? cur.color : color.toLowerCase();
                mutateDraft(lk => { lk[partKind] = { id, color: nextColor }; });
            }
            renderActivePanel();
        });
        grid.append(tile);

        // Queue real-Drop thumbnail if WebGL is active
        if (webglAvailable && controller) {
            const tileColor = isNone ? '' : (selected && worn ? worn.color : color.toLowerCase());
            const cacheKey = makeThumbKey(draft.look, partKind, isNone ? '' : id, tileColor, currentDark);
            if (thumbCache.has(cacheKey)) {
                applyThumbImg(img, fallback, thumbCache.get(cacheKey));
            } else {
                const tLook = buildThumbLook(draft.look, partKind, isNone ? null : id, tileColor);
                if (thumbIo) {
                    observedJobs.set(tile, { img, fallback, look: tLook, cacheKey });
                    thumbIo.observe(tile);
                } else {
                    enqueueThumbTile(tile, img, fallback, partKind, tLook, cacheKey, { priority: true });
                }
            }
        }
    };

    // "None" is always the first choice in each part group.
    addTile({ id: null, label: 'None', color: '', isNone: true });
    for (const row of items) {
        addTile({ id: row.id, label: row.label, color: row.color, isNone: false });
    }
    panel.append(grid);

    // Colour picker & swatches for the currently worn part — placed right below the thumbnails
    if (worn && wornRow) {
        colorBox = document.createElement('div');
        colorBox.className = 'ale-part-color-box';

        const ch = document.createElement('p');
        ch.className = 'ale-section-label';
        ch.textContent = wornRow.label + ' colour';
        colorBox.append(ch);

        const seen = new Set();
        const swatchList = [];
        const addSw = (id, label) => {
            const k = String(id).toLowerCase();
            if (seen.has(k)) return;
            seen.add(k);
            swatchList.push({ id: k, label });
        };
        addSw(wornRow.color, wornRow.label + ' default');
        for (const r of (cat.tints || [])) addSw(r.id, r.label);
        for (const r of (cat.irises || [])) addSw(r.id, r.label);

        const miniGrid = document.createElement('div');
        miniGrid.className = 'ale-mini-swatches';
        miniGrid.setAttribute('role', 'group');
        miniGrid.setAttribute('aria-label', wornRow.label + ' colour swatches');
        for (const sw of swatchList) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'ale-mini-swatch';
            btn.dataset.partColor = sw.id;
            btn.setAttribute('aria-pressed', String(worn.color === sw.id));
            btn.setAttribute('aria-label', sw.label);
            const dot = document.createElement('span');
            dot.className = 'ale-mini-dot';
            dot.style.backgroundColor = sw.id;
            btn.append(dot);
            btn.addEventListener('click', () => {
                if (draft.look[partKind] && draft.look[partKind].color === sw.id) return;
                mutateDraft(lk => {
                    if (lk[partKind]) lk[partKind] = { id: lk[partKind].id, color: sw.id };
                });
                renderActivePanel();
            });
            miniGrid.append(btn);
        }
        colorBox.append(miniGrid);

        const refreshWornTileThumb = (hex) => {
            if (!isOpen || !draft || !draft.look[partKind]) return;
            const curPart = draft.look[partKind];
            const tile = grid.querySelector(`.ale-part-tile[data-part-id="${curPart.id}"]`);
            if (!tile) return;
            const img = tile.querySelector('.ale-part-thumb-img');
            const fallback = tile.querySelector('.ale-part-thumb-fallback');
            if (fallback) fallback.style.backgroundColor = hex;
            const jumpDot = hdrRow.querySelector('.ale-part-color-jump-dot');
            if (jumpDot) jumpDot.style.backgroundColor = hex;
            if (webglAvailable && controller && img) {
                const cacheKey = makeThumbKey(draft.look, partKind, curPart.id, hex, currentDark);
                const tLook = buildThumbLook(draft.look, partKind, curPart.id, hex);
                enqueueThumbTile(tile, img, fallback, partKind, tLook, cacheKey, { priority: true });
            }
        };

        const isOwnColor = worn.color === wornRow.color.toLowerCase();
        colorBox.append(makeColorPickerRow({
            id: 'ale-' + partKind + '-color-picker',
            label: 'Any colour',
            value: worn.color,
            onPick: (hex, push, meta) => {
                const dragging = !!(meta && meta.dragging);
                mutateDraft(lk => {
                    if (lk[partKind]) lk[partKind] = { id: lk[partKind].id, color: hex };
                }, { recordUndo: push, coalesced: dragging });
                miniGrid.querySelectorAll('.ale-mini-swatch').forEach(b => {
                    b.setAttribute('aria-pressed', String(b.dataset.partColor === hex));
                });
                const rb = colorBox.querySelector('[data-ale-reset-color]');
                if (rb) rb.disabled = hex === wornRow.color.toLowerCase();
                const jumpDot = hdrRow.querySelector('.ale-part-color-jump-dot');
                if (jumpDot) jumpDot.style.backgroundColor = hex;
                if (partThumbSettleTimer !== null) {
                    clearTimeout(partThumbSettleTimer);
                    partThumbSettleTimer = null;
                }
                if (!dragging) {
                    refreshWornTileThumb(hex);
                } else {
                    partThumbSettleTimer = setTimeout(() => {
                        partThumbSettleTimer = null;
                        refreshWornTileThumb(hex);
                    }, 220);
                }
            },
            resetLabel: 'Back to its own colour',
            resetDisabled: isOwnColor,
            onReset: () => {
                const defHex = wornRow.color.toLowerCase();
                if (draft.look[partKind] && draft.look[partKind].color === defHex) return;
                mutateDraft(lk => {
                    if (lk[partKind]) lk[partKind] = { id: lk[partKind].id, color: defHex };
                });
                renderActivePanel();
            },
        }));
        panel.append(colorBox);
    }
}

function renderActivePanel() {
    clearThumbObserver();
    const panel = q('.ale-panel');
    if (!panel || !draft || !catalogueCache) return;
    panel.replaceChildren();
    panel.setAttribute('aria-labelledby', 'ale-tab-' + activeGroup);
    if (activeGroup === 'colour') renderColourPanel(panel);
    else if (activeGroup === 'eyes') renderEyesPanel(panel);
    else if (activeGroup === 'finish') renderFinishPanel(panel);
    else if (PART_GROUP_KEY[activeGroup]) renderPartPanel(panel, activeGroup);
    syncHeaderAndActions();
}

// ---------------------------------------------------------------------------
// Actions: Surprise me, Start over, Undo, Same as household, Scope, Save
// ---------------------------------------------------------------------------

function pickDifferent(list, currentId) {
    if (!list || !list.length) return null;
    const pool = list.length > 1 ? list.filter(item => item.id !== currentId) : list;
    return pool[Math.floor(Math.random() * pool.length)] || list[0];
}

function doSurpriseMe() {
    if (!draft || !catalogueCache || saving) return;
    const cat = catalogueCache;
    const tint = pickDifferent(cat.tints, draft.look.tint);
    const iris = pickDifferent(cat.irises, draft.look.iris);
    const finish = cat.finishes[Math.floor(Math.random() * cat.finishes.length)];
    const eyes = cat.eyes[Math.floor(Math.random() * cat.eyes.length)];

    // Pick a pleasing outfit: always at least a hat or scarf/glasses, never cluttered beyond 2-3 cohesive parts.
    const hat = pickDifferent(cat.hats, draft.look.hat && draft.look.hat.id);
    const wearGlasses = Math.random() < 0.55;
    const wearScarf = Math.random() < 0.60;
    const glasses = wearGlasses ? pickDifferent(cat.glasses, draft.look.glasses && draft.look.glasses.id) : null;
    const scarf = wearScarf ? pickDifferent(cat.scarves, draft.look.scarf && draft.look.scarf.id) : null;

    mutateDraft(lk => {
        if (tint) lk.tint = tint.id;
        if (iris) lk.iris = iris.id;
        if (finish) lk.finish = finish.id;
        if (eyes) lk.eyes = eyes.id;
        lk.hat = hat ? { id: hat.id, color: hat.color.toLowerCase() } : null;
        lk.glasses = glasses ? { id: glasses.id, color: glasses.color.toLowerCase() } : null;
        lk.scarf = scarf ? { id: scarf.id, color: scarf.color.toLowerCase() } : null;
    });
    renderActivePanel();
}

function doStartOver() {
    if (!draft || !catalogueCache || saving) return;
    const def = cloneLook(catalogueCache.default, catalogueCache);
    if (scope === 'household') {
        if (draft.resetHousehold && JSON.stringify(draft.look) === JSON.stringify(def)) return;
        pushUndo();
        draft = { look: def, followingHousehold: false, resetHousehold: true };
    } else {
        if (!draft.followingHousehold && JSON.stringify(draft.look) === JSON.stringify(def)) return;
        pushUndo();
        draft = { look: def, followingHousehold: false, resetHousehold: false };
    }
    setError('');
    syncPreviewLive();
    renderActivePanel();
}

function doSameAsHousehold() {
    if (!draft || !catalogueCache || saving || scope !== 'me') return;
    if (draft.followingHousehold) return;
    pushUndo();
    const hhLook = cloneLook(serverData && serverData.household && serverData.household.look, catalogueCache);
    draft = { look: hhLook, followingHousehold: true, resetHousehold: false };
    setError('');
    syncPreviewLive();
    renderActivePanel();
}

function doUndo() {
    if (!undoStack.length || saving) return;
    draft = undoStack.pop();
    setError('');
    syncPreviewLive();
    renderActivePanel();
}

async function switchScope(nextScope) {
    if (saving || nextScope === scope) return;
    if (nextScope === 'household' && !(serverData && serverData.can_set_household)) return;
    if (isDirty()) {
        const ok = typeof window.promptConfirm === 'function'
            ? await window.promptConfirm(
                'Switch without saving?',
                'You have unsaved changes to ' + (scope === 'household' ? "the household's Argyle." : 'your Argyle.'),
                'Switch',
                'Stay',
            )
            : false;
        if (!ok) return;
    }
    scope = nextScope;
    undoStack = [];
    baseline = buildBaselineForScope(scope, serverData, catalogueCache);
    draft = cloneSnapshot(baseline, catalogueCache);
    setError('');
    syncPreviewLive();
    renderActivePanel();
}

async function doSave() {
    if (!draft || saving) return;
    const myGen = sessionGen;
    const myMember = openedMemberId;
    const myScope = scope;
    saving = true;
    setError('');
    syncHeaderAndActions();
    try {
        const endpoint = myScope === 'household' ? 'api/argyle/look' : 'api/argyle/look/me';
        const bodyLook = (myScope === 'me' && draft.followingHousehold) || (myScope === 'household' && draft.resetHousehold)
            ? null
            : cloneLook(draft.look, catalogueCache);
        const res = await fetch(resolveApiBase() + endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ look: bodyLook }),
        });
        if (myGen !== sessionGen || (myMember && getCurrentMemberId() !== myMember)) {
            saving = false;
            return;
        }
        if (!res) throw new Error('Could not reach the server.');
        const data = await res.json().catch(() => ({}));
        if (myGen !== sessionGen || (myMember && getCurrentMemberId() !== myMember)) {
            saving = false;
            return;
        }
        if (!res.ok) {
            throw new Error(data.detail || ('Could not save Argyle (HTTP ' + res.status + ').'));
        }
        serverData = data;
        baseline = buildBaselineForScope(myScope, serverData, catalogueCache);
        draft = cloneSnapshot(baseline, catalogueCache);
        undoStack = [];
        window.ArgyleCharacter?.applyLookState?.(data, myMember ? { memberId: myMember } : {});
        const captureJobs = [];
        if (data.chosen && !data.pictures && data.key && data.look && (data.own || !data.can_set_household)) {
            captureJobs.push({ key: data.picture_key || data.key, look: data.look });
        }
        if (myScope === 'household' && data.household && data.household.chosen && !data.household.pictures && data.household.key) {
            if (!captureJobs.some(j => j.key === (data.household.picture_key || data.household.key))) {
                captureJobs.push({ key: data.household.picture_key || data.household.key, look: data.household.look });
            }
        }
        saving = false;
        forceClose({ captureJobs });
    } catch (err) {
        if (myGen !== sessionGen) {
            saving = false;
            return;
        }
        saving = false;
        setError((err && err.message) || 'Could not save Argyle.');
        syncHeaderAndActions();
    }
}

async function requestClose({ fromPopstate = false } = {}) {
    if (!isOpen) return false;
    // Back has already moved. Restore ownership immediately, including while a
    // confirmation is pending; an accepted close consumes this entry once.
    if (fromPopstate && pushedHistory) {
        try { history.pushState({ argyleEditor: true }, ''); } catch (_) { /* ignore */ }
        fromPopstate = false;
    }
    if (closing || saving) {
        return false;
    }
    const myGen = sessionGen;
    if (isDirty()) {
        closing = true;
        let leave = false;
        try {
            leave = typeof window.promptConfirm === 'function'
                ? await window.promptConfirm(
                    'Leave without saving?',
                    'Your changes to Argyle have not been saved.',
                    'Leave',
                    'Keep editing',
                )
                : true;
        } finally {
            closing = false;
        }
        if (myGen !== sessionGen || !isOpen) return true;
        if (!leave) {
            return false;
        }
    }
    forceClose({ fromPopstate });
    return true;
}

export function forceClose({ fromPopstate = false, captureJobs = null } = {}) {
    sessionGen++;
    if (previewAbort && !controller) previewAbort.abort();
    previewAbort = null;
    if (previewSyncRaf !== null) {
        if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(previewSyncRaf);
        previewSyncRaf = null;
    }
    if (partThumbSettleTimer !== null) {
        clearTimeout(partThumbSettleTimer);
        partThumbSettleTimer = null;
    }
    const wasOpen = isOpen;
    isOpen = false;
    closing = false;
    saving = false;
    openedMemberId = null;
    draft = null;
    baseline = null;
    serverData = null;
    undoStack = [];
    clearThumbObserver();
    thumbCache.clear();

    if (themeObserver) {
        try { themeObserver.disconnect(); } catch (_) { /* ignore */ }
        themeObserver = null;
    }

    if (controller) {
        try {
            if (captureJobs && captureJobs.length) controller.release({ captureJobs });
            else controller.release();
        } catch (_) { /* ignore */ }
        controller = null;
    }
    webglAvailable = false;

    if (root) {
        root.hidden = true;
    }

    // Restore inert on page siblings BEFORE returning focus to opener!
    setPageInert(false);

    if (pushedHistory && !fromPopstate) {
        pushedHistory = false;
        try {
            if (history.state && history.state.argyleEditor) {
                pendingPopCount++;
                history.back();
            }
        } catch (_) { /* ignore */ }
    } else {
        pushedHistory = false;
    }

    if (wasOpen) {
        const target = isElementFocusable(openerEl) ? openerEl
            : (isElementFocusable(fallbackOpenerEl) ? fallbackOpenerEl : null);
        if (target) {
            try { target.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
        }
    }
    openerEl = null;
    fallbackOpenerEl = null;
}

function cycleMood() {
    if (!controller || !webglAvailable) return;
    if (isReducedMotion()) {
        controller.setMood('idle');
        const pill = q('.ale-preview-mood-pill');
        if (pill) pill.textContent = 'Reduced motion (still)';
        return;
    }
    moodIdx = (moodIdx + 1) % MOOD_CYCLE.length;
    const mood = MOOD_CYCLE[moodIdx];
    controller.setMood(mood);
    const pill = q('.ale-preview-mood-pill');
    if (pill) pill.textContent = MOOD_LABELS[mood] || mood;
}

// ---------------------------------------------------------------------------
// DOM Construction
// ---------------------------------------------------------------------------

function ensureDom() {
    if (root) return root;
    root = document.createElement('section');
    root.id = 'argyle-look-editor';
    root.className = 'ale-overlay';
    root.setAttribute('role', 'dialog');
    root.setAttribute('aria-modal', 'true');
    root.setAttribute('aria-labelledby', 'ale-title');
    root.hidden = true;

    const tabsHtml = GROUPS.map((g, idx) =>
        `<button type="button" role="tab" id="ale-tab-${g.id}" class="ale-tab" data-group="${g.id}" `
        + `aria-selected="${idx === 0 ? 'true' : 'false'}" aria-controls="ale-panel" tabindex="${idx === 0 ? '0' : '-1'}">${g.label}</button>`
    ).join('');

    root.innerHTML = ''
        + '<header class="ale-header">'
        +   '<button type="button" class="ale-back-btn" aria-label="Close Argyle editor">‹ Back</button>'
        +   '<div class="ale-title-wrap">'
        +     '<h1 id="ale-title" class="ale-title" tabindex="-1">Your Argyle</h1>'
        +     '<p class="ale-subtitle"></p>'
        +   '</div>'
        +   '<button type="button" class="ale-save-btn">Save</button>'
        + '</header>'
        + '<div class="ale-scope-wrap" hidden>'
        +   '<div class="ale-scope-seg" role="group" aria-label="Whose Argyle to dress">'
        +     '<button type="button" class="ale-scope-btn" data-scope="me" aria-pressed="true">Yours</button>'
        +     '<button type="button" class="ale-scope-btn" data-scope="household" aria-pressed="false">The household\u2019s</button>'
        +   '</div>'
        +   '<p class="ale-household-banner" role="note" hidden>The household\u2019s \u2014 shown on the wall and for anyone who has not chosen their own.</p>'
        + '</div>'
        + '<p class="ale-error" role="alert" hidden></p>'
        + '<div class="ale-preview-area">'
        +   '<button type="button" class="ale-preview-btn" aria-label="Tap to see Argyle move">'
        +     '<div class="ale-preview-stage"></div>'
        +     '<span class="ale-preview-mood-pill" aria-hidden="true">Tap to see Argyle move</span>'
        +   '</button>'
        +   '<div class="ale-nowebgl-box" role="status" hidden>'
        +     '<p class="ale-nowebgl-note">Live preview cannot be shown on this device. Your choices still work and will be saved.</p>'
        +     '<div class="ale-nowebgl-summary"></div>'
        +   '</div>'
        +   '<div class="ale-actions-bar">'
        +     '<button type="button" class="ale-action-chip" data-ale-action="undo" aria-label="Undo last change" disabled>Undo</button>'
        +     '<button type="button" class="ale-action-chip" data-ale-action="surprise">Surprise me</button>'
        +     '<button type="button" class="ale-action-chip" data-ale-action="start-over">Start over</button>'
        +     '<button type="button" class="ale-action-chip" data-ale-action="same-household" aria-label="Same as the household" hidden>Use household</button>'
        +   '</div>'
        + '</div>'
        + '<div class="ale-sheet">'
        +   `<div class="ale-tabs" role="tablist" aria-label="Argyle appearance groups">${tabsHtml}</div>`
        +   '<div id="ale-panel" class="ale-panel" role="tabpanel" aria-labelledby="ale-tab-colour"></div>'
        + '</div>';

    document.body.appendChild(root);

    q('.ale-back-btn').addEventListener('click', () => { void requestClose(); });
    q('.ale-save-btn').addEventListener('click', () => { void doSave(); });
    q('.ale-preview-btn').addEventListener('click', cycleMood);
    q('[data-ale-action="undo"]').addEventListener('click', doUndo);
    q('[data-ale-action="surprise"]').addEventListener('click', doSurpriseMe);
    q('[data-ale-action="start-over"]').addEventListener('click', doStartOver);
    q('[data-ale-action="same-household"]').addEventListener('click', doSameAsHousehold);

    root.querySelectorAll('.ale-scope-btn').forEach(btn => {
        btn.addEventListener('click', () => { void switchScope(btn.dataset.scope); });
    });

    const tabList = q('.ale-tabs');
    tabList.addEventListener('click', e => {
        const tab = e.target && e.target.closest ? e.target.closest('.ale-tab') : null;
        if (!tab || !tab.dataset.group) return;
        activeGroup = tab.dataset.group;
        renderActivePanel();
    });
    tabList.addEventListener('keydown', e => {
        const tab = e.target && e.target.closest ? e.target.closest('.ale-tab') : null;
        if (!tab) return;
        const idx = GROUPS.findIndex(g => g.id === tab.dataset.group);
        if (idx < 0) return;
        let nextIdx = idx;
        if (e.key === 'ArrowRight') nextIdx = (idx + 1) % GROUPS.length;
        else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + GROUPS.length) % GROUPS.length;
        else if (e.key === 'Home') nextIdx = 0;
        else if (e.key === 'End') nextIdx = GROUPS.length - 1;
        else return;
        e.preventDefault();
        activeGroup = GROUPS[nextIdx].id;
        renderActivePanel();
        const nextTab = q('#ale-tab-' + activeGroup);
        if (nextTab && typeof nextTab.focus === 'function') nextTab.focus();
    });

    if (!popstateBound && typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
        popstateBound = true;
        window.addEventListener('popstate', () => {
            if (pendingPopCount > 0) {
                pendingPopCount--;
                return;
            }
            if (isOpen && pushedHistory) {
                void requestClose({ fromPopstate: true });
            }
        });
    }
    if (!keydownBound && typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
        keydownBound = true;
        document.addEventListener('keydown', e => {
            if (!isOpen) return;
            // Let a modal prompt (like promptConfirm) on top own keyboard input.
            if (document.querySelector('.pwa-prompt-overlay')) return;
            if (e.key === 'Escape') {
                e.preventDefault();
                void requestClose();
                return;
            }
            if (e.key === 'Tab') {
                const focusable = getFocusableElements();
                if (!focusable.length) {
                    e.preventDefault();
                    return;
                }
                const first = focusable[0];
                const last = focusable[focusable.length - 1];
                const active = document.activeElement;
                if (e.shiftKey) {
                    if (active === first || !root.contains(active) || active === q('#ale-title')) {
                        e.preventDefault();
                        last.focus();
                    }
                } else {
                    if (active === last || !root.contains(active)) {
                        e.preventDefault();
                        first.focus();
                    }
                }
            }
        });
    }

    return root;
}

function bindThemeWatch() {
    currentDark = readPageDark();
    if (themeObserver) {
        try { themeObserver.disconnect(); } catch (_) { /* ignore */ }
        themeObserver = null;
    }
    if (typeof MutationObserver === 'function' && typeof document !== 'undefined' && document.documentElement) {
        try {
            themeObserver = new MutationObserver(() => {
                const next = readPageDark();
                if (next !== currentDark) {
                    currentDark = next;
                    if (isOpen && PART_GROUP_KEY[activeGroup]) renderActivePanel();
                }
            });
            themeObserver.observe(document.documentElement, {
                attributes: true,
                attributeFilter: ['class', 'data-theme'],
            });
        } catch (_) { themeObserver = null; }
    }
}

export async function open(opts = {}) {
    if (isOpen) return true;
    ensureCssLoaded();
    const myGen = ++sessionGen;
    const myMember = getCurrentMemberId();
    const reqOpener = opts.opener || (typeof document !== 'undefined' ? document.activeElement : null);
    const reqFallbackOpener = opts.fallbackOpener || null;
    let cat, data;
    try {
        [cat, data] = await Promise.all([loadCatalogue(), loadServerLook()]);
    } catch (err) {
        if (myGen !== sessionGen) return false;
        if (typeof window !== 'undefined' && typeof window.showGlobalAlert === 'function') {
            window.showGlobalAlert((err && err.message) || 'Could not open the Argyle editor.');
        }
        return false;
    }
    if (myGen !== sessionGen || (myMember && getCurrentMemberId() !== myMember)) {
        return false;
    }

    openedMemberId = myMember;
    serverData = data;
    window.ArgyleCharacter?.applyLookState?.(data, myMember ? { memberId: myMember } : {});
    scope = (opts.scope === 'household' && data.can_set_household) ? 'household' : 'me';
    activeGroup = GROUPS.some(g => g.id === opts.group) ? opts.group : 'colour';
    moodIdx = 0;
    undoStack = [];
    baseline = buildBaselineForScope(scope, serverData, cat);
    draft = cloneSnapshot(baseline, cat);

    openerEl = reqOpener;
    fallbackOpenerEl = reqFallbackOpener;
    ensureDom();
    bindThemeWatch();
    setError('');
    syncHeaderAndActions();

    root.hidden = false;
    isOpen = true;
    closing = false;
    saving = false;
    setPageInert(true);

    try {
        history.pushState({ argyleEditor: true }, '');
        pushedHistory = true;
    } catch (_) {
        pushedHistory = false;
    }

    // Borrow the ONE shared renderer from window.ArgyleCharacter (no second context!).
    const stageEl = q('.ale-preview-stage');
    const previewBtn = q('.ale-preview-btn');
    const noWebglBox = q('.ale-nowebgl-box');
    const moodPill = q('.ale-preview-mood-pill');
    if (moodPill) {
        moodPill.textContent = isReducedMotion() ? 'Reduced motion (still)' : MOOD_LABELS.idle;
    }

    const myAbort = new AbortController();
    previewAbort = myAbort;
    let acquired;
    const previewStatus = available => {
        if (!isOpen || myGen !== sessionGen) return;
        webglAvailable = !!available;
        if (previewBtn) previewBtn.hidden = !webglAvailable;
        if (noWebglBox) noWebglBox.hidden = webglAvailable;
        syncNoWebglSummary();
    };
    if (window.ArgyleCharacter && typeof window.ArgyleCharacter.acquireForEditor === 'function') {
        acquired = await window.ArgyleCharacter.acquireForEditor(stageEl, { initialLook: draft.look,
            signal: myAbort.signal, onAvailabilityChange: previewStatus });
    } else {
        acquired = { webglAvailable: false, reason: 'unavailable', release() {} };
    }
    if (!isOpen || myGen !== sessionGen) {
        if (acquired) { try { acquired.release(); } catch (_) { /* ignore */ } }
        return false;
    }
    controller = acquired;

    webglAvailable = !!(controller && controller.webglAvailable);
    if (previewBtn) previewBtn.hidden = !webglAvailable;
    if (noWebglBox) noWebglBox.hidden = webglAvailable;

    syncNoWebglSummary();
    renderActivePanel();

    const titleEl = q('#ale-title');
    if (titleEl && typeof titleEl.focus === 'function') {
        try { titleEl.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
    }
    return true;
}

export function close(opts = {}) {
    if (opts && opts.force) {
        forceClose();
        return Promise.resolve(true);
    }
    return requestClose();
}

export function isHandlingPop() {
    return (isOpen && pushedHistory) || pendingPopCount > 0;
}

export function _stats() {
    return {
        isOpen,
        scope,
        activeGroup,
        dirty: isDirty(),
        webglAvailable,
        undoDepth: undoStack.length,
        thumbCacheSize: thumbCache.size,
        lastGroupThumbMs,
        lastGroupThumbCount,
        lastGroupThumbName,
        draft: draft ? cloneSnapshot(draft, catalogueCache) : null,
        baseline: baseline ? cloneSnapshot(baseline, catalogueCache) : null,
    };
}

export function _resetForTests() {
    forceClose({ fromPopstate: true });
    pendingPopCount = 0;
    catalogueCache = null;
    thumbCache.clear();
    lastGroupThumbMs = 0;
    lastGroupThumbCount = 0;
    lastGroupThumbName = '';
    if (root && root.parentNode) root.remove();
    root = null;
}

const api = {
    open,
    close,
    forceClose,
    isOpen: () => isOpen,
    isHandlingPop,
    _stats,
    _resetForTests,
};

if (typeof window !== 'undefined') {
    window.ArgyleEditor = api;
}

export default api;
