import { lightEntity } from './bath_lights.js';
import { cachedModelRecord } from '../twin_library.js';
import { floorPiece, runFrame, islandFrame } from '../kitchen_runs.js';
import { roomFireplaceFrame } from '../room_fireplaces.js';
import { pieceFrame } from '../piece_frames.js';
import { porchFireplaces } from '../porch_fireplaces.js';
import { porchDoors, porchDoor } from '../porch_doors.js';
import { icon } from './icons.js';
import { visibilityKind } from '../twin_visibility.js';
import { contains } from '../twin_generator.js';
import { isSupported } from '../roof_supports.js';
import { allPorches } from '../gutter_presence.js';
import { porchPosts } from '../porch_posts.js';
import { porchStairs } from '../porch_stairs.js';

const label = (piece, kind) => piece.name || (kind==='item' && (cachedModelRecord(piece.asset)?.name || window.twinManifest?.[piece.asset]?.name || (piece.object_kind || 'item').replaceAll('_',' ').replace(/^./,c=>c.toUpperCase()))) || (kind === 'roof' && isSupported(piece) ? `Awning ${piece.id}` : `${kind[0].toUpperCase() + kind.slice(1).replaceAll('_', ' ')} ${piece.id}`);
const list = value => Array.isArray(value) ? value : value ? [value] : [];

function haEntityNames(state) {
  const names=new Map();
  for(const device of state?.devices||[])for(const entity of [device,...(device.entities||[]),...(device.controls||[])]){
    const id=entity?.entity_id,name=entity?.attributes?.friendly_name||entity?.friendly_name||entity?.name;
    if(id&&name)names.set(id,name);
  }
  return names;
}

export function lightFixtureNamesSignature(plan, state) {
  const names=haEntityNames(state);
  return JSON.stringify(Object.keys(plan?.light_fixtures||{}).sort().map(id=>[id,names.get(id)||null]));
}

