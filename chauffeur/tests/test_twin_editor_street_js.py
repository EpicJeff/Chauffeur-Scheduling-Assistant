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
  assert.equal(street.back,'https://example.test'+prefix+'/house/twin');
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

HISTORY_LIST_DRIVER = r"""
try {
 const {createTimeline}=await import(file('static/twin/editor/timeline.js'));
 for(const id of ['editor-history','editor-history-list','editor-progress','editor-step-count','editor-history-note','time-chip','time-actions','time-return','time-now']){
  const n=document.createElement(id.startsWith('time-')?'button':'div');n.id=id;n.scrollIntoView=()=>{};document.body.append(n);}
 const reset='This street house was reset. Open it again.',alerts=[];
 window.showGlobalAlert=text=>alerts.push(text);window.chfBase='/';
 const settle=async()=>{for(let i=0;i<5;i++)await wait(0);};
 const rows=[{id:1,kind:'load'},{id:2,kind:'edit'}],mine={name:'mine',buildings:[]},theirs={name:'theirs',buildings:[]};
 async function visit(generation,answer){
  alerts.length=0;const calls=[],previews=[],abort=new AbortController();
  let state={current_round:2,rounds:structuredClone(rows),plan:mine,cost:{total:0},...(generation==null?{}:{generation})};
  window.fetch=globalThis.fetch=async(url,init)=>{
   const path=url.split('api/house/')[1],sent=init.body?JSON.parse(init.body):undefined;calls.push({path,sent,raw:init.body});
   const [status,data]=answer(path);return {ok:status===200,status,text:async()=>JSON.stringify(data)};};
  const timeline=createTimeline({getState:()=>state,render:async()=>{},onPreview:v=>previews.push(v),signal:abort.signal});
  timeline.sync();await timeline.scrubTo(0).catch(e=>alerts.push(e.message));await settle();
  const shown=timeline.preview();
  if(shown){document.getElementById('time-return').click();await settle();}
  abort.abort();return {calls,previews,state,shown,timeline};
 }
 const round=path=>path.startsWith('twin/rounds/')?[200,{plan:mine}]:null;
 // An ordinary return names the house it means, and only a street house does.
 let r=await visit(7,p=>round(p)||(p==='twin/revert'?[200,{round:3}]:[200,{current_round:3,rounds:[...rows,{id:3,kind:'revert'}],plan:mine,generation:7}]));
 assert.deepEqual(r.calls.find(c=>c.path==='twin/revert').sent,{round:1,generation:7});
 assert.equal(r.state.current_round,3);assert.deepEqual(alerts,[]);
 r=await visit(null,p=>round(p)||(p==='twin/revert'?[200,{round:3}]:[200,{current_round:3,rounds:rows,plan:mine}]));
 assert.equal(r.calls.find(c=>c.path==='twin/revert').raw,'{"round":1}','the household request is unchanged');
 // The house was reset elsewhere: say so, and never take over the other tab's house.
 const other=[200,{current_round:9,rounds:[{id:9,kind:'load'}],plan:theirs,generation:8}];
 r=await visit(7,p=>round(p)||(p==='twin/revert'?[409,{detail:reset}]:other));
 assert.deepEqual(alerts,[reset]);assert.equal(r.state.plan,mine);assert.equal(r.state.generation,7);
 r=await visit(7,p=>round(p)||(p==='twin/revert'?[404,{detail:'No such twin round.'}]:other));
 assert.deepEqual(alerts,[reset]);assert.equal(r.state.plan,mine);
 // Looking at a step that went with the reset says the same and gives the tools back.
 for(const state of [other,[409,{detail:reset}]]){
  r=await visit(7,p=>p==='editor/state'?state:[404,{detail:'No such build or round.'}]);
  assert.equal(r.shown,null);assert.deepEqual(alerts,[reset]);assert.equal(r.state.plan,mine);assert.equal(r.previews.at(-1),false);
 }
 r=await visit(7,()=>[409,{detail:reset}]);
 assert.deepEqual(alerts,[reset]);assert.equal(r.previews.at(-1),false);
 // A step that was only pruned keeps its own words.
 for(const generation of [7,null]){
  r=await visit(generation,p=>p==='editor/state'?[200,{current_round:2,rounds:[rows[1]],plan:mine,...(generation?{generation}:{})}]:[404,{detail:'No such build or round.'}]);
  assert.deepEqual(alerts,['That step is no longer kept.']);assert.equal(r.state.rounds.length,1);
 }
 // The step is gone and the next read fails too: the person hears about that one.
 for(const generation of [7,null]){
  r=await visit(generation,p=>round(p)||(p==='twin/revert'?[404,{detail:'No such twin round.'}]:[503,{detail:'Try again.'}]));
  assert.deepEqual(alerts,['Try again.']);assert.equal(r.state.plan,mine);
  r=await visit(generation,p=>p==='editor/state'?[503,{detail:'Try again.'}]:[404,{detail:'No such build or round.'}]);
  assert.deepEqual(alerts,['Try again.']);assert.equal(r.previews.at(-1),false,'the tools come back');
 }
 assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
 console.log('  ok history list names the house, says when it was reset, and leaves the household request alone');process.exit(0);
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
        return response(200,{round:0,generation:7,opened:plan});
      }
      assert.ok(config.allowed.some(([method,pattern])=>(init.method||'GET')===method&&new RegExp(pattern).test('/api/house/'+path.split('?')[0])),'workspace allowlist: '+path);""")
    driver = driver.replace("const {round}=JSON.parse(init.body);reverts.push(round);", "const {round,generation:revGen}=JSON.parse(init.body);reverts.push(round);revertGens.push(revGen);")
    driver = driver.replace("const body=JSON.parse(init.body),op=body.op||body.edit;writes.push({path,op:structuredClone(op)});", "const body=JSON.parse(init.body),op=body.op||body.edit;writes.push({path,op:structuredClone(op),generation:body.generation});")
    driver = driver.replace('const writes=[],reverts=[];', 'const requests=[],writes=[],reverts=[],revertGens=[];')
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
 assert.equal(document.getElementById('editor-house-name').textContent,'Cape Cod A');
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
 assert.equal(writes.at(-1).generation,7,'street op sends workspace generation');
 assert.equal(revertGens.at(-1),7,'street undo sends workspace generation');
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
assert.equal(typeof view.render,'function','the real viewer can make a save picture');
assert.ok(view.renderer3.domElement,'the real viewer exposes the picture source');
assert.ok(view.materialManifest,'the real viewer exposes the material manifest');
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


