import { twinDanger } from '../palette.js';
import { kitchenRun, ELEMENT_TYPES, SLOTS, UPPERS, canOwnCorner, runCorners, runFrame, runFit, runUpperMessages } from '../kitchen_runs.js';
import { drawOpeningModelSlot } from './object_shelf.js';
import { materialSlot } from './material_slot.js';
import { surfaceDescription } from './material_catalog.js';

const labels={base:'Base cabinet',sink:'Sink',dishwasher:'Dishwasher',range:'Range',cooktop:'Cooktop',oven_tower:'Oven tower',fridge:'Fridge',pantry:'Pantry',filler:'Filler',
  doors:'Doors',drawers:'Drawers',oven_micro:'Oven + microwave',double_oven:'Double oven',bare:'Bare',panel:'Panelled',cabinet:'Cabinet',glass:'Glass',shelf:'Shelf',hood:'Hood',none:'None'};

export function drawRunShelf(host,record,options) {
  if(record?.kind!=='run')return;
  const {getPlan,getKit,canEdit,queue,op,report,ownSlot,library,onSaved,kitchenStats}=options;
  const buildingId=record.building.id,id=record.piece.id;
  const building=()=>getPlan().buildings.find(b=>b.id===buildingId);
  const latest=()=>building()?.runs?.find(r=>r.id===id);
  const parsed=()=>latest()&&kitchenRun(latest());
  const frame=()=>latest()&&runFrame(building(),latest());
  const root=document.createElement('section');root.setAttribute('aria-label','Kitchen');host.append(root);
  const error=document.createElement('small');error.setAttribute('role','status');root.append(error);
  const fail=err=>{error.textContent=err.message;report(Object.assign(err,{shown:true}));};
  const operation=patch=>({op:'update_run',building:buildingId,run:id,...patch});
  const change=patch=>Promise.resolve(queue(async()=>{
    if(!canEdit())return false;
    error.textContent='';if(!latest())throw new Error('That kitchen run is missing.');
    await op(operation(typeof patch==='function'?patch():patch));onSaved?.();return true;
  })).catch(err=>{fail(err);return false;});
  const section=name=>{const s=document.createElement('section');s.setAttribute('aria-label',name);const h=document.createElement('h4');h.textContent=name;s.append(h);root.append(s);return s;};
  const controls=[],disabledControls=new Set();
  function field(parent,label,value,save,choices=null,range=null) {
    const wrap=document.createElement('label');wrap.textContent=label;
    const input=document.createElement(choices?'select':'input');input.setAttribute('aria-label',label);input.disabled=!canEdit();
    if(choices)for(const [v,text] of choices){const o=document.createElement('option');o.value=v;o.textContent=text;input.append(o);}
    else input.type=typeof value==='boolean'?'checkbox':'number';
    if(input.type==='checkbox')input.checked=value;else input.value=String(value);
    if(range){input.min=String(range[0]);input.max=String(range[1]);input.step='any';}
    let baseline=input.type==='checkbox'?input.checked:input.value;
    const commit=()=>{
      if(!canEdit())return;
      let next=input.type==='checkbox'?input.checked:choices?input.value:Number(input.value);
      if(!choices&&input.type!=='checkbox'){
        if(!input.value.trim()||!Number.isFinite(next)){input.value=baseline;input.setAttribute('aria-invalid','true');fail(new Error('Choose a finite number.'));return;}
        next=Math.max(range[0],Math.min(range[1],next));input.value=String(next);
      }
      const raw=input.type==='checkbox'?input.checked:input.value;if(raw===baseline){input.setAttribute('aria-invalid','false');return;}
      const previous=baseline;baseline=raw;
      input.setAttribute('aria-invalid','false');
      Promise.resolve(save(next)).then(saved=>{if(saved===false&&baseline===raw){
        baseline=previous;if(input.type==='checkbox')input.checked=previous;else input.value=previous;
        input.setAttribute('aria-invalid','true');
      }});
    };
    input.addEventListener('change',commit);input.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();commit();}});
    wrap.append(input);parent.append(wrap);controls.push(input);return input;
  }
  function button(parent,text,fn,disabled=false){const b=document.createElement('button');b.type='button';b.textContent=text;b.dataset.runDisabled=String(disabled);b.disabled=disabled||!canEdit();b.addEventListener('click',()=>{if(canEdit()&&!disabled)fn();});parent.append(b);return b;}
  const elements=section('Elements'),p=kitchenRun(record.piece);
  const editElement=(index,edit)=>change(()=>{const elements=structuredClone(latest().elements);edit(elements[index],elements);return {elements};});
  for(const [index,e] of p.elements.entries()){
    const row=document.createElement('section');row.dataset.runElement=String(index);row.setAttribute('aria-label',`Element ${index+1}`);elements.append(row);
    const spec=ELEMENT_TYPES[e.type],label=part=>`Element ${index+1} ${part}`;
    field(row,label('type'),e.type,type=>editElement(index,(element)=>{
      const next=ELEMENT_TYPES[type];element.type=type;element.width_in=next.width_in[2];
      if(!next.variants.includes(element.variant))delete element.variant;
      if(!next.uppers.includes(element.upper?.type))delete element.upper;
      delete element.model;
    }),Object.keys(ELEMENT_TYPES).map(t=>[t,labels[t]]));
    if(spec.variants.length)field(row,label('variant'),e.variant,value=>editElement(index,element=>{element.variant=value;}),spec.variants.map(v=>[v,labels[v]]));
    field(row,label('width (in)'),e.width_in,value=>editElement(index,element=>{element.width_in=value;}),null,spec.width_in);
    if(spec.uppers.length>1)field(row,label('upper'),e.upper.type,value=>editElement(index,element=>{element.upper={type:value};}),spec.uppers.map(v=>[v,labels[v]]));
    if(spec.model)drawOpeningModelSlot(row,{...record,piece:e},{...options,report:fail,showParts:false,expectedKind:e.type,generatedLabel:'None (built-in)',
      acceptModel:entry=>entry.kind==='model'||entry.kind===e.type||entry.kind==='furniture'&&(entry.object_kind===e.type||entry.category===e.type),
      assign:async model=>{if(await editElement(index,element=>{if(model)element.model=model;else delete element.model;})===false)throw Object.assign(new Error(error.textContent),{shown:true});}});
    const move=to=>editElement(index,(_element,elements)=>{const [value]=elements.splice(index,1);elements.splice(to,0,value);});
    button(row,'Move left',()=>move(index-1),index===0);button(row,'Move right',()=>move(index+1),index===p.elements.length-1);
    button(row,'Remove',()=>editElement(index,(_element,elements)=>elements.splice(index,1)),p.elements.length===1);
  }
  button(elements,'Add element',()=>change(()=>({elements:[...latest().elements,{type:'base',width_in:18}]})));
  const style=section('Style');
  for(const [key,label,choices] of [['door','Door',[['shaker','Shaker'],['slab','Slab'],['raised','Raised panel'],['glass','Glass']]],['hardware','Hardware',[['bar','Bar pull'],['knob','Knob'],['cup','Cup pull'],['none','None']]],['toe_kick','Toe kick'],['crown','Crown']])
    field(style,label,p.style[key],value=>change(()=>({style:{...parsed().style,[key]:value}})),choices);
  const uppers=section('Uppers');
  for(const [key,label] of [['bottom_in','Bottom height (in)'],['height_in','Height (in)']])field(uppers,label,p.uppers[key],value=>change(()=>({uppers:{...parsed().uppers,[key]:value}})),null,UPPERS[key]);
  const corners=runCorners(record.building).filter(c=>c.owner===id);
  if(corners.length){const s=section('Corner');for(const pair of corners){
    const other=record.building.runs.find(r=>r.id===pair.other),allowed=Math.min(runFrame(record.building,record.piece).width_ft,runFrame(record.building,other).width_ft)>=3-1e-6;
    const input=field(s,pair.owner_end==='start'?'Left corner':'Right corner',pair.style,value=>change(()=>({corners:{...parsed().corners,[pair.owner_end]:value}})),[['blind','Blind'],['lazy_susan','Lazy susan']]);
    if(!canOwnCorner(p.elements[pair.owner_end==='start'?0:p.elements.length-1])){disabledControls.add(input);const reason=document.createElement('small');reason.textContent='The end cabinet must be a base 36 in or wider.';s.append(reason);}
    if(!allowed){[...input.children].find(o=>o.value==='lazy_susan').disabled=true;const reason=document.createElement('small');reason.textContent='Lazy susan needs both arms 36 in or longer.';s.append(reason);}
  }}
  const materials=section('Materials'),roles={box:'cabinet',doors:'cabinet',counter:'counter',backsplash:'shower_tile',hardware:'stainless',appliance:'stainless'};
  for(const key of SLOTS)materials.append(materialSlot({library,ownSlot,label:key[0].toUpperCase()+key.slice(1),value:p.materials[key]||null,defaultLabel:'Built-in',kit:getKit(),readOnly:()=>!canEdit(),report:fail,
    resolve:ref=>surfaceDescription(getPlan(),{ref,role:roles[key],building:building(),level:frame()?.level},getKit()),
    materialOperation:ref=>operation({materials:{...latest()?.materials,[key]:ref}}),
    onChange:async ref=>{if(await change(()=>({materials:{...latest()?.materials,[key]:ref}}))===false)throw Object.assign(new Error(error.textContent),{shown:true});}
  }));
  const fit=section('Fit');fit.dataset.runFit='';
  const cost=document.createElement('p');cost.className='editor-yard-look-note';cost.dataset.runCost='';root.append(cost);
  const messages=document.createElement('div');fit.append(messages);
  const refresh=()=>{
    const stats=kitchenStats?.(buildingId,id);cost.hidden=!stats;
    cost.textContent=stats?`${stats.triangles.toLocaleString()} triangles (${stats.tier}) \u00b7 ${stats.draws} ${stats.draws===1?'draw':'draws'} for all kitchens in the house`:'';
    messages.replaceChildren();const r=latest();if(!r)return;
    const issues=runFit(building(),r);
    for(const message of [...issues.map(i=>({text:i.message,danger:true})),...(!issues.length?[{text:'Fits the wall.'}]:[]),...runUpperMessages(building(),r).map(text=>({text}))]){
      const line=document.createElement('p');line.textContent=message.text;if(message.danger){line.dataset.danger='';line.style.color=twinDanger;}messages.append(line);
    }
    controls.forEach(input=>{input.disabled=disabledControls.has(input)||!canEdit();});
    root.querySelectorAll('[data-run-disabled]').forEach(b=>{b.disabled=b.dataset.runDisabled==='true'||!canEdit();});
  };
  refresh();ownSlot?.({refresh,dispose(){root.remove();}});
}
