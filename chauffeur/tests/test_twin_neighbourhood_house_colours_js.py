"""Exact per-house colours and in-place lifecycle, using real THREE in Node."""
from pathlib import Path
from test_twin_neighbourhood_view_js import DRIVER as VIEW
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = VIEW.split('// VIEW_CHECKS:')[0] + r"""
const file=p=>pathToFileURL(input.root+'/'+p).href;
const {createTypeBatches}=await import(file('static/twin/neighbourhood/batch.js'));
const {tint}=await import(file('static/twin/neighbourhood/houses.js'));
for(const tier of ['low','medium','high','max'])await check('saved untouched traced hash '+tier,async()=>{
 const {createHash}=await import('node:crypto');const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32)];
 globalThis.testBake=()=>{throw Error('use light fixture');};
 const v=mount(d,{tier,kit:{},materialFor:()=>({material:null,colour:null})});
 try{await v.ready;const hash=createHash('sha256');assert.ok(v.metrics.light_lots>0);
 for(const o of v.group.children){if(o.isBatchedMesh)for(const i of o.userData.instances)hash.update(JSON.stringify(o.getColorAt(i.id,new THREE.Color()).toArray()));else if(o.userData.lowHouseOwned)hash.update(new Uint8Array(o.geometry.attributes.color.array.buffer));}
 assert.equal(hash.digest('hex'),tier==='low'?'d6c2e21f04804133a029eb442c47da69f9ad25fe6d393e9937ea0da45fd543be':'4af8a129c5b26e85c25dfe16104aac0bf13d92651a40e313e87d905fe9e59c99');
 }finally{v.dispose();delete globalThis.testBake;}
});
for(const tier of ['low','medium','high','max'])await check('saved untouched hash '+tier,async()=>{
 const {createHash}=await import('node:crypto');
 const d=fixture(),v=mount(d,{tier});try{await v.ready;await waitWoods(v);
 const hash=createHash('sha256');for(const o of v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-')))hash.update(new Uint8Array(o.geometry.attributes.color.array.buffer));
 assert.equal(hash.digest('hex'),tier==='low'?'ec67005a45261657cb7176a052d7acb96c98f4b12ce42f2f0adb6fbce6e0d540':'4b96e3e01200dcc64d7a779429d1855d15ea0b99f65e32d314a284a553ed3164');
 }finally{v.dispose();}
});
for(const authoredMap of [false,true])await check('fixed parts and unlimited exact map picks '+authoredMap,async()=>{
 const slots={wall:{slot:'cladding',id:'lap_siding_smooth',accent:'#aa3344'},trim:{slot:'trim',id:'painted_trim',accent:'#eeeeee'},
 trim2:{slot:'cladding',id:'painted_trim',accent:'#223344'},door:{slot:'door',id:'painted_trim',accent:'#334455'},garage:{slot:'garage',id:'painted_trim',accent:'#445566'},roof:{slot:'roof',id:'architectural_shingle',accent:'#222222'}};
 const source=Object.fromEntries(Object.keys(slots).map(k=>[k,new THREE.BoxGeometry()])),fit={type:'fixed',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aabbcc',trim:'#ffffff',roof:'#444444'}};
 const materials=[];let picks=null;
 const b=createTypeBatches({assign:{a:fit},records:[{id:'a',outline:[[0,0],[1,0],[1,1]]}],height:()=>0,picksFor:()=>picks,
 materialFor:()=>{const material=new THREE.MeshStandardMaterial({color:'#345678',map:new THREE.Texture()});materials.push(material);return {material,colour:'#345678',meanColor:'#050709',authoredMap};}});
 try{b.add({id:'fixed',accentJitter:.1},{source,slots,dispose(){Object.values(source).forEach(g=>g.dispose());}});
 const original=b.meshes.map(m=>m.getColorAt(0,new THREE.Color()).toArray());
 for(const hex of ['#ffffff','#000000','#ff0066']){picks={colours:Object.fromEntries(['wall','trim','trim2','door','garage','roof'].map(p=>[p,hex]))};b.repaint('a');
 for(const m of b.meshes){const result=m.getColorAt(0,new THREE.Color()).multiply(new THREE.Color('#050709')).multiply(m.material.color).toArray(),target=new THREE.Color(hex).toArray();assert.ok(result.every((v,i)=>Math.abs(v-target[i])<1e-5));}}
 picks=null;b.repaint('a');b.meshes.forEach((m,i)=>assert.deepEqual(m.getColorAt(0,new THREE.Color()).toArray(),original[i]));
 }finally{b.dispose();materials.forEach(m=>{m.map.dispose();m.dispose();});}
});
await check('118 batched houses repaint independently within the step budget',async()=>{
 const fit={type:'street',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aabbcc'}},ids=Array.from({length:118},(_,i)=>'h'+i),material=new THREE.MeshStandardMaterial(),g=new THREE.BoxGeometry();let picked=false;
 const b=createTypeBatches({assign:Object.fromEntries(ids.map(id=>[id,fit])),records:ids.map(id=>({id,outline:[[0,0],[1,0],[1,1]]})),height:()=>0,materialFor:()=>({material}),picksFor:()=>picked?{colours:{wall:'#ff0066'}}:null});
 try{b.add({id:'street'},{source:{w:g},slots:{w:{slot:'cladding',id:'lap_siding_smooth'}},dispose(){g.dispose();}});picked=true;
 for(const id of ids)b.repaint(id); // Warm the JIT before measuring CPU work.
 let max=0,total=0;for(const id of ids){const start=performance.now();b.repaint(id);const ms=performance.now()-start;total+=ms;max=Math.max(max,ms);}console.log('batch one house mean/max ms',total/ids.length,max);assert.ok(total/ids.length<1);
 }finally{b.dispose();material.dispose();}
});
await check('exact picked batch colours, attachment, neighbours and clear',async()=>{
 const slot={slot:'cladding',id:'lap_siding_smooth'},g=new THREE.BoxGeometry(),material=new THREE.MeshStandardMaterial({color:'#aaaaaa'});
 const fit={type:'picked',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aabbcc'}};
 let picks=null;
 const b=createTypeBatches({assign:{a:fit,b:fit},records:['a','b'].map(id=>({id,outline:[[0,0],[1,0],[1,1]]})),height:()=>0,
   picksFor:id=>id==='a'?picks:null,materialFor:()=>({material,colour:'#aaaaaa',meanColor:'#080c10'})});
 try{
 b.add({id:'picked'},{source:{wall:g},slots:{wall:slot},dispose(){g.dispose();}});
 const mesh=b.meshes[0],automatic=mesh.getColorAt(0,new THREE.Color()).toArray(),other=mesh.getColorAt(1,new THREE.Color()).toArray();
 for(const hex of ['#000000','#ffffff','#ff0066']){
   picks={colours:{wall:hex},materials:{wall:'brick'}};b.repaint('a');
   for(const mapped of [false,true,false]){
     material.map=mapped?new THREE.Texture():null;material.color.set(mapped?'#324354':'#aaaaaa');material.dispatchEvent({type:'texturesattached'});
     const ref=new THREE.Color(mapped?'#080c10':'#aaaaaa'),own=mapped?material.color:new THREE.Color(1,1,1);
     const result=mesh.getColorAt(0,new THREE.Color()).multiply(ref).multiply(own).toArray(),target=new THREE.Color(hex).toArray();
     assert.ok(result.every((v,i)=>Math.abs(v-target[i])<1e-5),hex);
   }
 }
 picks=null;b.repaint('a');assert.deepEqual(mesh.getColorAt(0,new THREE.Color()).toArray(),automatic);
 assert.deepEqual(mesh.getColorAt(1,new THREE.Color()).toArray(),other);
 }finally{b.dispose();material.dispose();}
});
for(const tier of ['low','medium','high','max'])await check('plain picks preserve identity and override fetch '+tier,async()=>{
 let d=fixture();d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32)];
 let changes=0;const v=mount(d,{tier,fetchData:async()=>structuredClone(d),onChange:()=>changes++});
 try{
 await v.ready;await waitWoods(v);
 const id=d.houses[0].id,other=d.houses[1].id,original=v.houseLook(id),objects=[...v.group.children],geometry=objects.map(o=>o.geometry),materials=objects.map(o=>o.material);
 const saved=objects.filter(o=>o.name.startsWith('neighbourhood-house-')).map(o=>[o,Array.from(o.geometry.attributes.color.array)]);
 v.setHousePicks(id,{colours:{wall:'#ff0066',roof:'#000000',trim:'#ffffff',door:'#ff0000',garage:'#00ff00'}});
 assert.equal(v.houseLook(id).colours.wall,'#ff0066');assert.deepEqual(v.houseLook(other).picked,null);
 d.house_colours={stamp:'one',houses:{[id]:{colours:{wall:'#000000'}}}};
 await v.reload();assert.equal(v.housePicks(id).colours.wall,'#ff0066');
 v.releaseHousePicks(id);assert.equal(v.housePicks(id).colours.wall,'#000000');
 d.house_colours={stamp:'two',houses:{[id]:{colours:{wall:'#ffffff'}}}};await v.reload();
 assert.equal(v.houseLook(id).colours.wall,'#ffffff');
 for(let i=0;i<objects.length;i++){assert.equal(v.group.children[i],objects[i]);assert.equal(objects[i].geometry,geometry[i]);assert.equal(objects[i].material,materials[i]);}
 const colors=saved.map(([o])=>Array.from(o.geometry.attributes.color.array));await v.reload();
 saved.forEach(([o],i)=>assert.deepEqual(Array.from(o.geometry.attributes.color.array),colors[i]));
 d.house_colours={stamp:null,houses:{}};await v.reload();
 saved.forEach(([o,values])=>assert.deepEqual(Array.from(o.geometry.attributes.color.array),values));
 assert.deepEqual(v.houseLook(id),original);
 await new Promise(r=>setTimeout(r,30));const settledChanges=changes;await new Promise(r=>setTimeout(r,40));assert.equal(changes,settledChanges);
 }finally{v.dispose();}
});
await check('low repaint touches only one mirrored, lit house and uploads its ranges',async()=>{
 const {lowHouseSteps}=await import(file('static/twin/neighbourhood/low_houses.js'));
 const slot={slot:'cladding',id:'lap_siding_smooth'},glass={slot:'glass',id:'pane'},position=new Float32Array([0,0,0,1,0,0,0,1,0]),normal=new Float32Array([0,0,1,0,0,1,0,0,1]),index=new Uint16Array([0,1,2]);
 const light={meshes:[{slot,position,normal,index,ranges:[]},{slot:glass,position,normal,index,ranges:[{openingId:'w',start:0,count:3}]}]};
 const {occupied}=await import(file('static/twin/neighbourhood/houses.js'));let a='lit';while(!occupied(a))a+='a';
 const b='other',type={id:'t',spec:{template:'p',delta:[0,0]},template:{},accentJitter:0},fit={type:'t',position:[0,0],rotation:0,scale:[1,1],mirror:true,palette:{wall:'#aabbcc'}};
 let pick=null;const steps=lowHouseSteps({selected:{types:[type],assign:{[a]:fit,[b]:{...fit,mirror:false}}},records:[a,b].map(id=>({id,outline:[[0,0],[1,0],[1,1]]})),height:()=>0,lightFiles:new Map([['p',{house:light}]]),picksFor:id=>id===a?pick:null,litMaterial:new THREE.MeshBasicMaterial()});
 let n;do{n=steps.next();}while(!n.done);const low=n.value;
 try{
 const solid=low.meshes.find(m=>m.name.endsWith('solid')),attr=solid.geometry.attributes.color,saved=attr.array.slice();
 pick={colours:{wall:'#ff0066'}};const start=performance.now();low.repaint(a);console.log('low one house ms',performance.now()-start);
 assert.ok(attr.updateRanges.length);for(let i=0;i<attr.array.length;i++)if(!attr.updateRanges.some(r=>i>=r.start&&i<r.start+r.count))assert.equal(attr.array[i],saved[i]);
 assert.notDeepEqual(attr.array,saved);pick=null;low.repaint(a);assert.deepEqual(attr.array,saved);
 }finally{low.dispose();}
});
await check('plain-low merged picks touch their original part ranges',async()=>{
 let d=fixture();d.houses=Array.from({length:16},(_,i)=>{const h=house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32);h.finish.cladding='wall_'+i;return h;});
 const v=mount(d,{tier:'low',fetchData:async()=>structuredClone(d)});
 try{await v.ready;const mesh=v.group.getObjectByName('neighbourhood-house-plain-low');assert.ok(mesh);
 const a=mesh.geometry.attributes.color,saved=a.array.slice(),id=d.houses[0].id;
 v.setHousePicks(id,{colours:{wall:'#ff0066',roof:'#000000',trim:'#ffffff'}});
 const own=mesh.userData.shellRanges.filter(r=>r.house===id);assert.ok(own.length);
 for(let i=0;i<a.array.length;i++)if(!own.some(r=>i>=r.first*3&&i<(r.first+r.vertices)*3))assert.equal(a.array[i],saved[i]);
 const r=own.find(r=>r.sourceKey.startsWith('wall:'));assert.ok(r);const target=new THREE.Color('#ff0066').toArray();target.forEach((v,c)=>assert.ok(Math.abs(a.array[r.first*3+c]-v)<1e-6));
 v.setHousePicks(id,null);assert.deepEqual(a.array,saved);assert.equal(v.group.getObjectByName('neighbourhood-house-plain-low'),mesh);
 }finally{v.dispose();}
});
await check('plain picked surfaces remain exact when a dark tinted map attaches',async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,40,32)];const id=d.houses[0].id,material=new THREE.MeshStandardMaterial({color:'#aaaaaa'});
 const v=mount(d,{materialFor:()=>({material,colour:'#aaaaaa',meanColor:'#050709',authoredMap:true})});
 try{await v.ready;const wall=v.group.children.find(o=>o.name.includes('house-wall:')),r=wall.userData.shellRanges.find(r=>r.house===id),a=wall.geometry.attributes.color;
 for(const hex of ['#000000','#ffffff','#ff0066']){
 v.setHousePicks(id,{colours:{wall:hex}});
 for(const mapped of [false,true]){material.map=mapped?new THREE.Texture():null;material.color.set(mapped?'#345678':'#aaaaaa');material.dispatchEvent({type:'texturesattached'});
 const result=new THREE.Color().fromArray(a.array,r.first*3).multiply(new THREE.Color(mapped?'#050709':'#aaaaaa')).multiply(mapped?material.color:new THREE.Color(1,1,1)).toArray(),target=new THREE.Color(hex).toArray();assert.ok(result.every((v,i)=>Math.abs(v-target[i])<1e-5));}
 }
 }finally{v.dispose();material.map?.dispose();material.dispose();}
});
await check('a full bake without its light file resolves its own parts with newest picks',async()=>{
 let d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];const id=d.houses[0].id;
 let release,baking=false;const gate=new Promise(r=>release=r);globalThis.testBake=async()=>{baking=true;await gate;const source={wall:new THREE.BoxGeometry(),trim:new THREE.BoxGeometry(),roof:new THREE.BoxGeometry()},slots={wall:{slot:'cladding',id:'lap_siding_smooth'},trim:{slot:'trim',id:'painted_trim'},roof:{slot:'roof',id:'architectural_shingle'}};return {source,slots,stats:{build_ms:0,extract_ms:0},dispose(){Object.values(source).forEach(g=>g.dispose());}};};
 const v=mount(d,{kit:{},materialFor:()=>({material:null,colour:null}),fetchData:async()=>structuredClone(d),fetchLightBytes:async()=>{throw Error('missing light');}});
 try{for(let i=0;i<1000&&!baking;i++)await new Promise(r=>setTimeout(r,5));assert.ok(baking);
 d.house_colours={stamp:'full',houses:{[id]:{colours:{wall:'#ff0066'}}}};await v.reload();release();await v.ready;assert.equal(v.metrics.full_lots,1);assert.equal(v.houseLook(id).colours.wall,'#ff0066');
 const batch=v.group.children.find(o=>o.isBatchedMesh&&o.userData.slot==='cladding'),target=new THREE.Color('#ff0066').toArray();assert.ok(batch.getColorAt(0,new THREE.Color()).toArray().every((v,i)=>Math.abs(v-target[i])<1e-6));
 }finally{release();v.dispose();delete globalThis.testBake;}
});
await check('118-house colour reload yields between repaint slices',async()=>{
 let d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.cover=[];d.houses=Array.from({length:118},(_,i)=>house(-360+(i%12)*60,-430+Math.floor(i/12)*45,'gable',0,40,32));
 let active=false,start=null,slices=[],builds=0;const before=THREE.BatchedMesh.prototype.setColorAt;
 THREE.BatchedMesh.prototype.setColorAt=function(...args){if(active&&start===null)start=performance.now();return before.apply(this,args);};
 globalThis.observeYield=()=>{if(active&&start!==null){slices.push(performance.now()-start);start=null;}};
 globalThis.observeHouseTypes=()=>builds++;globalThis.testBake=()=>{throw Error('use light fixture');};
 const v=mountNeighbourhood(new THREE.Scene(),{plan,tier:'high',stage:{...stage,radius:700},edgeHeight:()=>0,kit:{},materialFor:()=>({material:null,colour:null}),acquireWoods,
 fetchData:async()=>structuredClone(d),fetchKitJson:async url=>JSON.parse(readFileSync(url,'utf8')),fetchLightBytes:async url=>readFileSync(url)});
 try{await v.ready;assert.equal(v.metrics.light_lots,118);const objects=[...v.group.children],counts=v.counts();
 d.house_colours={stamp:'street',houses:Object.fromEntries(d.houses.map(h=>[h.id,{colours:{wall:'#ff0066'}}]))};active=true;await v.reload();active=false;if(start!==null)slices.push(performance.now()-start);
 assert.equal(builds,1);assert.deepEqual(v.counts(),counts);objects.forEach((o,i)=>assert.equal(v.group.children[i],o));
 console.log('118-house reload slices ms',JSON.stringify(slices));assert.ok(slices.length>1,'street repaint uses the existing later waits');
 }finally{v.dispose();THREE.BatchedMesh.prototype.setColorAt=before;delete globalThis.observeYield;delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
await check('local picks before first fetch and across out-of-order fetches',async()=>{
 let d=fixture();d.houses=[house(0,-100,'gable',0,40,32)];const id=d.houses[0].id;let firstRelease,oldRelease,requests=0;
 const first=new Promise(r=>firstRelease=r),old=new Promise(r=>oldRelease=r);
 const v=mount(d,{fetchData:async()=>{const n=++requests,snapshot=structuredClone(d);if(n===1)await first;if(n===2)await old;return snapshot;}});
 try{v.setHousePicks(id,{colours:{wall:'#ff0066'}});firstRelease();await v.ready;assert.equal(v.houseLook(id).colours.wall,'#ff0066');
 d.house_colours={stamp:'old',houses:{[id]:{colours:{wall:'#000000'}}}};const stale=v.reload();v.setHousePicks(id,{colours:{wall:'#00ff00'}});
 d.house_colours={stamp:'new',houses:{[id]:{colours:{wall:'#ffffff'}}}};await v.reload();oldRelease();assert.equal(await stale,false);assert.equal(v.housePicks(id).colours.wall,'#00ff00');
 v.releaseHousePicks();assert.equal(v.housePicks(id).colours.wall,'#ffffff');
 }finally{firstRelease();oldRelease();v.dispose();}
});
await check('plain colour count mismatch falls back to a complete rebuild',async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,40,32)];const id=d.houses[0].id,v=mount(d);
 try{await v.ready;const old=v.group.children.find(o=>o.name==='neighbourhood-house-trim');old.userData.shellRanges[0].vertices++;
 v.setHousePicks(id,{colours:{wall:'#ff0066',trim:'#ffffff'}});
 for(let i=0;i<1000&&v.group.children.includes(old);i++)await new Promise(r=>setTimeout(r,5));assert.ok(!v.group.children.includes(old));assert.equal(v.houseLook(id).colours.wall,'#ff0066');
 }finally{v.dispose();}
});
await check('a traced house falling back to plain keeps its held colour',async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];const id=d.houses[0].id;
 globalThis.testBake=()=>{throw Error('use light fixture');};const v=mount(d,{kit:{},materialFor:()=>({material:null,colour:null})});
 try{await v.ready;assert.ok(v.metrics.light_lots>0);v.setHousePicks(id,{colours:{wall:'#ff0066'}});
 globalThis.throwTypePlan=()=>true;await v.setStage({...stage,radius:440});assert.equal(v.metrics.light_lots,0);assert.equal(v.houseLook(id).colours.wall,'#ff0066');
 const mesh=v.group.children.find(o=>o.userData.activeShells?.includes(id)&&o.name.includes('house-wall:')),r=mesh.userData.shellRanges.find(r=>r.house===id),a=mesh.geometry.attributes.color.array,target=new THREE.Color('#ff0066').toArray();target.forEach((v,c)=>assert.ok(Math.abs(a[r.first*3+c]-v)<1e-6));
 }finally{v.dispose();delete globalThis.testBake;delete globalThis.throwTypePlan;}
});
await check('colour-only reload keeps birds and every scene resource; notifications coalesce',async()=>{
 let d=fixture();d.houses=[house(0,-100,'gable',0,40,32)];let notifications=0;
 const v=mount(d,{tier:'low',viewer:true,fetchData:async()=>structuredClone(d),onChange:()=>notifications++});
 const originalRAF=globalThis.requestAnimationFrame,originalCancel=globalThis.cancelAnimationFrame;
 try{await v.ready;for(let i=0;i<1000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.equal(v.settled,true);
 const bird=v.group.children.find(o=>o.userData.birds);assert.ok(bird);const objects=[...v.group.children],geometries=objects.map(o=>o.geometry),materials=objects.map(o=>o.material),id=d.houses[0].id;
 const frames=[];globalThis.requestAnimationFrame=fn=>{frames.push(fn);return frames.length;};globalThis.cancelAnimationFrame=()=>{};
 const before=notifications;v.setHousePicks(id,{colours:{wall:'#000000'}});v.setHousePicks(id,{colours:{wall:'#ffffff'}});assert.equal(frames.length,1);assert.equal(notifications,before);frames.shift()();assert.equal(notifications,before+1);
 d.house_colours={stamp:'saved',houses:{[id]:{colours:{wall:'#ff0066'}}}};await v.reload();v.releaseHousePicks();assert.equal(frames.length,1);frames.shift()();
 objects.forEach((o,i)=>{assert.equal(v.group.children[i],o);assert.equal(o.geometry,geometries[i]);assert.equal(o.material,materials[i]);});assert.equal(v.group.children.find(o=>o.userData.birds),bird);
 const unchanged=notifications;await v.reload();assert.equal(frames.length,0); // Existing reload notification is independent of repaint scheduling.
 for(const broken of [null,[],{houses:[]},{stamp:4,houses:{[id]:{colours:{wall:'broken'}}}}]){d.house_colours=broken;assert.equal(await v.reload(),true);assert.equal(v.housePicks(id),null);}
 }finally{v.dispose();globalThis.requestAnimationFrame=originalRAF;globalThis.cancelAnimationFrame=originalCancel;}
 assert.equal(v.houseLook(d.houses[0].id),null);assert.equal(v.housePicks(d.houses[0].id),null);
});
for(const tier of ['low','high'])await check('fetched picks and local holds during traced build '+tier,async()=>{
 let d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];const id=d.houses[0].id;
 let release,held=false,builds=0;const gate=new Promise(r=>release=r);
 globalThis.observeHouseTypes=()=>builds++;globalThis.testBake=()=>{throw Error('use light fixture');};
 const v=mount(d,{tier,kit:{},materialFor:()=>({material:null,colour:null}),fetchData:async()=>structuredClone(d),fetchLightBytes:async url=>{held=true;await gate;return readFileSync(url);}});
 try{
 for(let i=0;i<1000&&!held;i++)await new Promise(r=>setTimeout(r,5));assert.ok(held);
 const shells=v.group.children.filter(m=>m.name.startsWith('neighbourhood-house-'));
 v.setHousePicks(id,{colours:{wall:'#ff0066'}});
 d.house_colours={stamp:'during',houses:{[id]:{colours:{wall:'#ffffff'},materials:{wall:'brick'}}}};
 await v.reload();assert.equal(v.housePicks(id).colours.wall,'#ff0066');assert.equal(builds,1);
 shells.forEach(m=>assert.ok(v.group.children.includes(m)));
 release();await v.ready;assert.equal(builds,1);assert.ok(v.metrics.light_lots>0);assert.equal(v.houseLook(id).colours.wall,'#ff0066');
 const objects=[...v.group.children];v.releaseHousePicks();assert.equal(v.houseLook(id).colours.wall,'#ffffff');
 d.house_colours={stamp:'after',houses:{[id]:{colours:{wall:'#000000'}}}};await v.reload();assert.equal(builds,1);objects.forEach((m,i)=>assert.equal(v.group.children[i],m));
 assert.equal(v.houseLook(id).colours.wall,'#000000');
 }finally{release();v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
await check('a texture arrival recolours plain houses without regenerating them',async()=>{
 const d=fixture();d.cover=[];d.houses=Array.from({length:40},(_,i)=>house(-200+(i%10)*45,-300+Math.floor(i/10)*45,'gable',0,40,32));
 const material=new THREE.MeshStandardMaterial({color:'#aaaaaa'}),v=mount(d,{materialFor:()=>({material,colour:'#aaaaaa',meanColor:'#554433'})});
 try{await v.ready;assert.ok(v.data.houses.length===40);let reads=0;
 for(const h of v.data.houses){const openings=h.openings;Object.defineProperty(h,'openings',{get(){reads++;return openings;}});}
 const a=v.group.children.find(o=>o.name.includes('house-wall:')).geometry.attributes.color,before=a.array.slice();
 material.map=new THREE.Texture();material.dispatchEvent({type:'texturesattached'});
 assert.ok(a.array.some((x,i)=>x!==before[i]),'the walls follow the new map');assert.equal(reads,0,'house geometry was generated again');
 v.setHousePicks(v.group.children.find(o=>o.name==='neighbourhood-house-trim').userData.shellRanges[0].house,{colours:{trim:'#ff0066'}});assert.ok(reads>0,'the counter sees the generator');
 }finally{v.dispose();material.map?.dispose();material.dispose();}
});
await check('the card shows the colour of the largest surface of a part',async()=>{
 const d=fixture();d.cover=[];d.mix=[{kit:'contemporary_farmhouse',weight:1}];
 d.houses=Array.from({length:8},(_,i)=>house(-240+i*70,-120,'gable',0,48,53));
 globalThis.testBake=()=>{throw Error('use light fixture');};
 const v=mount(d,{tier:'high',kit:{},materialFor:()=>({material:null,colour:null})});
 try{await v.ready;const looks=d.houses.map(h=>v.houseLook(h.id)),brick=looks.filter(l=>l?.materials.wall==='brick');
 assert.ok(brick.length,'no brick house: '+looks.map(l=>l?.materials.wall));
 for(const l of brick)assert.equal(l.colours.wall,'#a97160');
 }finally{v.dispose();delete globalThis.testBake;}
});
console.log(`${passed}/${passed+failed} passed`);if(failed)process.exit(1);
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    assert code == 0
