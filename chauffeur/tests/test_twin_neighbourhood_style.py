"""Offline style schema, metering, persistence and HTTP entry points."""
import base64
import copy
from contextlib import ExitStack
import io
import json
import os
import random
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='neighbour_style_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image
from fastapi.testclient import TestClient
from services import auth, storage, twin_store, twin_neighbourhood as tn, twin_neighbourhood_style as style
import main

PLAN = {'materials': {'siding': {'id':'own-wall','color':'#abcdef'},
                     'roof': {'id':'own-roof','color':'#123456'}},
        'buildings':[{'kind':'main_house','levels':[
            {'id':'L1','elevation':0,'ceiling':10,'outline':[[0,0],[40,0],[40,30],[0,30]]},
            {'id':'L2','elevation':11,'ceiling':9}],
            'roof':{'sections':[{'pitch':8,'overhang':2}]},
            'openings':[{'kind':'window','width':5,'sill':2,'head':8}, {'kind':'garage_door'}]}]}
CHOICES = [{'id':'wall','name':'Wall','color':'#dddddd','roles':['siding']},
           {'id':'roof','name':'Roof','color':'#222222','roles':['roof']},
           {'id':'floor','name':'Floor','color':'#aaaaaa','roles':['floor']}]


class StyleTests(unittest.TestCase):
    def test_woods_mix_http_validation_storage_and_permission(self):
        storage.add_member({'id':'woods-parent','name':'Parent','role':'parent'})
        headers={'X-Member-Token':storage.create_member_token('woods-parent',proof='password')}
        client=TestClient(main.app); url='/api/house/twin/neighbourhood/woods'
        self.assertEqual(auth.resolve('PUT',url),auth.PARENTS)
        with patch.object(auth,'enforcing',return_value=True):
            self.assertIn(client.put(url,json={'mix':None}).status_code,(401,403))
        mix=dict(oak=100,ash=20,aspen=0,pine=0,brush=0)
        for body in (None,{},[],{'mix':{}},{'mix':dict(mix,oak=True)}, {'mix':dict(mix,other=1)},
                     {'mix':dict(mix,oak=101)}, {'mix':dict(mix,oak=1.5)},
                     {'mix':dict.fromkeys(mix,0)}, {'mix':None,'other':1}):
            response=client.put(url,headers=headers,json=body)
            self.assertEqual(response.status_code,422,body)
            self.assertIsInstance(response.json()['detail'],str)
        with patch.object(twin_store,'notify_change') as notify:
            response=client.put(url,headers=headers,json={'mix':mix})
            self.assertEqual(response.status_code,200);notify.assert_called_once()
        self.assertEqual(response.json()['woods_mix'],mix)
        tn._write(tn._path('style'),style.plan_profile(PLAN))
        self.assertEqual(style.woods_mix(),mix)
        self.assertEqual(tn.read()['woods_mix'],mix)
        with patch.object(main,'_house_twin_check_preview') as preview:
            self.assertEqual(client.put(url+'?draft=true',headers=headers,json={'mix':None}).status_code,200)
            self.assertTrue(preview.call_args.args[1])
        self.assertIsNone(style.woods_mix())

    def test_mix_rounding_preserves_every_chosen_kit(self):
        ids=[r['id'] for r in style.kit_catalogue()][:8]
        rng=random.Random(15414)
        vectors=[[100]*7+[1],[88,96,78,86,45,24,83,1],[1000,.01]]
        vectors.extend([rng.randint(1,100) for _ in range(rng.randint(1,8))] for _ in range(5000))
        for weights in vectors:
            with self.subTest(weights=weights):
                mix=style.validate_mix([{'kit':k,'weight':w} for k,w in zip(ids,weights)],8)
                self.assertEqual([r['kit'] for r in mix],ids[:len(weights)])
                self.assertLessEqual(abs(sum(r['weight'] for r in mix)-1),1e-9)
                self.assertTrue(all(r['weight']>=.001 and r['weight']==round(r['weight'],3) for r in mix))

    def test_failed_mix_write_does_not_change_cached_profile(self):
        saved=style.plan_profile(PLAN)
        tn._write(tn._path('style'),saved)
        before=style.read()
        with patch.object(tn,'_write',side_effect=OSError('write failed')):
            with self.assertRaises(OSError): style.save_mix({'mix':[{'kit':'ranch','weight':1}]})
        self.assertEqual(style.read(),before)
        self.assertNotIn('hand_mix',tn._load(tn._path('style')))

    def test_overflow_mix_weight_dropped_at_http_and_vision_entry_points(self):
        storage.add_member({'id':'overflow-parent','name':'Parent','role':'parent'})
        headers={'X-Member-Token':storage.create_member_token('overflow-parent',proof='password')}
        response=TestClient(main.app).put('/api/house/twin/neighbourhood/style/mix',headers=headers,
            json={'mix':[{'kit':'ranch','weight':10**400}]})
        self.assertEqual(response.status_code,422)
        self.answer['mix']=[{'kit':'ranch','weight':10**400},{'kit':'colonial','weight':2},{'kit':'bungalow','weight':1}]
        p=style.read_style('overflow',[self.png],['front'])
        self.assertEqual(p['source'],'vision'); self.assertEqual(p['style'],'Craftsman')
        self.assertEqual(p['mix'],[{'kit':'colonial','weight':.667},{'kit':'bungalow','weight':.333}])

    def test_read_uses_one_catalogue_and_validated_mix_source(self):
        for saved in ({},dict(style.plan_profile(PLAN),source='vision',mix=[{'kit':'ranch','weight':1}])):
            tn._write(tn._path('style'),saved)
            with patch.object(style,'kit_catalogue',return_value=[{'id':'colonial'}]) as catalogue:
                data=style.read()
                catalogue.assert_called_once()
            self.assertEqual(data['mix_source'],'plan')
            self.assertEqual(data['mix'],[{'kit':'colonial','weight':1}])

    def test_plan_mix_uses_lowest_nonnegative_non_ghost_level(self):
        small=[[0,0],[20,0],[20,20],[0,20]]
        large=[[0,0],[40,0],[40,40],[0,40]]
        for elevations in ((-8,3),(12,3),(-3,-8)):
            plan={'buildings':[{'kind':'main_house','levels':[
                {'elevation':elevations[0],'half':True,'outline':small},
                {'elevation':elevations[1],'half':True,'outline':large},
                {'elevation':0,'state':'ghost','outline':small}]}]}
            expected='minimal_traditional' if max(elevations)<0 else 'ranch'
            self.assertEqual(style.plan_mix(plan)[0]['kit'],expected)

    def test_kit_catalogue_and_prompt(self):
        rows=style.kit_catalogue()
        self.assertEqual(len(rows),24)
        self.assertEqual([r['id'] for r in rows],json.loads((Path(style.__file__).parents[1]/'static/twin/neighbourhood/kits/index.json').read_text())['kits'])
        self.assertTrue(all(set(r)=={'id','name','era','notes'} for r in rows))
        style.read_style('catalogue',[self.png],['front'])
        self.assertIn('Allowed kits: '+json.dumps(rows),self.call.call_args.args[3])
        self.assertIn('"mix"',style.PROMPT)

    def test_catalogue_cache_skips_bad_files_and_invalidates_by_mtime(self):
        with tempfile.TemporaryDirectory(prefix='kit_catalogue_') as directory:
            root=Path(directory)
            (root/'index.json').write_text(json.dumps({'version':1,'kits':['ranch','missing','broken','wrong']}))
            kit={'id':'ranch','name':'Ranch','version':1,'source':{'era':'1950-1980','notes':'Invented'}}
            (root/'ranch.json').write_text(json.dumps(kit)); (root/'broken.json').write_text('{')
            (root/'wrong.json').write_text(json.dumps(kit))
            with patch.object(style,'_KIT_DIR',root),patch.object(style,'_catalogue_cache',None),patch.object(style,'_kit_warnings',set()),patch.object(style.logger,'warning') as warning:
                self.assertEqual([r['id'] for r in style.kit_catalogue()],['ranch'])
                self.assertEqual(warning.call_count,3)
                with patch.object(Path,'read_text',side_effect=AssertionError('cache reread')):
                    original_stat=Path.stat
                    with patch.object(Path,'stat',autospec=True,side_effect=original_stat) as stat:
                        self.assertEqual(style.kit_catalogue()[0]['name'],'Ranch')
                    self.assertEqual(stat.call_count,5,'one stat per index/kit file')
                kit['name']='Updated ranch';(root/'ranch.json').write_text(json.dumps(kit))
                self.assertEqual(style.kit_catalogue()[0]['name'],'Updated ranch')
                self.assertEqual(warning.call_count,3)
                (root/'index.json').write_text(json.dumps({'version':1,'kits':[]}))
                self.assertEqual(style.kit_catalogue(),[])

    def test_catalogue_accepts_kit_v2_and_rejects_unknown_versions(self):
        with patch.object(style,'_catalogue_cache',None):
            self.assertEqual(len(style.kit_catalogue()),24,'shipped v2 library is listed')
        with tempfile.TemporaryDirectory(prefix='kit_versions_') as directory:
            root=Path(directory)
            (root/'index.json').write_text(json.dumps({'version':1,'kits':['a','b','c']}))
            for identity,version in (('a',1),('b',2),('c',3)):
                (root/(identity+'.json')).write_text(json.dumps({'id':identity,'name':identity,'version':version,
                    'source':{'era':'1950','notes':'Invented'}}))
            with patch.object(style,'_KIT_DIR',root),patch.object(style,'_catalogue_cache',None),patch.object(style,'_kit_warnings',set()),patch.object(style.logger,'warning'):
                self.assertEqual([r['id'] for r in style.kit_catalogue()],['a','b'])

    def test_mix_validation_and_fallback_keeps_profile(self):
        ids=[r['id'] for r in style.kit_catalogue()]
        self.assertEqual(style.validate_mix([{'kit':ids[0],'weight':True}]),[])
        self.answer['mix']=[{'kit':'unknown','weight':1},{'kit':ids[0],'weight':float('nan')},
            {'kit':ids[0],'weight':0},{'kit':ids[0],'weight':-1}]+[{'kit':k,'weight':3} for k in ids[:7]]
        self.answer['mix'].insert(6,{'kit':ids[0],'weight':100})
        p=style.profile_schema(self.answer,PLAN)
        self.assertEqual(p['mix'],[{'kit':k,'weight':.2} for k in ids[:5]])
        self.answer['mix']=[{'kit':ids[0],'weight':1},{'kit':ids[1],'weight':2},{'kit':ids[2],'weight':4}]
        self.assertAlmostEqual(sum(r['weight'] for r in style.profile_schema(self.answer,PLAN)['mix']),1,places=9)
        self.answer['mix']=[{'kit':k,'weight':w} for k,w in zip(ids,[.3336,.3336,.3327,.0001])]
        mix=style.profile_schema(self.answer,PLAN)['mix']
        self.assertAlmostEqual(sum(r['weight'] for r in mix),1,places=9); self.assertTrue(all(r['weight']>=0 for r in mix))
        self.answer['mix']=[{'kit':'unknown','weight':1}]
        p=style.profile_schema(self.answer,PLAN)
        self.assertEqual(p['mix'],style.plan_mix(PLAN)); self.assertEqual(p['style'],'Craftsman')

    def test_plan_mix_table_and_garage(self):
        cases=[(1,'hip',1200,['ranch','minimal_traditional','mid_century'],[.5,.25,.25]),
            (1,'gable',1200,['minimal_traditional','bungalow','ranch'],[.4,.3,.3]),
            (1,'cross',1400,['ranch','contemporary_farmhouse','raised_ranch'],[.5,.25,.25]),
            (1.5,'gable',1200,['cape_cod','bungalow','craftsman'],[.4,.3,.3]),
            (2,'hip',1200,['foursquare','prairie','colonial'],[.4,.3,.3]),
            (2,'gable',1200,['colonial','neo_traditional','farmhouse'],[.4,.3,.3])]
        for storeys,roof,area,ids,weights in cases:
            plan={'buildings':[{'kind':'main_house','levels':[{'elevation':0,'outline':[[0,0],[40,0],[40,area/40],[0,area/40]]}]+([{'half':storeys==1.5}] if storeys>1 else []),
                'roof':{'sections':[{'kind':'hip' if roof=='hip' else 'gable'}]*(2 if roof=='cross' else 1)}}]}
            with self.subTest(storeys=storeys,roof=roof,area=area):
                self.assertEqual(style.plan_mix(plan),[{'kit':k,'weight':w} for k,w in zip(ids,weights)])
                plan['buildings'][0]['openings']=[{'kind':'garage_door'}]
                mix=style.plan_mix(plan)
                self.assertIn('suburban_garage' if storeys==1 else 'suburban_1990s',[r['kit'] for r in mix])
                self.assertAlmostEqual(sum(r['weight'] for r in mix),1,places=9)
        with patch.object(style,'kit_catalogue',return_value=[{'id':'pueblo'},{'id':'modern_box'}]):
            self.assertEqual(style.plan_mix(PLAN),[{'kit':'pueblo','weight':.5},{'kit':'modern_box','weight':.5}])

    def test_hand_mix_http_clear_reread_and_compile_key(self):
        storage.add_member({'id':'mix-parent','name':'Parent','role':'parent'})
        headers={'X-Member-Token':storage.create_member_token('mix-parent',proof='password')}
        client=TestClient(main.app); url='/api/house/twin/neighbourhood/style/mix'
        self.assertEqual(auth.resolve('PUT',url),auth.PARENTS)
        with patch.object(auth,'enforcing',return_value=True):
            self.assertIn(client.put(url,json={'mix':None}).status_code,(401,403))
        old=style.plan_profile(PLAN); old.pop('mix'); old['source']='vision'
        tn._write(tn._path('style'),old)
        data=style.read()
        self.assertTrue(data['kept']); self.assertEqual(data['mix_source'],'plan')
        self.assertEqual(data['mix'],style.plan_mix(PLAN)); self.assertEqual(data['read_mix'],data['mix'])
        key=tn._compile_key({'stamp':'raw'},PLAN,180,'map',[0,0])
        with patch.object(twin_store,'notify_change') as notify:
            response=client.put(url,headers=headers,json={'mix':[{'kit':'ranch','weight':60},{'kit':'colonial','weight':40}]})
            self.assertEqual(response.status_code,200); notify.assert_called_once()
        hand=response.json()['mix']; self.assertEqual(response.json()['mix_source'],'hand')
        self.assertEqual(hand,[{'kit':'ranch','weight':.6},{'kit':'colonial','weight':.4}])
        self.assertEqual(key,tn._compile_key({'stamp':'raw'},PLAN,180,'map',[0,0]))
        ids=[r['id'] for r in style.kit_catalogue()]
        limited=client.put(url,headers=headers,json={'mix':[{'kit':k,'weight':1} for k in ids[:10]]})
        self.assertEqual(len(limited.json()['mix']),8)
        client.put(url,headers=headers,json={'mix':hand})
        for body in ({},{'mix':[]},{'mix':[{'kit':'missing','weight':1}]}):
            self.assertEqual(client.put(url,headers=headers,json=body).status_code,422)
        def answer_while_hand_changes(*args,**kwargs):
            style.save_mix({'mix':hand})
            return self.answer
        self.call.side_effect=answer_while_hand_changes
        style.read_style('reread',[self.png],['front'])
        self.assertEqual(style.read()['mix'],hand); self.assertEqual(style.read()['mix_source'],'hand')
        self.assertEqual(style.read()['read_mix'],self.answer['mix'])
        cleared=client.put(url+'?draft=true',headers=headers,json={'mix':None})
        self.assertEqual(cleared.status_code,200); self.assertEqual(cleared.json()['mix_source'],'vision')
        self.assertNotIn('hand_mix',tn._load(tn._path('style')))

    def test_hand_mix_before_first_compile_is_kept_without_affecting_profile_stamp(self):
        hand=[{'kit':'ranch','weight':1}]
        style.save_mix({'mix':hand})
        saved=style.profile(PLAN,persist=True)
        self.assertNotIn('hand_mix',saved)
        self.assertEqual(tn._load(tn._path('style'))['hand_mix'],hand)
        self.assertEqual(style.read()['mix'],hand)
        self.assertEqual(saved['stamp'],style.profile(PLAN)['stamp'])

    def setUp(self):
        self.stack=ExitStack(); self.addCleanup(self.stack.close)
        directory=self.stack.enter_context(tempfile.TemporaryDirectory(prefix='style_test_'))
        for obj,name,value in ((storage,'DB_PATH',str(Path(directory)/'db.json')),
                               (twin_store,'current',PLAN),(twin_store,'published',PLAN), (twin_store,'sources',[]),
                               (storage,'get_settings',{}), (style.twin_library,'material_choices',CHOICES),
                               (tn,'_context',(None,None,None,'No map configured.')),
                               (style.model_pools,'credentials',('model','fake-key'))):
            self.stack.enter_context(patch.object(obj,name,return_value=value) if callable(getattr(obj,name))
                                     else patch.object(obj,name,value))
        self.record=self.stack.enter_context(patch.object(style.twin_cost,'record',return_value=[]))
        self.clear=self.stack.enter_context(patch.object(style.twin_cost,'require_clear'))
        self.answer=style.plan_profile(PLAN)
        self.answer.update(style='Craftsman', cladding=[{'material':'wall','weight':1}], roof_materials=['roof'])
        self.call=self.stack.enter_context(patch.object(style.model_pools,'call_pool_json',return_value=self.answer))
        out=io.BytesIO(); Image.new('RGB',(2,2)).save(out,format='PNG')
        self.png=base64.b64encode(out.getvalue()).decode()

    def test_plan_trace_and_stable_stamp(self):
        p=style.plan_profile(PLAN)
        self.assertEqual(p['pitch'],[8,8]); self.assertEqual(p['overhang_ft'],2)
        self.assertEqual(p['plate_ft'],9.5); self.assertEqual(p['storeys']['2'],1)
        self.assertEqual(p['cladding'],[{'material':'own-wall','weight':1}])
        self.assertEqual(p['wall_colours'][0],'#abcdef'); self.assertEqual(p['roof_colours'][0],'#123456')
        self.assertEqual(p['window'],{'width_ft':5,'height_ft':6,'spacing_ft':8,'grids':False})
        self.assertEqual(p['garage'],'front'); self.assertEqual(p['source'],'plan')
        self.assertEqual(p,style.plan_profile(copy.deepcopy(PLAN)))

    def test_plan_fallback_reads_published_unless_preview(self):
        draft=copy.deepcopy(PLAN); draft['materials']['siding']['color']='#112233'
        with patch.object(twin_store,'current',return_value=draft):
            self.assertEqual(style.read()['profile']['wall_colours'][0],'#abcdef')
            self.assertEqual(style.read(draft=True)['profile']['wall_colours'][0],'#112233')

    def test_read_kept_only_for_valid_saved_profile(self):
        self.assertFalse(style.read()['kept'])
        tn._write(tn._path('style'),{'source':'vision','stamp':'broken'})
        self.assertFalse(style.read()['kept'])
        tn._write(tn._path('style'),style.plan_profile(PLAN))
        self.assertTrue(style.read()['kept'])
        self.assertEqual(style.read()['profile']['source'],'plan')
        style.read_style('kept',[self.png],['front'])
        self.assertTrue(style.read()['kept'])
        self.assertEqual(style.read()['profile']['source'],'vision')

    def test_locked_read_style_keeps_saved_profile_and_chooses_fallback_plan(self):
        draft=copy.deepcopy(PLAN); draft['materials']['siding']['color']='#112233'
        with patch.object(twin_store,'current',return_value=draft):
            style._LOCK.acquire()
            try:
                self.assertEqual(style.read_style('locked',[self.png],['front']),style.plan_profile(PLAN))
                self.assertEqual(style.read_style('locked',[self.png],['front'],draft=True),style.plan_profile(draft))
                saved=style.profile_schema(self.answer,PLAN)
                tn._write(tn._path('style'),saved)
                for preview in (False,True):
                    self.assertEqual(style.read_style('locked',[self.png],['front'],draft=preview),saved)
                self.call.assert_not_called()
                self.assertEqual(tn._load(tn._path('style')),saved)
            finally:
                style._LOCK.release()

    def test_clamps_weights_colours_and_material_roles(self):
        for value,expected in ((-100,(3,.5,7.5,2,3,4,0,0,0)), (100,(14,3,12,6,7,16,1,1,2))):
            a=copy.deepcopy(self.answer)
            a.update(pitch=[value,value],overhang_ft=value,plate_ft=value,stoop=value,shrubs=value,front_trees=value,
                     window=dict(width_ft=value,height_ft=value,spacing_ft=value,grids=True),
                     storeys={'1':-1,'1.5':0,'2':0},roof={'gable':-1,'hip':0,'cross':0},
                     cladding=[{'material':'floor','weight':4},{'material':'wall','weight':-1}],
                     roof_materials=['wall','roof'],wall_colours=['invalid','#ABCDEF'],trim_colour='red')
            p=style.profile_schema(a,PLAN)
            self.assertEqual((p['pitch'][0],p['overhang_ft'],p['plate_ft'],p['window']['width_ft'],
                p['window']['height_ft'],p['window']['spacing_ft'],p['stoop'],p['shrubs'],p['front_trees']),expected)
            self.assertEqual(p['storeys']['2'],1); self.assertAlmostEqual(sum(p['roof'].values()),1)
            self.assertEqual(p['cladding'],[{'material':'wall','weight':1}]); self.assertEqual(p['roof_materials'],['roof'])
            self.assertTrue(3<=len(p['wall_colours'])<=5); self.assertEqual(p['trim_colour'],'#f4f3ef')
        a=copy.deepcopy(self.answer); a['cladding']=[{'material':'unknown','weight':1}]
        self.assertEqual(style.profile_schema(a,PLAN)['cladding'],style.plan_profile(PLAN)['cladding'])
        a['pitch']=[12,4]; self.assertEqual(style.profile_schema(a,PLAN)['pitch'],[4,12])
        a.update(style='x'*60,roof_materials=['unknown'],roof_colours=['red'],wall_colours=['#abc','transparent'])
        p=style.profile_schema(a,PLAN)
        self.assertEqual(len(p['style']),40); self.assertEqual(p['roof_materials'],['own-roof'])
        import re
        self.assertTrue(all(re.fullmatch(r'#[0-9a-f]{6}',c) for c in p['roof_colours']+p['wall_colours']))
        self.assertEqual(p,style.profile_schema(copy.deepcopy(a),PLAN))

    def test_style_label_sanitised_before_persistence(self):
        self.answer['style'] = "  Arts\t &\n Crafts / Colonial's - 2 <\u2603> @  "
        p=style.read_style('label',[self.png],['front'])
        self.assertEqual(p['style'],"Arts & Crafts / Colonial's - 2")
        self.assertEqual(tn._load(tn._path('style'))['style'],p['style'])
        self.answer['style']='\u2603<>{}'
        with self.assertRaises(ValueError): style.profile_schema(self.answer,PLAN)

    def test_first_compile_freezes_pending_profile_without_marking_it_kept(self):
        data={'stamp':'raw-fixture'}
        with patch.object(tn,'_cache',None),patch.object(tn,'compile_neighbourhood',return_value={'status':'ready'}) as compile:
            tn._compiled(data,PLAN,180,'map',[0,0])
            saved=tn._load(tn._path('style'))
            self.assertEqual(saved['source'],'plan'); self.assertEqual(saved['reason'],'Not read yet')
            self.assertTrue(saved['pending']); self.assertFalse(style.read()['kept'])
            self.assertEqual(style.read()['profile'],saved)
            storage.add_member({'id':'pending-parent','name':'Parent','role':'parent'})
            headers={'X-Member-Token':storage.create_member_token('pending-parent',proof='password')}
            response=TestClient(main.app).get('/api/house/twin/neighbourhood/style',headers=headers)
            self.assertEqual(response.status_code,200); self.assertFalse(response.json()['kept'])
            self.assertEqual(response.json()['profile'],saved)
            first_key=tn._compile_key(data,PLAN,180,'map',[0,0])
            edited=copy.deepcopy(PLAN)
            edited['materials']['siding'].update(id='different-wall',color='#112233')
            edited['buildings'][0]['roof']['sections'][0]['pitch']=12
            self.assertNotEqual(style.plan_profile(PLAN)['stamp'],style.plan_profile(edited)['stamp'])
            self.assertEqual(first_key,tn._compile_key(data,edited,180,'map',[0,0]))
            tn._compiled(data,edited,180,'map',[0,0]); compile.assert_called_once()
            self.assertEqual(tn._load(tn._path('style')),saved)
        style.read_style('finish',[self.png],['front'])
        self.assertTrue(style.read()['kept']); self.assertNotIn('pending',style.read()['profile'])

    def test_completed_worker_warms_get_cache_before_notifying(self):
        storage.add_member({'id':'cache-parent','name':'Parent','role':'parent'})
        headers={'X-Member-Token':storage.create_member_token('cache-parent',proof='password')}
        client=TestClient(main.app)
        raw={'key':'map-key','raw_version':tn.RAW_VERSION,'stamp':'raw-cache-test',
             'fetched_at':'2026-12-11T00:00:00Z'}
        tn._write(tn._path('raw'),raw)
        worker_threads=[]
        def compiled(*args):
            worker_threads.append(threading.current_thread().name)
            self.assertEqual(args[:5],(raw,PLAN,125,'dial',[12,-9]))
            self.assertEqual(args[5]['source'],'vision')
            return {'status':'ready','stamp':'compiled'}
        def notified():
            self.assertEqual(compile.call_count,1,'cache warmed before revision notification')
        with ExitStack() as s:
            s.enter_context(patch.object(tn,'_cache',None))
            s.enter_context(patch.object(tn,'_context',return_value=('fixture-home','fake-token','map-key',None)))
            s.enter_context(patch.object(tn,'_state',return_value={'shift_ft':[12,-9]}))
            s.enter_context(patch.object(tn,'_exact',return_value=True))
            s.enter_context(patch.object(tn.twin_site,'site',return_value={'front_bearing_deg':125,'front_bearing_source':'dial'}))
            compile=s.enter_context(patch.object(tn,'compile_neighbourhood',side_effect=compiled))
            notify=s.enter_context(patch.object(twin_store,'notify_change',side_effect=notified))
            style.start('cache',[self.png],['front']); style._job.join(10)
            self.assertFalse(style._job.is_alive()); notify.assert_called_once()
            self.assertEqual(worker_threads,['neighbourhood-style'])
            response=client.get('/api/house/twin/neighbourhood',headers=headers)
            self.assertEqual(response.status_code,200); self.assertEqual(response.json()['stamp'],'compiled')
            self.assertEqual(response.json()['mix'],self.answer['mix']); self.assertEqual(response.json()['mix_source'],'vision')
            # A hand change changes only the volatile envelope, not compiled records.
            with patch.object(twin_store,'notify_change'):
                put=client.put('/api/house/twin/neighbourhood/style/mix',headers=headers,json={'mix':[{'kit':'ranch','weight':1}]})
            self.assertEqual(put.status_code,200)
            response=client.get('/api/house/twin/neighbourhood',headers=headers)
            self.assertEqual(response.json()['mix'],[{'kit':'ranch','weight':1}]); self.assertEqual(response.json()['mix_source'],'hand')
            compile.assert_called_once()

    def test_failed_warm_logs_and_still_notifies(self):
        with patch.object(tn,'_context',side_effect=RuntimeError('not logged')),\
             patch.object(twin_store,'notify_change') as notify,\
             self.assertLogs(style.logger,level='WARNING') as logs:
            p=style.read_style('warm-failure',[self.png],['front'])
        self.assertEqual(p['source'],'vision'); notify.assert_called_once()
        self.assertIn('next map read can retry',logs.output[0]); self.assertNotIn('not logged',logs.output[0])

    def test_photos_newest_first_and_four_source_cap(self):
        sources=[{'kind':'photo','id':str(i)} for i in range(6)]+[{'kind':'plan','id':'drawing'}]
        with patch.object(twin_store,'sources',return_value=sources),patch.object(twin_store,'source_images',
                side_effect=lambda identity:[{'mime':'image/png','b64':self.png,'fixture':identity}]) as images:
            style.read_style('photos',[self.png],['front'])
        self.assertEqual([c.args[0] for c in images.call_args_list],['5','4','3','2'])
        self.assertEqual(len(self.call.call_args.kwargs['images']),5)
        self.assertEqual([i.get('fixture') for i in self.call.call_args.kwargs['images']],['5','4','3','2',None])

    def test_vision_kept_private_and_plan_edits_do_not_rewrite(self):
        p=style.read_style('run',[self.png],['front'])
        self.assertEqual(p['source'],'vision'); self.assertEqual(p['style'],'Craftsman')
        self.record.assert_called_once_with('neighbourhood-style',[], 'run')
        kwargs=self.call.call_args.kwargs
        self.assertEqual(kwargs['max_models'],1); self.assertEqual(kwargs['timeout_s'],180)
        self.assertTrue(kwargs['strict_json']); self.assertEqual(kwargs['images'][0]['b64'],self.png)
        saved=tn._path('style').read_bytes()
        with patch.object(twin_store,'current',return_value={}): self.assertEqual(style.read()['profile'],p)
        self.assertEqual(saved,tn._path('style').read_bytes())
        for forbidden in ('fake-key',self.png,'latitude','longitude','"lat"','"lon"','address'):
            self.assertNotIn(forbidden,saved.decode())

    def test_failure_fallbacks_metered_and_plain(self):
        for mode in ('key','cost','call','json','schema'):
            self.record.reset_mock()
            with ExitStack() as s:
                if mode=='key': s.enter_context(patch.object(style.model_pools,'credentials',return_value=(None,None)))
                if mode=='cost': s.enter_context(patch.object(style.twin_cost,'require_clear',side_effect=RuntimeError('private detail')))
                if mode=='call': s.enter_context(patch.object(style.model_pools,'call_pool_json',side_effect=RuntimeError('private detail')))
                if mode in ('json','schema'): self.call.return_value=None if mode=='json' else {'style':'only a name'}
                p=style.read_style('failure',[self.png],['front'])
            self.assertEqual(p['source'],'plan'); self.assertTrue(p['reason'])
            self.assertNotIn('private detail',p['reason']); self.record.assert_called_once()

    def test_routes_validation_single_flight_and_revision(self):
        storage.add_member({'id':'style-parent','name':'Parent','role':'parent'})
        headers={'X-Member-Token':storage.create_member_token('style-parent',proof='password')}
        client=TestClient(main.app); url='/api/house/twin/neighbourhood/style'
        jpg=io.BytesIO(); Image.new('RGB',(2,2)).save(jpg,format='JPEG')
        non_png=base64.b64encode(jpg.getvalue()).decode()
        for renders,cameras in ((['bad'],['front']),([non_png],['front']),([self.png],[]),([self.png]*5,['x']*5),(['a'*(4*1024*1024+1)],['front'])):
            self.assertEqual(client.post(url,headers=headers,json=dict(run='run',renders=renders,cameras=cameras)).status_code,400)
        for method in ('GET','POST'):
            self.assertEqual(auth.resolve(method,url),auth.PARENTS)
            with patch.object(auth,'enforcing',return_value=True):
                self.assertIn(client.request(method,url,json={}).status_code,(401,403))
        release=threading.Event(); entered=threading.Event()
        def slow(*a,**kw): entered.set(); release.wait(10); return self.answer
        self.call.side_effect=slow
        with patch.object(tn,'_context',return_value=(None,None,None,None)),patch.object(tn,'_state',return_value={}):
            before=main._house_twin_revision({},None)['neighbourhood']
            try:
                body=dict(run='run',renders=[self.png],cameras=['front'])
                self.assertEqual(client.post(url,headers=headers,json=body).status_code,202)
                self.assertTrue(entered.wait(3)); self.assertTrue(client.get(url,headers=headers).json()['running'])
                self.assertEqual(client.post(url,headers=headers,json=body).status_code,409)
            finally:
                release.set()
                if style._job: style._job.join(10)
            self.assertFalse(client.get(url,headers=headers).json()['running'])
            self.assertNotEqual(before,main._house_twin_revision({},None)['neighbourhood'])


if __name__=='__main__': unittest.main(verbosity=2)
