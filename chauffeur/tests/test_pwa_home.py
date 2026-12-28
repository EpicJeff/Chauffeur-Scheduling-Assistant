"""Argyle home screen (static/pwa_home.js), checked by RUNNING it under jsdom.

Fresh window per case, runScripts 'outside-only', url http://localhost/app.
Page globals match app.html: `apiBase` (const), `selectedMemberId`, `currentView`,
`membersData` (let) are script-level lexical globals, not window properties, so a
module that reads `window.apiBase` fails here as it would on the phone.

Pinned (docs/design/argyle-home.md, argyle-home-focus.md, argyle-home-plan.md):
  * builds ONE `#pwa-home` lazily on open; no tab bar while shown; posts
    `api/usage` `{type:'app_tab', category:'argyle_home'}` via apiBase (never
    root-relative);
  * calm resting screen hides date, beat label, why row, dots, carousel peek,
    you bubble, About bar, chips, recent/kept strips and recent view;
  * shortcuts tray (`.ah-chips` + single tile strip of kept/dismissed/recent)
    shows on input focus or while listening, hides on blur and when talk ends;
    tapping a tile while listening cancels talk then opens the card;
  * suggestion chips are My day, Who's driving, Dinner, Chores, Lists;
    catalog chips route through `pwaCardMatch` (instant card, no DM POST);
    "Dinner" sends "What's for dinner?" to the Argyle DM; unmatched typed text
    posts to the Argyle DM and stays as faint text in the field until typing;
  * About context lives in the ask field (`Ask about <title>…` + in-field ×);
  * reply with `app_card` mounts through `PwaCards.mount(card, host, params)`
    and restores the previous mount on swap/dismiss/close; clipped summary cards
    open a bottom sheet with the same mounted node (×, swipe down, Back return
    it); short cards open nothing; pending offers tuck the card behind a quiet
    `see <title> ›` link that opens the sheet;
  * greeting uses `pwaGreetingCandidates` with horizontal swipe to the runner-up;
    dismiss (swipe down or sideways) advances to the next candidate or bare orb
    + line (never the recent view) with the dismissed card first in the tray;
  * App icon button and upward swipe open the full app (tab bar back, `setView`),
    and Back (`history.back()`) from the full app's top level returns to Argyle
    home;
  * offline / Argyle unreachable shows "I can't reach Argyle right now. The
    chips still work." while chips and instant cards keep working;
  * orb tap focuses the input (typed asks stay silent); orb hold starts voice
    through `ChauffeurPhoneVoice.start({host})` and release calls `done()`;
  * switch off (`argyle_home: false`) or child role leaves today's app
    unchanged (never opens `#pwa-home`).

Run from chauffeur/ with HA_BASE_URL unset:  python tests/test_pwa_home.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pwa_pure import STATIC, check  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULE = os.path.join(STATIC, 'pwa_home.js')
CARDS_MOD = os.path.join(STATIC, 'pwa_cards.js')
BUILT_MOD = os.path.join(STATIC, 'pwa_built_card.js')
SHELL_MOD = os.path.join(STATIC, 'pwa_shell.js')
NAV_MOD = os.path.join(STATIC, 'pwa_nav.js')
HOUSE_MOD = os.path.join(STATIC, 'pwa_household.js')
APP_HTML = os.path.join(ROOT, 'templates', 'app.html')
SCRATCH = tempfile.mkdtemp(prefix='chauffeur_pwa_home_run_')


def extract_app_messages_helpers():
    src = open(APP_HTML, 'r', encoding='utf-8').read()
    m_esc = re.search(r'function mfEscape\(s\)\s*\{.*?\n        \}', src, re.S)
    m_rt = re.search(
        r'async function refreshThread\(\)\s*\{.*?\n        function renderReactions\(m\)\s*\{.*?\n        \}',
        src, re.S,
    )
    m_rc = re.search(
        r'function renderCard\(card(?:,\s*msgKey)?\)\s*\{.*?(?=\n        // An ask addressed to the signed-in member:)',
        src, re.S,
    )
    assert m_esc and m_rt and m_rc, 'Could not locate Messages helpers in app.html'
    return '\n'.join([m_esc.group(0), m_rt.group(0), m_rc.group(0)])

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM, VirtualConsole } = require('jsdom');
const [,, homePath, cardsPath, builtPath, shellPath, navPath, housePath, helpersPath, casesPath] = process.argv;
const cases = JSON.parse(fs.readFileSync(casesPath, 'utf8'));
const homeSrc = fs.existsSync(homePath) ? fs.readFileSync(homePath, 'utf8') : null;
const cardsSrc = fs.readFileSync(cardsPath, 'utf8');
const builtSrc = fs.readFileSync(builtPath, 'utf8');
const shellSrc = fs.readFileSync(shellPath, 'utf8');
const navSrc = fs.readFileSync(navPath, 'utf8');
const houseSrc = fs.readFileSync(housePath, 'utf8');
const helpersSrc = fs.readFileSync(helpersPath, 'utf8');

const HTML = '<!doctype html><html data-audience="adult" data-theme="light"><body>'
  + '<header><span id="pwa-header-date"></span><button id="pwa-identity"></button></header>'
  + '<div id="pwa-covered">'
  + '<div id="myday-container"><div id="myday-content"><div class="pwa-brief-day"></div></div></div>'
  + '<div id="chores-container"><div id="house-cards"></div><div id="house-anchors"></div><div id="chores-content"></div></div>'
  + '<div id="thread-messages"></div>'
  + '<section id="pwa-more-container" hidden><h2 id="pwa-more-title">More</h2>'
  + '<input id="pwa-feature-search"><div id="pwa-feature-list"></div><p id="pwa-search-empty" hidden></p></section>'
  + '</div>'
  + '<div id="pwa-stack" hidden></div>'
  + '<dialog id="pwa-profile"><h2 id="pwa-profile-title"></h2><div id="pwa-profile-actions"></div></dialog>'
  + '<nav id="pwa-tab-bar">'
  + '<button id="tab-myday"><span>My Day</span></button>'
  + '<button id="tab-drives"><span>Today</span></button>'
  + '<button id="tab-family"><span>Plan</span></button>'
  + '<button id="tab-chores"><span>Household</span></button>'
  + '<button id="tab-messages"><span>Messages</span></button>'
  + '<button id="tab-more"><span>More</span></button>'
  + '<button id="tab-argyle" class="argyle-orb"></button>'
  + '</nav>'
  + '<button id="btn-push" class="hidden"></button>'
  + '</body></html>';

let current = null;
const windows = [];
process.on('unhandledRejection', e => {
  if (current) current.errors.push('unhandledRejection: ' + String(e && e.stack || e));
});

function makeFetch(ctx) {
  return async function fetch(url, opts) {
    opts = opts || {};
    const method = String(opts.method || 'GET').toUpperCase();
    let body = null;
    if (opts.body != null) { try { body = JSON.parse(opts.body); } catch (e) { body = String(opts.body); } }
    const call = { url: String(url), method, body };
    ctx.calls.push(call);
    if (ctx.offline && /channels/.test(call.url)) {
      throw new TypeError('Failed to fetch');
    }
    const res = (status, data) => ({
      ok: status >= 200 && status < 300, status, statusText: String(status),
      headers: { get: () => 'application/json' },
      json: async () => JSON.parse(JSON.stringify(data)),
      text: async () => JSON.stringify(data),
    });
    if (method === 'POST' && call.url === 'ingress/api/usage') {
      return res(204, {});
    }
    if (method === 'POST' && call.url === 'ingress/api/me/argyle_home') {
      return res(200, { argyle_home: !!(body && body.on) });
    }
    if (method === 'POST' && call.url === 'ingress/api/channels/dm') {
      if (ctx.deferDm) {
        await new Promise(resolve => { ctx.dmWaiters.push(resolve); });
      }
      if (ctx.dmStatus === 500) return res(500, { detail: 'server down' });
      if (ctx.dmStatus === 403) return res(403, { detail: 'Argyle is unavailable.' });
      return res(200, { id: 'dm_argyle', kind: 'dm', member_ids: ['parent', 'argyle'] });
    }
    if (method === 'POST' && call.url === 'ingress/api/channels/dm_argyle/messages') {
      ctx.msgSeq += 1;
      const seq = ctx.msgSeq;
      if (ctx.deferPost) {
        await new Promise(resolve => { ctx.postWaiters.push({ seq, body: body && body.body, resolve }); });
      }
      if (ctx.postStatus === 503) return res(503, { detail: 'down' });
      return res(200, { id: 'u' + seq, sender_member_id: body && body.sender_member_id, body: body && body.body });
    }
    if (method === 'GET' && /^ingress\/api\/channels\/dm_argyle\/messages\?limit=\d+$/.test(call.url)) {
      const limit = Number(new URL(call.url, 'http://localhost/').searchParams.get('limit'));
      return res(200, limit ? ctx.messages.slice(-limit) : ctx.messages);
    }
    if (method === 'GET' && call.url === 'ingress/api/me/kept_cards') {
      return res(200, { cards: ctx.keptCards || [] });
    }
    if (method === 'POST' && call.url === 'ingress/api/me/argyle_home/open') {
      if (ctx.deferHome) await new Promise(resolve => ctx.homeWaiters.push(resolve));
      if (ctx.homeStatus && ctx.homeStatus >= 400) return res(ctx.homeStatus, { detail: 'home failed' });
      const ready = ctx.readyBoards || []; ctx.readyBoards = [];
      return res(200, {
        cards: ctx.keptCards || [],
        ready_boards: ready,
        suggestion: ctx.suggestion === undefined ? null : ctx.suggestion,
      });
    }
    if (method === 'POST' && /^ingress\/api\/fun\/offers\/[^/]+\/dismiss$/.test(call.url)) {
      if (ctx.dismissError) throw new TypeError('Failed to fetch');
      return res(ctx.dismissStatus || 200, { status: 'success' });
    }
    if (method === 'GET' && /^ingress\/api\/fun(\?|$)/.test(call.url)) {
      return res(200, ctx.funListing || { ideas: [], saved: [], planned: [], web: true });
    }
    if (method === 'POST' && /^ingress\/api\/fun\/[^/]+\/(after|save|decline|plan)$/.test(call.url)) {
      const action = call.url.split('/').pop();
      const result = ctx.funAction?.[action];
      if (result && (action !== 'plan' || call.body?.confirm)) return res(...result);
    }
    if (method === 'POST' && /^ingress\/api\/fun\/[^/]+\/plan$/.test(call.url)) {
      return res(200, ctx.funPlanResp || {
        status: 'confirm', action: ctx.funPlanAction || 'add',
        event: { title: 'Build a fort', date: '2026-12-19', start: '10:00', end: '11:00',
          label: '10:00 AM to 11:00 AM', place: null, people: [{ id: 'parent', name: 'Avery Morgan' }] },
      });
    }
    if (method === 'POST' && /^ingress\/api\/me\/kept_cards\/[^/]+\/refresh$/.test(call.url)) {
      const id = decodeURIComponent(call.url.split('/').slice(-2)[0]);
      const hit = (ctx.keptCards || []).find(k => k.id === id);
      return hit ? res(200, { card: hit.card }) : res(404, { detail: 'not found' });
    }
    if (method === 'POST' && call.url === 'ingress/api/me/card_offer') {
      if (ctx.deferOffer) {
        await new Promise(resolve => { ctx.offerWaiters.push({ body, resolve }); });
      }
      if (ctx.offerMode === 'network_error') {
        throw new TypeError('Failed to fetch');
      }
      if (ctx.offerMode === 'http_403') {
        return res(403, { detail: 'Only a parent can do that.' });
      }
      if (ctx.offerMode === 'http_500') {
        return res(500, { detail: 'Server error.' });
      }
      if (typeof ctx.offerResponder === 'function') {
        const custom = ctx.offerResponder(body);
        return res(custom.status || 200, custom.data);
      }
      const outcome = ctx.offerMode === 'pending'
        ? { status: 'pending', message: 'Waiting on Jordan.', proposal_id: 'prop-1' }
        : ctx.offerMode === 'error_outcome'
          ? { status: 'error', message: 'Could not reach Jordan.', proposal_id: 'prop-1' }
          : { status: 'done', message: 'Asked Jordan to cover it.', proposal_id: 'prop-1' };
      const card = Object.assign({}, ctx.offerCard || { kind: 'app_card', card: 'drive', params: { event_id: 'ev1' }, title: 'Drive' });
      card.offer = Object.assign({}, card.offer || { label: 'Ask Jordan to cover it?' }, { outcome });
      return res(200, { outcome, card });
    }
    return res(404, { detail: 'unscripted ' + method + ' ' + call.url });
  };
}

function fresh(opts = {}) {
  const ctx = {
    errors: [], calls: [], views: [], openHouses: [], argyleOpens: 0, alerts: [],
    mounts: [], restores: [], starts: [], stops: [], dones: 0, host: null,
    offline: false, dmStatus: 200, postStatus: 200, messages: [], msgSeq: 0,
    refreshes: 0, renderCards: [],
    deferDm: false, dmWaiters: [], deferPost: false, postWaiters: [],
    deferOffer: false, offerWaiters: [], offerMode: 'done', offerCard: null, offerResponder: null,
    keptCards: opts.keptCards || [],
    readyBoards: opts.readyBoards || [],
    suggestion: opts.suggestion !== undefined ? opts.suggestion : null,
    homeStatus: 200,
    dismissError: false,
    dismissStatus: 200,
    funListing: opts.funListing || null,
    funPlanResp: opts.funPlanResp || null,
    deferHome: false, homeWaiters: [],
  };
  current = ctx;
  const vc = new VirtualConsole();
  vc.on('jsdomError', e => ctx.errors.push(String(e && e.message || e)));
  const dom = new JSDOM(HTML, { url: opts.url || 'http://localhost/app', runScripts: 'outside-only', virtualConsole: vc });
  const w = dom.window;
  windows.push(w);
  const role = opts.role || 'parent';
  const argyleHome = opts.argyleHome !== undefined ? !!opts.argyleHome : true;
  w.ArgyleOrb = { glyph: () => '<svg class="orb-svg"></svg>' };
  w.renderCard = (card) => { ctx.renderCards.push(card); return '<div class="chat-card-stub"><button>Approve</button></div>'; };
  w.showGlobalAlert = (m) => ctx.alerts.push(String(m));
  w.setView = (v) => { ctx.views.push(v); vmc_set_view(v); };
  w.pwaOpenHouseScreen = (screen, seg) => { ctx.openHouses.push({ screen, seg }); return true; };
  w.pwaOpenProfile = () => { ctx.profileOpened = (ctx.profileOpened || 0) + 1; };
  w.pwaOpenArgyle = () => { ctx.argyleOpens += 1; };
  w.refreshTodaySurfaces = () => { ctx.refreshes += 1; };
  w.currentMemberRole = () => role;
  w.scopeOf = () => (opts.agentScope || 'all');
  w.ChauffeurPhoneVoice = {
    state: 'idle',
    unlockAudio() {},
    releaseAudioContext() {},
    start(o) { ctx.starts.push(!!o); ctx.host = (o && o.host) || null; this.state = 'listening'; return Promise.resolve(); },
    stop(s) { ctx.stops.push(s); this.state = 'idle'; },
    done() { ctx.dones += 1; return Promise.resolve(); },
  };
  w.pwaRowsFromDom = () => opts.rows || [];
  w.pwaNeedsYouInputs = () => ({});
  w.pwaNeedsYou = () => opts.needs || [];
  w.pwaBriefFacts = ({rows, needs}) => ({
    drives: (rows || []).filter(r => r.kind === 'drive').length,
    rides: 0,
    unusual: (needs || []).length ? [{ text: (needs[0].title || '') + ' needs you.', rank: 1 }] : [],
  });
  w.pwaBriefSentence = (facts) => facts.drives
    ? `${facts.drives} drive today.`
    : (facts.unusual && facts.unusual[0] ? facts.unusual[0].text : 'Nothing on the road today.');
  w.fetch = makeFetch(ctx);
  const vmc = dom.getInternalVMContext();
  if (opts.now) {
    const fixedMs = new Date(opts.now).getTime();
    new vm.Script(
      `(function () {
        const RealDate = Date;
        const FIXED_MS = ${JSON.stringify(fixedMs)};
        function FakeDate(...args) {
          if (!(this instanceof FakeDate)) {
            return new RealDate(FIXED_MS).toString();
          }
          if (args.length === 0) return new RealDate(FIXED_MS);
          return new RealDate(...args);
        }
        FakeDate.prototype = RealDate.prototype;
        Object.setPrototypeOf(FakeDate, RealDate);
        FakeDate.now = () => FIXED_MS;
        FakeDate.parse = RealDate.parse.bind(RealDate);
        FakeDate.UTC = RealDate.UTC.bind(RealDate);
        globalThis.Date = FakeDate;
      })();`,
      { filename: 'fixed-clock.js' }
    ).runInContext(vmc);
  }
  const vmc_set_view = (v) => new vm.Script(`currentView = ${JSON.stringify(v)};`).runInContext(vmc);
  const memberList = [
    { id: 'parent', name: 'Avery Morgan', role, color_code: '#287a72', argyle_home: argyleHome },
    { id: 'kid', name: 'Pip Morgan', role: 'child', color_code: '#8b6ac8', argyle_home: true },
  ];
  new vm.Script(
    `const apiBase = 'ingress/';
     let selectedMemberId = ${JSON.stringify(opts.memberId || 'parent')};
     let selectedDriverId = 'd0';
     let currentView = 'myday';
     let membersData = ${JSON.stringify(memberList)};
     let use24h = false;`,
    { filename: 'app-globals.js' }
  ).runInContext(vmc);

  const loadMessagesHelpers = () => {
    w.markRead = () => {};
    w.linkifyText = s => (typeof w.mfEscape === 'function' ? w.mfEscape(s) : String(s || ''));
    w.quickReactRow = () => ['👍'];
    w.canEditMsg = () => false;
    w.canDeleteMsg = () => false;
    w.canShareMsg = () => false;
    w.dayDivider = () => '';
    new vm.Script(
      `let activeChannelId = 'dm_argyle';
       let threadMessages = [];
       let threadChannel = { id: 'dm_argyle', kind: 'dm', member_ids: ['parent', 'argyle'] };
       const uploadingBubbles = [];`,
      { filename: 'messages-globals.js' }
    ).runInContext(vmc);
    new vm.Script(helpersSrc, { filename: 'app-messages-helpers.js' }).runInContext(vmc);
  };
  if (opts.realMessages && opts.realScriptOrder) {
    // Mirror real browser order in app.html: inline script runs during parse
    // BEFORE <script defer> modules, then deferred modules run, then DOMContentLoaded.
    loadMessagesHelpers();
  }

  new vm.Script(cardsSrc, { filename: 'pwa_cards.js' }).runInContext(vmc);
  new vm.Script(builtSrc, { filename: 'pwa_built_card.js' }).runInContext(vmc);
  new vm.Script(shellSrc, { filename: 'pwa_shell.js' }).runInContext(vmc);
  if (opts.realHousehold) {
    w.pwaAllowed = () => true;
    w.chfFeatureOn = () => true;
    w.todayStr = () => '2026-12-08';
    w.upcomingWindows = () => [];
    w.pwaClock = () => '3:00 PM';
    w.mfEscape = s => String(s || '');
    w.presenceCircle = () => '<span></span>';
    const chores = opts.chores || [];
    w.choresMine = () => chores.filter(c => c.state === 'claimed' && c.claimed_by === (opts.memberId || 'parent'));
    w.choresAvailable = () => chores.filter(c => c.state === 'open');
    w.choresToCheck = () => chores.filter(c => c.state === 'done');
    new vm.Script(
      `pwaChoresOwner = ${JSON.stringify(opts.memberId || 'parent')};
       let choresData = ${JSON.stringify(chores)};
       let rewardsData = [];
       let redemptionsData = [];
       let householdTasksData = [];
       let houseLists = [];
       let houseActiveListId = null;
       let houseRevealListsOnly = false;
       let practiceWindows = [];`,
      { filename: 'household-globals.js' }
    ).runInContext(vmc);
    new vm.Script(navSrc, { filename: 'pwa_nav.js' }).runInContext(vmc);
    new vm.Script(houseSrc, { filename: 'pwa_household.js' }).runInContext(vmc);
  }
  if (opts.realFun) {
    w.todayStr = () => '2026-12-19';
    w.pwaNow = () => new Date('2026-12-19T09:00:00');
    new vm.Script(fs.readFileSync(homePath.replace('pwa_home.js', 'pwa_fun.js'), 'utf8'), { filename: 'pwa_fun.js' }).runInContext(vmc);
    w.PwaCards.register('fun', {
      summary: (host, params) => w.PwaFun.summary(host, params),
      mount: (host, params) => w.PwaFun.mount(host, params),
    });
  }
  if (homeSrc === null) throw new Error('static/pwa_home.js is missing, window.PwaHome undefined');
  try { new vm.Script(homeSrc, { filename: 'pwa_home.js' }).runInContext(vmc); }
  catch (e) { throw new Error('static/pwa_home.js threw on load: ' + String(e && e.stack || e)); }
  if (!w.PwaHome) throw new Error('static/pwa_home.js loaded but window.PwaHome is undefined');
  if (opts.realMessages && opts.realScriptOrder) {
    w.document.dispatchEvent(new w.Event('DOMContentLoaded', { bubbles: true }));
  } else if (opts.realMessages) {
    loadMessagesHelpers();
  }
  return { w, ctx, vmc };
}

const flush = (ms) => new Promise(r => setTimeout(r, ms || 25));

function nextPop(w) {
  return new Promise(resolve => {
    let done = false;
    const finish = how => { if (!done) { done = true; resolve(how); } };
    w.addEventListener('popstate', () => setTimeout(() => finish('popstate'), 0), { once: true });
    setTimeout(() => finish('timeout'), 200);
  });
}

function touch(w, el, type, x, y) {
  const e = new w.Event(type, { bubbles: true, cancelable: true });
  const pt = [{ identifier: 0, target: el, clientX: x, pageX: x, screenX: x, clientY: y, pageY: y, screenY: y }];
  const list = type === 'touchend' ? [] : pt.slice();
  const withItem = a => Object.assign(a, { item: i => a[i] || null });
  Object.defineProperty(e, 'touches', { value: withItem(list) });
  Object.defineProperty(e, 'targetTouches', { value: withItem(list.slice()) });
  Object.defineProperty(e, 'changedTouches', { value: withItem(pt) });
  el.dispatchEvent(e);
}

function scrollBox(el, top) {
  el.style.overflowY = 'auto';
  Object.defineProperty(el, 'clientHeight', { configurable: true, value: 200 });
  Object.defineProperty(el, 'scrollHeight', { configurable: true, value: 600 });
  el.scrollTop = top;
}

const RUN = {
  async remote_offer_outcomes_survive_recent_reopen() {
    const results = [];
    for (const kind of ['app_card', 'built_card']) {
      for (const stage of ['active', 'reopened', 'inactive', 'sending']) {
        const { w, ctx } = fresh();
        w.PwaHome.open(); await flush();
        await w.PwaHome.ask('Can someone cover it?');
        const offer = { label: 'Ask about covering it?', action_type: 'ask_deal',
          summary: 'Ask about the ride', payload: { event_id: 'ev1' } };
        const card = kind === 'app_card'
          ? { kind, card: 'drive', params: { event_id: 'ev1' }, offer }
          : { kind, header: { title: 'Ride notes' }, parts: [{ type: 'note', text: 'A ride today' }], offer };
        ctx.messages = [{ id: 'u1', sender_member_id: 'parent', body: 'Can someone cover it?' },
          { id: 'a1', sender_member_id: 'argyle', body: 'Here is the ride.', card }];
        await w.PwaHome.onStream('dm_argyle'); await flush();
        const reopen = () => w.document.querySelector('#pwa-home .ah-recent-tile[data-card="'
          + (kind === 'app_card' ? 'drive' : 'built_card') + '"]').click();
        const snapshot = () => ({
          buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
          outcome: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent || '',
          active: w.document.getElementById('pwa-home').dataset.activeCard,
        });
        if (stage !== 'active') { w.PwaHome.dismissCard(); reopen(); }
        const initial = snapshot();
        if (stage === 'inactive') { w.PwaHome.dismissCard(); w.PwaHome.showCard('lists', {}); }
        let sending;
        if (stage === 'sending') {
          ctx.deferPost = true;
          sending = w.PwaHome.ask('Another question'); await flush();
        }
        ctx.messages[1] = { ...ctx.messages[1], card: { ...card,
          offer: { ...offer, outcome: { status: 'done', message: 'Accepted on another phone.' } } } };
        const reads = () => ctx.calls.filter(c => c.method === 'GET' && /\/messages\?/.test(c.url)).length;
        const before = reads(), refreshBefore = ctx.refreshes;
        await w.PwaHome.onStream('other_channel');
        const unrelatedReads = reads() - before;
        await w.PwaHome.onStream('dm_argyle'); await flush();
        const refreshed = snapshot(), streamReads = reads() - before;
        const selected = refreshed.active;
        const refreshDelta = ctx.refreshes - refreshBefore;
        // A repeated event must neither re-refresh nor re-fetch a resolved held offer.
        await w.PwaHome.onStream('dm_argyle'); await flush();
        const repeatedRefreshDelta = ctx.refreshes - refreshBefore;
        const repeatedReads = reads() - before - streamReads;
        if (stage === 'sending') {
          reopen(); // Retire the send before its POST returns.
          ctx.deferPost = false;
          while (ctx.postWaiters.length) ctx.postWaiters.shift().resolve();
          await sending;
        }
        w.PwaHome.dismissCard(); reopen();
        results.push({ kind, stage, initial, unrelatedReads, streamReads, refreshed, selected,
          reopened: snapshot(), refreshDelta, repeatedRefreshDelta, repeatedReads,
          limits: ctx.calls.filter(c => /\/messages\?/.test(c.url)).map(c =>
            Number(new URL(c.url, 'http://localhost/').searchParams.get('limit'))),
          offerPosts: ctx.calls.filter(c => /\/card_offer$/.test(c.url)).length,
          errors: ctx.errors });
      }
    }
    return { results, errors: results.flatMap(r => r.errors) };
  },
  async offer_pulls_are_bounded_and_only_when_needed() {
    const { w, ctx } = fresh();
    w.PwaHome.open(); await flush();
    await w.PwaHome.ask('Show my ride');
    ctx.messages = [{ id: 'u1', sender_member_id: 'parent', body: 'Show my ride' },
      { id: 'a1', sender_member_id: 'argyle', card: { kind: 'app_card', card: 'drive', params: { event_id: 'ev1' } } }];
    await w.PwaHome.onStream('dm_argyle'); await flush();
    w.PwaHome.showCard('lists', {}); // Retain a message-backed card with no offer.
    const reads = () => ctx.calls.filter(c => /\/messages\?/.test(c.url)).length;
    const idleBefore = reads();
    await w.PwaHome.onStream('dm_argyle'); await flush();
    const idleReads = reads() - idleBefore;
    const offer = { label: 'Cover it?', action_type: 'ask_deal', summary: 'Cover', payload: { event_id: 'ev1' } };
    w.PwaHome.showCard('drive', { event_id: 'ev1' }, { offer, messageId: 'old-offer' });
    ctx.messages = [{ id: 'old-offer', sender_member_id: 'argyle', card: { kind: 'app_card', card: 'drive',
      offer: { ...offer, outcome: { status: 'done', message: 'Accepted outside window.' } } } }];
    for (let i = 0; i < 25; i++) ctx.messages.push({ id: 'late' + i, sender_member_id: 'argyle', body: 'Later' });
    const heldBefore = reads();
    await w.PwaHome.onStream('dm_argyle'); await flush();
    return { idleReads, heldReads: reads() - heldBefore,
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      limits: ctx.calls.filter(c => /\/messages\?/.test(c.url)).map(c =>
        Number(new URL(c.url, 'http://localhost/').searchParams.get('limit'))), errors: ctx.errors };
  },
  async messages_show_receives_remote_offer_outcome() {
    const results = [];
    for (const kind of ['app_card', 'built_card']) {
      for (const source of ['messages', 'fallback', 'refused', 'shared', 'conflicting']) {
        const { w, ctx, vmc } = fresh({ realMessages: true, realScriptOrder: true });
        const offer = { label: 'Cover it?', action_type: 'ask_deal', summary: 'Cover', payload: { event_id: 'ev1' } };
        const card = kind === 'app_card'
          ? { kind, card: 'drive', params: { event_id: 'ev1' }, offer }
          : { kind, header: { title: 'Ride notes' }, parts: [{ type: 'note', text: 'Ride today' }], offer };
        const msg = { id: 'remote-show', sender_member_id: 'argyle', body: 'Here is the ride.', card };
        if (source === 'conflicting') {
          w.PwaHome.open(); await flush();
          await w.PwaHome.ask('A question'); // Establish the personal DM first.
          new vm.Script("activeChannelId = 'wrong-dm'; threadChannel.id = 'wrong-dm';").runInContext(vmc);
        }
        if (source === 'shared') {
          new vm.Script("threadChannel.member_ids.push('other-adult');").runInContext(vmc);
        }
        if (source === 'refused') ctx.dmStatus = 403;
        if (['messages', 'shared', 'conflicting'].includes(source)) {
          w.renderThread([msg]);
          const button = w.document.querySelector(kind === 'app_card' ? '[data-app-card]' : '[data-built-card]');
          if (kind === 'app_card') w.showAppCard(button); else w.showBuiltMessageCard(button);
        } else if (kind === 'app_card') {
          w.PwaHome.showCard(card.card, card.params, { offer, messageId: msg.id });
        } else {
          w.PwaHome.showBuiltCard(card, { messageId: msg.id });
        }
        await flush();
        const initial = w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length;
        const dmCalls = ctx.calls.filter(c => c.url === 'ingress/api/channels/dm').length;
        ctx.messages = [{ ...msg, card: { ...card, offer: { ...offer,
          outcome: { status: 'done', message: 'Accepted on another phone.' } } } }];
        const before = ctx.refreshes;
        await w.PwaHome.onStream('dm_argyle'); await flush();
        await w.PwaHome.onStream('dm_argyle'); await flush();
        results.push({ kind, source, initial, dmCalls, refreshDelta: ctx.refreshes - before,
          buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
          outcome: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent || '',
          beat: w.document.querySelector('#pwa-home .ah-beat-text').textContent,
          errors: ctx.errors });
      }
    }
    return { results, errors: results.flatMap(r => r.errors) };
  },
  async voice_screen_context_reaches_start_request() {
    const { w, ctx, vmc } = fresh();
    // Run the real voice client; jsdom has no media playback or mic capture.
    w.HTMLMediaElement.prototype.play = () => Promise.resolve();
    w.HTMLMediaElement.prototype.pause = () => {};
    w.memberToken = () => 'test-token';
    Object.defineProperty(w, 'isSecureContext', { value: true });
    Object.defineProperty(w.document, 'hidden', { value: false });
    const fetch = w.fetch;
    w.fetch = async (url, opts = {}) => {
      if (String(url).includes('api/app-voice/')) {
        ctx.calls.push({ url: String(url), method: opts.method, body: JSON.parse(opts.body || '{}') });
        return { ok: true, json: async () => ({ request_id: 'voice-test-request', channel: { id: 'dm_argyle' } }) };
      }
      return fetch(url, opts);
    };
    new vm.Script(fs.readFileSync(homePath.replace('pwa_home.js', 'app_voice.js'), 'utf8')).runInContext(vmc);
    w.ChauffeurPhoneVoice.capture = async function () { this.status('Listening', 'listening'); };
    const start = async () => {
      w.document.querySelector('#pwa-home .ah-mic-btn').click(); await flush();
      return ctx.calls.filter(c => c.url.endsWith('api/app-voice/start')).at(-1).body;
    };
    w.PwaHome.open(); await flush();
    const greeting = await start();
    w.ChauffeurPhoneVoice.stop(false);
    w.PwaHome.showCard('drive', { event_id: 'ev1', leg_id: 'leg1' });
    const catalog = await start();
    w.ChauffeurPhoneVoice.stop(false);
    w.PwaHome.showCard('drive', { event_id: 'ev1' });
    w.document.querySelector('#pwa-home .ah-about-clear').click();
    const cleared = await start();
    w.ChauffeurPhoneVoice.stop(false);
    const built = { kind: 'built_card', header: { title: 'Ride notes' },
      parts: [{ type: 'note', text: 'A ride today' }] };
    w.PwaHome.showBuiltCard(built);
    const composed = await start();
    ctx.offline = true;
    await w.PwaHome.onStream('dm_argyle');
    ctx.offline = false;
    const modeAfterReadFailure = w.document.getElementById('pwa-home').dataset.mode;
    const continueTurn = async () => {
      w.ChauffeurPhoneVoice.response = { continue_conversation: true };
      const continued = w.ChauffeurPhoneVoice.continueConversation(w.ChauffeurPhoneVoice.generation);
      if (!continued) throw new Error('Voice continuation did not start');
      await flush();
      return ctx.calls.filter(c => c.url.endsWith('api/app-voice/start')).at(-1).body;
    };
    const continuing = await continueTurn();
    w.document.querySelector('#pwa-home .ah-about-clear').click();
    const continuingCleared = await continueTurn();
    w.ChauffeurPhoneVoice.stop(false);
    w.PwaHome.showBuiltCard(built); w.PwaHome.dismissCard();
    const dismissed = await start();
    w.ChauffeurPhoneVoice.stop(false);
    return { greeting, catalog, cleared, composed, continuing, continuingCleared, dismissed,
      modeAfterReadFailure, errors: ctx.errors };
  },
  async child_card_routes_keep_own_projects_and_day() {
    const {w,ctx}=fresh({role:'child',memberId:'kid'});
    let dates=0;w.PwaCardMounts={selectDate(){dates++;}};
    w.PwaHome.openCardInApp('projects',{});
    const projects=ctx.views.at(-1),houses=ctx.openHouses.length;
    w.PwaHome.openCardInApp('day',{date:'tomorrow'});
    return {projects,houses,dates,day:ctx.views.at(-1),errors:ctx.errors};
  },
  async greeting_ignores_dated_brief_until_today_paints() {
    const {w,ctx}=fresh();
    const source=w.document.getElementById('myday-content');
    w.todayStr=()=> '2026-12-08';
    source.innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-09"><div class="pwa-brief-day" data-label="Tomorrow"></div></section>';
    w.pwaRowsFromDom=node=>[{kind:'event',title:node?.dataset.label||'Wrong fallback'}];
    w.pwaNeedsYouInputs=node=>({label:node?.dataset.label||'Wrong needs fallback'});
    w.pwaNeedsYou=inputs=>[{title:inputs.label}];
    w.pwaBriefFacts=({rows,needs})=>({text:rows.map(r=>r.title).concat(needs.map(n=>n.title)).join('|')});
    w.pwaBriefSentence=facts=>facts.text||'Waiting for today';
    w.pwaGreetingCandidates=()=>[{card:'day',params:{date:'today'},why:'Today'}];
    // The previous card viewed tomorrow; return to greeting before today's read completes.
    w.PwaHome.showCard('day',{date:'tomorrow'});w.PwaHome.open();
    const waiting=w.document.querySelector('.ah-greeting-line').textContent;
    source.innerHTML+='<section class="pwa-brief-schedule" data-date="2026-12-08"><div class="pwa-brief-day" data-label="Today"></div></section>';
    w.PwaHome.onBriefUpdated();
    const today=w.document.querySelector('.ah-greeting-line').textContent;
    return {waiting,today,errors:ctx.errors};
  },
  async stale_tomorrow_needs_falls_back_after_today_paints() {
    const {w,ctx,vmc}=fresh({realHousehold:true});
    const source=w.document.getElementById('myday-content');
    source.innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-09"></section><section class="pwa-brief-needs">Tomorrow needs</section>';
    w.pwaRenderBrief=()=>{};w.pwaBriefSelectDate=async()=>{};
    new vm.Script(fs.readFileSync(homePath.replace('pwa_home.js','pwa_card_mounts.js'),'utf8')).runInContext(vmc);
    w.PwaHome.showCard('needs_you',{});await flush();
    const staleShown=!!w.document.querySelector('.ah-card-host .pwa-brief-needs');
    w.PwaCardMounts.render('brief',()=>{source.innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-08"></section>';});
    await flush();
    return {staleShown,fallback:!!w.document.querySelector('.ah-card-host .ah-fallback-card .ah-bubble-link'),errors:ctx.errors};
  },
  async show_from_argyle_overlay_at_root() {
    const {w,ctx,vmc}=fresh({realHousehold:true});
    new vm.Script(fs.readFileSync(homePath.replace('pwa_home.js','pwa_argyle.js'),'utf8')).runInContext(vmc);
    w.PwaHome.open();w.PwaHome.openFullApp('myday');
    await w.PwaArgyle.open();
    const before={depth:w.PwaNav.depth(),state:{...w.history.state}};
    const stamps=[];
    const replace=w.history.replaceState.bind(w.history);
    w.history.replaceState=(state,...args)=>{stamps.push({...state});return replace(state,...args);};
    w.PwaHome.showCard('day',{});
    const immediateStamps=stamps.length;
    await flush(80);
    const landed={...w.history.state};
    const forward=nextPop(w);w.history.forward();await forward;
    const overlayEntry={...w.history.state};
    return {before,immediateStamps,stamps,landed,overlayEntry,errors:ctx.errors};
  },
  async adopted_day_and_pushed_show() {
    const fixedNow = '2026-12-08T14:00:00';
    const {w,ctx} = fresh({realHousehold:true, now: fixedNow});
    const brief = w.document.querySelector('.pwa-brief-day');
    const now=new Date(fixedNow).getTime();
    w.pwaRowsFromDom = node => node === brief ? [{kind:'event',title:'Real day',start:new Date(now).toISOString(),end:new Date(now+60000).toISOString()}] : [];
    w.pwaBriefFacts = ({rows}) => ({count:rows.length});
    w.pwaBriefSentence = facts => facts.count ? 'The real brief sentence.' : 'Missing rows.';
    w.PwaCards.register('day',{mount(host){
      const parent=brief.parentNode;host.append(brief);return()=>parent.append(brief);
    }});
    w.PwaHome.open();
    const carousel=w.document.querySelector('.ah-carousel');
    for(let i=0;i<2;i++) {touch(w,carousel,'touchstart',300,350);touch(w,carousel,'touchend',160,352);}
    const swipeDots=w.document.querySelectorAll('.ah-dots i').length;
    const swipeWhy=w.document.querySelector('.ah-why-text').textContent;
    w.PwaHome.showCard('day',{});w.PwaHome.ask('my day');await flush();
    const copy=w.document.querySelector('.ah-answer-beat')?.textContent || w.document.querySelector('.ah-view-answer')?.textContent;
    w.PwaHome.close('test');
    w.PwaNav.push({id:'messages',title:'Messages',render(){}});
    let clearedBeforeMount=false;
    w.PwaCards.register('drive',{mount(){clearedBeforeMount=w.PwaNav.depth()===0;return null;}});
    w.PwaHome.showCard('drive',{event_id:'missing'});await flush(80);
    const result={copy,swipeDots,swipeWhy,clearedBeforeMount,depth:w.PwaNav.depth(),hidden:w.document.getElementById('pwa-stack').hidden,
      homeHistory:!!w.history.state?.pwaHome, fallback:!!w.document.querySelector('.ah-card-host .ah-fallback-card'),errors:ctx.errors};
    return result;
  },
  async empty_async_mount_falls_back_and_stale_read_stays_retired() {
    const {w,ctx,vmc}=fresh({realHousehold:true});
    new vm.Script(`let scheduleData={},currentDates=['2026-12-08'];`).runInContext(vmc);
    w.pwaRenderBrief=()=>{};w.pwaRefreshPlan=()=>{};w.isKeepingUpAdult=()=>false;
    const pending=[];
    w.pwaBriefSelectDate=()=>new Promise(resolve=>pending.push(resolve));
    new vm.Script(fs.readFileSync(homePath.replace('pwa_home.js','pwa_card_mounts.js'),'utf8')).runInContext(vmc);
    w.PwaHome.showCard('plan_day',{date:'tomorrow'});
    const waiting=!w.document.querySelector('.ah-card-host .ah-fallback-card');
    pending.splice(0).forEach(resolve=>resolve());await flush();
    const fallback=!!w.document.querySelector('.ah-card-host .ah-fallback-card .ah-bubble-link');
    w.PwaHome.showCard('plan_day',{date:'tomorrow'});
    w.PwaHome.showCard('tasks',{});
    const before=w.document.querySelector('.ah-card-host').innerHTML;
    pending.splice(0).forEach(resolve=>resolve());await flush();
    return {waiting,fallback,staleSafe:before===w.document.querySelector('.ah-card-host').innerHTML,errors:ctx.errors};
  },
  async show_card_api_restores_before_app_navigation() {
    const {w, ctx} = fresh();
    const parent = w.document.getElementById('myday-content');
    const owned = w.document.createElement('article'); owned.id = 'owned-day'; parent.append(owned);
    w.PwaCards.register('day', {mount(host, params) {
      const next = owned.nextSibling;
      host.append(owned); ctx.mounts.push(params);
      let restored = false;
      return () => { if (!restored) { restored = true; parent.insertBefore(owned,next); ctx.restores.push('day'); } };
    }});
    w.PwaHome.showCard('day', {date:'tomorrow'});
    const shown = w.PwaHome.isOpen() && w.document.querySelector('#pwa-home .ah-card-host').contains(owned);
    const view = w.setView;
    let restoredBeforeView = false;
    w.setView = v => { restoredBeforeView = owned.parentNode === parent; view(v); };
    w.PwaHome.openCardInApp('chores', {segment:'available'});
    const result = {shown, params:ctx.mounts.at(-1), restoredBeforeView,
      restored:owned.parentNode === parent, openHouse:ctx.openHouses.at(-1), errors:ctx.errors};
    w.PwaHome.close('test');
    return result;
  },
  async day_header_opens_instant_card() {
    const { w, ctx } = fresh();
    w.PwaHome.open(); await flush();
    const seen = [];
    w.PwaCards.register('day', {summary(host, params) {
      seen.push(JSON.parse(JSON.stringify(params)));
      host.textContent = 'Selected ' + params.date;
      return () => host.replaceChildren();
    }, mount(host, params) { host.textContent = params.date; return () => host.replaceChildren(); }});
    for (const selector of ['.ah-greeting-card-host', '.ah-card-host', '.ah-sheet-body']) {
      const host = w.document.querySelector(selector);
      host.dispatchEvent(new w.CustomEvent('pwa-card-open', {bubbles:true,
        detail:{card:'day',params:{date:'2026-12-10'}}}));
      await flush();
      if (seen.length !== ['.ah-greeting-card-host', '.ah-card-host', '.ah-sheet-body'].indexOf(selector) + 1) throw new Error('header did not mount day');
      if (!w.document.querySelector('.ah-card-host').textContent.includes('Selected 2026-12-10')) throw new Error('wrong card host');
    }
    return {seen, posts:ctx.calls.filter(c=>c.method === 'POST' && /\/messages$/.test(c.url)).length, errors:ctx.errors};
  },
  async builds_once_no_tab_bar_and_usage() {
    const { w, ctx } = fresh();
    w.PwaHome.open();
    await flush();
    const first = {
      count: w.document.querySelectorAll('#pwa-home').length,
      isOpen: w.PwaHome.isOpen(),
      flag: w.document.documentElement.dataset.pwaHome || '',
      tabBarHidden: w.document.getElementById('pwa-tab-bar').hidden,
      chips: Array.from(w.document.querySelectorAll('#pwa-home .ah-chip')).map(b => b.textContent.trim()),
      usageCalls: ctx.calls.filter(c => c.url.endsWith('api/usage')),
      rootRelativeCalls: ctx.calls.filter(c => c.url.startsWith('/')),
    };
    w.PwaHome.close('test');
    const closed = {
      isOpen: w.PwaHome.isOpen(),
      flag: 'pwaHome' in w.document.documentElement.dataset,
      tabBarHidden: w.document.getElementById('pwa-tab-bar').hidden,
    };
    w.PwaHome.open();
    await flush();
    const reopenedCount = w.document.querySelectorAll('#pwa-home').length;
    return { first, closed, reopenedCount, errors: ctx.errors };
  },

  async chips_and_unmatched_text_routing() {
    const { w, ctx } = fresh();
    w.PwaCards.register('day', {
      mount(el, params) {
        ctx.mounts.push({ card: 'day', params });
        const node = w.document.createElement('div');
        node.className = 'stub-day-card';
        node.textContent = 'Mounted day ' + (params.date || '');
        el.append(node);
        return () => { ctx.restores.push('day'); node.remove(); };
      }
    });
    w.PwaCards.register('plan_day', {
      mount(el, params) {
        ctx.mounts.push({ card: 'plan_day', params });
        const node = w.document.createElement('div');
        node.textContent = 'Mounted plan ' + (params.date || '');
        el.append(node);
        return () => { ctx.restores.push('plan_day'); node.remove(); };
      }
    });
    w.PwaCards.register('meal', {
      summary(el, params) {
        ctx.mounts.push({ card: 'meal', params, mode: 'summary' });
        const node = w.document.createElement('div');
        node.className = 'stub-meal-summary';
        node.textContent = 'Dinner summary ' + (params.date || '');
        el.append(node);
        return () => { ctx.restores.push('meal'); node.remove(); };
      },
      mount(el, params) {
        ctx.mounts.push({ card: 'meal', params, mode: 'full' });
        const node = w.document.createElement('div');
        node.className = 'stub-meal-full';
        node.textContent = 'Dinner full ' + (params.date || '');
        el.append(node);
        return () => { ctx.restores.push('meal:full'); node.remove(); };
      }
    });
    w.PwaHome.open();
    await flush();
    ctx.mounts.length = 0;
    ctx.restores.length = 0;
    const chip = name => Array.from(w.document.querySelectorAll('#pwa-home .ah-chip'))
      .find(b => b.textContent.trim() === name);

    // "My day" -> instant match via pwaCardMatch, zero DM POST
    chip('My day').click();
    await flush();
    const afterMyDay = {
      dmPosts: ctx.calls.filter(c => /channels/.test(c.url)).length,
      mounts: ctx.mounts.slice(),
      cardText: w.document.querySelector('#pwa-home .ah-card-host')?.textContent?.trim() || '',
    };

    // "Who's driving" -> instant plan_day, restores previous day mount
    ctx.restores.length = 0;
    chip("Who's driving").click();
    await flush();
    const afterDriving = {
      dmPosts: ctx.calls.filter(c => /channels/.test(c.url)).length,
      mounts: ctx.mounts.slice(),
      restores: ctx.restores.slice(),
    };

    // "Dinner" -> instant meal card (no DM POST), CARD_META title is "Dinner"
    chip('Dinner').click();
    await flush();
    const afterDinner = {
      dmPosts: ctx.calls.filter(c => c.method === 'POST' && /\/messages$/.test(c.url)).length,
      mounts: ctx.mounts.slice(),
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard,
      cardText: w.document.querySelector('#pwa-home .ah-card-host')?.textContent?.trim() || '',
      placeholder: w.document.querySelector('#pwa-home .ah-input')?.getAttribute('placeholder') || '',
      expandLabel: w.document.querySelector('#pwa-home .ah-answer-card-frame .ah-card-expand')?.getAttribute('aria-label') || '',
    };

    // Unmatched typed text -> posts to Argyle DM, stays silent (no voice start)
    const input = w.document.querySelector('#pwa-home .ah-input');
    const form = w.document.querySelector('#pwa-home .ah-composer');
    input.value = 'Did Pip bring cleats home?';
    form.dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true }));
    await flush();
    const allPosts = ctx.calls.filter(c => c.method === 'POST' && /\/messages$/.test(c.url));
    return { afterMyDay, afterDriving, afterDinner, allPosts, voiceStarts: ctx.starts.length, errors: ctx.errors };
  },

  async phone_action_reply_and_replacement() {
    const {w,ctx} = fresh();
    w.PwaHome.open(); await flush();
    await w.PwaHome.ask('Navigate to practice');
    ctx.messages = [{id:'u1',sender_member_id:'parent'},
      {id:'a1',sender_member_id:'argyle',body:'Directions are ready.',device_action:{
        kind:'route',label:'Directions to Pretend Meadow',url:'https://waze.com/ul?q=Pretend%20Meadow&navigate=yes'}}];
    await w.PwaHome.onStream('dm_argyle'); await flush();
    const first = w.document.querySelector('#pwa-home .pwa-phone-action');
    const initial = {count:w.document.querySelectorAll('#pwa-home .pwa-phone-action').length,
      href:first?.getAttribute('href'),target:first?.getAttribute('target'),text:first?.textContent,
      otherLinkHidden:w.document.querySelector('.ah-bubble-link').hidden};
    ctx.messages[1].card = {kind:'built_card',header:{title:'Practice'},parts:[{type:'place',data:{
      place_name:'Pretend Meadow',address:'12 Pretend Lane',directions:ctx.messages[1].device_action}}]};
    await w.PwaHome.onStream('dm_argyle'); await flush();
    const withCard = {count:w.document.querySelectorAll('#pwa-home .pwa-phone-action').length,
      inCard:!!w.document.querySelector('#pwa-home .ah-built-card .ah-bc-directions'),
      bubble:w.document.querySelector('.ah-device-action').textContent};
    delete ctx.messages[1].card;
    ctx.messages[1].device_action = {kind:'call',label:'Call Demo Coach',url:'tel:5550103333'};
    await w.PwaHome.onStream('dm_argyle'); await flush();
    const updated = w.document.querySelector('#pwa-home .pwa-phone-action')?.getAttribute('href');
    w.PwaHome.showCard('day',{}); await flush();
    return {initial,withCard,updated,cleared:w.document.querySelectorAll('#pwa-home .pwa-phone-action').length,errors:ctx.errors};
  },
  async reply_app_card_mount_and_fallback_and_plain_bubble() {
    const { w, ctx } = fresh();
    w.PwaCards.register('lists', {
      mount(el, params) {
        ctx.mounts.push({ card: 'lists', params });
        const d = w.document.createElement('div');
        d.className = 'stub-lists';
        d.textContent = 'Groceries list';
        el.append(d);
        return () => { ctx.restores.push('lists'); d.remove(); };
      }
    });
    w.PwaHome.open();
    await flush();

    // 1. Reply with registered app_card -> mounts via PwaCards
    const ask = async (q) => {
      const input = w.document.querySelector('#pwa-home .ah-input');
      input.value = q;
      w.document.querySelector('#pwa-home .ah-composer').dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true }));
      await flush();
    };
    await ask('What do we need from the store?');
    ctx.messages = [
      { id: 'u1', sender_member_id: 'parent', body: 'What do we need from the store?' },
      { id: 'a1', sender_member_id: 'argyle', body: 'Here is the shopping list.',
        card: { kind: 'app_card', card: 'lists', params: {}, title: 'Lists' } },
    ];
    w.PwaHome.onStream('dm_argyle');
    await flush();
    const mounted = {
      beat: w.document.querySelector('#pwa-home .ah-beat-text')?.textContent?.trim() || '',
      cardHtml: w.document.querySelector('#pwa-home .ah-card-host')?.textContent?.trim() || '',
      mounts: ctx.mounts.slice(),
    };

    // 2. Reply with unregistered app_card -> fallback title + "Open in the app"
    await ask('Show rewards please');
    ctx.messages = ctx.messages.concat([
      { id: 'u2', sender_member_id: 'parent', body: 'Show rewards please' },
      { id: 'a2', sender_member_id: 'argyle', body: 'Here are the family rewards.',
        card: { kind: 'app_card', card: 'rewards', params: {}, title: 'Rewards' } },
    ]);
    w.PwaHome.onStream('dm_argyle');
    await flush();
    const fallback = {
      restores: ctx.restores.slice(),
      hostText: w.document.querySelector('#pwa-home .ah-card-host')?.textContent?.trim() || '',
      openBtn: w.document.querySelector('#pwa-home .ah-card-host .ah-bubble-link')?.textContent?.trim() || '',
    };

    // 3. Reply with null mount (registered but returns null) -> fallback title + "Open in the app"
    w.PwaCards.register('projects', { mount() { return null; } });
    await ask('What projects are active?');
    ctx.messages = ctx.messages.concat([
      { id: 'u3', sender_member_id: 'parent', body: 'What projects are active?' },
      { id: 'a3', sender_member_id: 'argyle', body: 'Two active projects.',
        card: { kind: 'app_card', card: 'projects', params: {}, title: 'Projects' } },
    ]);
    w.PwaHome.onStream('dm_argyle');
    await flush();
    const nullMount = {
      hostText: w.document.querySelector('#pwa-home .ah-card-host')?.textContent?.trim() || '',
      openBtn: w.document.querySelector('#pwa-home .ah-card-host .ah-bubble-link')?.textContent?.trim() || '',
    };

    // 4. Plain text reply (no card) -> bubble with body and "Open in the app"
    await ask('Did Pip bring cleats home?');
    ctx.messages = ctx.messages.concat([
      { id: 'u4', sender_member_id: 'parent', body: 'Did Pip bring cleats home?' },
      { id: 'a4', sender_member_id: 'argyle', body: 'Yes, they are in the mudroom.' },
    ]);
    w.PwaHome.onStream('dm_argyle');
    await flush();
    const bubble = {
      body: w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '',
      openBtn: w.document.querySelector('#pwa-home .ah-bubble .ah-bubble-link')?.textContent?.trim() || '',
    };
    return { mounted, fallback, nullMount, bubble, errors: ctx.errors };
  },

  async greeting_why_and_swipe_runner_up() {
    const fixedNow = '2026-12-08T14:00:00';
    const now = new Date(fixedNow);
    const soonStart = new Date(now.getTime() + 35 * 60000).toISOString();
    const soonEnd = new Date(now.getTime() + 65 * 60000).toISOString();
    const { w, ctx } = fresh({
      now: fixedNow,
      needs: [{ kind: 'review', title: 'Pip finished Dishes' }],
      rows: [{ kind: 'drive', start: soonStart, end: soonEnd, title: 'Moonkite practice', eventId: 'ev1', state: '', allDay: false }],
    });
    w.PwaHome.open();
    await flush();
    const initial = {
      line: w.document.querySelector('#pwa-home .ah-greeting-line')?.textContent?.trim() || '',
      why: w.document.querySelector('#pwa-home .ah-why-text')?.textContent?.trim() || '',
      runner: w.document.querySelector('#pwa-home .ah-runner-hint')?.textContent?.trim() || '',
      dots: w.document.querySelectorAll('#pwa-home .ah-dots i').length,
      whyRowHidden: !!w.document.querySelector('#pwa-home .ah-why-row')?.hidden,
      dotsHidden: !!w.document.querySelector('#pwa-home .ah-dots')?.hidden,
      peekHidden: !!w.document.querySelector('#pwa-home .ah-carousel-peek')?.hidden,
      dateHidden: !!w.document.querySelector('#pwa-home .ah-date')?.hidden,
    };
    // Swipe left on the carousel to show the runner-up
    const carousel = w.document.querySelector('#pwa-home .ah-carousel');
    touch(w, carousel, 'touchstart', 300, 350);
    touch(w, carousel, 'touchend', 160, 352);
    await flush();
    const swiped = {
      why: w.document.querySelector('#pwa-home .ah-why-text')?.textContent?.trim() || '',
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
      activeDot: Array.from(w.document.querySelectorAll('#pwa-home .ah-dots i')).findIndex(el => el.classList.contains('on')),
    };
    return { initial, swiped, errors: ctx.errors };
  },

  async family_day_tile_dates() {
    const { w, ctx } = fresh();
    w.todayStr = () => '2026-12-08';
    w.PwaHome.open(); await flush();
    const titles = [];
    for (const date of ['today', 'tomorrow', '2026-12-08', '2026-12-09', '2026-12-10']) {
      w.PwaHome.showCard('day', { date, scope: 'family' }); await flush();
      titles.push(w.document.querySelector('#pwa-home .ah-recent-tile[data-card="day"] .ah-recent-name')?.textContent);
    }
    w.PwaHome.showCard('day', { date: 'today' }); await flush();
    const personal = w.document.querySelector('#pwa-home .ah-recent-tile[data-card="day"] .ah-recent-name')?.textContent;
    return { titles, personal, errors: ctx.errors };
  },

  async recent_strip_order_cap_and_dismiss() {
    const { w, ctx } = fresh();
    w.PwaHome.open();
    await flush();
    const chip = name => Array.from(w.document.querySelectorAll('#pwa-home .ah-chip'))
      .find(b => b.textContent.trim() === name);
    chip('My day').click(); await flush();
    chip("Who's driving").click(); await flush();
    chip('Chores').click(); await flush();
    chip('Lists').click(); await flush();
    // Ask for a 5th card (tasks) -> should cap at 4, dropping oldest ('day')
    const input = w.document.querySelector('#pwa-home .ah-input');
    input.value = 'household tasks';
    w.document.querySelector('#pwa-home .ah-composer').dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true }));
    await flush();
    // Re-open Chores -> moves to front
    chip('Chores').click(); await flush();

    const tilesBeforeDismiss = Array.from(w.document.querySelectorAll('#pwa-home .ah-recent-tile'))
      .map(b => b.dataset.card);
    // Dismiss current card -> bare greeting state (never recent view), dismissed card first in tray strip
    const dismissBtn = w.document.querySelector('#pwa-home .ah-card-dismiss');
    if (dismissBtn) dismissBtn.click();
    await flush();
    const afterDismiss = {
      mode: w.document.getElementById('pwa-home').dataset.mode,
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
      recentViewHidden: !!w.document.querySelector('#pwa-home .ah-view-recent')?.hidden,
      tiles: Array.from(w.document.querySelectorAll('#pwa-home .ah-recent-tile')).map(b => b.dataset.card),
    };
    // Focus input to show tray, tap first tile to bring dismissed card back
    input.focus();
    await flush();
    const firstTile = w.document.querySelector('#pwa-home .ah-recent-tile');
    if (firstTile) firstTile.click();
    await flush();
    const afterReopen = {
      mode: w.document.getElementById('pwa-home').dataset.mode,
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
    };
    return { tilesBeforeDismiss, afterDismiss, afterReopen, errors: ctx.errors };
  },

  async app_button_swipe_up_and_back_returns() {
    const { w, ctx } = fresh();
    w.PwaHome.open();
    await flush();
    const appBtn = w.document.querySelector('#pwa-home .ah-fullapp-btn');
    appBtn.click();
    await flush();
    const inFullApp = {
      isOpen: w.PwaHome.isOpen(),
      tabBarHidden: w.document.getElementById('pwa-tab-bar').hidden,
      historyState: w.history.state,
    };
    const p = nextPop(w);
    w.history.back();
    await p;
    await flush();
    const backInHome = {
      isOpen: w.PwaHome.isOpen(),
      tabBarHidden: w.document.getElementById('pwa-tab-bar').hidden,
    };
    // Swipe up on bottom dock also opens full app
    const bottom = w.document.querySelector('#pwa-home .ah-bottom');
    touch(w, bottom, 'touchstart', 200, 760);
    touch(w, bottom, 'touchend', 200, 650);
    await flush();
    const afterSwipeUp = {
      isOpen: w.PwaHome.isOpen(),
      tabBarHidden: w.document.getElementById('pwa-tab-bar').hidden,
    };
    return { inFullApp, backInHome, afterSwipeUp, errors: ctx.errors };
  },

  async offline_bubble_and_chips_still_work() {
    const { w, ctx } = fresh();
    ctx.offline = true;
    w.PwaHome.open();
    await flush();
    const chip = name => Array.from(w.document.querySelectorAll('#pwa-home .ah-chip'))
      .find(b => b.textContent.trim() === name);
    // Unmatched ask goes to Argyle -> offline bubble
    await w.PwaHome.ask('Did Pip bring cleats home?');
    await flush();
    const offlineBubble = w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '';
    // Instant chip "My day" still works offline
    let mountedDay = false;
    w.PwaCards.register('day', {
      mount(el) { mountedDay = true; el.textContent = 'Offline day ok'; return () => {}; }
    });
    chip('My day').click();
    await flush();
    const afterChip = {
      mountedDay,
      cardText: w.document.querySelector('#pwa-home .ah-card-host')?.textContent?.trim() || '',
    };
    return { offlineBubble, afterChip, errors: ctx.errors };
  },

  async orb_tap_types_and_hold_talks() {
    const { w, ctx } = fresh();
    w.PwaHome.open();
    await flush();
    const orb = w.document.querySelector('#pwa-home .ah-orb-hero');
    const input = w.document.querySelector('#pwa-home .ah-input');
    const pointer = name => {
      const e = new w.Event(name, { bubbles: true });
      Object.assign(e, { pointerId: 3, isPrimary: true, button: 0 });
      orb.dispatchEvent(e);
    };
    // Quick tap -> focuses input, no voice start
    pointer('pointerdown');
    await flush(50);
    pointer('pointerup');
    await flush();
    const afterTap = {
      focused: w.document.activeElement === input,
      starts: ctx.starts.length,
    };
    // Hold >= 350ms -> starts voice turn, enters listening mode; release calls done()
    pointer('pointerdown');
    await flush(420);
    const duringHold = {
      starts: ctx.starts.length,
      mode: w.document.getElementById('pwa-home').dataset.mode,
    };
    pointer('pointerup');
    await flush();
    const afterRelease = { dones: ctx.dones };
    return { afterTap, duringHold, afterRelease, errors: ctx.errors };
  },

  async switch_off_and_kid_keep_todays_app() {
    const off = fresh({ argyleHome: false, role: 'parent' });
    off.w.PwaHome.sync();
    await flush();
    const offRes = {
      isOpen: off.w.PwaHome.isOpen(),
      homeEls: off.w.document.querySelectorAll('#pwa-home').length,
      tabBarHidden: off.w.document.getElementById('pwa-tab-bar').hidden,
    };

    const kid = fresh({ argyleHome: true, role: 'child', memberId: 'kid' });
    kid.w.PwaHome.sync();
    await flush();
    const kidRes = {
      isOpen: kid.w.PwaHome.isOpen(),
      homeEls: kid.w.document.querySelectorAll('#pwa-home').length,
      tabBarHidden: kid.w.document.getElementById('pwa-tab-bar').hidden,
    };
    return { offRes, kidRes, errors: off.ctx.errors.concat(kid.ctx.errors) };
  },

  async instant_or_recent_card_during_pending_send() {
    // 1A: Instant chip while DM is being established
    const a = fresh();
    a.ctx.deferDm = true;
    a.w.PwaHome.open();
    await flush();
    const chipA = name => Array.from(a.w.document.querySelectorAll('#pwa-home .ah-chip'))
      .find(b => b.textContent.trim() === name);
    a.w.PwaHome.ask('Will it rain today?');
    await flush();
    const dmWaitersBeforeChip = a.ctx.dmWaiters.length;
    chipA('My day').click();
    await flush();
    // Release old DM promise
    a.ctx.deferDm = false;
    while (a.ctx.dmWaiters.length) a.ctx.dmWaiters.shift()();
    await flush();
    // Subsequent unmatched ask must post; old ask must NOT have posted
    a.w.PwaHome.ask('Did Pip bring cleats?');
    await flush();
    const postsA = a.ctx.calls.filter(c => c.method === 'POST' && /\/messages$/.test(c.url))
      .map(c => c.body && c.body.body);
    // Voice start must not be refused afterwards
    a.w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    const voiceStartsA = a.ctx.starts.length;

    // 1B: Instant chip while message POST is pending (including overlapping new ask before old POST settles)
    const b = fresh();
    b.w.PwaHome.open();
    await flush();
    const chipB = name => Array.from(b.w.document.querySelectorAll('#pwa-home .ah-chip'))
      .find(el => el.textContent.trim() === name);
    b.ctx.deferPost = true;
    b.w.PwaHome.ask('First question');
    await flush();
    const pendingBeforeChip = b.ctx.postWaiters.length;
    chipB('My day').click();
    await flush();
    // Start a second unmatched ask BEFORE the first POST settles (tests request-owned cleanup)
    b.w.PwaHome.ask('Second question');
    await flush();
    const pendingAfterSecond = b.ctx.postWaiters.length;
    // Resolve the OLD first POST while the second is still pending
    if (b.ctx.postWaiters.length) b.ctx.postWaiters.shift().resolve();
    await flush();
    // While second POST is still pending, a third ask should still be blocked until second finishes
    b.w.PwaHome.ask('Should wait');
    await flush();
    const pendingWhileSecondActive = b.ctx.postWaiters.length;
    // Now resolve the second POST; a third ask should succeed
    b.ctx.deferPost = false;
    while (b.ctx.postWaiters.length) b.ctx.postWaiters.shift().resolve();
    await flush();
    b.w.PwaHome.ask('Third question');
    await flush();
    const postsB = b.ctx.calls.filter(c => c.method === 'POST' && /\/messages$/.test(c.url))
      .map(c => c.body && c.body.body);
    b.w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    const voiceStartsB = b.ctx.starts.length;

    // 1C: Recent card tile clicked while message POST is pending
    const c = fresh();
    c.w.PwaHome.open();
    await flush();
    const chipC = name => Array.from(c.w.document.querySelectorAll('#pwa-home .ah-chip'))
      .find(el => el.textContent.trim() === name);
    chipC('Lists').click();
    await flush();
    c.ctx.deferPost = true;
    c.w.PwaHome.ask('Where is the umbrella?');
    await flush();
    const recentTile = c.w.document.querySelector('#pwa-home .ah-recent-tile[data-card="lists"]');
    if (recentTile) recentTile.click();
    await flush();
    c.ctx.deferPost = false;
    while (c.ctx.postWaiters.length) c.ctx.postWaiters.shift().resolve();
    await flush();
    c.w.PwaHome.ask('Did Pip bring cleats home?');
    await flush();
    const postsC = c.ctx.calls.filter(x => x.method === 'POST' && /\/messages$/.test(x.url))
      .map(x => x.body && x.body.body);
    c.w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    const voiceStartsC = c.ctx.starts.length;

    return {
      caseA: { dmWaitersBeforeChip, posts: postsA, voiceStarts: voiceStartsA },
      caseB: { pendingBeforeChip, pendingAfterSecond, pendingWhileSecondActive, posts: postsB, voiceStarts: voiceStartsB },
      caseC: { posts: postsC, voiceStarts: voiceStartsC },
      errors: a.ctx.errors.concat(b.ctx.errors, c.ctx.errors),
    };
  },

  async late_reply_does_not_overwrite_instant_or_recent_card() {
    const { w, ctx } = fresh();
    w.PwaCards.register('lists', {
      mount(el) {
        const d = w.document.createElement('div');
        d.className = 'stub-lists-card';
        d.textContent = 'Household shopping lists';
        el.append(d);
        return () => { d.remove(); };
      },
    });
    w.PwaHome.open();
    await flush();
    const chip = name => Array.from(w.document.querySelectorAll('#pwa-home .ah-chip'))
      .find(el => el.textContent.trim() === name);

    // 1. Post a question, then pick instant Lists chip, then deliver old reply via onStream
    w.PwaHome.ask('Where are the keys?');
    await flush();
    chip('Lists').click();
    await flush();
    ctx.messages = [
      { id: 'u1', sender_member_id: 'parent', body: 'Where are the keys?' },
      { id: 'a1', sender_member_id: 'argyle', body: 'On the table.' },
    ];
    w.PwaHome.onStream('dm_argyle');
    await flush();
    const afterInstant = {
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
      hostText: w.document.querySelector('#pwa-home .ah-card-host')?.textContent?.trim() || '',
      hostHidden: w.document.querySelector('#pwa-home .ah-card-host').hidden,
      bubbleHidden: w.document.querySelector('#pwa-home .ah-bubble').hidden,
      bubbleBody: w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '',
    };

    // 2. Post another question, pick Lists from recent strip, then deliver old reply via onStream
    w.PwaHome.ask('Where is my jacket?');
    await flush();
    w.document.querySelector('#pwa-home .ah-recent-tile[data-card="lists"]').click();
    await flush();
    ctx.messages = ctx.messages.concat([
      { id: 'u2', sender_member_id: 'parent', body: 'Where is my jacket?' },
      { id: 'a2', sender_member_id: 'argyle', body: 'In the hall closet.' },
    ]);
    w.PwaHome.onStream('dm_argyle');
    await flush();
    const afterRecent = {
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
      hostText: w.document.querySelector('#pwa-home .ah-card-host')?.textContent?.trim() || '',
      hostHidden: w.document.querySelector('#pwa-home .ah-card-host').hidden,
      bubbleHidden: w.document.querySelector('#pwa-home .ah-bubble').hidden,
      bubbleBody: w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '',
    };
    return { afterInstant, afterRecent, errors: ctx.errors };
  },

  async voice_speech_failure_preserves_answer_and_card() {
    // 3A: Speech-fetch failure after a plain-text reply
    const a = fresh();
    a.w.PwaHome.open();
    await flush();
    a.w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    a.ctx.host.transcript('Where are the keys?');
    a.ctx.host.reply('The keys are on the table.');
    await flush();
    a.ctx.host.status('Reply ready. Preparing speech…', 'thinking');
    a.ctx.host.status('Your answer is on screen. Speech is unavailable.', 'error');
    await flush();
    const fetchFail = {
      bubbleHidden: a.w.document.querySelector('#pwa-home .ah-bubble').hidden,
      bubbleBody: a.w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '',
      speechHidden: a.w.document.querySelector('#pwa-home .ah-speech-status')?.hidden ?? true,
      speechText: a.w.document.querySelector('#pwa-home .ah-speech-status')?.textContent?.trim() || '',
    };

    // 3B: Audio playback failure after a mounted app_card reply
    const b = fresh();
    b.w.PwaCards.register('lists', {
      mount(el) {
        b.ctx.mounts.push('lists');
        const d = b.w.document.createElement('div');
        d.textContent = 'Mounted groceries';
        el.append(d);
        return () => { b.ctx.restores.push('lists'); d.remove(); };
      },
    });
    b.w.PwaHome.open();
    await flush();
    b.w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    b.ctx.host.transcript('Show groceries');
    b.ctx.messages = [
      { id: 'u1', sender_member_id: 'parent', body: 'Show groceries' },
      { id: 'a1', sender_member_id: 'argyle', body: 'Here is your shopping list.',
        card: { kind: 'app_card', card: 'lists', params: {}, title: 'Lists' } },
    ];
    b.ctx.host.reply('Here is your shopping list.');
    await flush();
    b.ctx.host.status('Speaking…', 'speaking');
    b.ctx.host.status('Audio playback failed. Your answer is on screen.', 'error');
    await flush();
    const playFail = {
      hostHidden: b.w.document.querySelector('#pwa-home .ah-card-host').hidden,
      hostText: b.w.document.querySelector('#pwa-home .ah-card-host')?.textContent?.trim() || '',
      beatText: b.w.document.querySelector('#pwa-home .ah-beat-text')?.textContent?.trim() || '',
      restores: b.ctx.restores.slice(),
      bubbleHidden: b.w.document.querySelector('#pwa-home .ah-bubble').hidden,
      speechHidden: b.w.document.querySelector('#pwa-home .ah-speech-status')?.hidden ?? true,
      speechText: b.w.document.querySelector('#pwa-home .ah-speech-status')?.textContent?.trim() || '',
    };

    // 3C: Error before any answer arrived -> replacement bubble, no speech status line
    const c = fresh();
    c.w.PwaHome.open();
    await flush();
    c.w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    c.ctx.host.status('Microphone unavailable.', 'error');
    await flush();
    const noAnswerFail = {
      bubbleHidden: c.w.document.querySelector('#pwa-home .ah-bubble').hidden,
      bubbleBody: c.w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '',
      speechHidden: c.w.document.querySelector('#pwa-home .ah-speech-status')?.hidden ?? true,
    };

    // 3D: Hosted continuation fails before its own answer -> shows error bubble, hides speech status
    const d = fresh();
    d.w.PwaHome.open();
    await flush();
    d.w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    d.ctx.host.transcript('Add to groceries');
    d.ctx.messages = [
      { id: 'u1', sender_member_id: 'parent', body: 'Add to groceries' },
      { id: 'a1', sender_member_id: 'argyle', body: 'What should I add?' },
    ];
    d.ctx.host.reply('What should I add?');
    await flush();
    d.ctx.host.status('', 'idle');
    d.ctx.host.status('Starting microphone…', 'starting');
    const speechHiddenOnStart = d.w.document.querySelector('#pwa-home .ah-speech-status')?.hidden ?? true;
    d.ctx.host.status('Listening…', 'listening');
    d.ctx.host.status('Microphone unavailable.', 'error');
    await flush();
    const continuationFail = {
      speechHiddenOnStart,
      bubbleHidden: d.w.document.querySelector('#pwa-home .ah-bubble').hidden,
      bubbleBody: d.w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '',
      youHidden: d.w.document.querySelector('#pwa-home .ah-you-row').hidden,
      speechHidden: d.w.document.querySelector('#pwa-home .ah-speech-status')?.hidden ?? true,
      speechText: d.w.document.querySelector('#pwa-home .ah-speech-status')?.textContent?.trim() || '',
    };

    // 3E: Hosted continuation gets a reply, then speech fails -> keeps continuation answer + speech status
    const e = fresh();
    e.w.PwaHome.open();
    await flush();
    e.w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    e.ctx.host.transcript('Add to groceries');
    e.ctx.messages = [
      { id: 'u1', sender_member_id: 'parent', body: 'Add to groceries' },
      { id: 'a1', sender_member_id: 'argyle', body: 'What should I add?' },
    ];
    e.ctx.host.reply('What should I add?');
    await flush();
    e.ctx.host.status('', 'idle');
    e.ctx.host.status('Starting microphone…', 'starting');
    e.ctx.host.status('Listening…', 'listening');
    e.ctx.host.transcript('Milk');
    e.ctx.messages = e.ctx.messages.concat([
      { id: 'u2', sender_member_id: 'parent', body: 'Milk' },
      { id: 'a2', sender_member_id: 'argyle', body: 'Added milk to your shopping list.' },
    ]);
    e.ctx.host.reply('Added milk to your shopping list.');
    await flush();
    e.ctx.host.status('Reply ready. Preparing speech…', 'thinking');
    e.ctx.host.status('Your answer is on screen. Speech is unavailable.', 'error');
    await flush();
    const continuationReplySpeechFail = {
      bubbleHidden: e.w.document.querySelector('#pwa-home .ah-bubble').hidden,
      bubbleBody: e.w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '',
      speechHidden: e.w.document.querySelector('#pwa-home .ah-speech-status')?.hidden ?? true,
      speechText: e.w.document.querySelector('#pwa-home .ah-speech-status')?.textContent?.trim() || '',
    };
    // Next continuation starting clears the prior speech status line
    e.ctx.host.status('', 'idle');
    e.ctx.host.status('Starting microphone…', 'starting');
    continuationReplySpeechFail.clearedOnNextStart =
      (e.w.document.querySelector('#pwa-home .ah-speech-status')?.hidden ?? false)
      && (e.w.document.querySelector('#pwa-home .ah-speech-status')?.textContent?.trim() || '') === '';

    // 3F: Continuation starting immediately after reply (before pull resolves) does not leak prior reply
    const f = fresh();
    f.w.PwaHome.open();
    await flush();
    f.w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    f.ctx.messages = [
      { id: 'u1', sender_member_id: 'parent', body: 'Add to groceries' },
      { id: 'a1', sender_member_id: 'argyle', body: 'What should I add?' },
    ];
    f.ctx.host.reply('What should I add?');
    f.ctx.host.status('', 'idle');
    f.ctx.host.status('Starting microphone…', 'starting');
    f.ctx.host.status('Listening…', 'listening');
    await flush();
    const modeWhileListening = f.w.document.getElementById('pwa-home').dataset.mode;
    f.ctx.host.status('Microphone unavailable.', 'error');
    await flush();
    const continuationRaceFail = {
      modeWhileListening,
      bubbleHidden: f.w.document.querySelector('#pwa-home .ah-bubble').hidden,
      bubbleBody: f.w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '',
      speechHidden: f.w.document.querySelector('#pwa-home .ah-speech-status')?.hidden ?? true,
    };
    // A late channel event after the unanswered error must not bring the previous reply back.
    f.w.PwaHome.onStream('dm_argyle');
    await flush();
    continuationRaceFail.bodyAfterStream =
      f.w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '';

    return {
      fetchFail, playFail, noAnswerFail,
      continuationFail, continuationReplySpeechFail, continuationRaceFail,
      errors: a.ctx.errors.concat(b.ctx.errors, c.ctx.errors, d.ctx.errors, e.ctx.errors, f.ctx.errors),
    };
  },

  async available_chores_opens_household_open_segment() {
    const chores = [
      { id: 'c1', title: 'Dishes', state: 'claimed', claimed_by: 'parent', claimed_by_name: 'Avery' },
      { id: 'c2', title: 'Take out trash', state: 'open' },
      { id: 'c3', title: 'Sweep porch', state: 'done', claimed_by: 'kid', claimed_by_name: 'Pip' },
    ];
    const { w, ctx } = fresh({ realHousehold: true, chores });
    w.PwaHome.open();
    await flush();
    w.PwaHome.ask('available chores');
    await flush();
    const openBtn = w.document.querySelector('#pwa-home .ah-card-host .ah-bubble-link');
    openBtn.click();
    await flush();
    const activeBody = w.document.querySelector('#pwa-stack .pwa-screen-body');
    const openSegBtn = activeBody?.querySelector('.pwa-seg-item[data-segment="open"]');
    const mineSegBtn = activeBody?.querySelector('.pwa-seg-item[data-segment="mine"]');
    const availableRes = {
      screen: activeBody?.dataset.houseScreen || '',
      segment: activeBody?.dataset.houseSegment || '',
      openActive: !!(openSegBtn && openSegBtn.classList.contains('on') && openSegBtn.getAttribute('aria-pressed') === 'true'),
      mineActive: !!(mineSegBtn && mineSegBtn.classList.contains('on')),
    };

    // Verify "chores" still opens "mine" and "chores to check" opens "check"
    w.PwaHome.open();
    await flush();
    w.PwaHome.ask('chores');
    await flush();
    w.document.querySelector('#pwa-home .ah-card-host .ah-bubble-link').click();
    await flush();
    const mineSegment = w.document.querySelector('#pwa-stack .pwa-screen-body')?.dataset.houseSegment || '';

    w.PwaHome.open();
    await flush();
    w.PwaHome.ask('chores to check');
    await flush();
    w.document.querySelector('#pwa-home .ah-card-host .ah-bubble-link').click();
    await flush();
    const checkSegment = w.document.querySelector('#pwa-stack .pwa-screen-body')?.dataset.houseSegment || '';

    return { availableRes, mineSegment, checkSegment, errors: ctx.errors };
  },

  async waiting_recheck_resume_merge_and_coalesce() {
    const {w, ctx} = fresh();
    const line = () => w.document.querySelector('.ah-greeting-line').textContent;
    const opens = () => ctx.calls.filter(c=>c.url==='ingress/api/me/argyle_home/open').length;
    await w.PwaHome.recheckWaiting({force:true});
    const closedReads = opens();
    w.PwaHome.open(); await flush();
    let needsRefreshes = 0, finishNeeds;
    w.pwaRefreshMissionNeeds = () => { needsRefreshes++; return new Promise(r=>{finishNeeds=r;}); };
    ctx.readyBoards = [{project_id:'p',board_id:'first',title:'First search'}];
    let settled = false;
    const first = w.PwaHome.recheckWaiting().then(()=>{settled=true;});
    await flush();
    const parallel = line().includes('First search') && needsRefreshes === 1 && !settled;
    finishNeeds(); await first;
    await w.PwaHome.recheckWaiting();
    const unforcedReads = opens() - 1;
    w.pwaRefreshMissionNeeds = () => { throw new Error('offline'); };
    await w.PwaHome.recheckWaiting({force:true});
    const merge = line();
    ctx.readyBoards = [{project_id:'p',board_id:'second',title:'Second search'},
      {project_id:'p',board_id:'first',title:'First search updated'}];
    await w.PwaHome.recheckWaiting({force:true});
    const newest = line();
    w.document.querySelector('.ah-runner-hint').click();
    const deduped = w.document.querySelectorAll('.ah-dots i').length;
    const before = opens();
    ctx.deferHome = true;
    const active = w.PwaHome.recheckWaiting({force:true}); await flush();
    const skipped = w.PwaHome.recheckWaiting();
    const extra = w.PwaHome.recheckWaiting({force:true});
    const extraAgain = w.PwaHome.recheckWaiting({force:true});
    const inFlight = opens() - before;
    ctx.homeWaiters.shift()(); await flush();
    const trailing = opens() - before;
    ctx.deferHome = false;
    ctx.homeWaiters.shift()();
    await Promise.all([active,skipped,extra,extraAgain]);
    const initial = fresh({readyBoards:[{project_id:'p',board_id:'initial',title:'Initial search'}]});
    initial.w.PwaHome.open(); await flush();
    await initial.w.PwaHome.recheckWaiting({force:true});
    const initialMerge=initial.w.document.querySelector('.ah-greeting-line').textContent;
    const kid = fresh({role:'child'});
    await kid.w.PwaHome.recheckWaiting({force:true});
    return {closedReads,parallel,unforcedReads,merge,newest,deduped,inFlight,trailing,
      finalReads:opens()-before,initialMerge,kidReads:kid.ctx.calls.length,errors:ctx.errors.concat(initial.ctx.errors,kid.ctx.errors)};
  },

  async waiting_recheck_defers_until_rest() {
    const results = [];
    for (const busy of ['answer','typing','sheet','brief-sheet','listening']) {
      const opts = {needs:[]};
      const {w,ctx} = fresh(opts);
      w.PwaCards.register('day', {
        summary(host) { const el=w.document.createElement('div'); el.textContent='Day summary'; host.append(el); return ()=>el.remove(); },
        mount(host) { const el=w.document.createElement('div'); el.textContent='Day details'; host.append(el); return ()=>el.remove(); },
      });
      w.PwaHome.open(); await flush();
      const root=w.document.getElementById('pwa-home');
      const host=root.querySelector('.ah-greeting-card-host');
      if (busy === 'answer') w.PwaHome.showCard('lists', {});
      if (busy === 'typing') root.querySelector('.ah-input').focus();
      if (busy.includes('sheet')) { host.firstElementChild.click(); await flush(); }
      if (busy === 'listening') { root.querySelector('.ah-mic-btn').click(); await flush(); }
      const node = busy.includes('sheet') ? root.querySelector('.ah-sheet-body').firstElementChild
        : busy === 'answer' ? root.querySelector('.ah-card-host').firstElementChild : host.firstElementChild;
      const before=host.innerHTML, mode=root.dataset.mode;
      const sheetOpened=busy.includes('sheet') ? !root.querySelector('.ah-sheet-overlay').hidden : true;
      if (busy === 'brief-sheet') {
        opts.needs.push({kind:'mission_ask',title:'Approve the demo plan'});
        w.PwaHome.onBriefUpdated();
      } else {
        ctx.readyBoards=[{project_id:'p',board_id:busy,title:'Demo '+busy}];
        await w.PwaHome.recheckWaiting({force:true});
      }
      const untouched=host.innerHTML===before && root.dataset.mode===mode && node.isConnected;
      if (busy === 'answer') w.PwaHome.dismissCard();
      if (busy === 'typing') { root.querySelector('.ah-input').blur(); await flush(40); }
      if (busy.includes('sheet')) root.querySelector('.ah-sheet-close').click();
      if (busy === 'listening') root.querySelector('.ah-listen-cancel').click();
      await flush();
      results.push({busy,untouched,sheetOpened,line:root.querySelector('.ah-greeting-line').textContent,errors:ctx.errors});
    }
    return {results};
  },

  async waiting_routine_refresh_preserves_greeting() {
    const answer = fresh();
    answer.w.PwaHome.open(); await flush();
    answer.w.PwaHome.showCard('lists', {});
    answer.w.PwaHome.onBriefUpdated();
    answer.w.PwaHome.dismissCard(); await flush();
    const line = w => w.document.querySelector('.ah-greeting-line').textContent;
    const bare = line(answer.w);

    const typing = fresh({needs:[{kind:'mission_ask',title:'Approve the demo plan'}]});
    typing.w.PwaHome.open(); await flush();
    typing.w.document.querySelector('.ah-runner-hint').click();
    const before = line(typing.w);
    const input = typing.w.document.querySelector('.ah-input');
    input.focus();
    typing.w.PwaHome.onBriefUpdated();
    input.blur(); await flush(40);
    const after = line(typing.w);

    // A repeated board id is a routine refresh, too, even during an answer.
    const repeat = fresh({readyBoards:[{project_id:'p',board_id:'same',title:'Demo search'}]});
    repeat.w.PwaHome.open(); await flush();
    repeat.w.PwaHome.showCard('lists', {});
    repeat.ctx.readyBoards = [{project_id:'p',board_id:'same',title:'Demo search updated'}];
    await repeat.w.PwaHome.recheckWaiting({force:true});
    repeat.w.PwaHome.dismissCard(); await flush();
    return {bare,before,after,repeated:line(repeat.w),
      errors:[...answer.ctx.errors,...typing.ctx.errors,...repeat.ctx.errors]};
  },

  async waiting_shell_visibility_runtime() {
    const path = require('path');
    const src = fs.readFileSync(path.join(path.dirname(homePath), '..', 'templates', 'app.html'), 'utf8');
    const block = src.slice(src.indexOf('let evtSource = null;'),
      src.indexOf('</script>', src.indexOf('let evtSource = null;')));
    const handlers = {}, requests = [], streams = [];
    const doc = {hidden:true,visibilityState:'hidden',addEventListener(name,fn) { handlers[name]=fn; }};
    class FakeStream {
      static CLOSED = 2;
      constructor() { this.readyState=1; streams.push(this); }
      close() { this.readyState=FakeStream.CLOSED; }
    }
    const sandbox = {document:doc, EventSource:FakeStream, selectedDriverId:null,
      setInterval() {}, setTimeout() {}, refreshTodaySurfaces() {}, pwaRefreshPlan() {},
      window:{chfAuthUrl:url=>url, PwaHome:{recheckWaiting:opts=>requests.push(!!opts?.force)},
        addEventListener(name,fn) { handlers[name]=fn; }}};
    vm.createContext(sandbox);
    vm.runInContext(block, sandbox);
    vm.runInContext('reanchorIfDayChanged = () => {};', sandbox);
    streams[0].onmessage({data:'waiting'});
    const hiddenRequests = requests.length;
    handlers.visibilitychange();
    const stillHiddenRequests = requests.length;
    doc.hidden=false; doc.visibilityState='visible';
    handlers.visibilitychange();
    handlers.visibilitychange();
    streams.at(-1).readyState=FakeStream.CLOSED;
    handlers.visibilitychange();
    const reconnected = streams.length;
    vm.runInContext('evtSource = null;', sandbox);
    handlers.visibilitychange();
    streams.at(-1).onmessage({data:'waiting'});
    handlers.pageshow({persisted:true});
    return {hiddenRequests,stillHiddenRequests,requests,reconnected,streams:streams.length};
  },

  async waiting_return_greetings() {
    const mission = fresh({needs:[{kind:'mission_ask', title:'Approve the plan for Demo dinner out'},
      {kind:'review',title:'Review something'}]});
    mission.w.PwaHome.open(); await flush();
    const line = w => w.document.querySelector('#pwa-home .ah-greeting-line').textContent;
    const missionLine = line(mission.w);
    const board = fresh({readyBoards:[{project_id:'dinner',board_id:'restaurants',title:'Demo dinner out'}]});
    board.w.PwaCards.register('projects', {mount(host,params) {
      board.ctx.mounts.push({card:'projects',params});
      const el=board.w.document.createElement('div'); el.textContent='Demo dinner out'; host.append(el);
      return ()=>el.remove();
    }});
    board.w.PwaHome.open(); await flush();
    const boardLine = line(board.w);
    const params = board.ctx.mounts.findLast(m=>m.card==='projects')?.params;
    board.w.PwaHome.onBriefUpdated(); await flush();
    const afterRefresh = line(board.w);
    board.w.PwaHome.close(); board.w.PwaHome.open(); await flush();
    return {missionLine, boardLine, afterRefresh, params, secondOpen:line(board.w),
      opens:board.ctx.calls.filter(c=>c.url==='ingress/api/me/argyle_home/open').length,
      extraReads:board.ctx.calls.filter(c=>c.url==='ingress/api/me/kept_cards').length,
      errors:mission.ctx.errors.concat(board.ctx.errors)};
  },

  async greeting_why_rules() {
    const fixedNow = '2026-12-08T14:00:00';
    const now = new Date(fixedNow);
    const rel = mins => new Date(now.getTime() + mins * 60000).toISOString();
    const runWhy = async (opts) => {
      const { w, ctx } = fresh({ ...opts, now: fixedNow });
      w.PwaHome.open();
      await flush();
      return {
        why: w.document.querySelector('#pwa-home .ah-why-text')?.textContent?.trim() || '',
        errors: ctx.errors,
      };
    };
    const underway = await runWhy({
      rows: [{ kind: 'drive', start: rel(-10), end: rel(20), title: 'Soccer drop-off', eventId: 'ev1', state: '', allDay: false }],
    });
    const waiting = await runWhy({
      needs: [{ kind: 'review', title: 'Pip finished Dishes' }],
    });
    const soon = await runWhy({
      rows: [{ kind: 'drive', start: rel(26), end: rel(56), title: 'Moonkite practice', eventId: 'ev2', state: '', allDay: false }],
    });
    const soonNoId = await runWhy({
      rows: [{ kind: 'drive', start: rel(26), end: rel(56), title: 'Swim meet', eventId: '', state: '', allDay: false }],
    });
    const nextEvent = await runWhy({
      rows: [{ kind: 'event', start: rel(40), end: rel(80), title: 'Dentist appointment', state: '', allDay: false }],
    });
    const dayFallback = await runWhy({});
    return {
      underway: underway.why,
      waiting: waiting.why,
      soon: soon.why,
      soonNoId: soonNoId.why,
      nextEvent: nextEvent.why,
      dayFallback: dayFallback.why,
      errors: underway.errors.concat(waiting.errors, soon.errors, soonNoId.errors, nextEvent.errors, dayFallback.errors),
    };
  },

  async ask_context_and_about_line() {
    const { w, ctx } = fresh();
    w.PwaHome.open();
    await flush();
    const aboutBar = () => w.document.querySelector('#pwa-home .ah-about');
    const aboutText = () => w.document.querySelector('#pwa-home .ah-about-text')?.textContent?.trim() || '';
    const clearBtn = () => w.document.querySelector('#pwa-home .ah-about-clear');
    const inputEl = () => w.document.querySelector('#pwa-home .ah-input');
    const lastMsgPost = () => ctx.calls.filter(c => c.method === 'POST' && /\/messages$/.test(c.url)).at(-1);

    // 1. Greeting card counts as on screen; About bar is hidden, placeholder + in-field x carry context
    const onGreeting = {
      barHidden: aboutBar().hidden,
      clearHidden: clearBtn().hidden,
      placeholder: inputEl().placeholder,
      text: aboutText(),
      ariaLabel: clearBtn().getAttribute('aria-label'),
      inComposer: !!clearBtn().closest('.ah-composer'),
    };
    await w.PwaHome.ask('Move that to four');
    await flush();
    const greetingPost = lastMsgPost().body;

    // 2. Catalog card -> placeholder shows card title -> clear with x -> placeholder resets and next ask sends no context
    w.PwaHome.showCard('chores', { segment: 'check' });
    await flush();
    const onChores = {
      barHidden: aboutBar().hidden,
      clearHidden: clearBtn().hidden,
      placeholder: inputEl().placeholder,
      text: aboutText(),
    };
    clearBtn().click();
    await flush();
    const afterClear = {
      barHidden: aboutBar().hidden,
      clearHidden: clearBtn().hidden,
      placeholder: inputEl().placeholder,
    };
    await w.PwaHome.ask('Ask Jordan about it');
    await flush();
    const afterClearPost = lastMsgPost().body;

    // 3. New card brings About placeholder + x back; dismissing clears it and sends no context
    w.PwaHome.showCard('lists', { list_id: 'groceries' });
    await flush();
    const onLists = {
      barHidden: aboutBar().hidden,
      clearHidden: clearBtn().hidden,
      placeholder: inputEl().placeholder,
      text: aboutText(),
    };
    w.PwaHome.dismissCard();
    await flush();
    const afterDismiss = {
      barHidden: aboutBar().hidden,
      clearHidden: clearBtn().hidden,
      placeholder: inputEl().placeholder,
    };
    await w.PwaHome.ask('What else is on?');
    await flush();
    const afterDismissPost = lastMsgPost().body;

    // 4. Built card -> placeholder shows card.header.title and sends built_card context shape
    const built = {
      kind: 'built_card',
      header: { label: 'This week', title: 'Before the moonkite trip', line: 'Two items left.' },
      parts: [{ type: 'note', text: 'Pack rain coats.' }],
      as_of: '2026-12-08T08:12:00',
    };
    w.PwaHome.showBuiltCard(built);
    await flush();
    const onBuilt = {
      barHidden: aboutBar().hidden,
      clearHidden: clearBtn().hidden,
      placeholder: inputEl().placeholder,
      text: aboutText(),
    };
    await w.PwaHome.ask('Add rain boots');
    await flush();
    const builtPost = lastMsgPost().body;

    return {
      onGreeting, greetingPost, onChores, afterClear, afterClearPost,
      onLists, afterDismiss, afterDismissPost, onBuilt, builtPost,
      errors: ctx.errors,
    };
  },

  async offer_button_busy_double_tap_outcome_and_redraw() {
    const { w, ctx } = fresh();
    w.PwaCards.register('drive', {
      mount(el) {
        const d = w.document.createElement('div');
        d.textContent = 'Drive leg stub';
        el.append(d);
        return () => d.remove();
      }
    });
    w.PwaHome.open();
    await flush();
    await w.PwaHome.ask('Can Jordan take practice?');
    await flush();
    const offerObj = {
      label: 'Ask Jordan to cover it?',
      action_type: 'ask_deal',
      summary: 'Ask Jordan to cover practice',
      payload: { event_id: 'ev1' },
    };
    const replyCard = { kind: 'app_card', card: 'drive', params: { event_id: 'ev1' }, title: 'Drive', offer: offerObj };
    ctx.offerCard = replyCard;
    ctx.messages = [
      { id: 'u1', sender_member_id: 'parent', body: 'Can Jordan take practice?' },
      { id: 'a1', sender_member_id: 'argyle', body: 'Jordan looks free at 4.', card: replyCard },
    ];
    w.PwaHome.onStream('dm_argyle');
    await flush();

    const btn = w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-btn');
    const initial = {
      count: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      label: btn ? btn.textContent.trim() : '',
      underBeat: !!(btn && btn.closest('.ah-beat')),
    };

    // Double tap while in flight -> busy state, only ONE POST
    ctx.deferOffer = true;
    btn.click();
    btn.click();
    await flush();
    const whileBusy = {
      disabled: btn.disabled,
      label: btn.textContent.trim(),
      offerPosts: ctx.calls.filter(c => c.url === 'ingress/api/me/card_offer').length,
      postBody: ctx.calls.find(c => c.url === 'ingress/api/me/card_offer')?.body,
    };

    // Resolve -> outcome replaces button
    ctx.deferOffer = false;
    while (ctx.offerWaiters.length) ctx.offerWaiters.shift().resolve();
    await flush();
    const afterDone = {
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
      isDone: !!w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome.is-done'),
    };

    // Stream redraw with stored outcome shows outcome, never button
    ctx.messages = [
      ctx.messages[0],
      Object.assign({}, ctx.messages[1], {
        card: Object.assign({}, replyCard, {
          offer: Object.assign({}, offerObj, { outcome: { status: 'done', message: 'Asked Jordan to cover it.', proposal_id: 'prop-1' } }),
        }),
      }),
    ];
    w.PwaHome.onStream('dm_argyle');
    await flush();
    const afterStreamRedraw = {
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
    };

    // Dismiss and reopen from recent -> still outcome, never button
    w.PwaHome.dismissCard();
    await flush();
    w.document.querySelector('#pwa-home .ah-recent-tile[data-card="drive"]').click();
    await flush();
    const afterRecentReopen = {
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
    };

    // Card drawn with pre-existing pending outcome -> shows waiting tone, never button
    w.PwaHome.showBuiltCard({
      kind: 'built_card',
      header: { label: 'Check', title: 'Ride notes' },
      parts: [{ type: 'note', text: 'Waiting on a reply.' }],
      offer: Object.assign({}, offerObj, { outcome: { status: 'pending', message: 'Waiting on Jordan.' } }),
    }, { messageId: 'a2' });
    await flush();
    const preExistingPending = {
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
      isPending: !!w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome.is-pending'),
    };

    return { initial, whileBusy, afterDone, afterStreamRedraw, afterRecentReopen, preExistingPending, errors: ctx.errors };
  },

  async offer_http_error_and_network_error() {
    const { w, ctx } = fresh();
    w.PwaHome.open();
    await flush();
    const offerObj = {
      label: 'Ask Jordan to cover it?',
      action_type: 'ask_deal',
      summary: 'Ask Jordan',
      payload: { event_id: 'ev1' },
    };

    // 1. Network error -> re-enables button with original label; retry succeeds
    w.PwaHome.showCard('day', { date: 'today' }, { offer: offerObj, messageId: 'm-net' });
    await flush();
    ctx.offerMode = 'network_error';
    const netBtn = w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-btn');
    netBtn.click();
    await flush();
    const afterNetErr = {
      stillButton: !!w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-btn'),
      disabled: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-btn')?.disabled,
      label: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-btn')?.textContent?.trim(),
    };
    ctx.offerMode = 'done';
    w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-btn').click();
    await flush();
    const afterNetRetry = {
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
    };

    // 2. HTTP 403 -> replaces button with plain warning error, re-enables nothing,
    // persists across recent reopen, Messages redraw (even with unchanged server offer),
    // and opening the second surface.
    w.PwaHome.showCard('day', { date: 'today' }, { offer: offerObj, messageId: 'm-403' });
    await flush();
    ctx.offerMode = 'http_403';
    w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-btn').click();
    await flush();
    const after403 = {
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
      hasWarning: !!w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome.is-error.pwa-warning'),
    };

    // Dismiss and reopen from recent -> still no button, warning shown
    w.PwaHome.dismissCard();
    await flush();
    w.document.querySelector('#pwa-home .ah-recent-tile[data-card="day"]').click();
    await flush();
    const after403Recent = {
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
      hasWarning: !!w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome.is-error.pwa-warning'),
    };

    return { afterNetErr, afterNetRetry, after403, after403Recent, errors: ctx.errors };
  },

  async messages_offer_real_script_order_show_and_http_error_persistence() {
    const { w, ctx, vmc } = fresh({ realMessages: true, realScriptOrder: true, argyleHome: true });
    const nowSec = Math.floor(Date.now() / 1000);
    const makeAppMsg = (id, label) => ({
      id,
      sender_member_id: 'argyle',
      ts: nowSec,
      body: 'Jordan can cover.',
      card: {
        kind: 'app_card',
        card: 'day',
        params: { date: 'today' },
        title: 'Your day',
        offer: { label, action_type: 'ask_deal', summary: 'Ask Jordan', payload: { event_id: 'ev1' } },
      },
    });

    // 1. Accept offer in Messages (real script order: inline script ran BEFORE deferred pwa_built_card.js)
    const okMsg = makeAppMsg('msg-real-ok', 'Ask Jordan to cover?');
    ctx.offerCard = JSON.parse(JSON.stringify(okMsg.card));
    ctx.offerMode = 'done';
    w.renderThread([okMsg]);
    await flush();
    w.document.querySelector('#msg-msg-real-ok .ah-offer-btn').click();
    await flush();

    // Tap Show WITHOUT injecting an updated server message -> Argyle home shows outcome, no button
    w.showAppCard(w.document.querySelector('#msg-msg-real-ok [data-app-card]'));
    await flush();
    const showAfterAccept = {
      isOpen: w.PwaHome.isOpen(),
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
    };

    // Redraw Messages from cached threadMessages -> still no button
    new vm.Script('renderThread(threadMessages);').runInContext(vmc);
    await flush();
    const redrawAfterAccept = {
      buttons: w.document.querySelectorAll('#msg-msg-real-ok .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#msg-msg-real-ok .ah-offer-outcome')?.textContent?.trim() || '',
    };

    // 2. HTTP 403 in Messages -> Messages redraw (cached AND unchanged server payload) and Show -> no button, warning shown
    const errMsg = makeAppMsg('msg-real-403', 'Ask Jordan to cover?');
    const unchangedServerCopy = JSON.parse(JSON.stringify(errMsg));
    ctx.offerMode = 'http_403';
    w.PwaHome.close('view');
    w.renderThread([errMsg]);
    await flush();
    w.document.querySelector('#msg-msg-real-403 .ah-offer-btn').click();
    await flush();

    // Redraw from cached threadMessages -> no button
    new vm.Script('renderThread(threadMessages);').runInContext(vmc);
    await flush();
    const msg403CachedRedraw = {
      buttons: w.document.querySelectorAll('#msg-msg-real-403 .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#msg-msg-real-403 .ah-offer-outcome')?.textContent?.trim() || '',
      hasWarning: !!w.document.querySelector('#msg-msg-real-403 .ah-offer-outcome.is-error.pwa-warning'),
    };

    // Redraw from unchanged server message (server didn't save outcome on 403) -> still no button
    w.renderThread([JSON.parse(JSON.stringify(unchangedServerCopy))]);
    await flush();
    const msg403ServerRedraw = {
      buttons: w.document.querySelectorAll('#msg-msg-real-403 .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#msg-msg-real-403 .ah-offer-outcome')?.textContent?.trim() || '',
      hasWarning: !!w.document.querySelector('#msg-msg-real-403 .ah-offer-outcome.is-error.pwa-warning'),
    };

    // Tap Show to open second surface (Argyle home) -> no button, warning shown
    w.showAppCard(w.document.querySelector('#msg-msg-real-403 [data-app-card]'));
    await flush();
    const msg403SecondSurface = {
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
      hasWarning: !!w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome.is-error.pwa-warning'),
    };

    // 3. HTTP 403 in Argyle home -> second surface (Messages with unchanged server payload) -> no button, warning shown
    const homeErrMsg = makeAppMsg('msg-home-403', 'Ask Jordan to cover?');
    w.PwaHome.showCard('day', { date: 'today' }, { offer: homeErrMsg.card.offer, messageId: 'msg-home-403' });
    await flush();
    w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-btn').click();
    await flush();
    w.renderThread([JSON.parse(JSON.stringify(homeErrMsg))]);
    await flush();
    const home403ToMessages = {
      buttons: w.document.querySelectorAll('#msg-msg-home-403 .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#msg-msg-home-403 .ah-offer-outcome')?.textContent?.trim() || '',
      hasWarning: !!w.document.querySelector('#msg-msg-home-403 .ah-offer-outcome.is-error.pwa-warning'),
    };

    // 4. built_card offer accepted in Messages (real script order) -> Show without server update -> no button
    const builtMsg = {
      id: 'msg-built-real-ok',
      sender_member_id: 'argyle',
      ts: nowSec + 5,
      body: 'Summary ready.',
      card: {
        kind: 'built_card',
        header: { label: 'Trip', title: 'Moonkite checklist', line: 'Two items left.' },
        parts: [{ type: 'note', text: 'Pack rain coats.' }],
        offer: { label: 'Remind Avery?', action_type: 'add_chore', summary: 'Remind', payload: {} },
      },
    };
    ctx.offerCard = JSON.parse(JSON.stringify(builtMsg.card));
    ctx.offerMode = 'done';
    w.PwaHome.close('view');
    w.renderThread([builtMsg]);
    await flush();
    w.document.querySelector('#msg-msg-built-real-ok .ah-offer-btn').click();
    await flush();
    w.showBuiltMessageCard(w.document.querySelector('#msg-msg-built-real-ok [data-built-card]'));
    await flush();
    const builtShowAfterAccept = {
      isOpen: w.PwaHome.isOpen(),
      buttons: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
    };

    // 5. Verify only ONE POST per 403 message_id (no duplicate POSTs)
    const offerPostIds = ctx.calls.filter(c => c.url === 'ingress/api/me/card_offer').map(c => c.body && c.body.message_id);

    return {
      showAfterAccept, redrawAfterAccept,
      msg403CachedRedraw, msg403ServerRedraw, msg403SecondSurface, home403ToMessages,
      builtShowAfterAccept, offerPostIds,
      errors: ctx.errors,
    };
  },

  async messages_compact_card_offer_and_render_thread_survival() {
    const { w, ctx } = fresh({ realMessages: true, argyleHome: false });
    const nowSec = Math.floor(Date.now() / 1000);
    const appMsg = {
      id: 'msg-app-1',
      sender_member_id: 'argyle',
      ts: nowSec,
      body: 'Here is the drive.',
      card: {
        kind: 'app_card',
        card: 'drive',
        params: { event_id: 'ev1' },
        title: 'Drive',
        offer: { label: 'Ask <Jordan> to cover?', action_type: 'ask_deal', summary: 'Ask', payload: { event_id: 'ev1' } },
      },
    };
    const builtMsg = {
      id: 'msg-built-1',
      sender_member_id: 'argyle',
      ts: nowSec + 1,
      body: 'Here is the summary.',
      card: {
        kind: 'built_card',
        header: { title: 'Trip check' },
        parts: [{ type: 'note', text: 'Two items left.' }],
        offer: {
          label: 'Remind Avery?',
          action_type: 'add_chore',
          summary: 'Remind',
          payload: {},
          outcome: { status: 'done', message: 'Reminder added.' },
        },
      },
    };
    ctx.offerCard = appMsg.card;
    w.renderThread([appMsg, builtMsg]);
    await flush();

    const appBtn = w.document.querySelector('#msg-msg-app-1 .ah-offer-btn');
    const builtOutcome = w.document.querySelector('#msg-msg-built-1 .ah-offer-outcome');
    const beforeTap = {
      appBtnLabel: appBtn ? appBtn.textContent.trim() : '',
      noInjectedTag: !w.document.querySelector('#msg-msg-app-1 jordan'),
      builtBtns: w.document.querySelectorAll('#msg-msg-built-1 .ah-offer-btn').length,
      builtOutcomeText: builtOutcome ? builtOutcome.textContent.trim() : '',
    };

    // Tap the offer button in Messages -> POSTs and shows outcome
    appBtn.click();
    await flush();
    const afterTap = {
      offerPosts: ctx.calls.filter(c => c.url === 'ingress/api/me/card_offer').map(c => c.body),
      appBtns: w.document.querySelectorAll('#msg-msg-app-1 .ah-offer-btn').length,
      appOutcomeText: w.document.querySelector('#msg-msg-app-1 .ah-offer-outcome')?.textContent?.trim() || '',
    };

    // Survive renderThread redraw from server-stored card with outcome
    const updatedAppMsg = Object.assign({}, appMsg, {
      card: Object.assign({}, appMsg.card, {
        offer: Object.assign({}, appMsg.card.offer, {
          outcome: { status: 'done', message: 'Asked Jordan to cover it.', proposal_id: 'prop-1' },
        }),
      }),
    });
    w.renderThread([updatedAppMsg, builtMsg]);
    await flush();
    const afterRedraw = {
      appBtns: w.document.querySelectorAll('#msg-msg-app-1 .ah-offer-btn').length,
      appOutcomeText: w.document.querySelector('#msg-msg-app-1 .ah-offer-outcome')?.textContent?.trim() || '',
      builtBtns: w.document.querySelectorAll('#msg-msg-built-1 .ah-offer-btn').length,
      builtOutcomeText: w.document.querySelector('#msg-msg-built-1 .ah-offer-outcome')?.textContent?.trim() || '',
    };

    return { beforeTap, afterTap, afterRedraw, errors: ctx.errors };
  },

  async notification_landing_on_off_kid_and_unknown() {
    // 1. Argyle home ON -> lands on card, beat label "From a notification", pushed to recent, card params stripped, others & hash kept
    const on = fresh({ url: 'http://localhost/app?view=chores&card=chores&card_segment=check&card_extra=drop&keep=1#sec' });
    on.w.PwaCards.register('chores', {
      mount(el, params) {
        on.ctx.mounts.push({ card: 'chores', params });
        const d = on.w.document.createElement('div');
        d.textContent = 'Chores check stub';
        el.append(d);
        return () => d.remove();
      },
    });
    on.w.PwaHome.sync();
    await flush();
    const onRes = {
      isOpen: on.w.PwaHome.isOpen(),
      mode: on.w.document.getElementById('pwa-home').dataset.mode,
      activeCard: on.w.document.getElementById('pwa-home').dataset.activeCard,
      beatLabel: on.w.document.querySelector('#pwa-home .ah-beat-label')?.textContent?.trim() || '',
      aboutText: on.w.document.querySelector('#pwa-home .ah-about-text')?.textContent?.trim() || '',
      mounts: on.ctx.mounts,
      recentCards: on.w.PwaHome.recent().map(r => ({ card: r.card, params: r.params })),
      search: on.w.location.search,
      hash: on.w.location.hash,
      pwaHomeState: !!(on.w.history.state && on.w.history.state.pwaHome),
    };

    // 2. Argyle home OFF -> ignored, URL untouched
    const off = fresh({ argyleHome: false, url: 'http://localhost/app?view=chores&card=chores&card_segment=check#sec' });
    off.w.PwaHome.sync();
    await flush();
    const offRes = {
      isOpen: off.w.PwaHome.isOpen(),
      search: off.w.location.search,
      hash: off.w.location.hash,
    };

    // 3. Kid -> ignored, URL untouched
    const kid = fresh({ role: 'child', memberId: 'kid', argyleHome: true, url: 'http://localhost/app?card=day&card_date=today' });
    kid.w.PwaHome.sync();
    await flush();
    const kidRes = {
      isOpen: kid.w.PwaHome.isOpen(),
      search: kid.w.location.search,
    };

    // 4. Unknown card -> ignored, normal greeting, URL untouched
    const unk = fresh({ url: 'http://localhost/app?card=not_a_card&keep=2' });
    unk.w.PwaHome.sync();
    await flush();
    const unkRes = {
      isOpen: unk.w.PwaHome.isOpen(),
      mode: unk.w.document.getElementById('pwa-home').dataset.mode,
      search: unk.w.location.search,
    };

    return {
      onRes, offRes, kidRes, unkRes,
      errors: on.ctx.errors.concat(off.ctx.errors, kid.ctx.errors, unk.ctx.errors),
    };
  },

  async calm_screen_hidden_defaults_and_asked_faint() {
    const { w, ctx } = fresh();
    w.PwaHome.open();
    await flush();
    const h = sel => !!w.document.querySelector('#pwa-home ' + sel)?.hidden;
    const atRest = {
      date: h('.ah-date'),
      whyRow: h('.ah-why-row'),
      dots: h('.ah-dots'),
      peek: h('.ah-carousel-peek'),
      youRow: h('.ah-you-row'),
      about: h('.ah-about'),
      tray: h('.ah-tray'),
      chips: h('.ah-chips'),
      tiles: h('.ah-tray-tiles'),
      recentView: h('.ah-view-recent'),
    };
    const input = w.document.querySelector('#pwa-home .ah-input');
    input.value = 'Show my lists';
    w.document.querySelector('#pwa-home .ah-composer').dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true }));
    await flush();
    const afterAsk = {
      youRowHidden: h('.ah-you-row'),
      beatLabelHidden: h('.ah-beat-label'),
      faintHidden: h('.ah-asked-faint'),
      faintText: w.document.querySelector('#pwa-home .ah-asked-faint')?.textContent?.trim() || '',
      composerHasAsked: w.document.querySelector('#pwa-home .ah-composer').classList.contains('has-asked'),
    };
    // Typing again clears the faint asked question
    input.value = 'w';
    input.dispatchEvent(new w.Event('input', { bubbles: true }));
    await flush();
    const afterType = {
      faintHidden: h('.ah-asked-faint'),
      composerHasAsked: w.document.querySelector('#pwa-home .ah-composer').classList.contains('has-asked'),
    };
    return { atRest, afterAsk, afterType, errors: ctx.errors };
  },

  async shortcuts_tray_focus_blur_listening_and_tile_tap() {
    const keptCard = {
      kind: 'built_card',
      header: { label: 'Trip', title: 'Moonkite list' },
      parts: [{ type: 'note', text: 'Pack coats.' }],
      sources: [{ tool: 'get_household_tasks', args: {} }],
      as_of: '2026-12-08T09:00:00',
    };
    const { w, ctx } = fresh({ keptCards: [{ id: 'k1', card: keptCard }] });
    w.PwaHome.open();
    await flush();
    const tray = () => w.document.querySelector('#pwa-home .ah-tray');
    const chips = () => w.document.querySelector('#pwa-home .ah-chips');
    const input = () => w.document.querySelector('#pwa-home .ah-input');

    const initialHidden = tray().hidden && chips().hidden;

    // Focus shows tray
    input().focus();
    await flush();
    const onFocusShown = !tray().hidden && !chips().hidden;

    // Chip tap while focused (mousedown -> click) lands and hides tray
    const choresChip = Array.from(w.document.querySelectorAll('#pwa-home .ah-chip'))
      .find(b => b.textContent.trim() === 'Chores');
    choresChip.dispatchEvent(new w.MouseEvent('mousedown', { button: 0, bubbles: true, cancelable: true }));
    choresChip.click();
    await flush(50);
    const afterChipTap = {
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
      trayHidden: tray().hidden,
    };

    // Focus again -> blur hides tray
    input().focus();
    await flush();
    const refocusedShown = !tray().hidden;
    input().blur();
    await flush(60);
    const afterBlurHidden = tray().hidden && chips().hidden;

    // Open lists then dismiss -> kept tile first (with ah-kept-tile), then lastDismissed (lists), then earlier recent (chores)
    w.PwaHome.showCard('lists', {});
    await flush();
    w.PwaHome.dismissCard();
    await flush();
    input().focus();
    await flush();
    const tileOrder = Array.from(w.document.querySelectorAll('#pwa-home .ah-tray-tiles .ah-recent-tile')).map(t => ({
      card: t.dataset.card,
      kept: t.classList.contains('ah-kept-tile'),
      keptId: t.dataset.keptId || '',
    }));

    // Listening mode shows tray; tapping a tile cancels talk then opens that card
    w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    const duringListen = {
      mode: w.document.getElementById('pwa-home').dataset.mode,
      trayHidden: tray().hidden,
      chipsHidden: chips().hidden,
    };
    const stopsBefore = ctx.stops.length;
    w.document.querySelector('#pwa-home .ah-recent-tile[data-card="chores"]').click();
    await flush();
    const afterListenTile = {
      stopsAdded: ctx.stops.length - stopsBefore,
      mode: w.document.getElementById('pwa-home').dataset.mode,
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
      trayHidden: tray().hidden,
    };

    // Start listening again, Cancel -> hides tray and does NOT enter recent view
    w.document.querySelector('#pwa-home .ah-mic-btn').click();
    await flush();
    w.document.querySelector('#pwa-home .ah-listen-cancel').click();
    await flush();
    const afterListenCancel = {
      mode: w.document.getElementById('pwa-home').dataset.mode,
      trayHidden: tray().hidden,
    };

    return {
      initialHidden, onFocusShown, afterChipTap, refocusedShown, afterBlurHidden,
      tileOrder, duringListen, afterListenTile, afterListenCancel, errors: ctx.errors,
    };
  },

  async dismiss_swipe_down_next_candidate_and_bare() {
    const fixedNow = '2026-12-08T14:00:00';
    const now = new Date(fixedNow);
    const soonStart = new Date(now.getTime() + 35 * 60000).toISOString();
    const soonEnd = new Date(now.getTime() + 65 * 60000).toISOString();
    const { w, ctx } = fresh({
      now: fixedNow,
      needs: [{ kind: 'review', title: 'Pip finished Dishes' }],
      rows: [{ kind: 'drive', start: soonStart, end: soonEnd, title: 'Moonkite practice', eventId: 'ev1', state: '', allDay: false }],
    });
    w.PwaHome.open();
    await flush();
    const firstCard = w.document.getElementById('pwa-home').dataset.activeCard;

    // Diagonal swipe (|dy| <= 2|dx|) must NOT dismiss
    const carousel = w.document.querySelector('#pwa-home .ah-carousel');
    touch(w, carousel, 'touchstart', 180, 300);
    touch(w, carousel, 'touchend', 230, 380);
    await flush();
    const afterDiagonal = w.document.getElementById('pwa-home').dataset.activeCard;

    // Swipe down (dy >= 65 and |dy| > 2|dx|) on greeting card -> next candidate takes its place
    touch(w, carousel, 'touchstart', 180, 300);
    touch(w, carousel, 'touchend', 185, 390);
    await flush();
    const afterFirstDismiss = {
      mode: w.document.getElementById('pwa-home').dataset.mode,
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
      firstTile: w.document.querySelector('#pwa-home .ah-tray-tiles .ah-recent-tile')?.dataset.card || '',
    };

    // Dismiss remaining greeting candidates until bare (never recent view)
    for (let i = 0; i < 4 && w.document.getElementById('pwa-home').dataset.activeCard; i++) {
      touch(w, carousel, 'touchstart', 180, 300);
      touch(w, carousel, 'touchend', 182, 390);
      await flush();
    }
    const bareState = {
      mode: w.document.getElementById('pwa-home').dataset.mode,
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
      carouselHidden: carousel.hidden,
      line: w.document.querySelector('#pwa-home .ah-greeting-line')?.textContent?.trim() || '',
      recentViewHidden: !!w.document.querySelector('#pwa-home .ah-view-recent')?.hidden,
    };

    // Answer card: swipe down dismisses to bare and puts dismissed card first in tray strip
    w.PwaHome.showCard('lists', {});
    await flush();
    const host = w.document.querySelector('#pwa-home .ah-card-host');
    touch(w, host, 'touchstart', 180, 300);
    touch(w, host, 'touchend', 184, 385);
    await flush();
    const afterAnswerDown = {
      mode: w.document.getElementById('pwa-home').dataset.mode,
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
      firstTile: w.document.querySelector('#pwa-home .ah-tray-tiles .ah-recent-tile')?.dataset.card || '',
    };

    // Answer card: sideways swipe still dismisses
    w.PwaHome.showCard('chores', {});
    await flush();
    touch(w, host, 'touchstart', 280, 300);
    touch(w, host, 'touchend', 190, 305);
    await flush();
    const afterAnswerSide = {
      mode: w.document.getElementById('pwa-home').dataset.mode,
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
      firstTile: w.document.querySelector('#pwa-home .ah-tray-tiles .ah-recent-tile')?.dataset.card || '',
    };

    return {
      firstCard, afterDiagonal, afterFirstDismiss, bareState, afterAnswerDown, afterAnswerSide,
      errors: ctx.errors,
    };
  },

  async down_swipe_respects_card_scroll_position() {
    const results = [];
    for (const mode of ['greeting', 'answer']) {
      for (const [where, startTop, endTop, sideways] of [
        ['view', 120, 120], ['view', 0, 0], ['view', 120, 0], ['view', 0, 120],
        ['host', 120, 120], ['listener', 120, 120], ['root', 120, 120],
        ['nested', 0, 0], ['view', 120, 120, true],
      ]) {
        const fixedNow = '2026-12-08T14:00:00';
        const now = new Date(fixedNow).getTime();
        const { w, ctx } = fresh({
          now: fixedNow,
          needs: [{ kind: 'review', title: 'A chore needs review' }],
          rows: [{ kind: 'drive', start: new Date(now + 35 * 60000).toISOString(),
            end: new Date(now + 65 * 60000).toISOString(), title: 'Practice', eventId: 'ev1', allDay: false }],
        });
        w.PwaHome.open(); await flush();
        if (mode === 'answer') { w.PwaHome.showCard('lists', {}); await flush(); }
        const root = w.document.getElementById('pwa-home');
        const host = root.querySelector(mode === 'greeting' ? '.ah-greeting-card-host' : '.ah-card-host');
        const listener = mode === 'greeting' ? root.querySelector('.ah-carousel') : host;
        const view = root.querySelector('.ah-view-' + mode);
        const inner = w.document.createElement('div');
        const target = w.document.createElement('span');
        inner.append(target); host.append(inner);
        const scroller = { view, host, listener, root, nested: inner }[where];
        scrollBox(scroller, startTop);
        // The nearest scroller wins, even when an outer scroller is away from the top.
        if (where === 'nested') scrollBox(view, 120);
        const before = root.dataset.activeCard;
        touch(w, target, 'touchstart', 200, 300);
        scroller.scrollTop = endTop;
        touch(w, target, 'touchend', sideways ? 100 : 202, sideways ? 302 : 400);
        await flush();
        results.push({ mode, where, startTop, endTop, sideways: !!sideways,
          before, after: root.dataset.activeCard || '', afterMode: root.dataset.mode, errors: ctx.errors });
      }
    }
    return { results };
  },

  async down_swipe_respects_sheet_scroll_position() {
    const results = [];
    for (const [where, startTop, endTop] of [
      ['body', 120, 120], ['body', 0, 0], ['body', 120, 0], ['body', 0, 120],
      ['nested', 120, 120],
    ]) {
      const { w, ctx } = fresh();
      w.PwaCards.register('lists', {
        summary(host) {
          const card = w.document.createElement('div');
          card.textContent = 'Shopping summary'; host.append(card);
          return () => card.remove();
        },
        mount(host) {
          const card = w.document.createElement('div');
          card.innerHTML = '<span>All shopping items</span>'; host.append(card);
          return () => card.remove();
        },
      });
      w.PwaHome.open(); await flush();
      const root = w.document.getElementById('pwa-home');
      const host = root.querySelector('.ah-card-host');
      Object.defineProperty(host, 'clientHeight', { configurable: true, value: 200 });
      Object.defineProperty(host, 'scrollHeight', { configurable: true, value: 600 });
      w.PwaHome.showCard('lists', {}); await flush();
      host.firstElementChild.click(); await flush();
      const overlay = root.querySelector('.ah-sheet-overlay');
      const body = root.querySelector('.ah-sheet-body');
      const scroller = where === 'body' ? body : body.firstElementChild;
      scrollBox(scroller, startTop);
      const opened = !overlay.hidden;
      const target = body.querySelector('span');
      touch(w, target, 'touchstart', 200, 300);
      scroller.scrollTop = endTop;
      touch(w, target, 'touchend', 202, 400);
      await flush(50);
      results.push({ where, startTop, endTop, opened, closed: overlay.hidden, errors: ctx.errors });
    }
    return { results };
  },

  async summary_clip_sheet_moves_same_node_and_short_card_no_sheet() {
    const { w, ctx } = fresh();
    let innerClicks = 0;
    let summaryEl = null;
    let fullEl = null;
    let summaryRestores = 0;
    let fullRestores = 0;
    w.PwaCards.register('tasks', {
      mount(host) {
        const card = w.document.createElement('div');
        card.className = 'stub-tall-nosummary';
        card.textContent = 'Natural height card';
        host.append(card);
        return () => card.remove();
      },
    });
    w.PwaCards.register('lists', {
      summary(host) {
        const card = w.document.createElement('div');
        card.className = 'stub-card-node';
        const body = w.document.createElement('div');
        body.className = 'stub-non-interactive';
        body.textContent = 'Shopping items summary';
        const btn = w.document.createElement('button');
        btn.type = 'button';
        btn.className = 'stub-inner-btn';
        btn.textContent = 'Add item';
        btn.addEventListener('click', () => { innerClicks += 1; });
        card.append(body, btn);
        host.append(card);
        summaryEl = card;
        return () => { summaryRestores += 1; card.remove(); };
      },
      mount(host) {
        const card = w.document.createElement('div');
        card.className = 'stub-lists-full';
        card.textContent = 'All shopping items';
        host.append(card);
        fullEl = card;
        return () => { fullRestores += 1; card.remove(); };
      },
    });
    w.PwaHome.open();
    await flush();

    const host = w.document.querySelector('#pwa-home .ah-card-host');
    const overlay = w.document.querySelector('#pwa-home .ah-sheet-overlay');
    const sheetBody = w.document.querySelector('#pwa-home .ah-sheet-body');
    const sheetEl = w.document.querySelector('#pwa-home .ah-sheet');
    Object.defineProperty(host, 'clientHeight', { configurable: true, get: () => 270 });
    Object.defineProperty(host, 'scrollHeight', { configurable: true, get: () => 540 });

    // 1. Tall card WITHOUT summary -> never clipped, tapping opens nothing
    w.PwaHome.showCard('tasks', {});
    await flush();
    host.querySelector('.stub-tall-nosummary').click();
    await flush();
    const shortCardSheetHidden = overlay.hidden && !host.classList.contains('is-clipped');

    // 2. Card WITH summary -> interactive control works without opening sheet
    w.PwaHome.showCard('lists', {});
    await flush();
    summaryEl.querySelector('.stub-inner-btn').click();
    await flush();
    const interactiveResult = { innerClicks, sheetHidden: overlay.hidden };

    // 3. Summary card -> tapping non-interactive part swaps summary for full surface in sheet
    summaryEl.querySelector('.stub-non-interactive').click();
    await flush();
    const openedSheet = {
      sheetHidden: overlay.hidden,
      fullInSheet: sheetBody.firstElementChild === fullEl,
      summaryRestored: summaryRestores === 1,
      hostEmpty: host.childElementCount === 0,
      sheetTitle: w.document.querySelector('#pwa-home .ah-sheet-title')?.textContent?.trim() || '',
    };

    // 4. Close via x unmounts full and restores summary back into host
    w.document.querySelector('#pwa-home .ah-sheet-close').click();
    await flush(50);
    const closedByX = {
      sheetHidden: overlay.hidden,
      summaryReturned: host.firstElementChild === summaryEl && fullRestores === 1,
      sheetEmpty: sheetBody.childElementCount === 0,
    };

    // 5. Reopen and close via swipe down
    summaryEl.querySelector('.stub-non-interactive').click();
    await flush();
    const reopenedForSwipe = !overlay.hidden && sheetBody.firstElementChild === fullEl;
    touch(w, sheetEl, 'touchstart', 180, 260);
    touch(w, sheetEl, 'touchend', 182, 360);
    await flush(50);
    const closedBySwipe = {
      sheetHidden: overlay.hidden,
      summaryReturned: host.firstElementChild === summaryEl && summaryRestores === 2 && fullRestores === 2,
    };

    // 6. Reopen and close via hardware Back (history.back())
    summaryEl.querySelector('.stub-non-interactive').click();
    await flush();
    const reopenedForBack = !overlay.hidden && sheetBody.firstElementChild === fullEl;
    const p = nextPop(w);
    w.history.back();
    await p;
    await flush();
    const closedByBack = {
      sheetHidden: overlay.hidden,
      summaryReturned: host.firstElementChild === summaryEl && summaryRestores === 3 && fullRestores === 3,
    };

    return {
      shortCardSheetHidden, interactiveResult, openedSheet, closedByX,
      reopenedForSwipe, closedBySwipe, reopenedForBack, closedByBack,
      errors: ctx.errors,
    };
  },

  async offer_suggestion_see_link_opens_sheet_and_outcome_replaces() {
    const { w, ctx } = fresh();
    let mountedEl = null;
    w.PwaCards.register('drive', {
      mount(el) {
        const d = w.document.createElement('div');
        d.className = 'stub-offer-drive';
        d.textContent = 'Drive details';
        el.append(d);
        mountedEl = d;
        return () => d.remove();
      },
    });
    w.PwaHome.open();
    await flush();
    const offerObj = {
      label: 'Ask Jordan to cover it?',
      action_type: 'ask_deal',
      summary: 'Ask Jordan to cover practice',
      payload: { event_id: 'ev1' },
    };
    ctx.offerCard = { kind: 'app_card', card: 'drive', params: { event_id: 'ev1' }, title: 'Drive', offer: offerObj };
    w.PwaHome.showCard('drive', { event_id: 'ev1' }, {
      beatText: 'Jordan looks free at 4.',
      offer: offerObj,
      messageId: 'offer-sug-1',
    });
    await flush();

    const host = w.document.querySelector('#pwa-home .ah-card-host');
    const seeLink = w.document.querySelector('#pwa-home .ah-see-card-link');
    const overlay = w.document.querySelector('#pwa-home .ah-sheet-overlay');
    const sheetBody = w.document.querySelector('#pwa-home .ah-sheet-body');

    const suggestionState = {
      hasOfferBtn: !!w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-btn'),
      seeLinkHidden: seeLink.hidden,
      seeLinkText: seeLink.textContent.trim(),
      cardHostHidden: host.hidden,
    };

    // Tapping see <title> > opens the bottom sheet with the mounted card node
    seeLink.click();
    await flush();
    const sheetOpened = {
      overlayHidden: overlay.hidden,
      sameNodeInSheet: sheetBody.firstElementChild === mountedEl,
    };
    w.document.querySelector('#pwa-home .ah-sheet-close').click();
    await flush(50);
    const sheetClosed = {
      overlayHidden: overlay.hidden,
      sameNodeReturned: host.firstElementChild === mountedEl,
      cardHostStillHidden: host.hidden,
    };

    // Tapping the offer button resolves to outcome -> button replaced, see-link hidden, card host shown
    w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-btn').click();
    await flush();
    const afterOutcome = {
      offerBtns: w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
      seeLinkHidden: seeLink.hidden,
      cardHostHidden: host.hidden,
    };

    return { suggestionState, sheetOpened, sheetClosed, afterOutcome, errors: ctx.errors };
  },

  async carried_nits_track_offer_early_return_and_remote_error_no_refresh() {
    // 1. trackMessageOffer returns early when offer.outcome already exists or messageId is empty
    const a = fresh();
    a.w.PwaHome.open();
    await flush();
    const resolvedOffer = {
      label: 'Ask Jordan?',
      action_type: 'ask_deal',
      summary: 'Ask Jordan',
      payload: { event_id: 'ev1' },
      outcome: { status: 'done', message: 'Already done.' },
    };
    a.w.PwaHome.showCard('drive', { event_id: 'ev1' }, { offer: resolvedOffer, messageId: 'm-resolved' });
    await flush();
    const dmCallsAfterResolved = a.ctx.calls.filter(c => c.url === 'ingress/api/channels/dm').length;

    const pendingOffer = {
      label: 'Ask Jordan?',
      action_type: 'ask_deal',
      summary: 'Ask Jordan',
      payload: { event_id: 'ev1' },
    };
    a.w.PwaHome.showCard('drive', { event_id: 'ev1' }, { offer: pendingOffer, messageId: '' });
    await flush();
    const dmCallsAfterEmptyId = a.ctx.calls.filter(c => c.url === 'ingress/api/channels/dm').length;

    // 2. Remote error outcome does NOT refresh today surfaces
    const b = fresh();
    b.w.PwaHome.open();
    await flush();
    await b.w.PwaHome.ask('Can Jordan cover?');
    const card = { kind: 'app_card', card: 'drive', params: { event_id: 'ev1' }, offer: pendingOffer };
    b.ctx.messages = [
      { id: 'u1', sender_member_id: 'parent', body: 'Can Jordan cover?' },
      { id: 'a1', sender_member_id: 'argyle', body: 'Jordan looks free.', card },
    ];
    await b.w.PwaHome.onStream('dm_argyle');
    await flush();
    // Reopen from recent so dmTurn is retired and reconciliation path runs on stream event
    b.w.PwaHome.dismissCard();
    b.w.document.querySelector('#pwa-home .ah-recent-tile[data-card="drive"]').click();
    await flush();
    const refreshBefore = b.ctx.refreshes;
    b.ctx.messages[1] = {
      ...b.ctx.messages[1],
      card: {
        ...card,
        offer: { ...pendingOffer, outcome: { status: 'error', message: 'Jordan is busy.' } },
      },
    };
    await b.w.PwaHome.onStream('dm_argyle');
    await flush();
    const remoteError = {
      refreshDelta: b.ctx.refreshes - refreshBefore,
      buttons: b.w.document.querySelectorAll('#pwa-home .ah-beat-offer .ah-offer-btn').length,
      outcomeText: b.w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome')?.textContent?.trim() || '',
      isError: !!b.w.document.querySelector('#pwa-home .ah-beat-offer .ah-offer-outcome.is-error'),
    };

    return {
      dmCallsAfterResolved, dmCallsAfterEmptyId, remoteError,
      errors: a.ctx.errors.concat(b.ctx.errors),
    };
  },

  async visual_viewport_keyboard_inset_focus_blur_noise_and_missing() {
    // 1. Stubbed visualViewport (EventTarget with height/offsetTop)
    const a = fresh();
    let vvHeight = 844;
    let vvOffsetTop = 0;
    let addCount = 0;
    let removeCount = 0;
    const vv = new a.w.EventTarget();
    Object.defineProperty(vv, 'height', { configurable: true, get: () => vvHeight });
    Object.defineProperty(vv, 'offsetTop', { configurable: true, get: () => vvOffsetTop });
    const origAdd = vv.addEventListener.bind(vv);
    const origRem = vv.removeEventListener.bind(vv);
    vv.addEventListener = (...args) => { addCount += 1; return origAdd(...args); };
    vv.removeEventListener = (...args) => { removeCount += 1; return origRem(...args); };
    Object.defineProperty(a.w, 'innerHeight', { configurable: true, get: () => 844 });
    Object.defineProperty(a.w, 'visualViewport', { configurable: true, value: vv });
    a.w.requestAnimationFrame = fn => { fn(0); return 1; };
    a.w.cancelAnimationFrame = () => {};

    a.w.PwaHome.open();
    await flush();
    const home = a.w.document.getElementById('pwa-home');
    const input = a.w.document.querySelector('#pwa-home .ah-input');

    // Toolbar noise (< 80px) while focused stays 0px and no class
    input.focus();
    vvHeight = 780;
    vv.dispatchEvent(new a.w.Event('resize'));
    await flush();
    const afterNoise = {
      kb: home.style.getPropertyValue('--ah-kb').trim(),
      hasClass: home.classList.contains('ah-kb-open'),
    };

    // 300px keyboard while focused -> 300px and .ah-kb-open
    vvHeight = 544;
    vvOffsetTop = 0;
    vv.dispatchEvent(new a.w.Event('resize'));
    await flush();
    const withKeyboard = {
      kb: home.style.getPropertyValue('--ah-kb').trim(),
      hasClass: home.classList.contains('ah-kb-open'),
    };

    // scroll event with offsetTop adjusts kb too
    vvHeight = 524;
    vvOffsetTop = 20;
    vv.dispatchEvent(new a.w.Event('scroll'));
    await flush();
    const withScrollOffset = {
      kb: home.style.getPropertyValue('--ah-kb').trim(),
      hasClass: home.classList.contains('ah-kb-open'),
    };

    // Blur -> 0px and class gone
    input.blur();
    await flush(40);
    const afterBlur = {
      kb: home.style.getPropertyValue('--ah-kb').trim(),
      hasClass: home.classList.contains('ah-kb-open'),
    };

    // Close removes listeners
    a.w.PwaHome.close('test');
    const listenerBalance = { addCount, removeCount };

    // 2. Missing visualViewport -> no throw on open, focus, blur, close
    const b = fresh();
    Object.defineProperty(b.w, 'visualViewport', { configurable: true, value: undefined });
    b.w.PwaHome.open();
    await flush();
    const bHome = b.w.document.getElementById('pwa-home');
    const bInput = b.w.document.querySelector('#pwa-home .ah-input');
    bInput.focus();
    await flush();
    const missingFocused = {
      kb: bHome.style.getPropertyValue('--ah-kb').trim(),
      hasClass: bHome.classList.contains('ah-kb-open'),
    };
    bInput.blur();
    await flush(40);
    b.w.PwaHome.close('test');

    return {
      afterNoise, withKeyboard, withScrollOffset, afterBlur, listenerBalance, missingFocused,
      errors: a.ctx.errors.concat(b.ctx.errors),
    };
  },

  async sheet_title_sr_only_when_card_header_repeats_title() {
    const { w, ctx } = fresh();
    w.PwaCards.register('day', {
      summary(host) {
        const s = w.document.createElement('div');
        s.className = 'stub-day-summary';
        s.textContent = 'Compact day';
        host.append(s);
        return () => s.remove();
      },
      mount(host) {
        const sec = w.document.createElement('section');
        sec.className = 'pwa-brief-schedule';
        const h3 = w.document.createElement('h3');
        h3.textContent = 'Your day · 6 things · 8:38 AM – 6:12 PM';
        const body = w.document.createElement('div');
        body.className = 'pwa-brief-day';
        body.textContent = 'Row 1';
        sec.append(h3, body);
        host.append(sec);
        return () => sec.remove();
      },
    });
    w.PwaCards.register('lists', {
      summary(host) {
        const s = w.document.createElement('div');
        s.className = 'stub-lists-summary';
        s.textContent = 'Groceries summary';
        host.append(s);
        return () => s.remove();
      },
      mount(host) {
        const wrap = w.document.createElement('div');
        const h3 = w.document.createElement('h3');
        h3.textContent = 'Groceries';
        wrap.append(h3);
        host.append(wrap);
        return () => wrap.remove();
      },
    });
    w.PwaHome.open();
    await flush();

    const host = w.document.querySelector('#pwa-home .ah-card-host');
    const sheet = w.document.querySelector('#pwa-home .ah-sheet');
    const titleEl = w.document.querySelector('#pwa-home .ah-sheet-title');
    const closeBtn = w.document.querySelector('#pwa-home .ah-sheet-close');

    // Day card starts with "Your day · ..." -> sheet title becomes sr-only, still focused, x stays
    w.PwaHome.showCard('day', { date: 'today' });
    await flush();
    host.querySelector('.stub-day-summary').click();
    await flush();
    const daySheet = {
      titleText: titleEl.textContent.trim(),
      titleSrOnly: titleEl.classList.contains('ah-sr-only'),
      sheetHasSrClass: sheet.classList.contains('has-sr-title'),
      titleFocused: w.document.activeElement === titleEl,
      closeHidden: closeBtn.hidden,
    };
    closeBtn.click();
    await flush(50);
    const afterDayClose = {
      titleSrOnly: titleEl.classList.contains('ah-sr-only'),
      sheetHasSrClass: sheet.classList.contains('has-sr-title'),
    };

    // Lists card starts with "Groceries" (does not repeat "Lists") -> visible title
    w.PwaHome.showCard('lists', {});
    await flush();
    host.querySelector('.stub-lists-summary').click();
    await flush();
    const listsSheet = {
      titleText: titleEl.textContent.trim(),
      titleSrOnly: titleEl.classList.contains('ah-sr-only'),
      sheetHasSrClass: sheet.classList.contains('has-sr-title'),
      titleFocused: w.document.activeElement === titleEl,
    };
    closeBtn.click();
    await flush(50);

    return { daySheet, afterDayClose, listsSheet, errors: ctx.errors };
  },

  async sheet_keeps_live_brief_refresh_and_greeting_sheet_survives_update() {
    // The day card's facts come from the server, so serve the same rows My Day shows.
    const serveDays = (w, src) => {
      const real = w.fetch;
      w.fetch = async (url, ...rest) => {
        if (!/api\/members\/[^/]+\/days\?/.test(String(url))) return real(url, ...rest);
        const rows = [...src.querySelectorAll('.pwa-brief-day [data-kind]')].map(n => ({
          kind: n.dataset.kind, start: n.dataset.start || '', end: n.dataset.end || '', title: n.dataset.title,
          all_day: n.dataset.allDay === '1', place: '', meta: '', event_id: '', leg_id: null, time_label: '',
          state: '', ref: null, names: [],
        }));
        return { ok: true, status: 200, json: async () => ({ days: [{ date: '2026-12-08', rows }] }) };
      };
    };
    // Part A: answer day sheet open -> real PwaCardMounts.render('brief', paint) -> sheet shows new rows
    const a = fresh({ realHousehold: true });
    const srcA = a.w.document.getElementById('myday-content');
    srcA.innerHTML = '<section class="pwa-brief-schedule" data-date="2026-12-08"><h3>Your day · 1 thing</h3>'
      + '<div class="pwa-brief-day"><div data-kind="event" data-start="2026-12-08T23:00:00" data-end="2026-12-08T23:30:00" data-title="Old row">Old row</div></div></section>';
    a.w.pwaRenderBrief = () => {};
    a.w.pwaBriefSelectDate = () => {};
    a.w.formatTime = () => '11:00 PM';
    a.w.pwaNow = () => new Date('2026-12-08T08:00:00');
    a.w.pwaRowsFromDom = el => [...(el?.querySelectorAll('[data-kind]') || [])].map(n => ({
      kind: n.dataset.kind, start: n.dataset.start, end: n.dataset.end, title: n.dataset.title,
      place: '', meta: '', state: '', primary: '', allDay: false,
    }));
    serveDays(a.w, srcA);
    new vm.Script(fs.readFileSync(homePath.replace('pwa_home.js', 'pwa_card_mounts.js'), 'utf8')).runInContext(a.vmc);
    a.w.PwaHome.open();
    await flush();
    a.w.PwaHome.showCard('day', { date: 'today' });
    await flush();
    const hostA = a.w.document.querySelector('#pwa-home .ah-card-host');
    const overlayA = a.w.document.querySelector('#pwa-home .ah-sheet-overlay');
    const sheetBodyA = a.w.document.querySelector('#pwa-home .ah-sheet-body');
    const expandA = hostA.closest('.ah-card-frame').querySelector('.ah-card-expand');
    expandA.click();
    await flush();
    const answerBeforeRefresh = {
      sheetOpen: !overlayA.hidden,
      hasOld: sheetBodyA.textContent.includes('Old row'),
      hostEmpty: hostA.childElementCount === 0,
    };
    a.w.PwaCardMounts.render('brief', () => {
      srcA.innerHTML = '<section class="pwa-brief-schedule" data-date="2026-12-08"><h3>Your day · 2 things</h3>'
        + '<div class="pwa-brief-day"><div data-kind="event" data-start="2026-12-08T23:00:00" data-end="2026-12-08T23:30:00" data-title="Fresh row">Fresh row</div>'
        + '<div data-kind="event" data-start="2026-12-08T23:30:00" data-end="2026-12-08T23:55:00" data-title="Added row">Added row</div></div></section>';
    });
    await flush();
    const answerAfterRefresh = {
      sheetOpen: !overlayA.hidden,
      hasFresh: sheetBodyA.textContent.includes('Fresh row') && sheetBodyA.textContent.includes('Added row'),
      hasOld: sheetBodyA.textContent.includes('Old row'),
      hostEmpty: hostA.childElementCount === 0,
      scheduleCount: a.w.document.querySelectorAll('.pwa-brief-schedule').length,
    };
    a.w.document.querySelector('#pwa-home .ah-sheet-close').click();
    await flush(50);
    const answerAfterClose = {
      sheetHidden: overlayA.hidden,
      sheetEmpty: sheetBodyA.childElementCount === 0,
      hostHasFresh: hostA.textContent.includes('Fresh row') && hostA.textContent.includes('Added row'),
    };
    a.w.PwaCardMounts.render('brief', () => {
      srcA.innerHTML = '<section class="pwa-brief-schedule" data-date="2026-12-08"><h3>Your day · 1 thing</h3>'
        + '<div class="pwa-brief-day"><div data-kind="event" data-start="2026-12-08T23:00:00" data-end="2026-12-08T23:30:00" data-title="Post-close row">Post-close row</div></div></section>';
    });
    await flush();
    const answerRefreshAfterClose = {
      hostHasPostClose: hostA.textContent.includes('Post-close row'),
      sheetEmpty: sheetBodyA.childElementCount === 0,
    };

    // Part B: greeting sheet open -> real PwaCardMounts.render + onBriefUpdated same candidate -> Back -> summary host
    const b = fresh({ realHousehold: true });
    const srcB = b.w.document.getElementById('myday-content');
    srcB.innerHTML = '<section class="pwa-brief-schedule" data-date="2026-12-08"><h3>Your day</h3>'
      + '<div class="pwa-brief-day"><div data-kind="event" data-all-day="1" data-title="Morning row">Morning row</div></div></section>';
    let dynamicNeeds = [];
    b.w.pwaNeedsYou = () => dynamicNeeds;
    b.w.pwaRenderBrief = () => {};
    b.w.pwaBriefSelectDate = () => {};
    b.w.formatTime = () => 'All day';
    b.w.pwaNow = () => new Date('2026-12-08T08:00:00');
    b.w.pwaRowsFromDom = el => [...(el?.querySelectorAll('[data-kind]') || [])].map(n => ({
      kind: n.dataset.kind, start: n.dataset.start || '', end: n.dataset.end || '', title: n.dataset.title,
      place: '', meta: '', state: '', primary: '', allDay: n.dataset.allDay === '1',
    }));
    serveDays(b.w, srcB);
    new vm.Script(fs.readFileSync(homePath.replace('pwa_home.js', 'pwa_card_mounts.js'), 'utf8')).runInContext(b.vmc);
    b.w.PwaHome.open();
    await flush();
    const gHost = b.w.document.querySelector('#pwa-home .ah-greeting-card-host');
    const overlayB = b.w.document.querySelector('#pwa-home .ah-sheet-overlay');
    const sheetBodyB = b.w.document.querySelector('#pwa-home .ah-sheet-body');
    const gExpand = gHost.closest('.ah-card-frame').querySelector('.ah-card-expand');
    gExpand.click();
    await flush();
    const greetingBeforeRefresh = {
      sheetOpen: !overlayB.hidden,
      hasMorning: sheetBodyB.textContent.includes('Morning row'),
      hostEmpty: gHost.childElementCount === 0,
    };
    b.w.PwaCardMounts.render('brief', () => {
      srcB.innerHTML = '<section class="pwa-brief-schedule" data-date="2026-12-08"><h3>Your day</h3>'
        + '<div class="pwa-brief-day"><div data-kind="event" data-all-day="1" data-title="Updated morning">Updated morning</div></div></section>';
      b.w.PwaHome.onBriefUpdated();
    });
    await flush();
    const greetingAfterRenderRefresh = {
      sheetOpen: !overlayB.hidden,
      hasUpdated: sheetBodyB.textContent.includes('Updated morning'),
      hostEmpty: gHost.childElementCount === 0,
      scheduleCount: b.w.document.querySelectorAll('.pwa-brief-schedule').length,
    };
    b.w.PwaHome.onBriefUpdated();
    await flush();
    const greetingAfterDirectUpdate = {
      sheetOpen: !overlayB.hidden,
      hasUpdated: sheetBodyB.textContent.includes('Updated morning'),
      hostEmpty: gHost.childElementCount === 0,
    };
    const popBack = nextPop(b.w);
    b.w.history.back();
    await popBack;
    await flush();
    const greetingAfterBack = {
      sheetHidden: overlayB.hidden,
      sheetEmpty: sheetBodyB.childElementCount === 0,
      hostHasUpdated: gHost.textContent.includes('Updated morning'),
    };
    // Reopen greeting sheet, then change candidate -> sheet stays; after Back the new candidate mounts
    gExpand.click();
    await flush();
    const reopenedBeforeChange = !overlayB.hidden;
    dynamicNeeds = [{ kind: 'review', title: 'Pip finished Dishes' }];
    b.w.PwaCardMounts.render('brief', () => {
      srcB.innerHTML = '<section class="pwa-brief-schedule" data-date="2026-12-08"><h3>Your day</h3>'
        + '<div class="pwa-brief-day"></div></section>'
        + '<section class="pwa-brief-needs"><h3>Needs you</h3><div>Pip finished Dishes</div></section>';
      b.w.PwaHome.onBriefUpdated();
    });
    await flush(50);
    // Piece 4: an open sheet is never yanked; the new candidate waits for Back.
    const sheetKeptOnChange = !overlayB.hidden;
    const popBack2 = nextPop(b.w);
    b.w.history.back();
    await popBack2;
    await flush(50);
    const greetingAfterCandidateChange = {
      reopenedBeforeChange,
      sheetKeptOnChange,
      sheetHidden: overlayB.hidden,
      activeCard: b.w.document.getElementById('pwa-home').dataset.activeCard || '',
      hostHasNeeds: gHost.textContent.includes('Pip finished Dishes'),
    };

    return {
      answerBeforeRefresh, answerAfterRefresh, answerAfterClose, answerRefreshAfterClose,
      greetingBeforeRefresh, greetingAfterRenderRefresh, greetingAfterDirectUpdate,
      greetingAfterBack, greetingAfterCandidateChange,
      errors: a.ctx.errors.concat(b.ctx.errors),
    };
  },

  async clipped_card_keyboard_expand_button_and_focus_return() {
    const { w, ctx } = fresh();
    const cssSrc = fs.readFileSync(homePath.replace('pwa_home.js', 'pwa_shell.css'), 'utf8');
    const style = w.document.createElement('style');
    style.textContent = cssSrc;
    w.document.head.appendChild(style);
    let summaryEl = null;
    let fullEl = null;
    w.PwaCards.register('tasks', {
      mount(host) {
        const card = w.document.createElement('div');
        card.className = 'stub-tasks-full';
        card.textContent = 'Full tasks list';
        host.append(card);
        return () => card.remove();
      },
    });
    w.PwaCards.register('lists', {
      summary(host) {
        const card = w.document.createElement('div');
        card.className = 'stub-lists-summary';
        const body = w.document.createElement('div');
        body.className = 'stub-lists-body';
        body.textContent = 'Groceries summary';
        card.append(body);
        host.append(card);
        summaryEl = card;
        return () => card.remove();
      },
      mount(host) {
        const card = w.document.createElement('div');
        card.className = 'stub-lists-full';
        card.textContent = 'Groceries full list';
        host.append(card);
        fullEl = card;
        return () => card.remove();
      },
    });
    w.PwaHome.open();
    await flush();

    // Non-summary card (even tall) has no clip and keeps expand button hidden
    w.PwaHome.showCard('tasks', {});
    await flush();
    const host = w.document.querySelector('#pwa-home .ah-card-host');
    const overlay = w.document.querySelector('#pwa-home .ah-sheet-overlay');
    const sheetBody = w.document.querySelector('#pwa-home .ah-sheet-body');
    const titleEl = w.document.querySelector('#pwa-home .ah-sheet-title');
    const expandBtn = host.closest('.ah-card-frame')?.querySelector('.ah-card-expand') || null;
    Object.defineProperty(host, 'clientHeight', { configurable: true, get: () => 240 });
    Object.defineProperty(host, 'scrollHeight', { configurable: true, get: () => 520 });
    w.dispatchEvent(new w.Event('resize'));
    await flush();
    const unclippedState = {
      hasBtn: !!expandBtn,
      tag: expandBtn ? expandBtn.tagName : '',
      hidden: expandBtn ? expandBtn.hidden : true,
      hasClipClass: host.classList.contains('is-clipped'),
      cssHasClipRule: /\.ah-summary-host\.is-clipped/.test(cssSrc) || /max-height:\s*(?:244|168)px/.test(cssSrc),
      jsHasSyncClip: /syncCardClip/.test(homeSrc),
    };

    // Summary card -> Show all button appears cleanly below card with 44px target
    w.PwaHome.showCard('lists', {});
    await flush();
    const cs = expandBtn ? w.getComputedStyle(expandBtn) : null;
    const summaryBtnState = {
      hidden: expandBtn ? expandBtn.hidden : true,
      label: expandBtn ? (expandBtn.getAttribute('aria-label') || '') : '',
      text: expandBtn ? expandBtn.textContent.trim() : '',
      minH: cs ? parseFloat(cs.minHeight) : 0,
      minW: cs ? parseFloat(cs.minWidth) : 0,
    };

    // Keyboard Enter on Show all opens the sheet with full mount; Escape returns summary & focus
    expandBtn.focus();
    expandBtn.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    await flush();
    const afterEnter = {
      sheetOpen: !overlay.hidden,
      fullInSheet: sheetBody.firstElementChild === fullEl,
      titleFocused: w.document.activeElement === titleEl,
    };
    w.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    await flush(50);
    const afterEscape = {
      sheetHidden: overlay.hidden,
      summaryReturned: host.firstElementChild === summaryEl,
      focusReturned: w.document.activeElement === expandBtn,
    };

    // Keyboard Space on Show all opens sheet with full mount; close button returns summary & focus
    expandBtn.dispatchEvent(new w.KeyboardEvent('keydown', { key: ' ', bubbles: true, cancelable: true }));
    await flush();
    const afterSpace = {
      sheetOpen: !overlay.hidden,
      fullInSheet: sheetBody.firstElementChild === fullEl,
    };
    w.document.querySelector('#pwa-home .ah-sheet-close').click();
    await flush(50);
    const afterCloseBtn = {
      sheetHidden: overlay.hidden,
      summaryReturned: host.firstElementChild === summaryEl,
      focusReturned: w.document.activeElement === expandBtn,
    };

    // Tap-anywhere on non-interactive summary div opens full sheet too
    summaryEl.querySelector('.stub-lists-body').click();
    await flush();
    const tapStillWorks = !overlay.hidden && sheetBody.firstElementChild === fullEl;
    w.document.querySelector('#pwa-home .ah-sheet-close').click();
    await flush(50);

    // "N more" row event opens full sheet and returns focus to Show all on close
    host.dispatchEvent(new w.CustomEvent('pwa-card-show-all', { bubbles: true }));
    await flush();
    const afterMoreEvent = {
      sheetOpen: !overlay.hidden,
      fullInSheet: sheetBody.firstElementChild === fullEl,
    };
    w.document.querySelector('#pwa-home .ah-sheet-close').click();
    await flush(50);
    const afterMoreClose = {
      sheetHidden: overlay.hidden,
      focusReturned: w.document.activeElement === expandBtn,
    };

    // Unplanned summary (data-no-show-all="1") hides Show all and ignores card tap
    w.PwaCards.register('meal', {
      summary(h) {
        const s = w.document.createElement('section');
        s.className = 'ah-summary ah-summary-meal';
        s.dataset.noShowAll = '1';
        s.innerHTML = '<div class="ah-meal-empty"><p>Nothing planned for dinner yet.</p></div>';
        h.append(s);
        return () => s.remove();
      },
      mount(h) {
        const f = w.document.createElement('div');
        f.className = 'ah-meal-full';
        h.append(f);
        return () => f.remove();
      },
    });
    w.PwaHome.showCard('meal', { date: 'today' });
    await flush();
    const unplannedMealBtnHidden = expandBtn ? expandBtn.hidden : true;
    host.querySelector('.ah-meal-empty').click();
    await flush();
    const unplannedMealTapIgnored = overlay.hidden;

    return {
      unclippedState, summaryBtnState, afterEnter, afterEscape, afterSpace, afterCloseBtn, tapStillWorks,
      afterMoreEvent, afterMoreClose, unplannedMealBtnHidden, unplannedMealTapIgnored,
      errors: ctx.errors,
    };
  },

  async greeting_why_reachable_in_sheet_even_when_unclipped() {
    const fixedNow = '2026-12-08T14:00:00';
    const now = new Date(fixedNow);
    const rel = mins => new Date(now.getTime() + mins * 60000).toISOString();
    const { w, ctx } = fresh({
      now: fixedNow,
      rows: [{ kind: 'drive', start: rel(26), end: rel(56), title: 'Moonkite practice', eventId: 'ev1', state: '', allDay: false }],
    });
    let driveEl = null;
    w.PwaCards.register('drive', {
      mount(host) {
        const d = w.document.createElement('div');
        d.className = 'stub-short-drive';
        d.textContent = 'Leave at 8:38 AM for Moonkite practice';
        host.append(d);
        driveEl = d;
        return () => d.remove();
      },
    });
    w.PwaCards.register('lists', {
      summary(host) {
        const d = w.document.createElement('div');
        d.className = 'stub-lists-summary';
        d.textContent = 'Groceries summary';
        host.append(d);
        return () => d.remove();
      },
      mount(host) {
        const d = w.document.createElement('div');
        d.className = 'stub-lists-full';
        d.textContent = 'Groceries';
        host.append(d);
        return () => d.remove();
      },
    });
    w.PwaHome.open();
    await flush();

    const gHost = w.document.querySelector('#pwa-home .ah-greeting-card-host');
    const gBtn = gHost.closest('.ah-card-frame')?.querySelector('.ah-card-expand') || null;
    const overlay = w.document.querySelector('#pwa-home .ah-sheet-overlay');
    const sheetBody = w.document.querySelector('#pwa-home .ah-sheet-body');
    const sheetWhy = w.document.querySelector('#pwa-home .ah-sheet-why');
    Object.defineProperty(gHost, 'clientHeight', { configurable: true, get: () => 160 });
    Object.defineProperty(gHost, 'scrollHeight', { configurable: true, get: () => 160 });
    w.dispatchEvent(new w.Event('resize'));
    await flush();

    const atRest = {
      whyRowHidden: !!w.document.querySelector('#pwa-home .ah-why-row')?.hidden,
      hostClipped: gHost.classList.contains('is-clipped'),
      btnVisible: !!(gBtn && !gBtn.hidden),
      btnAtFade: !!(gBtn && gBtn.classList.contains('is-at-fade')),
      btnText: gBtn ? gBtn.textContent.trim() : '',
      btnLabel: gBtn ? (gBtn.getAttribute('aria-label') || '') : '',
    };

    // Open unclipped greeting card via keyboard Enter on the button -> sheet shows "Why this card: drive in 26 min"
    gBtn.focus();
    gBtn.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    await flush();
    const inGreetingSheet = {
      sheetOpen: !overlay.hidden,
      sameNode: sheetBody.firstElementChild === driveEl,
      whyHidden: sheetWhy ? sheetWhy.hidden : true,
      whyText: sheetWhy ? sheetWhy.textContent.trim() : '',
    };

    w.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    await flush(50);
    const afterGreetingClose = {
      sheetHidden: overlay.hidden,
      whyHidden: sheetWhy ? sheetWhy.hidden : true,
      focusReturned: w.document.activeElement === gBtn,
    };

    // Answer card sheet must NOT show a greeting why line
    w.PwaHome.showCard('lists', {});
    await flush();
    const aHost = w.document.querySelector('#pwa-home .ah-card-host');
    const aBtn = aHost.closest('.ah-card-frame')?.querySelector('.ah-card-expand') || null;
    Object.defineProperty(aHost, 'clientHeight', { configurable: true, get: () => 240 });
    Object.defineProperty(aHost, 'scrollHeight', { configurable: true, get: () => 520 });
    w.dispatchEvent(new w.Event('resize'));
    await flush();
    aBtn.focus();
    aBtn.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    await flush();
    const inAnswerSheet = {
      sheetOpen: !overlay.hidden,
      whyHidden: sheetWhy ? sheetWhy.hidden : true,
      whyText: sheetWhy ? sheetWhy.textContent.trim() : '',
    };
    w.document.querySelector('#pwa-home .ah-sheet-close').click();
    await flush(50);

    return { atRest, inGreetingSheet, afterGreetingClose, inAnswerSheet, errors: ctx.errors };
  },

  async sheet_then_destination_back_matches_surface() {
    // Expanded card -> a card action that leaves home (setView closes home,
    // then the destination pushes through the real PwaNav) -> Back, Back.
    const { w, ctx } = fresh({ realHousehold: true });
    w.PwaCards.register('lists', {
      summary(host) {
        const wrap = w.document.createElement('div');
        const h3 = w.document.createElement('h3');
        h3.textContent = 'Groceries';
        wrap.append(h3);
        host.append(wrap);
        return () => wrap.remove();
      },
      mount(host) {
        const wrap = w.document.createElement('div');
        const h3 = w.document.createElement('h3');
        h3.textContent = 'Groceries full';
        wrap.append(h3);
        host.append(wrap);
        return () => wrap.remove();
      },
    });
    w.PwaHome.open();
    await flush();
    w.PwaHome.showCard('lists', {});
    await flush();
    const host = w.document.querySelector('#pwa-home .ah-card-host');
    Object.defineProperty(host, 'clientHeight', { configurable: true, get: () => 240 });
    Object.defineProperty(host, 'scrollHeight', { configurable: true, get: () => 520 });
    w.dispatchEvent(new w.Event('resize'));
    await flush();
    host.querySelector('h3').click();
    await flush();
    const overlay = w.document.querySelector('#pwa-home .ah-sheet-overlay');
    const snap = () => {
      const s = w.history.state || {};
      return {
        homeOpen: w.PwaHome.isOpen(), depth: w.PwaNav.depth(), sheetOpen: !overlay.hidden,
        home: !!s.pwaHome, sheetMarker: !!s.pwaHomeSheet, fullApp: !!s.pwaFullApp,
        screen: s.pwaScreen || null,
      };
    };
    const sheetOpened = snap();
    w.PwaHome.close('view');
    w.PwaNav.push({ id: 'thread', title: 'Ride' });
    await flush(50);
    const afterDiscuss = snap();
    w.history.back();
    await flush(50);
    const firstBack = snap();
    w.history.back();
    await flush(50);
    const secondBack = snap();
    return { sheetOpened, afterDiscuss, firstBack, secondBack, errors: ctx.errors };
  },
  async continuation_keeps_card_on_screen() {
    const setupCardReply = async () => {
      const env = fresh();
      const { w, ctx } = env;
      const orbStates = [];
      w.ArgyleOrb = {
        glyph: () => '<svg class="orb-svg"></svg>',
        attach() {},
        setState(el, state, level) {
          if (el && el.classList && el.classList.contains('ah-orb-compact')) {
            orbStates.push({ state, level: level === undefined ? null : level });
          }
        },
      };
      w.PwaCards.register('lists', {
        mount(el) {
          ctx.mounts.push('lists');
          const d = w.document.createElement('div');
          d.className = 'stub-lists-card';
          d.textContent = 'Groceries list';
          el.append(d);
          return () => { ctx.restores.push('lists'); d.remove(); };
        },
      });
      w.PwaHome.open();
      await flush();
      w.document.querySelector('#pwa-home .ah-mic-btn').click();
      await flush();
      ctx.host.transcript('Show groceries');
      ctx.messages = [
        { id: 'u1', sender_member_id: 'parent', body: 'Show groceries' },
        { id: 'a1', sender_member_id: 'argyle', body: 'Here is your shopping list.',
          card: { kind: 'app_card', card: 'lists', params: {}, title: 'Lists' } },
      ];
      ctx.host.reply('Here is your shopping list.');
      await flush();
      ctx.host.status('Speaking…', 'speaking', { continuing: false });
      await flush();
      return { w, ctx, orbStates };
    };

    const snap = w => {
      const home = w.document.getElementById('pwa-home');
      const strip = w.document.querySelector('#pwa-home .ah-inline-listen');
      const status = w.document.querySelector('#pwa-home .ah-inline-listen-status');
      const send = w.document.querySelector('#pwa-home .ah-inline-listen-send');
      const cancel = w.document.querySelector('#pwa-home .ah-inline-listen-cancel');
      return {
        mode: home.dataset.mode,
        answerHidden: w.document.querySelector('#pwa-home .ah-view-answer').hidden,
        listenHidden: w.document.querySelector('#pwa-home .ah-view-listening').hidden,
        hostHidden: w.document.querySelector('#pwa-home .ah-card-host').hidden,
        hostText: w.document.querySelector('#pwa-home .ah-card-host')?.textContent?.trim() || '',
        beatText: w.document.querySelector('#pwa-home .ah-beat-text')?.textContent?.trim() || '',
        askedText: w.document.querySelector('#pwa-home .ah-asked-faint')?.textContent?.trim() || '',
        askedHidden: w.document.querySelector('#pwa-home .ah-asked-faint').hidden,
        bubbleHidden: w.document.querySelector('#pwa-home .ah-bubble').hidden,
        bubbleBody: w.document.querySelector('#pwa-home .ah-bubble-body')?.textContent?.trim() || '',
        speechHidden: w.document.querySelector('#pwa-home .ah-speech-status').hidden,
        stripPresent: !!strip,
        stripHidden: strip ? strip.hidden : true,
        stripStatus: status ? status.textContent.trim() : '',
        sendDisabled: send ? !!send.disabled : null,
        sendHasBtnClass: send ? send.classList.contains('ah-listen-btn') : false,
        cancelHasBtnClass: cancel ? cancel.classList.contains('ah-listen-btn') : false,
      };
    };

    // 1. Continuation keeps card + strip + orb level + Send -> Thinking + Cancel keeps card
    const a = await setupCardReply();
    a.ctx.host.status('', 'idle', { continuing: false });
    a.ctx.host.status('Starting microphone…', 'starting', { continuing: true });
    const onStarting = snap(a.w);
    a.ctx.host.status('Listening — press Done when you finish.', 'listening', { continuing: true });
    a.ctx.host.level(0.62);
    const onListening = snap(a.w);
    const listeningOrb = a.orbStates.slice(-1)[0] || null;
    a.w.document.querySelector('#pwa-home .ah-inline-listen-send')?.click();
    a.ctx.host.status('Recognizing speech…', 'thinking', { continuing: true });
    const onThinking = snap(a.w);
    const thinkingOrb = a.orbStates.slice(-1)[0] || null;
    const donesAfterSend = a.ctx.dones;
    a.w.document.querySelector('#pwa-home .ah-inline-listen-cancel')?.click();
    await flush();
    const afterCancel = snap(a.w);
    const cancelOrb = a.orbStates.slice(-1)[0] || null;
    const stopsAfterCancel = a.ctx.stops.length;
    await a.w.PwaHome.onStream('dm_argyle');
    await flush();
    const afterCancelStream = snap(a.w);

    // 2. No-speech idle keeps card and hides strip
    const b = await setupCardReply();
    b.ctx.host.status('', 'idle', { continuing: false });
    b.ctx.host.status('Starting microphone…', 'starting', { continuing: true });
    b.ctx.host.status('Listening…', 'listening', { continuing: true });
    b.ctx.host.status('', 'idle', { continuing: true });
    await flush();
    const afterNoSpeech = snap(b.w);
    const noSpeechOrb = b.orbStates.slice(-1)[0] || null;

    // 3. Error before anything was heard hides strip and keeps card (no error bubble / speech note)
    const c = await setupCardReply();
    c.ctx.host.status('', 'idle', { continuing: false });
    c.ctx.host.status('Starting microphone…', 'starting', { continuing: true });
    c.ctx.host.status('Listening…', 'listening', { continuing: true });
    c.ctx.host.status('Microphone unavailable.', 'error', { continuing: true });
    await flush();
    const afterSilentError = snap(c.w);
    const errorOrb = c.orbStates.slice(-1)[0] || null;

    // 4. New transcript replaces the answer without flashing full listening view
    const d = await setupCardReply();
    const modesSeen = [];
    const mo = new d.w.MutationObserver(() => {
      modesSeen.push(d.w.document.getElementById('pwa-home').dataset.mode);
    });
    mo.observe(d.w.document.getElementById('pwa-home'), { attributes: true, attributeFilter: ['data-mode'] });
    d.ctx.host.status('', 'idle', { continuing: false });
    d.ctx.host.status('Starting microphone…', 'starting', { continuing: true });
    d.ctx.host.status('Listening…', 'listening', { continuing: true });
    d.ctx.host.status('Recognizing speech…', 'thinking', { continuing: true });
    d.ctx.host.transcript('What is for dinner?');
    d.ctx.host.status('Thinking…', 'thinking', { continuing: true });
    const afterTranscript = snap(d.w);
    d.ctx.messages = d.ctx.messages.concat([
      { id: 'u2', sender_member_id: 'parent', body: 'What is for dinner?' },
      { id: 'a2', sender_member_id: 'argyle', body: 'Tacos are on the menu tonight.' },
    ]);
    d.ctx.host.reply('Tacos are on the menu tonight.');
    await flush();
    const afterSecondReply = snap(d.w);
    mo.disconnect();

    // 5. Hold start on compact orb still sets data-mode="listening" (full listening view)
    const e = await setupCardReply();
    e.ctx.host.status('', 'idle', { continuing: false });
    const compactOrb = e.w.document.querySelector('#pwa-home .ah-orb-compact');
    const pd = new e.w.Event('pointerdown', { bubbles: true });
    Object.assign(pd, { pointerId: 9, isPrimary: true, button: 0 });
    compactOrb.dispatchEvent(pd);
    await flush(420);
    const duringHold = snap(e.w);
    const pu = new e.w.Event('pointerup', { bubbles: true });
    Object.assign(pu, { pointerId: 9, isPrimary: true, button: 0 });
    compactOrb.dispatchEvent(pu);

    // 6. Swipe-down dismiss while inline strip shows cancels the talk, hides strip, returns to bare greeting
    const f = await setupCardReply();
    f.ctx.host.status('', 'idle', { continuing: false });
    f.ctx.host.status('Starting microphone…', 'starting', { continuing: true });
    f.ctx.host.status('Listening…', 'listening', { continuing: true });
    const hostEl = f.w.document.querySelector('#pwa-home .ah-card-host');
    const mkTouch = (type, x, y) => {
      const ev = new f.w.Event(type, { bubbles: true, cancelable: true });
      const pt = [{ identifier: 0, target: hostEl, clientX: x, clientY: y }];
      const list = type === 'touchend' ? [] : pt.slice();
      Object.defineProperty(ev, 'touches', { value: list });
      Object.defineProperty(ev, 'changedTouches', { value: pt });
      hostEl.dispatchEvent(ev);
    };
    mkTouch('touchstart', 180, 260);
    mkTouch('touchend', 182, 380);
    await flush();
    const afterSwipeDismiss = {
      mode: f.w.document.getElementById('pwa-home').dataset.mode,
      stripHidden: f.w.document.querySelector('#pwa-home .ah-inline-listen').hidden,
      stops: f.ctx.stops.length,
      greetingLine: f.w.document.querySelector('#pwa-home .ah-greeting-line').textContent.trim(),
    };

    // 7. stop() then fail() race during continuation still keeps the card
    const g = await setupCardReply();
    g.ctx.host.status('', 'idle', { continuing: false });
    g.ctx.host.status('Starting microphone…', 'starting', { continuing: true });
    g.ctx.host.status('', 'idle', { continuing: true });
    g.ctx.host.status('Microphone interrupted. Tap to resume.', 'error', { continuing: true });
    await flush();
    const afterStopThenFail = snap(g.w);

    return {
      onStarting, onListening, listeningOrb, onThinking, thinkingOrb, donesAfterSend,
      afterCancel, cancelOrb, stopsAfterCancel, afterCancelStream, restoresA: a.ctx.restores.slice(),
      afterNoSpeech, noSpeechOrb, restoresB: b.ctx.restores.slice(),
      afterSilentError, errorOrb, restoresC: c.ctx.restores.slice(),
      afterTranscript, afterSecondReply, modesSeen,
      duringHold,
      afterSwipeDismiss,
      afterStopThenFail,
      errors: [].concat(a.ctx.errors, b.ctx.errors, c.ctx.errors, d.ctx.errors, e.ctx.errors, f.ctx.errors, g.ctx.errors),
    };
  },

  async suggestion_actions_stay_visible_then_leave_home() {
    const followup = {
      id: 'after:idea-demo', kind: 'followup', lead: true, line: 'How was the demo plan?',
      choices: [{ id: 'loved', label: 'Loved it' }],
    };
    const { w, ctx } = fresh({ realFun: true, suggestion: followup });
    const q = selector => w.document.querySelector(selector);
    const active = () => q('#pwa-home').dataset.activeCard;
    const button = () => q('[data-fun-choice="loved"]');
    w.PwaHome.open(); await flush();
    ctx.funAction = { after: [409, { detail: 'Please try again.' }] };
    button().click(); await flush();
    const failedStillThere = !!button() && q('.ah-fun-error')?.textContent === 'Please try again.';
    ctx.deferHome = true;
    const late = w.PwaHome.recheckWaiting({ force: true }); await flush();
    ctx.funAction.after = [200, { status: 'success' }];
    button().click(); await flush();
    const thanks = q('.ah-fun-note-reply')?.textContent;
    q('.ah-runner-hint').click(); await flush();
    const movedToDay = active() === 'day';
    ctx.deferHome = false;
    ctx.homeWaiters.shift()(); await late;
    q('.ah-runner-hint').click(); await flush();
    const lateDidNotRestore = active() === 'day' && !button();
    ctx.suggestion = { ...followup, id: 'after:another-demo', line: 'How was the other plan?' };
    await w.PwaHome.recheckWaiting({ force: true });
    const freshResponseWins = active() === 'suggestion' && !!button();
    button().click(); await flush();
    w.PwaHome.onBriefUpdated();
    const redrawRemovesAnswered = active() === 'day' && !button();

    const idea = {
      id: 'idea-home', batch: 'offer-demo', title: 'Build a fort', kind: 'home', minutes: 60,
      people: [{ id: 'parent', name: 'Demo Parent' }], state: 'offered', mine: false, can_plan: 'add',
    };
    const offer = {
      id: 'offer-demo', kind: 'idea', lead: true, line: 'How about a fort?',
      card: { card: 'fun', params: { batch: idea.batch, idea: idea.id } },
    };
    const actions = [];
    for (const [action, state] of [['save', 'saved'], ['decline', 'declined'], ['plan', 'planned'], ['plan', 'asked']]) {
      const starting = action !== 'plan' ? idea : { ...idea, state: 'saved', can_plan: state === 'asked' ? 'ask' : 'add' };
      const env = fresh({ realFun: true, suggestion: offer, funListing: { ideas: [starting] } });
      const $ = selector => env.w.document.querySelector(selector);
      env.ctx.funPlanAction = state === 'asked' ? 'ask' : 'add';
      env.ctx.funAction = { [action]: [200, { status: 'success', idea: { ...starting, state } }] };
      env.w.PwaHome.open(); await flush();
      const noAutoPlan = !env.ctx.calls.some(call => call.url.endsWith('/plan'));
      let stillOfferedAfterFailure = true;
      if (action === 'save') {
        const success = env.ctx.funAction.save;
        env.ctx.funAction.save = [409, { detail: 'Demo save failed.' }];
        $('[data-fun-action="save"]').click(); await flush();
        env.w.PwaHome.onBriefUpdated();
        stillOfferedAfterFailure = !!$('[data-fun-action="save"]') && $('.ah-fun-error')?.textContent === 'Demo save failed.';
        env.ctx.funAction.save = success;
      }
      $(`[data-fun-action="${action}"]`)?.click(); await flush();
      if (action === 'plan') {
        $('[data-fun-plan-confirm]').click(); await flush();
      }
      const result = $('.ah-summary-fun')?.textContent;
      $('.ah-runner-hint').click(); await flush();
      $('.ah-runner-hint').click(); await flush();
      actions.push({ state, noAutoPlan, result, stillOfferedAfterFailure, gone: !$('.ah-summary-fun') });
    }
    const sheetActions = [];
    for (const saveAt of ['before', 'sheet', 'after', 'ordinary']) {
      const ordinary = saveAt === 'ordinary';
      const saved = { ...idea, state: 'saved' };
      const env = fresh({ realFun: true, suggestion: ordinary ? null : offer,
        funListing: { ideas: [ordinary ? saved : idea] } });
      const $ = selector => env.w.document.querySelector(selector);
      const save = async host => {
        $(host + ' [data-fun-action="save"]').click();
        env.ctx.funListing = { ideas: [saved], saved: [saved] };
        await flush();
      };
      env.ctx.funAction = { save: [200, { status: 'success', idea: saved }] };
      env.w.PwaHome.open(); await flush();
      const cardHost = ordinary ? '.ah-card-host' : '.ah-greeting-card-host';
      if (ordinary) {
        env.w.PwaHome.showCard('fun', offer.card.params); await flush();
      }
      if (saveAt === 'before') await save(cardHost);
      $(cardHost).closest('.ah-card-frame').querySelector('.ah-card-expand').click(); await flush();
      const opened = !$('.ah-sheet-overlay').hidden;
      if (saveAt === 'sheet') await save('.ah-sheet-body');
      $('.ah-sheet-close').click(); await flush();
      if (saveAt === 'after') await save(cardHost);
      const planCalls = env.ctx.calls.filter(call => call.url.endsWith('/plan')).length;
      if (!ordinary) {
        $('.ah-runner-hint').click(); await flush();
        $('.ah-runner-hint').click(); await flush();
      }
      sheetActions.push({ saveAt, opened, planCalls, gone: !$('.ah-summary-fun'), errors: env.ctx.errors });
    }
    return { failedStillThere, thanks, movedToDay, lateDidNotRestore, freshResponseWins, redrawRemovesAnswered,
      actions, sheetActions, errors: ctx.errors };
  },

  async suggestion_rest_lead_remount_plan_dismiss_and_member_switch() {
    // 1. Lead suggestion comes forward only at rest (one window for all 4 busy states)
    const restResults = [];
    const restEnv = fresh({ realFun: true });
    {
      const { w, ctx } = restEnv;
      w.PwaCards.register('day', {
        summary(host) { const el = w.document.createElement('div'); el.textContent = 'Day summary'; host.append(el); return () => el.remove(); },
        mount(host) { const el = w.document.createElement('div'); el.textContent = 'Day details'; host.append(el); return () => el.remove(); },
      });
      w.PwaHome.open(); await flush();
      const root = w.document.getElementById('pwa-home');
      const host = root.querySelector('.ah-greeting-card-host');
      for (const busy of ['answer', 'typing', 'sheet', 'listening']) {
        ctx.suggestion = null;
        await w.PwaHome.recheckWaiting({ force: true });
        if (busy === 'answer') w.PwaHome.showCard('lists', {});
        if (busy === 'typing') root.querySelector('.ah-input').focus();
        if (busy === 'sheet') { host.firstElementChild.click(); await flush(); }
        if (busy === 'listening') { root.querySelector('.ah-mic-btn').click(); await flush(); }
        const beforeMode = root.dataset.mode;
        const beforeLine = root.querySelector('.ah-greeting-line').textContent;
        ctx.suggestion = {
          id: 'cel-' + busy, kind: 'celebration', lead: true,
          line: 'Pip reached a milestone: Demo ' + busy,
          title: 'Demo ' + busy, text: 'Pip reached a milestone.',
          card: null, image: null, open: null, choices: [],
        };
        await w.PwaHome.recheckWaiting({ force: true });
        const untouchedWhileBusy = root.dataset.mode === beforeMode
          && root.querySelector('.ah-greeting-line').textContent === beforeLine;
        if (busy === 'answer') w.PwaHome.dismissCard();
        if (busy === 'typing') { root.querySelector('.ah-input').blur(); await flush(30); }
        if (busy === 'sheet') root.querySelector('.ah-sheet-close').click();
        if (busy === 'listening') root.querySelector('.ah-listen-cancel').click();
        await flush();
        restResults.push({
          busy, untouchedWhileBusy,
          afterRestLine: root.querySelector('.ah-greeting-line').textContent,
          afterRestWhy: root.querySelector('.ah-why-text').textContent,
          errors: ctx.errors.slice(),
        });
      }
    }

    // 2. Non-lead suggestion never moves the person off day; sideways swipe does not dismiss; note dismiss posts once & omits from Recent
    const nonLead = fresh({ realFun: true });
    nonLead.w.PwaHome.open(); await flush();
    const beforeNonLeadCard = nonLead.w.document.getElementById('pwa-home').dataset.activeCard;
    nonLead.ctx.suggestion = {
      id: 'mem-nonlead', kind: 'memory', lead: false,
      line: '2 years ago this week: Autumn recital.',
      title: 'Autumn recital', text: '', card: null,
      image: 'api/moments/m1/media', open: { channel_id: 'ch1', message_id: 'm1' }, choices: [],
    };
    await nonLead.w.PwaHome.recheckWaiting({ force: true });
    const afterNonLeadCard = nonLead.w.document.getElementById('pwa-home').dataset.activeCard;
    nonLead.w.document.querySelector('.ah-runner-hint').click();
    await flush();
    const afterSwipeSideways = {
      activeCard: nonLead.w.document.getElementById('pwa-home').dataset.activeCard,
      line: nonLead.w.document.querySelector('.ah-greeting-line').textContent,
      why: nonLead.w.document.querySelector('.ah-why-text').textContent,
      dismissPosts: nonLead.ctx.calls.filter(c => /\/offers\/.*\/dismiss$/.test(c.url)).length,
    };
    // Follow-up dismiss posts once without waiting; failure is silent; stays away; no-card note omitted from Recent
    nonLead.ctx.dismissError = true;
    nonLead.ctx.suggestion = {
      id: 'after:idea-7', kind: 'followup', lead: true,
      line: 'How was Paper boat race?', title: '', text: '',
      card: null, image: null, open: null,
      choices: [{ id: 'loved', label: 'Loved it' }, { id: 'fine', label: 'Fine' }, { id: 'not_again', label: 'Not again' }],
    };
    await nonLead.w.PwaHome.recheckWaiting({ force: true });
    const whyFollowup = nonLead.w.document.querySelector('#pwa-home .ah-why-text').textContent;
    nonLead.w.PwaHome.dismissCard();
    await nonLead.w.PwaHome.recheckWaiting({ force: true });
    const dismissPosts = nonLead.ctx.calls.filter(c => c.url === 'ingress/api/fun/offers/after%3Aidea-7/dismiss' && c.method === 'POST').length;
    const recentCardsAfterNoteDismiss = nonLead.w.PwaHome.recent().map(e => e.card);
    const trayTilesAfterNoteDismiss = [...nonLead.w.document.querySelectorAll('#pwa-home .ah-tray-tiles .ah-recent-tile')].map(el => el.dataset.card);
    const staysAwayUntilReopen = nonLead.w.document.getElementById('pwa-home').dataset.activeCard !== 'suggestion';

    // 3. Same suggestion does not remount; open plan survives null; failed open changes nothing; catalog dismiss -> Recent
    const idea = {
      id: 'idea-1', batch: 'offer-b1', title: 'Build a fort', kind: 'home',
      minutes: 45, minutes_label: '45 min', why: 'Cozy.', fits: 'Free at 10 AM.',
      place: null, window: { date: '2026-12-19', start: '10:00', end: '10:45', label: '10:00 AM to 10:45 AM' },
      people: [{ id: 'parent', name: 'Avery Morgan' }], source: null, check: '',
      state: 'offered', mine: false, can_plan: 'add',
    };
    const ideaSugg = {
      id: 'offer-id-1', kind: 'idea', lead: true,
      line: 'Saturday looks open from 10 AM. How about Build a fort?',
      title: '', text: '', card: { card: 'fun', params: { batch: 'offer-b1', idea: 'idea-1' } },
      image: null, open: null, choices: [],
    };
    const planEnv = fresh({ realFun: true, suggestion: ideaSugg, funListing: { ideas: [idea], saved: [], planned: [], web: true } });
    planEnv.w.PwaHome.open(); await flush();
    const funHost = planEnv.w.document.querySelector('#pwa-home .ah-greeting-card-host');
    const initialNode = funHost.querySelector('.ah-summary-fun');
    const whyIdea = planEnv.w.document.querySelector('#pwa-home .ah-why-text').textContent;
    funHost.querySelector('[data-fun-action="plan"]').click(); await flush();
    const timeEl = funHost.querySelector('[data-fun-plan-time]');
    timeEl.value = '14:15';
    timeEl.dispatchEvent(new planEnv.w.Event('input', { bubbles: true }));
    await planEnv.w.PwaHome.recheckWaiting({ force: true });
    const sameAfterRepeat = funHost.querySelector('.ah-summary-fun') === initialNode
      && funHost.querySelector('[data-fun-plan-time]')?.value === '14:15';
    planEnv.ctx.suggestion = null;
    await planEnv.w.PwaHome.recheckWaiting({ force: true });
    const survivedNullWhileOpen = funHost.querySelector('.ah-summary-fun') === initialNode
      && funHost.querySelector('[data-fun-plan-time]')?.value === '14:15';
    funHost.querySelector('[data-fun-plan-cancel]').click(); await flush();
    planEnv.ctx.homeStatus = 500;
    await planEnv.w.PwaHome.recheckWaiting({ force: true });
    const survivedFailedOpen = planEnv.w.document.getElementById('pwa-home').dataset.activeCard === 'fun';
    planEnv.ctx.homeStatus = 200;
    planEnv.ctx.suggestion = null;
    await planEnv.w.PwaHome.recheckWaiting({ force: true });
    const clearedAfterNullAtRest = planEnv.w.document.getElementById('pwa-home').dataset.activeCard === 'day';
    // Bring catalog suggestion back and dismiss it -> appears in Recent and posts dismiss once
    planEnv.ctx.suggestion = ideaSugg;
    await planEnv.w.PwaHome.recheckWaiting({ force: true });
    planEnv.w.PwaHome.dismissCard();
    const recentAfterCatalogDismiss = planEnv.w.PwaHome.recent().map(e => e.card);
    const catalogDismissPosts = planEnv.ctx.calls.filter(c => c.url === 'ingress/api/fun/offers/offer-id-1/dismiss').length;
    const planCallsBeforeRecent = planEnv.ctx.calls.filter(c => c.url.endsWith('/plan')).length;
    planEnv.ctx.funListing.ideas = [{ ...idea, state: 'saved' }];
    planEnv.w.document.querySelector('.ah-recent-tile[data-card="fun"]').click(); await flush();
    const planStayedClosedInRecent = planEnv.ctx.calls.filter(c => c.url.endsWith('/plan')).length === planCallsBeforeRecent;

    // 4. Member switch clears suggestion at once, and late reply for old member is dropped
    const swEnv = fresh();
    new vm.Script(
      `membersData.push({ id: 'parent2', name: 'Jordan Morgan', role: 'parent', color_code: '#cf7c44', argyle_home: true });`
    ).runInContext(swEnv.vmc);
    swEnv.ctx.suggestion = {
      id: 's-old-member', kind: 'celebration', lead: true,
      line: 'Old member celebration', title: 'Old', text: 'For Avery.',
      card: null, image: null, open: null, choices: [],
    };
    swEnv.ctx.deferHome = true;
    swEnv.w.PwaHome.open(); await flush();
    new vm.Script(`selectedMemberId = 'parent2';`).runInContext(swEnv.vmc);
    const oldWaiter = swEnv.ctx.homeWaiters.shift();
    swEnv.ctx.suggestion = null;
    swEnv.ctx.deferHome = false;
    swEnv.w.PwaHome.sync(); await flush();
    const switchedImmediately = swEnv.w.document.getElementById('pwa-home').dataset.activeCard;
    oldWaiter(); await flush();
    const afterLateOldReply = {
      activeCard: swEnv.w.document.getElementById('pwa-home').dataset.activeCard,
      line: swEnv.w.document.querySelector('#pwa-home .ah-greeting-line').textContent,
    };

    return {
      restResults,
      beforeNonLeadCard, afterNonLeadCard, afterSwipeSideways,
      whyIdea, sameAfterRepeat, survivedNullWhileOpen, survivedFailedOpen, clearedAfterNullAtRest,
      whyFollowup, dismissPosts, recentCardsAfterNoteDismiss, trayTilesAfterNoteDismiss, staysAwayUntilReopen,
      recentAfterCatalogDismiss, catalogDismissPosts, planStayedClosedInRecent,
      switchedImmediately, afterLateOldReply,
      errors: [].concat(restEnv.ctx.errors, nonLead.ctx.errors, planEnv.ctx.errors, swEnv.ctx.errors),
    };
  },
};

(async () => {
  const out = {};
  for (const name of cases) {
    try { out[name] = await RUN[name](); }
    catch (e) { out[name] = { error: String(e && e.stack || e) }; }
  }
  current = null;
  for (const w of windows) { try { w.close(); } catch (e) {} }
  process.stdout.write(JSON.stringify(out) + '\n', () => process.exit(0));
})();
"""

