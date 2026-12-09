"""Run the Needs-you actions and priority rules in jsdom, using TEMP scratch."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from pwa_pure import pure_source, clock_source, function_body

ROOT = Path(__file__).resolve().parents[1]


class RowsTests(unittest.TestCase):
    def test_rows_and_greeting(self):
        source = clock_source() + pure_source('pwa_myday.js', ['pwaNeedsYou'])
        js = (ROOT / 'static/pwa_myday.js').read_text(encoding='utf-8')
        source += '\n' + '\n'.join(function_body(js, name) for name in (
            'pwaNeedRowHtml', 'pwaMissionPrimary', 'pwaMissionAskAct', 'pwaOpenNeed', 'pwaRefreshMissionNeeds'))
        template = (ROOT / 'templates/app.html').read_text(encoding='utf-8')
        source += '\n' + '\n'.join(function_body(template, name) for name in (
            'fetchMind', 'pieceSheetBody', 'renderMissionAskCard', 'renderPlanQuestion'))
        source += pure_source('pwa_cards.js', ['pwaGreetingCandidates', 'pwaCardKey'])
        driver = r"""
const {JSDOM} = require('jsdom'), assert = require('assert'), fs = require('fs');
const w = new JSDOM('<!doctype html><body><main></main></body>',
  {url:'http://localhost/app', runScripts:'dangerously'}).window;
const d = w.document;
w.eval(`var apiBase='ingress/', selectedMemberId='adult', currentView='myday'; var mindSituations=[], mindMissionAsks=[];
  var pwaBriefCache={member:'adult'}, pwaBriefLoadingDate='';`);
w.mfEscape = s => String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
w.eval(fs.readFileSync(process.argv[2], 'utf8'));
const now = new Date('2026-12-07T15:00:00');
const option = {id:'approve_plan:1:approve',verb:'approve_plan',label:'Looks good',payload:{rev:1,decision:'approve'}};
const situation = {id:'m1',kind:'mission',title:'Demo dinner out',group:'now',state:'waiting_user',
  mission_ask:{mission_id:'m1',ask_id:'a1',ask:'plan',goal:'Demo dinner out',question:'A plan?',options:[option]}};
const needs = w.pwaNeedsYou({role:'parent',missionAsks:[situation]},now);
assert.equal(needs.length,1); assert.equal(needs[0].kind,'mission_ask'); assert.equal(needs[0].rank,1);
assert.equal(needs[0].title,'Approve the plan for Demo dinner out');
assert.equal(needs[0].why,'Ready to start');
assert.equal(w.pwaNeedsYou({role:'parent',missionAsks:[{...situation,mission_ask:{...situation.mission_ask,
  stages:[{id:'a'},{id:'b'}]}}]},now)[0].why,'2 stages, ready to start');
assert.deepEqual(Array.from(w.pwaNeedsYou({role:'parent',missionAsks:[situation],
  statusDays:[{id:'s1',status_name:'Z status'}],requests:[{id:'r1',from_name:'Demo',body:'Please review'}]},now),n=>n.kind),
  ['mission_ask','status','request']);
assert.equal(w.pwaNeedsYou({role:'child',missionAsks:[situation]},now).length,0);
const withReview = [...needs,{kind:'review',title:'A review'}];
assert.equal(w.pwaGreetingCandidates({needs:withReview},now)[0].why,needs[0].title);
const board = {project_id:'p1',board_id:'b1',title:'Demo restaurants'};
assert.deepEqual(JSON.parse(JSON.stringify(w.pwaGreetingCandidates({readyBoards:[board]},now)[0])),
  {card:'projects',params:{project_id:'p1',board_id:'b1'},why:'Your Demo restaurants options are ready'});
assert.equal(w.pwaGreetingCandidates({readyBoards:[{...board,title:'Demo restaurant options'}]},now)[0].why,
  'Your Demo restaurant options are ready');
assert.equal(w.pwaGreetingCandidates({readyBoards:[{...board,title:'Options'}]},now)[0].why,'Your board options are ready');
assert.equal(w.pwaNeedsYou({role:'parent',missionAsks:[{...situation,mission_ask:{...situation.mission_ask,goal:null}}]},now)[0].title,
  'Approve the plan');
