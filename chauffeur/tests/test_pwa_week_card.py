"""Run the range card against Contract payloads under node/jsdom; scratch in TEMP."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

HARNESS = r"""
const fs = require('fs'), assert = require('assert');
const {JSDOM} = require('jsdom');
const staticDir = process.argv[2];
const dom = new JSDOM('<!doctype html><html data-audience="adult"><div id="myday-content"></div><div id="pwa-home"><div id="host"></div></div></html>',
  {url:'http://localhost/app',runScripts:'dangerously'});
const w = dom.window, d = w.document, host = d.getElementById('host');
const style = d.createElement('style'); style.textContent = fs.readFileSync(`${staticDir}/pwa_shell.css`,'utf8'); d.head.append(style);
w.eval(`var apiBase='ingress/'; var selectedMemberId='member'; var currentView='myday'; var use24h=false;`);
w.pwaIsAdult = () => true; w.currentMemberRole = () => 'parent'; w.pwaAllowed = () => true;
w.todayStr = () => '2026-12-09'; w.pwaNow = () => new Date('2026-12-09T12:00:00');
w.mfEscape = s => String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;')
  .replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
w.openEventThread = (...args) => { w.rideAction = args; };
w.openEventModal = key => { w.eventAction = JSON.parse(decodeURIComponent(key)); };
for (const file of ['pwa_clock.js','pwa_myday.js','pwa_cards.js']) w.eval(fs.readFileSync(`${staticDir}/${file}`,'utf8'));
w.formatTime = v => w.pwaClockSuffix(v, {use24h:false});
const shell = fs.readFileSync(`${staticDir}/pwa_shell.js`,'utf8');
for (const name of ['pwaAgendaRow','pwaEventRow']) {
  w.eval(shell.match(new RegExp('function '+name+'\\([\\s\\S]*?\\n\\}'))[0]);
}
w.eval(fs.readFileSync(`${staticDir}/pwa_card_mounts.js`,'utf8'));
const tick = () => new Promise(r => setTimeout(r,0));
const date = n => `2026-12-${String(n).padStart(2,'0')}`;
const row = (n, title, extra={}) => ({kind:'event',start:date(n)+'T15:00:00',end:date(n)+'T16:00:00',
  all_day:false,title,place:'Pretend Meadow',meta:'',event_id:title,leg_id:null,time_label:'',...extra});
const days = Array.from({length:11}, (_,i) => ({date:date(9+i),rows:[]}));
days[0].rows = [row(9,'All-day',{all_day:true,start:date(9)+'T00:00:00',end:date(9)+'T00:00:00'}),
  row(9,'Past',{start:date(9)+'T08:00:00',end:date(9)+'T09:00:00'}),
  row(9,'Drive',{kind:'drive',leg_id:'drive-leg',time_label:'Leave at 2:40 PM'}),
  row(9,'Ride',{kind:'ride',meta:'Riding with Nova'}), row(9,'Fourth'),row(9,'Fifth')];
