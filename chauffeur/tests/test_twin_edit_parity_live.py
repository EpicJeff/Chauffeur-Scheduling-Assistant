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
    from tools.demo_seed import synthetic_plan
    maps.get_mapbox_api_key = lambda: ''
    twin_library._urlopen = H.p0view._stub_urlopen
    if not H.STATE.get('token'):
        storage.patch_settings({'auth_enforce': True})
        storage.add_member(dict(H.PARENT))
        storage.set_member_password(H.PARENT['id'], 'correct horse battery staple')
        H.STATE['token'] = storage.create_member_token(H.PARENT['id'])
    plan, _warnings = twin_plan.normalize(synthetic_plan())
    # A fresh page (and start_over between cases) has no current round to mutate.
    twin_store.push_round(plan, kind='build')


@contextmanager
def _page():
    open_editor = H.open_editor

    def tracked_open(page, *args, **kwargs):
        page.add_init_script('(' + WARM_INSTRUMENT + ')()')
        return open_editor(page, *args, **kwargs)

    with (patch.object(M, '_prepare', _prepare_demo) if HOUSE == 'demo' else nullcontext(),
          patch.object(H, 'open_editor', tracked_open)):
        with _fixture_page() as page:
            yield page


def _building(page):
    return page.evaluate('(id) => window.__twin.plan.buildings.find(b => b.id === id)', POOL)


WARM_INSTRUMENT = """() => {
      // Install before navigation/boot so an in-flight load-time compile is
      // still visible if it overlaps a later measurement window.
      const warm=window.__parityWarm={pending:0,log:[]};
      let twin;
      Object.defineProperty(window,'__twin',{configurable:true,get:()=>twin,set:v=>{
        twin=v;if(!v)return;
        for(const [owner,name] of [[v.renderer3,'compileAsync'],[v,'compileBehind'],[v,'compileModelMaterials']]){
          if(typeof owner?.[name]!=='function')continue;
          const original=owner[name].bind(owner);
          owner[name]=async(...args)=>{
            const row={source:name,start:performance.now(),end:null};
            warm.log.push(row);++warm.pending;
            try{return await original(...args);}finally{row.end=performance.now();--warm.pending;}
          };
        }
      }});
    }"""