// One ordered ownership tree. Shared walls get one home (the first adjoining
// room); unassigned pieces remain on their floor, never silently disappear.
export function sceneRows(plan, haState = null) {
  const rows = [], add = (piece, kind, parent, building = null, name = label(piece, kind), extra = {}) => {
    const row = { id: piece.id, key: JSON.stringify([building, piece.id]), kind, name, parent, building, depth: parent ? parent.depth + 1 : 0, piece, ...extra };
    rows.push(row); return row;
  };
  const fixtures = Object.entries(plan?.light_fixtures || {}).flatMap(([entity_id, fs]) => fs.map(f => ({ ...f, entity_id, sceneKind: 'light_fixture' })))
    .concat((plan?.effect_fixtures || []).map(f => ({ ...f, sceneKind: 'effect_fixture' })));
  const assignedFixtures = new Set();
  const vanityNames = new Map(), vanityRooms = new Map(), entityNames = haEntityNames(haState);
  for(const b of plan?.buildings||[])for(const run of b.runs||[])if(run.kind==='bath'){
    const room=runFrame(b,run)?.room?.id;
    for(const e of run.elements||[]){
      const lights=e.upper?.lights;if(!lights)continue;
      const noun={sconces:'sconce',bar:'bar',pendants:'pendant'}[lights.style];
      for(const [i,id] of lights.ids.entries()){
        vanityNames.set(JSON.stringify([lightEntity(lights,i),id]),`Vanity ${noun}${lights.ids.length>1?' '+(i+1):''}`);
        vanityRooms.set(JSON.stringify([b.id,lightEntity(lights,i),id]),room);
      }
    }
  }
  const fixtureName=p=>p.sceneKind==='light_fixture'?(vanityNames.get(JSON.stringify([p.entity_id,p.id]))||p.name||entityNames.get(p.entity_id)||p.entity_id):label(p,'effect');
  const anchorHost=p=>p.anchor?.host||p.anchors?.find(Boolean)?.host;
  for (const b of plan?.buildings || []) {
    const building = add(b, 'building', null, b.id), levels = new Map(), rooms = new Map(), pieces = new Map();
    for (const [i, l] of [...(b.levels || [])].sort((a, c) => a.elevation - c.elevation).entries())
      levels.set(l.id, add(l, 'level', building, b.id, ((plan.buildings.length > 1 ? `${b.name || b.id} · ` : '') + (l.name || `Floor ${i + 1}`)), { floorKey: `${b.id}:${l.id}` }));
    for (const r of b.rooms || []) rooms.set(r.id, add(r, 'room', levels.get(r.level) || building, b.id));
    const boundsWall = (r,w) => r.walls?.includes(w.id) || w.joints?.length === 2 && r.joints?.some((id, i, cycle) =>
      [id, cycle[(i + 1) % cycle.length]].every(j => w.joints.includes(j)));
    const wallRoom = w => (b.rooms || []).find(r => boundsWall(r,w));
    const radians=(b.rotation||0)*Math.PI/180,c=Math.cos(radians),s=Math.sin(radians),position=b.position||[0,0];
    const localPoint=point=>{const x=point[0]-position[0],y=point[1]-position[1];return [x*c+y*s,-x*s+y*c];};
    const parentFor = p => {
      const host = p.host || {}, anchored=anchorHost(p), wall = (b.walls || []).find(w => w.id === (p.wall || host.wall || (anchored?.kind==='wall'?anchored.id:null)));
      const anchor = (b.anchors || []).find(a => a.id === host.anchor);
      const opening = (b.openings || []).find(o => o.id === host.opening);
      if(host.piece) return rooms.get(host.piece.porch) || levels.get(pieceFrame(b,host.piece)?.level) || building;
      if (host.fireplace) {
        const fp = b.fireplaces?.find(f => f.id === host.fireplace), frame = fp && roomFireplaceFrame(b,fp);
        return rooms.get(frame?.room?.id) || levels.get(frame?.wall.level) || building;
      }
      if (anchor) return pieces.get(anchor.id)?.parent || parentFor({ ...anchor, host: { ...anchor.host, anchor: null } });
      if (opening) return pieces.get(opening.id)?.parent || building;
      const fixture=!!p.sceneKind;
      const point = [p.position, p.at, p.path?.[0]].find(v => Array.isArray(v) && v.length >= 2 && v.every(Number.isFinite));
      // Lot fixtures use world feet; the building's own pieces use local feet.
      const local=point&&(fixture?localPoint(point):point);
      const vanityRoom=rooms.get(vanityRooms.get(JSON.stringify([b.id,p.entity_id,p.id])));
      if(vanityRoom)return vanityRoom;
      if(fixture&&anchored?.kind==='wall'&&wall){
        const inRoom=r=>r.polygon&&contains(r.polygon,local);
        // A wall kept whole across a T-junction bounds none of its rooms; fall back to any room on its level holding the light.
        const room=local&&((b.rooms||[]).find(r=>boundsWall(r,wall)&&inRoom(r))||(b.rooms||[]).find(r=>r.level===wall.level&&inRoom(r)));
        return rooms.get(room?.id)||levels.get(wall.level)||building;
      }
      const room = rooms.get(host.floor || host.ceiling || p.room) || rooms.get(wall && wallRoom(wall)?.id);
      if (room) return room;
      const spatial = local && (b.rooms || []).find(r => (!p.level || r.level === p.level) && r.polygon && contains(r.polygon, local));
      return rooms.get(spatial?.id) || levels.get(p.level || wall?.level) || building;
    };
    for (const [collection, kind] of [[b.walls,'wall'],[b.openings,'opening'],[b.items,'item'],
      [(b.anchors || []).filter(p => !p.device),'anchor'],[(b.anchors || []).filter(p => p.device),'anchor'],[b.devices,'device'],[b.fixtures,'fixture'],[b.lights,'light']])
      for (const p of collection || []) pieces.set(p.id, add(p, kind, kind === 'wall' ? rooms.get(wallRoom(p)?.id) || levels.get(p.level) || building : parentFor(p), b.id,
        label(p, kind === 'anchor' && p.device ? 'device' : kind), { visibilityKind: p.device ? 'device' : p.object_kind === 'lamp' ? 'fixture' : visibilityKind(kind), piece: p }));
    const roofs = new Map([...(b.roofs || []), ...(b.roof?.sections || [])].map(p => [p.id, p]));
    const awnings = [...roofs.values()].filter(isSupported);
    const porchRows = new Map();
    for (const [collection, kind] of [[b.stairs,'stair'],[[...roofs.values()],'roof'],[b.dormers,'dormer'],[b.solar_zones,'solar_zone'],[allPorches(b),'porch']])
      // A porch is also a room of the same id (its floor, walls and openings hang there); list it once.
      for (const p of collection || []) if (!(kind === 'porch' && (!p.id || rooms.has(p.id)))) {
        const row = add(p, kind, levels.get(p.level) || building, b.id,
          kind === 'roof' && isSupported(p) && !p.name ? `Awning ${awnings.indexOf(p)+1}` : label(p, kind));
        if (kind === 'porch') porchRows.set(p.id, row);
      }
    for (const post of porchPosts(b)) if (post.porchId) {
      const parent = rooms.get(post.porchId) || porchRows.get(post.porchId) || levels.get(post.porch.level) || building;
      add({ ...post.piece, id: post.id }, 'porch_post', parent, b.id, `Post ${post.index + 1}`, {
        piece: post.piece, porchId: post.porchId, postIndex: post.index, level: b.rooms?.find(r => r.id === post.porchId)?.level || post.porch.level || b.levels?.[0]?.id,
      });
    }
    for (const stair of porchStairs(b)) {
      const parent = rooms.get(stair.porchId) || porchRows.get(stair.porchId) || levels.get(stair.porch.level) || building;
      add({ ...stair.piece, id: stair.id }, 'porch_stair', parent, b.id, `Stairs ${stair.index + 1}`, {
        piece: stair.piece, porchId: stair.porchId, stairIndex: stair.index, level: b.rooms?.find(r => r.id === stair.porchId)?.level || stair.porch.level || b.levels?.[0]?.id,
      });
    }
    for (const door of porchDoors(b)) {
      const parent=rooms.get(door.porchId) || porchRows.get(door.porchId) || levels.get(door.porch.level) || building;
      add({...door.piece,id:door.id},'porch_door',parent,b.id,porchDoor(door.piece).width_ft>4?'Double door':'Door', {piece:door.piece,porchId:door.porchId,level:b.rooms?.find(r=>r.id===door.porchId)?.level || door.porch.level || b.levels?.[0]?.id});
    }
    for (const fireplace of porchFireplaces(b)) {
      const parent=rooms.get(fireplace.porchId) || porchRows.get(fireplace.porchId) || levels.get(fireplace.porch.level) || building;
      add({...fireplace.piece,id:fireplace.id},'porch_fireplace',parent,b.id,'Fireplace', {piece:fireplace.piece,porchId:fireplace.porchId,level:b.rooms?.find(r=>r.id===fireplace.porchId)?.level || fireplace.porch.level || b.levels?.[0]?.id});
    }
    for(const piece of b.runs||[]){const island=floorPiece(piece),f=island?islandFrame(b,piece):runFrame(b,piece),level=island?f?.room.level:f?.wall.level;add(piece,'run',rooms.get(f?.room?.id)||levels.get(level)||building,b.id,piece.kind==='bath_floor'?'Tub':island?(piece.form==='table'?'Table':'Island'):piece.kind==='built_in'?'Built-in':piece.kind==='bath'?'Bathroom':'Kitchen',{level,parentPieceId:f?.room?.id});}
    for(const piece of b.fireplaces||[]){const f=roomFireplaceFrame(b,piece);add(piece,'room_fireplace',rooms.get(f?.room?.id)||levels.get(f?.wall.level)||building,b.id,'Fireplace',{level:f?.wall.level,parentPieceId:f?.room?.id});}
    for (const p of fixtures.filter(p => (p.building || p.anchor?.host?.building || p.anchors?.find(Boolean)?.host?.building) === b.id)) {
      assignedFixtures.add(p.id); add(p, p.sceneKind, parentFor(p), b.id, fixtureName(p), { piece: p });
    }
  }
  const yard = add({ id: 'yard' }, 'group', null, null, 'Yard');
  for (const [collection, kind, title] of [['terraces','terraces','Pad'],['hardscape','hardscape','Path / hardscape'],['beds','beds','Planting bed'],['edges','edges','Edge planting'],
    ['pool','pool','Pool'],['fire_pit','fire_pit','Fire pit'],['fireplaces','fireplaces','Outdoor fireplace'],['fence','fence','Fence'],['yard_rooms','yard_rooms','Yard room'],['mow_zones','mow_zones','Mowing zone'],['planting','planting','Plant'],['furniture','furniture','Furniture'],['devices','device','Device']]) {
    for (const [i, p] of list(plan?.site?.[collection]).entries()) {
      const piece = { ...p, id: p.id || `${kind}:${i}` }, row = add(piece, kind, yard, null, p.name || `${title} ${i + 1}`, { piece, visibilityKind: p.object_kind === 'lamp' ? 'fixture' : visibilityKind(kind) });
      if (kind === 'pool') for (const f of p.features || []) add(f, f.kind, row, null, label(f, f.kind), { piece: f, poolId: piece.id });
    }
  }
  for (const p of fixtures.filter(p => !assignedFixtures.has(p.id))) add(p, p.sceneKind, yard, null, fixtureName(p), { piece: p });
  // Construction records are grouped above for lookup; flatten in tree order.
  const children = new Map();
  for (const r of rows) { const key = r.parent || null; if (!children.has(key)) children.set(key, []); children.get(key).push(r); }
  const ordered = [], visit = parent => { const siblings = children.get(parent) || []; for (const [index, r] of siblings.entries()) {
    r.position = index + 1; r.siblings = siblings.length; ordered.push(r); visit(r);
  } };
  visit(null); return ordered;
}

