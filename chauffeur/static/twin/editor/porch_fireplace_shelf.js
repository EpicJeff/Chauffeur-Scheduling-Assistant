import { drawFireplaceFields } from './fireplace_fields.js';
import { allPorches } from '../gutter_presence.js';
import { stairSide, sideHandleEdges } from '../porch_stairs.js';
import { fireplaceRef, findPorchFireplace, porchFireplace } from '../porch_fireplaces.js';
import { surfaceDescription } from './material_catalog.js';

export function drawPorchFireplaceShelf(host, record, { getPlan, getKit, canEdit, queue, op, report, ownSlot, select, library, visibility, haLink, view, onSaved }) {
  if (!['porch_side','porch_fireplace'].includes(record?.kind)) return;
  if(record.kind==='porch_side' && !sideHandleEdges(record.building,record.room).includes(record.edge)) return;
  const buildingId = record.building.id, porchId = record.porchId;
  const current = () => {
    const building = getPlan().buildings.find(b => b.id === buildingId);
    const porch = building && allPorches(building).find(p => p.id === porchId);
    const room = building?.rooms?.find(r => r.id === porchId) || porch;
    return { building, porch: porch || {}, room };
  };
  const section=document.createElement('section');section.setAttribute('aria-label','Fireplaces');host.append(section);
  const error = document.createElement('small'); error.setAttribute('role','status'); section.append(error);
  const fail = err => { error.textContent = err.message; report(Object.assign(err,{shown:true})); };
  const run = work => Promise.resolve(queue(async () => {
    if (!canEdit()) return;
    error.textContent = '';
    await work();
    onSaved?.();
    return true;
  })).catch(err => {fail(err);return false;});
  const button = (text, fn) => {
    const b = document.createElement('button'); b.type='button'; b.textContent=text;
    b.addEventListener('click',fn); section.append(b); return b;
  };
  if (record.kind === 'porch_side') {
    const title=document.createElement('h4');title.textContent='Fireplaces';section.append(title);
    (record.porch?.fireplaces || []).forEach((fireplace,index) => {
      if (stairSide(record.building,record.room,fireplace)?.edge !== record.edge) return;
      button(`Fireplace ${index+1}`,()=>select({pieceId:fireplaceRef(record.porch,index),buildingId}));
    });
    const add=button('Add fireplace',()=>run(async()=>{
      const {porch}=current(), count=porch.fireplaces?.length || 0;
      await op({op:'add_porch_fireplace',building:buildingId,porch:porchId,edge:record.edge});
      const after=current().porch;
      if ((after?.fireplaces?.length || 0)>count) {
        const id=fireplaceRef(after,after.fireplaces.length-1);
        visibility?.show?.(id);visibility?.unlock?.(id);select({pieceId:id,buildingId});
      }
    }));
    add.disabled=!canEdit();
    return;
  }
  const fireplaceId = record.piece.id;
  const latest = () => findPorchFireplace(current().building,fireplaceId)?.piece;
  const change = patch => run(async()=>{
    if (!latest()) throw new Error('That fireplace is missing.');
    await op({op:'update_porch_fireplace',building:buildingId,porch:porchId,fireplace:fireplaceId,...patch});
  });
  const side=stairSide(record.building,record.room,record.piece);
  drawFireplaceFields(section,record,{getPlan,getKit,canEdit,queue,op,ownSlot,library,fail,change,latest,button,error,parse:porchFireplace,span:side?.span&&side.span[1]-side.span[0],
    placementField:({pick,fireplace,change})=>pick('Placement',fireplace.placement,placement=>change({placement}),[['inset','Inset'],['bump_out','Bump-out']],p=>p.placement),
    warningText:()=>{const check=view?.fireplaceShedCheck?.(buildingId,fireplaceId);return latest()?.placement==='bump_out'?(check?.error||(check?.flattened?'Shed roof flattened to clear the eave.':'')):'';},
    operation:patch=>({op:'update_porch_fireplace',building:buildingId,porch:porchId,fireplace:fireplaceId,...patch}),
    resolveMaterial:(ref,key,role)=>{const {building,porch}=current();return surfaceDescription(getPlan(),{ref,role,building,parents:porch.materials?.[key]?[porch.materials[key]]:[],parentLabel:'From the porch'},getKit());}
  });
}
