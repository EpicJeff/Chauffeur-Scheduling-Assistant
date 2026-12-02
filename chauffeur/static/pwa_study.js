// Study aids phone pages (Canvas modules + scanned worksheets):
// - Class Units list, Unit page (study sheet, flashcards, practice tests,
//   Coming up, Materials with taught line & worksheet management, Update now)
// - Card runner (unit flashcards and My Day's today's cards)
// - Practice test runner (including test-to-unit picker, Make practice test,
//   and Try the missed ones)
// - Add worksheet (1-6 photos -> read -> editable review -> save)
//
// Loaded by app.html after pwa_school.js; reuses its globals (apiBase,
// selectedMemberId, mfEscape, pwaIsAdult, schoolDayHeading, _pwaModal,
// promptInput, promptChoice, promptConfirm, showGlobalAlert,
// refreshTodaySurfaces). Every server string is escaped with mfEscape; every
// fetch uses `${apiBase}api/study/...`; never uses browser dialogs.

let pwaStudy = null; // {memberId, stack: [{type, ...}]}

const STUDY_FIELD = 'w-full bg-gray-950 border border-gray-700 rounded-xl p-3 text-gray-100 text-[16px] focus:outline-none focus:border-blue-500 disabled:opacity-60';
const STUDY_BTN_PRIMARY = 'px-4 py-2.5 min-h-[44px] rounded-xl bg-indigo-600 text-white text-sm font-bold disabled:opacity-60';
const STUDY_BTN_GREEN = 'px-4 py-2.5 min-h-[44px] rounded-xl bg-green-600 text-white text-sm font-bold disabled:opacity-60';
const STUDY_BTN_SEC = 'px-3 py-2 min-h-[44px] rounded-xl bg-gray-800 border border-gray-700 text-gray-200 text-sm font-bold disabled:opacity-60';
const STUDY_BTN_SM = 'px-3 py-2 min-h-[44px] rounded-lg bg-gray-700 text-gray-100 text-xs font-bold disabled:opacity-60';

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
    if (!pwaStudy || pwaStudy.memberId !== memberId) {
        pwaStudy = {memberId, stack: [frame]};
    } else {
        const top = pwaStudy.stack[pwaStudy.stack.length - 1];
        if (top && top.type === frame.type && top.key && top.key === frame.key) {
            pwaStudy.stack[pwaStudy.stack.length - 1] = frame;
        } else {
            pwaStudy.stack.push(frame);
        }
    }
    pwaStudyRenderTop();
}

function pwaStudyBack() {
    if (!pwaStudy || pwaStudy.stack.length <= 1) return pwaStudyClose();
    pwaStudy.stack.pop();
    pwaStudyRenderTop();
}

function pwaStudyRenderTop() {
    if (!pwaStudy || !pwaStudy.stack.length) return pwaStudyClose();
    const frame = pwaStudy.stack[pwaStudy.stack.length - 1];
    if (frame.type === 'units') return studyRenderUnits(pwaStudy.memberId, frame.classKey, frame.classDisplay);
    if (frame.type === 'unit') return studyRenderUnit(pwaStudy.memberId, frame.unitId);
    if (frame.type === 'cards') return studyRenderCards(pwaStudy.memberId, frame);
    if (frame.type === 'test') return studyRenderTest(pwaStudy.memberId, frame);
    if (frame.type === 'worksheet') return studyRenderWorksheet(pwaStudy.memberId, frame);
}

async function studyFetchJson(path, opts) {
    const r = await fetch(`${apiBase}api/study/${path}`, opts);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
        const err = new Error(data.detail || data.error || 'Request failed');
        err.status = r.status;
        err.data = data;
        throw err;
    }
    return data;
}

// --- 1. Class Units list ---------------------------------------------------

function pwaStudyOpenUnits(memberId, classKey, classDisplay) {
    if (!memberId) return;
    pwaStudyEnsureSheet('Units');
    pwaStudyPush(memberId, {type: 'units', key: `units:${classKey || ''}`, classKey: classKey || '', classDisplay: classDisplay || classKey || 'Units'});
}

