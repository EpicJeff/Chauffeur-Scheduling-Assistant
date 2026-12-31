import { elementFootprintIn, runFrame, runError, runFit, runSlideAt, defaultRunAt, defaultRunElements, BUILT_IN_PRESETS, builtInPreset, BATH_PRESETS, bathPreset, elementSpec, faceWindows } from '../kitchen_runs.js';
import { roomFireplaceFrame, roomFireplaceError, defaultRoomFireplaceAt } from '../room_fireplaces.js';
import { isSceneSearchTarget } from './scene_search_target.js';
import { roomInQuestion } from './room_context.js';
import { solarPlanes, solarUV } from '../twin_solar.js';
import { report } from './api.js';
import { snapTo } from './snap.js';
import { hostPoint } from '../twin_hosts.js';
import { contains } from '../twin_generator.js';
import { stairShelf } from './stair_shelf.js';
import { fitStairWidth, stairWidthFaces } from '../twin_stairs.js';
import { stairProblem } from './local_ops.js';
import { porchRect, porchHost } from './porch_snap.js';
import { refuseSideDrawing } from './floor_draw_guard.js';
import { itemOperation } from './library.js';
import { cleanerEntries } from '../live/cleaner_models.js';
import { mowerEntries } from '../live/mower_models.js';
import { chimneyPlacement } from './place.js';

const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const BUILT_IN_PRESET_LABELS = {
  bookcase_wall: 'Bookcase wall', fireplace_alcoves: 'Fireplace alcoves', mudroom_bench: 'Mudroom bench',
  laundry_wall: 'Laundry wall', nook_bench: 'Nook bench', window_seat: 'Window seat', desk: 'Desk', hook_rail: 'Hook rail',
};
const drawingTools = ['add-chimney', 'draw-room', 'add-porch', 'draw-wall', 'split-room', 'add-door', 'add-window', 'add-fireplace', 'add-run', 'add-built-in', 'add-bath', 'add-bath-floor', 'add-island', 'add-table', 'add-anchor', 'add-stair', 'add-solar-zone', 'add-meter', 'add-electric-panel', 'add-charger', 'add-parking', 'add-mower', 'add-mower-dock', 'add-robot-vacuum', 'add-robot-mop', 'add-cleaner-dock'];

