// Offline through-roof diagnostic. Only invented fixtures are stored here.
// --house <export> [--area-diff --baseline <rev>]: hits and per-piece areas.
// --cost --baseline <rev>: five-run medians, including the 52-wall large house.
import {createHash} from 'node:crypto';
import {Vector3,Matrix4} from 'three';
import {planes, sectionHeight, sectionFaces, roofBounds as roofBoundsForProbe} from '../static/twin/twin_roof.js';
import {roofPoint} from '../static/twin/roof_supports.js';

export const rect = (x,y,X,Y) => [[x,y],[X,y],[X,Y],[x,Y]];
export function fixtures() {
  const houses=[];
  for (const kind of ['gable','hip','shed']) {
    const b={id:kind,base:0,position:[0,0],rotation:0,
      levels:[{id:'L1',elevation:0,ceiling:14,outline:rect(0,0,20,16)}],walls:[],rooms:[],openings:[],roofs:[],
      roof:{sections:[{id:'r',roof:'r',kind,rect:[0,0,20,16],ridge:'x',low_side:'y0',plate:9,pitch:8,overhang:.5,level:'L1'}]},
      porches:[{id:'p',level:'L1',floor:0,polygon:rect(0,0,20,16),columns:[
        {id:'eave',at:[4,.4],size:1},{id:'corner',at:[.4,.4],size:1},
        {id:'outside',at:[10,-.7],size:1}]}],stairs:[],fixtures:[],items:[],anchors:[],lights:[]};
    b.walls.push({id:'wall',level:'L1',from:[2,.1],to:[18,.1],height:14,thickness:.5,exterior:true});
    houses.push(b);
  }
  const valley=structuredClone(houses[0]);valley.id='valley';
  valley.roof.sections.push({...valley.roof.sections[0],id:'cross',roof:'cross',rect:[8,-4,14,12],ridge:'y',plate:10});
  valley.porches[0].columns.push({id:'valley-post',at:[8,1],size:1});houses.push(valley);
  const screens=structuredClone(houses[1]);screens.id='screens';screens.walls=[];
  screens.porches[0].sides={type:'screened',lower:'knee_wall'};houses.push(screens);
  for (const [name,kind,y] of [['flush','gable',0],['mid','gable',4],['hip-dormer','hip',0]]) {
    const b=structuredClone(houses[0]);b.id=name;b.porches=[];b.walls=[];
    b.levels.push({id:'L2',elevation:8,ceiling:8,outline:rect(0,0,20,16)});
    b.roof.sections=[{...b.roof.sections[0],id:'parent',roof:'parent',kind,plate:10},
      {id:'d',roof:'parent',kind:'gable',rect:[6,y,12,y+7],ridge:'y',plate:16,pitch:8,overhang:.5,level:'L2',dormer_of:[0,0,20,16]},
      {id:'lower',roof:'lower',kind:'shed',rect:[0,-8,20,0],low_side:'y0',plate:8,pitch:4,overhang:1,level:'L1'}];
    houses.push(b);
  }
  const upper=structuredClone(houses[0]);upper.id='upper-wall';upper.porches=[];
  upper.levels.push({id:'L2',elevation:10,ceiling:8,outline:rect(0,0,20,16)});
  upper.levels[1].outline=rect(3,4,17,16);
  upper.walls=[{id:'upper',level:'L2',from:[3,4],to:[17,4],height:8,thickness:.5,exterior:true}];
  upper.roof.sections.push({...upper.roof.sections[0],id:'upper-roof',roof:'upper-roof',plate:20,level:'L2'});
  upper.chimneys=[{id:'chimney',at:[10,8],size_ft:[2,2],top_ft:3}];houses.push(upper);
  for(const variant of ['knee-dormer','attic-dormer','lower-dormer']) {
    const b=structuredClone(houses.find(b=>b.id==='flush'));b.id=variant;
    const d=b.roof.sections.find(s=>s.id==='d');d.rect=[6,1,12,7];d.plate=18;
    b.levels[1].elevation=11;
    if(variant==='knee-dormer')b.levels[1].outline=rect(0,4,20,12);
    if(variant==='attic-dormer')delete b.levels[1].outline;
    if(variant==='lower-dormer'){
      b.roof.sections[0].plate=8;d.rect=[6,-1,12,7];delete b.levels[1].outline;
      Object.assign(b.roof.sections[2],{rect:[0,-7,20,2],plate:10,pitch:6,overhang:0,support:{kind:'brace',count:0}});
    }
    houses.push(b);
  }
  const awning=structuredClone(houses[0]);awning.id='abutting-awning';awning.porches=[];
  awning.levels[0].ceiling=10;
  awning.walls=[{id:'wall',level:'L1',from:[0,0],to:[20,0],height:10,thickness:.5,exterior:true}];
  const aw={id:'aw',roof:'aw',kind:'shed',rect:[4,-4,16,0],low_side:'y0',plate:7,pitch:3,overhang:1,level:'L1',support:{kind:'brace',count:0},host:{wall:'wall',edge:2}};
  awning.roof.sections=[aw];awning.roofs=[{...aw,area:rect(4,-4,16,0),ends:{},underside:{kind:'exposed'}}];houses.push(awning);
  const joined=structuredClone(awning);joined.id='joined-supported';joined.walls=[];
  const g={...aw,id:'g',roof:'g',kind:'gable',ridge:'y',rect:[4,-4,16,4],plate:7,pitch:6,overhang:0};delete g.host;
  joined.roof.sections=[g,{...g,id:'extension',roof:'extension',kind:'shed',rect:[4,4,16,8],low_side:'y1',plate:7,pitch:6}];
  joined.roof.sections.push({id:'m1',roof:'mitre',roof_group:'mitre',kind:'shed',rect:[40,40,60,44],plate:7,pitch:6,low_side:'y0',overhang:0,support:{kind:'brace',count:0}}, {id:'m2',roof:'mitre',roof_group:'mitre',kind:'shed',rect:[40,40,44,60],plate:7,pitch:6,low_side:'x0',overhang:0,support:{kind:'brace',count:0}});
  joined.roofs=[{...g,area:rect(4,-4,16,4),ends:{'0':'closed','2':'closed'},underside:{kind:'exposed'}}];houses.push(joined);
  const window=structuredClone(awning);window.id='supported-window';
  window.walls[0].from=[6,-2];window.walls[0].to=[14,-2];window.walls[0].exterior=false;
  window.openings=[{id:'window',wall:'wall',type:'window',at:4,width:2,head:5,sill:2}];houses.push(window);
  const consumed=structuredClone(houses[0]);consumed.id='consumed-post';consumed.walls=[];
  consumed.roof.sections=[{...consumed.roof.sections[0],kind:'flat',plate:.1,pitch:0}];
  consumed.porches[0].columns=[{id:'consumed',at:[5,5],size:1}];houses.push(consumed);
  const fireplace=structuredClone(houses[0]);fireplace.id='fireplace-post';fireplace.walls=[];
  fireplace.porches[0].fireplaces=[{at:[4,0],placement:'inset',width_ft:6,depth_ft:2}];houses.push(fireplace);
  const boundary=structuredClone(houses[0]);boundary.id='grid-boundary';boundary.walls=[];boundary.porches=[];boundary.roof.sections=[{id:'boundary',kind:'flat',rect:[16,0,32,16],plate:10,overhang:0,level:'L1'}];houses.push(boundary);
  houses.push(...conservationFixtures(), ...openDormerFixtures());
  houses.push(skirtFixture(), cornerSkirtFixture(), ...endJunctionFixtures(), overhangJunctionFixture(), visibilityJunctionFixture());
  return houses;
}

