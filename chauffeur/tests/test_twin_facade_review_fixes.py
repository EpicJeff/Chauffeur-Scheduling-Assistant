"""Invented geometry regressions for the facade final review."""
import os
# Small solve matrices: many BLAS threads made solves about three times slower.
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
from copy import deepcopy
import unittest
from unittest.mock import patch
from test_twin_facade_apply import fragment, measurement
from services import twin_facade_apply as apply, twin_facade_photos as photos
import test_twin_build_wing_review as wing
from test_twin_build_wing_review import house_with_outlines, rectangle, _attic_sources, roof
from test_twin_build_draft import tb

class ReviewTests(unittest.TestCase):
    def test_dirty_six_photo_speed(self):
        from test_twin_facade_photos import house,render
        import time
        ctx=photos.contexts(house())
        reads=[render(ctx,side,i,count=8,noise=3)[0] for i,side in enumerate(('front','front-left','front-right','rear','front-left','front-right'))]
        for read in reads:
            for o in read['marks']['openings'][::4]:
                for point in o['corners']:
                    if point: point[0]+=45; point[1]-=30
        start=time.perf_counter(); result=photos.solve(ctx,reads); elapsed=time.perf_counter()-start
        print('six dirty photos:',round(elapsed,3),'seconds;',len(result['openings']),'settled openings')
        # A cap that is too low passes any time limit by measuring nothing.
        self.assertGreater(len(result['openings']),60)
        self.assertTrue(all(p['used'] for p in result['photos']))
        self.assertEqual(set(result['plates']),{'main','upper'})
        self.assertLess(elapsed,90)

    def test_work_limit_publishes_nothing_unfinished(self):
        from test_twin_facade_photos import house,render
        ctx=photos.contexts(house()); read,_=render(ctx,'front-left')
        with patch.object(photos,'WORK_LIMIT',3): result=photos.solve(ctx,[read])
        self.assertFalse(result['openings'] or result['plates'] or any(p['used'] for p in result['photos']))

    def test_window_under_the_eave_is_not_a_gable_window(self):
        ctx={'lowest':'main'}
        self.assertFalse(photos._is_high(ctx,dict(level='upper'),12.5,18.3,18.1))
        self.assertTrue(photos._is_high(ctx,dict(level='upper'),17,20,18.1))
        self.assertTrue(photos._is_high(ctx,dict(level='main'),1,14,9))

    def test_tile_far_between_and_stacked(self):
        # Moved 3 ft, so half a width from neither place; and a frame above it.
        h=dict(walls=[dict(id='w',level='L1',**{'from':[0,0],'to':[30,0]})])
        o=dict(id='m',kind='window',wall='w',at=16,width=2.5,sill=2,head=7,facade_place_measured=True,
               read_geometry={'from':[11.75,0],'to':[14.25,0]})
        tile=lambda at,sill=3,head=7: dict(id='t',kind='window',wall='w',at=at,width=2.5,sill=sill,head=head)
        for at,sill,head,same in ((14.5,3,7,True),(18.5,3,7,False),(10.5,3,7,False),(16,7.5,9,False)):
            self.assertEqual(tb._facade_opening_distance(tile(at,sill,head),o,h) is not None,same,(at,sill))
            self.assertEqual(tb._facade_opening_distance(o,tile(at,sill,head),h) is not None,same,(at,sill))

    def test_low_garage_guard(self):
        ctx={'lowest':'main','ground':0,'walls':[dict(id='w',level='main')]}
        def e(kind,sill): return dict(row=dict(wall='w',kind=kind),sill=sill)
        self.assertFalse(photos._implausible_sills(ctx,[e('garage',-2.8),e('garage',-2.8),e('door',0)]))
        self.assertFalse(photos._implausible_sills(ctx,[e('garage',-7)],floor_anchor=True))
        self.assertTrue(photos._implausible_sills(ctx,[e('garage',-9.5),e('door',-8.3)]))

    def test_cancel_solver(self):
        from test_twin_facade_photos import house,render
        from services import twin_reads
        ctx=photos.contexts(house()); read,_=render(ctx,'front-left')
        calls=[]
        def stop():
            calls.append(1)
            if len(calls)>3: raise twin_reads.Cancelled('test stopped')
        with self.assertRaises(twin_reads.Cancelled): photos.solve(ctx,[read],check_live=stop)
        self.assertGreater(len(calls),3)

    def test_upper_gable_band(self):
        from test_twin_facade_photos import house, render, opening_pixels
        ctx=photos.contexts(house())
        w=next(w for w in ctx['walls'] if w['level']=='upper' and w['from'][1]==w['to'][1]==0)
        reads=[render(ctx,side,i)[0] for i,side in enumerate(('front','front-left','front-right'))]
        for r in reads:
            r['marks']['openings'].append(dict(wall=w['id'],kind='window',corners=opening_pixels(ctx,w,r['side'],34/3,2,23,26)))
        result=photos.solve(ctx,reads)
        high=[o for o in result['openings'] if o['high']]
        self.assertEqual(len(high),1)
        self.assertIsNone(high[0]['level'])
        self.assertTrue(any(o['wall']==w['id'] and not o['high'] and abs(o['center'][0]-34/3)<.1 for o in result['openings']))

    def test_published_eaves(self):
        from test_twin_build_facade import BuildTests
        from test_twin_build_draft import ts,_house
        for lower,upper in ((10,8),(8,9),(10,9),(9,8)):
            def solved(ctx,reads,**kwargs):
                levels=list(ctx['levels'])
                return dict(plates={levels[0]:dict(value=lower,error=.1,photos=[0,1]),
                                    levels[1]:dict(value=lower+1.08+upper,error=.1,photos=[0,1])},openings=[])
            with patch.object(photos,'solve',side_effect=solved): reader,bid=BuildTests().build()
            h=_house(ts.current())
            self.assertEqual([l['ceiling'] for l in h['levels']],[lower,upper])
            roofs=[r for r in h['roof']['sections'] if r.get('level')=='L2']
            self.assertTrue(roofs)
            for r in roofs: self.assertAlmostEqual(r['plate'],lower+1.08+upper,places=2)

    def test_stacked_ceilings(self):
        for ceilings in ((10,8),(8,9),(10,9),(9,8),(10,8,9)):
            with self.subTest(ceilings=ceilings):
                f=fragment()
                f['building']['levels'][1]['elevation']=10.08
                if len(ceilings)==3:
                    f['building']['levels'].append(dict(f['building']['levels'][1],id='third',elevation=20.16))
                ctx=photos.contexts(f['building'])
                z=0; plates={}
                for l,c in zip(f['building']['levels'],ceilings):
                    plates[l['id']]=dict(value=z+c,error=.1,photos=[0,1]); z+=c+1.08
                apply.apply(f,ctx,dict(plates=plates),protected={})
                levels=f['building']['levels']
                self.assertEqual(tuple(l['ceiling'] for l in levels),ceilings)
                self.assertAlmostEqual(levels[-1]['elevation']+levels[-1]['ceiling'],z-1.08)
                self.assertAlmostEqual(f['checks']['heights'][-1]['raw'],ceilings[-1])

    def test_upper_without_plate_keeps_ceiling(self):
        f=fragment(); ctx=photos.contexts(f['building'])
        apply.apply(f,ctx,dict(plates={'main':dict(value=10,error=.1,photos=[0])}),protected={})
        upper=f['building']['levels'][1]
        self.assertEqual((upper['elevation'],upper['ceiling']),(11.08,9))

    def test_projection_stays_on_local_run(self):
        runs=[dict(id='near',level='main',**{'from':[0,0],'to':[10,0]}),
              dict(id='jog',level='main',**{'from':[10,-.5],'to':[20,-.5]})]
        row=dict(level='main',geometry=[{'from':[6,-.5],'to':[9,-.5]}])
        projected=apply._project_protected(dict(openings=[row]),runs)
        self.assertEqual(projected['openings'][0]['geometry'][0],{'from':[6.,0.],'to':[9.,0.]})
        row['wall_geometry']={'from':[10,-.5],'to':[20,-.5]}
        projected=apply._project_protected(dict(openings=[row]),runs)
        self.assertEqual(projected['openings'][0]['geometry'],row['geometry'])
        row['wall_geometry']={'from':[0,-9],'to':[10,-9]}  # Not in this drawing any more.
        projected=apply._project_protected(dict(openings=[row]),runs)
        self.assertEqual(projected['openings'][0]['geometry'][0],{'from':[6.,0.],'to':[9.,0.]})

    def test_split_level(self):
        f=fragment(); f['building']['levels'][1]['elevation']=4.5
        ctx=photos.contexts(f['building'])
        apply.apply(f,ctx,dict(plates={'main':dict(value=10,error=.1,photos=[0])},openings=[measurement(ctx)]),protected={})
        self.assertEqual([(l['elevation'],l['ceiling']) for l in f['building']['levels']],[(0,9),(4.5,9)])
        self.assertEqual(f['building']['openings'][0]['at'],9)

    def test_project_protected(self):
        for offset,known in ((.5,False),(2,True),(2,False)):
            f=fragment(); f['building']['openings']=[]
            ctx=photos.contexts(f['building'])
            row=dict(id='hand',kind='window',level='main',geometry=[{'from':[15.3,-offset],'to':[18.3,-offset]}])
            if known: row['wall_geometry']={'from':[0,0],'to':[30,0]}
            apply.apply(f,ctx,dict(openings=[measurement(ctx,x=15)]),protected={'openings':[row]})
            self.assertEqual(len(f['building']['openings']),0 if known or offset<=1 else 1)

    def test_tile_keeps_measured_window(self):
        from test_twin_build_facade import BuildTests
        reader,bid=BuildTests().build()
        from test_twin_build_draft import ts,_house
        house=_house(ts.current()); build=tb._BUILDS[bid]
        window=next(o for o in house['openings'] if o['kind']=='window')
        wall=next(w for w in house['walls'] if w['id']==window['wall'])
        window.update(at=15,width=2.5,sill=2,head=7.5)
        window['read_geometry']={'from':[11.5,0],'to':[14.5,0]}
        for at in (13,14,15):
            h=deepcopy(house); h['openings']=[deepcopy(window)]
            step=dict(id='draft_tiles-L1',kind='draft_tiles',level=wall['level'],sheet='',page=1)
            graph=dict(walls=[],perimeter=[dict(wall,images=[dict(sheet="invented",page=1,tile=0)])],openings=[dict(id='tile',wall=wall['id'],kind='window',centre=[at,0],width=3,sill=3,head=7,images=[dict(sheet="invented",page=1,tile=0)])])
            tb._merge_tile_graph(build,step,graph,h,[]); tb._dedupe_wall_openings(h,[])
            self.assertEqual([(o['at'],o['width'],o['sill'],o['head']) for o in h['openings']],[(15,2.5,2,7.5)])

    def test_editor_moved_wall(self):
        from test_twin_build_facade import BuildTests
        from test_twin_build_draft import ts,_house
        from services import twin_edit
        for offset in (.5,2):
            reader,bid=BuildTests().build('skip')
            h=_house(ts.current())
            w=next(w for w in h['walls'] if w['level']=='L1' and w['from'][1]==w['to'][1]==0)
            twin_edit.save(dict(op='move_wall',building='house',wall=w['id'],by=-offset),'tester')
            twin_edit.save(dict(op='add_opening',building='house',wall=w['id'],kind='window',at=16.8,width=3),'tester')
            h=_house(ts.current()); protected=tb._facade_protected(h,[])
            f=fragment(); f['building']['openings']=[]
            # Same level remap as the real build's snapshot.
            for o in protected['openings']: o['level']='main' if o['level']=='L1' else 'upper'
            ctx=photos.contexts(f['building'])
            apply.apply(f,ctx,dict(openings=[measurement(ctx,x=15)]),protected=protected)
            self.assertEqual(f['building']['openings'],[])

    def test_tile_added_neighbours_and_replay(self):
        from test_twin_build_facade import BuildTests
        from test_twin_build_draft import ts,_house
        _,bid=BuildTests().build(); build=tb._BUILDS[bid]; template=_house(ts.current())
        w=next(w for w in template['walls'] if w['level']=='L1' and w['from'][1]==w['to'][1]==0)
        for added,neighbour,place in ((True,False,True),(False,True,True),(True,False,False)):
            h=deepcopy(template)
            o=dict(id='measured',kind='window',wall=w['id'],at=15,width=2.5,sill=2,head=7.5,
                   facade_place_measured=place,facade_width_measured=True,facade_heights_measured=True,src=dict(step='draft',sheet='',page=1))
            if added: o['facade_added']=True
            else: o['read_geometry']={'from':[11.5,0],'to':[14.5,0]}
            h['openings']=[o]
            if neighbour: h['openings'].append(dict(o,id='next',at=18,read_geometry={'from':[16.5,0],'to':[19.5,0]}))
            step=dict(id='draft_tiles-L1',kind='draft_tiles',level='L1',sheet='',page=1)
            reads=[dict(id='tile',wall=w['id'],kind='window',centre=[15 if added else 13,0],width=3,sill=3,head=7,
                        images=[dict(sheet='invented',page=1,tile=0)])]
            if neighbour: reads.insert(0,dict(reads[0],id='tile-next',centre=[18,0]))
            graph=dict(walls=[],perimeter=[dict(w,images=[dict(sheet='invented',page=1,tile=0)])],openings=reads)
            tb._merge_tile_graph(build,step,graph,h,[]); tb._dedupe_wall_openings(h,[])
            self.assertEqual(len(h['openings']),2 if neighbour else 1)
            measured=next(o for o in h['openings'] if o['id']=='measured')
            self.assertEqual(measured['at'],15)
            self.assertEqual(measured['width'],2.5)
            first=deepcopy(h)
            tb._merge_tile_graph(build,step,graph,h,[]); tb._dedupe_wall_openings(h,[])
            self.assertEqual(h,first)

    def test_high_uncertain_ridge(self):
        from types import SimpleNamespace
        import numpy as np
        from services import twin_roof_photos as rp
        case=wing.WingBuildReview()
        for height,count in ((33,3),(23,1)):
            h=house_with_outlines(rectangle(0,0,40,42),rectangle(0,8,40,34))
            _attic_sources(h,photo=True,second_photo=True)
            camera=SimpleNamespace(used=[],rejected=[],residual=0,opening_errors={},params=np.zeros(7))
            def uncertain(block,views,messages,notes,**kw):
                messages.append(rp.MEASUREMENT_TOO_UNCERTAIN)
                for *_,diag in views: diag['ridge']={'height':height,'error':2.8}
                return None
            with patch.object(rp,'_roof_camera',return_value=camera),patch.object(rp,'_measure',side_effect=uncertain):
                published,_,cache=case.publish(h)
            self.assertEqual(len([s for s in published['roof']['sections'] if s.get('state')!='ghost']),count)
            if height==33:
                self.assertTrue(any('roof' in flag['text'].lower() for flag in published.get('flags',[])))

if __name__=='__main__': unittest.main()