INSTRUMENT = """async () => {
      const v=window.__twin, refresh=v.refreshBuildings.bind(v);
      const {beginEdit}=await import('/static/twin/edit_timing.js');
      const rebuild=v.rebuild.bind(v);
      window.__parityRefresh=[];
      window.__parityRebuild=[];window.__parityRefreshing=0;
      window.__paritySettles=[];
      const settle=v.settle.bind(v);
      v.settle=async(plan,options={})=>{
        const row={phase:options.op==null?'correction':'release',start:performance.now(),end:null,path:null};
        window.__paritySettles.push(row);
        const index=window.__parityRebuild.length;
        try{
          const result=await settle(plan,options);row.path=result.path;return result;
        }finally{
          row.end=performance.now();
          for(const rebuild of window.__parityRebuild.slice(index))rebuild.path=row.path;
        }
      };
      const fetchAnswer=window.fetch.bind(window);
      window.fetch=async(...args)=>{
        const m=window.__parityMeasure,response=await fetchAnswer(...args);
        if(m && !m.done && String(args[0]?.url ?? args[0]).split('?')[0].endsWith('/api/house/editor/op')){
          // The editor consumes text(), then parses the authoritative answer.
          const read=response.text.bind(response);
          response.text=async()=>{const body=await read();if(response.ok)m.answer_at=performance.now();return body;};
        }
        return response;
      };
      v.rebuild=async (plan,options={})=>{
        const timing=options.timing || beginEdit({op:'parity_refresh'}),start=performance.now();
        const result=await rebuild(plan,{...options,timing});
        window.__parityRebuild.push({start,end:performance.now(),rebuilt:timing.buildings_rebuilt,
          reused:timing.buildings_reused,path:window.__parityRefreshing?'refresh':null,yard_reused:timing.yard_reused,
          // Deferred yard work updates timing after the building promise ends.
          get yard_rebuilt_parts(){return timing.yard_rebuilt_parts;}});
        // settle reads the adoption result.
        return result;
      };
      window.__parityMeasure=null;
      window.__parityStop=async()=>{
        const m=window.__parityMeasure;
        if(!m || m.done)return;
        // Keep sampling through paint. Explicitly count this callback's delta:
        // it may run before the sampler's callback in the same rAF batch.
        await new Promise(requestAnimationFrame);
        await new Promise(resolve=>requestAnimationFrame(t=>{m.frame(t);resolve();}));
        m.end=performance.now();m.done=true;cancelAnimationFrame(m.raf);
        if(m.observer){m.tasks.push(...m.observer.takeRecords());m.observer.disconnect();}
        const tasks=m.tasks.filter(t=>t.startTime<m.end && t.startTime+t.duration>m.release);
        m.long_tasks_ms=tasks.reduce((sum,t)=>sum+Math.max(0,
          Math.min(t.startTime+t.duration,m.end)-Math.max(t.startTime,m.release)),0);
        m.max_long_task_ms=Math.max(0,...tasks.map(t=>t.duration));
        m.long_tasks=tasks.map(t=>[t.startTime-m.release,t.duration]);
        m.buildings=v.plan.buildings.length;m.triangles=v.stats().triangles;
      };
      v.refreshBuildings=async (...args)=>{
        const start=performance.now(),index=window.__parityRebuild.length;
        ++window.__parityRefreshing;
        try{
          await refresh(...args);
          const end=performance.now();
          await v.afterNextRender();await new Promise(requestAnimationFrame);
          window.__parityRefresh.push({ids:args[0],start,end,painted:performance.now(),
            rebuilds:window.__parityRebuild.slice(index)});
        }finally{--window.__parityRefreshing;}
      };
    }"""


START_MEASURE = """() => {
      const v=window.__twin,warm=window.__parityWarm,bake=v.bake?.state?.();
      const m=window.__parityMeasure={release:null,last:null,worst_frame_ms:0,tasks:[],done:false,
        measure_start:performance.now(),answer_at:null,drag_start:null,drag_last:null,drag_frames:[],
        shader_warmup_finished:window.__editor?.ready===true && warm.pending===0,
        bake_finished:bake?!!bake.key && !bake.baking && !bake.paused && !bake.error
          && bake.done>=bake.total && !bake.stale?.length:null,
        bake_state:bake?{baking:bake.baking,done:bake.done,total:bake.total,
          stale:bake.stale?.length ?? 0,paused:!!bake.paused,error:!!bake.error}:null};
      // Install before release; start counting at the real pointerup boundary.
      m.frame=t=>{
        if(m.drag_start!==null && m.release===null){
          if(m.drag_last!==null)m.drag_frames.push(Math.max(0,t-m.drag_last));
          m.drag_last=t;
        }
        if(m.release!==null){
          if(m.last!==null)m.worst_frame_ms=Math.max(m.worst_frame_ms,t-m.last);
          m.last=t;
        }
      };
      const frame=t=>{m.frame(t);if(!m.done)m.raf=requestAnimationFrame(frame);};
      m.raf=requestAnimationFrame(frame);
      try{m.observer=new PerformanceObserver(list=>m.tasks.push(...list.getEntries()));
        m.observer.observe({type:'longtask',buffered:true});}catch{m.observer=null;}
      const pressed=event=>{
        if(event.target!==window.__twin.renderer3.domElement)return;
        m.drag_start=performance.now();m.drag_last=m.drag_start;
        document.removeEventListener('pointerdown',pressed,true);
      };
      document.addEventListener('pointerdown',pressed,{capture:true});
      const released=event=>{
        if(m.release!==null)return;
        if(event.type==='keydown' ? event.key!=='Escape' : event.target!==window.__twin.renderer3.domElement)return;
        m.release=performance.now();m.last=m.release;
        if(m.drag_last!==null)m.drag_frames.push(Math.max(0,m.release-m.drag_last));
        document.removeEventListener('pointerup',released,true);
        window.removeEventListener('keydown',released,true);
      };
      document.addEventListener('pointerup',released,{capture:true});
      // Scene tools stop Escape at document capture, so observe it above them.
      window.addEventListener('keydown',released,{capture:true});
    }"""


