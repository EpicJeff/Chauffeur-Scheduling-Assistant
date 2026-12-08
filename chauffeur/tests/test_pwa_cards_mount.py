"""Run catalog adoption and Messages' Show button under jsdom, with TEMP scratch."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from pwa_pure import function_body

ROOT = Path(__file__).resolve().parents[1]


class MountTests(unittest.TestCase):
    def test_catalog_adoption_and_messages_show(self):
        template = (ROOT / 'templates/app.html').read_text(encoding='utf-8')
        functions = '\n'.join(function_body(template, name)
                              for name in ('renderCard', 'showAppCard'))
        household = (ROOT / 'static/pwa_household.js').read_text(encoding='utf-8')
        builders = '\n'.join(function_body(household, name) for name in (
            'pwaMountHouseScreen', 'pwaAdoptHouseNode', 'pwaAdoptProjectsNode',
            'pwaRestoreProjectsNode', 'pwaHouseSegments', 'pwaHouseSegment', 'pwaRefreshHouseScreen'))
        drive_functions = '\n'.join(function_body(template, name) for name in (
            'openActionSheet', 'resetDriveSheet', 'driveSheetLegOpen', 'loadDriveSheet'))
        refresh_functions = '\n'.join(function_body(template, name) for name in (
            'fetchChores', 'renderChores', 'fetchHouseLists', 'renderHouseLists',
            'fetchHouseholdTasks', 'renderHouseholdTasks'))
        start = template.index('    <div id="action-sheet"')
        sheet = template[start:template.index('    <script>', start)]
        with tempfile.TemporaryDirectory(prefix='chauffeur_card_mount_') as scratch:
            script = Path(scratch, 'probe.js')
            script.write_text(HARNESS, encoding='utf-8')
            inputs = Path(scratch, 'inputs.json')
            inputs.write_text(json.dumps(dict(functions=functions, builders=builders,
                                               drive_functions=drive_functions,
                                               refresh_functions=refresh_functions, sheet=sheet)), encoding='utf-8')
            result = subprocess.run(['node', str(script), str(ROOT / 'static'), str(inputs)],
                                    cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=40)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('catalog mounts and Messages Show passed', result.stdout)


HARNESS = r"""
const fs = require('fs'), assert = require('assert');
const {JSDOM} = require('jsdom');
const inputs = JSON.parse(fs.readFileSync(process.argv[3],'utf8'));
async function run() {
const dom = new JSDOM('<!doctype html><html data-audience="adult"><body><main id="source">'
  + '<div id="myday-container"><div id="myday-content"><article class="pwa-hero" id="hero"></article><section class="pwa-brief-needs" id="needs"></section><section class="pwa-brief-schedule" id="day" data-date="2026-12-08"></section></div></div>'
  + '<div id="days-container"><div id="pane-0"><div id="pane-events"><div class="pwa-plan-rows" hidden><div data-kind="event" data-title="Plan event" data-start="2026-12-08T08:00:00" data-end="2026-12-08T09:00:00"></div></div><div class="pwa-tl"></div></div></div></div>'
  + '<div id="chores-container"><div id="chores-content"></div><div id="house-lists"></div><div id="house-tasks" hidden></div></div>'
  + '<div id="projects-container"></div><div id="action-sheet"><div id="action-sheet-content"></div><span id="sheet-after"></span></div>'
  + '</main><div id="pwa-home"><div id="host"></div></div></body></html>', {url:'http://localhost/app', runScripts:'dangerously'});
const w = dom.window, d = w.document, host = d.getElementById('host');
let role = 'parent', allowed = true;
w.eval(`var selectedMemberId = 'member', currentView = 'myday', mydayOffset = 0;
  var currentDates = ['2026-12-08'], activeDateIndex = 0;
  var houseLists = [{id:'list'}], houseActiveListId = 'list', pwaHouseBalances = [];
  var householdTasksHost = null;
  var pwaHouseActive = null, pwaProjectsAdoption = null;
  var scheduleData = {legs:[{id:'leg',event_id:'event',driver_id:'driver',origin:'Home',destination:'School'}]};
  var selectedDriverId = 'driver';`);
w.currentMemberRole = () => role;
w.pwaIsAdult = () => role !== 'child';
w.pwaAllowed = () => allowed;
w.todayStr = () => '2026-12-08';
w.setView = view => w.currentView = view;
w.pwaRenderBrief = () => {};
w.pwaBriefSelectDate = date => { w.requestedDate = date; };
w.pwaRefreshPlan = () => {};
w.pwaHouseholdCards = () => ['chores','lists','tasks','projects','rewards'].map(id=>({id}));
w.pwaHouseholdInputs = () => ({});
w.choresMine = () => [];
w.choresAvailable = () => [];
w.choresToCheck = () => [];
w.pwaChildStage = () => null;
w.pwaHouseholdLead = () => 'Household';
w.eval(inputs.builders);
w.renderChores = () => {};
w.renderHouseLists = () => {};
w.renderHouseholdTasks = () => {};
w.houseSelectList = id => { w.houseActiveListId = id; };
w.openActionSheet = (...args) => { w.driveArgs = args; };
w.pwaDriveRestore = () => d.getElementById('action-sheet').append(d.getElementById('action-sheet-content'));
w.pwaRowsFromDom = () => [{kind:'drive',eventId:'event',legId:'leg',state:'upcoming',primary:"openActionSheet('Home','School','School','event','leg')"}];
w.eval(fs.readFileSync(process.argv[2] + '/pwa_cards.js','utf8') + '\nwindow.catalogIds = PWA_CARD_IDS;');
w.eval(fs.readFileSync(process.argv[2] + '/pwa_card_mounts.js','utf8'));
assert.deepEqual([...w.PwaCards.ids()].sort(), [...w.catalogIds].sort());
const nodes = {next_thing:'hero',needs_you:'needs',day:'day',plan_day:'pane-events',drive:'action-sheet-content',chores:'chores-content',lists:'house-lists',tasks:'house-tasks',projects:'projects-container',rewards:'chores-content'};
for (const [id, nodeId] of Object.entries(nodes)) {
  const node = d.getElementById(nodeId), parent = node.parentNode, next = node.nextSibling;
  const restore = w.PwaCards.mount(id, host, {date:'today', event_id:'event', segment:'available', list_id:'list'});
  assert.equal(typeof restore, 'function', id);
  assert(host.contains(node), id + ' did not move the builder node');
  assert(!parent.contains(node), id + ' left the original in place');
  assert.equal(d.querySelectorAll('#' + nodeId).length, 1, id + ' duplicated an id');
  if (id === 'chores') assert.equal(host.querySelector('[data-house-segment]').dataset.houseSegment, 'open');
  if (id === 'tasks') assert.equal(node.hidden,false);
  restore(); restore();
  assert.strictEqual(node.parentNode, parent, id + ' changed parent');
  assert.strictEqual(node.nextSibling, next, id + ' changed position');
  if (id === 'tasks') assert.equal(node.hidden,true);
  host.replaceChildren();
}
assert.equal(w.PwaCards.mount('drive',host,{}), null);
assert.equal(w.PwaCards.mount('drive',host,{event_id:'missing'}), null);
assert.equal(w.PwaCards.mount('lists',host,{list_id:'missing'}), null);
role = 'child'; assert.equal(w.PwaCards.mount('chores',host,{}), null); role = 'adult';
assert.equal(w.PwaCards.mount('chores',host,{segment:'check'}), null); role = 'parent';
allowed = false; assert.equal(w.PwaCards.mount('projects',host,{}), null); allowed = true;
const builder = w.pwaRenderBrief; delete w.pwaRenderBrief;
assert.equal(w.PwaCards.mount('day',host,{}), null); w.pwaRenderBrief = builder;
// A builder replacing its own surface must never leave an old copy in home.
const restore = w.PwaCards.mount('day',host,{date:'today'});
w.PwaCardMounts.render('brief', () => {
  const old = d.getElementById('day'), replacement = d.createElement('section');
  replacement.id = 'day'; replacement.className = 'pwa-brief-schedule'; replacement.textContent = 'Fresh';
  replacement.dataset.date = '2026-12-08';
  old.replaceWith(replacement);
});
assert.equal(host.querySelector('#day').textContent, 'Fresh');
assert.equal(d.querySelectorAll('#day').length, 1);
restore(); assert.equal(d.querySelector('#myday-content #day').textContent, 'Fresh');
host.replaceChildren();
// Execute My Day's real paint, including a full rebuild while each piece is
// adopted. Its original renderer, not a second card renderer, owns the copy.
w.eval(fs.readFileSync(process.argv[2] + '/pwa_myday.js','utf8') + '\nwindow.PWA_DAY_KIND_ORDER = PWA_DAY_KIND_ORDER;');
const realRenderBrief = w.pwaRenderBrief, realSelectDate = w.pwaBriefSelectDate;
w.currentView = 'myday'; w.selectedDriverId = null; w.currentDates = [];
w.membersData = [{id:'member',name:'Demo'}]; w.use24h = false;
w.myRequests = {mine:[]};
w.isKeepingUpAdult = () => false; w.kidCan = () => false;
w.mfEscape = s => String(s || '');
w.myDayProgramItems = () => ({timed:[],rest:''});
w.renderRoutineSection = () => ''; w.renderDueSoonSection = () => '';
w.pwaNeedsYouInputs = () => ({});
w.pwaNeedsYou = () => [{title:'Review',why:'Waiting',icon:'!',kind:'request'}];
w.pwaBriefFacts = () => ({}); w.pwaBriefSentence = () => 'Your day';
w.pwaNextThing = () => ({kind:'event',title:'Demo',meta:''});
w.pwaHeroNext = () => ({});
w.HeroCard = {html:()=>'<article class="pwa-hero">Next event</article>'};
const cache = {member:'member',dateStr:'2026-12-08',data:{},routineData:null,programParts:{},weather:null};
w.pwaBriefSelectDate = () => w.pwaPaintBrief(cache);
w.pwaRenderBrief = () => w.pwaPaintBrief(cache);
w.pwaPaintBrief(cache,true);
for (const [id, selector] of Object.entries({day:'.pwa-brief-schedule',next_thing:'.pwa-hero',needs_you:'.pwa-brief-needs'})) {
  const undo = w.PwaCards.mount(id,host,{date:'today'});
  assert.equal(typeof undo,'function',id);
  assert(host.querySelector(selector),id + ' missing real My Day surface');
  w.pwaPaintBrief(cache,true);
  assert(host.querySelector(selector),id + ' lost on full paint');
  assert.equal(d.querySelectorAll(selector).length,1,id + ' duplicated on full paint');
  undo(); undo();
  assert(d.querySelector('#myday-content ' + selector),id + ' did not return after paint');
  host.replaceChildren();
}
// Exercise the real async reader, including the mount's async date completion.
// Fetch resolves only after render returns: a synchronous paint misses the bug.
w.pwaRenderBrief = realRenderBrief; w.pwaBriefSelectDate = realSelectDate;
w.apiBase = ''; w.updateMyDayLabel = () => {};
w._mydayLocalDate = offset => offset ? '2026-12-09' : '2026-12-08';
w.buildPracticeParts = w.buildDatedPracticeParts = async () => ({});
w.fetchRequests = w.fetchChores = w.fetchProposals = w.fetchMind = w.fetchHouseThreads = async () => {};
w.householdTasksAllowed = () => false;
w.pwaBriefWeather = async () => null; w.buildTimeline = () => {};
w.renderStatusBanner = () => '';
w.eval('var timelineInitialized = false, mydaySlideDir = 0, datedTimelineDays = new Map();');
const settle = async () => { for (let i=0; i<12; i++) await Promise.resolve(); };
const asyncFailures = [];
let briefLabel = 'Seed brief';
w.myDayTimelineHtml = () => '<div data-kind="task" data-title="' + briefLabel + '">' + briefLabel + '</div>';
w.HeroCard.html = () => '<article class="pwa-hero">' + briefLabel + '</article>';
w.pwaNeedsYou = () => [{title:briefLabel,why:'Waiting',icon:'!',kind:'request'}];
for (const [id, selector] of Object.entries({day:'.pwa-brief-schedule',next_thing:'.pwa-hero',needs_you:'.pwa-brief-needs'})) {
  let pending = [], reads = 0;
  w.fetch = url => { reads++; return new Promise(resolve => pending.push(() => resolve({ok:true,json:async()=>({})}))); };
  w.mydayOffset = 0;
  w.eval('pwaBriefCache = null;');
  // Seed a real cached brief before the adoption; the refresh reads stay pending.
  const seed = realRenderBrief(true);
  pending.splice(0).forEach(resolve => resolve()); await seed;
  const undo = w.PwaCards.mount(id,host,{date:'today'});
  assert.equal(typeof undo,'function',id);
  briefLabel = 'Refreshed ' + id;
  const refresh = realRenderBrief(true);
  assert(reads >= 4, id + ' did not start real forced reads');
  assert(pending.length, id + ' reads did not outlive the render call');
  pending.splice(0).forEach(resolve => resolve()); await refresh; await settle();
  try {
    for (const piece of ['.pwa-brief-schedule','.pwa-hero','.pwa-brief-needs'])
      assert.equal(d.querySelectorAll(piece).length,1,id + ' duplicated ' + piece + ' on async refresh');
    assert(host.querySelector(selector),id + ' lost its refreshed surface');
    assert(host.querySelector(selector).textContent.includes(briefLabel),id + ' kept stale content');
    assert(!host.querySelector('#myday-content'),id + ' borrowed the containing builder too');
    // A quiet repaint has the same ownership, without making extra reads.
    const beforeQuiet = reads;
    await realRenderBrief();
    assert.equal(reads,beforeQuiet,id + ' quiet paint unexpectedly fetched');
    assert.equal(d.querySelectorAll(selector).length,1,id + ' duplicated on quiet paint');
    assert(host.querySelector(selector),id + ' lost on quiet paint');
    {
      const dated = w.PwaCardMounts.selectDate('tomorrow');
      assert(pending.length,id + ' date selection did not fetch');
      pending.splice(0).forEach(resolve=>resolve()); await dated; await settle();
      assert.equal(d.querySelectorAll('.pwa-brief-schedule').length,1,id + ' duplicated on new date');
      assert.equal(d.querySelector('.pwa-brief-schedule').dataset.date,'2026-12-09');
      if (id !== 'next_thing') assert(host.querySelector(selector),id + ' lost its new date surface');
      assert(!host.querySelector('#myday-content'),id + ' borrowed the whole brief on new date');
      assert.equal(d.querySelectorAll('.pwa-hero').length,0,'A dated brief must retain its no-hero rule');
      const today = w.PwaCardMounts.selectDate('today');
      pending.splice(0).forEach(resolve=>resolve()); await today; await settle();
      assert(host.querySelector(selector),id + ' did not return when its surface became available');
      for (const piece of ['.pwa-brief-schedule','.pwa-hero','.pwa-brief-needs'])
        assert.equal(d.querySelectorAll(piece).length,1,id + ' duplicated after returning to today');
    }
    undo(); undo();
    assert.equal(d.querySelectorAll(selector).length,1,id + ' duplicated after restore');
    assert(d.querySelector('#myday-content ' + selector),id + ' failed to restore refreshed surface');
  } catch (error) { asyncFailures.push(error.message); undo(); }
  // Keep running every card on the failing implementation to expose all cases.
  host.replaceChildren();
}
// A cold mount initially borrows the builder's loading surface, then replaces
// that loan with the finished day section, without losing the original parent.
w.eval('pwaBriefCache = null;');
d.getElementById('myday-content').replaceChildren();
let coldReads = [];
w.fetch = () => new Promise(resolve => coldReads.push(() => resolve({ok:true,json:async()=>({})})));
const coldWrap = d.getElementById('myday-content'), coldParent = coldWrap.parentNode;
const undoCold = w.PwaCards.mount('day',host,{date:'today'});
assert.strictEqual(host.querySelector('#myday-content'),coldWrap);
coldReads.splice(0).forEach(resolve=>resolve()); await settle();
assert(host.querySelector('.pwa-brief-schedule'));
assert(!host.querySelector('#myday-content'));
assert.strictEqual(coldWrap.parentNode,coldParent);
assert.equal(d.querySelectorAll('.pwa-brief-schedule').length,1);
undoCold(); undoCold();
assert.equal(d.querySelectorAll('.pwa-brief-schedule').length,1);
assert(d.querySelector('#myday-content .pwa-brief-schedule'));
host.replaceChildren();
// Plan's own refresh must find its events while the timeline is borrowed.
w.eval(fs.readFileSync(process.argv[2] + '/pwa_clock.js','utf8'));
w.eval(fs.readFileSync(process.argv[2] + '/pwa_plan.js','utf8'));
w.currentView = 'family'; w.currentDates = ['2026-12-08'];
w.pwaBriefSelectDate = async () => {};
w.pwaPeopleChips = () => []; w.pwaPlanStrips = () => [];
w.pwaClock = () => '8:00'; w.pwaClockSuffix = () => '8:00 AM';
const undoPlan = w.PwaCards.mount('plan_day',host,{date:'today'});
await settle(); // The async date callback also invokes the real Plan refresh.
assert(host.querySelector('.pwa-ev').textContent.includes('Plan event'));
host.querySelector('[data-kind="event"]').dataset.title = 'Updated plan';
w.pwaRefreshPlan();
assert(host.querySelector('.pwa-ev').textContent.includes('Updated plan'));
w.pwaRenderPlanDay(d.getElementById('pane-0'));
assert(host.querySelector('.pwa-ev').textContent.includes('Updated plan'));
assert.equal(d.querySelectorAll('#pane-events').length,1);
undoPlan(); assert(d.querySelector('#pane-0 #pane-events .pwa-tl'));
host.replaceChildren();
// Household refreshes repaint their permanent adopted host by id/reference.
// Run the actual async readers and builders for each of these entry points.
w.eval(inputs.refresh_functions);
w.eval(`var choresData = [], rewardsData = [], redemptionsData = [], pwaChoresOwner = null;
  var householdTasksData = [], houseItems = [], houseRevealListsOnly = false;`);
w.householdTasksAllowed = () => true;
w.renderHouseAnchors = w.updateChoresBadge = w.pwaRefreshOverview = () => {};
w.pwaRenderHousehold = () => w.pwaRefreshHouseScreen(w.pwaHouseholdCards());
w.chfFeatureOn = () => true;
w.poolGoalCard = reward => '<button onclick="rewardTap()">' + reward.title + '</button>';
let rewardTaps = 0, completedTasks = [];
w.rewardTap = () => rewardTaps++;
w.completeHouseholdTask = async id => completedTasks.push(id);
w.houseDeadlineBits = () => '';
for (const [id,nodeId] of Object.entries({chores:'chores-content',rewards:'chores-content',lists:'house-lists',tasks:'house-tasks'})) {
  w.currentView = 'chores';
  let pending = [];
  w.fetch = url => new Promise(resolve => pending.push(() => resolve({ok:true,json:async()=>
    url.endsWith('/chores') ? [] : url.endsWith('/points') ? [{name:'Refreshed balance',balance:12}]
    : url.endsWith('/rewards') ? [{id:'reward',title:'Refreshed reward',pooled:true,pool:{}}]
    : url.endsWith('/redemptions?state=pending') ? []
    : url.endsWith('/shopping/lists') ? [{id:'list',name:'Refreshed list'}]
    : url.includes('/shopping/items?') ? [{id:'item',name:'Refreshed item'}]
    : [{id:'task',title:'Refreshed task'}]})));
  const node = d.getElementById(nodeId), parent = node.parentNode, next = node.nextSibling;
  const undo = w.PwaCards.mount(id,host,{});
  assert.equal(typeof undo,'function',id);
  const refresh = id === 'lists' ? w.fetchHouseLists() : id === 'tasks' ? w.fetchHouseholdTasks() : w.fetchChores();
  assert(pending.length,id + ' did not start async reads');
  for (let i=0;i<4;i++) { pending.splice(0).forEach(resolve=>resolve()); await settle(); }
  await refresh;
  assert.strictEqual(host.querySelector('#'+nodeId),node,id + ' replaced its host');
  assert.equal(d.querySelectorAll('#'+nodeId).length,1,id + ' duplicated on refresh');
  assert(node.textContent.includes({chores:'Refreshed balance',rewards:'Refreshed reward',lists:'Refreshed item',tasks:'Refreshed task'}[id]),id + ' did not paint fresh data');
  if (id === 'rewards') { node.querySelector('button').click(); assert.equal(rewardTaps,1); }
  if (id === 'tasks') { node.querySelector('[data-household-complete]').click(); await settle(); assert.deepEqual(completedTasks,['task']); }
  undo(); undo();
  assert.strictEqual(node.parentNode,parent,id + ' restore changed parent');
  assert.strictEqual(node.nextSibling,next,id + ' restore changed position');
  assert.equal(d.querySelectorAll('#'+nodeId).length,1,id + ' duplicated after restore');
  host.replaceChildren();
}
if (asyncFailures.length) throw new Error(asyncFailures.join('\n'));
// Run the real drive entry point and async leg reader without opening the
// sheet, pushing navigation, or starting location sharing on presentation.
d.getElementById('action-sheet').outerHTML = inputs.sheet;
w.eval(fs.readFileSync(process.argv[2] + '/pwa_drive.js','utf8'));
w.eval(inputs.drive_functions);
w.routeContext = null; w.driveLiveContext = null; w.driveSheetData = null;
w.drivePrepChecked = new Set(); w.apiBase = ''; w.currentView = 'myday';
w.PwaNav = {current:()=>null,push:()=>{throw new Error('Drive card pushed a screen');}};
let driveReads = [], driveStarts = 0, liveStarts = 0;
w.fetch = async url => { driveReads.push(url); return {json:async()=>({status:'ready',destination:{label:'School'},passengers:[],prep:{items:[]}})}; };
w.retroSplitState = () => null;
w.forgetDriveSheet = () => {}; w.rememberDriveSheet = () => {};
w.stopDriveLive = () => {}; w.startDriveLive = () => { liveStarts++; };
w.renderDriveSheet = () => w.pwaRenderDriveCards();
w.startDrive = () => { driveStarts++; };
const leg = d.createElement('div');
Object.assign(leg.dataset,{kind:'drive',eventId:'event',legId:'leg',state:'upcoming',title:'School',primary:"openActionSheet('Home','School','School','event','leg')"});
d.getElementById('source').append(leg);
const driveNode = d.getElementById('action-sheet-content'), driveParent = driveNode.parentNode;
const undoDrive = w.PwaCards.mount('drive',host,{event_id:'event'});
await Promise.resolve(); await Promise.resolve();
assert.strictEqual(host.querySelector('#action-sheet-content'), driveNode);
assert.deepEqual(driveReads,['api/drive_sheet/leg']);
assert(d.getElementById('action-sheet').classList.contains('hidden'));
assert.equal(driveNode.classList.contains('translate-y-full'),false);
assert.equal(liveStarts,0);
assert(host.querySelector('.pwa-drive-stops').textContent.includes('School'));
host.querySelector('#btn-start-drive').click(); assert.equal(driveStarts,1);
undoDrive(); undoDrive(); assert.strictEqual(driveNode.parentNode,driveParent);
host.replaceChildren();
// Run the actual renderCard branch and button handler, including hostile title/params.
w.mfEscape = s => String(s || '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const shown = [], opened = []; let enabled = true;
w.PwaHome = {isEnabled:()=>enabled, showCard:(...x)=>shown.push(x), openCardInApp:(...x)=>opened.push(x)};
w.eval(inputs.functions);
host.innerHTML = w.renderCard({kind:'app_card',card:'lists',params:{list_id:"x'\"<"},title:'<img src=x onerror=bad()>'});
assert.equal(host.querySelectorAll('img').length, 0);
assert.equal(host.querySelector('button').textContent.trim(), 'Show');
host.querySelector('button').click();
assert.equal(shown[0][0], 'lists'); assert.equal(shown[0][1].list_id, "x'\"<");
enabled = false; host.querySelector('button').click(); assert.equal(opened[0][0], 'lists');
dom.window.close();
console.log('catalog mounts and Messages Show passed');
}
run().catch(error => { console.error(error); process.exitCode = 1; });
"""


if __name__ == '__main__':
    unittest.main()
