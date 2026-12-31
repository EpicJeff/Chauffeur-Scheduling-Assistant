"""The twin plan file's laws (spec docs/superpowers/specs/
2026-11-06-house-digital-twin-design.md section 7; plan Task 1). Pure:
no storage, no browser, no network.

Run from chauffeur/:  python tests/test_twin_plan.py
"""
import copy
import json
import os

from harness import check
from services import twin_plan as tp

_FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'fixtures', 'twin_poolhouse.plan.json')


def _fixture():
    with open(_FIXTURE, encoding='utf-8') as f:
        return json.load(f)


def _raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    return False


def scenario_the_fixture_normalizes_clean():
    plan, notes = tp.normalize(_fixture())
    check(plan['schema'] == tp.SCHEMA == 'chauffeur.twin.plan/2', plan.get('schema'))
    check(len(notes) == 2 and all(n.startswith('Converted ') for n in notes),
          f'the clean fixture adds only the two ordinary-roof conversion notes: {notes}')
    check(not plan['buildings'][0]['roof']['extensions']
          and len(plan['buildings'][0]['roof']['sections']) == 3, 'both attached roofs kept as ordinary sections')
    b = plan['buildings'][0]
    check([l['id'] for l in b['levels']] == ['L1', 'L2'], 'levels kept')
    check(b['roof']['sections'][0]['pitch'] == 11, 'pitch kept')
    check(len(b['walls']) == 13 and len(b['openings']) == 12, 'nothing dropped')


def scenario_levels_are_sorted_by_elevation():
    raw = _fixture()
    raw['buildings'][0]['levels'].reverse()
    plan, _ = tp.normalize(raw)
    check([l['id'] for l in plan['buildings'][0]['levels']] == ['L1', 'L2'],
          'levels come back lowest first')


def scenario_normalize_does_not_mutate_its_input():
    raw = _fixture()
    before = copy.deepcopy(raw)
    tp.normalize(raw)
    check(raw == before, 'input untouched')


def scenario_bad_openings_are_dropped_with_notes():
    raw = _fixture()
    n0 = len(raw['buildings'][0]['openings'])
    # front wall is 31 ft long: 30.5 +/- 2 runs past its end
    raw['buildings'][0]['openings'].append(
        {'wall': 'front', 'kind': 'window', 'at': 30.5, 'width': 4, 'sill': 3, 'head': 7})
    # sill above head
    raw['buildings'][0]['openings'].append(
        {'wall': 'left', 'kind': 'window', 'at': 5, 'width': 2, 'sill': 7, 'head': 3})
    # a wall that does not exist
    raw['buildings'][0]['openings'].append(
        {'wall': 'nope', 'kind': 'door', 'at': 2, 'width': 3, 'sill': 0, 'head': 7})
    # head above the wall (front wall is 10.917 tall)
    raw['buildings'][0]['openings'].append(
        {'wall': 'front', 'kind': 'window', 'at': 4, 'width': 2, 'sill': 9, 'head': 12})
    # a gable window outside the 0..31 span
    raw['buildings'][0]['openings'].append(
        {'gable': 'front', 'kind': 'window', 'x': 33, 'width': 2, 'sill': 2, 'head': 5})
    plan, notes = tp.normalize(raw)
    check(len(plan['buildings'][0]['openings']) == n0, 'all five bad openings dropped')
    conversion_notes = tp.normalize(_fixture())[1]
    check(notes[:len(conversion_notes)] == conversion_notes and len(notes) == len(conversion_notes) + 5,
          f'one note per dropped opening, in addition to unchanged conversions: {notes}')
    check(any('front' in n and 'outside' in n for n in notes), notes)
    check(any('nope' in n for n in notes), notes)


def scenario_defaults_and_degenerate_walls():
    raw = _fixture()
    walls = raw['buildings'][0]['walls']
    del walls[0]['thickness']           # exterior 'front'
    del walls[4]['thickness']           # interior 'stair_wall'
    walls.append({'id': 'dot', 'level': 'L1', 'from': [3, 3], 'to': [3, 3], 'height': 8})
    walls.append({'id': 'ghost', 'level': 'L9', 'from': [1, 1], 'to': [2, 1], 'height': 8})
    plan, notes = tp.normalize(raw)
    by_id = {w['id']: w for w in plan['buildings'][0]['walls']}
    check(by_id['front']['thickness'] == 0.5, 'exterior default 0.5')
    check(by_id['stair_wall']['thickness'] == 0.33, 'interior default 0.33')
    check('dot' not in by_id and 'ghost' not in by_id, 'zero-length and unknown-level walls dropped')
    check(any('dot' in n for n in notes) and any('ghost' in n for n in notes), notes)


