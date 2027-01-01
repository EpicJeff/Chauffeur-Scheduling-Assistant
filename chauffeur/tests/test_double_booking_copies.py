"""Per-copy records, merged tiles and local-day chat regressions; no browser."""
import datetime
import json
import subprocess
from pathlib import Path
from unittest import mock
from harness import check
from pwa_pure import function_body, pure_source
from test_double_booking import solo_pair, PAX, cache_for, SAM, KIM
from services import double_booking as db, storage, agent_tools_v2 as tools

ROOT = Path(__file__).resolve().parents[1]


def node(script):
    out = subprocess.run(['node', '-', str(ROOT / 'static/double_booking.js')],
                         input="global.window=global; const assert=require('assert'); require(process.argv[2]);\n" + script,
                         capture_output=True, text=True, encoding='utf-8', timeout=30)
    check(out.returncode == 0, out.stderr)


def copies(split):
    events = solo_pair()
    events[1].id = 'piano_unrolled_0'
    events[1].original_event_id = 'piano'
    events.append(events[1].model_copy(deep=True, update={'id':'piano_unrolled_1', 'calendar_ids':[KIM]}))
    records = db.settle(events, PAX, [])
    if split is not None:
        copy = events[1 + split]
        events.remove(copy)
        events.extend(copy.model_copy(deep=True, update={'id':copy.id+'_'+leg,
            'original_event_id':copy.id, 'event_type':leg}) for leg in ('dropoff','pickup'))
    gaps = [e.id for e in events if e.id.startswith('piano')]
    return cache_for(events, records, {'soccer':'d'}, gaps, true_unassigned=gaps,
                     passengers=[p.model_dump() for p in PAX])


def scenario_records():
    node("""
const r={options:[{event_id:'x_unrolled_0'},{event_id:'other'}]};
const d={events:[{id:'x_unrolled_1',original_event_id:'x'}],double_bookings:[r]};
assert.deepEqual(DoubleBooking.recordsFor(d,'x_unrolled_1'),[],'no sibling question');
assert.deepEqual(DoubleBooking.recordsFor(d,'x_unrolled_1_pickup'),[],'no sibling leg question');
assert.deepEqual(DoubleBooking.recordsFor(d,'x'),[r],'merged parent finds copy');
assert.deepEqual(DoubleBooking.recordsFor(d,'x_unrolled_0_pickup'),[r]);
const ordinary={options:[{event_id:'x'}]};
assert.deepEqual(DoubleBooking.recordsFor({double_bookings:[ordinary]},'x_pickup'),[ordinary]);
""")


def scenario_per_record_and_undo():
    app = (ROOT/'templates/app.html').read_text(encoding='utf-8')
    node(function_body(app,'declinedBookingRecord')+"""
const own={state:'settled',person_id:'1',options:[{event_id:'x_unrolled_0'}],not_going:['x_unrolled_0']};
const inherited={state:'settled',person_id:'2',options:[{event_id:'x'}],not_going:['x']};
const event={id:'x_unrolled_0',original_event_id:'x'};
const scheduleData={events:[event],double_bookings:[own,inherited]};
assert.deepEqual(DoubleBooking.recordsFor(scheduleData,event),[own,inherited],'fallback is per record');
assert.equal(declinedBookingRecord(event.id,['2']),inherited,'undo uses record occurrence id');
scheduleData.events.push({id:'x_unrolled_0_pickup',original_event_id:'x_unrolled_0'});
assert.equal(declinedBookingRecord('x_unrolled_0_pickup',['2']),undefined,'leg uses its own original, not the grandparent');
""")


def scenario_merged_needs_you():
    data = copies(1)
    node(pure_source('pwa_clock.js',['pwaClockSuffix'])+pure_source('pwa_myday.js',['pwaNeedsYou'])+'\nconst data='+json.dumps(data)+''';
const real=data.events.filter(e=>e.calendar_ids.includes('2'));
const cards=pwaNeedsYou({canAssign:true,unassigned:real,schedule:data},new Date(data.events[0].start.slice(0,10)+'T08:00:00'));
assert.equal(cards.filter(c=>c.kind==='needs_driver').length,1,'split real gap merges');
// Two people's copies leave at different times: each gap keeps its own alarm.
const cards2=pwaNeedsYou({canAssign:true,unassigned:data.events.filter(e=>e.id.startsWith('piano')),schedule:{...data,assignments:{}}},new Date(data.events[0].start.slice(0,10)+'T08:00:00'));
assert.equal(cards2.filter(c=>c.kind==='needs_driver').length,2,'each copy keeps its own alarm');
''')


