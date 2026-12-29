"""Offline gable tracing through the real build, with invented cameras and house."""
import base64
from copy import deepcopy
from contextlib import contextmanager, ExitStack
from io import BytesIO
import json
from pathlib import Path
import sys
import traceback
from unittest.mock import patch

from PIL import Image

from test_twin_build_facade import answer, cached, setup
from test_twin_build_draft import DraftReader, _house, tb, ts
from test_twin_roof_gables import pose, project
from services import twin_roof_gables as g, twin_roof_photos as rp, twin_cost as tc


class GableReader(DraftReader):
    def __init__(self, mode='measure', printed=False, surface='main'):
        draft = answer()
        b = draft['building']
        b['openings'] += [dict(id='side-window', wall='main-3', at=10, width=3,
                               sill=2, head=7, kind='window')]
        b['roof']['sections'] = [dict(id='draft-roof', rect=[0, 0, 30, 20], level='upper',
            kind='gable', ridge='y', plate=18, pitch=6, pitch_source='drawn' if printed else 'default', overhang=1)]
        if surface=='cross':
            b['roof']['sections'][0]['ridge']='x'
            b['roof']['sections'].append(dict(id='cross',rect=[9,0,21,10],level='upper',
                kind='gable',ridge='y',plate=18,pitch=8,pitch_source='default',overhang=1))
        if surface=='porch':
            b['porches']=[dict(polygon=[[9,-8],[21,-8],[21,0],[9,0]],floor=.5,
                columns=[dict(at=[10,-7],size=.5),dict(at=[20,-7],size=.5)])]
            b['roof']['sections'].append(dict(id='porch',rect=[9,-8,21,0],level='main',
                kind='gable',ridge='y',plate=9,pitch=8,pitch_source='default',overhang=1))
        if surface=='wing':
            outline = [[10,0],[20,0],[20,20],[10,20]]
            b['levels'][1]['outline']=outline
            for i,wall in enumerate(w for w in b['walls'] if w['level']=='upper'):
                wall.update({'from':outline[i],'to':outline[(i+1)%4]})
            b['roof']['sections'][0].update(level='main',plate=9)
        if surface=='hip':
            b['roof']['sections'][0].update(kind='hip',ends={'y0':'hip','y1':'hip'})
        super().__init__(answer=draft)
        self.mode, self.trace_calls, self.surface = mode, 0, surface
        self.cam = pose(x=-30, target=(15, 0, 21))
        world = [[15,-1,30.5],[0,-1,18],[30,-1,18]] if surface in ('main','hip') else (
                [[15,-1,21],[9,-1,18],[21,-1,18]] if surface=='cross' else
                [[15,-1,12.75],[0,-1,9],[30,-1,9]] if surface=='wing' else
                [[15,-9,12],[9,-9,9],[21,-9,9]])
        self.points = project(self.cam, world)
        self.trace_context = None

    def __call__(self, kind, images, context, *, run, step):
        if kind == 'heights':
            return {'photos': []}
        if kind == 'photo_map':
            return {'from_side': 'front-left', 'blocks': [dict(id=b['id'], sides=['front','left'])
                                                         for b in context['blocks']]}
        if kind in ('facade_measure', 'porch_measure'):
            return {'skipped': True}
        if kind == 'roof_observe':
            if self.surface=='hip':
                return {'blocks':{b['id']:{'sides':{'front':{'kind':'slope'},'rear':{'kind':'slope'},
                    'left':{'kind':'slope'},'right':{'kind':'slope'}}} for b in context['blocks']}}
            if self.surface=='cross':
                return {'blocks':{b['id']:{'sides':{'front':{'kind':'dormer','centre':15,'width':12},
                    'rear':{'kind':'slope'},'left':{'kind':'gable_end'},'right':{'kind':'gable_end'}}}
                    for b in context['blocks']}}
            return {'blocks': {b['id']: {'sides': {'front': {'kind':'gable_end'},
                'rear': {'kind':'gable_end'}, 'left': {'kind':'slope'}, 'right': {'kind':'slope'}}}
                for b in context['blocks']}}
        if kind == 'roof_measure':
            p = self.points.tolist()
            ctx = rp.contexts(self.answer['building'], [])
            openings = [dict(id=o['id'], corners=project(self.cam,o['corners']).tolist()) for o in ctx['openings']]
            return {'photos': [dict(photo=0, openings=openings, roofs=[], breaks=[], **({} if self.mode=='old'
                else {'gables': [] if self.mode=='empty' else [dict(side='front', main=self.surface!='cross', peak=p[0], low=p[1:])]}))], 'unsupported': []}
        if kind == 'gable_trace':
            self.trace_calls += 1
            self.trace_context = deepcopy(context)
            if self.mode == 'fail':
                raise OSError('invented trace failure')
            if self.mode == 'cancel':
                raise tb.twin_reads.Cancelled('invented cancellation')
            if self.mode == 'checkpoint':
                self.mode = 'measure'
                raise tc.CheckpointReached(10,10)
            if self.mode == 'skip':
                return {'skipped': True}
            # Recreate the exact crop transform, then project clean marks into it.
            raw = {'photos': [{'photo':0, 'gables':[dict(side='front',main=True,
                    peak=self.points[0].tolist(),low=self.points[1:].tolist())]}]}
            crops = g.find_crops([self.images[0]], raw)
            out = []
            for i,c in enumerate(crops):
                def xy(p):
                    return [float((p[j]-c['box'][j])*c['scale']) for j in (0,1)]
                peak, left, right = self.points
                out.append(dict(crop=i, sure=True, peak=xy(peak),
                    left=[xy(peak+(left-peak)*t) for t in (.06,.48,.9)],
                    right=[xy(peak+(right-peak)*t) for t in (.06,.48,.9)]))
            return {'gables': out}
        return super().__call__(kind,images,context,run=run,step=step)


