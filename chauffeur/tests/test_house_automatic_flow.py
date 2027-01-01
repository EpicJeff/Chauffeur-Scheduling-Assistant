"""Automatic-light finder, service, route and conversation paths, all offline."""
from harness import check
import datetime as dt
import json
import unittest
from unittest.mock import patch
from test_house_finder import Fake, NOW, proposed
from test_house_watch_endpoints import Endpoints
from services import house_finder as finder, house_learned as learned, house_watch as watch, storage, control_rules


def proposal():
    return proposed('light.pool', title='Pool light left on', question='Turn it off?',
        conditions=[dict(type='state',entity_id='light.pool',states=['on']),dict(type='nobody_home')],
        action=dict(entity_id='light.pool',service='light.turn_off',data={}))


def camera(f):
    row=next(r for r in f.rows if r['entity_id']=='light.pool')
    row.update(_device_id='cam',state='off')
    row['_state'].update(state='off',last_changed=NOW.isoformat())
    f.add('camera.spotlight','idle','Driveway camera',device='cam')
    f.hist['light.pool']=[]
    f.answer=dict(places=[],checks=[proposal()],narrow=[])


class Flow(unittest.TestCase):
    def test_reject_and_cleanup_without_model(self):
        with Fake() as f:
            f.answer=dict(places=[],checks=[proposal()],narrow=[])
            finder._run(NOW,background=False)
            original=storage.get_house_checks()[0]
            aid=storage.save_house_ask(dict(check_id=original['id'],state='open',opened_ts=NOW.timestamp(),recipients=['p1']))
            camera(f); f.key=False
            finder._run(NOW,background=False)
            self.assertIsNone(storage.get_house_check(original['id']))
            self.assertEqual(storage.get_house_ask(aid)['state'],'ended')
            f.key=True
            finder._run(NOW,background=False)
            self.assertFalse(storage.get_house_checks())
            self.assertEqual(finder.status()['rejected'].get('comes on by itself'),1)
            payload=json.loads(f.prompts[-1][1])
            self.assertTrue(next(d for d in payload['devices'] if d['name']=='Pool lights')['comes_on_by_itself'])

    def test_kept_checks_and_concurrent_edit(self):
        for fields,answer in [({'source':'person'},False),({'source':'habit'},False),({'importance':'urgent'},False),({},True),({'edited_by_person':True},False)]:
            with self.subTest(fields=fields,answer=answer), Fake() as f:
                f.answer=dict(places=[],checks=[proposal()],narrow=[])
                finder._run(NOW,background=False)
                c=storage.get_house_checks()[0]
                storage.update_house_check(c['id'],fields)
                if answer: storage.save_house_ask(dict(check_id=c['id'],state='answered',answer='not_now',opened_ts=NOW.timestamp()))
                camera(f); f.key=False
                before=storage.get_house_check(c['id'])
                finder._run(NOW,background=False)
                self.assertEqual(storage.get_house_check(c['id']),before)
        with Fake() as f:
            f.answer=dict(places=[],checks=[proposal()],narrow=[]); finder._run(NOW,background=False)
            c=storage.get_house_checks()[0]; camera(f)
            def model(*args,**kwargs):
                storage.update_house_check(c['id'],{'edited_by_person':True,'for_minutes':45})
                return f.model(*args,**kwargs)
            with patch.object(finder,'_model',model): finder._run(NOW,background=False)
            self.assertEqual(storage.get_house_check(c['id'])['for_minutes'],45)

    def test_corrections_and_explicit_request(self):
        with Fake() as f, patch.object(learned,'background'), patch.object(storage,'get_member',lambda mid: next((m for m in f.members if m['id']==mid),None)):
            camera(f)
            who=control_rules.Who('parent','p1',None,True)
            learned.set_automatic(who,'light.pool',False)
            finder._run(NOW,background=False)
            c=storage.get_house_checks()[0]
            finder._run(NOW,background=False)
            self.assertEqual(storage.get_app_state('house.automatic.by_person',{})['light.pool'],'regular')
            learned.set_automatic(who,'light.pool',True)
            self.assertIsNone(storage.get_house_check(c['id']))
            result=finder.watch_for('watch for the driveway spotlight left on',f.who)
            self.assertEqual(result['check']['source'],'person')
            finder._run(NOW,background=False)
            self.assertIsNotNone(storage.get_house_check(result['check']['id']))
            data=learned.overview(who)
            self.assertEqual(data['checks'][0]['light'],'light.pool')
            self.assertEqual(data['automatic'][0]['why'],'You said it comes on by itself.')
            learned.set_automatic(who,'light.pool',True,result['check']['id'])
            self.assertFalse(storage.get_house_checks())

    def test_insufficient_away_history_keeps_prior_yes(self):
        with Fake() as f:
            storage.set_app_state('house.finder.automatic',{'light.pool':dict(reason='away',times=14,usual_minutes=3,ts=NOW.timestamp()-86400),'light.gone':dict(reason='away')})
            f.key=False; finder._run(NOW,background=False)
            evidence=storage.get_app_state('house.finder.automatic',{})
            self.assertIn('light.pool',evidence); self.assertNotIn('light.gone',evidence)

    def test_sufficient_history_clears_yes_and_unread_keeps_it(self):
        with Fake() as f:
            f.key=False
            prior=dict(reason='away',times=14,usual_minutes=3,ts=NOW.timestamp()-86400)
            storage.set_app_state('house.finder.automatic',{'light.pool':prior})
            f.hist['light.pool']=None
            finder._run(NOW,background=False)
            self.assertEqual(storage.get_app_state('house.finder.automatic',{})['light.pool'],prior)
            start=NOW-dt.timedelta(days=10)
            # Three starts well inside empty time, with unobserved finishes: evidence against.
            f.hist['light.pool']=[(start,'off')]+[(start+dt.timedelta(minutes=60+i),s) for i,s in enumerate(['on','unavailable','off']*3,1)]
            finder._run(NOW,background=False)
            self.assertNotIn('light.pool',storage.get_app_state('house.finder.automatic',{}))

    def test_person_correction_during_cleanup_and_save(self):
        with Fake() as f:
            f.answer=dict(places=[],checks=[proposal()],narrow=[]); finder._run(NOW,background=False)
            c=storage.get_house_checks()[0]; camera(f)
            original=finder.remove_automatic
            def corrected(existing,entities):
                storage.set_app_state('house.automatic.by_person',{'light.pool':'regular'})
                return original(existing,entities)
            with patch.object(finder,'remove_automatic',corrected): finder._run(NOW,background=False)
            self.assertIsNotNone(storage.get_house_check(c['id']))
        with Fake() as f:
            f.answer=dict(places=[],checks=[proposal()],narrow=[])
            original=finder._test_proposals
            def corrected(*args,**kwargs):
                result=original(*args,**kwargs)
                storage.set_app_state('house.automatic.by_person',{'light.pool':'automatic'})
                return result
            with patch.object(finder,'_test_proposals',corrected): finder._run(NOW,background=False)
            self.assertFalse(storage.get_house_checks())

    def test_snapshot_and_answer_races_preserve_checks(self):
        with Fake() as f:
            f.answer=dict(places=[],checks=[proposal()],narrow=[]); finder._run(NOW,background=False)
            old=storage.get_house_checks()[0]
            # The watcher helper is the last seam before deletion. Re-read after it.
            end=watch._end_asks
            def edited(cid):
                end(cid)
                storage.update_house_check(cid,{'for_minutes':7,'edited_by_person':True})
            with patch.object(watch,'_end_asks',edited):
                self.assertFalse(finder.remove_automatic([old],{'light.pool'}))
            self.assertEqual(storage.get_house_check(old['id'])['for_minutes'],7)

    def test_failed_model_cleans_up_and_long_device_is_rejudged(self):
        with Fake() as f:
            f.answer=dict(places=[],checks=[proposal()],narrow=[]); finder._run(NOW,background=False)
            camera(f)
            with patch.object(finder,'_model',side_effect=RuntimeError('offline')): finder._run(NOW,background=False)
            self.assertFalse(storage.get_house_checks())
            light=next(r for r in f.rows if r['entity_id']=='light.pool')
            light.update(state='on'); light['_state'].update(state='on',last_changed=(NOW-dt.timedelta(hours=1)).isoformat())
            f.hist['light.pool']=None; f.key=False
            finder._run(NOW,background=False)
            self.assertNotIn('light.pool',storage.get_app_state('house.finder.automatic',{}))

    def test_case_insensitive_about_and_urgent_exemption(self):
        c=dict(conditions=[dict(type='state',entity_id='light.pool',states=['ON'])],importance='important')
        self.assertEqual(finder.about_lights(c,{'light.pool'}),['light.pool'])
        self.assertEqual(finder.about_lights({**c,'importance':'urgent'},{'light.pool'}),[])

    def test_two_forgotten_lamp_runs_keep_the_check(self):
        with Fake() as f:
            row=next(r for r in f.rows if r['entity_id']=='light.pool'); row['name']='Hall lamp'
            start=NOW-dt.timedelta(days=10)
            f.hist['light.pool']=[(start,'off')]
            f.hist['person.secret']=[(start,'home')]
            for day in (1,3):
                at=start+dt.timedelta(days=day)
                f.hist['light.pool'].extend([(at+dt.timedelta(hours=8),'on'),(at+dt.timedelta(hours=19),'off')])
                f.hist['person.secret'].extend([(at+dt.timedelta(hours=9),'away'),(at+dt.timedelta(hours=18),'home')])
            f.answer=dict(places=[],checks=[proposal()],narrow=[])
            finder._run(NOW,background=False)
            check_id=storage.get_house_checks()[0]['id']
            finder._run(NOW,background=False)
            self.assertIsNotNone(storage.get_house_check(check_id))
            self.assertNotIn('light.pool',finder.automatic_set(f.rows))


