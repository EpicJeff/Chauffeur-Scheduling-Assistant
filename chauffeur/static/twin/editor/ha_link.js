import { svgIcon } from '../live/glance_icons.js';
import { climateThermostats, climateZone } from '../live/climate.js';
import { hostPoint } from '../twin_hosts.js';
import { inPolygon } from '../twin_ground.js';

const noHa = 'Home Assistant is not connected, so areas and devices are hidden.';
const goneArea = "This room's Home Assistant area is gone; pick another.";
const unavailable = () => ({ available: false, areas: [], floors: [], rooms: [], unlinked: [], devices: [] });

export function createHaLink({ api, onCommit, signal, getPlan, canEdit = () => true }) {
  let latest = null, pending = null, queued = null, placement = null;
  const blinking = new Set(), drawn = new WeakMap();
  const element = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const listen = (node, type, action) => node.addEventListener(type, () => {
    if (!signal?.aborted) Promise.resolve().then(action).catch(api.report);
  }, { signal });
  // `focus` names the control so a redraw can hand keyboard focus to its successor.
  const button = (text, action, focus, label) => {
    const node = element('button', text); node.type = 'button';
    if (focus) node.dataset.haFocus = focus;
    if (label) node.setAttribute('aria-label', label);
    listen(node, 'click', action);
    return node;
  };
  const yardRoom = room => room.yard || room.building === null;
  // House-only display (user, 2026-11-13): show a device with its controls or as separate
  // entities, and hide devices, entity items or single controls from the house view.
  const showAs = (deviceId, value) => onCommit({ op: 'set_ha_display', device: deviceId, show_as: value });
  const hide = (kind, item, hidden) => onCommit({ op: 'set_ha_display', kind, item, hidden });
  function hideButton(kind, item, hidden, label) {
    return button(hidden ? 'Show' : 'Hide', () => { if (canEdit()) return hide(kind, item, !hidden); },
      `${hidden ? 'show' : 'hide'}:${item}`, label);
  }
  function showAsField(deviceId, value) {
    const label = element('label', 'Show as'), select = element('select');
    for (const [v, text] of [['controls', 'Device with controls'], ['entities', 'Separate entities']]) {
      const option = element('option', text); option.value = v; select.append(option);
    }
    select.value = value; select.disabled = !canEdit(); select.setAttribute('aria-label', 'Show as');
    listen(select, 'change', () => { if (canEdit() && select.value !== value) return showAs(deviceId, select.value); });
    label.append(select); return label;
  }
  const commit = (room, value) => onCommit(yardRoom(room)
    ? { op: 'update_site_shape', list: 'yard_rooms', id: room.id, ha_area: value || null }
    : { op: 'set', building: room.building, id: room.id, field: 'ha_area', value });
  const byLevel = floors => [...floors || []].sort((a, b) =>
    (a.level ?? Infinity) - (b.level ?? Infinity) || String(a.name).localeCompare(String(b.name)));

  // Where a device is placed: the current plan decides (a save shows at once), else the link's answer.
  function placedIn(device, building) {
    const plan = getPlan?.();
    if (!plan) return !!device.placed && (!building || device.placed.building === building.id);
    return (plan.buildings || []).some(b => (!building || b.id === building.id)
      && (b.anchors?.some(a => a.device === device.device_id) || b.devices?.some(d => d.device === device.device_id)))
      || (!building && !!plan.site?.devices?.some(d => d.device === device.device_id));
  }
  const isPlaced = device => placedIn(device);
  // A device whose Home Assistant area no room links (the area was moved or never linked).
  const roomless = device => !latest?.rooms?.some(r => r.ha_area && r.ha_area === device.area_id && !r.gone);
  // The area id a room shows: its stored value, matched to an area by id or name.
  function chosen(room) {
    const row = latest?.rooms?.find(r => r.room === room.id && r.building === room.building);
    const value = room.ha_area ?? row?.ha_area ?? '';
    const areas = latest?.areas || [];
    const area = areas.find(a => a.area_id === value || a.name.toLowerCase() === String(value).toLowerCase());
    return { row, value, selected: area?.area_id ?? value, known: !!area };
  }

  // An unnamed spot says what it is for and where it sits: 'Light spot 1 on the ceiling'.
  function spotName(kind, index, host = {}) {
    const where = host.piece ? ' on a house piece' : host.ceiling ? ' on the ceiling' : host.floor ? ' on the floor' : host.fireplace ? ' on a fireplace' : host.wall ? ' on a wall' : host.opening ? ' by a door' : '';
    return `${String(kind || 'device').charAt(0).toUpperCase()}${String(kind || 'device').slice(1)} spot ${index + 1}${where}`;
  }

  // A lock or a contact sensor belongs on a door: the room's doors come first.
  async function pickSpot(room, device) {
    if (!canEdit()) return;
    placement?.cancel();
    if (room && yardRoom(room)) { placement?.arm(device, 'yard_room', room.id); return; }
    const anchors = room && placement?.anchors(room).filter(a => !a.device && a.kind === device.kind) || [];
    const doors = room && ['lock', 'sensor'].includes(device.kind) && placement?.doors?.(room) || [];
    const choice = await window.promptChoice('Pick a spot', `Where does ${device.name} belong?`, [
      ...doors.map(d => ({ value: `door:${d.id}`, label: d.label })),
      ...anchors.map((a, i) => ({ value: a.id, label: a.name || spotName(device.kind, i, a.host) })),
      { value: 'wall', label: 'On a wall' }, { value: 'ceiling', label: 'On the ceiling' },
    ]);
    if (signal?.aborted || !canEdit() || choice == null) return;
    const door = doors.find(d => `door:${d.id}` === choice);
    if (choice === 'wall' || choice === 'ceiling') placement?.arm(device, choice);
    else if (door) await onCommit({ op: 'place_device', device: device.device_id, building: door.building, host: door.host });
    else if (anchors.some(a => a.id === choice)) await onCommit({ op: 'place_device', device: device.device_id, anchor: choice });
  }

  async function blink(device) {
    if (!canEdit() || blinking.has(device.device_id)) return;
    blinking.add(device.device_id);
    try { await api.request('identify', 'POST', { device_id: device.device_id }, 'ha'); }
    // A signed-out tab has already said so (api.js marks the error shown): one notice, not two.
    catch (error) { if (!signal?.aborted && !error?.shown) window.showGlobalAlert('Could not blink that light.'); }
    finally { blinking.delete(device.device_id); }
  }

  // One device row, wherever it is listed. A mouse carries the row from anywhere on it;
  // a finger only from the grip, so a swipe over the words scrolls the card.
  function deviceRow(device, room, flag) {
    const row = element('div'); row.className = 'editor-material-line editor-device-row';
    const grip = element('span', '⠿'); grip.className = 'editor-device-grip';
    grip.setAttribute('aria-hidden', 'true'); grip.title = `Drag ${device.name} onto the house`;
    const words = element('div'), actions = element('div'); actions.className = 'editor-material-actions';
    const placed = isPlaced(device);
    words.append(element('p', device.name), element('span', device.kind), element('span', placed ? 'Placed' : 'Not placed yet'));
    if (flag) words.append(element('span', flag));
    if (device.hidden || device.device_hidden) { row.dataset.hidden = ''; words.append(element('span', 'Hidden in the house view')); }
    if (!device.parent_device_id && (device.controls?.length || device.show_as === 'entities')) words.append(showAsField(device.device_id, device.show_as || 'controls'));
    if (device.controls?.length) {
      const list = element('details'), summary = element('summary', `Controls (${device.controls.length})`);
      list.append(summary);
      for (const control of device.controls) {
        const line = element('div'); line.className = 'editor-device-control';
        line.append(element('span', `${control.name}${control.hidden ? ' (hidden)' : ''}`),
          hideButton('entities', control.entity_id, !!control.hidden, `${control.hidden ? 'Show' : 'Hide'} ${control.name}`));
        list.append(line);
      }
      words.append(list);
    }
    actions.append(button('Pick a spot', () => pickSpot(room, device), `spot:${device.device_id}`));
    if (device.kind === 'light') actions.append(button('Blink', () => blink(device), `blink:${device.device_id}`));
    if (!device.device_hidden) actions.append(device.parent_device_id
      ? hideButton('entities', device.entity_id, !!device.hidden, `${device.hidden ? 'Show' : 'Hide'} ${device.name}`)
      : hideButton('devices', device.device_id, !!device.hidden, `${device.hidden ? 'Show' : 'Hide'} ${device.name}`));
    if (placed) actions.append(button('Remove', () => {
      if (canEdit()) return onCommit({ op: 'unplace_device', device: device.device_id });
    }, `remove:${device.device_id}`));
    const yard = getPlan?.()?.site?.devices?.find(d => d.device === device.device_id);
    if (yard) {
      const label = element('label', 'Height above ground (ft)'), input = element('input');
      input.type = 'number'; input.min = '0'; input.max = '100'; input.step = 'any'; input.value = yard.offset || 0;
      input.setAttribute('aria-label', 'Height above ground (ft)');
      listen(input, 'change', () => {
        const offset = Number(input.value);
        if (!input.value.trim() || !Number.isFinite(offset) || offset < 0 || offset > 100) throw new Error('Choose a height above ground from 0 to 100 feet.');
        if (canEdit()) return onCommit({ op: 'place_device', device: device.device_id, host: yard.host, offset });
      });
      label.append(input); words.append(label);
    }
    row.addEventListener('pointerdown', event => {
      if (event.target?.closest?.('input, select, button, label, summary')) return;
      if (event.pointerType !== 'mouse' && !event.target?.closest?.('.editor-device-grip')) return;
      placement?.startDrag(event, device);
    }, { signal });
    row.append(grip);
    if (device.kind === 'camera') row.append(svgIcon('camera', 'currentColor'));
    row.append(words, actions);
    if (device.kind === 'climate') row.append(servesField(device, room));
    placement?.drawFixtures?.(actions, device);
    return row;
  }

  function thermostats() {
    const plan = getPlan?.() || {}, devices = latest?.devices || [];
    const markers = devices.map(device => {
      for (const building of plan.buildings || []) {
        const piece = [...(building.anchors || []), ...(building.devices || [])].find(p => p.device === device.device_id);
        if (!piece) continue;
        let host = piece.host || {};
        if (host.opening) {
          const opening = building.openings?.find(o => o.id === host.opening);
          if (opening) host = {wall: opening.wall || opening.host?.wall, at: opening.at ?? opening.host?.at, z: 3.5};
        }
        let room = building.rooms?.find(r => r.id === (host.floor || host.ceiling));
        const surface = room || building.walls?.find(w => w.id === host.wall);
        try {
          const point = hostPoint(building, host);
          room ||= building.rooms?.find(r => r.level === surface?.level && inPolygon(r.polygon || [], ...point.slice(0, 2)));
        } catch { /* a lost host still keeps its saved zone */ }
        if (!room && host.wall) room = building.rooms?.find(r => (r.joints || []).includes(surface?.joints?.[0]) && (r.joints || []).includes(surface?.joints?.[1]));
        return {...device, placed: true, building: building.id, level: room?.level || surface?.level, room: room?.id};
      }
      const yard = plan.site?.devices?.find(p => p.device === device.device_id);
      if (yard) return {...device, placed: true, building: null, level: null, room: yard.host?.yard_room, yard: true};
      return {...device, placed: false, ...device.auto};
    });
    return climateThermostats({devices, markers});
  }

  function servesField(device, room) {
    const section = element('div'); section.className = 'editor-climate-zone';
    const plan = getPlan?.() || {}, rows = thermostats();
    const thermostat = rows.find(t => t.entity === device.entity_id) || {entity: device.entity_id};
    let zone = climateZone(thermostat, rows, plan.climate_zones);
    const building = plan.buildings?.find(b => b.id === (thermostat.building || room?.building));
    const choices = choosable(building), own = thermostat.placed ? thermostat.room : null;
    if (zone.area) zone.rooms = choices.filter(c => c.room.ha_area === device.area_id).map(c => c.room.id);
    const label = element('label', 'Serves'), select = element('select'), list = element('fieldset');
    const names = {house: 'Whole house', floor: 'Whole floor', rooms: 'These rooms'};
    for (const [value, name] of Object.entries(names)) {
      const option = element('option', name + (zone.default && value === zone.scope ? ' (default)' : ''));
      option.value = value; select.append(option);
    }
    select.value = zone.scope; select.disabled = !canEdit(); select.setAttribute('aria-label', 'Serves');
    select.dataset.haFocus = `serves:${device.entity_id}`;
    const save = () => onCommit({op: 'set_climate_zone', entity: device.entity_id,
      scope: zone.scope, rooms: zone.rooms || [], except: zone.except || []});
    const drawRooms = () => {
      const key = zone.scope === 'rooms' ? 'rooms' : 'except';
      list.replaceChildren(element('legend', key === 'rooms' ? 'Rooms' : 'Except'));
      for (const choice of choices) {
        const line = element('label', choice.label), input = element('input'); input.type = 'checkbox';
        const locked = key === 'rooms' && choice.room.id === own;
        input.checked = locked || !!zone[key]?.includes(choice.room.id);
        input.disabled = locked || !canEdit();
        if (locked) input.dataset.fixtureLocked = '';
        input.dataset.haFocus = `${key}:${device.entity_id}:${choice.room.id}`;
        input.setAttribute('aria-label', choice.label);
        listen(input, 'change', async () => {
          if (!canEdit() || locked) return;
          const ids = new Set(zone[key] || []);
          input.checked ? ids.add(choice.room.id) : ids.delete(choice.room.id);
          zone[key] = [...ids]; await save();
        });
        line.append(input); list.append(line);
      }
    };
    listen(select, 'change', async () => {
      if (!canEdit()) return;
      zone = {...zone, scope: select.value, default: false}; drawRooms(); await save();
    });
    label.append(select); section.append(label, list); drawRooms();
    if (!zone.default) section.append(button('Use default', () => {
      if (canEdit()) return onCommit({op: 'set_climate_zone', entity: device.entity_id, scope: null});
    }, `default:${device.entity_id}`));
    return section;
  }

  function devicesSection(room, area, notes) {
    const section = element('section');
    section.append(element('h3', 'Devices'));
    const placed = yardRoom(room) ? getPlan?.()?.site?.devices || [] : [];
    const rows = (latest.devices || []).filter(device => (area && device.area_id === area)
      || placed.some(d => d.device === device.device_id && d.host?.yard_room === room.id));
    const shown = rows.filter(d => !d.hidden && !d.device_hidden), hidden = rows.filter(d => d.hidden || d.device_hidden);
    const headers = new Set();
    const groupHeader = device => {
      const header = element('div'); header.className = 'editor-material-line editor-device-group';
      const words = element('div'); words.append(element('p', device.parent_name || 'Device'), element('span', 'Separate entities'),
        showAsField(device.parent_device_id, 'entities'));
      header.append(words, hideButton('devices', device.parent_device_id, !!device.device_hidden, `${device.device_hidden ? 'Show' : 'Hide'} ${device.parent_name}`));
      return header;
    };
    for (const device of shown) {
      if (device.parent_device_id && !headers.has(device.parent_device_id)) { headers.add(device.parent_device_id); section.append(groupHeader(device)); }
      section.append(deviceRow(device, room));
    }
    if (hidden.length) {
      const fold = element('details'); fold.className = 'editor-hidden-devices';
      fold.append(element('summary', `Hidden (${hidden.length})`));
      for (const device of hidden) {
        if (device.device_hidden && !headers.has(device.parent_device_id)) { headers.add(device.parent_device_id); fold.append(groupHeader(device)); }
        fold.append(deviceRow(device, room));
      }
      section.append(fold);
    }
    for (const note of notes || []) section.append(element('p', note));
    return section;
  }

  // Placed devices on this building whose area no room links: the wall still draws them,
  // so the editor lists them where a person can move or remove them.
  function strays(building) {
    return (latest?.devices || []).filter(d => roomless(d) && placedIn(d, building));
  }
  function strayFlag(device) {
    const area = latest.areas?.find(a => a.area_id === device.area_id);
    return area ? `${area.name} has no room` : 'Not in a Home Assistant area';
  }

  function anchorSection(anchor) {
    const section = element('section');
    if (!latest?.available || !anchor.device) return section;
    const device = latest.devices?.find(d => d.device_id === anchor.device);
    section.className = 'editor-material-line';
    section.append(element('p', device?.name || anchor.device), button('Remove', () => {
      if (canEdit()) return onCommit({ op: 'unplace_device', device: anchor.device });
    }, 'remove'));
    if (device) placement?.drawFixtures?.(section, device);
    return section;
  }

  function refresh() {
    if (signal?.aborted) return Promise.resolve(latest);
    // A read asked for while one is out (a save landed meanwhile) follows it, so
    // the answer kept is never older than the last change.
    if (pending) return queued ||= pending.then(() => { queued = null; return refresh(); });
    pending = api.request('link', 'GET', undefined, 'ha').then(data => {
      if (!signal?.aborted) latest = data;
      return latest;
    }).catch(() => {
      // A dropped read keeps the last good answer; the server itself answers
      // available: false when Home Assistant is away.
      if (!signal?.aborted && !latest) latest = unavailable();
      return latest;
    }).finally(() => { pending = null; });
    return pending;
  }

  function roomSection(room) {
    const section = element('section');
    section.dataset.haRoom = `${room.building}|${room.id}`;
    if (!latest) return section;
    if (!latest.available) {
      section.append(element('p', noHa));
      // Saved entity settings remain editable even while the HA catalogue is away.
      for (const entity of Object.keys(getPlan?.()?.climate_zones || {})) {
        const device = latest.devices?.find(d => d.entity_id === entity) || {entity_id: entity, name: entity, kind: 'climate'};
        section.append(element('p', device.name), servesField(device, room));
      }
      return section;
    }
    const { row, value, selected, known } = chosen(room);
    const areas = latest.areas || [];
    const label = element('label', 'Home Assistant area'), select = element('select');
    select.setAttribute('aria-label', 'Home Assistant area');
    select.dataset.haFocus = 'area';
    const option = (value, name) => {
      const node = element('option', name); node.value = value; return node;
    };
    select.append(option('', 'No area'));
    // A gone area stays shown as the current choice; it cannot be picked again.
    if (selected && !known) { const gone = option(selected, String(selected)); gone.disabled = true; select.append(gone); }
    const grouped = new Set();
    for (const floor of byLevel(latest.floors)) {
      const members = areas.filter(a => a.floor_id === floor.floor_id);
      if (!members.length) continue;
      const group = element('optgroup'); group.label = floor.name;
      for (const area of members) {
        group.append(option(area.area_id, area.name)); grouped.add(area.area_id);
      }
      select.append(group);
    }
    for (const area of areas) if (!grouped.has(area.area_id)) select.append(option(area.area_id, area.name));
    select.value = selected;
    select.dataset.saved = selected;
    listen(select, 'change', async () => {
      const picked = select.value;
      try { await commit(room, picked); }
      catch (error) { select.value = select.dataset.saved; throw error; }
    });
    label.append(select); section.append(label);
    if (row?.gone) section.append(element('p', goneArea));
    if (!value && row?.suggested) {
      const id = typeof row.suggested === 'string' ? row.suggested : row.suggested.area_id;
      const area = areas.find(a => a.area_id === id) || row.suggested;
      if (area?.name) {
        const suggestion = element('div'); suggestion.className = 'editor-material-line';
        suggestion.append(element('p', `Suggested: ${area.name}`), button('Use', () => commit(room, id), 'use'));
        section.append(suggestion);
      }
    }
    if ((selected && !row?.gone && known) || yardRoom(room)) section.append(devicesSection(room, known ? selected : null, row?.notes));
    return section;
  }

  // Rooms a person can link: never a ghost the build only proposed. Each names
  // its floor, because two floors often hold rooms of the same name.
  function choosable(building) {
    const levels = building?.levels || [];
    return [...(building?.rooms || []).filter(r => r.state !== 'ghost').map(r => {
      const level = levels.find(l => l.id === r.level);
      return { room: { ...r, building: building.id }, label: level?.name ? `${r.name || 'Room'} · ${level.name}` : r.name || 'Room' };
    }), ...(getPlan?.()?.site?.yard_rooms || []).map(r => ({
      room: { ...r, building: null, yard: true }, label: `${r.name || 'Yard room'} · Yard`,
    }))];
  }

  function buildingSection(building) {
    const section = element('section');
    if (!latest?.available) return section;
    if (latest.unlinked?.length) {
      section.append(element('h3', 'Areas with no room'));
      const actions = element('div'); actions.className = 'editor-actions';
      for (const area of latest.unlinked) actions.append(button(area.name, async () => {
        const rooms = choosable(building);
        const id = await window.promptChoice('Choose a room', `Which room belongs to ${area.name}?`,
          rooms.map(({ room, label }) => ({ value: room.id, label })));
        if (signal?.aborted || id == null) return;
        const room = rooms.find(r => r.room.id === id)?.room;
        if (room) await commit(room, area.area_id);
      }, `unlinked:${area.area_id}`));
      section.append(actions);
    }
    const placed = strays(building);
    if (placed.length) {
      section.append(element('h3', 'Placed devices with no room'));
      for (const device of placed) section.append(deviceRow(device, null, strayFlag(device)));
    }
    return section;
  }

  // What a card's section shows, kept small: it redraws only when this changes.
  function key({ kind, piece, building }) {
    if (!latest) return 'none';
    const plan = getPlan?.();
    const base = [kind, building?.id, piece?.id, latest.available, canEdit(), !!placement, plan?.light_fixtures, plan?.light_fixtures_meta, plan?.camera_views,
      plan?.climate_zones, thermostats().map(t => [t.entity, t.placed, t.building, t.level, t.room]),
      (plan?.buildings || []).map(b => [b.id, choosable(b).map(c => [c.room.id, c.room.level, c.label])])];
    if (!latest.available) return JSON.stringify(base);
    if (kind === 'anchor') {
      const device = latest.devices?.find(d => d.device_id === piece.device);
      return JSON.stringify([...base, piece.device || null, device?.name || null]);
    }
    if (kind === 'room' || kind === 'yard_rooms') {
      const { row, selected } = chosen({ ...piece, room: piece.id, building: building?.id ?? null });
      const devices = (latest.devices || []).filter(d => d.area_id === selected)
        .map(d => [d.device_id, d.name, d.kind, isPlaced(d)]);
      const yardDevices = kind === 'yard_rooms' ? getPlan?.()?.site?.devices?.filter(d => d.host?.yard_room === piece.id) : null;
      return JSON.stringify([...base, piece.ha_area, row, latest.areas, latest.floors, devices, yardDevices]);
    }
    return JSON.stringify([...base, latest.unlinked, choosable(building).map(({ room, label }) => [room.id, label]),
      strays(building).map(d => [d.device_id, d.name, d.kind, strayFlag(d)])]);
  }

  // Draw a card's Home Assistant section into `host`. A person's focus is kept:
  // the area pick-list they are in stays in place (an open list never shuts
  // under them), and any other control they were on hands focus to its successor.
  function draw(host, record) {
    const next = key(record);
    if (drawn.get(host) === next) return false;
    drawn.set(host, next);
    const fresh = record.kind === 'room' || record.kind === 'yard_rooms'
      ? roomSection({ ...record.piece, room: record.piece.id, building: record.building?.id ?? null })
      : record.kind === 'anchor' ? anchorSection(record.piece) : buildingSection(record.building);
    const focused = document.activeElement, old = host.firstElementChild;
    const inside = focused && focused !== host && host.contains(focused) ? focused : null;
    const kept = inside?.localName === 'select' && inside.dataset.haFocus === 'area' && old?.dataset?.haRoom
      && old.dataset.haRoom === fresh.dataset?.haRoom ? inside.closest('label') : null;
    const freshLabel = kept && fresh.querySelector('label');
    if (kept && freshLabel) {
      for (const child of [...old.children]) if (child !== kept) child.remove();
      const saved = freshLabel.querySelector('select')?.dataset.saved;
      if (saved !== undefined) inside.dataset.saved = saved;
      old.append(...[...fresh.children].filter(child => child !== freshLabel));
    } else {
      host.replaceChildren(fresh);
      const name = inside?.dataset?.haFocus;
      if (name) [...host.querySelectorAll('input, select, button')].find(n => n.dataset.haFocus === name)?.focus();
    }
    host.querySelectorAll('input, select, button').forEach(node => { node.disabled = node.dataset.fixtureLocked !== undefined || !canEdit() && node.dataset.fixtureBrowse === undefined; });
    return true;
  }

  return { refresh, roomSection, buildingSection, anchorSection, draw, state: () => latest,
    cancelPlacement() { placement?.cancel(); },
    setPlacement(value) { placement = value; } };
}
