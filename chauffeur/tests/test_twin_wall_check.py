"""Wall checks on invented floor plans. Run from chauffeur/ as a script."""

import copy
from itertools import permutations
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw

from services import twin_drawn_walls as drawn
from services import twin_wall_check as wc


def wall(key, a, b, **fields):
    return {'id': key, 'level': 'L1', 'from': list(a), 'to': list(b),
            'height': 9, 'thickness': .5, 'exterior': False, **fields}


def row(a, b, confidence=1, thickness=.5):
    return {'from': list(a), 'to': list(b), 'thickness': thickness, 'confidence': confidence}


def floor(*interior):
    ring = [[0, 0], [30, 0], [30, 24], [0, 24]]
    edges = list(zip(ring, ring[1:] + ring[:1]))
    return ({'levels': [{'id': 'L1', 'name': 'First floor', 'outline': ring, 'ceiling': 9}],
             'walls': [wall(str(i), a, b, exterior=True) for i, (a, b) in enumerate(edges)] + list(interior),
             'rooms': [], 'openings': [], 'stairs': []},
            [row(a, b) for a, b in edges])


def check(house, rows, clear=False, **options):
    return wc.check(house, 'L1', rows, lambda a, b: clear,
                    step_id='draft_rooms-1', **options)


def test_offset_and_joined_door_gap_move_openings_and_joints():
    host = wall('host', (0, 8), (30, 8))
    branch = wall('branch', (14, 0), (14, 8))
    house, rows = floor(host, branch)
    room = {'level': 'L1', 'polygon': [[0, 0], [30, 0], [30, 8], [0, 8]]}
    house['rooms'].append(room)
    door = {'wall': 'host', 'kind': 'door', 'at': 12, 'width': 3,
            'read_geometry': {'from': [10.5, 8], 'to': [13.5, 8]}}
    house['openings'].append(door)
    rows.extend([row((0, 8.8), (10, 8.8), .7), row((14, 8.8), (30, 8.8), .7),
                 row((14, 0), (14, 8.8), .7)])
    for line in rows:
        for p in (line['from'], line['to']):
            p[0] += 1
            p[1] -= .5
    result = check(house, rows)
    assert result['moved'] == 1, result
    assert host['from'] == [0, 8.8] and branch['to'] == [14, 8.8]
    assert room['polygon'][2] == [30, 8.8]
    assert door['at'] == 12 and door['read_geometry']['from'] == [10.5, 8.8]
    assert result['notes'] == ['Moved 1 interior wall of the first floor onto the drawn one.']
    assert not check(house, rows)['notes']


def test_unclear_exterior_and_interior():
    house, rows = floor(*(wall(str(i + 4), (0, i * 5), (30, i * 5)) for i in range(1, 4)))
    before = copy.deepcopy(house)
    for evidence in (rows[:1], rows + [row((0, 5), (30, 5), .7)]):
        result = check(house, evidence)
        assert house == before
        assert result['notes'] == ['The drawing of the first floor was too unclear to check the interior walls.']


def test_pairing_reserves_an_already_aligned_line():
    a = wall('a', (0, 8), (30, 8))
    b = wall('b', (0, 8.9), (30, 8.9))
    house, rows = floor(a, b)
    result = check(house, rows + [row((0, 8.94), (30, 8.94), .7), row((0, 7), (30, 7), .7)])
    assert result['moved'] == 1, result
    assert a['from'][1] == 7 and b['from'][1] == 8.9


def test_stair_and_room_area_veto_moves():
    for obstacle in ('stairs', 'rooms'):
        host = wall('host', (0, 8), (30, 8))
        house, rows = floor(host)
        if obstacle == 'stairs':
            house['stairs'] = [{'level': 'L1', 'from': [10, 8.8], 'to': [20, 8.8], 'width': 1}]
        else:
            house['rooms'] = [{'level': 'L1', 'polygon': [[0, 8], [30, 8], [30, 9.5], [0, 9.5]]}]
        result = check(house, rows + [row((0, 8.8), (30, 8.8), .7)])
        assert host['from'][1] == 8 and result['flagged'] == 1, result


def test_room_cannot_fold_over_itself():
    host = wall('host', (0, 8), (10, 8))
    house, rows = floor(host)
    polygon = [[0, 2], [14, 2], [14, 6], [10, 6], [10, 7.5], [10, 8], [0, 8]]
    house['rooms'] = [{'level': 'L1', 'polygon': copy.deepcopy(polygon)}]
    result = check(house, rows + [row((0, 7.2), (10, 7.2), .7)])
    assert result['moved'] == 0 and result['flagged'] == 1, result
    assert house['rooms'][0]['polygon'] == polygon and host['from'][1] == 8


def test_question_and_removal_require_all_the_evidence():
    for clear, door, rooms, stair, removed in [
        (True, False, True, False, 1), (False, False, True, False, 0),
        (True, True, True, False, 0), (True, False, False, False, 0),
        (True, False, True, True, 0),
    ]:
        house, rows = floor(wall('host', (2, 8), (14, 8)))
        if door:
            house['openings'] = [{'wall': 'host', 'at': 5, 'width': 3}]
        if rooms:
            house['rooms'] = [{'level': 'L1', 'polygon': [[0, 2], [20, 2], [20, 14], [0, 14]]}]
        if stair:
            house['stairs'] = [{'level': 'L1', 'from': [3, 9.25], 'to': [8, 9.25], 'width': 1}]
        result = check(house, rows, clear)
        assert result['removed'] == removed, result
        if not removed:
            assert house['flags'][0]['piece'] == 'host'
            assert house['flags'][0]['text'] == 'The drawing shows no wall here. Check it.'
            assert not check(house, rows, clear)['notes']


def test_confidence_controls_move_add_and_question():
    host = wall('host', (0, 8), (30, 8))
    house, rows = floor(host)
    result = check(house, rows + [row((0, 8.8), (30, 8.8), .59),
                                  row((0, 15), (30, 15), .79)], True)
    assert not result['notes'] and len(house['walls']) == 5


def test_missing_wall_trim_extension_and_position_flag():
    house, rows = floor(wall('support', (12, 0), (12, 24)))
    rows += [row((12, 0), (12, 24)), row((.6, 8), (12.6, 8), thickness=1.5),
             row((16, 13), (25, 13)), row((16, 17), (23, 17)),
             row((-2, 20), (6, 20)), row((.5, 5), (5.5, 5)), row((6, 5), (12, 5), .7)]
    result = check(house, rows)
    assert result['added'] == result['flagged'] == 1, result
    added = house['walls'][-1]
    assert added['from'] == [0, 8] and added['to'] == [12, 8]
    assert added['thickness'] == 1.2 and added['height'] == 9
    assert added['src']['step'] == 'draft_rooms-1'
    assert house['flags'][0]['at'] == [20.5, 13]
    saved = copy.deepcopy(house)
    assert not check(house, rows)['notes'] and house == saved


def test_protection_and_flag_replacement():
    for fields, associated in [
        ({'src': {'person': True}}, None), ({'state': 'ghost'}, None),
        ({'role': 'roof_bounded'}, None), ({'kind': 'separator'}, None),
        ({'level': 'L2'}, None), ({}, 'opening'), ({}, 'room'),
    ]:
        host = wall('host', (0, 8), (30, 8), **fields)
        house, rows = floor(host)
        if associated == 'opening':
            house['openings'] = [{'wall': 'host', 'src': {'person': True}}]
        if associated == 'room':
            house['rooms'] = [{'level': 'L1', 'src': {'person': True},
                               'polygon': [[0, 0], [30, 0], [30, 8], [0, 8]]}]
        before = copy.deepcopy(house)
        assert not check(house, rows, True)['notes'] and house == before

    house, rows = floor(wall('host', (0, 8), (30, 8)))
    assert check(house, rows)['flagged'] == 1
    house['walls'][-1]['src'] = {'person': True}
    assert not check(house, rows)['notes'] and house['flags'] == []


