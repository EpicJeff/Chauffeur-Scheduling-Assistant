import { kitchenRun, runFrame } from '../kitchen_runs.js';
import { buildingBase } from '../twin_ground.js';
import { pointAnchor } from './point_snap.js';
import { cachedModelRecord } from '../twin_library.js';
import { lampModelError, pendantMinDrop, lightEntity } from '../bath_lamp.js';
import { modelFrame } from '../model_anchors.js';

export const DEFAULT_MODELS={sconces:'house_sconce',bar:'house_vanity_bar',pendants:'house_pendant'};
export { lightEntity };

function mirrors(plan){
  return (plan.buildings||[]).flatMap(building=>(building.runs||[]).filter(r=>r.kind==='bath'&&!['ghost','proposal'].includes(r.state)).flatMap(run=>
    (run.elements||[]).flatMap((e,index)=>e.upper?.type==='mirror'&&e.upper.lights?[{building,run,index,lights:e.upper.lights,room:runFrame(building,run)?.room}]:[])));
}
function usedEntities(plan,own=null){
  const used=new Set(Object.entries(plan.light_fixtures||{}).filter(([entity,rows])=>rows.some(f=>!own?.ids?.some((id,i)=>id===f.id&&lightEntity(own,i)===entity))).map(([entity])=>entity));
  for(const m of mirrors(plan))if(m.lights!==own){used.add(m.lights.entity);for(const entity of m.lights.entities||[])used.add(entity);}
  return used;
}
export function defaultMirrorEntity(plan,buildingId,roomId,roomName,lights=null){
  const own=lights&&mirrors(plan).find(m=>m.building.id===buildingId&&m.room?.id===roomId&&
    (m.lights===lights||m.lights.ids.length===lights.ids.length&&m.lights.ids.every((id,i)=>id===lights.ids[i])))?.lights;
  const slug=String(roomName||'bathroom').toLowerCase().replace(/[^a-z0-9]+/g,'_').replace(/^_|_$/g,'')||'bathroom',used=usedEntities(plan,own||lights);
  let n=1,entity;do{entity=`light.${slug}${n===1?'':'_'+n}_vanity`;n++;}while(used.has(entity));return entity;
}
function nextLightEntity(plan,lights){
  const used=usedEntities(plan);for(const entity of lights.entities||[])used.add(entity);
  let n=1;while(used.has(`${lights.entity}_${n}`))n++;return `${lights.entity}_${n}`;
}
export function mirrorSwitchRepair(plan,haState){
  if(haState?.available!==true)return null;
  const working=structuredClone(plan),real=new Set(bathroomLightEntities(haState)),owners=new Map(),replacements=new Map(),ops=[];
  const ordered=mirrors(working).sort((a,b)=>{
    const order=m=>[working.buildings.indexOf(m.building),m.building.levels?.findIndex(l=>l.id===m.room?.level)??-1,m.building.rooms?.findIndex(r=>r.id===m.room?.id)??-1];
    const aa=order(a),bb=order(b);return aa[0]-bb[0]||aa[1]-bb[1]||aa[2]-bb[2];
  });
  for(const m of ordered){
    if(!m.room)continue;
    m.lights=m.run.elements[m.index].upper.lights;
    // The Each-light base is still a switch default and must be unique too.
    const room=JSON.stringify([m.building.id,m.room.id]),entities=[...new Set([m.lights.entity,...m.lights.ids.map((_,i)=>lightEntity(m.lights,i))])];
    const shared=new Set(entities.filter(entity=>/^light\.[a-z0-9_]+_vanity(_\d+)?$/.test(entity)&&!real.has(entity)&&owners.has(entity)&&owners.get(entity)!==room));
    if(shared.size){
      const roomReplacements=replacements.get(room)||new Map();replacements.set(room,roomReplacements);
      let entity=m.lights.entity;
      if(shared.has(entity)){
        if(!roomReplacements.has(entity))roomReplacements.set(entity,defaultMirrorEntity(working,m.building.id,m.room.id,m.room.name||m.room.id,m.lights));
        entity=roomReplacements.get(entity);
      }
      let perLight=null;
      if(m.lights.entities){
        const next={entity,entities:[]};
        for(const old of m.lights.entities){
          if(shared.has(old)&&!roomReplacements.has(old))roomReplacements.set(old,nextLightEntity(working,next));
          next.entities.push(shared.has(old)?roomReplacements.get(old):old);
        }
        perLight=next.entities;
      }
      const batch=mirrorLightBatch(working,m.building,m.run,m.index,'entities',{entity,entities:perLight});
      for(const o of batch.ops){
        if(o.op==='delete_light_fixture'){working.light_fixtures[o.entity_id]=working.light_fixtures[o.entity_id].filter(f=>f.id!==o.id);}
        if(o.op==='add_light_fixture')(working.light_fixtures[o.entity_id]??=[]).push(structuredClone(o.fixture));
        if(o.op==='set_light_output')((working.light_fixtures_meta??={})[o.entity_id]??={}).output_lm=o.output_lm;
        if(o.op==='update_run')m.run.elements=o.elements;
      }
      m.lights=m.run.elements[m.index].upper.lights;ops.push(...batch.ops);
    }
    for(const entity of [m.lights.entity,...m.lights.ids.map((_,i)=>lightEntity(m.lights,i))])if(!owners.has(entity))owners.set(entity,room);
  }
  return ops.length?{op:'batch',ops}:null;
}
// Lot feet, with the same rigid wall anchors as hand-placed fixtures.
// Keep services/twin_bath_lights.py and the parity corpus in step.
export function mirrorFixtures(plan, building, run, index, style=null, model=null) {
  const p=kitchenRun(run),e=p.elements[index],f=runFrame(building,run),span=f?.elements[index];
  if(!span||e.upper.type!=='mirror')throw new Error('Lights go on a mirror.');
  style ||= e.upper.lights?.style; model ||= e.upper.lights?.model || DEFAULT_MODELS[style];
  if(!DEFAULT_MODELS[style])throw new Error('Choose sconces, bar or pendants for the lights.');
  const centre=(span.lo_ft+span.hi_ft)/2,w=Math.min(e.upper.width_in/12,span.hi_ft-span.lo_ft),h=e.upper.height_in/12,bottom=p.uppers.bottom_in/12;
  const lo=Math.max(span.lo_ft,f.line.start)+3/12,hi=Math.min(span.hi_ft,f.line.end)-3/12;
  if(lo>hi)throw new Error('Move the mirror inside the wall to place its lights.');
  const clamp=x=>Math.max(lo,Math.min(hi,x));
  const rotation=(building.rotation||0)*Math.PI/180,c=Math.cos(rotation),s=Math.sin(rotation),pos=building.position||[0,0];
  const point=(x,z,off)=>{
    const local=f.face.map((v,i)=>v+f.along[i]*(x-f.start_ft)+f.inward[i]*off);
    return [pos[0]+local[0]*c-local[1]*s,pos[1]+local[0]*s+local[1]*c,buildingBase(plan,building)+f.floor+z];
  };
  const normal=[f.inward[0]*c-f.inward[1]*s,f.inward[0]*s+f.inward[1]*c,0];
  const fixture=(x,z,off,ceiling=false,axes=null)=>{
    const at=point(x,z,off);
    return {shape:'model',ref:'absolute',at,model,mount_normal:ceiling?[0,0,-1]:normal,rotation_deg:0,offset_ft:0,
      anchor:pointAnchor(plan,{kind:'wall',id:run.host.wall,building:building.id,frame:'piece'},at),...(axes?{scale_axes:axes}:{})};
  };
  let ceiling=f.room?.flat_ceiling!==false?f.room?.ceiling:null;
  if(!Number.isFinite(ceiling))ceiling=f.level?.ceiling??9;
  const ceilingZ=(f.level?.elevation||0)+ceiling-f.floor;
  if(style==='bar'){
    const z=bottom+h+3/12>=ceilingZ-3/12?bottom+h-1/12:bottom+h+3/12;
    const width=clamp(centre+(w-4/12)/2)-clamp(centre-(w-4/12)/2);
    return [fixture(centre,z,z<bottom+h?(e.upper.frame==='framed'?1.5:.25)/12:0,false,model==='house_vanity_bar'?[Math.max(.05,width/2),1,1]:null)];
  }
  if(style==='pendants'){
    // bath_parts.js uses quarter-span centres for two basins.
    const xs=(e.sinks??1)===2?[span.lo_ft+(span.hi_ft-span.lo_ft)/4,span.lo_ft+3*(span.hi_ft-span.lo_ft)/4]:[centre];
    const drop=Math.max(pendantMinDrop(),ceilingZ-Math.max(70/12,bottom+h-4/12));
    return xs.map(x=>({...fixture(clamp(x),ceilingZ,10/12,true),...(model==='house_pendant'?{pendant_drop_ft:drop}:{})}));
  }
  const outside=w/2+4/12,onMirror=centre-outside<lo||centre+outside>hi;
  const inset=Math.max(0,Math.min(w/2-4/12,centre-lo,hi-centre));
  return [-1,1].map(sign=>fixture(clamp(centre+sign*(onMirror?inset:outside)),bottom+h/2,(onMirror ? .25/12 : 0)));
}

