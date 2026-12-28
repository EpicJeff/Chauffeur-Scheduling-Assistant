"""Map-foot front planting, fitted plans and conservative full-width clearance."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_neighbourhood_woods_js import DRIVER as WOODS
ROOT=Path(__file__).resolve().parents[1]
DRIVER=WOODS.split('const data=')[0]+r"""
const y=await import(file('neighbourhood/yards.js'));
const {createTypeBatches}=await import(file('neighbourhood/batch.js'));
const templates=input.templates;
const colours={wall:'#ddddcc',roof:'#444444',trim:'#ffffff',door:'#777777'};
const diskClear=(p,poly,r)=>{
 let inside=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){
  const a=poly[i],b=poly[j],dx=b[0]-a[0],dy=b[1]-a[1],d=dx*dx+dy*dy,t=d?Math.max(0,Math.min(1,((p.x-a[0])*dx+(p.y-a[1])*dy)/d)):0;
  assert.ok(Math.hypot(p.x-a[0]-dx*t,p.y-a[1]-dy*t)>r-1e-6,'edge collision');
  if((a[1]>p.y)!==(b[1]>p.y)&&p.x<(b[0]-a[0])*(p.y-a[1])/(b[1]-a[1])+a[0])inside=!inside;
 }assert.ok(!inside,'inside exclusion');
};
const aspects=Array(9).fill(.9);
await test('batch matrix and baked building pose agree for mirror and rotation',()=>{
 for(const mirror of [false,true]){
  const fit={position:[180,-110],rotation:.73,scale:[1.08,.93],mirror};
  const b={position:[3,-2],rotation:17},p=[-4,6],a=b.rotation*Math.PI/180;
  const bx=Math.cos(a)*p[0]-Math.sin(a)*p[1]+3,by=Math.sin(a)*p[0]+Math.cos(a)*p[1]-2;
  const material=new THREE.MeshStandardMaterial(),geometry=new THREE.BoxGeometry();
  const batches=createTypeBatches({assign:{a:{...fit,type:'t',palette:colours}},records:[{id:'a',outline:ring(160,-120,40,30)}],height:()=>0,materialFor:()=>({material,colour:'#ffffff'})});
  batches.add({id:'t'},{source:{box:geometry},slots:{box:{slot:'cladding',id:'test',role:'siding'}},dispose(){geometry.dispose();}});
  const matrix=new THREE.Matrix4();batches.meshes[0].getMatrixAt(0,matrix);
  const v=new THREE.Vector3(bx*.3048*(mirror?-1:1),0,-by*.3048).applyMatrix4(matrix),actual=y.yardTransform(p,fit,b);
  assert.ok(Math.hypot(actual[0]-v.x,actual[1]+v.z)<1e-5);batches.dispose();material.dispose();
 }
});
for(const template of templates)await test('traced '+template.id+' mirrored, rotated and uneven scale',()=>{
 for(const mirror of [false,true]){
  const type={id:template.id,template,spec:{template:template.id,delta:[0,0],optional:template.optional.map(o=>o.id),colours}};
  const fit={position:[180,-100],rotation:.47,scale:[1.06,.95],mirror};
  const record={id:template.id,outline:template.plan.buildings[0].footprint.map(p=>y.yardTransform(p,fit,template.plan.buildings[0])),front:0,shrubs:Array(12).fill([0,0,2]),trees:[[180,-155,25]]};
  const layout=y.yardLayout(record,fit,type),options={record,fit,type,aspects,rect:[-20,-20,20,20],radiusFt:450,data:{houses:[record]}};
  const plants=y.yardPlants(options);assert.deepEqual(plants,y.yardPlants(options));
  // Independent distance checks against the transformed obstacles; doors and
  // stairs use the actual shared plan flight geometry, never server positions.
  for(const plant of [...plants.shrubs,...plants.trees]){
   const r=plant.shrub?plant.h*.9/2:3,crown=plant.shrub?r:plant.h*.3;
   for(const poly of layout.solids)diskClear(plant,poly,crown);
   for(const c of layout.clearances)diskClear(plant,c.polygon,r+c.pad);
  }
  const free=layout.walls.some(e=>{
   for(let u=.5;u<e.length-.5;u+=.25){const under=e.windows.some(w=>Math.abs(w.at-u)<w.width/2+2),h=under?1.5:3.5,r=h*.9/2,p={x:e.a[0]+e.u[0]*u+e.n[0]*(r+(e.thickness||0)+.2),y:e.a[1]+e.u[1]*u+e.n[1]*(r+(e.thickness||0)+.2)};
    try{for(const poly of layout.solids)diskClear(p,poly,r+.05);for(const c of layout.clearances)diskClear(p,c.polygon,r+c.pad);return true;}catch{}
   }return false;
  });
  if(free)assert.ok(plants.shrubs.length,'free front bed receives planting');
  console.log('YARD_TEMPLATE',template.id,mirror?'mirror':'plain',plants.shrubs.length,plants.trees.length);
 }
});
const shell={id:'shell',outline:ring(100,-100,60,35),front:0,openings:[{edge:0,at_ft:30,width_ft:4,storey:0,kind:'door',sill_ft:0},{edge:0,at_ft:10,width_ft:6,storey:0,kind:'window',sill_ft:2}],shrubs:Array(8).fill([0,0,2]),trees:[[110,-135,25]],stoop:{edge:0,at_ft:30,width_ft:6,depth_ft:4}};
await test('shell windings, density, windows and zero shrubs',()=>{
 for(const record of [shell,{...shell,outline:[...shell.outline].reverse(),front:2,openings:[],stoop:null}]){
  const opts={record,aspects,radiusFt:450},a=y.yardPlants(opts);assert.ok(a.shrubs.length);assert.deepEqual(a,y.yardPlants(opts));
  const layout=y.yardLayout(record);for(const p of a.shrubs){for(const poly of layout.solids)diskClear(p,poly,p.h*.9/2);for(const c of layout.clearances)diskClear(p,c.polygon,p.h*.9/2+c.pad);}
  assert.equal(y.yardPlants({...opts,record:{...record,shrubs:[]}}).shrubs.length,0);
 }
 const p=y.yardPlants({record:shell,aspects,radiusFt:450});for(const s of p.shrubs)if(s.x>106&&s.x<114)assert.ok(s.h<=2.25);
});
await test('checkpointed placement equals the pure API',()=>{
 const opts={record:shell,aspects,radiusFt:450},steps=y.yardPlantSteps(opts);let result,count=0;
 do{result=steps.next();count++;}while(!result.done);assert.ok(count>20);assert.deepEqual(result.value,y.yardPlants(opts));
});
await test('tree species obey zero shares and fall back for all brush',()=>{
 for(const family of ['oak','ash','aspen','pine']){
  const trees=y.yardPlants({record:shell,mix:{[family]:1},radiusFt:450}).trees;
  assert.equal(trees.length,1);assert.ok(p.WOOD_LOOKS[trees[0].look].id.startsWith(family));assert.equal(trees[0].h,25);
 }
 assert.ok(y.yardPlants({record:shell,mix:{brush:1},radiusFt:450}).trees.length);
});
await test('roads, water, other houses, lot rectangle and stage exclude full foliage',()=>{
 const opts={record:shell,aspects,radiusFt:450};
 const blocks=[{roads:[{width_ft:40,points:[[60,-108],[200,-108]]}]},{cover:[{kind:'water',rings:[ring(60,-200,200,150)]}]},{houses:[{id:'other',outline:ring(60,-200,200,100)}]}];
 for(const data of blocks)assert.equal(y.yardPlants({...opts,data}).shrubs.length,0);
 assert.equal(y.yardPlants({...opts,rect:[60,-200,260,-60]}).shrubs.length,0);
 assert.equal(y.yardPlants({...opts,radiusFt:50}).shrubs.length,0);
});
await test('yard look is appended, wood positions remain identical with yards removed',()=>{
 assert.equal(p.WOOD_LOOKS[8].season,'evergreen');assert.equal(p.WOOD_LOOKS[8].role,'yard');
 const height=Object.assign(()=>0,{rect:[-20,-20,20,20]}),data={radius_ft:450,cover:[{kind:'wood',rings:[ring(-400,-400,800,800)]}]};
 const woods=p.woodPlacements(data,height),plants=y.yardPlants({record:shell,aspects,radiusFt:450}),both=p.woodPlacements(data,height,{},plants.shrubs);
 assert.deepEqual(both.offsets.slice(0,woods.count*3),woods.offsets);assert.deepEqual(both.looks.slice(0,woods.count),woods.looks);
 assert.ok(![...woods.looks].includes(8));const layout=p.woodAtlasLayout();assert.deepEqual([layout.width,layout.height],[2304,1632]);
 console.log('YARD_ATLAS',layout.width,layout.height,layout.width*layout.height*4*4/3,'bytes with mipmaps');
});
console.log(`${passed}/${passed+failed} passed`);if(failed)process.exit(1);
"""
if __name__=='__main__':
    templates=[json.loads(p.read_text(encoding='utf-8')) for p in sorted((ROOT/'static/twin/neighbourhood/templates').glob('*.json')) if not p.name.endswith('.trace.json')]
    code,out=run_node(DRIVER,{'root':ROOT.as_posix(),'templates':templates},timeout=300)
    print(out)
    sys.exit(1 if code is None else code)