CASES = [
    'waiting_routine_refresh_preserves_greeting',
    'waiting_shell_visibility_runtime',
    'waiting_recheck_resume_merge_and_coalesce',
    'waiting_recheck_defers_until_rest',
    'family_day_tile_dates',
    'day_header_opens_instant_card',
    'waiting_return_greetings',
    'phone_action_reply_and_replacement',
    'remote_offer_outcomes_survive_recent_reopen',
    'offer_pulls_are_bounded_and_only_when_needed',
    'messages_show_receives_remote_offer_outcome',
    'voice_screen_context_reaches_start_request',
    'child_card_routes_keep_own_projects_and_day',
    'greeting_ignores_dated_brief_until_today_paints',
    'stale_tomorrow_needs_falls_back_after_today_paints',
    'show_from_argyle_overlay_at_root',
    'adopted_day_and_pushed_show',
    'empty_async_mount_falls_back_and_stale_read_stays_retired',
    'show_card_api_restores_before_app_navigation',
    'builds_once_no_tab_bar_and_usage',
    'chips_and_unmatched_text_routing',
    'reply_app_card_mount_and_fallback_and_plain_bubble',
    'greeting_why_and_swipe_runner_up',
    'recent_strip_order_cap_and_dismiss',
    'app_button_swipe_up_and_back_returns',
    'offline_bubble_and_chips_still_work',
    'orb_tap_types_and_hold_talks',
    'switch_off_and_kid_keep_todays_app',
    'instant_or_recent_card_during_pending_send',
    'late_reply_does_not_overwrite_instant_or_recent_card',
    'voice_speech_failure_preserves_answer_and_card',
    'available_chores_opens_household_open_segment',
    'greeting_why_rules',
    'ask_context_and_about_line',
    'offer_button_busy_double_tap_outcome_and_redraw',
    'offer_http_error_and_network_error',
    'messages_offer_real_script_order_show_and_http_error_persistence',
    'messages_compact_card_offer_and_render_thread_survival',
    'notification_landing_on_off_kid_and_unknown',
    'calm_screen_hidden_defaults_and_asked_faint',
    'shortcuts_tray_focus_blur_listening_and_tile_tap',
    'dismiss_swipe_down_next_candidate_and_bare',
    'down_swipe_respects_card_scroll_position',
    'down_swipe_respects_sheet_scroll_position',
    'summary_clip_sheet_moves_same_node_and_short_card_no_sheet',
    'offer_suggestion_see_link_opens_sheet_and_outcome_replaces',
    'carried_nits_track_offer_early_return_and_remote_error_no_refresh',
    'visual_viewport_keyboard_inset_focus_blur_noise_and_missing',
    'sheet_title_sr_only_when_card_header_repeats_title',
    'sheet_keeps_live_brief_refresh_and_greeting_sheet_survives_update',
    'clipped_card_keyboard_expand_button_and_focus_return',
    'greeting_why_reachable_in_sheet_even_when_unclipped',
    'sheet_then_destination_back_matches_surface',
    'continuation_keeps_card_on_screen',
    'suggestion_rest_lead_remount_plan_dismiss_and_member_switch',
    'suggestion_actions_stay_visible_then_leave_home',
]

