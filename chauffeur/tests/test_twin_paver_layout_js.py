"""Pure lot-foot paver placement and joint clearance through the real Node module."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from test_twin_ground_js import PREFIX, ROOT

DRIVER = PREFIX + r"""
const {PAVER_DEFAULTS,MAX_PAVERS,paverSettings,paverEstimate,paverLayout}=await import(file('static/twin/paver_layout.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} near ${b}`);
const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
const area=p=>Math.abs(p.reduce((sum,a,i)=>{const b=p[(i+1)%p.length];return sum+a[0]*b[1]-a[1]*b[0];},0))/2;
const inside=(p,q)=>p.every((a,i)=>cross(a,p[(i+1)%p.length],q)>=-1e-8);
function intersection(a,b){
 let out=a;
 for(let i=0;i<b.length;i++){
  const c=b[i],d=b[(i+1)%b.length],input=out;out=[];
  input.forEach((q,j)=>{const p=input[(j+input.length-1)%input.length],u=cross(c,d,p),v=cross(c,d,q);
   if((u>=0)!==(v>=0))out.push(p.map((x,k)=>x+(q[k]-x)*u/(u-v)));
   if(v>=0)out.push(q);
  });
 }
 return area(out);
}
const {pathWidthAt,pathSamples}=await import(file('static/twin/path_shapes.js'));
// The local edge is the drawn, piecewise-linear sampled boundary. Check every
// stone edge too: corners alone miss a waist passing through a long stone.
const sampledHalf=path=>{
 const samples=pathSamples(path);
 return s=>{let i=1;while(i<samples.length-1&&samples[i].s<s)i++;
  const a=samples[i-1],b=samples[i],t=Math.max(0,Math.min(1,(s-a.s)/(b.s-a.s)));
  return a.half+(b.half-a.half)*t;};
};
const sliceExtent=(poly,s)=>{
 const ts=[];
 poly.forEach((a,i)=>{const b=poly[(i+1)%poly.length];
  if(Math.abs(a[0]-s)<1e-8)ts.push(a[1]);
  if((a[0]<s&&s<b[0])||(b[0]<s&&s<a[0]))ts.push(a[1]+(b[1]-a[1])*(s-a[0])/(b[0]-a[0]));
 });
 return ts.length?[Math.min(...ts),Math.max(...ts)]:null;
};
const waistFailures=[];
for(const [widths,width_blend,width_in] of [[[8,3,8],'straight',6],[[17,2,17],'smooth',3]])for(const edge of ['whole','cut']){
 const path={points:[[0,0],[10,0],[20,0]],width:4,widths,width_blend,pavers:{layout:'grid',edge,length_in:48,width_in,gap_in:0}};
 const half=sampledHalf(path),samples=pathSamples(path),ps=paverLayout(path).pavers;
 try{
  assert.ok(ps.length,'waist has stones');
  for(const p of ps){
   for(const [s,t] of p.polygon)assert.ok(s>=-1e-6&&s<=20+1e-6&&Math.abs(t)<=half(s)+1e-6,'piece vertex inside strip');
   for(const sample of samples){
    const extent=sliceExtent(p.polygon,sample.s);
    if(extent)assert.ok(extent[0]>=-sample.half-1e-6&&extent[1]<=sample.half+1e-6,`piece slice inside strip at ${sample.s}`);
   }
  }
 }catch(error){waistFailures.push(`${width_blend} ${edge}: ${error.message}`);}
}
assert.deepEqual(waistFailures,[]);
console.log('ok waist_slice_containment');
const smoothNarrow={points:[[0,0],[10,0],[20,0]],width:4,widths:[8,5,3],width_blend:'smooth',pavers:{layout:'grid',edge:'cut',length_in:24,width_in:24,gap_in:3}};
// Integrate the actual sampled strip independently, including candidates that
// disappeared entirely. Group fragments by the original stone's lattice id.
const clippedArea=(path,p)=>{
 const half=sampledHalf(path),[length,width]=p.size,[s,t]=p.centre;
 const low=Math.max(0,s-length/2),high=Math.min(20,s+length/2),ds=(high-low)/200;
 let result=0;
 for(let i=0;i<200;i++){
  const h=half(low+(i+.5)*ds);
  result+=Math.max(0,Math.min(t+width/2,h)-Math.max(t-width/2,-h))*ds;
 }
 return result;
};
const hull=points=>{
 const sorted=points.slice().sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
 const chain=ps=>{const out=[];for(const p of ps){while(out.length>1&&cross(out.at(-2),out.at(-1),p)<=1e-10)out.pop();out.push(p);}return out.slice(0,-1);};
 return [...chain(sorted),...chain(sorted.slice().reverse())];
};
const smoothFlare={...smoothNarrow,widths:[4,4,10]};
const areaFailures=[];
for(const [name,path] of [['narrow',smoothNarrow],['flare square',smoothFlare],['flare long',{...smoothFlare,pavers:{...smoothFlare.pavers,length_in:48,width_in:12,gap_in:0}}]]){
 const emitted=paverLayout(path).pavers;
 const candidates=paverLayout({...path,width:Math.max(...path.widths),widths:undefined}).pavers;
 try{
  let edgeStones=0;
  for(const p of candidates){
   const expected=clippedArea(path,p),full=p.size[0]*p.size[1],pieces=emitted.filter(q=>q.index===p.index),actual=pieces.reduce((sum,q)=>sum+area(q.polygon),0);
   if(expected<full/10-1e-6){near(actual,0);continue;}
   assert.ok(Math.abs(actual-expected)<=expected*.01,`${name} stone ${p.centre}: ${actual} vs ${expected}`);
   if(expected<full-1e-6)edgeStones++;
   for(let i=0;i<pieces.length;i++){
    const poly=pieces[i].polygon;
    assert.ok(poly.every((a,k)=>cross(a,poly[(k+1)%poly.length],poly[(k+2)%poly.length])>=-1e-8),'render pieces stay convex');
    for(let j=0;j<i;j++)assert.ok(area(hull([...poly,...pieces[j].polygon]))>area(poly)+area(pieces[j].polygon)+1e-8,'adjacent convex fragments must merge');
   }
  }
  assert.ok(edgeStones>=4,'area checks include edge stones');
  if(name==='narrow')for(const s of [7.75,16.75,19])for(const t of [-2.25,2.25])assert.ok(emitted.some(p=>Math.abs(p.centre[0]-s)<1e-6&&Math.abs(p.centre[1]-t)<1e-6),`keep narrow edge stone ${s},${t}`);
 }catch(error){areaFailures.push(error.message);}
}
assert.deepEqual(areaFailures,[]);
console.log('ok smooth_edge_stone_area_and_convex_merges');
const narrowStones=paverLayout(smoothNarrow).pavers,narrowHalf=sampledHalf(smoothNarrow);
assert.ok(narrowStones.length);
for(const p of narrowStones){
 p.polygon.forEach(([s,t])=>assert.ok(s>=-1e-8&&s<=20+1e-8&&Math.abs(t)<=narrowHalf(s)+1e-8,'Smooth cut vertex follows local edge'));
 const touches=p.polygon.some(([s,t])=>s<1e-7||s>20-1e-7||Math.abs(Math.abs(t)-narrowHalf(s))<1e-7);
 if(!touches)near(area(p.polygon),p.size[0]*p.size[1]);
}
// A stone spanning many samples in the middle stays a single full rectangle.
assert.ok(narrowStones.some(p=>p.centre[0]>4&&p.centre[0]<16&&area(p.polygon)>3.999999),'no sample-line splits through interior stones');
for(const edge of ['cut','whole'])for(const rotation of [0,17,45]){
 const waist={...smoothNarrow,widths:[8,3,8],pavers:{...smoothNarrow.pavers,edge,rotation,length_in:48,width_in:12,gap_in:0}},half=sampledHalf(waist),ps=paverLayout(waist).pavers;
 assert.ok(ps.length,'waist has stones');
 for(const p of ps)for(let i=0;i<p.polygon.length;i++){
  assert.ok(cross(p.polygon[i],p.polygon[(i+1)%p.polygon.length],p.polygon[(i+2)%p.polygon.length])>=-1e-8,'cut pieces remain convex for stone rendering and joints');
  const a=p.polygon[i],b=p.polygon[(i+1)%p.polygon.length],steps=Math.ceil(Math.hypot(b[0]-a[0],b[1]-a[1])/.1);
  for(let j=0;j<=steps;j++){
   const s=a[0]+(b[0]-a[0])*j/steps,t=a[1]+(b[1]-a[1])*j/steps;
   assert.ok(s>=-1e-7&&s<=20+1e-7&&Math.abs(t)<=half(s)+1e-7,`${edge} waist edge at ${s},${t}`);
  }
 }
}
console.log('ok smooth_cuts_and_waist_edges');
const waistWitness={...smoothNarrow,widths:[8,3,8],pavers:{...smoothNarrow.pavers,edge:'whole',length_in:48,width_in:8.4,gap_in:0}};
const witnessHalf=sampledHalf(waistWitness),witness=[[8,1.05],[12,1.05],[12,1.75],[8,1.75]];
assert.ok(witness.every(([s,t])=>t<witnessHalf(s)),'witness corners all fit');
assert.ok(inside(witness,[10,witnessHalf(10)]),'waist sample enters the witness stone');
const isWitness=p=>Math.abs(p.centre[0]-10)<1e-7&&Math.abs(p.centre[1]-1.4)<1e-7;
assert.ok(!paverLayout(waistWitness).pavers.some(isWitness),'Whole rejects a waist crossing despite fitting corners');
assert.ok(paverLayout({...waistWitness,pavers:{...waistWitness.pavers,edge:'cut'}}).pavers.some(isWitness),'Cut retains the clipped waist stone');
const taper={points:[[0,0],[10,0],[20,0]],width:4,widths:[8,2,8],width_blend:'straight',pavers:{layout:'grid',edge:'whole',length_in:12,width_in:12,gap_in:0}};
for(const edge of ['whole','cut']){
 const h={...taper,pavers:{...taper.pavers,edge}},ps=paverLayout(h).pavers,half=s=>pathWidthAt(h).widthAt(s)/2;
 assert.ok(ps.length);
 ps.forEach(p=>p.polygon.forEach(([s,t])=>assert.ok(s>=-1e-8&&s<=20+1e-8&&Math.abs(t)<=half(s)+1e-8,edge+' local edge')));
 if(edge==='cut')for(const end of [0,20])assert.ok(ps.some(p=>p.polygon.some(([s,t])=>Math.abs(s-end)<1e-8&&Math.abs(Math.abs(t)-half(s))<1e-8)),'cut reaches each wide end');
}
near(paverEstimate(taper),100);
const unequal={...taper,points:[[0,0],[5,0],[20,0]],widths:[8,2,4]};
near(paverEstimate(unequal),70);
const {yardPaverLayout}=await import(file('static/twin/paver_path.js'));
const cachedPath=structuredClone(taper),beforeWidths=yardPaverLayout(cachedPath);
cachedPath.widths=[4,2,4];
assert.notDeepEqual(yardPaverLayout(cachedPath),beforeWidths,'point widths invalidate the shared paver cache');
const beforeBlend=yardPaverLayout(cachedPath);cachedPath.width_blend='smooth';
assert.notEqual(yardPaverLayout(cachedPath),beforeBlend,'blend changes invalidate the shared paver cache');
const path={points:[[0,0],[20,0]],width:6,pavers:{layout:'grid',length_in:24,width_in:24,gap_in:3}};
const layout=(pavers={},other={})=>paverLayout({...path,...other,pavers:{...path.pavers,...pavers}});
const inStrip=(p,width=6,length=20)=>p.polygon.every(([x,y])=>x>=-1e-6&&x<=length+1e-6&&Math.abs(y)<=width/2+1e-6);
const noOverlap=(ps,fraction)=>{for(let i=0;i<ps.length;i++)for(let j=0;j<i;j++)assert.ok(intersection(ps[i].polygon,ps[j].polygon)<=fraction*Math.min(area(ps[i].polygon),area(ps[j].polygon))+1e-4,`overlap ${i},${j}`);};
const grid=layout();assert.equal(grid.pavers.length,18,'straight_grid: nine rows, two across');
for(const p of grid.pavers){assert.equal(p.polygon.length,4);assert.ok(inStrip(p));p.polygon.forEach((a,i)=>near(Math.hypot(...a.map((v,k)=>v-p.polygon[(i+1)%4][k])),2));}
const rows=[...new Set(grid.pavers.map(p=>p.centre[0]))];for(let i=1;i<rows.length;i++)near(rows[i]-rows[i-1],27/12);
console.log('ok straight_grid');
const stepping=layout({layout:'stepping'},{width:10});assert.equal(stepping.pavers.length,9);stepping.pavers.forEach((p,i)=>{near(p.centre[1],0);if(i)near(p.centre[0]-stepping.pavers[i-1].centre[0],27/12);});
console.log('ok stepping_ignores_width');
const narrow=layout({edge:'whole'},{width:1});assert.equal(narrow.pavers.length,9);narrow.pavers.forEach(p=>near(p.centre[1],0));
const narrowCut=layout({edge:'cut'},{width:1});assert.ok(narrowCut.pavers.length);narrowCut.pavers.forEach(p=>assert.ok(inStrip(p,1)));
const oversized={points:[[0,0],[20,0]],width:2.5,pavers:{layout:'grid',edge:'whole',length_in:24,width_in:36,gap_in:3}};
const oversizedRow=paverLayout(oversized);
assert.equal(oversizedRow.pavers.length,9);
assert.deepEqual(paverLayout({...oversized,width:2,widths:[1.5,2.5]}),oversizedRow,'varying narrow path keeps the same oversized Whole row');
console.log('ok at_least_one_across');
const bond=layout({layout:'running_bond'}).pavers,bondRows=[...new Set(bond.map(p=>p.centre[0]))];
for(let i=1;i<bondRows.length;i++){const first=s=>Math.min(...bond.filter(p=>p.centre[0]===s).map(p=>p.centre[1]));near(Math.abs(first(bondRows[i])-first(bondRows[i-1])),27/24);}
console.log('ok running_bond_offset');
const cut=layout({layout:'diagonal',edge:'cut'});assert.ok(cut.pavers.length);assert.ok(cut.pavers.some(p=>p.polygon.length!==4));
cut.pavers.forEach(p=>{assert.ok(inStrip(p));assert.ok(area(p.polygon)>=.4-1e-6);});
console.log('ok cut_clips');
const whole=layout({layout:'diagonal',edge:'whole'});assert.ok(whole.pavers.length);whole.pavers.forEach(p=>{assert.equal(p.polygon.length,4);assert.ok(inStrip(p));});
console.log('ok whole_keeps_whole');
for(const rotation of [0,17,-45]){
 const ps=layout({layout:'herringbone',length_in:16,width_in:8,gap_in:.5,rotation}).pavers;assert.ok(ps.length>10);
 assert.ok(ps.some(p=>Math.abs(Math.sin(p.angle-ps[0].angle))>.99),'both orientations');
 ps.forEach(p=>{assert.equal(p.polygon.length,4);const sides=p.polygon.map((a,i)=>Math.hypot(...a.map((v,k)=>v-p.polygon[(i+1)%4][k]))).sort((a,b)=>a-b);near(sides[0],8/12);near(sides[3],16/12);near(Math.sin(2*(p.angle-ps[0].angle)),0);});noOverlap(ps,0);
}
for(const [length_in,width_in,gap_in] of [[17,10,0],[8,16,.5]])noOverlap(layout({layout:'herringbone',length_in,width_in,gap_in}).pavers,0);
assert.deepEqual(layout({layout:'herringbone'}),grid,'square herringbone falls back to grid');
console.log('ok herringbone');
for(const shape of [{smooth:true,corner:'rounded',radius:3},{corner:'rounded',radius:3},{corner:'mitred'}]){
 const ps=layout({}, {...shape,points:[[0,0],[10,0],[10,10]]}).pavers;assert.ok(ps.length);noOverlap(ps,.1);
}
console.log('ok curve_no_overlap');
near(grid.jointWidth,.25);assert.ok(grid.joints.some(([a,b])=>Math.abs(a[0]-b[0])<1e-6));assert.ok(grid.joints.some(([a,b])=>Math.abs(a[1]-b[1])<1e-6));
const curvedSteps=layout({layout:'stepping',length_in:12,width_in:8},{points:[[0,0],[10,0],[10,10]],smooth:true});
assert.ok(curvedSteps.joints.some(([a,b])=>Math.abs(a[0]-b[0])>1e-4&&Math.abs(a[1]-b[1])>1e-4),'joints follow a bend between nonparallel stones');
for(const result of [grid,cut,curvedSteps,layout({layout:'herringbone',length_in:16,width_in:8,gap_in:.5}),layout({}, {points:[[0,0],[10,0],[10,10]],corner:'rounded',radius:3})]){
 assert.ok(result.joints.length);for(const [a,b] of result.joints)for(const t of [0,.25,.5,.75,1])assert.ok(result.pavers.every(p=>!inside(p.polygon,a.map((v,k)=>v+(b[k]-v)*t))),'joint stays outside stones');
}
console.log('ok joints_in_gaps');
const huge={...path,points:[[0,0],[100,0]],width:4,pavers:{length_in:2,width_in:2,gap_in:0}};
assert.equal(paverEstimate(huge),14400);assert.ok(paverEstimate(huge)>MAX_PAVERS);assert.throws(()=>paverLayout(huge),/Use larger pavers or a shorter path\./);
near(paverEstimate({...path,pavers:{layout:'stepping'}}),Math.ceil(20*2/(2.25*2.25)));
console.log('ok estimate');
assert.deepEqual(paverLayout({points:[[0,0],[5,0]],width:3}),{pavers:[],joints:[],jointWidth:0});
assert.equal(paverSettings({...path,pavers:null}),null);assert.deepEqual(paverSettings({...path,pavers:{}}),PAVER_DEFAULTS);
assert.deepEqual(layout(),grid,'deterministic');assert.deepEqual(layout({gap_in:0}).joints,[]);
console.log('ok none_without_field');
"""


def run():
    with tempfile.TemporaryDirectory(prefix='chauffeur_paver_') as directory:
        driver, data = Path(directory) / 'driver.mjs', Path(directory) / 'input.json'
        driver.write_text(DRIVER, encoding='utf-8')
        data.write_text(json.dumps({'root': ROOT.as_posix()}), encoding='utf-8')
        result = subprocess.run([shutil.which('node'), str(driver), str(data)], capture_output=True, text=True, timeout=60)
        print(result.stdout, end='')
        assert result.returncode == 0, result.stderr


if __name__ == '__main__':
    run()