def test_small_scale_fit_requires_three_spread_exterior_lines():
    fits = [(1.016, -.5), (.985, 1.1)]
    house, _ = floor(wall('host', (0, 8.8), (20, 8.8)))
    ring = [[0, 0], [30, 0], [30, 12], [20, 12], [20, 24], [0, 24]]
    house['levels'][0]['outline'] = ring
    exterior = list(zip(ring, ring[1:] + ring[:1]))
    house['walls'][:4] = [wall(f'outer-{i}', a, b, exterior=True) for i, (a, b) in enumerate(exterior)]
    honest = exterior + [([0, 8], [20, 8])]
    def unfit(point):
        return [(value - offset) / scale for value, (scale, offset) in zip(point, fits)]

    rows = [row(unfit(a), unfit(b), confidence=.7) for a, b in honest]
    assert check(house, rows)['moved'] == 1
    assert house['walls'][-1]['from'][1] == 8
    one = wc._Line(0, 0, 0, 10)
    two = wc._Line(0, 20, 0, 10)
    assert wc._fit([one, two], [one, wc._Line(0, 19.8, 0, 10)])[0] == 1


def test_pairing_minimizes_total_distance_and_preserves_order():
    a = wall('a', (0, 8), (30, 8))
    b = wall('b', (0, 9), (30, 9))
    house, rows = floor(a, b)
    rows += [row((0, at), (30, at), .7) for at in (7, 8.4, 10.4)]
    assert check(house, rows)['moved'] == 2
    assert [a['from'][1], b['from'][1]] == [7, 8.4]


def test_concave_outline_vetoes_moving_the_whole_wall():
    host = wall('host', (0, 11.2), (30, 11.2))
    house, _ = floor(host)
    ring = [[0, 0], [30, 0], [30, 12], [21, 12], [21, 24], [0, 24]]
    house['levels'][0]['outline'] = ring
    exterior = list(zip(ring, ring[1:] + ring[:1]))
    house['walls'][:4] = [wall(f'outer-{i}', a, b, exterior=True) for i, (a, b) in enumerate(exterior)]
    result = check(house, [row(a, b) for a, b in exterior] + [row((0, 12.5), (21, 12.5), .7)])
    assert result['moved'] == 0 and result['flagged'] == 1, result
    assert 'outside the floor' in house['flags'][0]['text']


def test_deleted_or_hand_moved_wall_does_not_come_back():
    rows_for_missing = [row((0, 12), (30, 12))]
    house, rows = floor()
    assert not check(house, rows + rows_for_missing,
                     deleted=lambda piece: (piece['from'] == [0, 12], 0, 0, False))['notes']
    house, rows = floor(wall('person', (0, 14), (30, 14), src={'person': True},
                            read_geometry={'from': [0, 12], 'to': [30, 12]}))
    before = copy.deepcopy(house)
    assert not check(house, rows + rows_for_missing)['notes'] and house == before


def test_missing_wall_cannot_cross_a_stair():
    house, rows = floor()
    house['stairs'] = [{'level': 'L1', 'from': [12, 8], 'to': [12, 16], 'width': 3}]
    result = check(house, rows + [row((0, 12), (30, 12))])
    assert result['added'] == 0 and result['flagged'] == 1
    assert house['flags'][0]['text'] == 'The drawing shows a wall here that was not built.'


def test_ink_map_respects_the_box_and_distinguishes_ink_from_paper():
    with Image.new('L', (180, 110), 255) as image:
        ImageDraw.Draw(image).line((20, 42, 140, 42), fill=0, width=2)
        record = drawn.ink_map(image, 12, box=(18, 22, 145, 90))
    assert record['origin'] == [18, 22] and record['cell'] == 3
    read = drawn.ink_reader(record)
    assert read([25, 42], [135, 42], 12) == (True, False)
    assert read([25, 70], [135, 70], 12) == (True, True)
    assert not read([16, 70], [135, 70], 12)[0]


def test_question_counts_all_evidence_and_spares_short_walls():
    for length, evidence, moved in (
        (16, [(0, 3.5, 8), (12.5, 16, 8)], 0),
        (20, [(0, 12, 8)], 0),
        (20, [(0, 12, 8.8)], 1),
        (.25, [], 0),
    ):
        host = wall('host', (0, 8), (length, 8))
        house, rows = floor(host)
        house['rooms'] = [{'level': 'L1', 'polygon': [[0, 2], [22, 2], [22, 14], [0, 14]]}]
        rows += [row((lo, at), (hi, at), .7) for lo, hi, at in evidence]
        result = check(house, rows)
        assert result['moved'] == moved and result['flagged'] == 0, result
        assert check(house, rows, True)['removed'] == 0

    house, rows = floor(wall('unsupported', (0, 8), (20, 8)))
    assert check(house, rows)['flagged'] == 1
    assert house['flags'][0]['text'] == wc.EMPTY_WALL


def test_missing_part_needs_its_own_ink():
    house, rows = floor(wall('near', (0, 8), (11, 8)), wall('far', (19, 8), (30, 8)),
                        wall('left', (11, 0), (11, 24)), wall('right', (19, 0), (19, 24)))
    assert not check(house, rows + [row(w['from'], w['to']) for w in house['walls'][4:]])['notes']

    house, rows = floor()
    sparse = [row((0, 8), (11, 8)), row((18, 8), (30, 8))]
    assert not check(house, rows + sparse)['notes']
    assert len(house['walls']) == 4

    house, rows = floor(wall('landing', (19, 0), (19, 24)))
    evidence = [row((19, 0), (19, 24)), row((0, 8), (18.5, 8)), row((24, 8), (26, 8), .7)]
    assert check(house, rows + evidence)['added'] == 1
    assert house['walls'][-1]['to'] == [19, 8]


def test_each_clear_sheet_must_show_the_missing_wall():
    for second, expected_y in (
        ([], None),
        ([row((0, 8.35), (30, 8.35), .7)], 8.35),
        (None, 8),
    ):
        house, rows = floor()
        page = rows + [row((0, 8), (29.5, 8))]
        if second is not None:
            page.append(row((0, 16), (12, 16)))
        other = [] if second is None else rows + second
        report = check(house, page, additional_sheets=[(other, lambda a, b: False)])
        assert report['added'] == (expected_y is not None) and report['flagged'] == 0, report
        if expected_y is not None:
            assert house['walls'][-1]['from'] == [0, expected_y]


def test_sheets_register_before_pooling():
    first, second = wall('first', (0, 8.6), (30, 8.6)), wall('second', (0, 16.6), (30, 16.6))
    house, rows = floor(first, second)

    def shifted(lines, dx, dy):
        return [row(*[(x + dx, y + dy) for x, y in (r['from'], r['to'])], r['confidence'])
                for r in lines]

    a = shifted(rows + [row((0, 8), (30, 8), .7)], 1, 1)
    b = shifted(rows + [row((0, 16), (30, 16), .7)], -1, -1)
    report = check(house, a, additional_sheets=[(b, lambda a, b: False)])
    assert report['moved'] == 2, report
    assert first['from'] == [0, 8] and second['from'] == [0, 16]


