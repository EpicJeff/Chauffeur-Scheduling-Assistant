"""Weekly suppression follows the local series, people and clock."""
import datetime
import time
from unittest.mock import patch
from harness import check
from services import mind, storage

NOW = datetime.datetime.now().replace(hour=17, minute=0, second=0, microsecond=0)
MEMBERS = [{'id': 'a', 'name': 'Dana', 'calendar_ids': ['cal-a']},
           {'id': 'b', 'name': 'Lee', 'calendar_ids': ['cal-b']}]


def event(week=0, day=0, person='cal-a', recurring=True):
    return {'id': f'family@calendar::series_{week}_{day}_{person}', 'title': 'Practice',
            'recurring_event_id': 'series' if recurring else '', 'calendar_ids': [person],
            'start': (NOW + datetime.timedelta(days=week * 7 + day)).isoformat()}


def think(ev, slug='first', category='load'):
    item = {'slug': slug, 'line': 'Busy week', 'approach': 'Make a plan', 'category': category,
            'domain': 'schedule', 'refs': [mind.ref('e', ev['id'])]}
    with (patch.object(storage, 'get_all_members', return_value=MEMBERS),
          patch.object(storage, 'get_cached_schedule', return_value={'events': [ev]}),
          patch.object(storage, 'get_settings', return_value={'mind_enabled': True, 'llm_gemini_api_key': 'fake'}),
          patch.object(mind, '_pool_call', return_value={'insights': [item]})):
        check(mind.deep_think(datetime.datetime.fromisoformat(ev['start']), force=True)['status'] == 'thought', 'real think')


def reset():
    storage.mind_insights_table.truncate()
    storage.app_state_table.truncate()


def scenario_series():
    for recurring in (True, False):
        for state in ('dismissed', 'snoozed', 'active', 'in_hand'):
            reset()
            think(event(recurring=recurring))
            old = storage.get_mind_insights()[0]
            patch_fields = {'state': 'retired', 'outcome': 'dismissed', 'created_ts': 1, 'resolved_ts': 1} if state == 'dismissed' else {
                'state': 'active' if state == 'snoozed' else state,
                'snoozed_until': time.time() + 86400 if state == 'snoozed' else None}
            storage.update_mind_insight(old['id'], patch_fields)
            think(event(week=1, recurring=recurring), 'renamed', 'different-category')
            rows = storage.get_mind_insights()
            check(len(rows) == 1 and rows[0]['id'] == old['id'], f'{state}: no twin')
            if state == 'dismissed':
                check(rows[0].get('held_ts', 0) > time.time() - 60, 'held dismissal survives prune')
            elif state in ('active', 'in_hand'):
                check(rows[0]['slug'] == 'renamed' and rows[0]['refs'] != old['refs'], 'live row updates')
            if state in ('dismissed', 'snoozed'):
                think(event(week=2, day=1, recurring=recurring), 'moved')
                check(any(r['slug'] == 'moved' for r in storage.get_mind_insights(state='active')), 'new weekday speaks')
                think(event(week=2, person='cal-b', recurring=recurring), 'other-person')
                check(any(r['slug'] == 'other-person' for r in storage.get_mind_insights(state='active')), 'new attendee speaks')
    a = event()
    leg = dict(a, id=a['id'] + '_pickup', original_event_id=a['id'])
    key = mind.series_key('Schedule', [mind.ref('e', a['id']), 'Dana'], [a], MEMBERS)
    check(key == mind.series_key('schedule', ['Dana', mind.ref('e', leg['id']), mind.ref('e', a['id'])] * 2,
                                 [a, leg], MEMBERS), 'copies, ordering and repeats are neutral')
    check(mind.series_key('schedule', ['Dana'], [a], MEMBERS) is None, 'no event: identity fallback')
    a = event(recurring=False)
    leg = dict(a, id=a['id'] + '_pickup', title='Pickup: Practice', original_event_id=a['id'], original_start=a['start'],
               start=(NOW + datetime.timedelta(hours=2)).isoformat())
    check(mind.series_key('schedule', [mind.ref('e', a['id'])], [a], MEMBERS) ==
          mind.series_key('schedule', [mind.ref('e', leg['id'])], [leg], MEMBERS), 'standalone pickup uses original clock')
    reset()
    think(a)
    row = storage.get_mind_insights()[0]
    storage.update_mind_insight(row['id'], {'state': 'retired', 'outcome': 'dismissed'})
    moved = dict(a, start=(NOW + datetime.timedelta(hours=1)).isoformat())
    think(moved)
    check(len(storage.get_mind_insights(state='active')) == 1, 'changed clock speaks even with same identity and slug')
    reset()
    legacy_id = storage.add_mind_insight({'slug': 'old', 'identity': 'old:hash', 'refs': ['#efamily@g'],
                                        'state': 'retired', 'outcome': 'dismissed'})
    think(event(week=1), slug='old', category='changed')
    check(not storage.get_mind_insights(state='active') and storage.get_mind_insight(legacy_id).get('held_ts'),
          'legacy calendar-prefix dismissal holds by slug')


