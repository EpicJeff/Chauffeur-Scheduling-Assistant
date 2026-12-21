"""Offline scorer contracts, entirely invented geometry; run as a plain script."""
from copy import deepcopy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.twin_score import score, format_scorecard
from services import twin_model_bridge

ROOT = Path(__file__).resolve().parents[1]


def cli(*args, **kwargs):
    return subprocess.run(*args, cwd=ROOT, **kwargs)


def house():
    outline = [[0, 0], [30, 0], [30, 20], [20, 20], [20, 24], [0, 24]]
    walls = [dict(id=f'w{i}', level='L1', **{'from': a, 'to': b},
                  exterior=True, height=9)
             for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
    walls.append(dict(id='inside', level='L1', **{'from': [10, 0], 'to': [10, 24]},
                      exterior=False, height=9))
    return dict(schema='chauffeur.twin.plan/2', units='ft', buildings=[dict(
        id='home', kind='main_house', name='Invented', position=[4, 7], rotation=0,
        levels=[dict(id='L1', elevation=0, ceiling=9, outline=outline)], walls=walls,
        openings=[dict(id='door', wall='w0', kind='door', at=5, width=3, sill=0, head=7)],
        rooms=[dict(id='room', level='L1', polygon=[[0, 0], [10, 0], [10, 20], [0, 20]])],
        roof=dict(sections=[dict(id='roof', kind='gable', ridge='x', rect=[0, 0, 30, 24],
                                 plate=9, pitch=8, overhang=0)]),
        porches=[dict(id='porch', polygon=[[0, -5], [10, -5], [10, 0], [0, 0]],
                      floor=0, columns=[dict(id='post:1', at=[1, -4], size=.5)])],
        stairs=[dict(id='stair', level='L1', **{'from': [12, 2], 'to': [12, 14]},
                     width=3, risers=15, rise_to=9)])], site={})


def features(result, index=0):
    return result['buildings'][index]['features']


class ScorerTests(unittest.TestCase):
    def test_identical_and_pure(self):
        h = house()
        saved = deepcopy(h)
        r = score(h, h)
        self.assertTrue(r['pass'], format_scorecard(r))
        for f in features(r).values():
            self.assertEqual(f['metric'], 1, f)
            self.assertTrue(f['pass'])
        self.assertEqual(h, saved)
        self.assertEqual(score(h, h), r)

    def test_wall_miss(self):
        h, g = house(), house()
        w = g['buildings'][0]['walls'][1]
        w['from'] = [32, 0]
        w['to'] = [32, 20]
        fs = features(score(g, h))
        self.assertLess(fs['exterior_walls']['f1'], 1)
        self.assertEqual({m['side'] for m in fs['exterior_walls']['worst']}, {'hand', 'generated'})
        self.assertTrue(all(f['pass'] for k, f in fs.items() if k != 'exterior_walls'))

    def test_opening_removed(self):
        h, g = house(), house()
        g['buildings'][0]['openings'] = []
        f = features(score(g, h))['openings']
        self.assertEqual(f['recall'], 0)
        self.assertEqual(f['worst'][0]['id'], 'door')
        self.assertEqual(f['worst'][0]['position'], [5, 0])

    def test_roof_shape_and_partition(self):
        h, g = house(), house()
        g['buildings'][0]['roof']['sections'][0]['kind'] = 'hip'
        self.assertFalse(features(score(g, h))['roofs']['pass'])
        g = house()
        roof = g['buildings'][0]['roof']['sections'][0]
        roof['rect'][2] = 15
        other = deepcopy(roof)
        other.update(id='right', rect=[15, 0, 30, 24])
        g['buildings'][0]['roof']['sections'].append(other)
        self.assertEqual(features(score(g, h))['roofs']['metric'], 1)

    def test_placement(self):
        h, g = house(), house()
        g['buildings'][0]['position'][0] += 5
        fs = features(score(g, h))
        self.assertFalse(fs['placement']['pass'])
        self.assertTrue(all(f['pass'] for k, f in fs.items() if k != 'placement'))
        g['buildings'][0]['rotation'] = 90
        r = score(g, h)
        self.assertEqual(r['buildings'][0]['fit']['rotation'], 90)
        self.assertTrue(all(f['pass'] for k, f in features(r).items() if k != 'placement'))

    def test_ghosts_and_unpaired(self):
        h, g = house(), house()
        for name in ('walls', 'openings', 'rooms', 'porches', 'stairs'):
            p = deepcopy(g['buildings'][0][name][0])
            p.update(id='ghost', state='ghost')
            g['buildings'][0][name].append(p)
        self.assertTrue(score(g, h)['pass'])
        extra = deepcopy(h['buildings'][0])
        extra.update(id='shed', kind='shed', name='Shed')
        h['buildings'].append(extra)
        r = score(g, h)
        missing = next(b for b in r['buildings'] if b['hand'] == 'shed')
        self.assertEqual(missing['status'], 'missing_generated')
        self.assertTrue(all(f['recall'] == 0 and not f['pass'] for f in missing['features'].values()))

    def test_cli(self):
        h, g = house(), house()
        g['buildings'][0]['openings'] = []
        with tempfile.TemporaryDirectory(prefix='twin_score_') as tmp:
            root = Path(tmp)
            for name, plan in (('generated', g), ('hand', h)):
                (root / (name + '.json')).write_text(json.dumps(dict(format='chauffeur-house',
                    format_version=1, model=plan)), encoding='utf-8')
            args = [sys.executable, 'tools/twin_score.py', str(root / 'generated.json'),
                    str(root / 'hand.json'), '--json', str(root / 'score.json')]
            run = cli(args, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads((root / 'score.json').read_text()), score(g, h))
            self.assertIn('FAIL', run.stdout)
            before = (root / 'generated.json').read_bytes()
            protected = cli(args[:-1]+[str(root / 'generated.json')], capture_output=True, text=True)
            self.assertEqual(protected.returncode, 2)
            self.assertEqual((root / 'generated.json').read_bytes(), before)
            unwritable = cli(args[:-1]+[str(root / 'absent' / 'score.json')], capture_output=True, text=True)
            self.assertEqual(unwritable.returncode, 0)
            self.assertIn('cannot write report', unwritable.stderr)
            self.assertIn('scorecard: FAIL', unwritable.stdout)
            invalid = root / 'invalid.json'
            invalid.write_text('{"model": 3}', encoding='utf-8')
            malformed = cli([sys.executable, 'tools/twin_score.py', str(invalid),
                                        str(root / 'hand.json')], capture_output=True, text=True)
            self.assertEqual(malformed.returncode, 2)
            self.assertEqual(len(malformed.stderr.splitlines()), 1)
            args[2] = str(root / 'missing.json')
            run = cli(args, capture_output=True, text=True)
            self.assertEqual(run.returncode, 2)
            self.assertEqual(len(run.stderr.splitlines()), 1)

    def test_levels_and_level_scoping(self):
        h, g = house(), house()
        b = g['buildings'][0]
        b['levels'].append(dict(id='L2', elevation=10, ceiling=9,
                                outline=deepcopy(b['levels'][0]['outline'])))
        b['rooms'][0]['level'] = 'L2'
        fs = features(score(g, h))
        self.assertFalse(fs['levels']['pass'])
        self.assertFalse(fs['outline']['pass'])
        self.assertEqual(fs['rooms']['recall'], 0)

    def test_level_without_outline_on_both_sides_agrees(self):
        h, g = house(), house()
        for p in (h, g):
            p['buildings'][0]['levels'].append(dict(id='L2', elevation=10, ceiling=7, outline=[]))
        fs = features(score(g, h))
        self.assertEqual(fs['outline']['metric'], 1, fs['outline'])
        g['buildings'][0]['levels'][1]['outline'] = deepcopy(g['buildings'][0]['levels'][0]['outline'])
        self.assertFalse(features(score(g, h))['outline']['pass'])

    def test_one_to_one_and_worst_limit(self):
        h, g = house(), house()
        p = deepcopy(g['buildings'][0]['openings'][0])
        p['id'] = 'duplicate'
        g['buildings'][0]['openings'].append(p)
        f = features(score(g, h, worst=0))['openings']
        self.assertEqual(f['precision'], .5)
        self.assertEqual(f['worst'], [])

    def test_schema3_house_document(self):
        model, _ = twin_model_bridge.assemble(house())
        doc = dict(format='chauffeur-house', format_version=1, model=model)
        self.assertTrue(score(doc, doc)['pass'])
        with tempfile.TemporaryDirectory(prefix='twin_score_v3_') as tmp:
            path = Path(tmp) / 'house.json'
            path.write_text(json.dumps(doc), encoding='utf-8')
            run = cli([sys.executable, 'tools/twin_score.py', str(path), str(path)],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn('scorecard: PASS', run.stdout)

    def test_dormer_surface_and_face(self):
        h = house()
        b = h['buildings'][0]
        b['roof']['sections'].append(dict(id='dormer', kind='gable', ridge='y',
            rect=[10, 0, 16, 12], dormer_of=[0, 0, 30, 24], pitch=8, plate=13, overhang=0))
        self.assertTrue(score(h, h)['pass'])
        g = deepcopy(h)
        g['buildings'][0]['roof']['sections'].pop()
        fs = features(score(g, h))
        self.assertEqual(fs['dormers']['recall'], 0)
        self.assertLess(fs['roofs']['metric'], 1)
        # The actual connected-house export must retain hosted dormer geometry.
        model, _ = twin_model_bridge.assemble(h)
        self.assertTrue(model['buildings'][0]['dormers'])
        self.assertTrue(score(model, model)['pass'])
        g = deepcopy(model)
        g['buildings'][0]['dormers'][0]['edge'] = 2
        self.assertFalse(features(score(g, model))['dormers']['pass'])

    def test_columns_stairs_and_floor_bars(self):
        h, g = house(), house()
        g['buildings'][0]['porches'][0]['columns'][0]['at'] = [8, -4]
        f = features(score(g, h))['porches']
        self.assertEqual(f['f1'], 1)
        self.assertEqual(f['columns']['f1'], 0)
        self.assertFalse(f['pass'])
        g = house()
        stair = g['buildings'][0]['stairs'][0]
        stair['from'], stair['to'] = stair['to'], stair['from']
        self.assertFalse(features(score(g, h))['stairs']['pass'])
        g = house()
        g['buildings'][0]['porches'][0]['floor'] = .3
        self.assertFalse(features(score(g, h))['porches']['pass'])

    def test_roof_frames_edges_and_kinds(self):
        from tools.twin_score import _roof_rows, _height
        for kind in ('flat', 'shed', 'gable', 'hip'):
            h = house()
            roof = h['buildings'][0]['roof']['sections'][0]
            roof.update(kind=kind, low_side='y0', edges=[dict(overhang_ft=.5)]*4,
                        roof_frame=dict(origin=[15, 12], angle=.1))
            self.assertTrue(score(h, h)['pass'], kind)
        h = house()
        roof = h['buildings'][0]['roof']['sections'][0]
        roof['ends'] = dict(x0='clip', x1='clip')
        self.assertTrue(score(h, h)['pass'])
        rows = _roof_rows(h['buildings'][0], lambda p: p)
        self.assertAlmostEqual(_height(rows, [0, 12])[0], 9+8*2/3)
        roof['kind'] = 'flat'
        self.assertEqual(_height(_roof_rows(h['buildings'][0], lambda p: p), [15, 12])[0], 9)
        roof.update(kind='shed', low_side='y0')
        self.assertEqual(_height(_roof_rows(h['buildings'][0], lambda p: p), [15, 12])[0], 17)

    def test_thresholds_and_duplicate_columns(self):
        h, g = house(), house()
        opening = g['buildings'][0]['openings'][0]
        opening.update(at=6, width=3.5, sill=.5, head=7.5)
        self.assertTrue(features(score(g, h))['openings']['pass'])
        opening['at'] = 6.001
        self.assertFalse(features(score(g, h))['openings']['pass'])
        g = house()
        g['buildings'][0]['levels'][0]['ceiling'] += .251
        self.assertFalse(features(score(g, h))['levels']['pass'])
        # Same polygon and floor do not hide false-positive columns.
        g = house()
        col = deepcopy(g['buildings'][0]['porches'][0]['columns'][0])
        col['id'] = 'post:2'
        g['buildings'][0]['porches'][0]['columns'].append(col)
        f = features(score(g, h))['porches']
        self.assertEqual(f['columns']['precision'], .5)
        self.assertFalse(f['pass'])

    def test_ghost_roofs_and_levels(self):
        h, g = house(), house()
        b = g['buildings'][0]
        roof = deepcopy(b['roof']['sections'][0])
        roof.update(id='ghost-roof', state='ghost', plate=100)
        b['roof']['sections'].append(roof)
        b['levels'].append(dict(id='ghost-level', state='ghost', elevation=99, ceiling=9))
        self.assertTrue(score(g, h)['pass'])

    def test_pairing_uses_kind_then_name_before_fallback(self):
        h, g = house(), house()
        extra = deepcopy(h['buildings'][0])
        extra.update(id='second', name='Second')
        h['buildings'].append(extra)
        g['buildings'].insert(0, deepcopy(extra))
        g['buildings'][1]['name'] = 'Renamed'
        r = score(g, h)
        self.assertTrue(r['pass'])
        self.assertEqual({(b['generated'], b['hand']) for b in r['buildings']},
                         {('home', 'home'), ('second', 'second')})
        g['buildings'].append(dict(deepcopy(extra), id='extra', kind='shed'))
        extra_row = next(b for b in score(g, h)['buildings'] if b['status'] == 'extra_generated')
        self.assertFalse(extra_row['pass'])

    def test_local_frame_change_and_small_refinement(self):
        from tools.twin_score import _turn, _add
        h, g = house(), house()
        b = g['buildings'][0]
        # Only the local geometry is reframed: unlike a lot rotation this
        # exercises fitting independent of the building rotation field.
        turn = lambda p: _add(_turn(p, -91), [3, 4])
        for l in b['levels']:
            l['outline'] = [turn(p) for p in l['outline']]
        for w in b['walls']:
            w['from'], w['to'] = turn(w['from']), turn(w['to'])
        for r in b['rooms']+b['porches']:
            r['polygon'] = [turn(p) for p in r['polygon']]
            for c in r.get('columns', []):
                c['at'] = turn(c['at'])
        for s in b['stairs']:
            s['from'], s['to'] = turn(s['from']), turn(s['to'])
        # A roof_frame rotates around its origin in radians; translation is
        # represented by translating its authored rectangle first.
        roof = b['roof']['sections'][0]
        roof['roof_frame'] = dict(origin=[3, 4], angle=math.radians(-91))
        roof['rect'] = [3, 4, 33, 28]
        r = score(g, h)
        self.assertAlmostEqual(r['buildings'][0]['fit']['residual'], 0)
        self.assertTrue(all(f['pass'] for k, f in features(r).items() if k != 'placement'), format_scorecard(r))

    def test_A1_portable_place_metadata_and_legacy_kind(self):
        g, h = house(), house()
        g['buildings'][0]['name'] = 'Registry name'
        h['buildings'][0].pop('kind')
        doc = dict(model=h, state=dict(place=dict(buildings=[dict(
            id='home', name='Registry name', kind='main_house')])))
        before = deepcopy(doc)
        r = score(g, doc)
        self.assertTrue(r['pass'], format_scorecard(r))
        self.assertEqual(r['buildings'][0]['name'], 'Registry name')
        self.assertEqual(doc, before)
        for p in (g, h):
            p['buildings'][0]['id'] = 'main-house'
        self.assertTrue(score(g, h)['pass'])

    def test_A2_schema3_porch_and_separator_are_not_rooms_or_walls(self):
        h = house()
        h['buildings'][0]['levels'][0]['name'] = 'Main'
        h['buildings'][0]['rooms'][0]['polygon'] = [[0, 0], [10, 0], [10, 24], [0, 24]]
        h['buildings'][0]['rooms'].append(dict(id='room2', level='L1',
            polygon=[[10, 0], [30, 0], [30, 20], [20, 20], [20, 24], [10, 24]]))
        model, _ = twin_model_bridge.assemble(h)
        g = deepcopy(h)
        g['buildings'][0]['porches'] = []
        generated, _ = twin_model_bridge.assemble(g)
        fs = features(score(generated, model))
        self.assertFalse(fs['porches']['pass'])
        self.assertEqual(fs['rooms']['f1'], 1)
        self.assertEqual(fs['interior_walls']['f1'], 1)
        fs = features(score(model, h))
        self.assertEqual(fs['rooms']['f1'], 1)
        self.assertEqual(fs['interior_walls']['f1'], 1)

    def test_A3_arbitrary_lot_rotation_only_fails_placement(self):
        for hand_rotation in (0, 37.3):
            g, h = house(), house()
            h['buildings'][0]['rotation'] = hand_rotation
            g['buildings'][0].update(rotation=hand_rotation+5, position=[40, -12])
            r = score(g, h)
            self.assertEqual([k for k, f in features(r).items() if not f['pass']], ['placement'])
            self.assertAlmostEqual(r['buildings'][0]['fit']['rotation'], 5)
            self.assertAlmostEqual(r['buildings'][0]['fit']['residual'], 0)

    def test_A4_turning_stairs_ignore_pitch_and_have_area_centroids(self):
        from tools.twin_score import _plan, _stairs
        for path in ([[12, 2], [12, 8], [18, 8]], [[12, 2], [12, 8], [15, 8], [15, 2]]):
            h = house()
            h['buildings'][0]['stairs'][0].update(path=path, rise_to=12, risers=18)
            self.assertTrue(features(score(h, h))['stairs']['pass'])
        h = house()
        h['buildings'][0]['stairs'][0].update(path=[[12, 2], [12, 10], [18, 10]], rise_to=9)
        b = _plan(h)[0]['buildings'][0]
        stair = _stairs(b, lambda p: p, {'L1': 0})[0]
        # First flight: area 19.5 at (12,5.25); landing: 9 at
        # (12,10); second flight: 13.5 at (15.75,10).
        expected = [(19.5*12+9*12+13.5*15.75)/42,
                    (19.5*5.25+9*10+13.5*10)/42]
        for actual, value in zip(stair['_position'], expected):
            self.assertAlmostEqual(actual, value)
        g = deepcopy(h)
        g['buildings'][0]['stairs'] = []
        miss = features(score(g, h))['stairs']['worst'][0]
        self.assertEqual(miss['position'], stair['_position'])
        h['buildings'][0]['stairs'][0]['rise_to'] = 0
        self.assertTrue(features(score(h, h))['stairs']['pass'])

    def test_A5_schema3_default_wall_height_retains_openings(self):
        model, _ = twin_model_bridge.assemble(house())
        g = deepcopy(model)
        g['buildings'][0]['walls'][0].pop('height')
        r = score(g, model)
        self.assertEqual(features(r)['openings']['matched'], 1)
        self.assertEqual(features(r)['exterior_walls']['f1'], 1)
        self.assertFalse(any('Dropped wall' in n or 'Dropped opening' in n
                             for n in r['normalization_notes']['generated']))

    def test_A6_split_carrier_and_inferred_gable_level(self):
        h, g = house(), house()
        g['buildings'][0]['walls'][0].update(id='short', **{'to': [8, .2]})
        g['buildings'][0]['openings'][0]['wall'] = 'short'
        self.assertTrue(features(score(g, h))['openings']['pass'])
        self.assertTrue(features(score(h, g))['openings']['pass'])
        h['buildings'][0]['openings'].append(dict(id='gable-window', section='roof',
            gable='front', kind='window', y=12, width=3, sill=1, head=4))
        model, _ = twin_model_bridge.assemble(h)
        f = features(score(model, h))['openings']
        self.assertEqual(f['matched'], 2, f)
        self.assertEqual(f['f1'], 1)

    def test_A7_missing_basement_does_not_shift_upper_features(self):
        h = house()
        b = h['buildings'][0]
        b['levels'].append(dict(id='L2', elevation=10, ceiling=9,
                                 outline=deepcopy(b['levels'][0]['outline'])))
        for name in ('walls', 'rooms'):
            upper = deepcopy(b[name][0])
            upper.update(id='upper', level='L2')
            b[name].append(upper)
        g = deepcopy(h)
        b['levels'].insert(0, dict(id='B', elevation=-9, ceiling=9,
                                  outline=deepcopy(b['levels'][0]['outline'])))
        r = score(g, h)
        self.assertEqual([k for k, f in features(r).items() if not f['pass']], ['levels', 'outline'])
        self.assertEqual([(l['generated'], l['hand']) for l in features(r)['outline']['levels']],
                         [(None, 'B'), ('L1', 'L1'), ('L2', 'L2')])
        from tools.twin_score import _level_pairs
        pairs = _level_pairs([dict(id='a', elevation=0), dict(id='b', elevation=.2)],
                             [dict(id='x', elevation=.19)])
        self.assertIn(('b', 'x'), [(a['id'] if a else None, b['id'] if b else None) for a, b in pairs])

    def test_A8_cli_rejects_nonfinite_json_in_one_line(self):
        with tempfile.TemporaryDirectory(prefix='twin_score_finite_') as tmp:
            path, out = Path(tmp)/'house.json', Path(tmp)/'report.json'
            for value in (math.nan, math.inf, -math.inf):
                h = house()
                h['buildings'][0]['levels'][0]['outline'][0][0] = value
                path.write_text(json.dumps(h), encoding='utf-8')
                run = cli([sys.executable, 'tools/twin_score.py', str(path), str(path), '--json', str(out)],
                          capture_output=True, text=True)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertEqual(len(run.stderr.splitlines()), 1)
                self.assertIn('finite numbers', run.stderr)
                self.assertFalse(out.exists())

    def test_A9_proposal_and_idless_dormers(self):
        from tools.twin_score import _dormers
        h = house()
        h['buildings'][0]['roof']['sections'].append(dict(id='d', kind='gable', ridge='y',
            rect=[10, 0, 16, 12], dormer_of=[0, 0, 30, 24], pitch=8, plate=13, overhang=0))
        model, _ = twin_model_bridge.assemble(h)
        g = deepcopy(model)
        g['buildings'][0]['dormers'][0]['state'] = 'proposal'
        plain, _ = twin_model_bridge.assemble(house())
        self.assertEqual(features(score(g, plain))['dormers']['generated'], 0)
        from tools.twin_score import _plan
        b = _plan(model)[0]['buildings'][0]
        b['dormers'][0].pop('id')
        b['roof']['sections'] = [s for s in b['roof']['sections'] if not s.get('dormer_of')]
        self.assertEqual(len(_dormers(b, lambda p: p)), 1)

    def test_A10_none_outlines_and_missing_building_ids(self):
        h = house()
        h['buildings'][0].pop('id')
        self.assertTrue(score(h, h)['pass'])
        h['buildings'][0]['levels'][0]['outline'] = None
        r = score(h, h)
        self.assertEqual(features(r)['outline']['metric'], 1)
        self.assertFalse(features(r)['placement']['pass'])
        json.dumps(r, allow_nan=False)

    def test_A11_unpaired_submetrics_are_zero(self):
        h = house()
        h['buildings'][0]['porches'][0]['columns'] = []
        h['buildings'][0]['roof']['sections'] = []
        g = deepcopy(h)
        g['buildings'][0].update(id='shed', kind='shed')
        for row in score(g, h)['buildings']:
            fs = row['features']
            for f in (fs['porches']['columns'], fs['roofs']['eaves'], fs['roofs']['ridges']):
                self.assertEqual((f['precision'], f['recall'], f['f1'], f['metric'], f['pass']),
                                 (0, 0, 0, 0, False))

    def test_A12_cli_tests_run_from_another_directory(self):
        with tempfile.TemporaryDirectory(prefix='twin_score_cwd_') as tmp:
            run = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                'ScorerTests.test_cli', 'ScorerTests.test_schema3_house_document'],
                cwd=tmp, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_material_normalization_notes_are_counted_in_text(self):
        r = score(house(), house())
        r['normalization_notes']['generated'] = ['Reset invalid wall material.', 'Reset invalid roof material.']
        self.assertIn('2 material resets (not scored)', format_scorecard(r))


if __name__ == '__main__':
    unittest.main()
