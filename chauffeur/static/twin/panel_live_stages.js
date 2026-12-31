import {roomAt} from './twin_floors.js';
import {hostPoint, freeObjectPoint} from './twin_hosts.js';
import {runFrame, floorPiece, floorPieceFrame} from './kitchen_runs.js';
import {createPanelTest, createGpuTimer, panelTestNotice} from './panel_test.js';
export function contentRoom(plan) {
  const choices = [];
  for (const b of plan.buildings || []) {
    const counts = new Map();
    const add = room => { if (room) counts.set(room.id, (counts.get(room.id) || 0) + 1); };
    for (const item of [...(b.items || []), ...(b.lights || [])]) {
      if (item.state === 'ghost') continue;
      let point;
      try { point = item.host ? hostPoint(b, item.host, (item.offset || 0) + .01) : freeObjectPoint(b, item); } catch { continue; }
      const level = item.level || b.levels?.filter(l => l.elevation <= point[2]).sort((a,b) => b.elevation-a.elevation)[0]?.id;
      add((b.rooms || []).find(r => r.id === (item.host?.floor ?? item.host?.ceiling ?? item.room)) || roomAt(b, level, point));
    }
    for (const run of b.runs || []) {
      if (run.state !== 'ghost') add((floorPiece(run) ? floorPieceFrame(b, run) : runFrame(b, run))?.room);
    }
    for (const r of b.rooms || []) {
      const p = r.polygon || [];
      if (r.state === 'ghost' || p.length < 3) continue;
      const area = Math.abs(p.reduce((sum, v, i) => { const q = p[(i+1)%p.length]; return sum+v[0]*q[1]-q[0]*v[1]; }, 0))/2;
      choices.push({building:b.id, room:r.id, area, content:counts.get(r.id) || 0});
    }
  }
  choices.sort((a,b) => b.content-a.content || b.area-a.area || String(a.building).localeCompare(String(b.building)) || String(a.room).localeCompare(String(b.room)));
  return choices[0] || null;
}
const plants = o => {
  const d = o.userData || {};
  return d.kind === 'planting' || d.kind === 'bed_plant' || d.yardPart === 'plants' || d.yardPart === 'lawn'
    || d.yardPart === 'grass' || d.viewingTree || d.plantInstances || d.plantRenderCell || d.woodNear || d.woodPlants
    || [].concat(o.material || []).some(m => m.name === 'lawn' || m.userData?.grassUniforms || m.userData?.plantSurfaceMap || m.userData?.plantWind);
};
const models = o => { const d = o.userData || {}; return d.modelLod || d.modelRecord || d.modelMaterialKey || d.fixtureModel || d.fixtureModelBatch; };
function matches(o, predicate) { for (let p = o; p; p = p.parent) if (predicate(p)) return true; return false; }