// Geometry and ownership changes trigger automatic re-placement. A model pick keeps
// even a hand-adjusted fixture's position, in the same batch as ownership.
export function mirrorPlacementSnapshot(plan, buildingId=null) {
  const result=new Map();
  for(const b of plan.buildings||[]){
    if(buildingId!=null&&b.id!==buildingId)continue;
    for(const r of b.runs||[]){
      if(r.kind!=='bath'||['ghost','proposal'].includes(r.state))continue;
      const expected=[];
      for(const [i,e] of (r.elements||[]).entries())if(e.upper?.type==='mirror'&&e.upper.lights&&runFrame(b,r)){
        let fixtures=null;
        try{fixtures=mirrorFixtures(plan,b,r,i,null,DEFAULT_MODELS[e.upper.lights.style]);}catch{}
        expected.push([i,e.upper.lights.ids.map((_,i)=>lightEntity(e.upper.lights,i)),[...e.upper.lights.ids],fixtures]);
      }
      if(expected.length)result.set(JSON.stringify([b.id,r.id]),{expected,run:structuredClone(r)});
    }
  }
  return result;
}

function placementsEqual(a,b){
  if(typeof a==='number'&&typeof b==='number')return Math.abs(a-b)<=1e-6;
  if(Array.isArray(a)&&Array.isArray(b))return a.length===b.length&&a.every((v,i)=>placementsEqual(v,b[i]));
  if(a&&b&&typeof a==='object'&&typeof b==='object')return Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&placementsEqual(a[k],b[k]));
  return a===b;
}