SAMPLE = """() => {
      const m=window.__parityMeasure,relative=t=>t==null?null:t-m.release;
      const inWindow=row=>row.start<m.end && (row.end??m.end)>=m.release;
      const settles=window.__paritySettles.filter(inWindow).map(row=>({...row,start:relative(row.start),end:relative(row.end)}));
      const correction=settles.filter(row=>row.phase==='correction').at(-1);
      const drag=m.drag_frames.slice().sort((a,b)=>a-b),n=drag.length;
      const drag_frames_ms={count:n,median:n?(drag[Math.floor((n-1)/2)]+drag[Math.floor(n/2)])/2:null,
        p95:n?drag[Math.ceil(n*.95)-1]:null,max:n?drag[n-1]:null};
      return {drag_frames_ms,released:m.release,worst_frame_ms:m.worst_frame_ms,long_tasks_ms:m.long_tasks_ms,
        max_long_task_ms:m.max_long_task_ms,long_tasks:m.long_tasks,
        measure_start:m.measure_start,shader_warmup_finished:m.shader_warmup_finished,
        bake_finished:m.bake_finished,bake_state:m.bake_state,
        shader_log:window.__parityWarm.log.filter(inWindow).map(row=>({...row,start:relative(row.start),end:relative(row.end)})),
        answer_at:relative(m.answer_at),correction_path:correction?.path??null,settles,
        settle_start:Object.fromEntries(['release','correction'].map(phase=>[phase,settles.find(row=>row.phase===phase)?.start??null])),
        settle_end:Object.fromEntries(['release','correction'].map(phase=>[phase,settles.filter(row=>row.phase===phase).at(-1)?.end??null])),
        rebuild_log:window.__parityRebuild.filter(inWindow).map(row=>({...row,start:relative(row.start),end:relative(row.end)})),
        refresh_start:window.__parityRefresh.filter(inWindow).map(row=>relative(row.start)),
        refresh_end:window.__parityRefresh.filter(inWindow).map(row=>relative(row.end)),
        buildings:m.buildings,triangles:m.triangles};
    }"""


def _instrument(page):
    page.evaluate(INSTRUMENT)


