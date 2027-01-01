/* Pure helpers for "What Argyle has learned" (templates/components/house_learned.html).
 * No DOM or fetch calls; loadable in both browser (window.HouseLearned) and Node.
 */
(function (root, factory) {
    const api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    if (root) root.HouseLearned = api;
})(typeof window !== 'undefined' ? window : globalThis, function () {
    'use strict';

    const IMPORTANCE_ORDER = ['urgent', 'important', 'minor'];
    const IMPORTANCE_LABELS = {
        urgent: 'Urgent',
        important: 'Important',
        minor: 'Minor',
    };
    const MODE_LABELS = {
        ask: 'Ask',
        always: 'Always',
        off: 'Off',
    };
    const STAGE_LABELS = {
        reading: 'Reading device history',
        thinking: 'Working out what to watch',
        testing: 'Testing checks against history',
    };
    const SETTINGS_SHORT_KEYS = ['enabled', 'sensitivity', 'quiet_start', 'quiet_end', 'adults'];
    const CLOCK_RE = /^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/;
    const SENSITIVITY_OPTIONS = [
        {
            value: 'low',
            label: 'Low',
            help: 'Only immediate need or danger: doors, leaks, smoke',
        },
        {
            value: 'medium',
            label: 'Medium',
            help: 'Also important things, such as lights left on in an empty building',
        },
        {
            value: 'high',
            label: 'High',
            help: 'Anything',
        },
    ];
    const PIN_GUIDANCE = 'Sign in again with your password on this device, then try once more.';
    const WAITING_TEXT = 'Asks until the device has been seen in the wanted state';
    const UNPROVEN_TEXT = 'Never seen changing, so Argyle does not rely on it';
    const CANNOT_ALWAYS_TEXT = 'Argyle never does this by itself.';
    const FORBIDDEN_TEXT = 'Only parents can see this.';

    function stageLabel(stage) {
        if (!stage) return 'Looking around the house';
        return STAGE_LABELS[stage] || 'Looking around the house';
    }

    function detectorKindLabel(kind, name) {
        const k = String(kind || '').toLowerCase();
        if (k === 'presence') return 'presence detector';
        if (k === 'motion') return 'motion';
        if (k === 'camera_person') return 'camera person';
        if (k === 'camera_motion') return 'camera motion';
        if (k === 'camera') {
            return /\b(person|people|human)\b/i.test(String(name || ''))
                ? 'camera person'
                : 'camera motion';
        }
        return k || 'detector';
    }

    function placeStatusLabel(status) {
        if (status === 'occupied') return 'Someone is there';
        if (status === 'empty') return 'Empty';
        return 'Cannot tell';
    }

    function importanceLabel(importance) {
        return IMPORTANCE_LABELS[importance] || 'Minor';
    }

    function modeLabel(mode) {
        return MODE_LABELS[mode] || 'Ask';
    }

    function answerLabel(item) {
        if (!item) return '';
        if (item.auto) return 'Acted automatically';
        const map = {
            do: 'said yes',
            always: 'said always do this',
            not_now: 'said not this time',
            never: 'said don\'t ask again',
        };
        if (item.answer && map[item.answer]) return map[item.answer];
        const stateMap = {
            open: 'Waiting for answer',
            ended: 'Ended',
            failed: 'Did not finish',
            silent: 'Silent',
            answered: 'Answered',
        };
        return stateMap[item.state] || String(item.state || '');
    }

    function silentReasonText(check) {
        // An offer's own buttons say what happens next.
        if (!check || check.speaks || check.habit_offer || !check.silent_reason) return '';
        return String(check.silent_reason);
    }

    function waitingText(check) {
        return check && check.waiting ? WAITING_TEXT : '';
    }

    function forMinutesText(minutes) {
        const n = Number(minutes) || 0;
        if (n <= 0) return '';
        return n === 1 ? 'For 1 minute' : 'For ' + n + ' minutes';
    }

    function historyDaysText(days) {
        const n = Number(days) || 0;
        if (n <= 0) return '';
        return n === 1 ? 'Tested on 1 day of history' : 'Tested on ' + n + ' days of history';
    }

    function watchingCount(checks) {
        if (typeof checks === 'number') return Math.max(0, checks);
        return (checks || []).filter(c => c && c.speaks).length;
    }

    function watchingCountText(checks) {
        const n = watchingCount(checks);
        return n === 1 ? 'Watching 1 check' : 'Watching ' + n + ' checks';
    }

    function replaySummary(replay) {
        const r = replay || {};
        const days = Number(r.days) || 0;
        if ((r.status === 'ready' || r.status === 'frequent') && days > 0) {
            const count = Number(r.asks_count || 0);
            const timesWord = count === 1 ? 'time' : 'times';
            const daysWord = days === 1 ? 'day' : 'days';
            return {
                tested: true,
                text: r.drives_assumed ? 'The rest of this was true on ' + (r.true_days || 0) + ' of ' + (r.tested_days ?? days) + ' days. It asks only before a drive.' : 'Would have asked ' + count + ' ' + timesWord + ' in ' + days + ' ' + daysWord,
                recent: !r.drives_assumed && Array.isArray(r.recent) ? r.recent.slice(0, 5) : [],
            };
        }
        return {
            tested: false,
            text: r.reason ? String(r.reason) : 'Not tested on history yet.',
            recent: [],
        };
    }

    function sensitivityOptions() {
        return SENSITIVITY_OPTIONS.map(o => ({ ...o }));
    }

    function stripState(overview) {
        if (!overview || !overview.connected) return 'disconnected';
        if (!overview.settings || !overview.settings.enabled) return 'off';
        if (overview.finder && overview.finder.running) return 'looking';
        if (!overview.started) return 'ready';
        return 'watching';
    }

    function lookingProgress(finder) {
        const f = finder || {};
        const done = Math.max(0, Number(f.done) || 0);
        const total = Math.max(0, Number(f.total) || 0);
        const roomsDone = Math.max(0, Number(f.rooms_done) || 0);
        const roomsTotal = Math.max(0, Number(f.rooms_total) || 0);
        const itemsText = total > 0 ? done + ' of ' + total : '';
        const roomsText = roomsTotal > 0 ? roomsDone + ' of ' + roomsTotal + ' rooms' : '';
        let percent = 0;
        if (total > 0) percent = Math.min(100, Math.round((done / total) * 100));
        else if (roomsTotal > 0) percent = Math.min(100, Math.round((roomsDone / roomsTotal) * 100));
        return {
            stageText: stageLabel(f.stage),
            itemsText,
            roomsText,
            percent,
        };
    }

    function isWorkRunning(overview) {
        if (!overview || !overview.connected) return false;
        if (overview.settings && !overview.settings.enabled) return false;
        if (overview.finder && overview.finder.running) return true;
        if (overview.request && overview.request.state === 'looking') return true;
        const checks = overview.checks || [];
        return checks.some(c =>
            c && c.replay && c.replay.status === 'untested' &&
            /waiting for replay/i.test(String(c.replay.reason || ''))
        );
    }

    function pollIntervalMs(overview) {
        return isWorkRunning(overview) ? 3000 : 60000;
    }

    function filterCounts(checks) {
        const list = checks || [];
        const counts = { all: list.length, new: 0, asking: 0, always: 0, off: 0 };
        for (const c of list) {
            if (!c) continue;
            if (c.new) counts.new += 1;
            if (c.mode === 'ask') counts.asking += 1;
            else if (c.mode === 'always') counts.always += 1;
            else if (c.mode === 'off') counts.off += 1;
        }
        return counts;
    }

    function _impRank(imp) {
        const idx = IMPORTANCE_ORDER.indexOf(imp);
        return idx === -1 ? IMPORTANCE_ORDER.length : idx;
    }

    function _compareChecks(a, b, byImportance) {
        if (byImportance) {
            const diff = _impRank(a.importance) - _impRank(b.importance);
            if (diff !== 0) return diff;
        }
        const t = String(a.title || '').localeCompare(String(b.title || ''), undefined, { sensitivity: 'base' });
        if (t !== 0) return t;
        return String(a.id || '').localeCompare(String(b.id || ''));
    }

    function habitSummary(check) {
        const h = check && check.habit;
        const group = h && Array.isArray(h.days) ? (h.days.join(',') === 'mon,tue,wed,thu,fri' ? (h.night ? 'Monday to Friday nights. ' : 'Monday to Friday. ') : h.days.join(',') === 'sat,sun' ? (h.night ? 'Weekend nights. ' : 'Weekends. ') : 'Every day. ') : '';
        return h ? group + 'Done by hand on ' + h.days_done + ' of ' + h.days_counted + ' days, around ' + h.around : '';
    }

    function groupChecks(checks, filter) {
        const mode = filter || 'all';
        const filtered = (checks || []).filter(c => {
            if (!c) return false;
            if (mode === 'new') return !!c.new;
            if (mode === 'asking') return c.mode === 'ask';
            if (mode === 'always') return c.mode === 'always';
            if (mode === 'off') return c.mode === 'off';
            return true;
        });

        if (mode === 'off' && !filtered.some(c => c.habit_offer)) {
            if (!filtered.length) return [];
            return [{
                key: 'off',
                label: 'Off',
                foldable: true,
                defaultFolded: false,
                items: filtered.slice().sort((a, b) => _compareChecks(a, b, false)),
            }];
        }

        const buckets = {
            habits: [],
            new: [],
            urgent: [],
            important: [],
            minor: [],
            off: [],
        };
        for (const c of filtered) {
            if (c.habit_offer) {
                buckets.habits.push(c);
            } else if (c.new) {
                buckets.new.push(c);
            } else if (c.mode === 'off') {
                buckets.off.push(c);
            } else if (c.importance === 'urgent') {
                buckets.urgent.push(c);
            } else if (c.importance === 'important') {
                buckets.important.push(c);
            } else {
                buckets.minor.push(c);
            }
        }

        const defs = [
            { key: 'habits', label: 'Habits you could hand over', foldable: false, defaultFolded: false, byImp: false },
            { key: 'new', label: 'New', foldable: false, defaultFolded: false, byImp: true },
            { key: 'urgent', label: 'Urgent', foldable: false, defaultFolded: false, byImp: false },
            { key: 'important', label: 'Important', foldable: false, defaultFolded: false, byImp: false },
            { key: 'minor', label: 'Minor', foldable: false, defaultFolded: false, byImp: false },
            { key: 'off', label: 'Off', foldable: true, defaultFolded: true, byImp: false },
        ];
        const out = [];
        for (const d of defs) {
            if (!buckets[d.key].length) continue;
            out.push({
                key: d.key,
                label: d.label,
                foldable: d.foldable,
                defaultFolded: d.defaultFolded,
                items: buckets[d.key].sort((a, b) => _compareChecks(a, b, d.byImp)),
            });
        }
        return out;
    }

    function settingsPayload(values) {
        const src = values || {};
        const body = {};
        for (const key of SETTINGS_SHORT_KEYS) {
            const full = 'house_watch_' + key;
            const raw = src[key] !== undefined ? src[key] : src[full];
            if (raw === undefined) continue;
            if (key === 'enabled' || key === 'adults') body[key] = !!raw;
            else body[key] = String(raw);
        }
        return body;
    }

    function checkModePayload(mode) {
        return { mode: String(mode) };
    }

    function automaticPayload(entityId, automatic, checkId) {
        const body = { entity_id: entityId, automatic };
        if (checkId) body.check_id = checkId;
        return body;
    }

    function automaticButtonLabel(automatic) {
        return automatic ? 'Ask about it' : 'Comes on by itself';
    }

    function clearHoursPayload() {
        return { between: null };
    }

    function checkEditPayload(draft, original) {
        const d = draft || {};
        const orig = original || {};
        const body = {};

        if (d.importance !== undefined && d.importance !== orig.importance) {
            body.importance = String(d.importance);
        }

        if (d.for_minutes !== undefined && d.for_minutes !== '') {
            const raw = String(d.for_minutes).trim();
            if (!/^\d+$/.test(raw)) {
                return { error: 'Wait time must be a whole number of minutes (0 to 1440).' };
            }
            const mins = parseInt(raw, 10);
            if (mins < 0 || mins > 1440) {
                return { error: 'Wait time must be between 0 and 1440 minutes.' };
            }
            if (mins !== (Number(orig.for_minutes) || 0)) {
                body.for_minutes = mins;
            }
        }

        const start = String(d.between_start || '').trim();
        const end = String(d.between_end || '').trim();
        const origStart = orig.between ? String(orig.between.start || '') : '';
        const origEnd = orig.between ? String(orig.between.end || '') : '';
        if (start || end) {
            if (!start || !end) {
                return { error: 'Set both a start and an end time, or clear the hours.' };
            }
            if (!CLOCK_RE.test(start) || !CLOCK_RE.test(end)) {
                return { error: 'Use HH:MM times.' };
            }
            if (start === end) {
                return { error: 'Start and end times must be different.' };
            }
            if (start !== origStart || end !== origEnd) {
                body.between = { start, end };
            }
        } else if (orig.between) {
            body.between = null;
        }

        return { body: Object.keys(body).length ? body : null };
    }

    function watchForPayload(text) {
        const trimmed = String(text || '').trim();
        if (!trimmed) return { error: 'Say what Argyle should watch for.' };
        return { body: { text: trimmed } };
    }

    function placeEditPayload(draft) {
        const d = draft || {};
        const name = String(d.name || '').trim();
        if (!name) return { error: 'A place needs a name.' };
        if (name.length > 60) return { error: 'A place name must be 60 characters or fewer.' };
        const sources = (d.sources || []).map(s => ({
            entity_id: String(s.entity_id),
            kind: String(s.kind),
        }));
        const signs = (d.signs || []).map(s => (typeof s === 'string' ? s : String(s.entity_id)));
        return {
            body: {
                name,
                outdoor: !!d.outdoor,
                sources,
                signs,
            },
        };
    }

    function detectorOptions(places, looseDetectors, targetPlaceId, currentSourceIds) {
        const taken = new Set(currentSourceIds || []);
        const loose = [];
        for (const d of (looseDetectors || [])) {
            if (!d || taken.has(d.entity_id)) continue;
            loose.push({
                entity_id: d.entity_id,
                name: d.name,
                kind: d.kind,
                kindLabel: detectorKindLabel(d.kind, d.name),
                fromPlaceId: null,
                fromPlaceName: null,
            });
        }
        const movable = [];
        for (const p of (places || [])) {
            if (!p || p.id === targetPlaceId) continue;
            for (const s of (p.sources || [])) {
                if (!s || taken.has(s.entity_id)) continue;
                movable.push({
                    entity_id: s.entity_id,
                    name: s.name,
                    kind: s.kind,
                    kindLabel: detectorKindLabel(s.kind, s.name),
                    fromPlaceId: p.id,
                    fromPlaceName: p.name,
                });
            }
        }
        return { loose, movable };
    }

    function isStickyCheckReply(prevMode, requestedMode, reply) {
        if (!reply) return false;
        if (prevMode === 'always' && reply.check && reply.check.mode === 'ask' && requestedMode !== 'ask') {
            return true;
        }
        return /back to ask/i.test(String(reply.message || ''));
    }

    function placeReplyNotices(reply) {
        const r = reply || {};
        const reverted = Array.isArray(r.reverted) ? r.reverted.slice() : [];
        const blind = Array.isArray(r.blind) ? r.blind.slice() : [];
        const automatic = Array.isArray(r.automatic) ? r.automatic.slice() : [];
        return {
            message: r.message ? String(r.message) : 'Place updated.',
            reverted,
            blind,
            automatic,
            sticky: reverted.length > 0 || blind.length > 0,
        };
    }

    function parseError(status, payload, fallback) {
        const detail = (payload && typeof payload.detail === 'string' && payload.detail)
            ? payload.detail
            : (fallback || 'That did not work.');
        const needs = payload && payload.needs ? String(payload.needs) : null;
        return {
            detail,
            needs,
            needsPin: status === 403 && needs === 'pin',
            conflict: status === 409,
            forbidden: status === 403 && needs !== 'pin',
        };
    }

    function formatTimestamp(ts) {
        if (!ts) return '';
        try {
            const ms = ts > 1e12 ? ts : ts * 1000;
            const d = new Date(ms);
            if (Number.isNaN(d.getTime())) return '';
            return d.toLocaleString(undefined, {
                weekday: 'short',
                month: 'short',
                day: 'numeric',
                hour: 'numeric',
                minute: '2-digit',
            });
        } catch (e) {
            return '';
        }
    }

    function formatIsoTime(iso) {
        if (!iso) return '';
        try {
            const d = new Date(iso);
            if (Number.isNaN(d.getTime())) return String(iso);
            return d.toLocaleString(undefined, {
                weekday: 'short',
                month: 'short',
                day: 'numeric',
                hour: 'numeric',
                minute: '2-digit',
            });
        } catch (e) {
            return String(iso);
        }
    }

    /* "Thu, Dec 24, 2:05 PM to 2:18 PM": the day is said once when it is one day. */
    function formatIsoRange(at, until) {
        const start = formatIsoTime(at);
        if (!until) return start;
        const a = new Date(at);
        const b = new Date(until);
        if (Number.isNaN(a.getTime()) || Number.isNaN(b.getTime()) || a.toDateString() !== b.toDateString()) {
            return start + ' to ' + formatIsoTime(until);
        }
        return start + ' to ' + b.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
    }

    return {
        PIN_GUIDANCE,
        WAITING_TEXT,
        UNPROVEN_TEXT,
        CANNOT_ALWAYS_TEXT,
        FORBIDDEN_TEXT,
        stageLabel,
        detectorKindLabel,
        placeStatusLabel,
        importanceLabel,
        modeLabel,
        answerLabel,
        silentReasonText,
        waitingText,
        forMinutesText,
        historyDaysText,
        watchingCount,
        watchingCountText,
        replaySummary,
        sensitivityOptions,
        stripState,
        lookingProgress,
        isWorkRunning,
        pollIntervalMs,
        filterCounts,
        groupChecks,
        habitSummary,
        settingsPayload,
        checkModePayload,
        automaticPayload,
        automaticButtonLabel,
        clearHoursPayload,
        checkEditPayload,
        watchForPayload,
        placeEditPayload,
        detectorOptions,
        isStickyCheckReply,
        placeReplyNotices,
        parseError,
        formatTimestamp,
        formatIsoTime,
        formatIsoRange,
    };
});
