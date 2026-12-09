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
w.eval(`var apiBase='ingress/', selectedMemberId='adult', currentView='myday'; var mindSituations=[];
  var pwaBriefCache={member:'adult'}, pwaBriefLoadingDate='';`);
w.mfEscape = s => String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
w.eval(fs.readFileSync(process.argv[2], 'utf8'));
const now = new Date('2026-12-07T15:00:00');
const option = {id:'approve_plan:1:approve',verb:'approve_plan',label:'Looks good',payload:{rev:1,decision:'approve'}};
const situation = {id:'m1',kind:'mission',title:'Demo dinner out',group:'now',state:'waiting_user',
  mission_ask:{mission_id:'m1',ask_id:'a1',ask:'plan',goal:'Demo dinner out',question:'A plan?',options:[option]}};
const needs = w.pwaNeedsYou({role:'parent',situations:[situation]},now);
assert.equal(needs.length,1); assert.equal(needs[0].kind,'mission_ask'); assert.equal(needs[0].rank,1);
assert.equal(needs[0].title,'Approve the plan for Demo dinner out');
assert.deepEqual(Array.from(w.pwaNeedsYou({role:'parent',situations:[situation],
  statusDays:[{id:'s1',status_name:'Z status'}],requests:[{id:'r1',from_name:'Demo',body:'Please review'}]},now),n=>n.kind),
  ['mission_ask','status','request']);
assert.equal(w.pwaNeedsYou({role:'child',situations:[situation]},now).filter(n=>n.kind==='mission_ask').length,0);
const withReview = [...needs,{kind:'review',title:'A review'}];
assert.equal(w.pwaGreetingCandidates({needs:withReview},now)[0].why,needs[0].title);
const board = {project_id:'p1',board_id:'b1',title:'Demo restaurants'};
assert.deepEqual(JSON.parse(JSON.stringify(w.pwaGreetingCandidates({readyBoards:[board]},now)[0])),
  {card:'projects',params:{project_id:'p1',board_id:'b1'},why:'Your Demo restaurants options are ready'});
assert.equal(w.pwaGreetingCandidates({},now)[0].card,'day');
const live = {kind:'drive',eventId:'e1',title:'Practice',start:'2026-12-07T14:50:00',end:'2026-12-07T15:20:00'};
assert.equal(w.pwaGreetingCandidates({needs,rows:[live],readyBoards:[board]},now)[0].card,'drive');
assert.equal(w.pwaGreetingCandidates({needs,readyBoards:[board]},now)[0].card,'needs_you');
w.pwaNeedCards = needs;
d.querySelector('main').innerHTML = w.pwaNeedRowHtml(needs[0],0);
assert.equal(d.querySelectorAll('button button').length,0,'no nested buttons');
const posted=[]; let refreshes=0;
w.pwaRenderBrief = async () => { refreshes++; w.eval(`window.pwaNeedCards=pwaNeedsYou({role:'adult',situations:mindSituations},new Date());`);
  d.querySelector('main').innerHTML=w.pwaNeedCards.map(w.pwaNeedRowHtml).join(''); };
w.fetch = async (url,opts) => {
  if (!opts) { assert.equal(url,'ingress/api/situations?kinds=finding,insight,mission'); return {ok:true,json:async()=>({situations:[]})}; }
  posted.push({url,body:JSON.parse(opts.body)});return {ok:true,json:async()=>({status:'success'})};};
async function run() {
  w.renderMind=()=>{}; w.applyViewVisibility=()=>{};
  let paints=0; w.pwaPaintBrief=()=>{paints++;};
  w.fetch=async url=>{
    assert.equal(url,'ingress/api/situations?kinds=finding,insight,mission');
    return {ok:true,json:async()=>({situations:[situation]})};
  };
  await w.fetchMind();
  assert.equal(w.eval('mindSituations[0].mission_ask.ask'),'plan');
  assert.equal(paints,1,'an already-mounted Needs-you card must repaint from the new feed');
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
  const answer = w.pwaNeedsYou({role:'adult',situations:[interview]},now)[0];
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


if __name__ == '__main__':
    unittest.main()
