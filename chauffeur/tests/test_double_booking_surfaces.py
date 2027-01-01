"""Execute the affected shared renderers and consumer entry points offline."""
import json
import subprocess
from unittest import mock
from copy import deepcopy
from harness import check
from test_double_booking import solo_pair, PAX, cache_for, DAY, choice, SAM
from services import double_booking as db, storage, home_board, watchers, status_protocols, agent_tools_v2 as tools
from pwa_pure import function_body, pure_source
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def member_day_cases():
    """Feed both phone renderers the real passenger-day whitelist."""
    import main
    from services import access, optional_events
    cases = []
    for kind in ('explained', 'declined', 'real', 'optional', 'hidden'):
        for split in (False, True):
            events = solo_pair()
            if kind == 'declined':
                records = db.settle(events, PAX, [choice(SAM, 'soccer', 'piano')])
            elif kind == 'optional':
                events[1].app_config = {'is_optional': True}
                optional_events.record_decision(events[1], 'skip')
                optional_events.stamp_decisions(events)
                records = db.find(events, PAX)
            else:
                records = db.settle(events, PAX, [])
            if split:
                events += [events[1].model_copy(update={
                    'id': 'piano_' + leg, 'original_event_id': 'piano', 'event_type': leg})
                           for leg in ('dropoff', 'pickup')]
            cache = cache_for(events, records, {'soccer': 'd'} if kind != 'real' else {},
                              ['piano'], passengers=[p.model_dump() for p in PAX])
            if kind == 'hidden':
                cache['events'] = [e for e in cache['events'] if e['id'] != 'soccer']
            member = {'id': 'sam-member', 'name': 'Sam', 'role': 'adult', 'passenger_id': SAM}
            with (mock.patch.object(storage, 'get_member', return_value=member),
                  mock.patch.object(storage, 'get_all_passengers', return_value=cache['passengers']),
                  mock.patch.object(access, 'cached_schedule', return_value=deepcopy(cache)),
                  mock.patch.object(storage, 'get_member_by_driver_id', return_value=None)):
                day = main.member_day(member['id'], DAY.date().isoformat())
            cases.append(dict(kind=kind, split=split, day=day, schedule=cache))
            storage.optional_decisions_table.truncate()
    return cases

def scenario_member_day_payload():
    for case in member_day_cases():
        ride = next(r for r in case['day']['rides'] if r['id'] == 'piano')
        kind = case['kind']
        check(ride.get('gap_explained') == (kind in ('explained', 'declined')),
              f"{kind}: real member_day carries explanation")
        check(ride.get('double_booked') == (kind in ('explained', 'declined', 'real')),
              f"{kind}: only visible questions label the ride")
        check(ride.get('not_going') == ([SAM] if kind == 'declined' else []),
              f"{kind}: decline survives whitelist")
        check(ride['optional_decision'] == ('skip' if kind in ('declined', 'optional') else None),
              f"{kind}: skip decision survives without making mandatory events optional")
        if case['split']:
            check(all(l.get('gap_explained') == ride['gap_explained']
                      for l in ride['legs']), f'{kind}: legs carry explanation too')

