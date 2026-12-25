import { DEFAULT_LOD_PERCENT, lodReduce, sameLodReduce, validateLodReduce } from '../model_parts.js';
import { node } from './properties.js';

export const LEVEL_NAMES = ['Full', 'Mid', 'Far'];
const METHODS = [['careful', 'Careful'], ['merge', 'Merge first'], ['crude', 'Crude']];

export function levelResult({ triangles, percent, goal, building }, original, reducer) {
  if (building) return 'Making this level…';
  goal ??= original == null ? null : Math.floor(original * percent / 100);
  if (triangles == null && goal == null) return 'Triangle count unavailable';
  const number = value => value == null ? '—' : Math.round(value).toLocaleString();
  const result = `${number(triangles)} triangles · goal ${number(goal)}`;
  if (percent === 100 || goal == null || !(triangles > goal * 1.1)) return result;
  const advice = {
    careful: 'try Merge first or Crude',
    merge: 'try Crude, or allow more drift',
    crude: reducer.drift < 10 ? 'try Merge first or allow more drift' : 'try Merge first',
  };
  return `${result} · over goal, ${advice[reducer.method]}`;
}

export function mountDetailLevels({ record, info, original, save, report, signal }) {
  const section = node('section', null, 'library-map');
  section.dataset.modelLevels = '';
  section.append(
    node('h3', 'Detail levels'),
    node('p', 'Percentages of the original triangles (1–100, Full ≥ Mid ≥ Far).', 'place-muted'),
    node('p', 'Careful keeps the shape and often cannot get heavy models light.', 'place-muted'),
    node('p', 'Merge first joins pieces of the same material, then reduces.', 'place-muted'),
    node('p', 'Crude gets models lightest and can damage detail close up.', 'place-muted'),
    node('p', 'Remove doubled faces can show the wrong side where two materials share a surface, so turn it off if a colour changes or flickers.', 'place-muted'),
  );

  const rows = LEVEL_NAMES.map((name, level) => {
    const row = node('fieldset', null, 'library-lod-row');
    row.append(node('legend', name));
    const control = (field, label, tag = 'input', properties = {}) => {
      const input = Object.assign(node(tag), properties);
      const wrap = node('label', label);
      input.dataset[field] = String(level);
      input.setAttribute('aria-label', `${name} ${field === 'lodPercent' ? 'detail percentage' : label}`);
      wrap.append(input);
      row.append(wrap);
      return input;
    };
    const percent = control('lodPercent', 'Detail (%)', 'input', { type: 'number', min: '1', max: '100', step: '1' });
    const drift = control('lodDrift', 'Drift (%)', 'input', { type: 'number', min: '0.1', max: '10', step: '0.1' });
    const method = control('lodMethod', 'Method', 'select');
    for (const [value, label] of METHODS) {
      const option = node('option', label);
      option.value = value;
      method.append(option);
    }
    const doubled = control('lodDoubled', 'Remove doubled faces', 'input', { type: 'checkbox' });
    const result = node('p', '', 'place-muted');
    result.dataset.lodResult = String(level);
    row.append(result);
    section.append(row);

    const syncDoubled = (value, checked) => {
      doubled.disabled = value === 'careful';
      doubled.checked = !doubled.disabled && checked;
      doubled.title = doubled.disabled ? 'Careful keeps the original faces.' : '';
    };
    const changeReducer = (field, value) => save(latest => {
      const next = LEVEL_NAMES.map((_, i) => lodReduce(latest, i));
      const before = next[level];
      next[level] = { ...before, [field]: value };
      const normalized = validateLodReduce(next);
      return sameLodReduce(normalized[level], before) ? null : { lod_reduce: normalized };
    });
    let methodSaves = 0, doubledSaves = 0;
    const syncRow = () => {
      const current = record(), reducer = lodReduce(current, level);
      if (document.activeElement !== percent) percent.value = String(current.lod_percent?.[level] ?? DEFAULT_LOD_PERCENT[level]);
      if (!methodSaves) method.value = reducer.method;
      if (document.activeElement !== drift) drift.value = String(reducer.drift);
      syncDoubled(method.value, doubledSaves ? doubled.checked : reducer.doubled);
      result.textContent = levelResult(info(current, level), original(current), reducer);
    };
    method.addEventListener('change', async () => {
      methodSaves++;
      syncDoubled(method.value, doubled.checked);
      try { await changeReducer('method', method.value); }
      finally { methodSaves--; if (!signal.aborted) syncRow(); }
    }, { signal });
    drift.addEventListener('change', () => {
      const value = Number(drift.value);
      if (!(value >= .1 && value <= 10)) {
        drift.value = String(lodReduce(record(), level).drift);
        report(new Error('Drift must be from 0.1 to 10 percent.'));
        return;
      }
      changeReducer('drift', value);
    }, { signal });
    doubled.addEventListener('change', async () => {
      doubledSaves++;
      try { await changeReducer('doubled', doubled.checked); }
      finally { doubledSaves--; if (!signal.aborted) syncRow(); }
    }, { signal });

    return { percent, sync: syncRow };
  });
  const sync = () => rows.forEach(row => row.sync());
  for (const { percent } of rows) percent.addEventListener('change', () => {
    const next = rows.map(row => Number(row.percent.value));
    if (next.some(value => !Number.isInteger(value) || value < 1 || value > 100)
        || !(next[0] >= next[1] && next[1] >= next[2])) {
      report(new Error('Detail levels must be whole percentages from 1 to 100, with Full ≥ Mid ≥ Far.'));
      percent.value = String(record().lod_percent?.[Number(percent.dataset.lodPercent)] ?? DEFAULT_LOD_PERCENT[Number(percent.dataset.lodPercent)]);
      sync();
      return;
    }
    save(latest => next.every((value, i) => value === (latest.lod_percent || DEFAULT_LOD_PERCENT)[i]) ? null : { lod_percent: next });
  }, { signal });
  sync();
  return { section, sync };
}
