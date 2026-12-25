import { cachedModelRecord } from './twin_library.js';
import { lampModelError, pendantMinDrop, lightEntity } from './bath_lamp.js';
// Kitchen runs; keep services/twin_runs.py in step with this file.
import { wallFaceFrame, wallFaceLine, wallFaceRects, segDist, contains } from './wall_face.js';
import { recordError as fireplaceRecordError } from './room_fireplaces.js';
import { porchFireplace } from './porch_fireplaces.js';
import { planes } from './twin_roof.js';
import { roofPoint, isSupported } from './roof_supports.js';
import { roofLowersCeiling } from './ceiling_slots.js';

export const OPS=['add_run','update_run','delete_run'];
export const FIELDS=['kind','host','at','elements','style','uppers','corners','materials','fill','top',
  'rotation','faces','seating','ends','extension','backsplash','back','form','length_in','width_in','height_in','legs','counter_in','depth_in'];
export const TABLE_RANGES={length_in:[24,192,72],width_in:[18,60,36],height_in:[28,44,36]};
export const TABLE_SLOTS=['top','base'];
const TABLE_FIELDS=['length_in','width_in','height_in','legs'];
const TABLE_CABINETS=['elements','faces','seating','ends','back','uppers','appliances','appliance','upper'];
export const TABLE_NO_CABINETS='A table has no cabinets. Switch it to Island to add them.';
const tableCabinets=r=>r.kind==='island'&&r.form==='table'&&TABLE_CABINETS.some(k=>k in r);
export const STYLE_OPTIONS={door:['slab','shaker','raised','glass'],hardware:['bar','knob','cup','none']};
export const STYLE_DEFAULTS={door:'shaker',hardware:'bar',toe_kick:true,crown:false};
export const UPPERS={bottom_in:[24,120,54],height_in:[6,96,36]};
export const EXTENSION_RANGE=[12,72,36];
export const ISLAND_TYPES=['base','sink','dishwasher','range','cooktop','filler','rangetop','beverage_fridge','appliance_bay'];
export const ISLAND_SLOTS=['box','doors','counter','hardware','appliance','sink'];
export const ISLAND_DEFAULTS={rotation:0,faces:'front',seating:{side:'back',overhang_in:12},ends:{left:'panel',right:'panel'}};
const ISLAND_FACES=['front','both'],SEATING_SIDES=['back','left','right','none'],SEATING_OVERHANG=[6,24,12];
const ISLAND_ENDS=['panel','full_panel','waterfall','legs','cabinet','shelves','none'],TALL_KITCHEN_TYPES=['oven_tower','pantry','fridge','wine_column'];
// Tall bodies whose stacked upper is only a topper: no lower tier to glaze.
export const STACKED_TALL_TYPES=['oven_tower','pantry','wine_column'];
const storageEnd=type=>['cabinet','shelves'].includes(type);
// Inches along the rear row; storage ends retain their own inward depth.
export function islandBackSpan(run){
  const depth=run.ends?.depth_in??12,start=storageEnd(run.ends?.left)?depth:0;
  const end=run.elements.reduce((n,e)=>n+elementFootprintIn(run,e),0)-(storageEnd(run.ends?.right)?depth:0);
  return {start,end:Math.max(start,end),width:Math.max(0,end-start)};
}
const WALKWAY_MIN_IN=36,PENINSULA_GAP_IN=1,WALKWAY_SIDES={front:'in front of',back:'behind',left:'left of',right:'right of'};
export const SIZES={counter_top_in:36,counter_thickness_in:1.5,base_depth_in:24,counter_depth_in:25.5,
  upper_depth_in:12,tall_depth_in:24,toe_kick_height_in:4,toe_kick_depth_in:3,crown_in:3,
  fridge_height_in:70,fridge_depth_in:30,minimum_upper_width_in:9};
export const HOOK_RAIL_BAND_IN=[61.5,66.5];
export const MICROWAVE_MESSAGES=[
  'An over-the-range microwave needs its top 66 in or more above the floor.',
  'The cabinet over the microwave is under 10 in. Raise the uppers or shorten the microwave.',
  'Over-the-range microwaves are 30 in wide.'];
export const SLOTS=['box','doors','counter','backsplash','hardware','appliance','hood','sink'];
export const KITCHEN_DETAIL_UPPERS=['stacked','chimney_hood','niche','floating_shelf'];
export const ELEMENT_TYPES={};
for(const [type,name,width,variants] of [
  ['base','Base',[9,48,18],['doors','drawers']],['sink','Sink',[24,48,36],[]],
  ['dishwasher','Dishwasher',[18,24,24],[]],['range','Range',[24,48,30],[]],
  ['cooktop','Cooktop',[24,48,36],[]],['oven_tower','Oven tower',[27,33,30],['oven_micro','double_oven']],
  ['fridge','Fridge',[24,48,36],['bare','panel']],['pantry','Pantry',[6,36,24],[]],['filler','Filler',[1,96,3],['plain','fluted']],
  ['rangetop','Rangetop',[24,48,36],['drawers','doors']],['beverage_fridge','Beverage fridge',[15,24,24],[]],
  ['wine_column','Wine column',[18,48,24],['single','double']],['appliance_bay','Appliance bay',[18,36,24],[]]]){
  const hood=['range','cooktop','rangetop'].includes(type),tall=['oven_tower','pantry','wine_column'].includes(type);
  ELEMENT_TYPES[type]={name,width_in:width,variants,upper:hood?'hood':tall?'none':type==='filler'?'filler':'cabinet',
    uppers:type==='filler'?['filler','none','cabinet','glass','shelf','stacked','niche','floating_shelf']:tall?['none','stacked']:['cabinet','glass','shelf','none','stacked','niche','floating_shelf',...(hood?['hood','chimney_hood','microwave']:[])],model:['dishwasher','range','oven_tower','fridge','cooktop','sink','rangetop','beverage_fridge','wine_column','appliance_bay'].includes(type)};
}
export const BUILT_IN_SLOTS=['box','doors','top','back','seat','hardware','appliance'];
export const BUILT_IN_PRESETS=['bookcase_wall','fireplace_alcoves','mudroom_bench','laundry_wall','nook_bench','window_seat','desk','hook_rail'];
export const BUILT_IN_UPPERS=['cabinet','glass','shelf','stacked','panel','cubbies','lockers','hooks','none'];
export const BUILT_IN_TYPES={};
for(const [type,name,width,variants,depth,top,upper] of [
  ['cabinet','Cabinet',[9,48,24],['doors','drawers'],15,30,'cabinet'],
  ['shelves','Shelves',[12,48,30],[],12,30,'shelf'],['tall','Tall',[12,36,24],[],15,null,'none'],
  ['bookcase','Bookcase',[12,48,30],[],12,null,'none'],['desk','Desk',[30,72,42],[],24,30,'shelf'],
  ['seat','Seat',[24,96,48],['cubbies','drawers','doors','open'],18,18,'none'],
  ['media','Media',[36,96,60],['doors','open'],18,24,'panel'],
  ['laundry','Laundry',[24,66,60],['side_by_side','stacked','single'],30,40,'cabinet'],
  ['hook_rail','Hook rail',[12,96,36],[],1,0,'none'],['filler','Filler',[1,96,3],[],null,null,'none']]){
  BUILT_IN_TYPES[type]={name,width_in:width,variants,depth_in:depth,top_in:top,upper,
    uppers:['tall','bookcase','filler','hook_rail'].includes(type)?['none']:BUILT_IN_UPPERS,model:type==='laundry'};
}
export const BATH_SLOTS=['box','doors','counter','hardware','fixture','mirror','tile','pan','frame'];
export const BATH_RANGES={counter_in:[30,38,34],depth_in:[16,24,21]};
export const BATH_UPPERS={bottom_in:[36,60,40],top_in:[66,96,84]};
export const BATH_PRESETS=['single_vanity','double_vanity','vanity_tower','toilet','alcove_tub','walk_in_shower','tub_shower'];
export const BATH_TYPES={};
for(const [type,name,width,variants,upper] of [
  ['vanity','Vanity',[18,72,36],['doors','drawers','open','floating'],'mirror'],
  ['vessel_vanity','Vessel vanity',[18,72,30],['doors','drawers','open','floating'],'mirror'],
  ['drawers','Drawers',[12,36,18],[],'none'],['tower','Linen tower',[12,24,18],['counter','floor'],'none'],
  ['knee','Makeup knee',[24,48,30],[],'mirror'],['filler','Filler',[1,96,3],[],'none'],
  ['toilet','Toilet',[30,36,30],['floor','wall_hung'],'none'],['tub','Tub',[54,72,60],['alcove','drop_in'],'none'],['shower','Shower',[32,72,48],['alcove','walk_in'],'none']])
  BATH_TYPES[type]={name,width_in:width,variants,upper,uppers:['tower','filler','tub','shower'].includes(type)?['none']:type==='toilet'?['none','shelf','medicine']:['mirror','medicine','shelf','none'],model:['vanity','vessel_vanity','toilet','tub','shower'].includes(type)};
export const bathUpperDefaults=(e,width=e.width_in??BATH_TYPES[e.type].width_in[2])=>e.upper?.type==='medicine'
  ?{mount:'surface',width_in:Math.min(Math.max(12,width-4),24,width),height_in:26}:{frame:'frameless',width_in:Math.min(Math.max(12,width-4),68,width),height_in:36};
const types=r=>r.kind==='bath'?BATH_TYPES:r.kind==='built_in'?BUILT_IN_TYPES:ELEMENT_TYPES;
export const elementSpec=(r,e)=>r.kind==='island'?{...(e.type==='shelves'?BUILT_IN_TYPES.shelves:types(r)[e.type]),upper:'none',uppers:['none']}
  :r.kind==='built_in'&&e.type==='laundry'&&e.variant==='stacked'
  ?{...types(r)[e.type],upper:'none',uppers:['none'],top_in:80}:types(r)[e.type];
const spec=elementSpec;
export const upperDepthIn=e=>e.upper?.depth_in??(e.upper?.type==='lockers'?15:12);
export function elementDepthIn(p,e){
  if(p.kind==='bath')return p.depth_in??21;
  const depth=e.depth_in??spec(p,e).depth_in;if(depth!=null)return depth;
  const k=p.elements.indexOf(e),near=step=>{for(let j=k+step;j>=0&&j<p.elements.length;j+=step){const n=p.elements[j],d=n.depth_in??spec(p,n).depth_in;if(d!=null)return d;}return 0;};
  return Math.max(near(-1),near(1))||15;
}
const EPS=1e-6, object=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
export const floorPiece=r=>['island','bath_floor'].includes(r?.kind);
export const lost=r=>['ghost','proposal'].includes(r.state);
export const runModelIndex=(index,kind,subIndex)=>subIndex==null?`${index}:${kind}`:`${index}:${kind}:${subIndex}`;
export const bathUpperBelowBacksplash=(run,element)=>['mirror','medicine'].includes(element.upper.type)
  && run.uppers.bottom_in<run.counter_in+4;
export const CHOOSE_WALL='Choose a wall for the kitchen run.';
export const NO_ROOM='Put the kitchen run on a wall inside a room.';
export const NO_ISLAND_ROOM='Put the island on a room floor.';

function legacyHutches(r){
  const elements=r.elements||[],stacked=elements.map(e=>e?.upper?.type==='stacked');
  elements.forEach((e,i)=>{if(e?.upper?.type==='hutch')e.upper={...e.upper,type:[i-1,i+1].some(j=>stacked[j])?'stacked':'cabinet',hutch:true};});
}
function elementFeatures(r){
  legacyHutches(r);
  const elements=r.elements||[];
  for(const [i,e] of [...elements,...(r.back?.elements||[])].entries()){
    if(!object(e))continue;
    if('faces' in e){
      if((r.kind??'kitchen')!=='kitchen'||e.type!=='pantry')return 'Only a pantry can face the end.';
      if(!['front','end'].includes(e.faces))return 'Choose front or end for pantry faces.';
      if(e.faces==='front')delete e.faces;
      else if(i!==0&&i!==elements.length-1)return 'Only the first or last element can face the end.';
      else if(object(r.extension)&&(i===0&&r.extension.end==='start'||i===elements.length-1&&r.extension.end==='end'))return "A turned pantry can't face an extension; remove the extension or face it front.";
    }
    const u=e.upper;
    if(object(u)&&'hutch' in u){
      if(typeof u.hutch!=='boolean')return 'Choose true or false for a hutch.';
      if(!u.hutch)delete u.hutch;
      else if((r.kind??'kitchen')!=='kitchen'||e.type!=='base')return 'A hutch stands on a base cabinet.';
      else if(!['cabinet','glass','stacked'].includes(u.type))return 'A hutch goes under a cabinet, glass or stacked upper.';
    }
  }
  return null;
}

export function kitchenRun(run){
  const r=structuredClone(run);legacyHutches(r);
  if(r.kind==='bath_floor')return {...r,rotation:r.rotation??0,materials:r.materials??{},elements:(r.elements||[]).map(e=>({width_in:66,variant:'oval',filler:'left',...e}))};
  if(r.kind==='island'&&r.form==='table')return {...r,rotation:r.rotation??0,
    ...Object.fromEntries(Object.entries(TABLE_RANGES).map(([k,v])=>[k,r[k]??v[2]])),legs:r.legs??'corner',materials:r.materials??{}};
  r.kind??='kitchen';r.style={...STYLE_DEFAULTS,...r.style};
  if(r.kind==='built_in'){r.style.face_frame??=true;r.fill??=false;r.top??='ceiling';}else delete r.style.face_frame;
  if(r.kind==='bath'){
    delete r.style.crown;r.fill??=false;
    for(const [k,v] of Object.entries(BATH_RANGES))r[k]??=v[2];
    r.uppers={...Object.fromEntries(Object.entries(BATH_UPPERS).map(([k,v])=>[k,v[2]])),...r.uppers};
  }
  if(r.kind==='kitchen'){
    r.backsplash??='uppers';
    r.uppers={...Object.fromEntries(Object.entries(UPPERS).map(([k,v])=>[k,v[2]])),...r.uppers};
    r.corners={start:'blind',end:'blind',...r.corners};
    if(object(r.extension))r.extension={length_in:EXTENSION_RANGE[2],...r.extension};
  }else if(r.kind==='island'){
    r.rotation??=ISLAND_DEFAULTS.rotation;r.faces??=ISLAND_DEFAULTS.faces;
    r.seating={...ISLAND_DEFAULTS.seating,...(r.seating||{})};
    r.ends={...ISLAND_DEFAULTS.ends,...(r.ends||{})};
    if(storageEnd(r.ends.left)||storageEnd(r.ends.right))r.ends.depth_in??=12;
    if(r.faces==='both')r.back={depth_in:24,...r.back};else delete r.back;
  }
  r.materials??={};
  for(const e of (r.back?.elements?[...r.elements,...r.back.elements]:r.elements||[])){const s=spec(r,e);if(!(['built_in','bath'].includes(r.kind)&&r.fill))e.width_in??=s.width_in[2];if(s.variants.length)e.variant??=s.variants[0];e.upper??={type:s.upper};if(takesPanels(e))e.panels??='both';}
  if(r.kind==='bath')for(const e of r.elements){
    if(['vanity','vessel_vanity'].includes(e.type))e.sinks??=1;
    if(e.type==='tub'){e.depth_in??=30;e.shower??='none';}
    if(e.type==='shower'){e.depth_in??=36;if(e.variant==='walk_in')e.glass_side??='left';migrateShowerModel(e);}
    if(['mirror','medicine'].includes(e.upper.type))e.upper={...bathUpperDefaults(e),...e.upper};
  }
  return r;
}

