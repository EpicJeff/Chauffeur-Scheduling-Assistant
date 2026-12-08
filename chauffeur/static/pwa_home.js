/* Argyle home: ask, and it shows you a card (docs/design/argyle-home.md). */
(() => {
    'use strict';

    const ARGYLE_ID = 'argyle';
    const RECENT_MAX = 4;
    const LONG_PRESS_MS = 500;
    const OFFLINE_TEXT = "I can't reach Argyle right now. The chips still work.";

    const CARD_META = {
        next_thing: { title: 'Next thing', icon: '⚡', view: 'myday' },
        needs_you: { title: 'Needs you', icon: '🔔', view: 'myday' },
        day: { title: 'Your day', icon: '📅', view: 'myday' },
        plan_day: { title: 'Plan', icon: '🚗', view: 'family' },
        drive: { title: 'Drive', icon: '🚗', view: 'myday' },
        chores: { title: 'Chores', icon: '🧹', view: 'chores', screen: 'chores' },
        lists: { title: 'Lists', icon: '🛒', view: 'chores', screen: 'lists' },
        tasks: { title: 'Household tasks', icon: '☑️', view: 'chores', screen: 'tasks' },
        projects: { title: 'Projects', icon: '📋', view: 'chores', screen: 'projects' },
        rewards: { title: 'Rewards', icon: '🎁', view: 'chores', screen: 'rewards' },
    };

    const CHIPS = [
        { label: 'My day', ask: 'My day' },
        { label: "Who's driving", ask: "Who's driving" },
        { label: 'Dinner', ask: "What's for dinner?" },
        { label: 'Chores', ask: 'Chores' },
        { label: 'Lists', ask: 'Lists' },
    ];

    const channels = new Map();
    const refreshedReplies = new Set();

    let root = null;
    let opened = false;
    let mode = 'greeting';
    let member = null;
    let channelId = null;
    let epoch = 0;
    let turn = 0;
    let afterId = null;
    let replyId = null;
    let replyCardJson = null;
    let recordingReplySeen = false;
    let voiceRec = 0;
    let timer = null;
    let activeSendTurn = null;
    let dmTurn = null;
    let streamPending = false;
    let speechNote = '';
    let voiceLive = false;
    let talkPending = false;
    let voiceState = 'idle';
    let activeRestore = null;
    let activeCard = null;
    let contextCleared = false;
    let queryLanded = false;
    let lastDismissed = null;
    let greetingCandidates = [];
    let greetingIdx = 0;
    let recent = [];
    let keptCards = [];
    let confirmOpen = false;
    let popBound = false;

    const base = () => (typeof apiBase === 'string' ? apiBase : '');
    const currentId = () => (typeof selectedMemberId !== 'undefined' ? selectedMemberId : null);
    const currentMember = () => (typeof membersData !== 'undefined' && Array.isArray(membersData)
        ? membersData.find(m => m.id === currentId()) || null : null);
    const live = gen => opened && gen === epoch && member === currentId();
    const q = sel => (root ? root.querySelector(sel) : null);

    function isAdultAllowed() {
        if (!currentId()) return false;
        if (typeof pwaIsAdult === 'function' && !pwaIsAdult()) return false;
        if (typeof currentMemberRole === 'function' && currentMemberRole() === 'child') return false;
        if (typeof pwaOrbAllowed === 'function' && !pwaOrbAllowed()) return false;
        return true;
    }

    function isEnabled() {
        if (!isAdultAllowed()) return false;
        const me = currentMember();
        return !!(me && me.argyle_home);
    }

    function newestReply(messages, anchorId) {
        if (typeof pwaArgyleNewestReply === 'function') {
            return pwaArgyleNewestReply(messages, anchorId, ARGYLE_ID);
        }
        const after = anchorId == null ? -1 : messages.findIndex(m => m.id === anchorId);
        if (anchorId != null && after < 0) return null;
        for (let i = messages.length - 1; i > after; i--) {
            if (messages[i].sender_member_id === ARGYLE_ID && messages[i].id !== anchorId) return messages[i];
        }
        return null;
    }

    function cardMeta(card) {
        if (card === 'built_card') return { title: 'Card', icon: '✨', view: 'myday' };
        return CARD_META[card] || { title: String(card || 'Card'), icon: '✨', view: 'myday' };
    }

    function cardLabel(card, params) {
        const p = params || {};
        if (card === 'day' || card === 'plan_day') {
            if (p.date === 'tomorrow') return 'Tomorrow';
            if (p.date && p.date !== 'today') return p.date;
            return 'Today';
        }
        if (card === 'chores' && p.segment === 'check') return 'Chores to check';
        if (card === 'chores' && p.segment === 'available') return 'Available chores';
        return cardMeta(card).title;
    }

    function cardTileTitle(card, params) {
        const p = params || {};
        if ((card === 'day' || card === 'plan_day') && p.date === 'tomorrow') return 'Tomorrow';
        return cardMeta(card).title;
    }

    function builtAsOfMeta(card, fallback) {
        if (card && card.as_of && typeof pwaBuiltFormatAsOf === 'function') {
            const t = pwaBuiltFormatAsOf(card.as_of, typeof use24h !== 'undefined' && !!use24h);
            if (t) return 'as of ' + t;
        }
        return fallback || 'Card';
    }

    function cardTileMeta(entry) {
        if (entry.meta) return entry.meta;
        if (entry.card === 'built_card') {
            return entry.keptId ? 'Kept' : builtAsOfMeta(entry.builtCard, 'Card');
        }
        const p = entry.params || {};
        if (entry.card === 'day' || entry.card === 'plan_day') return p.date === 'tomorrow' ? 'Schedule' : 'Today';
        if (entry.card === 'chores') return p.segment === 'check' ? 'To check' : p.segment === 'available' ? 'Available' : 'Mine';
        return 'Card';
    }

    function collectBriefInputs() {
        const today = typeof todayStr === 'function' ? todayStr() : new Date().toLocaleDateString('en-CA');
        const briefDay = Array.from(document.querySelectorAll('#myday-content .pwa-brief-day, #pwa-home .pwa-brief-day'))
            .find(day => {
                const date = day.closest('.pwa-brief-schedule')?.dataset.date;
                return !date || date === today;
            });
        const rows = briefDay && typeof pwaRowsFromDom === 'function' ? pwaRowsFromDom(briefDay) : [];
        const clockOpts = { use24h: typeof use24h !== 'undefined' && !!use24h };
        let needs = [];
        if (briefDay && typeof pwaNeedsYou === 'function' && typeof pwaNeedsYouInputs === 'function') {
            try { needs = pwaNeedsYou(pwaNeedsYouInputs(briefDay), new Date(), clockOpts); } catch (_) { needs = []; }
        } else if (briefDay && Array.isArray(window.pwaNeedCards)) {
            needs = window.pwaNeedCards;
        }
        return { rows, needs, clockOpts };
    }

    function briefLine(rows, needs, clockOpts) {
        if (typeof pwaBriefSentence === 'function' && typeof pwaBriefFacts === 'function') {
            try {
                const role = typeof currentMemberRole === 'function' ? currentMemberRole() : 'adult';
                const isDriver = typeof selectedDriverId !== 'undefined' && !!selectedDriverId;
                return pwaBriefSentence(pwaBriefFacts({ rows, needs, role, isDriver }, clockOpts), clockOpts);
            } catch (_) { /* fall through */ }
        }
        return '';
    }

    function instantBeatText(card, params) {
        const { rows, needs, clockOpts } = collectBriefInputs();
        const p = params || {};
        if (card === 'day' && (!p.date || p.date === 'today')) {
            return briefLine(rows, needs, clockOpts) || "Here's your day.";
        }
        if (card === 'next_thing' || card === 'needs_you') {
            return briefLine(rows, needs, clockOpts) || `Here's ${cardMeta(card).title.toLowerCase()}.`;
        }
        if (card === 'plan_day') {
            return p.date === 'tomorrow' ? "Here's who's driving tomorrow." : "Here's who's driving today.";
        }
        if (card === 'day' && p.date === 'tomorrow') return "Here's tomorrow's schedule.";
        if (card === 'chores') return p.segment === 'check' ? 'Chores waiting for your check.' : 'Here are your chores.';
        if (card === 'lists') return 'Here are your household lists.';
        if (card === 'tasks') return 'Here are your household tasks.';
        if (card === 'projects') return 'Here are your active projects.';
        if (card === 'rewards') return 'Here are the family rewards.';
        return `Here's ${cardMeta(card).title.toLowerCase()}.`;
    }

    function unmountCard() {
        const fn = activeRestore;
        activeRestore = null;
        if (typeof fn === 'function') {
            try { fn(); } catch (e) { console.error('PwaHome restore failed', e); }
        }
        if (root) {
            q('.ah-greeting-card-host').replaceChildren();
            q('.ah-card-host').replaceChildren();
        }
    }

    function renderFallbackCard(host, card, params, explicitTitle, note) {
        const meta = cardMeta(card);
        const title = explicitTitle || cardLabel(card, params);
        const wrap = document.createElement('article');
        wrap.className = 'ah-fallback-card';
        if (meta.title.toLowerCase() !== title.toLowerCase()) {
            const kicker = document.createElement('p');
            kicker.className = 'ah-bubble-kicker';
            kicker.textContent = meta.title;
            wrap.append(kicker);
        }
        const heading = document.createElement('h2');
        heading.className = 'ah-fallback-title';
        heading.textContent = title;
        wrap.append(heading);
        if (note) {
            const sub = document.createElement('p');
            sub.className = 'ah-fallback-sub';
            sub.textContent = note;
            wrap.append(sub);
        }
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ah-bubble-link';
        btn.innerHTML = '<span>Open in the app</span><span aria-hidden="true">›</span>';
        btn.addEventListener('click', () => openCardInApp(card, params));
        wrap.append(btn);
        host.replaceChildren(wrap);
    }

    function mountCatalogCard(host, card, params, explicitTitle, note) {
        unmountCard();
        const empty = () => {
            unmountCard();
            renderFallbackCard(host, card, params, explicitTitle, note);
        };
        host.addEventListener('pwa-card-empty', empty);
        let restore = null;
        if (window.PwaCards && typeof window.PwaCards.mount === 'function') {
            try { restore = window.PwaCards.mount(card, host, params || {}); }
            catch (e) { console.error('PwaHome mount failed', e); restore = null; }
        }
        if (typeof restore === 'function') {
            activeRestore = () => {
                host.removeEventListener('pwa-card-empty', empty);
                restore();
            };
            return true;
        }
        host.removeEventListener('pwa-card-empty', empty);
        renderFallbackCard(host, card, params, explicitTitle, note);
        return false;
    }

    function houseSegmentFor(card, params) {
        const seg = params && params.segment;
        if (card === 'chores' && seg === 'available') return 'open';
        return seg;
    }

    function openCardInApp(card, params) {
        const meta = cardMeta(card);
        const adult = typeof pwaIsAdult === 'function' ? pwaIsAdult() : currentMemberRole() !== 'child';
        openFullApp(!adult && card === 'projects' ? 'projects' : meta.view);
        if (adult && (card === 'day' || card === 'plan_day') && window.PwaCardMounts) {
            window.PwaCardMounts.selectDate(params && params.date);
        }
        if (card === 'drive') window.PwaCardMounts?.openDrive(params);
        if (card === 'lists' && params && params.list_id && typeof window.houseSelectList === 'function') {
            window.houseSelectList(params.list_id);
        }
        if (adult && meta.screen && typeof window.pwaOpenHouseScreen === 'function') {
            window.pwaOpenHouseScreen(meta.screen, houseSegmentFor(card, params));
        }
    }

    function activeCardTitle() {
        if (!activeCard) return '';
        if (activeCard.card === 'built_card') {
            return (activeCard.builtCard && activeCard.builtCard.header && activeCard.builtCard.header.title)
                || activeCard.title || 'Card';
        }
        return cardMeta(activeCard.card).title;
    }

    function currentAskContext() {
        if (!activeCard || contextCleared) return null;
        if (activeCard.card === 'built_card' && activeCard.builtCard) {
            return { kind: 'built_card', card: activeCard.builtCard };
        }
        if (activeCard.card && activeCard.card !== 'built_card') {
            return { kind: 'card', card: activeCard.card, params: activeCard.params || {} };
        }
        return null;
    }

    function syncScrollFade(el) {
        if (!el || el.hidden) {
            if (el) {
                el.classList.remove('has-scroll-more');
                el.classList.remove('has-scroll-above');
            }
            return;
        }
        const remaining = el.scrollHeight - el.clientHeight - el.scrollTop;
        el.classList.toggle('has-scroll-more', remaining > 2);
        el.classList.toggle('has-scroll-above', el.scrollTop > 2);
    }

    let scrollFadeRaf = null;
    function syncScrollFades() {
        if (!root) return;
        syncScrollFade(q('.ah-view-answer'));
        syncScrollFade(q('.ah-view-greeting'));
        syncScrollFade(q('.ah-view-recent'));
    }

    function scheduleScrollFades() {
        syncScrollFades();
        if (scrollFadeRaf !== null || typeof requestAnimationFrame !== 'function') return;
        scrollFadeRaf = requestAnimationFrame(() => {
            scrollFadeRaf = null;
            syncScrollFades();
        });
    }

    function syncAboutLine() {
        if (!root) return;
        const bar = q('.ah-about');
        if (!bar) return;
        const show = mode !== 'listening' && !contextCleared && !!activeCard;
        bar.hidden = !show;
        if (show) {
            q('.ah-about-text').textContent = 'About: ' + activeCardTitle();
        }
        scheduleScrollFades();
    }

    function renderBeatOffer(offer, messageId) {
        if (!root) return;
        const slot = q('.ah-beat-offer');
        if (!slot) return;
        if (offer && typeof pwaCardOfferRenderInto === 'function') {
            pwaCardOfferRenderInto(slot, offer, messageId || '', {});
        } else {
            slot.replaceChildren();
            slot.hidden = true;
        }
        scheduleScrollFades();
    }

    function applyOfferOutcome(msgId, data, resolvedOffer) {
        const key = String(msgId);
        const updatedCard = data && data.card && typeof data.card === 'object' ? data.card : null;
        const patchEntry = entry => {
            if (!entry || entry.messageId == null || String(entry.messageId) !== key) return;
            const nextOffer = (updatedCard && updatedCard.offer)
                || Object.assign({}, entry.offer || {}, resolvedOffer);
            if (entry.card === 'built_card') {
                if (updatedCard && updatedCard.kind === 'built_card') {
                    entry.builtCard = updatedCard;
                } else if (entry.builtCard) {
                    entry.builtCard = Object.assign({}, entry.builtCard, { offer: nextOffer });
                }
                entry.offer = nextOffer;
            } else {
                entry.offer = nextOffer;
            }
        };
        patchEntry(activeCard);
        patchEntry(lastDismissed);
        recent.forEach(patchEntry);
        if (replyId != null && String(replyId) === key && updatedCard) {
            replyCardJson = JSON.stringify(updatedCard);
        }
        if (opened && activeCard && activeCard.messageId != null && String(activeCard.messageId) === key) {
            if (mode === 'answer') renderBeatOffer(activeCard.offer, key);
            if (activeCard.card === 'built_card' && updatedCard && updatedCard.kind === 'built_card') {
                redrawActiveBuiltCard();
            }
        }
    }

    if (typeof pwaOnCardOfferOutcome === 'function') {
        pwaOnCardOfferOutcome((msgId, data, resolvedOffer) => {
            applyOfferOutcome(msgId, data, resolvedOffer);
            if (!(data && data.clientError)) window.refreshTodaySurfaces?.(true);
        });
    }

    function heldMessageCards() {
        return [activeCard, lastDismissed, ...recent].filter(entry =>
            entry && entry.messageId != null && entry.offer && !entry.offer.outcome);
    }

    function reconcileOfferOutcomes(messages) {
        const entries = heldMessageCards();
        const byId = new Map(messages.map(msg => [String(msg.id), msg]));
        let refresh = false;
        for (const id of new Set(entries.map(entry => String(entry.messageId)))) {
            const msg = byId.get(id);
            const offer = msg && msg.card && msg.card.offer;
            if (!offer || !offer.outcome) continue;
            if (entries.some(entry => String(entry.messageId) === id
                && JSON.stringify(entry.offer && entry.offer.outcome) !== JSON.stringify(offer.outcome))) {
                applyOfferOutcome(id, { card: msg.card }, offer);
                if (offer.outcome.status !== 'error') refresh = true;
            }
        }
        if (refresh) window.refreshTodaySurfaces?.(true);
    }

    function trackMessageOffer(offer, opts) {
        if (!offer || opts.messageId == null) return;
        if (opts.channelId && (channelId === null || channelId === opts.channelId)) {
            channelId = opts.channelId;
        } else if (channelId === null) {
            const owner = currentId(), gen = epoch;
            ensureDm(owner).then(ch => {
                if (live(gen) && (channelId === null || channelId === ch.id)) channelId = ch.id;
            }).catch(() => {}); // Showing a stored card must survive an unavailable DM.
        }
    }

    function showCard(card, params, opts = {}) {
        if (!isEnabled()) return openCardInApp(card, params);
        if ((!opened || window.PwaNav?.depth() > 0) && !open()) return;
        selectCatalogCard({
            card,
            params: params || {},
            title: opts.title,
            prompt: opts.prompt || '',
            beatLabel: opts.beatLabel || '',
            beatText: opts.beatText || '',
            offer: opts.offer || null,
            messageId: opts.messageId || null,
        });
        trackMessageOffer(opts.offer, opts);
    }

    function syncHeader() {
        if (!root) return;
        const dateEl = q('.ah-date');
        if (dateEl) {
            dateEl.textContent = new Date().toLocaleDateString('en-US',
                { weekday: 'long', month: 'long', day: 'numeric' });
        }
        const me = currentMember();
        const name = (me && me.name) || 'Your';
        const btn = q('.ah-avatar-btn');
        if (btn) btn.setAttribute('aria-label', me && me.name ? `${me.name}'s profile` : 'Your profile');
        const av = q('.ah-avatar');
        if (av) {
            if (me && me.image) {
                av.classList.add('has-img');
                av.replaceChildren();
                const img = document.createElement('img');
                img.src = me.image;
                img.alt = '';
                img.className = 'ah-avatar-img';
                av.append(img);
            } else {
                av.classList.remove('has-img');
                av.textContent = (me && me.avatar) || name.charAt(0).toUpperCase();
            }
        }
    }

    function showRemoveConfirmSheet(title) {
        if (typeof window.promptConfirm === 'function') {
            return window.promptConfirm('Remove this card?', title || '', 'Remove', 'Cancel');
        }
        return new Promise(resolve => {
            const overlay = document.createElement('div');
            overlay.className = 'pwa-sheet-overlay pwa-prompt-overlay fixed inset-0 z-[400] bg-black/70 flex items-end sm:items-center justify-center p-4';
            const sheet = document.createElement('div');
            sheet.className = 'pwa-sheet w-full max-w-sm bg-gray-900 border border-gray-700 rounded-2xl shadow-2xl p-5';
            const heading = document.createElement('div');
            heading.className = 'text-gray-100 font-bold text-lg mb-1';
            heading.textContent = 'Remove this card?';
            sheet.append(heading);
            if (title) {
                const sub = document.createElement('div');
                sub.className = 'text-gray-400 text-sm mb-4 leading-snug';
                sub.textContent = title;
                sheet.append(sub);
            }
            const actions = document.createElement('div');
            actions.className = 'flex gap-2 justify-end';
            const cancelBtn = document.createElement('button');
            cancelBtn.type = 'button';
            cancelBtn.dataset.no = '';
            cancelBtn.className = 'px-4 py-2 rounded-xl bg-gray-800 border border-gray-700 text-gray-200 text-sm font-bold';
            cancelBtn.textContent = 'Cancel';
            const removeBtn = document.createElement('button');
            removeBtn.type = 'button';
            removeBtn.dataset.yes = '';
            removeBtn.className = 'px-4 py-2 rounded-xl bg-red-600 text-white text-sm font-bold';
            removeBtn.textContent = 'Remove';
            actions.append(cancelBtn, removeBtn);
            sheet.append(actions);
            overlay.append(sheet);
            document.body.append(overlay);
            const done = ans => { overlay.remove(); resolve(ans); };
            removeBtn.addEventListener('click', () => done(true));
            cancelBtn.addEventListener('click', () => done(false));
            overlay.addEventListener('click', e => { if (e.target === overlay) done(false); });
        });
    }

    async function confirmRemoveKeptCard(keptId) {
        if (confirmOpen) return;
        const entry = keptCards.find(k => k.id === keptId);
        if (!entry) return;
        confirmOpen = true;
        const title = (entry.card && entry.card.header && entry.card.header.title) || '';
        let confirmed = false;
        try {
            confirmed = await showRemoveConfirmSheet(title);
        } finally {
            confirmOpen = false;
        }
        if (!confirmed) return;
        const gen = epoch;
        try {
            const res = await fetch(base() + 'api/me/kept_cards/' + encodeURIComponent(keptId), {
                method: 'DELETE',
            });
            if (!res.ok) return;
            if (!live(gen)) return;
            keptCards = keptCards.filter(k => k.id !== keptId);
            recent = recent.filter(r => r.keptId !== keptId);
            if (lastDismissed && lastDismissed.keptId === keptId) lastDismissed = null;
            if (activeCard && activeCard.keptId === keptId) {
                activeCard.keptId = null;
                activeCard.key = `built_card|title=${activeCard.title || 'Card'}`;
                activeCard.meta = builtAsOfMeta(activeCard.builtCard, 'Card');
                redrawActiveBuiltCard();
            }
            renderChips();
            renderRecentStrips();
        } catch (_) { /* stay quiet offline */ }
    }

    function bindLongPress(el, keptId, onTap) {
        let pressTimer = null;
        let fired = false;
        let startX = 0;
        let startY = 0;
        let lastTrigger = 0;

        const cancel = () => {
            if (pressTimer !== null) {
                clearTimeout(pressTimer);
                pressTimer = null;
            }
        };
        const start = (x, y) => {
            if (pressTimer !== null) return;
            fired = false;
            startX = x || 0;
            startY = y || 0;
            pressTimer = setTimeout(() => {
                pressTimer = null;
                fired = true;
                lastTrigger = Date.now();
                void confirmRemoveKeptCard(keptId);
            }, LONG_PRESS_MS);
        };
        const move = (x, y) => {
            if (pressTimer === null) return;
            if (Math.hypot((x || 0) - startX, (y || 0) - startY) > 12) cancel();
        };

        el.addEventListener('touchstart', e => {
            const t = e.touches && e.touches[0];
            start(t ? t.clientX : 0, t ? t.clientY : 0);
        }, { passive: true });
        el.addEventListener('touchmove', e => {
            const t = e.touches && e.touches[0];
            if (t) move(t.clientX, t.clientY);
        }, { passive: true });
        el.addEventListener('touchend', cancel, { passive: true });
        el.addEventListener('touchcancel', cancel, { passive: true });

        el.addEventListener('mousedown', e => {
            if (e.button !== 0) return;
            start(e.clientX, e.clientY);
        });
        el.addEventListener('mousemove', e => move(e.clientX, e.clientY));
        el.addEventListener('mouseup', cancel);
        el.addEventListener('mouseleave', cancel);
        el.addEventListener('contextmenu', e => e.preventDefault());

        el.addEventListener('click', e => {
            if (fired || (Date.now() - lastTrigger < 400)) {
                e.preventDefault();
                e.stopPropagation();
                fired = false;
                return;
            }
            cancel();
            onTap();
        });
    }

    function renderChips() {
        if (!root) return;
        const bar = q('.ah-chips');
        if (!bar) return;
        bar.replaceChildren();
        for (const c of CHIPS) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'ah-chip';
            btn.dataset.ask = c.ask;
            btn.textContent = c.label;
            bar.append(btn);
        }
        for (const k of keptCards) {
            const title = (k.card && k.card.header && k.card.header.title) || 'Card';
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'ah-chip ah-chip-kept';
            btn.dataset.keptId = k.id;
            const mark = document.createElement('span');
            mark.className = 'ah-kept-mark';
            mark.setAttribute('aria-hidden', 'true');
            mark.textContent = '★';
            const lbl = document.createElement('span');
            lbl.className = 'ah-chip-label';
            lbl.textContent = title;
            btn.append(mark, lbl);
            bindLongPress(btn, k.id, () => { void openKeptCard(k.id); });
            bar.append(btn);
        }
    }

    async function loadKeptCards() {
        if (!isAdultAllowed()) return [];
        const gen = epoch, owner = currentId();
        try {
            const res = await fetch(base() + 'api/me/kept_cards');
            if (!res.ok) return keptCards;
            const data = await res.json();
            if (!live(gen) || owner !== currentId()) return keptCards;
            keptCards = Array.isArray(data && data.cards) ? data.cards : [];
            renderChips();
            renderRecentStrips();
        } catch (_) { /* offline keeps existing list */ }
        return keptCards;
    }

    function redrawActiveBuiltCard() {
        if (!root || !activeCard || activeCard.card !== 'built_card' || !activeCard.builtCard) return;
        if (typeof pwaBuiltCardEl !== 'function') return;
        const host = mode === 'greeting' ? q('.ah-greeting-card-host')
            : mode === 'answer' ? q('.ah-card-host')
            : null;
        if (!host) return;
        host.replaceChildren(pwaBuiltCardEl(activeCard.builtCard, builtCardOpts(activeCard.builtCard, activeCard.keptId, activeCard)));
    }

    async function keepBuiltCard(card, entry) {
        const gen = epoch, owner = currentId();
        const targetEntry = entry || (activeCard && activeCard.card === 'built_card' && activeCard.builtCard === card ? activeCard : null);
        const targetKey = targetEntry ? targetEntry.key : null;
        try {
            const res = await fetch(base() + 'api/me/kept_cards', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ card }),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok || !data.id) {
                const msg = (data && data.detail) || 'Could not keep that card.';
                const stillSame = !!(activeCard && activeCard.card === 'built_card' && (
                    (targetEntry && activeCard === targetEntry) || activeCard.builtCard === card
                ));
                if (stillSame && mode === 'answer' && root) {
                    q('.ah-beat').hidden = false;
                    q('.ah-beat-text').textContent = msg;
                } else if (typeof window.showGlobalAlert === 'function') {
                    window.showGlobalAlert(msg);
                }
                return false;
            }
            if (!live(gen) || owner !== currentId()) return true;
            const saved = data.card || card;
            const rec = { id: data.id, card: saved, open_count: 0, last_opened_at: null };
            keptCards = [rec, ...keptCards.filter(k => k.id !== data.id)];
            const savedTitle = (saved && saved.header && saved.header.title)
                || (targetEntry && targetEntry.title) || 'Card';
            const keptKey = `built_card|kept=${data.id}`;
            const patch = {
                key: keptKey,
                keptId: data.id,
                builtCard: saved,
                title: savedTitle,
                tileTitle: savedTitle,
                meta: 'Kept',
            };
            if (targetEntry) {
                Object.assign(targetEntry, patch);
            }
            recent = recent.map(r => (
                (targetEntry && r === targetEntry)
                || (targetKey && !r.keptId && r.key === targetKey && r.builtCard === card)
                    ? Object.assign(r, patch)
                    : r
            ));
            const stillActive = !!(activeCard && activeCard.card === 'built_card' && (
                (targetEntry && activeCard === targetEntry)
                || (!activeCard.keptId && activeCard.builtCard === card)
            ));
            if (stillActive) {
                Object.assign(activeCard, patch);
                redrawActiveBuiltCard();
            }
            renderChips();
            renderRecentStrips();
            return true;
        } catch (_) {
            const stillSame = !!(activeCard && activeCard.card === 'built_card' && (
                (targetEntry && activeCard === targetEntry) || activeCard.builtCard === card
            ));
            if (stillSame && mode === 'answer' && root) {
                q('.ah-beat').hidden = false;
                q('.ah-beat-text').textContent = OFFLINE_TEXT;
            }
            return false;
        }
    }

    function builtCardOpts(card, keptId, entry) {
        const isKept = !!keptId && keptCards.some(k => k.id === keptId);
        return {
            kept: isKept,
            onKeep: async (c) => keepBuiltCard(c, entry),
            onOpenCard: (cardId, params) => showCard(cardId, params),
            onOpenScreen: (screen) => openFullApp(screen),
            onReply: (text) => ask(text),
            onProposalCard: (propCard) => {
                retireDmTurn();
                turn++;
                showChatCardAnswer({
                    prompt: '',
                    body: (propCard && propCard.title) || 'Review this proposal.',
                    card: propCard,
                    standaloneProposal: true,
                });
            },
            onProposalRefusal: (msg) => {
                if (!root) return;
                q('.ah-beat').hidden = false;
                q('.ah-beat-text').textContent = String(msg || 'Could not create that proposal.');
            },
        };
    }

    function renderRecentStrips() {
        if (!root) return;
        const answerWrap = q('.ah-answer-recent');
        const answerStrip = q('.ah-view-answer .ah-recent-strip');
        const recentStrip = q('.ah-view-recent > .ah-recent-strip');
        const recentKicker = q('.ah-view-recent .ah-recent-kicker');
        const keptSection = q('.ah-kept-section');
        const keptStrip = q('.ah-kept-strip');
        const keptCount = q('.ah-kept-count');
        const counts = root.querySelectorAll('.ah-recent-count');
        counts.forEach(el => { el.textContent = recent.length ? String(recent.length) : ''; });
        if (keptCount) keptCount.textContent = keptCards.length ? String(keptCards.length) : '';
        answerStrip.replaceChildren();
        recentStrip.replaceChildren();
        if (keptStrip) keptStrip.replaceChildren();
        if (answerWrap) answerWrap.hidden = !(mode === 'answer' && recent.length > 0);
        if (recentKicker) recentKicker.hidden = !recent.length;
        recentStrip.hidden = !recent.length;
        if (keptSection) keptSection.hidden = !(mode === 'recent' && keptCards.length > 0);

        if (mode === 'recent' && keptStrip && keptCards.length) {
            for (const k of keptCards) {
                const title = (k.card && k.card.header && k.card.header.title) || 'Card';
                const tile = document.createElement('button');
                tile.type = 'button';
                tile.className = 'ah-recent-tile ah-kept-tile';
                tile.setAttribute('role', 'listitem');
                tile.dataset.card = 'built_card';
                tile.dataset.keptId = k.id;
                const ic = document.createElement('span');
                ic.className = 'ah-recent-ic ah-kept-mark';
                ic.setAttribute('aria-hidden', 'true');
                ic.textContent = '★';
                const copy = document.createElement('span');
                const name = document.createElement('span');
                name.className = 'ah-recent-name';
                name.textContent = title;
                const sub = document.createElement('span');
                sub.className = 'ah-recent-meta';
                sub.textContent = builtAsOfMeta(k.card, 'Kept');
                copy.append(name, sub);
                tile.append(ic, copy);
                bindLongPress(tile, k.id, () => { void openKeptCard(k.id); });
                keptStrip.append(tile);
            }
        }

        const target = mode === 'recent' ? recentStrip : mode === 'answer' ? answerStrip : null;
        if (target && recent.length) {
            for (const entry of recent) {
                const meta = cardMeta(entry.card);
                const tile = document.createElement('button');
                tile.type = 'button';
                tile.className = 'ah-recent-tile';
                tile.setAttribute('role', 'listitem');
                tile.dataset.card = entry.card;
                if (entry.keptId) tile.dataset.keptId = entry.keptId;
                if (lastDismissed && mode === 'recent' && lastDismissed.key === entry.key) {
                    tile.classList.add('is-pulling');
                    tile.setAttribute('aria-pressed', 'true');
                }
                const ic = document.createElement('span');
                ic.className = entry.keptId ? 'ah-recent-ic ah-kept-mark' : 'ah-recent-ic';
                ic.setAttribute('aria-hidden', 'true');
                ic.textContent = entry.keptId ? '★' : meta.icon;
                const copy = document.createElement('span');
                const name = document.createElement('span');
                name.className = 'ah-recent-name';
                name.textContent = entry.tileTitle || cardTileTitle(entry.card, entry.params);
                const sub = document.createElement('span');
                sub.className = 'ah-recent-meta';
                sub.textContent = cardTileMeta(entry);
                copy.append(name, sub);
                tile.append(ic, copy);
                const onTap = () => {
                    if (entry.card === 'built_card') {
                        if (entry.keptId && keptCards.some(k => k.id === entry.keptId)) {
                            void openKeptCard(entry.keptId);
                        } else if (entry.builtCard) {
                            selectBuiltCard(entry.builtCard, {
                                beatLabel: entry.beatLabel || '',
                                beatText: entry.beatText,
                                keptId: entry.keptId,
                                messageId: entry.messageId || null,
                            });
                        }
                        return;
                    }
                    selectCatalogCard({
                        card: entry.card,
                        params: entry.params,
                        title: entry.title,
                        prompt: '',
                        beatLabel: entry.beatLabel || '',
                        beatText: entry.beatText || instantBeatText(entry.card, entry.params),
                        offer: entry.offer || null,
                        messageId: entry.messageId || null,
                    });
                };
                if (entry.keptId && keptCards.some(k => k.id === entry.keptId)) {
                    bindLongPress(tile, entry.keptId, onTap);
                } else {
                    tile.addEventListener('click', onTap);
                }
                target.append(tile);
            }
        }
        const stage = q('.ah-swipe-stage');
        if (stage) {
            const showStage = mode === 'recent' && !!lastDismissed;
            stage.hidden = !showStage;
            if (showStage) {
                const meta = cardMeta(lastDismissed.card);
                const stageTitle = lastDismissed.tileTitle || cardTileTitle(lastDismissed.card, lastDismissed.params);
                q('.ah-swipe-cue-title').textContent = `← Bring ${stageTitle} back`;
                q('.ah-swiping-icon').textContent = lastDismissed.keptId ? '★' : meta.icon;
                q('.ah-swiping-title').textContent = lastDismissed.title || cardLabel(lastDismissed.card, lastDismissed.params);
                q('.ah-swiping-meta').textContent = cardTileMeta(lastDismissed);
            }
        }
        scheduleScrollFades();
    }

    function setMode(next) {
        if (!root) return;
        mode = next;
        root.dataset.mode = next;
        q('.ah-listen-glow').hidden = next !== 'listening';
        q('.ah-orb-compact-wrap').hidden = !(next === 'answer' || next === 'recent');
        q('.ah-orb-sub').hidden = next !== 'recent';
        q('.ah-view-greeting').hidden = next !== 'greeting';
        q('.ah-view-answer').hidden = next !== 'answer';
        q('.ah-view-recent').hidden = next !== 'recent';
        q('.ah-view-listening').hidden = next !== 'listening';
        q('.ah-listen-actions').hidden = next !== 'listening';
        q('.ah-chips').hidden = next === 'listening';
        q('.ah-dock').hidden = next === 'listening';
        syncAboutLine();
        renderRecentStrips();
    }

    function greetingWhyReason(candidate) {
        if (!candidate) return 'your day';
        if (candidate.card === 'built_card') return String(candidate.why || 'Argyle noticed something');
        const why = String(candidate.why || '');
        if (why.startsWith("You're on the road to ")) return 'drive underway';
        const soonMatch = /^Leave in (.+?) for /.exec(why);
        if (soonMatch) return `drive in ${soonMatch[1]}`;
        if (candidate.card === 'needs_you') return 'waiting on your yes';
        if (candidate.card === 'drive') return 'drive coming up';
        if (candidate.card === 'next_thing') return 'next up today';
        if (candidate.card === 'day') return 'your day';
        return cardMeta(candidate.card).title.toLowerCase();
    }

    function newestInsightCandidate() {
        const list = typeof mindSituations !== 'undefined' && Array.isArray(mindSituations)
            ? mindSituations : [];
        const withCard = list.filter(s => s && s.kind === 'insight' && s.group !== 'done'
            && s.card && typeof s.card === 'object' && s.card.kind === 'built_card');
        if (!withCard.length) return null;
        withCard.sort((a, b) => (Number(b.since) || 0) - (Number(a.since) || 0));
        const newest = withCard[0];
        const cardTitle = (newest.card.header && newest.card.header.title) || 'Insight';
        return {
            card: 'built_card',
            params: { insight_id: newest.id || 'insight' },
            why: newest.title || cardTitle,
            builtCard: newest.card,
        };
    }

    function renderGreeting() {
        if (!root) return;
        const { rows, needs, clockOpts } = collectBriefInputs();
        const now = new Date();
        greetingCandidates = typeof pwaGreetingCandidates === 'function'
            ? pwaGreetingCandidates({ rows, needs }, now)
            : [{ card: 'day', params: { date: 'today' }, why: 'Your day' }];
        if (!greetingCandidates.length) {
            greetingCandidates = [{ card: 'day', params: { date: 'today' }, why: 'Your day' }];
        }
        const insightRunner = newestInsightCandidate();
        if (insightRunner) greetingCandidates.push(insightRunner);
        if (greetingIdx >= greetingCandidates.length) greetingIdx = 0;
        const active = greetingCandidates[greetingIdx];
        const nextIdx = greetingCandidates.length > 1 ? (greetingIdx + 1) % greetingCandidates.length : -1;
        const runner = nextIdx >= 0 ? greetingCandidates[nextIdx] : null;

        const summary = greetingIdx === 0 ? briefLine(rows, needs, clockOpts) : '';
        const me = currentMember();
        const greet = typeof pwaGreeting === 'function'
            ? pwaGreeting(now.getHours(), me && me.name)
            : { word: 'Hello', first: (me && me.name ? me.name.split(/\s+/)[0] : 'there') };
        q('.ah-greeting-line').textContent = summary || active.why || `${greet.word}, ${greet.first}.`;
        q('.ah-why-text').textContent = `Why: ${greetingWhyReason(active)}`;

        const hint = q('.ah-runner-hint');
        const peek = q('.ah-carousel-peek');
        const carousel = q('.ah-carousel');
        carousel.classList.toggle('has-peek', !!runner);
        if (runner) {
            const isBuiltRunner = runner.card === 'built_card';
            const rMeta = isBuiltRunner
                ? { title: (runner.builtCard && runner.builtCard.header && runner.builtCard.header.title) || 'Insight', icon: '✨' }
                : cardMeta(runner.card);
            const rKicker = isBuiltRunner
                ? ((runner.builtCard && runner.builtCard.header && runner.builtCard.header.label) || 'Argyle noticed')
                : rMeta.title;
            hint.hidden = false;
            hint.textContent = `${rMeta.title} ›`;
            peek.hidden = false;
            q('.ah-peek-icon').textContent = rMeta.icon;
            q('.ah-peek-kicker').textContent = rKicker;
            q('.ah-peek-title').textContent = runner.why;
        } else {
            hint.hidden = true;
            peek.hidden = true;
        }

        const dots = q('.ah-dots');
        dots.replaceChildren();
        greetingCandidates.forEach((_, idx) => {
            const dot = document.createElement('i');
            if (idx === greetingIdx) dot.className = 'on';
            dots.append(dot);
        });
        dots.hidden = greetingCandidates.length < 2;

        const greetingHost = q('.ah-greeting-card-host');
        const key = entry => {
            if (entry.card === 'built_card') {
                return `built_card|insight=${(entry.params && entry.params.insight_id) || ''}|as_of=${(entry.builtCard && entry.builtCard.as_of) || ''}`;
            }
            return typeof pwaCardKey === 'function'
                ? pwaCardKey(entry.card, entry.params)
                : `${entry.card}|${JSON.stringify(entry.params || {})}`;
        };
        const prevKey = activeCard ? key(activeCard) : null;
        if (active.card === 'built_card' && active.builtCard) {
            if (!activeRestore || !greetingHost.hasChildNodes() || !activeCard || prevKey !== key(active)) {
                unmountCard();
                const entry = {
                    key: key(active),
                    card: 'built_card',
                    params: active.params || {},
                    title: (active.builtCard.header && active.builtCard.header.title) || 'Insight',
                    why: active.why,
                    builtCard: active.builtCard,
                    keptId: null,
                };
                activeCard = entry;
                if (typeof pwaBuiltCardEl === 'function') {
                    greetingHost.replaceChildren(pwaBuiltCardEl(active.builtCard, builtCardOpts(active.builtCard, null, entry)));
                }
                activeRestore = () => { greetingHost.replaceChildren(); };
            }
        } else {
            if (!activeRestore || !greetingHost.hasChildNodes() || !activeCard || prevKey !== key(active)) {
                mountCatalogCard(greetingHost, active.card, active.params, cardLabel(active.card, active.params), active.why);
            }
            activeCard = {
                card: active.card,
                params: active.params,
                title: cardLabel(active.card, active.params),
                why: active.why,
            };
        }
        if (prevKey !== key(active)) contextCleared = false;
        root.dataset.activeCard = active.card;
        syncAboutLine();
    }

    function pushRecent(entry) {
        const key = entry.key || (typeof pwaCardKey === 'function'
            ? pwaCardKey(entry.card, entry.params)
            : `${entry.card}|${JSON.stringify(entry.params || {})}`);
        const item = entry.key ? entry : Object.assign({ key }, entry);
        if (typeof pwaRecentPush === 'function') {
            recent = pwaRecentPush(recent, item, RECENT_MAX);
        } else {
            recent = [item, ...recent.filter(e => e.key !== key)].slice(0, RECENT_MAX);
        }
    }

    function retireDmTurn() {
        clearTimeout(timer);
        timer = null;
        activeSendTurn = null;
        dmTurn = null;
        streamPending = false;
        replyId = null;
        replyCardJson = null;
        recordingReplySeen = false;
    }

    function syncSpeechStatus() {
        const el = q('.ah-speech-status');
        if (!el) return;
        el.textContent = speechNote;
        el.hidden = !speechNote;
    }

    function clearSpeechStatus() {
        speechNote = '';
        syncSpeechStatus();
    }

    function clearAnswerArea() {
        unmountCard();
        activeCard = null;
        if (root) delete root.dataset.activeCard;
        q('.ah-you-row').hidden = true;
        q('.ah-you').textContent = '';
        q('.ah-beat').hidden = true;
        q('.ah-beat-label').textContent = '';
        q('.ah-beat-text').textContent = '';
        renderBeatOffer(null, null);
        q('.ah-card-dismiss').hidden = true;
        q('.ah-card-host').hidden = true;
        q('.ah-bubble').hidden = true;
        q('.ah-bubble-kicker').textContent = '';
        q('.ah-bubble-body').textContent = '';
        q('.ah-bubble-link').hidden = true;
        syncAboutLine();
        syncSpeechStatus();
    }

    function selectCatalogCard(opts) {
        retireDmTurn();
        turn++;
        clearSpeechStatus();
        if (voiceLive && window.ChauffeurPhoneVoice) window.ChauffeurPhoneVoice.stop(false);
        voiceLive = false;
        talkPending = false;
        showCatalogAnswer(opts);
    }

    function showCatalogAnswer({
        card, params, title, prompt, beatLabel = '', beatText,
        offer = null, messageId = null, preserveContextCleared = false,
    }) {
        clearAnswerArea();
        setMode('answer');
        if (prompt) {
            q('.ah-you').textContent = prompt;
            q('.ah-you-row').hidden = false;
        }
        q('.ah-beat').hidden = false;
        q('.ah-beat-label').textContent = beatLabel || cardLabel(card, params);
        q('.ah-beat-text').textContent = beatText || instantBeatText(card, params);
        renderBeatOffer(offer, messageId);
        q('.ah-card-dismiss').hidden = false;
        const host = q('.ah-card-host');
        host.hidden = false;
        mountCatalogCard(host, card, params, title || cardLabel(card, params));
        const key = typeof pwaCardKey === 'function' ? pwaCardKey(card, params) : card;
        activeCard = {
            key,
            card,
            params: params || {},
            title: title || cardLabel(card, params),
            beatLabel: beatLabel || '',
            beatText,
            offer: offer || null,
            messageId: messageId || null,
        };
        if (!preserveContextCleared) {
            contextCleared = false;
            const scroller = q('.ah-view-answer');
            if (scroller) scroller.scrollTop = 0;
        }
        root.dataset.activeCard = card;
        pushRecent(activeCard);
        syncAboutLine();
        renderRecentStrips();
    }

    function showBuiltCardAnswer({
        card, keptId = null, prompt = '', beatLabel = '', beatText = '',
        messageId = null, preserveContextCleared = false,
    }) {
        clearAnswerArea();
        setMode('answer');
        const header = (card && card.header) || {};
        const title = header.title || 'Card';
        if (prompt) {
            q('.ah-you').textContent = prompt;
            q('.ah-you-row').hidden = false;
        }
        q('.ah-beat').hidden = false;
        q('.ah-beat-label').textContent = beatLabel || header.label || 'Argyle';
        q('.ah-beat-text').textContent = beatText || header.line || '';
        renderBeatOffer(card && card.offer, messageId);
        q('.ah-card-dismiss').hidden = false;
        const host = q('.ah-card-host');
        host.hidden = false;
        const key = keptId ? `built_card|kept=${keptId}` : `built_card|title=${title}`;
        const entry = {
            key,
            card: 'built_card',
            params: {},
            title,
            tileTitle: title,
            meta: keptId ? 'Kept' : builtAsOfMeta(card, 'Card'),
            beatLabel: beatLabel || '',
            beatText: beatText || header.line || '',
            builtCard: card,
            keptId: keptId || null,
            offer: (card && card.offer) || null,
            messageId: messageId || null,
        };
        activeCard = entry;
        if (!preserveContextCleared) {
            contextCleared = false;
            const scroller = q('.ah-view-answer');
            if (scroller) scroller.scrollTop = 0;
        }
        root.dataset.activeCard = 'built_card';
        pushRecent(entry);
        if (typeof pwaBuiltCardEl === 'function') {
            host.replaceChildren(pwaBuiltCardEl(card, builtCardOpts(card, keptId, entry)));
        }
        syncAboutLine();
        renderRecentStrips();
    }

    function selectBuiltCard(card, opts = {}) {
        retireDmTurn();
        turn++;
        clearSpeechStatus();
        if (voiceLive && window.ChauffeurPhoneVoice) window.ChauffeurPhoneVoice.stop(false);
        voiceLive = false;
        talkPending = false;
        showBuiltCardAnswer({
            card,
            keptId: opts.keptId || null,
            prompt: opts.prompt || '',
            beatLabel: opts.beatLabel || '',
            beatText: opts.beatText || '',
            messageId: opts.messageId || null,
        });
    }

    function showBuiltCard(card, opts = {}) {
        if (!card || card.kind !== 'built_card') return false;
        if (!isEnabled()) return false;
        if ((!opened || window.PwaNav?.depth() > 0) && !open()) return false;
        selectBuiltCard(card, opts);
        trackMessageOffer(card.offer, opts);
        return true;
    }

    async function openKeptCard(keptId) {
        const entry = keptCards.find(k => k.id === keptId);
        if (!entry || !entry.card) return;
        selectBuiltCard(entry.card, {
            keptId: entry.id,
            beatText: (entry.card.header && entry.card.header.line) || '',
        });
        const gen = epoch, reqTurn = turn;
        try {
            const res = await fetch(base() + 'api/me/kept_cards/' + encodeURIComponent(entry.id) + '/refresh', {
                method: 'POST',
            });
            if (!res.ok) return;
            const data = await res.json();
            if (!live(gen) || reqTurn !== turn) return;
            if (!data || !data.card || data.card.kind !== 'built_card') return;
            entry.card = data.card;
            const newTitle = (data.card.header && data.card.header.title) || activeCard?.title || 'Card';
            if (activeCard && activeCard.keptId === entry.id) {
                activeCard.builtCard = data.card;
                activeCard.title = newTitle;
                activeCard.tileTitle = newTitle;
                syncAboutLine();
            }
            recent = recent.map(r => (r.keptId === entry.id
                ? Object.assign({}, r, { builtCard: data.card, title: newTitle, tileTitle: newTitle })
                : r));
            const host = q('.ah-card-host');
            if (host && typeof pwaBuiltCardEl === 'function') {
                host.replaceChildren(pwaBuiltCardEl(data.card, builtCardOpts(data.card, entry.id, activeCard)));
            }
            renderChips();
            renderRecentStrips();
        } catch (_) { /* offline keeps the stored card */ }
    }

    function showChatCardAnswer({ prompt, body, card, standaloneProposal = false }) {
        clearAnswerArea();
        setMode('answer');
        if (prompt) {
            q('.ah-you').textContent = prompt;
            q('.ah-you-row').hidden = false;
        }
        q('.ah-beat').hidden = false;
        q('.ah-beat-label').textContent = 'Argyle';
        q('.ah-beat-text').textContent = body || '';
        q('.ah-card-dismiss').hidden = false;
        const host = q('.ah-card-host');
        host.hidden = false;
        if (standaloneProposal && typeof pwaBuiltProposalSlot === 'function') {
            host.replaceChildren(pwaBuiltProposalSlot(card));
        } else {
            host.innerHTML = typeof window.renderCard === 'function' ? window.renderCard(card) : '';
        }
        activeCard = null;
        delete root.dataset.activeCard;
        renderRecentStrips();
    }

    function showBubbleAnswer({ prompt, kicker, body, showOpenLink = true, openHandler = null }) {
        clearAnswerArea();
        setMode('answer');
        if (prompt) {
            q('.ah-you').textContent = prompt;
            q('.ah-you-row').hidden = false;
        }
        const bubble = q('.ah-bubble');
        bubble.hidden = false;
        q('.ah-bubble-kicker').textContent = kicker || 'Argyle';
        q('.ah-bubble-body').textContent = body || '';
        const link = q('.ah-bubble-link');
        link.hidden = !showOpenLink;
        link.onclick = openHandler || (() => {
            openFullApp('messages');
            if (typeof window.pwaOpenArgyle === 'function') window.pwaOpenArgyle();
        });
        activeCard = null;
        delete root.dataset.activeCard;
        renderRecentStrips();
    }

    function dismissCurrentCard() {
        if (activeCard) lastDismissed = activeCard;
        retireDmTurn();
        turn++;
        clearSpeechStatus();
        unmountCard();
        activeCard = null;
        contextCleared = false;
        delete root.dataset.activeCard;
        syncAboutLine();
        if (recent.length || keptCards.length) {
            setMode('recent');
        } else {
            setMode('greeting');
            renderGreeting();
        }
    }

    function setVoiceUi(name, label, { preserveAnswer = false } = {}) {
        if (!root) return;
        voiceState = name;
        root.dataset.voice = name;
        const defaults = {
            idle: '',
            starting: 'Starting microphone…',
            listening: 'Listening…',
            thinking: 'Thinking…',
            speaking: 'Speaking…',
            error: OFFLINE_TEXT,
        };
        const text = label !== undefined && name === 'error' ? label : (defaults[name] || '');
        if (name === 'starting' || name === 'listening') {
            setMode('listening');
            q('.ah-wave').hidden = name !== 'listening';
            q('.ah-listen-status').textContent = text;
            q('.ah-listen-send').disabled = name !== 'listening';
        } else if (name === 'thinking') {
            if (mode === 'listening') {
                q('.ah-wave').hidden = true;
                q('.ah-listen-status').textContent = text;
                q('.ah-listen-send').disabled = true;
            }
        } else if (name === 'speaking') {
            if (mode === 'listening') setMode('answer');
        } else if (name === 'error') {
            if (preserveAnswer) {
                if (mode === 'listening') setMode('answer');
                speechNote = 'Speech is unavailable.';
                syncSpeechStatus();
            } else {
                clearSpeechStatus();
                showBubbleAnswer({ prompt: q('.ah-caption').textContent || '', kicker: 'Argyle', body: text || OFFLINE_TEXT, showOpenLink: false });
            }
        } else if (name === 'idle' && mode === 'listening') {
            if (recent.length) setMode('recent');
            else { setMode('greeting'); renderGreeting(); }
        }
    }

    async function ensureDm(owner = currentId()) {
        if (window.PwaArgyle && typeof window.PwaArgyle.ensureDm === 'function') {
            return window.PwaArgyle.ensureDm(owner);
        }
        if (!channels.has(owner)) {
            const req = (async () => {
                const res = await fetch(base() + 'api/channels/dm', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ member_id: owner, other_member_id: ARGYLE_ID }),
                });
                const data = await res.json().catch(() => ({}));
                if (!res.ok || !data.id) {
                    const err = new Error(data.detail || "Argyle isn't available for this account.");
                    err.refused = res.status >= 400 && res.status < 500;
                    throw err;
                }
                return data;
            })();
            channels.set(owner, req);
            req.catch(() => { if (channels.get(owner) === req) channels.delete(owner); });
        }
        return channels.get(owner);
    }

    async function ensureChannel(reqTurn = null) {
        const owner = currentId(), gen = epoch;
        try {
            const ch = await ensureDm(owner);
            if (live(gen)) channelId = ch.id;
            return ch.id;
        } catch (err) {
            if (live(gen) && (reqTurn === null || reqTurn === turn)) {
                const text = err && err.refused ? err.message : OFFLINE_TEXT;
                showBubbleAnswer({ prompt: q('.ah-you').textContent, kicker: 'Argyle', body: text, showOpenLink: false });
            }
            return null;
        }
    }

    async function sendToArgyle(text) {
        const body = String(text || '').trim();
        if (!opened || !body || activeSendTurn !== null) return;
        const context = currentAskContext();
        const gen = epoch, reqTurn = ++turn;
        if (voiceLive && window.ChauffeurPhoneVoice) window.ChauffeurPhoneVoice.stop(false);
        voiceLive = false;
        talkPending = false;
        clearSpeechStatus();
        clearAnswerArea();
        setMode('answer');
        q('.ah-you').textContent = body;
        q('.ah-you-row').hidden = false;
        q('.ah-beat').hidden = false;
        q('.ah-beat-label').textContent = 'Argyle';
        q('.ah-beat-text').textContent = 'Thinking…';
        clearTimeout(timer);
        timer = null;
        activeSendTurn = reqTurn;
        dmTurn = reqTurn;
        streamPending = false;
        replyId = null;
        replyCardJson = null;
        recordingReplySeen = false;
        const ch = channelId || await ensureChannel(reqTurn);
        if (!ch || !live(gen) || reqTurn !== turn) {
            if (activeSendTurn === reqTurn) activeSendTurn = null;
            if (dmTurn === reqTurn) dmTurn = null;
            return;
        }
        try {
            const payload = { sender_member_id: member, body };
            if (context) payload.context = context;
            const res = await fetch(base() + 'api/channels/' + ch + '/messages', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            if (!res.ok) {
                const data = await res.json().catch(() => ({}));
                const err = new Error('send failed');
                err.detail = res.status >= 400 && res.status < 500 ? data.detail : null;
                throw err;
            }
            const msg = await res.json();
            if (!live(gen) || reqTurn !== turn) return;
            afterId = msg.id;
            timer = setTimeout(() => {
                if (live(gen) && reqTurn === turn && dmTurn === reqTurn && activeSendTurn === null && replyId === null) {
                    showBubbleAnswer({
                        prompt: body,
                        kicker: 'Argyle',
                        body: 'Still thinking — the reply will land in Messages.',
                        showOpenLink: true,
                    });
                }
            }, 45000);
        } catch (err) {
            if (live(gen) && reqTurn === turn) {
                streamPending = false;
                if (dmTurn === reqTurn) dmTurn = null;
                showBubbleAnswer({
                    prompt: body,
                    kicker: 'Argyle',
                    body: (err && err.detail) || OFFLINE_TEXT,
                    showOpenLink: false,
                });
            }
        } finally {
            if (activeSendTurn === reqTurn) activeSendTurn = null;
            if (live(gen) && reqTurn === turn) {
                if (streamPending) { streamPending = false; pull(); }
            }
        }
    }

    async function pull({ voiceReply = false } = {}) {
        if (!opened || !channelId) return;
        const voicePending = () => !voiceReply && voiceLive && ['starting', 'listening', 'thinking'].includes(voiceState);
        const sendPending = activeSendTurn !== null;
        if (sendPending) streamPending = true;
        if ((sendPending || dmTurn !== turn || voicePending()) && !heldMessageCards().length) return;
        const gen = epoch, reqTurn = turn, ch = channelId, reqRec = voiceRec;
        try {
            // Reconcile retained offers within the reply window. Older offers
            // keep their last known state without downloading lifetime history.
            const res = await fetch(base() + 'api/channels/' + ch + '/messages?limit=20');
            if (!res.ok) throw new Error('read failed');
            const messages = await res.json();
            if (!live(gen) || ch !== channelId) return;
            reconcileOfferOutcomes(messages);
            if (sendPending || activeSendTurn !== null || reqTurn !== turn || dmTurn !== reqTurn
                || voiceRec !== reqRec || voicePending()) return;
            const msg = newestReply(messages, afterId);
            if (!msg) return;
            const cardJson = JSON.stringify(msg.card || null);
            const sameReply = msg.id === replyId;
            if (sameReply && cardJson === replyCardJson) return;
            replyId = msg.id;
            replyCardJson = cardJson;
            recordingReplySeen = true;
            clearTimeout(timer);
            timer = null;
            const prompt = q('.ah-you').textContent || '';
            if (msg.card && msg.card.kind === 'app_card' && msg.card.card) {
                showCatalogAnswer({
                    card: msg.card.card,
                    params: msg.card.params || {},
                    title: msg.card.title || cardLabel(msg.card.card, msg.card.params),
                    prompt,
                    beatText: msg.body || instantBeatText(msg.card.card, msg.card.params),
                    offer: msg.card.offer || null,
                    messageId: msg.id,
                    preserveContextCleared: sameReply,
                });
            } else if (msg.card && msg.card.kind === 'built_card') {
                showBuiltCardAnswer({
                    card: msg.card,
                    prompt,
                    beatText: msg.body || (msg.card.header && msg.card.header.line) || '',
                    messageId: msg.id,
                    preserveContextCleared: sameReply,
                });
            } else if (msg.card) {
                showChatCardAnswer({ prompt, body: msg.body || '', card: msg.card });
            } else {
                showBubbleAnswer({ prompt, kicker: 'Argyle', body: msg.body || '', showOpenLink: true });
            }
            const refreshKey = msg.id + '|' + cardJson;
            if (!refreshedReplies.has(refreshKey)) {
                refreshedReplies.add(refreshKey);
                window.refreshTodaySurfaces?.(true);
            }
        } catch (_) {
            if (live(gen) && reqTurn === turn && dmTurn === reqTurn && voiceRec === reqRec
                && !sendPending && activeSendTurn === null && !voicePending()) {
                showBubbleAnswer({ prompt: q('.ah-you').textContent || '', kicker: 'Argyle', body: OFFLINE_TEXT, showOpenLink: false });
            }
        }
    }

    async function ask(text) {
        const clean = String(text || '').trim();
        if (!opened || !clean) return;
        if (root) q('.ah-input').value = '';
        const match = typeof pwaCardMatch === 'function' ? pwaCardMatch(clean) : null;
        if (match && match.card) {
            selectCatalogCard({
                card: match.card,
                params: match.params || {},
                title: cardLabel(match.card, match.params),
                prompt: clean,
                beatText: instantBeatText(match.card, match.params),
            });
            return;
        }
        await sendToArgyle(clean);
    }

    async function startTalk() {
        if (!opened || activeSendTurn !== null || !window.ChauffeurPhoneVoice) return;
        const context = currentAskContext();
        q('.ah-input').blur();
        retireDmTurn();
        voiceRec++;
        clearSpeechStatus();
        talkPending = true;
        q('.ah-caption').hidden = true;
        q('.ah-caption').textContent = '';
        setVoiceUi('starting');
        const gen = epoch, reqTurn = ++turn;
        dmTurn = reqTurn;
        let answered = false;
        const currentVoice = () => live(gen) && reqTurn === turn;
        const ch = channelId || await ensureChannel(reqTurn);
        if (!ch || !currentVoice() || !talkPending) {
            if (dmTurn === reqTurn) dmTurn = null;
            if (currentVoice()) {
                talkPending = false;
                window.ChauffeurPhoneVoice?.releaseAudioContext?.();
            }
            return;
        }
        voiceLive = true;
        async function anchorVoice(text) {
            try {
                const res = await fetch(base() + 'api/channels/' + ch + '/messages?limit=20');
                if (!res.ok) return;
                const messages = await res.json();
                if (!currentVoice()) return;
                const after = messages.findIndex(m => m.id === afterId);
                const newest = text === undefined ? messages[messages.length - 1]
                    : messages.slice(after + 1).reverse().find(m => m.sender_member_id === member && m.body === text);
                if (newest) afterId = newest.id;
            } catch (_) { /* continue voice turn */ }
        }
        await anchorVoice();
        if (!currentVoice() || !talkPending) {
            voiceLive = false;
            if (dmTurn === reqTurn) dmTurn = null;
            return;
        }
        talkPending = false;
        const host = {
            status(label, name) {
                if (!currentVoice()) return;
                if (name === 'idle') {
                    voiceLive = false;
                    setVoiceUi('idle');
                } else if (name === 'error') {
                    voiceLive = false;
                    const heard = answered || recordingReplySeen;
                    // No answer in this recording: retire the DM turn so a late stream cannot bring back an older reply.
                    if (!heard && dmTurn === reqTurn) dmTurn = null;
                    setVoiceUi('error', label, { preserveAnswer: heard });
                } else {
                    if (name === 'starting') {
                        voiceRec++;
                        answered = false;
                        recordingReplySeen = false;
                        clearSpeechStatus();
                        q('.ah-caption').hidden = true;
                        q('.ah-caption').textContent = '';
                    }
                    voiceLive = true;
                    setVoiceUi(name, label);
                }
            },
            transcript(text) {
                if (!currentVoice()) return;
                q('.ah-caption').textContent = text;
                q('.ah-caption').hidden = !text;
                q('.ah-you').textContent = text;
                anchorVoice(text);
            },
            reply(text) {
                if (!currentVoice()) return;
                answered = true;
                showBubbleAnswer({ prompt: q('.ah-caption').textContent || '', kicker: 'Argyle', body: text, showOpenLink: true });
                pull({ voiceReply: true });
            },
            channelId: () => ch,
            context: currentAskContext,
            isOpen: currentVoice,
        };
        await window.ChauffeurPhoneVoice.start({ host, context });
        if (window.ChauffeurPhoneVoice.state === 'idle') voiceLive = false;
    }

    function finishTalk() {
        if (!opened) return;
        if (talkPending) {
            talkPending = false;
            if (dmTurn === turn) dmTurn = null;
            setVoiceUi('idle');
            return;
        }
        window.ChauffeurPhoneVoice?.done?.();
    }

    function cancelTalk() {
        if (!opened) return;
        talkPending = false;
        voiceLive = false;
        retireDmTurn();
        turn++;
        clearSpeechStatus();
        window.ChauffeurPhoneVoice?.stop?.(false);
        setVoiceUi('idle');
    }

    function focusInput() {
        if (!opened || !root) return;
        if (mode === 'listening') cancelTalk();
        q('.ah-input').focus();
    }

    function bindOrb(el) {
        if (!el) return;
        el.innerHTML = typeof ArgyleOrb !== 'undefined' ? ArgyleOrb.glyph() : '';
        if (typeof pwaArgyleBindOrb === 'function') {
            pwaArgyleBindOrb(el, {
                holdMs: 350,
                onTap: focusInput,
                onHoldStart: startTalk,
                onHoldEnd: finishTalk,
            });
        } else {
            el.addEventListener('click', focusInput);
        }
    }

    function build() {
        if (root) return;
        root = document.createElement('section');
        root.id = 'pwa-home';
        root.className = 'ah-shell';
        root.setAttribute('aria-label', 'Argyle home');
        root.hidden = true;
        const chipsHtml = CHIPS.map(c =>
            `<button type="button" class="ah-chip" data-ask="${c.ask.replace(/"/g, '&quot;')}">${c.label}</button>`
        ).join('');
        root.innerHTML = '<div class="ah-listen-glow" hidden aria-hidden="true"></div>'
            + '<div class="ah-topbar">'
            + '<span class="ah-date"></span>'
            + '<button type="button" class="ah-avatar-btn" aria-label="Your profile"><span class="ah-avatar"></span></button>'
            + '</div>'
            + '<div class="ah-orb-compact-wrap" hidden>'
            + '<button type="button" class="argyle-orb ah-orb-compact" aria-label="Hold to talk to Argyle, tap to type"></button>'
            + '<p class="ah-orb-sub" hidden>Ask anything, or pull a recent card back.</p>'
            + '</div>'
            + '<main class="ah-main ah-view-greeting">'
            + '<div class="ah-orb-stage">'
            + '<button type="button" class="argyle-orb ah-orb-hero" aria-label="Hold to talk to Argyle, tap to type"></button>'
            + '<p class="ah-greeting-line"></p>'
            + '</div>'
            + '<div class="ah-carousel" aria-label="Greeting card">'
            + '<div class="ah-carousel-active"><div class="ah-greeting-card-host"></div></div>'
            + '<button type="button" class="ah-carousel-peek" aria-hidden="true" tabindex="-1" hidden>'
            + '<span class="ah-peek-icon" aria-hidden="true"></span>'
            + '<span class="ah-peek-copy"><span class="ah-peek-kicker"></span><span class="ah-peek-title"></span></span>'
            + '</button>'
            + '</div>'
            + '<div class="ah-why-row"><p class="ah-why-text"></p><button type="button" class="ah-runner-hint" hidden></button></div>'
            + '<div class="ah-dots" aria-hidden="true"></div>'
            + '</main>'
            + '<main class="ah-scroll ah-view-answer" hidden>'
            + '<div class="ah-you-row" hidden><span class="ah-you"></span></div>'
            + '<section class="ah-beat" aria-label="Argyle answer" hidden>'
            + '<div class="ah-beat-head"><p class="ah-beat-label"></p>'
            + '<button type="button" class="ah-card-dismiss" aria-label="Dismiss card" hidden>Dismiss</button></div>'
            + '<p class="ah-beat-text" role="status"></p>'
            + '<div class="ah-beat-offer ah-offer-slot" hidden></div>'
            + '</section>'
            + '<div class="ah-card-host" hidden></div>'
            + '<article class="ah-bubble" aria-label="Argyle reply" hidden>'
            + '<p class="ah-bubble-kicker"></p>'
            + '<p class="ah-bubble-body" role="status"></p>'
            + '<button type="button" class="ah-bubble-link" hidden><span>Open in the app</span><span aria-hidden="true">›</span></button>'
            + '</article>'
            + '<p class="ah-speech-status" role="status" hidden></p>'
            + '<div class="ah-answer-recent" hidden>'
            + '<p class="ah-section-kicker"><span>Recent cards</span><span class="ah-recent-count"></span></p>'
            + '<div class="ah-recent-strip" role="list" aria-label="Recent cards"></div>'
            + '</div>'
            + '</main>'
            + '<main class="ah-main ah-view-recent" hidden>'
            + '<section class="ah-kept-section" aria-label="Kept cards" hidden>'
            + '<p class="ah-section-kicker"><span>Kept cards</span><span class="ah-kept-count"></span></p>'
            + '<div class="ah-recent-strip ah-kept-strip" role="list" aria-label="Kept cards"></div>'
            + '</section>'
            + '<p class="ah-section-kicker ah-recent-kicker"><span>Recent cards</span><span class="ah-recent-count"></span></p>'
            + '<div class="ah-recent-strip" role="list" aria-label="Recent cards"></div>'
            + '<section class="ah-swipe-stage" aria-label="Bring dismissed card back" hidden>'
            + '<div class="ah-swipe-cue"><span class="ah-swipe-cue-title"></span><span>Swipe or tap to bring back</span></div>'
            + '<button type="button" class="ah-slot-frame">'
            + '<span class="ah-slot-ghost" aria-hidden="true"><span class="ah-slot-arrow">←</span></span>'
            + '<span class="ah-swiping-card"><span class="ah-swiping-icon" aria-hidden="true"></span>'
            + '<span class="ah-swiping-copy"><span class="ah-swiping-title"></span><span class="ah-swiping-meta"></span></span></span>'
            + '</button>'
            + '</section>'
            + '</main>'
            + '<main class="ah-listen-stage ah-view-listening" aria-live="polite" hidden>'
            + '<div class="ah-orb-rings"><div class="ah-ring ah-ring-2" aria-hidden="true"></div>'
            + '<div class="ah-ring ah-ring-1" aria-hidden="true"></div>'
            + '<button type="button" class="argyle-orb ah-orb-listening" aria-label="Listening, release to send"></button></div>'
            + '<div class="ah-wave" hidden aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div>'
            + '<p class="ah-listen-status" role="status">Starting microphone…</p>'
            + '<p class="ah-caption" hidden></p>'
            + '<p class="ah-listen-hint">Release to send · or tap below to cancel</p>'
            + '</main>'
            + '<footer class="ah-bottom">'
            + '<div class="ah-listen-actions" hidden>'
            + '<button type="button" class="ah-listen-btn ah-listen-cancel">Cancel</button>'
            + '<button type="button" class="ah-listen-btn ah-listen-send">Send now</button>'
            + '</div>'
            + `<div class="ah-chips" role="group" aria-label="Suggestions">${chipsHtml}</div>`
            + '<div class="ah-about" hidden>'
            + '<span class="ah-about-text"></span>'
            + '<button type="button" class="ah-about-clear" aria-label="Stop asking about this card">×</button>'
            + '</div>'
            + '<div class="ah-dock">'
            + '<form class="ah-composer">'
            + '<input type="text" class="ah-input" placeholder="Ask Argyle…" aria-label="Ask Argyle" autocomplete="off">'
            + '<button type="button" class="ah-mic-btn" aria-label="Talk to Argyle">'
            + '<svg width="21" height="21" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24" aria-hidden="true">'
            + '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/>'
            + '</svg></button>'
            + '</form>'
            + '<button type="button" class="ah-fullapp-btn" aria-label="Open full app">'
            + '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            + '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/>'
            + '<rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>'
            + '</svg><span>App</span></button>'
            + '</div>'
            + '<div class="ah-grabber" aria-hidden="true"></div>'
            + '</footer>';
        document.body.appendChild(root);

        bindOrb(q('.ah-orb-hero'));
        bindOrb(q('.ah-orb-compact'));
        q('.ah-orb-listening').innerHTML = typeof ArgyleOrb !== 'undefined' ? ArgyleOrb.glyph() : '';
        q('.ah-orb-listening').addEventListener('click', finishTalk);

        q('.ah-avatar-btn').addEventListener('click', () => {
            if (typeof window.pwaOpenProfile === 'function') window.pwaOpenProfile();
        });

        q('.ah-composer').addEventListener('submit', event => {
            event.preventDefault();
            ask(q('.ah-input').value);
        });

        q('.ah-mic-btn').addEventListener('click', () => {
            if (voiceState === 'listening') finishTalk();
            else {
                window.ChauffeurPhoneVoice?.unlockAudio?.();
                startTalk();
            }
        });

        q('.ah-listen-cancel').addEventListener('click', cancelTalk);
        q('.ah-listen-send').addEventListener('click', finishTalk);
        q('.ah-fullapp-btn').addEventListener('click', () => openFullApp());
        q('.ah-card-dismiss').addEventListener('click', dismissCurrentCard);
        q('.ah-about-clear').addEventListener('click', () => {
            contextCleared = true;
            syncAboutLine();
        });

        q('.ah-chips').addEventListener('click', event => {
            const chip = event.target.closest('.ah-chip');
            if (!chip || chip.dataset.keptId) return;
            ask(chip.dataset.ask || chip.textContent);
        });

        q('.ah-card-host').addEventListener('click', event => {
            if (activeCard || !event.target.closest('button')) return;
            const gen = epoch, reqTurn = turn;
            setTimeout(() => { if (live(gen) && reqTurn === turn) pull(); }, 400);
        });

        const advanceGreeting = step => {
            if (greetingCandidates.length < 2) return;
            greetingIdx = (greetingIdx + step + greetingCandidates.length) % greetingCandidates.length;
            renderGreeting();
        };
        q('.ah-runner-hint').addEventListener('click', () => advanceGreeting(1));
        q('.ah-carousel-peek').addEventListener('click', () => advanceGreeting(1));

        // Horizontal swipe on greeting carousel -> runner-up
        let carTouch = null;
        q('.ah-carousel').addEventListener('touchstart', e => {
            carTouch = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY } : null;
        }, { passive: true });
        q('.ah-carousel').addEventListener('touchend', e => {
            const s = carTouch, end = e.changedTouches[0];
            carTouch = null;
            if (!s || !end) return;
            const dx = end.clientX - s.x, dy = end.clientY - s.y;
            if (Math.abs(dx) >= 45 && Math.abs(dx) > 1.5 * Math.abs(dy)) {
                advanceGreeting(dx < 0 ? 1 : -1);
            }
        }, { passive: true });

        // Horizontal swipe on active card -> dismiss to recent
        let cardTouch = null;
        q('.ah-card-host').addEventListener('touchstart', e => {
            cardTouch = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY } : null;
        }, { passive: true });
        q('.ah-card-host').addEventListener('touchend', e => {
            const s = cardTouch, end = e.changedTouches[0];
            cardTouch = null;
            if (!s || !end || mode !== 'answer') return;
            const dx = end.clientX - s.x, dy = end.clientY - s.y;
            if (Math.abs(dx) >= 65 && Math.abs(dx) > 2 * Math.abs(dy)) dismissCurrentCard();
        }, { passive: true });

        // Swipe or tap on dismissed card stage -> restore dismissed card
        const bringBack = () => {
            if (!lastDismissed) return;
            const item = lastDismissed;
            lastDismissed = null;
            if (item.card === 'built_card') {
                if (item.keptId && keptCards.some(k => k.id === item.keptId)) {
                    void openKeptCard(item.keptId);
                } else if (item.builtCard) {
                    selectBuiltCard(item.builtCard, {
                        beatLabel: item.beatLabel || '',
                        beatText: item.beatText,
                        keptId: item.keptId,
                        messageId: item.messageId || null,
                    });
                }
                return;
            }
            selectCatalogCard({
                card: item.card,
                params: item.params,
                title: item.title,
                prompt: '',
                beatLabel: item.beatLabel || '',
                beatText: item.beatText || instantBeatText(item.card, item.params),
                offer: item.offer || null,
                messageId: item.messageId || null,
            });
        };
        q('.ah-slot-frame').addEventListener('click', bringBack);
        let stageTouch = null;
        q('.ah-swipe-stage').addEventListener('touchstart', e => {
            stageTouch = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY } : null;
        }, { passive: true });
        q('.ah-swipe-stage').addEventListener('touchend', e => {
            const s = stageTouch, end = e.changedTouches[0];
            stageTouch = null;
            if (!s || !end || mode !== 'recent') return;
            const dx = end.clientX - s.x, dy = end.clientY - s.y;
            if (Math.abs(dx) >= 45 && Math.abs(dx) > 1.5 * Math.abs(dy)) bringBack();
        }, { passive: true });

        // Swipe up on bottom dock -> open full app
        let dockTouch = null;
        q('.ah-bottom').addEventListener('touchstart', e => {
            dockTouch = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY } : null;
        }, { passive: true });
        q('.ah-bottom').addEventListener('touchend', e => {
            const s = dockTouch, end = e.changedTouches[0];
            dockTouch = null;
            if (!s || !end || mode === 'listening') return;
            const dx = end.clientX - s.x, dy = end.clientY - s.y;
            if (dy <= -55 && Math.abs(dy) > 1.5 * Math.abs(dx)) openFullApp();
        }, { passive: true });

        for (const sel of ['.ah-view-answer', '.ah-view-greeting', '.ah-view-recent']) {
            const scroller = q(sel);
            if (scroller) {
                scroller.addEventListener('scroll', () => syncScrollFade(scroller), { passive: true });
            }
        }
        if (typeof ResizeObserver === 'function') {
            const ro = new ResizeObserver(scheduleScrollFades);
            for (const sel of ['.ah-view-answer', '.ah-view-greeting', '.ah-view-recent', '.ah-card-host', '.ah-greeting-card-host', '.ah-bottom']) {
                const el = q(sel);
                if (el) ro.observe(el);
            }
        }
        window.addEventListener('resize', scheduleScrollFades);
    }

    function bindPopstate() {
        if (popBound) return;
        popBound = true;
        window.addEventListener('popstate', event => {
            if (!opened && event.state && event.state.pwaHome && isEnabled()) {
                open({ fromBack: true });
            }
        });
    }

    function postUsage() {
        try {
            fetch(base() + 'api/usage', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ type: 'app_tab', category: 'argyle_home' }),
                keepalive: true,
            }).catch(() => {});
        } catch (_) { /* ignore */ }
    }

    function open({ fromBack = false } = {}) {
        if (!isAdultAllowed()) return false;
        unmountCard();
        const clearOverlay = !!(window.PwaArgyle?.isOpen() && window.PwaNav
            && (window.PwaNav.depth() > 0 || history.state?.pwaOverlay === 'argyle'));
        window.PwaArgyle?.close?.('view', {keepHistory:clearOverlay});
        if (typeof pwaHouseActive !== 'undefined' && pwaHouseActive) pwaHouseActive.clearing = true;
        if (typeof pwaDriveOpen === 'function') pwaDriveOpen.clearing = true;
        let cleared;
        try {
            cleared = window.PwaNav?.clear({extra:clearOverlay ? 1 : 0, restoreFocus:false});
        } finally {
            if (typeof pwaDriveOpen === 'function') pwaDriveOpen.clearing = false;
        }
        build();
        bindPopstate();
        const owner = currentId();
        const memberChanged = member !== owner;
        if (memberChanged) {
            recent = [];
            keptCards = [];
            lastDismissed = null;
            channelId = null;
            afterId = null;
            replyId = null;
            replyCardJson = null;
        }
        member = owner;
        opened = true;
        epoch++;
        turn++;
        greetingIdx = 0;
        activeCard = null;
        contextCleared = false;
        queryLanded = false;
        retireDmTurn();
        clearSpeechStatus();
        voiceLive = false;
        talkPending = false;
        voiceState = 'idle';

        document.documentElement.dataset.pwaHome = '1';
        const bar = document.getElementById('pwa-tab-bar');
        if (bar) bar.hidden = true;
        root.hidden = false;
        syncHeader();
        renderChips();
        setMode('greeting');
        renderGreeting();
        void loadKeptCards();
        if (!fromBack) {
            const openedEpoch = epoch;
            const stamp = () => {
                if (!opened || epoch !== openedEpoch) return;
                try {
                    history.replaceState(Object.assign({}, history.state || {}, { pwaHome: true }), '');
                } catch (_) { /* ignore */ }
            };
            // PwaNav removes screens now, but its history walk settles later.
            // Stamp the root entry rather than the thread being walked past.
            if (cleared?.then) cleared.then(stamp);
            else stamp();
        }
        postUsage();
        return true;
    }

    function close(reason) {
        if (!opened) return;
        opened = false;
        epoch++;
        turn++;
        retireDmTurn();
        clearSpeechStatus();
        talkPending = false;
        if (voiceLive) window.ChauffeurPhoneVoice?.stop?.(false);
        voiceLive = false;
        voiceState = 'idle';
        unmountCard();
        activeCard = null;
        contextCleared = false;
        queryLanded = false;
        syncAboutLine();
        delete document.documentElement.dataset.pwaHome;
        const bar = document.getElementById('pwa-tab-bar');
        if (bar) bar.hidden = false;
        if (root) root.hidden = true;
        if (reason === 'signout') {
            member = null;
            channelId = null;
            recent = [];
            keptCards = [];
            lastDismissed = null;
        }
    }

    function openFullApp(view) {
        unmountCard();
        if (!opened) {
            if (view && typeof window.setView === 'function') window.setView(view);
            return;
        }
        try {
            if (!history.state || !history.state.pwaHome) {
                history.replaceState(Object.assign({}, history.state || {}, { pwaHome: true }), '');
            }
            history.pushState({ pwaFullApp: true, pwaDepth: 0 }, '');
        } catch (_) { /* ignore */ }
        close('fullapp');
        const targetView = view || (typeof currentView === 'string' && currentView) || 'myday';
        if (typeof window.setView === 'function') window.setView(targetView);
    }

    function stripCardQueryParams() {
        try {
            const url = new URL(window.location.href);
            let changed = false;
            for (const key of Array.from(url.searchParams.keys())) {
                if (key === 'card' || key.startsWith('card_')) {
                    url.searchParams.delete(key);
                    changed = true;
                }
            }
            if (!changed) return;
            const search = url.searchParams.toString();
            const nextUrl = url.pathname + (search ? '?' + search : '') + (url.hash || '');
            history.replaceState(history.state, '', nextUrl);
        } catch (_) { /* ignore */ }
    }

    function openFromQuery(search) {
        if (!isEnabled()) return false;
        if (typeof pwaCardFromQuery !== 'function') return false;
        const qStr = search !== undefined ? search : (window.location && window.location.search) || '';
        const hit = pwaCardFromQuery(qStr);
        if (!hit || !hit.card) return false;
        if ((!opened || window.PwaNav?.depth() > 0) && !open()) return false;
        queryLanded = true;
        selectCatalogCard({
            card: hit.card,
            params: hit.params || {},
            beatLabel: 'From a notification',
        });
        if (search === undefined) stripCardQueryParams();
        return true;
    }

    function sync(opts = {}) {
        bindPopstate();
        if (isEnabled()) {
            if (!opened || member !== currentId()) open();
            else syncHeader();
            if (!opts.deferQuery) openFromQuery();
        } else if (opened) {
            close('sync');
        }
    }

    function onBriefUpdated() {
        if (!opened || mode !== 'greeting') return;
        renderGreeting();
    }

    window.PwaHome = {
        open,
        close,
        sync,
        openFromQuery,
        landedFromQuery: () => queryLanded,
        ask,
        openFullApp,
        openCardInApp,
        showCard,
        showBuiltCard,
        openKeptCard,
        loadKeptCards,
        keptCards: () => keptCards.slice(),
        dismissCard: dismissCurrentCard,
        syncHeader,
        onBriefUpdated,
        isOpen: () => opened,
        isEnabled,
        recent: () => recent.slice(),
        pull,
        onStream(ch) { if (opened && ch === channelId) return pull(); },
    };
})();
