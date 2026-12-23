"""Offline regression checks for repeated floor sheets and height evidence."""
import copy
import os
from pathlib import Path
import sys
import tempfile
import traceback
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_levels_heights_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from services import twin_build as tb, twin_reads, twin_store as ts
import test_twin_build as engine

POLY = [[0, 0], [20, 0], [20, 16], [0, 16]]


def level(lid, name, elevation, **extra):
    return dict(id=lid, name=name, elevation=elevation, ceiling=9, outline=copy.deepcopy(POLY), **extra)


def answer():
    out = engine.draft_answer(POLY)
    out['building']['levels'] = [level('a', 'First floor', 0), level('b', 'Second floor', 10.08)]
    out['building']['walls'] = []
    return out


def rows():
    return [dict(source='drawing', page=i + 1, role='floor', level=name, box=None, building='house')
            for i, name in enumerate(('First floor', 'Second floor', ' FIRST   FLOOR ', 'second floor'))]


def build():
    return {'id': 'a' * 32, 'inputs': {'part': 'house', 'building': {'id': 'house', 'name': 'Invented'}},
            'steps': [tb._step('draft')], 'generation': ts.generation()}


def merge(draft):
    b = build()
    notes = []
    with patch.object(ts, 'page_roles', return_value=rows()):
        house = tb._house(tb._base(None, b), b)
        tb._merge_draft(b, b['steps'][0], draft, house, notes=notes)
    return house, notes


def duplicate_pages_share_scaffold_levels():
    steps = tb.plan_steps(rows(), [], [], compose=False)
    assert [s['level'] for s in steps if s['kind'] in ('outline', 'registration')] == ['L1', 'L2']
    with patch.object(ts, 'page_roles', return_value=rows()):
        b = build()
        house = tb._house(tb._base(None, b), b)
        assert [l['name'] for l in house['levels']] == ['First floor', 'Second floor'], house['levels']
        assert len(tb._draft_pages(b)) == 4, 'all duplicate pages remain read evidence'


def duplicate_read_levels_merge_and_remap():
    draft = answer()
    draft['building']['levels'] += [level('c', 'FIRST FLOOR', 20), level('d', ' second floor ', 30)]
    draft['building']['walls'] = [dict(id='extra', level='d', **{'from': [0, 0], 'to': [20, 0]},
                                     height=9, thickness=.5, exterior=True)]
    with patch.object(twin_reads, '_migrate_read_fragment', wraps=twin_reads._migrate_read_fragment) as migrate:
        house, _ = merge(draft)
    assert [l['id'] for l in migrate.call_args.args[0]['building']['levels']] == ['L1', 'L2']
    assert len(house['levels']) == 2, house['levels']
    assert house['walls'][0]['level'] == 'L2', house['walls']
    assert [l['elevation'] for l in house['levels']] == [0, 10.08]


def empty_level_dropped_and_half_outline_kept():
    draft = answer()
    draft['building']['levels'] += [dict(id='empty', name='Empty', elevation=20, ceiling=8, outline=[]),
                                    level('attic', 'Attic', 30, half=True)]
    house, notes = merge(draft)
    assert [l['name'] for l in house['levels']] == ['First floor', 'Second floor', 'Attic'], house['levels']
    assert house['levels'][-1]['half'] is True
    assert any('Empty' in n and 'drop' in n.lower() for n in notes), notes


def duplicate_ground_floor_without_page_keeps_upper_floor():
    draft = answer()
    draft['building']['levels'].insert(1, level('c', ' FIRST FLOOR ', 0))
    for pages in ([], [dict(image=0, level='a')]):
        draft['pages'] = pages
        house, _ = merge(draft)
        assert [(l['id'], l['name'], l['elevation']) for l in house['levels']] == [
            ('L1', 'First floor', 0), ('L2', 'Second floor', 10.08)], house['levels']


