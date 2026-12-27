/* The catalog borrows the phone's builders and nodes, never their HTML. */
(() => {
    'use strict';
    if (!window.PwaCards) return;
    let adoption = null;
    let preparing = 0;
    const rendering = new Set();
    const mutate = fn => window.Alpine ? window.Alpine.mutateDom(fn) : fn();
    const allowed = view => typeof pwaIsAdult === 'function' && pwaIsAdult()
        && currentMemberRole() !== 'child' && typeof pwaAllowed === 'function' && pwaAllowed(view);
    // My Day belongs to parents/adults even while its tab is hidden on home.
    const personalDayAllowed = () => allowed('myday') || (typeof pwaIsAdult === 'function' && pwaIsAdult()
        && ['parent', 'adult'].includes(currentMemberRole()));

    // A rebuild may replace its whole dated pane. Lend it back for that paint,
    // then borrow the fresh builder node, with its fresh original position.
    function release(a) {
        if (!a.node) return;
        mutate(() => {
            if (a.next?.parentNode === a.parent) a.parent.insertBefore(a.node, a.next);
            else a.parent.append(a.node);
        });
        a.node = null;
    }
    function take(a) {
        // An async date read can settle after the synchronous paint already
        // lent us a node. Keep that loan until render() releases it; finding
        // again could borrow the loading wrapper around an already-held day
        // and overwrite the only record of where that day belongs.
        if (a !== adoption || a.owner !== selectedMemberId || a.node) return;
        const node = a.find();
        if (!node || !node.parentNode || a.host.contains(node)) return;
        a.node = node; a.parent = node.parentNode; a.next = node.nextSibling;
        mutate(() => a.host.append(node));
    }
    function borrow(group, host, find, pending = false) {
        if (!find() && !pending) return null;
        const a = {group, host, originHost: host, find, owner:selectedMemberId, node:null};
        adoption = a;
        take(a);
        let restored = false;
        return () => {
            if (restored) return;
            restored = true;
            a.observer?.disconnect();
            release(a);
            if (adoption === a) adoption = null;
        };
    }
    function finishBorrow(host, result, repaint, ready = () => true) {
        const a = adoption;
        if (!result?.then) return;
        const finish = () => {
            if (adoption !== a || a.owner !== selectedMemberId || a.originHost !== host) return;
            if (repaint) PwaCardMounts.render(a.group, repaint);
            take(a);
            if (!a.node && !ready()) {
                // Date selection can join a read already in flight and return
                // before it paints. Judge emptiness from that paint (or its
                // error surface), never from the previous date's brief.
                if (!a.observer) {
                    a.observer = new MutationObserver(finish);
                    a.observer.observe(document.getElementById('myday-content'), {childList:true, subtree:true});
                }
                return;
            }
            a.observer?.disconnect();
            a.observer = null;
            if (!a.node) host.dispatchEvent(new CustomEvent('pwa-card-empty'));
        };
        result.then(finish).catch(finish);
    }
    window.PwaCardMounts = {
        get preparing() { return preparing > 0; },
        selectDate(value) { return pwaBriefSelectDate(dateOf(value)); },
        openDrive(params) {
            const row = driveRow(params);
            if (!row) return false;
            new Function(row.primary)();
            return true;
        },
        render(group, paint) {
            if (rendering.has(group)) return paint();
            const a = adoption?.group === group ? adoption : null;
            rendering.add(group);
            if (a) release(a);
            try { return paint(); }
            finally { rendering.delete(group); if (a) take(a); }
        },
        retarget(fromHost, toHost) {
            if (!adoption || !toHost || adoption.owner !== selectedMemberId) return false;
            if (fromHost && adoption.host !== fromHost) return false;
            adoption.host = toHost;
            return true;
        },
        owns(host) {
            return !!(adoption && host && adoption.host === host && adoption.owner === selectedMemberId);
        },
    };
    function prepare(view, paint) {
        preparing++;
        try {
            // This is the normal tab path, underneath the home overlay. Its
            // readers and permission checks remain the owners of the data.
            if (typeof setView === 'function') setView(view, null, {keepHome:true});
            return paint();
        } finally { preparing--; }
    }
    const nowDate = () => (typeof pwaNow === 'function' ? pwaNow() : new Date());
    const apiPrefix = () => (typeof apiBase === 'string' ? apiBase : '');
    const esc = value => (typeof mfEscape === 'function'
        ? mfEscape(value)
        : String(value == null ? '' : value)
            .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
            .replaceAll('"', '&quot;').replaceAll("'", '&#39;'));
    const jsLit = value => JSON.stringify(String(value == null ? '' : value))
        .replaceAll('<', '\\u003c').replaceAll('>', '\\u003e').replaceAll('&', '\\u0026')
        .replaceAll('\u2028', '\\u2028').replaceAll('\u2029', '\\u2029');

    function dateOf(value) {
        if (!value || value === 'today') return todayStr();
        if (value === 'tomorrow') {
            const date = new Date(todayStr() + 'T12:00:00'); date.setDate(date.getDate() + 1);
            return date.getFullYear() + '-' + String(date.getMonth() + 1).padStart(2, '0')
                + '-' + String(date.getDate()).padStart(2, '0');
        }
        if (typeof pwaCardWeekday === 'function') {
            const wd = pwaCardWeekday(value, new Date(todayStr() + 'T12:00:00'));
            if (wd) return wd;
        }
        return value;
    }

    function formatClockTime(value) {
        if (!value) return '';
        const clockOpts = { use24h: typeof use24h !== 'undefined' && !!use24h };
        if (typeof pwaClockSuffix === 'function') return pwaClockSuffix(value, clockOpts);
        if (typeof formatTime === 'function') return formatTime(value);
        return '';
    }

    function formatHeadingDate(dateStr) {
        const d = new Date(dateStr + 'T12:00:00');
        if (!Number.isFinite(d.getTime())) return String(dateStr || '');
        return d.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' });
    }

    function formatHandsOn(mins) {
        const n = Number(mins);
        if (!Number.isFinite(n) || n <= 0) return '';
        const whole = Math.round(n);
        if (whole < 60) return `${whole} min hands-on`;
        const h = Math.floor(whole / 60), m = whole % 60;
        return m ? `${h} hr ${m} min hands-on` : `${h} hr hands-on`;
    }

    function safeHttpUrl(value) {
        if (typeof value !== 'string') return '';
        const trimmed = value.trim();
        return /^https?:\/\/\S+$/i.test(trimmed) ? trimmed : '';
    }

    function safeImageUrl(value) {
        if (typeof value !== 'string') return '';
        const trimmed = value.trim();
        if (!trimmed || /^\s*(javascript|vbscript):/i.test(trimmed)) return '';
        if (/^(https?:\/\/|data:image\/)/i.test(trimmed)) return trimmed;
        if (trimmed.startsWith('/') || trimmed.startsWith('\\') || trimmed.includes('\\') || /^[a-z][a-z0-9+.-]*:/i.test(trimmed)) return '';
        return apiPrefix() + trimmed;
    }

    function splitDayRows(rows, isToday, clock) {
        const list = Array.isArray(rows) ? rows : [];
        if (!isToday) return { earlier: [], upcoming: list.slice() };
        const earlier = [], upcoming = [];
        for (const row of list) {
            const endMs = new Date(row.end || row.start).getTime();
            const isPast = !row.allDay
                && row.state !== 'active'
                && (['past', 'completed', 'done'].includes(row.state)
                    || (Number.isFinite(endMs) && endMs < clock));
            if (isPast) earlier.push(row);
            else upcoming.push(row);
        }
        return { earlier, upcoming };
    }

    function dayRowStateText(row, clock) {
        const endMs = new Date(row.end || row.start).getTime();
        const isPast = !row.allDay && row.state !== 'active'
            && (['past', 'completed', 'done'].includes(row.state) || (Number.isFinite(endMs) && endMs < clock));
        if (row.kind === 'drive') {
            if (row.state === 'completed') return 'Completed';
            if (row.state === 'active') return 'Driving';
            if (isPast) return 'Past';
            return /^arrive/i.test(row.timeLabel || '') ? 'Arrive' : 'Leave';
        }
        if (row.state === 'done') return 'Done';
        if (isPast) return 'Past';
        return '';
    }

    function renderDaySummaryRow(row, clock, rowIndex = -1, sourceIndex = -1) {
        const endMs = new Date(row.end || row.start).getTime();
        const isPast = !row.allDay && row.state !== 'active'
            && (['past', 'completed', 'done'].includes(row.state) || (Number.isFinite(endMs) && endMs < clock));
        const timeLabelMatch = row.kind === 'drive' && /^(?:Leave at|Arrive by)\s+(.+)$/i.exec(row.timeLabel || '');
        const time = row.allDay ? 'All day' : (timeLabelMatch ? timeLabelMatch[1] : formatClockTime(row.start));
        const placeShort = row.place ? row.place.split(',')[0].trim() : '';
        const metaParts = [];
        if (placeShort && placeShort !== row.title && !(row.meta || '').includes(placeShort)) metaParts.push(esc(placeShort));
        if (row.meta) metaParts.push(esc(row.meta));
        const state = dayRowStateText(row, clock);
        const extras = row.late > 0 ? `<p class="pwa-warning">Arriving ${Number(row.late)}m late</p>` : '';
        const rowIdxAttr = rowIndex >= 0 ? ` data-day-row="${rowIndex}"` : '';
        const sourceIdxAttr = sourceIndex >= 0 ? ` data-source-row="${sourceIndex}"` : '';
        const attrs = `data-kind="${esc(row.kind)}" data-start="${esc(row.start || '')}" data-end="${esc(row.end || '')}" data-state="${esc(row.state || (isPast ? 'past' : 'upcoming'))}"${rowIdxAttr}${sourceIdxAttr}`;
        const action = row.interactive === false ? '' : (row.primary || (row.tapAction ? 'void 0' : ''));
        return pwaAgendaRow({
            time,
            title: row.title,
            meta: metaParts.join(' · '),
            extras,
            action,
            state,
            attrs,
            cls: row.kind === 'drive' ? 'pwa-leg-row' : 'pwa-event-row',
        });
    }

    const DAY_SUMMARY_CAP = 4;
    const MYDAY_TAP_WAIT_MS = 1500;

    function myDayRowContainers(date) {
        const out = [];
        const myday = document.getElementById('myday-content');
        if (myday) {
            const sched = myday.querySelector('.pwa-brief-schedule');
            if (!sched || !sched.dataset.date || sched.dataset.date === date) out.push(myday);
        }
        if (typeof currentDates !== 'undefined' && Array.isArray(currentDates)) {
            const idx = currentDates.indexOf(date);
            const pane = idx >= 0 ? document.getElementById(`pane-${idx}`) : null;
            if (pane && !out.some(c => c === pane || c.contains(pane))) out.push(pane);
        }
        return out;
    }

    function driveLateMins(el) {
        if (!el) return 0;
        const fromData = Number(el.dataset?.late);
        if (Number.isFinite(fromData) && fromData > 0) return Math.round(fromData);
        const warn = el.querySelector?.('.pwa-warning')?.textContent || '';
        const m = /\b(\d+)\s*m(?:in)?\s+late\b/i.exec(warn);
        return m ? Number(m[1]) : 0;
    }

    function isReturnHomeDriveLeg(elLeg, evId) {
        if (!elLeg) return false;
        return elLeg.startsWith('final_') || (!!evId && elLeg === `route_${evId}_1`);
    }

    function findMyDayDriveElements(row, date) {
        const containers = myDayRowContainers(date);
        const all = [];
        for (const container of containers) {
            for (const el of container.querySelectorAll('[data-kind="drive"]')) all.push(el);
        }
        const onDate = el => {
            if (!date) return true;
            const s = (el.dataset.start || '').slice(0, 10);
            if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return true;
            if (s === date) return true;
            const e = (el.dataset.end || '').slice(0, 10);
            return /^\d{4}-\d{2}-\d{2}$/.test(e) && s <= date && e >= date;
        };
        const dated = all.filter(onDate);
        const baseId = id => String(id || '').replace(/_(dropoff|pickup)$/, '');
        const legId = row.leg_id ? String(row.leg_id) : (row.legId ? String(row.legId) : '');
        const eventId = row.event_id ? String(row.event_id) : (row.eventId ? String(row.eventId) : '');
        if (legId) {
            const byLeg = dated.filter(el => el.dataset.legId === legId);
            if (byLeg.length) return byLeg;
            return dated.filter(el => el.dataset.eventId === legId
                && !isReturnHomeDriveLeg(el.dataset.legId || '', legId));
        }
        if (!eventId) return [];
        const byEvent = dated.filter(el => el.dataset.eventId === eventId
            && !isReturnHomeDriveLeg(el.dataset.legId || '', eventId));
        if (byEvent.length) return byEvent;
        const eventBase = baseId(eventId);
        return dated.filter(el => baseId(el.dataset.eventId) === eventBase
            && !isReturnHomeDriveLeg(el.dataset.legId || '', el.dataset.eventId || ''));
    }

    function myDayDriveOverlay(row, date) {
        const matches = findMyDayDriveElements(row, date);
        if (!matches.length) return null;
        const states = matches.map(el => el.dataset.state || '');
        let state = '';
        if (states.includes('active')) state = 'active';
        else if (states.every(s => s === 'completed')) state = 'completed';
        else if (states.includes('upcoming')) state = 'upcoming';
        else if (states.includes('past')) state = 'past';
        const late = Math.max(0, ...matches.map(driveLateMins));
        return { state, late };
    }

    function findMyDayRowAction(kind, row, date) {
        if (kind === 'drive') {
            const matches = findMyDayDriveElements(row, date);
            if (!matches.length) return '';
            if (matches.every(el => el.dataset.state === 'completed')) return '';
            const active = matches.filter(el => el.dataset.state !== 'completed' && el.dataset.primary);
            const hit = active.find(el => el.dataset.state === 'active') || active[0];
            return hit ? hit.dataset.primary : '';
        }
        const containers = myDayRowContainers(date);
        const rows = [];
        for (const container of containers) {
            for (const el of container.querySelectorAll(`[data-kind="${kind}"]`)) {
                if (el.dataset.primary) rows.push(el);
            }
        }
        const baseId = id => String(id || '').replace(/_(dropoff|pickup)$/, '');
        const onDate = el => {
            if (!date) return true;
            const s = (el.dataset.start || '').slice(0, 10);
            if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return true;
            if (s === date) return true;
            const e = (el.dataset.end || '').slice(0, 10);
            return /^\d{4}-\d{2}-\d{2}$/.test(e) && s <= date && e >= date;
        };
        if (kind === 'event' || kind === 'ride') {
            const eventId = row.event_id ? String(row.event_id) : '';
            if (!eventId) return '';
            const eventBase = baseId(eventId);
            const start = row.start ? String(row.start) : '';
            const dated = rows.filter(onDate);
            const byExact = dated.filter(el => el.dataset.eventId === eventId);
            const byBase = dated.filter(el => baseId(el.dataset.eventId) === eventBase);
            const pick = list => (start && list.find(el => el.dataset.start === start))
                || (date && list.find(el => (el.dataset.start || '').slice(0, 10) === date))
                || list[0];
            const hit = pick(byExact) || pick(byBase);
            return hit ? hit.dataset.primary : '';
        }
        if (kind === 'session') {
            const progId = row.ref?.type === 'program' && row.ref.id ? String(row.ref.id) : '';
            if (!progId) return '';
            const dated = rows.filter(onDate);
            const eventId = row.event_id ? String(row.event_id) : '';
            const start = row.start ? String(row.start) : '';
            const matchesProg = el => el.dataset.mydayProgram === progId || el.dataset.programId === progId;
            const hit = (eventId && dated.find(el => el.dataset.eventId === eventId))
                || (start && dated.find(el => matchesProg(el) && el.dataset.start === start))
                || dated.find(matchesProg);
            if (hit) return hit.dataset.primary;
            if (typeof practiceWindows !== 'undefined' && Array.isArray(practiceWindows)
                && typeof sessionKey === 'function' && typeof openSessionSheet === 'function') {
                const win = (eventId && practiceWindows.find(w => w && w.id != null && String(w.id) === eventId
                        && (!w.date || !date || w.date === date)))
                    || practiceWindows.find(w => w && String(w.program_id) === progId && w.date === date
                        && (!start || !w.time_start || start.includes('T' + w.time_start)));
                if (win) return `openSessionSheet(${jsLit(sessionKey(win))})`;
            }
            return '';
        }
        return '';
    }

    function mapDayRow(row, { family = false, isToday = false, date = '', range = false } = {}) {
        const mapped = {
            ...row,
            allDay: !!row.all_day,
            eventId: row.event_id || '',
            legId: row.leg_id || '',
            timeLabel: row.time_label || '',
            state: row.state || '',
            ref: row.ref || null,
            names: Array.isArray(row.names) ? row.names : [],
            primary: '',
            tapAction: false,
            interactive: !family,
        };
        if (family) return mapped;
        if (range) {
            if ((row.kind === 'event' || row.kind === 'ride') && row.event_id && typeof openEventThread === 'function') {
                mapped.primary = `openEventThread(${jsLit(row.event_id)}, ${jsLit(row.title || '')}, ${jsLit(row.end || '')})`;
            }
            return mapped;
        }
        if (row.kind === 'routine') {
            if (!isToday || !(row.ref?.type === 'routine' && row.ref.id)) {
                mapped.interactive = false;
                return mapped;
            }
            mapped.tapAction = true;
            return mapped;
        }
        if (row.kind === 'session') {
            if (!(row.ref?.type === 'program' && row.ref.id)) {
                mapped.interactive = false;
                return mapped;
            }
            mapped.tapAction = true;
            return mapped;
        }
        if (row.kind === 'drive') {
            const overlay = myDayDriveOverlay(row, date);
            if (overlay) {
                if (overlay.state) mapped.state = overlay.state;
                if (overlay.late > 0) mapped.late = overlay.late;
            }
            if (mapped.state === 'completed' || mapped.state === 'done') {
                mapped.interactive = false;
                return mapped;
            }
            mapped.tapAction = true;
            return mapped;
        }
        if (row.kind === 'event' || row.kind === 'ride' || row.kind === 'task') {
            mapped.tapAction = true;
            return mapped;
        }
        mapped.interactive = false;
        return mapped;
    }

    // Reuse the app's first read. The card owns only its wait and its cleanup.
    function waitForSchedule(host, text, mount) {
        if (typeof window.pwaScheduleReady !== 'function') return null;
        const owner = selectedMemberId, view = currentView;
        let restored = false, finished = false, restoreCard = null;
        const current = () => !restored && owner === selectedMemberId && view === currentView
            && host.isConnected && allowed('family');
        const status = document.createElement('p');
        status.className = 'ah-summary-empty';
        status.setAttribute('role', 'status');
        status.textContent = text;
        host.append(status);
        const finish = ready => {
            if (finished) return;
            finished = true;
            clearTimeout(timer);
            status.remove();
            if (!current()) return;
            if (ready && typeof scheduleData !== 'undefined' && scheduleData) restoreCard = mount();
            if (!restoreCard) host.dispatchEvent(new CustomEvent('pwa-card-empty'));
        };
        const timer = setTimeout(() => finish(false), 20000);
        try { Promise.resolve(window.pwaScheduleReady()).then(finish, () => finish(false)); }
        catch (_) { finish(false); }
        return () => {
            restored = true;
            clearTimeout(timer);
            status.remove();
            restoreCard?.();
        };
    }

    function summaryDay(host, params, full = false) {
        const family = params.scope === 'family' && allowed('family');
        if (family ? typeof pwaAgendaRow !== 'function' : (!personalDayAllowed() || typeof pwaAgendaRow !== 'function')) return null;
        const date = dateOf(params.date);
        const isToday = date === todayStr();
        const owner = selectedMemberId;
        // Entering My Day can synchronously repaint its cached day. Capture
        // Plan's selection before that normal view path runs.
        const planDate = typeof currentDates !== 'undefined' ? currentDates[activeDateIndex] : null;
        let restored = false;
        let earlierOpen = false;
        let requestSeq = 0;
        let myDayPending = null;
        let pendingTap = null;
        let busyRowEl = null;
        let pendingTapCleanup = null;
        let observer = null;
        let waitObserver = null;
        let quietQueued = false;
        let quietInFlight = false;
        let quietPending = false;
        let renderedRows = [];
        let allLoadedRows = [];
        let rowsShown = false;
        let lastServerRows = null;
        let lastUnavailable = false;

        if (!family && typeof pwaBriefSelectDate === 'function') {
            try {
                const res = prepare('myday', () => pwaBriefSelectDate(date, { forCard: true, cardHost: host, planDate }));
                if (res?.then) {
                    myDayPending = Promise.resolve(res).catch(() => false);
                }
            } catch (_) {
                myDayPending = null;
            }
        }
        const startView = typeof currentView !== 'undefined' ? currentView : null;

        const wrap = document.createElement('section');
        wrap.className = 'ah-summary ah-summary-day';
        wrap.dataset.date = date;
        if (family) wrap.dataset.scope = 'family';
        wrap.dataset.noShowAll = '1';
        host.append(wrap);

        const current = () => {
            if (restored || owner !== selectedMemberId || !host.isConnected
                || (typeof currentView !== 'undefined' && currentView !== startView)
                || (family && !allowed('family'))) {
                wrap.remove();
                return false;
            }
            return true;
        };

        function openFullMyDay(targetDate) {
            if (window.PwaHome && typeof window.PwaHome.openCardInApp === 'function') {
                window.PwaHome.openCardInApp('day', { date: targetDate });
                return;
            }
            if (typeof setView === 'function') setView('myday');
            if (typeof pwaBriefSelectDate === 'function') pwaBriefSelectDate(targetDate);
        }

        function runPrimaryAction(code) {
            if (!code) return false;
            try {
                new Function(code)();
                return true;
            } catch (_) {
                return false;
            }
        }

        function runRowAction(row) {
            if (!current() || !row) return;
            if (row.kind === 'routine') {
                if (isToday && row.ref?.type === 'routine' && row.ref.id && typeof toggleRoutine === 'function') {
                    const nextChecked = row.state !== 'done';
                    try {
                        Promise.resolve(toggleRoutine(row.ref.id, nextChecked))
                            .catch(() => {})
                            .finally(() => {
                                if (current()) wrap.dispatchEvent(new CustomEvent('pwa-day-refresh', { bubbles: true }));
                            });
                        return;
                    } catch (_) { /* fall through */ }
                }
                openFullMyDay(date);
                return;
            }
            if (row.kind === 'drive') {
                const action = findMyDayRowAction('drive', row, date);
                if (action && runPrimaryAction(action)) return;
                openFullMyDay(date);
                return;
            }
            if (row.kind === 'session') {
                const action = findMyDayRowAction('session', row, date);
                if (action && runPrimaryAction(action)) return;
                openFullMyDay(date);
                return;
            }
            if (row.kind === 'event' || row.kind === 'ride') {
                const action = findMyDayRowAction(row.kind, row, date);
                if (action && runPrimaryAction(action)) return;
                if (row.event_id && typeof openEventThread === 'function') {
                    openEventThread(row.event_id, row.title || '', row.end || '');
                    return;
                }
                openFullMyDay(date);
                return;
            }
            if (row.kind === 'task') {
                const taskId = row.ref?.type === 'task' && row.ref.id ? String(row.ref.id) : '';
                if (taskId && typeof openKidTaskDetail === 'function'
                    && typeof pwaSchoolTasks !== 'undefined' && pwaSchoolTasks
                    && Object.prototype.hasOwnProperty.call(pwaSchoolTasks, taskId) && pwaSchoolTasks[taskId]) {
                    openKidTaskDetail(taskId);
                    return;
                }
                openFullMyDay(date);
                return;
            }
            openFullMyDay(date);
        }

        function waitForInFlightBrief() {
            if (typeof pwaBriefLoadingDate === 'undefined' || pwaBriefLoadingDate !== date) return null;
            if (typeof pwaBriefLoadingMember !== 'undefined' && pwaBriefLoadingMember && pwaBriefLoadingMember !== owner) return null;
            const src = document.getElementById('myday-content');
            if (!src || typeof MutationObserver !== 'function') return null;
            const isReady = () => !current()
                || pwaBriefLoadingDate !== date
                || !!src.querySelector(`.pwa-brief-schedule[data-date="${date}"]`)
                || !!src.querySelector('.pwa-brief-error');
            if (isReady()) return null;
            return new Promise(resolve => {
                waitObserver = new MutationObserver(() => {
                    if (!isReady()) return;
                    waitObserver?.disconnect();
                    waitObserver = null;
                    resolve();
                });
                waitObserver.observe(src, { childList: true, subtree: true });
            });
        }

        function scheduleQuietRefresh() {
            if (quietQueued || !current()) return;
            quietQueued = true;
            Promise.resolve().then(() => {
                quietQueued = false;
                if (!current()) return;
                if (quietInFlight) {
                    quietPending = true;
                    return;
                }
                void load({ quiet: true });
            });
        }

        function startObserving() {
            if (family || observer || !current() || typeof MutationObserver !== 'function') return;
            const src = document.getElementById('myday-content');
            if (!src) return;
            observer = new MutationObserver(() => {
                if (preparing > 0 || !current()) return;
                scheduleQuietRefresh();
            });
            observer.observe(src, { childList: true, subtree: true });
        }

        if (!family) {
            if (myDayPending) {
                myDayPending = myDayPending.then(() => waitForInFlightBrief() || null).finally(() => {
                    myDayPending = null;
                    if (current()) {
                        syncDriveRowsFromMyDay();
                        startObserving();
                    }
                });
            } else {
                const inFlight = waitForInFlightBrief();
                if (inFlight) {
                    myDayPending = inFlight.finally(() => {
                        myDayPending = null;
                        if (current()) {
                            syncDriveRowsFromMyDay();
                            startObserving();
                        }
                    });
                } else {
                    startObserving();
                }
            }
        }

        function syncDriveRowsFromMyDay() {
            if (family || !rowsShown || !lastServerRows || !current()) return;
            paintLoaded(lastServerRows, { unavailable: lastUnavailable, inPlace: true });
        }

        function matchesPending(row) {
            return !!pendingTap && !!row && row.interactive !== false
                && row.kind === pendingTap.kind && row.eventId === pendingTap.eventId
                && row.legId === pendingTap.legId && row.start === pendingTap.start
                && row.ref?.type === pendingTap.ref?.type && row.ref?.id === pendingTap.ref?.id;
        }

        function pendingRowIndex() {
            if (!pendingTap) return -1;
            return renderedRows.findIndex(matchesPending);
        }

        function pendingTargetRow() {
            if (!pendingTap) return null;
            const drawnIndex = pendingRowIndex();
            if (drawnIndex >= 0) return renderedRows[drawnIndex];
            return allLoadedRows.find(matchesPending) || null;
        }

        function syncBusyRow() {
            const index = pendingRowIndex();
            const rowEl = index < 0 ? null : wrap.querySelector(`.pwa-agenda-row[data-day-row="${index}"]`);
            if (rowEl === busyRowEl) return;
            busyRowEl?.removeAttribute('aria-busy');
            busyRowEl = rowEl;
            busyRowEl?.setAttribute('aria-busy', 'true');
        }

        function paintLoading() {
            renderedRows = [];
            allLoadedRows = [];
            wrap.replaceChildren();
            syncBusyRow();
            wrap.dataset.noShowAll = '1';
            const status = document.createElement('p');
            status.className = 'ah-summary-empty';
            status.setAttribute('role', 'status');
            status.textContent = family ? 'Loading family day…' : 'Loading your day…';
            wrap.append(status);
        }

        function paintError() {
            renderedRows = [];
            allLoadedRows = [];
            wrap.replaceChildren();
            syncBusyRow();
            wrap.dataset.noShowAll = '1';
            const status = document.createElement('p');
            status.className = 'ah-summary-empty';
            status.setAttribute('role', 'status');
            status.textContent = family ? 'Could not load family day.' : 'Could not load your day.';
            const retry = document.createElement('button');
            retry.type = 'button';
            retry.className = 'ah-summary-more ah-summary-more-btn';
            retry.textContent = 'Try again';
            retry.addEventListener('click', () => load());
            wrap.append(status, retry);
        }

        function createRowNode(row, clock, idx) {
            const tpl = document.createElement('template');
            tpl.innerHTML = renderDaySummaryRow(row, clock, idx, row._sIdx).trim();
            const el = tpl.content.firstElementChild;
            if (!family && el) {
                for (const btn of el.querySelectorAll('.pwa-row-main')) {
                    btn.removeAttribute('onclick');
                    if (!btn.getAttribute('type')) btn.setAttribute('type', 'button');
                }
            }
            return el;
        }

        function patchRowNode(rowEl, row, clock, idx) {
            const endMs = new Date(row.end || row.start).getTime();
            const isPast = !row.allDay && row.state !== 'active'
                && (['past', 'completed', 'done'].includes(row.state) || (Number.isFinite(endMs) && endMs < clock));
            rowEl.dataset.dayRow = String(idx);
            rowEl.dataset.sourceRow = String(row._sIdx);
            rowEl.dataset.state = row.state || (isPast ? 'past' : 'upcoming');
            const stateText = dayRowStateText(row, clock);
            const timeEl = rowEl.querySelector('time');
            if (timeEl) {
                let small = timeEl.querySelector('small');
                if (stateText) {
                    if (!small) {
                        small = document.createElement('small');
                        timeEl.append(small);
                    }
                    if (small.textContent !== stateText) small.textContent = stateText;
                } else if (small) {
                    small.remove();
                }
            }
            const copy = rowEl.querySelector('.pwa-row-copy');
            if (copy) {
                const curBtn = copy.querySelector('.pwa-row-main');
                const curH3 = copy.querySelector('h3');
                const wantBtn = !family && row.interactive !== false;
                if (wantBtn && !curBtn) {
                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = 'pwa-row-main';
                    const span = document.createElement('span');
                    span.textContent = row.title || '';
                    btn.append(span);
                    if (curH3) curH3.replaceWith(btn);
                    else copy.prepend(btn);
                } else if (!wantBtn && curBtn) {
                    const h3 = document.createElement('h3');
                    h3.textContent = row.title || '';
                    curBtn.replaceWith(h3);
                }
                let warn = copy.querySelector('.pwa-warning');
                if (row.late > 0) {
                    const text = `Arriving ${Number(row.late)}m late`;
                    if (!warn) {
                        warn = document.createElement('p');
                        warn.className = 'pwa-warning';
                        copy.append(warn);
                    }
                    if (warn.textContent !== text) warn.textContent = text;
                } else if (warn) {
                    warn.remove();
                }
            }
            return rowEl;
        }

        function appendUnavailableFooter() {
            const status = document.createElement('p');
            status.className = 'ah-summary-empty ah-day-unavailable';
            status.setAttribute('role', 'status');
            status.textContent = family ? 'Could not load family day.' : 'Could not load your day.';
            const retry = document.createElement('button');
            retry.type = 'button';
            retry.className = 'ah-summary-more ah-summary-more-btn ah-day-retry';
            retry.textContent = 'Try again';
            retry.addEventListener('click', () => load());
            wrap.append(status, retry);
        }

        function updateMoreButton(more) {
            let button = wrap.querySelector('[data-ah-more]');
            if (!more) {
                button?.remove();
                return;
            }
            if (!button) {
                button = document.createElement('button');
                button.type = 'button';
                button.className = 'ah-summary-more ah-summary-more-btn';
                button.dataset.ahMore = '1';
                button.addEventListener('click', () => {
                    host.dispatchEvent(new CustomEvent('pwa-card-show-all', { bubbles: true }));
                });
                wrap.append(button);
            }
            const label = `${more} more`;
            if (button.textContent !== label) button.textContent = label;
        }

        function paintLoaded(serverRows, { unavailable = false, inPlace = false } = {}) {
            if (!current()) return;
            lastServerRows = Array.isArray(serverRows) ? serverRows : [];
            lastUnavailable = !!unavailable;
            const rows = lastServerRows.map((r, sIdx) => ({ ...mapDayRow(r, { family, isToday, date }), _sIdx: sIdx }));
            allLoadedRows = rows;
            if (unavailable && !rows.length) wrap.dataset.noShowAll = '1';
            else delete wrap.dataset.noShowAll;
            const clock = nowDate().getTime();
            const { earlier, upcoming } = splitDayRows(rows, isToday, clock);
            rowsShown = true;
            renderedRows = [];
            const dayTitle = isToday ? (family ? 'Today' : 'Your day') : (date === dateOf('tomorrow') ? 'Tomorrow' : formatHeadingDate(date));
            const headText = upcoming.length
                ? `${dayTitle} · ${upcoming.length} ${upcoming.length === 1 ? 'thing' : 'things'}${earlier.length ? ' left' : ''}`
                : dayTitle;
            const visible = full ? upcoming : upcoming.slice(0, DAY_SUMMARY_CAP);
            const more = Math.max(0, upcoming.length - visible.length);

            const existingHead = inPlace ? wrap.querySelector('.ah-summary-head') : null;
            if (inPlace && existingHead) {
                const existingBySource = new Map();
                for (const el of wrap.querySelectorAll('.pwa-agenda-row[data-source-row]')) {
                    existingBySource.set(Number(el.dataset.sourceRow), el);
                }
                const placeRows = (listEl, listRows) => {
                    const desired = listRows.map(row => {
                        const idx = renderedRows.push(row) - 1;
                        const prev = existingBySource.get(row._sIdx);
                        if (prev) {
                            existingBySource.delete(row._sIdx);
                            return patchRowNode(prev, row, clock, idx);
                        }
                        return createRowNode(row, clock, idx);
                    });
                    for (let i = 0; i < desired.length; i++) {
                        const node = desired[i];
                        const at = listEl.children[i];
                        if (at !== node) listEl.insertBefore(node, at || null);
                    }
                    while (listEl.children.length > desired.length) listEl.lastElementChild.remove();
                };

                if (existingHead.textContent !== headText) existingHead.textContent = headText;

                let earlierToggle = wrap.querySelector('.ah-day-earlier');
                let earlierList = wrap.querySelector('.ah-day-earlier-list');
                if (earlier.length > 0) {
                    if (!earlierToggle || !earlierList) {
                        earlierToggle = document.createElement('button');
                        earlierToggle.type = 'button';
                        earlierToggle.className = 'ah-day-earlier';
                        earlierToggle.setAttribute('aria-expanded', String(earlierOpen));
                        const lbl = document.createElement('span');
                        const chev = document.createElement('span');
                        chev.className = 'ah-day-earlier-chev';
                        chev.setAttribute('aria-hidden', 'true');
                        chev.textContent = earlierOpen ? '⌃' : '⌄';
                        earlierToggle.append(lbl, chev);
                        earlierList = document.createElement('div');
                        earlierList.className = 'ah-day-earlier-list';
                        earlierList.hidden = !earlierOpen;
                        earlierToggle.addEventListener('click', () => {
                            earlierOpen = !earlierOpen;
                            earlierToggle.setAttribute('aria-expanded', String(earlierOpen));
                            chev.textContent = earlierOpen ? '⌃' : '⌄';
                            earlierList.hidden = !earlierOpen;
                        });
                        existingHead.after(earlierToggle, earlierList);
                    }
                    earlierToggle.firstElementChild.textContent = `${earlier.length} earlier`;
                    placeRows(earlierList, earlier);
                } else {
                    earlierToggle?.remove();
                    earlierList?.remove();
                }

                let upList = wrap.querySelector('.ah-day-upcoming');
                if (!upList) {
                    upList = document.createElement('div');
                    upList.className = 'ah-day-upcoming';
                    (earlierList || existingHead).after(upList);
                }
                placeRows(upList, visible);

                wrap.querySelector('.ah-summary-empty:not(.ah-day-unavailable)')?.remove();
                wrap.querySelector('.ah-day-unavailable')?.remove();
                wrap.querySelector('.ah-day-retry')?.remove();
                updateMoreButton(more);
                if (!upcoming.length && !unavailable) {
                    const empty = document.createElement('p');
                    empty.className = 'ah-summary-empty';
                    empty.textContent = earlier.length ? 'Nothing else scheduled today.' : 'Nothing scheduled.';
                    wrap.append(empty);
                }
                if (unavailable) appendUnavailableFooter();
                syncBusyRow();
                return;
            }

            const renderRow = row => {
                const idx = renderedRows.push(row) - 1;
                return renderDaySummaryRow(row, clock, idx, row._sIdx);
            };
            const stripDummyOnclick = container => {
                if (family) return;
                for (const btn of container.querySelectorAll('.pwa-row-main')) {
                    btn.removeAttribute('onclick');
                    if (!btn.getAttribute('type')) btn.setAttribute('type', 'button');
                }
            };

            wrap.replaceChildren();
            const heading = document.createElement('h3');
            heading.className = 'ah-summary-head';
            heading.textContent = headText;
            wrap.append(heading);

            if (earlier.length > 0) {
                const toggle = document.createElement('button');
                toggle.type = 'button';
                toggle.className = 'ah-day-earlier';
                toggle.setAttribute('aria-expanded', String(earlierOpen));
                const lbl = document.createElement('span');
                lbl.textContent = `${earlier.length} earlier`;
                const chev = document.createElement('span');
                chev.className = 'ah-day-earlier-chev';
                chev.setAttribute('aria-hidden', 'true');
                chev.textContent = earlierOpen ? '⌃' : '⌄';
                toggle.append(lbl, chev);

                const earlierList = document.createElement('div');
                earlierList.className = 'ah-day-earlier-list';
                earlierList.hidden = !earlierOpen;
                earlierList.innerHTML = earlier.map(renderRow).join('');
                stripDummyOnclick(earlierList);

                toggle.addEventListener('click', () => {
                    earlierOpen = !earlierOpen;
                    toggle.setAttribute('aria-expanded', String(earlierOpen));
                    chev.textContent = earlierOpen ? '⌃' : '⌄';
                    earlierList.hidden = !earlierOpen;
                });
                wrap.append(toggle, earlierList);
            }

            const upList = document.createElement('div');
            upList.className = 'ah-day-upcoming';
            if (upcoming.length > 0) {
                upList.innerHTML = visible.map(renderRow).join('');
                stripDummyOnclick(upList);
                wrap.append(upList);
                updateMoreButton(more);
            } else {
                wrap.append(upList);
                if (!unavailable) {
                    const empty = document.createElement('p');
                    empty.className = 'ah-summary-empty';
                    empty.textContent = earlier.length ? 'Nothing else scheduled today.' : 'Nothing scheduled.';
                    wrap.append(empty);
                }
            }
            if (unavailable) appendUnavailableFooter();
            syncBusyRow();
        }

        async function load({ quiet = false } = {}) {
            if (!current()) return;
            const req = ++requestSeq;
            if (quiet) quietInFlight = true;
            else {
                rowsShown = false;
                paintLoading();
            }
            const url = family
                ? `${apiPrefix()}api/family/days?start=${encodeURIComponent(date)}&end=${encodeURIComponent(date)}`
                : `${apiPrefix()}api/members/${encodeURIComponent(owner)}/days?start=${encodeURIComponent(date)}&end=${encodeURIComponent(date)}`;
            try {
                const response = await fetch(url);
                if (!response || !response.ok) throw new Error('day read failed');
                const data = await response.json();
                if (!Array.isArray(data?.days)) throw new Error('day payload invalid');
                if (req !== requestSeq || !current()) return;
                const entry = data.days.find(d => d && d.date === date) || data.days[0];
                paintLoaded(Array.isArray(entry?.rows) ? entry.rows : [], { unavailable: !!entry?.unavailable });
            } catch (_) {
                // A quiet read can overtake the first one; with no rows up yet, its failure must show.
                if (!(quiet && rowsShown) && req === requestSeq && current()) paintError();
            } finally {
                if (quiet) {
                    quietInFlight = false;
                    if (quietPending && current()) {
                        quietPending = false;
                        scheduleQuietRefresh();
                    }
                }
            }
        }

        if (!family) {
            wrap.addEventListener('click', event => {
                const btn = event.target?.closest?.('.pwa-row-main');
                if (!btn || !wrap.contains(btn)) return;
                const rowEl = btn.closest('.pwa-agenda-row');
                const idx = Number(rowEl?.dataset?.dayRow);
                const row = Number.isInteger(idx) ? renderedRows[idx] : null;
                if (!row || row.interactive === false) return;
                if (row.kind === 'routine') {
                    if (pendingTap) return;
                    runRowAction(row);
                    return;
                }
                if (myDayPending) {
                    if (pendingTap) return;
                    pendingTap = row;
                    syncBusyRow();
                    let settled = false;
                    let tapTimer = null;
                    const clearBusy = () => {
                        if (tapTimer != null) {
                            clearTimeout(tapTimer);
                            tapTimer = null;
                        }
                        pendingTap = null;
                        pendingTapCleanup = null;
                        syncBusyRow();
                    };
                    const finishTap = () => {
                        if (settled) return;
                        settled = true;
                        const latest = pendingTargetRow();
                        clearBusy();
                        if (latest && current()) runRowAction(latest);
                    };
                    pendingTapCleanup = () => {
                        settled = true;
                        clearBusy();
                    };
                    tapTimer = setTimeout(finishTap, MYDAY_TAP_WAIT_MS);
                    myDayPending.finally(finishTap);
                    return;
                }
                runRowAction(row);
            });
        }

        wrap.addEventListener('pwa-day-refresh', () => {
            if (current()) scheduleQuietRefresh();
        });

        void load();

        return () => {
            if (restored) return;
            restored = true;
            pendingTapCleanup?.();
            waitObserver?.disconnect();
            waitObserver = null;
            observer?.disconnect();
            observer = null;
            wrap.remove();
        };
    }

    function rangeDayLabel(date, relative = true) {
        if (relative && date === todayStr()) return 'Today';
        if (relative && date === dateOf('tomorrow')) return 'Tomorrow';
        const d = new Date(date + 'T12:00:00');
        return `${d.toLocaleDateString('en-US', {weekday:'short'})} ${d.getDate()}`;
    }

    function rangeHeading(date, through, family = false) {
        const start = new Date(date + 'T12:00:00'), end = new Date(through + 'T12:00:00');
        const span = Math.round((end - start) / 86400000) + 1;
        const daysAhead = Math.round((start - new Date(todayStr() + 'T12:00:00')) / 86400000);
        if (family) {
            if (date === todayStr() && span === 7) return 'Family week';
            return `Family · ${rangeHeading(date, through, false)}`;
        }
        if (date === todayStr() && span === 7) return 'This week';
        if (start.getDay() === 6 && end.getDay() === 0 && span === 2 && daysAhead >= 0 && daysAhead <= 6)
            return daysAhead === 6 ? 'Next weekend' : 'This weekend';
        return `${rangeDayLabel(date, false)} – ${rangeDayLabel(through, false)}`;
    }

    function rangeDayRow(row, family = false) {
        return mapDayRow(row, { family, range: true });
    }

    function summaryDays(host, params, full = false) {
        const family = params.scope === 'family' && allowed('family');
        if ((family ? false : !personalDayAllowed()) || typeof pwaAgendaRow !== 'function') {
            const line = document.createElement('p');
            line.className = 'ah-summary-empty';
            line.textContent = 'Open My Day to see these days.';
            host.append(line);
            return () => line.remove();
        }
        const date = dateOf(params.date), through = dateOf(params.through);
        const owner = selectedMemberId;
        const wrap = document.createElement('section');
        wrap.className = 'ah-summary ah-summary-days';
        wrap.dataset.date = date;
        wrap.dataset.through = through;
        if (family) wrap.dataset.scope = 'family';
        wrap.dataset.noShowAll = '1';
        host.append(wrap);
        let restored = false;
        let requestSeq = 0;
        const current = () => {
            if (restored || owner !== selectedMemberId || (family && !allowed('family'))) {
                wrap.remove();
                return false;
            }
            return true;
        };
        const status = text => {
            wrap.replaceChildren();
            wrap.dataset.noShowAll = '1';
            const p = document.createElement('p');
            p.className = 'ah-summary-empty';
            p.setAttribute('role', 'status');
            p.textContent = text;
            wrap.append(p);
        };
        function paintError() {
            wrap.replaceChildren();
            wrap.dataset.noShowAll = '1';
            const p = document.createElement('p');
            p.className = 'ah-summary-empty';
            p.setAttribute('role', 'status');
            p.textContent = 'Could not load these days.';
            const retry = document.createElement('button');
            retry.type = 'button';
            retry.className = 'ah-summary-more ah-summary-more-btn';
            retry.textContent = 'Try again';
            retry.addEventListener('click', () => load());
            wrap.append(p, retry);
        }

        function paint(days) {
            wrap.replaceChildren();
            delete wrap.dataset.noShowAll;
            const heading = document.createElement('h3');
            heading.className = 'ah-summary-head';
            heading.textContent = rangeHeading(date, through, family);
            wrap.append(heading);
            const clock = nowDate().getTime();
            let empty = [];
            function flushEmpty() {
                if (!empty.length) return;
                const weekday = value => new Date(value + 'T12:00:00').toLocaleDateString('en-US', {weekday:'short'});
                const labels = empty.map(weekday);
                const p = document.createElement('p');
                p.className = 'ah-days-empty';
                const label = empty.length > 6
                    ? `${rangeDayLabel(empty[0], false)} – ${rangeDayLabel(empty[empty.length - 1], false)}`
                    : labels.length < 3 ? labels.join(', ') : labels[0] + '–' + labels[labels.length - 1];
                p.textContent = `${label}: nothing on`;
                wrap.append(p);
                empty = [];
            }
            for (const day of days) {
                const rows = splitDayRows((day.rows || []).map(row => rangeDayRow(row, family)), day.date === todayStr(), clock).upcoming;
                const unavailable = !!day.unavailable;
                if (!unavailable && !rows.length && (day.rows || []).length && day.date === todayStr()) {
                    flushEmpty();
                    const p = document.createElement('p');
                    p.className = 'ah-days-empty';
                    p.textContent = 'Today: nothing else on';
                    wrap.append(p);
                    continue;
                }
                if (!unavailable && !rows.length) { empty.push(day.date); continue; }
                flushEmpty();
                const block = document.createElement('div');
                block.className = 'ah-days-block';
                block.dataset.date = day.date;
                if (unavailable) block.dataset.unavailable = '1';
                const head = document.createElement('button');
                head.type = 'button';
                head.className = 'ah-days-head';
                if (rows.length) {
                    const unit = rows.every(row => row.kind === 'drive') ? 'drive' : 'thing';
                    head.textContent = `${rangeDayLabel(day.date)} · ${rows.length} ${unit}${rows.length === 1 ? '' : 's'}`;
                } else {
                    head.textContent = rangeDayLabel(day.date);
                }
                head.addEventListener('click', () => head.dispatchEvent(new CustomEvent('pwa-card-open', {
                    bubbles:true, detail:{card:'day', params:{date:day.date, ...(family ? {scope:'family'} : {})}},
                })));
                block.append(head);
                if (rows.length) {
                    const list = document.createElement('div');
                    list.className = 'ah-day-upcoming';
                    const visible = full ? rows : rows.slice(0, 3);
                    list.innerHTML = visible.map(row => renderDaySummaryRow(row, clock)).join('');
                    block.append(list);
                    if (rows.length > visible.length) {
                        const more = document.createElement('button');
                        more.type = 'button';
                        more.className = 'ah-summary-more ah-summary-more-btn';
                        more.dataset.ahMore = '1';
                        more.textContent = `+${rows.length - visible.length} more`;
                        more.addEventListener('click', () => host.dispatchEvent(new CustomEvent('pwa-card-show-all', {bubbles:true})));
                        block.append(more);
                    }
                }
                if (unavailable) {
                    const err = document.createElement('p');
                    err.className = 'ah-summary-empty';
                    err.setAttribute('role', 'status');
                    err.textContent = 'Could not load this day.';
                    const retry = document.createElement('button');
                    retry.type = 'button';
                    retry.className = 'ah-summary-more ah-summary-more-btn';
                    retry.textContent = 'Try again';
                    retry.addEventListener('click', () => load());
                    block.append(err, retry);
                }
                wrap.append(block);
            }
            flushEmpty();
            if (!days.length) status('Open My Day to see these days.');
        }

        async function load() {
            if (!current()) return;
            const req = ++requestSeq;
            status(family ? 'Loading family week…' : 'Loading your week…');
            const url = family
                ? `${apiPrefix()}api/family/days?start=${encodeURIComponent(date)}&end=${encodeURIComponent(through)}`
                : `${apiPrefix()}api/members/${encodeURIComponent(owner)}/days?start=${encodeURIComponent(date)}&end=${encodeURIComponent(through)}`;
            try {
                const response = await fetch(url);
                if (!response || !response.ok) throw new Error('days read failed');
                const data = await response.json();
                if (!Array.isArray(data?.days)) throw new Error('days payload invalid');
                if (req === requestSeq && current()) paint(data.days);
            } catch (_) {
                if (req === requestSeq && current()) paintError();
            }
        }
        void load();
        return () => { restored = true; wrap.remove(); };
    }

    function collectPlanDrives(sched, dateStr, opts = {}) {
        if (!sched || opts.keepingUp) return { drives: [], earlier: [] };
        const drivers = sched.drivers || (typeof driversData !== 'undefined' ? driversData : []);
        const passengers = sched.passengers || [];
        const events = [...(sched.events || []), ...(sched.scheduled_errands || [])];
        const firstName = name => String(name || '').trim().split(/\s+/)[0] || '';
        const baseId = id => String(id || '').replace(/_(dropoff|pickup)$/, '');
        const clock = new Date(opts.now || nowDate()).getTime();
        const drives = [];
        const earlier = [];
        // Plan owns departure times, waypoint folding, leg identities and state.
        // Enrich its actual trips rather than deriving travel from events again.
        for (const strip of pwaLeaveStrips(sched, dateStr, { ...opts, drivers, passengers })) {
            const event = events.find(e => e.id === strip.eventId)
                || events.find(e => baseId(e.id) === baseId(strip.eventId)) || {};
            if (event.canceled || event.cancelled || event.suppressed
                || ['canceled', 'cancelled'].includes(event.status)) continue;
            const driver = drivers.find(d => d.id === strip.driverId) || {};
            const riderNames = [...new Set(passengers.filter(p => (event.passengers || []).includes(p.id)
                || (p.calendar_ids || []).some(id => (event.calendar_ids || []).includes(id)))
                .map(p => firstName(p.name)).filter(Boolean))];
            const rows = opts.isToday && (strip.state === 'completed'
                || (strip.state !== 'active' && strip.end <= clock)) ? earlier : drives;
            rows.push({
                eventId: strip.eventId,
                time: formatClockTime(strip.start),
                driverName: firstName(driver.name) || 'Driver',
                driverColor: strip.color || 'var(--pwa-accent)',
                riders: riderNames.length === 2 ? riderNames.join(' & ') : riderNames.join(', '),
                place: strip.destination === 'home' ? 'Home'
                    : String(event.place_name || event.location || '').split(',')[0].trim(),
                title: String(event.title || '').trim(),
                arriveBy: formatClockTime(strip.end),
            });
        }
        return { drives, earlier };
    }

    function summaryPlanDay(host, params) {
        if (allowed('family') && typeof scheduleData !== 'undefined' && !scheduleData) {
            return waitForSchedule(host, 'Loading drives…', () => summaryPlanDay(host, params));
        }
        if (!allowed('family') || typeof pwaLeaveStrips !== 'function'
            || typeof scheduleData === 'undefined' || !scheduleData) return null;
        const date = dateOf(params.date);
        const isToday = date === todayStr();
        const owner = selectedMemberId, startView = currentView;
        const keepingUp = typeof isKeepingUpAdult === 'function' && isKeepingUpAdult();
        const hasDates = typeof currentDates !== 'undefined' && Array.isArray(currentDates);
        if (!hasDates) return null;
        let restored = false;
        let earlierOpen = false;
        let result = null;
        if (!currentDates.includes(date)) {
            if (typeof pwaBriefEnsureDate !== 'function') return null;
            // Read the missing date without selecting it in Plan or My Day.
            result = pwaBriefEnsureDate(date, {forCard:true, cardHost:host, isCurrent:() => !restored
                && owner === selectedMemberId && currentView === startView && host.isConnected});
        }

        const wrap = document.createElement('section');
        wrap.className = 'ah-summary ah-summary-plan';
        wrap.dataset.date = date;
        host.append(wrap);

        function findEventPrimary(eventId) {
            if (!eventId || typeof currentDates === 'undefined') return '';
            const idx = currentDates.indexOf(date);
            if (idx < 0) return '';
            const row = document.querySelector(`#pane-${idx} .pwa-plan-rows [data-kind="event"][data-event-id="${CSS.escape ? CSS.escape(String(eventId)) : String(eventId)}"]`);
            return row?.dataset?.primary || '';
        }

        function driveList(rows) {
            const list = document.createElement('div');
            list.className = 'ah-drive-list';
            for (const drive of rows) {
                const primary = findEventPrimary(drive.eventId);
                const row = document.createElement(primary ? 'button' : 'div');
                if (primary) {
                    row.type = 'button';
                    row.addEventListener('click', () => {
                        try { new Function(primary)(); } catch (_) { /* ignore */ }
                    });
                }
                row.className = 'ah-drive-row';

                const timeCol = document.createElement('time');
                timeCol.className = 'ah-drive-time';
                const tMain = document.createElement('span');
                tMain.textContent = drive.time;
                timeCol.append(tMain);
                if (drive.arriveBy) {
                    const tArrive = document.createElement('small');
                    tArrive.className = 'ah-drive-arrive';
                    tArrive.textContent = `Arrive ${drive.arriveBy}`;
                    timeCol.append(tArrive);
                }

                const copy = document.createElement('div');
                copy.className = 'ah-drive-copy';
                const head = document.createElement('div');
                head.className = 'ah-drive-head';
                const driverSpan = document.createElement('span');
                driverSpan.className = 'ah-drive-driver';
                const dot = document.createElement('i');
                dot.className = 'ah-drive-dot';
                dot.setAttribute('aria-hidden', 'true');
                dot.style.background = drive.driverColor;
                driverSpan.append(dot, document.createTextNode(drive.driverName));
                head.append(driverSpan);
                if (drive.riders) {
                    const riders = document.createElement('span');
                    riders.className = 'ah-drive-riders';
                    riders.textContent = `→ ${drive.riders}`;
                    head.append(riders);
                }
                copy.append(head);

                const detailParts = [];
                if (drive.place) detailParts.push(drive.place);
                if (drive.title && drive.title.toLowerCase() !== drive.place.toLowerCase()) detailParts.push(drive.title);
                if (detailParts.length) {
                    const meta = document.createElement('div');
                    meta.className = 'ah-drive-meta';
                    meta.textContent = detailParts.join(' · ');
                    copy.append(meta);
                }

                row.append(timeCol, copy);
                list.append(row);
            }
            return list;
        }

        function paint() {
            if (restored || owner !== selectedMemberId || currentView !== startView || !host.isConnected) return;
            const { drives, earlier } = collectPlanDrives(scheduleData, date, {
                isToday,
                now: nowDate(),
                keepingUp,
            });
            wrap.replaceChildren();
            const heading = document.createElement('h3');
            heading.className = 'ah-summary-head';
            const dayTitle = isToday ? 'Drives today' : (date === dateOf('tomorrow') ? 'Drives tomorrow' : `Drives · ${formatHeadingDate(date)}`);
            heading.textContent = drives.length
                ? `${dayTitle} · ${drives.length}${earlier.length ? ' left' : ''}`
                : dayTitle;
            wrap.append(heading);

            if (earlier.length > 0) {
                const toggle = document.createElement('button');
                toggle.type = 'button';
                toggle.className = 'ah-day-earlier';
                toggle.setAttribute('aria-expanded', String(earlierOpen));
                const lbl = document.createElement('span');
                lbl.textContent = `${earlier.length} earlier`;
                const chev = document.createElement('span');
                chev.className = 'ah-day-earlier-chev';
                chev.setAttribute('aria-hidden', 'true');
                chev.textContent = earlierOpen ? '⌃' : '⌄';
                toggle.append(lbl, chev);

                const earlierList = driveList(earlier);
                earlierList.className = 'ah-day-earlier-list';
                earlierList.hidden = !earlierOpen;

                toggle.addEventListener('click', () => {
                    earlierOpen = !earlierOpen;
                    toggle.setAttribute('aria-expanded', String(earlierOpen));
                    chev.textContent = earlierOpen ? '⌃' : '⌄';
                    earlierList.hidden = !earlierOpen;
                });
                wrap.append(toggle, earlierList);
            }

            if (!drives.length) {
                const empty = document.createElement('p');
                empty.className = 'ah-summary-empty';
                empty.textContent = earlier.length ? 'No more drives today.' : 'No drives scheduled.';
                wrap.append(empty);
                return;
            }

            wrap.append(driveList(drives));
        }

        if (result?.then) {
            const loading = document.createElement('p');
            loading.className = 'ah-summary-empty';
            loading.setAttribute('role', 'status');
            loading.textContent = 'Loading drives…';
            wrap.append(loading);
            const finish = () => {
                if (restored || owner !== selectedMemberId || currentView !== startView || !host.isConnected) return;
                if (!currentDates.includes(date)) {
                    host.dispatchEvent(new CustomEvent('pwa-card-empty'));
                    return;
                }
                paint();
            };
            result.then(finish).catch(finish);
        } else {
            paint();
        }

        return () => {
            if (restored) return;
            restored = true;
            wrap.remove();
        };
    }

    function summaryChores(host, params) {
        if (!allowed('chores') || !pwaIsAdult() || currentMemberRole() === 'child') return null;
        if (params.segment === 'check' && currentMemberRole() !== 'parent') return null;
        if (typeof pwaHouseholdCards === 'function' && typeof pwaHouseholdInputs === 'function'
            && !pwaHouseholdCards(pwaHouseholdInputs()).some(c => c.id === 'chores')) return null;

        const owner = selectedMemberId;
        const wrap = document.createElement('section');
        wrap.className = 'ah-summary ah-summary-chores';
        host.append(wrap);

        let restored = false;
        let observer = null;
        let localLoading = false;
        let localError = false;

        function resolveState() {
            const ownLoaded = typeof pwaChoresOwner !== 'undefined' && pwaChoresOwner === owner;
            const shared = typeof window !== 'undefined' && window.pwaChoresState?.owner === owner
                ? window.pwaChoresState.status : null;
            if (localLoading || shared === 'loading') return { status: 'loading', ownLoaded };
            if (localError || shared === 'error') return { status: 'error', ownLoaded };
            if (shared === 'loaded' || ownLoaded) return { status: 'loaded', ownLoaded: true };
            return { status: 'idle', ownLoaded: false };
        }

        function claimedByName(chore) {
            if (chore.claimed_by_name) return String(chore.claimed_by_name);
            if (typeof membersData !== 'undefined' && Array.isArray(membersData)) {
                const m = membersData.find(x => x && x.id === chore.claimed_by);
                if (m?.name) return String(m.name);
            }
            return 'someone';
        }

        function collectItems() {
            const isParent = currentMemberRole() === 'parent';
            const buckets = [];
            if (isParent && typeof choresToCheck === 'function') {
                for (const c of choresToCheck() || []) buckets.push({ bucket: 'check', chore: c });
            }
            if (typeof choresMine === 'function') {
                for (const c of choresMine() || []) buckets.push({ bucket: 'mine', chore: c });
            }
            if (typeof choresAvailable === 'function') {
                for (const c of choresAvailable() || []) buckets.push({ bucket: 'open', chore: c });
            }
            if (typeof choresData !== 'undefined' && Array.isArray(choresData)) {
                for (const c of choresData) {
                    if (c && c.state === 'claimed' && c.claimed_by !== owner) {
                        buckets.push({ bucket: 'claimed', chore: c });
                    }
                }
            }
            const seen = new Set();
            const out = [];
            for (const item of buckets) {
                const id = item.chore && item.chore.id;
                if (id != null && seen.has(id)) continue;
                if (id != null) seen.add(id);
                out.push(item);
            }
            return out;
        }

        function renderRows(items) {
            const visible = items.slice(0, 5);
            const more = Math.max(0, items.length - visible.length);
            const list = document.createElement('div');
            list.className = 'ah-chore-list';
            for (const { bucket, chore } of visible) {
                const row = document.createElement('div');
                row.className = 'ah-chore-row';
                row.dataset.bucket = bucket;

                const copy = document.createElement('div');
                copy.className = 'ah-chore-copy';
                const title = document.createElement('div');
                title.className = 'ah-chore-title';
                title.textContent = chore.title || 'Chore';
                const meta = document.createElement('div');
                meta.className = 'ah-chore-meta';
                const pts = Number(chore.points) > 0 ? `+${chore.points} pts` : '';
                if (bucket === 'check') {
                    const who = chore.claimed_by_name ? `Done by ${chore.claimed_by_name}` : 'Waiting on your OK';
                    meta.textContent = [who, pts].filter(Boolean).join(' · ');
                } else if (bucket === 'mine') {
                    meta.textContent = chore.state === 'done'
                        ? 'Waiting for OK'
                        : ['Yours', pts].filter(Boolean).join(' · ');
                } else if (bucket === 'open') {
                    meta.textContent = ['Open', pts].filter(Boolean).join(' · ');
                } else {
                    meta.textContent = [`Claimed by ${claimedByName(chore)}`, pts].filter(Boolean).join(' · ');
                }
                copy.append(title, meta);
                row.append(copy);

                if (bucket === 'check' && typeof verifyChore === 'function') {
                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = 'ah-chore-btn ah-chore-verify';
                    btn.textContent = 'Verify';
                    btn.addEventListener('click', () => verifyChore(chore.id));
                    row.append(btn);
                } else if (bucket === 'mine' && chore.state === 'claimed' && typeof choreDone === 'function') {
                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = 'ah-chore-btn ah-chore-action';
                    btn.textContent = 'Done';
                    btn.addEventListener('click', () => choreDone(chore.id));
                    row.append(btn);
                } else if (bucket === 'open' && typeof claimChore === 'function'
                    && (typeof choreEligibleForMe !== 'function' || choreEligibleForMe(chore))) {
                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = 'ah-chore-btn ah-chore-action';
                    btn.textContent = 'Claim';
                    btn.addEventListener('click', () => claimChore(chore.id));
                    row.append(btn);
                }

                list.append(row);
            }
            wrap.append(list);

            if (more > 0) {
                const moreBtn = document.createElement('button');
                moreBtn.type = 'button';
                moreBtn.className = 'ah-summary-more ah-summary-more-btn';
                moreBtn.dataset.ahMore = '1';
                moreBtn.textContent = `${more} more`;
                moreBtn.addEventListener('click', () => {
                    host.dispatchEvent(new CustomEvent('pwa-card-show-all', { bubbles: true }));
                });
                wrap.append(moreBtn);
            }
        }

        function appendError() {
            const status = document.createElement('p');
            status.className = 'ah-summary-empty';
            status.setAttribute('role', 'status');
            status.textContent = 'Could not load chores.';
            const retry = document.createElement('button');
            retry.type = 'button';
            retry.className = 'ah-summary-more ah-summary-more-btn';
            retry.textContent = 'Try again';
            retry.addEventListener('click', () => load());
            wrap.append(status, retry);
        }

        function paint() {
            if (restored || owner !== selectedMemberId) return;
            const { status, ownLoaded } = resolveState();
            const items = ownLoaded ? collectItems() : [];

            wrap.replaceChildren();
            const heading = document.createElement('h3');
            heading.className = 'ah-summary-head';
            heading.textContent = 'Chores';
            wrap.append(heading);

            if (status === 'loading' && !items.length) {
                wrap.dataset.noShowAll = '1';
                const loadingEl = document.createElement('p');
                loadingEl.className = 'ah-summary-empty';
                loadingEl.setAttribute('role', 'status');
                loadingEl.textContent = 'Loading chores…';
                wrap.append(loadingEl);
                return;
            }
            if (status === 'error') {
                if (items.length) {
                    delete wrap.dataset.noShowAll;
                    renderRows(items);
                } else {
                    wrap.dataset.noShowAll = '1';
                }
                appendError();
                return;
            }
            if (status !== 'loaded') {
                wrap.dataset.noShowAll = '1';
                const loadingEl = document.createElement('p');
                loadingEl.className = 'ah-summary-empty';
                loadingEl.setAttribute('role', 'status');
                loadingEl.textContent = 'Loading chores…';
                wrap.append(loadingEl);
                return;
            }

            delete wrap.dataset.noShowAll;
            if (!items.length) {
                const empty = document.createElement('p');
                empty.className = 'ah-summary-empty';
                empty.textContent = 'All caught up on chores.';
                wrap.append(empty);
                return;
            }
            renderRows(items);
        }

        function load() {
            if (restored || owner !== selectedMemberId || localLoading || typeof fetchChores !== 'function') return;
            localLoading = true;
            localError = false;
            paint();
            let req;
            try { req = Promise.resolve(fetchChores()); }
            catch (err) { req = Promise.reject(err); }
            req.then(ok => {
                if (restored || owner !== selectedMemberId) return;
                localLoading = false;
                const shared = typeof window !== 'undefined' && window.pwaChoresState?.owner === owner
                    ? window.pwaChoresState.status : null;
                const ownLoaded = typeof pwaChoresOwner !== 'undefined' && pwaChoresOwner === owner;
                localError = ok === false || shared === 'error' || (!ownLoaded && shared !== 'loaded');
                paint();
            }).catch(() => {
                if (restored || owner !== selectedMemberId) return;
                localLoading = false;
                localError = true;
                paint();
            });
        }

        const initial = resolveState();
        if (initial.status === 'idle' && typeof fetchChores === 'function') {
            load();
        } else {
            paint();
        }
        const onUpdated = () => {
            if (!localLoading) {
                const shared = typeof window !== 'undefined' && window.pwaChoresState?.owner === owner
                    ? window.pwaChoresState.status : null;
                if (shared === 'loaded') localError = false;
                else if (shared === 'error') localError = true;
                paint();
            }
        };
        if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
            window.addEventListener('pwa-chores-updated', onUpdated);
        }
        if (typeof MutationObserver === 'function') {
            const src = document.getElementById('chores-content');
            if (src) {
                observer = new MutationObserver(paint);
                observer.observe(src, { childList: true, subtree: true });
            }
        }

        return () => {
            if (restored) return;
            restored = true;
            observer?.disconnect();
            observer = null;
            if (typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
                window.removeEventListener('pwa-chores-updated', onUpdated);
            }
            wrap.remove();
        };
    }

    let mealCache = null;

    function normalizeMeal(payload) {
        const rawDishes = Array.isArray(payload?.dishes) ? payload.dishes : [];
        const dishes = rawDishes.filter(d => d && typeof d === 'object' && d.name).map(d => ({
            id: String(d.id || ''),
            role: d.role === 'entree' ? 'entree' : 'side',
            name: String(d.name || '').trim(),
            image_url: safeImageUrl(d.image_url),
            hands_on_mins: Number.isFinite(Number(d.hands_on_mins)) && Number(d.hands_on_mins) > 0 ? Number(d.hands_on_mins) : null,
            sides: Array.isArray(d.sides) ? d.sides.map(s => String(s || '').trim()).filter(Boolean) : [],
            recipe_url: safeHttpUrl(d.recipe_url),
        }));
        const planned = !!(payload && payload.planned && dishes.length);
        const entree = dishes.find(d => d.role === 'entree') || dishes[0] || null;
        const sideNames = [];
        const seen = new Set();
        const addSide = name => {
            const clean = String(name || '').trim();
            if (!clean) return;
            const key = clean.toLowerCase();
            if (seen.has(key) || (entree && key === entree.name.toLowerCase())) return;
            seen.add(key);
            sideNames.push(clean);
        };
        for (const d of dishes) {
            if (d !== entree) addSide(d.name);
        }
        if (entree) {
            for (const s of entree.sides) addSide(s);
        }
        const totalMins = Number.isFinite(Number(payload?.hands_on_mins)) && Number(payload.hands_on_mins) > 0
            ? Number(payload.hands_on_mins)
            : (entree?.hands_on_mins || null);
        const recipeUrl = (entree && entree.recipe_url) || (dishes.find(d => d.recipe_url)?.recipe_url) || '';
        return {
            planned,
            dishes,
            entree,
            sideNames,
            handsOnText: formatHandsOn(totalMins),
            recipeUrl,
            photoUrl: entree ? entree.image_url : '',
        };
    }

    function mealDateKicker(date) {
        if (date === todayStr()) return 'Dinner tonight';
        if (date === dateOf('tomorrow')) return 'Dinner tomorrow';
        return `Dinner · ${formatHeadingDate(date)}`;
    }

    function renderMealUnplanned(container, date) {
        container.dataset.noShowAll = '1';
        const box = document.createElement('div');
        box.className = 'ah-meal-empty';
        const kicker = document.createElement('p');
        kicker.className = 'ah-meal-kicker';
        kicker.textContent = mealDateKicker(date);
        const line = document.createElement('p');
        line.className = 'ah-meal-empty-line';
        line.textContent = 'Nothing planned for dinner yet.';
        const btn = document.createElement('a');
        btn.className = 'ah-meal-plan-btn';
        btn.href = apiPrefix() + 'meals?tab=meals';
        btn.textContent = 'Plan dinner';
        box.append(kicker, line, btn);
        container.replaceChildren(box);
    }

    function buildMealSurface(host, params, mode) {
        if (!pwaIsAdult() || currentMemberRole() === 'child') return null;
        const date = dateOf(params.date);
        const owner = selectedMemberId;
        const wrap = document.createElement('section');
        wrap.className = mode === 'summary' ? 'ah-summary ah-summary-meal' : 'ah-meal-full';
        wrap.dataset.date = date;
        if (mode === 'summary') wrap.dataset.noShowAll = '1';
        host.append(wrap);

        let restored = false;

        function paint(payload) {
            if (restored || owner !== selectedMemberId) return;
            const model = normalizeMeal(payload);
            if (payload?.planned === false) {
                renderMealUnplanned(wrap, date);
                return;
            }
            if (!model.planned) {
                paintError();
                return;
            }
            delete wrap.dataset.noShowAll;
            if (mode === 'summary') {
                wrap.replaceChildren();
                const body = document.createElement('div');
                body.className = 'ah-meal-body';
                const kicker = document.createElement('p');
                kicker.className = 'ah-meal-kicker';
                kicker.textContent = mealDateKicker(date);
                const title = document.createElement('h3');
                title.className = 'ah-meal-title';
                title.textContent = model.entree.name;
                body.append(kicker, title);

                if (model.handsOnText) {
                    const timeEl = document.createElement('p');
                    timeEl.className = 'ah-meal-time';
                    timeEl.textContent = model.handsOnText;
                    body.append(timeEl);
                }
                if (model.sideNames.length) {
                    const sides = document.createElement('p');
                    sides.className = 'ah-meal-sides';
                    sides.textContent = `With ${model.sideNames.join(', ')}`;
                    body.append(sides);
                }
                if (model.recipeUrl) {
                    const link = document.createElement('a');
                    link.className = 'ah-meal-recipe';
                    link.href = model.recipeUrl;
                    link.target = '_blank';
                    link.rel = 'noopener noreferrer';
                    link.textContent = 'Recipe ↗';
                    body.append(link);
                }
                wrap.append(body);
                if (model.photoUrl) {
                    const media = document.createElement('div');
                    media.className = 'ah-meal-media';
                    media.hidden = true;
                    const img = document.createElement('img');
                    img.className = 'ah-meal-photo';
                    img.alt = '';
                    img.addEventListener('load', () => {
                        if (img.parentNode === media) media.hidden = false;
                    });
                    img.addEventListener('error', () => {
                        if (media.parentNode) media.remove();
                    });
                    media.append(img);
                    wrap.append(media);
                    img.src = model.photoUrl;
                    if (img.complete && img.naturalWidth > 0) media.hidden = false;
                }
                return;
            }

            // Full view: every dish
            wrap.replaceChildren();
            const head = document.createElement('p');
            head.className = 'ah-meal-kicker';
            head.textContent = [mealDateKicker(date), model.handsOnText].filter(Boolean).join(' · ');
            wrap.append(head);

            const list = document.createElement('div');
            list.className = 'ah-meal-dish-list';
            for (const d of model.dishes) {
                const item = document.createElement('article');
                item.className = 'ah-meal-dish-item';

                const copy = document.createElement('div');
                copy.className = 'ah-meal-dish-copy';
                const roleTag = document.createElement('span');
                roleTag.className = 'ah-meal-role';
                roleTag.textContent = d.role === 'entree' ? 'Main' : 'Side';
                const nameEl = document.createElement('h4');
                nameEl.className = 'ah-meal-dish-name';
                nameEl.textContent = d.name;
                copy.append(roleTag, nameEl);

                const minsText = formatHandsOn(d.hands_on_mins);
                const metaBits = [];
                if (minsText) metaBits.push(minsText);
                if (d.sides.length) metaBits.push(`With ${d.sides.join(', ')}`);
                if (metaBits.length) {
                    const meta = document.createElement('p');
                    meta.className = 'ah-meal-dish-meta';
                    meta.textContent = metaBits.join(' · ');
                    copy.append(meta);
                }
                if (d.recipe_url) {
                    const link = document.createElement('a');
                    link.className = 'ah-meal-recipe';
                    link.href = d.recipe_url;
                    link.target = '_blank';
                    link.rel = 'noopener noreferrer';
                    link.textContent = 'Recipe ↗';
                    copy.append(link);
                }
                item.append(copy);
                if (d.image_url) {
                    const thumb = document.createElement('div');
                    thumb.className = 'ah-meal-dish-thumb';
                    thumb.hidden = true;
                    const img = document.createElement('img');
                    img.className = 'ah-meal-dish-photo';
                    img.alt = '';
                    img.addEventListener('load', () => {
                        if (img.parentNode === thumb) thumb.hidden = false;
                    });
                    img.addEventListener('error', () => {
                        if (thumb.parentNode) thumb.remove();
                    });
                    thumb.append(img);
                    item.append(thumb);
                    img.src = d.image_url;
                    if (img.complete && img.naturalWidth > 0) thumb.hidden = false;
                }
                list.append(item);
            }
            wrap.append(list);

            const planner = document.createElement('a');
            planner.className = 'ah-meal-planner-link';
            planner.href = apiPrefix() + 'meals?tab=meals';
            planner.textContent = 'Open meal planner ›';
            wrap.append(planner);
        }

        let loading = false;
        let retryButton = null;
        const matchingCache = () => mealCache && mealCache.owner === owner && mealCache.date === date;
        function paintError() {
            if (restored || owner !== selectedMemberId) return;
            if (matchingCache() && normalizeMeal(mealCache.data).planned) paint(mealCache.data);
            else {
                wrap.replaceChildren();
                wrap.dataset.noShowAll = '1';
            }
            const status = document.createElement('p');
            status.className = 'ah-summary-empty';
            status.setAttribute('role', 'status');
            status.textContent = "Couldn't load dinner";
            const retry = document.createElement('button');
            retry.type = 'button';
            retry.className = 'ah-summary-more ah-summary-more-btn';
            retry.textContent = 'Try again';
            retry.addEventListener('click', load);
            retryButton = retry;
            wrap.append(status, retry);
        }
        function load() {
            if (loading || restored || owner !== selectedMemberId) return;
            loading = true;
            if (matchingCache() && normalizeMeal(mealCache.data).planned) {
                if (!wrap.childElementCount) paint(mealCache.data);
                if (retryButton) retryButton.disabled = true;
            } else {
                wrap.replaceChildren();
                const status = document.createElement('p');
                status.className = 'ah-summary-empty';
                status.setAttribute('role', 'status');
                status.textContent = 'Loading dinner\u2026';
                wrap.append(status);
            }
            Promise.resolve().then(() => fetch(`${apiPrefix()}api/argyle/meal?date=${encodeURIComponent(date)}`))
                .then(r => {
                    if (!r.ok) throw new Error('Dinner unavailable');
                    return r.json();
                })
                .then(data => {
                    if (restored || owner !== selectedMemberId) return;
                    if (data?.planned !== false && !normalizeMeal(data).planned)
                        throw new Error('Dinner unavailable');
                    mealCache = { owner, date, data };
                    paint(data);
                })
                .catch(paintError)
                .finally(() => { loading = false; });
        }
        if (mode === 'full' && matchingCache()) paint(mealCache.data);
        else load();

        return () => {
            if (restored) return;
            restored = true;
            wrap.remove();
        };
    }

    function mountBrief(id, host, params) {
        if (!personalDayAllowed() || typeof pwaRenderBrief !== 'function'
            || typeof pwaBriefSelectDate !== 'function' || !document.getElementById('myday-content')) return null;
        const date = id === 'day' ? dateOf(params.date) : todayStr();
        const selector = {next_thing:'.pwa-hero', needs_you:'.pwa-brief-needs', day:'.pwa-brief-schedule'}[id];
        const planDate = typeof currentDates !== 'undefined' ? currentDates[activeDateIndex] : null;
        const result = prepare('myday', () => pwaBriefSelectDate(date, {forCard:true, cardHost:host, planDate}));
        const owner = selectedMemberId, startView = currentView;
        const current = () => owner === selectedMemberId && currentView === startView && host.isConnected;
        const find = () => {
            if (!current()) return null;
            const day = document.querySelector('#myday-content .pwa-brief-schedule');
            // The full day follows the builder's date selection. Next thing
            // and Needs you only borrow the requested day's painted brief.
            if (day && (id === 'day' || day.dataset.date === date)) return document.querySelector('#myday-content ' + selector);
            // While a dated read settles, the builder's own loading/error
            // surface stays usable. The next paint borrows the day section.
            return id === 'day' && result?.then ? document.getElementById('myday-content') : null;
        };
        const restore = borrow('brief', host, find, !!result?.then);
        if (restore && id === 'day' && result?.then) result.then(loaded => {
            if (loaded === false && current()) {
                restore();
                host.dispatchEvent(new CustomEvent('pwa-card-empty'));
            }
        }).catch(() => {});
        // A dated read can complete after dismiss or a member switch. `take`
        // checks both ownership and mount identity before touching the host.
        if (restore) finishBorrow(host, result, null, () => id === 'day'
            || document.querySelector('#myday-content .pwa-brief-schedule')?.dataset.date === date
            || !!document.querySelector('#myday-content .pwa-brief-error'));
        return restore;
    }
    PwaCards.register('next_thing', {mount:(host, params) => mountBrief('next_thing', host, params)});
    PwaCards.register('needs_you', {mount:(host, params) => mountBrief('needs_you', host, params)});
    PwaCards.register('day', {
        mount:(host, params) => params.through ? summaryDays(host, params, true)
            : params.scope === 'family' && allowed('family') ? summaryDay(host, params, true) : mountBrief('day', host, params),
        summary:(host, params) => params.through ? summaryDays(host, params) : summaryDay(host, params),
    });
    function mountPlanDay(host, params) {
        if (allowed('family') && typeof scheduleData !== 'undefined' && !scheduleData) {
            return waitForSchedule(host, 'Loading drives…', () => mountPlanDay(host, params));
        }
        if (!allowed('family') || typeof pwaRefreshPlan !== 'function'
            || typeof pwaBriefSelectDate !== 'function' || typeof scheduleData === 'undefined'
            || !scheduleData || typeof currentDates === 'undefined') return null;
        const date = dateOf(params.date);
        // A cold Plan card reads its date without selecting a day or view.
        if (!currentDates.includes(date) && (!currentDates.length || (!selectedDriverId
            && !(typeof isKeepingUpAdult === 'function' && isKeepingUpAdult())))) return summaryPlanDay(host, params);
        const reachable = currentDates.includes(date) || !!selectedDriverId
            || (typeof isKeepingUpAdult === 'function' && isKeepingUpAdult());
        if (!reachable) return null;
        const result = prepare('family', () => {
            const selected = pwaBriefSelectDate(date);
            pwaRefreshPlan();
            return selected;
        });
        const find = () => {
            const index = currentDates.indexOf(date);
            return index < 0 ? null : document.querySelector(`#pane-${index} #pane-events`);
        };
        const restore = borrow('plan', host, find, !!result?.then);
        if (restore) finishBorrow(host, result, () => pwaRefreshPlan());
        return restore;
    }
    PwaCards.register('plan_day', {
        mount: mountPlanDay,
        summary(host, params) {
            return summaryPlanDay(host, params);
        },
    });
    function projectsPageState() {
        const section = document.querySelector('#projects-container [x-data]');
        return section && window.Alpine?.$data ? window.Alpine.$data(section) : null;
    }
    function mountProject(host, params) {
        const page = projectsPageState();
        if (!params.project_id || !page || typeof page.openById !== 'function'
            || typeof pwaAdoptProjectsNode !== 'function'
            || (params.board_id && typeof window.mountBoardCard !== 'function')) return null;
        const owner = selectedMemberId;
        let cancelled = false, boardRestore = null;
        const current = () => !cancelled && owner === selectedMemberId;
        const body = document.createElement('div');
        body.className = 'ah-house-surface'; host.append(body);
        const restore = prepare('chores', () => pwaAdoptProjectsNode(body));
        if (typeof restore !== 'function') { body.remove(); return null; }
        // Reset the shared builder only once this mount has a usable surface.
        page.back(); page.creating = false;
        // Keep stale content out while the owning builder verifies and opens the id.
        body.hidden = true;
        const empty = () => {
            if (!current()) return;
            boardRestore?.(); restore(); body.remove();
            host.dispatchEvent(new CustomEvent('pwa-card-empty'));
        };
        Promise.resolve(page.openById(params.project_id, current)).then(() => {
            if (!current()) return;
            if (page.opened !== params.project_id) {
                empty();
                return;
            }
            if (params.board_id) {
                // The shared board sheet owns rendering and every board action.
                document.getElementById('projects-container').style.display = 'none';
                boardRestore = window.mountBoardCard(body, params.project_id, params.board_id,
                    empty);
            }
            body.hidden = false;
        }).catch(empty);
        return () => {
            if (cancelled) return;
            cancelled = true; boardRestore?.(); restore(); body.remove();
        };
    }
    for (const id of ['chores', 'lists', 'tasks', 'projects', 'rewards']) {
        const entry = {mount: function mountHouse(host, params) {
            // A specific list cannot be judged from the empty cold-boot cache.
            // Keep this attempt cancellable, just like an async dated pane.
            if (id === 'lists' && (params.list_id || !allowed('chores')) && typeof fetchHouseLists === 'function'
                && typeof houseListsFetchedFor !== 'undefined' && houseListsFetchedFor !== selectedMemberId
                && pwaIsAdult() && currentMemberRole() !== 'child') {
                const owner = selectedMemberId;
                let cancelled = false, restore = null;
                const read = fetchHouseLists();
                Promise.resolve(read).then(() => {
                    if (cancelled || owner !== selectedMemberId) return;
                    // A failed read is unavailable too; avoid retrying forever.
                    if (houseListsFetchedFor === owner) restore = mountHouse(host, params);
                    if (!restore) host.dispatchEvent(new CustomEvent('pwa-card-empty'));
                }).catch(() => {
                    if (!cancelled && owner === selectedMemberId) host.dispatchEvent(new CustomEvent('pwa-card-empty'));
                });
                return () => { cancelled = true; restore?.(); };
            }
            const grantedList = id === 'lists' && typeof houseLists !== 'undefined' && houseLists.length > 0;
            if ((!allowed('chores') && !grantedList) || !pwaIsAdult() || currentMemberRole() === 'child'
                || typeof pwaMountHouseScreen !== 'function' || typeof pwaHouseholdInputs !== 'function'
                || !pwaHouseholdCards(pwaHouseholdInputs()).some(c => c.id === id)
                || (id === 'projects' && !allowed('projects'))
                || (id === 'chores' && params.segment === 'check' && currentMemberRole() !== 'parent')) return null;
            if ((id === 'lists' && (typeof renderHouseLists !== 'function' || typeof houseSelectList !== 'function'))
                || (id === 'tasks' && typeof renderHouseholdTasks !== 'function')
                || (['chores', 'rewards'].includes(id) && typeof renderChores !== 'function')) return null;
            if (id === 'lists' && params.list_id && !houseLists.some(l => l.id === params.list_id)) return null;
            if (id === 'projects') {
                if (params.project_id || params.board_id) return mountProject(host, params);
                // An unparameterized card is always the directory, even if the
                // shared builder last displayed a project detail.
                const page = projectsPageState();
                if (page) { page.back(); page.creating = false; }
            }
            const nodeId = {chores:'chores-content',rewards:'chores-content',lists:'house-lists',tasks:'house-tasks',projects:'projects-container'}[id];
            if (!document.getElementById(nodeId)) return null;
            const body = document.createElement('div');
            body.className = 'ah-house-surface';
            host.append(body);
            const segment = params.segment === 'available' ? 'open' : params.segment;
            let restore;
            prepare('chores', () => {
                if (id === 'lists') {
                    if (params.list_id) houseSelectList(params.list_id);
                    renderHouseLists();
                } else if (id === 'chores' || id === 'rewards') renderChores(pwaHouseBalances);
                restore = pwaMountHouseScreen(id, segment, body);
            });
            let restored = false;
            return () => {
                if (restored) return;
                restored = true; restore(); body.remove();
            };
        }};
        if (id === 'chores') entry.summary = (host, params) => summaryChores(host, params);
        PwaCards.register(id, entry);
    }
    PwaCards.register('meal', {
        mount:(host, params) => buildMealSurface(host, params, 'full'),
        summary:(host, params) => buildMealSurface(host, params, 'summary'),
    });
    PwaCards.register('fun', {
        mount:(host, params) => (window.PwaFun && typeof window.PwaFun.mount === 'function'
            ? window.PwaFun.mount(host, params) : null),
        summary:(host, params) => (window.PwaFun && typeof window.PwaFun.summary === 'function'
            ? window.PwaFun.summary(host, params) : null),
    });
    function driveRow(params) {
        if (!allowed('myday') || !params?.event_id || typeof pwaRowsFromDom !== 'function') return null;
        const find = () => pwaRowsFromDom(document).find(r => r.kind === 'drive' && r.eventId === params.event_id
            && (!params.leg_id || r.legId === params.leg_id)
            && r.legId && r.primary && r.state !== 'completed') || null;
        let row = find();
        if (!row && typeof scheduleData !== 'undefined' && scheduleData && typeof buildTimeline === 'function') {
            prepare('myday', () => buildTimeline());
            row = find();
        }
        return row;
    }
    PwaCards.register('drive', {mount(host, params) {
        if (!allowed('myday') || !params.event_id || typeof openActionSheet !== 'function'
            || typeof pwaRowsFromDom !== 'function' || typeof pwaDriveRestore !== 'function') return null;
        // The row already names the member's leg, origin and destination.
        // Invoke its own action, substituting only the embedded presentation.
        const row = driveRow(params);
        const node = document.getElementById('action-sheet-content');
        if (!row || !node) return null;
        new Function('openActionSheet', row.primary)((...args) => openActionSheet(...args, {embedded:true}));
        const restore = borrow('drive', host, () => document.getElementById('action-sheet-content'));
        let restored = false;
        return () => {
            if (restored) return;
            restored = true;
            try {
                if (typeof pwaDriveOpen === 'function') pwaDriveOpen.clearing = true;
                pwaDriveRestore();
            } finally {
                if (typeof pwaDriveOpen === 'function') pwaDriveOpen.clearing = false;
                restore();
            }
        };
    }});
})();