def build(mode='measure', printed=False, surface='main'):
    reader = GableReader(mode,printed,surface)
    setup(reader,0)
    buf = BytesIO()
    Image.new('RGB',(2000,1300),'#607080').save(buf,'JPEG')
    sid = ts.save_source('photo','invented-gable.jpg',buf.getvalue(),part='house')
    reader.images = ts.source_images(sid)
    bid = tb.start({'part':'house'},reader=reader,inline=True)
    assert tb.status(bid)['state'] == ('checkpoint' if mode=='checkpoint' else 'done'), tb.status(bid)
    return reader,bid


def pitch():
    roofs = _house(ts.current())['roof']['sections']
    assert len(roofs)==1, roofs
    return roofs[0]['pitch']


def test_measured_pitch_and_resume_cache():
    reader,bid = build()
    assert pitch()==10, (pitch(),cached(bid)['roof_blocks'].get('gable_measurements'))
    progress = cached(bid)['roof_blocks']
    assert progress['gable_contract']==g.GABLE_CONTRACT
    assert progress['gable_read']['crops'] and 'image' not in progress['gable_read']['crops'][0]
    before = deepcopy(_house(ts.current())['roof'])
    state = tb._BUILDS[bid]
    step = next(s for s in state['steps'] if s['kind']=='draft')
    with patch.object(tb,'_live',return_value=True):
        replay = tb._read_roof_blocks(state,step,reader,tb._WORKERS[bid]['ticket'],cached(bid))
    assert reader.trace_calls==1 and replay['fragment']['building']['roof']['sections'][0]['pitch']==10
    assert _house(ts.current())['roof']==before
    bid = tb.start({'part':'house'},reader=reader,inline=True)
    assert tb.status(bid)['state']=='done' and pitch()==10


def test_printed_pitch_failure_skip_and_old_read():
    reader,bid = build(printed=True)
    assert pitch()==6
    assert any('drawings' in f['text'] for f in cached(bid)['roof_blocks']['flags'])
    for mode in ('old','skip','fail'):
        reader,bid = build(mode)
        assert pitch()==8,(mode,pitch(),cached(bid)['roof_blocks'].get('gable_measurements'))
        assert reader.trace_calls==(0 if mode=='old' else 1)
        if mode=='fail':
            assert cached(bid)['gable_measure_pending']
            reader.mode = 'measure'
            state = tb._BUILDS[bid]
            step = next(s for s in state['steps'] if s['kind']=='draft')
            with patch.object(tb,'_live',return_value=True):
                result = tb._obtain(state,step,reader,tb._WORKERS[bid]['ticket'])
            assert not result.get('gable_measure_pending') and reader.trace_calls==2


