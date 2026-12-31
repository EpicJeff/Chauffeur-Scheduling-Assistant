"""Street editor: rendered isolation and real workspace lifecycle, no browser."""
import ast
import hashlib
import json
import re
from pathlib import Path
from jinja2 import Environment
from twin_live_node_rig import run
from test_twin_editor_shell_js import Page
from test_twin_editor_history_js import DRIVER as HISTORY_DRIVER, STUBS

ROOT = Path(__file__).resolve().parents[1]


def test_page():
    source = (ROOT / 'templates/house_editor.html').read_text(encoding='utf-8')
    source = re.sub(r"\{% include .*?%\}", '', source)
    env = Environment()
    env.filters['ver'] = lambda s: s
    template = env.from_string(source)
    inputs = dict(request={'url': {'path': '/house/editor'}}, twin_manifest={},
                  twin_object_schema={}, twin_modules=lambda: [])
    ordinary = template.render(**inputs)
    assert hashlib.sha256(ordinary.encode()).hexdigest() == '994ed1682493313b183132d30003c21847c27d400ac013ff4fbd0f04c74a6fea'
    street = template.render(**inputs, street_house_id='cape_cod_a', street_house_name='Cape Cod A')
    page = Page(street)
    assert 'data-street-house="cape_cod_a"' in street
    assert '<title>Cape Cod A, street house</title>' in street
    for id in ['editor-houses', 'editor-manage-sources', 'properties-your-place', 'menu-upload',
               'menu-director', 'menu-advanced', 'menu-start-over', 'editor-genbar',
               'dock-tab-argyle', 'rail-sheet', 'rail-add-effect', 'rail-add-anchor', 'editor-equipment-menu']:
        assert 'inert' in page.by_id(id)['attrs'], id
    assert page.by_id('street-save')['text'] == 'Save to the street'
    assert page.by_id('street-back')['text'] == 'Back to the street'
    print('  ok ordinary render byte-identical; street title, actions and inert controls')


DRIVER = r"""
try {
 const {openStreetHouse,mountStreetActions}=await import(file('static/twin/editor/street_house.js'));
 const calls=[];let seq=0;
 window.fetch=globalThis.fetch=async(url,init)=>{calls.push({url,body:JSON.parse(init.body)});return {ok:true,text:async()=>JSON.stringify({round:++seq,opened:{buildings:[]}})};};
 assert.equal(await openStreetHouse(),null);
 document.body.dataset.streetHouse='cape_cod_a';document.body.dataset.streetHouseName='Cape Cod A';
 for(const prefix of ['', '/api/hassio_ingress/TEST'])for(const slash of ['', '/']){
  location.href='https://example.test'+prefix+'/house/street/cape_cod_a/house/editor'+slash;
  (new Function('location','window',config.baseScript))(new URL(location.href),window);
  const street=await openStreetHouse();
  assert.equal(calls.at(-1).url,'https://example.test'+prefix+'/api/house/street-houses/cape_cod_a/open');
  assert.deepEqual(calls.at(-1).body,{from:'work'});
  assert.equal(street.back,'https://example.test'+prefix+'/house');
 }
 const street=await openStreetHouse();
 // The tools call the panel directly: its stand-in must offer all the real one does.
 for(const id of ['editor-log','editor-messages','editor-panel-scroll','editor-quick-replies','editor-message']){const n=document.createElement('div');n.id=id;document.body.append(n);}
 {const form=document.createElement('form');form.id='editor-say';form.append(document.createElement('button'));document.body.append(form);}
 const {createPanel}=await import(file('static/twin/editor/panel.js')),said=[],quiet=street.panel(text=>said.push(text));
 const real=createPanel({afterSay:async()=>{}});
 assert.deepEqual(Object.keys(quiet).sort(),Object.keys(real).sort(),'the quiet panel offers every panel method');
 for(const key of Object.keys(quiet))assert.equal(typeof quiet[key],'function',key);
 quiet.message('Add a floor before drawing.');quiet.message('');assert.deepEqual(said,['Add a floor before drawing.']);real.dispose();
 for(const id of ['street-save','street-back','street-reset','street-status']){const n=document.createElement('button');n.id=id;document.body.append(n);}
 let pending=true,gesture=false,preview=false,busy=false,loads=0,clears=0,saves=0,confirm=false;
 const alerts=[];window.showGlobalAlert=t=>alerts.push(t);window.promptConfirm=async()=>confirm;
 let release;const gate=new Promise(r=>release=r);
 const actions=mountStreetActions({street,signal:new AbortController().signal,
  blocked:()=>pending||gesture||preview,busy:value=>busy=value,
  state:()=>({plan:{buildings:[]},round:street.round,view:{}}),
  reload:async()=>{loads++;},clear:()=>clears++,
  save:async()=>{saves++;await gate;throw Error('Saving is not ready yet.');}});
 await actions.save();assert.equal(saves,0);
 pending=false;gesture=true;await actions.save();assert.equal(saves,0);
 gesture=false;preview=true;await actions.save();assert.equal(saves,0);
 preview=false;const saving=actions.save();await wait(0);
 assert.equal(document.getElementById('street-save').disabled,true);
 assert.equal(document.getElementById('street-back').disabled,true);assert.equal(busy,true);
 release();await saving;assert.equal(busy,false);assert.equal(document.getElementById('street-save').disabled,false);
 assert.equal(alerts.at(-1),'Saving is not ready yet.');
 const before=calls.length;await actions.reset();assert.equal(calls.length,before);
 confirm=true;await actions.reset();assert.equal(calls.at(-1).body.from,'original');assert.equal(loads,1);assert.equal(clears,1);
 assert.equal(street.round,seq);
 const {createVisibility}=await import(file('static/twin/editor/visibility.js'));
 const writes=[];const storage={getItem:()=>null,setItem:(key,value)=>writes.push(key)};
 const v=createVisibility({houseId:street.visibilityHouse,storage});v.forHouse(street.visibilityHouse,[]);
 assert.ok(writes.every(k=>k.includes('street:cape_cod_a')));
 assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
 console.log('  ok open addresses, blocked save, busy/error recovery, reset confirmation and storage');process.exit(0);
}catch(e){console.error(e.stack);process.exit(1);}
"""

