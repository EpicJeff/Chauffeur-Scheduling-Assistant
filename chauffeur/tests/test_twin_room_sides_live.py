"""Real side-handle acceptance; written here, run by the manager in Chrome.

Run from chauffeur/: python tests/test_twin_room_sides_live.py
Uses scratch household storage and the existing Add porch UI helpers. All edits
use pointer gestures; hooks only observe state and frame/project the camera.
"""
from copy import deepcopy
import math
from pathlib import Path
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
# This module sets scratch CHAUFFEUR_DATA_DIR before importing app services.
import test_twin_add_porch_live as A

H, M = A.H, A.M
TIMEOUT = A.TIMEOUT


def _page():
    # The Add porch rig serves the editor and owns the browser, as every twin live test does.
    return A._page()


def _room(plan, bid, rid):
    return next(r for r in A._building(plan, bid)['rooms'] if r['id'] == rid)


def _sides(page, rid):
    return [h for h in H.editor_state(page, 'handles')
            if h['kind'] == 'room_side' and h['id'] == rid]


def _frame_room(page, bid, rid):
    room = _room(A._plan(page), bid, rid)
    H.choose_floor(page, f'{bid}:{room["level"]}')
    centre = [sum(p[i] for p in room['polygon']) / len(room['polygon']) for i in (0, 1)]
    level = next(l for l in A._building(A._plan(page), bid)['levels'] if l['id'] == room['level'])
    H.look_down(page, bid, *centre, height=45 + level['elevation'])
    A._settled(page)
    # Choosing the floor selects the level; the side handles need the room.
    if H.editor_state(page, 'selection')['id'] != rid:
        A._select_scene(page, bid, room['level'], rid)
        page.click('#rail-select')
        A._settled(page)
    return room


def _drag_side(page, bid, rid, handle, by, kind="room_side"):
    # Start on the actual bar's centre, including its raised porch-floor height.
    # Translation to pixels uses two points on the same floor; using the bar's
    # pixel centre for the press prevents floor_offset_ft from missing the hit.
    handles = [h for h in H.editor_state(page, 'handles') if h['kind'] == kind]
    index = next(i for i, h in enumerate(handles) if h['at'] == handle['at'])
    node = page.locator(f'.editor-handle-{kind}').nth(index)
    box = node.bounding_box()
    assert box, 'Side bar is not visible'
    start = [box['x'] + box['width'] / 2, box['y'] + box['height'] / 2]
    room = _room(A._plan(page), bid, rid)
    xy = handle['at'][:2]
    level = next(l for l in A._building(A._plan(page), bid)['levels'] if l['id'] == room['level'])
    delta_pixels = page.evaluate("""([p,by,key,offset]) => {
        const a=window.__twin.screenOfFloor(...p,key,offset);
        const b=window.__twin.screenOfFloor(p[0]+by[0],p[1]+by[1],key,offset);
        return [b[0]-a[0],b[1]-a[1]];
    }""", [xy, by, f'{bid}:{room["level"]}', handle['at'][2] - level['elevation']])
    end = [start[i] + delta_pixels[i] for i in (0, 1)]
    for point in (start, end):
        H._on_canvas(page, *point)
    # Default 1-inch snapping absorbs mouse pixel rounding at whole-foot targets.
    page.mouse.move(*start)
    page.mouse.down()
    try:
        page.mouse.move(*end, steps=4)  # Each preview move rebuilds the twin (~2 s here).
        H.settle(page, 2)
    finally:
        page.mouse.up()


def _record_ops(page):
    ops = []

    def record(request):
        if request.method == 'POST' and request.url.split('?')[0].endswith('/api/house/editor/op'):
            ops.append(request.post_data_json['op'])

    page.on('request', record)
    return ops


def _assert_selected(page, bid, rid):
    state = H.editor_state(page, 'selection')
    assert state['kind'] == 'room' and state['id'] == rid and state['building'] == bid, state
    assert page.locator('#properties-content #piece-card').is_visible()


