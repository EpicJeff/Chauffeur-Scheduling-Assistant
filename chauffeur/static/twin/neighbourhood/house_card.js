import { base } from '../twin_library.js';
import * as THREE from 'three';
import {PARTS, MATERIAL_CHOICES, cleanPicks, tintable} from './colours.js';
import {KIT_MATERIALS} from './types.js';

const LABELS = {wall:'Walls', wall2:'Second wall colour', trim:'Trim', trim2:'Shutters and details', door:'Front door', garage:'Garage door', roof:'Roof'};
export const MATERIAL_NAMES = Object.freeze({lap_siding:'Lap siding', lap_siding_smooth:'Smooth lap siding', dutch_lap:'Dutch lap siding',
  board_and_batten:'Board and batten', shingle_siding:'Shingle siding', stucco:'Stucco', plaster:'Plaster',
  brick:'Red brick', brick_brown:'Brown brick', brick_buff:'Buff brick', painted_brick:'Painted brick', stone:'Stone',
  asphalt_shingle:'Asphalt shingles', clay_tile:'Clay tile', standing_seam:'Standing seam', slate:'Slate', three_tab:'Three-tab shingles', cedar_shake:'Cedar shakes'});
const element = (tag, text) => {const node = document.createElement(tag); if (text !== undefined) node.textContent = text; return node;};
const copy = picks => cleanPicks(picks);
const equal = (a,b) => JSON.stringify(a) === JSON.stringify(b);

