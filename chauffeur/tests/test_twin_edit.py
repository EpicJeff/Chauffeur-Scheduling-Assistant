"""Hand edits for the house editor (spec docs/superpowers/specs/
2026-11-07-house-editor-design.md sections 6, 7.3; plan
docs/superpowers/plans/2026-11-07-house-editor-slice-1.md Task 9 and its
review amendment): one set of edit operations shared by the editor's cards,
plan view, pauses and Argyle's house_design tool. Every changed piece is
marked as the person's, deletions leave tombstones, and a registration change
moves every piece read from that sheet.

Run from chauffeur/:  python tests/test_twin_edit.py
"""
import copy
import json
import os
import shutil
import sys
import tempfile

os.environ.setdefault('CHAUFFEUR_DATA_DIR', tempfile.mkdtemp(prefix='chauffeur_twin_edit_'))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import storage  # noqa: E402
from services import twin_edit  # noqa: E402
from services import twin_plan as tp  # noqa: E402
from services import twin_register as tr  # noqa: E402
from services import twin_store as ts  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'twin_edit_house.plan.json')


def check(cond, msg):
    # Local on purpose: tests/harness.py stubs storage.get_settings.
    if not cond:
        raise AssertionError(msg)


def close(a, b, tol=1e-6):
    return len(a) == len(b) and all(abs(x - y) <= tol for x, y in zip(a, b))


