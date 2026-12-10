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
    def test_projects_loading_clears_before_supplemental_reads(self):
        template = (ROOT / 'templates/components/projects_page.html').read_text(encoding='utf-8')
        load = template[template.index('        async load() {'):template.index('        rememberClosed()')]
        self.assertLess(load.index('this.loading = false'), load.index("this.request('api/projects/elsewhere')"))
        body = r"""
const fs=require('fs'), assert=require('assert');
global.window={chfPersonId:()=> 'member'};
global.document={documentElement:{dataset:{}}};
global.localStorage={getItem:()=>null};
eval(fs.readFileSync(process.argv[2],'utf8'));
(async()=>{
 const page=projectsPage('pwa');
 let finish;
 page.request=async path=>path==='api/projects' ? {projects:[{id:'p',title:'Garden'}]}
   : path==='api/members' ? [{id:'member',role:'parent'}]
   : new Promise(resolve=>{finish=resolve;});
 page.defaultAudience=()=>{}; page.fromAddress=async()=>{};
 const pending=page.load();
 await new Promise(resolve=>setTimeout(resolve,0));
 assert.equal(page.projects.length,1);
 assert.equal(page.loading,false,'list loaded while supplemental read is pending');
 finish({situations:[]}); await pending;
  for (const failed of ['elsewhere','pieces','rows','address']) {
   const extra=projectsPage('pwa');
   extra.myId='member'; extra.opened='p';
   extra.request=async path=>path==='api/projects' ? {projects:[{id:'p',title:'Garden'}]}
     : path==='api/members' ? [{id:'member',role:'parent'}]
     : failed==='elsewhere' ? Promise.reject(Error('supplemental offline')) : {situations:[]};
   extra.defaultAudience=()=>{};
   extra.loadPieces=async()=>{if(failed==='pieces') throw Error('supplemental offline');};
   extra.loadRows=async()=>{if(failed==='rows') throw Error('supplemental offline');};
   extra.fromAddress=async()=>{if(failed==='address') throw Error('supplemental offline');};
   await extra.load();
   assert.equal(extra.projects.length,1,failed+' failure must retain the directory');
   assert.equal(extra.projects[0].title,'Garden');
   assert.equal(extra.loading,false);
  }
 page.request=async()=>{throw Error('offline');}; await page.load();
 assert.equal(page.loading,false); assert.equal(page.error,'offline');
  assert.equal(page.projects.length,0,'failed directory read still clears the directory');
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        with tempfile.TemporaryDirectory(prefix='projects_loading_') as scratch:
            script = Path(scratch, 'test.js'); script.write_text(body, encoding='utf-8')
            source = Path(scratch, 'projects.js'); source.write_text(function_body(template, 'projectsPage'), encoding='utf-8')
            result = subprocess.run(['node', str(script), str(source)], cwd=scratch,
                                    capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_projects_card_selection(self):
        template = (ROOT / 'templates/components/projects_page.html').read_text(encoding='utf-8')
        household = (ROOT / 'static/pwa_household.js').read_text(encoding='utf-8')
        builders = '\n'.join(function_body(household, name) for name in (
            'pwaMountHouseScreen', 'pwaAdoptHouseNode', 'pwaAdoptProjectsNode',
            'pwaRestoreProjectsNode', 'pwaHouseSegments', 'pwaHouseSegment', 'pwaRefreshHouseScreen'))
        prefix = HARNESS[:HARNESS.index('assert.deepEqual')]
        body = r"""
const section = d.createElement('section'); section.setAttribute('x-data','projectsPage()');
d.getElementById('projects-container').append(section);
w.eval(inputs.projects);
const page = w.projectsPage('pwa');
page.projects = [{id:'dinner',title:'Dinner'}, {id:'garden',title:'Garden'}];
page.myId = 'member'; page.opened = 'garden';
page.load = async () => {};
page.loadPieces = async () => {};
page.takeDetail = () => {};
page.setAddress = () => {};
const requests = [];
page.request = async path => { requests.push(path); return {}; };
w.Alpine = {$data:() => page, mutateDom:fn => fn()};
const undo = w.PwaCards.mount('projects',host,{project_id:'dinner'});
assert.equal(typeof undo,'function');
await new Promise(r=>setTimeout(r,0));
assert.equal(page.opened,'dinner');
assert(host.contains(section));
assert(requests.includes('api/projects/dinner'));
undo(); host.replaceChildren();
const list = w.PwaCards.mount('projects',host,{});
assert.equal(page.opened,null,'no ids must show list even after opening another project');
list(); host.replaceChildren();
page.opened = 'garden';
let missingEmpty = 0; host.addEventListener('pwa-card-empty',()=>missingEmpty++);
const missing = w.PwaCards.mount('projects',host,{project_id:'missing'});
await new Promise(r=>setTimeout(r,0));
assert.equal(missingEmpty,1); missing();
assert(!requests.includes('api/projects/garden'),'unknown must never open newest/previous');
assert.equal(w.PwaCards.mount('projects',host,{board_id:'orphan'}),null);
// A project created this turn may not yet be in the phone's cached directory.
page.load = async () => { page.projects.push({id:'new-dinner',title:'New dinner'}); };
const newlyStarted = w.PwaCards.mount('projects',host,{project_id:'new-dinner'});
await new Promise(r=>setTimeout(r,0));
assert.equal(page.opened,'new-dinner'); newlyStarted();
// Cancelling a slow read must not switch the shared builder after the next card.
let finishSlow;
page.request = path => path === 'api/projects/dinner'
  ? new Promise(resolve => { finishSlow = resolve; }) : Promise.resolve({});
const slow = w.PwaCards.mount('projects',host,{project_id:'dinner'});
slow();
page.opened='garden'; finishSlow({});
await new Promise(r=>setTimeout(r,0));
assert.equal(page.opened,'garden');
page.request = async()=>({});
// A failed adoption must leave the Projects tab's existing state alone.
const adoptProjects = w.pwaAdoptProjectsNode;
w.pwaAdoptProjectsNode = () => null;
page.opened = 'garden'; page.creating = true;
assert.equal(w.PwaCards.mount('projects',host,{project_id:'dinner'}),null);
assert.equal(page.opened,'garden'); assert.equal(page.creating,true);
assert.equal(host.children.length,0);
w.pwaAdoptProjectsNode = adoptProjects;
// Board uses the real sheet, borrowed inside the card, with its own controls.
const overlay = d.createElement('div'); overlay.dataset.boardSheet='1'; overlay.hidden=true;
overlay.innerHTML='<div data-board-panel tabindex="-1"></div>'; d.body.append(overlay);
overlay.style.padding = '20px';
const boardPanel = overlay.querySelector('[data-board-panel]');
boardPanel.style.maxWidth = '820px';
const originalOverlayStyle = overlay.getAttribute('style'), originalPanelStyle = boardPanel.getAttribute('style');
w.eval(fs.readFileSync(process.argv[2] + '/board_sheet.js','utf8'));
w.fetch = async url => ({ok:true,json:async()=>inputs.board});
const boardUndo = w.PwaCards.mount('projects',host,{project_id:'dinner',board_id:'board-1'});
await Promise.resolve();
assert(!overlay.querySelector('[data-board-close]'),'loading inline board has no close button');
await new Promise(r=>setTimeout(r,0));
assert(host.contains(overlay),'board must be inside card');
assert.equal(overlay.dataset.open,'true');
assert(overlay.querySelector('[data-board-body]'),'real board renderer ran');
assert.equal(d.getElementById('projects-container').style.display,'none');
assert.equal(overlay.querySelector('[data-board-panel]').getAttribute('role'),'region');
assert.equal(w.history.length,1,'inline board must not add a modal history entry');
assert(!overlay.querySelector('[data-board-close]'),'inline board has no visible close button');
const tab = new w.KeyboardEvent('keydown',{key:'Tab',bubbles:true,cancelable:true});
d.body.dispatchEvent(tab); assert(!tab.defaultPrevented,'inline board must not trap the page keyboard');
let closedCards = 0; host.addEventListener('pwa-card-empty',()=>closedCards++);
assert.equal(overlay.style.padding,'0px','inline board removes modal backdrop padding');
assert.equal(boardPanel.style.maxWidth,'none','inline board fills wide cards');
overlay.click(); assert(host.contains(overlay)); assert(!overlay.hidden); assert.equal(closedCards,0);
const escape = () => overlay.querySelector('[data-board-panel]').dispatchEvent(
  new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));
escape(); assert(host.contains(overlay)); assert(!overlay.hidden); assert.equal(closedCards,0);
const photo = overlay.querySelector('[data-board-photo-open]');
assert(photo,'fixture must exercise a real board photo'); photo.click();
assert(overlay.querySelector('[data-board-viewer]'),'photo viewer opened');
escape(); assert(!overlay.querySelector('[data-board-viewer]'),'Escape closes only viewer');
assert(host.contains(overlay)); assert(!overlay.hidden); assert.equal(closedCards,0);
assert.equal(w.history.length,1,'inline photo viewer must not add history');
photo.click(); assert(overlay.querySelector('[data-board-viewer]'));
overlay.click(); assert(!overlay.querySelector('[data-board-viewer]'),'backdrop still closes only viewer');
assert(host.contains(overlay)); assert(!overlay.hidden); assert.equal(closedCards,0);
escape(); assert(!overlay.hidden); assert.equal(closedCards,0);
boardUndo(); assert(!host.contains(overlay)); assert(overlay.hidden);
assert.equal(overlay.getAttribute('style'),originalOverlayStyle,'restore modal padding');
assert.equal(boardPanel.getAttribute('style'),originalPanelStyle,'restore modal max-width');
// Borrowing an already open modal must close its history entry first.
await w.openBoardSheet('dinner','board-1');
assert(overlay.querySelector('[data-board-close]'),'modal keeps its close button');
assert.equal(w.history.state.pwaOverlay,'board');
let historyBacks = 0;
const historyBack = w.history.back.bind(w.history);
w.history.back = () => { historyBacks++; historyBack(); };
const wentBack = new Promise((resolve,reject) => {
  const timer = setTimeout(()=>reject(new Error('modal history did not go back')),2000);
  w.addEventListener('popstate',()=>{ clearTimeout(timer); resolve(); },{once:true});
});
const borrowed = w.PwaCards.mount('projects',host,{project_id:'dinner',board_id:'board-1'});
await wentBack;
await new Promise(r=>setTimeout(r,0));
assert.equal(historyBacks,1,'borrowing must close the old modal');
assert.equal(w.history.state,null,'old modal history entry was consumed: ' + JSON.stringify(w.history.state));
assert(host.contains(overlay)); assert(!overlay.hidden); assert.equal(closedCards,0);
borrowed(); assert(overlay.hidden); assert.equal(w.history.state,null);
// A missing board must signal empty, never fall back to a project's other board.
let empty = 0; host.addEventListener('pwa-card-empty',()=>empty++);
w.fetch = async()=>({ok:false,status:404});
const missingBoard = w.PwaCards.mount('projects',host,{project_id:'dinner',board_id:'missing'});
await new Promise(r=>setTimeout(r,0));
assert.equal(empty,1); missingBoard();
console.log('projects card regressions passed');
"""
        with tempfile.TemporaryDirectory(prefix='projects_card_') as scratch:
            script = Path(scratch, 'probe.js')
            script.write_text(prefix + body + '\ndom.window.close();\n}\nrun().catch(e=>{console.error(e);process.exit(1);});', encoding='utf-8')
            board = json.loads((ROOT / 'tests/fixtures/board_view_v1.json').read_text(encoding='utf-8'))['views']['options']
            board.update(id='board-1', project_id='dinner')
            inputs = Path(scratch, 'inputs.json')
            inputs.write_text(json.dumps(dict(builders=builders, projects=function_body(template, 'projectsPage'), board=board)), encoding='utf-8')
            result = subprocess.run(['node', str(script), str(ROOT / 'static'), str(inputs)],
                                    cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('projects card regressions passed', result.stdout)

    def test_review_regressions(self):
        template = (ROOT / 'templates/app.html').read_text(encoding='utf-8')
        extra = '\n'.join(function_body(template, name) for name in (
            'setView', 'closeActionSheet', 'openMaps', 'markCompleted', 'tapArrived',
            'driveSheetLegOpen', 'stopDriveLive', 'releaseWakeLock',
            'rememberDriveSheet', 'forgetDriveSheet', 'fetchHouseLists'))
        live_extra = '\n'.join(function_body(template, name) for name in (
            'openActionSheet', 'resetDriveSheet', 'loadDriveSheet', 'startDrive',
            'enterEnRouteState', 'startDriveLive', 'driveLiveEnabled',
            'acquireWakeLock', 'pingDriveLocation', 'renderDriveLiveBanner',
            'maybeResumeDriveSheet'))
        start = template.index('    <div id="action-sheet"')
        sheet = template[start:template.index('    <script>', start)]
        prefix = HARNESS[:HARNESS.index('assert.deepEqual')]
        for name, body in REVIEW_CASES.items():
            with self.subTest(finding=name), tempfile.TemporaryDirectory(prefix='card_review_') as scratch:
                script = Path(scratch, 'probe.js')
                script.write_text(prefix + '\nw.eval(inputs.extra);\n' + body + '\ndom.window.close();\n}\nrun().catch(e=>{console.error(e);process.exit(1);});', encoding='utf-8')
                inputs = Path(scratch, 'inputs.json')
                inputs.write_text(json.dumps(dict(extra=extra, live_extra=live_extra,
                                                  builders='', functions='', sheet=sheet)), encoding='utf-8')
                result = subprocess.run(['node', str(script), str(ROOT / 'static'), str(inputs)],
                                        cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=20)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_catalog_adoption_and_messages_show(self):
        template = (ROOT / 'templates/app.html').read_text(encoding='utf-8')
        functions = '\n'.join(function_body(template, name)
                              for name in ('renderCard', 'personalArgyleThreadId', 'showAppCard'))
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

    def test_compact_review_regressions(self):
        template = (ROOT / 'templates/app.html').read_text(encoding='utf-8')
        routine = function_body(template, 'renderRoutineSection')
        pager = function_body(template, 'fetchMoreDays')
        set_view = function_body(template, 'setView')
        readiness = template[template.index('        let pwaScheduleReadiness ='):template.index('        let selectedDriverId =')]
        schedule_reader = readiness + '\n' + function_body(template, 'fetchSchedule')
        prefix = SUMMARY_HARNESS[:SUMMARY_HARNESS.index('  // All 4 cards')]
        for name, body in SUMMARY_REVIEW_CASES.items():
            with self.subTest(finding=name), tempfile.TemporaryDirectory(prefix='summary_review_') as scratch:
                script = Path(scratch, 'probe.js')
                case_body = body.replace('__REAL_SET_VIEW__', json.dumps(set_view))
                case_body = case_body.replace('__SCHEDULE_READER__', json.dumps(schedule_reader))
                script.write_text(prefix + '\nw.eval(' + json.dumps(routine + '\n' + pager) + ');\n' + case_body
                                  + '\ndom.window.close();\n}\nrun().catch(e=>{console.error(e);process.exit(1);});', encoding='utf-8')
                result = subprocess.run(['node', str(script), str(ROOT / 'static')],
                                        cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_compact_summaries(self):
        with tempfile.TemporaryDirectory(prefix='chauffeur_card_summaries_') as scratch:
            script = Path(scratch, 'summaries.js')
            script.write_text(SUMMARY_HARNESS, encoding='utf-8')
            result = subprocess.run(['node', str(script), str(ROOT / 'static')],
                                    cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('compact summaries passed', result.stdout)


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
w.eval(fs.readFileSync(process.argv[2] + '/pwa_myday.js','utf8') + '\nwindow.PWA_DAY_KIND_ORDER = PWA_DAY_KIND_ORDER; window.pwaBriefIsBuilding = () => pwaBriefBuilding;');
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
      // Only the day card follows the picked date; next/needs are today-only.
      if (id === 'day') assert(host.querySelector(selector),id + ' lost its new date surface');
      else assert(!host.querySelector(selector),id + ' borrowed another date\'s surface');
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


DRIVE_SETUP = r"""
w.setView=view=>{w.currentView=view;};
d.getElementById('action-sheet').outerHTML=inputs.sheet;
d.getElementById('pwa-home').remove();
w.eval(fs.readFileSync(process.argv[2]+'/pwa_drive.js','utf8'));
w.eval("var DRIVE_RESUME_KEY='test-drive-resume';");
w.membersData=[{id:'member',role:'parent',argyle_home:true}];
w.apiBase='';w.currentDriverId='driver';w.driveLiveContext=null;w.driveLiveTimer=null;
w.driveWakeLock=null;w.routeContext=null;w.driveSheetData=null;
w.fetch=async()=>({ok:true});
w.openActionSheet=(origin,destination,legTitle,eventId,legId)=>{
  w.routeContext={origin,destination,legTitle,eventId,legId};
  w.driveSheetData={status:'ready'};
  w.pwaDriveOpen.node=d.getElementById('action-sheet-content');
};
w.eval(fs.readFileSync(process.argv[2]+'/pwa_home.js','utf8'));
let releases=0;
function seedLive() {
  w.scheduleData.in_progress_drives=['leg'];w.scheduleData.completed_drives=[];
  w.driveSheetData.status='in_progress';
  w.driveLiveContext={legId:'leg',memberId:'member'};
  w.driveLiveTimer=w.setInterval(()=>{},45000);
  w.driveWakeLock={release(){releases++;}};
  w.rememberDriveSheet();
}
"""


LIVE_SETUP = DRIVE_SETUP + r"""
// Reinstall the real entry point instead of DRIVE_SETUP's isolated close stub.
w.eval(inputs.live_extra);
d.body.insertAdjacentHTML('beforeend','<div id="pwa-stack" hidden></div>');
w.eval(fs.readFileSync(process.argv[2]+'/pwa_nav.js','utf8'));
w.eval("var DRIVE_LIVE_KEY='test-drive-live', DRIVE_PING_MS=45000;");
w.use24h=false;w.mfEscape=s=>String(s||'');w.pwaClock=()=>'';
w.retroSplitState=()=>null;w.memberToken=()=> 'demo-token';
w.getPositionFix=async()=>null;
w.renderDriveSheet=()=>w.pwaRenderDriveCards();
w.showGlobalAlert=message=>{throw new Error(message);};
w.fetch=async()=>({ok:true,json:async()=>({status:'ready',destination:{label:'School'}})});
let wakeRequests=0;
w.navigator.wakeLock={request:async()=>{wakeRequests++;return {release(){releases++;},addEventListener(){}};}};
w.pwaGreetingCandidates=()=>[{card:'drive',params:{event_id:'event'},why:'Drive coming up'}];
w.buildTimeline=()=>w.PwaHome.onBriefUpdated();
const settle=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
"""


REVIEW_CASES = {
    'family day opens Plan on its date': LIVE_SETUP + r"""