export function openDormerFixtures() {
  return ['vaulted','flat','attic','hip','intersection'].map(kind=>{
    const outline=rect(0,0,20,16),flat=kind==='flat',y=flat?0:2;
    return {id:'open-dormer-'+kind,base:0,position:[0,0],rotation:0,
      levels:[{id:'L2',elevation:8,ceiling:flat?6:8,outline}],
      walls:outline.map((from,i)=>({id:'w'+i,level:'L2',from,to:outline[(i+1)%4],height:8,thickness:.5,exterior:true})),
      rooms:kind==='attic'?[]:[{id:'room',level:'L2',polygon:outline,flat_ceiling:flat,ceiling_material:{color:'#eeeeee'},wall_material:{color:'#ddeeff'}}],
      openings:[],roofs:[],porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[],
      roof:{sections:[{id:'parent',roof:'parent',kind:kind==='hip'?'hip':'gable',rect:[0,0,20,16],ridge:'x',plate:10,pitch:kind==='intersection'?12:8,overhang:.5,level:'L2'},
        {id:'d',roof:'parent',kind:flat?'shed':'gable',rect:[6,y,12,y+7],ridge:'y',low_side:'y0',plate:kind==='intersection'?14:16,pitch:8,overhang:.5,level:'L2',dormer_of:[0,0,20,16]}]}};
  });
}

export function endJunctionFixtures() {
  return ['shed','gable','hip'].map(kind=>{
    const outline=rect(0,0,31,20);
    return {id:'pool-junction'+(kind==='shed'?'':'-'+kind),base:0,position:[0,0],rotation:0,
      levels:[{id:'L1',elevation:0,ceiling:10,outline}],
      walls:outline.map((from,i)=>({id:'w'+i,level:'L1',from,to:outline[(i+1)%4],height:10,thickness:.5,exterior:true})),
      rooms:[],openings:[],roofs:[],porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[],
      roof:{sections:[
        {id:'main',roof:'main',kind:'gable',rect:[0,0,31,20],ridge:'x',plate:10,pitch:11,overhang:1.5,level:'L1'},
        {id:'lower',roof:'lower',kind,rect:[29.5,0,40,20],ridge:'x',low_side:'x1',plate:10,pitch:3,overhang:1,level:'L1'}]}};
  });
}

// The lower bearing rectangle only touches the gable end lines. Its roof
// overhang crosses them, and the entire contact is below the lower top even
// though the main rake rises above that plane farther uphill.
export function overhangJunctionFixture() {
  const b=structuredClone(endJunctionFixtures()[0]);b.id='overhang-junction';
  const outline=rect(0,0,28,18);b.levels[0].outline=outline;
  b.walls=outline.map((from,i)=>({...b.walls[i],from,to:outline[(i+1)%4],height:9}));
  b.levels[0].ceiling=9;
  Object.assign(b.roof.sections[0],{rect:[0,0,28,18],ridge:'y',plate:9,pitch:10});
  Object.assign(b.roof.sections[1],{rect:[26.5,0,37,18],plate:9,pitch:3});
  return b;
}

// A low approaching roof leaves a cut through the main slab beside its
// high edge. Long rakes expose the interior soffit through that cut.
export function visibilityJunctionFixture() {
  const b=overhangJunctionFixture();b.id='visible-junction';
  b.roof.sections[0].overhang=2;
  b.roof.sections[1].plate=8;
  b.roof.sections[1].overhang=2.5;
  b.walls=[];
  return b;
}

// Rotate invented roof geometry and its supporting walls together. Roof rects
// remain local; footprints and openings on walls remain building coordinates.
export function rotateRoofFixture(b, frame={angle:.31,origin:[3,-2]}) {
  const turn=p=>roofPoint({roof_frame:frame},p);
  for(const s of b.roof.sections)s.roof_frame=frame;
  for(const l of b.levels)if(l.outline)l.outline=l.outline.map(turn);
  for(const w of b.walls){w.from=turn(w.from);w.to=turn(w.to);if(w.footprint)w.footprint=w.footprint.map(turn);}
  return b;
}

