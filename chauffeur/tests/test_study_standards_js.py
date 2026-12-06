"""Run standards renderers and page actions in Node, using only invented data."""
import ast
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

DRIVER = r'''
const assert = require('node:assert/strict'), vm = require('node:vm');
const input = JSON.parse(require('node:fs').readFileSync(process.argv[2], 'utf8'));
let role = 'parent', requests = [], response = {}, fail = false, deferred, resolveRequest, alerts = [];
const escape = v => String(v ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;')
 .replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
class Body {
 constructor() { this.html=''; this.nodes={}; }
 set innerHTML(value) { this.html=value; this.nodes={}; this.removes=null; this.codes=null; }
 get innerHTML() { return this.html; }
 querySelector(selector) {
  const marker=selector.replace(/^\[|\]$/g,'');
  if(!this.html.includes(marker)) return null;
  return this.nodes[selector] ||= {disabled:false, onclick:null, hidden:true, textContent:''};
 }
 querySelectorAll(selector) {
  if(selector === '[data-study-standard-code]') return this.codes ||= [...this.html.matchAll(/data-study-standard-code="([^"]+)"/g)]
   .map(m=>({dataset:{studyStandardCode:m[1]},attributes:{'aria-expanded':'false'},
     getAttribute(k){return this.attributes[k]},setAttribute(k,v){this.attributes[k]=v}}));
  if(selector !== '[data-study-standard-remove]') return [];
  return this.removes ||= [...this.html.matchAll(/data-study-standard-remove="([^"]+)"/g)]
   .map(m=>({dataset:{studyStandardRemove:m[1]},disabled:false}));
 }
}
const body=new Body();
const context={console,Date,URL,Set,Map,Number,JSON,Array,Math,encodeURIComponent,
 window:{chfBase:'/ingress/'}, currentMemberRole:()=>role, mfEscape:escape,
 document:{getElementById:()=>({})}, showGlobalAlert:m=>alerts.push(m),
 promptConfirm:async()=>true,
 fetch:async(url,options)=>{
  requests.push([url,options]);
  if(deferred) { await new Promise(resolve=>resolveRequest=resolve); deferred=false; }
  return {ok:!fail,json:async()=>response};
 }};
vm.createContext(context);
vm.runInContext(input.standards+'\n'+input.study+'\n'+input.settings+'\n'+input.config,context);
const run=code=>vm.runInContext(code,context);
assert.deepEqual(JSON.parse(run('JSON.stringify(SCHOOL_SUBJECTS)')),input.subjects);
assert.equal(run('Object.keys(SCHOOL_STATES).length'),51);
assert.equal(run('SCHOOL_GRADES.length'),13);
context.info={source:'api:demo',state:'TN',subject:'Science',grade:'7',standards:[{code:'7.DEMO.1',text:'Water changes state.'}],read_at:'2026-12-01T12:00:00Z',has_key:false,status:''};
let html=run('schoolStandardsCard(info)');
assert.ok(html.includes('Tennessee · Science · Grade 7')&&html.includes('1 standard'));
assert.ok(!html.includes('data-standards-action="lookup"'));
assert.ok(html.includes('Change link')&&html.includes('Refresh')&&html.includes('Remove'));
assert.ok(!html.includes('<input')&&!html.includes('Add standards link'));
context.info.has_key=true;
html=run('schoolStandardsCard(info,{sets:[{id:"a",title:"First set"},{id:"b",title:"Second <set>"}]})');
assert.ok(html.includes('Look up')&&html.includes('data-set-id="a"')&&html.includes('Second &lt;set&gt;'));
for(const status of ['no key','not found','refused','error']) {
 context.info.status=status;assert.ok(run('schoolStandardsCard(info)').includes(status));
}
context.info.source='link:https://curriculum.example/grade';
assert.ok(run('schoolStandardsCard(info,{busy:true})').includes('curriculum.example'));
assert.ok(run('schoolStandardsCard(info,{busy:true})').includes('Reading standards'));
assert.ok(run('schoolStandardsCard(null,{error:"offline"})').includes('Retry'));
context.rows=[{code:'7.DEMO.1',text:'Water <changes> "state".'},{code:'7.DEMO.2',text:'Ice melts.'}];
for(const role of ['parent','adult','child','helper']) {
 context.role=role;html=run('studyUnitStandardsHtml(rows,role)');
 assert.ok(html.includes('Standards:')&&!html.includes('<details')&&html.includes('flex flex-wrap items-center gap-x-1.5 gap-y-3'));
 assert.equal((html.match(/data-study-standard-text/g)||[]).length,1);
 assert.equal((html.match(/data-study-standard-code=/g)||[]).length,2);
 assert.ok(/data-study-standard-code=[\s\S]*?class="relative -m-2 mr-0 p-2"/.test(html));
 assert.ok(!html.includes('Water <changes>'));
 assert.equal(html.includes('data-study-standard-remove'),['parent','adult'].includes(role));
 if(['parent','adult'].includes(role)) assert.ok(html.includes('\u00d7</span></button>')&&html.includes('aria-label="Remove 7.DEMO.1"'));
}
assert.equal(run('studyUnitStandardsHtml([],"parent")'),'');
assert.equal(run('studyStandardTag("canvas")'),'');
html=run('studySectionHtml({heading:"Water",bullets:["One","Two"],bullet_points:[["s"],["c"]]},["s"])');
assert.equal((html.match(/data-study-standard-tag/g)||[]).length,1);

// Real unit renderer includes the standards and point tag, binds removal and
// drops stale completion updates when the user has left the unit.
context.body=body;
context.detail={unit:{id:'u',name:'Water'},standards:context.rows,
 sections:[{heading:'Water',bullets:['Water changes state.'],bullet_points:[['s']]}],
 standard_point_ids:['s'],cards:[{id:'c',source:'standard'}],materials:[
 {id:'standard',source:'standard',title:'From standards',position:0},
 {id:'canvas',source:'canvas',title:'Lesson',position:1},
 {id:'scan',source:'scan',title:'Worksheet',position:2}]};
run(`pwaStudy={memberId:'kid',stack:[]}; pwaStudyGen=1;
 globalThis.frame={id:1,unitId:'u'};pwaStudy.stack=[frame];
 pwaStudyGetBody=()=>body;pwaStudyHeaderHtml=()=>'';studyEnsurePendingCheck=()=>{};
 globalThis.studyRequests=[];studyFetchJson=async(path,options)=>{studyRequests.push([path,options]);return detail;};`);
await run('studyRenderUnit("kid",frame)');
assert.ok(body.innerHTML.includes('data-study-standards')&&body.innerHTML.includes('From the standard'));
const codes=body.querySelectorAll('[data-study-standard-code]'), text=body.querySelector('[data-study-standard-text]');
codes[0].onclick();assert.equal(text.textContent,'Water <changes> "state".');assert.equal(text.hidden,false);
codes[1].onclick();assert.equal(text.textContent,'Ice melts.');assert.equal(codes[0].getAttribute('aria-expanded'),'false');
codes[1].onclick();assert.equal(text.hidden,true);assert.equal(text.textContent,'');
const standardRow=body.innerHTML.split('data-study-material-id="standard"')[1].split('data-study-material-id="canvas"')[0];
assert.ok(!standardRow.includes('data-study-line-btn')&&!standardRow.includes('data-study-ws-')&&!standardRow.includes('Hide'));
assert.equal((body.innerHTML.match(/data-study-line-btn/g)||[]).length,2);
assert.ok(body.innerHTML.includes('data-study-ws-delete'));
await body.querySelectorAll('[data-study-standard-remove]')[0].onclick();
assert.equal(run('studyRequests.find(r=>r[1]?.method==="DELETE")[1].method'),'DELETE');
assert.ok(run('studyRequests.find(r=>r[1]?.method==="DELETE")[0]').includes('units/u/standards/7.DEMO.1?member_id=kid'));
role='child';body.removes=null;await run('studyRenderUnit("kid",frame)');
assert.ok(!body.innerHTML.includes('data-study-standard-remove'));
role='parent';context.detail.standards=[];await run('studyRenderUnit("kid",frame)');
assert.ok(!body.innerHTML.includes('data-study-standards'));

// Page actions issue the route's actual field names and preserve busy/error states.
run('globalThis.page=schoolPage();page.kids=[];globalThis.cls={id:"class/a"};');
context.response=response={subject:'Science',subject_guess:'Science',has_key:true,standards:[]};
await run('page.loadStandards(cls)');assert.ok(requests.at(-1)[0].includes('class%2Fa/standards'));
assert.equal(run('page.standardsLinkVisible(cls)'),true);
run('cls.standardsInfo.source="api:chosen"');
assert.equal(run('page.standardsLinkVisible(cls)'),false);
context.event={target:{closest:()=>({dataset:{standardsAction:'change-link'}})}};
const beforeChange=requests.length;await run('page.standardsClick(null,cls,event)');
assert.equal(requests.length,beforeChange);assert.equal(run('page.standardsLinkVisible(cls)'),true);
run('cls.standardsUrl="https://curriculum.example/typed"');
context.response=response={source:'api:chosen',subject:'Science',has_key:true,standards:[]};
await run('page.loadStandards(cls)');run('page.standardsCard(cls)');
assert.equal(run('cls.standardsUrl'),'https://curriculum.example/typed');
assert.equal(run('page.standardsLinkVisible(cls)'),true);
context.event={target:{closest:()=>({dataset:{standardsAction:'cancel-link'}})}};
const beforeCancel=requests.length;await run('page.standardsClick(null,cls,event)');
assert.equal(requests.length,beforeCancel);assert.equal(run('cls.standardsEditingLink'),false);
assert.equal(run('cls.standardsUrl'),'');assert.equal(run('page.standardsLinkVisible(cls)'),false);
assert.equal(run('cls.standardsInfo.source'),'api:chosen');
response={status:'ok',sets:[{id:'a',title:'First'},{id:'b',title:'Second'}]};
await run('page.changeStandards(cls,"standards/lookup",{},"POST")');
assert.equal(run('cls.standardsSets.length'),2);assert.equal(run('cls.standardsStatus'),'Choose a standards set');
response={status:'refused'};await run('page.changeStandards(cls,"standards/pick",{set_id:"a"},"POST")');
assert.ok(requests.some(([url,opts])=>url.endsWith('/pick')&&JSON.parse(opts.body).set_id==='a'));
assert.ok(run('page.standardsCard(cls)').includes('refused'));
response={status:'applied'};
run('cls.standardsUrl="https://curriculum.example/input"');
context.event={target:{closest:()=>({dataset:{standardsAction:'link'}})}};
await run('page.standardsClick(null,cls,event)');
assert.ok(requests.some(([url,opts])=>url.endsWith('/standards/link')&&JSON.parse(opts.body).url==='https://curriculum.example/input'));
assert.equal(run('cls.standardsEditingLink'),false);assert.equal(run('cls.standardsUrl'),'');
run('cls.standardsEditingLink=true;cls.standardsUrl="unfinished"');
response={status:'cleared'};await run('page.changeStandards(cls,"",{},"DELETE")');
assert.equal(run('cls.standardsEditingLink'),false);assert.equal(run('cls.standardsUrl'),'');
deferred=true;
const pending=run('page.changeStandards(cls,"standards/link",{url:"https://curriculum.example/"},"POST")');
assert.equal(run('cls.standardsBusy'),true);assert.ok(run('page.standardsCard(cls)').includes('Reading standards'));
const count=requests.length;await run('page.changeStandards(cls,"standards/refresh",{},"POST")');assert.equal(requests.length,count);
resolveRequest();await pending;assert.equal(run('cls.standardsBusy'),false);
fail=true;response={detail:'not found'};await run('page.changeStandards(cls,"standards/refresh",{},"POST")');
assert.equal(run('cls.standardsError'),'not found');fail=false;
response={standards_api_key_set:true,standards_api_key:'must-not-fill',school_state:'TN'};
run('page.fetchCalendarMetadata=()=>{}');await run('page.loadSettings()');
assert.equal(run('page.standardsApiKey'),'');assert.equal(run('page.standardsKeySet'),true);
run('page.postSettings=async p=>{globalThis.saved=p;return true};page.standardsApiKey="invented-new-key"');
await run('page.saveStandardsKey(false)');assert.equal(run('saved.standards_api_key'),'invented-new-key');
assert.equal(run('page.standardsApiKey'),'');assert.equal(run('page.standardsKeySet'),true);
await run('page.saveStandardsKey(true)');assert.equal(run('saved.standards_api_key'),'');assert.equal(run('page.standardsKeySet'),false);
run('page.schoolState="TN"');await run('page.saveStandardsState()');assert.equal(run('saved.school_state'),'TN');
response={grade:'K'};run('globalThis.kid={id:"kid",grade:"7"};page.loadClasses=async()=>{}');
await run('page.saveGrade(kid,"K")');assert.equal(run('kid.grade'),'K');assert.equal(JSON.parse(requests.at(-1)[1].body).grade,'K');
response={grade:null};await run('page.saveGrade(kid,"")');assert.equal(JSON.parse(requests.at(-1)[1].body).grade,null);
run('globalThis.member={id:"kid",school_grade_current:"7"};globalThis.select={value:"8"};globalThis.editor={...configMethods,apiBase:"/"}');
response={grade:'8'};await run('editor.saveMemberGrade(member,select)');assert.equal(run('member.school_grade_current'),'8');
fail=true;response={detail:'refused'};run('select.value="9"');await run('editor.saveMemberGrade(member,select)');assert.equal(run('select.value'),'8');
assert.equal(run('member.gradeBusy'),false);
console.log('PASS standards card, unit renderer, role controls, tags, busy guards and page saves');
'''