function moveMirrorRows(plan,previous,current){
  // Card batches already removed source rows; plain update_run has not.
  for(const [i,id] of current[2].entries()){
    const source=previous[1][i],target=current[1][i];if(source===target)continue;
    const rows=plan.light_fixtures?.[source]||[],at=rows.findIndex(f=>f.id===id);if(at<0)continue;
    (plan.light_fixtures[target]??=[]).push(...rows.splice(at,1));
    if(!rows.length)delete plan.light_fixtures[source];
    const output=plan.light_fixtures_meta?.[source]?.output_lm;
    if(output!=null&&plan.light_fixtures_meta?.[target]?.output_lm==null)
      ((plan.light_fixtures_meta??={})[target]??={}).output_lm=output;
  }
}

export function followMirrorPlacements(before, plan, buildingId=null) {
  for(const [key,current] of mirrorPlacementSnapshot(plan,buildingId)){
    const [bid,rid]=JSON.parse(key),b=plan.buildings.find(b=>b.id===bid),r=b.runs.find(r=>r.id===rid),old=before.get(key);
    for(const entry of current.expected){
      const index=entry[0];
      const previous=old?.expected.find(e=>e[0]===index);
      if(previous&&placementsEqual(previous[2],entry[2]))moveMirrorRows(plan,previous,entry);
      if(entry[3]===null)continue;
      // Rebind first, then re-place only when geometry or ids changed.
      if(!placementsEqual(previous&&[previous[0],previous[2],previous[3]],[entry[0],entry[2],entry[3]])){
        if(!followMirrorLights(plan,b,r,new Set([index])))return false;
      }else{
        if(!syncMirrorModels(plan,b,old.run,r,new Set([index])))return false;
      }
    }
  }
  return true;
}

export function mirrorLightOwner(plan, entity, id) {
  for(const building of plan.buildings||[])for(const run of building.runs||[])if(run.kind==='bath')
    for(const [index,e] of (run.elements||[]).entries())if(e.upper?.type==='mirror'&&e.upper.lights?.ids.some((fid,i)=>fid===id&&lightEntity(e.upper.lights,i)===entity))
      return {building,run,index,style:e.upper.lights.style};
  return null;
}

export function followMirrorLights(plan,building,run,indices=null){
  if(run?.kind!=='bath')return true;
  for(const [index,e] of run.elements.entries()){
    if(indices&&!indices.has(index))continue;
    const lights=e.upper?.lights;if(!lights||e.upper.type!=='mirror')continue;
    const fixtures=mirrorFixtures(plan,building,run,index);
    const intact=lights.ids.length>0&&lights.ids.every((id,i)=>(plan.light_fixtures?.[lightEntity(lights,i)]||[]).some(f=>f.id===id));
    // A new server-generated id must be authoritative; count increases use
    // the server unless the card already supplied new ids in its batch.
    if(intact&&fixtures.length>lights.ids.length)return false;
    lights.ids.forEach((id,i)=>{
      const rows=plan.light_fixtures?.[lightEntity(lights,i)]||[];
      const at=rows.findIndex(f=>f.id===id);if(at<0)return;
      if(i<fixtures.length){
        const prior=rows[at],frame='model_frame' in prior?{model_frame:prior.model===fixtures[i].model?prior.model_frame:modelFrame(cachedModelRecord(fixtures[i].model))}:{};
        rows[at]={...(prior.share!=null?{share:prior.share}:{}),...fixtures[i],id,...frame};
      }else rows.splice(at,1);
    });
    lights.ids=lights.ids.slice(0,fixtures.length);
    if(lights.entities)lights.entities=lights.entities.slice(0,fixtures.length);
  }
  return true;
}

