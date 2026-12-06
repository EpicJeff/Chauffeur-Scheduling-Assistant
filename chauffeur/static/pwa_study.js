// Study aids phone pages (Canvas modules + scanned worksheets):
// - Class Units list, Unit page (study sheet, flashcards, practice tests,
//   Coming up, Materials with taught line & worksheet management, Update now)
// - Card runner (unit flashcards and My Day's today's cards)
// - Practice test runner (including test-to-unit picker, New practice test,
//   Take another, and Try the missed ones)
// - Add worksheet (1-6 photos -> read -> editable review -> save)
//
// Loaded by app.html after pwa_school.js; reuses its globals (apiBase,
// selectedMemberId, mfEscape, pwaIsAdult, schoolDayHeading, _pwaModal,
// promptInput, promptChoice, promptConfirm, showGlobalAlert,
// refreshTodaySurfaces). Every server string is escaped with mfEscape; every
// fetch uses `${apiBase}api/study/...`; never uses browser dialogs.

let pwaStudy = null; // {memberId, gen, stack: [{id, type, ...}]}
let pwaStudyGen = 0;
let pwaStudyFrameSeq = 0;

const STUDY_FIELD = 'w-full bg-gray-950 border border-gray-700 rounded-xl p-3 text-gray-100 text-[16px] focus:outline-none focus:border-blue-500 disabled:opacity-60';
const STUDY_BTN_PRIMARY = 'px-4 py-2.5 min-h-[44px] rounded-xl bg-indigo-600 text-white text-sm font-bold disabled:opacity-60';
const STUDY_BTN_GREEN = 'px-4 py-2.5 min-h-[44px] rounded-xl bg-green-600 text-white text-sm font-bold disabled:opacity-60';
const STUDY_BTN_SEC = 'study-btn-secondary px-3 py-2 min-h-[44px] rounded-xl bg-gray-800 border border-gray-700 text-gray-200 text-sm font-bold disabled:opacity-60';
const STUDY_BTN_SM = 'px-3 py-2 min-h-[44px] rounded-lg bg-gray-700 text-gray-100 text-xs font-bold disabled:opacity-60';

// One row builder for the briefing card and a parent's School list.
const studyEveStates = new Map();
function studyEveKey(row) {
    return JSON.stringify([selectedMemberId, new Date().toDateString(), row.member_id, row.task_id]);
}

function studyEveRowHtml(row, options = {}) {
    const state = studyEveStates.get(studyEveKey(row)) || {};
    const review = row.action === 'review';
    const school = options.surface === 'school';
    const prefix = row.member_name ? `${row.member_name} · ` : '';
    let label = row.label || '';
    if (school && prefix && label.startsWith(prefix)) label = label.slice(prefix.length);
    const cardClass = school ? 'rounded-lg bg-gray-800 px-2.5 py-1.5' : 'rounded-xl bg-gray-800 p-3';
    return `<div data-study-eve-row data-study-eve-surface="${school ? 'school' : 'card'}" class="${cardClass} flex flex-col gap-2">
        <div class="text-sm text-gray-100 leading-snug">${mfEscape(label)}</div>
        <button type="button" data-study-eve-action="${review ? 'review' : 'pick_unit'}"
            data-member-id="${mfEscape(row.member_id)}" data-task-id="${mfEscape(row.task_id)}"
            onclick="studyEveAct(this)" ${(state.busy || state.sent) && review ? 'disabled' : ''}
            class="${STUDY_BTN_SEC}">${review ? (state.sent ? 'Sent' : state.busy ? 'Sending…' : 'Send short review') : 'Pick unit'}</button>
        <div data-study-eve-message role="status" class="text-xs text-gray-300" ${state.message ? '' : 'hidden'}>${mfEscape(state.message || '')}</div>
    </div>`;
}

function renderStudyEveRows(tests, options = {}) {
    if (!Array.isArray(tests) || !tests.length) return '';
    return `<div data-study-eve class="flex flex-col gap-2 mb-3">${tests.map(row => studyEveRowHtml(row, options)).join('')}</div>`;
}

function studyEveSync(row) {
    const state = studyEveStates.get(studyEveKey(row)) || {};
    document.querySelectorAll('[data-study-eve-action="review"]').forEach(btn => {
        if (btn.dataset.memberId !== row.member_id || btn.dataset.taskId !== row.task_id) return;
        btn.disabled = !!(state.busy || state.sent);
        btn.textContent = state.sent ? 'Sent' : state.busy ? 'Sending…' : 'Send short review';
        const message = btn.closest('[data-study-eve-row]')?.querySelector('[data-study-eve-message]');
        if (message) {
            message.hidden = !state.message;
            message.textContent = state.message || '';
        }
    });
}

async function studyEveAct(btn) {
    const row = {member_id: btn.dataset.memberId, task_id: btn.dataset.taskId};
    if (btn.dataset.studyEveAction === 'pick_unit') {
        // The test page owns linking, its class filter and the empty-unit path.
        pwaStudyOpenTest(row.member_id, row.task_id, {pick_units: true});
        return;
    }
    const key = studyEveKey(row);
    const state = studyEveStates.get(key) || {};
    if (state.busy || state.sent) return;
    state.busy = true;
    state.message = '';
    studyEveStates.set(key, state);
    studyEveSync(row);
    try {
        const result = await studyFetchJson(`tests/${encodeURIComponent(row.task_id)}/short-review`, {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({member_id: row.member_id})
        });
        if (result.status === 'empty') state.message = result.message;
        else if (result.test_id) state.sent = true;
        else throw new Error('Could not send the short review.');
    } catch (e) {
        showGlobalAlert(studyErrorMessage(e, 'Could not send the short review.'));
    } finally {
        state.busy = false;
        studyEveSync(row);
    }
}

function studyEveSchoolHtml(data) {
    if (!['parent', 'adult'].includes(currentMemberRole())) return '';
    if (data?.error) return `<div class="text-sm text-gray-300 mb-3">Could not load the test check. <button type="button" onclick="pwaSchoolLoad()" class="${STUDY_BTN_SEC}">Retry</button></div>`;
    return renderStudyEveRows((data?.rows || []).map((row, i) => ({
        task_id: row.task_id, member_id: row.member_id, label: data.lines[i], member_name: row.member?.name,
        action: row.ready === 'no_aids' ? 'pick_unit' : 'review'
    })), {surface: 'school'});
}

function studyDateLabel(iso) {
    if (!iso) return '';
    if (typeof schoolDayHeading === 'function') return schoolDayHeading(iso);
    const d = new Date(iso + 'T12:00:00');
    return Number.isNaN(d.getTime()) ? String(iso)
        : d.toLocaleDateString(undefined, {weekday: 'short', month: 'short', day: 'numeric'});
}

function studyLocalTime(iso) {
    if (!iso) return '';
    try {
        const d = new Date(iso);
        if (Number.isNaN(d.getTime())) return String(iso);
        return d.toLocaleTimeString(undefined, {hour: 'numeric', minute: '2-digit'});
    } catch (e) {
        return String(iso);
    }
}

function studyProgressHtml(progress) {
    const known = Number(progress?.known || 0);
    const learning = Number(progress?.learning || 0);
    const notStarted = Number(progress?.not_started || 0);
    const total = Number(progress?.total ?? (known + learning + notStarted));
    const kp = total > 0 ? (known / total) * 100 : 0;
    const lp = total > 0 ? (learning / total) * 100 : 0;
    return `
        <div class="w-full" data-study-progress-wrap>
            <div class="h-2 w-full rounded-full bg-gray-700 overflow-hidden flex" aria-hidden="true">
                ${kp > 0 ? `<span style="width:${kp}%;background:#10b981"></span>` : ''}
                ${lp > 0 ? `<span style="width:${lp}%;background:#f59e0b"></span>` : ''}
            </div>
            <div class="text-xs font-semibold text-gray-400 mt-1" data-study-progress>Known ${known} · Learning ${learning} · Not started ${notStarted}</div>
        </div>`;
}

function studyCoverageLineHtml(coverage) {
    const points = Number(coverage?.points || 0);
    if (points <= 0) return '';
    const building = Number(coverage?.building || 0);
    const notCovered = Number(coverage?.not_covered || 0);
    const parts = [`${points} point${points === 1 ? '' : 's'}`];
    if (building > 0) parts.push(`${building} being built`);
    if (notCovered > 0) parts.push(`${notCovered} not covered`);
    if (building <= 0 && notCovered <= 0) parts.push('all covered');
    return `<div class="text-xs font-semibold text-gray-400 leading-snug" data-study-coverage>${mfEscape(parts.join(' · '))}</div>`;
}

function studyCoversSummary(cover) {
    const topics = Array.isArray(cover?.topics) ? cover.topics.filter(t => t && t.name) : [];
    if (!topics.length) return '';
    const shown = topics.slice(0, 3).map(t => t.name);
    let line = `Covers: ${shown.join(', ')}`;
    if (topics.length > 3) {
        line += `, +${topics.length - 3} more`;
    }
    const gaps = Number(cover?.gaps || 0);
    if (gaps > 0) {
        line += ` · ${gaps} gap${gaps === 1 ? '' : 's'}`;
    }
    return line;
}

function studyCoversHtml(cover, kind) {
    const summary = studyCoversSummary(cover);
    if (!summary) return '';
    const topics = cover.topics.filter(t => t && t.name);
    const rows = topics.map(t => {
        const pts = Number(t.points || 0);
        const missing = Array.isArray(t.missing) ? t.missing.filter(Boolean) : [];
        const comingBadge = t.coming_up
            ? '<span class="text-xs font-bold px-2 py-0.5 rounded-full bg-gray-700 text-gray-300 shrink-0">coming up</span>'
            : '';
        const missingHtml = missing.length ? `
            <div class="flex flex-col gap-0.5 pl-5" data-study-covers-missing>
                ${missing.map(m => `<div class="text-xs font-semibold text-amber-300 leading-snug">${m.state === 'building' ? 'Being built' : 'Not covered'}: ${mfEscape(m.text ?? m)}</div>`).join('')}
            </div>` : '';
        return `
            <div class="flex flex-col gap-1" data-study-covers-topic>
                <div class="flex items-center justify-between gap-2">
                    <span class="text-xs font-bold text-gray-100 min-w-0">${mfEscape(t.name)}</span>
                    <div class="flex items-center gap-1.5 shrink-0">
                        ${comingBadge}
                        <span class="text-xs font-semibold text-gray-400">${pts} point${pts === 1 ? '' : 's'}</span>
                    </div>
                </div>
                ${missingHtml}
            </div>`;
    }).join('');
    return `
        <div class="flex flex-col gap-1.5" data-study-covers="${mfEscape(kind || '')}">
            <button type="button" data-study-covers-toggle aria-expanded="false"
                class="w-full text-left flex items-start justify-between gap-2 py-0.5 text-xs font-semibold text-gray-300 leading-snug">
                <span class="min-w-0">${mfEscape(summary)}</span>
                <span class="shrink-0 text-gray-400" data-study-covers-caret aria-hidden="true">▾</span>
            </button>
            <div class="hidden rounded-xl bg-gray-800 p-3 flex-col gap-2" data-study-covers-list hidden>
                ${rows}
            </div>
        </div>`;
}

function studyBindCovers(root) {
    if (!root) return;
    root.querySelectorAll('[data-study-covers]').forEach(wrap => {
        const btn = wrap.querySelector('[data-study-covers-toggle]');
        const list = wrap.querySelector('[data-study-covers-list]');
        const caret = wrap.querySelector('[data-study-covers-caret]');
        if (!btn || !list) return;
        btn.onclick = () => {
            const next = btn.getAttribute('aria-expanded') !== 'true';
            btn.setAttribute('aria-expanded', next ? 'true' : 'false');
            list.classList.toggle('hidden', !next);
            list.classList.toggle('flex', next);
            if (next) list.removeAttribute('hidden');
            else list.setAttribute('hidden', '');
            if (caret) caret.textContent = next ? '▴' : '▾';
        };
    });
}