export function sidingCovers(rows,axis,end,u,z) {
  return rows.some(({tri})=>{
    if(tri.some(p=>Math.abs(p[axis]-end)>1e-4))return false;
    const [a,b,c]=tri.map(p=>[p[1-axis],p[2]]);
    const det=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);
    if(Math.abs(det)<1e-10)return false;
    const s=((b[1]-c[1])*(u-c[0])+(c[0]-b[0])*(z-c[1]))/det;
    const t=((c[1]-a[1])*(u-c[0])+(a[0]-c[0])*(z-c[1]))/det;
    return s>=-1e-6&&t>=-1e-6&&s+t<=1+1e-6;
  });
}

export function shedEndWindowFixture(footprint=false) {
  const b=endJunctionFixtures()[0];
  for(const [i,y] of [0,20].entries()){
    const from=i?[40,y]:[29.5,y],to=i?[29.5,y]:[40,y];
    const w={id:'shed-end-'+i,level:'L1',from,to,height:10,thickness:.5,exterior:true};
    if(footprint)w.footprint=[...([-.25,.25].flatMap((d,j)=>(j?[to,from]:[from,to]).map(p=>[p[0],p[1]+d])))];
    b.walls.push(w);
    b.openings.push({id:'shed-window-'+i,wall:w.id,kind:'window',at:4.5,width:2,sill:9,head:11.5});
  }
  return b;
}

// Count every lower-shell triangle past the higher gable wall, including
// crossing triangles and both eave bands. Standalone sheds retain a high edge.
export function shedHighEdgeLeaks(out,b) {
  const ss=out.roofSurfaces.get(b.id).sections,lower=ss.find(s=>s.id==='lower'),main=ss.find(s=>s.id==='main');
  const r=roofBoundsForProbe({...lower,roof_frame:null}),axis=lower.low_side[0]==='x'?0:1;
  const sign=lower.low_side[1]==='0'?1:-1,high=r[axis+(sign>0?2:0)];
  const wall=main?.rect[axis+(sign<0?2:0)];
  const rows=triangles(out,b).filter(r=>r.pieceId==='lower').map(r=>({...r,tri:r.tri.map(p=>roofPoint(lower,p,true))}));
  const past=r=>r.tri.some(p=>main ? sign*(p[axis]-wall)>1e-4 : Math.abs(p[axis]-high)<.02);
  return {fascia:rows.filter(r=>['trim','fascia'].includes(r.material)&&past(r)).length,
    slab:rows.filter(r=>r.material==='roof'&&past(r)).length,
    siding:rows.filter(r=>r.material==='siding'&&past(r)).length};
}

export function rakeNegativeFixtures() {
  const valley=endJunctionFixtures()[0];valley.id='rake-T-valley';valley.walls=[];
  valley.roof.sections=[
    {id:'main',roof:'main',kind:'gable',ridge:'x',rect:[0,10,22,48],plate:10,pitch:10,overhang:1,level:'L1'},
    {id:'cross',roof:'cross',kind:'gable',ridge:'y',rect:[0,0,22,26],plate:10,pitch:12,overhang:1,level:'L1'}];
  const upper=structuredClone(valley);upper.id='rake-higher-storey';
  upper.levels.push({id:'L2',elevation:11,ceiling:9,outline:rect(18,12,34,24)});
  upper.roof.sections=[
    {id:'main',roof:'main',kind:'gable',ridge:'x',rect:[0,0,20,16],plate:10,pitch:6,overhang:1,level:'L1'},
    {id:'upper',roof:'upper',kind:'shed',low_side:'y0',rect:[18,12,34,24],plate:16,pitch:10,overhang:1,level:'L2'}];
  return [valley,upper];
}

export function skirtFixture() {
  const b={...conservationFixtures()[0],id:'underside-skirt',walls:[],rooms:[],roof:{sections:[]}};
  b.levels=[{id:'L1',elevation:0,ceiling:10},{id:'L2',elevation:11,ceiling:9},{id:'L3',elevation:20,ceiling:9}].map(l=>({...l,outline:rect(14,14,37,53)}));
  for(const l of b.levels.slice(0,2))l.outline.forEach((from,i)=>b.walls.push({id:l.id+'-w'+i,from,to:l.outline[(i+1)%4],level:l.id,height:l.ceiling,thickness:.5,exterior:true}));
  b.roof.sections=[{id:'upper',roof:'upper',kind:'gable',ridge:'x',rect:[14,14,37,53],plate:20,pitch:7,overhang:1,level:'L2'},
    {id:'d',roof:'upper',kind:'gable',ridge:'y',rect:[25,14,36.83,34],plate:20,pitch:10,overhang:1,level:'L2',dormer_of:[14,14,37,53]},
    {id:'lower',roof:'lower',kind:'shed',rect:[17.5,7.3,37,13.9],low_side:'y0',plate:10,pitch:3,overhang:.5,level:'L1'}];
  // One assembly may contain the lower slope as well as its upper gable.
  // The assembly's minimum underside then lands near the lower storey.
  b.roof.sections=[b.roof.sections[2],b.roof.sections[1],b.roof.sections[0]].map(s=>({...s,roof:'upper',support:{kind:'brace',count:0}}));
  b.roofs=[{...b.roof.sections[2],area:rect(14,14,37,53),ends:{'1':'closed','3':'closed'},underside:{kind:'exposed'}}];
  return b;
}

export function cornerSkirtFixture() {
  const b={...conservationFixtures()[0],id:'corner-skirt',walls:[],rooms:[],roof:{sections:[]}};
  b.levels=[
    {id:'L1',elevation:0,ceiling:10,outline:[[14.33,14.33],[22.67,14.33],[37,14.33],[37,1],[43,1],[43,0],[53,0],[53,1],[59,1],[59,23],[59,53],[14.33,53]]},
    {id:'L2',elevation:11.08,ceiling:9,outline:[[14.33,14.33],[22.67,14.33],[37,14.33],[37,20.33],[41,20.33],[41,1],[55,1],[55,20.33],[59,20.33],[59,44],[37,44],[37,53],[14.33,53]]},
    {id:'L3',elevation:20,ceiling:9,outline:rect(14.33,14.33,37,53)}];
  b.roof.sections=[
    {id:'upper',roof:'upper',kind:'gable',ridge:'x',rect:[14.33,14.33,37,53],plate:20.08,pitch:7,overhang:1,level:'L2',gutters:{y0:true,y1:true}},
    {id:'lower',roof:'lower',kind:'gable',ridge:'y',rect:[37,1,59,28.08],plate:10.08,pitch:12,overhang:1,level:'L1'}];
  return b;
}

