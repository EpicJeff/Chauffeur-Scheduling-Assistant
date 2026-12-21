import { modelRecord } from '../twin_library.js';
import { mirrorLightBatch, mirrorLightDeletes, bathroomLightEntities, defaultMirrorEntity, lightEntity } from './bath_lights.js';
import { lampModelError } from '../bath_lamp.js';
import { twinDanger, twinAttention } from '../palette.js';
import { kitchenRun, elementFootprintIn, laundryMinimumIn, islandBackSpan, takesPanels, ELEMENT_TYPES, BUILT_IN_TYPES, BATH_TYPES, BATH_SLOTS, BATH_RANGES, BATH_UPPERS, ISLAND_TYPES, ISLAND_SLOTS, TABLE_RANGES, TABLE_SLOTS, SLOTS, BUILT_IN_SLOTS, UPPERS, elementSpec, elementDepthIn, SIZES, canOwnCorner, runCorners, runFrame, islandFrame, runSpan, runTop, runFit, runUpperMessages, fillOffAt, STACKED_TALL_TYPES } from '../kitchen_runs.js';
import { drawOpeningModelSlot } from './object_shelf.js';
import { materialSlot } from './material_slot.js';
import { surfaceDescription } from './material_catalog.js';
import { runModelFitMessages } from '../run_model_fit.js';

const labels={rangetop:'Rangetop',beverage_fridge:'Beverage fridge',wine_column:'Wine column',appliance_bay:'Appliance bay',plain:'Plain',fluted:'Fluted',single:'Single',double:'Double',base:'Base cabinet',sink:'Sink',dishwasher:'Dishwasher',range:'Range',cooktop:'Cooktop',oven_tower:'Oven tower',fridge:'Fridge',pantry:'Pantry',filler:'Filler',
  cabinet:'Cabinet',shelves:'Shelves',tall:'Tall',bookcase:'Bookcase',desk:'Desk',seat:'Seat',media:'Media',laundry:'Laundry',hook_rail:'Hook rail',
  doors:'Doors',drawers:'Drawers',cubbies:'Cubbies',open:'Open',side_by_side:'Side by side',stacked:'Stacked',panel:'Panel',lockers:'Lockers',hooks:'Hooks',
  oven_micro:'Oven + microwave',double_oven:'Double oven',bare:'Bare',glass:'Glass',shelf:'Shelf',hood:'Hood',chimney_hood:'Chimney hood',microwave:'Microwave, cabinet above',hutch:'Hutch',niche:'Niche',floating_shelf:'Floating shelves',none:'None'};
const variantLabel=v=>v==='panel'?'Panelled':labels[v];
const fmtIn=v=>String(Math.round(v*10)/10);