def floor_fallback_uses_kept_count_and_later_named_sheet():
    draft = answer()
    draft['building']['levels'] = [level('a', 'First floor', 0),
        level('c', 'FIRST FLOOR', 0), level('b', 'Unknown', 10.08)]
    levels, _ = tb._draft_levels(draft, rows())
    assert [(l['name'], l['elevation']) for l in levels] == [
        ('First floor', 0), ('Second floor', 10.08)], levels
    draft['building']['levels'] = [level('a', 'Unknown', 0)]
    draft['pages'] = [dict(image=0, level='a'), dict(image=1, level='a')]
    levels, _ = tb._draft_levels(draft, [dict(role='floor', level=None),
        dict(role='floor', level='Named floor')], partial=True)
    assert levels[0]['name'] == 'Named floor', levels


def blank_fallback_names_keep_read_name():
    draft = answer()
    draft['building']['levels'] = [level('a', 'Read floor', 0)]
    for blank in ('', '   ', '\t'):
        levels, _ = tb._draft_levels(draft, [dict(role='floor', level=blank)])
        assert levels[0]['name'] == 'Read floor', levels


def roof_section_levels_are_remapped():
    draft = answer()
    draft['building']['levels'].append(level('duplicate', 'SECOND FLOOR', 10.08))
    draft['building']['roof']['sections'] = [dict(id=f'roof-{i}', kind='gable', ridge='x',
        rect=[i * 20, 0, (i + 1) * 20, 16], plate=19.08, pitch=6, overhang=0, level=lid)
        for i, lid in enumerate(('b', 'duplicate'))]
    before = copy.deepcopy(draft)
    house, _ = merge(draft)
    assert [s['level'] for s in house['roof']['sections']] == ['L2', 'L2'], house['roof']
    assert draft == before, 'merge must not mutate its cached draft'


def empty_levels_ignore_invalid_stair_rise():
    for rise in (None, '10.08', True, float('nan'), float('inf'), -float('inf')):
        house = {'levels': [dict(level('L1', 'First', 0), outline=[]),
                            dict(level('L2', 'Second', 10.08), outline=[]),
                            dict(level('L3', 'Empty', 20), outline=[])],
                 'stairs': [dict(level='L1', to_level='L2', rise_to=rise)]}
        tb._drop_empty_levels(house, [])
        assert [l['id'] for l in house['levels']] == ['L1', 'L2'], (rise, house)


def fixtures_and_lights_keep_empty_levels():
    for collection in ('fixtures', 'lights'):
        house = {'levels': [dict(level('L1', 'Occupied', 0), outline=[])],
                 collection: [dict(id='piece', level='L1')]}
        tb._drop_empty_levels(house, [])
        assert len(house['levels']) == 1, (collection, house)


def null_height_photo_is_absent_but_invalid_values_fail():
    for kind in ('draft', 'draft_level'):
        for source in ('note', 'section', 'elevation', 'typical', 'photo'):
            draft = answer()
            if kind == 'draft_level':
                draft['building']['levels'] = draft['building']['levels'][:1]
            height = dict(level='a', field='ceiling', value=9, source=source,
                          scale_ref='Invented height reference', photo=None)
            draft['checks'] = {'heights': [height]}
            parsed, problems = twin_reads.parse(kind, draft)
            assert not problems, (kind, source, problems)
            assert parsed['checks']['heights'] == [{k: v for k, v in height.items() if k != 'photo'}]
            for invalid in (-1, True, '1'):
                height['photo'] = invalid
                parsed, problems = twin_reads.parse(kind, draft)
                assert any('.photo' in p for p in problems), (invalid, problems)
                assert parsed['checks']['heights'] == [], parsed['checks']