export function createDraw({ view, tools, getPlan, op, gesture, canEdit, signal, onInteract, panel, surfaceAt, groundPoint, dock, visibility, cancelOtherDrawing }) {
  const el = id => document.getElementById(id), canvas = view.renderer3.domElement;
  const editingRoom = () => {
    const floor = tools.floor(), context = roomInQuestion(getPlan(), tools.selection(), floor, { host: false });
    return context?.building === floor?.building ? context?.room : null;
  };
  let tool = null, points = [], press = null, anchorKind = 'light';
  const cleanerTool = () => ['add-robot-vacuum','add-robot-mop','add-cleaner-dock'].includes(tool);
  const robotTool = () => mowerTool() || cleanerTool();
  const mowerTool = () => tool === 'add-mower' || tool === 'add-mower-dock';
  let stair = null, stairFields = null, lastStairClick = null, manualWidth = false;
  let porchRoof = 'shed', porchOptions = null, presetPicker = null, dismissedPickerEvent = null;
  const closePresetPicker = (restoreFocus = false) => {
    if (!presetPicker) return;
    presetPicker.remove(); presetPicker = null;
    if (restoreFocus) {
      const button = el(tool==='add-bath'?'rail-add-bath':'rail-add-built-in');
      button?.focus?.();
      if (button && document.activeElement !== button) button.closest?.('details')?.querySelector('summary')?.focus?.();
    }
  };
  let saving = Promise.resolve(), inbox = Promise.resolve(), run = 0;
  // A click that places something on a wall or a room waits until the changes
  // before it are saved, so it sees the walls they made and is never dropped.
  // Waiting clicks from an ended or replaced tool (`run` moved on) are dropped.
  const enqueue = work => {
    const at = run;
    inbox = inbox.then(() => saving).then(() => { if (run === at) return work(); }).catch(report);
  };
  const note = text => { el('draw-note').textContent = text; el('draw-tools').hidden = !text; };
  const outline = polygon => {
    const key = tools.floor()?.key;
    const screen = polygon.map(p => view.screenOfFloor(...p, key)).filter(Boolean);
    el('editor-drag-outline').setAttribute('points', screen.map(p => p.join(',')).join(' '));
  };
  function release() {
    if (!press) return;
    const previous = press; press = null;
    view.controls.enabled = previous.enabled;
    if (canvas.hasPointerCapture(previous.id)) canvas.releasePointerCapture(previous.id);
  }
  function cancel() {
    dismissedPickerEvent = null;
    closePresetPicker();
    porchOptions?.remove(); porchOptions = null;
    dock?.properties.clear(tool === 'add-stair' ? el('piece-card') : el('draw-options'));
    if (tool === 'add-stair') { delete el('piece-card').dataset.stairDraft; el('piece-card').hidden = true; stair = null; stairFields = null; lastStairClick = null; }
    ++run; release(); tool = null; points = []; outline([]); note(''); tools.setTool('select');
    for (const name of drawingTools) el(`rail-${name}`).setAttribute('aria-pressed', 'false');
  }
  // Ends this tool once its change is saved, unless another tool took over.
  const done = () => { const at = run; return () => { if (run === at) cancel(); }; };
  function snap(p, from) {
    const { building, level } = tools.floor();
    if (tool === 'add-porch') {
      const host = wallAt(p, building.walls.filter(w => w.level === level.id && w.exterior && w.kind !== 'separator' && w.state !== 'ghost'));
      if (host) {
        const axis = Math.abs(host.wall.to[0] - host.wall.from[0]) < 1e-8 ? 1
          : Math.abs(host.wall.to[1] - host.wall.from[1]) < 1e-8 ? 0 : null;
        if (axis !== null) host.point[axis] = Math.round(host.point[axis] * 12) / 12;
        return host.point;
      }
    }
    const below = building.levels.filter(l => l.elevation < level.elevation).sort((a, b) => b.elevation - a.elevation)[0];
    const anchors = (building.anchors || []).flatMap(a => {
      try { return [hostPoint(building, a.host).slice(0, 2)]; } catch { return []; }
    });
    const screen = view.screenOfFloor(...p, tools.floor().key);
    const nearby = screen && view.floorAt(screen[0] + 12, screen[1], tools.floor().key);
    const reach = Math.max(.25, Math.min(1, nearby ? distance(nearby, p) : 1));
    const snapped = snapTo(p, { from, reach, joints: (building.joints || []).filter(j => j.level === level.id),
      walls: building.walls.filter(w => w.level === level.id), anchors,
      below: building.walls.filter(w => w.level === below?.id) });
    // Quantize only the unconstrained coordinate of an axis-aligned snap.
    if (snapped.target === 'right_angle') {
      const axis = snapped.point[0] === from[0] ? 1 : 0;
      snapped.point[axis] = Math.round(snapped.point[axis] * 12) / 12;
    } else if (['line', 'extension', 'below'].includes(snapped.target)) {
      const walls = building.walls.filter(w => w.level === (snapped.target === 'below' ? below?.id : level.id));
      const wall = walls.find(w => {
        const d = w.to.map((v, i) => v - w.from[i]);
        return Math.abs(d[0] * (snapped.point[1] - w.from[1]) - d[1] * (snapped.point[0] - w.from[0])) < 1e-8;
      });
      const axis = wall && (Math.abs(wall.to[0] - wall.from[0]) < 1e-8 ? 1
        : Math.abs(wall.to[1] - wall.from[1]) < 1e-8 ? 0 : null);
      if (axis !== null && axis !== undefined) snapped.point[axis] = Math.round(snapped.point[axis] * 12) / 12;
    }
    return snapped.point;
  }
  function wallAt(p, walls = tools.floor().building.walls.filter(w => w.level === tools.floor().level.id)) {
    return walls.map(wall => {
      const d = wall.to.map((v, i) => v - wall.from[i]), length = Math.hypot(...d);
      const at = length ? Math.max(0, Math.min(length, d.reduce((n, v, i) => n + (p[i] - wall.from[i]) * v, 0) / length)) : 0;
      const point = wall.from.map((v, i) => v + d[i] * at / (length || 1));
      return { wall, at, point, length, distance: distance(p, point) };
    }).filter(row => row.distance <= 1).sort((a, b) => a.distance - b.distance)[0];
  }
  function stairPoint(p) {
    if (points.length<2) return snap(p,points.at(-1));
    const a=points.at(-2),b=points.at(-1),size=distance(a,b),normal=[-(b[1]-a[1])/size,(b[0]-a[0])/size];
    const along=Math.round(((p[0]-b[0])*normal[0]+(p[1]-b[1])*normal[1])*12)/12;
    return b.map((v,i)=>v+normal[i]*along);
  }
  function stairDraft() {
    const {building}=tools.floor(),rise_to=building.levels.find(l=>l.id===stair.to_level)?.elevation;
    return {...stair,rise_to,from:points[0],to:points.at(-1),...(points.length>=3?{path:points.map(p=>[...p])}:{})};
  }
  function checkStair() {
    return points.length>=2?stairProblem(tools.floor().building,stairDraft()):null;
  }
  function finishStair() {
    if (tool!=='add-stair'||points.length<2||!canEdit()) return;
    const problem=checkStair();
    if (problem) { note(problem);return; }
    const {building}=tools.floor();
    return save({op:'add_stair',building:building.id,...stair,from:points[0],to:points.at(-1),
      width:stair.width_auto?'auto':stair.width,
      ...(points.length>=3?{path:points.map(p=>[...p])}:{})}).then(done()).catch(report);
  }
  function save(operation, nameRoom = false) {
    const at = run;
    // Keep every corner even when the person clicks faster than a round saves.
    const result = saving.then(() => gesture(async () => {
      const before = getPlan().buildings.find(b => b.id === operation.building)?.rooms || [];
      const old = new Set(before.map(r => r.id));
      await op(operation);
      const added = (getPlan().buildings.find(b => b.id === operation.building)?.rooms || []).filter(r => !old.has(r.id));
      const porch = operation.op === 'add_porch' && added.find(room => room.kind === 'porch');
      if (porch && run === at) {
        cancel(); tools.select({ pieceId: porch.id, buildingId: operation.building });
      }
      if (nameRoom) for (const room of added.slice(0, 1)) {
        const answer = window.promptInput('Name the new room', 'What is the new room called? Skip keeps Room.', { value: '', placeholder: 'Room' });
        const button = el('cc-input-cancel-btn'), label = button.textContent;
        button.textContent = 'Skip';
        let name;
        try { name = await answer; } finally { button.textContent = label; }
        if (name?.trim()) await op({ op: 'set', building: operation.building, id: room.id, field: 'name', value: name.trim() });
      }
    }));
    saving = result.catch(() => {});
    return result;
  }
  function porchFloor() {
    const { building, level } = tools.floor();
    return {
      walls: (building.walls || []).filter(w => w.level === level.id),
      joints: (building.joints || []).filter(j => j.level === level.id && !j.derived),
      rooms: (building.rooms || []).filter(r => r.level === level.id),
    };
  }
  function savePorch(polygon) {
    const { building, level } = tools.floor();
    const floor = porchFloor(), host = porchHost(polygon, floor.walls, floor.rooms, porchRoof);
    if (!host) { note('Draw the porch against an outside wall.'); return; }
    const spans = [0, 1].map(i => Math.max(...polygon.map(p => p[i])) - Math.min(...polygon.map(p => p[i])));
    if (Math.min(...spans) < 4) { note('A porch needs at least 4 by 4 feet.'); return; }
    return save({ op: 'add_porch', building: building.id, level: level.id, polygon, roof: porchRoof, host_wall: host.id }).catch(report);
  }
  async function choose(name) {
    if (!canEdit()) return;
    cancel();
    if (['draw-wall', 'draw-room', 'add-porch', 'split-room'].includes(name) && refuseSideDrawing(view)) return;
    if (!tools.floor() && !['add-mower', 'add-mower-dock'].includes(name)) { panel.message('Add a floor before drawing.'); return; }
    if (name === 'split-room' && !editingRoom()) { panel.message('Select the room to split first.'); return; }
    if (name === 'add-stair') {
      const { building, level } = tools.floor();
      const target = building.levels.filter(l => l.elevation > level.elevation).sort((a, b) => a.elevation - b.elevation)[0];
      if (!target) { panel.message('Add a floor above this one before adding stairs.'); return; }
      tools.select(null);
      manualWidth=false;
      stair = { level: level.id, width: 3, to_level: target.id, style: 'closed', opening: 'headroom', rail: 'both',
        railing: { look: 'wood_spindles', left: 'auto', right: 'auto', guard: true } };
      const card = el('piece-card'); card.dispatchEvent(new Event('fixturecardrelease')); card.replaceChildren(); card.hidden = false; card.dataset.stairDraft = 'true';
      const title = document.createElement('h3'); title.textContent = 'Add stair'; card.append(title);
      stairFields=stairShelf(card, stair, building, { canEdit, report, draft:true, change: (field, value) => {
        if (stair) {
          if(field==='width'){
            if(value==='auto'){
              stair.width_auto=true;
              if(points.length===2){Object.assign(stair,fitStairWidth(building,stairDraft())||{});points=[stair.from,stair.to];}
            }else {manualWidth=true;stair.width=value;delete stair.width_auto;}
          }else {
            stair[field]=value;
            if(field==='to_level'&&points.length===2&&stair.width_auto){
              const fit=fitStairWidth(building,stairDraft());
              if(fit){Object.assign(stair,fit);points=[fit.from,fit.to];}
            }
          }
          stairFields?.refreshShape();outline(points);
          if (points.length>=2) note(checkStair()||'Click each turn, then double-click the head of the stair.');
        }
      } });
    }
    if (name === 'add-anchor') {
      const kind = await window.promptChoice('Add anchor', 'What belongs here?',
        ['light', 'switch', 'outlet', 'fan', 'camera', 'sensor'].map(value => ({ value, label: value[0].toUpperCase() + value.slice(1) })));
      if (!kind || !canEdit()) return;
      anchorKind = kind;
    }
    if(name==='add-solar-zone'){
      tools.select(null);view.setView?.('ext');
      if(view.state?.camera==='top')view.setCamera?.('front');
    }
    ++run; tool = name; tools.setTool(name); el(`rail-${name}`).setAttribute('aria-pressed', 'true');
    if (name === 'add-porch') {
      porchRoof = 'shed';
      porchOptions = document.createElement('label'); porchOptions.textContent = 'Roof';
      const input = document.createElement('select'); input.setAttribute('aria-label', 'Roof');
      for (const value of ['shed', 'gable', 'none']) {
        const option = document.createElement('option'); option.value = value; option.textContent = value[0].toUpperCase() + value.slice(1); input.append(option);
      }
      input.value = porchRoof; input.addEventListener('change', () => { porchRoof = input.value; });
      porchOptions.append(input); el('draw-options').append(porchOptions);
    }
    note(({ 'add-robot-vacuum':'Click a floor to place the robot vacuum.', 'add-robot-mop':'Click a floor to place the robot mop.', 'add-cleaner-dock':'Click a floor to place the cleaner dock.', 'add-stair': 'Click the foot of the stair on this floor.', 'add-mower':'Click the ground or a floor to place the robot mower.', 'add-mower-dock':'Click the ground or a floor to place the mower dock.', 'add-charger':'Click the wall face where the charger goes.', 'add-parking':'Click a floor or the ground to place a 9 × 18 ft parking spot.', 'add-solar-zone':'Click a clear roof plane to place a solar zone.', 'add-meter':'Click the wall face where the meter goes.', 'add-electric-panel':'Click the wall face where the electric panel goes.', 'draw-room': 'Drag a rectangle, or click corners and close on the first corner.',
      'draw-wall': 'Click wall corners. Escape or a double click ends the chain.',
      'split-room': 'Click two walls of this room to draw the split.',
      'add-run':'Click a wall inside a room where the kitchen goes.',
      'add-bath':'Click a wall inside a room where the bathroom goes.',
      'add-built-in':'Click a wall inside a room where the built-in goes.',
      'add-bath-floor':'Click a bathroom floor where the tub goes.',
      'add-island':'Click a room floor where the island goes.',
      'add-table':'Click a room floor where the table goes.',
      'add-fireplace':'Click a wall inside a room where the fireplace goes.',
      'add-anchor': 'Click a wall or a room surface. Lights and fans go on its ceiling.' })[name]
      || `Click a wall where the ${name === 'add-door' ? 'door' : 'window'} goes. It starts 3 feet wide.`);
    if (name === 'add-porch') note('Drag out from an outside wall.');
    if (name === 'add-chimney') note('Click a roof or an outside wall to place a chimney.');
    if (dock) {
      el('draw-options-title').textContent = el(`rail-${name}`).getAttribute('aria-label');
      el('draw-options-note').textContent = el('draw-note').textContent;
      dock.properties.render(name === 'add-stair' ? el('piece-card') : el('draw-options'), {
        crumbs: [el('draw-options-title').textContent], tool: true, back: cancel });
    }
  }
  // A person clicks the wall they see, its face a few feet up, on any floor
  // shown. The 3D hit names that wall's building and floor and a point on its
  // line; the floor-plane point is only the fallback (a straight-down look at
  // the top of a wall, where the ray never crosses the wall's face).
  function wallHit(event) {
    const surface = surfaceAt?.(event, { skip: ['room', 'porch_post', 'porch_stair', 'porch_door','porch_fireplace','room_fireplace','run'] });
    if (surface?.kind !== 'wall' || surface.piece.kind === 'separator') return null;
    const level = surface.building.levels.find(l => l.id === surface.piece.level);
    const z = surface.point[2] - (level?.elevation || 0), height = surface.piece.height || level?.ceiling || 0;
    if (!level || !(z >= -1 && z <= height + 1)) return null;
    return { building: surface.building.id, level: level.id, wall:surface.piece.id, side:surface.side, point: surface.point.slice(0, 2) };
  }
  function splitPoint(p) {
    const room = editingRoom();
    if (!room) return null;
    const edges = room.polygon.map((from, i) => ({ from, to: room.polygon[(i + 1) % room.polygon.length] }));
    const boundary = wallAt(p, edges);
    return boundary && wallAt(boundary.point)?.point;
  }
  function click(p, hit = null, screen = null) {
    const { building, level } = tools.floor();
    if (tool === 'add-stair') {
      if (lastStairClick && (distance(p,lastStairClick.p)<.01 || screen &&
        screen.at-lastStairClick.at>=0 && screen.at-lastStairClick.at<=500 &&
        Math.hypot(screen.x-lastStairClick.x,screen.y-lastStairClick.y)<=6)) return;
      const point = stairPoint(p);
      if (points.length && distance(points.at(-1),point)<.01) return;
      if (points.length>=5) { note(checkStair()||'Double-click the head of the stair to finish.');return; }
      points.push(point);
      if(points.length===2){
        const draft=stairDraft(),faces=stairWidthFaces(building,draft)?.sides;
        const clear=faces?(faces[1]??Infinity)+(faces[-1]??Infinity):Infinity;
        if(stair.width_auto||!manualWidth&&clear>=2&&clear<=8){
          stair.width_auto=true;const fit=fitStairWidth(building,draft);
          if(fit){Object.assign(stair,fit);points=[fit.from,fit.to];}
        }
      }
      if (points.length>=3) {stair.path=points.map(p=>[...p]);delete stair.width_auto;}
      stair.from=points[0];stair.to=points.at(-1);
      const problem=checkStair();
      if (points.length===5 && problem) {
        points.pop();stair.path=points.map(p=>[...p]);
        stairFields?.refreshShape();outline(points);note(problem);return;
      }
      lastStairClick={p:[...p],...screen};
      stairFields?.refreshShape();outline(points);
      note(problem||'Click each turn, then double-click the head of the stair.');
      if (points.length===5) return finishStair();
      return;
    }
    if (tool === 'draw-room' || tool === 'add-porch') {
      if (points.length >= 3 && distance(p, points[0]) <= 1) {
        const polygon = points; points = []; outline([]);
        if (tool === 'add-porch') savePorch(polygon);
        else save({ op: 'draw_room', building: building.id, level: level.id, polygon }).catch(report);
      } else { points.push(snap(p, points.at(-1))); outline(points); }
    } else if (tool === 'draw-wall' || tool === 'split-room') {
      const point = tool === 'split-room' ? splitPoint(p) : snap(p, points.at(-1));
      if (!point) { note('Click a wall of this room.'); return; }
      if (!points.length) { points = [point]; outline(points); return; }
      const from = points[0];
      if (distance(from, point) < 1) return;
      const splitting = tool === 'split-room', room = editingRoom()?.id;
      points = splitting ? [] : [point]; outline(points);
      save({ op: splitting ? 'split_room' : 'add_wall', building: building.id, level: level.id,
        ...(splitting ? { room } : {}), from, to: point }, splitting).then(splitting ? done() : () => {}).catch(report);
    } else {
      const target = wallAt(p, building.walls.filter(w => w.level === level.id && w.kind !== 'separator'));
      if (tool === 'add-anchor') {
        let host;
        if (target) {
          const d = target.wall.to.map((v, i) => v - target.wall.from[i]);
          const side = d[0] * (p[1] - target.point[1]) - d[1] * (p[0] - target.point[0]) >= 0 ? 'left' : 'right';
          host = { wall: target.wall.id, side, at: target.at, z: Math.min(4, level.ceiling / 2) };
        } else {
          const room = building.rooms.find(r => r.level === level.id && r.state !== 'ghost' && contains(r.polygon, p));
          if (!room) { note('Click a wall or a room surface.'); return; }
          const xs = room.polygon.map(q => q[0]), ys = room.polygon.map(q => q[1]);
          host = { [['light', 'fan'].includes(anchorKind) ? 'ceiling' : 'floor']: room.id,
            u: (p[0] - Math.min(...xs)) / (Math.max(...xs) - Math.min(...xs)),
            v: (p[1] - Math.min(...ys)) / (Math.max(...ys) - Math.min(...ys)) };
        }
        save({ op: 'add_anchor', building: building.id, kind: anchorKind, host }).then(done()).catch(report); return;
      }
      if(tool==='add-run'){
        const b=hit&&getPlan().buildings.find(b=>b.id===hit.building)||building;
        const wall=hit?.wall&&b.walls.find(w=>w.id===hit.wall)||target?.wall;
        if(!wall){note('Click a wall inside a room where the kitchen goes.');return;}
        const d=wall.to.map((v,i)=>v-wall.from[i]),length=Math.hypot(...d),point=hit?.point||p;
        const side=hit?.side||((d[0]*(p[1]-wall.from[1])-d[1]*(p[0]-wall.from[0]))>=0?'left':'right');
        const at=point.reduce((n,v,i)=>n+(v-wall.from[i])*d[i]/length,0),host={wall:wall.id,side};
        // Ask the same defaults as add_run: use the widest clear span, then
        // clamp the clicked left end. A blocked clicked spot leaves at to the op.
        const defaults=defaultRunElements(Infinity),defaultWidth=defaults.reduce((n,e)=>n+elementFootprintIn({},e),0)/12;
        const defaultAt=defaultRunAt(b,wall,side,defaultWidth),elements=defaultAt===null?defaultRunElements(0):defaults;
        const r={host,at,elements},f=runFrame(b,r),width=elements.reduce((n,e)=>n+elementFootprintIn(r,e),0)/12;
        if(f)r.at=runSlideAt(r,f,at);
        const reason=runError(b,r);if(reason){note(reason);return;}
        const fits=f.line.end-f.line.start>=width&&!runFit(b,r).some(i=>['wall_end','door','fireplace','run'].includes(i.kind));
        const before=new Set((b.runs||[]).map(r=>r.id)),finish=done();
        save({op:'add_run',building:b.id,wall:wall.id,side,elements,...(fits?{at:r.at}:{})}).then(()=>{
          const added=getPlan().buildings.find(x=>x.id===b.id)?.runs?.find(r=>!before.has(r.id));
          finish();if(added){visibility?.show?.(added.id);visibility?.unlock?.(added.id);tools.select({pieceId:added.id,buildingId:b.id});}
        }).catch(error=>{note(error.message);report(error);});return;
      }
      if(tool==='add-built-in'||tool==='add-bath'){
        const bath=tool==='add-bath',presetFn=bath?bathPreset:builtInPreset,word=bath?'bathroom':'built-in';
        closePresetPicker();
        const b=hit&&getPlan().buildings.find(b=>b.id===hit.building)||building;
        const wall=hit?.wall&&b.walls.find(w=>w.id===hit.wall)||target?.wall;
        if(!wall){note(`Click a wall inside a room where the ${word} goes.`);return;}
        const d=wall.to.map((v,i)=>v-wall.from[i]),length=Math.hypot(...d),point=hit?.point||p;
        const side=hit?.side||((d[0]*(p[1]-wall.from[1])-d[1]*(p[0]-wall.from[0]))>=0?'left':'right');
        const at=point.reduce((n,v,i)=>n+(v-wall.from[i])*d[i]/length,0);
        const sample=presetFn(b,wall.id,side,bath?'single_vanity':'bookcase_wall',at);
        if(typeof sample==='string'){note(sample);return;}
        const reason=runError(b,sample[0]);if(reason){note(reason);return;}
        const available=bath?BATH_PRESETS:BUILT_IN_PRESETS.filter(preset=>preset!=='fireplace_alcoves'||typeof builtInPreset(b,wall.id,side,preset,at)!=='string');
        const menu=document.createElement('div');
        menu.id=bath?'bath-preset-picker':'built-in-preset-picker';menu.className='editor-preset-picker';
        menu.setAttribute('role','menu');menu.setAttribute('aria-labelledby',bath?'bath-preset-title':'built-in-preset-title');
        const heading=document.createElement('div');heading.id=bath?'bath-preset-title':'built-in-preset-title';heading.className='editor-preset-title';heading.setAttribute('role','presentation');heading.textContent=bath?'Choose a bathroom':'Choose a built-in';menu.append(heading);
        for(const preset of available){
          const btn=document.createElement('button');btn.type='button';btn.setAttribute('role','menuitem');
          if(bath)btn.dataset.bathPreset=preset;else btn.dataset.builtInPreset=preset;btn.textContent=bath?{single_vanity:'Single vanity',double_vanity:'Double vanity',vanity_tower:'Vanity and tower',toilet:'Toilet',alcove_tub:'Alcove tub',walk_in_shower:'Walk-in shower',tub_shower:'Tub and shower'}[preset]:BUILT_IN_PRESET_LABELS[preset];
          btn.addEventListener('click',()=>{
            closePresetPicker(true);
            const curBuilding=getPlan().buildings.find(x=>x.id===b.id)||b;
            let place={at};
            const candidate=presetFn(curBuilding,wall.id,side,preset,at);
            if(Array.isArray(candidate)&&candidate.length){
              const first=candidate[0],f=!first.fill&&runFrame(curBuilding,first);
              if(f){
                const centred=preset==='window_seat'&&faceWindows(f.line,curBuilding).length>0;
                if(centred){
                  place={at};
                }else{
                  first.at=runSlideAt(first,f,at);
                  const width=first.elements.reduce((n,e)=>n+elementFootprintIn(first,e),0)/12;
                  const fits=f.line.end-f.line.start>=width&&!runFit(curBuilding,first).some(i=>['wall_end','door','fireplace','run'].includes(i.kind));
                  place=fits?{at:first.at}:{};
                }
              }
            }
            const before=new Set((curBuilding?.runs||[]).map(r=>r.id)),finish=done();
            save({op:'add_run',building:b.id,wall:wall.id,side,kind:bath?'bath':'built_in',preset,...place}).then(()=>{
              const added=(getPlan().buildings.find(x=>x.id===b.id)?.runs||[]).filter(r=>!before.has(r.id));
              finish();
              for(const item of added){visibility?.show?.(item.id);visibility?.unlock?.(item.id);}
              if(added[0])tools.select({pieceId:added[0].id,buildingId:b.id});
            }).catch(error=>{note(error.message);report(error);});
          });
          menu.append(btn);
        }
        (document.querySelector('.editor-shell')||document.body).append(menu);
        const box=menu.getBoundingClientRect?.()||{width:220,height:320};
        const x=screen?.x??Math.round((window.innerWidth||1280)/2),y=screen?.y??Math.round((window.innerHeight||800)/2);
        menu.style.left=`${Math.max(8,Math.min(x,(window.innerWidth||1280)-(box.width||220)-8))}px`;
        menu.style.top=`${Math.max(8,Math.min(y,(window.innerHeight||800)-(box.height||320)-8))}px`;
        menu.addEventListener('keydown',ev=>{
          if(!['ArrowDown','ArrowUp','Home','End'].includes(ev.key))return;
          ev.preventDefault();ev.stopPropagation();
          const buttons=[...menu.querySelectorAll('button')];const idx=buttons.indexOf(document.activeElement);
          const next=ev.key==='Home'?0:ev.key==='End'?buttons.length-1:(idx+(ev.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length;
          buttons[next]?.focus();
        });
        presetPicker=menu;note('Choose a built-in preset, or press Escape to cancel.');
        menu.querySelector('button')?.focus?.();
        return;
      }
      if(tool==='add-fireplace'){
        const b=hit&&getPlan().buildings.find(b=>b.id===hit.building)||building;
        const wall=hit?.wall&&b.walls.find(w=>w.id===hit.wall)||target?.wall;
        if(!wall){note('Click a wall inside a room where the fireplace goes.');return;}
        const d=wall.to.map((v,i)=>v-wall.from[i]),length=Math.hypot(...d),point=hit?.point||p;
        const side=hit?.side||((d[0]*(p[1]-wall.from[1])-d[1]*(p[0]-wall.from[0]))>=0?'left':'right');
        const at=point.reduce((n,v,i)=>n+(v-wall.from[i])*d[i]/length,0);
        const fp={host:{wall:wall.id,side},at,placement:'breast'};
        const frame=roomFireplaceFrame(b,fp);
        if(frame)fp.at=Math.max(frame.start+3,Math.min(frame.end-3,at));
        if(roomFireplaceError(b,fp))fp.at=defaultRoomFireplaceAt(b,wall,side)??fp.at;
        const reason=roomFireplaceError(b,fp);if(reason){note(reason);return;}
        const before=new Set((b.fireplaces||[]).map(f=>f.id)),finish=done();
        save({op:'add_fireplace',building:b.id,wall:wall.id,side,at:fp.at,placement:'breast'}).then(()=>{
          const added=getPlan().buildings.find(x=>x.id===b.id)?.fireplaces?.find(f=>!before.has(f.id));
          finish();if(added){visibility?.show?.(added.id);visibility?.unlock?.(added.id);tools.select({pieceId:added.id,buildingId:b.id});}
        }).catch(error=>{note(error.message);report(error);});return;
      }
      const kind = tool === 'add-door' ? 'door' : 'window';
      const host = hit && getPlan().buildings.find(b => b.id === hit.building);
      const spot = host && wallAt(hit.point, host.walls.filter(w => w.level === hit.level && w.kind !== 'separator'));
      const chosen = spot ? { building: host, target: spot } : target && { building, target };
      if (!chosen) { note(`Click a wall where the ${kind} goes.`); return; }
      const { length } = chosen.target;
      if (length < .5) { window.showGlobalAlert('Choose a wall at least 0.5 ft long.'); return; }
      const width = Math.min(3, length);
      const operation = { op: 'add_opening', building: chosen.building.id, wall: chosen.target.wall.id, kind, width,
        at: Math.max(width / 2, Math.min(length - width / 2, chosen.target.at)) };
      save(operation).then(done()).catch(report);
    }
  }
  for (const name of drawingTools) {
    el(`rail-${name}`).disabled = false;
    el(`rail-${name}`).addEventListener('click', () => { if (!el(`rail-${name}`).closest('[inert]')) choose(name).catch(report); }, { signal });
  }
  el('draw-cancel').addEventListener('click', () => { cancel(); cancelOtherDrawing?.(); }, { signal });
  el('rail-delete').disabled = false;
  el('rail-delete').addEventListener('click', () => {
    if (!canEdit()) return;
    const selection = tools.selection(); cancel();
    if (!selection.id) { panel.message('Select a piece to delete first.'); return; }
    tools.deleteSelected().catch(report);
  }, { signal });
  el('rail-add-level').disabled = false;
  el('rail-add-level').addEventListener('click', async () => {
    if (!canEdit() || !tools.floor()) return;
    cancel();
    const { building } = tools.floor();
    const name = await window.promptInput('Add floor', 'Name the new floor.', { value: `Floor ${building.levels.length + 1}` });
    if (!name?.trim() || !canEdit()) return;
    const highest = [...building.levels].sort((a, b) => b.elevation - a.elevation)[0];
    try { await save({ op: 'add_level', building: building.id, name: name.trim(),
      elevation: highest.elevation + highest.ceiling, ceiling: highest.ceiling }); } catch (error) { report(error); }
  }, { signal });
  document.addEventListener('keydown', event => {
    if (isSceneSearchTarget(event.target) || !['Escape','Enter'].includes(event.key) || !tool || event.defaultPrevented
      || event.target.closest?.('input, textarea, select, [contenteditable="true"]')
      || document.querySelector('#cc-input-modal:not(.hidden), #cc-choice-modal:not(.hidden), #cc-confirm-modal:not(.hidden)')) return;
    if (event.key==='Enter' && tool!=='add-stair') return;
    event.preventDefault(); event.stopImmediatePropagation();
    if (event.key==='Enter') enqueue(finishStair);
    else if (presetPicker) { closePresetPicker(true); note('Click a wall inside a room where the built-in goes.'); }
    else cancel();
  }, { capture: true, signal });
  document.addEventListener('pointerdown', event => {
    if (!presetPicker || presetPicker.contains(event.target)) return;
    dismissedPickerEvent = event;
    // A task, not a microtask: a trusted event runs microtasks between listeners, before pointerDown sees the marker.
    setTimeout(() => { if (dismissedPickerEvent === event) dismissedPickerEvent = null; }, 0);
    closePresetPicker();
    if (tool === 'add-bath') note('Click a wall inside a room where the bathroom goes.');
    if (tool === 'add-built-in') note('Click a wall inside a room where the built-in goes.');
  }, { capture: true, signal });
  canvas.addEventListener('dblclick', event => {
    if (!tool) return;
    event.preventDefault(); event.stopImmediatePropagation();
    if (tool === 'draw-wall') cancel();
    else if (tool === 'add-stair') enqueue(finishStair);
  }, { capture: true, signal });
  signal.addEventListener('abort', () => { closePresetPicker(); release(); }, { once: true });
  return {
    active: () => !!tool,
    cancel, floorChanged: cancel,
    pointerDown(event) {
      if (!tool || !canEdit()) return false;
      if (dismissedPickerEvent === event) { dismissedPickerEvent = null; return true; }
      if (presetPicker) {
        closePresetPicker();
        if (tool === 'add-bath') note('Click a wall inside a room where the bathroom goes.');
        if (tool === 'add-built-in') note('Click a wall inside a room where the built-in goes.');
        return true;
      }
      if (['draw-wall', 'draw-room', 'add-porch', 'split-room'].includes(tool) && /^ortho-(front|back|left|right)$/.test(view.state?.camera || '')) {
        cancel(); refuseSideDrawing(view); return false;
      }
      // A placement can already be saved and selectable while its scene rebuild
      // is still settling. Its selected handles must own the next gesture.
      if (['add-chimney','add-solar-zone','add-meter','add-electric-panel','add-charger','add-parking','add-mower','add-mower-dock','add-robot-vacuum','add-robot-mop','add-cleaner-dock'].includes(tool) && tools.handleAt?.(event)) {
        cancel(); return false;
      }
      // Mowers use the actual surface/ground hit on release, independent of
      // the active drawing floor (including a site with no building yet).
      const p = robotTool() ? [0, 0] : view.floorAt(event.clientX, event.clientY, tools.floor().key);
      if (!p) return true;
      onInteract?.();
      press = { id: event.pointerId, p, x: event.clientX, y: event.clientY, enabled: view.controls.enabled };
      view.controls.enabled = false; canvas.setPointerCapture(event.pointerId); return true;
    },
    pointerMove(event) {
      if (!tool) return false;
      if (robotTool()) return true;
      const p = view.floorAt(event.clientX, event.clientY, tools.floor().key); if (!p) return true;
      if (['draw-room', 'add-porch'].includes(tool) && press && !points.length && Math.hypot(event.clientX - press.x, event.clientY - press.y) >= 3) {
        if (tool === 'add-porch') {
          const result = porchRect(porchFloor(), press.p, p, { roof: porchRoof });
          if (result.polygon) {
            outline(result.polygon);
            note('Drag out from an outside wall.');
          } else {
            outline(result.preview || []);
            note(result.reason);
          }
        } else {
          const a = snap(press.p), b = snap(p);
          outline([a, [b[0], a[1]], b, [a[0], b[1]]]);
        }
      } else if (points.length && !(tool==='add-stair' && points.length>=5)) outline([...points, tool==='add-stair'?stairPoint(p):snap(p, points.at(-1))]);
      return true;
    },
    pointerUp(event, cancelled) {
      if (!tool && !press) return false;
      if (!press) return true;
      const start = press, p = robotTool() ? [0, 0] : view.floorAt(event.clientX, event.clientY, tools.floor().key); release();
      if (cancelled || !p) return true;
      if (['draw-room', 'add-porch'].includes(tool) && !points.length && Math.hypot(event.clientX - start.x, event.clientY - start.y) >= 3) {
        const { building, level } = tools.floor(); outline([]);
        if (tool === 'add-porch') {
          const result = porchRect(porchFloor(), start.p, p, { roof: porchRoof });
          if (result.reason) note(result.reason);
          else save({ op: 'add_porch', building: building.id, level: level.id, polygon: result.polygon, roof: porchRoof, host_wall: result.host }).catch(report);
        } else {
          const a = snap(start.p), b = snap(p);
          if (Math.abs(a[0] - b[0]) >= 1 && Math.abs(a[1] - b[1]) >= 1)
            save({ op: 'draw_room', building: building.id, level: level.id,
              polygon: [a, [b[0], a[1]], b, [a[0], b[1]]] }).catch(report);
        }
      } else if (['draw-room', 'add-porch', 'draw-wall'].includes(tool)) click(p);
      else {
        if(['add-island','add-table','add-bath-floor'].includes(tool)){
          const surface=surfaceAt?.(event),b=surface?.building,room=surface?.piece;
          if(surface?.kind!=='room'||surface.surface&&surface.surface!=='floor'||!b||!room||['ghost','proposal'].includes(room.state)||!contains(room.polygon,surface.point)){
            note(tool==='add-bath-floor'?'Click a bathroom floor where the tub goes.':tool==='add-table'?'Click a room floor where the table goes.':'Click a room floor where the island goes.');return true;
          }
          const at=surface.point.slice(0,2),before=new Set((b.runs||[]).map(r=>r.id)),finish=done();
          enqueue(()=>save({op:'add_run',building:b.id,kind:tool==='add-bath-floor'?'bath_floor':'island',...(tool==='add-table'?{form:'table'}:{}),host:{floor:room.id},at,rotation:0}).then(()=>{
            const added=getPlan().buildings.find(x=>x.id===b.id)?.runs?.find(r=>!before.has(r.id));
            finish();if(added){visibility?.show?.(added.id);visibility?.unlock?.(added.id);tools.select({pieceId:added.id,buildingId:b.id});}
          }).catch(error=>{note(error.message);report(error);}));return true;
        }
        if(['add-chimney','add-solar-zone','add-meter','add-electric-panel','add-charger','add-parking','add-mower','add-mower-dock','add-robot-vacuum','add-robot-mop','add-cleaner-dock'].includes(tool)){
          if(robotTool()){
            const surface=surfaceAt?.(event);
            if(cleanerTool() && (!surface || surface.kind!=='room' || surface.surface && surface.surface!=='floor')){note('Click a floor to place this model.');return true;}
            if(surface && (surface.kind!=='room' || surface.surface==='ceiling')){
              note('Click the ground or a floor to place this model.');return true;
            }
            const ground=surface?null:groundPoint?.(event);
            if(!surface && (!ground || !contains(getPlan().site?.lot || [],ground))){note('Click the ground or a floor to place this model.');return true;}
            const entry=cleanerTool() ? cleanerEntries.find(e=>e.object_kind===({'add-robot-vacuum':'robot_vacuum','add-robot-mop':'robot_mop','add-cleaner-dock':'cleaner_dock'}[tool])) : mowerEntries.find(e=>e.object_kind===(tool==='add-mower'?'mower':'mower_dock'));
            const operation=itemOperation(surface,entry,ground);
            enqueue(()=>save(operation).then(done()));return true;
          }
          if(tool==='add-parking'){
            const {building,level}=tools.floor(),room=building.rooms.find(r=>r.level===level.id && r.state!=='ghost' && contains(r.polygon,p));
            let host={ground:true,at:p};
            if(!room && groundPoint){
              const at=groundPoint(event);if(!at){note('Click the ground to place the parking spot.');return true;}
              const pos=building.position || [0,0],angle=-(building.rotation || 0)*Math.PI/180,x=at[0]-pos[0],y=at[1]-pos[1];
              host={ground:true,at:[Math.cos(angle)*x-Math.sin(angle)*y,Math.sin(angle)*x+Math.cos(angle)*y]};
            }
            if(room){const low=[0,1].map(i=>Math.min(...room.polygon.map(p=>p[i]))),high=[0,1].map(i=>Math.max(...room.polygon.map(p=>p[i])));
              host={floor:room.id,u:(p[0]-low[0])/(high[0]-low[0]),v:(p[1]-low[1])/(high[1]-low[1])};}
            enqueue(()=>save({op:'add_equipment',building:building.id,kind:'parking',host}).then(done()));return true;
          }
          const surface=surfaceAt?.(event,{skip:['room','porch_post','porch_stair','porch_door','porch_fireplace','room_fireplace','run']});
          if(tool==='add-chimney') {
            if(!surface || !['roof','wall'].includes(surface.kind) || surface.kind==='wall'&&!surface.piece.exterior){note('Click a roof or an outside wall.');return true;}
            enqueue(()=>save(chimneyPlacement(surface)).then(done()));return true;
          }
          if(tool==='add-solar-zone'){
            if(surface?.kind!=='roof'){note('Click a roof plane.');return true;}
            const b=surface.building,roof=surface.piece.roof || surface.piece.id;
            const planes=solarPlanes(b).filter(p=>p.roof===roof);
            const plane=planes.sort((a,b)=>Math.abs(a.plane[0]*surface.point[0]+a.plane[1]*surface.point[1]+a.plane[2]-surface.point[2])-Math.abs(b.plane[0]*surface.point[0]+b.plane[1]*surface.point[1]+b.plane[2]-surface.point[2]))[0];
            if(!plane){note('Choose a clear roof plane.');return true;}
            const [u,v]=solarUV(plane.plane,surface.point).map(n=>Math.round(n*12)/12);
            enqueue(()=>save({op:'add_solar_zone',building:b.id,roof,plane:plane.plane,rect:[u-2,v-3,u+2,v+3]}).then(done()));
          }else{
            if(surface?.kind!=='wall'){note('Click a wall face.');return true;}
            const wall=surface.piece,b=surface.building,d=wall.to.map((v,i)=>v-wall.from[i]),length=Math.hypot(...d);
            const elevation=b.levels.find(l=>l.id===wall.level)?.elevation || 0;
            const host={wall:wall.id,side:surface.side,at:Math.round(surface.point.slice(0,2).reduce((s,v,i)=>s+(v-wall.from[i])*d[i]/length,0)*12)/12,z:Math.round((surface.point[2]-elevation)*12)/12};
            enqueue(()=>save({op:'add_equipment',building:b.id,kind:tool==='add-meter'?'meter':tool==='add-charger'?'charger':'electric_panel',host}).then(done()));
          }return true;
        }
        const hit = ['add-door', 'add-window', 'add-fireplace', 'add-run', 'add-built-in', 'add-bath'].includes(tool) ? wallHit(event) : null;
        const screen = {x:event.clientX,y:event.clientY,at:Date.now()};
        enqueue(() => click(p, hit, screen));
      }
      return true;
    },
  };
}
