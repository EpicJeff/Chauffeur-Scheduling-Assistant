"""Built cards on the phone (static/pwa_built_card.js, pwa_home.js, app.html),
checked by RUNNING them under jsdom.

Covers (docs/design/argyle-home-plan.md Task 8):
  * every part type renders (header, number, facts with member colour, list
    with/without ref, times, people, image avatar/moment/board, note, "as of");
  * XSS strings like `<img src=x onerror=...>` stay literal text (zero img);
  * tick box appears ONLY on list items with ref, routes through choreDone /
    completeHouseholdTask / houseCheckItem, and reverts on failure;
  * each button kind dispatches its callback; propose POSTs base()-relative
    `api/me/card_proposal` with `{label, action_type, summary, payload}` (no
    `kind`), draws the returned proposal card, and shows refusals in the beat;
  * Keep button shown ONLY when `pwaBuiltKeepable`; Keep POSTs kept_cards,
    turns to "Kept", adds kept chip after fixed chips, and stores built card
    in recent strip for offline redraw;
  * kept cards load on open, draw stored card at once then POST refresh (offline
    keeps stored), and long-press (500ms touch & mouse, no window.confirm) opens
    the confirm sheet "Remove this card?" where Remove sends DELETE;
  * greeting offers newest insight built card as a runner-up (never first) with
    `Why: <insight.title>`;
  * Messages `renderCard` renders `built_card` compact (title + Show), opening
    Argyle home when on or drawing inline when off.

Run from chauffeur/ with HA_BASE_URL unset:  python tests/test_pwa_built_card.py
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
BUILT_MOD = os.path.join(STATIC, 'pwa_built_card.js')
CLOCK_MOD = os.path.join(STATIC, 'pwa_clock.js')
CARDS_MOD = os.path.join(STATIC, 'pwa_cards.js')
SHELL_MOD = os.path.join(STATIC, 'pwa_shell.js')
HOME_MOD = os.path.join(STATIC, 'pwa_home.js')
APP_HTML = os.path.join(ROOT, 'templates', 'app.html')
SCRATCH = tempfile.mkdtemp(prefix='chauffeur_pwa_built_card_')


def extract_app_messages_helpers():
    """Extract mfEscape, refreshThread, renderThread (with expanded built-card
    persistence), renderCard, showAppCard, showBuiltMessageCard, and
    actOnProposal from app.html."""
    src = open(APP_HTML, 'r', encoding='utf-8').read()
    m_esc = re.search(r'function mfEscape\(s\)\s*\{.*?\n        \}', src, re.S)
    m_rt = re.search(
        r'async function refreshThread\(\)\s*\{.*?\n        function renderReactions\(m\)\s*\{.*?\n        \}',
        src, re.S,
    )
    m_rc = re.search(
        r'function renderCard\(card(?:,\s*msgKey)?\)\s*\{.*?\n        function showBuiltMessageCard\(button\)\s*\{.*?\n        \}',
        src, re.S,
    )
    m_act = re.search(r'async function actOnProposal\(proposalId, act\)\s*\{.*?\n        \}', src, re.S)
    assert m_esc and m_rt and m_rc and m_act, (
        'Could not locate mfEscape / refreshThread / renderThread / renderCard / showBuiltMessageCard / actOnProposal in app.html'
    )
    return '\n'.join([m_esc.group(0), m_rt.group(0), m_rc.group(0), m_act.group(0)])


HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM, VirtualConsole } = require('jsdom');
const [,, builtPath, clockPath, cardsPath, shellPath, homePath, helpersPath, casesPath] = process.argv;
const cases = JSON.parse(fs.readFileSync(casesPath, 'utf8'));
const builtSrc = fs.readFileSync(builtPath, 'utf8');
const clockSrc = fs.readFileSync(clockPath, 'utf8');
const cardsSrc = fs.readFileSync(cardsPath, 'utf8');
const shellSrc = fs.readFileSync(shellPath, 'utf8');
const homeSrc = fs.readFileSync(homePath, 'utf8');
const helpersSrc = fs.readFileSync(helpersPath, 'utf8');

const HTML = '<!doctype html><html data-audience="adult" data-theme="light"><body>'
  + '<header><span id="pwa-header-date"></span><button id="pwa-identity"></button></header>'
  + '<div id="pwa-covered">'
  + '<div id="myday-container"><div id="myday-content"><div class="pwa-brief-day"></div></div></div>'
  + '<div id="thread-messages"></div>'
  + '</div>'
  + '<div id="pwa-stack" hidden></div>'
  + '<nav id="pwa-tab-bar"><button id="tab-myday"><span>My Day</span></button></nav>'
  + '</body></html>';

let current = null;
process.on('unhandledRejection', e => {
  if (current) current.errors.push('unhandledRejection: ' + String(e && e.stack || e));
});

const flush = (ms) => new Promise(r => setTimeout(r, ms || 25));

function sampleCard(overrides = {}) {
  return Object.assign({
    kind: 'built_card',
    header: { label: 'This week', title: 'Trip checklist', line: 'Three items left.' },
    parts: [
      { type: 'number', value: '3', caption: 'open items', bind: '0:open_count' },
      { type: 'facts', rows: [
        { label: 'Avery', value: '2 drives', member: 'avery' },
        { label: 'Jordan', value: '1 drive', member: 'jordan' },
      ]},
      { type: 'list', items: [
        { text: 'Water moonflowers', ref: { kind: 'chore', id: 'ch-1' } },
        { text: 'Book ferry', ref: { kind: 'task', id: 'ht-2' } },
        { text: 'Oat clouds', ref: { kind: 'list_item', id: 'li-3' } },
        { text: 'Check rain coats' },
      ]},
      { type: 'times', rows: [
        { time: '2:00 PM', title: 'Cloud orchestra' },
        { time: '5:00 PM', title: 'Paper comet workshop' },
      ]},
      { type: 'people', members: ['avery', 'pip'] },
      { type: 'image', source: 'avatar', id: 'avery' },
      { type: 'image', source: 'moment', id: 'mom-99' },
      { type: 'image', source: 'board', id: 'bad-single-id' },
      { type: 'note', text: 'Leave five minutes early for bridge traffic.' },
    ],
    buttons: [
      { kind: 'open_card', label: 'Open lists', card: 'lists', params: {} },
      { kind: 'open_screen', label: 'Open chores', screen: 'chores' },
      { kind: 'reply', label: 'Ask about dinner', text: "What's for dinner?" },
      { kind: 'propose', label: 'Add reminder', action_type: 'add_chore',
        summary: 'Add packing chore', payload: { title: 'Pack bags' } },
    ],
    sources: [{ tool: 'get_shopping_list_items', args: { list_name: 'Demo pantry' } }],
    as_of: '2026-12-08T16:12:00',
  }, overrides);
}

function makeFetch(ctx) {
  return async function fetch(url, opts) {
    opts = opts || {};
    const method = String(opts.method || 'GET').toUpperCase();
    let body = null;
    if (opts.body != null) { try { body = JSON.parse(opts.body); } catch (_) { body = String(opts.body); } }
    const call = { url: String(url), method, body };
    ctx.calls.push(call);
    const res = (status, data) => ({
      ok: status >= 200 && status < 300, status, statusText: String(status),
      headers: { get: () => 'application/json' },
      json: async () => JSON.parse(JSON.stringify(data)),
      text: async () => JSON.stringify(data),
    });
    if (method === 'POST' && call.url === 'ingress/api/usage') return res(204, {});
    if (method === 'GET' && call.url === 'ingress/api/me/kept_cards') {
      return res(200, { cards: ctx.kept });
    }
    if (method === 'POST' && call.url === 'ingress/api/me/kept_cards') {
      if (ctx.deferKeep) {
        return new Promise(resolve => {
          ctx.pendingKeeps.push(() => {
            ctx.keptSeq += 1;
            const id = 'kc_' + ctx.keptSeq;
            const saved = Object.assign({}, body.card, { as_of: '2026-12-08T16:15:00' });
            const row = { id, card: saved, open_count: 0, last_opened_at: null };
            ctx.kept = [row, ...ctx.kept];
            resolve(res(200, { id, card: saved }));
          });
        });
      }
      ctx.keptSeq += 1;
      const id = 'kc_' + ctx.keptSeq;
      const saved = Object.assign({}, body.card, { as_of: '2026-12-08T16:15:00' });
      const row = { id, card: saved, open_count: 0, last_opened_at: null };
      ctx.kept = [row, ...ctx.kept];
      return res(200, { id, card: saved });
    }
    const delMatch = /^ingress\/api\/me\/kept_cards\/([^/]+)$/.exec(call.url);
    if (method === 'DELETE' && delMatch) {
      ctx.kept = ctx.kept.filter(k => k.id !== delMatch[1]);
      return res(200, { status: 'ok' });
    }
    const refMatch = /^ingress\/api\/me\/kept_cards\/([^/]+)\/refresh$/.exec(call.url);
    if (method === 'POST' && refMatch) {
      if (ctx.refreshOffline) throw new TypeError('Failed to fetch');
      if (ctx.refreshCard) return res(200, { card: ctx.refreshCard });
      const found = ctx.kept.find(k => k.id === refMatch[1]);
      return res(200, { card: found ? found.card : sampleCard() });
    }
    if (method === 'POST' && call.url === 'ingress/api/me/card_proposal') {
      if (ctx.proposalRefuse) return res(400, { detail: ctx.proposalRefuse });
      ctx.propSeq += 1;
      const pid = 'prop-' + ctx.propSeq;
      return res(200, {
        proposal_id: pid,
        card: {
          kind: 'action_proposal', proposal_id: pid, status: 'proposed',
          title: body.summary || 'Proposal', action_label: 'Change',
          actions: [
            { act: 'approve', label: 'Approve', style: 'primary' },
            { act: 'dismiss', label: 'Dismiss', style: 'secondary' },
          ],
        },
      });
    }
    const actMatch = /^ingress\/api\/action-proposals\/([^/]+)\/act$/.exec(call.url);
    if (method === 'POST' && actMatch) {
      const pid = actMatch[1];
      const act = body && body.act;
      const respond = () => {
        if (ctx.proposalActMode === 'network_error') throw new TypeError('Failed to fetch');
        if (ctx.proposalActMode === 'error') {
          return res(200, { status: 'error', message: 'Only a parent can approve this.' });
        }
        if (ctx.proposalActMode === 'plain_message') {
          return res(200, { status: 'success', message: 'Added <b>packing</b> chore.' });
        }
        const st = act === 'dismiss' ? 'dismissed' : 'approved';
        return res(200, {
          status: 'success',
          message: st === 'dismissed' ? 'Dismissed: Add packing chore' : 'Done: Add packing chore',
          card: {
            kind: 'action_proposal', proposal_id: pid, status: st,
            title: 'Add packing chore', action_label: 'Change',
          },
        });
      };
      if (ctx.deferProposalAct) {
        return new Promise(resolve => {
          ctx.pendingProposalActs.push(() => resolve(respond()));
        });
      }
      return respond();
    }
    if (method === 'POST' && call.url === 'ingress/api/channels/dm') {
      return res(200, { id: 'dm_argyle', kind: 'dm', member_ids: ['avery', 'argyle'] });
    }
    if (method === 'POST' && call.url === 'ingress/api/channels/dm_argyle/messages') {
      ctx.msgSeq += 1;
      return res(200, { id: 'u' + ctx.msgSeq, sender_member_id: body.sender_member_id, body: body.body });
    }
    const chMsgsMatch = /^ingress\/api\/channels\/([^/]+)\/messages(?:\?.*)?$/.exec(call.url);
    if (method === 'GET' && chMsgsMatch) {
      const ch = chMsgsMatch[1];
      if (ctx.channelMessages && Object.prototype.hasOwnProperty.call(ctx.channelMessages, ch)) {
        return res(200, ctx.channelMessages[ch]);
      }
      return res(200, ctx.messages);
    }
    return res(404, { detail: 'unscripted ' + method + ' ' + call.url });
  };
}

function fresh(opts = {}) {
  const ctx = {
    errors: [], calls: [], views: [], alerts: [], renderCards: [],
    kept: opts.kept ? JSON.parse(JSON.stringify(opts.kept)) : [],
    keptSeq: 0, msgSeq: 0, propSeq: 0, messages: [], channelMessages: null,
    refreshOffline: false, refreshCard: null, proposalRefuse: null,
    deferKeep: false, pendingKeeps: [],
    proposalActMode: 'card', deferProposalAct: false, pendingProposalActs: [],
    refreshThreadCalls: 0,
    ticks: { chore: [], task: [], list_item: [] },
    browserConfirmCalls: 0,
  };
  current = ctx;
  const vc = new VirtualConsole();
  vc.on('jsdomError', e => ctx.errors.push(String(e && e.message || e)));
  const dom = new JSDOM(HTML, { url: 'http://localhost/app', runScripts: 'outside-only', virtualConsole: vc });
  const w = dom.window;
  w.confirm = () => { ctx.browserConfirmCalls += 1; return true; };
  w.alert = () => { ctx.browserConfirmCalls += 1; };
  w.ArgyleOrb = { glyph: () => '<svg></svg>' };
  w.chfAuthUrl = u => u + '?tok=demo';
  w.showGlobalAlert = m => ctx.alerts.push(String(m));
  w.setView = v => ctx.views.push(v);
  w.currentMemberRole = () => 'parent';
  w.scopeOf = () => 'all';
  w.pwaOpenProfile = () => {};
  w.pwaOpenArgyle = () => {};
  w.refreshTodaySurfaces = () => {};
  if (!opts.realRenderCard) {
    w.refreshThread = async () => { ctx.refreshThreadCalls += 1; };
  }
  w.markRead = () => {};
  w.linkifyText = s => (typeof w.mfEscape === 'function' ? w.mfEscape(s) : String(s || ''));
  w.quickReactRow = () => ['👍'];
  w.canEditMsg = () => false;
  w.canDeleteMsg = () => false;
  w.canShareMsg = () => false;
  w.choreDone = async id => { ctx.ticks.chore.push(id); return opts.failChore ? false : true; };
  w.completeHouseholdTask = async id => { ctx.ticks.task.push(id); return opts.failTask ? false : true; };
  w.houseCheckItem = async (id, checked) => { ctx.ticks.list_item.push({ id, checked }); return opts.failList ? false : true; };
  w.fetch = makeFetch(ctx);
  if (!opts.realRenderCard) {
    w.renderCard = card => {
      ctx.renderCards.push(card);
      return `<div class="chat-card-stub">${card.title || card.kind}</div>`;
    };
  }
  const vmc = dom.getInternalVMContext();
  const members = [
    { id: 'avery', name: 'Avery', role: 'parent', color_code: '#287a72', argyle_home: opts.argyleHome !== false },
    { id: 'jordan', name: 'Jordan', role: 'parent', color_code: '#cf7c44', argyle_home: true },
    { id: 'pip', name: 'Pip', role: 'child', color_code: '#8b6ac8', avatar: 'P' },
  ];
  new vm.Script(
    `const apiBase = 'ingress/';
     let selectedMemberId = 'avery';
     let selectedDriverId = 'd0';
     let currentView = 'myday';
     let membersData = ${JSON.stringify(members)};
     let mindSituations = ${JSON.stringify(opts.situations || [])};
     let activeChannelId = 'dm_argyle';
     let helperShareMode = false;
     let threadMessages = [];
     let uploadingBubbles = [];
     let use24h = ${JSON.stringify(!!opts.use24h)};`,
    { filename: 'app-globals.js' }
  ).runInContext(vmc);
  new vm.Script(clockSrc, { filename: 'pwa_clock.js' }).runInContext(vmc);
  new vm.Script(cardsSrc, { filename: 'pwa_cards.js' }).runInContext(vmc);
  new vm.Script(builtSrc, { filename: 'pwa_built_card.js' }).runInContext(vmc);
  new vm.Script(shellSrc, { filename: 'pwa_shell.js' }).runInContext(vmc);
  new vm.Script(homeSrc, { filename: 'pwa_home.js' }).runInContext(vmc);
  if (opts.realRenderCard) {
    new vm.Script(helpersSrc, { filename: 'app-messages-helpers.js' }).runInContext(vmc);
  }
  return { w, ctx, vmc };
}

const RUN = {
  async place_drive_duration() {
    const assert = require('assert/strict');
    const {w} = fresh();
    for (const [mins, expected] of [[2623, '43 hr 43 min drive'], [60, '1 hr drive'],
        [75, '1 hr 15 min drive'], [12, '12 min drive'], [12.6, '13 min drive'],
        [59.6, '1 hr drive'], [60.4, '1 hr drive']]) {
      const node = w.pwaBuiltCardEl(sampleCard({parts:[{type:'place',data:{name:'Demo place',drive_mins:mins}}],buttons:[]}));
      assert.ok(node.textContent.includes(expected), node.textContent);
    }
    return {ok:true};
  },
  async long_calendar_ids_and_encoded_links() {
    const assert = require('assert/strict');
    const {w} = fresh();
    const id = '0123456789abcdef'.repeat(4) + '@group.calendar.google.com::abcdefghij0123456789klmnop_20261209T220000Z';
    const leg = `route_${id}_${id}_1`;
    const query = '?card=drive&card_event_id=' + encodeURIComponent(id) + '&card_leg_id=' + encodeURIComponent(leg);
    assert.equal(JSON.stringify(w.pwaCardFromQuery(query)), JSON.stringify({card:'drive',params:{event_id:id,leg_id:leg}}));
    for (const bad of ['bad/id','bad id','bad?id','<bad>','bad#id','bad&id','bad=id','e'.repeat(401)]) {
      assert.equal(JSON.stringify(w.pwaCardFromQuery('?card=drive&card_event_id=' + encodeURIComponent(bad)).params), '{}');
    }
    const map = 'api/argyle/route_map?event_id=' + encodeURIComponent(id) + '&leg_id=' + encodeURIComponent(leg);
    const node = w.pwaBuiltCardEl(sampleCard({parts:[
      {type:'event',id,data:{title:'Practice',start:'2026-12-10T17:00:00'}},
      {type:'place',event_id:id,leg_id:leg,data:{address:'Demo Pool',map_url:map}},
      {type:'image',source:'moment',id},
    ],buttons:[]}));
    assert.match(node.textContent, /Practice/);
    assert.match(node.textContent, /Demo Pool/);
    assert.equal(new URL(node.querySelector('.ah-bc-map img').src).searchParams.get('event_id'), id);
    const moment = Array.from(node.querySelectorAll('img')).find(n => n.getAttribute('src').includes('/moments/'));
    assert.ok(moment, 'server-valid image ids also pass the phone validator');
    assert.ok(moment.getAttribute('src').includes(encodeURIComponent(id)));
    return {ok:true};
  },
  async rich_parts_and_route_messages() {
    const assert = require('assert/strict');
    const {w, ctx} = fresh({realRenderCard:true});
    const route = {kind:'route', label:'Directions to Meadow', url:'https://maps.example.org/?q=Meadow&go=1'};
    const parts = [
      {type:'event',data:{title:'Cloud practice',start:'2026-12-10T17:00:00',all_day:false,
        place_name:'Meadow',who:[{member_id:'avery',name:'Avery'}],driver:{member_id:'jordan',name:'Jordan'}}},
      {type:'place',data:{place_name:'Meadow',address:'12 Pretend Lane',map_url:'api/argyle/route_map?event_id=ev1',
        drive_mins:12,leave_label:'4:38 PM',directions:route}},
      {type:'dish',data:{name:'Moon noodles',image_url:'https://example.org/dinner.jpg',hands_on_mins:15,
        sides:['Peas','Carrots'],recipe_url:'https://example.org/recipe'}},
      {type:'person',data:{name:'Avery',avatar_url:'https://example.org/avatar.jpg',color:'#287a72'}},
      {type:'board',data:{title:'Weekend ideas',cover_url:'https://example.org/cover.jpg',count:8,
        picks:[1,2,3,4].map(n=>({title:'Idea '+n,image_url:'https://example.org/'+n+'.jpg'}))}},
    ];
    const card = sampleCard({parts,buttons:[],sources:[]});
    const node = w.pwaBuiltCardEl(card); w.document.body.append(node);
    assert.deepEqual(Array.from(node.querySelectorAll('[data-part-type]'),n=>n.dataset.partType),
      ['event','place','dish','person','board']);
    assert.match(node.textContent,/Thursday/); assert.match(node.textContent,/5:00 PM/);
    assert.match(node.textContent,/Driver: Jordan/); assert.match(node.textContent,/Avery/);
    assert.match(node.textContent,/12 min drive \u00b7 Leave 4:38 PM/);
    assert.match(node.textContent,/15 min hands-on/); assert.match(node.textContent,/With Peas, Carrots/);
    assert.match(node.textContent,/8 ideas/); assert.equal(node.querySelectorAll('.ah-bc-pick').length,3);
    assert.equal(node.querySelector('.ah-bc-directions').getAttribute('href'),route.url);
    assert.equal(node.querySelectorAll('.is-primary').length,1);
    assert.equal(node.querySelector('.ah-bc-recipe').getAttribute('href'),'https://example.org/recipe');
    assert.equal(w.pwaBuiltRouteCard(card,{kind:'call',label:'Call',url:'tel:5550103333'}),null);
    assert.equal(w.pwaBuiltRouteCard(card,{kind:'route',label:'Directions',url:'https://'}),null);
    const map = node.querySelector('.ah-bc-map img');
    assert.match(map.getAttribute('src'),/^ingress\/api\/argyle\/route_map\?event_id=ev1/);
    const placeNode = w.pwaBuiltCardEl(sampleCard({buttons:[],parts:[{type:'place',place_id:'0123456789abcdef',
      data:{...parts[1].data,map_url:'api/argyle/route_map?place_id=0123456789abcdef'}}]}));
    assert.match(placeNode.querySelector('.ah-bc-map img').getAttribute('src'),
      /^ingress\/api\/argyle\/route_map\?place_id=0123456789abcdef/);
    assert.equal(placeNode.querySelector('.ah-bc-directions').getAttribute('href'),route.url);
    map.dispatchEvent(new w.Event('load'));
    assert.equal(node.querySelectorAll('.ah-bc-map img').length,1);
    // A no-body 204 is an image decode failure in the browser, just like a network error.
    for (const mode of ['204','network-error']) {
      const n = w.pwaBuiltCardEl(card); const img = n.querySelector('.ah-bc-map img');
      img.dispatchEvent(new w.Event('error'));
      assert.equal(n.querySelectorAll('.ah-bc-map img').length,0,mode);
      assert.ok(n.querySelector('.ah-bc-map .ah-bc-placeholder'),mode);
      assert.equal(n.querySelector('.ah-bc-directions').textContent,'Directions');
    }
    for (const type of ['event','place','dish','person','board']) {
      const n = w.pwaBuiltCardEl(sampleCard({parts:[{type,data:null}],buttons:[]}));
      assert.equal(n.querySelectorAll('[data-part-type]').length,0,type);
    }
    const evil = '<img src=x onerror="window.__xss=1">';
    const unsafe = w.pwaBuiltCardEl(sampleCard({buttons:[],parts:[
      {type:'dish',data:{name:evil,image_url:'javascript:bad()',recipe_url:'data:text/html,bad'}},
      {type:'person',data:{name:evil,avatar_url:'java\nscript:bad()',color:'red; background:url(x)'}},
      {type:'board',data:{title:evil,cover_url:'file:///secret',picks:[]}},
      {type:'place',data:{place_name:evil,map_url:'//evil.org/track',directions:{...route,url:'javascript:bad()'}}},
    ]}));
    assert.equal(unsafe.querySelectorAll('img,a').length,0);
    assert.ok(unsafe.textContent.includes(evil)); assert.equal(unsafe.querySelectorAll('[onerror]').length,0);
    const allDay = w.pwaBuiltCardEl(sampleCard({buttons:[],parts:[{type:'event',data:{title:'Fair',start:'2026-12-10',all_day:true}}]}));
    assert.match(allDay.textContent,/Thursday \u00b7 All day/);
    const dish = w.pwaBuiltCardEl(sampleCard({header:{title:'Dinner'},parts:[parts[2]],buttons:[]}));
    assert.ok(dish.firstElementChild.matches('.ah-bc-media'));
    assert.equal(dish.querySelectorAll('h2,h3').length,1);
    assert.equal(dish.querySelector('.ah-bc-title').textContent,'Moon noodles');
    const place = w.pwaBuiltCardEl(sampleCard({header:{title:'Practice'},parts:[parts[1]],buttons:[]}));
    assert.equal(place.querySelectorAll('h2,h3').length,1,'Go-there has one headline');
    const placeName = place.querySelector('p.ah-bc-rich-place');
    assert.equal(placeName?.textContent,'Meadow');
    assert.equal(placeName.nextElementSibling.textContent,'12 Pretend Lane');
    const samePlace = w.pwaBuiltCardEl(sampleCard({header:{title:'  mEaDoW '},parts:[parts[1]],buttons:[]}));
    assert.equal(samePlace.querySelectorAll('.ah-bc-rich-place').length,0,'same place name is not repeated');
    const untitledPlace = w.pwaBuiltCardEl(sampleCard({header:{},parts:[parts[1]],buttons:[]}));
    assert.equal(untitledPlace.querySelector('h3.ah-bc-rich-title')?.textContent,'Meadow');
    dish.querySelector('.ah-bc-media img').dispatchEvent(new w.Event('error'));
    assert.ok(dish.querySelector('.ah-bc-placeholder.is-dish'));
    assert.equal(node.querySelector('.ah-bc-rich-avatar').style.getPropertyValue('--bc-person-color'),'#287a72');
    const folded = w.pwaBuiltCardEl(sampleCard({buttons:[],parts:[{type:'list',items:[1,2,3,4,5,6].map(n=>({text:'Task '+n}))}]}));
    assert.equal(folded.querySelectorAll('.ah-bc-list > .ah-bc-list-row').length,4);
    assert.equal(folded.querySelector('summary').textContent,'2 more');
    assert.equal(folded.querySelectorAll('details .ah-bc-list-row').length,2);
    const longSides = w.pwaBuiltCardEl(sampleCard({buttons:[],parts:[{type:'dish',data:{
      name:'Dinner',sides:['One','Two','Three','Four','Five','Six']}}]}));
    assert.equal(longSides.querySelector('summary').textContent,'2 more');
    assert.equal(longSides.querySelector('details p').textContent,'Five, Six');
    // Real Messages rendering must mount the rich card without a second device bubble.
    const placeCard = sampleCard({header:{title:'Practice'},parts:[{...parts[1],data:{...parts[1].data,directions:null}}],
      buttons:sampleCard().buttons.filter(b => b.kind === 'propose')});
    w.renderThread([{id:'route1',sender_member_id:'argyle',body:'Go there.',card:placeCard,device_action:route}]);
    const thread = w.document.getElementById('thread-messages');
    assert.ok(thread.querySelector('.ah-bc-place'));
    assert.equal(thread.querySelectorAll('.pwa-phone-action').length,1);
    assert.ok(thread.querySelector('.ah-built-card .ah-bc-directions'));
    thread.querySelector('.ah-bc-map img').dispatchEvent(new w.Event('error'));
    assert.ok(thread.querySelector('.ah-bc-map .ah-bc-placeholder'));
    thread.querySelector('[data-button-kind="propose"]').click(); await flush();
    assert.ok(thread.querySelector('.ah-built-proposal-slot'));
    const routeNode = thread.querySelector('.ah-built-card');
    w.renderThread([{id:'route1',sender_member_id:'argyle',body:'Go there.',card:placeCard,device_action:route}]);
    assert.equal(thread.querySelector('.ah-built-card'),routeNode);
    assert.ok(thread.querySelector('.ah-built-proposal-slot'));
    placeCard.parts[0].data.address = '14 Pretend Lane';
    w.renderThread([{id:'route1',sender_member_id:'argyle',body:'Go there.',card:placeCard,device_action:route}]);
    assert.notEqual(thread.querySelector('.ah-built-card'),routeNode);
    assert.match(thread.textContent,/14 Pretend Lane/);
    w.renderThread([{id:'route2',sender_member_id:'argyle',body:'Go there.',device_action:route}]);
    assert.equal(thread.querySelectorAll('.pwa-phone-action').length,1);
    assert.equal(thread.querySelectorAll('.ah-built-card').length,0);
    w.renderThread([{id:'route3',sender_member_id:'argyle',body:'Go there.',
      card:sampleCard({parts:[{type:'place',data:null}],buttons:[]}),device_action:route}]);
    assert.equal(thread.querySelectorAll('.pwa-phone-action').length,1);
    assert.equal(thread.querySelectorAll('.ah-bc-place').length,0);
    assert.deepEqual(ctx.errors,[]);
    return {ok:true};
  },
  async rich_image_urls_and_avatar_data() {
    const assert = require('assert/strict');
    const {w, ctx} = fresh();
    const dataAvatar = 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciLz4=';
    const calls = [];
    const options = {apiBase:'panel/ingress/', authUrl:u=>{calls.push(u); return u+'?demo_auth=1';},
      members:[{id:'demo-face',name:'Demo face',image:dataAvatar},{id:'demo-photo',name:'Demo photo',image:'api/members/demo-photo/image'}]};
    const node = w.pwaBuiltCardEl(sampleCard({header:{title:'Demo'},buttons:[],parts:[
      {type:'board',data:{title:'Ideas',cover_url:'api/projects/demo/cover',picks:[
        {title:'Pick',image_url:'api/projects/demo/pick'},
        {title:'Web pick',image_url:'https://example.org/pick.jpg'}]}},
      {type:'person',data:{name:'Demo face',avatar_url:dataAvatar}},
      {type:'person',data:{name:'Demo photo',avatar_url:'api/members/demo-photo/image'}},
      {type:'event',data:{title:'Demo event',who:[{member_id:'demo-face',name:'Demo face'},
        {member_id:'demo-photo',name:'Demo photo'}]}},
      {type:'place',data:{place_name:'Meadow',directions:{kind:'route',url:dataAvatar}}},
      {type:'dish',data:{name:'Dinner',image_url:dataAvatar,recipe_url:dataAvatar}},
    ]}),options);
    assert.equal(node.querySelector('.ah-bc-media img').getAttribute('src'),'panel/ingress/api/projects/demo/cover?demo_auth=1');
    assert.deepEqual(Array.from(node.querySelectorAll('.ah-bc-pick'),n=>n.getAttribute('src')),
      ['panel/ingress/api/projects/demo/pick?demo_auth=1','https://example.org/pick.jpg']);
    assert.deepEqual(Array.from(node.querySelectorAll('.ah-bc-person-img'),n=>n.getAttribute('src')),
      [dataAvatar,'panel/ingress/api/members/demo-photo/image?demo_auth=1',
       dataAvatar,'panel/ingress/api/members/demo-photo/image?demo_auth=1']);
    assert.equal(calls.length,4,'only relative API images receive prefix/auth');
    const legacy = w.pwaBuiltCardEl(sampleCard({buttons:[],parts:[
      {type:'people',members:['demo-face','demo-photo']},
      {type:'image',source:'avatar',id:'demo-face'},
      {type:'image',source:'avatar',id:'demo-photo'},
    ]}),options);
    assert.deepEqual(Array.from(legacy.querySelectorAll('img'),n=>n.getAttribute('src')),
      [dataAvatar,'panel/ingress/api/members/demo-photo/image?demo_auth=1',
       dataAvatar,'panel/ingress/api/members/demo-photo/image?demo_auth=1']);
    assert.equal(calls.length,6);
    for (const img of legacy.querySelectorAll('img')) img.dispatchEvent(new w.Event('error'));
    assert.equal(legacy.querySelectorAll('img').length,0,'broken legacy avatars fall back');
    assert.deepEqual(Array.from(legacy.querySelectorAll('.ah-bc-person-av, .ah-bc-image-av'),n=>n.textContent),
      ['D','D','D','D']);
    assert.equal(node.querySelectorAll('a, .ah-bc-dish img').length,0,'SVG data URLs stay avatar-only');
    for (const format of ['png','jpeg','gif','webp']) {
      const photo = 'data:image/' + format + ';base64,AA==';
      const dinner = w.pwaBuiltCardEl(sampleCard({header:{title:'Dinner'},buttons:[],parts:[
        {type:'dish',data:{name:'Dinner',image_url:photo,recipe_url:photo}}
      ]}),options);
      const lead = dinner.firstElementChild;
      assert.ok(lead.matches('.ah-bc-media'),'dish photo leads the card');
      const img = lead.querySelector('img');
      assert.equal(img && img.getAttribute('src'),photo);
      img.dispatchEvent(new w.Event('load'));
      assert.equal(img.hidden,false);
      assert.equal(lead.querySelector('.ah-bc-placeholder'),null);
      assert.equal(dinner.querySelectorAll('a[href^="data:"]').length,0,'data URLs never become links');
    }
    for (const url of ['data:text/html,bad','data:image/bmp;base64,AA==',dataAvatar]) {
      const rejectedDish = w.pwaBuiltCardEl(sampleCard({buttons:[],parts:[
        {type:'dish',data:{name:'Dinner',image_url:url,recipe_url:url}}
      ]}),options);
      assert.equal(rejectedDish.querySelectorAll('img, a').length,0,url);
    }
    assert.equal(calls.length,6,'dish data URLs bypass API prefix/auth');
    for (const url of ['data:text/html,bad','data:image/bmp;base64,AA==','javascript:bad()']) {
      const rejected = w.pwaBuiltCardEl(sampleCard({buttons:[],parts:[{type:'person',data:{name:'Demo',avatar_url:url}}]}));
      assert.equal(rejected.querySelectorAll('img').length,0,url);
      const rejectedLegacy = w.pwaBuiltCardEl(sampleCard({buttons:[],parts:[
        {type:'people',members:['pip']},{type:'image',source:'avatar',id:'pip'}
      ]}),{members:[{id:'pip',name:'Pip',image:url}]});
      assert.equal(rejectedLegacy.querySelectorAll('img').length,0,url);
    }
    assert.deepEqual(ctx.errors,[]);
    return {ok:true};
  },
  async every_part_renders() {
    const { w, ctx } = fresh();
    const el = w.pwaBuiltCardEl(sampleCard());
    w.document.body.append(el);
    const factMembers = Array.from(el.querySelectorAll('.ah-bc-fact-row')).map(r => ({
      member: r.dataset.member || '',
      hasBar: !!r.querySelector('.ah-bc-member-bar'),
      color: r.style.getPropertyValue('--bc-member-color'),
    }));
    const listRows = Array.from(el.querySelectorAll('.ah-bc-list-row')).map(r => ({
      text: r.querySelector('.ah-bc-list-text').textContent,
      hasBox: !!r.querySelector('input[type="checkbox"]'),
    }));
    const times = Array.from(el.querySelectorAll('.ah-bc-time-row')).map(r => [
      r.querySelector('.ah-bc-time-col').textContent,
      r.querySelector('.ah-bc-time-title').textContent,
    ]);
    const people = Array.from(el.querySelectorAll('.ah-bc-person-chip')).map(p => ({
      id: p.dataset.member,
      name: p.querySelector('.ah-bc-person-name').textContent,
      hasAv: !!p.querySelector('.ah-bc-person-av'),
    }));
    const images = Array.from(el.querySelectorAll('.ah-bc-image')).map(i => ({
      source: i.dataset.imageSource,
      src: i.querySelector('img') ? i.querySelector('img').getAttribute('src') : null,
      name: i.querySelector('.ah-bc-image-name') ? i.querySelector('.ah-bc-image-name').textContent : null,
    }));
    const el24 = w.pwaBuiltCardEl(sampleCard(), { use24h: true });
    return {
      kicker: el.querySelector('.ah-bc-kicker').textContent,
      title: el.querySelector('.ah-bc-title').textContent,
      line: el.querySelector('.ah-bc-line').textContent,
      numberVal: el.querySelector('.ah-bc-number-val').textContent,
      numberCap: el.querySelector('.ah-bc-number-cap').textContent,
      factMembers,
      listRows,
      times,
      people,
      images,
      note: el.querySelector('.ah-bc-note-text').textContent,
      asOf12: el.querySelector('.ah-bc-asof').textContent,
      asOf24: el24.querySelector('.ah-bc-asof').textContent,
      errors: ctx.errors,
    };
  },

  async xss_strings_stay_text_no_img() {
    const { w, ctx } = fresh();
    const evil = '<img src=x onerror="window.__xss=1">';
    const card = {
      kind: 'built_card',
      header: { label: evil, title: evil, line: evil },
      parts: [
        { type: 'facts', rows: [{ label: evil, value: evil }] },
        { type: 'list', items: [{ text: evil }] },
        { type: 'number', value: evil, caption: evil },
        { type: 'times', rows: [{ time: evil, title: evil }] },
        { type: 'note', text: evil },
      ],
      buttons: [{ kind: 'reply', label: evil, text: evil }],
      sources: [],
      as_of: '2026-12-08T16:12:00',
    };
    const el = w.pwaBuiltCardEl(card);
    w.document.body.append(el);
    return {
      titleText: el.querySelector('.ah-bc-title').textContent,
      imgCount: el.querySelectorAll('img').length,
      xssTriggered: !!w.__xss,
      errors: ctx.errors,
    };
  },

  async tick_box_ref_only_and_existing_paths() {
    const { w, ctx } = fresh();
    const el = w.pwaBuiltCardEl(sampleCard());
    w.document.body.append(el);
    const boxes = Array.from(el.querySelectorAll('.ah-bc-tick'));
    const checkBox = (box, checked) => {
      box.checked = checked;
      box.dispatchEvent(new w.Event('change', { bubbles: true }));
    };
    checkBox(boxes[0], true); // chore ch-1
    checkBox(boxes[1], true); // task ht-2
    checkBox(boxes[2], true); // list_item li-3
    await flush();
    checkBox(boxes[2], false); // list_item uncheck
    await flush();

    // Failing tick reverts checkbox
    const failEnv = fresh({ failList: true });
    const failEl = failEnv.w.pwaBuiltCardEl(sampleCard());
    failEnv.w.document.body.append(failEl);
    const failBox = failEl.querySelectorAll('.ah-bc-tick')[2];
    failBox.checked = true;
    failBox.dispatchEvent(new failEnv.w.Event('change', { bubbles: true }));
    await flush();

    return {
      boxCount: boxes.length,
      rowCount: el.querySelectorAll('.ah-bc-list-row').length,
      choreDisabledAfterTick: boxes[0].disabled,
      taskDisabledAfterTick: boxes[1].disabled,
      listDisabledAfterTick: boxes[2].disabled,
      ticks: ctx.ticks,
      revertedOnFail: failBox.checked === false && !failBox.disabled,
      errors: ctx.errors.concat(failEnv.ctx.errors),
    };
  },

  async buttons_dispatch_and_propose_posts() {
    const { w, ctx } = fresh();
    const events = { openCard: [], openScreen: [], reply: [], proposalCards: [], refusals: [] };
    const el = w.pwaBuiltCardEl(sampleCard(), {
      onOpenCard: (card, params) => events.openCard.push({ card, params }),
      onOpenScreen: screen => events.openScreen.push(screen),
      onReply: text => events.reply.push(text),
      onProposalCard: card => events.proposalCards.push(card),
      onProposalRefusal: msg => events.refusals.push(msg),
    });
    w.document.body.append(el);
    el.querySelector('[data-button-kind="open_card"]').click();
    el.querySelector('[data-button-kind="open_screen"]').click();
    el.querySelector('[data-button-kind="reply"]').click();
    el.querySelector('[data-button-kind="propose"]').click();
    await flush();

    ctx.proposalRefuse = 'That action is not allowed.';
    el.querySelector('[data-button-kind="propose"]').click();
    await flush();

    const propCalls = ctx.calls.filter(c => c.url.endsWith('api/me/card_proposal'));
    return {
      events,
      propUrls: propCalls.map(c => c.url),
      propBody: propCalls[0] && propCalls[0].body,
      hasRootRelative: ctx.calls.some(c => c.url.startsWith('/')),
      errors: ctx.errors,
    };
  },

  async keepable_rule_and_home_reply_keep_recent() {
    const { w, ctx } = fresh();
    const keepableChecks = {
      noSources: w.pwaBuiltKeepable(sampleCard({ sources: [] })),
      sourcesNoBind: w.pwaBuiltKeepable({
        kind: 'built_card', header: { title: 'Static' },
        parts: [{ type: 'note', text: 'Just text' }],
        sources: [{ tool: 'get_weather', args: {} }],
      }),
      numberBind: w.pwaBuiltKeepable(sampleCard()),
      factBind: w.pwaBuiltKeepable({
        kind: 'built_card', header: { title: 'Facts' },
        parts: [{ type: 'facts', rows: [{ label: 'A', value: '1', bind: '0:a' }] }],
        sources: [{ tool: 'get_weather', args: {} }],
      }),
      eachBind: w.pwaBuiltKeepable({
        kind: 'built_card', header: { title: 'Each' },
        parts: [{ type: 'list', items: [], each: { from: '0:items', text: 'name' } }],
        sources: [{ tool: 'get_shopping_list_items', args: {} }],
      }),
    };

    w.PwaHome.open();
    await flush();

    // 1. Reply with non-keepable built card -> no Keep button
    const input = w.document.querySelector('#pwa-home .ah-input');
    const form = w.document.querySelector('#pwa-home .ah-composer');
    input.value = 'Quick note';
    form.dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true }));
    await flush();
    const staticCard = {
      kind: 'built_card',
      header: { label: 'Summary', title: 'Static note' },
      parts: [{ type: 'note', text: 'One-off answer.' }],
      buttons: [],
      sources: [],
      as_of: '2026-12-08T16:12:00',
    };
    ctx.messages = [
      { id: 'u1', sender_member_id: 'avery', body: 'Quick note' },
      { id: 'a1', sender_member_id: 'argyle', body: 'Here is a static note.', card: staticCard },
    ];
    w.PwaHome.onStream('dm_argyle');
    await flush();
    const staticState = {
      beat: w.document.querySelector('#pwa-home .ah-beat-text').textContent,
      title: w.document.querySelector('#pwa-home .ah-bc-title').textContent,
      hasKeepBtn: !!w.document.querySelector('#pwa-home .ah-bc-keep-btn'),
    };

    // 2. Reply with keepable built card -> Keep button shown -> Keep POSTs -> becomes "Kept" & chip added
    input.value = 'Trip status';
    form.dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true }));
    await flush();
    ctx.messages = ctx.messages.concat([
      { id: 'u2', sender_member_id: 'avery', body: 'Trip status' },
      { id: 'a2', sender_member_id: 'argyle', body: 'Here is the trip status.', card: sampleCard() },
    ]);
    w.PwaHome.onStream('dm_argyle');
    await flush();
    const keepBtn = w.document.querySelector('#pwa-home .ah-bc-keep-btn');
    const keepBefore = keepBtn ? keepBtn.textContent : null;
    keepBtn.click();
    await flush();
    const keepAfter = keepBtn.textContent;
    const chipLabels = Array.from(w.document.querySelectorAll('#pwa-home .ah-chip'))
      .map(b => b.textContent.trim());
    const keptChipLabels = Array.from(w.document.querySelectorAll('#pwa-home .ah-chip-kept .ah-chip-label'))
      .map(s => s.textContent.trim());

    // 3. Reopening non-kept built card from recent strip makes ZERO network calls
    const callsBeforeRecent = ctx.calls.length;
    const recentTile = Array.from(w.document.querySelectorAll('#pwa-home .ah-recent-tile'))
      .find(t => t.textContent.includes('Static note'));
    recentTile.click();
    await flush();
    const recentRedraw = {
      newCalls: ctx.calls.length - callsBeforeRecent,
      title: w.document.querySelector('#pwa-home .ah-bc-title').textContent,
    };

    // 4. Propose refusal from built card shows sentence in beat
    w.PwaHome.showBuiltCard(sampleCard());
    ctx.proposalRefuse = 'You need parent approval for that.';
    w.document.querySelector('#pwa-home [data-button-kind="propose"]').click();
    await flush();
    const refusalBeat = w.document.querySelector('#pwa-home .ah-beat-text').textContent;

    return {
      keepableChecks,
      staticState,
      keepBefore,
      keepAfter,
      chipLabels,
      keptChipLabels,
      recentRedraw,
      refusalBeat,
      errors: ctx.errors,
    };
  },

  async kept_load_refresh_offline_and_long_press_remove() {
    const stored = sampleCard({ as_of: '2026-12-08T16:12:00' });
    const refreshed = sampleCard({
      as_of: '2026-12-08T17:30:00',
      parts: [{ type: 'number', value: '1', caption: 'open item', bind: '0:open_count' }],
    });
    const { w, ctx } = fresh({
      kept: [
        { id: 'k1', card: stored, open_count: 1, last_opened_at: null },
        { id: 'k2', card: sampleCard({ header: { title: 'Weekly drives' }, as_of: '2026-12-08T14:05:00' }), open_count: 0, last_opened_at: null },
      ],
    });
    ctx.refreshCard = refreshed;
    w.PwaHome.open();
    await flush();

    // Open k1 chip -> draws stored immediately, then refreshes to 5:30 and value 1
    const chip1 = w.document.querySelector('#pwa-home .ah-chip-kept[data-kept-id="k1"]');
    chip1.click();
    const immediateVal = w.document.querySelector('#pwa-home .ah-bc-number-val').textContent;
    const immediateAsOf = w.document.querySelector('#pwa-home .ah-bc-asof').textContent;
    await flush();
    const refreshedVal = w.document.querySelector('#pwa-home .ah-bc-number-val').textContent;
    const refreshedAsOf = w.document.querySelector('#pwa-home .ah-bc-asof').textContent;

    // Offline reopen keeps stored card (no error bubble)
    ctx.refreshOffline = true;
    const chip2 = w.document.querySelector('#pwa-home .ah-chip-kept[data-kept-id="k2"]');
    chip2.click();
    await flush();
    const offlineKept = {
      title: w.document.querySelector('#pwa-home .ah-bc-title').textContent,
      asOf: w.document.querySelector('#pwa-home .ah-bc-asof').textContent,
      bubbleHidden: w.document.querySelector('#pwa-home .ah-bubble').hidden,
    };
    ctx.refreshOffline = false;

    // Long-press (mouse, 500ms) on chip k1 -> confirm sheet -> Cancel keeps it
    chip1.dispatchEvent(new w.MouseEvent('mousedown', { button: 0, bubbles: true }));
    await flush(540);
    chip1.dispatchEvent(new w.MouseEvent('mouseup', { button: 0, bubbles: true }));
    const sheetText = w.document.querySelector('.pwa-prompt-overlay .pwa-sheet')?.textContent || '';
    w.document.querySelector('.pwa-prompt-overlay [data-no]').click();
    await flush();
    const afterCancelCount = w.document.querySelectorAll('#pwa-home .ah-chip-kept').length;

    // Long-press (touch, 500ms) on chip k1 -> Remove -> sends DELETE and removes k1
    const ts = new w.Event('touchstart', { bubbles: true });
    Object.defineProperty(ts, 'touches', { value: [{ clientX: 50, clientY: 50 }] });
    chip1.dispatchEvent(ts);
    await flush(540);
    chip1.dispatchEvent(new w.Event('touchend', { bubbles: true }));
    w.document.querySelector('.pwa-prompt-overlay [data-yes]').click();
    await flush();
    const afterChipRemove = Array.from(w.document.querySelectorAll('#pwa-home .ah-chip-kept'))
      .map(b => b.dataset.keptId);

    // Dismiss -> kept tile k2 in tray strip -> long-press -> Remove -> DELETEs k2
    w.PwaHome.dismissCard();
    await flush();
    const keptStripTileCount = w.document.querySelectorAll('#pwa-home .ah-tray-tiles .ah-kept-tile').length;
    const recentStripTileCount = w.document.querySelectorAll('#pwa-home .ah-tray-tiles .ah-recent-tile').length;
    const tile2 = w.document.querySelector('#pwa-home .ah-kept-tile[data-kept-id="k2"]');
    tile2.dispatchEvent(new w.MouseEvent('mousedown', { button: 0, bubbles: true }));
    await flush(540);
    tile2.dispatchEvent(new w.MouseEvent('mouseup', { button: 0, bubbles: true }));
    w.document.querySelector('.pwa-prompt-overlay [data-yes]').click();
    await flush();
    const afterTileRemove = w.document.querySelectorAll('#pwa-home .ah-chip-kept').length;
    const deletes = ctx.calls.filter(c => c.method === 'DELETE').map(c => c.url);

    return {
      immediateVal, immediateAsOf, refreshedVal, refreshedAsOf,
      offlineKept, sheetText, afterCancelCount, afterChipRemove, afterTileRemove,
      keptStripTileCount, recentStripTileCount,
      deletes, browserConfirmCalls: ctx.browserConfirmCalls, errors: ctx.errors,
    };
  },

  async greeting_insight_runner_up() {
    const older = {
      kind: 'insight', id: 'ins-old', title: 'Older pattern noticed', since: 1000, group: 'now',
      card: sampleCard({ header: { label: 'Pattern', title: 'Older insight' } }),
    };
    const newer = {
      kind: 'insight', id: 'ins-new', title: 'Thursday rides are piling up', since: 2000, group: 'now',
      card: sampleCard({ header: { label: 'Pattern', title: 'Thursday rides' } }),
    };
    const { w, ctx } = fresh({ situations: [older, newer] });
    w.PwaHome.open();
    await flush();
    const firstActive = w.document.getElementById('pwa-home').dataset.activeCard;
    const firstWhy = w.document.querySelector('#pwa-home .ah-why-text').textContent;
    const hintText = w.document.querySelector('#pwa-home .ah-runner-hint').textContent;
    // Click runner hint to advance to the insight runner-up
    w.document.querySelector('#pwa-home .ah-runner-hint').click();
    await flush();
    const secondActive = w.document.getElementById('pwa-home').dataset.activeCard;
    const secondWhy = w.document.querySelector('#pwa-home .ah-why-text').textContent;
    const secondTitle = w.document.querySelector('#pwa-home .ah-greeting-card-host .ah-bc-title')?.textContent || '';
    return { firstActive, firstWhy, hintText, secondActive, secondWhy, secondTitle, errors: ctx.errors };
  },

  async messages_render_card_compact_and_show() {
    // Forbidden audiences cannot draw a compact card or expand a stale Show button.
    const forbidden = fresh({ realRenderCard: true, argyleHome: false });
    const staleHost = forbidden.w.document.getElementById('thread-messages');
    staleHost.innerHTML = forbidden.w.renderCard(sampleCard());
    const staleButton = staleHost.querySelector('button');
    for (const role of ['child', 'helper', 'guest']) {
      vm.runInContext(`membersData[0].role = '${role}';`, forbidden.vmc);
      if (forbidden.w.renderCard(sampleCard()) !== '') throw new Error(role + ' received built card');
      forbidden.w.showBuiltMessageCard(staleButton);
      if (!staleHost.querySelector('[data-built-card-compact]')) throw new Error(role + ' expanded stale card');
    }
    vm.runInContext("selectedMemberId = 'missing';", forbidden.vmc);
    if (forbidden.w.renderCard(sampleCard()) !== '') throw new Error('unresolved viewer received built card');
    forbidden.w.showBuiltMessageCard(staleButton);
    if (!staleHost.querySelector('[data-built-card-compact]')) throw new Error('unresolved viewer expanded stale card');
    // 1. With Argyle home ON -> Show opens Argyle home with that card
    const onEnv = fresh({ realRenderCard: true, argyleHome: true });
    const hostOn = onEnv.w.document.getElementById('thread-messages');
    const evilTitleCard = sampleCard({ header: { title: '<b>Trip</b> status' } });
    hostOn.innerHTML = onEnv.w.renderCard(evilTitleCard);
    const compactTitle = hostOn.querySelector('[data-built-card-compact] .text-sm').textContent;
    const compactHasBold = !!hostOn.querySelector('[data-built-card-compact] b');
    const showBtnOn = hostOn.querySelector('[data-built-card-compact] button');
    const showLabel = showBtnOn.textContent;
    const onclickAttr = showBtnOn.getAttribute('onclick');
    onEnv.w.showBuiltMessageCard(showBtnOn);
    await flush();
    const openedInHome = {
      isOpen: onEnv.w.PwaHome.isOpen(),
      homeTitle: onEnv.w.document.querySelector('#pwa-home .ah-bc-title')?.textContent || '',
    };

    // 2. With Argyle home OFF -> real refreshThread + renderThread + actOnProposal:
    //    Show draws the built card inline in the message, and its expanded card
    //    plus standalone proposal slot survive both error and success refreshes
    //    as well as later plain thread refreshes.
    const offEnv = fresh({ realRenderCard: true, argyleHome: false });
    const hostOff = offEnv.w.document.getElementById('thread-messages');
    const enabledBtns = el => el
      ? Array.from(el.querySelectorAll('button')).filter(b => !b.disabled).map(b => b.textContent)
      : [];
    const threadFetchCount = () => offEnv.ctx.calls.filter(
      c => c.method === 'GET' && c.url.endsWith('/messages?limit=100')
    ).length;

    const msgBuilt = {
      id: 'a1',
      ts: 1733688000,
      sender_member_id: 'argyle',
      body: 'Here is the checklist.',
      card: sampleCard(),
    };
    const msgNoId = {
      ts: 1733688060,
      sender_member_id: 'argyle',
      body: 'Fallback key card.',
      card: sampleCard({ header: { title: 'No-id card' } }),
    };
    const msgOrdinary = {
      id: 'a_prop',
      ts: 1733688120,
      sender_member_id: 'argyle',
      body: 'Ordinary proposal.',
      card: {
        kind: 'action_proposal', proposal_id: 'chat-p1', status: 'proposed',
        title: 'Ordinary chat card', action_label: 'Change',
        actions: [{ act: 'approve', label: 'Approve', style: 'primary' }],
      },
    };
    offEnv.ctx.messages = [msgBuilt, msgNoId, msgOrdinary];
    await offEnv.w.refreshThread();
    await flush();

    // Expand both built cards via Show
    offEnv.w.showBuiltMessageCard(hostOff.querySelector('#msg-a1 [data-built-card-compact] button'));
    offEnv.w.showBuiltMessageCard(hostOff.querySelector('[data-built-card-compact] button'));
    await flush();
    const inlineRendered = {
      isOpen: offEnv.w.PwaHome.isOpen(),
      compactGone: !hostOff.querySelector('#msg-a1 [data-built-card-compact]'),
      inlineTitle: hostOff.querySelector('#msg-a1 .ah-built-card .ah-bc-title')?.textContent || '',
      inlineAsOf: hostOff.querySelector('#msg-a1 .ah-built-card .ah-bc-asof')?.textContent || '',
    };

    // Propose from the expanded card
    hostOff.querySelector('#msg-a1 .ah-built-card [data-button-kind="propose"]').click();
    await flush();
    const inlineSlot = hostOff.querySelector('#msg-a1 [data-built-proposal-id="prop-1"]');
    const inlineBeforeApprove = enabledBtns(inlineSlot);

    // (b) Error -> after real refreshThread/renderThread, error text visible & Approve still enabled
    offEnv.ctx.proposalActMode = 'error';
    const fetchesBeforeErr = threadFetchCount();
    const errRes = await offEnv.w.actOnProposal('prop-1', 'approve');
    await flush();
    const afterErrorRefresh = {
      status: errRes && errRes.status,
      fetchedThread: threadFetchCount() - fetchesBeforeErr,
      slotConnected: !!(inlineSlot && inlineSlot.isConnected),
      compactReturned: !!hostOff.querySelector('#msg-a1 [data-built-card-compact]'),
      cardTitle: hostOff.querySelector('#msg-a1 .ah-built-card .ah-bc-title')?.textContent || '',
      errText: hostOff.querySelector('#msg-a1 .ah-proposal-error')?.textContent || '',
      enabledBtns: enabledBtns(hostOff.querySelector('#msg-a1 [data-built-proposal-id="prop-1"]')),
    };

    // (a) Approve success -> after real refreshThread/renderThread, Approved visible & no enabled Approve
    offEnv.ctx.proposalActMode = 'card';
    const fetchesBeforeApprove = threadFetchCount();
    const inlineActRes = await offEnv.w.actOnProposal('prop-1', 'approve');
    await flush();
    const afterApproveRefresh = {
      status: inlineActRes && inlineActRes.status,
      fetchedThread: threadFetchCount() - fetchesBeforeApprove,
      slotConnected: !!(inlineSlot && inlineSlot.isConnected),
      compactReturned: !!hostOff.querySelector('#msg-a1 [data-built-card-compact]'),
      cardTitle: hostOff.querySelector('#msg-a1 .ah-built-card .ah-bc-title')?.textContent || '',
      enabledBtns: enabledBtns(hostOff.querySelector('#msg-a1 [data-built-proposal-id="prop-1"]')),
      slotText: hostOff.querySelector('#msg-a1 [data-built-proposal-id="prop-1"]')?.textContent || '',
    };

    // (c) Second plain refreshThread later (with a new message) keeps expanded cards & outcome
    offEnv.ctx.messages = offEnv.ctx.messages.concat([
      { id: 'u2', ts: 1733688200, sender_member_id: 'avery', body: 'Thanks!' },
    ]);
    await offEnv.w.refreshThread();
    await flush();
    const afterPlainRefresh = {
      newMsgVisible: !!(hostOff.querySelector('#msg-u2') && hostOff.querySelector('#msg-u2').textContent.includes('Thanks!')),
      ordinaryCardIntact: !!(hostOff.querySelector('#msg-a_prop') && hostOff.querySelector('#msg-a_prop').textContent.includes('Ordinary chat card')),
      slotConnected: !!(inlineSlot && inlineSlot.isConnected),
      compactCount: hostOff.querySelectorAll('[data-built-card-compact]').length,
      expandedCount: hostOff.querySelectorAll('.ah-built-card').length,
      slotText: hostOff.querySelector('#msg-a1 [data-built-proposal-id="prop-1"]')?.textContent || '',
      enabledBtns: enabledBtns(hostOff.querySelector('#msg-a1 [data-built-proposal-id="prop-1"]')),
    };

    // Map cleanup: deleted message drops its entry; channel switch clears previous channel
    offEnv.ctx.messages = [msgNoId, msgOrdinary];
    await offEnv.w.refreshThread();
    await flush();
    const mapSizeAfterDelete = vm.runInContext('expandedBuiltMessageCards.size', offEnv.vmc);

    offEnv.ctx.channelMessages = {
      ch_other: [{
        id: 'o1', ts: 1733688300, sender_member_id: 'argyle', body: 'Other room.',
        card: sampleCard({ header: { title: 'Other room card' } }),
      }],
    };
    vm.runInContext("activeChannelId = 'ch_other';", offEnv.vmc);
    await offEnv.w.refreshThread();
    await flush();
    const afterChannelSwitch = {
      mapSize: vm.runInContext('expandedBuiltMessageCards.size', offEnv.vmc),
      compactCount: hostOff.querySelectorAll('[data-built-card-compact]').length,
      expandedCount: hostOff.querySelectorAll('.ah-built-card').length,
    };

    return {
      compactTitle, compactHasBold, showLabel, onclickAttr, openedInHome, inlineRendered,
      inlineBeforeApprove, afterErrorRefresh, afterApproveRefresh, afterPlainRefresh,
      mapSizeAfterDelete, afterChannelSwitch,
      errors: onEnv.ctx.errors.concat(offEnv.ctx.errors),
    };
  },

  async delayed_keep_preserves_identity_and_recent_star() {
    const { w, ctx } = fresh();
    ctx.deferKeep = true;
    w.PwaHome.open();
    await flush();

    const cardA = sampleCard({ header: { label: 'A', title: 'Card A', line: 'Line A' } });
    const cardB = sampleCard({ header: { label: 'B', title: 'Card B', line: 'Line B' } });

    // Open A, tap Keep (POST stays pending)
    w.PwaHome.showBuiltCard(cardA);
    await flush();
    w.document.querySelector('#pwa-home .ah-bc-keep-btn').click();
    await flush();

    // Before Keep A resolves, open B
    w.PwaHome.showBuiltCard(cardB);
    await flush();

    // Now resolve Keep A's POST
    ctx.deferKeep = false;
    while (ctx.pendingKeeps.length) ctx.pendingKeeps.shift()();
    await flush();

    const visibleTitleAfterResolve = w.document.querySelector('#pwa-home .ah-bc-title')?.textContent || '';
    const visibleKeepBtn = w.document.querySelector('#pwa-home .ah-bc-keep-btn');
    const visibleKeepState = visibleKeepBtn
      ? { text: visibleKeepBtn.textContent, disabled: visibleKeepBtn.disabled }
      : null;
    const recentSnapshot = w.PwaHome.recent().map(r => ({
      title: r.title,
      keptId: r.keptId || null,
      builtTitle: r.builtCard && r.builtCard.header && r.builtCard.header.title,
    }));
    const keptIds = w.PwaHome.keptCards().map(k => ({
      id: k.id,
      title: k.card && k.card.header && k.card.header.title,
    }));

    // Check recent strip icons: A carries ah-kept-mark, B does not
    const recentTiles = Array.from(w.document.querySelectorAll('#pwa-home .ah-recent-strip .ah-recent-tile'));
    const tileA = recentTiles.find(t => t.textContent.includes('Card A'));
    const tileB = recentTiles.find(t => t.textContent.includes('Card B'));
    const tileAHasKeptMark = !!(tileA && tileA.querySelector('.ah-recent-ic.ah-kept-mark'));
    const tileBHasKeptMark = !!(tileB && tileB.querySelector('.ah-recent-ic.ah-kept-mark'));

    // Reopen B from its recent tile -> MUST open Card B (not Card A!)
    tileB.click();
    await flush();
    const reopenedBTitle = w.document.querySelector('#pwa-home .ah-bc-title')?.textContent || '';

    // Reopen A from its recent tile -> opens Card A as Kept
    const tileA2 = Array.from(w.document.querySelectorAll('#pwa-home .ah-recent-strip .ah-recent-tile'))
      .find(t => t.textContent.includes('Card A'));
    tileA2.click();
    await flush();
    const reopenedATitle = w.document.querySelector('#pwa-home .ah-bc-title')?.textContent || '';
    const reopenedAKeptText = w.document.querySelector('#pwa-home .ah-bc-keep-btn')?.textContent || '';

    return {
      visibleTitleAfterResolve,
      visibleKeepState,
      recentSnapshot,
      keptIds,
      tileAHasKeptMark,
      tileBHasKeptMark,
      reopenedBTitle,
      reopenedATitle,
      reopenedAKeptText,
      errors: ctx.errors,
    };
  },

  async remove_currently_shown_kept_card_redraws_unkept() {
    const stored = sampleCard({ header: { label: 'Trip', title: 'Moonkite checklist', line: 'Ready soon.' } });
    const { w, ctx } = fresh({
      kept: [{ id: 'k1', card: stored, open_count: 1, last_opened_at: null }],
    });
    w.PwaHome.open();
    await flush();

    // Open k1 via kept chip -> visible card shows Kept (disabled)
    const chip = w.document.querySelector('#pwa-home .ah-chip-kept[data-kept-id="k1"]');
    chip.click();
    await flush();
    const btnBefore = w.document.querySelector('#pwa-home .ah-bc-keep-btn');
    const before = {
      text: btnBefore?.textContent,
      disabled: btnBefore?.disabled,
      pressed: btnBefore?.getAttribute('aria-pressed'),
      isKeptClass: btnBefore?.classList.contains('is-kept'),
    };

    // Long-press k1 chip -> Remove -> visible card must redraw with Keep enabled
    chip.dispatchEvent(new w.MouseEvent('mousedown', { button: 0, bubbles: true }));
    await flush(540);
    chip.dispatchEvent(new w.MouseEvent('mouseup', { button: 0, bubbles: true }));
    w.document.querySelector('.pwa-prompt-overlay [data-yes]').click();
    await flush();

    const btnAfter = w.document.querySelector('#pwa-home .ah-bc-keep-btn');
    const after = {
      title: w.document.querySelector('#pwa-home .ah-bc-title')?.textContent || '',
      text: btnAfter?.textContent,
      disabled: btnAfter?.disabled,
      pressed: btnAfter?.getAttribute('aria-pressed'),
      isKeptClass: btnAfter?.classList.contains('is-kept'),
      keptCount: w.PwaHome.keptCards().length,
    };

    // Re-keeping the now-unkept visible card works again
    btnAfter.click();
    await flush();
    const btnReKept = w.document.querySelector('#pwa-home .ah-bc-keep-btn');
    const reKept = {
      text: btnReKept?.textContent,
      disabled: btnReKept?.disabled,
      keptCount: w.PwaHome.keptCards().length,
    };
    return { before, after, reKept, errors: ctx.errors };
  },

  async standalone_proposal_act_approve_dismiss_error_and_detached() {
    const { w, ctx } = fresh({ realRenderCard: true });
    w.PwaHome.open();
    await flush();

    const openProposalFromBuilt = async () => {
      w.PwaHome.showBuiltCard(sampleCard());
      await flush();
      w.document.querySelector('#pwa-home [data-button-kind="propose"]').click();
      await flush();
      return w.document.querySelector('#pwa-home .ah-card-host [data-built-proposal-id]');
    };
    const enabledBtns = el => el
      ? Array.from(el.querySelectorAll('button')).filter(b => !b.disabled).map(b => b.textContent)
      : [];

    // 1. Error status -> error message shown, Approve stays enabled
    const slot1 = await openProposalFromBuilt();
    const pid1 = slot1.dataset.builtProposalId;
    const onclickApprove = slot1.querySelector('button')?.getAttribute('onclick') || '';
    ctx.proposalActMode = 'error';
    const errRes = await w.actOnProposal(pid1, 'approve');
    await flush();
    const afterError = {
      returnedStatus: errRes && errRes.status,
      enabledBtns: enabledBtns(slot1),
      errText: slot1.querySelector('.ah-proposal-error')?.textContent || '',
    };

    // 2. Network failure -> returns null, Approve stays enabled
    ctx.proposalActMode = 'network_error';
    const netRes = await w.actOnProposal(pid1, 'approve');
    await flush();
    const afterNetErr = {
      returnedNull: netRes === null,
      enabledBtns: enabledBtns(slot1),
      errText: slot1.querySelector('.ah-proposal-error')?.textContent || '',
    };

    // 3. Approve success with card -> no enabled Approve remains, Approved shown
    ctx.proposalActMode = 'card';
    const okRes = await w.actOnProposal(pid1, 'approve');
    await flush();
    const afterApprove = {
      returnedStatus: okRes && okRes.status,
      enabledBtns: enabledBtns(slot1),
      slotText: slot1.textContent,
    };

    // 4. Dismissal -> no enabled buttons remain, Dismissed shown
    const slot2 = await openProposalFromBuilt();
    const pid2 = slot2.dataset.builtProposalId;
    const disRes = await w.actOnProposal(pid2, 'dismiss');
    await flush();
    const afterDismiss = {
      returnedStatus: disRes && disRes.status,
      enabledBtns: enabledBtns(slot2),
      slotText: slot2.textContent,
    };

    // 5. Success without card -> plain textContent outcome line (XSS safe)
    const slot3 = await openProposalFromBuilt();
    const pid3 = slot3.dataset.builtProposalId;
    ctx.proposalActMode = 'plain_message';
    await w.actOnProposal(pid3, 'approve');
    await flush();
    const afterPlain = {
      enabledBtns: enabledBtns(slot3),
      outcomeText: slot3.querySelector('.ah-proposal-outcome')?.textContent || '',
      hasBoldEl: !!slot3.querySelector('b'),
    };

    // 6. Detached by navigation while act is in flight -> ignored cleanly
    ctx.proposalActMode = 'card';
    const slot4 = await openProposalFromBuilt();
    const pid4 = slot4.dataset.builtProposalId;
    ctx.deferProposalAct = true;
    const inflight = w.actOnProposal(pid4, 'approve');
    await flush();
    w.PwaHome.showBuiltCard(sampleCard({ header: { title: 'Card C' } }));
    await flush();
    const slot4Connected = slot4.isConnected;
    ctx.deferProposalAct = false;
    while (ctx.pendingProposalActs.length) ctx.pendingProposalActs.shift()();
    await inflight;
    await flush();
    const afterDetached = {
      slot4Connected,
      visibleTitle: w.document.querySelector('#pwa-home .ah-bc-title')?.textContent || '',
    };

    return {
      pid1, onclickApprove, afterError, afterNetErr, afterApprove, afterDismiss, afterPlain, afterDetached,
      errors: ctx.errors,
    };
  },
};

(async () => {
  const out = {};
  for (const name of cases) {
    out[name] = await RUN[name]();
  }
  process.stdout.write(JSON.stringify(out));
})().catch(e => {
  process.stderr.write(String(e && e.stack || e) + '\n');
  process.exit(1);
});
"""


