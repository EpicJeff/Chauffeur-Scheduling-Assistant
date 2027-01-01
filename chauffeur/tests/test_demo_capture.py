"""Demo CLI and synthetic seed contracts; no browser, run as a plain script."""
import ast
from contextlib import nullcontext, redirect_stderr
from datetime import datetime
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools' / 'demo_capture.py'
NAMES = ['my-day', 'plan', 'wall-board', 'twin-overview', 'twin-editor', 'twin-gutters',
         'twin-awning-editor', 'twin-awning-box-editor', 'twin-posts',
         'twin-eave-streams', 'twin-lit-models', 'twin-awning-garden', 'twin-downspout-hand', 'twin-room-focus',
         'library-models', 'twin-post-card', 'board', 'board_search_only', 'board_photo_viewer',
         'board_mixed_shapes', 'board_tray_partial', 'board_tray_complete',
         'board_tray_complete_child', 'board_search_over_month', 'twin-pad-edge-focus', 'twin-sloped-pad', 'twin-grade-marks', 'twin-yard-look', 'twin-lawn-blades', 'twin-grass-distance',
         'study-unit', 'study-unit-covers', 'study-test', 'library-model-pieces', 'twin-lamp-models',
         'twin-garage-link', 'twin-flat-ceiling', 'path_widths', 'twin-porch-corners', 'twin-porch-stairs', 'twin-stairwell-ceiling', 'path_widths_overview', 'path_widths_driveway', 'path_widths_pavers']
NAMES.append('twin-grade-marks-close')


class DemoCaptureTests(unittest.TestCase):
    def test_house_watch_seed_routes_and_capture_contract(self):
        code = r'''
from tools.demo_capture import isolated_data
from tools.demo_seed import seed, seed_house_watch
with isolated_data():
    data, fake = seed()
    sample = seed_house_watch(fake)
    from services import storage
    import main
    from fastapi.testclient import TestClient
    client = TestClient(main.app)
    token = storage.create_member_token('avery', proof='password', minted_on='personal')
    headers = {'X-Member-Token': token}
    r = client.get('/api/house-watch', headers=headers)
    assert r.status_code == 200, r.text
    page = r.json()
    assert len(page['checks']) == 8
    assert {c['importance'] for c in page['checks']} == {'urgent','important','minor'}
    assert sum(c['new'] for c in page['checks']) == 1
    assert sum(c['mode']=='always' for c in page['checks']) == 1
    off = next(c for c in page['checks'] if c['mode']=='off')
    assert off['replay']['status']=='frequent' and 'often' in off['replay']['reason']
    assert any(c['source']=='hazard' and 'leak' in c['title'] for c in page['checks'])
    assert len(page['places']) == 3 and all(p['sources'][0]['proven'] for p in page['places'])
    assert {s['kind'] for p in page['places'] for s in p['sources']} == {'motion','presence'}
    assert 'camera.demo_house_porch' in fake.states
    garage = next(c for c in page['checks'] if c['id']==sample['check_id'])
    assert len(garage['last'])==4 and {'Avery','Jordan'} <= {a['answered_by'] for a in garage['last']}
    asks=client.get('/api/house-watch/asks',headers=headers).json()['asks']
    opened=[a for a in asks if a['state']=='open']
    assert len(opened)==1 and opened[0]['id']==sample['ask_id']
    assert 'Demo garage' in opened[0]['text'] and opened[0]['importance']=='urgent'
    assert [b['answer'] for b in opened[0]['buttons']]==['do','always','not_now','never']
    assert all('Demo' in c['title'] for c in page['checks'])
print('house watch routes seeded')
'''
        r = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                           text=True, capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout+r.stderr)
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        shots = ['house-learned', 'argyle-home-house-ask']
        for shot in shots:
            self.assertIn(shot, demo.OPT_IN_SHOTS)
            self.assertNotIn(shot, demo.SHOTS)
            self.assertIn(shot, demo.SURFACE_LABELS)
            self.assertIn(shot, demo.SURFACE_STATE)
            self.assertEqual(demo._still_names([shot]), [shot])
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
            panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock(),
            argyle_home_meal=demo_seed.household()['argyle_home_meal'])
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(demo, '_wait_surface'), patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), shots)
        self.assertEqual([c.args[1] for c in save.call_args_list], shots)
        desktop.locator.assert_any_call('[data-check-id="demo-watch-garage"] [data-check-toggle]')
        desktop.locator.return_value.click.assert_called()
        desktop.set_viewport_size.assert_any_call(dict(width=1600, height=900))
        self.assertEqual(desktop.context.browser.new_context.call_args.kwargs['viewport'], dict(width=390,height=844))
        # Both house surfaces must use the real asks/overview routes.
        self.assertFalse(any('house-watch' in str(c) for c in page.route.call_args_list))
        js = r'''
const assert = require('assert');
let visible = new Set();
global.window = {};
global.location = {pathname:'/work'};
global.getComputedStyle = () => ({visibility:'visible',display:'block'});
global.document = {querySelectorAll:()=>[],querySelector:s=>visible.has(s)?{
  textContent:'Every phone is out. Close the Demo garage?',getClientRects:()=>[{}]}:null};
const state = SURFACE;
assert.strictEqual(state({shot:'house-learned'}).ready,false);
visible.add('[data-check-id="demo-watch-garage"]');
assert.strictEqual(state({shot:'house-learned'}).ready,true);
assert.strictEqual(state({shot:'house-learned',final:true}).ready,false);
visible.add('[data-check-id="demo-watch-garage"] [data-check-details]');
assert.strictEqual(state({shot:'house-learned',final:true}).ready,true);
assert.strictEqual(state({shot:'argyle-home-house-ask',final:true}).ready,false);
visible.add('#pwa-home .ah-greeting-card-host .ah-house-question');
visible.add('#pwa-home .ah-greeting-card-host .ah-house-question-text');
assert.strictEqual(state({shot:'argyle-home-house-ask',final:true}).ready,true);
'''.replace('SURFACE', '('+demo.SURFACE_STATE+')')
        r = subprocess.run(['node', '-'], input=js, cwd=ROOT, text=True, capture_output=True, timeout=20)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)

    def test_bath_switch_capture_sequence(self):
        tree=ast.parse(SCRIPT.read_text(encoding='utf-8'))
        block=next(n for n in ast.walk(tree) if isinstance(n,ast.If)
            and ast.unparse(n.test)=="shot == 'twin-bath-vanities'"
            and any(isinstance(c,ast.Call) and isinstance(c.func,ast.Name) and c.func.id=='save'
                    and len(c.args)>1 and isinstance(c.args[1],ast.Constant) and c.args[1].value=='twin-bath-card'
                    for c in ast.walk(n)))
        editor=Mock();save=Mock()
        exec(compile(ast.Module(body=[block],type_ignores=[]),str(SCRIPT),'exec'),
             dict(shot='twin-bath-vanities',editor=editor,save=save,READY_TIMEOUT=123))
        self.assertEqual([c.args[1] for c in save.call_args_list],
                         ['twin-bath-card','twin-bath-card-lights','twin-bath-card-lights-each'])
        switch=editor.locator.return_value
        editor.locator.assert_called_once_with('[aria-label="Element 1 Switch"]')
        switch.scroll_into_view_if_needed.assert_called_once_with()
        switch.select_option.assert_called_once_with('each')
        for name in ('Element 1 Light 1','Element 1 Light 2'):
            self.assertIn(((name,),dict(exact=True)),editor.get_by_label.call_args_list)
        self.assertEqual(editor.get_by_label.return_value.wait_for.call_count,3)

    def test_stair_band_and_auto_demos(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_seed, demo_capture as demo
        from services.twin_stairs import fit_stair_width
        band = demo_seed.stair_band_demo_model()['buildings'][0]
        self.assertEqual(band['levels'][0]['ceiling'], 8)
        self.assertEqual(band['levels'][1]['elevation'], 10)
        auto = demo_seed.stair_auto_demo_model()['buildings'][0]
        stair = auto['stairs'][0]
        self.assertTrue(stair['width_auto'])
        self.assertAlmostEqual(stair['width'], 44 / 12 - .33, places=5)
        self.assertIsNone(fit_stair_width(auto, stair))
        self.assertEqual([w['height'] for w in auto['walls'] if w['level'] == 'L1' and w['kind'] != 'separator'], [10, 10])
        for name in ('twin-stairs-band-up', 'twin-stairs-auto'):
            self.assertIn(name, demo.WALL_FIT_SHOTS)
            self.assertIn(name, demo.OPT_IN_SHOTS)
            self.assertIn(name, demo.SURFACE_LABELS)

    def test_piece_hosts_seed_and_capture_contract(self):
        sys.path.insert(0,str(ROOT))
        from tools import demo_seed, demo_capture as demo
        from services.twin_piece_frames import piece_frame
        from services import twin_library
        model=demo_seed.piece_hosts_demo_model();b=model['buildings'][0]
        items=[i for i in b['items'] if i.get('host',{}).get('piece')]
        self.assertEqual([i['host']['piece']['kind'] for i in items],['run','porch_fireplace','porch_post'])
        self.assertEqual(items[0]['asset'],'house_tv')
        self.assertTrue(all(piece_frame(b,i['host']['piece']) for i in items))
        manifest=twin_library.manifest()
        self.assertTrue(all(i['asset'] in manifest and not i['asset'].startswith('import-') for i in items))
        for i in items:
            asset=manifest[i['asset']]
            for name in asset['files'].values():
                payload=(ROOT/'twin_library/bundled'/name).read_bytes()
                self.assertEqual(payload[:4],b'glTF')
        with tempfile.TemporaryDirectory() as data, patch('services.twin_store.DATA_DIR',data), patch.object(twin_library,'_urlopen',side_effect=AssertionError('bundled models must not fetch')):
            for asset in ('house_tv','house_sconce'):
                cached=Path(twin_library.ensure(asset))/'model.glb'
                self.assertEqual(cached.read_bytes(),(ROOT/'twin_library/bundled'/manifest[asset]['files']['model.glb']).read_bytes())
        for shot in demo.PIECE_HOST_SHOTS:
            self.assertIn(shot,demo.OPT_IN_SHOTS);self.assertIn(shot,demo.SURFACE_LABELS)
            self.assertEqual(demo._still_names([shot]),[shot])
            with patch('sys.stdout',new=io.StringIO()):
                self.assertEqual(demo.main(['--shot',shot,'--list']),0)
        with tempfile.TemporaryDirectory() as out, patch.object(demo,'_capture_staged') as worker:
            demo.capture(out,['twin-overview',*demo.PIECE_HOST_SHOTS])
            self.assertEqual([c.args[1] for c in worker.call_args_list],[['twin-overview'],['twin-piece-hosts'],['twin-piece-hosts-porch']])

    def test_piece_hosts_porch_camera_outside_and_framed(self):
        from tools import demo_seed, demo_capture as demo
        from services.twin_porch_fireplaces import porch_fireplace_frame
        from services.twin_model_hosts import world_point
        from services.twin_piece_frames import piece_frame, piece_vector, piece_bounds, piece_refs
        import math
        model=demo_seed.piece_hosts_demo_model();b=model['buildings'][0]
        porch=next(p for p in b['porches_detail'] if p['id']=='front-porch')
        room=next(r for r in b['rooms'] if r['id']==porch['id'])
        frame=porch_fireplace_frame(b,room,porch['fireplaces'][0])
        camera=demo_seed.piece_hosts_porch_camera(model)
        eye=[camera['position'][0]/.3048,-camera['position'][2]/.3048,camera['position'][1]/.3048]
        self.assertLess(eye[0],min(p[0] for p in porch['polygon']))
        self.assertGreater(sum((eye[i]-frame['face'][i])*frame['inward'][i] for i in (0,1)),0)
        target=camera['target'];forward=[target[i]-camera['position'][i] for i in range(3)]
        length=math.hypot(*forward);forward=[v/length for v in forward]
        rays=[]
        def crosses_box(a,z,lo,hi):
            first,last=0.,1.
            for i in range(3):
                delta=z[i]-a[i]
                if abs(delta)<1e-9:
                    if a[i]<lo[i] or a[i]>hi[i]:return False
                    continue
                enter,leave=sorted(((lo[i]-a[i])/delta,(hi[i]-a[i])/delta))
                first,last=max(first,enter),min(last,leave)
                if first>last:return False
            return True
        # Compare rays and authored boxes in each piece's local frame.
        yaw=dict(yaw_deg=-b.get('rotation',0))
        local_eye=piece_vector(yaw,[eye[0]-b.get('position',[0,0])[0],eye[1]-b.get('position',[0,0])[1],eye[2]-b.get('base',0)])
        pieces=[ref for ref in piece_refs(b) if ref.get('porch')==porch['id']]
        for item in b['items']:
            if item['host']['piece'].get('porch')!=porch['id']:continue
            at=world_point(b,item['host']);world=[at[0]*.3048,at[2]*.3048,-at[1]*.3048]
            normal=piece_vector(dict(yaw_deg=b.get('rotation',0)),piece_vector(piece_frame(b,item['host']['piece']),item['host']['normal']))
            world_normal=[normal[0],normal[2],-normal[1]]
            self.assertGreater(sum((camera['position'][i]-world[i])*world_normal[i] for i in range(3)),0,item['host']['piece'])
            ray=[world[i]-camera['position'][i] for i in range(3)]
            self.assertGreater(sum(a*v for a,v in zip(ray,forward))/math.hypot(*ray),math.cos(math.radians(15)))
            surface_normal=piece_vector(piece_frame(b,item['host']['piece']),item['host']['normal'])
            shade=[at[i]+surface_normal[i]*.4 for i in range(3)]
            for ref in pieces:
                f=piece_frame(b,ref);inverse=dict(yaw_deg=-f['yaw_deg'])
                a,z=[piece_vector(inverse,[p[i]-f['origin'][i] for i in range(3)]) for p in (local_eye,shade)]
                self.assertFalse(crosses_box(a,z,*piece_bounds(b,ref)),f'{item["host"]["piece"]} hidden by {ref}')
            world_shade=piece_vector(dict(yaw_deg=b.get('rotation',0)),shade)
            world_shade=[world_shade[i]+(b.get('position',[0,0])[i] if i<2 else b.get('base',0)) for i in range(3)]
            direction=[world_shade[i]-eye[i] for i in range(3)]
            rays.append([v/math.hypot(*direction) for v in direction])
        self.assertEqual(len(rays),2)
        self.assertLessEqual(sum(a*v for a,v in zip(*rays)),math.cos(math.radians(5)),'sconces must be at least 5 degrees apart')
        source=Path(demo.__file__).read_text(encoding='utf-8')
        self.assertIn('piece_hosts_porch_camera()',source)

    def test_bath_model_mirror_seed_and_shot(self):
        code = r'''
import os
from pathlib import Path
from unittest.mock import patch
from tools.demo_capture import isolated_data, OPT_IN_SHOTS, SURFACE_LABELS
from tools.demo_seed import seed_bath_model_mirror, bath_vanities_demo_model, INVENTED_TEXT
os.environ.pop('CHAUFFEUR_DATA_DIR',None)
try:
    seed_bath_model_mirror()
except RuntimeError:
    pass
else:
    raise AssertionError('seed requires isolated demo storage')
with isolated_data() as root:
    from services import twin_model_records, twin_store, twin_runs
    from services.twin_model_bridge import flatten
    twin_store.push_round(flatten(bath_vanities_demo_model()),'edit')
    asset=seed_bath_model_mirror()
    record=twin_model_records.get(asset)
    assert record['name'] in INVENTED_TEXT
    assert record['materials']['Pane']['material']=='mirror'
    assert [p['key'] for p in record['parts']]==['Pane','Frame']
    b=flatten(twin_store.current_model())['buildings'][0]
    assert all(twin_runs.run_error(b,r) is None for r in b['runs'])
    assert all(r['elements'][0]['upper']['model']==asset for r in b['runs'])
    with patch.object(twin_store,'DATA_DIR',str(Path(root).parent/'not-demo')):
        try:
            seed_bath_model_mirror()
        except RuntimeError:
            pass
        else:
            raise AssertionError('seed refuses non-demo twin store')
assert 'twin-bath-model-mirror' in OPT_IN_SHOTS
assert 'twin-bath-model-mirror' in SURFACE_LABELS
'''
        result=subprocess.run([sys.executable,'-B','-c',code],cwd=ROOT,capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_bath_scene_is_separate_and_registered(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_seed, demo_capture
        from services.twin_model_bridge import flatten
        from services import twin_runs
        model=demo_seed.bath_vanities_demo_model()
        b=flatten(model)['buildings'][0]
        self.assertEqual([r['kind'] for r in b['runs']],['bath','bath'])
        self.assertTrue(all(twin_runs.run_error(b,r) is None for r in b['runs']))
        self.assertTrue(all(not twin_runs.run_fit(b,r) for r in b['runs']))
        self.assertEqual(b['runs'][0]['elements'][0]['sinks'],2)
        self.assertEqual(b['runs'][1]['elements'][0]['variant'],'floating')
        self.assertFalse(b['rooms'][0]['flat_ceiling'])
        self.assertEqual(b['runs'][0]['materials'],b['runs'][1]['materials'])
        self.assertEqual(b['runs'][0]['materials']['doors']['color'],'#6b4a2f')
        self.assertTrue(any(o['wall']=='w0' and o['kind']=='window' for o in b['openings']))
        self.assertIn('twin-bath-vanity-lights',demo_capture.ALL_SHOTS)
        self.assertIn('twin-bath-vanity-lights',demo_capture.OPT_IN_SHOTS)
        self.assertIn('twin-bath-vanity-lights',demo_capture.SURFACE_LABELS)
        self.assertEqual(demo_capture._still_names(['twin-bath-vanity-lights']),list(demo_capture.BATH_VANITY_LIGHT_STILLS))
        self.assertIn('twin-bath-vanities',demo_capture.OPT_IN_SHOTS)
        self.assertIn('twin-bath-mirror',demo_capture.OPT_IN_SHOTS)
        self.assertIn('twin-bath-mirror',demo_capture.SURFACE_LABELS)
        self.assertEqual(demo_capture._still_names(['twin-bath-mirror']),['twin-bath-mirror'])
        self.assertIn('twin-bath-vanities',demo_capture.SURFACE_LABELS)
        self.assertEqual(demo_capture._still_names(['twin-bath-vanities']),['twin-bath-vanities','twin-bath-card','twin-bath-card-lights','twin-bath-card-lights-each'])
        for name in ('twin-bath-card','twin-bath-card-lights','twin-bath-card-lights-each'):
            self.assertIn(name,demo_capture.SURFACE_LABELS)
        lights=b['runs'][0]['elements'][0]['upper']['lights']
        self.assertEqual(lights['style'],'sconces')
        self.assertEqual(lights['ids'],[f['id'] for f in model['light_fixtures'][lights['entity']]])
        self.assertEqual(len(lights['ids']),2)
        from twin_editor_dom import PRELUDE, run_node
        code,output=run_node(PRELUDE+r'''
location.pathname='/house/editor';document.body.append(document.createElement('canvas'));
const check=eval('('+input.check+')');window.__editor={ready:true};
window.__twin={ready:true,stats:()=>({triangles:100}),plan:{buildings:[{id:'synth-house',runs:[{kind:'bath'}]}]}};
const card=document.createElement('div');card.id='piece-card';document.body.append(card);
const sw=document.createElement('select');sw.setAttribute('aria-label','Element 1 Switch');card.append(sw);
sw.value='one';assert.equal(check({shot:'twin-bath-card-lights'}).ready,true);
assert.equal(check({shot:'twin-bath-card-lights-each'}).ready,false);
sw.value='each';assert.equal(check({shot:'twin-bath-card-lights'}).ready,false);
for(const name of ['Element 1 Light 1','Element 1 Light 2']){const el=document.createElement('input');el.setAttribute('aria-label',name);card.append(el);}
assert.equal(check({shot:'twin-bath-card-lights-each'}).ready,true);
assert.equal(check({shot:'twin-bath-vanities'}).ready,true);
assert.equal(check({shot:'twin-bath-wet'}).ready,false);
window.__twin.plan.buildings[0].runs[0].elements=[{type:'tub',shower:'glass'}];assert.equal(check({shot:'twin-bath-wet'}).ready,true);
window.__twin.plan.buildings[0].runs[0].elements.push({type:'shower',variant:'walk_in'});
assert.equal(check({shot:'twin-bath-shower-semi'}).ready,false,'semi shot requires its own shower');
window.__twin.plan.buildings[0].runs[0].elements.push({type:'shower',variant:'walk_in',frame:'semi'});
assert.equal(check({shot:'twin-bath-shower-semi'}).ready,true);
window.__twin.tier='high';assert.equal(check({shot:'twin-bath-shower-semi-low'}).ready,false);
window.__twin.tier='low';assert.equal(check({shot:'twin-bath-shower-semi-low'}).ready,true);
assert.equal(check({shot:'twin-bath-tub'}).ready,false);
window.__twin.plan.buildings[0].runs.push({kind:'bath_floor',state:'settled'});
assert.equal(check({shot:'twin-bath-tub'}).ready,true);
const reflections={tier:'high',probes:[],pending:false};window.__twin.reflectionInfo=()=>reflections;
window.__demoBathProbeAfter=3;
window.__twin.bake={state:()=>({key:'fresh-bath',baking:false}),fresh:()=>['light.demo_bathroom_vanity']};
const final=shot=>check({shot,final:true}).ready;
for(const shot of ['twin-bath-mirror','twin-bath-vanities','twin-bath-wet','twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub']){
 reflections.probes=[];
 assert.equal(final(shot),false,'wait for the queued room capture');
 reflections.probes=[{id:'mirror:synth-house:rm1',fresh:true,captures:3}];assert.equal(final(shot),false,'pre-bake cube cannot pass');
 reflections.probes[0].captures=4;reflections.probes[0].fresh=false;assert.equal(final(shot),false);
 reflections.probes[0].fresh=true;assert.equal(final(shot),true);
 reflections.pending=true;assert.equal(final(shot),false,'wait for shader warm-up too');reflections.pending=false;
 window.__twin.bake.fresh=()=>[];assert.equal(final(shot),false,'unbaked room cannot pass');
 window.__twin.bake.fresh=()=>['light.demo_bathroom_vanity'];
 window.__twin.bake.state=()=>({key:'fresh-bath',baking:true});assert.equal(final(shot),false);
 window.__twin.bake.state=()=>({key:'fresh-bath',baking:false});
}
for(const state of ['ghost','proposal']){window.__twin.plan.buildings[0].runs[0].state=state;assert.equal(check({shot:'twin-bath-vanities'}).ready,false);}
window.__twin.plan.buildings[0].runs=[];assert.equal(check({shot:'twin-bath-vanities'}).ready,false);
''',dict(root=ROOT.as_posix(),check=demo_capture.SURFACE_STATE))
        self.assertEqual(code,0,output)

    def test_vanity_lights_viewer_capture_and_three_stills(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_capture as demo, demo_seed
        shot='twin-bath-vanity-lights'
        names=tuple(shot+suffix for suffix in ('','-close','-room','-bar','-bar-close','-pendants','-pendants-close'))
        self.assertEqual(demo.BATH_VANITY_LIGHT_STILLS,names)
        self.assertEqual(demo._still_names([shot]),list(names))
        self.assertIn(shot,demo.ALL_SHOTS)
        self.assertIn(shot,demo.OPT_IN_SHOTS)
        self.assertNotIn(shot,demo.SHOTS)
        self.assertTrue(all(n in demo.SURFACE_LABELS for n in names))
        model=demo_seed.bath_vanities_demo_model()
        self.assertEqual(list(demo.BATH_VANITY_LIGHT_IDS),model['buildings'][0]['runs'][0]['elements'][0]['upper']['lights']['ids'])
        with tempfile.TemporaryDirectory() as stage_dir,tempfile.TemporaryDirectory() as out_dir:
            stage,out=Path(stage_dir),Path(out_dir)
            for name in names:(stage/(name+'.png')).write_bytes(name.encode())
            demo._publish_stills(stage,out,[shot])
            self.assertEqual(sorted(p.stem for p in out.iterdir()),sorted(names))
            demo._clear_shots(out,[shot])
            self.assertEqual(list(out.iterdir()),[])
        with tempfile.TemporaryDirectory() as out,patch.object(demo,'_capture_staged') as worker:
            demo.capture(out,['twin-overview',shot])
            self.assertEqual([c.args[1] for c in worker.call_args_list],[['twin-overview'],[shot]])
        tree=ast.parse(SCRIPT.read_text(encoding='utf-8'))
        editor_shots=next(n for n in ast.walk(tree) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='editor_shots' for t in n.targets))
        scope=dict(shots=[shot])
        exec(compile(ast.Module(body=[editor_shots],type_ignores=[]),'<editor-shots>','exec'),scope)
        self.assertEqual(scope['editor_shots'],[])
        dispatch=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and ast.unparse(n.test)==repr(shot)+' in shots')
        capture=Mock();desktop=Mock();setup=Mock();goto=Mock();save=Mock()
        exec(compile(ast.Module(body=[dispatch],type_ignores=[]),'<vanity-dispatch>','exec'),
             dict(shots=[shot],desktop=desktop,setup_page=setup,goto_surface=goto,save=save,_capture_bath_vanity_lights=capture))
        capture.assert_called_once_with(desktop.context.browser,setup,goto,save)
        browser=Mock();editor=Mock();viewer=Mock()
        editor.evaluate.return_value={}
        viewer.evaluate.return_value=None
        browser.new_context.side_effect=[nullcontext(Mock(new_page=Mock(return_value=editor))),nullcontext(Mock(new_page=Mock(return_value=viewer)))]
        demo._capture_bath_lamp_style(browser,setup,goto,save,'sconces',names[:3])
        self.assertEqual(goto.call_args_list[-2].args,(editor,'twin-bath-mirror','house/editor?tier=high&test=1'))
        self.assertEqual(goto.call_args.args,(viewer,shot,'house/twin?tier=high&test=1&panel=true&kiosk=true'))
        self.assertEqual(setup.call_args.args,(viewer,'family'))
        editor.get_by_role.assert_called_once_with('button',name='Bake lighting',exact=True)
        self.assertEqual([c.args for c in save.call_args_list],[(viewer,n,True) for n in names[:3]])
        poses=[c.args[1] for c in viewer.evaluate.call_args_list if len(c.args)==2]
        self.assertEqual(poses[0]['pose'],dict(position=[0.305,1.524,-0.844],target=[1.524,1.402,-2.957]))
        self.assertLess(abs(poses[1]['pose']['position'][2]-poses[1]['pose']['target'][2]),abs(poses[0]['pose']['position'][2]-poses[0]['pose']['target'][2]))
        self.assertEqual(poses[-1],dict(pose=demo.BATH_VANITY_LIGHT_ROOM_CAMERA))
        self.assertEqual(poses[-1]['pose']['position'][1],5*.3048)
        self.assertEqual(viewer.wait_for_function.call_count,6)
        from twin_editor_dom import PRELUDE,run_node
        code,output=run_node(PRELUDE+r'''
location.pathname='/house/twin';document.body.append(document.createElement('canvas'));
const check=eval('('+input.check+')'),pose=eval('('+input.pose+')'),probe=eval('('+input.probe+')'),wait=eval('('+input.wait+')');
const {resolveEmitters}=await import(file('static/twin/live/emitters.js'));
const emitters=resolveEmitters({light_fixtures:input.fixtures},{'light.demo_bathroom_vanity':{state:'on',attributes:{brightness:255}}});
let lights=emitters.map(e=>({fixture_id:e.fixture_id,intensity:e.brightness,baked:true}));
assert.equal(lights.length,2);assert.ok(lights.every(l=>input.ids.some(id=>l.fixture_id.startsWith(id+'#'))),'bundled model lamps have anchor suffixes');
let captures=3,fresh=true,pending=false,baking=false,baked=true,refreshes=0,renders=0;
const moves=[],views=[],cameras=[];
const v=window.__twin={ready:true,tier:'high',stats:()=>({triangles:100}),state:{time:'now'},controls:{},
 plan:{buildings:[{id:'synth-house',runs:[{kind:'bath'}]}]},
 levels:{go:(...args)=>moves.push(args)},setView:id=>views.push(id),
 setTime:t=>v.state.time=t,setNightBrightness:(n,opts)=>{assert.equal(n,0);assert.equal(opts.persist,false);},
 setCameraState:p=>cameras.push(p),render:()=>renders++,live:{refresh:async force=>{assert.ok(force);refreshes++;},lights:()=>lights},
 bake:{state:()=>({key:'bath-key',baking}),fresh:()=>baked?['light.demo_bathroom_vanity']:[]},
 reflectionInfo:()=>({pending,probes:[{id:'mirror:synth-house:rm1',fresh,captures}]}),
 reflectionsChanged:reason=>assert.equal(reason,'bake')};
for(const shot of input.names){
 location.pathname='/house/editor';assert.equal(check({shot}).ready,false,'editor cannot capture this shot');
 location.pathname='/house/twin';assert.ok(check({shot}).ready);
}
for(const [i,spec] of input.poses.entries()){
 await pose(spec);assert.deepEqual(cameras[i],spec.pose);
 probe();assert.equal(window.__demoBathProbeAfter,captures);
 assert.ok(wait(input.ids),'both seeded sconces are lit and baked');
 const final=()=>check({shot:input.names[i],final:true}).ready;
 assert.equal(final(),false,'pre-refresh mirror cannot pass');captures++;assert.ok(final());
 for(const field of ['intensity','baked','fixture_id']){
  const saved=lights[1][field];lights[1][field]=field==='fixture_id'?'other':0;
  assert.equal(wait(input.ids),false,'each seeded lamp must be lit and baked');assert.equal(final(),false);lights[1][field]=saved;
 }
 fresh=false;assert.equal(final(),false);fresh=true;
 pending=true;assert.equal(final(),false);pending=false;
 baking=true;assert.equal(wait(input.ids),false);assert.equal(final(),false);baking=false;
 baked=false;assert.equal(wait(input.ids),false);assert.equal(final(),false);baked=true;
 v.state.time='day';assert.equal(final(),false);v.state.time='night';
 v.tier='low';assert.equal(final(),false);v.tier='high';
}
const allLights=lights;lights=lights.slice(0,1);
assert.ok(check({shot:'twin-bath-vanity-lights-bar',final:true}).ready,'bar needs only its one fixture');
assert.equal(check({shot:'twin-bath-vanity-lights-pendants',final:true}).ready,false,'pendants still need both sinks');lights=allLights;
assert.equal(refreshes,3);assert.equal(renders,6);
assert.deepEqual(moves,Array(3).fill([{building:'synth-house',floor:'L1'},{immediate:true}]));
assert.deepEqual(views,[]);assert.equal(v.controls.minDistance,.2);assert.equal(v.controls.maxPolarAngle,Math.PI);
''',dict(root=ROOT.as_posix(),check=demo.SURFACE_STATE,names=names,ids=demo.BATH_VANITY_LIGHT_IDS,
          fixtures=model['light_fixtures'],poses=poses,pose=viewer.evaluate.call_args_list[0].args[0],probe=viewer.evaluate.call_args_list[1].args[0],
          wait=viewer.wait_for_function.call_args_list[0].args[0]))
        self.assertEqual(code,0,output)

    def test_vanity_styles_seed_rebake_and_capture_each_style(self):
        from tools import demo_capture as demo, demo_seed
        browser,setup,goto,save=Mock(),Mock(),Mock(),Mock()
        with patch.object(demo_seed,'seed_bath_vanities') as seed,patch.object(demo,'_capture_bath_lamp_style') as capture:
            demo._capture_bath_vanity_lights(browser,setup,goto,save)
            self.assertEqual([c.kwargs for c in seed.call_args_list],[dict(lights_style=s,publish=True) for s in ('sconces','bar','pendants')])
            self.assertEqual([c.args[4] for c in capture.call_args_list],['sconces','bar','pendants'])
            self.assertEqual(tuple(n for c in capture.call_args_list for n in c.args[5]),demo.BATH_VANITY_LIGHT_STILLS)
        from services.twin_bath_lights import mirror_fixtures
        for style in ('sconces','bar','pendants'):
            model=demo_seed.bath_vanities_demo_model(lights_style=style);b=model['buildings'][0];r=b['runs'][0]
            lights=r['elements'][0]['upper']['lights'];fixtures=model['light_fixtures'][lights['entity']]
            self.assertEqual(r['elements'][0]['sinks'],2)
            self.assertEqual(fixtures,[{**f,'id':fid} for f,fid in zip(mirror_fixtures(model,b,r,0),lights['ids'])])
            self.assertEqual(len(fixtures),1 if style=='bar' else 2)

    def test_vanity_lights_bake_failure_does_not_open_viewer(self):
        sys.path.insert(0,str(ROOT))
        from tools import demo_capture as demo
        for index in (0,1):
            for field in ('blocked','error'):
                with self.subTest(wait=index,field=field):
                    browser=Mock();editor=Mock();save=Mock()
                    browser.new_context.return_value=nullcontext(Mock(new_page=Mock(return_value=editor)))
                    editor.evaluate.side_effect=[{}, {field:'bath bake refused'}] if index else [{field:'bath bake refused'}]
                    with self.assertRaisesRegex(RuntimeError,f'twin-bath-vanity-lights: bake {field}: bath bake refused'):
                        demo._capture_bath_lamp_style(browser,Mock(),Mock(),save,'sconces',demo.BATH_VANITY_LIGHT_STILLS[:3])
                    self.assertEqual(editor.wait_for_function.call_count,index+1)
                    browser.new_context.assert_called_once()
                    save.assert_not_called()

    def test_bath_wet_scene_and_shot(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_seed,demo_capture
        from services.twin_model_bridge import flatten
        from services import twin_runs
        b=flatten(demo_seed.bath_vanities_demo_model(wet=True))['buildings'][0]
        wet=b['runs'][2:4]
        self.assertEqual([[e['type'] for e in r['elements']] for r in wet],[['toilet','tub'],['shower','toilet']])
        self.assertEqual(wet[0]['elements'][1]['shower'],'glass')
        self.assertEqual(wet[1]['elements'][0]['variant'],'walk_in')
        for r in b['runs']:
            self.assertIsNone(twin_runs.run_error(b,r))
            self.assertFalse([i for i in twin_runs.run_fit(b,r) if i['kind']!='clearance'])
        self.assertEqual(b['runs'][-1]['kind'],'bath_floor')
        self.assertEqual(b['runs'][-1]['elements'][0]['variant'],'slipper')
        self.assertIn('rm1',[r['id'] for r in b['rooms']])
        self.assertIn('twin-bath-wet',demo_capture.OPT_IN_SHOTS)
        self.assertIn('twin-bath-wet',demo_capture.SURFACE_LABELS)
        self.assertEqual(demo_capture._still_names(['twin-bath-wet']),['twin-bath-wet'])
        self.assertIn('twin-bath-shower',demo_capture.OPT_IN_SHOTS)
        self.assertIn('twin-bath-shower',demo_capture.SURFACE_LABELS)
        self.assertEqual(demo_capture._still_names(['twin-bath-shower']),['twin-bath-shower','twin-bath-shower-low'])
        self.assertIn('twin-bath-tub',demo_capture.OPT_IN_SHOTS)
        self.assertIn('twin-bath-tub',demo_capture.SURFACE_LABELS)

    def test_shower_4a_demo_fields_and_mosaic(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_seed,demo_capture
        from services.twin_model_bridge import flatten
        b=flatten(demo_seed.bath_vanities_demo_model(wet=True,shower_options=True))['buildings'][0]
        shower=next(e for e in b['runs'][3]['elements'] if e.get('frame')=='framed')
        self.assertEqual({k:shower[k] for k in ('frame','tile_top','front')},dict(frame='framed',tile_top='glass',front='door'))
        self.assertEqual(shower['trim'],'metal')
        self.assertEqual(shower['bench'],dict(wall='back'))
        self.assertEqual(shower['fixtures'],[dict(kind='rain',wall='ceiling'),dict(kind='handheld',wall='left',at_in=24),dict(kind='head',wall='back',at_in=58)])
        self.assertEqual((shower['width_in'],shower['depth_in']),(72,42))
        second=b['runs'][3]['elements'][0]
        self.assertEqual((second['type'],second['frame'],second['trim']),('shower','semi','metal'))
        from services.twin_runs import run_frame
        frame=run_frame(b,b['runs'][3])
        self.assertEqual(frame['elements'][0]['hi_ft'],frame['line']['end'],'semi shower tile ends on the corner wall with its opening beside it')
        self.assertIn('metal tile edges',demo_capture.SURFACE_LABELS['twin-bath-shower'])
        self.assertIn('pan',b['runs'][3]['materials'])
        self.assertEqual(b['runs'][4]['elements'][0]['filler'],'back')
        from services.twin_runs import run_fit
        self.assertFalse([i for r in b['runs'][3:] for i in run_fit(b,r)])
        self.assertEqual(demo_capture._still_names(['twin-bath-tub']),['twin-bath-tub','twin-bath-tub-low'])
        for name in ('twin-bath-shower-low','twin-bath-tub-low'):self.assertIn(name,demo_capture.SURFACE_LABELS)
        colors={demo_seed._hex_mosaic(x,y) for x in range(64) for y in range(64)}
        self.assertGreater(len(colors),3)
        for x in range(256):self.assertEqual(demo_seed._hex_mosaic(x,0),demo_seed._hex_mosaic(x,256))

    def test_bath_seed_is_wet_only_for_opt_in_shots(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_seed
        from services import twin_store
        from services.twin_model_bridge import flatten
        tree=ast.parse(SCRIPT.read_text(encoding='utf-8'))
        seed=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and any(
            isinstance(c,ast.Call) and isinstance(c.func,ast.Name) and c.func.id=='seed_bath_vanities' for c in ast.walk(n))
            and isinstance(n.test,ast.Call) and ast.unparse(n.test).startswith('any((name in shots'))
        for shots,wet in [(['twin-bath-vanities'],False),(['twin-bath-mirror'],False),
                          (['twin-bath-wet'],True),(['twin-bath-shower'],True),(['twin-bath-shower-semi'],True),(['twin-bath-tub'],True),
                          (['twin-bath-mirror','twin-bath-wet'],True),(['twin-bath-vanity-lights'],False)]:
            with patch.object(demo_seed,'seed_bath_vanities') as call:
                exec(compile(ast.Module(body=[seed],type_ignores=[]),'<bath-seed>','exec'),dict(shots=shots,fake=None))
                # Only the viewer-page vanity lights shot needs the bathroom published.
                call.assert_called_once_with(None,wet=wet,publish=shots==['twin-bath-vanity-lights'])
        for publish in (False,True):
            with patch.object(demo_seed,'_require_demo_storage'),patch.object(twin_store,'update_model') as update,patch.object(twin_store,'publish') as published:
                demo_seed.seed_bath_vanities(publish=publish)
                if publish: published.assert_called_once_with(update.return_value)
                else: published.assert_not_called()
        for kwargs,wet in [({},False),({'wet':False},False),({'wet':True},True)]:
            with patch.object(demo_seed,'_require_demo_storage'),patch.object(twin_store,'update_model') as update:
                demo_seed.seed_bath_vanities(**kwargs)
                b=flatten(update.call_args.args[0](None))['buildings'][0]
                self.assertEqual(len(b['runs']),5 if wet else 2)
                self.assertEqual(len(b['rooms']),2 if wet else 1)
                if not wet:
                    self.assertEqual(b['levels'][0]['outline'],[[0,0],[12,0],[12,10],[0,10]])
                else:
                    self.assertTrue(any(e.get('frame')=='semi' and e.get('trim')=='metal' for r in b['runs'] for e in r['elements']))

    def test_bath_shower_pose_frames_second_room(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_capture as demo
        tree=ast.parse(SCRIPT.read_text(encoding='utf-8'))
        from twin_editor_dom import PRELUDE,run_node
        for shot in ('twin-bath-shower','twin-bath-tub'):
            pose=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and ast.unparse(n.test)==f"shot == '{shot}'")
            editor=Mock();exec(compile(ast.Module(body=pose.body,type_ignores=[]),'<bath-pose>','exec'),dict(editor=editor))
            code,output=run_node(PRELUDE+r'''
let pose;window.__twin={setView:id=>assert.equal(id,'synth-house:L1'),setCameraState:p=>pose=p,render(){}};
eval('('+input.pose+')')();
assert.ok(pose.position[0] > 14*.3048 && pose.position[0] < 24*.3048);
assert.ok(pose.target[0] > 14*.3048 && pose.target[0] < 24*.3048);
assert.ok(pose.position[1] > 1.5 && pose.position[1] < 1.9);
if(input.shot==='twin-bath-shower'){
 assert.deepEqual(pose,{position:[5.2,1.85,-.4],target:[6.55,1.3,-2.85]},'framed shower pose looks through the door at the bench');
 const T=await import(file('static/vendor/three-r187/three.module.js'));
 const camera=new T.PerspectiveCamera(38,1600/900,.1,1000);camera.position.set(...pose.position);camera.lookAt(...pose.target);camera.updateMatrixWorld(true);
 // Bench centre and the back-wall head (72x42 framed shower, x 17.75-23.75 ft, back at y 9.75 ft) are in frame.
 for(const point of [[20.75*.3048,18/12*.3048,-9.2*.3048],[(17.75+58/12)*.3048,80/12*.3048,-9.7*.3048]]){
  const p=new T.Vector3(...point).project(camera);assert.ok(Math.abs(p.x)<.95&&Math.abs(p.y)<.95&&p.z<1,'bench and head stay in frame');
 }
}
''',dict(root=ROOT.as_posix(),shot=shot,pose=editor.evaluate.call_args.args[0]))
            self.assertEqual(code,0,output)

    def test_bath_semi_shot_registration_and_unoccluded_pose(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from twin_editor_dom import PRELUDE,run_node
        shot='twin-bath-shower-semi'
        self.assertIn(shot,demo.OPT_IN_SHOTS)
        self.assertEqual(demo._still_names([shot]),[shot,shot+'-low'])
        for name in (shot,shot+'-low'):self.assertIn(name,demo.SURFACE_LABELS)
        tree=ast.parse(SCRIPT.read_text(encoding='utf-8'))
        pose=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and ast.unparse(n.test)==f"shot == '{shot}'")
        editor=Mock();exec(compile(ast.Module(body=pose.body,type_ignores=[]),'<semi-pose>','exec'),dict(editor=editor))
        code,output=run_node(PRELUDE+r'''
const T=await import(file('static/vendor/three-r187/three.module.js'));
const {runFrame,islandFrame,kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
const {buildBathParts}=await import(file('static/twin/bath_parts.js'));
let pose;window.__twin={setView:id=>assert.equal(id,'synth-house:L1'),setCameraState:p=>pose=p,render(){}};
eval('('+input.pose+')')();
// The editor's 3D view in the 1600 x 900 still is about 1236 x 740.
const VW=1236,VH=740,camera=new T.PerspectiveCamera(38,VW/VH,.1,1000);camera.position.set(...pose.position);camera.lookAt(...pose.target);camera.updateMatrixWorld(true);
const b=input.plan.buildings[0],r=b.runs.find(r=>r.elements.some(e=>e.frame==='semi')),f=runFrame(b,r),p=kitchenRun(r);
const world=(f,x,y,z)=>new T.Vector3((f.face[0]+(x-f.start_ft)*f.along[0]+z*f.inward[0])*.3048,(f.floor+y)*.3048,-(f.face[1]+(x-f.start_ft)*f.along[1]+z*f.inward[1])*.3048);
const bounds=(f,s,e)=>new T.Box3().setFromPoints([s.lo_ft,s.hi_ft].flatMap(x=>[0,9].flatMap(y=>[0,(e.depth_in??(e.type==='shower'?36:30))/12].map(z=>world(f,x,y,z)))));
assert.ok(pose.position[0]>14.25*.3048&&pose.position[0]<23.75*.3048);
assert.ok(pose.position[2]<-.25*.3048&&pose.position[2]>-9.75*.3048,'camera inside room walls');
const eye=[camera.position.x/.3048,-camera.position.z/.3048];
for(const wall of b.walls){
 const a=new T.Vector2(...wall.from),end=new T.Vector2(...wall.to),delta=end.clone().sub(a),point=new T.Vector2(...eye);
 const nearest=a.clone().addScaledVector(delta,Math.max(0,Math.min(1,point.clone().sub(a).dot(delta)/delta.lengthSq())));
 assert.ok(point.distanceTo(nearest)>wall.thickness/2,'camera outside every wall box');
}
for(const run of b.runs){
 const rf=runFrame(b,run);
 if(rf?.elements){for(const s of rf.elements)assert.ok(!bounds(rf,s,kitchenRun(run).elements[s.index]).containsPoint(camera.position),'camera outside every wall-run element');}
 else{
  const floor=islandFrame(b,run);if(!floor)continue;
  const dx=eye[0]-floor.centre[0],dz=eye[1]-floor.centre[1],local=[dx*floor.along[0]+dz*floor.along[1]+(floor.counter.lo[0]+floor.counter.hi[0])/2,dx*floor.inward[0]+dz*floor.inward[1]+(floor.counter.lo[1]+floor.counter.hi[1])/2];
  assert.ok(local.some((v,k)=>v<floor.counter.lo[k]||v>floor.counter.hi[k]),'camera outside floor-run box, including filler');
 }
}
const semi=f.elements.find(s=>r.elements[s.index].frame==='semi'),framed=f.elements.find(s=>r.elements[s.index].frame==='framed'),obstacle=bounds(f,framed,r.elements[framed.index]);
const depth=p.elements[semi.index].depth_in/12,top=76.5/12;
const opening=[semi.lo_ft,semi.hi_ft].flatMap(x=>[.5/12,top].map(y=>world(f,x,y,depth)));
assert.ok(['x','y','z'].some(axis=>[camera.position,...opening].every(v=>v[axis]<=obstacle.min[axis]+1e-6)||[camera.position,...opening].every(v=>v[axis]>=obstacle.max[axis]-1e-6)),
 'a separating plane keeps the entire opening viewing pyramid outside the framed box');
// Clip a feature's centreline against all six homogeneous frustum planes.
// Partial channels/header are permitted; the trim must show the full 3–5.1 ft section.
// The bottom channel along the side glass may fall below the frame.
const clip=(a,b)=>{
 const matrix=new T.Matrix4().multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse);
 const ca=new T.Vector4(a.x,a.y,a.z,1).applyMatrix4(matrix),cb=new T.Vector4(b.x,b.y,b.z,1).applyMatrix4(matrix);
 let lo=0,hi=1;
 for(const axis of ['x','y','z'])for(const sign of [-1,1]){
  const fa=ca.w+sign*ca[axis],fb=cb.w+sign*cb[axis];
  if(fa<0&&fb<0)return null;
  if(fa<0)lo=Math.max(lo,fa/(fa-fb));
  if(fb<0)hi=Math.min(hi,fa/(fa-fb));
 }
 return lo<=hi?[a.clone().lerp(b,lo),a.clone().lerp(b,hi)]:null;
};
// Sample the entire front opening, rather than just its centre ray.
for(let ix=0;ix<=8;ix++)for(let iy=0;iy<=8;iy++){
 const point=world(f,semi.lo_ft+(semi.hi_ft-semi.lo_ft)*ix/8,.5/12+(top-.5/12)*iy/8,depth);
 const delta=point.clone().sub(camera.position),hit=new T.Ray(camera.position,delta.clone().normalize()).intersectBox(obstacle,new T.Vector3());
 assert.ok(!hit||hit.distanceTo(camera.position)>=delta.length()-1e-6,'framed shower cannot obscure semi opening');
}
for(const high of [true,false]){
 const boxes=[];buildBathParts({THREE:T,box:(...b)=>boxes.push(b),route:g=>g.dispose(),front(){},doors(){},fitted(){},cutCounter:()=>[],faucet(){}},{p:{...p,elements:[p.elements[semi.index]]},f:{...f,elements:[{...semi,index:0}]},high,wetTop:108,counts:{counters:0}});
 const metal=boxes.filter(b=>b[0]==='frame'),features={
  header:metal.filter(b=>b[4]>top-.01&&b[4]<=top+1e-6&&b[3]>top-1.1/12),
  wall:metal.filter(b=>b[4]-b[3]>5&&b[6]<1/12),
  bottom:metal.filter(b=>b[3]<1/12&&b[4]<2/12&&Math.max(b[2]-b[1],b[6]-b[5])>.5/12),
  trim:metal.filter(b=>b[4]-b[3]>5&&b[5]>=depth-1e-6)
 };
 const projected=[];
 for(const [name,parts] of Object.entries(features)){
  assert.ok(parts.length,name+' exists');
  const visible=[];
  for(const part of parts){
   const center=[(part[1]+part[2])/2,(part[3]+part[4])/2,(part[5]+part[6])/2];
   const axis=name==='trim'?1:[0,1,2].sort((a,b)=>(part[2*b+2]-part[2*b+1])-(part[2*a+2]-part[2*a+1]))[0];
   const a=[...center],b=[...center];a[axis]=name==='trim'?3:part[2*axis+1];b[axis]=name==='trim'?5.1:part[2*axis+2];
   const start=world(f,...a),end=world(f,...b),section=clip(start,end);
   if(!section)continue;
   if(name==='trim'){assert.ok(section[0].distanceTo(start)<1e-6&&section[1].distanceTo(end)<1e-6,'full 2.1 ft metal edge section from 3 to 5.1 ft inside frame');for(const v of section)assert.ok(Math.abs(v.clone().project(camera).x)<.9,'trim centreline inside the frame with a margin');}
   const [s0,s1]=section.map(v=>v.clone().project(camera));
   if(Math.hypot((s1.x-s0.x)*VW/2,(s1.y-s0.y)*VH/2)>=20)visible.push(...section);
  }
  if(name==='bottom')continue;
  assert.ok(visible.length,name+' has a visible section of at least 20 px');
  projected.push(...visible.map(p=>p.project(camera)));
 }
 const fraction=(Math.max(...projected.map(v=>v.x))-Math.min(...projected.map(v=>v.x)))/2;
 assert.ok(fraction>=.35,'semi shower features fill at least 35% width');console.log('SEMI_POSE_WIDTH '+high+' '+fraction);
}
''',dict(root=ROOT.as_posix(),pose=editor.evaluate.call_args.args[0],plan=flatten(demo_seed.bath_vanities_demo_model(wet=True,shower_options=True))))
        self.assertEqual(code,0,output)

    def test_bath_bake_reports_blocked_failed_and_strip_timeout(self):
        sys.path.insert(0,str(ROOT))
        from tools import demo_capture as demo
        from playwright.sync_api import TimeoutError as BrowserTimeout
        tree=ast.parse(SCRIPT.read_text(encoding='utf-8'))
        bake=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and ast.unparse(n.test).startswith('any((name in editor_shots') and 'twin-bath-mirror' in ast.unparse(n.test))
        code=compile(ast.Module(body=[bake],type_ignores=[]),'<bath-bake>','exec')
        for index in (0,1):
            for field,reason,label in [('blocked','Baking needs High or Max quality','blocked'),('error','atlas failed','error')]:
                with self.subTest(wait=index,field=field):
                    editor=Mock()
                    editor.evaluate.side_effect=[{}, {field:reason}] if index else [{field:reason}]
                    scope=dict(editor=editor,editor_shots=['twin-bath-mirror'],first_editor_shot='twin-bath-mirror',
                               _shot_stage=demo._shot_stage,BAKE_TIMEOUT=demo.BAKE_TIMEOUT,READY_TIMEOUT=demo.READY_TIMEOUT,TWIN_READY_TIMEOUT=demo.TWIN_READY_TIMEOUT)
                    with self.assertRaisesRegex(RuntimeError,f'twin-bath-mirror: bake {label}: {reason}'):
                        exec(code,scope)
                    self.assertEqual(editor.wait_for_function.call_count,index+1)
                    self.assertEqual(editor.get_by_role.call_count,index)
                    from twin_editor_dom import PRELUDE,run_node
                    status={field:reason}
                    js,output=run_node(PRELUDE+r'''
window.__twin={bake:{state:()=>input.status,fresh:()=>[]}};
const wait=eval('('+input.wait+')');assert.ok(wait(),'terminal bake state ends the wait immediately');
for(const status of [{blocked:'Checking baked lighting...',checking:true},{checking:true}]){
 window.__twin.bake.state=()=>status;
 assert.ok(!wait(),'startup checks must not end the wait');
}
window.__twin.bake.state=()=>({blocked:'Only a parent can bake lighting',checking:false});
assert.ok(wait(),'settled blocked state ends the wait');
''',dict(root=ROOT.as_posix(),status=status,wait=editor.wait_for_function.call_args.args[0]))
                    self.assertEqual(js,0,output)
        editor=Mock();editor.wait_for_function.side_effect=BrowserTimeout('strip timeout')
        scope.update(editor=editor)
        with self.assertRaisesRegex(RuntimeError,r'twin-bath-mirror: bathroom lighting strip never became ready \(25000 ms\)'):
            exec(code,scope)

    def test_bath_shots_bake_once_and_use_west_mirror_pose(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_capture as demo
        tree=ast.parse(SCRIPT.read_text(encoding='utf-8'))
        bake=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and ast.unparse(n.test).startswith('any((name in editor_shots') and 'twin-bath-mirror' in ast.unparse(n.test))
        refresh=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and ast.unparse(n.test).startswith('shot in (') and 'twin-bath-mirror' in ast.unparse(n.test) and 'twin-bath-vanities' in ast.unparse(n.test))
        editor=Mock()
        editor.evaluate.return_value={}
        scope=dict(editor=editor,editor_shots=['twin-bath-mirror','twin-bath-vanities'],first_editor_shot='twin-bath-mirror',shot='twin-bath-mirror',
                   _shot_stage=lambda *a,**k:nullcontext(),BAKE_TIMEOUT=demo.BAKE_TIMEOUT,READY_TIMEOUT=demo.READY_TIMEOUT,TWIN_READY_TIMEOUT=demo.TWIN_READY_TIMEOUT,SURFACE_STATE=demo.SURFACE_STATE)
        for node in (bake,refresh):exec(compile(ast.Module(body=[node],type_ignores=[]),'<bath-capture>','exec'),scope)
        editor.get_by_role.assert_called_once_with('button',name='Bake lighting',exact=True)
        editor.get_by_role.return_value.click.assert_called_once()
        self.assertEqual(editor.wait_for_function.call_count,3)
        self.assertEqual(editor.wait_for_function.call_args.kwargs['timeout'],demo.BAKE_TIMEOUT)
        self.assertIn("v.reflectionsChanged('bake')",editor.evaluate.call_args.args[0])
        pose=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and ast.unparse(n.test).startswith('shot in (') and 'twin-bath-mirror' in ast.unparse(n.test) and 'twin-bath-vanities' not in ast.unparse(n.test))
        editor.reset_mock();exec(compile(ast.Module(body=pose.body,type_ignores=[]),'<bath-pose>','exec'),scope)
        from twin_editor_dom import PRELUDE,run_node
        code,output=run_node(PRELUDE+r'''
let pose;window.__twin={setView:id=>assert.equal(id,'synth-house:L1'),setCameraState:p=>pose=p,render(){}};
eval('('+input.pose+')')();assert.deepEqual(pose,{position:[0.305,1.524,-0.844],target:[1.524,1.402,-2.957]});
''',dict(root=ROOT.as_posix(),pose=editor.evaluate.call_args.args[0]))
        self.assertEqual(code,0,output)

    def test_task34_stacked_tall_scene_and_shot(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from services import twin_runs
        b=flatten(demo_seed.kitchen_stacked_tall_demo_model())['buildings'][0]
        r=b['runs'][0]
        self.assertEqual(twin_runs.run_fit(b,r),[])
        self.assertEqual([e['type'] for e in r['elements'] if e.get('upper',{}).get('type')=='stacked'],['base','oven_tower','pantry','wine_column','base','fridge','base'])
        self.assertEqual(r['elements'][0]['upper']['glass'],'top')
        self.assertEqual(r['elements'][2]['upper']['glass'],'both')
        self.assertEqual(r['elements'][6]['upper']['glass'],'lower')
        self.assertIn('twin-kitchen-stacked-tall',demo.OPT_IN_SHOTS)
        self.assertIn('twin-kitchen-stacked-tall',demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['twin-kitchen-stacked-tall']),['twin-kitchen-stacked-tall'])

    def test_task33_panels_scene_and_shot(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from services import twin_runs
        b=flatten(demo_seed.kitchen_panels_demo_model())['buildings'][0]
        r=b['runs'][0]
        self.assertEqual(twin_runs.run_fit(b,r),[])
        self.assertEqual(r['elements'][1]['panels'],'right')
        self.assertEqual(r['elements'][6]['panels'],'left')
        self.assertIn('twin-kitchen-panels',demo.OPT_IN_SHOTS)
        self.assertIn('twin-kitchen-panels',demo.SURFACE_LABELS)

    def test_task25_appliances_scene_and_shot(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from services import twin_runs
        b=flatten(demo_seed.kitchen_appliances_demo_model())['buildings'][0]
        r=b['runs'][0]
        self.assertEqual(twin_runs.run_fit(b,r),[])
        self.assertEqual([e['type'] for e in r['elements']],['sink','beverage_fridge','filler','rangetop','filler','appliance_bay','wine_column','fridge'])
        self.assertEqual([e.get('forward_in',0) for e in r['elements']],[0,0,2,2,2,0,0,0])
        self.assertIn('twin-kitchen-appliances',demo.OPT_IN_SHOTS)
        self.assertIn('twin-kitchen-appliances',demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['twin-kitchen-appliances']),['twin-kitchen-appliances'])

    def test_kitchen_fixture_scene_and_named_shots(self):
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from services import twin_runs
        b=flatten(demo_seed.kitchen_fixtures_demo_model())['buildings'][0]
        self.assertTrue(any(e.get('style')=='apron' for r in b['runs'] for e in r['elements']))
        self.assertTrue(any(e.get('upper',{}).get('type')=='microwave' for r in b['runs'] for e in r['elements']))
        for r in b['runs']: self.assertFalse(twin_runs.run_fit(b,r))
        self.assertIn('twin-kitchen-fixtures',demo.OPT_IN_SHOTS)
        self.assertEqual(demo._still_names(['twin-kitchen-fixtures']),['twin-kitchen-fixtures','twin-kitchen-fixtures-card'])
        for shot in demo._still_names(['twin-kitchen-fixtures']): self.assertIn(shot,demo.SURFACE_LABELS)

    def test_kitchen_models_scene_and_named_shot(self):
        sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from services import twin_runs
        b = flatten(demo_seed.kitchen_models_demo_model())['buildings'][0]
        r = b['runs'][0]
        self.assertFalse(twin_runs.run_fit(b, r))
        self.assertEqual([e['type'] for e in r['elements']], ['fridge', 'range'])
        self.assertEqual(twin_runs.kitchen_run(r)['elements'][0]['width_in'], 36)
        self.assertEqual(r['elements'][0]['model'], 'demo-fridge')
        self.assertEqual(r['elements'][1]['upper'], dict(type='microwave', model='demo-microwave'))
        self.assertIn('twin-kitchen-models', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-kitchen-models', demo.SHOTS)
        self.assertIn('twin-kitchen-models', demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['twin-kitchen-models']), ['twin-kitchen-models'])
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as capture:
            demo.capture(out, ['twin-overview', 'twin-kitchen-models'])
            self.assertEqual([c.args[1] for c in capture.call_args_list], [['twin-overview'], ['twin-kitchen-models']])

    def test_end_pantry_demo_is_opt_in_isolated_and_has_all_features(self):
        sys.path.insert(0,str(ROOT))
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from services import twin_runs
        b=flatten(demo_seed.kitchen_end_pantry_demo_model())['buildings'][0]
        r=b['runs'][0];self.assertFalse(twin_runs.run_fit(b,r))
        self.assertEqual(r['elements'][0],dict(type='pantry',width_in=9,faces='end'))
        p=twin_runs.kitchen_run(r)
        self.assertEqual(p['elements'][2]['upper']['type'],'filler')
        self.assertEqual(p['elements'][2]['variant'],'fluted')
        self.assertEqual(p['elements'][3]['upper'],dict(type='stacked',hutch=True))
        island=next(r for r in b['runs'] if r.get('kind')=='island')
        self.assertEqual(island['ends']['left'],'cabinet')
        self.assertFalse(twin_runs.run_fit(b,island))
        self.assertIn('twin-kitchen-end-pantry',demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-kitchen-end-pantry',demo.SHOTS)
        self.assertIn('twin-kitchen-end-pantry',demo.SURFACE_LABELS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo,'_capture_staged') as capture:
            demo.capture(out,['twin-overview','twin-kitchen-end-pantry'])
            self.assertEqual([c.args[1] for c in capture.call_args_list],[['twin-overview'],['twin-kitchen-end-pantry']])

    def test_kitchen_models_seed_registers_rotated_invented_glbs(self):
        code = r'''
from datetime import date
import json, os, struct
from pathlib import Path
from unittest.mock import patch
from tools.demo_capture import isolated_data
from tools.demo_seed import seed, seed_kitchen_models, INVENTED_TEXT
os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed_kitchen_models()
except RuntimeError:
    pass
else:
    raise AssertionError('seed requires isolated demo storage')
with isolated_data() as root:
    seed(date(2026, 12, 18))
    from services import twin_imports, twin_model_records, twin_store
    from services.twin_model_bridge import flatten
    assets = seed_kitchen_models()
    b = flatten(twin_store.current_model())['buildings'][0]
    elements = b['runs'][0]['elements']
    assert elements[0]['model'] == assets['fridge']
    assert elements[1]['upper']['model'] == assets['microwave']
    for key, inches, turn, front_sign in [('fridge', (30,70,30), 270, 1), ('microwave', (15.5,17,30), 90, -1)]:
        record = twin_model_records.get(assets[key])
        assert record['name'] == 'Demo '+key and record['name'] in INVENTED_TEXT
        assert record['fix']['turn'] == turn
        assert all(abs(actual-expected*.0254) < 1e-6 for actual, expected in zip(record['size'], inches))
        payload = (twin_imports.root()/assets[key]/record['model']).read_bytes()
        length = struct.unpack_from('<I', payload, 12)[0]
        gltf = json.loads(payload[20:20+length])
        binary = 20+length+8
        positions = []
        for primitive in gltf['meshes'][0]['primitives']:
            a = gltf['accessors'][primitive['attributes']['POSITION']]
            view = gltf['bufferViews'][a['bufferView']]
            offset = binary+view.get('byteOffset', 0)+a.get('byteOffset', 0)
            vertices = list(struct.iter_unpack('<fff', payload[offset:offset+a['count']*12]))
            positions.extend(vertices)
            if gltf['materials'][primitive['material']]['name'] == 'Front door':
                assert all(p[0]*front_sign > 0 for p in vertices), 'coloured front is on authored +/-X'
        for axis, dimension in enumerate(inches):
            assert abs(max(p[axis] for p in positions)-min(p[axis] for p in positions)-dimension*.0254) < 1e-6
    with patch.object(twin_store, 'DATA_DIR', str(Path(root).parent/'not-demo')):
        try:
            seed_kitchen_models()
        except RuntimeError:
            pass
        else:
            raise AssertionError('seed refuses non-demo twin store')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_kitchen_oven_models_shot_and_isolated_seed(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from services import twin_runs
        b = flatten(demo_seed.kitchen_oven_models_demo_model())['buildings'][0]
        r = b['runs'][0]
        self.assertFalse(twin_runs.run_fit(b, r))
        self.assertEqual([e['type'] for e in r['elements']], ['oven_tower'] * 2)
        self.assertEqual([e['width_in'] for e in twin_runs.kitchen_run(r)['elements']], [30, 30])
        self.assertTrue(all(e['model'].startswith('import-') for e in r['elements']))
        self.assertEqual([e['type'] for run in b['runs'][1:] for e in run['elements']], ['base', 'base'])
        for neighbour in b['runs'][1:]:
            self.assertFalse(twin_runs.run_fit(b, neighbour))
        for shot in ('twin-kitchen-oven-models', 'twin-kitchen-oven-models-close'):
            self.assertIn(shot, demo.OPT_IN_SHOTS)
            self.assertNotIn(shot, demo.SHOTS)
            self.assertIn(shot, demo.SURFACE_LABELS)
            self.assertEqual(demo._still_names([shot]), [shot])
            with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as capture:
                demo.capture(out, ['twin-overview', shot])
                self.assertEqual([c.args[1] for c in capture.call_args_list], [['twin-overview'], [shot]])
        code = r'''
import os
from pathlib import Path
from unittest.mock import patch
from tools.demo_capture import isolated_data
from tools.demo_seed import seed, seed_kitchen_oven_models, INVENTED_TEXT
os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed_kitchen_oven_models()
except RuntimeError:
    pass
else:
    raise AssertionError('oven seed requires isolated demo storage')
with isolated_data() as root:
    seed()
    from services import twin_store, twin_model_records, twin_imports, twin_runs
    from services.twin_model_bridge import flatten
    assets = seed_kitchen_oven_models()
    b = flatten(twin_store.current_model())['buildings'][0]
    assert not twin_runs.run_fit(b, b['runs'][0])
    assert [e['model'] for e in b['runs'][0]['elements']] == [assets['short'], assets['tall']]
    assert all(value.startswith('import-') for value in assets.values()), 'capture uses real cold Library import ids'
    for key, size in [('short', (24, 40, 27)), ('tall', (24, 54, 29))]:
        record = twin_model_records.get(assets[key])
        assert record['name'] in INVENTED_TEXT
        assert record['fix']['turn'] == 270
        assert all(abs(a-v*.0254)<1e-6 for a,v in zip(record['size'], size))
        assert (twin_imports.root()/assets[key]/record['model']).read_bytes().startswith(b'glTF')
    with patch.object(twin_store, 'DATA_DIR', str(Path(root).parent/'not-demo')):
        try:
            seed_kitchen_oven_models()
        except RuntimeError:
            pass
        else:
            raise AssertionError('oven seed refuses non-demo twin store')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_kitchen_oven_model_frames_include_cabinets(self):
        sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from twin_editor_dom import PRELUDE, run_node
        tree = ast.parse(SCRIPT.read_text(encoding='utf-8'))
        branch = next(n for n in ast.walk(tree) if isinstance(n, ast.If) and
                      ast.unparse(n.test) == "shot in ('twin-kitchen-oven-models', 'twin-kitchen-oven-models-close')")
        for shot, pose in demo.KITCHEN_OVEN_MODEL_CAMERAS.items():
            editor = Mock()
            exec(compile(ast.Module(body=branch.body, type_ignores=[]), '<oven-pose>', 'exec'),
                 dict(editor=editor, shot=shot, KITCHEN_OVEN_MODEL_CAMERAS=demo.KITCHEN_OVEN_MODEL_CAMERAS))
            script, actual = editor.evaluate.call_args.args
            self.assertEqual(actual, pose)
            code, output = run_node(PRELUDE+r'''
let pose;window.__twin={setView:id=>assert.equal(id,'synth-house:L1'),setCameraState:p=>pose=p,render(){}};
eval('('+input.script+')')(input.pose);
const T=await import(file('static/vendor/three-r187/three.module.js'));
assert.equal(pose.position[0],pose.target[0],'square on horizontally');
assert.equal(pose.position[1],pose.target[1],'square on vertically');
const camera=new T.PerspectiveCamera(38,1280/800,.1,1000);
camera.position.fromArray(pose.position);camera.lookAt(new T.Vector3(...pose.target));camera.updateMatrixWorld(true);
const wide=input.shot==='twin-kitchen-oven-models';
// Wide includes the floor, both crowns and the adjacent 24 inch base fronts.
// Close includes both short-model stiles and the entire door/rail above.
const {runFrame}=await import(file('static/twin/kitchen_runs.js')),b=input.plan.buildings[0];
for(const r of wide?b.runs:b.runs.slice(0,1)){
 const f=runFrame(b,r);
 for(const s of wide?f.elements:f.elements.slice(0,1))for(const u of [s.lo_ft,s.hi_ft])for(const y of wide?[0,7.75]:[2,7.5]){
  const x=f.face[0]+(u-r.at)*f.along[0]+2*f.inward[0],z=f.face[1]+(u-r.at)*f.along[1]+2*f.inward[1];
  const p=new T.Vector3(x*.3048,y*.3048,-z*.3048).project(camera);
  assert.ok(Math.abs(p.x)<.99&&Math.abs(p.y)<.99&&p.z<1,'cabinet edges stay in frame '+JSON.stringify({x,y,p}));
 }
}
assert.ok(Math.abs((pose.position[2]-pose.target[2])/.3048-(wide?12.5:9))<1e-5);
''', dict(root=ROOT.as_posix(), shot=shot, script=script, pose=actual,
          plan=flatten(demo_seed.kitchen_oven_models_demo_model())))
            self.assertEqual(code, 0, output)

    def test_kitchen_appliance_models_shot_and_isolated_seed(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from services import twin_runs
        b = flatten(demo_seed.kitchen_appliance_models_demo_model())['buildings'][0]
        r = b['runs'][0]
        self.assertFalse(twin_runs.run_fit(b, r))
        self.assertEqual([e['type'] for e in r['elements']], ['base', 'fridge', 'dishwasher', 'beverage_fridge', 'base'])
        self.assertEqual([e['width_in'] for e in twin_runs.kitchen_run(r)['elements']], [24, 36, 24, 24, 24])
        self.assertTrue(all(e['model'].startswith('import-') for e in r['elements'][1:4]))
        self.assertEqual(len(b['runs']), 1)
        for shot in ('twin-kitchen-appliance-models', 'twin-kitchen-appliance-models-close'):
            self.assertIn(shot, demo.OPT_IN_SHOTS)
            self.assertNotIn(shot, demo.SHOTS)
            self.assertIn(shot, demo.SURFACE_LABELS)
            self.assertEqual(demo._still_names([shot]), [shot])
            with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as capture:
                demo.capture(out, ['twin-overview', shot])
                self.assertEqual([c.args[1] for c in capture.call_args_list], [['twin-overview'], [shot]])
        code = r'''
import os
from pathlib import Path
from unittest.mock import patch
from tools.demo_capture import isolated_data
from tools.demo_seed import seed, seed_kitchen_appliance_models, INVENTED_TEXT
os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed_kitchen_appliance_models()
except RuntimeError:
    pass
else:
    raise AssertionError('appliance seed requires isolated demo storage')
with isolated_data() as root:
    seed()
    from services import twin_store, twin_model_records, twin_imports, twin_runs
    from services.twin_model_bridge import flatten
    assets = seed_kitchen_appliance_models()
    b = flatten(twin_store.current_model())['buildings'][0]
    assert not twin_runs.run_fit(b, b['runs'][0])
    assert [e['model'] for e in b['runs'][0]['elements'][1:4]] == [assets['fridge'], assets['dishwasher'], assets['beverage']]
    assert all(value.startswith('import-') for value in assets.values()), 'capture uses real cold Library import ids'
    for key, size in [('fridge', (26, 68, 33)), ('dishwasher', (24, 33, 22.5)), ('beverage', (23, 32, 23))]:
        record = twin_model_records.get(assets[key])
        assert record['name'] in INVENTED_TEXT
        assert record['fix']['turn'] == 270
        assert all(abs(a-v*.0254)<1e-6 for a,v in zip(record['size'], size))
        assert (twin_imports.root()/assets[key]/record['model']).read_bytes().startswith(b'glTF')
    with patch.object(twin_store, 'DATA_DIR', str(Path(root).parent/'not-demo')):
        try:
            seed_kitchen_appliance_models()
        except RuntimeError:
            pass
        else:
            raise AssertionError('appliance seed refuses non-demo twin store')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_kitchen_appliance_model_frames_include_cabinets(self):
        sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from twin_editor_dom import PRELUDE, run_node
        tree = ast.parse(SCRIPT.read_text(encoding='utf-8'))
        branch = next(n for n in ast.walk(tree) if isinstance(n, ast.If) and
                      ast.unparse(n.test) == "shot in ('twin-kitchen-appliance-models', 'twin-kitchen-appliance-models-close')")
        for shot, pose in demo.KITCHEN_APPLIANCE_MODEL_CAMERAS.items():
            editor = Mock()
            exec(compile(ast.Module(body=branch.body, type_ignores=[]), '<appliance-pose>', 'exec'),
                 dict(editor=editor, shot=shot, KITCHEN_APPLIANCE_MODEL_CAMERAS=demo.KITCHEN_APPLIANCE_MODEL_CAMERAS))
            script, actual = editor.evaluate.call_args.args
            self.assertEqual(actual, pose)
            code, output = run_node(PRELUDE+r'''
let pose;window.__twin={setView:id=>assert.equal(id,'synth-house:L1'),setCameraState:p=>pose=p,render(){}};
eval('('+input.script+')')(input.pose);
const T=await import(file('static/vendor/three-r187/three.module.js'));
assert.equal(pose.position[0],pose.target[0],'square on horizontally');
assert.equal(pose.position[1],pose.target[1],'square on vertically');
const camera=new T.PerspectiveCamera(38,1280/800,.1,1000);
camera.position.fromArray(pose.position);camera.lookAt(new T.Vector3(...pose.target));camera.updateMatrixWorld(true);
const wide=input.shot==='twin-kitchen-appliance-models';
// Wide includes all appliances, adjacent bases, floor and the bridge.
// Close includes the dishwasher, both stiles, counter and toe panel.
const {runFrame}=await import(file('static/twin/kitchen_runs.js')),b=input.plan.buildings[0];
for(const r of wide?b.runs:b.runs.slice(0,1)){
 const f=runFrame(b,r);
 for(const s of wide?f.elements:f.elements.slice(2,3))for(const u of [s.lo_ft,s.hi_ft])for(const y of wide?[0,7.75]:[0,3]){
  const x=f.face[0]+(u-r.at)*f.along[0]+2*f.inward[0],z=f.face[1]+(u-r.at)*f.along[1]+2*f.inward[1];
  const p=new T.Vector3(x*.3048,y*.3048,-z*.3048).project(camera);
  assert.ok(Math.abs(p.x)<.99&&Math.abs(p.y)<.99&&p.z<1,'cabinet edges stay in frame '+JSON.stringify({x,y,p}));
 }
}
assert.ok(Math.abs((pose.position[2]-pose.target[2])/.3048-(wide?16:6))<1e-5);
''', dict(root=ROOT.as_posix(), shot=shot, script=script, pose=actual,
          plan=flatten(demo_seed.kitchen_appliance_models_demo_model())))
            self.assertEqual(code, 0, output)

    def test_mix_library_and_bed_card_shots(self):
        from tools import demo_capture as demo
        for shot in ('library-mixes', 'twin-bed-card', 'twin-plant-costs'):
            self.assertIn(shot, demo.OPT_IN_SHOTS)
            self.assertIn(shot, demo.SURFACE_LABELS)
            self.assertEqual(demo._still_names([shot]), [shot])
            self.assertIn("'" + shot + "'", demo.SURFACE_STATE)
        source = Path(demo.__file__).read_text(encoding='utf-8')
        self.assertIn("isolated += ('twin-bed-mix', 'library-mixes', 'twin-bed-card')", source)
        self.assertIn("'house/library?mix=' + mix_id", source)
        self.assertIn("window.__editor.clickPiece('demo-bed-mix', null)", source)
        self.assertIn("#piece-card [data-bed-plants]", source)

    def test_plant_cost_shot_scrolls_stats_after_readiness_before_final_check_and_save(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        source = Path(demo.__file__).read_text(encoding='utf-8')
        loop = next(node for node in ast.walk(ast.parse(source))
                    if isinstance(node, ast.For) and isinstance(node.target, ast.Name)
                    and node.target.id == 'bed_shot')
        events = []
        page = Mock()
        page.wait_for_function.side_effect = lambda *a, **kw: events.append('ready')

        def locator(selector):
            control = Mock()
            control.is_visible.return_value = False
            control.scroll_into_view_if_needed.side_effect = lambda **kw: events.append(('scroll', selector))
            return control

        page.locator.side_effect = locator
        desktop = Mock()
        desktop.context.browser.new_context.return_value.__enter__ = Mock(
            return_value=Mock(new_page=Mock(return_value=page)))
        desktop.context.browser.new_context.return_value.__exit__ = Mock(return_value=False)
        namespace = dict(shots=['twin-plant-costs'], desktop=desktop, setup_page=Mock(), goto_surface=Mock(),
                         READY_TIMEOUT=demo.READY_TIMEOUT, MODEL_READY_TIMEOUT=demo.MODEL_READY_TIMEOUT,
                         DEMO_TIMEZONE='America/New_York', SURFACE_STATE=demo.SURFACE_STATE,
                         _settle=lambda *a: events.append('settled'),
                         _assert_surface=lambda *a, **kw: events.append('checked'),
                         save=lambda *a: events.append('saved'))
        with patch('tools.demo_seed.seed_plant_costs', return_value='demo-mix'):
            exec(compile(ast.Module(body=[loop], type_ignores=[]), str(SCRIPT), 'exec'), namespace)
        self.assertEqual(events, [('scroll', '#house-materials [data-yard-look=plants]'),
                                  'ready', 'settled', ('scroll', '#house-materials [data-plant-stats]'),
                                  'checked', 'saved'])
        self.assertEqual(page.wait_for_function.call_args.kwargs['arg'],
                         dict(shot='twin-plant-costs', final=True))

    def test_bed_mix_demo_is_named_guarded_and_idempotent(self):
        source = r'''
import os
from tools.demo_capture import isolated_data, OPT_IN_SHOTS, BED_MIX_STILLS
from tools.demo_seed import seed_bed_mix, seed_plant_costs, seed
os.environ.pop('CHAUFFEUR_DATA_DIR',None)
try: seed_bed_mix()
except RuntimeError: pass
else: raise AssertionError('normal storage accepted')
try: seed_plant_costs()
except RuntimeError: pass
else: raise AssertionError('plant cost seed accepted normal storage')
assert 'twin-bed-mix' in OPT_IN_SHOTS and len(BED_MIX_STILLS)==4
with isolated_data():
    seed()
    from services import twin_store, twin_plant_mixes
    from services.twin_model_bridge import flatten
    mid=seed_bed_mix()
    record=twin_plant_mixes.get(mid)
    assert len(record['rows'])==4 and record['rows'][2]['plant'].get('species')
    assert seed_bed_mix()==mid
    plan=flatten(twin_store.current_model())
    beds=[b for b in plan['site']['beds'] if b['id']=='demo-bed-mix']
    assert len(beds)==1 and beds[0]['plants']['mix']==mid
    published=flatten(twin_store.published_model())
    pub_beds=[b for b in published['site']['beds'] if b['id']=='demo-bed-mix']
    assert len(pub_beds)==1 and pub_beds[0]['plants']['mix']==mid
    assert seed_plant_costs()==mid and seed_plant_costs()==mid
    costs=flatten(twin_store.published_model())
    assert len([p for p in costs['site']['planting'] if p['id'].startswith('demo-cost-')])==1000
'''
        result = subprocess.run([sys.executable, '-B', '-c', source], cwd=ROOT,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_shutter_shot_and_invented_five_style_seed(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        from services.twin_house_pieces import shutters
        self.assertIn('twin-shutters', demo.ALL_SHOTS)
        self.assertIn('twin-shutters', demo.SURFACE_LABELS)
        windows = flatten(demo_seed.shutters_demo_model())['buildings'][0]['openings']
        self.assertEqual([o['shutters']['style'] for o in windows],
                         ['louvred', 'panel', 'flat_panel', 'board_batten', 'bahama'])
        for window in windows:
            shutters(window)
            self.assertEqual(window['shutters']['width_ft'], 1.5)
            self.assertTrue(window['shutters']['dogs'])
            self.assertEqual(window['materials']['shutter_hardware'], {'id': 'black_metal'})

    def test_robot_card_demo_is_registered_isolated_and_selects_cleaning_robot(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        self.assertIn('twin-robot-card', demo.OPT_IN_SHOTS)
        self.assertEqual(demo.SURFACE_LABELS['twin-robot-card'],
                         'Robot card: Linked HA robot and Home dock first')
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as capture:
            demo.capture(out, ['twin-cleaning-mode', 'twin-cleaning-map', 'twin-robot-card'])
            self.assertEqual([call.args[1] for call in capture.call_args_list],
                             [['twin-cleaning-mode'], ['twin-cleaning-map'], ['twin-robot-card']])
        source = SCRIPT.read_text(encoding='utf-8')
        card = source.split("        if 'twin-robot-card' in shots:", 1)[1].split(
            "        if 'twin-mower-equipment-editor' in shots:", 1)[0]
        self.assertIn("'house/editor?tier=low&test=1'", card)
        self.assertIn("clickPiece('demo-cleaner-vacuum', building.id)", card)
        self.assertIn("_assert_surface(desktop, 'twin-robot-card', final=True)", card)
        self.assertIn("save(desktop, 'twin-robot-card', True)", card)
        self.assertIn("('twin-cleaning-mode', 'twin-cleaning-map', 'twin-robot-card')", source)
        self.assertIn("fields[0] === 'Linked HA robot' && fields[1] === 'Home dock'", demo.SURFACE_STATE)

    def test_cleaner_map_demo_uses_partial_mapping_and_named_shot(self):
        code = r'''
from tools import demo_capture as demo, demo_seed
with demo.isolated_data():
    _, fake = demo_seed.seed()
    demo_seed.seed_cleaning_mode(fake)
    from services import ha_api, twin_store
    robots = [piece for piece in twin_store.current_model()['buildings'][0]['items']
              if piece['object_kind'] in ('robot_vacuum', 'robot_mop')]
    assert len(robots) == 2
    assert all('skip_rooms' not in piece for piece in robots)
    rows = ha_api.get_entity_registry()
    for robot in robots:
        row = next(row for row in rows if row['entity_id'] == robot['vacuum_entity'])
        assert set(row['options']['vacuum']['area_mapping']) == {'demo-clean-kitchen', 'demo-clean-family'}
    assert not fake.calls
assert 'twin-cleaning-map' in demo.ALL_SHOTS
assert 'twin-cleaning-map' in demo.SURFACE_LABELS
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_real_window_demo_seed_and_shot(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        from services.twin_model_bridge import flatten
        self.assertIn('twin-window-types', demo.ALL_SHOTS)
        self.assertIn('twin-window-types', demo.SURFACE_LABELS)
        model = flatten(demo_seed.house_pieces_demo_model(details=False, real_windows=True))
        windows = model['buildings'][0]['openings']
        self.assertEqual([w['window_type'] for w in windows], ['double_hung', 'casement', 'slider'])
        self.assertEqual([w['grille'] for w in windows], ['top_only', 'prairie', 'colonial'])
        self.assertEqual(windows[0]['panels'], 3)
        self.assertEqual(windows[0]['width'], 9)

    def test_runner_shot_exchanges_code_in_a_separate_context(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        browser, context, served = Mock(), Mock(), Mock()
        browser.new_context.return_value.__enter__ = Mock(return_value=context)
        browser.new_context.return_value.__exit__ = Mock(return_value=False)
        served.url.return_value = 'http://demo/api/house/bake-queue/launch-code'
        context.request.post.return_value.json.return_value = {'code': 'demo-once-code'}
        setup, navigate, save = Mock(), Mock(), Mock()
        demo._capture_bake_runner(browser, served, setup, navigate, save)
        context.request.post.assert_called_once_with(served.url.return_value,
            headers={'X-Runner-Token': demo_seed.DEMO_BAKE_RUNNER_TOKEN})
        navigate.assert_called_once_with(context.new_page.return_value, 'twin-bake-runner',
            'house/twin/bake-runner?runner=demo-pc&runner_code=demo-once-code')
        save.assert_called_once_with(context.new_page.return_value, 'twin-bake-runner')
        browser.new_context.return_value.__exit__.assert_called_once()
        # A refused code must still release the context, and never capture a shell.
        context.request.post.return_value.ok = False
        context.request.post.return_value.status = 401
        navigate.reset_mock(); save.reset_mock()
        with self.assertRaisesRegex(RuntimeError, 'HTTP 401'):
            demo._capture_bake_runner(browser, served, setup, navigate, save)
        navigate.assert_not_called(); save.assert_not_called()
        self.assertEqual(browser.new_context.return_value.__exit__.call_count, 2)

    def test_editor_pc_bake_seed_and_shot(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        from services import twin_store
        self.assertIn('twin-editor-pc-bake', demo.OPT_IN_SHOTS)
        self.assertIn('twin-editor-pc-bake', demo.SURFACE_LABELS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-editor-pc-bake'])
            self.assertEqual([c.args[1] for c in worker.call_args_list],
                             [['twin-overview'], ['twin-editor-pc-bake']])
        with patch.object(demo_seed, 'seed_publish_draft') as seed, patch.object(twin_store, 'current_id', return_value=12):
            value = demo_seed.seed_editor_pc_bake()
        seed.assert_called_once()
        self.assertTrue(value['runner']['connected'])
        self.assertEqual(value['active']['round'], 12)
        self.assertEqual(value['active']['state'], 'running')
        self.assertTrue(value['active']['publish'])
        self.assertEqual(value['active']['progress'], {'done': 2, 'total': 6, 'phase': 'lights'})

    def test_bake_runner_page_seed_and_shot(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        from services import storage
        import hashlib
        self.assertIn('twin-bake-runner', demo.OPT_IN_SHOTS)
        self.assertIn('twin-bake-runner', demo.SURFACE_LABELS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-bake-runner'])
            self.assertEqual([c.args[1] for c in worker.call_args_list], [['twin-overview'], ['twin-bake-runner']])
        with patch.object(demo_seed, '_require_demo_storage') as guard, patch.object(storage, 'patch_settings') as save:
            demo_seed.seed_bake_runner_page()
            guard.assert_called_once()
            save.assert_called_once_with({'bake_runner_token_hash': hashlib.sha256(demo_seed.DEMO_BAKE_RUNNER_TOKEN.encode()).hexdigest()})

    def test_neighbourhood_shot_has_a_synthetic_local_map(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        from tools.demo_seed import neighbourhood_demo
        self.assertIn('twin-neighbourhood', demo.OPT_IN_SHOTS)
        self.assertIn('twin-neighbourhood', demo.SURFACE_LABELS)
        data = neighbourhood_demo()
        self.assertEqual(data['status'], 'ready')
        self.assertEqual(len(data['houses']), 22)
        self.assertEqual(data['version'], 2)
        self.assertNotEqual(neighbourhood_demo('brick')['style']['stamp'], data['style']['stamp'])
        self.assertEqual(data['radius_ft'], 1100)
        self.assertTrue(data['ground']['heights_b64'])
        self.assertNotIn('address', data)

    def test_neighbourhood_mix_shot_has_invented_hand_and_read_mixes(self):
        sys.path.insert(0,str(ROOT))
        from tools import demo_capture as demo
        from tools.demo_seed import neighbourhood_mix_demo
        self.assertIn('twin-neighbourhood-mix',demo.OPT_IN_SHOTS)
        self.assertIn('twin-neighbourhood-mix',demo.SURFACE_LABELS)
        data=neighbourhood_mix_demo()
        self.assertEqual(data['mix_source'],'hand')
        self.assertEqual(sum(r['weight'] for r in data['mix']),1)
        self.assertNotEqual(data['mix'],data['read_mix'])
        self.assertEqual(data['read_mix'],data['profile']['mix'])

    def test_publish_draft_seed_and_shot(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        self.assertIn('twin-publish-draft', demo.OPT_IN_SHOTS)
        self.assertIn('twin-publish-draft', demo.SURFACE_LABELS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-publish-draft'])
            self.assertEqual([c.args[1] for c in worker.call_args_list],
                             [['twin-overview'], ['twin-publish-draft']])
        code = r'''
from datetime import date
from tools.demo_capture import isolated_data
from tools.demo_seed import seed, seed_publish_draft
try:
    seed_publish_draft()
except RuntimeError:
    pass
else:
    raise AssertionError('seed requires isolated demo storage')
with isolated_data():
    seed(date(2026, 12, 12))
    seed_publish_draft()
    from services import twin_store
    assert not twin_store.draft_matches_published()
    assert twin_store.round_lighting(twin_store.current_id()) == twin_store.round_lighting(twin_store.published_id())
    assert twin_store.current_model()['buildings'][0]['rooms'][0]['name'] == 'Draft sitting room'
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_fireplace_model_shots_are_opt_in_isolated_and_use_viewer(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        names = ('twin-fireplace-model-turn0', 'twin-fireplace-model-turn90', 'twin-fireplace-model-mount')
        self.assertEqual(demo.FIREPLACE_MODEL_SHOTS, names)
        for name in names:
            self.assertIn(name, demo.OPT_IN_SHOTS)
            self.assertIn(name, demo.SURFACE_LABELS)
            self.assertNotIn(name, demo.SHOTS)
        self.assertEqual(demo._still_names(names), list(names))
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', *names])
            self.assertEqual([c.args[1] for c in worker.call_args_list],
                             [['twin-overview'], *[[name] for name in names]])
        page, save, goto = Mock(), Mock(), Mock()
        with patch.object(demo, '_shot_stage', return_value=nullcontext()):
            demo._capture_fireplace_model(page, names[0], save, goto)
        goto.assert_called_once_with(page, names[0], 'house/twin?tier=high&test=1&panel=true&kiosk=true')
        page.evaluate.assert_called_once_with(demo.FIRE_POSE, demo.FIREPLACE_MODEL_POSE)
        self.assertEqual(demo.FIREPLACE_MODEL_POSE, ([7, -.5, 1.875], [7, -8, 1.875]))
        self.assertEqual(page.wait_for_function.call_args.kwargs['arg'], names[0])
        self.assertIn(demo.SURFACE_STATE, page.wait_for_function.call_args.args[0])
        save.assert_called_once_with(page, names[0], True)

    def test_side_firebox_seeds_assign_each_variant_only_in_demo_storage(self):
        code = r'''
from datetime import date
import json, os, struct
from pathlib import Path
from unittest.mock import patch
from tools.demo_capture import isolated_data
from tools.demo_seed import seed, seed_side_firebox, seed_fireplace_model, INVENTED_TEXT
os.environ.pop('CHAUFFEUR_DATA_DIR', None)
for make in (seed_side_firebox, lambda: seed_fireplace_model(variant)):
    try:
        make()
    except RuntimeError:
        pass
    else:
        raise AssertionError('seed requires isolated demo storage')
with isolated_data() as root:
    seed(date(2026, 12, 11))
    from services import twin_imports, twin_model_ops, twin_model_records, twin_store
    with patch.object(twin_model_ops, 'apply', wraps=twin_model_ops.apply) as apply:
        asset = seed_fireplace_model(variant)
    assigned = [c.args[1] for c in apply.call_args_list if c.args[1]['op'] == 'update_porch_fireplace']
    assert len(assigned) == 1 and assigned[0]['model'] == asset
    record = twin_model_records.get(asset)
    assert record['name'] == 'Demo side firebox' and record['name'] in INVENTED_TEXT
    assert record['kind'] == 'decor' and record['size'] == [.4, .6, .9]
    assert record['fix']['turn'] == (270 if variant == 'turn90' else 0)
    fire = next(a for a in record['anchors'] if a['kind'] == 'effect')
    assert fire['effect'] == 'fire' and fire['at'] == [.05, .12, 0]
    mounts = [a for a in record['anchors'] if a['kind'] == 'mount']
    if variant == 'mount':
        assert len(mounts) == 1
        assert mounts[0]['at'] == [-.2, .3, 0] and mounts[0]['dir'] == [-1, 0, 0]
    else:
        assert mounts == []
    model = twin_store.current_model()
    porch = next(p for p in model['buildings'][0]['porches_detail'] if p['id'] == 'front-porch')
    assert porch['fireplaces'][0]['model'] == asset and porch['fireplaces'][0]['fire']['on']
    assert Path(twin_imports.root()).resolve().is_relative_to(Path(root))
    # The actual imported GLB has depth on X, width on Z, and a back at -X.
    payload = (twin_imports.root() / asset / record['model']).read_bytes()
    length = struct.unpack_from('<I', payload, 12)[0]
    gltf = json.loads(payload[20:20+length])
    binary = 20 + length + 8
    accessor = gltf['accessors'][gltf['meshes'][0]['primitives'][0]['attributes']['POSITION']]
    view = gltf['bufferViews'][accessor['bufferView']]
    offset = binary + view.get('byteOffset', 0) + accessor.get('byteOffset', 0)
    positions = list(struct.iter_unpack('<fff', payload[offset:offset+accessor['count']*12]))
    for axis, low, high in ((0,-.2,.2),(1,0,.6),(2,-.45,.45)):
        assert abs(min(p[axis] for p in positions)-low) < 1e-6
        assert abs(max(p[axis] for p in positions)-high) < 1e-6
    # A ray through the opening centre only intersects the back panel at -X.
    index = gltf['accessors'][gltf['meshes'][0]['primitives'][0]['indices']]
    index_view = gltf['bufferViews'][index['bufferView']]
    indices = struct.unpack_from('<' + str(index['count']) + ('H' if index['componentType'] == 5123 else 'I'),
                                 payload, binary + index_view.get('byteOffset', 0))
    hits = []
    for i in range(0, len(indices), 3):
        a, b, c = (positions[j] for j in indices[i:i+3])
        by, bz, cy, cz = b[1]-a[1], b[2]-a[2], c[1]-a[1], c[2]-a[2]
        det = by*cz-bz*cy
        if abs(det) < 1e-10:
            continue
        dy, dz = .3-a[1], -a[2]
        u, v = (dy*cz-dz*cy)/det, (by*dz-bz*dy)/det
        if u >= -1e-6 and v >= -1e-6 and u+v <= 1+1e-6:
            hits.append(a[0]+u*(b[0]-a[0])+v*(c[0]-a[0]))
    assert hits and abs(min(hits)+.2) < 1e-6 and abs(max(hits)+.16) < 1e-6
    with patch.object(twin_store, 'DATA_DIR', str(Path(root).parent / 'not-demo')):
        try:
            seed_fireplace_model(variant)
        except RuntimeError:
            pass
        else:
            raise AssertionError('seed refuses a twin store outside demo storage')
'''
        for variant in ('turn0', 'turn90', 'mount'):
            with self.subTest(variant=variant):
                result = subprocess.run([sys.executable, '-B', '-c', f'variant={variant!r}\n' + code],
                                        cwd=ROOT, text=True, capture_output=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_fireplace_model_readiness_waits_for_install_and_visible_fire(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r'''
location.pathname='/house/twin';document.body.append(document.createElement('canvas'));
const fireplace={model:'import-demo-side-firebox',fire:{on:true}};
const placeholder={visible:true,userData:{pendingImport:true}};
const flame={visible:true,userData:{effectFixture:true},geometry:{getAttribute:name=>name==='fireData'}};
let nodes=[placeholder,flame];
window.__twin={ready:true,state:{time:'night'},stats:()=>({triangles:1}),
 plan:{buildings:[{id:'synth-house',porches:[{id:'front-porch',fireplaces:[fireplace]}]}]},
 scene:{traverse:f=>nodes.forEach(f)}};
const check=eval('('+input.check+')');
for(const shot of input.shots){
 const ready=()=>check({shot,final:true}).ready;
 assert.equal(ready(),false,'placeholder must be gone');nodes=[flame];assert.equal(ready(),true);
 fireplace.fire.on=false;assert.equal(ready(),false);fireplace.fire.on=true;
 fireplace.model=null;assert.equal(ready(),false);fireplace.model='import-demo-side-firebox';
 flame.visible=false;assert.equal(ready(),false);flame.visible=true;
 flame.parent={visible:false};assert.equal(ready(),false);flame.parent=null;
 window.__twin.state.time='day';assert.equal(ready(),false);window.__twin.state.time='night';
 location.pathname='/house/editor';assert.equal(ready(),false);location.pathname='/house/twin';
 nodes=[placeholder,flame];
}
''', {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE, 'shots': demo.FIREPLACE_MODEL_SHOTS})
        self.assertEqual(code, 0, output)

    def test_library_default_mount_seed_isolated_and_readiness(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        self.assertIn('library-default-mount', demo.OPT_IN_SHOTS)
        self.assertNotIn('library-default-mount', demo.SHOTS)
        code, output = run_node(PRELUDE + r'''
location.pathname='/house/library';
const tab=document.createElement('button');tab.dataset.libraryTab='models';tab.setAttribute('aria-selected','true');document.body.append(tab);
const canvas=document.createElement('canvas');canvas.setAttribute('aria-label','Orbit model preview with 6 ft scale figure');document.body.append(canvas);
const check=eval('('+input.check+')'),spec={shot:'library-default-mount',final:true};
assert.equal(check(spec).ready,false);
const line=document.createElement('div');line.dataset.defaultMount='';document.body.append(line);
const row=document.createElement('div');row.dataset.anchorRow='fire-1';document.body.append(row);
const button=document.createElement('button');button.dataset.action='use-default-mount';button.disabled=false;line.append(button);
assert.equal(check(spec).ready,true);
button.disabled=true;assert.equal(check(spec).ready,false);button.disabled=false;
line.hidden=true;assert.equal(check(spec).ready,false);line.hidden=false;
row.dataset.anchorKind='mount';assert.equal(check(spec).ready,false);
''', {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE})
        self.assertEqual(code, 0, output)
        code = r'''
import os
from tools.demo_capture import isolated_data
from tools.demo_seed import seed_library_default_mount, INVENTED_TEXT
os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed_library_default_mount()
except RuntimeError:
    pass
else:
    raise AssertionError('seed requires isolated demo storage')
with isolated_data():
    from services import twin_model_records
    record = twin_model_records.get(seed_library_default_mount())
    assert record['kind'] == 'decor' and record['name'] in INVENTED_TEXT
    assert len(record['anchors']) == 1 and record['anchors'][0]['effect'] == 'fire'
    assert all(a['kind'] != 'mount' for a in record['anchors'])
    assert record['size'][0] > record['size'][2] > 0
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_alpha_stone_shot_and_invented_islands(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        import struct
        self.assertIn('twin-alpha-stone', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-alpha-stone', demo.SHOTS)
        self.assertEqual(demo._still_names(['twin-alpha-stone']), list(demo.ALPHA_STONE_STILLS))
        for name in demo.ALPHA_STONE_STILLS:
            self.assertIn(name, demo.SURFACE_LABELS)
        # The same MASK stone on an alpha-capable PNG (left) and an RGB PNG (right).
        for alpha, colour_type in ((True, 6), (False, 2)):
            glb = demo_seed.grill_island_glb(alpha)
            size = struct.unpack('<I', glb[12:16])[0]
            doc = json.loads(glb[20:20 + size])
            self.assertEqual(doc['materials'][0]['alphaMode'], 'MASK')
            view = doc['bufferViews'][doc['images'][0]['bufferView']]
            start = 20 + size + 8 + view['byteOffset']
            png = glb[start:start + view['byteLength']]
            self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(png[25], colour_type)
        labels = {label for _, label, _, _ in demo_seed.DEMO_GRILL_ISLANDS}
        self.assertLessEqual(labels | {'Stone', 'Cabinet', 'Counter'}, demo_seed.INVENTED_TEXT)

    def test_fire_shots_isolation_clip_flag_and_publication(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        self.assertEqual(len(demo.FIRE_SHOTS), 6)
        self.assertIn('twin-fire-smoke-close', demo.FIRE_POSES)
        self.assertEqual(demo.FIRE_POSES['twin-fire-smoke-close'], ([3, -34, 4.5], [3, -17, 4]))
        for name in demo.FIRE_SHOTS:
            self.assertIn(name, demo.OPT_IN_SHOTS)
            self.assertIn(name, demo.SURFACE_LABELS)
            self.assertNotIn(name, demo.SHOTS)
        self.assertEqual(demo._still_names(demo.FIRE_SHOTS), list(demo.FIRE_SHOTS))
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', *demo.FIRE_SHOTS], clip=True)
            self.assertEqual([c.args[1] for c in worker.call_args_list],
                             [['twin-overview'], *[[n] for n in demo.FIRE_SHOTS]])
            self.assertEqual(worker.call_args.args[3]('demo-data')['CHAUFFEUR_DEMO_CLIP'], '1')
        with tempfile.TemporaryDirectory() as out, patch.object(demo, 'capture') as capture:
            self.assertEqual(demo.main(['--out', out, '--shot', demo.FIRE_SHOTS[0], '--clip']), 0)
            self.assertTrue(capture.call_args.kwargs['clip'])
        with tempfile.TemporaryDirectory() as stage, tempfile.TemporaryDirectory() as directory:
            out=Path(directory); name=demo.FIRE_SHOTS[0]
            for suffix in ('.png','.json','.webm'):
                (Path(stage)/(name+suffix)).write_bytes(b'demo')
            other=out/'unrequested.webm';other.write_bytes(b'keep')
            demo._publish_stills(Path(stage),out,[name])
            for suffix in ('.png','.json','.webm'):
                self.assertEqual((out/(name+suffix)).read_bytes(),b'demo')
            demo._clear_shots(out,[name])
            self.assertEqual(list(out.iterdir()),[other])

    def test_fire_capture_executes_pose_cost_still_and_optional_clip(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        name=demo.FIRE_SHOTS[1];page=Mock();save=Mock();goto=Mock()
        stats=dict(calls=30,triangles=1200,programs=5,medianMs=4,flamePrograms=[])
        with tempfile.TemporaryDirectory() as directory, patch.object(demo,'_assert_surface'):
            page.evaluate.side_effect=[None,stats,'ZGVtbyB3ZWJt']
            demo._capture_fire(page,name,save,goto,directory,clip=True)
            self.assertEqual(json.loads((Path(directory)/(name+'.json')).read_text()),stats)
            self.assertEqual((Path(directory)/(name+'.webm')).read_bytes(),b'demo webm')
        goto.assert_called_once_with(page,name,'house/twin?tier=high&test=1&panel=true&kiosk=true')
        save.assert_called_once_with(page,name,True)
        self.assertEqual([c.args[0] for c in page.evaluate.call_args_list],
                         [demo.FIRE_POSE,demo.FIRE_COST,demo.FIRE_CLIP])

    def test_fire_cost_and_pose_execute_in_node(self):
        sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        driver=PRELUDE+r'''
const {buildFire}=await import(file('static/twin/effects/fire.js'));
const effect=buildFire({path:[[0,0,0],[4,0,0]]});
// Real effect geometry must be discoverable even without the pit-only fireFlame tag.
assert.ok(effect.group.children.every(o=>o.userData.effectFixture&&o.geometry.getAttribute('fireData')));
const prog={name:'fire',program:{},vertexShader:{},fragmentShader:{}};
let draws=0,reads=0,unsubscribed=0,fireFrames=0,refresh=0,pose=null;
globalThis.requestAnimationFrame=f=>{fireFrames++;f();};
const renderer={info:{programs:[prog],render:{calls:7,triangles:90},reset(){}},
  properties:{get:()=>({programs:new Map([['fire',prog]]),currentProgram:prog})},
  getContext:()=>gl};
const gl={ACTIVE_UNIFORMS:1,SAMPLER_2D:2,RGBA:3,UNSIGNED_BYTE:4,
  getExtension:()=>({getTranslatedShaderSource:()=> 'a\nb\nc'}),
  getProgramParameter:()=>2,getActiveUniform:(p,i)=>({type:i===0?2:99,size:2}),
  readPixels:()=>reads++};
window.__twin={renderer3:renderer,scene:effect.group,
  render(){draws++;this.listener?.(0,{busy:draws<4});},
  onFrameTiming(f){this.listener=f;return ()=>{unsubscribed++;this.listener=null;};},
  levels:{go(){}},controls:{},setCameraState(p){pose=p;},
  setTime(t){assert.equal(t,'night');},live:{async refresh(force){assert.equal(force,true);refresh++;}}};
await eval('('+input.pose+')')(input.camera);
assert.equal(refresh,1);assert.ok(Math.abs(pose.position[1]-6*.3048)<1e-9);
const stats=await eval('('+input.cost+')')();
assert.equal(reads,13);assert.equal(unsubscribed,1);assert.ok(fireFrames>=33);
assert.equal(stats.calls,7);assert.equal(stats.programs,1);assert.equal(stats.flamePrograms.length,1);
assert.deepEqual(stats.flamePrograms[0],{name:'fire',vertexLines:3,fragmentLines:3,samplers:2,linkMs:null});
// Three flags attached shaders for deletion after linking. Some drivers no
// longer translate those handles, so compile fresh probes from their full GLSL.
Object.assign(gl,{VERTEX_SHADER:10,FRAGMENT_SHADER:11,SHADER_TYPE:12,COMPILE_STATUS:13});
const attached=[{type:10,source:'#version 300 es\nvertex prefix\nvertex body'},
                {type:11,source:'#version 300 es\nfragment prefix\nfragment body'}];
let created=0,deleted=0,compiled=0,rebuilt=0;
gl.getAttachedShaders=()=>attached;
gl.getShaderParameter=(s,param)=>param===gl.SHADER_TYPE?s.type:!!s.compiled;
gl.getShaderSource=s=>s.source;
gl.getExtension=()=>({getTranslatedShaderSource:s=>s.compiled?'translated\n'+s.source:''});
gl.createShader=type=>{created++;return {type};};
gl.shaderSource=(s,source)=>{s.source=source;};
gl.compileShader=s=>{compiled++;s.compiled=true;};
gl.deleteShader=s=>{assert.equal(s.compiled,true);deleted++;};
const probed=await eval('('+input.cost+')')();
assert.equal(probed.flamePrograms[0].vertexLines,4);
assert.equal(probed.flamePrograms[0].fragmentLines,4);
assert.equal(created,2);assert.equal(compiled,2);assert.equal(deleted,2);
// If the source is gone too, let the same Three compiler supply its prefix
// using a disposable material; restore the GL hook and dispose on all paths.
gl.getAttachedShaders=()=>[];
gl.getShaderSource=()=>null;
const original=gl.shaderSource,probes=[];
renderer.compile=(object,camera,scene)=>{
 rebuilt++;assert.equal(scene,effect.group);
 assert.notEqual(object.material,effect.group.children[0].material);
 assert.match(object.material.customProgramCacheKey(),/:fire-cost-probe:/);
 object.material.addEventListener('dispose',()=>probes.push('disposed'));
 for(const s of attached){
  const shader=gl.createShader(s.type);
  gl.shaderSource(shader,s.source);gl.compileShader(shader);
 }
};
const rebuiltStats=await eval('('+input.cost+')')();
assert.equal(rebuilt,1,'rebuild both stages in one Three compile');
assert.equal(rebuiltStats.flamePrograms[0].vertexLines,4);
assert.equal(rebuiltStats.flamePrograms[0].fragmentLines,4);
assert.equal(gl.shaderSource,original);
assert.deepEqual(probes,['disposed']);
assert.equal(created,6);assert.equal(deleted,6);
renderer.compile=object=>{
 object.material.addEventListener('dispose',()=>probes.push('disposed after failure'));
 throw new Error('probe compile failed');
};
await assert.rejects(eval('('+input.cost+')')(),/probe compile failed/);
assert.equal(gl.shaderSource,original);
assert.deepEqual(probes,['disposed','disposed after failure']);
gl.getExtension=()=>null;
const fallback=await eval('('+input.cost+')')();
assert.equal(fallback.flamePrograms[0].fragmentLines,null);
window.__twin.scene={traverse(){}};
await assert.rejects(eval('('+input.cost+')')(),/no compiled fire/);
'''
        code,output=run_node(driver,{'root':ROOT.as_posix(),'pose':demo.FIRE_POSE,
                                    'cost':demo.FIRE_COST,'camera':demo.FIRE_POSES['twin-fire-pit-close']})
        self.assertEqual(code,0,output)

    def test_fire_readiness_requires_night_and_all_visible_fire_types(self):
        sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        code,output=run_node(PRELUDE+r'''
location.pathname='/house/twin';document.body.append(document.createElement('canvas'));
const nodes=[...Array.from({length:3},()=>({visible:true,userData:{fireFlame:true}})),
  ...Array.from({length:2},()=>({visible:true,userData:{effectFixture:true},geometry:{getAttribute:()=>true}}))];
window.__twin={ready:true,state:{time:'night'},stats:()=>({triangles:1}),
  live:{peek:()=>Object.fromEntries(['pit','table','line','trough'].map(id=>['switch.demo_fire_'+id,{state:'on'}]))},
  plan:{buildings:[{id:'synth-house'}],site:{fire_pit:[{},{},{}]},effect_fixtures:[{entity:'switch.demo_fire_trough'}]},
  scene:{traverse:f=>nodes.forEach(f)}};
const guard=eval('('+input.check+')'),ready=()=>guard({shot:'twin-fire-default',final:true}).ready;
assert.equal(ready(),true);window.__twin.state.time='day';assert.equal(ready(),false);
window.__twin.state.time='night';nodes[0].visible=false;assert.equal(ready(),false);nodes[0].visible=true;
nodes[3].parent={visible:false};assert.equal(ready(),false);nodes[3].parent=null;
window.__twin.plan.buildings=[];assert.equal(ready(),false);
''',{'root':ROOT.as_posix(),'check':demo.SURFACE_STATE})
        self.assertEqual(code,0,output)

    def test_fire_clip_records_four_seconds_and_releases_tracks(self):
        sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        code,output=run_node(PRELUDE+r'''
let stoppedTracks=0,cancelled=0,started=0,delay=0;
const stream={getTracks:()=>[{stop(){stoppedTracks++;}}]};
window.__twin={render(){},renderer3:{domElement:{captureStream(fps){assert.equal(fps,30);return stream;}}}};
globalThis.requestAnimationFrame=()=>123;globalThis.cancelAnimationFrame=h=>{assert.equal(h,123);cancelled++;};
globalThis.setTimeout=(f,ms)=>{delay=ms;f();};
globalThis.MediaRecorder=class {
  static isTypeSupported(type){return type==='video/webm;codecs=vp8';}
  constructor(s,opts){assert.equal(s,stream);assert.equal(opts.mimeType,'video/webm;codecs=vp8');this.state='inactive';}
  start(){started++;this.state='recording';}
  stop(){this.state='inactive';this.ondataavailable({data:new Blob(['demo clip'])});this.onstop();}
};
const clip=eval('('+input.clip+')');
assert.equal(atob(await clip()),'demo clip');assert.equal(started,1);assert.equal(delay,4000);
assert.equal(stoppedTracks,1);assert.equal(cancelled,1);
MediaRecorder.isTypeSupported=()=>false;
await assert.rejects(clip(),/WebM recording unavailable/);
''',{'root':ROOT.as_posix(),'clip':demo.FIRE_CLIP})
        self.assertEqual(code,0,output)
    def test_library_plants_opt_in_readiness_and_isolated_seed(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        self.assertIn('library-plants', demo.OPT_IN_SHOTS)
        self.assertNotIn('library-plants', demo.SHOTS)
        self.assertIn('Demo Weeping Maple', demo.SURFACE_LABELS['library-plants'])
        driver = PRELUDE + r'''
location.pathname='/house/library';
const tab=new Element('button');tab.dataset.libraryTab='plants';tab.setAttribute('aria-selected','true');document.body.append(tab);
const canvas=new Element('canvas');canvas.setAttribute('aria-label','Orbit plant preview with 6 ft scale figure');document.body.append(canvas);
const check=eval('('+input.check+')');assert.equal(check({shot:'library-plants'}).ready,true);
const spec={shot:'library-plants',final:true};assert.equal(check(spec).ready,false);
const tile=new Element('button');tile.dataset.plant='plant-demo';tile.setAttribute('aria-pressed','true');document.body.append(tile);
const name=new Element('input');name.dataset.plantName='';name.value='Demo Weeping Maple';document.body.append(name);
const cost=new Element('output');cost.dataset.plantCost='';cost.dataset.triangles='13806';document.body.append(cost);
assert.equal(check(spec).ready,true);cost.dataset.triangles='0';assert.equal(check(spec).ready,false);
'''
        code, output = run_node(driver, {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE})
        self.assertEqual(code, 0, output)
        source = r'''
import os, pathlib, tempfile
from unittest.mock import patch
from tools.demo_capture import isolated_data
from tools.demo_seed import seed_library_plants, INVENTED_TEXT
os.environ.pop('CHAUFFEUR_DATA_DIR',None)
try: seed_library_plants()
except RuntimeError: pass
else: raise AssertionError('missing demo isolation accepted')
with tempfile.TemporaryDirectory(prefix='normal_data_') as directory:
    os.environ['CHAUFFEUR_DATA_DIR']=directory
    try: seed_library_plants()
    except RuntimeError: pass
    else: raise AssertionError('normal storage accepted')
    assert not list(pathlib.Path(directory).iterdir())
with isolated_data() as directory:
    from services import twin_plants, twin_store
    with patch.object(twin_store,'DATA_DIR',str(pathlib.Path(directory).parent)):
        try: seed_library_plants()
        except RuntimeError: pass
        else: raise AssertionError('external twin store accepted')
    pid=seed_library_plants()
    record=twin_plants.get(pid)
    assert record['name']=='Demo Weeping Maple' and record['name'] in INVENTED_TEXT
    assert record['base']=='Oak Medium' and record['options']['leaves']['count']==8
    assert seed_library_plants()==pid
    twin_plants.archive(pid,True,'demo')
    assert seed_library_plants()==pid and not twin_plants.get(pid)['archived']
'''
        result = subprocess.run([sys.executable, '-c', source], cwd=ROOT,
                                capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_twin_plant_species_opt_in_stills_and_readiness(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        self.assertIn('twin-plant-species', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-plant-species', demo.SHOTS)
        self.assertEqual(demo._still_names(['twin-plant-species']), [
            'twin-plant-species-high-overview', 'twin-plant-species-high-close',
            'twin-plant-species-low-overview', 'twin-plant-species-low-close'])
        driver = PRELUDE + r'''
location.pathname='/house/twin';
{const check=eval('('+input.check+')');assert.equal(check({shot:'twin-plant-species'}).ready,false);}
const view={ready:true,stats:()=>({triangles:1}),
  plan:{buildings:[{id:'synth-house'}],site:{planting:[{id:'demo-species-base-oak',preset:'Oak Medium'}]}}};
window.__twin=view;document.body.append(new Element('canvas'));
const check=eval('('+input.check+')');assert.equal(check({shot:'twin-plant-species'}).ready,true);
const spec={shot:'twin-plant-species',final:true};assert.equal(check(spec).ready,false);
view.plan.site.planting.push({id:'demo-species-maple',preset:'Oak Medium',species:'plant-demo'});
assert.equal(check(spec).ready,false);
view.plantSpecies={'plant-demo':{id:'plant-demo',revision:1}};
assert.equal(check(spec).ready,true);
view.plan.site.planting.shift();assert.equal(check(spec).ready,false);
'''
        code, output = run_node(driver, {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE})
        self.assertEqual(code, 0, output)

    def test_online_model_demo_is_offline_and_has_eight_results(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        from PIL import Image
        import io
        self.assertIn('library-models-online', demo.OPT_IN_SHOTS)
        self.assertNotIn('library-models-online', demo.SHOTS)
        self.assertEqual(demo.SURFACE_LABELS['library-models-online'], 'online model library')
        rows = demo_seed.online_model_demo()
        self.assertEqual(len(rows), 8)
        self.assertEqual({r['source'] for r in rows}, {'sketchfab', 'polyhaven'})
        self.assertEqual(sum(r['triangles'] > 300000 for r in rows), 1)
        for i, row in enumerate(rows):
            self.assertTrue(row['name'].startswith('Demo '))
            with Image.open(io.BytesIO(demo_seed.online_model_thumbnail(i))) as picture:
                self.assertEqual(picture.size, (256, 192))

    def test_online_model_readiness_requires_results_and_saved_token(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        driver = PRELUDE + r'''
location.pathname='/house/library';
const tab=document.createElement('button');tab.dataset.libraryTab='models';tab.setAttribute('aria-selected','true');document.body.append(tab);
const online=document.createElement('details');online.dataset.modelsOnline='';document.body.append(online);
const panel=document.createElement('section');panel.dataset.onlineModels='';online.append(panel);
const check=eval('('+input.check+')');const spec={shot:'library-models-online',final:true};
assert.equal(check({shot:spec.shot}).ready,true,'initial wait permits opening the panel');
assert.equal(check(spec).ready,false);
online.open=true;panel.append(document.createTextNode('Heavy Token saved'));
for(let i=0;i<8;i++){const row=document.createElement('div');row.dataset.onlineResult=String(i);panel.append(row);}
assert.equal(check(spec).ready,true);
online.open=false;assert.equal(check(spec).ready,false);
'''
        code, output = run_node(driver, {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE})
        self.assertEqual(code, 0, output)

    def test_editor_light_preview_opt_in_and_eight_stills(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        self.assertIn('twin-editor-light-preview', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-editor-light-preview', demo.SHOTS)
        self.assertEqual(len(demo.EDITOR_LIGHT_PREVIEW_STILLS), 8)
        self.assertEqual(demo._still_names(['twin-editor-light-preview']), list(demo.EDITOR_LIGHT_PREVIEW_STILLS))
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-editor-light-preview'])
            self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], ['twin-editor-light-preview']])

    def test_sky_orbit_opt_in_three_stills_and_runs_after_shared_twin_shots(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        self.assertIn('twin-sky-orbit', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-sky-orbit', demo.SHOTS)
        self.assertEqual(demo._still_names(['twin-sky-orbit']), list(demo.SKY_ORBIT_STILLS))
        self.assertEqual(demo._still_names(['twin-first-person']), list(demo.FIRST_PERSON_STILLS))
        self.assertEqual(demo.FIRST_PERSON_STILLS[:2], ('twin-first-person-overview', 'twin-first-person'))
        order = []
        save = Mock(side_effect=lambda page, name, *a, **k: order.append(name))
        goto = Mock(side_effect=lambda page, name, path: order.append('goto ' + name))
        sky = Mock(side_effect=lambda *a: order.append('sky orbit'))
        with patch.object(demo, '_capture_sky_orbit', sky), patch.object(demo, '_assert_surface'):
            demo._capture_twin_daylight(Mock(), ['twin-gutters', 'twin-sky-orbit', 'twin-eave-streams'],
                                        save, goto, 'unused', datetime(2026, 12, 10, 9))
        self.assertEqual(order, ['goto twin-gutters', 'twin-gutters', 'twin-eave-streams', 'sky orbit'])
        # Alone, the shared page is never opened; the sky orbit loads its own high-tier page.
        order.clear()
        page = Mock()
        with patch.object(demo, '_sky_orbit_log'):
            demo._capture_sky_orbit(page, save, goto, 'unused')
        self.assertEqual(goto.call_args_list[-2].args[2], 'house/twin?tier=high&test=1&panel=true&kiosk=true')
        self.assertEqual(order[0], 'goto twin-sky-orbit')
        self.assertEqual([name for name in order if not name.startswith('goto')], list(demo.SKY_ORBIT_STILLS))

    def test_sky_orbit_readiness_needs_the_demo_twin(self):
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r"""
location.pathname='/house/twin';
let triangles=1;
window.__twin={ready:true,plan:{buildings:[{id:'synth-house'}]},stats:()=>({triangles})};
document.body.append(document.createElement('canvas'));
const check=eval('('+input.check+')');
for (const shot of ['twin-sky-orbit','twin-sky-orbit-ground','twin-sky-orbit-lookup']) assert.equal(check({shot}).ready,true,shot);
triangles=0;assert.equal(check({shot:'twin-sky-orbit'}).ready,false,'an empty twin is not ready');triangles=1;
window.__twin.plan.buildings=[{id:'real-house'}];assert.equal(check({shot:'twin-sky-orbit'}).ready,false,'only the demo house');
""", {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE})
        self.assertEqual(code, 0, output)

    def test_editor_light_preview_seed_isolated_shapes(self):
        code = r'''
from tools.demo_capture import isolated_data
from tools import demo_seed as seed
try: seed.seed_editor_light_preview()
except RuntimeError: pass
else: raise AssertionError('preview seed accepted non-demo storage')
with isolated_data():
    seed.seed(); seed.seed_editor_light_preview()
    from services import twin_store, twin_fixtures
    plan = twin_store.current_model()
    fixtures = plan['light_fixtures'][seed.DEMO_LAMP_ENTITY]
    assert [f['shape'] for f in fixtures] == ['point', 'spot', 'line', 'area']
    assert len(fixtures[2]['path']) == 3
    assert all(twin_fixtures.validate(f) for f in fixtures)
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_tv_glow_opt_in_and_twenty_state_stills(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        self.assertIn('twin-tv-glow', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-tv-glow', demo.SHOTS)
        self.assertEqual(len(demo.TV_GLOW_STILLS), 20)
        self.assertEqual(demo._still_names(['twin-tv-glow']), list(demo.TV_GLOW_STILLS))
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-tv-glow'])
            self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], ['twin-tv-glow']])

    def test_tv_glow_seed_textured_model_and_isolation(self):
        code = r'''
import base64, io, json, struct, os, sys
from tools.demo_capture import isolated_data
from tools import demo_seed as seed
from PIL import Image
payload=seed.demo_tv_glb()
assert payload[:4]==b'glTF' and struct.unpack_from('<I',payload,8)[0]==len(payload)
size=struct.unpack_from('<I',payload,12)[0]
doc=json.loads(payload[20:20+size])
assert [m['name'] for m in doc['materials']]==['Body','Screen']
assert doc['materials'][1]['pbrMetallicRoughness']['baseColorTexture']=={'index':0}
assert 'TEXCOORD_0' in doc['meshes'][0]['primitives'][1]['attributes']
image=Image.open(io.BytesIO(base64.b64decode(doc['images'][0]['uri'].split(',')[1])))
assert image.size==(256,144) and len(set(image.getdata()))>=8
os.environ.pop('CHAUFFEUR_DATA_DIR',None)
try:seed.seed_tv_glow()
except RuntimeError:pass
else:raise AssertionError('TV seed accepted non-demo storage')
with isolated_data():
    seed.seed();seed.seed_tv_glow()
    from services import twin_store,twin_model_records,twin_fixtures
    plan=twin_store.current_model()
    f=plan['light_fixtures'][seed.DEMO_LAMP_ENTITY][0]
    assert f['id']==seed.DEMO_TV_FIXTURE_ID and f['shape']=='model'
    record=twin_model_records.get(f['model'])
    assert record['anchors'][0]['shape']=='area' and record['anchors'][0]['glow_part']=='Screen'
    assert record['anchors'][0]['dir']==[0,0,1]
    assert {p['key'] for p in record['parts']}=={'Body','Screen'}
    notes=[];twin_fixtures.normalize(plan,notes);assert not notes,notes
print('invented TV image, GLB, area anchor, part stamp and isolated seed passed')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_light_on_model_opt_in_stills_and_sidecar(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        shot = 'twin-light-on-model'
        self.assertIn(shot, demo.OPT_IN_SHOTS)
        self.assertNotIn(shot, demo.SHOTS)
        self.assertEqual(demo._still_names([shot]), list(demo.LIGHT_ON_MODEL_STILLS))
        self.assertEqual(demo.LIGHT_ON_MODEL_STILLS, (shot, shot + '-close', shot + '-moved'))
        self.assertTrue(all(name in demo.SURFACE_LABELS for name in demo.LIGHT_ON_MODEL_STILLS))
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', shot])
            self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], [shot]])
        with tempfile.TemporaryDirectory() as stage_dir, tempfile.TemporaryDirectory() as out_dir:
            stage, out = Path(stage_dir), Path(out_dir)
            for name in demo.LIGHT_ON_MODEL_STILLS:
                (stage / (name + '.png')).write_bytes(name.encode())
            sidecar = shot + '-moved.json'
            (stage / sidecar).write_text('{"error_ft": 0}', encoding='utf-8')
            (out / 'unrequested.json').write_text('{}', encoding='utf-8')
            demo._publish_stills(stage, out, [shot])
            self.assertEqual((out / sidecar).read_text(), '{"error_ft": 0}')
            self.assertTrue(all((out / (name + '.png')).exists() for name in demo.LIGHT_ON_MODEL_STILLS))
            demo._clear_shots(out, [shot])
            self.assertEqual([p.name for p in out.iterdir()], ['unrequested.json'])

    def test_light_on_model_seed_and_rigid_host_move(self):
        code = r'''
import copy, math, os, pathlib, sys, tempfile
from unittest.mock import patch
from tools import demo_capture as demo, demo_seed as seed
os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed.seed_light_on_model()
except RuntimeError:
    pass
else:
    raise AssertionError('missing demo storage accepted')
with tempfile.TemporaryDirectory(prefix='normal_data_') as directory:
    os.environ['CHAUFFEUR_DATA_DIR'] = directory
    try:
        seed.seed_light_on_model()
    except RuntimeError:
        pass
    else:
        raise AssertionError('non-demo storage accepted')
    assert not list(pathlib.Path(directory).iterdir())
assert 'services.storage' not in sys.modules
with demo.isolated_data() as directory:
    seed.seed()
    from services import storage, twin_store, twin_fixtures as tf, twin_edit, twin_imports, twin_library
    for module, field in ((storage, 'DB_PATH'), (twin_store, 'DATA_DIR')):
        with patch.object(module, field, str(pathlib.Path(directory).parent / 'outside')), \
             patch.object(twin_imports, 'create') as create:
            try:
                seed.seed_light_on_model()
            except RuntimeError:
                pass
            else:
                raise AssertionError('outside service path accepted')
            create.assert_not_called()
    with patch.object(twin_library, '_urlopen', side_effect=AssertionError('invented assets must not download')):
        seed.seed_light_on_model()
    model = twin_store.current_model()
    plan = twin_store.current()
    rows = model['light_fixtures'][seed.DEMO_LAMP_ENTITY]
    assert [f['shape'] for f in rows] == ['spot', 'point']
    assert all(tf.validate(f)['anchor'] == f['anchor'] for f in rows)
    assert not any(f.get('orphaned') for f in rows)
    notes = []
    tf.normalize(copy.deepcopy(plan), notes)
    assert not notes, notes
    for f in rows:
        frame = tf._anchor_frame(model, f['anchor']['host'])
        assert frame is not None
        surface = tf._anchor_transform(f['anchor']['local'], frame[1])
        assert math.dist(surface, f['at']) < 1e-7
    spot, point = rows
    assert spot['anchor']['host'] == dict(kind='furniture', id=seed.DEMO_MODEL_YARD_ID)
    assert point['anchor']['host'] == dict(kind='item', id=seed.DEMO_MODEL_ITEM_ID, building='synth-house', frame='piece')
    assert abs(spot['anchor']['local'][2] - (.93 / .3048 + 1/12)) < 1e-6
    assert abs(point['anchor']['local'][2] - (.45 / .3048 + 1/12)) < 1e-6
    assert spot['aim'][2] == 0 and spot['at'][2] > 0
    house = next(b for b in model['buildings'] if b['id'] == 'synth-house')
    item = next(p for p in house['items'] if p['id'] == seed.DEMO_MODEL_ITEM_ID)
    assert item['level'] == 'L1' and item['host']['floor'] == 'rm1'
    assert twin_imports.get(item['asset'])
    yard = next(p for p in model['site']['furniture'] if p['id'] == seed.DEMO_MODEL_YARD_ID)
    assert yard['at'] == seed.DEMO_MODEL_YARD_AT and twin_imports.get(yard['asset'])
    assert seed.visible_strings([yard, item]) <= seed.INVENTED_TEXT
    before = copy.deepcopy(model)
    yard['at'] = [yard['at'][i] + seed.DEMO_MODEL_MOVE_BY[i] for i in (0, 1)]
    yard['rotation'] = seed.DEMO_MODEL_TURN_DEG
    tf.follow_host_moves(before, model)
    expected = demo.light_on_model_expected(before['light_fixtures'][seed.DEMO_LAMP_ENTITY][0]['at'])
    moved = model['light_fixtures'][seed.DEMO_LAMP_ENTITY][0]
    assert math.dist(moved['at'], expected) < 1e-7, (moved['at'], expected)
    # A noncentral emitter must visibly orbit as well as translate.
    translated = [before['light_fixtures'][seed.DEMO_LAMP_ENTITY][0]['at'][i] + (4 if i == 0 else 0) for i in range(3)]
    assert math.dist(expected, translated) > 1
    old_aim = before['light_fixtures'][seed.DEMO_LAMP_ENTITY][0]['aim']
    assert math.dist(moved['aim'], demo.light_on_model_expected(old_aim)) < 1e-7
    assert model['light_fixtures'][seed.DEMO_LAMP_ENTITY][1] == before['light_fixtures'][seed.DEMO_LAMP_ENTITY][1]
    assert moved['anchor'] == before['light_fixtures'][seed.DEMO_LAMP_ENTITY][0]['anchor']
    # The exact op sent by the shot also runs through the API's storage boundary.
    saved = twin_edit.save(demo.light_on_model_move_op(), 'avery')
    actual = saved['model']['light_fixtures'][seed.DEMO_LAMP_ENTITY][0]
    assert math.dist(actual['at'], expected) < 1e-7
    assert not actual.get('orphaned')
print('model surface seed, demo guards and real edit boundary passed')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_light_on_model_capture_bakes_moves_measures_and_restores(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed as seed
        import house_editor_model_harness as harness
        fake = types.SimpleNamespace(states={eid: {'state': 'off'} for eid in (seed.DEMO_LAMP_ENTITY, 'light.demo_moonbeam')})
        data = dict(_fake=fake)
        before = [15.2, -13.1, 3.2]
        after = demo.light_on_model_expected(before)
        editor, viewer, context, browser, served = Mock(), Mock(), Mock(), Mock(), Mock()
        context.new_page.side_effect = [editor, viewer, editor, viewer]
        browser.new_context.return_value = nullcontext(context)
        positions = iter([before, after])
        viewer.evaluate.side_effect = lambda source, arg=None: next(positions) if source == demo.LIGHT_ON_MODEL_POSITION else None
        trace = Mock()
        trace.attach_mock(editor.evaluate, 'edit')
        trace.attach_mock(editor.get_by_role.return_value.click, 'bake')
        with tempfile.TemporaryDirectory() as directory, patch.object(demo, 'prepare'), \
             patch.object(demo, 'navigate'), patch.object(harness, 'open_editor') as open_editor, \
             patch.object(demo, '_save_still') as save:
            demo._capture_light_on_model(served, data, 'PLANTED_DEMO_TOKEN', Path(directory), browser)
            sidecar = json.loads((Path(directory) / 'twin-light-on-model-moved.json').read_text())
        self.assertEqual([c.args[1] for c in save.call_args_list], list(demo.LIGHT_ON_MODEL_STILLS))
        self.assertEqual([c[0] for c in trace.mock_calls], ['bake', 'edit', 'bake'])
        self.assertEqual(open_editor.call_count, 3)
        self.assertEqual(editor.evaluate.call_args.args, (demo.LIGHT_ON_MODEL_EDIT,
                         dict(op=demo.light_on_model_move_op(), token='PLANTED_DEMO_TOKEN')))
        self.assertEqual(sidecar['before'], before)
        self.assertEqual(sidecar['after'], after)
        self.assertEqual(sidecar['expected'], after)
        self.assertEqual(sidecar['error_ft'], 0)
        self.assertNotIn('PLANTED_DEMO_TOKEN', json.dumps(sidecar))
        self.assertTrue(all(state['state'] == 'off' for state in fake.states.values()))
        # Failed following is a failed shot, and its fake HA state is still restored.
        context.new_page.side_effect = [editor, viewer, editor, viewer]
        positions = iter([before, before])
        with tempfile.TemporaryDirectory() as directory, patch.object(demo, 'prepare'), \
             patch.object(demo, 'navigate'), patch.object(harness, 'open_editor'), patch.object(demo, '_save_still'):
            with self.assertRaisesRegex(RuntimeError, 'did not follow'):
                demo._capture_light_on_model(served, data, 'PLANTED_DEMO_TOKEN', Path(directory), browser)
            self.assertFalse((Path(directory) / 'twin-light-on-model-moved.json').exists())
        self.assertTrue(all(state['state'] == 'off' for state in fake.states.values()))

    def test_light_on_model_browser_scripts_without_browser(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        driver = PRELUDE + r'''
location.pathname = '/house/twin'; location.href = file('house/twin');
window.chfBase = file('');
document.body.append(document.createElement('canvas'));
const yard = {id:'demo-light-yard-bench', at:[14,-14], rotation:0};
const table = {id:'demo-light-house-table'};
const spot = {id:'spot', shape:'spot', ref:'absolute', at:[15,-13,3], aim:[15,-9,0],
  anchor:{host:{kind:'furniture',id:yard.id},local:[1,1,3]}};
const point = {id:'point', shape:'point', ref:'absolute', at:[13,12,2],
  anchor:{host:{kind:'item',id:table.id,building:'synth-house',frame:'piece'},local:[0,0,2]}};
window.__twin = {ready:true, stats:()=>({triangles:100}), state:{time:'night'},
  bake:{fresh:()=>['light.demo_floor_lamp'],models:{stats:()=>({bricks:2})}},
  plan:{buildings:[{id:'synth-house',items:[table]}],site:{furniture:[yard]},
    light_fixtures:{'light.demo_floor_lamp':[spot,point]}}};
const check = new Function('return (' + input.guard + ')')();
for (const shot of input.stills) {
  yard.at = shot.endsWith('-moved') ? [18,-14] : [14,-14];
  yard.rotation = shot.endsWith('-moved') ? 90 : 0;
  assert.equal(check({shot,final:true}).ready,true,shot);
  window.__twin.bake.fresh=()=>[];
  assert.equal(check({shot,final:true}).ready,false,'stale bake rejected');
  window.__twin.bake.fresh=()=>['light.demo_floor_lamp'];
  window.__twin.bake.models.stats=()=>({bricks:0});
  assert.equal(check({shot,final:true}).ready,false,'missing model lighting rejected');
  window.__twin.bake.models.stats=()=>({bricks:2});
  window.__twin.state.time='day';
  assert.equal(check({shot,final:true}).ready,false,'day rejected');
  window.__twin.state.time='night';
  window.__twin.plan.buildings[0].items=[];
  assert.equal(check({shot,final:true}).ready,false,'missing house item rejected');
  window.__twin.plan.buildings[0].items=[table];
  const anchor=spot.anchor;delete spot.anchor;
  assert.equal(check({shot,final:true}).ready,false,'detached light rejected');spot.anchor=anchor;
  if (shot.endsWith('-moved')) {
    yard.rotation=0;
    assert.equal(check({shot,final:true}).ready,false,'unturned host rejected');yard.rotation=90;
    yard.at=[14,-14];
    assert.equal(check({shot,final:true}).ready,false,'unmoved host rejected');
  }
}
const position = new Function('return (' + input.position + ')')();
assert.deepEqual(await position({entity:'light.demo_floor_lamp',id:'spot'}),[15,-13,3]);
// A floor-referenced measurement must go through the real resolver.
window.__twin.plan.buildings[0].base=2;
window.__twin.plan.buildings[0].levels=[{id:'L1',elevation:4}];
spot.ref='floor';spot.building='synth-house';spot.level='L1';spot.offset_ft=.5;
assert.deepEqual(await position({entity:'light.demo_floor_lamp',id:'spot'}),[15,-13,9.5]);
const anchor=spot.anchor;delete spot.anchor;
await assert.rejects(position({entity:'light.demo_floor_lamp',id:'spot'}),/anchor is missing/);spot.anchor=anchor;
const edit = new Function('return (' + input.edit + ')')();
let request;
globalThis.fetch = async (url, options) => {request={url,options};return {ok:true,json:async()=>({round:42})};};
assert.equal(await edit({op:input.op,token:'PLANTED_DEMO_TOKEN'}),42);
assert.equal(request.url,file('api/house/editor/op'));
assert.deepEqual(JSON.parse(request.options.body).op,input.op);
assert.equal(request.options.headers['x-member-token'],'PLANTED_DEMO_TOKEN');
assert.equal(request.options.method,'POST');
globalThis.fetch = async () => ({ok:false,status:400});
await assert.rejects(edit({op:input.op,token:'PLANTED_DEMO_TOKEN'}),/HTTP 400/);
console.log('model light readiness, lot resolver and real API request scripts passed');
'''
        code, output = run_node(driver, dict(root=ROOT.as_posix(), guard=demo.SURFACE_STATE,
            stills=demo.LIGHT_ON_MODEL_STILLS, position=demo.LIGHT_ON_MODEL_POSITION,
            edit=demo.LIGHT_ON_MODEL_EDIT, op=demo.light_on_model_move_op()))
        self.assertEqual(code, 0, output)

    def test_all_shots_have_surface_labels(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        missing = sorted(set(demo.SHOTS + demo.OPT_IN_SHOTS) - demo.SURFACE_LABELS.keys())
        # Pre-existing omission is reported for the owner; this fix brief
        # explicitly excludes repairing labels for unrelated shots.
        known_missing = {'twin-shade-match'}
        self.assertEqual(sorted(set(missing) - known_missing), [],
                         'Shots missing surface labels: ' + ', '.join(missing))
        self.assertIn('library-anchor-rotation', demo.SURFACE_LABELS)

    def test_waiting_shots_seed_and_capture_contract(self):
        code = r'''
from tools.demo_capture import isolated_data
from tools.demo_seed import seed, seed_argyle_waiting
with isolated_data():
    seed()
    from services import boards, storage
    waiting = seed_argyle_waiting('argyle-home-mission-ask')
    ask = waiting['situations'][0]['mission_ask']
    assert ask['goal'] == 'Demo dinner out' and ask['ask'] == 'plan'
    assert ask['options'][0]['verb'] == 'approve_plan'
    ready = seed_argyle_waiting('argyle-home-board-ready')
    target = ready['ready_boards'][0]
    board = boards.get(target['board_id'])
    assert board['title'] == 'Demo dinner out'
    assert boards.can_see(board, storage.get_member('avery'))
    assert len(board['options']) == 2 and board['search_finished_at'] > 0
print('waiting shots seeded')
'''
        r = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                           text=True, capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout+r.stderr)
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed
        shots = ('argyle-home-mission-ask', 'argyle-home-board-ready')
        for shot in shots:
            self.assertIn(shot, demo.OPT_IN_SHOTS)
            self.assertEqual(demo._still_names([shot]), [shot])
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
            panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock(),
            argyle_home_meal=demo_seed.household()['argyle_home_meal'],
            argyle_waiting={s: {'situations':[], 'ready_boards':[]} for s in shots})
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(demo, '_wait_surface'), patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), list(shots))
        self.assertEqual([call.args[1] for call in save.call_args_list], list(shots))

    def test_project_board_card_shot_uses_explicit_seed_ids(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture, demo_seed
        with patch.object(demo_seed, 'seed_board', return_value={'project_id': 'demo-project', 'board_id': 'demo-board'}):
            self.assertEqual(demo_seed.seed_argyle_project_card(), {'card': 'projects', 'params': {
                'project_id': 'demo-project', 'board_id': 'demo-board'}})
        self.assertIn('argyle-home-project-board', demo_capture.ALL_SHOTS)
        self.assertIn('argyle-home-project-board', demo_capture.SURFACE_LABELS)

    def test_rich_parts_seed_and_art_under_isolation(self):
        sys.path.insert(0, str(ROOT))
        from tools.demo_isolation import IsolationGuard
        with tempfile.TemporaryDirectory(prefix='chauffeur_demo_rich_') as scratch:
            data, stage = Path(scratch) / 'data', Path(scratch) / 'stage'
            data.mkdir()
            stage.mkdir()
            guard = IsolationGuard(data, stage)
            sys.addaudithook(guard.audit)
            try:
                with patch.object(sys, 'dont_write_bytecode', True):
                    from tools.demo_seed import argyle_rich_parts_demo
                    samples = argyle_rich_parts_demo()
                    from tools.demo_rich_art import rich_part_art
                    for name in ('map.svg', 'dish.svg', 'board.svg', 'avatar.svg'):
                        self.assertTrue(rich_part_art(name).startswith('<svg '))
                    self.assertEqual(len(samples), 7)
                    self.assertFalse(guard.blocked)
            finally:
                guard.active = False

    def test_rich_part_stills_use_fake_records_and_local_assets(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        from tools.demo_rich_art import rich_part_art
        samples = demo_seed.argyle_rich_parts_demo()
        self.assertTrue(demo_seed.visible_strings(samples) <= demo_seed.INVENTED_TEXT)
        self.assertEqual(set(samples), set(demo.RICH_PART_SHOTS))
        self.assertEqual(samples['argyle-rich-map-204']['map_status'], 204)
        self.assertNotEqual(samples['argyle-rich-map']['card']['parts'][0]['data']['map_url'],
                            samples['argyle-rich-map-204']['card']['parts'][0]['data']['map_url'])
        self.assertIsNone(samples['argyle-rich-dish-empty']['card']['parts'][0]['data']['image_url'])
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock(),
                    argyle_home_meal=demo_seed.household()['argyle_home_meal'], argyle_rich_parts=samples)
        desktop, base_page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        pages = {name: Mock() for name in samples}
        base_page.context = context
        for rich_page in pages.values():
            rich_page.context = context
        context.new_page.side_effect = [base_page, *pages.values()]
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(demo, '_wait_surface'), patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), list(samples))
        self.assertEqual([call.args[1] for call in save.call_args_list], list(samples))
        self.assertEqual(context.new_page.call_count, 1 + len(samples))
        self.assertEqual(context.route.call_count, 1, 'shared phone restriction installed once')
        self.assertEqual(context.route_web_socket.call_count, 1)
        self.assertEqual([call.args[0] for call in save.call_args_list], list(pages.values()))
        for name in samples:
            self.assertIn(name, demo.ALL_SHOTS)
            self.assertIn(name, demo.SURFACE_LABELS)
            pages[name].close.assert_called_once_with()
            map_handlers = [call.args[1] for call in pages[name].route.call_args_list
                            if call.args[0] == '**/api/argyle/route_map?*']
            self.assertEqual(len(map_handlers), 1)
            request = Mock()
            map_handlers[0](request)
            if samples[name].get('map_status') == 204:
                request.fulfill.assert_called_once_with(status=204, body='')
            else:
                request.fulfill.assert_called_once_with(
                    body=rich_part_art('map.svg'), content_type='image/svg+xml')
        asset_handler = next(call.args[1] for call in pages['argyle-rich-dish'].route.call_args_list
                             if call.args[0] == 'https://demo.invalid/rich/*')
        for name in ('dish.svg', 'board.svg', 'avatar.svg'):
            route = Mock()
            route.request.url = 'https://demo.invalid/rich/' + name
            asset_handler(route)
            route.fulfill.assert_called_once_with(
                body=rich_part_art(name), content_type='image/svg+xml')
        unknown = Mock()
        unknown.request.url = 'https://demo.invalid/rich/unknown.svg'
        asset_handler(unknown)
        unknown.abort.assert_called_once_with()
        unknown.fulfill.assert_not_called()
        # A failed still must release its page and all page-owned handlers too.
        failed_page = Mock()
        context.new_page.side_effect = [Mock(), failed_page]
        with patch.object(demo, '_wait_surface'), \
             patch.object(demo, '_save_still', side_effect=RuntimeError('demo capture failed')):
            with self.assertRaisesRegex(RuntimeError, 'demo capture failed'):
                demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['argyle-rich-map'])
        failed_page.close.assert_called_once_with()

    def test_phone_action_demo_uses_live_route_card_path(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        sample = demo_seed.argyle_phone_action_demo()
        self.assertTrue(demo_seed.visible_strings(sample) <= demo_seed.INVENTED_TEXT)
        self.assertEqual(sample['reply']['device_action']['kind'], 'route')
        card = sample['reply']['card']
        self.assertEqual(card['kind'], 'built_card')
        self.assertEqual(card['parts'][0]['type'], 'place')
        self.assertTrue(card['parts'][0]['data']['place_name'])
        self.assertFalse(card['parts'][0]['data'].get('directions'), 'Directions must come from device_action')
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock(),
                    argyle_home_meal=demo_seed.household()['argyle_home_meal'],
                    **{'argyle-phone-action': sample})
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(demo, '_wait_surface'), patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['argyle-phone-action'])
        handler = next(call.args[1] for call in page.route.call_args_list
                       if call.args[0] == '**/api/channels/demo-phone-dm/messages?*')
        request = Mock()
        handler(request)
        request.fulfill.assert_called_once_with(json=[sample['user'], sample['reply']])
        self.assertIn('(s) => PwaHome.ask(s.prompt)', [call.args[0] for call in page.evaluate.call_args_list])
        self.assertIn('PwaHome.pull()', [call.args[0] for call in page.evaluate.call_args_list])
        self.assertEqual(page.unroute.call_count, 4, 'phone-action routes removed after its shot')
        self.assertEqual([c.args[0] for c in page.unroute.call_args_list],
                         [c.args[0] for c in page.route.call_args_list if c.args[0] != '**/api/argyle/meal?*'])
        save.assert_called_once()

    def test_rich_part_static_preview_matches_demo_sources(self):
        sys.path.insert(0, str(ROOT))
        from tools.demo_seed import argyle_rich_parts_demo
        from tools.demo_rich_art import rich_part_art
        folder = ROOT / 'tests' / 'fixtures' / 'argyle_rich'
        self.assertEqual(json.loads((folder / 'cards.json').read_text(encoding='utf-8')),
                         argyle_rich_parts_demo())
        for name in ('map.svg', 'dish.svg', 'board.svg', 'avatar.svg'):
            self.assertEqual((folder / name).read_text(encoding='utf-8'), rich_part_art(name))

    def test_compact_drive_and_dinner_fixtures(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        import datetime as dt
        from tools import demo_seed, demo_capture
        data = demo_seed.household(dt.date(2026, 12, 8))
        schedule = data['schedule']
        layover = schedule['route_edges']['d0']['demo-0-0']
        self.assertEqual([leg['from'] for leg in layover['legs']], ['event', 'home'])
        self.assertEqual([leg['depart'] for leg in layover['legs']],
                         ['2026-12-08T10:00:00', '2026-12-08T16:43:00'])
        self.assertEqual(schedule['final_edges']['d0']['demo-0-2']['legs'][0]['from'], 'event')
        self.assertEqual(schedule['final_edges']['d0']['demo-0-2']['legs'][0]['to'], 'home')
        for shot, card in [('argyle-home-drives', 'plan_day'), ('argyle-home-dinner', 'meal')]:
            self.assertEqual(data['argyle_home_cards'][shot], {'card':card, 'params':{'date':'today'}})
            self.assertIn(shot, demo_capture.OPT_IN_SHOTS)
        self.assertTrue(data['argyle_home_meal']['planned'])
        self.assertTrue(demo_seed.visible_strings(data) <= demo_seed.INVENTED_TEXT)

    def test_argyle_home_multi_shot_uses_one_context_then_disables(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock(),
                    argyle_home_cards=demo_seed.household()['argyle_home_cards'],
                    argyle_home_meal=demo_seed.household()['argyle_home_meal'])
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        events, locators = [], {}
        page.locator.side_effect = lambda selector: locators.setdefault(selector, Mock())
        toggle = page.locator('#pwa-profile [data-feature="argyle-home"]')
        toggle.click.side_effect = lambda: events.append('toggle')
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        shots = ['argyle-home', 'argyle-home-day', 'argyle-home-chores', 'argyle-home-drives', 'argyle-home-dinner', 'plan']
        with patch.object(demo, '_wait_surface'), patch.object(demo, '_save_still') as save:
            save.side_effect = lambda page, name, *args, **kwargs: events.append(name)
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), shots)
        self.assertEqual(desktop.context.browser.new_context.call_count, 1)
        self.assertEqual([call.args[1] for call in save.call_args_list], shots)
        self.assertEqual(toggle.click.call_count, 2)
        self.assertEqual(events, ['toggle', *shots[:-1], 'toggle', 'plan'])

    def test_argyle_home_catalog_shots_use_synthetic_card_params(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture, demo_seed
        cards = demo_seed.household()['argyle_home_cards']
        self.assertEqual(cards['argyle-home-day'], {'card':'day', 'params':{'date':'today'}})
        self.assertEqual(cards['argyle-home-family-day'], {'card':'day', 'params':{'date':'today', 'scope':'family'}})
        self.assertEqual(cards['argyle-home-chores'], {'card':'chores', 'params':{'segment':'available'}})
        for name in cards:
            self.assertIn(name, demo_capture.OPT_IN_SHOTS)
            self.assertIn(name, demo_capture.SURFACE_LABELS)
            self.assertEqual(demo_capture._still_names([name]), [name])

    def test_fun_demo_seed_and_shots(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        import datetime as dt
        from tools import demo_seed, demo_capture
        data = demo_seed.household(dt.date(2026, 12, 8))
        self.assertEqual(data['argyle_home_cards']['argyle-home-fun'],
                         {'card': 'fun', 'params': {'batch': 'demo-batch'}})
        fun = data['fun']
        self.assertEqual([i['kind'] for i in fun['ideas']], ['home', 'nearby', 'bigger'])
        self.assertTrue(fun['ideas'][1]['place'] and fun['ideas'][1]['place']['distance'] and fun['ideas'][1]['check'])
        self.assertTrue(fun['ideas'][2]['source'] and fun['ideas'][2]['source']['url'])
        self.assertEqual(len(fun['saved']), 2)
        self.assertEqual(len(fun['planned']), 1)
        self.assertTrue(demo_seed.visible_strings(data) <= demo_seed.INVENTED_TEXT)
        for shot in ('argyle-home-fun', 'argyle-fun-screen'):
            self.assertIn(shot, demo_capture.OPT_IN_SHOTS)
            self.assertIn(shot, demo_capture.SURFACE_LABELS)
            self.assertEqual(demo_capture._still_names([shot]), [shot])

    def test_week_card_demo_has_populated_days_and_a_quiet_run(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        import datetime as dt
        from tools import demo_capture, demo_seed
        today = dt.date(2026, 12, 9)
        data = demo_seed.household(today)
        self.assertEqual(data['argyle_home_cards']['argyle-home-week'],
                         {'card': 'day', 'params': {'date': 'today', 'through': '2026-12-15'}})
        self.assertEqual(data['argyle_home_cards']['argyle-home-family-week'],
                         {'card': 'day', 'params': {'date': 'today', 'through': '2026-12-15', 'scope': 'family'}})
        occupied = {event['start'][:10] for event in data['schedule']['events']}
        self.assertGreaterEqual(len(occupied), 3)
        self.assertNotIn(str(today + dt.timedelta(days=3)), occupied)
        self.assertNotIn(str(today + dt.timedelta(days=4)), occupied)
        self.assertIn('argyle-home-week', demo_capture.OPT_IN_SHOTS)
        self.assertIn('argyle-home-week', demo_capture.SURFACE_LABELS)
        self.assertIn('.ah-summary-days .ah-days-block', demo_capture.SURFACE_STATE)

    def test_argyle_home_built_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        sample = demo_seed.argyle_home_built_demo()
        self.assertTrue(demo_seed.visible_strings(sample) <= demo_seed.INVENTED_TEXT)
        part_types = [p['type'] for p in sample['card']['parts']]
        self.assertEqual(part_types, ['number', 'facts', 'list', 'times'])
        list_part = sample['card']['parts'][2]
        self.assertTrue(any('ref' in it for it in list_part['items']))
        self.assertEqual(sample['kept']['kind'], 'built_card')
        self.assertIn('argyle_home_built', demo.OPT_IN_SHOTS)
        self.assertIn('argyle_home_built', demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['argyle_home_built']), ['argyle_home_built'])
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock(),
                    argyle_home_built=sample)
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(demo, '_wait_surface'), patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['argyle_home_built'])
        self.assertEqual([call.args[1] for call in save.call_args_list], ['argyle_home_built'])
        self.assertTrue(any('showBuiltCard' in str(call.args[0]) and call.args[1:] == (sample,)
                            for call in page.evaluate.call_args_list))

    def test_argyle_home_offer_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        sample = demo_seed.seed_argyle_home_offer()
        self.assertTrue(demo_seed.visible_strings(sample) <= demo_seed.INVENTED_TEXT)
        self.assertEqual(sample['card'], 'day')
        self.assertEqual(sample['offer']['label'], 'Ask Jordan to cover it?')
        self.assertTrue(sample['message_id'])
        self.assertIn('argyle_home_offer', demo.OPT_IN_SHOTS)
        self.assertIn('argyle_home_offer', demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['argyle_home_offer']), ['argyle_home_offer'])
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock(),
                    argyle_home_offer=sample)
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(demo, '_wait_surface'), patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['argyle_home_offer'])
        self.assertEqual([call.args[1] for call in save.call_args_list], ['argyle_home_offer'])
        self.assertTrue(any('showCard' in str(call.args[0]) and call.args[1:] == (sample,)
                            for call in page.evaluate.call_args_list))

    def test_slow_frame_guard_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import house_editor_model_harness as harness
        sample = demo_seed.seed_slow_frame_guard()
        self.assertEqual(sample['grass']['drawnNow'], 2100000)
        self.assertEqual(sample['stats']['triangles'], 3400000)
        self.assertIn('twin-slow-frame-guard', demo.OPT_IN_SHOTS)
        self.assertIn('twin-slow-frame-guard', demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['twin-slow-frame-guard']), ['twin-slow-frame-guard'])
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock(), slow_frame_guard=sample)
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(harness, 'open_editor'), patch.object(demo, '_wait_surface'), \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['twin-slow-frame-guard'])
        self.assertTrue(any('mountSlowFrameGuard' in str(call.args[0]) and call.args[1:] == (sample,)
                            for call in page.evaluate.call_args_list))
        self.assertEqual([call.args[1] for call in save.call_args_list], ['twin-slow-frame-guard'])

    def test_ortho_views_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture
        from services import twin_store
        from services.twin_model_bridge import flatten
        with patch.object(demo_seed, '_require_demo_storage'), patch.object(twin_store, 'update_model') as update:
            demo_seed.seed_ortho_views()
            plan = flatten(update.call_args.args[0](None))
        self.assertEqual(plan['buildings'][0]['id'], 'synth-house')
        self.assertIn('twin-ortho-views', demo_capture.OPT_IN_SHOTS)
        self.assertIn('twin-ortho-views', demo_capture.SURFACE_LABELS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo_capture, '_capture_staged') as worker:
            demo_capture.capture(out, ['twin-overview', 'twin-ortho-views'])
            self.assertEqual([call.args[1] for call in worker.call_args_list],
                             [['twin-overview'], ['twin-ortho-views']])

    def test_scene_search_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import house_editor_model_harness as harness
        self.assertIn('twin-scene-search', demo.OPT_IN_SHOTS)
        self.assertIn('twin-scene-search', demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['twin-scene-search']), ['twin-scene-search'])
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(harness, 'open_editor'), patch.object(demo, '_wait_surface'), \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['twin-scene-search'])
        page.locator.assert_any_call('#dock-tab-scene')
        page.locator.assert_any_call('#scene-search-input')
        page.locator.return_value.fill.assert_any_call('post', timeout=demo.READY_TIMEOUT)
        self.assertEqual([call.args[1] for call in save.call_args_list], ['twin-scene-search'])
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r"""
location.pathname='/house/editor';
window.__twin={ready:true,plan:{buildings:[{id:'synth-house'}]},stats:()=>({triangles:1})};window.__editor={ready:true};
const canvas=document.createElement('canvas'),field=document.createElement('input'),all=document.createElement('button'),tree=document.createElement('div');
field.id='scene-search-input';field.value='post';all.id='scene-search-all';tree.id='scene-tree';document.body.append(canvas,field,all,tree);
const pane=document.createElement('section'),bar=document.createElement('div');pane.id='dock-pane-scene';bar.id='scene-search';document.body.append(pane);pane.append(bar,tree);
let paneBottom=260,barBottom=100;
pane.getBoundingClientRect=()=>({top:60,bottom:paneBottom});bar.getBoundingClientRect=()=>({top:60,bottom:barBottom});
tree.getBoundingClientRect=()=>({top:100,bottom:260,left:0,right:300});
let rowTop=180;
for(let i=0;i<2;i++){const row=document.createElement('div');row.dataset.sceneId='post'+i;
 row.getBoundingClientRect=()=>({top:rowTop,bottom:rowTop+36,left:0,right:300});tree.append(row);}
const check=eval('('+input.check+')'),ready=()=>check({shot:'twin-scene-search',final:true}).ready;
assert.equal(ready(),true);
rowTop=280;assert.equal(ready(),false,'mounted matches below the tree viewport are not ready');rowTop=180;
paneBottom=170;assert.equal(ready(),false,'outer pane can clip a tree match');paneBottom=260;
barBottom=220;assert.equal(ready(),false,'sticky search can cover a tree match');barBottom=100;
all.hidden=true;assert.equal(ready(),false);all.hidden=false;
field.value='';assert.equal(ready(),false);field.value='post';
tree.children[0].dataset.sceneContext='';assert.equal(ready(),false);delete tree.children[0].dataset.sceneContext;
window.__editor.ready=false;assert.equal(ready(),false);
""", {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE})
        self.assertEqual(code, 0, output)

    def test_ortho_views_capture_menu_and_three_rendered_camera_stills(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import house_editor_model_harness as harness
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(harness, 'open_editor'), patch.object(demo, '_wait_surface'), \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['twin-ortho-views'])
        self.assertEqual([call.args[1] for call in save.call_args_list], list(demo.ORTHO_VIEW_STILLS))
        entries = [call for call in page.evaluate.call_args_list if 'const rendered = v.afterNextRender()' in str(call.args[0])]
        self.assertEqual([call.args[1] for call in entries], ['3d', 'top', 'left'])
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r"""
const menu=document.getElementById('editor-view-menu');menu.open=true;
let name='front',pending=null,renders=0;
window.__twin={setPerspective(){name=null;},setOrtho(value){name=value;},
  afterNextRender(){return new Promise(resolve=>pending=resolve);},
  render(){++renders;assert.equal(menu.open,false);assert.ok(pending);pending();pending=null;}};
const capture=eval('('+input.stage+')');
for(const next of ['3d','top','left']) {await capture(next);assert.equal(name,next==='3d'?null:next);}
assert.equal(renders,3);
""", {'root': ROOT.as_posix(), 'stage': entries[0].args[0]})
        self.assertEqual(code, 0, output)

    def test_ortho_views_publishes_and_clears_all_four_stills(self):
        from tools import demo_capture as demo
        names = ['twin-ortho-views', 'twin-ortho-views-3d', 'twin-ortho-views-top', 'twin-ortho-views-left']
        self.assertEqual(demo._still_names(['twin-ortho-views']), names)
        self.assertTrue(all(name in demo.SURFACE_LABELS for name in names))
        with tempfile.TemporaryDirectory() as staging, tempfile.TemporaryDirectory() as output:
            stage, out = Path(staging), Path(output)
            for name in names:
                (stage / (name + '.png')).write_bytes(name.encode())
            (out / 'other.png').write_bytes(b'keep')
            demo._publish_stills(stage, out, ['twin-ortho-views'])
            self.assertTrue(all((out / (name + '.png')).exists() for name in names))
            demo._clear_shots(out, ['twin-ortho-views'])
            self.assertFalse(any((out / (name + '.png')).exists() for name in names))
            self.assertEqual((out / 'other.png').read_bytes(), b'keep')

    def test_view_modes_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture
        from services import twin_store
        from services.twin_model_bridge import flatten
        with patch.object(demo_seed, '_require_demo_storage'), patch.object(twin_store, 'update_model') as update:
            demo_seed.seed_view_modes()
            plan = flatten(update.call_args.args[0](None))
        self.assertEqual(plan['buildings'][0]['id'], 'synth-house')
        self.assertIn('twin-view-modes', demo_capture.OPT_IN_SHOTS)
        self.assertEqual(demo_capture._still_names(['twin-view-modes']), list(demo_capture.VIEW_MODE_STILLS))
        self.assertTrue(all(name in demo_capture.SURFACE_LABELS for name in demo_capture.VIEW_MODE_STILLS))

    def test_gizmo_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture
        self.assertIn('twin-gizmo', demo_capture.OPT_IN_SHOTS)
        self.assertIn('twin-gizmo', demo_capture.SURFACE_LABELS)
        self.assertEqual(demo_capture._still_names(['twin-gizmo']), list(demo_capture.GIZMO_STILLS))
        self.assertTrue(all(name in demo_capture.SURFACE_LABELS for name in demo_capture.GIZMO_STILLS))
        with tempfile.TemporaryDirectory() as out, patch.object(demo_capture, '_capture_staged') as worker:
            demo_capture.capture(out, ['twin-overview', 'twin-gizmo'])
            self.assertEqual([call.args[1] for call in worker.call_args_list],
                             [['twin-overview'], ['twin-gizmo']])
        with tempfile.TemporaryDirectory() as staging, tempfile.TemporaryDirectory() as output:
            stage, out = Path(staging), Path(output)
            for name in demo_capture.GIZMO_STILLS:
                (stage / (name + '.png')).write_bytes(name.encode())
            (out / 'other.png').write_bytes(b'keep')
            demo_capture._publish_stills(stage, out, ['twin-gizmo'])
            self.assertTrue(all((out / (name + '.png')).exists() for name in demo_capture.GIZMO_STILLS))
            demo_capture._clear_shots(out, ['twin-gizmo'])
            self.assertFalse(any((out / (name + '.png')).exists() for name in demo_capture.GIZMO_STILLS))
            self.assertEqual((out / 'other.png').read_bytes(), b'keep')
        # A shot's measurement sidecar is published with it and cleared with it.
        with tempfile.TemporaryDirectory() as staging, tempfile.TemporaryDirectory() as output:
            stage, out = Path(staging), Path(output)
            for name in demo_capture.SHADE_MATCH_STILLS:
                (stage / (name + '.png')).write_bytes(name.encode())
            (stage / 'twin-shade-match.json').write_text('{"draws": 1}')
            demo_capture._publish_stills(stage, out, ['twin-shade-match'])
            self.assertEqual((out / 'twin-shade-match.json').read_text(), '{"draws": 1}')
            self.assertEqual(sorted(p.name for p in out.iterdir() if p.name.startswith('.')), [])
            demo_capture._clear_shots(out, ['twin-shade-match'])
            self.assertFalse((out / 'twin-shade-match.json').exists())
        import house_editor_model_harness as harness
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(harness, 'open_editor'), patch.object(demo_capture, '_wait_surface'), \
             patch.object(demo_capture, '_save_still') as save:
            demo_capture._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['twin-gizmo'])
        self.assertEqual([call.args[1] for call in save.call_args_list], list(demo_capture.GIZMO_STILLS))
        self.assertEqual(desktop.context.browser.new_context.call_args.kwargs['viewport'], dict(width=1280, height=800))
        from services import twin_fixtures, twin_imports, twin_store
        with patch.object(demo_seed, 'seed_lamp_models', return_value={'wall_sconce': 'm1'}), \
             patch.object(twin_imports, 'create', return_value={'id': 'import-bench'}), \
             patch.object(twin_store, 'update_model') as update:
            demo_seed.seed_gizmo()
            updated = update.call_args.args[0]({'light_fixtures': {}})
        area_list = updated['light_fixtures']['light.demo_moonbeam']
        self.assertEqual(len(area_list), 1)
        validated = twin_fixtures.validate(area_list[0])
        self.assertEqual(validated['id'], demo_seed.DEMO_AREA_FIXTURE_ID)
        self.assertEqual(validated['shape'], 'area')
        self.assertEqual(validated['facing'], 'down')
        self.assertEqual(updated['site']['furniture'][0]['id'], 'demo-yard-bench')
        self.assertEqual(updated['site']['furniture'][0]['asset'], 'import-bench')
        self.assertEqual(updated['site']['planting'][0]['id'], 'demo-yard-oak')
        self.assertGreater(updated['site']['planting'][0]['height'], 0)
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r"""
location.pathname='/house/editor';
const shell=document.createElement('main');shell.className='editor-shell';document.body.append(shell);
const canvas=document.createElement('canvas');shell.append(canvas);
for (const id of ['rail-move','rail-rotate','rail-scale','rail-space']) {
  const b=document.createElement('button');b.id=id;b.setAttribute('aria-pressed','false');shell.append(b);
}
let primary=null, gizmo=null, ortho=null, game=false, mask=(1<<0)|(1<<29);
const site={furniture:[{id:'demo-yard-bench',pitch:0,roll:0}],planting:[{id:'demo-yard-oak',pitch:0,roll:0}]};
window.__twin={ready:true,plan:{buildings:[{id:'synth-house'}],site},stats:()=>({triangles:1}),
  scene:{getObjectByName:n=>n==='editor-gizmo3d'?gizmo:null},
  orthoName:()=>ortho, gameView:()=>game, camera:{layers:{get mask(){return mask;}}}};
window.__editor={ready:true, selected:()=>primary};
window.__twinEditor={selectionStore:{primary:()=>primary}};
const check=eval('('+input.check+')'), ready=shot=>check({shot,final:true}).ready;
assert.equal(ready('twin-gizmo-overview'), true);
primary={pieceId:'synth-house'};gizmo={};document.getElementById('rail-move').setAttribute('aria-pressed','true');
assert.equal(ready('twin-gizmo-building-move'), true);
ortho='top';assert.equal(ready('twin-gizmo-top-move'), true);ortho=null;
game=true;mask=1<<0;shell.classList.add('editor-game-view');
assert.equal(ready('twin-gizmo-game'), true);
shell.classList.remove('editor-game-view');assert.equal(ready('twin-gizmo-game'), false);
game=false;mask=(1<<0)|(1<<29);
document.getElementById('rail-move').setAttribute('aria-pressed','false');
document.getElementById('rail-rotate').setAttribute('aria-pressed','true');
document.getElementById('rail-space').setAttribute('aria-pressed','true');
primary={pieceId:'fixture:7a1e8f24-6c3b-4d19-9a04-28b5e1c3f902'};
assert.equal(ready('twin-gizmo-lamp-rotate'), true);
primary={pieceId:'fixture:9b4d2e18-5f7a-4c31-8e62-14a9d7b2c305'};
assert.equal(ready('twin-gizmo-area-rotate'), true);
primary={pieceId:'demo-yard-bench'};
assert.equal(ready('twin-gizmo-yard-tilt-rotate'), true);
assert.equal(ready('twin-gizmo-yard-tilted'), false);
site.furniture[0].pitch=20;site.furniture[0].roll=-12;
assert.equal(ready('twin-gizmo-yard-tilted'), true);
document.getElementById('rail-rotate').setAttribute('aria-pressed','false');
document.getElementById('rail-scale').setAttribute('aria-pressed','true');
document.getElementById('rail-space').setAttribute('aria-pressed','false');
assert.equal(ready('twin-gizmo-yard-tilted-scale'), true);
site.furniture[0].pitch=0;
assert.equal(ready('twin-gizmo-yard-tilted-scale'), false);
site.furniture[0].pitch=20;
document.getElementById('rail-scale').setAttribute('aria-pressed','false');
document.getElementById('rail-rotate').setAttribute('aria-pressed','true');
primary={pieceId:'demo-yard-oak'};
assert.equal(ready('twin-gizmo-plant-tilted'), false);
site.planting[0].pitch=15;
assert.equal(ready('twin-gizmo-plant-tilted'), true);
primary={pieceId:'demo-sofa'};
assert.equal(ready('twin-gizmo-hosted-rotate'), true);
document.getElementById('rail-rotate').setAttribute('aria-pressed','false');
document.getElementById('rail-scale').setAttribute('aria-pressed','true');
assert.equal(ready('twin-gizmo-item-scale'), true);
primary=null;gizmo=null;
assert.equal(ready('twin-gizmo-tilt-overview'), true);
""", {'root': ROOT.as_posix(), 'check': demo_capture.SURFACE_STATE})
        self.assertEqual(code, 0, output)

    def test_room_fireplace_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services.twin_room_fireplaces import room_fireplace_frame
        model = demo_seed.room_fireplace_demo_model()
        b = model['buildings'][0]
        fp = b['fireplaces'][0]
        self.assertEqual(fp['fire'], {'on': True})
        self.assertEqual(fp['band_in'], 4)
        self.assertEqual(fp['mantel'], {'style': 'full'})
        self.assertIn('mantel', fp); self.assertIn('hearth', fp)
        self.assertEqual(room_fireplace_frame(b, fp)['room']['name'], 'Living')
        self.assertIn('twin-room-fireplace', demo.OPT_IN_SHOTS)
        self.assertIn('full mantel', demo.SURFACE_LABELS['twin-room-fireplace'])
        self.assertEqual(demo._still_names(['twin-room-fireplace']), ['twin-room-fireplace', 'twin-room-fireplace-card'])
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-room-fireplace'])
            self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], ['twin-room-fireplace']])

    def test_room_fireplace_lamp_registration_and_seed(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed, demo_isolation
        names = demo.ROOM_FIREPLACE_LAMP_SHOTS
        self.assertEqual(demo._still_names([names[0]]), list(names))
        self.assertEqual(demo._still_names([names[1]]), [names[1]])
        for name in names:
            self.assertIn(name, demo.OPT_IN_SHOTS)
            self.assertIn(name, demo.SURFACE_LABELS)
            with self.subTest(shot=name), tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
                demo.capture(out, ['twin-overview', name])
                self.assertEqual([c.args[1] for c in worker.call_args_list], [['twin-overview'], [name]])
            with tempfile.TemporaryDirectory() as out:
                harness = types.ModuleType('house_editor_model_harness')
                harness.STATE = {}; harness.serve = Mock(return_value=Mock())
                services = types.ModuleType('services')
                services.storage, services.home_board = Mock(), Mock()
                main = types.ModuleType('main'); main.app = Mock()
                modules = {'house_editor_model_harness': harness, 'main': main, 'services': services,
                           'services.storage': services.storage, 'services.home_board': services.home_board}
                with patch.dict(sys.modules, modules), patch.dict(os.environ, {'CHAUFFEUR_DATA_DIR': out}), \
                     patch.object(demo_seed, 'seed', return_value=(dict(members=[{'id':'demo-parent'}], panel_name='Demo panel', schedule={}), Mock())), \
                     patch.object(demo_seed, 'seed_room_fireplace') as seed, \
                     patch.object(demo_isolation, 'fixed_clock', return_value=nullcontext()), \
                     patch.object(demo, '_capture_pages') as pages:
                    demo._run_worker(out, [name], demo_seed.demo_morning(), Mock())
                seed.assert_called_once_with()
                self.assertEqual(pages.call_args.args[-1], [name])

    def test_room_fireplace_lamp_placement_runs_picker_pointer_and_model_wait(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        page = Mock()
        page.evaluate.side_effect = [None, [320, 240], None]
        demo._place_room_fireplace_lamp(page, 'twin-room-fireplace-lamp')
        page.locator.assert_called_once_with('#cc-choice-options [data-prompt-choice="house_sconce"]')
        page.mouse.click.assert_called_once_with(320, 240)
        self.assertEqual(page.wait_for_function.call_args.args[0], demo.ROOM_FIREPLACE_LAMP_READY)
        self.assertIn("window.__twinEditor.fixtures.addLampModel", page.evaluate.call_args_list[0].args[0])
        page = Mock()
        page.evaluate.side_effect = [None, [320, 240]]
        from playwright.sync_api import TimeoutError as BrowserTimeout
        page.wait_for_function.side_effect = [None, BrowserTimeout('not saved')]
        with self.assertRaisesRegex(Exception, 'fireplace lamp: wait for saved outward fixture and loaded model'):
            demo._place_room_fireplace_lamp(page, 'twin-room-fireplace-lamp')

    def test_room_fireplace_lamp_ready_requires_new_outward_fixture_and_loaded_mesh(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r"""
const THREE=await import('three'), ready=eval('('+input.ready+')');
window.__editor={editRefreshIdle:()=>true};
window.__twin={plan:{light_fixtures:{}},scene:new THREE.Group()};
assert.equal(ready(),false);
window.__demoFireplaceLamp={before:['old'],at:[18,19.75,5],normal:[0,-1,0],level:'L1'};
const f={id:'old',shape:'model',model:'house_sconce',ref:'floor',building:'synth-house',level:'L1',at:[18,19.75,5],mount_normal:[0,-1,0]};
window.__twin.plan.light_fixtures['light.demo_fireplace_lamp']=[f];
assert.equal(ready(),false,'old fixture cannot satisfy save wait');
f.id='new';assert.equal(ready(),false,'plan without loaded model is not ready');
const root=new THREE.Group();root.userData={fixtureId:f.id,kind:'light_fixture'};
root.add(new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial()));window.__twin.scene.add(root);
assert.equal(ready(),true);
f.mount_normal=[0,0,1];assert.equal(ready(),false,'flat lamp fails');f.mount_normal=[0,-1,0];
f.at=[18,22,5];assert.equal(ready(),false,'wall behind breast fails');f.at=[18,19.75,5];
window.__editor.editRefreshIdle=()=>false;assert.equal(ready(),false);
window.__editor.editRefreshIdle=()=>true;root.removeFromParent();
const mesh=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial());
mesh.userData.snapRanges=[{fixtureId:f.id}];window.__twin.scene.add(mesh);assert.equal(ready(),true,'merged model accepted');
window.__demoFireplaceLampError='picker failed';assert.throws(ready,/picker failed/);
""", {'root': ROOT.as_posix(), 'ready': demo.ROOM_FIREPLACE_LAMP_READY})
        self.assertEqual(code, 0, output)

    def test_yard_fireplace_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        model=demo_seed.yard_fireplace_demo_model()
        fp=model['site']['fireplaces'][0]
        self.assertEqual(fp['id'],'yard_fire:0')
        self.assertEqual(fp['fire'],{'on':True})
        self.assertEqual(fp['band_in'],4)
        self.assertEqual(fp['mantel'],{'style':'full'})
        self.assertIn('hearth',fp)
        self.assertEqual(fp.get('chimney',{}).get('height_ft',5),5)
        self.assertEqual(fp['materials'],dict(mantel={'id':'floor','color':'#6b4a2f'}))
        self.assertIn('twin-yard-fireplace',demo.OPT_IN_SHOTS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo,'_capture_staged') as worker:
            demo.capture(out,['twin-overview','twin-yard-fireplace'])
            self.assertEqual([call.args[1] for call in worker.call_args_list],[['twin-overview'],['twin-yard-fireplace']])

    def test_yard_fireplace_camera_faces_firebox_with_sun_behind(self):
        import math
        import re
        sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
        from tools import demo_seed
        source=(ROOT/'tools/demo_capture.py').read_text(encoding='utf-8')
        branch=source.split("elif shot == 'twin-yard-fireplace':",1)[1].split('elif shot',1)[0]
        pose=re.search(r'position:\s*(\[[^]]+\]),\s*target:\s*(\[[^]]+\])',branch)
        position,target=[json.loads(v) for v in pose.groups()]
        model=demo_seed.yard_fireplace_demo_model()
        fp=model['site']['fireplaces'][0]
        self.assertAlmostEqual(target[0],fp['at'][0]*.3048)
        self.assertAlmostEqual(target[2],-fp['at'][1]*.3048)
        self.assertEqual(fp['rotation'],270,'firebox faces east, toward the morning sun')
        self.assertGreater(target[2],8*.3048,'fireplace stands beyond the house and porch')
        self.assertGreater(position[0],target[0]+(3+1.5)*.3048,'camera east of the firebox: sun behind it')
        from services.twin_terrain import inside as in_poly
        lot=model['site']['lot']
        inside=lambda x,y: in_poly(lot,[x,y])
        self.assertTrue(inside(position[0]/.3048,-position[2]/.3048),'camera stands inside the lot')
        patio=next(s for s in model['site']['hardscape'] if s.get('material')=='paving')
        self.assertTrue(all(inside(x,y) for x,y in patio['polygon']),'patio stays inside the lot')
        distance=math.dist(position,target)
        frame_fraction=(7+5+4/12)*.3048/(2*distance*math.tan(math.radians(38/2)))
        self.assertTrue(.45<frame_fraction<.6,frame_fraction)

    def test_room_fireplace_camera_covers_floor_ceiling_and_surroundings(self):
        import math
        import re
        source = (ROOT / 'tools/demo_capture.py').read_text(encoding='utf-8')
        branch = source.split("elif shot == 'twin-room-fireplace':", 1)[1].split('elif shot', 1)[0]
        pose = re.search(r'position:\s*(\[[^]]+\]),\s*target:\s*(\[[^]]+\])', branch)
        position, target = [json.loads(v) for v in pose.groups()]
        self.assertAlmostEqual(position[1], 1.62)
        self.assertGreaterEqual(math.dist([position[0], position[2]], [18*.3048, -19.5*.3048]), 5.3)
        self.assertTrue(-22*.3048 < position[2] < -.15, 'camera stays inside the room')
        def unit(v):
            length = math.sqrt(sum(x*x for x in v))
            return [x/length for x in v]
        forward = unit([b-a for a,b in zip(position,target)])
        right = unit([-forward[2], 0, forward[0]])
        up = [right[1]*forward[2]-right[2]*forward[1], right[2]*forward[0]-right[0]*forward[2], right[0]*forward[1]-right[1]*forward[0]]
        dot = lambda a,b: sum(x*y for x,y in zip(a,b))
        # Include wall beside the 6 ft breast, floor ahead of the hearth, and
        # the full 10 ft wall. Keep the right quarter free for Properties.
        for x in [13*.3048, 23*.3048]:
            for y,z in [(0, -17*.3048), (10*.3048, -21.5*.3048)]:
                delta = [a-b for a,b in zip([x,y,z], position)]
                depth = dot(delta,forward)
                sx = dot(delta,right)/(depth*math.tan(math.radians(19))*1600/900)
                sy = dot(delta,up)/(depth*math.tan(math.radians(19)))
                self.assertLess(abs(sy), .97, (x,y,z,sy))
                self.assertTrue(-.97 < sx < .5, (x,y,z,sx))

    def test_kitchen_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services import twin_runs
        from services.twin_model_bridge import flatten
        model = demo_seed.kitchen_demo_model()
        building = flatten(model)['buildings'][0]
        a, b = [r for r in building['runs'] if r.get('kind') != 'island']
        self.assertEqual([e['type'] for e in a['elements']], ['sink', 'dishwasher', 'base', 'base'])
        self.assertEqual([e['type'] for e in b['elements']], ['base', 'range', 'base', 'pantry', 'fridge'])
        self.assertEqual([e['width_in'] for e in twin_runs.kitchen_run(a)['elements']], [36,24,18,36])
        self.assertEqual([e['width_in'] for e in twin_runs.kitchen_run(b)['elements']], [18,30,18,24,36])
        self.assertEqual(b['host']['wall'], 'w1~2')
        self.assertAlmostEqual(b['at'], 2.75)
        frame = twin_runs.run_frame(building, b)
        self.assertTrue(frame['left_ft'] < 0 or frame['right_ft'] > frame['length'])
        self.assertEqual(len(frame['line']['walls']), 2)
        window = next(o for o in building['openings'] if o['id'] == 'kitchen-window')
        self.assertAlmostEqual(window['at'], a['at'] - 1.5)
        pair, = twin_runs.run_corners(building)
        self.assertEqual((pair['owner'], pair['style']), (a['id'], 'blind'))
        self.assertFalse(twin_runs.run_fit(building, a))
        self.assertFalse(twin_runs.run_fit(building, b))
        self.assertEqual([e['upper']['type'] for e in twin_runs.kitchen_run(b)['elements'][:3]], ['stacked','chimney_hood','stacked'])
        self.assertEqual(b['backsplash'],'full')
        self.assertEqual(twin_runs.kitchen_run(a)['elements'][-1]['upper']['type'],'floating_shelf')
        self.assertIn('twin-kitchen-hood', demo.OPT_IN_SHOTS)
        self.assertIn('twin-kitchen-hood', demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['twin-kitchen-hood']),['twin-kitchen-hood'])
        self.assertIn('twin-kitchen', demo.OPT_IN_SHOTS)
        self.assertEqual(demo._still_names(['twin-kitchen']), ['twin-kitchen', 'twin-kitchen-card'])
        self.assertIn('twin-kitchen-card', demo.SURFACE_LABELS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-kitchen'])
            self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], ['twin-kitchen']])

    def test_island_capture_waits_for_lighting_and_end_controls(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r'''
location.pathname='/house/editor';
window.__twin={ready:true,stats:()=>({triangles:1}),plan:{buildings:[{id:'synth-house'}]}};
window.__editor={ready:true,selected:()=>({pieceId:'run:3'})};document.body.append(new Element('canvas'));
const check=eval('('+input.check+')'),overview={shot:'twin-island',final:true},card={shot:'twin-island-card',final:true};
assert.equal(check(overview).ready,false,'wait for lighting status to mount');
const controls=new Element('div');controls.id='twin-bake-controls';document.body.append(controls);
const status=new Element('output');controls.append(status);status.textContent='Checking baked lighting…';
assert.equal(check(overview).ready,false);status.textContent='Lighting is up to date';assert.equal(check(overview).ready,true);
assert.equal(check(card).ready,false);
const piece=new Element('div');piece.id='piece-card';document.body.append(piece);
for(const label of ['Left end','Right end']){const select=new Element('select');select.setAttribute('aria-label',label);piece.append(select);}
assert.equal(check(card).ready,false,'Fit must also be visible');
const fit=new Element('section');fit.dataset.runFit='';piece.append(fit);assert.equal(check(card).ready,true);
piece.querySelector('[aria-label="Right end"]').hidden=true;assert.equal(check(card).ready,false);
''', {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE})
        self.assertEqual(code, 0, output)

    def test_table_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services import twin_runs
        from services.twin_model_bridge import flatten
        b=flatten(demo_seed.kitchen_table_demo_model())['buildings'][0]
        table=next(r for r in b['runs'] if r.get('form')=='table')
        self.assertNotIn('elements',table)
        self.assertFalse(twin_runs.run_fit(b,table))
        frame=twin_runs.island_frame(b,table)
        counter=twin_runs._wall_run_footprint(b['runs'][0],twin_runs.run_frame(b,b['runs'][0]))
        self.assertAlmostEqual(max(p[1] for p in frame['footprint']),min(p[1] for p in counter))
        self.assertGreater(min(max(p[0] for p in frame['footprint']),max(p[0] for p in counter))-max(min(p[0] for p in frame['footprint']),min(p[0] for p in counter)),0)
        self.assertIn('twin-kitchen-table',demo.OPT_IN_SHOTS)
        self.assertIn('twin-kitchen-table',demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['twin-kitchen-table']),['twin-kitchen-table'])
        with tempfile.TemporaryDirectory() as out, patch.object(demo,'_capture_staged') as worker:
            demo.capture(out,['twin-overview','twin-kitchen-table'])
            self.assertEqual([c.args[1] for c in worker.call_args_list],[['twin-overview'],['twin-kitchen-table']])

    def test_island_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services import twin_runs
        from services.twin_model_bridge import flatten
        building = flatten(demo_seed.island_demo_model())['buildings'][0]
        island, back_island = [r for r in building['runs'] if r.get('kind') == 'island']
        self.assertEqual(back_island['faces'], 'both')
        self.assertEqual(back_island['back'], dict(depth_in=12))
        self.assertEqual(back_island['ends'], dict(left='cabinet',right='shelves'))
        self.assertFalse(twin_runs.run_fit(building, back_island))
        self.assertEqual(island['host'], {'floor': 'rm1'})
        self.assertEqual([e['type'] for e in island['elements']], ['sink', 'dishwasher', 'base'])
        self.assertEqual([e['width_in'] for e in twin_runs.kitchen_run(island)['elements']], [36, 24, 18])
        parsed = twin_runs.kitchen_run(island)
        self.assertEqual(parsed['seating']['side'], 'back')
        self.assertEqual(parsed['ends'], {'left': 'waterfall', 'right': 'legs'})
        self.assertEqual(parsed['rotation'], 180)
        self.assertEqual(twin_runs.kitchen_run(building['runs'][0])['extension'], {'end': 'start', 'length_in': 36})
        self.assertFalse(twin_runs.run_fit(building, island))
        self.assertIn('twin-island', demo.OPT_IN_SHOTS)
        self.assertIn('twin-island-card', demo.OPT_IN_SHOTS)
        self.assertEqual(demo._still_names(['twin-island-card']), ['twin-island-card'])
        self.assertEqual(demo._still_names(['twin-island']), ['twin-island', 'twin-island-card'])
        self.assertEqual(demo.SURFACE_LABELS['twin-island'], 'Two kitchen islands with seating and a rear row between storage ends')
        self.assertEqual(demo.SURFACE_LABELS['twin-island-card'], 'Island card: shallow back, seating, cabinet and shelf ends')
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-island'])
            self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], ['twin-island']])

    def test_built_ins_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services import twin_runs
        from services.twin_model_bridge import flatten
        model = demo_seed.built_ins_demo_model()
        building = flatten(model)['buildings'][0]
        self.assertEqual(len(building['fireplaces']), 1)
        fp = building['fireplaces'][0]
        self.assertEqual(fp.get('band_in'), 4)
        self.assertEqual(fp.get('mantel', {}).get('style'), 'full')
        runs = building['runs']
        self.assertEqual(len(runs), 3)
        self.assertTrue(all(r.get('kind') == 'built_in' for r in runs))
        alcoves = [r for r in runs if r.get('fill')]
        benches = [r for r in runs if not r.get('fill')]
        self.assertEqual(len(alcoves), 2)
        self.assertEqual(len(benches), 1)
        self.assertEqual(benches[0]['elements'][0]['type'], 'seat')
        self.assertEqual(benches[0]['elements'][0]['upper']['type'], 'lockers')
        for r in runs:
            self.assertFalse(twin_runs.run_fit(building, r), r)
        for shot in ('twin-built-ins', 'twin-mudroom'):
            self.assertIn(shot, demo.OPT_IN_SHOTS)
            self.assertIn(shot, demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['twin-built-ins']),
                         ['twin-built-ins', 'twin-built-ins-card', 'twin-built-ins-picker'])
        self.assertEqual(demo._still_names(['twin-mudroom']), ['twin-mudroom'])
        for still in ('twin-built-ins-card', 'twin-built-ins-picker'):
            self.assertIn(still, demo.SURFACE_LABELS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-built-ins', 'twin-mudroom'])
            self.assertEqual([call.args[1] for call in worker.call_args_list],
                             [['twin-overview'], ['twin-built-ins'], ['twin-mudroom']])

    def test_single_laundry_seed_and_capture_contract(self):
        from tools import demo_seed, demo_capture as demo
        from services import twin_runs
        from services.twin_model_bridge import flatten
        for variant in ('single','side_by_side'):
            b=flatten(demo_seed.laundry_demo_model(variant))['buildings'][0]
            r=next(r for r in b['runs'] if any(e['type']=='laundry' for e in r['elements']))
            self.assertEqual(r['elements'][0]['variant'],variant)
            self.assertEqual(r['elements'][0]['width_in'],27 if variant=='single' else 60)
            self.assertEqual(twin_runs.run_fit(b,r),[])
        self.assertIn('twin-laundry-single',demo.OPT_IN_SHOTS)
        self.assertIn('twin-laundry-single',demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['twin-laundry-single']),['twin-laundry-single'])
        with tempfile.TemporaryDirectory() as out, patch.object(demo,'_capture_staged') as worker:
            demo.capture(out,['twin-overview','twin-laundry-single'])
            self.assertEqual([call.args[1] for call in worker.call_args_list],[['twin-overview'],['twin-laundry-single']])

    def test_porch_fireplace_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services.twin_porch_fireplaces import porch_fireplace_frame
        model = demo_seed.porch_fireplace_demo_model()
        building = model['buildings'][0]
        porch = next(p for p in building['porches_detail'] if p['id'] == 'front-porch')
        room = next(r for r in building['rooms'] if r['id'] == porch['id'])
        fp = porch['fireplaces'][0]
        self.assertEqual(fp['placement'], 'bump_out')
        self.assertEqual(fp['fire'], {'on': True})
        self.assertIn('mantel', fp); self.assertIn('hearth', fp)
        self.assertEqual(porch_fireplace_frame(building, room, fp)['edge'], 0)
        self.assertIn('twin-porch-fireplace', demo.OPT_IN_SHOTS)
        self.assertEqual(demo._still_names(['twin-porch-fireplace']), ['twin-porch-fireplace'])
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-porch-fireplace'])
            self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], ['twin-porch-fireplace']])

    def test_porch_door_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services.twin_porch_doors import porch_door_frame, first_centre_on_edge
        model = demo_seed.porch_door_demo_model()
        building = model['buildings'][0]
        porch = next(p for p in building['porches_detail'] if p['id'] == 'front-porch')
        room = next(r for r in building['rooms'] if r['id'] == porch['id'])
        self.assertEqual(porch['sides'], {'type':'screened'})
        self.assertEqual(len(porch['doors']), 1)
        frame = porch_door_frame(building, room, porch['doors'][0])
        self.assertEqual(frame['edge'], 0)
        self.assertEqual(porch['doors'][0]['at'], first_centre_on_edge(building, room, porch, 0, 'stairs'))
        self.assertIn('twin-porch-door', demo.OPT_IN_SHOTS)
        self.assertEqual(demo._still_names(['twin-porch-door']), ['twin-porch-door'])
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-porch-door'])
            self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], ['twin-porch-door']])

    def test_porch_screened_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services.twin_model_bridge import flatten
        from services.twin_porch_sides import skip_edge
        model = demo_seed.porch_screened_demo_model()
        building = model['buildings'][0]
        porch = next(p for p in building['porches_detail'] if p['id'] == 'front-porch')
        room = next(r for r in building['rooms'] if r['id'] == porch['id'])
        self.assertEqual(porch['sides'], {'type':'screened', 'skip':[[14, -8]]})
        self.assertEqual(skip_edge(building, room, porch['sides']['skip'][0]), 0)
        self.assertEqual(flatten(model)['buildings'][0]['porches'][0]['sides'], porch['sides'])
        self.assertIn('twin-porch-screened', demo.OPT_IN_SHOTS)
        self.assertEqual(demo._still_names(['twin-porch-screened']), ['twin-porch-screened'])
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-porch-screened'])
            self.assertEqual([call.args[1] for call in worker.call_args_list],
                             [['twin-overview'], ['twin-porch-screened']])

    def test_porch_corners_seed_and_capture_contract(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture
        from services.twin_model_bridge import flatten
        plan = flatten(demo_seed.porch_corners_demo_model())
        porch = next(r for r in plan['buildings'][0]['rooms'] if r['id'] == 'front-porch')
        self.assertEqual(len(porch['polygon']), 5)
        self.assertIn([10, -12], porch['polygon'])
        self.assertIn('twin-porch-corners', demo_capture.OPT_IN_SHOTS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo_capture, '_capture_staged') as worker:
            demo_capture.capture(out, ['twin-overview', 'twin-porch-corners'])
            self.assertEqual([call.args[1] for call in worker.call_args_list],
                             [['twin-overview'], ['twin-porch-corners']])

    def test_stairwell_seed_and_isolated_capture(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services.twin_model_bridge import flatten
        plan = flatten(demo_seed.stairwell_demo_model())
        building = plan['buildings'][0]
        stair = building['stairs'][0]
        self.assertEqual(stair['ceiling'], 'sloped')
        self.assertEqual(stair['to_level'], 'L2')
        self.assertEqual(len(building['levels']), 2)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-stairwell-ceiling'])
            self.assertEqual([call.args[1] for call in worker.call_args_list],
                             [['twin-overview'], ['twin-stairwell-ceiling']])

    def test_stacked_stairs_seed_and_isolated_capture(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services.twin_model_bridge import flatten
        for before, look in ((False, {'style': 'closed', 'opening': 'headroom'}), (True, {'style': 'solid'})):
            stairs = flatten(demo_seed.stacked_stairs_demo_model(before))['buildings'][0]['stairs']
            self.assertEqual([(s['level'], s['to_level']) for s in stairs], [('L1', 'L2'), ('L2', 'L3')])
            for stair in stairs:
                self.assertEqual({key: stair.get(key) for key in look}, look)
                if before: self.assertNotEqual(stair.get('opening'), 'headroom')
        for shot in ('twin-stairs-stacked', 'twin-stairs-stacked-before'):
            self.assertIn(shot, demo.OPT_IN_SHOTS)
            self.assertIn(shot, demo.SURFACE_LABELS)
            with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
                demo.capture(out, ['twin-overview', shot])
                self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], [shot]])
        with patch.object(demo_seed, '_require_demo_storage', side_effect=RuntimeError('not demo')):
            with self.assertRaises(RuntimeError):
                demo_seed.seed_stacked_stairs()

    def test_stair_landings_seed_and_isolated_capture(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services.twin_model_bridge import flatten
        from services.twin_stairs import stair_path_problem
        for before, ids in ((False, ['demo-l', 'demo-u']), (True, ['demo-straight'])):
            stairs = flatten(demo_seed.landings_demo_model(before))['buildings'][0]['stairs']
            self.assertEqual([s['id'] for s in stairs], ids)
            for stair in stairs:
                self.assertEqual((stair['style'], stair['opening'], stair['railing']['look']), ('closed', 'headroom', 'wood_spindles'))
                if before: self.assertNotIn('path', stair)
                else: self.assertIsNone(stair_path_problem(stair, 0))
        for shot in ('twin-stairs-landings', 'twin-stairs-landings-close', 'twin-stairs-landings-before'):
            self.assertIn(shot, demo.OPT_IN_SHOTS)
            self.assertIn(shot, demo.SURFACE_LABELS)
            with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
                demo.capture(out, ['twin-overview', shot])
                self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], [shot]])
        with patch.object(demo_seed, '_require_demo_storage', side_effect=RuntimeError('not demo')):
            with self.assertRaises(RuntimeError):
                demo_seed.seed_stair_landings()

    def test_stair_railings_seed_and_isolated_capture(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_seed, demo_capture as demo
        from services.twin_model_bridge import flatten
        for before in (False, True):
            building = flatten(demo_seed.railings_demo_model(before))['buildings'][0]
            [stair] = building['stairs']
            self.assertEqual((stair['level'], stair['to_level'], stair['style'], stair['opening']), ('L1', 'L2', 'closed', 'headroom'))
            self.assertIn('L1-rail-partition', [w['id'] for w in building['walls']])
            if before: self.assertNotIn('railing', stair)
            else: self.assertEqual(stair['railing'], {'look': 'wood_spindles', 'left': 'auto', 'right': 'auto', 'guard': True})
        for shot in ('twin-stairs-railings', 'twin-stairs-railings-close', 'twin-stairs-railings-before'):
            self.assertIn(shot, demo.OPT_IN_SHOTS)
            self.assertIn(shot, demo.SURFACE_LABELS)
            with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
                demo.capture(out, ['twin-overview', shot])
                self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], [shot]])
        with patch.object(demo_seed, '_require_demo_storage', side_effect=RuntimeError('not demo')):
            with self.assertRaises(RuntimeError):
                demo_seed.seed_stair_railings()

    def test_porch_stairs_seed_matches_read_normalization(self):
        from copy import deepcopy
        sys.path.insert(0, str(ROOT))
        from tools.demo_seed import synthetic_plan
        from services import twin_porch_stairs as stairs
        building = synthetic_plan()['buildings'][0]
        porch = building['porches'][0]
        expected = [{'id': 'pstair:front-porch:0', 'at': [14, -8], 'width_ft': 4,
                     'riser_in': 7, 'tread_in': 11, 'treads': True}]
        self.assertEqual(porch['polygon'], [[6, -8], [22, -8], [22, 0], [6, 0]])
        self.assertEqual(porch['floor'], 0.5)
        self.assertEqual(porch['stairs'], expected)
        normalized, notes = deepcopy(porch), []
        stairs.normalize(normalized, None, building, notes)
        self.assertEqual(normalized, porch)
        self.assertEqual(notes, [])
        side = stairs.stair_side(building, dict(porch, kind='porch'), expected[0])
        self.assertEqual(side['edge'], 0)
        self.assertEqual(side['out'], [0, -1])

    def test_porch_stairs_capture_uses_scene_selection_and_twin_settle(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import house_editor_model_harness as harness
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(harness, 'open_editor') as open_editor, patch.object(demo, '_wait_surface'), \
             patch.object(demo, '_select_demo_porch_stair') as select_stair, \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['twin-porch-stairs'])
        open_editor.assert_called_once_with(page, served, timeout=demo.TWIN_READY_TIMEOUT)
        select_stair.assert_called_once_with(page)
        self.assertTrue(any('Promise.resolve(window.__twin.selectionReady)' in str(call.args[0])
                            for call in page.evaluate.call_args_list))
        self.assertTrue(any(call.args[-1] == demo.PORCH_STAIRS_CAMERA for call in page.evaluate.call_args_list))
        page.wait_for_selector.assert_any_call('.editor-handle-porch_stair_middle', state='visible')
        page.wait_for_selector.assert_any_call('.editor-handle-porch_stair_end', state='visible')
        save.assert_called_once_with(page, 'twin-porch-stairs', Path('unused'), data, True, before_shot=None)

    def test_path_widths_captures_four_views_with_existing_camera_api(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import house_editor_model_harness as harness
        data = dict(capture_time=demo_seed.demo_morning().isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(harness, 'open_editor'), patch.object(demo, '_wait_surface'), \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['path_widths'])
        self.assertEqual([call.args[1] for call in save.call_args_list],
                         ['path_widths', 'path_widths_overview', 'path_widths_driveway', 'path_widths_pavers'])
        stage = next(call.args[0] for call in page.evaluate.call_args_list
                     if "clickPiece('demo-driveway-widths'" in str(call.args[0]))
        self.assertNotIn('levels.go', stage)
        self.assertIn('setCameraState', stage)
        self.assertIn('v.render()', stage)
        # Execute the captured camera entry point with the editor API and no levels helper.
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r"""
let pose, view, selected, renders=0;
window.__twin={setView:value=>view=value,setCameraState:value=>pose=value,render:()=>renders++};
window.__editor={clickPiece:id=>selected=id};
const frame=eval('('+input.stage+')');frame();
assert.equal(view,'ext');assert.equal(selected,'demo-driveway-widths');
assert.deepEqual(pose.target,[-3.048,0,3.6576]);assert.equal(renders,1);
""", {'root': ROOT.as_posix(), 'stage': stage})
        self.assertEqual(code, 0, output)

    def test_path_widths_publishes_and_clears_all_four_stills(self):
        from tools import demo_capture as demo
        names = ['path_widths', 'path_widths_overview', 'path_widths_driveway', 'path_widths_pavers']
        with tempfile.TemporaryDirectory() as staging, tempfile.TemporaryDirectory() as output:
            stage, out = Path(staging), Path(output)
            for name in names:
                (stage / (name + '.png')).write_bytes(name.encode())
            (out / 'other.png').write_bytes(b'keep')
            demo._publish_stills(stage, out, ['path_widths'])
            self.assertTrue(all((out / (name + '.png')).exists() for name in names))
            demo._clear_shots(out, ['path_widths'])
            self.assertFalse(any((out / (name + '.png')).exists() for name in names))
            self.assertEqual((out / 'other.png').read_bytes(), b'keep')

    def test_garage_link_capture_uses_separate_worker(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        for shots, expected in (
            (['twin-garage-link', 'twin-overview', 'twin-editor'],
             [['twin-overview', 'twin-editor'], ['twin-garage-link']]),
            (['twin-garage-link'], [['twin-garage-link']]),
        ):
            with self.subTest(shots=shots), tempfile.TemporaryDirectory() as out, \
                 patch.object(demo, '_capture_staged') as worker:
                demo.capture(out, shots)
                self.assertEqual([call.args[1] for call in worker.call_args_list], expected)

    def test_garage_link_seed_only_runs_in_link_worker(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed, demo_isolation
        now = demo_seed.demo_morning()
        for shots in (['twin-overview', 'twin-editor'], ['twin-garage-link']):
            with self.subTest(shots=shots), tempfile.TemporaryDirectory() as out:
                data = dict(members=[{'id': 'demo-parent'}], panel_name='Demo panel', schedule={})
                fake = Mock()
                harness = types.ModuleType('house_editor_model_harness')
                harness.STATE = {}
                harness.serve = Mock(return_value=Mock())
                storage, home_board = Mock(), Mock()
                services = types.ModuleType('services')
                services.storage, services.home_board = storage, home_board
                main = types.ModuleType('main')
                main.app = Mock()
                modules = {'house_editor_model_harness': harness, 'main': main,
                           'services': services, 'services.storage': storage,
                           'services.home_board': home_board}
                with patch.dict(sys.modules, modules), \
                     patch.dict(os.environ, {'CHAUFFEUR_DATA_DIR': out}), \
                     patch.object(demo_seed, 'seed', return_value=(data, fake)), \
                     patch.object(demo_seed, 'seed_garage_link') as garage_seed, \
                     patch.object(demo_isolation, 'fixed_clock', return_value=nullcontext()), \
                     patch.object(demo, '_capture_pages') as pages:
                    demo._run_worker(out, shots, now, Mock())
                if 'twin-garage-link' in shots:
                    garage_seed.assert_called_once_with(fake)
                else:
                    garage_seed.assert_not_called()
                self.assertEqual(pages.call_args.args[-1], shots)
                harness.serve.return_value.stop.assert_called_once_with()

    def test_flat_ceiling_seed_only_runs_in_ceiling_worker(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed, demo_isolation
        now = demo_seed.demo_morning()
        for shots in (['twin-overview', 'twin-editor'], ['twin-flat-ceiling']):
            with self.subTest(shots=shots), tempfile.TemporaryDirectory() as out:
                data = dict(members=[{'id': 'demo-parent'}], panel_name='Demo panel', schedule={})
                fake = Mock()
                harness = types.ModuleType('house_editor_model_harness')
                harness.STATE = {}
                harness.serve = Mock(return_value=Mock())
                storage, home_board = Mock(), Mock()
                services = types.ModuleType('services')
                services.storage, services.home_board = storage, home_board
                main = types.ModuleType('main')
                main.app = Mock()
                modules = {'house_editor_model_harness': harness, 'main': main,
                           'services': services, 'services.storage': storage,
                           'services.home_board': home_board}
                with patch.dict(sys.modules, modules), \
                     patch.dict(os.environ, {'CHAUFFEUR_DATA_DIR': out}), \
                     patch.object(demo_seed, 'seed', return_value=(data, fake)), \
                     patch.object(demo_seed, 'seed_flat_ceiling') as ceiling_seed, \
                     patch.object(demo_isolation, 'fixed_clock', return_value=nullcontext()), \
                     patch.object(demo, '_capture_pages') as pages:
                    demo._run_worker(out, shots, now, Mock())
                if 'twin-flat-ceiling' in shots:
                    ceiling_seed.assert_called_once_with()
                else:
                    ceiling_seed.assert_not_called()
                self.assertEqual(pages.call_args.args[-1], shots)
                harness.serve.return_value.stop.assert_called_once_with()

    def test_flat_ceiling_capture_uses_separate_worker(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        for shots, expected in (
            (['twin-flat-ceiling', 'twin-overview', 'twin-editor'],
             [['twin-overview', 'twin-editor'], ['twin-flat-ceiling']]),
            (['twin-flat-ceiling'], [['twin-flat-ceiling']]),
        ):
            with self.subTest(shots=shots), tempfile.TemporaryDirectory() as out, \
                 patch.object(demo, '_capture_staged') as worker:
                demo.capture(out, shots)
                self.assertEqual([call.args[1] for call in worker.call_args_list], expected)

    def test_yard_look_viewports_fit_both_cards_without_resizing_other_shots(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import house_editor_model_harness as harness
        now = demo_seed.demo_morning()
        data = dict(capture_time=now.isoformat(), panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        for shot in ('twin-yard-look', 'twin-lawn-blades', 'twin-grass-distance', 'twin-editor'):
            with self.subTest(shot=shot):
                desktop, page, context, served = Mock(), Mock(), Mock(), Mock(port=12345)
                context.new_page.return_value = page
                desktop.context.browser.new_context.return_value = nullcontext(context)
                served.browser.return_value = nullcontext(desktop)
                with patch.object(harness, 'open_editor'), patch.object(demo, '_wait_surface'), \
                     patch.object(demo, '_save_still') as save:
                    demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), [shot])
                self.assertEqual(desktop.context.browser.new_context.call_args.kwargs['viewport'],
                                 dict(width=1600, height=900))
                if shot == 'twin-editor':
                    page.set_viewport_size.assert_not_called()
                else:
                    page.set_viewport_size.assert_called_once_with(dict(width=1600, height=2600))
                save.assert_called_once_with(page, shot, Path('unused'), data, True, before_shot=None)

    def test_yard_look_capture_uses_separate_worker(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-yard-look', 'twin-overview'], timeout=170)
            self.assertEqual([call.args[1] for call in worker.call_args_list],
                             [['twin-overview'], ['twin-yard-look']])

    def test_lawn_blade_capture_is_isolated_and_has_synthetic_species(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        from tools.demo_seed import seed_lawn_blades
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-lawn-blades'], timeout=170)
            self.assertEqual([call.args[1] for call in worker.call_args_list],
                             [['twin-overview'], ['twin-lawn-blades']])
        before = {'site': {'look': {'lawn': {'cut': .7, 'blades_per_sqft': 480}}}}
        store = types.ModuleType('services.twin_store')
        store.update_model = Mock()
        with patch.dict(sys.modules, {'services.twin_store': store}), patch('services.twin_store', store, create=True):
            seed_lawn_blades()
        seeded = store.update_model.call_args.args[0](before)
        self.assertEqual(seeded['site']['look']['lawn'],
                         {'cut': .7, 'blades_per_sqft': 480, 'type': 'fine_fescue', 'width_mm': .5})
        self.assertNotIn('width_mm', before['site']['look']['lawn'])

    def test_grass_distance_capture_is_isolated_and_seeded(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        from tools.demo_seed import seed_grass_distance
        self.assertIn('twin-grass-distance', demo.OPT_IN_SHOTS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as worker:
            demo.capture(out, ['twin-overview', 'twin-grass-distance'])
            self.assertEqual([call.args[1] for call in worker.call_args_list], [['twin-overview'], ['twin-grass-distance']])
        before = {'site': {'look': {'lawn': {'cut': .7}}}}
        store = types.ModuleType('services.twin_store')
        store.update_model = Mock()
        with patch.dict(sys.modules, {'services.twin_store': store}), patch('services.twin_store', store, create=True):
            seed_grass_distance()
        seeded = store.update_model.call_args.args[0](before)
        self.assertEqual(seeded['site']['look']['lawn'], {'cut': .7, 'blades_near_ft': 20, 'blades_far_ft': 300})
        self.assertEqual(before['site']['look']['lawn'], {'cut': .7})

    def test_yard_look_seed_uses_the_contract_and_keeps_other_site_data(self):
        sys.path.insert(0, str(ROOT))
        from tools.demo_seed import seed_yard_look
        from services import twin_yard_look
        before = {'site': {'lot': [[0, 0], [20, 0], [20, 20], [0, 20]]}}
        store = types.ModuleType('services.twin_store')
        store.update_model = Mock(side_effect=lambda apply, *args, **kwargs: apply(before))
        services = types.ModuleType('services')
        services.twin_store, services.twin_yard_look = store, twin_yard_look
        with patch.dict(sys.modules, {'services': services, 'services.twin_store': store}):
            seed_yard_look()
        apply = store.update_model.call_args.args[0]
        seeded = apply(before)
        self.assertNotIn('look', before['site'])
        self.assertEqual(seeded['site']['lot'], before['site']['lot'])
        for part in ('lawn', 'water'):
            values = seeded['site']['look'][part]
            self.assertEqual(twin_yard_look.normalize(part, values), values)

    def test_pad_edge_capture_uses_separate_worker(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        for shots, expected in (
            (['twin-overview', 'twin-pad-edge-focus'],
             [['twin-overview'], ['twin-pad-edge-focus']]),
            (['twin-pad-edge-focus', 'twin-editor', 'twin-overview'],
             [['twin-editor', 'twin-overview'], ['twin-pad-edge-focus']]),
            (['twin-pad-edge-focus'], [['twin-pad-edge-focus']]),
            (['twin-sloped-pad', 'twin-editor', 'twin-pad-edge-focus'],
             [['twin-editor'], ['twin-pad-edge-focus'], ['twin-sloped-pad']]),
            (['twin-grade-marks', 'twin-editor'], [['twin-editor'], ['twin-grade-marks']]),
            (['twin-grade-marks-close', 'twin-grade-marks', 'twin-editor'],
             [['twin-editor'], ['twin-grade-marks'], ['twin-grade-marks-close']]),
            (['twin-overview'], [['twin-overview']]),
        ):
            with self.subTest(shots=shots), tempfile.TemporaryDirectory() as out, \
                 patch.object(demo, '_capture_staged') as worker:
                demo.capture(out, shots, timeout=170)
                self.assertEqual([call.args[1] for call in worker.call_args_list], expected)
                self.assertTrue(all(call.args[2] == 170 for call in worker.call_args_list))

    def test_pad_edge_worker_failure_clears_all_requested_stills(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            preserved = out / 'unrequested.png'
            preserved.write_bytes(b'keep')
            def worker(out, shots, *_args):
                for name in shots:
                    (out / (name + '.png')).touch()
                if shots == ['twin-pad-edge-focus']:
                    raise RuntimeError('focus worker failed')
            with patch.object(demo, '_capture_staged', side_effect=worker):
                with self.assertRaisesRegex(RuntimeError, 'focus worker failed'):
                    demo.capture(out, ['twin-overview', 'twin-pad-edge-focus'])
            self.assertEqual(list(out.iterdir()), [preserved])
            self.assertEqual(preserved.read_bytes(), b'keep')

    def test_pad_edge_seed_only_runs_in_focus_worker(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo, demo_seed, demo_isolation
        now = demo_seed.demo_morning()
        for shots in (['twin-overview', 'twin-editor'], ['twin-pad-edge-focus'], ['twin-sloped-pad'], ['twin-grade-marks'], ['twin-grade-marks-close'], ['twin-reference-slope'], ['twin-reference-slope-overview']):
            with self.subTest(shots=shots), tempfile.TemporaryDirectory() as out:
                data = dict(members=[{'id': 'demo-parent'}], panel_name='Demo panel', schedule={})
                harness = types.ModuleType('house_editor_model_harness')
                harness.STATE = {}
                harness.serve = Mock(return_value=Mock())
                storage = Mock()
                home_board = Mock()
                services = types.ModuleType('services')
                services.storage, services.home_board = storage, home_board
                main = types.ModuleType('main')
                main.app = Mock()
                modules = {'house_editor_model_harness': harness, 'main': main,
                           'services': services, 'services.storage': storage,
                           'services.home_board': home_board}
                with patch.dict(sys.modules, modules), \
                     patch.dict(os.environ, {'CHAUFFEUR_DATA_DIR': out}), \
                     patch.object(demo_seed, 'seed', return_value=(data, Mock())), \
                     patch.object(demo_seed, 'seed_pad_edge_focus') as edge_seed, \
                     patch.object(demo_seed, 'seed_sloped_pad') as sloped_seed, \
                     patch.object(demo_seed, 'seed_grade_marks') as grade_seed, \
                     patch.object(demo_seed, 'seed_reference_slope') as reference_seed, \
                     patch.object(demo_isolation, 'fixed_clock', return_value=nullcontext()), \
                     patch.object(demo, '_capture_pages') as pages:
                    demo._run_worker(out, shots, now, Mock())
                if 'twin-pad-edge-focus' in shots:
                    edge_seed.assert_called_once_with()
                else:
                    edge_seed.assert_not_called()
                if 'twin-sloped-pad' in shots:
                    sloped_seed.assert_called_once_with()
                else:
                    sloped_seed.assert_not_called()
                if any(shot in shots for shot in ('twin-grade-marks', 'twin-grade-marks-close')):
                    grade_seed.assert_called_once_with()
                else:
                    grade_seed.assert_not_called()
                if any(shot in shots for shot in demo.REFERENCE_SLOPE_SHOTS):
                    reference_seed.assert_called_once_with()
                else:
                    reference_seed.assert_not_called()
                self.assertEqual(pages.call_args.args[-1], shots)
                harness.serve.return_value.stop.assert_called_once_with()

    def test_pad_edge_seed(self):
        sys.path.insert(0, str(ROOT))
        from tools.demo_seed import seed_pad_edge_focus
        before = {'site': {'terraces': [{'id': 'existing'}]}}
        store = types.ModuleType('services.twin_store')
        store.update_model = Mock(side_effect=lambda apply, *args, **kwargs: apply(before))
        services = types.ModuleType('services')
        services.twin_store = store
        with patch.dict(sys.modules, {'services': services, 'services.twin_store': store}):
            seed_pad_edge_focus()
        apply = store.update_model.call_args.args[0]
        pad = apply(before)['site']['terraces'][-1]
        self.assertEqual(len(before['site']['terraces']), 1)
        self.assertEqual(pad['id'], 'demo-edge-pad')
        self.assertTrue(pad['edges'][1]['wall']['cap'])
        self.assertTrue(pad['edges'][2]['stair']['rail'])

    def test_garage_link_surface_guard_rejects_unseeded_states(self):
        self._run_surface_guard_driver(['twin-garage-link'])

    def test_grade_marks_seed(self):
        sys.path.insert(0, str(ROOT))
        from tools.demo_seed import seed_grade_marks
        before = {'site': {'terraces': [], 'hardscape': []}}
        state = [before]
        store = types.ModuleType('services.twin_store')
        def update(apply, *args, **kwargs):
            state[0] = apply(state[0])
        store.update_model = Mock(side_effect=update)
        services = types.ModuleType('services')
        services.twin_store = store
        with patch.dict(sys.modules, {'services': services, 'services.twin_store': store}):
            seed_grade_marks()
        self.assertNotIn('grade_marks', before['site'])
        site = state[0]['site']
        self.assertEqual(site['terraces'][-1]['id'], 'demo-sloped-pad')
        point, line = site['grade_marks']
        self.assertEqual(point['heights'], [2.5])
        self.assertEqual(point['blends'], [8])
        self.assertEqual(point['points'], [[-20, 12]])
        from services.twin_terrain import distance
        from tools.demo_seed import synthetic_plan
        lot = synthetic_plan()['site']['lot']
        self.assertTrue(min(p[0] for p in lot) < -20 < max(p[0] for p in lot))
        self.assertTrue(min(p[1] for p in lot) < 12 < max(p[1] for p in lot))
        patio = site['terraces'][-1]['polygon']
        self.assertGreater(min(distance(point['points'][0], a, patio[(i + 1) % len(patio)]) for i, a in enumerate(patio)), point['blends'][0])
        self.assertEqual(line['heights'], [1.5, 2.5, 2.5, 1.0])
        self.assertEqual(line['blends'], [6] * 4)
        self.assertEqual(len(line['points']), 4)

    def test_grade_marks_close_capture_and_framing(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        shot = 'twin-grade-marks-close'
        self.assertIn(shot, demo.OPT_IN_SHOTS)
        self.assertNotIn(shot, demo.SHOTS)
        self.assertIn(shot, demo.SURFACE_LABELS)
        page, save, goto = Mock(), Mock(), Mock()
        with patch.object(demo, '_shot_stage', return_value=nullcontext()):
            demo._capture_grade_marks_close(page, save, goto)
        goto.assert_called_once_with(page, shot, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
        save.assert_called_once_with(page, shot, True)
        script, config = page.evaluate.call_args.args
        from tools.demo_seed import synthetic_plan, seed_grade_marks
        state = [synthetic_plan()]
        store = types.ModuleType('services.twin_store')
        store.update_model = Mock(side_effect=lambda apply, *a, **kw: state.__setitem__(0, apply(state[0])))
        services = types.ModuleType('services')
        services.twin_store = store
        with patch.dict(sys.modules, {'services': services, 'services.twin_store': store}):
            seed_grade_marks()
        code, output = run_node(PRELUDE + r'''
const THREE=await import(three);let cancelled=false,grade=true,pose,clock,time,view;
document.getElementById=()=>({getAttribute:()=>String(grade),click:()=>{grade=false;}});
window.__twinEditor={terrain:{cancel:()=>{cancelled=true;}}};
window.__twin={controls:{},setView:v=>{view=v;},setTime:v=>{time=v;},setClock:v=>{clock=v;},setCameraState:v=>{pose=v;},render(){}};
new Function('return ('+input.stage+')')()(input.config);
assert.ok(cancelled&&!grade);assert.equal(view,'ext');assert.equal(time,'now');assert.equal(clock,'2026-06-21T18:00:00Z');
assert.ok(pose.position[1]/.3048>=4&&pose.position[1]/.3048<=5);
const {inPolygon,groundAt}=await import(file('static/twin/twin_ground.js'));
const {padSurfaceAt}=await import(file('static/twin/pad_surface.js'));
const plan=input.plan,site=plan.site,hill=site.grade_marks.find(m=>m.id==='demo-grade-point'),patio=site.terraces.find(p=>p.id==='demo-sloped-pad');
const stand=[pose.position[0]/.3048,-pose.position[2]/.3048];
assert.ok(inPolygon(site.lot,...stand),'camera stands inside the lot');
assert.ok(stand[0]<hill.points[0][0]&&stand[1]>hill.points[0][1],'northwest camera faces southeast with WNW sun behind/beside it');
const marks=site.grade_marks.flatMap(m=>m.points.map((p,i)=>[...p,m.heights[i]]));
for(const [name,pose,aspect,points] of [
 ['overview',input.overview,1,[...marks,...[[-16,-16,1],[-4,-16,1.5],[-4,-4,3],[-16,-4,2.5]]]],
 ['close',input.config.pose,1600/900,marks]]) {
 const camera=new THREE.PerspectiveCamera(38,aspect,.1,1000);camera.position.fromArray(pose.position);camera.lookAt(new THREE.Vector3(...pose.target));camera.updateMatrixWorld(true);
 for(const [x,y,h] of points){const p=new THREE.Vector3(x*.3048,h*.3048,-y*.3048).project(camera);assert.ok(Math.abs(p.x)<.95&&Math.abs(p.y)<.95&&p.z>-1&&p.z<1,name+' '+[x,y]+' projects '+p.toArray());}
}
// Sample camera-to-peak and camera-to-base rays around the entire blend
// radius, using the actual seeded sloped surface (including its 2-inch cap).
const peak=[...hill.points[0],hill.heights[0]],bases=Array.from({length:32},(_,i)=>{
 const angle=i*Math.PI/16,p=hill.points[0].map((v,j)=>v+hill.blends[0]*(j?Math.sin(angle):Math.cos(angle)));
 return [...p,groundAt(plan,...p)];
});
function patioOcclusions(pose) {
 const eye=[pose.position[0]/.3048,-pose.position[2]/.3048,pose.position[1]/.3048];let blocked=0;
 for(const end of [peak,...bases])for(let i=0;i<=1000;i++) {
  const ray=eye.map((v,j)=>v+(end[j]-v)*i/1000);
  if(inPolygon(patio.polygon,ray[0],ray[1])) {
   const surface=padSurfaceAt(patio,ray[0],ray[1])+2/12;
   if(ray[2]<=surface)blocked++;
  }
 }
 return blocked;
}
assert.equal(patioOcclusions(input.config.pose),0,'peak and blend-base rays clear the patio surface');
assert.ok(patioOcclusions({position:[4.2672,1.3716,10.3632]})>0,'old pose is caught by the patio occlusion check');
const closeCamera=new THREE.PerspectiveCamera(38,1600/900,.1,1000);closeCamera.position.fromArray(pose.position);closeCamera.lookAt(new THREE.Vector3(...pose.target));closeCamera.updateMatrixWorld(true);
const hillProjection=new THREE.Vector3(peak[0]*.3048,peak[2]*.3048,-peak[1]*.3048).project(closeCamera);
assert.ok(Math.abs(hillProjection.x)<.02&&Math.abs(hillProjection.y)<.3,'hill is centred');
for(const [x,y,h] of bases){const p=new THREE.Vector3(x*.3048,h*.3048,-y*.3048).project(closeCamera);assert.ok(Math.abs(p.x)<.95&&Math.abs(p.y)<.95,'hill blend base fits in close frame');}
''', {'root': ROOT.as_posix(), 'stage': script, 'config': config, 'overview': demo.GRADE_MARKS_CAMERA, 'plan': state[0]})
        self.assertEqual(code, 0, output)

    def test_sloped_pad_seed(self):
        sys.path.insert(0, str(ROOT))
        from tools.demo_seed import seed_sloped_pad
        from services.twin_pad_surface import slope_error
        before = {'site': {'terraces': [{'id': 'existing'}], 'hardscape': []}}
        store = types.ModuleType('services.twin_store')
        store.update_model = Mock(side_effect=lambda apply, *args, **kwargs: apply(before))
        services = types.ModuleType('services')
        services.twin_store = store
        with patch.dict(sys.modules, {'services': services, 'services.twin_store': store}):
            seed_sloped_pad()
        seeded = store.update_model.call_args.args[0](before)
        pad = seeded['site']['terraces'][-1]
        self.assertEqual(before['site']['terraces'], [{'id': 'existing'}])
        self.assertEqual(before['site']['hardscape'], [])
        self.assertEqual(pad['id'], 'demo-sloped-pad')
        self.assertEqual(pad['rise_ft'], [0, .5, 2, 1.5])
        self.assertEqual(len(pad['blends']), 4)
        self.assertIsNone(slope_error(pad))
        self.assertTrue(pad['edges'][0]['stair']['treads'])
        self.assertEqual(pad['edges'][1]['wall']['top'], 'stepped')
        self.assertTrue(pad['edges'][1]['wall']['cap'])
        self.assertEqual(pad['edges'][2]['wall'].get('top', 'follow'), 'follow')
        self.assertFalse(pad['edges'][3]['stair']['treads'])
        patio = seeded['site']['hardscape'][-1]
        self.assertEqual(patio['polygon'], pad['polygon'])
        self.assertEqual(patio['kind'], 'patio')
        self.assertEqual(patio['material'], 'patio_concrete')

    def _run_surface_guard_driver(self, shots):
        sys.path.insert(0, str(ROOT))
        sys.path.insert(0, str(ROOT / 'tests'))
        from tools.demo_capture import SURFACE_STATE
        from twin_editor_dom import PRELUDE, run_node
        driver = PRELUDE + r'''
const check = new Function('return (' + input.guard + ')')();
const node = {getClientRects: () => [{}], getBoundingClientRect:()=>({top:100,bottom:140,left:1000,right:1300})};
const nodes = new Map();
document.querySelector = selector => {
  const v = nodes.get(selector);
  return Array.isArray(v) ? (v[0] || null) : (v || null);
};
document.querySelectorAll = selectors => selectors.split(',').flatMap(s => {
  const v = nodes.get(s.trim());
  return Array.isArray(v) ? v : (v ? [v] : []);
});
document.getElementById = id => nodes.get('#'+id) || null;
globalThis.getComputedStyle = el => ({visibility:'visible', display:'block', overflowY:el.overflowY || 'visible'});
window.innerHeight=900; window.innerWidth=1600;
window.Alpine = {$data: () => ({board:{tiles:[{}]}})};
window.__editor = {ready:true, selected:()=>({pieceId:'r1',buildingId:'synth-house'})};
window.__twinEditor = {selection:()=>({room:null}),terrain:{}};
window.__twin = {
  ready:true, plan:{buildings:[{id:'synth-house', roofs:[{id:'demo-awning'}]}]}, stats:()=>({triangles:100}),
  eaves:{group:{visible:true}, data:{instances:[{}], pours:[]}},
  weather:{precip:'rain', rate:1, wetness:1},
  bake:{fresh:()=>['light.demo_floor_lamp', 'object:synth-house:demo-twin-lamp'], models:{stats:()=>({bricks:4})}},
  state:{time:'night'},
  levels:{snapshot:()=>({level:'floor'})},
};
window.__demoGutterFrame = {run:'demo-run', spout:'demo-spout'};
for (const shot of input.shots) {
  window.innerHeight = 900; window.innerWidth = 1600;
  window.__twin.state.time = ['twin-lit-models', 'twin-lamp-models'].includes(shot) ? 'night' : 'auto';
  window.__editor.selected = () => ({pieceId:shot.startsWith('twin-awning-')?'demo-awning':shot==='twin-porch-stairs'?'pstair:front-porch:0':['twin-posts','twin-porch-corners'].includes(shot)?'front-porch':shot==='twin-room-focus'?'rm1':'r1',buildingId:'synth-house',kind:shot==='twin-porch-stairs'?'porch_stair':'roof'});
  window.__twinEditor.selection = () => ({room: shot === 'twin-room-focus' ? 'rm1' : null,
    kind:'porch_post', id:'post:front-porch:0'});
  nodes.clear();
  globalThis.location = {pathname: shot.startsWith('path_widths') ? '/house/editor' : shot.startsWith('twin') ? '/house/' + (['twin-editor','twin-awning-editor','twin-awning-box-editor','twin-posts','twin-porch-corners','twin-porch-stairs','twin-downspout-hand','twin-room-focus','twin-post-card','twin-pad-edge-focus','twin-yard-look','twin-lawn-blades','twin-grass-distance','twin-garage-link','twin-flat-ceiling','twin-stairwell-ceiling'].includes(shot)?'editor':'twin')
     : ['library-models','library-model-pieces'].includes(shot)?'/house/library':shot==='wall-board'?'/home':'/app'};
  for(const selector of ['.pwa-brief-greet','.pwa-brief-day [data-kind]',
     '#plan-head .pwa-plan-title','.pwa-tl .pwa-ev','[x-data="homeBoard()"]',
     '#piece-card','canvas']) nodes.set(selector,node);
  if(shot.startsWith('path_widths')) {
    window.__editor.selected = () => shot === 'path_widths' ? {pieceId:'demo-driveway-widths'} : null;
    nodes.set('.editor-handle-path_width',node);
    nodes.set('#piece-card [aria-label="Point 3 (ft)"]',{...node,value:'18'});
  }
  const postsButton = {...node, textContent:'Move posts to the roof'};
  if(shot==='twin-posts')nodes.set('#piece-card button',postsButton);
  if(shot==='twin-porch-corners') {
    nodes.set('#piece-card',{...node,textContent:'Tap + to add a corner. Alt-click a corner to remove it.'});
    nodes.set('.editor-handle-porch_insert',node);
    nodes.set('.editor-handle-joint',node);
  }
  if(shot==='twin-porch-stairs') {
    nodes.set('#piece-card [aria-label="Width (ft)"]',node);
    nodes.set('.editor-handle-porch_stair_middle',node);
    nodes.set('.editor-handle-porch_stair_end',[node,node]);
  }
  const leaveRoomButton = {...node, textContent:'Leave room'};
  if(shot==='twin-room-focus')nodes.set('#piece-card button',leaveRoomButton);
  const placedNote = {...node, textContent:'Placed by hand'};
  if(shot==='twin-stairwell-ceiling')nodes.set('#piece-card [aria-label="Ceiling"]',{...node,value:'sloped'});
  if(shot==='twin-flat-ceiling') {
    const input = {checked:false};
    nodes.set('#piece-card label', {...node, textContent:'Flat ceiling',
      querySelector: selector => selector === 'input' ? input : null});
  }
  if(shot==='twin-garage-link') {
    nodes.set('#piece-card [aria-label="Open/closed from"]',{...node,value:'binary_sensor.demo_garage'});
    nodes.set('#piece-card [aria-live="polite"]',{...node,textContent:'Follows Demo garage sensor (picked here) · Closed'});
  }
  if(shot==='twin-downspout-hand') {
    nodes.set('#piece-card .editor-downspout-note', placedNote);
    nodes.set('.editor-handle-downspout', node);
  }
  const modelTab = '[data-library-tab="models"][aria-selected="true"]';
  const preview = 'canvas[aria-label="Orbit model preview with 6 ft scale figure"]';
  const properties = {...node, overflowY:'auto', getBoundingClientRect:()=>({top:80,bottom:850,left:950,right:1550})};
  const seat = {...node, textContent:'Seat Demo teak Real size', parentElement:properties,
    getBoundingClientRect:()=>({top:130,bottom:280,left:1000,right:1500})};
  if(shot==='library-models') {
    nodes.set(modelTab,node);
    nodes.set(preview,node);
    nodes.set('[data-model-part="Seat"]',seat);
    nodes.set('[data-model-parts] h3',node);
    for(const [i,key] of ['Frame','Cushion','Glass'].entries()) nodes.set(`[data-model-part="${key}"]`,{
      ...node, parentElement:properties,
      getBoundingClientRect:()=>({top:290+i*160,bottom:440+i*160,left:1000,right:1500}),
    });
    nodes.set('[data-model-progress]',{...node,textContent:''});
    nodes.set('[data-model-level="1"]',{...node,disabled:false});
    nodes.set('[data-model-level="2"]',{...node,disabled:false});
  }
  if(shot==='library-model-pieces') {
    nodes.set(modelTab,node);
    nodes.set(preview,node);
    nodes.set('[data-piece-grid]',node);
    nodes.set('[data-piece-grid] [data-piece-row]',[node,node,node,node]);
    const thumb={...node,complete:true,naturalWidth:96};
    nodes.set('[data-piece-grid] .piece-grid-thumb',[thumb,thumb,thumb,thumb]);
    nodes.set('[data-piece-grid] [data-piece-grid-count]',{...node,textContent:'4 of 4 selected'});
  }
  if(shot==='twin-post-card') {
    nodes.set('#piece-card h3',{...node,textContent:'Post 1'});
    nodes.set('[data-scene-id="post:front-porch:1"]',node);
  }
  if(shot==='twin-pad-edge-focus') {
    nodes.set('#terrain-card details[data-edge="1"][open][aria-current="true"]',node);
    nodes.set('.editor-lot-handle.is-focused',[node,node]);
    nodes.set('#editor-scene',{...node,getBoundingClientRect:()=>({top:80,bottom:850,left:950,right:1550})});
  }
  if(shot==='twin-sloped-pad'||shot==='twin-grade-marks') {
    globalThis.location.pathname='/house/editor';
    nodes.set(shot==='twin-grade-marks'?'#terrain-card details[data-mark-point="1"][open][aria-current="true"]':'#terrain-card details[data-corner="2"][open][aria-current="true"]',node);
    nodes.set('.editor-lot-handle.is-focused',[node]);
    nodes.set('#editor-scene',{...node,getBoundingClientRect:()=>({top:80,bottom:850,left:950,right:1550})});
  }
  if(shot==='twin-grade-marks-close') {
    window.__twin.plan.site={grade_marks:[{id:'demo-grade-point'},{id:'demo-grade-line'}]};
  }
  if(shot==='board') {
    const sheet = {...node, hidden:false, getAttribute:a=>a==='data-active-index'?'0':null};
    const screen = {...node, hidden:false};
    const heroImg = {...node, complete:true, naturalWidth:480};
    nodes.set('[data-board-sheet]', sheet);
    nodes.set('[data-board-screen="0"]', screen);
    nodes.set('[data-board-screen="0"] .chf-board-hero img', heroImg);
  }
  if(shot==='board_search_only') {
    const sheet = {...node, hidden:false, getAttribute:a=>a==='data-active-index'?'1':null};
    const screen = {...node, hidden:false};
    const checkNote = {...node, textContent:"Couldn't open the page (that store blocks automated readers). Shown from search."};
    const missingNote = {...node, textContent:"Couldn't find: Ships."};
    nodes.set('[data-board-sheet]', sheet);
    nodes.set('[data-board-screen="1"]', screen);
    nodes.set('[data-board-screen="1"] [data-board-check-note]', checkNote);
    nodes.set('[data-board-screen="1"] [data-board-missing]', missingNote);
  }
  if(shot==='board_photo_viewer') {
    const sheet = {...node, hidden:false, getAttribute:a=>a==='data-active-index'?'0':null};
    const viewer = {...node, hidden:false};
    const viewerImg = {...node, complete:true, naturalWidth:480};
    nodes.set('[data-board-sheet]', sheet);
    nodes.set('[data-board-viewer]', viewer);
    nodes.set('[data-board-viewer] img', viewerImg);
  }
  if(shot==='board_mixed_shapes') {
    const sheet = {...node, hidden:false, getAttribute:a=>a==='data-active-index'?'2':null};
    const screen = {...node, hidden:false};
    const heroImg = {...node, complete:true, naturalWidth:480};
    const roles = ['Top', 'Skirt', 'Tights', 'Shoes'].map(r => ({...node, textContent:r}));
    nodes.set('[data-board-sheet]', sheet);
    nodes.set('[data-board-screen="2"]', screen);
    nodes.set('[data-board-screen="2"] .chf-board-hero img', heroImg);
    nodes.set('[data-board-screen="2"] .chf-board-slot-role', roles);
  }
  if(shot==='board_tray_partial') {
    const sheet = {...node, hidden:false};
    nodes.set('[data-board-sheet]', sheet);
    nodes.set('[data-board-tray-line]', {...node, textContent:'Kept 2 of 3 pieces. Find more fills the rest.'});
    nodes.set('[data-board-find-more]', {...node, textContent:'Find more'});
  }
  if(shot==='board_tray_complete') {
    const sheet = {...node, hidden:false};
    nodes.set('[data-board-sheet]', sheet);
    nodes.set('[data-board-tray-line]', {...node, textContent:'Your look: 3 pieces, $112'});
    nodes.set('[data-board-tray-buy]', {...node, textContent:'Buy this look'});
  }
  if(shot==='board_tray_complete_child') {
    const sheet = {...node, hidden:false};
    nodes.set('[data-board-sheet]', sheet);
    nodes.set('[data-board-tray-line]', {...node, textContent:'Your look: 3 pieces, $112'});
    nodes.set('[data-board-ask-buy]', {...node, textContent:'Ask a parent to buy'});
  }
  if(shot==='board_search_over_month') {
    const sheet = {...node, hidden:false};
    nodes.set('[data-board-sheet]', sheet);
    nodes.set('[data-board-find-more]', {...node, textContent:"Find more (over this month's research limit)"});
  }
  if(shot==='twin-flat-ceiling') {
    const selector='#piece-card label', label=nodes.get(selector), input=label.querySelector('input');
    window.__editor.ready=false;
    assert.equal(check({shot,final:true}).ready,false,'flat ceiling needs ready editor');
    window.__editor.ready=true;
    nodes.delete('#piece-card');
    assert.equal(check({shot,final:true}).ready,false,'flat ceiling needs piece card');
    nodes.set('#piece-card',{...node,getClientRects:()=>[]});
    assert.equal(check({shot,final:true}).ready,false,'flat ceiling needs visible piece card');
    nodes.set('#piece-card',node);
    for(const invalid of [null, {...label,getClientRects:()=>[]},
      {...label,textContent:'Other ceiling'}, {...label,querySelector:()=>null}]) {
      nodes.set(selector,invalid);
      assert.equal(check({shot,final:true}).ready,false,'flat ceiling needs visible labelled input');
    }
    nodes.set(selector,label);
    input.checked=true;
    assert.equal(check({shot,final:true}).ready,false,'flat ceiling input must be unchecked');
    input.checked=false;
    assert.equal(check({shot,final:true}).ready,true,'seeded flat ceiling state is ready');
  }
  if(shot==='twin-garage-link') {
    const inputSelector='#piece-card [aria-label="Open/closed from"]', statusSelector='#piece-card [aria-live="polite"]';
    const field=nodes.get(inputSelector), status=nodes.get(statusSelector);
    window.__editor.ready=false;assert.equal(check({shot,final:true}).ready,false,'garage link needs ready editor');window.__editor.ready=true;
    nodes.delete(inputSelector);assert.equal(check({shot,final:true}).ready,false,'garage entity field required');nodes.set(inputSelector,field);
    nodes.set(inputSelector,{...field,getClientRects:()=>[]});assert.equal(check({shot,final:true}).ready,false,'garage entity field must be visible');nodes.set(inputSelector,field);
    field.value='cover.other';assert.equal(check({shot,final:true}).ready,false,'only seeded garage entity is ready');field.value='binary_sensor.demo_garage';
    for(const text of ['Follows Demo garage sensor (picked here)','Follows Demo garage sensor (picked here) · Open','Follows Demo garage sensor (placed on this door) · Closed','Home Assistant is not connected.']) {
      status.textContent=text;assert.equal(check({shot,final:true}).ready,false,'only seeded closed picked link is ready');
    }
    nodes.delete(statusSelector);assert.equal(check({shot,final:true}).ready,false,'garage link status required');
    status.textContent='Follows Demo garage sensor (picked here) · Closed';nodes.set(statusSelector,status);
    assert.equal(check({shot,final:true}).ready,true,'seeded linked garage state is ready');
  }
  if(['twin-yard-look','twin-lawn-blades','twin-grass-distance'].includes(shot)) {
    nodes.set('#editor-sidebar',properties);
    nodes.set('#properties-content #house-materials [data-yard-look="lawn"]',seat);
    nodes.set('#properties-content #house-materials [data-yard-look="water"]',node);
    if(shot==='twin-lawn-blades')nodes.set('#house-materials [data-grass-stats]',{...node,textContent:'Blades 1.84 M placed'});
    if(shot==='twin-grass-distance')for(const key of ['blades_near_ft','blades_far_ft'])for(const suffix of ['','_number'])
      nodes.set(`#house-materials [data-grass-distance] [name="lawn_${key}${suffix}"]`,node);
  }
  let studyUnitFixtures = null;
  if(shot==='study-unit' || shot==='study-unit-covers') {
    window.innerWidth = 390; window.innerHeight = 844;
    const makeSection = (heading, bullets, inDetails = false) => {
      const headingEl = {...node, textContent: heading};
      const items = bullets.map(text => ({...node, textContent: text}));
      const card = {...node, firstElementChild: headingEl, closest: sel => (inDetails && sel === 'details' ? {} : null)};
      return {
        ...node,
        parentElement: card,
        closest: sel => (inDetails && sel === 'details' ? {} : null),
        querySelectorAll: sel => sel === 'li' ? items : [],
      };
    };
    const taught1 = makeSection('Cloud kinds', [
      'Cumulus clouds look like fluffy white puffs.',
      'Stratus clouds spread in low grey layers.',
      'Cirrus clouds are high, wispy ice streaks.',
    ]);
    const taught2 = makeSection('How rain forms', [
      'Warm sun turns water into invisible vapour.',
      'Cool air condenses vapour into cloud droplets.',
      'Heavy droplets join and fall as rain.',
    ]);
    const comingUl = makeSection('Rainbow light', [
      'Sunlight splits into 7 colours inside raindrops.',
      'Look away from the sun to spot a rainbow.',
    ], true);
    const sheet = {
      ...node, scrollTop: 0,
      getBoundingClientRect: () => ({top: 126, bottom: 844, left: 0, right: 390}),
    };
    const comingSummary = {
      ...node, textContent: 'Coming up 3 cards',
      getBoundingClientRect: () => ({top: 710, bottom: 754, left: 35, right: 355}),
    };
    const matsSummary = {
      ...node, textContent: 'Materials 4',
      getBoundingClientRect: () => ({top: 780, bottom: 824, left: 35, right: 355}),
    };
    const coming = {
      ...node, open: false, hasAttribute: () => false,
      querySelector: sel => sel === 'summary' ? comingSummary : null,
    };
    const mats = {
      ...node, open: false, hasAttribute: () => false,
      textContent: 'Materials 4 Cloud kinds How rain forms Puddles Rainbow light',
      querySelector: sel => sel === 'summary' ? matsSummary : null,
    };
    const body = {...node, textContent: 'Clouds and rain Cloud kinds How rain forms Puddles Rainbow light'};
    const coverage = {
      ...node, textContent: '9 points · 1 not covered',
      getBoundingClientRect: () => ({top: 220, bottom: 244, left: 35, right: 355}),
    };
    const coversExpanded = shot === 'study-unit-covers';
    const sheetCoversBtn = {
      ...node, textContent: 'Covers: Cloud kinds, How rain forms, Puddles, +1 more · 1 gap',
      getAttribute: a => a === 'aria-expanded' ? (coversExpanded ? 'true' : 'false') : null,
      getBoundingClientRect: () => ({top: 270, bottom: 296, left: 35, right: 355}),
    };
    const sheetCoversList = {
      ...node,
      getClientRects: () => coversExpanded ? [{}] : [],
      textContent: 'Cloud kinds 3 points How rain forms 3 points Puddles 1 point Not covered: Runoff moves rain into puddles and streams. Rainbow light coming up 2 points',
      getBoundingClientRect: () => ({top: 300, bottom: 440, left: 35, right: 355}),
    };
    const sheetCovers = {
      ...node,
      querySelector: sel => sel === '[data-study-covers-toggle]' ? sheetCoversBtn : sel === '[data-study-covers-list]' ? sheetCoversList : null,
    };
    const cardsCovers = {...node, textContent: 'Covers: Cloud kinds, How rain forms, Puddles, +1 more'};
    studyUnitFixtures = {makeSection, taught1, taught2, comingUl, sheet, comingSummary, matsSummary, coming, mats, coverage, sheetCovers, sheetCoversBtn, sheetCoversList, cardsCovers};
    nodes.set('#pwa-study-overlay .pwa-sheet', sheet);
    nodes.set('#pwa-study-body', body);
    nodes.set('#pwa-study-body ul', [taught1, taught2, comingUl]);
    nodes.set('#pwa-study-body [data-study-top-line]', {...node, textContent: 'Clouds quiz · Covered up to: Puddles'});
    nodes.set('#pwa-study-body [data-study-progress]', {...node, textContent: 'Known 5 · Learning 4 · Not started 3'});
    nodes.set('#pwa-study-body [data-study-coverage]', coverage);
    nodes.set('#pwa-study-body [data-study-covers="sheet"]', sheetCovers);
    nodes.set('#pwa-study-body [data-study-covers="cards"]', cardsCovers);
    nodes.set('#pwa-study-body [data-study-practice-cards]', {...node, textContent: 'Practice 12 cards'});
    nodes.set('#pwa-study-body [data-study-test-row]', {...node, textContent: 'Clouds quiz Last practice: 4 of 6, Sunday'});
    nodes.set('#pwa-study-body [data-study-coming-up]', coming);
    nodes.set('#pwa-study-body [data-study-materials]', mats);
  }
  if(shot==='study-test') {
    nodes.set('#pwa-study-body', {...node, textContent:'Clouds quiz'});
    nodes.set('#pwa-study-body [data-study-covers="test"]', {...node, textContent:'Covers: Cloud kinds, How rain forms, Puddles'});
    nodes.set('#pwa-study-body [data-study-counter]', {...node, textContent:'1 of 6'});
    nodes.set('#pwa-study-body [data-study-reveal]', {...node, textContent:'Right Answer: Cumulus'});
    nodes.set('#pwa-study-body [data-study-next]', {...node, textContent:'Next'});
  }
  assert.equal(check({shot,final:true}).ready, true, shot);
  if(shot==='study-unit') {
    const {makeSection, taught1, taught2, comingUl, sheet, comingSummary, matsSummary, coming, mats, sheetCovers, sheetCoversBtn, sheetCoversList} = studyUnitFixtures;
    const prog = nodes.get('#pwa-study-body [data-study-progress]');
    nodes.set('#pwa-study-body [data-study-progress]', {...prog, textContent:'Known 0 · Learning 0 · Not started 0'});
    assert.equal(check({shot,final:true}).ready,false,'study-unit requires seeded progress counts');
    nodes.set('#pwa-study-body [data-study-progress]', prog);
    nodes.set('#pwa-study-body [data-study-covers="sheet"]', {
      ...sheetCovers,
      querySelector: sel => sel === '[data-study-covers-toggle]' ? {...sheetCoversBtn, getAttribute: () => 'true'} : sel === '[data-study-covers-list]' ? {...sheetCoversList, getClientRects: () => [{}]} : null,
    });
    assert.equal(check({shot,final:true}).ready,false,'study-unit Covers must stay collapsed');
    nodes.set('#pwa-study-body [data-study-covers="sheet"]', sheetCovers);
    nodes.set('#pwa-study-body [data-study-coming-up]', {...coming, open:true, hasAttribute:a=>a==='open'});
    assert.equal(check({shot,final:true}).ready,false,'study-unit Coming up fold must stay closed');
    nodes.set('#pwa-study-body [data-study-coming-up]', coming);
    nodes.set('#pwa-study-body [data-study-materials]', {...mats, open:true, hasAttribute:a=>a==='open'});
    assert.equal(check({shot,final:true}).ready,false,'study-unit Materials fold must stay closed');
    nodes.set('#pwa-study-body [data-study-materials]', mats);
    const testRow = nodes.get('#pwa-study-body [data-study-test-row]');
    nodes.set('#pwa-study-body [data-study-test-row]', {...testRow, textContent:'Clouds quiz'});
    assert.equal(check({shot,final:true}).ready,false,'study-unit requires last attempt line');
    nodes.set('#pwa-study-body [data-study-test-row]', testRow);
    // Negative case: material titles kept in Materials fold/body, but taught sections removed.
    nodes.set('#pwa-study-body ul', [comingUl]);
    assert.equal(check({shot,final:true}).ready,false,'study-unit empty study sheet must fail even when material titles exist');
    // Negative case: sections with matching headings placed inside <details> folds must not count.
    nodes.set('#pwa-study-body ul', [
      makeSection('Cloud kinds', ['A', 'B', 'C'], true),
      makeSection('How rain forms', ['D', 'E', 'F'], true),
    ]);
    assert.equal(check({shot,final:true}).ready,false,'study-unit sections inside details folds must not count');
    // Negative case: taught sections kept outside folds, but bullets removed.
    nodes.set('#pwa-study-body ul', [
      makeSection('Cloud kinds', []),
      makeSection('How rain forms', []),
      comingUl,
    ]);
    assert.equal(check({shot,final:true}).ready,false,'study-unit taught sections without bullets must fail');
    // Negative case: taught section with fewer than three non-empty bullets.
    nodes.set('#pwa-study-body ul', [
      makeSection('Cloud kinds', ['Cumulus', 'Stratus', '   ']),
      taught2,
      comingUl,
    ]);
    assert.equal(check({shot,final:true}).ready,false,'study-unit taught sections require three non-empty bullets each');
    nodes.set('#pwa-study-body ul', [taught1, taught2, comingUl]);
    // Negative case: fold summary below the 390x844 viewport (even when sheet does not clip it).
    nodes.set('#pwa-study-overlay .pwa-sheet', {
      ...sheet, getBoundingClientRect: () => ({top: 126, bottom: 920, left: 0, right: 390}),
    });
    const belowMatsSummary = {
      ...matsSummary, getBoundingClientRect: () => ({top: 835, bottom: 879, left: 35, right: 355}),
    };
    nodes.set('#pwa-study-body [data-study-materials]', {
      ...mats, querySelector: sel => sel === 'summary' ? belowMatsSummary : null,
    });
    assert.equal(check({shot,final:true}).ready,false,'study-unit fold summary below viewport must fail');
    // Negative case: fold summary inside viewport but clipped by the sheet scroll rectangle.
    nodes.set('#pwa-study-overlay .pwa-sheet', {
      ...sheet, getBoundingClientRect: () => ({top: 126, bottom: 760, left: 0, right: 390}),
    });
    const clippedMatsSummary = {
      ...matsSummary, getBoundingClientRect: () => ({top: 730, bottom: 774, left: 35, right: 355}),
    };
    nodes.set('#pwa-study-body [data-study-materials]', {
      ...mats, querySelector: sel => sel === 'summary' ? clippedMatsSummary : null,
    });
    assert.equal(check({shot,final:true}).ready,false,'study-unit fold summary clipped by sheet must fail');
    // Negative case: Coming up summary clipped by sheet.
    const clippedComingSummary = {
      ...comingSummary, getBoundingClientRect: () => ({top: 730, bottom: 774, left: 35, right: 355}),
    };
    nodes.set('#pwa-study-body [data-study-materials]', mats);
    nodes.set('#pwa-study-body [data-study-coming-up]', {
      ...coming, querySelector: sel => sel === 'summary' ? clippedComingSummary : null,
    });
    assert.equal(check({shot,final:true}).ready,false,'study-unit Coming up summary clipped by sheet must fail');
    // Negative case: sheet scrolled away from top.
    nodes.set('#pwa-study-body [data-study-coming-up]', coming);
    nodes.set('#pwa-study-overlay .pwa-sheet', {...sheet, scrollTop: 35});
    assert.equal(check({shot,final:true}).ready,false,'study-unit sheet must be scrolled to top');
    nodes.set('#pwa-study-overlay .pwa-sheet', sheet);
  }
  if(shot==='study-unit-covers') {
    const {sheet, mats, matsSummary, coverage, sheetCovers, sheetCoversBtn, sheetCoversList} = studyUnitFixtures;
    // Positive case: fold summaries pushed below viewport while coverage and expanded Covers list stay in frame.
    const belowMatsSummary = {
      ...matsSummary, getBoundingClientRect: () => ({top: 860, bottom: 904, left: 35, right: 355}),
    };
    nodes.set('#pwa-study-body [data-study-materials]', {
      ...mats, querySelector: sel => sel === 'summary' ? belowMatsSummary : null,
    });
    assert.equal(check({shot,final:true}).ready,true,'study-unit-covers allows fold summaries below viewport when Covers is open');
    nodes.set('#pwa-study-body [data-study-materials]', mats);
    nodes.set('#pwa-study-body [data-study-coverage]', {...coverage, textContent:'0 points'});
    assert.equal(check({shot,final:true}).ready,false,'study-unit-covers requires coverage line with gap');
    nodes.set('#pwa-study-body [data-study-coverage]', coverage);
    nodes.set('#pwa-study-body [data-study-covers="sheet"]', {
      ...sheetCovers,
      querySelector: sel => sel === '[data-study-covers-toggle]' ? {...sheetCoversBtn, getAttribute: () => 'false'} : sel === '[data-study-covers-list]' ? sheetCoversList : null,
    });
    assert.equal(check({shot,final:true}).ready,false,'study-unit-covers requires Study sheet Covers expanded');
    nodes.set('#pwa-study-body [data-study-covers="sheet"]', {
      ...sheetCovers,
      querySelector: sel => sel === '[data-study-covers-toggle]' ? sheetCoversBtn : sel === '[data-study-covers-list]' ? {...sheetCoversList, getClientRects: () => []} : null,
    });
    assert.equal(check({shot,final:true}).ready,false,'study-unit-covers requires visible Covers list');
    nodes.set('#pwa-study-body [data-study-covers="sheet"]', sheetCovers);
    // Negative case: expanded Covers list clipped by the sheet scroll rectangle.
    nodes.set('#pwa-study-overlay .pwa-sheet', {
      ...sheet, getBoundingClientRect: () => ({top: 126, bottom: 420, left: 0, right: 390}),
    });
    assert.equal(check({shot,final:true}).ready,false,'study-unit-covers expanded Covers list clipped by sheet must fail');
    // Negative case: sheet scrolled away from top.
    nodes.set('#pwa-study-overlay .pwa-sheet', {...sheet, scrollTop: 35});
    assert.equal(check({shot,final:true}).ready,false,'study-unit-covers sheet must be scrolled to top');
    nodes.set('#pwa-study-overlay .pwa-sheet', sheet);
  }
  if(shot==='study-test') {
    const tc = nodes.get('#pwa-study-body [data-study-covers="test"]');
    nodes.delete('#pwa-study-body [data-study-covers="test"]');
    assert.equal(check({shot,final:true}).ready,false,'study-test requires Covers line');
    nodes.set('#pwa-study-body [data-study-covers="test"]', tc);
    const rev = nodes.get('#pwa-study-body [data-study-reveal]');
    nodes.set('#pwa-study-body [data-study-reveal]', {...rev, textContent:'Not quite'});
    assert.equal(check({shot,final:true}).ready,false,'study-test requires checked Right reveal');
    nodes.set('#pwa-study-body [data-study-reveal]', rev);
    nodes.delete('#pwa-study-body [data-study-next]');
    assert.equal(check({shot,final:true}).ready,false,'study-test requires Next button after checking');
    nodes.set('#pwa-study-body [data-study-next]', {...node, textContent:'Next'});
  }
  if(['twin-yard-look','twin-lawn-blades','twin-grass-distance'].includes(shot)) {
    nodes.delete('#properties-content #house-materials [data-yard-look="water"]');
    assert.equal(check({shot,final:true}).ready,false,'both look cards are required');
    nodes.set('#properties-content #house-materials [data-yard-look="water"]',node);
    nodes.set('#properties-content #house-materials [data-yard-look="lawn"]',{...seat,getBoundingClientRect:()=>({top:850,bottom:950})});
    assert.equal(check({shot,final:true}).ready,false,'lawn top must be inside Properties');
    nodes.set('#properties-content #house-materials [data-yard-look="lawn"]',seat);
  }
  if(shot==='twin-lawn-blades'){
    nodes.delete('#house-materials [data-grass-stats]');assert.equal(check({shot,final:true}).ready,false,'counter must be visible');
    nodes.set('#house-materials [data-grass-stats]',{...node,textContent:'Blades 1.84 M placed'});
  }
  if(shot==='twin-grass-distance'){
    const selector='#house-materials [data-grass-distance] [name="lawn_blades_near_ft"]';
    nodes.delete(selector);assert.equal(check({shot,final:true}).ready,false,'distance handle must be visible');nodes.set(selector,node);
  }
  if(shot==='twin-pad-edge-focus') {
    window.__editor.ready=false;
    assert.equal(check({shot}).ready,false,'wait for editor initialization');
    window.__editor.ready=true;
    const selector='.editor-lot-handle.is-focused';
    for(const invalid of [[],[node],
      [node,{...node,getClientRects:()=>[]}],
      ...[{top:79,bottom:140,left:1000,right:1300},
        {top:100,bottom:851,left:1000,right:1300},
        {top:100,bottom:140,left:949,right:1300},
        {top:100,bottom:140,left:1000,right:1551}].map(rect=>[node,{...node,getBoundingClientRect:()=>rect}])]) {
      nodes.set(selector,invalid);
      assert.equal(check({shot,final:true}).ready,false,'both focused handles must be visible inside scene');
    }
    nodes.set(selector,[node,node]);
    nodes.delete('#editor-scene');
    assert.equal(check({shot,final:true}).ready,false,'scene bounds are required');
    nodes.set('#editor-scene',{...node,getBoundingClientRect:()=>({top:80,bottom:850,left:950,right:1550})});
  }
  if(shot==='twin-grade-marks-close') {
    const marks=window.__twin.plan.site.grade_marks;
    window.__twin.plan.site.grade_marks=[];assert.equal(check({shot,final:true}).ready,false,'both elevation marks must be seeded');window.__twin.plan.site.grade_marks=marks;
    for(const selector of ['#terrain-card','.editor-lot-handle']) {
      nodes.set(selector,node);assert.equal(check({shot,final:true}).ready,false,'closed viewer must have no editor handles or card');nodes.delete(selector);
    }
    nodes.set('#layer-grade',{getAttribute:()=> 'true'});assert.equal(check({shot,final:true}).ready,false,'grade tint must be off');nodes.delete('#layer-grade');
    window.__twin.state.time='night';assert.equal(check({shot,final:true}).ready,false,'relief needs sunlight');window.__twin.state.time='now';
  }
  if(shot==='twin-sloped-pad'||shot==='twin-grade-marks') {
    window.__editor.ready=false;assert.equal(check({shot}).ready,false,'wait for editor initialization');window.__editor.ready=true;
    const row=shot==='twin-grade-marks'?'#terrain-card details[data-mark-point="1"][open][aria-current="true"]':'#terrain-card details[data-corner="2"][open][aria-current="true"]';
    nodes.delete(row);assert.equal(check({shot,final:true}).ready,false,shot==='twin-grade-marks'?'elevation point 2 must be open':'corner 3 must be open');nodes.set(row,node);
    const selector='.editor-lot-handle.is-focused';
    for(const invalid of [[],[node,node],[{...node,getClientRects:()=>[]}],
      ...[{top:79,bottom:140,left:1000,right:1300},{top:100,bottom:851,left:1000,right:1300},
        {top:100,bottom:140,left:949,right:1300},{top:100,bottom:140,left:1000,right:1551}].map(rect=>[{...node,getBoundingClientRect:()=>rect}])]) {
      nodes.set(selector,invalid);assert.equal(check({shot,final:true}).ready,false,'one focused handle must be visible inside scene');
    }
    nodes.set(selector,[node]);nodes.delete('#editor-scene');
    assert.equal(check({shot,final:true}).ready,false,'scene bounds are required');
    nodes.set('#editor-scene',{...node,getBoundingClientRect:()=>({top:80,bottom:850,left:950,right:1550})});
  }
  if(shot==='library-models') {
    for(const selector of [modelTab, preview, '[data-model-part="Seat"]', '[data-model-progress]']) {
      const value=nodes.get(selector);
      nodes.delete(selector);
      assert.equal(check({shot,final:true}).ready,false,selector+' is required');
      nodes.set(selector,{...value,getClientRects:()=>[]});
      if(selector!=='[data-model-progress]') assert.equal(check({shot,final:true}).ready,false,selector+' must be visible');
      nodes.set(selector,value);
    }
    nodes.set('[data-model-progress]',{...node,textContent:'Preparing lighter versions…'});
    assert.equal(check({shot,final:true}).ready,false,'wait for lighter versions to finish');
    nodes.set('[data-model-progress]',{...node,textContent:''});
    nodes.set('[data-model-part="Seat"]',{...node,textContent:'Seat from the original'});
    assert.equal(check({shot,final:true}).ready,false,'Seat must show the actual Demo teak name');
    nodes.set('[data-model-part="Seat"]',seat);
    nodes.set('[data-model-part="Seat"]',{...seat,
      getBoundingClientRect:()=>({top:950,bottom:1100,left:1000,right:1500})});
    assert.equal(check({shot,final:true}).ready,false,'Seat below the fold is not ready');
    nodes.set('[data-model-part="Seat"]',{...seat,
      getBoundingClientRect:()=>({top:800,bottom:880,left:1000,right:1500})});
    assert.equal(check({shot,final:true}).ready,false,'Seat must fit fully inside its scroll container');
    nodes.set('[data-model-part="Seat"]',{...seat,
      getBoundingClientRect:()=>({top:-10,bottom:140,left:1000,right:1500})});
    assert.equal(check({shot,final:true}).ready,false,'Seat above viewport is not ready');
    nodes.set('[data-model-part="Seat"]',seat);
    for(const selector of ['[data-model-parts] h3','[data-model-part="Glass"]']) {
      const value=nodes.get(selector);
      nodes.set(selector,{...value,getBoundingClientRect:()=>({top:850,bottom:1000,left:1000,right:1500})});
      assert.equal(check({shot,final:true}).ready,false,'all four rows and Parts heading must be framed');
      nodes.set(selector,value);
    }
    for(const level of [1,2]) {
      const selector=`[data-model-level="${level}"]`;
      nodes.set(selector,{...node,disabled:true});
      assert.equal(check({shot,final:true}).ready,false,'initial empty progress is not finished levels');
      nodes.set(selector,{...node,disabled:false});
    }
  }
  if(shot==='twin-post-card') {
    for(const selection of [{kind:'porch',id:'post:front-porch:0'},
        {kind:'porch_post',id:'post:front-porch:1'},null]) {
      window.__twinEditor.selection=()=>selection;
      assert.equal(check({shot,final:true}).ready,false,'must select the first porch post');
    }
    window.__twinEditor.selection=()=>({kind:'porch_post',id:'post:front-porch:0'});
    nodes.set('#piece-card h3',{...node,textContent:'Post 2'});
    assert.equal(check({shot,final:true}).ready,false,'card must name Post 1');
    nodes.set('#piece-card h3',{...node,textContent:'Post 1'});
    nodes.delete('[data-scene-id="post:front-porch:1"]');
    assert.equal(check({shot,final:true}).ready,false,'sibling Post 2 row must exist');
    nodes.set('[data-scene-id="post:front-porch:1"]',{getClientRects:()=>[]});
    assert.equal(check({shot,final:true}).ready,false,'sibling Post 2 row must be visible');
    nodes.set('[data-scene-id="post:front-porch:1"]',node);
    nodes.delete('#piece-card');
    assert.equal(check({shot,final:true}).ready,false,'selected post must have a visible card');
    nodes.set('#piece-card',node);
  }
  if(shot==='board') {
    const sheet = nodes.get('[data-board-sheet]');
    const screen = nodes.get('[data-board-screen="0"]');
    const heroImg = nodes.get('[data-board-screen="0"] .chf-board-hero img');
    nodes.set('[data-board-sheet]', {...sheet, hidden:true});
    assert.equal(check({shot,final:true}).ready,false,'hidden board sheet is not ready');
    nodes.set('[data-board-sheet]', {...sheet, getAttribute:()=>'1'});
    assert.equal(check({shot,final:true}).ready,false,'look 1 must be the active screen');
    nodes.set('[data-board-sheet]', sheet);
    nodes.set('[data-board-screen="0"]', {...screen, hidden:true});
    assert.equal(check({shot,final:true}).ready,false,'look 1 screen must be visible');
    nodes.set('[data-board-screen="0"]', screen);
    nodes.set('[data-board-screen="0"] .chf-board-hero img', {...heroImg, complete:false});
    assert.equal(check({shot,final:true}).ready,false,'hero image must finish loading');
    nodes.set('[data-board-screen="0"] .chf-board-hero img', {...heroImg, naturalWidth:0});
    assert.equal(check({shot,final:true}).ready,false,'hero image must have naturalWidth > 0');
    nodes.set('[data-board-screen="0"] .chf-board-hero img', heroImg);
    nodes.set('[data-board-screen="0"] [data-board-img-placeholder]', node);
    assert.equal(check({shot,final:true}).ready,false,'broken image placeholder is not ready');
    nodes.delete('[data-board-screen="0"] [data-board-img-placeholder]');
  }
  if(shot==='board_search_only') {
    const checkNote = nodes.get('[data-board-screen="1"] [data-board-check-note]');
    const missingNote = nodes.get('[data-board-screen="1"] [data-board-missing]');
    nodes.delete('[data-board-screen="1"] [data-board-check-note]');
    assert.equal(check({shot,final:true}).ready,false,'search-only shot requires check note');
    nodes.set('[data-board-screen="1"] [data-board-check-note]', {...checkNote, textContent:'Other note'});
    assert.equal(check({shot,final:true}).ready,false,'search-only check note must say Couldn\'t open the page');
    nodes.set('[data-board-screen="1"] [data-board-check-note]', checkNote);
    nodes.delete('[data-board-screen="1"] [data-board-missing]');
    assert.equal(check({shot,final:true}).ready,false,'search-only shot requires missing line');
    nodes.set('[data-board-screen="1"] [data-board-missing]', missingNote);
  }
  if(shot==='board_photo_viewer') {
    const viewer = nodes.get('[data-board-viewer]');
    const viewerImg = nodes.get('[data-board-viewer] img');
    nodes.delete('[data-board-viewer]');
    assert.equal(check({shot,final:true}).ready,false,'photo viewer must be open');
    nodes.set('[data-board-viewer]', viewer);
    nodes.set('[data-board-viewer] img', {...viewerImg, naturalWidth:0});
    assert.equal(check({shot,final:true}).ready,false,'photo viewer image must load');
    nodes.set('[data-board-viewer] img', viewerImg);
  }
  if(shot==='board_mixed_shapes') {
    const roles = nodes.get('[data-board-screen="2"] .chf-board-slot-role');
    nodes.set('[data-board-screen="2"] .chf-board-slot-role', [...roles, {...node, textContent:'Dress'}]);
    assert.equal(check({shot,final:true}).ready,false,'separates option must not show a Dress row');
    nodes.set('[data-board-screen="2"] .chf-board-slot-role', roles.slice(0, 3));
    assert.equal(check({shot,final:true}).ready,false,'separates option requires Top, Skirt, Tights, Shoes');
    nodes.set('[data-board-screen="2"] .chf-board-slot-role', roles);
    nodes.set('[data-board-screen="2"] [data-board-img-placeholder]', node);
    assert.equal(check({shot,final:true}).ready,false,'separates option must not show broken image placeholders');
    nodes.delete('[data-board-screen="2"] [data-board-img-placeholder]');
  }
  if(shot==='board_tray_partial') {
    const line = nodes.get('[data-board-tray-line]');
    const btn = nodes.get('[data-board-find-more]');
    nodes.set('[data-board-tray-line]', {...line, textContent:'Kept 1 of 3 pieces.'});
    assert.equal(check({shot,final:true}).ready,false,'partial tray requires exact 2 of 3 line');
    nodes.set('[data-board-tray-line]', line);
    nodes.set('[data-board-find-more]', {...btn, textContent:'Keep looking'});
    assert.equal(check({shot,final:true}).ready,false,'partial tray requires Find more label');
    nodes.set('[data-board-find-more]', btn);
  }
  if(shot==='board_tray_complete') {
    const line = nodes.get('[data-board-tray-line]');
    const buy = nodes.get('[data-board-tray-buy]');
    nodes.set('[data-board-tray-line]', {...line, textContent:'Kept 3 pieces'});
    assert.equal(check({shot,final:true}).ready,false,'complete parent tray requires Your look: 3 pieces line');
    nodes.set('[data-board-tray-line]', line);
    nodes.set('[data-board-tray-buy]', {...buy, textContent:'Ask a parent to buy'});
    assert.equal(check({shot,final:true}).ready,false,'complete parent tray requires Buy this look button');
    nodes.set('[data-board-tray-buy]', buy);
  }
  if(shot==='board_tray_complete_child') {
    const line = nodes.get('[data-board-tray-line]');
    const ask = nodes.get('[data-board-ask-buy]');
    nodes.set('[data-board-tray-line]', {...line, textContent:'Kept 3 pieces'});
    assert.equal(check({shot,final:true}).ready,false,'complete child tray requires Your look: 3 pieces line');
    nodes.set('[data-board-tray-line]', line);
    nodes.set('[data-board-ask-buy]', {...ask, textContent:'Buy this look'});
    assert.equal(check({shot,final:true}).ready,false,'complete child tray requires Ask a parent to buy button');
    nodes.set('[data-board-ask-buy]', ask);
  }
  if(shot==='board_search_over_month') {
    const btn = nodes.get('[data-board-find-more]');
    nodes.set('[data-board-find-more]', {...btn, textContent:'Find more'});
    assert.equal(check({shot,final:true}).ready,false,'over-month shot requires monthly research limit label');
    nodes.set('[data-board-find-more]', btn);
  }
  if(shot.startsWith('path_widths')) {
    if(shot === 'path_widths') {
      nodes.delete('.editor-handle-path_width');
      assert.equal(check({shot,final:true}).ready,false,'selected driveway requires visible grips');
      nodes.set('.editor-handle-path_width',node);
      nodes.set('#piece-card [aria-label="Point 3 (ft)"]',{...node,value:'10'});
      assert.equal(check({shot,final:true}).ready,false,'apron width must be visible');
      nodes.set('#piece-card [aria-label="Point 3 (ft)"]',{...node,value:'18'});
    } else {
      window.__editor.selected = () => ({pieceId:'demo-driveway-widths'});
      assert.equal(check({shot,final:true}).ready,false,'overview and close-ups have no selected piece');
      window.__editor.selected = () => null;
    }
  }
  if(shot==='twin-porch-corners') {
    for(const selector of ['.editor-handle-porch_insert','.editor-handle-joint']) {
      nodes.delete(selector);assert.equal(check({shot,final:true}).ready,false,'corner handles required');nodes.set(selector,node);
    }
    const card=nodes.get('#piece-card');nodes.set('#piece-card',{...node,textContent:''});
    assert.equal(check({shot,final:true}).ready,false,'corner hint required');nodes.set('#piece-card',card);
    window.__editor.selected=()=>({pieceId:'rm1'});
    assert.equal(check({shot,final:true}).ready,false,'demo porch selection required');
    window.__editor.selected=()=>({pieceId:'front-porch'});
  }
  if(shot==='twin-porch-stairs') {
    for(const selector of ['#piece-card [aria-label="Width (ft)"]',
        '.editor-handle-porch_stair_middle','.editor-handle-porch_stair_end']) {
      const original=nodes.get(selector);nodes.delete(selector);
      assert.equal(check({shot,final:true}).ready,false,'stair shot requires its card and handles');
      nodes.set(selector,original);
    }
    for(const selection of [{kind:'porch',pieceId:'front-porch'},
        {kind:'porch_stair',pieceId:'pstair:front-porch:1'},null]) {
      window.__editor.selected=()=>selection;
      assert.equal(check({shot,final:true}).ready,false,'stair shot requires the selected demo stair');
    }
    window.__editor.selected=()=>({kind:'porch_stair',pieceId:'pstair:front-porch:0'});
  }
  if(shot==='twin-posts') {
    nodes.delete('#piece-card button');
    assert.equal(check({shot,final:true}).ready,false,'posts shot requires the actual action');
    nodes.set('#piece-card button',postsButton);
  }
  if(shot==='twin-room-focus') {
    window.__twinEditor.selection = () => ({room:null});
    assert.equal(check({shot,final:true}).ready,false,'room-focus shot requires focused room');
    window.__twinEditor.selection = () => ({room:'srm1'});
    assert.equal(check({shot,final:true}).ready,false,'room-focus shot requires Living room id rm1');
    window.__twinEditor.selection = () => ({room:'rm1'});
    nodes.delete('#piece-card button');
    assert.equal(check({shot,final:true}).ready,false,'room-focus shot requires visible Leave room button');
    nodes.set('#piece-card button',{...node, textContent:'Focus room'});
    assert.equal(check({shot,final:true}).ready,false,'room-focus shot requires Leave room label');
    nodes.set('#piece-card button',leaveRoomButton);
  }
  if(shot==='twin-awning-garden') {
    window.__twin.state.time = 'night';
    assert.equal(check({shot,final:true}).ready,false,'awning-garden shot requires daylight');
    window.__twin.state.time = 'auto';
    window.__twin.plan.buildings[0].roofs = [];
    assert.equal(check({shot,final:true}).ready,false,'awning-garden shot requires demo-awning');
    window.__twin.plan.buildings[0].roofs = [{id:'demo-awning'}];
  }
  if(shot==='twin-downspout-hand') {
    nodes.delete('#piece-card .editor-downspout-note');
    assert.equal(check({shot,final:true}).ready,false,'downspout-hand shot requires Placed by hand note');
    nodes.set('#piece-card .editor-downspout-note', placedNote);
    nodes.delete('.editor-handle-downspout');
    assert.equal(check({shot,final:true}).ready,false,'downspout-hand shot requires visible downspout handle');
    nodes.set('.editor-handle-downspout', node);
  }
  if(shot==='twin-eave-streams') {
    window.__twin.eaves.data.pours = [{}];
    assert.equal(check({shot,final:true}).ready,false,'eave-streams shot requires gutters off (no pours)');
    window.__twin.eaves.data.pours = [];
    window.__twin.weather.rate = 0;
    assert.equal(check({shot,final:true}).ready,false,'eave-streams shot requires heavy rain');
    window.__twin.weather.rate = 1;
  }
  if(shot==='twin-lit-models') {
    window.__twin.bake.fresh = () => [];
    assert.equal(check({shot,final:true}).ready,false,'lit-models shot requires fresh baked lamp');
    window.__twin.bake.fresh = () => ['light.demo_floor_lamp', 'object:synth-house:demo-twin-lamp'];
    window.__twin.bake.models.stats = () => ({bricks:0});
    assert.equal(check({shot,final:true}).ready,false,'lit-models shot requires lit model bricks');
    window.__twin.bake.models.stats = () => ({bricks:4});
    window.__twin.state.time = 'day';
    assert.equal(check({shot,final:true}).ready,false,'lit-models shot requires night clock');
    window.__twin.state.time = 'night';
    window.__twin.levels.snapshot = () => ({level:'house'});
    assert.equal(check({shot,final:true}).ready,false,'lit-models shot requires floor view');
    window.__twin.levels.snapshot = () => ({level:'floor'});
  }
  if(shot==='twin-lamp-models') {
    window.__twin.bake.fresh = () => ['light.demo_floor_lamp'];
    assert.equal(check({shot,final:true}).ready,false,'lamp-models shot requires baked lamp object');
    window.__twin.bake.fresh = () => ['object:synth-house:demo-twin-lamp'];
    assert.equal(check({shot,final:true}).ready,false,'lamp-models shot requires baked wall sconce');
    window.__twin.bake.fresh = () => ['light.demo_floor_lamp', 'object:synth-house:demo-twin-lamp'];
    window.__twin.state.time = 'day';
    assert.equal(check({shot,final:true}).ready,false,'lamp-models shot requires night clock');
    window.__twin.state.time = 'night';
  }
  if(shot==='library-model-pieces') {
    const thumbs = nodes.get('[data-piece-grid] .piece-grid-thumb');
    nodes.set('[data-piece-grid] .piece-grid-thumb', [{...thumbs[0], naturalWidth:0}, ...thumbs.slice(1)]);
    assert.equal(check({shot,final:true}).ready,false,'piece grid requires rendered thumbnails');
    nodes.set('[data-piece-grid] .piece-grid-thumb', thumbs);
    nodes.delete('[data-piece-grid]');
    assert.equal(check({shot,final:true}).ready,false,'piece grid dialog must be open');
    nodes.set('[data-piece-grid]', node);
  }
  for (const blocker of ['#panel-enrol', '#screen-login', '#pin-modal', '[x-data="adminGate()"] .fixed.inset-0']) {
    nodes.set(blocker,node);
    assert.equal(check({shot,final:true}).blocked, true, shot+' '+blocker);
    nodes.delete(blocker);
  }
  nodes.set('#panel-enrol',{getClientRects:()=>[]});
  assert.equal(check({shot,final:true}).blocked,false,shot+' hidden overlay');
  location.pathname='/account/login';
  assert.equal(check({shot,final:true}).ready,false,shot+' wrong route');
}
console.log('all sixteen surfaces reject visible pairing/sign-in overlays and wrong routes');
'''
        code, output = run_node(driver, {'root': ROOT.as_posix(), 'guard': SURFACE_STATE, 'shots': shots})
        self.assertEqual(code, 0, output)

    def test_surface_guards_reject_overlays(self):
        self._run_surface_guard_driver(NAMES)

    def test_study_surface_guards(self):
        self._run_surface_guard_driver(['study-unit', 'study-unit-covers', 'study-test'])

    def test_library_parts_frame_scrolls_actual_container(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools.demo_capture import LIBRARY_PARTS_FRAME, SURFACE_STATE
        from twin_editor_dom import PRELUDE, run_node
        driver = PRELUDE + r'''
const frame = new Function('return ('+input.frame+')')();
const check = new Function('return ('+input.guard+')')();
window.innerWidth=1600; window.innerHeight=900;
globalThis.location={pathname:'/house/library'};
const root={scrollTop:0,parentElement:null}; document.scrollingElement=root;
const right={parentElement:root,overflowY:'visible',scrollTop:0,scrollHeight:2200,clientHeight:760,
  getBoundingClientRect:()=>({top:100,bottom:860,left:950,right:1550})};
const node={getClientRects:()=>[{}]};
const contentNode=(top,height)=>({...node,parentElement:right,
  getBoundingClientRect:()=>({top:top-root.scrollTop-right.scrollTop,
    bottom:top+height-root.scrollTop-right.scrollTop,left:1000,right:1500})});
const heading=contentNode(1000,24);
const parts={parentElement:right,querySelector:s=>s==='h3'?heading:null};
const nodes=new Map([
  ['[data-model-parts]',parts],['[data-model-parts] h3',heading],
  ['[data-library-tab="models"][aria-selected="true"]',node],
  ['canvas[aria-label="Orbit model preview with 6 ft scale figure"]',node],
  ['[data-model-progress]',{...node,textContent:''}],
  ['[data-model-level="1"]',{...node,disabled:false}],
  ['[data-model-level="2"]',{...node,disabled:false}],
]);
for(const [i,key] of ['Seat','Frame','Cushion','Glass'].entries()) nodes.set(`[data-model-part="${key}"]`,{
  ...contentNode(1040+i*160,140),textContent:key==='Seat'?'Seat Demo teak':'original',
});
document.querySelector=s=>nodes.get(s)||null; document.querySelectorAll=()=>[];
document.getElementById=id=>id==='top-nav-bar'?{getBoundingClientRect:()=>({bottom:64})}:null;
globalThis.getComputedStyle=e=>({visibility:'visible',display:'block',overflowY:e.overflowY||'visible'});
const spec={shot:'library-models',final:true};
assert.equal(check(spec).ready,false,'parts initially below fold');
frame();
assert.equal(root.scrollTop,920,'current Library CSS scrolls the document, not the unbounded aside');
assert.equal(right.scrollTop,0);
assert.equal(check(spec).ready,true,'heading and all rows must fit after scrolling');
root.scrollTop=0; right.overflowY='auto';
assert.equal(check(spec).ready,false,'nested-container case starts clipped');
frame();
assert.equal(root.scrollTop,0,'nested scrollbar must not scroll the document');
assert.equal(right.scrollTop,884);
assert.equal(check(spec).ready,true,'rows must also fit a real containing scroll panel');
console.log('actual Parts framing script scrolls the document or nearest scroll panel');
'''
        code, output = run_node(driver, dict(root=ROOT.as_posix(), frame=LIBRARY_PARTS_FRAME, guard=SURFACE_STATE))
        self.assertEqual(code, 0, output)

    def test_readiness_timeout_names_shot(self):
        sys.path.insert(0, str(ROOT))
        from tools.demo_capture import _wait_surface
        from playwright.sync_api import TimeoutError as BrowserTimeout
        from unittest.mock import Mock
        page = Mock()
        page.wait_for_function.side_effect = BrowserTimeout('timeout')
        with self.assertRaisesRegex(RuntimeError, r'wall-board: board never became ready \(12000 ms\)'):
            _wait_surface(page, 'wall-board')
        with self.assertRaisesRegex(RuntimeError, r'library-models: model library never became ready \(60000 ms\)'):
            _wait_surface(page, 'library-models')
        self.assertEqual(page.wait_for_function.call_args.kwargs['timeout'], 60000)
        page.wait_for_function.side_effect = None
        page.evaluate.return_value = {'blocked': True, 'ready': True}
        with self.assertRaisesRegex(RuntimeError, 'twin-overview: sign-in or pairing screen'):
            _wait_surface(page, 'twin-overview')

    def test_settle_executes_and_bounds_promises(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools.demo_capture import _settle, _ready_evaluate
        from twin_editor_dom import PRELUDE, run_node
        def record(dynamic_weather):
            scripts = []
            class Recorder:
                def evaluate(self, source, arg=None):
                    scripts.append([source, arg])
                def wait_for_function(self, source):
                    scripts.append([source, None])
            _settle(Recorder(), twin=True, dynamic_weather=dynamic_weather)
            return scripts
        strict_scripts = record(False)
        tolerant_scripts = record(True)
        bounded = []
        class BoundRecorder:
            def evaluate(self, source, arg=None):
                bounded.append(source)
        _ready_evaluate(BoundRecorder(), 'new Promise(() => {})')
        driver = PRELUDE + r'''
document.fonts = {ready:Promise.resolve()};
let compileCalls = 0, frameTick = 0, rafAlive = true;
const makeTwin = (callsFn, trisFn) => ({
  ready:true, stats:()=>({triangles:100}), scene:{}, camera:{},
  renderer3:{
    info:{programs:[1, 2], get render(){ return {calls: callsFn(frameTick), triangles: trisFn(frameTick)}; }},
    compileAsync:async()=>{ compileCalls++; },
  },
});
globalThis.requestAnimationFrame = callback => { if (rafAlive) setTimeout(() => { if (rafAlive) { frameTick++; callback(); } }, 1); };

async function runScripts(scripts, timeoutOverride = null) {
  for (const [source, arg] of scripts) {
    const value = new Function('return (' + source + ')')();
    if (typeof value === 'function') await value(timeoutOverride ?? arg);
    else assert.equal(value, true);
  }
}

// 1. Strict path settles with exact counts and runs compileAsync.
window.__twin = makeTwin(() => 100, () => 10000);
await runScripts(input.strict);
assert.equal(compileCalls, 1, 'strict _settle must run compileAsync');

// 2. Dynamic-weather path settles under <=2% jitter on calls/triangles and runs compileAsync.
window.__twin = makeTwin(t => (t % 2 ? 100 : 101), t => (t % 2 ? 10000 : 10150));
await runScripts(input.tolerant);
assert.equal(compileCalls, 2, 'dynamic_weather _settle must still run compileAsync');

// 3. Dynamic-weather path rejects >2% draw/triangle swings (must not settle).
window.__twin = makeTwin(t => (t % 2 ? 100 : 110), () => 10000);
await assert.rejects(runScripts([input.tolerant[2]], 80), /readiness exceeded 80 ms/);

// 4. Strict path still rejects small 1% jitter (exact signature preserved for existing shots).
window.__twin = makeTwin(t => (t % 2 ? 100 : 101), () => 10000);
await assert.rejects(runScripts([input.strict[2]], 80), /readiness exceeded 80 ms/);

await assert.rejects(new Function('return (' + input.bounded + ')')()(20), /readiness exceeded 20 ms/);
rafAlive = false;
console.log('actual font/scene/shader readiness scripts settle, enforce 2% tolerance, and run compileAsync');
'''
        code, output = run_node(driver, dict(root=ROOT.as_posix(), strict=strict_scripts,
                                             tolerant=tolerant_scripts, bounded=bounded[0]))
        self.assertEqual(code, 0, output)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=ROOT.parent,
                              text=True, capture_output=True, timeout=35)

    def test_first_person_demo_mounts_with_visible_passage_arrow(self):
        sys.path.insert(0, str(ROOT))
        from tools.demo_seed import first_person_demo_model
        from services.twin_model_bridge import flatten
        from twin_editor_dom import PRELUDE, run_node
        driver = PRELUDE + r"""
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const host=new Element();document.body.append(host);
const v=await mountTwin(host,{plan:input.plan,kit:{materials:{}},tier:'low',bake:false});
try {
 v.levels.go({building:'synth-house',room:'rm1'},{immediate:true,face:[1,0]});for(let i=0;i<4;i++){v.render();tick();} // one arrow is checked per frame once the camera rests
 assert.equal(v.camera.fov,60);assert.equal(v.camera.near,.05);
 const button=host.querySelector('[data-level-link="fp-storage"]');
 assert.ok(button&&!button.hidden,'passage arrow is visible in the captured pose');
 assert.equal(button.textContent,'Storage');
} finally {v.dispose();}
"""
        code, output = run_node(driver, dict(root=ROOT.as_posix(), plan=flatten(first_person_demo_model())))
        self.assertEqual(code, 0, output)

    def test_list(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        # NAMES also names the DOM fixtures in the surface-guard driver. The
        # CLI inventory includes later shots with their own focused tests.
        inventory = list(NAMES)
        inventory.remove('twin-grade-marks-close')
        inventory.insert(inventory.index('twin-garage-link'), 'twin-water-drive')
        inventory.insert(inventory.index('path_widths_overview'), 'twin-porch-ends')
        inventory.extend(['study-test-eve', 'study-test-eve-school', 'study-standards', 'study-standards-unit', 'usage-privacy', 'twin-porch-screened', 'twin-porch-door', 'twin-porch-fireplace', 'twin-room-fireplace', 'twin-room-fireplace-card', 'twin-room-fireplace-lamp', 'twin-room-fireplace-lamp-close', 'twin-yard-fireplace', 'twin-kitchen', 'twin-kitchen-card', 'twin-kitchen-hood', 'twin-kitchen-panels', 'twin-kitchen-appliances', 'twin-kitchen-end-pantry', 'twin-kitchen-models', 'twin-kitchen-fixtures', 'twin-kitchen-fixtures-card', 'twin-island', 'twin-kitchen-table', 'twin-island-card', 'twin-built-ins', 'twin-built-ins-card', 'twin-built-ins-picker', 'twin-mudroom', 'twin-ortho-views', 'twin-ortho-views-3d', 'twin-ortho-views-top', 'twin-ortho-views-left', 'twin-scene-search', 'twin-slow-frame-guard', *demo.VIEW_MODE_STILLS, 'twin-gizmo', *demo.GIZMO_STILLS])
        inventory.insert(inventory.index('twin-gizmo-overview'), 'twin-window-types')
        inventory.insert(inventory.index('twin-window-types'), 'twin-shutters')
        at = inventory.index('twin-porch-screened')
        inventory[at:at] = ['twin-stairs-stacked', 'twin-stairs-stacked-before', 'twin-stairs-railings', 'twin-stairs-railings-close', 'twin-stairs-railings-before']
        inventory.insert(inventory.index('twin-gizmo-overview'), 'twin-robot-mower')
        inventory.insert(inventory.index('twin-gizmo-overview'), 'twin-mowing-zone-editor')
        inventory.insert(inventory.index('twin-gizmo-overview'), 'twin-cleaning-map')
        inventory.insert(inventory.index('twin-gizmo-overview'), 'twin-robot-card')
        inventory.insert(inventory.index('twin-gizmo-overview'), 'twin-mowing-mode')
        inventory.insert(inventory.index('twin-gizmo-overview'), 'twin-mowing-coverage')
        inventory.insert(inventory.index('twin-gizmo-overview'), 'twin-mower-equipment-editor')
        inventory.extend(['argyle-home', 'argyle-home-day', 'argyle-home-family-day', 'argyle-home-week', 'argyle-home-family-week', 'argyle-home-chores', 'argyle-home-drives', 'argyle-home-dinner', 'argyle-home-fun', 'argyle-fun-screen', 'argyle-home-project-board', 'argyle_home_built', 'argyle_home_offer', 'argyle-phone-action'])
        inventory.extend(['house-learned', 'argyle-home-house-ask'])
        inventory.extend(['argyle-home-mission-ask', 'argyle-home-board-ready'])
        inventory.extend(['argyle-rich-map', 'argyle-rich-map-204', 'argyle-rich-event', 'argyle-rich-dish',
                          'argyle-rich-dish-empty', 'argyle-rich-board', 'argyle-rich-person'])
        inventory.extend(['library-anchor-rotation', 'library-default-mount'])
        inventory.extend(['twin-first-person', *(s for s in demo.FIRST_PERSON_STILLS if s != 'twin-first-person')])
        inventory.extend(demo.LINE_CORNER_STILLS)
        inventory.extend(demo.SHADE_MATCH_STILLS)
        inventory.extend(demo.LIGHT_ON_MODEL_STILLS)
        inventory.extend(['twin-tv-glow', *demo.TV_GLOW_STILLS])
        inventory.extend(['twin-editor-light-preview', *demo.EDITOR_LIGHT_PREVIEW_STILLS])
        inventory.extend(['twin-camera-live', 'twin-security-cameras'])
        inventory.extend(['twin-speaker', 'twin-speaker-playing', 'twin-speaker-idle'])
        inventory.extend(demo.SKY_ORBIT_STILLS)
        inventory.append('library-models-online')
        inventory.extend(demo.FIRE_SHOTS)
        inventory.append('library-plants')
        inventory.append('twin-plant-species')
        inventory.extend(['twin-bed-mix', 'library-mixes', 'twin-bed-card'])
        inventory.extend(['twin-sound', 'twin-sound-wall'])
        inventory.append('twin-neighbourhood')
        inventory.append('twin-neighbourhood-mix')
        inventory.extend(demo.FIREPLACE_MODEL_SHOTS)
        inventory.extend(demo.ALPHA_STONE_STILLS)
        inventory.extend(['twin-publish-draft', 'twin-editor-pc-bake', 'config-bake-runner', 'twin-bake-runner'])
        inventory.append('twin-grade-marks-close')
        inventory.extend(demo.REFERENCE_SLOPE_SHOTS)
        inventory.extend(demo.WALL_FIT_SHOTS)
        at=inventory.index('twin-room-fireplace')
        inventory[at:at]=demo.PIECE_HOST_SHOTS
        inventory.extend(['double-booked', 'double-booked-phone', 'double-booked-dashboard'])
        self.assertEqual(list(demo.SURFACE_LABELS), inventory)
        self.assertEqual(demo.SURFACE_LABELS['library-models'], 'model library')
        self.assertEqual(demo.SURFACE_LABELS['library-anchor-rotation'], 'Library anchor rotation')
        self.assertEqual(demo.SURFACE_LABELS['twin-post-card'], 'patio post card')
        self.assertEqual(demo.SURFACE_LABELS['board'], 'presentation board')
        self.assertEqual(demo.SURFACE_LABELS['board_search_only'], 'board from search')
        self.assertEqual(demo.SURFACE_LABELS['board_photo_viewer'], 'board photo viewer')
        self.assertEqual(demo.SURFACE_LABELS['board_mixed_shapes'], 'mixed-shapes board separates option')
        self.assertEqual(demo.SURFACE_LABELS['board_tray_partial'], 'partial kept tray with Find more')
        self.assertEqual(demo.SURFACE_LABELS['board_tray_complete'], 'complete kept tray for parent')
        self.assertEqual(demo.SURFACE_LABELS['board_tray_complete_child'], 'complete kept tray for child')
        self.assertEqual(demo.SURFACE_LABELS['board_search_over_month'],
                         'board Find more over monthly research limit')
        self.assertEqual(demo.SURFACE_LABELS['study-unit'], 'study unit')
        self.assertEqual(demo.SURFACE_LABELS['study-unit-covers'], 'study unit covers')
        self.assertEqual(demo.SURFACE_LABELS['study-test'], 'study practice test')
        self.assertEqual(demo.SURFACE_LABELS['library-model-pieces'], 'library model pieces')
        self.assertEqual(demo.SURFACE_LABELS['twin-lamp-models'], 'lamp models')
        self.assertEqual(demo.SURFACE_LABELS['twin-garage-link'], 'garage entity card')
        self.assertEqual(demo.SURFACE_LABELS['twin-flat-ceiling'], 'flat ceiling switch')
        self.assertEqual(demo.SURFACE_LABELS['twin-stairwell-ceiling'], 'stairwell ceiling choice')
        expected = [*demo.SHOTS, *(f'{name} (opt-in)' for name in demo.OPT_IN_SHOTS)]
        result = self.cli('--list')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), expected)
        self.assertEqual(result.stderr, '')

    def test_opt_in_shots_excluded_from_default(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        opt_in = (
            'twin-eave-streams', 'twin-lit-models', 'twin-awning-garden', 'twin-downspout-hand', 'twin-room-focus',
            'library-models', 'twin-post-card', 'board', 'board_search_only', 'board_photo_viewer',
            'board_mixed_shapes', 'board_tray_partial', 'board_tray_complete',
            'board_tray_complete_child', 'board_search_over_month',
            'study-unit', 'study-unit-covers', 'study-test', 'library-model-pieces', 'twin-lamp-models',
            'twin-first-person', 'twin-garage-link', 'twin-flat-ceiling', 'path_widths', 'twin-porch-corners', 'twin-porch-stairs', 'twin-stairwell-ceiling', 'twin-gizmo',
        )
        for name in opt_in:
            self.assertNotIn(name, demo.SHOTS)
            self.assertIn(name, demo.OPT_IN_SHOTS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, 'capture') as cap:
            self.assertEqual(demo.main(['--out', out]), 0)
            self.assertEqual(cap.call_args.args[1], list(demo.SHOTS))
            for name in opt_in:
                cap.reset_mock()
                self.assertEqual(demo.main(['--out', out, '--shot', name]), 0)
                self.assertEqual(cap.call_args.args[1], [name])

    def test_list_ignores_timeout(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        expected = [*demo.SHOTS, *(f'{name} (opt-in)' for name in demo.OPT_IN_SHOTS)]
        for value in ('10', 'abc'):
            with self.subTest(value=value):
                result = self.cli('--list', '--timeout', value)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), expected)
                self.assertEqual(result.stderr, '')

    def test_invalid_timeout(self):
        for value in ('10', '601', 'abc', '170.5'):
            with self.subTest(value=value):
                result = self.cli('--out', 'unused', '--timeout', value)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, '')
                self.assertEqual(len(result.stderr.splitlines()), 1)
                self.assertTrue(result.stderr.startswith('demo_capture: '), result.stderr)
                self.assertIn('--timeout', result.stderr)

    def test_timeout_reaches_worker_deadline(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        for arguments, seconds in (([], 82), (['--timeout', '170'], 170),
                                   (['--timeout', '30'], 30), (['--timeout', '600'], 600)):
            with self.subTest(seconds=seconds), tempfile.TemporaryDirectory() as out:
                process = Mock()
                process.communicate.side_effect = subprocess.TimeoutExpired('worker', seconds)
                process.poll.return_value = None
                errors = io.StringIO()
                with patch.object(demo.subprocess, 'Popen', return_value=process), \
                     patch.object(demo, 'process_tree', return_value=nullcontext(None)), \
                     patch.object(demo, '_resume_worker'), \
                     patch.object(demo.os, 'killpg', create=True), redirect_stderr(errors):
                    result = demo.main(['--out', out, '--shot', 'my-day', *arguments])
                process.communicate.assert_called_once_with(b'1', timeout=seconds)
                process.wait.assert_called_once_with(timeout=5)
                self.assertEqual(result, 1)
                self.assertEqual(errors.getvalue(), f'demo_capture: capture exceeded {seconds} seconds\n')

    def test_unknown_shot(self):
        with tempfile.TemporaryDirectory() as out:
            result = self.cli('--out', out, '--shot', 'not-a-shot')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, '')
        self.assertEqual(len(result.stderr.splitlines()), 1)
        self.assertTrue(result.stderr.startswith('demo_capture: '), result.stderr)

    def test_argument_error(self):
        result = self.cli()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(len(result.stderr.splitlines()), 1)
        self.assertTrue(result.stderr.startswith('demo_capture: '))

    def test_worker_failure_cleans_data_and_children(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        original = subprocess.Popen
        # A launch failure can leave a browser grandchild alive. Hold a file
        # open in that grandchild: Windows cannot delete it until the job stops.
        script = r'''
import json, os, pathlib, subprocess, sys, time
sys.stdin.read(1)
data = pathlib.Path(os.environ['CHAUFFEUR_DATA_DIR'])
child = subprocess.Popen([sys.executable, '-c',
    "import pathlib,sys,time; p=pathlib.Path(sys.argv[1]); f=(p/'held').open('w'); (p/'ready').touch(); time.sleep(60)",
    str(data)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
deadline = time.monotonic() + 5
while not (data / 'ready').exists() and time.monotonic() < deadline:
    time.sleep(.02)
assert (data / 'ready').exists()
pathlib.Path(sys.argv[1], 'record.json').write_text(json.dumps({'data': str(data), 'child': child.pid}))
(data / 'capture-error.txt').write_text('simulated launch failure')
sys.exit(1)
'''
        with tempfile.TemporaryDirectory() as out:
            def fake_worker(command, **kwargs):
                return original([sys.executable, '-c', script, out], **kwargs)
            with patch.object(demo.subprocess, 'Popen', fake_worker):
                with self.assertRaisesRegex(RuntimeError, 'simulated launch failure'):
                    demo.capture(out, ['my-day'])
            record = json.loads((Path(out) / 'record.json').read_text())
            self.assertFalse(Path(record['data']).exists())
            if os.name == 'nt':
                import ctypes
                from ctypes import wintypes as W
                kernel = ctypes.WinDLL('kernel32', use_last_error=True)
                kernel.OpenProcess.argtypes, kernel.OpenProcess.restype = [W.DWORD, W.BOOL, W.DWORD], W.HANDLE
                kernel.GetExitCodeProcess.argtypes = [W.HANDLE, ctypes.POINTER(W.DWORD)]
                kernel.CloseHandle.argtypes = [W.HANDLE]
                handle = kernel.OpenProcess(0x1000, False, record['child'])
                if handle:
                    try:
                        status = W.DWORD()
                        self.assertTrue(kernel.GetExitCodeProcess(handle, ctypes.byref(status)))
                        self.assertNotEqual(status.value, 259, 'grandchild still running')
                    finally:
                        kernel.CloseHandle(handle)

    def test_isolation_and_seed(self):
        # Poison a VALID database in the inherited folder. The child audits all
        # opens as well as proving this member never made it into the new DB.
        with tempfile.TemporaryDirectory() as sentinel:
            poison = Path(sentinel) / 'db.json'
            poison.write_text(json.dumps({'members': {'1': {
                'id': 'sentinel', 'name': 'SENTINEL_DO_NOT_LOAD', 'role': 'parent'}}}), encoding='utf-8')
            before = poison.read_bytes()
            code = r'''
import json, os, pathlib, sys
sys.path.insert(0, str(pathlib.Path.cwd()))
from tools.demo_capture import isolated_data
sentinel = pathlib.Path(os.environ['CHAUFFEUR_DATA_DIR']).resolve()
def audit(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        target = pathlib.Path(os.fsdecode(args[0])).resolve()
        assert target != sentinel and sentinel not in target.parents, 'opened sentinel'
sys.addaudithook(audit)
with isolated_data() as data:
    assert pathlib.Path(data).resolve() != sentinel
    assert pathlib.Path(data).name.startswith('chauffeur_demo_')
    assert not list(pathlib.Path(data).iterdir())
    assert 'HA_BASE_URL' not in os.environ
    from tools.demo_seed import seed, household, synthetic_plan
    seed()
    from services import storage, twin_store
    assert pathlib.Path(storage.DB_PATH).parent == pathlib.Path(data)
    assert 'SENTINEL_DO_NOT_LOAD' not in json.dumps(storage.get_all_members())
    assert [m['name'] for m in storage.get_all_members()] == ['Avery', 'Jordan', 'Pip', 'Milo']
    model = twin_store.current_model()
    assert sum(bool(e.get('gutter')) for b in model['buildings'] for r in b.get('roofs', []) for e in r['edges']) >= 2
    assert len(storage.get_routines()) == 2
    assert len(household()['schedule']['events']) >= 14
    storage.db.close()
assert not pathlib.Path(data).exists(), 'temporary data was not cleaned up'
print('isolated seed passed')
'''
            env = dict(os.environ, CHAUFFEUR_DATA_DIR=sentinel, HA_BASE_URL='sentinel.invalid')
            result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, env=env,
                                    text=True, capture_output=True, timeout=35)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(list(Path(sentinel).iterdir()), [poison])
            self.assertEqual(poison.read_bytes(), before)

    def test_no_fixture_identity_or_sensitive_devices(self):
        sys.path.insert(0, str(ROOT))
        from tools.demo_seed import household, demo_plan, INVENTED_TEXT, visible_strings
        data = dict(household(), plan=demo_plan())
        text = json.dumps(data).casefold()
        visible = visible_strings(data)
        self.assertTrue(INVENTED_TEXT)
        self.assertTrue(visible)
        self.assertTrue(visible <= INVENTED_TEXT, 'seed contains text outside the invented vocabulary')
        self.assertEqual([m['name'] for m in data['members']], ['Avery', 'Jordan', 'Pip', 'Milo'])
        for device in data['devices']:
            for entity, _state, _attrs in device['entities']:
                self.assertIn(entity.split('.')[0], ('light', 'sensor'))
        self.assertNotIn('@', text)

    def test_household_guard_prevents_still(self):
        # Actual seed and screenshot entry point, without a browser. Corrupt
        # each invariant independently and prove screenshot is never called.
        code = r'''
import os, pathlib, sys
from unittest.mock import Mock, patch
from tools import demo_capture as demo
from tools.demo_seed import seed
with demo.isolated_data() as directory:
    data,_=seed()
    data['data_dir']=directory
    from services import storage
    page=Mock()
    page.evaluate.return_value=True
    out=pathlib.Path(directory)
    with patch.object(demo,'_settle'), patch.object(demo,'_assert_surface'):
        demo._save_still(page,'my-day',out,data)
        page.screenshot.assert_called_once()
        page.reset_mock()
        cases=[patch.object(storage,'DB_PATH',str(out.parent/'decoy-db.json')),
               patch.object(storage.db,'path',str(out.parent/'decoy.sqlite3')),
               patch.object(storage,'get_all_members',return_value=storage.get_all_members()[:-1]),
               patch.object(storage,'get_all_members',return_value=storage.get_all_members()+[{'id':'decoy'}])]
        for shot in ('twin-overview', 'twin-eave-streams', 'twin-lit-models', 'twin-awning-garden', 'twin-downspout-hand', 'twin-room-focus'):
            for case in cases:
                with case:
                    try: demo._save_still(page,shot,out,data,True)
                    except RuntimeError as error: assert shot+':' in str(error)
                    else: raise AssertionError('invalid household admitted for ' + shot)
                page.screenshot.assert_not_called()
        page.evaluate.return_value=False
        for shot in ('my-day','plan','wall-board'):
            try: demo._save_still(page,shot,out,data)
            except RuntimeError as error: assert shot+':' in str(error)
            else: raise AssertionError('missing demo content admitted')
            page.screenshot.assert_not_called()
print('per-still household/content guard passed')
'''
        result = subprocess.run([sys.executable, '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_demo_content_predicate(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools.demo_capture import DEMO_CONTENT
        from twin_editor_dom import PRELUDE, run_node
        driver = PRELUDE + r'''
const check = new Function('return ('+input.predicate+')')();
const node={innerText:'Moonkite team practice',getClientRects:()=>[{}]};
document.querySelectorAll=()=>[node];
globalThis.getComputedStyle=()=>({visibility:'visible',display:'block'});
for(const shot of ['my-day','plan','wall-board']) {
  const spec={shot,markers:['Moonkite team practice']};
  node.innerText='Moonkite team practice';
  assert.equal(check(spec),true,shot);
  node.innerText='PLANTED_OTHER_HOUSEHOLD';
  assert.equal(check(spec),false,shot);
  node.innerText='Moonkite team practice'; node.getClientRects=()=>[];
  assert.equal(check(spec),false,shot+' hidden'); node.getClientRects=()=>[{}];
}
'''
        code, output = run_node(driver, dict(root=ROOT.as_posix(), predicate=DEMO_CONTENT))
        self.assertEqual(code, 0, output)

    def test_browser_clock_uses_household_date_and_zone(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from tools import demo_capture as demo
        from tools.demo_seed import household, demo_morning, DEMO_TIMEZONE
        import live_app
        morning = demo_morning(datetime.fromisoformat('2024-01-15T02:30:00+00:00'))
        data = dict(household(morning.date()), capture_time=morning.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        page = Mock()
        page.locator.return_value.is_visible.return_value = False
        served = Mock(port=12345)
        served.browser.return_value = nullcontext(page)
        with patch.object(live_app, 'goto_retry'), patch.object(demo, '_wait_surface'), \
             patch.object(demo, '_save_still'):
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['plan'])
        self.assertEqual(served.browser.call_args.kwargs['timezone_id'], DEMO_TIMEZONE)
        clock = page.clock.set_fixed_time.call_args.args[0]
        self.assertEqual(clock.isoformat(), morning.isoformat())
        self.assertEqual(clock.astimezone(ZoneInfo(DEMO_TIMEZONE)).date().isoformat(), '2024-01-14')
        page.context.route.assert_called_once()
        page.context.route_web_socket.assert_called_once()

    def test_exit_two_preserves_output(self):
        with tempfile.TemporaryDirectory() as out:
            for name in NAMES:
                (Path(out) / (name + '.png')).write_bytes(b'preexisting')
            for arguments in (['--shot','unknown'], ['--timeout','abc']):
                result = self.cli('--out',out,*arguments)
                self.assertEqual(result.returncode,2)
                self.assertTrue(all((Path(out)/(name+'.png')).read_bytes()==b'preexisting' for name in NAMES))

    def test_library_capture_uses_isolated_context_and_non_twin_settle(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import live_app
        now = demo_seed.demo_morning()
        data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, page, context = Mock(), Mock(), Mock()
        page.locator.return_value.is_visible.return_value = False
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served = Mock(port=12345)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(demo_seed, 'seed_library_model', return_value='import-demo') as seed, \
             patch.object(live_app, 'goto_retry') as navigate, \
             patch.object(demo, '_wait_surface'), patch.object(demo, '_assert_surface'), \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['library-models'])
        seed.assert_called_once_with()
        self.assertEqual(desktop.context.browser.new_context.call_args.kwargs['viewport'],
                         dict(width=1600, height=900))
        served.url.assert_called_with('house/library?model=import-demo')
        self.assertIs(navigate.call_args.args[0], page)
        self.assertEqual(page.wait_for_function.call_args.kwargs['arg'], dict(shot='library-models', final=True))
        self.assertGreaterEqual(page.wait_for_function.call_args.kwargs['timeout'], 60000)
        self.assertIn(((demo.LIBRARY_PARTS_FRAME,), {}), page.evaluate.call_args_list)
        save.assert_called_once_with(page, 'library-models', Path('unused'), data, False, before_shot=None)
        page.context.route.assert_called_once()
        page.context.route_web_socket.assert_called_once()

    def test_served_seed_without_browser(self):
        # Exercise the actual worker startup and HTTP routes; replace only the
        # browser capture so the no-browser suite also catches swallowed errors.
        code = r'''
import json, os, pathlib, sys
sys.path.insert(0, str(pathlib.Path.cwd()))
from tools import demo_capture as demo
from tools import demo_seed
from datetime import datetime
evening = datetime.fromisoformat('2024-01-15T02:30:00+00:00')
morning = demo_seed.demo_morning(evening)
demo_seed.demo_morning = lambda instant=None: morning
from urllib.request import Request, urlopen
root = pathlib.Path.cwd()
forbidden = [(root / 'data').resolve(), (root.parent / 'data').resolve()]
def audit(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        target = pathlib.Path(os.fsdecode(args[0])).resolve()
        assert not any(target == folder or folder in target.parents for folder in forbidden), 'opened repository data'
sys.addaudithook(audit)
import requests
outbound = []
def no_outbound(self, method, url, *args, **kwargs):
    outbound.append(url)
    raise AssertionError('demo attempted an external HTTP request')
requests.Session.request = no_outbound
def probe(served, data, token, out, shots):
    from services import storage, twin_store
    from services import arrive_by
    from datetime import datetime, date
    assert datetime.now().date().isoformat() == '2024-01-14'
    assert date.today().isoformat() == '2024-01-14'
    assert arrive_by._dt(evening) is evening, 'original datetime lost its identity under the frozen clock'
    assert data['capture_time'] == '2024-01-14T08:12:00-05:00'
    assert data['schedule']['events'][0]['start'].startswith('2024-01-14')
    assert storage.get_settings()['timezone'] == 'America/New_York'
    assert data['_isolation'].active, 'served app must use the live isolation guard'
    demo._assert_household('wall-board', data)
    panel = storage.get_device_by_token(data['panel_token'])
    assert panel and panel['kind'] == 'panel' and panel['label'] == 'Moonkite demo panel'
    def get(path):
        with urlopen(Request(served.url(path), headers={'X-Member-Token': token}), timeout=15) as response:
            return response.read()
    for path in ['app', 'home?panel=true&kiosk=true', 'house/twin?test=1', 'house/editor?test=1']:
        assert b'<html' in get(path), path
    schedule = json.loads(get('api/schedule'))
    assert len(schedule['events']) == 15, schedule  # five populated days and a two-day quiet run
    assert len(schedule['drivers']) == 2, schedule
    board = json.loads(get('api/home_board'))
    types = {tile['type'] for tile in board['tiles']}
    assert {'drives', 'chores', 'lists'} <= types, types
    assert board['hero'], board
    # Exercise wall APIs with the DEVICE credential alone, as nav.html does.
    for path in ['api/panel/profile', 'api/home_board', 'api/house/twin']:
        with urlopen(Request(served.url(path), headers={'X-Device-Token': data['panel_token'],
                'X-Device-Id': 'demo-panel'}), timeout=15) as response:
            payload = json.load(response)
            assert response.status == 200
    from tools.demo_seed import GUTTER_OUTLET_CAMERA
    from twin_editor_dom import PRELUDE, run_node
    kit = json.loads((root / 'twin_kits/modern_farmhouse.json').read_text())
    kit['manifest'] = {}
    driver = PRELUDE + r"""
const THREE = await import('three');
const {buildTwin} = await import(file('static/twin/twin_generator.js'));
const G = await import(file('static/twin/gutters.js'));
const twin = buildTwin(input.plan,input.kit,'high');
const placement = G.cachedGutterPlacement(input.plan);
assert.ok(placement.runs.length && placement.spouts.length);
let gutterFaces=0;
twin.root.traverse(o=>{gutterFaces+=(o.userData?.snapRanges||[]).filter(r=>r.surfaceKind==='gutter').length;});
assert.ok(gutterFaces>0,'actual rendered gutter/downspout geometry');
const before=G._gutterPlacementStats.calls;
let framed;
window.__twin = {plan:input.plan, eaves:{data:{instances:[]}},
  levels:{go(){}}, controls:{}, setCameraState:value=>framed=value};
window.chfBase = '';
globalThis.location = {href:file('index.html')};
await new Function('return ('+input.camera+')')()(true);
assert.ok(framed, 'dry camera must frame a static downspout');
assert.equal(G._gutterPlacementStats.calls,before,'camera must reuse the renderer placement cache');
const spout=placement.spouts.find(s=>s.id===window.__demoGutterFrame.spout);
assert.ok(spout && spout.mount==='wall' && spout.run.startsWith('synth-house:'));
const camera=new THREE.PerspectiveCamera(38,1600/900,.1,1000);
camera.position.set(...framed.position); camera.lookAt(new THREE.Vector3(...framed.target)); camera.updateMatrixWorld(true);
for (const point of [spout.top,spout.outlet.at]) {
  const p=new THREE.Vector3(...point).project(camera);
  assert.ok(Math.abs(p.x)<.95 && Math.abs(p.y)<.95 && p.z<1,'gutter outlet and full downspout must fit');
}
console.log('served dry twin geometry and cached camera passed');

// Project actual rendered building bounds, including porch, overhangs, gables
// and the separate hip wing. Yard/lot geometry must not dilute this assertion.
const bounds = new THREE.Box3();
twin.root.updateMatrixWorld(true);
for (const group of [...Object.values(twin.groups.levels), twin.groups.roof, twin.groups.gableFull])
  bounds.union(new THREE.Box3().setFromObject(group));
const corners = [bounds.min.x,bounds.max.x].flatMap(x => [bounds.min.y,bounds.max.y].flatMap(y =>
  [bounds.min.z,bounds.max.z].map(z => new THREE.Vector3(x,y,z))));
const overview = new THREE.PerspectiveCamera(38,1600/900,.1,1000);
  // Use exactly the pose passed by the capture command. Leave 15% clear on
  // every side of the usable frame above the 76px panel shelf at 1600x900.
  overview.position.fromArray(input.overview.position);
  overview.lookAt(new THREE.Vector3(...input.overview.target)); overview.updateMatrixWorld(true);
  const width=1600, height=900, navTop=height-76, margin=.15;
  const pixels = corners.map(point => {
    const p=point.clone().project(overview), x=(p.x+1)*width/2, y=(1-p.y)*height/2;
    assert.ok(p.z>-1 && p.z<1, 'overview corner must be in front of the camera');
    assert.ok(x>=width*margin && x<=width*(1-margin), 'complete gables/wing with horizontal margin');
    assert.ok(y>=navTop*margin && y<=navTop*(1-margin), 'complete roof/porch above the shelf with ground margin');
    return [x,y];
  });
  console.log('overview projected pixel bounds',JSON.stringify({
    x:[Math.min(...pixels.map(p=>p[0])),Math.max(...pixels.map(p=>p[0]))],
    y:[Math.min(...pixels.map(p=>p[1])),Math.max(...pixels.map(p=>p[1]))]}));
"""
    code, output = run_node(driver, dict(root=root.as_posix(), plan=payload['plan'], kit=kit,
                                        camera=GUTTER_OUTLET_CAMERA, overview=demo.OVERVIEW_CAMERA), timeout=60)
    assert code == 0, output
    assert not outbound, 'demo must not attempt geocoding or other external HTTP'
    print('seeded HTTP surfaces passed')
demo._capture_pages = probe
try:
    demo._worker(os.environ['CHAUFFEUR_DATA_DIR'], list(demo.SHOTS))
except SystemExit:
    error = pathlib.Path(os.environ['CHAUFFEUR_DATA_DIR']) / 'capture-error.txt'
    print(error.read_text() if error.exists() else 'worker failed', file=sys.stderr)
    raise
'''
        with tempfile.TemporaryDirectory(prefix='chauffeur_demo_http_') as data:
            from tools.demo_isolation import worker_environment
            env = worker_environment(data, dict(os.environ, HA_TOKEN='PLANTED_DECOY',
                                                SUPERVISOR_TOKEN='PLANTED_DECOY', MAPBOX_API_KEY='PLANTED_DECOY'))
            result = subprocess.run([sys.executable, '-I', '-B', '-c', code], cwd=ROOT, env=env,
                                    text=True, capture_output=True, timeout=180)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


    def test_sofa_glb_bytes_unchanged(self):
        import hashlib
        sys.path.insert(0, str(ROOT))
        from tools.demo_seed import demo_sofa_glb
        # Captured from the unmodified seed before adding optional UV buffers.
        payload = demo_sofa_glb()
        self.assertEqual(len(payload), 124888)
        self.assertEqual(hashlib.sha256(payload).hexdigest(),
                         '3b9d5fab14ba54b256602eb861ac8bbdf82b9c7fee88605697de512c8d4fb262')

    def test_library_model_seed_and_browser_parts_stamp(self):
        code = r'''
import base64, json, os, pathlib, struct, sys, tempfile
from unittest.mock import patch
sys.path[:0] = [str(pathlib.Path.cwd()), str(pathlib.Path.cwd() / 'tests')]
from tools.demo_capture import isolated_data
from tools.demo_seed import seed_library_model, INVENTED_TEXT

# Refuse missing/non-demo paths before importing services or writing anything.
os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed_library_model()
except RuntimeError:
    pass
else:
    raise AssertionError('missing demo path accepted')
with tempfile.TemporaryDirectory(prefix='normal_data_') as real_dir:
    os.environ['CHAUFFEUR_DATA_DIR'] = real_dir
    try:
        seed_library_model()
    except RuntimeError:
        pass
    else:
        raise AssertionError('non-demo path accepted')
    assert not list(pathlib.Path(real_dir).iterdir())
    assert 'services.storage' not in sys.modules

with isolated_data() as data:
    from services import storage, twin_imports, twin_library, twin_materials, twin_model_records, twin_store
    # Even a valid demo folder must refuse service paths pointing elsewhere.
    with patch.object(storage, 'DB_PATH', str(pathlib.Path(data).parent / 'db.json')):
        try:
            seed_library_model()
        except RuntimeError as exc:
            assert 'storage' in str(exc)
        else:
            raise AssertionError('non-demo storage accepted')
    with patch.object(twin_store, 'DATA_DIR', str(pathlib.Path(data).parent)):
        try:
            seed_library_model()
        except RuntimeError as exc:
            assert 'twin store' in str(exc)
        else:
            raise AssertionError('non-demo twin store accepted')
    with patch.object(twin_imports, 'create', wraps=twin_imports.create) as create, \
         patch.object(twin_model_records, 'update', wraps=twin_model_records.update) as update, \
         patch.object(twin_materials, 'create', wraps=twin_materials.create) as create_material, \
         patch.object(twin_library, '_urlopen', side_effect=AssertionError('demo material must not download')):
        asset_id = seed_library_model()
    files, label, kind = create.call_args.args
    assert list(files) == ['demo_garden_bench.glb']
    assert label == 'Demo garden bench' and label in INVENTED_TEXT and kind == 'furniture'
    record = twin_model_records.get(asset_id)
    parts = record['parts']
    assert [p['key'] for p in parts] == ['Seat', 'Frame', 'Cushion', 'Glass']
    assert [p['name'] for p in parts] == [p['key'] for p in parts]
    assert [p['has_uv'] for p in parts] == [True, False, True, True]
    assert [p['opaque'] for p in parts] == [True, True, True, False]
    assert record['parts_version'] == 1 and record['revision'] == 3
    create_material.assert_called_once_with({'name': 'Demo teak', 'params': {'tint': '#9a5b2e', 'roughness': 0.6}}, 'avery')
    teak_id = record['materials']['Seat']['material']
    teak = twin_materials.get(teak_id)
    assert teak['name'] == 'Demo teak' and teak['name'] in INVENTED_TEXT
    assert teak['source'] == 'user' and teak['maps'] == {} and teak['created_by'] == 'avery'
    assert teak['params']['tint'] == '#9a5b2e' and teak['params']['roughness'] == 0.6
    assert record['materials'] == {'Seat': {'material': teak_id, 'texture': 'real'}}
    assert update.call_count == 2
    assert update.call_args_list[0].args == (asset_id, {'parts': parts, 'parts_version': 1}, 1)
    assert update.call_args_list[1].args == (asset_id, {'materials': record['materials']}, 2)
    assert twin_imports.get(asset_id)['name'] == label
    payload = files['demo_garden_bench.glb']
    doc = json.loads(payload[20:20 + struct.unpack_from('<I', payload, 12)[0]])
    primitives = doc['meshes'][0]['primitives']
    assert len(primitives) == 4
    assert [m['name'] for m in doc['materials']] == [p['key'] for p in parts]
    assert doc['materials'][0]['pbrMetallicRoughness']['baseColorFactor'] == [0.78, 0.78, 0.76, 1.0]
    assert doc['materials'][3]['alphaMode'] == 'BLEND'
    assert doc['materials'][3]['pbrMetallicRoughness']['baseColorFactor'][3] == 0.35
    bin_start = 28 + struct.unpack_from('<I', payload, 12)[0]
    for primitive, part in zip(primitives, parts):
        attrs = primitive['attributes']
        assert ('TEXCOORD_0' in attrs) == part['has_uv']
        assert doc['accessors'][primitive['indices']]['count'] // 3 == part['triangles'] > 0
        if part['has_uv']:
            uv = doc['accessors'][attrs['TEXCOORD_0']]
            assert uv['type'] == 'VEC2' and uv['count'] == doc['accessors'][attrs['POSITION']]['count']
            offset = bin_start + doc['bufferViews'][uv['bufferView']]['byteOffset']
            values = struct.unpack_from('<' + str(uv['count'] * 2) + 'f', payload, offset)
            assert min(values) == 0 and max(values) == 1
            # Each beveled-box face owns a 6x6 vertex grid spanning the UV square.
            for start in range(0, len(values), 72):
                face = values[start:start + 72]
                assert min(face[::2]) == min(face[1::2]) == 0
                assert max(face[::2]) == max(face[1::2]) == 1
    positions = [doc['accessors'][p['attributes']['POSITION']] for p in primitives]
    width = max(p['max'][0] for p in positions) - min(p['min'][0] for p in positions)
    height = max(p['max'][1] for p in positions) - min(p['min'][1] for p in positions)
    assert 1.4 < width < 1.7 and .85 < height < 1

# Decode the actual GLB in the browser's loader and execute its real stampParts.
from twin_editor_dom import PRELUDE, run_node
driver = PRELUDE + r"""
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const {stampParts} = await import(file('static/twin/model_levels.js'));
const bytes = Uint8Array.from(Buffer.from(input.glb,'base64'));
const parsed = await new GLTFLoader().parseAsync(bytes.buffer,'');
assert.deepEqual(stampParts(parsed.scene), input.parts);
console.log('actual browser loader and stampParts agree with the seeded record');
"""
status, output = run_node(driver, {'root':pathlib.Path.cwd().as_posix(),
                                 'glb':base64.b64encode(payload).decode(), 'parts':parts})
assert status == 0, output
print('library import, revisions, defaults, guards, GLB geometry and browser parts stamp passed')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_post_selection_uses_scene_disclosures(self):
        sys.path.insert(0, str(ROOT))
        from tools.demo_capture import _select_demo_post, _select_demo_porch_stair, _show_demo_post_rows
        events = []
        expanded = set()
        selected = []

        class Row:
            def __init__(self, key):
                self.key = key

            def locator(self, selector):
                if selector == '..':
                    return self
                if selector.startswith('[data-row-disclosure]'):
                    return Disclosure(self.key)
                self.assert_select(selector)
                return self

            def assert_select(self, selector):
                self_outer.assertEqual(selector, '[data-scene-select]')

            def count(self):
                if 'post:front-porch:' in self.key or 'pstair:front-porch:' in self.key:
                    return int(len(expanded) == 3)
                return 1

            def scroll_into_view_if_needed(self):
                events.append(('scroll', self.key))

            def click(self):
                selected.append(self.key)

        class Disclosure(Row):
            def count(self):
                return int(self.key not in expanded)

            def click(self):
                expanded.add(self.key)
                events.append(('expand', self.key))

        self_outer = self
        page = Mock()
        host = Mock()
        page.locator.side_effect = lambda selector: host if selector == '#scene-tree' else Mock()
        host.locator.side_effect = Row
        _select_demo_post(page)
        self.assertEqual(selected, ['[data-scene-id="post:front-porch:0"]'])
        self.assertEqual([key for action, key in events if action == 'expand'], [
            '[data-scene-id="synth-house"]', '[data-floor="synth-house:L1"]', '[data-scene-id="front-porch"]'])
        self.assertIn(('scroll', '[data-scene-id="post:front-porch:1"]'), events)
        # A repeated shot leaves already-open ancestors alone.
        _select_demo_post(page)
        self.assertEqual(sum(action == 'expand' for action, key in events), 3)
        page.wait_for_selector.assert_called_with('#piece-card', state='visible')

        events.clear()
        expanded.clear()
        selected.clear()
        _select_demo_porch_stair(page)
        self.assertEqual(selected, ['[data-scene-id="pstair:front-porch:0"]'])
        self.assertEqual([key for action, key in events if action == 'expand'], [
            '[data-scene-id="synth-house"]', '[data-floor="synth-house:L1"]', '[data-scene-id="front-porch"]'])
        _select_demo_porch_stair(page)
        self.assertEqual(sum(action == 'expand' for action, key in events), 3)
        page.wait_for_selector.assert_called_with('#piece-card', state='visible')

        # Execute Claude's real post-selection scroll and readiness scripts,
        # with the browser-reported regression coordinates. Removing the scroll
        # leaves the first row above pane.top and makes this readiness fail.
        actions = []
        framed_page = Mock()
        framed_page.evaluate.side_effect = lambda script: actions.append(('evaluate', script))
        framed_page.wait_for_function.side_effect = lambda script, **kw: actions.append(('wait', script))
        _show_demo_post_rows(framed_page)
        from twin_editor_dom import PRELUDE, run_node
        driver = PRELUDE + r'''
let top=123, scrolled=false;
document.getElementById=id=>({getBoundingClientRect:()=>({top:160,bottom:490})});
document.querySelector=selector=>({
  getBoundingClientRect:()=>selector.includes(':0')?{top,bottom:top+36}:{top:top+36,bottom:top+72},
  scrollIntoView:options=>{
    assert.ok(selector.includes('post:front-porch:1'));
    assert.equal(options.block,'center'); top=270; scrolled=true;
  },
});
for(const [kind,script] of input.actions) {
  const fn=new Function('return ('+script+')')();
  if(kind==='wait') {
    assert.equal(scrolled,true,'the row must be centered before checking readiness');
    assert.equal(fn(),true,'both rows must now be fully inside Scene');
  } else fn();
}
assert.equal(scrolled,true);
console.log('post rows above Scene are centered before readiness');
'''
        code, output = run_node(driver, dict(root=ROOT.as_posix(), actions=actions))
        self.assertEqual(code, 0, output)

    def test_demo_furniture_glbs_and_furnish_refuses_real_data(self):
        code = r'''
import os, pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path.cwd()))
from tools import demo_capture as demo
from tools.demo_seed import demo_furniture_glbs, demo_plan, furnish_demo_room, seed, INVENTED_TEXT, DEMO_LAMP_ENTITY

# 1. Procedural GLBs use only invented vocabulary and have valid GLB headers.
glbs = demo_furniture_glbs()
assert set(glbs) == {'sofa', 'coffee_table', 'armchair', 'floor_lamp'}, glbs.keys()
for key, (label, filename, payload) in glbs.items():
    assert label in INVENTED_TEXT, label
    assert filename.endswith('.glb') and payload[:4] == b'glTF'

# 2. Gutters-off plan variant leaves gutters on in default demo_plan().
default_plan = demo_plan()
off_plan = demo_plan(gutters_on=False)
assert sum(bool(e.get('gutter')) for b in default_plan['buildings'] for r in b.get('roofs', []) for e in r['edges']) >= 6
assert sum(bool(e.get('gutter')) for b in off_plan['buildings'] for r in b.get('roofs', []) for e in r['edges']) == 0
assert not any(s.get('gutters') for b in off_plan['buildings'] for s in b['roof']['sections'])
assert not any(p.get('gutter') for b in off_plan['buildings'] for p in b.get('porches', []))

# 3. furnish_demo_room refuses a real/non-demo folder BEFORE importing services, with no writes.
with tempfile.TemporaryDirectory(prefix='normal_data_') as real_dir:
    os.environ['CHAUFFEUR_DATA_DIR'] = real_dir
    try:
        furnish_demo_room()
    except RuntimeError as exc:
        assert 'demo' in str(exc).lower()
    else:
        raise AssertionError('furnish_demo_room admitted a non-demo directory')
    assert list(pathlib.Path(real_dir).iterdir()) == []
    assert 'services.storage' not in sys.modules, 'furnish imported storage before refusing non-demo dir'

# 4. furnish_demo_room succeeds inside isolated_data() and places all 4 items + lamp fixture.
with demo.isolated_data() as data:
    seed()
    from services import twin_imports, twin_store
    for key, (_label, filename, payload) in glbs.items():
        tris = twin_imports._inspect(filename, {filename: payload})
        assert tris >= 100, (key, tris)
    assets = furnish_demo_room()
    assert len(assets) == 4
    model = twin_store.current_model()
    main = next(b for b in model['buildings'] if b['id'] == 'synth-house')
    ids = {item['id'] for item in main.get('items', [])}
    assert {'demo-sofa', 'demo-coffee-table', 'demo-armchair', 'demo-floor-lamp'} <= ids, ids
    assert DEMO_LAMP_ENTITY in (model.get('light_fixtures') or {}), model.get('light_fixtures')
    assert len(model['light_fixtures'][DEMO_LAMP_ENTITY]) == 1
print('furniture GLBs, gutters-off variant and furnish isolation passed')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_board_capture_uses_phone_context(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import live_app
        now = demo_seed.demo_morning()
        data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, page, context = Mock(), Mock(), Mock()
        page.locator.return_value.is_visible.return_value = False
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served = Mock(port=12345)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(demo_seed, 'seed_board', return_value={'project_id': 'aa11', 'board_id': 'bb22'}) as seed, \
             patch.object(live_app, 'goto_retry') as navigate, \
             patch.object(demo, '_wait_surface'), patch.object(demo, '_assert_surface'), \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['board'])
        seed.assert_called_once_with()
        kwargs = desktop.context.browser.new_context.call_args.kwargs
        self.assertEqual(kwargs['viewport'], dict(width=390, height=844))
        self.assertEqual(kwargs['device_scale_factor'], 2)
        self.assertTrue(kwargs['is_mobile'])
        served.url.assert_called_with('app#board-aa11-bb22')
        self.assertIs(navigate.call_args.args[0], page)
        save.assert_called_once_with(page, 'board', Path('unused'), data, False, before_shot=None)

    def test_board_slice2_opt_in_shots_use_phone_context(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import live_app
        now = demo_seed.demo_morning()
        data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, page, context = Mock(), Mock(), Mock()
        page.locator.return_value.is_visible.return_value = False
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served = Mock(port=12345)
        served.browser.return_value = nullcontext(desktop)
        with patch.object(demo_seed, 'seed_board', return_value={'project_id': 'aa11', 'board_id': 'bb22'}) as seed, \
             patch.object(live_app, 'goto_retry'), \
             patch.object(demo, '_wait_surface'), patch.object(demo, '_assert_surface'), \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'),
                                ['board_search_only', 'board_photo_viewer'])
        seed.assert_called_once_with()
        self.assertEqual(desktop.context.browser.new_context.call_args.kwargs['viewport'],
                         dict(width=390, height=844))
        saved_names = [call.args[1] for call in save.call_args_list]
        self.assertEqual(saved_names, ['board_search_only', 'board_photo_viewer'])

    def test_board_seed_guards_and_contents(self):
        code = r'''
import io, os, pathlib, re, sys, tempfile
from unittest.mock import patch
from PIL import Image
sys.path[:0] = [str(pathlib.Path.cwd()), str(pathlib.Path.cwd() / 'tests')]
from tools.demo_capture import isolated_data
from tools.demo_isolation import assert_household
from tools.demo_seed import seed, seed_board, INVENTED_TEXT

os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed_board()
except RuntimeError:
    pass
else:
    raise AssertionError('missing demo path accepted')
with tempfile.TemporaryDirectory(prefix='normal_data_') as real_dir:
    os.environ['CHAUFFEUR_DATA_DIR'] = real_dir
    try:
        seed_board()
    except RuntimeError:
        pass
    else:
        raise AssertionError('non-demo path accepted')
    assert not list(pathlib.Path(real_dir).iterdir())
    assert 'services.storage' not in sys.modules

with isolated_data() as data:
    seed()
    from services import boards, boards_contract as C, page_lookup, storage
    with patch.object(storage, 'DB_PATH', str(pathlib.Path(data).parent / 'db.json')):
        try:
            seed_board()
        except RuntimeError as exc:
            assert 'storage' in str(exc)
        else:
            raise AssertionError('non-demo storage accepted')
    ids = seed_board()
    assert set(ids) == {'project_id', 'board_id'}, ids
    project = storage.get_project(ids['project_id'])
    assert project and project['title'] == 'Demo concert outfit' and project['audience'] == 'household'
    board = boards.get(ids['board_id'])
    assert board and board['layout'] == 'options' and board['noun'] == 'looks'
    assert len(board['slots']) == 5 and board['slots'][-1]['role'] == 'Dress'
    assert len(board['rounds']) == 2 and len(board['options']) == 5
    assert len(board['keeps']) == 2
    look1, _look2, look3, look4, look5 = board['options']
    for look in (look4, look5):
        assert look['round'] == 1 and any(i['slot_id'] == board['slots'][-1]['id'] for i in look['items'])
        # Kept items keep their identity in the new round (real build_from_present reuse).
        assert set(board['keeps'].values()) <= {i['id'] for i in look['items']}
    assert board['rounds'][1]['note'] == 'Dress options' and board['rounds'][1]['started_by'] == 'pip'
    assert board['rounds'][1]['kept_at_start'] == board['keeps']
    assert sum(1 for r in (board['reactions'].get(look1['id']) or {}).values() if r == 'like') == 2
    assert sum(1 for r in (board['reactions'].get(look3['id']) or {}).values() if r == 'drop') == 1
    lookups = storage.lookups_table.all()
    assert len(lookups) == 14, len(lookups)
    assert all(re.fullmatch(r'lk_[0-9a-f]{10}', r['id']) for r in lookups)
    assert all(r['url'].startswith('https://demo.invalid/') for r in lookups)
    assert all(r['store'] in INVENTED_TEXT and r['title'] in INVENTED_TEXT for r in lookups)
    img_dir = pathlib.Path(boards.image_dir(board['id']))
    imaged_ids = list(dict.fromkeys(i['lookup_id'] for o in board['options'] for i in o['items'] if i.get('image')))
    unimaged_ids = list(dict.fromkeys(i['lookup_id'] for o in board['options'] for i in o['items'] if not i.get('image')))
    assert len(imaged_ids) == 13 and len(unimaged_ids) == 1, (len(imaged_ids), len(unimaged_ids))
    for lid in imaged_ids:
        p = img_dir / f'{lid}.jpg'
        assert p.is_file(), p
        with Image.open(p) as im:
            assert im.format == 'JPEG' and im.size == (480, 480)
    for lid in unimaged_ids:
        assert not (img_dir / f'{lid}.jpg').exists(), lid
    with patch.object(page_lookup, 'fetch', side_effect=AssertionError('must serve from cache')):
        for lid in imaged_ids:
            assert len(boards.image_bytes(board, lid)) > 1000
    view = boards.view(board, storage.get_member('avery'))
    assert set(view) == C.VIEW_KEYS and view['summary_line'] == f'5 looks{C.SEPARATOR}from $148'
    # Verify both v2 item states are present in the seeded view (search-only in a non-cheapest look, plus missing list)
    blocked = C.check_line('That store blocks automated readers.')
    all_items = [(opt, item) for opt in view['options'] for item in opt['items']]
    search_items = [(opt, item) for opt, item in all_items if item['checked'] == 'search']
    assert len(search_items) == 1, search_items
    search_opt, search_item = search_items[0]
    assert search_opt['total']['amount'] > 148 and search_opt['total']['source'] == 'search', search_opt['total']
    assert search_item['image'] is None and search_item['check_note'] == blocked, search_item
    assert search_item['price'] and search_item['price']['source'] == 'search', search_item['price']
    assert search_item['store'] in INVENTED_TEXT, search_item['store']
    missing_items = [item for _opt, item in all_items if item['missing']]
    assert len(missing_items) >= 2 and any(item['checked'] == 'page' for item in missing_items), missing_items
    assert all(lbl in INVENTED_TEXT for item in missing_items for lbl in item['missing'])
    dm = storage.get_or_create_dm(storage.ARGYLE_MEMBER_ID, 'avery')
    msgs = storage.get_channel_messages(dm['id'], limit=10)
    assert len(msgs) == 2 and msgs[0]['card'] is None and msgs[1]['card']['kind'] == 'board'
    assert msgs[1]['card']['board_id'] == board['id']
    assert_household(storage, data)
print('board seed guards, lookups, cached tiles, view and Argyle DM passed')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_board_slice2_fixes_opt_in_shots_use_phone_context(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import live_app
        now = demo_seed.demo_morning()
        data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', child_token='PLANTED_CHILD_TOKEN', _isolation=Mock())
        desktop, parent_page, child_page = Mock(), Mock(), Mock()
        for p in (parent_page, child_page):
            p.locator.return_value.is_visible.return_value = False
        parent_ctx, child_ctx = Mock(), Mock()
        parent_ctx.new_page.return_value = parent_page
        child_ctx.new_page.return_value = child_page
        desktop.context.browser.new_context.side_effect = [nullcontext(parent_ctx), nullcontext(child_ctx)]
        served = Mock(port=12345)
        served.browser.return_value = nullcontext(desktop)
        mixed_meta = {
            'project_id': 'aa11', 'board_id': 'bb22', 'separates_index': 2,
            'dress_item_id': 'it-dress', 'tights_item_id': 'it-tights', 'shoes_item_id': 'it-shoes',
        }
        requested = [
            'board_mixed_shapes', 'board_tray_partial', 'board_tray_complete',
            'board_tray_complete_child', 'board_search_over_month',
        ]
        with patch.object(demo_seed, 'seed_mixed_board', return_value=mixed_meta) as seed, \
             patch.object(demo_seed, 'seed_board_keeps') as keep, \
             patch.object(demo_seed, 'seed_board_month_cap') as month_cap, \
             patch.object(live_app, 'goto_retry'), \
             patch.object(demo, '_wait_surface'), patch.object(demo, '_assert_surface'), \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), requested)
        seed.assert_called_once_with()
        self.assertEqual(desktop.context.browser.new_context.call_count, 2)
        for call in desktop.context.browser.new_context.call_args_list:
            self.assertEqual(call.kwargs['viewport'], dict(width=390, height=844))
            self.assertEqual(call.kwargs['device_scale_factor'], 2)
            self.assertTrue(call.kwargs['is_mobile'])
        self.assertEqual([c.args for c in keep.call_args_list], [
            ('bb22', ['it-dress', 'it-tights']),
            ('bb22', ['it-shoes']),
        ])
        self.assertEqual([c.args for c in month_cap.call_args_list], [(True,), (False,)])
        saved_names = [call.args[1] for call in save.call_args_list]
        self.assertEqual(set(saved_names), set(requested))
        self.assertEqual(len(saved_names), 5)
        child_init = child_page.add_init_script.call_args.args[0]
        self.assertIn('"chauffeur_member_id": "pip"', child_init)
        self.assertIn('"chauffeur_member_token": "PLANTED_CHILD_TOKEN"', child_init)
        self.assertNotIn('"chauffeur_admin_token"', child_init)

    def test_mixed_board_seed_guards_and_contents(self):
        code = r'''
import os, pathlib, re, sys, tempfile
from unittest.mock import patch
from PIL import Image
sys.path[:0] = [str(pathlib.Path.cwd()), str(pathlib.Path.cwd() / 'tests')]
from tools.demo_capture import isolated_data
from tools.demo_isolation import assert_household
from tools.demo_seed import seed, seed_mixed_board, seed_board_keeps, seed_board_month_cap, INVENTED_TEXT

os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed_mixed_board()
except RuntimeError:
    pass
else:
    raise AssertionError('seed_mixed_board must refuse without CHAUFFEUR_DATA_DIR')

with tempfile.TemporaryDirectory(prefix='not_a_demo_') as other:
    os.environ['CHAUFFEUR_DATA_DIR'] = other
    try:
        seed_mixed_board()
    except RuntimeError:
        pass
    else:
        raise AssertionError('seed_mixed_board must refuse non-demo folder')

with isolated_data() as data:
    seed()
    from services import boards, boards_contract as C, page_lookup, storage, web
    with patch.object(storage, 'DB_PATH', str(pathlib.Path(data).parent / 'decoy-db.json')):
        try:
            seed_mixed_board()
        except RuntimeError:
            pass
        else:
            raise AssertionError('seed_mixed_board must refuse non-demo storage.DB_PATH')

    meta = seed_mixed_board()
    board = boards.get(meta['board_id'])
    assert board and board['project_id'] == meta['project_id'] and board['commit'] == 'buy'
    assert [s['role'] for s in board['slots']] == ['Dress', 'Top', 'Skirt', 'Tights', 'Shoes']
    assert len(board['options']) == 4
    role_by_slot = {s['id']: s['role'] for s in board['slots']}
    opt_roles = [[role_by_slot[i['slot_id']] for i in o['items']] for o in board['options']]
    assert opt_roles[:2] == [['Dress', 'Tights', 'Shoes'], ['Dress', 'Tights', 'Shoes']], opt_roles
    assert opt_roles[2:] == [['Top', 'Skirt', 'Tights', 'Shoes'], ['Top', 'Skirt', 'Tights', 'Shoes']], opt_roles
    img_dir = pathlib.Path(boards.image_dir(board['id']))
    imaged_ids = list(dict.fromkeys(i['lookup_id'] for o in board['options'] for i in o['items']))
    assert len(imaged_ids) == 14
    for lid in imaged_ids:
        p = img_dir / f'{lid}.jpg'
        assert p.is_file(), p
        with Image.open(p) as im:
            assert im.format == 'JPEG' and im.size == (480, 480)
    with patch.object(page_lookup, 'fetch', side_effect=AssertionError('must serve from cache')):
        for lid in imaged_ids:
            assert len(boards.image_bytes(board, lid)) > 1000

    avery = storage.get_member('avery')
    pip = storage.get_member('pip')
    # Default search state is room; month cap flips parent label to SEARCH_LABEL_MONTH
    s_room = boards.search_state(board, avery)
    assert s_room['state'] == 'room' and s_room['label'] == 'Find more', s_room
    cap = seed_board_month_cap(True)
    assert web._month_count() >= cap
    s_over = boards.search_state(board, avery)
    assert s_over['state'] == 'over_adult' and s_over['reason'] == 'month', s_over
    assert s_over['label'] == C.SEARCH_LABEL_MONTH, s_over
    seed_board_month_cap(False)
    assert web._month_count() == 0

    # Partial keep (Dress + Tights) -> 2 of 3 pieces + Find more
    board = seed_board_keeps(board['id'], [meta['dress_item_id'], meta['tights_item_id']])
    v_partial = boards.view(board, avery)
    assert v_partial['tray']['state'] == 'partial', v_partial['tray']
    assert v_partial['tray']['line'] == 'Kept 2 of 3 pieces. Find more fills the rest.', v_partial['tray']
    assert v_partial['tray']['action'] == 'find_more', v_partial['tray']

    # Complete keep (+ Shoes) -> Your look: 3 pieces, $112.; buy for parent, ask_buy for child
    board = seed_board_keeps(board['id'], [meta['shoes_item_id']])
    v_parent = boards.view(board, avery)
    assert v_parent['tray']['state'] == 'complete', v_parent['tray']
    assert v_parent['tray']['line'] == 'Your look: 3 pieces, $112.', v_parent['tray']
    assert v_parent['tray']['action'] == 'buy', v_parent['tray']
    v_child = boards.view(board, pip)
    assert v_child['tray']['state'] == 'complete', v_child['tray']
    assert v_child['tray']['line'] == 'Your look: 3 pieces, $112.', v_child['tray']
    assert v_child['tray']['action'] == 'ask_buy', v_child['tray']

    lookups = storage.lookups_table.all()
    assert all(r['store'] in INVENTED_TEXT and r['title'] in INVENTED_TEXT for r in lookups)
    assert_household(storage, data)
print('mixed board seed guards, shapes, tray states and month cap passed')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_study_opt_in_shots_use_child_phone_context(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        import live_app
        now = demo_seed.demo_morning()
        data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', child_token='PLANTED_CHILD_TOKEN', _isolation=Mock())
        desktop, page, context = Mock(), Mock(), Mock()
        page.locator.return_value.is_visible.return_value = False
        context.new_page.return_value = page
        desktop.context.browser.new_context.return_value = nullcontext(context)
        served = Mock(port=12345)
        served.browser.return_value = nullcontext(desktop)
        study_meta = {
            'member_id': 'pip', 'class_key': 'demo-sky-science', 'unit_id': 'u-clouds',
            'task_id': 't-clouds', 'test_id': 'pt-clouds', 'first_choice_index': 1,
        }
        with patch.object(demo_seed, 'seed_study', return_value=study_meta) as seed, \
             patch.object(live_app, 'goto_retry'), \
             patch.object(demo, '_wait_surface'), patch.object(demo, '_assert_surface'), \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'),
                                ['study-unit', 'study-unit-covers', 'study-test'])
        seed.assert_called_once_with(now.date())
        kwargs = desktop.context.browser.new_context.call_args.kwargs
        self.assertEqual(kwargs['viewport'], dict(width=430, height=932))
        self.assertEqual(kwargs['device_scale_factor'], 2)
        self.assertTrue(kwargs['is_mobile'])
        self.assertTrue(kwargs['has_touch'])
        child_init = page.add_init_script.call_args.args[0]
        self.assertIn('"chauffeur_member_id": "pip"', child_init)
        self.assertIn('"chauffeur_member_token": "PLANTED_CHILD_TOKEN"', child_init)
        self.assertNotIn('"chauffeur_admin_token"', child_init)
        saved_names = [call.args[1] for call in save.call_args_list]
        self.assertEqual(saved_names, ['study-unit', 'study-unit-covers', 'study-test'])
        self.assertEqual(
            [call.args[0] for call in page.set_viewport_size.call_args_list],
            [dict(width=430, height=1120), dict(width=430, height=932)],
        )

    def test_study_seed_guards_and_contents(self):
        code = r'''
import datetime as dt, os, pathlib, sys, tempfile
from unittest.mock import patch
import requests
sys.path[:0] = [str(pathlib.Path.cwd()), str(pathlib.Path.cwd() / 'tests')]
from tools.demo_capture import isolated_data
from tools.demo_isolation import assert_household
from tools.demo_seed import demo_morning, seed, seed_study, INVENTED_TEXT, visible_strings

os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed_study()
except RuntimeError:
    pass
else:
    raise AssertionError('seed_study must refuse without CHAUFFEUR_DATA_DIR')

with tempfile.TemporaryDirectory(prefix='not_a_demo_') as other:
    os.environ['CHAUFFEUR_DATA_DIR'] = other
    try:
        seed_study()
    except RuntimeError:
        pass
    else:
        raise AssertionError('seed_study must refuse non-demo folder')
    assert not list(pathlib.Path(other).iterdir())
    assert 'services.storage' not in sys.modules

with isolated_data() as data:
    today = demo_morning().date()
    seed(today)
    from services import model_pools, storage, study_aids, study_check, study_scan, study_store
    with patch.object(storage, 'DB_PATH', str(pathlib.Path(data).parent / 'decoy-db.json')):
        try:
            seed_study(today)
        except RuntimeError:
            pass
        else:
            raise AssertionError('seed_study must refuse non-demo storage.DB_PATH')

    def no_call(label):
        def _fail(*args, **kwargs):
            raise AssertionError(f'seed_study must not call {label}')
        return _fail

    with patch.object(model_pools, 'call_pool_json', side_effect=no_call('model_pools.call_pool_json')), \
         patch.object(study_aids, '_pool_call', side_effect=no_call('study_aids._pool_call')), \
         patch.object(study_check, 'grade', side_effect=no_call('study_check.grade')), \
         patch.object(study_scan, 'read_worksheet', side_effect=no_call('study_scan.read_worksheet')), \
         patch.object(requests.Session, 'request', side_effect=no_call('requests.Session.request')):
        meta = seed_study(today)

    classes = storage.get_school_classes('pip')
    cls = next((c for c in classes if c['key'] == meta['class_key']), None)
    assert cls and storage.school_class_display(cls) == 'Sky science', classes

    unit = study_store.get_unit(meta['unit_id'])
    assert unit and unit['member_id'] == 'pip' and unit['class_key'] == meta['class_key']
    assert unit['name'] == 'Clouds and rain'
    assert unit['canvas_course_id'] is not None and unit['canvas_module_id'] is not None, unit
    assert unit['class_key'] == f"course_{unit['canvas_course_id']}", unit
    found = study_store.find_canvas_unit('pip', unit['canvas_course_id'], unit['canvas_module_id'])
    assert found and found['id'] == unit['id'], found
    assert unit['hand_line'] == 3

    materials = study_store.list_materials(unit['id'])
    assert [m['title'] for m in materials] == ['Cloud kinds', 'How rain forms', 'Puddles', 'Rainbow light']
    assert [m['position'] for m in materials] == [1, 2, 3, 4]
    assert all(m['source'] == 'canvas' for m in materials), [m['source'] for m in materials]
    assert all(not (m.get('meta') or {}).get('gone') for m in materials), [m.get('meta') for m in materials]
    assert all((m.get('meta') or {}).get('drip') is True for m in materials), [m.get('meta') for m in materials]
    assert all((m.get('meta') or {}).get('completed') is None for m in materials)
    assert all((m.get('meta') or {}).get('due_at') is None for m in materials)
    unlocks = [(m.get('meta') or {}).get('unlock_at') for m in materials]
    assert all(isinstance(u, str) and u for u in unlocks) and len(set(unlocks)) == 4, unlocks
    now = demo_morning()
    assert [study_aids._has_passed(u, now) for u in unlocks] == [True, True, True, False], unlocks
    assert dt.datetime.fromisoformat(unlocks[3]).date() == today + dt.timedelta(days=4), unlocks[3]
    study_store.update_unit(unit['id'], {'auto_line': None})
    line = study_aids.taught_line(unit['id'], now=now)
    assert line == {'auto': 3, 'hand': 3, 'effective': 3}, line
    assert study_store.get_unit(unit['id'])['auto_line'] == 3
    assert [study_aids.is_taught(m, line) for m in materials] == [True, True, True, False]

    sections = study_store.list_sections(unit['id'])
    assert [s['heading'] for s in sections] == ['Cloud kinds', 'How rain forms', 'Rainbow light']
    assert len(sections[0]['bullets']) == 3 and len(sections[1]['bullets']) == 3
    by_id = {m['id']: m for m in materials}
    assert all(study_aids.is_taught(by_id[mid], line) for mid in sections[0]['material_ids'])
    assert all(study_aids.is_taught(by_id[mid], line) for mid in sections[1]['material_ids'])
    assert not all(study_aids.is_taught(by_id[mid], line) for mid in sections[2]['material_ids'])

    cards = study_store.list_cards(unit['id'])
    deck = study_aids.unit_deck('pip', unit['id'])
    assert len(deck) == 12 and len(cards) == 15, (len(deck), len(cards))
    assert {'choice', 'number', 'term'} <= {c['answer']['kind'] for c in deck}
    prog = study_aids.progress('pip', unit['id'])
    assert prog == {'known': 5, 'learning': 4, 'not_started': 3, 'total': 12}, prog

    task = storage.get_kid_task(meta['task_id'])
    assert task and task['kind'] == 'test' and task['title'] == 'Clouds quiz'
    assert task['due_date'] == (today + dt.timedelta(days=3)).isoformat()
    assert [row['unit_id'] for row in study_store.get_test_units(task['id'])] == [unit['id']]

    test = study_store.latest_test(task['id'])
    assert test and test.get('draw') is True and len(test['questions']) == 6
    points = study_store.list_points(unit['id'], False)
    assert len(points) == 9, points
    cov = study_aids.coverage(unit['id'], line)
    assert cov['points'] == 9 and cov['covered'] == 8 and cov['not_covered'] == 1, cov
    assert cov['sheet']['gaps'] == 1 and cov['cards']['gaps'] == 0, cov
    assert all(c.get('point_id') for c in cards), cards
    assert all(s.get('topic') for s in sections), sections
    assert len(study_store.list_questions(unit['id'], False)) == 9
    assert study_aids.draw_covers(test)['gaps'] == 0 and len(study_aids.draw_covers(test)['topics']) == 3
    q1 = test['questions'][0]
    assert q1['answer']['kind'] in ('choice', 'number'), q1
    given = q1['answer']['correct_index'] if q1['answer']['kind'] == 'choice' else q1['answer']['correct']
    with patch.object(study_check, 'grade', side_effect=no_call('study_check.grade')):
        checked = study_check.check(q1['prompt'], q1['answer'], given)
    assert checked['status'] == 'right' and checked['by'] == 'code', checked

    attempt = study_store.last_attempt('pip', test['id'])
    assert attempt and attempt['right'] == 4 and attempt['total'] == 6
    assert attempt['taken_at'].startswith((today - dt.timedelta(days=2)).isoformat()), attempt
    assert study_aids.attempt_line(attempt, today=today).startswith('4 of 6, ')

    # Every visible string written by seed_study must be in INVENTED_TEXT.
    payload = dict(cls=cls, unit=unit, materials=materials, sections=sections,
                   cards=cards, task=task, test=test)
    assert visible_strings(payload) <= INVENTED_TEXT, sorted(visible_strings(payload) - INVENTED_TEXT)
    authored = set()
    for m in materials:
        authored.update((m['title'], m['text']))
    for s in sections:
        authored.add(s['heading'])
        authored.update(s['bullets'])
    for row in [*cards, *test['questions']]:
        authored.add(row.get('front') or row.get('prompt'))
        ans = row['answer']
        authored.add(ans['correct'])
        if ans.get('why'):
            authored.add(ans['why'])
        authored.update(ans.get('choices') or [])
        authored.update(ans.get('accept') or [])
        if ans.get('unit'):
            authored.add(ans['unit'])
    assert authored <= INVENTED_TEXT, sorted(authored - INVENTED_TEXT)
    assert_household(storage, data)
print('study seed guards, progress, test, attempt and invented vocabulary passed')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


    def test_lamp_models_and_collection_seeds(self):
        code = r'''
import os, pathlib, sys, tempfile
sys.path[:0] = [str(pathlib.Path.cwd()), str(pathlib.Path.cwd() / 'tests')]
from tools.demo_capture import isolated_data
from tools.demo_seed import seed, seed_library_collection, seed_lamp_models, DEMO_LAMP_ENTITY, INVENTED_TEXT

with isolated_data() as data:
    seed()
    from services import twin_imports, twin_model_records, twin_store
    pack_id = seed_library_collection()
    pack = twin_imports.get(pack_id)
    assert pack and pack['name'] == 'Demo lighting pack' and pack['name'] in INVENTED_TEXT

    assets = seed_lamp_models()
    assert {'sofa', 'coffee_table', 'armchair', 'wall_sconce', 'twin_lamp'} <= set(assets)
    sconce_rec = twin_model_records.get(assets['wall_sconce'])
    assert sconce_rec['glow'] == ['Shade']
    assert [a['kind'] for a in sconce_rec['anchors']] == ['mount', 'light']
    twin_rec = twin_model_records.get(assets['twin_lamp'])
    assert twin_rec['glow'] == ['Shade']
    assert [a['kind'] for a in twin_rec['anchors']] == ['light', 'light']
    model = twin_store.current_model()
    main = next(b for b in model['buildings'] if b['id'] == 'synth-house')
    lamp_item = next(i for i in main['items'] if i['id'] == 'demo-twin-lamp')
    assert lamp_item['object_kind'] == 'lamp' and lamp_item['emissive'] is True
    fixtures = model['light_fixtures'][DEMO_LAMP_ENTITY]
    assert len(fixtures) == 1 and fixtures[0]['shape'] == 'model' and fixtures[0]['model'] == assets['wall_sconce']
    from tools.demo_seed import seed_library_anchor_rotation
    rotated = twin_model_records.get(seed_library_anchor_rotation())
    anchor = rotated['anchors'][0]
    assert anchor['rotation_deg'] == [25, 40, 30] and len(anchor['dir']) == 3
print('collection and lamp models seeds passed')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class RobotMowerDemoTests(unittest.TestCase):
    def test_equipment_editor_capture_is_isolated_and_unpinned(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        self.assertIn('twin-mower-equipment-editor', demo.OPT_IN_SHOTS)
        self.assertIn('twin-mower-equipment-editor', demo.SURFACE_LABELS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as capture:
            demo.capture(out, ['twin-overview', 'twin-mower-equipment-editor'])
            self.assertEqual([c.args[1] for c in capture.call_args_list], [['twin-overview'], ['twin-mower-equipment-editor']])
        code = r'''
import os
from tools import demo_seed as seed
from tools.demo_capture import isolated_data
os.environ.pop('CHAUFFEUR_DATA_DIR',None)
try: seed.seed_mower_equipment_editor(None)
except RuntimeError: pass
else: raise AssertionError('seed must require isolated storage')
with isolated_data():
    data,fake=seed.seed()
    seed.seed_mower_equipment_editor(fake)
    from services import twin_store
    items=twin_store.current_model()['site']['furniture']
    mower=next(item for item in items if item.get('object_kind')=='mower')
    assert mower['mower_entity']==seed.DEMO_MOWER_ENTITY and not mower.get('gps_anchor')
    assert any(item.get('object_kind')=='mower_dock' for item in items)
    assert not fake.calls
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_equipment_editor_surface_requires_anchor_and_visible_hint(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r"""
location.pathname='/house/editor';
window.__twin={ready:true,plan:{buildings:[{id:'synth-house'}]},stats:()=>({triangles:1})};
window.__editor={ready:true};
const canvas=document.createElement('canvas'),card=document.getElementById('piece-card');document.body.append(canvas);
for(const id of ['rail-add-mower','rail-add-mower-dock']){const b=document.createElement('button');b.id=id;document.body.append(b);}
const output=document.createElement('output');output.setAttribute('aria-label','GPS anchor');output.textContent='Not pinned';
const hint=document.createElement('p');hint.textContent='Copy may change.';card.append(output,hint);
const guard=eval('('+input.check+')'),ready=()=>guard({shot:'twin-mower-equipment-editor',final:true}).ready;
assert.equal(ready(),true);const decoy=document.createElement('p');decoy.textContent='Other field hint';card.prepend(decoy);hint.hidden=true;assert.equal(ready(),false,'another visible paragraph is not the anchor hint');hint.hidden=false;decoy.remove();
hint.remove();assert.equal(ready(),false);card.append(hint);
output.textContent='Pinned';assert.equal(ready(),false);output.textContent='Not pinned';
output.remove();assert.equal(ready(),false);
""", {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE})
        self.assertEqual(code, 0, output)

    def test_coverage_surface_requires_visible_mask_and_percentage(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r"""
location.pathname='/house/twin';
const mesh={visible:true,userData:{mowCoverage:true}};
window.__twin={ready:true,plan:{buildings:[{id:'synth-house'}]},stats:()=>({triangles:1}),scene:{traverse:f=>f(mesh)}};
const canvas=document.createElement('canvas'),label=document.createElement('button'),mode=document.createElement('button');
label.dataset.mowerLabel='demo-mower';label.textContent='Clover rover · mowing · 50%';mode.dataset.mode='mowing';mode.setAttribute('aria-pressed','true');
document.body.append(canvas,label,mode);
const guard=eval('('+input.check+')'),ready=()=>guard({shot:'twin-mowing-coverage',final:true}).ready;
assert.equal(ready(),true);mesh.visible=false;assert.equal(ready(),false);mesh.visible=true;
label.textContent='Clover rover · mowing';assert.equal(ready(),false);label.textContent='Clover rover · mowing · 50%';
mode.setAttribute('aria-pressed','false');assert.equal(ready(),false);
""", {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE})
        self.assertEqual(code, 0, output)

    def test_speaker_seed_classifies_media_before_settings_switches(self):
        code = r'''
from unittest.mock import Mock, patch
from tools import demo_seed as seed
from tools.demo_capture import isolated_data
fake = Mock()
try:
    seed.seed_speaker(fake)
    raise AssertionError('speaker seed accepted non-demo storage')
except RuntimeError as error:
    assert 'demo speaker seed' in str(error)
assert not fake.mock_calls
with isolated_data():
    data, fake = seed.seed()
    seed.seed_speaker(fake)
    from services import twin_ha, twin_store
    device = next(d for d in twin_ha.catalogue()['devices'] if d['device_id']=='demo-lounge-speaker')
    assert device['kind']=='media', device
    assert device['entity_id']==seed.DEMO_SPEAKER_ENTITY, device
    assert device['entities']==['switch.demo_lounge_crossfade', 'switch.demo_lounge_loudness', seed.DEMO_SPEAKER_ENTITY]
    placed = next(d for d in twin_store.current_model()['buildings'][0]['devices'] if d['id']=='device:demo-lounge-speaker')
    assert placed['host']==dict(wall='w0', side='right', at=16, z=5), placed
    assert placed['offset']==.2 and placed['src']=={'person':True}
    reading = fake.states[seed.DEMO_SPEAKER_ENTITY]
    assert reading['state']=='playing'
    assert reading['attributes']['media_title']=='Demo Morning'
    assert reading['attributes']['media_artist']=='The Invented Band'
    seed.set_demo_speaker(fake, 'idle')
    assert reading['state']=='idle'
    assert 'media_title' not in reading['attributes'] and 'media_artist' not in reading['attributes']
    assert reading['attributes']['friendly_name']=='Lounge speaker' and reading['attributes']['volume_level']==.3
    seed.set_demo_speaker(fake, 'playing')
    assert reading['attributes']['media_title']=='Demo Morning'
    assert not fake.calls
    idle_fake = Mock(states={}, devices=[])
    with patch.object(twin_store, 'update_model'):
        seed.seed_speaker(idle_fake, playing=False)
    reading = idle_fake.states[seed.DEMO_SPEAKER_ENTITY]
    assert reading['state']=='idle' and 'media_title' not in reading['attributes']
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_speaker_surface_waits_for_visible_playing_or_idle_label(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        code, output = run_node(PRELUDE + r"""
location.pathname='/house/twin';
const marker={entity_id:'media_player.demo_lounge',kind:'media',look:'on',stale:false,label:'Demo Morning \u00b7 The Invented Band'};
window.__twin={ready:true,plan:{buildings:[{id:'synth-house'}]},stats:()=>({triangles:1}),live:{markers:()=>[marker]}};
const canvas=document.createElement('canvas'),labels=document.createElement('div'),label=document.createElement('span');
labels.className='twin-live-labels';label.textContent='Lounge speaker \u00b7 '+marker.label;
labels.append(label);document.body.append(canvas,labels);
const guard=eval('('+input.check+')'),ready=shot=>guard({shot,final:true}).ready;
assert.equal(ready('twin-speaker-playing'),true);assert.equal(ready('twin-speaker-idle'),false);
marker.kind='switch';assert.equal(ready('twin-speaker-playing'),false);marker.kind='media';
marker.stale=true;assert.equal(ready('twin-speaker-playing'),false);marker.stale=false;
label.hidden=true;assert.equal(ready('twin-speaker-playing'),false);label.hidden=false;
label.textContent='Lounge speaker';assert.equal(ready('twin-speaker-playing'),false);
marker.label='idle';marker.look='off';assert.equal(ready('twin-speaker-idle'),false);
label.textContent='Lounge speaker \u00b7 idle';assert.equal(ready('twin-speaker-idle'),true);
assert.equal(ready('twin-speaker-playing'),false);
""", {'root': ROOT.as_posix(), 'check': demo.SURFACE_STATE})
        self.assertEqual(code, 0, output)

    def test_speaker_capture_refreshes_each_state_and_isolates_two_stills(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed as seed
        self.assertIn('twin-speaker', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-speaker', demo.SHOTS)
        self.assertEqual(demo._still_names(['twin-speaker']), ['twin-speaker-playing', 'twin-speaker-idle'])
        now = seed.demo_morning()
        fake = Mock(states={seed.DEMO_SPEAKER_ENTITY: dict(state='playing', attributes={})})
        data = dict(seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock(), _fake=fake)
        desktop, served = Mock(), Mock(port=12345)
        served.browser.return_value = nullcontext(desktop)
        captured = []
        def record(page, name, *args, **kwargs):
            captured.append((name, fake.states[seed.DEMO_SPEAKER_ENTITY]['state']))
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(demo, '_wait_surface'), patch.object(seed, '_require_demo_storage'), \
             patch.object(demo, '_save_still', side_effect=record):
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path(directory), ['twin-speaker'])
        self.assertEqual(captured, [('twin-speaker-playing', 'playing'), ('twin-speaker-idle', 'idle')])
        refreshes = [c for c in desktop.evaluate.call_args_list if 'live.refresh(true)' in str(c.args[0])]
        self.assertEqual(len(refreshes), 2)
        # The porch step faces the speaker and then stands back in the front yard: the
        # default step faces away from the house wall, so the label would stay hidden.
        steps = [c for c in desktop.evaluate.call_args_list if 'levels?.go' in str(c.args[0])]
        self.assertEqual(len(steps), 1)
        self.assertIn('face', steps[0].args[0])
        self.assertIn('immediate: true', steps[0].args[0])
        self.assertEqual(steps[0].args[1], demo.SPEAKER_STANDPOINT)
        desktop.evaluate.return_value = False
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(demo, '_wait_surface'), patch.object(seed, '_require_demo_storage'), \
             patch.object(demo, '_save_still'), self.assertRaisesRegex(RuntimeError, 'could not be focused'):
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path(directory), ['twin-speaker'])
        waits = [c for c in desktop.wait_for_function.call_args_list if c.kwargs.get('arg') in ('twin-speaker-playing', 'twin-speaker-idle')]
        self.assertEqual([c.kwargs['arg'] for c in waits], ['twin-speaker-playing', 'twin-speaker-idle'])
        self.assertTrue(all(demo.SURFACE_STATE in c.args[0] for c in waits))
        with tempfile.TemporaryDirectory() as directory, patch.object(demo, '_capture_staged') as capture:
            demo.capture(directory, ['twin-overview', 'twin-speaker'])
            self.assertEqual([c.args[1] for c in capture.call_args_list], [['twin-overview'], ['twin-speaker']])
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            for name in ('twin-speaker-playing', 'twin-speaker-idle', 'unrequested'):
                (out / (name + '.png')).write_bytes(b'demo')
            demo._clear_shots(out, ['twin-speaker'])
            self.assertEqual([p.name for p in out.iterdir()], ['unrequested.png'])

    def test_mowing_coverage_capture_path(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        self.assertIn('twin-mowing-coverage', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-mowing-coverage', demo.SHOTS)
        self.assertIn('twin-mowing-coverage', demo.SURFACE_LABELS)
        now = demo_seed.demo_morning()
        data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, served = Mock(), Mock(port=12345)
        served.browser.return_value = nullcontext(desktop)
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(demo, '_wait_surface'), patch.object(demo, '_assert_surface') as guard, \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path(directory), ['twin-mowing-coverage'])
        guard.assert_called_once_with(desktop, 'twin-mowing-coverage', final=True)
        self.assertEqual([c.args[1] for c in save.call_args_list], ['twin-mowing-coverage'])
        self.assertTrue(any('mowCoverage' in str(c.args[0]) for c in desktop.wait_for_function.call_args_list))
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as capture:
            demo.capture(out, ['twin-overview', 'twin-mowing-coverage'])
            self.assertEqual([c.args[1] for c in capture.call_args_list], [['twin-overview'], ['twin-mowing-coverage']])

    def test_coverage_seed_job_and_restore(self):
        code = r'''
from tools import demo_seed as seed
from tools.demo_capture import isolated_data
with isolated_data():
    data,fake=seed.seed()
    from services import ha_api,mower_jobs
    history,positions=ha_api.get_history,ha_api.get_position_history
    seed.seed_mowing_coverage(fake)
    assert fake.orig['get_history'] is history
    assert fake.orig['get_position_history'] is positions
    rows=ha_api.get_history(seed.DEMO_MOWER_ENTITY,24)
    job=mower_jobs.latest_job(rows)
    assert job and job['end'] is None
    gps=ha_api.get_position_history('device_tracker.demo_clover',job['start'])
    assert len(gps)>20
    assert len(mower_jobs.job_runs(rows,gps,job))==1
    assert ha_api.get_state('switch.demo_clover_front')['state']=='on'
    assert ha_api.get_state('sensor.demo_clover_progress')['state']=='50'
    assert not fake.calls
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_mowing_mode_capture_path(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        self.assertIn('twin-mowing-mode', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-mowing-mode', demo.SHOTS)
        self.assertIn('twin-mowing-mode', demo.SURFACE_LABELS)
        now = demo_seed.demo_morning()
        data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, served = Mock(), Mock(port=12345)
        served.browser.return_value = nullcontext(desktop)
        desktop.evaluate.return_value = [420, 350]
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(demo, '_wait_surface'), patch.object(demo, '_assert_surface') as guard, \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path(directory), ['twin-mowing-mode'])
        desktop.mouse.click.assert_called_once_with(420, 350)
        desktop.wait_for_selector.assert_called_once_with('[data-mowing-bar]:not([hidden])')
        guard.assert_called_once_with(desktop, 'twin-mowing-mode', final=True)
        self.assertEqual([c.args[1] for c in save.call_args_list], ['twin-mowing-mode'])
        self.assertTrue(any("v.live.setMode('mowing')" in str(c.args[0]) for c in desktop.evaluate.call_args_list))
        settles = [c.args[0] for c in desktop.evaluate.call_args_list if 'mowing camera never settled' in str(c.args[0])]
        self.assertEqual(len(settles), 2)
        self.assertTrue(all(demo.MOWING_CAMERA_SETTLE in script for script in settles))
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as capture:
            demo.capture(out, ['twin-overview', 'twin-mowing-mode'])
            self.assertEqual([c.args[1] for c in capture.call_args_list], [['twin-overview'], ['twin-mowing-mode']])

    def test_mowing_zone_editor_shot_and_seed(self):
        sys.path.insert(0, str(ROOT))
        from tools import demo_capture as demo
        self.assertIn('twin-mowing-zone-editor', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-mowing-zone-editor', demo.SHOTS)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as capture:
            demo.capture(out, ['twin-overview', 'twin-mowing-zone-editor'])
            self.assertEqual([call.args[1] for call in capture.call_args_list], [['twin-overview'], ['twin-mowing-zone-editor']])
        code = r'''
import os, sys
from pathlib import Path
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')]
from tools import demo_seed as seed
from tools.demo_capture import isolated_data
os.environ.pop('CHAUFFEUR_DATA_DIR',None)
try: seed.seed_mow_zones(None)
except RuntimeError: pass
else: raise AssertionError('seed must require isolated storage')
with isolated_data():
    data,fake=seed.seed()
    from services import ha_api
    original_registry=ha_api.get_entity_registry
    registry_undo=fake.orig.pop('get_entity_registry',None)
    seed.seed_mowing_mode(fake)
    assert fake.orig['get_entity_registry'] is original_registry
    fake.orig['get_entity_registry']=registry_undo or original_registry
    from services import twin_store,ha_api,mower_adapters
    zones=twin_store.current_model()['site']['mow_zones']
    assert len(zones)==2 and all(z['mower']=='demo-mower' for z in zones)
    assert seed.visible_strings(zones)<=seed.INVENTED_TEXT
    registry=ha_api.get_entity_registry()
    areas=mower_adapters.adapter_for(seed.DEMO_MOWER_ENTITY,registry).areas(seed.DEMO_MOWER_ENTITY,ha_api.get_states(),registry,ha_api.get_services())
    assert areas['supported'] and {a['key'] for a in areas['areas']}=={z['area'] for z in zones}
    assert not fake.calls
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_robot_mower_capture_path(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        self.assertIn('twin-robot-mower', demo.OPT_IN_SHOTS)
        self.assertIn('twin-robot-mower', demo.SURFACE_LABELS)
        self.assertEqual(demo._still_names(['twin-robot-mower']), ['twin-robot-mower'])
        now = demo_seed.demo_morning()
        data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop = Mock()
        served = Mock(port=12345)
        served.browser.return_value = nullcontext(desktop)
        probe = dict(calls=20, triangles=1000, programs=8, mower_nodes=2, mower_only_programs=0)
        desktop.evaluate.return_value = probe
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(demo, '_wait_surface'), patch.object(demo, '_assert_surface'), \
             patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path(directory), ['twin-robot-mower'])
            cost = json.loads((Path(directory) / 'twin-robot-mower.json').read_text())
        self.assertEqual(list(cost), ['default', 'default_hidden', 'mower_shot', 'mower_shot_hidden'])
        self.assertEqual(cost['mower_shot'], probe)
        probes = [c.args[1] for c in desktop.evaluate.call_args_list if c.args[0] == demo.ROBOT_MOWER_COST]
        self.assertEqual(probes, [False, True, False, True])
        desktop.route.assert_not_called()
        self.assertEqual([call.args[1] for call in save.call_args_list], ['twin-robot-mower'])
        self.assertTrue(any(call.args[-1] == demo.ROBOT_MOWER_CAMERA
                            for call in desktop.evaluate.call_args_list if call.args))
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as capture:
            demo.capture(out, ['twin-overview', 'twin-robot-mower'])
        self.assertEqual([call.args[1] for call in capture.call_args_list], [['twin-overview'], ['twin-robot-mower']])

    def test_sound_capture_is_registered_opt_in_isolated_and_writes_diagnostics(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        self.assertIn('twin-sound', demo.OPT_IN_SHOTS)
        self.assertNotIn('twin-sound', demo.SHOTS)
        self.assertEqual(demo.SURFACE_LABELS['twin-sound'], 'Sound control on, yard water and fire pit playing')
        self.assertEqual(demo._still_names(['twin-sound']), ['twin-sound', 'twin-sound-wall'])
        now = demo_seed.demo_morning()
        data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        desktop, served = Mock(), Mock(port=12345)
        served.browser.return_value = nullcontext(desktop)
        probe = dict(calls=20, triangles=1000, programs=8)
        diagnostic = dict(stats=dict(enabled=True, voices=6, types=dict(mower=1, fan=1)))
        desktop.evaluate.side_effect = lambda code, *_args: dict(diagnostic) if code == '() => window.__twin.soundCaptureStats' else dict(probe)
        sound_toggle = Mock()
        desktop.locator.side_effect = lambda selector: sound_toggle if selector == '[data-mode="sound"]' else Mock(is_visible=lambda: False)
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(demo, '_wait_surface'), patch.object(demo, '_assert_surface'), \
             patch.object(demo, '_settle'), patch.object(demo, '_save_still') as save:
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path(directory), ['twin-sound'])
            result = json.loads((Path(directory) / 'twin-sound.json').read_text())
        self.assertEqual(result['render']['off'], result['render']['on'])
        self.assertEqual([c.args[1] for c in save.call_args_list], ['twin-sound', 'twin-sound-wall'])
        self.assertEqual(sound_toggle.click.call_count, 2)
        self.assertNotIn('--autoplay-policy=no-user-gesture-required', served.browser.call_args.kwargs['launch_args'])
        self.assertEqual(served.browser.call_count, 1)
        self.assertEqual(result['autoplay'], 'gesture')
        self.assertEqual(result['wall']['autoplay'], 'gesture')
        self.assertEqual(result['stats']['types'], dict(mower=1, fan=1))
        self.assertEqual(result['wall']['stats']['types'], dict(mower=1, fan=1))
        self.assertEqual(sum(c.args[0] == demo.SOUND_READY for c in desktop.wait_for_function.call_args_list), 2)
        with tempfile.TemporaryDirectory() as out, patch.object(demo, '_capture_staged') as capture:
            demo.capture(out, ['twin-overview', 'twin-sound'])
        self.assertEqual([c.args[1] for c in capture.call_args_list], [['twin-overview'], ['twin-sound']])

    def test_sound_diagnostic_scripts_execute_120_frames_and_optional_latency(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        driver = PRELUDE + r'''
let soundFrames=0;
globalThis.requestAnimationFrame=fn=>queueMicrotask(fn);
const ctx={state:'running',baseLatency:.01};
const types={mower:1,fan:1};let voices=6,enabled=true;
const engineStats={enabled,voices,types,mainMs:0};
window.__twin={sound:{stats:()=>Object.assign(engineStats,{enabled,voices,mainMs:soundFrames}),context:()=>ctx},
 renderer3:{info:{reset(){},render:{calls:8,triangles:42},programs:[1,2]}},render(){soundFrames++;}};
const stats=await eval(input.stats);
assert.equal(soundFrames,120);assert.equal(stats.frames,120);assert.equal(stats.mainMs,60.5);
assert.deepEqual(stats.ctx,{state:'running',baseLatency:.01,outputLatency:null});
assert.equal(stats.stats.voices,6);assert.deepEqual(stats.stats.types,{mower:1,fan:1});
assert.equal(window.__twin.soundCaptureStats,stats);
assert.notEqual(stats.stats,engineStats);assert.notEqual(stats.stats.types,types);
engineStats.voices=0;engineStats.mainMs=999;types.mower=0;types.fan=0;
assert.equal(stats.stats.voices,6);assert.equal(stats.stats.mainMs,120);
assert.deepEqual(stats.stats.types,{mower:1,fan:1});types.mower=1;types.fan=1;
const ready=eval('('+input.ready+')');assert.equal(ready(),true);
for(const key of ['mower','fan']){types[key]=0;assert.equal(ready(),false);types[key]=1;}
voices=4;assert.equal(ready(),false);voices=6;enabled=false;assert.equal(ready(),false);
const render=eval('('+input.render+')')();
assert.deepEqual(render,{calls:8,triangles:42,programs:2});
'''
        code, output = run_node(driver, dict(root=ROOT.as_posix(), stats=demo.SOUND_STATS, render=demo.SOUND_RENDER, ready=demo.SOUND_READY))
        self.assertEqual(code, 0, output)

    def test_sound_still_readiness_matches_measurement_for_desktop_and_wall(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        from twin_editor_dom import PRELUDE, run_node
        driver = PRELUDE + r'''
location.pathname='/house/twin';
for(const [tag,id] of [['canvas',''],['button','sound-mode'],['input','twin-sound-volume']]){
 const el=new Element(tag);el.id=id;document.body.append(el);
}
const toggle=document.querySelector('#sound-mode');toggle.dataset.mode='sound';toggle.setAttribute('aria-pressed','true');
for(const id of ['twin-modes','twin-mode-key']){const el=new Element('div');el.id=id;document.body.append(el);}
const section=new Element('section');section.dataset.modeKey='sound';document.querySelector('#twin-mode-key').append(section);
const s={enabled:true,voices:5,types:{mower:1,fan:1}};
window.__twin={ready:true,plan:{buildings:[{id:'synth-house'}]},stats:()=>({triangles:42}),sound:{stats:()=>s}};
const check=eval('('+input.check+')'),ready=eval('('+input.ready+')');
for(const shot of ['twin-sound','twin-sound-wall']){
 const spec={shot,final:true};
 assert.equal(check(spec).ready,true);assert.equal(ready(),true);
 for(const [object,key,bad] of [[s,'voices',4],[s,'enabled',false],[s.types,'mower',0],[s.types,'fan',0]]){
  const good=object[key];object[key]=bad;
  assert.equal(check(spec).ready,false);assert.equal(ready(),false);
  assert.equal(check({shot}).ready,true,'pre-gesture surface can still become ready');object[key]=good;
 }
 toggle.setAttribute('aria-pressed','false');assert.equal(check(spec).ready,false);
 toggle.setAttribute('aria-pressed','true');
 document.querySelector('#twin-mode-key').hidden=true;assert.equal(check(spec).ready,false);
 document.querySelector('#twin-mode-key').hidden=false;
}
'''
        code, output = run_node(driver, dict(root=ROOT.as_posix(), check=demo.SURFACE_STATE, ready=demo.SOUND_READY))
        self.assertEqual(code, 0, output)

    def test_sound_capture_relaunches_with_flag_only_when_gesture_context_stays_suspended(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo, demo_seed
        now = demo_seed.demo_morning()
        data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                    panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
        first, fallback, served = Mock(), Mock(), Mock(port=12345)
        served.browser.side_effect = [nullcontext(first), nullcontext(fallback)]
        probe = dict(calls=20, triangles=1000, programs=8)
        first.evaluate.side_effect = lambda code, *_: 'suspended' if code == demo.SOUND_CONTEXT_STATE else dict(probe)
        fallback.evaluate.side_effect = lambda *_: dict(probe)
        first.wait_for_function.side_effect = lambda code, **_: (_ for _ in ()).throw(RuntimeError('gesture blocked')) if code == demo.SOUND_CONTEXT_RUNNING else None
        for page in (first, fallback):
            page.locator.return_value.is_visible.return_value = False
        capture_sound = demo._capture_sound
        def capture_prepared(page, *args, **kwargs):
            if page is fallback:
                self.assertTrue(any(c.args[0] is fallback and c.args[4] == 'family'
                                    for c in prepare.call_args_list))
            return capture_sound(page, *args, **kwargs)
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(demo, '_wait_surface'), patch.object(demo, '_assert_surface'), \
             patch.object(demo, '_settle'), patch.object(demo, '_save_still'), \
             patch.object(demo, 'prepare', wraps=demo.prepare) as prepare, \
             patch.object(demo, '_capture_sound', side_effect=capture_prepared):
            demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path(directory), ['twin-sound'])
            result = json.loads((Path(directory) / 'twin-sound.json').read_text())
        launches = [call.kwargs['launch_args'] for call in served.browser.call_args_list]
        self.assertNotIn('--autoplay-policy=no-user-gesture-required', launches[0])
        self.assertIn('--autoplay-policy=no-user-gesture-required', launches[1])
        self.assertEqual(result['autoplay'], 'flag')
        self.assertEqual(result['wall']['autoplay'], 'flag')
        fallback.clock.set_fixed_time.assert_called_once_with(now)
        self.assertTrue(any('chauffeur_device_token' in c.args[0] for c in fallback.add_init_script.call_args_list))
        fallback.context.route.assert_called_once()

    def test_sound_capture_does_not_fallback_for_a_running_context_or_missing_voices(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from tools import demo_capture as demo
        page = Mock()
        page.evaluate.return_value = 'running'
        page.wait_for_function.side_effect = lambda code, **_: (_ for _ in ()).throw(RuntimeError('voice failure')) if code == demo.SOUND_CONTEXT_RUNNING else None
        with tempfile.TemporaryDirectory() as directory, patch.object(demo, '_settle'):
            with self.assertRaisesRegex(RuntimeError, 'voice failure'):
                demo._capture_sound(page, Mock(), Mock(), Path(directory))

    def test_sound_seed_guard_and_roundtrip(self):
        code = r'''
import os, sys
from pathlib import Path
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')]
from tools import demo_seed as seed
from tools.demo_capture import isolated_data
os.environ.pop('CHAUFFEUR_DATA_DIR',None)
try: seed.seed_sound(None)
except RuntimeError: pass
else: raise AssertionError('seed must require isolated storage')
with isolated_data():
    data,fake=seed.seed()
    capture_time='2030-06-18T09:00:00-04:00'
    seed.seed_sound(fake,capture_time=capture_time)
    from services import twin_store
    model=twin_store.current_model()
    pool=model['site']['pool']
    assert fake.states[pool['drive']['entity']]['state']=='on'
    pits=model['site']['fire_pit']
    if isinstance(pits,dict): pits=[pits]
    assert any(fake.states.get(p.get('entity'),{}).get('state')=='on' for p in pits)
    assert any(f['type'] in ('waterfall','fountain') and fake.states.get(f.get('entity'),{}).get('state')=='on' for f in model['effect_fixtures'])
    assert any(p.get('object_kind')=='mower' and fake.states[p['mower_entity']]['state']=='mowing' for p in model['site']['furniture'])
    assert fake.states['fan.demo_sound_ceiling']['state']=='on'
    assert any(d['id']=='demo-sound-fan' and d['area_id']=='demo-living' for d in fake.devices)
    assert fake.states['device_tracker.demo_clover']['last_updated']==capture_time
    import copy
    devices=copy.deepcopy(model['buildings'][0]['devices'])
    fan_devices=copy.deepcopy([d for d in fake.devices if d['id']=='demo-sound-fan'])
    seed.seed_sound(fake,capture_time=capture_time)
    model=twin_store.current_model()
    assert model['buildings'][0]['devices']==devices
    assert [d for d in fake.devices if d['id']=='demo-sound-fan']==fan_devices
    assert sum(d['id']=='device:demo-sound-fan' for d in devices)==1
    assert sum(d['id']=='demo-sound-fan' for d in fake.devices)==1
    from main import house_live
    from starlette.requests import Request
    layout=house_live(Request({'type':'http','headers':[],'query_string':b''}))
    marker=next(m for m in layout['markers'] if m['entity_id']=='fan.demo_sound_ceiling')
    assert marker['placed'] and marker['location_valid']
    assert marker['at']==[18,11,9.5] and marker['host']['ceiling']=='rm1'
    import math
    def check_clearance(model):
        from services.twin_ha import _inside
        site=model['site']
        pit=next(p for p in site['fire_pit'] if p['id']=='demo-sound-pit')
        at,radius=pit['at'],pit['radius']
        assert at==[55,32] and radius==2
        def boundary_distance(poly):
            distances=[]
            for a,b in zip(poly,poly[1:]+poly[:1]):
                dx,dy=b[0]-a[0],b[1]-a[1]
                u=max(0,min(1,((at[0]-a[0])*dx+(at[1]-a[1])*dy)/(dx*dx+dy*dy))) if dx or dy else 0
                distances.append(math.dist(at,[a[0]+u*dx,a[1]+u*dy]))
            return min(distances)
        def clears(poly):
            assert len(poly)>=3
            assert not _inside(at,poly) and boundary_distance(poly)>radius
        assert _inside(at,site['lot']) and boundary_distance(site['lot'])>radius
        for building in model['buildings']:
            angle=math.radians(building.get('rotation',0));c,s=math.cos(angle),math.sin(angle)
            x,y=building.get('position',[0,0])
            footprints=[row[key] for rows,key in [('levels','outline'),('rooms','polygon'),('roofs','area')]
                        for row in building.get(rows,[]) if row.get(key)]
            assert footprints,building['id']
            for poly in footprints: clears([[x+px*c-py*s,y+px*s+py*c] for px,py in poly])
        clears(site['pool']['polygon'])
        for tree in site.get('planting',[]):
            assert math.dist(at,tree['at'])>radius
    check_clearance(model)
    # Exercise the alternate demo with its existing tree and pool as well.
    seed.seed_view_modes()
    seed.seed_sound(fake,capture_time=capture_time)
    model=twin_store.current_model()
    assert model['site']['planting']
    check_clearance(model)
    assert not fake.calls
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_robot_mower_seed_guard_and_roundtrip(self):
        code = r'''
import os, sys
from pathlib import Path
sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')]
from tools import demo_seed as seed
from tools.demo_capture import isolated_data
os.environ.pop('CHAUFFEUR_DATA_DIR',None)
try:
    seed.seed_robot_mower(None)
except RuntimeError:
    pass
else:
    raise AssertionError('seed must require isolated storage')
with isolated_data():
    data,fake=seed.seed()
    seed.seed_robot_mower(fake)
    from services import twin_store,twin_ha
    model=twin_store.current_model()
    rows=model['site']['furniture']
    assert {p['asset'] for p in rows}=={'builtin-mower','builtin-mower-dock'}
    assert seed.visible_strings(rows)<=seed.INVENTED_TEXT
    assert fake.states[seed.DEMO_MOWER_ENTITY]['state']=='mowing'
    assert not fake.calls
    sources=twin_ha.mower_sources(model,{'available':True,'devices':[
        {'entity_id':seed.DEMO_MOWER_ENTITY,'entities':[e[0] for e in fake.devices[-1]['entities']]}]},states=fake.states)
    assert sources['demo-mower']['position']=='device_tracker.demo_clover'
    assert sources['demo-mower']['battery']=='sensor.demo_clover_battery'
    assert sources['demo-mower']['progress']=='sensor.demo_clover_progress'
print('robot mower isolated fake seed passed')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class CookedViewerDemoTests(unittest.TestCase):
    def test_cooked_viewer_demo_worker_stub_preserves_cooked_files_worker(self):
        sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
        from twin_editor_dom import PRELUDE, run_node
        tree = ast.parse(SCRIPT.read_text(encoding='utf-8'))
        block = next(n for n in ast.walk(tree) if isinstance(n, ast.If)
                     and ast.unparse(n.test) == "'twin-cooked-viewer' in shots")
        init_call = next(c for c in ast.walk(block) if isinstance(c, ast.Call)
                         and isinstance(c.func, ast.Attribute) and c.func.attr == 'add_init_script')
        init_script = ast.literal_eval(init_call.args[0])
        code, output = run_node(PRELUDE + r'''
const nativeCalls=[];
class NativeWorker {
 constructor(url, options){this.url=url;this.options=options;nativeCalls.push([url,options]);}
 postMessage(m){this.last=m;}
 terminate(){}
}
window.Worker=NativeWorker;
eval(input.script);
const cooked=new window.Worker('/static/twin/cooked/load_worker.js',{type:'module',name:'cooked-files'});
assert.equal(cooked instanceof NativeWorker,true,'cooked-files must delegate to NativeWorker');
assert.equal(nativeCalls.length,1);
const tiles=new window.Worker('/static/twin/baked/tile_worker.js',{type:'module',name:'baked-tiles'});
assert.equal(tiles instanceof NativeWorker,false,'baked-tiles must be intercepted');
let reply;tiles.onmessage=e=>{reply=e.data;};
tiles.postMessage({type:'tiles',id:7,requests:[{}]});
await Promise.resolve();
assert.equal(reply.id,7);assert.equal(reply.pixels[0],255);assert.deepEqual(reply.failed,[]);
''', dict(root=ROOT.as_posix(), script=init_script))
        self.assertEqual(code, 0, output)


if __name__ == '__main__':
    unittest.main()