def scenario_server_consumers():
    events = solo_pair(); records = db.find(events, PAX)
    cache = cache_for(events, records, {'soccer':'d'}, ['piano'], true_unassigned=['piano'], passengers=[p.model_dump() for p in PAX])
    with mock.patch.object(storage, 'get_cached_daily_schedule', return_value={'schedule':cache}), mock.patch('services.negotiation.propose') as propose:
        result = tools.negotiate_day(DAY.date().isoformat(), acting_member={'id':'adult','role':'parent'})
        check('waiting' in result['message'] and not propose.called, 'negotiate waits for the question')
    with mock.patch.object(tools, '_find_event_fuzzy', return_value=(cache['events'][0],None)), mock.patch.object(tools, '_find_member_fuzzy', return_value={'passenger_id':'1'}), mock.patch.object(tools.access, 'cached_schedule', return_value={'events':cache['events'], 'double_bookings':[]}), mock.patch.object(db, 'choose') as choose:
        result = tools.settle_double_booking('Sam','soccer',acting_member={'role':'parent'})
        check(result['status'] == 'error' and not choose.called, 'Argyle only answers a visible record')
    with mock.patch.object(watchers.access, 'shared_schedule_view', return_value=cache), mock.patch.object(storage, 'get_all_members', return_value=[{'id':'adult','name':'Pat'}]), mock.patch.object(storage, 'get_protected_commitments', return_value=[{'id':'pc','member_id':'adult','title':'Protected time','needs_coverage':True,'days_of_week':[DAY.weekday()],'time_start':'16:00','time_end':'19:00'}]), mock.patch.object(watchers.access, 'commitment_view', side_effect=lambda pc,*a,**kw:pc):
        check(not watchers._commitment_findings(DAY.replace(hour=8)), 'explained gap never erodes protected time')
        cache['assignments'] = {}
        check(watchers._commitment_findings(DAY.replace(hour=8)), 'real protected-time gap still asks')
        cache['assignments'] = {'soccer':'d'}
    with mock.patch.object(storage, 'get_all_members', return_value=[{'id':'adult','name':'Dana','driver_id':'d'}]), mock.patch.object(status_protocols.access, 'cached_schedule', return_value=cache), mock.patch.object(storage, 'get_app_state', return_value={}), mock.patch.object(storage, 'get_all_status_protocols', return_value=[{'id':'proto','need':'cover','name':'Away'}]), mock.patch.object(storage, 'get_status_days', return_value=[{'id':'day','date':DAY.date().isoformat(),'protocol_id':'proto'}]), mock.patch.object(status_protocols, '_adults', return_value=[{'id':'adult'}]), mock.patch.object(status_protocols, '_post_dm') as post:
        status_protocols.send_coverage_reports(DAY.replace(hour=8))
        check(post.called and 'Double-booked' in post.call_args.args[1] and 'needs a driver' not in post.call_args.args[1], 'coverage report explains gap')
    wall = home_board._tile_calendar(DAY.replace(hour=8), sched=cache, config={'view':'list','days':1})
    piano = next(r for r in wall['rows'] if r['title'] == 'Piano')
    check(piano['double_booked'] and not piano['needs_driver'] and piano['color'] != '#ef4444', 'wall list is calm')