assert.equal(w.pwaGreetingCandidates({},now)[0].card,'day');
const live = {kind:'drive',eventId:'e1',title:'Practice',start:'2026-12-07T14:50:00',end:'2026-12-07T15:20:00'};
assert.equal(w.pwaGreetingCandidates({needs,rows:[live],readyBoards:[board]},now)[0].card,'drive');
assert.equal(w.pwaGreetingCandidates({needs,readyBoards:[board]},now)[0].card,'needs_you');
w.pwaNeedCards = needs;
d.querySelector('main').innerHTML = w.pwaNeedRowHtml(needs[0],0);
assert.equal(d.querySelectorAll('button button').length,0,'no nested buttons');
const posted=[]; let refreshes=0;
w.pwaRenderBrief = async () => { throw Error('must repaint the cache'); };
w.pwaPaintBrief = () => { refreshes++; w.eval(`window.pwaNeedCards=pwaNeedsYou({role:'adult',situations:mindSituations,missionAsks:mindMissionAsks},new Date());`);
  d.querySelector('main').innerHTML=w.pwaNeedCards.map(w.pwaNeedRowHtml).join(''); };
w.fetch = async (url,opts) => {
  if (!opts) { assert.equal(url,'ingress/api/situations?kinds=finding,insight,mission'); return {ok:true,json:async()=>({situations:[]})}; }
  posted.push({url,body:JSON.parse(opts.body)});return {ok:true,json:async()=>({status:'success'})};};
async function run() {
  w.renderMind=()=>{}; w.applyViewVisibility=()=>{};
  let paints=0; const paint=w.pwaPaintBrief; w.pwaPaintBrief=()=>{paints++;};
  w.fetch=async url=>{
    assert.equal(url,'ingress/api/situations?kinds=finding,insight,mission');
    return {ok:true,json:async()=>({situations:[situation]})};
  };
  await w.fetchMind();
  assert.equal(w.eval('mindSituations.length'),0);
  assert.equal(w.eval('mindMissionAsks[0].mission_ask.ask'),'plan');
  assert.equal(paints,1,'an already-mounted Needs-you card must repaint from the new feed');
  w.pwaPaintBrief=paint;
  w.fetch = async (url,opts) => {
    if (!opts) { assert.equal(url,'ingress/api/situations?kinds=finding,insight,mission'); return {ok:true,json:async()=>({situations:[]})}; }
    posted.push({url,body:JSON.parse(opts.body)});return {ok:true,json:async()=>({status:'success'})};};
  d.querySelector('[data-mission-primary]').click();
  await new Promise(r=>setTimeout(r,5));
  assert.equal(posted[0].url,'ingress/api/situations/mission/m1/act');
  assert.equal(posted[0].body.option_id,option.id); assert.equal(posted[0].body.verb,'approve_plan');
  assert.equal(refreshes,1); assert.equal(d.querySelector('[data-mission-primary]'),null);
  w.pwaNeedCards=needs;
  d.querySelector('main').innerHTML = w.pwaNeedRowHtml(needs[0],0);
  w.fetch=async()=>({ok:true,json:async()=>({status:'refused',message:'The plan changed. Review it again.'})});
  d.querySelector('[data-mission-primary]').click(); await new Promise(r=>setTimeout(r,5));
  assert(d.querySelector('[role="status"]').textContent.includes('The plan changed. Review it again.'));
  assert.equal(refreshes,1); assert.equal(d.querySelector('[data-mission-primary]').disabled,false);
  w.fetch=async()=>({ok:false,json:async()=>({detail:'Not yours to approve.'})});
  d.querySelector('[data-mission-primary]').click(); await new Promise(r=>setTimeout(r,5));
  assert(d.querySelector('[role="status"]').textContent.includes('Not yours to approve.'));
  const interview = {...situation,mission_ask:{...situation.mission_ask,ask:'interview',options:[{verb:'answer',id:'answer',label:'Budget?',payload:{ask:'interview'}}]}};
  const answer = w.pwaNeedsYou({role:'adult',missionAsks:[interview]},now)[0];
  w.pwaNeedCards=[answer]; d.querySelector('main').innerHTML=w.pwaNeedRowHtml(answer,0);
  let opened=null; w.phoneOpenRecord=(kind,id)=>{opened={kind,id};};
  d.querySelector('[data-mission-primary]').click();
  assert.deepEqual(opened,{kind:'mission',id:'m1'});
  // The production mission sheet keeps its original actions and Delete, and
  // embeds the existing interview controls instead of asking for untyped text.
  w.myRole=()=> 'adult'; w.currentMemberRole=()=> 'adult';
  w.Situations={cardHtml:()=>'<button data-existing-action>Existing action</button>'};
  w.pieceSheetDeleteRow=()=>'<button data-delete>Delete</button>';
  w.fetch=async()=>({ok:true,json:async()=>({...interview,mission_ask:{...interview.mission_ask,state:'open',
    questions:[{key:'budget',kind:'number',ask:'Demo budget?'}]}})});
  d.querySelector('main').innerHTML=await w.pieceSheetBody('mission','m1',{});
  assert(d.querySelector('[data-existing-action]') && d.querySelector('[data-delete]'));
  assert.equal(d.querySelector('[data-q="budget"]').type,'number');
  assert(d.querySelector('[data-plan-answers="m1"]'));
  w.close(); console.log('waiting rows passed');
}
run().catch(e=>{console.error(e);process.exit(1);});
"""
        with tempfile.TemporaryDirectory(prefix='waiting_rows_') as scratch:
            script, module = Path(scratch, 'probe.js'), Path(scratch, 'waiting.js')
            script.write_text(driver, encoding='utf-8')
            module.write_text(source, encoding='utf-8')
            r = subprocess.run(['node', str(script), str(module)], cwd=scratch,
                               capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout+r.stderr)

    def probe(self, scenario):
        js = (ROOT / 'static/pwa_myday.js').read_text(encoding='utf-8')
        template = (ROOT / 'templates/app.html').read_text(encoding='utf-8')
        source = clock_source() + pure_source('pwa_myday.js', ['pwaNeedsYou'])
        source += '\n' + '\n'.join(function_body(js, name) for name in (
            'pwaNeedRowHtml', 'pwaMissionPrimary', 'pwaMissionAskAct', 'pwaOpenNeed',
            'pwaRefreshMissionNeeds', 'pwaNeedsYouInputs'))
        source += '\n' + '\n'.join(function_body(template, name) for name in (
            'fetchMind', 'renderMind', 'renderScheduleAnchors'))
        marker = "const button = ev.target.closest('button[data-plan-answers], button[data-copy], button[data-share]');"
        start = template.rfind("document.addEventListener('click', async (ev) => {", 0, template.index(marker))
        end = template.index('\n        async function missionAskAct', start)
        source += '\n' + template[start:end]
        driver = r"""
