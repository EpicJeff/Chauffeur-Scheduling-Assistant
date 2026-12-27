"""Run the Something fun card, full screen and door under node/jsdom; scratch in TEMP."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

HARNESS = r"""
const fs = require('fs'), assert = require('assert');
const {JSDOM} = require('jsdom');
const staticDir = process.argv[2];

const dom = new JSDOM(
  '<!doctype html><html data-audience="adult"><head></head><body>' +
  '<div id="pwa-home"><div id="host"></div></div>' +
  '<button id="opener-btn" type="button">Open Fun</button>' +
  '</body></html>',
  {url: 'http://localhost/app', runScripts: 'dangerously'}
);
const w = dom.window, d = w.document, host = d.getElementById('host');
const style = d.createElement('style');
style.textContent = fs.readFileSync(`${staticDir}/pwa_shell.css`, 'utf8');
d.head.append(style);

w.eval(`
  var apiBase = 'ingress/';
  var selectedMemberId = 'avery';
  var currentView = 'myday';
  var use24h = false;
  var selectedDriverId = 'd0';
  var membersData = [
    {id: 'avery', name: 'Avery Test', role: 'parent', status: 'active'},
    {id: 'jordan', name: 'Jordan Test', role: 'adult', status: 'active'},
    {id: 'pip', name: 'Pip Test', role: 'child', status: 'active'},
    {id: 'robin', name: 'Robin Helper', role: 'helper', status: 'active'},
    {id: 'guest1', name: 'Sam Guest', role: 'guest', status: 'active'},
  ];
`);
let role = 'parent';
let childStage = '';
w.currentMemberRole = () => role;
w.pwaIsAdult = () => !!w.selectedMemberId && role !== 'child';
w.pwaChildStage = () => role === 'child' ? (childStage || 'navigator') : '';
w.pwaAllowed = () => true;
w.pwaOrbAllowed = () => w.pwaIsAdult();
w.pwaHouseHasProjects = () => false;
w.chfFeatureOn = () => true;
w.kidCan = () => true;
w.pwaOpenProfile = () => {};
w.todayStr = () => '2026-12-19';
w.pwaNow = () => new Date('2026-12-19T09:00:00');
w.mfEscape = s => String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;')
  .replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');

let refreshCount = 0;
w.refreshTodaySurfaces = (force) => { if (force) refreshCount++; };
w.pwaRefreshPlan = () => {};
w.alert = () => { throw new Error('browser alert forbidden'); };
w.confirm = () => { throw new Error('browser confirm forbidden'); };
w.prompt = () => { throw new Error('browser prompt forbidden'); };

for (const file of ['pwa_clock.js', 'pwa_cards.js', 'pwa_fun.js', 'pwa_card_mounts.js']) {
  w.eval(fs.readFileSync(`${staticDir}/${file}`, 'utf8'));
}
const shellSrc = fs.readFileSync(`${staticDir}/pwa_shell.js`, 'utf8');
for (const name of ['pwaIcon', 'pwaFeatures']) {
  w.eval(shellSrc.match(new RegExp('function ' + name + '\\([\\s\\S]*?\\n\\}'))[0]);
}

const tick = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setTimeout(r, 0)); };

function mkIdea(overrides = {}) {
  return {
    id: 'i1', batch: 'b1', title: 'Build a pillow fort', kind: 'home',
    minutes: 45, minutes_label: '45 min',
    why: 'Cozy way to spend a chilly morning.',
    fits: "You're all free from 9:00 AM.",
    place: null,
    window: {date: '2026-12-19', start: '09:00', end: '09:45', label: '9:00 AM to 9:45 AM'},
    people: [{id: 'avery', name: 'Avery Test'}, {id: 'pip', name: 'Pip Test'}],
    source: null, check: '', state: 'offered', mine: true, can_plan: 'add',
    ...overrides,
  };
}

function response(data, status = 200) {
  return {ok: status < 400, status, json: async () => data};
}

function edit(el, value, event = 'input') {
  el.value = value;
  el.dispatchEvent(new w.Event(event, {bubbles: true}));
}