def expect_value_error(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError('expected ValueError')


def house():
    with open(FIXTURE, encoding='utf-8') as f:
        return tp.normalize(json.load(f))[0]


def piece(plan, pid):
    b = plan['buildings'][0]
    for kind in ('walls', 'openings', 'rooms', 'stairs'):
        for item in b.get(kind) or []:
            if item.get('id') == pid:
                return item
    for s in b['roof']['sections']:
        if s['id'] == pid:
            return s
    return None


def walls(plan, level):
    return [w for w in plan['buildings'][0]['walls'] if w['level'] == level]


def _seed():
    storage.patch_settings({'house_twin': None})
    shutil.rmtree(ts.DATA_DIR, ignore_errors=True)
    ts.push_round(house(), 'build')


def scenario_editable_fields_are_pinned():
    check(twin_edit.EDITABLE == {
        'wall': ('height', 'thickness', 'exterior', 'cladding_split'),
        'opening': ('width', 'sill', 'head', 'kind', 'panels', 'at', 'shutters', 'unit_widths', 'unit_types', 'transom'),
        'room': ('name', 'ha_area', 'floor_offset_ft', 'flat_ceiling', 'porch_beam'),
        'porch': ('flat_ceiling', 'porch_beam'),
        'roof': ('kind', 'pitch', 'plate', 'overhang', 'ridge', 'low_side', 'ends', 'gable_ends', 'gambrel'),
        'chimney': ('at', 'size_ft', 'top_ft', 'material', 'cap'),
        'building': ('name', 'position', 'rotation', 'base'),
        'level': ('name', 'elevation', 'ceiling', 'cladding_split')}, twin_edit.EDITABLE)


def scenario_set_pitch_marks_the_person():
    before = house()
    plan, summary = twin_edit.apply(before, {'op': 'set', 'piece': 'roof-1', 'field': 'pitch', 'value': 8})
    s = piece(plan, 'roof-1')
    check(s['pitch'] == 8 and s['pitch_source'] == 'person' and s['src']['person'] is True, s)
    check(s['src'].get('sheet') == 'sheetC', 'provenance kept alongside the person mark')
    check(piece(before, 'roof-1')['pitch'] == 6, 'apply never mutates its input')
    check(summary.startswith('Set ') and 'pitch' in summary.lower(), summary)


def scenario_unknown_field_or_piece_is_refused():
    expect_value_error(lambda: twin_edit.apply(house(), {'op': 'set', 'piece': 'wall-1', 'field': 'from', 'value': [0, 0]}))
    expect_value_error(lambda: twin_edit.apply(house(), {'op': 'set', 'piece': 'wall-99', 'field': 'height', 'value': 9}))
    expect_value_error(lambda: twin_edit.apply(house(), {'op': 'teleport', 'piece': 'wall-1'}))
    expect_value_error(lambda: twin_edit.apply(house(), {'op': 'set', 'piece': 'wall-1', 'field': 'height', 'value': -3}))


def scenario_move_wall_and_room_and_section():
    plan, _ = twin_edit.apply(house(), {'op': 'move', 'piece': 'wall-2', 'by': [1, 0]})
    w = piece(plan, 'wall-2')
    check(w['from'] == [41, 0] and w['to'] == [41, 30] and w['src']['person'] is True, w)
    plan, _ = twin_edit.apply(house(), {'op': 'move', 'piece': 'room-1', 'by': [0, 2]})
    check(piece(plan, 'room-1')['polygon'][0] == [0, 2], piece(plan, 'room-1'))
    plan, _ = twin_edit.apply(house(), {'op': 'move', 'piece': 'roof-1', 'by': [-1, 0]})
    check(piece(plan, 'roof-1')['rect'] == [-1, 0, 39, 30], piece(plan, 'roof-1'))


def scenario_move_slides_an_opening_along_its_wall():
    plan, summary = twin_edit.apply(house(), {'op': 'move', 'piece': 'opening-1', 'by': [2, 5]})
    check(piece(plan, 'opening-1')['at'] == 12, 'projected onto the wall: only the along-wall part counts')
    plan, _ = twin_edit.apply(house(), {'op': 'move', 'piece': 'opening-1', 'by': [100, 0]})
    o = piece(plan, 'opening-1')
    check(o['at'] + o['width'] / 2 <= 40, 'an opening never slides off its wall')


def scenario_rotate_building_and_accept_ghosts():
    plan, summary = twin_edit.apply(house(), {'op': 'rotate', 'building': 'house', 'to': 90})
    check(plan['buildings'][0]['rotation'] == 90 and 'turned' in summary.lower(), summary)
    plan, _ = twin_edit.apply(house(), {'op': 'accept', 'pieces': ['opening-2']})
    check(piece(plan, 'opening-2')['state'] == 'settled', piece(plan, 'opening-2'))


def scenario_add_wall_and_opening():
    plan, _ = twin_edit.apply(house(), {'op': 'add_wall', 'building': 'house', 'level': 'L1',
                                        'from': [20, 0], 'to': [20, 30]})
    added = [w for w in walls(plan, 'L1') if w['from'] == [20, 0]]
    check(len(added) == 1 and added[0]['src'] == {'person': True} and added[0]['state'] == 'settled', added)
    wid = added[0]['id']
    plan, _ = twin_edit.apply(plan, {'op': 'add_opening', 'wall': wid, 'at': 15, 'kind': 'door', 'width': 3})
    check(any(o['wall'] == wid and o['kind'] == 'door' for o in plan['buildings'][0]['openings']), 'door added')


def scenario_openings_fit_short_walls():
    from services import twin_model_bridge as bridge
    for length in (2, 1.5, .5, .3, 6):
        plan = house()
        wall = plan['buildings'][0]['walls'][0]
        wall['to'] = [wall['from'][0] + length, wall['from'][1]]
        plan['buildings'][0]['openings'] = []
        model, _ = bridge.assemble(plan)
        for source in (plan, model):
            for kind, default in (('door', 3), ('window', 4)):
                # Explicit identity takes the native-op path, as imported models do.
                for extra in ({}, {'id': 'short-opening'}):
                    edit = {'op': 'add_opening', 'wall': wall['id'], 'building': plan['buildings'][0]['id'],
                            'kind': kind, 'at': length / 2, **extra}
                    if length < .5:
                        expect_value_error(lambda: twin_edit.apply(source, edit))
                        continue
                    changed, _ = twin_edit.apply(source, edit)
                    opening = changed['buildings'][0]['openings'][-1]
                    check(opening['width'] == min(default, length) and opening['at'] == length / 2, opening)
                    try:
                        twin_edit.apply(source, {**edit, 'width': length + 1})
                    except ValueError as exc:
                        check(str(exc) == f'The {kind} does not fit on that wall there. Pick a longer stretch of wall.', str(exc))
                    else:
                        raise AssertionError('oversized explicit width must be refused')
        if length == 2:
            changed, _ = twin_edit.apply(model, {'op': 'add_opening', 'wall': wall['id'], 'kind': 'door', 'at': 1, 'width': 1})
            opening = changed['buildings'][0]['openings'][-1]
            changed, _ = twin_edit.apply(changed, {'op': 'resize_opening', 'id': opening['id'], 'building': changed['buildings'][0]['id'], 'width': 2, 'at': 1})
            check(changed['buildings'][0]['openings'][-1]['width'] == 2, 'resize reaches both wall ends')


def scenario_door_leaves_and_legacy_glass():
    from services import twin_model_bridge as bridge, twin_objects
    base = house()
    building = base['buildings'][0]
    building['openings'] = []
    for kind in ('door', 'window'):
        base, _ = twin_edit.apply(base, {'op': 'add_opening', 'id': 'leaves-test-' + kind,
            'building': building['id'], 'wall': building['walls'][0]['id'], 'at': 3 if kind == 'door' else 8, 'kind': kind})
    building = base['buildings'][0]
    door = piece(base, 'leaves-test-door')
    window = piece(base, 'leaves-test-window')
    door['glass'] = 'half'
    door.pop('door_style', None)
    model, _ = bridge.assemble(base)
    for source in (base, model):
        for identity in ('piece', 'id'):
            for pid, value in ((door['id'], 4), (window['id'], 6)):
                changed, _ = twin_edit.apply(source, {'op': 'set', identity: pid, 'building': building['id'], 'field': 'panels', 'value': value})
                check(piece(changed, pid)['panels'] == value, 'leaf/unit edit')
            try:
                twin_edit.apply(source, {'op': 'set', identity: door['id'], 'building': building['id'], 'field': 'panels', 'value': 5})
            except ValueError as exc:
                check(str(exc) == 'A door has 1 to 4 leaves.', str(exc))
            else:
                raise AssertionError('five leaves must be refused')
        for edit in ({'op': 'set', 'field': 'door_style', 'value': 'flush'},
                     {'op': 'set_object', 'properties': {'door_style': 'flush'}}):
            changed, _ = twin_edit.apply(source, {**edit, 'id': door['id'], 'building': building['id']})
            check(piece(changed, door['id'])['door_style'] == 'flush' and 'glass' not in piece(changed, door['id']), 'style clears legacy glass')
        for pid, value in ((door['id'], 4), (window['id'], 6)):
            changed, _ = twin_edit.apply(source, {'op': 'set_object', 'id': pid, 'building': building['id'], 'properties': {'panels': value}})
            check(piece(changed, pid)['panels'] == value, 'set_object leaf/unit edit')
        for edit in ({'op': 'set_object', 'id': door['id'], 'properties': {'panels': 5}},
                     {'op': 'add_opening', 'wall': building['walls'][0]['id'], 'kind': 'door', 'at': 20, 'panels': 5},
                     {'op': 'add_opening', 'id': 'five-leaves', 'wall': building['walls'][0]['id'], 'kind': 'door', 'at': 20, 'panels': 5}):
            try:
                twin_edit.apply(source, {**edit, 'building': building['id']})
            except ValueError as exc:
                check(str(exc) == 'A door has 1 to 4 leaves.', str(exc))
            else:
                raise AssertionError('five leaves must be refused on every write path')
    for kind in ('door', 'window'):
        candidate = {'kind': kind}
        if kind == 'door':
            try:
                twin_objects.update(candidate, {'panels': 5}, opening=True)
            except ValueError as exc:
                check(str(exc) == 'A door has 1 to 4 leaves.', str(exc))
            else:
                raise AssertionError('native five leaves must be refused')
        else:
            twin_objects.update(candidate, {'panels': 6}, opening=True)
            check(candidate['panels'] == 6, 'native windows retain unlimited units')
    old = copy.deepcopy(base)
    piece(old, door['id'])['panels'] = 7
    check(piece(tp.normalize(old)[0], door['id'])['panels'] == 7, 'old saved counts still load')
    _seed()
    ts.push_round(base, 'build')
    previous, count = ts.current_id(), len(ts.rounds())
    twin_edit.save({'op': 'set_object', 'building': building['id'], 'id': door['id'], 'properties': {'door_style': 'half_lite'}}, 'p1')
    check(len(ts.rounds()) == count + 1 and 'glass' not in piece(ts.current(), door['id']), 'one style edit clears legacy glass')
    ts.revert(previous)
    restored = piece(ts.current(), door['id'])
    check(restored.get('glass') == 'half' and 'door_style' not in restored, 'one undo restores legacy glass')


def _window_kind_transition(connected):
    from services import twin_model_bridge as bridge
    base = house()
    window = next(o for o in base['buildings'][0]['openings'] if o['kind'] == 'window')
    window['panels'] = 6
    pid, bid = window['id'], base['buildings'][0]['id']
    source = bridge.assemble(base)[0] if connected else base
    for identity in ('piece', 'id'):
        before = copy.deepcopy(source)
        try:
            twin_edit.apply(source, {'op': 'set', identity: pid, 'building': bid, 'field': 'kind', 'value': 'door'})
        except ValueError as exc:
            check(str(exc) == 'A door has 1 to 4 leaves.', str(exc))
        else:
            raise AssertionError('window with six units must not become a six-leaf door')
        check(source == before, 'refused kind change leaves input intact')
    for count in (1, 4):
        valid = copy.deepcopy(base)
        piece(valid, pid)['panels'] = count
        if connected:
            valid = bridge.assemble(valid)[0]
        changed, _ = twin_edit.apply(valid, {'op': 'set', 'id': pid, 'building': bid, 'field': 'kind', 'value': 'door'})
        check(piece(changed, pid)['kind'] == 'door' and piece(changed, pid)['panels'] == count, 'valid leaf count still converts')


def scenario_flat_window_to_door_leaf_limit():
    _window_kind_transition(False)


def scenario_connected_window_to_door_leaf_limit():
    _window_kind_transition(True)


def scenario_set_object_window_to_door_leaf_limit():
    from services import twin_model_bridge as bridge, twin_objects
    base = house()
    window = next(o for o in base['buildings'][0]['openings'] if o['kind'] == 'window')
    window['panels'] = 6
    pid, bid = window['id'], base['buildings'][0]['id']
    model, _ = bridge.assemble(base)
    for changes in ({'kind': 'door'}, {'kind': 'door', 'panels': 6}, {'panels': 6, 'kind': 'door'}):
        for source in (base, model):
            before = copy.deepcopy(source)
            try:
                twin_edit.apply(source, {'op': 'set_object', 'id': pid, 'building': bid, 'properties': changes})
            except ValueError as exc:
                check(str(exc) == 'A door has 1 to 4 leaves.', str(exc))
            else:
                raise AssertionError('set_object must validate final door leaf count')
            check(source == before, 'refused set_object leaves input intact')
        candidate = {'kind': 'window', 'panels': 6}
        try:
            twin_objects.update(candidate, changes, opening=True)
        except ValueError as exc:
            check(str(exc) == 'A door has 1 to 4 leaves.', str(exc))
        else:
            raise AssertionError('native update must validate final door leaf count')
        check(candidate == {'kind': 'window', 'panels': 6}, 'native refusal is atomic')
    # Both key orders can repair the count while changing kind in one edit.
    for changes in ({'kind': 'door', 'panels': 4}, {'panels': 4, 'kind': 'door'}):
        for source in (base, model):
            changed, _ = twin_edit.apply(source, {'op': 'set_object', 'id': pid, 'building': bid, 'properties': changes})
            check(piece(changed, pid)['kind'] == 'door' and piece(changed, pid)['panels'] == 4, 'atomic count repair')
    # Unrelated edits to old saved doors remain allowed.
    candidate = {'kind': 'door', 'panels': 7}
    twin_objects.update(candidate, {'door_style': 'flush'}, opening=True)
    check(candidate['panels'] == 7, 'legacy saved counts are not newly rejected')


def scenario_window_properties_validation_and_kind_change():
    from services import twin_objects
    window = {'kind': 'window', 'window_type': 'casement', 'grille': 'colonial',
              'grille_rows': 2, 'grille_cols': 3}
    for field, value in [('window_type', 'slider'), ('grille', 'prairie'),
                         ('grille_rows', 0), ('grille_cols', 12)]:
        candidate = copy.deepcopy(window)
        twin_objects.update(candidate, {field: value}, opening=True)
        check(candidate[field] == value, field)
    for field in ('grille_rows', 'grille_cols'):
        candidate = copy.deepcopy(window)
        twin_objects.update(candidate, {field: 2.0}, opening=True)
        check(candidate[field] == 2 and type(candidate[field]) is int, 'whole-number float stored as int')
    for changes in ({'grille_rows': 13}, {'grille_cols': -1}, {'grille_rows': 1.5},
                    {'grille_rows': True}, {'window_type': 'unknown'}, {'grille': 'unknown'}):
        candidate = copy.deepcopy(window)
        try:
            twin_objects.update(candidate, changes, opening=True)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid window property accepted')
        check(candidate == window, 'refused edit is atomic')
    for field in ('window_type', 'grille', 'grille_rows', 'grille_cols'):
        try:
            twin_objects.update({'kind': 'door'}, {field: window[field]}, opening=True)
        except ValueError:
            pass
        else:
            raise AssertionError('window property accepted on door')
    candidate = copy.deepcopy(window)
    twin_objects.update(candidate, {'kind': 'door'}, opening=True)
    check(candidate == {'kind': 'door'}, 'kind switch drops all window fields')
    base = house()
    building = base['buildings'][0]
    original = next(o for o in building['openings'] if o['kind'] == 'window')
    original.update(window)
    original['panels'] = 1
    for edit in ({'op': 'set', 'field': 'kind', 'value': 'door'},
                 {'op': 'set_object', 'properties': {'kind': 'door'}}):
        changed, _ = twin_edit.apply(base, {**edit, 'building': building['id'], 'id': original['id']})
        actual = piece(changed, original['id'])
        check(all(f not in actual for f in window if f != 'kind'), 'both edit paths drop window fields')


def scenario_door_style_schema_validation():
    from services import twin_model_bridge as bridge, twin_objects
    styles = ['six_panel', 'two_panel', 'three_panel', 'four_panel', 'five_panel',
              'flush', 'full_lite', 'half_lite', 'fifteen_lite', 'louvered']
    check(twin_objects.SCHEMA['opening']['door_style']['choices'] == styles, 'style order')
    plan = house()
    building = plan['buildings'][0]
    wall = building['walls'][0]
    base, _ = twin_edit.apply(plan, {'op': 'add_opening', 'id': 'styled-door',
        'building': building['id'], 'wall': wall['id'], 'at': 3, 'kind': 'door', 'door_style': 'two_panel'})
    check(piece(base, 'styled-door')['door_style'] == 'two_panel', 'add accepts style')
    model, _ = bridge.assemble(base)
    for source in (base, model):
        for style in styles:
            for edit in ({'op': 'set', 'field': 'door_style', 'value': style},
                         {'op': 'set_object', 'properties': {'door_style': style}}):
                changed, _ = twin_edit.apply(source, {**edit, 'building': building['id'], 'id': 'styled-door'})
                check(piece(changed, 'styled-door')['door_style'] == style, style)
        for value in ('unknown', None, [], 12):
            for edit in ({'op': 'set', 'field': 'door_style', 'value': value},
                         {'op': 'set_object', 'properties': {'door_style': value}}):
                expect_value_error(lambda: twin_edit.apply(source, {**edit, 'building': building['id'], 'id': 'styled-door'}))
    candidate = {'kind': 'window'}
    try:
        twin_objects.update(candidate, {'door_style': 'flush'}, opening=True)
    except ValueError as exc:
        check(str(exc) == 'Door style belongs to a door.', str(exc))
    else:
        raise AssertionError('door style on a window must be refused')


def scenario_registration_moves_every_piece_from_that_sheet():
    before = house()
    old = tr.make(0.05, origin_px=(100, 100))
    new = dict(old, offset=[old['offset'][0] + 1.0, old['offset'][1]])
    plan, _ = twin_edit.apply(before, {'op': 'registration', 'source': 'sheetB', 'page': 2, 'level': 'L2',
                                       'reg': new, 'from_reg': old})
    for w in walls(plan, 'L2'):
        b = piece(before, w['id'])
        check(close(w['from'], [b['from'][0] + 1, b['from'][1]], 1e-6) and close(w['to'], [b['to'][0] + 1, b['to'][1]], 1e-6),
              w['id'])
    check(walls(plan, 'L1') == walls(before, 'L1'), 'other sheets untouched')


def scenario_save_logs_fixes_and_a_plain_summary():
    _seed()
    out = twin_edit.save({'op': 'set', 'piece': 'opening-1', 'field': 'width', 'value': 4}, 'p1')
    check(out['summary'].startswith('Set ') and "4'-0\"" in out['summary'], out)
    check(ts.current_id() == out['round'] and ts.rounds()[-1]['kind'] == 'edit', ts.rounds()[-1])
    check(ts.fixes()[-1]['round'] == out['round'], ts.fixes())
    check(piece(ts.current(), 'opening-1')['width'] == 4, 'saved')


def scenario_delete_leaves_a_tombstone():
    _seed()
    out = twin_edit.save({'op': 'delete', 'piece': 'wall-5'}, 'p1')
    check(piece(ts.current(), 'wall-5') is None, 'deleted')
    t = ts.tombstones()[-1]
    check(t['kind'] == 'wall' and t['level'] == 'L2' and t['src']['step'] == 'walls:L2:upper', t)
    check(t['geometry']['from'] == [5, 5] and t['geometry']['to'] == [35, 5], t)
    check('Removed' in out['summary'] or 'Deleted' in out['summary'], out)


def scenario_registration_save_updates_the_store():
    import io as _io
    import pypdfium2 as pdfium
    storage.patch_settings({'house_twin': None})
    shutil.rmtree(ts.DATA_DIR, ignore_errors=True)
    doc = pdfium.PdfDocument.new()
    for _ in range(2):
        doc.new_page(1224, 792)
    buf = _io.BytesIO()
    doc.save(buf)
    sid = ts.save_source('drawing', 'upper.pdf', buf.getvalue())
    plan = json.loads(json.dumps(house()).replace('"sheetB"', json.dumps(sid)))
    ts.push_round(plan, 'build')
    ts.set_registration(sid, 2, 'L2', tr.make(0.05, origin_px=(100, 100)))
    new = tr.make(0.05, origin_px=(100, 100), offset=(1.0, 0))
    twin_edit.save({'op': 'registration', 'source': sid, 'page': 2, 'level': 'L2', 'reg': new}, 'p1')
    check(ts.registration(sid, 2, 'L2')['offset'] == [1.0, 0], ts.registration(sid, 2, 'L2'))
    check(piece(ts.current(), 'wall-5')['from'] == [6, 5], 'pieces moved with it')


def scenario_an_id_shared_by_two_buildings_needs_the_building():
    # Review finding (Task 1): ids are unique per building only; an edit that
    # names a piece two buildings share must say which building.
    two = house()
    other = copy.deepcopy(two['buildings'][0])
    other['id'] = 'garage'
    two['buildings'].append(other)
    two, _ = tp.normalize(two)
    expect_value_error(lambda: twin_edit.apply(two, {'op': 'set', 'piece': 'wall-1', 'field': 'height', 'value': 10}))
    plan, _ = twin_edit.apply(two, {'op': 'set', 'building': 'garage', 'piece': 'wall-1', 'field': 'height', 'value': 10})
    garage = next(b for b in plan['buildings'] if b['id'] == 'garage')
    house_b = next(b for b in plan['buildings'] if b['id'] == 'house')
    check(garage['walls'][0]['height'] == 10 and house_b['walls'][0]['height'] == 9, 'only the named building')


def scenario_llm_sized_numbers_are_refused_not_crashes():
    for edit in ({'op': 'set', 'piece': 'wall-1', 'field': 'height', 'value': 10 ** 400},
                 {'op': 'set', 'piece': 'wall-1', 'field': 'height', 'value': float('nan')},
                 {'op': 'set', 'piece': 'wall-1', 'field': 'height', 'value': True},
                 {'op': 'set', 'piece': 'wall-1', 'field': 'height', 'value': '9'},
                 {'op': 'move', 'piece': 'wall-1', 'by': [1e308, 1e308]},
                 {'op': 'move', 'piece': 'wall-1', 'by': [1, 2, 3]},
                 {'op': 'set', 'building': 'house', 'piece': 'house', 'field': 'position', 'value': [1e308, 1]},
                 {'op': 'add_wall', 'building': 'house', 'level': 'L1', 'from': [0, 0], 'to': [1e-9, 0]},
                 {'op': 'add_wall', 'building': 'house', 'level': 'L1', 'from': [0, 0], 'to': [1e300, 0]},
                 {'op': 'set', 'piece': 'opening-1', 'field': 'width', 'value': 3}):     # no change
        expect_value_error(lambda: twin_edit.apply(house(), edit))


def scenario_deleting_a_wall_tombstones_what_goes_with_it():
    _seed()
    out = twin_edit.save({'op': 'delete', 'piece': 'wall-1'}, 'p1')
    plan = ts.current()
    check(piece(plan, 'wall-1') is None and piece(plan, 'opening-1') is None, 'its opening goes with it')
    kinds = sorted(t['kind'] for t in ts.tombstones())
    check(kinds == ['opening', 'wall'], kinds)
    check('opening' in out['summary'], out['summary'])


def scenario_gable_openings_follow_their_section():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'twin_poolhouse.plan.json'),
              encoding='utf-8') as f:
        pool = tp.normalize(json.load(f))[0]
    before = [o['x'] for o in pool['buildings'][0]['openings'] if 'gable' in o]
    plan, _ = twin_edit.apply(pool, {'op': 'move', 'piece': 'roof-main', 'by': [1, 0]})
    after = [o['x'] for o in plan['buildings'][0]['openings'] if 'gable' in o]
    check(len(after) == len(before) == 3 and all(abs(a - b - 1) < 1e-9 for a, b in zip(after, before)), (before, after))