def _assert_after_release(page, release, expected, proven_key=None):
    before = page.evaluate('window.__parityRefresh.length')
    page.evaluate(START_MEASURE)
    record, refused = M._release_record(page, release, expected)
    assert refused is None, refused
    proven = page.evaluate("async key=>(await import('/static/twin/scene_parity.js')).PARITY_PROVEN.has(key)", proven_key or expected)
    # Both proven corrections and unproven edits may have a delayed refresh.
    # Never start the cold parity check while that work is pending/in flight.
    page.wait_for_function("""() => window.__editor.editRefreshIdle()
        && !window.__parityRefreshing && !window.__twin.yardSettling""", timeout=60000)
    M._wait_settled(page)
    page.evaluate('async()=>window.__parityStop()')
    sample = page.evaluate(SAMPLE)
    if not proven:
        assert (page.evaluate('(before)=>window.__parityRefresh.length>before', before)
                or any(row['path'] == 'rebuild' for row in sample['settles'])), 'Unproven edit had no cold repair'
    result = page.evaluate('async()=>window.__twin.verifyParity()')
    assert result['ok'] is True, result
    timing = page.evaluate('(before)=>window.__parityRefresh.length>before?window.__parityRefresh.at(-1):null', before)
    refreshes = page.evaluate('(before)=>window.__parityRefresh.slice(before)', before)
    if expected == 'move_hosted' and HOUSE in ('fixture', 'demo'):
        assert not refreshes, f'Proven opening move scheduled {len(refreshes)} safety refreshes'
    print('LIVE_PARITY ' + json.dumps({**{key: value for key, value in sample.items() if key != 'released'},
                                     'op': expected, 'house': HOUSE,
                                     'refresh_ms': timing['end']-timing['start'] if timing else None,
                                     'release_to_refresh_ms': timing['painted']-sample['released'] if timing else None,
                                     'worst_frame_ms': sample['worst_frame_ms'],
                                     'long_tasks_ms': sample['long_tasks_ms'],
                                     'max_long_task_ms': sample['max_long_task_ms'],
                                     'refresh_count': len(refreshes), 'refreshes': refreshes,
                                     'buildings': sample['buildings'], 'triangles': sample['triangles'],
                                     'proven': proven, 'settle_ms': record['settle'],
                                     'refresh_in_settle': record.get('refresh_in_settle')}))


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


def _wall_operation(page):
    return ({'op':'move_wall','building':POOL,'wall':next(w['id'] for w in _building(page)['walls']
             if w.get('exterior') and w['level']=='L1'),'by':1}
            if HOUSE == 'demo' else _wall_op(_move_walls(page)[1]))


def wall():
    with _page() as page:
        _instrument(page)
        _assert_after_release(page, lambda: M._wall_drag(page, _wall_operation(page)), 'move_wall')


def wall_escape():
    with _page() as page:
        M._track_view_work(page)
        _instrument(page)
        baseline = page.evaluate("async()=>(await import('/static/twin/scene_parity.js')).planRenderKey(window.__twin.plan)")

        def escape_drag(page, start, end):
            # Match the wall release gesture, ending at the real Escape boundary.
            for x, y in (start, end):
                assert page.evaluate('([x,y])=>document.elementFromPoint(x,y)===window.__twin.renderer3.domElement', [x, y])
            assert math.dist(start, end) >= 3
            page.mouse.move(*start)
            page.mouse.down()
            try:
                page.mouse.move(*end, steps=10)
                H.settle(page)
                assert page.evaluate('window.__twin.hasPendingPreview()'), 'Escape needs real structural preview debt'
                page.keyboard.press('Escape')
            finally:
                page.mouse.up()

        page.evaluate(START_MEASURE)
        with patch.object(M, '_mouse_release', escape_drag):
            M._wall_drag(page, _wall_operation(page))
        page.wait_for_function("""() => window.__editor.editRefreshIdle()
            && !window.__parityRefreshing && !window.__twin.yardSettling
            && !window.__twin.hasPendingPreview()""", timeout=60000)
        M._wait_settled(page)
        page.evaluate('async()=>window.__parityStop()')
        sample = page.evaluate(SAMPLE)
        assert sample['released'] is not None
        assert sample['answer_at'] is None, 'Escape must not send an edit'
        assert page.evaluate("async()=>(await import('/static/twin/scene_parity.js')).planRenderKey(window.__twin.plan)") == baseline
        result = page.evaluate('async()=>window.__twin.verifyParity()')
        assert result['ok'] is True, result
        print('LIVE_PARITY ' + json.dumps({**{k: v for k, v in sample.items() if k != 'released'},
                                          'op': 'wall_escape', 'house': HOUSE}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--house', choices=('fixture', 'demo'), default='fixture',
                        help='fixture: existing fast-live fixture; demo: invented two-building gutter house')
    HOUSE = parser.parse_args().house
    POOL = 'synth-house' if HOUSE == 'demo' else FIXTURE_BUILDING
    failures = 0
    for case in (opening, post, wall, wall_escape):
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