SAVE_DRIVER = r"""
try {
 const {openStreetHouse,mountStreetActions}=await import(file('static/twin/editor/street_house.js'));
 const {saveStreetHouse}=await import(file('static/twin/editor/street_save.js'));
 const {decodeLight}=await import(file('static/twin/neighbourhood/light.js'));
 const template=structuredClone(config.template),opened=structuredClone(template.plan),plan=structuredClone(opened);
 // Unknown catalogue metadata and an absent optional list must never leak into PUT.
 template.label='Catalogue name';delete template.optional;
 document.body.dataset.streetHouse=template.id;document.body.dataset.streetHouseName='Cape Cod A';
 location.href='http://example.test/api/hassio_ingress/TEST/house/street/cape_cod_a/house/editor/';window.chfBase='../../';
 // Match the actual slash-aware base script rather than inventing a URL root.
 (new Function('location','window',config.baseScript))(new URL(location.href),window);
 window.twinManifest=structuredClone(config.kit.manifest);
 const prefix='http://example.test/api/hassio_ingress/TEST/',workspace=prefix+'house/street/cape_cod_a/';
 let round=3,generation=5,stateGen=5,stateStatus=200,copy=false,putStatus=200,putDetail='stale or refused',failPath='',putCount=0,putBody,from='original',onRead=()=>{},onPut=()=>{};
 const response=(status,data)=>({ok:status===200,status,text:async()=>JSON.stringify(data)});
 const calls=[];
 window.fetch=globalThis.fetch=async(url,init={})=>{
  url=String(url);calls.push([url,init]);if(init.signal?.aborted)throw Object.assign(Error('aborted'),{name:'AbortError'});
  if(url.endsWith(failPath)&&failPath)throw Error('offline');
  if(url===prefix+'api/house/street-houses/cape_cod_a/open')return response(200,{opened,template,round,generation,from,saved:null});
  if(url===prefix+'api/house/street-houses')return response(200,[{id:template.id,edited:copy}]);
  if(url.endsWith('/neighbourhood/templates/cape_cod_a.json'))return response(200,config.template);
  if(url===workspace+'api/house/twin/kit/modern_farmhouse')return response(200,config.kit);
  if(url===workspace+'api/house/twin/materials/manifest')return response(200,{entries:{'household-test':{kind:'material',household:true,params:{},maps:{}}}});
  if(url===workspace+'api/house/editor/state'){onRead();return response(stateStatus,stateStatus===200?{current_round:round,generation:stateGen}:{detail:'This street house was reset. Open it again.'});}
  if(url===prefix+'api/house/street-houses/cape_cod_a'&&init.method==='PUT'){
   putCount++;putBody=JSON.parse(init.body);onPut();return response(putStatus,putStatus===200?{id:template.id,rev:'new'}:{detail:putDetail});
  }
  throw Error('unexpected request '+url);
 };
 const street=await openStreetHouse(),startTemplate=street.template,startOpened=street.opened;
 assert.deepEqual(street.template,template);assert.equal(street.from,'original');assert.equal(street.generation,5);
 const stages=[];street.progress=text=>stages.push(text);street.currentRound=()=>round;
 // The DOM rig records drawing but has no PNG encoder; give only canvases
 // the browser's standard encoder boundary, leaving the save code real.
 const create=document.createElement.bind(document);
 document.createElement=tag=>{const node=create(tag);if(tag==='canvas')node.toDataURL=type=>{
  assert.equal(type,'image/png');assert.equal(node.width,240);assert.equal(node.height,180);
  return 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aZ3sAAAAASUVORK5CYII=';
 };return node;};
 const canvas=document.createElement('canvas');let pictures=0;
 canvas.width=390;canvas.height=844;const cuts=[],make=document.createElement;
 document.createElement=tag=>{const node=make(tag);if(tag==='canvas'){const ctx=node.getContext('2d');node.getContext=()=>({...ctx,drawImage:(...a)=>cuts.push(a)});}return node;};
 const view={render(){pictures++;},renderer3:{domElement:canvas}};
 const pristine=JSON.stringify(plan);
 const nothing=await saveStreetHouse({street,plan,round,view});
 assert.equal(nothing.message,'Nothing has changed yet.');assert.equal(putCount,0);
 street.from='work';
 assert.equal((await saveStreetHouse({street,plan,round,view})).message,'Nothing has changed yet.');
 assert.equal(putCount,0,'a resumed original remains a no-op');street.from='original';
 copy=true;
 const result=await saveStreetHouse({street,plan,round,view});
 assert.ok(result.message.startsWith('Saved to the street'));assert.equal(putCount,1);
 assert.ok(cuts.length);for(const [,x,y,w,h,...to] of cuts){assert.ok(Math.abs(w/h-4/3)<1e-9&&Math.abs(w-390)<1e-9&&x===0&&y>0,'a tall view is cut, not squashed');assert.deepEqual(to,[0,0,240,180]);}
 assert.deepEqual(putBody.template.optional,[]);assert.ok(Object.keys(putBody.template).every(k=>config.headers.includes(k)));
 assert.equal(putBody.generation,5,'PUT sends workspace generation');
 assert.ok(putBody.thumbnail.startsWith('data:image/png;base64,'));assert.equal(pictures,1);
 assert.equal(decodeLight(Uint8Array.from(atob(putBody.light),c=>c.charCodeAt(0))).id,template.id);
 assert.equal(JSON.stringify(plan),pristine,'saving does not mutate working edits');
 plan.site={items:[]};
 plan.buildings[0].materials.door.color='#123456';
 const noted=await saveStreetHouse({street,plan,round,view});
 assert.ok(noted.message.includes('The site was left out.'));assert.equal(putCount,2);
 assert.equal(putBody.template.plan.buildings[0].materials.door.color,'#123456','the real edit bridge keeps the changed finish');
 assert.strictEqual(street.template,startTemplate);assert.strictEqual(street.opened,startOpened,'second save keeps the starting pair');
 for(const stage of ['Preparing the house…','Loading materials…','Building the house…','Encoding the light house…','Taking a picture…','Saving to the street…'])assert.ok(stages.includes(stage),stage);

 // Keep the real street transport and encoder for failure paths; only replace
 // expensive pure stages. Verify every stub's exports against the real module.
 globalThis.saveMode='ok';globalThis.duringBuild=()=>{};
 const builderStub=`export async function buildLightHouse(t,k,o){
  globalThis.builderKit=k;await o.pause();globalThis.duringBuild();
  if(globalThis.saveMode==='build')throw Error('bad geometry');
  let n=globalThis.saveMode==='large'?60000:3;
  if(globalThis.saveMode==='vertices')n=65536;
  const m={slot:{slot:'cladding',id:'test'},position:Array(n*3).fill(0),normal:Array(n*3).fill(0),uv:Array(n*2).fill(0),index:Array.from({length:n*3},(_,i)=>i%n),ranges:[]};
  if(globalThis.saveMode==='range')m.position[0]=70;
  return {id:t.id,hash:o.hash,meshes:[m]};
 }`;
 const editStub=`export function templateFromEdit(base,opened,plan){if(globalThis.saveMode==='template')throw Error('Repair the wall and save again.');const [w,d]={wider:[1.2,0],deeper:[0,-1.2],nearly:[.9,-.9]}[globalThis.saveMode]||[0,0];
  return {template:{...base,frontage_ft:base.frontage_ft+w,depth_ft:base.depth_ft+d,plan},notes:['Other buildings were left out.']};}`;
 const stubs=new Map([['../neighbourhood/light_builder.js',builderStub],['../neighbourhood/template_edit.js',editStub]]);
 for(const [path,source]of stubs){
  const actual=await import(new URL(path,file('static/twin/editor/street_save.js')));
  const stub=await import('data:text/javascript,'+encodeURIComponent(source));
  assert.deepEqual(Object.keys(stub),Object.keys(actual),'stub matches real exports: '+path);
 }
 registerHooks({resolve(spec,ctx,next){if(ctx.parentURL.includes('street_save.js?failures')&&stubs.has(spec))return {url:'data:text/javascript,'+encodeURIComponent(stubs.get(spec)),shortCircuit:true};return next(spec,ctx);}});
 const {saveStreetHouse:save}=await import(file('static/twin/editor/street_save.js')+'?failures');
 const edited=structuredClone(plan);edited.buildings[0].name='Changed';
 const invoke=()=>save({street,plan:edited,round:3,view});
 for(const [mode,words]of [['template',/Repair the wall/],['build',/build.*light house|make.*light house/i],['range',/too large|range|smaller/i],['vertices',/too.*complex|simplify/i],['large',/1 MB/]]){
  saveMode=mode;const before=putCount;await assert.rejects(invoke(),words);assert.equal(putCount,before,mode+' refused before PUT');
 }
 saveMode='ok';
 assert.ok(Object.values(builderKit.manifest).every(row=>Object.keys(row.files).length===0));
 assert.ok(builderKit.manifest['household-test'],'fresh household materials are present');
 // A new size changes which lots take the house, so the save says so.
 const said=async mode=>{saveMode=mode;const {message,notes}=await invoke();saveMode='ok';assert.deepEqual(notes,['Other buildings were left out.']);return message;};
 const grew='smaller lots may show a different house',shrank='other lots may show it',plain='Saved to the street. Other buildings were left out.';
 const size=(w,d,what)=>` This house is now ${Math.round(startTemplate.frontage_ft+w)} by ${Math.round(startTemplate.depth_ft+d)} ft, so ${what}.`;
 assert.equal(await said('wider'),plain+size(1.2,0,grew));
 assert.equal(await said('wider'),plain,'the same size as the last save');
 assert.equal(await said('deeper'),plain+size(0,-1.2,shrank),'compared with the last save, not with the opened house');
 for(const mode of ['nearly','ok'])assert.equal(await said(mode),plain,'under a foot is the same size');
 // Work resumed after a save starts from an older house than the street shows.
 street.saved={frontage_ft:startTemplate.frontage_ft+3,depth_ft:startTemplate.depth_ft};
 assert.equal(await said('wider'),plain+size(1.2,0,shrank));
 for(const path of ['/kit/modern_farmhouse','/materials/manifest','/editor/state']){
  failPath=path;const before=putCount;await assert.rejects(invoke(),/again|edits|connect/i);assert.equal(putCount,before);
 }
 failPath='';duringBuild=()=>round=4;let before=putCount;
 await assert.rejects(invoke(),/The house changed while it was being saved\. Save again\./);assert.equal(putCount,before);
 round=3;duringBuild=()=>{};putStatus=409;
 await assert.rejects(invoke(),/The house changed while it was being saved\. Save again\./);
 putStatus=200;stateStatus=409;before=putCount;
 await assert.rejects(invoke(),/This street house was reset\. Open it again\./);assert.equal(putCount,before);
 stateStatus=200;stateGen=6;before=putCount;
 await assert.rejects(invoke(),/This street house was reset\. Open it again\./);assert.equal(putCount,before);
 stateGen=5;putStatus=409;putDetail='This street house was reset. Open it again.';
 await assert.rejects(invoke(),/This street house was reset\. Open it again\./);
 putDetail='stale or refused';
 putStatus=500;await assert.rejects(invoke(),/again|edits/i);putStatus=200;
 for(const [status,words]of [[401,/Home Assistant sidebar/],[403,/as a parent/],[413,/Simplify/],[400,/Fix the house/]]){
  putStatus=status;await assert.rejects(invoke(),words);
 }
 putStatus=200;failPath='/api/house/street-houses/cape_cod_a';
 await assert.rejects(invoke(),/connection.*again/);failPath='';
 view.render=()=>{throw Error('capture failed');};before=putCount;
 await assert.rejects(invoke(),/picture.*again|picture.*edits/i);assert.equal(putCount,before);view.render=()=>{};
 const controller=new AbortController();street.signal=controller.signal;
 duringBuild=()=>controller.abort();before=putCount;await assert.rejects(invoke(),{name:'AbortError'});assert.equal(putCount,before);
 delete street.signal;duringBuild=()=>{};
 const lastMoment=new AbortController();street.signal=lastMoment.signal;
 street.progress=text=>{if(text==='Saving to the street…')lastMoment.abort();};before=putCount;
 await assert.rejects(invoke(),{name:'AbortError'});assert.equal(putCount,before,'leaving immediately before PUT stores nothing');
 delete street.signal;
 for(const id of ['street-save','street-back','street-reset','street-status']){const n=document.createElement('button');n.id=id;document.body.append(n);}
 const lifecycle=new AbortController();let release;const gate=new Promise(r=>release=r);
 window.showGlobalAlert=()=>{};
 const actions=mountStreetActions({street,signal:lifecycle.signal,blocked:()=>false,busy:()=>{},state:()=>({plan:edited,round:3,view}),reload:async()=>{},clear(){},
  save:async()=>{await gate;return {message:'Saved to the street. Other buildings were left out.'};}});
 const saving=actions.save();await wait(0);
 const leave=new Event('beforeunload',{cancelable:true});window.dispatchEvent(leave);assert.equal(leave.defaultPrevented,true);
 release();await saving;assert.ok(document.getElementById('street-status').textContent.includes('Other buildings were left out.'));
 const leaveAfter=new Event('beforeunload',{cancelable:true});window.dispatchEvent(leaveAfter);assert.equal(leaveAfter.defaultPrevented,false);
 lifecycle.abort();
 console.log('  ok real save pipeline, headers, bytes, notes, repeat save, every failure and leaving guard');process.exit(0);
}catch(e){console.error(e.stack);process.exit(1);}
"""