def scenario_porch_side_moves_posts_and_one_undo():
    with _page() as page:
        bid, rid, _, _ = A._add_porch(page)
        room = _frame_room(page, bid, rid)
        # Add porch helper draws off the house's left side: minimum x is open.
        outer = min(p[0] for p in room['polygon'])
        handle = next(h for h in _sides(page, rid) if abs(h['at'][0] - outer) < 1e-6)
        before = deepcopy(H.model())
        b = A._building(before, bid)
        porch = next(p for p in b['porches_detail'] if p['id'] == rid)
        outer_posts = [(i, c['at']) for i, c in enumerate(porch['columns']) if abs(c['at'][0] - outer) <= 1]
        assert outer_posts, 'Fixture has no posts on the outer side'
        ops = _record_ops(page)
        operation = A._operation(page, 'move_joints', lambda: _drag_side(page, bid, rid, handle, [-3, 0]))
        assert ops == [operation], ops
        assert operation['building'] == bid
        moved = H.model()
        expected = [[x - 3 if abs(x - outer) < 1e-6 else x, y] for x, y in room['polygon']]
        actual = _room(moved, bid, rid)['polygon']
        assert len(actual) == 4 and all(any(math.dist(p, q) < 1e-5 for q in expected) for p in actual), (actual, expected)
        after_porch = next(p for p in A._building(moved, bid)['porches_detail'] if p['id'] == rid)
        for i, at in outer_posts:
            assert math.dist(after_porch['columns'][i]['at'], [at[0] - 3, at[1]]) < 1e-5
        _assert_selected(page, bid, rid)
        page.get_by_role('button', name='Undo', exact=True).click()  # Exactly once.
        page.wait_for_function("""([bid,rid,points]) => {
            const r=window.__twin.plan.buildings.find(b=>b.id===bid).rooms.find(r=>r.id===rid);
            return r.polygon.length===points.length && points.every(p=>r.polygon.some(q=>Math.hypot(p[0]-q[0],p[1]-q[1])<1e-5));
        }""", arg=[bid, rid, room['polygon']], timeout=TIMEOUT)
        A._settled(page)
        assert H.model() == before, 'One Undo must restore polygon, posts and the complete model'


def scenario_porch_house_side_has_no_handle():
    with _page() as page:
        bid, rid, _, _ = A._add_porch(page)
        room = _frame_room(page, bid, rid)
        house_x = max(p[0] for p in room['polygon'])
        handles = _sides(page, rid)
        assert len(handles) == 3, handles
        assert all(abs(h['at'][0] - house_x) > 1e-5 for h in handles), handles
        assert page.locator('.editor-handle-room_side').count() == 3


def scenario_room_side_grows_two_feet_and_stays_selected():
    with _page() as page:
        building, level, _, start, _, key = A._frame(page)
        bid = building['id']
        # Detached rectangle avoids changing an unrelated house wall.
        a, b = [start[0] - 22, start[1]], [start[0] - 10, start[1] + 8]
        H.look_down(page, bid, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, height=45 + level['elevation'])
        A._settled(page)
        old_ids = {r['id'] for r in A._building(H.model(), bid)['rooms']}
        page.get_by_role('button', name='Draw room', exact=True).click()
        A._operation(page, 'draw_room', lambda: A._drag(page, a, b, key))
        added = [r for r in A._building(H.model(), bid)['rooms'] if r['id'] not in old_ids]
        assert len(added) == 1, added
        rid = added[0]['id']
        page.keyboard.press('Escape')
        A._select_scene(page, bid, level['id'], rid)
        room = _frame_room(page, bid, rid)
        handles = _sides(page, rid)
        assert len(handles) == 4, handles
        left = min(p[0] for p in room['polygon'])
        handle = next(h for h in handles if abs(h['at'][0] - left) < 1e-6)
        ops = _record_ops(page)
        operation = A._operation(page, 'move_joints', lambda: _drag_side(page, bid, rid, handle, [-2, 0]))
        assert ops == [operation], ops
        after = _room(H.model(), bid, rid)
        expected = [[x - 2 if abs(x - left) < 1e-6 else x, y] for x, y in room['polygon']]
        assert len(after['polygon']) == 4 and all(any(math.dist(p, q) < 1e-5 for q in expected) for p in after['polygon'])
        _assert_selected(page, bid, rid)


