function pwaHouseQuestionsDismissed(params, dismissed) { return pwaHouseQuestionIds(params).every(id => dismissed.has(id)); }
function pwaHouseQuestionIds(params) { return params?.id ? [params.id] : (params?.questions || '').split(',').filter(Boolean); }
// Argyle home's card contract (docs/design/argyle-home.md). Pure functions
// only at the top of this file: tests/test_pwa_cards.py runs them under node
// with no document and no window. The mounting registry (PwaCards) is
// declared at the bottom and is the only part that touches the page.

// The catalog ids. Pinned equal to services/app_cards.py CARD_IDS.
const PWA_CARD_IDS = ['next_thing', 'needs_you', 'day', 'plan_day', 'drive',
    'chores', 'lists', 'tasks', 'projects', 'rewards', 'meal', 'house_ask', 'fun'];

// Cards whose `date` parameter an instant question may set.
const PWA_DATED_CARDS = ['day', 'plan_day', 'meal'];
const PWA_WEEKDAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];

// Need kinds that mean "waiting on you" for the greeting.
const PWA_GREETING_YES_KINDS = ['request', 'review', 'proposal', 'needs_driver', 'status', 'mission_ask'];

// A drive starting within this many minutes is the greeting.
const PWA_GREETING_DRIVE_MINUTES = 180;

// Instant questions: the normalised text (fillers stripped, see
// pwaCardNormalise) maps to a card. A trailing "today" / "tomorrow" sets the
// date of a card that takes one. Anything not listed goes to Argyle.
const PWA_CARD_PHRASES = {
    'day': ['day'], 'today': ['day'], 'schedule': ['day'], 'agenda': ['day'],
    "what's on": ['day'], 'on': ['day'], 'tomorrow': ['day', 'tomorrow'],
    'next': ['next_thing'], 'next thing': ['next_thing'], "what's next": ['next_thing'],
    'next drive': ['next_thing'], 'next up': ['next_thing'],
    "who's driving": ['plan_day'], 'who is driving': ['plan_day'], 'drives': ['plan_day'],
    'plan': ['plan_day'], 'timeline': ['plan_day'],
    'needs you': ['needs_you'], 'needs me': ['needs_you'], 'what needs me': ['needs_you'],
    'what needs my yes': ['needs_you'], 'waiting on me': ['needs_you'], 'inbox': ['needs_you'],
    'chores': ['chores'], 'chores to check': ['chores', null, 'check'],
    'available chores': ['chores', null, 'available'],
    'lists': ['lists'], 'list': ['lists'], 'shopping list': ['lists'], 'shopping': ['lists'],
    'groceries': ['lists'], 'grocery list': ['lists'],
    'tasks': ['tasks'], 'household tasks': ['tasks'], 'to dos': ['tasks'], 'todos': ['tasks'],
    'projects': ['projects'], 'rewards': ['rewards'], 'points': ['rewards'],
    'dinner': ['meal'], "what's for dinner": ['meal'], 'whats for dinner': ['meal'],
    'for dinner': ['meal'], 'meal': ['meal'], 'dinner tonight': ['meal'],
    'meals': ['meal'], 'menu': ['meal'],
    'house questions': ['house_ask'], 'house question': ['house_ask'], 'what did you notice': ['house_ask'],
    'something fun': ['fun'], 'fun ideas': ['fun'], 'saved ideas': ['fun'],
};

const PWA_CARD_LEADING_FILLERS = ['show me ', 'show ', 'open ', 'can i see ', 'let me see ',
    'what is ', 'what are ', 'whats ', "what's ", 'my ', 'the ', 'our '];

function pwaCardKey(card, params) {
    const p = params || {};
    return card + '|' + Object.keys(p).sort().map(k => k + '=' + p[k]).join('&');
}