const {JSDOM}=require('jsdom'), assert=require('assert'), fs=require('fs');
const w=new JSDOM('<!doctype html><body><main></main></body>',{url:'http://localhost/app',runScripts:'dangerously'}).window;
const d=w.document, tick=()=>new Promise(r=>setTimeout(r,10));
w.eval(`var apiBase='ingress/',selectedMemberId='adult',currentView='myday',mindSituations=[],mindMissionAsks=[],proposalsData=[];
var pwaBriefCache={member:'adult'},pwaBriefLoadingDate='';`);
w.mfEscape=s=>String(s??''); w.currentMemberRole=w.myRole=()=> 'adult';
w.pwaRowsFromDom=()=>[]; w.applyViewVisibility=w.pwaRefreshOverview=w.phoneOpenRecord=()=>{};
w.eval(fs.readFileSync(process.argv[2],'utf8'));
const now=new Date('2026-12-07T15:00:00');
const approve={id:'approve_plan:1:approve',verb:'approve_plan',label:'Looks good',payload:{rev:1,decision:'approve'}};
const mission={id:'m1',kind:'mission',title:'Demo dinner',group:'now',state:'waiting_user',
mission_ask:{mission_id:'m1',ask_id:'a1',ask:'plan',goal:'Demo dinner',options:[approve]}};
const finding={id:'f1',kind:'finding',title:'Finding',group:'now'},insight={id:'i1',kind:'insight',title:'Insight',group:'now'};
function mount(options) {
const row={kind:'mission_ask',icon:'',title:'Question',why:'',missionAsk:{...mission.mission_ask,options},
open:{fn:'phoneOpenRecord',args:['mission','m1']}};
w.pwaNeedCards=[row];d.querySelector('main').innerHTML=w.pwaNeedRowHtml(row,0);return d.querySelector('[data-mission-primary]');
}
async function run(){
""" + scenario + r"""
w.close();console.log('regression passed');}
run().catch(e=>{console.error(e);process.exit(1);});
"""
        with tempfile.TemporaryDirectory(prefix='waiting_regression_') as scratch:
            script, module = Path(scratch, 'probe.js'), Path(scratch, 'waiting.js')
            script.write_text(driver, encoding='utf-8')
            module.write_text(source, encoding='utf-8')
            result = subprocess.run(['node', str(script), str(module)], cwd=scratch,
                                    capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_primary_skips_destructive_options(self):
        self.probe(r"""