def test_stepped_wall_moves_only_the_end_with_its_opening_and_room():
    for reversed_wall in (False, True):
        a, b = (30, 8.6), (0, 8.6)
        host = wall('host', a if reversed_wall else b, b if reversed_wall else a,
                    src={'step': 'draft_rooms-1'}, kind='gable')
        branch = wall('branch', (20, 24), (20, 8.6))
        house, rows = floor(host, branch)
        house['rooms'] = [{'level': 'L1', 'polygon': [[0, 0], [30, 0], [30, 8.6], [0, 8.6]]}]
        house['openings'] = [{'wall': 'host', 'at': 4 if reversed_wall else 26, 'width': 2,
                              'read_geometry': {'from': [25, 8.6], 'to': [27, 8.6]}}]
        rows += [row((0, 8), (20, 8)), row((20, 9), (30, 9)), row((20, 8), (20, 24))]
        result = check(house, rows)
        assert result['moved'] and not result['added'] and not result['flagged'], result
        first, last = sorted((w for w in house['walls'][4:] if w['id'] != 'branch'),
                             key=lambda w: min(w['from'][0], w['to'][0]))
        assert sorted([first['from'], first['to']]) == [[0, 8], [20, 8]]
        assert sorted([last['from'], last['to']]) == [[20, 9], [30, 9]]
        assert last['src'] == first['src'] and last['kind'] == first['kind'] == 'gable'
        assert last['height'] == first['height'] == 9 and last['thickness'] == first['thickness'] == .5
        assert branch['to'] == [20, 8]
        opening, = house['openings']
        assert opening['wall'] == last['id'] and opening['at'] == (4 if reversed_wall else 6)
        assert opening['read_geometry']['from'] == [25, 9]
        assert house['rooms'][0]['polygon'] == [[0, 0], [30, 0], [30, 9], [20, 9], [20, 8], [0, 8]]
        saved = copy.deepcopy(house)
        assert not check(house, rows)['notes'] and house == saved


def test_vetoed_step_stays_whole_and_is_flagged_once():
    for veto in ('stairs', 'opening', 'order'):
        host = wall('host', (0, 8.4), (30, 8.4))
        house, rows = floor(host, wall('branch', (20, 24), (20, 8.4)))
        rows += [row((0, 8), (20, 8)), row((20, 9.3), (30, 9.3)), row((20, 8), (20, 24))]
        if veto == 'stairs':
            house['stairs'] = [{'level': 'L1', 'from': [24, 9.3], 'to': [28, 9.3], 'width': .5}]
        elif veto == 'opening':
            house['openings'] = [{'wall': 'host', 'at': 20, 'width': 2}]
        else:
            house['walls'].append(wall('parallel', (20, 8.65), (30, 8.65), src={'person': True}))
        before = copy.deepcopy(house['walls'])
        result = check(house, rows)
        assert result['flagged'] == 1 and not result['added'], result
        assert house['flags'][0]['piece'] == 'host' and house['walls'] == before
        assert not check(house, rows)['notes']


def test_small_step_is_distinct_from_door_gap_joining():
    host = wall('host', (0, 8), (30, 8))
    house, rows = floor(host, wall('branch', (20, 24), (20, 8)))
    rows += [row((0, 8), (20, 8)), row((20, 8.2), (30, 8.2)), row((20, 8), (20, 24))]
    result = check(house, rows)
    assert result['moved'] == 1 and not result['added'] and not result['flagged'], result
    assert host['to'] == [20, 8] and house['walls'][-1]['from'] == [20, 8.2]


def test_missing_wall_never_runs_beside_an_overlapping_wall():
    house, rows = floor(wall('nearby', (15, 8), (23, 8), src={'person': True}))
    report = check(house, rows + [row((0, 9.3), (30, 9.3))])
    assert not report['added'] and len(house['walls']) == 5, report


def test_disjoint_walls_share_a_drawn_line():
    for gap in (0, 5):
        first = wall('first', (0, 8.6), (12, 8.6))
        second = wall('second', (12 + gap, 8.6), (30, 8.6))
        house, rows = floor(first, second)
        assert check(house, rows + [row((0, 8), (30, 8), .7)])['moved'] == 2
        assert first['from'][1] == second['from'][1] == 8


def test_crossing_ink_supports_or_moves_a_wall():
    for at in (8, 8.8):
        host = wall('host', (0, at), (30, at))
        house, rows = floor(host)
        house['rooms'] = [{'level': 'L1', 'polygon': house['levels'][0]['outline']}]
        result = check(house, rows + [row((-1, 8), (30, 8), .95)], True)
        assert result['moved'] == (at != 8) and host['from'] == [0, 8], result
        assert not (result['flagged'] or result['removed'] or result['added']), result


def test_exterior_overlap_leaves_interior_ink_and_counts_as_evidence():
    ring = [[0, 0], [14, 0], [14, -8], [24, -8], [24, 16], [0, 16]]
    exterior = list(zip(ring, ring[1:] + ring[:1]))
    host = wall('host', (14, .8), (24, .8))
    edge = wall('edge', (2, 0), (12, 0))
    house, _ = floor(host, edge)
    house['levels'][0]['outline'] = ring
    house['walls'][:4] = [wall(f'outer-{i}', a, b, exterior=True) for i, (a, b) in enumerate(exterior)]
    rows = [row(a, b) for a, b in exterior[1:]] + [row((0, 0), (20, 0), .95)]
    result = check(house, rows, True)
    assert result['moved'] == 1 and host['from'][1] == 0, result
    assert not (result['flagged'] or result['removed'] or result['added']), result


def test_outside_ink_cannot_make_a_short_inside_run_an_addition():
    landing = wall('landing', (6, 0), (6, 24))
    house, rows = floor(landing)
    rows += [row((6, 0), (6, 24)), row((-18, 8), (6, 8)), row((0, 27), (30, 27))]
    result = check(house, rows)
    assert not result['notes'] and len(house['walls']) == 5, result


def test_clipping_keeps_disjoint_runs_and_intact_short_ink():
    outline = wc.Polygon([(0, 0), (18, 0), (18, 12), (6, 12), (6, 4),
                          (5, 4), (5, 12), (0, 12)])
    crossing = wc._Line(1, 8, -1, 20, .4, .95)
    parts = list(wc._inside_parts(crossing, outline))
    assert [(part.lo, part.hi) for part in parts] == [(0, 5), (6, 18)]
    assert all((part.thickness, part.confidence) == (.4, .95) for part in parts)
    short = wc._Line(1, 8, 2, 2.5)
    assert list(wc._inside_parts(short, outline))[0] is short
    assert not list(wc._inside_parts(wc._Line(1, 8, -.25, .25), outline))


def test_refused_move_flags_only_beyond_end_snap():
    for distance in (.3, .5, 1):
        host = wall('host', (0, 8), (30, 8))
        house, rows = floor(host)
        at = 8 + distance
        house['stairs'] = [{'level': 'L1', 'from': [10, at], 'to': [20, at], 'width': .5}]
        result = check(house, rows + [row((0, at), (30, at))])
        assert host['from'] == [0, 8] and not result['moved'], result
        assert result['flagged'] == (distance > .5), result


def test_refused_step_uses_the_distance_of_the_moving_end():
    for distance in (.3, 1):
        host = wall('host', (0, 8), (30, 8))
        house, rows = floor(host, wall('branch', (20, 24), (20, 8)))
        house['openings'] = [{'wall': 'host', 'at': 20, 'width': 2}]
        rows += [row((0, 8), (20, 8)), row((20, 8 + distance), (30, 8 + distance)),
                 row((20, 8), (20, 24))]
        result = check(house, rows)
        assert not result['moved'] and host['to'] == [30, 8], result
        assert result['flagged'] == (distance > .5), result


def test_absence_checks_only_inside_spans():
    outside = wall('outside', (2, -2), (14, -2))
    house, rows = floor(outside)
    house['rooms'] = [{'level': 'L1', 'polygon': [[0, -5], [20, -5], [20, 3], [0, 3]]}]
    for clear in (False, True):
        result = check(house, rows, clear)
        assert not result['notes'] and outside in house['walls'], result

    crossing = wall('crossing', (-40, 8), (8, 8))
    house, rows = floor(crossing)
    result = check(house, rows + [row((0, 8), (8, 8))])
    assert not result['notes'] and crossing in house['walls'], result
    result = check(house, rows)
    assert result['flagged'] == 1 and house['flags'][0]['at'] == [4, 8], result