function studyTaughtLineText(materials, line) {
    if (!line || line.effective === null || line.effective === undefined) {
        return 'Everything posted so far';
    }
    const visible = (materials || []).filter(m => !m.hidden).sort((a, b) => a.position - b.position);
    const covered = visible.filter(m => m.position <= line.effective);
    if (!covered.length) return 'Nothing covered yet';
    return `Covered up to: ${covered[covered.length - 1].title}`;
}

function studyRevealHtml(res) {
    const status = res?.status || 'pending';
    let badge = '<div class="text-sm font-bold text-amber-300">⏳ Not checked yet</div>';
    let extra = '<div class="text-xs text-gray-300">We\'ll check this one later.</div>';
    if (status === 'right') {
        badge = '<div class="text-sm font-bold text-green-300">✅ Right</div>';
        extra = '';
    } else if (status === 'wrong') {
        badge = '<div class="text-sm font-bold text-red-300">❌ Not quite</div>';
        extra = '';
    }
    const missing = Array.isArray(res?.missing) && res.missing.length
        ? `<div class="text-xs font-semibold text-amber-300">Missing: ${mfEscape(res.missing.join(', '))}</div>` : '';
    return `
        <div class="rounded-xl bg-gray-800 p-3 flex flex-col gap-1.5" data-study-reveal>
            ${badge}
            ${extra}
            ${res?.correct ? `<div class="text-sm text-gray-100"><span class="text-xs font-semibold text-gray-400">Answer: </span><span class="font-bold">${mfEscape(res.correct)}</span></div>` : ''}
            ${res?.note ? `<div class="text-sm text-gray-200 leading-snug">${mfEscape(res.note)}</div>` : ''}
            ${missing}
            ${res?.why ? `<div class="text-xs text-gray-300 leading-snug">${mfEscape(res.why)}</div>` : ''}
        </div>`;
}

function pwaStudyNextGen() {
    pwaStudyGen += 1;
    if (pwaStudy) pwaStudy.gen = pwaStudyGen;
    return pwaStudyGen;
}

function pwaStudyNewFrame(frame) {
    return Object.assign({}, frame, {id: ++pwaStudyFrameSeq});
}

function pwaStudyTopFrame() {
    if (!pwaStudy || !pwaStudy.stack.length) return null;
    return pwaStudy.stack[pwaStudy.stack.length - 1];
}

function studyCaptureToken(frame) {
    const f = frame || pwaStudyTopFrame();
    return {
        gen: pwaStudyGen,
        frameId: f ? f.id : null,
        memberId: pwaStudy ? pwaStudy.memberId : null,
    };
}

function studyIsAlive(tok) {
    if (!tok || !pwaStudy || !document.getElementById('pwa-study-overlay')) return false;
    if (pwaStudyGen !== tok.gen) return false;
    if (pwaStudy.memberId !== tok.memberId) return false;
    const top = pwaStudyTopFrame();
    return !!(top && top.id === tok.frameId);
}

function studyIsFrameActive(memberId, frame) {
    if (!frame || !pwaStudy || !document.getElementById('pwa-study-overlay')) return false;
    if (pwaStudy.memberId !== memberId) return false;
    const top = pwaStudyTopFrame();
    return !!(top && top === frame && top.id === frame.id);
}

function pwaStudyGetBody(ariaLabel) {
    const overlay = document.getElementById('pwa-study-overlay');
    if (!overlay) return null;
    if (ariaLabel) {
        overlay.querySelector('.pwa-sheet')?.setAttribute('aria-label', ariaLabel);
    }
    return document.getElementById('pwa-study-body');
}

function pwaStudyEnsureSheet(ariaLabel) {
    let overlay = document.getElementById('pwa-study-overlay');
    if (!overlay) {
        overlay = document.createElement('div');
        overlay.id = 'pwa-study-overlay';
        overlay.className = 'pwa-sheet-overlay fixed inset-0 z-[400] bg-black/70 flex items-end sm:items-center justify-center p-4';
        overlay.innerHTML = `<div class="pwa-sheet w-full max-w-sm bg-gray-900 border border-gray-700 rounded-2xl shadow-2xl p-5 max-h-[85dvh] overflow-y-auto" role="dialog" aria-label="${mfEscape(ariaLabel || 'Study')}"><div id="pwa-study-body"><p class="text-xs text-gray-500 italic">Loading…</p></div></div>`;
        if (typeof pwaIsAdult === 'function' && pwaIsAdult()) {
            const sheet = overlay.querySelector('.pwa-sheet');
            sheet.setAttribute('data-pwa-skin', '');
            sheet.style.background = 'var(--pwa-card-raised)';
            sheet.style.padding = '22px 22px max(30px, env(safe-area-inset-bottom))';
        }
        overlay.addEventListener('click', e => { if (e.target === overlay) pwaStudyClose(); });
        document.body.appendChild(overlay);
    } else if (ariaLabel) {
        overlay.querySelector('.pwa-sheet')?.setAttribute('aria-label', ariaLabel);
    }
    return document.getElementById('pwa-study-body');
}

function pwaStudyClose() {
    pwaStudyGen += 1;
    document.getElementById('pwa-study-overlay')?.remove();
    pwaStudy = null;
    if (!document.getElementById('pwa-school-overlay') && typeof refreshTodaySurfaces === 'function') {
        refreshTodaySurfaces();
    }
}

function pwaStudyHeaderHtml(title) {
    const canBack = !!(pwaStudy && pwaStudy.stack.length > 1);
    return `
        <div class="flex items-center gap-2 mb-3">
            ${canBack ? `<button type="button" data-study-back onclick="pwaStudyBack()" class="px-2.5 py-2 min-h-[44px] rounded-lg bg-gray-800 text-gray-200 text-sm font-bold shrink-0">‹ Back</button>` : ''}
            <div class="text-gray-100 font-bold text-lg leading-snug min-w-0 flex-1 truncate">${mfEscape(title)}</div>
            <button type="button" data-study-close onclick="pwaStudyClose()" class="pwa-sheet-close text-gray-400 text-xl px-2 min-h-[44px] shrink-0" style="min-width:44px" aria-label="Close">&#215;</button>
        </div>`;
}

function pwaStudyPush(memberId, frame) {
    const next = pwaStudyNewFrame(frame);
    const gen = pwaStudyGen + 1;
    pwaStudyGen = gen;
    if (!pwaStudy || pwaStudy.memberId !== memberId) {
        pwaStudy = {memberId, gen, stack: [next]};
    } else {
        pwaStudy.gen = gen;
        const top = pwaStudyTopFrame();
        if (top && top.type === next.type && top.key && top.key === next.key) {
            pwaStudy.stack[pwaStudy.stack.length - 1] = next;
        } else {
            pwaStudy.stack.push(next);
        }
    }
    pwaStudyRenderTop();
}

function pwaStudyReplaceTop(memberId, frame) {
    if (!pwaStudy || pwaStudy.memberId !== memberId || !document.getElementById('pwa-study-overlay')) return;
    const next = pwaStudyNewFrame(frame);
    pwaStudyNextGen();
    if (pwaStudy.stack.length) {
        pwaStudy.stack[pwaStudy.stack.length - 1] = next;
    } else {
        pwaStudy.stack = [next];
    }
    pwaStudyRenderTop();
}

function pwaStudyBack() {
    if (!pwaStudy || pwaStudy.stack.length <= 1) return pwaStudyClose();
    pwaStudy.stack.pop();
    pwaStudyNextGen();
    pwaStudyRenderTop();
}

function pwaStudyRenderTop() {
    if (!pwaStudy || !pwaStudy.stack.length || !document.getElementById('pwa-study-overlay')) return pwaStudyClose();
    const frame = pwaStudyTopFrame();
    if (frame.type === 'units') return studyRenderUnits(pwaStudy.memberId, frame);
    if (frame.type === 'unit') return studyRenderUnit(pwaStudy.memberId, frame);
    if (frame.type === 'today') return studyRenderToday(pwaStudy.memberId, frame);
    if (frame.type === 'cards') return studyRenderCards(pwaStudy.memberId, frame);
    if (frame.type === 'test') return studyRenderTest(pwaStudy.memberId, frame);
    if (frame.type === 'worksheet') return studyRenderWorksheet(pwaStudy.memberId, frame);
}

function studyErrorDetail(data, fallback) {
    if (data && typeof data.detail === 'string' && data.detail.trim()) return data.detail.trim();
    if (data && Array.isArray(data.detail) && data.detail.length) {
        const parts = data.detail.map(d => (d && typeof d.msg === 'string' ? d.msg : '')).filter(Boolean);
        if (parts.length) return parts.join('; ');
    }
    if (data && typeof data.error === 'string' && data.error.trim()) return data.error.trim();
    return fallback || 'Request failed';
}

function studyErrorMessage(err, fallback) {
    const msg = err && typeof err.message === 'string' ? err.message.trim() : '';
    return msg || fallback || 'Something went wrong.';
}

function studyRenderReadError(body, title, err, fallback, onRetry) {
    const msg = studyErrorMessage(err, fallback);
    body.innerHTML = `
        ${pwaStudyHeaderHtml(title)}
        <div class="rounded-xl bg-red-500/20 p-3 flex flex-col gap-3" data-study-error>
            <div class="text-sm font-semibold text-red-300 leading-snug" data-study-error-detail>${mfEscape(msg)}</div>
            <button type="button" data-study-retry class="${STUDY_BTN_SEC} w-full">Try again</button>
        </div>`;
    const btn = body.querySelector('[data-study-retry]');
    if (btn && typeof onRetry === 'function') btn.onclick = onRetry;
}

async function studyFetchJson(path, opts) {
    const r = await fetch(`${apiBase}api/study/${path}`, opts);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
        const err = new Error(studyErrorDetail(data, 'Request failed'));
        err.status = r.status;
        err.data = data;
        throw err;
    }
    return data;
}

function studyPendingWaitingBanner(count) {
    const n = Number(count || 0);
    if (n <= 0) return null;
    return {
        tone: 'amber',
        text: `Checking ${n} earlier answer${n === 1 ? '' : 's'}…`,
    };
}

function studyPendingResultBanner(res) {
    const checked = Array.isArray(res?.checked) ? res.checked : [];
    const stillPending = Number(res?.still_pending || 0);
    if (checked.length > 0) {
        const right = checked.filter(r => r && r.status === 'right').length;
        const wrong = checked.filter(r => r && r.status === 'wrong').length;
        const n = checked.length;
        const tail = stillPending > 0 ? ` · ${stillPending} not checked yet` : '';
        return {
            tone: stillPending > 0 ? 'amber' : 'neutral',
            text: `${n} earlier answer${n === 1 ? '' : 's'} checked: ${right} right, ${wrong} to practise again${tail}`,
        };
    }
    if (stillPending > 0) {
        return {
            tone: 'amber',
            text: `${stillPending} answer${stillPending === 1 ? '' : 's'} not checked yet. They'll be checked next time.`,
        };
    }
    return null;
}

function studyPendingBannerHtml(banner) {
    if (!banner || !banner.text) return '';
    const cls = banner.tone === 'neutral'
        ? 'rounded-lg bg-gray-800 px-3 py-2 text-xs font-semibold text-gray-200'
        : 'rounded-lg bg-amber-500/20 px-3 py-2 text-xs font-semibold text-amber-300';
    return `<div class="${cls}" data-study-pending-banner>${mfEscape(banner.text)}</div>`;
}

function studyPendingSlotHtml(banner) {
    const inner = studyPendingBannerHtml(banner);
    return `<div data-study-pending-slot${inner ? '' : ' hidden'}>${inner}</div>`;
}

function studyUpdatePendingSlot(body, banner) {
    const slot = body ? body.querySelector('[data-study-pending-slot]') : null;
    if (!slot) return;
    const inner = studyPendingBannerHtml(banner);
    slot.innerHTML = inner;
    if (inner) slot.removeAttribute('hidden');
    else slot.setAttribute('hidden', '');
}