let views=[], dates=[];
w.setView=view=>{views.push(view);w.currentView=view;};
w.PwaCardMounts.selectDate=date=>dates.push(date);
w.pwaAllowed=()=>true;
w.PwaHome.openCardInApp('day',{date:'2026-12-10',scope:'family'});
assert.equal(views.pop(),'family');assert.equal(dates.pop(),'2026-12-10');
w.pwaAllowed=view=>view!=='family';
w.PwaHome.openCardInApp('day',{date:'tomorrow',scope:'family'});
assert.equal(views.pop(),'myday');assert.equal(dates.pop(),'tomorrow');
w.pwaAllowed=()=>true;
w.PwaHome.openCardInApp('day',{date:'today'});
assert.equal(views.pop(),'myday');assert.equal(dates.pop(),'today');
""",
    'final 1a Start Drive survives greeting brief repaint': LIVE_SETUP + r"""
w.PwaHome.open();await settle();
const context=w.routeContext;
await w.startDrive();await settle();
assert(!d.getElementById('drive-live').classList.contains('hidden'),'Start Drive repaint hid live lane');
assert.strictEqual(w.routeContext,context,'brief repaint remounted the same card');
const lane=w.driveLiveContext,timer=w.driveLiveTimer,lock=w.driveWakeLock;
w.PwaHome.onBriefUpdated();await settle();
assert.strictEqual(w.routeContext,context);assert.strictEqual(w.driveLiveContext,lane);
assert.strictEqual(w.driveLiveTimer,timer);assert.strictEqual(w.driveWakeLock,lock);
assert(timer&&lock);assert.equal(wakeRequests,1);assert.equal(releases,0);
""",
    'final 1b embedded reload resumes only matching running leg': LIVE_SETUP + r"""
w.scheduleData.in_progress_drives=['leg'];
w.localStorage.setItem('test-drive-resume',JSON.stringify({legId:'leg',eventId:'event'}));
w.PwaHome.open();await settle();
assert(w.driveLiveTimer&&w.driveWakeLock,'reload failed to resume GPS and wake lock');
assert(!d.getElementById('drive-live').classList.contains('hidden'),'reload hid live lane');
assert.equal(wakeRequests,1);
// Reopening an existing live lane must show it without restarting the lane.
const lane=w.driveLiveContext,timer=w.driveLiveTimer,lock=w.driveWakeLock;
w.openActionSheet('Home','School','School','event','leg',{embedded:true});await settle();
assert(!d.getElementById('drive-live').classList.contains('hidden'));
assert.strictEqual(w.driveLiveContext,lane);assert.strictEqual(w.driveLiveTimer,timer);
assert.strictEqual(w.driveWakeLock,lock);assert.equal(wakeRequests,1);
""",
    'final 1c previews never start GPS without matching running resume': LIVE_SETUP + r"""
for(const [running,saved] of [[false,'leg'],[true,'other'],[true,null]]) {
  w.scheduleData.in_progress_drives=running?['leg']:[];
  if(saved)w.localStorage.setItem('test-drive-resume',JSON.stringify({legId:saved}));
  else w.localStorage.removeItem('test-drive-resume');
  w.openActionSheet('Home','School','School','event','leg',{embedded:true});await settle();
  assert.equal(w.driveLiveTimer,null);assert.equal(w.driveLiveContext,null);assert.equal(wakeRequests,0);
}
""",
    'final 2a drive row inside adopted day stays in home': LIVE_SETUP + r"""
w.PwaHome.showCard('day',{date:'today'});
const row=d.createElement('button');row.onclick=()=>w.openActionSheet('Home','School','School','event','leg');
d.querySelector('.ah-card-host .pwa-brief-schedule').append(row);row.click();await settle();
assert(d.querySelector('.ah-card-host #action-sheet-content'),'drive row did not adopt drive into home');
assert.equal(w.PwaHome.recent()[0].params.leg_id,'leg','drive sheet must pass its leg into Show');
assert.equal(w.PwaNav.depth(),0,'drive row pushed a navigation entry');assert(w.history.state.pwaHome);
""",
    'final 2b resume while home open stays in home': LIVE_SETUP + r"""
w.pwaGreetingCandidates=()=>[{card:'day',params:{date:'today'},why:'Today'}];
w.PwaHome.open();
w.scheduleData.in_progress_drives=['leg'];
w.localStorage.setItem('test-drive-resume',JSON.stringify({origin:'Home',destination:'School',legTitle:'School',legId:'leg',eventId:'event'}));
w.maybeResumeDriveSheet();await settle();
assert(d.querySelector('.ah-card-host #action-sheet-content'),'resume pushed drive over home');
assert.equal(w.PwaNav.depth(),0);assert(w.driveLiveTimer&&w.driveWakeLock);
""",
    'final 2c map-only leg leaves home with Back history': LIVE_SETUP + r"""
w.PwaHome.open();
w.openActionSheet('Home','Park','Map',null,'map-leg');await settle();
assert(!w.PwaHome.isOpen(),'no-event leg must leave home');assert.equal(w.PwaNav.depth(),1);
assert(w.history.state.pwaDepth===1);
const back=()=>new Promise(resolve=>{w.addEventListener('popstate',()=>setTimeout(resolve,0),{once:true});w.history.back();});
await back();assert.equal(w.PwaNav.depth(),0);assert(w.history.state.pwaFullApp);
await back();assert(w.history.state.pwaHome,'Back lost Argyle home root');assert(w.PwaHome.isOpen());
""",
    'final 2d stack covers and inerts home safety net': LIVE_SETUP + r"""
w.PwaHome.open();await settle();
const style=d.createElement('style');style.textContent=fs.readFileSync(process.argv[2]+'/pwa_shell.css','utf8');d.head.append(style);
w.PwaNav.push({id:'test',title:'Test',render(){}});
assert(d.getElementById('pwa-home').hasAttribute('inert'),'stack left home interactive');
assert.equal(w.getComputedStyle(d.getElementById('pwa-stack')).bottom,'0px','stack exposes home dock');
w.PwaNav.clear();assert(!d.getElementById('pwa-home').hasAttribute('inert'));
""",
    'final 5 dismiss target is at least 44px': DRIVE_SETUP + r"""
w.PwaHome.open();
const style=d.createElement('style');style.textContent=fs.readFileSync(process.argv[2]+'/pwa_shell.css','utf8');d.head.append(style);
assert(parseFloat(w.getComputedStyle(d.querySelector('.ah-card-dismiss')).minHeight)>=44,'dismiss touch target below 44px');
""",
    'final 6 cold list-only helper chip fetches before fallback': r"""
w.setView=view=>{w.currentView=view;};
allowed=false;role='helper';w.houseLists=[];w.houseListsFetchedFor=null;
let finish,reads=0;
w.fetchHouseLists=()=>{reads++;return new Promise(r=>finish=()=>{w.houseLists=[{id:'granted'}];w.houseListsFetchedFor='member';r();});};
w.pwaMountHouseScreen=(id,seg,body)=>{body.append(d.getElementById('house-lists'));return()=>d.getElementById('chores-container').append(d.getElementById('house-lists'));};
const undo=w.PwaCards.mount('lists',host,{});
assert.equal(typeof undo,'function','list-only chip fell back on cold cache');assert.equal(reads,1);
finish();for(let i=0;i<8;i++)await Promise.resolve();
assert(host.querySelector('#house-lists'),'granted list did not mount');undo();
""",
    '3b drive after Plan, embedded and full app': r"""
let painted = false;
w.setView = view => { w.currentView = view; };
w.buildTimeline = () => { assert.equal(w.currentView,'myday'); painted = true; };
w.pwaRowsFromDom = () => painted ? [{kind:'drive',eventId:'event',legId:'leg',primary:"openActionSheet('Home','School','School','event','leg')"}] : [];
let undo = w.PwaCards.mount('drive',host,{event_id:'event'});
assert.equal(typeof undo,'function','drive must rebuild My Day after Plan'); undo();
painted = false; w.currentView = 'family';
assert.equal(w.PwaCardMounts.openDrive({event_id:'event'}),true,'full-app drive must rebuild too');
""",
    'requested drive leg selects the second row': r"""
w.pwaRowsFromDom = () => [
  {kind:'drive',eventId:'event',legId:'leg',state:'upcoming',primary:"openActionSheet('Home','School','School','event','leg')"},
  {kind:'drive',eventId:'event',legId:'leg-2',state:'upcoming',primary:"openActionSheet('School','Home','Return','event','leg-2')"}
];
let undo = w.PwaCards.mount('drive',host,{event_id:'event',leg_id:'leg-2'});
assert.equal(typeof undo,'function');
assert.equal(w.driveArgs[4],'leg-2','explicit leg must override first event match');undo();
undo=w.PwaCards.mount('drive',host,{event_id:'event'});
assert.equal(w.driveArgs[4],'leg','omitting leg keeps the default rule');undo();
assert.equal(w.PwaCards.mount('drive',host,{event_id:'event',leg_id:'unknown'}),null);
""",
    '3a embedded Maps, completion, arrival and late timer': DRIVE_SETUP + r"""