def dropped_level_sheets_are_not_registered():
    # End to end: the parser already drops an outline-less level, so this guards the whole
    # start/accept path; registration_filters_against_settled_levels covers the settled filter.
    engine._fresh()
    source = ts.save_source('drawing', 'invented.pdf', engine._pdf(2))
    ts.set_page_roles([{**r, 'source': source} for r in rows()[:2]])
    draft = engine.draft_answer([[.2, .1], [.7, .1], [.7, .5], [.2, .5]])
    draft['building']['levels'][0]['name'] = 'First floor'
    draft['building']['levels'].append(dict(level('L2', 'Second floor', 10.08), outline=[]))
    anchors = [{'px': [0, 0], 'at': [0, 0]}, {'px': [1, 0], 'at': [20, 0]},
               {'px': [0, 1], 'at': [0, 16]}]
    draft['pages'] = [dict(image=i, level=lid, anchors=anchors) for i, lid in enumerate(('L1', 'L2'))]

    class Reader(engine.Reader):
        def __call__(self, kind, images, context, *, run, step):
            if kind == 'outline':
                return {'error': 'Skip disposable first look'}
            if kind == 'draft':
                return copy.deepcopy(draft)
            if kind == 'draft_rooms':
                return {'rooms': [], 'walls': []}
            return super().__call__(kind, images, context, run=run, step=step)

    with patch.object(ts, 'set_registration', wraps=ts.set_registration) as register:
        bid = tb.start({'part': 'house'}, reader=Reader(), inline=True)
        state = engine._accept_all(bid)
    assert state['state'] == 'done', state['state']
    house = next(h for h in ts.current()['buildings'] if h['id'] == 'house')
    assert [l['id'] for l in house['levels']] == ['L1'], house['levels']
    assert [c.args[2] for c in register.call_args_list] == ['L1'], register.call_args_list
    assert [r['level'] for r in ts.registrations()] == ['L1'], ts.registrations()


def stairs_keep_empty_destination():
    draft = answer()
    draft['building']['levels'][1]['outline'] = []
    draft['building']['stairs'] = [dict(id='s', level='a', **{'from': [1, 1], 'to': [12, 1]},
                                      width=3, risers=16, rise_to=10.08)]
    house, _ = merge(draft)
    assert len(house['levels']) == 2, house['levels']


def later_steps_do_not_recreate_dropped_levels():
    draft = answer()
    draft['building']['levels'][1]['outline'] = []
    house, _ = merge(draft)
    assert len(house['levels']) == 1
    b = build()
    plan = {'units': 'ft', 'buildings': [house], 'site': {}, 'materials': {}}
    with patch.object(ts, 'page_roles', return_value=rows()):
        after = tb._house(tb._base(plan, b), b)
    assert len(after['levels']) == 1, after['levels']


def occupied_levels_and_person_levels_are_kept():
    for key, pieces in (
            ('walls', [dict(id='w', level='b', **{'from': [0, 0], 'to': [10, 0]},
                            height=9, thickness=.5, exterior=False)]),
            ('rooms', [dict(id='r', level='b', name='Loft', polygon=copy.deepcopy(POLY))])):
        draft = answer()
        draft['building']['levels'][1]['outline'] = []
        draft['building'][key] = pieces
        house, _ = merge(draft)
        assert len(house['levels']) == 2, (key, house['levels'])
    house = {'levels': [dict(id='manual', name='My level', elevation=30, ceiling=9,
                             src={'person': True})]}
    tb._drop_empty_levels(house, [])
    assert len(house['levels']) == 1, 'hand-authored levels are preserved'


def repeated_sheet_registrations_use_same_level():
    draft = answer()
    draft['building']['levels'] += [level('c', 'FIRST FLOOR', 20), level('d', 'Second floor', 30)]
    anchors = [{'px': [0, 0], 'at': [0, 0]}, {'px': [1, 0], 'at': [20, 0]},
               {'px': [0, 1], 'at': [0, 16]}]
    draft['pages'] = [dict(image=i, level=lid, anchors=anchors) for i, lid in enumerate(('a', 'b', 'c', 'd'))]
    sheets = [{**r, 'image': i, 'crop': {'box': [0, 0, 1, 1], 'master': [100, 100], 'size': [100, 100]}}
              for i, r in enumerate(rows())]
    house, _ = merge(draft)
    with patch.object(ts, 'registration', return_value=None), patch.object(ts, 'registrations', return_value=[]), \
            patch.object(ts, 'set_registration') as register:
        tb._register_draft({'fragment': draft, 'sheets': sheets}, house)
    assert [c.args[2] for c in register.call_args_list] == ['L1', 'L2', 'L1', 'L2'], register.call_args_list