def scenario_all_dismissal_paths_keep_series():
    from services import situations
    from fastapi.testclient import TestClient
    import main
    for path in ('situation', 'endpoint', 'skipped-plan'):
        reset()
        think(event())
        row = storage.get_mind_insights()[0]
        if path == 'situation':
            result = situations.act('insight', row['id'], 'dismiss', option_id='dismiss',
                                    actor={'id': 'a', 'role': 'parent'})
            check(result['status'] == 'success', str(result))
        elif path == 'endpoint':
            with patch.object(main, '_mind_actor', return_value={'id': 'a', 'role': 'parent'}):
                response = TestClient(main.app).post('/api/mind/insights/' + row['id'] + '/dismiss', json={})
                check(response.status_code == 200, response.text)
        else:
            storage.update_mind_insight(row['id'], {'state': 'in_hand', 'plan_json': {
                'steps': [{'id': 's', 'kind': 'human', 'text': 'Decide', 'status': 'open'}]}})
            check(mind.close_step(row['id'], 's', 'skipped')['status'] == 'success', 'skip plan')
        think(event(week=1), 'new-label', 'new-category')
        check(len(storage.get_mind_insights()) == 1 and not storage.get_mind_insights(state='active'), path)


def scenario_review_reconcile():
    def run(items, ev):
        with (patch.object(storage, 'get_all_members', return_value=MEMBERS),
              patch.object(storage, 'get_cached_schedule', return_value={'events': [ev]}),
              patch.object(storage, 'get_settings', return_value={'mind_enabled': True, 'llm_gemini_api_key': 'fake'}),
              patch.object(mind, '_pool_call', return_value={'insights': items})):
            mind.deep_think(NOW, force=True)
    reset()
    ev = event()
    base = {'domain': 'schedule', 'refs': [mind.ref('e', ev['id'])], 'approach': 'Make a plan', 'category': 'load'}
    run([dict(base, slug='drive', line='Nobody can drive Practice'),
         dict(base, slug='cleats', line='Practice needs new cleats'),
         dict(base, slug='later', line='Practice needs new shoes')], ev)
    rows = storage.get_mind_insights()
    check({r['slug'] for r in rows} == {'drive', 'cleats'}, str(rows))
    drive = next(r for r in rows if r['slug'] == 'drive')
    storage.update_mind_insight(drive['id'], {'state': 'retired', 'outcome': 'dismissed'})
    next_ev = event(week=1)
    run([dict(base, slug='renamed-drive', line='Practice has no driver', category='different', refs=[mind.ref('e', next_ev['id'])])], next_ev)
    check(not storage.get_mind_insights(state='active'), 'reworded drive stays dismissed next week')
    for state in ('active', 'in_hand'):
        reset()
        iid = storage.add_mind_insight({'slug': 'old', 'identity': 'old:hash', 'refs': ['#efamily@g'], 'state': state,
                    'snoozed_until': time.time() + 86400 if state == 'active' else None})
        run([dict(base, slug='old', line='Practice needs new cleats')], ev)
        check(len(storage.get_mind_insights()) == 1, 'legacy twin '+state)
    for open_step in (True, False):
        reset()
        think(ev)
        row = storage.get_mind_insights()[0]
        plan = {'steps': [{'id': 's', 'kind': 'human', 'text': 'Call Dana', 'status': 'open' if open_step else 'done'}]}
        storage.update_mind_insight(row['id'], {'state': 'in_hand', 'plan_json': plan, 'proposal_json': {'proposal_id': 'old'}})
        think(event(week=1), 'new-week')
        after = storage.get_mind_insight(row['id'])
        if open_step:
            check(after['refs'] == row['refs'] and after['plan_json'] == plan, 'open work left alone')
        else:
            check(after['state'] == 'active' and not after['plan_json'] and not after['proposal_json'], 'closed occurrence starts fresh')