w.PwaHome.showCard('drive',{event_id:'event'});
let timers=[];w.setTimeout=fn=>timers.push(fn);
d.addEventListener('click',e=>{if(e.target.tagName==='A')e.preventDefault();});
w.openMaps('google');
assert(w.routeContext,'Maps must preserve embedded context');
assert.equal(timers.length,0,'Maps must not schedule legacy cleanup');
seedLive();
w.handleArrivalCheck=async()=>true;
await w.tapArrived();
assert.equal(w.driveLiveTimer,null,'arrival must stop GPS polling through real restore');
assert.equal(w.driveWakeLock,null,'arrival must release the wake lock');
assert.equal(releases,1);assert.equal(w.driveLiveContext,null);
assert.equal(w.localStorage.getItem('test-drive-resume'),null,'arrival must forget resume key');
assert(d.querySelector('#action-sheet #action-sheet-content'),'arrival must restore sheet');
// Navigation and Argyle home Dismiss intentionally preserve a running drive.
for(const navigate of [()=>w.PwaHome.showCard('day',{}),()=>w.PwaHome.dismissCard()]) {
  w.PwaHome.showCard('drive',{event_id:'event'});seedLive();navigate();
  assert(w.driveLiveTimer);assert(w.driveWakeLock);assert(w.driveLiveContext);
  assert(w.localStorage.getItem('test-drive-resume'));
  w.stopDriveLive(true);w.forgetDriveSheet();
}
w.PwaHome.showCard('drive',{event_id:'event'});seedLive();w.closeActionSheet();
assert.equal(w.driveLiveTimer,null,'explicit close must stop polling');
assert.equal(w.driveWakeLock,null);assert.equal(w.localStorage.getItem('test-drive-resume'),null);
w.PwaHome.showCard('drive',{event_id:'event'});
w.fetchSchedule=async()=>{};
await w.markCompleted();
assert.equal(w.routeContext,null,'completion must dismiss the embedded card');
w.routeContext={legId:'later'};
timers.forEach(fn=>fn());assert.equal(w.routeContext.legId,'later','old close must not erase a later drive');
assert.equal(timers.length,0);
""",
    '3 completion after greeting swaps to another drive or day': DRIVE_SETUP + r"""
for(const next of ['drive','day']) {
  let completed=false;
  w.pwaGreetingCandidates=()=>[{card:completed?next:'drive',params:{event_id:completed?'second':'event'},why:'Upcoming'}];
  w.pwaRowsFromDom=()=>[{kind:'drive',eventId:completed?'second':'event',legId:completed?'leg-2':'leg',
    primary:completed?"openActionSheet('Home','Park','Park','second','leg-2')":"openActionSheet('Home','School','School','event','leg')"}];
  w.PwaHome.open();
  assert.equal(d.querySelector('#pwa-home').dataset.mode,'greeting');
  assert.equal(w.routeContext.legId,'leg');
  let timers=[];w.setTimeout=fn=>timers.push(fn);
  let nextContext;
  w.fetchSchedule=async()=>{completed=true;w.PwaHome.onBriefUpdated();nextContext=w.routeContext;};
  await w.markCompleted();
  if(next==='drive')assert.strictEqual(w.routeContext,nextContext,'completion must not dismiss or remount the next greeting drive');
  else assert.equal(w.routeContext,null);
  assert.equal(timers.length,0,'completed greeting must not start legacy cleanup');
}
""",
    '4 list failures clear fetched ownership and allow retry': r"""
w.setView=view=>{w.currentView=view;};
w.apiBase='';w.houseItems=[];w.houseActiveListId=null;
w.renderHouseAnchors=()=>{};w.pwaRenderHousehold=()=>{};
for(const failure of ['no-member','http','network']) {
  w.selectedMemberId='member';w.houseListsFetchedFor='member';w.houseLists=[{id:'real'}];
  w.houseActiveListId=null;
  if(failure==='no-member')w.selectedMemberId=null;
  w.fetch=async()=>{if(failure==='network')throw new Error('offline');return {ok:false};};
  await w.fetchHouseLists();
  assert.equal(w.houseLists.length,0);assert.equal(w.houseListsFetchedFor,null,failure+' must invalidate owner');
  w.selectedMemberId='member';let reads=0;
  w.fetch=async url=>{reads++;return {ok:true,json:async()=>url.endsWith('/items')?[]:[{id:'real'}]};};
  w.pwaMountHouseScreen=(id,seg,body)=>{body.append(d.getElementById('house-lists'));return()=>d.getElementById('chores-container').append(d.getElementById('house-lists'));};
  const undo=w.PwaCards.mount('lists',host,{list_id:'real'});
  await new Promise(setImmediate);
  assert(reads>0,failure+' must retry the list read');
  assert(host.querySelector('#house-lists'),failure+' must mount valid list after retry');undo();host.replaceChildren();
}
""",
    '4a dated day to next or needs': r"""