_RESULT = {}


def _run():
    if 'error' in _RESULT:
        raise _RESULT['error']
    if _RESULT:
        return _RESULT.get('data')
    try:
        return _run_once()
    except Exception as e:
        _RESULT['error'] = e
        raise


def _run_once():
    _RESULT['data'] = None
    node = shutil.which('node')
    if not node:
        _RESULT['skip'] = 'node is not installed'
        return None
    have = subprocess.run([node, '-e', "require.resolve('jsdom')"], capture_output=True, text=True, cwd=SCRATCH)
    if have.returncode != 0:
        _RESULT['skip'] = 'jsdom not resolvable'
        return None
    harness = os.path.join(SCRATCH, 'harness.js')
    with open(harness, 'w', encoding='utf-8') as f:
        f.write(HARNESS)
    helpers = os.path.join(SCRATCH, 'app_helpers.js')
    with open(helpers, 'w', encoding='utf-8') as f:
        f.write(extract_app_messages_helpers())
    cases = os.path.join(SCRATCH, 'cases.json')
    with open(cases, 'w', encoding='utf-8') as f:
        json.dump(CASES, f)
    proc = subprocess.run(
        [node, harness, MODULE, CARDS_MOD, BUILT_MOD, SHELL_MOD, NAV_MOD, HOUSE_MOD, helpers, cases],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        cwd=SCRATCH, timeout=120,
    )
    check(proc.returncode == 0, f"the harness threw:\n{proc.stderr[-2000:]}")
    _RESULT['data'] = json.loads(proc.stdout.strip().splitlines()[-1])
    return _RESULT['data']


