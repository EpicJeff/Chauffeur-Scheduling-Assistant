import { allPorches } from '../gutter_presence.js';
import { stairSide, sideHandleEdges } from '../porch_stairs.js';
import { fireplaceRef, findPorchFireplace, porchFireplace, PORCH_FIREPLACE } from '../porch_fireplaces.js';
import { drawOpeningModelSlot, linkEntityPicker } from './object_shelf.js';
import { materialSlot } from './material_slot.js';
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
  const states=[];
  function field(labelText,value,save,choices,numeric=true) {
    const label=document.createElement('label');label.textContent=labelText;
    const input=document.createElement(choices?'select':'input');
    if(choices) for(const [v,text] of choices) {const o=document.createElement('option');o.value=v;o.textContent=text;input.append(o);}
    else input.type=numeric?'number':'checkbox';
    input.setAttribute('aria-label',labelText);input.disabled=!canEdit();
    if(!numeric&&!choices)input.checked=value;else input.value=String(value);
    const raw = () => input.type==='checkbox' ? input.checked : input.value;
    const state = {input,baseline:raw(),pending:0,label:labelText};
    const commit = () => {
      if(!canEdit() || raw() === state.baseline) return;
      const parsed=input.type==='checkbox'?input.checked:numeric&&!choices?Number(input.value):input.value;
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
  const fireplace=porchFireplace(record.piece);
  const side=stairSide(record.building,record.room,record.piece);
  const getters=new Map();
  const num=(label,value,r,patch,read)=>{getters.set(label,read);return number(label,value,r.min,r.max,patch);};
  const pick=(label,value,save,choices,read)=>{getters.set(label,read);return field(label,value,save,choices,false);};
  const toggle=(label,value,save,read)=>{getters.set(label,read);return field(label,value,save,null,false);};
  pick('Placement',fireplace.placement,placement=>change({placement}),[['inset','Inset'],['bump_out','Bump-out']],p=>p.placement);
  const maxWidth=Math.max(3,Math.min(12,side?.span?side.span[1]-side.span[0]:12));
  num('Width (ft)',fireplace.width_ft,{min:3,max:maxWidth},width_ft=>change({width_ft}),p=>p.width_ft);
  num('Depth (ft)',fireplace.depth_ft,PORCH_FIREPLACE.depth_ft,depth_ft=>change({depth_ft}),p=>p.depth_ft);
  const level=record.building.levels?.find(l=>l.id===record.room?.level)||record.building.levels?.[0];
  const wallHeight=level?.ceiling||20;
  num('Surround height (ft)',fireplace.surround_ft,{min:2.5,max:Math.min(20,wallHeight)},surround_ft=>change({surround_ft}),p=>p.surround_ft);
  function nested(group,key,label) {
    const ranges=PORCH_FIREPLACE[group];
    return num(label,(fireplace[group]||Object.fromEntries(Object.entries(ranges).map(([k,r])=>[k,r.fallback])))[key],ranges[key],value=>change({[group]:{...latest()?.[group],[key]:value}}),p=>p[group]?.[key]??ranges[key].fallback);
  }
  nested('firebox','width_in','Firebox width (in)');nested('firebox','height_in','Firebox height (in)');
  toggle('Mantel',!!fireplace.mantel,on=>change({mantel:on?{}:null}),p=>!!p.mantel);
  if(fireplace.mantel)for(const [key,label] of [['height_in','Mantel height (in)'],['depth_in','Mantel depth (in)'],['thick_in','Mantel thickness (in)']])nested('mantel',key,label);
  toggle('Hearth',!!fireplace.hearth,on=>change({hearth:on?{}:null}),p=>!!p.hearth);
  if(fireplace.hearth){nested('hearth','depth_in','Hearth depth (in)');nested('hearth','raise_in','Hearth raise (in)');}
  const switchInput=field('Fire switch',fireplace.fire.switch||'',value=>change({fire:{...latest()?.fire,switch:value.trim()||null}}),null,false);
  switchInput.type='text';switchInput.checked=false;switchInput.value=fireplace.fire.switch||'';
  // Text with the shared entity suggestions also permits clearing a retired link.
  const switchState=states.at(-1);switchState.baseline=switchInput.value;
  getters.set('Fire switch',p=>p.fire.switch||'');
  switchInput.placeholder='None';linkEntityPicker(switchInput,PORCH_FIREPLACE.fireDomains);
  button('None',()=>change({fire:{...latest()?.fire,switch:null}}));
  let liveState=null,disposed=false,lastRead=0;
  const stateLine=document.createElement('small');stateLine.dataset.fireState='';section.append(stateLine);
  const updateState=()=>{if(!fireplace.fire.switch){stateLine.hidden=true;return;}stateLine.textContent=`Switch state: ${liveState?.state||'Unavailable'}`;};
  updateState();
  if(!fireplace.fire.switch)toggle('Fire on',fireplace.fire.on,on=>change({fire:{...latest()?.fire,on}}),p=>p.fire.on);
  const warning=document.createElement('small');warning.dataset.fireplaceWarning='';section.append(warning);
  const warn=()=>{const check=view?.fireplaceShedCheck?.(buildingId,fireplaceId);warning.textContent=latest()?.placement==='bump_out'?(check?.error||(check?.flattened?'Shed roof flattened to clear the eave.':'')):'';warning.hidden=!warning.textContent;};
  warn();
  drawOpeningModelSlot(section,record,{canEdit,queue,op,report:fail,library,ownSlot,getKit,
    showParts:false,expectedKind:'firebox',acceptModel:entry=>['firebox','fireplace'].includes(entry.kind)||(entry.anchors||[]).some(a=>a.kind==='effect'&&a.effect==='fire'),generatedLabel:'None (built-in)',assign:async model=>{
      const saved=await change({model});
      if(saved===false) throw Object.assign(new Error(error.textContent),{shown:true});
    }});
  for(const [key,label,role,fallback] of [['surround','Surround','siding','Surround'],['upper','Upper','siding','From the house'],['outside','Outside','siding','From the house'],['mantel','Mantel','trim','Mantel'],['hearth','Hearth','concrete','Hearth']]) {
    section.append(materialSlot({library,ownSlot,label,value:record.piece.materials?.[key] || null,
      defaultLabel:fallback,kit:getKit(),readOnly:()=>!canEdit(),report:fail,
      resolve:ref=>{const {building,porch}=current();return surfaceDescription(getPlan(),{ref,role,building,
        parents:porch.materials?.[key]?[porch.materials[key]]:[],parentLabel:'From the porch'},getKit());},
      materialOperation:ref=>({op:'update_porch_fireplace',building:buildingId,porch:porchId,fireplace:fireplaceId,materials:{...latest()?.materials,[key]:ref}}),
      onChange:async ref=>{const saved=await change({materials:{...latest()?.materials,[key]:ref}});
        if(saved===false) throw Object.assign(new Error(error.textContent),{shown:true});}
    }));
  }
  const read=(piece,label)=>getters.get(label)?.(porchFireplace(piece));
  const refreshSwitchState=()=>{
    if(!fireplace.fire.switch || disposed || Date.now()-lastRead<=5000)return;
    lastRead=Date.now();
    fetch((window.chfBase??'../')+'api/ha/card/states').then(r=>r.ok?r.json():null).then(data=>{
      if(disposed)return;
      const row=data?.reachable===false?null:data?.states?.[fireplace.fire.switch];
      liveState=row?.stale||row?.reachable===false?null:row;updateState();
    }).catch(()=>{if(!disposed){liveState=null;updateState();}});
  };
  refreshSwitchState();
  ownSlot?.({refresh(){
    const piece=latest();warn();refreshSwitchState();
    for(const state of states) {
      const {input}=state;input.disabled=!canEdit();
      const raw=input.type==='checkbox'?input.checked:input.value;
      if(piece && document.activeElement!==input && raw===state.baseline && !state.pending) {
        const value=read(piece,state.label);
        if(input.type==='checkbox') input.checked=value; else input.value=String(value);
        state.baseline=input.type==='checkbox'?input.checked:input.value;
      }
    }
  },dispose(){disposed=true;section.remove();}});
}
