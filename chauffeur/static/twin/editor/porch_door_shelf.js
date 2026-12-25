import { drawCopyOnLow } from './copy_on_low.js';
import { allPorches } from '../gutter_presence.js';
import { stairSide, sideHandleEdges } from '../porch_stairs.js';
import { doorRef, findPorchDoor, porchDoor } from '../porch_doors.js';
import { drawOpeningModelSlot } from './object_shelf.js';
import { materialSlot } from './material_slot.js';
import { surfaceDescription } from './material_catalog.js';

export function drawPorchDoorShelf(host, record, { getPlan, getKit, canEdit, queue, op, report, ownSlot, select, library, visibility, onSaved }) {
  if (!['porch_side','porch_door'].includes(record?.kind)) return;
  if(record.kind==='porch_side' && !sideHandleEdges(record.building,record.room).includes(record.edge)) return;
  const buildingId = record.building.id, porchId = record.porchId;
  const current = () => {
    const building = getPlan().buildings.find(b => b.id === buildingId);
    const porch = building && allPorches(building).find(p => p.id === porchId);
    const room = building?.rooms?.find(r => r.id === porchId) || porch;
    return { building, porch: porch || {}, room };
  };
  const section=document.createElement('section');section.setAttribute('aria-label','Doors');host.append(section);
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
    const title=document.createElement('h4');title.textContent='Doors';section.append(title);
    (record.porch?.doors || []).forEach((door,index) => {
      if (stairSide(record.building,record.room,door)?.edge !== record.edge) return;
      button(`Door ${index+1}`,()=>select({pieceId:doorRef(record.porch,index),buildingId}));
    });
    const add=button('Add door',()=>run(async()=>{
      const {porch}=current(), count=porch.doors?.length || 0;
      await op({op:'add_porch_door',building:buildingId,porch:porchId,edge:record.edge});
      const after=current().porch;
      if ((after?.doors?.length || 0)>count) {
        const id=doorRef(after,after.doors.length-1);
        visibility?.show?.(id);visibility?.unlock?.(id);select({pieceId:id,buildingId});
      }
    }));
    add.disabled=!canEdit();
    return;
  }
  const doorId = record.piece.id;
  const latest = () => findPorchDoor(current().building,doorId)?.piece;
  const change = patch => run(async()=>{
    if (!latest()) throw new Error('That door is missing.');
    await op({op:'update_porch_door',building:buildingId,porch:porchId,door:doorId,...patch});
  });
  const states=[];
  function field(labelText,value,save,choices,numeric=true) {
    const label=document.createElement('label');label.textContent=labelText;
    const input=document.createElement(choices?'select':'input');
    if(choices) for(const [v,text] of choices) {const o=document.createElement('option');o.value=v;o.textContent=text;input.append(o);}
    else input.type=numeric?'number':'checkbox';
    input.setAttribute('aria-label',labelText);input.disabled=!canEdit();
    if(!numeric&&!choices)input.checked=value;else input.value=String(value);
    const raw = () => !numeric&&!choices ? input.checked : input.value;
    const state = {input,baseline:raw(),pending:0,label:labelText};
    const commit = () => {
      if(!canEdit() || raw() === state.baseline) return;
      const parsed=!numeric&&!choices?input.checked:numeric&&!choices?Number(input.value):input.value;
      if(numeric && !choices && (!input.value.trim() || !Number.isFinite(parsed) || parsed<Number(input.min) || parsed>Number(input.max))) {
        input.setAttribute('aria-invalid','true');
        fail(new Error(`Choose ${labelText.toLowerCase()} from ${input.min} to ${input.max}.`));return;
      }
      input.setAttribute('aria-invalid','false');
      const submitted=raw(), before=state.baseline; state.baseline=submitted; ++state.pending;
      Promise.resolve(save(parsed)).then(saved=>{
        if(saved===false && state.baseline===submitted) {state.baseline=before;input.setAttribute('aria-invalid','true');}
      }).finally(()=>{--state.pending;});
    };
    input.addEventListener('change',commit);
    input.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();commit();}});
    label.append(input);section.append(label);states.push(state);return input;
  }
  const number=(text,value,min,max,save)=>{const input=field(text,value,save);input.min=String(min);input.max=String(max);input.step='any';return input;};
  const door=porchDoor(record.piece);
  const side=stairSide(record.building,record.room,record.piece);
  number('Width (ft)',door.width_ft,2,Math.min(6,Math.max(2,side?.span ? side.span[1]-side.span[0] : (side?.length ?? 6))),width_ft=>change({width_ft}));
  number('Height (in)',door.height_in,72,96,height_in=>change({height_in}));
  field('Hinge',door.hinge,hinge=>change({hinge}),[['left','Left'],['right','Right']]);
  field('Swing',door.swing,swing=>change({swing}),[['out','Out'],['in','In']]);
  drawOpeningModelSlot(section,record,{canEdit,queue,op,report:fail,library,ownSlot,getKit,
    showParts:false,generatedLabel:'None (built-in)',assign:async model=>{
      const saved=await change({model});
      if(saved===false) throw Object.assign(new Error(error.textContent),{shown:true});
    }});
  drawCopyOnLow(section,record,{getPlan,getKit,canEdit,getPiece:latest,save:change,report:fail,ownSlot});
  for(const [key,label,role,fallback] of [['frame','Frame','trim','From the porch frame'],['screen','Screen','screen','Screen']]) {
    section.append(materialSlot({library,ownSlot,label,value:record.piece.materials?.[key] || null,
      defaultLabel:fallback,kit:getKit(),readOnly:()=>!canEdit(),report:fail,
      resolve:ref=>{const {building,porch}=current();return surfaceDescription(getPlan(),{ref,role,building,
        parents:key==='frame'?[porch.sides?.materials?.frame,porch.materials?.column]:[porch.sides?.materials?.screen,porch.materials?.screen],parentLabel:'From the porch'},getKit());},
      materialOperation:ref=>({op:'update_porch_door',building:buildingId,porch:porchId,door:doorId,materials:{...latest()?.materials,[key]:ref}}),
      onChange:async ref=>{const saved=await change({materials:{...latest()?.materials,[key]:ref}});
        if(saved===false) throw Object.assign(new Error(error.textContent),{shown:true});}
    }));
  }
  const read=(piece,label)=>{const d=porchDoor(piece);return {'Width (ft)':d.width_ft,'Height (in)':d.height_in,Hinge:d.hinge,Swing:d.swing}[label];};
  ownSlot?.({refresh(){
    const piece=latest();
    for(const state of states) {
      const {input}=state;input.disabled=!canEdit();
      const raw=input.type==='checkbox'?input.checked:input.value;
      if(piece && document.activeElement!==input && raw===state.baseline && !state.pending) {
        const value=read(piece,state.label);
        if(input.type==='checkbox') input.checked=value; else input.value=String(value);
        state.baseline=input.type==='checkbox'?input.checked:input.value;
      }
    }
  },dispose(){section.remove();}});
}