def scenario_calendar():
    cal = (ROOT/'templates/components/family_calendar.html').read_text(encoding='utf-8')
    block = cal[cal.index('                        if (window.DoubleBooking) eventsMap.forEach'):cal.index('                        // Populate legend data.')]
    cases = [copies(1), copies(0)]
    cases[1]['events'] = [e for e in cases[1]['events'] if e['id'] != 'piano_unrolled_1']
    cases[1]['true_unassigned'] = [i for i in cases[1]['true_unassigned'] if i != 'piano_unrolled_1']
    second = copies(None)
    second['events'][1]['calendar_ids'], second['events'][2]['calendar_ids'] = [KIM], [SAM]
    from models.schemas import Event
    models = [Event(**e) for e in second['events']]
    second['double_bookings'] = db.settle(models, PAX, [])
    second['events'] = [e.model_dump(mode='json') for e in models]
    cases.append(second)
    node('const cases='+json.dumps(cases)+';\n'+"""
for (const [n,data] of cases.entries()) {
 const true_unassigned=data.true_unassigned;
 const eventsMap=new Map([['piano',{extendedProps:{isUnassigned:true}}]]);
 BLOCK
 const props=eventsMap.get('piano').extendedProps;
 assert.equal(props.gapExplained,n===1,'calendar considers every split copy '+n);
 assert.equal(props.doubleBooked,true,'open copy question labels merged tile '+n);
}
""".replace('BLOCK',block))


def scenario_family():
    app = (ROOT/'templates/app.html').read_text(encoding='utf-8')
    source = '\n'.join(function_body(app, name) for name in
        ('buildFamilyCards','familyGapExplained','familyDriverChips','familyRideChips'))
    mixed = copies(1)
    explained = [copies(None), copies(0)]
    for data in explained:
        data['events'] = [e for e in data['events'] if e['id'] != 'piano_unrolled_1']
        data['true_unassigned'] = [i for i in data['true_unassigned'] if i != 'piano_unrolled_1']
    node(source+'\nconst cases='+json.dumps(explained+[mixed])+''';
let scheduleData; const pwaConflictOf=()=>null, driversData=[];
for (const [n,data] of cases.entries()) {
 scheduleData=data;
 const card=buildFamilyCards().find(c=>c.id==='piano');
 assert.equal(familyGapExplained(card),n<2,'family gaps '+n);
 const html=familyDriverChips(card);
 assert.equal(html.includes('NEEDS DRIVER'),n===2,'real gap keeps alarm '+n);
 assert(card.eventIds.includes(data.true_unassigned[0]),'card remembers exact ids');
}
''')


def scenario_home():
    home = (ROOT/'templates/home.html').read_text(encoding='utf-8')
    source = function_body(home.replace('                registerDrives(tile) {','function registerDrives(tile) {'),'registerDrives')
    node(source+'\nconst s='+json.dumps(copies(0))+''';
const ctx={driveEvents:{},load(){}};
registerDrives.call(ctx,{data:{schedule:s}});
for (const ev of s.events.filter(e=>e.id.startsWith('piano_unrolled_0'))) {
 assert.equal(ctx.driveEvents[ev.id].extendedProps.gapExplained,true,'home passes explanation');
}
assert.equal(ctx.driveEvents.piano_unrolled_1.extendedProps.gapExplained,false);
''')


def scenario_chat_local_day():
    events = solo_pair()
    for e in events:
        e.start = e.start.replace(hour=20).astimezone(datetime.timezone.utc)
        e.end = e.start + datetime.timedelta(hours=2)
    records = db.settle(events, PAX, [])
    day = db.local_day(events[0].start)
    tomorrow = (datetime.date.fromisoformat(day)+datetime.timedelta(days=1)).isoformat()
    check(events[0].start.date().isoformat() != day,'fixture crosses UTC midnight')
    storage.double_booking_choices_table.truncate()
    storage.set_cached_schedule(cache_for(events, records))
    with (mock.patch.object(tools, '_find_member_fuzzy', return_value={'passenger_id':SAM}),
          mock.patch.object(tools.access,'cached_schedule',side_effect=lambda *a:storage.get_cached_schedule())):
        check(tools.settle_double_booking('Rider','soccer',tomorrow)['status']=='error','UTC day cannot answer yesterday')
        check(not storage.get_double_booking_choices(),'wrong date writes no answer')
        check(tools.settle_double_booking('Rider','soccer',day)['status']=='success','local day answers')
        check(tools.settle_double_booking('Rider','soccer',tomorrow,undo=True)['status']=='error','wrong day cannot undo')
        check(storage.get_double_booking_choices(),'wrong date keeps answer')
        check(tools.settle_double_booking('Rider','soccer',day,undo=True)['status']=='success','local day undoes')
        check(not storage.get_double_booking_choices(),'undo removes actual answer')