def scenario_registration_needs_one_on_file():
    _seed()
    try:
        twin_edit.save({'op': 'registration', 'source': 'nope', 'page': 2, 'level': 'L2',
                        'reg': tr.make(0.05)}, 'p1')
    except ValueError as exc:
        check('registration' in str(exc).lower(), exc)
    else:
        raise AssertionError('no registration on file must refuse')


def scenario_summaries_use_plain_labels_not_ids():
    check(twin_edit._label('run', {'kind': 'island'}) == 'an island', 'island edit label')
    check(twin_edit._label('run', {'kind': 'bath_floor'}) == 'a tub', 'tub edit and About label')
    check(twin_edit._label('run', {'kind': 'bath'}) == 'a bathroom run', 'bathroom edit and About label')
    plan = house()
    b = plan['buildings'][0]
    b['walls'][0]['id'] = 'wall:0650fff600eb48258bbc641401b772e9'
    for o in b['openings']:
        if o['wall'] == 'wall-1':
            o['wall'] = b['walls'][0]['id']
    plan, _ = tp.normalize(plan)
    _, summary = twin_edit.apply(plan, {'op': 'set', 'piece': b['walls'][0]['id'], 'field': 'height', 'value': 10})
    check('0650fff6' not in summary and 'wall:' not in summary, summary)
    check('Main floor' in summary and 'wall' in summary, summary)
    _, summary = twin_edit.apply(plan, {'op': 'add_opening', 'wall': b['walls'][0]['id'], 'at': 20, 'kind': 'window',
                                        'width': 3})
    check('0650fff6' not in summary and 'wall:' not in summary, summary)
    _, summary = twin_edit.apply(house(), {'op': 'set', 'piece': 'room-1', 'field': 'ha_area', 'value': 'kitchen'})
    check('ha_area' not in summary, summary)


def scenario_turning_about_the_middle_is_one_edit():
    # Review finding: a turn sent as a move plus a rotate could leave the house
    # displaced if the second half was refused; one atomic op keeps the middle put.
    before = house()
    b = before['buildings'][0]
    xs = [p[0] for w in b['walls'] for p in (w['from'], w['to'])]
    ys = [p[1] for w in b['walls'] for p in (w['from'], w['to'])]
    centre = [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2]
    plan, summary = twin_edit.apply(before, {'op': 'rotate', 'building': 'house', 'to': 90, 'about': centre})
    after = plan['buildings'][0]
    check(after['rotation'] == 90 and 'Turned' in summary, (after['rotation'], summary))
    world_before = tr.to_world(b, centre)
    world_after = tr.to_world(after, centre)
    check(close(world_before, world_after, 1e-6), (world_before, world_after))