w.setView = view => { w.currentView = view; };
for (const [id,selector] of [['next_thing','.pwa-hero'],['needs_you','.pwa-brief-needs']]) {
  d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-09"></section>';
  let finish;
  w.pwaBriefSelectDate = () => new Promise(resolve=>{finish=()=>{
    w.PwaCardMounts.render('brief',()=>{d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-08"></section><article class="pwa-hero">Next</article><section class="pwa-brief-needs">Needs</section>';});resolve();};});
  const undo=w.PwaCards.mount(id,host,{});
  assert.equal(typeof undo,'function',id+' must wait for today');
  finish(); await Promise.resolve(); await Promise.resolve();
  assert(host.querySelector(selector),id+' must adopt today after read');undo();host.replaceChildren();
}
""",
    '4a quiet today genuinely empty': r"""
w.setView = view => { w.currentView = view; };
d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-08"></section>';
w.pwaBriefSelectDate=async()=>{};
for(const id of ['next_thing','needs_you']) {
  let empty=0;host.addEventListener('pwa-card-empty',()=>empty++,{once:true});
  const undo=w.PwaCards.mount(id,host,{});
  await Promise.resolve();await Promise.resolve();
  assert(undo===null || empty===1,id+' must fall back when today has no surface');undo?.();
}
""",
    '4a selection joins an already loading today read': r"""
w.setView = view => { w.currentView = view; };
d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-09"></section>';
// The real reader returns early when today's fetch is already in flight.
w.pwaBriefSelectDate=async()=>{};
let empty=0;host.addEventListener('pwa-card-empty',()=>empty++);
const undo=w.PwaCards.mount('next_thing',host,{});
await Promise.resolve();await Promise.resolve();
assert.equal(empty,0,'must not infer an empty today from yesterday/tomorrow while today loads');
w.PwaCardMounts.render('brief',()=>{
  d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-08"></section><article class="pwa-hero">Today</article>';
});
assert(host.querySelector('.pwa-hero'),'must adopt when the in-flight read paints');undo();host.replaceChildren();
d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-09"></section><section class="pwa-brief-needs">Tomorrow needs</section>';
const undoEmpty=w.PwaCards.mount('needs_you',host,{});
assert(!host.querySelector('.pwa-brief-needs'),'must never borrow tomorrow needs');
await Promise.resolve();await Promise.resolve();assert.equal(empty,0);
w.PwaCardMounts.render('brief',()=>{
  d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-08"></section>';
});
await Promise.resolve();await Promise.resolve();
assert.equal(empty,1,'genuinely empty today must fall back after the in-flight paint');undoEmpty();
d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-09"></section>';
const undoError=w.PwaCards.mount('next_thing',host,{});
await Promise.resolve();await Promise.resolve();
d.getElementById('myday-content').insertAdjacentHTML('beforeend','<div class="pwa-brief-error">Could not load</div>');
await Promise.resolve();await Promise.resolve();assert.equal(empty,2,'an in-flight error must also fall back');undoError();
d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-09"></section>';
const undoCancelled=w.PwaCards.mount('next_thing',host,{});
await Promise.resolve();await Promise.resolve();undoCancelled();
d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-08"></section>';
await Promise.resolve();await Promise.resolve();assert.equal(empty,2,'restored pending mount must stop observing');
""",
    '4b plan unreachable and async exhausted': r"""
w.setView = view => { w.currentView = view; };
w.pwaBriefSelectDate=async()=>{}; w.isKeepingUpAdult=()=>false;
w.scheduleData=null;w.currentDates=[];
assert.equal(w.PwaCards.mount('plan_day',host,{date:'tomorrow'}),null,'offline Plan must fall back');
w.scheduleData={}; w.currentDates=['2026-12-08'];w.selectedDriverId=null;
assert.equal(w.PwaCards.mount('plan_day',host,{date:'tomorrow'}),null,'unreachable date must fall back');
w.selectedDriverId='driver';let finish;w.pwaBriefSelectDate=()=>new Promise(r=>finish=r);
let empty=0;host.addEventListener('pwa-card-empty',()=>empty++);
const undo=w.PwaCards.mount('plan_day',host,{date:'tomorrow'});
assert.equal(typeof undo,'function');finish();await Promise.resolve();await Promise.resolve();
assert.equal(empty,1,'exhausted date read must request fallback');undo();
""",
    '6 embedded navigation usage': r"""
w.pwaChildStage=()=>null;w.pwaHouseActive=null;
w.localStorage.setItem('chauffeur_view','myday');
w.updateTabBar=()=>{};w.applyViewVisibility=()=>{};w.fetchChores=()=>{};w.fetchHouseLists=()=>{};
w.pwaSyncShell=()=>{};w.fetchSchedule=()=>{};w.fetchProjects=()=>{};
w.apiBase='';let usage=[];w.fetch=(url,opts)=>{usage.push(JSON.parse(opts.body));return Promise.resolve({ok:true});};
// The telemetry block runs before later view-specific setup; isolate that
// setup by making visibility terminate this real entry point.
w.applyViewVisibility=()=>{throw new Error('view prepared');};
try { w.setView('family',null,{keepHome:true}); } catch(e) { assert.equal(e.message,'view prepared'); }
assert.equal(usage.length,0,'embedded mount must not log app_tab');
w.currentView='myday';try{w.setView('family');}catch(e){}
assert.equal(usage.length,1,'normal tab must retain usage');
""",
    '7 cold list id fetch before validation': r"""
w.setView = view => { w.currentView = view; };
w.houseLists=[];w.houseListsFetchedFor=null;
let finish,reads=0;
w.fetchHouseLists=()=>{reads++;return new Promise(r=>finish=()=>{w.houseLists=[{id:'real'}];w.houseListsFetchedFor='member';r();});};
w.pwaMountHouseScreen=(id,seg,body)=>{body.append(d.getElementById('house-lists'));return ()=>d.getElementById('chores-container').append(d.getElementById('house-lists'));};
const undo=w.PwaCards.mount('lists',host,{list_id:'real'});
assert.equal(typeof undo,'function','cold real list must wait');assert.equal(reads,1);
finish();for(let i=0;i<8;i++)await Promise.resolve();
assert(host.querySelector('#house-lists'),'real list must mount after fetch');undo();host.replaceChildren();
assert.equal(w.PwaCards.mount('lists',host,{list_id:'unknown'}),null,'fetched unknown list must fall back');
""",
}


SUMMARY_HARNESS = r"""
const fs = require('fs'), assert = require('assert');
const { JSDOM } = require('jsdom');
const staticDir = process.argv[2];

async function run() {
  const dom = new JSDOM('<!doctype html><html data-audience="adult"><body>'
    + '<div id="myday-content"></div>'
    + '<div id="days-container"><div id="pane-0"><div id="pane-events"><div class="pwa-plan-rows" hidden></div></div></div></div>'
    + '<div id="chores-container"><div id="chores-content"></div></div>'
    + '<div id="pwa-home"><div id="host"></div></div>'
    + '</body></html>', { url: 'http://localhost/app', runScripts: 'dangerously' });
  const w = dom.window, d = w.document, host = d.getElementById('host');
  const settle = async () => { for (let i = 0; i < 10; i++) await Promise.resolve(); await new Promise(resolve=>setTimeout(resolve,0)); };

  let role = 'parent', keepingUp = false, nowIso = '2026-12-08T09:00:00';
  let agendaCalls = 0, verifyCalls = [], doneCalls = [], claimCalls = [], fetchedUrls = [];
  w.eval(`
    var apiBase = 'ingress/';
    var selectedMemberId = 'avery';
    var selectedDriverId = 'd0';
    var currentView = 'myday';
    var use24h = false;
    var currentDates = ['2026-12-08', '2026-12-09', '2026-12-10'];
    var activeDateIndex = 0;
    var pwaChoresOwner = 'avery';
    var choresData = [];
    var scheduleData = null;
    var driversData = [];
    var houseRevealListsOnly = false;
  `);
  w.currentMemberRole = () => role;
  w.pwaIsAdult = () => role !== 'child';
  w.pwaAllowed = () => true;
  w.isKeepingUpAdult = () => keepingUp;
  w.todayStr = () => '2026-12-08';
  w.setView = v => { w.currentView = v; };
  w.pwaRenderBrief = () => {};
  w.pwaBriefSelectDate = () => {};
  w.pwaRefreshPlan = () => {};
  w.pwaHouseholdCards = () => ['chores', 'lists', 'tasks', 'projects', 'rewards'].map(id => ({ id }));
  w.pwaHouseholdInputs = () => ({});
  w.mfEscape = s => String(s == null ? '' : s)
    .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", '&#39;');
  w.formatTime = v => w.pwaClockSuffix(v, { use24h: w.use24h });
  w.verifyChore = id => verifyCalls.push(id);
  w.choreDone = id => doneCalls.push(id);
  w.claimChore = id => claimCalls.push(id);
  w.choreEligibleForMe = () => true;
  w.fetchChores = async () => {};
  w.pwaNow = () => new Date(nowIso);

  w.eval(fs.readFileSync(staticDir + '/pwa_clock.js', 'utf8'));
  w.eval(fs.readFileSync(staticDir + '/pwa_myday.js', 'utf8') + '\nwindow.PWA_DAY_KIND_ORDER = PWA_DAY_KIND_ORDER; window.pwaBriefIsBuilding = () => pwaBriefBuilding;');
  w.eval(fs.readFileSync(staticDir + '/pwa_cards.js', 'utf8'));
  w.eval(fs.readFileSync(staticDir + '/pwa_plan.js', 'utf8'));
  // Real My Day row builder (wrapped to assert reuse)
  const shellSrc = fs.readFileSync(staticDir + '/pwa_shell.js', 'utf8');
  const mRow = shellSrc.match(/function pwaAgendaRow\([\s\S]*?\n\}/);
  assert(mRow, 'pwaAgendaRow not found in pwa_shell.js');
  w.eval(mRow[0]);
  const realAgendaRow = w.pwaAgendaRow;
  w.pwaAgendaRow = function (opts) { agendaCalls++; return realAgendaRow(opts); };

  w.eval(fs.readFileSync(staticDir + '/pwa_card_mounts.js', 'utf8'));

  // All 4 cards advertise hasSummary; non-summary cards do not
  for (const id of ['day', 'plan_day', 'chores', 'meal']) {
    assert.equal(w.PwaCards.hasSummary(id), true, id + ' should have summary');
  }
  for (const id of ['lists', 'tasks', 'projects', 'rewards', 'drive', 'next_thing', 'needs_you']) {
    assert.equal(w.PwaCards.hasSummary(id), false, id + ' should not have summary');
  }

  // --- 1. day summary: today 9 AM, today 8 PM (folding + empty remaining), Thursday (from top) ---
  function seedDay(dateStr, rowsHtml) {
    d.getElementById('myday-content').innerHTML =
      `<section class="pwa-brief-schedule" data-date="${dateStr}"><h3>Your day</h3><div class="pwa-brief-day">${rowsHtml}</div></section>`;
  }
  const makeRow = (kind, start, end, title, place, state) =>
    `<div class="pwa-agenda-row" data-kind="${kind}" data-start="${start}" data-end="${end}" data-title="${title}" data-place="${place}" data-meta="${place}" data-state="${state}" data-primary="void(0)">${title}</div>`;

  // 1a. Today at 9:00 AM -> all 3 rows upcoming, no "earlier" fold, uses pwaAgendaRow
  nowIso = '2026-12-08T08:30:00';
  seedDay('2026-12-08',
    makeRow('drive', '2026-12-08T08:43:00', '2026-12-08T09:00:00', 'Moonkite practice', 'Pretend Meadow', 'upcoming')
    + makeRow('event', '2026-12-08T14:00:00', '2026-12-08T15:00:00', 'Cloud orchestra', 'Music loft', 'upcoming')
    + makeRow('event', '2026-12-08T17:00:00', '2026-12-08T18:00:00', 'Comet workshop', 'Craft studio', 'upcoming'));
  agendaCalls = 0;
  let undo = w.PwaCards.summary('day', host, { date: 'today' });
  assert.equal(typeof undo, 'function');
  assert(agendaCalls >= 3, 'day summary must reuse pwaAgendaRow');
  assert.equal(host.querySelector('.ah-day-earlier'), null, 'no earlier fold at 8:30 AM');
  assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length, 3);
  assert.equal(d.querySelectorAll('#myday-content .pwa-brief-schedule').length, 1, 'must leave My Day intact');
  undo();
  assert.equal(host.childElementCount, 0);

  // 1b. Today at 4:30 PM -> 2 earlier folded into "2 earlier", 1 upcoming shown; clicking toggles earlier
  nowIso = '2026-12-08T16:30:00';
  seedDay('2026-12-08',
    makeRow('drive', '2026-12-08T08:43:00', '2026-12-08T09:00:00', 'Moonkite practice', 'Pretend Meadow', 'past')
    + makeRow('event', '2026-12-08T14:00:00', '2026-12-08T15:00:00', 'Cloud orchestra', 'Music loft', 'past')
    + makeRow('event', '2026-12-08T17:00:00', '2026-12-08T18:00:00', 'Comet workshop', 'Craft studio', 'upcoming'));
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  const earlierBtn = host.querySelector('.ah-day-earlier');
  assert(earlierBtn, 'missing N earlier button');
  assert(earlierBtn.textContent.includes('2 earlier'), 'wrong earlier label: ' + earlierBtn.textContent);
  assert.equal(earlierBtn.getAttribute('aria-expanded'), 'false');
  assert.equal(host.querySelector('.ah-day-earlier-list').hidden, true);
  assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length, 1);
  assert(host.querySelector('.ah-day-upcoming').textContent.includes('Comet workshop'));
  earlierBtn.click();
  assert.equal(earlierBtn.getAttribute('aria-expanded'), 'true');
  assert.equal(host.querySelector('.ah-day-earlier-list').hidden, false);
  assert.equal(host.querySelectorAll('.ah-day-earlier-list .pwa-agenda-row').length, 2);
  undo();

  // 1c. Today at 8:00 PM -> all 3 earlier folded + calm empty remaining line
  nowIso = '2026-12-08T20:00:00';
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  assert(host.querySelector('.ah-day-earlier').textContent.includes('3 earlier'));
  assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length, 0);
  assert(host.querySelector('.ah-summary-empty'), '8 PM with 0 remaining needs a calm status line');
  undo();

  // 1d. Thursday (non-today) -> from the top, NEVER folded into "N earlier"
  seedDay('2026-12-10',
    makeRow('event', '2026-12-10T09:00:00', '2026-12-10T10:00:00', 'Thursday swim', 'Pool', 'upcoming')
    + makeRow('event', '2026-12-10T15:00:00', '2026-12-10T16:00:00', 'Piano lesson', 'Studio', 'upcoming'));
  undo = w.PwaCards.summary('day', host, { date: '2026-12-10' });
  assert.equal(host.querySelector('.ah-day-earlier'), null, 'non-today must show from top');
  assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length, 2);
  assert(host.textContent.includes('Thursday swim'));
  undo();

  // 1e. Day cap: 6 upcoming rows + 1 earlier -> caps at 4 rows + "2 more" button opening Show all; single-line CSS
  const shellCss = fs.readFileSync(staticDir + '/pwa_shell.css', 'utf8');
  const styleEl = d.createElement('style');
  styleEl.textContent = shellCss;
  d.head.append(styleEl);
  nowIso = '2026-12-08T09:00:00';
  seedDay('2026-12-08',
    makeRow('drive', '2026-12-08T08:00:00', '2026-12-08T08:30:00', 'Early dropoff', 'School', 'past')
    + makeRow('event', '2026-12-08T09:00:00', '2026-12-08T10:00:00', 'Moonkite team practice with extra long title', 'Pretend Meadow', 'upcoming')
    + makeRow('drive', '2026-12-08T10:12:00', '2026-12-08T10:24:00', 'Drive home', 'Demo home', 'upcoming')
    + makeRow('event', '2026-12-08T12:00:00', '2026-12-08T13:00:00', 'Lunch club', 'Cafe', 'upcoming')
    + makeRow('drive', '2026-12-08T16:38:00', '2026-12-08T16:50:00', 'Drive to Make-believe craft studio', 'Make-believe craft studio', 'upcoming')
    + makeRow('event', '2026-12-08T17:00:00', '2026-12-08T18:00:00', 'Paper comet workshop', 'Make-believe craft studio', 'upcoming')
    + makeRow('drive', '2026-12-08T18:12:00', '2026-12-08T18:24:00', 'Drive home', 'Demo home', 'upcoming'));
  let showAllEvents = 0;
  const onShowAll = () => { showAllEvents++; };
  host.addEventListener('pwa-card-show-all', onShowAll);
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  assert(host.querySelector('.ah-summary-head').textContent.includes('6 things left'), 'heading should show total upcoming');
  assert(host.querySelector('.ah-day-earlier').textContent.includes('1 earlier'), 'earlier fold must stay');
  assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length, 4, 'day summary must cap at 4 upcoming rows');
  const dayMoreBtn = host.querySelector('.ah-summary-more-btn');
  assert(dayMoreBtn && dayMoreBtn.tagName === 'BUTTON' && dayMoreBtn.textContent.trim() === '2 more', 'missing 2 more button');
  dayMoreBtn.click();
  assert.equal(showAllEvents, 1, 'clicking 2 more must dispatch pwa-card-show-all');
  const firstMain = host.querySelector('.ah-summary-day .pwa-row-main');
  const firstSpan = host.querySelector('.ah-summary-day .pwa-row-main > span');
  const firstMeta = host.querySelector('.ah-summary-day .pwa-row-meta');
  for (const [label, el] of [['title button', firstMain], ['title span', firstSpan], ['meta line', firstMeta]]) {
    const cs = w.getComputedStyle(el);
    assert.equal(cs.whiteSpace, 'nowrap', label + ' must be single-line');
    assert.equal(cs.overflow, 'hidden', label + ' must clip overflow');
    assert.equal(cs.textOverflow, 'ellipsis', label + ' must use ellipsis');
  }
  undo();
  host.removeEventListener('pwa-card-show-all', onShowAll);

  // Exact 4 upcoming rows -> no "N more" button
  seedDay('2026-12-10',
    makeRow('event', '2026-12-10T09:00:00', '2026-12-10T10:00:00', 'Row 1', 'Place 1', 'upcoming')
    + makeRow('event', '2026-12-10T11:00:00', '2026-12-10T12:00:00', 'Row 2', 'Place 2', 'upcoming')
    + makeRow('event', '2026-12-10T13:00:00', '2026-12-10T14:00:00', 'Row 3', 'Place 3', 'upcoming')
    + makeRow('event', '2026-12-10T15:00:00', '2026-12-10T16:00:00', 'Row 4', 'Place 4', 'upcoming'));
  undo = w.PwaCards.summary('day', host, { date: '2026-12-10' });
  assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length, 4);
  assert.equal(host.querySelector('.ah-summary-more'), null, 'exact 4 rows should not show N more');
  undo();

  // --- 2. plan_day summary: drive rows (departure, driver, riders, place, arrival), today from now ---
  w.scheduleData = {
    drivers: [
      { id: 'd0', name: 'Avery Morgan', color_code: '#287a72' },
      { id: 'd1', name: 'Jordan Morgan', color_code: '#cf7c44' },
    ],
    passengers: [
      { id: 'p2', name: 'Pip Morgan', calendar_ids: ['cal-pip'] },
      { id: 'p3', name: 'Milo Morgan', calendar_ids: ['cal-milo'] },
    ],
    events: [
      { id: 'e1', title: 'Moonkite practice', start: '2026-12-08T09:00:00', end: '2026-12-08T10:00:00',
        location: 'Pretend Meadow, 123 Lane', calendar_ids: ['cal-pip'], passengers: ['p2'] },
      { id: 'e2', title: 'Cloud orchestra', start: '2026-12-08T14:00:00', end: '2026-12-08T15:00:00',
        location: 'Imaginary music loft', calendar_ids: ['cal-milo'], passengers: ['p3'] },
      { id: 'e3', title: 'Comet workshop', start: '2026-12-08T17:00:00', end: '2026-12-08T18:00:00',
        location: 'Craft studio', calendar_ids: ['cal-pip', 'cal-milo'], passengers: ['p2', 'p3'] },
      { id: 'e4', title: 'Thursday swim', start: '2026-12-10T09:00:00', end: '2026-12-10T10:00:00',
        location: 'River pool', calendar_ids: ['cal-pip'], passengers: ['p2'] },
    ],
    assignments: { e1: 'd0', e2: 'd1', e3: 'd0', e4: 'd1' },
    initial_edges: {
      d0: {
        e1: { travel_mins: 12, buffer_before_mins: 5, legs: [{ from: 'home', to: 'event', depart: '2026-12-08T08:43:00', mins: 12 }] },
        e3: { travel_mins: 15, buffer_before_mins: 5, legs: [{from:'home',to:'event',depart:'2026-12-08T16:40:00',mins:15}] },
      },
      d1: {
        e2: { travel_mins: 10, buffer_before_mins: 5, legs: [{ from: 'home', to: 'event', depart: '2026-12-08T13:45:00', mins: 10 }] },
        e4: { travel_mins: 12, buffer_before_mins: 5, legs: [{from:'home',to:'event',depart:'2026-12-10T08:43:00',mins:12}] },
      },
    },
    route_edges: {}, final_edges: {}, scheduled_errands: [],
  };
  // 2a. Today at 11:00 AM -> skips 9:00 AM drive, shows 2:00 PM & 5:00 PM drives with all 5 fields
  nowIso = '2026-12-08T11:00:00';
  undo = w.PwaCards.summary('plan_day', host, { date: 'today' });
  assert.equal(typeof undo, 'function');
  const driveRows = host.querySelectorAll('.ah-drive-list .ah-drive-row');
  assert.equal(driveRows.length, 2, 'today at 11 AM should show only remaining drives');
  const r0 = driveRows[0].textContent;
  assert(r0.includes('1:45 PM'), 'missing time: ' + r0);
  assert(r0.includes('Jordan'), 'missing driver: ' + r0);
  assert(r0.includes('Milo'), 'missing riders: ' + r0);
  assert(r0.includes('Imaginary music loft'), 'missing place: ' + r0);
  const departure = driveRows[0].querySelector('.ah-drive-time > span').textContent;
  const arrival = driveRows[0].querySelector('.ah-drive-arrive').textContent;
  assert.equal(departure, '1:45 PM');
  assert.equal(arrival, 'Arrive 1:55 PM');
  assert.notEqual(departure, arrival.replace('Arrive ', ''));
  const r1 = driveRows[1].textContent;
  assert(r1.includes('Avery') && r1.includes('Pip') && r1.includes('Milo') && r1.includes('Craft studio') && r1.includes('Arrive 4:55 PM'), 'row 2 incomplete: ' + r1);
  undo();

  // Past drives stay available behind the same fold as the day card.
  nowIso = '2026-12-08T15:00:00';
  undo = w.PwaCards.summary('plan_day', host, { date: 'today' });
  assert(host.querySelector('.ah-summary-head').textContent.includes('Drives today · 1 left'));
  const earlierDriveToggle = host.querySelector('.ah-day-earlier');
  assert(earlierDriveToggle.textContent.includes('2 earlier'));
  assert.equal(earlierDriveToggle.getAttribute('aria-expanded'), 'false');
  assert.equal(host.querySelector('.ah-day-earlier-list').hidden, true);
  assert.equal(host.querySelectorAll('.ah-drive-list .ah-drive-row').length, 1);
  assert.equal(host.querySelectorAll('.ah-day-earlier-list .ah-drive-row').length, 2);
  const chevron = earlierDriveToggle.querySelector('.ah-day-earlier-chev');
  assert.equal(chevron.getAttribute('aria-hidden'), 'true');
  earlierDriveToggle.click();
  assert.equal(earlierDriveToggle.getAttribute('aria-expanded'), 'true');
  assert.equal(host.querySelector('.ah-day-earlier-list').hidden, false);
  assert(host.querySelector('.ah-day-earlier-list').textContent.includes('Pretend Meadow'));
  earlierDriveToggle.click();
  assert.equal(host.querySelector('.ah-day-earlier-list').hidden, true);
  undo();
  nowIso = '2026-12-08T20:00:00';
  undo = w.PwaCards.summary('plan_day', host, { date: 'today' });
  assert(host.querySelector('.ah-day-earlier').textContent.includes('3 earlier'));
  assert.equal(host.querySelector('.ah-day-earlier-list').hidden, true);
  assert(host.textContent.includes('No more drives today.'));
  assert.equal(host.querySelector('.ah-summary-head').textContent, 'Drives today');
  host.querySelector('.ah-day-earlier').click();
  assert.equal(host.querySelector('.ah-day-earlier-list').hidden, false);
  assert.equal(host.querySelectorAll('.ah-day-earlier-list .ah-drive-row').length, 3);
  undo();

  // 2b. Thursday -> from top
  undo = w.PwaCards.summary('plan_day', host, { date: '2026-12-10' });
  assert.equal(host.querySelectorAll('.ah-drive-row').length, 1);
  assert(host.textContent.includes('Jordan') && host.textContent.includes('River pool'));
  undo();

  // 2c. Keeping-up adult gets no driver rows
  keepingUp = true;
  undo = w.PwaCards.summary('plan_day', host, { date: '2026-12-10' });
  assert.equal(host.querySelectorAll('.ah-drive-row').length, 0);
  undo();
  keepingUp = false;

  // --- 3. chores summary: Verify first, then mine, then open; no tabs; 5 rows + "N more" ---
  w.choresData = [
    { id: 'c-open-1', title: 'Open 1', state: 'open', points: 5 },
    { id: 'c-open-2', title: 'Open 2', state: 'open', points: 5 },
    { id: 'c-open-3', title: 'Open 3', state: 'open', points: 5 },
    { id: 'c-mine-1', title: 'Mine 1', state: 'claimed', claimed_by: 'avery', points: 10 },
    { id: 'c-mine-2', title: 'Mine 2', state: 'claimed', claimed_by: 'avery', points: 10 },
    { id: 'c-chk-1', title: 'Verify 1', state: 'done', claimed_by: 'pip', claimed_by_name: 'Pip', points: 15 },
    { id: 'c-chk-2', title: 'Verify 2', state: 'done', claimed_by: 'milo', claimed_by_name: 'Milo', points: 10 },
  ];
  w.choresToCheck = () => w.choresData.filter(c => c.state === 'done');
  w.choresMine = () => w.choresData.filter(c => c.state === 'claimed' && c.claimed_by === w.selectedMemberId);
  w.choresAvailable = () => w.choresData.filter(c => c.state === 'open');
  undo = w.PwaCards.summary('chores', host, {});
  assert.equal(typeof undo, 'function');
  assert.equal(host.querySelectorAll('.pwa-seg').length, 0, 'chores summary must have no tabs');
  const choreRows = [...host.querySelectorAll('.ah-chore-row')];
  assert.equal(choreRows.length, 5, 'chores summary must cap at 5 rows');
  const titles = choreRows.map(r => r.querySelector('.ah-chore-title').textContent.trim());
  assert.deepEqual(titles, ['Verify 1', 'Verify 2', 'Mine 1', 'Mine 2', 'Open 1']);
  const verifyBtn = choreRows[0].querySelector('.ah-chore-verify');
  assert(verifyBtn && verifyBtn.textContent.includes('Verify'), 'missing Verify button on check row');
  verifyBtn.click();
  assert.deepEqual(verifyCalls, ['c-chk-1']);
  choreRows[2].querySelector('.ah-chore-action').click();
  assert.deepEqual(doneCalls, ['c-mine-1']);
  choreRows[4].querySelector('.ah-chore-action').click();
  assert.deepEqual(claimCalls, ['c-open-1']);
  const moreEl = host.querySelector('.ah-summary-more');
  assert(moreEl && moreEl.textContent.includes('2 more'), 'missing 2 more line: ' + (moreEl && moreEl.textContent));
  undo();

  // Non-parent sees no Verify rows
  role = 'adult';
  undo = w.PwaCards.summary('chores', host, {});
  const adultTitles = [...host.querySelectorAll('.ah-chore-row .ah-chore-title')].map(el => el.textContent.trim());
  assert.deepEqual(adultTitles, ['Mine 1', 'Mine 2', 'Open 1', 'Open 2', 'Open 3']);
  assert.equal(host.querySelector('.ah-summary-more'), null, 'exact 5 rows should not show N more');
  undo();
  role = 'parent';

  // --- 4. meal summary & mount: planned w/ photo, planned w/o photo, broken photo, unplanned, full mount ---
  let mealPayload = null;
  w.fetch = async url => {
    fetchedUrls.push(String(url));
    return { ok: true, status: 200, json: async () => mealPayload };
  };

  // 4a. Planned with photo + sides + recipe + hands-on time
  mealPayload = {
    date: '2026-12-08',
    planned: true,
    hands_on_mins: 25,
    dishes: [
      { id: 'd1', role: 'entree', name: 'Lemon Herb Chicken', image_url: 'static/demo/chicken.jpg',
        hands_on_mins: 20, sides: ['Garlic bread'], recipe_url: 'https://example.com/chicken' },
      { id: 'd2', role: 'side', name: 'Roasted Broccoli', image_url: null, hands_on_mins: 10, sides: [], recipe_url: null },
    ],
  };
  undo = w.PwaCards.summary('meal', host, { date: 'today' });
  await settle();
  assert(fetchedUrls[fetchedUrls.length - 1] === 'ingress/api/argyle/meal?date=2026-12-08',
    'meal URL wrong: ' + fetchedUrls[fetchedUrls.length - 1]);
  const img = host.querySelector('.ah-meal-photo');
  assert(img && img.getAttribute('src') === 'ingress/static/demo/chicken.jpg', 'leading photo wrong');
  assert.equal(host.querySelector('.ah-meal-title').textContent.trim(), 'Lemon Herb Chicken');
  assert(host.querySelector('.ah-meal-time').textContent.includes('25 min'), 'missing hands-on time');
  const sidesText = host.querySelector('.ah-meal-sides').textContent.trim();
  assert(sidesText.includes('Roasted Broccoli') && sidesText.includes('Garlic bread'), 'sides wrong: ' + sidesText);
  const recipeLink = host.querySelector('.ah-meal-recipe');
  assert(recipeLink && recipeLink.getAttribute('href') === 'https://example.com/chicken', 'recipe link wrong');
  assert.equal(host.querySelector('[data-no-show-all="1"]'), null, 'planned dinner must allow Show all');
  // Broken photo swaps to placeholder without leaving broken img
  img.dispatchEvent(new w.Event('error'));
  assert.equal(host.querySelector('.ah-meal-photo'), null, 'broken img not removed on error');
  assert(host.querySelector('.ah-meal-placeholder'), 'placeholder missing after img error');
  undo();

  // 4b. Planned without photo -> calm placeholder, NO img element
  mealPayload = {
    date: '2026-12-09',
    planned: true,
    hands_on_mins: 30,
    dishes: [
      { id: 'd3', role: 'entree', name: '<img src=x onerror=bad()> Pasta', image_url: null,
        hands_on_mins: 30, sides: [], recipe_url: 'javascript:alert(1)' },
    ],
  };
  undo = w.PwaCards.summary('meal', host, { date: 'tomorrow' });
  await settle();
  assert.equal(host.querySelectorAll('img').length, 0, 'no-photo dish must render zero img elements');
  assert(host.querySelector('.ah-meal-placeholder'), 'no-photo dish must render calm placeholder');
  assert.equal(host.querySelector('.ah-meal-title').textContent.trim(), '<img src=x onerror=bad()> Pasta');
  assert.equal(host.querySelector('.ah-meal-recipe'), null, 'javascript: recipe URL must be rejected');
  undo();

  // 4c. Nothing planned -> calm line + Plan dinner button pointing to existing meals flow, hides Show all
  mealPayload = { date: '2026-12-10', planned: false, dishes: [], hands_on_mins: null };
  undo = w.PwaCards.summary('meal', host, { date: '2026-12-10' });
  await settle();
  const planBtn = host.querySelector('.ah-meal-plan-btn');
  assert(planBtn && planBtn.textContent.includes('Plan dinner'), 'missing Plan dinner button');
  assert.equal(planBtn.getAttribute('href'), 'ingress/meals?tab=meals');
  assert(host.querySelector('[data-no-show-all="1"]'), 'unplanned dinner must mark data-no-show-all=1');
  undo();

  // 4d. Full mount shows EVERY dish (entree + sides)
  mealPayload = {
    date: '2026-12-08',
    planned: true,
    hands_on_mins: 35,
    dishes: [
      { id: 'd1', role: 'entree', name: 'Lemon Herb Chicken', image_url: 'https://example.com/c.jpg',
        hands_on_mins: 20, sides: [], recipe_url: 'https://example.com/chicken' },
      { id: 'd2', role: 'side', name: 'Roasted Broccoli', image_url: null, hands_on_mins: 10, sides: [], recipe_url: null },
      { id: 'd3', role: 'side', name: 'Garlic Bread', image_url: null, hands_on_mins: 5, sides: [], recipe_url: null },
    ],
  };
  undo = w.PwaCards.mount('meal', host, { date: 'today' });
  await settle();
  const fullDishes = [...host.querySelectorAll('.ah-meal-dish-item')];
  assert.equal(fullDishes.length, 3, 'full meal mount must show every dish');
  assert(host.textContent.includes('Lemon Herb Chicken')
    && host.textContent.includes('Roasted Broccoli')
    && host.textContent.includes('Garlic Bread'));
  undo();

  dom.window.close();
  console.log('compact summaries passed');
}
run().catch(err => { console.error(err); process.exitCode = 1; });
"""





CARD_DAY_READER_SETUP = r"""
w.pwaAllowed = view => view !== 'myday'; w.currentView='messages';
w.selectedDriverId=null; w.isKeepingUpAdult=()=>false;
w._mydayLocalDate=offset=>'2026-12-'+String(8+offset).padStart(2,'0');
w.eval('var datedTimelineDays = new Map(), mydaySlideDir = 0;');
const container=d.createElement('div'); container.id='myday-container'; d.body.append(container);
container.append(d.getElementById('myday-content'));
w.updateMyDayLabel=()=>{};w.buildTimeline=()=>{};w.timelineInitialized=false;
w.buildDatedPracticeParts=async()=>({list:[],commitmentsById:{}});
w.pwaBriefWeather=async()=>null;
for (const name of ['fetchRequests','fetchChores','fetchProposals','fetchMind','fetchHouseThreads']) w[name]=async()=>{};
w.householdTasksAllowed=()=>false; w.scheduleData={};
w.fetch=async url=>{fetchedUrls.push(url); return {ok:true,json:async()=>({title:'Requested date appointment'})};};
// Keep the real dated reader, brief painter and summary; stub unrelated chrome.
w.pwaBriefHeader=()=>'';w.myDayProgramItems=()=>({timed:[],rest:''});
for (const name of ['renderRoutineSection','renderDueSoonSection','renderStatusBanner','pwaBriefSentence']) w[name]=()=>'';
w.pwaNeedsYouInputs=w.pwaBriefFacts=()=>({});w.pwaNeedsYou=()=>[];
w.pwaRefreshBriefSheet=()=>{};w.kidCan=()=>false;w.myRequests={mine:[]};
w.myDayTimelineHtml=data=>`<div data-kind="event" data-title="${data.title}" data-start="2026-12-10T15:00:00" data-end="2026-12-10T16:00:00"></div>`;
w.currentDates=['2026-12-08','2026-12-09','2026-12-10'];
"""

SUMMARY_REVIEW_CASES = {
    'schedule_readiness_cached_network_failure_and_member_reset': r"""
