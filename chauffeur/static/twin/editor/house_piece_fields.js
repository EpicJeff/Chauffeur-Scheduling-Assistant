import { materialName, describeMaterial } from './material_catalog.js';
import { defaultGambrel, lowerCladding } from '../house_pieces.js';
import { schema } from '../objects.js';
import { createSlotRow } from './slot_row.js';
import { transomPatch, wideCentre, centreWidths } from './window_package_patch.js';

export function housePieceFields(record, add, set) {
  const {piece:p, kind, building:b}=record;
  const number=(key,label,value,save,min,max)=>add('house.'+key,label,value,save,{parse:input=>{
    const n=Number(input);if(!String(input).trim()||!Number.isFinite(n)||n<min||n>max)throw new Error(`Choose a number from ${min} to ${max}.`);return n;
  },step:'any',min,max});
  if(kind==='roof' && p.kind==='gable' && p.rect) {
    add('house.gambrel','Gambrel',!!p.gambrel,on=>set('gambrel',on?defaultGambrel(p):null),{type:'checkbox'});
    if(p.gambrel) {
      number('break_ft','Break height (ft)',p.gambrel.break_ft,v=>set('gambrel',{...p.gambrel,break_ft:v}),1,12);
      number('lower_pitch','Lower pitch (/12)',p.gambrel.lower_pitch,v=>set('gambrel',{...p.gambrel,lower_pitch:v}),8,30);
    }
  }
  if(kind==='opening' && p.kind==='window') {
    const panels=p.panels||1, mid=Math.floor(panels/2), wide=wideCentre(p);
    if(panels>=3 && panels%2) {
      const layout=p.unit_widths?(wide?'wide':'custom'):'equal';
      add('house.layout','Layout',layout,v=>{
        if(v==='custom')return [];
        return set(v==='equal'?{unit_widths:null,unit_types:null}:
          {unit_widths:centreWidths(p,Math.max(1,Math.min(p.width/panels*1.5,p.width-(panels-1))))});
      },{type:'select',disabledChoices:['custom'],choices:[['equal','Equal'],['wide','Wide centre'],...(layout==='custom'?[['custom','Custom']]:[])]});
      if(wide) {
        add('house.centre_width','Centre width (ft)',p.unit_widths[mid],v=>set({unit_widths:centreWidths(p,v)}),
          {type:'number',step:'any',min:1,max:p.width-(panels-1),parse:input=>{
            const v=String(input).trim()?Number(input):NaN;centreWidths(p,v);return v;
          }});
        const types=schema()?.opening?.window_type;
        add('house.centre_type','Centre type',p.unit_types?.[mid]||'',v=>set({unit_types:
          v ? Array.from({length:panels},(_,i)=>i===mid?v:null) : null}),
          {type:'select',choices:[['','Same as window'],...(types?.choices||[]).map(v=>[v,types.labels[v]])]});
      }
    }
    add('house.transom','Transom',!!p.transom,on=>set(transomPatch(p,on?{height_ft:1.25,grille:'none'}:null)),{type:'checkbox'});
    if(p.transom) {
      add('house.transom_height','Transom height (ft)',p.transom.height_ft,
        v=>set(transomPatch(p,{...p.transom,height_ft:v})),{type:'number',step:'any',min:.75,max:3,parse:input=>{
          const v=Number(input);if(!String(input).trim()||!Number.isFinite(v)||v<.75||v>3)throw new Error('Choose a transom height from 0.75 to 3 ft.');return v;
        }});
      add('house.transom_grille','Transom grille',p.transom.grille,v=>set({transom:{...p.transom,grille:v}}),
        {type:'select',choices:[['none','None'],['colonial','Colonial'],['match','Match units below']]});
    }
    add('house.shutters','Shutters',p.shutters?.style || 'none',
      v=>set('shutters',v==='none'?null:{...p.shutters,style:v}),
      {type:'select',choices:[['none','None'],...Object.entries(schema()?.shutter_styles || {})]});
    if(p.shutters) {
      if(p.shutters.style!=='bahama')add('house.shutter_width','Shutter width (ft)',p.shutters.width_ft??0,
        v=>set('shutters',{...p.shutters,width_ft:v===0?null:v}),{type:'number',step:'any',min:0,max:4,parse:input=>{
          const n=Number(input);
          if(!String(input).trim()||!Number.isFinite(n)||n!==0&&(n<.75||n>4))
            throw new Error('Shutters belong to windows; choose a style, a width from 0.75 to 4 ft, and dogs on or off.');
          return n;
        }});
      if(p.shutters.style!=='bahama')add('house.shutter_dogs','Shutter dogs',!!p.shutters.dogs,
        v=>set('shutters',{...p.shutters,dogs:v}),{type:'checkbox'});
    }
  }
  if(kind==='chimney') {
    const save=change=>({op:'update_chimney',building:b.id,chimney:p.id,...change});
    for(const [i,label] of ['Width','Depth'].entries()) number('size'+i,label+' (ft)',p.size_ft?.[i]??3,v=>save({size_ft:(p.size_ft||[3,3]).map((n,j)=>j===i?v:n)}),1.5,8);
    number('top_ft','Above highest roof within 10 ft (ft)',p.top_ft??3,v=>save({top_ft:v}),1,10);
    add('house.cap','Cap',p.cap!==false,v=>save({cap:v}),{type:'checkbox'});
    for(const [i,label] of ['Position X','Position Y'].entries())number('at'+i,label+' (ft)',p.at[i],v=>save({at:p.at.map((n,j)=>j===i?v:n)}),-1e5,1e5);
  }
  if(kind==='wall' && p.exterior || kind==='level') {
    const split=kind==='level'?p.materials?.cladding_split:lowerCladding(p,b.levels?.find(l=>l.id===p.level));
    if(split)number('cladding_height','Lower cladding height (ft)',split.height_ft,v=>set('cladding_split',{...split,height_ft:v}),.5,30);
  }
}

// The ordinary card and all other material rows use this same slot builder.
export function drawHousePieceSlots(host, record, {library, canEdit, save, ownSlot}) {
  const {piece:p,kind,building:b}=record;
  const lower=kind==='wall'&&p.exterior || kind==='level';
  if(!lower && kind!=='chimney')return;
  const inherited=kind==='wall'&&!Object.hasOwn(p,'cladding_split');
  const split=kind==='level'?p.materials?.cladding_split:lowerCladding(p,b.levels?.find(l=>l.id===p.level));
  const ref=lower?split?.material:p.material;
  const row=createSlotRow({label:lower?'Lower cladding':'Material',library,readOnly:()=>!canEdit(),
    current:()=>describeMaterial(ref),
    detail:()=>lower?(split?`${materialName(ref.id)}, ${split.height_ft} ft${inherited?' (floor default)':''}`:`None${inherited?' (floor default)':''}`):ref?materialName(ref.id):'Brick',
    inherited:()=>lower?inherited:!ref,
    accepts:entry=>entry.kind==='material',
    apply:entry=>save(lower?'cladding_split':'material',lower?{height_ft:split?.height_ft??3,material:{id:entry.id}}:{id:entry.id}),
    reset:kind==='wall'&&Object.hasOwn(p,'cladding_split')?{label:'Use floor default',run:()=>save('cladding_split',{inherit:true})}:null,
    clear:{enabled:()=>!!ref || lower&&inherited&&!!split,
      run:()=>save(lower?'cladding_split':'material',null)}
  });
  ownSlot(row);host.append(row.element);
}
