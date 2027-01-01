"""Second review regressions, using invented Quill data and isolated storage."""
from harness import check
import datetime as dt
import itertools
import inspect
import time
import unittest
from copy import deepcopy
from unittest.mock import patch
import test_house_watch_endpoints as api
from services import house_checks as checks, house_learned as learned, house_watch as watch
from services import house_places as places, house_replay as replay, house_finder as finder, storage, control_rules


class Fix2(unittest.TestCase):
    setUp = api.Endpoints.setUp
    call = api.Endpoints.call

    def unproven(self):
        return patch.object(control_rules, 'who_from_request', return_value=control_rules.Who('parent','parent',None,False))

    def test_1_alarm_edits(self):
        cases=[([], {'between':{'start':'03:00','end':'03:01'},'for_minutes':0},403),
               ([dict(type='between',start='22:00',end='06:00')], {'between':{'start':'12:00','end':'12:01'},'for_minutes':0},403),
               ([dict(type='state',entity_id='light.quill',states=['on'])], {'for_minutes':10},403),
               ([dict(type='between',start='22:00',end='23:00')], {'between':{'start':'21:00','end':'23:30'}},200)]
        with self.unproven(), patch.object(finder,'retest'):
            for extra,body,status in cases:
                storage.save_house_check({**self.c,'importance':'urgent','conditions':self.c['conditions']+extra})
                before=storage.get_house_check('quill')
                r=self.call('POST','/checks/quill',body=body)
                self.assertEqual(r.status_code,status,r.text)
                if status==403: self.assertEqual(storage.get_house_check('quill'),before)

    def test_2_relays(self):
        # Joined with words nobody listed, and ordinary words for the same thing.
        forbidden=['housearming','armhome','rearm','windowarm','switcharm','arm','house_disarm','disarm','arm_away','housearmed','alarmo','locked','unlocked','latches','security_system','barrier',
                   'gatemotor','gatecontroller','slidinggate','entrygate','northgate','rollerdoor','overheaddoor','entrydoor','doorentry',
                   'doorbuzzer','padlock','autolock','magnetlock','electromagneticlock','electriclock','alarmsystem','burglaralarm','smokealarm',
                   'firealarm','outdoorsiren','sirenstrobe','garage_outlet','gate_plug','garage_door_opener_charger','front_door_lock','door_strike','house_alarm','siren','gate1','front_gates','garagedoor','door2_opener2',
                   'gateopener','doorlock','frontgate','maglock','sidegate2','drivewaygate','housealarm','doorstrike','deadbolt','door_lock_light','alarm_lamp','locks','opener3','strikes','alarms','sirens','garage','door','gate','unlock','latch']
        allowed=['towelwarmer','warm_lamp','farmhouse','outdoor_heater','clock','gateway','indoor_plants','driveway','locker_fan','doorway','garden_pump','porch','quill','lamp','lights','desk_lamp','water_pump','garden','fan']
        lit=['garage_heater','garage_fan','garage_freezer','garage_dehumidifier','garage_charger','garage_tv','garage_radio','garage_air_compressor',
             'garage_led','garage_lighting','garage_bulb','garage_spotlight','back_door_floodlight','garagelight','security_light','garage_light','front_door_light','gate_lamps','garage_door_lights2']
        forbidden += ['Buzz in','buzz','doorbuzz','dead bolt','dead_bolt','bolt','vault','burglar','intruder','intrusion','perimeter','panic','away mode','awaymode','main entrance release','front entry','roller shutter','farmhousearm','warmarm','armyaway','harmonyarm','housearmwarmer','house arm','arm home','arm away','HouseArming','House arm monitor light','House arms','Away modes']
        forbidden += ['Unbolt','Unbolt front','Slidebolt','Motorbolt','Bolted','Burglary system','Burglarpanel','Intruderalert','Intrusiondetector','Panicbutton','Perimeterbeam','Bankvault','Vaultrelease','Awaymodeswitch','Monitor arm home light','Monitor arm away lamp','Monitor arm night lamp','Monitor arm stay lamp','Monitor arm mode lamp','Monitor arm on light','Monitor arm off light']
        allowed += ['Platewarmer','Mugwarmer','Bottlewarmer','Footwarmer','Warmlight','Warmwhite lamp','Farmlight','Farmer lamp','Harmonyhub','Armchairlamp','Charming lamp','Carpentry bench','Chevy Bolt charger','Thunderbolt','Vaulted ceiling light']
        allowed += ['Garmin charger','Harman Kardon','Harman speaker','Solarmonitor','Windfarm','Antfarm light','Parmesan fridge','Carmen','Karma','Marmot lamp','Armadillo lamp','Starmix vacuum','Barmirror light','Lukewarm','Prewarm','Bedwarming pad','Swing arm lamp','Monitor arm light','Swing arms lamps','Monitor arms lights','swingarmlamp','monitorarmlight','Solar monitor','Bed warming pad','Harman speakers']
        for name,service in itertools.product(forbidden+allowed+lit,('turn_on','turn_off')):
            eid='switch.'+name
            c={**self.c,'conditions':[dict(type='state',entity_id=eid,states=['on'])], 'action':dict(entity_id=eid,service='switch.'+service,data={})}
            refused=name in forbidden or (name in lit and service=='turn_on')
            with self.subTest(name=name,service=service):
                if refused:
                    with self.assertRaises(ValueError): checks.validate(c,{eid:{}})
                    self.assertFalse(checks.can_always(c))
                    storage.save_house_check({**c,'id':'quill'})
                    view=watch.ask_view(dict(id='q',check_id='quill',state='open'))
                    self.assertFalse(any(b['answer'] in ('do','always') for b in view['buttons']))
                else: checks.validate(c,{eid:{}})
        # The same table governs a friendly name and the real stored-action worker.
        for name,service in itertools.product(forbidden+allowed+lit,('turn_on','turn_off')):
            eid='switch.relay_1'
            c={**self.c,'conditions':[dict(type='state',entity_id=eid,states=['on'])], 'action':dict(entity_id=eid,service='switch.'+service,data={})}
            refused=name in forbidden or (name in lit and service=='turn_on')
            attrs={'friendly_name':name}
            self.assertEqual(checks.action_allowed(c,{eid:attrs}),not refused,(name,service))
            storage.save_house_check(c)
            aid=storage.save_house_ask(dict(check_id='quill',state='answered',opened_ts=time.time(),recipients=['parent'],device_name=name))
            row=dict(entity_id=eid,state='on',attributes=attrs)
            with patch.object(watch,'_cancel_or_question',return_value=False), patch.object(watch,'_snapshot'), patch.object(checks,'evaluate',return_value=True), patch.object(watch,'_clear_devices'), patch.object(watch,'_wanted',return_value=True), patch.object(watch,'_permission',return_value=type('D',(),{'allowed':True})()), patch.object(watch.ha_api,'has_service',return_value=True), patch.object(watch.ha_api,'get_states',return_value=[row]), patch.object(watch.ha_api,'get_state_fresh',return_value=row), patch.object(watch.ha_api,'call_service') as call, patch.object(watch,'_finish') as finish:
                watch._act(aid,control_rules.Who('parent','parent',None,True))
                self.assertEqual(call.call_count,0 if refused else 1,(name,service,finish.call_args))
                self.assertEqual(finish.call_args.args[1],'refused' if refused else 'done',(name,service))
        with self.assertRaises(ValueError):
            checks.validate({**c,'action':{**c['action'],'service':'switch.turn_off'}},{eid:{'friendly_name':'Front gate'}})

    def test_3_atomic_refusal(self):
        with self.unproven(), patch.object(finder,'retest'):
            for mode,field,value in itertools.product(checks.MODES, ('importance','for_minutes','between'), (0,)):
                body={'mode':mode,field:{'importance':'urgent','for_minutes':10,'between':{'start':'22:00','end':'23:00'}}[field]}
                storage.save_house_check({**self.c,'importance':'urgent' if field!='importance' else 'important'})
                before=storage.get_house_check('quill')
                r=self.call('POST','/checks/quill',body=body)
                self.assertEqual(r.status_code,200 if mode=='ask' and field=='importance' else 403,(body,r.text))
                if r.status_code==403: self.assertEqual(storage.get_house_check('quill'),before,(body,r.text))

    def place(self,pid,sources=(),proven=()):
        return dict(id=pid,name='Quill House' if pid=='house' else 'Garden',outdoor=False,by_person=False,sources=list(sources),signs=[],proven=list(proven))

    def test_4_blind_move(self):
        source=dict(entity_id='binary_sensor.quill',kind='motion')
        storage.save_house_place(self.place('house',[source],[source['entity_id']]))
        storage.save_house_place(self.place('garden'))
        storage.update_house_check('quill',{'conditions':self.c['conditions']+[dict(type='place_empty',place_id='house')],'importance':'urgent'})
        before=storage.get_house_places()
        with self.unproven():
            r=self.call('POST','/places/garden',body={'sources':[source]})
        self.assertEqual(r.status_code,403,r.text)
        self.assertEqual(storage.get_house_places(),before)
        with patch.object(finder,'retest'):
            r=self.call('POST','/places/garden',body={'sources':[source]})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['blind'],['Quill lamp'])
        self.assertIn('Argyle cannot tell whether Quill House is empty now',r.json()['message'])
        self.assertEqual(storage.get_house_place('garden')['proven'],[source['entity_id']])
        c=self.call('GET','').json()['checks'][0]
        self.assertFalse(c['speaks']); self.assertEqual(c['silent_reason'],'Argyle cannot tell yet whether Quill House is empty')

    def pool(self,**check):
        self.rows.extend(dict(entity_id=e,name='Quill '+d,domain=e.split('.')[0],state=s,_state={'attributes':{'device_class':d} if d!='radio' else {}})
                         for e,d,s in (('binary_sensor.quill','motion','off'),('binary_sensor.dead','occupancy','unavailable'),('binary_sensor.busy','occupancy','on'),('media_player.radio','radio','playing')))
        source=dict(entity_id='binary_sensor.quill',kind='motion')
        storage.save_house_place(self.place('house',[source],[source['entity_id']]))
        storage.save_house_place(self.place('garden'))
        storage.update_house_check('quill',{'conditions':self.c['conditions']+[dict(type='place_empty',place_id='house')],**check})
        return source

    def test_4_adding_evidence_to_an_alarms_place(self):
        source=self.pool(importance='urgent')
        p=storage.get_house_place('house'); storage.save_house_place({**p,'proven':[]})
        before=storage.get_house_places()
        bodies=[{'sources':[source,dict(entity_id=e,kind='presence')]} for e in ('binary_sensor.dead','binary_sensor.busy')]+[{'signs':['media_player.radio']}]
        for body in bodies:
            with self.unproven(): r=self.call('POST','/places/house',body=body)
            self.assertEqual((r.status_code,r.json().get('needs')),(403,'pin'),r.text)
            self.assertEqual(storage.get_house_places(),before)
        with self.unproven(): self.assertEqual(self.call('POST','/places/house',body={'name':'Quill Hall'}).status_code,200)
        with patch.object(finder,'retest'): self.assertEqual(self.call('POST','/places/house',body=bodies[0]).status_code,200)
        c=self.call('GET','').json()['checks'][0]
        self.assertFalse(c['speaks']); self.assertEqual(c['silent_reason'],'Argyle cannot tell yet whether Quill Hall is empty')

    def test_4_motion_that_holds_back_everyone_out(self):
        source=self.pool(importance='urgent')
        storage.update_house_check('quill',{'conditions':self.c['conditions']+[dict(type='nobody_home')]})
        busy=dict(entity_id='binary_sensor.busy',kind='presence')
        storage.save_house_place({**storage.get_house_place('garden'),'outdoor':True,'sources':[busy]})
        before=storage.get_house_places()
        for pid,body in (('house',{'sources':[source,busy]}),('garden',{'outdoor':False})):
            with self.unproven(): r=self.call('POST','/places/'+pid,body=body)
            self.assertEqual((r.status_code,r.json().get('needs')),(403,'pin'),r.text)
            self.assertEqual(storage.get_house_places(),before)
        with self.unproven(), patch.object(finder,'retest') as again:
            self.assertEqual(self.call('POST','/places/house',body={'name':'Quill Hall'}).status_code,200)
            again.assert_not_called()
            self.assertEqual(self.call('POST','/places/house',body={'sources':[]}).status_code,200)
        with patch.object(finder,'retest') as again:
            self.assertEqual(self.call('POST','/places/garden',body={'outdoor':False}).status_code,200)
            again.assert_called_once_with(['quill'])

    def test_4_another_kind_is_the_same_evidence(self):
        self.pool()
        p=storage.get_house_place('house'); storage.save_house_place({**p,'proven':[]})
        self.rows[1]['_state']['attributes']['device_class']='occupancy'
        before=storage.get_house_check('quill')
        r=self.call('POST','/places/garden',body={'name':'Back garden'})
        self.assertEqual(r.json()['blind'],[]); self.assertEqual(storage.get_house_check('quill'),before)

    def test_2_always_reads_the_friendly_name(self):
        eid='switch.relay_1'
        c={**self.c,'conditions':[dict(type='state',entity_id=eid,states=['on'])],'action':dict(entity_id=eid,service='switch.turn_off',data={})}
        storage.save_house_check(c)
        who=control_rules.Who('parent','parent',None,True)
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent'],text='Quill?'))
        with patch.object(watch.ha_api,'get_states',lambda **kw:[dict(entity_id=eid,state='on',attributes={'friendly_name':'Front gate'})]), patch.object(watch,'_permission',return_value=type('D',(),{'allowed':True})()), patch.object(watch,'reload'), patch.object(watch,'_submit') as submit:
            self.assertEqual(self.call('POST','/checks/quill',body={'mode':'always'}).status_code,403)
            for choice in ('do','always'): self.assertIn('error',watch.answer(aid,choice,who))
            submit.assert_not_called()
        self.assertEqual(storage.get_house_check('quill')['mode'],'ask')

    def test_4_only_what_this_edit_changed(self):
        storage.save_house_place(self.place('house')); storage.save_house_place(self.place('garden'))
        storage.update_house_check('quill',{'conditions':self.c['conditions']+[dict(type='place_empty',place_id='house')]})
        r=self.call('POST','/places/garden',body={'name':'Back garden'})
        self.assertEqual(r.json()['blind'],[]); self.assertEqual(r.json()['message'],'Place updated.')
        storage.update_house_check('quill',{'mode':'off'})
        self.assertEqual(self.call('GET','').json()['checks'][0]['silent_reason'],'This check is off')

    def test_5_impossible_and_case(self):
        base=self.c['conditions']
        for extra,minutes in [([dict(type='between',start='22:00',end='23:00')],60),
            ([dict(type='state',entity_id='light.quill',states=['off'])],0),
            ([dict(type='above',entity_id='light.quill',value=30),dict(type='below',entity_id='light.quill',value=20)],0),
            ([dict(type='between',start='22:00',end='23:00'),dict(type='between',start='12:00',end='13:00')],0)]:
            with self.assertRaises(ValueError): checks.validate({**self.c,'conditions':base+extra,'for_minutes':minutes},{'light.quill':{}})
        c={**self.c,'conditions':[dict(type='state',entity_id='cover.quill',states=['Open'])],'action':None}
        clean=checks.validate(c,{'cover.quill':{'device_class':'garage'}})
        self.assertEqual(clean['importance'],'urgent')
        self.assertTrue(checks.evaluate(c,checks.World(dt.datetime.now(),{'cover.quill':'OPEN'})))
        self.assertTrue(watch._wanted(dict(service='light.turn_off'),{'state':'OFF'}))

    def test_2_stored_relay_never_acts(self):
        from test_house_watch import Fake, NOW
        f=Fake()
        try:
            eid='switch.frontgate'
            f.state(eid,'on')
            c=f.check(conditions=[dict(type='state',entity_id=eid,states=['on'])],action=dict(entity_id=eid,service='switch.turn_off',data={}),mode='always',always_by='p1',for_minutes=0)
            aid=storage.save_house_ask(dict(check_id=c['id'],state='answered',answer='always',auto=True,device_name='Quill gate',opened_ts=NOW.timestamp()))
            watch._act(aid,f.who)
            self.assertEqual(f.calls,[])
        finally: f.close()

    def test_6_changed_detector(self):
        s=dict(entity_id='binary_sensor.quill',kind='motion')
        p=self.place('house',[s]); raw={k:v for k,v in p.items() if k!='proven'}
        rows=[dict(entity_id=s['entity_id'],name='Quill',domain='binary_sensor',_state={'attributes':{'device_class':'occupancy'}})]
        self.assertEqual(places.clean([raw],rows,[p])[0]['sources'][0]['kind'],'presence')

    def test_6_finder_keeps_a_changed_detector(self):
        s=dict(entity_id='binary_sensor.quill',kind='motion')
        rows=[dict(entity_id=e,name=e,domain='binary_sensor',area='',_state={'attributes':{'device_class':'occupancy'}}) for e in (s['entity_id'],'binary_sensor.new')]
        raw=dict(id='house',name='Quill House',outdoor=False,by_person=False,signs=[],sources=[s,dict(entity_id='binary_sensor.new',kind='presence')])
        rejected=[]
        got=finder._places_from_answers([{'places':[raw]}],[self.place('house',[s],[s['entity_id']])],rows,{},rejected.append)
        self.assertEqual(rejected,[])
        self.assertEqual([x['entity_id'] for x in got[0]['sources']],[s['entity_id'],'binary_sensor.new'])

    def test_7_8_real_replay(self):
        start=dt.datetime(2026,1,1); end=start+dt.timedelta(days=9,hours=21)
        s=dict(entity_id='binary_sensor.quill',kind='motion')
        p=self.place('house',[s],[s['entity_id']])
        c={**self.c,'conditions':self.c['conditions']+[dict(type='place_empty',place_id='house')]}
        history={'light.quill':[(start,'ON')],s['entity_id']:[(start,'off')]}
        result=replay.replay(c,history,{},[p],start,end)
        self.assertGreater(result['days'],9)
        storage.save_house_place(p); storage.update_house_check('quill',{'conditions':c['conditions'],'replay':result})
        data=self.call('GET','').json()
        self.assertEqual(data['checks'][0]['replay']['days'],10)
        self.assertEqual(data['history_days'],10)

    def test_9_always_new_owner(self):
        storage.update_house_check('quill',{'mode':'always','always_by':'old'})
        with patch.object(watch,'reload'), patch.object(watch,'_permission',return_value=type('D',(),{'allowed':True})()) as permission:
            watch.set_mode('quill','always',control_rules.Who('parent','parent',None,True))
        self.assertTrue(permission.called)
        self.assertEqual(storage.get_house_check('quill')['always_by'],'parent')

    def test_10_shutdown(self):
        watch.stop(closing=True)
        try:
            with patch.object(watch,'_recover_unfinished') as recover:
                watch.reload(); watch.start()
                self.assertFalse(recover.called)
                with patch.object(watch,'_settings',return_value={'enabled':False}): watch.start(app_start=True)
                self.assertTrue(recover.called)
        finally: watch._closing=False

    def test_10_shutdown_during_start(self):
        with patch.object(watch,'_settings',return_value={**watch._settings(),'enabled':True,'started':True}), patch.object(watch,'_recover_unfinished'), patch.object(watch,'_restart_notices'), patch.object(watch.ha_events,'subscribe') as subscribe, patch.object(watch,'_reindex',side_effect=watch.begin_shutdown):
            try:
                watch.start(app_start=True)
                subscribe.assert_not_called(); self.assertTrue(watch._halt.is_set())
            finally: watch._closing=False

    def test_11_voice_record_once(self):
        from services import agent_router, agent_tools_v2, voice_tools, voice_identity
        ctx=voice_identity.VoiceContext('quill','satellite.quill','request','generation',level='named',member_id='parent',recognized_this_turn=True)
        def model(prompt,tools,system_prompt):
            return {'message':'Reply.', 'tool_calls':[] if 'Tool Result' in prompt else [{'name':'house_watch','arguments':{'action':'set_mode','check':'quill','mode':'off'}}]}
        for result,count in [({'status':'ok','message':'Done.'},1),({'status':'refused'},0),({'status':'ok','matches':[{'id':'quill'}]},0)]:
            with patch.object(voice_identity.VoiceContext,'actor',return_value=self.members[0]), patch.object(voice_identity.VoiceContext,'member',return_value=self.members[0]), patch.object(voice_identity.VoiceContext,'provenance',return_value={}), patch.object(agent_router,'call_gemma_with_fallback',side_effect=model), patch.object(agent_tools_v2,'house_watch',return_value=result), patch.object(voice_tools,'record_action') as record:
                agent_router.process_agent_request('Turn off Quill check',source='voice',voice_context=ctx)
            self.assertEqual(record.call_count,count)

    def test_12_possessive(self):
        with patch.object(watch,'reload'):
            learned.tool(control_rules.Who('parent','parent',None,True),dict(action='set_mode',check="Quill's lamp",mode='off'))
        self.assertEqual(storage.get_house_check('quill')['mode'],'off')

    def test_13_evidence_clock(self):
        with patch.object(finder,'retest'):
            self.call('POST','/checks/quill',body={'for_minutes':10})
        c=storage.get_house_check('quill'); self.assertGreater(c['evidence_changed_ts'],0)
        with patch.object(watch,'reload'): self.call('POST','/checks/quill',body={'mode':'off'})
        self.assertEqual(storage.get_house_check('quill')['evidence_changed_ts'],c['evidence_changed_ts'])

    def test_13_live_days_after_edit(self):
        import test_house_finder as fixture
        with fixture.Fake() as f:
            f.hist['cover.garage']=[]
            finder._run(fixture.NOW,background=False)
            c=storage.get_house_checks()[0]
            storage.update_house_check(c['id'],dict(created_ts=(fixture.NOW-dt.timedelta(days=8)).timestamp(),evidence_changed_ts=fixture.NOW.timestamp()))
            storage.set_app_state('house.watch.days',{(fixture.NOW-dt.timedelta(days=i)).date().isoformat():{'checks':{c['id']:86400}} for i in range(1,8)})
            finder._run(fixture.NOW,background=False)
            self.assertEqual(storage.get_house_check(c['id'])['replay']['status'],'untested')

    def test_15_hazard_proposals(self):
        row=dict(entity_id='binary_sensor.quill',name='Quill leak',domain='binary_sensor')
        catalogue={row['entity_id']:{'device_class':'moisture'}}
        person=checks.validate({**self.c,'action':None,'conditions':[dict(type='state',entity_id=row['entity_id'],states=['off'])]},catalogue)
        person.update(id='person',source='person',retired=True)
        rejected=[]
        proposals,_=finder._proposals(dt.datetime.now(),None,None,[row],catalogue,[person],[],[],{},[],rejected.append)
        self.assertEqual(len(proposals),1)
        alarm=proposals[0][1]; alarm['identity']=checks.identity({**alarm,'source':'person'})
        self.assertNotEqual(alarm['id'],person['identity'])
        proposals,_=finder._proposals(dt.datetime.now(),None,None,[row],catalogue,[person,alarm],[],[],{},[],rejected.append)
        self.assertEqual(proposals,[])

    def test_15_model_never_doubles_an_alarm(self):
        row=dict(entity_id='binary_sensor.quill',name='Quill leak',domain='binary_sensor')
        catalogue={row['entity_id']:{'device_class':'moisture'}}
        raw=dict(title='Quill leak',question='The sensor is wet.',why='Water.',for_minutes=5,action=None,importance='urgent',
                 conditions=[dict(type='state',entity_id=row['entity_id'],states=['on'])])
        rejected=[]
        def propose(existing):
            return finder._proposals(dt.datetime.now(),None,None,[row],catalogue,existing,[],[],{},[{'checks':[raw],'narrow':[]}],rejected.append)[0]
        first=propose([])
        alarm=first[0][1]
        # A parent retired the alarm: the model may not bring it back in its own name.
        self.assertEqual(propose([{**alarm,'retired':True}]),[])
        self.assertEqual(rejected.count('retired identity'),2)
        # Hours do not make a second alarm; a person who asks gets the old one back.
        for hours in (dict(type='between',start='22:00',end='06:00'),dict(type='dark')):
            at_night={**raw,'conditions':raw['conditions']+[hours]}
            got=finder._proposals(dt.datetime.now(),None,None,[row],catalogue,[alarm],[],[],{},[{'checks':[at_night],'narrow':[]}],rejected.append)[0]
            self.assertEqual(got,[])
        who=control_rules.Who('parent','parent',None,True)
        back,c=finder._proposals(dt.datetime.now(),'leak',who,[row],catalogue,[{**alarm,'retired':True}],[],[],{},[{'checks':[raw],'narrow':[]}],rejected.append)
        self.assertEqual((c['id'],c['source'],c['retired'],c['switched_on']),(alarm['id'],'hazard',False,True))
        rejected.clear()
        self.assertEqual([p['source'] for _,p in first],['hazard'])
        self.assertEqual(propose([first[0][1]]),[])
        self.assertEqual(rejected.count('existing identity'),2)

    def test_5_finder_validation(self):
        raw={**self.c,'conditions':self.c['conditions']+[dict(type='between',start='22:00',end='23:00')],'for_minutes':90}
        rejected=[]
        proposals,_=finder._proposals(dt.datetime.now(),None,None,[],{'light.quill':{}},[],[],[],{},[{'checks':[raw],'narrow':[]}],rejected.append)
        self.assertEqual(proposals,[]); self.assertIn('invalid check',rejected)

    def test_mutations_1_to_8(self):
        rows=[
            (1,learned,'edit_check','not finder._narrower(new,old)','finder._narrower(old,new)','test_1_alarm_edits'),
            (2,checks,'action_allowed',"('switch.turn_on', 'switch.turn_off')","('switch.turn_on',)",'test_2_relays'),
            (3,learned,'edit_check',"if mode in ('off','always'): _proof(alarm,who)","if False: _proof(alarm,who)",'test_3_atomic_refusal'),
            (4,learned,'edit_place','if uses & lost or more_motion','if more_motion','test_4_blind_move'),
            (4,learned,'edit_place','more_motion=bool(indoor(places)-indoor(previous))','more_motion=False','test_4_motion_that_holds_back_everyone_out'),
            (5,checks,'validate','_possible(conditions, minutes)','pass','test_5_impossible_and_case'),
            (6,places,'clean',"{allowed.get(eid), stored_sources.get(eid)}","{allowed.get(eid)}",'test_6_changed_detector'),
            (7,checks,'display_days','max(1, int(float(days) + .5))','float(days)','test_7_8_real_replay'),
            (8,replay,'replay',"{eid for p in used_places.values() for eid in p.get('proven', [])}",'set()','test_7_8_real_replay')]
        for number,module,name,old,new,method in rows:
            source=inspect.getsource(getattr(module,name)); self.assertIn(old,source)
            namespace=dict(vars(module)); exec(compile(source.replace(old,new,1),'<deliberate fix2 break>','exec'),namespace)
            result=unittest.TestResult()
            with patch.object(module,name,namespace[name]): Fix2(method).run(result)
            self.assertTrue(result.failures or result.errors,(number,result.errors))
            print('CAUGHT fix2 item',number)

    def test_14_block_before_answer(self):
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent'],text='Quill lamp?'))
        with patch.object(watch,'_blocked',return_value=True) as blocked, patch.object(watch,'answer',side_effect=lambda *a: (self.assertTrue(blocked.called) or {})):
            learned.answer(control_rules.Who('parent','parent',None,True),aid,'always')

    def test_15_hazard_identity(self):
        c={**self.c,'action':None,'conditions':[dict(type='state',entity_id='binary_sensor.quill',states=['on'])]}
        self.assertNotEqual(checks.identity(c),checks.identity({**c,'source':'hazard'}))

    def test_16_ascii_time(self):
        for module in (checks,learned):
            pattern=module._CLOCK if hasattr(module,'_CLOCK') else None
            if pattern: self.assertIsNone(pattern.fullmatch('1\u0663:00'))
        r=self.call('POST','/checks/quill',body={'between':{'start':'1\u0663:00','end':'22:00'}})
        self.assertEqual(r.status_code,422)


if __name__=='__main__': unittest.main()