w.eval(__SCHEDULE_READER__);
const sync=d.createElement('button');sync.id='btn-sync';d.body.append(sync);
const label=d.createElement('span');label.id='current-day-label';d.body.append(label);
w.eval('var pagedSchedule=null;');
w.scheduleCacheKey=()=> 'demo-schedule-'+w.selectedMemberId;
w.buildTimeline=()=>{w.currentDates=['2026-12-08'];};
w.console.error=()=>{};w._schedRetried=true;
w.setTimeout=()=>123;w.clearTimeout=()=>{};
let respond, reads=0;
w.fetch=()=>{reads++;return new Promise(resolve=>respond=resolve);};
const response=data=>({ok:true,json:async()=>data});
const reset=()=>{w.scheduleData=null;w.pwaResetScheduleReady();};
reset();
let ready=w.pwaScheduleReady(), settled=false;ready.then(()=>settled=true);
let pending=w.fetchSchedule();await settle();assert(!settled);
respond(response({events:[]}));await pending;assert.equal(await ready,true);
assert.equal(await w.pwaScheduleReady(),true);assert.equal(reads,1);
// A member switch creates a new signal and discards the old in-flight read.
w.localStorage.clear();reset();ready=w.pwaScheduleReady();pending=w.fetchSchedule();const oldResponse=respond;
w.selectedMemberId='sample-two';reset();assert.equal(await ready,false);
const nextReady=w.pwaScheduleReady();let nextSettled=false;nextReady.then(()=>nextSettled=true);
oldResponse(response({events:[{id:'old-member'}]}));await pending;
assert.equal(w.scheduleData,null);assert(!nextSettled);
pending=w.fetchSchedule();respond(response({events:[{id:'new-member'}]}));await pending;
assert.equal(await nextReady,true);assert.equal(w.scheduleData.events[0].id,'new-member');
// Cached data is ready before the outstanding network read returns.
reset();w.localStorage.setItem(w.scheduleCacheKey(),JSON.stringify({events:[{id:'cached'}]}));
ready=w.pwaScheduleReady();pending=w.fetchSchedule();assert.equal(await ready,true);
assert.equal(w.scheduleData.events[0].id,'cached');respond({ok:false});await pending;
assert.equal(await w.pwaScheduleReady(),true);
// With no cache, a failed first read settles false; a retry gets a fresh wait.
w.localStorage.clear();reset();ready=w.pwaScheduleReady();pending=w.fetchSchedule();
respond({ok:false});await pending;assert.equal(await ready,false);
pending=w.fetchSchedule();ready=w.pwaScheduleReady();respond(response({events:[]}));await pending;
assert.equal(await ready,true);
// Concurrent failure must leave the cards waiting for the surviving read.
w.localStorage.clear();reset();w.currentDates=[];
let arrivals=[];w.fetch=()=>new Promise(resolve=>arrivals.push(resolve));
ready=w.pwaScheduleReady();settled=false;ready.then(()=>settled=true);
let empty=0;host.addEventListener('pwa-card-empty',()=>empty++);
const undo=w.PwaCards.summary('day',host,{date:'today',scope:'family'});
const first=w.fetchSchedule(), second=w.fetchSchedule();
arrivals[0]({ok:false});await first;await settle();
assert(!settled,'a failed concurrent read must not settle readiness early');
assert(host.querySelector('[role="status"]'));assert.equal(empty,0);
// A manual retry while the good read is in flight must not discard that read.
const retry=w.fetchSchedule();
arrivals[1](response({events:[{id:'demo',title:'Demo appointment',start:'2026-12-08T15:00:00',end:'2026-12-08T16:00:00'}]}));
await second;await settle();assert.equal(await ready,true);
assert(host.textContent.includes('Demo appointment'));assert.equal(empty,0);undo();
arrivals[2]({ok:false});await retry;
// Even replacing the same owner's signal cannot invalidate a good response.
w.localStorage.clear();reset();arrivals=[];
const good=w.fetchSchedule();w.pwaResetScheduleReady();
const retryWithNewSignal=w.fetchSchedule();ready=w.pwaScheduleReady();
settled=false;ready.then(()=>settled=true);
arrivals[0](response({events:[{id:'demo-good'}]}));await good;await settle();
assert(settled,'success must resolve the current readiness signal');
assert.equal(await ready,true);assert.equal(w.scheduleData.events[0].id,'demo-good');
arrivals[1]({ok:false});await retryWithNewSignal;
// Cached and network data remain ready even if the timeline renderer throws.
for (const cached of [true,false]) {
 w.localStorage.clear();reset();arrivals=[];
 w.buildTimeline=()=>{throw Error('Demo render failure');};
 if(cached)w.localStorage.setItem(w.scheduleCacheKey(),JSON.stringify({events:[]}));
 ready=w.pwaScheduleReady();settled=false;ready.then(()=>settled=true);
 pending=w.fetchSchedule();
 if(!cached)arrivals[0](response({events:[]}));
 await settle();assert(settled,'assigned schedule must settle readiness after a render failure');
 assert.equal(await ready,true);
 if(cached)arrivals[0]({ok:false});
 await pending;
}
""",
    'first_schedule_waits_and_cancels': r"""