def scenario_tombstone_matches_current_and_read_geometry():
    from services import twin_build
    _seed()

    def remember_read(plan):
        wall = piece(plan, 'wall-1')
        wall['read_geometry'] = {k: copy.deepcopy(wall[k]) for k in ('from', 'to')}
        return plan

    ts.update_current(remember_read, kind='build')
    original = copy.deepcopy(piece(ts.current(), 'wall-1'))
    twin_edit.save({'op': 'move', 'piece': 'wall-1', 'by': [0, -4]}, 'p1')
    current = copy.deepcopy(piece(ts.current(), 'wall-1'))
    twin_edit.save({'op': 'delete', 'piece': 'wall-1'}, 'p1')
    tombstone = next(t for t in ts.tombstones() if t['kind'] == 'wall')
    building = ts.current()['buildings'][0]
    check(tombstone['geometry'] == {k: current[k] for k in ('from', 'to')}, tombstone)
    check(tombstone['read_geometry'] == original['read_geometry'], tombstone)
    check(twin_build._deleted(original, 'wall', building, {}), 'original line stays deleted')
    check(twin_build._deleted(current, 'wall', building, {}), 'moved line stays deleted')
    check(not twin_build._deleted(original, 'wall', {**building, 'id': 'another-building'}, {}),
          'a different building keeps its own wall')


def scenario_ridge_x_gable_moves_and_deletes():
    _seed()
    plan = ts.current()
    b = plan['buildings'][0]
    section = b['roof']['sections'][0]
    section.update(kind='gable', ridge='x', rect=[0, 0, 30, 20])
    b['openings'].append({'id': 'ridge-x-window', 'kind': 'window', 'section': section['id'],
                          'gable': 'front', 'y': 8, 'width': 2, 'sill': 1, 'head': 3})
    ts.push_round(plan, 'build')
    twin_edit.save({'op': 'move', 'piece': section['id'], 'by': [4, 3]}, 'p1')
    opening = piece(ts.current(), 'ridge-x-window')
    check(opening['y'] == 11 and 'x' not in opening, opening)
    twin_edit.save({'op': 'delete', 'piece': opening['id']}, 'p1')
    check(piece(ts.current(), opening['id']) is None, 'delete publishes')
    stone = next(t for t in ts.tombstones() if t['kind'] == 'opening')
    check(stone['geometry'] == {'from': [4, 10], 'to': [4, 12]}, stone)


def scenario_accept_out_of_span_window_refused():
    _seed()
    plan = ts.current()
    b = plan['buildings'][0]
    opening = next(o for o in b['openings'] if 'wall' in o)
    opening.update(at=1000, state='ghost', why='This opening extends beyond its wall span or height.')
    opening['src']['step'] = 'draft'
    ts.push_round(plan, 'build')
    before = ts.current_id()
    try:
        twin_edit.save({'op': 'accept', 'pieces': [opening['id']]}, 'p1')
    except ValueError as exc:
        check(str(exc) == 'This window does not fit on its wall. Move it onto the wall or delete it.', str(exc))
    else:
        raise AssertionError('bad opening accepted')
    check(ts.current_id() == before, 'refusal publishes nothing')


def scenario_accept_invalid_door_names_kind_and_plain_reason():
    for reason in ('span', 'height'):
        _seed()
        plan = ts.current()
        b = plan['buildings'][0]
        opening = next(o for o in b['openings'] if 'wall' in o)
        opening.update(kind='door', state='ghost',
                       why='This opening extends beyond its wall span or height.')
        opening['src']['step'] = 'draft'
        if reason == 'span':
            opening['at'] = 1000
            expected = 'This door does not fit on its wall. Move it onto the wall or delete it.'
        else:
            wall = next(w for w in b['walls'] if w['id'] == opening['wall'])
            opening.update(at=5, width=2, head=wall['height'] + 10)
            expected = 'This door is taller than its wall. Lower its top or delete it.'
        ts.push_round(plan, 'build')
        before = ts.current_id()
        try:
            twin_edit.save({'op': 'accept', 'pieces': [opening['id']]}, 'p1')
        except ValueError as exc:
            check(str(exc) == expected, str(exc))
        else:
            raise AssertionError('invalid door accepted')
        check(ts.current_id() == before, 'refusal publishes nothing')


# ---- per-end roof ends (.superpowers/sdd/2026-11-08-house-editor-roofs-from-photos task 2):
# the roof card sets ends {<end>: 'gable'|'hip'|'clip'} on a section with one set
# edit (the whole mapping as the value); roof-1 is a ridge-x hip, ends x0 and x1.

def scenario_test_card_sets_roof_ends():
    before = house()
    plan, summary = twin_edit.apply(before, {'op': 'set', 'piece': 'roof-1', 'field': 'ends',
                                             'value': {'x0': 'gable', 'x1': 'hip'}})
    s = piece(plan, 'roof-1')
    check(s.get('ends') == {'x0': 'gable', 'x1': 'hip'} and s['src']['person'] is True, s)
    check('ends' not in piece(before, 'roof-1'), 'apply never mutates its input')
    check(summary.startswith('Set ') and '{' not in summary and 'x0' not in summary,
          f'a plain summary, no raw mapping or end ids: {summary}')
    renormalized, notes = tp.normalize(plan)
    check(piece(renormalized, 'roof-1').get('ends') == {'x0': 'gable', 'x1': 'hip'}, ('ends survive normalize', notes))

    _seed()
    out = twin_edit.save({'op': 'set', 'piece': 'roof-1', 'field': 'ends', 'value': {'x0': 'clip', 'x1': 'gable'}}, 'p1')
    check(ts.current_id() == out['round'] and ts.rounds()[-1]['kind'] == 'edit', ts.rounds()[-1])
    s = piece(ts.current(), 'roof-1')
    check(s.get('ends') == {'x0': 'clip', 'x1': 'gable'} and s['src']['person'] is True, f'persisted: {s}')
    check(s['kind'] == 'hip' and s['ridge'] == 'x' and s['pitch'] == 6, 'nothing else changed')


def scenario_test_invalid_roof_ends_refused():
    for bad in ({'x0': 'dome'},          # not gable, hip or clip
                {'y0': 'hip'},           # roof-1 runs left to right: its ends are x0 and x1
                'hip',                   # not a mapping
                ['x0', 'gable']):
        expect_value_error(lambda bad=bad: twin_edit.apply(
            house(), {'op': 'set', 'piece': 'roof-1', 'field': 'ends', 'value': bad}))
    _seed()
    before = ts.current_id()
    try:
        twin_edit.save({'op': 'set', 'piece': 'roof-1', 'field': 'ends', 'value': {'x1': 'dome'}}, 'p1')
    except ValueError:
        pass
    else:
        raise AssertionError('invalid end accepted')
    check(ts.current_id() == before, 'refusal publishes nothing')


def scenario_roof_kind_switch_clears_ends():
    for kind in ('shed', 'flat'):
        plan, _ = twin_edit.apply(house(), {'op': 'set', 'piece': 'roof-1', 'field': 'ends',
                                           'value': {'x0': 'clip', 'x1': 'gable'}})
        plan, _ = twin_edit.apply(plan, {'op': 'set', 'piece': 'roof-1', 'field': 'kind', 'value': kind})
        roof = piece(plan, 'roof-1')
        check(roof['kind'] == kind and 'ends' not in roof, roof)
        check(roof['pitch'] == 0 if kind == 'flat' else roof['low_side'] == 'x0', roof)


def scenario_kind_switch_with_gable_window_refuses():
    for ridge, coordinate in (('x', 'y'), ('y', 'x')):
        for kind in ('hip', 'shed', 'flat'):
            _seed()
            plan = ts.current()
            roof = piece(plan, 'roof-1')
            roof.update(kind='gable', ridge=ridge, rect=[0, 0, 30, 20],
                        ends={f'{ridge}0': 'gable', f'{ridge}1': 'gable'})
            plan['buildings'][0]['openings'].append(
                {'id': 'gable-window', 'kind': 'window', 'section': 'roof-1', 'gable': 'front',
                 coordinate: 10, 'width': 2, 'sill': 1, 'head': 3})
            ts.push_round(plan, 'build')
            before_id, before = ts.current_id(), ts.current()
            try:
                twin_edit.save({'op': 'set', 'piece': 'roof-1', 'field': 'kind', 'value': kind}, 'p1')
            except ValueError as exc:
                check(str(exc) == 'A window sits in that gable; move or delete it first.', str(exc))
            else:
                raise AssertionError(f'a window-bearing gable became {kind}')
            check(ts.current_id() == before_id and ts.current() == before, 'refusal publishes nothing and keeps window')


def scenario_malformed_roof_metadata_edit_is_safe():
    _seed_derived()
    plan = ts.current()
    roof = plan['buildings'][0]['roof']
    roof['choices'] = [None, {}, {'rect': ['bad', 0, 1, 2]}]
    roof['flags'] = [None, {}, {'block_rect': DERIVED_BLOCK}]
    carrier = next(s for s in roof['sections'] if s.get('block') == DERIVED_BLOCK)
    twin_edit._set('roof', carrier, plan['buildings'][0], 'pitch', 7)
    check(len(roof['choices']) == 1 and roof['choices'][0]['pitch'] == 7, roof)
    check(roof['flags'] == [], roof)