export function syncMirrorModels(plan,building,before,run,indices=null){
  if(run?.kind!=='bath')return true;
  const old=new Map();
  for(const e of before?.elements||[]){const l=e.upper?.lights;if(l)for(const id of l.ids)old.set(id,l.model);}
  for(const [index,e] of run.elements.entries()){
    if(indices&&!indices.has(index))continue;
    const l=e.upper?.lights;if(!l)continue;
    for(const [i,id] of l.ids.entries()){
      if(old.has(id)&&old.get(id)===l.model)continue;
      const f=plan.light_fixtures?.[lightEntity(l,i)]?.find(f=>f.id===id);if(!f)continue;
      if(f.shape!=='model')return false;
      const defaults=mirrorFixtures(plan,building,run,index)[0];f.model=defaults.model;
      if('model_frame' in f)f.model_frame=modelFrame(cachedModelRecord(f.model));
      for(const k of ['scale_axes','pendant_drop_ft']){if(k in defaults)f[k]=defaults[k];else delete f[k];}
    }
  }
  return true;
}

export function mirrorLightDeletes(plan, runs) {
  const seen=new Set(),ops=[];
  for(const run of runs)if(run?.kind==='bath')for(const e of run.elements||[]){
    const lights=e.upper?.lights;
    for(const [i,id] of (lights?.ids||[]).entries())if(!seen.has(id)&&(plan.light_fixtures?.[lightEntity(lights,i)]||[]).some(f=>f.id===id)){
      seen.add(id);ops.push({op:'delete_light_fixture',entity_id:lightEntity(lights,i),id});
    }
  }
  return ops;
}