def registration_filters_against_settled_levels():
    draft = answer()
    draft['building']['levels'][1]['outline'] = []
    house, _ = merge(draft)
    assert [l['id'] for l in house['levels']] == ['L1']
    anchors = [{'px': [0, 0], 'at': [0, 0]}, {'px': [1, 0], 'at': [20, 0]},
               {'px': [0, 1], 'at': [0, 16]}]
    draft['pages'] = [dict(image=i, level=lid, anchors=anchors) for i, lid in enumerate(('a', 'b'))]
    sheets = [{**r, 'image': i, 'crop': {'box': [0, 0, 1, 1], 'master': [100, 100], 'size': [100, 100]}}
              for i, r in enumerate(rows()[:2])]
    with patch.object(ts, 'registration', return_value=None), patch.object(ts, 'registrations', return_value=[]), \
            patch.object(ts, 'set_registration') as register:
        tb._register_draft({'fragment': draft, 'sheets': sheets}, house)
    assert [c.args[2] for c in register.call_args_list] == ['L1'], register.call_args_list


def height_checks_validate_and_copy():
    for kind in ('draft', 'draft_level'):
        draft = answer()
        if kind == 'draft_level':
            draft['building']['levels'] = draft['building']['levels'][:1]
        _, problems = twin_reads.parse(kind, draft)
        assert not problems, problems
        heights = [dict(level='a', field='ceiling', value=10, source='photo',
                        scale_ref='Window 3^0 x 5^2, height 5.167 ft', photo=4)]
        draft['checks'] = {'heights': heights, 'other_check': 'preserved'}
        parsed, problems = twin_reads.parse(kind, draft)
        assert not problems, problems
        assert parsed['checks'] == draft['checks']
        parsed['checks']['heights'][0]['value'] = 99
        assert heights[0]['value'] == 10
        for invalid in (None, {}, [None], [dict(heights[0], field='width')],
                        [dict(heights[0], source='guess')], [dict(heights[0], value=True)],
                        [dict(heights[0], value=float('nan'))], [dict(heights[0], photo=-1)],
                        [dict(heights[0], scale_ref=42)], [dict(heights[0], level='')],
                        [{k: v for k, v in heights[0].items() if k != 'scale_ref'}]):
            draft['checks']['heights'] = invalid
            _, problems = twin_reads.parse(kind, draft)
            assert any('.checks.heights' in p for p in problems), (kind, invalid, problems)


def prompts_measure_before_assuming():
    for kind in ('draft', 'draft_level'):
        text = ' '.join(twin_reads.PROMPTS[kind].lower().split())
        for rule in ('printed on the plan', 'identify in the photo', 'vertical scale for that photo',
                     '3^0 x 5^2', '5\'-2" tall', 'door heights', 'schedule', 'garage door',
                     'siding courses', 'window head', 'floor line/band', 'eave', 'median',
                     'last resort', '1.08', 'checks.heights', 'scale_ref',
                     'seen square-on', 'horizontal length printed on the plan',
                     'standard entry door', '6\'-8\"', '7\'-0\"', 'brick courses',
                     'every door swing and cased opening', 'for every interior opening', 'leafless passages (passage)',
                     'interior host wall', 'opposite end', 'window/door schedules',
                     'sill as head minus the printed window height'):
            assert rule in text, (kind, rule)
        assert 'use a typical value checked against the photos' not in text
        assert 'a printed size visible in the same photo' not in text
        assert 'never take a dimension from a photo' not in text
        assert 'never take a horizontal plan dimension from a photo' in text
        assert 'heights:[...]' in text
        ordered = ('first sources for heights', 'window size callout heights first',
                   'horizontal length printed on the plan', 'standard entry door',
                   'siding courses', 'median over photos', 'last resort')
        offsets = [text.index(rule) for rule in ordered]
        assert offsets == sorted(offsets), (kind, offsets)
        assert 'no interior partitions' not in text
        assert 'no partitions' not in text
    text = ' '.join(twin_reads.PROMPTS['sheet_roles'].lower().split())
    for rule in ('building section', 'wall section', 'framing section', 'height', 'elevation'):
        assert rule in text, rule