function studyPendingBannerFor(frame, pendingCount) {
    if (frame && frame.pendingCheck) return frame.pendingCheck.banner;
    return studyPendingWaitingBanner(pendingCount);
}

function studyEnsurePendingCheck(memberId, frame, pendingCount, onChecked) {
    if (!frame) return null;
    if (frame.pendingCheck) return frame.pendingCheck;
    const n = Number(pendingCount || 0);
    if (n <= 0) return null;
    const check = {
        promise: null,
        banner: studyPendingWaitingBanner(n),
        settled: false,
    };
    frame.pendingCheck = check;
    check.promise = studyFetchJson('pending/check', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({member_id: memberId}),
    }).then(res => {
        check.settled = true;
        const nextBanner = studyPendingResultBanner(res);
        check.banner = nextBanner;
        if (!studyIsFrameActive(memberId, frame)) return res;
        studyUpdatePendingSlot(pwaStudyGetBody(), nextBanner);
        const checked = Array.isArray(res?.checked) ? res.checked : [];
        if (checked.length > 0 && typeof onChecked === 'function') {
            onChecked(res);
        }
        return res;
    }).catch(() => {
        check.settled = true;
        check.banner = null;
        if (!studyIsFrameActive(memberId, frame)) return null;
        studyUpdatePendingSlot(pwaStudyGetBody(), null);
        return null;
    });
    return check;
}

// --- 1. Class Units list ---------------------------------------------------

function pwaStudyOpenUnits(memberId, classKey, classDisplay) {
    if (!memberId) return;
    pwaStudyEnsureSheet('Units');
    pwaStudyPush(memberId, {type: 'units', key: `units:${classKey || ''}`, classKey: classKey || '', classDisplay: classDisplay || classKey || 'Units'});
}

async function studyRenderUnits(memberId, frame) {
    if (!pwaStudy || pwaStudy.memberId !== memberId || pwaStudyTopFrame() !== frame) return;
    const body = pwaStudyGetBody('Units');
    if (!body) return;
    const classKey = frame.classKey || '';
    const classDisplay = frame.classDisplay || classKey || 'Units';
    pwaStudyNextGen();
    const tok = studyCaptureToken(frame);
    body.innerHTML = `${pwaStudyHeaderHtml(classDisplay)}<p class="text-xs text-gray-500 italic">Loading…</p>`;
    let units = [];
    try {
        const qs = `member_id=${encodeURIComponent(memberId)}` + (classKey ? `&class_key=${encodeURIComponent(classKey)}` : '');
        units = await studyFetchJson(`units?${qs}`);
    } catch (e) {
        if (!studyIsAlive(tok)) return;
        studyRenderReadError(body, classDisplay, e, 'Could not load units.', () => studyRenderUnits(memberId, frame));
        return;
    }
    if (!studyIsAlive(tok)) return;
    const rows = units.map(u => {
        const testLine = u.test
            ? `<div class="text-xs font-semibold text-indigo-300">📝 ${mfEscape(u.test.title)}${u.test.due_date ? ' · ' + mfEscape(studyDateLabel(u.test.due_date)) : ''}</div>` : '';
        const dueBadge = u.due_cards > 0
            ? `<span class="text-xs font-bold px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 shrink-0">${u.due_cards} due</span>` : '';
        const statusLine = u.status_line
            ? `<div class="text-xs font-semibold text-amber-300">${mfEscape(u.status_line)}</div>` : '';
        return `
            <button type="button" data-study-unit-id="${mfEscape(u.id)}"
                class="w-full text-left rounded-xl bg-gray-800 p-3 min-h-[44px] flex flex-col gap-1.5">
                <div class="flex items-center justify-between gap-2 w-full">
                    <span class="text-[15px] font-bold text-gray-100 min-w-0 truncate">${mfEscape(u.name)}</span>
                    ${dueBadge}
                </div>
                ${testLine}
                ${studyProgressHtml(u.progress)}
                ${statusLine}
            </button>`;
    }).join('');
    body.innerHTML = `
        ${pwaStudyHeaderHtml(classDisplay)}
        <div class="flex justify-end mb-3">
            <button type="button" data-study-new-unit class="${STUDY_BTN_PRIMARY}">+ New unit</button>
        </div>
        ${units.length
            ? `<div class="flex flex-col gap-2">${rows}</div>`
            : '<p class="text-sm text-gray-400 italic py-2">No units yet. Units appear when the teacher posts modules, or add one.</p>'}`;
    body.querySelectorAll('[data-study-unit-id]').forEach(btn => {
        btn.onclick = () => pwaStudyOpenUnit(memberId, btn.dataset.studyUnitId);
    });
    const addBtn = body.querySelector('[data-study-new-unit]');
    if (addBtn) addBtn.onclick = () => studyNewUnit(memberId, frame);
}

async function studyNewUnit(memberId, frame) {
    const tok = studyCaptureToken(frame);
    const classKey = frame.classKey || '';
    const raw = await promptInput('New unit', 'Give this unit a name (1 to 80 characters).',
        {placeholder: 'Unit 1: Cells', okText: 'Add', maxLength: 80});
    if (!studyIsAlive(tok) || raw === null) return;
    const name = raw.trim();
    if (!name || name.length > 80) {
        return showGlobalAlert('A unit name must be 1 to 80 characters.');
    }
    try {
        await studyFetchJson('units', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({member_id: memberId, class_key: classKey, name})
        });
    } catch (e) {
        if (!studyIsAlive(tok)) return;
        return showGlobalAlert(studyErrorMessage(e, 'Could not add the unit.'));
    }
    if (!studyIsAlive(tok)) return;
    studyRenderUnits(memberId, frame);
}

// --- 2. Unit page ----------------------------------------------------------

function studyStandardTag(source) {
    return source === 'standard' ? '<span class="text-xs font-semibold text-gray-400" data-study-standard-tag>From the standard</span>' : '';
}

function studyUnitStandardsHtml(rows, role) {
    if (!rows || !rows.length) return '';
    const canRemove = ['parent', 'adult'].includes(role);
    return `<div class="text-xs text-gray-300" data-study-standards>
        <div class="flex flex-wrap items-center gap-x-1.5 gap-y-3"><span>Standards:</span>
        ${rows.map(row => `<span class="inline-flex items-center rounded-full bg-gray-800 px-2 py-0.5">
            <button type="button" data-study-standard-code="${mfEscape(row.code)}" aria-expanded="false"
                class="relative -m-2 mr-0 p-2">${mfEscape(row.code)}</button>
            ${canRemove ? `<button type="button" data-study-standard-remove="${mfEscape(row.code)}"
                aria-label="Remove ${mfEscape(row.code)}" class="relative -m-2 ml-0 p-2 text-gray-400"><span class="inline-flex items-center justify-center w-5 h-5" aria-hidden="true">×</span></button>` : ''}
        </span>`).join('')}</div>
        <p data-study-standard-text hidden class="text-sm text-gray-300 mt-1"></p>
    </div>`;
}

function studySectionHtml(section, standardPointIds) {
    const fromStandard = new Set(standardPointIds || []);
    return `<div class="rounded-xl bg-gray-800 p-3 flex flex-col gap-1.5">
        <div class="text-sm font-bold text-gray-100">${mfEscape(section.heading)} ${studyStandardTag(section.source)}</div>
        <ul class="list-disc pl-5 space-y-1 text-sm text-gray-200 leading-snug">
            ${(section.bullets || []).map((bullet, i) => `<li>${mfEscape(bullet)}
                ${studyStandardTag((section.bullet_points?.[i] || []).some(id => fromStandard.has(id)) ? 'standard' : null)}</li>`).join('')}
        </ul></div>`;
}

function studyBindUnitStandards(body, memberId, frame, rows) {
    const text = body.querySelector('[data-study-standard-text]');
    const codes = body.querySelectorAll('[data-study-standard-code]');
    codes.forEach(button => {
        button.onclick = () => {
            const wasOpen = button.getAttribute('aria-expanded') === 'true';
            codes.forEach(code => code.setAttribute('aria-expanded', 'false'));
            button.setAttribute('aria-expanded', String(!wasOpen));
            if (text) {
                text.textContent = wasOpen ? '' : (rows || []).find(row => row.code === button.dataset.studyStandardCode)?.text || '';
                text.hidden = wasOpen;
            }
        };
    });
    body.querySelectorAll('[data-study-standard-remove]').forEach(button => {
        button.onclick = async () => {
            if (button.disabled) return;
            const token = studyCaptureToken(frame);
            button.disabled = true;
            try {
                await studyFetchJson(`units/${encodeURIComponent(frame.unitId)}/standards/${encodeURIComponent(button.dataset.studyStandardRemove)}?member_id=${encodeURIComponent(memberId)}`,
                    {method: 'DELETE'});
                if (studyIsAlive(token)) studyRenderUnit(memberId, frame);
            } catch (e) {
                if (!studyIsAlive(token)) return;
                button.disabled = false;
                showGlobalAlert(studyErrorMessage(e, 'Could not remove standard.'));
            }
        };
    });
}

function pwaStudyOpenUnit(memberId, unitId) {
    if (!memberId || !unitId) return;
    pwaStudyEnsureSheet('Unit');
    pwaStudyPush(memberId, {type: 'unit', key: `unit:${unitId}`, unitId});
}

