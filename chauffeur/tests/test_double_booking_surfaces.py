"""Execute the affected shared renderers and consumer entry points offline."""
import json
import subprocess
from unittest import mock
from copy import deepcopy
from harness import check
from test_double_booking import solo_pair, PAX, cache_for, DAY, choice, SAM, KIM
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
                for event in events:
                    event.calendar_ids = [SAM, KIM]
                records = list(reversed(db.settle(events, PAX, [choice(SAM, 'soccer', 'piano'), choice(KIM, 'soccer', 'piano')])))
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

def open_copies():
    # An unanswered copy without a driver must carry the label wherever the
    # alarm is explained away, and a chat answer must reach the right copy.
    from services import family_day
    events = solo_pair()
    events[1].id, events[1].original_event_id = 'piano_unrolled_0', 'piano'
    sibling = events[1].model_copy(deep=True, update={'id':'piano_unrolled_1','calendar_ids':[KIM]})
    events.append(sibling)
    records = db.settle(events, PAX, [])
    check([r['person_id'] for r in records] == [SAM], 'only one rider has a clash')
    cache = cache_for(events, records, {'soccer':'d'}, ['piano_unrolled_0', 'piano_unrolled_1'],
                      passengers=[p.model_dump() for p in PAX])
    cache['true_unassigned'] = list(cache['unassigned'])
    blocks = {b['event_id']: b for b in family_day._raw_blocks(DAY.date(), cache, DAY)['blocks'] if b.get('event_id')}
    wall = home_board._tile_calendar(DAY.replace(hour=8), sched=cache, config={'view':'list','days':1})
    rows = [e for e in wall['rows'] if e['title'] == events[1].title]
    check(blocks['piano_unrolled_0']['double_booked'] and not blocks['piano_unrolled_0']['needs_driver'], 'family day labels the copy')
    check(not blocks['piano_unrolled_1']['double_booked'] and blocks['piano_unrolled_1']['needs_driver'], "another rider's copy keeps its alarm")
    check(sorted((e['double_booked'], e['needs_driver']) for e in rows) == [(False, True), (True, False)], 'the wall labels one copy and alarms for the other')
    for found in (events[1], sibling):
        # The title lookup takes the first match, so order decides which copy it finds.
        ordered = {**cache, 'events': sorted(cache['events'], key=lambda e: e['id'] != found.id)}
        with (mock.patch.object(tools, '_find_member_fuzzy', return_value={'passenger_id':SAM}),
              mock.patch.object(tools.access, 'cached_schedule', return_value=ordered),
              mock.patch.object(db, 'choose', return_value={'status':'success'}) as choose):
            tools.settle_double_booking('Sam', 'piano', DAY.date().isoformat(), acting_member={'id':'p','role':'parent'})
        check(choose.call_args and choose.call_args.args[:2] == (records[0]['key'], 'piano_unrolled_0'), 'chat answers for the named rider, whichever copy the title found')