def scenario_stairs_slide_follow_side_and_each_undo():
    with _page() as page:
        bid, rid, _, _ = A._add_porch(page)
        room = _frame_room(page, bid, rid)
        outer = min(p[0] for p in room['polygon'])
        handle = next(h for h in _sides(page, rid) if abs(h['at'][0] - outer) < 1e-6)
        index = next(i for i, h in enumerate(_sides(page, rid)) if h['edge'] == handle['edge'])
        before = deepcopy(H.model())
        ops = _record_ops(page)
        # Handles ignore pointer events; the canvas hit-tests them, so press at the bar's centre.
        bar = page.locator('.editor-handle-room_side').nth(index).bounding_box()
        assert bar, 'Side bar is not visible'
        page.mouse.click(bar['x'] + bar['width'] / 2, bar['y'] + bar['height'] / 2)
        A._settled(page)
        assert H.editor_state(page, 'selection')['kind'] == 'porch_side'
        assert not ops, 'A side click must send no operation'
        A._operation(page, 'add_porch_stair', lambda: page.get_by_role('button', name='Add stairs', exact=True).click())
        after_add = deepcopy(H.model())
        porch = lambda model: next(p for p in A._building(model, bid)['porches_detail'] if p['id'] == rid)
        stair = porch(after_add)['stairs'][0]
        assert H.editor_state(page, 'selection')['kind'] == 'porch_stair'
        polygon = room['polygon']
        a, b = polygon[handle['edge']], polygon[(handle['edge'] + 1) % len(polygon)]
        length = math.dist(a, b)
        axis = [(b[i] - a[i]) / length for i in (0, 1)]
        middle = next(h for h in H.editor_state(page, 'handles') if h['kind'] == 'porch_stair_middle')
        box = page.locator('.editor-handle-porch_stair_middle').bounding_box()
        assert box
        start = [box['x'] + box['width']/2, box['y'] + box['height']/2]
        level = next(l for l in A._building(A._plan(page), bid)['levels'] if l['id'] == room['level'])
        delta = page.evaluate("""([at,axis,key,offset]) => {
            const a=window.__twin.screenOfFloor(at[0],at[1],key,offset);
            const b=window.__twin.screenOfFloor(at[0]+2*axis[0],at[1]+2*axis[1],key,offset);
            return [b[0]-a[0],b[1]-a[1]];
        }""", [middle['at'], axis, f'{bid}:{room["level"]}', middle['at'][2] - level['elevation']])
        end = [start[i] + delta[i] for i in (0, 1)]

        def slide():
            page.mouse.move(*start)
            page.mouse.down()
            try:
                page.mouse.move(*end, steps=4)
                H.settle(page, 2)
            finally:
                page.mouse.up()

        A._operation(page, 'update_porch_stair', slide)
        after_slide = deepcopy(H.model())
        expected = [stair['at'][i] + 2*axis[i] for i in (0, 1)]
        assert math.dist(porch(after_slide)['stairs'][0]['at'], expected) < 1e-5
        A._select_scene(page, bid, room['level'], rid)
        page.click('#rail-select')
        handle = next(h for h in _sides(page, rid) if h['edge'] == handle['edge'])
        A._operation(page, 'move_joints', lambda: _drag_side(page, bid, rid, handle, [-3, 0]))
        assert math.dist(porch(H.model())['stairs'][0]['at'], [expected[0]-3, expected[1]]) < 1e-5
        assert [op['op'] for op in ops] == ['add_porch_stair', 'update_porch_stair', 'move_joints']
        for step, model in zip(('move', 'slide', 'add'), (after_slide, after_add, before)):
            # Each Undo must reach the server before the next one is pressed.
            page.wait_for_function("() => !document.getElementById('rail-undo').disabled", timeout=TIMEOUT)
            with page.expect_response(lambda r: r.request.method == 'POST' and r.url.split('?')[0].endswith('/revert'),
                                      timeout=TIMEOUT) as pending:
                page.get_by_role('button', name='Undo', exact=True).click()
            assert pending.value.status == 200, pending.value.text()
            A._settled(page)
            now = H.model()
            if now != model:
                got, want = A._building(now, bid), A._building(model, bid)
                diff = {k: (got.get(k), want.get(k)) for k in set(got) | set(want) if got.get(k) != want.get(k)}
                for key, (g, w) in list(diff.items()):
                    if isinstance(g, list) and isinstance(w, list) and all(isinstance(x, dict) and 'id' in x for x in g + w):
                        g, w = {x['id']: x for x in g}, {x['id']: x for x in w}
                        diff[key] = {i: (g.get(i), w.get(i)) for i in set(g) | set(w) if g.get(i) != w.get(i)}
                raise AssertionError(f'Undo of {step} is not exactly one step: {diff}' if diff else f'Undo of {step}: difference outside the building')


