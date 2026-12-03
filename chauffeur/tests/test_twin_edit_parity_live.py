"""Real opening, porch-post and wall releases, followed by the idle safety net."""
import argparse
from contextlib import contextmanager, nullcontext
from unittest.mock import patch
import json
import math
import sys
import traceback
from test_twin_edit_fast_live import _page as _fixture_page, _move_walls, _wall_op, H, M, POOL as FIXTURE_BUILDING

HOUSE = 'fixture'
POOL = FIXTURE_BUILDING


def _prepare_demo(_):
    # The invented two-building gutter demo is also used by test_twin_gutters_live.
    # Seed scratch auth directly: H.seed() would read the household fixture first.
    from services import maps, storage, twin_library, twin_plan, twin_store
    from services.twin_model_bridge import assemble
    from tools.demo_seed import synthetic_plan
    maps.get_mapbox_api_key = lambda: ''
    twin_library._urlopen = H.p0view._stub_urlopen
    if not H.STATE.get('token'):
        storage.patch_settings({'auth_enforce': True})
        storage.add_member(dict(H.PARENT))
        storage.set_member_password(H.PARENT['id'], 'correct horse battery staple')
        H.STATE['token'] = storage.create_member_token(H.PARENT['id'])
    plan, _warnings = twin_plan.normalize(synthetic_plan())
    model, _warnings = assemble(plan)
    twin_store.update_model(lambda _: model, kind='build')


@contextmanager
def _page():
    with patch.object(M, '_prepare', _prepare_demo) if HOUSE == 'demo' else nullcontext():
        with _fixture_page() as page:
            yield page


def _building(page):
    return page.evaluate('(id) => window.__twin.plan.buildings.find(b => b.id === id)', POOL)


def _instrument(page):
    page.evaluate("""() => {
      const v=window.__twin, refresh=v.refreshBuildings.bind(v);
      window.__parityRefresh=[];
      window.__parityMeasure=null;
      window.__parityStop=async()=>{
        const m=window.__parityMeasure;
        if(!m || m.done)return;
        // Include the first painted frame after the refresh, so a synchronous
        // build that ends between callbacks cannot hide its blocking interval.
        await new Promise(requestAnimationFrame);
        m.end=performance.now();m.done=true;cancelAnimationFrame(m.raf);
        if(m.observer){m.tasks.push(...m.observer.takeRecords());m.observer.disconnect();}
        m.long_tasks_ms=m.tasks.reduce((sum,t)=>sum+Math.max(0,
          Math.min(t.startTime+t.duration,m.end)-Math.max(t.startTime,m.release)),0);
        m.buildings=v.plan.buildings.length;m.triangles=v.stats().triangles;
      };
      v.refreshBuildings=async (...args)=>{
        const start=performance.now();await refresh(...args);
        await window.__parityStop();
        window.__parityRefresh.push({ids:args[0],start,end:performance.now()});
      };
    }""")


def _assert_after_release(page, release, expected):
    before = page.evaluate('window.__parityRefresh.length')
    page.evaluate("""() => {
      const m=window.__parityMeasure={release:null,last:null,worst_frame_ms:0,tasks:[],done:false};
      // Install before release; start counting at the real pointerup boundary.
      const frame=t=>{if(m.release!==null){
        if(m.last!==null)m.worst_frame_ms=Math.max(m.worst_frame_ms,t-m.last);
        m.last=t;
      }if(!m.done)m.raf=requestAnimationFrame(frame);};
      m.raf=requestAnimationFrame(frame);
      try{m.observer=new PerformanceObserver(list=>m.tasks.push(...list.getEntries()));
        m.observer.observe({type:'longtask',buffered:false});}catch{m.observer=null;}
      const released=event=>{
        if(event.target!==window.__twin.renderer3.domElement)return;
        m.release=performance.now();m.last=m.release;
        document.removeEventListener('pointerup',released,true);
      };
      document.addEventListener('pointerup',released,{capture:true});
    }""")
    record, refused = M._release_record(page, release, expected)
    assert refused is None, refused
    proven = page.evaluate("async op=>(await import('/static/twin/scene_parity.js')).PARITY_PROVEN.has(op)", expected)
    if proven:
        page.wait_for_timeout(750)
    else:
        page.wait_for_function('(before)=>window.__parityRefresh.length>before', arg=before, timeout=60000)
    M._wait_settled(page)
    page.evaluate('async()=>window.__parityStop()')
    sample = page.evaluate("""() => {
      const m=window.__parityMeasure;
      return {released:m.release,worst_frame_ms:m.worst_frame_ms,long_tasks_ms:m.long_tasks_ms,
        buildings:m.buildings,triangles:m.triangles};
    }""")
    result = page.evaluate('async()=>window.__twin.verifyParity()')
    assert result['ok'] is True, result
    timing = page.evaluate('(before)=>window.__parityRefresh.length>before?window.__parityRefresh.at(-1):null', before)
    print('LIVE_PARITY ' + json.dumps({'op': expected, 'house': HOUSE,
                                     'refresh_ms': timing['end']-timing['start'] if timing else None,
                                     'release_to_refresh_ms': timing['end']-sample['released'] if timing else None,
                                     'worst_frame_ms': sample['worst_frame_ms'],
                                     'long_tasks_ms': sample['long_tasks_ms'],
                                     'buildings': sample['buildings'], 'triangles': sample['triangles'],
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
        op = ({'op':'move_wall','building':POOL,'wall':next(w['id'] for w in _building(page)['walls']
               if w.get('exterior') and w['level']=='L1'),'by':1}
              if HOUSE == 'demo' else _wall_op(_move_walls(page)[1]))
        _assert_after_release(page, lambda: M._wall_drag(page, op), 'move_wall')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--house', choices=('fixture', 'demo'), default='fixture',
                        help='fixture: existing fast-live fixture; demo: invented two-building gutter house')
    HOUSE = parser.parse_args().house
    POOL = 'synth-house' if HOUSE == 'demo' else FIXTURE_BUILDING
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