def scenario_unrolled_copies():
    import main
    from services import access, leave_by
    payloads = []
    for split in (False, True):
        events = solo_pair()
        events[1].id = 'piano_unrolled_0'
        events[1].original_event_id = 'piano'
        sibling = events[1].model_copy(deep=True, update={'id':'piano_unrolled_1','calendar_ids':[KIM]})
        peer = events[0].model_copy(deep=True, update={'id':'soccer_unrolled_1','original_event_id':'soccer','calendar_ids':[KIM]})
        events += [sibling, peer]
        records = db.settle(events, PAX, [choice(SAM, 'soccer', 'piano'), choice(KIM, 'soccer', 'piano')])
        check(records[0]['state'] == 'settled', 'real copy answer settles')
        if split:
            events += [events[1].model_copy(update={'id':'piano_unrolled_0_'+leg,
                'original_event_id':'piano_unrolled_0', 'event_type':leg}) for leg in ('dropoff','pickup')]
        cache = cache_for(events, records, {'soccer':'d'}, passengers=[p.model_dump() for p in PAX])
        member = {'id':'copy-member', 'role':'adult', 'passenger_id':SAM}
        with (mock.patch.object(storage, 'get_member', return_value=member),
              mock.patch.object(storage, 'get_all_passengers', return_value=cache['passengers']),
              mock.patch.object(access, 'cached_schedule', return_value=cache),
              mock.patch.object(storage, 'get_member_by_driver_id', return_value={'id':'driver','name':'Driver'}),
              mock.patch.object(leave_by, 'for_run', return_value={'leave_at':events[0].start.isoformat()})):
            day = main.member_day(member['id'], DAY.date().isoformat())
        ride = next(r for r in day['rides'] if r['id']=='piano_unrolled_0')
        check(ride['not_going']==[SAM], 'copy parent declined')
        check(all(l['not_going']==[SAM] for l in ride['legs']), 'copy legs declined')
        check(day['launch']['event_id']=='soccer', 'launch uses picked occurrence')
        payloads.append({'schedule':cache,'ride':ride,'key':records[0]['key']})
    open_copies()
    source = function_body((ROOT/'templates/app.html').read_text(encoding='utf-8'), 'declinedBookingRecord')
    script = "global.window=global;require(process.argv[1]);let scheduleData;" + source
    script += "for(const p of "+json.dumps(payloads)+"){scheduleData=p.schedule;require('assert').equal(declinedBookingRecord(p.ride.id,p.ride.not_going).key,p.key);require('assert').equal(DoubleBooking.recordsFor(scheduleData,p.ride.id).length,1,'exact copy wins over sibling');}"
    subprocess.run(['node','-e',script,str(ROOT/'static/double_booking.js')],check=True)


def scenario_attendance_consumers():
    import main
    from services import access, bus, leave_by
    events = solo_pair()
    records = db.settle(events, PAX, [choice(SAM, 'piano', 'soccer')])
    cache = cache_for(events, records, {'soccer':'d', 'piano':'d'},
                      passengers=[p.model_dump() for p in PAX])
    member = {'id':'test-member', 'role':'child', 'passenger_id':SAM,
              'school_hours_end':'17:00', 'school_hours_start':'08:00'}
    with (mock.patch.object(storage, 'get_member', return_value=member),
          mock.patch.object(storage, 'get_all_passengers', return_value=cache['passengers']),
          mock.patch.object(access, 'cached_schedule', return_value=cache),
          mock.patch.object(storage, 'get_member_by_driver_id', return_value={'id':'driver', 'name':'Driver'}),
          mock.patch.object(leave_by, 'for_run', return_value={'leave_at':events[1].start.isoformat()})):
        day = main.member_day(member['id'], DAY.date().isoformat())
        check(day['launch'].get('event_id') == 'piano', 'launch skips first declined ride')
    with (mock.patch.object(storage, 'get_member', return_value=member),
          mock.patch.object(storage, 'get_all_passengers', return_value=cache['passengers']),
          mock.patch.object(access, 'cached_schedule', return_value=cache),
          mock.patch.object(leave_by, 'for_run', return_value=None),
          mock.patch.object(bus, 'morning_launch', return_value=None) as launch):
        main.member_day(member['id'], DAY.date().isoformat())
        check([r['id'] for r in launch.call_args.args[2]] == ['piano'], 'bus sees attended rides only')
    with (mock.patch.object(main, 'member_day', return_value=day),
          mock.patch.object(main, '_notify_member_lanes') as notify):
        main._send_school_end_push(member, now=DAY.replace(hour=17))
        check('Piano' in str(notify.call_args), 'school push skips declined first ride')
        member.update(aftercare_days=[DAY.weekday()], aftercare_until='17:00')
        with mock.patch.object(main, 'member_day', return_value={**day, 'rides':day['rides'][:1]}):
            main._send_school_end_push(member, now=DAY.replace(hour=17))
        check('gets you' not in notify.call_args.args[2], 'aftercare skips declined driver')
    return day


