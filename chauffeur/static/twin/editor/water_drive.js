import { linkEntityPicker } from './object_shelf.js';

const SWITCHES = ['switch', 'light', 'input_boolean', 'fan', 'binary_sensor', 'climate', 'water_heater'];
const SENSORS = ['sensor', 'number', 'input_number', 'fan', 'climate', 'water_heater', 'light', 'cover', 'valve'];
const numeric = value => {
  if (!String(value).trim() || !Number.isFinite(Number(value))) throw new Error('Use a finite number.');
  return Number(value);
};
const bounded = (value, max) => {
  value = numeric(value);
  if (value < 0 || value > max) throw new Error(`Choose a number from 0 to ${max}.`);
  return value;
};

function attributes(input, sensor) {
  const list = document.createElement('datalist');
  list.id = 'water-drive-attributes-' + (++attributeId);
  input.setAttribute('list', list.id); input.parentElement.append(list);
  if (!sensor) return;
  Promise.resolve().then(async () => {
    const response = await fetch((window.chfBase ?? '../') + 'api/ha/card/states');
    if (!response.ok) return;
    const rows = await response.json();
    if (rows.reachable === false) return;
    for (const [name, value] of Object.entries(rows.states?.[sensor]?.attributes || {})) {
      if ((typeof value === 'number' || typeof value === 'string' && value.trim()) && Number.isFinite(Number(value))) {
        const option = document.createElement('option'); option.value = name; list.append(option);
      }
    }
  }).catch(() => {});
}
let attributeId = 0;

// Both Properties surfaces use these field definitions and the same shape op.
export function waterDriveFields(piece, save, add) {
  const drive = piece.drive || {}, defaults = {strength:1, waves_max:1, caustics_max:1};
  const change = delta => {
    const next = {...defaults, ...drive, ...delta};
    for (const key of Object.keys(next)) if (next[key] == null || next[key] === '') delete next[key];
    return save({drive:next});
  };
  const field = (key, label, value, options = {}) => add('drive.' + key, label, value,
    value => change({[key]:value}), {group:'Water drive', ...options});
  const text = value => String(value).trim() || null;
  field('entity', 'Switch', drive.entity || '', {type:'text', parse:text, setup:input => linkEntityPicker(input, SWITCHES)});
  add('drive.sensor', 'Sensor', drive.sensor || '', async (sensor, shared = {}) => {
    if (!sensor) return change({sensor:null, sensor_attribute:null, sensor_min:null, sensor_max:null});
    const ask = async (key, title, detail, value) => {
      if (!(key in shared)) {
        const answer = await window.promptInput(title, detail, {value});
        if (answer == null) { const error = new Error('Sensor change cancelled.'); error.cancelled = true; throw error; }
        shared[key] = answer;
      }
      return shared[key];
    };
    let attribute = drive.sensor_attribute, min = drive.sensor_min, max = drive.sensor_max;
    if (!/^(sensor|number|input_number)\./.test(sensor) && !attribute) {
      attribute = text(await ask('attribute', 'Sensor attribute', 'Numeric attribute to read, such as current_temperature or percentage.', ''));
      if (!attribute) { const error = new Error('Sensor change cancelled.'); error.cancelled = true; throw error; }
    }
    if (!Number.isFinite(min) || !Number.isFinite(max)) {
      min = numeric(await ask('minimum', 'Sensor minimum', 'Value for the house Water look.', '0'));
      max = numeric(await ask('maximum', 'Sensor maximum', 'Value for full drive. A lower value inverts the range.', '100'));
    }
    if (min === max) throw new Error('Sensor min and max must differ.');
    return change({sensor, sensor_min:min, sensor_max:max, sensor_attribute:attribute || null});
  }, {group:'Water drive', type:'text', parse:value => String(value).trim(), asyncOperation:true,
    setup:input => linkEntityPicker(input, SENSORS)});
  if (drive.sensor) {
    field('sensor_attribute', 'Attribute', drive.sensor_attribute || '', {type:'text', parse:text,
      setup:input => attributes(input, drive.sensor)});
    for (const [key, label] of [['sensor_min', 'Sensor min'], ['sensor_max', 'Sensor max']]) {
      field(key, label, drive[key], {parse:value => {
        const next = numeric(value), other = drive[key === 'sensor_min' ? 'sensor_max' : 'sensor_min'];
        if (next === other) throw new Error('Sensor min and max must differ.');
        return next;
      }});
    }
  }
  field('strength', 'Level (%)', drive.strength ?? 1, {format:value => String(value * 100), parse:value => bounded(value, 100) / 100});
  field('waves_max', 'Waves at full', drive.waves_max ?? 1, {parse:value => bounded(value, 1)});
  field('caustics_max', 'Caustics at full', drive.caustics_max ?? 1, {parse:value => bounded(value, 1)});
  if (piece.drive != null) add('drive.clear', 'Clear water drive', false, () => save({drive:null}), {group:'Water drive', type:'action'});
}

export function drawWaterDrive(host, {getRecord, canEdit, queue, op, report, onSaved, shapeOperation}) {
  const group = document.createElement('details'), summary = document.createElement('summary');
  group.dataset.keepPlace = 'Water drive'; summary.textContent = 'Water drive'; group.append(summary); host.append(group);
  const definitions = () => {
    const rows = new Map(), record = getRecord();
    if (record) waterDriveFields(record.piece, change => shapeOperation(record, change),
      (key, label, value, operation, options) => rows.set(key, {key, label, value, operation, ...options}));
    return rows;
  };
  for (const f of definitions().values()) {
    const action = f.type === 'action', label = document.createElement('label');
    const input = document.createElement(action ? 'button' : 'input');
    input.type = action ? 'button' : f.type || 'number'; input.disabled = !canEdit();
    input.dataset.field = f.key;
    if (action) input.textContent = f.label;
    else {
      label.textContent = f.label; input.setAttribute('aria-label', f.label);
      input.step = 'any'; input.value = f.format ? f.format(f.value) : String(f.value ?? ''); label.append(input);
    }
    group.append(action ? input : label); f.setup?.(input);
    input.addEventListener(action ? 'click' : 'change', () => {
      if (!canEdit()) return;
      Promise.resolve(queue(async () => {
        if (!canEdit()) return;
        const current = definitions().get(f.key); if (!current) return;
        const value = action ? true : (current.parse || numeric)(input.value);
        const operation = await current.operation(value);
        if (canEdit()) await op(operation);
      })).catch(error => { if (!error.cancelled) report(error); }).finally(onSaved);
    });
  }
}
