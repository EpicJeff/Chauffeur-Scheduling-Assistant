"""Execute the shared eve rows, chat dispatch, School loader and review player in Node.

No browser, providers or household data. Node scratch files live under TEMP.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def app_function(name):
    source = (ROOT / 'templates/app.html').read_text(encoding='utf-8')
    start = source.index('        function ' + name + '(')
    end = source.index('\n        function ', start + 1)
    return source[start:end]


DRIVER = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const input = JSON.parse(require('node:fs').readFileSync(process.argv[2], 'utf8'));
let role = 'parent', calls = [], response = {test_id:'review-1', questions:[{id:'q1',prompt:'Clouds?'}]};
let fail = false, failStatus = 500, failDetail = 'Try again later.', resolveRequest, defer = false, alerts = [], requests = [];
const buttons = [];
class Body {
 constructor(){this.html='';this.nodes={};}
 set innerHTML(html){this.html=html;this.nodes={};}
 get innerHTML(){return this.html;}
 querySelectorAll(selector){return selector==='[data-study-pick-unit]:checked' ? [{value:'unit-clouds'}] : [];}
 querySelector(selector){
  const marker=selector.replace(/^\[|\]$/g,'');
  if(!this.html.includes(marker))return null;
  if(!this.nodes[selector]){
   const tag=this.html.match(new RegExp('<button[^>]*'+marker+'[^>]*>'))?.[0]||'';
   this.nodes[selector]={disabled:/\sdisabled(?:\s|>|=)/.test(tag),onclick:null,focus:()=>{}};
  }
  return this.nodes[selector];
 }
}
const body = new Body(), school = new Body();
const context={console,Date,Map,Set,Number,JSON,Array,Math,encodeURIComponent,
 selectedMemberId:'parent',apiBase:'/ingress/',membersData:[{id:'kid',name:'Pip',role:'child'}],
 currentMemberRole:()=>role,pwaIsAdult:()=>role!=='child',
 mfEscape:v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;'),
 showGlobalAlert:m=>alerts.push(m),
 document:{getElementById:id=>id==='pwa-study-body'?body:id==='pwa-school-body'?school:id==='pwa-study-overlay'?{}:null,
  querySelectorAll:()=>buttons},
 fetch:async(url,opts)=>{
  requests.push([url,opts]);
  if(url.includes('kid-tasks'))return {ok:true,json:async()=>[]};
  calls.push([url,opts]);
  if(defer)return new Promise(resolve=>{resolveRequest=()=>resolve({ok:true,json:async()=>response});});
  if(fail)return {ok:false,status:failStatus,json:async()=>({detail:failDetail})};
  return {ok:true,json:async()=>response};
 }};
vm.createContext(context);
vm.runInContext(input.study+'\n'+input.school+'\n'+input.app,context);
const run=code=>vm.runInContext(code,context);
const row={task_id:'exam"<>',member_id:'kid',label:'Pip · Clouds quiz',action:'review'};
context.row=row;
const html=run('renderCard({kind:"study_eve",tests:[row,{...row,task_id:"pick",action:"pick_unit"}]})');
assert.ok(html.includes('Pip · Clouds quiz'));
assert.ok(run('renderStudyEveRows([{...row,label:\'Pip <clouds> "test"\'}])').includes('Pip &lt;clouds&gt; &quot;test&quot;'));
assert.equal((html.match(/data-study-eve-action=/g)||[]).length,2);
assert.ok(html.includes('Send short review')&&html.includes('Pick unit'));
assert.equal(run('renderCard({kind:"study_eve",tests:[]})'),'');
assert.equal(run('renderCard(null)'),'');
assert.equal(run('renderCard({kind:"unknown"})'),'');
const schoolRow=run('studyEveSchoolHtml({rows:[{...row,member:{name:"Pip"},ready:"shaky"}],lines:["Pip · Clouds quiz (Sky science) Thu: practice 11/14"]})');
assert.ok(!schoolRow.includes('Pip · '));
assert.ok(schoolRow.includes('Clouds quiz (Sky science) Thu: practice 11/14'));
assert.ok(schoolRow.includes('data-study-eve-surface="school"'));
assert.ok(schoolRow.includes('rounded-lg bg-gray-800 px-2.5 py-1.5'));
assert.ok(schoolRow.includes(run('STUDY_BTN_SEC')));
assert.ok(html.includes('data-study-eve-surface="card"'));
const msg={hidden:true,textContent:''};
const button=()=>({dataset:{memberId:row.member_id,taskId:row.task_id,studyEveAction:'review'},
 closest:()=>({querySelector:()=>msg})});
const b=button(), twin=button(); buttons.push(b,twin);context.btn=b;
defer=true;
const sent=run('studyEveAct(btn)');
assert.equal(b.disabled,true);assert.equal(twin.textContent,'Sending…');
await run('studyEveAct(btn)');assert.equal(calls.length,1);
resolveRequest();await sent;defer=false;
assert.equal(b.textContent,'Sent');assert.equal(twin.disabled,true);
assert.ok(run('renderCard({kind:"study_eve",tests:[row]})').includes('disabled'));
assert.equal(calls[0][0],'/ingress/api/study/tests/exam%22%3C%3E/short-review');
assert.deepEqual(JSON.parse(calls[0][1].body),{member_id:'kid'});
run('studyEveStates.clear()');response={status:'empty',message:'No questions <yet>.'};
await run('studyEveAct(btn)');assert.equal(msg.textContent,response.message);assert.equal(msg.hidden,false);
assert.equal(b.disabled,false);assert.equal(b.textContent,'Send short review');
assert.ok(run('renderStudyEveRows([row])').includes('No questions &lt;yet&gt;.'));
fail=true;await run('studyEveAct(btn)');assert.equal(alerts.pop(),'Try again later.');assert.equal(b.disabled,false);fail=false;
fail=true;failStatus=400;failDetail='This test is done or its date has passed.';
await run('studyEveAct(btn)');assert.equal(alerts.pop(),failDetail);assert.equal(b.disabled,false);fail=false;
run('pwaStudyOpenTest=(...args)=>{globalThis.opened=args}');b.dataset.studyEveAction='pick_unit';
await run('studyEveAct(btn)');assert.deepEqual([...context.opened].slice(0,2),[row.member_id,row.task_id]);
assert.equal(context.opened[2].pick_units,true);
// Execute School's loader and renderer, keeping the existing agenda/class builders out of this test.
run(`pwaSchool={owner:'kid',hidden:new Set(),tasks:[],classes:[],mode:'agenda'};
 pwaSchoolPills=()=>''; pwaSchoolClasses=()=>''; pwaSchoolAgenda=()=>''; schoolCanWrite=()=>false;`);
response={rows:[{...row,ready:'shaky'}],lines:[row.label]};
await run('pwaSchoolLoad()');assert.ok(school.innerHTML.includes('data-study-eve'));
assert.ok(requests.some(([url])=>url==='/ingress/api/study/test-eve?member_id=kid'));
response={rows:[],lines:[]};await run('pwaSchoolLoad()');assert.ok(!school.innerHTML.includes('data-study-eve'));
role='child';context.selectedMemberId='kid';const before=calls.length;
await run('pwaSchoolLoad()');assert.equal(calls.length,before);assert.ok(!school.innerHTML.includes('data-study-eve'));
assert.equal(run('studyEveSchoolHtml({rows:[row],lines:[row.label]})'),'');
// Run the real player entry, draw guards and both Short review button locations.
vm.runInContext(input.study.match(/function pwaStudyOpenTest[\s\S]*?(?=\nfunction studyApplyTestPayload)/)[0],context);
run(`pwaStudyEnsureSheet=()=>body; pwaStudyHeaderHtml=()=>'';
 studyEnsurePendingCheck=()=>{}; pwaStudyGetBody=()=>body;`);
context.body=body;
run(`pwaStudy={memberId:'kid',gen:1,stack:[]};pwaStudyGen=1;
 globalThis.state={id:1,type:'test',taskId:'exam',stage:'none',drawing:false,interactionSeq:0};pwaStudy.stack=[state];`);
await run('studyRenderTest("kid",state)');
assert.equal(body.querySelector('[data-study-short-review]').disabled,false);
response={test_id:'review-own',questions:[{id:'q1',prompt:'Clouds?'}]};defer=true;
const drawing=body.querySelector('[data-study-short-review]').onclick();
assert.equal(body.querySelector('[data-study-short-review]').disabled,true);
assert.equal(body.querySelector('[data-study-make-test]').disabled,true);
const count=calls.length;await run('studyDrawTest("kid",state)');assert.equal(calls.length,count);
resolveRequest();await drawing;defer=false;
assert.equal(run('state.stage'),'intro');assert.equal(run('state.testId'),'review-own');
assert.equal(body.querySelector('[data-study-short-review]').disabled,false);
body.querySelector('[data-study-start-test]').onclick();
assert.equal(run('state.runTestId'),'review-own');assert.equal(run('state.stage'),'run');
await run('studyDrawTest("kid",state,true)');assert.equal(calls.length,count);
run('state.stage="intro"');response={status:'empty',message:'Make a practice test first.'};
await run('studyDrawTest("kid",state,true)');assert.ok(body.innerHTML.includes(response.message));
assert.ok(body.querySelector('[data-study-new-test]'));
role='parent';assert.equal(run('studyShortReviewButton("kid",state)'),'');role='child';
// A late review response cannot change another screen or start a run there.
defer=true;response={test_id:'late',questions:[]};const late=run('studyDrawTest("kid",state,true)');
run('pwaStudyGen++');resolveRequest();await late;defer=false;assert.equal(run('state.testId'),'review-own');
// My Day uses the saved review identity, even after a newer practice draw exists.
const day=run('renderStudyReviewRows([{task_id:"exam",test_id:"saved-review",label:"Short review: Sky science, 5 questions"}],"kid")');
assert.ok(day.includes('Short review: Sky science, 5 questions'));
assert.ok(day.includes('saved-review'));assert.equal(run('renderStudyReviewRows([],"kid")'),'');
assert.ok(day.includes('Start your short review'));
role='parent';
const parentDay=run('renderStudyReviewRows([{task_id:"exam",test_id:"saved-review",label:"Short review: Clouds quiz, 5 questions"}],"kid")');
assert.ok(parentDay.includes('Sent'));
assert.ok(!parentDay.includes('onclick')&&!parentDay.includes('<button')&&!parentDay.includes('Start'));
role='child';
response={test_id:'saved-review',questions:[{id:'q1',prompt:'Clouds?'}]};
run('pwaStudyOpenReview("kid","exam","saved-review")');
await new Promise(r=>setImmediate(r));
assert.ok(calls.at(-1)[0].includes('test_id=saved-review'));
assert.equal(run('pwaStudyTopFrame().testId'),'saved-review');
// A Pick unit tap must still open the existing picker when an older draw exists.
run(`studyFetchJson=async path=>path.startsWith('units?') ? [{id:'unit-clouds',name:'Clouds'}]
 : {test_id:'older-practice',questions:[{id:'q1',prompt:'Clouds?'}]};
 pwaStudyOpenTest('kid','exam',{pick_units:true});`);
await new Promise(r=>setImmediate(r));
assert.equal(run('pwaStudyTopFrame().stage'),'pick_units');
await body.querySelector('[data-study-save-units]').onclick();
await new Promise(r=>setImmediate(r));
assert.equal(run('pwaStudyTopFrame().stage'),'intro');
// Execute the settings load/save methods with the same defaults and clamps as the controls.
context.window={chfBase:'/ingress/'};
vm.runInContext(input.settings,context);
run('globalThis.settings=schoolPage();settings.fetchCalendarMetadata=()=>{};settings.postSettings=async data=>{globalThis.saved=data}');
response={study_daily_calls:12,study_eve_days_before:7,study_review_questions:15};
await run('settings.loadSettings()');assert.equal(run('settings.studyEveDaysBefore'),7);assert.equal(run('settings.studyReviewQuestions'),15);
run('settings.studyEveDaysBefore=0;settings.studyReviewQuestions=99');await run('settings.saveStudy()');
assert.equal(context.saved.study_eve_days_before,1);assert.equal(context.saved.study_review_questions,15);
run('settings.studyEveDaysBefore="";settings.studyReviewQuestions=""');await run('settings.saveStudy()');
assert.equal(context.saved.study_eve_days_before,1);assert.equal(context.saved.study_review_questions,5);
response={};await run('settings.loadSettings()');assert.equal(run('settings.studyEveDaysBefore'),1);assert.equal(run('settings.studyReviewQuestions'),5);
console.log('PASS shared eve rows, chat actions, School visibility, draw guards and saved-review player');
"""


