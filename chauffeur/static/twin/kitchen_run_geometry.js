// Wall-local feet: x is distance along the wall, y is height, z is roomward.
// Ownership stays on the source parts; the generator's static batch preserves
// their ranges and exact pick geometry while merging all runs on this level.
import { kitchenRun, elementFootprintIn, islandBackSpan, panelInsets, runFrame, islandFrame, runSpan, runTop, runDepth, runError, runFit, runUpperCuts, runCorners, runModelIndex, elementSpec, canOwnCorner, applianceHandleRight, hoodCanopySides, lineSpan, hostSpan, stackedBottom, SIZES, HOOK_RAIL_BAND_IN, MICROWAVE_MESSAGES, STACKED_TALL_TYPES } from './kitchen_runs.js';
import { buildBuiltInParts, stackedSplit } from './built_in_parts.js';
import { buildBathParts, buildFreestandingTub } from './bath_parts.js';
import { porchFireplace } from './porch_fireplaces.js';
import { cloneMaterial } from './material_clone.js';
import { copyMaterialParams } from './twin_library.js';
import { reflectionMaterial } from './reflection_probes.js';
import { TIERS } from './twin_tiers.js';

const EPS=1e-6, I=1/12, gap=I/8;
const lost=r=>['ghost','proposal'].includes(r.state);
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1];
const roles={box:'cabinet',doors:'cabinet',hood:'cabinet',counter:'counter',backsplash:'shower_tile',tile:'shower_tile',pan:'shower_tile',frame:'stainless',hardware:'stainless',appliance:'stainless',sink:'stainless',top:'cabinet',back:'cabinet',seat:'stair_tread'};
// Shared rectangular sink cut and two-piece faucet; legacy kitchen buffers stay exact.
export const cutCounter=(rects,l,r,back,front)=>rects.flatMap(([x0,x1,z0,z1])=>r<=x0||l>=x1?[[x0,x1,z0,z1]]:
  [[x0,l,z0,z1],[r,x1,z0,z1],[l,r,z0,back],[l,r,front,z1]]);
export function runFaucet(box,slot,x,ct,z,h=8*I,spout=5*I,high=true){
  box(slot,x-.4*I,x+.4*I,ct,ct+h,z,z+I);
  if(high)box(slot,x-.4*I,x+.4*I,ct+h-I,ct+h,z,z+spout);
}

// Convex clipping, including interpolated UVs/normals, keeps the actual surface
// on each side of a fit boundary. No red overlay or duplicate solid is added.
function clip(poly,axis,value,sign){
  const out=[];
  for(let i=0;i<poly.length;i++){
    const a=poly[i],b=poly[(i+1)%poly.length],da=(a[axis]-value)*sign,db=(b[axis]-value)*sign;
    if(da>=-EPS)out.push(a);
    if(da>EPS&&db<-EPS||da<-EPS&&db>EPS){const t=da/(da-db);out.push(a.map((v,k)=>v+t*(b[k]-v)));}
  }
  return out;
}

