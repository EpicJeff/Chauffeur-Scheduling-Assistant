import * as THREE from 'three';
import { base } from '../twin_library.js';
import { groundAt } from '../twin_ground.js';
import { modeShows, isAllModes } from './mode_state.js';
import { mowerSupports } from './controls/lawn_mower_features.js';

const FT = .3048, LIFT = .015;
export const ZONE_COLOR = '#72b58a', SELECTED_COLOR = '#c6ff9a';
const mowerObjects = plan => [...(plan.site?.furniture || []), ...(plan.site?.planting || []),
  ...(plan.buildings || []).flatMap(b => b.items || [])].filter(o => o.object_kind === 'mower');
export const hasMowing = plan => !!plan.site?.mow_zones?.length;

// Area centroid, ignoring a repeated closing vertex. Concave polygons keep their
// actual triangulation for picking; labels never determine the hit area.
function centroid(points) {
  let area = 0, x = 0, y = 0;
  points.forEach((p, i) => {const q = points[(i + 1) % points.length], a = p[0]*q[1]-q[0]*p[1];
    area += a; x += (p[0]+q[0])*a; y += (p[1]+q[1])*a;});
  return Math.abs(area) > 1e-8 ? [x/(3*area), y/(3*area)]
    : points.reduce((s,p) => [s[0]+p[0]/points.length,s[1]+p[1]/points.length], [0,0]);
}

