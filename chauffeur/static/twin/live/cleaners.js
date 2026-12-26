import { markLiveOverlay } from '../baked/scene_membership.js';
import * as THREE from 'three';
import { base, cachedModelRecord } from '../twin_library.js';
import { withDraft } from '../draft_mode.js';
import { hostPoint, freeObjectPoint } from '../twin_hosts.js';
import { cleanerRecord } from './cleaner_models.js';
import { sendOp } from '../editor/api.js';
import { createTrack, bearingFix } from './mower_track.js';
import { mapToPlan, guessRotation, createRoomCoverage } from './cleaner_track.js';
import { twinAttention, cleanedToday } from '../palette.js';
import { dockPose } from './robot_pose.js';
import { modeShows, isAllModes } from './mode_state.js';
import { roomKey, roomLabel, roomTint, roomSummary, statusLine, doneLine, roomRobot, toggleRoom, cleanLabel, disabledReason, supports, mergePathDone } from './cleaning_rooms.js';

const FT=.3048,RAD=Math.PI/180,AUTO_PIN_SETTLE_MS=120000,OFFLINE='Home Assistant is not connected.';
const dayKey=time=>{const d=new Date(time);return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;};
const midnightAfter=time=>{const d=new Date(time);d.setHours(24,0,0,0);return d.getTime();};
const wrap=deg=>((deg+180)%360+360)%360-180;
const hostedRoom=(building,object)=>building?.rooms?.find(r=>r.id===(object.host?.floor ?? object.host?.ceiling));
const hostedLevel=(building,object)=>hostedRoom(building,object)?.level ?? building?.walls?.find(w=>w.id===object.host?.wall)?.level ?? building?.roofs?.find(r=>r.id===object.host?.roof)?.level ?? object.level;
const positionReading=(source,state)=>{
  if(!source)return null;
  const get=path=>path.reduce((v,k)=>v?.[k],state?.attributes);
  const x=get(source.x),y=get(source.y);
  return typeof x==='number' && typeof y==='number' && Number.isFinite(x*source.unit_m) && Number.isFinite(y*source.unit_m)
    ? {x:x*source.unit_m,y:y*source.unit_m} : null;
};
export const cleanerObjects = plan => (plan?.buildings || []).flatMap(b=>(b.items || []).filter(o=>['robot_vacuum','robot_mop'].includes(o.object_kind) && o.state!=='ghost'));
export const hasCleaners = plan => cleanerObjects(plan).length>0;
export function robotDocks(plan, robot) {
  const floors=new Map(),names=new Map((plan?.buildings || []).map(b=>[b.id,b.name || b.id]));
  const add=(object,building,level,label)=>{
    if(object.object_kind!=='cleaner_dock' || object.state==='ghost' || !object.id || !(robot.id && object.robot===robot.id || robot.dock && object.id===robot.dock))return;
    const key=JSON.stringify([building,level]),home=object.id===robot.dock;
    if(!floors.has(key) || home)floors.set(key,{dock:object.id,building,level,home,label});
  };
  for(const b of plan?.buildings || [])for(const o of [...b.items || [],...b.anchors || []]){
    const level=hostedLevel(b,o),i=Math.max(0,(b.levels || []).findIndex(l=>l.id===level));
    add(o,b.id,level,b.levels?.[i]?.name || `Level ${i+1}`);
  }
  for(const o of plan?.site?.furniture || [])add(o,null,null,'Outside');
  const docks=[...floors.values()];
  if(new Set(docks.map(d=>d.building)).size>1)for(const d of docks)if(d.building)d.label=`${names.get(d.building) || 'Outside'} · ${d.label}`;
  return docks;
}
const element=(tag,text,parent)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;parent?.append(n);return n;};
async function requestAPI(path,body,signal) {
  const response=await (body && window.chfControlFetch || fetch)(base() + path,{...(body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {}),signal});
  const data=await response.json().catch(()=>({}));
  if(!response.ok)throw new Error(typeof data.detail==='string' ? data.detail : data.detail?.message || 'The robot could not finish that request.');
  return data;
}