def _case(name):
    got = _run()
    if got is None:
        print(f"  skip  {name}: {_RESULT.get('skip')}")
        return None
    r = got[name]
    check('error' not in r, f"{name}: {r.get('error')}")
    check(not r.get('errors'), f"{name}: page errors: {r.get('errors')}")
    return r


def scenario_family_day_tile_dates():
    r = _case('family_day_tile_dates')
    if r is None:
        return
    check(r['titles'] == ['Family · Today', 'Family · Tomorrow', 'Family · Today',
                          'Family · Tomorrow', 'Family · Thu 10 Dec'],
          f"family day tiles did not format their dates: {r}")
    check(r['personal'] == 'Your day', f"personal day tile title changed: {r}")


def scenario_day_header_opens_instant_card():
    r = _case('day_header_opens_instant_card')
    if r is None:
        return
    check(r['seen'] == [{'date': '2026-12-10'}] * 3, str(r))
    check(r['posts'] == 0, str(r))


def scenario_builds_once_no_tab_bar_and_usage():
    r = _case('builds_once_no_tab_bar_and_usage')
    if r is None:
        return
    f = r['first']
    check(f['count'] == 1, f"expected 1 #pwa-home, got {f['count']}")
    check(f['isOpen'] is True and f['flag'] == '1', f"home did not mark open: {f}")
    check(f['tabBarHidden'] is True, f"tab bar visible while Argyle home is open: {f}")
    check(f['chips'] == ['My day', "Who's driving", 'Dinner', 'Chores', 'Lists'],
          f"wrong chips: {f['chips']}")
    check(len(f['usageCalls']) == 1 and f['usageCalls'][0]['url'] == 'ingress/api/usage'
          and f['usageCalls'][0]['body'] == {'type': 'app_tab', 'category': 'argyle_home'},
          f"usage call wrong: {f['usageCalls']}")
    check(f['rootRelativeCalls'] == [], f"root-relative calls found: {f['rootRelativeCalls']}")
    check(r['closed'] == {'isOpen': False, 'flag': False, 'tabBarHidden': False}, f"close state wrong: {r['closed']}")
    check(r['reopenedCount'] == 1, f"reopen created duplicate #pwa-home: {r['reopenedCount']}")