export function mountMowing({view, live, modeIds, overlays = view.scene}) {
  const events = new AbortController(), options = {signal: events.signal};
  const canvas = view.renderer3.domElement, host = canvas.parentElement;
  const selected = new Set(), areas = new Map(), pending = new Set();
  const raycaster = new THREE.Raycaster(), pointer = new THREE.Vector2(), projected = new THREE.Vector3();
  let objects = [], labels = null, sheet = null, zones = [], labelRows = [], lastPlan, enabled = false;
  let down = null, stopped = false, barKey = '', status = '', selecting = false;
  let cacheEpoch = 0, wasStale = live.stale();
  const element = (tag, text, parent) => {const n=document.createElement(tag); if(text !== undefined)n.textContent=text; parent?.append(n); return n;};
  function paint() {
    for (const object of objects) {
      const colors = object.geometry.attributes.color;
      const normal = new THREE.Color(ZONE_COLOR), bright = new THREE.Color(SELECTED_COLOR);
      object.userData.zoneVertices.forEach((id,i) => {const c=selected.has(id)?bright:normal; colors.setXYZ(i,c.r,c.g,c.b);});
      colors.needsUpdate = true;
    }
  }
  function clearGeometry() {
    for(const o of objects){o.removeFromParent();o.geometry.dispose();o.material.dispose();}
    objects=[]; labels?.remove(); labels=null; labelRows=[];
  }
  function rebuild() {
    cacheEpoch++;areas.clear();pending.clear();
    clearGeometry(); lastPlan=view.plan;
    zones=(view.plan.site?.mow_zones || []).filter(z=>z.polygon?.length>=3);
    for(const id of selected)if(!zones.some(z=>z.id===id))selected.delete(id);
    if(!zones.length){bar();return;}
    labels=element('div');labels.className='twin-car-labels twin-mowing-labels';labels.hidden=!enabled;document.body.append(labels);
    const triangles=[], edges=[], faceZones=[], tintZones=[], edgeZones=[];
    const vertex = p => [p[0]*FT,groundAt(view.plan,...p)*FT+LIFT,-p[1]*FT];
    for(const zone of zones) {
      const points=zone.polygon.map(p=>[...p]);
      if(points.length>1 && points[0][0]===points.at(-1)[0] && points[0][1]===points.at(-1)[1])points.pop();
      if(points.length<3)continue;
      for(const face of THREE.ShapeUtils.triangulateShape(points.map(p=>new THREE.Vector2(...p)),[])) {
        faceZones.push(zone.id);
        for(const i of face){triangles.push(...vertex(points[i]));tintZones.push(zone.id);}
      }
      points.forEach((p,i)=>{edges.push(...vertex(p),...vertex(points[(i+1)%points.length]));edgeZones.push(zone.id,zone.id);});
      const at=centroid(points), label=element('span',zone.name || 'Mowing zone',labels);
      // Labels pass pointers through, including to a device or mower beneath.
      label.dataset.mowingZone=zone.id;
      labelRows.push({label,at:new THREE.Vector3(...vertex(at))});
    }
    for(const [positions,ids,line] of [[triangles,tintZones,false],[edges,edgeZones,true]]) {
      const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
      geometry.setAttribute('color',new THREE.Float32BufferAttribute(new Float32Array(positions.length),3));
      const settings={vertexColors:true,transparent:true,opacity:line ? .9 : .24,depthWrite:false,
        polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1,toneMapped:false};
      const o=line?new THREE.LineSegments(geometry,new THREE.LineBasicMaterial(settings))
        :new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({...settings,side:THREE.DoubleSide,forceSinglePass:true}));
      o.visible=enabled;o.renderOrder=line?4:3;o.userData.twinMode='mowing';o.userData.noOcclusion=true;
      o.userData.reflectionExclude=true;o.userData.zoneVertices=ids;
      if(!line)o.userData.zoneTriangles=faceZones;
      overlays.add(o);objects.push(o);
    }
    paint();barKey='';bar();
  }
  function groups() {
    const result=new Map();
    for(const zone of zones)if(selected.has(zone.id)){
      const id=zone.mower || '';if(!result.has(id))result.set(id,[]);result.get(id).push(zone);
    }
    return result;
  }
  function reason(id, list) {
    if(live.layout()?.available===false || live.stale())return 'Home Assistant is not connected.';
    const unlinked=list.find(z=>!z.area || !z.mower);
    if(unlinked)return `Link ${unlinked.name || 'Mowing zone'} to a mower map area in the editor.`;
    if(!areas.has(id))return 'Loading mower map areas…';
    const info=areas.get(id);
    if(info.ha===false)return 'Home Assistant is not connected.';
    return info.supported ? '' : info.reason || "This mower's integration can't start by area.";
  }
  async function request(path, body) {
    const fetcher=body && window.chfControlFetch || fetch;
    const response=await fetcher(base()+path,{...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{}),
      signal:events.signal});
    const data=await response.json();
    if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:data.detail?.message || 'The mower could not finish that request.');
    return data;
  }
  async function load(id) {
    const cached=areas.get(id);
    if(!id || (cached && (!cached.retryAt || Date.now()<cached.retryAt)) || pending.has(id) || live.layout()?.available===false || live.stale())return;
    const epoch=cacheEpoch;
    pending.add(id);
    try{const data=await request(`api/house/twin/mowers/${encodeURIComponent(id)}/areas`);
      if(!stopped && epoch===cacheEpoch)areas.set(id,{...data,retryAt:data.ha===false?Date.now()+30000:null});}
    catch(e){if(!stopped && epoch===cacheEpoch)areas.set(id,{supported:false,reason:e.message,retryAt:Date.now()+30000});}
    finally{if(epoch===cacheEpoch){pending.delete(id);if(!stopped){barKey='';bar();}}}
  }
  const busy=new Set();
  async function send(id,list,service) {
    if(busy.has(id) || !enabled)return;
    if(service==='mow' && reason(id,list))return;
    const mower=mowerObjects(view.plan).find(o=>o.id===id);
    const state=live.peek()?.[mower?.mower_entity];
    if(service!=='mow' && (live.stale() || !mowerSupports(state,service==='pause'?2:4)))return;
    busy.add(id);status='';barKey='';bar();
    try{
      const result=service==='mow'?await request(`api/house/twin/mowers/${encodeURIComponent(id)}/mow`,{zones:list.map(z=>z.id)})
        :await request('api/ha/card/service',{domain:'lawn_mower',service,data:{entity_id:mower.mower_entity}});
      if(stopped)return;
      if(service==='mow'){
        const message=`Mowing ${(result.areas || []).join(', ')}`;
        for(const zone of list)selected.delete(zone.id);
        paint();window.showGlobalAlert?.(message);status=selected.size?message:'';
      }
    }catch(e){if(!stopped)status=e.message;}
    finally{busy.delete(id);if(!stopped){barKey='';bar();view.render?.();}}
  }
  function bar() {
    const grouped=groups();
    if(!grouped.size){if(sheet)sheet.hidden=true;return;}
    for(const id of grouped.keys())void load(id);
    if(!sheet){sheet=element('aside');sheet.className='twin-car-sheet';sheet.dataset.mowingBar='';sheet.setAttribute('role','dialog');
      sheet.setAttribute('aria-label','Mowing zones');
      Object.assign(sheet.style,{top:'auto',bottom:'calc(16px + var(--panel-shelf-h, 0px) + env(safe-area-inset-bottom, 0px))'});document.body.append(sheet);}
    sheet.hidden=!enabled;
    const mowers=mowerObjects(view.plan), states=live.peek();
    const key=JSON.stringify([[...grouped],enabled,status,[...busy],...Array.from(grouped,([id,list])=>[reason(id,list),states?.[mowers.find(m=>m.id===id)?.mower_entity]])]);
    if(key===barKey)return;barKey=key;sheet.replaceChildren();element('h2','Mowing zones',sheet);
    for(const [id,list] of grouped){
      const section=element('section',undefined,sheet);section.dataset.mowingMower=id;
      const mower=mowers.find(m=>m.id===id),state=states?.[mower?.mower_entity];
      element('h3',mower?.name || 'Mower',section);element('p',list.map(z=>z.name || 'Mowing zone').join(', '),section);
      const disabled=reason(id,list);if(disabled)element('p',disabled,section);
      const actions=element('div',undefined,section);actions.className='twin-device-actions';
      const button=(label,service,blocked=false)=>{const b=element('button',label,actions);b.type='button';b.disabled=blocked || busy.has(id);
        b.addEventListener('click',()=>void send(id,list,service),options);};
      button('Mow','mow',!!disabled);
      for(const [bit,label,service]of [[2,'Stop','pause'],[4,'Dock','dock']])if(mowerSupports(state,bit))button(label,service,live.stale() || live.layout()?.available===false);
    }
    if(status){const message=element('p',status,sheet);message.setAttribute('role','status');}
    const closeActions=element('div',undefined,sheet);closeActions.className='twin-device-actions';
    const close=element('button','Clear selection',closeActions);close.type='button';close.addEventListener('click',()=>select(null),options);
  }
  function select(id,add=false) {
    if(!enabled)return;
    const had=selected.has(id);
    if(!add)selected.clear();
    if(id){if(add && had)selected.delete(id);else if(!had || add)selected.add(id);}
    status='';paint();barKey='';bar();view.render?.();
  }
  function draw(mode) {
    const stale=live.stale();
    if(wasStale && !stale)for(const [id,info]of areas)if(info.retryAt)areas.delete(id);
    wasStale=stale;
    if(lastPlan!==view.plan)rebuild();
    const on=modeShows(mode,'mowing');
    // All keeps the overview's scene tap; selection starts with an explicit Mowing choice.
    selecting=on && !isAllModes(mode,modeIds);
    if(on!==enabled){enabled=on;for(const o of objects)o.visible=on;if(labels)labels.hidden=!on;bar();}
    if(!enabled || !labels)return;
    view.camera.updateMatrixWorld(true);const rect=canvas.getBoundingClientRect();
    for(const {label,at}of labelRows){projected.copy(at).project(view.camera);label.hidden=projected.z < -1 || projected.z > 1;
      label.style.left=`${rect.left+(projected.x+1)*rect.width/2}px`;label.style.top=`${rect.top+(1-projected.y)*rect.height/2}px`;}
  }
  function cancel(){down=null;}
  canvas.addEventListener('pointerdown',e=>{down=selecting && e.button===0 && e.isPrimary!==false?{id:e.pointerId,x:e.clientX,y:e.clientY,t:performance.now(),moved:false}:null;},options);
  canvas.addEventListener('pointermove',e=>{if(down && Math.hypot(e.clientX-down.x,e.clientY-down.y)>6)down.moved=true;},options);
  canvas.addEventListener('pointercancel',cancel,options);
  canvas.addEventListener('lostpointercapture',cancel,options);
  canvas.addEventListener('pointerup',e=>{
    const start=down;down=null;
    if(!selecting || !start || start.id!==e.pointerId || start.moved || Math.hypot(e.clientX-start.x,e.clientY-start.y)>6 || live.hitMarker?.(e))return;
    const tint=objects.find(o=>o.isMesh);if(!tint)return;
    const rect=canvas.getBoundingClientRect();view.camera.updateMatrixWorld(true);view.scene.updateMatrixWorld(true);
    pointer.set((e.clientX-rect.left)/rect.width*2-1,1-(e.clientY-rect.top)/rect.height*2);raycaster.setFromCamera(pointer,view.camera);
    const hit=raycaster.intersectObject(tint)[0];
    // A model/wall in front of the lawn keeps its own tap. Mower picking runs
    // first in capture phase; DOM cards and labels are outside this canvas.
    const blocker=raycaster.intersectObjects(view.scene.children,true).find(h=>{
      for(let o=h.object;o;o=o.parent)if(!o.visible || o.userData.twinMode || o.userData.pickProxy)return false;
      return !h.object.isSprite && !h.object.isLine;
    });
    if(hit && blocker && blocker.distance+LIFT*2<hit.distance)return;
    if(hit){e.stopImmediatePropagation();select(tint.userData.zoneTriangles[hit.faceIndex],e.shiftKey || performance.now()-start.t>=500);}
    else if(!blocker || blocker.object.userData.terrain || ['ground','pad','hardscape'].includes(blocker.object.userData.kind))select(null);
  },options);
  document.addEventListener('keydown',e=>{if(e.key==='Escape')select(null);},options);
  const rebuilt=()=>{rebuild();barKey='';};
  host?.addEventListener('twinrebuilt',rebuilt,options);host?.addEventListener('twinyardrebuilt',rebuilt,options);
  rebuild();
  return {warmObjects:()=>objects,draw,update(mode){draw(mode);bar();},
    key:()=>zones.length?{items:[{swatch:ZONE_COLOR,label:'Mowing zone'},{swatch:SELECTED_COLOR,label:'Selected'}],note:selecting?'Tap a zone to select. Shift or hold to add or remove.':'Choose Mowing to select zones.'}:null,
    stop(){stopped=true;events.abort();clearGeometry();sheet?.remove();selected.clear();areas.clear();}};
}
export function registerMowing(registerMode) {
  registerMode({id:'mowing',label:'Mowing',icon:'leaf',foreground:row=>['mower','lawn_mower'].includes(row.kind) || row.entity_id?.startsWith('lawn_mower.'),mount:mountMowing});
}