def test_uncarried_branch_joints_survive_moves_and_steps():
    for kind in ('person', 'diagonal', 'door'):
        for stepped, stays in ((False, False), (False, True), (True, False), (True, True)):
            old, target = 11, 11.4 if stays else 12.2
            x = 30 if stepped else 14
            branch = wall('branch', (x if kind != 'diagonal' else x - 3, 2),
                          (x, target if stays else old),
                          **({'src': {'person': True}} if kind == 'person' else {}))
            host = wall('host', (0, old), (30, old))
            others = [branch, wall('junction', (7, 0), (7, old))] if stepped else [branch]
            house, rows = floor(host, *others)
            if kind == 'door':
                house['openings'].append({'wall': 'branch', 'at': 4, 'width': 2,
                                          'src': {'person': True}})
            if stepped:
                rows.append(row((0, old), (7, old)))
            rows.append(row((7 if stepped else 0, target), (30, target)))
            report = check(house, rows)
            assert report['moved'] == stays, (kind, stepped, stays, report)
            if not stays:
                assert any(f.get('piece') == 'host' for f in house['flags']), report
    host = wall('host', (0, 11), (30, 11))
    house, rows = floor(host)
    assert check(house, rows + [row((0, 12.2), (30, 12.2))])['moved'] == 1


def test_structural_corner_slack_for_moves_and_steps():
    for kind in ('exterior', 'roof_bounded', 'diagonal', 'person', 'door', 'diagonal room'):
        for stepped in (False, True):
            for offset in (.3, 1.2):
                old, target = 11, 11 + offset
                diagonal = kind in ('diagonal', 'diagonal room')
                x = (14 if diagonal else 7) if stepped else 30
                branch = wall('branch', (x - 3 if diagonal else x, 2), (x, old),
                              exterior=kind == 'exterior', role=kind,
                              src={'person': kind == 'person'})
                host = wall('host', (0, old), (30, old))
                house, rows = floor(host, branch)
                if kind == 'door':
                    house['openings'].append({'wall': 'branch', 'at': 4, 'width': 2,
                                              'src': {'person': True}})
                if kind == 'diagonal room':
                    house['rooms'].append({'level': 'L1', 'src': {'person': True},
                                           'polygon': [branch['from'], branch['to'], [x + 3, 2]]})
                cut = 7 if stepped else 0
                if stepped:
                    rows.append(row((0, old), (cut, old)))
                    if diagonal:
                        house['walls'].append(wall('junction', (cut, 24), (cut, old)))
                rows.append(row((cut, target), (30, target)))
                report = check(house, rows)
                # Only the diagonal case has a separate read branch filling the step.
                moves = offset == .3 and (kind == 'diagonal' or not stepped and kind in ('exterior', 'roof_bounded'))
                assert report['moved'] == int(moves), (kind, stepped, offset, report)
                flagged = [f for f in house.get('flags', []) if f.get('piece') == 'host']
                assert bool(flagged) == (offset > .5), (kind, stepped, offset, report)


def test_moves_and_steps_respect_deleted_lines():
    for door, stepped in ((False, False), (True, False), (False, True)):
        host = wall('host', (0, 11), (30, 11))
        house, rows = floor(host, *([wall('joint', (15, 0), (15, 11))] if stepped else []))
        if door:
            house['openings'].append({'wall': 'host', 'at': 18, 'width': 3})
        if stepped:
            rows.extend((row((0, 11), (15, 11)), row((15, 0), (15, 12.2))))
        rows.append(row((15 if stepped else 0, 12.2), (30, 12.2)))
        def deleted(wall):
            matched = all(abs(wall[key][1] - 12.2) < .001 for key in ('from', 'to'))
            return matched, float(matched), float(matched), False

        report = check(house, rows, deleted=deleted)
        assert report['moved'] == 0 and report['removed'] == (not door and not stepped), (
            door, stepped, report, house)
        assert (host in house['walls']) == (door or stepped), report
        if door or stepped:
            assert report['flagged'] == 1, report
    host = wall('aligned', (0, 12.2), (30, 12.2))
    house, rows = floor(host)
    report = check(house, rows + [row(host['from'], host['to'])], deleted=lambda w: (True, 1, 1, False))
    assert report['removed'] == 0 and host in house['walls'], report


def test_moved_wall_is_removed_only_for_a_close_deleted_target():
    for gap in (.2, .3, .9):
        moving = wall('moving', (0, 11), (30, 11))
        house, rows = floor(moving)
        target, cleared = 10.6, 10.6 - gap

        def deleted(piece):
            distance = abs(piece['from'][1] - cleared)
            matched = distance <= 1
            return matched, float(matched), float(distance <= wc.JOIN), False

        report = check(house, rows + [row((0, target), (30, target))], deleted=deleted)
        assert report['moved'] == 0 and report['removed'] == (gap <= .25), (gap, report)
        if gap > .25:
            assert moving in house['walls'] and moving['from'] == [0, 11], house['walls']
            assert [f['text'] for f in house['flags']] == [wc.RESTORE_DELETED], house['flags']


def test_moving_tip_keeps_its_diagonal_host():
    for stepped in (False, True):
        for offset, person, moves in ((1.2, False, False), (.3, False, True), (.3, True, False)):
            host = wall('diagonal', (18, 5), (28, 15), src={'person': person})
            end = 23.95 if person else 24
            moving = wall('moving', (0, 11), (end, 11))
            house, rows = floor(host, moving)
            cut = 10 if stepped else 0
            if stepped:
                house['walls'].append(wall('branch', (cut, 0), (cut, 11)))
                rows.append(row((0, 11), (cut, 11)))
            rows.append(row((cut, 11 + offset), (end, 11 + offset)))
            report = check(house, rows)
            assert report['moved'] == moves, (stepped, offset, person, report)
            if offset > .5:
                assert any(f.get('piece') == 'moving' and 'break a wall joint' in f['text']
                           for f in house['flags']), report


def test_tip_can_slide_along_a_persons_host_without_widening_the_gap():
    for stepped in (False, True):
        for gap in (.02, .05, .3):
            for offset in (.3, 1.2):
                host = wall('host', (24, 0), (24, 24), src={'person': True})
                end = 24 - gap
                moving = wall('moving', (0, 11), (end, 11))
                house, rows = floor(host, moving)
                rows.append(row(host['from'], host['to']))
                cut = 10 if stepped else 0
                if stepped:
                    house['walls'].append(wall('branch', (cut, 0), (cut, 11)))
                    rows.append(row((0, 11), (cut, 11)))
                    rows.append(row((cut, 0), (cut, 11 + offset)))
                target = 11 + offset
                report = check(house, rows + [row((cut, target), (end, target))])
                assert report['moved'] == 1 and not report['flagged'], (stepped, gap, offset, report)
                assert any(w['to'] == [end, target] for w in house['walls']), house['walls']


def test_move_and_step_do_not_widen_a_persons_branch_gap():
    for stepped in (False, True):
        for target, moves in ((10.7, not stepped), (11.3, False)):
            branch = wall('branch', (15, 0), (15, 10.8), src={'person': True})
            moving = wall('moving', (0, 11), (30, 11))
            house, rows = floor(branch, moving)
            cut = 15 if stepped else 0
            if stepped:
                rows.append(row((0, 11), (cut, 11)))
            report = check(house, rows + [row((cut, target), (30, target))])
            assert report['moved'] == moves, (stepped, target, report)
            assert any(w['id'] == 'moving~2' for w in house['walls']) == bool(stepped and moves)
            assert branch['to'] == [15, 10.8], branch


