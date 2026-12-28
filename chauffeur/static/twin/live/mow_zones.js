import { withDraft } from '../draft_mode.js';
import * as THREE from 'three';
import { base } from '../twin_library.js';
import { groundAt, groundSamples } from '../twin_ground.js';
import { terrainGeometry } from '../twin_terrain_mesh.js';
import { modeShows, isAllModes } from './mode_state.js';
import { mowerSupports } from './controls/lawn_mower_features.js';
import { coverageBounds, createCoverage, zoneMask, capsuleTouchesPolygon } from './mow_coverage.js';
import { createSiteCut, cutFade } from './mow_cut.js';
import { TIERS } from '../twin_tiers.js';

const FT = .3048, LIFT = .015;
// Coverage look tuning (shader RGB, metres for the noise cell spacing).
const COVERAGE_CUT_GREEN = [.22, .58, .26];
const COVERAGE_UNCUT_TINT = [.33, .38, .17];
const COVERAGE_SHEEN_STRENGTH = .34;
const COVERAGE_NOISE_SCALE_M = 1.0, COVERAGE_NOISE_STRENGTH = .14;
const COVERAGE_ALPHA = .5, COVERAGE_UNCUT_ALPHA = .34;
export const COVERAGE_UNCUT_ALPHA_BLADES = 0.30;
// GLSL requires a float literal even for integer tuning values. Keep JS's full
// decimal precision (and valid exponent notation) rather than rounding knobs.
const f = v => Number(v).toString().replace(/^(-?\d+)(e|$)/, '$1.0$2');
export const ZONE_COLOR = '#72b58a', SELECTED_COLOR = '#c6ff9a';
const mowerObjects = plan => [...(plan.site?.furniture || []), ...(plan.site?.planting || []),
  ...(plan.buildings || []).flatMap(b => b.items || [])].filter(o => o.object_kind === 'mower');
export const hasMowing = plan => !!plan.site?.mow_zones?.length;