def scenario_outside_faces_are_one_or_two_sides_of_an_outside_wall():
    raw = _fixture()
    walls = raw['buildings'][0]['walls']
    outside = next(w for w in walls if w.get('exterior'))
    inside = next(w for w in walls if not w.get('exterior'))
    for faces in (['left'], ['right'], ['left', 'right'], ['right', 'left']):
        outside['outside_faces'] = faces
        plan, notes = tp.normalize(raw)
        kept = next(w for w in plan['buildings'][0]['walls'] if w['id'] == outside['id'])
        # The fixture's own roofs give notes too; only those about faces count.
        check(kept['outside_faces'] == faces, f'{faces} is kept')
        check(not any('outside faces' in n for n in notes), f'{faces} gives no note: {notes}')
    for faces in ('right', [], ['bogus'], ['left', 'left'], ['left', 'right', 'left'], None, [['left']]):
        outside['outside_faces'] = faces
        plan, notes = tp.normalize(raw)
        kept = next(w for w in plan['buildings'][0]['walls'] if w['id'] == outside['id'])
        check('outside_faces' not in kept and any('outside faces' in n for n in notes), f'{faces} is dropped')
    del outside['outside_faces']
    inside['outside_faces'] = ['left']
    plan, notes = tp.normalize(raw)
    check(any('outside faces' in n for n in notes), 'an inside wall has none')


def scenario_rooms_need_three_points():
    raw = _fixture()
    raw['buildings'][0]['rooms'].append({'name': 'Line', 'level': 'L1', 'polygon': [[0, 0], [1, 1]]})
    plan, notes = tp.normalize(raw)
    check(all(r['name'] != 'Line' for r in plan['buildings'][0]['rooms']), 'two-point room dropped')
    check(any('Line' in n for n in notes), notes)


def scenario_roof_pitch_is_bounded():
    raw = _fixture()
    raw['buildings'][0]['roof']['main']['pitch'] = 0
    plan, notes = tp.normalize(raw)
    check(plan['buildings'][0]['roof']['sections'][0]['pitch'] == 1 and any('pitch' in n for n in notes),
          'a zero pitch is clamped to 1 with a note')
    raw['buildings'][0]['roof']['main']['pitch'] = 30
    plan, notes = tp.normalize(raw)
    check(plan['buildings'][0]['roof']['sections'][0]['pitch'] == 24 and any('pitch' in n for n in notes),
          'a 30:12 pitch is clamped to 24 with a note')