async function studyRenderUnit(memberId, frame, bannerText) {
    if (!pwaStudy || pwaStudy.memberId !== memberId || pwaStudyTopFrame() !== frame) return;
    const body = pwaStudyGetBody('Unit');
    if (!body) return;
    const unitId = frame.unitId;
    pwaStudyNextGen();
    const tok = studyCaptureToken(frame);
    body.innerHTML = `${pwaStudyHeaderHtml('Unit')}<p class="text-xs text-gray-500 italic">Loading…</p>`;
    let data;
    try {
        data = await studyFetchJson(`units/${encodeURIComponent(unitId)}?member_id=${encodeURIComponent(memberId)}`);
    } catch (e) {
        if (!studyIsAlive(tok)) return;
        studyRenderReadError(body, 'Unit', e, 'Could not load this unit.', () => studyRenderUnit(memberId, frame, bannerText));
        return;
    }
    if (!studyIsAlive(tok)) return;
    const unit = data.unit || {};
    const sections = data.sections || [];
    const cards = data.cards || [];
    const materials = (data.materials || []).filter(m => !m.hidden).sort((a, b) => a.position - b.position);
    const line = data.line || {};
    const tests = data.tests || [];
    const pendingCount = Number(data.pending_count || 0);
    const pendingBanner = studyPendingBannerFor(frame, pendingCount);

    const taughtSections = sections.filter(s => !s.coming_up);
    const comingSections = sections.filter(s => s.coming_up);
    const playableCards = cards.filter(c => !c.coming_up && !c.hidden);
    const comingCards = cards.filter(c => c.coming_up && !c.hidden);

    const firstTest = tests[0];
    const lineWords = studyTaughtLineText(materials, line);
    const topMetaParts = [];
    if (firstTest) {
        topMetaParts.push(`📝 ${firstTest.title}${firstTest.due_date ? ' · ' + studyDateLabel(firstTest.due_date) : ''}`);
    }
    topMetaParts.push(lineWords);

    const renderSectionBlock = s => studySectionHtml(s, data.standard_point_ids);

    const testsHtml = tests.length ? `
        <div class="flex flex-col gap-1.5">
            <div class="text-xs font-black uppercase tracking-widest text-gray-500">Practice tests</div>
            ${tests.map(t => `
                <button type="button" data-study-test-row="${mfEscape(t.task_id)}"
                    class="w-full text-left rounded-xl bg-gray-800 p-3 min-h-[44px] flex flex-col gap-0.5">
                    <div class="flex items-center justify-between gap-2 w-full">
                        <span class="text-sm font-bold text-gray-100 truncate">📝 ${mfEscape(t.title)}</span>
                        ${t.due_date ? `<span class="text-xs font-semibold text-indigo-300 shrink-0">${mfEscape(studyDateLabel(t.due_date))}</span>` : ''}
                    </div>
                    ${t.last_attempt ? `<div class="text-xs font-semibold text-gray-400">Last practice: ${mfEscape(t.last_attempt)}</div>` : ''}
                </button>`).join('')}
        </div>` : '';

    const comingHtml = `
        <details data-study-coming-up class="rounded-xl border border-gray-800 p-3">
            <summary class="cursor-pointer select-none text-sm font-bold text-gray-300 flex items-center justify-between min-h-[44px]">
                <span>Coming up</span>
                <span class="text-xs font-semibold text-gray-400">${comingCards.length} card${comingCards.length === 1 ? '' : 's'}</span>
            </summary>
            <div class="flex flex-col gap-2 mt-2">
                ${comingSections.length ? comingSections.map(renderSectionBlock).join('')
                    : '<p class="text-xs text-gray-500 italic">No upcoming notes past the line.</p>'}
                <div class="text-xs font-semibold text-gray-400">${comingCards.length} flashcard${comingCards.length === 1 ? '' : 's'} past the line</div>
            </div>
        </details>`;

    const materialsHtml = `
        <details data-study-materials class="rounded-xl border border-gray-800 p-3">
            <summary class="cursor-pointer select-none text-sm font-bold text-gray-300 flex items-center justify-between min-h-[44px]">
                <span>Materials</span>
                <span class="text-xs font-semibold text-gray-400">${materials.length}</span>
            </summary>
            <div class="flex flex-col gap-2 mt-2">
                ${line.hand !== null && line.hand !== undefined
                    ? `<button type="button" data-study-auto-line class="${STUDY_BTN_SM} w-full">Use automatic line</button>` : ''}
                ${materials.length ? materials.map(m => {
                    const icon = m.source === 'standard' ? 'From the standard' : m.source === 'scan' ? '📷 Worksheet' : '📄 Canvas';
                    const isScan = m.source === 'scan';
                    const reason = (m.meta || {}).unread_reason;
                    const reasonLabel = {'sign-in': 'needs sign-in', video: 'video', tool: 'Canvas tool', 'too large': 'too large'}[reason];
                    const unreadLabel = reason ? `Can't read this${reasonLabel ? ' · ' + reasonLabel : ''}`
                        : (m.type === 'File' ? "Can't read this file" : "Can't read this");
                    let linkHost = '';
                    if (m.type === 'Link') {
                        try { linkHost = new URL((m.meta || {}).url).hostname; } catch (_) { /* missing URL */ }
                    }
                    return `
                    <div class="rounded-lg bg-gray-800 p-3 flex flex-col gap-2" data-study-material-id="${mfEscape(m.id)}">
                        <div class="flex items-start justify-between gap-2">
                            <div class="min-w-0">
                                <div class="text-xs font-semibold text-gray-400">${icon}</div>
                                <div class="text-sm font-bold text-gray-100 leading-snug">${mfEscape(m.title)}${linkHost ? ` <span class="text-xs font-semibold text-gray-400">${mfEscape(linkHost)}</span>` : ''}</div>
                            </div>
                            <div class="flex flex-wrap gap-1 justify-end shrink-0">
                                ${m.coming_up ? '<span class="text-xs font-bold px-1.5 py-0.5 rounded bg-gray-700 text-gray-300">Coming up</span>' : ''}
                                ${m.readable === false ? `<span class="text-xs font-bold px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300">${mfEscape(unreadLabel)}</span>` : ''}
                            </div>
                        </div>
                        ${m.source !== 'standard' ? `<div class="flex flex-wrap gap-1.5">
                            <button type="button" data-study-line-btn data-pos="${mfEscape(String(m.position))}" class="${STUDY_BTN_SM}">Covered up to here</button>
                            ${isScan ? `<button type="button" data-study-ws-rename class="${STUDY_BTN_SM}">Rename</button>` : ''}
                            ${isScan ? `<button type="button" data-study-ws-move class="${STUDY_BTN_SM}">Move</button>` : ''}
                            ${isScan ? `<button type="button" data-study-ws-delete class="${STUDY_BTN_SM} text-red-300">Delete</button>` : ''}
                        </div>` : ''}
                    </div>`;
                }).join('') : '<p class="text-xs text-gray-500 italic">No materials yet.</p>'}
            </div>
        </details>`;

    body.innerHTML = `
        ${pwaStudyHeaderHtml(unit.name || 'Unit')}
        <div class="flex flex-col gap-3">
            <div class="text-xs font-semibold text-gray-400 leading-snug" data-study-top-line>${mfEscape(topMetaParts.join(' · '))}</div>
            <div class="flex flex-col gap-1">
                ${studyProgressHtml(data.progress)}
                ${studyCoverageLineHtml(data.coverage)}
            </div>
            ${studyUnitStandardsHtml(data.standards || unit.standards, currentMemberRole())}
            ${studyPendingSlotHtml(pendingBanner)}
            ${unit.status_line ? `<div class="rounded-lg bg-amber-500/20 px-3 py-2 text-xs font-semibold text-amber-300" data-study-status-line>${mfEscape(unit.status_line)}</div>` : ''}
            ${bannerText ? `<div class="rounded-lg bg-gray-800 px-3 py-2 text-xs font-semibold text-gray-200" data-study-update-banner>${mfEscape(bannerText)}</div>` : ''}
            <div class="flex flex-col gap-2">
                <div class="flex flex-col gap-1">
                    <div class="text-xs font-black uppercase tracking-widest text-gray-500">Study sheet</div>
                    ${studyCoversHtml(data.coverage?.sheet, 'sheet')}
                </div>
                ${taughtSections.length ? taughtSections.map(renderSectionBlock).join('')
                    : '<p class="text-xs text-gray-500 italic">No study sheet notes yet.</p>'}
            </div>
            <div class="flex flex-col gap-1.5">
                <div class="flex flex-col gap-1">
                    <div class="text-xs font-black uppercase tracking-widest text-gray-500">Flashcards</div>
                    ${studyCoversHtml(data.coverage?.cards, 'cards')}
                </div>
                ${playableCards.some(c => c.source === 'standard') ? studyStandardTag('standard') : ''}
                <button type="button" data-study-practice-cards ${playableCards.length ? '' : 'disabled'}
                    class="${STUDY_BTN_PRIMARY} w-full">
                    ${playableCards.length ? `Practice ${playableCards.length} card${playableCards.length === 1 ? '' : 's'}` : 'No flashcards ready yet'}
                </button>
            </div>
            ${testsHtml}
            ${comingHtml}
            ${materialsHtml}
            <div class="flex flex-wrap gap-2 pt-1">
                <button type="button" data-study-add-worksheet class="${STUDY_BTN_SEC} flex-1">📷 Add worksheet</button>
                <button type="button" data-study-update-now class="${STUDY_BTN_SEC} flex-1">Update now</button>
                <button type="button" data-study-rebuild class="${STUDY_BTN_SEC} flex-1">Rebuild cards</button>
            </div>
        </div>`;

    studyBindCovers(body);
    studyBindUnitStandards(body, memberId, frame, data.standards || unit.standards);

    const practiceBtn = body.querySelector('[data-study-practice-cards]');
    if (practiceBtn && playableCards.length) {
        practiceBtn.onclick = () => pwaStudyRunCards(memberId, playableCards, `${unit.name || 'Unit'} · Cards`);
    }
    body.querySelectorAll('[data-study-test-row]').forEach(btn => {
        const taskId = btn.dataset.studyTestRow;
        const found = tests.find(t => t.task_id === taskId) || {};
        btn.onclick = () => pwaStudyOpenTest(memberId, taskId, {
            title: found.title || 'Practice test', due_date: found.due_date || '', class_key: unit.class_key || ''
        });
    });
    const autoLineBtn = body.querySelector('[data-study-auto-line]');
    if (autoLineBtn) {
        autoLineBtn.onclick = async () => {
            const actionTok = studyCaptureToken(frame);
            try {
                await studyFetchJson(`units/${encodeURIComponent(unitId)}/line`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId, position: null})
                });
                if (!studyIsAlive(actionTok)) return;
                studyRenderUnit(memberId, frame);
            } catch (e) {
                if (!studyIsAlive(actionTok)) return;
                showGlobalAlert(studyErrorMessage(e, 'Could not update the line.'));
            }
        };
    }
    body.querySelectorAll('[data-study-material-id]').forEach(row => {
        const matId = row.dataset.studyMaterialId;
        const mat = materials.find(m => m.id === matId);
        if (!mat) return;
        const lineBtn = row.querySelector('[data-study-line-btn]');
        if (lineBtn) {
            lineBtn.onclick = async () => {
                const actionTok = studyCaptureToken(frame);
                try {
                    await studyFetchJson(`units/${encodeURIComponent(unitId)}/line`, {
                        method: 'POST', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({member_id: memberId, position: mat.position})
                    });
                    if (!studyIsAlive(actionTok)) return;
                    studyRenderUnit(memberId, frame);
                } catch (e) {
                    if (!studyIsAlive(actionTok)) return;
                    showGlobalAlert(studyErrorMessage(e, 'Could not move the line.'));
                }
            };
        }
        const renameBtn = row.querySelector('[data-study-ws-rename]');
        if (renameBtn) {
            renameBtn.onclick = async () => {
                const actionTok = studyCaptureToken(frame);
                const next = await promptInput('Rename worksheet', '', {value: mat.title || '', okText: 'Save', maxLength: 120});
                if (!studyIsAlive(actionTok) || next === null || !next.trim()) return;
                try {
                    await studyFetchJson(`materials/${encodeURIComponent(matId)}`, {
                        method: 'PATCH', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({member_id: memberId, title: next.trim()})
                    });
                    if (!studyIsAlive(actionTok)) return;
                    studyRenderUnit(memberId, frame);
                } catch (e) {
                    if (!studyIsAlive(actionTok)) return;
                    showGlobalAlert(studyErrorMessage(e, 'Could not rename worksheet.'));
                }
            };
        }
        const moveBtn = row.querySelector('[data-study-ws-move]');
        if (moveBtn) {
            moveBtn.onclick = async () => {
                const actionTok = studyCaptureToken(frame);
                let classUnits = [];
                try {
                    classUnits = await studyFetchJson(`units?member_id=${encodeURIComponent(memberId)}&class_key=${encodeURIComponent(unit.class_key || '')}`);
                } catch (e) {
                    if (!studyIsAlive(actionTok)) return;
                    return showGlobalAlert(studyErrorMessage(e, 'Could not load units.'));
                }
                if (!studyIsAlive(actionTok)) return;
                const others = classUnits.filter(u => u.id !== unitId);
                if (!others.length) return showGlobalAlert('No other units in this class.');
                const destId = await promptChoice('Move worksheet to unit', mat.title || '',
                    others.map(u => ({label: u.name, value: u.id})));
                if (!studyIsAlive(actionTok) || !destId) return;
                try {
                    await studyFetchJson(`materials/${encodeURIComponent(matId)}`, {
                        method: 'PATCH', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({member_id: memberId, unit_id: destId})
                    });
                    if (!studyIsAlive(actionTok)) return;
                    studyRenderUnit(memberId, frame);
                } catch (e) {
                    if (!studyIsAlive(actionTok)) return;
                    showGlobalAlert(studyErrorMessage(e, 'Could not move worksheet.'));
                }
            };
        }
        const delBtn = row.querySelector('[data-study-ws-delete]');
        if (delBtn) {
            delBtn.onclick = async () => {
                const actionTok = studyCaptureToken(frame);
                const ok = await promptConfirm('Delete this worksheet?', mat.title || '', 'Delete', 'Keep');
                if (!studyIsAlive(actionTok) || !ok) return;
                try {
                    await studyFetchJson(`materials/${encodeURIComponent(matId)}?member_id=${encodeURIComponent(memberId)}`,
                        {method: 'DELETE'});
                    if (!studyIsAlive(actionTok)) return;
                    studyRenderUnit(memberId, frame);
                } catch (e) {
                    if (!studyIsAlive(actionTok)) return;
                    showGlobalAlert(studyErrorMessage(e, 'Could not delete worksheet.'));
                }
            };
        }
    });
    const addWsBtn = body.querySelector('[data-study-add-worksheet]');
    if (addWsBtn) {
        addWsBtn.onclick = () => pwaStudyOpenWorksheet(memberId, unit.class_key || '', unitId);
    }
    const updBtn = body.querySelector('[data-study-update-now]');
    const rebuildBtn = body.querySelector('[data-study-rebuild]');
    if (updBtn) {
        updBtn.onclick = async () => {
            const actionTok = studyCaptureToken(frame);
            updBtn.disabled = true;
            if (rebuildBtn) rebuildBtn.disabled = true;
            updBtn.textContent = 'Updating…';
            try {
                const res = await studyFetchJson(`units/${encodeURIComponent(unitId)}/update`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId})
                });
                if (!studyIsAlive(actionTok)) return;
                const when = res.retry_at ? ` · next try at ${studyLocalTime(res.retry_at)}` : '';
                const msg = `Update: ${res.status || 'done'}${when}`;
                studyRenderUnit(memberId, frame, msg);
            } catch (e) {
                if (!studyIsAlive(actionTok)) return;
                updBtn.disabled = false;
                if (rebuildBtn) rebuildBtn.disabled = false;
                updBtn.textContent = 'Update now';
                showGlobalAlert(studyErrorMessage(e, 'Could not update right now.'));
            }
        };
    }
    if (rebuildBtn) {
        rebuildBtn.onclick = async () => {
            const actionTok = studyCaptureToken(frame);
            rebuildBtn.disabled = true;
            if (updBtn) updBtn.disabled = true;
            rebuildBtn.textContent = 'Rebuilding…';
            try {
                const res = await studyFetchJson(`units/${encodeURIComponent(unitId)}/rebuild`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId})
                });
                if (!studyIsAlive(actionTok)) return;
                let msg;
                if (res.status === 'updated') {
                    msg = `Rebuilt: ${res.cards} new card${res.cards === 1 ? '' : 's'}, ${res.kept} kept${res.rebuilding ? ', more next pass' : ''}`;
                } else if (res.status === 'waiting') {
                    msg = `Rebuilding${res.retry_at ? ', next try at ' + studyLocalTime(res.retry_at) : ''}`;
                } else if (res.status === 'no key') {
                    msg = 'Needs an AI provider key in Settings';
                } else {
                    msg = `Rebuild: ${res.status}`;
                }
                studyRenderUnit(memberId, frame, msg);
            } catch (e) {
                if (!studyIsAlive(actionTok)) return;
                rebuildBtn.disabled = false;
                if (updBtn) updBtn.disabled = false;
                rebuildBtn.textContent = 'Rebuild cards';
                showGlobalAlert(studyErrorMessage(e, 'Could not rebuild right now.'));
            }
        };
    }
    studyEnsurePendingCheck(memberId, frame, pendingCount);
}

// --- 3. Card runner (flashcards & today's cards) ---------------------------

function studyCardsFrame(cards, title) {
    return {
        type: 'cards', key: `cards:${title || 'deck'}`,
        title: title || 'Flashcards', cards: cards || [],
        index: 0, right: 0, wrong: 0, pending: 0,
        busy: false, checking: false, reveal: null, draft: '',
        pendingCount: 0, pendingCheck: null,
    };
}

function pwaStudyRunCards(memberId, cards, title) {
    if (!memberId) return;
    pwaStudyEnsureSheet(title || 'Flashcards');
    pwaStudyPush(memberId, studyCardsFrame(cards, title));
}

function pwaStudyOpenToday(memberId) {
    if (!memberId) return;
    pwaStudyEnsureSheet('Cards to review');
    const frame = pwaStudyNewFrame({type: 'today', key: 'today', title: 'Cards to review'});
    const gen = pwaStudyGen + 1;
    pwaStudyGen = gen;
    pwaStudy = {memberId, gen, stack: [frame]};
    pwaStudyRenderTop();
}

async function studyRenderToday(memberId, frame) {
    if (!pwaStudy || pwaStudy.memberId !== memberId || pwaStudyTopFrame() !== frame) return;
    const body = pwaStudyGetBody('Cards to review');
    if (!body) return;
    pwaStudyNextGen();
    const tok = studyCaptureToken(frame);
    body.innerHTML = `${pwaStudyHeaderHtml('Cards to review')}<p class="text-xs text-gray-500 italic">Loading…</p>`;
    let data;
    try {
        data = await studyFetchJson(`cards/today?member_id=${encodeURIComponent(memberId)}`);
    } catch (e) {
        if (!studyIsAlive(tok)) return;
        studyRenderReadError(body, 'Cards to review', e, "Could not load today's cards.", () => studyRenderToday(memberId, frame));
        return;
    }
    if (!studyIsAlive(tok)) return;
    const cards = Array.isArray(data?.cards) ? data.cards : [];
    const pendingCount = Number(data?.pending_count || 0);
    const nextFrame = studyCardsFrame(cards, 'Cards to review');
    nextFrame.pendingCount = pendingCount;
    pwaStudyReplaceTop(memberId, nextFrame);
}

function studyRenderCards(memberId, state) {
    if (!pwaStudy || pwaStudy.memberId !== memberId || pwaStudyTopFrame() !== state) return;
    const body = pwaStudyGetBody(state.title || 'Flashcards');
    if (!body) return;
    const cards = state.cards || [];
    const pendingCount = Number(state.pendingCount || 0);
    const pendingBanner = studyPendingBannerFor(state, pendingCount);
    if (!cards.length) {
        body.innerHTML = `
            ${pwaStudyHeaderHtml(state.title || 'Flashcards')}
            <div class="flex flex-col gap-3">
                ${studyPendingSlotHtml(pendingBanner)}
                <p class="text-sm text-gray-400 italic py-2">No cards to review right now.</p>
                <button type="button" onclick="pwaStudyBack()" class="${STUDY_BTN_SEC} w-full">Done</button>
            </div>`;
        studyEnsurePendingCheck(memberId, state, pendingCount);
        return;
    }
    if (state.index >= cards.length) {
        body.innerHTML = `
            ${pwaStudyHeaderHtml(state.title || 'Flashcards')}
            <div class="flex flex-col gap-3">
                ${studyPendingSlotHtml(pendingBanner)}
                <div class="rounded-xl bg-gray-800 p-4 flex flex-col gap-2">
                    <div class="text-base font-bold text-gray-100" data-study-cards-done>Done: ${state.right} right, ${state.wrong} to practise again.</div>
                    ${state.pending ? `<div class="text-xs font-semibold text-amber-300">${state.pending} not checked yet.</div>` : ''}
                </div>
                <button type="button" onclick="pwaStudyBack()" class="${STUDY_BTN_PRIMARY} w-full">Back</button>
            </div>`;
        studyEnsurePendingCheck(memberId, state, pendingCount);
        return;
    }
    const cardIndex = state.index;
    const card = cards[cardIndex];
    const progressLabel = `${cardIndex + 1} of ${cards.length}`;
    const isChoice = card.answer_kind === 'choice' && Array.isArray(card.choices);
    const isExplain = card.answer_kind === 'explain';
    const dis = state.busy ? 'disabled' : '';

    let answerUi = '';
    if (state.reveal) {
        answerUi = `
            ${studyRevealHtml(state.reveal)}
            <div class="flex flex-col gap-2 mt-1">
                <button type="button" data-study-next ${dis} class="${STUDY_BTN_PRIMARY} w-full">Next</button>
                <button type="button" data-study-skip ${dis} class="${STUDY_BTN_SEC} w-full">Skip this one</button>
            </div>`;
    } else if (isChoice) {
        answerUi = `
            ${state.checking ? '<div class="rounded-xl bg-gray-800 p-3 text-sm font-semibold text-gray-300" data-study-checking>Checking…</div>' : ''}
            <div class="flex flex-col gap-2">
                ${card.choices.map((ch, i) => `
                    <button type="button" data-study-choice="${i}" ${dis}
                        class="w-full text-left px-4 py-3 min-h-[44px] rounded-xl bg-gray-800 border border-gray-700 text-gray-100 text-[15px] font-bold disabled:opacity-60">${mfEscape(ch)}</button>`).join('')}
            </div>
            <button type="button" data-study-skip ${dis} class="${STUDY_BTN_SEC} w-full mt-1">Skip this one</button>`;
    } else {
        answerUi = `
            ${state.checking ? '<div class="rounded-xl bg-gray-800 p-3 text-sm font-semibold text-gray-300" data-study-checking>Checking…</div>' : ''}
            <div class="flex flex-col gap-2">
                ${isExplain
                    ? `<textarea data-study-answer rows="3" placeholder="Type your answer…" ${dis} class="${STUDY_FIELD} resize-none"></textarea>`
                    : `<input type="text" data-study-answer placeholder="Type your answer…" ${dis} class="${STUDY_FIELD}">`}
                <button type="button" data-study-check ${dis} class="${STUDY_BTN_PRIMARY} w-full">Check</button>
                <button type="button" data-study-skip ${dis} class="${STUDY_BTN_SEC} w-full">Skip this one</button>
            </div>`;
    }

    body.innerHTML = `
        ${pwaStudyHeaderHtml(state.title || 'Flashcards')}
        <div class="flex flex-col gap-3">
            ${studyPendingSlotHtml(pendingBanner)}
            <div class="text-xs font-bold text-gray-400" data-study-counter>${mfEscape(progressLabel)}</div>
            <div class="rounded-xl bg-gray-800 p-4 text-base font-bold text-gray-100 leading-snug">${mfEscape(card.front)} ${studyStandardTag(card.source)}</div>
            ${answerUi}
        </div>`;

    studyEnsurePendingCheck(memberId, state, pendingCount);

    const input = body.querySelector('[data-study-answer]');
    if (input) {
        input.value = state.draft || '';
    }

    const submit = async given => {
        if (state.busy || state.index !== cardIndex) return;
        const tok = studyCaptureToken(state);
        state.busy = true;
        state.checking = true;
        if (input) state.draft = input.value;
        studyRenderCards(memberId, state);
        try {
            const res = await studyFetchJson(`cards/${encodeURIComponent(card.id)}/answer`, {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({member_id: memberId, given})
            });
            if (!studyIsAlive(tok) || state.index !== cardIndex) return;
            state.busy = false;
            state.checking = false;
            state.reveal = res;
            if (res.status === 'right') state.right += 1;
            else if (res.status === 'wrong') state.wrong += 1;
            else state.pending += 1;
            studyRenderCards(memberId, state);
        } catch (e) {
            if (!studyIsAlive(tok) || state.index !== cardIndex) return;
            state.busy = false;
            state.checking = false;
            studyRenderCards(memberId, state);
            showGlobalAlert(studyErrorMessage(e, 'Could not check that answer.'));
        }
    };

    body.querySelectorAll('[data-study-choice]').forEach(btn => {
        btn.onclick = () => submit(Number(btn.dataset.studyChoice));
    });
    const checkBtn = body.querySelector('[data-study-check]');
    if (checkBtn && input) {
        checkBtn.onclick = () => {
            if (state.busy || state.index !== cardIndex) return;
            const val = input.value.trim();
            if (!val) return showGlobalAlert('Type an answer first.');
            submit(val);
        };
        if (!isExplain) {
            input.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); checkBtn.click(); } };
        }
        if (!state.busy) input.focus();
    }
    const nextBtn = body.querySelector('[data-study-next]');
    if (nextBtn) {
        nextBtn.onclick = () => {
            if (state.busy || state.index !== cardIndex) return;
            state.busy = true;
            state.index = cardIndex + 1;
            state.reveal = null;
            state.draft = '';
            state.busy = false;
            studyRenderCards(memberId, state);
        };
    }
    const skipBtn = body.querySelector('[data-study-skip]');
    if (skipBtn) {
        skipBtn.onclick = async () => {
            if (state.busy || state.index !== cardIndex) return;
            const tok = studyCaptureToken(state);
            state.busy = true;
            if (input) state.draft = input.value;
            studyRenderCards(memberId, state);
            try {
                await studyFetchJson(`cards/${encodeURIComponent(card.id)}/hide`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId, hidden: true})
                });
                if (!studyIsAlive(tok) || state.index !== cardIndex) return;
                state.busy = false;
                state.checking = false;
                state.index = cardIndex + 1;
                state.reveal = null;
                state.draft = '';
                studyRenderCards(memberId, state);
            } catch (e) {
                if (!studyIsAlive(tok) || state.index !== cardIndex) return;
                state.busy = false;
                studyRenderCards(memberId, state);
                showGlobalAlert(studyErrorMessage(e, 'Could not skip this card.'));
            }
        };
    }
}

// --- 4. Practice test ------------------------------------------------------

function pwaStudyOpenTest(memberId, taskId, info) {
    if (!memberId || !taskId) return;
    pwaStudyEnsureSheet('Practice test');
    pwaStudyPush(memberId, {
        type: 'test', key: `test:${taskId}`,
        taskId, info: info || {},
        reviewId: info?.test_id || null,
        stage: 'load',
        drawing: false,
        drawSeq: 0,
        interactionSeq: 0,
        deferredRecovery: null,
    });
}

function pwaStudyOpenReview(memberId, taskId, testId) {
    pwaStudyOpenTest(memberId, taskId, {title: 'Short review', test_id: testId});
}

function studyTestReadPath(memberId, state) {
    return `tests/${encodeURIComponent(state.taskId)}?member_id=${encodeURIComponent(memberId)}`
        + (state.reviewId ? `&test_id=${encodeURIComponent(state.reviewId)}` : '');
}

function studyApplyTestPayload(state, data) {
    state.testId = data.test_id || data.id;
    state.questions = data.questions || [];
    state.lastAttempt = data.last_attempt || null;
    state.pendingCount = Number(data.pending_count || 0);
    state.covers = data.covers || null;
    state.poolSize = typeof data.pool_size === 'number' ? data.pool_size : null;
    state.smallPool = !!data.small_pool;
}

function studyTestRunActive(state) {
    return !!(state && state.stage === 'run');
}

function studyShortReviewButton(memberId, state) {
    if (currentMemberRole() !== 'child' || memberId !== selectedMemberId) return '';
    return `<button type="button" data-study-short-review ${state.drawing || studyTestRunActive(state) ? 'disabled' : ''} class="${STUDY_BTN_SEC} w-full">Short review</button>`;
}

function studyBindShortReview(body, memberId, state) {
    const btn = body.querySelector('[data-study-short-review]');
    if (btn) btn.onclick = () => studyDrawTest(memberId, state, true);
}

function studyDrawIsCurrent(state, tok, drawSeq) {
    if (!studyIsAlive(tok)) return false;
    if (!state || state.drawSeq !== drawSeq) return false;
    if ((state.interactionSeq || 0) !== drawSeq) return false;
    if (studyTestRunActive(state)) return false;
    return true;
}

function studyApplyDeferredRecovery(state) {
    const deferred = state && state.deferredRecovery;
    if (!deferred) return;
    if (deferred.loadGen === (state.loadGen || 0) && state.stage === 'intro' && !state.runStarted) {
        const fresh = deferred.fresh;
        if (fresh && Array.isArray(fresh.questions)) {
            const freshTestId = fresh.test_id || fresh.id || state.testId;
            studyApplyTestPayload(state, fresh);
            state.testId = freshTestId;
        }
        state.deferredRecovery = null;
    }
}

async function studyDrawTest(memberId, state, shortReview = false) {
    if (!state || state.drawing || studyTestRunActive(state)) return;
    const tok = studyCaptureToken(state);
    const drawSeq = (state.interactionSeq || 0) + 1;
    state.interactionSeq = drawSeq;
    state.drawSeq = drawSeq;
    state.drawing = true;
    studyRenderTest(memberId, state);
    try {
        const res = await studyFetchJson(`tests/${encodeURIComponent(state.taskId)}/${shortReview ? 'short-review' : 'draw'}`, {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({member_id: memberId})
        });
        if (state.drawSeq === drawSeq) {
            state.drawing = false;
        }
        if (!studyDrawIsCurrent(state, tok, drawSeq)) return;
        if (Array.isArray(res.questions)) {
            state.loadGen = (state.loadGen || 0) + 1;
            state.pendingCheck = null;
            state.deferredRecovery = null;
            studyApplyTestPayload(state, res);
            state.reviewId = shortReview ? state.testId : null;
            state.lastAttempt = null;
            state.buildMsg = '';
            state.runStarted = false;
            state.runTestId = null;
            state.runCovers = null;
            state.stage = 'intro';
            studyRenderTest(memberId, state);
        } else if (res.status === 'empty') {
            studyApplyDeferredRecovery(state);
            state.buildMsg = res.message;
            studyRenderTest(memberId, state);
        } else if (res.status === 'waiting') {
            studyApplyDeferredRecovery(state);
            const when = res.retry_at ? ` Next try at ${studyLocalTime(res.retry_at)}.` : '';
            state.buildMsg = `${res.message || "Waiting for today's AI allowance."}${when}`;
            studyRenderTest(memberId, state);
        } else if (res.status === 'no key') {
            studyApplyDeferredRecovery(state);
            state.buildMsg = 'Needs an AI provider key in Settings.';
            studyRenderTest(memberId, state);
        } else {
            studyApplyDeferredRecovery(state);
            state.buildMsg = 'Add or cover some readable material in the linked unit first.';
            studyRenderTest(memberId, state);
        }
    } catch (e) {
        if (state.drawSeq === drawSeq) {
            state.drawing = false;
        }
        if (!studyDrawIsCurrent(state, tok, drawSeq)) return;
        studyApplyDeferredRecovery(state);
        studyRenderTest(memberId, state);
        showGlobalAlert(studyErrorMessage(e, 'Could not build the practice test.'));
    }
}

async function studyRenderTest(memberId, state) {
    if (!pwaStudy || pwaStudy.memberId !== memberId || pwaStudyTopFrame() !== state) return;
    const title = state.info?.title || 'Practice test';
    const body = pwaStudyGetBody(title);
    if (!body) return;

    if (state.stage === 'load') {
        pwaStudyNextGen();
        state.loadGen = (state.loadGen || 0) + 1;
        state.interactionSeq = (state.interactionSeq || 0) + 1;
        state.drawing = false;
        state.drawSeq = 0;
        state.deferredRecovery = null;
        state.runStarted = false;
        state.runTestId = null;
        state.runCovers = null;
        const tok = studyCaptureToken(state);
        state.pendingCount = 0;
        state.buildMsg = '';
        state.covers = null;
        state.poolSize = null;
        state.smallPool = false;
        body.innerHTML = `${pwaStudyHeaderHtml(title)}<p class="text-xs text-gray-500 italic">Loading…</p>`;
        let data;
        try {
            data = await studyFetchJson(studyTestReadPath(memberId, state));
        } catch (e) {
            if (!studyIsAlive(tok)) return;
            studyRenderReadError(body, title, e, 'Could not load this practice test.', () => {
                state.stage = 'load';
                studyRenderTest(memberId, state);
            });
            return;
        }
        if (!studyIsAlive(tok)) return;

        if (data.status === 'waiting' && !state.info?.pick_units) {
            state.stage = 'waiting';
            state.waitMsg = 'Your practice test is being made. Check back soon.';
        } else if (data.status === 'none' || state.info?.pick_units) {
            const unitIds = !state.info?.pick_units && Array.isArray(data.unit_ids) ? data.unit_ids : [];
            const classKey = (state.info?.class_key || data.class_key || '').trim();
            if (unitIds.length > 0) {
                state.buildMsg = (data.message || '').trim();
                state.stage = 'none';
            } else {
                const qs = `member_id=${encodeURIComponent(memberId)}`
                    + (classKey ? `&class_key=${encodeURIComponent(classKey)}` : '');
                let fetchedUnits;
                try {
                    fetchedUnits = await studyFetchJson(`units?${qs}`);
                } catch (e) {
                    if (!studyIsAlive(tok)) return;
                    studyRenderReadError(body, title, e, 'Could not load units for this test.', () => {
                        state.stage = 'load';
                        studyRenderTest(memberId, state);
                    });
                    return;
                }
                if (!studyIsAlive(tok)) return;
                const scopedUnits = classKey ? fetchedUnits.filter(u => u.class_key === classKey) : fetchedUnits;
                state.pickClassKey = classKey;
                state.pickUnits = scopedUnits;
                state.stage = 'pick_units';
            }
        } else {
            studyApplyTestPayload(state, data);
            state.stage = 'intro';
        }
    }

    if (state.stage === 'waiting') {
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                <div class="rounded-xl bg-gray-800 p-4 text-sm text-gray-200 leading-snug" data-study-test-waiting>${mfEscape(state.waitMsg || 'Your practice test is being made. Check back soon.')}</div>
                <button type="button" data-study-test-refresh class="${STUDY_BTN_SEC} w-full">Refresh</button>
            </div>`;
        const refreshBtn = body.querySelector('[data-study-test-refresh]');
        if (refreshBtn) {
            refreshBtn.onclick = () => {
                state.stage = 'load';
                studyRenderTest(memberId, state);
            };
        }
        return;
    }

    if (state.stage === 'pick_units') {
        const units = state.pickUnits || [];
        const classKey = (state.pickClassKey || state.info?.class_key || '').trim();
        const emptyHtml = classKey
            ? `<p class="text-sm text-gray-400 italic">No units for this class yet.</p>
               <button type="button" data-study-new-unit class="${STUDY_BTN_PRIMARY} w-full">New unit</button>`
            : '<p class="text-sm text-gray-400 italic">No units yet. Add a unit from your class first.</p>';
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                <div class="text-base font-bold text-gray-100">Which unit is this test on?</div>
                ${units.length ? `
                    <div class="flex flex-col gap-2">
                        ${units.map(u => `
                            <label class="flex items-center gap-3 rounded-xl bg-gray-800 p-3 min-h-[44px] cursor-pointer">
                                <input type="checkbox" data-study-pick-unit value="${mfEscape(u.id)}" class="w-6 h-6 rounded-lg accent-indigo-500 shrink-0">
                                <span class="text-sm font-bold text-gray-100">${mfEscape(u.name)}</span>
                            </label>`).join('')}
                    </div>
                    <button type="button" data-study-save-units class="${STUDY_BTN_GREEN} w-full">Save</button>`
                    : emptyHtml}
            </div>`;
        const saveBtn = body.querySelector('[data-study-save-units]');
        if (saveBtn) {
            saveBtn.onclick = async () => {
                const tok = studyCaptureToken(state);
                const unitIds = Array.from(body.querySelectorAll('[data-study-pick-unit]:checked')).map(el => el.value);
                if (!unitIds.length) return showGlobalAlert('Pick at least one unit.');
                saveBtn.disabled = true;
                try {
                    await studyFetchJson(`tests/${encodeURIComponent(state.taskId)}/units`, {
                        method: 'POST', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({member_id: memberId, unit_ids: unitIds})
                    });
                    if (!studyIsAlive(tok)) return;
                    state.info.pick_units = false;
                    if (typeof pwaSchool !== 'undefined' && pwaSchool?.owner === memberId) pwaSchoolLoad();
                    state.stage = 'load';
                    studyRenderTest(memberId, state);
                } catch (e) {
                    if (!studyIsAlive(tok)) return;
                    saveBtn.disabled = false;
                    showGlobalAlert(studyErrorMessage(e, 'Could not save units.'));
                }
            };
        }
        const newUnitBtn = body.querySelector('[data-study-new-unit]');
        if (newUnitBtn && classKey) {
            newUnitBtn.onclick = async () => {
                const tok = studyCaptureToken(state);
                const raw = await promptInput('New unit', 'Give this unit a name (1 to 80 characters).',
                    {placeholder: 'Unit 1: Cells', okText: 'Add', maxLength: 80});
                if (!studyIsAlive(tok) || raw === null) return;
                const name = raw.trim();
                if (!name || name.length > 80) {
                    return showGlobalAlert('A unit name must be 1 to 80 characters.');
                }
                newUnitBtn.disabled = true;
                try {
                    await studyFetchJson('units', {
                        method: 'POST', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({member_id: memberId, class_key: classKey, name})
                    });
                    if (!studyIsAlive(tok)) return;
                    state.stage = 'load';
                    studyRenderTest(memberId, state);
                } catch (e) {
                    if (!studyIsAlive(tok)) return;
                    newUnitBtn.disabled = false;
                    showGlobalAlert(studyErrorMessage(e, 'Could not add the unit.'));
                }
            };
        }
        return;
    }

    if (state.stage === 'none') {
        const drawDis = state.drawing ? 'disabled' : '';
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                <p class="text-sm text-gray-300 leading-snug">Ready to draw a practice test from the taught material in this unit.</p>
                ${state.buildMsg ? `<div class="rounded-lg bg-amber-500/20 px-3 py-2 text-xs font-semibold text-amber-300" data-study-build-msg>${mfEscape(state.buildMsg)}</div>` : ''}
                <button type="button" data-study-make-test ${drawDis} class="${STUDY_BTN_PRIMARY} w-full">${state.drawing ? 'Making your practice test…' : 'New practice test'}</button>
                ${studyShortReviewButton(memberId, state)}
            </div>`;
        const makeBtn = body.querySelector('[data-study-make-test]');
        if (makeBtn) {
            makeBtn.onclick = () => studyDrawTest(memberId, state);
        }
        studyBindShortReview(body, memberId, state);
        return;
    }

    if (state.stage === 'intro') {
        const count = (state.questions || []).length;
        const drawDis = state.drawing ? 'disabled' : '';
        const pendingCount = Number(state.pendingCount || 0);
        const pendingBanner = studyPendingBannerFor(state, pendingCount);
        const poolN = typeof state.poolSize === 'number' ? state.poolSize : count;
        const smallPoolHtml = state.smallPool && poolN > 0
            ? `<div class="text-xs font-semibold text-amber-300 leading-snug" data-study-small-pool>Only ${poolN} question${poolN === 1 ? '' : 's'} so far; more come as the unit is taught.</div>`
            : '';
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                ${studyCoversHtml(state.covers, 'test')}
                ${state.info?.due_date ? `<div class="text-xs font-semibold text-indigo-300">Test date: ${mfEscape(studyDateLabel(state.info.due_date))}</div>` : ''}
                ${studyPendingSlotHtml(pendingBanner)}
                ${state.buildMsg ? `<div class="rounded-lg bg-amber-500/20 px-3 py-2 text-xs font-semibold text-amber-300" data-study-build-msg>${mfEscape(state.buildMsg)}</div>` : ''}
                <div class="rounded-xl bg-gray-800 p-4 flex flex-col gap-1">
                    <div class="text-sm font-bold text-gray-100">${count} question${count === 1 ? '' : 's'}</div>
                    ${smallPoolHtml}
                    ${state.lastAttempt ? `<div class="text-xs font-semibold text-gray-400">Last practice: ${mfEscape(state.lastAttempt)}</div>` : ''}
                </div>
                <button type="button" data-study-start-test ${count && !state.drawing ? '' : 'disabled'} class="${STUDY_BTN_PRIMARY} w-full">Start</button>
                <button type="button" data-study-new-test ${drawDis} class="${STUDY_BTN_SEC} w-full">${state.drawing ? 'Making your practice test…' : 'New practice test'}</button>
                ${studyShortReviewButton(memberId, state)}
            </div>`;
        studyBindCovers(body);
        studyBindShortReview(body, memberId, state);
        const startBtn = body.querySelector('[data-study-start-test]');
        if (startBtn) {
            startBtn.onclick = () => {
                if (state.drawing || !count) return;
                state.interactionSeq = (state.interactionSeq || 0) + 1;
                state.runStarted = true;
                state.runTestId = state.testId;
                state.runQuestions = state.questions.slice();
                state.runCovers = state.covers || null;
                state.isRetry = false;
                state.index = 0;
                state.results = [];
                state.missedItems = [];
                state.reveal = null;
                state.busy = false;
                state.checking = false;
                state.draft = '';
                state.stage = 'run';
                studyRenderTest(memberId, state);
            };
        }
        const newTestBtn = body.querySelector('[data-study-new-test]');
        if (newTestBtn) {
            newTestBtn.onclick = () => studyDrawTest(memberId, state);
        }
        const loadGen = state.loadGen || 0;
        studyEnsurePendingCheck(memberId, state, pendingCount, () => {
            studyFetchJson(studyTestReadPath(memberId, state))
                .then(fresh => {
                    if (!studyIsFrameActive(memberId, state)) return;
                    if ((state.loadGen || 0) !== loadGen) return;
                    if (!fresh || !Array.isArray(fresh.questions)) return;
                    const freshTestId = fresh.test_id || fresh.id || state.testId;
                    if (state.stage === 'intro' && !state.runStarted && !state.drawing) {
                        state.deferredRecovery = null;
                        studyApplyTestPayload(state, fresh);
                        state.testId = freshTestId;
                        studyRenderTest(memberId, state);
                    } else if (state.stage === 'intro' && !state.runStarted && state.drawing) {
                        state.deferredRecovery = {fresh, loadGen};
                    } else if (freshTestId === (state.runTestId || state.testId) && state.stage === 'run') {
                        state.lastAttempt = fresh.last_attempt || null;
                    }
                })
                .catch(() => {});
        });
        return;
    }

    if (state.stage === 'run') {
        const activeTestId = state.runTestId || state.testId;
        const qs = state.runQuestions || [];
        if (state.index >= qs.length) {
            if (state.isRetry) {
                const right = state.results.filter(r => r.status === 'right').length;
                state.interactionSeq = (state.interactionSeq || 0) + 1;
                state.drawing = false;
                state.retrySummary = `Missed ones done: ${right} of ${qs.length} right.`;
                state.stage = 'retry_done';
                return studyRenderTest(memberId, state);
            }
            pwaStudyNextGen();
            state.interactionSeq = (state.interactionSeq || 0) + 1;
            state.drawing = false;
            const tok = studyCaptureToken(state);
            body.innerHTML = `${pwaStudyHeaderHtml(title)}<p class="text-xs text-gray-500 italic">Saving your practice…</p>`;
            try {
                const attempt = await studyFetchJson(`tests/${encodeURIComponent(activeTestId)}/finish`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId, results: state.results})
                });
                if (!studyIsAlive(tok)) return;
                state.attempt = attempt;
                state.lastAttempt = attempt.attempt_line || null;
                state.stage = 'done';
                return studyRenderTest(memberId, state);
            } catch (e) {
                if (!studyIsAlive(tok)) return;
                showGlobalAlert(studyErrorMessage(e, 'Could not save this practice.'));
                state.stage = 'intro';
                return studyRenderTest(memberId, state);
            }
        }
        const qIndex = state.index;
        const q = qs[qIndex];
        const progressLabel = `${qIndex + 1} of ${qs.length}`;
        const isChoice = q.answer_kind === 'choice' && Array.isArray(q.choices);
        const isExplain = q.answer_kind === 'explain';
        const dis = state.busy ? 'disabled' : '';

        let answerUi = '';
        if (state.reveal) {
            answerUi = `
                ${studyRevealHtml(state.reveal)}
                <button type="button" data-study-next ${dis} class="${STUDY_BTN_PRIMARY} w-full">Next</button>`;
        } else if (isChoice) {
            answerUi = `
                ${state.checking ? '<div class="rounded-xl bg-gray-800 p-3 text-sm font-semibold text-gray-300" data-study-checking>Checking…</div>' : ''}
                <div class="flex flex-col gap-2">
                    ${q.choices.map((ch, i) => `
                        <button type="button" data-study-choice="${i}" ${dis}
                            class="w-full text-left px-4 py-3 min-h-[44px] rounded-xl bg-gray-800 border border-gray-700 text-gray-100 text-[15px] font-bold disabled:opacity-60">${mfEscape(ch)}</button>`).join('')}
                </div>`;
        } else {
            answerUi = `
                ${state.checking ? '<div class="rounded-xl bg-gray-800 p-3 text-sm font-semibold text-gray-300" data-study-checking>Checking…</div>' : ''}
                <div class="flex flex-col gap-2">
                    ${isExplain
                        ? `<textarea data-study-answer rows="3" placeholder="Type your answer…" ${dis} class="${STUDY_FIELD} resize-none"></textarea>`
                        : `<input type="text" data-study-answer placeholder="Type your answer…" ${dis} class="${STUDY_FIELD}">`}
                    <button type="button" data-study-check ${dis} class="${STUDY_BTN_PRIMARY} w-full">Check</button>
                </div>`;
        }

        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                ${studyCoversHtml(state.runCovers, 'test')}
                <div class="text-xs font-bold text-gray-400" data-study-counter>${mfEscape(progressLabel)}</div>
                <div class="rounded-xl bg-gray-800 p-4 text-base font-bold text-gray-100 leading-snug">${mfEscape(q.prompt)}</div>
                ${answerUi}
            </div>`;

        studyBindCovers(body);

        const input = body.querySelector('[data-study-answer]');
        if (input) {
            input.value = state.draft || '';
        }

        const submit = async given => {
            if (state.busy || state.index !== qIndex) return;
            const tok = studyCaptureToken(state);
            state.interactionSeq = (state.interactionSeq || 0) + 1;
            state.busy = true;
            state.checking = true;
            if (input) state.draft = input.value;
            studyRenderTest(memberId, state);
            try {
                const res = await studyFetchJson(`tests/${encodeURIComponent(activeTestId)}/answer`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId, question_id: q.id, given})
                });
                if (!studyIsAlive(tok) || state.index !== qIndex) return;
                state.busy = false;
                state.checking = false;
                state.reveal = res;
                state.results.push({question_id: q.id, status: res.status});
                if (res.status === 'wrong') {
                    state.missedItems.push({question: q, correct: res.correct || ''});
                }
                studyRenderTest(memberId, state);
            } catch (e) {
                if (!studyIsAlive(tok) || state.index !== qIndex) return;
                state.busy = false;
                state.checking = false;
                studyRenderTest(memberId, state);
                showGlobalAlert(studyErrorMessage(e, 'Could not check that answer.'));
            }
        };

        body.querySelectorAll('[data-study-choice]').forEach(btn => {
            btn.onclick = () => submit(Number(btn.dataset.studyChoice));
        });
        const checkBtn = body.querySelector('[data-study-check]');
        if (checkBtn && input) {
            checkBtn.onclick = () => {
                if (state.busy || state.index !== qIndex) return;
                const val = input.value.trim();
                if (!val) return showGlobalAlert('Type an answer first.');
                submit(val);
            };
            if (!isExplain) {
                input.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); checkBtn.click(); } };
            }
            if (!state.busy) input.focus();
        }
        const nextBtn = body.querySelector('[data-study-next]');
        if (nextBtn) {
            nextBtn.onclick = () => {
                if (state.busy || state.index !== qIndex) return;
                state.interactionSeq = (state.interactionSeq || 0) + 1;
                state.busy = true;
                state.index = qIndex + 1;
                state.reveal = null;
                state.draft = '';
                state.busy = false;
                studyRenderTest(memberId, state);
            };
        }
        return;
    }

    if (state.stage === 'done') {
        const missed = state.missedItems || [];
        const attemptLine = state.attempt?.attempt_line || '';
        const drawDis = state.drawing ? 'disabled' : '';
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                ${studyCoversHtml(state.runCovers, 'test')}
                ${state.buildMsg ? `<div class="rounded-lg bg-amber-500/20 px-3 py-2 text-xs font-semibold text-amber-300" data-study-build-msg>${mfEscape(state.buildMsg)}</div>` : ''}
                <div class="rounded-xl bg-gray-800 p-4">
                    <div class="text-xs font-semibold text-gray-400">Practice result</div>
                    <div class="text-lg font-bold text-gray-100 mt-1" data-study-attempt-line>${mfEscape(attemptLine)}</div>
                </div>
                ${missed.length ? `
                    <div class="flex flex-col gap-2">
                        <div class="text-xs font-black uppercase tracking-widest text-gray-500">Missed questions</div>
                        ${missed.map(m => `
                            <div class="rounded-xl bg-gray-800 p-3 flex flex-col gap-1">
                                <div class="text-sm font-bold text-gray-100 leading-snug">${mfEscape(m.question.prompt)}</div>
                                ${m.correct ? `<div class="text-xs text-gray-300">Answer: ${mfEscape(m.correct)}</div>` : ''}
                            </div>`).join('')}
                        <button type="button" data-study-retry-missed ${drawDis} class="${STUDY_BTN_PRIMARY} w-full">Try the missed ones</button>
                    </div>` : ''}
                <button type="button" data-study-take-another ${drawDis} class="${missed.length ? STUDY_BTN_SEC : STUDY_BTN_PRIMARY} w-full">${state.drawing ? 'Making your practice test…' : 'Take another'}</button>
                <button type="button" onclick="pwaStudyBack()" class="${STUDY_BTN_SEC} w-full">Done</button>
            </div>`;
        studyBindCovers(body);
        const retryBtn = body.querySelector('[data-study-retry-missed]');
        if (retryBtn && missed.length) {
            retryBtn.onclick = () => {
                if (state.drawing) return;
                state.interactionSeq = (state.interactionSeq || 0) + 1;
                state.runQuestions = missed.map(m => m.question);
                state.isRetry = true;
                state.index = 0;
                state.results = [];
                state.reveal = null;
                state.busy = false;
                state.checking = false;
                state.draft = '';
                state.stage = 'run';
                studyRenderTest(memberId, state);
            };
        }
        const anotherBtn = body.querySelector('[data-study-take-another]');
        if (anotherBtn) {
            anotherBtn.onclick = () => studyDrawTest(memberId, state);
        }
        return;
    }

    if (state.stage === 'retry_done') {
        const drawDis = state.drawing ? 'disabled' : '';
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                ${studyCoversHtml(state.runCovers, 'test')}
                ${state.buildMsg ? `<div class="rounded-lg bg-amber-500/20 px-3 py-2 text-xs font-semibold text-amber-300" data-study-build-msg>${mfEscape(state.buildMsg)}</div>` : ''}
                <div class="rounded-xl bg-gray-800 p-4 text-base font-bold text-gray-100">${mfEscape(state.retrySummary || 'Done.')}</div>
                <button type="button" data-study-take-another ${drawDis} class="${STUDY_BTN_PRIMARY} w-full">${state.drawing ? 'Making your practice test…' : 'Take another'}</button>
                <button type="button" onclick="pwaStudyBack()" class="${STUDY_BTN_SEC} w-full">Done</button>
            </div>`;
        studyBindCovers(body);
        const anotherBtn = body.querySelector('[data-study-take-another]');
        if (anotherBtn) {
            anotherBtn.onclick = () => studyDrawTest(memberId, state);
        }
    }
}