def scenario_chips_and_unmatched_text_routing():
    r = _case('chips_and_unmatched_text_routing')
    if r is None:
        return
    check(r['afterMyDay']['dmPosts'] == 0, f"My day hit the DM: {r['afterMyDay']}")
    check(r['afterMyDay']['mounts'] == [{'card': 'day', 'params': {'date': 'today'}}],
          f"My day did not mount day: {r['afterMyDay']}")
    check(r['afterDriving']['dmPosts'] == 0, f"Who's driving hit the DM: {r['afterDriving']}")
    check(r['afterDriving']['restores'] == ['day'], f"previous mount was not restored: {r['afterDriving']}")
    check(r['afterDinner']['dmPosts'] == 0 and r['afterDinner']['activeCard'] == 'meal'
          and 'Dinner summary' in r['afterDinner']['cardText']
          and r['afterDinner']['placeholder'] == 'Ask about dinner…'
          and r['afterDinner']['expandLabel'] == 'Show all of Dinner',
          f"Dinner did not mount instant meal summary with Dinner meta: {r['afterDinner']}")
    check(len(r['allPosts']) == 1 and r['allPosts'][0]['body']['body'] == 'Did Pip bring cleats home?',
          f"unmatched text did not post to DM: {r['allPosts']}")
    check(r['voiceStarts'] == 0, f"typed ask triggered voice: {r['voiceStarts']}")


