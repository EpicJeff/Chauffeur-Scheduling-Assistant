"""Invented rows through the real draft, detail, editor and publishing paths."""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
from copy import deepcopy
import unittest
import ast
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from test_twin_build_facade import FacadeReader, setup
from test_twin_build_draft import tb, ts, _house
from services import twin_facade_photos as photos, twin_details, twin_edit
from services import twin_facade_apply as apply
from test_twin_facade_apply import fragment, measurement


class RowReader(FacadeReader):
    def __init__(self, shift=0, detail=True, high=False):
        super().__init__('measure')
        self.shift, self.detail, self.high = shift, detail, high
        self.tile_calls = 0
        self.answer['pages'] = [dict(image=i,level=level,anchors=[
            dict(px=[.1,.9],at=[0,0]),dict(px=[.9,.9],at=[30,0]),dict(px=[.1,.1],at=[0,20])])
            for i,level in enumerate(('main','upper'))]
        self.answer['building']['openings'] = [dict(id=uuid4().hex, wall='main-0',
            kind='window', at=x, width=2.5, sill=6.5 if high else 3,
            head=8 if high else 7) for x in (4,10,16)]

    def __call__(self, kind, images, context, **kw):
        if kind == 'draft_tiles':
            self.tile_calls += 1
            if not self.detail or context['level'] != 'L1': return {'walls': [], 'openings': []}
            px = lambda p: twin_details.to_pixels(context['tile']['pixel_to_feet'], p)
            return dict(walls=[dict(id='front', **{'from':px([0,0]), 'to':px([30,0])},
                                   exterior=True, confidence=.99, **{'class':'solid'})],
                        openings=[dict(kind='window', centre=px([x+getattr(self,'drift',0),0]), width=getattr(self,'tile_width',2.5))
                                  for x in (4,10,16)])
        return super().__call__(kind, images, context, **kw)

    def solve(self, ctx, reads, **kw):
        wall=next(w for w in ctx['walls'] if w['level']=='main' and w['from']==[0,0] and w['to']==[30,0])
        return dict(plates={}, openings=[dict(wall=wall['id'],level='main',kind='window',
            center=[x+self.shift,0],width=2.5,sill=6.5 if self.high else 3,head=8 if self.high else 7,
            errors=dict(center=.1,width=getattr(self,'width_error',.1),sill=.1,head=.1),photos=[0,1]) for x in (4,10,16)])


def generate(reader, fresh=False):
    if fresh: setup(reader)
    with patch.object(photos,'solve',side_effect=reader.solve):
        bid=tb.start({'part':'house'},reader=reader,inline=True)
    assert tb.status(bid)['state']=='done', tb.status(bid)
    assert reader.tile_calls, 'The real tile read must run, using the invented page anchors.'
    return deepcopy(_house(ts.current()))