def boot_driver(ordinary=False):
    # Reuse the established renderer doubles and server fixture, keeping the
    # actual editor, API, edit queue, history, visibility and device scripts.
    driver = HISTORY_DRIVER[:HISTORY_DRIVER.index("const {boot}=await import")]
    driver = driver.replace("location.search='?test=1';", "location.search='?test=1';document.body.dataset.streetHouse='cape_cod_a';document.body.dataset.streetHouseName='Cape Cod A';location.href='https://example.test/house/street/cape_cod_a/house/editor';window.chfBase='../';")
    driver = driver.replace("const path=String(url).split('api/house/')[1];", """const path=String(url).split('api/house/')[1];
      requests.push([init.method||'GET',path]);
      if(path==='street-houses/cape_cod_a/open'){
        if(JSON.parse(init.body).from==='work') assert.equal(stateReads,0,'workspace opens before its first state read');
        else { piece('door').width=3;seq=0;rounds=[{id:0}];saved.clear();saved.set(0,structuredClone(plan)); }
        return response(200,{round:0,opened:plan});
      }
      assert.ok(config.allowed.some(([method,pattern])=>(init.method||'GET')===method&&new RegExp(pattern).test('/api/house/'+path.split('?')[0])),'workspace allowlist: '+path);""")
    driver = driver.replace('const writes=[],reverts=[];', 'const requests=[],writes=[],reverts=[];')
    driver = driver.replace('globalThis.sceneRenders=0;', '''globalThis.sceneRenders=0;
    globalThis.startCounts={bake:0,status:0,look:0};
    const storageReads=[],storageWrites=[];
    globalThis.localStorage=window.localStorage={getItem:key=>{storageReads.push(key);return null;},setItem:(key,value)=>storageWrites.push(key)};''')
    if ordinary:
        driver = driver.replace("document.body.dataset.streetHouse='cape_cod_a';document.body.dataset.streetHouseName='Cape Cod A';", '')
        driver = driver.replace("assert.ok(config.allowed.some(([method,pattern])=>(init.method||'GET')===method&&new RegExp(pattern).test('/api/house/'+path.split('?')[0])),'workspace allowlist: '+path);", '')
        return driver + r"""
 const {boot}=await import(file('static/twin/editor/editor.js'));await boot();
 assert.ok(window.__editor.ready,alerts.join('\n'));
 assert.deepEqual(startCounts,{bake:1,status:1,look:1});
 assert.ok(sheetReads>0);assert.equal(sessionStarts,1);
 assert.ok(globalThis.lookRequests.includes('opened'));
 document.dispatchEvent(new Event('chf-twin-update'));await wait(10);
 assert.ok(requests.some(([,path])=>path==='twin/revision'));
 assert.ok(globalThis.houseOptions);
 assert.ok(storageReads.includes('chauffeur.editor.visibility.house'));
 console.log('  ok ordinary editor retains bake, status, looks, revision check, sheets and session starters');process.exit(0);
}catch(e){console.error(e.stack);process.exit(1);}
"""

    driver += r"""
 const {boot}=await import(file('static/twin/editor/editor.js'));await boot();
 assert.ok(window.__editor.ready,alerts.join('\n'));
 assert.equal(sheetReads,0);assert.equal(sessionStarts,1);
 assert.deepEqual(startCounts,{bake:0,status:0,look:0});
 assert.ok(!storageReads.includes('chauffeur.editor.visibility.house'));
 assert.ok(!storageWrites.includes('chauffeur.editor.visibility.house'));
 assert.ok(storageWrites.some(key=>key==='chauffeur.editor.visibility.street:cape_cod_a'));
 assert.equal(globalThis.lookQueueOptions,undefined);assert.equal(globalThis.houseOptions,undefined);
 assert.equal(document.getElementById('editor-house-name').textContent,'Cape Cod A, street house');
 const hooks=window.__twinEditor;
 const editGate=deferred();holdResponse=editGate;
 const editing=hooks.op({op:'resize_opening',building:'b',id:'door',width:4});
 await until(()=>writes.length===1);
 const alertsBefore=alerts.length;
 await press(document.getElementById('street-save'));await wait(10);
 assert.equal(alerts.length,alertsBefore,'saving to the street is refused while an edit is in flight');
 assert.notEqual(document.getElementById('street-status').textContent,'Saving to the street?');
 editGate.resolve();await editing;
 await until(()=>!document.getElementById('rail-undo').disabled);
 await press(document.getElementById('rail-undo'));await until(()=>reverts.length===1&&!document.getElementById('rail-redo').disabled);
 assert.equal(piece('door').width,3);
 await press(document.getElementById('rail-redo'));await until(()=>reverts.length===2);
 assert.equal(piece('door').width,4);
 await press(document.getElementById('street-reset'));
 await until(()=>document.getElementById('street-status').textContent==='Opened the original');
 assert.equal(piece('door').width,3);assert.equal(editorView.plan.buildings[0].openings[0].width,3);
 assert.equal(document.getElementById('rail-undo').disabled,true);
 assert.equal(document.getElementById('rail-redo').disabled,true);
 assert.equal(sheetReads,0);assert.equal(globalThis.lookRequests,undefined);
 const before=stateReads;await wait(100);assert.equal(stateReads,before);
 assert.ok(!requests.some(([,p])=>/build|weather|revision|sheets/.test(p)));
 assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
 console.log('  ok real editor boot, one edit, undo and redo remain on the allowlist; no household starters');process.exit(0);
}catch(e){console.error(e.stack);process.exit(1);}
"""
    return driver


