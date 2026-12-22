import { isSceneSearchTarget } from './scene_search_target.js';
import { markEditorOverlay } from '../view_modes.js';
import * as THREE from 'three';
import { keepPlace } from './keep_place.js';
import { groundAt, edgeDistance, segmentIntersection } from '../twin_ground.js';
import { padSloped, padSurfaceAt, padHeightRange, padEdgeAt, padCornerHeight } from '../pad_surface.js';
import { tintGrade } from '../twin_terrain_mesh.js';
import { report } from './api.js';
import { twinText, twinCyan } from '../palette.js';
import { siteRecords, siteShapeKinds, siteShapeLabels, sitePieces } from '../objects.js';
import { vertexHandles, editVertex } from './polygon_handles.js';
import { createSiteDrawing, snapSitePoint, polygonArea } from './site_drawing.js';
import { refuseSideDrawing } from './floor_draw_guard.js';
import { intersectDragPlane, isSideView } from './drag_plane.js';
import { pathPresets, pathOutline } from '../path_shapes.js';
import { placedPit, firePitOutline } from '../fire_pits.js';
import { yardFireplaceOutline } from '../yard_fireplaces.js';
import { icon } from './icons.js';
import { materialSlot } from './material_slot.js';
import { surfaceDescription } from './material_catalog.js';
import { retainingWallRole } from '../twin_retaining_wall.js';
import { drawStairFields, drawRailFields } from './stair_fields.js';
import { stairTopLift, padStairFall } from '../pad_edge_geometry.js';
import { contains } from '../twin_generator.js';
import { DRAG_THRESHOLD_PX, HANDLE_HIT_PX } from './picking.js';

const FT = .3048;
const formatInches = value => String(Math.round(value * 100) / 100);
const signedHeight = value => value < 0 ? `−${Math.abs(value)}` : `${value > 0 ? '+' : ''}${value}`;
const shownHeight = value => signedHeight(Math.round(value * 1000) / 1000);
const padHeights = pad => padSloped(pad) ? padHeightRange(pad).map(shownHeight).join(' to ') : signedHeight(pad.height);
const words = { grade_point: 'Elevation point', grade_line: 'Elevation line', terraces: 'Terrace pad', ledge: 'Tanning ledge', steps: 'Steps', spa: 'Spa', ...siteShapeLabels };
const markName = mark => mark.kind === 'point' ? 'Elevation point' : 'Elevation line';
const markHeights = mark => mark.kind === 'point' ? `${mark.heights[0] >= 0 ? '+' : '\u2212'}${Math.abs(mark.heights[0]).toFixed(1)}`
  : [Math.min(...mark.heights), Math.max(...mark.heights)].map(shownHeight).join(' to ');
const mid = poly => [0, 1].map(i => poly.reduce((n, p) => n + p[i], 0) / poly.length);
export function siteRows(plan) {
  return siteRecords(plan).filter(record => siteShapeKinds.includes(record.kind));
}
export const snapPadPoint = snapSitePoint;

// Merged receivers identify their original owner/part by triangle range.
export function padEdgeOfHit(hit) {
  const object = hit?.object;
  if (!object) return null;
  const ranges = object.userData.snapRanges || object.geometry?.userData?.snapRanges;
  const offset = (hit.faceIndex ?? 0) * 3;
  let data = ranges?.find(range => offset >= range.start && offset < range.start + range.count);
  if (!ranges) for (let node = object; node && !data; node = node.parent)
    if (node.userData.kind && node.userData.pieceId) data = node.userData;
  if (data?.kind !== 'retaining_wall' || !data.pieceId || data.ghost || data.terrain) return null;
  const part = (data.bakePart || data.part || '').match(/^edge:(\d+):(face|cap|riser|tread|rail)$/);
  return part ? { id: data.pieceId, edge: Number(part[1]), part: part[2] } : null;
}

