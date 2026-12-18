"""Scene hierarchy, shared layer rows, keyboard and virtual selection under Node."""
from pathlib import Path
import json
import os
import sys
import tempfile
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DRIVER = PRELUDE + r"""
const {createSceneTree, sceneRows}=await import(file('static/twin/editor/scene_tree.js'));
const {createLayers}=await import(file('static/twin/editor/dock.js'));
const {createVisibility}=await import(file('static/twin/editor/visibility.js'));
let plan={buildings:[{id:'b',name:'House',levels:[{id:'L',name:'Ground',elevation:0}],
 rooms:[{id:'r',name:'Kitchen',level:'L',walls:['w']}],walls:[{id:'w',level:'L',joints:['a','b']}],
 openings:[{id:'o',wall:'w',kind:'door'}],items:[{id:'i',host:{floor:'r'}}],anchors:[{id:'a',host:{wall:'w'}},{id:'d',device:'dev',host:{floor:'r'}}],
 roofs:[{id:'roof',level:'L'}],stairs:[{id:'stair',level:'L'}]}],
 light_fixtures:{'light.kitchen':[{id:'light',ref:'floor',building:'b',level:'L',host:{floor:'r'}}]},
 effect_fixtures:[{id:'effect',building:'b',level:'L',host:{floor:'r'}}],
 site:{terraces:[{id:'pad'}],hardscape:[{id:'path'}],beds:[{id:'bed'}],edges:[{id:'edge'}],pool:{id:'pool',features:[{id:'spa',kind:'spa'},{id:'steps',kind:'steps'},{id:'ledge',kind:'ledge'}]},fire_pit:{id:'pit'},fence:[{id:'fence'}],yard_rooms:[{id:'yardroom'}],planting:[{id:'plant'}],furniture:[{id:'chair'}]}};
const rows=sceneRows(plan),by=id=>rows.find(r=>r.id===id);
assert.equal(by('L').parent.id,'b');assert.equal(by('r').parent.id,'L');
for(const id of ['w','o','i','a','d','light','effect'])assert.equal(by(id).parent.id,'r',id);
assert.equal(rows.filter(r=>r.parent?.id==='r').length,7);
assert.equal(by('spa').parent.id,'pool');assert.equal(by('steps').parent.id,'pool');assert.equal(by('ledge').parent.id,'pool');
assert.deepEqual(rows.filter(r=>r.parent?.id==='yard').map(r=>r.id),['pad','path','bed','edge','pool','pit','fence','yardroom','plant','chair']);
console.log('  ok building/floor/room descendants and ordered yard/pool hierarchy');
const scalarAt={buildings:[{id:'b2',levels:[{id:'L2',elevation:0}],rooms:[{id:'r2',level:'L2',polygon:[[0,0],[10,0],[10,10],[0,10]]}],walls:[{id:'w2',level:'L2'}],items:[{id:'shelf',level:'L2',host:{wall:'w2'},at:11}],anchors:[{id:'switch',level:'L2',at:3}]}],site:{}};
const scalarRows=sceneRows(scalarAt);assert.equal(scalarRows.find(r=>r.id==='shelf').parent.id,'L2');assert.equal(scalarRows.find(r=>r.id==='switch').parent.id,'L2');
console.log('  ok a wall-hosted piece whose at is a distance along the wall is not read as a point');
const porchPlan={buildings:[{id:'b3',levels:[{id:'L3',elevation:0}],rooms:[{id:'porch:p',kind:'porch',level:'L3',polygon:[[0,0],[8,0],[8,6],[0,6]]}],porches:[{id:'porch:p',level:'L3',polygon:[[0,0],[8,0],[8,6],[0,6]]}],walls:[],openings:[]}],site:{}};
assert.equal(sceneRows(porchPlan).filter(r=>r.id==='porch:p').length,1);
console.log('  ok a porch that is also a room is listed once');
{
 const p=structuredClone(plan);p.buildings[0].rooms[0].polygon=[[0,0],[10,0],[10,10],[0,10]];p.light_fixtures={
  'light.hall':[{id:'anchored-point',ref:'absolute',at:[5,5,4],anchor:{host:{kind:'wall',id:'w',building:'b'},local:[1,0,4]}}],
  'light.bar':[{id:'anchored-line',ref:'absolute',path:[[5,5,4],[6,5,4]],anchors:[null,{host:{kind:'wall',id:'w',building:'b'},local:[1,0,4]}]}]
 };
 const rows=sceneRows(p,{devices:[{entity_id:'light.hall',name:'Hall friendly name'}]});
 for(const id of ['anchored-point','anchored-line']){const row=rows.find(r=>r.id===id);assert.equal(row.parent.id,'r');assert.equal(row.building,'b');}
 assert.equal(rows.find(r=>r.id==='anchored-point').name,'Hall friendly name');assert.equal(rows.find(r=>r.id==='anchored-line').name,'light.bar');
 const {sceneSearch}=await import(file('static/twin/editor/scene_tree.js'));assert.ok(sceneSearch(rows,'hall friendly').matches.has(rows.find(r=>r.id==='anchored-point').key));
 console.log('  ok anchored fixtures resolve room and entity names');
}
{
 const failures=[];
 const check=(name,fn)=>{try{fn();console.log('  ok '+name);}catch(e){failures.push(name+': '+e.message);}};
 const b={id:'offset',position:[30,40],rotation:37,levels:[{id:'L',elevation:0}],
  walls:[{id:'outer',level:'L',joints:['a','b']}],rooms:[{id:'inside',level:'L',walls:['outer'],polygon:[[0,0],[10,0],[10,10],[0,10]]}]};
 const world=([x,y])=>{const a=b.rotation*Math.PI/180;return [30+x*Math.cos(a)-y*Math.sin(a),40+x*Math.sin(a)+y*Math.cos(a),4];};
 const host={kind:'wall',id:'outer',building:b.id};
 check('exterior anchored points and lines stay on the level of a moved rotated building',()=>{
  const p={buildings:[b],light_fixtures:{'light.porch':[
   {id:'outside-point',at:world([5,-1]),anchor:{host}},
   {id:'outside-line',path:[world([6,-1]),world([7,-1])],anchors:[{host},{host}]}]}};
  for(const id of ['outside-point','outside-line'])assert.equal(sceneRows(p).find(r=>r.id===id).parent.id,'L');
 });
 check('unanchored interior fixtures use building local coordinates',()=>{
  const p={buildings:[b],light_fixtures:{'light.inside':[{id:'inside-light',building:b.id,at:world([5,5])}]}};
  assert.equal(sceneRows(p).find(r=>r.id==='inside-light').parent.id,'inside');
 });
 check('shared wall vanity lights follow the run room even when it is second',()=>{
  // This case uses a standalone shared wall with real runFrame geometry instead of relying on demo ordering.
  const shared={id:'shared',position:[0,0],levels:[{id:'L',elevation:0,ceiling:8}],
   joints:[{id:'a',at:[10,0]},{id:'b',at:[10,16]}],walls:[{id:'wall',level:'L',joints:['a','b'],thickness:.4}],
   rooms:[{id:'bedroom',level:'L',walls:['wall'],polygon:[[10,0],[20,0],[20,16],[10,16]]},
    {id:'bathroom',level:'L',walls:['wall'],polygon:[[0,0],[10,0],[10,16],[0,16]]}],
   runs:[{id:'run:0',kind:'bath',host:{wall:'wall',side:'left'},at:8,elements:[{type:'vanity',width_in:60,upper:{type:'mirror',lights:{entity:'light.bath',style:'sconces',ids:['vanity-1','vanity-2']}}}]}]};
  const plan={buildings:[shared],light_fixtures:{'light.bath':['vanity-1','vanity-2'].map(id=>({id,at:[10.5,8,4],anchor:{host:{kind:'wall',id:'wall',building:'shared'}}}))}};
  // The lights sit on the bedroom side on purpose: the run's room must win over geometry.
  const rows=sceneRows(plan);assert.equal(rows.find(r=>r.id==='run:0').parent.id,'bathroom');
  for(const id of ['vanity-1','vanity-2'])assert.equal(rows.find(r=>r.id===id).parent.id,'bathroom');
 });
 check('a light on a wall kept whole past a T-junction lists under the room holding it',()=>{
  const t={id:'t',position:[0,0],levels:[{id:'L',elevation:0}],walls:[{id:'long',level:'L',joints:['a','c']}],
   rooms:[{id:'den',level:'L',joints:['a','b','c','d'],polygon:[[0,0],[10,0],[10,10],[0,10]]}]};
  const p={buildings:[t],light_fixtures:{'light.den':[{id:'den-sconce',at:[5,0.5,5],anchor:{host:{kind:'wall',id:'long',building:'t'}}},
   {id:'den-outside',at:[5,-0.5,5],anchor:{host:{kind:'wall',id:'long',building:'t'}}}]}};
  const rows=sceneRows(p);assert.equal(rows.find(r=>r.id==='den-sconce').parent.id,'den');assert.equal(rows.find(r=>r.id==='den-outside').parent.id,'L');
 });
 assert.deepEqual(failures,[]);
}
const pane=document.createElement('div');pane.id='dock-pane-scene';document.body.append(pane);
const floorHost=document.createElement('aside');floorHost.id='editor-floors';pane.append(floorHost);
const host=document.createElement('div');host.clientHeight=160;floorHost.append(host);
const visibility=createVisibility({storage:null});let selected=null;
const tree=createSceneTree({host,getPlan:()=>plan,getSelection:()=>selected,select:r=>{selected=r;tree.reveal(r.id);},visibility,
 floors:{current:()=> 'b:L',hidden:()=>false}});
const row=id=>host.querySelector(`[data-scene-id="${id}"]`);
const disclosure=id=>row(id).querySelector('[data-row-disclosure]');
const beforeExpansion=visibility.snapshot();
assert.equal(disclosure('b').getAttribute('aria-label'),'Collapse House');
assert.equal(disclosure('yard').getAttribute('aria-expanded'),'true');
assert.equal(disclosure('L').getAttribute('aria-expanded'),'true','current floor opens to rooms');
assert.equal(disclosure('r').getAttribute('aria-expanded'),'false','rooms start collapsed');
assert.equal(row('w'),null);
click(disclosure('r'));assert.equal(disclosure('r').getAttribute('aria-label'),'Collapse Kitchen');
assert.equal(row('r').getAttribute('aria-expanded'),'true');assert.ok(row('w'));
click(disclosure('r'));assert.equal(disclosure('r').getAttribute('aria-label'),'Expand Kitchen');
assert.equal(row('w'),null);row('r').focus();
fire(row('r'),'keydown',{key:'ArrowRight'});assert.equal(document.activeElement.dataset.sceneId,'r');assert.ok(row('w'));
fire(row('r'),'keydown',{key:'ArrowRight'});assert.equal(document.activeElement.dataset.sceneId,'w');
fire(row('w'),'keydown',{key:'ArrowLeft'});assert.equal(document.activeElement.dataset.sceneId,'r');
fire(row('r'),'keydown',{key:'ArrowLeft'});assert.equal(row('w'),null);assert.equal(document.activeElement.dataset.sceneId,'r');
fire(row('r'),'keydown',{key:'ArrowLeft'});assert.equal(document.activeElement.dataset.sceneId,'L');
assert.deepEqual(visibility.snapshot(),beforeExpansion,'expansion never enters persistent visibility state');
visibility.hide('r');visibility.lock('L');tree.reveal('w');
assert.equal(disclosure('r').getAttribute('aria-expanded'),'true','view selection opens ancestors');
assert.equal(row('w').style.opacity,'0.5');assert.equal(row('w').querySelector('[data-row-lock]').getAttribute('aria-pressed'),'true');
visibility.showAll();visibility.unlock('L');
click(disclosure('b'));assert.equal(row('L'),null);
selected={id:'w',building:'b'};tree.reveal('w');assert.ok(row('w'));assert.ok(row('L'));
click(disclosure('r'));tree.refresh();assert.equal(row('w'),null,'refresh preserves a collapsed selected branch');tree.reveal('w');
console.log('  ok default expansion, disclosure names/states, ARIA keys, inherited state and selection expands ancestors');
click(row('w').querySelector('[data-scene-select]'));assert.equal(selected.id,'w');assert.equal(selected.building,'b');
assert.equal(row('w').getAttribute('aria-selected'),'true');
click(row('w').querySelector('[data-row-eye]'));assert.equal(visibility.isHidden('w'),true);
assert.equal(row('w').style.opacity,'0.5');assert.equal(row('w').querySelector('[data-row-eye]').getAttribute('aria-label'),'Show Wall w');
assert.equal(row('w').querySelector('[data-row-eye]').getAttribute('aria-pressed'),'true');
visibility.hide('r');assert.equal(row('o').style.opacity,'0.5');visibility.showAll();
click(row('w').querySelector('[data-row-lock]'));assert.equal(visibility.isLocked('w'),true);
assert.equal(row('w').querySelector('[data-row-lock]').getAttribute('aria-label'),'Unlock Wall w');
click(row('w').querySelector('[data-scene-select]'));assert.equal(selected.id,'w','locked row can select');
selected={id:'chair'};tree.reveal('chair');assert.equal(row('chair').getAttribute('aria-selected'),'true');
row('w').focus();fire(row('w'),'keydown',{key:'ArrowDown'});assert.equal(document.activeElement.dataset.sceneId,'o');
fire(document.activeElement,'keydown',{key:'Enter'});assert.equal(selected.id,'o');
console.log('  ok row selection/reveal, inherited hiding, names/pressed and keyboard');
const layers=document.createElement('div');document.body.append(layers);const layerApi=createLayers({host:layers,visibility});
const kinds=['Walls','Rooms (floors and ceilings)','Openings','Roofs','Stairs','Items and furniture','Plants','Yard surfaces','Lights','Effects','Devices'];
assert.deepEqual(layers.querySelectorAll('[data-row-label]').map(n=>n.textContent),kinds);
for(const [name,domains] of [['Items and furniture',['item','anchor','furniture']],['Yard surfaces',['pad','hardscape','bed','edge','pool','fire_pit','fence','yard_room']],['Lights',['fixture']]]){
 const r=layers.querySelectorAll('.editor-scene-row').find(n=>n.querySelector('[data-row-label]').textContent===name);
 click(r.querySelector('[data-row-eye]'));click(r.querySelector('[data-row-lock]'));
 for(const kind of domains){assert.equal(visibility.isHidden('any',kind),true);assert.equal(visibility.isLocked('any',kind),true);}
}
console.log('  ok canonical layer kind groups use the same store');
plan={buildings:[{id:'one',levels:[{id:'L',elevation:0}]},{id:'two',levels:[{id:'L',elevation:0}]}],site:{}};
selected={id:'L',building:'two'};tree.refresh();tree.reveal('L');
for(const floor of host.querySelectorAll('[data-floor]'))assert.equal(floor.closest('[role="treeitem"]').getAttribute('aria-expanded'),null,'leaf floors have no disclosure');
assert.equal(host.querySelectorAll('[data-scene-id="L"]').filter(n=>n.getAttribute('aria-selected')==='true').length,1);
assert.equal(host.querySelector('[data-floor="two:L"]').closest('[data-scene-id]').getAttribute('aria-selected'),'true');
console.log('  ok identical floor ids in different buildings reveal one selected row');
plan={buildings:[{id:'big',levels:[{id:'floor',elevation:0},{id:'upper',elevation:10}],rooms:[{id:'upstairs',level:'upper'}],walls:Array.from({length:650},(_,i)=>({id:'wall'+i,level:'floor'}))},
 {id:'annex',name:'Pool house',levels:[{id:'L1',name:'Main floor',elevation:0}],rooms:[{id:'annex-room',level:'L1'}]}],site:{}};
selected=null;tree.refresh();
assert.equal(disclosure('floor').getAttribute('aria-expanded'),'false','other floors default collapsed');
assert.equal(disclosure('upper').getAttribute('aria-expanded'),'false');assert.equal(row('upstairs'),null);
assert.equal(disclosure('annex').getAttribute('aria-expanded'),'true');
tree.reveal('wall0');assert.ok(host.querySelectorAll('[data-scene-id]').length<100);selected={id:'wall640',building:'big'};tree.reveal('wall640');
assert.equal(row('wall640').getAttribute('aria-selected'),'true');assert.ok(host.scrollTop>0);
const mountedFloors=()=>pane.querySelectorAll('#editor-floors [data-floor]');
assert.deepEqual(mountedFloors().map(n=>n.dataset.floor),['big:floor','big:upper','annex:L1']);
assert.equal(mountedFloors().at(-1).textContent,'Pool house · Main floor');
host.scrollTop=0;fire(host,'scroll');assert.equal(selected.id,'wall640');tree.reveal('wall640');assert.equal(row('wall640').getAttribute('aria-selected'),'true');
assert.equal(mountedFloors().length,3,'all floor Choose controls survive virtual scroll');
plan=input.household;selected=null;tree.refresh();
const householdRows=sceneRows(plan);assert.ok(householdRows.length>300,'real fixture exercises a large hierarchy');
const expectedFloors=plan.buildings.flatMap(b=>b.levels.map(l=>`${b.id}:${l.id}`)).sort();
assert.deepEqual(mountedFloors().map(n=>n.dataset.floor).sort(),expectedFloors);
for(const b of plan.buildings){assert.ok(row(b.id));for(const l of b.levels)assert.ok(host.querySelector(`[data-floor="${b.id}:${l.id}"]`));}
for(const b of plan.buildings)for(const l of b.levels){const wall=b.walls.find(w=>w.level===l.id);if(wall){selected={id:wall.id,building:b.id};tree.reveal(wall.id);assert.ok(row(wall.id));assert.equal(mountedFloors().length,expectedFloors.length);}}
console.log('  ok real normalized household fixture opens and keeps every building floor mounted');
tree.dispose();layerApi.dispose();console.log('  ok >300 rows virtualise and preserve selection across scroll/reveal');
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js'));
const lampPlan={buildings:[{id:'lamps',position:[0,0],levels:[{id:'L',elevation:0,ceiling:8,outline:[[0,0],[10,0],[10,10],[0,10]]}],
 walls:[],rooms:[{id:'room',level:'L',polygon:[[0,0],[10,0],[10,10],[0,10]]}],openings:[],items:[],
 anchors:[{id:'lamp',kind:'anchor',object_kind:'lamp',host:{floor:'room',u:.5,v:.5}}],roof:{sections:[]}}],site:{},materials:{}};
const generated=buildTwin(lampPlan,{materials:{}},'low',{showAnchors:true});await generated.ready;
let lampRanges=0;generated.root.traverse(o=>{for(const r of o.userData.snapRanges||[])if(r.pieceId==='lamp'){
 assert.equal(r.visibilityKind,'fixture');lampRanges++;
}});assert.ok(lampRanges,'real generated lamps belong to Lights');
const masking=createPieceVisibility();masking.set([],['fixture']);masking.apply(generated.root);
generated.root.traverse(o=>{for(const r of o.userData.snapRanges||[])if(r.pieceId==='lamp'){
 const a=o.geometry.attributes.position.array;for(let i=0;i<r.count*3;i++)assert.equal(a[r.start*3+i],a[r.start*3+i%3]);
}});masking.restore();
console.log('  ok Lights masks actual generated lamp geometry');
"""