export function createViewerStages(view) {
  const room = contentRoom(view.plan);
  return (name, scope) => {
    const resumeIdle = view.idle?.suspend();
    if (resumeIdle) scope.defer(resumeIdle);
    const saved = view.saveView(), controls = view.controls, enabled = controls.enabled, auto = controls.autoRotate;
    const ratio = view.renderer3.getPixelRatio();
    scope.defer(() => {
      try { view.restoreView(saved); } finally { controls.enabled = enabled; controls.autoRotate = auto; }
    });
    view.cancelCameraMotion?.(); controls.enabled = false; controls.autoRotate = false;
    const inRoom = ['room','room-look','room-walk','lamp'].includes(name);
    if (inRoom && !room) return {skipped:'no-room', metrics:{room_content:0}};
    if (view.levels?.go(inRoom ? room : {level:'house'}, {immediate:true, idle:!inRoom}) === false)
      throw new Error('Panel test framing could not open the view.');
    const offset = view.camera.position.clone().sub(controls.target);
    if (name === 'orbit-half') {
      scope.defer(() => view.renderer3.setPixelRatio(ratio));
      view.renderer3.setPixelRatio(ratio*.5);
    }
    if (name === 'lamp') {
      const undo = view.live?.panelTestLamp?.(room);
      if (!undo) return {skipped:'no-baked-lamp', metrics:{room_content:room?.content || 0}};
      scope.defer(undo);
    }
    const orbit = ['orbit','orbit-half','empty','no-models','no-plants'].includes(name);
    const hidden = [];
    let background, hidingBackground = false;
    const reveal = () => {
      for (const o of hidden.splice(0)) o.visible = true;
      if (hidingBackground) { view.scene.background = background; hidingBackground = false; }
    };
    scope.defer(reveal);
    const metrics = {mixed_hidden_triangles:0, mixed_kept_triangles:0, room_content:room?.content || 0};
    const predicate = name === 'empty' ? () => true : name === 'no-models' ? models : name === 'no-plants' ? plants : null;
    let dirty = true, objects = [], watched = [];
    const changed = () => { dirty = true; };
    const unwatch = () => { for (const o of watched) { o.removeEventListener?.('childadded', changed); o.removeEventListener?.('childremoved', changed); } watched = []; };
    scope.defer(unwatch);
    function refresh() {
      unwatch(); objects = [];
      metrics.mixed_hidden_triangles = metrics.mixed_kept_triangles = 0;
      view.scene.traverse(o => {
        watched.push(o); o.addEventListener?.('childadded', changed); o.addEventListener?.('childremoved', changed);
        if (!(o.isMesh || o.isLine || o.isPoints || o.isSprite)) return;
        let hide = matches(o, predicate);
        const ranges = o.userData?.snapRanges;
        if (ranges?.length && name !== 'empty') {
          let target = 0, other = 0;
          for (const range of ranges) {
            const r = range.frameRow || {};
            const hit = !range.frameRow && hide || name === 'no-models' && (r.kind === 'model' || range.panelModel)
              || r.record?.node && matches(r.record.node, predicate)
              || name === 'no-plants' && r.record?.source?.name === 'lawn';
            if (hit) target += range.count / 3; else other += range.count / 3;
          }
          hide = target >= other;
          if (target && other) {
            if (hide) metrics.mixed_hidden_triangles += other;
            else metrics.mixed_kept_triangles += target;
          }
        }
        if (hide) objects.push(o);
      });
      dirty = false;
    }
    if (predicate) refresh();
    const eye = view.camera.position.clone(), look = controls.target.clone().sub(eye);
    const roomBuilding = view.plan.buildings?.find(b => b.id === room?.building);
    const roomPolygon = roomBuilding?.rooms?.find(r => r.id === room?.room)?.polygon;
    const insideRoom = point => {
      if (!roomPolygon) return false;
      const angle = -(roomBuilding.rotation || 0)*Math.PI/180;
      const dx = point.x/.3048-(roomBuilding.position?.[0] || 0), dy = -point.z/.3048-(roomBuilding.position?.[1] || 0);
      const x = dx*Math.cos(angle)-dy*Math.sin(angle), y = dx*Math.sin(angle)+dy*Math.cos(angle);
      let inside = false;
      for (let i=0,j=roomPolygon.length-1;i<roomPolygon.length;j=i++) {
        const a=roomPolygon[i], b=roomPolygon[j];
        if ((a[1]>y)!==(b[1]>y) && x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]) inside=!inside;
      }
      return inside;
    };
    const horizontal = Math.hypot(look.x,look.z) || 1;
    let walkDistance = 0;
    // Sample the whole segment so a concave room cannot be crossed through a wall.
    if (name === 'room-walk') for (let d=.01;d<=1.00001;d+=.01) {
      const point = eye.clone(); point.x += look.x/horizontal*d; point.z += look.z/horizontal*d;
      if (!insideRoom(point)) break;
      walkDistance=d;
    }
    let elapsed = 0, lastUpdate = 0, updateTotal = 0;
    if (name === 'home-update') Object.assign(metrics, {updates:0, update_ms:null, update_worst_ms:null});
    return {
      metrics,
      settled: () => view.lightingSettled(),
      frame(ms) { elapsed = ms; },
      beforeDraw() {
        const ms = elapsed;
        const angle = name === 'room-look' ? Math.sin(ms*.0006)*.35 : orbit ? ms*.0001 : 0;
        const c = Math.cos(angle), s = Math.sin(angle), target = controls.target;
        view.camera.position.set(target.x+offset.x*c-offset.z*s, target.y+offset.y, target.z+offset.x*s+offset.z*c);
        if (name === 'room-look' || name === 'room-walk') {
          const distance = name === 'room-walk' ? walkDistance*(1-Math.cos(ms*.0008))/2 : 0;
          view.camera.position.set(eye.x+look.x/horizontal*distance, eye.y, eye.z+look.z/horizontal*distance);
          view.camera.lookAt(controls.target.clone().set(view.camera.position.x+look.x*c-look.z*s,
            eye.y+look.y, view.camera.position.z+look.x*s+look.z*c));
        } else view.camera.lookAt(target);
        if (name === 'home-update' && typeof view.live?.panelTestUpdate === 'function' && ms-lastUpdate >= 1000) {
          lastUpdate=ms;
          const start=performance.now(); view.live?.panelTestUpdate?.(); const cost=performance.now()-start;
          metrics.updates++; updateTotal+=cost; metrics.update_ms=updateTotal/metrics.updates;
          metrics.update_worst_ms=Math.max(metrics.update_worst_ms || 0,cost);
        }
        // Apply after the viewer's visibility controllers, and restore before any
        // other consumer sees the scene. No tree mutation, masks or bake rebinding.
        if (!predicate) return;
        if (dirty) refresh();
        if (name === 'empty') { background = view.scene.background; hidingBackground = true; view.scene.background = null; }
        for (const o of objects) if (o.visible) { hidden.push(o); o.visible = false; }
      },
      afterDraw:reveal,
    };
  };
}

export function mountPanelTest(host, view, save, blockRecorder = null) {
  const text = panelTestNotice(host);
  const id = [...crypto.getRandomValues(new Uint8Array(16))].map(v => v.toString(16).padStart(2,'0')).join('');
  const test = createPanelTest({id, tier:view.tier, blockRecorder, plantCards:()=>view.plantCards, gpu:view.renderer, canvas:view.renderer3.domElement, text,
    ready:() => view.ready, settled:() => view.lightingSettled(), lightingWaits:() => view.lightingWaits(), streetSettled:() => view.streetSettled(), lightingState:() => view.lightingStatus(),
    neighbourhood:() => ({enabled:view.neighbourhoodEnabled, showing:!!(view.neighbourhood?.group.parent || view.neighbourhood?.capturing)}),
    stats:() => view.stats(), liveUpdates:() => view.live?.updateStats?.() || {count:0,ms:0}, enter:createViewerStages(view), save,
    gpuTimer:() => createGpuTimer(view.renderer3.getContext())});
  const stop = test.stop;
  test.stop = () => { text.remove(); return stop(); };
  return test;
}