def scenario_hip_end_with_window_names_the_remedy():
    for ridge, end, coordinate in (('x', 'x0', 'y'), ('y', 'y1', 'x')):
        _seed()
        plan = ts.current()
        roof = piece(plan, 'roof-1')
        roof.update(kind='gable', ridge=ridge, rect=[0, 0, 30, 20])
        plan['buildings'][0]['openings'].append(
            {'id': 'gable-window', 'kind': 'window', 'section': 'roof-1',
             'gable': 'front' if end.endswith('0') else 'rear', coordinate: 10,
             'width': 2, 'sill': 1, 'head': 3})
        ts.push_round(plan, 'build')
        before = ts.current_id()
        try:
            twin_edit.save({'op': 'set', 'piece': 'roof-1', 'field': 'ends',
                            'value': {end: 'hip'}}, 'p1')
        except ValueError as exc:
            check(str(exc) == 'A window sits in that gable; move or delete it first.', str(exc))
        else:
            raise AssertionError('a window-bearing gable became a hip')
        check(ts.current_id() == before, 'refusal publishes nothing')
        check(piece(ts.current(), 'gable-window') is not None, 'window retained')



# ---- Roof choices (plan docs/superpowers/plans/2026-11-08-house-editor-roofs-from-photos.md
# Task 6; spec section 6): a card edit to a derived roof section (src.step
# 'roof_blocks', block: its block's rect) is stored as the block's choice in
# building['roof']['choices'] = [{rect, kind?, ridge?, ends?, pitch?, plate?,
# overhang?, src: {person: True}}], and it clears that block's entry in
# building['roof']['flags'] = [{block_rect, text}]. A dormer or other added
# section stays a person section, as today.

DERIVED_BLOCK = [0, 0, 40, 30]
OTHER_BLOCK = [50, 0, 60, 10]
DERIVED_FLAG = 'The upper roof: the right side was not visible in the photos; please check it.'
OTHER_FLAG = 'The shed roof was not visible in the photos; please check its roof form.'


def derived_house():
    """The fixture with its roof as the photos derived it: one side gable over
    the block, a front dormer on it, and a flag on that block and another."""
    with open(FIXTURE, encoding='utf-8') as f:
        raw = json.load(f)
    src = {'sheet': '', 'page': 0, 'step': 'roof_blocks'}
    raw['buildings'][0]['roof'] = {
        'sections': [
            {'id': 'roof-A', 'kind': 'gable', 'ridge': 'x', 'ends': {'x0': 'gable', 'x1': 'gable'},
             'rect': list(DERIVED_BLOCK), 'block': list(DERIVED_BLOCK), 'level': 'L2', 'plate': 18, 'pitch': 6,
             'overhang': 1, 'pitch_source': 'photos', 'state': 'settled', 'src': dict(src)},
            {'id': 'roof-A-dormer-1', 'kind': 'gable', 'ridge': 'y', 'rect': [17, 0, 23, 15],
             'block': list(DERIVED_BLOCK), 'level': 'L2', 'plate': 18, 'pitch': 6, 'overhang': 1,
             'pitch_source': 'photos', 'state': 'settled', 'src': dict(src)}],
        'extensions': [],
        'flags': [{'block_rect': list(DERIVED_BLOCK), 'text': DERIVED_FLAG},
                  {'block_rect': list(OTHER_BLOCK), 'text': OTHER_FLAG}]}
    return raw


def _roof_choices(plan):
    choices = plan['buildings'][0]['roof'].get('choices')
    check(isinstance(choices, list), ('the plan keeps building.roof.choices', sorted(plan['buildings'][0]['roof'])))
    return [c for c in choices if isinstance(c, dict) and close(c.get('rect') or [], DERIVED_BLOCK, 1.0)]


def _seed_derived():
    storage.patch_settings({'house_twin': None})
    shutil.rmtree(ts.DATA_DIR, ignore_errors=True)
    ts.push_round(derived_house(), 'build')


def scenario_derived_roof_edit_becomes_its_blocks_choice():
    plan, summary = twin_edit.apply(derived_house(), {'op': 'set', 'piece': 'roof-A', 'field': 'kind', 'value': 'hip'})
    mine = _roof_choices(plan)
    check(len(mine) == 1, ('the card edit is stored as one choice keyed by the block rect',
                           plan['buildings'][0]['roof'].get('choices')))
    choice = mine[0]
    check(choice.get('kind') == 'hip' and (choice.get('src') or {}).get('person') is True,
          ('the choice holds the person\'s kind and is marked as theirs', choice))
    check('ends' not in choice or all(style == 'hip' for style in choice['ends'].values()),
          ('a hip choice never keeps the gable ends the photos gave', choice))
    roof = piece(plan, 'roof-A')
    check(roof['kind'] == 'hip' and all((roof.get('ends') or {}).get(end, 'hip') == 'hip' for end in ('x0', 'x1')),
          ('Hip on the card makes a hip at both ends, not a hip kind with gable ends', roof))
    check(summary.startswith('Set ') and 'roof-A' not in summary, ('the summary stays plain', summary))

    plan, _ = twin_edit.apply(plan, {'op': 'set', 'piece': 'roof-A', 'field': 'pitch', 'value': 9})
    mine = _roof_choices(plan)
    check(len(mine) == 1 and mine[0].get('kind') == 'hip' and mine[0].get('pitch') == 9,
          ('a second edit updates the same choice', plan['buildings'][0]['roof'].get('choices')))
    renormalized, _ = tp.normalize(plan)
    check(renormalized['buildings'][0]['roof'].get('choices') == plan['buildings'][0]['roof']['choices'],
          'choices survive normalize')

    _seed_derived()
    twin_edit.save({'op': 'set', 'piece': 'roof-A', 'field': 'pitch', 'value': 9}, 'p1')
    mine = _roof_choices(ts.current())
    check(len(mine) == 1 and mine[0].get('pitch') == 9 and (mine[0].get('src') or {}).get('person') is True,
          ('save stores the choice in the published plan', ts.current()['buildings'][0]['roof'].get('choices')))


def scenario_dormer_edit_stays_a_person_section():
    plan, _ = twin_edit.apply(derived_house(), {'op': 'set', 'piece': 'roof-A-dormer-1', 'field': 'pitch', 'value': 9})
    choices = plan['buildings'][0]['roof'].get('choices') or []
    check(not [c for c in choices if close(c.get('rect') or [], DERIVED_BLOCK, 1.0)],
          ('a dormer edit never becomes its block\'s choice', choices))
    dormer = piece(plan, 'roof-A-dormer-1')
    check(dormer['pitch'] == 9 and dormer['src'].get('person') is True, ('the dormer is the person\'s section', dormer))
    check(piece(plan, 'roof-A')['kind'] == 'gable' and piece(plan, 'roof-A')['pitch'] == 6, 'the main roof is untouched')


def scenario_a_choice_clears_its_blocks_flag():
    plan, _ = twin_edit.apply(derived_house(), {'op': 'set', 'piece': 'roof-A', 'field': 'pitch', 'value': 9})
    flags = plan['buildings'][0]['roof'].get('flags')
    check(isinstance(flags, list), ('the plan keeps building.roof.flags', sorted(plan['buildings'][0]['roof'])))
    check(not [f for f in flags if close(f['block_rect'], DERIVED_BLOCK, 1.0)],
          ('the person\'s choice clears its block\'s flag at once', flags))
    check([f['text'] for f in flags if close(f['block_rect'], OTHER_BLOCK, 1.0)] == [OTHER_FLAG],
          ('another block keeps its flag', flags))


def scenario_looks_right_saves_flagged_roof_choice():
    original = derived_house()
    plan, summary = twin_edit.apply(original, {'op': 'accept', 'building': 'house', 'pieces': ['roof-A']})
    choices = _roof_choices(plan)
    check(len(choices) == 1 and choices[0]['pitch'] == 6 and choices[0]['kind'] == 'gable', choices)
    check(choices[0]['src'].get('person') is True, choices)
    check(not any(close(f['block_rect'], DERIVED_BLOCK, 1) for f in plan['buildings'][0]['roof']['flags']),
          plan['buildings'][0]['roof']['flags'])
    check([f['text'] for f in plan['buildings'][0]['roof']['flags']] == [OTHER_FLAG], 'other flags stay')
    check(piece(plan, 'roof-A')['rect'] == piece(original, 'roof-A')['rect'], 'confirmation keeps the geometry')
    _seed_derived()
    twin_edit.save({'op': 'accept', 'building': 'house', 'pieces': ['roof-A']}, 'p1')
    check(len(_roof_choices(ts.current())) == 1, 'the confirmation is published')


