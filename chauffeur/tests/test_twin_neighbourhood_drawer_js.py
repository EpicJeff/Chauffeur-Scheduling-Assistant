"""Scenery map controls execute their real load, refresh, shift and auth paths."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const {mountNeighbourhoodDrawer}=await import(file('static/twin/neighbourhood/drawer.js'));
const kits=new Map(['ranch','colonial','bungalow'].map(id=>[id,{id,name:id[0].toUpperCase()+id.slice(1),source:{era:'1900-2000'}}]));
const node=id=>document.getElementById('twin-neighbourhood-'+id);
const calls=[],view={reloadNeighbourhood:async()=>calls.push('reload')};
let reply={status:'ready',fetched_at:'2026-12-11T00:00:00Z',missing:['elevation','land_cover','footprints'],frame:{shift_ft:[2,-3]}},http=200;
const api=async(path,init)=>{calls.push([path,init]);return {status:http,ok:http===200,json:async()=>reply};};
const drawer=mountNeighbourhoodDrawer(view,{api,kitsLoader:async()=>({kits,problems:[]})});
await drawer.reload();assert.match(node('status').textContent,/Ready/);assert.equal(node('x').value,'2');assert.equal(node('y').value,'-3');
assert.equal(node('missing').textContent,'No elevation · No land cover · No building footprints');
node('x').value='15';node('y').value='-20';click(node('save'));await new Promise(r=>setTimeout(r,0));
assert.deepEqual(JSON.parse(calls.find(c=>Array.isArray(c)&&c[0].endsWith('/shift'))[1].body),{shift_ft:[15,-20]});assert.equal(calls.includes('reload'),false,'revision watcher owns the map reload');
assert.equal(calls.length,2,'shift save performs no redundant GET');
click(node('reset'));await new Promise(r=>setTimeout(r,0));assert.deepEqual(JSON.parse(calls.filter(c=>Array.isArray(c)&&c[0].endsWith('/shift')).at(-1)[1].body),{shift_ft:[0,0]});
reply={...reply,refresh:{running:true,error:null,at:null}};await drawer.reload();assert.equal(node('status').textContent,'Fetching…');assert.equal(node('x').value,'2');assert.equal(node('refresh').disabled,true);
reply={...reply,refresh:{running:false,error:'Offline.',at:'2026-12-11T01:00:00Z'}};await drawer.reload();assert.equal(node('status').textContent,'Refresh failed: Offline.');assert.equal(node('x').value,'2');assert.equal(node('save').disabled,false);
const keptMissing=node('missing').textContent;
reply={status:'fetching'};await click(node('refresh'));
assert.equal(node('status').textContent,'Fetching\u2026');assert.equal(node('x').value,'2');assert.equal(node('y').value,'-3');
assert.equal(node('missing').textContent,keptMissing,'refresh acknowledgement keeps map metadata');assert.equal(node('refresh').disabled,true);
reply={status:'ready',frame:{shift_ft:[2,-3]},missing:[]};await drawer.reload();assert.equal(node('save').disabled,false,'kept map remains available after refresh');
http=422;reply={detail:'Each shift must be between -200 and 200 feet.'};click(node('save'));await new Promise(r=>setTimeout(r,0));assert.match(node('message').textContent,/between -200 and 200/);
// Exercise the real inline editor, using invented metadata and a deferred PUT.
http=200;reply={status:'ready',missing:[]};await drawer.reload();
const mix=[{kit:'colonial',weight:.3},{kit:'ranch',weight:.7}],readMix=[{kit:'bungalow',weight:1}];
drawer.applyStyle({profile:{style:'Ranch',source:'vision'},mix,mix_source:'hand',read_mix:readMix});
// Twin revisions fetch style only when the parent settings section is visible.
const settingsShell=document.createElement('div');settingsShell.setAttribute('data-settings-for','twin');
document.body.append(settingsShell);settingsShell.append(node('settings'));settingsShell.hidden=true;
node('settings').getClientRects=()=>[{width:400,height:600}];
reply={profile:{style:'Ranch',source:'vision'},mix,mix_source:'hand',read_mix:readMix};
const styleGets=()=>calls.filter(c=>Array.isArray(c)&&c[0].endsWith('/style')).length;
const closedGets=styleGets();fire(document,'chf-twin-update');await new Promise(r=>setTimeout(r,0));
assert.equal(styleGets(),closedGets,'closed drawer skips style GET');
settingsShell.hidden=false;settingsShell.setAttribute('data-open','true');
fire(document,'chf-twin-update');await new Promise(r=>setTimeout(r,0));
assert.equal(styleGets(),closedGets+1,'open parent drawer gets style once');
const originalText=Object.getOwnPropertyDescriptor(Element.prototype,'textContent');let textWrites=0;
for(const id of ['mix-summary','mix-suggestion','style'])Object.defineProperty(node(id),'textContent',{
 get(){return originalText.get.call(this);},set(value){textWrites++;originalText.set.call(this,value);},configurable:true});
drawer.applyStyle(reply);drawer.applyStyle(reply);assert.equal(textWrites,0,'unchanged live text is not rewritten');
click(node('mix-edit'));await new Promise(r=>setTimeout(r,0));
assert.equal(node('mix-summary').textContent,'Ranch 70% \u00b7 Colonial 30% (your mix)');
assert.equal(node('mix-rows').children.length,2);assert.match(node('mix-rows').textContent,/1900-2000/);
assert.equal(node('mix-rows').children[0].querySelector('span').textContent,'Colonial (1900-2000) \u00b7 No houses yet, borrows from other styles');
assert.equal(node('mix-add').children[1].textContent,'Bungalow \u00b7 No houses yet, borrows from other styles');
const image=node('mix-rows').querySelector('img');assert.match(image.src,/kits\/thumbs\/colonial.webp$/);fire(image,'error');assert.equal(image.hidden,true);
const percent=node('mix-rows').querySelector('input');assert.equal(percent.type,'number');assert.equal(percent.min,'1');assert.equal(percent.max,'100');assert.equal(percent.step,'1');
percent.value='25';fire(percent,'input');
node('mix-add').value='bungalow';fire(node('mix-add'),'change');assert.equal(node('mix-rows').children.length,3);
assert.equal(node('mix-add').children.length,1,'selected styles excluded');
click(node('mix-rows').children[2].querySelector('button'));assert.equal(node('mix-rows').children.length,2);
click(node('mix-cancel'));assert.equal(node('mix-editor').hidden,true);
await click(node('mix-edit'));assert.equal(node('mix-rows').querySelector('input').value,'30','cancel discards changes');
node('mix-rows').querySelector('input').value='45';fire(node('mix-rows').querySelector('input'),'input');
reply={profile:{style:'Ranch',source:'vision'},mix,mix_source:'hand',read_mix:readMix};
click(node('mix-save'));assert.equal(node('mix-save').disabled,true);assert.equal(node('mix-cancel').disabled,true);assert.equal(node('mix-rows').querySelector('input').disabled,true);
await new Promise(r=>setTimeout(r,0));
assert.deepEqual(JSON.parse(calls.filter(c=>Array.isArray(c)&&c[0].endsWith('/style/mix')).at(-1)[1].body),{mix:[{kit:'colonial',weight:45},{kit:'ranch',weight:70}]});
assert.equal(node('mix-editor').hidden,true);assert.match(node('mix-suggestion').textContent,/The style read suggests: Bungalow 100%/);
await click(node('mix-edit'));const invalid=node('mix-rows').querySelector('input');invalid.value='0';fire(invalid,'input');
const invalidBefore=calls.length;await click(node('mix-save'));assert.equal(calls.length,invalidBefore);assert.match(node('message').textContent,/between 1 and 100/);click(node('mix-cancel'));
drawer.setStyleBusy(true);assert.equal(node('mix-edit').disabled,true);assert.equal(node('mix-use').disabled,true);drawer.setStyleBusy(false);
click(node('mix-use'));await new Promise(r=>setTimeout(r,0));
assert.deepEqual(JSON.parse(calls.filter(c=>Array.isArray(c)&&c[0].endsWith('/style/mix')).at(-1)[1].body),{mix:null});
http=409;reply={detail:'Already fetching'};click(node('refresh'));await new Promise(r=>setTimeout(r,0));assert.equal(node('message').textContent,'Already fetching');assert.equal(node('refresh').disabled,true);assert.equal(node('status').textContent,'Fetching\u2026');
http=200;reply={status:'none',reason:'No map key.'};await drawer.reload();assert.equal(node('status').textContent,'No map: No map key.');assert.equal(node('save').disabled,true);assert.equal(node('refresh').disabled,false);
reply={status:'unavailable',reason:'Offline.'};await drawer.reload();assert.equal(node('status').textContent,'Failed: Offline.');
reply={status:'fetching'};click(node('refresh'));await new Promise(r=>setTimeout(r,0));assert.equal(node('refresh').disabled,true);
http=403;await drawer.reload();assert.equal(node('actions').hidden,true);const before=calls.length;click(node('refresh'));click(node('reset'));assert.equal(calls.length,before);
drawer.stop();await drawer.reload();assert.equal(calls.length,before);
const get=document.getElementById.bind(document);document.getElementById=id=>id==='twin-neighbourhood-settings'?null:get(id);
let wallLoads=0;const wall=mountNeighbourhoodDrawer(view,{api,kitsLoader:async()=>{wallLoads++;return {kits};}});await wall.reload();
wall.applyStyle({mix,mix_source:'hand',read_mix:readMix});await click(node('mix-edit'));await click(node('mix-use'));
assert.equal(wallLoads,0);assert.equal(calls.length,before);wall.stop();
document.getElementById=get;globalThis.location={search:'?draft=1'};http=200;reply={status:'ready',missing:[]};
const preview=mountNeighbourhoodDrawer(view,{api,kitsLoader:async()=>({kits})});await preview.reload();
assert.ok(calls.at(-1)[0].endsWith('?draft=1'));preview.applyStyle({mix,mix_source:'hand',read_mix:readMix});await click(node('mix-use'));
assert.ok(calls.at(-1)[0].endsWith('/style/mix?draft=1'));preview.stop();
const {loadKits}=await import(file('static/twin/neighbourhood/kits.js'));
for(const partial of [true,false]){
 node('mix-editor').hidden=true;
 const limited=mountNeighbourhoodDrawer(view,{api,kitsLoader:async()=>{
   if(!partial)throw Error('Styles unavailable.');
   return {kits:new Map([['bungalow',kits.get('bungalow')]]),problems:['ranch missing']};
 }});
 limited.applyStyle({profile:{style:'Bungalow',source:'vision'},mix:readMix,read_mix:readMix});
 await click(node('mix-edit'));await new Promise(r=>setTimeout(r,0));
 assert.equal(node('mix-editor').hidden,!partial);
 assert.match(node('message').textContent,partial?/Some neighbourhood styles/:/Styles unavailable/);
 if(partial){assert.equal(node('mix-rows').children.length,1);assert.match(node('mix-rows').textContent,/Bungalow/);}
 limited.stop();
}
const kitIds=JSON.parse(readFileSync(new URL(file('static/twin/neighbourhood/kits/index.json')),'utf8')).kits;
assert.deepEqual(kitIds.filter(id=>!JSON.parse(readFileSync(new URL(file('static/twin/neighbourhood/kits/'+id+'.json')),'utf8')).templates?.length).sort(),['georgian_brick','minimal_traditional','pueblo','spanish_revival']);
const kitCount=kitIds.length,templateCount=kitIds.reduce((n,id)=>n+(JSON.parse(readFileSync(new URL(file('static/twin/neighbourhood/kits/'+id+'.json')),'utf8')).templates?.length||0),0);
const previousFetch=globalThis.fetch;let kitGets=0,copyGets=0;
globalThis.fetch=async url=>{if(String(url).endsWith('/api/house/twin/street-houses')){copyGets++;return {ok:true,json:async()=>({copies:[]})};}kitGets++;return {ok:true,json:async()=>JSON.parse(readFileSync(url,'utf8'))};};
try{
 const [a,b]=await Promise.all([loadKits(),loadKits()]);assert.equal(a,b);assert.equal(a.kits.size,kitCount);
 assert.equal([...a.templates.values()].reduce((n,ts)=>n+ts.length,0),templateCount);
 await loadKits();assert.equal(kitGets,kitCount+templateCount+1,'view and drawer share one index and catalogue load');
 assert.equal(copyGets,1,'the saved houses are read once');
}finally{globalThis.fetch=previousFetch;}
const {woodsShares,woodsText}=await import(file('static/twin/neighbourhood/drawer.js'));
assert.equal(Object.values(woodsShares({oak:1,ash:1,aspen:1,pine:1,brush:2})).reduce((a,b)=>a+b),100);
assert.equal(woodsText(null,null),'Woods: Automatic');
http=200;reply={status:'ready',woods_mix:{oak:50,ash:20,aspen:10,pine:10,brush:10}};
const wd=mountNeighbourhoodDrawer(view,{api});await wd.reload();
assert.match(node('woods-summary').textContent,/your mix/);
const countStyle=()=>calls.filter(c=>Array.isArray(c)&&c[0].includes('/style')).length;
const priorStyle=countStyle();reply={...reply,woods_mix:{oak:10,ash:20,aspen:30,pine:40,brush:0}};
fire(document,'chf-twin-update');await new Promise(r=>setTimeout(r,0));
assert.equal(countStyle(),priorStyle,'woods-only notice never reads style');
reply={...reply,woods_mix:{oak:50,ash:20,aspen:10,pine:10,brush:10}};await wd.reload();
click(node('woods-edit'));assert.equal(node('woods-oak').value,'50');
click(node('woods-cancel'));assert.equal(node('woods-editor').hidden,true);
click(node('woods-edit'));node('woods-oak').value='60';click(node('woods-save'));
assert.equal(node('woods-save').disabled,true);await new Promise(r=>setTimeout(r,0));
assert.equal(JSON.parse(calls.at(-1)[1].body).mix.oak,60);
http=422;reply={detail:'Choose whole shares.'};click(node('woods-edit'));click(node('woods-save'));await new Promise(r=>setTimeout(r,0));
assert.match(node('message').textContent,/whole shares/);
http=200;reply={woods_mix:null};click(node('woods-automatic'));await new Promise(r=>setTimeout(r,0));
assert.equal(JSON.parse(calls.at(-1)[1].body).mix,null);
// A visible revision can change both domains; a failed read still refreshes style.
reply={woods_mix:{oak:100,ash:0,aspen:0,pine:0,brush:0},mix:[{kit:'ranch',weight:1}],mix_source:'hand'};
const bothBefore=countStyle();fire(document,'chf-twin-update');await new Promise(r=>setTimeout(r,0));assert.equal(countStyle(),bothBefore+1,'both changed reads style');
http=500;reply={detail:'read failed'};const failedBefore=countStyle();fire(document,'chf-twin-update');await new Promise(r=>setTimeout(r,0));assert.equal(countStyle(),failedBefore+1,'failed map read falls back to style');
wd.stop();
// A read begun before a save cannot overwrite either the saved mix or its notice key.
let resolveRead;const oldWoods={oak:100,ash:0,aspen:0,pine:0,brush:0},savedWoods={oak:0,ash:0,aspen:0,pine:100,brush:0};
view.neighbourhood={data:{woods_mix:oldWoods},woodsMix:oldWoods,woodsMixHand:oldWoods};
const racing=mountNeighbourhoodDrawer(view,{api:async(path,init)=>{
 if(init)return {status:200,ok:true,json:async()=>({woods_mix:savedWoods})};
 return new Promise(resolve=>resolveRead=()=>resolve({status:200,ok:true,json:async()=>({woods_mix:oldWoods})}));
}});
fire(document,'chf-twin-update');click(node('woods-edit'));click(node('woods-save'));await new Promise(r=>setTimeout(r,0));
assert.match(node('woods-summary').textContent,/pine 100%/);
fire(document,'twinneighbourhoodchange');assert.match(node('woods-summary').textContent,/pine 100%/,'old mounted near arrival cannot undo save');
resolveRead();await new Promise(r=>setTimeout(r,0));assert.match(node('woods-summary').textContent,/pine 100%/,'old notice cannot undo save');view.neighbourhood.data.woods_mix=savedWoods;view.neighbourhood.woodsMixHand=savedWoods;fire(document,'twinneighbourhoodchange');assert.match(node('woods-summary').textContent,/pine 100%/,'new mounted data adopted');racing.stop();
// A newer notice wins over an earlier map response.
const pending=[];const ordered=mountNeighbourhoodDrawer(view,{api:async()=>new Promise(resolve=>{pending.push(data=>resolve({status:200,ok:true,json:async()=>data}));})});
fire(document,'chf-twin-update');fire(document,'chf-twin-update');
pending[1]({woods_mix:savedWoods});await new Promise(r=>setTimeout(r,0));pending[0]({woods_mix:oldWoods});await new Promise(r=>setTimeout(r,0));
assert.match(node('woods-summary').textContent,/pine 100%/,'newer notice wins');ordered.stop();
http=200;reply={woods_mix:null};const authWoods=mountNeighbourhoodDrawer(view,{api});
http=403;click(node('woods-edit'));click(node('woods-save'));await new Promise(r=>setTimeout(r,0));assert.equal(node('woods-save').disabled,true);authWoods.stop();
const turn=()=>new Promise(r=>setTimeout(r,0));
const shell=document.createElement('div');shell.setAttribute('data-settings-for','twin');shell.setAttribute('data-open','true');document.body.append(shell);shell.append(node('settings'));
node('settings').getClientRects=()=>[{width:400,height:600}];
const W=k=>({oak:0,ash:0,aspen:0,pine:0,brush:0,[k]:100});
for(const outcome of ['save succeeds','save fails']){
 const server={status:'ready',missing:[],woods_mix:W('oak'),mix:[{kit:'ranch',weight:1}],mix_source:'hand',read_mix:[{kit:'ranch',weight:1}]};let release;
 const view={neighbourhood:null};
 const d=mountNeighbourhoodDrawer(view,{kitsLoader:async()=>({kits,problems:[]}),api:async(path,init)=>{
  if(init){await new Promise(r=>release=r);return outcome==='save fails'?{status:422,ok:false,json:async()=>({detail:'no'})}:{status:200,ok:true,json:async()=>({woods_mix:server.woods_mix})};}
  return {status:200,ok:true,json:async()=>structuredClone(server)};}});
 await d.reload();d.applyStyle(structuredClone(server));await turn();
 click(node('woods-edit'));click(node('woods-save'));await turn();
 // Someone else changes the style while this save is in flight.
 server.mix=[{kit:'colonial',weight:1}];if(outcome==='save fails')server.woods_mix=W('pine');
 fire(document,'chf-twin-update');await turn();await turn();release();for(let i=0;i<5;i++)await turn();
 assert.match(node('mix-summary').textContent,/Colonial/);if(outcome==='save fails')assert.match(node('woods-summary').textContent,/pine 100%/);
 d.stop();
}

// A style read overtakes the notice; its discarded map answer gets one fresh read.
{
 const reads=[],view={neighbourhood:null};let gets=0;
 const d=mountNeighbourhoodDrawer(view,{kitsLoader:async()=>({kits,problems:[]}),api:async path=>{
  gets++;return new Promise(resolve=>reads.push({path,answer:data=>resolve({status:200,ok:true,json:async()=>data})}));
 }});
 fire(document,'chf-twin-update');fire(window,'chf-settings-opened',{detail:{tab:'twin'}});
 assert.equal(reads.length,3);
 reads[0].answer({woods_mix:W('oak')});await turn();assert.doesNotMatch(node('woods-summary').textContent,/oak 100%/);
 reads[1].answer({status:'ready',missing:[],woods_mix:W('pine')});reads[2].answer({mix:[{kit:'colonial',weight:1}],mix_source:'hand'});
 await turn();assert.equal(reads.length,4,'one replay after overtaking reads end');
 reads[3].answer({woods_mix:W('pine'),mix:[{kit:'colonial',weight:1}],mix_source:'hand'});await turn();
 assert.match(node('woods-summary').textContent,/pine 100%/);assert.equal(reads.filter(r=>!r.path.includes('/style')).length,3,'one extra notice read');assert.equal(gets,5);reads[4].answer({mix:[{kit:'colonial',weight:1}],mix_source:'hand'});await turn();d.stop();
}


// Closing while a domain read overtakes a notice never starts a replay.
{
 const reads=[],d=mountNeighbourhoodDrawer({neighbourhood:null},{kitsLoader:async()=>({kits,problems:[]}),api:async path=>new Promise(resolve=>reads.push({path,answer:data=>resolve({ok:true,status:200,json:async()=>data})}))});
 fire(document,'chf-twin-update');fire(window,'chf-settings-opened',{detail:{tab:'twin'}});assert.equal(reads.length,3);
 shell.removeAttribute('data-open');reads[0].answer({woods_mix:W('oak')});reads[1].answer({status:'ready',missing:[]});reads[2].answer({mix:[]});for(let i=0;i<4;i++)await turn();assert.equal(reads.length,3,'closed drawer makes no replay read');d.stop();shell.setAttribute('data-open','true');
}
// Ten overlapping notices cost ten map reads and one style read, with no replay.
{
 const pending=[],d=mountNeighbourhoodDrawer({neighbourhood:null},{api:async path=>new Promise(resolve=>pending.push({path,answer:data=>resolve({ok:true,status:200,json:async()=>data})}))});
 for(let i=0;i<10;i++)fire(document,'chf-twin-update');assert.equal(pending.length,10);
 pending[9].answer({woods_mix:W('pine'),mix:[{kit:'ranch',weight:1}],mix_source:'hand'});await turn();assert.equal(pending.length,11);
 for(let i=0;i<9;i++)pending[i].answer({woods_mix:W('oak')});pending[10].answer({mix:[]});for(let i=0;i<4;i++)await turn();assert.equal(pending.length,11,'newer notice already covers older answers');d.stop();
}
// A replay overtaken by a second save remains pending once more.
{
 const gets=[],puts=[],server={status:'ready',missing:[],woods_mix:W('pine')};
 const d=mountNeighbourhoodDrawer({neighbourhood:null},{api:async(path,init)=>new Promise(resolve=>(init?puts:gets).push(data=>resolve({ok:true,status:200,json:async()=>data}))) });
 fire(document,'chf-twin-update');click(node('woods-edit'));click(node('woods-save'));assert.equal(puts.length,1);
 gets[0]({woods_mix:W('oak')});puts[0](server);for(let i=0;i<3;i++)await turn();assert.equal(gets.length,2,'first replay');
 click(node('woods-edit'));click(node('woods-save'));assert.equal(puts.length,2);
 gets[1]({woods_mix:W('oak')});puts[1](server);for(let i=0;i<3;i++)await turn();assert.equal(gets.length,3,'second save keeps replay pending');
 gets[2]({...server,mix:[]});for(let i=0;i<3;i++)await turn();assert.equal(gets.length,4);gets[3]({mix:[]});await turn();d.stop();
}
{
 window.chfBase='/ingress/test/';
 const calls=[];const plans=[
  {id:'cape_cod_a',style:['cape'],frontage_ft:30,depth_ft:41.800000000000004,edited:true,working:true},
  {id:'cape_cod_b',style:['cape'],frontage_ft:32,depth_ft:40,edited:false,working:true},
  {id:'cape_cod_c',style:['cape'],frontage_ft:34,depth_ft:38,edited:true,working:false},
 ];
 const d=mountNeighbourhoodDrawer({}, {kitsLoader:async()=>({kits:new Map([['cape',{name:'Cape Cod',templates:['cape_cod_a','cape_cod_b','cape_cod_c']}]]),problems:[]}),api:async(path,init)=>{calls.push([path,init]);return {ok:true,status:200,json:async()=>plans};}});
 assert.equal(calls.length,0);click(node('plans-open'));await turn();await turn();
 assert.equal(calls[0][0],'api/house/street-houses');
 const cards=[...node('plans-list').children];
 assert.match(cards[0].textContent,/Edited by you, with unsaved changes/);
 assert.match(cards[1].textContent,/Unsaved changes/);
 assert.doesNotMatch(cards[1].textContent,/Edited by you/);
 assert.match(cards[2].textContent,/Edited by you/);
 assert.doesNotMatch(cards[2].textContent,/unsaved/i);
 assert.match(node('plans-list').textContent,/30 by 42 ft/);
 assert.equal(node('plans-list').querySelector('a').href,'/ingress/test/house/street/cape_cod_a/house/editor');
 window.promptConfirm=async()=>false;click(node('plans-list').querySelector('button'));await turn();assert.equal(calls.length,1);
 window.promptConfirm=async()=>true;click(node('plans-list').querySelector('button'));await turn();await turn();assert.equal(calls[1][1].method,'DELETE');
 d.stop();
}
{
 const pending=[];let fail=false;
 const d=mountNeighbourhoodDrawer({}, {kitsLoader:async()=>({kits:new Map([['cape',{name:'Cape Cod'}]]),problems:[]}),api:async()=>new Promise(resolve=>pending.push(data=>resolve({ok:!fail,status:fail?500:200,json:async()=>data})))});
 click(node('plans-open'));assert.equal(pending.length,1);
 fail=true;pending.shift()({});await turn();await turn();assert.equal(node('plans-retry').hidden,false);
 fail=false;click(node('plans-retry'));pending.shift()([{id:'cape_cod_a',style:['cape'],frontage_ft:30,depth_ft:42}]);await turn();await turn();
 assert.equal(node('plans-list').querySelector('button'),null,'plain plan has no reset');
 click(node('plans-open'));click(node('plans-open'));const late=pending.shift();
 d.stop();const before=node('plans-list').textContent;late([]);await turn();await turn();assert.equal(node('plans-list').textContent,before,'stop rejects late answer');
}
console.log('PASS neighbourhood drawer');
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    sys.exit(1 if code is None else code)