// `detail` selects the shapes. `tier` selects their materials.
export function buildKitchenRuns(...args) {
  const steps=buildKitchenRunSteps(...args);let step;
  do { step=steps.next(); } while(!step.done);
  return step.value;
}
export function* buildKitchenRunSteps(ctx,{building,runs,level,group,tier,detail=TIERS[tier]?.runDetail,seed,bakePrefix='kitchen-run',corners=runCorners(building,{butts:true})}){
  const {THREE,boxGeometry,mergeParts,mesh,tagPart,material,materialSlot,materialKit,materials,
    mat,kindMat,kindRef,surfaceRef,use,batch,bakeMatrix,dark,glass,red,whiteAppliance,buildApplianceModel}=ctx;
  let container=null;
  const hoodFinishes=new Map(),sinkFinishes=new Map(),panFinishes=new Map(),frameFinishes=new Map();
  const pairs=corners.filter(c=>{
    if(c.butt)return false;
    const owner=building.runs.find(r=>r.id===c.owner),parsed=kitchenRun(owner),elements=parsed.elements;
    if(parsed.extension?.end===c.owner_end)return false;
    return canOwnCorner(elements[c.owner_end==='start'?0:elements.length-1]);
  }),buttPairs=corners.filter(c=>c.butt),high=detail==='high',reveal=high?gap:0;
  for(const run of runs){
    yield 'kitchen-run';
    if(lost(run)||runError(building,run))continue;
    if(!container){
      container=new THREE.Group();container.name=`${building.id}:${level.id}:kitchen`;
      // Keep this domain intact when the enclosing level batches again.
      // Opening patches replace its ranges and retain its existing pick proxies.
      container.userData.kitchenBatch=true;group.add(container);
    }
    const p=kitchenRun(run),tub=p.kind==='bath_floor',island=p.kind==='island'||tub,built=p.kind==='built_in',bath=p.kind==='bath'||tub,table=island&&p.form==='table';
    // Only detail runs consult the ceiling, preserving the existing default buffers.
    const details=!island&&!built&&(p.backsplash==='full'||p.elements.some(e=>e.backsplash==='full'||e.upper.hutch||['stacked','chimney_hood','filler','niche','floating_shelf'].includes(e.upper.type)));
    const ceilingTop=details?runTop(building,{...run,top:'ceiling'}).top_in*I:0;
    const f=island?islandFrame(building,run):runFrame(building,run),floor=f.floor;
    use({...run,level:level.id},'run',run.id,f.room.id);
    const buckets=new Map(),counts={fronts:0,doors:0,drawers:0,corners:0,counters:0};
    let localTransform=null;
    const baseTop=(SIZES.counter_top_in-SIZES.counter_thickness_in)*I,ct=SIZES.counter_top_in*I;
    const baseDepth=SIZES.base_depth_in*I,baseCd=SIZES.counter_depth_in*I,ud=SIZES.upper_depth_in*I;
    let depth=baseDepth,cd=baseCd;
    let origin=0,builtInfo=null,top=0,ub=0,frame=null,runPairs=[],runButts=[],noFillSpan=false,islandRed=false,tallStack=false;
    const bad=[],badUppers=new Set();
    if(island){
      const [loX,loZ]=f.counter.lo,[hiX,hiZ]=f.counter.hi,cx=(loX+hiX)/2,cz=table||tub?(loZ+hiZ)/2:(-(SIZES.counter_depth_in-SIZES.base_depth_in)*I+hiZ)/2;
      const ox=f.centre[0]-cx*f.along[0]-cz*f.inward[0],oy=f.centre[1]-cx*f.along[1]-cz*f.inward[1];
      frame=new THREE.Matrix4().makeBasis(new THREE.Vector3(f.along[0],0,-f.along[1]),
        new THREE.Vector3(0,1,0),new THREE.Vector3(f.inward[0],0,-f.inward[1]))
        .setPosition(ox,floor,-oy);
      const issues=runFit(building,run);
      islandRed=issues.some(i=>i.kind==='room'||i.kind==='overlap');
    }else{
      origin=f.start_ft;
      builtInfo=built?runTop(building,run):null;
      top=built?builtInfo.top_in*I:bath?p.uppers.top_in*I:(p.uppers.bottom_in+p.uppers.height_in)*I;
      ub=built?0:p.uppers.bottom_in*I;
      frame=new THREE.Matrix4().makeBasis(new THREE.Vector3(...[f.along[0],0,-f.along[1]]),
        new THREE.Vector3(0,1,0),new THREE.Vector3(f.inward[0],0,-f.inward[1]))
        .setPosition(f.face[0]-origin*f.along[0],floor,-f.face[1]+origin*f.along[1]);
      runPairs=pairs.filter(c=>c.owner===run.id||c.other===run.id).map(c=>{
        const x=origin+dot(c.corner.map((v,j)=>v-f.face[j]),f.along);
        const end=c.owner===run.id?c.owner_end:c.other_end;
        const sign=(end==='start'?1:-1)*(run.host.side==='left'?-1:1);
        return {...c,x,sign,end};
      });
      runButts=buttPairs.filter(c=>c.other===run.id).flatMap(c=>{
        const owner=building.runs.find(r=>r.id===c.owner),ownerFrame=owner&&runFrame(building,owner);
        if(!ownerFrame?.room)return [];
        const x=origin+dot(c.corner.map((v,j)=>v-f.face[j]),f.along);
        const toward=(dot(ownerFrame.inward,f.along)>0?1:-1)*runDepth(owner)*I;
        return [{...c,x,toward}];
      });
      const issues=runFit(building,run,corners,{buttsIncluded:true});
      const region=(x0,x1,y0=-Infinity,y1=Infinity)=>{if(x1>x0+EPS&&y1>y0+EPS)bad.push([x0,x1,y0,y1]);};
      const fillSpan=(built||bath)&&run.fill?runSpan(building,run):null;
      noFillSpan=(built||bath)&&run.fill&&issues.some(i=>i.kind==='fill'&&i.overrun_in===0);
      if((built||bath)&&run.fill&&fillSpan&&!noFillSpan&&issues.some(i=>i.kind==='fill'&&i.overrun_in>0)){
        region(f.left_ft,Math.min(f.right_ft,fillSpan.lo_ft));
        region(Math.max(f.left_ft,fillSpan.hi_ft),f.right_ft);
      }
      for(const s of f.elements){
        const kinds=new Set(issues.filter(i=>i.element===s.index).map(i=>i.kind)),e=p.elements[s.index];
        if(bath&&kinds.has('uppers'))badUppers.add(s.index);
        if(kinds.has('sink'))region(s.lo_ft,s.hi_ft,ct-10*I,ct);
        for(const issue of issues.filter(i=>i.element===s.index&&i.kind==='microwave')){
          const microwaveTop=ub+(e.upper.height_in??17)*I;
          if(issue.message===MICROWAVE_MESSAGES[1])region(s.lo_ft,s.hi_ft,microwaveTop,top);
          else region(s.lo_ft,s.hi_ft,ub,microwaveTop);
        }
        if(kinds.has('wall_end')){region(s.lo_ft,Math.min(s.hi_ft,f.line.start));region(Math.max(s.lo_ft,f.line.end),s.hi_ft);}
        if(kinds.has('fill')&&!noFillSpan&&!('width_in' in run.elements[s.index]))region(s.lo_ft,s.hi_ft);
        // Appliance clearance warnings retain the shortened fallback. Only a
        // cabinet/hood ceiling overrun colours the upper geometry red.
        if(issues.some(i=>i.element===s.index&&i.kind==='ceiling'&&!i.appliance)){
          const limit=built
            ?(run.top&&typeof run.top==='object'?runTop(building,{...run,top:'ceiling'}).top_in:builtInfo.top_in)*I
            :(level.elevation||0)+(f.room.flat_ceiling!==false&&Number.isFinite(f.room.ceiling)?f.room.ceiling:level.ceiling)-floor;
          region(s.lo_ft,s.hi_ft,!built&&e.upper.type==='stacked'?stackedBottom(p,e)*I:!built&&e.upper.type==='chimney_hood'?66*I:limit);
        }
        for(const o of building.openings||[]){
          if(lost(o))continue;
          const span=lineSpan(f.line,o.wall,o.at-o.width/2,o.at+o.width/2);if(!span)continue;
          const a=Math.max(s.lo_ft,span[0]),b=Math.min(s.hi_ft,span[1]);
          const sillFt=(level.elevation||0)+o.sill-floor;
          const headFt=Number.isFinite(o.head)?(level.elevation||0)+o.head-floor:Infinity;
          if(o.kind==='window'&&bath&&kinds.has('window'))region(a,b,sillFt,headFt);
          else if(o.kind==='window'&&built&&(kinds.has('sill')||kinds.has('window'))){
            const lowerTopFt=(e.type==='hook_rail'?HOOK_RAIL_BAND_IN[1]:(elementSpec(p,e).top_in??builtInfo.top_in))*I;
            const lowerBotFt=(e.type==='hook_rail'?HOOK_RAIL_BAND_IN[0]:0)*I;
            if(sillFt<lowerTopFt-EPS&&headFt>lowerBotFt+EPS)region(a,b,sillFt,headFt);
          }else if(o.kind==='window'&&!built&&e.upper.type==='chimney_hood'&&kinds.has('window'))region(a,b,Math.max(66*I,sillFt),Math.min(ceilingTop,headFt));
          else if(o.kind==='window'&&kinds.has('sill')&&sillFt<ct+SIZES.counter_thickness_in*I-EPS)region(a,b,sillFt,headFt);
          else if(o.kind!=='window'&&kinds.has('door'))region(a,b,-Infinity,headFt);
        }
        if(kinds.has('fireplace'))for(const o of building.fireplaces||[]){
          if(lost(o))continue;
          const half=porchFireplace(o).width_ft/2,span=hostSpan(f.line,o,o.at-half,o.at+half);
          if(span)region(Math.max(s.lo_ft,span[0]),Math.min(s.hi_ft,span[1]));
        }
        if(kinds.has('run'))for(const o of building.runs||[]){
          if(lost(o)||o.id===run.id)continue;
          const g=runFrame(building,o),span=g&&hostSpan(f.line,o,g.left_ft,g.right_ft);if(span)region(Math.max(s.lo_ft,span[0]),Math.min(s.hi_ft,span[1]));
        }
        if(kinds.has('corner')){
          for(const c of runPairs.filter(c=>c.other===run.id))region(Math.max(s.lo_ft,Math.min(c.x,c.x+c.sign*depth)),Math.min(s.hi_ft,Math.max(c.x,c.x+c.sign*depth)),0,
            ['oven_tower','pantry','fridge','wine_column'].includes(e.type)?Infinity:ct);
          for(const c of runButts)region(Math.max(s.lo_ft,Math.min(c.x,c.x+c.toward)),Math.min(s.hi_ft,Math.max(c.x,c.x+c.toward)));
        }
        if(issues.some(i=>i.element===s.index&&i.kind==='corner'&&i.overrun_in===0))region(s.lo_ft,s.hi_ft);
      }
      if(f.extension){
        const ext=f.extension,kinds=new Set(issues.filter(i=>i.element===null).map(i=>i.kind));
        if(kinds.has('wall_end')){region(ext.lo_ft,Math.min(ext.hi_ft,f.line.start));region(Math.max(ext.lo_ft,f.line.end),ext.hi_ft);}
        if(kinds.has('door'))for(const o of building.openings||[]){
          if(lost(o)||o.kind==='window')continue;
          const span=lineSpan(f.line,o.wall,o.at-o.width/2,o.at+o.width/2);if(!span)continue;
          const headFt=Number.isFinite(o.head)?(level.elevation||0)+o.head-floor:Infinity;
          region(Math.max(ext.lo_ft,span[0]),Math.min(ext.hi_ft,span[1]),-Infinity,headFt);
        }
        if(kinds.has('fireplace'))for(const o of building.fireplaces||[]){
          if(lost(o))continue;
          const half=porchFireplace(o).width_ft/2,span=hostSpan(f.line,o,o.at-half,o.at+half);
          if(span)region(Math.max(ext.lo_ft,span[0]),Math.min(ext.hi_ft,span[1]));
        }
        if(kinds.has('run'))for(const o of building.runs||[]){
          if(lost(o)||o.id===run.id)continue;
          const g=runFrame(building,o),span=g&&hostSpan(f.line,o,g.left_ft,g.right_ft);if(span)region(Math.max(ext.lo_ft,span[0]),Math.min(ext.hi_ft,span[1]));
        }
        if(kinds.has('corner')){
          for(const c of runPairs.filter(c=>c.other===run.id))region(Math.max(ext.lo_ft,Math.min(c.x,c.x+c.sign*depth)),Math.min(ext.hi_ft,Math.max(c.x,c.x+c.sign*depth)),0,ct);
          for(const c of runButts)region(Math.max(ext.lo_ft,Math.min(c.x,c.x+c.toward)),Math.min(ext.hi_ft,Math.max(c.x,c.x+c.toward)));
        }
        if(issues.some(i=>i.element===null&&i.kind==='corner'&&i.overrun_in===0))region(ext.lo_ft,ext.hi_ft);
      }
    }
    const cuts=[...new Set(bad.flatMap(r=>r.slice(0,2)).filter(Number.isFinite))].map(v=>[0,v]);
    cuts.push(...[...new Set(bad.flatMap(r=>r.slice(2)).filter(Number.isFinite))].map(v=>[1,v]));
    const bucket=slot=>{if(!buckets.has(slot))buckets.set(slot,[]);return buckets.get(slot);};
    const route=(g,slot,emit=null)=>{
      // Slot collection needs the real dimensions but no render meshes.
      if(ctx.modelSlotsOnly){g.dispose();return;}
      if(localTransform)bakeMatrix(g,localTransform);
      const put=(part,key)=>{bakeMatrix(part,frame);if(emit)emit(part,key);else bucket(key).push(part);};
      if(islandRed){put(g,'red');return;}
      if(!bad.length){put(g,slot);return;}
      if(!g.attributes.normal)g.computeVertexNormals();
      if(!g.attributes.uv)g.setAttribute('uv',new THREE.Float32BufferAttribute(new Float32Array(g.attributes.position.count*2),2));
      // Most parts lie clear of a fit region. Avoid triangle clipping and
      // attribute allocation for those parts during every fallback frame.
      g.computeBoundingBox();
      const {min,max}=g.boundingBox;
      if(!bad.some(([a,b,c,d])=>max.x>=a-EPS&&min.x<=b+EPS&&max.y>=c-EPS&&min.y<=d+EPS)){put(g,slot);return;}
      const metadata={...g.userData},ni=g.index?g.toNonIndexed():g,a=ni.attributes,rows=new Map();
      const layout=[];let stride=0;
      for(const name of ['position','normal','uv',...Object.keys(a).filter(n=>!['position','normal','uv'].includes(n))]){
        const attr=a[name];layout.push([name,stride,attr.itemSize]);stride+=attr.itemSize;
      }
      const normalOffset=layout.find(([name])=>name==='normal')[1];
      for(let i=0;i<a.position.count;i+=3){
        let polys=[Array.from({length:3},(_,j)=>layout.flatMap(([name,,size])=>Array.from({length:size},(_,k)=>a[name].getComponent(i+j,k))))];
        for(const [axis,v] of cuts)polys=polys.flatMap(poly=>{
          if(!poly.some(p=>p[axis]<v-EPS)||!poly.some(p=>p[axis]>v+EPS))return [poly];
          return [clip(poly,axis,v,1),clip(poly,axis,v,-1)].filter(p=>p.length>=3);
        });
        for(const poly of polys){
          // Test just inside the solid: opposite gables on a shared cut plane
          // belong to opposite neighbours, despite sharing their centroid.
          const x=poly.reduce((n,p)=>n+(p[0]-p[normalOffset]*1e-4)/poly.length,0),y=poly.reduce((n,p)=>n+(p[1]-p[normalOffset+1]*1e-4)/poly.length,0);
          const target=bad.some(([a,b,c,d])=>x>a-EPS&&x<b+EPS&&y>c-EPS&&y<d+EPS)?'red':slot;
          if(!rows.has(target))rows.set(target,[]);const row=rows.get(target);
          for(let j=1;j+1<poly.length;j++)for(const v of [poly[0],poly[j],poly[j+1]])row.push(v);
        }
      }
      if(ni!==g)ni.dispose();g.dispose();
      for(const [slot,vs] of rows){
        const part=new THREE.BufferGeometry();
        part.userData={...metadata};
        for(const [name,start,size] of layout)part.setAttribute(name,new THREE.Float32BufferAttribute(vs.flatMap(v=>v.slice(start,start+size)),size));
        put(part,slot);
      }
    };
    const box=(slot,a,b,y0,y1,z0,z1)=>{
      if(ctx.modelSlotsOnly)return;
      if(Math.min(b-a,y1-y0,z1-z0)<EPS)return;
      const g=boxGeometry(b-a,y1-y0,z1-z0).translate((a+b)/2,(y0+y1)/2,(z0+z1)/2);
      // UVs are in feet and continuous along the wall, including after cuts.
      const pos=g.attributes.position,n=g.attributes.normal,uv=g.attributes.uv;
      for(let i=0;i<pos.count;i++)uv.setXY(i,Math.abs(n.getX(i))>.5?pos.getZ(i):pos.getX(i),Math.abs(n.getY(i))>.5?pos.getZ(i):pos.getY(i));
      route(g,slot);
    };
    const prism=(slot,poly,y0,y1)=>{
      if(ctx.modelSlotsOnly)return;
      if(poly.length<3)return;
      const shape=new THREE.Shape(poly.map(([x,z])=>new THREE.Vector2(x,-z)));
      const g=new THREE.ExtrudeGeometry(shape,{depth:y1-y0,bevelEnabled:false,steps:1,curveSegments:1});
      g.rotateX(-Math.PI/2).translate(0,y0,0);route(g,slot);
    };
    const handle=(a,b,y0,y1,z,drawer,upper,latch=1,force=false,pullY=null)=>{
      if(!high||(!force&&p.style.hardware==='none'))return;
      const kind=force?'bar':p.style.hardware,x=drawer?(a+b)/2:latch>0?b-2*I:a+2*I;
      const y=pullY??(drawer?(y0+y1)/2:upper?y0+3*I:y1-3*I);
      if(kind==='bar'){
        const len=Math.min((b-a)/3,12*I,drawer?Infinity:Math.max(0,y1-y0-2*I)),h=.5*I;
        if(drawer)box('hardware',x-len/2,x+len/2,y-h/2,y+h/2,z,z+I);
        else {const cy=Math.max(y0+I+len/2,Math.min(y1-I-len/2,y));box('hardware',x-h/2,x+h/2,cy-len/2,cy+len/2,z,z+I);}
      }else if(kind==='cup'&&drawer){
        const g=new THREE.CylinderGeometry(1.5*I,1.5*I,.75*I,6,1,false,0,Math.PI);
        g.rotateZ(Math.PI/2).rotateY(Math.PI/2).translate(x,y-.75*I,z+.375*I);route(g,'hardware');
      }else box('hardware',x-.5*I,x+.5*I,y-.5*I,y+.5*I,z,z+I);
    };
    const front=(a,b,y0,y1,z,drawer=false,upper=false,style=p.style.door,latch=1,pullY=null)=>{
      if(ctx.modelSlotsOnly)return;
      a+=reveal/2;b-=reveal/2;y0+=reveal/2;y1-=reveal/2;if(b<=a||y1<=y0)return;counts.fronts++;counts[drawer?'drawers':'doors']++;
      const tierGlass=style==='stacked-glass';if(tierGlass)style='glass';
      if(!high)style=tierGlass?'flat-glass':'slab';if(style==='glass'&&!upper)style='shaker';
      if(style==='flat-glass')box('glass',a,b,y0,y1,z-.5*I,z-.25*I);
      else if(style==='slab')box('doors',a,b,y0,y1,z-.75*I,z);
      else{
        const w=Math.min(2.5*I,(b-a)/3,(y1-y0)/3);
        box('doors',a,a+w,y0,y1,z-.75*I,z);box('doors',b-w,b,y0,y1,z-.75*I,z);
        box('doors',a+w,b-w,y0,y0+w,z-.75*I,z);box('doors',a+w,b-w,y1-w,y1,z-.75*I,z);
        if(style==='raised'){
          // Four bevelled sides around a proud field, no hidden back faces.
          const shape=new THREE.Shape([[a+w,y0+w],[b-w,y0+w],[b-w,y1-w],[a+w,y1-w]].map(v=>new THREE.Vector2(...v)));
          const g=new THREE.ExtrudeGeometry(shape,{depth:.125*I,bevelEnabled:true,bevelSegments:1,steps:1,bevelSize:.25*I,bevelThickness:.25*I,curveSegments:1});
          g.translate(0,0,z-.5*I);route(g,'doors');
        }else box(style==='glass'?'glass':'doors',a+w,b-w,y0+w,y1-w,z-.5*I,z-.25*I);
      }
      handle(a,b,y0,y1,z,drawer,upper,latch,false,pullY);
    };
    const doors=(a,b,y0,y1,z,upper=false,style=p.style.door,splitIn=21)=>{
      const n=(b-a)<=splitIn*I+EPS?1:2;
      for(let j=0;j<n;j++)front(a+(b-a)*j/n,a+(b-a)*(j+1)/n,y0,y1,z,false,upper,style,j===0?1:-1);
    };
    // A proper rotation keeps door winding and latch handedness intact.
    const endSign=index=>(index===0?1:-1)*(run.host.side==='left'?1:-1);
    const endFront=(a,b,y0,y1,d,index,upper=false,style=p.style.door,pullY=null,splitIn=21)=>{
      const sign=endSign(index),saved=localTransform;
      localTransform=new THREE.Matrix4().makeBasis(new THREE.Vector3(0,0,-sign),new THREE.Vector3(0,1,0),new THREE.Vector3(sign,0,0))
        .setPosition(sign>0?b:a,0,sign>0?d:0);
      try{
        const n=d<=splitIn*I+EPS?1:2;
        for(let j=0;j<n;j++)front(d*j/n,d*(j+1)/n,y0,y1,0,false,upper,style,n===1?(sign>0?-1:1):j===0?1:-1,pullY);
      }finally{localTransform=saved;}
    };
    const crown=(a,b,z)=>{if(p.style.crown){box('box',a,b,top,top+SIZES.crown_in*I,0,z);if(high)box('box',a,b,top+2*I,top+SIZES.crown_in*I,z,z+.5*I);}};
    // Tall-body call sites pass topTier=false; a 'lower' record never reaches them (validators refuse it on stacked tall types).
    const stackedStyle=(e,topTier=false)=>e.upper.glass==='both'||topTier&&e.upper.glass==='top'||!topTier&&e.upper.glass==='lower'||!e.upper.glass&&p.style.door==='glass'?'stacked-glass':p.style.door==='glass'?'shaker':p.style.door;
    const cabinet=(a,b,y0,y1,d,upper=false,type='cabinet',splitIn=21,doorStyle=null,turnedIndex=null)=>{
      if(y1<=y0+1.5*I)return;
      d-=.75*I;
      // The end door owns the outer 3/4 in; its gable and rails sit behind it.
      const sign=turnedIndex===null?0:endSign(turnedIndex),ca=a+(sign<0?.75*I:0),cb=b-(sign>0?.75*I:0);
      box('box',ca,cb,y0,y0+.75*I,0,d);box('box',ca,cb,y1-.75*I,y1,0,d);
      box('box',ca,ca+.75*I,y0,y1,0,d);box('box',cb-.75*I,cb,y0,y1,0,d);
      if(type==='shelf'){for(let y=y0+12*I;y<y1-EPS;y+=12*I)box('box',a,b,y,y+.75*I,0,d);}
      else if(turnedIndex!==null){
        endFront(a,b,y0,y1,d+.75*I,turnedIndex,upper,doorStyle??p.style.door,null,splitIn);
        box('doors',a,b,y0,y1,d,d+.75*I);
      }else doors(a,b,y0,y1,d+.75*I,upper,doorStyle??(['glass','stacked-glass'].includes(type)?type:p.style.door),splitIn);
    };
    const applianceFront=(a,b,y0,y1,d)=>{
      if(y1<=y0+EPS)return;
      box('appliance',a,b,y0,y1,d-.75*I,d);box('dark',a+3*I,b-3*I,y0+4*I,y1-5*I,d,d+.05*I);
      handle(a+I,b-I,y1-4*I,y1-2*I,d,true,false,1,true);
    };
    // The plate and marked Library parts share one finish and probe binding.
    const bathFinish=slot=>{
      if(ctx.settledFinish)return ctx.settledFinish(slot,run);
      let finish,ref=null;
      const owner=`${building.id}:${f.room?.id??level.id}`;
      const own=p.materials[slot],role=slot==='mirror'?'stainless':'counter',kind=['cabinet','counter','shower_tile','stair_tread'].includes(role);
      if(own){
        finish=material(()=>materialSlot(own,role,materialKit,tier,materials,r=>kind&&r===role?kindMat(r,{level:level.id}):mat(r,level)));
        if(slot==='mirror'&&tier!=='low'){
          const source=finish,key=`bath-mirror:${owner}:${source.uuid}`;
          finish=material(()=>{
            if(!materials.has(key)){
              const target=cloneMaterial(source);
              target.onBeforeCompile=source.onBeforeCompile;target.customProgramCacheKey=source.customProgramCacheKey;
              reflectionMaterial(target,'mirror',owner);
              // Library maps load after batching; update every presentation
              // clone without ever patching the shared Library source.
              const sync=()=>{for(const m of target.userData.reflection?.materials??[target])copyMaterialParams(source,m);};
              source.addEventListener('materialparamschange',sync);
              target.addEventListener('dispose',()=>source.removeEventListener('materialparamschange',sync));
              target.userData.ready=Promise.resolve(source.userData.ready).then(sync);
              materials.set(key,target);
            }
            return materials.get(key);
          });
        }
        ref=surfaceRef(role,level,own);
      }else{
        const color=slot==='mirror'?'#fafbfc':'#f7f7f5',key=slot==='mirror'&&tier!=='low'?`bath-mirror:${owner}:${color}`:`bath-${slot}:${color}`;
        finish=material(()=>{if(!materials.has(key))materials.set(key,new THREE.MeshStandardMaterial({name:`bath-${slot}`,color,roughness:slot==='mirror'?.03:.2,metalness:slot==='mirror'?1:0}));return materials.get(key);});
        if(slot==='mirror'&&tier!=='low')reflectionMaterial(finish,'mirror',owner);
      }
      return {finish,ref};
    };
    // All fixture fits share the same roomward front plane, even on the
    // reflected island front. The model matrix itself stays right handed.
    const fitted=(model,index,a,b,y0,y1,z0,z1,frontMin=null,topMin=null,modelSlot='appliance',modelTransform=null,restOn=null,options={})=>{
      if(!model||!buildApplianceModel||y1<=y0+EPS)return;
      const transform=frame.clone();if(localTransform)transform.multiply(localTransform);if(modelTransform)transform.multiply(modelTransform);
      const outward=new THREE.Vector3(0,0,1).transformDirection(transform),up=new THREE.Vector3(0,1,0);
      const matrix=new THREE.Matrix4().makeBasis(new THREE.Vector3().crossVectors(up,outward),up,outward);
      matrix.setPosition(new THREE.Vector3((a+b)/2,y0,z0).applyMatrix4(transform));
      // Callers use run-local planes; model fit minima are relative to the box origin.
      // Metadata probes never draw or report notes; the final slot does both once.
      return buildApplianceModel({...options,element:{model},index,run,frame:f,width:b-a,height:y1-y0,depth:z1-z0,
        partFinish:bath&&modelSlot==='mirror'?{mirror:()=>bathFinish('mirror').finish}:null,
        matrix,frontMin:frontMin===null?null:frontMin-z0,topMin:topMin===null?null:topMin-y0,
        restOn:restOn?{...restOn,plane:restOn.plane-y0,...(restOn.front!=null?{front:restOn.front-z0}:{}),...(restOn.top!=null?{top:restOn.top-y0}:{}),...(restOn.cabinetMin!=null?{cabinetMin:restOn.cabinetMin-y0}:{})}:null,group:container,seed,bakePrefix,
        routeGeometry:(g,emit)=>{
          bakeMatrix(g,frame.clone().invert());const previous=localTransform;localTransform=null;
          try{route(g,modelSlot,emit);}finally{localTransform=previous;}
        }});
    };
    const modelOpening=(model,index,a,b,low,cap,d,minLow=low,{topAligned=false,frontMin=null,back=0}={})=>{
      const probe=fitted(model,index,a,b,minLow,cap,back,d,frontMin,null,'appliance',null,null,{measureOnly:true});
      if(!probe?.size)return null;
      // Give back lower storage before allowing any height shrink. Width still
      // controls the uniform scale, so narrow towers do not drop unnecessarily.
      const naturalH=probe.size.y*I*Math.min(1,(b-a)/(probe.size.x*I));
      const bottom=topAligned?Math.max(minLow,cap-naturalH):Math.max(minLow,Math.min(low,cap-naturalH));
      const fit=fitted(model,index,a,b,bottom,cap,back,d,frontMin,null,'appliance',null,null,
        minLow<low?{lowerCabinetTop:bottom}:{});
      const size=fit?.fittedSize??probe.fittedSize;
      return {bottom,top:Math.min(cap,bottom+size.y),width:size.x};
    };
    const openingStiles=(a,b,opening,d,[left,right]=[true,true])=>{
      const w=(b-a-opening.width)/2;
      if(w<I/16-EPS)return;
      if(left)box('doors',a,opening.left??a+w,opening.bottom,opening.top,d-.75*I,d);
      if(right)box('doors',opening.right??b-w,b,opening.bottom,opening.top,d-.75*I,d);
    };
    const openingToe=(a,b,opening,d,toe,[left,right]=[true,true])=>{
      const front=d-(p.style.toe_kick?SIZES.toe_kick_depth_in*I:0),t=.75*I,w=(b-a-opening.width)/2;
      const l=opening.left??a+w,r=opening.right??b-w;
      box('box',l,r,0,opening.bottom,front-t,front);
      if(w<I/16-EPS)return;
      if(left)box('box',a,l,0,toe,front-t,front);
      if(right)box('box',r,b,0,toe,front-t,front);
    };
    const openingAbove=(a,b,y,cap,d,style=p.style.door)=>{
      if(cap-y<4*I-EPS)box('doors',a,b,y,cap,d-.75*I,d);
      else doors(a,b,y,cap,d,true,style);
    };
    const openingCarcass=(a,b,bottom,cap,d,opening,gableBottom=bottom)=>{
      const t=.75*I;
      box('box',a,a+t,gableBottom,cap,0,d-t);box('box',b-t,b,gableBottom,cap,0,d-t);
      box('box',a,b,bottom,cap,0,t);
      box('box',a,b,Math.max(bottom,opening.bottom-t),opening.bottom,0,d-t);
      box('box',a,b,opening.top,Math.min(cap,opening.top+t),0,d-t);
      if(opening.top<cap-t-EPS)box('box',a,b,cap-t,cap,0,d-t);
    };
    const underCounterModel=(e,index,a,b,toe)=>{
      const [left,right]=panelInsets(e),t=.75*I,fitA=a+(left?0:t),fitB=b-(right?0:t);
      const opening=modelOpening(e.model,index,fitA,fitB,0,baseTop,depth,0,{topAligned:true});
      if(!opening)return false;
      opening.left=(fitA+fitB-opening.width)/2;opening.right=(fitA+fitB+opening.width)/2;
      // Levelling legs bring the top to the counter underside. The recessed
      // toe panel closes the floor gap and the feet of the face stiles.
      // External side panels already close their sides; no back is needed.
      if(!left)box('box',a,a+t,toe,baseTop,0,depth-t);
      if(!right)box('box',b-t,b,toe,baseTop,0,depth-t);
      openingStiles(a,b,{...opening,bottom:toe,top:baseTop},depth);
      openingToe(a,b,opening,depth,toe);
      return true;
    };
    const sinkBox=(e,a,b)=>{
      const apron=e.style==='apron',inset=(apron?1.5:3)*I;
      return {l:a+inset,r:b-inset,back:3*I,front:apron?cd:depth-3*I,bot:ct-(apron?10:8)*I};
    };
    const sinkParts=(e,index,a,b)=>{
      const {l,r,back,front:fnt,bot}=sinkBox(e,a,b),apron=e.style==='apron',rim=e.style==='drop_in'?I:0,sinkSlot=e.style==='apron'?'sink-ceramic':'sink';
      if(e.model)fitted(e.model,index,l-rim,r+rim,bot,ct+(rim ? .25*I : 0),back-rim,fnt+rim,null,null,sinkSlot);
      else{
        box(sinkSlot,l,r,bot,bot+.25*I,back,fnt);
        box(sinkSlot,l,l+.25*I,bot,ct,back,fnt);box(sinkSlot,r-.25*I,r,bot,ct,back,fnt);
        box(sinkSlot,l,r,bot,ct,back,back+.25*I);
        box(sinkSlot,l,r,bot,ct,fnt-(apron ? .75 : .25)*I,fnt);
        if(rim){
          box(sinkSlot,l-I,l,ct,ct+.25*I,back-I,fnt+I);box(sinkSlot,r,r+I,ct,ct+.25*I,back-I,fnt+I);
          box(sinkSlot,l,r,ct,ct+.25*I,back-I,back);box(sinkSlot,l,r,ct,ct+.25*I,fnt,fnt+I);
        }
      }
      const x=(a+b)/2;
      if(e.faucet_model)fitted(e.faucet_model,runModelIndex(index,'faucet'),x-4*I,x+4*I,ct,
        !island&&e.upper.type!=='none'?Math.min(ct+16*I,ub):ct+16*I,.5*I,10*I);
      else{
        runFaucet(box,'appliance',x,ct,I);
      }
    };
    const apronStiles=(e,a,b)=>{
      const {l,r,bot}=sinkBox(e,a,b),d=depth-.75*I;
      for(const [left,right] of [[a,l],[r,b]]){
        box('box',left,right,bot,baseTop,0,d);
        box('doors',left,right,bot,baseTop,d,depth);
      }
    };
    const filler=(e,a,b,toe)=>{
      box('doors',a,b,toe,baseTop,depth-.75*I,depth);
      if(high&&e.variant==='fluted'){
        const n=Math.max(2,Math.floor((e.width_in-.25)/.75)),step=(b-a)/n;
        for(let j=0;j<n;j++){const x=a+(j+.5)*step;box('doors',x-.25*I,x+.25*I,toe,baseTop,depth,depth+.25*I);}
      }
    };
    const glassUnit=(a,b,h,d,double=false)=>{
      const n=double?2:1,rail=1.5*I;
      // An open stainless frame, with the dark interior behind the pane.
      box('appliance',a,b,0,h,0,d-1.1*I);
      for(let j=0;j<n;j++){
        const l=a+(b-a)*j/n,r=a+(b-a)*(j+1)/n;
        box('appliance',l,l+rail,0,h,d-I,d);box('appliance',r-rail,r,0,h,d-I,d);
        box('appliance',l+rail,r-rail,0,rail,d-I,d);box('appliance',l+rail,r-rail,h-rail,h,d-I,d);
        box('dark',l+rail,r-rail,rail,h-rail,d-1.05*I,d-I);
        box('glass',l+rail,r-rail,rail,h-rail,d-.05*I,d);
        if(high){
          const nearStart=applianceHandleRight(run,f,a,b);
          const x=double?(j===0?r-2*I:l+2*I):nearStart?r-2*I:l+2*I;
          box('hardware',x-.25*I,x+.25*I,h*.35,h*.7,d,d+I);
        }
      }
    };
    const fridgePanelTop=e=>e.upper.type==='stacked'?ceilingTop:Math.max(top,SIZES.fridge_height_in*I);
    const sidePanels=(e,a,b,panelDepth)=>{
      const [left,right]=panelInsets(e),tall=e.type==='fridge'||e.type==='wine_column';
      const fridgeStack=e.type==='fridge'&&e.upper.type==='stacked';
      const h=e.type==='fridge'?fridgePanelTop(e):tall?top:baseTop,d=panelDepth;
      if(left)box('doors',a,a+left,0,h,0,d);
      if(right)box('doors',b-right,b,0,h,0,d);
      // Crown spans the gables as well as the narrowed bridge above a tall machine.
      if(!tallStack&&!fridgeStack&&tall&&(left||right)&&(e.type!=='fridge'||top>72*I+EPS))crown(a,b,d);
      return [a+left,b-right];
    };
    const rangeModelTop=e=>Math.min(ct+12*I,!island&&e.upper.type!=='none'?ub:Infinity);
    // The same lower builders serve wall runs, island fronts and live drags.
    const newLower=(e,index,a,b,toe)=>{
      const model=!!e.model&&!!buildApplianceModel;
      if(e.type==='filler'){
        box('box',a,b,0,toe,0,depth-SIZES.toe_kick_depth_in*I);
        box('box',a,b,toe,baseTop,0,depth-.75*I);filler(e,a,b,toe);return true;
      }
      if(e.type==='rangetop'){
        const fit=model?fitted(e.model,index,a,b,0,ct,0,cd,null,null,'appliance',null,{plane:ct,front:cd,top:ct+2*I,cabinetMin:toe+8*I}):null;
        const low=Number.isFinite(fit?.bottom)?Math.max(toe+8*I,Math.min(ct-6*I,fit.bottom)):ct-6*I;
        box('box',a,b,0,toe,0,depth-SIZES.toe_kick_depth_in*I);
        box('box',a,b,toe,low,0,depth-.75*I);
        if(e.variant==='doors')doors(a,b,toe,low,depth);
        else for(let j=0;j<2;j++)front(a,b,toe+(low-toe)*j/2,toe+(low-toe)*(j+1)/2,depth,true);
        if(!model){
          box('appliance',a,b,low,ct+I,0,cd);
          box('dark',a+I,b-I,ct+I,ct+1.75*I,2*I,cd-I);
          if(high){const n=Math.max(4,Math.round(e.width_in/6)),y=ct-3.25*I;
            for(let j=0;j<n;j++){const x=a+(j+.5)*(b-a)/n;box('dark',x-.75*I,x+.75*I,y-.75*I,y+.75*I,cd,cd+I);}}
        }
        return true;
      }
      if(e.type==='beverage_fridge'){
        if(model){if(!underCounterModel(e,index,a,b,toe))fitted(e.model,index,a,b,0,baseTop,0,depth);}
        else glassUnit(a,b,baseTop,depth);
        return true;
      }
      if(e.type==='dishwasher'&&model&&underCounterModel(e,index,a,b,toe))return true;
      if(e.type==='wine_column'){
        const h=Math.min(84*I,top);
        const opening=model?modelOpening(e.model,index,a,b,0,top-.75*I,depth):null;
        if(opening){
          openingCarcass(a,b,0,top,depth,opening);openingStiles(a,b,opening,depth);
          openingAbove(a,b,opening.top,top,depth,tallStack?stackedStyle(e):p.style.door);
          if(!tallStack&&!panelInsets(e).some(Boolean))crown(a,b,depth);
          return true;
        }
        if(model)fitted(e.model,index,a,b,0,h,0,depth);
        else{
          glassUnit(a,b,h,depth,e.variant==='double');
          if(high)for(let y=6*I;y<h-1.5*I;y+=6*I)box('box',a+1.5*I,b-1.5*I,y,y+.5*I,2*I,depth-.25*I);
        }
        cabinet(a,b,h,top,depth,true,'cabinet',21,tallStack?stackedStyle(e):null);if(!tallStack&&!panelInsets(e).some(Boolean))crown(a,b,depth);return true;
      }
      if(e.type==='appliance_bay'){
        box('box',a,b,0,toe,0,depth-SIZES.toe_kick_depth_in*I);
        const t=.75*I,d=depth-t,bayTop=baseTop-6*I;
        box('box',a,a+t,toe,baseTop,0,d);box('box',b-t,b,toe,baseTop,0,d);
        box('box',a+t,b-t,toe,toe+t,0,d);box('box',a+t,b-t,toe,baseTop,0,t);
        front(a,b,bayTop,baseTop,depth,true);
        if(model)fitted(e.model,index,a+t,b-t,toe+t,bayTop,0,depth-.5*I);
        else{
          const inner=b-a-2*t,w=(inner-.5*I)/2,y=toe+t,z1=depth-.5*I,z0=z1-20*I,wall=.5*I;
          for(let j=0;j<2;j++){
            const l=a+t+j*(w+.5*I),r=l+w;
            if(!high)box('doors',l,r,y,y+9*I,z0,z1);
            else{
              box('doors',l,r,y,y+wall,z0,z1);
              box('doors',l,l+wall,y,y+9*I,z0,z1);box('doors',r-wall,r,y,y+9*I,z0,z1);
              box('doors',l+wall,r-wall,y,y+9*I,z0,z0+wall);box('doors',l+wall,r-wall,y,y+9*I,z1-wall,z1);
            }
          }
        }
        return true;
      }
      return false;
    };
    if(tub){
      buildFreestandingTub({THREE,box,route,fitted},{p,high});
    }else if(bath){
      if(!noFillSpan)buildBathParts({THREE,box,route,front,doors,fitted,cutCounter,faucet:runFaucet},{p,f,high,counts,badUppers,wetTop:runTop(building,run)?.top_in??108});
    }else if(built){
      if(!noFillSpan)buildBuiltInParts({THREE,box,route,front,doors,handle,bakeMatrix,buildApplianceModel},
        {building,run,p,f,top,high,frame,container,seed,bakePrefix});
    }else if(table){
      const w=p.length_in*I,d=p.width_in*I,h=p.height_in*I,t=3.5*I,inset=p.legs==='inset'?3*I:0,under=h-1.5*I;
      box('counter',0,w,under,h,0,d);counts.counters++;
      // Omit faces buried in the top, legs or floor: 68 triangles at either tier.
      const part=(a,b,y0,y1,z0,z1,keep)=>{
        const raw=boxGeometry(b-a,y1-y0,z1-z0),flat=raw.index?raw.toNonIndexed():raw;
        const indices=[],n=flat.attributes.normal;
        for(let i=0;i<n.count;i+=3)if(keep(n.getX(i),n.getY(i),n.getZ(i)))indices.push(i,i+1,i+2);
        const g=new THREE.BufferGeometry();
        for(const [name,attr] of Object.entries(flat.attributes))g.setAttribute(name,new THREE.Float32BufferAttribute(indices.flatMap(i=>Array.from(attr.array.slice(i*attr.itemSize,(i+1)*attr.itemSize))),attr.itemSize));
        g.translate((a+b)/2,(y0+y1)/2,(z0+z1)/2);
        const pos=g.attributes.position,normal=g.attributes.normal,uv=g.attributes.uv;
        for(let i=0;i<pos.count;i++)uv.setXY(i,Math.abs(normal.getX(i))>.5?pos.getZ(i):pos.getX(i),Math.abs(normal.getY(i))>.5?pos.getZ(i):pos.getY(i));
        if(flat!==raw)flat.dispose();raw.dispose();route(g,'box');
      };
      for(const [x,z] of [[inset,inset],[w-inset-t,inset],[inset,d-inset-t],[w-inset-t,d-inset-t]])part(x,x+t,0,under,z,z+t,(_x,y)=>Math.abs(y)<.5);
      for(const z of [inset+.5*I,d-inset-1.25*I])part(inset+t,w-inset-t,under-4*I,under,z,z+.75*I,(x,y)=>Math.abs(x)<.5&&y<.5);
      for(const x of [inset+.5*I,w-inset-1.25*I])part(x,x+.75*I,under-4*I,under,inset+t,d-inset-t,(_x,y,z)=>Math.abs(z)<.5&&y<.5);
    }else if(island){
      const [loX,loZ]=f.counter.lo,[hiX,hiZ]=f.counter.hi,bw=f.box.hi[0],bd=f.box.hi[1];
      const toe=p.style.toe_kick?SIZES.toe_kick_height_in*I:0;
      const frontTransform=new THREE.Matrix4().makeTranslation(0,0,depth).multiply(new THREE.Matrix4().makeScale(1,1,-1));
      const columns=[];
      let cursor=0;
      for(let index=0;index<p.elements.length;index++){
        const e=p.elements[index],a=cursor,b=cursor+elementFootprintIn(p,e)*I;cursor=b;
        columns.push({index,e,a,b});
      }
      localTransform=frontTransform;
      for(const {index,e,a:outerA,b:outerB} of columns){
        depth=baseDepth+(e.forward_in??0)*I;cd=baseCd+(e.forward_in??0)*I;
        const [a,b]=sidePanels(e,outerA,outerB,depth);
        const model=!!e.model&&!!buildApplianceModel;
        if(!newLower(e,index,a,b,toe)){
          if(!['range','dishwasher'].includes(e.type)){
            box('box',a,b,0,toe,0,depth-SIZES.toe_kick_depth_in*I);
            box('box',a,b,toe,e.type==='sink'?sinkBox(e,a,b).bot:baseTop,0,depth-.75*I);
            if(e.type==='sink'&&e.style!=='apron'&&b>a+EPS){
              const cap=ct-8*I,d=depth-.75*I,gable=Math.min(.75*I,(b-a)/2);
              box('box',a,a+gable,cap,baseTop,0,d);box('box',b-gable,b,cap,baseTop,0,d);
              box('box',a+gable,b-gable,cap,baseTop,0,.75*I);
            }
            if(e.type==='sink'&&e.style==='apron')apronStiles(e,a,b);
            if(e.type==='filler')box('doors',a,b,toe,baseTop,depth-.75*I,depth);
            else if(e.type==='base'&&e.variant==='drawers'){
              let y=baseTop;for(const h of [6,10.5,10.5]){front(a,b,y-h*I,y,depth,true);y-=h*I;}
            }else if(e.type==='sink'&&e.style==='apron')doors(a,b,toe+I,ct-10*I,depth);
            else{front(a,b,baseTop-6*I,baseTop,depth,true);doors(a,b,toe+I,baseTop-6*I,depth);}
          }
          if(model){
            if(e.type==='cooktop')fitted(e.model,index,a+I,b-I,ct,ct+2*I,I,depth-I,null,null,'appliance',null,{plane:ct,front:cd});
            else if(e.type!=='sink')fitted(e.model,index,a,b,0,e.type==='range'?rangeModelTop(e):baseTop,0,depth);
          }else if(e.type==='dishwasher'){
            box('appliance',a,b,0,baseTop,0,depth);handle(a,b,baseTop-4*I,baseTop-2*I,depth,true,false,1,true);
          }else if(e.type==='range'){
            box('appliance',a,b,0,ct-I,0,depth);box('dark',a,b,ct-I,ct,0,depth);
            applianceFront(a,b,4*I,baseTop-3*I,depth+.25*I);box('appliance',a,b,ct,ct+4*I,0,2*I);
          }
          if(e.type==='cooktop'&&!model)box('dark',a+2*I,b-2*I,ct,ct+.25*I,2*I,depth-2*I);
          if(e.type==='sink')sinkParts(e,index,a,b);
        }
      }
      depth=baseDepth;cd=baseCd;
      // Base storage is shared by the independent back row and side-facing ends.
      const storage=(e,a,b,d,finished=false,outer=null)=>{
        const t=.75*I;
        box('box',a+(outer?.left?t:0),b-(outer?.right?t:0),0,toe,0,d-SIZES.toe_kick_depth_in*I);
        if(e.type==='shelves'){
          // Adjacent end bays share a single gable, half in each bay.
          const carcass=finished?d-t:d,left=outer?.left===false?t/2:t,right=outer?.right===false?t/2:t;
          box(outer?.left?'doors':'box',a,a+left,outer?.left?0:toe,baseTop,0,carcass);box(outer?.right?'doors':'box',b-right,b,outer?.right?0:toe,baseTop,0,carcass);
          if(finished){box('doors',a,a+left,outer?.left?0:toe,baseTop,carcass,d);box('doors',b-right,b,outer?.right?0:toe,baseTop,carcass,d);}
          box('box',a+left,b-right,toe,baseTop,0,t);
          for(const y of [toe,toe+(baseTop-toe)/3,toe+2*(baseTop-toe)/3]){
            box('box',a+left,b-right,y,y+t,0,carcass);if(finished)box('doors',a+left,b-right,y,y+t,carcass,d);
          }
        }else{
          box('box',a+(outer?.left?t:0),b-(outer?.right?t:0),toe,baseTop,0,d-t);
          if(outer?.left)box('doors',a,a+t,0,baseTop,0,d-t);
          if(outer?.right)box('doors',b-t,b,0,baseTop,0,d-t);
          if(e.type==='filler'){
            const savedDepth=depth;depth=d;filler(e,a,b,toe);depth=savedDepth;
          }
          else if(e.variant==='drawers'){
            let y=baseTop;for(const h of [6,10.5,10.5]){front(a,b,y-h*I,y,d,true);y-=h*I;}
          }else doors(a,b,toe,baseTop,d,false,p.style.door,e.splitIn??21);
        }
      };
      if(p.faces==='both'){
        localTransform=new THREE.Matrix4().makeTranslation(0,0,baseDepth);
        const backDepth=p.back.depth_in*I,span=islandBackSpan(p),start=span.start*I,end=span.end*I;
        const outer=(a,b)=>({left:['cabinet','shelves'].includes(p.ends.left)&&Math.abs(a-start)<EPS?false:undefined,
          right:['cabinet','shelves'].includes(p.ends.right)&&Math.abs(b-end)<EPS?false:undefined});
        if(span.width>=6-EPS&&p.back.elements?.length){
          let x=start;for(const e of p.back.elements){const next=x+elementFootprintIn(p,e)*I;storage(e,x,next,backDepth,true,outer(x,next));x=next;}
        }else if(span.width>=6-EPS){
          const bays=Math.ceil((end-start)/(36*I)-EPS),w=(end-start)/bays;
          for(let j=0;j<bays;j++)storage({type:'base',splitIn:21},start+j*w,start+(j+1)*w,backDepth);
        }
        localTransform=null;
      }else{
        localTransform=null;
        box('doors',0,bw,0,baseTop,depth,depth+.75*I);
      }
      // Counter slab with per-side overhangs, minus sink basin and range cut-outs.
      const subRect=(list,l,r,zb,zt)=>list.flatMap(([x0,x1,z0,z1])=>
        r<=x0+EPS||l>=x1-EPS||zt<=z0+EPS||zb>=z1-EPS?[[x0,x1,z0,z1]]:
        [[x0,Math.max(x0,l),z0,z1],[Math.min(x1,r),x1,z0,z1],
         [Math.max(x0,l),Math.min(x1,r),z0,Math.max(z0,zb)],
         [Math.max(x0,l),Math.min(x1,r),Math.min(z1,zt),z1]]
          .filter(([a0,b0,c0,d0])=>b0-a0>EPS&&d0-c0>EPS));
      const forward=Math.max(0,...columns.map(({e})=>e.forward_in??0))*I;
      let rects=forward?columns.map(({e,a,b},j)=>[j===0?loX:a,j===columns.length-1?hiX:b,-(SIZES.counter_depth_in-SIZES.base_depth_in)*I-(e.forward_in??0)*I,hiZ]):[[loX,hiX,loZ,hiZ]];
      for(const {e,a,b} of columns){
        if(e.type==='sink'){
          depth=baseDepth+(e.forward_in??0)*I;cd=baseCd+(e.forward_in??0)*I;
          const {l,r,front}=sinkBox(e,a,b);
          // Island front is reflected; an apron cut reaches through its overhang.
          rects=subRect(rects,l,r,baseDepth-front,baseDepth-3*I);
        }
        else if(['range','rangetop'].includes(e.type))rects=subRect(rects,a,b,loZ,baseDepth);
      }
      depth=baseDepth;cd=baseCd;
      counts.counters=rects.length?1:0;
      for(const [l,r,z0,z1] of rects)prism('counter',[[l,z0],[r,z0],[r,z1],[l,z1]],baseTop,ct);
      // Ends: panel, waterfall, legs (+ 4 in apron), or none.
      const backPanelZ=p.faces==='front'?.75*I:0,leg=3.5*I,apronH=4*I,apronT=1.5*I,thk=SIZES.counter_thickness_in*I;
      for(const side of ['left','right']){
        const requested=p.ends[side],zoneStart=baseDepth+backPanelZ,zoneEnd=p.faces==='both'&&p.seating.side!=='back'?bd:hiZ;
        const kind=['cabinet','shelves'].includes(requested)&&zoneEnd-zoneStart<9*I-EPS?'panel':requested;
        const endColumn=columns[side==='left'?0:columns.length-1],front=-(endColumn.e.forward_in??0)*I;
        const counterFront=front-(SIZES.counter_depth_in-SIZES.base_depth_in)*I;
        if(kind==='panel'||kind==='full_panel'){
          const z0=kind==='full_panel'?counterFront:front,z1=kind==='full_panel'?hiZ:bd+backPanelZ;
          if(side==='left')box('doors',-.75*I,0,0,baseTop,z0,z1);
          else box('doors',bw,bw+.75*I,0,baseTop,z0,z1);
        }else if(kind==='cabinet'||kind==='shelves'){
          // Finish the front run as well as the storage behind it, down to the floor.
          if(side==='left')box('doors',-.75*I,0,0,baseTop,front,zoneStart);
          else box('doors',bw,bw+.75*I,0,baseTop,front,zoneStart);
          // Rotate the same storage builder so its fronts open out of this end.
          localTransform=new THREE.Matrix4().makeBasis(new THREE.Vector3(0,0,side==='left'?1:-1),
            new THREE.Vector3(0,1,0),new THREE.Vector3(side==='left'?-1:1,0,0))
            .setPosition(side==='left'?p.ends.depth_in*I:bw-p.ends.depth_in*I,0,side==='left'?zoneStart:zoneEnd);
          const length=zoneEnd-zoneStart,bays=Math.ceil(length/(36*I)-EPS),w=length/bays;
          for(let j=0;j<bays;j++)storage({type:kind==='cabinet'?'base':'shelves',splitIn:21},j*w,(j+1)*w,p.ends.depth_in*I,true,{left:j===0,right:j===bays-1});
          localTransform=null;
        }else if(kind==='waterfall'){
          if(side==='left')box('counter',loX,loX+thk,0,baseTop,counterFront,hiZ);
          else box('counter',hiX-thk,hiX,0,baseTop,counterFront,hiZ);
        }else if(kind==='legs'){
          if(p.seating.side!==side){
            // Furniture end: legs stand outside the box, with 1.5 in of counter beyond them.
            const [lx0,lx1]=side==='left'?[-leg,0]:[bw,bw+leg];
            const back=p.seating.side==='back'?hiZ-1.5*I:bd+backPanelZ;
            box('box',lx0,lx1,0,baseTop,front,front+leg);
            box('box',lx0,lx1,0,baseTop,back-leg,back);
            const [ax0,ax1]=side==='left'?[-leg,-leg+apronT]:[bw+leg-apronT,bw+leg];
            box('box',ax0,ax1,baseTop-apronH,baseTop,front+leg,back-leg);
            continue;
          }
          const [lx0,lx1]=side==='left'?[loX,loX+leg]:[hiX-leg,hiX];
          box('box',lx0,lx1,0,baseTop,counterFront,counterFront+leg);
          box('box',lx0,lx1,0,baseTop,hiZ-leg,hiZ);
          const [ax0,ax1]=side==='left'?[loX,loX+apronT]:[hiX-apronT,hiX];
          box('box',ax0,ax1,baseTop-apronH,baseTop,counterFront+leg,hiZ-leg);
          if(side==='left'&&lx1<-EPS){
            box('box',lx1,0,baseTop-apronH,baseTop,counterFront,counterFront+apronT);
            box('box',lx1,0,baseTop-apronH,baseTop,hiZ-apronT,hiZ);
          }else if(side==='right'&&lx0>bw+EPS){
            box('box',bw,lx0,baseTop-apronH,baseTop,counterFront,counterFront+apronT);
            box('box',bw,lx0,baseTop-apronH,baseTop,hiZ-apronT,hiZ);
          }
        }
      }
    }else{
    const counterSpans=[],fridgeOpenings=new Map();
    const cornerElement=new Map();
    for(const c of runPairs.filter(c=>c.owner===run.id)){
      const index=c.end==='start'?0:p.elements.length-1;cornerElement.set(index,c);counts.corners++;
      const a=Math.min(c.x,c.x+c.sign*depth),b=Math.max(c.x,c.x+c.sign*depth);
      const toe=p.style.toe_kick?SIZES.toe_kick_height_in*I:0;
      if(c.style==='blind'){
        box('box',a,b,0,toe,0,depth-SIZES.toe_kick_depth_in*I);
        // The blind storage square is behind the returning run. Its usable
        // door and dead panel go on the exposed remainder of the owner below.
        box('box',a,b,toe,baseTop,0,depth-.75*I);
      }else{
        const recess=SIZES.toe_kick_depth_in*I*Math.SQRT2;
        if(toe>EPS)prism('box',c.sign>0?[[a,0],[b-recess,0],[a,depth-recess]]:[[a+recess,0],[b,0],[b,depth-recess]],0,toe);
        const inset=.75*I*Math.SQRT2;
        prism('box',c.sign>0?[[a,0],[b-inset,0],[a,depth-inset]]:[[a+inset,0],[b,0],[b,depth-inset]],toe,baseTop);
        // Two hinged fronts across the diagonal, transformed in the run frame.
        const width=depth*Math.SQRT2;
        localTransform=new THREE.Matrix4().makeRotationY(c.sign>0?Math.PI/4:-Math.PI/4);
        localTransform.setPosition(a,0,c.sign>0?depth:0);
        doors(0,width,toe,baseTop,0);
        localTransform=null;
      }
    }
    for(const s of f.elements){
      const e=p.elements[s.index],outerA=s.lo_ft,outerB=s.hi_ft,tall=['oven_tower','pantry','wine_column'].includes(e.type)||e.type==='fridge'&&e.variant==='panel';
      const runUpperTop=top;
      tallStack=['oven_tower','pantry','wine_column'].includes(e.type)&&e.upper.type==='stacked';
      if(tallStack)top=stackedSplit(ub,ceilingTop);
      const model=!!e.model&&!!buildApplianceModel;
      depth=baseDepth+(e.forward_in??0)*I;cd=baseCd+(e.forward_in??0)*I;
      const [a,b]=sidePanels(e,outerA,outerB,depth);
      let ca=a,cb=b;const corner=cornerElement.get(s.index);
      if(corner){if(corner.sign>0)ca=Math.max(ca,corner.x+baseDepth);else cb=Math.min(cb,corner.x-baseDepth);}
      const toe=p.style.toe_kick?SIZES.toe_kick_height_in*I:0;
      const turn=e.faces==='end'?endSign(s.index):0,bodyA=ca+(turn<0?.75*I:0),bodyB=cb-(turn>0?.75*I:0);
      const ovenOpening=model&&e.type==='oven_tower'?modelOpening(e.model,s.index,a,b,24*I,top-.75*I,depth,Math.min(24*I,toe+12*I)):null;
      const fridgeBandTop=e.upper.type==='stacked'?stackedSplit(72*I,ceilingTop):top;
      const fridgeCabinet=e.type==='fridge'&&(e.variant==='panel'||e.upper.type!=='none');
      const fridgeDepth=e.variant==='bare'?(SIZES.fridge_depth_in+(e.forward_in??0))*I:depth;
      // Panelled models fit between the retained 0.75 in carcass gables.
      const fridgeInset=e.variant==='panel'?.75*I:0;
      const fridgeOpening=model&&e.type==='fridge'?modelOpening(e.model,s.index,a+fridgeInset,b-fridgeInset,0,
        fridgeCabinet?fridgeBandTop-.75*I:panelInsets(e).some(Boolean)?fridgePanelTop(e):runTop(building,{...run,top:'ceiling'}).top_in*I,fridgeDepth,0,
        {frontMin:e.variant==='bare'?(panelInsets(e).some(Boolean)?fridgeDepth:depth):null,back:fridgeInset}):null;
      if(fridgeOpening){
        fridgeOpenings.set(s.index,fridgeOpening);
        if(e.variant==='panel'){
          openingCarcass(a,b,0,fridgeBandTop,depth,fridgeOpening,toe);
          openingToe(a,b,fridgeOpening,depth,toe);
          openingAbove(a,b,fridgeOpening.top,fridgeBandTop,depth,e.upper.type==='stacked'?stackedStyle(e):e.upper.type==='glass'?'glass':p.style.door);
          if(e.upper.type==='stacked'){
            cabinet(a,b,fridgeBandTop,ceilingTop,depth,true,'cabinet',21,stackedStyle(e,true));
            if(p.style.crown)box('box',a,b,Math.max(fridgeBandTop,ceilingTop-3*I),ceilingTop,depth-.75*I,depth+.5*I);
          }
        }
        openingStiles(a,b,e.variant==='panel'?{...fridgeOpening,bottom:toe}:fridgeOpening,depth,e.variant==='panel'?[true,true]:panelInsets(e).map(Boolean));
      }
      const lowerBuilt=newLower(e,s.index,a,b,toe);
      if(!lowerBuilt){
        if(!['range','dishwasher','fridge'].includes(e.type)||e.type==='fridge'&&e.variant==='panel'&&!model){
          box('box',bodyA,bodyB,0,toe,0,depth-SIZES.toe_kick_depth_in*I);
          if(tall){
            const d=depth-.75*I,low=24*I,highTop=Math.min(top,(e.variant==='double_oven'?84:72)*I);
            // Unsized records retain their legacy band gap exactly.
            const bands=model&&e.type==='oven_tower'&&!ovenOpening?[[toe,low],[highTop,top]]:[[toe,top]];
            for(const [y0,y1] of bands)if(cb>ca+EPS&&y1>y0+EPS){
              const gable=Math.min(.75*I,(bodyB-bodyA)/2);
              box('box',bodyA,bodyA+gable,y0,y1,0,d);box('box',bodyB-gable,bodyB,y0,y1,0,d);
              box('box',bodyA,bodyB,y0,y1,0,.75*I);
            }
            box('box',bodyA,bodyB,toe,toe+.75*I,0,d);
            if(!model||e.type!=='oven_tower'||highTop<top-EPS||ovenOpening)box('box',bodyA,bodyB,top-.75*I,top,0,d);
            if(ovenOpening){
              box('box',bodyA,bodyB,ovenOpening.bottom-.75*I,ovenOpening.bottom,0,d);
              if(ovenOpening.top<top-.75*I-EPS)box('box',bodyA,bodyB,ovenOpening.top,Math.min(top,ovenOpening.top+.75*I),0,d);
            }
          }
          else{
            box('box',ca,cb,toe,e.type==='sink'?sinkBox(e,ca,cb).bot:baseTop,0,depth-.75*I);
            if(e.type==='sink'&&e.style!=='apron'&&cb>ca+EPS){
              const cap=ct-8*I,d=depth-.75*I,gable=Math.min(.75*I,(cb-ca)/2);
              box('box',ca,ca+gable,cap,baseTop,0,d);box('box',cb-gable,cb,cap,baseTop,0,d);
              box('box',ca+gable,cb-gable,cap,baseTop,0,.75*I);
            }
            if(e.type==='sink'&&e.style==='apron')apronStiles(e,ca,cb);
            if(corner?.style==='blind'){
              const panel=Math.min(6*I,(cb-ca)/3);
              const da=corner.sign>0?ca+panel:ca,db=corner.sign>0?cb:cb-panel;
              box('doors',corner.sign>0?ca:cb-panel,corner.sign>0?ca+panel:cb,toe+reveal/2,baseTop-reveal/2,depth-.75*I,depth);
              doors(da,db,toe,baseTop,depth);
            }else if(e.type==='filler')box('doors',ca,cb,toe,baseTop,depth-.75*I,depth);
            else if(e.type==='base'&&e.variant==='drawers'){
              let y=baseTop;for(const h of [6,10.5,10.5]){front(ca,cb,y-h*I,y,depth,true);y-=h*I;}
            }else if(e.type==='sink'&&e.style==='apron')doors(ca,cb,toe+I,ct-10*I,depth);
            else{front(ca,cb,baseTop-6*I,baseTop,depth,true);doors(ca,cb,toe+I,baseTop-6*I,depth);}
          }
        }
        if(model){
          const bottom=e.type==='oven_tower'?24*I:0;
          const h=e.type==='fridge'?(e.variant==='panel'?top:SIZES.fridge_height_in*I):e.type==='oven_tower'?Math.min(top,(e.variant==='double_oven'?84:72)*I)-bottom:e.type==='range'?rangeModelTop(e):baseTop;
          if(e.type==='cooktop')fitted(e.model,s.index,a+I,b-I,ct,ct+2*I,I,depth-I,null,null,'appliance',null,{plane:ct,front:cd});
          else if(e.type!=='sink'&&!ovenOpening&&!fridgeOpening)fitted(e.model,s.index,a,b,bottom,bottom+h,0,
            e.type==='fridge'&&e.variant==='bare'?(SIZES.fridge_depth_in+(e.forward_in??0))*I:depth,
             e.type==='fridge'&&e.variant==='bare'?(panelInsets(e).some(Boolean)?(SIZES.fridge_depth_in+(e.forward_in??0))*I:depth):null);
        }else if(e.type==='dishwasher'){
          box('appliance',a,b,0,baseTop,0,depth);handle(a,b,baseTop-4*I,baseTop-2*I,depth,true,false,1,true);
        }else if(e.type==='range'){
          box('appliance',a,b,0,ct-I,0,depth);box('dark',a,b,ct-I,ct,0,depth);
          applianceFront(a,b,4*I,baseTop-3*I,depth+.25*I);box('appliance',a,b,ct,ct+4*I,0,2*I);
        }else if(e.type==='fridge'&&e.variant==='bare'){
          const d=(SIZES.fridge_depth_in+(e.forward_in??0))*I,h=SIZES.fridge_height_in*I;
          box('appliance',a,b,0,h,0,d-I);box('appliance',a,b,0,22*I,d-I,d);
          const mid=(a+b)/2;box('appliance',a,mid-gap/2,22*I,h,d-I,d);box('appliance',mid+gap/2,b,22*I,h,d-I,d);
          handle(a,b,12*I,14*I,d,true,false,1,true);handle(a,mid,22*I,h,d,false,false,1,true);handle(mid,b,22*I,h,d,false,false,-1,true);
        }
        if(e.type==='pantry'||e.type==='fridge'&&e.variant==='panel'&&!model){
          const mid=tallStack?Math.min(ub,top):top/2;
          if(e.faces==='end'){endFront(a,b,toe,top,depth,s.index,false,p.style.door,Math.min(mid,runUpperTop/2)-3*I-reveal/2,e.splitIn??21);box('doors',a,b,toe,top,depth-.75*I,depth);}
          else{doors(a,b,toe,mid,depth);doors(a,b,mid,top,depth,true,tallStack?stackedStyle(e):p.style.door);}
        }
        if(e.type==='oven_tower'){
          const low=ovenOpening?.bottom??24*I,mid=54*I,highTop=ovenOpening?.top??(e.variant==='double_oven'?84*I:72*I);
          if(!model){applianceFront(a,b,low,Math.min(top,mid),depth);applianceFront(a,b,mid,Math.min(top,highTop),depth);}
          doors(a,b,toe,low,depth);
          if(ovenOpening)openingStiles(a,b,ovenOpening,depth);
          const frontBottom=Math.min(top,highTop);
          if(top-frontBottom<4*I-EPS)box('doors',a,b,frontBottom,top,depth-.75*I,depth);
          else doors(a,b,frontBottom,top,depth,true,tallStack?stackedStyle(e):p.style.door);
        }
        if(tall&&!tallStack&&!(fridgeOpening&&e.upper.type==='stacked'))crown(a,b,depth);
        if(!['oven_tower','pantry','fridge','range','rangetop','wine_column'].includes(e.type))counterSpans.push([outerA,outerB,cd]);
        if(e.type==='cooktop'&&!model)box('dark',a+2*I,b-2*I,ct,ct+.25*I,2*I,depth-2*I);
        if(e.type==='sink')sinkParts(e,s.index,a,b);
      }
      top=runUpperTop;tallStack=false;
      if(['beverage_fridge','appliance_bay','filler'].includes(e.type)||e.type==='dishwasher'&&lowerBuilt)counterSpans.push([outerA,outerB,cd]);
      depth=baseDepth;cd=baseCd;
      // Window slabs are subtracted in both dimensions, leaving material below
      // the sill and above a low head as well as at either jamb.
      if(!['oven_tower','pantry','fridge','wine_column'].includes(e.type)){
        let ba=outerA,bb=outerB;
        for(const c of runPairs.filter(c=>c.other===run.id&&s.index===(c.end==='start'?0:p.elements.length-1))){
          const edge=c.x+c.sign*.375*I;
          if(c.sign>0)ba=edge;else bb=edge;
        }
        const full=p.backsplash==='full'||e.backsplash==='full',ut=e.upper.type;
        const splashTop=e.upper.hutch?ct:full&&['none','shelf','floating_shelf','hood','chimney_hood'].includes(ut)?ceilingTop:ut==='chimney_hood'?66*I:ut==='hood'?ub+6*I:ub;
        let rects=[[ba,bb,ct,splashTop]];
        if(ut==='chimney_hood')for(const side of hoodCanopySides(p,f,s)){
          if(!side.clear)continue;
          const n=f.elements[side.element],nu=p.elements[side.element].upper.type;
          if(['none','shelf','floating_shelf','chimney_hood'].includes(nu))continue;
          const y0=p.elements[side.element].upper.hutch?ct:ub;
          if(Math.abs(n.hi_ft-a)<EPS)rects.push([a-3*I,a,y0,full?ceilingTop:66*I]);
          if(Math.abs(n.lo_ft-b)<EPS)rects.push([b,b+3*I,y0,full?ceilingTop:66*I]);
        }
        for(const o of building.openings||[]){
          if(lost(o)||o.kind!=='window')continue;
          const span=lineSpan(f.line,o.wall,o.at-o.width/2,o.at+o.width/2);if(!span)continue;
          const [l,r]=span,bot=(level.elevation||0)+o.sill-floor,t=(level.elevation||0)+o.head-floor;
          rects=rects.flatMap(([x0,x1,y0,y1])=>r<=x0||l>=x1||t<=y0||bot>=y1?[[x0,x1,y0,y1]]:
            [[x0,Math.max(x0,l),y0,y1],[Math.min(x1,r),x1,y0,y1],[Math.max(x0,l),Math.min(x1,r),y0,Math.max(y0,bot)],[Math.max(x0,l),Math.min(x1,r),Math.min(y1,t),y1]]);
        }
        for(const [l,r,y0,y1] of rects)box('backsplash',l,r,y0,y1,0,.375*I);
      }
    }
    depth=baseDepth;cd=baseCd;
    const shelfBoards=[];
    // Clip the counter cabinets independently so a low window cannot remove the normal upper above it.
    for(const s of runUpperCuts(building,run,{counter:true})){
      const e=p.elements[s.element];if(ub-ct<6*I-EPS)continue;
      let a=s.lo_ft,b=s.hi_ft;
      for(const n of f.elements){if(p.elements[n.index].upper.type!=='chimney_hood')continue;if(Math.abs(a-n.hi_ft)<EPS)a+=3*I;if(Math.abs(b-n.lo_ft)<EPS)b-=3*I;}
      cabinet(a,b,ct,ub,ud,true,'cabinet',21,p.style.door==='glass'?'shaker':p.style.door);
    }
    for(const s of runUpperCuts(building,run)){
      const e=p.elements[s.element],type=e.upper.type;
      let a=s.lo_ft,b=s.hi_ft;
      // A chimney canopy extends 3 in into its neighbours; their uppers butt to it.
      if(details&&type!=='chimney_hood'&&!['oven_tower','pantry','fridge','wine_column'].includes(e.type))for(const n of f.elements){
        if(p.elements[n.index].upper.type!=='chimney_hood')continue;
        if(Math.abs(a-n.hi_ft)<EPS)a+=3*I;
        if(Math.abs(b-n.lo_ft)<EPS)b-=3*I;
      }
      const stackedTall=type==='stacked'&&STACKED_TALL_TYPES.includes(e.type);
      if(e.type==='fridge'&&e.variant==='panel')continue;
      const fridgeOpening=fridgeOpenings.get(s.element);
      if(fridgeOpening&&(e.alcove||['cabinet','glass','stacked'].includes(type))){
        const [left,right]=panelInsets(e),d=baseDepth+(e.forward_in??0)*I;
        a+=left;b-=right;
        const cap=type==='stacked'?stackedSplit(72*I,ceilingTop):top;
        // Only the existing upper grows down; the freestanding band stays open.
        openingCarcass(a,b,fridgeOpening.top,cap,d,{bottom:fridgeOpening.top,top:fridgeOpening.top});
        openingAbove(a,b,fridgeOpening.top,cap,d,type==='stacked'?stackedStyle(e):type==='glass'?'glass':p.style.door);
        if(type==='stacked'){
          cabinet(a,b,cap,ceilingTop,d,true,'cabinet',21,stackedStyle(e,true));
          if(p.style.crown)box('box',a-left-(left?I/16:0),b+right+(right?I/16:0),Math.max(fridgeOpening.top,ceilingTop-3*I),ceilingTop,d-.75*I,d+.5*I);
        }else if(!left&&!right)crown(a,b,d);
        continue;
      }
      if(e.type==='fridge'&&e.alcove){const [left,right]=panelInsets(e),d=baseDepth+(e.forward_in??0)*I;cabinet(a+left,b-right,SIZES.fridge_height_in*I,top,d,true,'cabinet',24);if(!left&&!right)crown(a,b,d);continue;}
      if(e.type==='fridge'){const [left,right]=panelInsets(e);a+=left;b-=right;}
      const bottom=fridgeOpening?.top??(stackedTall?ub:type==='stacked'?stackedBottom(p,e)*I:e.type==='fridge'?72*I:ub),d=['oven_tower','pantry','wine_column','fridge'].includes(e.type)?baseDepth+(e.forward_in??0)*I:ud;
      if((type==='stacked'?ceilingTop:top)<=bottom+1.5*I)continue;
      if(type==='filler'){
        const besideStack=[p.elements[s.element-1],p.elements[s.element+1]].some(e=>e?.upper.type==='stacked'),ht=besideStack?ceilingTop:top;
        box('doors',a,b,bottom,ht,d-.75*I,d);
        if(high&&e.variant==='fluted'){
          const n=Math.max(2,Math.floor((e.width_in-.25)/.75)),step=(b-a)/n;
          for(let j=0;j<n;j++){const x=a+(j+.5)*step;box('doors',x-.25*I,x+.25*I,bottom,ht,d,d+.25*I);}
        }
        const hasUpper=(edge,left)=>f.elements.some(n=>Math.abs((left?n.hi_ft:n.lo_ft)-edge)<EPS&&n.index!==s.element&&(['cabinet','glass','shelf','stacked','filler','niche','microwave'].includes(p.elements[n.index].upper.type)||['oven_tower','pantry','fridge','wine_column'].includes(p.elements[n.index].type)));
        if(!hasUpper(a,true))box('doors',a,a+.75*I,bottom,ht,0,d-.75*I);
        if(!hasUpper(b,false))box('doors',b-.75*I,b,bottom,ht,0,d-.75*I);
        const savedTop=top;top=besideStack?ht-3*I:ht;crown(a,b,d);top=savedTop;continue;
      }else if(type==='microwave'){
        const mt=bottom+(e.upper.height_in??17)*I,md=15.5*I;
        const opening=e.upper.model?modelOpening(e.upper.model,runModelIndex(s.element,'upper'),a,b,bottom,top-.75*I,md):null;
        if(opening){
          openingCarcass(a,b,bottom,top,ud,opening);openingStiles(a,b,opening,ud);
          openingAbove(a,b,opening.top,top,ud);crown(a,b,ud);continue;
        }
        if(e.upper.model)fitted(e.upper.model,runModelIndex(s.element,'upper'),a,b,bottom,mt,0,md);
        else{
          box('appliance',a,b,bottom,mt,0,md);
          box('dark',a+gap,a+(b-a)*.7,bottom+gap,mt-gap,md,md+.05*I);
        }
        cabinet(a,b,mt,top,ud,true);crown(a,b,ud);continue;
      }else if(type==='floating_shelf'){
        shelfBoards.push([a,b,bottom]);continue;
      }else if(type==='stacked'){
        const split=stackedSplit(bottom,ceilingTop);
        if(!stackedTall)cabinet(a,b,bottom,split,d,true,'cabinet',21,stackedStyle(e));
        cabinet(a,b,split,ceilingTop,d,true,'cabinet',21,stackedStyle(e,true),e.faces==='end'?s.element:null);
        const [left,right]=e.type==='fridge'?panelInsets(e):[0,0];
        // The crown returns 1/16 in past the panels so their side faces are not coplanar.
        if(p.style.crown)box('box',a-left-(left?I/16:0),b+right+(right?I/16:0),Math.max(bottom,ceilingTop-3*I),ceilingTop,d-.75*I,d+.5*I);
        continue;
      }else if(type==='niche'){
        const bayTop=bottom+18*I,dd=d-.75*I;
        box('box',a,b,bottom,bottom+.75*I,0,dd);
        box('box',a,a+.75*I,bottom,Math.min(top,bayTop),0,dd);
        box('box',b-.75*I,b,bottom,Math.min(top,bayTop),0,dd);
        box('box',a,b,bottom,Math.min(top,bayTop),0,.75*I);
        cabinet(a,b,bayTop,top,d,true);crown(a,b,d);continue;
      }else if(type==='chimney_hood'){
        const original=f.elements[s.element];
        const [left,right]=hoodCanopySides(p,f,original);
        if(left.clear&&Math.abs(a-original.lo_ft)<EPS)a-=3*I;
        if(right.clear&&Math.abs(b-original.hi_ft)<EPS)b+=3*I;
        const mid=(a+b)/2,w=b-a,low=66*I,canopyTop=78*I,bandTop=80*I,neck=w*.6;
        if(e.upper.model){fitted(e.upper.model,runModelIndex(s.element,'upper'),a,b,low,ceilingTop,.375*I,21*I);continue;}
        const taper=(y0,y1,w0,w1,d0,d1)=>{
          if(y1<=y0+EPS||w<=EPS)return;
          const g=boxGeometry(w0,y1-y0,d0),pos=g.attributes.position;
          for(let i=0;i<pos.count;i++)if(pos.getY(i)>0){pos.setX(i,pos.getX(i)*w1/w0);pos.setZ(i,(pos.getZ(i)+d0/2)*d1/d0-d0/2);}
          g.computeVertexNormals();g.translate(mid,(y0+y1)/2,d0/2);
          const n=g.attributes.normal,uv=g.attributes.uv;
          for(let i=0;i<pos.count;i++){const ax=Math.abs(n.getX(i)),ay=Math.abs(n.getY(i)),az=Math.abs(n.getZ(i));uv.setXY(i,ax>=ay&&ax>=az?pos.getZ(i):pos.getX(i),ay>ax&&ay>=az?pos.getZ(i):pos.getY(i));}
          route(g,'hood');
        };
        taper(low,Math.min(canopyTop,ceilingTop),w,neck,21*I,12*I);
        box('hood',mid-neck/2-.5*I,mid+neck/2+.5*I,canopyTop,Math.min(bandTop,ceilingTop),0,12.5*I);
        taper(bandTop,ceilingTop-3*I,neck,neck*.8,12*I,12*I);
        box('hood',mid-neck*.4-.5*I,mid+neck*.4+.5*I,Math.max(bandTop,ceilingTop-3*I),ceilingTop,0,12.5*I);
        // The steel liner is one downward-facing quad, not another closed box.
        if(ceilingTop>low){
          const g=new THREE.PlaneGeometry(Math.max(EPS,w-2*I),19*I);
          g.rotateX(Math.PI/2).translate(mid,low-.05*I,10.5*I);route(g,'appliance');
        }
        continue;
      }else if(type==='hood'){
        const offset=(p.backsplash==='full'||e.backsplash==='full') ? .375*I : 0;
        const low=bottom+6*I,high=Math.min(low+12*I,top);
        if(e.upper.model){fitted(e.upper.model,runModelIndex(s.element,'upper'),a,b,low,top,offset,21*I+offset);continue;}
        const g=boxGeometry(b-a,high-low,ud),pos=g.attributes.position;
        for(let i=0;i<pos.count;i++)if(pos.getY(i)>0){pos.setX(i,pos.getX(i)*.5);pos.setZ(i,pos.getZ(i)*.6);}
        g.computeVertexNormals();g.translate((a+b)/2,(low+high)/2,ud/2+offset);route(g,'appliance');
        box('appliance',a+(b-a)*.25,b-(b-a)*.25,high,top,ud*.2+offset,ud*.8+offset);
      }else cabinet(a,b,bottom,top,d,true,type);
      if(type!=='hood'&&!(e.type==='fridge'&&panelInsets(e).some(Boolean)))crown(a,b,d);
    }
    shelfBoards.sort((a,b)=>a[2]-b[2]||a[0]-b[0]);const shelves=[];
    for(const [a,b,bottom] of shelfBoards){const last=shelves.at(-1);if(last&&Math.abs(last[2]-bottom)<EPS&&a<=last[1]+EPS)last[1]=Math.max(last[1],b);else shelves.push([a,b,bottom]);}
    for(const [a,b,bottom] of shelves)for(const y of [bottom,bottom+16*I])box('hood',a,b,y,y+2*I,0,10*I);
    counterSpans.sort((a,b)=>a[0]-b[0]);const continuous=[];
    for(const s of counterSpans){const last=continuous.at(-1);if(last&&s[0]<=last[1]+EPS&&Math.abs(s[2]-last[2])<EPS)last[1]=Math.max(last[1],s[1]);else continuous.push([...s]);}
    counts.counters=continuous.length;
    const elemEnd=run.host.side==='left'?f.elements.at(-1).lo_ft:f.elements.at(-1).hi_ft;
    for(let [a,b,counterFront] of continuous){
      const cs=runPairs.filter(c=>c.end==='start'?Math.abs((run.host.side==='left'?b:a)-run.at)<EPS:Math.abs((run.host.side==='left'?a:b)-elemEnd)<EPS);
      for(const c of cs){a=Math.min(a,c.x);b=Math.max(b,c.x);}
      let rects=[[a,b,0,counterFront]];
      for(const s of f.elements.filter(s=>p.elements[s.index].type==='sink')){
        const e=p.elements[s.index];depth=baseDepth+(e.forward_in??0)*I;cd=baseCd+(e.forward_in??0)*I;
        const {l,r,front}=sinkBox(e,s.lo_ft,s.hi_ft);
        rects=cutCounter(rects,l,r,3*I,front);
      }
      // Split the side at the old front so the exposed step return is its own
      // face, rather than a triangle mostly hidden inside the adjacent slab.
      if(counterFront>baseCd+EPS)rects=rects.flatMap(([l,r,z0,z1])=>z0<baseCd&&z1>baseCd?[[l,r,z0,baseCd],[l,r,baseCd,z1]]:[[l,r,z0,z1]]);
      for(const [l,r,z0,z1] of rects){
        if(r-l<EPS||z1-z0<EPS)continue;
        let poly=[[l,z0],[r,z0],[r,z1],[l,z1]];
        for(const c of cs){
          // c.sign*(x-c.x) >= depth into the room: the shared 45° mitre.
          const out=[];for(let i=0;i<poly.length;i++){
            const v=poly[i],w=poly[(i+1)%poly.length],dv=c.sign*(v[0]-c.x)-v[1],dw=c.sign*(w[0]-c.x)-w[1];
            if(dv>=-EPS)out.push(v);if(dv*dw<-EPS*EPS){const t=dv/(dv-dw);out.push(v.map((n,j)=>n+t*(w[j]-n)));}
          }poly=out;
        }
        prism('counter',poly,baseTop,ct);
      }
    }
    depth=baseDepth;cd=baseCd;
    if(f.extension){
      const {lo_ft:ea,hi_ft:eb}=f.extension,leg=3.5*I,apronH=4*I,apronT=1.5*I;
      const farIsLo=(p.extension.end==='end')===(run.host.side==='left');
      prism('counter',[[ea,0],[eb,0],[eb,cd],[ea,cd]],baseTop,ct);
      const [lx0,lx1]=farIsLo?[ea,ea+leg]:[eb-leg,eb];
      box('box',lx0,lx1,0,baseTop,0,leg);
      box('box',lx0,lx1,0,baseTop,depth-leg,depth);
      const [ax0,ax1]=farIsLo?[ea,ea+apronT]:[eb-apronT,eb];
      box('box',ax0,ax1,baseTop-apronH,baseTop,leg,depth-leg);
      const [fx0,fx1]=farIsLo?[lx1,eb]:[ea,lx0],attachX=farIsLo?eb:ea;
      if(fx1-fx0>EPS){
        const raw=boxGeometry(fx1-fx0,apronH,apronT).translate((fx0+fx1)/2,baseTop-apronH/2,depth-apronT/2);
        const pos=raw.attributes.position,n=raw.attributes.normal,uv=raw.attributes.uv;
        for(let i=0;i<pos.count;i++)uv.setXY(i,Math.abs(n.getX(i))>.5?pos.getZ(i):pos.getX(i),Math.abs(n.getY(i))>.5?pos.getZ(i):pos.getY(i));
        // Omit the hidden end cap mating against the end cabinet face.
        const ni=raw.index?raw.toNonIndexed():raw,pA=ni.attributes.position,nA=ni.attributes.normal,uA=ni.attributes.uv;
        const pOut=[],nOut=[],uOut=[];
        for(let i=0;i<pA.count;i+=3){
          if([0,1,2].every(j=>Math.abs(pA.getX(i+j)-attachX)<EPS))continue;
          for(let j=0;j<3;j++){
            pOut.push(pA.getX(i+j),pA.getY(i+j),pA.getZ(i+j));
            nOut.push(nA.getX(i+j),nA.getY(i+j),nA.getZ(i+j));
            uOut.push(uA.getX(i+j),uA.getY(i+j));
          }
        }
        if(ni!==raw)ni.dispose();raw.dispose();
        const g=new THREE.BufferGeometry();
        g.setAttribute('position',new THREE.Float32BufferAttribute(pOut,3));
        g.setAttribute('normal',new THREE.Float32BufferAttribute(nOut,3));
        g.setAttribute('uv',new THREE.Float32BufferAttribute(uOut,2));
        route(g,'box');
      }
    }
    }
    for(const [bucketSlot,parts] of buckets){
      const ceramic=bucketSlot==='sink-ceramic',slot=ceramic?'sink':bucketSlot;
      const geometry=mergeParts(parts);if(!geometry)continue;
      if(slot==='doors')Object.assign(geometry.userData,{kitchenFronts:counts.fronts,kitchenDoors:counts.doors,kitchenDrawers:counts.drawers});
      if(slot==='box')geometry.userData.kitchenCorners=counts.corners;
      if(slot==='counter')geometry.userData.kitchenCounterSpans=counts.counters;
      let finish,ref=null;
      if(ctx.settledFinish)({finish,ref}=ctx.settledFinish(bucketSlot,run));
      else if(slot==='dark')finish=dark;else if(slot==='glass')finish=glass;else if(slot==='red')finish=red();
      else if(bath&&slot==='frame'&&!p.materials.frame){
        finish=material(()=>{const key='bath-frame-default';if(!materials.has(key))materials.set(key,new THREE.MeshStandardMaterial({name:'bath-frame',color:'#17191b',roughness:.75,metalness:.8}));return materials.get(key);});
      }
      else if(bath&&['fixture','mirror'].includes(slot))({finish,ref}=bathFinish(slot));
      else if(ceramic&&!p.materials.sink)finish=whiteAppliance?.()??mat('stainless',level);
      else if(built&&slot==='appliance'&&!p.materials[slot])finish=whiteAppliance?.()??mat('stainless',level);
      else{
        const role=roles[slot],kind=['cabinet','counter','shower_tile','stair_tread'].includes(role);
        const own=table?p.materials[slot==='counter'?'top':'base']:p.materials[slot]??(slot==='sink'?p.materials.appliance:slot==='hood'||built&&['top','back'].includes(slot)?p.materials.box:null);
        finish=own?material(()=>materialSlot(own,role,materialKit,tier,materials,r=>kind&&r===role?kindMat(r,{level:level.id}):mat(r,level))):kind?kindMat(role,{level:level.id}):mat(role,level);
        ref=own?surfaceRef(role,level,own):kind?kindRef(role,{level:level.id}):surfaceRef(role,level);
      }
      // Keep the new hood/shelf slot one independently editable draw per finish
      // on this level, while sharing its shader and textures with the box finish.
      if(slot==='hood'&&!ctx.settledFinish){
        if(!hoodFinishes.has(finish))hoodFinishes.set(finish,cloneMaterial(finish));
        finish=hoodFinishes.get(finish);
      }
      if(slot==='sink'&&!ctx.settledFinish){
        if(!sinkFinishes.has(finish))sinkFinishes.set(finish,cloneMaterial(finish));
        finish=sinkFinishes.get(finish);
      }
      if(slot==='pan'&&!ctx.settledFinish){
        if(!panFinishes.has(finish))panFinishes.set(finish,cloneMaterial(finish));
        finish=panFinishes.get(finish);
      }
      if(slot==='frame'&&!ctx.settledFinish){
        if(!frameFinishes.has(finish))frameFinishes.set(finish,cloneMaterial(finish));
        finish=frameFinishes.get(finish);
      }
      const part=tagPart(mesh(container,geometry,finish,null,seed,ref,`${bakePrefix}-${slot}`),'run');
      if(slot==='sink')part.userData.runFinishSlot=bucketSlot;
    }
  }
  // UV finalisation happens with all building records, before batching there.
  // Returning a flush callback keeps the same material-offset lifecycle as the
  // fireplace body and merges across rooms even on the editable level.
  return {group:container,merge:()=>{if(container)batch(container,{perPiece:false});}};
}