def scenario_house_details_validation_and_edits():
    from services import twin_house_pieces as details
    before = house()
    b = before['buildings'][0]
    roof = b['roof']['sections'][0]
    roof['kind'] = 'gable'
    op = dict(op='set', building=b['id'], piece=roof['id'], field='gambrel')
    changed, _ = twin_edit.apply(before, {**op, 'value': {'break_ft': 3, 'lower_pitch': 24}})
    check(piece(changed, roof['id'])['gambrel'] == {'break_ft': 3, 'lower_pitch': 24}, 'gambrel retained')
    off, _ = twin_edit.apply(changed, {**op, 'value': None})
    check('gambrel' not in piece(off, roof['id']), 'off removes field')
    for value in ({'break_ft': 0, 'lower_pitch': 24}, {'break_ft': 13, 'lower_pitch': 24},
                  {'break_ft': 3, 'lower_pitch': 31}, {'break_ft': 3, 'lower_pitch': roof['pitch']},
                  {'break_ft': True, 'lower_pitch': 24}):
        expect_value_error(lambda: twin_edit.apply(before, {**op, 'value': value}))
    expect_value_error(lambda: details.gambrel({**roof, 'kind': 'hip', 'gambrel': {'break_ft': 3, 'lower_pitch': 24}}))
    expect_value_error(lambda: details.gambrel({**roof, 'ends': {roof['ridge']+'0': 'hip'}, 'gambrel': {'break_ft': 3, 'lower_pitch': 24}}))
    at = b['walls'][0]['from']
    add = dict(op='add_chimney', building=b['id'], id='chimney:test', at=at, size_ft=[3, 3], top_ft=3)
    authored = {key: add[key] for key in ('id', 'at', 'size_ft', 'top_ft')}
    for height in (22, 60):
        record = dict(authored, height=height)
        details.chimney(record, b)
        check(record['height'] == height, f'authored chimney height {height} retained')
    for height in (0, -1, None, '22', True, float('nan'), 60.1):
        try:
            details.chimney(dict(authored, height=height), b)
        except ValueError as exc:
            check('at most 60 ft' in str(exc), f'authored chimney height error for {height!r}')
        else:
            check(False, f'accepted invalid authored chimney height {height!r}')
    added, _ = twin_edit.apply(before, add)
    check(added['buildings'][0]['chimneys'][0]['id'] == add['id'], 'add')
    added['buildings'][0]['chimneys'][0]['height'] = 22
    edited, _ = twin_edit.apply(added, dict(op='update_chimney', building=b['id'], chimney=add['id'], cap=False, top_ft=5))
    check(edited['buildings'][0]['chimneys'][0]['height'] == 22, 'ordinary edit keeps authored chimney height')
    check(edited['buildings'][0]['chimneys'][0]['top_ft'] == 5, 'edit')
    deleted, _ = twin_edit.apply(edited, dict(op='delete_chimney', building=b['id'], chimney=add['id']))
    check(not deleted['buildings'][0]['chimneys'], 'delete')
    for bad in ({'size_ft': [1, 3]}, {'top_ft': 11}, {'at': [9999, 9999]}, {'cap': 'yes'}):
        expect_value_error(lambda: twin_edit.apply(before, {**add, **bad}))
    expect_value_error(lambda: twin_edit.apply(added, add))
    outside = next(w for w in b['walls'] if w['exterior'])
    split = {'height_ft': 3, 'material': {'id': 'porch_brick'}}
    wall_op = dict(op='set', building=b['id'], piece=outside['id'], field='cladding_split', value=split)
    banded, _ = twin_edit.apply(before, wall_op)
    check(piece(banded, outside['id'])['cladding_split'] == split, 'wall lower band')
    level_op = {**wall_op, 'piece': b['levels'][0]['id']}
    defaulted, _ = twin_edit.apply(before, level_op)
    check(defaulted['buildings'][0]['levels'][0]['materials']['cladding_split'] == split, 'level default')
    expect_value_error(lambda: twin_edit.apply(before, {**wall_op, 'value': {**split, 'height_ft': 31}}))
    window = next(o for o in b['openings'] if o['kind'] == 'window')
    for style, name in [('louvred', 'Louvred'), ('panel', 'Raised panel'), ('flat_panel', 'Flat panel'), ('board_batten', 'Board and batten'), ('bahama', 'Bahama')]:
        for extra in ({}, {'width_ft': None}, {'width_ft': .75, 'dogs': False}, {'width_ft': 4, 'dogs': True}):
            value = {'style': style, **extra}
            changed, _ = twin_edit.apply(before, dict(op='set', building=b['id'], piece=window['id'], field='shutters', value=value))
            check(piece(changed, window['id'])['shutters'] == value, 'preserve shutter keys')
        check(twin_edit._value_words('shutters', {'style': style}) == name + ' shutters', name)
    for value in ({'style': 'bad'}, {'style': []}, {'style': 'panel', 'width_ft': .5}, {'style': 'panel', 'width_ft': 5},
                  {'style': 'panel', 'width_ft': float('nan')}, {'style': 'panel', 'width_ft': float('inf')},
                  {'style': 'panel', 'width_ft': True}, {'style': 'panel', 'dogs': 'yes'}, {'style': 'panel', 'other': True}):
        try:
            twin_edit.apply(before, dict(op='set', building=b['id'], piece=window['id'], field='shutters', value=value))
        except ValueError as exc:
            check(str(exc) == 'Shutters belong to windows; choose a style, a width from 0.75 to 4 ft, and dogs on or off.', str(exc))
        else:
            raise AssertionError('invalid shutters accepted')
    from services import twin_model_bridge, twin_model_ops, twin_model, twin_objects
    modern = twin_model_bridge.assemble(before)[0]
    value = {'style': 'board_batten', 'width_ft': 1.25, 'dogs': True}
    changed, _ = twin_model_ops.apply(modern, dict(op='set', building=b['id'], id=window['id'], field='shutters', value=value))
    check(piece(twin_model_bridge.flatten(changed), window['id'])['shutters'] == value, 'connected edit and flatten keep shutter options')
    normalized, _ = twin_model.normalize(changed)
    check(piece(twin_model_bridge.flatten(normalized), window['id'])['shutters'] == value, 'normalize keeps shutter options')
    changed_window = piece(twin_model_bridge.flatten(changed), window['id'])
    twin_objects.update(changed_window, {'kind': 'door'}, opening=True)
    check('shutters' not in changed_window, 'object kind change drops all shutter options')
    door_model, _ = twin_model_ops.apply(changed, dict(op='set', building=b['id'], id=window['id'], field='kind', value='door'))
    check('shutters' not in piece(twin_model_bridge.flatten(door_model), window['id']), 'connected door kind drops all shutter options')
    door = next(o for o in b['openings'] if o['kind'] != 'window')
    expect_value_error(lambda: twin_edit.apply(before, dict(op='set', building=b['id'], piece=door['id'], field='shutters', value={'style': 'panel'})))


def scenario_house_details_history_and_batch_undo():
    _seed()
    setup = house()
    first_window = next(o for o in setup['buildings'][0]['openings'] if o['kind'] == 'window')
    setup['buildings'][0]['openings'].extend([{**copy.deepcopy(first_window), 'id': 'detail-window-' + str(at), 'at': at} for at in (20, 30)])
    ts.push_round(setup, 'build')
    b = ts.current()['buildings'][0]
    initial = ts.current_id()
    add = dict(op='add_chimney', building=b['id'], id='chimney:history', at=b['walls'][0]['from'])
    added = twin_edit.save(add, 'p1')['round']
    edited = twin_edit.save(dict(op='update_chimney', building=b['id'], chimney=add['id'], top_ft=6, cap=False), 'p1')['round']
    removed = twin_edit.save(dict(op='delete_chimney', building=b['id'], chimney=add['id']), 'p1')['round']
    check(not ts.current()['buildings'][0]['chimneys'], 'saved delete')
    ts.revert(edited)
    check(ts.current()['buildings'][0]['chimneys'][0]['top_ft'] == 6, 'undo delete')
    ts.revert(initial)
    check(not ts.current()['buildings'][0].get('chimneys'), 'undo add')
    ts.revert(added)
    check(ts.current()['buildings'][0]['chimneys'][0]['id'] == add['id'], 'redo add')
    windows = [o for o in ts.current()['buildings'][0]['openings'] if o['kind'] == 'window'][:3]
    check(len(windows) == 3, 'three windows in fixture')
    previous = ts.current_id()
    result = twin_edit.save({'op': 'batch', 'ops': [dict(op='set', building=b['id'], piece=o['id'], field='shutters', value={'style': 'louvred'}) for o in windows]}, 'p1')
    check(ts.current_id() == result['round'], 'one batch round')
    check(all(piece(ts.current(), o['id'])['shutters']['style'] == 'louvred' for o in windows), 'all three set')
    ts.revert(previous)
    check(all(not piece(ts.current(), o['id']).get('shutters') for o in windows), 'one undo clears all three')


