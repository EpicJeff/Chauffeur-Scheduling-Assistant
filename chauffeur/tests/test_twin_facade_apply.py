"""Pure facade application rules, using an invented two-storey rectangle."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ.setdefault('CHAUFFEUR_DATA_DIR', tempfile.mkdtemp(prefix='facade-apply-'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_facade_photos as photos
from services import twin_facade_apply as facade


def fragment():
    b = {'levels': [], 'walls': [], 'openings': [], 'stairs': []}
    for lid, z in [('main', 0), ('upper', 10)]:
        outline = [[0, 0], [30, 0], [30, 20], [0, 20]]
        b['levels'].append(dict(id=lid, name=lid, elevation=z, ceiling=9, outline=outline))
        for i, (a, c) in enumerate(zip(outline, outline[1:]+outline[:1])):
            b['walls'].append(dict(id=f'{lid}-{i}', level=lid, height=9, exterior=True, **{'from': a, 'to': c}))
    b['openings'] = [dict(id='drawn', wall='main-0', kind='window', at=8, width=3, sill=3, head=7)]
    return {'building': b}


def measurement(ctx, x=9, **kw):
    w = next(w for w in ctx['walls'] if w['level']=='main' and w['from'][1]==w['to'][1]==0)
    return dict(wall=w['id'], level='main', kind='window', center=[x, 0], width=4, sill=2, head=7.5,
                errors=dict(center=.2, width=.2, sill=.2, head=.2), photos=[0, 1], **kw)


class ApplyTests(unittest.TestCase):
    def run_apply(self, m=None, plates=None, protected=None, f=None):
        f = fragment() if f is None else f
        ctx = photos.contexts(f['building'])
        m = measurement(ctx) if m is None else m(ctx)
        solved = dict(plates=plates or {}, openings=[] if m is False else [m], photos=[])
        notes = facade.apply(f, ctx, solved, protected=protected or {})
        return f, ctx, solved, notes

    def test_untrusted_heights_keep_horizontal_measurements_and_flag_new_window(self):
        f, *_ = self.run_apply(lambda c: measurement(c, heights=False))
        o = f['building']['openings'][0]
        self.assertEqual((o['width'], o['sill'], o['head']), (4, 3, 7))
        f, _, _, notes = self.run_apply(lambda c: measurement(c, x=22, heights=False))
        self.assertEqual(len(f['building']['openings']), 1)
        self.assertTrue(any(n['text'].endswith('The photos show a window missing from the drawing. Check it.') for n in notes))

    def test_door_height_and_standard_garage_width(self):
        for kind in ('door', 'slider', 'garage'):
            f = fragment()
            f['building']['openings'][0].update(kind=kind, width=9, sill=0, head=7)
            def m(c):
                row = measurement(c, x=8)
                row.update(kind='door' if kind=='slider' else kind, width=8.3, sill=-.8, head=7.2)
                return row
            self.run_apply(m, f=f)
            o = f['building']['openings'][0]
            self.assertEqual(o['head'], 8)
            if kind=='garage':
                self.assertEqual(o['width'], 8)

    def test_measurements_inside_error_keep_drawing(self):
        def m(c):
            row = measurement(c, x=8)
            row.update(width=3.25, sill=2.8, head=7.3)
            row['errors']['head'] = .4
            return row
        f, *_ = self.run_apply(m)
        o = f['building']['openings'][0]
        self.assertEqual((o['width'], o['sill'], o['head']), (3,3,7))

    def test_missing_garage_resolves_only_on_same_wall_near_center(self):
        f = fragment()
        ctx = photos.contexts(f['building'])
        m = measurement(ctx, x=20)
        m['kind'] = 'garage'
        flags = facade.apply(f, ctx, dict(openings=[m]), protected={})
        self.assertIn('garage door', flags[0]['text'])
        house = f['building']
        house['flags'] = flags
        door = dict(id='garage', wall='main-0', kind='garage', at=24, width=8, head=8)
        house['openings'].append(door)
        facade.settle_flags(house)
        self.assertEqual(len(house['flags']), 1)
        door['at'] = 23
        facade.settle_flags(house)
        self.assertEqual(house['flags'], [])

    def test_two_windows_either_side_one_flag(self):
        f = fragment()
        ctx = photos.contexts(f['building'])
        marks = [measurement(ctx, x=x) for x in (4,12)]
        for m in marks:
            m['width'] = 2
        from unittest.mock import patch
        with patch.object(facade, '_visible', return_value=True):
            flags = facade.apply(f, ctx, dict(openings=marks), protected={})
        self.assertEqual(len(f['building']['openings']), 3)
        self.assertEqual(len(flags), 1)
        self.assertIn('two windows either side', flags[0]['text'])

    def test_measure_and_idempotence(self):
        f, ctx, s, flags = self.run_apply()
        o = f['building']['openings'][0]
        self.assertEqual((o['at'], o['width'], o['sill'], o['head'], o['size_source']), (9, 4, 2, 7.5, 'photo'))
        first = deepcopy(f)
        self.assertEqual(flags, facade.apply(f, ctx, s, protected={}))
        self.assertEqual(f, first)

    def test_center_and_width_error_limits(self):
        for error, accepted in [(.75, True), (.751, False)]:
            def m(c):
                o = measurement(c, x=10)
                o['errors']['center'] = error
                return o
            f, *_ = self.run_apply(m)
            self.assertEqual(f['building']['openings'][0]['at'], 10 if accepted else 8)
            def m(c):
                o = measurement(c)
                o['errors']['width'] = error
                return o
            f, *_ = self.run_apply(m)
            self.assertEqual(f['building']['openings'][0]['width'], 4 if accepted else 3)

    def test_match_distance_and_combined_error(self):
        for delta, moved in [(.53, False), (.54, True), (3, True), (3.01, False)]:
            f, *_ = self.run_apply(lambda c: measurement(c, x=8+delta))
            self.assertEqual(f['building']['openings'][0]['at'], 8+delta if moved else 8)

    def test_printed_sizes_and_person_edits(self):
        for source in ('tag', 'callout'):
            f = fragment()
            f['building']['openings'][0]['size_source'] = source
            f, *_ = self.run_apply(f=f)
            self.assertEqual((f['building']['openings'][0]['at'], f['building']['openings'][0]['width']), (9, 3))
        f = fragment()
        f['building']['openings'][0]['src'] = {'person': True}
        before = deepcopy(f['building'])
        self.run_apply(f=f)
        self.assertEqual(f['building'], before)

    def test_plate_error_and_drawn_and_protected_limits(self):
        for err, ceiling in [(.349, 10), (.35, 9)]:
            f, *_ = self.run_apply(lambda c: False, {'main': dict(value=10, error=err, photos=[0])})
            self.assertEqual(f['building']['levels'][0]['ceiling'], ceiling)
            self.assertEqual(f['building']['levels'][1]['elevation'], 11.08 if ceiling==10 else 10)
        for field in ('plate', 'ceiling'):
            f = fragment()
            f['checks'] = {'heights': [dict(level='main', field=field, source='section', value=9)]}
            f, *_ = self.run_apply(lambda c: False, {'main': dict(value=10, error=.1, photos=[0])}, f=f)
            self.assertEqual(f['building']['levels'][0]['ceiling'], 9)

    def test_new_windows_confidence_and_flags(self):
        for count, error, added in [(1, .2, False), (2, .2, True), (2, .75, True), (2, .751, False)]:
            def m(c):
                o = measurement(c, x=20)
                o['photos'] = list(range(count))
                o['errors']['width'] = error
                return o
            f, _, _, flags = self.run_apply(m)
            self.assertEqual(len(f['building']['openings']), 2 if added else 1)
            if added:
                self.assertTrue(any('I added this window from the photos. Check it.' in n['text'] for n in flags))

    def test_interior_openings_untouched(self):
        f = fragment()
        f['building']['walls'].append(dict(id='inside', level='main', exterior=False, height=9,
                                          **{'from':[0, 5], 'to':[30, 5]}))
        o = dict(id='interior', wall='inside', at=8, kind='window', width=3, sill=3, head=7)
        f['building']['openings'].append(deepcopy(o))
        self.run_apply(f=f)
        self.assertEqual(f['building']['openings'][1], o)

    def test_vertical_error_limits_minimum_window_and_wall_head(self):
        for error, expected in [(.5, 2), (.501, 3)]:
            def m(c):
                o = measurement(c)
                o['errors']['sill'] = error
                return o
            f, *_ = self.run_apply(m)
            self.assertEqual(f['building']['openings'][0]['sill'],expected)
        for sill, head, expected in [(2,9.5,(1.5,9)),(2,9.51,(1.5,9)),(2,9.75,(3,7)),
                                     (-.25,7,(3,7)),(6.5,7.25,(3,7)),(6.25,7.25,(6.25,7.25))]:
            def m(c):
                o = measurement(c)
                o.update(sill=sill,head=head)
                return o
            f, *_ = self.run_apply(m)
            o = f['building']['openings'][0]
            self.assertEqual((o['sill'],o['head']),expected)

    def test_floor_change_converts_absolute_opening_heights(self):
        f = fragment()
        f['building']['openings'][0].update(wall='upper-0')
        ctx = photos.contexts(f['building'])
        w = next(w for w in ctx['walls'] if w['level']=='upper' and w['from'][1]==w['to'][1]==0)
        m = measurement(ctx)
        m.update(wall=w['id'],level='upper')
        facade.apply(f,ctx,dict(plates={'main':dict(value=10,error=.1,photos=[0])},openings=[m],photos=[]),protected={})
        o = f['building']['openings'][0]
        self.assertEqual(f['building']['levels'][1]['elevation'],11.08)
        self.assertEqual((o['sill'],o['head']),(1,6.5))

    def test_head_clamp_preserves_quarter_foot_sizes_on_printed_wall(self):
        f = fragment()
        f['building']['levels'][0]['ceiling'] = 9.3
        for w in f['building']['walls']:
            if w['level']=='main':
                w['height'] = 9.3
        def m(c):
            o = measurement(c)
            o['head'] = 9.5
            return o
        f, *_ = self.run_apply(m,f=f)
        o = f['building']['openings'][0]
        self.assertEqual((o['sill'],o['head']),(1.75,9.25))

    def test_height_read_agreement_and_lone_read(self):
        for values, expected in [([9,9.1],9),([9.7],9),([9.6],10),([8],10)]:
            f = fragment()
            f['checks'] = {'heights':[dict(level='main',field='ceiling',source='photo',scale_ref='pixel rows',
                                          value=9,measurements=[dict(read=i,rank=1,ceiling=v,used=True) for i,v in enumerate(values)])]}
            f, *_ = self.run_apply(lambda c:False,{'main':dict(value=10,error=.1,photos=[0])},f=f)
            self.assertEqual(f['building']['levels'][0]['ceiling'],expected)

    def test_later_height_read_keeps_facade_evidence_and_measured_heads(self):
        from services import twin_build as build
        def m(c):
            o = measurement(c)
            o['head'] = 7
            return o
        f, *_ = self.run_apply(m,{'main':dict(value=9,error=.1,photos=[0,1])})
        build._apply_photo_heights(f,{'photos':[dict(photo=0,reference=dict(kind='garage_7',top=100,bottom=200),
                                                   levels={'main':dict(floor=200,plate=200-1000/7)})]})
        self.assertEqual(f['building']['openings'][0]['head'],7)
        self.assertEqual(sum(h['scale_ref']=='house photos' for h in f['checks']['heights']),1)
        self.assertNotIn(('main','ceiling'),build._drawn_heights(f))

    def test_height_range_and_protected_levels(self):
        for plate, expected in [(5,9),(6,6),(14,14),(15,9)]:
            f, *_ = self.run_apply(lambda c:False,{'main':dict(value=plate,error=.1,photos=[0])})
            self.assertEqual(f['building']['levels'][0]['ceiling'],expected)
        f, *_ = self.run_apply(lambda c:False,{'main':dict(value=10,error=.1,photos=[0])},protected={'levels':{'main':{}}})
        self.assertEqual(f['building']['levels'][0]['ceiling'],9)
        f = fragment()
        f['building']['levels'][1]['name'] = 'Attic'
        f, *_ = self.run_apply(lambda c:False,{'upper':dict(value=20,error=.1,photos=[0])},f=f)
        self.assertEqual(f['building']['levels'][1]['ceiling'],9)

    def test_overlap_rolls_back_both_and_deduplicates_flags(self):
        f = fragment()
        f['building']['openings'].append(dict(id='second',wall='main-0',at=13,width=3,sill=3,head=7,kind='window'))
        ctx = photos.contexts(f['building'])
        a,b = measurement(ctx,x=10),measurement(ctx,x=11)
        flags = facade.apply(f,ctx,dict(plates={},openings=[a,b],photos=[]),protected={})
        self.assertEqual([(o['at'],o['width']) for o in f['building']['openings']],[(8,3),(13,3)])
        self.assertEqual(len(flags),1)
        self.assertIn('overlap',flags[0]['text'])

    def test_doors_and_high_openings_flag_only_and_never_add(self):
        for kind, high in [('door',False),('garage',False),('window',True)]:
            def m(c):
                o = measurement(c,x=20)
                o.update(kind=kind,high=high)
                return o
            f, _, _, flags = self.run_apply(m)
            self.assertEqual(len(f['building']['openings']),1)
            self.assertEqual(len(flags),1)
            self.assertNotIn('W1',flags[0]['text'])

    def test_deleted_or_person_added_window_blocks_recreation(self):
        protection = {'openings':[{'level':'main','geometry':[{'from':[18,0],'to':[22,0]}]}]}
        f, *_ = self.run_apply(lambda c:measurement(c,x=20),protected=protection)
        self.assertEqual(len(f['building']['openings']),1)

    def test_protected_window_claims_one_frame_and_allows_adjacent_window(self):
        f = fragment()
        ctx = photos.contexts(f['building'])
        a,b = measurement(ctx,x=14),measurement(ctx,x=16)
        a['width'] = b['width'] = 2
        protected = {'openings':[dict(id='hand',kind='window',level='main',geometry=[{'from':[13,0],'to':[15,0]}])]}
        facade.apply(f,ctx,dict(plates={},openings=[a,b],photos=[]),protected=protected)
        self.assertEqual([o['at'] for o in f['building']['openings']],[8,16])

    def test_shuffled_inputs_keep_geometry_and_ids(self):
        f = fragment()
        ctx = photos.contexts(f['building'])
        solved = dict(plates={},openings=[measurement(ctx,x=20),measurement(ctx,x=9)],photos=[])
        first = deepcopy(f)
        flags = facade.apply(first,ctx,solved,protected={})
        for key in ('walls','levels','openings'):
            f['building'][key].reverse()
        solved['openings'].reverse()
        self.assertEqual(facade.apply(f,ctx,solved,protected={}),flags)
        for key in ('walls','levels','openings'):
            self.assertEqual(sorted(f['building'][key],key=lambda o:o['id']),sorted(first['building'][key],key=lambda o:o['id']))

    def test_door_slider_sill_stays_and_printed_photo_is_not_drawn(self):
        for kind in ('door','slider','garage'):
            f = fragment()
            f['building']['openings'][0].update(kind=kind,sill=.5)
            def m(c):
                o = measurement(c)
                o.update(kind='door' if kind=='slider' else kind,sill=0,head=8)
                return o
            f, *_ = self.run_apply(m,f=f)
            self.assertEqual((f['building']['openings'][0]['sill'],f['building']['openings'][0]['head']),(.5,8.5))

    def test_piece_fit_shift_limit_and_size_rejection(self):
        for x, expected in [(1.5,2),(1.49,3),(1.24,3)]:
            f = fragment()
            f['building']['openings'][0].update(at=3)
            f, *_ = self.run_apply(lambda c:measurement(c,x=x),f=f)
            self.assertEqual(f['building']['openings'][0]['at'],expected)

    def test_single_photo_requires_full_marked_frame(self):
        import numpy as np
        for full, added in [(True,True),(False,False)]:
            f = fragment()
            ctx = photos.contexts(f['building'])
            m = measurement(ctx,x=20)
            m['photos'] = [0]
            w = next(w for w in ctx['walls'] if w['id']==m['wall'])
            camera = photos._start(ctx,'front',(1300,1100))
            corners,_ = photos._project(camera,np.array([[18,0,2],[22,0,2],[22,0,7.5],[18,0,7.5]]))
            mark = dict(wall=w['id'],kind='window',corners=corners.tolist())
            if not full:
                mark['corners'][2] = None
            solved = dict(plates={},openings=[m],photos=[dict(photo=0,used=True,camera=camera.tolist())],
                          reads=[dict(photo=0,size=[1300,1100],marks={'openings':[mark]})])
            facade.apply(f,ctx,solved,protected={})
            self.assertEqual(len(f['building']['openings']),2 if added else 1)

    def test_joined_wall_changes_carrier_without_moving_walls(self):
        f = fragment()
        wall = f['building']['walls'][0]
        wall['to'] = [15,0]
        f['building']['walls'].append(dict(wall,id='other-half',**{'from':[15,0],'to':[30,0]}))
        f['building']['openings'][0].update(at=14,width=2)
        walls = deepcopy(f['building']['walls'])
        def m(c):
            o = measurement(c,x=16)
            o['width'] = 2
            return o
        f, *_ = self.run_apply(m,f=f)
        o = f['building']['openings'][0]
        self.assertEqual((o['wall'],o['at']),('other-half',1))
        self.assertEqual(f['building']['walls'],walls)

    def test_unseen_window_needs_frame_clear_view_and_accepted_neighbour(self):
        import math
        for angle,hidden,accepted,missing in [(35,False,True,True),(34.9,False,True,False),
                                               (90,True,True,False),(90,False,False,False)]:
            f = fragment()
            ctx = photos.contexts(f['building'])
            m = measurement(ctx,x=20)
            x = 8+50*math.cos(math.radians(angle))
            y = -50*math.sin(math.radians(angle))
            camera = [700,x,y,5,math.atan2(8-x,-y),0,0,650,550]
            if hidden:
                ctx['walls'].append(dict(id='hidden',level='main',base=0,normal=[0,-1],
                                         **{'from':[0,-5],'to':[30,-5]}))
            if not accepted:
                m['errors']['center'] = .751
            solved = dict(plates={},openings=[m],photos=[dict(photo=0,used=True,camera=camera)],
                          reads=[dict(photo=0,size=[1300,1100],marks={'openings':[]})])
            flags = facade.apply(f,ctx,solved,protected={})
            self.assertEqual(any('photos do not show' in flag['text'] for flag in flags),missing,(angle,flags))

    def test_unseen_window_five_percent_frame_margin(self):
        for principal_x, missing in [(86.01,True),(85.99,False)]:
            f = fragment()
            ctx = photos.contexts(f['building'])
            m = measurement(ctx,x=20)
            # The drawn frame's left edge projects to principal_x - 21 px.
            # A 1300 px image needs 65 px of margin.
            camera = [700,8,-50,5,0,0,0,principal_x,550]
            solved = dict(plates={},openings=[m],photos=[dict(photo=0,used=True,camera=camera)],
                          reads=[dict(photo=0,size=[1300,1100],marks={'openings':[]})])
            flags = facade.apply(f,ctx,solved,protected={})
            self.assertEqual(any('photos do not show' in flag['text'] for flag in flags),missing,flags)


if __name__ == '__main__':
    unittest.main()