export function drawRunShelf(host,record,options) {
  if(record?.kind!=='run')return;
  const {getPlan,getKit,canEdit,queue,op,report,ownSlot,library,onSaved,kitchenStats,liveRunFit,getHaState,runForms=new Map()}=options;
  const buildingId=record.building.id,id=record.piece.id;
  const building=()=>getPlan().buildings.find(b=>b.id===buildingId);
  const latest=()=>building()?.runs?.find(r=>r.id===id);
  const parsed=()=>latest()&&kitchenRun(latest());
  const frame=()=>latest()&&((island||tub)?islandFrame(building(),latest()):runFrame(building(),latest()));
  const p=kitchenRun(record.piece),tub=p.kind==='bath_floor',bath=p.kind==='bath',built=p.kind==='built_in',island=p.kind==='island',table=island&&p.form==='table',typeMap=bath?BATH_TYPES:built?BUILT_IN_TYPES:island?Object.fromEntries(ISLAND_TYPES.map(t=>[t,ELEMENT_TYPES[t]])):ELEMENT_TYPES;
  const root=document.createElement('section');root.setAttribute('aria-label',tub?'Tub':bath?'Bathroom':table?'Table':island?'Island':built?'Built-in':'Kitchen');host.append(root);
  const error=document.createElement('small');error.setAttribute('role','status');root.append(error);
  const fail=err=>{error.textContent=err.message;report(Object.assign(err,{shown:true}));};
  const operation=patch=>({op:'update_run',building:buildingId,run:id,...patch});
  const change=(patch,afterSave)=>Promise.resolve(queue(async()=>{
    if(!canEdit())return false;
    error.textContent='';if(!latest())throw new Error(bath?'That bathroom is missing.':island?'That island is missing.':built?'That built-in is missing.':'That kitchen run is missing.');
    const next=await (typeof patch==='function'?patch():patch);if(next===false)return false;
    const {lightDeletes,...fields}=next;
    if(fields.elements)for(const [i,e] of fields.elements.entries())if(e.faces&&(e.type!=='pantry'||bath||built||island||i!==0&&i!==fields.elements.length-1))delete e.faces;
    const update=operation(fields),lightOps=lightDeletes||[];
    await op(lightOps.length?{op:'batch',ops:[...lightOps,update]}:update);afterSave?.();onSaved?.();return true;
  })).catch(err=>{fail(err);return false;});
  const section=name=>{const s=document.createElement('section');s.setAttribute('aria-label',name);const h=document.createElement('h4');h.textContent=name;s.append(h);root.append(s);return s;};
  const controls=[],disabledControls=new Set();
  function field(parent,label,value,save,choices=null,range=null,opts={}) {
    const {allowEmpty=false,placeholder=''}=opts;
    const wrap=document.createElement('label');wrap.textContent=label;
    const input=document.createElement(choices?'select':'input');input.setAttribute('aria-label',label);input.disabled=!canEdit();
    if(choices)for(const [v,text] of choices){const o=document.createElement('option');o.value=v;o.textContent=text;input.append(o);}
    else input.type=typeof value==='boolean'?'checkbox':'number';
    if(input.type==='checkbox')input.checked=value;else input.value=String(value);
    if(placeholder)input.placeholder=placeholder;
    if(range){input.min=String(range[0]);input.max=String(range[1]);input.step='any';}
    let baseline=input.type==='checkbox'?input.checked:input.value;
    const commit=()=>{
      if(!canEdit())return;
      let next=input.type==='checkbox'?input.checked:choices?input.value:Number(input.value);
      if(!choices&&input.type!=='checkbox'){
        if(allowEmpty&&!input.value.trim()){
          next=null;input.value='';
        }else{
          if(!input.value.trim()||!Number.isFinite(next)){input.value=baseline;input.setAttribute('aria-invalid','true');fail(new Error('Choose a finite number.'));return;}
          next=Math.max(range[0],Math.min(range[1],next));input.value=String(next);
        }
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
  if(island){
    const choices=document.createElement('div');choices.className='editor-material-actions editor-card-row editor-yard-look-row';choices.setAttribute('role','group');choices.setAttribute('aria-label','Island or Table');root.insertBefore(choices,error);
    const formFields={island:['elements','faces','seating','ends','back','style','materials'],table:['length_in','width_in','height_in','legs','materials']};
    for(const form of ['island','table']){
      const b=button(choices,form==='table'?'Table':'Island',()=>{
        let cache;
        return change(()=>{
          const cur=latest(),active=cur.form??'island';if(active===form)return {form};
          const key=JSON.stringify([buildingId,id]),saved=runForms.get(key)||{};
          cache={key,saved:{...saved,[active]:Object.fromEntries(formFields[active].filter(k=>k in cur).map(k=>[k,structuredClone(cur[k])]))}};
          return {form,...(saved[form]||{})};
        },()=>{if(cache)runForms.set(cache.key,cache.saved);});
      });b.setAttribute('aria-pressed',String((table?'table':'island')===form));
    }
  }
  if(tub){
    const size=section('Size'),e=p.elements[0];
    const elementChange=(key,value)=>change(()=>{const element={...latest().elements[0],[key]:value};if(element.filler==='none')delete element.faucet_model;return {elements:[element]};});
    field(size,'Width (in)',e.width_in,value=>elementChange('width_in',value),null,[54,72]);
    field(size,'Shape',e.variant,value=>elementChange('variant',value),[['oval','Oval'],['slipper','Slipper']]);
    field(size,'Filler',e.filler,value=>elementChange('filler',value),[['left','Left'],['right','Right'],['back','Back'],['none','None']]);
    field(size,'Rotation (degrees)',p.rotation,value=>change({rotation:(value%360+360)%360}),null,[-36000,36000]);
    const models=section('Models');
    for(const [key,modelLabel] of [['model','Tub model'],...(e.filler==='none'?[]:[['faucet_model','Filler model']])])drawOpeningModelSlot(models,{...record,piece:{model:e[key]}},{...options,report:fail,showParts:false,expectedKind:key==='model'?'freestanding_tub':'faucet',generatedLabel:'None (built-in)',modelLabel,
      acceptModel:entry=>!!entry.kind&&!['material','door','window','mix'].includes(entry.kind),
      rejectedModelReason:entry=>`Pick a 3D model in the Library (${entry.name||entry.id})`,
      assign:async model=>{if(await elementChange(key,model)===false)throw Object.assign(new Error(error.textContent),{shown:true});}});
  }
  if(table){
    const size=section('Size');
    for(const [key,label] of [['length_in','Length (in)'],['width_in','Width (in)'],['height_in','Height (in)']])field(size,label,p[key],value=>change({[key]:value}),null,TABLE_RANGES[key]);
    const heights=document.createElement('div');heights.className='editor-material-actions editor-card-row editor-yard-look-row';heights.setAttribute('role','group');heights.setAttribute('aria-label','Height presets');size.append(heights);
    for(const [text,height] of [['Table 30',30],['Counter 36',36],['Bar 42',42]]){const b=button(heights,text,()=>change({height_in:height}));b.setAttribute('aria-pressed',String(p.height_in===height));}
    field(size,'Legs',p.legs,value=>change({legs:value}),[['corner','Corners'],['inset','Inset']]);
    field(size,'Rotation (degrees)',p.rotation,value=>change({rotation:(value%360+360)%360}),null,[-36000,36000]);
  }
  if(bath){
    const size=section('Size');
    for(const [key,label] of [['counter_in','Counter height (in)'],['depth_in','Depth (in)']])field(size,label,p[key],value=>change({[key]:value}),null,BATH_RANGES[key]);
    for(const [key,label] of [['bottom_in','Uppers bottom (in)'],['top_in','Uppers top (in)']])field(size,label,p.uppers[key],value=>change(()=>({uppers:{...parsed().uppers,[key]:value}})),null,BATH_UPPERS[key]);
  }
  if(built){
    const layout=section('Layout');
    field(layout,'Fill space',!!p.fill,value=>change(()=>{
      if(value)return {fill:true};
      const cur=latest(),s=runSpan(building(),cur),curParsed=kitchenRun(cur);
      const elements=structuredClone(cur.elements);
      elements.forEach((el,i)=>{
        if('width_in' in el)return;
        const pe=curParsed.elements[i],sp=elementSpec(curParsed,pe);
        const minW=pe.type==='laundry'?laundryMinimumIn(pe):sp.width_in[0];
        const w=s?.widths_in?.[i]-elementFootprintIn(curParsed,{...pe,width_in:0});
        if(Number.isFinite(w))el.width_in=Math.max(minW,Math.min(pe.type==='laundry'&&pe.variant==='single'?36:sp.width_in[1],Math.floor(w*2)/2));
      });
      const nextParsed=kitchenRun({...cur,fill:false,elements});
      const widthFt=nextParsed.elements.reduce((n,el)=>n+elementFootprintIn(nextParsed,el),0)/12;
      const at=fillOffAt(building(),cur,widthFt);
      return {fill:false,at,elements};
    }));
    const topInfo=runTop(record.building,record.piece),customTop=typeof record.piece.top==='object'&&record.piece.top!==null;
    field(layout,'Top',customTop?'custom':'ceiling',value=>change(()=>({top:value==='ceiling'?'ceiling':{height_in:Math.max(48,Math.min(144,Math.round(topInfo?.top_in||84)))}})),[['ceiling','Ceiling'],['custom','Fixed height']]);
    if(customTop)field(layout,'Top height (in)',record.piece.top.height_in,value=>change(()=>({top:{height_in:value}})),null,[48,144]);
    else if(topInfo?.vaulted){const note=document.createElement('p');note.className='editor-yard-look-note';note.dataset.runVaulted='';note.textContent='Top follows the roof here';layout.append(note);}
  }
  if(island&&!table){
    const layout=section('Island layout');
    field(layout,'Faces',p.faces,value=>change({faces:value}),[['front','One side'],['both','Both sides']]);
    if(p.faces==='both'){
      const back=section('Back side');
      field(back,'Back depth (in)',p.back.depth_in,value=>change(()=>({back:{...latest().back,depth_in:value}})),null,[9,24]);
      field(back,'Back layout',p.back.elements?'custom':'even',value=>change(()=>{
        const next={...latest().back};
        if(value==='custom'){
          const width=islandBackSpan(parsed()).width,n=Math.ceil(width/36-1e-6),bay=Math.round(width/n*8)/8;
          next.elements=Array.from({length:n},(_,i)=>({type:'base',width_in:i===n-1?width-bay*(n-1):bay}));
        }else delete next.elements;
        return {back:next};
      }),[['even','Even doors'],['custom','Set my own']]);
      const editBack=(index,edit)=>change(()=>{
        const next=structuredClone(latest().back);edit(next.elements[index],next.elements);return {back:next};
      });
      for(const [index,e] of (p.back.elements||[]).entries()){
        const row=document.createElement('section');row.dataset.runBackElement=String(index);back.append(row);
        const label=part=>`Back element ${index+1} ${part}`,spec=elementSpec(p,e);
        field(row,label('type'),e.type,type=>editBack(index,element=>{
          const next=elementSpec(p,{type});element.type=type;element.width_in=next.width_in[2];delete element.variant;
        }),[['base','Base cabinet'],['shelves','Shelves'],['filler','Filler']]);
        if(spec.variants.length)field(row,label('variant'),e.variant,value=>editBack(index,element=>{element.variant=value;}),spec.variants.map(v=>[v,(bath?({floating:'Floating',counter:'Counter',floor:'Floor',wall_hung:'Wall-hung',alcove:'Alcove',drop_in:'Drop-in',walk_in:'Walk-in'}[v]||labels[v]):variantLabel(v))]));
        field(row,label('width (in)'),e.width_in,value=>editBack(index,element=>{element.width_in=value;}),null,spec.width_in);
        const move=to=>editBack(index,(_e,list)=>{const [e]=list.splice(index,1);list.splice(to,0,e);});
        button(row,'Move left',()=>move(index-1),index===0);button(row,'Move right',()=>move(index+1),index===p.back.elements.length-1);
        button(row,'Remove',()=>editBack(index,(_e,list)=>list.splice(index,1)),p.back.elements.length===1);
      }
      if(p.back.elements)button(back,'Add back element',()=>change(()=>({back:{...latest().back,elements:[...latest().back.elements,{type:'base',width_in:18}]}})));
    }
    const seating=section('Seating');
    const seatingSide=field(seating,'Seating side',p.seating.side,value=>change(()=>({seating:{...parsed().seating,side:value}})),[['back','Back'],['left','Left'],['right','Right'],['none','None']]);
    for(const side of ['left','right'])if(['cabinet','shelves'].includes(p.ends[side])){
      [...seatingSide.children].find(o=>o.value===side).disabled=true;
      const reason=document.createElement('small');reason.textContent=`Choose legs, a panel or nothing on the ${side} end for seating there.`;seating.append(reason);
    }
    const overhang=field(seating,'Seating overhang (in)',p.seating.overhang_in,value=>change(()=>({seating:{...parsed().seating,overhang_in:value}})),null,[6,24]);
    if(p.seating.side==='none'){
      disabledControls.add(overhang);
      const reason=document.createElement('small');reason.textContent='Choose a seating side to set its overhang.';seating.append(reason);
    }
    const ends=section('Ends');
    const endHelp=document.createElement('p');endHelp.className='editor-yard-look-note';endHelp.textContent='End cabinets and shelves fill the island end behind the front run; rear cabinets fit between the two end cabinets.';ends.append(endHelp);
    for(const key of ['left','right']){
      const end=field(ends,key==='left'?'Left end':'Right end',p.ends[key],value=>change(()=>({ends:{...parsed().ends,[key]:value}})),[['panel','Panel'],['full_panel','Full panel'],['waterfall','Waterfall'],['legs','Legs'],['cabinet','Cabinet'],['shelves','Shelves'],['none','None']]);
      if(p.seating.side===key){
        for(const kind of ['cabinet','shelves'])[...end.children].find(o=>o.value===kind).disabled=true;
        const reason=document.createElement('small');reason.textContent=`Choose another seating side to use a cabinet or shelves on the ${key}.`;ends.append(reason);
      }
    }
    if(['left','right'].some(k=>['cabinet','shelves'].includes(p.ends[k])))field(ends,'End depth (in)',p.ends.depth_in,value=>change(()=>({ends:{...parsed().ends,depth_in:value}})),null,[9,18]);
    field(layout,'Rotation (degrees)',p.rotation,value=>change({rotation:(value%360+360)%360}),null,[-36000,36000]);
  }else if(!tub&&!bath&&!built&&!table){
    const extension=section('Counter');
    field(extension,'Counter extension',p.extension?.end||'none',value=>change(()=>({extension:value==='none'?null:{end:value,length_in:parsed().extension?.length_in??36}})),[['none','None'],['start','Start'],['end','End']]);
    if(p.extension)field(extension,'Extension length (in)',p.extension.length_in,value=>change(()=>({extension:{...parsed().extension,length_in:value}})),null,[12,72]);
  }
  let elements=null;
  if(!table&&!tub){
  elements=section('Elements');const span=built&&p.fill?runSpan(record.building,record.piece):null;
  const editElement=(index,edit)=>change(async()=>{
    const original=latest(),elements=structuredClone(original.elements),edited=elements[index],lights=edited.upper?.lights;
    edit(edited,elements);
    const at=elements.indexOf(edited);
    let lightDeletes;
    if(bath&&lights&&(at<0||kitchenRun({...original,elements}).elements[at]?.upper.type!=='mirror')){
      const choice=await window.promptChoice('Keep its lights?','The mirror can leave its lights in place.',[{value:'keep',label:'Keep'},{value:'delete',label:'Delete'}]);
      if(!choice)return false;
      if(choice==='delete')lightDeletes=mirrorLightDeletes(getPlan(),[{kind:'bath',elements:[original.elements[index]]}]);
      if(edited.upper)delete edited.upper.lights;
    }
    for(const [i,el] of elements.entries()){
      if(bath||built||island||el.type!=='pantry'||i!==0&&i!==elements.length-1)delete el.faces;
      if(el.upper?.hutch&&(bath||built||island||el.type!=='base'||!['cabinet','glass','stacked'].includes(el.upper.type)))delete el.upper.hutch;
    }
    const element=elements[index];
    if(!bath&&!built&&!island&&element?.upper?.type==='niche'&&(element.width_in??typeMap[element.type].width_in[2])<24)element.upper={type:'none'};
    return {elements,lightDeletes};
  });
  for(const [index,e] of p.elements.entries()){
    const row=document.createElement('section');row.dataset.runElement=String(index);row.setAttribute('aria-label',`Element ${index+1}`);elements.append(row);
    const spec=elementSpec(p,e),label=part=>`Element ${index+1} ${part}`;
    field(row,label('type'),e.type,type=>editElement(index,(element)=>{
      const next=typeMap[type];element.type=type;delete element.faces;if(element.upper)delete element.upper.hutch;
      if(type==='filler'&&!bath&&!built&&!island)delete element.upper;
      if(built&&latest().fill){if('width_in' in element)element.width_in=next.width_in[2];}
      else element.width_in=next.width_in[2];
      if(!next.variants.includes(element.variant))delete element.variant;
      if(island||!next.uppers.includes(element.upper?.type))delete element.upper;
      if(STACKED_TALL_TYPES.includes(type)&&element.upper?.glass==='lower'){if(parsed().style.door==='glass')element.upper.glass='solid';else delete element.upper.glass;}
      if(type==='hook_rail')delete element.depth_in;
      delete element.model;delete element.sinks;
      if(bath){delete element.depth_in;delete element.shower;delete element.glass_side;delete element.tile_top;delete element.frame;delete element.trim;delete element.front;delete element.bench;delete element.fixtures;const lights=element.upper?.lights;delete element.upper;if(lights&&next.uppers.includes('mirror'))element.upper={type:'mirror',lights};}
      delete element.style;delete element.faucet_model;delete element.alcove;delete element.panels;
      if(['oven_tower','pantry','fridge','wine_column'].includes(type))delete element.backsplash;
    }),Object.keys(typeMap).map(t=>[t,bath?typeMap[t].name:labels[t]]));
    if(spec.variants.length)field(row,label('variant'),e.variant,value=>editElement(index,element=>{
      element.variant=value;
      if(bath){if(element.type==='tub'&&value==='drop_in'){delete element.shower;delete element.tile_top;delete element.frame;delete element.trim;}if(element.type==='shower'&&value==='alcove'){delete element.glass_side;delete element.front;}}
      if(element.type==='wine_column'&&value==='double'&&(element.width_in??24)<36)element.width_in=36;
      if(element.type==='fridge'&&value==='panel'){delete element.alcove;delete element.panels;}
      if(built&&element.type==='laundry'){
        if(value==='stacked')element.upper={type:'none'};
        else if(value==='single'&&((element.width_in??60)<24||(element.width_in??60)>36))element.width_in=27;
        else if(value==='side_by_side'&&'width_in' in element&&element.width_in<54)element.width_in=54;
      }
    }),spec.variants.map(v=>[v,(built&&e.type==='laundry'&&v==='single'?'Single unit':bath?({floating:'Floating',counter:'Counter',floor:'Floor',wall_hung:'Wall-hung',alcove:'Alcove',drop_in:'Drop-in',walk_in:'Walk-in'}[v]||labels[v]):variantLabel(v))]));
    if(takesPanels(e))field(row,label('side panels'),e.panels,value=>editElement(index,element=>{if(value==='both')delete element.panels;else element.panels=value;}),[['both','Both'],['left','Left'],['right','Right'],['none','None']]);
    const isAuto=built&&p.fill&&!('width_in' in record.piece.elements[index]);
    const sharedWidth=span?span.widths_in[index]-elementFootprintIn(p,{...e,width_in:0}):e.width_in;
    const minW=e.type==='wine_column'&&e.variant==='double'?36:built&&e.type==='laundry'?laundryMinimumIn(e):spec.width_in[0];
    field(row,label('width (in)'),isAuto?'':e.width_in,value=>editElement(index,element=>{
      if(value===null)delete element.width_in;else element.width_in=value;
    }),null,[minW,built&&e.type==='laundry'&&e.variant==='single'?36:spec.width_in[1]],built&&p.fill?{allowEmpty:true,placeholder:isAuto?`Auto (${fmtIn(sharedWidth)} in)`:'Auto'}:{});
    if(takesPanels(e)&&e.panels!=='none'){const note=document.createElement('small');note.textContent=`${fmtIn((isAuto?sharedWidth:e.width_in)+elementFootprintIn(p,{...e,width_in:0}))} in with panels`;row.append(note);}
    if(!bath&&!built)field(row,label('pull-forward (in)'),record.piece.elements[index].forward_in??'',value=>editElement(index,element=>{if(value===null||value===0)delete element.forward_in;else element.forward_in=value;}),null,[0,3],{allowEmpty:true,placeholder:'0'});
    if(!bath&&!built&&!island&&e.type==='pantry'&&(index===0||index===p.elements.length-1))field(row,label('faces'),e.faces??'front',value=>editElement(index,element=>{if(value==='end')element.faces='end';else delete element.faces;}),[['front','Front'],['end','End']]);
    if(e.type==='fridge'&&e.variant!=='panel')field(row,label('alcove'),!!e.alcove,value=>editElement(index,element=>{if(value){element.alcove=true;delete element.upper;}else delete element.alcove;}));
    if(!island&&spec.uppers.length>1&&!e.alcove){
      const upper=field(row,label('upper'),e.upper.type,value=>editElement(index,element=>{element.upper={type:value};}),spec.uppers.map(v=>[v,!built&&v==='stacked'?'Stacked to ceiling':({mirror:'Mirror',medicine:'Medicine cabinet'}[v]||labels[v])]));
      if(!bath&&!built&&e.width_in<24&&spec.uppers.includes('niche')){
        [...upper.children].find(o=>o.value==='niche').disabled=true;
        const reason=document.createElement('small');reason.textContent='A niche needs an upper at least 24 in wide.';row.append(reason);
      }
    }
    if(!bath&&!built&&!island&&e.type==='base'&&['cabinet','glass','stacked'].includes(e.upper.type))field(row,label('hutch'),e.upper.hutch?'on':'off',value=>editElement(index,element=>{element.upper={...element.upper,type:e.upper.type};if(value==='on')element.upper.hutch=true;else delete element.upper.hutch;}),[['off','Off'],['on','On']]);
    if(!bath&&!built&&!island&&!['oven_tower','pantry','fridge','wine_column'].includes(e.type))field(row,label('backsplash'),e.backsplash??'uppers',value=>editElement(index,element=>{
      if(value==='full')element.backsplash=value;else delete element.backsplash;
    }),[['uppers','Run setting'],['full','Full height']]);
    if(e.type==='sink')field(row,label('sink style'),e.style??'undermount',value=>editElement(index,element=>{
      if(value==='undermount')delete element.style;else element.style=value;
    }),[['undermount','Undermount'],['apron','Apron front'],['drop_in','Drop-in']]);
    if(e.upper.type==='stacked')field(row,label('doors'),e.upper.glass??(p.style.door==='glass'?'both':'solid'),value=>editElement(index,element=>{
      element.upper={type:'stacked',...element.upper};if(value==='solid'&&parsed().style.door!=='glass')delete element.upper.glass;else element.upper.glass=value;
    }),[['solid','Solid'],...(STACKED_TALL_TYPES.includes(e.type)?[]:[['lower','Glass lower']]),['top','Glass top'],['both','Glass both']]);
    if(e.upper.type==='microwave')field(row,label('microwave height (in)'),e.upper.height_in??17,value=>editElement(index,element=>{
      element.upper={...element.upper,height_in:value};
    }),null,[14,20]);
    if(built){
      if(e.type!=='hook_rail')field(row,label('Depth (in)'),record.piece.elements[index].depth_in??'',value=>editElement(index,element=>{if(value===null)delete element.depth_in;else element.depth_in=value;}),null,[6,36],{allowEmpty:true,placeholder:String(elementDepthIn(p,e))});
      if(!['none','hooks'].includes(e.upper.type))field(row,label('Upper depth (in)'),record.piece.elements[index].upper?.depth_in??'',value=>editElement(index,element=>{element.upper={type:e.upper.type,...element.upper};if(value===null)delete element.upper.depth_in;else element.upper.depth_in=value;}),null,[6,24],{allowEmpty:true,placeholder:String(e.upper.type==='lockers'?15:12)});
    }
    if(bath){
      if(['tub','shower'].includes(e.type))field(row,label('Depth (in)'),e.depth_in,value=>editElement(index,element=>{element.depth_in=value;}),null,e.type==='tub'?[30,32]:[32,60]);
      if(e.type==='tub'&&e.variant!=='drop_in')field(row,label('Shower'),e.shower,value=>editElement(index,element=>{element.shower=value;if(value!=='glass'){delete element.tile_top;delete element.frame;delete element.trim;}}),[['none','None'],['head','Head'],['glass','Head and glass']]);
      if(e.type==='shower'||e.type==='tub'&&e.shower==='glass'){
        field(row,label('Tile top'),e.tile_top??'ceiling',value=>editElement(index,element=>{if(value==='ceiling')delete element.tile_top;else element.tile_top=value;}),[['ceiling','Ceiling'],['glass','Glass top']]);
        field(row,label('Frame'),e.frame??'none',value=>editElement(index,element=>{if(value==='none')delete element.frame;else element.frame=value;}),[['none','Frameless'],['semi','Semi-frameless'],['framed','Framed']]);
        field(row,label('Tile trim'),e.trim??'bullnose',value=>editElement(index,element=>{if(value==='bullnose')delete element.trim;else element.trim=value;}),[['bullnose','Bullnose'],['metal','Metal'],['none','None']]);
      }
      if(e.type==='shower'&&e.variant==='walk_in')field(row,label('Front'),e.front??'panel',value=>editElement(index,element=>{if(value==='panel')delete element.front;else element.front=value;}),[['panel','Panel'],['door','Door']]);
      if(e.type==='shower'&&e.variant==='walk_in')field(row,label('Glass side'),e.glass_side,value=>editElement(index,element=>{element.glass_side=value;}),[['left','Left'],['right','Right']]);
      if(e.type==='shower'){
        field(row,label('Bench'),e.bench?.wall??'none',value=>editElement(index,element=>{if(value==='none')delete element.bench;else element.bench={...element.bench,wall:value};}),[['none','None'],['back','Back'],['left','Left'],['right','Right']]);
        if(e.bench)for(const [key,name,lo,hi,defaultValue] of [['depth_in','Bench depth (in)',12,20,15],['height_in','Bench height (in)',16,20,18]])field(row,label(name),e.bench[key]??defaultValue,value=>editElement(index,element=>{element.bench={...element.bench};if(value===defaultValue)delete element.bench[key];else element.bench[key]=value;}),null,[lo,hi]);
      }
      if(['vanity','vessel_vanity'].includes(e.type))field(row,label('Sinks'),e.sinks,value=>editElement(index,element=>{
        element.sinks=Number(value);if(Number(value)===2&&(element.width_in??spec.width_in[2])<60)element.width_in=60;
      }),[['1','1'],['2','2']]);
      if(['mirror','medicine'].includes(e.upper.type)){
        const upper=(key,value)=>editElement(index,element=>{element.upper={type:e.upper.type,...element.upper,[key]:value};});
        if(e.upper.type==='mirror')field(row,label('Frame'),e.upper.frame,value=>upper('frame',value),[['frameless','Frameless'],['framed','Framed']]);
        else field(row,label('Mount'),e.upper.mount,value=>upper('mount',value),[['surface','Surface'],['recessed','Recessed']]);
        field(row,label('Width (in)'),e.upper.width_in,value=>upper('width_in',value),null,[12,Math.min(e.width_in,e.upper.type==='medicine'?36:72)]);
        field(row,label('Height (in)'),e.upper.height_in,value=>upper('height_in',value),null,e.upper.type==='medicine'?[20,36]:[18,48]);
      }
      if(e.upper.type==='mirror'){
        const lights=e.upper.lights,group=document.createElement('section');group.setAttribute('aria-label',label('Mirror lights'));row.append(group);
        const heading=document.createElement('p');heading.textContent='Add lights:';group.append(heading);
        let base=lights?.entity||defaultMirrorEntity(getPlan(),buildingId,frame()?.room?.id,frame()?.room?.name||frame()?.room?.id);
        let mode=lights?.entities?'each':'one';
        const inputs=[],entityFields=document.createElement('div');
        const saveLights=(action,style,override=null)=>Promise.resolve(queue(async()=>{
          if(!canEdit()||!latest())return false;
          error.textContent='';
          const values=override||{entity:mode==='each'&&lights?base:inputs[0].value.trim(),entities:mode==='each'?(lights?inputs.map(input=>input.value.trim()):[]):null};
          const operation=mirrorLightBatch(getPlan(),building(),latest(),index,action,{style,...values});
          if(operation.ops.length)await op(operation);onSaved?.();return true;
        })).catch(err=>{fail(err);return false;});
        const drawEntities=()=>{
          entityFields.replaceChildren();inputs.length=0;
          const houseEntities=bathroomLightEntities(getHaState?.(),frame()?.room,building());
          const values=mode==='each'&&lights?lights.ids.map((_,i)=>lightEntity(lights,i)):[base];
          for(const [i,value] of values.entries()){
            const name=mode==='each'&&lights?`Light ${i+1}`:'Light entity';
            const wrap=document.createElement('label');wrap.textContent=name;
            const input=document.createElement('input');input.type='text';input.setAttribute('aria-label',label(name));input.value=value;input.disabled=!canEdit();controls.push(input);inputs.push(input);wrap.append(input);
            let baseline=value;
            const commitEntity=()=>{
              if(!lights||!canEdit())return;
              const raw=input.value,previous=baseline;baseline=raw;input.setAttribute('aria-invalid','false');
              return saveLights('entities').then(saved=>{
                if(saved===false&&baseline===raw){baseline=previous;input.value=previous;input.setAttribute('aria-invalid','true');}
              });
            };
            input.addEventListener('change',commitEntity);entityFields.append(wrap);
            if(houseEntities.length){
              const pick=document.createElement('select');pick.setAttribute('aria-label',label(mode==='each'?`Light ${i+1} House light`:'House light'));pick.disabled=!canEdit();controls.push(pick);
              for(const [id,text] of [['','Type an entity id'],...houseEntities.map(id=>[id,id])]){const option=document.createElement('option');option.value=id;option.textContent=text;pick.append(option);}
              pick.value=houseEntities.includes(value)?value:'';
              pick.addEventListener('change',()=>{if(canEdit()&&pick.value){
                input.value=pick.value;
                Promise.resolve(commitEntity()).then(()=>{pick.value=houseEntities.includes(input.value)?input.value:'';});
              }});entityFields.append(pick);
            }
          }
        };
        field(group,label('Switch'),mode,value=>{
          if(!lights&&inputs[0])base=inputs[0].value.trim();
          const previous=mode;
          mode=value;
          if(lights)return saveLights('entities',null,{entity:lights.entity,entities:mode==='each'?[]:null}).then(saved=>{if(saved===false)mode=previous;return saved;});
          else drawEntities();
        },[['one','One switch'],['each','Each light']]);
        group.append(entityFields);drawEntities();
        for(const issue of runFit(building(),latest(),null,{plan:getPlan()}).filter(i=>i.element===index&&i.kind==='switch_share')){
          const note=document.createElement('p');note.className='editor-yard-look-note';note.textContent=issue.message;group.append(note);
        }
        for(const [style,text] of [['sconces','Sconces'],['bar','Bar'],['pendants','Pendants']])button(group,text,()=>saveLights('add',style));
        if(lights){
          drawOpeningModelSlot(group,{...record,piece:{model:lights.model}},{...options,report:fail,showParts:false,expectedKind:'lamp',
            generatedLabel:'Built-in fixture',modelLabel:'Fixture model',subject:'mirror fixture',
            acceptModel:entry=>!lampModelError(entry,lights.style),
            rejectedModelReason:entry=>lampModelError(entry,lights.style),
            assign:model=>queue(async()=>{
              if(!canEdit()||!latest())return;
              if(model)await modelRecord(model);
              await op(mirrorLightBatch(getPlan(),building(),latest(),index,'model',{model}));onSaved?.();
            })});
          const note=document.createElement('p');note.className='editor-yard-look-note';note.textContent='Lights follow the mirror. Re-place lights resets them.';group.append(note);
          button(group,'Re-place lights',()=>saveLights('replace'));button(group,'Remove lights',()=>saveLights('remove'));
        }
      }
    }
    const modelSlot=(modelLabel,value,save,subject=null,parent=row)=>drawOpeningModelSlot(parent,{...record,piece:{model:value}},{...options,report:fail,showParts:false,expectedKind:e.type,generatedLabel:'None (built-in)',modelLabel,subject,
      acceptModel:entry=>!!entry.kind&&!['material','door','window','mix'].includes(entry.kind),
      rejectedModelReason:entry=>`Pick a 3D model in the Library (${entry.name||entry.id} ${entry.kind?`is ${/^[aeiou]/i.test(entry.kind)?'an':'a'} ${entry.kind}`:'is not a 3D model'})`,
      assign:async model=>{if(await editElement(index,element=>save(element,model))===false)throw Object.assign(new Error(error.textContent),{shown:true});}});
    if(spec.model&&!(e.type==='shower'&&e.fixtures))modelSlot(bath?({toilet:'Toilet model',tub:'Tub model',shower:'Shower head model'}[e.type]||'Basin model'):'Model',e.model,(element,model)=>{if(model)element.model=model;else delete element.model;});
    if(bath&&e.type==='shower'){
      const group=document.createElement('section');group.setAttribute('aria-label',label('Fixtures'));row.append(group);
      const kinds=[['head','Head'],['rain','Rain'],['handheld','Handheld'],['valve','Valve'],['body_spray','Body spray']];
      let addKind='head';field(group,label('Add fixture kind'),addKind,value=>{addKind=value;},kinds);
      button(group,'Add fixture',()=>editElement(index,element=>{
        element.fixtures??=[];
        element.fixtures.push({kind:addKind,wall:addKind==='rain'?'ceiling':'back'});
      }),(e.fixtures?.length??0)>=6);
      for(const [i,v] of (e.fixtures||[]).entries()){
        const item=document.createElement('section');item.setAttribute('aria-label',label(`Fixture ${i+1}`));group.append(item);
        const edit=fn=>editElement(index,element=>{fn(element.fixtures[i]);});
        field(item,label(`Fixture ${i+1} Wall`),v.wall,value=>edit(fixture=>{fixture.wall=value;}),v.kind==='rain'?[['ceiling','Ceiling']]:[['back','Back'],['left','Left'],['right','Right']]);
        const name=document.createElement('p');name.textContent=kinds.find(k=>k[0]===v.kind)?.[1]||v.kind;item.prepend(name);
        field(item,label(`Fixture ${i+1} Position (in)`),v.at_in??'',value=>edit(fixture=>{if(value===null)delete fixture.at_in;else fixture.at_in=value;}),null,[0,Number.MAX_VALUE],{allowEmpty:true,placeholder:'Centre'});
        modelSlot(`Fixture ${i+1} model`,v.model,(element,model)=>{if(model)element.fixtures[i].model=model;else delete element.fixtures[i].model;},null,item);
        button(item,'Remove fixture',()=>editElement(index,element=>{element.fixtures.splice(i,1);}));
      }
    }
    if(e.type==='sink'||bath&&['vanity','vessel_vanity','tub'].includes(e.type))modelSlot(e.type==='tub'?'Spout model':'Faucet model',e.faucet_model,(element,model)=>{if(model)element.faucet_model=model;else delete element.faucet_model;},'faucet');
    if(bath&&['mirror','medicine'].includes(e.upper.type))modelSlot(e.upper.type==='medicine'?'Medicine cabinet model':'Mirror model',e.upper.model,(element,model)=>{element.upper={type:'mirror',...element.upper};if(model)element.upper.model=model;else delete element.upper.model;},'mirror');
    const fixtureLabel={hood:'Hood',chimney_hood:'Chimney hood',microwave:'Microwave'}[e.upper.type];
    if(fixtureLabel)modelSlot(`${fixtureLabel} model`,e.upper.model,(element,model)=>{
      element.upper={type:e.upper.type,...element.upper};if(model)element.upper.model=model;else delete element.upper.model;
    },fixtureLabel.toLowerCase());
    const move=to=>editElement(index,(_element,elements)=>{const [value]=elements.splice(index,1);elements.splice(to,0,value);});
    button(row,'Move left',()=>move(index-1),index===0);button(row,'Move right',()=>move(index+1),index===p.elements.length-1);
    button(row,'Remove',()=>editElement(index,(_element,elements)=>elements.splice(index,1)),p.elements.length===1);
  }
  button(elements,'Add element',()=>change(()=>({elements:[...structuredClone(latest().elements),bath?{type:'vanity'}:built?(latest().fill?{type:'cabinet'}:{type:'cabinet',width_in:24}):{type:'base',width_in:18}]})));
  const style=section('Style');
  for(const [key,label,choices] of [['door','Door',[['shaker','Shaker'],['slab','Slab'],['raised','Raised panel'],['glass','Glass']]],['hardware','Hardware',[['bar','Bar pull'],['knob','Knob'],['cup','Cup pull'],['none','None']]],['toe_kick','Toe kick'],...(!bath?[['crown','Crown']]:[]),...(built?[['face_frame','Face frame']]:[])])
    field(style,label,p.style[key],value=>change(()=>({style:{...parsed().style,[key]:value}})),choices);
  if(!bath&&!built&&!island){
    field(style,'Backsplash',p.backsplash,value=>change(()=>({backsplash:value})),[['uppers','To uppers'],['full','Full height']]);
    const uppers=section('Uppers');
    for(const [key,label] of [['bottom_in','Bottom height (in)'],['height_in','Height (in)']])field(uppers,label,p.uppers[key],value=>change(()=>({uppers:{...parsed().uppers,[key]:value}})),null,UPPERS[key]);
    const corners=runCorners(record.building).filter(c=>c.owner===id);
    if(corners.length){const s=section('Corner');for(const pair of corners){
      const other=record.building.runs.find(r=>r.id===pair.other),elemW=fr=>fr.elements.reduce((n,s)=>n+s.hi_ft-s.lo_ft,0),allowed=Math.min(elemW(runFrame(record.building,record.piece)),elemW(runFrame(record.building,other)))>=3-1e-6;
      const input=field(s,pair.owner_end==='start'?'Left corner':'Right corner',pair.style,value=>change(()=>({corners:{...parsed().corners,[pair.owner_end]:value}})),[['blind','Blind'],['lazy_susan','Lazy susan']]);
      if(!canOwnCorner(p.elements[pair.owner_end==='start'?0:p.elements.length-1])){disabledControls.add(input);const reason=document.createElement('small');reason.textContent='The end cabinet must be a base 36 in or wider.';s.append(reason);}
      if(!allowed){[...input.children].find(o=>o.value==='lazy_susan').disabled=true;const reason=document.createElement('small');reason.textContent='Lazy susan needs both arms 36 in or longer.';s.append(reason);}
    }}
  }
  }
  const materials=section('Materials'),roles={fixture:'counter',mirror:'stainless',pan:'shower_tile',frame:'stainless',base:'cabinet',box:'cabinet',doors:'cabinet',hood:'cabinet',counter:'counter',backsplash:'shower_tile',tile:'shower_tile',top:table?'counter':'cabinet',back:'cabinet',seat:'stair_tread',hardware:'stainless',appliance:'stainless',sink:'stainless'};
  const bathSlots=bath?BATH_SLOTS.filter(key=>key==='pan'?p.elements.some(e=>e.type==='shower'):key==='frame'?p.elements.some(e=>e.type==='shower'||e.type==='tub'&&e.shower==='glass'):true):[];
  for(const key of (tub?['fixture','hardware']:bath?bathSlots:table?TABLE_SLOTS:island?ISLAND_SLOTS:built?BUILT_IN_SLOTS:SLOTS))materials.append(materialSlot({library,ownSlot,label:key==='pan'?'Shower floor':key==='hood'?'Hood and shelves':key[0].toUpperCase()+key.slice(1),value:p.materials[key]||null,defaultLabel:key==='pan'?'Same as tile':key==='frame'?'Matte black':key==='hood'?'Same as box':'Built-in',kit:getKit(),readOnly:()=>!canEdit(),report:fail,
    resolve:ref=>{
      const q=parsed(),inheritedSink=key==='sink'&&!ref;
      if((bath||tub)&&!ref&&['fixture','mirror'].includes(key)){
        const name=key==='fixture'?'Vitreous china':'Mirror',color=key==='fixture'?'#f7f7f5':'#fafbfc';
        return {ref:{color},current:{name,color,thumb:null},inherited:true,text:`House default: ${name}`};
      }
      if(bath&&!ref&&key==='frame')return {ref:{color:'#17191b'},current:{name:'Matte black',color:'#17191b',thumb:null},inherited:true,text:'House default: Matte black'};
      const sinks=inheritedSink?(q?.elements||[]).filter(e=>e.type==='sink'):[],allApron=sinks.length>0&&sinks.every(e=>e.style==='apron');
      if(inheritedSink&&allApron)return {ref:{color:'#f2f3f5'},current:{name:'Ceramic',color:'#f2f3f5',thumb:null},inherited:true,text:'House default: Ceramic'};
      const fallback=key==='pan'?q?.materials.tile:key==='hood'?q?.materials.box:inheritedSink?q?.materials.appliance:null;
      const description=surfaceDescription(getPlan(),{ref:ref??fallback,role:roles[key],building:building(),level:frame()?.level},getKit());
      if(key==='pan'&&!ref)return {...description,inherited:true,text:`Same as tile: ${description.current.name}`};
      if(inheritedSink){
        const name=sinks.some(e=>e.style==='apron')?'Ceramic (apron) / appliance finish':'Appliance finish';
        return {...description,current:{...description.current,name},inherited:true,text:`House default: ${name}`};
      }
      return description;
    },
    materialOperation:ref=>operation({materials:{...latest()?.materials,[key]:ref}}),
    onChange:async ref=>{if(await change(()=>({materials:{...latest()?.materials,[key]:ref}}))===false)throw Object.assign(new Error(error.textContent),{shown:true});}
  }));
  const fit=section('Fit');fit.dataset.runFit='';
  if(island&&elements)root.insertBefore(fit,elements);
  if(island||tub){const note=document.createElement('p');note.className='editor-yard-look-note';note.textContent=tub?'The tub shows red while it runs outside the room or overlaps something.':table?'The table shows red while it runs outside the room or overlaps something.':'The island shows red while it runs outside the room or overlaps something.';fit.append(note);}
  const cost=document.createElement('p');cost.className='editor-yard-look-note';cost.dataset.runCost='';root.append(cost);
  const messages=document.createElement('div');fit.append(messages);
  const refresh=(preview=null)=>{
    const stats=kitchenStats?.(buildingId,id);cost.hidden=!stats;
    cost.textContent=stats?`${stats.triangles.toLocaleString()} triangles (${stats.tier}) \u00b7 ${stats.draws} ${stats.draws===1?'draw':'draws'} for all kitchens, islands and built-ins${bath||tub?' and bathrooms':''} in the house`:'';
    const b=preview?.buildings?.find(b=>b.id===buildingId)||building(),r=b?.runs?.find(r=>r.id===id);
    messages.replaceChildren();if(!r)return;
    const issues=((preview&&liveRunFit?.(b,r))??runFit(b,r,null,{plan:preview||getPlan()})).filter(i=>i.kind!=='switch_share'),pr=kitchenRun(r);
    const hints=!tub&&!bath&&!built&&!island&&pr.uppers.bottom_in<SIZES.counter_top_in?['Uppers start below the counter top.']:[];
    if(island&&pr.faces==='both'&&pr.seating.side==='back'&&pr.seating.overhang_in<12)hints.push('Under 12 in of knee room.');
    for(const message of [...hints.map(text=>({text})),...runModelFitMessages(b,r,getKit()).map(text=>({text,warning:true})),...issues.map(i=>({text:i.message,danger:!['walkway','clearance'].includes(i.kind),warning:['walkway','clearance'].includes(i.kind)})),...(!issues.length?[{text:island||tub?'Fits the room.':'Fits the wall.'}]:[]),...(!island&&!tub?runUpperMessages(b,r).map(text=>({text})):[])]){
      const line=document.createElement('p');line.textContent=message.text;if(message.danger){line.dataset.danger='';line.style.color=twinDanger;}else if(message.warning){line.dataset.warning='';line.style.color=twinAttention;}messages.append(line);
    }
    controls.forEach(input=>{input.disabled=disabledControls.has(input)||!canEdit();});
    root.querySelectorAll('[data-run-disabled]').forEach(b=>{b.disabled=b.dataset.runDisabled==='true'||!canEdit();});
  };
  refresh();ownSlot?.({refresh,previewRun:refresh,dispose(){root.remove();}});
}
