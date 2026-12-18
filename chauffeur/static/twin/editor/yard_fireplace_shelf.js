import { drawFireplaceFields } from './fireplace_fields.js';
import { FIELDS, yardFireplace, recordError, fitIssues } from '../yard_fireplaces.js';
import { surfaceDescription } from './material_catalog.js';

// Same form builder and field lifecycle as the room and porch fireplace cards.
export function drawYardFireplaceShelf(host,record,options){
  const {getPlan,getKit,canEdit,queue,op,report,onSaved}=options,id=record.piece.id;
  const latest=()=>getPlan().site?.fireplaces?.find(f=>f.id===id);
  const section=document.createElement('section');section.setAttribute('aria-label','Outdoor fireplace');host.append(section);
  const error=document.createElement('small');error.setAttribute('role','status');section.append(error);
  const operation=patch=>({op:'update_site_shape',list:'fireplaces',id,...patch});
  const fail=err=>{error.textContent=err.message;report(Object.assign(err,{shown:true}));};
  const change=patch=>Promise.resolve(queue(async()=>{
    if(!canEdit()||!latest())return false;
    const current=latest(),value=Object.fromEntries(Object.entries({...current,...patch}).filter(([k])=>[...FIELDS,'id'].includes(k)));
    const reason=recordError(value);if(reason)throw new Error(reason);
    await op(operation(patch));onSaved?.();return true;
  })).catch(err=>{fail(err);return false;});
  const button=(text,fn)=>{const b=document.createElement('button');b.type='button';b.textContent=text;b.disabled=!canEdit();b.addEventListener('click',fn);section.append(b);return b;};
  drawFireplaceFields(section,record,{...options,latest,operation,fail,change,button,error,parse:yardFireplace,outdoor:true,placementField:()=>{},
    warningText:()=>latest()?fitIssues(getPlan(),latest()).map(i=>i.message).join(' '):'',
    resolveMaterial:(ref,key)=>{
      const kit=getKit(),stone=kit.materials?.base?'base':kit.materials?.porch_brick?'porch_brick':'siding';
      const wood=kit.materials?.retaining_timber?'retaining_timber':kit.materials?.door?'door':kit.materials?.fence?'fence':'trim';
      return surfaceDescription(getPlan(),{ref,role:key==='mantel'?wood:stone},kit);
    }});
  const cost=document.createElement('small');cost.textContent='Up to 5 finish draws plus the firebox, merged with matching yard fireplace finishes; fire uses the existing effects.';section.append(cost);
}
