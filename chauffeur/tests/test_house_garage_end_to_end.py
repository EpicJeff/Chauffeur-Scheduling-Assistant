"""Real learned-house chain; only HA/model/push network boundaries are replaced.

Run as a plain script. All database and token data is invented and temporary.
The application house lifecycle is used without unrelated app startup jobs.
"""
import os
import sys
import tempfile
import datetime as dt
import json
import queue
import threading
import time
import subprocess
import unittest
import inspect
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_garage_')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
import main
import pywebpush
from services import storage, ha_api, ha_events, house_watch as watch, house_finder as finder, house_learned, control_rules, house_checks as checks


class Wire:
    def __init__(self, home):
        self.home = home
        self.messages = queue.Queue()
        self.messages.put({'type': 'auth_required'})

    def send(self, raw):
        msg = json.loads(raw)
        kind = msg['type']
        if kind == 'auth':
            self.messages.put({'type': 'auth_ok'})
        elif kind == 'subscribe_events':
            self.messages.put(dict(type='result', id=1, success=True))
        elif kind == 'get_states':
            self.messages.put(dict(type='result', id=2, success=True, result=list(deepcopy(self.home.rows).values())))
        else:
            raise AssertionError(msg)

    def recv(self, timeout=1):
        try:
            return json.dumps(self.messages.get(timeout=timeout))
        except queue.Empty:
            raise TimeoutError()

    def close(self):
        self.messages.put({'type': 'closed'})