async function regression(scenario) {
  const q = selector => host.querySelector(selector);
  const click = selector => q(selector).click();
  const action = (id, name) => `[data-fun-idea="${id}"] [data-fun-action="${name}"]`;
  const idea = mkIdea({id: 'i1', state: 'saved'});
  const other = mkIdea({id: 'i2', state: 'saved'});
  const event = {title: idea.title, date: idea.window.date, start: '09:00', end: '09:45', people: idea.people};
  const [form, outcome] = scenario.split('/');
  const isBusyTest = ['ask', 'own', 'plan'].includes(form);
  const askWithOpenPlan = scenario === 'old-plan-new-ask';
  const offered = scenario === 'duplicates' || askWithOpenPlan;
  const summary = form === 'summary';
  if (outcome === 'asked') {
    role = 'child';
    w.selectedMemberId = 'pip';
    idea.can_plan = 'ask';
  }
  let resolvePending;
  let pendingBody;
  let asks = 0;
  const removed = [];
  w.fetch = async (url, init) => {
    const method = init?.method || 'GET';
    const body = init?.body ? JSON.parse(init.body) : {};
    const pending = (form === 'ask' && url.endsWith('/ideas')) ||
      (form === 'own' && url.endsWith('/fun') && method === 'POST') ||
      (form === 'plan' && url.endsWith('/plan') && body.confirm);
    if (pending) {
      pendingBody = body;
      return new Promise(resolve => { resolvePending = resolve; });
    }
    if (method === 'GET') return response({
      ideas: offered ? [{...idea, state: 'offered'}, {...other, state: 'offered'}] : [],
      saved: offered || scenario === 'fallback' ? [] : [idea, other],
      planned: [],
    });
    if (url.endsWith('/ideas')) return response(
      scenario === 'fallback' ? {batch: 'saved-batch', ideas: [idea]} :
        {batch: 'next', ideas: askWithOpenPlan ? [mkIdea({id: 'next'})] : []}
    );
    if (url.endsWith('/save')) return response({idea});
    if (url.endsWith('/done')) {
      return response({idea: {...(url.includes('/i2/') ? other : idea), state: 'done'}});
    }
    if (method === 'DELETE') {
      removed.push(url);
      return response({status: 'success'});
    }
    if (url.endsWith('/plan') && !body.confirm) {
      asks++;
      return response({status: 'confirm', event, action: idea.can_plan});
    }
    if (url.endsWith('/plan')) return response({
      idea: {...idea, id: url.includes('/i2/') ? 'i2' : idea.id, state: outcome === 'asked' ? 'asked' : 'planned'},
    });
    throw new Error(`Unexpected request: ${method} ${url}`);
  };

  const undo = summary ? w.PwaFun.summary(host, {}) : w.PwaFun.mount(host, offered ? {batch: 'b1'} : {});
  await tick();
  if (askWithOpenPlan) {
    click(action('i1', 'plan'));
    await tick();
    const time = q('[data-fun-plan-time]');
    edit(time, '14:30');
    time.focus();
    click('[data-fun-submit]');
    await tick();
    assert(q('[data-fun-idea="next"]'));
    const liveTime = q('[data-fun-idea="i1"] [data-fun-plan-time]');
    assert(liveTime, 'a new ask preserves the open plan from the old batch');
    assert.equal(liveTime.value, '14:30');
    assert.strictEqual(d.activeElement, liveTime);
    click('[data-fun-plan-cancel]');
    assert.equal(q('[data-fun-idea="i1"]'), null);
  } else if (isBusyTest) {
    const about = '[data-fun-about]';
    const title = '[data-fun-own-title]';
    const planDate = '[data-fun-plan-date]';
    const planTime = '[data-fun-plan-time]';
    const person = '[data-fun-plan-person][value="jordan"]';
    const submit = {ask: '[data-fun-submit]', own: '[data-fun-own-submit]', plan: '[data-fun-plan-confirm]'}[form];
    const status = {ask: '[data-fun-ask-status]', own: '[data-fun-own-status]', plan: '[data-fun-plan-error]'}[form];
    const text = form === 'own' ? title : about;
    edit(q(text), 'First draft');
    click('[data-fun-who="kids"]');
    edit(q('[data-fun-when-date]'), '2026-12-20');
    edit(q('[data-fun-own-kind]'), 'nearby', 'change');
    edit(q('[data-fun-own-minutes]'), '90', 'change');
    click(action('i1', 'plan'));
    await tick();
    edit(q(planDate), '2026-12-21');
    edit(q(planTime), '13:45');
    q(person).click();
    click(submit);
    assert(resolvePending, 'request was sent');
    // This independent action repaints while the request is pending.
    click(action('i2', 'remove'));
    assert(q(submit).disabled, 'pending button stays disabled after repaint');
    assert.equal(q(text).value, 'First draft', 'first edit survives independent repaint');
    const draft = q(text);
    draft.focus();
    edit(draft, 'Draft for later');
    assert.strictEqual(q(text), draft, 'typing does not repaint');
    draft.setSelectionRange(2, 5, 'backward');
    if (form === 'plan') edit(q(planTime), '15:15');
    const statusCode = {success: 200, failure: 500, conflict: 409}[outcome];
    const message = outcome === 'conflict' ? 'Already running' : 'Try again later';
    resolvePending(outcome === 'success' ? response({
      note: 'Ideas ready',
      ideas: [mkIdea({id: 'new', title: 'Draw a map'})],
      idea: {...idea, id: form === 'own' ? 'own-new' : idea.id, state: form === 'own' ? 'saved' : 'planned'},
    }) : response({detail: message}, statusCode));
    await tick();
    if (outcome === 'success') {
      if (form === 'ask') assert.equal(q(status).textContent, 'Ideas ready');
      if (form === 'own') assert.equal(q(status).textContent, 'Saved.');
      if (form === 'plan') assert.equal(q('[data-fun-idea="i1"]').dataset.funState, 'planned');
    } else {
      assert(!q(submit).disabled, 'live button is usable after failure');
      assert.equal(q(status).textContent, message);
    }
    if (form !== 'plan') assert(!q(submit).disabled);
    assert.equal(q(text).value, 'Draft for later');
    assert.strictEqual(d.activeElement, q(text));
    assert.deepEqual([q(text).selectionStart, q(text).selectionEnd, q(text).selectionDirection], [2, 5, 'backward']);
    assert.equal(q('[data-fun-who="kids"]').getAttribute('aria-pressed'), 'true');
    assert.equal(q('[data-fun-when-date]').value, '2026-12-20');
    assert.equal(q('[data-fun-own-kind]').value, 'nearby');
    assert.equal(q('[data-fun-own-minutes]').value, '90');
    assert.equal(q(planDate).value, '2026-12-21');
    assert.equal(q(planTime).value, form === 'plan' ? '15:15' : '13:45');
    assert(q(person).checked);
    assert(q(action('i2', 'remove-confirm')), 'other open confirmation survives');
    if (form === 'ask') assert.equal(pendingBody.when, '2026-12-20');
    if (form === 'plan') assert.equal(pendingBody.start, '2026-12-21T13:45');
  } else if (scenario === 'fallback') {
    click('[data-fun-submit]');
    await tick();
    const card = q('[data-fun-section="ask"] [data-fun-idea="i1"]');
    assert(q(action('i1', 'plan')), 'fallback saved idea offers Plan it');
    assert(q(action('i1', 'done')), 'fallback saved idea offers Done');
    assert(card.textContent.includes(idea.fits));
    assert(card.textContent.includes('9:00 AM'));
    assert(card.textContent.includes('Pip Test'));
    click(action('i1', 'plan'));
    await tick();
    assert.equal(asks, 1);
    assert(q('[data-fun-plan]'));
    click('[data-fun-plan-cancel]');
    click(action('i1', 'done'));
    await tick();
    assert.equal(q('[data-fun-idea="i1"]').dataset.funState, 'done');
  } else if (summary) {
    if (outcome === 'done') {
      click(action('i1', 'done'));
    } else {
      click(action('i1', 'plan'));
      await tick();
      click('[data-fun-plan-confirm]');
    }
    await tick();
    const cards = [...host.querySelectorAll('[data-fun-idea]')];
    assert.deepEqual(cards.map(card => card.dataset.funIdea), ['i1', 'i2']);
    assert.equal(cards[0].dataset.funState, outcome);
    assert.equal(cards[0].querySelector('.ah-fun-state').textContent,
      {planned: 'Planned', asked: 'Waiting for a yes', done: 'Done'}[outcome]);
    assert(cards[0].contains(d.activeElement), 'focus moves to the updated idea');
    if (outcome === 'done') assert(q(action('i1', 'remove')), 'a done idea can be removed');
    if (outcome === 'planned') {
      click(action('i1', 'remove'));
      const confirm = q(action('i1', 'remove-confirm'));
      assert.strictEqual(d.activeElement, confirm);
      assert.equal(confirm.textContent, 'Remove idea');
      assert(host.textContent.includes('The calendar event stays. Remove this idea from the list?'));
      click(action('i2', 'done'));
      await tick();
      assert(q(action('i1', 'remove-confirm')), 'repaint keeps the remove step open');
      assert.equal(q(action('i1', 'remove-cancel')).textContent, 'Keep it');
      click(action('i1', 'remove-cancel'));
      assert.strictEqual(d.activeElement, q(action('i1', 'remove')));
      assert.deepEqual(removed, []);
      click(action('i1', 'remove'));
      click(action('i1', 'remove-confirm'));
      await tick();
      assert.deepEqual(removed, ['ingress/api/fun/i1']);
      assert.equal(q('[data-fun-idea="i1"]'), null);
    }
    if (outcome === 'asked') assert(q(action('i1', 'remove')), 'an asked idea can still be withdrawn');
  } else {
    click(action('i1', 'save'));
    await tick();
    assert.equal(host.querySelectorAll('[data-fun-idea="i1"]').length, 1, 'saving leaves a single slot');
    assert.equal(q('[data-fun-section="ask"] [data-fun-idea="i1"] .ah-fun-state').textContent, 'Saved');
    assert.equal(q(action('i1', 'another')), null);
    click(action('i1', 'plan'));
    await tick();
    assert.equal(host.querySelectorAll('[data-fun-plan]').length, 1);
    click(action('i2', 'plan'));
    await tick();
    click('[data-fun-idea="i2"] [data-fun-plan-confirm]');
    await tick();
    assert.equal(host.querySelectorAll('[data-fun-idea="i2"]').length, 1, 'planning leaves a single slot');
    assert(q('[data-fun-section="ask"] [data-fun-idea="i2"][data-fun-state="planned"]'));
    assert(q('[data-fun-section="saved"]').textContent.includes('shown above'));
    assert(q('[data-fun-section="planned"]').textContent.includes('shown above'));
    click('[data-fun-submit]');
    await tick();
    assert(q('[data-fun-section="saved"] [data-fun-idea="i1"] [data-fun-plan]'));
    assert(q('[data-fun-section="planned"] [data-fun-idea="i2"]'));
  }
  undo();
  w.close();
}