def scenario_porch_corner_drag_delete_and_each_undo():
    with _page() as page:
        bid, rid, _, _ = A._add_porch(page)
        room = _frame_room(page, bid, rid)
        outer = min(p[0] for p in room['polygon'])
        handle = next(h for h in H.editor_state(page, 'handles')
                      if h['kind'] == 'porch_insert' and abs(h['at'][0] - outer) < 1e-6)
        before = deepcopy(H.model())
        ops = _record_ops(page)
        operation = A._operation(page, 'split_wall', lambda:
                                 _drag_side(page, bid, rid, handle, [-4, 0], 'porch_insert'))
        assert ops == [operation], ops
        assert operation['building'] == bid and 'to' in operation, operation
        after_drag = deepcopy(H.model())
        pulled = _room(after_drag, bid, rid)
        expected = [handle['at'][0] - 4, handle['at'][1]]
        assert len(pulled['polygon']) == len(room['polygon']) + 1
        assert any(math.dist(p, expected) < 1e-5 for p in pulled['polygon']), pulled['polygon']
        _assert_selected(page, bid, rid)
        assert 'Tap + to add a corner. Alt-click a corner to remove it.' in page.locator('#piece-card').inner_text()
        corners = [h for h in H.editor_state(page, 'handles') if h['kind'] == 'joint']
        index, corner = next((i, h) for i, h in enumerate(corners) if math.dist(h['at'][:2], expected) < 1e-5)
        box = page.locator('.editor-handle-joint').nth(index).bounding_box()
        assert box, 'New porch corner must be visible'

        def remove_corner():
            page.keyboard.down('Alt')
            try:
                page.mouse.click(box['x'] + box['width']/2, box['y'] + box['height']/2)
            finally:
                page.keyboard.up('Alt')

        removed = A._operation(page, 'delete', remove_corner)
        assert removed == {'op': 'delete', 'building': bid, 'id': corner['id']}, removed
        assert [op['op'] for op in ops] == ['split_wall', 'delete'], ops
        assert _room(H.model(), bid, rid)['polygon'] == room['polygon']
        _assert_selected(page, bid, rid)
        for step, model in (('delete', after_drag), ('insert', before)):
            page.wait_for_function("() => !document.getElementById('rail-undo').disabled", timeout=TIMEOUT)
            with page.expect_response(lambda r: r.request.method == 'POST' and r.url.split('?')[0].endswith('/revert'),
                                      timeout=TIMEOUT) as pending:
                page.get_by_role('button', name='Undo', exact=True).click()
            assert pending.value.status == 200, pending.value.text()
            A._settled(page)
            assert H.model() == model, f'One Undo of {step} must restore the complete previous model'


def main():
    scenarios = [scenario_porch_corner_drag_delete_and_each_undo,
                 scenario_porch_side_moves_posts_and_one_undo,
                 scenario_stairs_slide_follow_side_and_each_undo,
                 scenario_porch_house_side_has_no_handle,
                 scenario_room_side_grows_two_feet_and_stays_selected]
    passed = failed = skipped = 0
    try:
        for scenario in scenarios:
            try:
                scenario()
            except M.MeasurementSkipped as error:
                skipped += 1
                print('skip', scenario.__name__, error)
            except Exception:
                failed += 1
                traceback.print_exc(limit=8)
                print('FAIL', scenario.__name__)
            else:
                passed += 1
                print('ok  ', scenario.__name__)
        print(f'{passed}/{len(scenarios)} passed; {skipped} skipped; {failed} failed')
        return int(failed > 0)
    finally:
        if A.SERVED is not None:
            A.SERVED.stop()


if __name__ == '__main__':
    sys.exit(main())