class Garage(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        watch.stop()
        watch._observed.clear()
        finder.stop()
        ha_events.stop()
        main._house_watch_sender_stop()
        for table in (storage.settings_table, storage.members_table, storage.house_checks_table,
                      storage.house_places_table, storage.house_asks_table, storage.db.table('house_devices'),
                      storage.db.table('house_presence'), storage.app_state_table, storage.push_subscriptions_table):
            table.truncate()
        storage.update_settings(dict(auth_enforce=True, house_watch_enabled=False,
            house_watch_started=False, house_watch_quiet_start='00:00', house_watch_quiet_end='00:00'))
        self.now = dt.datetime.now()
        self.mono = 1000.
        self.rows, self.history, self.reads, self.calls, self.pushes = {}, {}, [], [], []
        self.reverse = self.lost = False
        self.door_elapsed = None
        self.door_states = []
        self.interrupt_action = False
        self.add('cover.quill', 'closed', 'Moonquill garage', 'garage', 'Garage')
        self.add('person.quill', 'home', 'Quill', None, 'Garage')
        self.add('person.testerson', 'home', 'Testerson', None, 'Garage')
        self.add('light.pool', 'off', 'Pool lamp', None, 'Pool House')
        self.add('camera.pool', 'idle', 'Pool camera', None, 'Pool House', 'pool-camera')
        self.add('binary_sensor.pool', 'off', 'Pool camera motion', 'motion', 'Pool House', 'pool-camera')
        for mid in ('quill', 'testerson'):
            storage.add_member(dict(id=mid, name=mid.capitalize(), role='parent',
                ha_person_entity='person.'+mid, notify_lanes='push'))
            storage.save_push_subscription(None, {'endpoint': 'https://demo.invalid/'+mid}, member_id=mid)
        self.tokens = {mid:storage.create_member_token(mid, proof='password', minted_on='personal') for mid in ('quill','testerson')}
        self.wire = Wire(self)
        fake_dt = type('Clock', (dt.datetime,), {'now': classmethod(lambda cls, tz=None: self.now if tz is None else self.now.astimezone(tz))})
        for obj, key, value in [(ha_api, '_base_and_token', lambda: ('http://demo.invalid/api', 'invented')),
                (ha_api, '_request', self.request), (ha_api, 'ws_command', self.registry),
                (ha_events, '_connect', lambda url: self.wire), (finder, '_model', self.model),
                (finder.model_pools, 'credentials', lambda *a: ('invented', 'invented')),
                (pywebpush, 'webpush', self.push), (watch, 'clock', lambda: self.mono),
                (watch, 'wait', self.action_wait), (watch, 'dt', SimpleNamespace(datetime=fake_dt, timedelta=dt.timedelta))]:
            self.stack.enter_context(patch.object(obj, key, value))
        for name, value in vars(ha_api).items():
            if name.endswith('_cache') and isinstance(value, dict) and 'ts' in value:
                value.update(ts=0, data=None)
        ha_api._states_cache['failed'] = False
        house_learned._looking = False
        finder.start()
        self.client = TestClient(main.app)
        self.lifecycle_start()
        self.addCleanup(self.lifecycle_stop)

    def add(self, eid, state, name, dc, area, device=None):
        attrs = dict(friendly_name=name)
        if dc: attrs['device_class'] = dc
        self.rows[eid] = dict(entity_id=eid, state=state, attributes=attrs,
            last_changed=(self.now-dt.timedelta(days=12)).isoformat())
        self.history[eid] = [(self.now-dt.timedelta(days=12), state)]
        # Two rare episodes, plus motion on/off proof, in twelve invented days.
        if eid in ('cover.quill', 'light.pool', 'person.quill', 'person.testerson', 'binary_sensor.pool'):
            active = 'open' if eid.startswith('cover') else 'not_home' if eid.startswith('person') else 'on'
            for day in (9, 4):
                at = self.now-dt.timedelta(days=day)
                self.history[eid] += [(at, active), (at+dt.timedelta(hours=1), state)]
        self.rows[eid]['_demo_area'] = area
        self.rows[eid]['_demo_device'] = device

    def request(self, method, path, json_body=None, params=None, **kw):
        self.reads.append((method, path))
        if self.lost: return None
        if path == '/states': return list(deepcopy(self.rows).values())
        if path.startswith('/states/'): return deepcopy(self.rows.get(path.split('/')[-1]))
        if path == '/services': return [dict(domain='cover',services={'close_cover':{}}),dict(domain='light',services={'turn_off':{}})]
        if path == '/template':
            return [dict(id=a, name=a, entities=[e for e,r in self.rows.items() if r['_demo_area']==a]) for a in ('Garage','Pool House')]
        if path.startswith('/history/period/'):
            eid = params['filter_entity_id']
            return [[dict(**({'entity_id':eid,'attributes':{}} if i==0 else {}),last_changed=t.astimezone(dt.timezone.utc).isoformat(),state=s) for i,(t,s) in enumerate(self.history.get(eid,[]))]]
        if path == '/services/cover/close_cover' and method == 'POST':
            self.calls.append((time.perf_counter(),path,deepcopy(json_body)))
            if self.lost: return None
            self.door_elapsed = 0
            self.change('cover.quill','closing')
            return []
        raise AssertionError((method,path,json_body,params))

    def registry(self, command, **kw):
        self.reads.append(('WS',command))
        if command == 'config/entity_registry/list':
            return [dict(entity_id=e,device_id=r['_demo_device'],area_id=r['_demo_area']) for e,r in self.rows.items()]
        if command == 'config/device_registry/list': return [dict(id='pool-camera',name='Pool camera',area_id='Pool House')]
        if command == 'config/area_registry/list': return [dict(id=a,name=a) for a in ('Garage','Pool House')]
        return []

    def model(self, system, text, **kw):
        payload = json.loads(text)
        devices = {r['name']:r['entity_id'] for r in payload['devices']+payload['detectors']}
        checks = []
        for name, state, service in [('Moonquill garage','open','cover.close_cover'),('Pool lamp','on','light.turn_off')]:
            if name in devices:
                eid = devices[name]
                checks.append(dict(title=name, question='Close the Moonquill garage?' if state=='open' else 'Turn off the Pool lamp?',
                    why='Left on while away.', conditions=[dict(type='state',entity_id=eid,states=[state]),dict(type='nobody_home')],
                    for_minutes=1, action=dict(entity_id=eid,service=service,data={})))
        return dict(places=[], checks=checks, narrow=[])

    def push(self, subscription_info, data, **kw):
        self.pushes.append((time.perf_counter(),subscription_info['endpoint'].rsplit('/',1)[-1],json.loads(data)))

    def action_wait(self, seconds):
        self.mono += seconds  # Only virtual confirmation time.
        if self.interrupt_action:
            watch.begin_shutdown()
            return
        if self.door_elapsed is not None:
            self.door_elapsed += seconds
            state = ('open' if self.door_elapsed >= 3 else 'opening') if self.reverse else 'closed'
            if self.door_elapsed >= (1 if self.reverse else 3) and self.rows['cover.quill']['state'] != state:
                self.change('cover.quill',state)

    def lifecycle_start(self):
        main._house_watch_sender_start(); watch.configure(main._house_watch_send)
        finder.start(); ha_events.start(); watch.start(app_start=True)

    def lifecycle_stop(self):
        watch.begin_shutdown(); finder.stop(); watch.stop()
        main._house_watch_sender_stop(); ha_events.stop()

    def call(self, method, path='', body=None, member='quill'):
        return self.client.request(method, '/api/house-watch'+path, json=body,
            headers={'Content-Type':'application/json','X-Member-Token':self.tokens[member]})

    def eventually(self, fn, label):
        until = time.monotonic()+getattr(self,'deadline_seconds',8)
        while time.monotonic()<until:
            value = fn()
            if value: return value
            threading.Event().wait(.005)
        self.fail(label+'; finder='+str(finder.status())+'; watcher='+str(watch.health()))

    def change(self, eid, state):
        if eid=='cover.quill': self.door_states.append(state)
        self.rows[eid] = {**self.rows[eid], 'state':state,'last_changed':self.now.isoformat()}
        self.wire.messages.put(dict(type='event',id=1,event=dict(event_type='state_changed',data=dict(entity_id=eid,new_state=deepcopy(self.rows[eid])))))
        self.eventually(lambda:next((r for r in ha_api._states_cache.get('data') or [] if r['entity_id']==eid),{}).get('last_changed')==self.rows[eid]['last_changed']
            and next((r for r in ha_api._states_cache.get('data') or [] if r['entity_id']==eid),{}).get('state')==state,'event not consumed: '+eid)

    def advance(self, seconds):
        self.now += dt.timedelta(seconds=seconds); self.mono += seconds
        before = watch.health()['last_pass_ts']
        watch._force.set()  # Wake the real thread for a deterministic clock step.
        watch._wake.set()
        self.eventually(lambda:watch.health()['last_pass_ts'] != before, 'watcher did not advance')

    def enable(self):
        self.assertEqual(self.call('POST','/settings',{'enabled':True}).status_code,200)
        self.eventually(lambda:storage.get_app_state('house.learned.look_finished',False) and not house_learned._looking,'look did not finish')
        checks = self.call('GET').json()['checks']
        self.assertEqual({c['title'] for c in checks},{'Moonquill garage','Pool lamp'})
        for c in checks:
            self.assertEqual(c['replay']['status'],'ready',c)
            self.assertGreaterEqual(c['replay']['days'],11)
        self.assertEqual(self.pushes,[])
        self.assertEqual(self.call('POST','/start',{}).status_code,200)
        self.eventually(lambda:watch.health()['running'],'watcher did not start')
        self.advance(1)

    def leave(self):
        self.change('person.quill','not_home'); self.change('person.testerson','Quill Workshop')
        self.change('cover.quill','open')
        self.eventually(lambda:ha_api.get_state('cover.quill')['state']=='open','event stream did not update cache')
        self.advance(1); self.advance(61)

    def question(self):
        before = len(self.pushes); at = time.perf_counter()
        self.leave()
        self.eventually(lambda:len(self.pushes)>=before+2,'missing question push')
        items = self.pushes[before:]
        self.assertEqual({m for _,m,_ in items},{'quill','testerson'})
        self.assertEqual(len(items),2)
        msg = items[0][2]
        self.assertEqual([a['action'] for a in msg['actions']],['do','not_now'])
        self.assertIn('action_posts',msg['data'])
        self.assert_link(msg['data']['navigate_url'])
        print('TIMING change->question %.4fs (62 virtual seconds)' % (items[-1][0]-at))
        return msg

    def assert_link(self, path):
        # Execute the actual query parser, rather than duplicating its acceptance rules.
        js = Path('static/pwa_cards.js').read_text(encoding='utf-8')
        code = js+'\nconst r=pwaCardFromQuery('+json.dumps('?'+path.split('?',1)[1])+'); if(!r || r.card!=="house_ask" || !r.params.id) process.exit(3);'
        p = subprocess.run(['node','-e',code],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)

    def answer(self, msg, answer='do', member='quill'):
        post = deepcopy(msg['data']['action_posts']['do'])
        if answer!='do': post['body']['answer']=answer
        at = time.perf_counter()
        r = self.client.post(post['url'],json=post['body'],headers={'Content-Type':'application/json','X-Member-Token':self.tokens[member]})
        self.assertEqual(r.status_code,200,r.text)
        aid = post['url'].split('/')[-2]
        result = self.eventually(lambda:(a if (a:=storage.get_house_ask(aid)).get('result') else None),'missing action result')
        self.eventually(lambda:sum(aid in p['data']['navigate_url'] and not p['actions'] for _,_,p in self.pushes)>=2,'missing result fanout')
        if self.calls:
            print('TIMING tap->service %.4fs; service->result %.4fs' % (self.calls[-1][0]-at,time.perf_counter()-self.calls[-1][0]))
        return result

    def reset_episode(self):
        self.change('cover.quill','closed'); self.advance(1)
        self.eventually(lambda:not storage.get_house_check(self.cid()).get('episode'),'episode did not reset')

    def cid(self):
        return next(c['id'] for c in storage.get_house_checks() if c['title']=='Moonquill garage')

    def test_off_look_do_always_automatic_history(self):
        before = len(self.reads)
        data = self.call('GET').json()
        self.assertFalse(data['settings']['enabled']); self.assertFalse(data['started'])
        self.assertEqual(len(self.reads),before,'off overview read HA')
        self.assertEqual(self.pushes,[])
        self.enable()
        result = self.answer(self.question())
        self.assertEqual(result['result_status'],'done'); self.assertIn('closed',result['result'])
        self.assertGreaterEqual(self.door_elapsed,3)
        self.assertIn('closing',self.door_states)
        self.assertEqual(self.calls[-1][2],{'entity_id':'cover.quill'})
        asks = self.call('GET','/asks').json()['asks']
        self.assertEqual(next(a for a in asks if a['id']==result['id'])['answered_by'],'Quill')
        self.reset_episode()
        self.answer(self.question(),'always','testerson')
        self.reset_episode()
        before=len(self.pushes)
        self.leave()
        self.eventually(lambda:len(self.calls)==3,'automatic close missing')
        self.eventually(lambda:len(self.pushes)>=before+2,'automatic result missing')
        history=next(c for c in self.call('GET').json()['checks'] if c['id']==self.cid())['last']
        self.assertEqual(len(history),3)
        self.assertEqual([a['answered_by'] for a in history],['Testerson','Testerson','Quill'])
        self.assertEqual([bool(a['auto']) for a in history],[True,False,False])

    def test_reverse_no_retry_next_time_asks(self):
        self.enable(); self.reverse=True
        result=self.answer(self.question(),'always')
        self.assertEqual(result['result_status'],'did not finish'); self.assertIn('did not close',result['result'])
        self.assertEqual(self.door_states[-3:],['closing','opening','open'])
        self.advance(120); self.assertEqual(len(self.calls),1)
        # End the situation by coming home: never report a successful closed
        # read, which would correctly clear the failed-device safety latch.
        self.change('person.quill','home'); self.advance(1)
        self.question(); self.assertEqual(len(self.calls),1)

    def test_lost_between_yes_and_call_never_retries(self):
        self.enable(); msg=self.question()
        # Block the final fresh state read after the real route has claimed the answer.
        original=self.request
        def lose(method,path,**kw):
            if path=='/states/cover.quill': self.lost=True
            return original(method,path,**kw)
        with patch.object(ha_api,'_request',lose): result=self.answer(msg)
        self.assertEqual(result['result_status'],'not confirmed'); self.assertEqual(self.calls,[])
        self.lost=False
        self.wire.send(json.dumps({'type':'get_states'}))  # reconnect snapshot
        self.eventually(lambda:not ha_api.states_unreachable(),'reconnect snapshot')
        self.advance(120); self.assertEqual(self.calls,[])

    def test_two_answers_one_action(self):
        from concurrent.futures import ThreadPoolExecutor
        self.enable(); msg=self.question(); post=msg['data']['action_posts']['do']
        barrier=threading.Barrier(2)
        def tap(mid):
            barrier.wait()
            return self.client.post(post['url'],json=post['body'],headers={'Content-Type':'application/json','X-Member-Token':self.tokens[mid]})
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(tap,self.tokens))
        self.assertEqual(sorted(r.status_code for r in results),[200,409])
        self.eventually(lambda:len(self.calls)==1,'no action'); self.advance(120)
        self.assertEqual(len(self.calls),1)

    def test_permission_removed_after_always(self):
        self.enable(); self.answer(self.question(),'always'); self.reset_episode()
        s=storage.get_settings(); grid=control_rules.default_rules(s); grid['people']['parent']['garage']='no'
        storage.update_settings({**s,'ha_control':grid})
        before=len(self.pushes); self.leave()
        self.eventually(lambda:len(self.pushes)>=before+2,'permission removal should ask')
        self.assertEqual(len(self.calls),1); self.assertEqual(storage.get_house_check(self.cid())['mode'],'ask')

    def test_unknown_phone_stays_quiet(self):
        self.enable(); self.change('person.quill','unknown'); self.change('person.testerson','not_home'); self.change('cover.quill','open')
        self.advance(1); self.advance(120)
        self.assertEqual(self.pushes,[]); self.assertEqual(self.calls,[])
        self.assertEqual(storage.get_house_asks(),[])

    def test_return_before_deadline_stays_quiet(self):
        self.enable(); self.change('person.quill','not_home'); self.change('person.testerson','Quill Workshop'); self.change('cover.quill','open')
        self.advance(1); self.advance(30); self.change('person.quill','home'); self.advance(1); self.advance(90)
        self.assertEqual(self.pushes,[]); self.assertEqual(self.calls,[])

    def test_restart_open_question_still_answers_once(self):
        self.enable(); msg=self.question(); count=len(self.pushes)
        self.lifecycle_stop(); self.wire=Wire(self); self.lifecycle_start(); self.advance(120)
        self.assertEqual(len(self.pushes),count)
        result=self.answer(msg); self.assertEqual(result['result_status'],'done')
        self.advance(120); self.assertEqual(len(self.calls),1)

    def test_unproven_notification_close_and_always(self):
        self.enable(); msg=self.question(); post=msg['data']['action_posts']['do']
        self.tokens['quill']=storage.create_member_token('quill',proof='none',minted_on='personal')
        headers={'X-Member-Token':self.tokens['quill']}
        for choice in ('do','always'):
            r=self.client.post(post['url'],json={'answer':choice},headers=headers)
            self.assertEqual((r.status_code,r.json().get('needs')),(403,'pin'))
            self.assertEqual(storage.get_house_ask(post['url'].split('/')[-2])['state'],'open')
        self.assertEqual(self.calls,[])
        self.tokens['quill']=storage.create_member_token('quill',proof='pin',minted_on='personal')
        self.answer(msg,'always')

    def test_indoor_motion_fallback_then_hand_close_list(self):
        self.enable(); self.answer(self.question(),'always'); self.reset_episode()
        self.change('binary_sensor.pool','on')
        before=len(self.pushes); calls=len(self.calls); self.leave()
        self.eventually(lambda:len(self.pushes)>=before+2,'indoor motion should ask')
        self.assertEqual(len(self.calls),calls)
        aid=storage.get_house_check(self.cid())['episode']
        # Also exercise the worker fallback which clears the answer timestamp.
        a=storage.get_house_ask(aid)
        storage.update_house_ask(aid,{'state':'answered'})
        watch._fallback(storage.get_house_ask(aid),storage.get_house_check(self.cid()),'Please choose again.')
        self.change('cover.quill','closed'); self.advance(1)
        self.assertEqual(self.call('GET','/asks').status_code,200)

    def test_restart_in_flight_tells_every_recipient(self):
        self.enable(); msg=self.question(); post=msg['data']['action_posts']['do']
        self.interrupt_action=True
        r=self.client.post(post['url'],json=post['body'],headers={'X-Member-Token':self.tokens['quill']})
        self.assertEqual(r.status_code,200)
        self.eventually(lambda:watch._halt.is_set(),'action did not reach confirmation')
        self.lifecycle_stop()
        aid=post['url'].split('/')[-2]
        self.assertTrue(storage.get_house_ask(aid)['call_attempted'])
        watch._observed.clear(); watch._began.clear(); watch._deadlines.clear()
        self.wire=Wire(self); self.interrupt_action=False; self.lifecycle_start()
        self.eventually(lambda:storage.get_house_ask(aid).get('result'),'restart result missing')
        self.eventually(lambda:sum(aid in p['data']['navigate_url'] and not p['actions'] for _,_,p in self.pushes)>=2,'restart result fanout missing')
        self.assertEqual(storage.get_house_ask(aid)['state'],'failed')
        self.assertEqual({mid for _,mid,p in self.pushes if aid in p['data']['navigate_url'] and not p['actions']},{'quill','testerson'})
        self.advance(120); self.assertEqual(len(self.calls),1)

    def test_urgent_asks_in_quiet_hours(self):
        self.enable()
        now=self.now.strftime('%H:%M')
        self.assertEqual(self.call('POST','/settings',{'quiet_start':now,'quiet_end':(self.now+dt.timedelta(hours=1)).strftime('%H:%M')}).status_code,200)
        self.question()

    def test_moving_door_keeps_question_until_settled(self):
        self.enable(); msg=self.question(); aid=msg['data']['action_posts']['do']['url'].split('/')[-2]
        for state in ('closing','opening'):
            self.change('cover.quill',state); self.advance(1)
            self.assertEqual(storage.get_house_ask(aid)['state'],'open')
        self.advance(121)
        self.assertEqual(storage.get_house_ask(aid)['state'],'open')
        self.change('cover.quill','open'); self.advance(1)
        self.assertEqual(storage.get_house_check(self.cid())['episode'],aid)