export function conservationFixtures() {
  const house=id=>({id,base:0,position:[0,0],rotation:0,
    levels:[{id:'L1',elevation:0,ceiling:10,outline:rect(0,0,24,20)},
      {id:'L2',elevation:11,ceiling:9,outline:rect(0,0,24,20)}],
    walls:[],rooms:[],openings:[],roofs:[],roof:{sections:[]},porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[]});
  const walls=(b,level,height)=>{
    const poly=b.levels.find(l=>l.id===level).outline;
    poly.forEach((from,i)=>b.walls.push({id:level+'-w'+i,level,from,to:poly[(i+1)%4],height,thickness:.5,exterior:true}));
    b.walls.push({id:level+'-inside',level,from:[2,10],to:[22,10],height,thickness:.5,exterior:false});
  };
  const lean=house('area-lean-to');walls(lean,'L1',21);walls(lean,'L2',9);
  lean.roof.sections=[{id:'porch',roof:'porch',kind:'shed',rect:[0,-8,24,0],low_side:'y0',plate:8,pitch:3,overhang:.5,level:'L1'},
    {id:'main',roof:'main',kind:'gable',rect:[0,0,24,20],ridge:'x',plate:21,pitch:7,overhang:1,level:'L2'}];
  const wrap=house('area-wrap');walls(wrap,'L1',10);
  wrap.roof.sections=[{id:'front',kind:'shed',rect:[-6,-6,30,0],low_side:'y0',plate:10,pitch:3,overhang:.5,level:'L1'},
    {id:'side',kind:'shed',rect:[-6,0,0,20],low_side:'x0',plate:10,pitch:3,overhang:.5,level:'L1'},
    {id:'main',kind:'gable',rect:[0,0,24,20],ridge:'x',plate:20,pitch:7,overhang:1,level:'L2'}];
  const attic=house('area-attic');walls(attic,'L1',10);walls(attic,'L2',18);
  attic.walls.push({id:'knee',level:'L2',from:[2,2],to:[22,2],height:4,thickness:.5,exterior:false});
  attic.roof.sections=[{id:'main',kind:'gable',rect:[0,0,24,20],ridge:'x',plate:20,pitch:10,overhang:1,level:'L2'}];
  const pool=house('area-pool');walls(pool,'L1',10);walls(pool,'L2',9);
  pool.roof.sections=[{id:'main',kind:'gable',rect:[0,0,24,20],ridge:'x',plate:20,pitch:7,overhang:1,level:'L2'}];
  for(const b of [attic,pool])for(const l of b.levels)for(let i=0;i<2;i++)b.rooms.push({id:l.id+'-room-'+i,level:l.id,
    polygon:rect(0,i*10,24,i*10+10),kind:'room',flat_ceiling:b===pool||l.id==='L1'});
  return [lean,wrap,attic,pool];
}

export function largeFixture() {
  const b={...conservationFixtures()[0],id:'large-cost',walls:[],rooms:[],porches:[],roofs:[],roof:{sections:[]}};
  b.levels=[{id:'L1',elevation:0,ceiling:10,outline:rect(0,0,80,60)},
    {id:'L2',elevation:11,ceiling:9,outline:rect(12,4,20,18)}];
  const outline=b.levels[0].outline;
  outline.forEach((a,j)=>{const c=outline[(j+1)%4];for(let i=0;i<10;i++)b.walls.push({id:'wall-'+j+'-'+i,level:'L1',from:a.map((v,k)=>v+i/10*(c[k]-v)),to:a.map((v,k)=>v+(i+1)/10*(c[k]-v)),height:10,thickness:.5,exterior:true});});
  for(let i=1;i<=12;i++)b.walls.push({id:'inside-'+i,level:'L1',from:[i*6,2],to:[i*6,58],height:10,thickness:.5,exterior:false});
  for(let x=0;x<2;x++)for(let y=0;y<2;y++)b.roof.sections.push({id:'main-'+x+y,roof:'main-'+x+y,kind:'gable',ridge:'x',rect:[x*40,y*30,x*40+40,y*30+30],plate:10.08,pitch:7,overhang:1,level:'L1'});
  b.roof.sections.push({id:'front',kind:'shed',rect:[0,-8,80,0],plate:8,pitch:3,overhang:.5,low_side:'y0',level:'L1'},
    {id:'side',kind:'shed',rect:[-8,0,0,60],plate:8,pitch:3,overhang:.5,low_side:'x0',level:'L1'},
    {id:'wing',kind:'hip',rect:[80,20,100,40],plate:10.08,pitch:7,overhang:1,level:'L1'},
    {id:'d',roof:'main-00',kind:'gable',ridge:'y',rect:[12,4,20,18],plate:18,pitch:9,overhang:1,level:'L2',dormer_of:[0,0,40,30]});
  for(const [id,poly] of [['front',rect(0,-8,80,0)],['side',rect(-8,0,0,60)]])b.porches.push({id,level:'L1',floor:0,polygon:poly,columns:poly.map((at,i)=>({id:id+'-post-'+i,at,size:1}))});
  return b;
}

export const triangleArea=([a,b,c])=>{
  const u=b.map((v,k)=>v-a[k]),v=c.map((v,k)=>v-a[k]);
  return Math.hypot(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])/2;
};

