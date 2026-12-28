"""Offline facade wiring through the actual draft build; invented house only."""
import base64
from copy import deepcopy
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from PIL import Image

from test_twin_facade_apply import fragment
from test_twin_facade_photos import render
from test_twin_build_draft import DraftReader, _drawn_house, _house, tb, ts
from services import twin_facade_photos as facade


def answer():
    f = fragment()
    b = f['building']
    b['openings'] = [dict(id='entry', wall='main-0', at=6, width=3, sill=0, head=7, kind='door'),
                     dict(id='drawn-window', wall='main-0', at=13, width=3, sill=3, head=7, kind='window')]
    b['rooms'] = []
    b['roof'] = {'sections': []}
    for w in b['walls']:
        w['thickness'] = .5
        if w['level']=='upper':
            w['height'] = 8
    b['levels'][1]['ceiling'] = 8
    return f


class FacadeReader(DraftReader):
    def __init__(self, mode='measure'):
        super().__init__(answer=answer())
        truth = deepcopy(self.answer['building'])
        truth['levels'][1]['ceiling'] = 10
        self.geometry = facade.contexts(truth)
        self.mode, self.facade_calls = mode, []
        self.checkpoint = False

    def __call__(self, kind, images, context, *, run, step):
        if kind == 'heights':
            return {'photos': []}
        if kind == 'photo_map':
            side = 'front-left' if images[-1]['b64']==self.images[0]['b64'] else 'front-right'
            return {'from_side':'none' if self.mode=='unmapped' else side,
                    'blocks':[dict(id=b['id'], sides=['front']) for b in context['blocks']]}
        if kind == 'roof_observe':
            return {'blocks':{b['id']:{'sides':{side:{'kind':kind} for side,kind in
                    [('front','gable_end'),('rear','gable_end'),('left','slope'),('right','slope')]}}
                              for b in context['blocks']}}
        if kind == 'facade_measure':
            index = context['photo']
            self.facade_calls.append(index)
            if self.mode=='checkpoint' and index==1 and not self.checkpoint:
                self.checkpoint = True
                raise tb.twin_cost.CheckpointReached(10,10)
            if self.mode=='fail' or (self.mode=='one-fail' and index==0):
                raise OSError('invented facade read failed')
            if self.mode=='skip':
                return {'skipped':True}
            self.assert_context(context, images)
            read, _ = render(self.geometry, context['side'], index, count=1)
            return read['marks']
        if kind in ('porch_measure','roof_measure'):
            return {'skipped':True}
        if kind == 'roof_check':
            return {'changes':[], 'add':[], 'remove':[], 'notes':[]}
        return super().__call__(kind,images,context,run=run,step=step)

    @staticmethod
    def assert_context(context, images):
        assert len(images)==2 and context['photo_size']==[1300,1100]
        assert context['walls'] and context['corners']
        assert all(set(w)=={'id','level','from','to'} for w in context['walls'])


def setup(reader, count=2):
    _drawn_house(photos=0)
    for index in range(count):
        buf = BytesIO()
        Image.new('RGB',(1300,1100),(index*40,90,160)).save(buf,'JPEG')
        ts.save_source('photo',f'invented-{index}.jpg',buf.getvalue(),part='house')
    reader.images = [im for src in ts.sources() if src['kind']=='photo' for im in ts.source_images(src['id'])]


def cached(bid):
    build = tb._BUILDS[bid]
    step = next(s for s in build['steps'] if s['kind']=='draft')
    return json.loads(tb._cache_path(build,step).read_text(encoding='utf-8'))


