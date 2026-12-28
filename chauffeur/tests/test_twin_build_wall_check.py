"""Exercise the full rooms read, cache and publish path on an invented drawing."""

import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

from PIL import Image, ImageDraw

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_wall_check_')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services import twin_build as tb, twin_drawn_walls as drawn, twin_edit, twin_model, twin_model_ops, twin_store as ts
from services.twin_wall_check import BREAK_JOINT, FLAG_SOURCE, RESTORE_DELETED
from test_twin_build import Reader, _Crash, _fresh, _pdf
from test_twin_wall_check import floor, row, wall


def _sheet():
    _fresh()
    source = ts.save_source('drawing', 'invented.pdf', _pdf(1, 144, 144))
    ts.set_page_roles([{'source': source, 'page': 1, 'role': 'floor',
                        'level': 'First floor', 'box': None, 'building': 'house'}])
    image = Image.new('L', (620, 520), 255)
    pen = ImageDraw.Draw(image)

    def pixel(point):
        return [60 + point[0] * 16, 460 - point[1] * 16]

    for a, b in [
        ((0, 0), (30, 0)), ((30, 0), (30, 24)), ((30, 24), (0, 24)), ((0, 24), (0, 0)),
        ((0, 8), (17, 8)), ((20, 8), (30, 8)), ((12, 0), (12, 24)), ((0, 15), (12, 15)),
    ]:
        pen.line([tuple(pixel(a)), tuple(pixel(b))], fill=0, width=9)
    image.save(Path(ts.DATA_DIR) / 'sources' / source / 'master-1.png')
    image.close()
    return source, pixel


class SheetReader(Reader):
    def __init__(self, pixel, fail=False, keep_unsupported=False, move_from=8.8):
        super().__init__()
        self.pixel = pixel
        self.fail = fail
        self.keep_unsupported = keep_unsupported
        self.move_from = move_from
        self.rooms_calls = 0

    def __call__(self, kind, images, context, *, run, step):
        if kind == 'draft':
            shape, _ = floor()
            shape['levels'][0]['elevation'] = 0
            points = [[0, 0], [30, 0], [0, 24]]
            pages = [{'image': 0, 'level': 'L1', 'anchors': [
                {'at': point, 'px': [x / 620, y / 520]}
                for point in points for x, y in [self.pixel(point)]]}]
            return {'building': shape, 'pages': pages}
        if kind == 'draft_rooms':
            self.rooms_calls += 1
            if self.fail:
                return {'error': 'Invented read failure'}

            def add_person(plan):
                plan['buildings'][0]['walls'].append(
                    wall('person', (23, 14), (23, 24), state='settled', src={'person': True}))
                return plan

            ts.update_current(add_person, kind='edit')
            openings = [{'wall': 'move', 'kind': 'door', 'at': 18.5, 'width': 3, 'sill': 0, 'head': 7}]
            if self.keep_unsupported:
                openings.append({'wall': 'no-ink', 'kind': 'door', 'at': 6, 'width': 3, 'sill': 0, 'head': 7})
            return {'rooms': [], 'walls': [wall('move', (0, self.move_from), (30, self.move_from)),
                                           wall('no-ink', (16, 20), (28, 20)),
                                           wall('support', (12, 0), (12, 24))],
                    'openings': openings}
        return super().__call__(kind, images, context, run=run, step=step)


def _start(reader):
    bid = tb.start({'part': 'house'}, reader=reader, inline=True)
    assert tb.status(bid)['state'] == 'done', tb.status(bid)
    return bid


def _rooms(bid):
    build = tb._get(bid)
    step = next(s for s in build['steps'] if s['kind'] == 'draft_rooms')
    path = tb._cache_path(build, step)
    return build, step, path


def _house():
    return ts.current()['buildings'][0]


def _checked_house():
    house = _house()
    walls = {w['id']: w for w in house['walls']}
    door, = [o for o in house['openings'] if o['kind'] == 'door']
    assert abs(walls[door['wall']]['from'][1] - 8) < .1, walls[door['wall']]
    assert abs(door['read_geometry']['from'][1] - 8) < .1, door
    assert walls['person']['from'] == [23, 14] and walls['person']['to'] == [23, 24]
    assert any(not w['exterior'] and abs(w['from'][1] - 15) < .1
               and abs(w['to'][1] - 15) < .1 for w in walls.values()), walls
    assert not any(w['from'][1] == w['to'][1] == 20 for w in walls.values())
    return house


def test_detection_outside_lock_cache_resume_and_second_settle():
    source, pixel = _sheet()
    reader = SheetReader(pixel)
    real_find, real_settle = drawn.find, tb._settle
    seen = []
    crash = []

    def find(*args, **kw):
        assert not tb._LOCK._is_owned()
        start = time.perf_counter()
        rows = real_find(*args, **kw)
        seen.append(time.perf_counter() - start)
        return rows

    def settle(build, step, result, decision=None):
        if step['kind'] == 'draft_rooms':
            crash.append(build['id'])
            raise _Crash()
        return real_settle(build, step, result, decision)

    with patch.object(drawn, 'find', find), patch.object(tb, '_settle', settle):
        try:
            _start(reader)
        except _Crash:
            pass
    bid, = crash
    build, step, path = _rooms(bid)
    data = json.loads(path.read_text(encoding='utf-8'))
    page, = data['drawn_walls']
    assert page['source'] == source and page['level'] == 'L1' and page['rows']
    assert len(seen) == 1
    print(f'  detection on one synthetic floor: {seen[0]:.3f} s')
    tb._forget()
    tb.recover()
    with patch.object(drawn, 'find', side_effect=AssertionError('The cache must be reused')) as finder:
        tb.resume(bid, reader=reader, inline=True)
        assert reader.rooms_calls == 1 and not finder.called
    status = tb.status(bid)
    assert status['state'] == 'done', (status['state'], status['events'][-4:])
    first = _checked_house()
    build, step, _ = _rooms(bid)
    with ts.LIFECYCLE, tb._LOCK, patch.object(ts, 'master_image', side_effect=AssertionError):
        tb._settle(build, step, data)
    second = _checked_house()
    assert first == second, {
        key: ([p for p in first[key] if p not in second[key]], [p for p in second[key] if p not in first[key]])
        for key in ('walls', 'joints') if first[key] != second[key]
    }
    logs = [e['text'] for e in build['events'] if e['type'] == 'log']
    for verb in ('Moved', 'Added', 'Removed'):
        assert sum(text.startswith(f'{verb} 1 interior wall of the first floor') for text in logs) == 1, logs