export const takesPanels=e=>['dishwasher','beverage_fridge','wine_column','laundry'].includes(e.type)||e.type==='fridge'&&(e.variant??'bare')==='bare';
export const panelInsets=e=>takesPanels(e)?[(e.panels??'both')==='both'||e.panels==='left'?.75/12:0,(e.panels??'both')==='both'||e.panels==='right'?.75/12:0]:[0,0];
// Authored widths are openings; the run reserves the finished panels outside.
export const elementFootprintIn=(run,e)=>(e.width_in??spec(run,e).width_in[2])+panelInsets(e).reduce((n,v)=>n+v*12,0);
export const laundryMinimumIn=e=>e.variant==='stacked'?27:e.variant==='single'?24:54;

export function recordError(value){
  if(object(value)&&value.kind==='bath_floor')return bathFloorRecordError(value);
  if(object(value)&&tableCabinets(value))return TABLE_NO_CABINETS;
  if(!object(value)||Object.keys(value).some(k=>![...FIELDS,'id'].includes(k)))return 'Choose valid kitchen run settings.';
  if('id' in value&&(typeof value.id!=='string'||!/^run:[0-9]+$/.test(value.id)))return 'Choose a kitchen run id like run:0.';
  const kind=value.kind??'kitchen';
  if(!['kitchen','built_in','island','bath','bath_floor'].includes(kind))return 'Choose kitchen, built_in, island, bath or bath_floor for the run kind.';
  const built=kind==='built_in',island=kind==='island',h=value.host;
  if(island){
    if(!object(h)||Object.keys(h).join(',')!=='floor'||typeof h.floor!=='string')return 'Choose a room floor for the island.';
    if(!Array.isArray(value.at)||value.at.length!==2||!value.at.every(Number.isFinite))return 'Choose a finite [x, y] plan position for the island.';
  }else{
    if(!object(h)||Object.keys(h).sort().join(',')!=='side,wall'||typeof h.wall!=='string'||!['left','right'].includes(h.side))return 'Choose a wall and side for the kitchen run.';
    if(!Number.isFinite(value.at))return 'Choose a finite kitchen run position.';
  }
  if(kind==='bath')return bathRecordError(value);
  if('counter_in' in value||'depth_in' in value)return 'Counter height and run depth are for bathrooms.';
  if('form' in value){
    if(!island)return 'Form and table sizes belong to islands.';
    if(!['island','table'].includes(value.form))return 'Choose island or table for the island form.';
  }
  if(island&&value.form==='table')return tableRecordError(value);
  if(TABLE_FIELDS.some(k=>k in value))return 'Table sizes and legs belong to tables.';
  if(!Array.isArray(value.elements)||value.elements.length<1)return 'Choose at least 1 kitchen run element.';
  const r=structuredClone(value);r.kind=kind;
  delete r.form;
  if('backsplash' in r){
    if(kind!=='kitchen')return 'Backsplash height is for wall kitchens.';
    if(!['uppers','full'].includes(r.backsplash))return 'Choose uppers or full for backsplash height.';
    if(r.backsplash==='uppers')delete r.backsplash;
  }
  if(island){
    r.at=[r.at[0]+0,r.at[1]+0];
    if('uppers' in r)return "Islands don't have uppers; remove uppers settings.";
    if('corners' in r)return "Islands don't own corners; remove corners settings.";
    if('fill' in r)return "Islands don't fill a wall span; remove fill.";
    if('top' in r)return "Islands are counter-height; remove top.";
    if('extension' in r)return 'Counter extensions belong on wall kitchen runs.';
    if('rotation' in r){
      if(!Number.isFinite(r.rotation))return 'Choose a finite island rotation in degrees.';
      let rot=((r.rotation%360)+360)%360;if(rot>=360)rot=0;rot+=0;
      if(rot===0)delete r.rotation;else r.rotation=rot;
    }
    if('faces' in r){
      if(!ISLAND_FACES.includes(r.faces))return 'Choose front or both for island faces.';
      if(r.faces===ISLAND_DEFAULTS.faces)delete r.faces;
    }
    if('seating' in r){
      const s=r.seating;
      if(!object(s)||Object.keys(s).some(k=>!['side','overhang_in'].includes(k)))return 'Choose valid island seating settings.';
      if('side' in s){
        if(!SEATING_SIDES.includes(s.side))return 'Choose back, left, right or none for island seating side.';
        if(s.side===ISLAND_DEFAULTS.seating.side)delete s.side;
      }
      if('overhang_in' in s){
        const [lo,hi,d]=SEATING_OVERHANG;
        if(!Number.isFinite(s.overhang_in)||s.overhang_in<lo||s.overhang_in>hi)return `Choose an island seating overhang from ${lo} to ${hi} in.`;
        if(s.overhang_in===d)delete s.overhang_in;
      }
      if(!Object.keys(s).length)delete r.seating;
    }
    if('back' in r){
      const back=r.back;
      if(!object(back)||Object.keys(back).some(k=>!['depth_in','elements'].includes(k))||('elements' in back&&!Array.isArray(back.elements)))return 'Choose valid island back settings.';
      if('depth_in' in back){if(!Number.isFinite(back.depth_in)||back.depth_in<9||back.depth_in>24)return 'Choose a back depth from 9 to 24 in.';if(back.depth_in===24)delete back.depth_in;}
      if(!back.elements?.length)delete back.elements;
      if(r.faces!=='both'||!Object.keys(back).length)delete r.back;
    }
    if('ends' in r){
      if(!object(r.ends)||Object.entries(r.ends).some(([k,v])=>!['left','right','depth_in'].includes(k)||k!=='depth_in'&&!ISLAND_ENDS.includes(v)))return 'Choose panel, full_panel, waterfall, legs, cabinet, shelves or none for each island end.';
      if('depth_in' in r.ends&&(!Number.isFinite(r.ends.depth_in)||r.ends.depth_in<9||r.ends.depth_in>18))return 'Choose an end depth from 9 to 18 in.';
      if(r.ends.depth_in===12||!['left','right'].some(k=>storageEnd(r.ends[k])))delete r.ends.depth_in;
      for(const side of ['left','right'])if(storageEnd(r.ends[side])&&r.seating?.side===side)return `Seating on the ${side} needs legs, a panel or nothing on that end.`;
      r.ends=Object.fromEntries(Object.entries(r.ends).filter(([,v])=>v!=='panel'));if(!Object.keys(r.ends).length)delete r.ends;
    }
  }else{
    if(['rotation','faces','seating','ends'].some(k=>k in r))return 'Rotation, faces, seating and ends belong to islands.';
    if('back' in r)return 'Back rows belong to islands.';
    if(built){
      if('uppers' in r||'corners' in r)return 'Built-ins use element uppers and do not own corners; remove uppers and corners settings.';
      if('extension' in r)return 'Counter extensions belong on wall kitchen runs.';
      if('fill' in r){if(typeof r.fill!=='boolean')return 'Choose true or false for built-in fill.';if(!r.fill)delete r.fill;}
      if('top' in r){if(r.top==='ceiling')delete r.top;else if(!object(r.top)||Object.keys(r.top).join(',')!=='height_in'||!Number.isFinite(r.top.height_in)||r.top.height_in<48||r.top.height_in>144)return 'Choose ceiling or a built-in top height from 48 to 144 in.';}
    }else{
      delete r.fill;delete r.top;
      if('extension' in r){
        if(r.extension===null)delete r.extension;
        else{
          const ext=r.extension,[lo,hi,d]=EXTENSION_RANGE;
          if(!object(ext)||Object.keys(ext).some(k=>!['end','length_in'].includes(k))||!['start','end'].includes(ext.end)
            ||('length_in' in ext&&(!Number.isFinite(ext.length_in)||ext.length_in<lo||ext.length_in>hi)))
            return `Choose extension end start or end and a length from ${lo} to ${hi} in.`;
          if(ext.length_in===d)delete ext.length_in;
        }
      }
    }
  }
  const featureError=elementFeatures(r);if(featureError)return featureError;
  for(const e of (r.back?.elements?[...r.elements,...r.back.elements]:r.elements)){
    const back=island&&r.back?.elements?.includes(e);
    if(back){
      if(object(e)&&'forward_in' in e)return 'Pull-forward is for the front of an island.';
      if(e?.type==='sink'&&e.style==='apron')return 'An apron sink goes on the front of an island.';
      if(!object(e)||!['base','shelves','filler'].includes(e.type))return 'Back rows take base cabinets, shelves or fillers.';
    }
    if(!object(e)||Object.keys(e).some(k=>!['type','width_in','depth_in','variant','upper','model','backsplash','style','faucet_model','forward_in','alcove','panels','faces'].includes(k))||typeof e.type!=='string')
      return built?'Choose a valid built-in element; kitchen elements cannot be used on built-ins.':island?'Choose a valid island element.':'Choose a valid kitchen run element.';
    if(island){
      if(TALL_KITCHEN_TYPES.includes(e.type))return `Tall elements can't stand in an island; put the ${ELEMENT_TYPES[e.type].name.toLowerCase()} on a wall run.`;
      if(!back&&!ISLAND_TYPES.includes(e.type))return Object.hasOwn(BUILT_IN_TYPES,e.type)?'Choose a valid island element; built-in elements cannot be used on islands.':'Choose a valid island element.';
    }else if(!Object.hasOwn(types(r),e.type))return built?'Choose a valid built-in element; kitchen elements cannot be used on built-ins.':'Choose a valid kitchen run element.';
    const s=spec(r,e),name=s.name;
    if('panels' in e){
      if(e.type==='range')return 'A range has no side panels.';
      if(e.type==='rangetop')return 'A rangetop sits on its drawers; it has no side panels.';
      if(!takesPanels(e))return 'Only an appliance takes side panels.';
      if(!['both','left','right','none'].includes(e.panels))return 'Choose both, left, right or none for side panels.';
      if(e.panels==='both')delete e.panels;
    }
    if('forward_in' in e){
      if(built)return 'Pull-forward is for kitchens and islands.';
      if(!Number.isFinite(e.forward_in)||e.forward_in<0||e.forward_in>3)return 'Choose a pull-forward from 0 to 3 in.';
      if(e.forward_in===0)delete e.forward_in;
    }
    if('alcove' in e){
      if(e.type!=='fridge')return 'Only a fridge takes an alcove.';
      if(typeof e.alcove!=='boolean')return 'Choose true or false for a fridge alcove.';
      if(e.alcove&&e.variant==='panel')return 'A panelled fridge is already built in.';
      if(e.alcove&&'upper' in e&&!(object(e.upper)&&e.upper.type==='cabinet'&&Object.keys(e.upper).length===1))return 'A fridge alcove has its own bridge cabinet.';
      if(!e.alcove)delete e.alcove;
    }
    if(e.upper?.type==='microwave'){
      if(built||island)return 'An over-the-range microwave goes over a range or cooktop on a wall run.';
      if(!['range','cooktop','rangetop'].includes(e.type))return 'An over-the-range microwave goes over a range, cooktop or rangetop.';
      if('depth_in' in e.upper)return 'An over-the-range microwave is 15.5 in deep.';
    }
    if('style' in e){
      if(e.type!=='sink')return 'Only a sink takes a sink style.';
      if(!['undermount','apron','drop_in'].includes(e.style))return 'Choose undermount, apron or drop_in for the sink style.';
      if(e.style==='undermount')delete e.style;
    }
    if('backsplash' in e){
      if(kind!=='kitchen')return 'Backsplash height is for wall kitchens.';
      if(TALL_KITCHEN_TYPES.includes(e.type))return 'A tall element has no backsplash.';
      if(!['uppers','full'].includes(e.backsplash))return 'Choose uppers or full for backsplash height.';
      if(e.backsplash==='uppers')delete e.backsplash;
    }
    if('faucet_model' in e){
      if(e.type!=='sink')return 'Only a sink takes a faucet model.';
      if(e.faucet_model===null)delete e.faucet_model;
      else if(typeof e.faucet_model!=='string'||!e.faucet_model||e.faucet_model.length>200)return 'Choose a Library model for the appliance.';
    }
    if(!built&&('depth_in' in e||object(e.upper)&&'depth_in' in e.upper))return 'Element and upper depth are for built-ins only.';
    if('depth_in' in e){if(e.type==='hook_rail')return 'Hook rails have no depth setting.';if(!Number.isFinite(e.depth_in)||e.depth_in<6||e.depth_in>36)return 'Choose a built-in depth from 6 to 36 in.';if(e.depth_in===s.depth_in)delete e.depth_in;}
    if(built&&e.type==='laundry'&&e.variant==='single'&&Number.isFinite(e.width_in)&&(e.width_in<24||e.width_in>36))return 'Choose a single Laundry width from 24 to 36 in.';
    if('width_in' in e){const [lo,hi,d]=s.width_in;if(!Number.isFinite(e.width_in)||e.width_in<lo||e.width_in>hi)return `Choose a ${name} width from ${lo} to ${hi} in.`;if(e.width_in===d&&!(built&&r.fill))delete e.width_in;}
    if('variant' in e){if(built&&e.type==='laundry'&&e.variant===null)delete e.variant;else{if(!s.variants.includes(e.variant))return `Choose a valid ${name} variant.`;if(e.variant===s.variants[0])delete e.variant;}}
    if(e.type==='wine_column'&&e.variant==='double'&&(e.width_in??s.width_in[2])<36)return 'Choose a double Wine column width of at least 36 in.';
    if(built&&e.type==='laundry'&&(e.variant??'side_by_side')==='side_by_side'&&(e.width_in??s.width_in[2])<54)return 'Choose a side-by-side Laundry width of at least 54 in.';
    if(built&&e.type==='laundry'&&e.variant==='stacked'&&(e.width_in??s.width_in[2])<27)return 'Choose a stacked Laundry width of at least 27 in.';
    if(built&&e.type==='laundry'&&e.variant==='single'&&((e.width_in??s.width_in[2])<24||(e.width_in??s.width_in[2])>36)&&!(r.fill&&!('width_in' in e)))return 'Choose a single Laundry width from 24 to 36 in.';
    if(!built&&!island&&e.upper?.type==='niche'&&(e.width_in??s.width_in[2])<24)return 'A niche needs an upper at least 24 in wide.';
    if('upper' in e){
      if(!object(e.upper)||Object.keys(e.upper).some(k=>!['type','depth_in','height_in','model','glass','hutch'].includes(k))||!s.uppers.includes(e.upper.type))return island?"Islands can't have uppers.":`Choose a valid upper for ${name}.`;
      if('glass' in e.upper){
        if(e.upper.type!=='stacked')return 'Glass doors are for stacked uppers; use the Glass upper for a single cabinet.';
        if(!['solid','lower','top','both'].includes(e.upper.glass))return 'Choose solid, lower, top or both for stacked glass doors.';
        if(e.upper.glass==='lower'&&STACKED_TALL_TYPES.includes(e.type))return 'Glass lower needs an upper cabinet below the stacked top; tall elements only take solid, top or both.';
      }
      if('height_in' in e.upper){
        if(e.upper.type!=='microwave'||!Number.isFinite(e.upper.height_in)||e.upper.height_in<14||e.upper.height_in>20)return 'Choose a microwave height from 14 to 20 in.';
        if(e.upper.height_in===17)delete e.upper.height_in;
      }
      if('model' in e.upper){
        if(!['hood','chimney_hood','microwave'].includes(e.upper.type))return 'Choose a Library model only for an appliance.';
        if(e.upper.model===null)delete e.upper.model;
        else if(typeof e.upper.model!=='string'||!e.upper.model||e.upper.model.length>200)return 'Choose a Library model for the appliance.';
      }
      if('depth_in' in e.upper){if(e.upper.type==='hooks')return 'Hook rails have no depth setting.';if(!Number.isFinite(e.upper.depth_in)||e.upper.depth_in<6||e.upper.depth_in>24)return 'Choose a built-in upper depth from 6 to 24 in.';if(e.upper.depth_in===(e.upper.type==='lockers'?15:12))delete e.upper.depth_in;}
      if(e.upper.type===s.upper&&Object.keys(e.upper).length===1)delete e.upper;
    }
    if('model' in e){if(!s.model)return 'Choose a Library model only for an appliance.';if(e.model===null)delete e.model;else if(typeof e.model!=='string'||!e.model||e.model.length>200)return 'Choose a Library model for the appliance.';}
  }
  if('style' in r){
    const defaults={...STYLE_DEFAULTS,face_frame:true};
    if(!object(r.style)||Object.keys(r.style).some(k=>!Object.hasOwn(defaults,k)))return 'Choose valid kitchen run style settings.';
    if(!built)delete r.style.face_frame;
    for(const [k,v] of Object.entries(r.style)){if(k in STYLE_OPTIONS?!STYLE_OPTIONS[k].includes(v):typeof v!=='boolean')return 'Choose valid kitchen run style settings.';if(v===defaults[k])delete r.style[k];}
    if(!Object.keys(r.style).length)delete r.style;
  }
  if('uppers' in r){
    if(!object(r.uppers)||Object.keys(r.uppers).some(k=>!Object.hasOwn(UPPERS,k)))return 'Choose valid kitchen run upper settings.';
    for(const [k,v] of Object.entries(r.uppers)){const [lo,hi,d]=UPPERS[k];if(!Number.isFinite(v)||v<lo||v>hi)return `Choose an upper ${k==='bottom_in'?'bottom height':'height'} from ${lo} to ${hi} in.`;if(v===d)delete r.uppers[k];}
    if(!Object.keys(r.uppers).length)delete r.uppers;
  }
  if('corners' in r){
    if(!object(r.corners)||Object.entries(r.corners).some(([k,v])=>!['start','end'].includes(k)||!['blind','lazy_susan'].includes(v)))return 'Choose blind or lazy_susan for each run corner.';
    r.corners=Object.fromEntries(Object.entries(r.corners).filter(([,v])=>v!=='blind'));if(!Object.keys(r.corners).length)delete r.corners;
  }
  if('materials' in r){
    const slots=island?ISLAND_SLOTS:built?BUILT_IN_SLOTS:SLOTS;
    const words=island?'Choose null or a Library material for each island material slot.':built?'Choose null or a Library material for each built-in material slot.':'Choose null or a Library material for each kitchen run material slot.';
    if(!object(r.materials)||Object.keys(r.materials).some(k=>!slots.includes(k)))return words;
    const clean={};
    for(const [k,v] of Object.entries(r.materials)){
      const f={host:{wall:'wall',side:'left'},at:0,materials:{surround:v}};
      if(fireplaceRecordError(f))return words;if(f.materials?.surround)clean[k]=f.materials.surround;
    }
    if(Object.keys(clean).length)r.materials=clean;else delete r.materials;
  }
  for(const k of Object.keys(value))delete value[k];Object.assign(value,r);return null;
}