def interior_openings_keep_hosts_through_rooms_and_settle():
    engine._fresh()
    source = ts.save_source('drawing', 'invented.pdf', engine._pdf(1))
    ts.set_page_roles([dict(source=source, page=1, role='floor', level='Main', building='house')])
    draft = engine.draft_answer([[.2, .1], [.7, .1], [.7, .5], [.2, .5]])
    draft['building']['walls'].append(dict(id='partition', level='L1',
        **{'from': [10, 0], 'to': [10, 30]}, height=9, thickness=.5, exterior=False))
    draft['building']['openings'] = [dict(id='door', wall='partition', kind='door',
        at=5, width=3, sill=0, head=7), dict(id='passage', wall='partition', kind='passage',
        at=20, width=4, sill=0, head=7)]

    class Reader(engine.Reader):
        def __call__(self, kind, images, context, *, run, step):
            if kind == 'outline':
                return {'error': 'Skip disposable first look'}
            if kind == 'draft':
                return copy.deepcopy(draft)
            if kind == 'draft_rooms':
                # Later partition detail can split/reverse a host already read.
                return {'rooms': [], 'walls': [dict(id='detail', level='L1',
                    **{'from': [10, 15], 'to': [10, 0]}, height=9, thickness=.5, exterior=False)]}
            return super().__call__(kind, images, context, run=run, step=step)

    bid = tb.start({'part': 'house'}, reader=Reader(), inline=True)
    assert engine._accept_all(bid)['state'] == 'done'
    house = next(h for h in ts.current()['buildings'] if h['id'] == 'house')
    assert len(house['openings']) == 2, house['openings']
    for opening, y in zip(house['openings'], (5, 20)):
        wall = next(w for w in house['walls'] if w['id'] == opening['wall'])
        assert wall['level'] == 'L1' and not wall['exterior'], wall
        assert opening['state'] == 'settled', opening
        geom = tb._geometry(opening, 'opening', house)
        assert [sum(geom[k][i] for k in ('from', 'to')) / 2 for i in (0, 1)] == [10, y], geom


def height_evidence_reaches_persisted_build_notes():
    engine._fresh()
    source = ts.save_source('drawing', 'invented.pdf', engine._pdf(4))
    ts.set_page_roles([{**r, 'source': source} for r in rows()])
    draft = engine.draft_answer([[.2, .1], [.7, .1], [.7, .5], [.2, .5]])
    draft['checks'] = {'heights': [dict(level='L1', field='ceiling', value=10, source='photo',
                                      scale_ref='Window height 5.167 ft', photo=4)]}

    class Reader(engine.Reader):
        def __call__(self, kind, images, context, *, run, step):
            if kind == 'outline':
                return {'error': 'Skip disposable first look'}
            if kind == 'draft':
                assert len(context['pages']) == 4
                return copy.deepcopy(draft)
            if kind == 'draft_rooms':
                return {'rooms': [], 'walls': []}
            return super().__call__(kind, images, context, run=run, step=step)

    bid = tb.start({'part': 'house'}, reader=Reader(), inline=True)
    state = engine._accept_all(bid)
    assert state['state'] == 'done', state['state']
    tb._forget()
    state = tb.status(bid)
    logs = [e.get('text', '') for e in state['events'] if e['type'] == 'log']
    assert any('Window height 5.167 ft' in t and 'photo' in t and 'ceiling' in t for t in logs), logs