def test_moves_preserve_a_crossing_with_a_persons_branch():
    for end, target, moves in ((11.3, 11.6, 0), (11.1, 11.2, 0), (11.3, 11.2, 1)):
        for reverse in (False, True):
            branch = wall('branch', (15, 0), (15, end), src={'person': True})
            moving = wall('moving', (0, 11), (30, 11))
            pieces = [branch, moving]
            house, rows = floor(*(pieces[::-1] if reverse else pieces))
            report = check(house, rows + [row((0, target), (30, target))])
            assert report['moved'] == moves, (end, target, reverse, report)
            assert moving['from'][1] == (target if moves else 11), moving
            assert [f['text'] for f in house.get('flags', [])] == ([wc.BREAK_JOINT] if target == 11.6 else [])


def test_move_and_step_keep_a_read_wall_crossing_a_persons_diagonal():
    for stepped in (False, True):
        host = wall('diagonal', (18, 5), (28, 15), src={'person': True})
        moving = wall('moving', (0, 11), (24.3, 11))
        house, rows = floor(host, moving)
        if stepped:
            house['walls'].append(wall('junction', (10, 0), (10, 11)))
            rows.append(row((0, 11), (10, 11)))
        rows.append(row((10 if stepped else 0, 11.6), (24.3, 11.6)))
        report = check(house, rows)
        assert report['moved'] == 0, (stepped, report)
        assert moving['to'] == [24.3, 11], moving
        assert any(f['piece'] == 'moving' and f['text'] == wc.BREAK_JOINT for f in house['flags'])


def test_step_can_keep_contact_on_the_part_that_stays():
    # The diagonal meets the whole wall just left of the step. Its nearby
    # tip must not be judged against the shifted part alone.
    host = wall('diagonal', (12, 9), (14.2, 11.3), src={'person': True})
    moving = wall('moving', (0, 11), (30, 11))
    junction = wall('junction', (14, 24), (14, 11))
    house, rows = floor(host, moving, junction)
    report = check(house, rows + [row((0, 11), (14, 11)), row((14, 12.2), (30, 12.2))])
    assert report['moved'] == 1, report
    assert moving['to'] == [14, 11], moving
    assert any(w['id'] == 'moving~2' and w['to'] == [30, 12.2] for w in house['walls'])


def test_step_keeps_gap_to_a_nearby_protected_branch():
    for reverse in (False, True):
        moving = wall('moving', (0, 11), (30, 11))
        bridge = wall('bridge', (17, 0), (17, 11))
        person = wall('person', (16.97, 24), (16.97, 11.02), src={'person': True})
        walls = [moving, bridge, person]
        house, rows = floor(*(walls[::-1] if reverse else walls))
        rows.extend([row((0, 11), (17, 11)), row((17, 9.8), (30, 9.8)),
                     row(bridge['from'], bridge['to']), row(person['from'], person['to'])])
        original = copy.deepcopy(person)
        report = check(house, rows)
        assert report['moved'] == 1 and not report['flagged'], (reverse, report, house.get('flags'))
        assert moving['to'] == [17, 11] and person == original, (moving, person)
        assert any(w['id'] == 'moving~2' and w['from'] == [17, 9.8] for w in house['walls'])


def test_whole_move_cannot_turn_a_persons_tee_into_a_crossing():
    for target in (9.8, 10.7):
        branch = wall('branch', (15, 0), (15, 11), src={'person': True})
        moving = wall('moving', (0, 11), (30, 11))
        house, rows = floor(branch, moving)
        report = check(house, rows + [row((0, target), (30, target))])
        assert report['moved'] == 0 and moving['from'] == [0, 11], report
        expected = [('moving', wc.BREAK_JOINT)] if target == 9.8 else []
        assert [(f['piece'], f['text']) for f in house.get('flags', [])] == expected


def test_move_and_step_cannot_overrun_a_persons_diagonal_from_a_clean_joint():
    for stepped in (False, True):
        host = wall('diagonal', (18, 5), (28, 15), src={'person': True})
        moving = wall('moving', (0, 10), (23, 10))
        junction = [wall('junction', (10, 0), (10, 10))] if stepped else []
        house, rows = floor(host, moving, *junction)
        if stepped:
            rows.append(row((0, 10), (10, 10)))
            rows.append(row((10, 0), (10, 10)))
        rows.append(row((10 if stepped else 0, 8.6), (23, 8.6)))
        report = check(house, rows)
        assert report['moved'] == 0 and moving['to'] == [23, 10], (stepped, report)
        assert [(f['piece'], f['text']) for f in house['flags']] == [('moving', wc.BREAK_JOINT)]


def test_step_cannot_leave_a_persons_branch_sticking_through():
    branch = wall('branch', (22, 0), (22, 11), src={'person': True})
    moving = wall('moving', (0, 11), (22, 11))
    junction = wall('junction', (10, 0), (10, 11))
    house, rows = floor(branch, moving, junction)
    report = check(house, rows + [row((0, 11), (10, 11)), row((10, 9.8), (22, 9.8)),
                                  row((10, 0), (10, 11))])
    assert report['moved'] == 0 and moving['to'] == [22, 11], report
    assert [(f['piece'], f['text']) for f in house['flags']] == [('moving', wc.BREAK_JOINT)]


def test_move_and_step_cannot_increase_a_persons_existing_overrun():
    for stepped in (False, True):
        branch = wall('branch', (20, 5), (24, 11.7), src={'person': True})
        moving = wall('moving', (0, 11), (30, 11))
        junction = [wall('junction', (17, 0), (17, 11))] if stepped else []
        house, rows = floor(branch, moving, *junction)
        if stepped:
            rows.extend([row((0, 11), (17, 11)), row((17, 0), (17, 11))])
        rows.append(row((17 if stepped else 0, 9.8), (30, 9.8)))
        report = check(house, rows)
        assert report['moved'] == 0 and moving['to'] == [30, 11], (stepped, report)
        assert [(f['piece'], f['text']) for f in house['flags']] == [('moving', wc.BREAK_JOINT)]


def test_step_refuses_a_gap_beyond_a_persons_branch():
    branch = wall('branch', (17, 24), (17, 11), src={'person': True})
    moving = wall('moving', (0, 11), (30, 11))
    house, rows = floor(branch, moving)
    report = check(house, rows + [row((0, 11), (17, 11)), row((17, 9.8), (30, 9.8))])
    assert report['moved'] == 0 and moving['to'] == [30, 11], report
    assert [(f['piece'], f['text']) for f in house['flags']] == [('moving', wc.BREAK_JOINT)]


def test_step_keeps_the_offset_filled_by_a_real_branch():
    for kind in ('read', 'person', 'both'):
        moving = wall('moving', (0, 11), (30, 11))
        read = wall('read', (17, 0), (17, 11))
        person = wall('person', (17, 24), (17, 11), src={'person': True})
        target = 12.2 if kind == 'person' else 9.8
        branches = {'read': [read], 'person': [person], 'both': [read, person]}[kind]
        house, rows = floor(moving, *branches)
        rows.extend(row(branch['from'], branch['to']) for branch in branches)
        report = check(house, rows + [row((0, 11), (17, 11)), row((17, target), (30, target))])
        assert report['moved'] == 1 and not report['flagged'], (kind, report)
        assert moving['to'] == [17, 11]
        assert any(w['id'] == 'moving~2' and w['from'] == [17, target] for w in house['walls'])
        assert person['to'] == [17, 11]
        if kind != 'person':
            assert read['to'] == [17, 11]
            assert min(read['from'][1], read['to'][1]) <= target <= max(read['from'][1], read['to'][1])

    # Stretch a read branch above the old wall to reach the lower part.
    moving = wall('moving', (0, 11), (30, 11))
    branch = wall('branch', (17, 24), (17, 11))
    house, rows = floor(moving, branch)
    report = check(house, rows + [row((0, 11), (17, 11)), row((17, 9.8), (30, 9.8)),
                                  row((17, 24), (17, 11))])
    assert report['moved'] == 1 and branch['to'] == [17, 9.8], report


