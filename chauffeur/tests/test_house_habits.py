"""Invented logbook evidence, pure habits and fail-closed HA reader."""
from harness import check
import datetime as dt
from unittest.mock import patch
from services import house_habits as habits, ha_api

NOW = dt.datetime(2027, 1, 25, 12)
ROW = dict(entity_id='light.quill', name='Quill porch light', domain='light', _state={'attributes': {}})

def evidence(days=21, minutes=None, weekdays=None):
    rows=[]
    for i in range(days, 0, -1):
        day=NOW.date()-dt.timedelta(days=i)
        if weekdays is not None and day.weekday() not in weekdays: continue
        at=dt.datetime.combine(day, dt.time(23)) + dt.timedelta(minutes=(minutes or [0,-5,5])[i % len(minutes or [0,-5,5])])
        rows.extend([dict(entity_id='light.quill', when=(at-dt.timedelta(hours=8)).isoformat(), state='on', context_user_id='quill'),
                     dict(entity_id='light.quill', when=at.isoformat(), state='off', context_user_id='quill')])
    # Coverage is supplied by a known event, never by the requested interval.
    rows.insert(0,dict(entity_id='light.quill',when=(NOW-dt.timedelta(days=days, hours=12)).isoformat(),state='off'))
    return rows

def find(rows, **kw):
    return habits.find([ROW], rows, NOW, **kw)

def test_rules():
    c=next(c for c in find(evidence()) if c['action']['service']=='light.turn_off')
    check(c['habit']['days_done']==21, '21 days of manual actions')
    check(c['importance']=='minor' and c['for_minutes']==0, 'ordinary minor check')
    check(c['conditions'][0]['states']==['on'], 'watch situation the action ends')
    check(not find(evidence(5)), 'five days insufficient')
    check(not find(evidence(minutes=[-120,120])), 'two distant clusters')
    for weekdays in (range(5), (5,6)):
        cs=find(evidence(30,weekdays=weekdays))
        check(cs and next(x for x in cs[0]['conditions'] if x['type']=='weekday')['days']==[habits.checks.WEEKDAYS[i] for i in weekdays], 'weekday subset')
    check(find(evidence(minutes=[50,60,70])), 'circular midnight cluster')
    auto=evidence()
    for r in auto: r.update(context_domain='automation')
    check(not find(auto), 'automations excluded')
    own=[('light.quill', dt.datetime.fromisoformat(r['when']).timestamp()-20) for r in evidence()]
    check(not find(evidence(), own_actions=own), 'own actions excluded')
    cut=evidence()
    for r in cut:
        r.pop('context_user_id',None)
    cut += [{**r,'entity_id':'light.testerson'} for r in cut]
    check(not find(cut), 'unnamed simultaneous changes excluded')
    check(not find([r for r in evidence(30) if dt.datetime.fromisoformat(r['when']) < NOW-dt.timedelta(days=14)]), 'ended habit')
    check(not habits.find([{**ROW,'entity_id':'switch.garage_opener','domain':'switch'}], [{**r,'entity_id':'switch.garage_opener'} for r in evidence()], NOW), 'relay denied')
    check(not find(None), 'missing logbook')
    check(not find([{'bad':True}]), 'malformed logbook')

def test_reader():
    for response in (None, {}, [False], [{'when':'bad','entity_id':'light.quill','state':'off'}]):
        with patch.object(ha_api,'_request',return_value=response):
            check(ha_api.read_logbook(['light.quill'],NOW-dt.timedelta(days=30),NOW) is None,'bad response fails closed')
    with patch.object(ha_api,'_request',side_effect=RuntimeError('offline')):
        check(ha_api.read_logbook(['light.quill'],NOW-dt.timedelta(days=30),NOW) is None,'never raises')
    with patch.object(ha_api,'_request',return_value=evidence()) as request:
        check(ha_api.read_logbook(['light.quill'],NOW-dt.timedelta(days=30),NOW),'reader returns entries')
        check(request.call_args.kwargs['timeout']==30,'30 second limit')

def test_fix_regressions():
    from urllib.parse import urlencode
    ids=['light.'+'quill_long_device_name_'*3+str(i) for i in range(400)]
    with patch.object(ha_api,'_request',return_value=[]) as request:
        check(ha_api.read_logbook(ids,NOW-dt.timedelta(days=30),NOW)==[], 'empty batches valid')
        check(request.call_count>1, 'long ids batched')
        for call in request.call_args_list:
            check(len(call.args[1]+'?'+urlencode(call.kwargs['params']))<6000, 'bounded encoded URL')
            check(dt.datetime.fromisoformat(call.kwargs['params']['end_time']).tzinfo is not None, 'offset on end')
            from urllib.parse import unquote
            check(dt.datetime.fromisoformat(unquote(call.args[1].removeprefix('/logbook/'))).tzinfo is not None, 'offset on start')
    with patch.object(ha_api,'_request',side_effect=[[],None]) as request:
        check(ha_api.read_logbook(ids,NOW-dt.timedelta(days=30),NOW) is None, 'one failed batch fails whole read')
    def stopped(): raise RuntimeError('stopped')
    with patch.object(ha_api,'_request',return_value=[]) as request:
        try: ha_api.read_logbook(ids,NOW-dt.timedelta(days=30),NOW,guard=stopped)
        except RuntimeError: pass
        check(not request.called, 'stop before batch')
    mixed=evidence()+[{},dict(entity_id='light.quill',when=NOW.isoformat(),state=None)]
    with patch.object(ha_api,'_request',return_value=mixed):
        check(ha_api.read_logbook(['light.quill'],NOW-dt.timedelta(days=30),NOW), 'odd rows skipped')
    broken=[]
    for row in evidence():
        if row['state']=='off': broken.append({**row,'when':(dt.datetime.fromisoformat(row['when'])-dt.timedelta(seconds=1)).isoformat(),'state':None})
        broken.append(row)
    with patch.object(ha_api,'_request',return_value=broken):
        check(not any(c['action']['service']=='light.turn_off' for c in find(ha_api.read_logbook(['light.quill'],NOW-dt.timedelta(days=30),NOW))), 'null breaks preceding state')
    timer=evidence(minutes=[0])
    for row in timer: row.pop('context_user_id',None)
    check(not find(timer), 'precise unnamed timer excluded')
    check(find(evidence(minutes=[0])), 'precise named person allowed')

if __name__=='__main__':
    test_rules(); test_reader(); test_fix_regressions()
    print('house habits rules passed')
