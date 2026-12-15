// Offline through-roof diagnostic. Only invented fixtures are stored here.
import {planes, sectionHeight, sectionFaces} from '../static/twin/twin_roof.js';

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
  return houses;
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
    return u>=-1e-6&&v>=-1e-6&&u+v<=1+1e-6;
  });
  // Sample vertices, edges and triangle interiors. For nonvertical triangles,
  // these are vertical ray intersections, in addition to the roof-face grid.
  for(const row of rows){
    const {tri,kind,pieceId}=row,wall=b.walls?.find(w=>w.id===pieceId),d=ss.find(s=>s.id===pieceId&&s.dormer_of);
    const isPorch=kind==='porch_post'||kind==='porch'&&(/porch-beam|porch-sides/.test(row.bakePart||'' )||row.part==='porch_sides');
    const isDormer=d&&(/siding|trim/.test(row.material||'')||/gable/.test(row.bakePart||''));
    if(!wall&&!isPorch&&!isDormer)continue;
    const base=wall?levels.get(wall.level).elevation:isDormer?levels.get(d.level).elevation:0;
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
      // A face below the wall base supports it. Dormer parents are supports
      // even where the slope climbs above the floor.
      const support=!!isDormer||!!wall&&s.plate-.25<=base;
      const error=support?z-p[2]:p[2]-(z-.25+.05);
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