class RuntimeBreaks(unittest.TestCase):
    def test_six_review_breaks(self):
        rows=[
            (watch,'_act',"until = clock() + (60 if domain in ('cover', 'lock', 'valve') else 5)","until = clock()",'test_off_look_do_always_automatic_history'),
            (checks,'_holds',"if value in ('opening', 'closing') and 'open' in states:","if False:",'test_moving_door_keeps_question_until_settled'),
            (watch,'_recover_unfinished',"if ask['state'] == 'answered' and not ask.get('result'):","if False:",'test_restart_in_flight_tells_every_recipient'),
            (control_rules,'who_from_request','proven, at_panel = request_facts(headers, query)','proven, at_panel = True, False','test_unproven_notification_close_and_always'),
            (watch,'_motion',"    if not any(x['type'] == 'nobody_home' for x in c['conditions']):","    return None\n    if not any(x['type'] == 'nobody_home' for x in c['conditions']):",'test_indoor_motion_fallback_then_hand_close_list'),
            (watch,'_restart_notices','_notify(current)','pass','test_restart_in_flight_tells_every_recipient'),
        ]
        for obj,name,old,new,method in rows:
            source=inspect.getsource(getattr(obj,name)); self.assertIn(old,source)
            namespace=dict(vars(obj));exec(compile(source.replace(old,new,1),'<garage runtime break>','exec'),namespace)
            control=Garage(method);control.deadline_seconds=1.5
            baseline=unittest.TestResult();control.run(baseline)
            self.assertTrue(baseline.wasSuccessful(), (name,baseline.errors,baseline.failures))
            case=Garage(method);case.deadline_seconds=1.5
            result=unittest.TestResult()
            with patch.object(obj,name,namespace[name]): case.run(result)
            self.assertTrue(result.failures, (name,result.errors))
            print('CAUGHT garage break:',name)


if __name__=='__main__': unittest.main()