def scenario_reply_app_card_mount_and_fallback_and_plain_bubble():
    r = _case('reply_app_card_mount_and_fallback_and_plain_bubble')
    if r is None:
        return
    check(r['mounted']['beat'] == 'Here is the shopping list.', f"beat text wrong: {r['mounted']}")
    check('Groceries list' in r['mounted']['cardHtml'], f"app_card not mounted via PwaCards: {r['mounted']}")
    check(r['fallback']['restores'] == ['lists'], f"lists mount not restored: {r['fallback']}")
    check('Rewards' in r['fallback']['hostText'] and 'Open in the app' in r['fallback']['openBtn'],
          f"unregistered card fallback wrong: {r['fallback']}")
    check('Projects' in r['nullMount']['hostText'] and 'Open in the app' in r['nullMount']['openBtn'],
          f"null mount fallback wrong: {r['nullMount']}")
    check(r['bubble']['body'] == 'Yes, they are in the mudroom.' and 'Open in the app' in r['bubble']['openBtn'],
          f"plain bubble wrong: {r['bubble']}")


def scenario_greeting_why_and_swipe_runner_up():
    r = _case('greeting_why_and_swipe_runner_up')
    if r is None:
        return
    check(r['initial']['line'] != '', f"missing greeting line: {r['initial']}")
    check(r['initial']['whyRowHidden'] is True and r['initial']['dotsHidden'] is True
          and r['initial']['peekHidden'] is True and r['initial']['dateHidden'] is True,
          f"greeting clutter not hidden by default: {r['initial']}")
    check(r['initial']['why'] == 'Why: waiting on your yes',
          f"wrong initial why: {r['initial']}")
    check('Pip finished Dishes' not in r['initial']['why'],
          f"why repeated card text: {r['initial']}")
    check(r['initial']['dots'] >= 2 and r['initial']['runner'] != '', f"missing runner-up hint: {r['initial']}")
    check(r['swiped']['activeDot'] == 1
          and r['swiped']['why'].startswith('Why: drive in ')
          and 'Moonkite practice' not in r['swiped']['why'],
          f"swipe did not advance to runner-up with short why: {r['swiped']}")