async function studyRenderUnits(memberId, classKey, classDisplay) {
    const body = pwaStudyEnsureSheet('Units');
    if (!body) return;
    body.innerHTML = `${pwaStudyHeaderHtml(classDisplay || 'Units')}<p class="text-xs text-gray-500 italic">Loading…</p>`;
    let units = [];
    try {
        const qs = `member_id=${encodeURIComponent(memberId)}` + (classKey ? `&class_key=${encodeURIComponent(classKey)}` : '');
        units = await studyFetchJson(`units?${qs}`);
    } catch (e) {
        body.innerHTML = `${pwaStudyHeaderHtml(classDisplay || 'Units')}<p class="text-xs text-gray-500 italic">Could not load units.</p>`;
        return;
    }
    if (!pwaStudy || pwaStudy.memberId !== memberId) return;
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
        ${pwaStudyHeaderHtml(classDisplay || 'Units')}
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
    if (addBtn) addBtn.onclick = () => studyNewUnit(memberId, classKey, classDisplay);
}

async function studyNewUnit(memberId, classKey, classDisplay) {
    const raw = await promptInput('New unit', 'Give this unit a name (1 to 80 characters).',
        {placeholder: 'Unit 1: Cells', okText: 'Add', maxLength: 80});
    if (raw === null) return;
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
        return showGlobalAlert(e.message || 'Could not add the unit.');
    }
    studyRenderUnits(memberId, classKey, classDisplay);
}

// --- 2. Unit page ----------------------------------------------------------

function pwaStudyOpenUnit(memberId, unitId) {
    if (!memberId || !unitId) return;
    pwaStudyEnsureSheet('Unit');
    pwaStudyPush(memberId, {type: 'unit', key: `unit:${unitId}`, unitId});
}