def test_step_refuses_a_branch_that_only_reaches_within_snap_tolerance():
    for base, target, fields, stepped in (
        ((17, 0), 11.4, {'role': 'roof_bounded'}, False),
        ((16.6, 0), 12.2, {}, True),
        ((17.47, 0), 12.2, {}, False),
    ):
        moving = wall('moving', (0, 11), (30, 11))
        branch = wall('branch', base, (17, 11), **fields)
        house, rows = floor(moving, branch)
        rows.append(row(branch['from'], branch['to']))
        report = check(house, rows + [row((0, 11), (17, 11)), row((17, target), (30, target))])
        assert report['moved'] == int(stepped), (base, target, report)
        if stepped:
            assert moving['to'] == [17, 11] and not report['flagged'], (moving, report)
        else:
            assert moving['to'] == [30, 11], moving
        if not stepped and not fields:
            assert [(f['piece'], f['text']) for f in house['flags']] == [('moving', wc.BREAK_JOINT)]


def test_off_square_branch_carries_a_step():
    for start, target, at_start in ((0, 9.8, False), (24, 9.8, False), (24, 12.2, True)):
        moving = wall('moving', (0, 11), (30, 11))
        branch = wall('branch', (17.03, start), (17, 11))
        house, rows = floor(moving, branch)
        left, right = (target, 11) if at_start else (11, target)
        rows.extend([row((0, left), (17, left)), row((17, right), (30, right)),
                     row(branch['from'], branch['to'])])
        report = check(house, rows)
        assert report['moved'] == 1 and not report['flagged'], (start, target, report)
        child, = [w for w in house['walls'] if w['id'] == 'moving~2']
        assert moving['to'] == [17, left] and child['from'] == [17, right], (moving, child)


def test_step_selects_one_branch_when_neither_already_spans():
    for target in (9.8, 12.2):
        for reverse in (False, True):
            moving = wall('moving', (0, 11), (30, 11))
            lower = wall('lower', (17.03, 0), (17, 10.9))
            upper = wall('upper', (16.97, 24), (17, 11.1))
            walls = [moving, lower, upper]
            house, rows = floor(*(walls[::-1] if reverse else walls))
            rows.extend([row((0, 11), (17, 11)), row((17, target), (30, target)),
                         row(lower['from'], lower['to']), row(upper['from'], upper['to'])])
            report = check(house, rows)
            assert report['moved'] == 1 and not report['flagged'], (target, reverse, report)
            assert (lower['to'][1], upper['to'][1]) == (11, 11), (target, reverse, walls)


def test_missing_step_branch_still_needs_clearance_and_sheet_evidence():
    for veto in (None, 'deleted', 'opening', 'stair', 'sheet', 'distance'):
        x = 17.06 if veto == 'distance' else 17.02
        run = wall('run', (0, 11), (30, 11))
        upper = wall('upper', (x, 24), (x, 11))
        house, rows = floor(run, upper)
        rows.extend([row((0, 11), (17, 11)), row((17, 9.8), (30, 9.8)),
                     row((17, 11), (17, 24))])
        options = {}
        if veto == 'deleted':
            options['deleted'] = lambda piece: (piece['from'] == [17, 0], 0, 0, False)
        elif veto == 'opening':
            house['openings'] = [{'wall': '0', 'at': 17, 'width': 2}]
        elif veto == 'stair':
            house['stairs'] = [{'level': 'L1', 'from': [17, 3], 'to': [17, 6], 'width': 2}]
        elif veto == 'sheet':
            options['additional_sheets'] = [(rows[:], lambda a, b: True)]
        report = check(house, rows + [row((17, 0), (17, 11))], **options)
        assert report['moved'] == 1 and report['added'] == int(veto is None), (veto, report)
        if veto is None:
            added, = [w for w in house['walls'] if w['id'].startswith('wall:')]
            assert added['to'] == upper['to'] == [x, 9.8], (added, upper)


def test_blank_sheet_keeps_an_undrawn_step_branch_and_flags_it():
    moving = wall('moving', (0, 11), (30, 11))
    branch = wall('branch', (17, 0), (17, 11))
    house, rows = floor(moving, branch)
    house['rooms'] = [{'level': 'L1', 'polygon': house['levels'][0]['outline']}]
    rows.extend([row((0, 11), (17, 11)), row((17, 9.8), (30, 9.8))])
    report = check(house, rows, clear=True)
    assert report['moved'] == 1 and not report['removed'], report
    assert branch in house['walls'], house['walls']
    assert [(f['piece'], f['text']) for f in house['flags']] == [('branch', wc.EMPTY_WALL)]


def test_blank_sheet_keeps_a_step_part_with_little_ink():
    moving = wall('moving', (0, 11), (30, 11))
    branch = wall('branch', (17, 0), (17, 11))
    house, rows = floor(moving, branch)
    house['rooms'] = [{'level': 'L1', 'polygon': house['levels'][0]['outline']}]
    rows.extend([row((0, 11), (2, 11)), row((17, 9.8), (30, 9.8)), row((17, 0), (17, 11))])
    report = check(house, rows, clear=True)
    assert report['moved'] == 1 and not report['removed'], report
    assert moving in house['walls'] and moving['to'] == [17, 11], house['walls']
    assert [(f['piece'], f['text']) for f in house['flags']] == [('moving', wc.EMPTY_WALL)]


def test_short_tip_cannot_overrun_a_persons_host():
    host = wall('square', (24, 0), (24, 11.4), src={'person': True})
    moving = wall('moving', (0, 11), (23.95, 11))
    house, rows = floor(host, moving)
    report = check(house, rows + [row((0, 12), (23.95, 12))])
    assert report['moved'] == 0 and report['flagged'] == 1, report
    assert moving['to'] == [23.95, 11], moving


def test_square_host_can_close_a_short_overrun():
    host = wall('square', (24, 0), (24, 11.6), role='roof_bounded')
    moving = wall('moving', (0, 11), (24, 11))
    house, rows = floor(host, moving)
    report = check(house, rows + [row((0, 12.3), (24, 12.3))])
    assert report['moved'] == 1 and moving['to'] == [24, 12.3], report


def test_parallel_host_can_close_a_short_overrun():
    for person, offset, moves in ((False, .3, 1), (True, .3, 0), (False, .6, 0)):
        moving = wall('moving', (0, 10), (14, 10))
        host = wall('host', (14, 10.3), (30, 10.3), src={'person': person})
        house, rows = floor(moving, host)
        report = check(house, rows + [row((0, 10 - offset), (14, 10 - offset))])
        assert report['moved'] == moves, (person, offset, report)
        assert moving['to'] == [14, 10 - offset * moves], moving
        assert host['from'] == [14, 10.3], host


def test_co_moving_corner_carries_original_joints_in_every_order():
    for person in (False, True):
        outcomes = []
        for order in permutations(range(3)):
            stub = wall('a-stub', (18.6, 20), (20, 20))
            vertical = wall('b-vertical', (20, 0), (20, 20))
            run = wall('c-run', (20, 20), (30, 20), src={'person': person})
            pieces = [stub, vertical, run]
            house, rows = floor(*(pieces[i] for i in order))
            report = check(house, rows + [row((18.6, 19.49), (30, 19.49)),
                                          row((19.3, 0), (19.3, 19.49))])
            if person:
                assert run['from'] == [20, 20] and run['to'] == [30, 20], run
            else:
                assert report['moved'] == 3, (order, report)
                assert run['from'] == [19.3, 19.49], run
            assert stub['to'] == vertical['to'] == run['from'], (order, pieces, report)
            outcomes.append((pieces, report))
        assert all(outcome == outcomes[0] for outcome in outcomes), outcomes