def scenario_recent_strip_order_cap_and_dismiss():
    r = _case('recent_strip_order_cap_and_dismiss')
    if r is None:
        return
    check(r['tilesBeforeDismiss'] == ['chores', 'tasks', 'lists', 'plan_day'],
          f"recent strip order/cap wrong: {r['tilesBeforeDismiss']}")
    check(r['afterDismiss']['mode'] == 'greeting' and r['afterDismiss']['activeCard'] == ''
          and r['afterDismiss']['recentViewHidden'] is True
          and r['afterDismiss']['tiles'] == ['chores', 'tasks', 'lists', 'plan_day'],
          f"dismiss must go to bare greeting (never recent view) with dismissed card first: {r['afterDismiss']}")
    check(r['afterReopen']['mode'] == 'answer' and r['afterReopen']['activeCard'] == 'chores',
          f"reopen from tray tile did not restore dismissed card: {r['afterReopen']}")


def scenario_app_button_swipe_up_and_back_returns():
    r = _case('app_button_swipe_up_and_back_returns')
    if r is None:
        return
    check(r['inFullApp']['isOpen'] is False and r['inFullApp']['tabBarHidden'] is False,
          f"App button did not open full app: {r['inFullApp']}")
    check(r['backInHome']['isOpen'] is True and r['backInHome']['tabBarHidden'] is True,
          f"Back did not return to Argyle home: {r['backInHome']}")
    check(r['afterSwipeUp']['isOpen'] is False and r['afterSwipeUp']['tabBarHidden'] is False,
          f"Swipe up did not open full app: {r['afterSwipeUp']}")


def scenario_offline_bubble_and_chips_still_work():
    r = _case('offline_bubble_and_chips_still_work')
    if r is None:
        return
    check(r['offlineBubble'] == "I can't reach Argyle right now. The chips still work.",
          f"wrong offline bubble: {r['offlineBubble']!r}")
    check(r['afterChip']['mountedDay'] is True and 'Offline day ok' in r['afterChip']['cardText'],
          f"instant chip failed offline: {r['afterChip']}")


def scenario_orb_tap_types_and_hold_talks():
    r = _case('orb_tap_types_and_hold_talks')
    if r is None:
        return
    check(r['afterTap']['focused'] is True and r['afterTap']['starts'] == 0,
          f"orb tap should focus input without starting voice: {r['afterTap']}")
    check(r['duringHold']['starts'] == 1 and r['duringHold']['mode'] == 'listening',
          f"orb hold did not start voice: {r['duringHold']}")
    check(r['afterRelease']['dones'] == 1, f"release did not call done(): {r['afterRelease']}")


def scenario_switch_off_and_kid_keep_todays_app():
    r = _case('switch_off_and_kid_keep_todays_app')
    if r is None:
        return
    check(r['offRes'] == {'isOpen': False, 'homeEls': 0, 'tabBarHidden': False},
          f"switch off still mounted Argyle home: {r['offRes']}")
    check(r['kidRes'] == {'isOpen': False, 'homeEls': 0, 'tabBarHidden': False},
          f"kid role mounted Argyle home: {r['kidRes']}")


def scenario_instant_or_recent_card_during_pending_send():
    r = _case('instant_or_recent_card_during_pending_send')
    if r is None:
        return
    a = r['caseA']
    check(a['dmWaitersBeforeChip'] == 1, f"DM was not deferred: {a}")
    check(a['posts'] == ['Did Pip bring cleats?'],
          f"instant chip during DM establish blocked or leaked send: {a}")
    check(a['voiceStarts'] == 1, f"voice start refused after instant chip during DM establish: {a}")

    b = r['caseB']
    check(b['pendingBeforeChip'] == 1 and b['pendingAfterSecond'] == 2,
          f"instant chip during POST did not retire send for new ask: {b}")
    check(b['pendingWhileSecondActive'] == 1,
          f"old POST completion cleared newer request sending state: {b}")
    check(b['posts'] == ['First question', 'Second question', 'Third question'],
          f"instant chip during POST broke subsequent sends: {b}")
    check(b['voiceStarts'] == 1, f"voice start refused after instant chip during POST: {b}")

    c = r['caseC']
    check(c['posts'] == ['Where is the umbrella?', 'Did Pip bring cleats home?'],
          f"recent card during POST blocked subsequent ask: {c}")
    check(c['voiceStarts'] == 1, f"voice start refused after recent card during POST: {c}")


def scenario_late_reply_does_not_overwrite_instant_or_recent_card():
    r = _case('late_reply_does_not_overwrite_instant_or_recent_card')
    if r is None:
        return
    ai = r['afterInstant']
    check(ai['activeCard'] == 'lists' and 'Household shopping lists' in ai['hostText']
          and ai['hostHidden'] is False and ai['bubbleHidden'] is True
          and 'On the table.' not in ai['bubbleBody'],
          f"late reply overwrote instant Lists card: {ai}")
    ar = r['afterRecent']
    check(ar['activeCard'] == 'lists' and 'Household shopping lists' in ar['hostText']
          and ar['hostHidden'] is False and ar['bubbleHidden'] is True
          and 'In the hall closet.' not in ar['bubbleBody'],
          f"late reply overwrote recent Lists card: {ar}")


def scenario_voice_speech_failure_preserves_answer_and_card():
    r = _case('voice_speech_failure_preserves_answer_and_card')
    if r is None:
        return
    ff = r['fetchFail']
    check(ff['bubbleHidden'] is False and ff['bubbleBody'] == 'The keys are on the table.',
          f"speech-fetch failure erased delivered bubble answer: {ff}")
    check(ff['speechHidden'] is False and ff['speechText'] == 'Speech is unavailable.',
          f"speech-fetch failure did not show separate status line: {ff}")

    pf = r['playFail']
    check(pf['hostHidden'] is False and 'Mounted groceries' in pf['hostText']
          and pf['beatText'] == 'Here is your shopping list.' and pf['restores'] == []
          and pf['bubbleHidden'] is True,
          f"playback failure erased delivered card answer: {pf}")
    check(pf['speechHidden'] is False and pf['speechText'] == 'Speech is unavailable.',
          f"playback failure did not show separate status line: {pf}")

    nf = r['noAnswerFail']
    check(nf['bubbleHidden'] is False and nf['bubbleBody'] == 'Microphone unavailable.'
          and nf['speechHidden'] is True,
          f"error before answer should use replacement bubble: {nf}")

    cf = r['continuationFail']
    check(cf['speechHiddenOnStart'] is True
          and cf['bubbleHidden'] is False and cf['bubbleBody'] == 'Microphone unavailable.'
          and cf['youHidden'] is True
          and cf['speechHidden'] is True and cf['speechText'] == '',
          f"continuation failure should show error bubble with speech status hidden: {cf}")

    cr = r['continuationReplySpeechFail']
    check(cr['bubbleHidden'] is False and cr['bubbleBody'] == 'Added milk to your shopping list.'
          and cr['speechHidden'] is False and cr['speechText'] == 'Speech is unavailable.'
          and cr['clearedOnNextStart'] is True,
          f"continuation speech failure should preserve continuation answer and clear on next start: {cr}")

    rf = r['continuationRaceFail']
    check(rf['modeWhileListening'] == 'listening'
          and rf['bubbleHidden'] is False and rf['bubbleBody'] == 'Microphone unavailable.'
          and rf['speechHidden'] is True
          and rf['bodyAfterStream'] == 'Microphone unavailable.',
          f"in-flight pull from prior reply leaked into continuation: {rf}")


def scenario_available_chores_opens_household_open_segment():
    r = _case('available_chores_opens_household_open_segment')
    if r is None:
        return
    av = r['availableRes']
    check(av['screen'] == 'chores' and av['segment'] == 'open'
          and av['openActive'] is True and av['mineActive'] is False,
          f"available chores did not open household 'open' segment: {av}")
    check(r['mineSegment'] == 'mine', f"chores did not open 'mine': {r['mineSegment']}")
    check(r['checkSegment'] == 'check', f"chores to check did not open 'check': {r['checkSegment']}")


def scenario_waiting_recheck_resume_merge_and_coalesce():
    r = _case('waiting_recheck_resume_merge_and_coalesce')
    if r is None:
        return
    check(r['closedReads'] == r['kidReads'] == 0, f'ineligible recheck: {r}')
    check(r['parallel'] and r['unforcedReads'] == 1, f'parallel/throttle failed: {r}')
    check(r['merge'] == 'Your First search options are ready', f'empty response lost board: {r}')
    check(r['initialMerge'] == 'Your Initial search options are ready', f'empty recheck lost board from open: {r}')
    check(r['newest'] == 'Your Second search options are ready' and r['deduped'] == 3, f'merge order/dedupe: {r}')
    check(r['inFlight'] == 1 and r['trailing'] == r['finalReads'] == 2, f'coalescing failed: {r}')


def scenario_waiting_recheck_defers_until_rest():
    r = _case('waiting_recheck_defers_until_rest')
    if r is None:
        return
    for row in r['results']:
        check(not row['errors'] and row['sheetOpened'] and row['untouched'], f'busy surface redrawn: {row}')
        expected = 'Approve the demo plan' if row['busy'] == 'brief-sheet' else 'Your Demo ' + row['busy'] + ' options are ready'
        check(row['line'] == expected, f'deferred greeting missing: {row}')


def scenario_waiting_shell_resume_hooks():
    r = _case('waiting_shell_visibility_runtime')
    if r is not None:
        check(r['hiddenRequests'] == r['stillHiddenRequests'] == 0, f'hidden waiting requested: {r}')
        check(r['requests'] == [True, False, True, True, True, True], f'resume force/flag handling: {r}')
        check(r['reconnected'] == 2 and r['streams'] == 3, f'closed/missing stream did not reconnect: {r}')
    src = open(APP_HTML, encoding='utf-8').read()
    stream = src[src.index('function connectStream()'):src.index('connectStream();', src.index('function connectStream()'))]
    check(re.search(r'event.data === "waiting"[\s\S]*?recheckWaiting\?\.\(\{ force: true \}\)', stream), 'stream waiting hook missing')
    resume = src[src.index("document.addEventListener('visibilitychange', () => {", src.index('function connectStream()')):]
    check('window.PwaHome?.recheckWaiting?.();' in resume[:resume.index("window.addEventListener('pageshow'")], 'visibility hook missing')
    check(re.search(r"pageshow'[\s\S]*?e.persisted[\s\S]*?recheckWaiting\?\.\(\{ force: true \}\)", resume), 'bfcache hook missing')
    check(re.search(r'fetchNotifications\(\);\s*\}\s*if \(streamNeedsReconnect\) connectStream\(\);', resume), 'stream reconnect still depends on driver')


def scenario_waiting_routine_refresh_preserves_greeting():
    r = _case('waiting_routine_refresh_preserves_greeting')
    if r is None:
        return
    check(r['bare'] == 'Ask anything.', f'routine refresh lost bare greeting: {r}')
    check(r['before'] == r['after'] == 'Your day', f'routine refresh lost runner-up: {r}')
    check(r['repeated'] == 'Ask anything.', f'repeated board took the lead again: {r}')


def scenario_waiting_return_greetings():
    r = _case('waiting_return_greetings')
    if r is None:
        return
    check(r['missionLine'] == 'Approve the plan for Demo dinner out', f"mission greeting: {r}")
    check(r['boardLine'] == r['afterRefresh'] == 'Your Demo dinner out options are ready', f"board greeting: {r}")
    check(r['params'] == {'project_id':'dinner', 'board_id':'restaurants'}, f"board target: {r}")
    check(r['secondOpen'] != r['boardLine'] and r['opens'] == 2 and r['extraReads'] == 0, f"once per return, no extra read: {r}")


def scenario_greeting_why_rules():
    r = _case('greeting_why_rules')
    if r is None:
        return
    check(r['underway'] == 'Why: drive underway' and 'Soccer drop-off' not in r['underway'],
          f"wrong underway why: {r['underway']!r}")
    check(r['waiting'] == 'Why: waiting on your yes' and 'Pip finished Dishes' not in r['waiting'],
          f"wrong waiting why: {r['waiting']!r}")
    check(r['soon'].startswith('Why: drive in ') and '26 min' in r['soon']
          and 'Moonkite practice' not in r['soon'] and 'Leave in' not in r['soon'],
          f"wrong soon drive why: {r['soon']!r}")
    check(r['soonNoId'].startswith('Why: drive in ') and '26 min' in r['soonNoId']
          and 'Swim meet' not in r['soonNoId'],
          f"wrong no-id soon drive why: {r['soonNoId']!r}")
    check(r['nextEvent'] == 'Why: next up today' and 'Dentist appointment' not in r['nextEvent'],
          f"wrong next event why: {r['nextEvent']!r}")
    check(r['dayFallback'] == 'Why: your day',
          f"wrong day fallback why: {r['dayFallback']!r}")


def scenario_child_card_routes_keep_own_projects_and_day():
    r = _case('child_card_routes_keep_own_projects_and_day')
    if r is None:
        return
    check(r['projects'] == 'projects' and r['houses'] == 0, f'child projects misrouted: {r}')
    check(r['dates'] == 0 and r['day'] == 'myday', f'child date offset changed: {r}')


def scenario_greeting_ignores_dated_brief_until_today_paints():
    r = _case('greeting_ignores_dated_brief_until_today_paints')
    if r is None:
        return
    check(r['waiting'] == 'Waiting for today', f'dated brief leaked into greeting: {r}')
    check(r['today'] == 'Today|Today', f'greeting did not select today: {r}')


def scenario_phone_action_reply_and_replacement():
    r = _case('phone_action_reply_and_replacement')
    if r is None:
        return
    check(r['initial']['count'] == 1 and r['initial']['target'] is None, str(r))
    check(r['initial']['href'] == 'https://waze.com/ul?q=Pretend%20Meadow&navigate=yes', str(r))
    check('Directions to Pretend Meadow' in r['initial']['text'] and r['initial']['otherLinkHidden'], str(r))
    check(r['withCard'] == {'count': 1, 'inCard': True, 'bubble': ''}, str(r))
    check(r['updated'] == 'tel:5550103333' and r['cleared'] == 0, str(r))