def fallback_groups_sheets_and_keeps_each_height_check():
    engine._fresh()
    source = ts.save_source('drawing', 'invented.pdf', engine._pdf(4))
    ts.set_page_roles([{**r, 'source': source} for r in rows()])
    scopes = []

    class Reader(engine.Reader):
        def __call__(self, kind, images, context, *, run, step):
            if kind == 'outline':
                return {'error': 'Skip disposable first look'}
            if kind == 'draft':
                return {'error': 'The reply was cut off at the output limit.', 'truncated': True}
            if kind == 'draft_level':
                scope = context['level']
                scopes.append(scope)
                assert len(context['pages']) == 4, 'extra floor sheets stay attached'
                if scope == 'roof':
                    return {'building': {'roof': {'sections': [dict(id='roof', kind='gable', ridge='x',
                        rect=[0, 0, 20, 16], plate=19.08, pitch=6, overhang=1)]}}}
                elevation = 0 if scope == 'L1' else 10.08
                walls = [dict(id=f'w{i}', level=scope, **{'from': a, 'to': b}, height=9,
                              thickness=.5, exterior=True)
                         for i, (a, b) in enumerate(zip(POLY, POLY[1:] + POLY[:1]))]
                return {'building': {'levels': [level(scope, context['level_name'], elevation)],
                                     'walls': walls, 'openings': [], 'stairs': []},
                        'checks': {'heights': [dict(level=scope, field='ceiling', value=9,
                            source='section', scale_ref=f'Section height for {scope}')]}}
            if kind == 'draft_rooms':
                return {'rooms': [], 'walls': []}
            return super().__call__(kind, images, context, run=run, step=step)

    bid = tb.start({'part': 'house'}, reader=Reader(), inline=True)
    state = engine._accept_all(bid)
    assert state['state'] == 'done', state['state']
    assert scopes == ['L1', 'L2', 'roof'], scopes
    house = next(h for h in ts.current()['buildings'] if h['id'] == 'house')
    assert len(house['levels']) == 2, house['levels']
    logs = [e.get('text', '') for e in state['events'] if e['type'] == 'log']
    for lid in ('L1', 'L2'):
        assert any(f'Section height for {lid}' in text for text in logs), logs


def photo_height_read_majority():
    from test_twin_build_heights_read import HeightsTests, reading

    draft = HeightsTests.entry_draft()
    photos = [reading(0, 104, 77), reading(0, 95, 93), reading(0, 102)]
    photos[2]['levels'].pop('L2')
    tb._apply_photo_heights(draft, [{'photos': [photo]} for photo in photos])
    ground, upper = draft['checks']['heights']
    assert (ground['raw'], ground['value']) == (10.3, 10), ground
    assert [(r['read'], r['used']) for r in ground['measurements']] == [(0, True), (1, False), (2, True)]
    assert upper['value'] == 9 and not any(r['used'] for r in upper['measurements']), upper
    assert upper['note'] == 'Photo reads disagree on the height of L2; check it.', upper

    draft = HeightsTests.entry_draft()
    tb._apply_photo_heights(draft, [{'photos': []}, {'photos': [reading(0, 104)]}, {'photos': []}])
    ground = draft['checks']['heights'][0]
    assert ground['value'] == 10, ground
    assert ground['note'] == 'Only one photo read could measure the height of L1; check it.', ground