def scenario_caps_stop_runaway_lists():
    check(tp.CAPS == {'walls': 400, 'openings': 400, 'rooms': 120,
                      'furniture': 120, 'roof_sections': 40, 'terraces': 40}, tp.CAPS)
    raw = _fixture()
    raw['site']['planting'] = [{'id': f'p-{i}', 'kind': 'shrub', 'preset': 'Bush 1', 'at': [50 + i % 20, -50 - i // 20],
                                'height': 3, 'seed': i} for i in range(1000)]
    raw['site']['beds'] = [{'id': f'bed-{i}', 'polygon': [[i,0],[i+1,0],[i+1,1],[i,1]]} for i in range(100)]
    plan, notes = tp.normalize(raw)
    check(len(plan['site']['planting']) == 1000, 'all hand plants survive')
    check(len(plan['site']['beds']) == 100, 'all beds survive')
    check(not any('Dropped' in n and ('planting' in n or 'beds' in n) for n in notes), notes)
    again, notes = tp.normalize(plan)
    check(again == plan and not notes, f'lossless round trip: {notes}')


def scenario_units_must_be_feet():
    raw = _fixture()
    raw['units'] = 'm'
    check(_raises(lambda: tp.normalize(raw), ValueError), 'metres refused')


def scenario_a_plan_needs_a_usable_building_or_lot():
    # 7f4be7319a (slice 1b-i Task 4) intentionally enabled lot-only builds.
    raw = _fixture()
    raw['buildings'] = []
    plan, notes = tp.normalize(raw)
    check(plan['buildings'] == [], 'a lot-only plan never gains a building')
    check(plan['site']['lot'] == raw['site']['lot'], 'the usable lot is kept')
    check(notes == [], f'a valid lot-only plan normalizes cleanly: {notes}')
    for lot in (None, [], [[0, 0], [1, 1]], [[0, 0], [1, 0], ['bad', 1]]):
        raw['site']['lot'] = lot
        check(_raises(lambda: tp.normalize(raw), ValueError),
              f'no usable building or lot is refused: {lot}')
    raw = _fixture()
    raw['site']['lot'] = None
    plan, _ = tp.normalize(raw)
    check(len(plan['buildings']) == 1, 'a usable building needs no lot polygon')


def scenario_merge_director_never_touches_buildings():
    plan, _ = tp.normalize(_fixture())
    revised = copy.deepcopy(plan)
    revised['buildings'][0]['walls'][0]['height'] = 30
    revised['site']['beds'].append({'polygon': [[-6, 0], [-1, 0], [-1, 20], [-6, 20]], 'material': 'mulch'})
    revised['materials']['siding']['color'] = '#ffffff'
    merged, _ = tp.merge_director(plan, revised)
    check(merged['buildings'] == plan['buildings'], 'buildings unchanged')
    check(len(merged['site']['beds']) == 1, 'the new bed is kept')
    check(merged['materials']['siding']['color'] == '#ffffff', 'materials taken from the director')


def scenario_diff_paths_names_leaves():
    a, _ = tp.normalize(_fixture())
    b = copy.deepcopy(a)
    b['materials']['siding']['color'] = '#000000'
    b['buildings'][0]['walls'][2]['height'] = 9.5
    check(tp.diff_paths(a, b) == ['buildings[id=pool_house].walls[id=rear].height', 'materials.siding.color'],
          tp.diff_paths(a, b))
    c = copy.deepcopy(a)
    c['buildings'][0]['walls'][2]['height'] = float(int(10)) if False else c['buildings'][0]['walls'][2]['height']
    check(tp.diff_paths(a, json.loads(json.dumps(a).replace('.0,', ',').replace('.0}', '}').replace('.0]', ']'))) == [],
          'numbers compare by value: 6.0 equals 6 (the editor round trip)')
    d = copy.deepcopy(a)
    d['buildings'][0]['walls'] = [w for w in d['buildings'][0]['walls'] if w['id'] != 'stair_wall']
    check(tp.diff_paths(a, d) == ['buildings[id=pool_house].walls[id=stair_wall]'],
          f'a removed id-bearing item is one path, and later items do not shift: {tp.diff_paths(a, d)}')
    check(tp.diff_paths(a, copy.deepcopy(a)) == [], 'no change, no paths')


def scenario_model_shaped_junk_is_coerced_not_crashed():
    raw = _fixture()
    raw['materials'] = None
    raw['site']['planting'] = ['not a dict', {'kind': 'shrub', 'preset': 'Bush 1', 'at': [60, -60], 'height': 3, 'seed': 1}]
    raw['site']['beds'] = 'nope'
    plan, notes = tp.normalize(raw)
    check(plan['materials'] == {} and any('materials' in n for n in notes), 'materials=None becomes {} with a note')
    check(len(plan['site']['planting']) == 1 and any('planting' in n for n in notes), 'non-dict planting dropped')
    check(plan['site']['beds'] == [] and any('beds' in n for n in notes), 'a non-list bed field becomes []')


def scenario_openings_that_exactly_fill_a_wall_survive():
    raw = _fixture()
    walls = raw['buildings'][0]['walls']
    walls.append({'id': 'diag', 'level': 'L1', 'from': [0.1, 0.3], 'to': [3.1, 4.3], 'height': 9})
    # length is 5.0 up to float error; a 5 ft opening centred at 2.5 fills it exactly
    raw['buildings'][0]['openings'].append({'wall': 'diag', 'kind': 'passage', 'at': 2.5, 'width': 5.0,
                                            'sill': 0, 'head': 7})
    raw['buildings'][0]['openings'].append({'wall': 'left', 'kind': 'window', 'at': 5, 'width': 2,
                                            'sill': -1, 'head': 4})
    plan, notes = tp.normalize(raw)
    ops = plan['buildings'][0]['openings']
    check(any(o.get('wall') == 'diag' for o in ops), f'an exact fit is kept (float tolerance): {notes}')
    check(not any(o.get('wall') == 'left' and o['sill'] == -1 for o in ops) and any('sill' in n for n in notes),
          'a negative sill is dropped with a note')


def scenario_every_part_of_a_partial_answer_is_validated():
    raw = _fixture()
    b = raw['buildings'][0]
    b['porch']['polygon'] = [{'x': 31, 'y': 0}, {'x': 38, 'y': 0}, {'x': 38, 'y': 22}]
    b['porch']['columns'].append({'size': 0.667})
    b['stairs'].append({'level': 'L1', 'from': [1, 1], 'width': 3})
    b['lights'].append({'room': 'Sitting', 'kind': 'recessed', 'level': 'L1'})
    b['fixtures'].append({'kind': 'counter', 'level': 'L1', 'height': 3})
    raw['site']['lot'] = 'the back yard'
    raw['site']['hardscape'].append({'kind': 'patio', 'polygon': 'abc'})
    raw['site']['pool'] = {'polygon': [[1, 2], 'x'], 'depth': 5}
    raw['site']['fire_pit'] = {'radius': 3}
    plan, notes = tp.normalize(raw)
    nb = plan['buildings'][0]
    check(nb.get('porch') is None and any('porch' in n for n in notes), 'a porch with an unreadable polygon is dropped with a note')
    check(len(nb['stairs']) == 1 and any('stair' in n for n in notes), 'a stair without "to" is dropped')
    check(all('at' in l for l in nb['lights']) and any('light' in n for n in notes), 'a light without "at" is dropped')
    check(all('rect' in f for f in nb['fixtures']), 'a fixture without a rect is dropped')
    s = plan['site']
    check(s['lot'] is None and s['pool'] is None and s['fire_pit'] is None, (s['lot'], s['pool'], s['fire_pit']))
    check(all(isinstance(h.get('polygon'), list) for h in s['hardscape']), 'unreadable hardscape dropped')
    for word in ('lot', 'pool', 'fire', 'hardscape'):
        check(any(word in n for n in notes), f'a note mentions {word}: {notes}')


def scenario_missing_fields_default_with_notes():
    raw = _fixture()
    b = raw['buildings'][0]
    del b['levels'][1]['ceiling']
    door = next(o for o in b['openings'] if o.get('kind') == 'door')
    del door['sill']
    plan, notes = tp.normalize(raw)
    nb = plan['buildings'][0]
    check(nb['levels'][1]['ceiling'] == 9, 'a level without a ceiling defaults to 9 ft, the building survives')
    check(any(o.get('kind') == 'door' and o['sill'] == 0 for o in nb['openings']), 'a door without a sill sits at 0')
    check(any('ceiling' in n for n in notes) and any('sill' in n for n in notes), notes)

_DRAFT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures',
                      'twin_reads', 'recorded', 'claude', 'draft-main-spike.json')


