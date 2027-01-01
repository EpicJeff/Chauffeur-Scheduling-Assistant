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
        meal: { title: 'Dinner', icon: '🍽️', view: 'meals' },
        house_ask: { title: 'House question', icon: '🏠', view: 'myday' },
        fun: { title: 'Something fun', icon: '✨', view: 'myday' },
    };

    const SUGGESTION_WHY = {
        idea: 'an idea for you all',
        memory: 'from your photos',
        celebration: 'worth celebrating',
        followup: 'after your plan',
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
    let replyDeviceActionJson = null;
    let recordingReplySeen = false;
    let voiceRec = 0;
    let voiceSession = 0;
    let timer = null;
    let activeSendTurn = null;
    let dmTurn = null;
    let awaitingReply = false;
    let streamPending = false;
    let speechNote = '';
    let voiceLive = false;
    let talkPending = false;
    let voiceState = 'idle';
    let answerWaiting = null;
    let repaintingReply = false;
    let reaction = null, heldReaction = null, reactionTimer = null;
    const reactedMessages = new Set();
    const offerTapContexts = new Map();

    function cancelReaction() {
        clearTimeout(reactionTimer); reactionTimer = null;
        reaction = null; heldReaction = null;
    }

    function restingState() {
        if (!opened) return 'idle';
        if ((voiceLive || talkPending) && ['starting', 'listening', 'thinking', 'speaking'].includes(voiceState)) {
            return voiceState === 'starting' ? 'listening' : voiceState;
        }
        if (awaitingReply) return 'thinking';
        return mode === 'answer' && answerWaiting ? 'asking' : 'idle';
    }

    function react(state, id = null, fromTap = false) {
        if (!opened || !['done', 'couldnt'].includes(state)) return;
        if (id !== null) {
            if (reactedMessages.has(String(id))) return;
            reactedMessages.add(String(id));
        }
        cancelReaction();
        if (['starting', 'listening'].includes(voiceState) && voiceLive) return;
        const pending = {state, turn, epoch, rec: voiceRec, id: replyId, at: performance.now(), fromTap};
        if (voiceState === 'speaking' && voiceLive) { heldReaction = pending; return; }
        reaction = pending;
        syncOrbs();
        reactionTimer = setTimeout(() => {
            if (reaction !== pending) return;
            reaction = null; reactionTimer = null;
            syncOrbs();
        }, state === 'done' ? 1600 : 2600);
    }

    function reactionContext() { return opened ? `${epoch}:${turn}:${voiceRec}` : null; }

    window.addEventListener('argyle-home-action', event => {
        const data = event.detail || {};
        if (!opened || !data.context || data.context !== reactionContext()) return;
        if (data.status !== 'error' && data.status !== 'pending') answerWaiting = null;
        syncOrbs();
        if (data.positive && data.status !== 'pending') react(data.status === 'error' ? 'couldnt' : 'done', null, true);
    });
    let inlineListening = false;
    let inlineHeardTranscript = false;
    let activeRestore = null;
    let activeIsSummary = false;
    let activeMountMeta = null;
    let activeCard = null;
    let contextCleared = false;
    let queryLanded = false;
    let lastDismissed = null;
    let greetingCandidates = [];
    let greetingIdx = 0;
    let dismissedGreetingKeys = new Set();
    let dismissedHouseQuestions = new Set();
    let greetingBare = false;
    let preListenMode = 'greeting';
    let recent = [];
    let keptCards = [];
    let readyBoards = [];
    let houseAsks = [], houseAsksDenied = false;
    async function loadHouseAsks() {
        if (houseAsksDenied || typeof pwaHouseAskAllowed !== 'function' || !pwaHouseAskAllowed()) { houseAsks = []; return; }
        const gen = epoch, owner = currentId();
        try {
            const res = await fetch(base() + 'api/house-watch/asks');
            if (!live(gen) || owner !== currentId()) return;
            if (res.status === 403) { houseAsksDenied = true; houseAsks = []; return; }
            if (res.ok) {
                const data = await res.json(); if (!live(gen)) return;
                // The person is reading what became of their answer.
                if (typeof pwaHouseAskShowing !== 'undefined' && pwaHouseAskShowing > 0) return;
                const next = (data.asks || []).filter(a => a.state === 'open');
                const fresh = next.some(a => !houseAsks.some(b => b.id === a.id));
                if (JSON.stringify(next) !== JSON.stringify(houseAsks)) {
                    houseAsks = next; pendingGreetingRedraw = true;
                    // Only a new question may lead; one that went away moves nobody.
                    if (fresh) { pendingGreetingLead = true; pendingGreetingPreserve = false; }
                    else if (!pendingGreetingLead) pendingGreetingPreserve = true;
                    flushGreetingRedraw();
                }
            }
        } catch (_) {}
    }
    let homeSuggestion = null;
    let suggestionOpenSeq = 0;
    let lastSuggestionOpen = 0;
    let dismissedSuggestionIds = new Set();
    let pendingGreetingRedraw = false;
    let pendingGreetingLead = false;
    let pendingGreetingPreserve = false;
    let waitingRecheck = null;
    let waitingRecheckAgain = false;
    let lastWaitingRecheck = -Infinity;
    let confirmOpen = false;
    let popBound = false;
    let inputFocused = false;
    let blurTimer = null;
    let trayInteracting = false;
    let trayInteractTimer = null;
    let askedPrompt = '';
    let sheetState = null;
    let pendingSheetBack = 0;
    let lastCardSwipeAt = 0;
    let vvBound = null;
    let vvRaf = null;
    let vvScheduled = false;
    let lastKb = -1;

    const INTERACTIVE_SEL = 'button, a, input, select, textarea, label, summary, [role="button"], [role="checkbox"], [role="switch"], [role="link"], [onclick]';
    const mutate = fn => (window.Alpine ? window.Alpine.mutateDom(fn) : fn());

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
        if (card === 'meal') {
            if (p.date === 'tomorrow') return 'Dinner tomorrow';
            return 'Dinner';
        }
        if (card === 'chores' && p.segment === 'check') return 'Chores to check';
        if (card === 'chores' && p.segment === 'available') return 'Available chores';
        return cardMeta(card).title;
    }

    function cardTileTitle(card, params) {
        const p = params || {};
        if (card === 'day' && p.scope === 'family' && !p.through) {
            const today = typeof todayStr === 'function' ? todayStr() : new Date().toLocaleDateString('en-CA');
            const tomorrow = new Date(today + 'T12:00:00');
            tomorrow.setDate(tomorrow.getDate() + 1);
            let label = 'Today';
            if (p.date === 'tomorrow' || p.date === tomorrow.toLocaleDateString('en-CA')) label = 'Tomorrow';
            else if (p.date && p.date !== 'today' && p.date !== today) {
                const date = new Date(p.date + 'T12:00:00');
                label = isNaN(date.getTime()) ? 'Day' : date.toLocaleDateString('en-GB',
                    { weekday: 'short', day: 'numeric', month: 'short' }).replace(',', '');
            }
            return 'Family · ' + label;
        }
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
        if (card === 'house_ask') return p.id ? 'I noticed something.' : "Here's what I noticed.";
        if (card === 'day' && (!p.date || p.date === 'today')) {
            return briefLine(rows, needs, clockOpts) || "Here's your day.";
        }
        if (card === 'next_thing' || card === 'needs_you') {
            return briefLine(rows, needs, clockOpts) || `Here's ${cardMeta(card).title.toLowerCase()}.`;
        }
        if (card === 'plan_day') {
            if (p.date === 'tomorrow') return "Here's who's driving tomorrow.";
            if (p.date && p.date !== 'today' && /^\d{4}-\d{2}-\d{2}$/.test(p.date) && typeof pwaWeekday === 'function') {
                return `Here's who's driving ${pwaWeekday(p.date)}.`;
            }
            return "Here's who's driving today.";
        }
        if (card === 'day' && p.date === 'tomorrow') return "Here's tomorrow's schedule.";
        if (card === 'day' && p.date && p.date !== 'today' && /^\d{4}-\d{2}-\d{2}$/.test(p.date) && typeof pwaWeekday === 'function') {
            return `Here's ${pwaWeekday(p.date)}'s schedule.`;
        }
        if (card === 'meal') {
            if (p.date === 'tomorrow') return "Here's tomorrow's dinner.";
            if (p.date && p.date !== 'today' && /^\d{4}-\d{2}-\d{2}$/.test(p.date) && typeof pwaWeekday === 'function') {
                return `Here's dinner for ${pwaWeekday(p.date)}.`;
            }
            return "Here's tonight's dinner.";
        }
        if (card === 'chores') return p.segment === 'check' ? 'Chores waiting for your check.' : 'Here are your chores.';
        if (card === 'lists') return 'Here are your household lists.';
        if (card === 'tasks') return 'Here are your household tasks.';
        if (card === 'projects') return 'Here are your active projects.';
        if (card === 'rewards') return 'Here are the family rewards.';
        if (card === 'drive') return "Here's your drive.";
        return `Here's ${cardMeta(card).title.toLowerCase()}.`;
    }

    function unmountCard() {
        closeCardSheet({ skipHistory: false, restoreFocus: false, remountSummary: false });
        const fn = activeRestore;
        activeRestore = null;
        activeIsSummary = false;
        activeMountMeta = null;
        if (typeof fn === 'function') {
            try { fn(); } catch (e) { console.error('PwaHome restore failed', e); }
        }
        if (root) {
            const gHost = q('.ah-greeting-card-host');
            const aHost = q('.ah-card-host');
            if (gHost) {
                gHost.replaceChildren();
                gHost.classList.remove('ah-host-framed');
                syncCardExpandButton(gHost);
            }
            if (aHost) {
                aHost.replaceChildren();
                aHost.classList.remove('ah-host-framed');
                syncCardExpandButton(aHost);
            }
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

    function funSuggestionOptions(card, suggestion) {
        if (card === 'fun' && suggestion) {
            return { fromSuggestion: true, onActed: suggestionActed(suggestion) };
        }
    }

    function mountCatalogDetails(card, host, params, suggestion) {
        const opts = funSuggestionOptions(card, suggestion);
        if (opts && typeof window.PwaFun?.mount === 'function') {
            return window.PwaFun.mount(host, params, opts);
        }
        return window.PwaCards?.mount?.(card, host, params);
    }

    function attachCatalogInto(host, card, params, explicitTitle, note, { preferSummary = true, suggestion } = {}) {
        const empty = () => {
            unmountCard();
            renderFallbackCard(host, card, params, explicitTitle, note);
        };
        host.addEventListener('pwa-card-empty', empty);
        let restore = null;
        let usedSummary = false;
        if (preferSummary) {
            try {
                const opts = funSuggestionOptions(card, suggestion);
                if (opts && typeof window.PwaFun?.summary === 'function') {
                    restore = window.PwaFun.summary(host, params || {}, opts);
                } else if (typeof window.PwaCards?.summary === 'function') {
                    restore = window.PwaCards.summary(card, host, params || {});
                }
            } catch (e) { console.error('PwaHome summary failed', e); restore = null; }
            if (typeof restore === 'function') usedSummary = true;
        }
        if (typeof restore !== 'function') {
            try { restore = mountCatalogDetails(card, host, params || {}, suggestion); }
            catch (e) { console.error('PwaHome mount failed', e); restore = null; }
            usedSummary = false;
        }
        if (typeof restore === 'function') {
            activeIsSummary = usedSummary;
            activeMountMeta = { host, card, params: params || {}, explicitTitle, note, suggestion };
            activeRestore = () => {
                host.removeEventListener('pwa-card-empty', empty);
                activeIsSummary = false;
                activeMountMeta = null;
                restore();
            };
            return true;
        }
        host.removeEventListener('pwa-card-empty', empty);
        renderFallbackCard(host, card, params, explicitTitle, note);
        return false;
    }

    function mountCatalogCard(host, card, params, explicitTitle, note, suggestion) {
        unmountCard();
        return attachCatalogInto(host, card, params, explicitTitle, note, { suggestion });
    }

    function houseSegmentFor(card, params) {
        const seg = params && params.segment;
        if (card === 'chores' && seg === 'available') return 'open';
        return seg;
    }

    function openCardInApp(card, params) {
        if (card === 'meal') {
            window.location.assign(base() + 'meals?tab=meals');
            return;
        }
        if (card === 'fun') {
            if (window.PwaFun && typeof window.PwaFun.open === 'function') {
                window.PwaFun.open(params || {});
            }
            return;
        }
        const meta = cardMeta(card);
        const adult = typeof pwaIsAdult === 'function' ? pwaIsAdult() : currentMemberRole() !== 'child';
        const familyDay = card === 'day' && params?.scope === 'family' && !params.through
            && adult && typeof pwaAllowed === 'function' && pwaAllowed('family');
        openFullApp(familyDay ? 'family' : !adult && card === 'projects' ? 'projects' : meta.view);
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
        if (activeCard.card === 'suggestion') {
            return activeCard.title || 'From Argyle';
        }
        return cardMeta(activeCard.card).title;
    }

    function aboutPlaceholderTitle() {
        if (!activeCard) return '';
        const title = activeCardTitle();
        if (!title) return '';
        if (activeCard.card === 'built_card') return title;
        return title.toLowerCase();
    }

    function seeCardTitle() {
        return aboutPlaceholderTitle() || 'card';
    }

    function candidateKey(entry) {
        if (!entry) return '';
        if (entry.card === 'built_card') {
            if (entry.keptId) return `built_card|kept=${entry.keptId}`;
            if (entry.params && entry.params.insight_id) {
                return `built_card|insight=${entry.params.insight_id}|as_of=${(entry.builtCard && entry.builtCard.as_of) || ''}`;
            }
            return `built_card|title=${entry.title || (entry.builtCard && entry.builtCard.header && entry.builtCard.header.title) || 'Card'}`;
        }
        return typeof pwaCardKey === 'function'
            ? pwaCardKey(entry.card, entry.params)
            : `${entry.card}|${JSON.stringify(entry.params || {})}`;
    }

    function setAskedPrompt(text) {
        askedPrompt = String(text || '').trim();
        if (!root) return;
        const you = q('.ah-you');
        if (you) you.textContent = askedPrompt;
        const youRow = q('.ah-you-row');
        if (youRow) youRow.hidden = true;
        const input = q('.ah-input');
        const hasVal = !!(input && input.value);
        const show = !!askedPrompt && !hasVal;
        const faint = q('.ah-asked-faint');
        if (faint) {
            faint.textContent = askedPrompt;
            faint.hidden = !show;
        }
        const comp = q('.ah-composer');
        if (comp) comp.classList.toggle('has-asked', show);
        syncAskPad();
    }

    function shouldShowTray() {
        return opened && (inputFocused || mode === 'listening');
    }

    function computeKeyboardInset() {
        if (!opened || !inputFocused || mode === 'listening') return 0;
        const vv = window.visualViewport;
        if (!vv || typeof vv.height !== 'number' || !Number.isFinite(vv.height)) return 0;
        const offsetTop = typeof vv.offsetTop === 'number' && Number.isFinite(vv.offsetTop) ? vv.offsetTop : 0;
        const kb = Math.max(0, window.innerHeight - vv.height - offsetTop);
        return kb < 80 ? 0 : Math.round(kb);
    }

    function syncAskPad() {
        if (!root) return;
        const dock = q('.ah-dock');
        const h = dock && !dock.hidden ? Math.round(dock.getBoundingClientRect().height) : 0;
        if (h > 0) root.style.setProperty('--ah-ask-h', `${h}px`);
    }

    function applyKeyboardInset() {
        if (!root) return;
        const kb = computeKeyboardInset();
        const nextVal = `${kb}px`;
        if (kb === lastKb && root.style.getPropertyValue('--ah-kb') === nextVal) return;
        lastKb = kb;
        root.style.setProperty('--ah-kb', nextVal);
        root.classList.toggle('ah-kb-open', kb > 0);
        syncAskPad();
        scheduleScrollFades();
        scheduleCardFrame();
    }

    function onVisualViewportChange() {
        if (vvScheduled) return;
        if (typeof requestAnimationFrame === 'function') {
            vvScheduled = true;
            vvRaf = requestAnimationFrame(() => {
                vvScheduled = false;
                vvRaf = null;
                applyKeyboardInset();
            });
            if (!vvScheduled) vvRaf = null;
        } else {
            applyKeyboardInset();
        }
    }

    function bindVisualViewport() {
        const vv = window.visualViewport || null;
        if (vvBound && vvBound !== vv) unbindVisualViewport();
        if (!vvBound && vv && typeof vv.addEventListener === 'function') {
            vv.addEventListener('resize', onVisualViewportChange);
            vv.addEventListener('scroll', onVisualViewportChange);
            vvBound = vv;
        }
        applyKeyboardInset();
    }

    function unbindVisualViewport() {
        vvScheduled = false;
        if (vvRaf !== null && typeof cancelAnimationFrame === 'function') {
            cancelAnimationFrame(vvRaf);
        }
        vvRaf = null;
        if (vvBound && typeof vvBound.removeEventListener === 'function') {
            vvBound.removeEventListener('resize', onVisualViewportChange);
            vvBound.removeEventListener('scroll', onVisualViewportChange);
        }
        vvBound = null;
        lastKb = -1;
        if (root) {
            root.style.setProperty('--ah-kb', '0px');
            root.classList.remove('ah-kb-open');
        }
    }

    function syncTray() {
        if (!root) return;
        const show = shouldShowTray();
        const tray = q('.ah-tray');
        if (tray) tray.hidden = !show;
        root.dataset.tray = show ? 'open' : 'closed';
        const chips = q('.ah-chips');
        if (chips) chips.hidden = !show;
        const strip = q('.ah-tray-tiles');
        if (strip) strip.hidden = !show || !strip.childElementCount;
        applyKeyboardInset();
        scheduleScrollFades();
    }

    function closeTray() {
        if (blurTimer !== null) {
            clearTimeout(blurTimer);
            blurTimer = null;
        }
        if (trayInteractTimer !== null) {
            clearTimeout(trayInteractTimer);
            trayInteractTimer = null;
        }
        inputFocused = false;
        trayInteracting = false;
        const input = q('.ah-input');
        if (input && document.activeElement === input) input.blur();
        syncTray();
    }

    function needsCardFrame(host) {
        const first = host && host.firstElementChild;
        if (!first) return false;
        if (first.id === 'action-sheet-content') return true;
        return !first.matches('.ah-built-card, .ah-summary-meal, .pwa-hero, .ah-fallback-card, .ah-built-proposal-slot, .bg-gray-900, [data-study-eve]');
    }

    function expandButtonFor(host) {
        if (!host) return null;
        const frame = host.closest('.ah-card-frame');
        return frame ? frame.querySelector('.ah-card-expand') : null;
    }

    function cardExpandTitle(host) {
        return activeCardTitle()
            || host?.querySelector('h1, h2, h3, .font-bold')?.textContent?.trim()
            || 'this card';
    }

    function greetingCardWhyReason(host) {
        if (!root || !host || mode !== 'greeting' || host !== q('.ah-greeting-card-host')) return '';
        return activeCard && activeCard.whyReason ? String(activeCard.whyReason).trim() : '';
    }

    function isSummaryHost(host) {
        return !!(activeIsSummary && activeMountMeta && activeMountMeta.host === host);
    }

    function isSummaryExpandable(host) {
        if (!isSummaryHost(host)) return false;
        return !host.querySelector('[data-no-show-all="1"]');
    }

    function syncCardExpandButton(host) {
        const btn = expandButtonFor(host);
        if (!btn) return;
        const sheetOpenHere = !!(sheetState && sheetState.sourceHost === host);
        const hasContent = !!(host && !host.hidden && host.hasChildNodes());
        if (sheetOpenHere || !hasContent) {
            btn.hidden = true;
            btn.classList.remove('is-show-all');
            return;
        }
        const whyReason = greetingCardWhyReason(host);
        if (isSummaryExpandable(host)) {
            const title = cardExpandTitle(host);
            btn.hidden = false;
            btn.classList.add('is-show-all');
            btn.textContent = 'Show all ›';
            btn.setAttribute('aria-label', `Show all of ${title}`);
        } else if (whyReason) {
            const title = cardExpandTitle(host);
            btn.hidden = false;
            btn.classList.remove('is-show-all');
            btn.textContent = 'Why this card ›';
            btn.setAttribute('aria-label', `Why this card — ${title}`);
        } else {
            btn.hidden = true;
            btn.classList.remove('is-show-all');
        }
    }

    function syncCardFrame(host) {
        if (!host) return false;
        if (sheetState && sheetState.sourceHost === host) {
            syncCardExpandButton(host);
            return false;
        }
        if (host.hidden || !host.hasChildNodes()) {
            host.classList.remove('ah-host-framed');
            syncCardExpandButton(host);
            return false;
        }
        host.classList.toggle('ah-host-framed', needsCardFrame(host));
        syncCardExpandButton(host);
        return isSummaryExpandable(host);
    }

    function syncAllCardFrames() {
        if (!root) return;
        syncAskPad();
        syncCardFrame(q('.ah-greeting-card-host'));
        syncCardFrame(q('.ah-card-host'));
    }

    let frameRaf = null;
    function scheduleCardFrame() {
        syncAllCardFrames();
        if (frameRaf !== null || typeof requestAnimationFrame !== 'function') return;
        frameRaf = requestAnimationFrame(() => {
            frameRaf = null;
            syncAllCardFrames();
        });
    }

    function normHeadingText(s) {
        return String(s || '').replace(/\s+/g, ' ').trim().toLowerCase();
    }

    function headerBeginsWithTitle(headerText, sheetTitle) {
        const t = normHeadingText(headerText);
        const w = normHeadingText(sheetTitle);
        if (!t || !w) return false;
        if (t === w) return true;
        if (!t.startsWith(w)) return false;
        return !/[a-z0-9]/i.test(t.charAt(w.length));
    }

    function cardStartsWithSheetTitle(sheetBody, sheetTitle) {
        if (!sheetBody || !sheetTitle) return false;
        const candidates = sheetBody.querySelectorAll('h1, h2, h3, h4, .ah-bc-title, .ah-fallback-title');
        for (const h of candidates) {
            if (h.id === 'sheet-title' || h.hidden || h.closest('[hidden]')) continue;
            if (typeof window.getComputedStyle === 'function' && window.getComputedStyle(h).display === 'none') continue;
            if (h.closest('.pwa-agenda-row, .pwa-need, .pwa-chore-row, .pwa-program-row, [data-kind]')) return false;
            return headerBeginsWithTitle(h.textContent, sheetTitle);
        }
        return false;
    }

    function syncSheetWhy(sourceHost) {
        const whyEl = q('.ah-sheet-why');
        if (!whyEl) return;
        const isGreeting = !!(sourceHost && sourceHost === q('.ah-greeting-card-host'));
        const reason = isGreeting && activeCard && activeCard.whyReason ? String(activeCard.whyReason).trim() : '';
        whyEl.textContent = reason ? `Why this card: ${reason}` : '';
        whyEl.hidden = !reason;
    }

    function openCardSheet(sourceHost, openerEl = null) {
        if (!root || !sourceHost || sheetState) return false;
        const nodes = Array.from(sourceHost.childNodes);
        if (!nodes.length) return false;
        const overlay = q('.ah-sheet-overlay');
        const sheet = q('.ah-sheet');
        const sheetBody = q('.ah-sheet-body');
        const titleEl = q('.ah-sheet-title');
        if (!overlay || !sheetBody) return false;
        const fallbackTitle = sourceHost.querySelector('h1, h2, h3, .font-bold')?.textContent?.trim() || 'Details';
        const sheetTitle = activeCardTitle() || fallbackTitle;
        if (titleEl) titleEl.textContent = sheetTitle;
        const opener = openerEl || document.activeElement;
        const fromSummary = isSummaryHost(sourceHost);
        let summaryMeta = null;
        let sheetRestore = null;

        if (fromSummary) {
            summaryMeta = Object.assign({}, activeMountMeta);
            const prevRestore = activeRestore;
            activeRestore = null;
            activeIsSummary = false;
            activeMountMeta = null;
            if (typeof prevRestore === 'function') {
                try { prevRestore(); } catch (e) { console.error('PwaHome summary restore failed', e); }
            }
            sourceHost.replaceChildren();
            sourceHost.classList.remove('ah-host-framed');
            sheetBody.replaceChildren();
            const onEmpty = () => {
                if (sheetState && sheetState.sourceHost === sourceHost) {
                    renderFallbackCard(sheetBody, summaryMeta.card, summaryMeta.params, summaryMeta.explicitTitle, summaryMeta.note);
                }
            };
            sheetBody.addEventListener('pwa-card-empty', onEmpty);
            let fullRestore = null;
            try {
                fullRestore = mountCatalogDetails(summaryMeta.card, sheetBody, summaryMeta.params, summaryMeta.suggestion);
            } catch (e) { console.error('PwaHome full mount failed', e); fullRestore = null; }
            if (typeof fullRestore === 'function') {
                sheetRestore = () => {
                    sheetBody.removeEventListener('pwa-card-empty', onEmpty);
                    fullRestore();
                };
            } else {
                sheetBody.removeEventListener('pwa-card-empty', onEmpty);
                renderFallbackCard(sheetBody, summaryMeta.card, summaryMeta.params, summaryMeta.explicitTitle, summaryMeta.note);
            }
        } else {
            mutate(() => {
                sheetBody.replaceChildren(...nodes);
            });
            window.PwaCardMounts?.retarget?.(sourceHost, sheetBody);
        }

        const framed = needsCardFrame(sheetBody);
        sheetBody.classList.toggle('ah-sheet-framed', framed);
        sheetBody.classList.toggle('ah-sheet-chat', !activeCard);
        const st = { sourceHost, pushedHistory: false, opener, summaryMeta, sheetRestore };
        sheetState = st;
        syncCardExpandButton(sourceHost);
        syncSheetWhy(sourceHost);
        overlay.hidden = false;
        root.classList.add('has-sheet');
        syncCharacterCoverage();
        const hideTitle = cardStartsWithSheetTitle(sheetBody, sheetTitle);
        if (titleEl) titleEl.classList.toggle('ah-sr-only', hideTitle);
        if (sheet) sheet.classList.toggle('has-sr-title', hideTitle);
        sheetBody.scrollTop = 0;
        try {
            if (!history.state || !history.state.pwaHomeSheet) {
                history.pushState(Object.assign({}, history.state || {}, { pwaHome: true, pwaHomeSheet: true }), '');
                st.pushedHistory = true;
            }
        } catch (_) { /* ignore */ }
        if (titleEl && typeof titleEl.focus === 'function') {
            try { titleEl.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
        }
        return true;
    }

    function closeCardSheet({ fromPop = false, skipHistory = false, restoreFocus = true, remountSummary = true } = {}) {
        if (!sheetState || !root) return;
        const st = sheetState;
        sheetState = null;
        const overlay = q('.ah-sheet-overlay');
        const sheet = q('.ah-sheet');
        const sheetBody = q('.ah-sheet-body');
        const titleEl = q('.ah-sheet-title');
        const whyEl = q('.ah-sheet-why');
        if (st.summaryMeta) {
            if (typeof st.sheetRestore === 'function') {
                try { st.sheetRestore(); } catch (e) { console.error('PwaHome full restore failed', e); }
            }
            if (sheetBody) sheetBody.replaceChildren();
            if (remountSummary && st.sourceHost && opened) {
                attachCatalogInto(st.sourceHost, st.summaryMeta.card, st.summaryMeta.params,
                    st.summaryMeta.explicitTitle, st.summaryMeta.note, { suggestion: st.summaryMeta.suggestion });
            }
        } else {
            window.PwaCardMounts?.retarget?.(sheetBody, st.sourceHost);
            if (sheetBody && sheetBody.hasChildNodes() && st.sourceHost) {
                mutate(() => {
                    st.sourceHost.append(...Array.from(sheetBody.childNodes));
                });
            }
        }
        if (sheetBody) {
            sheetBody.scrollTop = 0;
            sheetBody.classList.remove('ah-sheet-framed', 'ah-sheet-chat');
        }
        if (titleEl) titleEl.classList.remove('ah-sr-only');
        if (sheet) sheet.classList.remove('has-sr-title');
        if (whyEl) {
            whyEl.textContent = '';
            whyEl.hidden = true;
        }
        if (overlay) overlay.hidden = true;
        root.classList.remove('has-sheet');
        syncCharacterCoverage();
        scheduleCardFrame();
        if (restoreFocus && st.opener && st.opener !== document.body && st.opener.isConnected
            && !st.opener.hidden && !st.opener.closest('[hidden]') && typeof st.opener.focus === 'function') {
            try { st.opener.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
        }
        if (st.pushedHistory && !fromPop && !skipHistory) {
            pendingSheetBack++;
            try { history.back(); } catch (_) { pendingSheetBack = Math.max(0, pendingSheetBack - 1); }
        }
        // Closing a sheet can be part of starting an ask or another card.
        // Let that action set its mode before deciding the home is at rest.
        queueMicrotask(flushGreetingRedraw);
    }

    function syncOfferSuggestionLayout() {
        if (!root) return;
        if (mode === 'answer') {
            const slot = q('.ah-beat-offer');
            const seeLink = q('.ah-see-card-link');
            const host = q('.ah-card-host');
            const hasPendingOffer = !!(slot && !slot.hidden && slot.querySelector('.ah-offer-btn'));
            const hasCard = !!(activeCard && (host.hasChildNodes() || (sheetState && sheetState.sourceHost === host)));
            if (hasPendingOffer && hasCard) {
                host.hidden = true;
                if (seeLink) {
                    seeLink.textContent = 'see ' + seeCardTitle() + ' ›';
                    seeLink.hidden = false;
                }
            } else {
                if (seeLink) seeLink.hidden = true;
                if (hasCard) {
                    host.hidden = false;
                    scheduleCardFrame();
                }
            }
        }
        if (mode === 'greeting') {
            const slot = q('.ah-greeting-offer');
            const seeLink = q('.ah-greeting-see-link');
            const carousel = q('.ah-carousel');
            const host = q('.ah-greeting-card-host');
            const hasPendingOffer = !!(slot && !slot.hidden && slot.querySelector('.ah-offer-btn'));
            const hasCard = !!(activeCard && (host.hasChildNodes() || (sheetState && sheetState.sourceHost === host)));
            if (hasPendingOffer && hasCard) {
                carousel.hidden = true;
                if (seeLink) {
                    seeLink.textContent = 'see ' + seeCardTitle() + ' ›';
                    seeLink.hidden = false;
                }
            } else {
                if (seeLink) seeLink.hidden = true;
                if (hasCard && !greetingBare) {
                    carousel.hidden = false;
                    scheduleCardFrame();
                }
            }
        }
    }

    function currentAskContext() {
        if (!activeCard || contextCleared) return null;
        if (activeCard.card === 'built_card' && activeCard.builtCard) {
            return { kind: 'built_card', card: activeCard.builtCard };
        }
        if (activeCard.card && activeCard.card !== 'built_card' && activeCard.card !== 'suggestion') {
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
        const show = mode !== 'listening' && !contextCleared && !!activeCard && activeCard.card !== 'suggestion';
        const bar = q('.ah-about');
        if (bar) bar.hidden = true;
        const aboutText = q('.ah-about-text');
        if (aboutText) aboutText.textContent = show ? 'About: ' + activeCardTitle() : '';
        const clearBtn = q('.ah-about-clear');
        if (clearBtn) clearBtn.hidden = !show;
        const input = q('.ah-input');
        if (input) {
            input.placeholder = show ? ('Ask about ' + aboutPlaceholderTitle() + '…') : 'Ask Argyle…';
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
        syncOfferSuggestionLayout();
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
            if (!data?.retryable) applyOfferOutcome(msgId, data, resolvedOffer);
            const fromThisTap = offerTapContexts.get(String(msgId)) === reactionContext();
            offerTapContexts.delete(String(msgId));
            if (fromThisTap && opened && mode === 'answer' && activeCard && String(activeCard.messageId) === String(msgId)) {
                const status = (resolvedOffer && resolvedOffer.outcome && resolvedOffer.outcome.status)
                    || (data && data.status);
                if (status && status !== 'pending') react(status === 'error' || data?.clientError ? 'couldnt' : 'done', null, true);
            }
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
        if (!offer || offer.outcome || !opts || !opts.messageId) return;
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
        const dressBtn = q('.ah-dress-btn');
        if (dressBtn) {
            const allowed = window.ArgyleCharacter?.canEditLook?.() !== false && !!currentId();
            dressBtn.hidden = !allowed;
        }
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
            bindLongPress(btn, k.id, () => {
                cancelTalkIfListening();
                closeTray();
                void openKeptCard(k.id);
            });
            bar.append(btn);
        }
    }

    async function loadKeptCards(homeOpen = false) {
        if (!isAdultAllowed()) return [];
        const gen = epoch, owner = currentId();
        const openSeq = homeOpen ? ++suggestionOpenSeq : 0;
        try {
            const res = await fetch(base() + (homeOpen ? 'api/me/argyle_home/open' : 'api/me/kept_cards'),
                homeOpen ? {method:'POST'} : undefined);
            if (!res.ok) return keptCards;
            const data = await res.json();
            if (!live(gen) || owner !== currentId()) return keptCards;
            keptCards = Array.isArray(data && data.cards) ? data.cards : [];
            if (homeOpen) {
                const incoming = Array.isArray(data?.ready_boards) ? data.ready_boards : [];
                if (incoming.some(board => !readyBoards.some(ready => ready.board_id === board.board_id))) {
                    pendingGreetingLead = true;
                    pendingGreetingPreserve = false;
                }
                // The server announces each finish once. Keep unseen finishes,
                // with this (newest-first) batch ahead of earlier batches.
                const seen = new Set();
                readyBoards = [...incoming, ...readyBoards].filter(board => {
                    if (seen.has(board.board_id)) return false;
                    seen.add(board.board_id);
                    return true;
                });
                let needRedraw = incoming.length > 0;
                const incomingSuggestion = data && data.suggestion && typeof data.suggestion === 'object' && data.suggestion.id
                    ? data.suggestion : null;
                if (openSeq > lastSuggestionOpen && (incomingSuggestion || !suggestionBusy())) {
                    lastSuggestionOpen = openSeq;
                    const prev = homeSuggestion;
                    const prevId = prev ? prev.id : null;
                    const nextId = incomingSuggestion ? incomingSuggestion.id : null;
                    const isSame = !!prevId && prevId === nextId;
                    const wasDismissed = !!(nextId && dismissedSuggestionIds.has(nextId));
                    const isNewLead = !!(incomingSuggestion && incomingSuggestion.lead && !wasDismissed
                        && (!isSame || !prev.lead));
                    const changed = prevId !== nextId
                        || Boolean(prev && prev.lead) !== Boolean(incomingSuggestion && incomingSuggestion.lead)
                        || JSON.stringify(prev) !== JSON.stringify(incomingSuggestion);
                    homeSuggestion = incomingSuggestion;
                    if (isNewLead) {
                        pendingGreetingLead = true;
                        pendingGreetingPreserve = false;
                        needRedraw = true;
                    } else if (changed) {
                        if (!pendingGreetingLead) pendingGreetingPreserve = true;
                        needRedraw = true;
                    }
                }
                if (needRedraw) {
                    pendingGreetingRedraw = true;
                    flushGreetingRedraw();
                }
            }
            renderChips();
            renderRecentStrips();
        } catch (_) { /* offline keeps existing list */ }
        return keptCards;
    }

    function suggestionActed(suggestion) {
        const gen = epoch;
        return () => {
            if (!live(gen)) return;
            // Keep the mounted result, but retire it from the next candidate list.
            // An open already in flight could still carry the previous suggestion.
            lastSuggestionOpen = suggestionOpenSeq;
            if (homeSuggestion?.id === suggestion.id) homeSuggestion = null;
        };
    }

    function recheckWaiting({ force = false } = {}) {
        if (!opened || !isAdultAllowed()) return Promise.resolve();
        if (waitingRecheck) {
            if (force) waitingRecheckAgain = true;
            return waitingRecheck;
        }
        if (!force && Date.now() - lastWaitingRecheck < 10000) return Promise.resolve();
        const gen = epoch;
        waitingRecheck = (async () => {
            do {
                waitingRecheckAgain = false;
                lastWaitingRecheck = Date.now();
                await Promise.allSettled([
                    loadKeptCards(true),
                    loadHouseAsks(),
                    Promise.resolve().then(() => {
                        if (typeof pwaRefreshMissionNeeds === 'function') return pwaRefreshMissionNeeds();
                    }),
                ]);
            } while (waitingRecheckAgain && live(gen) && isAdultAllowed());
        })().finally(() => { waitingRecheck = null; });
        return waitingRecheck;
    }

    function suggestionBusy() {
        if (!root || !activeCard?.suggestion) return false;
        const greetingHost = q('.ah-greeting-card-host');
        const liveHost = (sheetState && sheetState.sourceHost === greetingHost) ? q('.ah-sheet-body') : greetingHost;
        return !!(liveHost && liveHost.querySelector('[data-fun-plan], [data-fun-busy="1"]'));
    }

    function atRest() {
        return opened && mode === 'greeting' && !sheetState && !inputFocused
            && !(inlineListening || voiceLive || talkPending)
            && !suggestionBusy();
    }

    function flushGreetingRedraw() {
        if (!pendingGreetingRedraw || !atRest()) return false;
        const preserve = pendingGreetingPreserve && !pendingGreetingLead;
        if (pendingGreetingLead) {
            greetingBare = false;
            greetingIdx = 0;
        }
        pendingGreetingRedraw = false;
        pendingGreetingLead = false;
        pendingGreetingPreserve = false;
        renderGreeting({ preserveCard: preserve });
        return true;
    }

    function redrawActiveBuiltCard() {
        if (!root || !activeCard || activeCard.card !== 'built_card' || !activeCard.builtCard) return;
        if (typeof pwaBuiltCardEl !== 'function') return;
        const host = sheetState ? q('.ah-sheet-body')
            : mode === 'greeting' ? q('.ah-greeting-card-host')
            : mode === 'answer' ? q('.ah-card-host')
            : null;
        if (!host) return;
        host.replaceChildren(pwaBuiltCardEl(activeCard.builtCard, builtCardOpts(activeCard.builtCard, activeCard.keptId, activeCard)));
        scheduleCardFrame();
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

    function cancelTalkIfListening() {
        if (mode === 'listening' || inlineListening || voiceLive || talkPending) {
            cancelTalk({ quiet: true });
        }
    }

    function openRecentEntry(entry) {
        if (!entry) return;
        cancelTalkIfListening();
        closeTray();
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
            suggestion: entry.suggestion,
        });
    }

    function renderRecentStrips() {
        if (!root) return;
        const trayStrip = q('.ah-tray-tiles');
        if (!trayStrip) return;
        trayStrip.replaceChildren();

        const seenKept = new Set();
        const seenKeys = new Set();

        // 1. Kept tiles first with their star / ah-kept-tile
        for (const k of keptCards) {
            seenKept.add(k.id);
            seenKeys.add(`built_card|kept=${k.id}`);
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
            bindLongPress(tile, k.id, () => {
                cancelTalkIfListening();
                closeTray();
                void openKeptCard(k.id);
            });
            trayStrip.append(tile);
        }

        // 2. Last dismissed card first among non-kept tiles, then remaining recent
        const ordered = [];
        if (lastDismissed) ordered.push(lastDismissed);
        for (const entry of recent) ordered.push(entry);

        for (const entry of ordered) {
            if (!entry || entry.card === 'suggestion') continue;
            if (entry.keptId && seenKept.has(entry.keptId)) continue;
            const key = entry.key || candidateKey(entry);
            if (seenKeys.has(key)) continue;
            seenKeys.add(key);

            const meta = cardMeta(entry.card);
            const tile = document.createElement('button');
            tile.type = 'button';
            tile.className = 'ah-recent-tile';
            tile.setAttribute('role', 'listitem');
            tile.dataset.card = entry.card;
            if (entry.keptId) tile.dataset.keptId = entry.keptId;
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
            const onTap = () => openRecentEntry(entry);
            if (entry.keptId && keptCards.some(k => k.id === entry.keptId)) {
                bindLongPress(tile, entry.keptId, onTap);
            } else {
                tile.addEventListener('click', onTap);
            }
            trayStrip.append(tile);
        }

        syncTray();
    }

    function syncOrbs(level) {
        const state = reaction ? reaction.state : restingState();
        if (!root || !window.ArgyleOrb || typeof window.ArgyleOrb.setState !== 'function') return;
        const orbs = [q('.ah-orb-hero'), q('.ah-orb-compact'), q('.ah-orb-listening')];
        for (const orb of orbs) {
            if (orb) window.ArgyleOrb.setState(orb, state, level);
        }
    }

    function syncInlineListen(text = null) {
        if (!root) return;
        const strip = q('.ah-inline-listen');
        if (!strip) return;
        const show = inlineListening && mode === 'answer';
        strip.hidden = !show;
        if (show) root.dataset.inlineListen = '1';
        else delete root.dataset.inlineListen;
        if (show) {
            const statusEl = q('.ah-inline-listen-status');
            const sendBtn = q('.ah-inline-listen-send');
            if (statusEl && text !== null) statusEl.textContent = text;
            if (sendBtn) sendBtn.disabled = voiceState !== 'listening';
        }
        scheduleScrollFades();
        scheduleCardFrame();
    }

    function setMode(next) {
        if (!root) return;
        const normalized = next === 'recent' ? 'greeting' : next;
        if (mode !== normalized) cancelReaction();
        if (normalized !== 'answer') answerWaiting = null;
        mode = normalized;
        root.dataset.mode = normalized;
        if (normalized !== 'answer') {
            inlineListening = false;
            inlineHeardTranscript = false;
        }
        q('.ah-listen-glow').hidden = normalized !== 'listening';
        const compactWrap = q('.ah-orb-compact-wrap');
        if (compactWrap) compactWrap.hidden = normalized !== 'answer';
        q('.ah-view-greeting').hidden = normalized !== 'greeting';
        q('.ah-view-answer').hidden = normalized !== 'answer';
        const recentView = q('.ah-view-recent');
        if (recentView) recentView.hidden = true;
        q('.ah-view-listening').hidden = normalized !== 'listening';
        q('.ah-listen-actions').hidden = normalized !== 'listening';
        q('.ah-dock').hidden = normalized === 'listening';
        const activeOrb = normalized === 'listening' ? q('.ah-orb-listening')
            : (normalized === 'answer' ? q('.ah-orb-compact') : q('.ah-orb-hero'));
        window.ArgyleCharacter?.setActiveSlot?.(activeOrb);
        syncOrbs();
        syncInlineListen();
        syncAboutLine();
        renderRecentStrips();
        syncOfferSuggestionLayout();
        scheduleCardFrame();
    }

    function greetingWhyReason(candidate) {
        if (!candidate) return 'your day';
        if (candidate.suggestion && SUGGESTION_WHY[candidate.suggestion.kind]) {
            return SUGGESTION_WHY[candidate.suggestion.kind];
        }
        if (candidate.card === 'built_card') return String(candidate.why || 'Argyle noticed something');
        const why = String(candidate.why || '');
        if (why.startsWith("You're on the road to ")) return 'drive underway';
        const soonMatch = /^Leave in (.+?) for /.exec(why);
        if (soonMatch) return `drive in ${soonMatch[1]}`;
        if (candidate.card === 'needs_you') return 'waiting on your yes';
        if (candidate.card === 'house_ask') return 'the house needs an answer';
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
            messageId: newest.message_id || newest.id || '',
        };
    }

    function renderBareGreeting() {
        unmountCard();
        activeCard = null;
        contextCleared = false;
        delete root.dataset.activeCard;
        q('.ah-carousel').hidden = true;
        q('.ah-carousel').classList.remove('has-peek');
        q('.ah-carousel-peek').hidden = true;
        q('.ah-why-row').hidden = true;
        q('.ah-dots').hidden = true;
        const gOffer = q('.ah-greeting-offer');
        if (gOffer) { gOffer.replaceChildren(); gOffer.hidden = true; }
        const gSee = q('.ah-greeting-see-link');
        if (gSee) gSee.hidden = true;
        q('.ah-greeting-line').textContent = 'Ask anything.';
        syncAboutLine();
        scheduleScrollFades();
        window.ArgyleCharacter?.onGreetingReady?.();
    }

    function renderGreeting({ preserveCard = false, preferredKey = null } = {}) {
        if (!root) return;
        if (greetingBare) {
            renderBareGreeting();
            return;
        }
        const { rows, needs, clockOpts } = collectBriefInputs();
        const now = new Date();
        let allCandidates = typeof pwaGreetingCandidates === 'function'
            ? pwaGreetingCandidates({ rows, needs, houseAsks, readyBoards, suggestion: homeSuggestion }, now)
            : [{ card: 'day', params: { date: 'today' }, why: 'Your day' }];
        if (!allCandidates.length) {
            allCandidates = [{ card: 'day', params: { date: 'today' }, why: 'Your day' }];
        }
        const insightRunner = newestInsightCandidate();
        if (insightRunner) allCandidates.push(insightRunner);

        greetingCandidates = allCandidates.filter(c => !dismissedGreetingKeys.has(candidateKey(c)) && (c.card !== 'house_ask' || !pwaHouseQuestionsDismissed(c.params, dismissedHouseQuestions)));
        if (!greetingCandidates.length) {
            greetingBare = true;
            renderBareGreeting();
            return;
        }
        const prevKey = activeCard ? candidateKey(activeCard) : null;
        const wantedKey = preferredKey || (preserveCard ? prevKey : null);
        if (wantedKey) {
            const keptIdx = greetingCandidates.findIndex(c => candidateKey(c) === wantedKey);
            if (keptIdx >= 0) greetingIdx = keptIdx;
        }
        if (greetingIdx >= greetingCandidates.length) greetingIdx = 0;
        const active = greetingCandidates[greetingIdx];
        const nextIdx = greetingCandidates.length > 1 ? (greetingIdx + 1) % greetingCandidates.length : -1;
        const runner = nextIdx >= 0 ? greetingCandidates[nextIdx] : null;

        const waitingLead = (active.card === 'needs_you' && needs.some(n => n.kind === 'mission_ask'))
            || (active.card === 'projects' && readyBoards.some(b => b.board_id === active.params?.board_id))
            || active.card === 'house_ask' || !!active.suggestion;
        const summary = !waitingLead && greetingIdx === 0 && dismissedGreetingKeys.size === 0 && dismissedHouseQuestions.size === 0 ? briefLine(rows, needs, clockOpts) : '';
        const me = currentMember();
        const greet = typeof pwaGreeting === 'function'
            ? pwaGreeting(now.getHours(), me && me.name)
            : { word: 'Hello', first: (me && me.name ? me.name.split(/\s+/)[0] : 'there') };
        const whyReason = greetingWhyReason(active);
        // The card itself carries the question; the line must not say it twice.
        q('.ah-greeting-line').textContent = summary || (active.card === 'house_ask' && active.params?.id ? 'I noticed something.' : active.why) || `${greet.word}, ${greet.first}.`;
        q('.ah-why-text').textContent = `Why: ${whyReason}`;

        // Keep why row, dots, and carousel peek hidden by default (calm screen).
        const hint = q('.ah-runner-hint');
        const peek = q('.ah-carousel-peek');
        const carousel = q('.ah-carousel');
        carousel.hidden = false;
        carousel.classList.remove('has-peek');
        peek.hidden = true;
        q('.ah-why-row').hidden = true;
        if (runner) {
            const isBuiltRunner = runner.card === 'built_card';
            const rMeta = isBuiltRunner
                ? { title: (runner.builtCard && runner.builtCard.header && runner.builtCard.header.title) || 'Insight', icon: '✨' }
                : runner.card === 'suggestion'
                    ? { title: runner.suggestion?.title || (runner.suggestion?.kind === 'followup' ? 'After your plan' : 'From Argyle'), icon: '✨' }
                    : cardMeta(runner.card);
            hint.hidden = false;
            hint.textContent = `${rMeta.title} ›`;
        } else {
            hint.hidden = true;
        }

        const dots = q('.ah-dots');
        dots.replaceChildren();
        greetingCandidates.forEach((_, idx) => {
            const dot = document.createElement('i');
            if (idx === greetingIdx) dot.className = 'on';
            dots.append(dot);
        });
        dots.hidden = true;

        const greetingHost = q('.ah-greeting-card-host');
        const nextKey = candidateKey(active);
        const sheetOpenForGreeting = !!(sheetState && sheetState.sourceHost === greetingHost);
        const liveHost = sheetOpenForGreeting ? q('.ah-sheet-body') : greetingHost;
        const hostHasLiveMount = !!(liveHost && (liveHost.hasChildNodes() || window.PwaCardMounts?.owns?.(liveHost)));
        const sameMounted = !!((activeRestore || (sheetOpenForGreeting && sheetState.sheetRestore))
            && activeCard && prevKey === nextKey && hostHasLiveMount);
        if (active.card === 'built_card' && active.builtCard) {
            if (!sameMounted) {
                unmountCard();
                const title = (active.builtCard.header && active.builtCard.header.title) || 'Insight';
                const entry = {
                    key: nextKey,
                    card: 'built_card',
                    params: active.params || {},
                    title,
                    tileTitle: title,
                    why: active.why,
                    whyReason,
                    builtCard: active.builtCard,
                    keptId: null,
                    offer: active.builtCard.offer || null,
                };
                activeCard = entry;
                if (typeof pwaBuiltCardEl === 'function') {
                    greetingHost.replaceChildren(pwaBuiltCardEl(active.builtCard, builtCardOpts(active.builtCard, null, entry)));
                }
                activeRestore = () => { greetingHost.replaceChildren(); };
            } else {
                activeCard.why = active.why;
                activeCard.whyReason = whyReason;
                if (active.builtCard !== activeCard.builtCard) {
                    activeCard.builtCard = active.builtCard;
                    redrawActiveBuiltCard();
                }
            }
        } else if (active.card === 'suggestion' && active.suggestion) {
            const title = active.suggestion.title
                || (active.suggestion.kind === 'followup' ? 'After your plan' : 'From Argyle');
            if (!sameMounted) {
                unmountCard();
                let cleanup = null;
                if (window.PwaFun && typeof window.PwaFun.note === 'function') {
                    try {
                        cleanup = window.PwaFun.note(greetingHost, active.suggestion, {
                            onAnswered: suggestionActed(active.suggestion),
                            openChannel: (chId, chObj, msgId) => {
                                openFullApp('messages');
                                if (typeof window.openChannel === 'function') {
                                    return window.openChannel(chId, chObj || null, msgId || null);
                                }
                            },
                        });
                    } catch (e) { console.error('PwaHome suggestion note failed', e); cleanup = null; }
                }
                if (typeof cleanup === 'function') {
                    activeRestore = cleanup;
                }
            }
            activeCard = {
                key: nextKey,
                card: 'suggestion',
                params: active.params || {},
                title,
                tileTitle: title,
                why: active.why,
                whyReason,
                suggestion: active.suggestion,
                offer: null,
            };
        } else {
            if (!sameMounted) {
                mountCatalogCard(greetingHost, active.card, active.params, cardLabel(active.card, active.params),
                    active.why, active.suggestion);
            }
            activeCard = {
                key: nextKey,
                card: active.card,
                params: active.params || {},
                title: cardLabel(active.card, active.params),
                tileTitle: cardTileTitle(active.card, active.params),
                why: active.why,
                whyReason,
                suggestion: active.suggestion || null,
                offer: active.offer || null,
            };
        }
        if (sheetState && sheetState.sourceHost === greetingHost) syncSheetWhy(greetingHost);
        if (prevKey !== nextKey) contextCleared = false;
        root.dataset.activeCard = active.card;

        const gOffer = q('.ah-greeting-offer');
        const gOfferObj = active.offer || (active.builtCard && active.builtCard.offer) || null;
        if (gOffer) {
            if (gOfferObj && typeof pwaCardOfferRenderInto === 'function') {
                pwaCardOfferRenderInto(gOffer, gOfferObj, active.messageId || '', {});
            } else {
                gOffer.replaceChildren();
                gOffer.hidden = true;
            }
        }
        syncOfferSuggestionLayout();
        syncAboutLine();
        scheduleCardFrame();
        window.ArgyleCharacter?.onGreetingReady?.();
    }

    function pushRecent(entry) {
        if (!entry || entry.card === 'suggestion') return;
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
        awaitingReply = false;
        cancelReaction();
        answerWaiting = null;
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
        if (!repaintingReply) cancelReaction();
        answerWaiting = null;
        unmountCard();
        activeCard = null;
        if (root) delete root.dataset.activeCard;
        setAskedPrompt('');
        q('.ah-beat').hidden = true;
        q('.ah-beat-label').textContent = '';
        q('.ah-beat-text').textContent = '';
        const seeLink = q('.ah-see-card-link');
        if (seeLink) seeLink.hidden = true;
        renderBeatOffer(null, null);
        q('.ah-card-dismiss').hidden = true;
        q('.ah-card-host').hidden = true;
        q('.ah-bubble').hidden = true;
        q('.ah-bubble-kicker').textContent = '';
        q('.ah-bubble-body').textContent = '';
        q('.ah-device-action').innerHTML = '';
        q('.ah-bubble-link').hidden = true;
        syncAboutLine();
        syncSpeechStatus();
    }

    function selectCatalogCard(opts) {
        retireDmTurn();
        turn++;
        voiceSession++;
        inlineListening = false;
        inlineHeardTranscript = false;
        syncInlineListen();
        clearSpeechStatus();
        if (voiceLive && window.ChauffeurPhoneVoice) window.ChauffeurPhoneVoice.stop(false);
        voiceLive = false;
        talkPending = false;
        showCatalogAnswer(opts);
    }

    function showCatalogAnswer({
        card, params, title, prompt, beatLabel = '', beatText,
        offer = null, messageId = null, preserveContextCleared = false, suggestion = null,
    }) {
        clearAnswerArea();
        setMode('answer');
        setAskedPrompt(prompt || '');
        q('.ah-beat').hidden = false;
        q('.ah-beat-label').textContent = beatLabel || cardLabel(card, params);
        q('.ah-beat-text').textContent = beatText || instantBeatText(card, params);
        q('.ah-card-dismiss').hidden = false;
        const host = q('.ah-card-host');
        host.hidden = false;
        mountCatalogCard(host, card, params, title || cardLabel(card, params), undefined, suggestion);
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
            ...(suggestion && { suggestion }),
        };
        if (!preserveContextCleared) {
            contextCleared = false;
            const scroller = q('.ah-view-answer');
            if (scroller) scroller.scrollTop = 0;
        }
        root.dataset.activeCard = card;
        pushRecent(activeCard);
        renderBeatOffer(offer, messageId);
        syncAboutLine();
        renderRecentStrips();
        scheduleCardFrame();
    }

    function showBuiltCardAnswer({
        card, keptId = null, prompt = '', beatLabel = '', beatText = '',
        messageId = null, preserveContextCleared = false,
    }) {
        clearAnswerArea();
        setMode('answer');
        const header = (card && card.header) || {};
        const title = header.title || 'Card';
        setAskedPrompt(prompt || '');
        q('.ah-beat').hidden = false;
        q('.ah-beat-label').textContent = beatLabel || header.label || 'Argyle';
        q('.ah-beat-text').textContent = beatText || header.line || '';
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
        renderBeatOffer(card && card.offer, messageId);
        syncAboutLine();
        renderRecentStrips();
        scheduleCardFrame();
    }

    function selectBuiltCard(card, opts = {}) {
        retireDmTurn();
        turn++;
        voiceSession++;
        inlineListening = false;
        inlineHeardTranscript = false;
        syncInlineListen();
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
            const host = sheetState && sheetState.sourceHost === q('.ah-card-host') ? q('.ah-sheet-body') : q('.ah-card-host');
            if (host && typeof pwaBuiltCardEl === 'function') {
                host.replaceChildren(pwaBuiltCardEl(data.card, builtCardOpts(data.card, entry.id, activeCard)));
            }
            renderChips();
            renderRecentStrips();
            scheduleCardFrame();
        } catch (_) { /* offline keeps the stored card */ }
    }

    function showChatCardAnswer({ prompt, body, card, standaloneProposal = false }) {
        clearAnswerArea();
        setMode('answer');
        setAskedPrompt(prompt || '');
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
        if (card && (card.proposal_id || card.ask_id) && (card.actions || []).length) {
            answerWaiting = {kind: card.proposal_id ? 'proposal' : 'ask', id: card.proposal_id || card.ask_id};
        }
        syncOrbs();
        delete root.dataset.activeCard;
        renderRecentStrips();
        scheduleCardFrame();
    }

    function showBubbleAnswer({ prompt, kicker, body, showOpenLink = true, openHandler = null }) {
        clearAnswerArea();
        setMode('answer');
        setAskedPrompt(prompt || '');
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
        syncOrbs();
        renderRecentStrips();
    }

    function dismissCurrentCard() {
        if (!root) return;
        cancelTalkIfListening();
        const wasGreeting = mode === 'greeting';
        const dismissed = activeCard;
        if (dismissed) {
            if (!dismissed.key) dismissed.key = candidateKey(dismissed);
            if (dismissed.suggestion && dismissed.suggestion.id && !dismissedSuggestionIds.has(dismissed.suggestion.id)) {
                dismissedSuggestionIds.add(dismissed.suggestion.id);
                try {
                    fetch(base() + 'api/fun/offers/' + encodeURIComponent(dismissed.suggestion.id) + '/dismiss', {
                        method: 'POST',
                    }).catch(() => {});
                } catch (_) { /* silent */ }
            }
            if (dismissed.card !== 'suggestion') {
                lastDismissed = dismissed;
                if (wasGreeting) {
                    pushRecent(dismissed);
                }
            }
            if (wasGreeting) {
                if (dismissed.card === 'house_ask') pwaHouseQuestionIds(dismissed.params).forEach(id => dismissedHouseQuestions.add(id));
                else dismissedGreetingKeys.add(candidateKey(dismissed));
            }
        }
        retireDmTurn();
        turn++;
        clearSpeechStatus();
        unmountCard();
        activeCard = null;
        contextCleared = false;
        setAskedPrompt('');
        delete root.dataset.activeCard;
        if (!wasGreeting) {
            greetingBare = true;
        }
        setMode('greeting');
        if (!flushGreetingRedraw()) renderGreeting();
        syncAboutLine();
        renderRecentStrips();
    }

    function setVoiceUi(name, label, { preserveAnswer = false, inline = false, silentInline = false } = {}) {
        if (!root) return;
        const previous = voiceState;
        const held = heldReaction;
        // Speech that starts at once would cut a reaction off unseen: play it after.
        const unseen = name === 'speaking' && reaction && performance.now() - reaction.at < 900 ? reaction : null;
        if (name !== previous) cancelReaction();
        if (unseen) heldReaction = unseen;
        voiceState = name;
        if (name === 'idle' && previous === 'speaking' && held) {
            queueMicrotask(() => {
                if (opened && epoch === held.epoch && turn === held.turn && voiceRec === held.rec
                    && replyId === held.id && mode === 'answer' && voiceState === 'idle') react(held.state, null, held.fromTap);
            });
        }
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
            if (inline && mode === 'answer') {
                inlineListening = true;
                syncInlineListen(text);
                syncOrbs();
                return;
            }
            inlineListening = false;
            inlineHeardTranscript = false;
            syncInlineListen();
            if (mode !== 'listening') preListenMode = mode;
            setMode('listening');
            q('.ah-wave').hidden = name !== 'listening';
            q('.ah-listen-status').textContent = text;
            q('.ah-listen-send').disabled = name !== 'listening';
        } else if (name === 'thinking') {
            if (mode === 'listening') {
                q('.ah-wave').hidden = true;
                q('.ah-listen-status').textContent = text;
                q('.ah-listen-send').disabled = true;
            } else if (inlineListening) {
                syncInlineListen(text);
            }
            syncOrbs();
        } else if (name === 'speaking') {
            inlineListening = false;
            inlineHeardTranscript = false;
            syncInlineListen();
            if (mode === 'listening') setMode('answer');
            syncOrbs();
        } else if (name === 'error') {
            const dropInlineQuietly = silentInline || (inlineListening && !inlineHeardTranscript);
            inlineListening = false;
            inlineHeardTranscript = false;
            syncInlineListen();
            if (dropInlineQuietly) {
                // Error during a follow-up listen before anything was heard: keep the card and drop the strip.
            } else if (preserveAnswer) {
                if (mode === 'listening') setMode('answer');
                speechNote = 'Speech is unavailable.';
                syncSpeechStatus();
            } else {
                clearSpeechStatus();
                showBubbleAnswer({ prompt: q('.ah-caption').textContent || '', kicker: 'Argyle', body: text || OFFLINE_TEXT, showOpenLink: false });
                // These are the voice service's input failures, not an Argyle
                // turn failing. In particular Done on silence can already be
                // in the recognizing/thinking state when this label arrives.
                const quietInput = previous === 'starting'
                    || /^(No usable speech|No speech result|Microphone access was denied|Microphone was still starting|Microphone unavailable)/.test(text);
                if (!quietInput) react('couldnt');
            }
            syncOrbs();
        } else if (name === 'idle' && mode === 'listening') {
            inlineListening = false;
            inlineHeardTranscript = false;
            syncInlineListen();
            if (preListenMode === 'answer' && (activeCard || !q('.ah-bubble').hidden)) {
                setMode('answer');
            } else {
                setMode('greeting');
                if (!flushGreetingRedraw()) renderGreeting();
            }
            syncOrbs();
        } else if (name === 'idle') {
            inlineListening = false;
            inlineHeardTranscript = false;
            syncInlineListen();
            syncOrbs();
        }
        flushGreetingRedraw();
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
                react('couldnt');
            }
            return null;
        }
    }

    async function sendToArgyle(text) {
        const body = String(text || '').trim();
        if (!opened || !body || activeSendTurn !== null) return;
        const context = currentAskContext();
        const gen = epoch, reqTurn = ++turn;
        voiceSession++;
        inlineListening = false;
        inlineHeardTranscript = false;
        syncInlineListen();
        if (voiceLive && window.ChauffeurPhoneVoice) window.ChauffeurPhoneVoice.stop(false);
        voiceLive = false;
        talkPending = false;
        clearSpeechStatus();
        clearAnswerArea();
        setMode('answer');
        setAskedPrompt(body);
        q('.ah-beat').hidden = false;
        q('.ah-beat-label').textContent = 'Argyle';
        q('.ah-beat-text').textContent = 'Thinking…';
        clearTimeout(timer);
        timer = null;
        activeSendTurn = reqTurn;
        dmTurn = reqTurn;
        awaitingReply = true;
        streamPending = false;
        replyId = null;
        replyCardJson = null;
        recordingReplySeen = false;
        syncOrbs();
        const ch = channelId || await ensureChannel(reqTurn);
        if (!ch || !live(gen) || reqTurn !== turn) {
            if (activeSendTurn === reqTurn) activeSendTurn = null;
            if (dmTurn === reqTurn) { awaitingReply = false; dmTurn = null; syncOrbs(); }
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
                    awaitingReply = false;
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
                awaitingReply = false;
                streamPending = false;
                if (dmTurn === reqTurn) dmTurn = null;
                showBubbleAnswer({
                    prompt: body,
                    kicker: 'Argyle',
                    body: (err && err.detail) || OFFLINE_TEXT,
                    showOpenLink: false,
                });
                react('couldnt');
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
            const actionJson = JSON.stringify(msg.device_action || null);
            const sameReply = msg.id === replyId;
            awaitingReply = false;
            if (sameReply && cardJson === replyCardJson && actionJson === replyDeviceActionJson) return;
            replyId = msg.id;
            replyCardJson = cardJson;
            replyDeviceActionJson = actionJson;
            recordingReplySeen = true;
            clearTimeout(timer);
            timer = null;
            const prompt = q('.ah-you').textContent || '';
            const routeCard = typeof pwaBuiltRouteCard === 'function' ? pwaBuiltRouteCard(msg.card, msg.device_action) : null;
            const tapReaction = reaction || heldReaction;
            const keepTapReaction = !msg.argyle_outcome && tapReaction?.fromTap
                && tapReaction.epoch === epoch && tapReaction.turn === turn && tapReaction.rec === voiceRec;
            repaintingReply = sameReply || keepTapReaction;
            if (keepTapReaction) tapReaction.id = msg.id;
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
                    card: routeCard || msg.card,
                    prompt,
                    beatText: msg.body || (msg.card.header && msg.card.header.line) || '',
                    messageId: msg.id,
                    preserveContextCleared: sameReply,
                });
            } else if (msg.card) {
                showChatCardAnswer({ prompt, body: msg.body || '', card: msg.card });
            } else {
                showBubbleAnswer({ prompt, kicker: 'Argyle', body: msg.body || '', showOpenLink: !msg.device_action });
            }
            q('.ah-device-action').innerHTML = msg.device_action && !routeCard ? pwaDeviceActionHtml(msg.device_action) : '';
            repaintingReply = false;
            if (msg.argyle_pending_question) answerWaiting = {kind: 'question', id: msg.id};
            syncOrbs();
            if (!sameReply) {
                react(msg.argyle_outcome, msg.id);
                window.ArgyleCharacter?.onChatReply?.(msg);
            }
            const refreshKey = msg.id + '|' + cardJson;
            if (!refreshedReplies.has(refreshKey)) {
                refreshedReplies.add(refreshKey);
                window.refreshTodaySurfaces?.(true);
            }
        } catch (_) {
            repaintingReply = false;
            if (live(gen) && reqTurn === turn && dmTurn === reqTurn && voiceRec === reqRec
                && !sendPending && activeSendTurn === null && !voicePending()) {
                awaitingReply = false;
                showBubbleAnswer({ prompt: q('.ah-you').textContent || '', kicker: 'Argyle', body: OFFLINE_TEXT, showOpenLink: false });
                react('couldnt');
            }
        }
    }

    async function ask(text) {
        const clean = String(text || '').trim();
        if (!opened || !clean) return;
        cancelTalkIfListening();
        if (root) q('.ah-input').value = '';
        closeTray();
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
        closeCardSheet({ restoreFocus: false });
        const context = currentAskContext();
        closeTray();
        retireDmTurn();
        voiceRec++;
        const reqSession = ++voiceSession;
        inlineListening = false;
        inlineHeardTranscript = false;
        syncInlineListen();
        clearSpeechStatus();
        talkPending = true;
        q('.ah-caption').hidden = true;
        q('.ah-caption').textContent = '';
        setVoiceUi('starting');
        const gen = epoch, reqTurn = ++turn;
        dmTurn = reqTurn;
        let answered = false;
        let recordingInline = false;
        let recordingTranscript = false;
        const currentVoice = () => live(gen) && reqTurn === turn && reqSession === voiceSession;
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
            status(label, name, meta) {
                if (!currentVoice()) return;
                const isContinuing = !!(meta?.continuing || window.ChauffeurPhoneVoice?.continuing);
                if (name === 'idle') {
                    voiceLive = false;
                    setVoiceUi('idle');
                } else if (name === 'error') {
                    voiceLive = false;
                    const silentInline = (inlineListening || (recordingInline && isContinuing))
                        && !recordingTranscript && mode === 'answer';
                    const heard = answered || recordingReplySeen;
                    // No answer in this recording: retire the DM turn so a late stream cannot bring back an older reply.
                    if (!heard && !silentInline && dmTurn === reqTurn) dmTurn = null;
                    setVoiceUi('error', label, { preserveAnswer: heard, silentInline });
                } else {
                    if (name === 'starting') {
                        const stayInline = isContinuing && mode === 'answer';
                        recordingInline = stayInline;
                        recordingTranscript = false;
                        inlineHeardTranscript = false;
                        if (!stayInline) voiceRec++;
                        answered = false;
                        recordingReplySeen = false;
                        clearSpeechStatus();
                        q('.ah-caption').hidden = true;
                        q('.ah-caption').textContent = '';
                        voiceLive = true;
                        setVoiceUi(name, label, { inline: stayInline });
                        return;
                    }
                    voiceLive = true;
                    setVoiceUi(name, label, { inline: recordingInline && !recordingTranscript });
                }
            },
            transcript(text) {
                if (!currentVoice()) return;
                const wasInline = inlineListening || recordingInline;
                recordingTranscript = true;
                if (wasInline) {
                    inlineHeardTranscript = true;
                    voiceRec++;
                    answered = false;
                    recordingReplySeen = false;
                    clearAnswerArea();
                    setMode('answer');
                    q('.ah-beat').hidden = false;
                    q('.ah-beat-label').textContent = 'Argyle';
                    q('.ah-beat-text').textContent = 'Thinking…';
                    setVoiceUi('thinking');
                }
                q('.ah-caption').textContent = text;
                q('.ah-caption').hidden = !text;
                setAskedPrompt(text);
                anchorVoice(text);
            },
            reply(text) {
                if (!currentVoice()) return;
                answered = true;
                recordingInline = false;
                inlineListening = false;
                inlineHeardTranscript = false;
                syncInlineListen();
                showBubbleAnswer({ prompt: q('.ah-caption').textContent || '', kicker: 'Argyle', body: text, showOpenLink: true });
                pull({ voiceReply: true });
            },
            level(lvl) {
                if (!currentVoice()) return;
                if (voiceState === 'listening' || voiceState === 'speaking') syncOrbs(lvl);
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

    function cancelTalk({ quiet = false } = {}) {
        if (!opened) return;
        const wasInline = inlineListening;
        const heard = inlineHeardTranscript;
        inlineListening = false;
        inlineHeardTranscript = false;
        syncInlineListen();
        talkPending = false;
        voiceLive = false;
        voiceSession++;
        if (!wasInline || heard) {
            retireDmTurn();
            turn++;
        }
        clearSpeechStatus();
        window.ChauffeurPhoneVoice?.stop?.(false);
        if (quiet) {
            voiceState = 'idle';
            if (root) root.dataset.voice = 'idle';
            syncOrbs();
            return;
        }
        setVoiceUi('idle');
    }

    function focusInput() {
        if (!opened || !root) return;
        if (mode === 'listening' || inlineListening) cancelTalk();
        q('.ah-input').focus();
    }

    function bindOrb(el) {
        if (!el) return;
        el.innerHTML = typeof ArgyleOrb !== 'undefined' ? ArgyleOrb.glyph() : '';
        window.ArgyleOrb?.attach?.(el);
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

    function swipeStart(e) {
        if (e.touches.length !== 1) return null;
        let scroller = null;
        for (let el = e.target; el; el = el.parentElement) {
            const overflowY = window.getComputedStyle(el).overflowY;
            if ((overflowY === 'auto' || overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 1) {
                scroller = el;
                break;
            }
            if (el === root) break;
        }
        return {
            x: e.touches[0].clientX, y: e.touches[0].clientY,
            scroller, top: scroller ? scroller.scrollTop : 0,
        };
    }

    function downDismissAllowed(start) {
        return !start.scroller || (start.top <= 0 && start.scroller.scrollTop <= 0);
    }

    function build() {
        if (root) return;
        root = document.createElement('section');
        root.addEventListener('click', event => {
            const button = event.target?.closest?.('.ah-offer-btn');
            const slot = button?.closest?.('[data-offer-slot]');
            if (opened && slot?.dataset.offerMsgId) offerTapContexts.set(String(slot.dataset.offerMsgId), reactionContext());
        }, true);
        root.id = 'pwa-home';
        root.className = 'ah-shell';
        root.setAttribute('aria-label', 'Argyle home');
        root.hidden = true;
        const chipsHtml = CHIPS.map(c =>
            `<button type="button" class="ah-chip" data-ask="${c.ask.replace(/"/g, '&quot;')}">${c.label}</button>`
        ).join('');
        root.innerHTML = '<div class="ah-listen-glow" hidden aria-hidden="true"></div>'
            + '<div class="ah-topbar">'
            + '<span class="ah-date" hidden></span>'
            + '<button type="button" class="ah-dress-btn" aria-label="Dress your Argyle" title="Your Argyle" hidden>'
            + '<span class="ah-dress-icon" aria-hidden="true">'
            + '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
            + '<path d="M12 3c3.5 0 6.5 2.7 6.5 6.4 0 2.9-2.2 4.6-4.2 4.6h-1.1c-.9 0-1.5.7-1.5 1.5 0 .4.1.8.4 1.1.3.3.5.7.5 1.2 0 .9-.7 1.7-1.6 1.7C6.8 19.5 3.5 16 3.5 11.4 3.5 6.8 7.3 3 12 3Z"/>'
            + '<circle cx="8" cy="10.2" r="1"/><circle cx="11" cy="7.4" r="1"/><circle cx="14.5" cy="7.8" r="1"/>'
            + '</svg></span></button>'
            + '<button type="button" class="ah-avatar-btn" aria-label="Your profile"><span class="ah-avatar"></span></button>'
            + '</div>'
            + '<main class="ah-main ah-view-greeting">'
            + '<div class="ah-orb-stage">'
            + '<button type="button" class="argyle-orb ah-orb-hero" aria-label="Hold to talk to Argyle, tap to type"></button>'
            + '<p class="ah-greeting-line"></p>'
            + '<button type="button" class="ah-greeting-see-link" hidden></button>'
            + '<div class="ah-greeting-offer ah-offer-slot" hidden></div>'
            + '</div>'
            + '<div class="ah-carousel" aria-label="Greeting card">'
            + '<div class="ah-carousel-active"><div class="ah-card-frame">'
            + '<div class="ah-greeting-card-host ah-summary-host"></div>'
            + '<button type="button" class="ah-card-expand" hidden></button>'
            + '</div></div>'
            + '<button type="button" class="ah-carousel-peek" aria-hidden="true" tabindex="-1" hidden>'
            + '<span class="ah-peek-icon" aria-hidden="true"></span>'
            + '<span class="ah-peek-copy"><span class="ah-peek-kicker"></span><span class="ah-peek-title"></span></span>'
            + '</button>'
            + '</div>'
            + '<div class="ah-why-row" hidden><p class="ah-why-text"></p><button type="button" class="ah-runner-hint" hidden></button></div>'
            + '<div class="ah-dots" aria-hidden="true" hidden></div>'
            + '</main>'
            + '<main class="ah-scroll ah-view-answer" hidden>'
            + '<div class="ah-orb-compact-wrap" hidden>'
            + '<button type="button" class="argyle-orb ah-orb-compact" aria-label="Hold to talk to Argyle, tap to type"></button>'
            + '</div>'
            + '<div class="ah-you-row" hidden><span class="ah-you"></span></div>'
            + '<section class="ah-beat" aria-label="Argyle answer" hidden>'
            + '<div class="ah-beat-head"><p class="ah-beat-label" hidden></p>'
            + '<button type="button" class="ah-card-dismiss" aria-label="Dismiss card" hidden>Dismiss</button></div>'
            + '<p class="ah-beat-text" role="status"></p>'
            + '<button type="button" class="ah-see-card-link" hidden></button>'
            + '<div class="ah-beat-offer ah-offer-slot" hidden></div>'
            + '</section>'
            + '<div class="ah-card-frame ah-answer-card-frame">'
            + '<div class="ah-card-host ah-summary-host" hidden></div>'
            + '<button type="button" class="ah-card-expand" hidden></button>'
            + '</div>'
            + '<article class="ah-bubble" aria-label="Argyle reply" hidden>'
            + '<p class="ah-bubble-kicker" hidden></p>'
            + '<p class="ah-bubble-body" role="status"></p>'
            + '<button type="button" class="ah-bubble-link" hidden><span>Open in the app</span><span aria-hidden="true">›</span></button>'
            + '</article>'
            + '<p class="ah-speech-status" role="status" hidden></p>'
            + '<div class="ah-device-action"></div>'
            + '</main>'
            + '<main class="ah-main ah-view-recent" hidden></main>'
            + '<main class="ah-listen-stage ah-view-listening" aria-live="polite" hidden>'
            + '<div class="ah-orb-rings"><div class="ah-ring ah-ring-2" aria-hidden="true"></div>'
            + '<div class="ah-ring ah-ring-1" aria-hidden="true"></div>'
            + '<button type="button" class="argyle-orb ah-orb-listening" aria-label="Listening, release to send"></button></div>'
            + '<div class="ah-wave" hidden aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div>'
            + '<p class="ah-listen-status" role="status">Starting microphone…</p>'
            + '<p class="ah-caption" hidden></p>'
            + '<p class="ah-listen-hint" hidden>Release to send · or tap below to cancel</p>'
            + '</main>'
            + '<footer class="ah-bottom">'
            + '<div class="ah-tray" hidden>'
            + `<div class="ah-chips" role="group" aria-label="Suggestions" hidden>${chipsHtml}</div>`
            + '<div class="ah-recent-strip ah-tray-tiles" role="list" aria-label="Kept and recent cards" hidden></div>'
            + '</div>'
            + '<div class="ah-listen-actions" hidden>'
            + '<button type="button" class="ah-listen-btn ah-listen-cancel">Cancel</button>'
            + '<button type="button" class="ah-listen-btn ah-listen-send">Send now</button>'
            + '</div>'
            + '<div class="ah-inline-listen" role="region" aria-label="Listening" hidden>'
            + '<span class="ah-inline-listen-status" role="status" aria-live="polite">Listening…</span>'
            + '<div class="ah-inline-listen-btns">'
            + '<button type="button" class="ah-listen-btn ah-inline-listen-cancel">Cancel</button>'
            + '<button type="button" class="ah-listen-btn ah-inline-listen-send">Send</button>'
            + '</div>'
            + '</div>'
            + '<div class="ah-about" hidden><span class="ah-about-text"></span></div>'
            + '<div class="ah-dock">'
            + '<form class="ah-composer">'
            + '<div class="ah-input-stack">'
            + '<span class="ah-asked-faint" hidden></span>'
            + '<input type="text" class="ah-input" placeholder="Ask Argyle…" aria-label="Ask Argyle" autocomplete="off">'
            + '</div>'
            + '<button type="button" class="ah-about-clear" aria-label="Stop asking about this card" hidden>'
            + '<span class="ah-clear-glyph" aria-hidden="true">×</span>'
            + '</button>'
            + '<button type="button" class="ah-mic-btn" aria-label="Talk to Argyle">'
            + '<svg width="21" height="21" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24" aria-hidden="true">'
            + '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/>'
            + '</svg></button>'
            + '</form>'
            + '<button type="button" class="ah-fullapp-btn" aria-label="Open full app">'
            + '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            + '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/>'
            + '<rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>'
            + '</svg></button>'
            + '</div>'
            + '<div class="ah-grabber" hidden aria-hidden="true"></div>'
            + '</footer>'
            + '<div class="ah-sheet-overlay" hidden>'
            + '<section class="ah-sheet" role="dialog" aria-modal="true" aria-labelledby="ah-sheet-title">'
            + '<div class="ah-sheet-handle" aria-hidden="true"></div>'
            + '<header class="ah-sheet-head">'
            + '<h2 id="ah-sheet-title" class="ah-sheet-title" tabindex="-1"></h2>'
            + '<button type="button" class="ah-sheet-close" aria-label="Close">×</button>'
            + '</header>'
            + '<p class="ah-sheet-why" hidden></p>'
            + '<div class="ah-sheet-body"></div>'
            + '</section>'
            + '</div>';
        document.body.appendChild(root);

        bindOrb(q('.ah-orb-hero'));
        bindOrb(q('.ah-orb-compact'));
        q('.ah-orb-listening').innerHTML = typeof ArgyleOrb !== 'undefined' ? ArgyleOrb.glyph() : '';
        window.ArgyleOrb?.attach?.(q('.ah-orb-listening'));
        q('.ah-orb-listening').addEventListener('click', finishTalk);

        q('.ah-avatar-btn').addEventListener('click', () => {
            if (typeof window.pwaOpenProfile === 'function') window.pwaOpenProfile();
        });
        q('.ah-dress-btn').addEventListener('click', () => {
            if (typeof window.pwaOpenArgyleEditor === 'function') window.pwaOpenArgyleEditor();
        });
        window.ArgyleCharacter?.onLookChange?.(() => syncHeader());

        q('.ah-composer').addEventListener('submit', event => {
            event.preventDefault();
            ask(q('.ah-input').value);
        });

        const inputEl = q('.ah-input');
        const trayEl = q('.ah-tray');
        inputEl.addEventListener('focus', () => {
            if (blurTimer !== null) { clearTimeout(blurTimer); blurTimer = null; }
            if (inlineListening) cancelTalk({ quiet: true });
            inputFocused = true;
            bindVisualViewport();
            syncTray();
        });
        inputEl.addEventListener('input', () => {
            if (askedPrompt) setAskedPrompt('');
        });
        inputEl.addEventListener('blur', event => {
            const next = event && event.relatedTarget;
            if (next && trayEl && trayEl.contains(next)) return;
            if (trayInteracting) return;
            if (blurTimer !== null) clearTimeout(blurTimer);
            blurTimer = setTimeout(() => {
                blurTimer = null;
                if (document.activeElement !== inputEl && !trayInteracting) {
                    inputFocused = false;
                    syncTray();
                    flushGreetingRedraw();
                }
            }, 15);
        });

        const markTrayPointer = () => {
            trayInteracting = true;
            if (trayInteractTimer !== null) {
                clearTimeout(trayInteractTimer);
                trayInteractTimer = null;
            }
        };
        const releaseTrayPointer = () => {
            if (!trayInteracting) return;
            if (trayInteractTimer !== null) clearTimeout(trayInteractTimer);
            trayInteractTimer = setTimeout(() => {
                trayInteractTimer = null;
                trayInteracting = false;
                if (document.activeElement !== inputEl && mode !== 'listening') {
                    inputFocused = false;
                    syncTray();
                    flushGreetingRedraw();
                }
            }, 180);
        };
        trayEl.addEventListener('mousedown', e => {
            markTrayPointer();
            e.preventDefault();
        });
        trayEl.addEventListener('touchstart', markTrayPointer, { passive: true });
        trayEl.addEventListener('pointerdown', markTrayPointer, { passive: true });
        trayEl.addEventListener('focusout', event => {
            const next = event && event.relatedTarget;
            if (next && (next === inputEl || trayEl.contains(next))) return;
            if (trayInteracting) return;
            inputFocused = false;
            syncTray();
            flushGreetingRedraw();
        });
        window.addEventListener('mouseup', releaseTrayPointer);
        window.addEventListener('touchend', releaseTrayPointer, { passive: true });
        window.addEventListener('pointerup', releaseTrayPointer, { passive: true });
        window.addEventListener('pointercancel', releaseTrayPointer, { passive: true });

        q('.ah-mic-btn').addEventListener('click', () => {
            if (voiceState === 'listening') finishTalk();
            else if (!inlineListening) {
                window.ChauffeurPhoneVoice?.unlockAudio?.();
                startTalk();
            }
        });

        q('.ah-listen-cancel').addEventListener('click', () => cancelTalk());
        q('.ah-listen-send').addEventListener('click', finishTalk);
        q('.ah-inline-listen-cancel').addEventListener('click', () => cancelTalk());
        q('.ah-inline-listen-send').addEventListener('click', finishTalk);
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

        // Summary card tap -> open full sheet (non-interactive parts of summary cards only)
        const onCardHostClick = (host, event) => {
            if (sheetState) return;
            if (event.target && event.target.closest && event.target.closest(INTERACTIVE_SEL)) return;
            if (Date.now() - lastCardSwipeAt < 350) return;
            if (!isSummaryExpandable(host)) return;
            openCardSheet(host);
        };
        q('.ah-greeting-card-host').addEventListener('click', event => onCardHostClick(q('.ah-greeting-card-host'), event));
        q('.ah-greeting-card-host').addEventListener('pwa-fun-idle', () => queueMicrotask(flushGreetingRedraw));
        q('.ah-card-host').addEventListener('click', event => {
            if (!activeCard && event.target && event.target.closest('button')) {
                const gen = epoch, reqTurn = turn;
                setTimeout(() => { if (live(gen) && reqTurn === turn) pull(); }, 400);
                return;
            }
            onCardHostClick(q('.ah-card-host'), event);
        });
        for (const host of [q('.ah-greeting-card-host'), q('.ah-card-host'), q('.ah-sheet-body')]) {
            if (!host) continue;
            host.addEventListener('pwa-card-open', event => {
                const match = event.detail;
                if (!opened || match?.card !== 'day' || !match.params?.date) return;
                selectCatalogCard({
                    card:match.card, params:match.params,
                    title:cardLabel(match.card, match.params),
                    beatText:instantBeatText(match.card, match.params),
                });
            });
            if (host.matches('.ah-sheet-body')) continue;
            host.addEventListener('pwa-card-show-all', () => {
                if (sheetState || !isSummaryExpandable(host)) return;
                openCardSheet(host, expandButtonFor(host));
            });
        }

        // Expand button (clipped cards & greeting cards with a reason): click, Enter, Space
        const bindExpandBtn = host => {
            const btn = expandButtonFor(host);
            if (!btn) return;
            const activate = () => openCardSheet(host, btn);
            btn.addEventListener('click', activate);
            btn.addEventListener('keydown', event => {
                if (event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar') {
                    event.preventDefault();
                    activate();
                }
            });
        };
        bindExpandBtn(q('.ah-greeting-card-host'));
        bindExpandBtn(q('.ah-card-host'));

        // Suggestion see <title> > links open the bottom sheet
        q('.ah-beat .ah-see-card-link').addEventListener('click', e => openCardSheet(q('.ah-card-host'), e.currentTarget));
        q('.ah-greeting-see-link').addEventListener('click', e => openCardSheet(q('.ah-greeting-card-host'), e.currentTarget));

        // Bottom sheet close paths: x, backdrop tap, Escape, swipe down
        q('.ah-sheet-close').addEventListener('click', () => closeCardSheet());
        q('.ah-sheet-overlay').addEventListener('click', event => {
            if (event.target === q('.ah-sheet-overlay')) closeCardSheet();
        });
        q('.ah-sheet-body').addEventListener('click', event => {
            if (!activeCard && event.target && event.target.closest('button')) {
                const gen = epoch, reqTurn = turn;
                setTimeout(() => { if (live(gen) && reqTurn === turn) pull(); }, 400);
            }
        });
        window.addEventListener('keydown', event => {
            if (event.key === 'Escape' && sheetState) {
                event.preventDefault();
                closeCardSheet();
            }
        });
        let sheetTouch = null;
        q('.ah-sheet').addEventListener('touchstart', e => {
            sheetTouch = swipeStart(e);
        }, { passive: true });
        q('.ah-sheet').addEventListener('touchend', e => {
            const s = sheetTouch, end = e.changedTouches[0];
            sheetTouch = null;
            if (!s || !end || !sheetState) return;
            const dx = end.clientX - s.x, dy = end.clientY - s.y;
            if (dy >= 65 && Math.abs(dy) > 2 * Math.abs(dx) && downDismissAllowed(s)) closeCardSheet();
        }, { passive: true });

        const advanceGreeting = step => {
            if (greetingCandidates.length < 2) return;
            greetingIdx = (greetingIdx + step + greetingCandidates.length) % greetingCandidates.length;
            renderGreeting({ preferredKey: candidateKey(greetingCandidates[greetingIdx]) });
        };
        q('.ah-runner-hint').addEventListener('click', () => advanceGreeting(1));
        q('.ah-carousel-peek').addEventListener('click', () => advanceGreeting(1));

        // Greeting carousel: sideways swipe -> runner-up; swipe down -> dismiss
        let carTouch = null;
        q('.ah-carousel').addEventListener('touchstart', e => {
            carTouch = swipeStart(e);
        }, { passive: true });
        q('.ah-carousel').addEventListener('touchend', e => {
            const s = carTouch, end = e.changedTouches[0];
            carTouch = null;
            if (!s || !end || mode !== 'greeting' || sheetState) return;
            const dx = end.clientX - s.x, dy = end.clientY - s.y;
            if (dy >= 65 && Math.abs(dy) > 2 * Math.abs(dx) && downDismissAllowed(s)) {
                lastCardSwipeAt = Date.now();
                dismissCurrentCard();
            } else if (Math.abs(dx) >= 45 && Math.abs(dx) > 1.5 * Math.abs(dy)) {
                lastCardSwipeAt = Date.now();
                advanceGreeting(dx < 0 ? 1 : -1);
            }
        }, { passive: true });

        // Active answer card: swipe down or sideways -> dismiss
        let cardTouch = null;
        q('.ah-card-host').addEventListener('touchstart', e => {
            cardTouch = swipeStart(e);
        }, { passive: true });
        q('.ah-card-host').addEventListener('touchend', e => {
            const s = cardTouch, end = e.changedTouches[0];
            cardTouch = null;
            if (!s || !end || mode !== 'answer' || sheetState) return;
            const dx = end.clientX - s.x, dy = end.clientY - s.y;
            const sideways = Math.abs(dx) >= 65 && Math.abs(dx) > 2 * Math.abs(dy);
            const downward = dy >= 65 && Math.abs(dy) > 2 * Math.abs(dx);
            if (sideways || (downward && downDismissAllowed(s))) {
                lastCardSwipeAt = Date.now();
                dismissCurrentCard();
            }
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

        for (const sel of ['.ah-view-answer', '.ah-view-greeting']) {
            const scroller = q(sel);
            if (scroller) {
                scroller.addEventListener('scroll', () => syncScrollFade(scroller), { passive: true });
            }
        }
        if (typeof ResizeObserver === 'function') {
            const ro = new ResizeObserver(() => {
                scheduleScrollFades();
                scheduleCardFrame();
            });
            for (const sel of ['.ah-view-answer', '.ah-view-greeting', '.ah-card-host', '.ah-greeting-card-host', '.ah-bottom']) {
                const el = q(sel);
                if (el) ro.observe(el);
            }
        }
        if (typeof MutationObserver === 'function') {
            const mo = new MutationObserver(scheduleCardFrame);
            for (const sel of ['.ah-card-host', '.ah-greeting-card-host']) {
                const el = q(sel);
                if (el) mo.observe(el, { childList: true, subtree: true });
            }
        }
        window.addEventListener('resize', () => {
            scheduleScrollFades();
            scheduleCardFrame();
        });
    }

    function bindPopstate() {
        if (popBound) return;
        popBound = true;
        window.addEventListener('popstate', event => {
            if (window.ArgyleEditor?.isHandlingPop?.()) return;
            if (pendingSheetBack > 0) {
                pendingSheetBack--;
                return;
            }
            if (sheetState) {
                closeCardSheet({ fromPop: true });
                return;
            }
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
        dismissedGreetingKeys.clear(); dismissedHouseQuestions.clear();
        dismissedSuggestionIds.clear();
        readyBoards = [];
        houseAsks = []; houseAsksDenied = false;
        homeSuggestion = null;
        suggestionOpenSeq = 0;
        lastSuggestionOpen = 0;
        pendingGreetingRedraw = false;
        pendingGreetingLead = false;
        pendingGreetingPreserve = false;
        lastWaitingRecheck = -Infinity;
        greetingBare = false;
        preListenMode = 'greeting';
        activeCard = null;
        contextCleared = false;
        queryLanded = false;
        closeTray();
        setAskedPrompt('');
        retireDmTurn();
        clearSpeechStatus();
        voiceLive = false;
        talkPending = false;
        voiceState = 'idle';
        voiceSession++;
        inlineListening = false;
        inlineHeardTranscript = false;
        syncInlineListen();

        document.documentElement.dataset.pwaHome = '1';
        const bar = document.getElementById('pwa-tab-bar');
        if (bar) bar.hidden = true;
        root.hidden = false;
        window.ArgyleCharacter?.onHomeOpened?.(root);
        bindVisualViewport();
        syncHeader();
        renderChips();
        setMode('greeting');
        renderGreeting();
        void loadKeptCards(true);
        void loadHouseAsks();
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
        offerTapContexts.clear();
        cancelReaction();
        answerWaiting = null;
        epoch++;
        turn++;
        unbindVisualViewport();
        retireDmTurn();
        clearSpeechStatus();
        closeTray();
        setAskedPrompt('');
        talkPending = false;
        voiceSession++;
        inlineListening = false;
        inlineHeardTranscript = false;
        syncInlineListen();
        if (voiceLive) window.ChauffeurPhoneVoice?.stop?.(false);
        voiceLive = false;
        voiceState = 'idle';
        syncOrbs();
        // Leaving home for a destination: a queued history.back() for the
        // sheet would race the destination's own push, so the sheet entry
        // becomes the full app's root entry instead (as openFullApp does).
        if (sheetState) {
            const hadSheetHistory = !!sheetState.pushedHistory;
            closeCardSheet({ fromPop: true, skipHistory: true, restoreFocus: false, remountSummary: false });
            try {
                if (hadSheetHistory && history.state && history.state.pwaHomeSheet) {
                    history.replaceState({ pwaFullApp: true, pwaDepth: 0 }, '');
                }
            } catch (_) { /* ignore */ }
        }
        unmountCard();
        activeCard = null;
        contextCleared = false;
        queryLanded = false;
        dismissedGreetingKeys.clear(); dismissedHouseQuestions.clear();
        dismissedSuggestionIds.clear();
        homeSuggestion = null;
        pendingGreetingPreserve = false;
        greetingBare = false;
        syncAboutLine();
        delete document.documentElement.dataset.pwaHome;
        const bar = document.getElementById('pwa-tab-bar');
        if (bar) bar.hidden = false;
        if (root) root.hidden = true;
        window.ArgyleCharacter?.onHomeClosed?.();
        if (reason === 'signout') {
            member = null;
            channelId = null;
            recent = [];
            keptCards = [];
            lastDismissed = null;
        }
    }

    function openFullApp(view) {
        const hadSheetHistory = !!(sheetState && sheetState.pushedHistory);
        if (sheetState) closeCardSheet({ fromPop: true, skipHistory: true, restoreFocus: false, remountSummary: false });
        unmountCard();
        if (!opened) {
            if (view && typeof window.setView === 'function') window.setView(view);
            return;
        }
        try {
            if (hadSheetHistory) {
                history.replaceState({ pwaFullApp: true, pwaDepth: 0 }, '');
            } else {
                if (!history.state || !history.state.pwaHome) {
                    history.replaceState(Object.assign({}, history.state || {}, { pwaHome: true }), '');
                }
                history.pushState({ pwaFullApp: true, pwaDepth: 0 }, '');
            }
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

    // A house question must open from its notification whether or not this
    // person uses Argyle home: on some phones the tap is the only way to answer.
    function openHouseAskScreen(search) {
        if (typeof pwaHouseAskAllowed !== 'function' || !pwaHouseAskAllowed() || !window.PwaNav) return false;
        const hit = pwaCardFromQuery(search !== undefined ? search : window.location.search);
        if (!hit || hit.card !== 'house_ask') return false;
        if (search === undefined) stripCardQueryParams();
        let restore = null;
        window.PwaNav.push({id: 'house-ask', title: 'House question',
            render(body) { restore = pwaMountHouseAsk(body, hit.params); },
            onPop() { restore?.(); }});
        return true;
    }

    function openFromQuery(search) {
        if (!isEnabled()) return openHouseAskScreen(search);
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
        if (!opened) return;
        if (atRest()) renderGreeting();
        else pendingGreetingRedraw = true;
    }

    function syncCharacterCoverage() {
        window.ArgyleCharacter?.setCovered?.(!!sheetState || (window.PwaNav?.depth?.() || 0) > 0);
    }

    window.PwaHome = {
        syncCharacterCoverage,
        reactionContext,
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
        recheckWaiting,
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