// --- 5. Add worksheet ------------------------------------------------------

function pwaStudyOpenWorksheet(memberId, classKey, preselectUnitId) {
    if (!memberId) return;
    pwaStudyEnsureSheet('Add worksheet');
    pwaStudyPush(memberId, {
        type: 'worksheet', key: `worksheet:${preselectUnitId || classKey || ''}`,
        classKey: classKey || '', preselectUnitId: preselectUnitId || null,
        stage: 'pick', error: '', reading: false, draft: null, units: [],
    });
}

async function studyFinishWorksheetRead(memberId, state, readRes, tok) {
    const body = pwaStudyGetBody('Add worksheet');
    if (!body || !studyIsAlive(tok)) return;
    let units;
    try {
        const qs = `member_id=${encodeURIComponent(memberId)}` + (state.classKey ? `&class_key=${encodeURIComponent(state.classKey)}` : '');
        units = await studyFetchJson(`units?${qs}`);
    } catch (e) {
        if (!studyIsAlive(tok)) return;
        state.reading = false;
        studyRenderReadError(body, 'Add worksheet', e, 'Could not load units.', () => {
            if (!pwaStudy || pwaStudy.memberId !== memberId || pwaStudyTopFrame() !== state) return;
            pwaStudyNextGen();
            const retryTok = studyCaptureToken(state);
            body.innerHTML = `${pwaStudyHeaderHtml('Add worksheet')}<p class="text-xs text-gray-500 italic">Loading…</p>`;
            studyFinishWorksheetRead(memberId, state, readRes, retryTok);
        });
        return;
    }
    if (!studyIsAlive(tok)) return;
    let chosenUnitId = state.preselectUnitId || '';
    if (!chosenUnitId) {
        try {
            const def = await studyFetchJson(`worksheet/default-unit?member_id=${encodeURIComponent(memberId)}&class_key=${encodeURIComponent(state.classKey || '')}`);
            if (!studyIsAlive(tok)) return;
            chosenUnitId = def.unit_id || '';
        } catch (e) {
            if (!studyIsAlive(tok)) return;
        }
    }
    if (!chosenUnitId && units.length) chosenUnitId = units[0].id;
    state.reading = false;
    state.units = units;
    state.draft = {title: readRes.title || '', text: readRes.text || '', unitId: chosenUnitId};
    state.stage = 'review';
    studyRenderWorksheet(memberId, state);
}