async function run() {
  assert(w.PwaCards.has('fun'), 'fun must be registered');
  assert(w.PwaCards.hasSummary('fun'), 'fun must have summary');

  // 1. Order, fields, empty omission, source link safety, XSS safety
  const ideas3 = [
    mkIdea({id: 'i1', kind: 'home', title: 'Build a fort', why: 'Easy start.', fits: "You're all free from 9:00 AM."}),
    mkIdea({
      id: 'i2', kind: 'nearby', title: 'Kite flying', minutes: 90, minutes_label: '1 h 30 min',
      place: {name: 'Windy Meadow', distance: '1.8 mi', short_address: '10 Field Rd, Sampleton', address: '10 Field Rd'},
      fits: 'Dry until 2:00 PM.', why: '', check: 'Check opening hours before you go.', source: null,
    }),
    mkIdea({
      id: 'i3', kind: 'bigger', title: 'Lantern walk <img src=x onerror=alert(1)>', minutes: 120, minutes_label: '2 h',
      place: {name: 'Harbor Trail', distance: '12.4 mi', short_address: '1 Pier Way', address: '1 Pier Way'},
      fits: '', why: 'Festive lights.', check: '',
      source: {title: 'Harbor Events', url: 'https://example.org/lights'},
    }),
    mkIdea({id: 'i4', kind: 'home', title: 'Fourth idea should not show in summary'}),
  ];
  let calls = [];
  w.fetch = async (url, init) => {
    calls.push({url, method: (init && init.method) || 'GET', body: init && init.body ? JSON.parse(init.body) : null});
    return {ok: true, status: 200, json: async () => ({ideas: ideas3, saved: [], planned: [], web: true})};
  };

  let undo = w.PwaCards.summary('fun', host, {batch: 'b1'});
  await tick();
  assert.equal(calls[0].url, 'ingress/api/fun?batch=b1');
  const cards = [...host.querySelectorAll('[data-fun-idea]')];
  assert.equal(cards.length, 3, 'summary caps at 3 ideas');
  assert.deepEqual(cards.map(c => c.dataset.funIdea), ['i1', 'i2', 'i3'], 'server order preserved');
  assert.deepEqual(cards.map(c => c.querySelector('.ah-fun-kind').textContent), ['At home', 'Nearby', 'Bigger']);
  assert(cards[1].querySelector('.ah-fun-meta').textContent.includes('1 h 30 min'));
  assert(cards[1].querySelector('.ah-fun-meta').textContent.includes('Windy Meadow'));
  assert(cards[1].querySelector('.ah-fun-meta').textContent.includes('1.8 mi'));
  assert.equal(cards[1].querySelector('.ah-fun-why'), null, 'empty why must be omitted');
  assert.equal(cards[1].querySelector('.ah-fun-check').textContent, 'Check opening hours before you go.');
  assert.equal(cards[0].querySelector('.ah-fun-check'), null, 'empty check must be omitted');
  const srcLink = cards[2].querySelector('.ah-fun-source');
  assert(srcLink && srcLink.href === 'https://example.org/lights');
  assert.equal(srcLink.target, '_blank');
  assert(srcLink.rel.includes('noopener'));
  assert.equal(srcLink.textContent, 'Harbor Events');
  assert.equal(host.querySelectorAll('img').length, 0, 'XSS img in title must stay text');
  assert(cards[2].querySelector('.ah-fun-title').textContent.includes('<img src=x onerror=alert(1)>'));
  // Accessible names include idea title and buttons have 44px floor
  for (const btn of cards[0].querySelectorAll('button')) {
    const acc = btn.getAttribute('aria-label') || btn.textContent;
    assert(acc.includes('Build a fort'), 'action accessible name must include title: ' + acc);
  }
  assert.deepEqual(
    [...cards[0].querySelectorAll('.ah-fun-actions button')].map(b => b.textContent.trim()),
    ['Plan it', 'Another', 'Not for us', 'Save']
  );

  // 2. Save -> the idea keeps its slot with the Saved badge and saved actions.
  calls = [];
  w.fetch = async (url, init) => {
    calls.push({url, method: init?.method || 'GET', body: init?.body ? JSON.parse(init.body) : null});
    return {ok: true, status: 200, json: async () => ({status: 'success', idea: {...ideas3[0], state: 'saved'}})};
  };
  cards[0].querySelector('[data-fun-action="save"]').click();
  await tick();
  assert.equal(calls[0].url, 'ingress/api/fun/i1/save');
  assert.equal(calls[0].method, 'POST');
  const savedCard = host.querySelector('[data-fun-idea="i1"]');
  assert.equal(savedCard.querySelector('.ah-fun-state').textContent, 'Saved');
  assert(savedCard.querySelector('[data-fun-action="done"]'));
  assert.equal(savedCard.querySelector('[data-fun-action="another"]'), null);

  // 3. Another in place, then with idea: null (shows note beside it, keeps idea)
  calls = [];
  const replacement = mkIdea({id: 'i9', kind: 'nearby', title: 'Botanical walk', place: {name: 'Cedar Garden', distance: '2.1 mi'}});
  w.fetch = async (url, init) => {
    calls.push({url, method: init?.method || 'GET'});
    if (url.endsWith('/i2/another')) return {ok: true, status: 200, json: async () => ({status: 'success', idea: replacement, note: ''})};
    if (url.endsWith('/i9/another')) return {ok: true, status: 200, json: async () => ({status: 'success', idea: null, note: 'No more ideas <img src=x onerror=alert(2)>'})};
    return {ok: true, status: 200, json: async () => ({})};
  };
  host.querySelector('[data-fun-idea="i2"] [data-fun-action="another"]').click();
  await tick();
  assert.equal(calls[0].url, 'ingress/api/fun/i2/another');
  assert.deepEqual([...host.querySelectorAll('[data-fun-idea]')].map(c => c.dataset.funIdea), ['i1', 'i9', 'i3'], 'Another replaces in same slot');
  assert(host.querySelector('[data-fun-idea="i9"]').contains(d.activeElement), 'focus moves to replaced idea');

  host.querySelector('[data-fun-idea="i9"] [data-fun-action="another"]').click();
  await tick();
  assert(host.querySelector('[data-fun-idea="i9"]'), 'idea stays when another returns null');
  assert(host.querySelector('[data-fun-idea="i9"]').textContent.includes('No more ideas <img src=x onerror=alert(2)>'));
  assert.equal(host.querySelectorAll('img').length, 0, 'XSS img in note stays text');

  // 4. Failed action leaves idea intact and other ideas usable
  w.fetch = async () => ({ok: false, status: 500, json: async () => ({detail: 'Server hiccup'})});
  host.querySelector('[data-fun-idea="i3"] [data-fun-action="decline"]').click();
  await tick();
  assert(host.querySelector('[data-fun-idea="i3"]').textContent.includes('Server hiccup'));
  assert(host.querySelector('[data-fun-idea="i3"] [data-fun-action="decline"]'), 'failed decline keeps idea');
  assert(!host.querySelector('[data-fun-idea="i9"] [data-fun-action="decline"]').disabled, 'other ideas stay usable');

  // 5. Decline folds away, and when none left offers Get ideas
  w.fetch = async (url) => ({ok: true, status: 200, json: async () => ({status: 'success', idea: mkIdea({id: 'x', state: 'declined'})})});
  for (const id of ['i1', 'i9', 'i3']) {
    host.querySelector(`[data-fun-idea="${id}"] [data-fun-action="decline"]`).click();
    await tick();
  }
  assert(host.textContent.includes("Not for us. You won't see it again for a while."));
  const getIdeasAfterDecline = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Get ideas');
  assert(getIdeasAfterDecline, 'declining all ideas must offer Get ideas');
  undo();

  // 6. Plan step: confirm sent once on double tap, 400 keeps fields, calendar refresh, child wording, already planned
  refreshCount = 0;
  let planConfirmCount = 0;
  let resolveConfirm = null;
  let confirmPayload = null;
  let planAttempt = 0;
  const planIdea = mkIdea({id: 'p1', title: 'Fly a kite', minutes: 60, minutes_label: '1 h'});
  w.fetch = async (url, init) => {
    const body = init?.body ? JSON.parse(init.body) : null;
    if (url.startsWith('ingress/api/fun?batch=')) {
      return {ok: true, status: 200, json: async () => ({ideas: [planIdea], saved: [], planned: [], web: true})};
    }
    if (url === 'ingress/api/fun/p1/plan' && !body.confirm) {
      return {
        ok: true, status: 200, json: async () => ({
          status: 'confirm', action: 'add',
          event: {
            title: 'Fly a kite', date: '2026-12-19', start: '13:00', end: '14:00',
            label: '1:00 PM to 2:00 PM',
            place: {name: 'Windy Meadow', short_address: '10 Field Rd', distance: '1.8 mi', address: '10 Field Rd'},
            people: [{id: 'avery', name: 'Avery Test'}, {id: 'pip', name: 'Pip Test'}],
          },
        }),
      };
    }
    if (url === 'ingress/api/fun/p1/plan' && body.confirm) {
      planAttempt++;
      if (planAttempt === 1) {
        return {ok: false, status: 400, json: async () => ({detail: 'Choose a future start time within the next 180 days.'})};
      }
      planConfirmCount++;
      confirmPayload = body;
      return new Promise(resolve => { resolveConfirm = resolve; });
    }
    return {ok: true, status: 200, json: async () => ({})};
  };

  undo = w.PwaCards.summary('fun', host, {batch: 'b1'});
  await tick();
  host.querySelector('[data-fun-idea="p1"] [data-fun-action="plan"]').click();
  await tick();
  let planPanel = host.querySelector('[data-fun-idea="p1"] [data-fun-plan]');
  assert(planPanel, 'inline plan step must open inside the idea');
  assert(planPanel.textContent.includes('Windy Meadow'));
  edit(planPanel.querySelector('[data-fun-plan-date]'), '2026-12-20');
  edit(planPanel.querySelector('[data-fun-plan-time]'), '14:30');
  edit(planPanel.querySelector('[data-fun-plan-minutes]'), '90', 'change');
  // Check that helper/guest are NOT in people choices, only parents/adults/children
  const personInputs = [...planPanel.querySelectorAll('[data-fun-plan-person]')];
  assert.deepEqual(personInputs.map(i => i.value), ['avery', 'jordan', 'pip']);
  const jordanBox = personInputs.find(i => i.value === 'jordan');
  jordanBox.click();
  let confirmBtn = planPanel.querySelector('[data-fun-plan-confirm]');
  assert.equal(confirmBtn.textContent.trim(), 'Add to calendar');

  // First confirm returns 400 -> must show detail and KEEP typed fields
  confirmBtn.click();
  await tick();
  planPanel = host.querySelector('[data-fun-idea="p1"] [data-fun-plan]');
  confirmBtn = planPanel.querySelector('[data-fun-plan-confirm]');
  assert(planPanel.textContent.includes('Choose a future start time within the next 180 days.'));
  assert.equal(planPanel.querySelector('[data-fun-plan-date]').value, '2026-12-20', '400 must preserve date');
  assert.equal(planPanel.querySelector('[data-fun-plan-time]').value, '14:30', '400 must preserve time');
  assert.equal(planPanel.querySelector('[data-fun-plan-minutes]').value, '90', '400 must preserve minutes');
  assert.equal(planPanel.querySelector('[data-fun-plan-person][value="jordan"]').checked, true, '400 must preserve people');
  assert.equal(confirmBtn.disabled, false);

  // Double tap confirm -> only ONE request sent
  confirmBtn.click();
  confirmBtn.click();
  assert.equal(host.querySelector('[data-fun-plan-confirm]').disabled, true);
  assert.equal(planConfirmCount, 1, 'double tap must never send twice');
  assert.deepEqual(confirmPayload, {
    start: '2026-12-20T14:30', minutes: 90, people: ['avery', 'jordan', 'pip'], confirm: true,
  });
  resolveConfirm({
    ok: true, status: 200, json: async () => ({
      status: 'success', schedule_dirty: true,
      idea: {...planIdea, state: 'planned', window: {date: '2026-12-20', start: '14:30', end: '16:00', label: '2:30 PM to 4:00 PM'}},
    }),
  });
  await tick();
  assert(host.querySelector('[data-fun-idea="p1"]').textContent.includes('Planned'));
  assert.equal(refreshCount, 1, 'adding to calendar must refresh day surfaces');
  undo();

  // Already planned: first call returns status:'success' -> no confirm step
  w.fetch = async (url, init) => {
    if (url.startsWith('ingress/api/fun?')) {
      return {ok: true, status: 200, json: async () => ({ideas: [planIdea], saved: [], planned: [], web: true})};
    }
    return {ok: true, status: 200, json: async () => ({status: 'success', idea: {...planIdea, state: 'planned'}})};
  };
  undo = w.PwaCards.summary('fun', host, {batch: 'b1'});
  await tick();
  host.querySelector('[data-fun-idea="p1"] [data-fun-action="plan"]').click();
  await tick();
  assert.equal(host.querySelector('[data-fun-plan]'), null, 'already planned skips confirm step');
  assert(host.querySelector('[data-fun-idea="p1"]').textContent.includes('Planned'));
  undo();

  // Child wording for plan step
  role = 'child'; w.selectedMemberId = 'pip';
  const childIdea = mkIdea({id: 'c1', title: 'Bake cookies', can_plan: 'ask', mine: true});
  w.fetch = async (url, init) => {
    const body = init?.body ? JSON.parse(init.body) : null;
    if (url.startsWith('ingress/api/fun?')) {
      return {ok: true, status: 200, json: async () => ({ideas: [childIdea], saved: [], planned: [], web: false})};
    }
    if (!body?.confirm) {
      return {
        ok: true, status: 200, json: async () => ({
          status: 'confirm', action: 'ask',
          event: {title: 'Bake cookies', date: '2026-12-19', start: '15:00', end: '16:00', label: '3:00 PM to 4:00 PM', place: null, people: [{id: 'pip', name: 'Pip Test'}]},
        }),
      };
    }
    return {ok: true, status: 200, json: async () => ({status: 'success', idea: {...childIdea, state: 'asked'}})};
  };
  undo = w.PwaCards.summary('fun', host, {batch: 'b1'});
  await tick();
  const askPlanBtn = host.querySelector('[data-fun-idea="c1"] [data-fun-action="plan"]');
  assert.equal(askPlanBtn.textContent.trim(), 'Ask to plan it');
  askPlanBtn.click();
  await tick();
  const childConfirm = host.querySelector('[data-fun-plan-confirm]');
  assert.equal(childConfirm.textContent.trim(), 'Ask a parent');
  childConfirm.click();
  await tick();
  assert(host.querySelector('[data-fun-idea="c1"]').textContent.includes('Waiting for a yes'));
  undo();

  // 7. No batch -> GET api/fun with no query; shows up to 3 saved; when none, empty state + Get ideas
  role = 'parent'; w.selectedMemberId = 'avery';
  calls = [];
  w.fetch = async (url) => {
    calls.push(url);
    return {ok: true, status: 200, json: async () => ({ideas: [], saved: [], planned: [], web: true})};
  };
  undo = w.PwaCards.summary('fun', host, {});
  await tick();
  assert.equal(calls[0], 'ingress/api/fun', 'no batch must send no query string');
  assert(host.textContent.includes('No saved ideas yet.'));
  assert([...host.querySelectorAll('button')].some(b => b.textContent.trim() === 'Get ideas'));
  undo();

  // 8. Missing idea param vs found idea param
  const savedOne = mkIdea({id: 's1', title: 'Board game night', state: 'saved', mine: true});
  let planOpenedFor = null;
  w.fetch = async (url) => {
    if (url === 'ingress/api/fun/s1/plan') {
      planOpenedFor = 's1';
      return {
        ok: true, status: 200, json: async () => ({
          status: 'confirm', action: 'add',
          event: {title: 'Board game night', date: '2026-12-19', start: '19:00', end: '20:00', label: '7:00 PM to 8:00 PM', place: null, people: [{id: 'avery', name: 'Avery Test'}]},
        }),
      };
    }
    return {ok: true, status: 200, json: async () => ({ideas: [], saved: [savedOne], planned: [], web: true})};
  };
  undo = w.PwaCards.summary('fun', host, {idea: 's1'});
  await tick();
  assert.equal(planOpenedFor, 's1', 'idea param must open plan step for found saved idea');
  assert(host.querySelector('[data-fun-idea="s1"] [data-fun-plan]'));
  undo();

  undo = w.PwaCards.summary('fun', host, {idea: 'gone-id'});
  await tick();
  assert(host.textContent.includes('That idea is gone.'), 'missing idea must say so');
  assert(host.textContent.includes('Board game night'), 'must still show the rest');
  undo();

  // 9. Failed first read -> "Couldn't load ideas" with Try again
  let attempt = 0;
  w.fetch = async () => {
    attempt++;
    if (attempt === 1) return {ok: false, status: 500, json: async () => ({})};
    return {ok: true, status: 200, json: async () => ({ideas: [], saved: [savedOne], planned: [], web: true})};
  };
  undo = w.PwaCards.summary('fun', host, {});
  await tick();
  assert(host.querySelector('[role="status"]').textContent.includes("Couldn't load ideas"));
  const retryBtn = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
  assert(retryBtn, 'failed read must show Try again');
  retryBtn.click();
  await tick();
  assert(host.textContent.includes('Board game night'));
  undo();

  // 10. Person switched mid-read never paints into new person's card
  let resolveSlow;
  w.fetch = () => new Promise(r => { resolveSlow = r; });
  undo = w.PwaCards.summary('fun', host, {batch: 'b1'});
  w.selectedMemberId = 'jordan';
  resolveSlow({ok: true, status: 200, json: async () => ({ideas: [mkIdea({title: 'Stale Avery idea'})], saved: [], planned: [], web: true})});
  await tick();
  assert(!host.textContent.includes('Stale Avery idea'), 'switched member must not receive stale paint');
  undo();
  w.selectedMemberId = 'avery';

  // 11. Full screen: Ask (minutes omitted for Any, 409, note), Saved (Done, Remove with in-place confirm),
  // Planned (12-hour time, state words, Done only when planned), Add your own, web=false notice (adult only)
  let suggestReq = null;
  let ownReq = null;
  let deleteCalled = 0;
  let doneCalled = [];
  let suggestCalls = 0;
  w.fetch = async (url, init) => {
    const method = init?.method || 'GET';
    const body = init?.body ? JSON.parse(init.body) : null;
    if (url === 'ingress/api/fun' && method === 'GET') {
      return {
        ok: true, status: 200, json: async () => ({
          ideas: [],
          saved: [
            mkIdea({id: 'sv1', title: 'Other saved', state: 'saved', mine: false}),
            mkIdea({id: 'sv2', title: 'My saved', state: 'saved', mine: true}),
          ],
          planned: [
            mkIdea({id: 'pl1', title: 'Park picnic', state: 'planned', window: {date: '2026-12-20', start: '13:30', end: '15:00', label: '1:30 PM to 3:00 PM'}}),
            mkIdea({id: 'pl2', title: 'Zoo trip', state: 'asked', window: {date: '2026-12-21', start: '09:00', end: '12:00', label: '9:00 AM to 12:00 PM'}}),
            mkIdea({id: 'pl3', title: 'Origami', state: 'done', window: {date: '2026-12-18', start: '16:00', end: '17:00', label: '4:00 PM to 5:00 PM'}}),
          ],
          web: false,
        }),
      };
    }
    if (url === 'ingress/api/fun/ideas') {
      suggestCalls++;
      suggestReq = body;
      if (suggestCalls === 1) return {ok: false, status: 409, json: async () => ({detail: 'An ideas search is already running for you.'})};
      return {ok: true, status: 200, json: async () => ({status: 'success', batch: 'b2', ideas: [mkIdea({id: 'n1', title: 'Stargazing'})], note: 'Using saved favorites.'})};
    }
    if (url === 'ingress/api/fun' && method === 'POST') {
      ownReq = body;
      return {ok: true, status: 200, json: async () => ({status: 'success', idea: mkIdea({id: 'own1', title: body.title, kind: body.kind, minutes: body.minutes, minutes_label: '1 h', state: 'saved'})})};
    }
    if (url.endsWith('/done')) {
      doneCalled.push(url);
      return {ok: true, status: 200, json: async () => ({status: 'success', idea: mkIdea({id: 'pl1', title: 'Park picnic', state: 'done'})})};
    }
    if (method === 'DELETE') {
      deleteCalled++;
      return {ok: true, status: 200, json: async () => ({status: 'success'})};
    }
    return {ok: true, status: 200, json: async () => ({})};
  };

  // Open via full screen sheet (the door), check adult skin & focus management
  const opener = d.getElementById('opener-btn');
  opener.focus();
  w.PwaFun.open({}, opener);
  await tick();
  const overlay = d.getElementById('pwa-fun-overlay');
  assert(overlay, 'sheet overlay must open');
  assert(overlay.querySelector('.pwa-sheet').hasAttribute('data-pwa-skin'), 'adult sheet gets data-pwa-skin');
  assert(overlay.contains(d.activeElement), 'focus moves inside sheet on open');
  assert(overlay.textContent.includes('Local events are off. Turn on web research in settings to include them.'), 'adult sees web=false note');

  // Planned section wording & 12-hour time
  const plannedSec = overlay.querySelector('[data-fun-section="planned"]');
  assert(plannedSec.textContent.includes('1:30 PM'), 'planned shows 12-hour time');
  assert(plannedSec.textContent.includes('Planned'));
  assert(plannedSec.textContent.includes('Waiting for a yes'));
  assert(plannedSec.textContent.includes('Done'));
  assert(plannedSec.querySelector('[data-fun-idea="pl1"] [data-fun-action="done"]'), 'planned has Done button');
  assert.equal(plannedSec.querySelector('[data-fun-idea="pl2"] [data-fun-action="done"]'), null, 'asked has no Done button');
  assert.equal(plannedSec.querySelector('[data-fun-idea="pl3"] [data-fun-action="done"]'), null, 'done has no Done button');

  // Ask form: Any minutes omits `minutes`; 409 shows already-running message; second call shows note & ideas
  let askForm = overlay.querySelector('[data-fun-ask]');
  askForm.querySelector('[data-fun-when="weekend"]').click();
  askForm.querySelector('[data-fun-who="kids"]').click();
  askForm.querySelector('[data-fun-setting="nearby"]').click();
  edit(askForm.querySelector('[data-fun-about]'), 'something crafty');
  askForm.querySelector('[data-fun-submit]').click();
  await tick();
  assert.equal('minutes' in suggestReq, false, 'minutes must be omitted for Any');
  assert.deepEqual(suggestReq, {when: 'weekend', who: 'kids', setting: 'nearby', about: 'something crafty'});
  askForm = overlay.querySelector('[data-fun-ask]');
  assert(askForm.querySelector('[role="status"]').textContent.includes('already running'));

  askForm.querySelector('[data-fun-minutes="60"]').click();
  askForm.querySelector('[data-fun-submit]').click();
  await tick();
  assert.equal(suggestReq.minutes, 60);
  assert(overlay.textContent.includes('Using saved favorites.'));
  assert(overlay.textContent.includes('Stargazing'));

  // Add your own
  const ownForm = overlay.querySelector('[data-fun-own]');
  edit(ownForm.querySelector('[data-fun-own-title]'), 'Backyard chalk art');
  ownForm.querySelector('[data-fun-own-submit]').click();
  await tick();
  assert.deepEqual(ownReq, {title: 'Backyard chalk art', kind: 'home', minutes: 60});
  assert(overlay.querySelector('[data-fun-section="saved"]').textContent.includes('Backyard chalk art'));

  // Remove asks once in place before DELETE
  const remBtn = overlay.querySelector('[data-fun-idea="sv2"] [data-fun-action="remove"]');
  remBtn.click();
  assert.equal(deleteCalled, 0, 'first Remove click must ask in place, not delete immediately');
  const confirmRem = overlay.querySelector('[data-fun-idea="sv2"] [data-fun-action="remove-confirm"]');
  assert(confirmRem, 'in-place confirm button must appear');
  confirmRem.click();
  await tick();
  assert.equal(deleteCalled, 1);
  assert.equal(overlay.querySelector('[data-fun-idea="sv2"]'), null);

  // Parent sees Remove even on someone else's saved idea
  assert(overlay.querySelector('[data-fun-idea="sv1"] [data-fun-action="remove"]'), 'parent can remove any saved idea');

  // Escape closes sheet and returns focus to opener
  w.dispatchEvent(new w.KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
  assert.equal(d.getElementById('pwa-fun-overlay'), null, 'Escape closes sheet');
  assert.strictEqual(d.activeElement, opener, 'focus returns to opener on close');

  // 12. Remove hidden for child when mine=false, web=false hidden for child, child sheet has NO data-pwa-skin
  role = 'child'; w.selectedMemberId = 'pip';
  d.documentElement.dataset.audience = 'child';
  d.documentElement.dataset.childStage = 'navigator';
  w.PwaFun.open({}, opener);
  await tick();
  const childOverlay = d.getElementById('pwa-fun-overlay');
  assert(!childOverlay.querySelector('.pwa-sheet').hasAttribute('data-pwa-skin'), 'child sheet uses child skin, not adult data-pwa-skin');
  assert(!childOverlay.textContent.includes('Local events are off'), 'web=false notice is for parents and adults only');
  assert.equal(childOverlay.querySelector('[data-fun-idea="sv1"] [data-fun-action="remove"]'), null, 'child cannot remove another person idea');
  assert(childOverlay.querySelector('[data-fun-idea="sv2"] [data-fun-action="remove"]'), 'child can remove own idea');
  // Backdrop click closes
  childOverlay.dispatchEvent(new w.MouseEvent('click', {bubbles: true}));
  assert.equal(d.getElementById('pwa-fun-overlay'), null, 'backdrop closes sheet');

  // 13. Door in pwaFeatures(): parent, adult, child YES; helper, guest NO
  for (const [r, mid, expect] of [['parent', 'avery', true], ['adult', 'jordan', true], ['child', 'pip', true], ['helper', 'robin', false], ['guest', 'guest1', false]]) {
    role = r; w.selectedMemberId = mid;
    const feats = w.pwaFeatures();
    const funFeat = feats.find(f => f.id === 'fun');
    assert.equal(!!funFeat, expect, `fun door for ${r}`);
    if (expect) {
      assert.equal(funFeat.title, 'Something fun');
      assert.equal(funFeat.description, 'Ideas for the time you have, and the ones you saved');
      assert(w.pwaIcon('fun').includes('<svg'), 'fun icon exists');
    }
  }

  // 14. can_plan === '' hides Plan it, javascript: source URL omitted, openCardInApp('fun') opens sheet
  role = 'child'; w.selectedMemberId = 'pip';
  w.fetch = async () => ({
    ok: true, status: 200, json: async () => ({
      ideas: [mkIdea({id: 'noplan', title: 'Read aloud', can_plan: '', source: {title: 'Bad', url: 'javascript:alert(1)'}})],
      saved: [], planned: [], web: true,
    }),
  });
  undo = w.PwaCards.summary('fun', host, {batch: 'b1'});
  await tick();
  assert.equal(host.querySelector('[data-fun-action="plan"]'), null, 'empty can_plan must hide Plan it');
  assert.equal(host.querySelector('.ah-fun-source'), null, 'unsafe javascript: URL must be omitted');
  undo();

  role = 'parent'; w.selectedMemberId = 'avery';
  w.eval(fs.readFileSync(`${staticDir}/pwa_home.js`, 'utf8'));
  w.PwaHome.openCardInApp('fun', {batch: 'b1'});
  await tick();
  assert(d.getElementById('pwa-fun-overlay'), 'openCardInApp(fun) must open the sheet');
  w.PwaFun.close();

  console.log('fun card, screen, plan step, security and door passed');
  w.close();
}

async function switchWithSheetOpen() {
  let posts = 0;
  w.fetch = async (url, init) => {
    if (init?.method && init.method !== 'GET') posts++;
    return response({ideas: [], saved: [mkIdea({state: 'saved'})], planned: []});
  };
  w.PwaFun.open();
  await tick();
  const overlay = d.getElementById('pwa-fun-overlay');
  const done = overlay.querySelector('[data-fun-action="done"]');
  w.selectedMemberId = 'jordan';
  done.click();
  await tick();
  assert.equal(posts, 0, 'stale sheet must not send a mutation');
  w.eval(`var routeContext = null, pagedSchedule, messagesStream;
          function stopDriveLive() {} function forgetDriveSheet() {}
          function mirrorTokenToServiceWorker() {} function applyRoleTabs() {}
          function showDriverSelection() {}`);
  const template = fs.readFileSync(`${staticDir}/../templates/app.html`, 'utf8');
  w.eval(`membersData.find(m => m.id === 'avery').driver_id = 'd0';`);
  w.eval(template.match(/function syncMemberIdentity\(driverId\) \{[\s\S]*?\n        \}/)[0] + '; syncMemberIdentity("d0");');
  assert.equal(d.getElementById('pwa-fun-overlay'), null, 'member change closes the open sheet');
  w.PwaFun.open();
  await tick();
  w.eval(template.match(/function clearDriver\(\) \{[\s\S]*?\n        \}/)[0] + '; clearDriver();');
  assert.equal(d.getElementById('pwa-fun-overlay'), null, 'signout closes the open sheet');
  w.close();
}

async function offeredNotMine() {
  role = 'parent';
  w.selectedMemberId = 'avery';
  const argyleIdea = mkIdea({
    id: 'offer-1', batch: 'offer-batch', title: 'Lantern walk',
    mine: false, state: 'offered', can_plan: 'add',
  });
  let planCalls = 0;
  let declineCalls = 0;
  w.fetch = async (url, init) => {
    if (url === 'ingress/api/fun?batch=offer-batch') {
      return response({ideas: [argyleIdea], saved: [], planned: [], web: true});
    }
    if (url === 'ingress/api/fun/offer-1/plan') {
      planCalls++;
      return response({
        status: 'confirm', action: 'add',
        event: {title: 'Lantern walk', date: '2026-12-19', start: '17:00', end: '18:00',
          label: '5:00 PM to 6:00 PM', place: null, people: argyleIdea.people},
      });
    }
    if (url === 'ingress/api/fun/offer-1/decline') {
      declineCalls++;
      return response({status: 'success', idea: {...argyleIdea, state: 'declined'}});
    }
    if (url === 'ingress/api/fun/offer-1/save') {
      return response({status: 'success', idea: {...argyleIdea, state: 'saved'}});
    }
    throw new Error('Unexpected fetch: ' + url);
  };

  let undo = w.PwaCards.summary('fun', host, {batch: 'offer-batch', idea: 'offer-1'});
  await tick();
  assert.equal(host.querySelector('.ah-summary-head').textContent.trim(), 'Something fun');
  assert.equal(planCalls, 0, 'offered idea not mine must NOT auto-open plan step');
  assert.equal(host.querySelector('[data-fun-plan]'), null, 'plan panel must stay closed on load');
  assert.deepEqual(
    [...host.querySelectorAll('[data-fun-idea="offer-1"] .ah-fun-actions button')].map(b => b.textContent.trim()),
    ['Plan it', 'Not for us', 'Save'],
    'offered idea not mine must show Plan it, Not for us, Save and NO Another'
  );
  // Manual Plan it still works
  host.querySelector('[data-fun-idea="offer-1"] [data-fun-action="plan"]').click();
  await tick();
  assert.equal(planCalls, 1);
  assert(host.querySelector('[data-fun-plan]'));
  host.querySelector('[data-fun-plan-cancel]').click();
  // Save works in place
  host.querySelector('[data-fun-idea="offer-1"] [data-fun-action="save"]').click();
  await tick();
  assert.equal(host.querySelector('[data-fun-idea="offer-1"] .ah-fun-state').textContent.trim(), 'Saved');
  // Not for us works in place
  host.querySelector('[data-fun-idea="offer-1"] [data-fun-action="decline"]').click();
  await tick();
  assert.equal(declineCalls, 1);
  assert(host.textContent.includes("Not for us. You won't see it again for a while."));
  undo();

  // Ended offer: "That idea is gone." and nothing throws
  w.fetch = async () => response({ideas: [], saved: [], planned: [], web: true});
  undo = w.PwaCards.summary('fun', host, {batch: 'offer-batch', idea: 'offer-1'});
  await tick();
  assert(host.textContent.includes('That idea is gone.'));
  undo();

  // Mine offered idea still auto-opens plan step
  const mineIdea = mkIdea({id: 'mine-1', batch: 'mine-batch', mine: true, state: 'offered', can_plan: 'add'});
  planCalls = 0;
  w.fetch = async (url) => {
    if (url.startsWith('ingress/api/fun?')) return response({ideas: [mineIdea], saved: [], planned: [], web: true});
    if (url === 'ingress/api/fun/mine-1/plan') {
      planCalls++;
      return response({
        status: 'confirm', action: 'add',
        event: {title: mineIdea.title, date: '2026-12-19', start: '10:00', end: '10:45',
          label: '10:00 AM to 10:45 AM', place: null, people: mineIdea.people},
      });
    }
    throw new Error('Unexpected fetch: ' + url);
  };
  undo = w.PwaCards.summary('fun', host, {batch: 'mine-batch', idea: 'mine-1'});
  await tick();
  assert.equal(planCalls, 1, 'mine offered idea keeps auto-plan behavior');
  assert(host.querySelector('[data-fun-plan]'));
  undo();
  w.close();
}

async function noteKinds() {
  role = 'parent';
  w.selectedMemberId = 'avery';
  assert.equal(typeof w.PwaFun.note, 'function', 'PwaFun.note must exist');

  // 1. Memory: image hidden until load, disappears on error, Open the chat calls openChannel, line not printed, XSS safe
  const opened = [];
  w.openChannel = (cid, obj, mid) => opened.push({cid, obj, mid});
  w.chfAuthUrl = url => url + '?member_token=demo';
  const mem = {
    id: 'mem-1', kind: 'memory', lead: true,
    line: '2 years ago this week: Autumn recital.',
    title: 'Autumn recital <img src=x onerror=alert(1)>',
    text: 'Clear afternoon at Pretend Meadow.',
    card: null,
    image: 'api/moments/m1/media',
    open: {channel_id: 'ch-event-1', message_id: 'm1'},
    choices: [],
  };
  let undo = w.PwaFun.note(host, mem);
  assert.equal(typeof undo, 'function');
  const noteRoot = host.firstElementChild;
  assert.equal(noteRoot.dataset.noShowAll, '1', 'note must carry data-no-show-all');
  assert(!host.textContent.includes(mem.line), 'line must not be printed inside note');
  const media = host.querySelector('.ah-fun-memory-media');
  const img = host.querySelector('.ah-fun-memory-photo');
  assert(media && media.hidden === true, 'picture area must take no space before load');
  assert.equal(img.getAttribute('src'), 'ingress/api/moments/m1/media?member_token=demo');
  assert.equal(img.alt, mem.title);
  assert.equal(host.querySelectorAll('img').length, 1, 'XSS img in title must stay text');
  img.dispatchEvent(new w.Event('load'));
  assert.equal(media.hidden, false, 'picture area appears after load');
  const openBtn = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Open the chat');
  assert(openBtn, 'Memory must have Open the chat button');
  openBtn.click();
  assert.deepEqual(opened, [{cid: 'ch-event-1', obj: null, mid: 'm1'}]);
  undo();
  assert.equal(host.children.length, 0, 'cleanup removes note');

  for (const image of ['http://example.org/photo', 'https://example.org/photo', 'data:image/png;base64,AAAA']) {
    undo = w.PwaFun.note(host, {...mem, image});
    assert.equal(host.querySelector('img').getAttribute('src'), image);
    undo();
  }

  // Memory image fails -> media disappears (no blank box), title and button remain
  undo = w.PwaFun.note(host, mem);
  const badImg = host.querySelector('.ah-fun-memory-photo');
  badImg.dispatchEvent(new w.Event('error'));
  assert.equal(host.querySelector('.ah-fun-memory-media'), null, 'failed picture area must disappear');
  assert.equal(host.querySelector('img'), null, 'failed img removed');
  assert(host.textContent.includes('Autumn recital'));
  assert([...host.querySelectorAll('button')].some(b => b.textContent.trim() === 'Open the chat'));
  undo();

  // 2. Celebration: title & text, no line, no confetti/badges/counts
  const celeb = {
    id: 'cel-1', kind: 'celebration', lead: true,
    line: 'Pip reached a milestone: Finished the glider.',
    title: 'Finished the glider',
    text: 'Pip reached a milestone.',
    card: null, image: null, open: null, choices: [],
  };
  undo = w.PwaFun.note(host, celeb);
  assert.equal(host.firstElementChild.dataset.noShowAll, '1');
  assert(!host.textContent.includes(celeb.line), 'celebration must not repeat line');
  assert(host.textContent.includes('Finished the glider'));
  assert(host.textContent.includes('Pip reached a milestone.'));
  assert.equal(host.querySelectorAll('button').length, 0);
  undo();

  // 3. Follow-up: choices as buttons, strips after: prefix, disables while running, exact status lines, failure restores buttons
  const choices = [
    {id: 'loved', label: 'Loved it'},
    {id: 'fine', label: 'Fine'},
    {id: 'not_again', label: 'Not again'},
  ];
  const expectedReplies = {
    loved: "Glad you liked it. I'll remember.",
    fine: 'Thanks.',
    not_again: "Got it. I won't bring that one up for a while.",
  };
  for (const [ans, expectedText] of Object.entries(expectedReplies)) {
    const reqs = [];
    let finish;
    w.fetch = async (url, init) => {
      reqs.push({url, method: init?.method, body: JSON.parse(init?.body || '{}')});
      return new Promise(r => { finish = r; });
    };
    const fu = {
      id: 'after:idea-42', kind: 'followup', lead: true,
      line: 'How was Paper boat race?', title: '', text: '',
      card: null, image: null, open: null, choices,
    };
    undo = w.PwaFun.note(host, fu);
    assert(!host.textContent.includes(fu.line), 'followup must not repeat line');
    const btns = [...host.querySelectorAll('button')];
    assert.deepEqual(btns.map(b => b.textContent.trim()), ['Loved it', 'Fine', 'Not again']);
    btns.find(b => b.dataset.funChoice === ans).click();
    assert([...host.querySelectorAll('button')].every(b => b.disabled), 'buttons disabled while running');
    assert.deepEqual(reqs, [{url: 'ingress/api/fun/idea-42/after', method: 'POST', body: {answer: ans}}]);
    finish(response({status: 'success'}));
    await tick();
    const status = host.querySelector('[role="status"]');
    assert(status && status.textContent.trim() === expectedText, `reply for ${ans}: got ${status?.textContent}`);
    assert.equal(host.querySelectorAll('button').length, 0, 'buttons replaced in place after answer');
    undo();
  }

  // Follow-up failure: shows error and buttons come back enabled
  w.fetch = async () => response({detail: 'Could not save right now.'}, 500);
  undo = w.PwaFun.note(host, {
    id: 'after:idea-99', kind: 'followup', lead: true,
    line: 'How was Kite flying?', title: '', text: '',
    card: null, image: null, open: null, choices,
  });
  host.querySelector('[data-fun-choice="loved"]').click();
  await tick();
  assert(host.querySelector('[role="alert"]').textContent.includes('Could not save right now.'));
  const backBtns = [...host.querySelectorAll('button')];
  assert.equal(backBtns.length, 3, 'buttons must come back on failure');
  assert(backBtns.every(b => !b.disabled), 'buttons must be enabled again after failure');
  undo();

  // 4. Idea kind fallback (no card) renders title/text cleanly without throwing
  undo = w.PwaFun.note(host, {
    id: 'idea-note-1', kind: 'idea', lead: false,
    line: 'Saturday looks open.', title: 'Paper crafts', text: 'Quiet indoor afternoon.',
    card: null, image: null, open: null, choices: [],
  });
  assert(host.textContent.includes('Paper crafts'));
  assert(host.textContent.includes('Quiet indoor afternoon.'));
  undo();
  w.close();
}

async function funSettings() {
  // 1. Summary card NEVER reads GET api/settings even for a parent
  role = 'parent';
  w.selectedMemberId = 'avery';
  const cardUrls = [];
  w.fetch = async (url) => {
    cardUrls.push(url);
    return response({ideas: [], saved: [mkIdea({state: 'saved'})], planned: [], web: true});
  };
  let undo = w.PwaCards.summary('fun', host, {});
  await tick();
  assert(!cardUrls.some(u => u.includes('api/settings')), 'card must never fetch api/settings');
  assert.equal(host.querySelector('[data-fun-section="settings"]'), null);
  undo();

  // 2. Adult and child full screen NEVER read api/settings and show no settings section
  for (const [r, mid] of [['adult', 'jordan'], ['child', 'pip']]) {
    role = r; w.selectedMemberId = mid;
    const urls = [];
    w.fetch = async (url) => {
      urls.push(url);
      return response({ideas: [], saved: [], planned: [], web: true});
    };
    undo = w.PwaFun.mount(host, {});
    await tick();
    assert(!urls.some(u => u.includes('api/settings')), `${r} must never fetch api/settings`);
    assert.equal(host.querySelector('[data-fun-section="settings"]'), null, `${r} must not see settings`);
    undo();
  }

  // 3. Parent full screen reads api/settings, renders controls, sends ONLY changed key, failure restores old value, repaint keeps focus & draft
  role = 'parent'; w.selectedMemberId = 'avery';
  const posts = [];
  let failNextPost = false;
  w.fetch = async (url, init) => {
    const method = init?.method || 'GET';
    if (url === 'ingress/api/fun' && method === 'GET') {
      return response({ideas: [], saved: [mkIdea({id: 'sv-keep', state: 'saved'})], planned: [], web: true});
    }
    if (url === 'ingress/api/settings' && method === 'GET') {
      return response({fun_offers_enabled: true, fun_offers_per_week: 3, fun_memories_enabled: false, unrelated: 'keep'});
    }
    if (url === 'ingress/api/settings' && method === 'POST') {
      const body = JSON.parse(init.body);
      posts.push(body);
      if (failNextPost) {
        failNextPost = false;
        return response({detail: 'Settings write failed'}, 500);
      }
      return response({status: 'success'});
    }
    throw new Error('Unexpected fetch: ' + method + ' ' + url);
  };
  undo = w.PwaFun.mount(host, {});
  await tick();
  const sec = host.querySelector('[data-fun-section="settings"]');
  assert(sec, 'parent full screen must show settings section');
  assert(sec.textContent.includes("Argyle's ideas"));
  assert(sec.textContent.includes('Bring up ideas'));
  assert(sec.textContent.includes('How many a week'));
  assert(sec.textContent.includes('Photo memories'));
  assert(sec.textContent.includes('At most this many a week. Nothing on packed or hard days.'));

  const offersToggle = () => host.querySelector('[data-fun-setting-key="fun_offers_enabled"]');
  const perWeekInput = () => host.querySelector('[data-fun-setting-key="fun_offers_per_week"]');
  const memoriesToggle = () => host.querySelector('[data-fun-setting-key="fun_memories_enabled"]');
  const statusEl = () => host.querySelector('[data-fun-settings-status]');
  assert.equal(offersToggle().checked, true);
  assert.equal(perWeekInput().value, '3');
  assert.equal(memoriesToggle().checked, false);

  // Toggle Bring up ideas -> sends ONLY fun_offers_enabled
  offersToggle().checked = false;
  offersToggle().dispatchEvent(new w.Event('change', {bubbles: true}));
  await tick();
  assert.deepEqual(posts[0], {fun_offers_enabled: false}, 'must send only the changed key');
  assert.equal(offersToggle().checked, false);
  assert(statusEl().textContent.toLowerCase().includes('saved'));

  // Failure on Photo memories -> puts old value (false) back
  failNextPost = true;
  memoriesToggle().checked = true;
  memoriesToggle().dispatchEvent(new w.Event('change', {bubbles: true}));
  await tick();
  assert.deepEqual(posts[1], {fun_memories_enabled: true});
  assert.equal(memoriesToggle().checked, false, 'failed save must put old switch value back');
  assert(statusEl().textContent.includes('Settings write failed'));

  // Change How many a week -> sends ONLY fun_offers_per_week; failure puts old value (3) back
  failNextPost = true;
  edit(perWeekInput(), '5', 'input');
  perWeekInput().dispatchEvent(new w.Event('change', {bubbles: true}));
  await tick();
  assert.deepEqual(posts[2], {fun_offers_per_week: 5});
  assert.equal(perWeekInput().value, '3', 'failed number save must put old value back');

  // Repaint keeps settings controls, focus, and typed draft
  let resolveDone;
  const baseFetch = w.fetch;
  w.fetch = async (url, init) => {
    if (url.endsWith('/done')) return new Promise(r => { resolveDone = r; });
    return baseFetch(url, init);
  };
  host.querySelector('[data-fun-idea="sv-keep"] [data-fun-action="done"]').click();
  const num = perWeekInput();
  num.focus();
  edit(num, '6', 'input');
  resolveDone(response({status: 'success', idea: mkIdea({id: 'sv-keep', state: 'done'})}));
  await tick();
  assert.equal(perWeekInput().value, '6', 'repaint must keep typed draft');
  assert.strictEqual(d.activeElement, perWeekInput(), 'repaint must keep focus on settings control');
  undo();

  // 4. Read failure -> "Couldn't load these settings" + Try again; rest of screen still works
  let settingsTries = 0;
  w.fetch = async (url, init) => {
    if (url === 'ingress/api/fun') {
      return response({ideas: [], saved: [mkIdea({id: 'sv-ok', title: 'Stargaze', state: 'saved'})], planned: [], web: true});
    }
    if (url === 'ingress/api/settings') {
      settingsTries++;
      if (settingsTries === 1) return response({detail: 'down'}, 500);
      return response({fun_offers_enabled: true, fun_offers_per_week: 4, fun_memories_enabled: true});
    }
    throw new Error('Unexpected fetch: ' + url);
  };
  undo = w.PwaFun.mount(host, {});
  await tick();
  assert(host.textContent.includes('Stargaze'), 'rest of screen works when settings read fails');
  assert(host.querySelector('[data-fun-section="settings"]').textContent.includes("Couldn't load these settings"));
  const retry = host.querySelector('[data-fun-settings-retry]');
  assert(retry && retry.textContent.trim() === 'Try again');
  retry.click();
  await tick();
  assert.equal(host.querySelector('[data-fun-setting-key="fun_offers_per_week"]').value, '4');
  undo();
  w.close();
}

(process.argv[3] === 'switch' ? switchWithSheetOpen()
  : process.argv[3] === 'offered-not-mine' ? offeredNotMine()
  : process.argv[3] === 'note-kinds' ? noteKinds()
  : process.argv[3] === 'fun-settings' ? funSettings()
  : process.argv[3] ? regression(process.argv[3])
  : run())
  .catch(e => { console.error(e); w.close(); process.exitCode = 1; });
"""


class FunCardTests(unittest.TestCase):
    def run_harness(self, *args):
        with tempfile.TemporaryDirectory(prefix='chauffeur_fun_') as scratch:
            script = Path(scratch, 'fun.js')
            script.write_text(HARNESS, encoding='utf-8')
            result = subprocess.run(
                ['node', str(script), str(ROOT / 'static'), *args],
                cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=40,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_pwa_fun_card_and_screen(self):
        self.assertIn('fun card, screen, plan step, security and door passed', self.run_harness())

    def test_repaints_keep_live_forms_and_drafts(self):
        for form in ('ask', 'own', 'plan'):
            for outcome in ('failure', 'success', 'conflict') if form == 'ask' else ('failure', 'success'):
                with self.subTest(form=form, outcome=outcome):
                    self.run_harness(f'{form}/{outcome}')

    def test_saved_fallback_actions(self):
        self.run_harness('fallback')

    def test_saved_summary_keeps_updated_ideas_in_place(self):
        for outcome in ('planned', 'asked', 'done'):
            with self.subTest(outcome=outcome):
                self.run_harness(f'summary/{outcome}')

    def test_full_screen_renders_each_idea_once(self):
        self.run_harness('duplicates')

    def test_new_ask_keeps_open_plan_from_previous_batch(self):
        self.run_harness('old-plan-new-ask')

    def test_open_sheet_cannot_mutate_after_person_switch_and_closes_on_signout(self):
        self.run_harness('switch')

    def test_offered_idea_not_mine_buttons_and_no_auto_plan(self):
        self.run_harness('offered-not-mine')

    def test_note_surface_kinds_memory_celebration_followup(self):
        self.run_harness('note-kinds')

    def test_parent_settings_on_full_screen(self):
        self.run_harness('fun-settings')


if __name__ == '__main__':
    unittest.main()
