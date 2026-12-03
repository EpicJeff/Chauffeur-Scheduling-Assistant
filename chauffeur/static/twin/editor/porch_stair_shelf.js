import { allPorches } from '../gutter_presence.js';
import { PORCH_STAIR, roomSide, sideHandleEdges, stairSide, porchStairFrame, stairRef, findPorchStair } from '../porch_stairs.js';
import { drawStairFields } from './stair_fields.js';
import { materialSlot } from './material_slot.js';
import { porchFoundation } from '../twin_porch_foundation.js';
import { surfaceDescription } from './material_catalog.js';

const along = (side, at) => (at[0] - side.a[0]) * side.axis[0] + (at[1] - side.a[1]) * side.axis[1];
const point = (side, distance) => side.a.map((v, i) => v + side.axis[i] * distance);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

// Prefer this side's middle, otherwise use the server default_at gap sweep,
// restricted to this side (ties retain outline order).
export function defaultSideStair(building, porch, room, edge) {
  const side = roomSide(room, edge);
  if (!side || !sideHandleEdges(building, room).includes(edge)) throw new Error('Choose an open porch side.');
  const intervals = (porch.stairs || []).map(s => porchStairFrame(building, room, s))
    .filter(f => f?.edge === edge).map(f => [f.start, f.start + f.length]).sort((a,b) => a[0]-b[0]);
  const width = Math.min(PORCH_STAIR.width_ft.fallback, side.length);
  if (width < 2) throw new Error('Choose a porch side at least 2 ft long.');
  const middle = side.length / 2;
  if (!intervals.some(([a,b]) => middle + width/2 > a + 1e-9 && middle - width/2 < b - 1e-9))
    return { at: point(side, middle), width_ft: width };
  let cursor = 0, best = null;
  for (const [start,end] of [...intervals, [side.length,side.length]]) {
    const gap = start - cursor;
    if (gap >= 2 && (!best || gap > best.gap)) best = { gap, at: (cursor + start)/2 };
    cursor = Math.max(cursor,end);
  }
  if (!best) throw new Error('Those stairs overlap other stairs on this porch.');
  return { at: point(side,best.at), width_ft: Math.min(width,best.gap) };
}

// End drags resize symmetrically about at. Snap along the side, then clamp.
export function stairHandleChange(side, stair, kind, delta, free = false, end = 1, exact) {
  const snap = v => free ? v : Math.round(v * 12) / 12;
  const centre = along(side, stair.at), width = stair.width_ft ?? 4;
  if (kind === 'porch_stair_middle') {
    const by = Number.isFinite(exact) ? exact : snap(delta);
    return { at: point(side, clamp(centre + by, width/2, side.length-width/2)) };
  }
  const max = 2 * Math.min(centre, side.length-centre);
  return { width_ft: clamp(Number.isFinite(exact) ? exact : snap(width + 2*end*delta), 2, max) };
}

export function drawPorchStairShelf(host, record, { getPlan, getKit, canEdit, queue, op, report, ownSlot, select, library, visibility, onSaved }) {
  if (!['porch_side','porch_stair'].includes(record?.kind)) return;
  const buildingId = record.building.id, porchId = record.porchId;
  const current = () => {
    const building = getPlan().buildings.find(b => b.id === buildingId);
    const porch = building && allPorches(building).find(p => p.id === porchId);
    const room = building?.rooms?.find(r => r.id === porchId) || porch;
    return { building, porch, room };
  };
  const section = document.createElement('section'); section.setAttribute('aria-label','Stairs'); host.append(section);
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
    const title=document.createElement('h4'); title.textContent='Stairs';section.append(title);
    (record.porch.stairs || []).forEach((stair,index) => {
      if (stairSide(record.building,record.room,stair)?.edge !== record.edge) return;
      button(`Stairs ${index+1}`,()=>select({pieceId:stairRef(record.porch,index),buildingId}));
    });
    const add=button('Add stairs',()=>run(async()=>{
      const {building,porch,room}=current(), count=porch.stairs?.length || 0;
      await op({op:'add_porch_stair',building:buildingId,porch:porchId,...defaultSideStair(building,porch,room,record.edge)});
      const after=current().porch;
      if ((after?.stairs?.length || 0)>count) {
        const id=stairRef(after,after.stairs.length-1);
        visibility?.show?.(id);visibility?.unlock?.(id);select({pieceId:id,buildingId});
      }
    }));
    add.disabled=!canEdit();
    return;
  }
  const stairId = record.piece.id;
  const latest = () => findPorchStair(current().building,stairId)?.piece;
  const change = patch => run(async()=>{
    if (!latest()) throw new Error('That stair is missing.');
    await op({op:'update_porch_stair',building:buildingId,porch:porchId,stair:stairId,...patch});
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
  const side=stairSide(record.building,record.room,record.piece);
  number('Width (ft)',record.piece.width_ft ?? 4,2,side?.length ?? 2,width_ft=>change({width_ft}));
  const slot=(title,key,fallback,nested=false)=>{
    const owner=nested?record.piece.rail:record.piece;
    section.append(materialSlot({library,ownSlot,label:({riser:'Riser',tread:'Tread',rail:'Rail'})[key],value:owner?.materials?.[key] || null,
      defaultLabel:fallback,kit:getKit(),readOnly:()=>!canEdit(),report:fail,
      resolve:ref=>{
        const {building,porch,room}=current(), foundation=porchFoundation(porch.foundation);
        const solid=key==='riser' && foundation.type==='solid';
        return surfaceDescription(getPlan(),{ref,role:nested?'black_metal':solid?'base':'patio_concrete',building,
          level:!nested&&!solid?room.level:null,parents:nested?[]:solid?[foundation.materials.solid]:[room.floor_material],parentLabel:'From the porch'},getKit());
      },
      materialOperation:ref=>({op:'update_porch_stair',building:buildingId,porch:porchId,stair:stairId,
        ...(nested?{rail:{...latest().rail,materials:{...latest().rail?.materials,[key]:ref}}}:{materials:{...latest().materials,[key]:ref}})}),
      onChange:async ref=>{
        const saved=await change(nested?{rail:{...latest().rail,materials:{...latest().rail?.materials,[key]:ref}}}:{materials:{...latest().materials,[key]:ref}});
        if(saved===false) throw Object.assign(new Error(error.textContent),{shown:true});
      }
    }));
  };
  drawStairFields({value:record.piece,latest,change,number,field,
    checkbox:(text,value,save)=>field(text,value,save,null,false),slot,alwaysTreadSlot:true,railLabel:'Rails',heightLabel:'Rail height (in)'});
  const read = (piece,label) => ({
    'Width (ft)':piece.width_ft ?? 4,'Step height (in)':piece.riser_in ?? 7,'Tread depth (in)':piece.tread_in ?? 11,
    Treads:piece.treads !== false,Rails:piece.rail?.style || '', 'Rail height (in)':piece.rail?.height_in ?? 36,
  })[label];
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

export function drawPorchStairFooter(host,record,{select}) {
  const go=document.createElement('button');go.type='button';go.textContent='Porch';go.dataset.selectPorch='';
  go.addEventListener('click',()=>select({pieceId:record.porchId,buildingId:record.building.id}));host.append(go);
}
