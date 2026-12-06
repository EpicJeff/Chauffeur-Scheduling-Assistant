/* School standards: fixed choices and the class card shared by all class rows. */
const SCHOOL_GRADES = ['K', ...Array.from({length: 12}, (_, i) => String(i + 1))];
const SCHOOL_SUBJECTS = ['Math', 'Science', 'English Language Arts', 'Social Studies', 'History',
    'Spanish', 'French', 'Art', 'Music', 'Health', 'Physical Education', 'Computer Science'];
const SCHOOL_STATES = {
    AL:'Alabama', AK:'Alaska', AZ:'Arizona', AR:'Arkansas', CA:'California', CO:'Colorado',
    CT:'Connecticut', DE:'Delaware', DC:'District of Columbia', FL:'Florida', GA:'Georgia',
    HI:'Hawaii', ID:'Idaho', IL:'Illinois', IN:'Indiana', IA:'Iowa', KS:'Kansas', KY:'Kentucky',
    LA:'Louisiana', ME:'Maine', MD:'Maryland', MA:'Massachusetts', MI:'Michigan', MN:'Minnesota',
    MS:'Mississippi', MO:'Missouri', MT:'Montana', NE:'Nebraska', NV:'Nevada', NH:'New Hampshire',
    NJ:'New Jersey', NM:'New Mexico', NY:'New York', NC:'North Carolina', ND:'North Dakota',
    OH:'Ohio', OK:'Oklahoma', OR:'Oregon', PA:'Pennsylvania', RI:'Rhode Island', SC:'South Carolina',
    SD:'South Dakota', TN:'Tennessee', TX:'Texas', UT:'Utah', VT:'Vermont', VA:'Virginia',
    WA:'Washington', WV:'West Virginia', WI:'Wisconsin', WY:'Wyoming'
};

function schoolStandardsCard(info, state = {}) {
    const esc = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;');
    const buttonClass = 'bg-gray-700 text-gray-200 text-sm rounded-lg px-3 py-1.5';
    const action = (id, label, extra = '') => `<button type="button" data-standards-action="${id}"
        ${state.busy ? 'disabled' : ''} ${extra} class="${buttonClass}">${label}</button>`;
    if (!info) return `<p class="text-xs text-gray-500" role="status">${esc(state.error || 'Loading standards…')}</p>`
        + (state.error ? action('reload', 'Retry') : '');
    let source = 'None';
    if ((info.source || '').startsWith('api:')) {
        source = [SCHOOL_STATES[info.state] || info.state, info.subject,
            info.grade ? 'Grade ' + info.grade : ''].filter(Boolean).join(' · ') || 'Standards API';
    } else if ((info.source || '').startsWith('link:')) {
        try { source = new URL(info.source.slice(5)).hostname; } catch (_) { source = 'Standards link'; }
    }
    const status = state.error || state.status || info.status || '';
    const count = (info.standards || []).length;
    return `<div class="flex flex-col gap-2" data-standards-card>
        <div class="text-sm font-bold text-gray-300">Standards</div>
        <div class="text-sm text-gray-300" data-standards-source>${esc(source)}</div>
        <div class="text-xs text-gray-500">${(info.standards || []).length} standards · Read: ${esc(info.read_at ? new Date(info.read_at).toLocaleDateString() : 'Never')}</div>
        <div class="text-xs text-gray-300" role="status">${esc(state.busy ? 'Reading standards… This can take a while.' : status)}</div>
        ${(state.sets || []).length ? `<div class="flex flex-col gap-2" data-standards-picks>${state.sets.map(row =>
            action('pick', esc(row.title), `data-set-id="${esc(row.id)}"`)).join('')}</div>` : ''}
        <div class="flex gap-2 flex-wrap">
            ${info.has_key ? action('lookup', 'Look up') : ''}
            ${info.source ? action('refresh', 'Refresh') + action('remove', 'Remove') : ''}
        </div>
        <label class="text-sm text-gray-400">Standards URL
            <input type="url" data-standards-url value="${esc(state.url || '')}" ${state.busy ? 'disabled' : ''}
                placeholder="https://…" class="w-full bg-gray-900 border border-gray-600 rounded px-3 py-1.5 text-white text-sm">
        </label>
        <div>${action('link', 'Add standards link')}</div>
    </div>`;
}