def drawn_elevation_survives_disagreeing_photo_heights():
    from test_twin_build_heights_read import HeightsTests, reading

    replies = []
    for ceiling in (8, 9.5, 11.5):
        photo = reading(0, lower=ceiling * 10)
        photo['levels'].pop('L2')
        replies.append({'photos': [photo]})

    for field in ('ceiling', 'plate'):
        for elevation in (10.08, 11):
            draft = HeightsTests.entry_draft()
            upper, ground = draft['building']['levels']
            upper['elevation'] = elevation
            draft['checks'] = {'heights': [
                dict(level='L1', field=field, value=9.5, source='section', scale_ref='section A'),
                dict(level='L2', field='elevation', value=11, source='section', scale_ref='section A'),
            ]}
            tb._apply_photo_heights(draft, replies)
            assert ground['ceiling'] == 9.5, (field, elevation, ground)
            assert upper['elevation'] == 11, (field, elevation, upper)


def photo_height_read_rank_and_opening_sizes():
    from test_twin_build_heights_read import HeightsTests, opening_photo

    draft = HeightsTests().scale_draft()
    assumed = opening_photo(ceiling=9, square_on=False)
    tb._apply_photo_heights(draft, [{'photos': [assumed]}, {'photos': [opening_photo()]}, {'photos': [assumed]}])
    ground = draft['checks']['heights'][0]
    assert ground['value'] == 10, ground
    assert [(r['rank'], r['used']) for r in ground['measurements']] == [(4, False), (2, True), (4, False)], ground

    for inches, expected in (((80, 96, 96), 96), ((80, 84, 96), 80)):
        draft = HeightsTests().scale_draft(8)
        replies = [{'photos': [opening_photo(inches=size)]} for size in inches]
        tb._apply_photo_heights(draft, replies)
        assert draft['building']['openings'][0]['head'] == expected / 12, draft

    def garage_label(door_height, ceiling):
        kind = f'garage_{door_height}'
        roof_row = 300 - ceiling * 70 / door_height
        return {'photos': [dict(photo=0, reference=dict(kind=kind, opening='garage', bottom=300, top=230),
                                levels={'L1': {'floor': 300, 'plate': roof_row}})]}

    for vote, expected in (([9.5, 10.4, 10.2], 8), ([8, 10, 12], 7)):
        draft = HeightsTests().scale_draft()
        tb._apply_photo_heights(draft, [garage_label(7, vote[0]), garage_label(8, vote[1]), garage_label(8, vote[2])])
        assert draft['building']['openings'][1]['head'] == expected, draft


if __name__ == '__main__':
    tests = [v for k, v in list(globals().items()) if callable(v) and k in (
        'duplicate_pages_share_scaffold_levels', 'duplicate_read_levels_merge_and_remap',
        'duplicate_ground_floor_without_page_keeps_upper_floor',
        'floor_fallback_uses_kept_count_and_later_named_sheet', 'blank_fallback_names_keep_read_name',
        'roof_section_levels_are_remapped',
        'empty_levels_ignore_invalid_stair_rise', 'fixtures_and_lights_keep_empty_levels',
        'null_height_photo_is_absent_but_invalid_values_fail', 'dropped_level_sheets_are_not_registered',
        'empty_level_dropped_and_half_outline_kept', 'stairs_keep_empty_destination',
        'later_steps_do_not_recreate_dropped_levels', 'occupied_levels_and_person_levels_are_kept',
        'repeated_sheet_registrations_use_same_level',
        'registration_filters_against_settled_levels',
        'height_checks_validate_and_copy', 'prompts_measure_before_assuming',
        'interior_openings_keep_hosts_through_rooms_and_settle',
        'height_evidence_reaches_persisted_build_notes',
        'fallback_groups_sheets_and_keeps_each_height_check', 'photo_height_read_majority',
        'drawn_elevation_survives_disagreeing_photo_heights', 'photo_height_read_rank_and_opening_sizes')]
    failed = 0
    for test in tests:
        try:
            test()
            print('PASS', test.__name__)
        except Exception:
            failed += 1
            print('FAIL', test.__name__)
            traceback.print_exc()
    sys.exit(bool(failed))
