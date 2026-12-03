"""Real opening, porch-post and wall releases, followed by the idle safety net."""
import json
import math
import sys
import traceback
from test_twin_edit_fast_live import _page, _building, _move_walls, _wall_op, H, M, POOL


def _instrument(page):
    page.evaluate("""() => {
      const v=window.__twin, refresh=v.refreshBuildings.bind(v);
      window.__parityRefresh=[];
      v.refreshBuildings=async ids=>{
        const start=performance.now();await refresh(ids);
        window.__parityRefresh.push({ids,start,end:performance.now()});
      };
    }""")


def _assert_after_release(page, release, expected):
    before = page.evaluate('window.__parityRefresh.length')
    page.evaluate("""() => document.addEventListener('pointerup', () => {
      window.__parityReleased=performance.now();
    }, {capture:true})""")
    record, refused = M._release_record(page, release, expected)
    assert refused is None, refused
    proven = page.evaluate("async op=>(await import('/static/twin/scene_parity.js')).PARITY_PROVEN.has(op)", expected)
    if proven:
        page.wait_for_timeout(750)
    else:
        page.wait_for_function('(before)=>window.__parityRefresh.length>before', arg=before, timeout=60000)
    M._wait_settled(page)
    result = page.evaluate('async()=>window.__twin.verifyParity()')
    assert result['ok'] is True, result
    timing = page.evaluate('(before)=>window.__parityRefresh.length>before?window.__parityRefresh.at(-1):null', before)
    # beginEdit is called by the real pointerup handler at release.
    released = page.evaluate('window.__parityReleased')
    print('LIVE_PARITY ' + json.dumps({'op': expected, 'refresh_ms': timing['end']-timing['start'] if timing else None,
                                     'release_to_refresh_ms': timing['end']-released if timing else None,
                                     'proven': proven, 'settle_ms': record['settle']}))


def _sliding_window(building, level='L1', distance=.5):
    # The flat scene plan has wall openings (wall/at) and roof-gable openings
    # (section/gable/x or y). Only the former have opening_middle handles.
    walls = {w['id']: w for w in building['walls']}
    for piece in building['openings']:
        wall = walls.get(piece.get('wall'))
        if (piece.get('kind') != 'window' or piece.get('state') == 'ghost'
                or wall is None or wall.get('state') == 'ghost' or wall['level'] != level):
            continue
        length = math.dist(wall['from'], wall['to'])
        for by in (distance, -distance):
            if piece['width']/2 <= piece['at'] + by <= length - piece['width']/2:
                return piece, wall, by
    raise AssertionError(f'Fixture has no wall-hosted window with {distance} ft of travel on {level}')


def opening():
    with _page() as page:
        _instrument(page)
        building = _building(page)
        # A window has a clear middle handle and room to slide along its wall.
        piece, wall, by = _sliding_window(building)
        H.choose_floor(page, POOL + ':L1')
        centre = [(a+b)/2 for a,b in zip(wall['from'], wall['to'])]
        H.look_at(page, POOL, (centre[0]+15, centre[1]-22, 20), (*centre, 4))
        page.evaluate('([id,bid])=>window.__editor.clickPiece(id,bid)', [piece['id'], POOL])
        H.settle(page)
        handle = next(h for h in H.editor_state(page, 'handles')
                      if h['kind'] == 'opening_middle' and h['id'] == piece['id'])
        axis = [b-a for a,b in zip(wall['from'], wall['to'])]
        length = math.hypot(*axis)
        start = H.screen_of_world(page, *handle['at'], POOL)
        end = H.screen_of_world(page, handle['at'][0]+axis[0]/length*by,
                                handle['at'][1]+axis[1]/length*by, handle['at'][2], POOL)
        _assert_after_release(page, lambda: M._mouse_release(page, start, end), 'move_hosted')


def post():
    with _page() as page:
        _instrument(page)
        building = _building(page)
        porch = next(p for p in building['porches'] if p.get('columns'))
        column = porch['columns'][0]
        pid = column.get('id') or 'post:' + porch['id'] + ':0'
        room = next((r for r in building['rooms'] if r['id'] == porch['id']), {})
        level_id = porch.get('level') or room.get('level') or building['levels'][0]['id']
        level = next(l for l in building['levels'] if l['id'] == level_id)
        H.choose_floor(page, POOL + ':' + level_id)
        x,y = column['at']
        z = porch.get('floor', level.get('elevation', 0)) + room.get('floor_offset_ft', 0)
        H.look_at(page, POOL, (x+10,y-14,z+12), (x,y,z+2))
        page.evaluate('([id,bid])=>window.__editor.clickPiece(id,bid)', [pid, POOL])
        H.settle(page)
        handle = next(h for h in H.editor_state(page, 'handles')
                      if h['kind'] == 'porch_post' and h['id'] == pid)
        start = H.screen_of_world(page, *handle['at'], POOL)
        end = H.screen_of_world(page, handle['at'][0]+1, handle['at'][1], handle['at'][2], POOL)
        _assert_after_release(page, lambda: M._mouse_release(page, start, end), 'update_porch_post')


def wall():
    with _page() as page:
        _instrument(page)
        op = _wall_op(_move_walls(page)[1])
        _assert_after_release(page, lambda: M._wall_drag(page, op), 'move_wall')


if __name__ == '__main__':
    failures = 0
    for case in (opening, post, wall):
        try:
            case()
            print('PASS ' + case.__name__)
        except M.MeasurementSkipped as error:
            print('SKIP ' + str(error))
            break
        except PermissionError as error:
            print('BLOCKED Chromium process launch: ' + str(error))
            failures += 1
            break
        except Exception:
            failures += 1
            traceback.print_exc()
    sys.exit(bool(failures))