def scenario_house_detail_review_regressions():
    from services import twin_house_pieces as details
    _seed()
    b = ts.current()['buildings'][0]
    wall = next(w for w in b['walls'] if w['exterior'])
    split = {'height_ft': 3, 'material': {'id': 'porch_brick'}}
    base = dict(op='set', building=b['id'], field='cladding_split')
    result = twin_edit.save({**base, 'piece': wall['level'], 'value': split}, 'p1')
    check('Lower cladding: Porch brick, 3 ft' in result['summary'], result['summary'])
    inherit_round = ts.current_id()
    # The absent key is inheritance, while null is a persisted opt-out.
    opt_out = twin_edit.save({**base, 'piece': wall['id'], 'value': None}, 'p1')['round']
    check('cladding_split' in piece(ts.current(), wall['id']) and piece(ts.current(), wall['id'])['cladding_split'] is None, 'explicit null from inheritance')
    ts.revert(inherit_round)
    check('cladding_split' not in piece(ts.current(), wall['id']), 'undo opt-out restores inheritance')
    ts.revert(opt_out)
    override = twin_edit.save({**base, 'piece': wall['id'], 'value': split}, 'p1')['round']
    check(piece(ts.current(), wall['id'])['cladding_split'] == split, 'override from opt-out')
    ts.revert(opt_out)
    check(piece(ts.current(), wall['id'])['cladding_split'] is None, 'undo override restores opt-out')
    ts.revert(override)
    result = twin_edit.save({**base, 'id': wall['id'], 'value': {'inherit': True}}, 'p1')
    check(result['summary'] == f"Lower cladding: floor default on {twin_edit._label('wall', wall, b)}.", result['summary'])
    default = result['round']
    check('cladding_split' not in piece(ts.current(), wall['id']), 'floor default removes key via modern op')
    ts.revert(override)
    check(piece(ts.current(), wall['id'])['cladding_split'] == split, 'undo default restores override')
    ts.revert(default)
    check('cladding_split' not in piece(ts.current(), wall['id']), 'redo default keeps inheritance')
    for field, value, expected in [('cladding_split', split, 'Lower cladding: Porch brick, 3 ft'),
            ('cladding_split', None, 'No lower cladding'), ('cladding_split', {'inherit': True}, 'Lower cladding: floor default'),
            ('gambrel', {'break_ft': 7, 'lower_pitch': 24}, 'Gambrel on (break 7 ft, lower pitch 24)'),
            ('gambrel', None, 'Gambrel off'), ('shutters', {'style': 'louvred'}, 'Louvred shutters'), ('shutters', None, 'No shutters')]:
        check(twin_edit._value_words(field, value) == expected, expected)
    plan = house()
    roof = plan['buildings'][0]['roof']['sections'][0]
    roof.update(kind='gable', gambrel={'break_ft': 3, 'lower_pitch': 24})
    for extra in ({'pitch': 0}, {'support': {'kind': 'post'}}):
        expect_value_error(lambda: details.gambrel({**roof, **extra}))
    roof['gambrel']['lower_pitch'] = roof['pitch']
    normalized, notes = tp.normalize(plan)
    check('gambrel' not in normalized['buildings'][0]['roof']['sections'][0], 'bad read gambrel dropped')
    check(any('dropped invalid gambrel' in note for note in notes), notes)
    setup = house()
    b = setup['buildings'][0]
    window = next(o for o in b['openings'] if o['kind'] == 'window')
    window['shutters'] = {'style': 'panel'}
    ts.push_round(setup, 'build')
    prior = ts.current_id()
    result = twin_edit.save(dict(op='set', building=b['id'], id=window['id'], field='kind', value='door'), 'p1')
    label = twin_edit._label('opening', window, b)
    check(result['summary'] == f"Set {label}'s kind to door (shutters removed).", result['summary'])
    check('shutters' not in piece(ts.current(), window['id']), 'door kind drops shutters in modern op')
    ts.revert(prior)
    check(piece(ts.current(), window['id'])['shutters'] == {'style': 'panel'}, 'one undo restores window and shutters')
    legacy, words = twin_edit.apply(setup, dict(op='set', building=b['id'], piece=window['id'], field='kind', value='door'))
    check(words == f"Set {label}'s kind to door (shutters removed)", words)
    check('shutters' not in piece(legacy, window['id']), 'legacy door kind also drops shutters')
    added, _ = twin_edit.apply(setup, dict(op='add_chimney', building=b['id'], id='clear-material', at=b['walls'][0]['from'], material={'id':'porch_brick'}))
    cleared, _ = twin_edit.apply(added, dict(op='update_chimney', building=b['id'], chimney='clear-material', material=None))
    check('material' not in cleared['buildings'][0]['chimneys'][0], 'cleared chimney material key removed')


def scenario_house_detail_second_review_words_and_null():
    from services import twin_model_bridge, twin_model_ops
    plan = house()
    b = plan['buildings'][0]
    interior = {**copy.deepcopy(b['walls'][0]), 'id': 'interior-null', 'from': [10, 0], 'to': [10, 30], 'exterior': False}
    b['walls'].append(interior)
    for modern in (False, True):
        apply = (lambda p, op: twin_model_ops.apply(twin_model_bridge.assemble(p)[0], op)) if modern else twin_edit.apply
        target = 'id' if modern else 'piece'
        suffix = '.' if modern else ''
        op = dict(op='set', building=b['id'], field='cladding_split', value=None, **{target: interior['id']})
        try:
            apply(plan, op)
        except ValueError as exc:
            check(str(exc) == 'Nothing changed', str(exc))
        else:
            raise AssertionError('Interior null should be unchanged')
        setup = copy.deepcopy(plan)
        building = setup['buildings'][0]
        roof = building['roof']['sections'][0]
        roof.update(kind='gable', name='Main roof')
        building['levels'][0]['name'] = 'Main floor'
        split = {'height_ft': 3, 'material': {'id': 'porch_brick'}}
        building['levels'][0].setdefault('materials', {})['cladding_split'] = split
        op = dict(op='set', building=b['id'], field='gambrel', value={'break_ft': 7, 'lower_pitch': 24}, **{target: roof['id']})
        changed, words = apply(setup, op)
        check(words == 'Gambrel added to Main roof (break 7 ft, lower pitch 24)' + suffix, words)
        roof['gambrel'] = op['value']
        _, words = apply(setup, {**op, 'value': None})
        check(words == 'Gambrel removed from Main roof' + suffix, words)
        _, words = apply(setup, dict(op='set', building=b['id'], field='cladding_split', value=None, **{target: building['levels'][0]['id']}))
        check(words == 'Main floor lower cladding default removed' + suffix, words)
        default_setup = copy.deepcopy(setup)
        default_setup['buildings'][0]['levels'][0]['materials'].pop('cladding_split')
        _, words = apply(default_setup, dict(op='set', building=b['id'], field='cladding_split', value=split, **{target: building['levels'][0]['id']}))
        check(words == 'Lower cladding: Porch brick, 3 ft on the Main floor' + suffix, words)
        wall = next(w for w in building['walls'] if w['exterior'])
        _, words = apply(setup, dict(op='set', building=b['id'], field='cladding_split', value=split, **{target: wall['id']}))
        check(words == f"Lower cladding: Porch brick, 3 ft on {twin_edit._label('wall', wall, building)}" + suffix, words)
        window = next(o for o in building['openings'] if o['kind'] == 'window')
        _, words = apply(setup, dict(op='set', building=b['id'], field='shutters', value={'style': 'panel'}, **{target: window['id']}))
        check(words == f"Raised panel shutters on {twin_edit._label('opening', window, building)}" + suffix, words)


def scenario_window_packages():
    from services import twin_objects, twin_model_bridge, twin_model_ops
    setup = house()
    b = setup['buildings'][0]
    w = next(o for o in b['openings'] if o['kind'] == 'window')
    w.update(width=8, panels=3, unit_widths=[2, 4, 2], unit_types=[None, 'picture', None])
    original = copy.deepcopy(w)
    for changes in [
        {'unit_widths': [4, 4]}, {'unit_widths': [0.5, 5.5, 2]},
        {'unit_widths': [2, 3, 2]}, {'unit_widths': [2, float('nan'), 2]},
        {'unit_widths': [2, float('inf'), 2]}, {'unit_widths': [True, 5, 2]},
        {'unit_types': [None, 'picture']}, {'unit_types': [None, 'bad', None]},
        {'unit_types': [None, {}, None]},
        {'panels': 1, 'unit_widths': [8]}, {'panels': 1, 'unit_types': [None]},
        {'transom': {'height_ft': 1.25, 'grille': 'none', 'bad': 1}},
        *[{'transom': {'height_ft': n, 'grille': 'none'}} for n in [.5, 3.1, float('nan'), float('inf'), True]],
        {'transom': {'height_ft': 1.25, 'grille': 'bad'}},
    ]:
        expect_value_error(lambda: twin_objects.update(w, changes, opening=True))
        check(w == original, 'invalid package leaves input intact')
    rounded = copy.deepcopy(w)
    twin_objects.update(rounded, {'unit_widths': [2.004, 3.992, 2.004]}, opening=True)
    check(rounded['unit_widths'] == [2, 3.99, 2.01], rounded)
    decimal_width = {**w, 'width': 3.03, 'unit_widths': [1.01, 1.02, 1]}
    twin_objects.update(decimal_width, {'unit_widths': [1.01, 1.02, 1]}, opening=True)
    twin_objects.update(decimal_width, {'grille': 'none'}, opening=True)
    check(decimal_width['unit_widths'][-1] == 1, 'decimal sums keep the final unit at its minimum')
    for apply, target in [(twin_edit.apply, 'piece'), (lambda p, op: twin_model_ops.apply(twin_model_bridge.assemble(p)[0], op), 'id')]:
        for width, expected in [(6, [1.5, 3, 1.5]), (3, None)]:
            changed, _ = apply(setup, dict(op='set', building=b['id'], **{target:w['id']}, field='width', value=width))
            flat = twin_model_bridge.flatten(changed) if target == 'id' else changed
            check(piece(flat, w['id'])['unit_widths'] == expected, 'width rescales or resets')
        changed, _ = apply(setup, dict(op='set', building=b['id'], **{target:w['id']}, field='panels', value=2))
        flat = twin_model_bridge.flatten(changed) if target == 'id' else changed
        check(all(piece(flat, w['id'])[k] is None for k in ('unit_widths', 'unit_types')), 'panels reset')
        changed, _ = apply(setup, dict(op='set', building=b['id'], **{target:w['id']}, field='kind', value='door'))
        flat = twin_model_bridge.flatten(changed) if target == 'id' else changed
        check(all(k not in piece(flat, w['id']) for k in ('unit_widths', 'unit_types', 'transom')), 'kind drops package')
    for changes, expected in [({'width': 6}, [1.5, 3, 1.5]), ({'width': 3}, None)]:
        candidate = copy.deepcopy(w)
        twin_objects.update(candidate, changes, opening=True)
        check(candidate['unit_widths'] == expected, 'Argyle width rescales')
    model = twin_model_bridge.assemble(setup)[0]
    for operation in [dict(op='resize_opening', width=6), dict(op='set_object', properties={'width': 6})]:
        changed, _ = twin_model_ops.apply(model, dict(building=b['id'], id=w['id'], **operation))
        check(piece(twin_model_bridge.flatten(changed), w['id'])['unit_widths'] == [1.5, 3, 1.5], 'resize/Argyle path rescales')
    registered = copy.deepcopy(setup)
    registered_window = piece(registered, w['id'])
    wall = next(row for row in registered['buildings'][0]['walls'] if row['id'] == w['wall'])
    for row in [registered_window, *registered['buildings'][0]['walls']]:
        row['src'] = {'sheet': 'package-sheet', 'page': 1, 'step': 'walls'}
    scaled, _ = twin_edit.apply(registered, dict(op='registration', source='package-sheet', page=1,
        level=wall['level'], from_reg=tr.make(.05), reg=tr.make(.1)))
    check(piece(scaled, w['id'])['unit_widths'] == [4, 8, 4], 'sheet scale rescales unit widths')
    for field, value in [('unit_widths', [2, 4, 2]), ('unit_types', [None, 'picture', None]),
                         ('transom', {'height_ft': 1.25, 'grille': 'none'})]:
        sample = copy.deepcopy(setup)
        sample_window = piece(sample, w['id'])
        sample_window.pop(field, None)
        for apply, target in [(twin_edit.apply, 'piece'), (lambda p, op: twin_model_ops.apply(twin_model_bridge.assemble(p)[0], op), 'id')]:
            _, words = apply(sample, dict(op='set', building=b['id'], **{target:w['id']}, field=field, value=value))
            check(twin_edit._value_words(field, value) in words, 'real edit uses package summary')
    for field, value, expected in [('unit_widths', [2, 4, 2], 'Wide centre, 4 ft'),
                                 ('unit_widths', [1, 3, 4], 'Custom unit widths'),
                                 ('unit_widths', None, 'Equal units'),
                                 ('unit_types', [None, 'picture', None], 'Picture centre'),
                                 ('transom', {'height_ft': 1.25, 'grille': 'colonial'}, 'Transom 1.25 ft, colonial'),
                                 ('transom', None, 'No transom')]:
        check(twin_edit._value_words(field, value) == expected, expected)