for (const card of ['day','plan_day']) for (const mode of ['summary','mount']) {
 for (const ending of ['loaded','paged','failed','timeout','owner','view','closed','detached']) {
  w.selectedMemberId='demo-one';w.currentView='messages';w.currentDates=[];w.scheduleData=null;
  w.selectedDriverId=null;w.isKeepingUpAdult=()=>false;
   const planPane=d.querySelector('#pane-0 #pane-events');
   planPane.innerHTML='<h3>Demo Plan pane</h3><button>Demo Plan action</button>';
  let deliver, expire, empty=0, pages=0;
  const onEmpty=()=>empty++;host.addEventListener('pwa-card-empty',onEmpty);
  const nativeSet=w.setTimeout, nativeClear=w.clearTimeout;
  w.setTimeout=(fn,ms)=>{assert.equal(ms,20000);expire=fn;return 123;};
  w.clearTimeout=()=>{};
  w.pwaScheduleReady=()=>new Promise(resolve=>deliver=resolve);
  w.pwaBriefEnsureDate=async(date,opts)=>{
   assert(opts.isCurrent());pages++;w.currentDates=[date];return true;
  };
  const undo=w.PwaCards[mode](card,host,{date:'today',...(card==='day'?{scope:'family'}:{})});
  assert.equal(typeof undo,'function');
  assert(host.querySelector('[role="status"]').textContent.includes(card==='day'?'Loading family day':'Loading drives'));
  assert.equal(empty,0);assert.equal(pages,0);
  if(ending==='owner')w.selectedMemberId='sample-two';
  if(ending==='view')w.currentView='family';
  if(ending==='closed')undo();
  if(ending==='detached')host.remove();
  if(ending==='timeout')expire();
  else if(ending==='failed')deliver(false);
  else {
   w.scheduleData={drivers:[{id:'demo-driver',name:'Quill Adult'}],
    events:[{id:'demo-event',title:'Demo appointment',start:'2026-12-08T15:00:00',end:'2026-12-08T16:00:00'}],
    initial_edges:{'demo-driver':{'demo-event':{legs:[{depart:'2026-12-08T14:45:00',mins:15,from:'home',to:'event'}]}}}};
   w.currentDates=ending==='paged'?[]:['2026-12-08'];deliver(true);
  }
  await settle();
  if(['loaded','paged'].includes(ending)) {
    if(card==='plan_day' && mode==='mount' && ending==='loaded') {
     assert.strictEqual(host.querySelector('#pane-events'),planPane,'loaded mount must borrow the warm Plan pane');
     assert.equal(host.querySelector('button').textContent,'Demo Plan action');
    } else {
     assert(host.querySelector('h3'),host.textContent);
     if(card==='day')assert(host.textContent.includes('Demo appointment'));
     else {assert(host.textContent.includes('Drives today'));assert.equal(host.querySelectorAll('.ah-drive-row').length,1);}
    }
   assert.equal(pages,ending==='paged'?1:0);assert.equal(empty,0);
  } else if(['timeout','failed'].includes(ending)) {
   assert.equal(empty,1);assert.equal(pages,0);
   // A late first load after timeout cannot resurrect the card.
   if(ending==='timeout'){w.scheduleData={events:[]};deliver(true);await settle();assert.equal(host.querySelector('h3'),null);}
  } else {assert.equal(host.querySelector('h3'),null);assert.equal(pages,0);assert.equal(empty,0);}
   assert.equal(host.querySelector('[role="status"]'),null,'finished waits remove their loading status even when stale');
   undo();host.replaceChildren();d.getElementById('pwa-home').append(host);
  host.removeEventListener('pwa-card-empty',onEmpty);w.setTimeout=nativeSet;w.clearTimeout=nativeClear;
 }
}
""",
    'family_day_loaded_and_permissions': r"""
w.scheduleData={passengers:[{id:'p1',name:'Demo One',calendar_ids:['cal1']},
  {id:'p2',name:'Sample Two',calendar_ids:['cal2']}],drivers:[{id:'d1',name:'Quill Adult',calendar_ids:['adult-cal']}],events:[
  {id:'early',title:'Earlier class',start:'2026-12-08T07:00:00',end:'2026-12-08T08:00:00',passengers:['p1']},
  {id:'one',title:'Swimming <class>',start:'2026-12-08T15:00:00',end:'2026-12-08T16:00:00',passengers:['p1']},
  {id:'two',title:'Music lesson',start:'2026-12-08T17:00:00',end:'2026-12-08T18:00:00',calendar_ids:['cal2','adult-cal']},
  ...['cancelled','canceled','suppressed','trip_suppressed','ignored'].map((flag,i)=>({id:flag,title:'Hidden '+flag,
    start:'2026-12-08T15:00:00',end:'2026-12-08T16:00:00',[flag]:true})),
  {id:'status',title:'Hidden status',start:'2026-12-08T15:00:00',status:'cancelled'},
  {id:'tomorrow',title:'Tomorrow only',start:'2026-12-09T15:00:00',end:'2026-12-09T16:00:00'}]};
for (const mode of ['summary','mount']) {
  const undo=w.PwaCards[mode]('day',host,{date:'today',scope:'family'});
  assert.equal(typeof undo,'function');await settle();
  assert(host.querySelector('h3').textContent.includes('Today · 2 things left'),host.textContent);
  assert(host.textContent.includes('Demo'));assert(host.textContent.includes('Sample'));assert(host.textContent.includes('Quill'));
  assert(host.textContent.includes('Swimming <class>'));assert.equal(host.querySelector('class'),null);
  assert(!host.textContent.includes('Hidden'));assert(!host.textContent.includes('Tomorrow only'));
  const earlier=host.querySelector('.ah-day-earlier-list');assert(earlier.hidden);
  host.querySelector('.ah-day-earlier').click();assert(!earlier.hidden);assert(host.textContent.includes('1 earlier'));
  undo();
}
d.getElementById('myday-content').replaceChildren();
w.scheduleData.events.push(...Array.from({length:3},(_,i)=>({id:'extra'+i,title:'Extra '+i,
  start:'2026-12-08T19:00:00',end:'2026-12-08T20:00:00'})));
let full=w.PwaCards.summary('day',host,{date:'today',scope:'family'});await settle();
assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length,4);assert(host.textContent.includes('1 more'));full();
full=w.PwaCards.mount('day',host,{date:'today',scope:'family'});await settle();
assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length,5);full();
d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-08"><div class="pwa-brief-day"><div data-kind="event" data-title="Own appointment" data-start="2026-12-08T15:00:00" data-end="2026-12-08T16:00:00"></div></div></section>';
for (const scope of [undefined,'family']) {
  w.pwaAllowed=view=>view!=='family';
  const undo=w.PwaCards.summary('day',host,{date:'today',scope});await settle();
  assert(host.textContent.includes('Own appointment'));assert(!host.textContent.includes('Music lesson'));undo();
}
""",
    'family_day_cold_card_path_and_guards': r"""
w.currentView='messages';w.selectedDriverId=null;w.currentDates=[];w.scheduleData={events:[]};
let resolve, calls=0, empty=0;
host.addEventListener('pwa-card-empty',()=>empty++);
w.pwaBriefSelectDate=()=>{throw Error('family card must not select My Day');};
w.pwaBriefEnsureDate=(date,opts)=>{
  calls++;assert.equal(date,'2026-12-10');assert.equal(opts.forCard,true);assert.equal(opts.cardHost,host);
  return new Promise(r=>resolve=()=>{if(opts.isCurrent()) {
    w.currentDates=[date];w.scheduleData={passengers:[{id:'p',name:'Demo Person'}],events:[
      {id:'new',title:'Loaded family event',start:date+'T15:00:00',end:date+'T16:00:00',passengers:['p']}]};
  }r(true);});
};
for (const cancel of ['none','owner','view','closed','detached']) {
  w.currentDates=[];w.currentView='messages';w.selectedMemberId='avery';
  const undo=w.PwaCards.summary('day',host,{date:'2026-12-10',scope:'family'});
  assert(host.querySelector('[role="status"]').textContent.includes('Loading'));
  if(cancel==='owner')w.selectedMemberId='other';
  if(cancel==='view')w.currentView='family';
  if(cancel==='closed')undo();
  if(cancel==='detached')host.remove();
  resolve();await settle();
  if(cancel==='none'){assert(host.textContent.includes('Loaded family event'));assert(host.textContent.includes('Demo'));}
  else assert.deepEqual([...w.currentDates],[]);
  undo();d.getElementById('pwa-home').append(host);
}
assert.equal(calls,5);assert.equal(empty,0);
""",
    'plan_empty_dates_reads_through_card_path': r"""