const skip={id:'run_stage:s:1:skip',verb:'run_stage',label:'Skip',payload:{stage_id:'s',snapshot:1,decision:'skip'}};
const stop={...skip,id:'run_stage:s:1:stop',label:'Stop',payload:{...skip.payload,decision:'stop'}};
const approvals=[approve,
{...skip,id:'run_stage:s:1:approve',label:'Do this',payload:{...skip.payload,decision:'approve'}},
{...skip,id:'run_stage:s:1:resume',label:'Carry on',payload:{...skip.payload,decision:'resume'}},
{id:'release:a:approve',verb:'release',label:'Share these details',payload:{decision:'approve'}},
{id:'submit:a:approve',verb:'submit',label:'Book it',payload:{decision:'approve'}}];
const posted=[];w.pwaPaintBrief=()=>{};
w.fetch=async(url,opts)=>{if(!opts)return {ok:true,json:async()=>({situations:[]})};
posted.push(JSON.parse(opts.body));return {ok:true,json:async()=>({status:'success'})};};
for(const option of approvals){const button=mount([skip,stop,option]);assert.equal(button.textContent,option.label);
button.click();await tick();assert.equal(posted.at(-1).option_id,option.id);}
assert.equal(posted.length,approvals.length);
""")

    def test_non_approvals_answer_without_posting(self):
        self.probe(r"""
const opts=[{verb:'run_stage',label:'Skip',payload:{stage_id:'s',snapshot:1,decision:'skip'}},
{verb:'run_stage',label:'Stop',payload:{stage_id:'s',snapshot:1,decision:'stop'}},
{verb:'answer',label:'Tell it something',payload:{ask:'steer'}}];
let posts=0,opened=0;w.fetch=async()=>{posts++;throw Error('must not post');};
w.phoneOpenRecord=(kind,id)=>{assert.equal(kind,'mission');assert.equal(id,'m1');opened++;};
const cases=[opts,[{verb:'answer',label:'Use',payload:{ask:'program_choice',choice_id:'c',option:'use'}}],[],
[{verb:'verify',label:'It went through',payload:{outcome:'confirmed'}}],
[{verb:'approve_plan',label:'Stop',payload:{decision:'stop'}}],
[{verb:'release',label:'Decline',payload:{decision:'decline'}}],
[{verb:'submit',label:'Stop',payload:{decision:'stop'}}]];
for(const options of cases){const button=mount(options);assert.equal(button.textContent,'Answer');button.click();await tick();}
assert.equal(opened,cases.length);assert.equal(posts,0);
""")

    def test_missions_leave_family_lane_and_count_unchanged(self):
        self.probe(r"""
d.body.insertAdjacentHTML('beforeend','<div id="mind-container"><div id="mind-content"></div></div><div id="today-container"></div><div id="screen-anchors"></div>');
let lane=[];w.Situations={render:(host,rows)=>{lane=Array.from(rows);}};
for(const role of ['child','adult']){
w.currentMemberRole=()=>role;w.eval("currentView='family'");let reads=0;
w.fetch=async()=>{reads++;return {ok:true,json:async()=>({situations:[finding,insight,{...mission,mission_ask:undefined}]})};};
await w.fetchMind();w.renderScheduleAnchors();assert.equal(reads,1);
assert.deepEqual(lane.map(s=>s.kind),['finding','insight']);
const anchor=Array.from(d.querySelectorAll('#screen-anchors button')).find(b=>b.textContent.includes('Needs you'));
assert(anchor);assert.equal(anchor.querySelector('span span').textContent,'2');
assert.equal(w.pwaNeedsYou(w.pwaNeedsYouInputs(null),now).filter(n=>n.id.includes('mission')).length,0);
assert.equal(w.pwaNeedsYou({role,situations:[mission]},now).length,0,'generic mission input never leaks a row');}
w.fetch=async()=>({ok:true,json:async()=>({situations:[finding,mission]})});await w.fetchMind();
assert.equal(w.eval('mindSituations.length'),1);assert.equal(w.eval('mindMissionAsks.length'),1);
assert.equal(w.pwaNeedsYou(w.pwaNeedsYouInputs(null),now).filter(n=>n.kind==='mission_ask').length,1);
""")

    def test_member_switch_drops_in_flight_result(self):
        self.probe(r"""