const searchTypes = {
  fireplaces: 'outdoor fireplace yard fire masonry chimney',
  light_fixture: 'light fixture lamp', effect_fixture: 'effect fixture', fixture: 'fixture', light: 'light',
  run:'kitchen cabinet sink appliance', room_fireplace:'fireplace fire room', porch_post: 'post porch', porch_door: 'door porch', porch_fireplace: 'fireplace fire porch', porch_stair: 'stairs stair porch', terraces: 'pad terrace', hardscape: 'path hardscape',
  beds: 'bed planting', edges: 'edge', planting: 'plant', yard_rooms: 'yard room', mow_zones: 'mowing zone mower', solar_zone: 'solar',
};
// Keep original offsets for labels, including camel-case boundaries. Queries
// use literal prefixes, so punctuation never becomes query syntax or HTML.
function searchField(value) {
  const text = String(value ?? ''), lower = text.toLowerCase(), starts = [];
  const words = /(^|[^a-zA-Z0-9]|(?<=[a-z])(?=[A-Z]))([a-zA-Z0-9])/g;
  for (const m of text.matchAll(words)) starts.push(m.index + m[1].length);
  return { lower, starts };
}
export function sceneSearch(rows, query, { modelName } = {}) {
  const words = String(query ?? '').trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return null;
  const matches = new Set(), context = new Set(), ranges = new Map(), ancestors = new Map(), fieldsByText = new Map();
  // Many rows share a type, model and ancestry; tokenize each distinct field
  // once per search. This cache ends with the call, so edits cannot go stale.
  const fieldFor = value => {
    const text = String(value ?? '');
    if (!fieldsByText.has(text)) fieldsByText.set(text, searchField(text));
    return fieldsByText.get(text);
  };
  const parentFields = row => {
    if (!row) return [];
    if (!ancestors.has(row)) ancestors.set(row, [fieldFor(row.name), ...parentFields(row.parent)]);
    return ancestors.get(row);
  };
  for (const row of rows) {
    if (row.kind === 'group') continue;
    const piece = row.piece, name = fieldFor(row.name);
    let type = `${row.kind.replaceAll('_', ' ')} ${searchTypes[row.kind] || ''}`;
    if (row.kind === 'anchor' && piece?.object_kind === 'lamp') type += ' lamp fixture light';
    if (['anchor', 'device'].includes(row.kind) && piece?.device) type += ' device';
    if (row.kind === 'roof' && (row.name.startsWith('Awning') || isSupported(piece || {}))) type += ' awning roof';
    if (row.kind === 'run') type = piece?.kind === 'bath_floor' ? 'run tub freestanding slipper oval filler bathroom' : piece?.kind === 'island' ? (piece?.form==='table'?'run table top legs':'run island kitchen counter seating') : piece?.kind === 'built_in' ? 'run built-in bookcase bench shelves laundry desk cabinet' : piece?.kind === 'bath' ? 'run bathroom vanity vessel mirror medicine sink' : 'run kitchen cabinet sink appliance';
    if (row.kind === 'opening') type += ` ${piece?.kind || ''}`;
    const fields = [name, fieldFor(type), fieldFor(piece?.entity_id), fieldFor(piece?.model),
      fieldFor(piece?.model && modelName?.(piece.model)), ...parentFields(row.parent)];
    if (!words.every(word => fields.some(field => field.starts.some(start => field.lower.startsWith(word, start))))) continue;
    matches.add(row.key);
    const spans = [];
    for (const word of words) for (const start of name.starts)
      if (name.lower.startsWith(word, start)) spans.push([start, start + word.length]);
    spans.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const merged = [];
    for (const span of spans) {
      const last = merged.at(-1);
      if (last && span[0] <= last[1]) last[1] = Math.max(last[1], span[1]);
      else merged.push([...span]);
    }
    ranges.set(row.key, merged);
  }
  for (const row of rows) if (matches.has(row.key))
    for (let p = row.parent; p; p = p.parent) if (!matches.has(p.key)) context.add(p.key);
  return { matches, context, ranges };
}