def test_checkpoint_reuses_roof_read():
    reader,bid = build('checkpoint')
    assert cached(bid)['roof_blocks']['roof_read']
    tb.resume(bid,reader=reader,inline=True)
    assert tb.status(bid)['state']=='done' and pitch()==10


def test_camera_photo_positions_and_individual_failures():
    p0,p2 = pose(x=0).tolist(),pose(x=-30).tolist()
    progress = {'facade_solve':{'photos':[dict(photo=0,used=True,camera=p0),
        dict(photo=2,used=True,camera=p2)]}, 'roof_read': {'indices':[2,1,0],
        'sizes':[[2000,1300]]*3,'reply':{'fragment':{'photos':[
            {'photo':1,'openings':[{'id':'opening','corners':[]}]}]}}},
        'porch_opening_marks':{'1':[{'id':'porch'}]}}
    with patch.object(rp,'_roof_camera',side_effect=ValueError('invented bad camera')) as solve:
        cameras = tb._gable_cameras(progress,{'openings':[],'ground':0})
    assert cameras[0]['params']==p2 and cameras[2]['params']==p0 and 1 not in cameras
    assert solve.call_args.args[1]==[{'id':'porch'}]
    assert solve.call_args.args[2]==[{'id':'opening','corners':[]}]


def test_old_and_empty_gables_are_identical():
    _,bid = build('old')
    old = cached(bid)['fragment']['building']['roof']
    reader,bid = build('empty')
    assert cached(bid)['fragment']['building']['roof']==old
    assert reader.trace_calls==0


def test_measuring_failure_retries_without_read_and_cancel_propagates():
    with patch.object(g,'measure',side_effect=RuntimeError('invented measuring failure')):
        reader,bid = build()
    assert cached(bid)['gable_measure_pending'] and pitch()==8
    state = tb._BUILDS[bid]
    step = next(s for s in state['steps'] if s['kind']=='draft')
    with patch.object(tb,'_live',return_value=True):
        result = tb._obtain(state,step,reader,tb._WORKERS[bid]['ticket'])
    assert reader.trace_calls==1 and not result.get('gable_measure_pending')
    result['roof_blocks'].pop('gable_contract')
    reader.mode='cancel'
    try:
        with patch.object(tb,'_live',return_value=True):
            tb._read_roof_blocks(state,step,reader,tb._WORKERS[bid]['ticket'],result)
    except tb.twin_reads.Cancelled:
        pass
    else:
        raise AssertionError('Cancelled must pass through')


def test_cross_and_porch_pitches_reach_finished_house():
    for surface in ('cross','porch'):
        reader,bid = build(surface=surface)
        roofs = _house(ts.current())['roof']['sections']
        measured = [s for s in roofs if s['pitch_source']=='photos' and s['pitch']==6]
        assert len(measured)==1,(surface,roofs,cached(bid)['roof_blocks'].get('gable_measurements'))
        assert measured[0]['rect'][0]==9
        before = [(s['rect'],s['pitch']) for s in roofs]
        bid = tb.start({'part':'house'},reader=reader,inline=True)
        assert tb.status(bid)['state']=='done'
        assert [(s['rect'],s['pitch']) for s in _house(ts.current())['roof']['sections']]==before


def test_person_edit_and_choice_survive_two_generates():
    from services import twin_edit
    for hand in ('edit','choice'):
        reader,bid = build()
        roof = _house(ts.current())['roof']['sections'][0]
        if hand=='edit':
            twin_edit.save({'op':'set','building':'house','piece':roof['id'], 'field':'pitch','value':7},'tester')
        else:
            plan = ts.current()
            house = _house(plan)
            house['roof']['choices']=[dict(rect=deepcopy(roof['block']),pitch=7,src={'person':True})]
            ts.push_round(plan,'edit','Invented roof choice')
        for _ in range(2):
            bid = tb.start({'part':'house'},reader=reader,inline=True)
            assert tb.status(bid)['state']=='done' and pitch()==7,(hand,_house(ts.current())['roof'])