// Separate lot tools keep the object-library/placed-item merge seam small.
export function createTerrainTools({ view, tools, getPlan, op, canEdit, signal, prepare = () => {}, getKit = () => ({}), dock, library }) {
  const canvas = view.renderer3.domElement, shell = document.querySelector('.editor-shell');
  const card = document.createElement('aside'); card.className = 'place-card editor-lot-card'; card.id = 'terrain-card'; card.hidden = true; shell.append(card);
  const layer = document.createElement('div'); layer.className = 'editor-handles'; canvas.parentElement.append(layer);
  const group = new THREE.Group(); view.scene.add(markEditorOverlay(group));
  const material = new THREE.LineBasicMaterial({ fog: false, color: twinText, depthTest: false });
  const focusedMaterial = new THREE.LineBasicMaterial({ fog: false, color: twinCyan, depthTest: false, linewidth: 3 });
  // Keep a drawable (degenerate when idle) preview from mount onwards. The
  // renderer warms its material before the first corner, just like pad lines.
  const previewLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]), material);
  previewLine.renderOrder = 10; group.add(markEditorOverlay(previewLine));
  const raycaster = new THREE.Raycaster();
  let chosen = null, drawing = null, gesture = null, handles = [], busy = false, grade = false, signature = '', menu = false;
  let padDrag = null, focusedEdge = null, focusedCorner = null, focusedCornerCount = null;
  let finishButton = null, sceneKey = '';
  const slotRows = new Set();
  const ownSlot = row => slotRows.add(row);
  const disposeSlots = () => { for (const row of slotRows) row.dispose(); slotRows.clear(); };
  const drawingOptions = { height: 0, blend: 6 };
  const draft = createSiteDrawing({ getPlan, commit: save });
  const listen = (node, type, fn, options = {}) => node.addEventListener(type, fn, { ...options, signal });
  const node = (tag, text) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; return n; };
  const button = (text, fn) => { const b = node('button', text); b.type = 'button'; listen(b, 'click', fn); return b; };
  if (dock) listen(document.getElementById('layer-grade'), 'click', () => {
    grade = !grade; document.getElementById('layer-grade').setAttribute('aria-pressed', String(grade)); tint();
  });
  const current = () => chosen && getPlan().site?.[chosen.kind]?.find(p => p.id === chosen.id);
  const pointCount = () => { const p = current(); return (p?.points || p?.polygon)?.length ?? null; };
  function ray(event) {
    const r = canvas.getBoundingClientRect(); view.camera.updateMatrixWorld(true);
    raycaster.setFromCamera(new THREE.Vector2((event.clientX - r.left) / r.width * 2 - 1, 1 - (event.clientY - r.top) / r.height * 2), view.camera);
    return raycaster.ray;
  }
  function ground(event, height) {
    const r = ray(event), p = new THREE.Vector3();
    if (isSideView(view) && height !== undefined) {
      const at = gesture?.handle?.at || hit(event)?.at;
      const anchor = at ? new THREE.Vector3(at[0] * FT, height * FT, -at[1] * FT) : view.controls.target.clone().setY(height * FT);
      const point = intersectDragPlane(r, anchor, new THREE.Vector3(0, 1, 0), true);
      return point && [point.x / FT, -point.z / FT];
    }
    if (!r.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -(height || 0) * FT), p)) return null;
    if (height === undefined) for (let i = 0; i < 6; i++) r.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -groundAt(getPlan(), p.x / FT, -p.z / FT) * FT), p);
    return [p.x / FT, -p.z / FT];
  }
  function project(p, height = groundAt(getPlan(), ...p)) {
    view.camera.updateMatrixWorld(true);
    const r = canvas.getBoundingClientRect(), v = new THREE.Vector3(p[0] * FT, (height + .08) * FT, -p[1] * FT).project(view.camera);
    return v.z >= -1 && v.z <= 1 ? [r.left + (v.x + 1) * r.width / 2, r.top + (1 - v.y) * r.height / 2] : null;
  }
  function clearGraphics() { for (const o of [...group.children]) if (o !== previewLine) { o.removeFromParent(); o.geometry.dispose(); } layer.replaceChildren(); handles = []; }
  function line(poly, height, close, target, lineMaterial = material) {
    if (poly.length < 2) return;
    const ps = close ? [...poly, poly[0]] : poly;
    const geo = new THREE.BufferGeometry().setFromPoints(ps.map((p, i) => new THREE.Vector3(p[0] * FT, ((Array.isArray(height) ? height[i] : height ?? groundAt(getPlan(), ...p)) + .08) * FT, -p[1] * FT)));
    if (target) { target.geometry.dispose(); target.geometry = geo; }
    else { const object = new THREE.Line(geo, lineMaterial); object.renderOrder = lineMaterial === focusedMaterial ? 11 : 10; group.add(markEditorOverlay(object)); }
  }
  function label(text, p, height, handle, offset = [0, 0]) {
    const screen = project(p, height); if (!screen) return;
    const n = node('span', text); n.className = handle ? 'editor-handle editor-lot-handle' : 'editor-terrain-label';
    if (handle?.focused) n.classList.add('is-focused');
    n.style.left = `${screen[0] + offset[0]}px`; n.style.top = `${screen[1] + offset[1]}px`; layer.append(n);
    if (handle) handles.push({ ...handle, at: p, screen });
  }
  let markGround = new WeakMap(), groundMarks, groundPads, groundMarkObjects = [], groundPadObjects = [];
  function markGroundCache(plan) {
    if (!plan?.site) return;
    const marks = plan.site?.grade_marks, pads = plan.site?.terraces;
    // Ground depends on all marks and the ordered pad stack, never the camera.
    // Edits/drag previews replace arrays or records; compare both identities so
    // replacing a record within the same array also invalidates every sample.
    if (marks !== groundMarks || pads !== groundPads
        || (marks?.length || 0) !== groundMarkObjects.length || marks?.some((m, i) => m !== groundMarkObjects[i])
        || (pads?.length || 0) !== groundPadObjects.length || pads?.some((p, i) => p !== groundPadObjects[i])) {
      groundMarks = marks; groundPads = pads;
      groundMarkObjects = [...(marks || [])]; groundPadObjects = [...(pads || [])];
      markGround = new WeakMap();
    }
    return markGround;
  }
  function graphics() {
    clearGraphics();
    previewLine.geometry.dispose(); previewLine.geometry = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]);
    group.visible = view.state.view === 'ext'; if (!group.visible) return;
    const pads = getPlan()?.site?.terraces || [];
    for (const pad of pads) {
      if (view.isPieceHidden?.({id:pad.id,kind:'pad'})) continue;
      const poly = gesture?.kind === 'vertex' && chosen?.id === pad.id ? gesture.polygon : pad.polygon;
      const centre = mid(poly), height = groundAt(getPlan(), ...centre);
      line(poly, undefined, true); label(`${padSloped(pad) ? padHeights(pad) : shownHeight(height)} ft`, centre, height);
      if (chosen?.id === pad.id && view.isPiecePickable?.({id:pad.id,kind:'pad'}) !== false) {
        if (focusedEdge !== null && focusedEdge < poly.length) line([poly[focusedEdge], poly[(focusedEdge + 1) % poly.length]], undefined, false, undefined, focusedMaterial);
        vertexHandles(poly).forEach(h => {
          // Insert/remove previews have different indices until the edit saves.
          const height = poly.length !== pad.polygon.length ? groundAt(getPlan(), ...h.at)
            : h.insert ? padEdgeAt(pad, h.index, .5).height : padCornerHeight(pad, h.index);
          label(h.insert ? '+' : '•', h.at, height,
            { ...h, focused: !h.insert && (focusedCorner === h.index || focusedEdge !== null && [focusedEdge, (focusedEdge + 1) % poly.length].includes(h.index)) });
          if (!h.insert && padSloped(pad)) label(`${shownHeight(height)} ft`, h.at, height, undefined, [36, -28]);
        });
      }
    }
    const plan = getPlan(), cache = markGroundCache(plan);
    if (!cache) return;
    if (!card.hidden) for (const mark of plan.site?.grade_marks || []) {
      if (view.isPieceHidden?.({ id: mark.id, kind: 'grade_marks' })) continue;
      let sampled = cache.get(mark);
      if (!sampled) { sampled = { points: mark.points.map(p => groundAt(plan, ...p)), inserts: [] }; cache.set(mark, sampled); }
      const groundHeights = sampled.points;
      line(mark.points, groundHeights, false);
      const pickable = view.isPiecePickable?.({ id: mark.id, kind: 'grade_marks' }) !== false;
      mark.points.forEach((p, i) => {
        label('\u2022', p, groundHeights[i], pickable ? { mark: true, id: mark.id, index: i, focused: chosen?.id === mark.id && focusedCorner === i } : undefined);
        if (chosen?.id === mark.id) label(`${shownHeight(mark.heights[i])} ft`, p, groundHeights[i], undefined, [36, -28]);
        if (chosen?.id === mark.id && mark.kind === 'line' && i < mark.points.length - 1 && mark.points.length < 50 && pickable) {
          const at = p.map((v, j) => (v + mark.points[i + 1][j]) / 2);
          label('+', at, sampled.inserts[i] ??= groundAt(plan, ...at), { mark: true, id: mark.id, index: i, insert: true });
        }
      });
    }
    if (drawing) {
      const points = draft.preview(), path = ['path', 'grade_line', 'grade_point'].includes(drawing.kind), fence = drawing.kind === 'fence';
      if(drawing.kind==='fireplaces'){if(points.length)line(yardFireplaceOutline({at:points.at(-1),...drawing.options}),undefined,true,previewLine);return;}
      if (drawing.kind === 'fire_pit' && drawing.options.shape !== 'outline') {
        if (points.length) line(firePitOutline(placedPit(drawing.options.shape, points.at(-1), drawing.options)), undefined, true, previewLine);
        return;
      }
      if (drawing.kind === 'path' && points.length >= 2) line(pathOutline({ ...drawing.options, points }), undefined, true, previewLine);
      line(points, undefined, !path && !fence && points.length >= 3, path ? undefined : previewLine); drawing.points.forEach(p => label('•', p));
      if (points.length >= 3 && !path && !fence) label(`${polygonArea(points).toFixed(1)} sq ft`, mid(points));
    }
  }
  function tint() {
    view.groups.site?.traverse(o => { if (o.userData.terrain) tintGrade(o.geometry, grade); }); view.render();
  }
  function close() {
    disposeSlots();
    cancelPadDrag();
    const g = gesture; restoreMarkPreview(g); gesture = null;
    if (g) {
      view.controls.enabled = g.enabled;
      if (canvas.hasPointerCapture(g.pointer)) canvas.releasePointerCapture(g.pointer);
    }
    draft.cancel(); drawing = null; chosen = null; focusedEdge = null; focusedCorner = null; focusedCornerCount = null; menu = false; card.hidden = true; graphics();
    clearStatus();
    dock?.properties.clear(card);
  }
  function clearStatus() {
    finishButton?.remove(); finishButton = null;
    if (dock && document.getElementById('draw-tools').dataset.terrainDraft) {
      delete document.getElementById('draw-tools').dataset.terrainDraft; document.getElementById('draw-tools').hidden = true;
    }
  }
  async function save(operation) {
    if (!canEdit() || busy) return;
    busy = true; card.querySelectorAll('button,input,select').forEach(n => { n.disabled = true; });
    try { await op(operation); }
    catch (error) { report(error); return false; }
    finally { busy = false; signature = ''; refresh(); resumeHeldHandle(); }
    return true;
  }
  function field(text, value, saveValue, choices, numeric = true, host = card) {
    const l = node('label', text), input = node(choices ? 'select' : 'input');
    if (choices) for (const choice of choices) { const [value, title] = Array.isArray(choice) ? choice : [choice, choice]; const o = node('option', title); o.value = value; input.append(o); }
    else { input.type = numeric ? 'number' : 'text'; input.step = '.5'; input.required = true; }
    input.value = value; input.setAttribute('aria-label', text); input.disabled = !canEdit();
    listen(input, 'change', () => {
      if (!canEdit()) return;
      if (!choices && numeric && (!input.value.trim() || !Number.isFinite(Number(input.value)))) { report(new Error('Use a finite number of feet.')); return; }
      saveValue(choices || !numeric ? input.value : Number(input.value));
    }); l.append(input); host.append(l); return input;
  }
  function checkbox(text, value, saveValue, host = card) {
    const label = node('label', text), input = node('input'); input.type = 'checkbox';
    input.checked = !!value; input.setAttribute('aria-label', text); input.disabled = !canEdit();
    listen(input, 'change', () => { if (canEdit()) saveValue(input.checked); });
    label.append(input); host.append(label); return input;
  }
  function cancelPadDrag() {
    const drag = padDrag; padDrag = null;
    if (!drag) return;
    drag.indicator.hidden = true; drag.row.dataset.dragging = 'false';
    if (drag.row.hasPointerCapture(drag.pointer)) drag.row.releasePointerCapture(drag.pointer);
  }
  function focusPadRow(id) {
    [...card.querySelectorAll('button')].find(row => row.dataset.padId === id)?.focus();
  }
  async function reorderPad(id, to, focus = false) {
    const pads = getPlan().site?.terraces || [], from = pads.findIndex(pad => pad.id === id);
    if (!canEdit() || busy || from < 0 || to < 0 || to >= pads.length || to === from) return;
    await save({ op: 'reorder_pad', id, to });
    if (focus && !card.hidden) focusPadRow(id);
  }
  function drawPadList(host = card) {
    host.append(node('h3', 'Pads'));
    const pads = getPlan()?.site?.terraces || [];
    if (!pads.length) host.append(node('p', 'No pads yet.'));
    const list = node('div'); list.className = 'editor-pad-list'; list.setAttribute('role', 'group'); list.setAttribute('aria-label', 'Pads, topmost first');
    const indicator = node('div'); indicator.className = 'editor-pad-drop'; indicator.hidden = true; indicator.setAttribute('aria-hidden', 'true');
    const rows = [];
    for (let index = pads.length - 1; index >= 0; index--) {
      const pad = pads[index], height = padHeights(pad);
      let suppressClick = false;
      const row = button(undefined, event => {
        if (suppressClick) { suppressClick = false; event.preventDefault(); return; }
        choose('terraces', pad.id); focusPadRow(pad.id);
      });
      row.className = 'editor-pad-row'; row.dataset.padId = pad.id;
      row.setAttribute('aria-pressed', String(chosen?.id === pad.id));
      if (canEdit()) {
        row.title = 'Drag to reorder, or use Alt+ArrowUp / Alt+ArrowDown';
        const grip = node('span', '⠿'); grip.className = 'editor-pad-grip'; grip.setAttribute('aria-hidden', 'true'); row.append(grip);
      }
      row.append(node('span', `Pad ${index + 1} · ${height} ft`));
      for (const [kind, title] of [['wall', 'Wall'], ['stair', 'Stair']]) if (pad.edges?.some(edge => edge[kind])) {
        const badge = node('span', title); badge.className = 'editor-pad-wall'; badge.title = title; row.append(badge);
      }
      listen(row, 'keydown', event => {
        if (!event.altKey || !['ArrowUp', 'ArrowDown'].includes(event.key)) return;
        // Do not let the scene's arrow handlers nudge geometry as well.
        event.preventDefault(); event.stopPropagation();
        const from = (getPlan().site?.terraces || []).findIndex(p => p.id === pad.id);
        reorderPad(pad.id, from + (event.key === 'ArrowUp' ? 1 : -1), true).catch(report);
      });
      listen(row, 'pointerdown', event => {
        if (!canEdit() || busy || padDrag || event.button !== 0 || event.isPrimary === false) return;
        // As with device rows, touch scrolls over words and drags on the grip.
        if (event.pointerType !== 'mouse' && !event.target.closest?.('.editor-pad-grip')) return;
        suppressClick = false;
        padDrag = { row, pointer: event.pointerId, start: [event.clientX, event.clientY], to: pads.length - 1 - index,
          order: pads.map(p => p.id), indicator, moved: false };
        row.setPointerCapture(event.pointerId); event.stopPropagation();
      });
      const move = event => {
        const drag = padDrag;
        if (!drag || drag.row !== row || drag.pointer !== event.pointerId) return;
        if (!canEdit() || busy) { cancelPadDrag(); return; }
        if (!drag.moved && Math.hypot(event.clientX - drag.start[0], event.clientY - drag.start[1]) < 4) return;
        drag.moved = true; suppressClick = true; row.dataset.dragging = 'true';
        const remaining = rows.filter(r => r !== row);
        const next = remaining.findIndex(r => { const rect = r.getBoundingClientRect(); return event.clientY < rect.top + rect.height / 2; });
        drag.to = next < 0 ? remaining.length : next;
        const target = remaining[drag.to] || remaining.at(-1);
        const bounds = target?.getBoundingClientRect();
        indicator.style.top = `${(bounds ? (remaining[drag.to] ? bounds.top : bounds.bottom) : row.getBoundingClientRect().top) - list.getBoundingClientRect().top}px`;
        indicator.hidden = false; event.preventDefault(); event.stopPropagation();
      };
      listen(row, 'pointermove', move);
      listen(row, 'pointerup', event => {
        if (padDrag?.row !== row || padDrag.pointer !== event.pointerId) return;
        move(event);
        const drag = padDrag; cancelPadDrag();
        if (!drag?.moved) return;
        event.preventDefault(); event.stopPropagation();
        // A refresh/remote edit must not apply an index from an older stack.
        if (JSON.stringify(drag.order) !== JSON.stringify((getPlan().site?.terraces || []).map(p => p.id))) return;
        // Display index 0 is the last stored pad. Emit only the final move.
        reorderPad(pad.id, pads.length - 1 - drag.to, true).catch(report);
      });
      for (const type of ['pointercancel', 'lostpointercapture']) listen(row, type, event => {
        if (padDrag?.row === row && padDrag.pointer === event.pointerId) cancelPadDrag();
      });
      rows.push(row); list.append(row);
    }
    if (pads.length) { list.append(indicator); host.append(list); }
    if (getPlan().site?.grade_marks?.length) host.append(node('h3', 'Elevation points and lines'));
    for (const mark of getPlan().site?.grade_marks || []) {
      const row = button(`${markName(mark)} \u00b7 ${markHeights(mark)} ft`, () => choose('grade_marks', mark.id));
      row.className = 'editor-pad-row';
      row.dataset.markId = mark.id; row.setAttribute('aria-pressed', String(chosen?.id === mark.id)); host.append(row);
    }
  }
  // Rebuilding the same yard piece's card (an edge type, a layout, a shape field) keeps the person's place.
  let cardSubject = null, renderedFocus = null, scrollFocus = false;
  const cardFocus = () => focusedEdge === null && focusedCorner === null ? null : JSON.stringify([chosen, focusedEdge, focusedCorner]);
  const cardSignature = () => JSON.stringify([chosen, focusedEdge, focusedCorner, current(), drawing?.points.length, menu, canEdit(), getPlan()?.site]);
  function syncEdgeRows() {
    for (const row of card.querySelectorAll('details')) {
      if (row.dataset.keepPlace === 'corner-heights' && focusedCorner !== null) row.open = true;
      if (row.dataset.keepPlace === 'mark-points' && focusedCorner !== null) row.open = true;
      if (row.dataset.markPoint !== undefined) {
        row.open = current()?.kind === 'point' || Number(row.dataset.markPoint) === focusedCorner;
        row.setAttribute('aria-current', String(row.open)); continue;
      }
      const corner = row.dataset.corner !== undefined;
      if (!corner && row.dataset.edge === undefined) continue;
      const focused = Number(corner ? row.dataset.corner : row.dataset.edge) === (corner ? focusedCorner : focusedEdge);
      row.open = focused;
      row.setAttribute('aria-current', String(focused));
    }
  }
  function drawCard() {
    const subject = JSON.stringify([chosen?.kind ?? null, chosen?.id ?? chosen?.index ?? null, drawing?.kind ?? null]);
    const same = subject === cardSubject; cardSubject = subject;
    const focus = cardFocus(), shouldScroll = focus !== null && (scrollFocus || focus !== renderedFocus);
    renderedFocus = focus; scrollFocus = false;
    const result = same ? keepPlace(card, drawCardNow) : drawCardNow();
    const row = shouldScroll && [...card.querySelectorAll('details')].find(row => focusedCorner !== null
      ? (row.dataset.markPoint ?? row.dataset.corner) !== undefined && Number(row.dataset.markPoint ?? row.dataset.corner) === focusedCorner
      : row.dataset.edge !== undefined && Number(row.dataset.edge) === focusedEdge);
    if (row) globalThis.requestAnimationFrame?.(() => { if (card.contains(row)) row.scrollIntoView({ block: 'nearest' }); });
    return result;
  }
  function drawCardNow() {
    cancelPadDrag();
    disposeSlots(); card.replaceChildren(); card.hidden = false;
    finishButton?.remove(); finishButton = null;
    dock?.properties.render(card, { crumbs: ['Yard', drawing ? `Draw ${words[drawing.kind] || drawing.kind}` : chosen ? chosen.kind === 'grade_marks' ? markName(current()) : words[chosen.kind] : 'Ground and yard'],
      tool: !!drawing, back: chosen ? show : close });
    card.append(button('Close', close));
    if (!dock) drawPadList();
    if (drawing) {
      if (['grade_point', 'grade_line'].includes(drawing.kind)) {
        card.append(node('h3', words[drawing.kind]), node('p', drawing.kind === 'grade_point'
          ? 'Click the ground to place the point. Hold Shift for free placement. Escape cancels.'
          : 'Tap 2 to 50 points. Enter or Finish completes; Backspace removes a point; Escape cancels. Hold Shift for free placement.'));
        const height = field('Height (ft)', drawing.options.height, () => readDrawingMarkFields(), undefined, false);
        height.type = 'number'; height.required = false; height.step = '.1'; height.min = '-50'; height.max = '50';
        card.append(node('p', 'Leave Height blank to follow the ground there.'));
        const blend = field('Blend (ft)', drawing.options.blend, readDrawingMarkFields); blend.min = '.5'; blend.max = '100';
        listen(height, 'input', () => readDrawingMarkFields(true)); listen(blend, 'input', () => readDrawingMarkFields(true));
        if (drawing.kind === 'grade_line') {
          finishButton = button('Finish', finishDrawing); (dock ? document.getElementById('draw-tools') : card).append(finishButton);
        }
        if (dock) {
          const status = document.getElementById('draw-tools'); status.dataset.terrainDraft = 'true'; status.hidden = false;
          document.getElementById('draw-note').textContent = `${words[drawing.kind]}: click the ground; Escape cancels.`;
        }
        return;
      }
      if (dock) {
        const status = document.getElementById('draw-tools'); status.dataset.terrainDraft = 'true'; status.hidden = false;
        document.getElementById('draw-note').textContent = `Draw ${words[drawing.kind] || drawing.kind}: click the ground; Escape cancels.`;
      }
      if(drawing.kind==='fireplaces'){
        card.append(node('h3','Outdoor fireplace'),node('p','Click the yard where the fireplace goes.'));
        if(dock)document.getElementById('draw-note').textContent='Click the yard where the fireplace goes.';
        return;
      }
      if (drawing.kind === 'fire_pit') {
        field('Shape', drawing.options.shape, shape => startDrawing('fire_pit', shape === 'round' ? { shape, radius: 2 } : shape === 'square' ? { shape, side: 4 } : shape === 'rect' ? { shape, width: 4, depth: 6 } : { shape }),
          [['round', 'Round'], ['square', 'Square'], ['rect', 'Rectangle'], ['outline', 'Drawn outline']]);
        if (drawing.options.shape !== 'outline') {
          card.append(node('h3', 'Add fire pit'), node('p', 'Click the ground to place the fire pit. Hold Shift for free placement. Escape cancels.'));
          for (const [key, title] of drawing.options.shape === 'round' ? [['radius', 'Radius (ft)']] : drawing.options.shape === 'square' ? [['side', 'Side (ft)']] : [['width', 'Width (ft)'], ['depth', 'Depth (ft)']])
            field(title, drawing.options[key], value => { drawing.options[key] = value; graphics(); });
          return;
        }
      }
      const title = drawing.kind === 'terraces' ? 'a terrace pad' : drawing.kind === 'path' ? 'a path' : words[drawing.kind].toLowerCase();
      card.append(node('h3', `Draw ${title}`), node('p', 'Tap corners. Snap to yard edges, outside walls and the lot. Hold Shift for free placement. Enter or Finish completes; Backspace removes a point; Escape cancels.'));
      finishButton = button(drawing.kind === 'terraces' ? 'Finish pad' : 'Finish', finishDrawing);
      (dock ? document.getElementById('draw-tools') : card).append(finishButton);
      if (dock) { document.getElementById('draw-tools').hidden = false; document.getElementById('draw-note').textContent = `Draw ${title}: tap corners; Enter finishes, Escape cancels.`; }
      if (drawing.kind === 'terraces') {
        field('Pad height (ft)', drawing.options.height, value => { drawing.options.height = value; });
        field('Blend (ft)', drawing.options.blend, value => { drawing.options.blend = value; });
      }
      if (drawing.kind === 'fence') {
        const height = field('Height (ft)', drawing.options.height, value => { drawing.options.height = value; }); height.min = '2'; height.max = '10';
        if ('style' in drawing.options) field('Style', drawing.options.style, value => { drawing.options.style = value; }, undefined, false);
      }
      if (drawing.kind === 'path') {
        field('Preset', drawing.options.preset || 'sidewalk', value => { Object.assign(drawing.options, pathPresets[value], { preset: value }); drawCard(); graphics(); }, Object.keys(pathPresets));
        const width = field('Width (ft)', drawing.options.width, value => { drawing.options.width = value; graphics(); }); width.min = '1'; width.max = '30';
        field('Corner style', drawing.options.corner, value => { drawing.options.corner = value; graphics(); }, ['mitred', 'rounded']);
        field('Smooth curve', drawing.options.smooth ? 'yes' : 'no', value => { drawing.options.smooth = value === 'yes'; graphics(); }, ['no', 'yes']);
      } else if (!['terraces', 'fence'].includes(drawing.kind)) card.append(button('Rectangle', () => {
        if (drawing.points.length !== 2) { report(new Error('Place two opposite corners, then choose Rectangle.')); return; }
        const [a, b] = drawing.points; drawing.points = [a, [b[0], a[1]], b, [a[0], b[1]]]; finishDrawing();
      }));
      return;
    }
    const piece = current();
    if (!piece || menu) {
      card.append(node('h3', 'Ground and yard'));
      card.append(button('Add pad', () => startDrawing('terraces', drawingOptions)));
      const reason = markDisabledReason();
      for (const [kind, title] of [['grade_point', 'Add elevation point'], ['grade_line', 'Draw elevation line']]) {
        const add = button(title, () => startDrawing(kind)); add.disabled = !!reason; if (reason) add.title = reason; card.append(add);
      }
      if (reason) card.append(node('p', reason));
      for (const [kind, title] of [['yard_rooms', 'Draw yard room'], ['mow_zones', 'Mowing zone'], ['beds', 'Draw bed'], ['hardscape', 'Draw patio / hard surface'], ['pool', 'Draw pool'], ['edges', 'Draw planting edge']])
        card.append(button(title, () => startDrawing(kind)));
      for (const [preset, title] of [['sidewalk', 'Sidewalk'], ['paver', 'Paver path'], ['driveway', 'Driveway']])
        card.append(button(title, () => startDrawing('path', { ...pathPresets[preset], preset })));
      card.append(button('Add fire pit', () => startDrawing('fire_pit', { shape: 'round', radius: 2 })));
      const outdoor=button('Outdoor fireplace',()=>startDrawing('fireplaces'));outdoor.prepend(icon('outdoor-fireplace'));card.append(outdoor);
      card.append(button('Draw fence', () => {
        const existing = sitePieces(getPlan().site?.fence).find(f => f.style);
        const typed = sitePieces(getPlan().site?.fence).find(f => f.type);
        startDrawing('fence', { height: 6, ...(existing ? { style: existing.style } : {}), ...(typed ? { type: typed.type } : {}) });
      }));
      if (!dock) {
        const toggle = button('Grade', () => { grade = !grade; toggle.setAttribute('aria-pressed', String(grade)); tint(); });
        toggle.setAttribute('aria-pressed', String(grade)); card.append(toggle);
        card.append(node('p', 'Grade: blue is lower, orange is higher. Heights are feet from the lot datum.'));
        for (const row of siteRows(getPlan())) card.append(button(`${words[row.kind]} ${row.index + 1}`, () => choose(row.kind, row.piece.id)));
      }
      return;
    }
    if (chosen.kind === 'grade_marks') { drawMarkCard(piece); return; }
    card.append(node('h3', words[chosen.kind]));
    tools.drawMaterialsList?.(card, { refs: [{ kind: chosen.kind, pieceId: piece.id }], ownSlot, onSaved: drawCard });
    if (chosen.kind === 'terraces') {
      const pads = getPlan().site.terraces, index = pads.findIndex(p => p.id === piece.id);
      card.append(node('p', `Layer ${index + 1} of ${pads.length}`));
      const reorder = by => {
        const to = getPlan().site.terraces.findIndex(p => p.id === piece.id) + by;
        if (to >= 0 && to < getPlan().site.terraces.length) return save({ op: 'reorder_pad', id: piece.id, to });
      };
      const forward = button('Bring forward', () => reorder(1)), back = button('Send back', () => reorder(-1));
      forward.disabled = !canEdit() || index === pads.length - 1; back.disabled = !canEdit() || index === 0;
      card.append(forward, back);
      const update = change => save({ op: 'update_pad', id: piece.id, ...change });
      field('Pad height (ft)', piece.height, height => update({ height }));
      const down = button('Down 0.5 ft', () => update({ height: current().height - .5 })), up = button('Up 0.5 ft', () => update({ height: current().height + .5 }));
      down.disabled = up.disabled = !canEdit(); card.append(down, up);
      field('Blend (ft)', piece.blend ?? 6, blend => update({ blend }));
      if (piece.blends) {
        const note = node('p', 'Setting this replaces the corner blends.'); note.className = 'place-muted'; card.append(note);
      }
      let cornerHost = card;
      if (piece.polygon.length > 12) {
        cornerHost = node('details'); cornerHost.dataset.keepPlace = 'corner-heights'; cornerHost.open = focusedCorner !== null;
        cornerHost.append(node('summary', 'Corner heights')); card.append(cornerHost);
        listen(cornerHost, 'toggle', () => {
          if (!card.contains(cornerHost) || cornerHost.open || focusedCorner === null) return;
          focusedCorner = null;
          syncEdgeRows(); graphics(); renderedFocus = cardFocus(); signature = cardSignature();
        });
      }
      piece.polygon.forEach((_, i) => {
        const row = node('details'); row.dataset.corner = String(i); row.className = 'editor-pad-corner';
        row.append(node('summary', `Corner ${i + 1} · ${shownHeight(padCornerHeight(piece, i))} ft`));
        row.open = focusedCorner === i; row.setAttribute('aria-current', String(row.open)); cornerHost.append(row);
        listen(row, 'toggle', () => {
          if (!card.contains(row) || row.open === (focusedCorner === i)) return;
          focusedCorner = row.open ? i : null;
          if (row.open) focusedEdge = null;
          focusedCornerCount = current().polygon.length;
          syncEdgeRows(); graphics(); renderedFocus = cardFocus(); signature = cardSignature();
        });
        const setHeight = value => {
          const latest = current(), rise_ft = latest.polygon.map((_, j) => latest.rise_ft?.[j] ?? 0);
          rise_ft[i] = value - latest.height;
          return update({ rise_ft });
        };
        field(`Corner ${i + 1} Height (ft)`, padCornerHeight(piece, i), setHeight, undefined, true, row);
        field(`Corner ${i + 1} Blend (ft)`, piece.blends?.[i] ?? piece.blend ?? 6, value => {
          const latest = current(), blends = latest.polygon.map((_, j) => latest.blends?.[j] ?? latest.blend ?? 6);
          blends[i] = value; return update({ blends });
        }, undefined, true, row);
        const down = button('Down 0.5 ft', () => setHeight(padCornerHeight(current(), i) - .5));
        const up = button('Up 0.5 ft', () => setHeight(padCornerHeight(current(), i) + .5));
        down.setAttribute('aria-label', `Corner ${i + 1} Down 0.5 ft`);
        up.setAttribute('aria-label', `Corner ${i + 1} Up 0.5 ft`);
        down.disabled = up.disabled = !canEdit(); row.append(down, up);
      });
      piece.polygon.forEach((_, i) => {
        const edge = piece.edges?.[i] || { edge: 'slope' };
        const row = node('details'); row.dataset.edge = String(i); row.className = 'editor-pad-edge';
        const sharp = edge.edge === 'sharp';
        const kindName = sharp ? edge.wall ? 'Wall' : edge.stair ? 'Stair' : 'Sharp' : 'Slope';
        const valueSummary = sharp && (edge.wall || edge.stair);
        const lift = sharp && edge.stair ? stairTopLift(getPlan(), piece, i) : null;
        const extras = sharp ? [edge.wall?.cap && 'cap', edge.stair && edge.stair.treads !== false && 'treads', valueSummary?.rail && 'railing',
          lift && lift.inches > 0 && `top +${formatInches(lift.inches)} in`].filter(Boolean) : [];
        row.append(node('summary', `Edge ${i + 1} · ${kindName}${extras.map(text => `, ${text}`).join('')}`));
        row.open = focusedEdge === i; row.setAttribute('aria-current', String(row.open)); card.append(row);
        listen(row, 'toggle', () => {
          // Native toggle events are queued, including those from our own open
          // assignments. Ignore stale rows and assignments already in sync.
          if (!card.contains(row) || row.open === (focusedEdge === i)) return;
          focusedEdge = row.open ? i : null; focusedCornerCount = piece.polygon.length;
          if (row.open) focusedCorner = null;
          syncEdgeRows(); graphics();
          renderedFocus = cardFocus(); signature = cardSignature();
        });
        const edgeField = (text, value, saveValue, choices, numeric = true) => field(text, value, saveValue, choices, numeric, row);
        const edgeCheckbox = (text, value, saveValue) => checkbox(text, value, saveValue, row);
        const updateEdge = change => {
          const edges = current().polygon.map((_, j) => structuredClone(current().edges?.[j] || { edge: 'slope' }));
          edges[i] = { ...edges[i], ...change };
          for (const kind of ['wall', 'stair']) if (edges[i].edge === 'slope' || !edges[i][kind]) delete edges[i][kind];
          return update({ edges });
        };
        edgeField(`Edge ${i + 1}`, edge.edge, edge => updateEdge({ edge }), ['slope', 'sharp']);
        if (edge.edge !== 'sharp') return;
        const kind = edge.wall ? 'wall' : edge.stair ? 'stair' : '';
        edgeField(`Edge ${i + 1} Type`, kind, next => updateEdge({
          wall: next === 'wall' ? { material: 'block', thickness_in: 8, above_in: 0 } : null,
          stair: next === 'stair' ? { riser_in: 7, tread_in: 11, treads: true } : null,
        }), [['', 'None'], ['wall', 'Wall'], ['stair', 'Stair']]);
        if (!kind) return;
        const value = edge[kind], latest = () => structuredClone(current().edges[i][kind]);
        const change = patch => {
          const next = { ...latest(), ...patch };
          if (next.rail === null) delete next.rail;
          return updateEdge({ [kind]: next });
        };
        const number = (title, value, min, max, save) => {
          const input = edgeField(`Edge ${i + 1} ${title}`, value, save); input.min = String(min); input.max = String(max); return input;
        };
        const slot = (title, key, fallback, nested = false) => {
          const owner = nested ? value.rail : value;
          row.append(materialSlot({ library, ownSlot, label: `Edge ${i + 1} ${title}`, value: owner.materials?.[key] || null,
            materialSurface: () => ({ kind: 'terraces', pieceId: current().id, slot: `edge:${i}:${kind}:${nested ? 'rail:' : ''}${key}` }),
            defaultLabel: fallback, kit: getKit(), readOnly: () => !canEdit(), report,
            resolve: ref => surfaceDescription(getPlan(), {ref, role:nested ? 'black_metal'
              : key === 'face' ? retainingWallRole(value.material) : 'patio_concrete'}, getKit()),
            onChange: ref => {
              const next = latest(), owner = nested ? next.rail : next;
              owner.materials = { ...owner.materials, [key]: ref };
              if (!ref) delete owner.materials[key];
              if (!Object.keys(owner.materials).length) delete owner.materials;
              return updateEdge({ [kind]: next });
            } }));
        };
        if (kind === 'wall') {
          number('Thickness (in)', value.thickness_in ?? 8, 4, 24, thickness_in => change({ thickness_in }));
          number('Above ground (in)', value.above_in ?? 0, 0, 36, above_in => change({ above_in }));
          edgeField(`Edge ${i + 1} Top`, value.top || 'follow', top => {
            const next = latest(); if (top === 'follow') delete next.top; else next.top = top;
            return updateEdge({ wall: next });
          }, [['follow', 'Follow ground'], ['stepped', 'Stepped']]);
          edgeCheckbox(`Edge ${i + 1} Wall cap`, !!value.cap, enabled => {
            const next = latest(); if (enabled) next.cap = { thickness_in: 2, overhang_in: 1 }; else delete next.cap;
            return updateEdge({ wall: next });
          });
          if (value.cap) {
            number('Cap thickness (in)', value.cap.thickness_in ?? 2, 1, 8, thickness_in => change({ cap: { ...latest().cap, thickness_in } }));
            number('Cap overhang (in)', value.cap.overhang_in ?? 1, 0, 6, overhang_in => change({ cap: { ...latest().cap, overhang_in } }));
          }
          slot('Wall face', 'face', value.material[0].toUpperCase() + value.material.slice(1));
          if (value.cap) slot('Cap', 'cap', 'Concrete');
        } else {
          const fall = padStairFall(piece, i, getPlan());
          if (fall - (value.riser_in ?? 7) > 1e-8) {
            const note = node('p', `Edge falls ${formatInches(fall)} in along its length; the stair stays level at the high corner.`);
            note.className = 'place-muted'; row.append(note);
          }
          drawStairFields({value,latest,change,number,checkbox:edgeCheckbox,field:edgeField,slot,
            treadsLabel:`Edge ${i + 1} Treads`,railLabel:`Edge ${i + 1} Railing`,
            afterRise: () => {
              const topLift = lift || stairTopLift(getPlan(), piece, i);
              const manualTop = typeof value.above_in === 'number';
              const topInput = number('Top above pad (in)', manualTop ? value.above_in : topLift.inches, 0, 36, above_in => change({ above_in }));
              topInput.step = '0.1';
              if (!manualTop) {
                const note = node('p', topLift.inches > 0
                  ? `Auto · ${formatInches(topLift.inches)} in (${topLift.source})`
                  : 'Auto · flush');
                note.className = 'place-muted';
                row.append(note);
              } else if (canEdit()) {
                row.append(button('Auto', () => {
                  const next = latest(); delete next.above_in;
                  return updateEdge({ stair: next });
                }));
              }
            } });
        }
        if (kind === 'wall') drawRailFields({value,latest,change,field:edgeField,number,slot,
          railLabel:`Edge ${i + 1} Railing`});
      });
      card.append(node('p', 'Drag corners to reshape. Tap + to add a corner. Alt-click a corner to remove it (at least three remain).'));
    }
    card.append(button('Delete', remove), button('Ground and yard', show));
  }
  function markDisabledReason() {
    return !canEdit() ? 'Ground and yard is read-only.' : (getPlan().site?.grade_marks?.length || 0) >= 60
      ? 'A lot can have at most 60 elevation points and lines.' : '';
  }
  function drawMarkCard(mark) {
    card.append(node('h3', markName(mark)));
    let host = card;
    if (mark.points.length > 12) {
      host = node('details'); host.dataset.keepPlace = 'mark-points'; host.open = focusedCorner !== null;
      host.append(node('summary', 'Point heights')); card.append(host);
      listen(host, 'toggle', () => {
        if (!card.contains(host) || host.open || focusedCorner === null) return;
        focusedCorner = null; syncEdgeRows(); graphics(); renderedFocus = cardFocus(); signature = cardSignature();
      });
    }
    mark.points.forEach((_, i) => {
      const row = node('details'); row.dataset.markPoint = String(i); row.className = 'editor-mark-point';
      row.append(node('summary', `Point ${i + 1} \u00b7 ${shownHeight(mark.heights[i])} ft`));
      row.open = mark.kind === 'point' || focusedCorner === i; row.setAttribute('aria-current', String(row.open)); host.append(row);
      listen(row, 'toggle', () => {
        if (!card.contains(row) || row.open === (focusedCorner === i)) return;
        focusedCorner = row.open ? i : null; syncEdgeRows(); graphics(); renderedFocus = cardFocus(); signature = cardSignature();
      });
      const update = (key, value) => {
        const latest = current(); if (!latest || latest.id !== mark.id) return;
        const values = [...latest[key]]; values[i] = value;
        return save({ op: 'update_grade_mark', id: mark.id, [key]: values });
      };
      const height = field('Height (ft)', mark.heights[i], value => update('heights', value), undefined, true, row);
      height.setAttribute('aria-label', `Point ${i + 1} Height (ft)`); height.min = '-50'; height.max = '50'; height.step = '.1';
      const blend = field('Blend (ft)', mark.blends[i], value => update('blends', value), undefined, true, row);
      blend.setAttribute('aria-label', `Point ${i + 1} Blend (ft)`); blend.min = '.5'; blend.max = '100';
      for (const [title, by] of [['Down 0.5 ft', -.5], ['Up 0.5 ft', .5]]) {
        const b = button(title, () => update('heights', Math.round((current().heights[i] + by) * 1000) / 1000));
        b.setAttribute('aria-label', `Point ${i + 1} ${title}`); b.disabled = !canEdit(); row.append(b);
      }
    });
    card.append(node('p', 'Drag points to move them. Tap + to insert a point. Alt-click a line point to remove it (at least two remain).'));
    const del = button('Delete', remove); del.disabled = !canEdit(); card.append(del, button('Ground and yard', show));
  }
  function startDrawing(kind, options = {}) {
    if (!canEdit() || busy) return;
    if (['grade_point', 'grade_line'].includes(kind)) {
      const reason = markDisabledReason(); if (reason) { report(new Error(reason)); return; }
      options = { height: '', blend: 6, ...options };
    }
    if (refuseSideDrawing(view)) return;
    prepare(); tools.setTool('select'); view.setView('ext'); tools.select(null);
    if (kind === 'terraces') Object.assign(drawingOptions, options);
    draft.start(kind, kind === 'terraces' ? drawingOptions : { ...options }); drawing = draft.current(); chosen = null; focusedEdge = null; focusedCorner = null; focusedCornerCount = null; menu = false; drawCard(); graphics();
  }
  async function finishDrawing() {
    if (!canEdit() || busy || readDrawingMarkFields() === false) return;
    if(drawing?.kind==='fireplaces'){
      const at=drawing.points[0],camera=view.camera?.position;
      if(at&&camera)drawing.options.rotation=((Math.atan2(-(camera.x/.3048-at[0]),-camera.z/.3048-at[1])*180/Math.PI)%360+360)%360;
    }
    try { const mark = ['grade_point', 'grade_line'].includes(drawing?.kind), yard = ['yard_rooms', 'mow_zones'].includes(drawing?.kind) ? drawing.kind : null, feature = ['ledge', 'steps', 'spa'].includes(drawing?.kind); if (await draft.finish()) { drawing = null;
      if (mark) choose('grade_marks', getPlan().site.grade_marks.at(-1).id);
      else if (yard) choose(yard, getPlan().site[yard].at(-1).id);
      else if (feature) { close(); tools.select({ kind: 'pool', id: getPlan().site.pool.id }); }
      else show(); } }
    catch (error) { report(error); }
  }
  function choose(kind, id, { edge, corner, point } = {}) {
    prepare(); tools.setTool('select'); view.setView('ext');
    if (!['terraces', 'grade_marks'].includes(kind)) { close(); tools.select({ kind, id }); return; }
    if (kind === 'grade_marks') corner = point ?? corner;
    tools.select(null); chosen = { kind, id };
    focusedCornerCount = pointCount();
    focusedCorner = Number.isInteger(corner) && corner >= 0 && corner < focusedCornerCount ? corner : null;
    focusedEdge = focusedCorner === null && Number.isInteger(edge) && edge >= 0 && edge < focusedCornerCount ? edge : null;
    scrollFocus = focusedEdge !== null || focusedCorner !== null;
    menu = false; drawing = null; signature = ''; refresh(); tools.revealSelection?.();
  }
  async function remove() {
    if (tools.selectedMembers?.().length > 1) return tools.deleteSelected();
    const piece = current(); if (!piece || !canEdit() || busy) return;
    if (!await window.promptConfirm(`Delete ${chosen.kind === 'grade_marks' ? markName(piece) : words[chosen.kind]}?`, 'Undo restores it.', 'Delete', 'Cancel')) return;
    await save({ op: chosen.kind === 'grade_marks' ? 'delete_grade_mark' : 'delete_pad', id: piece.id });
    if (!current()) show();
  }
  function show() { prepare(); view.setView('ext'); tools.select(null); menu = true; chosen = null; focusedEdge = null; focusedCorner = null; focusedCornerCount = null; drawing = null; signature = ''; refresh(); }
  function refresh() {
    if (dock) {
      const key = JSON.stringify(getPlan()?.site);
      if (key !== sceneKey) {
        sceneKey = key;
        const host = document.getElementById('scene-yard'); host.replaceChildren(); drawPadList(host);
        for (const row of siteRows(getPlan())) {
          const entry = button(`${words[row.kind]} ${row.index + 1}`, () => choose(row.kind, row.piece.id));
          listen(entry, 'contextmenu', event => { event.preventDefault(); tools.openContextMenu?.(event, { kind: row.kind, id: row.piece.id }); });
          host.append(entry);
        }
      }
    }
    if (chosen && !current()) { chosen = null; focusedEdge = null; focusedCorner = null; menu = true; }
    const cornerCount = pointCount();
    if (cornerCount !== focusedCornerCount) { focusedEdge = null; focusedCorner = null; focusedCornerCount = cornerCount; }
    const key = cardSignature();
    if ((menu || chosen || drawing) && key !== signature) { signature = key; drawCard(); }
    graphics(); tint();
  }
  function handleMode(event) {
    return canEdit() && event.button === 0 && view.state.view === 'ext'
      && !drawing && ['select', 'move'].some(id => document.getElementById(`rail-${id}`)?.getAttribute('aria-pressed') === 'true');
  }
  function hit(event) {
    if (view.gameView?.()) return null;
    if (!handleMode(event) || !current() && !menu) return null;
    // Project from the current camera, including while a save is pending.
    graphics();
    return handles.find(h => Math.hypot(h.screen[0] - event.clientX, h.screen[1] - event.clientY) <= HANDLE_HIT_PX) || null;
  }
  function padHits(x, y) {
    if (view.state.view !== 'ext') return [];
    const r = ray({ clientX: x, clientY: y }), point = new THREE.Vector3(), hits = new Map();
    const pads = getPlan()?.site?.terraces || [];
    const pickable = id => !view.isPieceHidden?.({ id, kind: 'pad' }) && view.isPiecePickable?.({ id, kind: 'pad' }) !== false;
    for (const pad of [...pads].reverse()) {
      if (!pickable(pad.id)) continue;
      if (padSloped(pad)) {
        const [low, high] = padHeightRange(pad);
        // Bound the ray by the low/high planes, then the polygon crossings.
        // Mean-value coordinates are defined inside: their extension outside
        // a concave pad can have extra roots or poles. Never refine across it.
        if (Math.abs(r.direction.y) < 1e-10) continue;
        const t0 = (low * FT - r.origin.y) / r.direction.y, t1 = (high * FT - r.origin.y) / r.direction.y;
        const start = Math.max(0, Math.min(t0, t1)), end = Math.max(t0, t1);
        if (end < start) continue;
        r.at(start, point); const a = [point.x / FT, -point.z / FT];
        r.at(end, point); const b = [point.x / FT, -point.z / FT];
        const dx = b[0] - a[0], dy = b[1] - a[1], length2 = dx * dx + dy * dy, cuts = [start, end];
        if (length2) pad.polygon.forEach((p, i) => {
          const q = segmentIntersection(a, b, p, pad.polygon[(i + 1) % pad.polygon.length]);
          if (q) cuts.push(start + (end - start) * ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / length2);
        });
        cuts.sort((a, b) => a - b);
        const residual = t => {
          r.at(t, point);
          return point.y / FT - padSurfaceAt(pad, point.x / FT, -point.z / FT);
        };
        let found = false;
        for (let j = 1; j < cuts.length && !found; j++) {
          let lo = cuts[j - 1], hi = cuts[j];
          r.at((lo + hi) / 2, point);
          const q = [point.x / FT, -point.z / FT];
          if (!contains(pad.polygon, q) && !pad.polygon.some((a, i) => edgeDistance(q, a, pad.polygon[(i + 1) % pad.polygon.length]) < 1e-8)) continue;
          let f = residual(lo);
          if (!Number.isFinite(f)) continue;
          if (Math.abs(f) < 1e-8) { r.at(lo, point); found = true; break; }
          // A shallow ray can cross a concave pad's hill twice in one
          // interior interval. Find the first bracket, not just the end signs.
          const end = hi, begin = lo;
          let bracket = false;
          for (let k = 1; k <= 32; k++) {
            hi = begin + (end - begin) * k / 32;
            const value = residual(hi);
            if (!Number.isFinite(value)) break;
            if (f * value <= 0) { bracket = true; break; }
            lo = hi; f = value;
          }
          if (!bracket) continue;
          for (let i = 0; i < 32 && hi - lo > 1e-8; i++) {
            const middle = (lo + hi) / 2, value = residual(middle);
            if (f * value > 0) { lo = middle; f = value; } else hi = middle;
          }
          r.at((lo + hi) / 2, point); found = true;
        }
        if (!found) {
          // A selection apron extends each edge height sideways by 0.6 ft.
          // Intersect the linear edge ramp and its flat endpoint caps rather
          // than extending mean-value coordinates outside a concave polygon.
          let nearest = Infinity;
          const accept = (t, a, b, cap) => {
            if (t < 0 || t >= nearest || !Number.isFinite(t)) return;
            r.at(t, point);
            const q = [point.x / FT, -point.z / FT], dx = b[0]-a[0], dy = b[1]-a[1];
            const length2 = dx*dx+dy*dy, u = length2 ? ((q[0]-a[0])*dx+(q[1]-a[1])*dy)/length2 : 0;
            if (cap === 0 ? u > 0 : cap === 1 ? u < 1 : u < 0 || u > 1) return;
            if (!contains(pad.polygon, q) && edgeDistance(q, a, b) < .6) nearest = t;
          };
          pad.polygon.forEach((a, i) => {
            const b = pad.polygon[(i+1)%pad.polygon.length], dx = b[0]-a[0], dy = b[1]-a[1];
            const h0 = padCornerHeight(pad, i), h1 = padCornerHeight(pad, (i+1)%pad.polygon.length);
            const length2 = dx*dx+dy*dy;
            if (length2) {
              const u0 = ((r.origin.x/FT-a[0])*dx+(-r.origin.z/FT-a[1])*dy)/length2;
              const du = (r.direction.x*dx-r.direction.z*dy)/FT/length2;
              accept((h0+(h1-h0)*u0-r.origin.y/FT)/(r.direction.y/FT-(h1-h0)*du), a, b, null);
            }
            accept((h0*FT-r.origin.y)/r.direction.y, a, b, 0);
            accept((h1*FT-r.origin.y)/r.direction.y, a, b, 1);
          });
          if (nearest === Infinity) continue;
          r.at(nearest, point);
        }
      } else if (!r.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -pad.height * FT), point)) continue;
      const q = [point.x / FT, -point.z / FT];
      const inside = contains(pad.polygon, q);
      if (inside || pad.polygon.some((a, i) => edgeDistance(q, a, pad.polygon[(i + 1) % pad.polygon.length]) < .6))
        hits.set(pad.id, { kind: 'terraces', id: pad.id, building: null, inside, distance: r.origin.distanceTo(point), point: point.toArray() });
    }
    const objects = [];
    const visit = (object, retaining = false) => {
      if (!object.visible) return;
      retaining ||= object.userData.yardPart === 'retaining_walls';
      if (retaining && object.isMesh) objects.push(object);
      for (const child of object.children) visit(child, retaining);
    };
    if (view.groups.site) { view.groups.site.updateWorldMatrix(true, true); visit(view.groups.site); }
    for (const hit of raycaster.intersectObjects(objects, false)) {
      const edge = padEdgeOfHit(hit);
      const pad = edge && pads.find(pad => pad.id === edge.id);
      if (!pad || edge.edge >= pad.polygon.length || !pickable(edge.id)) continue;
      const existing = hits.get(edge.id);
      // The exterior apron is only a selection aid, never an occluder of real
      // edge geometry. Flush tops also win ties against the interior plane.
      if (!existing || (existing.edge === undefined && (!existing.inside || hit.distance <= existing.distance + 1e-4)) || hit.distance < existing.distance)
        hits.set(edge.id, { kind: 'terraces', id: edge.id, building: null, edge: edge.edge, distance: hit.distance, point: hit.point.toArray() });
    }
    return [...hits.values()];
  }
  const padShape = piece => JSON.stringify([piece.polygon, piece.height, piece.rise_ft, piece.blends]);
  function restoreMarkPreview(g) {
    if (g?.kind !== 'mark' || !g.preview) return;
    const site = getPlan().site;
    // Do not overwrite a replacement received while this pointer was held.
    if (site.grade_marks?.find(m => m.id === g.id) === g.preview)
      site.grade_marks = site.grade_marks.map(m => m.id === g.id ? g.original : m);
  }
  function beginMark(event, handle) {
    if (busy) return false;
    if (chosen?.kind !== 'grade_marks' || chosen.id !== handle.id) choose('grade_marks', handle.id, { point: handle.index });
    const mark = current(); if (!mark) return false;
    const height = groundAt(getPlan(), ...handle.at), start = ground(event, height); if (!start) return false;
    const points = mark.points.map(p => [...p]), heights = [...mark.heights], blends = [...mark.blends];
    if (event.altKey) {
      if (handle.insert) return true;
      if (mark.kind !== 'line') { report(new Error('Delete removes an elevation point.')); return true; }
      if (points.length <= 2) { report(new Error('A line keeps at least two points.')); return true; }
      points.splice(handle.index, 1); heights.splice(handle.index, 1); blends.splice(handle.index, 1);
    } else if (handle.insert) {
      if (points.length >= 50) return true;
      points.splice(handle.index + 1, 0, [...handle.at]);
      heights.splice(handle.index + 1, 0, (heights[handle.index] + heights[handle.index + 1]) / 2);
      blends.splice(handle.index + 1, 0, (blends[handle.index] + blends[handle.index + 1]) / 2);
    }
    gesture = { kind: 'mark', id: mark.id, index: handle.index + (handle.insert ? 1 : 0), handle, original: mark,
      points, heights, blends, remove: event.altKey, start, height, client: [event.clientX, event.clientY],
      enabled: view.controls.enabled, pointer: event.pointerId };
    view.controls.enabled = false; canvas.setPointerCapture(event.pointerId); return true;
  }
  function begin(event, handle = hit(event)) {
    if (view.gameView?.()) return false;
    if (!handle || !handleMode(event) || gesture) return false;
    if (handle.mark) return beginMark(event, handle);
    const piece = current(); if (!piece) return false;
    const height = handle.insert ? padEdgeAt(piece, handle.index, .5).height : padCornerHeight(piece, handle.index);
    const start = ground(event, height); if (!start) return false;
    gesture = { kind: 'vertex', id: piece.id, index: handle.index, handle, source: piece.polygon,
      shape: padShape(piece), waiting: busy,
      remove: event.altKey, polygon: editVertex(piece.polygon, handle, handle.at, { remove: event.altKey }),
      start, enabled: view.controls.enabled, height, client: [event.clientX, event.clientY], pointer: event.pointerId };
    view.controls.enabled = false; canvas.setPointerCapture(event.pointerId); return true;
  }
  function resumeHeldHandle() {
    const g = gesture; if (!g?.waiting) return;
    g.waiting = false;
    const piece = current();
    if (!canEdit() || signal.aborted || piece?.id !== g.id || padShape(piece) !== g.shape) {
      g.refused = true;
      report(new Error('The pad changed while it was saving. Try dragging its corner again.'));
    } else if (g.latest) pointerMove(g.latest);
    if (g.released) pointerUp(g.released, g.refused);
  }
  // typing: mid-keystroke values ("0" on the way to "0.75") are skipped, not refused.
  function readDrawingMarkFields(typing = false) {
    if (!['grade_point', 'grade_line'].includes(drawing?.kind)) return;
    const height = card.querySelector('[aria-label="Height (ft)"]'), blend = card.querySelector('[aria-label="Blend (ft)"]');
    if (height) {
      const value = String(height.value).trim(), number = Number(value);
      if (value && (!Number.isFinite(number) || number < -50 || number > 50)) {
        if (typing !== true) report(new Error('Choose elevation heights from -50 to 50 feet.'));
        return false;
      }
      drawing.options.height = value;
    }
    if (blend && String(blend.value).trim() && Number.isFinite(Number(blend.value))) {
      if (Number(blend.value) < .5) {
        if (typing === true) return;
        report(new Error('Blend is at least 0.5 ft.')); blend.value = drawing.options.blend;
      } else drawing.options.blend = Number(blend.value);
    }
  }
  function pointerArmedDown(event) {
    if (!canEdit() || busy || event.button !== 0 || view.state.view !== 'ext') return false;
    if (!drawing) return false;
    if (['grade_point', 'grade_line'].includes(drawing.kind) && markDisabledReason()) return false;
    if (refuseSideDrawing(view)) { draft.cancel(); drawing = null; drawCard(); graphics(); return false; }
    if (readDrawingMarkFields() === false) return false;
    const p = ground(event); if (p) { draft.add(p, event.shiftKey); drawCard(); graphics(); }
    gesture = { kind: 'draw', enabled: view.controls.enabled, pointer: event.pointerId }; view.controls.enabled = false; canvas.setPointerCapture(event.pointerId); return true;
  }
  function pointerDown(event) {
    return pointerArmedDown(event) || begin(event);
  }
  function pointerMove(event) {
    if (drawing && !busy) { const p = ground(event); if (p) { draft.move(p, event.shiftKey); graphics(); } return true; }
    if (!gesture || gesture.pointer !== event.pointerId) return false;
    if (gesture.kind === 'draw') return true;
    if (gesture.refused) return true;
    if (gesture.waiting) { gesture.latest = { clientX: event.clientX, clientY: event.clientY, pointerId: event.pointerId, shiftKey: event.shiftKey }; return true; }
    const p = ground(event, gesture.height); if (!p) return true;
    gesture.moved ||= Math.hypot(event.clientX - gesture.client[0], event.clientY - gesture.client[1]) >= DRAG_THRESHOLD_PX;
    if (!gesture.moved) return true;
    if (gesture.kind === 'mark') {
      if (gesture.remove) return true;
      const at = gesture.handle.at.map((v, i) => v + p[i] - gesture.start[i]);
      gesture.points[gesture.index] = event.shiftKey ? at : snapPadPoint(at, getPlan(), gesture.id);
      gesture.preview = { ...gesture.original, points: gesture.points.map(p => [...p]), heights: [...gesture.heights], blends: [...gesture.blends] };
      getPlan().site.grade_marks = getPlan().site.grade_marks.map(m => m.id === gesture.id ? gesture.preview : m);
    } else if (gesture.kind === 'vertex') {
      const at = gesture.handle.at.map((v, i) => v + p[i] - gesture.start[i]);
      gesture.polygon = editVertex(gesture.source, gesture.handle, event.shiftKey ? at : snapPadPoint(at, getPlan(), chosen.id), { remove: gesture.remove });
    }
    else gesture.by = p.map((v, i) => v - gesture.start[i]);
    graphics(); return true;
  }
  function pointerUp(event, cancel) {
    if (!gesture || gesture.pointer !== event.pointerId) return false;
    const g = gesture; view.controls.enabled = g.enabled;
    if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
    if (g.waiting && !cancel) {
      g.released = { pointerId: event.pointerId, clientX: event.clientX, clientY: event.clientY };
      return true;
    }
    gesture = null;
    if (g.kind === 'mark') {
      restoreMarkPreview(g);
      if (!cancel && canEdit() && current()?.id === g.id && current() === g.original) {
        if (g.moved || g.handle.insert || g.remove) {
          const topology = g.points.length !== g.original.points.length;
          if (topology) { focusedCorner = null; focusedCornerCount = g.points.length; }
          save({ op: 'update_grade_mark', id: g.id, points: g.points, require_inside: true, ...(topology ? { heights: g.heights, blends: g.blends } : {}) }).catch(report);
        } else {
          focusedCorner = g.index; focusedCornerCount = pointCount(); scrollFocus = true; drawCard(); signature = cardSignature();
        }
      }
      graphics(); return true;
    }
    if (!cancel && !g.refused && canEdit() && g.kind !== 'draw') {
      if (g.kind === 'vertex' && !g.moved && !g.handle.insert && !g.remove && current()?.id === g.id) {
        focusedCorner = g.index; focusedEdge = null; focusedCornerCount = current().polygon.length; scrollFocus = true;
        drawCard(); signature = cardSignature();
      }
      if (g.kind === 'vertex' && (g.moved || g.handle.insert || g.remove) && JSON.stringify(g.polygon) !== JSON.stringify(g.source)) {
        const piece = current();
        if (piece?.id !== g.id) { graphics(); return true; }
        const edges = piece.edges?.map(e => ({ ...e })) || g.source.map(() => ({ edge: 'slope' }));
        const corners = {};
        for (const key of ['rise_ft', 'blends']) if (piece[key]) {
          const values = [...piece[key]];
          if (g.remove && g.polygon.length < g.source.length) values.splice(g.index, 1);
          else if (g.handle.insert) {
            const edge = padEdgeAt(piece, g.index, .5);
            values.splice(g.index + 1, 0, key === 'rise_ft' ? edge.height - piece.height : edge.blend);
          }
          corners[key] = values;
        }
        if (g.remove && g.polygon.length < g.source.length) edges.splice(g.index, 1);
        else if (g.handle.insert) edges.splice(g.index + 1, 0, { ...edges[g.index] });
        if (g.polygon.length !== g.source.length) { focusedEdge = null; focusedCorner = null; }
        save({ op: 'update_pad', id: g.id, polygon: g.polygon, edges, ...corners }).catch(report);
      }
    }
    if (g.kind === 'draw' && (drawing?.kind === 'grade_point' || drawing?.kind === 'fireplaces' || drawing?.kind === 'fire_pit' && drawing.options.shape !== 'outline')) {
      if (cancel) draft.back(); else finishDrawing();
    }
    graphics(); return true;
  }
  // The shell supplies its home in the yard group; older embedding harnesses
  // can still ask this module to supply the button.
  const existingOpen = document.getElementById('rail-ground');
  const open = existingOpen || button('Ground and yard', show);
  if (existingOpen) listen(open, 'click', show);
  else { open.id = 'rail-ground'; document.getElementById('editor-rail').append(open); }
  listen(document.getElementById('editor-rail'), 'click', event => {
    const b = event.target.closest?.('button');
    if (b && b !== open && !['rail-undo', 'rail-redo'].includes(b.id)) close();
  }, { capture: true });
  listen(document, 'keydown', event => {
    if (isSceneSearchTarget(event.target) || card.hidden || event.target.closest?.('input,textarea,select,[contenteditable="true"]')) return;
    if (document.querySelector('#cc-confirm-modal:not(.hidden), #cc-input-modal:not(.hidden), dialog[open], #editor-dialog:not([hidden]), #editor-context-menu:not([hidden])')) return;
    if (event.key === 'Escape') { close(); event.stopImmediatePropagation(); }
    else if (drawing && event.key === 'Enter') { event.preventDefault(); event.stopImmediatePropagation(); finishDrawing(); }
    else if (drawing && event.key === 'Backspace') { event.preventDefault(); event.stopImmediatePropagation(); draft.back(); drawCard(); graphics(); }
    else if (chosen && event.key === 'Delete') { event.stopImmediatePropagation(); remove().catch(report); }
  }, { capture: true });
  listen(canvas, 'pointermove', event => { if (drawing && !gesture) pointerMove(event); });
  view.controls.addEventListener('change', graphics);
  listen(canvas.parentElement, 'twinrebuilt', refresh);
  // Scoped yard rebuilds replace the geometry while keeping the grade layer.
  listen(canvas.parentElement, 'twinyardrebuilt', () => { if (grade || !card.hidden) { graphics(); tint(); } });
  signal.addEventListener('abort', () => { disposeSlots(); cancelPadDrag(); if (gesture) pointerUp({ pointerId: gesture.pointer }, true); clearStatus(); dock?.properties.clear(card); clearGraphics(); previewLine.geometry.dispose(); group.removeFromParent(); material.dispose(); focusedMaterial.dispose(); layer.remove(); card.remove(); if (!existingOpen) open.remove(); view.controls.removeEventListener('change', graphics); }, { once: true });
  return { show, choose, startDrawing, refresh, hit, begin, padHits, pointerArmedDown, pointerDown, pointerMove, pointerUp,
    dragging: () => !!(gesture?.moved || padDrag?.moved),
    visibilitySelection: () => chosen && {id:chosen.id,kind:chosen.kind === 'grade_marks' ? 'grade_marks' : 'pad'},
    selectionChanged(state) { if (state.id && chosen) close(); }, cancel: close, handles: () => handles };
}