function studyRenderWorksheet(memberId, state) {
    if (!pwaStudy || pwaStudy.memberId !== memberId || pwaStudyTopFrame() !== state) return;
    const body = pwaStudyGetBody('Add worksheet');
    if (!body) return;

    if (state.stage === 'pick') {
        body.innerHTML = `
            ${pwaStudyHeaderHtml('Add worksheet')}
            <div class="flex flex-col gap-3">
                <p class="text-sm text-gray-300 leading-snug">Take or pick 1 to 6 photos of a worksheet.</p>
                <label class="block rounded-xl bg-gray-800 border border-gray-700 p-4 text-center cursor-pointer min-h-[44px]">
                    <span class="block text-sm font-bold text-gray-100">${state.reading ? 'Reading your worksheet…' : '📷 Choose worksheet photos'}</span>
                    <input type="file" accept="image/*" multiple capture="environment" data-study-worksheet-input
                        ${state.reading ? 'disabled' : ''} class="mt-2 block w-full text-xs text-gray-300">
                </label>
                ${state.reading ? '<div class="text-sm font-semibold text-indigo-300" data-study-ws-reading>Reading your worksheet…</div>' : ''}
                ${state.error ? `<div class="rounded-lg bg-red-500/20 px-3 py-2 text-xs font-semibold text-red-300" data-study-ws-error>${mfEscape(state.error)}</div>` : ''}
            </div>`;
        const input = body.querySelector('[data-study-worksheet-input]');
        if (input) {
            input.onchange = async () => {
                const files = Array.from(input.files || []);
                if (!files.length) return;
                if (files.length > 6) {
                    state.error = 'Up to 6 photos per worksheet.';
                    return studyRenderWorksheet(memberId, state);
                }
                const tok = studyCaptureToken(state);
                state.error = '';
                state.reading = true;
                studyRenderWorksheet(memberId, state);
                try {
                    const fd = new FormData();
                    fd.append('member_id', memberId);
                    files.forEach(f => fd.append('photos', f));
                    const r = await fetch(`${apiBase}api/study/worksheet/read`, {method: 'POST', body: fd});
                    if (!studyIsAlive(tok)) return;
                    const res = await r.json().catch(() => ({}));
                    if (!studyIsAlive(tok)) return;
                    if (!r.ok || res.error) {
                        state.reading = false;
                        state.error = studyErrorDetail(res, 'Could not read that worksheet.');
                        return studyRenderWorksheet(memberId, state);
                    }
                    await studyFinishWorksheetRead(memberId, state, res, tok);
                } catch (e) {
                    if (!studyIsAlive(tok)) return;
                    state.reading = false;
                    state.error = studyErrorMessage(e, 'Could not read that worksheet. Try again.');
                    studyRenderWorksheet(memberId, state);
                }
            };
        }
        return;
    }

    if (state.stage === 'review') {
        const units = state.units || [];
        body.innerHTML = `
            ${pwaStudyHeaderHtml('Review worksheet')}
            <div class="flex flex-col gap-3">
                <p class="text-xs font-semibold text-gray-400">Photos aren\'t kept, only this text.</p>
                <label class="flex flex-col gap-1">
                    <span class="text-xs font-semibold text-gray-400">Title</span>
                    <input type="text" data-study-ws-title maxlength="120" class="${STUDY_FIELD}">
                </label>
                <label class="flex flex-col gap-1">
                    <span class="text-xs font-semibold text-gray-400">Unit</span>
                    <select data-study-ws-unit class="${STUDY_FIELD}">
                        ${units.map(u => `<option value="${mfEscape(u.id)}">${mfEscape(u.name)}</option>`).join('')}
                    </select>
                </label>
                <label class="flex flex-col gap-1">
                    <span class="text-xs font-semibold text-gray-400">Text</span>
                    <textarea data-study-ws-text rows="8" class="${STUDY_FIELD}"></textarea>
                </label>
                <div class="flex gap-2 justify-end pt-1">
                    <button type="button" data-study-ws-cancel class="${STUDY_BTN_SEC}">Cancel</button>
                    <button type="button" data-study-ws-save class="${STUDY_BTN_GREEN}">Save</button>
                </div>
            </div>`;
        const titleEl = body.querySelector('[data-study-ws-title]');
        const textEl = body.querySelector('[data-study-ws-text]');
        const unitEl = body.querySelector('[data-study-ws-unit]');
        titleEl.value = state.draft?.title || '';
        textEl.value = state.draft?.text || '';
        if (state.draft?.unitId) unitEl.value = state.draft.unitId;

        body.querySelector('[data-study-ws-cancel]').onclick = () => pwaStudyBack();
        const saveBtn = body.querySelector('[data-study-ws-save]');
        saveBtn.onclick = async () => {
            const tok = studyCaptureToken(state);
            const unitId = unitEl.value;
            const text = textEl.value.trim();
            const title = titleEl.value.trim();
            if (!unitId) return showGlobalAlert('Choose a unit first.');
            if (!text) return showGlobalAlert('Worksheet text cannot be empty.');
            saveBtn.disabled = true;
            try {
                await studyFetchJson('worksheet/save', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId, unit_id: unitId, title, text})
                });
                if (!studyIsAlive(tok)) return;
                if (pwaStudy && pwaStudy.stack.length > 1) {
                    pwaStudy.stack.pop();
                    const top = pwaStudyTopFrame();
                    if (top && top.type === 'unit') {
                        pwaStudy.stack[pwaStudy.stack.length - 1] = pwaStudyNewFrame({
                            type: 'unit', key: `unit:${unitId}`, unitId,
                        });
                    }
                    pwaStudyNextGen();
                    pwaStudyRenderTop();
                } else {
                    pwaStudyReplaceTop(memberId, {type: 'unit', key: `unit:${unitId}`, unitId});
                }
            } catch (e) {
                if (!studyIsAlive(tok)) return;
                saveBtn.disabled = false;
                showGlobalAlert(studyErrorMessage(e, 'Could not save the worksheet.'));
            }
        };
    }
}