// This controller owns parked poses, the card and room data. Modes reuse its
// snapshot on their existing floor meshes/label layer; no overlay geometry.
export function mountCleaners({view,live=view.live,modeIds,request=requestAPI,edit=sendOp,now=Date.now,schedule=(fn,ms)=>setTimeout(fn,ms),cancel=id=>clearTimeout(id)}) {
  const events=new AbortController(),options={signal:events.signal},rows=new Map(),infos=new Map(),picks=new Map();
  const canvas=view.renderer3.domElement,host=canvas.parentElement,layout=live?.layout?.() || {};
  const point=new THREE.Vector3(),screen=new THREE.Vector3(),quat=new THREE.Quaternion();
  const raycaster=new THREE.Raycaster(),pointer=new THREE.Vector2();
  const cameraMatrix=new THREE.Matrix4(),projectionMatrix=new THREE.Matrix4();
  const modelBounds=new THREE.Box3(),corner=new THREE.Vector3(),euler=new THREE.Euler();
  const attemptedPins=new Set();
  let pathMaterial=null,fixing=null,day=dayKey(now()),midnight=midnightAfter(now()),lastStates=null;
  let projectionDirty=true,bounds=null;
  let selecting=false,lastMode;
  let stopped=false,enabled=false,selected=null,opened=false,lastPlan=null,nodesDirty=true,revision=0,down=null,cardKey='',barKey='';
  let sheet=null,bar=null,labels=null;
  const connected=()=>!!live && layout.available!==false && !live?.stale?.();
  const emptyStates=Object.freeze({});
  const emptyPicks=Object.freeze([]);
  const states=()=>layout.available===false ? emptyStates : live?.peek?.() || emptyStates;
  function synthetic(row) {
    const offline=!connected(),reason=offline ? OFFLINE : 'Loading rooms...';
    const docks=row.docks?.length ? row.docks : [{building:row.building,level:hostedLevel(view.plan.buildings?.find(b=>b.id===row.building),row.object)}];
    const rooms=(view.plan.buildings || []).flatMap(b=>(b.rooms || []).filter(r=>docks.some(d=>d.building===b.id && d.level===r.level) && r.state!=='ghost').map(r=>({building:b.id,room:r.id,name:r.name || 'Room',state:'not_yet',at:null,can_clean:false,why:reason})));
    const home=row.docks?.find(d=>d.home) || row.docks?.[0];
    return {ha:!offline,supported:false,reason,rooms,unmapped:[],care:[],done:0,of:rooms.length,floor:home?{dock:home.object.id,by:'home',since:null}:null};
  }
  const active=row=>enabled || opened && selected===row.object.id;
  function syncTimer(row) {
    const should=!stopped && (active(row) || !!row.source || row.docks?.length>1) && connected() && row.state?.state==='cleaning';
    if(!should && row.timer!=null){cancel(row.timer);row.timer=null;}
    if(should && row.timer==null)row.timer=schedule(()=>{row.timer=null;if(!stopped){if(active(row) || row.docks?.length>1)void load(row);void loadPath(row);syncTimer(row);}},60000);
  }
  function restore(row) {
    if(row.dockHidden && row.node){row.node.visible=row.ownVisible;row.dockHidden=false;}
    if(row.node && row.authored){row.node.position.copy(row.authored);row.node.rotation.y=row.authoredYaw;row.node.updateMatrix();row.node.updateWorldMatrix(false,true);}
  }
  function findNode(row) {
    let node=null;
    view.scene.traverse(o=>{if(o.userData.pieceId===row.object.id && (!o.userData.buildingId || o.userData.buildingId===row.building) && o.parent?.userData.pieceId!==row.object.id && !o.userData.pickProxy)node ||= o;});
    if(node!==row.node){restore(row);row.node=node;row.authored=node?.position.clone();row.authoredYaw=node?.rotation.y;}
  }
  function park(row) {
    row.tracking=false;row.x=row.y=row.heading=undefined;

    if(!row.node)return;
    if(!row.dock?.node){restore(row);return;}
    const dock=row.dock,pose=dockPose(dock,cleanerRecord(dock.object.asset) || cachedModelRecord(dock.object.asset));
    dock.node.updateWorldMatrix(true,false);row.node.parent.updateWorldMatrix(true,false);
    const dockY=dock.node.getWorldPosition(point).y;
    point.set(pose.at[0]*FT,dockY+pose.lift,-pose.at[1]*FT);
    row.node.position.copy(row.node.parent.worldToLocal(point));
    row.node.parent.getWorldQuaternion(quat);
    row.node.rotation.y=pose.yaw*RAD-euler.setFromQuaternion(quat,'YXZ').y;
    row.node.updateMatrix();row.node.updateWorldMatrix(false,true);row.poseChanged=true;
  }
  function floorFrame(row) {
    if(!row.node?.parent)return;
    row.node.parent.updateWorldMatrix(true,false);
    row.inverse=row.node.parent.matrixWorld.clone().invert();
    row.node.parent.getWorldQuaternion(quat);row.parentYaw=euler.setFromQuaternion(quat,'YXZ').y;
    row.floorY=row.dock?.node ? row.dock.node.getWorldPosition(point).y : row.node.getWorldPosition(point).y;
    row.park=row.dock && dockPose(row.dock,cleanerRecord(row.dock.object.asset) || cachedModelRecord(row.dock.object.asset));
    const owner=view.plan.buildings.find(b=>b.id===(row.dock?.building || row.building));
    const object=row.dock?.object || row.object;
    const dockRoom=hostedRoom(owner,object);
    row.level=hostedLevel(owner,object);
    row.floorBaseY=row.floorY-((dockRoom?.floor_offset_ft || 0)+(object.elevation || 0))*FT;
    const a=(owner?.rotation || 0)*RAD,c=Math.cos(a),d=Math.sin(a),at=owner?.position || [0,0];
    row.rooms=(owner?.rooms || []).filter(r=>r.level===row.level && r.state!=='ghost' && (!row.serverInfo || (row.serverInfo.rooms || []).some(served=>served.building===owner.id && served.room===r.id))).map(r=>({building:owner.id,room:r.id,polygon:(r.polygon || []).map(([x,y])=>[at[0]+x*c-y*d,at[1]+x*d+y*c])}));
  }
  function setInfo(row, info, floorLoaded=false) {
    row.floorLoaded=floorLoaded;
    row.serverInfo=info;row.floor=info.floor;
    const dock=row.docks?.find(d=>d.object.id===info.floor?.dock) || row.docks?.find(d=>d.home) || row.docks?.[0] || null;
    const changed=row.dock?.object.id!==dock?.object.id;
    row.dock=dock;
    if(changed){fixing=null;park(row);}
    floorFrame(row);
    const frame=pathFrame(row);
    const frameChanged=frame!==row.frame;
    if(frameChanged)rebuildPath(row,frame);else applyCoverage(row);
    if(changed || frameChanged){motion(row);placeMoving(row,now());cardKey='';}
  }
  const onFloor=(row,fix)=>row.docks?.length<2 || !row.floor?.since || fix.t>=Date.parse(row.floor.since);
  const floorPath=row=>(row.path || []).filter(fix=>onFloor(row,fix));
  function applyCoverage(row) {
    const info=row.serverInfo;if(!info)return;
    const previous=infos.get(row.object.id);
    const rooms=row.dock?.object.map_rotation_deg!=null && row.coverage ? mergePathDone(info.rooms || [],row.coverage.shares(),.6,row.pathAt).map(r=>{
      const prior=previous?.rooms?.find(p=>p.building===r.building && p.room===r.room);
      return r.state==='done' && prior?.state==='done' && info.rooms?.find(p=>p.building===r.building && p.room===r.room)?.state==='not_yet' ? {...r,at:prior.at} : r;
    }) : info.rooms || [];
    const next={...info,rooms,done:rooms.filter(r=>r.state==='done').length};
    if(JSON.stringify(previous)===JSON.stringify(next))return;
    infos.set(row.object.id,next);revision++;cardKey='';
  }
  function pathLine(row) {
    if(row.line)return;
    // One shared untextured line material, included in the viewer's warm pass.
    pathMaterial ||= new THREE.LineBasicMaterial({color:cleanedToday,transparent:true,opacity:.25,depthWrite:false,fog:false});
    row.capacity=256;row.count=0;
    row.geometry=new THREE.BufferGeometry();
    row.geometry.setAttribute('position',new THREE.BufferAttribute(new Float32Array(row.capacity*3),3).setUsage(THREE.DynamicDrawUsage));
    row.geometry.setDrawRange(0,0);row.line=new THREE.Line(row.geometry,pathMaterial);row.line.userData.cleanerPath=row.object.id;
    row.line.frustumCulled=false;row.line.visible=false;view.scene.add(markLiveOverlay(row.line));
  }
  function appendLine(row,p) {
    pathLine(row);
    if(row.count===row.capacity){
      row.capacity*=2;const array=new Float32Array(row.capacity*3);array.set(row.geometry.attributes.position.array);
      // Replacing geometry releases the old GPU buffer on the next renderer pass.
      row.geometry.dispose();row.geometry=new THREE.BufferGeometry();row.line.geometry=row.geometry;
      row.geometry.setAttribute('position',new THREE.BufferAttribute(array,3).setUsage(THREE.DynamicDrawUsage));
    }
    const attribute=row.geometry.attributes.position,i=row.count++;
    attribute.setXYZ(i,p.x*FT,(row.floorY || 0)+.02*FT,-p.y*FT);attribute.needsUpdate=true;row.tailDirty=true;row.geometry.setDrawRange(0,row.count);
  }
  function pathFrame(row) {
    const mirror=row.dock?.object.map_mirror ?? row.source?.mirror;
    const guess=row.dock?.object.map_anchor && row.park && (row.dock?.object.map_rotation_deg==null || mirror==null) ? guessRotation(floorPath(row),row.rooms,row.dock?.object.map_anchor,row.park.at,mirror) : {deg:0,mirror:false};
    row.rotation=row.dock?.object.map_rotation_deg ?? guess.deg;row.mirror=mirror ?? guess.mirror;
    return JSON.stringify([row.dock?.object.id,row.floor?.since,row.dock?.object.map_anchor,row.rotation,row.mirror,row.park?.at,row.floorY,row.rooms]);
  }
  function appendPoint(row,fix) {
    if(!onFloor(row,fix))return;
    const p=mapToPlan(fix,row.dock?.object.map_anchor,row.park.at,row.rotation,row.mirror);appendLine(row,p);row.coverage?.append([p]);
  }
  function restoreTail(row,fix) {
    if(!fix || !onFloor(row,fix) || !row.count)return;
    const p=mapToPlan(fix,row.dock?.object.map_anchor,row.park.at,row.rotation,row.mirror);
    row.geometry.attributes.position.setXYZ(row.count-1,p.x*FT,row.floorY+.02*FT,-p.y*FT);
  }
  function rebuildPath(row,frame=pathFrame(row)) {
    row.frame=frame;
    row.coverage=row.dock?.object.map_rotation_deg!=null ? createRoomCoverage(row.rooms || []) : null;row.count=0;row.geometry?.setDrawRange(0,0);
    if(row.dock?.object.map_anchor && row.park)for(const fix of row.path || []){
      appendPoint(row,fix);
    }
    row.fixKey=null;row.track=null;row.x=row.y=row.heading=undefined;applyCoverage(row);
  }
  function appendFix(row,fix) {
    const last=row.path.at(-1);
    if(last && (fix.t<last.t || Math.hypot(fix.x-last.x,fix.y-last.y)<.05))return;
    // A displayed tail follows the glide; restore its measured point before
    // extending the same ordered history/live sequence.
    restoreTail(row,last);
    (row.liveFixes ||= []).push(fix);
    row.path.push(fix);row.pathAt=new Date(fix.t).toISOString();
    appendPoint(row,fix);applyCoverage(row);
  }
  async function loadPath(row) {
    if(stopped || !connected() || !row.source)return;
    if(row.pathLoading){row.pathReload=true;return;}
    row.pathLoading=true;const requestedDay=day;
    try{
      const data=await request(withDraft(`api/house/twin/cleaners/${encodeURIComponent(row.object.id)}/path`),undefined,events.signal);
      if(stopped || rows.get(row.object.id)!==row || requestedDay!==day)return;
      const previous=row.path,byTime=new Map((row.liveFixes || []).map(p=>[p.t,p]));
      for(const [t,x,y] of data.points || [])byTime.set(t,{t,x,y});
      row.path=[];
      for(const p of [...byTime.values()].sort((a,b)=>a.t-b.t)){const last=row.path.at(-1);if(!last || Math.hypot(p.x-last.x,p.y-last.y)>=.05)row.path.push(p);}
      row.pathAt=row.path.length?new Date(row.path.at(-1).t).toISOString():null;
      const frame=pathFrame(row),prefix=previous.length<=row.path.length && previous.every((p,i)=>p.t===row.path[i].t && p.x===row.path[i].x && p.y===row.path[i].y);
      if(frame!==row.frame || !prefix)rebuildPath(row,frame);
      else if(row.dock?.object.map_anchor && row.park){if(row.path.length>previous.length)restoreTail(row,previous.at(-1));for(const p of row.path.slice(previous.length))appendPoint(row,p);applyCoverage(row);}
      const hadError=!!row.error;row.error='';if(hadError)cardKey='';
      motion(row);placeMoving(row,now());row.pathLoaded=true;row.poseChanged=true;paintCard();view.render?.();
    }catch(error){if(!stopped){row.error=error.message || 'Could not load the path for today.';cardKey='';paintCard();}}
    finally{row.pathLoading=false;if(row.pathReload && !stopped && rows.get(row.object.id)===row){row.pathReload=false;void loadPath(row);}}
  }
  async function save(row,operation) {
    if(row.busy || !layout.can_edit_house)return;
    row.busy=true;row.error='';cardKey='';paintCard();
    try{
      const result=await edit(operation);if(stopped)return;
      if(result?.plan)await view.rebuild(result.plan);
      document.dispatchEvent(new CustomEvent('chf-house-layout-changed'));nodesDirty=true;
    }catch(error){if(!stopped)row.error=error.message || 'Could not save the robot position.';}
    finally{row.busy=false;if(!stopped){cardKey='';update(lastMode);view.render?.();}}
  }
  function autoPin(row) {
    if(!layout.can_edit_house || !connected() || row.busy || row.state?.state!=='docked' || !row.reading || !row.dock || row.dock?.object.map_anchor)return;
    if(row.docks.length>1 && (!row.floorLoaded || !onFloor(row,{t:Date.parse(row.positionState?.last_updated)})))return;
    const stamp=Date.parse(row.positionState?.last_updated),docked=Date.parse(row.state?.last_changed),key=`${row.object.id}|${row.dock.object.id}`;
    if(!Number.isFinite(stamp) || !Number.isFinite(docked) || attemptedPins.has(key))return;
    const wait=docked+AUTO_PIN_SETTLE_MS-now();
    if(stamp<docked && wait>0){
      if(row.settleTimer==null)row.settleTimer=schedule(()=>{row.settleTimer=null;if(!stopped)autoPin(row);},Math.min(wait,AUTO_PIN_SETTLE_MS));
    }else{
      attemptedPins.add(key);void save(row,{op:'pin_cleaner_map',id:row.object.id,dock:row.dock.object.id,auto:true,...row.reading});
    }
  }
  function motion(row) {
    const positionState=states()[row.source?.entity],reading=positionReading(row.source,positionState);
    row.positionState=positionState;row.reading=reading;autoPin(row);
    const stamp=Date.parse(positionState?.last_updated);
    if(reading && Number.isFinite(stamp) && stamp>(row.lastStamp ?? -Infinity)){
      row.lastReceipt=row.hasFix?now():Math.min(now(),stamp);row.lastStamp=stamp;row.hasFix=true;
    }
    const tracking=connected() && !!row.source && !!reading && !!row.dock?.object.map_anchor && !!row.park && Number.isFinite(Date.parse(positionState?.last_updated)) && row.state?.state!=='docked' && onFloor(row,{t:stamp});
    if(!tracking){if(row.tracking)park(row);row.tracking=false;row.stale=false;if(reading)row.hasFix=true;return;}
    const wasTracking=row.tracking;row.tracking=true;
    if(!wasTracking || !row.track){row.track=createTrack({minStepFt:.2,ageInitialFix:false});row.fixKey=null;row.acceptedTime=-Infinity;}
    if(positionState!==row.fixKey){
      row.fixKey=positionState;
      const p=mapToPlan(reading,row.dock?.object.map_anchor,row.park.at,row.rotation,row.mirror),t=Date.parse(positionState.last_updated);
      if(Number.isFinite(t) && t>=row.acceptedTime){
        row.acceptedTime=t;row.track.push({...p,t},row.lastReceipt);row.observed=p;row.hasFix=true;
        if(dayKey(t)===day)appendFix(row,{...reading,t});
      }
    }
  }
  function placeMoving(row,time) {
    if(!row.tracking || !row.track || !row.node || !row.inverse)return;
    const pose=row.track.pose(time),stale=pose.stale && row.state?.state==='cleaning';
    if(row.count && (row.tailDirty || row.tailX!==pose.x || row.tailY!==pose.y)){
      const attribute=row.geometry.attributes.position;attribute.setXYZ(row.count-1,pose.x*FT,row.floorY+.02*FT,-pose.y*FT);attribute.needsUpdate=true;
      row.tailDirty=false;row.tailX=pose.x;row.tailY=pose.y;
    }
    if(row.stale!==stale){row.stale=stale;cardKey='';paintCard();}
    if(row.x===pose.x && row.y===pose.y && row.heading===pose.heading)return;
    row.x=pose.x;row.y=pose.y;row.heading=pose.heading;row.poseChanged=true;
    point.set(pose.x*FT,row.floorY,-pose.y*FT).applyMatrix4(row.inverse);
    row.node.position.copy(point);row.node.rotation.y=pose.heading*RAD-row.parentYaw;
    row.node.updateMatrix();row.node.updateWorldMatrix(false,true);
  }
  function disposePath(row){row.line?.removeFromParent();row.geometry?.dispose();}
  function rebuild() {
    lastPlan=view.plan;nodesDirty=false;projectionDirty=true;
    const objects=new Map();
    for(const b of view.plan.buildings || [])for(const object of [...b.items || [],...b.anchors || []]) {
      let at;try{at=object.host ? hostPoint(b,object.host,object.offset || 0) : freeObjectPoint(b,object);}catch{continue;}
      const a=(b.rotation || 0)*RAD;
      objects.set(object.id,{object,building:b.id,at:[(b.position?.[0] || 0)+at[0]*Math.cos(a)-at[1]*Math.sin(a),(b.position?.[1] || 0)+at[0]*Math.sin(a)+at[1]*Math.cos(a)],yaw:(object.rotation || 0)+(b.rotation || 0)});
    }
    for(const object of view.plan.site?.furniture || [])if(object.at)objects.set(object.id,{object,building:null,at:object.at,yaw:object.rotation || 0});
    const present=new Set();
    for(const object of cleanerObjects(view.plan)) {
      const entry=objects.get(object.id);if(!entry)continue;present.add(object.id);
      let row=rows.get(object.id);
      if(!row){row={timer:null,path:[],pathAt:null};rows.set(object.id,row);}
      const docks=robotDocks(view.plan,object);
      const changed=JSON.stringify(row.object)!==JSON.stringify(object) || row.building!==entry.building
        || JSON.stringify(row.docks?.map(d=>[d.dock,d.building,d.level]))!==JSON.stringify(docks.map(d=>[d.dock,d.building,d.level]));
      Object.assign(row,entry);
      row.docks=docks.map(d=>({...objects.get(d.dock),...d})).filter(d=>d.object);
      row.dock=row.docks.find(d=>d.object.id===row.serverInfo?.floor?.dock) || row.docks.find(d=>d.home) || row.docks[0] || null;
      findNode(row);for(const dock of row.docks)findNode(dock);park(row);floorFrame(row);
      row.source=layout.cleaner_sources?.[object.id]?.position;rebuildPath(row);
      if(row.source && !row.pathLoaded)void loadPath(row);
      if(!infos.has(object.id) || changed){setInfo(row,synthetic(row));}
      if(changed && (active(row) || row.docks.length>1))void load(row);
    }
    for(const [id,row]of rows)if(!present.has(id)){restore(row);if(row.timer!=null)cancel(row.timer);row.label?.remove();if(row.settleTimer!=null)cancel(row.settleTimer);disposePath(row);rows.delete(id);infos.delete(id);picks.delete(id);}
    if(!rows.has(selected)){selected=rows.keys().next().value || null;opened=false;}
    revision++;cardKey=barKey='';
  }
  async function load(row) {
    if(stopped || !rows.has(row.object.id))return;
    if(row.loading){row.reload=true;return;}
    if(!connected()){setInfo(row,synthetic(row));paintCard();return;}
    row.loading=true;
    try {
      const data=await request(withDraft(`api/house/twin/cleaners/${encodeURIComponent(row.object.id)}/rooms`),undefined,events.signal);
      if(stopped || rows.get(row.object.id)!==row)return;
      setInfo(row,connected()?data:synthetic(row),connected());row.error='';
      const allowed=new Set((data.rooms || []).map(roomKey));
      const picked=picks.get(row.object.id);
      if(picked?.some(pair=>!allowed.has(JSON.stringify(pair))))picks.set(row.object.id,picked.filter(pair=>allowed.has(JSON.stringify(pair))));
    } catch(error) {if(!stopped)row.error=error.message || 'Could not load rooms.';}
    finally {
      row.loading=false;
      if(!stopped){paintCard();paintBar();view.render?.();if(row.reload){row.reload=false;void load(row);}}
    }
  }
  function close() {fixing=null;opened=false;cardKey='';if(sheet){sheet.hidden=true;sheet.replaceChildren();}for(const row of rows.values())syncTimer(row);paintBar();}
  function open(id) {
    if(nodesDirty || lastPlan!==view.plan)update(lastMode);
    const row=rows.get(id);if(!row)return;
    fixing=null;selected=id;opened=true;row.error='';revision++;cardKey=barKey='';void load(row);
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
  async function pickFloor(row,dock) {
    if(row.busy || !connected())return;
    row.busy=true;row.error='';cardKey='';paintCard();
    try{
      await request(withDraft(`api/house/twin/cleaners/${encodeURIComponent(row.object.id)}/floor`),{dock},events.signal);
      if(!stopped)await load(row);
    }catch(error){if(!stopped)row.error=error.message || 'Could not change the robot floor.';}
    finally{row.busy=false;if(!stopped){cardKey='';paintCard();view.render?.();}}
  }
  function paintCard() {
    const row=rows.get(selected);if(!opened || !row){if(sheet)sheet.hidden=true;return;}
    const info=infos.get(selected),picked=picks.get(selected) || emptyPicks,battery=states()[layout.cleaner_sources?.[selected]?.battery];
    const key=[selected,info,picked,row.state?.state,row.state?.attributes?.supported_features,battery?.state,row.busy,row.error,connected(),row.stale,row.tracking,!!row.reading,fixing,row.dock?.object.id,row.dock?.object.map_anchor,row.dock?.object.map_rotation_deg,row.dock?.object.map_mirror];
    if(Array.isArray(cardKey) && key.every((v,i)=>v===cardKey[i]))return;cardKey=key;
    if(!sheet){sheet=element('aside');sheet.className='twin-car-sheet';sheet.setAttribute('role','dialog');document.body.append(sheet);}
    sheet.hidden=false;sheet.dataset.cleanerCard=selected;sheet.setAttribute('aria-label',row.object.name || 'Robot cleaner');sheet.replaceChildren();
    if(rows.size>1)robotButtons(sheet);
    element('h2',row.object.name || (row.object.object_kind==='robot_mop' ? 'Robot mop' : 'Robot vacuum'),sheet);
    if(row.docks.length>1){
      element('p',"It's on",sheet);
      const floors=element('div',undefined,sheet);floors.className='twin-device-actions';floors.setAttribute('role','group');floors.setAttribute('aria-label',"It's on");
      for(const dock of row.docks){
        const button=element('button',dock.label,floors);button.type='button';button.dataset.cleanerFloor=dock.object.id;
        button.setAttribute('aria-pressed',String(dock.object.id===row.dock?.object.id));button.disabled=!connected() || !!row.busy;
        button.addEventListener('click',()=>void pickFloor(row,dock.object.id));
      }
    }
    element('p',statusLine(row.object.object_kind,row.state,info?.rooms),sheet);element('p',doneLine(info),sheet);
    if(row.stale)element('p','Position stale',sheet);
    if(row.source && (row.dock?.object.map_rotation_deg==null || row.dock?.object.map_mirror==null && row.source.mirror==null))element('p','Position not fixed yet',sheet);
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
    if(info?.unmapped?.length){const hint=element('p',`Not on its map: ${info.unmapped.map(r=>r.name || 'Room').join(', ')}`,sheet);hint.title=info.unmapped[0].why || '';}
    const reason=!connected() ? OFFLINE : disabledReason(info,picked);if(reason)element('p',reason,sheet);
    const actions=element('div',undefined,sheet);actions.className='twin-device-actions';
    const button=(label,action,disabled=false)=>{const n=element('button',label,actions);n.type='button';n.disabled=disabled || !!row.busy;n.addEventListener('click',action);return n;};
    button(cleanLabel(picked,info?.rooms),()=>void send(row,'clean'),!!reason);
    for(const [bit,label,service]of [[4,'Pause','pause'],[16,'Dock','return_to_base']])if(supports(row.state,bit))button(label,()=>void send(row,service),!connected());
    if(layout.can_edit_house){
      button('Pin to dock',()=>void save(row,{op:'pin_cleaner_map',id:row.object.id,dock:row.dock.object.id,...row.reading}),!connected() || row.state?.state!=='docked' || !row.reading || !row.dock);
      button('Flip map',()=>void save(row,{op:'set_object',...(row.dock.building ? {building:row.dock.building} : {list:'furniture'}),id:row.dock.object.id,properties:{map_mirror:!row.mirror,map_rotation_deg:row.dock?.object.map_rotation_deg ?? null}}),!row.dock?.object.map_anchor);
      button(fixing===selected?'Cancel':'Fix position',()=>{fixing=fixing===selected?null:selected;row.error='';cardKey='';paintCard();},!connected() || !row.tracking || !row.dock?.object.map_anchor);
      if(fixing===selected)element('p','Tap where the robot is on the floor. Escape cancels.',sheet);
    }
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
    lastMode=mode;lastStates=states();
    if(nodesDirty || lastPlan!==view.plan)rebuild();
    const next=modeShows(mode,'cleaning'),enter=next && !enabled;enabled=next;
    selecting=enabled && mode!=='all' && (!Array.isArray(modeIds) || !isAllModes(mode,modeIds));
    for(const row of rows.values()){
      const state=states()[row.object.vacuum_entity];
      const changed=state?.state!==row.vacuumState;row.state=state;row.vacuumState=state?.state;
      const online=connected(),reconnected=online && row.online===false;row.online=online;
      if(!online && infos.get(row.object.id)?.ha!==false){setInfo(row,synthetic(row));}
      if((active(row) || row.docks.length>1) && (enter || changed || reconnected))void load(row);
      if(row.source && (changed || reconnected))void loadPath(row);
      motion(row);
      if(fixing===row.object.id && !row.tracking){fixing=null;cardKey='';}
      syncTimer(row);
    }
    paintBar();paintCard();
  }
  function draw(mode, rect) {
    if(now()>=midnight){day=dayKey(now());midnight=midnightAfter(now());for(const row of rows.values()){row.path=[];row.liveFixes=[];row.pathAt=null;rebuildPath(row);row.pathLoaded=false;void load(row);void loadPath(row);}}
    if(mode!==lastMode || nodesDirty || lastPlan!==view.plan || lastStates!==states())update(mode);
    if(!rows.size)return;
    if(!labels){labels=element('div');labels.className='twin-car-labels twin-mower-labels';document.body.append(labels);}
    if (!rect) {
      rect = canvas.getBoundingClientRect();
      view.camera.updateMatrixWorld(true);
    }
    const resized = !bounds || bounds.left !== rect.left || bounds.top !== rect.top ||
      bounds.width !== rect.width || bounds.height !== rect.height;
    const projectChanged = projectionDirty || resized || !cameraMatrix.equals(view.camera.matrixWorld) ||
      !projectionMatrix.equals(view.camera.projectionMatrix);
    if (projectChanged) {
      bounds = rect;
      cameraMatrix.copy(view.camera.matrixWorld);
      projectionMatrix.copy(view.camera.projectionMatrix);
      projectionDirty = false;
    }
    for(const row of rows.values()){
      const id=row.object.id;
      // A level rebuild can detach a node without replacing the whole plan.
      if(row.node && !row.node.parent || row.dock?.node && !row.dock.node.parent){nodesDirty=true;row.label && (row.label.hidden=true);if(row.line)row.line.visible=false;continue;}
      const floorNode=row.dock?.node || (row.dock
        ? row.dock.building ? view.groups?.levels?.[`${row.dock.building}:${row.dock.level}`] : view.groups?.site
        : view.groups?.levels?.[`${row.building}:${hostedLevel(view.plan.buildings?.find(b=>b.id===row.building),row.object)}`]);
      let dockShown=true;for(let n=floorNode;n;n=n.parent)if(!n.visible)dockShown=false;
      if(row.node){
        if(!dockShown && !row.dockHidden){row.ownVisible=row.node.visible;row.dockHidden=true;row.node.visible=false;}
        else if(dockShown && row.dockHidden){row.node.visible=row.ownVisible;row.dockHidden=false;}
      }
      placeMoving(row,now());
      if(row.line){let shown=enabled && !!row.dock?.object.map_anchor && row.count>=2;for(let n=row.dock?.node || row.node;n;n=n.parent)if(!n.visible)shown=false;row.line.visible=shown;}
      const created=!row.label;
      if(created){row.label=element('button',undefined,labels);row.label.type='button';row.label.dataset.cleanerLabel=id;Object.assign(row.label.style,{position:'fixed',pointerEvents:'auto',transform:'translate(-50%, -100%)',minHeight:'44px'});row.label.addEventListener('click',e=>{e.stopPropagation();open(id);});}
      const text=`${row.object.name || 'Robot cleaner'} \u00b7 ${statusLine(row.object.object_kind,row.state)}${row.stale?' \u00b7 Position stale':''}`;
      if(row.label.textContent!==text)row.label.textContent=text;
      let shown=!!row.node;for(let n=row.node;n;n=n.parent)if(!n.visible)shown=false;
      if(projectChanged || created || row.poseChanged){
        row.poseChanged=false;
        if(row.node)row.node.getWorldPosition(screen);else screen.set(row.at[0]*FT,0,-row.at[1]*FT);
        screen.y+=.3;screen.project(view.camera);row.offscreen=screen.z < -1 || screen.z > 1;
        let top=bounds.top+(1-screen.y)*bounds.height/2;
        // Anchor the label's bottom above every projected model corner, even
        // with a near top-down camera or a custom replacement asset.
        if(row.node){
          modelBounds.setFromObject(row.node);
          if(!modelBounds.isEmpty())for(let xi=0;xi<2;xi++)for(let yi=0;yi<2;yi++)for(let zi=0;zi<2;zi++){
            corner.set(xi?modelBounds.max.x:modelBounds.min.x,yi?modelBounds.max.y:modelBounds.min.y,zi?modelBounds.max.z:modelBounds.min.z).project(view.camera);top=Math.min(top,bounds.top+(1-corner.y)*bounds.height/2);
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
    if(fixing){
      const row=rows.get(fixing),hit=view.pick?.(e.clientX,e.clientY,{skipIds:[...rows.keys()]});
      e.preventDefault();
      if(row?.tracking && layout.can_edit_house && hit?.kind==='room' && hit.part!=='ceiling' && hit.surface!=='ceiling' && hit.point){
        const building=typeof hit.building==='object'?hit.building.id:hit.building;
        const room=view.plan.buildings.find(b=>b.id===building)?.rooms?.find(r=>r.id===(hit.id || hit.pieceId));
        if(building===(row.dock?.building || row.building) && room?.level===row.level && Math.abs(hit.point[1]-(row.floorBaseY+(room.floor_offset_ft || 0)*FT))<.05){
          const actual={x:hit.point[0]/FT,y:-hit.point[2]/FT},deg=wrap(row.rotation+bearingFix(row.observed,actual,row.park.at));
          if(Math.hypot(row.observed.x-row.park.at[0],row.observed.y-row.park.at[1])<1 || Math.hypot(actual.x-row.park.at[0],actual.y-row.park.at[1])<1){row.error='Move the robot away from its dock before fixing its position.';cardKey='';paintCard();return;}
          fixing=null;void save(row,{op:'set_object',...(row.dock.building ? {building:row.dock.building} : {list:'furniture'}),id:row.dock.object.id,properties:{map_rotation_deg:deg,map_mirror:!!row.mirror}});
        }
      }
      return;
    }
    const rect=canvas.getBoundingClientRect();pointer.set((e.clientX-rect.left)/rect.width*2-1,1-(e.clientY-rect.top)/rect.height*2);
    view.camera.updateMatrixWorld(true);view.scene.updateMatrixWorld(true);raycaster.setFromCamera(pointer,view.camera);
    // The nearest visible scene model owns the tap. Walls block robots behind them.
    const nearest=raycaster.intersectObjects(view.scene.children,true).find(h=>{for(let n=h.object;n;n=n.parent)if(!n.visible || n.userData.pickProxy || n.userData.twinMode)return false;return !h.object.isSprite && !h.object.isLine && !h.object.userData.lightWash;});
    if(nearest){for(let n=nearest.object;n;n=n.parent)if(rows.has(n.userData.pieceId)){e.preventDefault();open(n.userData.pieceId);return;}}
    let hit=view.pick?.(e.clientX,e.clientY);
    // Robot proxies stay at their authored pose. Only visible meshes own robot taps.
    if(rows.has(hit?.id || hit?.piece?.id))hit=view.pick?.(e.clientX,e.clientY,{skipIds:[...rows.keys()]}) || null;
    if(live?.hitMarker?.(e))return;
    if(selecting && hit?.kind==='room' && hit.surface!=='ceiling'){
      const building=typeof hit.building==='object'?hit.building.id:hit.building,room=hit.id || hit.piece?.id;
      if(roomRobot(infos,building,room,selected)){e.preventDefault();pickRoom(building,room);return;}
    }
    if(opened && (!hit || ['room','terrain','ground','pad','hardscape','bed','edge'].includes(hit.kind))){if(hit?.kind!=='room')e.preventDefault();close();}
  },{...options,capture:true});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'){if(fixing){const row=rows.get(fixing);if(row)row.error='';fixing=null;cardKey='';paintCard();}else close();}},options);
  window.addEventListener('resize',()=>{projectionDirty=true;},options);
  const rebuilt=()=>{nodesDirty=true;};
  for(const name of ['twinrebuilt','twinlevelrebuilt'])host?.addEventListener(name,rebuilt,options);
  const controller={draw,update,open,close,pickRoom,warmObjects(){for(const row of rows.values())pathLine(row);return [...rows.values()].map(r=>r.line);},pose(id){const r=rows.get(id);return r?{tracking:!!r.tracking,x:r.x,y:r.y,points:r.count || 0,pathLoaded:!!r.pathLoaded}:null;},get revision(){return revision;},room(room){
    const entry=room.yard ? null : roomSummary(infos,room.building,room.room);
    return entry ? {label:roomLabel(entry),tint:roomTint(entry.state)} : null;
  },key:()=>hasCleaners(view.plan)?{items:[{swatch:roomTint('done'),label:'Cleaned today'},{swatch:roomTint('now'),label:'Cleaning now'}],note:'Rooms without a tint have not been cleaned today.'}:null,
    stop(){if(stopped)return;stopped=true;events.abort();close();for(const row of rows.values()){if(row.timer!=null)cancel(row.timer);if(row.settleTimer!=null)cancel(row.settleTimer);disposePath(row);restore(row);}pathMaterial?.dispose();rows.clear();infos.clear();picks.clear();sheet?.remove();bar?.remove();labels?.remove();if(view.cleaners===controller)delete view.cleaners;}};
  view.cleaners=controller;rebuild();return controller;
}
export function registerCleaning(registerMode) {
  registerMode({id:'cleaning',label:'Cleaning',icon:'droplets',available:hasCleaners,foreground:row=>['robot_vacuum','robot_mop','vacuum'].includes(row.kind) || row.entity_id?.startsWith('vacuum.'),mount:mountCleaners});
}