// Only the viewer mounts this. Every request belongs to the street handle that
// supplied the id, so a late answer cannot recolour a replacement map.
export function mountHouseCard(view, {api, canEdit}) {
  const events = new AbortController(), records = new Map(), rows = new Map();
  const panel = element('aside'); panel.id = 'twin-house-card'; panel.className = 'twin-device-sheet'; panel.hidden = true;
  panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-labelledby', 'twin-house-card-title');
  const header = element('header'), title = element('h2', 'Street house'); title.id = 'twin-house-card-title';
  header.className = 'twin-device-actions';
  const button = (name, action, parent) => {const node = element('button', name); node.type = 'button'; node.addEventListener('click', action); parent.append(node); return node;};
  header.append(title); button('Close', () => close(), header);
  const body = element('div'); body.className = 'twin-room-devices';
  const status = element('p'); status.setAttribute('role','status'); status.setAttribute('aria-live','polite');
  const actions = element('div'); actions.className = 'twin-device-actions';
  const undo = button('Undo', () => {endColour(); if (!history.length) return; apply(history.pop());}, actions);
  const automatic = button('Back to automatic', () => step(null), actions);
  const retry = button('Try again', () => {if (selected) {selected.error = ''; selected.warned=false; void save(selected); update();}}, actions); retry.hidden = true;
  const editPlan=button('Edit this plan',async()=>{
    if(!selected||!allowed())return;
    endColour();const record=selected,planId=record.owner.houseLook(record.id)?.planId;
    if(!planId)return;editPlan.disabled=true;
    try{
      do {await save(record);if(record.running)await record.running;} while(record.dirty&&!record.error&&valid(record)&&allowed());
      if(record.error||record.dirty||!valid(record)||!allowed()||selected!==record)return;
      window.location.href=base()+'house/street/'+encodeURIComponent(planId)+'/house/editor';
    }finally{editPlan.disabled=false;}
  },actions);
  const editNote=element('p','Changes every house that uses this plan.');
  panel.append(header, body, status, actions, editNote); document.body.append(panel);
  let stopped = false, selected = null, history = [], colourStep = null, frame = null, pending = null, outline = null, returnFocus = null, updateTimer = null, warnedMapChange = null;
  const allowed = () => !stopped && (typeof canEdit === 'function' ? canEdit() : canEdit);
  const mapStamp = owner => owner.data?.stamp ?? null;
  const valid = record => record.owner === view.neighbourhood && record.stamp === mapStamp(record.owner)
    && view.neighbourhoodEnabled !== false && !!record.owner.houseLook(record.id);
  function warn(record) {
    if (record.warned) return;
    record.warned = true; window.showGlobalAlert?.(record.error || 'Not saved.');
  }
  function recordFor(id, owner) {
    let record = records.get(id);
    if (!record || record.owner !== owner || record.stamp !== mapStamp(owner) || record.cancelled) {
      record = {id, owner, stamp:mapStamp(owner), picks:copy(owner.housePicks(id)), revision:0, dirty:false, running:null, timer:null, error:'', warned:false, cancelled:false, closed:false};
      records.set(id, record);
    }
    return record;
  }
  async function save(record) {
    clearTimeout(record.timer); record.timer = null;
    if (!record.dirty || record.cancelled || !valid(record)) return;
    if (record.running) return record.running;
    const revision = record.revision, picks = copy(record.picks) || {colours:{}, materials:{}};
    record.error = ''; update();
    record.running = (async () => {
      try {
        const response = await api('api/house/twin/neighbourhood/colours', {method:'PUT', keepalive:true,
          // Keep an already running save alive if pagehide comes before its answer.
          headers:{'Content-Type':'application/json'}, body:JSON.stringify({house:record.id, colours:picks.colours, materials:picks.materials})});
        if (!response.ok) throw Object.assign(new Error('Not saved.'), {status:response.status});
        const answer = await response.json();
        if (record.cancelled || !valid(record)) return;
        if (!answer?.house_colours) throw new Error('Not saved.');
        await record.owner.acceptHouseColours(answer.house_colours, record.id);
        if (record.cancelled || !valid(record)) return;
        if (record.revision === revision) {
          record.dirty = false; record.error = ''; record.warned = false;
          // The fetched state is installed BEFORE dropping the local hold.
          record.owner.releaseHousePicks(record.id);
        }
      } catch (error) {
        if (record.cancelled) return;
        record.error = error.status === 409 ? 'The map changed. Open the house again.'
          : error.status === 403 ? 'Only a parent can change this.' : 'Not saved.';
        if (record.closed) warn(record);
      }
    })();
    await record.running; record.running = null;
    // A newer edit always follows the running request, even if it failed.
    if (!record.cancelled && record.dirty && record.revision !== revision) void save(record);
    update();
  }
  function flushColour() {
    if (frame !== null) { (globalThis.cancelAnimationFrame || clearTimeout)(frame); frame = null; }
    if (!pending) return;
    const {part, value} = pending; pending = null;
    if (!selected) return;
    const picks = copy(selected.picks) || {colours:{}, materials:{}};
    picks.colours[part] = value;
    if(equal(selected.picks,copy(picks))) return;
    if(colourStep && !colourStep.recorded){history.push(colourStep.before);colourStep.recorded=true;}
    apply(picks);
  }
  function endColour() {flushColour(); colourStep = null;}
  function apply(picks) {
    if (!selected || !valid(selected) || !allowed()) return;
    const record = selected, next = copy(picks);
    if (equal(record.picks,next)) {update(); return;}
    const materialChange = !equal(record.picks?.materials || {}, next?.materials || {});
    record.picks = next; record.revision++; record.dirty = true; record.error = ''; record.warned = false;
    record.owner.setHousePicks(record.id,next);
    if (materialChange) record.updating = record.owner.houseUpdating(record.id);
    clearTimeout(record.timer); record.timer = setTimeout(() => void save(record),600);
    update(); view.render();
  }
  function step(change) {
    endColour();if(!selected)return;
    const picks=typeof change==='function'?change(copy(selected.picks)||{colours:{},materials:{}}):change;
    if(equal(selected.picks,copy(picks)))return;
    history.push(copy(selected.picks));apply(picks);
  }
  function removeOutline() {
    if (!outline) return;
    outline.removeFromParent(); outline.geometry.dispose(); outline.material.dispose(); outline = null;
  }
  function update() {
    if (!selected || stopped) return;
    if (!valid(selected)) {close(false); return;}
    if (!selected.dirty) selected.picks=copy(selected.owner.housePicks(selected.id));
    const look = selected.owner.houseLook(selected.id), picks = selected.picks;
    for (const [part, row] of rows) {
      row.input.value = look.colours[part] || '#ffffff';
      const material = KIT_MATERIALS[look.materials[part]] || look.materials[part];
      const untinted = ['wall','roof'].includes(part) && !tintable(material) && !look.painted?.includes(part);
      row.input.hidden = untinted; row.note.hidden = !untinted;
      row.note.textContent = `${/brick/.test(material) ? 'Brick' : part === 'roof' ? (MATERIAL_NAMES[look.materials[part]] || 'This roof') : 'Stone'} keeps its own colour.`;
      row.clear.hidden = untinted || !Object.hasOwn(picks?.colours || {},part);
      if (row.select) row.select.value = picks?.materials[part] || '';
    }
    editPlan.hidden=editNote.hidden=!allowed()||!look.planId;
    undo.disabled = !history.length; automatic.disabled = !picks;
    retry.hidden = !selected.error;
    selected.updating = !!selected.updating && selected.owner.houseUpdating(selected.id);
    status.textContent = selected.error || (selected.updating ? 'Updating the house\u2026' : '');
    clearTimeout(updateTimer); updateTimer = null;
    if (selected.updating) updateTimer = setTimeout(update,250);
    const box = selected.owner.houseBox(selected.id);
    if (box) {
      if (!outline) {
        const accent = globalThis.getComputedStyle?.(panel)?.getPropertyValue('--twinSelected')?.trim() || '#52ccff';
        outline = new THREE.Box3Helper(box,accent);
        Object.assign(outline.material,{fog:false, transparent:true, depthTest:false}); outline.renderOrder = 10;
        Object.assign(outline.userData,{noBake:true,reflectionExclude:true,liveOverlay:true});
        view.scene.add(outline);
      } else outline.box.copy(box);
    }
  }
  function buildRows(look) {
    body.replaceChildren(); rows.clear();
    for (const part of PARTS.filter(part => look.parts.includes(part))) {
      const row = element('section'); row.className = 'twin-room-device'; row.dataset.part = part;
      const label = element('label', LABELS[part]);
      const input = element('input'); input.type = 'color'; input.id = `twin-house-colour-${part}`; label.setAttribute('for',input.id);
      input.setAttribute('aria-label',LABELS[part]);
      const controls = element('div'); controls.className = 'twin-device-actions'; controls.append(label,input);
      const note = element('p'); note.hidden = true;
      const clear = button('Automatic', () => step(next=>{delete next.colours[part];return next;}), controls);
      clear.setAttribute('aria-label',`${LABELS[part]}: Automatic`);
      input.addEventListener('input', () => {
        if (!selected || !allowed()) return;
        if (colourStep?.part !== part) {endColour(); colourStep = {part,before:copy(selected.picks),recorded:false};}
        pending = {part, value:input.value};
        if (frame === null) frame = (globalThis.requestAnimationFrame || (fn => setTimeout(fn,16)))(() => {frame=null;flushColour();});
      });
      input.addEventListener('change', () => {
        if(!selected||!allowed())return;
        if(!colourStep){colourStep={part,before:copy(selected.picks),recorded:false};pending={part,value:input.value};}
        endColour();
      });
      row.append(controls,note);
      let select = null;
      if (MATERIAL_CHOICES[part]) {
        const materialLabel = element('label',`${LABELS[part]} material`); select=element('select');
        select.id=`twin-house-material-${part}`; materialLabel.setAttribute('for',select.id);
        for (const key of ['',...MATERIAL_CHOICES[part]]) {const option=element('option',key ? MATERIAL_NAMES[key] || key : 'Automatic');option.value=key;select.append(option);}
        select.addEventListener('change', () => {
          const value=select.value;
          step(next=>{if(value)next.materials[part]=value;else delete next.materials[part];return next;});
        });
        row.append(materialLabel,select);
      }
      body.append(row); rows.set(part,{input,clear,note,select});
    }
  }
  function close(savePending = true) {
    if (!selected) return;
    const unsavedColour=!!pending;
    if (savePending) endColour();
    else {pending=null; if(frame!==null)(globalThis.cancelAnimationFrame||clearTimeout)(frame);frame=null;colourStep=null;}
    const record = selected; selected=null; record.closed=true;
    clearTimeout(updateTimer); updateTimer=null; clearTimeout(record.timer);record.timer=null;
    if (savePending && valid(record)) {if(record.error)warn(record);else void save(record);}
    else discard(record,unsavedColour);
    history=[]; panel.hidden=true; removeOutline();
    const back=returnFocus;returnFocus=null;if(back?.isConnected)back.focus?.({preventScroll:true});
    view.render();
  }
  function open(id) {
    if (!allowed()) return false;
    const owner=view.neighbourhood, look=owner?.houseLook(id);
    if (!look || view.neighbourhoodEnabled===false) return false;
    if (selected?.id===id && valid(selected)) return true;
    view.live?.closeRoom?.();
    close();returnFocus=document.activeElement;
    selected=recordFor(id,owner);selected.closed=false;selected.picks=copy(owner.housePicks(id));history=[];
    if(selected.error)selected.error='Not saved.';
    buildRows(look);panel.hidden=false;update();
    panel.querySelector('button')?.focus?.({preventScroll:true});view.render();return true;
  }
  document.addEventListener('keydown',event=>{
    if (!selected) return;
    if(event.key==='Escape'){event.preventDefault();close();}
    if(event.key==='Tab'){
      const controls=[...panel.querySelectorAll('button, input, select')].filter(n=>!n.hidden&&!n.disabled);
      const first=controls[0],last=controls.at(-1);
      if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}
      else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
    }
  },{signal:events.signal});
  function discard(record,unsavedColour=false){
    if(record.cancelled)return;
    record.cancelled=true;clearTimeout(record.timer);record.timer=null;
    if((record.dirty||unsavedColour||record===selected&&pending)&&record.stamp!==mapStamp(record.owner)){
      const change=JSON.stringify([record.stamp,mapStamp(record.owner)]);
      if(warnedMapChange!==change){warnedMapChange=change;window.showGlobalAlert?.('The map changed. Open the house again.');}
    }
    record.owner.releaseHousePicks(record.id);records.delete(record.id);
  }
  view.renderer3.domElement.parentElement?.addEventListener('twinneighbourhoodchange',()=>{
    for(const record of records.values())if(!valid(record))discard(record);
    update();if(selected)view.render();
  },{signal:events.signal});
  window.addEventListener('pagehide',()=>{endColour();for(const record of records.values())if(!record.error)void save(record);},{signal:events.signal});
  return {open,close:()=>close(),current:()=>selected?.id||null,
    stop(){if(stopped)return;close();for(const record of records.values()){clearTimeout(record.timer);if(!record.error)void save(record);}stopped=true;events.abort();records.clear();panel.remove();}};
}