def scenario_member_day_payload():
    for case in member_day_cases():
        ride = next(r for r in case['day']['rides'] if r['id'] == 'piano')
        kind = case['kind']
        check(ride.get('gap_explained') == (kind in ('explained', 'declined')),
              f"{kind}: real member_day carries explanation")
        check(ride.get('double_booked') == (kind in ('explained', 'real')),
              f"{kind}: only visible questions label the ride")
        check(ride.get('not_going') == ([SAM] if kind == 'declined' else []),
              f"{kind}: decline survives whitelist")
        check(ride['optional_decision'] == ('skip' if kind in ('declined', 'optional') else None),
              f"{kind}: skip decision survives without making mandatory events optional")
        if case['split']:
            check(all(l.get('gap_explained') == ride['gap_explained']
                      for l in ride['legs']), f'{kind}: legs carry explanation too')

def scenario_other_rider_and_viewer():
    import main
    from services import access, scope
    events = solo_pair()
    for e in events:
        e.calendar_ids = [SAM, KIM]
    records = db.find(events, PAX)
    cache = cache_for(events, [r for r in records if r['person_id'] == KIM],
                      {'soccer':'d'}, ['piano'], passengers=[p.model_dump() for p in PAX])
    member = {'id':'test-member', 'role':'adult', 'passenger_id':SAM}
    with (mock.patch.object(storage, 'get_member', return_value=member),
          mock.patch.object(storage, 'get_all_passengers', return_value=cache['passengers']),
          mock.patch.object(access, 'cached_schedule', return_value=cache)):
        day = main.member_day(member['id'], DAY.date().isoformat())
        check(not any(r['double_booked'] for r in day['rides']), 'another rider open record does not label this member')
        # Use a genuinely explained gap, including split legs, before redaction.
        cache['double_bookings'] = records
        events += [events[1].model_copy(update={'id':'piano_'+leg,
                   'original_event_id':'piano', 'event_type':leg}) for leg in ('dropoff','pickup')]
        cache['events'] = [e.model_dump(mode='json') for e in events]
        unredacted = main.member_day(member['id'], DAY.date().isoformat())
        check(any(r['gap_explained'] for r in unredacted['rides']), 'fixture has coverage explanation')
        with (mock.patch.object(main, '_acting_id', return_value=member['id']),
              mock.patch.object(scope, 'reach', return_value=scope.NONE)):
            redacted = main.member_day(member['id'], DAY.date().isoformat())
        check(all(not r['gap_explained'] and all(not l['gap_explained'] for l in r['legs'])
                  for r in redacted['rides']), 'viewer cannot infer coverage from rides or legs')