def run_cases(names):
    harness_path = os.path.join(SCRATCH, 'harness.js')
    helpers_path = os.path.join(SCRATCH, 'helpers.js')
    cases_path = os.path.join(SCRATCH, 'cases.json')
    with open(harness_path, 'w', encoding='utf-8') as f:
        f.write(HARNESS)
    with open(helpers_path, 'w', encoding='utf-8') as f:
        f.write(extract_app_messages_helpers())
    with open(cases_path, 'w', encoding='utf-8') as f:
        json.dump(names, f)
    proc = subprocess.run(
        ['node', harness_path, BUILT_MOD, CLOCK_MOD, CARDS_MOD, SHELL_MOD, HOME_MOD, helpers_path, cases_path],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(f'jsdom harness failed ({proc.returncode}):\n{proc.stderr}\n{proc.stdout}')
    return json.loads(proc.stdout)


def main():
    try:
        names = [
            'long_calendar_ids_and_encoded_links',
            'rich_parts_and_route_messages',
            'rich_image_urls_and_avatar_data',
            'every_part_renders',
            'xss_strings_stay_text_no_img',
            'tick_box_ref_only_and_existing_paths',
            'buttons_dispatch_and_propose_posts',
            'keepable_rule_and_home_reply_keep_recent',
            'kept_load_refresh_offline_and_long_press_remove',
            'greeting_insight_runner_up',
            'messages_render_card_compact_and_show',
            'delayed_keep_preserves_identity_and_recent_star',
            'remove_currently_shown_kept_card_redraws_unkept',
            'standalone_proposal_act_approve_dismiss_error_and_detached',
        ]
        duration = run_cases(['place_drive_duration'])
        assert duration['place_drive_duration'] == {'ok': True}
        print('  ok    place_drive_duration', flush=True)
        res = run_cases(names)
        assert res['long_calendar_ids_and_encoded_links'] == {'ok': True}
        print('  ok    long_calendar_ids_and_encoded_links')
        assert res['rich_parts_and_route_messages'] == {'ok': True}, res['rich_parts_and_route_messages']
        print('  ok    rich_parts_and_route_messages')
        assert res['rich_image_urls_and_avatar_data'] == {'ok': True}, res['rich_image_urls_and_avatar_data']
        print('  ok    rich_image_urls_and_avatar_data')

        def run_check(label, fn):
            fn()
            print(f'  ok    {label}')

        def _every_part():
            r = res['every_part_renders']
            assert not r['errors'], r['errors']
            assert r['kicker'] == 'This week'
            assert r['title'] == 'Trip checklist'
            assert r['line'] == 'Three items left.'
            assert r['numberVal'] == '3' and r['numberCap'] == 'open items'
            assert r['factMembers'][0] == {'member': 'avery', 'hasBar': True, 'color': '#287a72'}, r['factMembers']
            assert r['factMembers'][1] == {'member': 'jordan', 'hasBar': True, 'color': '#cf7c44'}, r['factMembers']
            assert [x['hasBox'] for x in r['listRows']] == [True, True, True, False], r['listRows']
            assert r['times'] == [['2:00 PM', 'Cloud orchestra'], ['5:00 PM', 'Paper comet workshop']]
            assert [p['name'] for p in r['people']] == ['Avery', 'Pip']
            assert all(p['hasAv'] for p in r['people'])
            # avatar + moment render; unresolvable board single id omitted
            assert len(r['images']) == 2, r['images']
            assert r['images'][0] == {'source': 'avatar', 'src': None, 'name': 'Avery'}
            assert r['images'][1] == {'source': 'moment', 'src': 'ingress/api/moments/mom-99/media?tok=demo', 'name': None}
            assert r['note'] == 'Leave five minutes early for bridge traffic.'
            assert r['asOf12'] == 'as of 4:12', r['asOf12']
            assert r['asOf24'] == 'as of 16:12', r['asOf24']
        run_check('every_part_renders', _every_part)

        def _xss():
            r = res['xss_strings_stay_text_no_img']
            assert not r['errors'], r['errors']
            assert r['titleText'] == '<img src=x onerror="window.__xss=1">', r['titleText']
            assert r['imgCount'] == 0, f"unexpected img elements: {r['imgCount']}"
            assert not r['xssTriggered'], 'XSS executed!'
        run_check('xss_strings_stay_text_no_img', _xss)

        def _ticks():
            r = res['tick_box_ref_only_and_existing_paths']
            assert not r['errors'], r['errors']
            assert r['boxCount'] == 3 and r['rowCount'] == 4, r
            assert r['ticks']['chore'] == ['ch-1'], r['ticks']
            assert r['ticks']['task'] == ['ht-2'], r['ticks']
            assert r['ticks']['list_item'] == [
                {'id': 'li-3', 'checked': True},
                {'id': 'li-3', 'checked': False},
            ], r['ticks']
            assert r['choreDisabledAfterTick'] and r['taskDisabledAfterTick']
            assert not r['listDisabledAfterTick']
            assert r['revertedOnFail'], 'failed tick did not revert checkbox'
        run_check('tick_box_ref_only_and_existing_paths', _ticks)

        def _buttons():
            r = res['buttons_dispatch_and_propose_posts']
            assert not r['errors'], r['errors']
            assert r['events']['openCard'] == [{'card': 'lists', 'params': {}}]
            assert r['events']['openScreen'] == ['chores']
            assert r['events']['reply'] == ["What's for dinner?"]
            assert r['propUrls'] == ['ingress/api/me/card_proposal', 'ingress/api/me/card_proposal']
            assert not r['hasRootRelative'], 'found root-relative fetch'
            assert r['propBody'] == {
                'label': 'Add reminder',
                'action_type': 'add_chore',
                'summary': 'Add packing chore',
                'payload': {'title': 'Pack bags'},
            }, r['propBody']
            assert 'kind' not in r['propBody']
            assert r['events']['proposalCards'][0]['proposal_id'] == 'prop-1'
            assert r['events']['refusals'] == ['That action is not allowed.']
        run_check('buttons_dispatch_and_propose_posts', _buttons)

        def _keep_and_recent():
            r = res['keepable_rule_and_home_reply_keep_recent']
            assert not r['errors'], r['errors']
            assert r['keepableChecks'] == {
                'noSources': False, 'sourcesNoBind': False,
                'numberBind': True, 'factBind': True, 'eachBind': True,
            }, r['keepableChecks']
            assert r['staticState'] == {
                'beat': 'Here is a static note.', 'title': 'Static note', 'hasKeepBtn': False,
            }, r['staticState']
            assert r['keepBefore'] == 'Keep' and r['keepAfter'] == 'Kept'
            assert r['keptChipLabels'] == ['Trip checklist']
            # Kept chip appears AFTER the 5 fixed chips
            assert r['chipLabels'][:5] == ['My day', "Who's driving", 'Dinner', 'Chores', 'Lists']
            assert 'Trip checklist' in r['chipLabels'][5]
            assert r['recentRedraw'] == {'newCalls': 0, 'title': 'Static note'}, r['recentRedraw']
            assert r['refusalBeat'] == 'You need parent approval for that.'
        run_check('keepable_rule_and_home_reply_keep_recent', _keep_and_recent)

        def _kept_lifecycle():
            r = res['kept_load_refresh_offline_and_long_press_remove']
            assert not r['errors'], r['errors']
            assert r['immediateVal'] == '3' and r['immediateAsOf'] == 'as of 4:12'
            assert r['refreshedVal'] == '1' and r['refreshedAsOf'] == 'as of 5:30'
            assert r['offlineKept'] == {'title': 'Weekly drives', 'asOf': 'as of 2:05', 'bubbleHidden': True}
            assert 'Remove this card?' in r['sheetText'] and 'Remove' in r['sheetText'] and 'Cancel' in r['sheetText']
            assert r['afterCancelCount'] == 2
            assert r['afterChipRemove'] == ['k2']
            assert r['keptStripTileCount'] == 1, r['keptStripTileCount']
            assert r['recentStripTileCount'] == 1, r['recentStripTileCount']
            assert r['afterTileRemove'] == 0
            assert r['deletes'] == ['ingress/api/me/kept_cards/k1', 'ingress/api/me/kept_cards/k2']
            assert r['browserConfirmCalls'] == 0, 'must never call window.confirm/alert'
        run_check('kept_load_refresh_offline_and_long_press_remove', _kept_lifecycle)

        def _greeting_insight():
            r = res['greeting_insight_runner_up']
            assert not r['errors'], r['errors']
            assert r['firstActive'] == 'day', f"insight took first slot: {r}"
            assert r['secondActive'] == 'built_card', r
            assert r['secondWhy'] == 'Why: Thursday rides are piling up', r
            assert r['secondTitle'] == 'Thursday rides', r
        run_check('greeting_insight_runner_up', _greeting_insight)

        def _messages_compact():
            r = res['messages_render_card_compact_and_show']
            assert not r['errors'], r['errors']
            assert r['compactTitle'] == '<b>Trip</b> status' and not r['compactHasBold']
            assert r['showLabel'] == 'Show'
            assert r['onclickAttr'] == 'showBuiltMessageCard(this)', r['onclickAttr']
            assert r['openedInHome'] == {'isOpen': True, 'homeTitle': '<b>Trip</b> status'}, r['openedInHome']
            assert r['inlineRendered'] == {
                'isOpen': False, 'compactGone': True,
                'inlineTitle': 'Trip checklist', 'inlineAsOf': 'as of 4:12',
            }, r['inlineRendered']
            assert 'Approve' in r['inlineBeforeApprove'], r['inlineBeforeApprove']
            # (b) Error response survives real refreshThread + renderThread
            err = r['afterErrorRefresh']
            assert err['status'] == 'error', err
            assert err['fetchedThread'] == 1, err
            assert err['slotConnected'] is True and not err['compactReturned'], err
            assert err['cardTitle'] == 'Trip checklist', err
            assert err['errText'] == 'Only a parent can approve this.', err
            assert 'Approve' in err['enabledBtns'], err
            # (a) Approve success survives real refreshThread + renderThread
            ok = r['afterApproveRefresh']
            assert ok['status'] == 'success', ok
            assert ok['fetchedThread'] == 1, ok
            assert ok['slotConnected'] is True and not ok['compactReturned'], ok
            assert ok['cardTitle'] == 'Trip checklist', ok
            assert ok['enabledBtns'] == [], ok
            assert 'Approved' in ok['slotText'], ok
            # (c) A second plain refreshThread keeps expanded cards and outcome
            plain = r['afterPlainRefresh']
            assert plain['newMsgVisible'] is True and plain['ordinaryCardIntact'] is True, plain
            assert plain['slotConnected'] is True, plain
            assert plain['compactCount'] == 0 and plain['expandedCount'] == 2, plain
            assert plain['enabledBtns'] == [] and 'Approved' in plain['slotText'], plain
            # Cleanup on deleted message and channel switch
            assert r['mapSizeAfterDelete'] == 1, r['mapSizeAfterDelete']
            assert r['afterChannelSwitch'] == {'mapSize': 0, 'compactCount': 1, 'expandedCount': 0}, r['afterChannelSwitch']
        run_check('messages_render_card_compact_and_show', _messages_compact)

        def _delayed_keep():
            r = res['delayed_keep_preserves_identity_and_recent_star']
            assert not r['errors'], r['errors']
            assert r['visibleTitleAfterResolve'] == 'Card B', r
            assert r['visibleKeepState'] == {'text': 'Keep', 'disabled': False}, r
            assert r['keptIds'] == [{'id': 'kc_1', 'title': 'Card A'}], r['keptIds']
            by_title = {x['title']: x for x in r['recentSnapshot']}
            assert by_title['Card A'] == {'title': 'Card A', 'keptId': 'kc_1', 'builtTitle': 'Card A'}, r['recentSnapshot']
            assert by_title['Card B'] == {'title': 'Card B', 'keptId': None, 'builtTitle': 'Card B'}, r['recentSnapshot']
            assert r['tileAHasKeptMark'] is True, 'kept recent tile missing ah-kept-mark'
            assert r['tileBHasKeptMark'] is False, 'unkept recent tile got ah-kept-mark'
            assert r['reopenedBTitle'] == 'Card B', r
            assert r['reopenedATitle'] == 'Card A' and r['reopenedAKeptText'] == 'Kept', r
        run_check('delayed_keep_preserves_identity_and_recent_star', _delayed_keep)

        def _remove_shown_kept():
            r = res['remove_currently_shown_kept_card_redraws_unkept']
            assert not r['errors'], r['errors']
            assert r['before'] == {'text': 'Kept', 'disabled': True, 'pressed': 'true', 'isKeptClass': True}, r['before']
            assert r['after'] == {
                'title': 'Moonkite checklist', 'text': 'Keep', 'disabled': False,
                'pressed': 'false', 'isKeptClass': False, 'keptCount': 0,
            }, r['after']
            assert r['reKept'] == {'text': 'Kept', 'disabled': True, 'keptCount': 1}, r['reKept']
        run_check('remove_currently_shown_kept_card_redraws_unkept', _remove_shown_kept)

        def _standalone_proposals():
            r = res['standalone_proposal_act_approve_dismiss_error_and_detached']
            assert not r['errors'], r['errors']
            assert r['onclickApprove'] == f"actOnProposal('{r['pid1']}','approve')", r['onclickApprove']
            assert r['afterError']['returnedStatus'] == 'error', r['afterError']
            assert 'Approve' in r['afterError']['enabledBtns'], r['afterError']
            assert r['afterError']['errText'] == 'Only a parent can approve this.', r['afterError']
            assert r['afterNetErr']['returnedNull'] is True, r['afterNetErr']
            assert 'Approve' in r['afterNetErr']['enabledBtns'], r['afterNetErr']
            assert r['afterApprove']['returnedStatus'] == 'success', r['afterApprove']
            assert r['afterApprove']['enabledBtns'] == [], r['afterApprove']
            assert 'Approved' in r['afterApprove']['slotText'], r['afterApprove']
            assert r['afterDismiss']['returnedStatus'] == 'success', r['afterDismiss']
            assert r['afterDismiss']['enabledBtns'] == [], r['afterDismiss']
            assert 'Dismissed' in r['afterDismiss']['slotText'], r['afterDismiss']
            assert r['afterPlain']['enabledBtns'] == [], r['afterPlain']
            assert r['afterPlain']['outcomeText'] == 'Added <b>packing</b> chore.', r['afterPlain']
            assert r['afterPlain']['hasBoldEl'] is False, r['afterPlain']
            assert r['afterDetached'] == {'slot4Connected': False, 'visibleTitle': 'Card C'}, r['afterDetached']
        run_check('standalone_proposal_act_approve_dismiss_error_and_detached', _standalone_proposals)
    finally:
        shutil.rmtree(SCRATCH, ignore_errors=True)


if __name__ == '__main__':
    main()