def test_detector_error_and_legacy_cache_leave_room_read_usable():
    _, pixel = _sheet()
    reader = SheetReader(pixel)
    with patch.object(drawn, 'find', side_effect=RuntimeError('Invented detector failure')) as finder:
        bid = _start(reader)
    assert finder.call_count == 1
    build, step, path = _rooms(bid)
    data = json.loads(path.read_text(encoding='utf-8'))
    assert 'drawn_walls' not in data
    with ts.LIFECYCLE, tb._LOCK, patch.object(ts, 'master_image', side_effect=AssertionError):
        tb._settle(build, step, data)
    house = _house()
    door, = [o for o in house['openings'] if o['kind'] == 'door']
    host = next(w for w in house['walls'] if w['id'] == door['wall'])
    assert abs(host['from'][1] - 8.8) < .1
    assert not any(f.get('source') == 'drawn walls' for f in house['flags'])


def test_failed_rooms_read_never_scans_the_drawing():
    _, pixel = _sheet()
    reader = SheetReader(pixel, fail=True)
    with patch.object(drawn, 'find', side_effect=AssertionError) as finder:
        bid = tb.start({'part': 'house'}, reader=reader, inline=True)
    _, _, path = _rooms(bid)
    assert reader.rooms_calls == 1 and not finder.called and not path.exists()
    assert tb.status(bid)['state'] in ('failed', 'stopped')


def test_tombstone_prevents_a_longer_drawn_line_from_restoring_deleted_wall():
    source, pixel = _sheet()
    ts.add_tombstone({'kind': 'wall', 'level': 'L1', 'building': 'house',
                      'geometry': {'from': [3, 15], 'to': [10, 15]},
                      'src': {'sheet': source, 'page': 1, 'step': 'draft_rooms-1'}})
    _start(SheetReader(pixel))
    assert not any(w['from'][1] == w['to'][1] == 15 for w in _house()['walls'])


def test_person_moving_a_wall_clears_its_review_flag():
    _, pixel = _sheet()
    _start(SheetReader(pixel, keep_unsupported=True))
    flag, = [f for f in _house()['flags'] if f.get('source') == 'drawn walls']
    assert flag['text'] == 'The drawing shows no wall here. Check it.'
    model, _ = twin_model_ops.apply(ts.current_model(), {
        'building': 'house', 'op': 'move_wall', 'wall': flag['piece'], 'by': -.5})
    house = model['buildings'][0]
    assert not any(f.get('piece') == flag['piece'] and f.get('source') == 'drawn walls'
                   for f in house['flags'])


def test_replay_preserves_a_door_wall_moved_more_than_a_foot():
    _, pixel = _sheet()
    bid = _start(SheetReader(pixel, move_from=9.3))
    before = _checked_house()
    build, step, path = _rooms(bid)
    data = json.loads(path.read_text(encoding='utf-8'))
    with ts.LIFECYCLE, tb._LOCK:
        tb._settle(build, step, data)
    after = _checked_house()
    assert before == after, [key for key in before if before[key] != after.get(key)]


def test_cached_sheet_records_keep_their_own_registration_and_vote():
    _fresh()
    _, exterior = floor()
    reg = tb.twin_register.make(.0625, origin_px=(60, 460))

    def page(number, dx, dy, lines):
        def pixel(point):
            return tb.twin_register.invert(reg, (point[0] + dx, point[1] + dy))
        return {'source': 'invented', 'page': number, 'level': 'L1', 'ink': {},
                'rows': [{**r, 'from': pixel(r['from']), 'to': pixel(r['to']),
                          'thickness': r['thickness'] / reg['scale']} for r in exterior + lines]}

    build = {}
    step = {'id': 'draft_rooms-1', 'level': 'L1', 'source': 'invented', 'page': 1}
    common = [row((0, 8), (30, 8), .7)]
    missing = row((0, 15), (30, 15))
    framing = page(2, -1, 1, common + [missing])
    with patch.object(ts, 'registration', return_value=reg), patch.object(
            drawn, 'ink_reader', return_value=lambda a, b, scale: (True, False)):
        for show_wall in (False, True):
            house, _ = floor(wall('host', (0, 8.6), (30, 8.6)))
            architectural = page(1, 1, -1, common + ([missing] if show_wall else []))
            report = tb._apply_drawn_walls(house, build, step, [architectural, framing])
            assert report['moved'] == 1 and report['added'] == show_wall and not report['flagged']
            assert house['walls'][4]['from'] == [0, 8]
            if show_wall:
                assert house['walls'][-1]['from'] == [0, 15]