w.selectedDriverId=null;w.isKeepingUpAdult=()=>false;w.currentView='messages';
w.mydayOffset=0;w.activeDateIndex=0;w.pagedSchedule=null;
d.getElementById('days-container').scrollTo=()=>{};
for (const id of ['btn-prev-day','btn-next-day','current-day-label']) {const el=d.createElement('button');el.id=id;d.body.append(el);}
w.updateHeaderDate=()=>{};w.mergeScheduleInto=(target,source)=>Object.assign(target,source);
let reads=[], cardReads=0, empty=0;
host.addEventListener('pwa-card-empty',()=>empty++);
const ensure=w.pwaBriefEnsureDate;
w.pwaBriefEnsureDate=(date,opts)=>{
  assert.equal(opts.forCard,true);assert.equal(opts.cardHost,host);cardReads++;
  return ensure(date,opts);
};
w.pwaBriefSelectDate=()=>{throw Error('card must not select Plan or My Day date');};
w.buildTimeline=()=>{
  assert.equal(w.currentView,'family');
  w.currentDates=Array.from({length:w.globalDaysToShow},(_,i)=>{
    const date=new Date(w.globalStartDate);date.setDate(date.getDate()+i);
    return w.pwaLocalDay(date);
  });
};
w.fetch=async url=>{
  reads.push(String(url));await Promise.resolve();
  const query=new URL(url,'http://localhost/').searchParams;
  let events=[],assignments={},edges={};
  for (let day=new Date(query.get('start_date')+'T12:00:00');w.pwaLocalDay(day)<=query.get('end_date');day.setDate(day.getDate()+1)) {
    const date=w.pwaLocalDay(day),id='drive-'+date;
    events.push({id,title:'Class',start:date+'T15:00:00',end:date+'T16:00:00',location:'Invented studio'});
    assignments[id]='driver';edges[id]={legs:[{depart:date+'T14:45:00',mins:15,from:'home',to:'event'}]};
  }
  return {ok:true,json:async()=>({events,assignments,initial_edges:{driver:edges}})};
};
w.eval(__REAL_SET_VIEW__);
w.pwaChildStage=()=>null;w.pwaHouseActive=null;
w.updateTabBar=()=>{};w.applyViewVisibility=()=>{};w.pwaRenderPlan=()=>{};
w.fetchProposals=()=>{};w.fetchMind=()=>{};w.fetchHouseThreads=()=>{};
w.reanchorIfDayChanged=()=>false;
const shellSource=fs.readFileSync(staticDir+'/pwa_shell.js','utf8');
w.eval(shellSource.match(/function pwaSelectDay\([\s\S]*?\n\}/)[0]);
for (const card of ['plan_day','day']) for (const kind of ['summary','mount']) {
  for (const date of ['2026-12-07','2026-12-08','2026-12-09','2026-12-10','2026-12-11','2026-12-22']) {
    w.currentView='messages';
    w.currentDates=[];delete w.globalStartDate;delete w.globalDaysToShow;
    w.scheduleData={drivers:[{id:'driver',name:'Demo Driver'}],events:[],assignments:{},initial_edges:{}};
    const before=reads.length, cardsBefore=cardReads;
    const undo=w.PwaCards[kind](card,host,{date,...(card==='day'?{scope:'family'}:{})});
    assert.equal(typeof undo,'function',kind+' with no dates must read');
    assert(host.querySelector('[role="status"]'),'loading is visible during the read');
    await settle();await settle();
    assert.equal(reads.length,before+1,'cold card seeds the whole Plan window in one read');
    const start=date<'2026-12-08'?date:'2026-12-08';
    const days=Math.max(7,Math.round((new Date(date)-new Date(start))/86400000)+1);
    const end=new Date(start+'T12:00:00');end.setDate(end.getDate()+days-1);
    assert(reads[before].includes('start_date='+start));
    assert(reads[before].includes('end_date='+w.pwaLocalDay(end)));
    assert.equal(w.globalDaysToShow,days);assert.equal(cardReads,cardsBefore+1);
    assert(host.querySelector(card==='day'?'.pwa-agenda-row':'.ah-drive-row'),host.textContent);assert.equal(empty,0);
    assert.equal(w.mydayOffset,0);assert.equal(w.activeDateIndex,0);assert.equal(w.currentView,'messages');
    undo();
    if(date==='2026-12-11') {
      w.setView('family',null,{keepHome:true});
      assert.equal(w.currentDates[0],w.todayStr(),'Plan starts at today after a cold +3 card');
      assert(w.currentDates.includes(date),'Plan already contains the card date');
      w.pwaSelectDay(w.currentDates.indexOf(date));assert.equal(w.activeDateIndex,3);
      w.pwaPlanToday();assert.equal(w.activeDateIndex,0,'Today control returns to index zero');
    }
  }
}
w.currentView='messages';
// A successful empty read is a normal summary; a failed read falls back.
w.currentDates=['2026-12-08'];w.globalStartDate=new Date('2026-12-08T00:00:00');w.globalDaysToShow=1;
const anchor=w.globalStartDate;
let missingUndo=w.PwaCards.mount('plan_day',host,{date:'2026-12-10'});await settle();await settle();
assert(host.querySelector('.ah-drive-row'));assert.equal(w.currentDates[w.activeDateIndex],'2026-12-08');
assert.equal(w.globalStartDate,anchor);assert.equal(w.mydayOffset,0);missingUndo();
w.currentDates=[];w.fetch=async()=>({ok:true,json:async()=>({})});
w.scheduleData={events:[]};
let undo=w.PwaCards.summary('plan_day',host,{date:'today'});await settle();
assert(host.textContent.includes('No drives scheduled.'));undo();
w.currentDates=[];w.fetch=async()=>({ok:false});
undo=w.PwaCards.summary('plan_day',host,{date:'today'});await settle();
assert.equal(empty,1);undo();
// The cap applies before any cold schedule read.
w.currentDates=[];const before=reads.length;
undo=w.PwaCards.mount('plan_day',host,{date:'2026-12-23'});await settle();
assert.equal(empty,2);assert.equal(reads.length,before);undo();
// An in-flight cold read cannot populate the schedule after its card ceases to be current.
for (const cancel of ['owner','view','closed','detached']) {
  w.currentDates=[];w.scheduleData={events:[]};w.currentView='messages';w.selectedMemberId='avery';
  delete w.globalStartDate;delete w.globalDaysToShow;
  let finish;w.fetch=()=>new Promise(resolve=>{finish=()=>resolve({ok:true,json:async()=>({events:[]})});});
  undo=w.PwaCards.summary('plan_day',host,{date:'today'});await settle();
  assert.equal(typeof finish,'function');
  if (cancel==='owner') w.selectedMemberId='other';
  if (cancel==='view') w.currentView='family';
  if (cancel==='closed') undo();
  if (cancel==='detached') host.remove();
  finish();await settle();
  assert.deepEqual([...w.currentDates],[]);assert.equal(w.globalStartDate,undefined);
  assert.equal(w.globalDaysToShow,undefined);assert.equal(w.pwaBriefIsBuilding(),false);
  assert.equal(empty,2,'cancelled cards must not request fallback');undo();
  d.getElementById('pwa-home').append(host);
}
""",
    'hidden_myday_parent_card_surfaces': r"""
const tab = d.createElement('button'); tab.id='tab-myday'; tab.style.display='none'; d.body.append(tab);
w.pwaAllowed = view => view !== 'myday';
w.currentView='messages'; w.setView=()=>{};
w.pwaBriefSelectDate=async()=>{};
d.getElementById('myday-content').innerHTML='<section class="pwa-brief-schedule" data-date="2026-12-08"><div class="pwa-brief-day"><div data-kind="event" data-title="Today appointment" data-start="2026-12-08T15:00:00" data-end="2026-12-08T16:00:00"></div></div></section><article class="pwa-hero">Next appointment</article><section class="pwa-brief-needs">Needs attention</section>';
for (const adultRole of ['parent','adult']) {
  role=adultRole;
  let undo=w.PwaCards.summary('day',host,{date:'today'});
  assert.equal(typeof undo,'function','hidden tab must not refuse adult day summary');
  await settle(); assert(host.textContent.includes('Today appointment')); undo();
  for (const [id,selector] of [['day','.pwa-brief-schedule'],['next_thing','.pwa-hero'],['needs_you','.pwa-brief-needs']]) {
    undo=w.PwaCards.mount(id,host,{date:'today'});
    assert.equal(typeof undo,'function',id); await settle();
    assert(host.querySelector(selector),id+' must mount with hidden My Day tab');undo();
  }
}
role='child';
assert.equal(w.PwaCards.summary('day',host,{date:'today'}),null);
for (const id of ['day','next_thing','needs_you']) assert.equal(w.PwaCards.mount(id,host,{}),null,id);
assert.equal(tab.style.display,'none','card reads must not unhide the tab');
""",
    'dated_day_read_uses_normal_view_and_restores_plan_selection': CARD_DAY_READER_SETUP + r"""
w.activeDateIndex=1;
w.setView=view=>{w.currentView=view;w.activeDateIndex=0;}; // A cached My Day paint can select today on entry.
const undo=w.PwaCards.summary('day',host,{date:'2026-12-10'});
assert.equal(typeof undo,'function'); await settle(); await settle();
assert(fetchedUrls.includes('ingress/api/members/avery/day?date=2026-12-10'),fetchedUrls);
assert(host.textContent.includes('Requested date appointment'),host.textContent);
assert.equal(host.querySelector('[role=status]'),null);
assert.equal(w.currentView,'myday','prepare uses the normal My Day view');
assert.equal(w.activeDateIndex,1,'loaded day card preserves Plan selection'); undo();
""",
    'member_day_card_outside_plan_window_reads_member_day': CARD_DAY_READER_SETUP + r"""
w.setView=view=>{w.currentView=view;};
let empty=0;host.addEventListener('pwa-card-empty',()=>empty++);
// Past the horizon and inside it: a member day never pages Plan first.
for (const date of ['2026-12-30','2026-12-14']) {
  const undo=w.PwaCards.summary('day',host,{date});
  assert.equal(typeof undo,'function'); await settle(); await settle();
  assert(fetchedUrls.includes('ingress/api/members/avery/day?date='+date),fetchedUrls);
  assert(!fetchedUrls.some(u=>String(u).includes('api/schedule')),'member day must not page Plan');
  assert.equal(empty,0,'member-day card must not fall back');
  assert(host.textContent.includes('Requested date appointment'),host.textContent); undo();
}
""",
    'dated_day_navigation_and_detached_host_cancel_read': CARD_DAY_READER_SETUP + r"""
for (const leave of ['view','host']) {
  let finish;
  w.fetch=url=>new Promise(resolve=>{finish=()=>resolve({ok:true,json:async()=>({title:'Stale appointment'})});});
  // Only defer the member day; secondary reads can settle normally.
  const deferred=w.fetch;
  w.fetch=url=>String(url).includes('/members/') ? deferred(url) : Promise.resolve({ok:true,json:async()=>({})});
  let builds=0;w.buildTimeline=()=>{builds++;};
  const pane=d.getElementById('pane-0');
  const undo=w.PwaCards.summary('day',host,{date:'2026-12-10'});
  assert.equal(typeof finish,'function');
  if(leave==='view') w.currentView='family'; else host.remove();
  const before=d.getElementById('myday-content').innerHTML;
  finish(); await settle(); await settle();
  assert.equal(builds,0,'cancelled read must not rebuild or adopt Plan panes');
  assert(d.getElementById('days-container').contains(pane),'Plan keeps its pane');
  assert.equal(d.getElementById('myday-content').innerHTML,before,'nothing painted');
  assert(!host.textContent.includes('Stale appointment'));
  undo();d.getElementById('pwa-home').append(host);
}
""",
    'plan_date_card_read_without_driver_preserves_selection': r"""
w.selectedDriverId=null;w.isKeepingUpAdult=()=>false;w.currentView='messages';
w.currentDates=['2026-12-08'];w.activeDateIndex=0;
w.mydayOffset=0;w.globalStartDate=new Date('2026-12-08T00:00:00');
w.globalDaysToShow=1;w.pagedSchedule=null;
d.getElementById('days-container').scrollTo=()=>{};
for (const id of ['btn-prev-day','btn-next-day','current-day-label']) {const el=d.createElement('button');el.id=id;d.body.append(el);}
w.updateHeaderDate=()=>{};
const anchor=w.globalStartDate;
w.scheduleData={drivers:[{id:'driver',name:'Demo Driver'}],passengers:[],events:[],assignments:{},initial_edges:{}};
let reads=0;
w.mergeScheduleInto=(target,source)=>Object.assign(target,source);
w.buildTimeline=()=>{
  // Match buildTimelineContent's guard: no driver needs the family view.
  assert.equal(w.currentView,'family','the real pager must rebuild in Plan mode');
  w.currentDates=Array.from({length:w.globalDaysToShow},(_,i)=>'2026-12-'+String(8+i).padStart(2,'0'));
};
w.fetch=async url=>{
  reads++;assert(String(url).includes('api/schedule?start_date='));
  const data=reads===3?{
    events:[{id:'future',title:'Future class',start:'2026-12-11T15:00:00',end:'2026-12-11T16:00:00',location:'Demo studio'}],
    assignments:{future:'driver'},
    initial_edges:{driver:{future:{legs:[{depart:'2026-12-11T14:45:00',mins:15,from:'home',to:'event'}]}}}
  }:{};
  return {ok:reads<=3,json:async()=>data}; // A later page cannot be reached.
};
let empty=0;host.addEventListener('pwa-card-empty',()=>empty++);
let undo=w.PwaCards.summary('plan_day',host,{date:'2026-12-11'});
assert.equal(typeof undo,'function','parent without a driver may read future Plan');
await settle();await settle();
assert.equal(reads,3);assert.equal(empty,0);assert(host.querySelector('.ah-drive-row'),host.textContent);
assert(host.textContent.includes('Demo studio'),host.textContent);
assert.equal(w.currentDates[w.activeDateIndex],'2026-12-08');assert.equal(w.globalStartDate,anchor);
assert.equal(w.mydayOffset,0);assert.equal(w.currentView,'messages');undo();
undo=w.PwaCards.summary('plan_day',host,{date:'2027-02-06'});
assert.equal(typeof undo,'function');await settle();await settle();
assert.equal(empty,1,'outside horizon must request fallback');assert.equal(reads,3,'60 days out must fetch zero pages');
assert.equal(w.currentDates[w.activeDateIndex],'2026-12-08');undo();
// A driver's or keeping-up adult's brief draws from Plan's pane, so it needs the date loaded.
for (const [driver,keepingUp] of [['driver',false],[null,true]]) {
  w.selectedDriverId=driver;w.isKeepingUpAdult=()=>keepingUp;
  for (const kind of ['summary','mount']) {
    undo=w.PwaCards[kind]('day',host,{date:'2027-02-06'});
    assert.equal(typeof undo,'function');await settle();
    assert.equal(reads,3,'far day card must not fetch');undo();
  }
}
w.selectedDriverId=null;w.isKeepingUpAdult=()=>false;
assert.equal(empty,5,'both pane-backed day presentations fall back outside the horizon');
""",
    'card_pager_horizon_and_overlapping_extensions': r"""
