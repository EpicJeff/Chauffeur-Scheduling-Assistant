import { base } from './twin_library.js';
import { onlineKind, sizeCheck, CHIPS } from './online_kind.js';
import { schema } from './objects.js';
import { node, button } from './library_page/properties.js';

const ROOT = 'api/house/models/', SOURCES = ['sketchfab', 'polyhaven'];
const label = source => source === 'sketchfab' ? 'Sketchfab' : 'Poly Haven';
const abortError = () => new DOMException('Import cancelled.', 'AbortError');
const check = signal => { if (signal?.aborted) throw abortError(); };
const megabytes = bytes => (bytes / (1024 * 1024)).toFixed(1);
async function response(path, { signal, method = 'GET', body } = {}) {
  const result = await fetch(base() + ROOT + path, { signal, method,
    ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
  if (!result.ok) {
    const data = await result.json().catch(() => ({}));
    throw Object.assign(new Error(result.status === 503 ? 'Online model libraries are not reachable.'
      : data.message || data.detail || 'The online library could not answer. Try again.'), { status: result.status });
  }
  return result;
}
const api = async (path, options) => (await response(path, options)).json();
function wait(signal) {
  return new Promise((resolve, reject) => {
    check(signal);
    const abort = () => { clearTimeout(timer); reject(abortError()); };
    const timer = setTimeout(() => { signal?.removeEventListener('abort', abort); resolve(); }, 500);
    signal?.addEventListener('abort', abort, { once: true });
  });
}

export async function addOnline(row, { query = '', chip = null, signal, progress = () => {} } = {}) {
  let id, completed = false;
  // Do not attach the signal to POST: if cancellation races its answer we still
  // need the returned id to cancel the server worker and clean staging.
  try {
    check(signal); progress('Waiting to download…');
    ({ job: id } = await api(`sources/${encodeURIComponent(row.source)}/${encodeURIComponent(row.source_id)}/download`,
      { method: 'POST', body: { query, chip } }));
    check(signal);
    const path = 'online/jobs/' + encodeURIComponent(id);
    for (;;) {
      const job = await api(path, { signal }); check(signal);
      progress(job.total ? `Downloading ${megabytes(job.received || 0)} / ${megabytes(job.total)} MB`
        : job.received ? `Downloading ${megabytes(job.received)} MB` : job.message || 'Waiting to download…');
      if (job.state === 'failed') throw new Error(job.message || 'The download failed. Try again.');
      if (job.state === 'done') {
        const files = [];
        for (const file of job.files || []) {
          const result = await response(path + '/files/' + file.name.split('/').map(encodeURIComponent).join('/'), { signal });
          files.push(new File([await result.blob()], file.name));
        }
        check(signal); completed = true;
        return { files, job: id, row };
      }
      await wait(signal);
    }
  } finally {
    if (id && !completed) await api('online/jobs/' + encodeURIComponent(id), { method: 'DELETE' }).catch(() => {});
  }
}

export function onlineImportOptions(row, { query = '', chip = null } = {}) {
  const found = { query, chip, name: row.name, tags: row.tags, categories: row.categories };
  const { kind, from } = onlineKind(found);
  return { name: row.name, kind, kindReason: from, found, online: true };
}
export function refineOnlineKind(found, size, chosen, kind) {
  return chosen ? { kind, from: null } : onlineKind({ ...found, size });
}
export const chosenSizeFix = (height, scale) => ({ turn: 0, height_m: height * scale });

// The same early, editable card is used by both existing import pipelines.
// Only confirmation waits for geometry; the fields and Cancel never do.
export function onlineImportDetails(host, options, controller) {
  const { signal } = controller;
  const element = node('form', null, 'object-import'); element.dataset.onlineImport = ''; element.setAttribute('role', 'dialog'); element.setAttribute('aria-label', 'Import model');
  const nameLabel = node('label', 'Name'), name = node('input'); name.value = (options.name || '').slice(0, 100); name.required = true; name.maxLength = 100;
  nameLabel.append(name);
  const kindLabel = node('label'), reason = node('span'), kind = node('select');
  const kinds = Object.keys(schema()?.kinds || {});
  for (const value of kinds.length ? kinds : ['furniture', 'decor', 'plant', 'door', 'window', 'car', 'lamp', 'mower', 'mower_dock', 'other']) {
    const option = node('option', value); option.value = value; kind.append(option);
  }
  kind.value = options.kind || 'furniture'; kindLabel.append(reason, kind);
  const progress = node('p', 'Waiting to download…'); progress.setAttribute('aria-live', 'polite');
  const sizes = node('div'), previews = node('div', null, 'object-import-versions');
  let chosen = false, size = null, fix = null, ready = false, settled = false, resolve;
  const promise = new Promise(done => { resolve = done; });
  function close(value = null) {
    if (settled) return;
    settled = true; element.remove(); signal.removeEventListener('abort', abort); resolve(value);
  }
  const abort = () => close();
  signal.addEventListener('abort', abort, { once: true });
  function paintSize() {
    fix = null; sizes.replaceChildren();
    const problem = sizeCheck(kind.value, size); if (!problem) return;
    const inches = Math.round(problem.height / .0254);
    sizes.append(node('p', `Height: ${Math.floor(inches / 12)} ft ${inches % 12} in. Check the model's units.`));
    for (const correction of problem.fixes) {
      const control = button(correction.label, 'size-fix', () => {
        fix = chosenSizeFix(problem.height, correction.scale);
        sizes.replaceChildren(node('p', `${correction.label} selected.`));
      }, signal);
      control.dataset.sizeFix = ''; sizes.append(control);
    }
  }
  const showReason = from => { reason.textContent = from ? `Kind (from ${from}: ${kind.value})` : 'Kind'; };
  showReason(options.kindReason);
  kind.addEventListener('change', () => { chosen = true; showReason(null); paintSize(); }, { signal });
  const save = node('button', 'Add to library'); save.type = 'submit'; save.disabled = true;
  const cancel = button('Cancel', 'cancel-online-import', () => controller.abort(), signal);
  element.append(node('h3', 'Import model'), previews, nameLabel, kindLabel, sizes, progress, save, cancel);
  element.addEventListener('submit', event => {
    event.preventDefault();
    if (ready && !signal.aborted && name.value.trim()) close({ name: name.value.trim(), kind: kind.value, ...(fix ? { fix } : {}) });
  }, { signal });
  host.append(element); name.focus();
  return { element, promise, close,
    update(text) { if (!settled) progress.textContent = text; },
    loaded(value, picture = null, triangles = null) {
      if (settled) return;
      size = value;
      const refined = options.found ? refineOnlineKind(options.found, size, chosen, kind.value)
        : { kind: kind.value, from: chosen ? null : options.kindReason };
      kind.value = refined.kind; showReason(refined.from); paintSize();
      if (picture) { const image = node('img'); image.src = picture; image.alt = 'Original model'; previews.append(image); }
      if (triangles != null) previews.append(node('p', `${Math.round(triangles).toLocaleString()} triangles`));
      ready = true; save.disabled = false; progress.textContent = 'Model ready. Making lighter versions…';
    },
  };
}

function link(text, url) {
  const anchor = node('a', text);
  // Upstream strings remain text, and unsafe link schemes are never activated.
  if (/^https:\/\//i.test(url || '')) anchor.href = url;
  anchor.target = '_blank'; anchor.rel = 'noopener noreferrer'; return anchor;
}
export function sourceLine(source) {
  const line = node('small', null, 'place-muted');
  line.append(link(`From ${label(source.site)}, by ${source.author || 'Unknown author'}`, source.page));
  if (source.licence?.label) line.append(', ', link(source.licence.label, source.licence.url));
  return line;
}

export function mountOnlineModels(host, { onAdd, onDragStart, signal }) {
  let source = 'both', chip = null, turn = 0, timer, searched = false;
  let cursors = {}, rows = [];
  const jobs = new Map();
  const existingToken = host.querySelector('[name="sketchfab_api_token"]');
  host.replaceChildren(); host.dataset.onlineModels = '';
  const switcher = node('div', null, 'editor-actions'); switcher.setAttribute('role', 'group'); switcher.setAttribute('aria-label', 'Model source');
  for (const value of ['both', ...SOURCES]) {
    const control = button(value === 'both' ? 'Both' : label(value), 'online-source', () => search({ source: value }), signal);
    control.dataset.onlineSource = value; switcher.append(control);
  }
  const input = node('input'); input.type = 'search'; input.placeholder = 'Search online models'; input.setAttribute('aria-label', 'Search online models');
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => search(), 300); }, { signal });
  const chips = node('div', null, 'editor-actions');
  for (const name of Object.keys(CHIPS)) {
    const control = button(name, 'online-chip', () => search({ chip: chip === name ? null : name, query: '' }), signal);
    control.dataset.onlineChip = name; chips.append(control);
  }
  const tokenRow = node('div'); tokenRow.id = 'online-model-token';
  const tokenLabel = node('label', 'Sketchfab API token'), token = existingToken || node('input'); token.value = ''; token.type = 'password'; token.name = 'sketchfab_api_token'; token.autocomplete = 'new-password'; tokenLabel.append(token);
  const tokenStatus = node('output', null, 'place-muted'); tokenStatus.setAttribute('aria-live', 'polite');
  async function saveToken(clear) {
    if (!clear && !token.value.trim()) { tokenStatus.textContent = 'Paste a token first.'; return; }
    try {
      const pending = clear ? '' : token.value; token.value = '';
      const result = await api('sources/sketchfab/token', { method: 'PUT', body: { token: pending }, signal });
      tokenStatus.textContent = result.set ? 'Token saved' : 'No token saved';
    } catch (error) { if (!signal.aborted) tokenStatus.textContent = error.message; }
  }
  const save = button('Save', 'save-token', () => saveToken(false), signal); save.dataset.onlineAction = 'save-token';
  tokenRow.append(tokenLabel, save, button('Clear', 'clear-token', () => saveToken(true), signal),
    link('Get your Sketchfab token', 'https://sketchfab.com/settings/password'), tokenStatus);
  api('sources/sketchfab/token', { signal }).then(result => {
    if (!signal.aborted) tokenStatus.textContent = result.set ? 'Token saved' : 'No token saved';
  }).catch(error => { if (!signal.aborted) tokenStatus.textContent = error.message; });
  const status = node('output', null, 'place-muted'); status.setAttribute('aria-live', 'polite');
  const grid = node('div', null, 'library-grid library-browse-grid');
  const moreButton = button('More', 'online-more', () => more(), signal); moreButton.hidden = true;
  host.append(switcher, input, chips, tokenRow, status, grid, moreButton);
  signal.addEventListener('abort', () => { clearTimeout(timer); turn++; }, { once: true });
  async function run(row, extra = {}) {
    const key = `${row.source}:${row.source_id}`;
    if (jobs.get(key)?.busy) return;
    const job = { busy: true, text: 'Starting…' }; jobs.set(key, job);
    const context = { query: input.value.trim(), chip, signal, ...extra };
    draw();
    try {
      await onAdd(row, context); job.text = 'Import finished.';
    } catch (error) {
      job.text = error.name === 'AbortError' ? 'Import cancelled.' : error.message;
      if (row.source === 'sketchfab' && /token/i.test(job.text)) token.focus();
    } finally {
      job.busy = false;
      // Search and paging can replace this card while its import runs.
      if (!signal.aborted) draw();
    }
  }
  function draw() {
    grid.replaceChildren();
    for (const row of rows) {
      const key = `${row.source}:${row.source_id}`, card = node('div', null, 'library-browse-card'); card.dataset.onlineResult = key;
      card.style.touchAction = 'none';
      const image = node('img'); image.alt = ''; image.width = 112; image.height = 96; image.loading = 'lazy'; image.draggable = false;
      const url = base() + row.thumbnail; image.src = window.chfAuthUrl ? window.chfAuthUrl(url) : url;
      const credit = node('small', `${label(row.source)}, by ${row.author || 'Unknown author'}${row.licence?.label ? ` · ${row.licence.label}` : ''}`);
      const triangles = node('small', row.triangles == null ? 'Triangle count unavailable' : `${Number(row.triangles).toLocaleString()} triangles`);
      const progress = node('output', jobs.get(key)?.text || '', 'place-muted');
      const add = button('Add', 'online-add', () => run(row), signal);
      add.disabled = !!jobs.get(key)?.busy;
      if (onDragStart) card.addEventListener('pointerdown', event => {
        if (event.button !== 0 || event.target.closest('button') || jobs.get(key)?.busy) return;
        onDragStart(event, row, place => run(row, { place }));
      }, { signal });
      card.append(image, node('span', row.name), credit, triangles);
      if (row.triangles > 300000) card.append(node('small', 'Heavy', 'place-muted'));
      card.append(add, progress); grid.append(card);
    }
  }
  async function page(append) {
    clearTimeout(timer); const mine = ++turn;
    status.textContent = 'Searching online models…'; moreButton.disabled = true;
    const active = (source === 'both' ? SOURCES : [source]).filter(value => !append || cursors[value]);
    try {
      const answers = await Promise.allSettled(active.map(async value => {
        const params = new URLSearchParams({ q: input.value.trim(), ...(chip ? { chip } : {}), ...(append ? { cursor: cursors[value] } : {}) });
        return api(`sources/${value}?${params}`, { signal });
      }));
      if (signal.aborted || mine !== turn) return;
      const failed = active.filter((value, i) => answers[i].status === 'rejected');
      for (const value of failed) cursors[value] = null;
      if (active.length && failed.length === active.length) throw answers[0].reason;
      const pages = answers.filter(answer => answer.status === 'fulfilled').map(answer => answer.value);
      const combined = [];
      for (let i = 0; i < Math.max(0, ...pages.map(p => p.results.length)); i++)
        pages.forEach(p => { if (p.results[i]) combined.push(p.results[i]); });
      rows = append ? rows.concat(combined) : combined;
      cursors = Object.fromEntries(active.map((value, i) => [value, answers[i].status === 'fulfilled' ? answers[i].value.cursor : null]));
      searched = true; draw(); status.textContent = rows.length ? `${rows.length} models` : 'No online models match. Try another search.';
      if (failed.length) status.textContent += ' ' + failed.map(value => `${label(value)} is not reachable right now.`).join(' ');
      moreButton.hidden = !Object.values(cursors).some(Boolean);
    } catch (error) {
      if (!signal.aborted && mine === turn) { if (!append) rows = []; draw(); moreButton.hidden = true; status.textContent = error.message; }
    } finally { if (mine === turn) moreButton.disabled = false; }
  }
  function search(options = {}) {
    if (options.source) source = options.source;
    if ('query' in options) input.value = options.query;
    if ('chip' in options) chip = options.chip;
    switcher.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.onlineSource === source)));
    chips.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.onlineChip === chip)));
    return page(false);
  }
  const more = () => page(true);
  return { search, more, show: () => searched ? Promise.resolve() : search() };
}