// Scene and Layers share the exact button, state and layout vocabulary.
export function createSceneRow({ name, select, hidden, locked, toggleHidden, toggleLocked }) {
  const row = document.createElement('div'); row.className = 'editor-scene-row';
  const title = document.createElement(select ? 'button' : 'span'); title.dataset.rowLabel = ''; title.textContent = name;
  if (select) { title.type = 'button'; title.dataset.sceneSelect = ''; title.tabIndex = -1; title.addEventListener('click', select); }
  row.append(title);
  function control(attr, get, toggle, on, off, glyph, other) {
    const button = document.createElement('button'); button.type = 'button'; button.dataset[attr] = '';
    button.addEventListener('click', event => { event.stopPropagation(); toggle(); }); row.append(button);
    return () => { const value = !!get(); button.setAttribute('aria-pressed', String(value));
      button.setAttribute('aria-label', `${value ? off : on} ${name}`); button.title = `${value ? off : on} ${name}`;
      button.replaceChildren(icon(value ? other : glyph)); };
  }
  const eye = toggleHidden ? control('rowEye', hidden, toggleHidden, 'Hide', 'Show', 'eye', 'eye-off') : () => {};
  const lock = control('rowLock', locked, toggleLocked, 'Lock', 'Unlock', 'unlock', 'lock');
  row.update = () => { row.style.opacity = hidden() ? '0.5' : '1'; eye(); lock(); };
  row.update(); return row;
}