export function mirrorLightBatch(plan, building, run, index, action, {style,entity,model,entities}={}) {
  const elements=structuredClone(run.elements),e=elements[index],lights=e.upper?.lights;
  const ops=[];
  if(action==='remove'){
    ops.push(...mirrorLightDeletes(plan,[{kind:'bath',elements:[e]}]));delete e.upper.lights;
  }else if(action==='entities'){
    if(!lights)return {op:'batch',ops:[]};
    if(!/^light\.[a-z0-9_]+$/.test(entity||''))throw new Error('Choose a light entity for the mirror lights.');
    const prior=structuredClone(lights);lights.entity=entity;
    if(entities===null)delete lights.entities;
    else {
      if(!Array.isArray(entities))throw new Error('Choose a light entity for each mirror light.');
      lights.entities=entities?.length?[...entities]:[];
      if(!lights.entities.length)for(const id of lights.ids)lights.entities.push(nextLightEntity(plan,lights));
      if(lights.entities.length!==lights.ids.length||lights.entities.some(v=>!/^light\.[a-z0-9_]+$/.test(v)))throw new Error('Choose a light entity for each mirror light.');
    }
    const outputs=new Set();
    for(const [i,id] of lights.ids.entries()){
      const old=lightEntity(prior,i),next=lightEntity(lights,i);if(old===next)continue;
      const fixture=plan.light_fixtures?.[old]?.find(f=>f.id===id);if(!fixture)continue;
      ops.push({op:'delete_light_fixture',entity_id:old,id},{op:'add_light_fixture',entity_id:next,fixture:structuredClone(fixture)});
      const output=plan.light_fixtures_meta?.[old]?.output_lm;
      if(output!=null&&plan.light_fixtures_meta?.[next]?.output_lm==null&&!outputs.has(next)){
        outputs.add(next);ops.push({op:'set_light_output',entity_id:next,output_lm:output});
      }
    }
  }else if(action==='model'){
    if(!lights)return {op:'batch',ops:[]};
    if(model){model=model.replace(/^polyhaven:/,'');const error=lampModelError(cachedModelRecord(model),lights.style);if(error)throw new Error(error);}
    if(model)lights.model=model;else delete lights.model;
    const asset=model||DEFAULT_MODELS[lights.style],defaults=mirrorFixtures(plan,building,{...run,elements},index,lights.style,asset)[0];
    for(const [i,id] of lights.ids.entries()){
      const prior=(plan.light_fixtures?.[lightEntity(lights,i)]||[]).find(f=>f.id===id);if(!prior)continue;
      const change={shape:'model',model:asset,scale_axes:defaults.scale_axes||null,pendant_drop_ft:defaults.pendant_drop_ft??null};
      if(prior.shape!=='model'){
        const at=prior.at||prior.path[0].map((v,i)=>(v+prior.path.at(-1)[i])/2);
        Object.assign(change,{at,mount_normal:defaults.mount_normal,rotation_deg:0,offset_ft:prior.offset_ft||0,
          anchor:prior.anchor||pointAnchor(plan,{kind:'wall',id:run.host.wall,building:building.id,frame:'piece'},at)});
      }
      ops.push({op:'update_light_fixture',entity_id:lightEntity(lights,i),id,change});
    }
  }else if(action==='replace'){
    if(!lights)return {op:'batch',ops:[]};
    const fixtures=mirrorFixtures(plan,building,run,index,lights.style);
    const intact=lights.ids.length>0&&lights.ids.every((id,i)=>plan.light_fixtures?.[lightEntity(lights,i)]?.some(f=>f.id===id));
    lights.ids.forEach((id,i)=>{
      if(!plan.light_fixtures?.[lightEntity(lights,i)]?.some(f=>f.id===id))return;
      ops.push(fixtures[i]?{op:'update_light_fixture',entity_id:lightEntity(lights,i),id,change:fixtures[i]}:{op:'delete_light_fixture',entity_id:lightEntity(lights,i),id});
    });
    if(intact)for(const fixture of fixtures.slice(lights.ids.length)){
      fixture.id=`fixture:${crypto.randomUUID()}`;
      if(lights.entities)lights.entities.push(nextLightEntity(plan,lights));
      const entity_id=lightEntity(lights,lights.ids.length);lights.ids.push(fixture.id);
      ops.push({op:'add_light_fixture',entity_id,fixture});
    }
    lights.ids=lights.ids.slice(0,fixtures.length);
    if(lights.entities)lights.entities=lights.entities.slice(0,fixtures.length);
  }else{
    if(!/^light\.[a-z0-9_]+$/.test(entity||''))throw new Error('Choose a light entity for the mirror lights.');
    ops.push(...mirrorLightDeletes(plan,[{kind:'bath',elements:[e]}]));
    let chosen=model||lights?.model;
    if(chosen){chosen=chosen.replace(/^polyhaven:/,'');const record=cachedModelRecord(chosen),error=record||model?lampModelError(record,style):null;
      if(error){if(!model&&lights?.style!==style)chosen=null;else throw new Error(error);}}
    const fixtures=mirrorFixtures(plan,building,run,index,style,chosen||DEFAULT_MODELS[style]).map(f=>({...f,id:`fixture:${crypto.randomUUID()}`}));
    const next={style,entity,ids:fixtures.map(f=>f.id),...(chosen?{model:chosen}:{})};
    const perLight=entities===undefined?lights?.entities:entities;
    if(perLight!=null){next.entities=[];for(const [i,f] of fixtures.entries())next.entities.push(perLight[i]??nextLightEntity(plan,next));}
    for(const [i,fixture] of fixtures.entries())ops.push({op:'add_light_fixture',entity_id:lightEntity(next,i),fixture});
    e.upper={type:'mirror',...e.upper,lights:next};
  }
  ops.push({op:'update_run',building:building.id,run:run.id,elements});
  return {op:'batch',ops};
}

export function bathroomLightEntities(state, room, building) {
  if(!state?.available)return [];
  const area=(state.areas||[]).find(a=>a.area_id===room?.ha_area||a.name?.toLowerCase()===String(room?.ha_area||'').toLowerCase())?.area_id??room?.ha_area;
  const found=new Map();
  for(const entry of state.light_entities||[]){
    const id=entry?.entity_id;
    if(/^light\.[a-z0-9_]+$/.test(id||''))found.set(id,!!area&&entry.area_id===area);
  }
  for(const device of state.devices||[]){
    const here=device.area_id===area&&!!area||device.placed?.room===room?.id&&device.placed?.building===building?.id;
    for(const entry of [device.entity_id,...(device.entities||[])]){
      const id=typeof entry==='string'?entry:entry?.entity_id;
      if(/^light\.[a-z0-9_]+$/.test(id||''))found.set(id,!!here||found.get(id)||false);
    }
  }
  return [...found].sort((a,b)=>Number(b[1])-Number(a[1])||a[0].localeCompare(b[0])).map(([id])=>id);
}
