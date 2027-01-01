"""Persistence, one-time offers and watcher execution using invented devices."""
from harness import check
from test_house_habits import evidence, ROW, NOW
from services import house_habits as habits, house_finder as finder, house_watch as watch, house_replay, storage, ha_api, control_rules
from unittest.mock import patch
from contextlib import ExitStack
from copy import deepcopy
import datetime as dt
import time

def run():
    real_read_logbook=ha_api.read_logbook
    for table in (storage.house_checks_table,storage.house_asks_table,storage.app_state_table,storage.db.table('house_devices')): table.truncate()
    settings=dict(house_watch_enabled=True,house_watch_started=True,house_watch_sensitivity='medium',house_watch_quiet_start='22:00',house_watch_quiet_end='06:00')
    member=dict(id='quill',name='Quill',role='parent')
    with ExitStack() as stack:
        stack.enter_context(patch.object(storage,'get_settings',lambda:settings))
        stack.enter_context(patch.object(watch,'_recipients',return_value=[member]))
        stack.enter_context(patch.object(watch,'_members',return_value=[member]))
        stack.enter_context(patch.object(storage,'get_member',return_value=member))
        stack.enter_context(patch.object(finder,'_guard',return_value=None))
        stack.enter_context(patch.object(ha_api,'read_logbook',return_value=evidence()))
        stack.enter_context(patch.object(ha_api,'states_unreachable',return_value=False))
        stack.enter_context(patch.object(ha_api,'mode',return_value='external'))
        sent=[]; watch._halt.clear(); watch._closing=False; watch.configure(lambda m,v:sent.append(v))
        reader=finder._History()
        reader.read=lambda eid: [(NOW-dt.timedelta(days=30),'on')]
        check(finder._habits(NOW,[ROW],reader,[],[],lambda x:None,True),'habit saved')
        cs=storage.get_house_checks(); check(cs,'habit exists')
        check(len(sent)==1 and sent[0]['kind']=='habit_offer','batched offer')
        watch.configure(lambda m,v:sent.append(v)); watch.offer_habits(NOW)
        check(len(sent)==1,'restart never repeats')
        c=next(c for c in cs if c['action']['service']=='light.turn_off')
        storage.update_house_check(c['id'],dict(edited_by_person=True,conditions=[c['conditions'][0],dict(type='between',start='21:00',end='23:00')],habit={'days_done':0}))
        finder._habits(NOW,[ROW],reader,[],[],lambda x:None,True)
        updated=storage.get_house_check(c['id'])
        check(updated['habit']['days_done']==21 and updated['conditions'][1]['start']=='21:00','edited time stays, numbers update')
        storage.update_house_check(c['id'],dict(retired=True))
        finder._habits(NOW,[ROW],reader,[],[],lambda x:None,True)
        check(storage.get_house_check(c['id'])['retired'],'retired stays retired')
        # Reset offer ledger to test deferred delivery, independently of discovery.
        storage.set_app_state('house.habits.offered',{})
        storage.update_house_check(c['id'],dict(retired=False,edited_by_person=False,changed_by=None,habit_offer_sent=False,habit_offer_complete=False))
        for fields,at in [({'house_watch_started':False},NOW),({'house_watch_started':True,'house_watch_sensitivity':'low'},NOW),({'house_watch_sensitivity':'medium'},NOW.replace(hour=23))]:
            settings.update(fields); watch.offer_habits(at)
            check(len(sent)==1,'not started, low or quiet defers')
        watch.offer_habits(NOW.replace(hour=7)); check(len(sent)==1,'early morning waits')
        member['quiet_start']='21:00'; member['quiet_end']='10:00'
        watch.offer_habits(NOW.replace(hour=9)); check(len(sent)==1,'personal quiet hours wait without claim')
        watch.offer_habits(NOW.replace(hour=10)); check(len(sent)==2,'morning delivers pending offers')
        check('most days' in sent[-1]['text'],'daily offer wording')
        with patch.object(storage,'get_house_checks',side_effect=AssertionError('duplicate checks read')), patch.object(storage,'get_house_asks',side_effect=AssertionError('idle asks read')), patch.object(storage,'get_app_state',side_effect=AssertionError('idle state read')):
            watch.offer_habits(NOW, [])
            watch.offer_habits(NOW, storage.house_checks_table.all())
        # Missing logbook is not a stopped habit; three successful empty nights are.
        before=deepcopy(storage.get_house_checks())
        with patch.object(ha_api,'read_logbook',return_value=None):
            try: finder._habits(NOW,[ROW],reader,[],[],lambda x:None,True)
            except RuntimeError: pass
        check(storage.get_house_checks()==before,'failed read preserves habits')
        with patch.object(ha_api,'read_logbook',return_value=[]):
            for i in range(3): finder._habits(NOW+dt.timedelta(days=i),[ROW],reader,[],[],lambda x:None,True)
        check(not storage.get_house_check(c['id']),'three missed nights remove untouched habit')
        # Exercise real batching and finder accounting with 400 long ids.
        devices=[{**ROW,'entity_id':'light.'+'quill_long_device_'*4+str(i)} for i in range(400)]
        with patch.object(ha_api,'read_logbook',real_read_logbook), patch.object(ha_api,'_request',return_value=[]) as read:
            start=time.perf_counter(); finder._habits(NOW,devices,reader,[],[],lambda x:None,False)
            check(read.call_count>1,'400 long ids use bounded batches')
            check(finder.status()['habits_reads']==read.call_count,'real network count reported')
            print('400 long devices: %d logbook reads, %.4fs mocked elapsed'%(read.call_count,time.perf_counter()-start))
        watch.configure(None)