def test_stepped_wall_survives_cache_restart_and_edits_to_either_piece():
    for edit_index in (0, 1):
        _, pixel = _sheet()
        _, exterior = floor()
        ink = exterior + [row((0, 8), (20, 8)), row((20, 9.2), (30, 9.2)),
                          row((20, 8), (20, 24))]

        class StepReader(SheetReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'draft_rooms':
                    return {'rooms': [], 'walls': [wall('host', (0, 8.5), (30, 8.5)),
                                                   wall('branch', (20, 24), (20, 8.5))],
                            'openings': [{'wall': 'host', 'kind': 'door', 'at': 25, 'width': 3,
                                          'sill': 0, 'head': 7}]}
                return super().__call__(kind, images, context, run=run, step=step)

        pixels = [{**r, 'from': pixel(r['from']), 'to': pixel(r['to']), 'thickness': 8} for r in ink]
        real_settle = tb._settle
        builds = []

        def crash_at_rooms(build, step, result, decision=None):
            if step['kind'] == 'draft_rooms':
                builds.append(build['id'])
                raise _Crash()
            return real_settle(build, step, result, decision)

        reader = StepReader(pixel)
        with patch.object(drawn, 'find', return_value=pixels), patch.object(tb, '_settle', crash_at_rooms):
            try:
                _start(reader)
            except _Crash:
                pass
        bid, = builds
        tb._forget()
        tb.recover()
        with patch.object(drawn, 'find', side_effect=AssertionError('The cache must be reused')) as finder:
            tb.resume(bid, reader=reader, inline=True)
            assert not finder.called
        assert tb.status(bid)['state'] == 'done'
        first = _house()

        def portions(house):
            return sorted((w for w in house['walls'] if not w['exterior']
                           and w['from'][1] == w['to'][1]), key=lambda w: w['from'][1])

        left, right = portions(first)
        assert sorted([left['from'], left['to']]) == [[0, 8], [20, 8]]
        assert sorted([right['from'], right['to']]) == [[20, 9.2], [30, 9.2]]
        assert any(o['wall'] == right['id'] and o['kind'] == 'door' for o in first['openings'])

        build, step, path = _rooms(bid)
        data = json.loads(path.read_text(encoding='utf-8'))
        with ts.LIFECYCLE, tb._LOCK:
            tb._settle(build, step, data)
        after = _house()
        assert first == after, [(key, [p for p in first[key] if p not in after[key]],
                                [p for p in after[key] if p not in first[key]])
                               for key in ('walls', 'openings', 'joints') if first[key] != after[key]]

        edited_id = (left, right)[edit_index]['id']
        model, _ = twin_model_ops.apply(ts.current_model(), {
            'building': 'house', 'op': 'move_wall', 'wall': edited_id, 'by': -.15})
        ts.update_model(lambda _: model, kind='edit')
        edited = _house()
        assert any(w['id'] == edited_id and w.get('src', {}).get('person') for w in edited['walls'])
        tb._forget()
        tb.recover()
        build, step, _ = _rooms(bid)
        with ts.LIFECYCLE, tb._LOCK:
            tb._settle(build, step, data)
        assert _house() == edited


class PortionsReader(SheetReader):
    def __init__(self, pixel, y, split, rooms=False):
        super().__init__(pixel)
        self.y = y
        self.split = split
        self.rooms = rooms

    def __call__(self, kind, images, context, *, run, step):
        if kind != 'draft_rooms':
            return super().__call__(kind, images, context, run=run, step=step)
        walls = [wall('run', (0, self.y), (30, self.y))]
        if self.split:
            walls.append(wall('branch', (18, 24), (18, self.y)))
        rooms = [{'id': side, 'name': side.title(), 'level': 'L1',
                  'polygon': [[a, self.y], [b, self.y], [b, 24], [a, 24]]}
                 for side, a, b in [('west', 0, 18), ('east', 18, 30)]] if self.rooms else []
        return {'walls': walls, 'rooms': rooms, 'openings': [
            {'wall': 'run', 'kind': 'door', 'at': at, 'width': 2, 'sill': 0, 'head': 7}
            for at in (5, 25) if self.split]}


def _portion_drawing(pixel, mode):
    _, outside = floor()
    if mode == 'step':
        inside = [row((0, 10), (18, 10)), row((18, 11.1), (30, 11.1)), row((18, 10), (18, 24))]
    else:
        inside = [row((0, 10), (30, 10))]
        if mode == 'tee':
            inside.append(row((18, 10), (18, 24)))
    return [{**r, 'from': pixel(r['from']), 'to': pixel(r['to']), 'thickness': 8}
            for r in outside + inside]


def _run_portions():
    return sorted((w for w in _house()['walls'] if not w['exterior']
                   and abs(w['from'][1] - w['to'][1]) < .01),
                  key=lambda w: min(w['from'][0], w['to'][0]))


def test_small_move_at_exterior_corner_keeps_published_room_closed():
    _, pixel = _sheet()
    outline = [[0, 0], [30, 0], [30, 24], [-3, 24], [-3, 8.3], [0, 8.3]]
    edges = list(zip(outline, outline[1:] + outline[:1]))

    class CornerReader(SheetReader):
        def __call__(self, kind, images, context, *, run, step):
            if kind == 'draft':
                result = super().__call__(kind, images, context, run=run, step=step)
                result['building']['levels'][0]['outline'] = outline
                result['building']['walls'] = [
                    wall(str(i), a, b, exterior=True) for i, (a, b) in enumerate(edges)]
                return result
            if kind == 'draft_rooms':
                return {'walls': [wall('partition', (0, 8.3), (30, 8.3))],
                        'rooms': [{'id': 'lower', 'name': 'Lower room', 'level': 'L1',
                                   'polygon': [[0, 0], [30, 0], [30, 8.3], [0, 8.3]]}],
                        'openings': []}
            return super().__call__(kind, images, context, run=run, step=step)

    ink = [{**row(a, b), 'from': pixel(a), 'to': pixel(b), 'thickness': 8}
           for a, b in edges + [((0, 8), (30, 8))]]
    with patch.object(drawn, 'find', return_value=ink):
        _start(CornerReader(pixel))

    house = _house()
    partition, = _run_portions()
    assert abs(partition['read_geometry']['from'][1] - 8.3) < .01, partition
    assert abs(partition['from'][1] - 8) < .1, partition
    assert any(r['name'] == 'Lower room' for r in house['rooms']), house['rooms']
    assert not any(f['text'] == twin_model.NOT_CLOSED for f in house.get('flags', [])), house.get('flags')
    exterior_joints = {j for w in house['walls'] if w['exterior'] for j in w['joints']}
    assert set(partition['joints']) <= exterior_joints, partition


def test_deleted_whole_wall_is_not_moved_back_on_reread():
    _, pixel = _sheet()
    with patch.object(drawn, 'find', return_value=_portion_drawing(pixel, 'whole')):
        _start(PortionsReader(pixel, 10, False))
        host, = _run_portions()
        twin_edit.save({'op': 'delete', 'building': 'house', 'id': host['id']}, 'test')
        _start(PortionsReader(pixel, 11.3, False))
    assert not _run_portions(), _run_portions()


class FloorReader(SheetReader):
    def __init__(self, pixel, walls, rooms=(), openings=(), draft_walls=()):
        super().__init__(pixel)
        self.draft_walls = draft_walls
        self.result = {'walls': walls, 'rooms': list(rooms), 'openings': list(openings)}

    def __call__(self, kind, images, context, *, run, step):
        if kind == 'draft_rooms':
            return self.result
        result = super().__call__(kind, images, context, run=run, step=step)
        if kind == 'draft':
            result['building']['walls'].extend(self.draft_walls)
        return result


def _ink(pixel, *edges):
    _, outside = floor()
    return [{**r, 'from': pixel(r['from']), 'to': pixel(r['to']), 'thickness': 8}
            for r in outside + [row(a, b) for a, b in edges]]


def _room(name, *points):
    return {'id': name, 'name': name, 'level': 'L1', 'polygon': [list(p) for p in points]}


def test_short_wall_still_moves_after_a_person_adds_a_door_to_its_host():
    _, pixel = _sheet()
    walls = [wall('host', (18, 0), (18, 24)), wall('short', (0, 11), (17.95, 11))]
    ink = _ink(pixel, ((18, 0), (18, 24)), ((0, 12.2), (17.95, 12.2)))

    with patch.object(drawn, 'find', return_value=ink):
        _start(FloorReader(pixel, walls))
        short, = _run_portions()
        assert abs(short['from'][1] - 12.2) < .01, short
        host, = [w for w in _house()['walls'] if w['from'] == [18, 0] and w['to'][0] == 18]
        twin_edit.save({'op': 'add_opening', 'building': 'house', 'wall': host['id'],
                        'kind': 'door', 'at': 3, 'width': 2}, 'test')
        _start(FloorReader(pixel, walls))

    short, = _run_portions()
    assert abs(short['from'][1] - 12.2) < .01, short
    door, = _house()['openings']
    assert door['src']['person'], door
    assert not any(f.get('source') == 'drawn walls' for f in _house().get('flags', [])), _house()['flags']


def test_kept_wall_beside_a_deleted_wall_survives_repeated_reads():
    _, pixel = _sheet()
    walls = [wall('deleted', (0, 10), (30, 10)), wall('kept', (0, 11.3), (30, 11.3))]
    rooms = [_room('Lower', (0, 0), (30, 0), (30, 11.3), (0, 11.3)),
             _room('Upper', (0, 11.3), (30, 11.3), (30, 24), (0, 24))]
    ink = _ink(pixel, ((0, 10.9), (30, 10.9)))

    with patch.object(drawn, 'find', return_value=ink):
        _start(FloorReader(pixel, walls))
        deleted, kept = sorted(_run_portions(), key=lambda w: w['from'][1])
        assert deleted['from'][1] == 10 and abs(kept['from'][1] - 10.9) < .01, (deleted, kept)
        twin_edit.save({'op': 'delete', 'building': 'house', 'id': deleted['id']}, 'test')
        for _ in range(2):
            _start(FloorReader(pixel, walls, rooms))
            parts = _run_portions()
            assert len(parts) == 1 and abs(parts[0]['from'][1] - 11.3) < .01, parts
            house = _house()
            assert {r['name'] for r in house['rooms']} == {'Lower', 'Upper'}, house['rooms']
            assert any(f['text'] == 'Moving this wall onto the drawing would restore a deleted wall.'
                       for f in house.get('flags', [])), house.get('flags')


def test_crossing_a_persons_wall_keeps_three_rooms_without_room_reads():
    _, pixel = _sheet()
    read = wall('read', (0, 11), (30, 11))
    ink = _ink(pixel, ((0, 12), (30, 12)))

    class PersonReader(FloorReader):
        def __call__(self, kind, images, context, *, run, step):
            if kind == 'draft_rooms':
                twin_edit.save({'op': 'add_wall', 'building': 'house', 'level': 'L1',
                                'from': [15, 0], 'to': [15, 11.5]}, 'test')
            return super().__call__(kind, images, context, run=run, step=step)

    with patch.object(drawn, 'find', return_value=ink):
        _start(PersonReader(pixel, [read]))

    house = _house()
    partition, = _run_portions()
    assert partition['from'][1] == partition['to'][1] == 11, partition
    assert len(house['rooms']) == 3, house['rooms']
    assert any(f['text'] == BREAK_JOINT and f.get('piece') == partition['id']
               for f in house['flags']), house['flags']


def test_refused_step_keeps_three_rooms_closed_on_reread():
    for start, target in ((0, 12.2), (24, 9.8)):
        _, pixel = _sheet()
        read = wall('read', (0, 11), (30, 11))
        ink = _ink(pixel, ((0, 11), (17, 11)), ((17, target), (30, target)),
                   ((17, start), (17, 11)))

        class PersonReader(FloorReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'draft_rooms':
                    twin_edit.save({'op': 'add_wall', 'building': 'house', 'level': 'L1',
                                    'from': [17, start], 'to': [17, 11]}, 'test')
                return super().__call__(kind, images, context, run=run, step=step)

        with patch.object(drawn, 'find', return_value=ink):
            for reader in (PersonReader, FloorReader, FloorReader):
                _start(reader(pixel, [read]))
                house = _house()
                assert len(house['rooms']) == 3, (start, reader, house['rooms'])
                parts = _run_portions()
                assert parts and all(w['from'][1] == w['to'][1] == 11 for w in parts), parts
                assert not any(f['text'] == twin_model.NOT_CLOSED for f in house['flags']), house['flags']
                assert any(f['text'] == BREAK_JOINT and f.get('piece') in {w['id'] for w in parts}
                           for f in house['flags']), house['flags']


def test_off_square_branch_keeps_three_rooms_closed_on_reread():
    for start, offset, target, at_start, stepped in (
        (0, .03, 9.8, False, True),
        (24, .03, 9.8, False, True),
        (24, .03, 12.2, True, True),
        (0, .47, 12.2, False, False),
    ):
        _, pixel = _sheet()
        read = wall('read', (0, 11), (30, 11))
        branch = wall('branch', (17 + offset, start), (17, 11))
        left, right = (target, 11) if at_start else (11, target)
        ink = _ink(pixel, ((0, left), (17, left)), ((17, right), (30, right)),
                   (branch['from'], branch['to']))

        with patch.object(drawn, 'find', return_value=ink):
            for repeat in range(3):
                _start(FloorReader(pixel, [read, branch]))
                house = _house()
                case = (start, offset, target, repeat)
                assert len(house['rooms']) == 3, (case, house['rooms'], house['flags'])
                parts = _run_portions()
                levels = sorted({(w['from'][1], w['to'][1]) for w in parts})
                assert levels == (sorted([(left, left), (right, right)]) if stepped else [(11, 11)]), (
                    case, parts)
                assert not any(f['text'] == twin_model.NOT_CLOSED for f in house['flags']), (
                    case, house['flags'])
                flags = [f['text'] for f in house['flags'] if f.get('source') == FLAG_SOURCE]
                assert flags == ([] if stepped else [BREAK_JOINT]), (case, flags)


def test_two_branches_share_one_step_without_publishing_a_sliver():
    cases = [(17, 11, target, upper, lower, 3)
             for target in (9.8, 12.2)
             for upper, lower in ((.03, .03), (.03, 0), (0, .03), (.03, -.03))]
    # The longer drawn part can pull the whole run over before it gets split.
    cases.append((18, 9.7, 11, -.06, -.13, 1))
    for cut, left, right, upper_lean, lower_lean, reads in cases:
        for reverse in (False, True):
            _, pixel = _sheet()
            walls = [wall('read', (0, 11), (30, 11)),
                     wall('upper', (cut + upper_lean, 24), (cut, 11)),
                     wall('lower', (cut + lower_lean, 0), (cut, 11))]
            ink = _ink(pixel, ((0, left), (cut, left)), ((cut, right), (30, right)),
                       *((w['from'], w['to']) for w in walls[1:]))
            with patch.object(drawn, 'find', return_value=ink):
                for repeat in range(reads):
                    _start(FloorReader(pixel, walls[::-1] if reverse else walls))
                    house = _house()
                    case = (cut, left, right, upper_lean, lower_lean, reverse, repeat)
                    parts = _run_portions()
                    levels = {(round(w['from'][1], 7), round(w['to'][1], 7)) for w in parts}
                    assert levels == {(left, left), (right, right)}, (case, parts)
                    assert len(house['rooms']) == 4, (case, house['rooms'])
                    flags = [f for f in house['flags']
                             if f.get('source') == FLAG_SOURCE or f['text'] == twin_model.NOT_CLOSED]
                    assert not flags, (case, flags)


def test_two_steps_survive_a_nearby_branch_tip():
    for levels in ((9.8, 10.4, 11), (12.2, 11.6, 11)):
        for offset_side in (0, 24):
            for reverse in (False, True):
                _, pixel = _sheet()
                walls = [wall('read', (0, 11), (30, 11))]
                for cut in (12, 21):
                    for side in (0, 24):
                        tip = cut + .03 if cut == 12 and side == offset_side else cut
                        walls.append(wall(f'branch-{cut}-{side}', (cut, side), (tip, 11)))
                spans = list(zip((0, 12, 21), (12, 21, 30), levels))
                ink = _ink(pixel, *[((lo, y), (hi, y)) for lo, hi, y in spans],
                           *((w['from'], w['to']) for w in walls[1:]))
                with patch.object(drawn, 'find', return_value=ink):
                    _start(FloorReader(pixel, walls[::-1] if reverse else walls))
                house = _house()
                case = (levels, offset_side, reverse)
                parts = [w for w in _run_portions() if abs(w['from'][0] - w['to'][0]) > 1]
                assert [(round(w['from'][1], 7), round(w['to'][1], 7)) for w in parts] == [
                    (y, y) for y in levels], (case, parts)
                flags = [f for f in house['flags']
                         if f.get('source') == FLAG_SOURCE or f['text'] == twin_model.NOT_CLOSED]
                assert len(house['rooms']) == 6 and not flags, (case, house['rooms'], flags)


def test_step_adds_the_missing_half_of_a_crossing_wall():
    for offset, lean in ((.02, .03), (.02, 0), (0, .03), (0, -.03), (.001, .03), (.001, -.03)):
        for reverse in (False, True):
            _, pixel = _sheet()
            x = 17
            read_x = x + offset
            walls = [wall('read', (0, 11), (30, 11)),
                     wall('upper', (read_x + lean, 24), (read_x, 11))]
            ink = _ink(pixel, ((0, 11), (x, 11)), ((x, 9.8), (30, 9.8)),
                       ((x, 24), (x, 11)), ((x, 0), (x, 11)))
            with patch.object(drawn, 'find', return_value=ink):
                _start(FloorReader(pixel, walls[::-1] if reverse else walls))
            house = _house()
            case = (offset, lean, reverse)
            flags = [f for f in house['flags']
                     if f.get('source') == FLAG_SOURCE or f['text'] == twin_model.NOT_CLOSED]
            assert len(house['rooms']) == 4 and not flags, (case, house['rooms'], flags)
            parts = [w for w in _run_portions() if abs(w['from'][0] - w['to'][0]) > 1]
            assert [(round(w['from'][1], 7), round(w['to'][1], 7)) for w in parts] == [
                (11, 11), (9.8, 9.8)], (case, parts)


def test_reread_does_not_move_a_crossing_wall_through_a_persons_door():
    _, pixel = _sheet()
    host = wall('host', (15, 0), (15, 24))
    read = wall('read', (0, 11), (30, 11))

    with patch.object(drawn, 'find', return_value=_ink(pixel, ((15, 0), (15, 24)))):
        _start(FloorReader(pixel, [host]))
    published, = [w for w in _house()['walls'] if not w['exterior']]
    twin_edit.save({'op': 'add_opening', 'building': 'house', 'wall': published['id'],
                    'kind': 'door', 'at': 9.2, 'width': 2.5}, 'test')
    before, = _house()['openings']

    ink = _ink(pixel, ((15, 0), (15, 24)), ((0, 9.8), (30, 9.8)))
    with patch.object(drawn, 'find', return_value=ink):
        _start(FloorReader(pixel, [host, read]))

    parts = _run_portions()
    assert parts and all(w['from'][1] == w['to'][1] == 11 for w in parts), parts
    house = _house()
    after, = house['openings']
    assert after == before, (before, after)
    assert any('inside an opening' in f['text'] and f.get('piece') in {w['id'] for w in parts}
               for f in house['flags']), house['flags']


def test_reread_does_not_move_a_wall_through_a_door_in_its_branch():
    _, pixel = _sheet()
    walls = [wall('moving', (5, 11), (25, 11)), wall('branch', (15, 0), (15, 11)),
             wall('left', (5, 0), (5, 24)), wall('right', (25, 0), (25, 24))]

    def ink(at):
        return _ink(pixel, ((5, at), (25, at)),
                    *((w['from'], w['to']) for w in walls[1:]))

    with patch.object(drawn, 'find', return_value=ink(11)):
        _start(FloorReader(pixel, walls))
    branch, = [w for w in _house()['walls'] if w['from'] == [15, 0] and w['to'] == [15, 11]]
    twin_edit.save({'op': 'add_opening', 'building': 'house', 'wall': branch['id'],
                    'kind': 'door', 'at': 9.2, 'width': 2.5}, 'test')

    with patch.object(drawn, 'find', return_value=ink(9.8)):
        _start(FloorReader(pixel, walls))

    partitions = _run_portions()
    assert partitions and all(w['from'][1] == w['to'][1] == 11 for w in partitions), partitions
    house = _house()
    door, = [o for o in house['openings'] if o['kind'] == 'door']
    assert door['wall'] == branch['id'] and door['src']['person'], door
    assert door['at'] == 9.2 and door['width'] == 2.5, door
    assert any(f['text'] == BREAK_JOINT and f.get('piece') in {w['id'] for w in partitions}
               for f in house['flags']), house['flags']


def test_deleted_wall_protects_a_neighbour_only_where_the_read_covers_it():
    for original, neighbour_from, keep in (
            (wall('partial', (0, 10), (14, 10)), 14, False),
            (wall('crossing', (15, 9.1), (15, 10.9)), 0, False),
            (wall('whole', (0, 10), (30, 10)), 0, True)):
        _, pixel = _sheet()
        ink = _ink(pixel, ((0, 10), (30, 10)))

        def assert_result():
            house = _house()
            interior = [w for w in house['walls'] if not w['exterior']]
            assert len(interior) == int(keep), (original, interior)
            if keep:
                kept, = interior
                assert all(abs(kept[end][1] - 11.3) < .01 for end in ('from', 'to')), kept
                assert any(f['text'] == RESTORE_DELETED and f.get('piece') == kept['id']
                           for f in house['flags']), house['flags']

        with patch.object(drawn, 'find', return_value=ink):
            _start(FloorReader(pixel, [wall('deleted', (0, 10), (30, 10))]))
            deleted, = _run_portions()
            twin_edit.save({'op': 'delete', 'building': 'house', 'id': deleted['id']}, 'test')
            neighbour = wall('neighbour', (neighbour_from, 11.3), (30, 11.3))
            for _ in range(2):
                bid = _start(FloorReader(pixel, [original, neighbour]))
                assert_result()

        build, step, path = _rooms(bid)
        data = json.loads(path.read_text(encoding='utf-8'))
        with ts.LIFECYCLE, tb._LOCK, patch.object(tb, '_published_wall_check', return_value=None):
            tb._settle(build, step, data)
        assert_result()


def test_short_wall_kept_beside_deleted_line_has_a_flag():
    _, pixel = _sheet()
    initial = wall('deleted', (8, 10), (9.8, 10))
    with patch.object(drawn, 'find', return_value=_ink(pixel, ((8, 10), (9.8, 10)))):
        _start(FloorReader(pixel, [initial]))
    deleted, = _run_portions()
    twin_edit.save({'op': 'delete', 'building': 'house', 'id': deleted['id']}, 'test')
    read = wall('read', (8, 11.3), (9.8, 11.3))
    with patch.object(drawn, 'find', return_value=_ink(pixel, ((8, 10.3), (9.8, 10.3)))):
        _start(FloorReader(pixel, [read]))

    kept, = _run_portions()
    assert kept['from'][1] == kept['to'][1] == 11.3, kept
    assert any(f['text'] == RESTORE_DELETED and f.get('piece') == kept['id']
               for f in _house()['flags']), _house()['flags']


def test_read_with_the_deleted_wall_keeps_its_neighbour_on_reread_and_replay():
    for keep_y, delete_y in ((9.7, 11.3), (12.2, 10.9)):
        for with_rooms in (False, True):
            _, pixel = _sheet()
            walls = [wall('kept', (0, keep_y), (30, keep_y)),
                     wall('deleted', (0, delete_y), (30, delete_y))]
            rooms = [_room('Lower', (0, 0), (30, 0), (30, keep_y), (0, keep_y)),
                     _room('Upper', (0, keep_y), (30, keep_y), (30, 24), (0, 24))] if with_rooms else []
            ink = _ink(pixel, ((0, 10.9), (30, 10.9)))

            def assert_kept():
                kept, = _run_portions()
                assert kept['kind'] == 'solid' and all(abs(kept[end][1] - keep_y) < .01
                                                       for end in ('from', 'to')), kept
                house = _house()
                assert len(house['rooms']) == 2, house['rooms']
                if with_rooms:
                    assert {r['name'] for r in house['rooms']} == {'Lower', 'Upper'}, house['rooms']
                assert any(f['text'] == RESTORE_DELETED and f.get('piece') == kept['id']
                           for f in house['flags']), house['flags']

            with patch.object(drawn, 'find', return_value=ink):
                _start(FloorReader(pixel, walls))
                deleted, = [w for w in _run_portions() if abs(w['from'][1] - 10.9) < .01]
                twin_edit.save({'op': 'delete', 'building': 'house', 'id': deleted['id']}, 'test')
                for _ in range(3):
                    bid = _start(FloorReader(pixel, walls, rooms))
                    assert_kept()

            build, step, path = _rooms(bid)
            data = json.loads(path.read_text(encoding='utf-8'))
            with ts.LIFECYCLE, tb._LOCK:
                tb._settle(build, step, data)
            assert_kept()


def test_partially_deleted_line_keeps_the_reread_wall_and_rooms():
    _, pixel = _sheet()

    def reader(y, split):
        spans = [(0, 8), (8, 30)] if split else [(0, 30)]
        walls = [wall(f'run-{a}', (a, y), (b, y)) for a, b in spans]
        walls.append(wall('branch', (8, 0), (8, 24)))
        rooms = [_room(name, (x0, y0), (x1, y0), (x1, y1), (x0, y1))
                 for name, x0, x1, y0, y1 in (('SW', 0, 8, 0, y), ('SE', 8, 30, 0, y),
                                               ('NW', 0, 8, y, 24), ('NE', 8, 30, y, 24))]
        return FloorReader(pixel, walls, rooms)

    ink = _ink(pixel, ((0, 10), (30, 10)), ((8, 0), (8, 24)))
    with patch.object(drawn, 'find', return_value=ink):
        _start(reader(10, True))
        short, long = _run_portions()
        assert (short['to'][0], long['from'][0]) == (8, 8), (short, long)
        twin_edit.save({'op': 'delete', 'building': 'house', 'id': short['id']}, 'test')
        _start(reader(10.6, False))

    house = _house()
    parts = _run_portions()
    assert parts and abs(parts[-1]['to'][0] - 30) < .01, parts
    assert all(abs(w['from'][1] - 10.6) < .1 for w in parts), parts
    assert len(house['rooms']) == 4, house['rooms']
    assert not any(f['text'] == twin_model.NOT_CLOSED for f in house.get('flags', [])), house.get('flags')
    assert any('restore a deleted wall' in f['text'] for f in house.get('flags', [])), house.get('flags')


def test_partially_deleted_tee_keeps_the_long_half_on_an_offset_reread():
    _, pixel = _sheet()
    ink = _ink(pixel, ((0, 10), (30, 10)), ((18, 10), (18, 24)))
    with patch.object(drawn, 'find', return_value=ink):
        _start(FloorReader(pixel, [wall('run', (0, 10), (30, 10)), wall('branch', (18, 10), (18, 24))]))
        kept, short = _run_portions()
        assert (kept['to'][0], short['from'][0]) == (18, 18), (kept, short)
        twin_edit.save({'op': 'delete', 'building': 'house', 'id': short['id']}, 'test')
        _start(FloorReader(pixel, [wall('run', (0, 11.3), (30, 11.3)),
                                   wall('branch', (18, 11.3), (18, 24))]))

    parts = _run_portions()
    assert parts and parts[0]['from'][0] == 0 and parts[0]['to'][0] >= 18, parts
    assert any('restore a deleted wall' in f['text'] for f in _house().get('flags', [])), _house()


def test_deletion_coverage_combines_distinct_spans_without_counting_duplicates():
    for cleared_to in (23, 24):
        _, pixel = _sheet()
        ink = _ink(pixel, ((0, 10), (30, 10)))
        walls = [wall(f'run-{a}', (a, 10), (b, 10))
                 for a, b in ((0, 12), (12, cleared_to), (cleared_to, 30))]
        with patch.object(drawn, 'find', return_value=ink):
            _start(FloorReader(pixel, walls))
            first, second, _ = _run_portions()
            for piece in (first, second):
                twin_edit.save({'op': 'delete', 'building': 'house', 'id': piece['id']}, 'test')
            _start(FloorReader(pixel, [wall('reread', (0, 11.3), (30, 11.3))]))

        parts = _run_portions()
        assert bool(parts) == (cleared_to < 24), (cleared_to, parts)


def test_diagonal_joint_veto_keeps_published_rooms_closed():
    _, pixel = _sheet()
    walls = [wall('diagonal', (14, 0), (30, 16)), wall('moving', (0, 10), (24, 10))]
    rooms = [_room('Lower', (0, 0), (14, 0), (24, 10), (0, 10)),
             _room('Upper', (0, 10), (24, 10), (30, 16), (30, 24), (0, 24))]
    ink = _ink(pixel, ((0, 11.2), (24, 11.2)))
    with patch.object(drawn, 'find', return_value=ink):
        _start(FloorReader(pixel, walls, rooms))

    house = _house()
    moving, = _run_portions()
    assert moving['to'] == [24, 10], moving
    assert not any(w['kind'] == 'separator' for w in house['walls']), house['walls']
    assert any('break a wall joint' in f['text'] for f in house.get('flags', [])), house.get('flags')


def test_parallel_run_moves_and_keeps_published_rooms_closed():
    _, pixel = _sheet()
    walls = [wall('left', (0, 10), (14, 10)), wall('right', (14, 10.3), (30, 10.3)),
             wall('branch', (14, 10), (14, 24))]
    rooms = [_room('Lower', (0, 0), (30, 0), (30, 10.3), (14, 10.3), (14, 10), (0, 10)),
             _room('Upper left', (0, 10), (14, 10), (14, 24), (0, 24)),
             _room('Upper right', (14, 10.3), (30, 10.3), (30, 24), (14, 24))]
    ink = _ink(pixel, ((0, 9.7), (14, 9.7)), ((14, 10.3), (30, 10.3)), ((14, 9.7), (14, 24)))
    with patch.object(drawn, 'find', return_value=ink):
        _start(FloorReader(pixel, walls, rooms))

    house = _house()
    left, right = _run_portions()
    assert abs(left['from'][1] - 9.7) < .1 and abs(right['from'][1] - 10.3) < .1, (left, right)
    assert {r['name'] for r in house['rooms']} == {r['name'] for r in rooms}, house['rooms']
    assert not any(f['text'] == twin_model.NOT_CLOSED for f in house.get('flags', [])), house.get('flags')


def test_co_moving_corner_keeps_published_rooms_closed():
    rooms = [_room('Bottom left', (0, 0), (20, 0), (20, 20), (0, 20)),
             _room('Bottom right', (20, 0), (30, 0), (30, 20), (20, 20)),
             _room('Top left', (0, 20), (18.6, 20), (18.6, 24), (0, 24)),
             _room('Top right', (18.6, 20), (30, 20), (30, 24), (18.6, 24))]
    for person in (False, True):
        _, pixel = _sheet()
        walls = [wall('stub', (18.6, 20), (20, 20)), wall('vertical', (20, 0), (20, 20)),
                 wall('left', (0, 20), (18.6, 20)), wall('branch', (18.6, 20), (18.6, 24))]
        run = wall('run', (20, 20), (30, 20), src={'person': person})
        if not person:
            walls.append(run)

        class CornerReader(FloorReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'draft_rooms' and person:
                    def add_run(plan):
                        plan['buildings'][0]['walls'].append(person_run)
                        return plan

                    ts.update_current(add_run, kind='edit')
                return super().__call__(kind, images, context, run=run, step=step)

        person_run = {**run, 'state': 'settled'}
        ink = _ink(pixel, ((0, 19.49), (30, 19.49)), ((19.3, 0), (19.3, 19.49)),
                   ((18.6, 19.49), (18.6, 24)))
        with patch.object(drawn, 'find', return_value=ink):
            _start(CornerReader(pixel, walls, rooms))

        house = _house()
        station = 20 if person else 19.3
        vertical, = [w for w in house['walls'] if not w['exterior'] and
                     abs(w['from'][0] - station) < .1 and abs(w['to'][0] - station) < .1]
        left, stub, right = _run_portions()
        assert stub['joints'][1] == vertical['joints'][1] == right['joints'][0], (stub, vertical, right)
        if person:
            assert right['id'] == 'run' and right['src']['person'], right
            assert right['from'] == [20, 20] and right['to'] == [30, 20], right
        else:
            assert all(abs(w['from'][1] - 19.49) < .1 for w in (left, stub, right)), (left, stub, right)
        assert {r['name'] for r in house['rooms']} == {r['name'] for r in rooms}, house['rooms']
        assert not any(f['text'] == twin_model.NOT_CLOSED for f in house.get('flags', [])), house.get('flags')


def test_roof_bounded_wall_reserves_its_drawn_line_in_a_build():
    _, pixel = _sheet()
    moving = wall('moving', (0, 11), (30, 11))
    blocker = wall('blocker', (4, 12.4), (26, 12.4), role='roof_bounded')
    with patch.object(drawn, 'find', return_value=_ink(pixel, ((0, 12.2), (30, 12.2)))):
        _start(FloorReader(pixel, [moving], draft_walls=[blocker]))

    parts = _run_portions()
    assert any(w.get('role') == 'roof_bounded' for w in parts), parts
    moving, = [w for w in parts if w.get('role') != 'roof_bounded']
    assert abs(moving['from'][1] - 11) < .01, moving


def test_published_short_tip_does_not_move_into_a_door():
    _, pixel = _sheet()
    walls = [wall('moving', (4, 11), (30, 11)), wall('host', (3.9, 0), (3.9, 24))]
    door = {'wall': 'host', 'kind': 'door', 'at': 12.4, 'width': 2, 'sill': 0, 'head': 7}
    ink = _ink(pixel, ((4, 12.4), (30, 12.4)), ((3.9, 0), (3.9, 24)))
    with patch.object(drawn, 'find', return_value=ink):
        _start(FloorReader(pixel, walls, openings=[door]))

    moving, = _run_portions()
    assert abs(moving['from'][1] - 11) < .01, moving
    assert any('inside an opening' in f['text'] for f in _house().get('flags', [])), _house()


def test_deleting_either_half_keeps_the_other_on_reread_and_replay():
    for mode in ('step', 'tee'):
        for delete_index in (0, 1):
            _, pixel = _sheet()
            with patch.object(drawn, 'find', return_value=_portion_drawing(pixel, mode)):
                _start(PortionsReader(pixel, 10, True, rooms=True))
                pieces = _run_portions()
                assert len(pieces) == 2, (mode, pieces)
                deleted, kept = pieces[delete_index], pieces[1 - delete_index]
                room_name = ('East', 'West')[delete_index]
                room, = [r for r in _house()['rooms'] if r['name'] == room_name]
                twin_edit.save({'op': 'set', 'piece': room['id'], 'field': 'name', 'value': 'Reading room'}, 'test')
                twin_edit.save({'op': 'set', 'piece': kept['id'], 'field': 'thickness', 'value': .65}, 'test')
                twin_edit.save({'op': 'delete', 'building': 'house', 'id': deleted['id']}, 'test')
                stone, = [t for t in ts.tombstones() if t['kind'] == 'wall']
                assert sorted(p[0] for p in stone['read_geometry'].values()) == sorted(
                    deleted[k][0] for k in ('from', 'to')), (mode, stone)
                door, = [o for o in _house()['openings'] if o['wall'] == kept['id']]
                bid = _start(PortionsReader(pixel, 9.9, True, rooms=True))
            actual, = _run_portions()
            assert actual['id'] == kept['id'] and actual['thickness'] == .65, (mode, deleted, kept, actual)
            assert sorted(actual[k][0] for k in ('from', 'to')) == sorted(kept[k][0] for k in ('from', 'to'))
            assert [o['id'] for o in _house()['openings'] if o['wall'] == kept['id']] == [door['id']]
            assert any(r['id'] == room['id'] and r['name'] == 'Reading room' for r in _house()['rooms']), (
                mode, delete_index, room, _house()['rooms'])
            build, step, path = _rooms(bid)
            data = json.loads(path.read_text(encoding='utf-8'))
            before = _house()
            with ts.LIFECYCLE, tb._LOCK:
                tb._settle(build, step, data)
            assert _house() == before


def test_changed_registration_does_not_duplicate_the_step_connection():
    source, pixel = _sheet()
    with patch.object(drawn, 'find', return_value=_portion_drawing(pixel, 'step')):
        bid = _start(PortionsReader(pixel, 10, True))
    assert len(_run_portions()) == 2
    build, step, path = _rooms(bid)
    data = json.loads(path.read_text(encoding='utf-8'))
    reg = ts.registration(source, 1, 'L1')
    ts.set_registration(source, 1, 'L1', {**reg, 'offset': [reg['offset'][0], reg['offset'][1] + .2]})
    before = _house()
    with ts.LIFECYCLE, tb._LOCK:
        tb._settle(build, step, data)
    assert len(_run_portions()) == 2, _run_portions()
    connection = [w for w in _house()['walls']
                  if not w['exterior'] and w['from'][0] == w['to'][0] == 18
                  and abs(w['from'][1] - w['to'][1]) < 2]
    assert len(connection) == 1, connection
    assert _house() == before


def test_draft_carrier_replay_after_wall_check():
    for start, end, y in ((3, 27, 9.25), (0, 30, 8.5)):
        _, pixel = _sheet()
        read = wall('run', (start, y), (end, y))
        door = dict(wall='run', kind='door', at=10, width=3, sill=0, head=7)
        with patch.object(drawn, 'find', return_value=_ink(pixel, ((start, 8), (end, 8)))):
            class DraftDoorReader(FloorReader):
                def __call__(self, kind, images, context, *, run, step):
                    result = super().__call__(kind, images, context, run=run, step=step)
                    if kind == 'draft':
                        result['building']['openings'].append(dict(door, id='draft-door'))
                    return result
            bid = _start(DraftDoorReader(pixel, [read], openings=[door], draft_walls=[read]))
        before = _house()
        assert all(o['state'] == 'settled' for o in before['openings']), before['openings']
        host = next(w for w in before['walls'] if w['id'] == before['openings'][0]['wall'])
        assert abs(host['from'][1] - 8) < .01, host
        build, step, path = _rooms(bid)
        data = json.loads(path.read_text(encoding='utf-8'))
        with ts.LIFECYCLE, tb._LOCK, patch.object(tb, '_published_wall_check', return_value=None):
            tb._settle(build, step, data)
        assert _house() == before, [key for key in before if before[key] != _house().get(key)]
        assert all(o['state'] == 'settled' for o in _house()['openings'])


TESTS = (
    test_draft_carrier_replay_after_wall_check,
    test_refused_step_keeps_three_rooms_closed_on_reread,
    test_off_square_branch_keeps_three_rooms_closed_on_reread,
    test_two_branches_share_one_step_without_publishing_a_sliver,
    test_two_steps_survive_a_nearby_branch_tip,
    test_step_adds_the_missing_half_of_a_crossing_wall,
    test_reread_does_not_move_a_crossing_wall_through_a_persons_door,
    test_reread_does_not_move_a_wall_through_a_door_in_its_branch,
    test_deleted_wall_protects_a_neighbour_only_where_the_read_covers_it,
    test_crossing_a_persons_wall_keeps_three_rooms_without_room_reads,
    test_short_wall_kept_beside_deleted_line_has_a_flag,
    test_read_with_the_deleted_wall_keeps_its_neighbour_on_reread_and_replay,
    test_partially_deleted_line_keeps_the_reread_wall_and_rooms,
    test_partially_deleted_tee_keeps_the_long_half_on_an_offset_reread,
    test_deletion_coverage_combines_distinct_spans_without_counting_duplicates,
    test_diagonal_joint_veto_keeps_published_rooms_closed,
    test_parallel_run_moves_and_keeps_published_rooms_closed,
    test_co_moving_corner_keeps_published_rooms_closed,
    test_roof_bounded_wall_reserves_its_drawn_line_in_a_build,
    test_published_short_tip_does_not_move_into_a_door,
    test_small_move_at_exterior_corner_keeps_published_room_closed,
    test_deleted_whole_wall_is_not_moved_back_on_reread,
    test_short_wall_still_moves_after_a_person_adds_a_door_to_its_host,
    test_kept_wall_beside_a_deleted_wall_survives_repeated_reads,
    test_deleting_either_half_keeps_the_other_on_reread_and_replay,
    test_changed_registration_does_not_duplicate_the_step_connection,
    test_detection_outside_lock_cache_resume_and_second_settle,
    test_detector_error_and_legacy_cache_leave_room_read_usable,
    test_failed_rooms_read_never_scans_the_drawing,
    test_tombstone_prevents_a_longer_drawn_line_from_restoring_deleted_wall,
    test_person_moving_a_wall_clears_its_review_flag,
    test_replay_preserves_a_door_wall_moved_more_than_a_foot,
    test_cached_sheet_records_keep_their_own_registration_and_vote,
    test_stepped_wall_survives_cache_restart_and_edits_to_either_piece,
)

if __name__ == '__main__':
    for test in TESTS:
        test()
        print('  ok ', test.__name__)
    print(f'{len(TESTS)}/{len(TESTS)} passed')