def scenario_second_review_matter():
    def run(ev, items):
        base={'domain':'schedule','refs':[mind.ref('e',ev['id'])],'approach':'Make a plan','category':'load'}
        with (patch.object(storage,'get_all_members',return_value=MEMBERS),
              patch.object(storage,'get_cached_schedule',return_value={'events':[ev]}),
              patch.object(storage,'get_settings',return_value={'mind_enabled':True,'llm_gemini_api_key':'fake'}),
              patch.object(mind,'_pool_call',return_value={'insights':[dict(base,**i) for i in items]})):
            mind.deep_think(NOW,force=True)
    for line in ('Practice is not covered', 'Practice is uncovered', 'Practice is still unassigned',
                 'Practice has nobody assigned', 'Nobody is free for Practice', 'Practice needs someone to take Sam',
                 'Practice needs new cleats'):
        reset(); run(event(),[{'slug':'drive','line':'Nobody can drive Practice'}])
        row=storage.get_mind_insights()[0]
        storage.update_mind_insight(row['id'],{'state':'retired','outcome':'dismissed'})
        run(event(week=1),[{'slug':'new','line':line}])
        check(not storage.get_mind_insights(state='active'), line)
    reset(); run(event(),[{'slug':'cleats','line':'Practice needs new cleats'}])
    row=storage.get_mind_insights()[0]
    storage.update_mind_insight(row['id'],{'state':'retired','outcome':'dismissed'})
    run(event(week=1),[{'slug':'drive','line':'Nobody can drive Practice'}])
    check(len(storage.get_mind_insights(state='active'))==1, 'cleats dismissal permits drive')
    for state in ('retired', 'active', 'in_hand'):
        reset()
        ev = event()
        run(ev,[{'slug':'same','line':'Practice is uncovered'}])
        row=storage.get_mind_insights()[0]
        storage.update_mind_insight(row['id'], {'state':state,'outcome':'dismissed' if state=='retired' else None,
            'matter':'drive','plan_json':{'steps':[{'id':'s','status':'open'}]} if state=='in_hand' else None,
            'snoozed_until':time.time()+86400 if state=='active' else None})
        run(event(week=1),[{'slug':'same','line':'Practice is uncovered','move':{'type':'discuss'}}])
        check(len(storage.get_mind_insights())==1, 'same words and move change: '+state)
        check(storage.get_mind_insight(row['id'])['state']==state, 'held state: '+state)
    reset(); run(event(),[{'slug':'first','line':'Practice is uncovered'}])
    row=storage.get_mind_insights()[0]
    plan={'steps':[{'id':'s','status':'open'}]}
    storage.update_mind_insight(row['id'],{'state':'in_hand','plan_json':plan,'matter':'other'})
    twin=storage.add_mind_insight(dict({k:v for k,v in row.items() if k != 'id'},slug='twin',identity='twin',state='active',matter='drive'))
    run(event(),[{'slug':'first','line':'Practice is uncovered','move':{'type':'discuss'}}])
    check(storage.get_mind_insight(row['id'])['plan_json']==plan, 'open plan wins')
    check(storage.get_mind_insight(twin)['state']=='retired', 'twin retired')



def scenario_third_review_neighbour_stays_current():
    def run(ev, items, now=NOW):
        base={'domain':'schedule','refs':[mind.ref('e',ev['id'])],'approach':'Make a plan','category':'load'}
        with (patch.object(storage,'get_all_members',return_value=MEMBERS),
              patch.object(storage,'get_cached_schedule',return_value={'events':[ev]}),
              patch.object(storage,'get_settings',return_value={'mind_enabled':True,'llm_gemini_api_key':'fake'}),
              patch.object(mind,'_pool_call',return_value={'insights':[dict(base,**i) for i in items]})):
            mind.deep_think(now,force=True)
    for held in ({'state':'retired','outcome':'dismissed'}, {'snoozed_until':time.time()+30*86400}):
        reset()
        run(event(),[{'slug':'drive','line':'Nobody can drive Practice'},{'slug':'cleats','line':'Practice needs new cleats'}])
        drive=next(r for r in storage.get_mind_insights() if r['slug']=='drive')
        other=next(r for r in storage.get_mind_insights() if r['slug']=='cleats')
        storage.update_mind_insight(drive['id'],held)
        for week in (1,2):
            ev=event(week=week)
            run(ev,[{'slug':f'c{week}','line':f'Practice needs new cleats, week {week}'}],NOW+datetime.timedelta(days=7*(week-1)))
            row=storage.get_mind_insight(other['id'])
            check(row['state']=='active' and row['line'].endswith(f'week {week}') and row['refs']==[mind.ref('e',ev['id'])], str(row))
            check(storage.get_mind_insight(drive['id'])['state']==held.get('state','active'), 'held drive untouched')
            check(len(storage.get_mind_insights())==2, 'no twin')
        run(event(week=2),[{'slug':'again','line':'Practice is uncovered'}],NOW+datetime.timedelta(days=7))
        check(not [r for r in storage.get_mind_insights(state='active') if r['id']!=drive['id']], 'the drive itself stays held')
    for line in ('The Practice form needs a parent to sign it','Practice snack duty has nobody yet',
                 'No one is available to bring snacks to Practice'):
        check(mind._matter(line)=='other', line)
        reset(); run(event(),[{'slug':'form','line':line}])
        storage.update_mind_insight(storage.get_mind_insights()[0]['id'],{'state':'retired','outcome':'dismissed'})
        run(event(week=1),[{'slug':'drive','line':'Nobody can drive Practice'}])
        check(len(storage.get_mind_insights(state='active'))==1, 'paperwork never silences a drive: '+line)


if __name__ == '__main__':
    scenario_third_review_neighbour_stays_current()
    scenario_second_review_matter()
    scenario_review_reconcile()
    scenario_series()
    scenario_all_dismissal_paths_keep_series()
    print('test_mind_series OK')
