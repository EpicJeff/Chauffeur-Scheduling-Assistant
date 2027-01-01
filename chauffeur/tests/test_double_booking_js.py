"""Run the shared double-booking builder and click path in Node."""
import pathlib
import json
import ast
import sys
from unittest.mock import MagicMock, Mock
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = r"""
const assert = require('assert');
global.window = global;
require(process.argv[1]);
const D = DoubleBooking;
const r = {key:'key/Quoted', person_id:'p', person_name:'Sam', date:'2027-01-07', state:'open',
 options:[{event_id:'SoccerID',title:'Soccer',start:'2027-01-07T17:00:00'},
 {event_id:'PianoID',title:'Piano',start:'2027-01-07T17:15:00'}], assumed:['SoccerID']};
const data = {double_bookings:[r],events:[{id:'copy',original_event_id:'SoccerID'}],passengers:[{id:'p',name:'Sam'}]};
for(const id of ['SoccerID','SoccerID_dropoff','SoccerID_pickup','SoccerID_unrolled_1_pickup','copy']) assert.equal(D.recordsFor(data,id).length,1,id);
assert.equal(D.recordsFor({},'absent').length,0);
let html = D.panelHtml(r,{canAnswer:true});
assert(html.includes('Which one is Sam going to on Thursday?'));
assert(html.includes('Going to Soccer \u00b7 5:00 PM'));
assert(html.includes('For now Sam is down for Piano.'));
assert.equal((html.match(/<button/g)||[]).length,2);
assert(!D.panelHtml(r,{canAnswer:false}).includes('<button'));
assert(D.panelHtml(r,{canAnswer:false}).includes('<span>or</span>')); assert(!D.panelHtml(r,{canAnswer:false}).includes('Going to'));
assert.equal((D.panelHtml({...r, options:[...r.options,{event_id:'c',title:'Third',start:r.options[0].start}]},{canAnswer:true}).match(/<button/g)||[]).length,3);
const settled = {...r,state:'settled',picked:'PianoID',not_going:['SoccerID']};
assert(D.panelHtml(settled,{canAnswer:true}).includes('Sam is going to Piano, not Soccer.'));
assert(D.panelHtml(settled,{canAnswer:true}).includes('Undo'));
assert(!D.panelHtml(settled,{canAnswer:false}).includes('<button'));
html = D.panelHtml({...r,options:[{event_id:'a\"',title:`<b>"O'Neil"</b>`,start:r.options[0].start}]},{canAnswer:true});
assert(!html.includes('<b>')); assert(html.includes('&lt;b&gt;&quot;O&#39;Neil&quot;&lt;/b&gt;'));
assert(!html.includes('onclick'));
assert.deepEqual(D.notGoing({not_going:['p','missing']},data),['Sam']);
const gapRecord={...r,options:r.options.map(o=>({...o,conflicts_with:[o.event_id==='SoccerID'?'PianoID':'SoccerID']})),assumed:[]};
const gap={id:'SoccerID',calendar_ids:['p']};
const gapData={...data,double_bookings:[gapRecord],assignments:{PianoID:'driver'}};
assert(D.explainsUnassigned(gap,gapData));
assert(!D.explainsUnassigned({...gap,calendar_ids:['p','other']},gapData));
assert(!D.explainsUnassigned(gap,{...gapData,assignments:{}}));

(async()=>{
 const button = {dataset:{dbAction:'choose',eventId:'SoccerID'},disabled:false};
 const panel = {dataset:{dbKey:r.key,canAnswer:'true'},outerHTML:'original',querySelectorAll:()=>[button]};
 const el = {contains:()=>true};
 button.closest = s => s==='[data-db-action]' ? button : panel;
 let calls=[],messages=[],changes=[];
 global.showGlobalAlert = m=>messages.push(m);
 global.fetch = async (url,opts)=>{ calls.push([url,opts]); assert(button.disabled); return {ok:true,json:async()=>({record:settled,message:'Saved'})}; };
 D.bind(el,{data,base:'/ingress/',headers:()=>({'X-Member-Token':'test'}),onChange:r=>changes.push(r)});
 await el.onclick({target:button});
 assert.equal(calls[0][0],'/ingress/api/double-bookings/key%2FQuoted/choose');
 assert.equal(JSON.parse(calls[0][1].body).event_id,'SoccerID');
 assert.equal(calls[0][1].headers['X-Member-Token'],'test');
 assert(panel.outerHTML.includes('Undo')); assert.equal(changes.length,1); assert.equal(messages[0],'Saved');
 button.dataset.dbAction='undo'; await el.onclick({target:button}); assert(calls[1][0].endsWith('/undo'));
 panel.outerHTML='unchanged'; global.fetch=async()=>({ok:false,json:async()=>({detail:'Try again'})});
 await el.onclick({target:button}); assert.equal(panel.outerHTML,'unchanged'); assert.equal(button.disabled,false); assert.equal(messages.at(-1),'Try again');
 console.log('double_booking.js: lookup, panels, escaping, choose, undo and failures passed');
})().catch(e=>{console.error(e);process.exit(1)});
"""