def test_hip_ends_and_upstairs_clearance_in_build():
    for printed in (False,True):
        _,bid=build(printed=printed,surface='hip')
        roof=_house(ts.current())['roof']['sections'][0]
        assert roof['kind']==('hip' if printed else 'gable'),roof
        assert roof.get('ends',{}).get('y0',roof['kind'])==('hip' if printed else 'gable'),roof
    _,bid=build(surface='wing')
    roofs = _house(ts.current())['roof']['sections']
    assert len(roofs)==1 and roofs[0]['pitch']==8,(roofs,cached(bid)['roof_blocks'])
    assert any('upstairs' in f['text'] for f in cached(bid)['roof_blocks']['flags']),cached(bid)['roof_blocks']['flags']


@contextmanager
def span_build(*, mode='measure', guard=None, measurements='neutral', ground_sources=None, whole=False,
               raised=0, depth=20, short=0, cross=False, ridge='y', own=False):
    """Real generation with invented block partitions and calibrated camera."""
    reader = GableReader(mode)
    reader.answer['building']['roof']['sections'] = []
    blocks = [dict(id='a', rect=[0, 0, 15, 20], level='L2', storey='upper', plate=18),
              dict(id='b', rect=[15, 0, 30, 20], level='L2', storey='upper', plate=18)]
    if ground_sources:
        for block in blocks:
            block.update(level='L1', storey='lower', plate=9)
        reader.points = project(reader.cam, [[15,-1,21.5],[0,-1,9],[30,-1,9]])
        reader.answer['building']['roof']['sections'] = [dict(id='own-'+b['id'], rect=[*b['rect'][:3], depth],
            level='main', plate=9+raised, kind='gable', ridge='y', pitch=pitch, pitch_source=source, overhang=1)
            for b, pitch, source in zip(blocks, (6,9), ground_sources)]
        if whole:
            reader.answer['building']['roof']['sections'] = [dict(id='whole', rect=[short,short,30-short,20-short],
                level='main', plate=9, kind='gable', ridge=ridge, pitch=10, pitch_source='drawn', overhang=1)]
            if own:
                reader.answer['building']['roof']['sections'].append(dict(id='own-b', rect=[15,0,30,20],
                    level='main', plate=9, kind='gable', ridge='y', pitch=6, pitch_source='drawn', overhang=1))
            if cross:
                reader.answer['building']['roof']['sections'].append(dict(id='cross', rect=[0,4,15,16],
                    level='main', plate=9, kind='gable', ridge='x', pitch=9, pitch_source='drawn', overhang=1))
    if guard == 'clearance':
        blocks[0].update(level='L1', storey='lower', plate=9)
        reader.points = project(reader.cam, [[15,-1,21.5],[0,-1,9],[30,-1,9]])
    if guard == 'upper-drawing':
        reader.answer['building']['roof']['sections'] = [dict(id='drawn-upper',
            rect=blocks[0]['rect'], level='upper', plate=18, kind='gable', ridge='y', pitch=8, overhang=1,
            pitch_source='drawn')]
    setup(reader, 0)
    buf = BytesIO()
    Image.new('RGB', (2000,1300), '#607080').save(buf, 'JPEG')
    sid = ts.save_source('photo', 'invented-span.jpg', buf.getvalue(), part='house')
    reader.images = ts.source_images(sid)
    if measurements == 'neutral':
        measurements = dict(blocks={}, flags=[], merges=[], contrary_spans=[],
                            breaks=[['a','b']] if guard == 'break' else [])
    before = deepcopy(measurements)
    with ExitStack() as stack:
        stack.enter_context(patch.object(tb.twin_blocks, 'blocks', side_effect=lambda _: deepcopy(blocks)))
        stack.enter_context(patch.object(tb, '_gable_cameras', return_value={0:g.camera(
            {'used':True,'camera':reader.cam.tolist()})}))
        stack.enter_context(patch.object(rp, 'recommendations', return_value=(measurements, [])))
        bid = tb.start({'part':'house'}, reader=reader, inline=True)
        assert tb.status(bid)['state']=='done', tb.status(bid)
        if guard in ('edit', 'choice'):
            plan = ts.current()
            house = _house(plan)
            house['roof']['sections'] = []
            owned = dict(rect=blocks[0]['rect'], kind='gable', ridge='y', pitch=7, plate=18,
                         overhang=1, src={'person': True})
            if guard == 'choice':
                # A stored choice always belongs to a roof section on that block.
                house['roof']['sections'] = [dict(owned, id='read-roof', level='L2', pitch=10,
                    block=blocks[0]['rect'], pitch_source='default', src={'step': 'roof_blocks'})]
                house['roof']['choices'] = [owned]
            else:
                house['roof']['sections'] = [dict(owned, id='hand-roof', level='L2',
                                                   block=blocks[0]['rect'], pitch_source='person')]
            ts.push_round(plan, 'edit', 'Invented roof ownership')
            bid = tb.start({'part':'house'}, reader=reader, inline=True)
            assert tb.status(bid)['state']=='done', tb.status(bid)
        assert measurements == before
        yield reader, bid


