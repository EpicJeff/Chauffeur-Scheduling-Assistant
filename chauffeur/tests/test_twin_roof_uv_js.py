"""Real buildTwin roof UVs: one foot along eaves and true uphill, per plane."""
import sys
from twin_house_pieces_rig import test

DRIVER = r"""
const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0);
const sub=(a,b)=>a.map((v,i)=>v-b[i]);
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const close=(a,b,label)=>assert.ok(Math.abs(a-b)<1e-3,`${label}: ${a} != ${b}`);
// The real generator merges skins with trim/undersides. Select upward sloped
// triangles, then group by geometric plane independently of its mesh batching.
function roofPlanes(t) {
  const planes=[];
  t.root.traverse(o=>{
    if(!o.isMesh||o.layers.isEnabled(31)||o.material.name!=='roof')return;
    const g=o.geometry,p=g.attributes.position,uv=g.attributes.uv;
    const ids=g.index?.array||Array.from({length:p.count},(_,i)=>i);
    for(let i=0;i<ids.length;i+=3){
      const vs=Array.from(ids.slice(i,i+3),j=>({p:[p.getX(j),-p.getZ(j),p.getY(j)],uv:[uv.getX(j),uv.getY(j)]}));
      const a=sub(vs[1].p,vs[0].p),b=sub(vs[2].p,vs[0].p),raw=cross(a,b),len=Math.hypot(...raw);
      if(len<1e-8)continue;
      const n=raw.map(v=>v/len),h=Math.hypot(n[0],n[1]);
      if(n[2]<=.02||h<Math.sin(2*Math.PI/180))continue;
      const offset=dot(n,vs[0].p);
      let plane=planes.find(q=>Math.hypot(...sub(q.n,n))<1e-5&&Math.abs(q.offset-offset)<1e-4);
      if(!plane){plane={n,offset,triangles:[]};planes.push(plane);}
      plane.triangles.push(vs);
    }
  });
  return planes;
}
function check(t,label,expected) {
  const planes=roofPlanes(t);assert.equal(planes.length,expected,label+' plane count');
  for(const {n,triangles} of planes){
    const h=Math.hypot(n[0],n[1]),d=[n[0]/h,n[1]/h];
    // Clockwise perpendicular to downhill agrees with neighbourhood shells.
    const e=[d[1],-d[0],0],up=[-d[0]*n[2],-d[1]*n[2],h];
    const vertices=triangles.flat(),minZ=Math.min(...vertices.map(v=>v.p[2]));
    for(const v of vertices.filter(v=>Math.abs(v.p[2]-minZ)<1e-4))close(v.uv[1],0,label+' eave V');
    for(const vs of triangles){
      const edges=[sub(vs[1].p,vs[0].p),sub(vs[2].p,vs[0].p)];
      const [a,b]=edges.map(p=>[dot(p,e),dot(p,up)]),det=a[0]*b[1]-a[1]*b[0];
      assert.ok(Math.abs(det)>1e-8,label+' nondegenerate tangent frame');
      for(let channel=0;channel<2;channel++){
        const [du,dv]=[1,2].map(i=>vs[i].uv[channel]-vs[0].uv[channel]);
        close((du*b[1]-dv*a[1])/det,channel===0?1:0,label+' eave gradient '+channel);
        close((a[0]*dv-b[0]*du)/det,channel===1?1:0,label+' true uphill gradient '+channel);
      }
    }
    // Coplanar triangles cannot restart courses on a triangulation diagonal.
    const origin=vertices[0];
    for(const v of vertices){const delta=sub(v.p,origin.p);
      close(v.uv[0]-origin.uv[0],dot(delta,e),label+' continuous U');
      close(v.uv[1]-origin.uv[1],dot(delta,up),label+' continuous V');}
  }
}
let failed=0,passed=0;
for(const [label,extra,expected] of [
  ['gable X',{ridge:'x'},2],['gable Y',{ridge:'y'},2],
  ['hip',{kind:'hip'},4],['shed',{kind:'shed',low_side:'y0'},1],
  ['gambrel',{gambrel:{break_ft:4,lower_pitch:18}},4],
  ['rotated 30 degrees',{roof_frame:{origin:[4,7],angle:Math.PI/6}},2],
]){
  try {const p=house();p.buildings[0].walls=[];p.buildings[0].rooms=[];
    p.buildings[0].roof.sections=[{...section,overhang:1,...extra}];
    // No seam geometry or random-offset material: assert the base UV channel.
    const k=structuredClone(kit);k.materials.roof={asset:'bitumen',color:'#4a4a48'};
    const t=buildTwin(p,k,'high',{viewing:true});await t.ready;check(t,label,expected);
    passed++;console.log('PASS '+label);
  }catch(e){failed++;console.error('FAIL '+label+': '+e.message);}
}
console.log(`${passed}/${passed+failed} passed`);
assert.equal(failed,0,'all real roof projections');
for(const [label,extra] of [['flat',{kind:'flat',pitch:0}],['near-flat',{kind:'shed',low_side:'y0',pitch:.2}]]){
  const p=house();p.buildings[0].walls=[];p.buildings[0].rooms=[];
  p.buildings[0].roof.sections=[{...section,...extra}];
  const k=structuredClone(kit);k.materials.roof={asset:'bitumen',color:'#4a4a48'};
  const t=buildTwin(p,k,'high',{viewing:true});await t.ready;
  let count=0;
  t.root.traverse(o=>{
    if(!o.isMesh||o.layers.isEnabled(31)||o.material.name!=='roof')return;
    const {position:p,normal:n,uv}=o.geometry.attributes;
    for(let i=0;i<p.count;i++)if(n.getY(i)>.99){
      close(uv.getX(i),p.getX(i),label+' keeps plan U');
      close(uv.getY(i),-p.getZ(i),label+' keeps plan V');count++;
    }
  });
  assert.ok(count>0,label+' inspected real top vertices');console.log('PASS '+label+' unchanged');
}
"""

if __name__ == '__main__':
    sys.exit(test(DRIVER))