def allowlist():
    tree = ast.parse((ROOT / 'services/twin_street_scope.py').read_text(encoding='utf-8'))
    reads, writes = set(), set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id == 'READS': reads.update(ast.literal_eval(node.value))
            if node.targets[0].id == 'WRITES': writes.update(ast.literal_eval(node.value))
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == 'update':
            name = node.value.func.value.id
            (reads if name == 'READS' else writes).update(ast.literal_eval(node.value.args[0]))
    return [(method, '^' + re.sub(r'\{[^}]+\}', '[^/]+', path) + '$') for method, path in [('GET', p) for p in reads] + list(writes)]


def test_scene():
    from test_twin_editor_ortho_js import BASE_DRIVER
    from twin_editor_dom import run_node
    source = BASE_DRIVER.replace('const view=await mountTwin(', "location.search='?test=1&neighbourhood=1';\nconst view=await mountTwin(").replace('preserveCamera:true', 'preserveCamera:true,houseOnly:true,liveUpdates:false')
    source = source.replace('createSceneTools({view,', 'createSceneTools({houseOnly:true,view,')
    source = '\n'.join(
        "const sceneRequests=[];window.fetch=globalThis.fetch=async(url)=>{sceneRequests.push(String(url));return {ok:true,status:200,json:async()=>({materials:[],items:[],imports:[],entries:{},revision:0}),text:async()=>JSON.stringify({entries:{}})};};"
        if line.startswith('window.fetch=globalThis.fetch=') else line
        for line in source.splitlines())
    source += r"""
await tools.refreshLink(true);
assert.equal(view.neighbourhood,null);assert.equal(view.neighbourhoodEnabled,false);
await view.setNeighbourhoodEnabled(true);assert.equal(view.neighbourhood,null);
assert.ok(sceneRequests.every(url=>!/(weather-state|neighbourhood|ha\/link|bakes|looks)/.test(url)),sceneRequests.join('\n'));
for(const url of sceneRequests){
 if(new URL(url,'http://localhost/house/editor').pathname.includes('/static/')) continue;
 assert.ok(url.includes('api/house/'),url);
 const route='/'+url.slice(url.indexOf('api/house/')).split('?')[0];
 assert.ok(input.allowed.some(([method,pattern])=>method==='GET'&&new RegExp(pattern).test(route)),route);
}
abort.abort();view.dispose();console.log('  ok real scene has no neighbourhood, weather polling, HA reads or bake');process.exit(0);
"""
    plan = json.loads((ROOT / 'static/twin/neighbourhood/templates/cape_cod_a.json').read_text(encoding='utf-8'))['plan']
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(source, {'root': ROOT.as_posix(), 'flat': plan, 'kit': kit, 'allowed': allowlist()}, timeout=90)
    print(output)
    assert code == 0


