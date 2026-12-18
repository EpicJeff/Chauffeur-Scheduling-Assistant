import { kitchenRun, runFrame } from '../kitchen_runs.js';
import { buildingBase } from '../twin_ground.js';
import { pointAnchor } from './point_snap.js';

// Fixture geometry is in lot feet, with the same stable wall anchors as the
// fixture placement tools. A run slide deliberately leaves these alone.
export function mirrorFixtures(plan, building, run, index, style) {
  const p=kitchenRun(run),e=p.elements[index],f=runFrame(building,run),span=f?.elements[index];
  if(!span||e.upper.type!=='mirror')throw new Error('Lights go on a mirror.');
  const centre=(span.lo_ft+span.hi_ft)/2,w=Math.min(e.upper.width_in/12,span.hi_ft-span.lo_ft),h=e.upper.height_in/12,bottom=p.uppers.bottom_in/12;
  const lo=Math.max(span.lo_ft,f.line.start)+3/12,hi=Math.min(span.hi_ft,f.line.end)-3/12;
  if(lo>hi)throw new Error('Move the mirror inside the wall to place its lights.');
  const clamp=x=>Math.max(lo,Math.min(hi,x));
  const rotation=(building.rotation||0)*Math.PI/180,c=Math.cos(rotation),s=Math.sin(rotation),pos=building.position||[0,0];
  const point=(x,z,off)=>{
    const local=f.face.map((v,i)=>v+f.along[i]*(x-f.start_ft)+f.inward[i]*off);
    return [pos[0]+local[0]*c-local[1]*s,pos[1]+local[0]*s+local[1]*c,buildingBase(plan,building)+f.floor+z];
  };
  const anchor=at=>pointAnchor(plan,{kind:'wall',id:run.host.wall,building:building.id,frame:'piece'},at);
  if(style==='bar'){
    let ceiling=f.room?.flat_ceiling!==false?f.room?.ceiling:null;
    if(!Number.isFinite(ceiling))ceiling=f.level?.ceiling;
    const ceilingZ=Number.isFinite(ceiling)?(f.level?.elevation||0)+ceiling-f.floor:Infinity;
    const z=bottom+h+3/12>=ceilingZ-3/12?bottom+h-1/12:bottom+h+3/12;
    const path=[point(clamp(centre-(w-4/12)/2),z,1/12),point(clamp(centre+(w-4/12)/2),z,1/12)];
    return [{shape:'line',ref:'absolute',path,anchors:path.map(anchor),facing:'out',width_in:.5}];
  }
  if(!['sconces','pendants'].includes(style))throw new Error('Choose sconces, bar or pendants for the lights.');
  const outside=w/2+4/12;
  const onMirror=style==='sconces'&&(centre-outside<lo||centre+outside>hi);
  // A pair shares its mounting surface; wall-end clearance narrows both sides.
  const inset=Math.max(0,Math.min(w/2-4/12,centre-lo,hi-centre));
  return [-1,1].map(sign=>{
    const x=clamp(centre+sign*(style==='sconces'?(onMirror?inset:outside):w/2+6/12));
    const off=style==='sconces'?(onMirror?1.25:4)/12:8/12;
    const at=point(x,style==='sconces'?bottom+h/2:bottom+h-6/12,off);
    return {shape:'point',ref:'absolute',at,anchor:anchor(at)};
  });
}

export function mirrorLightDeletes(plan, runs) {
  const seen=new Set(),ops=[];
  for(const run of runs)if(run?.kind==='bath')for(const e of run.elements||[]){
    const lights=e.upper?.lights;
    for(const id of lights?.ids||[])if(!seen.has(id)&&(plan.light_fixtures?.[lights.entity]||[]).some(f=>f.id===id)){
      seen.add(id);ops.push({op:'delete_light_fixture',entity_id:lights.entity,id});
    }
  }
  return ops;
}

export function mirrorLightBatch(plan, building, run, index, action, {style,entity}={}) {
  const elements=structuredClone(run.elements),e=elements[index],lights=e.upper?.lights;
  const ops=[];
  if(action==='remove'){
    ops.push(...mirrorLightDeletes(plan,[{kind:'bath',elements:[e]}]));delete e.upper.lights;
  }else if(action==='replace'){
    if(!lights)return {op:'batch',ops:[]};
    const fixtures=mirrorFixtures(plan,building,run,index,lights.style),existing=plan.light_fixtures?.[lights.entity]||[];
    lights.ids.forEach((id,i)=>{
      if(fixtures[i]&&existing.some(f=>f.id===id))ops.push({op:'update_light_fixture',entity_id:lights.entity,id,change:fixtures[i]});
    });
  }else{
    if(!/^light\.[a-z0-9_]+$/.test(entity||''))throw new Error('Choose a light entity for the mirror lights.');
    ops.push(...mirrorLightDeletes(plan,[{kind:'bath',elements:[e]}]));
    const fixtures=mirrorFixtures(plan,building,run,index,style).map(f=>({...f,id:`fixture:${crypto.randomUUID()}`}));
    for(const fixture of fixtures)ops.push({op:'add_light_fixture',entity_id:entity,fixture});
    e.upper={type:'mirror',...e.upper,lights:{style,entity,ids:fixtures.map(f=>f.id)}};
  }
  if(action!=='replace')ops.push({op:'update_run',building:building.id,run:run.id,elements});
  return {op:'batch',ops};
}

export function bathroomLightEntities(state, room, building) {
  if(!state?.available)return [];
  const area=(state.areas||[]).find(a=>a.area_id===room?.ha_area||a.name?.toLowerCase()===String(room?.ha_area||'').toLowerCase())?.area_id??room?.ha_area;
  const found=new Map();
  for(const device of state.devices||[]){
    const here=device.area_id===area&&!!area||device.placed?.room===room?.id&&device.placed?.building===building?.id;
    for(const entry of [device.entity_id,...(device.entities||[])]){
      const id=typeof entry==='string'?entry:entry?.entity_id;
      if(/^light\.[a-z0-9_]+$/.test(id||''))found.set(id,!!here||found.get(id)||false);
    }
  }
  return [...found].sort((a,b)=>Number(b[1])-Number(a[1])||a[0].localeCompare(b[0])).map(([id])=>id);
}