SEARCH_DRIVER = PRELUDE + r"""
// Model capture ordering for this keyboard contract without changing other rigs.
const addListener=Element.prototype.addEventListener,dispatch=Element.prototype.dispatchEvent;
Element.prototype.addEventListener=function(type,fn,options){
 addListener.call(this,type,fn,options);
 const entry=this._listeners[type]?.findLast(e=>e.fn===fn);
 if(entry)entry.capture=options===true || !!options?.capture;
};
Element.prototype.dispatchEvent=function(event){
 if(event.type!=='keydown')return dispatch.call(this,event);
 const ev=event.__shim?event:makeEvent(event.type,event),path=[];if(!ev.target)ev.target=this;
 ev.stopImmediatePropagation=()=>{ev._immediate=true;ev._stopped=true;};
 for(let n=this;n;n=n.parentElement)path.push(n);if(path.at(-1)===document)path.push(window);
 const invoke=(node,capture)=>{ev.currentTarget=node;for(const entry of [...(node._listeners[ev.type]||[])]){
  if(!!entry.capture!==capture)continue;
  if(entry.once)node.removeEventListener(ev.type,entry.fn);
  const result=entry.fn.call(node,ev);if(result?.then)ev._promises.push(result);if(ev._immediate)break;
 }};
 for(const node of path.slice(1).reverse()){invoke(node,true);if(ev._stopped)return !ev.defaultPrevented;}
 invoke(this,true);if(!ev._immediate)invoke(this,false);
 if(ev.bubbles)for(const node of path.slice(1)){if(ev._stopped)break;invoke(node,false);}
 return !ev.defaultPrevented;
};
globalThis.fetch=async()=>({ok:true,status:200,json:async()=>({revision:0,entries:{}}),text:async()=>JSON.stringify({materials:[]})});
const {sceneSearch, sceneRows, createSceneTree} = await import(file('static/twin/editor/scene_tree.js'));
const {createVisibility} = await import(file('static/twin/editor/visibility.js'));
const searchPlan = () => ({buildings:[{id:'b',name:'House',levels:[{id:'L',name:'Ground',elevation:0}],
 rooms:[{id:'r',name:'Kitchen',level:'L',walls:['w']}],walls:[{id:'w',level:'L'}],
 anchors:[{id:'a',name:'Anchor One',host:{floor:'r'}},{id:'lamp',name:'ReadingLamp',object_kind:'lamp',model:'m1',host:{floor:'r'}},
 {id:'device',device:'sensor',host:{floor:'r'}}],openings:[{id:'door',kind:'door',wall:'w'}],
 roofs:[{id:'roof',name:'Canopy',level:'L',support:{kind:'post'}}]}],
 light_fixtures:{'light.kitchen_left':[{id:'lf',name:'Porch-Light',building:'b',host:{floor:'r'}}]},
 effect_fixtures:[{id:'ef',building:'b',host:{floor:'r'}}],site:{}});
await test('search AND, word prefixes, synonyms, ancestors, entities, models and name ranges', () => {
 const rows=sceneRows(searchPlan()), ids=result=>rows.filter(r=>result.matches.has(r.key)).map(r=>r.id);
 const find=q=>ids(sceneSearch(rows,q,{modelName:id=>id==='m1'?'Brass Sconce':null}));
 assert.equal(sceneSearch(rows,' \t '),null);
 assert.deepEqual(find('KITCHEN anc'),['a','lamp','device']);
 assert.deepEqual(find('nch'),[]);
 assert.deepEqual(find('fixture'),['lamp','lf','ef']);
 assert.deepEqual(find('light'),['lamp','lf']);
 assert.deepEqual(find('kitchen_left'),['lf']);
 assert.deepEqual(find('scon'),['lamp']);assert.deepEqual(find('m1'),['lamp']);
 assert.deepEqual(find('device'),['device']);assert.deepEqual(find('door'),['door']);
 assert.deepEqual(find('awning'),['roof']);
 assert.deepEqual(find('lamp'),['lamp','lf']);
 const manual=(name,kind,piece={})=>({key:name,name,kind,piece});
 const special=[manual('Canopy','roof',{support:{kind:'post'}}),manual('Awning 2','roof'),
   ...['porch_post','porch_stair','terraces','hardscape','beds','edges','planting','yard_rooms','solar_zone'].map(k=>manual(k,k))];
 for(const [query,id] of [['awning','Canopy'],['awning','Awning 2'],['post','porch_post'],['stairs','porch_stair'],['pad','terraces'],
 ['path','hardscape'],['planting','beds'],['edge','edges'],['plant','planting'],['yard room','yard_rooms'],['solar','solar_zone']])
   assert.ok(sceneSearch(special,query).matches.has(id),query+' '+id);
 const name=manual('PorchLeft_light.door-step\u00b7Roof:West','item');
 for(const query of ['left','light','door','step','roof','west']) assert.ok(sceneSearch([name],query).matches.has(name.key),query);
 assert.deepEqual(sceneSearch([name],'por porch left').ranges.get(name.key),[[0,9]]);
 const result=sceneSearch(rows,'anc one'), a=rows.find(r=>r.id==='a');
 assert.deepEqual(result.ranges.get(a.key),[[0,3],[7,10]]);
 assert.deepEqual([...result.context], [a.parent.key,a.parent.parent.key,a.parent.parent.parent.key]);
});
function mountSearch(plan=searchPlan()) {
 const host=document.createElement('div'), input=document.createElement('input'), count=document.createElement('output'), all=document.createElement('button');
 input.type='search';host.clientHeight=120;document.body.append(input,count,all,host);
 const visibility=createVisibility({storage:null}), calls=[], events=[], framed=[];
 const tree=createSceneTree({host,getPlan:()=>plan,visibility,search:{input,count,selectAll:all},
  frame:row=>{events.push('frame');framed.push(row);},
  floors:{current:()=> 'b:L',hidden:()=>false},select:(r,options)=>{events.push('select');calls.push({r,options});tree.reveal(r.id,r.building);}});
 return {host,input,count,all,visibility,calls,events,framed,tree,plan,row:id=>host.querySelector(`[data-scene-id="${id}"]`),
  type(text){input.value=text;fire(input,'input');}};
}
await test('only search Enter frames once after selection, preserving input focus', async () => {
 const h=mountSearch();h.type('one');h.input.focus();
 await fire(h.input,'keydown',{key:'Enter'});
 assert.deepEqual(h.events,['select','frame']);assert.equal(h.calls[0].r.id,'a');assert.equal(h.framed[0],h.calls[0].r);assert.equal(document.activeElement,h.input);
 h.events.length=0;click(h.row('a').querySelector('[data-scene-select]'));
 assert.deepEqual(h.events,['select'],'click does not frame');
 h.events.length=0;await fire(h.row('a'),'keydown',{key:'ArrowDown'});click(h.all);
 assert.deepEqual(h.events,['select'],'arrow navigation and Select all do not frame');
 h.events.length=0;h.calls.length=0;h.type('no match');h.input.focus();await fire(h.input,'keydown',{key:'Enter'});
 assert.deepEqual(h.events,[]);assert.deepEqual(h.calls,[]);assert.equal(document.activeElement,h.input);h.tree.dispose();
});
await test('filtered tree restores expansion, marks labels, counts and handles selection and keys', async () => {
 const h=mountSearch(), {tree,input,host,count,all,visibility,calls,row}=h;
 assert.equal(row('a'),null);const original=host.querySelectorAll('[data-scene-id]').map(n=>[n.dataset.sceneId,n.getAttribute('aria-expanded')]);
 h.type('anc');assert.equal(tree.query(),'anc');assert.ok(row('a'));assert.equal(row('w'),null);
 assert.ok(row('r').hasAttribute('data-scene-context'));assert.equal(row('a').hasAttribute('data-scene-context'),false);
 assert.deepEqual(row('a').querySelectorAll('mark').map(n=>n.textContent),['Anc']);
 assert.equal(count.textContent,`3 of ${sceneRows(h.plan).filter(r=>r.kind!=='group').length}`);assert.equal(all.hidden,false);
 click(row('r').querySelector('[data-row-disclosure]'));assert.equal(row('a'),null);
 tree.search('one');assert.ok(row('a'),'query change resets search-only collapse');
 input.focus();fire(input,'keydown',{key:'Enter',ctrlKey:true,shiftKey:true});assert.equal(calls.at(-1).r.id,'a');assert.equal(calls.at(-1).options.mode,'replace');
 input.focus();fire(input,'keydown',{key:'ArrowDown'});assert.equal(document.activeElement.dataset.sceneId,'b');
 tree.search('anc');visibility.hide('a');visibility.lock('device');click(all);
 assert.deepEqual(calls.at(-1).options.refs.map(r=>r.pieceId),['lamp']);assert.equal(calls.at(-1).options.mode,'range');
 visibility.lock('lamp');assert.equal(all.hidden,true,'visibility changes update selectable count');
 visibility.unlock('lamp');assert.equal(all.hidden,false);
 input.focus();let escaped=0;const onEscape=e=>{if(e.key==='Escape')escaped++;};document.addEventListener('keydown',onEscape);
 assert.equal((await fire(input,'keydown',{key:'Escape'})).defaultPrevented,true);
 assert.equal(escaped,0);assert.equal(tree.query(),'');assert.equal(input.value,'');assert.equal(count.textContent,'');assert.equal(all.hidden,true);
 assert.deepEqual(host.querySelectorAll('[data-scene-id]').map(n=>[n.dataset.sceneId,n.getAttribute('aria-expanded')]),original);
 const emptyEscape=await fire(input,'keydown',{key:'Escape'});assert.notEqual(document.activeElement,input);assert.equal(escaped,0);assert.equal(emptyEscape.defaultPrevented,true);
 document.removeEventListener('keydown',onEscape);
 tree.search('one');h.plan.buildings[0].anchors.push({id:'new',name:'One more',host:{floor:'r'}});tree.refresh();
 assert.equal(tree.query(),'one');assert.equal(input.value,'one');assert.ok(row('new'));
 tree.search('nothing');assert.equal(count.textContent,'No matches');assert.equal(all.hidden,true);assert.equal(host.querySelectorAll('[data-scene-id]').length,0);
 tree.search('kitchen');row('a').focus();fire(row('a'),'keydown',{key:'ArrowDown'});assert.equal(document.activeElement.dataset.sceneId,'lamp');
 tree.dispose();h.type('anc');assert.equal(host.children.length,0,'disposed search listeners removed');
});
await test('Yard is context only and Enter picks its first matching piece', async () => {
 const empty=mountSearch({buildings:[],site:{}});empty.type('yard');
 assert.equal(empty.count.textContent,'No matches');assert.equal(empty.host.querySelectorAll('[data-scene-id]').length,0);empty.tree.dispose();
 const h=mountSearch({buildings:[],site:{furniture:[{id:'chair',name:'Chair'}]}});h.type('yard');
 assert.equal(h.count.textContent,'1 of 1');assert.ok(h.row('yard').hasAttribute('data-scene-context'));
 await fire(h.input,'keydown',{key:'Enter'});assert.equal(h.calls.at(-1).r.id,'chair');h.tree.dispose();
});
await test('scroll paint does not recompute search summary or scan all selectable matches', async () => {
 const plan={buildings:[],site:{furniture:Array.from({length:4999},(_,i)=>({id:'item'+i,name:'Alpha '+i}))}};
 const h=mountSearch(plan);h.type('a');
 let checks=0,writes=0;const original=h.visibility.isLocked;
 h.visibility.isLocked=(...args)=>{checks++;return original(...args);};
 let count=h.count.textContent;Object.defineProperty(h.count,'textContent',{get:()=>count,set:value=>{count=value;writes++;},configurable:true});
 const scroll=()=>{h.host.scrollTop=3600;h.host.dispatchEvent({type:'scroll',target:h.host});};
 for(let i=0;i<3;i++)scroll();checks=0;writes=0;
 const start=performance.now();scroll();const elapsed=performance.now()-start;
 console.log(`  TIMING 5000 rows, a, one synchronous scroll paint: ${elapsed.toFixed(3)} ms; locked checks=${checks}; summary writes=${writes}`);
 assert.equal(writes,0,'summary stays cached on scroll');assert.ok(checks<100,'only mounted rows need lock state on scroll');
 assert.equal(count,'4999 of 4999');h.tree.dispose();
});
await test('filtered leaves have no disclosure and reveal of an excluded row preserves scroll', async () => {
 const h=mountSearch({buildings:[{id:'b',name:'Alpha',levels:[{id:'L',name:'Beta',elevation:0}],walls:[{id:'w',level:'L'}]}],site:{}});
 h.type('alpha beta wall');assert.ok(h.row('w'));h.tree.search('alpha beta');
 h.tree.search('building');assert.equal(h.row('b').querySelector('[data-row-disclosure]'),null);
 h.row('b').focus();await fire(h.row('b'),'keydown',{key:'ArrowRight'});assert.equal(h.row('b').getAttribute('aria-expanded'),null);h.tree.dispose();
 const big=mountSearch({buildings:[],site:{furniture:Array.from({length:500},(_,i)=>({id:'p'+i,name:i===499?'Excluded':'Alpha '+i}))}});
 big.type('alpha');big.host.scrollTop=3600;big.tree.reveal('p499');assert.equal(big.host.scrollTop,3600);big.tree.dispose();
});
await test('excluded reveal preserves search-only collapse and active row', () => {
 const h=mountSearch();h.type('one');click(h.row('r').querySelector('[data-row-disclosure]'));
 assert.equal(h.row('r').getAttribute('aria-expanded'),'false');assert.equal(h.row('r').tabIndex,0);
 h.tree.reveal('w','b');
 assert.equal(h.row('r').getAttribute('aria-expanded'),'false','excluded selection must not open context');
 assert.equal(h.row('r').tabIndex,0,'excluded selection must not replace the active row');h.tree.dispose();
});
await test('query scrolls the sixth-row match into a 160px tree without moving field focus', () => {
 const h=mountSearch();h.host.clientHeight=160;
 // Browser geometry: the first match occupies the sixth 36px row slot.
 // The DOM shim has no layout, so supply rects relative to its own scroll.
 h.host.getBoundingClientRect=()=>({top:100,bottom:260,height:160});
 const append=h.host.append.bind(h.host);let outerReveals=0;
 h.host.append=(...nodes)=>{for(const n of nodes)if(n.dataset?.sceneId==='a'){
  n.getBoundingClientRect=()=>({top:100+5*36-h.host.scrollTop,bottom:100+6*36-h.host.scrollTop,height:36});
  n.scrollIntoView=()=>{outerReveals++;};
 }append(...nodes);};
 h.input.focus();h.type('one');
 const first=h.row('a').getBoundingClientRect(),viewport=h.host.getBoundingClientRect();
 assert.ok(first.top>=viewport.top && first.bottom<=viewport.bottom,'first match is fully inside tree viewport');
 assert.equal(h.host.scrollTop,56,'retain as much preceding context as fits');
 assert.ok(outerReveals>0,'also reveal the match through the dock pane');assert.equal(document.activeElement,h.input);
 h.type('');h.type('one');assert.equal(h.host.scrollTop,56,'repeat query changes also reveal matches');h.tree.dispose();
});
await test('large virtual tree filters to all matches and shift range uses filtered rows', () => {
 const plan={buildings:[{id:'b',levels:[{id:'L',elevation:0}],walls:Array.from({length:650},(_,i)=>({id:'w'+i,name:i%200===0?'Needle '+i:'Wall '+i,level:'L'}))}],site:{}};
 const h=mountSearch(plan);h.tree.reveal('w640');assert.ok(h.host.querySelectorAll('[data-scene-id]').length<100);
 h.type('needle');assert.equal(h.host.querySelectorAll('[data-scene-id]').length,6);assert.equal(h.count.textContent,'4 of 652');
 click(h.row('w0').querySelector('[data-scene-select]'));fire(h.row('w600').querySelector('[data-scene-select]'),'click',{shiftKey:true});
 assert.deepEqual(h.calls.at(-1).options.refs.map(r=>r.pieceId),['w0','w200','w400','w600']);
 h.tree.dispose();
});
await test('real scene tools Ctrl/Cmd+F shows Scene and selects search, except when typing; abort removes shortcut', async () => {
 document.body.replaceChildren();
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 const {createSceneTools}=await import(file('static/twin/editor/scene_tools.js'));
 const {createDock}=await import(file('static/twin/editor/dock.js'));
 const host=document.createElement('div');document.body.append(host);
 window.twinManifest={sconce:{kind:'lamp',name:'Brass Sconce'},console:{kind:'furniture',name:'Oak Console'}};
 const plan={buildings:[],site:{furniture:[{id:'lamp1',name:'Desk light',model:'sconce'},{id:'chair1',name:'Desk piece',model:'console'}]},materials:{}},
   view=await mountTwin(host,{plan,kit:{materials:{}},tier:'low',bake:false});
 while(!view.ready)await new Promise(r=>setTimeout(r,1));
 const life=new AbortController(), dock=createDock({host:document.getElementById('editor-dock')});
 const input=document.createElement('input');input.id='scene-search-input';input.type='search';const search=document.createElement('div');search.id='scene-search';search.append(input);document.body.append(search);
 let selections=0;input.select=()=>selections++;
 const tools=createSceneTools({view,dock,getPlan:()=>plan,getModel:()=>plan,getKit:()=>({materials:{}}),getSheets:()=>({}),
   op:async()=>{},edit:async()=>{},panel:{clearSelection(){},focusSelection(){},message(){}},canEdit:()=>true,
   visibility:createVisibility({storage:null}),signal:life.signal});
 const canvas=view.renderer3.domElement;dock.show('layers');canvas.focus();
 await test('Ctrl/Cmd+F ignores Shift and open dialogs', async()=>{
  for(const modifiers of [{ctrlKey:true,shiftKey:true},{metaKey:true,shiftKey:true}]){
   await fire(canvas,'keydown',{key:'f',...modifiers});assert.equal(document.activeElement,canvas);assert.equal(dock.current(),'layers');
  }
  const modal=document.createElement('div');modal.setAttribute('role','dialog');document.body.append(modal);
  try {await fire(canvas,'keydown',{key:'f',ctrlKey:true});assert.equal(document.activeElement,canvas);assert.equal(dock.current(),'layers');} finally {modal.remove();}
 });

 selections=0;canvas.focus();fire(canvas,'keydown',{key:'f',ctrlKey:true});assert.equal(document.activeElement,input);assert.equal(selections,1);assert.equal(dock.current(),'scene');
 fire(input,'keydown',{key:'f',ctrlKey:true});assert.equal(selections,1);
 for(const tag of ['input','textarea','select']) {const field=document.createElement(tag);document.body.append(field);field.focus();fire(field,'keydown',{key:'f',metaKey:true});assert.equal(document.activeElement,field);}
 const editable=document.createElement('div'), child=document.createElement('span');editable.setAttribute('contenteditable','');editable.append(child);document.body.append(editable);
 fire(child,'keydown',{key:'f',ctrlKey:true});assert.equal(selections,1);
 input.value='scon';fire(input,'input');assert.ok(document.querySelector('#scene-tree [data-scene-id="lamp1"]'));assert.equal(document.querySelector('#scene-tree [data-scene-id="chair1"]'),null);
 dock.show('library');dock.show('scene');assert.equal(input.value,'scon','dock tabs preserve search');
 input.value='oak';fire(input,'input');assert.ok(document.querySelector('#scene-tree [data-scene-id="chair1"]'));
 window.twinManifest.sconce.name='Copper Sconce';input.value='copper';fire(input,'input');assert.ok(document.querySelector('#scene-tree [data-scene-id="lamp1"]'),'manifest edits are read on demand');
 canvas.focus();fire(canvas,'keydown',{key:'F',metaKey:true});assert.equal(selections,2);
 life.abort();canvas.focus();fire(canvas,'keydown',{key:'f',ctrlKey:true});assert.equal(document.activeElement,canvas);assert.equal(selections,2);
 dock.dispose();
 await test('Ctrl/Cmd+F leaves the browser shortcut alone when search is absent', async()=>{
  const getById=document.getElementById.bind(document);document.getElementById=id=>id==='scene-search-input'?null:getById(id);
  const otherLife=new AbortController(),otherDock=createDock({host:getById('editor-dock')});
  try {
   createSceneTools({view,dock:otherDock,getPlan:()=>plan,getModel:()=>plan,getKit:()=>({materials:{}}),getSheets:()=>({}),op:async()=>{},edit:async()=>{},
    panel:{clearSelection(){},focusSelection(){},message(){}},canEdit:()=>true,visibility:createVisibility({storage:null}),signal:otherLife.signal});
   otherDock.show('layers');canvas.focus();const event=await fire(canvas,'keydown',{key:'f',ctrlKey:true});
   assert.equal(event.defaultPrevented,false);assert.equal(otherDock.current(),'layers');assert.equal(document.activeElement,canvas);
  } finally {otherLife.abort();otherDock.dispose();document.getElementById=getById;}
 });
 view.dispose();
});
await test('real scene tools preserve Split wall, device placement, fixtures and selection through search Escapes', async()=>{
 document.body.replaceChildren();
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 const {createSceneTools}=await import(file('static/twin/editor/scene_tools.js'));
 const {createDock}=await import(file('static/twin/editor/dock.js'));
 const host=document.createElement('div');host.className='editor-shell';document.body.append(host);
 const plan={buildings:[{id:'b',position:[0,0],levels:[{id:'L',elevation:0,ceiling:8}],walls:[{id:'w',from:[0,0],to:[10,0],level:'L',height:8,thickness:.5}],rooms:[],openings:[],items:[],anchors:[],roof:{sections:[]}}],site:{},materials:{}};
 const view=await mountTwin(host,{plan,kit:{materials:{}},tier:'low',bake:false});while(!view.ready)await new Promise(r=>setTimeout(r,1));
 const life=new AbortController(),dock=createDock({host:document.getElementById('editor-dock')});
 const input=document.createElement('input'),search=document.createElement('div');input.id='scene-search-input';input.type='search';search.id='scene-search';const all=document.createElement('button');all.id='scene-search-all';search.append(input,all);document.body.append(search);
 const tools=createSceneTools({view,dock,getPlan:()=>plan,getModel:()=>plan,getKit:()=>({materials:{}}),getSheets:()=>({}),op:async()=>{},edit:async()=>{},
 api:{request:async()=>({available:false}),report:error=>{throw error;}},
 panel:{clearSelection(){},focusSelection(){},message(){}},canEdit:()=>true,visibility:createVisibility({storage:null}),signal:life.signal});
 try {
  tools.select({id:'w',kind:'wall',building:'b',level:'L'});await tick();
  const split=document.getElementById('piece-card').querySelectorAll('button').find(b=>b.textContent==='Split wall');assert.ok(split);await click(split);
  const canvas=view.renderer3.domElement,status=document.getElementById('editor-status'),armed=status.textContent;
  assert.match(armed,/split/);input.value='wall';await fire(input,'input');input.focus();
  const first=await fire(input,'keydown',{key:'Escape'});assert.equal(input.value,'');assert.equal(status.textContent,armed);assert.equal(tools.selected().pieceId,'w');assert.equal(document.activeElement,input);assert.equal(first.defaultPrevented,true);
  const second=await fire(input,'keydown',{key:'Escape'});assert.equal(document.activeElement,canvas);assert.equal(status.textContent,armed);assert.equal(tools.selected().pieceId,'w');assert.equal(second.defaultPrevented,true);await test('focus return adds only a programmatic canvas tab stop',()=>assert.equal(canvas.getAttribute('tabindex'),'-1','canvas is programmatically focusable without a new tab stop'));
  await fire(canvas,'keydown',{key:'Escape'});assert.notEqual(status.textContent,armed);assert.equal(tools.selected().pieceId,'w');
  await fire(canvas,'keydown',{key:'Escape'});assert.notEqual(tools.selected()?.pieceId,'w');
  await test('Select all keeps armed-tool Escape and Numpad shortcuts',async()=>{
   tools.select({id:'w',kind:'wall',building:'b',level:'L'});await tick();
   await click(document.getElementById('piece-card').querySelectorAll('button').find(b=>b.textContent==='Split wall'));
   input.value='wall';await fire(input,'input');await click(all);
   // Range selection uses the existing tool reset. Re-arm, then return to the button.
   await click(document.getElementById('piece-card').querySelectorAll('button').find(b=>b.textContent==='Split wall'));all.focus();
   assert.match(status.textContent,/split/);await fire(all,'keydown',{key:'Escape'});
   assert.doesNotMatch(status.textContent,/split/,'Escape on Select all cancels Split wall');
   await fire(all,'keydown',{key:'7',code:'Numpad7'});assert.equal(view.orthoName(),'top');
   view.setPerspective();
  });
  await test('focus return preserves an existing canvas tabindex',async()=>{
   canvas.setAttribute('tabindex','3');input.value='';await fire(input,'input');input.focus();await fire(input,'keydown',{key:'Escape'});
   assert.equal(canvas.getAttribute('tabindex'),'3');canvas.removeAttribute('tabindex');
  });

  const {createDevicePlacement}=await import(file('static/twin/editor/device_placement.js'));
  const placement=createDevicePlacement({view,tools,library:{ground:()=>[0,0],surfaceAt:()=>null,ceilingAt:()=>null},getPlan:()=>plan,op:async()=>{},canEdit:()=>true,signal:life.signal,prepare(){},dock});
  tools.select({id:'w',kind:'wall',building:'b',level:'L'});
  placement.arm({device_id:'demo-device',name:'Demo device',entities:[]},'wall');
  input.value='wall';await fire(input,'input');input.focus();await fire(input,'keydown',{key:'Escape'});
  assert.equal(input.value,'');assert.equal(document.getElementById('device-tools').hidden,false);assert.equal(tools.selected().pieceId,'w');
  await fire(input,'keydown',{key:'Escape'});assert.equal(document.activeElement,canvas);assert.equal(document.getElementById('device-tools').hidden,false);
  await fire(canvas,'keydown',{key:'Escape'});assert.equal(document.getElementById('device-tools').hidden,true);assert.equal(tools.selected().pieceId,'w');
  const fixture=placement.fixtureHandles;fixture.add('light.demo','point');assert.equal(fixture.active(),true);
  input.value='wall';await fire(input,'input');input.focus();await fire(input,'keydown',{key:'Escape'});
  assert.equal(input.value,'');assert.equal(fixture.active(),true);assert.equal(tools.selected().pieceId,'w');
  await fire(input,'keydown',{key:'Escape'});assert.equal(document.activeElement,canvas);assert.equal(fixture.active(),true);
  await fire(canvas,'keydown',{key:'Escape'});assert.equal(fixture.active(),false);assert.equal(tools.selected().pieceId,'w');
  await test('search Enter frames real structural and delegated fixture selections synchronously',async()=>{
   const THREE=await import('three'),nativeFrame=view.frameSelection;let frames=0;
   view.frameSelection=(fallback)=>{frames++;return nativeFrame.call(view,fallback);};
   try {
    tools.select(null);input.value='wall';await fire(input,'input');input.focus();await fire(input,'keydown',{key:'Enter'});
    const wall=view.selectionWorldBounds().find(r=>r.pieceId==='w');assert.ok(wall);
    assert.ok(view.controls.target.distanceTo(wall.box.getCenter(new THREE.Vector3()))<1e-7);assert.equal(frames,1);assert.equal(document.activeElement,input);
    plan.light_fixtures={'light.demo':[{id:'frame-fixture',name:'Frame fixture',shape:'point',ref:'absolute',at:[10,10,6]}]};
    placement.refresh();view.refreshSelection();
    tools.delegate({cancel:placement.cancel,selectTree:placement.selectScene,selectPick:placement.selectFixturePick,visibilitySelection:fixture.visibilitySelection});
    await test('tree fixture click keeps one gizmo and its card through edit and link refresh',async()=>{
     tools.refresh();input.value='frame fixture';await fire(input,'input');
     await click(document.getElementById('scene-tree').querySelector('[data-scene-id="frame-fixture"] [data-scene-select]'));
     tools.setTool('move');fixture.handles();tools.gizmo.draw();
     const card=document.getElementById('piece-card');assert.equal(card.hidden,false);assert.ok(card.dataset.fixtureCard);
     tools.refreshCard();await tools.refreshLink();
     const gizmoRoots=view.scene.children.filter(o=>o.name==='editor-gizmo3d');
     const visibleMoveMeshes=[];
     tools.gizmo.root?.traverse(o=>{if(o.isMesh&&o.visible&&o.material?.visible!==false)visibleMoveMeshes.push(o);});
     assert.equal(card.hidden,false);assert.ok(card.querySelector('[data-fixture-id="frame-fixture"]'));
     assert.equal(gizmoRoots.length,1,'one attached scene gizmo root');
     assert.equal(gizmoRoots[0],tools.gizmo.root,'attached root matches scene gizmo');
     assert.equal(visibleMoveMeshes.length,7,'seven visible Move meshes in perspective');
     assert.deepEqual(tools.selectionStore.members(),[],'delegate owns fixture selection');
     tools.setTool('select');
    });
    tools.refresh();input.value='frame fixture';await fire(input,'input');input.focus();await fire(input,'keydown',{key:'Enter'});
    const light=view.selectionWorldBounds().find(r=>r.pieceId==='frame-fixture');assert.ok(light);
    assert.equal(fixture.visibilitySelection().id,'frame-fixture');
    assert.ok(view.controls.target.distanceTo(light.box.getCenter(new THREE.Vector3()))<1e-7,'matched row frames without shared selection');
    assert.deepEqual(tools.selectionStore.members(),[],'Enter preserves delegate selection lifecycle');
    assert.equal(frames,2);assert.equal(document.activeElement,input);
   } finally {view.frameSelection=nativeFrame;}
  });
  await test('tree terrace card stays closed through tools refresh',async()=>{
   const {createTerrainTools}=await import(file('static/twin/editor/terrain_tools.js'));
   plan.site.terraces=[{id:'tree-pad',name:'Tree pad',polygon:[[0,0],[10,0],[10,10],[0,10]],height:1,blend:2}];
   await view.rebuild(plan);
   const terrain=createTerrainTools({view,tools,getPlan:()=>plan,op:async()=>{},canEdit:()=>true,signal:life.signal,dock});
   tools.delegate({cancel(){terrain.cancel();placement.cancel();},selectTree:placement.selectScene,
    selectPick:hit=>hit.kind==='terraces'?(terrain.choose('terraces',hit.id),true):placement.selectFixturePick(hit),
    visibilitySelection:()=>terrain.visibilitySelection()||fixture.visibilitySelection(),selectionChanged:terrain.selectionChanged});
   for(const close of ['Close','Escape']) {
    tools.refresh();input.value='tree pad';await fire(input,'input');
    await click(document.getElementById('scene-tree').querySelector('[data-scene-id="tree-pad"] [data-scene-select]'));
    const card=document.getElementById('terrain-card');assert.equal(card.hidden,false);
    if(close==='Close')await click(card.querySelectorAll('button').find(b=>b.textContent==='Close'));
    else {canvas.focus();await fire(canvas,'keydown',{key:'Escape'});}
    assert.equal(card.hidden,true);tools.refresh();assert.equal(card.hidden,true,`${close} survives refresh`);
    assert.deepEqual(tools.selectionStore.members(),[]);
   }
  });
  await test('Enter resolves effect, terrace and hosted device rows without shared selection',async()=>{
   const THREE=await import('three');
   plan.effect_fixtures=[{id:'frame-effect',name:'Frame effect',type:'fire',shape:'point',ref:'absolute',at:[20,20,2]}];
   plan.buildings[0].devices=[{id:'frame-device',name:'Frame device',device:'demo-device',host:{wall:'w',side:'left',at:2,z:4}}];
   await view.rebuild(plan);placement.refresh();
   // The shared DOM harness stubs yard generation. Supply a pad mesh carrying
   // the production retaining-wall owner shape; bounds resolution stays real.
   const pad=new THREE.Mesh(new THREE.BoxGeometry(3,1,3),new THREE.MeshBasicMaterial());
   pad.userData={kind:'retaining_wall',pieceId:'tree-pad'};view.groups.site.add(pad);
   view.refreshSelection();tools.refresh();
   for(const [query,id,boundsId] of [['frame effect','frame-effect','frame-effect'],['tree pad','tree-pad','tree-pad'],['frame device','frame-device','w']]) {
    input.value=query;await fire(input,'input');input.focus();await fire(input,'keydown',{key:'Enter'});
    const row=view.selectionWorldBounds().find(r=>r.pieceId===boundsId);assert.ok(row,`rendered bounds for ${id}`);
    assert.ok(view.controls.target.distanceTo(row.box.getCenter(new THREE.Vector3()))<1e-7,`${id} frames its rendered bounds or host`);
    assert.deepEqual(tools.selectionStore.members(),[],id);
   }
  });
 } finally {life.abort();dock.dispose();view.dispose();}
});
finish();
"""

if __name__ == '__main__':
    # Same schema-2 push/assemble/flatten boundary used by H.seed / M._prepare.
    # Select scratch storage before importing any service; never use app data.
    with tempfile.TemporaryDirectory(prefix='chauffeur_scene_tree_', ignore_cleanup_errors=True) as scratch:
        os.environ['CHAUFFEUR_DATA_DIR'] = scratch
        from services import twin_store
        twin_store.push_round(json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8')), 'build')
        code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'household': twin_store.current()})
    print(out)
    search_code, search_out = run_node(SEARCH_DRIVER, {'root': ROOT.as_posix()})
    print(search_out)
    sys.exit(code or search_code)