def test_proven_span_reaches_house_and_repeats():
    with span_build() as (reader, bid):
        roof = _house(ts.current())['roof']['sections']
        assert len(roof)==1 and roof[0]['rect']==[0,0,30,20] and roof[0]['pitch']==10, (
            roof, cached(bid)['roof_blocks'])
        assert roof[0]['pitch_source']=='photos'
        before = deepcopy(_house(ts.current()))
        bid = tb.start({'part':'house'}, reader=reader, inline=True)
        assert tb.status(bid)['state']=='done'
        assert _house(ts.current())==before


def test_proven_span_without_any_measurements():
    for empty in ({}, None):
        with span_build(measurements=empty) as (_, bid):
            roofs = _house(ts.current())['roof']['sections']
            assert len(roofs)==1 and roofs[0]['pitch']==10, (roofs,cached(bid)['roof_blocks'])


def test_proven_span_respects_existing_guards():
    for guard in ('clearance', 'edit', 'choice', 'upper-drawing', 'break'):
        with span_build(guard=guard) as (_, bid):
            roofs = _house(ts.current())['roof']['sections']
            assert not any(s['rect']==[0,0,30,20] for s in roofs), (guard,roofs,cached(bid)['roof_blocks'])
            assert not any('could not measure it' in f['text'] for f in cached(bid)['roof_blocks']['flags'])


def test_no_gables_span_build_unchanged():
    roofs = []
    for mode in ('old','empty','skip'):
        with span_build(mode=mode) as (_, bid):
            roofs.append(cached(bid)['fragment']['building']['roof'])
    assert roofs[0]==roofs[1]==roofs[2]


def test_ground_floor_proven_spans_respect_printed_roofs():
    for sources, expected in ((('drawn','drawn'), [6,9]), (('elevation','elevation'), [6,9]),
                              (('default','drawn'), [8,9])):
        with span_build(ground_sources=sources) as (_, bid):
            roofs = sorted(_house(ts.current())['roof']['sections'], key=lambda s:s['rect'][0])
            assert [s['pitch'] for s in roofs] == expected, (sources, roofs, cached(bid)['roof_blocks'])
            assert [s['rect'] for s in roofs] == [[0,0,15,20],[15,0,30,20]]
    with span_build(ground_sources=('default','default'), whole=True, own=True) as (_, bid):
        roofs = _house(ts.current())['roof']['sections']
        assert sorted(s['pitch'] for s in roofs)==[6,10], roofs
    for whole, short, cross, ridge in ((False,0,False,'y'), (True,0,False,'y'), (True,.5,False,'y'), (True,1,False,'y'),
                                       (True,0,True,'y'), (True,0,False,'x'), (True,.5,False,'x')):
        with span_build(ground_sources=('default','default'), whole=whole, short=short, cross=cross, ridge=ridge) as (_, bid):
            roofs = _house(ts.current())['roof']['sections']
            assert len(roofs)==1 and roofs[0]['rect']==[0,0,30,20] and roofs[0]['pitch']==10, roofs
            assert roofs[0]['pitch_source'] == ('drawn' if whole else 'photos'), roofs


def test_printed_ground_roofs_off_the_walls_or_partly_covering_stay_apart():
    for raised, depth in ((1.2,20), (2.5,20), (0,15)):
        with span_build(ground_sources=('drawn','drawn'), raised=raised, depth=depth) as (_, bid):
            roofs = sorted(_house(ts.current())['roof']['sections'], key=lambda s:s['rect'][0])
            assert [s['pitch'] for s in roofs]==[6,9], (raised,depth,roofs,cached(bid)['roof_blocks'])


