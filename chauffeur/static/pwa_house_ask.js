/* House questions: server-owned wording, shared full and compact builder. */
function pwaHouseAskAllowed() {
    return typeof currentMemberRole === 'function' && ['parent', 'adult'].includes(currentMemberRole())
        && !document.documentElement.hasAttribute('data-panel')
        && !new URLSearchParams(location.search).has('panel');
}
function pwaHouseAskRows(rows, id) {
    if (id) return rows.filter(a => a.id === id);
    return rows.filter(a => a.state === 'open').slice().sort((a,b) =>
        Number(b.importance === 'urgent') - Number(a.importance === 'urgent') || (b.opened_ts || 0) - (a.opened_ts || 0));
}
function pwaHouseAskState(a, id) {
    if (String(id || a?.id || '').startsWith('test-')) return 'This was a test. A real question shows its buttons here.';
    if (!a) return 'This question is no longer here.';
    const result = a.result ? (typeof a.result === 'string' ? a.result : a.result.message || a.result.detail || a.result.status || '') : '';
    const words = {do:'said yes', always:'said always do this', not_now:'said not this time', never:"said don't ask again"};
    if (a.state === 'gone') return 'This question is no longer here.';
    if (a.auto) return [a.result_status !== 'done' ? 'I tried this by myself' : 'I did this by myself', result].filter(Boolean).join('. ');
    if (a.answered_by) return [a.answered_by + ' answered: ' + (words[a.answer] || 'answer recorded'), result].filter(Boolean).join('. ');
    if (a.state === 'ended' && !a.answer) return 'This is over. Nothing to do.';
    return result;
}
// Cards on screen whose question this person just answered. Argyle home keeps
// its greeting still while one is there, or the result would vanish unseen.
let pwaHouseAskShowing = 0;
function pwaMountHouseAsk(host, params) {
    if (!pwaHouseAskAllowed()) return null;
    const base = typeof apiBase !== 'undefined' ? apiBase : '/';
    const owner = typeof selectedMemberId !== 'undefined' ? selectedMemberId : null;
    let closed = false, answered = false, timer = null, reading = false, denied = false;
    let rows = [], loaded = false, accepted = 0;
    const entries = new Map();
    const wrap = document.createElement('div'); wrap.className = 'ah-house-asks';
    wrap.setAttribute('data-no-show-all', '1');  // the card already shows everything
    host.append(wrap);
    const alive = () => !closed && (typeof selectedMemberId === 'undefined' || owner === selectedMemberId);
    const text = (tag, value, cls) => { const n = document.createElement(tag); n.textContent = value || ''; if(cls) n.className = cls; return n; };
    function schedule() {
        clearTimeout(timer); timer = null;
        if (!alive() || document.hidden || denied) return;
        // Offline too, the wait ends: render() is not reached without an answer.
        for (const e of entries.values()) if (e.until && Date.now() >= e.until) expire(e);
        const waiting = [...entries.values()].some(e => e.local && e.acting && !e.row?.result);
        const open = rows.some(a => a.state === 'open');
        timer = setTimeout(read, waiting && [...entries.values()].some(e => e.until) ? 3000 : open || waiting ? 10000 : 30000);
    }
    function expire(e) { e.until = null; e.message = 'Still checking. ' + (e.row.always_tell ? 'You will get a notification with the result.' : 'The result will show here.'); say(e); }
    function say(e) {
        // My own answer needs no "Quill answered"; a result replaces the "sent" line.
        const own = e.local ? (e.acting && e.row.result ? pwaHouseAskState({result:e.row.result}) : e.message)
            : [e.message, pwaHouseAskState(e.row)].filter(Boolean).join(' ');
        const line = [e.offline ? 'Could not reach the house. Try again.' : '', own].filter(Boolean).join(' ');
        if (e.status.textContent !== line) e.status.textContent = line;
    }
    function render() {
        if (denied) return;
        const chosen = pwaHouseAskRows(rows, params.id);
        for (const e of entries.values()) if (!chosen.some(a => a.id === e.row.id)) {
            if (loaded && !e.local && !rows.some(a => a.id === e.row.id)) {
                e.row = {...e.row, state:'gone', buttons:[], result:null}; e.message = '';
            }
            chosen.push(e.row);
        }
        let empty = wrap.querySelector('.ah-house-empty');
        if (!chosen.length) {
            if (!empty) { empty = text('p','', 'ah-house-empty'); wrap.append(empty); }
            empty.textContent = !loaded ? 'Looking…' : params.id ? pwaHouseAskState(null, params.id) : 'No open house questions.';
        } else empty?.remove();
        for (const row of chosen) {
            let e = entries.get(row.id);
            if (!e) {
                const node = text('section','', 'ah-house-question');
                const title = text('p','', 'ah-house-question-text'), mark = text('span','', 'ah-house-mark pwa-pill hot');
                const actions = document.createElement('div'), status = text('p','', 'ah-house-status'); status.setAttribute('role','status');
                node.append(mark,title,actions,status);
                // A new question takes its place in the order; those on screen stay put.
                const later = chosen.slice(chosen.indexOf(row) + 1).map(a => entries.get(a.id)).find(Boolean);
                if (later) wrap.insertBefore(node, later.node); else wrap.append(node);
                e = {node,title,mark,actions,status,row,signature:null,busy:false,local:false}; entries.set(row.id,e);
            }
            e.row = row;
            if (row.result) e.until = null;
            if (e.until && Date.now() >= e.until) expire(e);
            const signature = JSON.stringify(row);
            if (signature !== e.signature) {
                e.signature = signature; e.title.textContent = row.text || '';
                e.mark.textContent = row.importance === 'urgent' && row.state === 'open' ? 'Urgent' : '';
                const buttons = row.state === 'open' && !String(row.id).startsWith('test-') && !e.local ? row.buttons || row.view?.buttons || [] : [];
                // Keep identical button nodes across all reads, including text-only updates.
                const key = JSON.stringify(buttons);
                if (e.buttonsKey !== key) {
                    e.buttonsKey = key; e.actions.replaceChildren(); let primary = false;
                    for (const b of buttons) {
                        const btn = document.createElement('button'); btn.type = 'button';
                        btn.className = 'ah-house-answer' + (b.answer === 'do' && !primary ? ' ah-house-answer-primary' : '');
                        if (b.answer === 'do') primary = true;
                        btn.append(text('span',b.label),text('span',b.effect,'ah-house-effect'));
                        btn.onclick = () => answer(e,b.answer); e.actions.append(btn);
                    }
                }
            }
            for (const b of e.actions.children) b.disabled = e.busy || e.local;
            say(e);
        }
    }
    async function read() {
        clearTimeout(timer); timer = null;
        if (!alive() || document.hidden || reading || denied || String(params.id || '').startsWith('test-')) return;
        reading = true; const began = accepted;
        try {
            const res = await fetch(base + 'api/house-watch/asks');
            if (!alive() || began !== accepted) return;
            if (res.status === 403) {
                denied = true; rows = []; entries.clear();
                if (answered) { answered = false; pwaHouseAskShowing -= 1; }
                wrap.replaceChildren(text('p', 'You do not have access to house questions.')); return;
            }
            if (!res.ok) throw Error();
            const data = await res.json(); if (!alive() || began !== accepted) return;
            wrap.querySelector('.ah-house-retry')?.remove();
            rows = data.asks || []; loaded = true;
            for (const e of entries.values()) { e.offline = false; const fresh = rows.find(a => a.id === e.row.id); if (fresh) {
                if (fresh.state === 'open' && e.local) { e.local = false; e.acting = false; e.until = null; e.message = ''; e.signature = null; }
                e.row = fresh;
            } }
            if (answered && ![...entries.values()].some(e => e.local)) { answered = false; pwaHouseAskShowing -= 1; }
            render();
        } catch (_) {
            if (alive() && began === accepted) {
                if (!wrap.querySelector('.ah-house-retry')) {
                    const retry = text('button', entries.size ? 'Try again' : 'Could not reach the house. Try again.', 'ah-house-retry');
                    retry.type = 'button'; retry.onclick = () => void read(); wrap.append(retry);
                }
                for (const e of entries.values()) { e.offline = true; say(e); }
            }
        } finally { reading = false; schedule(); }
    }
    async function answer(e, value) {
        if (!alive() || denied || e.busy || e.local || e.row.state !== 'open') return;
        e.busy = true; e.message = ''; e.offline = false; render();
        const post = async () => {
            const res = await fetch(base + 'api/house-watch/asks/' + encodeURIComponent(e.row.id) + '/answer', {
                method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({answer:value})});
            return [res, await res.json()];
        };
        try {
            let [res, data] = await post(); if (!alive()) return;
            if (res.status === 403 && data.needs === 'pin' && typeof pwaProveMember === 'function' && await pwaProveMember()) {
                if (!alive()) return;
                [res, data] = await post(); if (!alive()) return;
            }
            if (denied) return;
            if (!res.ok) {
                e.message = typeof data.detail === 'string' ? data.detail : 'That did not work.';
                if ([404,409,410].includes(res.status)) await read();
            } else {
                accepted += 1;
                if (!answered) { answered = true; pwaHouseAskShowing += 1; }
                e.local = true; e.acting = ['do','always'].includes(value); e.message = data.message || ''; if (data.result) e.row = {...e.row,result:data.result};
                if (e.acting && !data.result) e.until = Date.now() + 90000;
                await read();
            }
        } catch (_) { if (alive()) e.offline = true; }
        finally { e.busy = false; if (alive()) { render(); schedule(); } }
    }
    function visibility() { clearTimeout(timer); timer = null; if (!document.hidden) void read(); }
    document.addEventListener('visibilitychange', visibility);
    if (String(params.id || '').startsWith('test-')) wrap.append(text('p',pwaHouseAskState(null,params.id)));
    else { render(); void read(); }
    return () => { if (closed) return; closed = true; if (answered) pwaHouseAskShowing -= 1; clearTimeout(timer); document.removeEventListener('visibilitychange',visibility); wrap.remove(); };
}
if (typeof PwaCards !== 'undefined' && PwaCards) PwaCards.register('house_ask', {mount:pwaMountHouseAsk, summary:pwaMountHouseAsk});