function migrateShowerModel(e){
  if(!Array.isArray(e.fixtures))return;
  const head=e.fixtures.find(v=>v?.kind==='head');
  if(head&&e.model&&!head.model)head.model=e.model;
  delete e.model;
}
function showerRecordError(e){
  if('bench' in e){
    if(e.type!=='shower')return 'Only a shower takes a bench.';
    const b=e.bench;
    if(!object(b)||Object.keys(b).some(k=>!['wall','depth_in','height_in'].includes(k)))return 'Choose a valid shower bench.';
    if(!['back','left','right'].includes(b.wall))return 'Choose back, left or right for the bench wall.';
    for(const [k,lo,hi,d,label] of [['depth_in',12,20,15,'depth'],['height_in',16,20,18,'height']])if(k in b){
      if(!Number.isFinite(b[k])||b[k]<lo||b[k]>hi)return `Choose a bench ${label} from ${lo} to ${hi} in.`;
      if(b[k]===d)delete b[k];
    }
  }
  if('fixtures' in e){
    if(e.type!=='shower')return 'Only a shower takes fixtures.';
    if(!Array.isArray(e.fixtures))return 'Choose a list of shower fixtures.';
    if(e.fixtures.length>6)return 'Choose at most 6 shower fixtures.';
    for(const v of e.fixtures){
      if(!object(v)||Object.keys(v).some(k=>!['kind','wall','at_in','model'].includes(k)))return 'Choose a valid shower fixture.';
      if(!['head','rain','handheld','valve','body_spray'].includes(v.kind))return 'Choose head, rain, handheld, valve or body_spray for the fixture kind.';
      if(!['back','left','right','ceiling'].includes(v.wall))return 'Choose back, left, right or ceiling for the fixture wall.';
      if(v.wall==='ceiling'&&v.kind!=='rain')return 'Only a rain fixture goes on the ceiling.';
      if(v.kind==='rain'&&v.wall!=='ceiling')return 'A rain fixture goes on the ceiling.';
      if('at_in' in v&&(!Number.isFinite(v.at_in)||v.at_in<0))return 'Choose a finite fixture position of at least 0 in.';
      if('model' in v){if(v.model===null)delete v.model;else if(typeof v.model!=='string'||!v.model||v.model.length>200)return 'Choose a Library model.';}
    }
    migrateShowerModel(e);
  }
  return null;
}

function bathRecordError(value){
  const r=structuredClone(value);
  if(['top','corners','extension','rotation','faces','seating','ends','backsplash','back','form',...TABLE_FIELDS].some(k=>k in r))return 'Choose valid bathroom settings.';
  if(!Array.isArray(r.elements)||!r.elements.length)return 'Choose at least 1 kitchen run element.';
  const featureError=elementFeatures(r);if(featureError)return featureError;
  if('fill' in r){if(typeof r.fill!=='boolean')return 'Choose true or false for bathroom fill.';if(!r.fill)delete r.fill;}
  for(const [k,[lo,hi,d]] of Object.entries(BATH_RANGES))if(k in r){
    if(!Number.isFinite(r[k])||r[k]<lo||r[k]>hi)return `Choose a bathroom ${k==='counter_in'?'counter height':'depth'} from ${lo} to ${hi} in.`;
    if(r[k]===d)delete r[k];
  }
  for(const e of r.elements){
    if(!object(e)||!Object.hasOwn(BATH_TYPES,e.type))return 'Choose a vanity, vessel vanity, drawers, tower, knee, toilet, tub, shower or filler.';
    if(Object.keys(e).some(k=>!['type','width_in','variant','sinks','upper','model','faucet_model','depth_in','shower','glass_side','tile_top','frame','trim','front','bench','fixtures'].includes(k)))return 'Choose a valid bathroom element.';
    const s=BATH_TYPES[e.type],name=s.name,width='width_in' in e?e.width_in:s.width_in[2];
    if('width_in' in e){const [lo,hi,d]=s.width_in;if(!Number.isFinite(width)||width<lo||width>hi)return `Choose a ${name} width from ${lo} to ${hi} in.`;if(width===d&&!r.fill)delete e.width_in;}
    if('variant' in e){if(!s.variants.includes(e.variant))return `Choose a valid ${name} variant.`;if(e.variant===s.variants[0])delete e.variant;}
    const vanity=['vanity','vessel_vanity'].includes(e.type);
    if('faucet_model' in e&&!vanity&&e.type!=='tub')return 'Only a vanity or tub takes a faucet model.';
    if('sinks' in e&&!vanity||'model' in e&&!s.model)return 'Only a vanity takes a sink.';
    if('depth_in' in e){
      if(!['tub','shower'].includes(e.type))return 'Only a tub or shower takes a depth.';
      const [lo,hi,d]=e.type==='tub'?[30,32,30]:[32,60,36];
      if(!Number.isFinite(e.depth_in)||e.depth_in<lo||e.depth_in>hi)return `Choose a ${e.type} depth from ${lo} to ${hi} in.`;
      if(e.depth_in===d)delete e.depth_in;
    }
    if('shower' in e){
      if(e.type!=='tub')return 'Only a tub takes a shower.';
      if(!['none','head','glass'].includes(e.shower))return 'Choose none, head or glass for the tub shower.';
      if(e.shower!=='none'&&e.variant==='drop_in')return 'A drop-in tub cannot take a shower.';
      if(e.shower==='none')delete e.shower;
    }
    if('glass_side' in e){
      if(e.type!=='shower'||e.variant!=='walk_in')return 'Only a walk-in shower takes a glass side.';
      if(!['left','right'].includes(e.glass_side))return 'Choose left or right for the glass side.';
      if(e.glass_side==='left')delete e.glass_side;
    }
    for(const [key,choices,label] of [['tile_top',['ceiling','glass'],'a tile top'],['frame',['none','semi','framed'],'a shower frame'],['trim',['bullnose','metal','none'],'a tile trim'],['front',['panel','door'],'a front']])if(key in e){
      if(key==='front'?(e.type!=='shower'||e.variant!=='walk_in'):!(e.type==='shower'||e.type==='tub'&&e.shower==='glass'))return key==='front'?'Only a walk-in shower takes a front.':`Only a shower or tub with glass takes ${label}.`;
      if(!choices.includes(e[key]))return key==='tile_top'?'Choose ceiling or glass for the tile top.':key==='frame'?'Choose frameless, semi-frameless or framed for the shower frame.':key==='trim'?'Choose bullnose, metal or none for the tile trim.':'Choose panel or door for the walk-in front.';
      if(e[key]===choices[0])delete e[key];
    }
    if('sinks' in e){if(![1,2].includes(e.sinks))return 'Choose 1 or 2 sinks.';if(e.sinks===2&&width<60)return 'Choose a double vanity width of at least 60 in.';if(e.sinks===1)delete e.sinks;}
    for(const key of ['model','faucet_model'])if(key in e){if(e[key]===null)delete e[key];else if(typeof e[key]!=='string'||!e[key]||e[key].length>200)return 'Choose a Library model.';}
    const showerError=showerRecordError(e);if(showerError)return showerError;
    if('upper' in e){
      const u=e.upper;
      if(!object(u)||!s.uppers.includes(u.type))return `Choose a valid upper for ${name}.`;
      const mirror=u.type==='mirror',medicine=u.type==='medicine',allowed=mirror?['type','frame','width_in','height_in','model','lights']:medicine?['type','mount','width_in','height_in','model']:['type'];
      if('lights' in u){
        if(!mirror)return 'Lights go on a mirror.';
        const lights=u.lights;
        if(!object(lights)||Object.keys(lights).some(k=>!['style','entity','ids','model','entities'].includes(k))||!['sconces','bar','pendants'].includes(lights.style))return 'Choose sconces, bar or pendants for the lights.';
        if(typeof lights.entity!=='string'||!/^light\.[a-z0-9_]+$/.test(lights.entity)||lights.entity.trim()!==lights.entity)return 'Choose a light entity for the mirror lights.';
        if(!Array.isArray(lights.ids)||lights.ids.some(id=>typeof id!=='string'))return 'Choose fixture ids for the mirror lights.';
        if('entities' in lights&&(!Array.isArray(lights.entities)||lights.entities.length!==lights.ids.length||lights.entities.some(v=>typeof v!=='string'||!/^light\.[a-z0-9_]+$/.test(v)||v.trim()!==v)))return 'Choose a light entity for each mirror light.';
        if('model' in lights){
          if(lights.model===null)delete lights.model;
          else{
            const asset=typeof lights.model==='string'?lights.model.replace(/^polyhaven:/,''):null;
            if(!asset||!/^[A-Za-z0-9_-]+$/.test(asset))return 'Choose a lamp model with a light point.';
            lights.model=asset;
          }
        }
      }
      if(Object.keys(u).some(k=>!allowed.includes(k)))return `Choose a valid upper for ${name}.`;
      const defaults=bathUpperDefaults(e,width);
      if('frame' in u&&!['frameless','framed'].includes(u.frame))return 'Choose frameless or framed for the mirror.';
      if('mount' in u&&!['surface','recessed'].includes(u.mount))return 'Choose surface or recessed for the medicine cabinet.';
      for(const [key,lo,hi] of [['width_in',12,medicine?36:72],['height_in',medicine?20:18,medicine?36:48]])if(key in u){
        if(!Number.isFinite(u[key])||u[key]<lo||u[key]>hi)return `Choose a ${medicine?'medicine cabinet':'mirror'} ${key==='width_in'?'width':'height'} from ${lo} to ${hi} in.`;
        if(key==='width_in'&&u[key]>width)return 'A mirror cannot be wider than its element.';
      }
      if('model' in u){if(u.model===null)delete u.model;else if(typeof u.model!=='string'||!u.model||u.model.length>200)return 'Choose a Library model.';}
      for(const [k,v] of Object.entries(defaults))if(u[k]===v)delete u[k];
      if(u.type===s.upper&&Object.keys(u).length===1)delete e.upper;
    }
  }
  if('style' in r){
    if(!object(r.style))return 'Choose valid kitchen run style settings.';
    if('face_frame' in r.style||'crown' in r.style)return 'Face frames and crown are for built-ins and kitchens.';
    for(const [k,v] of Object.entries(r.style)){
      if(!['door','hardware','toe_kick'].includes(k)||(k in STYLE_OPTIONS?!STYLE_OPTIONS[k].includes(v):typeof v!=='boolean'))return 'Choose valid kitchen run style settings.';
      if(v===STYLE_DEFAULTS[k])delete r.style[k];
    }
    if(!Object.keys(r.style).length)delete r.style;
  }
  if('uppers' in r){
    if(!object(r.uppers)||Object.keys(r.uppers).some(k=>!Object.hasOwn(BATH_UPPERS,k)))return 'Choose valid bathroom upper settings.';
    for(const [k,v] of Object.entries(r.uppers)){const [lo,hi,d]=BATH_UPPERS[k];if(!Number.isFinite(v)||v<lo||v>hi)return `Choose a bathroom upper ${k==='bottom_in'?'bottom':'top'} from ${lo} to ${hi} in.`;if(v===d)delete r.uppers[k];}
    if(!Object.keys(r.uppers).length)delete r.uppers;
  }
  if('materials' in r){
    const words='Choose null or a Library material for each bathroom material slot.';
    if(!object(r.materials)||Object.keys(r.materials).some(k=>!BATH_SLOTS.includes(k)))return words;
    const clean={};for(const [k,v] of Object.entries(r.materials)){
      const f={host:{wall:'wall',side:'left'},at:0,materials:{surround:v}};
      if(fireplaceRecordError(f))return words;if(f.materials?.surround)clean[k]=f.materials.surround;
    }
    if(Object.keys(clean).length)r.materials=clean;else delete r.materials;
  }
  for(const k of Object.keys(value))delete value[k];Object.assign(value,r);return null;
}