def test_only_a_newly_covered_window_refuses_a_slope():
    section = dict(kind='gable', ridge='y', rect=[0,0,30,20], plate=9, overhang=1, pitch=8)
    wing = dict(id='u', rect=[10,0,20,20], level='up', storey='upper', plate=18)
    house = {'walls':[dict(id='side',level='up',exterior=True,**{'from':[10,20],'to':[10,0]})],
             'openings':[dict(id='w',wall='side',at=10,width=3,sill=3,head=7)]}
    above = tb.twin_wing_roofs.opening_above
    floors = {'up':10}
    clear, covered, lower = {**section,'pitch':12}, {**section,'pitch':9}, section
    assert above(lower,wing,house,floors) and above(covered,wing,house,floors) and not above(clear,wing,house,floors)
    assert above(lower,wing,house,floors,before=clear)
    assert not above(lower,wing,house,floors,before=covered) and not above(covered,wing,house,floors,before=lower)
    # A gable end over that wall never covered the window, whatever its slope.
    assert above(lower,wing,house,floors,before={**section,'ridge':'x','ends':{'x0':'gable','x1':'gable'}})
    assert above(lower,wing,house,floors,before={'kind':'flat','plate':9,'rect':[0,0,30,20],'pitch':0})


def test_gable_lines_on_cross_and_porch_roofs_and_refused_slopes():
    original, middle, unsure = g.measure, 'I used the middle', 'too uncertain'
    def change(refuse):
        def measured(*args, **kwargs):
            out = original(*args, **kwargs)
            out['flags'] = [dict(section=k, text='The photo measurement is too uncertain.' if refuse else
                'Two photos show different slopes here. I used the middle. Check this roof.') for k in out['pitches']]
            if refuse:
                out['pitches'] = {}
            return out
        return measured
    # The drawing's own slope for a porch roof: said once, on the nearest roof, and as a line about the porch.
    reader = GableReader(surface='porch')
    reader.answer['building']['roof']['sections'][-1].update(pitch=9, pitch_source='drawn')
    setup(reader,0)
    buf = BytesIO(); Image.new('RGB',(2000,1300),'#607080').save(buf,'JPEG')
    reader.images = ts.source_images(ts.save_source('photo','invented-porch.jpg',buf.getvalue(),part='house'))
    # The first block only meets the porch at a corner; the second one carries it.
    blocks = [dict(id='corner',rect=[0,0,9,20],level='L2',storey='upper',plate=18),
              dict(id='carrier',rect=[9,0,30,20],level='L2',storey='upper',plate=18)]
    for _ in range(2):
        with patch.object(tb.twin_blocks,'blocks',side_effect=lambda _: deepcopy(blocks)):
            bid = tb.start({'part':'house'},reader=reader,inline=True)
        assert all(f['block']=='carrier' for f in cached(bid)['roof_blocks']['flags']
                   if 'lower roof beside' in f['text']), cached(bid)['roof_blocks']['flags']
        lines = [f['text'] for f in cached(bid)['roof_blocks']['flags']]
        assert sum(line.count('the drawings give 9:12') for line in lines)==1, lines
        assert any('For the lower roof beside this one: the photos show' in line for line in lines), lines
    for surface, printed, refuse, text in (('cross',True,False,middle), ('cross',True,True,unsure),
                                           ('porch',False,False,middle), ('porch',False,True,unsure), ('wing',False,False,None)):
        with patch.object(g,'measure',side_effect=change(refuse)):
            _,bid = build(surface=surface, printed=printed)
        lines = [f['text'] for f in cached(bid)['roof_blocks']['flags']]
        if text:
            assert sum(line.count(text) for line in lines)==1, (surface,refuse,lines)
            assert (surface=='porch') == any('lower roof beside this one' in line for line in lines), lines
        else:
            assert any('kept the earlier roof' in line for line in lines) and not any(middle in line for line in lines), lines