if __name__ == '__main__':
    css = (ROOT / 'static/pwa_shell.css').read_text(encoding='utf-8')
    scope = ':is([data-audience="adult"], [data-child-stage]) .pwa-sheet [data-study-standards] '
    reset = re.search(re.escape(scope + 'button,') + r'\s*'
                      + re.escape(scope + 'button:not(:disabled):hover') + r'\s*\{([^}]+)\}', css)
    assert reset, 'Standards reset must override adult, child-stage and hover sheet buttons'
    for declaration in ('min-height: 0', 'padding: 8px', 'margin: -8px', 'border: 0',
                        'border-radius: 999px', 'background: transparent', 'font: inherit', 'line-height: inherit'):
        assert declaration in reset[1], declaration
    for hook, margin in (('code', 'margin-right: 0'), ('remove', 'margin-left: 0')):
        selector = scope + '[data-study-standard-' + hook + ']'
        rule = re.search(re.escape(selector + ',') + r'\s*'
                         + re.escape(selector + ':not(:disabled):hover') + r'\s*\{([^}]+)\}', css)
        assert rule and margin in rule[1], 'Code and remove hit areas must not overlap'
    settings = (ROOT / 'templates/school.html').read_text(encoding='utf-8')
    assert re.search(r'<template x-if="c.standardsEditingLink">\s*<button[^>]+data-standards-action="cancel-link"', settings)
    assert 'x-model="c.standardsUrl"' in settings and '<template x-if="standardsLinkVisible(c)">' in settings
    assert '<div x-html="standardsCard(c)"></div>' in settings
    settings = settings[settings.index('        function schoolPage()'):settings.index('    </script>', settings.index('        function schoolPage()'))]
    settings = settings.replace('{{ (school_word_defaults or {})|tojson }}', '{}')
    config = (ROOT / 'templates/config.html').read_text(encoding='utf-8')
    method = re.search(r'async saveMemberGrade\(member, select\) \{.*?^                \},', config, re.M | re.S).group(0)
    tree = ast.parse((ROOT / 'services/standards.py').read_text(encoding='utf-8'))
    subjects = ast.literal_eval(next(n.value for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'SUBJECTS' for t in n.targets)))
    payload = dict(study=(ROOT / 'static/pwa_study.js').read_text(encoding='utf-8'),
                   standards=(ROOT / 'static/school_standards.js').read_text(encoding='utf-8'),
                   settings=settings, config='const configMethods = {' + method + '};', subjects=subjects)
    with tempfile.TemporaryDirectory(prefix='chauffeur_standards_js_') as folder:
        driver, data = Path(folder) / 'test.cjs', Path(folder) / 'input.json'
        driver.write_text('(async()=>{\n' + DRIVER + '\n})().catch(e=>{console.error(e);process.exit(1)});', encoding='utf-8')
        data.write_text(json.dumps(payload), encoding='utf-8')
        result = subprocess.run(['node', str(driver), str(data)], text=True, encoding='utf-8', capture_output=True, timeout=60)
        print(result.stdout + result.stderr)
        sys.exit(result.returncode)
