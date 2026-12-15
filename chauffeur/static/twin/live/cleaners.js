import * as THREE from 'three';
import { base, cachedModelRecord } from '../twin_library.js';
import { withDraft } from '../draft_mode.js';
import { hostPoint, freeObjectPoint } from '../twin_hosts.js';
import { cleanerRecord } from './cleaner_models.js';
import { twinAttention } from '../palette.js';
import { dockPose } from './robot_pose.js';
import { modeShows, isAllModes } from './mode_state.js';
import { roomKey, roomLabel, roomTint, roomSummary, statusLine, doneLine, roomRobot, toggleRoom, cleanLabel, disabledReason, supports } from './cleaning_rooms.js';

const FT=.3048,RAD=Math.PI/180,OFFLINE='Home Assistant is not connected.';
export const cleanerObjects = plan => (plan?.buildings || []).flatMap(b=>(b.items || []).filter(o=>['robot_vacuum','robot_mop'].includes(o.object_kind) && o.state!=='ghost'));
export const hasCleaners = plan => cleanerObjects(plan).length>0;
const element=(tag,text,parent)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;parent?.append(n);return n;};
async function requestAPI(path,body,signal) {
  const response=await (body && window.chfControlFetch || fetch)(base() + path,{...(body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {}),signal});
  const data=await response.json().catch(()=>({}));
  if(!response.ok)throw new Error(typeof data.detail==='string' ? data.detail : data.detail?.message || 'The robot could not finish that request.');
  return data;
}