def scenario_chat_copy_and_record_day():
    data = copies(None)
    # Title lookup genuinely sees the other person's copy first.
    data['events'][1], data['events'][2] = data['events'][2], data['events'][1]
    day = data['double_bookings'][0]['date']
    storage.double_booking_choices_table.truncate()
    storage.set_cached_schedule(data)
    with (mock.patch.object(tools, '_find_member_fuzzy', return_value={'passenger_id':SAM}),
          mock.patch.object(tools.access,'cached_schedule',side_effect=lambda *a:storage.get_cached_schedule())):
        result = tools.settle_double_booking('Rider','piano',day)
        check(result['status']=='success' and result['record']['picked']=='piano_unrolled_0',
              'real lookup answers the named rider despite finding the other copy first')
        check(tools.settle_double_booking('Rider','piano',day,undo=True)['status']=='success','copy undo')
        mismatched = storage.get_cached_schedule()
        mismatched['double_bookings'][0]['date'] = (datetime.date.fromisoformat(day)+datetime.timedelta(days=1)).isoformat()
        storage.set_cached_schedule(mismatched)
        check(tools.settle_double_booking('Rider','piano',day)['status']=='error','record day must agree too')
        check(not storage.get_double_booking_choices(),'mismatched record cannot write choices')


def answered_copies(answer):
    """One rider declined a copy; the other copy still needs a driver. The
    unsplit original stays in the payload, as the real refresh leaves it."""
    from test_double_booking import choice
    events = solo_pair()
    parent = events[1].model_copy(deep=True, update={'calendar_ids':[SAM, KIM]})
    events[1].id, events[1].original_event_id = 'piano_unrolled_0', 'piano'
    events.append(events[1].model_copy(deep=True, update={'id':'piano_unrolled_1', 'calendar_ids':[KIM]}))
    records = db.settle(events, PAX, [choice(SAM, *answer)])
    gaps = ['piano_unrolled_1']
    return cache_for(events + [parent], records, {'soccer':'d'}, gaps, true_unassigned=gaps,
                     passengers=[p.model_dump() for p in PAX])


def scenario_one_copy_declined_keeps_the_alarm():
    from test_double_booking import choice
    data = answered_copies(('soccer', 'piano'))
    check([e['id'] for e in data['events'] if e['not_going']] == ['piano_unrolled_0'], 'fixture declines one copy')
    both = json.loads(json.dumps(data))
    for e in both['events']:
        if e['id'] == 'piano_unrolled_1':
            e.update(not_going=[KIM], optional_decision='skip')
    both['true_unassigned'] = []
    cal = (ROOT/'templates/components/family_calendar.html').read_text(encoding='utf-8')
    block = cal[cal.index('                        if (window.DoubleBooking) eventsMap.forEach'):cal.index('                        // Populate legend data.')]
    app = (ROOT/'templates/app.html').read_text(encoding='utf-8')
    source = '\n'.join(function_body(app, name) for name in
        ('buildFamilyCards','familyGapExplained','familyDriverChips','familyRideChips','familyAttendanceNote'))
    node(source + '\nconst cases=' + json.dumps([data, both]) + """;
let scheduleData; const pwaConflictOf=()=>null, driversData=[];
for (const [n,data] of cases.entries()) {
 const true_unassigned=data.true_unassigned;
 const eventsMap=new Map([['piano',{extendedProps:{isUnassigned:n===0}}]]);
 BLOCK
 const props=eventsMap.get('piano').extendedProps;
 assert.equal(props.nobodyGoing,n===1,'calendar tile off only when every copy is '+n);
 assert.equal(props.isUnassigned,n===0,'calendar alarm '+n);
 assert.equal(props.notGoingNames.length,n+1,'calendar names '+n);
 scheduleData=data;
 const card=buildFamilyCards().find(c=>c.id==='piano');
 assert.equal(familyDriverChips(card).includes('NEEDS DRIVER'),n===0,'phone alarm '+n);
 assert.equal(familyAttendanceNote(card)==='Not going',n===1,'phone note '+n);
}
""".replace('BLOCK', block))


def scenario_original_beside_copies_in_my_day():
    import main
    from services import access
    data = answered_copies(('soccer', 'piano'))
    day = data['double_bookings'][0]['date']
    for person, off in ((SAM, True), (KIM, False)):
        member = {'id':'m', 'role':'adult', 'passenger_id':person}
        with (mock.patch.object(storage, 'get_member', return_value=member),
              mock.patch.object(storage, 'get_all_passengers', return_value=data['passengers']),
              mock.patch.object(access, 'cached_schedule', return_value=data)):
            rides = [r for r in main.member_day('m', day)['rides'] if r['id'].startswith('piano')]
        check(rides and all(bool(r['not_going']) == off for r in rides), 'original follows the own copy')
        if off:
            app = (ROOT/'templates/app.html').read_text(encoding='utf-8')
            node(function_body(app, 'declinedBookingRecord') + '\nconst scheduleData=' + json.dumps(data)
                 + ';for (const r of ' + json.dumps(rides) + ") assert(declinedBookingRecord(r.id,r.not_going),'undo on '+r.id);")


if __name__ == '__main__':
    failed=[]
    for name, fn in list(globals().items()):
        if name.startswith('scenario_'):
            try:
                fn(); print('ok',name)
            except Exception as exc:
                failed.append(name); print('FAIL',name,str(exc))
    check(not failed,str(failed))
