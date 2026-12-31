import {templateFromEdit} from '../neighbourhood/template_edit.js';
import {buildLightHouse} from '../neighbourhood/light_builder.js';
import {encodeLight} from '../neighbourhood/light.js';

// Keep in step with twin_street_houses.HEADERS. Display metadata is never part
// of a saved template, including the unedited return from the bridge.
const HEADERS = new Set(['version','id','class','elastic','max_stretch','frontage_ft',
  'depth_ft','fixed_axes','optional','source','accent_finishes','natural_bricks','plan','stretch',
  'street_slab','fit_outline','derived_openings_skipped']);
const header = template => ({...Object.fromEntries(Object.entries(template).filter(([key]) => HEADERS.has(key))), optional:[]});
const same = (a,b) => {
  if (a === b) return true;
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object' || Array.isArray(a) !== Array.isArray(b)) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every(key => Object.hasOwn(b,key) && same(a[key],b[key]));
};
const stale = 'The house changed while it was being saved. Save again.';
const reset = 'This street house was reset. Open it again.';
// A lot takes the house that fits it, so a changed size changes where it stands.
const feet = value => Math.round(value);
const resized = (was,now) => ['frontage_ft','depth_ft'].some(key => Math.abs(now[key]-was[key]) > 1)
  ? [`This house is now ${feet(now.frontage_ft)} by ${feet(now.depth_ft)} ft, so ${['frontage_ft','depth_ft'].some(key => now[key]-was[key] > 1) ? 'smaller lots may show a different house' : 'other lots may show it'}.`] : [];
const pause = () => new Promise(resolve => setTimeout(resolve,0));
function base64(bytes) {
  const chunks=[];
  for (let i=0;i<bytes.length;i+=8192) chunks.push(String.fromCharCode(...bytes.subarray(i,i+8192)));
  return btoa(chunks.join(''));
}

export async function saveStreetHouse({street,plan,round,generation,view}) {
  const signal=street.signal;
  const expectedGeneration=generation??street.generation;
  const check=() => {
    if (signal?.aborted) throw Object.assign(new Error('Saving was cancelled. Your edits are still here.'),{name:'AbortError'});
  };
  const progress=async text => {check();street.progress?.(text);await pause();check();};
  const checkRound=() => {
    check();
    if (expectedGeneration != null && street.currentGeneration && street.currentGeneration() !== expectedGeneration)
      throw new Error(reset);
    if (street.currentRound && street.currentRound() !== round) throw new Error(stale);
  };
  let stage='prepare';
  try {
    await progress('Preparing the house…');
    // The pair belongs to the beginning of this workspace. Saving must not
    // replace either member, or bridge-only records leak on the second save.
    const {template:converted,notes}=templateFromEdit(street.template,street.opened,structuredClone(plan));
    const template=header(converted);
    if (same(header(street.template),template) && !await street.hasCopy(signal)) {
      // Resumed work can have begun at a copy which has since been removed.
      const original=street.from==='original' ? street.template : await street.loadOriginal(signal);
      checkRound();
      if (same(header(original),template)) return {saved:false,notes:[],message:'Nothing has changed yet.'};
    }
    if (new TextEncoder().encode(JSON.stringify(template)).length>2*1024*1024)
      throw new Error('This house exceeds 2 MB. Simplify the house and save again.');
    stage='materials';await progress('Loading materials…');
    const kit=await street.loadKit(signal);
    // Same kit/manifest as offline, without pictures. Household material
    // parameters stay present; their separate map table is omitted too.
    kit.manifest=Object.fromEntries(Object.entries({...window.twinManifest,...view.materialManifest,...kit.manifest})
      .map(([id,row]) => [id,{...row,files:{},...(row.household?{maps:{}}:{})}]));
    stage='build';
    const light=await buildLightHouse(template,kit,{hash:`editor:${street.id}:${round}`,signal,pause,
      onProgress:text=>{check();street.progress?.(text);}});
    stage='encode';await progress('Encoding the light house…');
    let bytes;
    try {bytes=encodeLight(light);}
    catch {throw new Error('This house is too large or too complex for the street. Simplify the house and save again.');}
    if (bytes.length>1024*1024) throw new Error('The light house exceeds 1 MB. Simplify the house and save again.');
    stage='picture';await progress('Taking a picture…');
    view.render();
    const canvas=document.createElement('canvas');canvas.width=240;canvas.height=180;
    // Cut the middle of the view to 4:3, or a phone's tall view comes out squashed.
    const source=view.renderer3.domElement,scale=Math.min(source.width/4,source.height/3),w=scale*4,h=scale*3;
    canvas.getContext('2d').drawImage(source,(source.width-w)/2,(source.height-h)/2,w,h,0,0,240,180);
    const thumbnail=canvas.toDataURL('image/png');
    if (!thumbnail.startsWith('data:image/png;base64,') || thumbnail.length>256*1024*4/3+26)
      throw new Error('Could not take a small enough picture.');
    stage='round';await progress('Checking for changes…');
    checkRound();
    const remote=street.readVersion ? await street.readVersion(signal) : {round:await street.readRound(signal)};
    if (expectedGeneration != null && remote.generation != null && remote.generation !== expectedGeneration)
      throw new Error(reset);
    if (remote.round !== round) throw new Error(stale);
    const body={round,...(expectedGeneration != null ? {generation:expectedGeneration} : {}),template,light:base64(bytes),thumbnail};
    stage='store';await progress('Saving to the street…');
    checkRound();
    const saved=await street.saveCopy(body,signal);
    check();
    // The size on the street before this save; the workspace can be older.
    const words=[...notes,...resized(street.saved || street.template,template)];
    street.saved={frontage_ft:template.frontage_ft,depth_ft:template.depth_ft};
    return {saved:true,rev:saved.rev,notes,message:'Saved to the street'+(words.length?'. '+words.join(' '):'')};
  } catch (error) {
    if (signal?.aborted || error.name==='AbortError') throw Object.assign(new Error('Saving was cancelled. Your edits are still here.'),{name:'AbortError'});
    if (error.message===reset || ((stage==='round' || stage==='store') && error.status===409 && /reset/i.test(error.message)))
      throw new Error(error.message);
    if (error.message===stale || (stage==='store' && error.status===409)) throw new Error(stale);
    if (error.status===401 || error.status===403)
      throw new Error('Open Chauffeur from the Home Assistant sidebar as a parent, then come back and save again. Your edits are still here.');
    if (stage==='store' && error.status===413)
      throw new Error('Home Assistant could not accept this large house. Simplify the house and save again. Your edits are still here.');
    if (stage==='store' && error.status===400)
      throw new Error(error.message+' Fix the house and save again. Your edits are still here.');
    console.warn('Street house save stopped at '+stage+':',error);
    const actions={materials:'Could not load the materials. Check the connection and save again.',
      build:'Could not build the light house. Try saving again; if it still fails, simplify the house.',
      picture:'Could not take the picture. Try saving again.',
      round:'Could not check for changes. Check the connection and save again.',
      store:'Could not save to the street. Check the connection and save again.'};
    throw new Error((actions[stage] || error.message || 'Could not prepare the house. Save again.')+' Your edits are still here.');
  }
}