def _draft():
    with open(_DRAFT, encoding='utf-8') as f:
        return json.load(f)


def _gable_opening(**kw):
    return {'id': 'gx', 'gable': 'front', 'section': 'left_wing', 'kind': 'window',
            'width': 3, 'sill': 2, 'head': 6, **kw}


def scenario_test_half_level_kept():
    raw = _draft()
    next(l for l in raw['buildings'][0]['levels'] if l['id'] == 'L2')['half'] = True
    plan, _ = tp.normalize(raw)
    levels = {l['id']: l for l in plan['buildings'][0]['levels']}
    check(levels['L2'].get('half') is True, f"half survives normalize: {levels['L2']}")
    check(not levels['L1'].get('half'), 'half defaults to false')


def scenario_test_ridge_x_gable_opening_valid():
    raw = _draft()
    # left_wing: ridge x, y range 14.33..54; y = 34 spans 32.5..35.5
    raw['buildings'][0]['openings'].append(_gable_opening(y=34))
    plan, notes = tp.normalize(raw)
    kept = [o for o in plan['buildings'][0]['openings'] if o.get('id') == 'gx']
    check(len(kept) == 1 and kept[0]['y'] == 34, (kept, notes))


def scenario_test_ridge_x_gable_opening_outside_dropped():
    raw = _draft()
    n0 = len(raw['buildings'][0]['openings'])
    raw['buildings'][0]['openings'].append(_gable_opening(id='gx1', y=60))       # past y1 = 54
    raw['buildings'][0]['openings'].append(_gable_opening(id='gx2', y=15))       # 13.5 < y0 = 14.33
    raw['buildings'][0]['openings'].append(_gable_opening(id='gx3', gable='rear', y=54.5))
    plan, notes = tp.normalize(raw)
    check(len(plan['buildings'][0]['openings']) == n0, 'all three dropped')
    conversion_notes = tp.normalize(_draft())[1]
    check(notes[:len(conversion_notes)] == conversion_notes and len(notes) == len(conversion_notes) + 3
          and all('outside' in n for n in notes[len(conversion_notes):]), notes)