if __name__ == '__main__':
    settings = (ROOT / 'templates/school.html').read_text(encoding='utf-8')
    settings = settings[settings.index('        function schoolPage()'):settings.index('    </script>', settings.index('        function schoolPage()'))]
    settings = (ROOT / 'static/school_standards.js').read_text(encoding='utf-8') + '\n' + settings.replace('{{ (school_word_defaults or {})|tojson }}', '{}')
    payload = dict(study=(ROOT / 'static/pwa_study.js').read_text(encoding='utf-8'),
                   school=(ROOT / 'static/pwa_school.js').read_text(encoding='utf-8'),
                   settings=settings,
                   app=app_function('renderCard') + '\n' + app_function('renderStudyReviewRows'))
    # An async function wrapper keeps this a plain Node script on supported Node versions.
    with tempfile.TemporaryDirectory(prefix='chauffeur_eve_js_') as temp:
        driver = Path(temp) / 'test.cjs'
        data = Path(temp) / 'input.json'
        driver.write_text('(async()=>{\n' + DRIVER + '\n})().catch(e=>{console.error(e);process.exit(1)});', encoding='utf-8')
        data.write_text(json.dumps(payload), encoding='utf-8')
        result = subprocess.run(['node', str(driver), str(data)], text=True, encoding='utf-8', capture_output=True, timeout=60)
        print(result.stdout + result.stderr)
        sys.exit(result.returncode)
