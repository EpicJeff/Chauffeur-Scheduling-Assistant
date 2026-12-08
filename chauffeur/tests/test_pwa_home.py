"""Argyle home screen (static/pwa_home.js), checked by RUNNING it under jsdom.

Fresh window per case, runScripts 'outside-only', url http://localhost/app.
Page globals match app.html: `apiBase` (const), `selectedMemberId`, `currentView`,
`membersData` (let) are script-level lexical globals, not window properties, so a
module that reads `window.apiBase` fails here as it would on the phone.

Pinned (docs/design/argyle-home.md, docs/design/argyle-home-plan.md Task 3):
  * builds ONE `#pwa-home` lazily on open; no tab bar while shown; posts
    `api/usage` `{type:'app_tab', category:'argyle_home'}` via apiBase (never
    root-relative);
  * suggestion chips are My day, Who's driving, Dinner, Chores, Lists;
    catalog chips route through `pwaCardMatch` (instant card, no DM POST);
    "Dinner" sends "What's for dinner?" to the Argyle DM; unmatched typed text
    posts to the Argyle DM;
  * reply with `app_card` mounts through `PwaCards.mount(card, host, params)`
    and restores the previous mount on swap/dismiss/close; unregistered or null
    mount shows the card's title with "Open in the app"; plain text reply shows
    a bubble with "Open in the app";
  * greeting uses `pwaGreetingCandidates` with Argyle's line, "Why this card",
    and horizontal swipe to the runner-up;
  * recent cards strip keeps newest-first order (capped at 4) via
    `pwaRecentPush`, and dismissing a card lets you pull/swipe it back;
  * "App" button and upward swipe open the full app (tab bar back, `setView`),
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
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pwa_pure import STATIC, check  # noqa: E402

MODULE = os.path.join(STATIC, 'pwa_home.js')
CARDS_MOD = os.path.join(STATIC, 'pwa_cards.js')
SHELL_MOD = os.path.join(STATIC, 'pwa_shell.js')
SCRATCH = tempfile.mkdtemp(prefix='chauffeur_pwa_home_run_')

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM, VirtualConsole } = require('jsdom');
const [,, homePath, cardsPath, shellPath, casesPath] = process.argv;
const cases = JSON.parse(fs.readFileSync(casesPath, 'utf8'));
const homeSrc = fs.existsSync(homePath) ? fs.readFileSync(homePath, 'utf8') : null;
const cardsSrc = fs.readFileSync(cardsPath, 'utf8');
const shellSrc = fs.readFileSync(shellPath, 'utf8');

const HTML = '<!doctype html><html data-audience="adult" data-theme="light"><body>'
  + '<header><span id="pwa-header-date"></span><button id="pwa-identity"></button></header>'
  + '<div id="pwa-covered">'
  + '<div id="myday-container"><div id="myday-content"><div class="pwa-brief-day"></div></div></div>'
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
      if (ctx.dmStatus === 500) return res(500, { detail: 'server down' });
      return res(200, { id: 'dm_argyle', kind: 'dm', member_ids: ['parent', 'argyle'] });
    }
    if (method === 'POST' && call.url === 'ingress/api/channels/dm_argyle/messages') {
      if (ctx.postStatus === 503) return res(503, { detail: 'down' });
      ctx.msgSeq += 1;
      return res(200, { id: 'u' + ctx.msgSeq, sender_member_id: body && body.sender_member_id, body: body && body.body });
    }
    if (method === 'GET' && call.url === 'ingress/api/channels/dm_argyle/messages?limit=20') {
      return res(200, ctx.messages);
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
  };
  current = ctx;
  const vc = new VirtualConsole();
  vc.on('jsdomError', e => ctx.errors.push(String(e && e.message || e)));
  const dom = new JSDOM(HTML, { url: 'http://localhost/app', runScripts: 'outside-only', virtualConsole: vc });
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

  new vm.Script(cardsSrc, { filename: 'pwa_cards.js' }).runInContext(vmc);
  new vm.Script(shellSrc, { filename: 'pwa_shell.js' }).runInContext(vmc);
  if (homeSrc === null) throw new Error('static/pwa_home.js is missing, window.PwaHome undefined');
  try { new vm.Script(homeSrc, { filename: 'pwa_home.js' }).runInContext(vmc); }
  catch (e) { throw new Error('static/pwa_home.js threw on load: ' + String(e && e.stack || e)); }
  if (!w.PwaHome) throw new Error('static/pwa_home.js loaded but window.PwaHome is undefined');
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

const RUN = {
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

    // "Dinner" -> no catalog card -> posts "What's for dinner?" to Argyle DM
    chip('Dinner').click();
    await flush();
    const dinnerPosts = ctx.calls.filter(c => c.method === 'POST' && /\/messages$/.test(c.url));

    // Unmatched typed text -> posts to Argyle DM, stays silent (no voice start)
    const input = w.document.querySelector('#pwa-home .ah-input');
    const form = w.document.querySelector('#pwa-home .ah-composer');
    input.value = 'Did Pip bring cleats home?';
    form.dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true }));
    await flush();
    const allPosts = ctx.calls.filter(c => c.method === 'POST' && /\/messages$/.test(c.url));
    return { afterMyDay, afterDriving, dinnerPosts, allPosts, voiceStarts: ctx.starts.length, errors: ctx.errors };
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
    const now = new Date();
    const soonStart = new Date(now.getTime() + 35 * 60000).toISOString();
    const soonEnd = new Date(now.getTime() + 65 * 60000).toISOString();
    const { w, ctx } = fresh({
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
    };
    // Swipe left on the carousel to show the runner-up
    const carousel = w.document.querySelector('#pwa-home .ah-carousel');
    touch(w, carousel, 'touchstart', 300, 350);
    touch(w, carousel, 'touchend', 160, 352);
    await flush();
    const swiped = {
      why: w.document.querySelector('#pwa-home .ah-why-text')?.textContent?.trim() || '',
      activeDot: Array.from(w.document.querySelectorAll('#pwa-home .ah-dots i')).findIndex(el => el.classList.contains('on')),
    };
    return { initial, swiped, errors: ctx.errors };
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
    // Dismiss current card via swipe -> enters recent view, swipe back restores it
    const dismissBtn = w.document.querySelector('#pwa-home .ah-card-dismiss');
    if (dismissBtn) dismissBtn.click();
    await flush();
    const afterDismiss = {
      mode: w.document.getElementById('pwa-home').dataset.mode,
      tiles: Array.from(w.document.querySelectorAll('#pwa-home .ah-recent-tile')).map(b => b.dataset.card),
    };
    const stage = w.document.querySelector('#pwa-home .ah-swipe-stage');
    if (stage) {
      touch(w, stage, 'touchstart', 260, 420);
      touch(w, stage, 'touchend', 140, 422);
      await flush();
    }
    const afterSwipeBack = {
      mode: w.document.getElementById('pwa-home').dataset.mode,
      activeCard: w.document.getElementById('pwa-home').dataset.activeCard || '',
    };
    return { tilesBeforeDismiss, afterDismiss, afterSwipeBack, errors: ctx.errors };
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
    // "Dinner" goes to Argyle -> offline bubble
    chip('Dinner').click();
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
    'builds_once_no_tab_bar_and_usage',
    'chips_and_unmatched_text_routing',
    'reply_app_card_mount_and_fallback_and_plain_bubble',
    'greeting_why_and_swipe_runner_up',
    'recent_strip_order_cap_and_dismiss',
    'app_button_swipe_up_and_back_returns',
    'offline_bubble_and_chips_still_work',
    'orb_tap_types_and_hold_talks',
    'switch_off_and_kid_keep_todays_app',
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
    cases = os.path.join(SCRATCH, 'cases.json')
    with open(cases, 'w', encoding='utf-8') as f:
        json.dump(CASES, f)
    proc = subprocess.run(
        [node, harness, MODULE, CARDS_MOD, SHELL_MOD, cases],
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
    check(len(r['dinnerPosts']) == 1 and r['dinnerPosts'][0]['body']['body'] == "What's for dinner?",
          f"Dinner did not post What's for dinner?: {r['dinnerPosts']}")
    check(len(r['allPosts']) == 2 and r['allPosts'][1]['body']['body'] == 'Did Pip bring cleats home?',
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
    check('Pip finished Dishes' in r['initial']['why'], f"wrong initial why: {r['initial']}")
    check(r['initial']['dots'] >= 2 and r['initial']['runner'] != '', f"missing runner-up hint: {r['initial']}")
    check(r['swiped']['activeDot'] == 1 and 'Moonkite practice' in r['swiped']['why'],
          f"swipe did not advance to runner-up: {r['swiped']}")


def scenario_recent_strip_order_cap_and_dismiss():
    r = _case('recent_strip_order_cap_and_dismiss')
    if r is None:
        return
    check(r['tilesBeforeDismiss'] == ['chores', 'tasks', 'lists', 'plan_day'],
          f"recent strip order/cap wrong: {r['tilesBeforeDismiss']}")
    check(r['afterDismiss']['mode'] == 'recent' and r['afterDismiss']['tiles'] == ['chores', 'tasks', 'lists', 'plan_day'],
          f"dismiss did not show recent view: {r['afterDismiss']}")
    check(r['afterSwipeBack']['mode'] == 'answer' and r['afterSwipeBack']['activeCard'] == 'chores',
          f"swipe back did not restore dismissed card: {r['afterSwipeBack']}")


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


if __name__ == '__main__':
    sys.exit(main())