def scenario_renderers():
    agenda=(ROOT/'templates/components/agenda_row.html').read_text(encoding='utf-8')
    app=(ROOT/'templates/app.html').read_text(encoding='utf-8')
    dash=(ROOT/'templates/dashboard.html').read_text(encoding='utf-8')
    sources='\n'.join(function_body(agenda,n) for n in ['_agRowEsc','_agRowBadgeHtml','_agRowFmtTime','_agRowPassengerDots','agendaEventRow'])
    sources+='\n'+pure_source('pwa_clock.js',['pwaClockSuffix'])+'\n'+pure_source('pwa_myday.js',['pwaNeedsYou'])
    sources+='\n'+function_body(app,'renderOptionalDecisionRow')+'\n'+function_body(app,'undoDoubleBooking')+'\n'+function_body(app,'refreshAfterDoubleBooking')
    sources+='\n'+function_body(app,'renderMyDayCard')
    child=(ROOT/'static/pwa_child_shell.js').read_text(encoding='utf-8')
    sources+='\n'+function_body(child,'pwaChildRenderDay')
    sources+='\nconst rideCases='+json.dumps(member_day_cases())+';\n'
    packing=(ROOT/'templates/components/packing_card.html').read_text(encoding='utf-8')
    sources+='\n'+function_body(packing.replace('            pkRowHtml(b) {', 'function pkRowHtml(b) {'), 'pkRowHtml')
    timeline=(ROOT/'templates/components/schedule_timeline.html').read_text(encoding='utf-8')
    wall_panel=timeline[timeline.index("                if ((readOnly || kiosk) && window.DoubleBooking) {"):timeline.index('                dayContainer.appendChild(mainWrapper);')]
    diagnostic=dash[dash.index("            const diagnosticsSection ="):dash.index('            // The route fetched')]
    script = r"""
const assert=require('assert'); global.window=global; global.location={search:''}; require(process.argv[2]);
const fs=require('fs');
const data=require(process.argv[3])[0].data;
const covered={driverName:'Dana',doubleBooked:true,gapExplained:false};
assert(_agRowBadgeHtml(covered).includes('Dana')); assert(_agRowBadgeHtml(covered).includes('Double-booked'));
assert(!_agRowBadgeHtml({isUnassigned:true,isConflict:true,gapExplained:true,doubleBooked:true}).includes('Needs driver'));
assert(_agRowBadgeHtml({isUnassigned:true,gapExplained:false,doubleBooked:true}).includes('Needs driver'));
assert(_agRowBadgeHtml({nobodyGoing:true,isUnassigned:true}).includes('Not going'));
assert(_agRowBadgeHtml({notGoingNames:['Sam']}).includes('Sam not going'));
global.document={createElement:()=>({style:{},get outerHTML(){return this.innerHTML}})};
assert(agendaEventRow({title:'Piano',start:'2027-01-02T17:00:00',extendedProps:{nobodyGoing:true}}).className.includes('opacity-50'));
const packingContext={pkPillHtml:()=>'',pkCaretHtml:()=>''};
assert(pkRowHtml.call(packingContext,{kind:'event',title:'Piano',start:'2027-01-02T17:00:00',double_booked:true,gap_explained:true}).includes('Double-booked'));
assert(pkRowHtml.call(packingContext,{kind:'event',title:'Piano',start:'2027-01-02T17:00:00',not_going:true}).includes('Not going'));
const event={...data.events[0],title:'Piano',start:'2027-01-02T17:00:00'};
assert(!pwaNeedsYou({canAssign:true,unassigned:[event],schedule:data},new Date('2027-01-02T08:00:00')).some(c=>c.kind==='needs_driver'));
assert(pwaNeedsYou({canAssign:true,unassigned:[event],schedule:{...data,assignments:{}}},new Date('2027-01-02T08:00:00')).some(c=>c.kind==='needs_driver'));
let scheduleData, role='parent';
const currentMemberRole=()=> role, apiBase='/ingress/', memberToken=()=> 'token';
const mfEscape=s=>String(s || ''), formatTime=s=>s, pwaLocalIso=s=>s, pwaAllowed=()=>true;
const pwaChildStage=()=> 'navigator', selectedMemberId='sam-member', selectedDriverId=null;
const membersData=[{id:selectedMemberId,name:'Sam'}], kidCan=()=>false, pwaChildPlan=false;
const pwaChildDayNav=()=>'', pwaIcon=()=>'', renderStatusBanner=()=>'', renderDueSoonSection=()=>'', kidHorizonDays=()=>0;
let pwaChildDay;
for (const c of rideCases) {
  scheduleData=c.schedule;
  const ride=c.day.rides.find(r=>r.id==='piano');
  for (role of ['parent','adult','child']) {
    const html=renderMyDayCard(ride);
    if (c.kind==='explained') {
      assert(html.includes('Double-booked'), 'My Day explained gap');
      assert(!html.includes('Needs driver') && !html.includes('Needs a driver'), 'no explained red alarm');
      assert(html.includes('text-amber-300'), 'explained gap is amber');
    } else if (c.kind==='declined') {
      assert(html.includes('Not going'), 'My Day declined');
      assert.equal(html.includes('undoDoubleBooking'), role!=='child', 'adult-only Undo');
      assert(!html.includes('Needs driver') && !html.includes('Needs a driver'), 'no declined alarm');
    } else if (c.kind==='optional') {
      assert(html.includes('Skipped today') && html.includes('decideOptional'), 'ordinary optional skip unchanged');
    } else {
      assert(html.includes('Needs driver') || html.includes('Needs a driver'), 'real gap stays red');
      assert(!html.includes('Double-booked'), 'hidden question never labels a ride');
    }
  }
  const childHtml=pwaChildRenderDay({data:{...c.day,rides:[ride]},routineData:{items:[]},programItems:{timed:[],rest:''},balance:null,offset:1,date:c.day.date});
  if (c.kind==='explained') {
    assert(childHtml.includes('Double-booked'), 'child explained gap');
    assert(!childHtml.includes('Driver not assigned yet'), 'child suppresses explained alarm');
  } else if (c.kind==='declined') {
    assert(childHtml.includes('Not going'), 'child declined label');
    assert(!childHtml.includes('Driver not assigned yet'), 'child suppresses declined alarm');
  } else if (['real','hidden'].includes(c.kind)) {
    assert(childHtml.includes('Driver not assigned yet'), 'child real gap remains');
  }
  assert(!childHtml.includes('undoDoubleBooking') && !childHtml.includes('decideOptional'), 'child has no answer buttons');
}
role='parent'; scheduleData=rideCases.find(c=>c.kind==='declined').schedule;
const undoId='piano', undoKey=scheduleData.double_bookings[0].key;
let url,refreshed=0; let currentView='myday'; const painted=[]; const fetchSchedule=async()=>{refreshed++}, renderMyDay=async force=>{painted.push([refreshed,force])};
global.fetch=async (u,o)=>{url=u;assert.equal(o.headers['X-Member-Token'],'token');return {ok:true,json:async()=>({record:{}})}};
const elements={}; document.getElementById=id=>(elements[id]||={innerHTML:'',classList:{remove(){},add(){}}});
const targetContainerId='wall',readOnly=true,kiosk=true,dateFilter=null;
const savedRecords=data.double_bookings; data.double_bookings=[{key:'wall',person_name:'Sam',date:'2027-01-02',state:'open',options:[{event_id:'gap',title:'Piano',start:'2027-01-03T01:00:00Z'}]},
 {key:'done',person_name:'Settled',date:'2027-01-02',state:'settled',picked:'gap',options:[]},
 {key:'later',person_name:'Tomorrow',date:'2027-01-03',state:'open',options:[]}];
document.getElementById('wall');
{ const date='2027-01-02', document={createElement:()=>({innerHTML:''})}, mainWrapper={appendChild:el=>{elements.wall.innerHTML=el.innerHTML;}};
WALL_PANEL
}
assert(!elements.wall.innerHTML.includes('Settled'),'an answered question leaves the wall'); assert(!elements.wall.innerHTML.includes('Tomorrow'),'a question stands under its own day');
assert(elements.wall.innerHTML.includes('Sam')); assert(elements.wall.innerHTML.includes('8:00 PM')); assert(!elements.wall.innerHTML.includes('<button'));
data.double_bookings=savedRecords;
const dbExplains=true,eventId='gap',ev={title:'Piano'},isReadOnly=false,escHtml=s=>s;
const currentData={drivers:[],diagnostics:{gap:{d:{type:'conflict',text:'needs a driver',ride_together:{event_id:'other',title:'Soccer'}}}}};
DIAGNOSTICS
assert(elements['diagnostics-list'].innerHTML.includes('Ride together'));
assert(elements['diagnostics-list'].innerHTML.includes('Allow'));
assert(elements['diagnostics-list'].innerHTML.includes('Prioritize Event'));
assert(!elements['diagnostics-list'].innerHTML.includes('needs a driver'));
currentData.diagnostics.gap.d={type:'passenger_conflict',action:'prompt_drop_passenger',conflicting_passenger_id:'p',conflicting_passenger_name:'Sam'};
DIAGNOSTICS
assert(elements['diagnostics-list'].innerHTML.includes('Drop Sam'));
(async()=>{await undoDoubleBooking(undoId);assert(url.endsWith('/'+undoKey+'/undo'));assert.equal(refreshed,1);
 assert.deepEqual(painted,[[1,true]],'My Day rereads the day after an undo, not its cached cards');
 currentView='family';await refreshAfterDoubleBooking();assert.equal(painted.length,1,'another page is not repainted');console.log('surface renderers passed')})().catch(e=>{console.error(e);process.exit(1)});
""".replace('DIAGNOSTICS','{'+diagnostic+'}').replace('WALL_PANEL','{'+wall_panel+'}')
    result = subprocess.run(['node','-',str(ROOT/'static/double_booking.js'),str(ROOT/'tests/double_booking_cases.json')],input=sources+'\n'+script,capture_output=True,text=True,encoding='utf-8',timeout=30)
    check(result.returncode == 0, result.stderr)
    print(result.stdout)

if __name__ == '__main__':
    scenario_member_day_payload(); print('ok member day payload')
    scenario_server_consumers(); print('ok server consumers')
    scenario_renderers(); print('ok renderers')