def test_save(base_script):
    from twin_neighbourhood_template_gate import template_kit
    tree = ast.parse((ROOT / 'services/twin_street_houses.py').read_text(encoding='utf-8'))
    headers = next(ast.literal_eval(node.value) for node in tree.body
                   if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'HEADERS' for t in node.targets))
    template = json.loads((ROOT / 'static/twin/neighbourhood/templates/cape_cod_a.json').read_text(encoding='utf-8'))
    result = run(SAVE_DRIVER, dict(baseScript=base_script, template=template, kit=template_kit(), headers=sorted(headers)), timeout=180)
    assert result == 0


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
    test_save(base_script)
    result = run(DRIVER, {'baseScript': base_script})
    if result: raise SystemExit(result)
    result = run(HISTORY_LIST_DRIVER, {})
    if result: raise SystemExit(result)
    ids = sorted(set(re.findall(r'\bid="([^"{}]+)"', (ROOT / 'templates/house_editor.html').read_text(encoding='utf-8'))))
    ids += ['rail-' + name for name in 'move rotate scale select undo redo copy paste library add-effect'.split()]
    stubs = STUBS
    stubs = stubs.replace('export const createBakeQueue=()=>({', 'export const createBakeQueue=()=>{startCounts.bake++;return ({').replace('setRound(){},dispose(){}});', 'setRound(){},dispose(){}});};')
    stubs = stubs.replace('export const createStatusChip=()=>({update(){}});', 'export const createStatusChip=()=>{startCounts.status++;return {update(){}};};')
    stubs = stubs.replace('globalThis.lookQueueOptions=options,', 'startCounts.look++,globalThis.lookQueueOptions=options,')
    config = {'ids': ids, 'stubs': stubs, 'allowed': allowlist()}
    result = run(boot_driver(), config)
    if result: raise SystemExit(result)
    result = run(boot_driver(ordinary=True), config)
    if result: raise SystemExit(result)
    test_scene()
