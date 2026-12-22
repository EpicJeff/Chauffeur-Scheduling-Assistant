"""Offline build coverage for drawing and photo roof evidence."""
import copy
import os
import tempfile
import unittest

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_twin_roof_forms_')

import test_twin_build as engine
from test_twin_build import _accept_all, _jpeg, _pdf, draft_answer
from services import twin_build, twin_roof_derive, twin_store


class RoofReader:
    def __init__(self, section, observation, map_photo):
        self.draft = draft_answer([[.2, .1], [.4, .1], [.4, .4], [.2, .4]])
        outline = self.draft['building']['levels'][0]['outline']
        self.rect = [0, 0, max(x for x, _ in outline), max(y for _, y in outline)]
        if section is not None:
            self.draft['building']['roof']['sections'] = [
                dict(id='roof', rect=self.rect, plate=9, overhang=1, **section)]
        self.observation = observation
        self.map_photo = map_photo
        self.calls = []

    def __call__(self, kind, images, context, *, run, step):
        self.calls.append((kind, len(images)))
        if kind == 'draft':
            return copy.deepcopy(self.draft)
        if kind == 'outline':
            return {'error': 'No preview in this test.'}
        if kind == 'draft_rooms':
            return {'rooms': [], 'walls': []}
        if kind == 'photo_map':
            if not self.map_photo:
                return {'from_side': 'none', 'blocks': []}
            return {'from_side': 'front', 'blocks': [{'id': 'A', 'sides': ['front']}]}
        if kind == 'roof_observe':
            return {'blocks': {'A': copy.deepcopy(self.observation)}}
        if kind == 'finishes':
            return {'materials': {}}
        raise AssertionError(kind)


class RoofFormsTest(unittest.TestCase):
    def test_gable_reattachment_preserves_the_drawn_sill_elevation(self):
        old = dict(id='old', rect=[0, 0, 24, 16], plate=10, ridge='x', kind='gable', pitch=8)
        new = dict(old, id='new', plate=9)
        opening = dict(id='window', kind='window', section='old', gable='front',
                       y=8, width=3, sill=2, head=5)
        twin_build._remap_roof_attachments([opening], [], [old], [new])
        self.assertEqual((opening['section'], opening['sill'], opening['head']), ('new', 3, 6))

    def build(self, section, observation=None, *, roof_page=True, map_photo=True):
        engine._fresh()
        source = twin_store.save_source('drawing', 'test.pdf', _pdf(2 if roof_page else 1))
        roles = [dict(source=source, page=1, role='floor', level='Main', box=None, building='house')]
        if roof_page:
            roles.append(dict(source=source, page=2, role='roof', level=None, box=None, building='house'))
        twin_store.set_page_roles(roles)
        if observation is not None:
            twin_store.save_source('photo', 'test.jpg', _jpeg(), part='house')
        reader = RoofReader(section, observation, map_photo)
        build = twin_build.start({'part': 'house'}, reader=reader, inline=True)
        status = _accept_all(build)
        self.assertEqual(status['state'], 'done', status)
        sections = twin_store.current()['buildings'][0]['roof']['sections']
        self.assertEqual(len(sections), 1, sections)
        self.assertEqual(sections[0]['state'], 'settled', sections)
        return sections[0], reader.calls

    def test_drawings_keep_hip_shed_and_mixed_end(self):
        cases = [
            (dict(kind='hip', ridge='x', ends={'x0': 'hip', 'x1': 'hip'}, pitch=4, pitch_source='drawn'),
             'hip', {}, 4),
            (dict(kind='shed', low_side='y0', pitch=2, pitch_source='drawn'), 'shed', {}, 2),
            (dict(kind='gable', ridge='y', gable_ends=['y0'], pitch=5, pitch_source='drawn'),
             'gable', {'y0': 'gable', 'y1': 'hip'}, 5),
        ]
        for section, kind, ends, pitch in cases:
            with self.subTest(section=section):
                roof, calls = self.build(section)
                self.assertEqual((roof['kind'], roof.get('ends', {}), roof['pitch'], roof['pitch_source']),
                                 (kind, ends, pitch, 'drawn'))
                if kind == 'shed':
                    self.assertEqual(roof['low_side'], 'y0')
                self.assertFalse(any(k in ('photo_map', 'roof_observe') for k, _ in calls), calls)

    def test_photos_confirm_end_and_only_replace_unprinted_pitch(self):
        sides = {'front': {'kind': 'gable_end', 'photo': 0},
                 'right': {'kind': 'slope', 'photo': 0}}
        section = dict(kind='hip', ridge='y', ends={'y0': 'hip', 'y1': 'hip'})
        for pitch, source, expected in [(4, 'drawn', (4, 'drawn')), (8, 'default', (6, 'photos'))]:
            with self.subTest(source=source):
                roof, calls = self.build(dict(section, pitch=pitch, pitch_source=source),
                                         dict(sides=sides, pitch=6), roof_page=False)
                self.assertEqual((roof['kind'], roof.get('ends')), ('gable', {'y0': 'gable', 'y1': 'hip'}))
                self.assertEqual((roof['pitch'], roof['pitch_source']), expected)
                self.assertIn(('roof_observe', 2), calls)

    def test_photo_can_supply_single_plane_and_default_stays_labelled(self):
        roof, _ = self.build(None, dict(sides={'front': {'kind': 'slope', 'photo': 0}},
                                        low_side='y0', pitch=2))
        self.assertEqual((roof['kind'], roof['low_side'], roof['pitch'], roof['pitch_source']),
                         ('shed', 'y0', 2, 'photos'))
        roof, _ = self.build(dict(kind='shed', low_side='x0', pitch=None, pitch_source='default'))
        self.assertEqual((roof['kind'], roof['pitch'], roof['pitch_source']), ('shed', 3, 'default'))

    def test_unrelated_photo_does_not_produce_an_observation(self):
        roof, calls = self.build(dict(kind='shed', low_side='x0', pitch=3, pitch_source='default'),
                                 dict(sides={}, pitch=12), map_photo=False)
        self.assertIn(('photo_map', 2), calls)
        self.assertFalse(any(kind == 'roof_observe' for kind, _ in calls), calls)
        self.assertEqual((roof['kind'], roof['pitch'], roof['pitch_source']), ('shed', 3, 'default'))

    def test_person_choices_work_on_a_shed_without_a_ridge(self):
        block = dict(id='A', rect=[0, 0, 24, 16], plate=9, level='L1')
        evidence = {'A': dict(kind='shed', low_side='y0', pitch=2, pitch_source='drawn')}
        for choice in (dict(pitch=4), dict(kind='gable', pitch=6)):
            with self.subTest(choice=choice):
                sections, _ = twin_roof_derive.derive_roof(
                    [block], {}, evidence, [dict(choice, rect=block['rect'])])
                self.assertEqual(sections[0]['pitch_source'], 'person')
                self.assertEqual(sections[0]['pitch'], choice['pitch'])
                if choice.get('kind') == 'gable':
                    self.assertEqual(sections[0]['ridge'], 'x')
                else:
                    self.assertEqual(sections[0]['low_side'], 'y0')


if __name__ == '__main__':
    unittest.main()
