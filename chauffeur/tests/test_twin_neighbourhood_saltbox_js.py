"""Photo-measured saltbox roof joint and gable closure, at all three fits."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_editor_dom import run_node
from twin_neighbourhood_template_gate import DRIVER_SETUP, template_kit

ROOT = Path(__file__).resolve().parents[1]
DRIVER = DRIVER_SETUP + r"""
const t=input.template,ft=.3048;
const {createTypeBatches}=await import(file('static/twin/neighbourhood/batch.js'));
function drawsFor(source,body){
 const material=new THREE.MeshStandardMaterial(),palette={wall:'#6b7a65',trim:'#eeeae1',roof:'#424449',door:'#191c1b'};
 const batch=createTypeBatches({assign:{probe:{type:'probe',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette}},records:[{id:'probe',outline:body.footprint}],height:()=>0,materialFor:()=>({material,colour:'#ffffff'})});
 try{batch.add({id:'probe'},{source,slots:Object.fromEntries(Object.entries(source).map(([k,g])=>[k,g.userData.slot])),dispose(){}});return batch.meshes.length;}
 finally{batch.dispose();material.dispose();}
}
for(const fit of [-1,0,1]){
 const delta=[fit*T.axisLimit(t,'x')*t.frontage_ft,0];
 const plan=T.stretchPlan(t.plan,t,delta),b=plan.buildings[0];plan.neighbourhoodType={template:t.id};
 for(const path of t.accent_finishes||[])path.reduce((v,k)=>v[k],plan).accent=true;
 const baked=await bakeType(plan,input.kit,'high');
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(baked.source).map(g=>new THREE.Mesh(g,material));
 const point=(x,y,z)=>new THREE.Vector3(x*ft,(z+b.base)*ft,-y*ft);
 const cast=(a,c)=>{const o=point(...a),d=point(...c).sub(o);return new THREE.Raycaster(o,d.clone().normalize(),0,d.length()).intersectObjects(meshes);};
 const roof=id=>b.roof.sections.find(s=>s.id===id);
 const front=roof('main-front'),rear=roof('main-rear'),garage=roof('garage-rear'),gf=roof('garage-front');
 const [left,street,join,ridge]=front.rect,back=rear.rect[3],right=garage.rect[2];
 try{
 await test('saltbox unequal eaves and forward ridge '+fit,()=>{
  assert.ok(front.plate-rear.plate>=7);assert.ok(ridge<(street+back)/2);
  assert.ok(Math.abs(R.sectionHeight(front,left,ridge)-R.sectionHeight(rear,left,ridge))<.00001);
 });
 await test('saltbox shared rear plane without slit or doubled roof '+fit,()=>{
  let probes=0, surfaceOffset;
  const roofJoin=garage.rect[0];
  for(let i=1;i<=30;i++){
   const y=garage.rect[1]+(back-garage.rect[1])*i/31,z=R.sectionHeight(rear,join,y);
   for(const dx of [-.12,-.04,-.002,.002,.04,.12]){
    const s=dx<0?rear:garage;
    assert.ok(Math.abs(R.sectionHeight(s,(s.rect[0]+s.rect[2])/2,y)-z)<.02);
    for(const a of [[roofJoin+dx,y,z+2],[roofJoin+dx,back+12,z-9]]){
     const hits=cast(a,[roofJoin+dx,y,z-.015]).filter(h=>h.object.geometry.userData.slot.slot==='roof');
     assert.ok(hits.length,'rear roof miss '+[fit,dx,y]);
     const near=hits.filter(h=>h.point.distanceTo(point(roofJoin+dx,y,z))<.4*ft);
     const distances=[...new Set(near.map(h=>h.distance.toFixed(5)))];
     assert.equal(distances.length,1,'one rear roof face '+[fit,dx,y]);probes++;
     const hit=near[0],actualY=-hit.point.z/ft;
     const offset=hit.point.y/ft-b.base-R.sectionHeight(rear,(rear.rect[0]+rear.rect[2])/2,actualY);
     surfaceOffset??=offset;
     assert.ok(Math.abs(offset-surfaceOffset)<.02,'rendered roof surfaces share one plane');
    }
   }
  }
  console.log('SALTBOX_PLANE '+JSON.stringify({fit,probes}));
 });
 await test('saltbox main gables and garage end close to every rake '+fit,()=>{
  for(const x of [left,join,right]){
   const start=x===right?gf.rect[1]:street,split=x===right?garage.rect[1]:ridge,end=back;
   for(let y=start+.35;y<end-.35;y+=.25){
    const s=x===right?(y<split?gf:garage):(y<split?front:rear),z=R.sectionHeight(s,x,y);
    for(const below of [.25,.5,1]){
     if(x===join&&y>gf.rect[1]&&z-below<R.sectionHeight(y<garage.rect[1]?gf:garage,x,y)+.15)continue;
     const sign=x===left?-1:1;
     assert.ok(cast([x+sign*1.5,y,z-below],[x-sign*.08,y,z-below]).length,'gable hole '+[fit,x,y,z-below]);
    }
   }
  }
 });
 await test('saltbox front apertures exposed and window stacks aligned '+fit,()=>{
  for(const o of b.openings.filter(o=>/^(front-|upper-front-|garage-door)/.test(o.id))){
   const w=b.walls.find(w=>w.id===o.wall),l=b.levels.find(l=>l.id===w.level),x=w.from[0]+o.at,y=w.from[1];
   const eye=5.5-b.base;
   const visible=[.27,.43,.68].some(u=>[.33,.49,.64,.79].some(v=>{
    const station=x+(u-.5)*o.width,z=l.elevation+o.sill+v*(o.head-o.sill);
    const [h]=cast([station,street-25,eye],[station,y+.15,z+(z-eye)*.15/(y-street+25)]);
    return h?.object.geometry.userData.partRanges?.some(r=>(r.openingId===o.id||r.pieceId?.endsWith(':'+o.id))&&h.faceIndex*3>=r.start&&h.faceIndex*3<r.start+r.count);
   }));
   assert.ok(visible,o.id+' street hit');
  }
  for(const n of [1,2,4,5]){
   const a=b.openings.find(o=>o.id==='front-'+n),c=b.openings.find(o=>o.id==='upper-front-'+n);
   assert.equal(a.at,c.at,'stack '+n);
  }
 });
 await test('saltbox dense street and rear junction grid '+fit,()=>{
  let probes=0;
  // Coordinates map through the same elastic fit as the trace, preserving the measured region.
  const mapx=x=>T.stretchPoints([[x-t.frontage_ft/2,0]],t,delta)[0][0];
  for(const behind of [false,true])for(const side of [-25,0,25])for(const close of [false,true]){
   for(let sx=behind?0:34;sx<=(behind?45:46);sx+=.4)for(let z=6;z<=24;z+=.4){
    const x=mapx(sx),y=behind?back:street,s= sx>38.4?(behind?garage:gf):(behind?rear:front);
    if(sx>38.4&&!behind&&z>R.sectionHeight(rear,x,gf.rect[1])-.35)continue;
    // Project each target onto the exposed envelope, excluding space above its rake.
    const targetY=sx>38.4&&!behind?gf.rect[1]:y;
    const top=R.sectionHeight(s,x,targetY);
    if(z>top-.35)continue;
    const sign=behind?1:-1,origin=[x+side,targetY+sign*(close?10:30),close?2:5.5-b.base];
    const target=[x,targetY-sign*.3,z];
    assert.ok(cast(origin,target).length,'junction hole '+[fit,behind,side,close,sx,z]);probes++;
   }
  }
  console.log('SALTBOX_GRID '+JSON.stringify({fit,probes}));
 });
 const triangles=Object.values(baked.source).reduce((n,g)=>n+(g.index?.count||g.attributes.position.count)/3,0);
 assert.ok(triangles<25000,'full-house triangle limit');
 console.log('SALTBOX_METRICS '+JSON.stringify({fit,triangles,draws:drawsFor(baked.source,b),materialGroups:Object.keys(baked.source).length}));
 }finally{material.dispose();baked.dispose();}
}
console.log(`${passed} saltbox checks passed; ${failed} failed`);process.exitCode=failed?1:0;
"""

def main():
    template=json.loads((ROOT/'static/twin/neighbourhood/templates/saltbox_a.json').read_text(encoding='utf-8'))
    code, output=run_node(DRIVER,dict(root=ROOT.as_posix(),kit=template_kit(),template=template),timeout=600,below_normal=True)
    print(output)
    return code

if __name__=='__main__':
    raise SystemExit(main())