async function studyRenderUnit(memberId, unitId, bannerText) {
    const body = pwaStudyEnsureSheet('Unit');
    if (!body) return;
    body.innerHTML = `${pwaStudyHeaderHtml('Unit')}<p class="text-xs text-gray-500 italic">Loading…</p>`;
    let data;
    try {
        data = await studyFetchJson(`units/${encodeURIComponent(unitId)}?member_id=${encodeURIComponent(memberId)}`);
    } catch (e) {
        body.innerHTML = `${pwaStudyHeaderHtml('Unit')}<p class="text-xs text-gray-500 italic">Could not load this unit.</p>`;
        return;
    }
    if (!pwaStudy || pwaStudy.memberId !== memberId) return;
    const unit = data.unit || {};
    const sections = data.sections || [];
    const cards = data.cards || [];
    const materials = (data.materials || []).filter(m => !m.hidden).sort((a, b) => a.position - b.position);
    const line = data.line || {};
    const tests = data.tests || [];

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

    const renderSectionBlock = s => `
        <div class="rounded-xl bg-gray-800 p-3 flex flex-col gap-1.5">
            <div class="text-sm font-bold text-gray-100">${mfEscape(s.heading)}</div>
            <ul class="list-disc pl-5 space-y-1 text-sm text-gray-200 leading-snug">
                ${(s.bullets || []).map(b => `<li>${mfEscape(b)}</li>`).join('')}
            </ul>
        </div>`;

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
                    const icon = m.source === 'scan' ? '📷 Worksheet' : '📄 Canvas';
                    const isScan = m.source === 'scan';
                    return `
                    <div class="rounded-lg bg-gray-800 p-3 flex flex-col gap-2" data-study-material-id="${mfEscape(m.id)}">
                        <div class="flex items-start justify-between gap-2">
                            <div class="min-w-0">
                                <div class="text-xs font-semibold text-gray-400">${icon}</div>
                                <div class="text-sm font-bold text-gray-100 leading-snug">${mfEscape(m.title)}</div>
                            </div>
                            <div class="flex flex-wrap gap-1 justify-end shrink-0">
                                ${m.coming_up ? '<span class="text-xs font-bold px-1.5 py-0.5 rounded bg-gray-700 text-gray-300">Coming up</span>' : ''}
                                ${m.readable === false ? '<span class="text-xs font-bold px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300">Can\'t read this file</span>' : ''}
                            </div>
                        </div>
                        <div class="flex flex-wrap gap-1.5">
                            <button type="button" data-study-line-btn data-pos="${mfEscape(String(m.position))}" class="${STUDY_BTN_SM}">Covered up to here</button>
                            ${isScan ? `<button type="button" data-study-ws-rename class="${STUDY_BTN_SM}">Rename</button>` : ''}
                            ${isScan ? `<button type="button" data-study-ws-move class="${STUDY_BTN_SM}">Move</button>` : ''}
                            ${isScan ? `<button type="button" data-study-ws-delete class="${STUDY_BTN_SM} text-red-300">Delete</button>` : ''}
                        </div>
                    </div>`;
                }).join('') : '<p class="text-xs text-gray-500 italic">No materials yet.</p>'}
            </div>
        </details>`;

    body.innerHTML = `
        ${pwaStudyHeaderHtml(unit.name || 'Unit')}
        <div class="flex flex-col gap-3">
            <div class="text-xs font-semibold text-gray-400 leading-snug" data-study-top-line>${mfEscape(topMetaParts.join(' · '))}</div>
            ${studyProgressHtml(data.progress)}
            ${unit.status_line ? `<div class="rounded-lg bg-amber-500/20 px-3 py-2 text-xs font-semibold text-amber-300" data-study-status-line>${mfEscape(unit.status_line)}</div>` : ''}
            ${bannerText ? `<div class="rounded-lg bg-gray-800 px-3 py-2 text-xs font-semibold text-gray-200" data-study-update-banner>${mfEscape(bannerText)}</div>` : ''}
            <div class="flex flex-col gap-2">
                <div class="text-xs font-black uppercase tracking-widest text-gray-500">Study sheet</div>
                ${taughtSections.length ? taughtSections.map(renderSectionBlock).join('')
                    : '<p class="text-xs text-gray-500 italic">No study sheet notes yet.</p>'}
            </div>
            <div class="flex flex-col gap-1.5">
                <div class="text-xs font-black uppercase tracking-widest text-gray-500">Flashcards</div>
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
            </div>
        </div>`;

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
            try {
                await studyFetchJson(`units/${encodeURIComponent(unitId)}/line`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId, position: null})
                });
                studyRenderUnit(memberId, unitId);
            } catch (e) { showGlobalAlert(e.message || 'Could not update the line.'); }
        };
    }
    body.querySelectorAll('[data-study-material-id]').forEach(row => {
        const matId = row.dataset.studyMaterialId;
        const mat = materials.find(m => m.id === matId);
        if (!mat) return;
        const lineBtn = row.querySelector('[data-study-line-btn]');
        if (lineBtn) {
            lineBtn.onclick = async () => {
                try {
                    await studyFetchJson(`units/${encodeURIComponent(unitId)}/line`, {
                        method: 'POST', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({member_id: memberId, position: mat.position})
                    });
                    studyRenderUnit(memberId, unitId);
                } catch (e) { showGlobalAlert(e.message || 'Could not move the line.'); }
            };
        }
        const renameBtn = row.querySelector('[data-study-ws-rename]');
        if (renameBtn) {
            renameBtn.onclick = async () => {
                const next = await promptInput('Rename worksheet', '', {value: mat.title || '', okText: 'Save', maxLength: 120});
                if (next === null || !next.trim()) return;
                try {
                    await studyFetchJson(`materials/${encodeURIComponent(matId)}`, {
                        method: 'PATCH', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({member_id: memberId, title: next.trim()})
                    });
                    studyRenderUnit(memberId, unitId);
                } catch (e) { showGlobalAlert(e.message || 'Could not rename worksheet.'); }
            };
        }
        const moveBtn = row.querySelector('[data-study-ws-move]');
        if (moveBtn) {
            moveBtn.onclick = async () => {
                let classUnits = [];
                try {
                    classUnits = await studyFetchJson(`units?member_id=${encodeURIComponent(memberId)}&class_key=${encodeURIComponent(unit.class_key || '')}`);
                } catch (e) { return showGlobalAlert('Could not load units.'); }
                const others = classUnits.filter(u => u.id !== unitId);
                if (!others.length) return showGlobalAlert('No other units in this class.');
                const destId = await promptChoice('Move worksheet to unit', mat.title || '',
                    others.map(u => ({label: u.name, value: u.id})));
                if (!destId) return;
                try {
                    await studyFetchJson(`materials/${encodeURIComponent(matId)}`, {
                        method: 'PATCH', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({member_id: memberId, unit_id: destId})
                    });
                    studyRenderUnit(memberId, unitId);
                } catch (e) { showGlobalAlert(e.message || 'Could not move worksheet.'); }
            };
        }
        const delBtn = row.querySelector('[data-study-ws-delete]');
        if (delBtn) {
            delBtn.onclick = async () => {
                const ok = await promptConfirm('Delete this worksheet?', mat.title || '', 'Delete', 'Keep');
                if (!ok) return;
                try {
                    await studyFetchJson(`materials/${encodeURIComponent(matId)}?member_id=${encodeURIComponent(memberId)}`,
                        {method: 'DELETE'});
                    studyRenderUnit(memberId, unitId);
                } catch (e) { showGlobalAlert(e.message || 'Could not delete worksheet.'); }
            };
        }
    });
    const addWsBtn = body.querySelector('[data-study-add-worksheet]');
    if (addWsBtn) {
        addWsBtn.onclick = () => pwaStudyOpenWorksheet(memberId, unit.class_key || '', unitId);
    }
    const updBtn = body.querySelector('[data-study-update-now]');
    if (updBtn) {
        updBtn.onclick = async () => {
            updBtn.disabled = true;
            updBtn.textContent = 'Updating…';
            try {
                const res = await studyFetchJson(`units/${encodeURIComponent(unitId)}/update`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId})
                });
                const when = res.retry_at ? ` · next try at ${studyLocalTime(res.retry_at)}` : '';
                const msg = `Update: ${res.status || 'done'}${when}`;
                studyRenderUnit(memberId, unitId, msg);
            } catch (e) {
                updBtn.disabled = false;
                updBtn.textContent = 'Update now';
                showGlobalAlert(e.message || 'Could not update right now.');
            }
        };
    }
}

// --- 3. Card runner (flashcards & today's cards) ---------------------------

function pwaStudyRunCards(memberId, cards, title) {
    pwaStudyEnsureSheet(title || 'Flashcards');
    pwaStudyPush(memberId, {
        type: 'cards', key: `cards:${title || 'deck'}`,
        title: title || 'Flashcards', cards: cards || [],
        index: 0, right: 0, wrong: 0, pending: 0,
        checking: false, reveal: null,
    });
}

async function pwaStudyOpenToday(memberId) {
    if (!memberId) return;
    const body = pwaStudyEnsureSheet('Cards to review');
    pwaStudy = {memberId, stack: []};
    body.innerHTML = `${pwaStudyHeaderHtml('Cards to review')}<p class="text-xs text-gray-500 italic">Loading…</p>`;
    try {
        const cards = await studyFetchJson(`cards/today?member_id=${encodeURIComponent(memberId)}`);
        pwaStudyRunCards(memberId, cards, 'Cards to review');
    } catch (e) {
        body.innerHTML = `${pwaStudyHeaderHtml('Cards to review')}<p class="text-xs text-gray-500 italic">Could not load today\'s cards.</p>`;
    }
}