def test_roof_bounded_walls_and_separators_reserve_drawn_lines():
    for fields in ({'role': 'roof_bounded'}, {'kind': 'separator'}):
        for blocker_at in (12.21, 12.3, 12.4, 12.7):
            moving = wall('moving', (0, 11), (30, 11))
            blocker = wall('blocker', (4, blocker_at), (26, blocker_at), **fields)
            house, rows = floor(moving, blocker)
            report = check(house, rows + [row((0, 12.2), (30, 12.2))])
            moves = blocker_at == 12.7
            assert report['moved'] == moves, (fields, blocker_at, report)
            assert moving['from'][1] == (12.2 if moves else 11), moving


def test_short_tip_uses_perpendicular_opening_tolerance():
    for station, moves in ((12.4, False), (13.401, True), (11.7, True)):
        moving = wall('moving', (.1, 11), (30, 11))
        house, rows = floor(moving)
        house['openings'].append({'wall': '3', 'at': 24 - station, 'width': 2})
        report = check(house, rows + [row((.1, 12.4), (30, 12.4))])
        assert report['moved'] == moves, (station, report)
        if not moves:
            assert any(f.get('piece') == 'moving' and 'inside an opening' in f['text']
                       for f in house['flags']), report


def test_parallel_blockers_and_simultaneous_moves():
    for fields in ({'role': 'roof_bounded'}, {'kind': 'separator'}):
        for blocker_at in (11.7, 12.2):
            host = wall('host', (0, 11), (30, 11))
            house, rows = floor(host, wall('blocker', (4, blocker_at), (26, blocker_at), **fields))
            report = check(house, rows + [row((0, 12.2), (30, 12.2))])
            assert report['moved'] == 0 and report['flagged'] == 1, report
    for reverse in (False, True):
        first = wall('first', (0, 11), (30, 11))
        second = wall('second', (0, 11.6), (30, 11.6))
        house, rows = floor(*([second, first] if reverse else [first, second]))
        report = check(house, rows + [row((0, 12), (30, 12)), row((0, 12.9), (30, 12.9))])
        assert report['moved'] == 2 and first['from'][1] == 12 and second['from'][1] == 12.9, report


def test_openings_block_new_walls_and_sliding_tips():
    for station in (8, 16):
        for ends_on_host in (False, True):
            house, rows = floor(wall('host', (0, 10), (30, 10)))
            house['openings'].append({'wall': 'host', 'at': station, 'width': 2.5,
                                      'src': {'person': True}})
            rows.extend([row((0, 10), (30, 10)),
                         row((8, 0), (8, 10 if ends_on_host else 24))])
            report = check(house, rows)
            assert report['added'] == (station != 8) and report['flagged'] == (station == 8), report
    for station in (12.4, 19, 11.7):
        host = wall('host', (0, 0), (0, 24), exterior=True)
        moving = wall('moving', (0, 11), (30, 11))
        house, rows = floor(moving)
        house['walls'][3] = host
        house['openings'].append({'wall': 'host', 'at': station, 'width': 2})
        report = check(house, rows + [row((0, 12.4), (30, 12.4))])
        assert report['moved'] == (station != 12.4), report
    for station in (3.6, 6):
        moving = wall('moving', (0, 11), (30, 11))
        branch = wall('branch', (10, 0), (10, 11))
        diagonal = wall('diagonal', (8, 9.3), (12, 15.3))
        house, rows = floor(moving, branch, diagonal)
        house['openings'].append({'wall': 'diagonal', 'at': station, 'width': 2})
        rows.append(row((10, 0), (10, 12.3)))
        report = check(house, rows + [row((0, 12.3), (30, 12.3))])
        assert report['moved'] == (station != 3.6), report
        assert branch['to'] == [10, 11 if station == 3.6 else 12.3], report


def test_wall_crossing_cannot_move_into_an_opening():
    for stepped in (False, True):
        for person, kind in ((True, 'door'), (False, 'door'), (False, 'window'), (True, 'passage')):
            host = wall('host', (15, 0), (15, 24))
            moving = wall('moving', (0, 11), (30, 11))
            junction = [wall('junction', (9, 0), (9, 11))] if stepped else []
            house, rows = floor(host, moving, *junction)
            house['openings'].append({'wall': 'host', 'kind': kind, 'at': 9.2, 'width': 2.5,
                                      'src': {'person': person}})
            rows.append(row((15, 0), (15, 24)))
            if stepped:
                rows.append(row((0, 11), (9, 11)))
                rows.append(row((9, 0), (9, 11)))
            rows.append(row((9 if stepped else 0, 9.8), (30, 9.8)))
            report = check(house, rows)
            assert report['moved'] == 0 and moving['to'] == [30, 11], (stepped, person, kind, report)
            flag, = house['flags']
            assert flag['piece'] == 'moving' and 'inside an opening' in flag['text'], flag


def test_wall_crossing_can_move_clear_of_an_opening():
    for old, target in ((11, 12.2), (9.8, 11)):
        host = wall('host', (15, 0), (15, 24))
        moving = wall('moving', (0, old), (30, old))
        house, rows = floor(host, moving)
        house['openings'].append({'wall': 'host', 'kind': 'door', 'at': 9.2, 'width': 2.5,
                                  'src': {'person': True}})
        report = check(house, rows + [row((0, target), (30, target))])
        assert report['moved'] == 1 and moving['to'] == [30, target], report


def test_co_moving_walls_use_the_openings_final_position():
    for reverse in (False, True):
        for old, target in ((9.8, 11), (11, 9.8)):
            host = wall('host', (15, 0), (15, 24))
            moving = wall('moving', (15.7, old), (30, old))
            walls = [host, moving]
            house, rows = floor(*(walls[::-1] if reverse else walls))
            house['openings'].append({'wall': 'host', 'kind': 'door', 'at': 9.2, 'width': 2.5})
            report = check(house, rows + [row((16.2, 0), (16.2, 24)), row((15.7, target), (30, target))])
            assert host['from'] == [16.2, 0], (reverse, report, host)
            if target == 11:
                assert report['moved'] == 2 and moving['to'] == [30, 11], report
            else:
                assert report['moved'] == 1 and moving['to'] == [30, old], report
                assert any(f['piece'] == 'moving' and 'inside an opening' in f['text']
                           for f in house['flags']), house['flags']


def test_stretched_branch_cannot_cross_an_opening():
    for stepped in (False, True):
        moving = wall('moving', (0, 11), (30, 11))
        branch = wall('branch', (13, 0), (13, 11))
        host = wall('host', (7, 9.85), (22, 14.35))
        house, rows = floor(moving, branch, host)
        house['openings'].append({'wall': 'host', 'kind': 'window', 'at': 6.264, 'width': .4})
        rows.append(row((13, 0), (13, 11)))
        if stepped:
            rows.append(row((0, 11), (13, 11)))
        rows.append(row((13 if stepped else 0, 12.4), (30, 12.4)))
        report = check(house, rows)
        assert report['moved'] == 0 and branch['to'] == [13, 11], (stepped, report)
        assert any(f['piece'] == 'moving' and 'inside an opening' in f['text']
                   for f in house['flags']), house['flags']


