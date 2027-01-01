"""Weekday seams, DST wall clocks, and public learned metadata/edits."""
from harness import check, ET
from test_house_habits import evidence, ROW, NOW
from services import house_habits as habits, house_checks as checks, house_finder as finder, house_replay as replay, house_watch as watch, house_learned as learned, ha_api, storage, house, control_rules
from unittest.mock import patch
from contextlib import ExitStack
from copy import deepcopy
import datetime as dt

def run():
    c=next(c for c in habits.find([ROW],evidence(),NOW) if c['action']['service']=='light.turn_off')
    check(any(c['action']['service']=='light.turn_on' for c in habits.find([ROW],evidence(),NOW)),'turning on is a habit too')
    for start in (dt.datetime(2026,3,1),dt.datetime(2026,10,22)):
        rows=evidence()
        origin=dt.datetime.fromisoformat(rows[0]['when'])
        for row in rows:
            local=start+(dt.datetime.fromisoformat(row['when'])-origin)
            row['when']=local.replace(tzinfo=ET).astimezone(dt.timezone.utc).isoformat()
        end=start+dt.timedelta(days=22,hours=12)
        # Conversion itself is exercised on the host's configured local clock.
        found=habits.find([ROW],rows,end)
        check(found and all(h['habit']['span_minutes']<=60 for h in found),'clock change retains a tight wall-clock cluster')
    bad=evidence()
    for row in bad:
        if row['state']=='on': row['state']='unavailable'
    check(not habits.find([ROW],bad,NOW),'no reading is not manual evidence')
    switch={**ROW,'entity_id':'switch.garage_opener','domain':'switch'}
    check(not habits.eligible([switch]),'relay guard, regardless of logbook')
    weekday=dict(type='weekday',days=list(checks.WEEKDAYS[:5]))
    old={**c,'conditions':c['conditions']+[weekday]}
    check(not finder._narrower(old,c),'cannot remove weekday restriction')
    check(finder._narrower(c,old),'adding weekdays narrows')
    narrower={**old,'conditions':c['conditions']+[dict(type='weekday',days=['mon'])]}
    check(finder._narrower(old,narrower) and not finder._narrower(narrower,old),'weekday subset is narrower')
    start=dt.datetime(2027,1,8,23,50); end=start+dt.timedelta(hours=1)
    continuous={**c,'conditions':[c['conditions'][0],weekday]}
    result=replay.replay(continuous,{'light.quill':[(start,'on')]},{},[],start,end)
    check(result['asks'][0]['until']==dt.datetime(2027,1,9).isoformat(),'replay ends weekday episode at midnight without device event')
    boundary=watch._next_boundary(continuous,start,{})
    check(boundary==dt.datetime(2027,1,9).timestamp(),'watcher wakes at midnight')
    for table in (storage.house_checks_table,storage.house_places_table,storage.house_asks_table): table.truncate()
    c.update(id=c['identity'],retired=False,mode='ask',replay={'status':'frequent','days':21,'asks':[]})
    c['conditions'].append(weekday); c['habit']['days']=weekday['days']; c['habit_offer_sent']=True; storage.save_house_check(c)
    who=control_rules.Who('parent','quill',None,True)
    with ExitStack() as stack:
        stack.enter_context(patch.object(learned,'person',return_value={'id':'quill','role':'parent'}))
        stack.enter_context(patch.object(watch,'_settings',return_value=dict(enabled=True,started=True,sensitivity='high',quiet_start='00:00',quiet_end='00:00',adults=False)))
        stack.enter_context(patch.object(ha_api,'mode',return_value='external'))
        stack.enter_context(patch.object(ha_api,'states_unreachable',return_value=False))
        stack.enter_context(patch.object(house,'_catalogue',return_value=[{**ROW,'state':'on'}]))
        stack.enter_context(patch.object(storage,'get_all_members',return_value=[]))
        stack.enter_context(patch.object(finder,'retest',return_value=None))
        stack.enter_context(patch.object(learned,'background',return_value=None))
        overview=learned.overview(who)['checks'][0]
        check(overview['source']=='habit' and overview['habit']==c['habit'] and overview['habit_offer'],'metadata and offer in overview')
        check('Monday to Friday nights' in overview['watches'] and overview['speaks'],'plain weekdays, frequent habit speaks at High')
        learned.edit_check(who,c['id'],{'between':{'start':'22:00','end':'23:00'}})
        check(weekday in storage.get_house_check(c['id'])['conditions'],'page edits preserve weekdays')

if __name__=='__main__':
    run(); print('house habits contract passed')