function studyRenderCards(memberId, state) {
    const body = pwaStudyEnsureSheet(state.title || 'Flashcards');
    if (!body) return;
    const cards = state.cards || [];
    if (!cards.length) {
        body.innerHTML = `
            ${pwaStudyHeaderHtml(state.title || 'Flashcards')}
            <p class="text-sm text-gray-400 italic py-2">No cards to review right now.</p>
            <button type="button" onclick="pwaStudyBack()" class="${STUDY_BTN_SEC} w-full mt-3">Done</button>`;
        return;
    }
    if (state.index >= cards.length) {
        body.innerHTML = `
            ${pwaStudyHeaderHtml(state.title || 'Flashcards')}
            <div class="rounded-xl bg-gray-800 p-4 flex flex-col gap-2">
                <div class="text-base font-bold text-gray-100" data-study-cards-done>Done: ${state.right} right, ${state.wrong} to practise again.</div>
                ${state.pending ? `<div class="text-xs font-semibold text-amber-300">${state.pending} not checked yet.</div>` : ''}
            </div>
            <button type="button" onclick="pwaStudyBack()" class="${STUDY_BTN_PRIMARY} w-full mt-3">Back</button>`;
        return;
    }
    const card = cards[state.index];
    const progressLabel = `${state.index + 1} of ${cards.length}`;
    const isChoice = card.answer_kind === 'choice' && Array.isArray(card.choices);
    const isExplain = card.answer_kind === 'explain';

    let answerUi = '';
    if (state.reveal) {
        answerUi = `
            ${studyRevealHtml(state.reveal)}
            <div class="flex flex-col gap-2 mt-1">
                <button type="button" data-study-next class="${STUDY_BTN_PRIMARY} w-full">Next</button>
                <button type="button" data-study-skip class="${STUDY_BTN_SEC} w-full">Skip this one</button>
            </div>`;
    } else if (state.checking) {
        answerUi = `<div class="rounded-xl bg-gray-800 p-3 text-sm font-semibold text-gray-300" data-study-checking>Checking…</div>`;
    } else if (isChoice) {
        answerUi = `
            <div class="flex flex-col gap-2">
                ${card.choices.map((ch, i) => `
                    <button type="button" data-study-choice="${i}"
                        class="w-full text-left px-4 py-3 min-h-[44px] rounded-xl bg-gray-800 border border-gray-700 text-gray-100 text-[15px] font-bold">${mfEscape(ch)}</button>`).join('')}
            </div>
            <button type="button" data-study-skip class="${STUDY_BTN_SEC} w-full mt-1">Skip this one</button>`;
    } else {
        answerUi = `
            <div class="flex flex-col gap-2">
                ${isExplain
                    ? `<textarea data-study-answer rows="3" placeholder="Type your answer…" class="${STUDY_FIELD} resize-none"></textarea>`
                    : `<input type="text" data-study-answer placeholder="Type your answer…" class="${STUDY_FIELD}">`}
                <button type="button" data-study-check class="${STUDY_BTN_PRIMARY} w-full">Check</button>
                <button type="button" data-study-skip class="${STUDY_BTN_SEC} w-full">Skip this one</button>
            </div>`;
    }

    body.innerHTML = `
        ${pwaStudyHeaderHtml(state.title || 'Flashcards')}
        <div class="flex flex-col gap-3">
            <div class="text-xs font-bold text-gray-400" data-study-counter>${mfEscape(progressLabel)}</div>
            <div class="rounded-xl bg-gray-800 p-4 text-base font-bold text-gray-100 leading-snug">${mfEscape(card.front)}</div>
            ${answerUi}
        </div>`;

    const submit = async given => {
        state.checking = true;
        studyRenderCards(memberId, state);
        try {
            const res = await studyFetchJson(`cards/${encodeURIComponent(card.id)}/answer`, {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({member_id: memberId, given})
            });
            state.checking = false;
            state.reveal = res;
            if (res.status === 'right') state.right += 1;
            else if (res.status === 'wrong') state.wrong += 1;
            else state.pending += 1;
            studyRenderCards(memberId, state);
        } catch (e) {
            state.checking = false;
            studyRenderCards(memberId, state);
            showGlobalAlert(e.message || 'Could not check that answer.');
        }
    };

    body.querySelectorAll('[data-study-choice]').forEach(btn => {
        btn.onclick = () => submit(Number(btn.dataset.studyChoice));
    });
    const checkBtn = body.querySelector('[data-study-check]');
    const input = body.querySelector('[data-study-answer]');
    if (checkBtn && input) {
        checkBtn.onclick = () => {
            const val = input.value.trim();
            if (!val) return showGlobalAlert('Type an answer first.');
            submit(val);
        };
        if (!isExplain) {
            input.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); checkBtn.click(); } };
        }
        input.focus();
    }
    const nextBtn = body.querySelector('[data-study-next]');
    if (nextBtn) {
        nextBtn.onclick = () => {
            state.index += 1;
            state.reveal = null;
            studyRenderCards(memberId, state);
        };
    }
    const skipBtn = body.querySelector('[data-study-skip]');
    if (skipBtn) {
        skipBtn.onclick = async () => {
            skipBtn.disabled = true;
            try {
                await studyFetchJson(`cards/${encodeURIComponent(card.id)}/hide`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId, hidden: true})
                });
                state.index += 1;
                state.reveal = null;
                studyRenderCards(memberId, state);
            } catch (e) {
                skipBtn.disabled = false;
                showGlobalAlert(e.message || 'Could not skip this card.');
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
        stage: 'load',
    });
}