for (const n of [10,12,15,19]) days[n-9].rows = [row(n,'Activity '+n)];
days[3].rows = [row(12,'Unbuilt drive',{kind:'drive',leg_id:'unbuilt-leg',time_label:'Arrive by 3:00 PM'})];
const payload = {member_id:'member',name:'Demo adult',start:date(9),end:date(19),days};
const params = {date:date(9),through:date(19)};
let urls = [];
w.fetch = async url => {urls.push(url);return {ok:true,json:async()=>payload};};
async function run() {
  assert(w.PwaCards.hasSummary('day'));
  let undo = w.PwaCards.summary('day',host,params);
  assert.equal(typeof undo,'function');
  assert.equal(host.querySelector('[role=status]').textContent,'Loading your week…');
  await tick();
  assert.deepEqual(urls,['ingress/api/members/member/days?start=2026-12-09&end=2026-12-19']);
  assert.equal(host.querySelector('section').dataset.through,date(19));
  assert.equal(host.querySelector('.ah-summary-head').textContent,'Wed 9 – Sat 19');
  const single = d.createElement('section'); single.className = 'ah-summary-day';
  single.innerHTML = '<h3 class="ah-summary-head">Your day</h3>'; host.append(single);
  const headingStyle = w.getComputedStyle(host.querySelector('.ah-summary-days > .ah-summary-head'));
  assert.equal(parseFloat(headingStyle.marginBottom) + parseFloat(w.getComputedStyle(host.querySelector('.ah-summary-days')).gap),
    parseFloat(w.getComputedStyle(single.firstChild).marginBottom), 'range title must have the single-day spacing');
  single.remove();
  assert.equal(host.querySelectorAll('.ah-days-block').length,5);
  assert.equal(host.querySelector('[data-date="2026-12-12"] .pwa-row-main'),null,'unbuilt drive must stay non-interactive');
  const block = host.querySelector('.ah-days-block');
  assert.equal(block.dataset.date,date(9));
  assert.equal(block.querySelector('.ah-days-head').textContent,'Today · 5 things');
  assert.equal(w.getComputedStyle(block.querySelector('.ah-days-head')).minHeight,'44px');
  assert.equal(w.getComputedStyle(block.querySelector('.ah-days-head')).textAlign,'left');
  assert.equal(host.querySelectorAll('.ah-days-head')[1].textContent,'Tomorrow · 1 thing');
  assert.equal(block.querySelectorAll('.pwa-agenda-row').length,3);
  assert(!host.textContent.includes('Past'));
  assert(block.textContent.includes('All day'));
  assert(block.textContent.includes('2:40 PM'));
  const drive = Array.from(block.querySelectorAll('.pwa-agenda-row')).find(el=>el.textContent.includes('Drive'));
  assert.equal(drive.querySelector('button, [onclick], [role=button]'),null,'range drives have no click action');
  assert.equal(host.querySelector('[data-date="2026-12-12"] .ah-days-head').textContent,'Sat 12 · 1 drive');
  assert.equal(block.querySelector('.ah-summary-more-btn').textContent,'+2 more');
  assert.deepEqual(Array.from(host.querySelectorAll('.ah-days-empty'),el=>el.textContent),
    ['Fri: nothing on','Sun, Mon: nothing on','Wed–Fri: nothing on']);
  let opened, shows=0;
  host.addEventListener('pwa-card-open',e=>opened=e.detail);
  host.addEventListener('pwa-card-show-all',()=>shows++);
  block.querySelector('.ah-days-head').click();
  assert.equal(JSON.stringify(opened),JSON.stringify({card:'day',params:{date:date(9)}}));
  block.querySelector('.ah-summary-more-btn').click(); assert.equal(shows,1);
  block.querySelectorAll('.pwa-row-main')[1].click(); assert.equal(w.rideAction[0],'Ride');
  host.querySelectorAll('.ah-days-block')[1].querySelector('.pwa-row-main').click();
  assert.equal(JSON.stringify(w.rideAction),JSON.stringify(['Activity 10','Activity 10',date(10)+'T16:00:00']));
  assert.equal(w.eventAction,undefined,'range events must never open a modal with partial data');
  undo(); undo(); assert.equal(host.children.length,0);

  undo = w.PwaCards.mount('day',host,params); await tick();
  assert.equal(host.querySelector('.ah-days-block').querySelectorAll('.pwa-agenda-row').length,5);
  assert.equal(host.querySelectorAll('.ah-summary-more-btn').length,0);
  undo();
  undo = w.PwaCards.summary('day',host,{date:'today',through:date(15)}); await tick();
  assert.equal(host.querySelector('.ah-summary-head').textContent,'This week'); undo();
  undo = w.PwaCards.summary('day',host,{date:date(12),through:date(13)}); await tick();
  assert.equal(host.querySelector('.ah-summary-head').textContent,'This weekend'); undo();
  undo = w.PwaCards.summary('day',host,{date:date(19),through:date(20)}); await tick();
  assert.equal(host.querySelector('.ah-summary-head').textContent,'Sat 19 – Sun 20'); undo();

  const originalToday = w.todayStr;
  w.todayStr = () => date(6);
  undo = w.PwaCards.summary('day',host,{date:date(12),through:date(13)}); await tick();
  assert.equal(host.querySelector('.ah-summary-head').textContent,'Next weekend','on Sunday the next Saturday starts next weekend'); undo();
  w.todayStr = () => date(5);
  undo = w.PwaCards.summary('day',host,{date:date(12),through:date(13)}); await tick();
  assert.equal(host.querySelector('.ah-summary-head').textContent,'Sat 12 – Sun 13'); undo();
  w.todayStr = originalToday;

  w.fetch = async()=>({ok:true,json:async()=>({days:[
    {date:date(9),rows:[row(9,'Past only',{start:date(9)+'T08:00:00',end:date(9)+'T09:00:00'})]},
    {date:date(10),rows:[]},
    {date:date(11),rows:[row(11,'Drive one',{kind:'drive'}),row(11,'Drive two',{kind:'drive'})]},
  ]})});
  undo = w.PwaCards.summary('day',host,{date:date(9),through:date(11)}); await tick();
  assert.deepEqual(Array.from(host.querySelectorAll('.ah-days-empty'),el=>el.textContent),
    ['Today: nothing else on','Thu: nothing on']);
  assert.equal(w.getComputedStyle(host.querySelector('.ah-days-empty')).marginTop,'0px',
    'first quiet line adds no margin below the range title');
  assert.equal(host.querySelector('.ah-days-head').textContent,'Fri 11 · 2 drives'); undo();

  for (const length of [6,7]) {
    w.fetch = async()=>({ok:true,json:async()=>({days:Array.from({length},(_,i)=>({date:date(16+i),rows:[]}))})});
    undo = w.PwaCards.summary('day',host,{date:date(16),through:date(15+length)}); await tick();
    assert.equal(host.querySelector('.ah-days-empty').textContent,
      length === 7 ? 'Wed 16 – Tue 22: nothing on' : 'Wed–Mon: nothing on'); undo();
  }

  let resolve;
  w.fetch = () => new Promise(r=>resolve=r);
  undo = w.PwaCards.summary('day',host,params);
  w.selectedMemberId='other'; resolve({ok:true,json:async()=>payload}); await tick();
  assert.equal(host.children.length,0,'stale member must leave no range node'); undo();
  w.selectedMemberId='member';
  undo = w.PwaCards.summary('day',host,params); undo();
  resolve({ok:true,json:async()=>payload}); await tick(); assert.equal(host.children.length,0);
  w.fetch = async()=>({ok:false});
  undo = w.PwaCards.summary('day',host,params); await tick();
  assert.equal(host.querySelector('[role=status]').textContent,'Could not load these days.');
  const retryWeek = [...host.querySelectorAll('button')].find(b=>b.textContent==='Try again');
  assert(retryWeek, 'failed week card must show Try again');
  w.fetch = async()=>({ok:true,json:async()=>payload});
  retryWeek.click(); await tick();
  assert.equal(host.querySelector('.ah-summary-head').textContent,'Wed 9 – Sat 19');
  undo();
  w.fetch = async()=>{throw new Error('offline')};
  undo = w.PwaCards.summary('day',host,params); await tick();
  assert.equal(host.querySelector('[role=status]').textContent,'Could not load these days.');
  assert([...host.querySelectorAll('button')].some(b=>b.textContent==='Try again'));
  undo();

  // Family week: reads api/family/days, draws names + driver meta, headings open day with scope:family, inert rows, 3 states
  const familyPayload = {
    scope: 'family', start: date(9), end: date(15),
    days: [
      { date: date(9), rows: [row(9, 'Soccer match', { meta: 'Casey · Avery driving', names: ['Casey'] })] },
      { date: date(10), rows: [row(10, 'Piano lesson', { kind: 'session', meta: 'Pip · Open chords', names: ['Pip'] })] },
      ...Array.from({length: 5}, (_, i) => ({ date: date(11 + i), rows: [] })),
    ],
  };
  let famUrls = [];
  let famResolve;
  w.fetch = url => { famUrls.push(url); return new Promise(r => { famResolve = r; }); };
  undo = w.PwaCards.summary('day', host, { date: 'today', through: date(15), scope: 'family' });
  assert.equal(host.querySelector('[role=status]').textContent, 'Loading family week…');
  famResolve({ ok: false, status: 500 }); await tick();
  assert.equal(host.querySelector('[role=status]').textContent, 'Could not load these days.');
  const famRetry = [...host.querySelectorAll('button')].find(b => b.textContent === 'Try again');
  assert(famRetry, 'failed family week must offer Try again');
  w.fetch = async url => { famUrls.push(url); return { ok: true, json: async () => familyPayload }; };
  famRetry.click(); await tick();
  assert.deepEqual(famUrls, [
    'ingress/api/family/days?start=2026-12-09&end=2026-12-15',
    'ingress/api/family/days?start=2026-12-09&end=2026-12-15',
  ]);
  assert.equal(host.querySelector('.ah-summary-head').textContent, 'Family week');
  assert(host.textContent.includes('Casey · Avery driving'), host.textContent);
  assert(host.textContent.includes('Pip · Open chords'), host.textContent);
  assert.equal(host.querySelector('.ah-days-block .pwa-row-main'), null, 'family week rows must stay inert');
  let famOpened = null;
  const onFamOpen = e => { famOpened = e.detail; };
  host.addEventListener('pwa-card-open', onFamOpen);
  host.querySelector('.ah-days-head').click();
  assert.deepEqual(famOpened, { card: 'day', params: { date: date(9), scope: 'family' } });
  host.removeEventListener('pwa-card-open', onFamOpen);
  undo();

  // Family custom range heading
  undo = w.PwaCards.summary('day', host, { date: date(9), through: date(19), scope: 'family' }); await tick();
  assert.equal(host.querySelector('.ah-summary-head').textContent, 'Family · Wed 9 – Sat 19');
  undo();

  // Escaping quotes and </script> in titles inside range actions
  const hostileTitle = `Mom's "big" </script><img src=x onerror=bad()>`;
  w.fetch = async () => ({ ok: true, json: async () => ({ days: [{ date: date(9), rows: [row(9, hostileTitle, { event_id: 'ev-hostile' })] }] }) });
  undo = w.PwaCards.summary('day', host, { date: date(9), through: date(9) }); await tick();
  assert.equal(host.querySelectorAll('img').length, 0, 'hostile title must not inject HTML');
  assert(!host.innerHTML.includes('</script>'), 'generated action must escape </script>');
  host.querySelector('.pwa-row-main').click();
  assert.equal(w.rideAction[0], 'ev-hostile');
  assert.equal(w.rideAction[1], hostileTitle);
  undo();

  // Argyle home can mount before applyRoleTabs unhides My Day.
  w.PwaHome = {isOpen:()=>true};
  const tab = d.createElement('button'); tab.id = 'tab-myday'; tab.style.display = 'none'; d.body.append(tab);
  w.eval(shell.match(/function pwaAllowed\([\s\S]*?\n\}/)[0]);
  w.fetch = async()=>({ok:true,json:async()=>payload});
  undo = w.PwaCards.summary('day',host,params); await tick();
  assert.equal(typeof undo,'function');
  assert(host.querySelector('.ah-days-block'),'parent range must load before role tabs initialize'); undo();
  const agenda = w.pwaAgendaRow;
  w.pwaAgendaRow = undefined;
  undo = w.PwaCards.summary('day',host,params);
  assert(host.textContent.includes('Open My Day')); undo();
  w.pwaAgendaRow = agenda;
  w.currentMemberRole = () => 'guest';
  let fetched = false; w.fetch = async()=>{fetched=true;throw Error('unexpected read');};
  undo = w.PwaCards.summary('day',host,params); await tick();
  assert(host.textContent.includes('Open My Day')); assert.equal(fetched,false); undo();
  w.currentMemberRole = () => 'parent'; w.pwaAllowed = () => true;

  let selected=0, prepared=0;
  w.setView = () => prepared++;
  w.pwaRenderBrief = () => {};
  w.pwaBriefSelectDate = date => { selected++;
    d.getElementById('myday-content').innerHTML = `<section class="pwa-brief-schedule" data-date="${date}"><div class="pwa-brief-day"></div></section>`; };
  w.fetch = async()=>({ok:true,json:async()=>({days:[{date:date(9),rows:[]}]})});
  undo = w.PwaCards.summary('day',host,{date:'today'}); await tick();
  assert.equal(selected,1); assert.equal(prepared,1);
  assert(host.querySelector('.ah-summary-day')); assert(!host.querySelector('.ah-summary-days')); undo();
  undo = w.PwaCards.mount('day',host,{date:'today'});
  assert.equal(selected,2); assert.equal(prepared,2);
  assert(host.querySelector('.pwa-brief-schedule')); undo();
  assert.equal(host.children.length,0);
  console.log('week card Contract, actions, lifecycle, full mount and single-day regression passed');
  w.close();
}
run().catch(e=>{console.error(e);w.close();process.exitCode=1;});
"""


class WeekCardTests(unittest.TestCase):
    def test_range_has_fallback_and_uses_role_eligibility_before_tab_initialization(self):
        source = (ROOT / 'static/pwa_card_mounts.js').read_text(encoding='utf-8')
        section = source[source.index('    function summaryDays('):source.index('    function collectPlanDrives(')]
        self.assertIn('Open My Day', section)
        self.assertIn('personalDayAllowed()', section)
        self.assertNotIn("if (!allowed('myday') || typeof pwaAgendaRow !== 'function') return null", section)

    def test_week_card(self):
        with tempfile.TemporaryDirectory(prefix='chauffeur_week_') as scratch:
            script = Path(scratch, 'week.js')
            script.write_text(HARNESS, encoding='utf-8')
            result = subprocess.run(['node', str(script), str(ROOT / 'static')], cwd=scratch,
                                    capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('regression passed', result.stdout)


if __name__ == '__main__':
    unittest.main()