def test_moving_the_opening_does_not_blame_the_wall_stretching_its_neighbour():
    for reverse in (False, True):
        host = wall('host', (13, 0), (13, 24))
        crossing = wall('crossing', (14, 9.2), (25, 9.2))
        carrier = wall('carrier', (25, 0), (25, 24))
        walls = [host, crossing, carrier]
        house, rows = floor(*(walls[::-1] if reverse else walls))
        house['openings'].append({'wall': 'host', 'kind': 'door', 'at': 9.2, 'width': 2.5})
        rows.extend([row((14.2, 0), (14.2, 24)), row((14, 9.2), (25.9, 9.2)),
                     row((25.9, 0), (25.9, 24))])
        report = check(house, rows)
        assert report['moved'] == 1 and report['flagged'] == 1, (reverse, report, house['flags'])
        assert carrier['from'] == [25.9, 0] and crossing['to'] == [25.9, 9.2], house['walls']
        assert host['from'] == [13, 0], host
        flag, = house['flags']
        assert flag['piece'] == 'host' and 'inside an opening' in flag['text'], flag


def test_crossing_wall_is_flagged_first_when_either_move_reaches_the_opening():
    for reverse in (False, True):
        host = wall('host', (13, 0), (13, 24))
        # The slope crosses just below the old doorway and inside it after the host shifts.
        crossing = wall('crossing', (2, 8.75), (27, 9.75))
        walls = [host, crossing]
        house, rows = floor(*(walls[::-1] if reverse else walls))
        house['openings'].append({'wall': 'host', 'kind': 'door', 'at': 10.2, 'width': 2})
        rows.extend([row((13.4, 0), (13.4, 24)), row((2, 10.2), (27, 10.2))])
        conflicts = []
        find_conflict = wc._tip_enters_opening

        def record_conflict(*args, **kwargs):
            conflict = find_conflict(*args, **kwargs)
            conflicts.append(conflict)
            return conflict

        with patch.object(wc, '_tip_enters_opening', record_conflict):
            report = check(house, rows)
        # The host's shorter shift is below the flagging threshold.
        assert conflicts[:2] == ['crossing', 'host'], (reverse, conflicts)
        assert report['moved'] == 0 and report['flagged'] == 1, (reverse, report)
        flag, = house['flags']
        assert flag['piece'] == 'crossing' and 'inside an opening' in flag['text'], flag


def test_attached_pieces_prevent_removal():
    for collection in ('anchors', 'items', 'devices', 'lights', 'fixtures', 'fireplaces', 'runs'):
        for attached in (False, True):
            host = wall('host', (4, 11), (24, 11))
            house, rows = floor(host)
            house['rooms'].append({'level': 'L1', 'polygon': [[0, 0], [30, 0], [30, 24], [0, 24]]})
            house[collection] = [{'host': {'wall': 'host' if attached else '0'}}]
            report = check(house, rows, clear=True)
            assert (report['removed'], report['flagged']) == (not attached, attached), (collection, report)


def test_edge_ink_and_edge_absence_use_the_same_span():
    for ink in (True, False):
        host = wall('edge', (30.3, 9), (30.3, 14))
        house, rows = floor(host)
        # The outline extends beyond this exterior edge. No drawn perimeter
        # is close enough to support the short wall.
        house['walls'][1]['from'][0] = house['walls'][1]['to'][0] = 28
        rows[1] = row((28, 0), (28, 24))
        if ink:
            rows.append(row(host['from'], host['to']))
        report = check(house, rows)
        assert report['flagged'] == (not ink) and report['removed'] == 0, report


TESTS = (
    test_whole_move_cannot_turn_a_persons_tee_into_a_crossing,
    test_move_and_step_cannot_overrun_a_persons_diagonal_from_a_clean_joint,
    test_step_cannot_leave_a_persons_branch_sticking_through,
    test_move_and_step_cannot_increase_a_persons_existing_overrun,
    test_step_refuses_a_gap_beyond_a_persons_branch,
    test_step_keeps_the_offset_filled_by_a_real_branch,
    test_step_refuses_a_branch_that_only_reaches_within_snap_tolerance,
    test_off_square_branch_carries_a_step,
    test_step_selects_one_branch_when_neither_already_spans,
    test_missing_step_branch_still_needs_clearance_and_sheet_evidence,
    test_blank_sheet_keeps_an_undrawn_step_branch_and_flags_it,
    test_blank_sheet_keeps_a_step_part_with_little_ink,
    test_moves_preserve_a_crossing_with_a_persons_branch,
    test_move_and_step_keep_a_read_wall_crossing_a_persons_diagonal,
    test_step_can_keep_contact_on_the_part_that_stays,
    test_step_keeps_gap_to_a_nearby_protected_branch,
    test_moved_wall_is_removed_only_for_a_close_deleted_target,
    test_tip_can_slide_along_a_persons_host_without_widening_the_gap,
    test_move_and_step_do_not_widen_a_persons_branch_gap,
    test_short_tip_cannot_overrun_a_persons_host,
    test_moving_tip_keeps_its_diagonal_host,
    test_square_host_can_close_a_short_overrun,
    test_parallel_host_can_close_a_short_overrun,
    test_co_moving_corner_carries_original_joints_in_every_order,
    test_roof_bounded_walls_and_separators_reserve_drawn_lines,
    test_short_tip_uses_perpendicular_opening_tolerance,
    test_structural_corner_slack_for_moves_and_steps,
    test_uncarried_branch_joints_survive_moves_and_steps,
    test_moves_and_steps_respect_deleted_lines,
    test_parallel_blockers_and_simultaneous_moves,
    test_openings_block_new_walls_and_sliding_tips,
    test_wall_crossing_cannot_move_into_an_opening,
    test_wall_crossing_can_move_clear_of_an_opening,
    test_co_moving_walls_use_the_openings_final_position,
    test_stretched_branch_cannot_cross_an_opening,
    test_moving_the_opening_does_not_blame_the_wall_stretching_its_neighbour,
    test_crossing_wall_is_flagged_first_when_either_move_reaches_the_opening,
    test_attached_pieces_prevent_removal,
    test_edge_ink_and_edge_absence_use_the_same_span,
    test_offset_and_joined_door_gap_move_openings_and_joints,
    test_unclear_exterior_and_interior,
    test_pairing_reserves_an_already_aligned_line,
    test_stair_and_room_area_veto_moves,
    test_room_cannot_fold_over_itself,
    test_question_and_removal_require_all_the_evidence,
    test_confidence_controls_move_add_and_question,
    test_missing_wall_trim_extension_and_position_flag,
    test_protection_and_flag_replacement,
    test_small_scale_fit_requires_three_spread_exterior_lines,
    test_pairing_minimizes_total_distance_and_preserves_order,
    test_concave_outline_vetoes_moving_the_whole_wall,
    test_deleted_or_hand_moved_wall_does_not_come_back,
    test_missing_wall_cannot_cross_a_stair,
    test_ink_map_respects_the_box_and_distinguishes_ink_from_paper,
    test_question_counts_all_evidence_and_spares_short_walls,
    test_missing_part_needs_its_own_ink,
    test_each_clear_sheet_must_show_the_missing_wall,
    test_sheets_register_before_pooling,
    test_stepped_wall_moves_only_the_end_with_its_opening_and_room,
    test_vetoed_step_stays_whole_and_is_flagged_once,
    test_small_step_is_distinct_from_door_gap_joining,
    test_missing_wall_never_runs_beside_an_overlapping_wall,
    test_disjoint_walls_share_a_drawn_line,
    test_crossing_ink_supports_or_moves_a_wall,
    test_exterior_overlap_leaves_interior_ink_and_counts_as_evidence,
    test_outside_ink_cannot_make_a_short_inside_run_an_addition,
    test_clipping_keeps_disjoint_runs_and_intact_short_ink,
    test_refused_move_flags_only_beyond_end_snap,
    test_refused_step_uses_the_distance_of_the_moving_end,
    test_absence_checks_only_inside_spans,
)

if __name__ == '__main__':
    for test in TESTS:
        test()
        print('  ok ', test.__name__)
    print(f'{len(TESTS)}/{len(TESTS)} passed')