for(const fail of [false,true]){
w.eval("selectedMemberId='adult';mindSituations=[{id:'keep'}];mindMissionAsks=[{id:'keep-ask'}]");
let release,paints=0;w.renderMind=w.applyViewVisibility=w.pwaPaintBrief=()=>{paints++;};
w.PwaHome={onBriefUpdated:()=>{paints++;}};
w.fetch=()=>new Promise((resolve,reject)=>{release=()=>fail?reject(Error('offline')):resolve({ok:true,json:async()=>({situations:[mission]})});});
const loading=w.fetchMind();w.eval("selectedMemberId='other';pwaBriefCache={member:'other'}");release();await loading;
assert.equal(w.eval('mindSituations[0].id'),'keep');assert.equal(w.eval('mindMissionAsks[0].id'),'keep-ask');assert.equal(paints,0);}
""")

    def test_success_refresh_uses_cache_and_refresh_error_is_not_act_error(self):
        self.probe(r"""
let fullLoads=0,paints=0,homes=0,reads=0,posts=0;
w.pwaRenderBrief=async()=>{fullLoads++;};w.PwaHome={onBriefUpdated:()=>{homes++;}};
w.pwaPaintBrief=cache=>{paints++;assert.equal(cache.member,'adult');w.pwaNeedCards=w.pwaNeedsYou(w.pwaNeedsYouInputs(null),now);
d.querySelector('main').innerHTML=w.pwaNeedCards.map(w.pwaNeedRowHtml).join('');};
w.fetch=async(url,opts)=>{if(opts){posts++;return {ok:true,json:async()=>({status:'success'})};}
reads++;assert.equal(url,'ingress/api/situations?kinds=finding,insight,mission');return {ok:true,json:async()=>({situations:[finding]})};};
mount([approve]).click();await tick();assert.equal(posts,1);assert.equal(reads,1);assert.equal(paints,1);assert.equal(fullLoads,0);
assert.equal(homes,1);assert.equal(d.querySelector('[data-mission-primary]'),null);
assert.equal(w.eval('mindSituations[0].id'),'f1');assert.equal(w.eval('mindMissionAsks.length'),0);
for(const network of [false,true]){const button=mount([approve]);
w.fetch=async(url,opts)=>{if(opts)return {ok:true,json:async()=>({status:'success'})};
if(network)throw Error('offline');return {ok:false,json:async()=>({detail:'Could not refresh Needs you.'})};};
button.click();await tick();assert.equal(d.querySelector('[role="status"]').hidden,true,'successful act has no error');
assert.equal(button.disabled,false);assert(d.querySelector('[data-mission-primary]'));}
assert.equal(paints,1);assert.equal(fullLoads,0);
""")

    def test_failed_refresh_after_answers_is_not_send_error(self):
        self.probe(r"""
let errors=[],reads=0,posts=0;w.showGlobalAlert=message=>errors.push(message);w.refreshPieceSheet=async()=>{};
w.fetch=async(url,opts)=>{if(opts){posts++;assert(url.endsWith('/api/missions/m1/plan/answers'));return {ok:true,json:async()=>({status:'success'})};}
reads++;throw Error('offline refresh');};
d.querySelector('main').innerHTML='<div data-piece-sheet data-mission-id="m1"><div data-plan-question><input data-q="budget" type="number" value="40"></div><button data-plan-answers="m1">Send answers</button></div>';
const button=d.querySelector('button');button.click();await tick();assert.equal(posts,1);assert.equal(reads,1);
assert.deepEqual(errors,[]);assert.equal(button.disabled,false);
""")


if __name__ == '__main__':
    unittest.main()