def scenario_declined_trip_digest():
    import main
    from services import access, family_digest
    events = solo_pair()
    records = db.settle(events, PAX, [choice(SAM, 'piano', 'soccer')])
    # A saved answer can coexist with a trip-classified event in a cached day.
    events[0].event_type = 'background_trip'
    cache = cache_for(events, records, passengers=[p.model_dump() for p in PAX])
    member = {'id':'test-member', 'name':'Child', 'role':'child', 'passenger_id':SAM}
    with (mock.patch.object(storage, 'get_member', return_value=member),
          mock.patch.object(storage, 'get_all_passengers', return_value=cache['passengers']),
          mock.patch.object(access, 'cached_schedule', return_value=cache)):
        day = main.member_day(member['id'], DAY.date().isoformat())
    check(day['rides'][0]['not_going'], 'trip decline comes from member_day')
    with (mock.patch.object(main, 'member_day', return_value=day),
          mock.patch.object(storage, 'get_all_members', return_value=[member]),
          mock.patch.object(family_digest, 'weather_line', return_value='')):
        digest = main._build_kid_digests(DAY.date())
    text = str(digest['kids'][member['id']])
    check('Soccer' not in text and 'Piano' in text, 'declined trip adds neither line nor away suppression')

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
    sources+='\n'+function_body(app,'declinedBookingRecord')+'\n'+function_body(app,'renderOptionalDecisionRow')+'\n'+function_body(app,'undoDoubleBooking')+'\n'+function_body(app,'refreshAfterDoubleBooking')
    sources+='\n'+function_body(app,'renderMyDayCard')+'\n'+pure_source('pwa_myday.js',['pwaLaunchRideId','pwaRowsFromDom','pwaBriefFacts','pwaNextThing','pwaNeedsYouInputs'])
    child=(ROOT/'static/pwa_child_shell.js').read_text(encoding='utf-8')
    sources+='\n'+function_body(child,'pwaChildRenderDay')
    sources+='\nconst launchDay='+json.dumps(scenario_attendance_consumers())+';\n'
    sources+='\nconst rideCases='+json.dumps(member_day_cases())+';\n'
    packing=(ROOT/'templates/components/packing_card.html').read_text(encoding='utf-8')
    sources+='\n'+function_body(packing.replace('            pkRowHtml(b) {', 'function pkRowHtml(b) {'), 'pkRowHtml')
    timeline=(ROOT/'templates/components/schedule_timeline.html').read_text(encoding='utf-8')
    wall_panel=timeline[timeline.index("                if ((readOnly || kiosk) && window.DoubleBooking) {"):timeline.index('                dayContainer.appendChild(mainWrapper);')]
    diagnostic=dash[dash.index("            const diagnosticsSection ="):dash.index('            // The route fetched')]
    script = r"""
const assert=require('assert'); global.window=global; global.location={search:''}; require(process.argv[2]);
const fs=require('fs');
assert.equal(pwaLaunchRideId(launchDay),'piano','leave-by belongs on attended card');
assert.notEqual(pwaLaunchRideId(launchDay),String(launchDay.rides[0].id),'first declined card gets no leave-by');
assert.equal(pwaLaunchRideId({...launchDay,launch:{kind:'bus'}}),String(launchDay.rides[0].id),'bus fallback unchanged');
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
    const attrs=Object.fromEntries([...html.matchAll(/data-([a-z-]+)="([^"]*)"/g)].map(m=>[m[1].replace(/-([a-z])/g,(_,c)=>c.toUpperCase()),m[2]]));
    const dom={querySelectorAll:()=>[{dataset:attrs}]};
    const rows=pwaRowsFromDom(dom);
    assert.equal(rows[0].notGoing,c.kind==='declined','decline flag survives DOM');
    assert.equal(pwaBriefFacts({rows}).rides,c.kind==='declined'?0:1,'attended ride count');
    if(c.kind==='declined') {
      assert.equal(pwaNextThing(rows,new Date(ride.start)),null,'declined ride is not next');
      scheduleData.prep_by_event={[ride.id]:['Kit']};
      assert.equal(pwaNeedsYouInputs(dom).packing.length,0,'declined ride needs no packing');
    }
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
const undoId='piano', undoKey=scheduleData.double_bookings.find(r=>r.person_id==='1').key;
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
(async()=>{await undoDoubleBooking(undoId, rideCases.find(c=>c.kind==='declined').day.rides.find(r=>r.id===undoId).not_going);assert(url.endsWith('/'+undoKey+'/undo'));assert.equal(refreshed,1);
 assert.deepEqual(painted,[[1,true]],'My Day rereads the day after an undo, not its cached cards');
 currentView='family';await refreshAfterDoubleBooking();assert.equal(painted.length,1,'another page is not repainted');console.log('surface renderers passed')})().catch(e=>{console.error(e);process.exit(1)});
""".replace('DIAGNOSTICS','{'+diagnostic+'}').replace('WALL_PANEL','{'+wall_panel+'}')
    result = subprocess.run(['node','-',str(ROOT/'static/double_booking.js'),str(ROOT/'tests/double_booking_cases.json')],input=sources+'\n'+script,capture_output=True,text=True,encoding='utf-8',timeout=30)
    check(result.returncode == 0, result.stderr)
    print(result.stdout)

if __name__ == '__main__':
    scenario_unrolled_copies(); print('ok unrolled copies')
    scenario_attendance_consumers(); print('ok attendance consumers')
    scenario_other_rider_and_viewer(); print('ok rider and viewer')
    scenario_declined_trip_digest(); print('ok declined trip digest')
    scenario_member_day_payload(); print('ok member day payload')
    scenario_server_consumers(); print('ok server consumers')
    scenario_renderers(); print('ok renderers')