// Use the lawn's lattice and tier; merged overlays keep one draw each.
function zoneSurface(view, points, lift) {
  const terrain=terrainGeometry(view.plan,points,view.renderTier ?? view.tier ?? 'high',{offset:lift/FT});
  const geometry=terrain.index?terrain.toNonIndexed():terrain;
  if(geometry!==terrain)terrain.dispose();
  return geometry.scale(FT,FT,FT);
}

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
  if(!Array.isArray(modeIds))throw Error('mountMowing needs modeIds');
  const events = new AbortController(), options = {signal: events.signal};
  const canvas = view.renderer3.domElement, host = canvas.parentElement;
  const selected = new Set(), areas = new Map(), pending = new Set();
  const raycaster = new THREE.Raycaster(), pointer = new THREE.Vector2(), projected = new THREE.Vector3();
  let objects = [], labels = null, sheet = null, zones = [], labelRows = [], lastPlan, enabled = false;
  let down = null, stopped = false, barKey = '', status = '', selecting = false;
  let cacheEpoch = 0, wasStale = live.stale();
  const jobs=new Map();
  let siteCut=null;
  function dropMesh(entry) {
    if(!entry.mesh)return;
    entry.warmup?.abort();
    entry.mesh.removeFromParent();entry.mesh.geometry.dispose();entry.mesh.material.dispose();entry.texture.dispose();
    entry.mesh=null;entry.texture=null;
  }
  function clearJobs() {
    for(const [id,entry] of jobs){dropMesh(entry);view.setMowerJobProgress?.(id,null);}
    jobs.clear();
    repaintSiteCut();
  }
  function coverageMesh(entry, chosen) {
    dropMesh(entry);
    entry.chosenKey=chosen.map(z=>z.id).join('|');
    entry.zoneMask=zoneMask(chosen.map(z=>z.polygon),entry.bounds,entry.coverage.size);
    if(!chosen.length)return;
    const positions=[],uv=[],b=entry.bounds;
    for(const zone of chosen){
      const points=zone.polygon.slice();
      if(points.length>1 && points[0][0]===points.at(-1)[0] && points[0][1]===points.at(-1)[1])points.pop();
      if(points.length<3)continue;
      const surface=zoneSurface(view,points,LIFT+.006),vertices=surface.attributes.position;
      for(let i=0;i<vertices.count;i++){
        const x=vertices.getX(i)/FT,y=-vertices.getZ(i)/FT;
        positions.push(vertices.getX(i),vertices.getY(i),vertices.getZ(i));
        uv.push((x-b.minX)/(b.maxX-b.minX),(y-b.minY)/(b.maxY-b.minY));
      }
      surface.dispose();
    }
    const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
    geometry.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));
    const texture=entry.texture=new THREE.DataTexture(entry.coverage.mask,entry.coverage.size,entry.coverage.size,THREE.RGFormat,THREE.UnsignedByteType);
    texture.internalFormat='RG8';texture.minFilter=texture.magFilter=THREE.LinearFilter;texture.generateMipmaps=false;texture.flipY=false;
    // Like the zone tint, this is unlit/toneMapped:false. Mode overlays expose
    // no shared daylight level; keep their existing day/night behaviour.
    const blades=view.hasGrassBlades?.() ?? TIERS[view.renderTier ?? view.tier]?.lawnBlades>0;
    const material=new THREE.ShaderMaterial({glslVersion:THREE.GLSL3,uniforms:{mask:{value:texture}},
      vertexShader:`out vec2 vMaskUV; out vec3 vWorldPos;
        void main(){
          vMaskUV=uv; vWorldPos=(modelMatrix*vec4(position,1.0)).xyz;
          gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);
        }`,
      fragmentShader:`uniform sampler2D mask; in vec2 vMaskUV; in vec3 vWorldPos;
        out vec4 coverageColor;
        float noiseHash(vec2 p){
          vec3 q=fract(vec3(p.xyx)*.1031);
          q+=dot(q,q.yzx+33.33);
          return fract((q.x+q.y)*q.z);
        }
        float valueNoise(vec2 p){
          vec2 cell=floor(p), f=fract(p); f=f*f*(3.0-2.0*f);
          return mix(mix(noiseHash(cell),noiseHash(cell+vec2(1.0,0.0)),f.x),
                     mix(noiseHash(cell+vec2(0.0,1.0)),noiseHash(cell+vec2(1.0,1.0)),f.x),f.y);
        }
        void main(){
          float cut=texture(mask,vMaskUV).r;
          float mottling=valueNoise(vWorldPos.xz/${f(COVERAGE_NOISE_SCALE_M)})*2.0-1.0;
          vec3 uncut=vec3(${COVERAGE_UNCUT_TINT.map(f).join(',')})*(1.0+${f(COVERAGE_NOISE_STRENGTH)}*mottling);
          ${blades ? `coverageColor=vec4(uncut,mix(${f(COVERAGE_UNCUT_ALPHA_BLADES)},0.0,cut));` : `
          // Cut uses the linear filter for a soft edge. Fetch the nearest
          // heading: averaging 250 and 3 would point in the opposite direction.
          ivec2 maskSize=textureSize(mask,0);
          ivec2 texel=clamp(ivec2(vMaskUV*vec2(maskSize)),ivec2(0),maskSize-ivec2(1));
          vec2 nearest=texelFetch(mask,texel,0).rg;
          float heading=nearest.g*6.28318530718;
          vec2 bendDir=vec2(cos(heading),-sin(heading));
          vec2 toCamera=cameraPosition.xz-vWorldPos.xz;
          float sheen=-dot(bendDir,toCamera)/max(length(cameraPosition-vWorldPos),1e-3);
          sheen*=step(0.5,nearest.r);
          vec3 cutGreen=vec3(${COVERAGE_CUT_GREEN.map(f).join(',')})*(1.0+${f(COVERAGE_SHEEN_STRENGTH)}*sheen);
          coverageColor=vec4(mix(uncut,cutGreen,cut),mix(${f(COVERAGE_UNCUT_ALPHA)},${f(COVERAGE_ALPHA)},cut));`}
        }`,
      transparent:true,depthWrite:false,side:THREE.DoubleSide,forceSinglePass:true,toneMapped:false,
      polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-2});
    const mesh=entry.mesh=new THREE.Mesh(geometry,material);
    Object.assign(mesh.userData,{twinMode:'mowing',mowCoverage:true,mower:entry.id,mowZones:chosen.map(z=>z.id),coverageBounds:b,noOcclusion:true,reflectionExclude:true});
    mesh.renderOrder=3.5;mesh.visible=false;overlays.add(mesh);entry.ready=false;
    // Jobs arrive after the modes' initial warm-up. Warm this program before
    // showing it too; warmObjects also includes it for later time-look changes.
    if(view.warmViewerObjects){
      entry.warmup=new AbortController();
      view.warmViewerObjects(mesh,{signal:entry.warmup.signal}).then(ready=>{
        if(ready && !stopped && entry.mesh===mesh){entry.ready=true;mesh.visible=enabled && !live.stale();view.render?.();}
      }).catch(()=>{});
    }else if(view.renderer3.compileAsync){
      mesh.visible=true;
      let ready;
      try{ready=view.renderer3.compileAsync(view.scene,view.camera);}finally{mesh.visible=false;}
      Promise.resolve(ready).catch(()=>{}).then(()=>{
        if(!stopped && entry.mesh===mesh){entry.ready=true;mesh.visible=enabled && !live.stale();view.render?.();}
      });
    }else{entry.ready=true;mesh.visible=enabled && !live.stale();}
    entry.dirty=true;
  }
  function chosenZones(entry) {
    const byArea=entry.job.areas && entry.zones.filter(z=>entry.job.areas.includes(z.area));
    return byArea?.length?byArea:entry.zones.filter(z=>entry.hitZones.has(z.id));
  }
  function stamp(entry,a,b) {
    if(!a || !b)return;
    for(const zone of entry.zones)if(!entry.hitZones.has(zone.id) && capsuleTouchesPolygon(a,b,entry.width,zone.polygon))entry.hitZones.add(zone.id);
    if(entry.coverage.paint(a,b,entry.width))entry.dirty=true;
    ensureSiteCut()?.paint(a,b,entry.width);
  }
  function progress(entry) {
    const value=live.peek()?.[entry.progressSource]?.state;
    const sensed=value!=null && String(value).trim()!=='' && Number.isFinite(Number(value));
    const percent=sensed?Math.round(Math.max(0,Math.min(100,Number(value)))):Math.round(100*(entry.fraction || 0));
    if(percent!==entry.percent){entry.percent=percent;view.setMowerJobProgress?.(entry.id,percent);}
  }
  function refreshCoverage(entry, now=Date.now()) {
    if(!entry.coverage)return;
    const chosen=chosenZones(entry),key=chosen.map(z=>z.id).join('|');
    if(key!==entry.chosenKey)coverageMesh(entry,chosen);
    if(entry.dirty && now-entry.uploadAt>=500){
      if(entry.texture)entry.texture.needsUpdate=true;
      entry.fraction=entry.coverage.fraction(entry.zoneMask);
      entry.uploadAt=now;entry.dirty=false;entry.percent=null;progress(entry);
    }else if(!entry.dirty)progress(entry);
  }
  function jobStrokes(entry,requireAll=false) {
    const strokes=[...entry.liveStrokes];
    for(const run of entry.job?.runs || []){
      let previous=null;
      for(const [t,lat,lon] of run){
        const point=view.mowerPlanPoint?.(entry.id,{lat,lon});
        if(!point){if(requireAll)return null;previous=null;continue;}
        const p={...point,t};strokes.push([previous || p,p]);previous=p;
      }
    }
    return strokes.sort((a,b)=>a[1].t-b[1].t);
  }
  function ensureSiteCut() {
    if(!siteCut && view.plan.site?.lot?.length>=3)siteCut=createSiteCut(view.plan.site.lot);
    return siteCut;
  }
  function repaintSiteCut() {
    siteCut?.clear();
    const strokes=[];
    for(const entry of jobs.values())if(entry.coverage)
      for(const [a,b] of jobStrokes(entry))strokes.push({a,b,width:entry.width});
    // All mowers share the heading channel: the latest pass wins.
    strokes.sort((a,b)=>a.b.t-b.b.t);
    for(const {a,b,width} of strokes)ensureSiteCut()?.paint(a,b,width);
  }
  function paintHistory(entry) {
    // The keeper can mount modes before its first mower draw establishes the
    // park frame. Keep the response until the shared GPS projection is ready.
    if(!entry.job || entry.coverage)return;
    if(entry.projectionFailedJob===entry.job && entry.projectionFailedWith===view.mowerPlanPoint)return;
    const strokes=jobStrokes(entry,true);
    if(!strokes){entry.projectionFailedJob=entry.job;entry.projectionFailedWith=view.mowerPlanPoint;return;}
    entry.coverage=createCoverage(entry.bounds);entry.hitZones=new Set();entry.chosenKey=null;
    for(const stroke of strokes)stamp(entry,...stroke);
    if(!entry.job.end && live.peek()?.[entry.mower.mower_entity]?.state==='mowing')entry.lastFix=strokes.at(-1)?.[1] || null;
    refreshCoverage(entry);
  }
  function appendFix(entry,fix) {
    if(fix.state!=='mowing' || entry.job?.end){entry.lastFix=null;return;}
    if(entry.lastFix && fix.t<=entry.lastFix.t)return;
    const stroke=[entry.lastFix || fix,fix];
    stamp(entry,...stroke);entry.liveStrokes.push(stroke);entry.lastFix=fix;
  }
  function sameRuns(a=[],b=[]) {
    return a.length===b.length && a.every((run,i)=>run.length===b[i].length
      && run.every((point,j)=>point.every((v,k)=>v===b[i][j][k])));
  }
  async function loadJob(entry, transition=false) {
    if(entry.loading){entry.reload ||= transition;return;}
    if(live.stale() || live.layout()?.available===false)return;
    const epoch=cacheEpoch;entry.loading=true;entry.answered=false;// re-set on a full answer; dropped entries never read it
    entry.fetchedAt=Date.now();
    try{
      const data=await request(withDraft(`api/house/twin/mowers/${encodeURIComponent(entry.id)}/job`));
      if(stopped || epoch!==cacheEpoch || jobs.get(entry.id)!==entry)return;
      // A partial answer (catalogue outage) has no history yet: keep retrying.
      entry.answered=data.ha===true && !data.partial;
      const job=data.ha===false?null:data.job;
      if(!job){
        const hadHistory=!!entry.job || entry.liveStrokes.length>0;
        dropMesh(entry);entry.coverage=null;entry.job=null;entry.lastFix=null;entry.queued=[];entry.liveStrokes=[];
        if(hadHistory)repaintSiteCut();view.setMowerJobProgress?.(entry.id,null);return;
      }
      const historyChanged=entry.job?.start!==job.start || !sameRuns(entry.job?.runs,job.runs);
      if(entry.job?.start!==job.start){
        entry.coverage?.clear();dropMesh(entry);entry.coverage=null;entry.lastFix=null;entry.liveStrokes=[];entry.percent=null;entry.uploadAt=-Infinity;
      }
      entry.job=job;
      // Repaint to fill websocket gaps, merging accepted live strokes by time.
      // Cut occupancy is idempotent; headings must keep the latest pass even
      // when HA history lags behind live fixes (or later fills a newer pass).
      if(entry.coverage){
        if(historyChanged)for(const stroke of jobStrokes(entry))stamp(entry,...stroke);
        refreshCoverage(entry);
      }else paintHistory(entry);
      const liveCount=entry.liveStrokes.length;
      if(entry.coverage){for(const fix of entry.queued)appendFix(entry,fix);entry.queued=[];refreshCoverage(entry);}
      // A gap fill can replay an older pass over another mower's newer one.
      if(historyChanged || entry.liveStrokes.length!==liveCount)repaintSiteCut();
    }catch{/* Unanswered reads retry every minute, even while docked. */}
    finally{
      entry.loading=false;
      if(entry.reload && !stopped && epoch===cacheEpoch && jobs.get(entry.id)===entry){entry.reload=false;void loadJob(entry);}
    }
  }
  function rebuildJobs() {
    clearJobs();
    const sources=live.layout()?.mower_sources || {};
    for(const mower of mowerObjects(view.plan)){
      const linked=zones.filter(z=>z.mower===mower.id);if(!linked.length)continue;
      const width=(Number(mower.deck_width_m)>0?Number(mower.deck_width_m):.40)/FT;
      const entry={id:mower.id,mower,zones:linked,width,bounds:coverageBounds(linked.map(z=>z.polygon),width),
        progressSource:sources[mower.id]?.progress,answered:false,
        job:null,coverage:null,queued:[],liveStrokes:[],lastFix:null,fetchedAt:-Infinity,uploadAt:-Infinity};
      jobs.set(mower.id,entry);void loadJob(entry);
    }
  }
  function tickJobs() {
    const now=Date.now(),states=live.peek();
    let fade=0;
    for(const entry of jobs.values()){
      const state=states?.[entry.mower.mower_entity]?.state;
      if(state==='docked')entry.dockSeen=true;
      if(state!=='mowing'){
        if(entry.loading && state!==entry.state)entry.queued.push({state});
        if(!entry.loading)entry.lastFix=null;
      }
      entry.state=state;
      if(state==='mowing' && entry.dockSeen){entry.dockSeen=false;entry.lastFix=null;entry.queued=[];void loadJob(entry,true);}
      else if(now-entry.fetchedAt>=60000 && (state==='mowing' || (!!entry.job && entry.job.end==null) || !entry.answered))void loadJob(entry);
      paintHistory(entry);
      if(entry.coverage && !entry.loading && entry.queued.length){for(const fix of entry.queued)appendFix(entry,fix);entry.queued=[];}
      refreshCoverage(entry,now);
      if(entry.mesh)entry.mesh.visible=enabled && entry.ready && !live.stale();
      if(entry.job)fade=Math.max(fade,cutFade(entry.job,now));
    }
    siteCut?.setFade(fade);siteCut?.flush(now);
  }
  host?.addEventListener('twinmowerfix',event=>{
    const fix=event.detail,entry=jobs.get(fix?.id);if(!entry)return;
    if(fix.state==='mowing' && entry.dockSeen){entry.dockSeen=false;entry.lastFix=null;entry.queued=[];void loadJob(entry,true);}
    if(!entry.coverage || entry.loading){if(entry.job || entry.loading)entry.queued.push(fix);return;}
    appendFix(entry,fix);
  },options);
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
    clearGeometry();clearJobs(); lastPlan=view.plan;
    siteCut?.dispose();siteCut=null;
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
      const surface=zoneSurface(view,points,LIFT),vertices=surface.attributes.position;
      for(let i=0;i<vertices.count;i++) {
        triangles.push(vertices.getX(i),vertices.getY(i),vertices.getZ(i));tintZones.push(zone.id);
        if(i%3===0)faceZones.push(zone.id);
      }
      surface.dispose();
      points.forEach((a,i)=>{
        const samples=groundSamples(view.plan,a,points[(i+1)%points.length])
          .sort((p,q)=>Math.hypot(p[0]-a[0],p[1]-a[1])-Math.hypot(q[0]-a[0],q[1]-a[1]));
        for(let j=1;j<samples.length;j++){
          edges.push(...vertex(samples[j-1]),...vertex(samples[j]));edgeZones.push(zone.id,zone.id);
        }
      });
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
    paint();rebuildJobs();barKey='';bar();
  }
  function groups() {
    const result=new Map();
    for(const zone of zones)if(selected.has(zone.id)){
      const id=zone.mower || '';if(!result.has(id))result.set(id,[]);result.get(id).push(zone);
    }
    return result;
  }
  function reason(id, list) {
    if(live.stale() || live.layout()?.available===false)return 'Home Assistant is not connected.';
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
    if(!id || (cached && (!cached.retryAt || Date.now()<cached.retryAt)) || pending.has(id) || live.stale() || live.layout()?.available===false)return;
    const epoch=cacheEpoch;
    pending.add(id);
    try{const data=await request(withDraft(`api/house/twin/mowers/${encodeURIComponent(id)}/areas`));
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
      const result=service==='mow'?await request(withDraft(`api/house/twin/mowers/${encodeURIComponent(id)}/mow`),{zones:list.map(z=>z.id)})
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
  function draw(mode, rect) {
    const stale=live.stale();
    if(wasStale && !stale)for(const [id,info]of areas)if(info.retryAt)areas.delete(id);
    wasStale=stale;
    if(lastPlan!==view.plan)rebuild();
    const on=modeShows(mode,'mowing');
    // All keeps the overview's scene tap; selection starts with an explicit Mowing choice.
    selecting=on && !isAllModes(mode,modeIds);
    if(on!==enabled){enabled=on;for(const o of objects)o.visible=on;if(labels)labels.hidden=!on;bar();}
    tickJobs();
    if(!enabled || !labels)return;
    if (!rect) {
      rect = canvas.getBoundingClientRect();
      view.camera.updateMatrixWorld(true);
    }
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
    if(e.defaultPrevented)return;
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
    if(hit){e.preventDefault();select(tint.userData.zoneTriangles[hit.faceIndex],e.shiftKey || performance.now()-start.t>=500);}
    else if(!blocker || blocker.object.userData.terrain || ['ground','pad','hardscape'].includes(blocker.object.userData.kind))select(null);
  },options);
  document.addEventListener('keydown',e=>{if(e.key==='Escape')select(null);},options);
  const rebuilt=()=>{rebuild();barKey='';};
  host?.addEventListener('twinrebuilt',rebuilt,options);host?.addEventListener('twinyardrebuilt',rebuilt,options);
  rebuild();
  return {warmObjects:()=>[...objects,...[...jobs.values()].map(e=>e.mesh).filter(Boolean)],draw,update(mode){draw(mode);bar();},
    key:()=>zones.length?{items:[{swatch:ZONE_COLOR,label:'Mowing zone'},{swatch:SELECTED_COLOR,label:'Selected'}],note:selecting?'Tap a zone to select. Shift or hold to add or remove.':'Hold Mowing to select zones.'}:null,
    stop(){stopped=true;events.abort();clearGeometry();clearJobs();siteCut?.dispose();sheet?.remove();selected.clear();areas.clear();}};
}
export function registerMowing(registerMode) {
  registerMode({id:'mowing',label:'Mowing',icon:'grass',foreground:row=>['mower','lawn_mower'].includes(row.kind) || row.entity_id?.startsWith('lawn_mower.'),mount:mountMowing});
}
