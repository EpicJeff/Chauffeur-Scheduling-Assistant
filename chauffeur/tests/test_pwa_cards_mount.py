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
    def test_declined_rows_excluded_from_day_heading(self):
        source = function_body((ROOT/'static/pwa_myday.js').read_text(encoding='utf-8'), 'pwaBriefDaySection')
        body = r"""
const assert=require('assert');
class Element {
 constructor(tag){this.tag=tag;this.dataset={};this.children=[];this.classList={add(){},toggle(){},contains(){return false}};}
 set innerHTML(html){this.children=[...html.matchAll(/<div data-kind="ride" data-start="([^"]+)" data-end="([^"]+)"( data-not-going="1")?>/g)].map(m=>{const e=new Element('div');e.dataset={kind:'ride',start:m[1],end:m[2],notGoing:m[3]?'1':'0'};return e;});}
 append(...nodes){this.children.push(...nodes);}
 querySelectorAll(selector){return this.children.flatMap(e=>[...(selector==='[data-kind]'&&e.dataset.kind?[e]:[]),...e.querySelectorAll(selector)]);}
 querySelector(tag){return this.children.find(e=>e.tag===tag);}
 replaceChildren(){this.children=[];}
 insertAdjacentHTML(){}
}
global.document={createElement:tag=>new Element(tag)};
const currentDates=[],selectedDriverId=null,mydayOffset=1,myRequests={},isKeepingUpAdult=()=>false;
const todayStr=()=> 'today',renderStatusBanner=()=>'',renderRoutineSection=()=>'',renderDueSoonSection=()=>'';
const formatTime=s=>String(new Date(s).getHours()).padStart(2,'0')+':'+String(new Date(s).getMinutes()).padStart(2,'0'),pwaToggleDay=()=>{};
const myDayTimelineHtml=()=>'<div data-kind="ride" data-start="2027-01-02T08:00:00" data-end="2027-01-02T09:00:00" data-not-going="1">Declined</div><div data-kind="ride" data-start="2027-01-02T17:00:00" data-end="2027-01-02T18:00:00">Attending</div>';
const pwaRowsFromDom=rail=>Array.from(rail.querySelectorAll('[data-kind]')).map(el=>({...el.dataset,notGoing:el.dataset.notGoing==='1'}));
""" + source + r"""
const section=pwaBriefDaySection({}, {}, {timed:[],rest:''}, '2027-01-02');
assert(section.querySelector('h3').textContent.includes('1 thing'));
assert(section.querySelector('h3').textContent.includes('17:00'));
assert(!section.querySelector('h3').textContent.includes('08:00'));
assert.equal(section.querySelectorAll('[data-kind]').length,2,'declined card stays visible');
"""
        subprocess.run(['node','-e',body],check=True)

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

    def test_chores_summary_states_and_claimed(self):
        template = (ROOT / 'templates/app.html').read_text(encoding='utf-8')
        chores_fns = '\n'.join(function_body(template, name) for name in (
            'fetchChores', 'choresMine', 'choresAvailable', 'choresToCheck'))
        prefix = SUMMARY_HARNESS[:SUMMARY_HARNESS.index('  // All 4 cards')]
        body = r"""
  w.eval(`var rewardsData = [], redemptionsData = [], pwaHouseBalances = [], membersData = [{id:'pip',name:'Pip'}];`);
  w.renderChores = () => {}; w.updateChoresBadge = () => {};
  w.pwaRefreshOverview = () => {}; w.pwaRenderHousehold = () => {};
  w.eval(__CHORES_FNS__);

  // 1. Cold load failure must NOT say "All caught up on chores."; shows loading -> error + Try again -> loaded
  w.pwaChoresOwner = null;
  w.choresData = [];
  let pendingChores = null;
  w.fetch = url => {
    if (String(url).endsWith('/chores')) return new Promise(resolve => { pendingChores = resolve; });
    return Promise.resolve({ ok: true, json: async () => [] });
  };
  let undo = w.PwaCards.summary('chores', host, {});
  assert(host.querySelector('[role="status"]').textContent.includes('Loading'), 'must show loading while pending: ' + host.textContent);
  assert(!host.textContent.includes('All caught up'), 'loading must never say All caught up');
  pendingChores({ ok: false, status: 500, json: async () => ({ detail: 'boom' }) });
  await settle();
  assert(host.textContent.includes('Could not load'), 'failed read must show error: ' + host.textContent);
  assert(!host.textContent.includes('All caught up'), 'failed read must NEVER say All caught up');
  const retryBtn = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
  assert(retryBtn, 'failed chores card must have Try again button');

  // Retry succeeds with empty list -> now shows "All caught up on chores."
  w.fetch = async () => ({ ok: true, json: async () => [] });
  retryBtn.click();
  await settle();
  assert(host.textContent.includes('All caught up on chores.'), 'loaded empty must show All caught up: ' + host.textContent);
  assert(!host.textContent.includes('Could not load'));
  undo();

  // 2. Each of the four reads that fails keeps its earlier data
  w.fetch = async url => {
    const u = String(url);
    if (u.endsWith('/chores')) return { ok: true, json: async () => [{ id: 'c1', title: 'Seed chore', state: 'open', points: 5 }] };
    if (u.endsWith('/points')) return { ok: true, json: async () => [{ member_id: 'pip', name: 'Pip', balance: 12 }] };
    if (u.endsWith('/rewards')) return { ok: true, json: async () => [{ id: 'r1', title: 'Seed reward' }] };
    return { ok: true, json: async () => [{ id: 'rd1', reward_title: 'Seed redemption' }] };
  };
  assert.equal(await w.fetchChores(), true);
  assert.equal(w.choresData.length, 1);
  assert.equal(w.pwaHouseBalances.length, 1);
  assert.equal(w.rewardsData.length, 1);
  assert.equal(w.redemptionsData.length, 1);

  for (const failing of ['/chores', '/points', '/rewards', '/redemptions?state=pending']) {
    w.fetch = async url => {
      const u = String(url);
      if (u.endsWith(failing)) return { ok: false, status: 500 };
      if (u.endsWith('/chores')) return { ok: true, json: async () => [{ id: 'c2', title: 'Fresh chore', state: 'open', points: 5 }] };
      if (u.endsWith('/points')) return { ok: true, json: async () => [{ member_id: 'pip', name: 'Pip', balance: 99 }] };
      if (u.endsWith('/rewards')) return { ok: true, json: async () => [{ id: 'r2', title: 'Fresh reward' }] };
      return { ok: true, json: async () => [{ id: 'rd2', reward_title: 'Fresh redemption' }] };
    };
    const ok = await w.fetchChores();
    if (failing === '/chores') {
      assert.equal(ok, false);
      assert.equal(w.choresData[0].id, 'c1', 'failed /chores must keep earlier choresData');
      assert.equal(w.pwaHouseBalances[0].balance, 99, 'other reads still update');
    } else if (failing === '/points') {
      assert.equal(w.pwaHouseBalances[0].balance, 99, 'failed /points must keep earlier balances');
      assert.equal(w.choresData[0].id, 'c2');
    } else if (failing === '/rewards') {
      assert.equal(w.rewardsData[0].id, 'r2', 'failed /rewards must keep earlier rewardsData');
    } else {
      assert.equal(w.redemptionsData[0].id, 'rd2', 'failed /redemptions must keep earlier redemptionsData');
    }
  }
  // Verify card knows chores failed to load even if earlier choresData was empty
  w.fetch = async url => String(url).endsWith('/chores') ? { ok: true, json: async () => [] } : { ok: true, json: async () => [] };
  await w.fetchChores();
  w.fetch = async url => String(url).endsWith('/chores') ? Promise.reject(new Error('offline')) : { ok: true, json: async () => [] };
  await w.fetchChores();
  undo = w.PwaCards.summary('chores', host, {});
  await settle();
  assert(host.textContent.includes('Could not load'), 'card must show error when chores failed: ' + host.textContent);
  assert(!host.textContent.includes('All caught up'), 'errored card must not claim All caught up');
  undo();

  // 3. Chores claimed by someone else: "Claimed by <name>", no button, after open ones
  w.fetch = async url => String(url).endsWith('/chores')
    ? { ok: true, json: async () => [{ id: 'c-other', title: 'Feed fish', state: 'claimed', claimed_by: 'pip', claimed_by_name: 'Pip', points: 5 }] }
    : { ok: true, json: async () => [] };
  await w.fetchChores();
  undo = w.PwaCards.summary('chores', host, {});
  assert(!host.textContent.includes('All caught up'), 'claimed-by-other chore must prevent All caught up');
  const rows = [...host.querySelectorAll('.ah-chore-row')];
  assert.equal(rows.length, 1);
  assert.equal(rows[0].querySelector('.ah-chore-title').textContent.trim(), 'Feed fish');
  assert(rows[0].querySelector('.ah-chore-meta').textContent.includes('Claimed by Pip'), rows[0].textContent);
  assert.equal(rows[0].querySelector('button'), null, 'claimed-by-other row must have no button');
  undo();

  // Ordering: open comes before claimed-by-other
  w.choresData = [
    { id: 'c-other', title: 'Feed fish', state: 'claimed', claimed_by: 'pip', claimed_by_name: 'Pip', points: 5 },
    { id: 'c-open', title: 'Take out trash', state: 'open', points: 10 },
  ];
  undo = w.PwaCards.summary('chores', host, {});
  const orderedTitles = [...host.querySelectorAll('.ah-chore-row .ah-chore-title')].map(el => el.textContent.trim());
  assert.deepEqual(orderedTitles, ['Take out trash', 'Feed fish']);
  assert.equal(host.querySelectorAll('.ah-chore-row')[1].querySelector('button'), null);
  undo();

  dom.window.close();
  console.log('chores states and claimed passed');
}
run().catch(err => { console.error(err); process.exitCode = 1; });
"""
        with tempfile.TemporaryDirectory(prefix='chores_states_') as scratch:
            script = Path(scratch, 'chores.js')
            script.write_text(prefix + body.replace('__CHORES_FNS__', json.dumps(chores_fns)), encoding='utf-8')
            result = subprocess.run(['node', str(script), str(ROOT / 'static')],
                                    cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('chores states and claimed passed', result.stdout)

    def test_day_summary_actions_states_and_escaping(self):
        source = (ROOT / 'static/pwa_card_mounts.js').read_text(encoding='utf-8')
        self.assertNotIn('familyDayRows', source, 'familyDayRows should be deleted')
        prefix = SUMMARY_HARNESS[:SUMMARY_HARNESS.index('  // All 4 cards')]
        body = r"""
  let threadCalls = [], routineCalls = [], sessionCalls = [], taskCalls = [], driveCalls = [];
  w.openEventThread = (...args) => threadCalls.push(args);
  w.toggleRoutine = async (id, checked) => { routineCalls.push([id, checked]); };
  w.openSessionSheet = key => sessionCalls.push(key);
  w.openKidTaskDetail = id => taskCalls.push(id);
  w.openActionSheet = (...args) => driveCalls.push(args);
  w.sessionKey = win => 'sk_' + win.id;
  w.eval(`var practiceWindows = [{ id: 'w-fallback', program_id: 'prog-fallback', date: '2026-12-08', time_start: '19:00', title: 'Fallback session' }];
  var pwaSchoolTasks = { 'task-1': { id: 'task-1', title: 'Maths sheet' } };`);

  // Seed My Day DOM rows for drive and session (the two kinds that cannot open from row fields alone)
  d.getElementById('myday-content').innerHTML = `<section class="pwa-brief-schedule" data-date="2026-12-08"><div class="pwa-brief-day">
    <div data-kind="drive" data-event-id="ev-drive" data-leg-id="init_ev-drive" data-state="upcoming" data-primary="openActionSheet('Home','Pool','Drive to Pool','ev-drive','init_ev-drive')"></div>
    <div data-kind="session" data-myday-program="prog-1" data-start="2026-12-08T18:00:00" data-primary="openSessionSheet('s-myday-1')"></div>
  </div></section>`;

  // 1. Loading -> error -> Try again -> loaded (never "Nothing scheduled." on error)
  let resolveDay, calls = [];
  w.fetch = url => { calls.push(String(url)); return new Promise(r => { resolveDay = r; }); };
  let undo = w.PwaCards.summary('day', host, { date: 'today' });
  assert.equal(host.querySelector('[role="status"]').textContent, 'Loading your day…');
  assert(!host.textContent.includes('Nothing scheduled'));
  resolveDay({ ok: false, status: 500 });
  await settle();
  assert.equal(host.querySelector('[role="status"]').textContent, 'Could not load your day.');
  assert(!host.textContent.includes('Nothing scheduled'), 'failed day read must never say Nothing scheduled');
  let retry = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
  assert(retry, 'failed day read must have Try again');

  // Network reject also shows error + Try again
  w.fetch = async url => { calls.push(String(url)); throw new Error('offline'); };
  retry.click();
  await settle();
  assert.equal(host.querySelector('[role="status"]').textContent, 'Could not load your day.');
  assert(!host.textContent.includes('Nothing scheduled'));
  retry = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
  assert(retry);

  // Retry succeeds with empty rows -> now shows "Nothing scheduled."
  w.fetch = async url => { calls.push(String(url)); return { ok: true, json: async () => ({ days: [{ date: '2026-12-08', rows: [] }] }) }; };
  retry.click();
  await settle();
  assert(host.textContent.includes('Nothing scheduled.'), host.textContent);
  assert.equal(calls[0], 'ingress/api/members/avery/days?start=2026-12-08&end=2026-12-08');
  undo();

  // 2. Every row action on today's personal day, plus state:done, session meta, private session, 12-hour times, hostile title escaping, and post-routine refresh
  const hostile = `Mom's "big" </script><img src=x onerror=bad()>`;
  let routineDone = false;
  let dayReads = 0;
  w.fetch = async url => {
    dayReads++;
    assert.equal(String(url), 'ingress/api/members/avery/days?start=2026-12-08&end=2026-12-08');
    return {
      ok: true,
      json: async () => ({
        days: [{
          date: '2026-12-08',
          rows: [
            { kind: 'drive', start: '2026-12-08T10:00:00', end: '2026-12-08T10:20:00', all_day: false, title: 'Swim drive', place: 'Pool', meta: 'Driving', event_id: 'ev-drive', leg_id: 'ev-drive', time_label: 'Leave at 10:00 AM', start_label: '10:00 AM', end_label: '10:20 AM', state: '', ref: null, names: [] },
            { kind: 'event', start: '2026-12-08T11:00:00', end: '2026-12-08T12:00:00', all_day: false, title: hostile, place: 'Hall', meta: '', event_id: 'ev-hostile', leg_id: null, time_label: '', start_label: '11:00 AM', end_label: '12:00 PM', state: '', ref: null, names: [] },
            { kind: 'ride', start: '2026-12-08T13:00:00', end: '2026-12-08T14:00:00', all_day: false, title: 'Club ride', place: 'Field', meta: 'Riding with Sam', event_id: 'ev-ride', leg_id: null, time_label: '', start_label: '1:00 PM', end_label: '2:00 PM', state: '', ref: null, names: [] },
            { kind: 'routine', start: null, end: null, all_day: true, title: 'Stretch', place: '', meta: '', event_id: null, leg_id: null, time_label: '', start_label: '', end_label: '', state: routineDone ? 'done' : '', ref: { type: 'routine', id: 'rt-1' }, names: [] },
            { kind: 'session', start: '2026-12-08T18:00:00', end: '2026-12-08T18:30:00', all_day: false, title: 'Guitar', place: '', meta: 'Open chords', event_id: 'w-1', leg_id: null, time_label: '', start_label: '6:00 PM', end_label: '6:30 PM', state: '', ref: { type: 'program', id: 'prog-1' }, names: [] },
            { kind: 'session', start: '2026-12-08T19:00:00', end: '2026-12-08T19:30:00', all_day: false, title: 'Fallback session', place: '', meta: 'Unit 2', event_id: 'w-fallback', leg_id: null, time_label: '', start_label: '7:00 PM', end_label: '7:30 PM', state: '', ref: { type: 'program', id: 'prog-fallback' }, names: [] },
            { kind: 'session', start: '2026-12-08T20:00:00', end: '2026-12-08T20:30:00', all_day: false, title: 'Private session', place: '', meta: 'Hidden unit', event_id: null, leg_id: null, time_label: '', start_label: '8:00 PM', end_label: '8:30 PM', state: '', ref: null, names: [] },
            { kind: 'task', start: '2026-12-08T21:00:00', end: '2026-12-08T21:00:00', all_day: false, title: 'Maths sheet', place: '', meta: '', event_id: null, leg_id: null, time_label: '', start_label: '9:00 PM', end_label: '9:00 PM', state: '', ref: { type: 'task', id: 'task-1' }, names: [] },
          ],
        }],
      }),
    };
  };
  w.toggleRoutine = async (id, checked) => { routineCalls.push([id, checked]); routineDone = checked; };
  // Use mount-equivalent full flag via summaryDay directly? No: summaryDay caps at 4 unless full; test all 8 by checking cap + also checking each row via separate reads or expanding.
  // Actually let's test the first 4 rows first, then test the remaining 4 rows!
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  assert.equal(host.querySelectorAll('img').length, 0, 'hostile title must not inject HTML');
  assert(!host.innerHTML.includes('</script>'), 'generated action must escape </script>');
  const rowByTitle = t => [...host.querySelectorAll('.pwa-agenda-row')].find(el => el.textContent.includes(t));
  // Drive
  rowByTitle('Swim drive').querySelector('.pwa-row-main').click();
  assert.deepEqual(driveCalls[0], ['Home', 'Pool', 'Drive to Pool', 'ev-drive', 'init_ev-drive']);
  // Event with hostile quotes and </script>
  rowByTitle(`Mom's "big"`).querySelector('.pwa-row-main').click();
  assert.deepEqual(threadCalls[0], ['ev-hostile', hostile, '2026-12-08T12:00:00']);
  // Ride
  rowByTitle('Club ride').querySelector('.pwa-row-main').click();
  assert.deepEqual(threadCalls[1], ['ev-ride', 'Club ride', '2026-12-08T14:00:00']);
  // Routine: ticks and re-reads to show Done!
  const readsBeforeToggle = dayReads;
  rowByTitle('Stretch').querySelector('.pwa-row-main').click();
  await settle();
  assert.deepEqual(routineCalls[0], ['rt-1', true]);
  assert.equal(dayReads, readsBeforeToggle + 1, 'ticking routine must re-read day card');
  assert(rowByTitle('Stretch').textContent.includes('Done'), 're-read must show Done: ' + rowByTitle('Stretch').textContent);
  undo();

  // Now test session (My Day match), session (practiceWindows fallback), private session (ref:null), and task + 9:00 PM
  w.fetch = async () => ({
    ok: true,
    json: async () => ({
      days: [{
        date: '2026-12-08',
        rows: [
          { kind: 'session', start: '2026-12-08T18:00:00', end: '2026-12-08T18:30:00', all_day: false, title: 'Guitar', place: '', meta: 'Open chords', event_id: 'w-1', leg_id: null, time_label: '', start_label: '6:00 PM', end_label: '6:30 PM', state: '', ref: { type: 'program', id: 'prog-1' }, names: [] },
          { kind: 'session', start: '2026-12-08T19:00:00', end: '2026-12-08T19:30:00', all_day: false, title: 'Fallback session', place: '', meta: 'Unit 2', event_id: 'w-fallback', leg_id: null, time_label: '', start_label: '7:00 PM', end_label: '7:30 PM', state: '', ref: { type: 'program', id: 'prog-fallback' }, names: [] },
          { kind: 'session', start: '2026-12-08T20:00:00', end: '2026-12-08T20:30:00', all_day: false, title: 'Private session', place: '', meta: 'Hidden unit', event_id: null, leg_id: null, time_label: '', start_label: '8:00 PM', end_label: '8:30 PM', state: '', ref: null, names: [] },
          { kind: 'task', start: '2026-12-08T21:00:00', end: '2026-12-08T21:00:00', all_day: false, title: 'Maths sheet', place: '', meta: '', event_id: null, leg_id: null, time_label: '', start_label: '9:00 PM', end_label: '9:00 PM', state: '', ref: { type: 'task', id: 'task-1' }, names: [] },
        ],
      }],
    }),
  });
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  const guitarRow = rowByTitle('Guitar');
  assert(guitarRow.textContent.includes('Open chords'), 'session must show its meta');
  assert(guitarRow.textContent.includes('6:00 PM'), '12-hour start time');
  guitarRow.querySelector('.pwa-row-main').click();
  assert.equal(sessionCalls[0], 's-myday-1');
  rowByTitle('Fallback session').querySelector('.pwa-row-main').click();
  assert.equal(sessionCalls[1], 'sk_w-fallback');
  const privRow = rowByTitle('Private session');
  assert.equal(privRow.querySelector('button, [onclick]'), null, 'private session (ref:null) must have no action');
  const taskRow = rowByTitle('Maths sheet');
  assert(taskRow.textContent.includes('9:00 PM'), 'task 9:00 PM time');
  taskRow.querySelector('.pwa-row-main').click();
  assert.deepEqual(taskCalls, ['task-1']);
  undo();

  // 3. Family day: loading -> error + Try again -> loaded (inert rows)
  let famUrls = [];
  w.fetch = async url => { famUrls.push(String(url)); return { ok: false, status: 500 }; };
  undo = w.PwaCards.summary('day', host, { date: 'today', scope: 'family' });
  await settle();
  assert.equal(host.querySelector('[role="status"]').textContent, 'Could not load family day.');
  assert(!host.textContent.includes('Nothing scheduled'));
  const famRetry = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
  assert(famRetry);
  w.fetch = async url => {
    famUrls.push(String(url));
    return { ok: true, json: async () => ({ scope: 'family', days: [{ date: '2026-12-08', rows: [
      { kind: 'event', start: '2026-12-08T15:00:00', end: '2026-12-08T16:00:00', all_day: false, title: 'Soccer', place: 'Field', meta: 'Casey · Avery driving', event_id: 'e1', leg_id: null, time_label: '', state: '', ref: null, names: ['Casey'] },
    ] }] }) };
  };
  famRetry.click();
  await settle();
  assert.deepEqual(famUrls, [
    'ingress/api/family/days?start=2026-12-08&end=2026-12-08',
    'ingress/api/family/days?start=2026-12-08&end=2026-12-08',
  ]);
  assert(host.textContent.includes('Casey · Avery driving'));
  assert.equal(host.querySelector('.pwa-agenda-row button, .pwa-agenda-row [onclick]'), null, 'family rows must stay inert');
  undo();

  dom.window.close();
  console.log('day summary actions, states and escaping passed');
}
run().catch(err => { console.error(err); process.exitCode = 1; });
"""
        with tempfile.TemporaryDirectory(prefix='day_summary_') as scratch:
            script = Path(scratch, 'day.js')
            script.write_text(prefix + body, encoding='utf-8')
            result = subprocess.run(['node', str(script), str(ROOT / 'static')],
                                    cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('day summary actions, states and escaping passed', result.stdout)

    def _run_day_summary_probe(self, body, marker):
        prefix = SUMMARY_HARNESS[:SUMMARY_HARNESS.index('  // All 4 cards')]
        with tempfile.TemporaryDirectory(prefix='day_summary_fix_') as scratch:
            script = Path(scratch, 'probe.js')
            script.write_text(prefix + body + f"\n  dom.window.close();\n  console.log({json.dumps(marker)});\n}}\nrun().catch(err => {{ console.error(err); process.exitCode = 1; }});\n", encoding='utf-8')
            result = subprocess.run(['node', str(script), str(ROOT / 'static')],
                                    cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(marker, result.stdout)

    def test_day_summary_cold_tap_before_and_after_myday_load(self):
        body = r"""
  let driveCalls = [], sessionCalls = [], modalCalls = [], threadCalls = [], openedInApp = [];
  let selectCalls = [], serverReads = 0;
  w.openActionSheet = (...args) => driveCalls.push(args);
  w.openSessionSheet = key => sessionCalls.push(key);
  w.openEventModal = key => modalCalls.push(key);
  w.openEventThread = (...args) => threadCalls.push(args);
  w.PwaHome = { openCardInApp: (card, params) => openedInApp.push([card, params]) };
  w.eval(`var practiceWindows = [];`);

  const todayRows = [
    { kind: 'drive', start: '2026-12-08T10:00:00', end: '2026-12-08T10:20:00', all_day: false, title: 'Pool drive', place: 'Pool', meta: 'Driving', event_id: 'ev-drive', leg_id: 'ev-drive_dropoff', time_label: 'Leave at 10:00 AM', state: '', ref: null, names: [] },
    { kind: 'session', start: '2026-12-08T11:00:00', end: '2026-12-08T11:30:00', all_day: false, title: 'Violin', place: '', meta: 'Scales', event_id: 'win-1', leg_id: null, time_label: '', state: '', ref: { type: 'program', id: 'prog-v' }, names: [] },
    { kind: 'event', start: '2026-12-08T13:00:00', end: '2026-12-08T14:00:00', all_day: false, title: 'Music rehearsal', place: 'Hall', meta: '', event_id: 'ev-music', leg_id: null, time_label: '', state: '', ref: null, names: [] },
    { kind: 'ride', start: '2026-12-08T15:00:00', end: '2026-12-08T16:00:00', all_day: false, title: 'Club ride', place: 'Field', meta: 'Riding with Jordan', event_id: 'ev-ride', leg_id: null, time_label: '', state: '', ref: null, names: [] },
  ];
  const myDayHtmlToday = `<section class="pwa-brief-schedule" data-date="2026-12-08"><div class="pwa-brief-day">
    <div data-kind="drive" data-event-id="ev-drive_dropoff" data-leg-id="init_ev-drive_dropoff" data-start="2026-12-08T10:00:00" data-state="upcoming" data-primary="openActionSheet('Home','Pool','Pool drive','ev-drive_dropoff','init_ev-drive_dropoff')"></div>
    <div data-kind="session" data-myday-program="prog-v" data-event-id="win-1" data-start="2026-12-08T11:00:00" data-primary="openSessionSheet('sk-violin')"></div>
    <div data-kind="event" data-event-id="ev-music_dropoff" data-start="2026-12-08T13:00:00" data-primary="openEventModal('modal-music')"></div>
    <div data-kind="ride" data-event-id="ev-ride_pickup" data-start="2026-12-08T15:00:00" data-primary="openEventThread('ev-ride_pickup','Club ride','2026-12-08T16:00:00')"></div>
  </div></section>`;

  const rowByTitle = t => [...host.querySelectorAll('.pwa-agenda-row')].find(el => el.textContent.includes(t));

  // Verify tapping each kind BEFORE My Day finishes loading waits for load, ignores a second tap, and acts once.
  for (const kind of ['drive', 'session', 'event']) {
    driveCalls = []; sessionCalls = []; modalCalls = []; threadCalls = []; openedInApp = [];
    selectCalls = []; serverReads = 0;
    d.getElementById('myday-content').innerHTML = '';
    w.currentView = 'messages';
    w.activeDateIndex = 1; // planDate = '2026-12-09'
    w.setView = v => { w.currentView = v; w.activeDateIndex = 0; };
    let resolveMyDay;
    w.pwaBriefSelectDate = (dateStr, opts) => {
      selectCalls.push([dateStr, opts]);
      return new Promise(r => { resolveMyDay = r; });
    };
    w.fetch = async () => {
      serverReads++;
      return { ok: true, json: async () => ({ days: [{ date: '2026-12-08', rows: todayRows }] }) };
    };

    const undo = w.PwaCards.summary('day', host, { date: 'today' });
    await settle();
    assert.equal(selectCalls.length, 1, kind + ': must call pwaBriefSelectDate on mount');
    assert.equal(selectCalls[0][0], '2026-12-08');
    assert.equal(selectCalls[0][1].forCard, true);
    assert.strictEqual(selectCalls[0][1].cardHost, host);
    assert.equal(selectCalls[0][1].planDate, '2026-12-09', 'must capture planDate before prepare');

    const title = kind === 'drive' ? 'Pool drive' : kind === 'session' ? 'Violin' : 'Music rehearsal';
    const btn = rowByTitle(title).querySelector('.pwa-row-main');
    assert(btn, kind + ': row must have a button even while #myday-content is empty');
    btn.click();
    // Second tap while waiting (same row and another row) must do nothing extra.
    btn.click();
    rowByTitle('Club ride').querySelector('.pwa-row-main').click();
    assert.equal(driveCalls.length + sessionCalls.length + modalCalls.length + threadCalls.length + openedInApp.length, 0,
      kind + ': tap before load must wait for My Day');

    d.getElementById('myday-content').innerHTML = myDayHtmlToday;
    resolveMyDay(true);
    await settle();
    assert.equal(serverReads, 1, kind + ': own prepare must not cause an extra server read');
    if (kind === 'drive') {
      assert.deepEqual(driveCalls, [['Home', 'Pool', 'Pool drive', 'ev-drive_dropoff', 'init_ev-drive_dropoff']]);
      assert.equal(threadCalls.length, 0);
    } else if (kind === 'session') {
      assert.deepEqual(sessionCalls, ['sk-violin']);
      assert.equal(threadCalls.length, 0);
    } else {
      assert.deepEqual(modalCalls, ['modal-music']);
      assert.equal(threadCalls.length, 0, 'event tap must open modal, not chat');
    }

    // Tapping AFTER My Day finishes loading calls the right function with right args immediately.
    driveCalls = []; sessionCalls = []; modalCalls = []; threadCalls = []; openedInApp = [];
    rowByTitle('Pool drive').querySelector('.pwa-row-main').click();
    assert.deepEqual(driveCalls, [['Home', 'Pool', 'Pool drive', 'ev-drive_dropoff', 'init_ev-drive_dropoff']]);
    rowByTitle('Violin').querySelector('.pwa-row-main').click();
    assert.deepEqual(sessionCalls, ['sk-violin']);
    rowByTitle('Music rehearsal').querySelector('.pwa-row-main').click();
    assert.deepEqual(modalCalls, ['modal-music']);
    assert.equal(threadCalls.length, 0);
    rowByTitle('Club ride').querySelector('.pwa-row-main').click();
    assert.deepEqual(threadCalls, [['ev-ride_pickup', 'Club ride', '2026-12-08T16:00:00']]);
    undo();
  }

  // Event with NO My Day row falls back to openEventThread.
  modalCalls = []; threadCalls = []; openedInApp = [];
  d.getElementById('myday-content').innerHTML = '<section class="pwa-brief-schedule" data-date="2026-12-08"><div class="pwa-brief-day"></div></section>';
  w.pwaBriefSelectDate = async () => true;
  w.fetch = async () => ({ ok: true, json: async () => ({ days: [{ date: '2026-12-08', rows: [
    { kind: 'event', start: '2026-12-08T13:00:00', end: '2026-12-08T14:00:00', all_day: false, title: 'Solo event', place: '', meta: '', event_id: 'ev-solo', leg_id: null, time_label: '', state: '', ref: null, names: [] },
  ] }] }) });
  let undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  rowByTitle('Solo event').querySelector('.pwa-row-main').click();
  assert.deepEqual(threadCalls, [['ev-solo', 'Solo event', '2026-12-08T14:00:00']]);
  assert.equal(modalCalls.length, 0);
  undo();

  // If card is gone or person changed while waiting on a tap, do nothing.
  for (const cancel of ['restored', 'person']) {
    driveCalls = []; openedInApp = [];
    d.getElementById('myday-content').innerHTML = '';
    w.selectedMemberId = 'avery';
    let resolveMyDay;
    w.pwaBriefSelectDate = () => new Promise(r => { resolveMyDay = r; });
    w.fetch = async () => ({ ok: true, json: async () => ({ days: [{ date: '2026-12-08', rows: [todayRows[0]] }] }) });
    undo = w.PwaCards.summary('day', host, { date: 'today' });
    await settle();
    rowByTitle('Pool drive').querySelector('.pwa-row-main').click();
    if (cancel === 'restored') undo();
    else w.selectedMemberId = 'jordan';
    d.getElementById('myday-content').innerHTML = myDayHtmlToday;
    resolveMyDay(true);
    await settle();
    assert.equal(driveCalls.length, 0, cancel + ': must not open drive');
    assert.equal(openedInApp.length, 0, cancel + ': must not open My Day');
    undo();
    w.selectedMemberId = 'avery';
  }
"""
        self._run_day_summary_probe(body, 'cold tap before and after myday load passed')

    def test_day_summary_other_date_taps_and_inert_rows(self):
        body = r"""
  let driveCalls = [], sessionCalls = [], modalCalls = [], threadCalls = [], openedInApp = [];
  let selectDates = [];
  w.openActionSheet = (...args) => driveCalls.push(args);
  w.openSessionSheet = key => sessionCalls.push(key);
  w.openEventModal = key => modalCalls.push(key);
  w.openEventThread = (...args) => threadCalls.push(args);
  w.PwaHome = { openCardInApp: (card, params) => openedInApp.push([card, params]) };
  w.eval(`var practiceWindows = [];`);

  // #myday-content currently shows TODAY (2026-12-08) with a colliding base event id.
  d.getElementById('myday-content').innerHTML = `<section class="pwa-brief-schedule" data-date="2026-12-08"><div class="pwa-brief-day">
    <div data-kind="event" data-event-id="ev-swim" data-start="2026-12-08T15:00:00" data-primary="openEventModal('stale-today-modal')"></div>
  </div></section>`;

  let resolveThu;
  w.pwaBriefSelectDate = (dateStr, opts) => {
    selectDates.push(dateStr);
    return new Promise(r => { resolveThu = r; });
  };
  w.fetch = async url => {
    assert.equal(String(url), 'ingress/api/members/avery/days?start=2026-12-10&end=2026-12-10');
    return { ok: true, json: async () => ({ days: [{ date: '2026-12-10', rows: [
      { kind: 'drive', start: '2026-12-10T09:00:00', end: '2026-12-10T09:20:00', all_day: false, title: 'Thu drive', place: 'Pool', meta: 'Driving', event_id: 'ev-thu-d', leg_id: 'ev-thu-d', time_label: 'Leave at 9:00 AM', state: '', ref: null, names: [] },
      { kind: 'event', start: '2026-12-10T15:00:00', end: '2026-12-10T16:00:00', all_day: false, title: 'Thu swim', place: 'Pool', meta: '', event_id: 'ev-swim', leg_id: null, time_label: '', state: '', ref: null, names: [] },
      { kind: 'session', start: '2026-12-10T17:00:00', end: '2026-12-10T17:30:00', all_day: false, title: 'Thu guitar', place: '', meta: 'Chords', event_id: 'w-thu', leg_id: null, time_label: '', state: '', ref: { type: 'program', id: 'prog-thu' }, names: [] },
      { kind: 'routine', start: '2026-12-10T08:00:00', end: null, all_day: false, title: 'Thu routine', place: '', meta: '', event_id: null, leg_id: null, time_label: '', state: '', ref: { type: 'routine', id: 'rt-thu' }, names: [] },
    ] }] }) };
  };

  const rowByTitle = t => [...host.querySelectorAll('.pwa-agenda-row')].find(el => el.textContent.includes(t));
  let undo = w.PwaCards.summary('day', host, { date: '2026-12-10' });
  await settle();
  assert.deepEqual(selectDates, ['2026-12-10']);

  // Routine on another day must stay inert, not a button.
  assert.equal(rowByTitle('Thu routine').querySelector('button, [onclick]'), null, 'routine on another day must be inert');

  // Tap Thursday event before Thursday My Day loads: must wait and NOT fire stale today modal.
  rowByTitle('Thu swim').querySelector('.pwa-row-main').click();
  assert.equal(modalCalls.length, 0);

  d.getElementById('myday-content').innerHTML = `<section class="pwa-brief-schedule" data-date="2026-12-10"><div class="pwa-brief-day">
    <div data-kind="drive" data-event-id="ev-thu-d" data-leg-id="init_ev-thu-d" data-start="2026-12-10T09:00:00" data-state="upcoming" data-primary="openActionSheet('Home','Pool','Thu drive','ev-thu-d','init_ev-thu-d')"></div>
    <div data-kind="event" data-event-id="ev-swim_pickup" data-start="2026-12-10T15:00:00" data-primary="openEventModal('modal-thu-swim')"></div>
    <div data-kind="session" data-myday-program="prog-thu" data-event-id="w-thu" data-start="2026-12-10T17:00:00" data-primary="openSessionSheet('sk-thu')"></div>
  </div></section>`;
  resolveThu(true);
  await settle();
  assert.deepEqual(modalCalls, ['modal-thu-swim']);
  assert.equal(threadCalls.length, 0);

  rowByTitle('Thu drive').querySelector('.pwa-row-main').click();
  assert.deepEqual(driveCalls, [['Home', 'Pool', 'Thu drive', 'ev-thu-d', 'init_ev-thu-d']]);
  rowByTitle('Thu guitar').querySelector('.pwa-row-main').click();
  assert.deepEqual(sessionCalls, ['sk-thu']);
  undo();

  // Private session (ref: null) and completed drive must have no buttons.
  w.pwaBriefSelectDate = async () => true;
  w.fetch = async () => ({ ok: true, json: async () => ({ days: [{ date: '2026-12-10', rows: [
    { kind: 'session', start: '2026-12-10T18:00:00', end: '2026-12-10T18:30:00', all_day: false, title: 'Private practice', place: '', meta: '', event_id: null, leg_id: null, time_label: '', state: '', ref: null, names: [] },
    { kind: 'drive', start: '2026-12-10T19:00:00', end: '2026-12-10T19:20:00', all_day: false, title: 'Finished drive', place: 'Gym', meta: 'Driving', event_id: 'ev-done', leg_id: 'ev-done', time_label: 'Leave at 7:00 PM', state: 'completed', ref: null, names: [] },
  ] }] }) });
  undo = w.PwaCards.summary('day', host, { date: '2026-12-10' });
  await settle();
  assert.equal(rowByTitle('Private practice').querySelector('button, [onclick]'), null, 'private session must have no button');
  assert.equal(rowByTitle('Finished drive').querySelector('button, [onclick]'), null, 'completed drive must have no button');
  undo();
"""
        self._run_day_summary_probe(body, 'other date taps and inert rows passed')

    def test_day_summary_failed_myday_and_unknown_task_open_myday(self):
        body = r"""
  let taskCalls = [], openedInApp = [], emptyEvents = 0;
  w.openKidTaskDetail = id => taskCalls.push(id);
  w.PwaHome = { openCardInApp: (card, params) => openedInApp.push([card, params]) };
  w.eval(`var practiceWindows = []; var pwaSchoolTasks = { 'task-known': { id: 'task-known', title: 'Known sheet' } };`);
  host.addEventListener('pwa-card-empty', () => emptyEvents++);

  const rowByTitle = t => [...host.querySelectorAll('.pwa-agenda-row')].find(el => el.textContent.includes(t));

  // Both rejected promise and false result from pwaBriefSelectDate: server rows still render, taps open My Day.
  for (const mode of ['reject', 'false']) {
    openedInApp = []; taskCalls = []; emptyEvents = 0;
    d.getElementById('myday-content').innerHTML = '';
    w.pwaBriefSelectDate = () => mode === 'reject' ? Promise.reject(new Error('myday failed')) : Promise.resolve(false);
    w.fetch = async () => ({ ok: true, json: async () => ({ days: [{ date: '2026-12-10', rows: [
      { kind: 'drive', start: '2026-12-10T10:00:00', end: '2026-12-10T10:20:00', all_day: false, title: 'Pool drive', place: 'Pool', meta: 'Driving', event_id: 'ev-d', leg_id: 'ev-d', time_label: 'Leave at 10:00 AM', state: '', ref: null, names: [] },
      { kind: 'session', start: '2026-12-10T11:00:00', end: '2026-12-10T11:30:00', all_day: false, title: 'Piano', place: '', meta: '', event_id: 'w-miss', leg_id: null, time_label: '', state: '', ref: { type: 'program', id: 'prog-miss' }, names: [] },
      { kind: 'task', start: '2026-12-10T12:00:00', end: '2026-12-10T12:00:00', all_day: false, title: 'Unknown sheet', place: '', meta: '', event_id: null, leg_id: null, time_label: '', state: '', ref: { type: 'task', id: 'task-unknown' }, names: [] },
      { kind: 'task', start: '2026-12-10T13:00:00', end: '2026-12-10T13:00:00', all_day: false, title: 'Known sheet', place: '', meta: '', event_id: null, leg_id: null, time_label: '', state: '', ref: { type: 'task', id: 'task-known' }, names: [] },
    ] }] }) });

    const undo = w.PwaCards.summary('day', host, { date: '2026-12-10' });
    await settle();
    assert.equal(emptyEvents, 0, mode + ': failed My Day must not dispatch pwa-card-empty');
    assert(host.textContent.includes('Pool drive'), mode + ': server rows must still show');

    rowByTitle('Pool drive').querySelector('.pwa-row-main').click();
    assert.deepEqual(openedInApp.pop(), ['day', { date: '2026-12-10' }], mode + ': unmatched drive must open My Day');

    rowByTitle('Piano').querySelector('.pwa-row-main').click();
    assert.deepEqual(openedInApp.pop(), ['day', { date: '2026-12-10' }], mode + ': unmatched session must open My Day');

    rowByTitle('Unknown sheet').querySelector('.pwa-row-main').click();
    assert.equal(taskCalls.length, 0, mode + ': unknown task must not call openKidTaskDetail');
    assert.deepEqual(openedInApp.pop(), ['day', { date: '2026-12-10' }], mode + ': unknown task must open My Day');

    rowByTitle('Known sheet').querySelector('.pwa-row-main').click();
    assert.deepEqual(taskCalls, ['task-known'], mode + ': known task calls openKidTaskDetail');
    assert.equal(openedInApp.length, 0);
    undo();
  }
"""
        self._run_day_summary_probe(body, 'failed myday and unknown task open myday passed')

    def test_day_summary_myday_mutation_quiet_refresh(self):
        body = r"""
  nowIso = '2026-12-08T16:30:00';
  let reads = 0, version = 1, failNext = false, sawLoadingFlash = false;
  d.getElementById('myday-content').innerHTML = '';

  let resolveMyDay;
  w.pwaBriefSelectDate = () => new Promise(r => { resolveMyDay = r; });
  w.fetch = async () => {
    reads++;
    if (failNext) return { ok: false, status: 500 };
    return {
      ok: true,
      json: async () => ({
        days: [{
          date: '2026-12-08',
          rows: [
            { kind: 'drive', start: '2026-12-08T08:30:00', end: '2026-12-08T09:00:00', all_day: false, title: 'Morning dropoff', place: 'School', meta: 'Driving', event_id: 'ev-early', leg_id: 'ev-early', time_label: 'Leave at 8:30 AM', state: 'past', ref: null, names: [] },
            { kind: 'event', start: '2026-12-08T18:00:00', end: '2026-12-08T19:00:00', all_day: false, title: version === 1 ? 'Band v1' : 'Band v2', place: 'Hall', meta: '', event_id: 'ev-band', leg_id: null, time_label: '', state: '', ref: null, names: [] },
          ],
        }],
      }),
    };
  };

  const undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  assert.equal(reads, 1, 'initial mount makes 1 server read');
  assert(host.textContent.includes('Band v1'));

  // Card's own initial My Day fill + resolve must NOT trigger an extra server read.
  d.getElementById('myday-content').innerHTML = '<section class="pwa-brief-schedule" data-date="2026-12-08"><div class="pwa-brief-day"><div id="m1"></div></div></section>';
  resolveMyDay(true);
  await settle();
  assert.equal(reads, 1, 'initial My Day load must not trigger a loop/extra read');

  // Open the "earlier" section and verify it stays open across a quiet repaint.
  const earlierBtn = host.querySelector('.ah-day-earlier');
  earlierBtn.click();
  assert.equal(earlierBtn.getAttribute('aria-expanded'), 'true');
  assert.equal(host.querySelector('.ah-day-earlier-list').hidden, false);

  // Watch host for any "Loading" flash during quiet refresh.
  const flashObserver = new w.MutationObserver(() => {
    if (host.textContent.includes('Loading your day')) sawLoadingFlash = true;
  });
  flashObserver.observe(host, { childList: true, subtree: true, characterData: true });

  // Multiple synchronous mutations in #myday-content coalesce to exactly ONE more server read.
  version = 2;
  const dayNode = d.querySelector('#myday-content .pwa-brief-day');
  dayNode.append(d.createElement('span'));
  dayNode.append(d.createElement('span'));
  await settle();
  assert.equal(reads, 2, 'My Day change must cause exactly one more server read');
  assert.equal(sawLoadingFlash, false, 'quiet refresh must not flash Loading');
  assert(host.textContent.includes('Band v2'), 'quiet refresh must paint fresh rows');
  assert.equal(host.querySelector('.ah-day-earlier').getAttribute('aria-expanded'), 'true', 'earlier section must stay open');
  assert.equal(host.querySelector('.ah-day-earlier-list').hidden, false, 'earlier list must stay visible');

  // A failed quiet read keeps the currently shown rows (never replaces them with an error).
  failNext = true;
  dayNode.append(d.createElement('span'));
  await settle();
  assert.equal(reads, 3, 'failed quiet read was attempted');
  assert(host.textContent.includes('Band v2'), 'failed quiet read must keep existing rows');
  assert(!host.textContent.includes('Could not load'), 'failed quiet read must not show error screen');
  assert.equal(host.querySelector('.ah-day-earlier-list').hidden, false);

  // Restoring disconnects the observer so later My Day changes cause zero reads.
  flashObserver.disconnect();
  undo();
  failNext = false;
  dayNode.append(d.createElement('span'));
  await settle();
  assert.equal(reads, 3, 'restored card must disconnect its observer');
"""
        self._run_day_summary_probe(body, 'myday mutation quiet refresh passed')

    def test_day_summary_failed_quiet_read_before_first_rows_shows_error(self):
        body = r"""
  let reads = 0;
  d.getElementById('myday-content').innerHTML = '';
  w.pwaBriefSelectDate = async () => true;
  // The first read hangs; the quiet read that overtakes it fails.
  w.fetch = () => (++reads === 1 ? new Promise(() => {}) : Promise.resolve({ ok: false, status: 500 }));
  const undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  assert(host.textContent.includes('Loading your day'));
  d.getElementById('myday-content').append(d.createElement('span'));
  await settle();
  assert.equal(reads, 2, 'My Day change starts the quiet read');
  assert(host.textContent.includes('Could not load your day.'), 'must not stay on Loading');
  assert(host.textContent.includes('Try again'));
  undo();
"""
        self._run_day_summary_probe(body, 'failed overtaking quiet read passed')

    def test_waiting_day_tap_follows_the_row_across_a_quiet_read(self):
        body = r"""
  const day = '2026-12-08';
  d.getElementById('myday-content').innerHTML = '';
  const event = (id, title, hour) => ({
    kind: 'event', event_id: id, title, start: day + 'T' + hour + ':00:00',
  });
  const dentist = event('dentist', 'Juniper dentist', 15);
  const choir = event('choir', 'Harbor choir', 13);
  const later = [event('band', 'Band', 16), event('art', 'Art', 17), event('run', 'Run', 18)];
  const drive = { ...event('practice', 'Practice ride', 14), kind: 'drive', leg_id: 'practice_pickup' };
  let rows, resolveMyDay;
  const opened = [];
  w.openEventThread = id => opened.push(id);
  w.PwaHome = { openCardInApp: () => opened.push('myday') };
  w.pwaBriefSelectDate = () => new Promise(resolve => { resolveMyDay = resolve; });
  w.fetch = async () => ({ ok: true, json: async () => ({ days: [{ date: day, rows }] }) });

  const rowByTitle = title => [...host.querySelectorAll('.pwa-agenda-row')]
    .find(row => row.textContent.includes(title));
  const scenarios = [
    { before: [choir, dentist, ...later], after: [event('shop', 'Art shop', 12), choir, dentist, ...later],
      title: dentist.title, opens: ['dentist'] },
    { before: [choir, dentist], after: [choir], title: dentist.title, opens: [] },
    { before: [choir, drive], after: [choir, { ...drive, state: 'done' }], title: drive.title, opens: [] },
  ];
  for (const { before, after, title, opens } of scenarios) {
    opened.length = 0;
    rows = before;
    const undo = w.PwaCards.summary('day', host, { date: 'today' });
    await settle();
    const original = rowByTitle(title);
    original.querySelector('.pwa-row-main').click();
    assert.equal(original.getAttribute('aria-busy'), 'true');

    rows = after;
    host.querySelector('.ah-summary-day').dispatchEvent(new w.CustomEvent('pwa-day-refresh'));
    await settle();
    const replacement = rowByTitle(title);
    const busy = [...host.querySelectorAll('[aria-busy="true"]')];
    const more = host.querySelector('[data-ah-more]');
    more?.focus();
    resolveMyDay(true);
    await settle();

    assert.deepEqual(opened, opens, 'a waiting tap can only open the original interactive row');
    assert(!original.hasAttribute('aria-busy'), 'the old node clears its busy state');
    assert.deepEqual(busy, opens.length ? [replacement] : [], 'busy follows only the interactive row');
    assert.equal(host.querySelector('[aria-busy]'), null, 'the new node clears its busy state');
    if (more) {
      assert.equal(host.querySelector('[data-ah-more]'), more, 'in-place repaint reuses More');
      assert.equal(d.activeElement, more, 'More keeps keyboard focus');
    }
    undo();
  }
"""
        self._run_day_summary_probe(body, 'waiting day tap survived quiet reads')

    def test_waiting_day_tap_still_runs_when_pushed_under_more(self):
        body = r"""
  const day = '2026-12-08';
  d.getElementById('myday-content').innerHTML = '';
  const event = (id, title, hour) => ({
    kind: 'event', event_id: id, title, start: day + 'T' + String(hour).padStart(2, '0') + ':00:00',
  });
  const target = event('piano', 'Maple piano', 16);
  let rows = [event('a', 'Choir', 13), event('b', 'Art', 14), event('c', 'Run', 15), target];
  let resolveMyDay;
  const opened = [];
  w.openEventThread = id => opened.push(id);
  w.PwaHome = { openCardInApp: () => opened.push('myday') };
  w.pwaBriefSelectDate = () => new Promise(resolve => { resolveMyDay = resolve; });
  w.fetch = async () => ({ ok: true, json: async () => ({ days: [{ date: day, rows }] }) });

  const undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  const original = [...host.querySelectorAll('.pwa-agenda-row')]
    .find(row => row.textContent.includes(target.title));
  assert(original, 'fourth row must be drawn initially');
  original.querySelector('.pwa-row-main').click();
  assert.equal(original.getAttribute('aria-busy'), 'true');

  // Quiet repaint inserts an earlier event, pushing the tapped row to 5th (under "1 more").
  rows = [event('early', 'Morning walk', 12), ...rows];
  host.querySelector('.ah-summary-day').dispatchEvent(new w.CustomEvent('pwa-day-refresh'));
  await settle();
  assert(!host.textContent.includes(target.title), 'tapped row is now hidden under more');
  assert.equal(host.querySelector('[data-ah-more]')?.textContent, '1 more');
  assert.equal(host.querySelector('[aria-busy="true"]'), null, 'hidden row clears busy attribute');

  resolveMyDay(true);
  await settle();
  assert.deepEqual(opened, ['piano'], 'waiting tap must still run even after being pushed under more');
  undo();
"""
        self._run_day_summary_probe(body, 'waiting day tap survived push under more')

    def test_day_summary_drive_state_lateness_and_leg_matching(self):
        body = r"""
  nowIso = '2026-12-08T09:30:00';
  let driveCalls = [], openedInApp = [];
  w.openActionSheet = (...args) => driveCalls.push(args);
  w.PwaHome = { openCardInApp: (card, params) => openedInApp.push([card, params]) };
  w.eval(shellSrc.match(/function pwaDriveRow\([\s\S]*?\n\}/)[0]);
  w.formatDuration = mins => `${mins}m`;

  // Build real My Day drive rows via pwaDriveRow using real init_/route_/final_ leg ids and _dropoff/_pickup event ids.
  const origDateNow = w.Date.now;
  w.Date.now = () => new Date(nowIso).getTime();
  function realMyDayDrives({ includeDropoff = true, dropoffCompleted = true, studioActive = true, studioLate = 12 } = {}) {
    const parts = [];
    if (includeDropoff) {
      parts.push(w.pwaDriveRow({
        timeStr: '9:45 AM', title: 'Drive to Tidal Pool', mins: 15, delayMins: 0,
        actionArgs: "'Home','Tidal Pool','Drive to Tidal Pool','ev-swim_dropoff','init_ev-swim_dropoff'",
        colorTheme: 'blue', subtitleHtml: '', legId: 'init_ev-swim_dropoff',
        isPast: false, lateMins: 0, isCompleted: dropoffCompleted, isInProgress: false,
        start: '2026-12-08T09:45:00', end: '2026-12-08T10:00:00',
        eventId: 'ev-swim_dropoff', location: 'Tidal Pool', eventKey: '',
      }));
      // Outgoing return-home final_ leg for the same _dropoff event must not mask the completed incoming dropoff leg.
      parts.push(w.pwaDriveRow({
        timeStr: '10:35 AM', title: 'Drive Home', mins: 15, delayMins: 0,
        actionArgs: "'Tidal Pool','Home','Drive Home','ev-swim_dropoff','final_ev-swim_dropoff'",
        colorTheme: 'green', subtitleHtml: '', legId: 'final_ev-swim_dropoff',
        isPast: false, lateMins: 0, isCompleted: false, isInProgress: false,
        start: '2026-12-08T10:20:00', end: '2026-12-08T10:35:00',
        eventId: 'ev-swim_dropoff', location: 'Home', eventKey: '',
      }));
    }
    // Active + late route_ leg whose clock end is already past (9:20 < 9:30): must stay upcoming as Driving + Arriving 12m late.
    parts.push(w.pwaDriveRow({
      timeStr: '9:00 AM', title: 'Drive to Lantern Studio', mins: 20, delayMins: 0,
      actionArgs: "'Tidal Pool','Lantern Studio','Drive to Lantern Studio','ev-craft','route_ev-prev_ev-craft'",
      colorTheme: 'blue', subtitleHtml: '', legId: 'route_ev-prev_ev-craft',
      isPast: true, lateMins: studioLate, isCompleted: false, isInProgress: studioActive,
      start: '2026-12-08T09:00:00', end: '2026-12-08T09:20:00',
      eventId: 'ev-craft', location: 'Lantern Studio', eventKey: '',
    }));
    // Upcoming pickup leg for the same base event ev-swim.
    parts.push(w.pwaDriveRow({
      timeStr: '11:15 AM', title: 'Drive to Tidal Pool', mins: 15, delayMins: 0,
      actionArgs: "'Home','Tidal Pool','Drive to Tidal Pool','ev-swim_pickup','init_ev-swim_pickup'",
      colorTheme: 'blue', subtitleHtml: '', legId: 'init_ev-swim_pickup',
      isPast: false, lateMins: 0, isCompleted: false, isInProgress: false,
      start: '2026-12-08T11:15:00', end: '2026-12-08T11:30:00',
      eventId: 'ev-swim_pickup', location: 'Tidal Pool', eventKey: '',
    }));
    return `<section class="pwa-brief-schedule" data-date="2026-12-08"><div class="pwa-brief-day">${parts.join('')}</div></section>`;
  }

  // Server sends NO drive state or lateness, by design.
  const serverDriveRows = [
    { kind: 'drive', start: '2026-12-08T09:00:00', end: '2026-12-08T09:20:00', all_day: false, title: 'Lantern Studio', place: 'Lantern Studio', meta: 'Driving', event_id: 'ev-craft', leg_id: 'ev-craft', time_label: 'Leave at 9:00 AM', state: '', ref: null, names: [] },
    { kind: 'drive', start: '2026-12-08T10:00:00', end: '2026-12-08T10:20:00', all_day: false, title: 'Swim drop-off', place: 'Tidal Pool', meta: 'Driving', event_id: 'ev-swim', leg_id: 'ev-swim_dropoff', time_label: 'Leave at 9:45 AM', state: '', ref: null, names: [] },
    { kind: 'drive', start: '2026-12-08T11:30:00', end: '2026-12-08T11:50:00', all_day: false, title: 'Swim pickup', place: 'Tidal Pool', meta: 'Driving', event_id: 'ev-swim', leg_id: 'ev-swim_pickup', time_label: 'Leave at 11:15 AM', state: '', ref: null, names: [] },
  ];
  const rowByTitle = t => [...host.querySelectorAll('.pwa-agenda-row')].find(el => el.textContent.includes(t));

  // 1. Warm My Day: finished drop-off with upcoming pickup, plus active & late drive.
  d.getElementById('myday-content').innerHTML = realMyDayDrives();
  w.pwaBriefSelectDate = async () => true;
  w.fetch = async () => ({ ok: true, json: async () => ({ days: [{ date: '2026-12-08', rows: serverDriveRows }] }) });
  let undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();

  const earlierList = host.querySelector('.ah-day-earlier-list');
  const upcomingList = host.querySelector('.ah-day-upcoming');
  assert(earlierList, 'finished drive must create earlier section even before its clock end');
  const dropoffRow = [...earlierList.querySelectorAll('.pwa-agenda-row')].find(el => el.textContent.includes('Swim drop-off'));
  assert(dropoffRow, 'finished drop-off must sit with the earlier rows');
  assert.equal(dropoffRow.dataset.state, 'completed');
  assert.equal(dropoffRow.querySelector('time small').textContent, 'Completed', 'finished drive must show Completed: ' + dropoffRow.textContent);
  assert.equal(dropoffRow.querySelector('button, .pwa-row-main, [onclick]'), null, 'finished drive must not be a button');
  // Even clicking the finished row must never open the pickup's sheet.
  dropoffRow.click();
  assert.equal(driveCalls.length, 0, 'tapping finished drop-off must never open pickup sheet');

  const craftRow = [...upcomingList.querySelectorAll('.pwa-agenda-row')].find(el => el.textContent.includes('Lantern Studio'));
  assert(craftRow, 'active drive must stay in upcoming rows');
  assert.equal(craftRow.dataset.state, 'active');
  assert.equal(craftRow.querySelector('time small').textContent, 'Driving', 'active drive must show Driving: ' + craftRow.textContent);
  assert(craftRow.textContent.includes('Arriving 12m late'), 'late drive must show Arriving 12m late: ' + craftRow.textContent);
  craftRow.querySelector('.pwa-row-main').click();
  assert.deepEqual(driveCalls.pop(), ['Tidal Pool', 'Lantern Studio', 'Drive to Lantern Studio', 'ev-craft', 'route_ev-prev_ev-craft']);

  const pickupRow = [...upcomingList.querySelectorAll('.pwa-agenda-row')].find(el => el.textContent.includes('Swim pickup'));
  assert(pickupRow, 'upcoming pickup must sit in upcoming rows');
  pickupRow.querySelector('.pwa-row-main').click();
  assert.deepEqual(driveCalls.pop(), ['Home', 'Tidal Pool', 'Drive to Tidal Pool', 'ev-swim_pickup', 'init_ev-swim_pickup']);
  undo();

  // 2. Missing drop-off leg with pickup still present: drop-off must NEVER open pickup's sheet; opens full My Day instead.
  driveCalls = []; openedInApp = [];
  d.getElementById('myday-content').innerHTML = realMyDayDrives({ includeDropoff: false });
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  const missingDropoff = rowByTitle('Swim drop-off');
  assert(missingDropoff.querySelector('.pwa-row-main'), 'unmatched drive row stays tappable to open My Day');
  missingDropoff.querySelector('.pwa-row-main').click();
  assert.equal(driveCalls.length, 0, 'missing drop-off leg must NEVER open pickup sheet');
  assert.deepEqual(openedInApp.pop(), ['day', { date: '2026-12-08' }], 'missing leg must open full My Day');
  undo();

  // 3. Base event id fallback still works ONLY when row has no leg_id.
  driveCalls = []; openedInApp = [];
  d.getElementById('myday-content').innerHTML = realMyDayDrives({ includeDropoff: false });
  w.fetch = async () => ({ ok: true, json: async () => ({ days: [{ date: '2026-12-08', rows: [
    { kind: 'drive', start: '2026-12-08T11:30:00', end: '2026-12-08T11:50:00', all_day: false, title: 'Swim base-only', place: 'Tidal Pool', meta: 'Driving', event_id: 'ev-swim', leg_id: null, time_label: 'Leave at 11:15 AM', state: '', ref: null, names: [] },
  ] }] }) });
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  rowByTitle('Swim base-only').querySelector('.pwa-row-main').click();
  assert.deepEqual(driveCalls.pop(), ['Home', 'Tidal Pool', 'Drive to Tidal Pool', 'ev-swim_pickup', 'init_ev-swim_pickup']);
  undo();

  // 4. My Day arriving late (after first paint): updates rows in place without a jump or extra server read.
  driveCalls = []; openedInApp = [];
  let serverReads = 0, resolveMyDay;
  d.getElementById('myday-content').innerHTML = '';
  w.pwaBriefSelectDate = () => new Promise(r => { resolveMyDay = r; });
  w.fetch = async () => {
    serverReads++;
    return { ok: true, json: async () => ({ days: [{ date: '2026-12-08', rows: serverDriveRows }] }) };
  };
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  assert.equal(serverReads, 1);
  // Before My Day arrives: craft is in earlier (9:20 < 9:30), drop-off & pickup are upcoming.
  const pickupElBefore = rowByTitle('Swim pickup');
  const headElBefore = host.querySelector('.ah-summary-head');
  assert.notEqual(rowByTitle('Swim drop-off').querySelector('time small').textContent, 'Completed');
  assert.notEqual(rowByTitle('Lantern Studio').querySelector('time small').textContent, 'Driving');
  assert(!rowByTitle('Lantern Studio').textContent.includes('Arriving 12m late'));

  // Now My Day arrives late.
  d.getElementById('myday-content').innerHTML = realMyDayDrives();
  resolveMyDay(true);
  await settle();
  assert.equal(serverReads, 1, 'late My Day arrival must update in place without extra server fetch');
  assert.strictEqual(host.querySelector('.ah-summary-head'), headElBefore, 'heading must update in place without tearing down card');
  assert.strictEqual(rowByTitle('Swim pickup'), pickupElBefore, 'unchanged upcoming row must stay the same DOM node');
  const lateDropoff = [...host.querySelectorAll('.ah-day-earlier-list .pwa-agenda-row')].find(el => el.textContent.includes('Swim drop-off'));
  assert(lateDropoff, 'completed drop-off must move to earlier after My Day arrives');
  assert.equal(lateDropoff.querySelector('time small').textContent, 'Completed');
  assert.equal(lateDropoff.querySelector('button, .pwa-row-main'), null, 'completed drop-off must stop being a button');
  const lateCraft = [...host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row')].find(el => el.textContent.includes('Lantern Studio'));
  assert(lateCraft, 'active drive must move to upcoming after My Day arrives');
  assert.equal(lateCraft.querySelector('time small').textContent, 'Driving');
  assert(lateCraft.textContent.includes('Arriving 12m late'));
  assert(lateCraft.querySelector('.pwa-row-main'));
  undo();
  w.Date.now = origDateNow;
"""
        self._run_day_summary_probe(body, 'drive state lateness and leg matching passed')

    def test_day_summary_slow_myday_tap_timeout_and_aria_busy(self):
        body = r"""
  const styleEl = d.createElement('style');
  styleEl.textContent = fs.readFileSync(staticDir + '/pwa_shell.css', 'utf8');
  d.head.append(styleEl);

  let threadCalls = [], openedInApp = [], driveCalls = [];
  w.openEventThread = (...args) => threadCalls.push(args);
  w.openActionSheet = (...args) => driveCalls.push(args);
  w.PwaHome = { openCardInApp: (card, params) => openedInApp.push([card, params]) };

  const timers = [];
  let nextTimerId = 1, clearedIds = [];
  const origSetTimeout = w.setTimeout, origClearTimeout = w.clearTimeout;
  w.setTimeout = (fn, ms) => { const id = nextTimerId++; timers.push({ id, fn, ms, cleared: false }); return id; };
  w.clearTimeout = id => { clearedIds.push(id); const t = timers.find(x => x.id === id); if (t) t.cleared = true; };

  // My Day read that NEVER ends.
  d.getElementById('myday-content').innerHTML = '';
  w.pwaBriefSelectDate = () => new Promise(() => {});
  w.fetch = async () => ({
    ok: true,
    json: async () => ({
      days: [{
        date: '2026-12-08',
        rows: [
          { kind: 'event', start: '2026-12-08T13:00:00', end: '2026-12-08T14:00:00', all_day: false, title: 'Harbor choir', place: 'Hall', meta: '', event_id: 'ev-choir', leg_id: null, time_label: '', state: '', ref: null, names: [] },
          { kind: 'drive', start: '2026-12-08T15:00:00', end: '2026-12-08T15:20:00', all_day: false, title: 'Harbor drive', place: 'Hall', meta: 'Driving', event_id: 'ev-choir', leg_id: 'ev-choir', time_label: 'Leave at 2:45 PM', state: '', ref: null, names: [] },
        ],
      }],
    }),
  });

  const rowByTitle = t => [...host.querySelectorAll('.pwa-agenda-row')].find(el => el.textContent.includes(t));
  let undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();

  // 1. Tap event while My Day never ends: aria-busy="true" at once, capped at 1500ms, then opens event thread.
  const evRow = rowByTitle('Harbor choir');
  evRow.querySelector('.pwa-row-main').click();
  assert.equal(evRow.getAttribute('aria-busy'), 'true', 'tapped row must be marked aria-busy=true immediately');
  assert.equal(w.getComputedStyle(evRow).cursor, 'progress', 'busy row must carry quiet visual styling');
  assert.equal(threadCalls.length + openedInApp.length, 0, 'must wait before cap expires');
  assert.equal(timers.length, 1, 'must schedule cap timer');
  assert.equal(timers[0].ms, 1500, 'cap wait must be 1500ms');

  // Second tap while busy is ignored.
  rowByTitle('Harbor drive').querySelector('.pwa-row-main').click();
  assert.equal(timers.length, 1, 'second tap during wait must not schedule another timer');

  // Fire the 1.5 s cap: clears aria-busy and runs event fallback (openEventThread).
  timers[0].fn();
  assert.equal(evRow.hasAttribute('aria-busy'), false, 'aria-busy must clear after cap fires');
  assert.deepEqual(threadCalls, [['ev-choir', 'Harbor choir', '2026-12-08T14:00:00']], 'event fallback opens thread');
  assert.equal(openedInApp.length, 0);

  // 2. Tap drive while My Day still never ends: aria-busy="true" at once, capped at 1500ms, then opens full My Day.
  const drRow = rowByTitle('Harbor drive');
  drRow.querySelector('.pwa-row-main').click();
  assert.equal(drRow.getAttribute('aria-busy'), 'true');
  assert.equal(timers.length, 2);
  assert.equal(timers[1].ms, 1500);
  timers[1].fn();
  assert.equal(drRow.hasAttribute('aria-busy'), false);
  assert.deepEqual(openedInApp, [['day', { date: '2026-12-08' }]], 'drive fallback opens full My Day');
  undo();

  // 3. When My Day resolves before 1.5 s, timer is cleared and aria-busy is cleared.
  let resolveFast;
  timers.length = 0; clearedIds.length = 0; driveCalls = [];
  w.pwaBriefSelectDate = () => new Promise(r => { resolveFast = r; });
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  const fastRow = rowByTitle('Harbor drive');
  fastRow.querySelector('.pwa-row-main').click();
  assert.equal(fastRow.getAttribute('aria-busy'), 'true');
  assert.equal(timers.length, 1);
  d.getElementById('myday-content').innerHTML = `<section class="pwa-brief-schedule" data-date="2026-12-08"><div class="pwa-brief-day">
    <div data-kind="drive" data-event-id="ev-choir" data-leg-id="init_ev-choir" data-start="2026-12-08T14:45:00" data-state="upcoming" data-primary="openActionSheet('Home','Hall','Harbor drive','ev-choir','init_ev-choir')"></div>
  </div></section>`;
  resolveFast(true);
  await settle();
  assert.equal(fastRow.hasAttribute('aria-busy'), false, 'aria-busy must clear when My Day resolves');
  assert(clearedIds.includes(timers[0].id), 'timer must be cleared when My Day resolves early');
  assert.deepEqual(driveCalls, [['Home', 'Hall', 'Harbor drive', 'ev-choir', 'init_ev-choir']]);
  undo();

  w.setTimeout = origSetTimeout;
  w.clearTimeout = origClearTimeout;
"""
        self._run_day_summary_probe(body, 'slow myday tap timeout and aria-busy passed')

    def test_chores_after_other_member_failed_read(self):
        template = (ROOT / 'templates/app.html').read_text(encoding='utf-8')
        chores_fns = '\n'.join(function_body(template, name) for name in (
            'fetchChores', 'choresMine', 'choresAvailable', 'choresToCheck'))
        prefix = SUMMARY_HARNESS[:SUMMARY_HARNESS.index('  // All 4 cards')]
        body = r"""
  w.eval(`var rewardsData = [], redemptionsData = [], pwaHouseBalances = [], membersData = [{id:'avery',name:'Avery'},{id:'jordan',name:'Jordan'}];`);
  w.renderChores = () => {}; w.updateChoresBadge = () => {};
  w.pwaRefreshOverview = () => {}; w.pwaRenderHousehold = () => {};
  w.eval(__CHORES_FNS__);

  // 1. Member A (avery) loads chores successfully.
  w.selectedMemberId = 'avery';
  w.pwaChoresOwner = null;
  w.choresData = [];
  w.fetch = async url => String(url).endsWith('/chores')
    ? { ok: true, json: async () => [{ id: 'c1', title: 'Sweep porch', state: 'open', points: 5 }] }
    : { ok: true, json: async () => [] };
  assert.equal(await w.fetchChores(), true);
  assert.equal(w.pwaChoresOwner, 'avery');
  assert.equal(w.choresData.length, 1);

  // 2. Switch to Member B (jordan), and B's read fails: list is cleared AND pwaChoresOwner must become null.
  w.selectedMemberId = 'jordan';
  w.fetch = async url => String(url).endsWith('/chores')
    ? { ok: false, status: 500 }
    : { ok: true, json: async () => [] };
  assert.equal(await w.fetchChores(), false);
  assert.equal(w.choresData.length, 0, 'list cleared for new owner');
  assert.equal(w.pwaChoresOwner, null, 'clearing list for new owner must reset pwaChoresOwner to null');

  // 3. Switch back to Member A (avery) while A's read is still pending: NEVER show "All caught up".
  w.selectedMemberId = 'avery';
  let resolveA;
  w.fetch = url => String(url).endsWith('/chores')
    ? new Promise(r => { resolveA = r; })
    : Promise.resolve({ ok: true, json: async () => [] });
  const undo = w.PwaCards.summary('chores', host, {});
  assert(host.querySelector('[role="status"]').textContent.includes('Loading'), 'must load A instead of trusting cleared cache: ' + host.textContent);
  assert(!host.textContent.includes('All caught up'), 'must NEVER say All caught up before A read succeeds');

  // If A's read fails too, show error, still never "All caught up".
  resolveA({ ok: false, status: 503 });
  await settle();
  assert(host.textContent.includes('Could not load'), host.textContent);
  assert(!host.textContent.includes('All caught up'));

  // Retry succeeds for A with empty list: only now show "All caught up on chores.".
  const retryBtn = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
  assert(retryBtn);
  assert.equal(retryBtn.hasAttribute('data-ah-more'), false, 'Try again must never have data-ah-more');
  w.fetch = async () => ({ ok: true, json: async () => [] });
  retryBtn.click();
  await settle();
  assert(host.textContent.includes('All caught up on chores.'), host.textContent);
  assert.equal(w.pwaChoresOwner, 'avery');
  undo();

  dom.window.close();
  console.log('chores after other member failed read passed');
}
run().catch(err => { console.error(err); process.exitCode = 1; });
"""
        with tempfile.TemporaryDirectory(prefix='chores_owner_') as scratch:
            script = Path(scratch, 'chores_owner.js')
            script.write_text(prefix + body.replace('__CHORES_FNS__', json.dumps(chores_fns)), encoding='utf-8')
            result = subprocess.run(['node', str(script), str(ROOT / 'static')],
                                    cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('chores after other member failed read passed', result.stdout)

    def test_unavailable_day_and_data_ah_more_contracts(self):
        body = r"""
  w.openEventThread = () => {};
  w.pwaBriefSelectDate = async () => true;
  const ev = (date, title, hour = 15) => ({
    kind: 'event', start: `${date}T${String(hour).padStart(2, '0')}:00:00`,
    end: `${date}T${String(hour + 1).padStart(2, '0')}:00:00`, all_day: false,
    title, place: 'Meadow Hall', meta: '', event_id: title, leg_id: null,
    time_label: '', state: '', ref: null, names: [],
  });

  // 1. Personal day with unavailable: true and no rows -> "Could not load" + Try again, never "Nothing scheduled".
  let calls = 0;
  w.fetch = async () => {
    calls++;
    return {
      ok: true,
      json: async () => ({ days: [{ date: '2026-12-08', rows: calls === 1 ? [] : [ev('2026-12-08', 'Recovered talk')], unavailable: calls === 1 }] }),
    };
  };
  let undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  assert(host.querySelector('[role="status"]').textContent.includes('Could not load'), host.textContent);
  assert(!host.textContent.includes('Nothing scheduled'), 'unavailable day must never say Nothing scheduled');
  let retry = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
  assert(retry, 'unavailable day must offer Try again');
  assert.equal(retry.hasAttribute('data-ah-more'), false, 'day Try again must never get data-ah-more');
  retry.click();
  await settle();
  assert(host.textContent.includes('Recovered talk'), 'Try again must reload unavailable day');
  assert(!host.textContent.includes('Could not load'));
  undo();

  // 2. Personal day with unavailable: true AND rows (>4 so Show more appears): rows shown + Could not load + Try again, Show more gets data-ah-more.
  w.fetch = async () => ({
    ok: true,
    json: async () => ({
      days: [{
        date: '2026-12-08',
        unavailable: true,
        rows: [
          ev('2026-12-08', 'Morning club', 10),
          ev('2026-12-08', 'Noon club', 12),
          ev('2026-12-08', 'Crafts', 14),
          ev('2026-12-08', 'Music', 16),
          ev('2026-12-08', 'Evening reading', 18),
        ],
      }],
    }),
  });
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  assert(host.textContent.includes('Morning club'), 'partial unavailable day must still show its rows');
  assert(host.querySelector('[role="status"]').textContent.includes('Could not load'), host.textContent);
  assert(!host.textContent.includes('Nothing scheduled'));
  const dayMore = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === '1 more');
  assert(dayMore, 'day Show more button must exist');
  assert.equal(dayMore.hasAttribute('data-ah-more'), true, 'day Show more must carry data-ah-more');
  retry = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
  assert(retry && !retry.hasAttribute('data-ah-more'), 'Try again must not carry data-ah-more');
  undo();

  // 3. Family day with unavailable: true (empty AND with rows).
  for (const withRows of [false, true]) {
    w.fetch = async () => ({
      ok: true,
      json: async () => ({
        scope: 'family',
        days: [{ date: '2026-12-08', unavailable: true, rows: withRows ? [ev('2026-12-08', 'Family picnic', 15)] : [] }],
      }),
    });
    undo = w.PwaCards.summary('day', host, { date: 'today', scope: 'family' });
    await settle();
    assert(host.querySelector('[role="status"]').textContent.includes('Could not load'), 'family unavailable: ' + host.textContent);
    assert(!host.textContent.includes('Nothing scheduled'), 'family unavailable must never say Nothing scheduled');
    if (withRows) assert(host.textContent.includes('Family picnic'), 'family unavailable with rows must keep rows');
    retry = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
    assert(retry && !retry.hasAttribute('data-ah-more'));
    undo();
  }

  // 4. Week card (personal and family) with ONE day unavailable in a range: only that day says Could not load.
  for (const scope of [undefined, 'family']) {
    let weekCalls = 0;
    w.fetch = async () => {
      weekCalls++;
      return {
        ok: true,
        json: async () => ({
          ...(scope ? { scope } : {}),
          days: [
            { date: '2026-12-08', rows: [ev('2026-12-08', 'Tue A', 10), ev('2026-12-08', 'Tue B', 12), ev('2026-12-08', 'Tue C', 14), ev('2026-12-08', 'Tue D', 16)] },
            { date: '2026-12-09', rows: [], unavailable: weekCalls === 1 },
            { date: '2026-12-10', rows: [ev('2026-12-10', 'Thu session', 15)], unavailable: true },
            { date: '2026-12-11', rows: [] },
          ],
        }),
      };
    };
    undo = w.PwaCards.summary('day', host, { date: '2026-12-08', through: '2026-12-11', ...(scope ? { scope } : {}) });
    await settle();
    const tueBlock = host.querySelector('.ah-days-block[data-date="2026-12-08"]');
    const wedBlock = host.querySelector('.ah-days-block[data-date="2026-12-09"]');
    const thuBlock = host.querySelector('.ah-days-block[data-date="2026-12-10"]');
    assert(tueBlock && !tueBlock.textContent.includes('Could not load'), 'healthy day must not say Could not load');
    const weekMore = tueBlock.querySelector('[data-ah-more]');
    assert(weekMore && weekMore.textContent.trim() === '+1 more', 'week +N more must carry data-ah-more');
    assert(wedBlock && wedBlock.textContent.includes('Could not load'), 'empty unavailable day in range must show Could not load');
    assert(!wedBlock.textContent.includes('nothing on') && !wedBlock.textContent.includes('Nothing scheduled'));
    const wedRetry = [...wedBlock.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
    assert(wedRetry && !wedRetry.hasAttribute('data-ah-more'), 'week Try again must never carry data-ah-more');
    assert(thuBlock && thuBlock.textContent.includes('Thu session') && thuBlock.textContent.includes('Could not load'),
      'unavailable day with rows in range must show both rows and Could not load');
    assert(host.textContent.includes('Fri: nothing on'), 'healthy empty day in range still shows nothing on');
    assert(!host.textContent.includes('Wed: nothing on'), 'unavailable day must not be folded into nothing on');

    // Clicking Try again reloads the range.
    wedRetry.click();
    await settle();
    assert.equal(weekCalls, 2);
    assert(host.textContent.includes('Wed: nothing on'), 'recovered day now renders normally');
    undo();
  }

  // 5. Chores Show more gets data-ah-more; Retry on chores and meal never get data-ah-more.
  w.choresData = Array.from({ length: 6 }, (_, i) => ({ id: 'c' + i, title: 'Task ' + i, state: 'open', points: 5 }));
  w.choresMine = () => [];
  w.choresToCheck = () => [];
  w.choresAvailable = () => w.choresData;
  w.pwaChoresOwner = 'avery';
  undo = w.PwaCards.summary('chores', host, {});
  const choresMore = host.querySelector('[data-ah-more]');
  assert(choresMore && choresMore.textContent.trim() === '1 more', 'chores Show more must carry data-ah-more');
  undo();

  w.fetch = async () => ({ ok: false, status: 500 });
  undo = w.PwaCards.summary('meal', host, { date: 'today' });
  await settle();
  const mealRetry = [...host.querySelectorAll('button')].find(b => b.textContent.trim() === 'Try again');
  assert(mealRetry && !mealRetry.hasAttribute('data-ah-more'), 'meal Try again must never carry data-ah-more');
  undo();
"""
        self._run_day_summary_probe(body, 'unavailable day and data-ah-more contracts passed')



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
w.eval(fs.readFileSync(process.argv[2] + '/pwa_house_ask.js','utf8'));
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
  w.openEventThread = () => {};
  const makeRow = (kind, start, end, title, place, state, extra = {}) => ({
    kind, start, end, all_day: false, title, place, meta: place, state,
    event_id: kind === 'event' || kind === 'ride' ? title : null,
    leg_id: null, time_label: '', ref: null, names: [], ...extra,
  });
  function seedDay(dateStr, rows) {
    w.fetch = async url => {
      fetchedUrls.push(String(url));
      return { ok: true, json: async () => ({ days: [{ date: dateStr, rows }] }) };
    };
  }

  // 1a. Today at 9:00 AM -> all 3 rows upcoming, no "earlier" fold, uses pwaAgendaRow
  nowIso = '2026-12-08T08:30:00';
  seedDay('2026-12-08', [
    makeRow('drive', '2026-12-08T08:43:00', '2026-12-08T09:00:00', 'Moonkite practice', 'Pretend Meadow', 'upcoming'),
    makeRow('event', '2026-12-08T14:00:00', '2026-12-08T15:00:00', 'Cloud orchestra', 'Music loft', 'upcoming'),
    makeRow('event', '2026-12-08T17:00:00', '2026-12-08T18:00:00', 'Comet workshop', 'Craft studio', 'upcoming'),
  ]);
  agendaCalls = 0;
  let undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
  assert.equal(typeof undo, 'function');
  assert(agendaCalls >= 3, 'day summary must reuse pwaAgendaRow');
  assert.equal(host.querySelector('.ah-day-earlier'), null, 'no earlier fold at 8:30 AM');
  assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length, 3);
  undo();
  assert.equal(host.childElementCount, 0);

  // 1b. Today at 4:30 PM -> 2 earlier folded into "2 earlier", 1 upcoming shown; clicking toggles earlier
  nowIso = '2026-12-08T16:30:00';
  seedDay('2026-12-08', [
    makeRow('drive', '2026-12-08T08:43:00', '2026-12-08T09:00:00', 'Moonkite practice', 'Pretend Meadow', 'past'),
    makeRow('event', '2026-12-08T14:00:00', '2026-12-08T15:00:00', 'Cloud orchestra', 'Music loft', 'past'),
    makeRow('event', '2026-12-08T17:00:00', '2026-12-08T18:00:00', 'Comet workshop', 'Craft studio', 'upcoming'),
  ]);
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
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
  await settle();
  assert(host.querySelector('.ah-day-earlier').textContent.includes('3 earlier'));
  assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length, 0);
  assert(host.querySelector('.ah-summary-empty'), '8 PM with 0 remaining needs a calm status line');
  undo();

  // 1d. Thursday (non-today) -> from the top, NEVER folded into "N earlier"
  seedDay('2026-12-10', [
    makeRow('event', '2026-12-10T09:00:00', '2026-12-10T10:00:00', 'Thursday swim', 'Pool', 'upcoming'),
    makeRow('event', '2026-12-10T15:00:00', '2026-12-10T16:00:00', 'Piano lesson', 'Studio', 'upcoming'),
  ]);
  undo = w.PwaCards.summary('day', host, { date: '2026-12-10' });
  await settle();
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
  seedDay('2026-12-08', [
    makeRow('drive', '2026-12-08T08:00:00', '2026-12-08T08:30:00', 'Early dropoff', 'School', 'past'),
    makeRow('event', '2026-12-08T09:00:00', '2026-12-08T10:00:00', 'Moonkite team practice with extra long title', 'Pretend Meadow', 'upcoming'),
    makeRow('drive', '2026-12-08T10:12:00', '2026-12-08T10:24:00', 'Drive home', 'Demo home', 'upcoming'),
    makeRow('event', '2026-12-08T12:00:00', '2026-12-08T13:00:00', 'Lunch club', 'Cafe', 'upcoming'),
    makeRow('drive', '2026-12-08T16:38:00', '2026-12-08T16:50:00', 'Drive to Make-believe craft studio', 'Make-believe craft studio', 'upcoming'),
    makeRow('event', '2026-12-08T17:00:00', '2026-12-08T18:00:00', 'Paper comet workshop', 'Make-believe craft studio', 'upcoming'),
    makeRow('drive', '2026-12-08T18:12:00', '2026-12-08T18:24:00', 'Drive home', 'Demo home', 'upcoming'),
  ]);
  let showAllEvents = 0;
  const onShowAll = () => { showAllEvents++; };
  host.addEventListener('pwa-card-show-all', onShowAll);
  undo = w.PwaCards.summary('day', host, { date: 'today' });
  await settle();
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
  seedDay('2026-12-10', [
    makeRow('event', '2026-12-10T09:00:00', '2026-12-10T10:00:00', 'Row 1', 'Place 1', 'upcoming'),
    makeRow('event', '2026-12-10T11:00:00', '2026-12-10T12:00:00', 'Row 2', 'Place 2', 'upcoming'),
    makeRow('event', '2026-12-10T13:00:00', '2026-12-10T14:00:00', 'Row 3', 'Place 3', 'upcoming'),
    makeRow('event', '2026-12-10T15:00:00', '2026-12-10T16:00:00', 'Row 4', 'Place 4', 'upcoming'),
  ]);
  undo = w.PwaCards.summary('day', host, { date: '2026-12-10' });
  await settle();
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
  const media = host.querySelector('.ah-meal-media');
  assert(img && img.getAttribute('src') === 'ingress/static/demo/chicken.jpg', 'leading photo wrong');
  assert.equal(media.hidden, true, 'photo area must stay hidden until image loads');
  assert.equal(host.querySelector('.ah-meal-title').textContent.trim(), 'Lemon Herb Chicken');
  assert(host.querySelector('.ah-meal-time').textContent.includes('25 min'), 'missing hands-on time');
  const sidesText = host.querySelector('.ah-meal-sides').textContent.trim();
  assert(sidesText.includes('Roasted Broccoli') && sidesText.includes('Garlic bread'), 'sides wrong: ' + sidesText);
  const recipeLink = host.querySelector('.ah-meal-recipe');
  assert(recipeLink && recipeLink.getAttribute('href') === 'https://example.com/chicken', 'recipe link wrong');
  assert.equal(host.querySelector('[data-no-show-all="1"]'), null, 'planned dinner must allow Show all');
  // Photo reveals once loaded
  img.dispatchEvent(new w.Event('load'));
  assert.equal(media.hidden, false, 'photo area must reveal after image load');
  // Broken photo removes the photo area cleanly without placeholder
  img.dispatchEvent(new w.Event('error'));
  assert.equal(host.querySelector('.ah-meal-photo'), null, 'broken img not removed on error');
  assert.equal(host.querySelector('.ah-meal-media'), null, 'media wrapper must be removed on error');
  assert.equal(host.querySelector('.ah-meal-placeholder'), null, 'must not show blank placeholder on error');
  undo();

  // 4b. Planned without photo -> no photo area and NO img element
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
  assert.equal(host.querySelector('.ah-meal-media'), null, 'no-photo dish must omit media area');
  assert.equal(host.querySelector('.ah-meal-placeholder'), null, 'no-photo dish must not render placeholder');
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
w.myDayTimelineHtml=data=>`<div data-kind="event" data-title="${data.title}" data-start="2026-12-10T15:00:00" data-end="2026-12-10T16:00:00">${data.title}</div>`;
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
const undo=w.PwaCards.summary('plan_day',host,{date:'today'});
const first=w.fetchSchedule(), second=w.fetchSchedule();
arrivals[0]({ok:false});await first;await settle();
assert(!settled,'a failed concurrent read must not settle readiness early');
assert(host.querySelector('[role="status"]'));assert.equal(empty,0);
// A manual retry while the good read is in flight must not discard that read.
const retry=w.fetchSchedule();
arrivals[1](response({drivers:[{id:'d0',name:'Demo Driver'}],events:[{id:'demo',title:'Demo appointment',start:'2026-12-08T15:00:00',end:'2026-12-08T16:00:00'}],
  initial_edges:{d0:{demo:{legs:[{depart:'2026-12-08T14:45:00',mins:15,from:'home',to:'event'}]}}}}));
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
for (const card of ['plan_day']) for (const mode of ['summary','mount']) {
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
const familyRows = [
  {kind:'event',title:'Earlier class',start:'2026-12-08T07:00:00',end:'2026-12-08T08:00:00',all_day:false,place:'',meta:'Demo',names:['Demo'],event_id:'early',leg_id:null,time_label:'',state:'',ref:null},
  {kind:'event',title:'Swimming <class>',start:'2026-12-08T15:00:00',end:'2026-12-08T16:00:00',all_day:false,place:'',meta:'Demo · Quill driving',names:['Demo'],event_id:'one',leg_id:null,time_label:'',state:'',ref:null},
  {kind:'event',title:'Music lesson',start:'2026-12-08T17:00:00',end:'2026-12-08T18:00:00',all_day:false,place:'',meta:'Sample, Quill',names:['Sample','Quill'],event_id:'two',leg_id:null,time_label:'',state:'',ref:null},
];
const ownRows = [
  {kind:'event',title:'Own appointment',start:'2026-12-08T15:00:00',end:'2026-12-08T16:00:00',all_day:false,place:'',meta:'',names:[],event_id:'own',leg_id:null,time_label:'',state:'',ref:null},
];
w.fetch = async url => ({
  ok: true,
  json: async () => ({ days: [{ date: '2026-12-08', rows: String(url).includes('/family/days') ? familyRows : ownRows }] }),
});
for (const mode of ['summary','mount']) {
  const undo=w.PwaCards[mode]('day',host,{date:'today',scope:'family'});
  assert.equal(typeof undo,'function');await settle();
  assert(host.querySelector('h3').textContent.includes('Today · 2 things left'),host.textContent);
  assert(host.textContent.includes('Demo'));assert(host.textContent.includes('Sample'));assert(host.textContent.includes('Quill'));
  assert(host.textContent.includes('Swimming <class>'));assert.equal(host.querySelector('class'),null);
  const earlier=host.querySelector('.ah-day-earlier-list');assert(earlier.hidden);
  host.querySelector('.ah-day-earlier').click();assert(!earlier.hidden);assert(host.textContent.includes('1 earlier'));
  undo();
}
familyRows.push(...Array.from({length:3},(_,i)=>({kind:'event',title:'Extra '+i,
  start:'2026-12-08T19:00:00',end:'2026-12-08T20:00:00',all_day:false,place:'',meta:'',names:[],event_id:'extra'+i,leg_id:null,time_label:'',state:'',ref:null})));
let full=w.PwaCards.summary('day',host,{date:'today',scope:'family'});await settle();
assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length,4);assert(host.textContent.includes('1 more'));full();
full=w.PwaCards.mount('day',host,{date:'today',scope:'family'});await settle();
assert.equal(host.querySelectorAll('.ah-day-upcoming .pwa-agenda-row').length,5);full();
for (const scope of [undefined,'family']) {
  w.pwaAllowed=view=>view!=='family';
  const undo=w.PwaCards.summary('day',host,{date:'today',scope});await settle();
  assert(host.textContent.includes('Own appointment'));assert(!host.textContent.includes('Music lesson'));undo();
}
""",
    'family_day_cold_card_path_and_guards': r"""
let resolve, calls=0;
w.pwaBriefSelectDate=()=>{throw Error('family card must not select My Day');};
w.fetch = url => {
  calls++;
  assert.equal(String(url), 'ingress/api/family/days?start=2026-12-10&end=2026-12-10');
  return new Promise(r => {
    resolve = () => r({
      ok: true,
      json: async () => ({
        scope: 'family',
        days: [{ date: '2026-12-10', rows: [{ kind: 'event', title: 'Loaded family event', start: '2026-12-10T15:00:00', end: '2026-12-10T16:00:00', all_day: false, place: '', meta: 'Demo', names: ['Demo'], event_id: 'new', leg_id: null, time_label: '', state: '', ref: null }] }],
      }),
    });
  });
};
for (const cancel of ['none','owner','closed','detached']) {
  w.selectedMemberId='avery';
  const undo=w.PwaCards.summary('day',host,{date:'2026-12-10',scope:'family'});
  assert(host.querySelector('[role="status"]').textContent.includes('Loading'));
  if(cancel==='owner')w.selectedMemberId='other';
  if(cancel==='closed')undo();
  if(cancel==='detached')host.remove();
  resolve();await settle();
  if(cancel==='none'){assert(host.textContent.includes('Loaded family event'));assert(host.textContent.includes('Demo'));}
  else assert(!host.textContent.includes('Loaded family event'));
  undo();d.getElementById('pwa-home').append(host);
}
assert.equal(calls,4);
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
for (const card of ['plan_day']) for (const kind of ['summary','mount']) {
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
w.fetch = async () => ({ ok: true, json: async () => ({ days: [{ date: '2026-12-08', rows: [{ kind: 'event', title: 'Today appointment', start: '2026-12-08T15:00:00', end: '2026-12-08T16:00:00', all_day: false, place: '', meta: '', event_id: 'e1', leg_id: null, time_label: '', state: '', ref: null, names: [] }] }] }) });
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
const undo=w.PwaCards.mount('day',host,{date:'2026-12-10'});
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
w.fetch=async url=>{
  fetchedUrls.push(String(url));
  if (String(url).includes('/days?')) {
    const d0 = new URL(url, 'http://localhost/').searchParams.get('start');
    return { ok: true, json: async () => ({ days: [{ date: d0, rows: [{ kind: 'event', title: 'Requested date appointment', start: d0 + 'T15:00:00', end: d0 + 'T16:00:00', all_day: false, place: '', meta: '', event_id: 'e1', leg_id: null, time_label: '', state: '', ref: null, names: [] }] }] }) };
  }
  return { ok: true, json: async () => ({ title: 'Requested date appointment' }) };
};
// Past the horizon and inside it: a member day never pages Plan first.
for (const date of ['2026-12-30','2026-12-14']) {
  const undo=w.PwaCards.summary('day',host,{date});
  assert.equal(typeof undo,'function'); await settle(); await settle();
  assert(fetchedUrls.includes('ingress/api/members/avery/days?start='+date+'&end='+date),fetchedUrls);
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
  const pane=d.getElementById('pane-0'), mydayEl=d.getElementById('myday-content');
  const undo=w.PwaCards.mount('day',host,{date:'2026-12-10'});
  assert.equal(typeof finish,'function');
  if(leave==='view') w.currentView='family'; else host.remove();
  const before=mydayEl.innerHTML;
  finish(); await settle(); await settle();
  assert.equal(builds,0,'cancelled read must not rebuild or adopt Plan panes');
  assert(d.getElementById('days-container').contains(pane),'Plan keeps its pane');
  assert.equal(mydayEl.innerHTML,before,'nothing painted');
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
// A driver's or keeping-up adult's mounted brief draws from Plan's pane, so it needs the date loaded.
for (const [driver,keepingUp] of [['driver',false],[null,true]]) {
  w.selectedDriverId=driver;w.isKeepingUpAdult=()=>keepingUp;
  undo=w.PwaCards.mount('day',host,{date:'2027-02-06'});
  assert.equal(typeof undo,'function');await settle();
  assert.equal(reads,3,'far day card must not fetch');undo();
}
w.selectedDriverId=null;w.isKeepingUpAdult=()=>false;
assert.equal(empty,3,'pane-backed day mount falls back outside the horizon');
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
let undo=w.PwaCards.mount('day',host,{date:'2026-12-10'});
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
for (const [date, offset] of [['2026-12-09', 1], ['2026-12-07', -1], ['2026-12-08', 0]]) {
  w.fetch = async () => ({
    ok: true,
    json: async () => ({
      days: [{
        date,
        rows: [{ kind: 'routine', title: 'Routine', start: date + 'T08:00:00', end: null, all_day: false, place: '', meta: '', event_id: null, leg_id: null, time_label: '', state: '', ref: { type: 'routine', id: 'demo-routine' }, names: [] }],
      }],
    }),
  });
  const restore = w.PwaCards.summary('day', host, { date });
  await settle();
  for (const button of host.querySelectorAll('.pwa-agenda-row button')) button.click();
  assert.equal(toggles, offset === 0 ? 1 : 0, 'dated routine must only toggle on today');
  restore(); restore();
}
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