if __name__ == '__main__':
    subprocess.run(['node', '-e', SCRIPT, str(ROOT / 'static/double_booking.js')], check=True)
    app = (ROOT / 'templates/app.html').read_text(encoding='utf-8')
    dash = (ROOT / 'templates/dashboard.html').read_text(encoding='utf-8')
    cal = (ROOT / 'templates/components/family_calendar.html').read_text(encoding='utf-8')
    phone_block = app[app.index("            const db = document.getElementById('em-double-booking');"):]
    phone_block = phone_block[:phone_block.index("            document.getElementById('em-time')")]
    dash_block = dash[dash.index('            const dbRecords = window.DoubleBooking'):]
    dash_block = dash_block[:dash_block.index("            document.getElementById('ignore-event-btn')")]
    cal_block = cal[cal.index('    const dbData = props.doubleBookingData'):]
    cal_block = cal_block[:cal_block.index('    const ev = {')]
    chips = app[app.index('        function familyDriverChips(card,'):app.index('        function renderFamilyCard(card)')]
    shell = (ROOT / 'static/pwa_shell.js').read_text(encoding='utf-8')
    event_row = shell[shell.index('function pwaEventRow('):shell.index('function pwaAttention()')]
    timeline = (ROOT / 'templates/components/schedule_timeline.html').read_text(encoding='utf-8')
    badge_block = timeline[timeline.index('                        const evOptional ='):timeline.index('                        let isAssignedToThisColumn =')]
    render_card = app[app.index('        function renderCard(card, msgKey)'):app.index('        function builtMessageCardAllowed()')]
    probe = r'''
const assert = require('assert'); global.window = global;
require(process.argv[1]);
global.location = {search:''}; global.chfAdminSession=()=>({id:'parent'});
const record={key:'k',person_name:'Sam',state:'open',date:'2027-01-07',options:[{event_id:'EventID',title:'Soccer',start:'2027-01-07T17:00:00'}]};
const scheduleData = {events:[{id:'EventID'}],double_bookings:[record]};
let db = {innerHTML:''}, binding;
const document = {getElementById:()=>db,addEventListener:()=>{}};
const originalBind=DoubleBooking.bind; DoubleBooking.bind=(el,ctx)=>{binding=ctx;};
const ev={id:'EventID'}, clicked=ev, currentData=scheduleData;
const isReadOnly=false,isKiosk=false,apiBase='/ingress/';
let role='parent',refetched=0;
const currentMemberRole=()=>role,memberToken=()=>'phone-token',fetchSchedule=()=>{refetched++;};
let currentView='family'; const renderMyDay=async()=>{};
REFRESH_AFTER
eval(PHONE); assert(db.innerHTML.includes('<button')); assert.equal(binding.headers()['X-Member-Token'],'phone-token'); binding.onChange(); assert.equal(refetched,1);
for (const viewer of ['child','helper','guest']) {role=viewer; eval(PHONE); assert(!db.innerHTML.includes('<button'));}
location.search='?panel=true'; role='parent'; eval(PHONE); assert(!db.innerHTML.includes('<button')); location.search='';
eval(DASH); assert(db.innerHTML.includes('Double-booked')); binding.onChange(); assert.equal(refetched,2);
const props={doubleBookingData:scheduleData},evObj={id:'EventID'},inst={opts:{base:'/ingress/'},cal:{refetchEvents:()=>{refetched++;}}};
eval(CAL); assert(db.innerHTML.includes('Which one')); binding.onChange(); assert.equal(refetched,3);
props.doubleBookingData={}; eval(CAL); assert.equal(db.innerHTML,'');
eval(CHIPS);
const driversData=[{id:'d1',name:'Dana',color_code:'#123456'}];
const two={key:'k2',person_id:'1',person_name:'Sam',state:'open',date:'2027-01-07',assumed:[],not_going:[],options:[
  {event_id:'soccer',title:'Soccer',conflicts_with:['piano']},{event_id:'piano',title:'Piano',conflicts_with:['soccer']}]};
const gapData=(assignments,people)=>({events:[{id:'soccer',calendar_ids:['1']},{id:'piano',calendar_ids:people}],double_bookings:[two],
  passengers:[{id:'1',calendar_ids:[]},{id:'2',calendar_ids:[]}],assignments,true_unassigned:['piano']});
function chipsWith(d, card) { const saved={...scheduleData}; Object.keys(scheduleData).forEach(k=>delete scheduleData[k]); Object.assign(scheduleData,d);
  const out=familyDriverChips(card); Object.keys(scheduleData).forEach(k=>delete scheduleData[k]); Object.assign(scheduleData,saved); return out; }
const gap={id:'piano',isUnassigned:true,driverIds:new Set()};
const explained=chipsWith(gapData({soccer:'d1'},['1']),gap);
assert(explained.includes('Double-booked')&&!explained.includes('NEEDS DRIVER'),'the question replaces the alarm it explains');
const real=chipsWith(gapData({soccer:'d1'},['1','2']),gap);
assert(real.includes('Double-booked')&&real.includes('NEEDS DRIVER'),'somebody else still needs the ride: the alarm stays');
const covered=chipsWith(gapData({soccer:'d1'},['1']),{id:'soccer',isUnassigned:false,driverIds:new Set(['d1'])});
assert(covered.includes('Double-booked')&&covered.includes('Dana'),'a covered event keeps its driver');
assert(familyDriverChips({id:'EventID',optional_decision:'skip',not_going:['p']}).includes('Not going'));
assert(!familyDriverChips({id:'EventID',optional_decision:'skip',not_going:['p']}).includes('DRIVER'));
eval(CARD);
const mfEscape=DoubleBooking.escape;
const proposal={kind:'action_proposal',action_type:'choose_double_booking',proposal_id:'proposal',status:'proposed',actions:[{act:'choose:MiXeD_ID',label:'Going to Soccer'}]};
const rendered=renderCard(proposal); assert(rendered.includes('data-proposal-act="choose:MiXeD_ID"'));
role='child'; assert(!renderCard(proposal).includes('<button')); assert(renderCard(proposal).includes('Going to Soccer')); role='parent';
require(process.argv[2]);
assert.equal(Situations.verbLabel('go_to'),'Going to');
const opts=[{id:'go_to:MiXeD',verb:'go_to',label:'Going to Soccer'},{id:'go_to:Other',verb:'go_to',label:'Going to Piano'}];
const finding=Situations.cardHtml({kind:'finding',id:'f',title:'Double-booked',options:opts,next_step:opts[0]}, {canWrite:true});
assert(finding.includes('Going to Soccer')); assert(finding.includes('Going to Piano'));
function badgeFor(ev) {const unassigned=['EventID'], c_id='driver'; const data=scheduleData; return eval(BADGE + '\nJSON.stringify({badgeHtml,borderClass})');}
const quiet=badgeFor({id:'EventID',optional_decision:'skip',not_going:['p'],app_config:{is_optional:true}});
assert(quiet.includes('Not going')); assert(!quiet.includes('No Driver')); assert(!quiet.includes('Skipped today')); assert(quiet.includes('opacity-60'));
assert(badgeFor({id:'EventID'}).includes('No Driver'));
// The phone's Plan block prints only the first part of data-meta: the note must lead it.
const formatTime=()=>'10:00 AM', pwaLocalIso=x=>x, pwaAgendaRow=o=>o.attrs; eval(EVENTROW);
const metaOf=card=>/data-meta="([^"]*)"/.exec(pwaEventRow({title:'T',end:'2027-01-07T18:00:00',note:familyAttendanceNote(card)},'2027-01-07T17:00:00',false,'',''))[1];
assert.equal(metaOf({id:'EventID'}),'Double-booked \u00b7 Until 10:00 AM');
assert.equal(metaOf({id:'EventID',optional_decision:'skip',not_going:['p']}),'Not going \u00b7 Until 10:00 AM');
assert.equal(metaOf({id:'Other'}),'Until 10:00 AM');
console.log('dashboard, calendar, phone panels, attendance chips, chat case, finding options and timeline badges: passed');
'''
    for name, block in [('PHONE', phone_block), ('DASH', dash_block), ('CAL', cal_block), ('CHIPS', chips), ('CARD', render_card), ('BADGE', badge_block), ('EVENTROW', event_row)]:
        probe = probe.replace(name, json.dumps(block))
    refresh = app[app.index('        async function refreshAfterDoubleBooking()'):app.index('        async function undoDoubleBooking(')]
    probe = probe.replace('REFRESH_AFTER', refresh)
    subprocess.run(['node', '-e', probe, str(ROOT / 'static/double_booking.js'), str(ROOT / 'static/situations.js')], check=True)


    # Execute the opt-in capture branch with mock pages; no browser is launched.
    sys.path.insert(0, str(ROOT))
    from tools.demo_seed import double_booked_schedule
    base_schedule = {'events':[dict(id='first', title='Moonkite team practice',
        start='2027-01-07T09:00:00', end='2027-01-07T10:00:00', location='Pretend Meadow')],
        'assignments':{'first':'d0'}}
    seeded = double_booked_schedule(base_schedule)
    assert len(base_schedule['events']) == 1 and 'double_bookings' not in base_schedule
    assert len(seeded['double_bookings'][0]['options']) == 2
    tree = ast.parse((ROOT / 'tools/demo_capture.py').read_text(encoding='utf-8'))
    branch = next(n for n in ast.walk(tree) if isinstance(n, ast.If)
        and ast.unparse(n.test) == "'double-booked' in shots")
    desktop = MagicMock()
    save = Mock()
    served = Mock()
    served.url.side_effect = lambda path: 'http://demo.invalid/' + path
    scope = dict(shots=['double-booked'], data={'schedule':base_schedule}, desktop=desktop, served=served,
        setup_page=Mock(), save=save, goto_retry=Mock(), DEMO_TIMEZONE='America/New_York')
    exec(compile(ast.Module(body=[branch], type_ignores=[]), '<double-booked-capture>', 'exec'), scope)
    assert [call.args[1] for call in save.call_args_list] == ['double-booked-dashboard','double-booked-phone']
    desktop.evaluate.assert_called_once()
    assert scope['question_schedule']['double_bookings'][0]['state'] == 'open'
    print('opt-in demo fixture and both capture paths: passed (mock pages)')
