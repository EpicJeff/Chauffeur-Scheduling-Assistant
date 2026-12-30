"""Independent elastic clearance assertions shared by the two real-build gates."""

CHECKS = r"""
const {porchStairFootprint}=await import(file('static/twin/porch_stairs.js'));
// Photo-evidenced dimensions already below the derive rule at HEAD. These
// exact named exceptions stay fixed; a newly undersized authored gap fails.
const cornerExceptions={
 // Prairie photo-measured casing corners; fixed frontage.
 "prairie_a|front-dormer-w0|dormer-ribbon|start": 1.780000000,
 "prairie_a|front-dormer-w0|dormer-ribbon|end": 1.780000000,
 // Supplied Modern Prairie casing measurements on rigid front wall segments.
 "modern_prairie_a|main-w0|lower-left-1|start": 1.680000000,
 "modern_prairie_a|main-w0|lower-left-2|end": 1.380000000,
 "modern_prairie_a|main-w1|brick-window|end": 1.880000000,
 "modern_prairie_a|upper-w0|upper-left|start": 1.680000000,
 "modern_prairie_a|upper-w0|upper-left|end": 1.180000000,
 "modern_prairie_a|upper-w1|gable-middle-left|start": 0.030000000,
 "modern_prairie_a|upper-w1|gable-middle-left|end": 0.730000000,
 "modern_prairie_a|upper-w2|gable-middle-right|start": 0.680000000,
 "modern_prairie_a|wing-w0|front-entry|start": 1.150000000,
 "modern_prairie_a|wing-w0|front-entry|end": 1.750000000,
 "transitional_d|garage-w0|front-garage|end": 0.800000000,
 "transitional_d|upper-w4|upper-right|start": 1.980000000,
 // Photo-measured transitional casing jambs; rigid frontage.
 "transitional_a|main-w0|lower-left-1|start": 1.600000000,
 "transitional_a|main-w0|front-entry|end": 0.200000000,
 "transitional_a|main-w4|lower-right|start": 1.880000000,
 "transitional_a|upper-w0|upper-left-1|start": 1.600000000,
 "transitional_a|upper-w0|upper-left-3|end": 0.575000000,
 // Photographed farmhouse corner panes and recessed entry jamb.
 "farmhouse_a|main-w0|front-picture|start": 1.680000000,
 "farmhouse_a|main-w0|front-picture|end": 1.980000000,
 "farmhouse_a|main-w0|front-transom|start": 1.680000000,
 "farmhouse_a|main-w0|front-transom|end": 1.980000000,
 "farmhouse_a|main-w1|right-cut-window|start": 1.151909500,
 "farmhouse_a|main-w1|right-cut-window|end": 1.151909535,
 "farmhouse_a|main-w9|left-cut-window|start": 1.277220500,
 "farmhouse_a|main-w9|left-cut-window|end": 1.277220511,
 "farmhouse_a|main-w7|front-entry|end": 0.650000000,
 // Foursquare bay widths (1.3 ft) are estimates to fit the shallow bay facets.
 "foursquare_a|main-w2|main-bay-window|start": .552081528,
 "foursquare_a|main-w2|main-bay-window|end": .552081528,
 "foursquare_a|upper-w2|upper-bay-window|start": .552081528,
 "foursquare_a|upper-w2|upper-bay-window|end": .552081528,
 // Measured foursquare jambs; all front units stay rigid.
 "foursquare_a|front-dormer-w0|dormer-0|start": 1.180000000,
 "foursquare_a|front-dormer-w0|dormer-2|end": 1.130000000,
 // Photographed entry jambs and front pair; these stay rigid.
 "tudor_revival_a|main-w2|front-entry|start": 1.95000000,
 "tudor_revival_a|main-w2|entry-window|end": 1.57000000,
 "bungalow_a|front-dormer-w0|dormer-left|start": 1.325,
 "bungalow_a|front-dormer-w0|dormer-right|end": 1.175,
 // The shallow Cape Cod entry and dormer windows have narrow photographed jambs.
 "cape_cod_a|main-w3|front-entry|start": .75,
 "cape_cod_a|main-w3|front-entry|end": .25,
 "cape_cod_a|left-dormer-w0|left-dormer-window|start": 1.22,
 "cape_cod_a|left-dormer-w0|left-dormer-window|end": 1.22,
 "cape_cod_a|right-dormer-w0|right-dormer-window|start": 1.145,
 "cape_cod_a|right-dormer-w0|right-dormer-window|end": 1.145,
 "dutch_colonial_a|main-w1|side-front|start": 1.83,
 "dutch_colonial_a|front-dormer-w0|dormer-left|start": 1.88,
 "dutch_colonial_a|front-dormer-w0|dormer-right|end": 1.73,
 // The shingle cottage wraps glazing around two short bay facets. Its
 // recessed entry and balcony retain the narrow jambs in the photo.
 "shingle_cottage_b|main-w2|front-entry|start": 1.05,
 "shingle_cottage_b|main-w2|entry-sidelight|end": 1.63,
 "shingle_cottage_b|main-w2|entry-arch|start": .84,
 "shingle_cottage_b|main-w2|entry-arch|end": .74,
 "shingle_cottage_b|upper-w2|balcony-left|start": 1.625,
 "shingle_cottage_b|main-w5|bay-left-low|start": .52,
 "shingle_cottage_b|main-w5|bay-left-low|end": .53182845,
 "shingle_cottage_b|main-w6|bay-main-low|start": .825,
 "shingle_cottage_b|main-w6|bay-main-low|end": .825,
 "shingle_cottage_b|main-w7|bay-right-low|start": .52,
 "shingle_cottage_b|main-w7|bay-right-low|end": .53182845,
 "shingle_cottage_b|upper-w9|bay-left-high|start": .52,
 "shingle_cottage_b|upper-w9|bay-left-high|end": .53182845,
 "shingle_cottage_b|upper-w10|bay-main-high|start": .825,
 "shingle_cottage_b|upper-w10|bay-main-high|end": .825,
 "shingle_cottage_b|upper-w11|bay-right-high|start": .52,
 "shingle_cottage_b|upper-w11|bay-right-high|end": .53182845,
 // The photographed door sits immediately beside the projecting gable.
 "ranch_b|main-w2|front-entry|start": .85,
 // Hollin Hills carries its glazing to the outer posts of the window walls.
 "mid_century_b|main-w0|lower-seven-tall|start": .33,
 "mid_century_b|main-w0|lower-seven-short|start": .33,
 "mid_century_b|main-w0|lower-right-tall|end": .33,
 "mid_century_b|main-w0|lower-right-short|end": .33,
 "mid_century_b|upper-w0|upper-right-tall|end": .33,
 "mid_century_b|upper-w0|upper-right-short|end": .33,
 // The Eichler has narrow garage jambs and a nearly continuous court screen.
 "mid_century_a|garage-w0|garage|start": 1.1,
 "mid_century_a|garage-w0|garage|end": 1.1,
 "mid_century_a|main-w0|clerestory|start": 1.3,
 "mid_century_a|main-w0|clerestory|end": 1.3,
 "mid_century_a|main-w2|court-entry|start": .425,
 "mid_century_a|main-w2|court-glass|end": .425,
 // The photographed bay glazing occupies most of each short facet.
 "raised_ranch_a|upper-w2|small-bay-west|start": 0.77,
 "raised_ranch_a|upper-w2|small-bay-west|end": 0.7655339,
 "raised_ranch_a|upper-w3|small-bay-centre|start": 1.25,
 "raised_ranch_a|upper-w3|small-bay-centre|end": 1.25,
 "raised_ranch_a|upper-w4|small-bay-east|start": 0.77,
 "raised_ranch_a|upper-w4|small-bay-east|end": 0.7655339,
 "raised_ranch_a|upper-w6|entry-right-sidelight|end": 1.9,
 "raised_ranch_a|upper-w6|entry-transom|end": 1.9,
 "raised_ranch_a|upper-w8|right-bay-west|start": 0.87,
 "raised_ranch_a|upper-w8|right-bay-west|end": 0.8726407,
 "raised_ranch_a|upper-w8|right-bay-west-transom|start": 0.87,
 "raised_ranch_a|upper-w8|right-bay-west-transom|end": 0.8726407,
 "raised_ranch_a|upper-w9|right-bay-centre|start": 1.75,
 "raised_ranch_a|upper-w9|right-bay-centre|end": 1.75,
 "raised_ranch_a|upper-w9|right-bay-centre-transom|start": 1.75,
 "raised_ranch_a|upper-w9|right-bay-centre-transom|end": 1.75,
 "raised_ranch_a|upper-w10|right-bay-east|start": 0.87,
 "raised_ranch_a|upper-w10|right-bay-east|end": 0.8726407,
 "raised_ranch_a|upper-w10|right-bay-east-transom|start": 0.87,
 "raised_ranch_a|upper-w10|right-bay-east-transom|end": 0.8726407,
 "raised_ranch_b|main-w0-1|front-entry|start": .75,
 // The photo shows about 1.4 ft beside the right garage.
 "raised_ranch_b|main-w0-1|garage-right|end": 1.3,
 // The full-width porch entry sits tight to the projecting bay. The
 // Pleasant Street garage has two 9 ft doors on a 22.6 ft carrier.
 "contemporary_farmhouse_a|main-w0|yellow-entry|end": 0.75,
 "contemporary_farmhouse_c|garage-w0|left-carriage|start": 1.5,
 "contemporary_farmhouse_c|garage-w0|right-carriage|end": 1.6,
 "suburban_1990s_a|garage-single-level-w0|garage-single|start": 1.5,
 "suburban_1990s_a|garage-single-level-w0|garage-single|end": 1.5,
 "suburban_1990s_a|garage-w0|garage-double|end": 0.9,
 "suburban_1990s_a|main-w2|bay-window-left|start": 0.6,
 "suburban_1990s_a|main-w2|bay-window-right|end": 0.6,
 "suburban_1990s_a|main-w6|porch-window-right|end": 1.9,
 "suburban_1990s_a|upper-w2|upper-pair-right|end": 1.9,
 "suburban_1990s_b|garage-w0|garage-1|start": 1.25,
 "suburban_1990s_b|garage-w0|garage-3|end": 1.25,
 "suburban_1990s_b|upper-w2|upper-pair|start": 1.5,
 "suburban_1990s_b|upper-w2|upper-pair|end": 1.5,
 "suburban_1990s_c|main-w1|wing-return|start": 0.5,
 "suburban_1990s_c|main-w1|wing-return|end": 0.5,
 "suburban_1990s_c|main-w4|entry-narrow|end": 0.75,
 "suburban_1990s_c|garage-w0|garage-left|start": 1.5,
 "suburban_1990s_c|garage-w0|garage-right|end": 1.5,
 "suburban_1990s_c|dormer-low-w0|dormer-two-light|start": 0.5,
 "suburban_1990s_c|dormer-low-w0|dormer-two-light|end": 0.5,
 "suburban_1990s_c|dormer-high-w0|dormer-triple|start": 1.5,
 "suburban_1990s_c|dormer-high-w0|dormer-triple|end": 1.5,
 "suburban_1990s_d|main-w0-1|front-door|start": 1.375,
 "suburban_1990s_d|main-w0-1|front-door|end": 1.875,
 "suburban_1990s_d|main-w0-1|entry-sidelight|end": 0.625,
 "suburban_1990s_d|garage-double-w0|garage-double-door|start": 1.25,
 "suburban_1990s_d|garage-double-w0|garage-double-door|end": 1.25,
 "suburban_1990s_d|entryupper-w0|tower-transom|start": 1.5,
 "suburban_1990s_d|entryupper-w0|tower-transom|end": 1.5,
 "suburban_1990s_e|main-w2|entry-sidelight|end": 1.5,
 "suburban_1990s_e|garage-w0|garage-door|start": 1.0,
 "suburban_1990s_e|garage-w0|garage-door|end": 0.0,
 // The Lancaster garage fills its 18.5 ft carrier, and the entry door is tight
 // to the right return. Fixed frontage preserves all three visible margins.
 "suburban_garage_b|garage-w0|garage-double|start": 1.5,
 "suburban_garage_b|garage-w0|garage-double|end": 1.0,
 "suburban_garage_b|main-w0|entry-door|end": 0.4,
 // The photographed porch-window pairs sit close to their fixed-width bay ends.
 "craftsman_c|main-w2|porch-square-left|start": 1.1,
 "craftsman_c|upper-w2|upper-porch-left|start": 0.85,
 "craftsman_c|upper-w2|upper-porch-right|end": 1.45
};
const gapExceptions={
 // Prairie paired units and the measured entry sidelight.
 "prairie_a|main-w0|front-entry|entry-sidelight": 0.780000000,
 "prairie_a|upper-w0|upper-left-1|upper-left-2": 0.560000000,
 "prairie_a|upper-w0|upper-right-1|upper-right-2": 0.560000000,

 // Shared casing of the photographed entry and dormer bank.
 "foursquare_a|main-w0|entry-sidelight-left|front-entry": 0.325000000,
 "foursquare_a|main-w0|front-entry|entry-sidelight-right": 0.325000000,
 "foursquare_a|front-dormer-w0|dormer-0|dormer-1": 0.810000000,
 "foursquare_a|front-dormer-w0|dormer-1|dormer-2": 0.810000000,
 "bungalow_a|front-dormer-w0|dormer-left|dormer-right": .6,
 // The centre entry has a shared casing and narrow sidelights.
 "dutch_colonial_a|main-w0|entry-sidelight-left|front-entry": .56,
 "dutch_colonial_a|main-w0|front-entry|entry-sidelight-right": .56,
 "shingle_cottage_b|main-w2|front-entry|entry-sidelight": .28,
 "mid_century_b|main-w0|lower-seven-tall|glass-entry": .205,
 "mid_century_b|main-w0|lower-seven-short|glass-entry": .205,
 "mid_century_b|main-w0|glass-entry|lower-right-tall": .185,
 "mid_century_b|main-w0|glass-entry|lower-right-short": .185,
 "mid_century_b|upper-w0|upper-left-tall|upper-right-tall": .38,
 "mid_century_b|upper-w0|upper-left-short|upper-right-short": .38,
 "mid_century_a|main-w2|court-entry|court-glass": .15,
 "raised_ranch_b|main-w0-1|garage-left|garage-right": .75,
 "suburban_1990s_a|main-w2|bay-window-left|bay-window-right": 0.8,
 "suburban_1990s_b|main-w0|sidelight-left|front-door": 0.25,
 "suburban_1990s_b|main-w0|front-door|sidelight-right": 0.25,
 "suburban_1990s_c|main-w4|entry-sidelight-left|front-door": 0.25,
 "suburban_1990s_c|main-w4|front-door|entry-sidelight-right": 0.25,
 "suburban_1990s_d|main-w0-1|front-door|entry-sidelight": 0.5,
 "suburban_1990s_e|main-w0|living-narrow-left|living-wide": 0.25,
 "suburban_1990s_e|main-w0|living-wide|living-narrow-right": 0.25,
 "suburban_1990s_e|main-w2|front-door|entry-sidelight": 0.5
};
const evidenceMinimum=(exceptions,key,value,minimum)=>{
 if(value>=minimum-1e-6)return minimum;
 assert.ok(Object.hasOwn(exceptions,key),'unevidenced clearance exception '+key);
 assert.ok(Math.abs(value-exceptions[key])<1e-6,'evidenced clearance changed '+key);
 return exceptions[key];
};
const openingClearances=(before,after,id)=>{
 rigidClearances(before,after,id);
 apertureClearances(before,after,id);
 const len=w=>Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
 for(const w of after.walls){
  const old=before.walls.find(v=>v.id===w.id),rows=after.openings.filter(o=>o.wall===w.id).sort((a,b)=>a.at-b.at);
  const original=o=>before.openings.find(v=>v.id===o.id),derived=o=>o.id.startsWith('derived-');
  for(const o of rows){
   const prev=original(o),minimum=derived(o)?2:evidenceMinimum(cornerExceptions,id+'|'+w.id+'|'+o.id+'|start',prev.at-prev.width/2,2);
   assert.ok(o.at-o.width/2>=minimum-1e-6,w.id+' / '+o.id+' start corner');
   const end=derived(o)?2:evidenceMinimum(cornerExceptions,id+'|'+w.id+'|'+o.id+'|end',len(old)-prev.at-prev.width/2,2);
   assert.ok(len(w)-o.at-o.width/2>=end-1e-6,w.id+' / '+o.id+' end corner');
  }
  for(const [i,b] of rows.entries()){
   // Only openings at overlapping heights compete for horizontal clearance.
   for(const a of rows.slice(0,i)){
    if(a.sill>=b.head||b.sill>=a.head)continue;
    const oa=original(a),ob=original(b);
    const minimum=derived(a)||derived(b)?1:evidenceMinimum(gapExceptions,id+'|'+w.id+'|'+a.id+'|'+b.id,ob.at-oa.at-(oa.width+ob.width)/2,1);
    assert.ok(b.at-a.at-(a.width+b.width)/2>=minimum-1e-6,w.id+' / '+a.id+' / '+b.id+' opening gap');
   }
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
  for(const p of body.porches)for(const s of p.stairs||[]){
   const poly=porchStairFootprint(body,p,s);assert.ok(poly,p.id+' stair attachment');
   rows.push({id:p.id+'/'+s.id,r:rectOf(poly),stair:true});
  }
  for(const s of body.roof.sections.filter(s=>s.dormer_of||/dormer/.test(s.roof_group||s.id)))rows.push({id:s.id,r:s.rect});
  return rows;
 };
 const oldFixed=fixed(before),newFixed=fixed(after),overlap=(a,b)=>[0,1].every(k=>a[k]<b[k+2]-1e-6&&a[k+2]>b[k]+1e-6);
 for(let i=0;i<oldFixed.length;i++){
  for(const k of [0,1])assert.ok(Math.abs((oldFixed[i].r[k+2]-oldFixed[i].r[k])-(newFixed[i].r[k+2]-newFixed[i].r[k]))<1e-6,oldFixed[i].id+' fixed size');
  for(let j=0;j<i;j++)if(oldFixed[i].stair||oldFixed[j].stair||!overlap(oldFixed[i].r,oldFixed[j].r))assert.ok(!overlap(newFixed[i].r,newFixed[j].r),oldFixed[i].id+' overlaps '+oldFixed[j].id);
 }
};
const isDormer=s=>!!s.dormer_of||/dormer/.test(s.roof_group||s.id||'');
const rigidSections={tudor_revival_a:['front-cross','entry-cross'],neo_traditional_a:['front-cross'],neo_traditional_d:['left-cross-gable'],suburban_1990s_a:['body-cross'],suburban_1990s_b:[],suburban_1990s_c:[],suburban_1990s_d:['nested-cross','entry-cross'],suburban_1990s_e:['upper-cross'],
 craftsman_a:['front-cross','entry-cross'],craftsman_b:['bay-cross'],craftsman_c:['left-cross'],
 suburban_garage_a:['garage-gable','upper-cross'],suburban_garage_b:['left-cross','right-cross']};
const rigidDepths={suburban_1990s_b:['lower-front'],suburban_1990s_e:['living-cross']};
const rectOf=points=>[0,1,0,1].map((k,i)=>(i<2?Math.min:Math.max)(...points.map(p=>p[k])));
const postRect=c=>[...c.at.map(v=>v-c.size/2),...c.at.map(v=>v+c.size/2)];
// Stairs attach at a landing edge. Their fixed-width attachment segment
// must stay on/in the porch; their treads intentionally extend beyond it.
const stairRect=(p,s)=>{
 const edges=p.polygon.map((a,i)=>[a,p.polygon[(i+1)%p.polygon.length]]);
 const distance=([a,b])=>{const d=b.map((v,k)=>v-a[k]),l=d[0]**2+d[1]**2,t=Math.max(0,Math.min(1,d.reduce((n,v,k)=>n+v*(s.at[k]-a[k]),0)/l));return Math.hypot(...a.map((v,k)=>v+t*d[k]-s.at[k]));};
 const [a,b]=edges.sort((a,b)=>distance(a)-distance(b))[0],k=Math.abs(b[0]-a[0])>1e-6?0:1;
 return [...s.at.map((v,j)=>v-(j===k?s.width_ft/2:0)),...s.at.map((v,j)=>v+(j===k?s.width_ft/2:0))];
};
const protectedEdges=(body,zones,id)=>{
 const span=(lo,hi,k,label)=>{if(hi-lo<1e-6)return;for(const [a,b]of (zones[k?'y':'x']||[]))assert.ok(b<=lo+1e-6||a>=hi-1e-6,label+' span in zone '+[lo,hi]+' / '+[a,b]);};
 const rect=(r,label)=>{for(const k of [0,1])span(r[k],r[k+2],k,label);};

 for(const s of body.roof.sections){
  if(isDormer(s)||(rigidSections[id]||[]).includes(s.id))rect(s.rect,s.id);
  if((rigidDepths[id]||[]).includes(s.id))span(s.rect[1],s.rect[3],1,s.id);
  // Non-rigid roof edges still preserve junctions.
  for(const k of [0,1])for(const v of [s.rect[k],s.rect[k+2]])for(const [a,b]of (zones[k?'y':'x']||[]))assert.ok(v<=a+1e-6||v>=b-1e-6,s.id+' edge in zone');
 }
 for(const p of body.porches){rect(rectOf(p.polygon),p.id);for(const c of p.columns||[])rect(postRect(c),p.id+' column');for(const s of p.stairs||[]){const poly=porchStairFootprint(body,p,s);assert.ok(poly,p.id+' stair attachment');rect(rectOf(poly),p.id+' stair');}}
 for(const c of body.chimneys||[])rect(c.rect||[...c.at.map((v,k)=>v-c.size_ft[k]/2),...c.at.map((v,k)=>v+c.size_ft[k]/2)],c.id);
 for(const w of body.walls){const l=Math.hypot(...w.to.map((v,k)=>v-w.from[k]));if(l<=2+1e-6)for(const k of [0,1])span(Math.min(w.from[k],w.to[k]),Math.max(w.from[k],w.to[k]),k,w.id+' pier/step');}
 if(id==='suburban_1990s_e')span(body.roof.sections.find(s=>s.id==='living-cross').rect[3],body.walls.find(w=>w.id==='upper-w0').from[1],1,'living-cross wall contact');
 for(const o of body.openings.filter(o=>o.kind==='garage')){
  const w=body.walls.find(w=>w.id===o.wall),k=Math.abs(w.to[0]-w.from[0])>1e-6?0:1,l=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
  const ends=[-1,1].map(sign=>w.from[k]+(w.to[k]-w.from[k])*(o.at+sign*o.width/2)/l).sort((a,b)=>a-b);
  span(...ends,k,o.id+' garage run');
 }
};
const rigidClearances=(before,after,id)=>{
 const inside=(q,poly)=>{
  let hit=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){
   const a=poly[j],b=poly[i],d=b.map((v,k)=>v-a[k]),v=q.map((v,k)=>v-a[k]),l=d[0]**2+d[1]**2;
   if(Math.abs(v[0]*d[1]-v[1]*d[0])<1e-6&&v[0]*d[0]+v[1]*d[1]>=-1e-6&&v[0]*d[0]+v[1]*d[1]<=l+1e-6)return true;
   if((a[1]>q[1])!==(b[1]>q[1])&&q[0]<(b[0]-a[0])*(q[1]-a[1])/(b[1]-a[1])+a[0])hit=!hit;
  }return hit;
 };
 const corners=r=>[[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]];
 for(const p of after.porches){
  const old=before.porches.find(v=>v.id===p.id),r=rectOf(p.polygon),a=rectOf(old.polygon);
  for(const k of [0,1])assert.ok(Math.abs(r[k+2]-r[k]-(a[k+2]-a[k]))<1e-6,p.id+' rigid porch');
  for(const [i,c]of (p.columns||[]).entries()){
   const oc=old.columns[i],half=c.size/2;
   // Boundary-centred posts intentionally project half a post outside the
   // deck (A/E). Preserve that evidenced projection, never increase it.
   for(const k of [0,1])for(const sign of [-1,1]){
    const gap=sign<0?c.at[k]-half-r[k]:r[k+2]-c.at[k]-half;
    const prev=sign<0?oc.at[k]-half-a[k]:a[k+2]-oc.at[k]-half;
    assert.ok(gap>=Math.min(0,prev)-1e-6,p.id+' column containment');
   }
   assert.ok(inside(c.at,p.polygon),p.id+' column centre');
  }
  for(const s of p.stairs||[])for(const q of corners(stairRect(p,s)))assert.ok(inside(q,p.polygon),p.id+' stair landing containment');
 }
 for(const w of after.walls){
  const old=before.walls.find(v=>v.id===w.id),len=w=>Math.hypot(...w.to.map((v,k)=>v-w.from[k]));
  assert.ok(len(w)>=Math.min(len(old),w.thickness||.5)-1e-6,w.id+' minimum wall length');
  if(len(old)<=2+1e-6)assert.ok(Math.abs(len(w)-len(old))<1e-6,w.id+' fixed pier/step');
  if(old.footprint)for(const [i,p]of old.footprint.entries()){
   const e=Math.hypot(...p.map((v,k)=>v-old.from[k]))<=Math.hypot(...p.map((v,k)=>v-old.to[k]))?'from':'to';
   for(const k of [0,1])assert.ok(Math.abs(w.footprint[i][k]-w[e][k]-(p[k]-old[e][k]))<1e-6,w.id+' wall thickness / mitre');
  }
 }

 for(const s of before.roof.sections.filter(s=>isDormer(s)||(rigidSections[id]||[]).includes(s.id))){const n=after.roof.sections.find(v=>v.id===s.id);for(const k of [0,1])assert.ok(Math.abs(n.rect[k+2]-n.rect[k]-(s.rect[k+2]-s.rect[k]))<1e-6,s.id+' rigid roof');}
 for(const s of before.roof.sections.filter(s=>(rigidDepths[id]||[]).includes(s.id))){const n=after.roof.sections.find(v=>v.id===s.id);assert.ok(Math.abs(n.rect[3]-n.rect[1]-(s.rect[3]-s.rect[1]))<1e-6,s.id+' rigid depth');}
 if(id==='suburban_1990s_e'){
  const gap=b=>b.walls.find(w=>w.id==='upper-w0').from[1]-b.roof.sections.find(s=>s.id==='living-cross').rect[3];
  assert.ok(Math.abs(gap(before)-gap(after))<1e-6,'living-cross wall contact');
 }
};
// Check the complete fixed-width aperture, including profile breakpoints.
// Porch-front evidence intentionally sits below a porch roof; its vertical
// clearance is checked, while derived side/rear units also clear its projection.
const apertureClearances=(before,body,id)=>{
 const roofExceptions={
  // Photographed windows: the photo puts the porch roof this close under the sills.
  'transitional_a|upper-left-1|porch-hip': .8,
  'transitional_a|upper-left-2|porch-hip': .8,
  'transitional_a|upper-left-3|porch-hip': .8,
  'transitional_a|upper-middle|porch-hip': .57,
  'transitional_a|upper-right|porch-hip': .7,
  'mid_century_b|upper-left-tall|house-flat': .65,
  'mid_century_b|upper-right-tall|house-flat': .65,
  'mid_century_a|clerestory|left-flat': .615,
  'suburban_1990s_c|dormer-triple|front-dormer':.5,
  'suburban_1990s_e|upper-small-left|body-main':0,
  'suburban_1990s_e|upper-small-right|body-main':0
 };
 const length=w=>Math.hypot(...w.to.map((v,k)=>v-w.from[k]));
 const garages=new Set(body.openings.filter(o=>o.kind==='garage').map(o=>o.wall.replace(/-w.*/,'')));
 const separated=(ends,r,margin)=>[0,1].some(k=>Math.max(...ends.map(p=>p[k]))<=r[k]-margin+1e-6||Math.min(...ends.map(p=>p[k]))>=r[k+2]+margin-1e-6);
 const planes=new Map(body.roof.sections.map(s=>[s,R.planes(s)]));
 const at=([a,b,c],[x,y])=>a*x+b*y+c;
 const height=(s,p)=>{
  const r=s.rect;if(p.some((v,k)=>v<r[k]-1e-6||v>r[k+2]+1e-6))return null;
  return Math.min(...planes.get(s).map(plane=>at(plane,p)));
 };
 for(const o of body.openings){
  const w=body.walls.find(w=>w.id===o.wall),host=body.roof.sections.find(s=>s.id===o.section);
  let ends,z,level;
  if(w){
   const l=length(w);ends=[-1,1].map(sign=>w.from.map((v,k)=>v+(w.to[k]-v)*(o.at+sign*o.width/2)/l));
   level=body.levels.find(v=>v.id===w.level);
   const offset=(body.rooms||[]).find(r=>r.level===w.level&&r.id===w.id.replace(/-w.*/,'-floor'))?.floor_offset_ft||0;
   z=level.elevation+offset;
  }else{
   assert.ok(host,o.id+' gable host');const k=host.ridge==='x'?1:0,centre=o[k?'y':'x'];
   ends=[-1,1].map(sign=>{const p=host.rect.slice(0,2);p[k]=centre+sign*o.width/2;p[1-k]=host.rect[1-k+(o.gable==='rear'?2:0)];return p;});
   level=body.levels.find(v=>v.id===host.level);z=host.plate;
   assert.ok(ends[0][k]>=host.rect[k]+1-1e-6&&ends[1][k]<=host.rect[k+2]-1+1e-6,o.id+' gable side margin');
  }
  for(const chimney of body.chimneys||[]){const r=chimney.rect||[...chimney.at.map((v,k)=>v-chimney.size_ft[k]/2),...chimney.at.map((v,k)=>v+chimney.size_ft[k]/2)];assert.ok(separated(ends,r,1),o.id+' chimney clearance '+chimney.id);}
  for(const p of body.porches)for(const post of p.columns||[]){
   const roofs=body.roof.sections.filter(s=>(s.porch||s.id===p.roof)&&height(s,post.at)!==null),top=Math.min(...roofs.map(s=>height(s,post.at)));
   if(z+o.sill>=top+1-1e-6)continue;
   // Pilasters fixed to the wall beside a door only have to clear its casing.
   const margin=({'saltbox_a|front-entry|entry-surround':.345})[id+'|'+o.id+'|'+p.id]??1;
   assert.ok(separated(ends,postRect(post),margin),o.id+' post clearance '+p.id);
  }
  for(const s of body.roof.sections){
   if(o.id.startsWith('derived-')&&s.porch&&w&&w.level===body.levels[0].id&&!garages.has(w.id.replace(/-w.*/,'')))assert.ok(separated(ends,s.rect,1),o.id+' porch roof projection '+s.id);
   const samples=[0,1];for(const k of [0,1])if(Math.abs(ends[1][k]-ends[0][k])>1e-7)for(const v of [s.rect[k],s.rect[k+2]])samples.push((v-ends[0][k])/(ends[1][k]-ends[0][k]));
   // The tallest point can occur at an off-centre change of plane.
   const lines=planes.get(s).map(plane=>ends.map(point=>at(plane,point)));
   for(const [i,[start,end]] of lines.entries())for(const [a,b] of lines.slice(0,i)){
    const slope=end-start-b+a;
    if(Math.abs(slope)>1e-9)samples.push((a-start)/slope);
   }
   for(const t of samples.filter(t=>t>=0&&t<=1)){
    const point=ends[0].map((v,k)=>v+(ends[1][k]-v)*t),h=height(s,point);if(h===null)continue;
    // The walled shed dormer cuts away the parent's surface below it.
    if(w&&body.roof.sections.some(d=>isDormer(d)&&d.level===w.level&&d!==s&&height(d,point)!==null&&height(d,point)>h+1e-6))continue;
    const minimum=roofExceptions[id+'|'+o.id+'|'+s.id]??1;
    assert.ok(h<=z+o.sill-minimum+1e-6||h>=z+o.head+minimum-1e-6,o.id+' roof clearance '+s.id+' '+[h,z+o.sill,z+o.head]);
    if(o.id.startsWith('derived-')&&body.levels.find(l=>l.id===s.level).elevation<level.elevation)assert.ok(h<=z+o.sill-1+1e-6,o.id+' buried under '+s.id);
   }
  }
 }
};
// Aperture positions are affine in the fit delta. Bisection locates the first
// binding gap of the authored zones; derived records participate too.
const elasticOptimum=(template,checkFit=()=>{})=>{
 const before=template.plan.buildings[0];let lo=0,hi=.25;
 for(let i=0;i<40;i++){
  const s=(lo+hi)/2;
  try{
   for(const [axis,size]of [['x',template.frontage_ft],['y',template.depth_ft]])if(T.axisLimit(template,axis)>0)assert.ok(s*size<(template.elastic[axis]||[]).reduce((n,[a,b])=>n+b-a,0));
   for(const x of [-1,0,1])for(const y of [-1,0,1]){
    const body=T.stretchPlan(template.plan,template,[x*(template.fixed_axes?.includes('x')?0:s)*template.frontage_ft,y*(template.fixed_axes?.includes('y')?0:s)*template.depth_ft]).buildings[0];
    openingClearances(before,body,template.id);
    checkFit(body);
   }
   lo=s;
  }catch{hi=s;}
 }
 return lo;
};
"""