async function studyRenderTest(memberId, state) {
    const body = pwaStudyEnsureSheet(state.info?.title || 'Practice test');
    if (!body) return;
    const title = state.info?.title || 'Practice test';

    if (state.stage === 'load') {
        body.innerHTML = `${pwaStudyHeaderHtml(title)}<p class="text-xs text-gray-500 italic">Loading…</p>`;
        let data;
        try {
            data = await studyFetchJson(`tests/${encodeURIComponent(state.taskId)}?member_id=${encodeURIComponent(memberId)}`);
        } catch (e) {
            body.innerHTML = `${pwaStudyHeaderHtml(title)}<p class="text-xs text-gray-500 italic">Could not load this practice test.</p>`;
            return;
        }
        if (!pwaStudy || pwaStudy.memberId !== memberId) return;

        if (data.status === 'waiting') {
            state.stage = 'waiting';
            state.waitMsg = 'Your practice test is being made. Check back soon.';
        } else if (data.status === 'none') {
            let allUnits = [];
            try {
                allUnits = await studyFetchJson(`units?member_id=${encodeURIComponent(memberId)}`);
            } catch (e) { allUnits = []; }
            const linked = allUnits.some(u => u.test && u.test.task_id === state.taskId);
            if (!linked) {
                const classKey = state.info?.class_key || '';
                const classUnits = classKey ? allUnits.filter(u => u.class_key === classKey) : allUnits;
                state.pickUnits = classUnits.length ? classUnits : allUnits;
                state.stage = 'pick_units';
            } else {
                state.stage = 'none';
            }
        } else {
            state.testId = data.test_id || data.id;
            state.questions = data.questions || [];
            state.lastAttempt = data.last_attempt || null;
            state.stage = 'intro';
        }
    }

    if (state.stage === 'waiting') {
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="rounded-xl bg-gray-800 p-4 text-sm text-gray-200 leading-snug" data-study-test-waiting>${mfEscape(state.waitMsg || 'Your practice test is being made. Check back soon.')}</div>`;
        return;
    }

    if (state.stage === 'pick_units') {
        const units = state.pickUnits || [];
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
                    : '<p class="text-sm text-gray-400 italic">No units yet. Add a unit from your class first.</p>'}
            </div>`;
        const saveBtn = body.querySelector('[data-study-save-units]');
        if (saveBtn) {
            saveBtn.onclick = async () => {
                const unitIds = Array.from(body.querySelectorAll('[data-study-pick-unit]:checked')).map(el => el.value);
                if (!unitIds.length) return showGlobalAlert('Pick at least one unit.');
                saveBtn.disabled = true;
                try {
                    await studyFetchJson(`tests/${encodeURIComponent(state.taskId)}/units`, {
                        method: 'POST', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({member_id: memberId, unit_ids: unitIds})
                    });
                    state.stage = 'load';
                    studyRenderTest(memberId, state);
                } catch (e) {
                    saveBtn.disabled = false;
                    showGlobalAlert(e.message || 'Could not save units.');
                }
            };
        }
        return;
    }

    if (state.stage === 'none') {
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                <p class="text-sm text-gray-300 leading-snug">Ready to build a practice test from the taught material in this unit.</p>
                ${state.buildMsg ? `<div class="rounded-lg bg-amber-500/20 px-3 py-2 text-xs font-semibold text-amber-300">${mfEscape(state.buildMsg)}</div>` : ''}
                <button type="button" data-study-make-test class="${STUDY_BTN_PRIMARY} w-full">Make practice test</button>
            </div>`;
        const makeBtn = body.querySelector('[data-study-make-test]');
        if (makeBtn) {
            makeBtn.onclick = async () => {
                makeBtn.disabled = true;
                makeBtn.textContent = 'Building your practice test…';
                try {
                    const res = await studyFetchJson(`tests/${encodeURIComponent(state.taskId)}/build`, {
                        method: 'POST', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({member_id: memberId})
                    });
                    if (Array.isArray(res.questions)) {
                        state.testId = res.test_id || res.id;
                        state.questions = res.questions;
                        state.lastAttempt = null;
                        state.stage = 'intro';
                        studyRenderTest(memberId, state);
                    } else if (res.status === 'waiting') {
                        const when = res.retry_at ? ` Next try at ${studyLocalTime(res.retry_at)}.` : '';
                        state.buildMsg = `${res.message || 'Waiting for today\'s AI allowance.'}${when}`;
                        studyRenderTest(memberId, state);
                    } else if (res.status === 'no key') {
                        state.buildMsg = 'Needs an AI provider key in Settings.';
                        studyRenderTest(memberId, state);
                    } else {
                        state.buildMsg = 'Add or cover some readable material in the linked unit first.';
                        studyRenderTest(memberId, state);
                    }
                } catch (e) {
                    makeBtn.disabled = false;
                    makeBtn.textContent = 'Make practice test';
                    showGlobalAlert(e.message || 'Could not build the practice test.');
                }
            };
        }
        return;
    }

    if (state.stage === 'intro') {
        const count = (state.questions || []).length;
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                ${state.info?.due_date ? `<div class="text-xs font-semibold text-indigo-300">Test date: ${mfEscape(studyDateLabel(state.info.due_date))}</div>` : ''}
                <div class="rounded-xl bg-gray-800 p-4 flex flex-col gap-1">
                    <div class="text-sm font-bold text-gray-100">${count} question${count === 1 ? '' : 's'}</div>
                    ${state.lastAttempt ? `<div class="text-xs font-semibold text-gray-400">Last practice: ${mfEscape(state.lastAttempt)}</div>` : ''}
                </div>
                <button type="button" data-study-start-test ${count ? '' : 'disabled'} class="${STUDY_BTN_PRIMARY} w-full">Start</button>
            </div>`;
        const startBtn = body.querySelector('[data-study-start-test]');
        if (startBtn) {
            startBtn.onclick = () => {
                state.runQuestions = state.questions.slice();
                state.isRetry = false;
                state.index = 0;
                state.results = [];
                state.missedItems = [];
                state.reveal = null;
                state.checking = false;
                state.stage = 'run';
                studyRenderTest(memberId, state);
            };
        }
        return;
    }

    if (state.stage === 'run') {
        const qs = state.runQuestions || [];
        if (state.index >= qs.length) {
            if (state.isRetry) {
                const right = state.results.filter(r => r.status === 'right').length;
                state.retrySummary = `Missed ones done: ${right} of ${qs.length} right.`;
                state.stage = 'retry_done';
                return studyRenderTest(memberId, state);
            }
            body.innerHTML = `${pwaStudyHeaderHtml(title)}<p class="text-xs text-gray-500 italic">Saving your practice…</p>`;
            try {
                const attempt = await studyFetchJson(`tests/${encodeURIComponent(state.testId)}/finish`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId, results: state.results})
                });
                state.attempt = attempt;
                state.lastAttempt = attempt.attempt_line || null;
                state.stage = 'done';
                return studyRenderTest(memberId, state);
            } catch (e) {
                showGlobalAlert(e.message || 'Could not save this practice.');
                state.stage = 'intro';
                return studyRenderTest(memberId, state);
            }
        }
        const q = qs[state.index];
        const progressLabel = `${state.index + 1} of ${qs.length}`;
        const isChoice = q.answer_kind === 'choice' && Array.isArray(q.choices);
        const isExplain = q.answer_kind === 'explain';

        let answerUi = '';
        if (state.reveal) {
            answerUi = `
                ${studyRevealHtml(state.reveal)}
                <button type="button" data-study-next class="${STUDY_BTN_PRIMARY} w-full">Next</button>`;
        } else if (state.checking) {
            answerUi = `<div class="rounded-xl bg-gray-800 p-3 text-sm font-semibold text-gray-300" data-study-checking>Checking…</div>`;
        } else if (isChoice) {
            answerUi = `
                <div class="flex flex-col gap-2">
                    ${q.choices.map((ch, i) => `
                        <button type="button" data-study-choice="${i}"
                            class="w-full text-left px-4 py-3 min-h-[44px] rounded-xl bg-gray-800 border border-gray-700 text-gray-100 text-[15px] font-bold">${mfEscape(ch)}</button>`).join('')}
                </div>`;
        } else {
            answerUi = `
                <div class="flex flex-col gap-2">
                    ${isExplain
                        ? `<textarea data-study-answer rows="3" placeholder="Type your answer…" class="${STUDY_FIELD} resize-none"></textarea>`
                        : `<input type="text" data-study-answer placeholder="Type your answer…" class="${STUDY_FIELD}">`}
                    <button type="button" data-study-check class="${STUDY_BTN_PRIMARY} w-full">Check</button>
                </div>`;
        }

        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                <div class="text-xs font-bold text-gray-400" data-study-counter>${mfEscape(progressLabel)}</div>
                <div class="rounded-xl bg-gray-800 p-4 text-base font-bold text-gray-100 leading-snug">${mfEscape(q.prompt)}</div>
                ${answerUi}
            </div>`;

        const submit = async given => {
            state.checking = true;
            studyRenderTest(memberId, state);
            try {
                const res = await studyFetchJson(`tests/${encodeURIComponent(state.testId)}/answer`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({member_id: memberId, question_id: q.id, given})
                });
                state.checking = false;
                state.reveal = res;
                state.results.push({question_id: q.id, status: res.status});
                if (res.status === 'wrong') {
                    state.missedItems.push({question: q, correct: res.correct || ''});
                }
                studyRenderTest(memberId, state);
            } catch (e) {
                state.checking = false;
                studyRenderTest(memberId, state);
                showGlobalAlert(e.message || 'Could not check that answer.');
            }
        };

        body.querySelectorAll('[data-study-choice]').forEach(btn => {
            btn.onclick = () => submit(Number(btn.dataset.studyChoice));
        });
        const checkBtn = body.querySelector('[data-study-check]');
        const input = body.querySelector('[data-study-answer]');
        if (checkBtn && input) {
            checkBtn.onclick = () => {
                const val = input.value.trim();
                if (!val) return showGlobalAlert('Type an answer first.');
                submit(val);
            };
            if (!isExplain) {
                input.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); checkBtn.click(); } };
            }
            input.focus();
        }
        const nextBtn = body.querySelector('[data-study-next]');
        if (nextBtn) {
            nextBtn.onclick = () => {
                state.index += 1;
                state.reveal = null;
                studyRenderTest(memberId, state);
            };
        }
        return;
    }

    if (state.stage === 'done') {
        const missed = state.missedItems || [];
        const attemptLine = state.attempt?.attempt_line || '';
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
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
                        <button type="button" data-study-retry-missed class="${STUDY_BTN_PRIMARY} w-full">Try the missed ones</button>
                    </div>` : ''}
                <button type="button" onclick="pwaStudyBack()" class="${STUDY_BTN_SEC} w-full">Done</button>
            </div>`;
        const retryBtn = body.querySelector('[data-study-retry-missed]');
        if (retryBtn && missed.length) {
            retryBtn.onclick = () => {
                state.runQuestions = missed.map(m => m.question);
                state.isRetry = true;
                state.index = 0;
                state.results = [];
                state.reveal = null;
                state.checking = false;
                state.stage = 'run';
                studyRenderTest(memberId, state);
            };
        }
        return;
    }

    if (state.stage === 'retry_done') {
        body.innerHTML = `
            ${pwaStudyHeaderHtml(title)}
            <div class="flex flex-col gap-3">
                <div class="rounded-xl bg-gray-800 p-4 text-base font-bold text-gray-100">${mfEscape(state.retrySummary || 'Done.')}</div>
                <button type="button" onclick="pwaStudyBack()" class="${STUDY_BTN_PRIMARY} w-full">Done</button>
            </div>`;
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

function studyRenderWorksheet(memberId, state) {
    const body = pwaStudyEnsureSheet('Add worksheet');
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
                state.error = '';
                state.reading = true;
                studyRenderWorksheet(memberId, state);
                try {
                    const fd = new FormData();
                    fd.append('member_id', memberId);
                    files.forEach(f => fd.append('photos', f));
                    const r = await fetch(`${apiBase}api/study/worksheet/read`, {method: 'POST', body: fd});
                    const res = await r.json().catch(() => ({}));
                    if (!r.ok || res.error) {
                        state.reading = false;
                        state.error = res.error || res.detail || 'Could not read that worksheet.';
                        return studyRenderWorksheet(memberId, state);
                    }
                    let units = [];
                    try {
                        const qs = `member_id=${encodeURIComponent(memberId)}` + (state.classKey ? `&class_key=${encodeURIComponent(state.classKey)}` : '');
                        units = await studyFetchJson(`units?${qs}`);
                    } catch (e) { units = []; }
                    let chosenUnitId = state.preselectUnitId || '';
                    if (!chosenUnitId) {
                        try {
                            const def = await studyFetchJson(`worksheet/default-unit?member_id=${encodeURIComponent(memberId)}&class_key=${encodeURIComponent(state.classKey || '')}`);
                            chosenUnitId = def.unit_id || '';
                        } catch (e) { /* keep empty */ }
                    }
                    if (!chosenUnitId && units.length) chosenUnitId = units[0].id;
                    state.reading = false;
                    state.units = units;
                    state.draft = {title: res.title || '', text: res.text || '', unitId: chosenUnitId};
                    state.stage = 'review';
                    studyRenderWorksheet(memberId, state);
                } catch (e) {
                    state.reading = false;
                    state.error = 'Could not read that worksheet. Try again.';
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
                if (pwaStudy && pwaStudy.stack.length > 1) {
                    pwaStudy.stack.pop();
                    const top = pwaStudy.stack[pwaStudy.stack.length - 1];
                    if (top && top.type === 'unit') top.unitId = unitId;
                    pwaStudyRenderTop();
                } else {
                    pwaStudyOpenUnit(memberId, unitId);
                }
            } catch (e) {
                saveBtn.disabled = false;
                showGlobalAlert(e.message || 'Could not save the worksheet.');
            }
        };
    }
}