def scenario_window_package_review_regressions():
    from services import twin_model_bridge, twin_model_ops, twin_objects
    from services.twin_window_packages import rescale
    setup = house()
    b = setup['buildings'][0]
    w = next(o for o in b['openings'] if o['kind'] == 'window')
    for width, panels, widths, expected in [
        (9, 5, [1.58, 1.58, 2.7, 1.58, 1.56], 'Wide centre, 2.7 ft'),
        (6, 3, [2.25, 1.5, 2.25], 'Wide centre, 1.5 ft'),
        (3, 3, [1, 1, 1], 'Wide centre, 1 ft'),
        (9.04, 5, [1.5, 1.5, 3, 1.5, 1.54], 'Custom unit widths'),
        (8, 3, [2.004, 3.992, 2.004], 'Wide centre, 3.99 ft'),
    ]:
        w.update(width=width, panels=panels, unit_widths=None, unit_types=None)
        for apply, target in [(twin_edit.apply, 'piece'), (lambda p, op: twin_model_ops.apply(twin_model_bridge.assemble(p)[0], op), 'id')]:
            changed, words = apply(setup, dict(op='set', building=b['id'], **{target:w['id']}, field='unit_widths', value=widths))
            flat = twin_model_bridge.flatten(changed) if target == 'id' else changed
            check(expected in words, words)
            check(twin_edit._value_words('unit_widths', piece(flat, w['id'])['unit_widths']) == expected, expected)
    w.update(width=6, panels=3, unit_widths=[1.5, 3, 1.5], unit_types=[None, 'picture', None])
    twin_objects.update(w, {'unit_types': [None, None, None]}, opening=True)
    check(w['unit_types'] is None, 'all-null unit types normalize to null')
    for value in [None, [None, None, None]]:
        check(twin_edit._value_words('unit_types', value) == 'Same window types', value)
    w['unit_types'] = [None, 'picture', None]
    for apply, target in [(twin_edit.apply, 'piece'), (lambda p, op: twin_model_ops.apply(twin_model_bridge.assemble(p)[0], op), 'id')]:
        _, words = apply(setup, dict(op='set', building=b['id'], **{target:w['id']}, field='unit_types', value=[None, None, None]))
        check('Same window types' in words, words)
    rounding = {'width': 4.5, 'unit_widths': [2.5, 5, 2.5]}
    rescale(rounding, 10)
    check(rounding['unit_widths'] == [1.13, 2.25, 1.12], rounding)
    from twin_editor_dom import PRELUDE, run_node
    code, output = run_node(PRELUDE + """
const {scaledUnitWidths}=await import(file('static/twin/editor/window_package_patch.js'));
console.log(JSON.stringify(scaledUnitWidths(input.piece,4.5)));
""", {'root': os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
       'piece': {'width': 10, 'unit_widths': [2.5, 5, 2.5]}})
    check(code == 0, output)
    check(json.loads(output) == rounding['unit_widths'], 'JS and Python agree at half-cent ties')


def scenario_transom_atomic_head_and_undo():
    from services import twin_model_bridge, twin_model_ops
    setup = house()
    b = setup['buildings'][0]
    w = next(o for o in b['openings'] if o['kind'] == 'window')
    w.update(head=6, sill=2)
    model = twin_model_bridge.assemble(setup)[0]
    op = dict(op='set_object', building=b['id'], id=w['id'], properties={
        'head': 7.25, 'transom': {'height_ft': 1.25, 'grille': 'colonial'}})
    changed, _ = twin_model_ops.apply(model, op)
    check(piece(twin_model_bridge.flatten(changed), w['id'])['head'] == 7.25, 'transom raises head')
    off, _ = twin_model_ops.apply(changed, {**op, 'properties': {'head': 6, 'transom': None}})
    check(piece(twin_model_bridge.flatten(off), w['id'])['head'] == 6, 'transom off lowers head')
    agent, _ = twin_model_ops.apply(model, {**op, 'properties': {'transom': op['properties']['transom']}})
    check(piece(twin_model_bridge.flatten(agent), w['id'])['head'] == 6, 'Argyle transom alone keeps head')
    snapshot = copy.deepcopy(model)
    try:
        twin_model_ops.apply(model, {**op, 'properties': {**op['properties'], 'head': 100}})
    except ValueError as exc:
        check('No room for a 1.25 ft transom' in str(exc) and 'top of the wall' in str(exc), str(exc))
    else:
        raise AssertionError('transom without room was accepted')
    check(model == snapshot, 'no room refuses whole edit')
    storage.patch_settings({'house_twin': None})
    shutil.rmtree(ts.DATA_DIR, ignore_errors=True)
    ts.push_round(setup, 'build')
    previous_round = ts.current_id()
    twin_edit.save(op, 'p1')
    ts.revert(previous_round)
    restored = piece(ts.current(), w['id'])
    check(restored['head'] == 6 and not restored.get('transom'), 'one undo restores head and transom')


if __name__ == '__main__':
    scenario_window_packages()
    scenario_window_package_review_regressions()
    scenario_transom_atomic_head_and_undo()
    scenario_accept_invalid_door_names_kind_and_plain_reason()
    scenario_ridge_x_gable_moves_and_deletes()
    scenario_accept_out_of_span_window_refused()
    scenario_tombstone_matches_current_and_read_geometry()
    print('  ok ', scenario_tombstone_matches_current_and_read_geometry.__name__)
    for fn in (scenario_house_detail_second_review_words_and_null,
               scenario_house_detail_review_regressions,
               scenario_house_details_validation_and_edits,
               scenario_house_details_history_and_batch_undo,
               scenario_editable_fields_are_pinned,
               scenario_set_pitch_marks_the_person,
               scenario_unknown_field_or_piece_is_refused,
               scenario_move_wall_and_room_and_section,
               scenario_move_slides_an_opening_along_its_wall,
               scenario_rotate_building_and_accept_ghosts,
               scenario_add_wall_and_opening,
               scenario_openings_fit_short_walls,
               scenario_window_properties_validation_and_kind_change,
               scenario_door_style_schema_validation,
               scenario_door_leaves_and_legacy_glass,
               scenario_flat_window_to_door_leaf_limit,
               scenario_connected_window_to_door_leaf_limit,
               scenario_set_object_window_to_door_leaf_limit,
               scenario_registration_moves_every_piece_from_that_sheet,
               scenario_save_logs_fixes_and_a_plain_summary,
               scenario_delete_leaves_a_tombstone,
               scenario_registration_save_updates_the_store,
               scenario_an_id_shared_by_two_buildings_needs_the_building,
               scenario_llm_sized_numbers_are_refused_not_crashes,
               scenario_deleting_a_wall_tombstones_what_goes_with_it,
               scenario_gable_openings_follow_their_section,
               scenario_registration_needs_one_on_file,
               scenario_summaries_use_plain_labels_not_ids,
               scenario_turning_about_the_middle_is_one_edit):
        fn()
        print('  ok ', fn.__name__)
    # Per-end roof ends: each reported on its own so one failure does not hide the other.
    failed = []
    for fn in (scenario_looks_right_saves_flagged_roof_choice,
               scenario_test_card_sets_roof_ends,
               scenario_kind_switch_with_gable_window_refuses,
               scenario_malformed_roof_metadata_edit_is_safe,
               scenario_test_invalid_roof_ends_refused,
               scenario_roof_kind_switch_clears_ends,
               scenario_hip_end_with_window_names_the_remedy,
               scenario_derived_roof_edit_becomes_its_blocks_choice,
               scenario_dormer_edit_stays_a_person_section,
               scenario_a_choice_clears_its_blocks_flag):
        try:
            fn()
        except Exception as e:
            failed.append(fn.__name__)
            print('  FAIL', fn.__name__, repr(e)[:300])
        else:
            print('  ok ', fn.__name__)
    if failed:
        raise SystemExit(1)
