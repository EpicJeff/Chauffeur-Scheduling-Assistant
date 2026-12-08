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
    function dateOf(value) {
        if (!value || value === 'today') return todayStr();
        if (value !== 'tomorrow') return value;
        const date = new Date(todayStr() + 'T12:00:00'); date.setDate(date.getDate() + 1);
        return date.getFullYear() + '-' + String(date.getMonth() + 1).padStart(2, '0')
            + '-' + String(date.getDate()).padStart(2, '0');
    }
    function mountBrief(id, host, params) {
        if (!allowed('myday') || typeof pwaRenderBrief !== 'function'
            || typeof pwaBriefSelectDate !== 'function' || !document.getElementById('myday-content')) return null;
        const date = id === 'day' ? dateOf(params.date) : todayStr();
        const selector = {next_thing:'.pwa-hero', needs_you:'.pwa-brief-needs', day:'.pwa-brief-schedule'}[id];
        const result = prepare('myday', () => pwaBriefSelectDate(date));
        const find = () => {
            const day = document.querySelector('#myday-content .pwa-brief-schedule');
            // The full day follows the builder's date selection. Next thing
            // and Needs you only borrow the requested day's painted brief.
            if (day && (id === 'day' || day.dataset.date === date)) return document.querySelector('#myday-content ' + selector);
            // While a dated read settles, the builder's own loading/error
            // surface stays usable. The next paint borrows the day section.
            return id === 'day' && result?.then ? document.getElementById('myday-content') : null;
        };
        const restore = borrow('brief', host, find, !!result?.then);
        // A dated read can complete after dismiss or a member switch. `take`
        // checks both ownership and mount identity before touching the host.
        if (restore) finishBorrow(host, result, null, () => id === 'day'
            || document.querySelector('#myday-content .pwa-brief-schedule')?.dataset.date === date
            || !!document.querySelector('#myday-content .pwa-brief-error'));
        return restore;
    }
    for (const id of ['next_thing', 'needs_you', 'day']) {
        PwaCards.register(id, {mount:(host, params) => mountBrief(id, host, params)});
    }
    PwaCards.register('plan_day', {mount(host, params) {
        if (!allowed('family') || typeof pwaRefreshPlan !== 'function'
            || typeof pwaBriefSelectDate !== 'function' || typeof scheduleData === 'undefined'
            || !scheduleData || typeof currentDates === 'undefined' || !currentDates.length) return null;
        const date = dateOf(params.date);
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
    }});
    for (const id of ['chores', 'lists', 'tasks', 'projects', 'rewards']) {
        PwaCards.register(id, {mount: function mountHouse(host, params) {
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
        }});
    }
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