// Count triangles with positive area below the lower top in either main
// gable overhang. Clip triangle interiors, rather than relying on vertices
// or a sampling grid which can miss a narrow crossing trim triangle.
export function buriedRakeTriangles(out,b,mainId,lowerId,extendToRake=false) {
  const ss=out.roofSurfaces.get(b.id).sections;
  const main=ss.find(s=>s.id===mainId),lower=ss.find(s=>s.id===lowerId);
  const axis=main.ridge==='y'?1:0,faces=sectionFaces(lower),byMaterial={};
  const clip=(poly,distance)=>{
    const result=[];
    for(let i=0;i<poly.length;i++){
      const a=poly[i],c=poly[(i+1)%poly.length],da=distance(a),dc=distance(c);
      if(da>=0)result.push(a);
      if((da<0)!==(dc<0))result.push(a.map((v,k)=>v+da/(da-dc)*(c[k]-v)));
    }
    return result;
  };
  for(const row of triangles(out,b).filter(r=>r.pieceId===mainId&&['roof','fascia','soffit','trim','porch_ceiling'].includes(r.material))){
    let buried=false;
    for(const end of [0,1])for(const face of faces){
      let poly=clip(row.tri,p=>(end?1:-1)*(roofPoint(main,p,true)[axis]-main.rect[axis+end*2])-.0001);
      let footprint=face.polygon;
      if(extendToRake){
        const points=footprint.map(p=>roofPoint(main,p,true)),along=points.map(p=>p[1-axis]);
        const at=(u,v)=>roofPoint(main,axis===0?[v,u]:[u,v]);
        // A generous outer bound also covers the board's proud finish. The
        // across-rake span still comes from the lower roof's real footprint.
        const wall=main.rect[axis+end*2],outer=wall+(end?1:-1)*((main.overhang||0)+.1);
        let lo=Math.min(...along),hi=Math.max(...along);
        const across=1-axis,mid=(main.rect[across]+main.rect[across+2])/2;
        if(lo<=main.rect[across+2]&&hi>=main.rect[across+2])lo=Math.min(lo,mid);
        if(lo<=main.rect[across]&&hi>=main.rect[across])hi=Math.max(hi,mid);
        footprint=[at(lo,wall),at(hi,wall),at(hi,outer),at(lo,outer)];
      }
      const winding=Math.sign(footprint.reduce((sum,a,i)=>{const c=footprint[(i+1)%footprint.length];return sum+a[0]*c[1]-c[0]*a[1];},0));
      footprint.forEach((a,i)=>{const c=footprint[(i+1)%footprint.length];poly=clip(poly,p=>winding*((c[0]-a[0])*(p[1]-a[1])-(c[1]-a[1])*(p[0]-a[0])));});
      poly=clip(poly,p=>face.plane[0]*p[0]+face.plane[1]*p[1]+face.plane[2]-p[2]-.002);
      const area=poly.slice(1,-1).reduce((sum,p,i)=>sum+triangleArea([poly[0],p,poly[i+2]]),0);
      if(area>1e-7)buried=true;
    }
    if(buried)byMaterial[row.material]=(byMaterial[row.material]||0)+1;
  }
  return {triangles:Object.values(byMaterial).reduce((sum,n)=>sum+n,0),byMaterial};
}
export function pieceAreas(out,b,wallsOnly=true) {
  const areas=new Map();
  for(const r of triangles(out,b))if(!wallsOnly||r.kind==='wall')areas.set(r.pieceId,(areas.get(r.pieceId)||0)+triangleArea(r.tri));
  return areas;
}

export function wallBuffers(out,b,id) {
  return pieceBuffers(out,b,id,'wall');
}

export function pieceBuffers(out,b,id,kind) {
  const rows=[],seen=new Set();
  for(const objects of out.pieces.values())for(const o of objects){
    if(seen.has(o)||!o.isMesh||o.layers.isEnabled(31))continue;seen.add(o);
    let ancestor=o,cutaway=false;
    while(ancestor){if(ancestor.userData.viewingWalls==='cut')cutaway=true;ancestor=ancestor.parent;}
    if(cutaway)continue;
    const g=o.geometry,ii=g.index?.array||Array.from({length:g.attributes.position.count},(_,i)=>i);
    for(const r of o.userData.snapRanges||[{...o.userData,start:0,count:ii.length}]){
      if(r.kind!==kind||r.pieceId!==id||r.buildingId!==b.id)continue;
      const attrs=Object.entries(g.attributes).map(([name,a])=>[name,Buffer.from(new Float32Array(Array.from(ii.slice(r.start,r.start+r.count)).flatMap(i=>Array.from({length:a.itemSize},(_,k)=>a.getComponent(i,k)))).buffer).toString('hex')]);
      rows.push([o.material?.name,r.bakePart||'',attrs]);
    }
  }
  return createHash('sha256').update(JSON.stringify(rows)).digest('hex');
}

// Compare patches independent of batch ordering, retaining position/normal/UV
// values and triangle winding within each material and part.
export function wallTriangleBuffers(out,b,id) {
  return pieceTriangleBuffers(out,b,id,'wall',1e5);
}

export function pieceTriangleBuffers(out,b,id,kind,precision=null) {
  const rows=[],seen=new Set();
  for(const objects of out.pieces.values())for(const o of objects){
    if(seen.has(o)||!o.isMesh||o.layers.isEnabled(31))continue;seen.add(o);
    const g=o.geometry,ii=g.index?.array||Array.from({length:g.attributes.position.count},(_,i)=>i);
    for(const r of o.userData.snapRanges||[{...o.userData,start:0,count:ii.length}]){
      if((kind&&r.kind!==kind)||r.pieceId!==id||r.buildingId!==b.id)continue;
      for(let t=r.start;t<r.start+r.count;t+=3)rows.push(JSON.stringify([o.material?.name,r.bakePart||'',
        ['position','normal','uv'].map(name=>Array.from(ii.slice(t,t+3)).flatMap(i=>
          Array.from({length:g.attributes[name].itemSize},(_,k)=>precision?Math.round(g.attributes[name].getComponent(i,k)*precision):g.attributes[name].getComponent(i,k))))]));
    }
  }
  return rows.sort();
}