w.selectedDriverId=null;w.isKeepingUpAdult=()=>false;w.currentView='messages';
w.currentDates=['2026-12-08'];w.activeDateIndex=0;
w.globalStartDate=new Date('2026-12-08T00:00:00');w.globalDaysToShow=1;
w.scheduleData={events:[]};w.pagedSchedule=null;
d.getElementById('days-container').scrollTo=()=>{};
for (const id of ['btn-prev-day','btn-next-day','current-day-label']) {const el=d.createElement('button');el.id=id;d.body.append(el);}
w.updateHeaderDate=()=>{};w.mergeScheduleInto=(target,source)=>Object.assign(target,source);
let reads=[],pending=0,maxPending=0;
w.fetch=async url=>{
  reads.push(String(url));pending++;maxPending=Math.max(maxPending,pending);
  await new Promise(resolve=>setTimeout(resolve,0));pending--;
  return {ok:true,json:async()=>({})};
};
w.buildTimeline=()=>{
  w.currentDates=Array.from({length:w.globalDaysToShow},(_,i)=>'2026-12-'+String(8+i).padStart(2,'0'));
};
for(const targetDate of ['2027-02-06','2026-10-09','2026-12-06']) {
  await w.pwaBriefEnsureDate(targetDate,{forCard:true});
  await w.fetchMoreDays(targetDate<'2026-12-08'?'prev':'next',{forCard:true,targetDate});
}
assert.equal(reads.length,0,'both paging layers enforce the horizon');
await Promise.all([
  w.pwaBriefEnsureDate('2026-12-10',{forCard:true}),
  w.pwaBriefEnsureDate('2026-12-11',{forCard:true}),
]);
assert.equal(maxPending,1,'card page fetches must be serial');
assert.equal(reads.length,3,'each missing day fetched exactly once');
assert.equal(new Set(reads).size,3,'no duplicate schedule requests');
assert.deepEqual([...w.currentDates],['2026-12-08','2026-12-09','2026-12-10','2026-12-11']);
assert.equal(w.pwaBriefIsBuilding(),false,'all overlapping builders are released');
// Navigation can also happen while the schedule page itself is in flight.
let finish;
w.fetch=()=>new Promise(resolve=>{finish=()=>resolve({ok:true,json:async()=>({})});});
const dates=[...w.currentDates], daysToShow=w.globalDaysToShow;
let builds=0;w.buildTimeline=()=>{builds++;};
const pendingPage=w.pwaBriefEnsureDate('2026-12-12',{forCard:true,cardHost:host});
await settle();assert.equal(typeof finish,'function');
w.currentView='family';finish();await pendingPage;
assert.equal(builds,0,'a cancelled page cannot repaint the visible Plan');
assert.deepEqual([...w.currentDates],dates);assert.equal(w.globalDaysToShow,daysToShow);
assert.equal(w.pwaBriefIsBuilding(),false);
""",
    'plan_extension_repairs_myday_rows': CARD_DAY_READER_SETUP + r"""
w.selectedDriverId='d0';
w.currentDates=['2026-12-08','2026-12-09','2026-12-10'];w.activeDateIndex=1;
w.globalStartDate=new Date('2026-12-08T00:00:00');w.globalDaysToShow=3;
w.pagedSchedule=null;w.mergeScheduleInto=(target,source)=>Object.assign(target,source);
d.getElementById('days-container').scrollTo=()=>{};
for (const id of ['btn-prev-day','btn-next-day','current-day-label']) {const el=d.createElement('button');el.id=id;d.body.append(el);}
w.updateHeaderDate=()=>{};
w.buildTimeline=()=>{
  d.querySelector('#myday-content [data-pwa-brief-pane]')?.remove();
  const days=d.getElementById('days-container');days.replaceChildren();
  w.currentDates=Array.from({length:w.globalDaysToShow},(_,i)=>'2026-12-'+String(8+i).padStart(2,'0'));
  w.currentDates.forEach((date,i)=>{
    const pane=d.createElement('div');pane.id='pane-'+i;
    pane.innerHTML=`<div class="pwa-agenda-row" data-kind="event" data-title="${w.currentView==='myday'?'My Day':'Plan'} rows" data-start="${date}T15:00:00" data-end="${date}T16:00:00">${w.currentView==='myday'?'My Day':'Plan'} rows</div>`;
    days.append(pane);
  });
};
let undo=w.PwaCards.summary('day',host,{date:'2026-12-10'});
await settle();await settle();assert(host.textContent.includes('My Day rows'));undo();
undo=w.PwaCards.summary('plan_day',host,{date:'2026-12-11'});
await settle();await settle();await settle();
const schedule=d.querySelector('#myday-content .pwa-brief-schedule');
assert(schedule.textContent.includes('My Day rows'),schedule.textContent);
assert(!schedule.textContent.includes('Plan rows'),schedule.textContent);
assert.equal(w.currentDates[w.activeDateIndex],'2026-12-09','repair preserves Plan selection');
assert.equal(w.pwaBriefIsBuilding(),false);undo();
""",
    'dated_routines': r"""
let toggles = 0;
w.toggleRoutine = () => { toggles++; };
w.kidGlyph = () => '';
w.statusBadge = () => '';
w.formatClock = v => v;
for (const [date, offset] of [['2026-12-09', 1], ['2026-12-07', -1], ['2026-12-08', 0]]) {
  const html = w.renderRoutineSection({items:[{id:'demo-routine',title:'Routine',time_of_day:'08:00',checked:false}]}, offset);
  d.getElementById('myday-content').innerHTML = `<section class="pwa-brief-schedule" data-date="${date}"><div class="pwa-brief-day">${html}</div></section>`;
  assert.equal(d.querySelector('#myday-content input').disabled, offset !== 0);
  const restore = w.PwaCards.summary('day', host, {date});
  for (const button of host.querySelectorAll('.pwa-agenda-row button')) button.click();
  assert.equal(toggles, offset === 0 ? 1 : 0, 'dated routine must preserve disabled control');
  restore(); restore();
}
// Other disabled source controls also stay non-interactive on today.
d.querySelector('#myday-content input').disabled = true;
const restore = w.PwaCards.summary('day', host, {date:'today'});
for (const button of host.querySelectorAll('.pwa-agenda-row button')) button.click();
assert.equal(toggles, 1);
restore();
""",
    'real_drive_legs': r"""
const leg = (depart, mins, from, to) => ({depart:'2026-12-08T'+depart,mins,from,to});
w.scheduleData = {
  drivers:[{id:'d0',name:'Demo Driver'}], passengers:[{id:'p0',name:'Demo Rider',calendar_ids:['c0']}],
  events:[{id:'class_dropoff',title:'Class',start:'2026-12-08T09:00:00',end:'2026-12-08T10:00:00',calendar_ids:['c0'],location:'Studio'},
          {id:'class_pickup',title:'Class pickup',start:'2026-12-08T10:00:00',end:'2026-12-08T10:00:00',calendar_ids:['c0'],location:'Studio'}],
  assignments:{class_dropoff:'d0',class_pickup:'d0'},
  initial_edges:{d0:{class_dropoff:{legs:[leg('08:45:00',15,'home','event')]}}},
  final_edges:{d0:{class_pickup:{legs:[leg('10:05:00',15,'event','home')]}}}
};
function checkAt(time, expected) {
  nowIso = '2026-12-08T'+time;
  const restore = w.PwaCards.summary('plan_day',host,{date:'today'});
  assert.equal(host.querySelectorAll('.ah-drive-list .ah-drive-row').length,expected);
  const text = host.querySelector('.ah-drive-list')?.textContent || '';
  restore(); restore(); return text;
}
const outbound = checkAt('08:30:00',2);
assert(outbound.includes('8:45 AM') && outbound.includes('Arrive 9:00 AM'),outbound);
assert(!checkAt('09:30:00',1).includes('8:45 AM'), 'outbound already arrived');
const back = checkAt('10:01:00',1);
assert(back.includes('10:05 AM') && back.includes('Arrive 10:20 AM') && back.includes('Home') && back.includes('Demo'),back);
w.scheduleData.completed_drives = ['final_class_pickup'];
checkAt('10:01:00',0);
w.scheduleData.completed_drives = [];
checkAt('10:21:00',0);
// Continuing pickup/dropoff waypoints remain one actual trip, completed by its last leg.
w.scheduleData.final_edges.d0.class_pickup.dropoff_waypoint = {};
w.scheduleData.final_edges.d0.class_pickup.legs = [leg('10:05:00',5,'event','dropoff'),leg('10:10:00',10,'dropoff','home')];
checkAt('10:01:00',1);
w.scheduleData.completed_drives = ['final_class_pickup_1'];
checkAt('10:01:00',1);
w.scheduleData.completed_drives.push('final_class_pickup');
checkAt('10:01:00',0);
// The ordinary unsplit class has the same outbound/return timing rule.
w.scheduleData.events = [{id:'class',title:'Class',start:'2026-12-08T09:00:00',end:'2026-12-08T10:00:00',location:'Studio',calendar_ids:['c0']}];
w.scheduleData.assignments = {class:'d0'};
w.scheduleData.initial_edges = {d0:{class:{legs:[leg('08:45:00',15,'home','event')]}}};
w.scheduleData.final_edges = {d0:{class:{legs:[leg('10:05:00',15,'event','home')]}}};
w.scheduleData.completed_drives = [];
checkAt('08:30:00',2);
assert(!checkAt('09:30:00',1).includes('8:45 AM'));
assert(checkAt('10:01:00',1).includes('10:05 AM'));
w.scheduleData.completed_drives = ['final_class'];
checkAt('10:01:00',0);
w.scheduleData.completed_drives = [];
w.scheduleData.events[0].canceled = true;
checkAt('08:30:00',0);

""",
    'home_layover': r"""
const leg = (depart, mins, from, to) => ({depart:'2026-12-08T'+depart,mins,from,to});
w.scheduleData = {drivers:[{id:'d0',name:'Demo Driver'}],events:[
  {id:'a',title:'Class',start:'2026-12-08T09:00:00',end:'2026-12-08T10:00:00',location:'Studio'},
  {id:'b',title:'Next event',start:'2026-12-08T13:00:00',end:'2026-12-08T14:00:00',location:'Pool'}],
  assignments:{a:'d0',b:'d0'}, route_edges:{d0:{a:{to_event:'b',home_waypoint:{},legs:[
    leg('10:00:00',15,'event','home'),leg('12:45:00',15,'home','event')]}}}};
nowIso = '2026-12-08T09:00:00';
let restore = w.PwaCards.summary('plan_day',host,{date:'today'});
assert.equal(host.querySelectorAll('.ah-drive-row').length,2);
const row = [...host.querySelectorAll('.ah-drive-row')].find(r=>r.textContent.includes('Next event'));
assert(row,host.textContent);
const departure = row.querySelector('.ah-drive-time > span').textContent;
const arrival = row.querySelector('.ah-drive-arrive').textContent;
assert.equal(departure, '12:45 PM');
assert.equal(arrival, 'Arrive 1:00 PM');
assert.notEqual(departure, arrival.replace('Arrive ', ''));
assert(!row.textContent.includes('10:00 AM'));
restore();
w.scheduleData.completed_drives = ['route_a_1'];
restore = w.PwaCards.summary('plan_day',host,{date:'today'});
assert.equal(host.querySelectorAll('.ah-drive-list .ah-drive-row').length,1,'only first layover leg completed');
assert.equal(host.querySelectorAll('.ah-day-earlier-list .ah-drive-row').length,1,'completed leg remains in earlier fold');
restore();
""",
    'dinner_errors': r"""
for (const fetchFailure of [async()=>({ok:false,status:500}), async()=>{throw Error('offline');}, async()=>({ok:true,json:async()=>({})})]) {
  w.fetch = fetchFailure;
  let restore = w.PwaCards.summary('meal',host,{date:'today'});
  await settle();
  assert(host.textContent.includes("Couldn't load dinner"),host.textContent);
  assert(!host.textContent.includes('Nothing planned'));
  assert.equal(host.querySelector('.ah-meal-plan-btn'),null);
  const retry = [...host.querySelectorAll('button')].find(b=>b.textContent === 'Try again');
  assert(retry, 'failed Dinner read must offer retry');
  w.fetch = async()=>({ok:true,json:async()=>({date:'2026-12-08',planned:false,dishes:[]})});
  retry.click(); await settle();
  assert(host.textContent.includes('Nothing planned') && host.querySelector('.ah-meal-plan-btn'));
  restore();
}
w.fetch = async()=>({ok:true,json:async()=>({date:'2026-12-08',planned:true,dishes:[{id:'main',name:'Demo dinner',role:'entree'}]})});
let restore = w.PwaCards.summary('meal',host,{date:'today'}); await settle(); restore();
w.fetch = async()=>({ok:false,status:500});
restore = w.PwaCards.summary('meal',host,{date:'today'}); await settle();
assert(host.textContent.includes('Demo dinner') && host.textContent.includes("Couldn't load dinner"),host.textContent);
for (const succeeds of [false, true]) {
  const cachedTitle = host.querySelector('.ah-meal-title');
  const retry = [...host.querySelectorAll('button')].find(b=>b.textContent === 'Try again');
  let finishFetch;
  let fetchCount = 0;
  w.fetch = () => { fetchCount++; return new Promise(resolve=>{finishFetch=resolve;}); };
  const otherButton = w.document.createElement('button');
  otherButton.textContent = 'Another dinner action';
  retry.parentNode.prepend(otherButton);
  retry.click(); await settle();
  assert.equal(retry.disabled,true,'retry stays disabled during fetch');
  assert.equal(otherButton.disabled,false,'retry must not disable another dinner action');
  assert.equal(host.querySelector('.ah-meal-title'),cachedTitle,'keep the cached plan mounted');
  assert(host.textContent.includes('Demo dinner'));
  assert(!host.textContent.includes('Loading dinner'));
  retry.click(); await settle();
  assert.equal(fetchCount,1,'retry cannot start another pending fetch');
  finishFetch(succeeds
    ? {ok:true,json:async()=>({planned:true,dishes:[{id:'main',name:'Recovered dinner',role:'entree'}]})}
    : {ok:false,status:500});
  await settle();
  if (succeeds) {
    assert(host.textContent.includes('Recovered dinner'));
    assert(!host.textContent.includes("Couldn't load dinner"));
  } else {
    assert(host.textContent.includes('Demo dinner') && host.textContent.includes("Couldn't load dinner"));
    assert.equal([...host.querySelectorAll('button')].find(b=>b.textContent === 'Try again').disabled,false);
  }
}
restore();
w.fetch = async()=>({ok:false,status:500});
restore = w.PwaCards.summary('meal',host,{date:'tomorrow'}); await settle();
assert(!host.textContent.includes('Demo dinner'), 'never keep another date\'s cached dinner');
assert(!host.textContent.includes('Recovered dinner'), 'never keep another date\'s recovered dinner');
restore();
""",
}

if __name__ == '__main__':
    unittest.main()