def watcher():
    for table in (storage.house_checks_table,storage.house_asks_table,storage.db.table('house_devices')): table.truncate()
    c=next(c for c in habits.find([ROW],evidence(),NOW) if c['action']['service']=='light.turn_off')
    c.update(id=c['identity'],mode='ask',replay={'status':'frequent'},retired=False)
    c['conditions'].append(dict(type='weekday',days=list(habits.checks.WEEKDAYS[:5])))
    storage.save_house_check(c)
    rows={'light.quill':dict(entity_id='light.quill',state='on',attributes={},last_changed=NOW.isoformat())}
    settings=dict(house_watch_enabled=True,house_watch_started=True,house_watch_sensitivity='high',house_watch_quiet_start='00:00',house_watch_quiet_end='00:00')
    with ExitStack() as stack:
        stack.enter_context(patch.object(storage,'get_settings',lambda:settings))
        stack.enter_context(patch.object(watch,'_recipients',return_value=[dict(id='quill',role='parent')]))
        stack.enter_context(patch.object(watch,'_permission',return_value=control_rules.Decision(True,None,[],"")))
        stack.enter_context(patch.object(watch,'_catalogue',return_value={'light.quill':{}}))
        stack.enter_context(patch.object(storage,'get_member',return_value=dict(id='quill',role='parent')))
        stack.enter_context(patch.object(ha_api,'get_states',side_effect=lambda **kw:list(rows.values())))
        stack.enter_context(patch.object(ha_api,'states_unreachable',return_value=False))
        stack.enter_context(patch.object(ha_api,'mode',return_value='external'))
        submitted=[]
        real_datetime=dt.datetime
        class Clock(real_datetime):
            @classmethod
            def now(cls,tz=None): return due
        stack.enter_context(patch.object(ha_api,'has_service',return_value=True))
        stack.enter_context(patch.object(ha_api,'get_state_fresh',side_effect=lambda eid:deepcopy(rows[eid])))
        def call(domain,service,data):
            submitted.append(data['entity_id']); rows[data['entity_id']]['state']='off'
        stack.enter_context(patch.object(ha_api,'call_service',side_effect=call))
        stack.enter_context(patch.object(watch,'_submit',side_effect=lambda aid,who:watch._act(aid,who)))
        watch._halt.clear(); watch._began.clear(); watch._deadlines.clear(); watch._first=False
        who=control_rules.Who('parent','quill',None,True)
        check(not watch.set_mode(c['id'],'always',who).get('error'),'hand over via existing mode path')
        window=next(x for x in c['conditions'] if x['type']=='between')
        h,m=map(int,window['start'].split(':')); due=NOW.replace(hour=h,minute=m,second=0)
        watch.tick(due-dt.timedelta(minutes=1)); check(not submitted,'not early')
        with patch.object(watch.dt,'datetime',Clock): watch.tick(due)
        check(len(submitted)==1 and rows['light.quill']['state']=='off','real watcher calls and confirms action at due minute')
        storage.update_house_check(c['id'],dict(episode=None)); submitted.clear()
        rows['light.quill']['state']='off'; watch.tick(due+dt.timedelta(days=1)); check(not submitted,'already done by person')
        rows['light.quill']['state']='on'; watch.tick(due+dt.timedelta(days=5)); check(not submitted,'Saturday excluded')

if __name__=='__main__':
    run(); watcher(); print('house habits flow passed')