def test_server_page():
    # The established route fixture uses only a temporary store and fake auth.
    from test_twin_ha_routes import Ctx
    from unittest.mock import patch
    import main
    with Ctx() as ctx, patch('services.twin_site.start_bearing_job') as bearing:
        for suffix in ('', '/'):
            response = ctx.client.get('/house/street/cape_cod_a/house/editor' + suffix, headers=ctx.mum)
            assert response.status_code == 200, response.text
            html = response.text
            assert "window.chfBase = location.pathname.endsWith('/house/editor/')" in html
            assert 'data-street-house="cape_cod_a"' in html
            assert '<title>Cape Cod A, street house</title>' in html
            assert 'id="top-nav-bar"' not in html
            assert 'x-data="adminGate()"' not in html
            assert 'id="chat-overlay-container"' not in html
            assert 'initChatStream();' not in html
            assert "setInterval(check, 5 * 60 * 1000)" not in html
            assert 'window.chfAdminSession' in html and 'window.showGlobalAlert' in html
        bearing.assert_not_called()
        response = ctx.client.get('/house/editor', headers=ctx.mum)
        assert response.status_code == 200
        assert 'data-street-house=' not in response.text
        bearing.assert_called_once()
    print('  ok real page route retains auth/dialog wrapper, omits nav startup and skips bearing job')


if __name__ == '__main__':
    test_page()
    test_server_page()
    base_script = re.search(r'window.chfBase = location.pathname[^;]+;', (ROOT / 'templates/house_editor.html').read_text(encoding='utf-8'))[0]
    result = run(DRIVER, {'baseScript': base_script})
    if result: raise SystemExit(result)
    ids = sorted(set(re.findall(r'\bid="([^"{}]+)"', (ROOT / 'templates/house_editor.html').read_text(encoding='utf-8'))))
    ids += ['rail-' + name for name in 'move rotate scale select undo redo copy paste library add-effect'.split()]
    stubs = STUBS + '\nexport const startFinishedLightBake=()=>{};'
    stubs = stubs.replace('export const createBakeQueue=()=>({', 'export const createBakeQueue=()=>{startCounts.bake++;return ({').replace('setRound(){},dispose(){}});', 'setRound(){},dispose(){}});};')
    stubs = stubs.replace('export const createStatusChip=()=>({update(){}});', 'export const createStatusChip=()=>{startCounts.status++;return {update(){}};};')
    stubs = stubs.replace('globalThis.lookQueueOptions=options,', 'startCounts.look++,globalThis.lookQueueOptions=options,')
    config = {'ids': ids, 'stubs': stubs, 'allowed': allowlist()}
    result = run(boot_driver(), config)
    if result: raise SystemExit(result)
    result = run(boot_driver(ordinary=True), config)
    if result: raise SystemExit(result)
    test_scene()
