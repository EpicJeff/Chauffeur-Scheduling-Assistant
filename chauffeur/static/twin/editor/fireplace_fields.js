import { drawCopyOnLow } from './copy_on_low.js';
import { PORCH_FIREPLACE } from '../porch_fireplaces.js';
import { drawOpeningModelSlot, linkEntityPicker } from './object_shelf.js';
import { materialSlot } from './material_slot.js';
import { fitsFirebox } from '../model_anchors.js';

// The porch and room shelves share the same fields and lifecycle.
export function drawFireplaceFields(section,record,{getPlan,getKit,canEdit,queue,op,ownSlot,library,fail,change,latest,button,error,parse,span,placementField,showDepth=()=>true,showOutside=()=>true,warningText=()=>'',resolveMaterial,operation,outdoor=false}) {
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
  const fireplace=parse(record.piece);
  
  const getters=new Map();
  const num=(label,value,r,patch,read)=>{getters.set(label,read);return number(label,value,r.min,r.max,patch);};
  const pick=(label,value,save,choices,read)=>{getters.set(label,read);return field(label,value,save,choices,false);};
  const toggle=(label,value,save,read)=>{getters.set(label,read);return field(label,value,save,null,false);};
  placementField({pick,section,fireplace,change});
  const maxWidth=Math.max(3,Math.min(12,span ?? 12));
  num('Width (ft)',fireplace.width_ft,{min:3,max:maxWidth},width_ft=>change({width_ft}),p=>p.width_ft);
  if(showDepth(fireplace))num('Depth (ft)',fireplace.depth_ft,outdoor?{min:2,max:6}:PORCH_FIREPLACE.depth_ft,depth_ft=>change({depth_ft}),p=>p.depth_ft);
  const level=record.building?.levels?.find(l=>l.id===record.room?.level)||record.building?.levels?.[0];
  const wallHeight=level?.ceiling||20;
  if(outdoor){
    num('Height (ft)',fireplace.height_ft,{min:4,max:12},height_ft=>change({height_ft}),p=>p.height_ft);
    num('Chimney height (ft)',fireplace.chimney.height_ft,{min:0,max:12},height_ft=>change({chimney:{height_ft}}),p=>p.chimney.height_ft);
    num('Rotation (degrees)',fireplace.rotation||0,{min:0,max:360},rotation=>change({rotation}),p=>p.rotation||0);
  }else num('Surround height (ft)',fireplace.surround_ft,{min:2.5,max:Math.min(20,wallHeight)},surround_ft=>change({surround_ft}),p=>p.surround_ft);
  num('Stone band (in)',fireplace.band_in,PORCH_FIREPLACE.band_in,band_in=>change({band_in}),p=>p.band_in);
  function nested(group,key,label) {
    const ranges=PORCH_FIREPLACE[group];
    return num(label,(fireplace[group]||Object.fromEntries(Object.entries(ranges).map(([k,r])=>[k,r.fallback])))[key],ranges[key],value=>change({[group]:{...latest()?.[group],[key]:value}}),p=>p[group]?.[key]??ranges[key].fallback);
  }
  nested('firebox','width_in','Firebox width (in)');nested('firebox','height_in','Firebox height (in)');
  toggle('Mantel',!!fireplace.mantel,on=>change({mantel:on?{}:null}),p=>!!p.mantel);
  if(fireplace.mantel)pick('Mantel style',fireplace.mantel.style,style=>change({mantel:{...latest()?.mantel,style}}),[['shelf','Shelf'],['full','Full']],p=>p.mantel?.style??'shelf');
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
  const warn=()=>{warning.textContent=warningText();warning.hidden=!warning.textContent;};
  warn();
  drawOpeningModelSlot(section,record,{canEdit,queue,op,report:fail,library,ownSlot,getKit,
    showParts:false,expectedKind:'firebox',acceptModel:record=>!!record&&!['material','door','window'].includes(record.kind)
      &&(fitsFirebox(record)||(record.kind==='furniture'&&String(record.id||'').startsWith('import-'))),generatedLabel:'None (built-in)',assign:async model=>{
      const saved=await change({model});
      if(saved===false) throw Object.assign(new Error(error.textContent),{shown:true});
    }});
  drawCopyOnLow(section,record,{getPlan,getKit,canEdit,getPiece:latest,save:change,report:fail,ownSlot});
  for(const [key,label,role,fallback] of [['surround','Surround','siding','Surround'],['upper','Upper','siding','From the house'],['outside','Outside','siding','From the house'],['mantel','Mantel','trim','Mantel'],['hearth','Hearth','concrete','Hearth']]) {
    if(key==='outside'&&!showOutside(fireplace))continue;
    section.append(materialSlot({library,ownSlot,label,value:record.piece.materials?.[key] || null,
      defaultLabel:fallback,kit:getKit(),readOnly:()=>!canEdit(),report:fail,
      resolve:ref=>resolveMaterial(ref,key,role),
      materialOperation:ref=>operation({materials:{...latest()?.materials,[key]:ref}}),
      onChange:async ref=>{const saved=await change({materials:{...latest()?.materials,[key]:ref}});
        if(saved===false) throw Object.assign(new Error(error.textContent),{shown:true});}
    }));
  }
  const read=(piece,label)=>getters.get(label)?.(parse(piece));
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
