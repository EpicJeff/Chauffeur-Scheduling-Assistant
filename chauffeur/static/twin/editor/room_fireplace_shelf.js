import { drawFireplaceFields } from './fireplace_fields.js';
import { roomFireplace, roomFireplaceFrame, roomFireplaceError } from '../room_fireplaces.js';
import { surfaceDescription } from './material_catalog.js';

export function drawRoomFireplaceShelf(host,record,options) {
  if(record?.kind!=='room_fireplace')return;
  const {getPlan,getKit,canEdit,queue,op,report,select,visibility,onSaved}=options;
  const buildingId=record.building.id,id=record.piece.id;
  const building=()=>getPlan().buildings.find(b=>b.id===buildingId);
  const latest=()=>building()?.fireplaces?.find(f=>f.id===id);
  const frame=()=>latest()&&roomFireplaceFrame(building(),latest());
  const section=document.createElement('section');section.setAttribute('aria-label','Fireplaces');host.append(section);
  const error=document.createElement('small');error.setAttribute('role','status');section.append(error);
  const fail=err=>{error.textContent=err.message;report(Object.assign(err,{shown:true}));};
  const operation=patch=>({op:'update_fireplace',building:buildingId,fireplace:id,...patch});
  const run=work=>Promise.resolve(queue(async()=>{if(!canEdit())return;error.textContent='';await work();onSaved?.();return true;})).catch(err=>{fail(err);return false;});
  const change=patch=>run(async()=>{
    if(!latest())throw new Error('That fireplace is missing.');
    const reason=roomFireplaceError(building(),{...latest(),...patch});
    if(reason)throw new Error(reason);
    await op(operation(patch));
  });
  const button=(text,fn)=>{const b=document.createElement('button');b.type='button';b.textContent=text;b.disabled=!canEdit();b.addEventListener('click',fn);section.append(b);return b;};
  const f=frame();
  drawFireplaceFields(section,{...record,room:f?.room},{...options,fail,change,latest,button,error,operation,parse:roomFireplace,span:f&&f.end-f.start,
    placementField:({pick,section,fireplace,change})=>{
      const input=pick('Placement',fireplace.placement,placement=>change({placement}),[['breast','Breast'],['flush','Flush']],p=>p.placement);
      if(!f?.exterior){[...input.children].find(o=>o.value==='flush').disabled=true;const reason=document.createElement('small');reason.textContent='Flush needs an outside wall.';section.append(reason);}
    },
    showDepth:p=>p.placement==='breast',showOutside:p=>p.placement==='flush',warningText:()=>latest()&&roomFireplaceError(building(),latest())||'',
    resolveMaterial:(ref,key,role)=>surfaceDescription(getPlan(),{ref,role:key==='upper'?'interior_wall':role,building:building(),level:frame()?.level,...(key==='upper'?{room:frame()?.room,roomRole:'wall',parentLabel:'From the wall',parents:[frame()?.wall.faces?.[latest()?.host?.side]].filter(Boolean)}: {})},getKit())
  });
  if(f?.exterior)button('Add chimney above',()=>run(async()=>{
    const b=building(),body=roomFireplace(latest()),f=frame(),old=new Set((b.chimneys||[]).map(c=>c.id));
    // The existing chimney is axis-aligned. Bound the fireplace footprint,
    // using the outside chase for Flush and the room breast otherwise.
    const flush=body.placement==='flush',depth=flush?2:body.depth_ft;
    const offset=flush?-(f.wall.thickness||0)-depth/2:depth/2;
    const at=f.face.map((v,i)=>v+f.inward[i]*offset);
    const size_ft=[0,1].map(i=>Math.max(1.5,Math.min(8,Math.abs(f.along[i])*body.width_ft+Math.abs(f.inward[i])*depth)));
    await op({op:'add_chimney',building:buildingId,at,size_ft,top_ft:3,cap:true});
    const added=building().chimneys?.find(c=>!old.has(c.id));
    if(added){visibility?.show?.(added.id);visibility?.unlock?.(added.id);select({pieceId:added.id,buildingId});}
  }));
}