function libraryMaterialError(v){
  const words='Choose a Library material.';
  if(v===null)return null;
  if(!object(v)||Object.keys(v).some(k=>!['id','color','uv'].includes(k))
    ||'id' in v&&(typeof v.id!=='string'||!v.id)||'color' in v&&(typeof v.color!=='string'||!v.color.trim()))return words;
  if('uv' in v){const u=v.uv;
    if(!object(u)||Object.keys(u).sort().join(',')!=='rot,u,v'||!Number.isFinite(u.u)||u.u<0||u.u>1||!Number.isFinite(u.v)||u.v<0||u.v>1||![0,90,180,270].includes(u.rot))return words;
  }
  return null;
}

function bathFloorRecordError(value){
  const settings='Choose valid freestanding tub settings.';
  if(Object.keys(value).some(k=>!['id','kind','host','at','rotation','elements','materials'].includes(k)))return settings;
  if('id' in value&&(typeof value.id!=='string'||!/^run:[0-9]+$/.test(value.id)))return 'Choose a kitchen run id like run:0.';
  if(!object(value.host)||Object.keys(value.host).join(',')!=='floor'||typeof value.host.floor!=='string')return settings;
  if(!Array.isArray(value.at)||value.at.length!==2||!value.at.every(Number.isFinite))return 'Choose a finite [x, y] plan position for the tub.';
  if(!Array.isArray(value.elements)||value.elements.length!==1)return 'A freestanding tub has one element.';
  const r=structuredClone(value),e=r.elements[0];
  if(!object(e)||e.type!=='freestanding_tub'||Object.keys(e).some(k=>!['type','width_in','variant','filler','model','faucet_model'].includes(k)))return settings;
  if('width_in' in e){if(!Number.isFinite(e.width_in)||e.width_in<54||e.width_in>72)return 'Choose a freestanding tub width from 54 to 72 in.';if(e.width_in===66)delete e.width_in;}
  for(const [key,choices,words] of [['variant',['oval','slipper'],'Choose oval or slipper for the tub shape.'],['filler',['left','right','back','none'],'Choose left, right, back or none for the tub filler.']])if(key in e){if(!choices.includes(e[key]))return words;if(e[key]===choices[0])delete e[key];}
  if(e.filler==='none')delete e.faucet_model;
  for(const key of ['model','faucet_model'])if(key in e){if(e[key]===null)delete e[key];else if(typeof e[key]!=='string'||!e[key]||e[key].length>200)return 'Choose a Library model.';}
  if('rotation' in r){if(!Number.isFinite(r.rotation))return 'Choose a finite tub rotation in degrees.';r.rotation=((r.rotation%360)+360)%360+0;if(r.rotation===0)delete r.rotation;}
  if('materials' in r){
    const words='Choose null or a Library material for each freestanding tub material slot.';
    if(!object(r.materials)||Object.keys(r.materials).some(k=>!['fixture','hardware'].includes(k)))return words;
    const clean={};for(const [k,v] of Object.entries(r.materials)){
      if(libraryMaterialError(v))return words;
      if(v&&Object.keys(v).length)clean[k]={...v,...(v.uv?{uv:{u:v.uv.u%1,v:v.uv.v%1,rot:v.uv.rot}}:{})};
    }
    if(Object.keys(clean).length)r.materials=clean;else delete r.materials;
  }
  r.at=r.at.map(v=>v+0);for(const k of Object.keys(value))delete value[k];Object.assign(value,r);return null;
}

function tableRecordError(value){
  if(Object.keys(value).some(k=>!['id','kind','host','at','rotation','form','materials',...TABLE_FIELDS].includes(k)))return 'Choose valid table settings.';
  const r=structuredClone(value);
  for(const [k,[lo,hi,d]] of Object.entries(TABLE_RANGES))if(k in r){
    if(!Number.isFinite(r[k])||r[k]<lo||r[k]>hi)return `Choose a table ${k.slice(0,-3)} from ${lo} to ${hi} in.`;
    if(r[k]===d)delete r[k];
  }
  if('legs' in r){if(!['corner','inset'].includes(r.legs))return 'Choose corner or inset for table legs.';if(r.legs==='corner')delete r.legs;}
  if('rotation' in r){if(!Number.isFinite(r.rotation))return 'Choose a finite island rotation in degrees.';r.rotation=((r.rotation%360)+360)%360+0;if(r.rotation===0)delete r.rotation;}
  if('materials' in r){
    const words='Choose null or a Library material for each table material slot.';
    if(!object(r.materials)||Object.keys(r.materials).some(k=>!TABLE_SLOTS.includes(k)))return words;
    const clean={};for(const [k,v] of Object.entries(r.materials)){
      const f={host:{wall:'wall',side:'left'},at:0,materials:{surround:v}};
      if(fireplaceRecordError(f))return words;if(f.materials?.surround)clean[k]=f.materials.surround;
    }
    if(Object.keys(clean).length)r.materials=clean;else delete r.materials;
  }
  r.at=r.at.map(v=>v+0);
  for(const k of Object.keys(value))delete value[k];Object.assign(value,r);return null;
}

export function floorPieceFrame(building,run){
  const value=Object.fromEntries(Object.entries(run).filter(([k])=>[...FIELDS,'id'].includes(k)));
  if(!floorPiece(value)||recordError(value))return null;
  const floorId=value.host.floor;
  const room=(building.rooms||[]).find(rm=>rm.id===floorId&&!lost(rm))||null;
  if(!room)return null;
  const level=(building.levels||[]).find(l=>l.id===room.level)||null;
  const floor=(level?.elevation||0)+(room.floor_offset_ft||0);
  const p=kitchenRun(value),rad=p.rotation*Math.PI/180,c=Math.cos(rad),s=Math.sin(rad);
  const along=[c+0,s+0],inward=[-s+0,c+0];
  if(p.kind==='bath_floor'){
    const e=p.elements[0],w=e.width_in/12,d=32/12,lo=e.filler==='left'?-10/12:0,hi=w+(e.filler==='right'?10/12:0),centre=p.at.map(v=>v+0),cx=(lo+hi)/2;
    const back=e.filler==='back'?-10/12:0,cz=(back+d)/2;
    const toPlan=(x,z)=>centre.map((v,i)=>v+(x-cx)*along[i]+(z-cz)*inward[i]+0);
    return {room,level,floor,centre,along,inward,box:{lo:[0,0],hi:[w,d]},counter:{lo:[lo,back],hi:[hi,d]},footprint:[toPlan(lo,back),toPlan(hi,back),toPlan(hi,d),toPlan(lo,d)]};
  }
  if(p.form==='table'){
    const w=p.length_in/12,d=p.width_in/12,centre=p.at.map(v=>v+0);
    const toPlan=(x,z)=>centre.map((v,i)=>v+(x-w/2)*along[i]+(z-d/2)*inward[i]+0);
    return {room,level,floor,centre,along,inward,box:{lo:[0,0],hi:[w,d]},counter:{lo:[0,0],hi:[w,d]},footprint:[toPlan(0,0),toPlan(w,0),toPlan(w,d),toPlan(0,d)]};
  }
  const bw=p.elements.reduce((n,e)=>n+elementFootprintIn(p,e),0)/12,bd=(24+(p.faces==='both'?p.back.depth_in:0))/12;
  const ov=(SIZES.counter_depth_in-SIZES.base_depth_in)/12,side=p.seating.side,so=p.seating.overhang_in/12;
  const legOv=(3.5+1.5)/12;
  const forward=Math.max(0,...p.elements.map(e=>e.forward_in??0))/12;
  const endOverhang=end=>p.ends[end]==='legs'?legOv:ov;
  const loX=-(side==='left'?so:endOverhang('left')),hiX=bw+(side==='right'?so:endOverhang('right')),loZ=-ov-forward,hiZ=bd+(side==='back'?so:ov);
  const cx=(loX+hiX)/2,cz=(-ov+hiZ)/2,centre=[p.at[0]+0,p.at[1]+0];
  const toPlan=(ix,iz)=>{const dx=ix-cx,dz=iz-cz;return [centre[0]+dx*along[0]+dz*inward[0]+0,centre[1]+dx*along[1]+dz*inward[1]+0];};
  return {room,level,floor,centre,along,inward,
    box:{lo:[0,0],hi:[bw,bd]},counter:{lo:[loX,loZ],hi:[hiX,hiZ]},
    footprint:[toPlan(loX,loZ),toPlan(hiX,loZ),toPlan(hiX,hiZ),toPlan(loX,hiZ)]};
}

export const islandFrame=floorPieceFrame;

// widths_in reserves footprints, including panels; an Auto opening is its share minus panels.
export function runSpan(building,run){
  if(floorPiece(run))return null;
  const widths=run.elements.map(e=>elementFootprintIn(run,e)),direction=run.host.side==='left'?-1:1;
  let start=run.at;
  if(['built_in','bath'].includes(run.kind)&&run.fill){
    const span=freeSpans(building,run.host.wall,run.host.side,run,true).find(([a,b])=>start>=a-EPS&&start<=b+EPS),[lo,hi]=span||[start,start];
    const shared=run.elements.map((e,i)=>'width_in' in e?null:i).filter(i=>i!==null),remaining=(hi-lo)*12-run.elements.reduce((n,e)=>n+('width_in' in e?elementFootprintIn(run,e):0),0);
    for(const i of shared)widths[i]=Math.max(0,remaining/shared.length);
    return {lo_ft:lo,hi_ft:hi,widths_in:widths};
  }
  const end=start+direction*widths.reduce((n,w)=>n+w,0)/12;
  let lo=Math.min(start,end),hi=Math.max(start,end);
  if((run.kind??'kitchen')==='kitchen'&&object(run.extension)){
    const extFt=(run.extension.length_in??EXTENSION_RANGE[2])/12;
    const [ea,eb]=run.extension.end==='start'?[start,start-direction*extFt]:[end,end+direction*extFt];
    lo=Math.min(lo,ea,eb);hi=Math.max(hi,ea,eb);
  }
  return {lo_ft:lo,hi_ft:hi,widths_in:widths};
}
export function runFrame(building,run){
  if(floorPiece(run))return null;
  const value=Object.fromEntries(Object.entries(run).filter(([k])=>[...FIELDS,'id'].includes(k)));
  if(recordError(value))return null;
  const p=kitchenRun(value),span=runSpan(building,value),start=value.host.side==='left'?span.hi_ft:span.lo_ft,f=wallFaceFrame(building,value.host,start,false,{outsideCorners:true});if(!f)return null;
  const line=wallFaceLine(building,value.host,{outsideCorners:true}),direction=value.host.side==='left'?-1:1;
  const elemStart=['built_in','bath'].includes(value.kind)&&value.fill?start:value.at;
  let cursor=elemStart;
  const elements=p.elements.map((e,index)=>{const end=cursor+direction*span.widths_in[index]/12,s={index,type:e.type,lo_ft:Math.min(cursor,end),hi_ft:Math.max(cursor,end)};cursor=end;return s;});
  let extension=null;
  if(p.kind==='kitchen'&&object(p.extension)){
    const extFt=p.extension.length_in/12;
    const [ea,eb]=p.extension.end==='start'?[elemStart,elemStart-direction*extFt]:[cursor,cursor+direction*extFt];
    extension={lo_ft:Math.min(ea,eb),hi_ft:Math.max(ea,eb)};
  }
  const left_ft=extension?Math.min(elemStart,cursor,extension.lo_ft):Math.min(elemStart,cursor);
  const right_ft=extension?Math.max(elemStart,cursor,extension.hi_ft):Math.max(elemStart,cursor);
  const width=right_ft-left_ft;
  const at=Math.max(line.start+EPS,Math.min(line.end-EPS,(left_ft+right_ft)/2)),probe=wallFaceFrame(building,value.host,at,false,{outsideCorners:true});
  if(probe?.room){f.room=probe.room;f.floor=probe.floor;}
  return {...f,line,start_ft:start,width_ft:width,left_ft,right_ft,elements,extension};
}
export function runError(building,run){
  const value=Object.fromEntries(Object.entries(run).filter(([k])=>[...FIELDS,'id'].includes(k))),error=recordError(value);if(error)return error;
  if(floorPiece(value))return islandFrame(building,value)?null:value.kind==='bath_floor'?'Put the tub on a room floor.':NO_ISLAND_ROOM;
  const f=runFrame(building,run);if(!f)return CHOOSE_WALL;if(!f.room)return NO_ROOM;
  const records=[...(building.runs||[]).filter(r=>r.id!==run.id),run];
  if(records.some(r=>Array.isArray(r.elements)&&r.elements.some(e=>e?.faces==='end'))){
    const probe={...building,runs:records};
    for(const c of runCorners(probe)){
      if(c.owner!==run.id&&c.other!==run.id)continue;
      for(const key of ['owner','other']){
        const n=records.find(r=>r.id===c[key]),end=c[key+'_end'];
        if(n.elements[end==='start'?0:n.elements.length-1].faces==='end')return "A turned pantry can't share a corner; turn the corner off or face it front.";
      }
    }
  }
  return null;
}
export function runSlideAt(run,frame,at){
  const fill=['built_in','bath'].includes(run.kind)&&run.fill,left=run.host.side==='left';
  const hasSpan=!fill&&Number.isFinite(run.at)&&Number.isFinite(frame.left_ft)&&Number.isFinite(frame.right_ft);
  const below=fill?0:hasSpan?run.at-frame.left_ft:(left?frame.width_ft:0);
  const above=fill?0:hasSpan?frame.right_ft-run.at:(left?0:frame.width_ft);
  const lo=frame.line.start+below,hi=frame.line.end-above;
  return Math.max(Math.min(lo,hi),Math.min(Math.max(lo,hi),at));
}
const name=e=>e.type==='base'&&e.variant==='drawers'?'Drawers':(ELEMENT_TYPES[e.type]||BUILT_IN_TYPES[e.type]||BATH_TYPES[e.type]).name;
// All consumers, including drawing, map intervals through the same face line.
export function lineSpan(line,wall,lo,hi,side=null){
  const e=line.walls.find(e=>e.wall===wall&&(side===null||e.side===side));if(!e)return null;
  const sign=e.reversed?-1:1,a=e.offset_ft+sign*lo,b=e.offset_ft+sign*hi;return [Math.min(a,b),Math.max(a,b)];
}
export const hostSpan=(line,r,lo,hi)=>object(r.host)&&['left','right'].includes(r.host.side)?lineSpan(line,r.host.wall,lo,hi,r.host.side):null;
export function faceWindows(line,building){
  return (building.openings||[]).filter(o=>!lost(o)&&o.kind==='window'&&Number.isFinite(o.at)).flatMap(o=>{const s=lineSpan(line,o.wall,o.at,o.at);return s?[s[0]]:[];});
}
function lineEnds(building,f){
  return [f.line.a_point,f.line.b_point];
}
const overlap=(a,b,c,d)=>Math.max(0,Math.min(b,d)-Math.max(a,c));
export const stackedBottom=(p,e)=>e.type==='fridge'?72:upperBottom(p,e);
export const upperBottom=(p,e)=>p.kind==='bath'?p.uppers.bottom_in:p.kind==='built_in'?(spec(p,e).top_in||0)+(['cabinet','glass','stacked'].includes(e.upper.type)?18:0):e.type==='fridge'&&e.variant==='bare'?SIZES.fridge_height_in:p.uppers.bottom_in;

