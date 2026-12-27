/* Something fun: one surface builder for the Argyle card and the full screen. */
(() => {
    'use strict';

    const KIND_LABELS = { home: 'At home', nearby: 'Nearby', bigger: 'Bigger' };
    const STATE_LABELS = {
        saved: 'Saved',
        asked: 'Waiting for a yes',
        planned: 'Planned',
        done: 'Done',
    };
    const WHEN_OPTIONS = [
        ['now', 'Now'],
        ['tonight', 'Tonight'],
        ['tomorrow', 'Tomorrow'],
        ['weekend', 'Weekend'],
    ];
    const LENGTH_OPTIONS = [
        ['', 'Any'],
        ['30', '30 min'],
        ['60', '1 hour'],
        ['120', '2 hours'],
        ['240', 'Half a day'],
    ];
    const WHERE_OPTIONS = [
        ['any', 'Any'],
        ['home', 'Home'],
        ['nearby', 'Nearby'],
        ['bigger', 'Bigger'],
    ];
    const WHO_OPTIONS = [
        ['everyone', 'Everyone'],
        ['me', 'Just me'],
        ['kids', 'Kids'],
    ];
    const PLAN_MINUTE_PRESETS = [15, 30, 45, 60, 90, 120, 180, 240, 360];
    const OWN_MINUTE_OPTIONS = [
        [30, '30 min'],
        [60, '1 hour'],
        [90, '1 h 30 min'],
        [120, '2 hours'],
        [240, 'Half a day'],
    ];
    const AUDIENCE_ROLES = ['parent', 'adult', 'child'];
    const AFTER_REPLIES = {
        loved: "Glad you liked it. I'll remember.",
        fine: 'Thanks.',
        not_again: "Got it. I won't bring that one up for a while.",
    };

    let activeSheet = null;

    function apiPrefix() {
        return typeof apiBase === 'string' ? apiBase : '';
    }

    function memberId() {
        return typeof selectedMemberId !== 'undefined' ? selectedMemberId : null;
    }

    function memberRole() {
        return typeof currentMemberRole === 'function' ? currentMemberRole() : '';
    }

    function isAudienceAllowed() {
        return !!memberId() && AUDIENCE_ROLES.includes(memberRole());
    }

    function isParentOrAdult() {
        return ['parent', 'adult'].includes(memberRole());
    }

    function isParent() {
        return memberRole() === 'parent';
    }

    function safeHttpUrl(value) {
        if (typeof value !== 'string') return '';
        const trimmed = value.trim();
        return /^https?:\/\/\S+$/i.test(trimmed) ? trimmed : '';
    }

    function safeNoteImageUrl(value) {
        if (typeof value !== 'string') return '';
        const trimmed = value.trim();
        if (!trimmed || /^(javascript|vbscript):/i.test(trimmed)) return '';
        if (/^(https?:\/\/|data:image\/)/i.test(trimmed)) return trimmed;
        if (trimmed.startsWith('/') || trimmed.startsWith('\\') || trimmed.includes('\\')
            || /^[a-z][a-z0-9+.-]*:/i.test(trimmed)) return '';
        const url = apiPrefix() + trimmed;
        return typeof window.chfAuthUrl === 'function' ? window.chfAuthUrl(url) : url;
    }

    function format12h(hhmm) {
        const m = /^(\d{1,2}):(\d{2})/.exec(String(hhmm || '').trim());
        if (!m) return '';
        const h24 = Number(m[1]);
        const mins = m[2];
        if (!Number.isFinite(h24) || h24 < 0 || h24 > 23) return '';
        const suffix = h24 >= 12 ? 'PM' : 'AM';
        const h12 = h24 % 12 || 12;
        return `${h12}:${mins} ${suffix}`;
    }

    function formatWindowDay(dateStr) {
        if (!dateStr) return '';
        const today = typeof todayStr === 'function' ? todayStr() : '';
        if (today && dateStr === today) return 'Today';
        if (today) {
            const t = new Date(today + 'T12:00:00');
            if (Number.isFinite(t.getTime())) {
                t.setDate(t.getDate() + 1);
                const tom = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`;
                if (dateStr === tom) return 'Tomorrow';
            }
        }
        const d = new Date(dateStr + 'T12:00:00');
        if (!Number.isFinite(d.getTime())) return String(dateStr);
        return d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' });
    }

    function formatWindow12h(win) {
        if (!win || typeof win !== 'object') return '';
        const day = formatWindowDay(win.date);
        const start = format12h(win.start);
        const end = format12h(win.end);
        const timeText = start && end ? `${start} – ${end}` : (start || win.label || '');
        return [day, timeText].filter(Boolean).join(' · ');
    }

    function formatMinutesLabel(mins) {
        const n = Number(mins);
        if (!Number.isFinite(n) || n <= 0) return '';
        const h = Math.floor(n / 60);
        const m = n % 60;
        return [h ? `${h} h` : '', m ? `${m} min` : ''].filter(Boolean).join(' ');
    }

    function diffMinutes(startHHMM, endHHMM, fallback) {
        const s = /^(\d{1,2}):(\d{2})/.exec(String(startHHMM || ''));
        const e = /^(\d{1,2}):(\d{2})/.exec(String(endHHMM || ''));
        if (!s || !e) return fallback || 60;
        const mins = (Number(e[1]) * 60 + Number(e[2])) - (Number(s[1]) * 60 + Number(s[2]));
        return mins >= 15 && mins <= 720 ? mins : (fallback || 60);
    }

    function knownPeople(eventPeople) {
        const out = [];
        const seen = new Set();
        const add = (id, name) => {
            if (!id || seen.has(id)) return;
            seen.add(id);
            out.push({ id: String(id), name: String(name || id) });
        };
        if (typeof membersData !== 'undefined' && Array.isArray(membersData)) {
            for (const m of membersData) {
                if (!m || !m.id || m.system || m.status === 'archived') continue;
                if (!AUDIENCE_ROLES.includes(m.role)) continue;
                add(m.id, m.name);
            }
        }
        if (Array.isArray(eventPeople)) {
            for (const p of eventPeople) {
                if (p && p.id) add(p.id, p.name);
            }
        }
        return out;
    }

    function refreshCalendarSurfaces(data) {
        if (typeof refreshTodaySurfaces === 'function') refreshTodaySurfaces(true);
        if (typeof pwaRefreshPlan === 'function') pwaRefreshPlan();
        if (data?.schedule_dirty && typeof fetchSchedule === 'function') {
            try { fetchSchedule(false, true); } catch (_) { /* ignore */ }
        }
    }

    async function readJsonSafe(res) {
        try { return await res.json(); }
        catch (_) { return {}; }
    }

    function errorDetail(data, fallback) {
        const msg = data && (data.detail || data.message || data.note);
        return typeof msg === 'string' && msg.trim() ? msg.trim() : fallback;
    }

    function buildFunSurface(host, params = {}, mode = 'summary', opts = {}) {
        if (!isAudienceAllowed()) return null;
        const owner = memberId();
        let restored = false;
        let loadSeq = 0;
        let settingsSeq = 0;
        let disabledFocus = null;
        let wasBusy = false;

        const wrap = document.createElement('section');
        wrap.className = mode === 'summary' ? 'ah-summary ah-summary-fun' : 'ah-fun-full';
        wrap.dataset.funMode = mode;
        if (params.batch) wrap.dataset.batch = String(params.batch);
        if (mode === 'summary') wrap.dataset.noShowAll = '1';
        host.append(wrap);

        const isCurrent = () => !restored && owner === memberId() && host.isConnected;

        const state = {
            batch: params.batch ? String(params.batch) : null,
            loaded: false,
            loading: false,
            error: false,
            web: true,
            ideas: [],
            saved: [],
            planned: [],
            missingIdeaNotice: '',
            ask: {
                when: 'now',
                date: '',
                minutes: '',
                setting: 'any',
                who: 'everyone',
                about: '',
                loading: false,
                status: '',
                isError: false,
            },
            own: {
                title: '',
                kind: 'home',
                minutes: '60',
                loading: false,
                status: '',
                isError: false,
            },
            // Per-idea UI states keyed by idea.id
            ui: new Map(),
            hasHadOffered: false,
            autoPlanTriggered: false,
            settings: {
                loading: false,
                loaded: false,
                error: false,
                values: {
                    fun_offers_enabled: true,
                    fun_offers_per_week: 2,
                    fun_memories_enabled: true,
                },
                perWeekDraft: '2',
                perWeekDirty: false,
                saving: {
                    fun_offers_enabled: false,
                    fun_offers_per_week: false,
                    fun_memories_enabled: false,
                },
                status: '',
                isError: false,
            },
        };

        function syncBusyFlag() {
            const busy = [...state.ui.values()].some(u => u && (u.busy || u.planOpen || u.planLoading || u.planSubmitting));
            if (busy) wrap.dataset.funBusy = '1';
            else delete wrap.dataset.funBusy;
            if (wasBusy && !busy && isCurrent()) {
                wrap.dispatchEvent(new CustomEvent('pwa-fun-idle', { bubbles: true }));
            }
            wasBusy = busy;
        }

        function uiOf(id) {
            let entry = state.ui.get(id);
            if (!entry) {
                entry = {
                    busy: false,
                    note: '',
                    error: '',
                    savedHere: false,
                    declined: false,
                    confirmRemove: false,
                    planOpen: false,
                    planLoading: false,
                    planSubmitting: false,
                    planComplete: false,
                    planError: '',
                    planAction: '',
                    planIdea: null,
                    planEvent: null,
                    planDate: '',
                    planTime: '',
                    planMinutes: '60',
                    planPeople: [],
                };
                state.ui.set(id, entry);
            }
            return entry;
        }

        function findIdeaInAll(id) {
            if (!id) return null;
            for (const list of [state.ideas, state.saved, state.planned]) {
                const hit = list.find(item => item && item.id === id);
                if (hit) return hit;
            }
            return null;
        }

        function replaceIdeaAcrossLists(updated) {
            if (!updated || !updated.id) return;
            const id = updated.id;
            const idxIdea = state.ideas.findIndex(x => x && x.id === id);
            if (idxIdea >= 0) state.ideas[idxIdea] = updated;

            const idxSaved = state.saved.findIndex(x => x && x.id === id);
            if (updated.state === 'saved' || (mode === 'summary' && idxSaved >= 0)) {
                if (idxSaved >= 0) state.saved[idxSaved] = updated;
                else state.saved.unshift(updated);
            } else if (idxSaved >= 0) {
                state.saved.splice(idxSaved, 1);
            }

            const idxPlanned = state.planned.findIndex(x => x && x.id === id);
            if (['asked', 'planned', 'done'].includes(updated.state)) {
                if (idxPlanned >= 0) state.planned[idxPlanned] = updated;
                else state.planned.unshift(updated);
            } else if (idxPlanned >= 0) {
                state.planned.splice(idxPlanned, 1);
            }
        }

        function removeIdeaAcrossLists(id) {
            state.ideas = state.ideas.filter(x => x && x.id !== id);
            state.saved = state.saved.filter(x => x && x.id !== id);
            state.planned = state.planned.filter(x => x && x.id !== id);
            state.ui.delete(id);
        }

        function openFullScreen(openerEl) {
            if (!isCurrent()) return;
            if (mode === 'full') {
                const askEl = wrap.querySelector('[data-fun-ask]');
                const firstBtn = askEl?.querySelector('button, input');
                if (askEl && typeof askEl.scrollIntoView === 'function') {
                    try { askEl.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (_) { /* ignore */ }
                }
                if (firstBtn && typeof firstBtn.focus === 'function') {
                    try { firstBtn.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
                }
                return;
            }
            if (window.PwaFun && typeof window.PwaFun.open === 'function') {
                window.PwaFun.open(params.batch ? { batch: params.batch } : {}, openerEl);
            }
        }

        function ideaCard(id) {
            return [...wrap.querySelectorAll('[data-fun-idea]')].find(card => card.dataset.funIdea === id);
        }

        function focusIdeaById(id) {
            if (!id || !isCurrent()) return;
            const card = ideaCard(id);
            const target = card?.querySelector('.ah-fun-title') || card?.querySelector('button') || card;
            if (target && typeof target.focus === 'function') {
                try { target.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
            }
        }

        function canRemove(idea) {
            return !!(idea && (idea.mine || isParentOrAdult()));
        }

        function notifyActed(idea, res, data) {
            if (res.ok && data?.status === 'success' && idea.id === params.idea) opts?.onActed?.();
        }

        async function runSave(idea) {
            if (!isCurrent()) return;
            const u = uiOf(idea.id);
            if (u.busy) return;
            u.busy = true;
            u.error = '';
            u.note = '';
            paint();
            try {
                const res = await fetch(`${apiPrefix()}api/fun/${encodeURIComponent(idea.id)}/save`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: '{}',
                });
                const data = await readJsonSafe(res);
                notifyActed(idea, res, data);
                if (!isCurrent()) return;
                if (!res.ok) throw new Error(errorDetail(data, "Couldn't save that idea."));
                if (data.idea) {
                    u.savedHere = true;
                    replaceIdeaAcrossLists(data.idea);
                }
            } catch (err) {
                if (!isCurrent()) return;
                u.error = err?.message || "Couldn't save that idea.";
            } finally {
                if (!isCurrent()) return;
                u.busy = false;
                paint();
            }
        }

        async function runAnother(idea) {
            if (!isCurrent()) return;
            const u = uiOf(idea.id);
            if (u.busy) return;
            u.busy = true;
            u.error = '';
            u.note = '';
            paint();
            let replacedId = null;
            try {
                const res = await fetch(`${apiPrefix()}api/fun/${encodeURIComponent(idea.id)}/another`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: '{}',
                });
                const data = await readJsonSafe(res);
                if (!isCurrent()) return;
                if (!res.ok) throw new Error(errorDetail(data, "Couldn't get another idea."));
                if (data.idea && data.idea.id) {
                    const slot = state.ideas.findIndex(x => x && x.id === idea.id);
                    if (slot >= 0) state.ideas[slot] = data.idea;
                    state.ui.delete(idea.id);
                    replacedId = data.idea.id;
                } else {
                    u.note = (typeof data.note === 'string' && data.note.trim())
                        ? data.note.trim() : 'No more ideas for now.';
                }
            } catch (err) {
                if (!isCurrent()) return;
                u.error = err?.message || "Couldn't get another idea.";
            } finally {
                if (!isCurrent()) return;
                u.busy = false;
                paint();
                if (replacedId && document.activeElement === document.body) focusIdeaById(replacedId);
            }
        }

        async function runDecline(idea) {
            if (!isCurrent()) return;
            const u = uiOf(idea.id);
            if (u.busy) return;
            u.busy = true;
            u.error = '';
            u.note = '';
            paint();
            let declinedOk = false;
            try {
                const res = await fetch(`${apiPrefix()}api/fun/${encodeURIComponent(idea.id)}/decline`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: '{}',
                });
                const data = await readJsonSafe(res);
                notifyActed(idea, res, data);
                if (!isCurrent()) return;
                if (!res.ok) throw new Error(errorDetail(data, "Couldn't hide that idea."));
                u.declined = true;
                u.planOpen = false;
                state.saved = state.saved.filter(item => item.id !== idea.id);
                declinedOk = true;
            } catch (err) {
                if (!isCurrent()) return;
                u.error = err?.message || "Couldn't hide that idea.";
            } finally {
                if (!isCurrent()) return;
                u.busy = false;
                paint();
                if (declinedOk && document.activeElement === document.body) {
                    const nextActive = state.ideas.find(x => x && !uiOf(x.id).declined);
                    if (nextActive) focusIdeaById(nextActive.id);
                    else {
                        const fallbackFocus = wrap.querySelector('[data-fun-get-more]') || wrap.querySelector('.ah-fun-declined');
                        if (fallbackFocus && typeof fallbackFocus.focus === 'function') {
                            try { fallbackFocus.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
                        }
                    }
                }
            }
        }

        async function runDone(idea) {
            if (!isCurrent()) return;
            const u = uiOf(idea.id);
            if (u.busy) return;
            u.busy = true;
            u.error = '';
            u.note = '';
            paint();
            let updated = false;
            try {
                const res = await fetch(`${apiPrefix()}api/fun/${encodeURIComponent(idea.id)}/done`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: '{}',
                });
                const data = await readJsonSafe(res);
                if (!isCurrent()) return;
                if (!res.ok) throw new Error(errorDetail(data, "Couldn't mark that done."));
                if (data.idea) {
                    replaceIdeaAcrossLists(data.idea);
                    updated = true;
                }
            } catch (err) {
                if (!isCurrent()) return;
                u.error = err?.message || "Couldn't mark that done.";
            } finally {
                if (!isCurrent()) return;
                u.busy = false;
                paint();
                if (updated && document.activeElement === document.body) focusIdeaById(idea.id);
            }
        }

        async function runRemove(idea) {
            if (!isCurrent()) return;
            const u = uiOf(idea.id);
            if (u.busy) return;
            u.busy = true;
            u.error = '';
            paint();
            try {
                const res = await fetch(`${apiPrefix()}api/fun/${encodeURIComponent(idea.id)}`, {
                    method: 'DELETE',
                });
                const data = await readJsonSafe(res);
                if (!isCurrent()) return;
                if (!res.ok) throw new Error(errorDetail(data, "Couldn't remove that idea."));
                const nextSaved = state.saved.find(x => x && x.id !== idea.id);
                removeIdeaAcrossLists(idea.id);
                paint();
                if (nextSaved && document.activeElement === document.body) focusIdeaById(nextSaved.id);
                return;
            } catch (err) {
                if (!isCurrent()) return;
                u.error = err?.message || "Couldn't remove that idea.";
                u.busy = false;
                paint();
            }
        }

        async function startPlan(idea) {
            if (!isCurrent()) return;
            const u = uiOf(idea.id);
            if (u.planLoading || u.planSubmitting) return;
            u.planLoading = true;
            u.planIdea = idea;
            u.planComplete = false;
            u.error = '';
            u.planError = '';
            u.note = '';
            paint();
            let focusPlanDate = false;
            try {
                const res = await fetch(`${apiPrefix()}api/fun/${encodeURIComponent(idea.id)}/plan`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: '{}',
                });
                const data = await readJsonSafe(res);
                if (!isCurrent()) return;
                if (!res.ok) throw new Error(errorDetail(data, "Couldn't start planning that idea."));
                if (data.status === 'success') {
                    u.planOpen = false;
                    if (data.idea) replaceIdeaAcrossLists(data.idea);
                } else if (data.status === 'confirm' && data.event) {
                    u.planOpen = true;
                    u.planAction = data.action || idea.can_plan || 'add';
                    u.planEvent = data.event;
                    u.planDate = data.event.date || '';
                    u.planTime = data.event.start || '';
                    u.planMinutes = String(diffMinutes(data.event.start, data.event.end, idea.minutes || 60));
                    u.planPeople = Array.isArray(data.event.people) ? data.event.people.map(p => p.id) : [];
                    u.planError = '';
                    focusPlanDate = true;
                } else {
                    throw new Error(errorDetail(data, "Couldn't start planning that idea."));
                }
            } catch (err) {
                if (!isCurrent()) return;
                u.error = err?.message || "Couldn't start planning that idea.";
            } finally {
                if (!isCurrent()) return;
                u.planLoading = false;
                paint();
                const card = ideaCard(idea.id);
                if (focusPlanDate && (document.activeElement === document.body ||
                    document.activeElement === card?.querySelector('[data-fun-title]'))) {
                    const planInput = card?.querySelector('[data-fun-plan-date]');
                    if (planInput && typeof planInput.focus === 'function') {
                        try { planInput.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
                    }
                }
            }
        }

        async function confirmPlan(idea) {
            if (!isCurrent()) return;
            const u = uiOf(idea.id);
            if (u.planSubmitting || u.planComplete) return;
            const date = u.planDate;
            const time = u.planTime;
            const minutes = u.planMinutes;
            const people = u.planPeople;
            const payload = {
                start: date && time ? `${date}T${time}` : '',
                minutes: Number(minutes),
                people: knownPeople(u.planEvent?.people).map(person => person.id).filter(id => people.includes(id)),
                confirm: true,
            };

            u.planSubmitting = true;
            u.planError = '';
            paint();
            try {
                const res = await fetch(`${apiPrefix()}api/fun/${encodeURIComponent(idea.id)}/plan`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload),
                });
                const data = await readJsonSafe(res);
                notifyActed(idea, res, data);
                if (!isCurrent()) return;
                if (!res.ok) throw new Error(errorDetail(data, "Couldn't finish planning that idea."));
                // A successful request only submitted the fields captured above.
                const edited = date !== u.planDate || time !== u.planTime ||
                    minutes !== u.planMinutes || people !== u.planPeople;
                u.planOpen = u.planOpen && edited;
                u.planComplete = true;
                if (data.idea) replaceIdeaAcrossLists(data.idea);
                if (data.schedule_dirty || data.idea?.state === 'planned') {
                    refreshCalendarSurfaces(data);
                }
            } catch (err) {
                if (!isCurrent()) return;
                u.planError = err?.message || "Couldn't finish planning that idea.";
            } finally {
                if (!isCurrent()) return;
                u.planSubmitting = false;
                paint();
                if (u.planComplete && document.activeElement === document.body) focusIdeaById(idea.id);
            }
        }

        async function runAsk() {
            if (!isCurrent()) return;
            const ask = state.ask;
            if (ask.loading) return;
            const payload = {
                when: ask.when || 'now',
                who: ask.who === 'everyone' ? null : ask.who,
                setting: ask.setting || 'any',
                about: ask.about.trim(),
            };
            if (ask.minutes !== '') payload.minutes = Number(ask.minutes);

            ask.loading = true;
            ask.status = 'Looking for ideas…';
            ask.isError = false;
            paint();
            try {
                const res = await fetch(`${apiPrefix()}api/fun/ideas`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload),
                });
                const data = await readJsonSafe(res);
                if (!isCurrent()) return;
                if (!res.ok) {
                    const fallback = res.status === 409 ? 'An ideas search is already running for you.'
                        : "Couldn't get ideas right now.";
                    throw new Error(errorDetail(data, fallback));
                }
                ask.status = typeof data.note === 'string' ? data.note.trim() : '';
                state.batch = data.batch || null;
                state.ideas = Array.isArray(data.ideas) ? data.ideas : [];
                for (const idea of state.ideas) {
                    if (idea.state === 'saved') replaceIdeaAcrossLists(idea);
                }
                state.hasHadOffered = state.ideas.length > 0;
            } catch (err) {
                if (!isCurrent()) return;
                ask.status = err?.message || "Couldn't get ideas right now.";
                ask.isError = true;
            } finally {
                if (!isCurrent()) return;
                ask.loading = false;
                paint();
                if (!ask.isError && document.activeElement === document.body) focusIdeaById(state.ideas[0]?.id);
            }
        }

        async function runAddOwn() {
            if (!isCurrent()) return;
            const own = state.own;
            if (own.loading) return;
            const title = own.title;
            const trimmed = title.trim();
            if (!trimmed) {
                own.status = 'Give the idea a title.';
                own.isError = true;
                paint();
                wrap.querySelector('[data-fun-own-title]').focus({ preventScroll: true });
                return;
            }

            own.loading = true;
            own.status = 'Saving…';
            own.isError = false;
            paint();
            try {
                const res = await fetch(`${apiPrefix()}api/fun`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        title: trimmed,
                        kind: own.kind || 'home',
                        minutes: Number(own.minutes) || 60,
                    }),
                });
                const data = await readJsonSafe(res);
                if (!isCurrent()) return;
                if (!res.ok) throw new Error(errorDetail(data, "Couldn't save that idea."));
                if (own.title === title) own.title = '';
                own.status = 'Saved.';
                if (data.idea) replaceIdeaAcrossLists(data.idea);
            } catch (err) {
                if (!isCurrent()) return;
                own.status = err?.message || "Couldn't save that idea.";
                own.isError = true;
            } finally {
                if (!isCurrent()) return;
                own.loading = false;
                paint();
            }
        }

        function renderPlanPanel(idea) {
            const u = uiOf(idea.id);
            const ev = u.planEvent || {};
            const panel = document.createElement('div');
            panel.className = 'ah-fun-plan';
            panel.dataset.funPlan = idea.id;

            const head = document.createElement('div');
            head.className = 'ah-fun-plan-head';
            const title = document.createElement('strong');
            title.className = 'ah-fun-plan-title';
            title.textContent = ev.title || idea.title;
            head.append(title);
            const summaryLine = formatWindow12h({ date: u.planDate || ev.date, start: u.planTime || ev.start, end: ev.end, label: ev.label });
            if (summaryLine) {
                const whenText = document.createElement('span');
                whenText.className = 'ah-fun-plan-summary';
                whenText.textContent = summaryLine;
                head.append(whenText);
            }
            if (ev.place && ev.place.name) {
                const placeText = document.createElement('span');
                placeText.className = 'ah-fun-plan-place';
                placeText.textContent = [ev.place.name, ev.place.short_address || ev.place.distance].filter(Boolean).join(' · ');
                head.append(placeText);
            }
            panel.append(head);

            const grid = document.createElement('div');
            grid.className = 'ah-fun-plan-fields';

            // Day
            const dayLabel = document.createElement('label');
            dayLabel.className = 'ah-fun-field';
            const daySpan = document.createElement('span');
            daySpan.textContent = 'Day';
            const dateInput = document.createElement('input');
            dateInput.type = 'date';
            dateInput.dataset.funPlanDate = '1';
            dateInput.value = u.planDate;
            const setDate = () => { u.planDate = dateInput.value; };
            dateInput.addEventListener('input', setDate);
            dateInput.addEventListener('change', setDate);
            dayLabel.append(daySpan, dateInput);

            // Start time
            const timeLabel = document.createElement('label');
            timeLabel.className = 'ah-fun-field';
            const timeSpan = document.createElement('span');
            timeSpan.textContent = 'Start time';
            const timeInput = document.createElement('input');
            timeInput.type = 'time';
            timeInput.dataset.funPlanTime = '1';
            timeInput.value = u.planTime;
            const setTime = () => { u.planTime = timeInput.value; };
            timeInput.addEventListener('input', setTime);
            timeInput.addEventListener('change', setTime);
            timeLabel.append(timeSpan, timeInput);

            // Length
            const minsLabel = document.createElement('label');
            minsLabel.className = 'ah-fun-field';
            const minsSpan = document.createElement('span');
            minsSpan.textContent = 'Length';
            const minsSelect = document.createElement('select');
            minsSelect.dataset.funPlanMinutes = '1';
            const initialMins = Number(u.planMinutes) || 60;
            const choices = PLAN_MINUTE_PRESETS.includes(initialMins)
                ? PLAN_MINUTE_PRESETS
                : [...PLAN_MINUTE_PRESETS, initialMins].sort((a, b) => a - b);
            for (const m of choices) {
                const opt = document.createElement('option');
                opt.value = String(m);
                opt.textContent = formatMinutesLabel(m) || `${m} min`;
                if (String(m) === String(u.planMinutes)) opt.selected = true;
                minsSelect.append(opt);
            }
            minsSelect.value = String(u.planMinutes);
            minsSelect.addEventListener('change', () => { u.planMinutes = minsSelect.value; });
            minsLabel.append(minsSpan, minsSelect);

            grid.append(dayLabel, timeLabel, minsLabel);
            panel.append(grid);

            // People
            const peopleChoices = knownPeople(ev.people);
            if (peopleChoices.length) {
                const fieldset = document.createElement('fieldset');
                fieldset.className = 'ah-fun-people';
                const legend = document.createElement('legend');
                legend.textContent = 'People';
                fieldset.append(legend);
                const list = document.createElement('div');
                list.className = 'ah-fun-people-list';
                const picked = new Set(u.planPeople);
                for (const person of peopleChoices) {
                    const chip = document.createElement('label');
                    chip.className = 'ah-fun-person-chip';
                    const cb = document.createElement('input');
                    cb.type = 'checkbox';
                    cb.value = person.id;
                    cb.dataset.funPlanPerson = person.id;
                    cb.checked = picked.has(person.id);
                    cb.addEventListener('change', () => {
                        const set = new Set(u.planPeople);
                        if (cb.checked) set.add(person.id);
                        else set.delete(person.id);
                        u.planPeople = [...set];
                    });
                    const nameSpan = document.createElement('span');
                    nameSpan.textContent = person.name;
                    chip.append(cb, nameSpan);
                    list.append(chip);
                }
                fieldset.append(list);
                panel.append(fieldset);
            }

            const errEl = document.createElement('p');
            errEl.className = 'ah-fun-error';
            errEl.dataset.funPlanError = '1';
            errEl.setAttribute('role', 'alert');
            errEl.textContent = u.planError || '';
            errEl.hidden = !u.planError;
            panel.append(errEl);

            const btns = document.createElement('div');
            btns.className = 'ah-fun-plan-actions';
            const confirmText = u.planAction === 'ask' ? 'Ask a parent' : 'Add to calendar';
            const confirmBtn = document.createElement('button');
            confirmBtn.type = 'button';
            confirmBtn.className = 'ah-fun-btn ah-fun-btn-primary';
            confirmBtn.dataset.funPlanConfirm = '1';
            confirmBtn.textContent = confirmText;
            confirmBtn.setAttribute('aria-label', `${confirmText}: ${idea.title}`);
            confirmBtn.disabled = u.planSubmitting || u.planComplete;
            confirmBtn.addEventListener('click', () => confirmPlan(idea));

            const cancelBtn = document.createElement('button');
            cancelBtn.type = 'button';
            cancelBtn.className = 'ah-fun-btn ah-fun-btn-quiet';
            cancelBtn.dataset.funPlanCancel = '1';
            cancelBtn.textContent = u.planComplete ? 'Close' : 'Cancel';
            cancelBtn.setAttribute('aria-label', u.planComplete ? `Close plan for ${idea.title}` : `Cancel planning ${idea.title}`);
            cancelBtn.addEventListener('click', () => {
                u.planOpen = false;
                u.planError = '';
                paint();
                focusIdeaById(idea.id);
            });

            btns.append(confirmBtn, cancelBtn);
            panel.append(btns);
            return panel;
        }

        function renderIdeaCard(idea, context) {
            const u = uiOf(idea.id);
            const card = document.createElement('article');
            card.className = 'ah-fun-idea';
            card.dataset.funIdea = idea.id;
            card.dataset.funState = idea.state || '';

            if (u.declined) {
                card.classList.add('is-declined');
                const note = document.createElement('p');
                note.className = 'ah-fun-declined';
                note.tabIndex = -1;
                note.setAttribute('role', 'status');
                note.textContent = "Not for us. You won't see it again for a while.";
                card.append(note);
                return card;
            }

            // Kind label + optional state badge
            const topRow = document.createElement('div');
            topRow.className = 'ah-fun-top';
            const kindLabel = KIND_LABELS[idea.kind];
            if (kindLabel) {
                const kindEl = document.createElement('span');
                kindEl.className = 'ah-fun-kind';
                kindEl.textContent = kindLabel;
                topRow.append(kindEl);
            }
            const stateWord = STATE_LABELS[idea.state];
            if (stateWord) {
                const stateEl = document.createElement('span');
                stateEl.className = `ah-fun-state is-${idea.state}`;
                stateEl.textContent = stateWord;
                topRow.append(stateEl);
            }
            if (topRow.childElementCount) card.append(topRow);

            // Title first
            const titleEl = document.createElement('h4');
            titleEl.className = 'ah-fun-title';
            titleEl.dataset.funTitle = '1';
            titleEl.tabIndex = -1;
            titleEl.textContent = idea.title || '';
            card.append(titleEl);

            // Meta line: minutes_label + place name & distance (or window for planned)
            if (context === 'planned') {
                const winText = formatWindow12h(idea.window);
                const metaBits = [winText, idea.place?.name].filter(Boolean);
                if (metaBits.length) {
                    const metaEl = document.createElement('p');
                    metaEl.className = 'ah-fun-meta';
                    metaEl.textContent = metaBits.join(' · ');
                    card.append(metaEl);
                }
            } else {
                const metaBits = [];
                if (idea.minutes_label) metaBits.push(idea.minutes_label);
                if (idea.place && idea.place.name) {
                    const placeBit = [idea.place.name, idea.place.distance].filter(Boolean).join(' · ');
                    if (placeBit) metaBits.push(placeBit);
                }
                if (STATE_LABELS[idea.state]) {
                    metaBits.push(formatWindow12h(idea.window));
                    metaBits.push((idea.people || []).map(person => person.name).filter(Boolean).join(', '));
                }
                if (metaBits.some(Boolean)) {
                    const metaEl = document.createElement('p');
                    metaEl.className = 'ah-fun-meta';
                    metaEl.textContent = metaBits.filter(Boolean).join(' · ');
                    card.append(metaEl);
                }
            }

            if (context !== 'planned') {
                if (idea.fits) {
                    const fitsEl = document.createElement('p');
                    fitsEl.className = 'ah-fun-fits';
                    fitsEl.textContent = idea.fits;
                    card.append(fitsEl);
                }
                if (idea.why) {
                    const whyEl = document.createElement('p');
                    whyEl.className = 'ah-fun-why';
                    whyEl.textContent = idea.why;
                    card.append(whyEl);
                }
                if (idea.check) {
                    const checkEl = document.createElement('p');
                    checkEl.className = 'ah-fun-check';
                    checkEl.textContent = idea.check;
                    card.append(checkEl);
                }
                const safeUrl = safeHttpUrl(idea.source?.url);
                if (safeUrl) {
                    const link = document.createElement('a');
                    link.className = 'ah-fun-source';
                    link.dataset.funSource = '1';
                    link.href = safeUrl;
                    link.target = '_blank';
                    link.rel = 'noopener noreferrer';
                    link.textContent = idea.source.title || safeUrl;
                    card.append(link);
                }
            }

            if (u.note) {
                const noteEl = document.createElement('p');
                noteEl.className = 'ah-fun-note';
                noteEl.setAttribute('role', 'status');
                noteEl.textContent = u.note;
                card.append(noteEl);
            }
            if (u.error) {
                const errEl = document.createElement('p');
                errEl.className = 'ah-fun-error';
                errEl.setAttribute('role', 'alert');
                errEl.textContent = u.error;
                card.append(errEl);
            }

            if (u.planOpen) {
                card.append(renderPlanPanel(idea));
            }

            if (u.confirmRemove) {
                const planned = idea.state === 'planned';
                const confirmRow = document.createElement('div');
                confirmRow.className = 'ah-fun-confirm-remove';
                const promptText = document.createElement('span');
                promptText.textContent = planned
                    ? 'The calendar event stays. Remove this idea from the list?'
                    : 'Remove this idea?';
                const yesBtn = document.createElement('button');
                yesBtn.type = 'button';
                yesBtn.className = 'ah-fun-btn ah-fun-btn-danger';
                yesBtn.dataset.funAction = 'remove-confirm';
                yesBtn.textContent = planned ? 'Remove idea' : 'Remove';
                yesBtn.setAttribute('aria-label', `Confirm remove: ${idea.title}`);
                yesBtn.disabled = u.busy;
                yesBtn.addEventListener('click', () => runRemove(idea));
                const noBtn = document.createElement('button');
                noBtn.type = 'button';
                noBtn.className = 'ah-fun-btn ah-fun-btn-quiet';
                noBtn.dataset.funAction = 'remove-cancel';
                noBtn.textContent = planned ? 'Keep it' : 'Cancel';
                noBtn.setAttribute('aria-label', `Keep ${idea.title}`);
                noBtn.addEventListener('click', () => {
                    u.confirmRemove = false;
                    paint();
                    const orig = wrap.querySelector(`[data-fun-idea="${CSS.escape ? CSS.escape(idea.id) : idea.id}"] [data-fun-action="remove"]`);
                    if (orig && typeof orig.focus === 'function') orig.focus({ preventScroll: true });
                });
                confirmRow.append(promptText, yesBtn, noBtn);
                card.append(confirmRow);
            }

            // Actions row
            const actions = document.createElement('div');
            actions.className = 'ah-fun-actions';

            const offered = context !== 'plan-draft' && idea.state === 'offered';
            const saved = idea.state === 'saved';
            if ((offered || saved) && idea.can_plan && !u.planOpen) {
                const planText = idea.can_plan === 'ask' ? 'Ask to plan it' : 'Plan it';
                const planBtn = document.createElement('button');
                planBtn.type = 'button';
                planBtn.className = 'ah-fun-btn ah-fun-btn-primary';
                planBtn.dataset.funAction = 'plan';
                planBtn.textContent = planText;
                planBtn.setAttribute('aria-label', `${planText}: ${idea.title}`);
                planBtn.disabled = u.busy || u.planLoading || u.planSubmitting;
                planBtn.addEventListener('click', () => startPlan(idea));
                actions.append(planBtn);
            }
            if (offered && idea.mine) {
                const anotherBtn = document.createElement('button');
                anotherBtn.type = 'button';
                anotherBtn.className = 'ah-fun-btn ah-fun-btn-secondary';
                anotherBtn.dataset.funAction = 'another';
                anotherBtn.textContent = 'Another';
                anotherBtn.setAttribute('aria-label', `Another idea instead of ${idea.title}`);
                anotherBtn.disabled = u.busy;
                anotherBtn.addEventListener('click', () => runAnother(idea));
                actions.append(anotherBtn);
            }

            if (offered || (saved && context === 'offered' && u.savedHere)) {
                const declineBtn = document.createElement('button');
                declineBtn.type = 'button';
                declineBtn.className = 'ah-fun-btn ah-fun-btn-secondary';
                declineBtn.dataset.funAction = 'decline';
                declineBtn.textContent = 'Not for us';
                declineBtn.setAttribute('aria-label', `Not for us: ${idea.title}`);
                declineBtn.disabled = u.busy;
                declineBtn.addEventListener('click', () => runDecline(idea));
                actions.append(declineBtn);
            }

            if (offered) {
                const saveBtn = document.createElement('button');
                saveBtn.type = 'button';
                saveBtn.className = 'ah-fun-btn ah-fun-btn-quiet';
                saveBtn.dataset.funAction = 'save';
                saveBtn.textContent = 'Save';
                saveBtn.setAttribute('aria-label', `Save: ${idea.title}`);
                saveBtn.disabled = u.busy;
                saveBtn.addEventListener('click', () => runSave(idea));
                actions.append(saveBtn);
            }
            if (saved || idea.state === 'planned') {
                const doneBtn = document.createElement('button');
                doneBtn.type = 'button';
                doneBtn.className = 'ah-fun-btn ah-fun-btn-secondary';
                doneBtn.dataset.funAction = 'done';
                doneBtn.textContent = 'Done';
                doneBtn.setAttribute('aria-label', `Mark done: ${idea.title}`);
                doneBtn.disabled = u.busy;
                doneBtn.addEventListener('click', () => runDone(idea));
                actions.append(doneBtn);
            }
            if ((saved || idea.state === 'planned' || idea.state === 'done' || context === 'saved')
                    && canRemove(idea) && !u.confirmRemove) {
                const remBtn = document.createElement('button');
                remBtn.type = 'button';
                remBtn.className = 'ah-fun-btn ah-fun-btn-quiet';
                remBtn.dataset.funAction = 'remove';
                remBtn.textContent = 'Remove';
                remBtn.setAttribute('aria-label', `Remove: ${idea.title}`);
                remBtn.disabled = u.busy;
                remBtn.addEventListener('click', () => {
                    u.confirmRemove = true;
                    paint();
                    ideaCard(idea.id)?.querySelector('[data-fun-action="remove-confirm"]')?.focus({ preventScroll: true });
                });
                actions.append(remBtn);
            }

            if (actions.childElementCount) card.append(actions);
            return card;
        }

        function renderChipRow(labelText, options, currentValue, dataAttr, onPick, extraEl) {
            const groupWrap = document.createElement('div');
            groupWrap.className = 'ah-fun-chip-group';
            const lbl = document.createElement('span');
            lbl.className = 'ah-fun-group-label';
            lbl.textContent = labelText;
            const row = document.createElement('div');
            row.className = 'ah-fun-chips';
            row.setAttribute('role', 'group');
            row.setAttribute('aria-label', labelText);
            const buttons = [];
            const setSelected = val => {
                for (const b of buttons) {
                    b.setAttribute('aria-pressed', String(b.dataset[dataAttr] === val));
                }
            };
            for (const [val, text] of options) {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'ah-fun-chip';
                btn.dataset[dataAttr] = val;
                btn.setAttribute('aria-pressed', String(currentValue === val));
                btn.textContent = text;
                btn.addEventListener('click', () => {
                    setSelected(val);
                    onPick(val);
                });
                buttons.push(btn);
                row.append(btn);
            }
            if (extraEl) row.append(extraEl);
            groupWrap.append(lbl, row);
            groupWrap._setSelected = setSelected;
            return groupWrap;
        }

        function renderAskSection(ideas, openOffers) {
            const sec = document.createElement('section');
            sec.className = 'ah-fun-section';
            sec.dataset.funSection = 'ask';

            const form = document.createElement('form');
            form.className = 'ah-fun-ask';
            form.dataset.funAsk = '1';
            form.addEventListener('submit', e => {
                e.preventDefault();
                runAsk();
            });

            const dateInput = document.createElement('input');
            dateInput.type = 'date';
            dateInput.className = 'ah-fun-date-chip';
            dateInput.dataset.funWhenDate = '1';
            dateInput.setAttribute('aria-label', 'Choose a date');
            dateInput.value = state.ask.date;

            const whenRow = renderChipRow('When', WHEN_OPTIONS, state.ask.date ? '' : state.ask.when, 'funWhen', val => {
                state.ask.when = val;
                state.ask.date = '';
                dateInput.value = '';
            }, dateInput);
            const setDate = () => {
                state.ask.date = dateInput.value;
                state.ask.when = dateInput.value || 'now';
                whenRow._setSelected(state.ask.date ? '' : state.ask.when);
            };
            dateInput.addEventListener('input', setDate);
            dateInput.addEventListener('change', setDate);
            const lenRow = renderChipRow('How long', LENGTH_OPTIONS, state.ask.minutes, 'funMinutes', val => {
                state.ask.minutes = val;
            });
            const whereRow = renderChipRow('Where', WHERE_OPTIONS, state.ask.setting, 'funSetting', val => {
                state.ask.setting = val;
            });
            const whoRow = renderChipRow('Who', WHO_OPTIONS, state.ask.who, 'funWho', val => {
                state.ask.who = val;
            });

            const moodLabel = document.createElement('label');
            moodLabel.className = 'ah-fun-field ah-fun-mood-field';
            const moodSpan = document.createElement('span');
            moodSpan.textContent = 'What are you in the mood for?';
            const moodInput = document.createElement('input');
            moodInput.type = 'text';
            moodInput.dataset.funAbout = '1';
            moodInput.placeholder = 'Optional — crafts, outside, quiet…';
            moodInput.value = state.ask.about;
            moodInput.addEventListener('input', () => { state.ask.about = moodInput.value; });
            moodLabel.append(moodSpan, moodInput);

            const submitBtn = document.createElement('button');
            submitBtn.type = 'submit';
            submitBtn.className = 'ah-fun-btn ah-fun-btn-primary ah-fun-submit';
            submitBtn.dataset.funSubmit = '1';
            submitBtn.textContent = 'Get ideas';
            submitBtn.disabled = state.ask.loading;

            const statusEl = document.createElement('p');
            statusEl.className = 'ah-fun-ask-status' + (state.ask.isError ? ' is-error' : '');
            statusEl.dataset.funAskStatus = '1';
            statusEl.setAttribute('role', 'status');
            statusEl.textContent = state.ask.status || '';
            statusEl.hidden = !state.ask.status;

            form.append(whenRow, lenRow, whereRow, whoRow, moodLabel, submitBtn, statusEl);
            sec.append(form);

            if (state.web === false && isParentOrAdult()) {
                const webNote = document.createElement('p');
                webNote.className = 'ah-fun-web-note';
                webNote.textContent = 'Local events are off. Turn on web research in settings to include them.';
                sec.append(webNote);
            }

            if (ideas.length || openOffers.length) {
                const list = document.createElement('div');
                list.className = 'ah-fun-list';
                for (const idea of ideas) {
                    list.append(renderIdeaCard(idea, 'offered'));
                }
                for (const idea of openOffers) {
                    list.append(renderIdeaCard(idea, 'plan-draft'));
                }
                sec.append(list);

                const anyActive = state.ideas.some(x => x && !uiOf(x.id).declined);
                if (!anyActive && state.hasHadOffered) {
                    const moreBtn = document.createElement('button');
                    moreBtn.type = 'button';
                    moreBtn.className = 'ah-fun-btn ah-fun-btn-primary ah-fun-get-more';
                    moreBtn.dataset.funGetMore = '1';
                    moreBtn.textContent = 'Get ideas';
                    moreBtn.addEventListener('click', () => openFullScreen(moreBtn));
                    sec.append(moreBtn);
                }
            }

            return sec;
        }

        function renderOwnSection() {
            const sec = document.createElement('section');
            sec.className = 'ah-fun-section';
            sec.dataset.funSection = 'own';

            const head = document.createElement('h3');
            head.className = 'ah-fun-section-head';
            head.textContent = 'Add your own';
            sec.append(head);

            const form = document.createElement('form');
            form.className = 'ah-fun-own';
            form.dataset.funOwn = '1';
            form.addEventListener('submit', e => {
                e.preventDefault();
                runAddOwn();
            });

            const titleLabel = document.createElement('label');
            titleLabel.className = 'ah-fun-field';
            const titleSpan = document.createElement('span');
            titleSpan.textContent = 'Title';
            const titleInput = document.createElement('input');
            titleInput.type = 'text';
            titleInput.dataset.funOwnTitle = '1';
            titleInput.placeholder = 'Board game night, bike trail…';
            titleInput.maxLength = 160;
            titleInput.value = state.own.title;
            titleInput.addEventListener('input', () => { state.own.title = titleInput.value; });
            titleLabel.append(titleSpan, titleInput);

            const row = document.createElement('div');
            row.className = 'ah-fun-own-row';

            const kindLabel = document.createElement('label');
            kindLabel.className = 'ah-fun-field';
            const kindSpan = document.createElement('span');
            kindSpan.textContent = 'Kind';
            const kindSelect = document.createElement('select');
            kindSelect.dataset.funOwnKind = '1';
            for (const [val, label] of [['home', 'At home'], ['nearby', 'Nearby'], ['bigger', 'Bigger']]) {
                const opt = document.createElement('option');
                opt.value = val;
                opt.textContent = label;
                if (val === state.own.kind) opt.selected = true;
                kindSelect.append(opt);
            }
            kindSelect.value = state.own.kind;
            kindSelect.addEventListener('change', () => { state.own.kind = kindSelect.value; });
            kindLabel.append(kindSpan, kindSelect);

            const minsLabel = document.createElement('label');
            minsLabel.className = 'ah-fun-field';
            const minsSpan = document.createElement('span');
            minsSpan.textContent = 'Length';
            const minsSelect = document.createElement('select');
            minsSelect.dataset.funOwnMinutes = '1';
            for (const [val, label] of OWN_MINUTE_OPTIONS) {
                const opt = document.createElement('option');
                opt.value = String(val);
                opt.textContent = label;
                if (String(val) === String(state.own.minutes)) opt.selected = true;
                minsSelect.append(opt);
            }
            minsSelect.value = String(state.own.minutes);
            minsSelect.addEventListener('change', () => { state.own.minutes = minsSelect.value; });
            minsLabel.append(minsSpan, minsSelect);

            row.append(kindLabel, minsLabel);

            const submitBtn = document.createElement('button');
            submitBtn.type = 'submit';
            submitBtn.className = 'ah-fun-btn ah-fun-btn-secondary ah-fun-own-submit';
            submitBtn.dataset.funOwnSubmit = '1';
            submitBtn.textContent = 'Save';
            submitBtn.disabled = state.own.loading;

            const statusEl = document.createElement('p');
            statusEl.className = 'ah-fun-own-status' + (state.own.isError ? ' is-error' : '');
            statusEl.dataset.funOwnStatus = '1';
            statusEl.setAttribute('role', 'status');
            statusEl.textContent = state.own.status || '';
            statusEl.hidden = !state.own.status;

            form.append(titleLabel, row, submitBtn, statusEl);
            sec.append(form);
            return sec;
        }

        async function loadSettings() {
            if (!isCurrent() || mode !== 'full' || !isParent()) return;
            const seq = ++settingsSeq;
            const s = state.settings;
            s.loading = true;
            s.error = false;
            paint();
            try {
                const res = await fetch(`${apiPrefix()}api/settings`);
                if (!res || !res.ok) throw new Error('settings read failed');
                const data = await res.json();
                if (seq !== settingsSeq || !isCurrent()) return;
                if (!data || typeof data !== 'object') throw new Error('invalid settings payload');
                const rawCount = parseInt(data.fun_offers_per_week, 10);
                const perWeek = Number.isNaN(rawCount) ? 2 : Math.max(1, Math.min(7, rawCount));
                s.values = {
                    fun_offers_enabled: data.fun_offers_enabled !== false,
                    fun_offers_per_week: perWeek,
                    fun_memories_enabled: data.fun_memories_enabled !== false,
                };
                if (!s.perWeekDirty) s.perWeekDraft = String(perWeek);
                s.loaded = true;
                s.loading = false;
                s.error = false;
                paint();
            } catch (_) {
                if (seq !== settingsSeq || !isCurrent()) return;
                s.loading = false;
                s.error = true;
                paint();
            }
        }

        async function saveSetting(key, nextValue) {
            if (!isCurrent() || mode !== 'full' || !isParent()) return;
            const s = state.settings;
            if (s.saving[key]) return;
            const prevValue = s.values[key];
            s.values[key] = nextValue;
            if (key === 'fun_offers_per_week') {
                s.perWeekDraft = String(nextValue);
                s.perWeekDirty = false;
            }
            s.saving[key] = true;
            s.status = 'Saving…';
            s.isError = false;
            paint();
            try {
                const res = await fetch(`${apiPrefix()}api/settings`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ [key]: nextValue }),
                });
                const data = await readJsonSafe(res);
                if (!isCurrent()) return;
                if (!res.ok) throw new Error(errorDetail(data, "Couldn't save that setting."));
                s.status = 'Saved.';
                s.isError = false;
            } catch (err) {
                if (!isCurrent()) return;
                s.values[key] = prevValue;
                if (key === 'fun_offers_per_week') {
                    s.perWeekDraft = String(prevValue);
                    s.perWeekDirty = false;
                }
                s.status = err?.message || "Couldn't save that setting.";
                s.isError = true;
            } finally {
                if (!isCurrent()) return;
                s.saving[key] = false;
                paint();
            }
        }

        function renderSettingsSection() {
            const s = state.settings;
            const sec = document.createElement('section');
            sec.className = 'ah-fun-section ah-fun-settings-section';
            sec.dataset.funSection = 'settings';

            const head = document.createElement('h3');
            head.className = 'ah-fun-section-head';
            head.textContent = "Argyle's ideas";
            sec.append(head);

            if (s.loading && !s.loaded) {
                const p = document.createElement('p');
                p.className = 'ah-fun-section-empty';
                p.setAttribute('role', 'status');
                p.textContent = 'Loading settings…';
                sec.append(p);
                return sec;
            }

            if (s.error && !s.loaded) {
                const errBox = document.createElement('div');
                errBox.className = 'ah-fun-empty';
                const p = document.createElement('p');
                p.className = 'ah-fun-section-empty';
                p.setAttribute('role', 'status');
                p.textContent = "Couldn't load these settings";
                const retry = document.createElement('button');
                retry.type = 'button';
                retry.className = 'ah-fun-btn ah-fun-btn-secondary';
                retry.dataset.funSettingsRetry = '1';
                retry.textContent = 'Try again';
                retry.addEventListener('click', () => loadSettings());
                errBox.append(p, retry);
                sec.append(errBox);
                return sec;
            }

            const box = document.createElement('div');
            box.className = 'ah-fun-settings';

            const makeSwitch = (labelText, key) => {
                const lbl = document.createElement('label');
                lbl.className = 'ah-fun-toggle pwa-pencil-toggle';
                const span = document.createElement('span');
                span.textContent = labelText;
                const input = document.createElement('input');
                input.type = 'checkbox';
                input.setAttribute('role', 'switch');
                input.dataset.funSettingKey = key;
                input.checked = !!s.values[key];
                input.disabled = !!s.saving[key];
                input.addEventListener('change', () => saveSetting(key, input.checked));
                lbl.append(span, input);
                return lbl;
            };

            box.append(makeSwitch('Bring up ideas', 'fun_offers_enabled'));

            const numLabel = document.createElement('label');
            numLabel.className = 'ah-fun-field ah-fun-settings-number';
            const numSpan = document.createElement('span');
            numSpan.textContent = 'How many a week';
            const numInput = document.createElement('input');
            numInput.type = 'number';
            numInput.min = '1';
            numInput.max = '7';
            numInput.step = '1';
            numInput.inputMode = 'numeric';
            numInput.dataset.funSettingKey = 'fun_offers_per_week';
            numInput.setAttribute('aria-describedby', 'ah-fun-offers-help');
            numInput.value = s.perWeekDraft;
            numInput.disabled = !!s.saving.fun_offers_per_week;
            numInput.addEventListener('input', () => {
                s.perWeekDraft = numInput.value;
                s.perWeekDirty = true;
            });
            numInput.addEventListener('change', () => {
                const parsed = parseInt(numInput.value, 10);
                if (Number.isNaN(parsed)) {
                    s.perWeekDraft = String(s.values.fun_offers_per_week);
                    s.perWeekDirty = false;
                    paint();
                    return;
                }
                const clamped = Math.max(1, Math.min(7, parsed));
                if (clamped === s.values.fun_offers_per_week) {
                    s.perWeekDraft = String(clamped);
                    s.perWeekDirty = false;
                    paint();
                    return;
                }
                void saveSetting('fun_offers_per_week', clamped);
            });
            numLabel.append(numSpan, numInput);
            box.append(numLabel);

            const help = document.createElement('p');
            help.id = 'ah-fun-offers-help';
            help.className = 'ah-fun-settings-help';
            help.textContent = 'At most this many a week. Nothing on packed or hard days.';
            box.append(help);

            box.append(makeSwitch('Photo memories', 'fun_memories_enabled'));

            const statusEl = document.createElement('p');
            statusEl.className = 'ah-fun-settings-status' + (s.isError ? ' is-error' : '');
            statusEl.dataset.funSettingsStatus = '1';
            statusEl.setAttribute('role', 'status');
            statusEl.textContent = s.status || '';
            statusEl.hidden = !s.status;
            box.append(statusEl);

            sec.append(box);
            return sec;
        }

        function paint() {
            if (!isCurrent()) return;
            const active = document.activeElement;
            let focus = active === document.body ? disabledFocus : null;
            if (wrap.contains(active)) {
                const attr = active.getAttributeNames().find(name => name.startsWith('data-fun-'));
                if (attr) {
                    let selection = null;
                    if (active.tagName === 'TEXTAREA' || (active.tagName === 'INPUT'
                        && !['checkbox', 'radio', 'number', 'date', 'time'].includes(active.type))) {
                        try {
                            if (Number.isInteger(active.selectionStart)) {
                                selection = [active.selectionStart, active.selectionEnd, active.selectionDirection];
                            }
                        } catch (_) { selection = null; }
                    }
                    focus = {
                        attr,
                        value: active.getAttribute(attr),
                        id: active.closest('[data-fun-idea]')?.dataset.funIdea,
                        selection,
                    };
                }
            }
            disabledFocus = null;
            render();
            if (!focus) return;
            const scope = focus.id ? ideaCard(focus.id) : wrap;
            const target = scope && [...scope.querySelectorAll(`[${focus.attr}]`)]
                .find(control => control.getAttribute(focus.attr) === focus.value);
            if (target?.disabled) {
                // A disabled button cannot take focus. Restore it when it is usable again.
                disabledFocus = focus;
            } else if (target) {
                target.focus({ preventScroll: true });
                if (focus.selection) {
                    try { target.setSelectionRange(...focus.selection); } catch (_) { /* ignore */ }
                }
            } else if (focus.id) {
                focusIdeaById(focus.id);
            }
        }

        function render() {
            wrap.replaceChildren();
            syncBusyFlag();

            if (state.loading && !state.loaded) {
                if (mode === 'summary') wrap.dataset.noShowAll = '1';
                const p = document.createElement('p');
                p.className = 'ah-summary-empty';
                p.setAttribute('role', 'status');
                p.textContent = 'Loading ideas…';
                wrap.append(p);
                return;
            }

            if (state.error && !state.loaded) {
                if (mode === 'summary') wrap.dataset.noShowAll = '1';
                const errBox = document.createElement('div');
                errBox.className = 'ah-fun-empty';
                const p = document.createElement('p');
                p.className = 'ah-summary-empty';
                p.setAttribute('role', 'status');
                p.textContent = "Couldn't load ideas";
                const retry = document.createElement('button');
                retry.type = 'button';
                retry.className = 'ah-fun-btn ah-fun-btn-secondary';
                retry.dataset.funRetry = '1';
                retry.textContent = 'Try again';
                retry.addEventListener('click', () => load());
                errBox.append(p, retry);
                wrap.append(errBox);
                return;
            }

            if (state.missingIdeaNotice) {
                const notice = document.createElement('p');
                notice.className = 'ah-fun-notice';
                notice.setAttribute('role', 'status');
                notice.textContent = state.missingIdeaNotice;
                wrap.append(notice);
            }

            if (mode === 'summary') {
                const targetId = params.idea ? String(params.idea) : '';
                const targetInIdeas = targetId && state.ideas.find(x => x && x.id === targetId);
                const targetInSaved = targetId && !targetInIdeas && state.saved.find(x => x && x.id === targetId);
                const targetInPlanned = targetId && !targetInIdeas && !targetInSaved && state.planned.find(x => x && x.id === targetId);

                const showBatch = !!state.batch && (state.ideas.length > 0 || state.hasHadOffered);
                let items = [];
                let ctx = 'offered';
                if (showBatch) {
                    items = state.ideas.slice(0, 3);
                    if (targetInIdeas && !items.some(x => x.id === targetInIdeas.id)) {
                        items = [targetInIdeas, ...items.slice(0, 2)];
                    }
                    ctx = 'offered';
                } else {
                    items = state.saved.slice(0, 3);
                    ctx = 'saved';
                    if (targetInSaved && !items.some(x => x.id === targetInSaved.id)) {
                        items = [targetInSaved, ...items.slice(0, 2)];
                    } else if (targetInPlanned) {
                        items = [targetInPlanned, ...items.slice(0, 2)];
                    }
                }

                if (!items.length) {
                    wrap.dataset.noShowAll = '1';
                    const emptyBox = document.createElement('div');
                    emptyBox.className = 'ah-fun-empty';
                    const msg = document.createElement('p');
                    msg.className = 'ah-summary-empty';
                    msg.textContent = 'No saved ideas yet.';
                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = 'ah-fun-btn ah-fun-btn-primary';
                    btn.dataset.funGetMore = '1';
                    btn.textContent = 'Get ideas';
                    btn.addEventListener('click', () => openFullScreen(btn));
                    emptyBox.append(msg, btn);
                    wrap.append(emptyBox);
                    return;
                }

                delete wrap.dataset.noShowAll;
                const head = document.createElement('h3');
                head.className = 'ah-summary-head';
                head.textContent = showBatch ? 'Something fun' : 'Saved ideas';
                wrap.append(head);

                const list = document.createElement('div');
                list.className = 'ah-fun-list';
                for (const idea of items) {
                    const itemCtx = (targetInPlanned && idea.id === targetInPlanned.id) ? 'planned' : ctx;
                    list.append(renderIdeaCard(idea, itemCtx));
                }
                wrap.append(list);

                if (showBatch && !items.some(x => x && !uiOf(x.id).declined)) {
                    const moreBtn = document.createElement('button');
                    moreBtn.type = 'button';
                    moreBtn.className = 'ah-fun-btn ah-fun-btn-primary ah-fun-get-more';
                    moreBtn.dataset.funGetMore = '1';
                    moreBtn.textContent = 'Get ideas';
                    moreBtn.addEventListener('click', () => openFullScreen(moreBtn));
                    wrap.append(moreBtn);
                }
                return;
            }

            const shown = new Set();
            const takeUnshown = items => items.filter(idea => {
                if (shown.has(idea.id)) return false;
                shown.add(idea.id);
                return true;
            });
            // Keep an in-progress plan reachable if a new ask replaced its offer.
            const ideas = takeUnshown(state.ideas.slice(0, 3));
            const openOffers = [...state.ui.values()]
                .filter(u => (u.planOpen || u.planLoading) && u.planIdea?.state === 'offered')
                .map(u => u.planIdea)
                .filter(idea => !state.saved.some(item => item.id === idea.id)
                    && !state.planned.some(item => item.id === idea.id));
            wrap.append(renderAskSection(ideas, takeUnshown(openOffers)));

            const saved = takeUnshown(state.saved);
            const savedSec = document.createElement('section');
            savedSec.className = 'ah-fun-section';
            savedSec.dataset.funSection = 'saved';
            const savedHead = document.createElement('h3');
            savedHead.className = 'ah-fun-section-head';
            savedHead.textContent = 'Saved';
            savedSec.append(savedHead);
            if (saved.length) {
                const list = document.createElement('div');
                list.className = 'ah-fun-list';
                for (const idea of saved) list.append(renderIdeaCard(idea, 'saved'));
                savedSec.append(list);
            } else {
                const empty = document.createElement('p');
                empty.className = 'ah-fun-section-empty';
                empty.textContent = state.saved.length ? 'Your saved ideas are shown above.' : 'No saved ideas yet.';
                savedSec.append(empty);
            }
            wrap.append(savedSec);

            const planned = takeUnshown(state.planned);
            const plannedSec = document.createElement('section');
            plannedSec.className = 'ah-fun-section';
            plannedSec.dataset.funSection = 'planned';
            const plannedHead = document.createElement('h3');
            plannedHead.className = 'ah-fun-section-head';
            plannedHead.textContent = 'Planned';
            plannedSec.append(plannedHead);
            if (planned.length) {
                const list = document.createElement('div');
                list.className = 'ah-fun-list';
                for (const idea of planned) list.append(renderIdeaCard(idea, 'planned'));
                plannedSec.append(list);
            } else {
                const empty = document.createElement('p');
                empty.className = 'ah-fun-section-empty';
                empty.textContent = state.planned.length ? 'Your plans are shown above.' : 'Nothing planned yet.';
                plannedSec.append(empty);
            }
            wrap.append(plannedSec);

            wrap.append(renderOwnSection());
            if (isParent()) wrap.append(renderSettingsSection());
        }

        async function load() {
            if (!isCurrent()) return;
            const seq = ++loadSeq;
            state.loading = true;
            state.error = false;
            paint();
            const url = state.batch
                ? `${apiPrefix()}api/fun?batch=${encodeURIComponent(state.batch)}`
                : `${apiPrefix()}api/fun`;
            try {
                const res = await fetch(url);
                if (!res || !res.ok) throw new Error('fun read failed');
                const data = await res.json();
                if (seq !== loadSeq || !isCurrent()) return;
                if (!data || typeof data !== 'object') throw new Error('invalid payload');
                state.loading = false;
                state.loaded = true;
                state.error = false;
                state.ideas = Array.isArray(data.ideas) ? data.ideas : [];
                state.saved = Array.isArray(data.saved) ? data.saved : [];
                state.planned = Array.isArray(data.planned) ? data.planned : [];
                state.web = data.web !== false;
                state.hasHadOffered = state.ideas.length > 0;
                state.missingIdeaNotice = '';

                let targetIdea = null;
                if (params.idea) {
                    targetIdea = findIdeaInAll(String(params.idea));
                    if (!targetIdea) state.missingIdeaNotice = 'That idea is gone.';
                }
                paint();
                const autoPlan = !opts?.fromSuggestion && targetIdea
                    && !(targetIdea.state === 'offered' && !targetIdea.mine);
                if (autoPlan && !state.autoPlanTriggered) {
                    state.autoPlanTriggered = true;
                    void startPlan(targetIdea);
                }
            } catch (_) {
                if (seq !== loadSeq || !isCurrent()) return;
                state.loading = false;
                state.error = true;
                paint();
            }
        }

        void load();
        if (mode === 'full' && isParent()) void loadSettings();

        return () => {
            if (restored) return;
            restored = true;
            wrap.remove();
        };
    }

    function buildNoteSurface(host, suggestion, opts = {}) {
        if (!host || !suggestion || typeof suggestion !== 'object') return null;
        const owner = memberId();
        let restored = false;
        let submitting = false;
        let reply = '';
        let error = '';

        const wrap = document.createElement('section');
        wrap.className = 'ah-summary ah-summary-fun ah-fun-note-card';
        wrap.dataset.noShowAll = '1';
        wrap.dataset.funNote = suggestion.kind || '';
        if (suggestion.id) wrap.dataset.suggestionId = String(suggestion.id);
        host.append(wrap);

        const isCurrent = () => !restored && owner === memberId() && host.isConnected;
        const kind = String(suggestion.kind || '');

        function renderMemory() {
            const imgUrl = safeNoteImageUrl(suggestion.image);
            if (imgUrl) {
                const media = document.createElement('div');
                media.className = 'ah-fun-memory-media';
                media.hidden = true;
                const img = document.createElement('img');
                img.className = 'ah-fun-memory-photo';
                img.alt = suggestion.title ? String(suggestion.title) : '';
                img.addEventListener('load', () => {
                    if (isCurrent() && img.parentNode === media) media.hidden = false;
                });
                img.addEventListener('error', () => {
                    if (media.parentNode) media.remove();
                });
                media.append(img);
                wrap.append(media);
                img.src = imgUrl;
                if (img.complete && img.naturalWidth > 0) media.hidden = false;
            }
            const body = document.createElement('div');
            body.className = 'ah-fun-note-body';
            if (suggestion.title) {
                const title = document.createElement('h3');
                title.className = 'ah-fun-note-title';
                title.textContent = String(suggestion.title);
                body.append(title);
            }
            const text = typeof suggestion.text === 'string' ? suggestion.text.trim() : '';
            if (text) {
                const p = document.createElement('p');
                p.className = 'ah-fun-note-text';
                p.textContent = text;
                body.append(p);
            }
            const open = suggestion.open && typeof suggestion.open === 'object' ? suggestion.open : null;
            if (open && open.channel_id) {
                const actions = document.createElement('div');
                actions.className = 'ah-fun-actions';
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'ah-fun-btn ah-fun-btn-secondary ah-fun-note-action';
                btn.dataset.funNoteOpen = '1';
                btn.textContent = 'Open the chat';
                btn.addEventListener('click', () => {
                    if (!isCurrent()) return;
                    const chId = open.channel_id;
                    const msgId = open.message_id || null;
                    if (typeof opts?.openChannel === 'function') {
                        opts.openChannel(chId, null, msgId);
                        return;
                    }
                    if (window.PwaHome?.isOpen?.()) window.PwaHome.openFullApp('messages');
                    if (typeof openChannel === 'function') openChannel(chId, null, msgId);
                });
                actions.append(btn);
                body.append(actions);
            }
            if (body.childElementCount) wrap.append(body);
        }

        function renderCelebration() {
            const body = document.createElement('div');
            body.className = 'ah-fun-note-body ah-fun-celebration-body';
            if (suggestion.title) {
                const title = document.createElement('h3');
                title.className = 'ah-fun-note-title';
                title.textContent = String(suggestion.title);
                body.append(title);
            }
            const text = typeof suggestion.text === 'string' ? suggestion.text.trim() : '';
            if (text) {
                const p = document.createElement('p');
                p.className = 'ah-fun-note-text';
                p.textContent = text;
                body.append(p);
            }
            if (body.childElementCount) wrap.append(body);
        }

        async function submitAnswer(choiceId) {
            if (!isCurrent() || submitting || reply) return;
            const rawId = String(suggestion.id || '');
            const ideaId = rawId.startsWith('after:') ? rawId.slice(6) : rawId;
            submitting = true;
            error = '';
            wrap.dataset.funBusy = '1';
            renderFollowup();
            try {
                const res = await fetch(`${apiPrefix()}api/fun/${encodeURIComponent(ideaId)}/after`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ answer: choiceId }),
                });
                const data = await readJsonSafe(res);
                if (res.ok && typeof opts?.onAnswered === 'function') opts.onAnswered(suggestion, choiceId);
                if (!isCurrent()) return;
                if (!res.ok) throw new Error(errorDetail(data, "Couldn't save your answer."));
                reply = AFTER_REPLIES[choiceId] || 'Thanks.';
                error = '';
            } catch (err) {
                if (!isCurrent()) return;
                error = err?.message || "Couldn't save your answer.";
            } finally {
                submitting = false;
                delete wrap.dataset.funBusy;
                if (isCurrent()) {
                    renderFollowup();
                    wrap.dispatchEvent(new CustomEvent('pwa-fun-idle', { bubbles: true }));
                }
            }
        }

        function renderFollowup() {
            wrap.replaceChildren();
            const body = document.createElement('div');
            body.className = 'ah-fun-note-body ah-fun-followup-body';
            if (reply) {
                const status = document.createElement('p');
                status.className = 'ah-fun-note-reply';
                status.setAttribute('role', 'status');
                status.textContent = reply;
                body.append(status);
                wrap.append(body);
                return;
            }
            const text = typeof suggestion.text === 'string' ? suggestion.text.trim() : '';
            if (text) {
                const p = document.createElement('p');
                p.className = 'ah-fun-note-text';
                p.textContent = text;
                body.append(p);
            }
            if (error) {
                const errEl = document.createElement('p');
                errEl.className = 'ah-fun-error';
                errEl.setAttribute('role', 'alert');
                errEl.textContent = error;
                body.append(errEl);
            }
            const choices = Array.isArray(suggestion.choices) ? suggestion.choices : [];
            if (choices.length) {
                const row = document.createElement('div');
                row.className = 'ah-fun-followup-choices';
                for (const choice of choices) {
                    if (!choice || !choice.id) continue;
                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = 'ah-fun-btn ah-fun-btn-secondary ah-fun-choice-btn';
                    btn.dataset.funChoice = String(choice.id);
                    btn.textContent = String(choice.label || choice.id);
                    btn.disabled = submitting;
                    btn.addEventListener('click', () => submitAnswer(String(choice.id)));
                    row.append(btn);
                }
                body.append(row);
            }
            wrap.append(body);
        }

        if (kind === 'memory') {
            renderMemory();
        } else if (kind === 'followup') {
            renderFollowup();
        } else {
            renderCelebration();
        }

        return () => {
            if (restored) return;
            restored = true;
            wrap.remove();
        };
    }

    function closeSheet() {
        const cur = activeSheet;
        if (!cur) return;
        activeSheet = null;
        window.removeEventListener('keydown', cur.onKeyDown);
        if (typeof cur.restore === 'function') {
            try { cur.restore(); } catch (_) { /* ignore */ }
        }
        cur.overlay?.remove();
        const opener = cur.opener;
        if (opener && opener !== document.body && opener.isConnected && typeof opener.focus === 'function') {
            try { opener.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
        }
    }

    function openSheet(params = {}, openerEl = null) {
        if (!isAudienceAllowed()) return null;
        const opener = openerEl || document.activeElement;
        if (activeSheet) closeSheet();

        const overlay = document.createElement('div');
        overlay.id = 'pwa-fun-overlay';
        overlay.className = 'pwa-sheet-overlay fixed inset-0 z-[400] bg-black/70 flex items-end sm:items-center justify-center p-4';

        const sheet = document.createElement('div');
        sheet.className = 'pwa-sheet w-full max-w-sm bg-gray-900 border border-gray-700 rounded-2xl shadow-2xl p-5 max-h-[85dvh] overflow-y-auto';
        sheet.setAttribute('role', 'dialog');
        sheet.setAttribute('aria-modal', 'true');
        sheet.setAttribute('aria-label', 'Something fun');
        if (typeof pwaIsAdult === 'function' && pwaIsAdult()) {
            sheet.setAttribute('data-pwa-skin', '');
        }

        const header = document.createElement('div');
        header.className = 'ah-fun-sheet-head';
        const title = document.createElement('h2');
        title.className = 'ah-fun-sheet-title';
        title.tabIndex = -1;
        title.textContent = 'Something fun';
        const closeBtn = document.createElement('button');
        closeBtn.type = 'button';
        closeBtn.className = 'pwa-sheet-close';
        closeBtn.setAttribute('aria-label', 'Close Something fun');
        closeBtn.textContent = '\u00d7';
        closeBtn.addEventListener('click', closeSheet);
        header.append(title, closeBtn);

        const body = document.createElement('div');
        body.id = 'pwa-fun-body';
        sheet.append(header, body);
        overlay.append(sheet);

        overlay.addEventListener('click', e => {
            if (e.target === overlay) closeSheet();
        });

        const onKeyDown = e => {
            if (e.key === 'Escape') {
                e.preventDefault();
                closeSheet();
            }
        };
        window.addEventListener('keydown', onKeyDown);

        document.body.append(overlay);
        const restore = buildFunSurface(body, params || {}, 'full');
        activeSheet = { overlay, opener, restore, onKeyDown };

        if (typeof title.focus === 'function') {
            try { title.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
        }
        return closeSheet;
    }

    window.PwaFun = {
        summary: (host, params, opts) => buildFunSurface(host, params || {}, 'summary', opts),
        mount: (host, params, opts) => buildFunSurface(host, params || {}, 'full', opts),
        note: buildNoteSurface,
        open: openSheet,
        close: closeSheet,
    };
    window.pwaFunOpen = openSheet;
    window.pwaFunClose = closeSheet;
})();
