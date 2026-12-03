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


def _drag_side(page, bid, rid, handle, by):
    # Start on the actual bar's centre, including its raised porch-floor height.
    # Translation to pixels uses two points on the same floor; using the bar's
    # pixel centre for the press prevents floor_offset_ft from missing the hit.
    handles = _sides(page, rid)
    index = next(i for i, h in enumerate(handles) if h['edge'] == handle['edge'])
    node = page.locator('.editor-handle-room_side').nth(index)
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


def main():
    scenarios = [scenario_porch_side_moves_posts_and_one_undo,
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