export function areaInBox(rows,min,max) {
  let area=0;
  for(const {tri} of rows){
    let poly=tri;
    for(let k=0;k<3;k++)for(const sign of [-1,1]){
      const edge=sign===1?min[k]:max[k],out=[];
      for(let i=0;i<poly.length;i++){
        const a=poly[i],b=poly[(i+1)%poly.length],da=sign*(a[k]-edge),db=sign*(b[k]-edge);
        if(da>=0)out.push(a);
        if((da<0)!==(db<0))out.push(a.map((v,j)=>v+da/(da-db)*(b[j]-v)));
      }
      poly=out;
    }
    for(let i=1;i+1<poly.length;i++)area+=triangleArea([poly[0],poly[i],poly[i+1]]);
  }
  return area;
}

export function triangles(out,b) {
  const result=[];const seen=new Set();
  for(const objects of out.pieces.values())for(const o of objects){
    if(seen.has(o)||!o.isMesh||o.layers.isEnabled(31))continue;seen.add(o);
    const g=o.geometry,p=g.attributes.position,ii=g.index?.array||Array.from({length:p.count},(_,i)=>i);
    for(const r of o.userData.snapRanges||[{...o.userData,start:0,count:ii.length}]) {
      if(r.buildingId&&r.buildingId!==b.id)continue;
      for(let i=r.start;i<r.start+r.count;i+=3)result.push({
        ...r,material:o.material?.name,tri:Array.from(ii.slice(i,i+3),j=>[p.getX(j),-p.getZ(j),p.getY(j)])});
    }
  }
  return result;
}

export function throughRoofHits(out,b) {
  const ss=out.roofSurfaces.get(b.id)?.sections||[],hits=[];
  const rows=triangles(out,b),levels=new Map(b.levels.map(l=>[l.id,l]));
  const skins=rows.filter(r=>r.kind==='roof'&&r.material==='roof');
  const drawnAt=(s,x,y)=>skins.some(({pieceId,tri:[a,c,e]})=>{
    if(pieceId!==s.id)return false;
    const det=(c[1]-e[1])*(a[0]-e[0])+(e[0]-c[0])*(a[1]-e[1]);if(Math.abs(det)<1e-9)return false;
    const u=((c[1]-e[1])*(x-e[0])+(e[0]-c[0])*(y-e[1]))/det;
    const v=((e[1]-a[1])*(x-e[0])+(a[0]-e[0])*(y-e[1]))/det;
    return u>=-1e-9&&v>=-1e-9&&u+v<=1+1e-9;
  });
  // Sample vertices, edges and triangle interiors. For nonvertical triangles,
  // these are vertical ray intersections, in addition to the roof-face grid.
  for(const row of rows){
    const {tri,kind,pieceId}=row,wall=b.walls?.find(w=>w.id===pieceId),d=ss.find(s=>s.id===pieceId&&s.dormer_of);
    const isPorch=kind==='porch_post'||kind==='porch'&&(/porch-beam|porch-sides/.test(row.bakePart||'' )||row.part==='porch_sides');
    const isDormer=d&&(/siding|trim/.test(row.material||'')||/gable/.test(row.bakePart||''));
    const skirt=kind==='roof'&&row.material==='siding'&&!isDormer;
    if(!wall&&!isPorch&&!isDormer&&!skirt)continue;
    const base=wall?levels.get(wall.level).elevation:isDormer?d.plate:0;
    const candidates=ss.filter(s=>s!==d&&(!d||s.id!==d.id));
    const samples=[];
    for(let u=0;u<=4;u++)for(let v=0;v<=4-u;v++)samples.push([0,1,2].map(k=>tri[0][k]+u/4*(tri[1][k]-tri[0][k])+v/4*(tri[2][k]-tri[0][k])));
    // Cast vertical lines on each covering face, including eave/ridge regions.
    const [a,c,e]=tri,det=(c[1]-e[1])*(a[0]-e[0])+(e[0]-c[0])*(a[1]-e[1]);
    if(Math.abs(det)>1e-9)for(const s of candidates)for(const f of sectionFaces(s)){
      const xs=f.polygon.map(p=>p[0]),ys=f.polygon.map(p=>p[1]);
      for(let x=Math.max(Math.min(...xs),Math.min(...tri.map(p=>p[0])))+.07;x<Math.min(Math.max(...xs),Math.max(...tri.map(p=>p[0])));x+=.4)
      for(let y=Math.max(Math.min(...ys),Math.min(...tri.map(p=>p[1])))+.07;y<Math.min(Math.max(...ys),Math.max(...tri.map(p=>p[1])));y+=.4){
        const u=((c[1]-e[1])*(x-e[0])+(e[0]-c[0])*(y-e[1]))/det;
        const v=((e[1]-a[1])*(x-e[0])+(a[0]-e[0])*(y-e[1]))/det;
        if(u>=0&&v>=0&&u+v<=1)samples.push([x,y,u*a[2]+v*c[2]+(1-u-v)*e[2]]);
      }
    }
    const centre=[0,1,2].map(k=>(tri[0][k]+tri[1][k]+tri[2][k])/3);
    // Test the triangle's interior side of each boundary. A lone vertex on
    // an adjacent slab perimeter is a zero-area contact, not a penetration.
    for(const sample of samples)for(const s of candidates){
      const p=sample.map((v,k)=>v*.9999+centre[k]*.0001);
      const z=sectionHeight(s,p[0],p[1]);if(z===null||!drawnAt(s,p[0],p[1]))continue;
      // A vertical face exactly on a surviving slab perimeter is a contact.
      if(wall&&[[1e-4,0],[-1e-4,0],[0,1e-4],[0,-1e-4]].some(([x,y])=>!drawnAt(s,p[0]+x,p[1]+y)))continue;
      // A face below the wall base supports it. Dormer parents are supports
      // even where the slope climbs above the floor.
      const parent=isDormer&&d.dormer_of?.every((v,k)=>v===s.rect[k]);
      const bearing=isDormer?Math.max(base,...ss.filter(q=>d.dormer_of?.every((v,k)=>v===q.rect[k])).map(q=>Math.min(...planes(q).map(pl=>pl[0]*p[0]+pl[1]*p[1]+pl[2]))))
        :skirt?Math.max(...tri.map(v=>v[2])):base;
      const support=!!parent||bearing>=z-.05;
      if(skirt&&s.id===pieceId)continue;
      if(wall&&!support){
        const dx=wall.to[0]-wall.from[0],dy=wall.to[1]-wall.from[1],len=Math.hypot(dx,dy),n=[-dy/len,dx/len];
        const dist=(p[0]-wall.from[0])*n[0]+(p[1]-wall.from[1])*n[1];
        const half=(wall.thickness||.5)/2,poly=levels.get(wall.level)?.outline||[];
        const inside=q=>{let hit=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if((a[1]>q[1])!==(b[1]>q[1])&&q[0]<(b[0]-a[0])*(q[1]-a[1])/(b[1]-a[1])+a[0])hit=!hit;}return hit;};
        const mid=wall.from.map((v,k)=>(v+wall.to[k])/2+n[k]*.1);
        const offset=wall.exterior&&!wall.footprint?(inside(mid)?half:-half):0;
        const centre=[p[0]+(offset-dist)*n[0],p[1]+(offset-dist)*n[1]];
        if([-1,1].some(sign=>!drawnAt(s,centre[0]+sign*half*n[0],centre[1]+sign*half*n[1])))continue;
      }
      const error=support?z-p[2]:p[2]-(z-(wall?.08:.25-.05));
      if(error>2e-3){hits.push({piece:pieceId,kind,roof:s.id,mode:support?'above':'below',at:p,error});break;}
    }
  }
  return hits;
}