// Physical wall sides, independent of the run's element ordering.
export function hoodCanopySides(p,f,s){
  return [f.elements.find(n=>Math.abs(n.hi_ft-s.lo_ft)<EPS),f.elements.find(n=>Math.abs(n.lo_ft-s.hi_ft)<EPS)]
    .map(n=>({element:n?.index??null,clear:!!n&&!TALL_KITCHEN_TYPES.includes(p.elements[n.index].type)}));
}

export function runUpperCuts(building,run,{counter=false}={}){
  if(run.kind==='bath')return [];
  const f=runFrame(building,run);if(!f)return [];
  const p=kitchenRun(run),out=[];
  for(const s of f.elements){
    const e=p.elements[s.index];if(e.upper.type==='none'||counter&&!e.upper.hutch)continue;
    let intervals=[[s.lo_ft,s.hi_ft]];
    if(p.kind==='kitchen'&&e.upper.type==='chimney_hood'){out.push({element:s.index,lo_ft:s.lo_ft,hi_ft:s.hi_ft});continue;}
    for(const o of building.openings||[]){
      if(lost(o)||o.kind!=='window'||!['at','width','head'].every(k=>Number.isFinite(o[k]))||o.head*12<=(f.floor-(f.level?.elevation||0))*12+(counter?SIZES.counter_top_in:upperBottom(p,e)))continue;
      const span=lineSpan(f.line,o.wall,o.at-o.width/2,o.at+o.width/2);if(!span)continue;
      const [lo,hi]=span;
      intervals=intervals.flatMap(([a,b])=>hi<=a+EPS||lo>=b-EPS?[[a,b]]:
        [[a,Math.min(b,lo)],[Math.max(a,hi),b]].filter(([a,b])=>b-a>=SIZES.minimum_upper_width_in/12-EPS));
    }
    for(const [a,b] of intervals)out.push({element:s.index,lo_ft:a,hi_ft:b});
  }
  return out;
}
export function runUpperMessages(building,run){
  if(run.kind==='bath')return [];
  const f=runFrame(building,run);if(!f)return [];
  const cuts=runUpperCuts(building,run),p=kitchenRun(run);
  return f.elements.filter(s=>p.elements[s.index].upper.type!=='none'&&cuts.filter(c=>c.element===s.index).reduce((v,c)=>v+c.hi_ft-c.lo_ft,0)<s.hi_ft-s.lo_ft-EPS).map(s=>`Upper over the ${name(p.elements[s.index]).toLowerCase()} stops at the window`);
}
const ends=(r,f)=>r.host.side==='left'?{start:f.right_ft,end:f.left_ft}:{start:f.left_ft,end:f.right_ft};
export const runDepth=r=>{if(r.kind==='bath_floor')return 32;if(r.kind==='bath')return Math.max((r.depth_in??21)+1,...(r.elements||[]).map(e=>bathElementDepth(r,e)));if(r.kind==='island')return r.form==='table'?(r.width_in??36):SIZES.base_depth_in+(r.faces==='both'?(r.back?.depth_in??24):0);if(r.kind!=='built_in')return SIZES.base_depth_in;const p=kitchenRun(r);return Math.max(0,...p.elements.map(e=>Math.max(elementDepthIn(p,e),e.upper.type!=='none'?upperDepthIn(e):0)));};
export const canOwnCorner=e=>e?.type==='base'&&e.width_in>=36;
// The beverage handle goes away from the nearer end; drag eligibility uses
// the same choice so crossing the wall midpoint rebuilds that handle.
export const applianceHandleRight=(run,frame,a,b)=>run.kind==='island'
  ?a<frame.box.hi[0]-b:a-frame.line.start<frame.line.end-b;
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1],cross=(a,b)=>a[0]*b[1]-a[1]*b[0];
const roundTenth=inches=>Math.round(inches*10)/10;
function ccw(poly){
  let area2=0;for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length];area2+=a[0]*b[1]-b[0]*a[1];}
  return area2<0?[...poly].reverse():poly;
}
export function wallRunFootprint(run,f){
  const forward=Math.max(0,...(run.elements||[]).map(e=>e.forward_in??0));
  const depth=(runDepth(run)+forward+((run.kind??'kitchen')==='kitchen'?SIZES.counter_depth_in-SIZES.base_depth_in:0))/12;
  return ccw([[f.left_ft,0],[f.right_ft,0],[f.right_ft,depth],[f.left_ft,depth]]
    .map(([at,d])=>[f.face[0]+f.along[0]*(at-f.start_ft)+f.inward[0]*d,f.face[1]+f.along[1]*(at-f.start_ft)+f.inward[1]*d]));
}
// Runs whose rendered fit can depend on this run's pose. Use the same host
// spans and counter footprints as runFit, including split wall face lines.
export function runOverlapNeighbours(building,run,frame=null,settledFrames=null){
  const island=floorPiece(run),f=frame||(island?islandFrame(building,run):runFrame(building,run));
  if(!f?.room)return [];
  const footprint=island?f.footprint:wallRunFootprint(run,f),out=[];
  for(const other of building.runs||[]){
    if(other.id===run.id||lost(other))continue;
    if(floorPiece(other)){
      const g=settledFrames?.get(other.id)||islandFrame(building,other);
      if(g?.room.level===f.room.level&&satOverlapFt(footprint,g.footprint)>EPS)out.push(other.id);
    }else if(!island&&hostSpan(f.line,other,0,0)){
      const g=settledFrames?.get(other.id)||runFrame(building,other),span=g&&hostSpan(f.line,other,g.left_ft,g.right_ft);
      if(span&&span[1]>=f.left_ft-EPS&&span[0]<=f.right_ft+EPS)out.push(other.id);
    }
  }
  return out;
}
function fireplaceFootprint(building,fp){
  if(lost(fp)||!Number.isFinite(fp.at))return null;
  const placement=fp.placement==='flush'?'flush':'breast',parsed=porchFireplace(fp),depth=placement==='breast'?parsed.depth_ft:0;
  if(depth<=EPS)return null;
  const f=wallFaceFrame(building,fp.host,fp.at);if(!f)return null;
  const half=parsed.width_ft/2;
  const pts=[[-half,0],[half,0],[half,depth],[-half,depth]]
    .map(([u,d])=>[f.face[0]+f.along[0]*u+f.inward[0]*d,f.face[1]+f.along[1]*u+f.inward[1]*d]);
  return [f.wall.level,ccw(pts)];
}
export function satOverlapFt(polyA,polyB){
  let minOv=Infinity;
  for(const poly of [polyA,polyB])for(let i=0;i<poly.length;i++){
    const a=poly[i],b=poly[(i+1)%poly.length],ex=b[0]-a[0],ey=b[1]-a[1],len=Math.hypot(ex,ey);
    if(len<=EPS)continue;
    const nx=-ey/len,ny=ex/len;
    const pa=polyA.map(p=>p[0]*nx+p[1]*ny),pb=polyB.map(p=>p[0]*nx+p[1]*ny);
    const ov=Math.min(Math.max(...pa),Math.max(...pb))-Math.max(Math.min(...pa),Math.min(...pb));
    if(ov<=EPS)return 0;
    if(ov<minOv)minOv=ov;
  }
  return Number.isFinite(minOv)?minOv:0;
}
const polyDist=(poly,p)=>Math.min(...poly.map((a,i)=>segDist(p,a,poly[(i+1)%poly.length])));
function segIntersectT(a,b,c,d){
  const rx=b[0]-a[0],ry=b[1]-a[1],sx=d[0]-c[0],sy=d[1]-c[1],denom=rx*sy-ry*sx;
  if(Math.abs(denom)<=1e-12)return null;
  const qpx=c[0]-a[0],qpy=c[1]-a[1],t=(qpx*sy-qpy*sx)/denom,u=(qpx*ry-qpy*rx)/denom;
  return t>EPS&&t<1-EPS&&u>=-EPS&&u<=1+EPS?t:null;
}
function clipStripMinV(poly,origin,edgeDir,out,length){
  let pts=poly.map(p=>[(p[0]-origin[0])*edgeDir[0]+(p[1]-origin[1])*edgeDir[1],
    (p[0]-origin[0])*out[0]+(p[1]-origin[1])*out[1]]);
  for(const [bound,sign] of [[0,1],[length,-1]]){
    const clipped=[];
    for(let i=0;i<pts.length;i++){
      const a=pts[i],b=pts[(i+1)%pts.length],da=sign*(a[0]-bound),db=sign*(b[0]-bound);
      if(da>=-EPS)clipped.push(a);
      if((da<-EPS&&db>EPS)||(da>EPS&&db<-EPS)){const t=da/(da-db);clipped.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]);}
    }
    pts=clipped;if(!pts.length)return null;
  }
  const us=pts.map(p=>p[0]);if(Math.max(...us)-Math.min(...us)<=EPS)return null;
  const vs=pts.map(p=>p[1]);if(Math.max(...vs)<=-EPS)return null;
  const mv=Math.min(...vs);return mv<=EPS?0:mv;
}
function islandFit(building,run){
  const f=islandFrame(building,run);if(!f)return [];
  const parsed=kitchenRun(run),issues=[],poly=f.room.polygon||[],fp=f.footprint,levelId=f.room.level;
  const noun=parsed.kind==='bath_floor'?'tub':parsed.form==='table'?'table':'island',title=noun[0].toUpperCase()+noun.slice(1);
  if(parsed.back?.elements){
    const span=islandBackSpan(parsed),delta=parsed.back.elements.reduce((n,e)=>n+elementFootprintIn(parsed,e),0)-span.width;
    const space=['left','right'].some(side=>storageEnd(parsed.ends[side]))?'space between the end cabinets':'island box';
    if(Math.abs(delta)>=.05){const inches=roundTenth(Math.abs(delta));issues.push({element:null,kind:delta>0?'overrun':'underfill',overrun_in:inches,message:`Back row ${delta>0?'runs':'is'} ${inches} in ${delta>0?'past':'short of'} the ${space}.`});}
  }
  if(parsed.kind==='island'&&parsed.form!=='table'){
    const needed=['left','right'].filter(side=>storageEnd(parsed.ends[side])).length*(parsed.ends.depth_in??12)-parsed.elements.reduce((n,e)=>n+elementFootprintIn(parsed,e),0);
    if(needed>=.05){const inches=roundTenth(needed);issues.push({element:null,kind:'end',overrun_in:inches,message:`End cabinets need ${inches} in more island length.`});}
    if(parsed.faces==='both'&&-needed>EPS&&-needed<6-EPS)issues.push({element:null,kind:'end',message:'The space between the end cabinets is under 6 in; no back cabinet fits.'});
  }
  if(parsed.kind==='island'&&parsed.form!=='table')for(const side of ['left','right']){
    const zoneEnd=parsed.faces==='both'&&parsed.seating.side!=='back'?f.box.hi[1]:f.counter.hi[1];
    if(storageEnd(parsed.ends[side])&&zoneEnd-SIZES.base_depth_in/12-(parsed.faces==='front'?.75/12:0)<9/12-EPS)issues.push({element:null,kind:'end',message:`No room behind the front run for the ${side} end cabinet; it needs 9 in of counter overhang.`});
  }
  let hasRoomIssue=false;
  if(poly.length>=3){
    let outFt=Math.max(...fp.map(p=>polyDist(poly,p)<=EPS||contains(poly,p)?0:polyDist(poly,p)));
    if(outFt<=EPS){
      for(let i=0;i<fp.length;i++){
        const a=fp[i],b=fp[(i+1)%fp.length],ts=[0,1];
        for(let j=0;j<poly.length;j++){const t=segIntersectT(a,b,poly[j],poly[(j+1)%poly.length]);if(t!==null)ts.push(t);}
        ts.sort((x,y)=>x-y);
        for(let k=0;k<ts.length-1;k++){
          const mid=[a[0]+(b[0]-a[0])*(ts[k]+ts[k+1])/2,a[1]+(b[1]-a[1])*(ts[k]+ts[k+1])/2];
          if(!contains(poly,mid)){const d=polyDist(poly,mid);if(d>outFt)outFt=d;}
        }
      }
    }
    if(outFt*12>=.05){
      hasRoomIssue=true;
      const inches=roundTenth(outFt*12);
      issues.push({element:null,kind:'room',overrun_in:inches,message:`${title} runs ${inches} in outside the room.`});
    }
  }
  const xs=fp.map(p=>p[0]),ys=fp.map(p=>p[1]);
  const wallBounds=[Math.min(...xs)-10,Math.min(...ys)-10,Math.max(...xs)+10,Math.max(...ys)+10];
  const wallRects=wallFaceRects(building,levelId,wallBounds),walkwayObstacles=[...wallRects];
  if(!hasRoomIssue)for(const rect of wallRects){
    const ov=satOverlapFt(fp,rect)*12;
    if(ov>=.05){const inches=roundTenth(ov);issues.push({element:null,kind:'overlap',overrun_in:inches,message:`${title} overlaps a wall by ${inches} in.`});}
  }
  for(const other of building.runs||[]){
    if(other===run||(run.id!=null&&other.id===run.id)||lost(other))continue;
    if(floorPiece(other)){
      const g=islandFrame(building,other);if(!g||g.room.level!==levelId)continue;
      const obs=g.footprint;walkwayObstacles.push(obs);
      const ov=satOverlapFt(fp,obs)*12;
      if(ov>=.05){const inches=roundTenth(ov);issues.push({element:null,kind:'overlap',overrun_in:inches,message:`${title} overlaps ${other.kind==='bath_floor'?'another tub':other.form==='table'?'another table':'another island'} by ${inches} in.`});}
    }else{
      const g=runFrame(building,other);if(!g||g.wall.level!==levelId)continue;
      const obs=wallRunFootprint(other,g);walkwayObstacles.push(obs);
      const ov=satOverlapFt(fp,obs)*12;
      if(ov>=(parsed.form==='table'&&(other.kind??'kitchen')==='kitchen'?.25+EPS:.05)){const inches=roundTenth(ov),label=other.kind==='built_in'?'a built-in':other.kind==='bath'?'a bathroom run':'a kitchen run';issues.push({element:null,kind:'overlap',overrun_in:inches,message:`${title} overlaps ${label} by ${inches} in.`});}
    }
  }
  for(const other of building.fireplaces||[]){
    const res=fireplaceFootprint(building,other);if(!res||res[0]!==levelId)continue;
    const ov=satOverlapFt(fp,res[1])*12;
    if(ov>=.05){const inches=roundTenth(ov);issues.push({element:null,kind:'overlap',overrun_in:inches,message:`${title} overlaps a fireplace by ${inches} in.`});}
  }
  if(parsed.kind==='bath_floor')return issues;
  const [p0,p1,,p3]=fp,{along,inward}=f,cw=f.counter.hi[0]-f.counter.lo[0],cd=f.counter.hi[1]-f.counter.lo[1];
  const sides=[['front',p0,along,[-inward[0],-inward[1]],cw],['back',p3,along,inward,cw],
    ['left',p0,inward,[-along[0],-along[1]],cd],['right',p1,inward,along,cd]];
  for(const [sideName,origin,edgeDir,out,length] of sides){
    let best=null;
    for(const obs of walkwayObstacles){const d=clipStripMinV(obs,origin,edgeDir,out,length);if(d!==null&&(best===null||d<best))best=d;}
    if(best===null)continue;
    // clipStripMinV never goes negative (penetration clamps to 0); the SAT pass above reports overlap.
    const gapIn=best*12;if(gapIn>=0&&gapIn<=PENINSULA_GAP_IN+1e-4)continue;
    const overrun=WALKWAY_MIN_IN-gapIn;
    if(overrun>=.05){
      const overrunR=roundTenth(overrun),gapR=roundTenth(WALKWAY_MIN_IN-overrunR);
      issues.push({element:null,kind:'walkway',overrun_in:overrunR,message:`Walkway ${WALKWAY_SIDES[sideName]} the ${noun} is ${gapR} in; ${WALKWAY_MIN_IN} in is the usual minimum.`});
    }
  }
  return issues;
}
function cornerPairs(building,includeButts=false,involving=null,settledFrames=null){
  const frames=(building.runs||[]).filter(r=>!lost(r)&&!floorPiece(r)&&typeof r.id==='string'&&/^run:[0-9]+$/.test(r.id)).map(r=>[r,settledFrames?.get(r.id)||runFrame(building,r)]).filter(([,f])=>f?.room).sort(([a],[b])=>Number(a.id.split(':')[1])-Number(b.id.split(':')[1])),out=[];
  for(let i=0;i<frames.length;i++)for(const [other,g] of frames.slice(i+1)){
    const [owner,f]=frames[i];
    if(involving&&owner.id!==involving&&other.id!==involving)continue;
    if(f.wall.id===g.wall.id||f.room.id!==g.room.id||f.wall.level!==g.wall.level||Math.abs(cross(f.along,g.along))<1e-4)continue;
    const d=g.face.map((v,j)=>v-f.face[j]),t=cross(d,g.along)/cross(f.along,g.along),corner=f.face.map((v,j)=>v+t*f.along[j]);
    const u=dot(corner.map((v,j)=>v-g.face[j]),g.along),af=ends(owner,f).start+t,ag=ends(other,g).start+u;
    const [distance,fi,gi]=lineEnds(building,f).flatMap((p,fi)=>lineEnds(building,g).map((q,gi)=>[Math.hypot(p[0]-q[0],p[1]-q[1]),fi,gi])).sort((a,b)=>a[0]-b[0])[0];
    if(distance>EPS)continue;
    const interiorF=f.along.map(v=>v*(fi===0?1:-1)),interiorG=g.along.map(v=>v*(gi===0?1:-1));
    if(dot(f.inward,interiorG)<=EPS||dot(g.inward,interiorF)<=EPS)continue;
    const [ef,of]=Object.entries(ends(owner,f)).sort((a,b)=>Math.abs(a[1]-af)-Math.abs(b[1]-af))[0],
      [eg,og]=Object.entries(ends(other,g)).sort((a,b)=>Math.abs(a[1]-ag)-Math.abs(b[1]-ag))[0],
      roomward=(og-ag)*(dot(f.inward,g.along)>0?1:-1);
    if(Math.abs(of-af)>1/12+EPS||roomward<-1/12-EPS||roomward>runDepth(owner)/12+1/12+EPS)continue;
    if(['built_in','bath'].includes(owner.kind)||['built_in','bath'].includes(other.kind)){
      if(includeButts)out.push({owner:owner.id,owner_end:ef,other:other.id,other_end:eg,corner,butt:true});continue;
    }
    const elemW=fr=>fr.elements.reduce((n,s)=>n+s.hi_ft-s.lo_ft,0);
    let style=kitchenRun(owner).corners[ef];if(style==='lazy_susan'&&Math.min(elemW(f),elemW(g))<3-EPS)style='blind';
    out.push({owner:owner.id,owner_end:ef,other:other.id,other_end:eg,corner,style});
  }
  return out;
}
export function runCorners(building,{butts=false,involving=null,settledFrames=null}={}){return cornerPairs(building,Boolean(butts),involving,settledFrames);}
export function runFit(building,run,corners=null,{buttsIncluded=false,plan=null}={}){
  if(floorPiece(run))return islandFit(building,run);
  const f=runFrame(building,run);if(!f?.room)return [];
  const p=kitchenRun(run),issues=[],cornerSpans=[];
  if(corners==null)corners=runCorners(building,{butts:true});
  else if(!buttsIncluded&&(building.runs||[]).some(r=>['built_in','bath'].includes(r.kind)&&!lost(r))&&!corners.some(p=>p.butt))corners=[...corners,...cornerPairs(building,true).filter(p=>p.butt)];
  const cornerOwners=new Set(corners.filter(c=>c.other===run.id).map(c=>c.owner));
  const otherFrames=(building.runs||[]).filter(r=>!lost(r)&&!floorPiece(r)&&r.id!==run.id&&(cornerOwners.has(r.id)||hostSpan(f.line,r,0,0))).map(r=>[r,runFrame(building,r)]);
  const runSpans=otherFrames.flatMap(([r,g])=>{const span=g&&hostSpan(f.line,r,g.left_ft,g.right_ft);return span?[span]:[];});
  const openingSpans=[];
  for(const o of building.openings||[]){
    if(lost(o)||!['at','width'].every(k=>Number.isFinite(o[k]))||o.kind==='window'&&!Number.isFinite(o.sill))continue;
    const span=lineSpan(f.line,o.wall,o.at-o.width/2,o.at+o.width/2);if(span)openingSpans.push([o,span]);
  }
  const fireplaceSpans=[];
  for(const other of building.fireplaces||[]){
    if(lost(other)||!Number.isFinite(other.at))continue;
    const half=porchFireplace(other).width_ft/2,span=hostSpan(f.line,other,other.at-half,other.at+half);if(span)fireplaceSpans.push(span);
  }
  for(const pair of corners){
    if(pair.owner===run.id&&!pair.butt){
      if(p.extension&&p.extension.end===pair.owner_end)issues.push({element:null,kind:'corner',overrun_in:0,message:"Counter extension can't turn the corner; end the run with a base cabinet 36 in or wider."});
      else{
        const element=pair.owner_end==='start'?0:p.elements.length-1;
        if(!canOwnCorner(p.elements[element]))issues.push({element,kind:'corner',overrun_in:0,message:`${name(p.elements[element])} can't turn the corner; end the run with a base cabinet 36 in or wider.`});
      }
    }
    if(pair.other!==run.id)continue;
    const [owner,ownerFrame]=otherFrames.find(([r])=>r.id===pair.owner)||[];if(!ownerFrame?.room)continue;
    const ownerParsed=kitchenRun(owner),elements=ownerParsed.elements;
    if(!pair.butt&&((ownerParsed.extension&&ownerParsed.extension.end===pair.owner_end)||!canOwnCorner(elements[pair.owner_end==='start'?0:elements.length-1])))continue;
    const at=ends(run,f).start+dot(pair.corner.map((v,j)=>v-f.face[j]),f.along),toward=(dot(ownerFrame.inward,f.along)>0?1:-1)*runDepth(owner)/12;
    cornerSpans.push([Math.min(at,at+toward),Math.max(at,at+toward),Boolean(pair.butt)]);
  }
  const add=(element,kind,inches,words)=>{if(inches<.05)return;inches=roundTenth(inches);const label=element===null?'Counter extension':name(p.elements[element]);issues.push({element,kind,overrun_in:inches,message:`${label} ${words.replace('{inches}',String(inches))}`});};
  let ceiling=f.room.flat_ceiling!==false?f.room.ceiling:null;if(!Number.isFinite(ceiling))ceiling=f.level?.ceiling;
  const ceilingIn=Number.isFinite(ceiling)?((f.level?.elevation||0)+ceiling-f.floor)*12:null;
  const bath=p.kind==='bath',built=p.kind==='built_in',builtTop=built?runTop(building,run).top_in:null;
  const wetTop=bath?(runTop(building,run)?.top_in??108):108;
  const kitchenCeiling=!built&&p.elements.some(e=>['stacked','chimney_hood'].includes(e.upper.type))?runTop(building,{...run,top:'ceiling'}).top_in:null;
  const ceilingLimit=built?(object(run.top)?runTop(building,{...run,top:'ceiling'}).top_in:builtTop):ceilingIn;
  if((built||bath)&&run.fill){
    const free=freeSpans(building,run.host.wall,run.host.side,run,true).find(([a,b])=>run.at>=a-EPS&&run.at<=b+EPS);
    if(!free)issues.push({element:0,kind:'fill',overrun_in:0,message:bath?'No free span at the bathroom position.':'No free span at the built-in position.'});
    else add(0,'fill',f.width_ft*12-(free[1]-free[0])*12,'needs {inches} in more free space.');
    for(const s of f.elements)if(!('width_in' in run.elements[s.index])){
      const e=p.elements[s.index],minimum=e.type==='laundry'?laundryMinimumIn(e):spec(p,e).width_in[0];
      const opening=(s.hi_ft-s.lo_ft)*12-(elementFootprintIn(p,{...e,width_in:0}));
      add(s.index,'fill',minimum-opening,'needs {inches} in more width to reach its minimum.');
      if(e.type==='laundry'&&e.variant==='single')add(s.index,'fill',opening-36,'exceeds its maximum width by {inches} in.');
    }
  }
  for(const s of f.elements){
    const i=s.index,e=p.elements[i],lo=s.lo_ft,hi=s.hi_ft;
    if(bath&&e.upper.type==='mirror'&&e.upper.lights){
      const entities=new Set(e.upper.lights.ids.map((_,j)=>lightEntity(e.upper.lights,j))),seen=new Set();
      for(const other of plan?.buildings||[building])for(const r of other.runs||[]){
        if(r.kind!=='bath'||['ghost','proposal'].includes(r.state))continue;
        const room=runFrame(other,r)?.room;
        if(!room||other.id===building.id&&room.id===f.room?.id)continue;
        if((r.elements||[]).some(e=>e.upper?.type==='mirror'&&e.upper.lights?.ids.some((_,j)=>entities.has(lightEntity(e.upper.lights,j))))){
          const key=JSON.stringify([other.id,room.id]);if(seen.has(key))continue;seen.add(key);
          issues.push({element:i,kind:'switch_share',message:`These lights share a switch with ${room.name||room.id}.`});
        }
      }
    }
    if(bath&&e.upper.type==='mirror'&&e.upper.lights&&Math.max(lo,f.line.start)+3/12>Math.min(hi,f.line.end)-3/12)
      issues.push({element:i,kind:'lights',message:'The mirror lights cannot be placed; move the mirror inside the wall.'});
    if(bath&&bathUpperBelowBacksplash(p,e))
      issues.push({element:i,kind:'uppers',message:'The mirror starts below the backsplash. Raise the uppers bottom.'});
    if(bath&&e.upper.lights?.style==='pendants'&&ceilingIn!==null){
      const target=Math.max(70,p.uppers.bottom_in+(e.upper.height_in??30)-4);
      if(ceilingIn-target<pendantMinDrop()*12)issues.push({element:i,kind:'lights',message:'Ceiling too low for the pendant shade target; using the minimum safe drop.'});
    }
    if(e.upper.type==='microwave'){
      const h=e.upper.height_in??17;
      for(const [bad,message] of [[p.uppers.bottom_in+h<66,MICROWAVE_MESSAGES[0]],
        [p.uppers.height_in-h<10,MICROWAVE_MESSAGES[1]],[Math.abs(e.width_in-30)>EPS,MICROWAVE_MESSAGES[2]]])
        if(bad)issues.push({kind:'microwave',element:i,message});
    }
    add(i,'wall_end',Math.max(f.line.start-lo,hi-f.line.end,0)*12,'runs {inches} in past the wall end.');
    const tall=['oven_tower','pantry','wine_column'].includes(e.type)||e.type==='fridge'&&e.variant==='panel',base=!['oven_tower','pantry','fridge','wine_column'].includes(e.type);
    let top=tall||e.upper.type!=='none'?(built?builtTop:p.uppers.bottom_in+p.uppers.height_in):e.type==='fridge'?SIZES.fridge_height_in:SIZES.counter_top_in+SIZES.counter_thickness_in;
    if(p.style.crown&&(tall||e.upper.type!=='none'))top+=SIZES.crown_in;
    if(e.type==='fridge'&&e.variant==='bare')top=Math.max(top,SIZES.fridge_height_in);
    if(!built){
      if(e.upper.type==='chimney_hood'||e.upper.type==='filler'&&[p.elements[i-1],p.elements[i+1]].some(e=>e?.upper.type==='stacked'))top=kitchenCeiling;
      if(e.upper.type==='floating_shelf')top=upperBottom(p,e)+18+(e.type==='fridge'?2:0);
      if(e.upper.type==='chimney_hood')for(const side of hoodCanopySides(p,f,s))if(!side.clear)
        issues.push({element:i,kind:side.element===null?'run':'corner',overrun_in:3,message:'The hood canopy needs 3 in beside it.'});
    }
    let lowerTop=null;
    if(built){lowerTop=spec(p,e).top_in??builtTop;if(e.type==='hook_rail')lowerTop=HOOK_RAIL_BAND_IN[1];top=e.upper.type!=='none'?builtTop:lowerTop;}
    if(bath)top=bathElementTop(p,e,wetTop);
    for(const [o,span] of openingSpans){
      const hit=overlap(lo,hi,...span);if(hit<=EPS)continue;
      if(o.kind!=='window')add(i,'door',hit*12,'overlaps a door by {inches} in.');
      else if(bath){
        const off=(f.floor-(f.level?.elevation||0))*12,sill=o.sill*12-off,head=(o.head??Infinity)*12-off;
        if(bathBands(p,e,wetTop).some(([a,b])=>b>sill+EPS&&a<head-EPS))add(i,'window',hit*12,'crosses a window by {inches} in.');
      }else if(built){
        const sill=o.sill*12-(f.floor-(f.level?.elevation||0))*12,head=(o.head??Infinity)*12-(f.floor-(f.level?.elevation||0))*12;
        const lowerBottom=e.type==='hook_rail'?HOOK_RAIL_BAND_IN[0]:0;
        if(lowerTop>sill+EPS&&head>lowerBottom+EPS){
          if(['tall','bookcase','filler'].includes(e.type)||e.type==='laundry'&&e.variant==='stacked')add(i,'window',hit*12,'crosses a window by {inches} in.');
          else add(i,'sill',lowerTop-sill,'needs a window sill {inches} in higher.');
        }
      }else{
        if(base)add(i,'sill',SIZES.counter_top_in+SIZES.counter_thickness_in+(f.floor-(f.level?.elevation||0))*12-o.sill*12,'needs a window sill {inches} in higher.');
        const offset=(f.floor-(f.level?.elevation||0))*12;
        if(e.upper.type==='chimney_hood'&&(o.head??Infinity)*12>offset+66&&o.sill*12<offset+kitchenCeiling)add(i,'window',hit*12,'crosses a window by {inches} in.');
      }
    }
    if(!built&&e.upper.type==='stacked'){
      add(i,'ceiling',stackedBottom(p,e)+24-kitchenCeiling,'needs a ceiling {inches} in higher.');
      if(e.type==='oven_tower'||e.type==='wine_column'&&e.model){
        const nominal=e.type==='wine_column'||e.variant==='double_oven'?84:72;
        const split=kitchenCeiling-Math.min(18,(kitchenCeiling-p.uppers.bottom_in)/3),deficit=nominal-split;
        // Raising the ceiling also moves the split: report the ceiling rise
        // that actually clears the appliance, rather than its split shortfall.
        if(deficit>EPS){const inches=Math.ceil(nominal+Math.min(18,(nominal-p.uppers.bottom_in)/2)-kitchenCeiling-EPS),subject=e.type==='oven_tower'?'ovens':'wine column';issues.push({element:i,kind:'ceiling',overrun_in:inches,appliance:true,message:`${name(e)} needs a ceiling ${inches} in higher for its ${subject}.`});}
      }
    }
    else if(!built&&e.upper.type==='chimney_hood')add(i,'ceiling',83-kitchenCeiling,'needs a ceiling {inches} in higher.');
    else if(ceilingLimit!==null)add(i,'ceiling',Math.max(top,built&&object(run.top)?builtTop:top)-ceilingLimit,'passes the ceiling by {inches} in.');
    for(const span of fireplaceSpans)add(i,'fireplace',overlap(lo,hi,...span)*12,'overlaps a fireplace by {inches} in.');
    for(const span of runSpans)add(i,'run',overlap(lo,hi,...span)*12,'overlaps another run by {inches} in.');
    for(const [a,b,butt] of cornerSpans)add(i,'corner',overlap(lo,hi,a,b)*12,butt?'overlaps the corner run by {inches} in.':'overlaps the corner cabinet by {inches} in.');
  }
  if(f.extension){
    const {lo_ft:lo,hi_ft:hi}=f.extension;
    add(null,'wall_end',Math.max(f.line.start-lo,hi-f.line.end,0)*12,'runs {inches} in past the wall end.');
    for(const [o,span] of openingSpans)if(o.kind!=='window')add(null,'door',overlap(lo,hi,...span)*12,'overlaps a door by {inches} in.');
    for(const span of fireplaceSpans)add(null,'fireplace',overlap(lo,hi,...span)*12,'overlaps a fireplace by {inches} in.');
    for(const span of runSpans)add(null,'run',overlap(lo,hi,...span)*12,'overlaps another run by {inches} in.');
    for(const [a,b,butt] of cornerSpans)add(null,'corner',overlap(lo,hi,a,b)*12,butt?'overlaps the corner run by {inches} in.':'overlaps the corner cabinet by {inches} in.');
  }
  if(bath)issues.push(...bathClearance(building,run,p,f));
  return issues;
}
export const bathElementDepth=(p,e)=>e.type==='toilet'?(e.variant==='wall_hung'?22:28):e.type==='tub'?(e.depth_in??30):e.type==='shower'?(e.depth_in??36):(p.depth_in??21)+1;
export function bathBands(p,e,wetTop=108){
  if(e.type==='tub')return [[0,e.variant==='drop_in'?34:84]];
  if(e.type==='shower')return [[0,wetTop]];
  const bands=e.type==='toilet'?[[0,e.variant==='wall_hung'?48:30]]:e.type==='tower'?[[e.variant==='floor'?0:p.counter_in,p.uppers.top_in]]:[[e.variant==='floating'?12:0,p.counter_in+4]];
  if(['mirror','medicine'].includes(e.upper.type))bands.push([p.uppers.bottom_in,p.uppers.bottom_in+e.upper.height_in]);
  if(e.upper.type==='shelf')bands.push([p.uppers.bottom_in+18,p.uppers.bottom_in+19.5]);
  return bands;
}
export const bathElementTop=(p,e,wetTop=108)=>Math.max(...bathBands(p,e,wetTop).map(b=>b[1]));
// Insets are at most 0.5 in, so width-4 binds; the interior term documents the glass and tile insets.
export function showerDoorIn(s,f){
  const width=(s.hi_ft-s.lo_ft)*12;
  const left=Math.abs(s.lo_ft-f.line.start)<=1/12+EPS?.5:.375;
  const right=Math.abs(s.hi_ft-f.line.end)<=1/12+EPS?.5:.375;
  return Math.min(width-4,30,width-left-right-2);
}
// Placement and collision extents in inches, shared by fit and the part builder.
export function showerLayout(e,s,f){
  const tiled=wall=>wall==='back'||wall==='left'&&Math.abs(s.lo_ft-f.line.start)<=1/12+EPS||wall==='right'&&Math.abs(s.hi_ft-f.line.end)<=1/12+EPS;
  const left=s.lo_ft*12+(tiled('left')?.5:.375),right=s.hi_ft*12-(tiled('right')?.5:.375),back=.5,front=(e.depth_in??36)-.375;
  const fixtures=(e.fixtures||[]).map((v,index)=>({...v,index})).filter(v=>v.wall==='ceiling'||tiled(v.wall)).map(v=>{
    const length=v.wall==='back'?right-left:front-back,at=Math.max(4,Math.min(length-4,v.at_in??length/2));
    const x=v.wall==='back'?left+at:v.wall==='ceiling'?(left+right)/2:v.wall==='left'?left:right,z=v.wall==='back'?back:back+at;
    const extent={head:[3,77,83],handheld:[3,30,68],body_spray:[1,35,53],rain:[6,0,0]}[v.kind];
    return {...v,at,x,z,extent};
  });
  const valves=[];
  for(const v of fixtures)if(v.kind==='valve'||['head','handheld'].includes(v.kind)&&!valves.some(o=>o.kind!=='valve'&&o.wall===v.wall&&Math.abs(o.at-v.at)<=8+EPS))valves.push(v);
  const overlaps=['back','left','right','ceiling'].filter(wall=>fixtures.some((v,i)=>v.wall===wall&&v.extent&&fixtures.slice(i+1).some(o=>o.wall===wall&&o.extent&&Math.abs(v.at-o.at)<v.extent[0]+o.extent[0]-EPS&&(wall==='ceiling'||Math.min(v.extent[2],o.extent[2])-Math.max(v.extent[1],o.extent[1])>EPS))));
  return {left,right,back,front,tiled,fixtures,valves,overlaps};
}
function bathClearance(building,run,p,f){
  const obstacles=[...wallFaceRects(building,f.room.level)];
  for(const other of building.runs||[]){
    if(other.id===run.id||lost(other))continue;
    if(floorPiece(other)){const g=islandFrame(building,other);if(g?.room.level===f.room.level)obstacles.push(g.footprint);}
    else{const g=runFrame(building,other);if(g?.room?.level===f.room.level)obstacles.push(wallRunFootprint(other,g));}
  }
  for(const fp of building.fireplaces||[])if(!lost(fp)){const hit=fireplaceFootprint(building,fp);if(hit&&hit[0]===f.room.level)obstacles.push(hit[1]);}
  return f.elements.flatMap(s=>{
    const e=p.elements[s.index],issues=[],depth=bathElementDepth(p,e),width=(s.hi_ft-s.lo_ft)*12;
    const front=f.face.map((v,j)=>v+(s.lo_ft-f.start_ft)*f.along[j]+depth/12*f.inward[j]);
    const ds=obstacles.map(poly=>clipStripMinV(poly,front,f.along,f.inward,width/12)).filter(d=>d!==null);
    const warn=message=>issues.push({element:s.index,kind:'clearance',message});
    if(['vanity','vessel_vanity','knee','toilet'].includes(e.type)&&ds.some(d=>d*12<21-EPS))warn(e.type==='toilet'?'Under 21 in of space in front of the toilet.':'Under 21 in of space in front of the vanity.');
    if(e.type==='shower'&&(e.variant!=='walk_in'||e.front==='door')){
      const swing=showerDoorIn(s,f);
      if(ds.some(d=>d*12<swing-EPS))warn(`The shower door needs ${roundTenth(swing)} in to swing open.`);
    }
    if(e.type==='shower'){
      const layout=showerLayout(e,s,f);
      if(e.bench){
        if(!layout.tiled(e.bench.wall))issues.push({element:s.index,kind:'bench',message:'A bench needs a tiled wall; that side is glass.'});
        else if((e.bench.wall==='back'?layout.front-layout.back:layout.right-layout.left)-(e.bench.depth_in??15)<24-EPS)warn('The bench leaves under 24 in to stand.');
      }
      if((e.fixtures||[]).some(v=>v.wall!=='ceiling'&&!layout.tiled(v.wall)))issues.push({element:s.index,kind:'fixture',message:'A fixture needs a tiled wall; that side is glass.'});
      for(const wall of layout.overlaps)warn(`Two fixtures overlap on the ${wall} wall.`);
    }
    if(e.type==='toilet'){
      if(e.variant==='wall_hung'&&e.upper.type==='medicine'&&p.uppers.bottom_in<46-EPS&&p.uppers.bottom_in+e.upper.height_in>40+EPS)
        warn('The medicine cabinet covers the flush plate.');
      const center=(s.lo_ft+s.hi_ft)/2,origin=front.map((v,j)=>v+width/24*f.along[j]);
      let side=false;
      for(const sign of [-1,1]){
        const sideObstacles=obstacles.filter(poly=>poly.every(pt=>pt.reduce((n,v,j)=>n+(v-origin[j])*f.along[j]*sign,0)>=-EPS));
        const distances=sideObstacles.map(poly=>clipStripMinV(poly,origin,f.inward,f.along.map(v=>v*sign),21/12));
        if(distances.some(d=>d!==null&&d*12<15-EPS))side=true;
      }
      for(const other of f.elements){
        const n=p.elements[other.index];if(other.index===s.index||!['tub','shower','tower','vanity','vessel_vanity'].includes(n.type))continue;
        // Vanities are already deeper than the counter; taller than 34 in is the meaningful gate.
        if(bathElementDepth(p,n)<=p.depth_in+EPS||bathElementTop(p,n)<=34+EPS)continue;
        if(Math.max(other.lo_ft-center,center-other.hi_ft,0)*12<15-EPS)side=true;
      }
      if(side)warn('Under 15 in from the toilet centre to the side.');
    }
    return issues;
  });
}
export function bathPreset(building,wall,side,name,at=null){
  if(!BATH_PRESETS.includes(name))return 'Choose single_vanity, double_vanity, vanity_tower, toilet, alcove_tub, walk_in_shower or tub_shower.';
  const elements=name==='double_vanity'?[{type:'vanity',width_in:72,sinks:2,upper:{type:'mirror',width_in:68}}]
    :name==='vanity_tower'?[{type:'vanity',width_in:48},{type:'tower',width_in:18}]
    :name==='toilet'?[{type:'toilet',width_in:30}]:name==='walk_in_shower'?[{type:'shower',width_in:48,variant:'walk_in'}]
    :['alcove_tub','tub_shower'].includes(name)?[{type:'tub',width_in:60,...(name==='tub_shower'?{shower:'glass'}:{})}]:[{type:'vanity',width_in:36}];
  const width=elements.reduce((n,e)=>n+e.width_in,0)/12;
  const r={kind:'bath',host:{wall,side},at:at??defaultRunAt(building,wall,side,width)??0,elements};
  const err=recordError(r)||runError(building,r);return err||[r];
}
function freeSpans(building,wall,side,exclude=null,ignoreFill=false){
  const f=wallFaceLine(building,{wall,side},{outsideCorners:true});if(!f)return [];
  const blocked=[];
  for(const o of building.openings||[])if(!lost(o)&&o.kind!=='window'&&['at','width'].every(k=>Number.isFinite(o[k]))){const span=lineSpan(f,o.wall,o.at-o.width/2,o.at+o.width/2);if(span)blocked.push(span);}
  for(const o of building.fireplaces||[])if(!lost(o)&&Number.isFinite(o.at)){const half=porchFireplace(o).width_ft/2,span=hostSpan(f,o,o.at-half,o.at+half);if(span)blocked.push(span);}
  for(const o of building.runs||[])if(o!==exclude&&!(exclude&&o.id!=null&&o.id===exclude.id)&&!floorPiece(o)&&!(ignoreFill&&['built_in','bath'].includes(o.kind)&&o.fill)&&!lost(o)){const g=runFrame(building,o),span=g&&hostSpan(f,o,g.left_ft,g.right_ft);if(span)blocked.push(span);}
  let cursor=f.start;const spans=[];
  for(const [a,b] of [...blocked.sort((a,b)=>a[0]-b[0]||a[1]-b[1]),[f.end,f.end]]){const stop=Math.min(a,f.end);if(stop>cursor+EPS&&wallFaceFrame(building,{wall,side},(cursor+stop)/2,false,{outsideCorners:true}).room)spans.push([cursor,stop]);cursor=Math.max(cursor,b);}
  return spans;
}
export function runTop(building,run){
  const f=runFrame(building,run);if(!f?.room)return null;
  const vaulted=f.room.flat_ceiling===false;
  if(object(run.top))return {top_in:run.top.height_in,vaulted};
  let ceiling=!vaulted?f.room.ceiling:null;if(!Number.isFinite(ceiling))ceiling=f.level?.ceiling??9;
  let top=((f.level?.elevation||0)+ceiling-f.floor)*12;
  const depth=runDepth(run)/12,polygon=[[f.left_ft,0],[f.right_ft,0],[f.right_ft,depth],[f.left_ft,depth]]
    .map(([at,d])=>f.face.map((v,j)=>v+f.along[j]*(at-ends(run,f).start)+f.inward[j]*d)),heights=[];
  // JS receives derived roof.sections; Python also accepts authored roofs via to_sections.
  for(const section of building.roof?.sections||[]){
    if(lost(section)||!section.rect)continue;
    if(!roofLowersCeiling(section,f.room,f.level))continue;
    let poly=polygon.map(p=>roofPoint(section,p,true));const rect=section.rect;
    for(const [axis,edge,sign] of [[0,rect[0],1],[0,rect[2],-1],[1,rect[1],1],[1,rect[3],-1]]){
      const clipped=[];
      poly.forEach((a,i)=>{const b=poly[(i+1)%poly.length],da=sign*(a[axis]-edge),db=sign*(b[axis]-edge);
        if(da>=-EPS)clipped.push(a);if((da<0)!==(db<0))clipped.push(a.map((v,j)=>v+(b[j]-v)*da/(da-db)));
      });poly=clipped;
    }
    const area2=poly.length>=3?Math.abs(poly.reduce((acc,p,i)=>{const q=poly[(i+1)%poly.length];return acc+p[0]*q[1]-q[0]*p[1];},0)):0;
    if(area2<=EPS)continue;
    const ps=planes({...section,roof_frame:null,pitch:section.pitch??0});
    const thickness=vaulted?.25:isSupported(section)?section.thickness_ft??.25:.25;
    for(const p of poly){
      const height=Math.min(...ps.map(([a,b,c])=>a*p[0]+b*p[1]+c-thickness*(vaulted?1:Math.hypot(a,b,1))-.02));
      if(height>f.floor+EPS)heights.push(height);
    }
  }
  if(heights.length){
    const roofTop=(Math.min(...heights)-f.floor)*12;
    top=vaulted?roofTop:Math.min(top,roofTop);
  }
  return {top_in:top,vaulted};
}
export function builtInPreset(building,wall,side,name,at=null){
  wall=object(wall)?wall.id:wall;
  if(!BUILT_IN_PRESETS.includes(name))return 'Choose a built-in preset.';
  const host={wall,side},line=wallFaceLine(building,host,{outsideCorners:true});if(!line)return 'Choose a wall for the built-in.';
  if(at!==null&&!Number.isFinite(at))return 'Choose a finite built-in position.';
  const probe=at??(line.start+line.end)/2;
  if(name==='fireplace_alcoves'){
    const fires=(building.fireplaces||[]).filter(o=>!lost(o)&&Number.isFinite(o.at)).flatMap(o=>{
      const half=porchFireplace(o).width_ft/2,s=hostSpan(line,o,o.at-half,o.at+half);return s?[s]:[];
    });
    if(!fires.length)return 'Put a fireplace on this wall face before adding fireplace alcoves.';
    fires.sort((a,b)=>Math.abs((a[0]+a[1])/2-probe)-Math.abs((b[0]+b[1])/2-probe));
    const [lo,hi]=fires[0],spans=freeSpans(building,wall,side),left=spans.findLast(s=>s[1]<=lo+EPS)||[lo,lo],right=spans.find(s=>s[0]>=hi-EPS)||[hi,hi];
    return [left,right].map(([a,b])=>({kind:'built_in',host:{...host},at:(a+b)/2,fill:true,elements:[{type:'cabinet',variant:'doors',upper:{type:'shelf'}}]}));
  }
  const elements={
    bookcase_wall:[{type:'bookcase'},{type:'media',width_in:60,upper:{type:'panel'}},{type:'bookcase'}],
    mudroom_bench:[{type:'seat',width_in:48,variant:'cubbies',upper:{type:'lockers'}}],
    laundry_wall:[{type:'tall'},{type:'laundry',width_in:60,variant:'side_by_side',upper:{type:'cabinet'}},{type:'tall'}],
    nook_bench:[{type:'seat',width_in:60,variant:'drawers',upper:{type:'stacked'}}],
    window_seat:[{type:'seat',width_in:48,variant:'drawers'}],
    desk:[{type:'cabinet',width_in:18,variant:'drawers',upper:{type:'shelf'}},{type:'desk',width_in:42,upper:{type:'shelf'}},{type:'cabinet',width_in:18,variant:'drawers',upper:{type:'shelf'}}],
    hook_rail:[{type:'hook_rail',width_in:36}]}[name];
  const r={kind:'built_in',host,at:probe,elements};
  if(['bookcase_wall','laundry_wall'].includes(name))r.fill=true;
  if(name==='mudroom_bench')r.top={height_in:84};if(name==='laundry_wall')r.style={crown:true};if(name==='hook_rail')r.style={face_frame:false};
  const width=elements.reduce((n,e)=>n+elementFootprintIn(r,e),0)/12;
  if(at===null)r.at=r.fill?defaultFillAt(building,wall,side,line):defaultRunAt(building,wall,side,width)??(side==='left'?line.end:line.start);
  if(name==='window_seat'){
    const windows=faceWindows(line,building);
    windows.sort((a,b)=>Math.abs(a-probe)-Math.abs(b-probe));if(windows.length)r.at=windows[0]+(side==='left'?width/2:-width/2);
  }
  return [r];
}
function widestSpan(building,wall,side='left',width_ft=0){
  wall=object(wall)?wall.id:wall;
  const spans=freeSpans(building,wall,side).filter(([a,b])=>b-a>=width_ft-EPS);
  spans.sort((a,b)=>(b[1]-b[0])-(a[1]-a[0])||(side==='left'?b[1]-a[1]:a[0]-b[0]));
  return spans[0]||null;
}
export function defaultRunAt(building,wall,side='left',width_ft=3){
  const s=widestSpan(building,wall,side,width_ft);
  return s?s[side==='left'?1:0]:null;
}
function defaultFillAt(building,wall,side='left',line=null){
  const s=widestSpan(building,wall,side,0);
  if(s)return (s[0]+s[1])/2;
  line??=wallFaceLine(building,{wall,side},{outsideCorners:true});
  return line?(line.start+line.end)/2:0;
}
export function defaultRunElements(span_ft){
  const elements=[{type:'sink',width_in:36},{type:'dishwasher',width_in:24},{type:'base',width_in:18,variant:'drawers'}];
  return span_ft>=elements.reduce((n,e)=>n+elementFootprintIn({},e),0)/12-EPS?elements:[{type:'base',width_in:36}];
}
export function defaultIslandElements(shortSideFt){return defaultRunElements(shortSideFt>=10-EPS?Infinity:0);}
export function fillOffAt(building,run,widthFt=null){
  const span=runSpan(building,run);if(!span)return run.at??0;
  const {lo_ft:lo,hi_ft:hi}=span,side=run.host.side;
  if(hi-lo<=EPS)return side==='left'?hi:lo;
  if(widthFt==null){
    const p=kitchenRun({...run,fill:false});
    widthFt=p.elements.reduce((n,e)=>n+elementFootprintIn(p,e),0)/12;
  }
  const line=wallFaceLine(building,run.host,{outsideCorners:true}),obstacles=[];
  if(line){
    for(const o of building.fireplaces||[])if(!lost(o)&&Number.isFinite(o.at)){
      const half=porchFireplace(o).width_ft/2,sp=hostSpan(line,o,o.at-half,o.at+half);if(sp)obstacles.push(sp);
    }
    for(const o of building.runs||[]){
      if(o===run||(run.id!=null&&o.id===run.id)||lost(o)||floorPiece(o)||(['built_in','bath'].includes(o.kind)&&o.fill))continue;
      const g=runFrame(building,o),sp=g&&hostSpan(line,o,g.left_ft,g.right_ft);if(sp)obstacles.push(sp);
    }
  }
  const atLo=obstacles.some(([,b])=>Math.abs(b-lo)<=EPS),atHi=obstacles.some(([a])=>Math.abs(a-hi)<=EPS);
  if(atLo&&!atHi)return side==='left'?lo+widthFt:lo;
  if(atHi&&!atLo)return side==='left'?hi:hi-widthFt;
  return side==='left'?hi:lo;
}
function polygonCentroid(poly){
  if(!poly?.length)return [0,0];
  let area2=0,cx=0,cy=0;
  for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length],cr=a[0]*b[1]-b[0]*a[1];area2+=cr;cx+=(a[0]+b[0])*cr;cy+=(a[1]+b[1])*cr;}
  if(Math.abs(area2)>1e-8)return [cx/(3*area2)+0,cy/(3*area2)+0];
  return [poly.reduce((s,p)=>s+p[0],0)/poly.length+0,poly.reduce((s,p)=>s+p[1],0)/poly.length+0];
}
function resolveRoom(building,ref){
  if(typeof ref!=='string')return {id:ref};
  const rooms=(building.rooms||[]).filter(rm=>!lost(rm));
  if(rooms.some(rm=>rm.id===ref))return {id:ref};
  const matches=rooms.filter(rm=>(rm.name||'').toLowerCase()===ref.toLowerCase());
  if(matches.length===1)return {id:matches[0].id};
  if(matches.length>1)return {error:`More than one room is named ${ref}; use its room id.`};
  return {id:ref};
}
function kindChangeError(oldKind,newKind){
  const labels={kitchen:['A kitchen','a kitchen'],built_in:['A built-in','a built-in'],island:['An island','an island'],bath:['A bathroom','a bathroom'],bath_floor:['A tub','a tub']};
  return `${labels[oldKind][0]} can't become ${labels[newKind][1]}. Delete it and add ${labels[newKind][1]} instead.`;
}
export function nextId(building){const ids=new Set((building.runs||[]).map(r=>r.id));let n=0;while(ids.has(`run:${n}`))n++;return `run:${n}`;}
export function applyRunOperation(building,op){
  const records=building.runs||[],adding=op.op===OPS[0],index=records.findIndex(r=>r.id===op.run);
  if(adding&&op.preset!=null){
    if(!['built_in','bath'].includes(op.kind??'built_in'))return 'Choose built_in or bath for a preset.';
    const host=op.host??{wall:op.wall,side:op.side??'left'};if(!object(host))return 'Choose a wall and side for the built-in.';
    const presets=(op.kind==='bath'?bathPreset:builtInPreset)(building,host.wall,host.side,op.preset,op.at??null);if(typeof presets==='string')return presets;
    const trial=structuredClone(building);
    for(const [i,preset] of presets.entries()){
      const member={...op,...preset};delete member.preset;delete member.id;
      for(const k of FIELDS)if(k in op&&!['host','at'].includes(k)&&!(k==='kind'&&op[k]==null))member[k]=structuredClone(op[k]);
      if(i===0&&op.id!=null)member.id=op.id;
      const error=applyRunOperation(trial,member);if(error)return error;
    }
    building.runs=trial.runs;return null;
  }
  if(!adding&&index<0)return 'That kitchen or built-in is missing.';
  if(op.op===OPS[2])records.splice(index,1);
  else{
    const previous=adding?{}:records[index],currentKind=previous.kind||'kitchen';
    if(tableCabinets({...op,kind:op.kind??currentKind,form:op.form??previous.form}))return TABLE_NO_CABINETS;
    if(!adding&&!FIELDS.some(k=>k in op)&&!(floorPiece(previous)&&'room' in op))return 'Choose kitchen run settings to change.';
    const r=Object.fromEntries(Object.entries(previous).filter(([k])=>[...FIELDS,'id'].includes(k)));
    if(!adding&&'kind' in op&&['kitchen','built_in','island','bath','bath_floor'].includes(op.kind)){
      if(op.kind!==currentKind)return kindChangeError(currentKind,op.kind);
    }
    if(currentKind==='island'&&'form' in op&&op.form!==(previous.form??'island')){
      const inactive=op.form==='table'?['elements','style','faces','seating','ends','back','uppers','corners','fill','top','extension']:TABLE_FIELDS;
      for(const k of [...inactive,'materials'])delete r[k];
    }
    for(const k of FIELDS)if(k in op)r[k]=structuredClone(op[k]);
    if(tableCabinets({...op,kind:r.kind,form:r.form}))return TABLE_NO_CABINETS;
    const isIsland=floorPiece(r);
    if(!adding&&isIsland&&'room' in op&&!('host' in op)){
      const res=resolveRoom(building,op.room);if(res.error)return res.error;
      r.host={floor:res.id};
    }
    if(adding){
      r.id=op.id??nextId(building);
      if(isIsland){
        if(op.host!=null){
          r.host=structuredClone(op.host);
          if(object(r.host)&&typeof r.host.floor==='string'){const res=resolveRoom(building,r.host.floor);if(res.error)return res.error;r.host.floor=res.id;}
        }else{
          const roomRef=op.room??op.floor;
          if(roomRef!=null){const res=resolveRoom(building,roomRef);if(res.error)return res.error;r.host={floor:res.id};}
          else r.host={};
        }
      }else r.host=structuredClone(op.host??{wall:op.wall,side:op.side??'left'});
      if(records.some(o=>o.id===r.id))return 'That kitchen run id is already in use.';
      if(!('elements' in r)&&!isIsland){
        const spans=object(r.host)?freeSpans(building,r.host.wall,r.host.side):[];
        r.elements=r.kind==='bath'?[{type:'vanity'}]:r.kind==='built_in'?[{type:'cabinet'}]:defaultRunElements(Math.max(0,...spans.map(([a,b])=>b-a)));
      }
    }
    if(adding&&r.kind==='bath_floor'&&!('elements' in r))r.elements=[{type:'freestanding_tub'}];
    if(r.kind==='island'&&(adding||previous.form==='table'&&op.form==='island')&&r.form!=='table'&&!('elements' in r)){
      const rm=(building.rooms||[]).find(rm=>object(r.host)&&rm.id===r.host.floor&&!lost(rm));
      const poly=rm?.polygon||[];
      const shortSide=poly.length>=3?Math.min(Math.max(...poly.map(p=>p[0]))-Math.min(...poly.map(p=>p[0])),
        Math.max(...poly.map(p=>p[1]))-Math.min(...poly.map(p=>p[1]))):0;
      r.elements=defaultIslandElements(shortSide);
    }
    const defaulting=adding&&r.at==null;if(defaulting)r.at=isIsland?[0,0]:0;
    if(!adding&&r.kind==='bath')for(const [i,e] of (r.elements||[]).entries()){
      const lights=e.upper?.lights,old=previous.elements?.[i]?.upper?.lights;
      if(lights?.model&&old?.style!==lights.style&&old?.model===lights.model){
        const lamp=cachedModelRecord(lights.model.replace(/^polyhaven:/,''));
        if(lamp&&lampModelError(lamp,lights.style))delete lights.model;
      }
    }
    let error=recordError(r);if(error)return error;
    if(!adding&&['built_in','bath'].includes(currentKind)&&previous.fill&&'fill' in op&&!op.fill&&!('at' in op)){
      const newWidth=kitchenRun(r).elements.reduce((n,e)=>n+elementFootprintIn(r,e),0)/12;
      r.at=fillOffAt(building,{...previous,host:r.host},newWidth);
    }
    if(defaulting){
      if(isIsland){
        const rm=(building.rooms||[]).find(rm=>rm.id===r.host.floor&&!lost(rm));
        if(rm?.polygon?.length)r.at=polygonCentroid(rm.polygon);
      }else if(['built_in','bath'].includes(r.kind)&&r.fill)r.at=defaultFillAt(building,r.host.wall,r.host.side);
      else{const width=kitchenRun(r).elements.reduce((n,e)=>n+elementFootprintIn(r,e),0)/12;let at=defaultRunAt(building,r.host.wall,r.host.side,width);if(at===null){const f=wallFaceLine(building,r.host,{outsideCorners:true});at=f?(r.host.side==='left'?f.end:f.start):0;}r.at=at;}
    }
    error=runError(building,r);if(error)return error;
    for(const [k,v] of Object.entries(previous))if(![...FIELDS,'id','state','why','ghost_by','normalize_why'].includes(k))r[k]=v;
    (r.src||={}).person=true;if(adding)records.push(r);else records[index]=r;
  }
  building.runs=records;return null;
}
export function normalizeRuns(building){
  for(const r of building.runs||[]){
    const value=Object.fromEntries(Object.entries(r).filter(([k])=>[...FIELDS,'id'].includes(k)));let error=recordError(value);
    if(!error){for(const k of FIELDS)delete r[k];Object.assign(r,value);error=runError(building,r);}
    if(error){if(r.state!=='ghost'||r.ghost_by==='normalize')Object.assign(r,{state:'ghost',ghost_by:'normalize',why:error,normalize_why:error});}
    else if(r.ghost_by==='normalize'){r.state='settled';delete r.ghost_by;if(r.why===r.normalize_why)delete r.why;delete r.normalize_why;}
  }
}