def main():
    scenarios = [v for k, v in sorted(globals().items()) if k.startswith('scenario_')]
    failed = 0
    for fn in scenarios:
        try:
            fn()
            print(f"  ok    {fn.__name__}")
        except AssertionError as e:
            print(f"  FAIL  {fn.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"  FAIL  {fn.__name__}: {type(e).__name__}: {e}")
            failed += 1
    shutil.rmtree(SCRATCH, ignore_errors=True)
    return 1 if failed else 0


def scenario_adopted_day_and_pushed_show():
    r = _case('adopted_day_and_pushed_show')
    if r is None:
        return
    check('The real brief sentence.' in (r['copy'] or ''), f'adopted day lost brief copy: {r}')
    check(r['swipeDots'] == 2 and r['swipeWhy'] == 'Why: next up today', f'adopted day shrank carousel: {r}')
    check(r['clearedBeforeMount'] and r['depth'] == 0 and r['hidden'], f'Show left pushed thread over home: {r}')
    check(r['homeHistory'] and r['fallback'], f'Show lost home history or fallback: {r}')


def scenario_show_from_argyle_overlay_at_root():
    r = _case('show_from_argyle_overlay_at_root')
    if r is None:
        return
    check(r['before']['depth'] == 0 and r['before']['state'].get('pwaOverlay') == 'argyle', f'wrong setup: {r}')
    check(r['immediateStamps'] == 0, f'home stamped before the overlay walk settled: {r}')
    check(r['landed'].get('pwaHome') and r['landed'].get('pwaFullApp'), f'root entry was not stamped: {r}')
    check(not r['landed'].get('pwaOverlay'), f'overlay marker leaked into landed root: {r}')
    check(r['overlayEntry'].get('pwaOverlay') == 'argyle' and not r['overlayEntry'].get('pwaHome'), f'forward overlay entry was stamped: {r}')


def scenario_stale_tomorrow_needs_falls_back_after_today_paints():
    r = _case('stale_tomorrow_needs_falls_back_after_today_paints')
    if r is None:
        return
    check(not r['staleShown'], f'tomorrow needs was adopted: {r}')
    check(r['fallback'], f'empty today left a blank card host: {r}')


def scenario_empty_async_mount_falls_back_and_stale_read_stays_retired():
    r = _case('empty_async_mount_falls_back_and_stale_read_stays_retired')
    if r is None:
        return
    check(r['waiting'] and r['fallback'] and r['staleSafe'], f'async card fallback failed: {r}')


def scenario_show_card_api_restores_before_app_navigation():
    r = _case('show_card_api_restores_before_app_navigation')
    if r is None:
        return
    check(r['shown'] and r['params'] == {'date':'tomorrow'}, f'wrong Show card: {r}')
    check(r['restoredBeforeView'] and r['restored'], f'app opened before restore: {r}')
    check(r['openHouse'] == {'screen':'chores', 'seg':'open'}, f'wrong full-app route: {r}')


def scenario_ask_context_and_about_line():
    r = _case('ask_context_and_about_line')
    if r is None:
        return
    check(r['onGreeting']['barHidden'] is True and r['onGreeting']['clearHidden'] is False
          and r['onGreeting']['inComposer'] is True
          and r['onGreeting']['placeholder'] == 'Ask about your day…'
          and r['onGreeting']['text'] == 'About: Your day'
          and r['onGreeting']['ariaLabel'] == 'Stop asking about this card',
          f"greeting About field wrong: {r['onGreeting']}")
    check(r['greetingPost'].get('context') == {'kind': 'card', 'card': 'day', 'params': {'date': 'today'}},
          f"greeting ask context wrong: {r['greetingPost']}")
    check(r['onChores'] == {
        'barHidden': True, 'clearHidden': False,
        'placeholder': 'Ask about chores…', 'text': 'About: Chores',
    }, f"chores About field wrong: {r['onChores']}")
    check(r['afterClear'] == {
        'barHidden': True, 'clearHidden': True, 'placeholder': 'Ask Argyle…',
    }, f"clear button did not reset About field: {r['afterClear']}")
    check('context' not in r['afterClearPost'], f"context sent after x clear: {r['afterClearPost']}")
    check(r['onLists'] == {
        'barHidden': True, 'clearHidden': False,
        'placeholder': 'Ask about lists…', 'text': 'About: Lists',
    }, f"new card did not restore About field: {r['onLists']}")
    check(r['afterDismiss'] == {
        'barHidden': True, 'clearHidden': True, 'placeholder': 'Ask Argyle…',
    }, f"dismiss did not clear About field: {r['afterDismiss']}")
    check('context' not in r['afterDismissPost'], f"context sent after dismiss: {r['afterDismissPost']}")
    check(r['onBuilt'] == {
        'barHidden': True, 'clearHidden': False,
        'placeholder': 'Ask about Before the moonkite trip…', 'text': 'About: Before the moonkite trip',
    }, f"built card About field wrong: {r['onBuilt']}")
    bctx = r['builtPost'].get('context')
    check(bctx and bctx.get('kind') == 'built_card'
          and bctx.get('card', {}).get('header', {}).get('title') == 'Before the moonkite trip',
          f"built card ask context wrong: {r['builtPost']}")


def scenario_remote_offer_outcomes_survive_recent_reopen():
    r = _case('remote_offer_outcomes_survive_recent_reopen')
    if r is None:
        return
    for row in r['results']:
        check(row['initial']['buttons'] == 1, f"offer was not initially enabled: {row}")
        check(row['unrelatedReads'] == 0 and row['streamReads'] == 1,
              f"DM change must fetch its messages exactly once: {row}")
        for stage in ('refreshed', 'reopened'):
            state = row[stage]
            if row['stage'] in ('inactive', 'sending') and stage == 'refreshed':
                continue
            check(state['buttons'] == 0 and state['outcome'] == 'Accepted on another phone.'
                  and state['active'] == row['initial']['active'],
                  f"remote outcome missing or late reply replaced selected card ({stage}): {row}")
        if row['stage'] == 'inactive':
            check(row['selected'] == 'lists', f"reconciliation replaced the selected card: {row}")
        check(row['refreshDelta'] == 1 and row['repeatedRefreshDelta'] == 1,
              f"remote outcome must refresh surfaces exactly once: {row}")
        if row['stage'] != 'active':
            check(row['repeatedReads'] == 0, f"resolved held offer triggered another idle read: {row}")
        check(row['offerPosts'] == 0, f"refresh executed an offer: {row}")
        check(all(0 < n <= 20 for n in row['limits']), f"unbounded offer pull: {row}")


def scenario_offer_pulls_are_bounded_and_only_when_needed():
    r = _case('offer_pulls_are_bounded_and_only_when_needed')
    if r is None:
        return
    check(r['idleReads'] == 0, f"no-offer held card triggered an idle read: {r}")
    check(r['heldReads'] == 1 and r['buttons'] == 1,
          f"offer outside bounded window must keep its last known state: {r}")
    check(all(0 < n <= 20 for n in r['limits']), f"unbounded offer pull: {r}")


def scenario_messages_show_receives_remote_offer_outcome():
    r = _case('messages_show_receives_remote_offer_outcome')
    if r is None:
        return
    for row in r['results']:
        check(row['initial'] == 1, f"Show did not display the offer: {row}")
        if row['source'] == 'refused':
            check(row['buttons'] == 1 and row['refreshDelta'] == 0 and not row['outcome'],
                  f"background DM refusal must leave the card intact: {row}")
        else:
            check(row['buttons'] == 0 and row['outcome'] == 'Accepted on another phone.'
                  and row['refreshDelta'] == 1,
                  f"Show missed remote acceptance or refreshed more than once: {row}")
        check(row['dmCalls'] == (0 if row['source'] == 'messages' else 1),
              f"Show must use only a personal DM or quietly resolve it: {row}")


def scenario_voice_screen_context_reaches_start_request():
    r = _case('voice_screen_context_reaches_start_request')
    if r is None:
        return
    check(r['greeting'].get('context') == {'kind': 'card', 'card': 'day', 'params': {'date': 'today'}},
          f"greeting voice context missing: {r}")
    check(r['catalog'].get('context') == {'kind': 'card', 'card': 'drive',
          'params': {'event_id': 'ev1', 'leg_id': 'leg1'}}, f"catalog voice context missing: {r}")
    check(r['composed'].get('context', {}).get('kind') == 'built_card'
          and r['composed']['context']['card']['header']['title'] == 'Ride notes',
          f"built voice context missing: {r}")
    check('context' not in r['cleared'] and 'context' not in r['dismissed'],
          f"voice context survived clear or dismiss: {r}")
    check(r['continuing'].get('context') == r['composed']['context']
          and 'context' not in r['continuingCleared'], f"voice continuation used stale screen context: {r}")
    check(r['modeAfterReadFailure'] == 'listening', f"offer refresh failure interrupted recording: {r}")


def scenario_offer_button_busy_double_tap_outcome_and_redraw():
    r = _case('offer_button_busy_double_tap_outcome_and_redraw')
    if r is None:
        return
    check(r['initial'] == {'count': 1, 'label': 'Ask Jordan to cover it?', 'underBeat': True},
          f"offer button initial render wrong: {r['initial']}")
    check(r['whileBusy']['disabled'] is True and r['whileBusy']['label'] == 'Working…'
          and r['whileBusy']['offerPosts'] == 1 and r['whileBusy']['postBody'] == {'message_id': 'a1'},
          f"offer busy / double-tap dedupe wrong: {r['whileBusy']}")
    check(r['afterDone'] == {'buttons': 0, 'outcomeText': 'Asked Jordan to cover it.', 'isDone': True},
          f"offer outcome replace wrong: {r['afterDone']}")
    check(r['afterStreamRedraw'] == {'buttons': 0, 'outcomeText': 'Asked Jordan to cover it.'},
          f"stream redraw re-showed button: {r['afterStreamRedraw']}")
    check(r['afterRecentReopen'] == {'buttons': 0, 'outcomeText': 'Asked Jordan to cover it.'},
          f"recent reopen re-showed button: {r['afterRecentReopen']}")
    check(r['preExistingPending'] == {'buttons': 0, 'outcomeText': 'Waiting on Jordan.', 'isPending': True},
          f"pre-existing pending outcome wrong: {r['preExistingPending']}")


def scenario_offer_http_error_and_network_error():
    r = _case('offer_http_error_and_network_error')
    if r is None:
        return
    check(r['afterNetErr'] == {'stillButton': True, 'disabled': False, 'label': 'Ask Jordan to cover it?'},
          f"network error did not re-enable button: {r['afterNetErr']}")
    check(r['afterNetRetry'] == {'buttons': 0, 'outcomeText': 'Asked Jordan to cover it.'},
          f"retry after network error failed: {r['afterNetRetry']}")
    check(r['after403'] == {'buttons': 0, 'outcomeText': 'Only a parent can do that.', 'hasWarning': True},
          f"HTTP 403 error path wrong: {r['after403']}")
    check(r['after403Recent'] == {'buttons': 0, 'outcomeText': 'Only a parent can do that.', 'hasWarning': True},
          f"HTTP 403 did not persist across recent reopen: {r['after403Recent']}")


def scenario_messages_offer_real_script_order_show_and_http_error_persistence():
    r = _case('messages_offer_real_script_order_show_and_http_error_persistence')
    if r is None:
        return
    check(r['showAfterAccept'] == {
        'isOpen': True, 'buttons': 0, 'outcomeText': 'Asked Jordan to cover it.',
    }, f"Show after accepting in Messages (real script order) showed old button: {r['showAfterAccept']}")
    check(r['redrawAfterAccept'] == {
        'buttons': 0, 'outcomeText': 'Asked Jordan to cover it.',
    }, f"Redraw from threadMessages after accepting in Messages restored button: {r['redrawAfterAccept']}")
    want403 = {'buttons': 0, 'outcomeText': 'Only a parent can do that.', 'hasWarning': True}
    check(r['msg403CachedRedraw'] == want403, f"403 did not persist in cached Messages redraw: {r['msg403CachedRedraw']}")
    check(r['msg403ServerRedraw'] == want403, f"403 did not persist across unchanged server redraw: {r['msg403ServerRedraw']}")
    check(r['msg403SecondSurface'] == want403, f"403 did not persist on Show (second surface): {r['msg403SecondSurface']}")
    check(r['home403ToMessages'] == want403, f"Argyle home 403 did not persist in Messages: {r['home403ToMessages']}")
    check(r['builtShowAfterAccept'] == {
        'isOpen': True, 'buttons': 0, 'outcomeText': 'Asked Jordan to cover it.',
    }, f"built_card Show after accepting in Messages (real script order) showed old button: {r['builtShowAfterAccept']}")
    check(r['offerPostIds'].count('msg-real-403') == 1 and r['offerPostIds'].count('msg-home-403') == 1,
          f"unexpected POST counts for 403 offers: {r['offerPostIds']}")


def scenario_messages_compact_card_offer_and_render_thread_survival():
    r = _case('messages_compact_card_offer_and_render_thread_survival')
    if r is None:
        return
    check(r['beforeTap'] == {
        'appBtnLabel': 'Ask <Jordan> to cover?',
        'noInjectedTag': True,
        'builtBtns': 0,
        'builtOutcomeText': 'Reminder added.',
    }, f"Messages compact card initial offer render wrong: {r['beforeTap']}")
    check(r['afterTap'] == {
        'offerPosts': [{'message_id': 'msg-app-1'}],
        'appBtns': 0,
        'appOutcomeText': 'Asked Jordan to cover it.',
    }, f"Messages compact card offer tap wrong: {r['afterTap']}")
    check(r['afterRedraw'] == {
        'appBtns': 0,
        'appOutcomeText': 'Asked Jordan to cover it.',
        'builtBtns': 0,
        'builtOutcomeText': 'Reminder added.',
    }, f"Messages offer outcome did not survive renderThread: {r['afterRedraw']}")


def scenario_notification_landing_on_off_kid_and_unknown():
    r = _case('notification_landing_on_off_kid_and_unknown')
    if r is None:
        return
    on = r['onRes']
    check(on['isOpen'] is True and on['mode'] == 'answer' and on['activeCard'] == 'chores',
          f"notification landing did not open chores card: {on}")
    check(on['beatLabel'] == 'From a notification' and on['aboutText'] == 'About: Chores',
          f"notification beat label or About wrong: {on}")
    check(on['mounts'] == [{'card': 'chores', 'params': {'segment': 'check'}}],
          f"notification mount params wrong: {on}")
    check(on['recentCards'] == [{'card': 'chores', 'params': {'segment': 'check'}}],
          f"notification card not pushed to recent: {on}")
    check(on['search'] == '?view=chores&keep=1' and on['hash'] == '#sec' and on['pwaHomeState'] is True,
          f"URL strip / history state wrong: {on}")
    check(r['offRes'] == {
        'isOpen': False,
        'search': '?view=chores&card=chores&card_segment=check',
        'hash': '#sec',
    }, f"Argyle home off changed routing/URL: {r['offRes']}")
    check(r['kidRes'] == {
        'isOpen': False,
        'search': '?card=day&card_date=today',
    }, f"kid changed routing/URL: {r['kidRes']}")
    check(r['unkRes'] == {
        'isOpen': True,
        'mode': 'greeting',
        'search': '?card=not_a_card&keep=2',
    }, f"unknown card was not ignored: {r['unkRes']}")


def scenario_calm_screen_hidden_defaults_and_asked_faint():
    r = _case('calm_screen_hidden_defaults_and_asked_faint')
    if r is None:
        return
    check(all(r['atRest'].values()), f"some resting clutter was not hidden: {r['atRest']}")
    check(r['afterAsk'] == {
        'youRowHidden': True,
        'beatLabelHidden': True,
        'faintHidden': False,
        'faintText': 'Show my lists',
        'composerHasAsked': True,
    }, f"asked question faint state wrong: {r['afterAsk']}")
    check(r['afterType'] == {'faintHidden': True, 'composerHasAsked': False},
          f"typing did not clear faint asked question: {r['afterType']}")


def scenario_shortcuts_tray_focus_blur_listening_and_tile_tap():
    r = _case('shortcuts_tray_focus_blur_listening_and_tile_tap')
    if r is None:
        return
    check(r['initialHidden'] is True, f"tray visible at rest: {r}")
    check(r['onFocusShown'] is True, f"tray did not show on focus: {r}")
    check(r['afterChipTap'] == {'activeCard': 'chores', 'trayHidden': True},
          f"chip tap while focused failed: {r['afterChipTap']}")
    check(r['refocusedShown'] is True and r['afterBlurHidden'] is True,
          f"tray blur hide failed: {r}")
    check(r['tileOrder'] == [
        {'card': 'built_card', 'kept': True, 'keptId': 'k1'},
        {'card': 'lists', 'kept': False, 'keptId': ''},
        {'card': 'chores', 'kept': False, 'keptId': ''},
    ], f"tray tile order wrong (want kept first, then dismissed, then recent): {r['tileOrder']}")
    check(r['duringListen'] == {'mode': 'listening', 'trayHidden': False, 'chipsHidden': False},
          f"tray not shown while listening: {r['duringListen']}")
    check(r['afterListenTile'] == {'stopsAdded': 1, 'mode': 'answer', 'activeCard': 'chores', 'trayHidden': True},
          f"tile tap during listening did not cancel talk and open card: {r['afterListenTile']}")
    check(r['afterListenCancel']['mode'] != 'recent' and r['afterListenCancel']['trayHidden'] is True,
          f"cancel listening wrong: {r['afterListenCancel']}")


def scenario_dismiss_swipe_down_next_candidate_and_bare():
    r = _case('dismiss_swipe_down_next_candidate_and_bare')
    if r is None:
        return
    check(r['firstCard'] == 'needs_you', f"unexpected initial candidate: {r}")
    check(r['afterDiagonal'] == 'needs_you', f"diagonal swipe wrongly dismissed: {r}")
    check(r['afterFirstDismiss']['mode'] == 'greeting'
          and r['afterFirstDismiss']['activeCard'] == 'drive'
          and r['afterFirstDismiss']['firstTile'] == 'needs_you',
          f"dismiss did not advance to next candidate or put dismissed first in strip: {r['afterFirstDismiss']}")
    check(r['bareState']['mode'] == 'greeting' and r['bareState']['activeCard'] == ''
          and r['bareState']['carouselHidden'] is True and r['bareState']['line'] != ''
          and r['bareState']['recentViewHidden'] is True,
          f"bare state after dismissing all candidates wrong: {r['bareState']}")
    check(r['afterAnswerDown'] == {'mode': 'greeting', 'activeCard': '', 'firstTile': 'lists'},
          f"swipe down on answer card wrong: {r['afterAnswerDown']}")
    check(r['afterAnswerSide'] == {'mode': 'greeting', 'activeCard': '', 'firstTile': 'chores'},
          f"sideways swipe on answer card wrong: {r['afterAnswerSide']}")


def scenario_down_swipe_respects_card_scroll_position():
    r = _case('down_swipe_respects_card_scroll_position')
    if r is None:
        return
    for row in r['results']:
        check(row['before'] and not row['errors'], f"card setup failed: {row}")
        should_change = row['sideways'] or (row['startTop'] == 0 and row['endTop'] == 0)
        check((row['after'] != row['before']) == should_change,
              f"card swipe ignored scroll position or blocked sideways swipe: {row}")
        if row['mode'] == 'answer':
            check(row['afterMode'] == ('greeting' if should_change else 'answer'),
                  f"answer swipe left wrong mode: {row}")


def scenario_down_swipe_respects_sheet_scroll_position():
    r = _case('down_swipe_respects_sheet_scroll_position')
    if r is None:
        return
    for row in r['results']:
        check(row['opened'] and not row['errors'], f"sheet setup failed: {row}")
        check(row['closed'] == (row['startTop'] == 0 and row['endTop'] == 0),
              f"sheet swipe ignored scroll position: {row}")


def scenario_summary_clip_sheet_moves_same_node_and_short_card_no_sheet():
    r = _case('summary_clip_sheet_moves_same_node_and_short_card_no_sheet')
    if r is None:
        return
    check(r['shortCardSheetHidden'] is True, f"non-summary card opened sheet or clipped: {r}")
    check(r['interactiveResult'] == {'innerClicks': 1, 'sheetHidden': True},
          f"interactive button inside summary card failed or opened sheet: {r['interactiveResult']}")
    check(r['openedSheet'] == {
        'sheetHidden': False, 'fullInSheet': True, 'summaryRestored': True, 'hostEmpty': True, 'sheetTitle': 'Lists',
    }, f"sheet open did not swap summary for full mount: {r['openedSheet']}")
    check(r['closedByX'] == {'sheetHidden': True, 'summaryReturned': True, 'sheetEmpty': True},
          f"sheet close via x did not restore summary: {r['closedByX']}")
    check(r['reopenedForSwipe'] is True and r['closedBySwipe'] == {'sheetHidden': True, 'summaryReturned': True},
          f"sheet close via swipe down failed: {r}")
    check(r['reopenedForBack'] is True and r['closedByBack'] == {'sheetHidden': True, 'summaryReturned': True},
          f"sheet close via Back failed: {r}")


def scenario_offer_suggestion_see_link_opens_sheet_and_outcome_replaces():
    r = _case('offer_suggestion_see_link_opens_sheet_and_outcome_replaces')
    if r is None:
        return
    check(r['suggestionState']['hasOfferBtn'] is True
          and r['suggestionState']['seeLinkHidden'] is False
          and r['suggestionState']['seeLinkText'].lower().startswith('see ')
          and r['suggestionState']['cardHostHidden'] is True,
          f"offer suggestion state wrong: {r['suggestionState']}")
    check(r['sheetOpened'] == {'overlayHidden': False, 'sameNodeInSheet': True},
          f"see link did not open sheet with mounted node: {r['sheetOpened']}")
    check(r['sheetClosed'] == {'overlayHidden': True, 'sameNodeReturned': True, 'cardHostStillHidden': True},
          f"sheet close from see link wrong: {r['sheetClosed']}")
    check(r['afterOutcome'] == {
        'offerBtns': 0, 'outcomeText': 'Asked Jordan to cover it.',
        'seeLinkHidden': True, 'cardHostHidden': False,
    }, f"outcome did not replace button and reveal card: {r['afterOutcome']}")


def scenario_carried_nits_track_offer_early_return_and_remote_error_no_refresh():
    r = _case('carried_nits_track_offer_early_return_and_remote_error_no_refresh')
    if r is None:
        return
    check(r['dmCallsAfterResolved'] == 0 and r['dmCallsAfterEmptyId'] == 0,
          f"trackMessageOffer did not return early: {r}")
    check(r['remoteError'] == {
        'refreshDelta': 0, 'buttons': 0, 'outcomeText': 'Jordan is busy.', 'isError': True,
    }, f"remote error outcome refreshed today or rendered wrong: {r['remoteError']}")


def scenario_visual_viewport_keyboard_inset_focus_blur_noise_and_missing():
    r = _case('visual_viewport_keyboard_inset_focus_blur_noise_and_missing')
    if r is None:
        return
    check(r['afterNoise'] == {'kb': '0px', 'hasClass': False},
          f"toolbar noise (<80px) wrongly set keyboard inset: {r['afterNoise']}")
    check(r['withKeyboard'] == {'kb': '300px', 'hasClass': True},
          f"300px keyboard did not set --ah-kb and .ah-kb-open: {r['withKeyboard']}")
    check(r['withScrollOffset'] == {'kb': '300px', 'hasClass': True},
          f"visualViewport scroll with offsetTop wrong: {r['withScrollOffset']}")
    check(r['afterBlur'] == {'kb': '0px', 'hasClass': False},
          f"blur did not clear --ah-kb and .ah-kb-open: {r['afterBlur']}")
    check(r['listenerBalance']['addCount'] >= 2
          and r['listenerBalance']['removeCount'] == r['listenerBalance']['addCount'],
          f"visualViewport listeners not cleaned up on close: {r['listenerBalance']}")
    check(r['missingFocused'] == {'kb': '0px', 'hasClass': False},
          f"missing visualViewport behaved unexpectedly: {r['missingFocused']}")


def scenario_sheet_title_sr_only_when_card_header_repeats_title():
    r = _case('sheet_title_sr_only_when_card_header_repeats_title')
    if r is None:
        return
    check(r['daySheet'] == {
        'titleText': 'Your day',
        'titleSrOnly': True,
        'sheetHasSrClass': True,
        'titleFocused': True,
        'closeHidden': False,
    }, f"day sheet title was not visually hidden as sr-only focus target: {r['daySheet']}")
    check(r['afterDayClose'] == {'titleSrOnly': False, 'sheetHasSrClass': False},
          f"closing day sheet did not clear sr-only title classes: {r['afterDayClose']}")
    check(r['listsSheet'] == {
        'titleText': 'Lists',
        'titleSrOnly': False,
        'sheetHasSrClass': False,
        'titleFocused': True,
    }, f"non-repeating lists sheet title was wrongly hidden: {r['listsSheet']}")


def scenario_sheet_keeps_live_brief_refresh_and_greeting_sheet_survives_update():
    r = _case('sheet_keeps_live_brief_refresh_and_greeting_sheet_survives_update')
    if r is None:
        return
    check(r['answerBeforeRefresh'] == {'sheetOpen': True, 'hasOld': True, 'hostEmpty': True},
          f"answer day sheet failed to open: {r['answerBeforeRefresh']}")
    check(r['answerAfterRefresh'] == {
        'sheetOpen': True, 'hasFresh': True, 'hasOld': False, 'hostEmpty': True, 'scheduleCount': 1,
    }, f"open answer day sheet lost live brief refresh: {r['answerAfterRefresh']}")
    check(r['answerAfterClose'] == {'sheetHidden': True, 'sheetEmpty': True, 'hostHasFresh': True},
          f"closing answer sheet did not return refreshed day to summary host: {r['answerAfterClose']}")
    check(r['answerRefreshAfterClose'] == {'hostHasPostClose': True, 'sheetEmpty': True},
          f"post-close brief refresh did not land in summary host: {r['answerRefreshAfterClose']}")
    check(r['greetingBeforeRefresh'] == {'sheetOpen': True, 'hasMorning': True, 'hostEmpty': True},
          f"greeting day sheet failed to open: {r['greetingBeforeRefresh']}")
    check(r['greetingAfterRenderRefresh'] == {
        'sheetOpen': True, 'hasUpdated': True, 'hostEmpty': True, 'scheduleCount': 1,
    }, f"greeting sheet did not survive render+onBriefUpdated: {r['greetingAfterRenderRefresh']}")
    check(r['greetingAfterDirectUpdate'] == {'sheetOpen': True, 'hasUpdated': True, 'hostEmpty': True},
          f"greeting sheet closed on direct onBriefUpdated with same candidate: {r['greetingAfterDirectUpdate']}")
    check(r['greetingAfterBack'] == {'sheetHidden': True, 'sheetEmpty': True, 'hostHasUpdated': True},
          f"Back did not return refreshed greeting card to summary host: {r['greetingAfterBack']}")
    check(r['greetingAfterCandidateChange'] == {
        'reopenedBeforeChange': True, 'sheetKeptOnChange': True, 'sheetHidden': True,
        'activeCard': 'needs_you', 'hostHasNeeds': True,
    }, f"changed greeting candidate yanked the open sheet or did not mount after Back: {r['greetingAfterCandidateChange']}")


def scenario_clipped_card_keyboard_expand_button_and_focus_return():
    r = _case('clipped_card_keyboard_expand_button_and_focus_return')
    if r is None:
        return
    check(r['unclippedState'] == {
        'hasBtn': True, 'tag': 'BUTTON', 'hidden': True,
        'hasClipClass': False, 'cssHasClipRule': False, 'jsHasSyncClip': False,
    }, f"non-summary card or clip removal wrong: {r['unclippedState']}")
    c = r['summaryBtnState']
    check(c['hidden'] is False and c['label'] == 'Show all of Lists'
          and 'Show all' in c['text'] and c['minH'] >= 44 and c['minW'] >= 44,
          f"summary Show all button metadata/target wrong: {c}")
    check(r['afterEnter'] == {'sheetOpen': True, 'fullInSheet': True, 'titleFocused': True},
          f"Enter on Show all did not open full sheet: {r['afterEnter']}")
    check(r['afterEscape'] == {'sheetHidden': True, 'summaryReturned': True, 'focusReturned': True},
          f"Escape did not close sheet and return summary + focus: {r['afterEscape']}")
    check(r['afterSpace'] == {'sheetOpen': True, 'fullInSheet': True},
          f"Space on Show all did not open full sheet: {r['afterSpace']}")
    check(r['afterCloseBtn'] == {'sheetHidden': True, 'summaryReturned': True, 'focusReturned': True},
          f"Close button did not return summary + focus: {r['afterCloseBtn']}")
    check(r['tapStillWorks'] is True, "tap-anywhere expansion on summary stopped working")
    check(r['afterMoreEvent'] == {'sheetOpen': True, 'fullInSheet': True},
          f"pwa-card-show-all did not open full sheet: {r['afterMoreEvent']}")
    check(r['afterMoreClose'] == {'sheetHidden': True, 'focusReturned': True},
          f"closing sheet from N more did not return focus: {r['afterMoreClose']}")
    check(r['unplannedMealBtnHidden'] is True and r['unplannedMealTapIgnored'] is True,
          f"unplanned meal did not hide Show all or block tap: {r}")


def scenario_greeting_why_reachable_in_sheet_even_when_unclipped():
    r = _case('greeting_why_reachable_in_sheet_even_when_unclipped')
    if r is None:
        return
    rest = r['atRest']
    check(rest['whyRowHidden'] is True and rest['hostClipped'] is False
          and rest['btnVisible'] is True and rest['btnAtFade'] is False
          and rest['btnText'] != '' and 'Drive' in rest['btnLabel'],
          f"unclipped greeting card at rest wrong: {rest}")
    gs = r['inGreetingSheet']
    check(gs['sheetOpen'] is True and gs['sameNode'] is True
          and gs['whyHidden'] is False and gs['whyText'] == 'Why this card: drive in 26 min',
          f"greeting sheet did not show why reason: {gs}")
    check(r['afterGreetingClose'] == {'sheetHidden': True, 'whyHidden': True, 'focusReturned': True},
          f"closing greeting sheet did not hide why or restore focus: {r['afterGreetingClose']}")
    check(r['inAnswerSheet'] == {'sheetOpen': True, 'whyHidden': True, 'whyText': ''},
          f"answer card sheet wrongly showed greeting why line: {r['inAnswerSheet']}")


def scenario_sheet_then_destination_back_matches_surface():
    r = _case('sheet_then_destination_back_matches_surface')
    if r is None:
        return
    check(r['sheetOpened']['homeOpen'] is True and r['sheetOpened']['sheetOpen'] is True
          and r['sheetOpened']['sheetMarker'] is True, f"sheet did not open: {r['sheetOpened']}")
    check(r['afterDiscuss'] == {
        'homeOpen': False, 'depth': 1, 'sheetOpen': False, 'home': False,
        'sheetMarker': False, 'fullApp': False, 'screen': 'thread',
    }, f"destination push from an open sheet is wrong: {r['afterDiscuss']}")
    check(r['firstBack'] == {
        'homeOpen': False, 'depth': 0, 'sheetOpen': False, 'home': False,
        'sheetMarker': False, 'fullApp': True, 'screen': None,
    }, f"first Back left a stale sheet entry: {r['firstBack']}")
    check(r['secondBack']['homeOpen'] is True and r['secondBack']['home'] is True
          and r['secondBack']['sheetMarker'] is False and r['secondBack']['sheetOpen'] is False,
          f"second Back did not return to Argyle home: {r['secondBack']}")


def scenario_continuation_keeps_card_on_screen():
    r = _case('continuation_keeps_card_on_screen')
    if r is None:
        return
    st = r['onStarting']
    check(st['mode'] == 'answer' and st['answerHidden'] is False and st['listenHidden'] is True
          and st['hostHidden'] is False and 'Groceries list' in st['hostText']
          and st['stripPresent'] is True and st['stripHidden'] is False and st['sendDisabled'] is True,
          f"continuation starting broke answer/strip state: {st}")
    ls = r['onListening']
    check(ls['mode'] == 'answer' and ls['answerHidden'] is False and ls['listenHidden'] is True
          and ls['hostHidden'] is False and 'Groceries list' in ls['hostText']
          and ls['beatText'] == 'Here is your shopping list.' and ls['askedText'] == 'Show groceries'
          and ls['stripHidden'] is False and ls['stripStatus'] == 'Listening…'
          and ls['sendDisabled'] is False and ls['sendHasBtnClass'] and ls['cancelHasBtnClass'],
          f"continuation listening did not keep card + strip: {ls}")
    check(r['listeningOrb'] == {'state': 'listening', 'level': 0.62},
          f"compact orb did not receive listening level: {r['listeningOrb']}")
    th = r['onThinking']
    check(th['mode'] == 'answer' and th['hostHidden'] is False and 'Groceries list' in th['hostText']
          and th['stripHidden'] is False and th['stripStatus'] == 'Thinking…' and th['sendDisabled'] is True
          and r['donesAfterSend'] == 1 and r['thinkingOrb']['state'] == 'thinking',
          f"inline Send/Thinking state wrong: {th}, dones={r['donesAfterSend']}, orb={r['thinkingOrb']}")
    ac = r['afterCancel']
    check(ac['mode'] == 'answer' and ac['hostHidden'] is False and 'Groceries list' in ac['hostText']
          and ac['beatText'] == 'Here is your shopping list.' and ac['askedText'] == 'Show groceries'
          and ac['stripHidden'] is True and r['stopsAfterCancel'] >= 1
          and r['cancelOrb']['state'] == 'idle' and r['restoresA'] == [],
          f"Cancel did not keep card and hide strip: {ac}, orb={r['cancelOrb']}, restores={r['restoresA']}")
    acs = r['afterCancelStream']
    check(acs['mode'] == 'answer' and acs['hostHidden'] is False and 'Groceries list' in acs['hostText'],
          f"stream after Cancel blanked the card: {acs}")
    ns = r['afterNoSpeech']
    check(ns['mode'] == 'answer' and ns['hostHidden'] is False and 'Groceries list' in ns['hostText']
          and ns['stripHidden'] is True and r['noSpeechOrb']['state'] == 'idle' and r['restoresB'] == [],
          f"no-speech idle did not keep card: {ns}, orb={r['noSpeechOrb']}, restores={r['restoresB']}")
    se = r['afterSilentError']
    check(se['mode'] == 'answer' and se['hostHidden'] is False and 'Groceries list' in se['hostText']
          and se['stripHidden'] is True and se['bubbleHidden'] is True and se['speechHidden'] is True
          and r['errorOrb']['state'] == 'idle' and r['restoresC'] == [],
          f"silent continuation error did not keep card: {se}, orb={r['errorOrb']}, restores={r['restoresC']}")
    tr = r['afterTranscript']
    check(tr['mode'] == 'answer' and tr['askedText'] == 'What is for dinner?'
          and tr['beatText'] == 'Thinking…' and 'listening' not in r['modesSeen'],
          f"new transcript flashed listening or did not enter Thinking: {tr}, modes={r['modesSeen']}")
    sr = r['afterSecondReply']
    check(sr['mode'] == 'answer' and sr['stripHidden'] is True
          and sr['bubbleHidden'] is False and sr['bubbleBody'] == 'Tacos are on the menu tonight.'
          and sr['askedText'] == 'What is for dinner?',
          f"second reply did not replace card cleanly: {sr}")
    dh = r['duringHold']
    check(dh['mode'] == 'listening' and dh['listenHidden'] is False and dh['stripHidden'] is True,
          f"hold-to-talk did not keep full listening view: {dh}")
    sd = r['afterSwipeDismiss']
    check(sd['mode'] == 'greeting' and sd['stripHidden'] is True and sd['stops'] >= 1
          and sd['greetingLine'] == 'Ask anything.',
          f"swipe-down dismiss during inline strip failed: {sd}")
    sf = r['afterStopThenFail']
    check(sf['mode'] == 'answer' and sf['hostHidden'] is False and 'Groceries list' in sf['hostText']
          and sf['stripHidden'] is True and sf['bubbleHidden'] is True and sf['speechHidden'] is True,
          f"stop-then-fail continuation error did not keep card: {sf}")


def scenario_suggestion_actions_stay_visible_then_leave_home():
    r = _case('suggestion_actions_stay_visible_then_leave_home')
    if r is None:
        return
    check(r['failedStillThere'], 'a failed answer removed the follow-up')
    check(r['thanks'] == "Glad you liked it. I'll remember.", 'the thank-you did not stay visible')
    check(r['movedToDay'] and r['lateDidNotRestore'], 'a late open put the answered follow-up back')
    check(r['freshResponseWins'], 'a new successful open did not supply the replacement follow-up')
    check(r['redrawRemovesAnswered'], 'a greeting redraw kept the answered follow-up')
    for action, label in zip(r['actions'], ('Saved', 'Not for us.', 'Planned', 'Waiting for a yes')):
        check(action['noAutoPlan'], f"a suggested idea opened its plan on load: {action}")
        check(action['stillOfferedAfterFailure'], f"a failed action removed its suggestion: {action}")
        check(label in action.get('result', ''), f"the action result did not stay visible: {action}")
        check(action['gone'], f"the acted-on idea came back: {action}")
    for action in r['sheetActions']:
        check(action['opened'] and not action['errors'], f"the raised sheet did not open cleanly: {action}")
        if action['saveAt'] == 'ordinary':
            check(action['planCalls'] == 3, f"an ordinary idea lost its plan step: {action}")
        else:
            check(action['planCalls'] == 0 and action['gone'], f"the sheet lost the suggestion context: {action}")


def scenario_suggestion_rest_lead_remount_plan_dismiss_and_member_switch():
    r = _case('suggestion_rest_lead_remount_plan_dismiss_and_member_switch')
    if r is None:
        return
    for item in r['restResults']:
        check(item['untouchedWhileBusy'] is True, f"lead suggestion interrupted {item['busy']}: {item}")
        check(item['afterRestLine'] == f"Pip reached a milestone: Demo {item['busy']}",
              f"lead suggestion did not come forward after {item['busy']}: {item}")
        check(item['afterRestWhy'] == 'Why: worth celebrating', f"celebration why wrong: {item}")
    check(r['beforeNonLeadCard'] == 'day' and r['afterNonLeadCard'] == 'day',
          f"non-lead suggestion moved the person: {r['beforeNonLeadCard']} -> {r['afterNonLeadCard']}")
    check(r['afterSwipeSideways'] == {
        'activeCard': 'suggestion',
        'line': '2 years ago this week: Autumn recital.',
        'why': 'Why: from your photos',
        'dismissPosts': 0,
    }, f"sideways swipe to non-lead memory wrong: {r['afterSwipeSideways']}")
    check(r['whyIdea'] == 'Why: an idea for you all', f"idea why wrong: {r['whyIdea']}")
    check(r['sameAfterRepeat'] is True, "same suggestion remounted its card")
    check(r['survivedNullWhileOpen'] is True, "open plan did not survive suggestion: null")
    check(r['survivedFailedOpen'] is True, "failed open changed held suggestion")
    check(r['clearedAfterNullAtRest'] is True, "suggestion: null at rest did not clear suggestion")
    check(r['whyFollowup'] == 'Why: after your plan', f"followup why wrong: {r['whyFollowup']}")
    check(r['dismissPosts'] == 1, f"dismiss must post once: {r['dismissPosts']}")
    check(r['recentCardsAfterNoteDismiss'] == [] and r['trayTilesAfterNoteDismiss'] == [],
          f"dismissed note without catalog card appeared in Recent: {r['recentCardsAfterNoteDismiss']} / {r['trayTilesAfterNoteDismiss']}")
    check(r['staysAwayUntilReopen'] is True, "dismissed note did not stay away")
    check(r['recentAfterCatalogDismiss'] == ['fun'] and r['catalogDismissPosts'] == 1,
          f"catalog suggestion dismiss/Recent wrong: {r['recentAfterCatalogDismiss']} / {r['catalogDismissPosts']}")
    check(r['planStayedClosedInRecent'], 'a suggested idea opened its plan when reopened from Recent')
    check(r['switchedImmediately'] == 'day', f"member switch did not clear suggestion: {r['switchedImmediately']}")
    check(r['afterLateOldReply']['activeCard'] == 'day'
          and 'Old member celebration' not in r['afterLateOldReply']['line'],
          f"late old-member suggestion leaked into new member: {r['afterLateOldReply']}")


if __name__ == '__main__':
    sys.exit(main())