class BuildTests(unittest.TestCase):
    def build(self, mode='measure', count=2):
        reader = FacadeReader(mode)
        setup(reader,count)
        bid = tb.start({'part':'house'},reader=reader,inline=True)
        return reader,bid

    def test_draft_with_known_rooms(self):
        reader = FacadeReader()
        reader.answer['building']['rooms'] = [dict(id='living', level='main', kind='living',
            polygon=[[0,0],[30,0],[30,20],[0,20]])]
        setup(reader)
        bid = tb.start({'part':'house'},reader=reader,inline=True)
        self.assertEqual(tb.status(bid)['state'], 'done')
        self.assertEqual(_house(ts.current())['levels'][1]['ceiling'], 10)

    def test_measured_height_windows_flags_and_plate(self):
        reader,bid = self.build()
        self.assertNotIn('_facade_source', cached(bid)['fragment'])
        state = tb.status(bid)
        self.assertEqual(state['state'],'done',state)
        house = _house(ts.current())
        self.assertEqual(house['levels'][1]['ceiling'],10)
        self.assertTrue(all(w['height']==10 for w in house['walls'] if w['level']=='L2'))
        self.assertTrue(any(o['kind']=='window' for o in house['openings']),house['openings'])
        self.assertTrue(any(f.get('source')=='facade photos' and 'I added this window' in f['text'] for f in house['flags']))
        roof = [r for r in house['roof']['sections'] if r.get('level')=='L2']
        self.assertTrue(roof,(house['roof'],cached(bid)['roof_blocks'].get('derive_error')))
        self.assertTrue(all(abs(r['plate']-20.08)<.01 for r in roof),roof)
        self.assertEqual(reader.facade_calls,[0,1])

    def test_no_photos_unmapped_and_skipped(self):
        for mode,count in [('measure',0),('unmapped',2),('skip',2)]:
            with self.subTest(mode=mode):
                reader,bid = self.build(mode,count)
                self.assertEqual(tb.status(bid)['state'],'done',tb.status(bid))
                self.assertEqual(_house(ts.current())['levels'][1]['ceiling'],8)
                self.assertEqual(sum(o['kind']=='window' for o in _house(ts.current())['openings']),1)
                self.assertEqual(reader.facade_calls,[0,1] if mode=='skip' else [])

    def test_one_failure_continues_and_all_failed_can_retry(self):
        reader,bid = self.build('one-fail')
        self.assertEqual(tb.status(bid)['state'],'done',tb.status(bid))
        self.assertEqual(reader.facade_calls,[0,1])
        progress = cached(bid)['roof_blocks']
        self.assertIn('fragment',progress['facade_reads']['1'])
        self.assertTrue(any(p['used'] for p in progress['facade_solve']['photos']))
        reader,bid = self.build('fail')
        result = cached(bid)
        self.assertTrue(result['facade_measure_pending'])
        reader.mode = 'measure'
        build = tb._BUILDS[bid]
        step = next(s for s in build['steps'] if s['kind']=='draft')
        with patch.object(tb,'_live',return_value=True):
            result = tb._read_roof_blocks(build,step,reader,tb._WORKERS[bid]['ticket'],result)
        self.assertFalse(result.get('facade_measure_pending'))
        self.assertEqual(reader.facade_calls,[0,1,0,1])

    def test_cost_checkpoint_retains_completed_photo(self):
        reader,bid = self.build('checkpoint')
        self.assertEqual(tb.status(bid)['state'],'checkpoint',tb.status(bid))
        self.assertIn('0',cached(bid)['roof_blocks']['facade_reads'])
        tb.resume(bid,reader=reader,inline=True)
        self.assertEqual(tb.status(bid)['state'],'done',tb.status(bid))
        self.assertEqual(reader.facade_calls,[0,1,1])

    def test_stop_between_photos_keeps_first_read(self):
        cache = tb._cache_result
        stopped = False
        def stop_after_first(build,step,ticket,result):
            nonlocal stopped
            value = cache(build,step,ticket,result)
            if not stopped and '0' in result.get('roof_blocks',{}).get('facade_reads',{}):
                stopped = True
                tb.stop(build['id'])
            return value
        with patch.object(tb,'_cache_result',side_effect=stop_after_first):
            reader,bid = self.build()
        self.assertEqual(tb.status(bid)['state'],'stopped',tb.status(bid))
        self.assertEqual(reader.facade_calls,[0])
        tb.resume(bid,reader=reader,inline=True)
        self.assertEqual(tb.status(bid)['state'],'done',tb.status(bid))
        self.assertEqual(reader.facade_calls,[0,1])

    def test_skipped_read_leaves_exact_same_fragment(self):
        _,bid = self.build('skip')
        actual = cached(bid)['fragment']
        with patch.object(facade,'_ANGLES',{}):
            _,bid = self.build('skip')
        self.assertEqual(cached(bid)['fragment'],actual)

    def test_rebuild_and_person_openings_and_ceiling_survive(self):
        reader,bid = self.build()
        first = _house(ts.current())
        self.assertEqual(tb.status(bid)['state'],'done',tb.status(bid))
        again = tb.start({'part':'house'},reader=reader,inline=True)
        second = _house(ts.current())
        self.assertEqual(tb.status(again)['state'],'done',tb.status(again))
        geometry = lambda h: sorted((o['id'],o.get('at'),o['width'],o['sill'],o['head']) for o in h['openings'])
        self.assertEqual(geometry(first),geometry(second))
        windows = [o for o in second['openings'] if o['kind']=='window']
        self.assertGreaterEqual(len(windows),3)
        moved,resized,deleted = windows[:3]
        moved.update(at=moved['at']+.75,src={**moved['src'],'person':True})
        resized.update(width=resized['width']-.5,src={**resized['src'],'person':True})
        level = second['levels'][1]
        level.update(ceiling=11,src={**level['src'],'person':True})
        wall = next(w for w in second['walls'] if w['id']==deleted['wall'])
        stone = dict(kind='opening',building='house',level=wall['level'],src=deleted['src'],
                     geometry=tb._geometry(deleted,'opening',second),read_geometry=deleted['read_geometry'])
        second['openings'].remove(deleted)
        added = dict(moved,id='person-window',at=2,width=1,src={'person':True})
        added.pop('read_geometry',None)
        second['openings'].append(added)
        plan = ts.current()
        plan['buildings'] = [second]
        ts.push_round(plan,'edit','Invented facade hand edits')
        ts.add_tombstone(stone)
        expected = {o['id']:deepcopy(o) for o in (moved,resized,added)}
        again = tb.start({'part':'house'},reader=reader,inline=True)
        self.assertEqual(tb.status(again)['state'],'done',tb.status(again))
        house = _house(ts.current())
        self.assertEqual(house['levels'][1]['ceiling'],11)
        for oid, original in expected.items():
            actual = next(o for o in house['openings'] if o['id']==oid)
            self.assertEqual((actual['at'],actual['width'],actual['sill'],actual['head']),
                             (original['at'],original['width'],original['sill'],original['head']))
        self.assertNotIn(deleted['id'],{o['id'] for o in house['openings']})
        self.assertEqual(len(house['openings']),len(second['openings']))

    def test_old_cache_without_contract_does_not_read_again(self):
        reader,bid = self.build('skip')
        build = tb._BUILDS[bid]
        step = next(s for s in build['steps'] if s['kind']=='draft')
        result = cached(bid)
        result['roof_blocks'].pop('facade_contract',None)
        tb._cache_path(build,step).write_text(json.dumps(result),encoding='utf-8')
        calls = list(reader.facade_calls)
        self.assertEqual(tb._obtain(build,step,reader,'invented-ticket'),result)
        self.assertEqual(reader.facade_calls,calls)


if __name__=='__main__':
    unittest.main()