class WindowTests(unittest.TestCase):
    def test_detail_deletion_holds_against_the_draft(self):
        h=dict(id='invented',walls=[dict(id='w',level='L1',**{'from':[0,0],'to':[30,0]})])
        window=dict(id='deleted',wall='w',kind='window',at=16,width=2.5,sill=3,head=7,
                    src=dict(step='draft',sheet='',page=1))
        stone=dict(kind='opening',building='invented',level='L1',
                   src=dict(step='draft_tiles-1',sheet='detail-sheet',page=1),
                   geometry=tb._geometry(window,'opening',h))
        for measured in (False,True):
            incoming=[deepcopy(window)]
            if measured:
                incoming.append(dict(window,id='live',at=10,facade_place_measured=True))
            got=tb._merge_list([],incoming,'opening',h,{},dict(id='draft',kind='draft'),tombstones=[stone])
            self.assertEqual({o['id'] for o in got},{'live'} if measured else set())
        kept=dict(window,id='kept',at=16.3)
        h['openings']=[kept]  # The person removed a double and kept this one.
        got=tb._merge_list([kept],[deepcopy(window)],'opening',h,{},dict(id='draft',kind='draft'),tombstones=[stone])
        self.assertEqual([o['id'] for o in got],['kept'])
        # A neighbour the person moved here is no copy of the deleted window.
        moved=dict(window,id='moved',at=15.7,src=dict(step='draft_tiles-1',sheet='',page=1,person=True),
                   read_geometry=tb._geometry(dict(window,at=10),'opening',h))
        h['openings']=[moved]
        reads=[deepcopy(window),dict(deepcopy(window),id='own',at=10)]
        got=tb._merge_list([moved],reads,'opening',h,{},dict(id='draft',kind='draft'),tombstones=[stone])
        self.assertEqual([(o['id'],o['at']) for o in got],[('moved',15.7)])

    def test_deleted_window_stays_deleted_without_photos(self):
        r=RowReader(); r.mode='skip'; h=generate(r,True)
        last=max(h['openings'],key=lambda o:o['at'])
        self.assertTrue(last['src']['step'].startswith('draft_tiles-'))
        twin_edit.save(dict(op='delete',building='house',piece=last['id']),'tester')
        for _ in range(2):
            self.assertEqual([round(o['at'],6) for o in sorted(generate(r)['openings'],key=lambda o:o['at'])],[4,10])

    def test_other_openings_match_as_without_marks(self):
        # One measured window must not change how the rest of the house is
        # recognised: a gable window, and a door the reads name differently.
        def case(measured, step):
            h=dict(id='invented',roof=dict(sections=[dict(id='s',ridge='y',rect=[0,0,30,20],level='L1')]),
                   walls=[dict(id='w',level='L1',**{'from':[0,0],'to':[30,0]})])
            src=dict(step=step,sheet='',page=1)
            window=dict(id='window',wall='w',kind='window',at=16,width=2.5,sill=3,head=7,src=src)
            if measured: window.update(facade_place_measured=True,read_geometry={'from':[14.75,0],'to':[17.25,0]})
            h['openings']=[window,dict(id='gable',section='s',gable='front',kind='window',x=15,width=2,sill=12,head=15,src=src),
                           dict(id='door',wall='w',kind='door',at=5,width=3,sill=0,head=6.67,src=src)]
            incoming=[dict(id='n1',wall='w',kind='window',at=16,width=2.5,sill=3,head=7),
                      dict(id='n2',section='s',gable='front',kind='window',x=15,width=2,sill=12,head=15),
                      dict(id='n3',wall='w',kind='slider',at=5.4,width=3,sill=0,head=6.67)]
            for o in incoming: o['src']=dict(step='draft',sheet='',page=1)
            got=tb._merge_list(h['openings'],incoming,'opening',h,{},dict(id='draft',kind='draft'),tombstones=[])
            return sorted((o['id'],o['kind']) for o in got)
        self.assertEqual(case(False,'draft'),[('door','slider'),('gable','window'),('window','window')])
        for step in ('draft','draft_tiles-1','draft_rooms-1'):
            self.assertEqual(case(True,step),case(False,step),step)

    def test_printed_size_is_merge_only(self):
        r=RowReader()
        r.answer['building']['openings'][0]['size_tag']='2060'
        first=generate(r,True)
        second=generate(r)
        for h in (first,second):
            self.assertTrue(all('facade_printed_size' not in o for o in h['openings']))
        self.assertEqual(first['openings'],second['openings'])

    def test_wall_end_is_published(self):
        r=RowReader(-2.75); r.tile_width=2.7; r.width_error=2
        h=generate(r,True)
        self.assertEqual(len(h['openings']),3)
        o=min(h['openings'],key=lambda o:o['at'])
        self.assertAlmostEqual(o['at'],1.35)
        self.assertEqual(o['width'],2.7)

    def test_partial_size_measurements_allow_later_read(self):
        for width_ok in (False,True):
            f=fragment(); ctx=photos.contexts(f['building'])
            m=measurement(ctx)
            m['errors']['width' if not width_ok else 'head']=2
            apply.apply(f,ctx,dict(openings=[m]),protected={})
            old=f['building']['openings'][0]
            self.assertEqual(bool(old.get('facade_width_measured')),width_ok)
            self.assertEqual(bool(old.get('facade_heights_measured')),not width_ok)
            h=f['building']; h['id']='invented'
            old['src']={'step':'draft'}
            piece=dict(old,id='tile',at=8,width=3.5,sill=1,head=8,src={'step':'draft_tiles-1'})
            for k in list(piece):
                if k.startswith('facade_'): piece.pop(k)
            result=tb._merge_list([old],[piece],'opening',h,{},
                dict(id='draft_tiles-1',kind='draft_tiles'),tombstones=[])
            self.assertEqual(len(result),1)
            self.assertEqual(result[0]['width'],old['width'] if width_ok else 3.5)
            self.assertEqual((result[0]['sill'],result[0]['head']),
                             (1,8) if width_ok else (old['sill'],old['head']))

    def test_wall_end_clamp_and_fallback(self):
        for start in (0,10):  # Corner and a wall piece after a joint.
            for width in (2.7,4):
                h=dict(id='invented',walls=[dict(id='w',level='L1',**{'from':[start,0],'to':[start+10,0]})])
                old=dict(id='old',wall='w',kind='window',at=1.25,width=2.5,sill=3,head=7,
                         facade_place_measured=True,read_geometry={'from':[start+2.75,0],'to':[start+5.25,0]},src={'step':'draft'})
                piece=dict(old,id='tile',at=4,width=width,src={'step':'draft_tiles-1'})
                piece.pop('facade_place_measured'); piece.pop('read_geometry')
                got=tb._merge_list([old],[piece],'opening',h,{},dict(id='draft_tiles-1',kind='draft_tiles'),tombstones=[])
                self.assertEqual(len(got),1)
                self.assertEqual((got[0]['at'],got[0]['width']),(1.35,2.7) if width==2.7 else (1.25,2.5))

    def test_upgrade_with_editor_edits(self):
        for trial in range(10):
            r=RowReader(); r.mode='skip'; h=generate(r,True)
            row=sorted(h['openings'],key=lambda o:o['at'])
            twin_edit.save(dict(op='set',building='house',piece=row[0]['id'],field='at',value=24),'tester')
            twin_edit.save(dict(op='delete',building='house',piece=row[2]['id']),'tester')
            twin_edit.save(dict(op='add_opening',building='house',wall=row[0]['wall'],kind='window',at=28,width=1),'tester')
            before=deepcopy(_house(ts.current()))
            r.mode='measure'; r.shift=2
            second=generate(r)
            self.assertEqual({o['id'] for o in before['openings']},{o['id'] for o in second['openings']},
                             (trial,before['openings'],second['openings']))
            self.assertEqual(sorted(o['at'] for o in second['openings']),[12,24,28])
            self.assertEqual(generate(r)['openings'],second['openings'])

    def test_editor_moves_past_neighbours(self):
        for shift,target in ((0,24),(0,13),(1.5,13),(0,7)):
            for detail in (False,True):
                for skipped in (False,True):
                    with self.subTest(shift=shift,target=target,detail=detail,skipped=skipped):
                        r=RowReader(shift,detail); h=generate(r,True)
                        first=min(h['openings'],key=lambda o:o['at'])
                        twin_edit.save(dict(op='set',building='house',piece=first['id'],
                                            field='at',value=target),'tester')
                        if skipped: r.mode='skip'
                        h=generate(r)
                        self.assertEqual(sorted(o['at'] for o in h['openings']), sorted([target,10+shift,16+shift]))

    def test_window_added_at_a_neighbours_drawn_place(self):
        # Photos moved the row, so its drawn places look empty in the editor.
        # A new read of the drawings may land a little nearer to the added one.
        for shift,at,width,drift in ((2,9.25,2.5,0),(1.5,9.1,2,0),(0,7,2,0),(2,9.5,2.5,-.3)):
            with self.subTest(shift=shift,at=at,drift=drift):
                r=RowReader(shift); first=generate(r,True)
                ids={o['id']:o['at'] for o in first['openings']}
                twin_edit.save(dict(op='add_opening',building='house',wall=first['openings'][0]['wall'],
                                    kind='window',at=at,width=width),'tester')
                r.drift=drift
                for o in r.answer['building']['openings']: o['at']+=drift
                for _ in range(2):
                    got=generate(r)['openings']
                    self.assertEqual(sorted(o['at'] for o in got),sorted([*ids.values(),at]))
                    self.assertEqual({o['id']:o['at'] for o in got if o['id'] in ids},ids)

    def test_upgrade_keeps_ids_and_third_run(self):
        for high in (False,True):
            for trial in range(10):
                with self.subTest(high=high,trial=trial):
                    r=RowReader(high=high); r.mode='skip'
                    first=generate(r,True); ids={o['id'] for o in first['openings']}
                    r.mode='measure'; r.shift=2
                    second=generate(r)
                    self.assertEqual({o['id'] for o in second['openings']},ids)
                    self.assertEqual(sorted(o['at'] for o in second['openings']),[6,12,18])
                    third=generate(r)
                    self.assertEqual(second['openings'],third['openings'])

    def test_thread_default_precedes_numpy_capable_imports(self):
        # Importing main starts application integrations; inspect executable order.
        root=Path(__file__).resolve().parents[1]
        for name in ('main.py','tools/twin_live.py','tests/test_twin_facade_photos.py',
                     'tests/test_twin_facade_review_fixes.py'):
            nodes=ast.parse((root/name).read_text(encoding='utf-8')).body
            if isinstance(nodes[0],ast.Expr): nodes=nodes[1:]  # A module docstring.
            self.assertIsInstance(nodes[0],ast.Import)
            self.assertEqual(nodes[0].names[0].name,'os')
            code=compile(ast.Module(body=nodes[:2],type_ignores=[]),name,'exec')
            with patch.dict(os.environ,{},clear=True):
                exec(code,{})
                self.assertEqual(os.environ['OPENBLAS_NUM_THREADS'],'1')
            with patch.dict(os.environ,{'OPENBLAS_NUM_THREADS':'4'},clear=True):
                exec(code,{})
                self.assertEqual(os.environ['OPENBLAS_NUM_THREADS'],'4')


if __name__=='__main__': unittest.main()