export function createSceneTree({ host, getPlan, getHaState, getSelection, selection = null, select, visibility, floors, contextMenu, search = {}, modelName, focusScene, frame }) {
  const life = new AbortController(), signal = life.signal, height = 36;
  let rows = [], active = null, anchorKey = null, mounted = new Map(), children = new Map(), lastSelection = null;
  // Expansion belongs to this editor session, never to the visibility store.
  const expanded = new Map(), searchExpanded = new Map();
  let query = search.input?.value || '', filtered = null;
  const isExpanded = row => filtered ? searchExpanded.get(row.key) !== false : !!expanded.get(row.key);
  const hasVisibleChildren = row => (children.get(row.key) || []).some(child => !filtered || filtered.matches.has(child.key) || filtered.context.has(child.key));
  const setExpanded = (row, value) => (filtered ? searchExpanded : expanded).set(row.key, value);
  const visibleRows = () => {
    const visible = new Set();
    return rows.filter(r => {
      if (filtered && !filtered.matches.has(r.key) && !filtered.context.has(r.key)) return false;
      if (r.parent && (!visible.has(r.parent.key) || !isExpanded(r.parent))) return false;
      visible.add(r.key); return true;
    });
  };
  host.classList.add('editor-scene-tree'); host.setAttribute('role', 'tree'); host.setAttribute('aria-label', 'Scene');
  host.setAttribute('aria-multiselectable', 'true');
  const hidden = r => r.kind === 'group'
    ? !!children.get(r.key)?.length && children.get(r.key).every(c => visibility?.isHidden(c.id, c.visibilityKind || c.kind))
    : !!(r.kind === 'level' && floors?.hidden(r) || visibility?.isHidden(r.id, r.visibilityKind || r.kind) || r.parent && hidden(r.parent));
  const locked = r => {
    if (r.kind === 'group') return !!children.get(r.key)?.length && children.get(r.key).every(c => visibility?.isLocked(c.id, c.visibilityKind || c.kind));
    if (visibility?.isLocked(r.id, r.visibilityKind || r.kind)) return true;
    for (let p = r.parent; p; p = p.parent) {
      if (['building', 'level', 'group'].includes(p.kind) && visibility?.isLocked(p.id)) return true;
      if (['porch_post','porch_stair','porch_door','porch_fireplace','room_fireplace','run'].includes(r.kind) && p.id === (r.porchId??r.parentPieceId) && visibility?.isLocked(p.id, p.visibilityKind || p.kind)) return true;
    }
    return false;
  };
  const rowToRef = r => {
    const ref = { kind: r.kind, pieceId: r.id };
    if (r.building != null) ref.buildingId = r.building;
    const level = r.kind === 'level' ? r.id : r.level ?? r.piece?.level ?? (['porch_post','porch_stair','porch_door','porch_fireplace'].includes(r.kind) ? r.parent?.piece?.level ?? (r.parent?.kind === 'level' ? r.parent.id : null) : null);
    if (level != null) ref.level = level;
    if (r.piece?.entity_id !== undefined) ref.entity_id = r.piece.entity_id;
    if (r.poolId !== undefined) ref.poolId = r.poolId;
    if (r.porchId !== undefined || r.parentPieceId !== undefined) ref.porchId = r.porchId ?? r.parentPieceId;
    return ref;
  };
  const primarySelection = () => selection?.primary?.() || getSelection?.() || null;
  const selectedId = () => primarySelection()?.pieceId ?? primarySelection()?.id ?? null;
  const selectedBuilding = () => primarySelection()?.buildingId ?? primarySelection()?.building ?? null;
  const primaryRowKey = () => {
    const id = selectedId();
    if (!id) return null;
    const building = selectedBuilding();
    return rows.find(r => r.id === id && (!building || r.building === building))?.key ?? null;
  };
  function buildSelectedKeys() {
    const exact = new Set(), anyBuilding = new Set();
    const mems = selection?.members?.();
    if (mems?.length) {
      for (const m of mems) exact.add(JSON.stringify([m.buildingId ?? m.building ?? null, m.pieceId ?? m.id]));
      return { exact, anyBuilding };
    }
    const cur = getSelection?.();
    if (Array.isArray(cur?.members) && cur.members.length) {
      for (const m of cur.members) {
        const id = m.pieceId ?? m.id; if (!id) continue;
        const b = m.buildingId ?? m.building ?? null;
        exact.add(JSON.stringify([b, id]));
        if (!b) anyBuilding.add(id);
      }
      return { exact, anyBuilding };
    }
    const id = selectedId(), building = selectedBuilding();
    if (id) {
      exact.add(JSON.stringify([building ?? null, id]));
      if (!building) anyBuilding.add(id);
    }
    return { exact, anyBuilding };
  }
  const isSetMemberRow = item => !item.floorKey && !['group', 'building', 'level'].includes(item.kind);
  function chooseRow(r, event) {
    active = r.key;
    if (r.kind === 'group') { paint(); return; }
    if (event?.shiftKey) {
      const curVisible = visibleRows();
      const fallbackKey = primaryRowKey();
      const aIdx = curVisible.findIndex(item => item.key === (anchorKey || fallbackKey));
      const bIdx = curVisible.findIndex(item => item.key === r.key);
      const startIdx = aIdx === -1 ? bIdx : Math.min(aIdx, bIdx);
      const endIdx = aIdx === -1 ? bIdx : Math.max(aIdx, bIdx);
      const slice = curVisible.slice(startIdx, endIdx + 1);
      if (aIdx !== -1 && bIdx < aIdx) slice.reverse();
      const refs = slice.filter(item => isSetMemberRow(item) && !hidden(item)).map(rowToRef);
      if (!anchorKey) anchorKey = curVisible[aIdx !== -1 ? aIdx : bIdx]?.key ?? r.key;
      if (!refs.length) return;
      if (select) select(r, { mode: 'range', refs, additive: !!(event.ctrlKey || event.metaKey), event });
      else if (selection) {
        if (event.ctrlKey || event.metaKey) selection.set([...selection.members(), ...refs]);
        else selection.set(refs);
      }
      return;
    }
    anchorKey = r.key;
    if (event?.ctrlKey || event?.metaKey) {
      if (!isSetMemberRow(r)) return;
      const ref = rowToRef(r);
      if (select) select(r, { mode: 'toggle', ref, event });
      else selection?.toggle(ref);
      return;
    }
    if (select) select(r, { mode: 'replace', ref: rowToRef(r), event });
    else selection?.set([rowToRef(r)]);
  }
  function paint() {
    const focused = host.contains(document.activeElement) ? { key: document.activeElement.closest('[data-scene-id]')?.dataset.sceneKey,
      control: document.activeElement.dataset.rowEye !== undefined ? 'row-eye' : document.activeElement.dataset.rowLock !== undefined ? 'row-lock'
        : document.activeElement.dataset.rowDisclosure !== undefined ? 'row-disclosure' : document.activeElement.dataset.sceneSelect !== undefined ? 'scene-select' : null } : null;
    const { exact: selectedKeys, anyBuilding: selectedAnyBuilding } = buildSelectedKeys();
    const isRowSelected = r => selectedKeys.has(r.key) || selectedAnyBuilding.has(r.id);
    const visible = visibleRows(), virtual = visible.length > 300;
    // Clamp before calculating the window when collapsing a long branch.
    host.scrollTop = Math.min(host.scrollTop, Math.max(0, visible.length * height - host.clientHeight));
    const start = virtual ? Math.max(0, Math.floor(host.scrollTop / height) - 4) : 0;
    const end = virtual ? Math.min(visible.length, start + Math.ceil((host.clientHeight || 300) / height) + 8) : visible.length;
    // Keep floor Choose buttons in the tree's natural order even outside the
    // virtual window. Existing floor selectors must always find every floor
    // whose building is expanded. Gaps still occupy their exact row heights.
    const rendered = visible.map((r, i) => ({ r, i })).filter(({ r, i }) => i >= start && i < end || r.floorKey);
    const focusKey = rendered.find(({ r }) => active ? r.key === active : isRowSelected(r))?.r.key || visible[start]?.key;
    host.replaceChildren(); mounted = new Map();
    const spacer = size => { const n = document.createElement('div'); n.style.height = `${size}px`; n.setAttribute('aria-hidden', 'true'); host.append(n); };
    let previous = -1;
    for (const { r, i } of rendered) {
      if (i > previous + 1) spacer((i - previous - 1) * height);
      previous = i;
      const choose = event => chooseRow(r, event);
      const row = createSceneRow({ name: r.name, select: choose, hidden: () => hidden(r), locked: () => locked(r),
        toggleHidden: () => {
          const members = selection?.members?.() || [];
          if (members.length > 1 && members.some(ref => ref.pieceId === r.id && (ref.buildingId ?? null) === (r.building ?? null))) {
            visibility?.setMembers(members, { hidden: !hidden(r) }); return;
          }
          if (r.kind === 'level' && floors) {
            const show = hidden(r);
            if (show) for (let p = r; p; p = p.parent) visibility?.show(p.id);
            if (!show || floors.hidden(r)) floors.toggle(r);
            return;
          }
          if (r.kind === 'group') { const action = hidden(r) ? 'show' : 'hide'; for (const c of rows) { for (let p = c.parent; p; p = p.parent) if (p === r) { visibility?.[action](c.id); if (action === 'show') visibility?.showKind(c.visibilityKind || c.kind); break; } } return; }
          if (hidden(r)) { for (let p = r; p; p = p.parent) { visibility?.show(p.id); visibility?.showKind(p.visibilityKind || p.kind); if (p.kind === 'level' && floors?.hidden(p)) floors.toggle(p); } }
          else visibility?.hide(r.id);
        }, toggleLocked: () => {
          const members = selection?.members?.() || [];
          if (members.length > 1 && members.some(ref => ref.pieceId === r.id && (ref.buildingId ?? null) === (r.building ?? null))) {
            visibility?.setMembers(members, { locked: !locked(r) }); return;
          }
          if (r.kind === 'group') {
            const action = locked(r) ? 'unlock' : 'lock';
            for (const c of rows) for (let p = c.parent; p; p = p.parent) if (p === r) { visibility?.[action](c.id); if (action === 'unlock') visibility?.unlockKind(c.visibilityKind || c.kind); break; }
          } else if (locked(r)) for (let p = r; p; p = p.parent) { visibility?.unlock(p.id); visibility?.unlockKind(p.visibilityKind || p.kind); }
          else visibility?.lock(r.id);
        } });
      row.dataset.sceneId = r.id; row.dataset.sceneKey = r.key; row.setAttribute('role', 'treeitem'); row.setAttribute('aria-label', r.name);
      if (filtered?.context.has(r.key)) row.dataset.sceneContext = '';
      const spans = filtered?.ranges.get(r.key) || [];
      if (spans.length) {
        const title = row.querySelector('[data-row-label]'); title.replaceChildren();
        let end = 0;
        for (const [start, stop] of spans) {
          title.append(r.name.slice(end, start));
          const mark = document.createElement('mark'); mark.textContent = r.name.slice(start, stop); title.append(mark); end = stop;
        }
        title.append(r.name.slice(end));
      }
      row.setAttribute('aria-level', String(r.depth + 1)); row.setAttribute('aria-posinset', String(r.position)); row.setAttribute('aria-setsize', String(r.siblings));
      row.setAttribute('aria-selected', String(isRowSelected(r))); row.tabIndex = r.key === focusKey ? 0 : -1;
      row.style.paddingLeft = `${r.depth * 12}px`;
      if (hasVisibleChildren(r)) {
        const open = isExpanded(r), disclosure = document.createElement('button');
        row.setAttribute('aria-expanded', String(open));
        disclosure.type = 'button'; disclosure.dataset.rowDisclosure = '';
        disclosure.setAttribute('aria-expanded', String(open));
        disclosure.setAttribute('aria-label', `${open ? 'Collapse' : 'Expand'} ${r.name}`);
        disclosure.title = `${open ? 'Collapse' : 'Expand'} ${r.name}`;
        const glyph = icon('chevron'); glyph.style.transform = open ? '' : 'rotate(-90deg)'; disclosure.append(glyph);
        disclosure.addEventListener('click', event => {
          event.stopPropagation(); active = r.key; setExpanded(r, !open); paint();
          mounted.get(r.key)?.querySelector('[data-row-disclosure]').focus({ preventScroll: true });
        });
        row.prepend(disclosure);
      }
      if (r.floorKey) {
        const eye = row.querySelector('[data-row-eye]'), title = row.querySelector('[data-scene-select]');
        eye.dataset.floorVisible = r.floorKey; title.dataset.floor = r.floorKey;
        title.setAttribute('aria-pressed', String(floors?.current?.() === r.floorKey));
        // Per-floor Choose survives as the floor row's primary action.
      }
      row.addEventListener('click', e => { if (e.target === row) choose(e); });
      row.addEventListener('contextmenu', e => { e.preventDefault(); contextMenu?.(e, r); });
      row.addEventListener('focus', () => { active = r.key; });
      row.addEventListener('keydown', e => {
        if (e.target !== row && !e.target.matches('[data-scene-select], [data-row-disclosure]')) return;
        if (e.target.matches('[data-row-disclosure]') && ['Enter', ' '].includes(e.key)) return;
        if (['Enter', ' '].includes(e.key)) { e.preventDefault(); e.stopPropagation(); choose(e); return; }
        if (e.key === 'ArrowRight' && hasVisibleChildren(r) && !isExpanded(r)
          || e.key === 'ArrowLeft' && hasVisibleChildren(r) && isExpanded(r)) {
          e.preventDefault(); e.stopPropagation(); active = r.key; setExpanded(r, e.key === 'ArrowRight');
          paint(); mounted.get(r.key)?.focus({ preventScroll: true }); return;
        }
        const next = e.key === 'ArrowDown' ? visible[i + 1] : e.key === 'ArrowUp' ? visible[i - 1]
          : e.key === 'Home' ? visible[0] : e.key === 'End' ? visible.at(-1) : e.key === 'ArrowLeft' ? r.parent
            : e.key === 'ArrowRight' ? visible.find(item => item.parent === r) : null;
        if (!next) return; e.preventDefault(); e.stopPropagation(); reveal(next.id, next.building); mounted.get(next.key)?.focus({ preventScroll: true });
      });
      mounted.set(r.key, row); host.append(row);
    }
    if (previous < visible.length - 1) spacer((visible.length - previous - 1) * height);
    if (!rows.length) { const p = document.createElement('p'); p.textContent = 'No pieces yet'; host.append(p); }
    if (focused && mounted.has(focused.key)) (focused.control ? mounted.get(focused.key).querySelector(`[data-${focused.control}]`) : mounted.get(focused.key)).focus({ preventScroll: true });
  }
  function reveal(id, building = id === selectedId() ? selectedBuilding() : null) {
    lastSelection = primaryRowKey();
    const row = rows.find(r => r.id === id && (!building || r.building === building)); if (!row) { paint(); return; }
    if (filtered && !filtered.matches.has(row.key) && !filtered.context.has(row.key)) { paint(); return; }
    for (let p = row.parent; p; p = p.parent) setExpanded(p, true);
    const visible = visibleRows(), i = visible.indexOf(row), key = row.key; active = key;
    if (i >= 0 && visible.length > 300) {
      if (i * height < host.scrollTop || (i + 1) * height > host.scrollTop + host.clientHeight) host.scrollTop = Math.max(0, i * height - height);
    }
    paint(); active = key; mounted.get(key)?.scrollIntoView({ block: 'nearest' });
  }
  function refresh() {
    rows = sceneRows(getPlan(),getHaState?.()); children = new Map();
    for (const r of rows) {
      if (r.parent) { const siblings = children.get(r.parent.key) || []; siblings.push(r); children.set(r.parent.key, siblings); }
      if (!expanded.has(r.key)) expanded.set(r.key, r.kind === 'building' || r.kind === 'group'
        || r.kind === 'level' && r.floorKey === floors?.current?.());
    }
    filtered = sceneSearch(rows, query, { modelName });
    updateSearchSummary();
    const selected = primaryRowKey();
    if (selected !== lastSelection) { lastSelection = selected; reveal(selectedId(), selectedBuilding()); }
    else paint();
  }
  function updateSearchSummary() {
    if (search.count) search.count.textContent = filtered
      ? (filtered.matches.size ? `${filtered.matches.size} of ${rows.filter(r => r.kind !== 'group').length}` : 'No matches') : '';
    if (search.selectAll) search.selectAll.hidden = !filtered || !rows.some(isSelectableMatch);
  }
  const isSelectableMatch = r => filtered.matches.has(r.key) && isSetMemberRow(r) && !hidden(r) && !locked(r);
  function matchingMembers() {
    return filtered ? rows.filter(isSelectableMatch) : [];
  }
  function searchText(text) {
    text = String(text ?? '');
    if (text !== query) searchExpanded.clear();
    query = text;
    if (search.input) search.input.value = query;
    filtered = sceneSearch(rows, query, { modelName });
    updateSearchSummary();
    host.scrollTop = 0; paint();
    const first = visibleRows().find(row => filtered?.matches.has(row.key));
    const node = first && mounted.get(first.key);
    if (node) {
      // Scroll the tree itself first, keeping preceding context wherever it fits.
      // Then reveal through the outer dock pane without taking input focus.
      const rect = node.getBoundingClientRect(), viewport = host.getBoundingClientRect();
      if (rect.bottom > viewport.bottom) host.scrollTop += rect.bottom - viewport.bottom;
      else if (rect.top < viewport.top) host.scrollTop += rect.top - viewport.top;
      node.scrollIntoView({ block: 'nearest' });
    }
  }
  search.input?.addEventListener('input', () => searchText(search.input.value), { signal });
  search.input?.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault(); event.stopPropagation();
      if (query) searchText('');
      else { search.input.blur(); focusScene?.(); }
    } else if (event.key === 'Enter') {
      event.preventDefault(); event.stopPropagation();
      const row = rows.find(r => filtered?.matches.has(r.key));
      if (row) { chooseRow(row, {}); reveal(row.id, row.building); frame?.(row); }
    } else if (event.key === 'ArrowDown') {
      event.preventDefault(); event.stopPropagation();
      const row = visibleRows()[0];
      if (row) { reveal(row.id, row.building); mounted.get(row.key)?.focus({ preventScroll: true }); }
    }
  }, { signal });
  search.selectAll?.addEventListener('click', event => {
    const members = matchingMembers(), refs = members.map(rowToRef);
    if (!refs.length) return;
    if (select) select(members[0], { mode: 'range', refs, event });
    else selection?.set(refs);
  }, { signal });
  host.addEventListener('scroll', paint, { signal });
  const off = visibility?.subscribe(() => { updateSearchSummary(); paint(); });
  const offSelection = selection?.subscribe?.(() => paint());
  refresh();
  return { refresh, reveal, search: searchText, query: () => query,
    dispose() { off?.(); offSelection?.(); life.abort(); host.replaceChildren(); } };
}