class Routes(Endpoints):
    # Only the new tests run here; the endpoint fixture itself stays shared.
    def setUp(self):
        super().setUp()
        storage.app_state_table.truncate()

    def test_automatic_route(self):
        from services import auth
        self.assertEqual(auth.resolve('PUT','/api/house-watch/automatic'),auth.SIGNED_IN)
        body=dict(entity_id='light.quill',automatic=True,check_id='quill')
        for role in ('adult','child'):
            self.assertEqual(self.call('PUT','/automatic',role,body).status_code,403)
        for value in ('yes',1,None):
            self.assertEqual(self.call('PUT','/automatic',body={**body,'automatic':value}).status_code,422)
        self.assertEqual(self.call('PUT','/automatic',body={**body,'entity_id':'light.missing'}).status_code,422)
        self.rows.append(dict(entity_id='camera.driveway',domain='camera',name='Driveway camera',state='idle'))
        self.assertEqual(self.call('PUT','/automatic',body={**body,'entity_id':'camera.driveway'}).status_code,422)
        self.assertEqual(self.call('PUT','/automatic',body=body).status_code,200)
        self.assertIsNone(storage.get_house_check('quill'))

    def test_tool_and_named_check_proof(self):
        who=control_rules.Who('parent','parent',None,True)
        self.assertEqual(learned.tool(who,dict(action='comes_on_by_itself',device='quill'))['message'],'I will not suggest this again. Still on your list: Quill lamp.')
        self.assertEqual(learned.tool(who,dict(action='list'))['automatic'][0]['automatic'],True)
        storage.update_house_check('quill',{'importance':'urgent','source':'hazard','retired':True})
        with self.assertRaises(learned.Refusal): learned.set_automatic(control_rules.Who('parent','parent',None,False),'light.quill',True,'quill')
        learned.set_automatic(who,'light.quill',True,'quill')
        self.assertIsNone(storage.get_house_check('quill'))
        self.rows.append({**self.rows[0],'entity_id':'light.second'})
        self.assertEqual(len(learned.tool(who,dict(action='comes_on_by_itself',device='quill'))['matches']),2)
        self.assertNotIn('light.second',storage.get_app_state('house.automatic.by_person',{}))

    def test_overview_reasons_and_sorting(self):
        who=control_rules.Who('parent','parent',None,True)
        self.rows.extend([dict(entity_id='light.driveway',domain='light',name='Driveway camera spotlight',state='off',_state={}),
                          dict(entity_id='switch.zeta',domain='switch',name='Zeta motion light',state='off',_state={})])
        storage.set_app_state('house.finder.automatic',{'light.driveway':dict(reason='away',times=14),
            'switch.zeta':dict(reason='device',times=3),'light.missing':dict(reason='device')})
        data=learned.overview(who)
        self.assertEqual([r['name'] for r in data['automatic']],['Driveway camera spotlight','Zeta motion light'])
        self.assertEqual([r['why'] for r in data['automatic']],['Came on and went off 14 times while every phone I can see was out.',
            'Built into a camera and goes off by itself.'])
        learned.set_automatic(who,'light.driveway',False)
        row=learned.overview(who)['automatic'][0]
        self.assertFalse(row['automatic']); self.assertTrue(row['by_person'])
        self.assertEqual(row['why'],'You said to ask about this one.')


if __name__ == '__main__':
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Flow),unittest.TestSuite(Routes(n) for n in ('test_automatic_route','test_tool_and_named_check_proof','test_overview_reasons_and_sorting'))])
    result=unittest.TextTestRunner().run(suite)
    raise SystemExit(not result.wasSuccessful())