def test_measured_slope_preserves_window_in_finished_house():
    for head, pitch in ((7,12), (4,8)):
        reader = GableReader(surface='wing')
        b = reader.answer['building']
        b['roof']['sections'][0].update(pitch=12, pitch_source='photos')
        side = next(w for w in b['walls'] if w['level']=='upper' and w['from'][0]==w['to'][0]==10)
        b['openings'].append(dict(id='upstairs', wall=side['id'], at=10, width=3, sill=3, head=head, kind='window'))
        reader.points = project(reader.cam, [[15,-1,19],[0,-1,9],[30,-1,9]])
        setup(reader,0)
        buf = BytesIO(); Image.new('RGB',(2000,1300)).save(buf,'JPEG')
        sid = ts.save_source('photo','invented-window.jpg',buf.getvalue(),part='house')
        reader.images = ts.source_images(sid)
        bid = tb.start({'part':'house'},reader=reader,inline=True)
        assert tb.status(bid)['state']=='done'
        roofs = _house(ts.current())['roof']['sections']
        assert len(roofs)==1 and roofs[0]['pitch']==pitch, (roofs,cached(bid)['roof_blocks'])
        flags = cached(bid)['roof_blocks']['flags']
        assert any('windows' in f['text'] and 'kept the earlier roof' in f['text'] for f in flags) == (head==7), flags


def test_refused_gable_flags_skip_choices_prints_and_ridge_heights():
    original_measure = g.measure
    def refuse(*args, **kwargs):
        out = original_measure(*args, **kwargs)
        out['flags'] = [dict(section=key, text='The photo measurement is too uncertain.') for key in out['pitches']]
        out['pitches'] = {}
        return out
    def ridge_height(context, *args, **kwargs):
        return ({'blocks':{context['blocks'][0]['id']:dict(height=30.5,error=.3,pitch=10,
                    pitch_error=.3,ridge='y',ends={},photos=[0])},
                 'flags':[],'merges':[],'contrary_spans':[],'breaks':[]}, [])
    for case in ('default','drawn','elevation','person','choice','height'):
        reader,bid = build(printed=case=='drawn')
        if case=='elevation':
            reader.answer['building']['roof']['sections'][0]['pitch_source']='elevation'
        if case in ('person','choice'):
            plan = ts.current(); house = _house(plan); roof = house['roof']['sections'][0]
            if case=='person':
                roof.update(pitch=7, pitch_source='person', src={'person':True})
            else:
                house['roof']['choices']=[dict(rect=deepcopy(roof['block']),pitch=7,src={'person':True})]
            ts.push_round(plan,'edit','Invented roof choice')
        with ExitStack() as stack:
            stack.enter_context(patch.object(g,'measure',side_effect=refuse))
            if case=='height':
                stack.enter_context(patch.object(rp,'recommendations',side_effect=ridge_height))
            bid = tb.start({'part':'house'},reader=reader,inline=True)
        flags = cached(bid)['roof_blocks']['flags']
        assert any('too uncertain' in f['text'] for f in flags) == (case=='default'), (case,flags,cached(bid)['roof_blocks'])


def test_accepted_gable_warning_reaches_one_build_flag():
    original = g.measure
    text = 'Two photos show different slopes here. I used the middle. Check this roof.'
    def disagree(*args, **kwargs):
        out = original(*args, **kwargs)
        out['flags'].extend(dict(section=key,text=text) for key in out['pitches'])
        return out
    with patch.object(g,'measure',side_effect=disagree):
        _,bid = build()
    flags = cached(bid)['roof_blocks']['flags']
    assert len(flags)==1 and flags[0]['text'].count(text)==1, flags


def test_observation_read_does_not_invent_missing_blocks():
    blocks = [dict(id=key,rect=[i*15,0,(i+1)*15,20],level='L1',storey='lower',plate=9)
              for i,key in enumerate(('a','b'))]
    parsed, problems = tb._roof_observations({'blocks':{'a':{'sides':{'front':{'kind':'slope'}}}}},
                                            {'blocks':blocks})
    assert not problems and set(parsed['blocks'])=={'a'}, (parsed,problems)