function pwaCardNormalise(text) {
    let s = String(text || '').toLowerCase().replace(/[‘’]/g, "'")
        .replace(/[^a-z0-9' ]+/g, ' ').replace(/\s+/g, ' ').trim();
    s = s.replace(/ please$/, '').replace(/^please /, '');
    let changed = true;
    while (changed) {
        changed = false;
        for (const filler of PWA_CARD_LEADING_FILLERS) {
            // "what's next" and "what's on" are phrases themselves; keep them.
            if (s.startsWith(filler) && !PWA_CARD_PHRASES[s]) {
                s = s.slice(filler.length).trim();
                changed = true;
            }
        }
    }
    return s;
}

// The next date falling on weekday `name` (today counts) as YYYY-MM-DD on the
// phone's clock, or null when `name` is not a weekday. Mirrors
// services/app_cards.py weekday_date.
function pwaCardWeekday(name, now) {
    const index = PWA_WEEKDAYS.indexOf(String(name || '').toLowerCase());
    if (index < 0) return null;
    const d = new Date(now == null ? Date.now() : now);
    d.setHours(12, 0, 0, 0);
    d.setDate(d.getDate() + (index - d.getDay() + 7) % 7);
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0')
        + '-' + String(d.getDate()).padStart(2, '0');
}

// -> {card, params} for an instant question, or null (ask Argyle).
// A trailing today, tomorrow or weekday ("schedule for thursday", "drives on
// friday", "dinner tomorrow") dates a dated card; a weekday is resolved
// against `now` (default: the phone's clock). A bare weekday is that day.
function pwaCardMatch(text, now) {
    let s = pwaCardNormalise(text);
    if (!s) return null;
    if (['week', 'this week', 'week ahead', 'next week', 'weekend', 'this weekend'].includes(s)) {
        const start = new Date(now == null ? new Date() : now);
        start.setHours(12, 0, 0, 0);
        let length = 7;
        if (s === 'next week') start.setDate(start.getDate() + ((8 - start.getDay()) % 7 || 7));
        else if (s.includes('weekend')) {
            const weekday = start.getDay();
            start.setDate(start.getDate() + (weekday === 0 ? 0 : (6 - weekday + 7) % 7));
            length = weekday === 0 ? 1 : 2;
        }
        const iso = d => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0')
            + '-' + String(d.getDate()).padStart(2, '0');
        const end = new Date(start); end.setDate(end.getDate() + length - 1);
        return {card: 'day', params: {date: iso(start), ...(length > 1 ? {through: iso(end)} : {})}};
    }
    let date = null;
    if (PWA_WEEKDAYS.includes(s)) {
        date = s;
        s = 'day';
    }
    const tail = new RegExp(' (today|tomorrow|' + PWA_WEEKDAYS.join('|') + ')$').exec(s);
    if (tail && !PWA_CARD_PHRASES[s]) {
        date = tail[1];
        s = s.slice(0, -tail[0].length).trim().replace(/ (on|for)$/, '');
    }
    if (date && PWA_WEEKDAYS.includes(date)) date = pwaCardWeekday(date, now);
    const hit = PWA_CARD_PHRASES[s];
    if (!hit) return null;
    const [card, fixedDate, segment] = hit;
    const params = {};
    if (PWA_DATED_CARDS.includes(card)) params.date = date || fixedDate || 'today';
    else if (date && (card === 'fun' || date !== 'today')) return null;
    if (card === 'chores') params.segment = segment || 'mine';
    return {card, params};
}

function pwaGreetingMinutes(mins) {
    if (mins < 60) return `${mins} min`;
    const h = Math.floor(mins / 60), m = mins % 60;
    return m ? `${h} h ${m} min` : `${h} h`;
}

// The greeting's ranked cards: [{card, params, why}], best first, never empty.
// inputs: {needs: pwaNeedsYou(...) output, rows: pwaRowsFromDom(...) rows}.
// Order: a drive underway; a mission ask; a board finished since the last
// open; anything else waiting on you; a drive within three hours; the next
// timed thing today; the day. Duplicates drop out, so [1] is
// the runner-up a swipe shows.
function pwaGreetingCandidates(inputs, now) {
    const clock = new Date(now).getTime();
    const rows = Array.isArray(inputs && inputs.rows) ? inputs.rows : [];
    const needs = Array.isArray(inputs && inputs.needs) ? inputs.needs : [];
    const suggestion = inputs && inputs.suggestion && typeof inputs.suggestion === 'object' && inputs.suggestion.id
        ? inputs.suggestion : null;
    const out = [], seen = new Set(), shown = new Set();
    const add = (card, params, why, extra) => {
        const key = pwaCardKey(card, params);
        if (seen.has(key)) return;
        seen.add(key);
        out.push(extra ? {card, params, why, ...extra} : {card, params, why});
    };
    const addSuggestion = () => {
        if (!suggestion) return;
        const hasCard = !!(suggestion.card && suggestion.card.card);
        const card = hasCard ? suggestion.card.card : 'suggestion';
        const params = hasCard ? (suggestion.card.params || {}) : {id: suggestion.id};
        add(card, params, suggestion.line || '', {suggestion});
    };
    const timed = rows.filter(r => !r.notGoing && !r.allDay && Number.isFinite(new Date(r.start).getTime())
        && Number.isFinite(new Date(r.end).getTime())
        && !['completed', 'done', 'past'].includes(r.state));
    const driveCard = r => r.eventId ? ['drive', {event_id: r.eventId,
        ...(r.legId ? {leg_id: r.legId} : {})}] : ['next_thing', {}];
    const live = timed.filter(r => r.kind === 'drive' && new Date(r.start).getTime() <= clock
        && clock <= new Date(r.end).getTime());
    if (live.length) {
        const [c, p] = driveCard(live[0]);
        shown.add(live[0]);
        add(c, p, `You're on the road to ${live[0].title}`);
    }
    const houseAsks = (Array.isArray(inputs?.houseAsks) ? inputs.houseAsks : []).filter(a => a.state === 'open');
    const houseUrgent = houseAsks.some(a => a.importance === 'urgent');
    const addHouse = () => {
        if (houseAsks.length) add('house_ask', houseAsks.length === 1 ? {id: houseAsks[0].id} : {questions: houseAsks.map(a => a.id).sort().join(',')},
            houseAsks.length === 1 ? houseAsks[0].text : `${houseAsks.length} questions about the house`);
    };
    if (houseUrgent) addHouse();
    const waiting = needs.filter(n => PWA_GREETING_YES_KINDS.includes(n.kind));
    const missionAsk = waiting.find(n => n.kind === 'mission_ask');
    if (missionAsk) add('needs_you', {}, missionAsk.title);
    if (!houseUrgent) addHouse();
    for (const board of (Array.isArray(inputs?.readyBoards) ? inputs.readyBoards : [])) {
        add('projects', {project_id:board.project_id, board_id:board.board_id}, `Your ${(String(board.title || '').replace(/(^|\s+)options$/i, '') || 'board')} options are ready`);
    }
    if (waiting.length) {
        add('needs_you', {}, waiting.length === 1 ? waiting[0].title
            : `${waiting.length} things are waiting on you`);
    }
    const soon = timed.filter(r => r.kind === 'drive' && new Date(r.start).getTime() > clock
        && new Date(r.start).getTime() - clock <= PWA_GREETING_DRIVE_MINUTES * 60000)
        .sort((a, b) => new Date(a.start) - new Date(b.start));
    if (soon.length) {
        const mins = Math.max(1, Math.ceil((new Date(soon[0].start).getTime() - clock) / 60000));
        const [c, p] = driveCard(soon[0]);
        shown.add(soon[0]);
        add(c, p, `Leave in ${pwaGreetingMinutes(mins)} for ${soon[0].title}`);
    }
    if (suggestion && suggestion.lead) addSuggestion();
    const today = new Date(clock);
    const sameDay = d => d.getFullYear() === today.getFullYear() && d.getMonth() === today.getMonth()
        && d.getDate() === today.getDate();
    const next = timed.filter(r => new Date(r.end).getTime() >= clock && sameDay(new Date(r.start)))
        .sort((a, b) => new Date(a.start) - new Date(b.start))[0];
    // The next thing is not offered again when a drive card above already shows it.
    if (next && !shown.has(next)) add('next_thing', {}, `Next: ${next.title}`);
    if (suggestion && !suggestion.lead) addSuggestion();
    add('day', {date: 'today'}, 'Your day');
    return out;
}

// Each card's parameter names. Pinned equal to services/app_cards.py CATALOG.
const PWA_CARD_PARAMS = {
    next_thing: [], needs_you: [], day: ['date', 'through', 'scope'], plan_day: ['date'],
    drive: ['event_id', 'leg_id'], chores: ['segment'], lists: ['list_id'],
    house_ask: ['id'], tasks: [], projects: ['project_id', 'board_id'], rewards: [], meal: ['date'], fun: ['batch', 'idea'],
};

// A notification's card link (services/card_talk.py deep_link):
// "?card=drive&card_event_id=ev1" -> {card, params}, or null. Unknown cards
// are null; unknown parameters and values that are not plain ids drop out.
function pwaCardFromQuery(search) {
    const q = new URLSearchParams(String(search || ''));
    const card = q.get('card');
    if (!card || !PWA_CARD_IDS.includes(card)) return null;
    const params = {};
    for (const name of PWA_CARD_PARAMS[card]) {
        const value = q.get('card_' + name);
        if (value && /^[A-Za-z0-9_.:@\-]{1,400}$/.test(value)) params[name] = value;
    }
    return {card, params};
}

// Recent cards, newest first, at most `max`; an entry already in the list
// moves to the front. entry: {card, params, ...} or anything with a `key`.
function pwaRecentPush(list, entry, max = 6) {
    const keyOf = e => e.key || pwaCardKey(e.card, e.params);
    const key = keyOf(entry);
    return [entry, ...(Array.isArray(list) ? list : []).filter(e => keyOf(e) !== key)].slice(0, max);
}

// --- page side -------------------------------------------------------------
// PwaCards.register(id, {mount(el, params) -> restore(), summary?(el, params)
// -> restore()}) is filled in by the Argyle home build (one entry per
// PWA_CARD_IDS id). mount moves the builder's own node into `el` and returns
// the function that puts it back; it returns null when the card has nothing
// to show (the caller then shows a bubble). Never clone a builder's node.
//
// summary (docs/design/argyle-cards-fit.md) is the compact view Argyle home
// shows in its card host: it BUILDS a small node of its own that leads with
// the answer (from now, most urgent first, no tabs, actions visible), from the
// same data and row builders as the full surface, and returns the function
// that removes it; null means "no compact view", and the caller mounts the
// full surface at natural height instead. "Show all" always uses mount.
var PwaCards = (typeof window !== 'undefined') ? (window.PwaCards = window.PwaCards || (function () {
    const registry = {};
    return {
        register(id, entry) { registry[id] = entry; },
        has(id) { return !!registry[id]; },
        hasSummary(id) { return !!(registry[id] && typeof registry[id].summary === 'function'); },
        mount(id, el, params) {
            const entry = registry[id];
            return entry ? entry.mount(el, params || {}) : null;
        },
        summary(id, el, params) {
            const entry = registry[id];
            return entry && typeof entry.summary === 'function' ? entry.summary(el, params || {}) : null;
        },
        ids() { return Object.keys(registry); },
    };
})()) : null;
