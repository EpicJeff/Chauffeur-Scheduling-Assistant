"""Indexed Low street meshes, real selections, colours and ownership under Node."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_editor_dom import run_node
from test_twin_neighbourhood_view_js import DRIVER as VIEW

ROOT = Path(__file__).resolve().parents[1]
# SHA-256 of JSON selections from types.js at 5f979c812, per kit and tier.
BASELINE = {'ranch': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
           'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'dutch_colonial': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                    'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'craftsman': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
               'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'suburban_garage': {'high': 'f1c46881e0a17076deeaeea89f28f72261c7c45449c5db43868593b360859c3f',
                     'medium': 'f1c46881e0a17076deeaeea89f28f72261c7c45449c5db43868593b360859c3f'},
 'raised_ranch': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                  'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'split_level': {'high': 'c1a5f73013b8a8a00c05cb3c3b5ccf5b166f5d5f90a6f4c2ae48340545074f1b',
                 'medium': 'c1a5f73013b8a8a00c05cb3c3b5ccf5b166f5d5f90a6f4c2ae48340545074f1b'},
 'cape_cod': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
              'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'colonial': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
              'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'georgian_brick': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                    'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'saltbox': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
             'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'bungalow': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
              'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'foursquare': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'tudor_revival': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                   'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'minimal_traditional': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                         'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'mid_century': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                 'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'contemporary_farmhouse': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                            'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'farmhouse': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
               'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'neo_traditional': {'high': '7529579d63be598d45c256ef4cc372fd11ab94ff213b3f9189817524b1134006',
                     'medium': '7529579d63be598d45c256ef4cc372fd11ab94ff213b3f9189817524b1134006'},
 'suburban_1990s': {'high': '34eadb9a2e1b6b9cb00f3c03da4d219d5590b5ce63e349f92a4d393a05829c4d',
                    'medium': '34eadb9a2e1b6b9cb00f3c03da4d219d5590b5ce63e349f92a4d393a05829c4d'},
 'spanish_revival': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                     'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'prairie': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
             'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'shingle_cottage': {'high': '4a6a5d81a873a72228c343e3b26c554a0cd2e03ee6443ce0f820bca91824af2b',
                     'medium': '4a6a5d81a873a72228c343e3b26c554a0cd2e03ee6443ce0f820bca91824af2b'},
 'modern_box': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'pueblo': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
            'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'},
 'transitional': {'high': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b',
                  'medium': 'ae7a601e4f2952ebcc09241f5c7dd01ff046620c1485ac2f0a3603e66432157b'}}

DRIVER = VIEW.split('// VIEW_CHECKS:')[0] + r"""
const {lowHouseSteps}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/low_houses.js'));
const {houseTypes}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/types.js'));
const {loadKits}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/kits.js'));
const {decodeLight}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/light.js'));
const {houseGround,litWindows,slotColour}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/houses.js'));
const library=await loadKits(url=>JSON.parse(readFileSync(url,'utf8')));
const run=options=>{const steps=lowHouseSteps(options);let next,n=0;do{next=steps.next();n++;}while(!next.done);assert.ok(n>1);return next.value;};
const palette={wall:'#aabbcc',trim:'#eeeeee',roof:'#334455',door:'#553322'};
const t={id:'t',spec:{template:'demo',delta:[0,0]},template:{elastic:{x:[[-10,10]],y:[[-10,10]]}},accentJitter:0};
const quad=(slot,z=0,ranges=[])=>({slot,position:new Float32Array([-1,0,z,1,0,z,1,2,z,-1,2,z]),normal:new Float32Array([0,0,1,0,0,1,0,0,1,0,0,1]),index:new Uint16Array([0,1,2,0,2,3]),ranges});
const file={id:'demo',meshes:[quad({slot:'cladding',id:'paint'}),quad({slot:'cladding',id:'paint',accent:'#123456'},1),quad({slot:'porch',id:'floor',naturalFloor:true},2),quad({slot:'foundation',id:'painted_trim'},3),quad({slot:'cladding',id:'brick_red'},4),quad({slot:'glass',id:'glass'},5,[{openingId:'w1',start:0,count:6}])]};
const record=id=>({id,outline:[[-2,-2],[2,-2],[2,2],[-2,2]],front:0});
const fit=mirror=>({type:'t',rotation:0,scale:[1,1],mirror,position:[0,0],palette});
const colourFor=()=>({meanColor:'#887766',colour:'#ffffff'});
const colourNear=(a,b)=>a.forEach((v,i)=>assert.ok(Math.abs(v-b[i])<1e-8));
{
 const manifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json','utf8'));
 const average={brick_red:'#a97160',brick_brown:'#886e5c',brick_buff:'#bb9d70'};
 const files=(await import('node:fs')).readdirSync(input.root+'/static/twin/neighbourhood/light').filter(f=>f.endsWith('.bin'));assert.equal(files.length,42);
 for(const f of files)for(const {slot}of decodeLight(readFileSync(input.root+'/static/twin/neighbourhood/light/'+f)).meshes){
  const entry=manifest[slot.id];if(slot.slot!=='glass')assert.ok(entry,'catalogue '+slot.id);
  const actual=slotColour(slot,palette,'test',0,id=>{assert.ok(average[id]||manifest[id]?.mean_color||manifest[id]?.color,'no grey fallback '+id);return {meanColor:manifest[id]?.mean_color,colour:manifest[id]?.color};});
  if(average[slot.id])new THREE.Color(average[slot.id]).toArray().forEach((v,i)=>assert.ok(Math.abs(actual[i]/v-1)<=.061,f+' '+slot.id+' average'));
 }
}
colourNear(slotColour({slot:'cladding',id:'paint'},palette,'test',0,colourFor),new THREE.Color(palette.wall).toArray());
colourNear(slotColour({slot:'cladding',id:'paint',accent:'#123456'},palette,'test',0,colourFor),new THREE.Color('#123456').toArray());
colourNear(slotColour({slot:'porch',id:'floor',naturalFloor:true},palette,'test',0,()=>({colour:'#abcdef'})),new THREE.Color('#abcdef').toArray());
colourNear(slotColour({slot:'foundation',id:'paint'},palette,'test',0,colourFor),new THREE.Color('#9d9991').toArray());
// A base keeps its own brick or recorded colour, as on High.
colourNear(slotColour({slot:'foundation',id:'brick_red',role:'material'},palette,'test',0,colourFor),slotColour({slot:'cladding',id:'brick_red'},palette,'test',0,colourFor));
colourNear(slotColour({slot:'foundation',id:'lap_siding_smooth'},palette,'test',0,colourFor),new THREE.Color(palette.wall).toArray());
colourNear(slotColour({slot:'foundation',id:'painted_trim',accent:'#57534b'},palette,'test',0,colourFor),new THREE.Color('#57534b').toArray());
colourNear(slotColour({slot:'glass',id:'glass'},palette,'test',0,colourFor),new THREE.Color('#3a4651').toArray());
const bright=Array.from({length:100},(_,i)=>'bright-'+i).find(id=>litWindows(id,['w1']).size);
const options={selected:{types:[t],assign:{[bright]:fit(false),h2:fit(false)}},records:[record(bright),record('h2')],height:(x,y)=>x/10+y/20,lightFiles:new Map([['demo',{house:file}]]),colourFor};
const lit=new THREE.MeshStandardMaterial();options.litMaterial=lit;
{
 const fixed={...t,template:{fixed_axes:['x','y'],elastic:{x:[],y:[]}}};
 const a=run({...options,selected:{...options.selected,types:[fixed]}});assert.equal(a.ids.length,2);a.dispose();
 assert.throws(()=>run({...options,selected:{...options.selected,types:[{...fixed,spec:{...fixed.spec,delta:[0,1]}}]}}),/fixed/);
}
{
 const unlit=Array.from({length:100},(_,i)=>'dark-'+i).find(id=>!litWindows(id,['w1']).size);
 const a=run({...options,selected:{types:[t],assign:{[unlit]:fit(false)}},records:[record(unlit)]});assert.equal(a.meshes.length,1,'no warm mesh without a lit pane');a.dispose();
}
{
 const a=run(options);assert.deepEqual(a.ids,[bright,'h2']);
 assert.deepEqual(a.meshes.map(m=>m.name),['neighbourhood-house-low-solid','neighbourhood-house-low-lit']);
 assert.ok(a.meshes.every(m=>m.isMesh&&!m.isBatchedMesh&&!m.isInstancedMesh));
 assert.equal(a.meshes[0].material.roughness,.9);assert.equal(a.meshes[0].material.metalness,0);assert.equal(a.meshes[1].material,lit);
 let bytes=0;
 for(const m of a.meshes){const g=m.geometry;assert.ok(g.boundingBox&&g.boundingSphere);assert.ok(!g.attributes.uv);assert.equal(g.index.array.constructor,Uint16Array);
  assert.equal(g.attributes.position.array.constructor,Float32Array);assert.equal(g.attributes.normal.array.constructor,Int8Array);assert.ok(g.attributes.normal.normalized);assert.equal(g.attributes.color.array.constructor,Uint8Array);assert.ok(g.attributes.color.normalized);
  for(const attr of Object.values(g.attributes)){assert.ok(attr.array.every(Number.isFinite));bytes+=attr.array.byteLength;}bytes+=g.index.array.byteLength;
  assert.equal(g.attributes.position.count,g.index.count/6*4,'quads keep four shared vertices, including lit panes');
 }
 assert.equal(a.stats.bufferBytes,bytes);assert.equal(a.stats.houseTriangles,24);
 const expectedLit=[bright,'h2'].reduce((n,id)=>n+litWindows(id,['w1']).size*2,0);assert.equal(a.meshes[1].geometry.index.count/3,expectedLit);
 const colour=a.meshes[0].geometry.attributes.color;
 file.meshes.slice(0,5).forEach((m,k)=>{const expected=slotColour(m.slot,palette,bright,0,colourFor).map(v=>Math.round(Math.max(0,Math.min(1,v))*255));assert.deepEqual(Array.from(colour.array.slice(k*12,k*12+3)),expected);});
 const pos=a.meshes[0].geometry.attributes.position;assert.ok(Math.abs(pos.getY(0)-houseGround(record(bright),options.height))<1e-6);
 let geo=0,mat=0,borrowed=0;a.meshes.forEach(m=>m.geometry.addEventListener('dispose',()=>geo++));a.meshes[0].material.addEventListener('dispose',()=>mat++);lit.addEventListener('dispose',()=>borrowed++);
 a.dispose();a.dispose();assert.equal(geo,2);assert.equal(mat,1);assert.equal(borrowed,0);
}
{
 const opts={...options,selected:{types:[t],assign:{[bright]:fit(false)}}};const a=run(opts);opts.selected.assign[bright]=fit(true);const b=run(opts);
 for(let k=0;k<a.meshes.length;k++){const x=a.meshes[k].geometry,y=b.meshes[k].geometry;
  for(const name of ['position','normal'])for(let i=0;i<x.attributes[name].count;i++){const p=x.attributes[name],q=y.attributes[name];assert.ok(Math.abs(p.getX(i)+q.getX(i))<1e-5);assert.equal(p.getY(i),q.getY(i));assert.equal(p.getZ(i),q.getZ(i));}
  for(let i=0;i<x.index.count;i+=3)assert.deepEqual(Array.from(y.index.array.slice(i,i+3)),[x.index.getX(i),x.index.getX(i+2),x.index.getX(i+1)]);
 }a.dispose();b.dispose();
}
{
 const big={...file,meshes:[quad({slot:'cladding',id:'paint'})]};big.meshes[0].position=new Float32Array(70000*3);big.meshes[0].normal=new Float32Array(70000*3);big.meshes[0].index=new Uint32Array(Array.from({length:69999},(_,i)=>i));
 const a=run({...options,selected:{types:[t],assign:{[bright]:fit(false)}},lightFiles:new Map([['demo',{house:big}]])});assert.equal(a.meshes[0].geometry.index.array.constructor,Uint32Array);a.dispose();
}
const {createHash}=await import('node:crypto');
for(const kit of libraryIds){
 const records=Array.from({length:17},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',i%2?13:0,40,32));
 const opts={...library,mix:[{kit,weight:1}],seed:7,height:(x,y)=>x/100+y/300};
 const high=houseTypes(records,{...opts,tier:'high'});
 // Preserve the historical selection proof on the original 25-kit/39-plan roster.
 // Prairie now supplies plans that otherwise empty styles can borrow.
 const legacyKits=new Map([...library.kits].filter(([id])=>id!=='modern_prairie').map(([id,k])=>{const old=structuredClone(k);if(['prairie','saltbox'].includes(id))delete old.templates;return [id,old];}));
 const legacyTemplates=new Map([...library.templates].filter(([id])=>id!=='modern_prairie').map(([id,ts])=>[id,ts.filter(t=>!['prairie_a','saltbox_a'].includes(t.id))]));
 if(kit!=='modern_prairie')for(const tier of ['high','medium'])assert.equal(createHash('sha256').update(JSON.stringify(houseTypes(records,{...opts,kits:legacyKits,templates:legacyTemplates,tier}))).digest('hex'),input.baseline[kit][tier],kit+' '+tier+' original roster unchanged from 5f979c812');
 for(const tier of ['medium','low'])assert.equal(JSON.stringify(houseTypes(records,{...opts,tier})),JSON.stringify(high),kit+' '+tier+' same selection');
}
for(const count of [17,40]){
 const records=Array.from({length:count},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',i%2?13:0,40,32));
 const opts={...library,mix:libraryMix,seed:7,height:(x,y)=>x/100+y/300};
 const high=houseTypes(records,{...opts,tier:'high'});
 for(const tier of ['medium','low']){const selected=houseTypes(records,{...opts,tier});assert.deepEqual(selected.assign,high.assign);assert.deepEqual(selected.types.map(t=>t.spec),high.types.map(t=>t.spec));}
 const files=new Map(high.types.filter(t=>t.spec.template).map(t=>[t.spec.template,{house:decodeLight(readFileSync(input.root+'/static/twin/neighbourhood/light/'+t.spec.template+'.bin'))}]));
 const a=run({selected:high,records,height:opts.height,lightFiles:files,colourFor,litMaterial:lit});assert.ok(a.stats.houseTriangles<=40000);assert.ok(a.meshes.length<=2);console.log('LOW_BUFFERS '+JSON.stringify({count,...a.stats}));a.dispose();
}
{
 let pick=null;
 const paintFile={...file,meshes:[quad({slot:'cladding',id:'lap_siding_smooth'})]};
 const a=run({...options,lightFiles:new Map([['demo',{house:paintFile}]]),picksFor:id=>id===bright?pick:null});
 const g=a.meshes[0].geometry,attr=g.attributes.color,saved=attr.array.slice();
 pick={colours:{wall:'#ff0066'}};a.repaint(bright);
 const rgb=new THREE.Color('#ff0066').toArray().map(v=>Math.round(v*255));
 assert.deepEqual(Array.from(attr.array.slice(0,3)),rgb);
 assert.deepEqual(attr.array.slice(12),saved.slice(12));assert.deepEqual(attr.updateRanges,[{start:0,count:12}]);
 pick=null;a.repaint(bright);assert.deepEqual(attr.array,saved);a.dispose();
 console.log('ok Low picked colour changes and uploads only the chosen house');
}
{
 let picks=null;const slot={slot:'cladding',id:'lap_siding_smooth',accent:'#123456'};
 const b=run({selected:{types:[t],assign:{a:fit(false),b:fit(true)}},records:[record('a'),record('b')],height:()=>0,
 lightFiles:new Map([['demo',{house:{id:'demo',meshes:[quad(slot)]}}]]),litMaterial:lit,picksFor:id=>id==='a'?picks:null,colourFor});
 try{
  const mesh=b.meshes[0],a=mesh.geometry.attributes.color,before=a.array.slice(),g=mesh.geometry;
  picks={materials:{wall:'brick_buff'},colours:{wall:'#ff0000'}};b.repaint('a');
  const rgb=slotColour({...slot,id:'brick_buff'},palette,'a',0,colourFor).map(v=>Math.round(v*255));
  assert.deepEqual(Array.from(a.array.slice(0,3)),rgb);
  assert.deepEqual(Array.from(a.array.slice(12)),Array.from(before.slice(12)));
  assert.equal(mesh.geometry,g);picks=null;b.repaint('a');assert.deepEqual(a.array,before);
 }finally{b.dispose();}
}
lit.dispose();console.log('Low indexed houses ok');
"""


def test_low_houses():
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'baseline': BASELINE})
    print(output)
    assert code == 0


if __name__ == '__main__':
    test_low_houses()