def test_camera_filter_and_empty_build():
    original = g.find_crops
    def crops(photos, fragment, usable=None):
        if usable is None:
            return original(photos, fragment)
        # A second invented view has no camera and must never reach the read.
        photos = [*photos, photos[0]]
        fragment = deepcopy(fragment)
        fragment['photos'].append({**deepcopy(fragment['photos'][0]), 'photo':1})
        found = original(photos, fragment, usable=usable)
        assert all(c['photo']==0 for c in found)
        return found
    with patch.object(g, 'find_crops', side_effect=crops):
        reader, bid = build()
    assert reader.trace_calls==1 and pitch()==10
    with patch.object(tb, '_gable_cameras', return_value={}):
        reader, bid = build()
    assert reader.trace_calls==0 and pitch()==8
    assert cached(bid)['roof_blocks']['gable_contract']==g.GABLE_CONTRACT
    with patch.object(tb, '_gable_cameras', side_effect=ValueError('invented camera error')):
        reader, bid = build()
    assert reader.trace_calls==1


def test_failed_photo_read_keeps_every_gable_for_the_resume():
    original = GableReader.__call__
    cameras = tb._gable_cameras
    for kind_failing, pending in (('facade_measure','facade_measure_pending'), ('porch_measure','porch_measure_pending')):
        failing, asked = [True], []
        def read(self, kind, images, context, **kwargs):
            if kind == kind_failing and failing[0]:
                raise OSError('invented photo read failure')
            return original(self,kind,images,context,**kwargs)
        def solve(progress, geometry):
            return {} if failing[0] else cameras(progress, geometry)
        def porches(geometry, prompt=tb.twin_porch_photos.prompt_context):
            # This invented house has no porch to read, so the porch step itself fails.
            # It asks first; the roof step uses the same helper afterwards.
            asked.append(1)
            if kind_failing == 'porch_measure' and len(asked) == 1:
                raise OSError('invented porch failure')
            return prompt(geometry)
        with patch.object(GableReader,'__call__',read), patch.object(tb,'_gable_cameras',side_effect=solve), \
             patch.object(tb.twin_porch_photos,'prompt_context',side_effect=porches):
            reader,bid = build()
            result = cached(bid)
            assert result[pending] and reader.trace_calls==1, (pending, reader.trace_calls)
            assert not result['roof_blocks'].get('gable_measurements',{}).get('pitches')
            failing[0] = False
            state = tb._BUILDS[bid]
            step = next(s for s in state['steps'] if s['kind']=='draft')
            with patch.object(tb,'_live',return_value=True):
                result = tb._obtain(state,step,reader,tb._WORKERS[bid]['ticket'])
            assert not result.get(pending) and reader.trace_calls==1, 'the resume measures the saved trace for free'
            assert [v['pitch'] for v in result['roof_blocks']['gable_measurements']['pitches'].values()]==[10]


TESTS = (test_camera_filter_and_empty_build, test_failed_photo_read_keeps_every_gable_for_the_resume, test_observation_read_does_not_invent_missing_blocks,
         test_ground_floor_proven_spans_respect_printed_roofs,
         test_printed_ground_roofs_off_the_walls_or_partly_covering_stay_apart,
         test_only_a_newly_covered_window_refuses_a_slope, test_gable_lines_on_cross_and_porch_roofs_and_refused_slopes,
         test_measured_slope_preserves_window_in_finished_house,
         test_refused_gable_flags_skip_choices_prints_and_ridge_heights, test_accepted_gable_warning_reaches_one_build_flag,
         test_proven_span_reaches_house_and_repeats, test_proven_span_without_any_measurements,
         test_proven_span_respects_existing_guards, test_no_gables_span_build_unchanged,
         test_measured_pitch_and_resume_cache, test_printed_pitch_failure_skip_and_old_read,
         test_checkpoint_reuses_roof_read, test_camera_photo_positions_and_individual_failures,
         test_old_and_empty_gables_are_identical, test_measuring_failure_retries_without_read_and_cancel_propagates,
         test_cross_and_porch_pitches_reach_finished_house, test_person_edit_and_choice_survive_two_generates,
         test_hip_ends_and_upstairs_clearance_in_build)

if __name__=='__main__':
    failures = []
    for test in TESTS:
        try:
            test()
            print('ok',test.__name__)
        except Exception:
            failures.append(test.__name__)
            traceback.print_exc()
    print(f'{len(TESTS)-len(failures)}/{len(TESTS)} passed')
    sys.exit(bool(failures))