export function cost(out,ms) {
  let draws=0,triangles=0;const materials=new Set();
  out.root.traverse(o=>{if(o.isMesh&&!o.layers.isEnabled(31)){
    const n=o.geometry.index?.count??o.geometry.attributes.position.count;
    if(n){draws+=Array.isArray(o.material)?o.geometry.groups.length:1;for(const m of [].concat(o.material))materials.add(m);}
    triangles+=n/3;
  }});
  return {draws,triangles,materials:materials.size,build_ms:+ms.toFixed(2)};
}

// Use the same DOM/module harness as the regression, so CLI and gate inspect
// the same real generator. No browser, server, or household data is required.
if(process.argv[1]?.replaceAll('\\','/').endsWith('/twin_through_roof_probe.mjs')) {
  const {spawnSync}=await import('node:child_process');
  const {fileURLToPath}=await import('node:url');
  const r=spawnSync('python',[fileURLToPath(new URL('./test_twin_roof_through_js.py',import.meta.url)),...process.argv.slice(2)],{stdio:'inherit'});
  process.exit(r.status??1);
}


// Orthographic close views from outside both gable ends, slightly below the
// eave, looking along the wall. Intersect the drawn triangles (not roof domains)
// and retain only the nearest opaque hit, including geometry inside the wall.
export function junctionVisibility(out,b,mainId,lowerId,{resolution=90,debug=false}={}) {
  const ss=out.roofSurfaces.get(b.id).sections;
  const main=ss.find(s=>s.id===mainId),lower=ss.find(s=>s.id===lowerId);
  const axis=main.ridge==='y'?1:0,across=1-axis;
  const rows=drawnTriangles(out,b).filter(r=>!['glass','screen','ghost'].includes(r.material));
  const local=p=>{const q=roofPoint(main,p,true);return [q[0],q[1],p[2]];};
  const ts=rows.map(r=>({...r,tri:r.tri.map(local)}));
  const dot=(a,b)=>a.reduce((s,v,k)=>s+v*b[k],0);
  const sub=(a,b)=>a.map((v,k)=>v-b[k]);
  const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const cast=(origin,d,candidates)=>{
    let nearest=Infinity,hit=null;
    const u0=origin[across]-d[across]/d[axis]*origin[axis],z0=origin[2]-d[2]/d[axis]*origin[axis];
    for(const row of candidates){
      if(row.rayBounds&&(u0<row.rayBounds[0]||u0>row.rayBounds[2]||z0<row.rayBounds[1]||z0>row.rayBounds[3]))continue;
      const [a,b,c]=row.tri,e=sub(b,a),f=sub(c,a),h=cross(d,f),det=dot(e,h);
      if(Math.abs(det)<1e-9||(row.side===0&&det<0)||(row.side===1&&det>0))continue;
      const q=sub(origin,a),u=dot(q,h)/det;if(u<0||u>1)continue;
      const k=cross(q,e),v=dot(d,k)/det;if(v<0||u+v>1)continue;
      const t=dot(f,k)/det;if(t<0||t>=nearest)continue;
      nearest=t;hit={row,t,p:origin.map((v,k)=>v+t*d[k])};
    }
    return hit;
  };
  const at=(u,v,z)=>axis===0?[v,u,z]:[u,v,z];
  const planeAt=(s,p)=>{const q=roofPoint(main,p);return Math.min(...planes(s).map(pl=>pl[0]*q[0]+pl[1]*q[1]+pl[2]));};
  const centre=(main.rect[across]+main.rect[across+2])/2;
  const lowerCentre=roofPoint(main,roofPoint(lower,[(lower.rect[0]+lower.rect[2])/2,(lower.rect[1]+lower.rect[3])/2]),true)[across];
  const side=lowerCentre>centre?1:-1;
  const views=[];
  for(const end of [0,1]){
    const wall=main.rect[axis+end*2],sign=end?1:-1;
    // Locate the intersection using the planes, then inspect both its uphill
    // and downhill sides. This box deliberately extends inside the wall line.
    const perimeter=roofBoundsForProbe({...main,roof_frame:null}),outerEdge=perimeter[across+(side>0?2:0)];
    let lo=Math.min(centre,outerEdge),hi=Math.max(centre,outerEdge);
    for(let i=0;i<45;i++){const m=(lo+hi)/2,p=at(m,wall,0),delta=planeAt(main,p)-planeAt(lower,p);if((delta>0)===(side>0))lo=m;else hi=m;}
    const meet=(lo+hi)/2,counts={buried:0,gaps:0,solid:0,byMaterial:{},gapKinds:{above:0,below:0,cap:0}};
    const d=at(side*.35,-sign,.07),distance=10+(main.overhang||0);
    const mid=at(meet,wall,0),midTop=planeAt(lower,mid);
    const candidates=ts.filter(r=>Math.max(...r.tri.map(p=>p[across]))>=meet-7
      &&Math.min(...r.tri.map(p=>p[across]))<=meet+7
      &&Math.max(...r.tri.map(p=>p[2]))>=midTop-3
      &&Math.min(...r.tri.map(p=>p[2]))<=midTop+3).map(r=>{
        const projected=r.tri.map(p=>[p[across]-d[across]/d[axis]*p[axis],p[2]-d[2]/d[axis]*p[axis]]);
        return {...r,rayBounds:[Math.min(...projected.map(p=>p[0])),Math.min(...projected.map(p=>p[1])),Math.max(...projected.map(p=>p[0])),Math.max(...projected.map(p=>p[1]))]};
      });
    for(let i=0;i<resolution;i++)for(let j=0;j<resolution;j++){
      const u=meet-1.5+(i+.37)/resolution*3,p=at(u,wall,0);
      const top=planeAt(lower,p),z=top-.7+(j+.41)/resolution*1.4;
      const target=at(u,wall,z),origin=target.map((v,k)=>v-d[k]*distance),hit=cast(origin,d,candidates);
      if(hit){counts.solid++;
        const h=planeAt(lower,hit.p);
        if(hit.row.pieceId===mainId&&['roof','trim','fascia','soffit','porch_ceiling'].includes(hit.row.material)&&hit.p[2]<h-.002){counts.buried++;counts.byMaterial[hit.row.material]=(counts.byMaterial[hit.row.material]||0)+1;}
      }
      // The target is inside the expected opaque gable above the porch skin.
      // Only no-hit rays are sky/void; fascia/siding/skin are all valid closure.
      if(z>top+.008&&z<planeAt(main,p)-.008&&!hit){counts.gaps++;counts.gapKinds.above++;}
      // Below the approaching top the wall must still close the attic. A
      // lower-roof underside (or any farther interior surface) is not closure.
      // Only test within the bearing span; the exterior rake soffit is valid.
      if(u>main.rect[across]+.01&&u<main.rect[across+2]-.01
          &&z<top-.008&&z>Math.max(main.plate,lower.plate)+.01) {
        const exterior=b.walls.filter(w=>w.exterior&&w.level===main.level);
        const offset=Math.max(0,...exterior.flatMap(w=>{
          const from=roofPoint(main,w.from,true),to=roofPoint(main,w.to,true);
          if(Math.abs(from[axis]-to[axis])>.01||Math.abs(from[axis]-wall)>(w.footprint?w.thickness/2:0)+.01)return [];
          return [sign*(from[axis]-wall)+(w.footprint?w.thickness/2:0)];
        }));
        if(!hit||sign*(hit.p[axis]-wall)<offset-.015){counts.gaps++;counts.gapKinds.below++;
          if(debug&&(counts.details||=[]).length<5)counts.details.push({target,hit:hit&&{p:hit.p,kind:hit.row.kind,id:hit.row.pieceId,material:hit.row.material},offset});
        }
      }
    }
    // Rays at the cut's expected closing plane distinguish an opaque cap
    // from a hole looking into the roof cavity (even if a far backface hides
    // the sky). Probe the slab-thickness wedge across the rake overhang.
    let closureRays=0;
    const outward=roofBoundsForProbe({...main,roof_frame:null})[axis+end*2];
    for(let i=0;i<resolution;i++)for(let j=0;j<12;j++){
      const u=meet-1.5+(i+.37)/resolution*3;
      const v=wall+(outward-wall)*(j+.43)/12,p=at(u,v,0);
      const low=planeAt(lower,p),high=planeAt(main,p);
      if(high-low<.012||high-low>.238)continue;
      const target=at(u,v,low),origin=target.map((v,k)=>v-d[k]*distance),hit=cast(origin,d,candidates);
      closureRays++;
      if(!hit||hit.t>distance+.015){counts.gaps++;counts.gapKinds.cap++;}
    }
    counts.closureRays=closureRays;
    views.push(counts);
  }
  return views;
}


// Follow live scene nodes and their transforms, excluding hidden cutaway
// alternatives and stale piece-registry references after material batching.
export function drawnTriangles(out,b) {
  out.root.updateMatrixWorld(true);
  const rows=[],point=new Vector3();
  out.root.traverse(o=>{
    if(!o.isMesh||o.layers.isEnabled(31))return;
    let building=null;
    for(let a=o;a;a=a.parent){if(!a.visible)return;if(!building&&a.userData.buildingId===b.id&&a.isGroup)building=a;}
    if(!building)return;
    const matrix=new Matrix4().copy(building.matrixWorld).invert().multiply(o.matrixWorld);
    const g=o.geometry,p=g.attributes.position,ii=g.index?.array||Array.from({length:p.count},(_,i)=>i);
    for(const r of o.userData.snapRanges||[{...o.userData,start:0,count:ii.length}]){
      if(r.buildingId&&r.buildingId!==b.id)continue;
      for(let i=r.start;i<r.start+r.count;i+=3)rows.push({...r,material:o.material?.name,side:o.material?.side??0,tri:Array.from(ii.slice(i,i+3),j=>{point.fromBufferAttribute(p,j).applyMatrix4(matrix);return [point.x,-point.z,point.y];})});
    }
  });
  return rows;
}