def scenario_test_ridge_y_gable_opening_unchanged():
    raw = _draft()
    n0 = len(raw['buildings'][0]['openings'])
    plan, notes = tp.normalize(raw)
    check(any(o.get('id') == 'g1' for o in plan['buildings'][0]['openings']), 'ridge-y gable opening kept')
    raw['buildings'][0]['openings'].append({'id': 'gbad', 'gable': 'front', 'section': 'front_wing',
                                            'kind': 'window', 'x': 90, 'width': 2, 'sill': 2, 'head': 5})
    plan, notes = tp.normalize(raw)
    check(len(plan['buildings'][0]['openings']) == n0, 'ridge-y x outside the span still dropped')
    check(any('outside' in n for n in notes), notes)


# ---- per-end roof ends (plan .superpowers/sdd/2026-11-08-house-editor-roofs-from-photos
# task 2): a gable or hip section may carry ends {<end>: 'gable'|'hip'|'clip'};
# ridge x has ends x0 and x1, ridge y has ends y0 and y1.

def _sections(plan):
    return {s['id']: s for s in plan['buildings'][0]['roof']['sections']}


def _set_ends(raw, section_id, ends):
    next(s for s in raw['buildings'][0]['roof']['sections'] if s['id'] == section_id)['ends'] = ends
    return raw


def scenario_test_roof_ends_survive_normalize():
    _, base_notes = tp.normalize(_draft())
    raw = _set_ends(_draft(), 'left_wing', {'x0': 'gable', 'x1': 'hip'})      # ridge x
    raw = _set_ends(raw, 'front_wing', {'y0': 'clip', 'y1': 'gable'})          # ridge y
    raw = _set_ends(raw, 'main', {'x0': 'hip', 'x1': 'clip'})                  # a hip may end in a clip
    plan, notes = tp.normalize(raw)
    s = _sections(plan)
    check(s['left_wing'].get('ends') == {'x0': 'gable', 'x1': 'hip'}, s['left_wing'])
    check(s['front_wing'].get('ends') == {'y0': 'clip', 'y1': 'gable'}, s['front_wing'])
    check(s['main'].get('ends') == {'x0': 'hip', 'x1': 'clip'}, s['main'])
    check(notes == base_notes, f'valid ends add no notes: {notes}')
    plan, _ = tp.normalize(_draft())
    check('ends' not in _sections(plan)['left_wing'], 'no ends unless given')


def scenario_test_roof_invalid_end_dropped_with_note():
    _, base_notes = tp.normalize(_draft())
    raw = _set_ends(_draft(), 'left_wing', {'x0': 'gable', 'x1': 'dome'})
    plan, notes = tp.normalize(raw)
    s = _sections(plan)['left_wing']
    check(s.get('ends') == {'x0': 'gable'}, f'the bad value is dropped, the good one kept: {s}')
    extra = [n for n in notes if n not in base_notes]
    check(len(extra) == 1 and 'end' in extra[0].lower(), f'one plain note about the end: {extra}')
    check('dome' in extra[0] or 'x1' in extra[0] or 'right' in extra[0].lower(), extra)

    # an end the ridge does not have: ridge x has no y0 end
    raw = _set_ends(_draft(), 'left_wing', {'y0': 'hip', 'x1': 'hip'})
    plan, notes = tp.normalize(raw)
    s = _sections(plan)['left_wing']
    check(s.get('ends') == {'x1': 'hip'}, f'an end off the ridge axis is dropped: {s}')
    extra = [n for n in notes if n not in base_notes]
    check(len(extra) == 1 and 'end' in extra[0].lower(), extra)

    # ends that are not a mapping at all
    raw = _set_ends(_draft(), 'left_wing', 'hip')
    plan, notes = tp.normalize(raw)
    s = _sections(plan)['left_wing']
    check('ends' not in s, f'non-mapping ends dropped: {s}')
    extra = [n for n in notes if n not in base_notes]
    check(len(extra) == 1 and 'end' in extra[0].lower(), extra)
    check(s['kind'] == 'gable' and s['ridge'] == 'x', 'the section itself survives')


