"""Independent elastic clearance assertions shared by the two real-build gates."""

CHECKS = r"""
// Photo-evidenced dimensions already below the derive rule at HEAD. These
// exact named exceptions stay fixed; a newly undersized authored gap fails.
const cornerExceptions={
 "garage-single-level-w0|garage-single|start": 1.5,
 "garage-single-level-w0|garage-single|end": 1.5,
 "garage-w0|garage-double|end": 0.9,
 "main-w2|bay-window-left|start": 0.6,
 "main-w2|bay-window-right|end": 0.6,
 "main-w6|porch-window-right|end": 1.9,
 "upper-w2|upper-pair-right|end": 1.9,
 "garage-w0|garage-1|start": 1.25,
 "garage-w0|garage-3|end": 1.25,
 "upper-w2|upper-pair|start": 1.5,
 "upper-w2|upper-pair|end": 1.5,
 "main-w1|wing-return|start": 0.5,
 "main-w1|wing-return|end": 0.5,
 "main-w4|entry-narrow|end": 0.75,
 "garage-w0|garage-left|start": 1.5,
 "garage-w0|garage-right|end": 1.5,
 "dormer-low-w0|dormer-two-light|start": 0.5,
 "dormer-low-w0|dormer-two-light|end": 0.5,
 "dormer-high-w0|dormer-triple|start": 1.5,
 "dormer-high-w0|dormer-triple|end": 1.5,
 "main-w0-1|front-door|start": 1.375,
 "main-w0-1|front-door|end": 1.875,
 "main-w0-1|entry-sidelight|end": 0.625,
 "garage-double-w0|garage-double-door|start": 1.25,
 "garage-double-w0|garage-double-door|end": 1.25,
 "entryupper-w0|tower-transom|start": 1.5,
 "entryupper-w0|tower-transom|end": 1.5,
 "main-w2|entry-sidelight|end": 1.5,
 "garage-w0|garage-door|start": 1.0,
 "garage-w0|garage-door|end": 0.0
};
const gapExceptions={
 "main-w2|bay-window-left|bay-window-right": 0.8,
 "main-w0|sidelight-left|front-door": 0.25,
 "main-w0|front-door|sidelight-right": 0.25,
 "main-w4|entry-sidelight-left|front-door": 0.25,
 "main-w4|front-door|entry-sidelight-right": 0.25,
 "main-w0-1|front-door|entry-sidelight": 0.5,
 "main-w0|living-narrow-left|living-wide": 0.25,
 "main-w0|living-wide|living-narrow-right": 0.25,
 "main-w2|front-door|entry-sidelight": 0.5
};
const evidenceMinimum=(exceptions,key,value,minimum)=>{
 if(value>=minimum-1e-6)return minimum;
 assert.ok(Object.hasOwn(exceptions,key),'unevidenced clearance exception '+key);
 assert.ok(Math.abs(value-exceptions[key])<1e-6,'evidenced clearance changed '+key);
 return exceptions[key];
};
const openingClearances=(before,after)=>{
 const len=w=>Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
 for(const w of after.walls){
  const old=before.walls.find(v=>v.id===w.id),rows=after.openings.filter(o=>o.wall===w.id).sort((a,b)=>a.at-b.at);
  const original=o=>before.openings.find(v=>v.id===o.id),derived=o=>o.id.startsWith('derived-');
  for(const o of rows){
   const prev=original(o),minimum=derived(o)?2:evidenceMinimum(cornerExceptions,w.id+'|'+o.id+'|start',prev.at-prev.width/2,2);
   assert.ok(o.at-o.width/2>=minimum-1e-6,w.id+' / '+o.id+' start corner');
   const end=derived(o)?2:evidenceMinimum(cornerExceptions,w.id+'|'+o.id+'|end',len(old)-prev.at-prev.width/2,2);
   assert.ok(len(w)-o.at-o.width/2>=end-1e-6,w.id+' / '+o.id+' end corner');
  }
  for(let i=1;i<rows.length;i++){
   const a=rows[i-1],b=rows[i],oa=original(a),ob=original(b);
   const minimum=derived(a)||derived(b)?1:evidenceMinimum(gapExceptions,w.id+'|'+a.id+'|'+b.id,ob.at-oa.at-(oa.width+ob.width)/2,1);
   assert.ok(b.at-a.at-(a.width+b.width)/2>=minimum-1e-6,w.id+' / '+a.id+' / '+b.id+' opening gap');
  }
 }
 const fixed=body=>{
  const rows=[];
  for(const kind of ['chimneys','fixtures','lights'])for(const v of body[kind]||[]){
   const size=v.size_ft||[v.size||0,v.size||0];
   if(v.rect)rows.push({id:v.id,r:v.rect});
   else if(v.at)rows.push({id:v.id,r:[...v.at.map((x,k)=>x-size[k]/2),...v.at.map((x,k)=>x+size[k]/2)]});
  }
  for(const p of body.porches)for(const c of p.columns)rows.push({id:p.id+'/'+c.id,r:[...c.at.map(v=>v-c.size/2),...c.at.map(v=>v+c.size/2)]});
  for(const s of body.roof.sections.filter(s=>s.dormer_of||/dormer/.test(s.roof_group||s.id)))rows.push({id:s.id,r:s.rect});
  return rows;
 };
 const oldFixed=fixed(before),newFixed=fixed(after),overlap=(a,b)=>[0,1].every(k=>a[k]<b[k+2]-1e-6&&a[k+2]>b[k]+1e-6);
 for(let i=0;i<oldFixed.length;i++){
  for(const k of [0,1])assert.ok(Math.abs((oldFixed[i].r[k+2]-oldFixed[i].r[k])-(newFixed[i].r[k+2]-newFixed[i].r[k]))<1e-6,oldFixed[i].id+' fixed size');
  for(let j=0;j<i;j++)if(!overlap(oldFixed[i].r,oldFixed[j].r))assert.ok(!overlap(newFixed[i].r,newFixed[j].r),oldFixed[i].id+' overlaps '+oldFixed[j].id);
 }
};
const protectedEdges=(body,zones)=>{
 const edge=(v,k,label)=>{for(const [a,b]of zones[k?'y':'x'])assert.ok(v<=a+1e-6||v>=b-1e-6,label+' edge in zone');};
 for(const s of body.roof.sections)for(const k of [0,1])for(const v of [s.rect[k],s.rect[k+2]])edge(v,k,s.id);
 for(const p of body.porches)for(const v of p.polygon)for(const k of [0,1])edge(v[k],k,p.id);
 for(const c of body.chimneys||[])for(const k of [0,1])for(const sign of [-1,1])edge(c.at[k]+sign*c.size_ft[k]/2,k,c.id);
 for(const o of body.openings.filter(o=>o.kind==='garage')){
  const w=body.walls.find(w=>w.id===o.wall),k=Math.abs(w.to[0]-w.from[0])>1e-6?0:1,l=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
  const ends=[-1,1].map(sign=>w.from[k]+(w.to[k]-w.from[k])*(o.at+sign*o.width/2)/l).sort((a,b)=>a-b);
  for(const [a,b]of zones[k?'y':'x'])assert.ok(b<=ends[0]+1e-6||a>=ends[1]-1e-6,o.id+' garage run in zone');
 }
};
// Aperture positions are affine in the fit delta. Bisection locates the first
// binding gap of the authored zones; derived records participate too.
const elasticOptimum=template=>{
 const before=template.plan.buildings[0];let lo=0,hi=.25;
 for(let i=0;i<40;i++){
  const s=(lo+hi)/2;
  try{
   for(const [axis,size]of [['x',template.frontage_ft],['y',template.depth_ft]])assert.ok(s*size<template.elastic[axis].reduce((n,[a,b])=>n+b-a,0));
   for(const x of [-1,0,1])for(const y of [-1,0,1])openingClearances(before,T.stretchPlan(template.plan,template,[x*s*template.frontage_ft,y*s*template.depth_ft]).buildings[0]);
   lo=s;
  }catch{hi=s;}
 }
 return lo;
};
"""