// This controller owns parked poses, the card and room data. Modes reuse its
// snapshot on their existing floor meshes/label layer; no overlay geometry.
export function mountCleaners({view,live=view.live,modeIds,request=requestAPI,schedule=(fn,ms)=>setTimeout(fn,ms),cancel=id=>clearTimeout(id)}) {
  const events=new AbortController(),options={signal:events.signal},rows=new Map(),infos=new Map(),picks=new Map();
  const canvas=view.renderer3.domElement,host=canvas.parentElement,layout=live?.layout?.() || {};
  const point=new THREE.Vector3(),screen=new THREE.Vector3(),quat=new THREE.Quaternion();
  const raycaster=new THREE.Raycaster(),pointer=new THREE.Vector2();
  const cameraMatrix=new THREE.Matrix4(),projectionMatrix=new THREE.Matrix4();
  const modelBounds=new THREE.Box3(),corner=new THREE.Vector3();
  let projectionDirty=true,bounds=null;
  let selecting=false,lastMode;
  let stopped=false,enabled=false,selected=null,opened=false,lastPlan=null,nodesDirty=true,revision=0,down=null,cardKey='',barKey='';
  let sheet=null,bar=null,labels=null;
  const connected=()=>!!live && layout.available!==false && !live?.stale?.();
  const states=()=>live?.peek?.() || {};
  function synthetic(row) {
    const building=view.plan.buildings?.find(b=>b.id===(row.dock?.building || row.building));
    const object=row.dock?.object || row.object;
    const level=building?.rooms?.find(r=>r.id===object.host?.floor)?.level || object.level;
    const offline=!connected(),reason=offline ? OFFLINE : 'Loading rooms...';
    const rooms=(building?.rooms || []).filter(r=>r.level===level && r.state!=='ghost' && !(row.object.skip_rooms || []).includes(r.id)).map(r=>({building:building.id,room:r.id,name:r.name || 'Room',state:'not_yet',at:null,can_clean:false,why:reason}));
    return {ha:!offline,supported:false,reason,rooms,care:[],done:0,of:rooms.length};
  }
  const active=row=>enabled || opened && selected===row.object.id;
  function syncTimer(row) {
    const should=!stopped && active(row) && connected() && row.state?.state==='cleaning';
    if(!should && row.timer!=null){cancel(row.timer);row.timer=null;}
    if(should && row.timer==null)row.timer=schedule(()=>{row.timer=null;if(!stopped && active(row)){void load(row);syncTimer(row);}},60000);
  }
  function restore(row) {
    if(row.node && row.authored){row.node.position.copy(row.authored);row.node.rotation.y=row.authoredYaw;row.node.updateMatrix();row.node.updateWorldMatrix(false,true);}
  }
  function findNode(row) {
    let node=null;
    view.scene.traverse(o=>{if(o.userData.pieceId===row.object.id && (!o.userData.buildingId || o.userData.buildingId===row.building) && o.parent?.userData.pieceId!==row.object.id && !o.userData.pickProxy)node ||= o;});
    if(node!==row.node){restore(row);row.node=node;row.authored=node?.position.clone();row.authoredYaw=node?.rotation.y;}
  }
  function park(row) {
    if(!row.node)return;
    if(!row.dock?.node){restore(row);return;}
    const dock=row.dock,pose=dockPose(dock,cleanerRecord(dock.object.asset) || cachedModelRecord(dock.object.asset));
    dock.node.updateWorldMatrix(true,false);row.node.parent.updateWorldMatrix(true,false);
    const dockY=dock.node.getWorldPosition(point).y;
    point.set(pose.at[0]*FT,dockY+pose.lift,-pose.at[1]*FT);
    row.node.position.copy(row.node.parent.worldToLocal(point));
    row.node.parent.getWorldQuaternion(quat);
    row.node.rotation.y=pose.yaw*RAD-new THREE.Euler().setFromQuaternion(quat,'YXZ').y;
    row.node.updateMatrix();row.node.updateWorldMatrix(false,true);
  }
  function rebuild() {
    lastPlan=view.plan;nodesDirty=false;projectionDirty=true;
    const objects=new Map();
    for(const b of view.plan.buildings || [])for(const object of b.items || []) {
      let at;try{at=object.host ? hostPoint(b,object.host,object.offset || 0) : freeObjectPoint(b,object);}catch{continue;}
      const a=(b.rotation || 0)*RAD;
      objects.set(object.id,{object,building:b.id,at:[(b.position?.[0] || 0)+at[0]*Math.cos(a)-at[1]*Math.sin(a),(b.position?.[1] || 0)+at[0]*Math.sin(a)+at[1]*Math.cos(a)],yaw:(object.rotation || 0)+(b.rotation || 0)});
    }
    const present=new Set();
    for(const object of cleanerObjects(view.plan)) {
      const entry=objects.get(object.id);if(!entry)continue;present.add(object.id);
      let row=rows.get(object.id);
      if(!row){row={timer:null};rows.set(object.id,row);}
      const changed=JSON.stringify(row.object)!==JSON.stringify(object) || row.building!==entry.building;
      Object.assign(row,entry);
      const dock=objects.get(object.dock);
      row.dock=dock?.object.object_kind==='cleaner_dock' && dock.object.state!=='ghost' ? dock : null;
      findNode(row);if(row.dock)findNode(row.dock);park(row);
      if(!infos.has(object.id) || changed)infos.set(object.id,synthetic(row));
      if(changed && active(row))void load(row);
    }
    for(const [id,row]of rows)if(!present.has(id)){restore(row);if(row.timer!=null)cancel(row.timer);row.label?.remove();rows.delete(id);infos.delete(id);picks.delete(id);}
    if(!rows.has(selected)){selected=rows.keys().next().value || null;opened=false;}
    revision++;cardKey=barKey='';
  }
  async function load(row) {
    if(stopped || !rows.has(row.object.id))return;
    if(row.loading){row.reload=true;return;}
    if(!connected()){infos.set(row.object.id,synthetic(row));revision++;paintCard();return;}
    row.loading=true;
    try {
      const data=await request(withDraft(`api/house/twin/cleaners/${encodeURIComponent(row.object.id)}/rooms`),undefined,events.signal);
      if(stopped || rows.get(row.object.id)!==row)return;
      infos.set(row.object.id,data);row.error='';
      const allowed=new Set((data.rooms || []).map(roomKey));
      picks.set(row.object.id,(picks.get(row.object.id) || []).filter(pair=>allowed.has(JSON.stringify(pair))));
    } catch(error) {if(!stopped)row.error=error.message || 'Could not load rooms.';}
    finally {
      row.loading=false;
      if(!stopped){revision++;paintCard();paintBar();view.render?.();if(row.reload){row.reload=false;void load(row);}}
    }
  }
  function close() {opened=false;cardKey='';if(sheet){sheet.hidden=true;sheet.replaceChildren();}for(const row of rows.values())syncTimer(row);paintBar();}
  function open(id) {
    if(nodesDirty || lastPlan!==view.plan)rebuild();
    const row=rows.get(id);if(!row)return;
    selected=id;opened=true;row.error='';revision++;cardKey=barKey='';void load(row);
    for(const r of rows.values())syncTimer(r);
    paintCard();paintBar();view.render?.();
  }
  function pickRoom(building,room) {
    const id=roomRobot(infos,building,room,selected);if(!id)return;
    const entry=infos.get(id)?.rooms?.find(r=>r.building===building && r.room===room);if(!entry)return;
    picks.set(id,toggleRoom(picks.get(id) || [],entry));
    if(!opened || selected!==id){open(id);}else {cardKey=barKey='';paintCard();paintBar();view.render?.();}
  }
  async function send(row,service) {
    const id=row.object.id,info=infos.get(id),picked=picks.get(id) || [];
    if(row.busy || !connected() || service==='clean' && disabledReason(info,picked))return;
    const bit=service==='pause' ? 4 : service==='return_to_base' ? 16 : 0;
    if(bit && !supports(row.state,bit))return;
    row.busy=true;row.error='';cardKey='';paintCard();
    try {
      await request(service==='clean' ? withDraft(`api/house/twin/cleaners/${encodeURIComponent(id)}/clean`) : 'api/ha/card/service',service==='clean' ? {rooms:picked.map(pair=>[...pair])} : {domain:'vacuum',service,data:{entity_id:row.object.vacuum_entity}},events.signal);
      if(stopped)return;
      if(service==='clean')picks.set(id,[]);
      void load(row);
    } catch(error){if(!stopped)row.error=error.message || 'The robot could not finish that request.';}
    finally{row.busy=false;if(!stopped){cardKey='';paintCard();}}
  }
  function paintCard() {
    const row=rows.get(selected);if(!opened || !row){if(sheet)sheet.hidden=true;return;}
    const info=infos.get(selected),picked=picks.get(selected) || [],battery=states()[layout.cleaner_sources?.[selected]?.battery];
    const key=[selected,info,picked,row.state,battery,row.busy,row.error,connected()];
    if(Array.isArray(cardKey) && key.every((v,i)=>v===cardKey[i]))return;cardKey=key;
    if(!sheet){sheet=element('aside');sheet.className='twin-car-sheet';sheet.setAttribute('role','dialog');document.body.append(sheet);}
    sheet.hidden=false;sheet.dataset.cleanerCard=selected;sheet.setAttribute('aria-label',row.object.name || 'Robot cleaner');sheet.replaceChildren();
    if(rows.size>1)robotButtons(sheet);
    element('h2',row.object.name || (row.object.object_kind==='robot_mop' ? 'Robot mop' : 'Robot vacuum'),sheet);
    element('p',statusLine(row.object.object_kind,row.state,info?.rooms),sheet);element('p',doneLine(info),sheet);
    const charge=Number(battery?.state),numeric=battery?.state!=null && String(battery.state).trim()!=='' && Number.isFinite(charge);
    element('p',`Battery: ${numeric ? charge+'%' : '\u2014'}`,sheet);
    for(const care of info?.care || []){const line=element('p',`${care.label}: ${care.value}`,sheet);if(care.warn){line.dataset.careWarn='';line.style.color=twinAttention;line.style.fontWeight='700';}}
    const chips=element('div',undefined,sheet);chips.className='twin-device-actions';chips.setAttribute('aria-label','Rooms');
    for(const room of info?.rooms || []){
      const chip=element('button',room.name || 'Room',chips);chip.type='button';chip.dataset.cleanerRoom=roomKey(room);
      chip.setAttribute('aria-pressed',String(picked.some(p=>p[0]===room.building && p[1]===room.room)));
      chip.title=room.why || roomLabel(room);chip.disabled=!!row.busy;
      chip.addEventListener('click',()=>pickRoom(room.building,room.room));
    }
    const reason=!connected() ? OFFLINE : disabledReason(info,picked);if(reason)element('p',reason,sheet);
    const actions=element('div',undefined,sheet);actions.className='twin-device-actions';
    const button=(label,action,disabled=false)=>{const n=element('button',label,actions);n.type='button';n.disabled=disabled || !!row.busy;n.addEventListener('click',action);return n;};
    button(cleanLabel(picked,info?.rooms),()=>void send(row,'clean'),!!reason);
    for(const [bit,label,service]of [[4,'Pause','pause'],[16,'Dock','return_to_base']])if(supports(row.state,bit))button(label,()=>void send(row,service),!connected());
    if(row.error){const error=element('p',row.error,sheet);error.setAttribute('role','status');}
    button('Close',close);
  }
  function paintBar() {
    if(!selecting || !rows.size || opened){if(bar)bar.hidden=true;return;}
    const key=JSON.stringify([selected,[...rows].map(([id,r])=>[id,r.object.name])]);if(key===barKey && bar && !bar.hidden)return;barKey=key;
    if(!bar){bar=element('aside');bar.className='twin-car-sheet';bar.dataset.cleaningBar='';bar.setAttribute('aria-label','Cleaning');Object.assign(bar.style,{top:'auto',bottom:'calc(16px + var(--panel-shelf-h, 0px) + env(safe-area-inset-bottom, 0px))'});document.body.append(bar);}
    bar.hidden=false;bar.replaceChildren();element('h2','Cleaning',bar);
    element('p','Tap a room to pick it for the robot. Pick several for one run.',bar);
    robotButtons(bar);
  }
  function robotButtons(parent) {
    const actions=element('div',undefined,parent);actions.className='twin-device-actions';
    for(const [id,row]of rows){const b=element('button',row.object.name || (row.object.object_kind==='robot_mop'?'Robot mop':'Robot vacuum'),actions);b.type='button';b.dataset.cleanerSelect=id;b.setAttribute('aria-pressed',String(selected===id));b.addEventListener('click',()=>open(id));}
  }
  function update(mode) {
    if(stopped)return;
    lastMode=mode;
    if(nodesDirty || lastPlan!==view.plan)rebuild();
    const next=modeShows(mode,'cleaning'),enter=next && !enabled;enabled=next;
    selecting=enabled && mode!=='all' && (!Array.isArray(modeIds) || !isAllModes(mode,modeIds));
    for(const row of rows.values()){
      const state=states()[row.object.vacuum_entity];
      const changed=state?.state!==row.vacuumState;row.state=state;row.vacuumState=state?.state;
      const online=connected(),reconnected=online && row.online===false;row.online=online;
      if(!online && infos.get(row.object.id)?.ha!==false){infos.set(row.object.id,synthetic(row));revision++;}
      if(active(row) && (enter || changed || reconnected))void load(row);
      syncTimer(row);
    }
    paintBar();paintCard();
  }
  function draw(mode) {
    if(mode!==lastMode || nodesDirty || lastPlan!==view.plan)update(mode);
    if(!rows.size)return;
    if(!labels){labels=element('div');labels.className='twin-car-labels twin-mower-labels';document.body.append(labels);}
    view.camera.updateMatrixWorld(true);
    const projectChanged=projectionDirty || !cameraMatrix.equals(view.camera.matrixWorld) || !projectionMatrix.equals(view.camera.projectionMatrix);
    if(projectChanged){bounds=canvas.getBoundingClientRect();cameraMatrix.copy(view.camera.matrixWorld);projectionMatrix.copy(view.camera.projectionMatrix);projectionDirty=false;}
    for(const [id,row]of rows){
      // A level rebuild can detach a node without replacing the whole plan.
      if(row.node && !row.node.parent){nodesDirty=true;continue;}
      const created=!row.label;
      if(created){row.label=element('button',undefined,labels);row.label.type='button';row.label.dataset.cleanerLabel=id;Object.assign(row.label.style,{position:'fixed',pointerEvents:'auto',transform:'translate(-50%, -100%)',minHeight:'44px'});row.label.addEventListener('click',e=>{e.stopPropagation();open(id);});}
      const text=`${row.object.name || 'Robot cleaner'} \u00b7 ${statusLine(row.object.object_kind,row.state)}`;
      if(row.label.textContent!==text)row.label.textContent=text;
      let shown=!!row.node;for(let n=row.node;n;n=n.parent)if(!n.visible)shown=false;
      if(projectChanged || created){
        if(row.node)row.node.getWorldPosition(screen);else screen.set(row.at[0]*FT,0,-row.at[1]*FT);
        screen.y+=.3;screen.project(view.camera);row.offscreen=screen.z < -1 || screen.z > 1;
        let top=bounds.top+(1-screen.y)*bounds.height/2;
        // Anchor the label's bottom above every projected model corner, even
        // with a near top-down camera or a custom replacement asset.
        if(row.node){
          modelBounds.setFromObject(row.node);
          if(!modelBounds.isEmpty())for(const x of [modelBounds.min.x,modelBounds.max.x])for(const y of [modelBounds.min.y,modelBounds.max.y])for(const z of [modelBounds.min.z,modelBounds.max.z]){
            corner.set(x,y,z).project(view.camera);top=Math.min(top,bounds.top+(1-corner.y)*bounds.height/2);
          }
        }
        row.label.style.left=`${bounds.left+(screen.x+1)*bounds.width/2}px`;row.label.style.top=`${top-8}px`;
      }
      const hidden=!shown || row.offscreen;if(row.label.hidden!==hidden)row.label.hidden=hidden;
    }
  }
  canvas.addEventListener('pointerdown',e=>{down=e.button===0 && e.isPrimary!==false ? [e.clientX,e.clientY,e.pointerId] : null;},{...options,capture:true});
  canvas.addEventListener('pointermove',e=>{if(down && Math.hypot(e.clientX-down[0],e.clientY-down[1])>6)down[3]=true;},options);
  for(const type of ['pointercancel','lostpointercapture'])canvas.addEventListener(type,()=>{down=null;},options);
  canvas.addEventListener('pointerup',e=>{
    const start=down;down=null;if(e.defaultPrevented || !start || start[3] || start[2]!==e.pointerId || Math.hypot(e.clientX-start[0],e.clientY-start[1])>6)return;
    const rect=canvas.getBoundingClientRect();pointer.set((e.clientX-rect.left)/rect.width*2-1,1-(e.clientY-rect.top)/rect.height*2);
    view.camera.updateMatrixWorld(true);view.scene.updateMatrixWorld(true);raycaster.setFromCamera(pointer,view.camera);
    // The nearest visible scene model owns the tap. Walls block robots behind them.
    const nearest=raycaster.intersectObjects(view.scene.children,true).find(h=>{for(let n=h.object;n;n=n.parent)if(!n.visible || n.userData.pickProxy || n.userData.twinMode)return false;return !h.object.isSprite && !h.object.isLine && !h.object.userData.lightWash;});
    if(nearest){for(let n=nearest.object;n;n=n.parent)if(rows.has(n.userData.pieceId)){e.preventDefault();open(n.userData.pieceId);return;}}
    let hit=view.pick?.(e.clientX,e.clientY);
    // Robot proxies stay at their authored pose. Only visible meshes own robot taps.
    if(rows.has(hit?.id || hit?.piece?.id))hit=view.pickAll?.(e.clientX,e.clientY)?.find(h=>!rows.has(h.id || h.piece?.id)) || null;
    if(live?.hitMarker?.(e))return;
    if(selecting && hit?.kind==='room' && hit.surface!=='ceiling'){
      const building=typeof hit.building==='object'?hit.building.id:hit.building,room=hit.id || hit.piece?.id;
      if(roomRobot(infos,building,room,selected)){e.preventDefault();pickRoom(building,room);return;}
    }
    if(opened && (!hit || ['room','terrain','ground','pad','hardscape','bed','edge'].includes(hit.kind))){if(hit?.kind!=='room')e.preventDefault();close();}
  },{...options,capture:true});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')close();},options);
  window.addEventListener('resize',()=>{projectionDirty=true;},options);
  const rebuilt=()=>{nodesDirty=true;};
  for(const name of ['twinrebuilt','twinlevelrebuilt'])host?.addEventListener(name,rebuilt,options);
  const controller={draw,update,open,close,pickRoom,get revision(){return revision;},room(room){
    const entry=room.yard ? null : roomSummary(infos,room.building,room.room);
    return entry ? {label:roomLabel(entry),tint:roomTint(entry.state)} : null;
  },key:()=>hasCleaners(view.plan)?{items:[{swatch:roomTint('done'),label:'Cleaned today'},{swatch:roomTint('now'),label:'Cleaning now'}],note:'Rooms without a tint have not been cleaned today.'}:null,
    stop(){if(stopped)return;stopped=true;events.abort();close();for(const row of rows.values()){if(row.timer!=null)cancel(row.timer);restore(row);}rows.clear();infos.clear();picks.clear();sheet?.remove();bar?.remove();labels?.remove();if(view.cleaners===controller)delete view.cleaners;}};
  view.cleaners=controller;rebuild();return controller;
}
export function registerCleaning(registerMode) {
  registerMode({id:'cleaning',label:'Cleaning',icon:'droplets',available:hasCleaners,foreground:row=>['robot_vacuum','robot_mop','vacuum'].includes(row.kind) || row.entity_id?.startsWith('vacuum.'),mount:mountCleaners});
}