def scenario_clipped_end_window_stays_below_the_clip():
    for ridge, end, coordinate in (('x', 'x0', 'y'), ('y', 'y1', 'x')):
        raw = _draft()
        b = raw['buildings'][0]
        roof = next(s for s in b['roof']['sections'] if s['id'] == 'left_wing')
        roof.update(kind='gable', ridge=ridge, rect=[0, 0, 24, 24], pitch=9,
                    ends={end: 'clip'}, pitches={'x0': 6, 'x1': 12, 'y0': 6, 'y1': 12})
        # Asymmetric slopes: rise = 24 * (6/12) * (12/12) / (18/12) = 8.
        limit = 8 * 2 / 3
        for name, head in (('below-clip', limit - .01), ('at-clip', limit),
                           ('above-clip', limit + .01)):
            b['openings'].append({'id': name, 'section': roof['id'], 'kind': 'window',
                                  'gable': 'front' if end.endswith('0') else 'rear',
                                  coordinate: 16, 'width': 2, 'sill': 1, 'head': head})
        plan, notes = tp.normalize(raw)
        ids = {o['id'] for o in plan['buildings'][0]['openings']}
        check('below-clip' in ids and 'at-clip' in ids and 'above-clip' not in ids, (ids, notes))
        side = 'front' if end.endswith('0') else 'rear'
        check(notes.count(f'Dropped opening on {side}: head is above the clipped gable height.') == 1, notes)


def scenario_invalid_ends_use_plain_side_words():
    for end, words in (('x0', 'left end'), ('x1', 'right end'),
                       ('y0', 'front end'), ('y1', 'back end')):
        raw = _set_ends(_draft(), 'left_wing', {end: 'dome'})
        _, notes = tp.normalize(raw)
        note = next(n for n in notes if 'invalid end' in n)
        check(words in note and end not in note, note)


if __name__ == '__main__':
    failed = []
    for fn in (scenario_the_fixture_normalizes_clean,
               scenario_levels_are_sorted_by_elevation,
               scenario_normalize_does_not_mutate_its_input,
               scenario_bad_openings_are_dropped_with_notes,
               scenario_defaults_and_degenerate_walls,
               scenario_outside_faces_are_one_or_two_sides_of_an_outside_wall,
               scenario_rooms_need_three_points,
               scenario_roof_pitch_is_bounded,
               scenario_caps_stop_runaway_lists,
               scenario_units_must_be_feet,
               scenario_a_plan_needs_a_usable_building_or_lot,
               scenario_merge_director_never_touches_buildings,
               scenario_diff_paths_names_leaves,
               scenario_model_shaped_junk_is_coerced_not_crashed,
               scenario_openings_that_exactly_fill_a_wall_survive,
               scenario_every_part_of_a_partial_answer_is_validated,
               scenario_missing_fields_default_with_notes,
               scenario_test_half_level_kept,
               scenario_test_ridge_x_gable_opening_valid,
               scenario_test_ridge_x_gable_opening_outside_dropped,
               scenario_test_ridge_y_gable_opening_unchanged,
               scenario_test_roof_ends_survive_normalize,
               scenario_test_roof_invalid_end_dropped_with_note,
               scenario_clipped_end_window_stays_below_the_clip,
               scenario_invalid_ends_use_plain_side_words):
        try:
            fn()
        except Exception as e:
            failed.append(fn.__name__)
            print('  FAIL', fn.__name__, repr(e)[:200])
        else:
            print('  ok ', fn.__name__)
    if failed:
        raise SystemExit(1)
