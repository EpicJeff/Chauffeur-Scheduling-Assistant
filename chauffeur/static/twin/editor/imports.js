import * as THREE from 'three';
import { importedModels, modelRecord, rememberImport, forgetImport, loadModel, disposeObject } from '../twin_library.js';
import { modelBudget, suggestKind, schema } from '../objects.js';
import { request, report } from './api.js';
import { idle, frame } from '../model_lods.js';
import { uploadFiles, thumbnail, generateVersions, pendingLevels } from '../model_levels.js';
import { findPieces, exportPiece, safePieceFilename } from '../model_pieces.js';
import { pickPieces } from '../library_page/piece_grid.js';
import { onlineImportDetails } from '../online_models.js';
export { uploadFiles, generateVersions } from '../model_levels.js';

// This uses the piece card's native labels and controls. No browser dialogs.
function details(entry, suggested, picture, signal, versions, updates) {
  if (signal.aborted) return Promise.resolve(null);
  return new Promise(resolve => {
    const card = document.createElement('form'); card.className = 'object-import'; card.setAttribute('role', 'dialog'); card.setAttribute('aria-label', 'Import model');
    const heading = document.createElement('h3'); heading.textContent = 'Import model'; card.append(heading);
    const previews = document.createElement('div'); previews.className = 'object-import-versions'; card.append(previews);
    const preview = (name, src, triangles) => {
      const figure = document.createElement('figure'), image = document.createElement('img'), caption = document.createElement('figcaption');
      image.src = src; image.alt = name; caption.textContent = `${name}: ${Math.round(triangles).toLocaleString()} triangles`;
      figure.append(image, caption); previews.append(figure);
    };
    preview('Original', picture, entry.triangles);
    let warningNote = null;
    const progress = document.createElement('p'); progress.textContent = 'Making lighter versions…'; card.append(progress);
    updates.update = text => { if (card.isConnected) progress.textContent = text; };
    versions.then(rows => {
      if (!card.isConnected) return;
      rows.forEach(row => preview(row.name, row.picture, row.triangles));
      progress.textContent = rows.note || (rows.length === 2 ? 'Lighter versions ready.' : 'Model kept. Lighter versions could not be made this time.');
      if (rows.length === 2 && entry.heavy && warningNote) warningNote.textContent = 'Heavy original. The wall panel will use the lightest real version.';
    });
    const nameLabel = document.createElement('label'); nameLabel.textContent = 'Name';
    const name = document.createElement('input'); name.value = entry.name; name.required = true; name.maxLength = 100; nameLabel.append(name); card.append(nameLabel);
    const kindLabel = document.createElement('label'); kindLabel.textContent = `Kind (suggested: ${suggested})`;
    const kind = document.createElement('select');
    for (const value of Object.keys(schema().kinds)) { const option = document.createElement('option'); option.value = value; option.textContent = value; kind.append(option); }
    kind.value = suggested; kindLabel.append(kind); card.append(kindLabel);
    if (entry.warning) { warningNote = document.createElement('p'); warningNote.textContent = entry.warning; card.append(warningNote); }
    const done = value => { card.remove(); signal.removeEventListener('abort', abort); resolve(value); };
    const abort = () => done(null); signal.addEventListener('abort', abort, { once: true });
    const save = document.createElement('button'); save.type = 'submit'; save.textContent = 'Add to library'; card.append(save);
    const cancel = document.createElement('button'); cancel.type = 'button'; cancel.textContent = 'Cancel'; cancel.addEventListener('click', abort); card.append(cancel);
    card.addEventListener('submit', event => { event.preventDefault(); if (name.value.trim()) done({ name: name.value.trim(), kind: kind.value, thumbnail: picture }); });
    document.getElementById('editor-scene').parentElement.append(card); name.focus();
  });
}

export function mountImports({ houseOnly = false, canvas, kit, canEdit, signal, changed }) {
  const el = id => document.getElementById(id), picker = el('library-import-files');
  if (!picker) return;
  const status = el('library-status'), jobStatus = el('library-jobs'); let busy = false;
  const queue = [], jobs = new Map(), cancelled = new Set();
  let running = false, activeJob = null;
  const backgroundStatus = () => activeJob ? `Making lighter versions for ${activeJob.entry.name}…` : '';
  const showStatus = () => { if (!signal.aborted && activeJob) jobStatus.textContent = backgroundStatus(); };
  function cancel(id) {
    cancelled.add(id);
    const job = jobs.get(id); if (!job) return;
    job.controller.abort();
    const index = queue.indexOf(job);
    if (index !== -1) {
      queue.splice(index, 1); jobs.delete(id);
      if (job.source) disposeObject(job.source);
      job.resolve([]);
    }
  }
  signal.addEventListener('abort', () => { for (const id of jobs.keys()) cancel(id); }, { once: true });
  async function drain() {
    if (running) return;
    running = true;
    try {
      while (queue.length && !signal.aborted) {
        const job = queue.shift(), jobSignal = job.controller.signal;
        let rows = [];
        try {
          activeJob = job; showStatus();
          // Keep the dialog's paint opportunity, independently of accepting it.
          await frame(jobSignal); await frame(jobSignal);
          if (!canEdit()) continue;
          job.source ||= await loadModel(job.entry.id, kit, undefined, { editor: true, source: true });
          if (job.source && !jobSignal.aborted) rows = await generateVersions(job.entry, job.source, jobSignal,
            text => { job.update(text); showStatus(); }, async entry => {
              job.entry = entry;
              if (job.accepted && !jobSignal.aborted) await changed(entry);
            });
        } catch { /* Optional versions never prevent keeping the original. */ }
        finally {
          if (job.source) disposeObject(job.source);
          jobs.delete(job.entry.id); job.resolve(rows);
          activeJob = null; // The next queued job supplies its own status.
          if (!signal.aborted) {
            jobStatus.textContent = jobSignal.aborted
              ? `Lighter versions cancelled for ${job.entry.name}.`
              : rows.length === 2 ? `Lighter versions ready for ${job.entry.name}.`
                : `${job.entry.name}: ${rows.note || 'Lighter versions could not all be made this time.'}`;
            if (!busy && !jobSignal.aborted && rows.length !== 2) status.textContent = jobStatus.textContent;
          }
        }
      }
    } finally { running = false; }
  }
  function enqueue(entry, source = null, update = () => {}, accepted = true) {
    if (jobs.has(entry.id)) return jobs.get(entry.id);
    const job = { entry, source, update, accepted, controller: new AbortController() };
    job.promise = new Promise(resolve => { job.resolve = resolve; });
    jobs.set(entry.id, job); queue.push(job); drain(); return job;
  }
  // Old imports join the very same queue as new picks; only one job runs.
  (async () => {
    await idle(signal);
    for (const raw of await importedModels()) {
      if (!canEdit() || signal.aborted) break;
      const entry = await modelRecord(raw.id);
      if (entry.archived || !pendingLevels(entry).length) continue;
      if (!jobs.has(entry.id) && !cancelled.has(entry.id)) enqueue(entry);
    }
  })().catch(() => {});
  const listen = (node, event, action) => node?.addEventListener(event, action, { signal });
  if (!houseOnly) request('import-settings').then(settings => {
    if (signal.aborted) return;
    if (el('library-import-unpacked-limit')) el('library-import-unpacked-limit').value = settings.unpacked_limit_mb;
  }).catch(report);
  function blockReason() {
    if (!canEdit()) return 'Importing is paused while the editor is busy or showing an earlier version. Try again in a moment.';
    if (busy) return 'An import is already running.';
    return null;
  }
  async function add(files, options = {}) {
    if (typeof files !== 'function' && !files.length) return;
    const blocked = blockReason();
    if (blocked) {
      if (!signal.aborted && status) status.textContent = blocked;
      picker.value = '';
      if (options.online || options.onlineJob) throw new Error(blocked);
      return;
    }
    busy = true; let entry = null, accepted = false, model = null, job;
    const controller = new AbortController(), importSignal = controller.signal;
    const abortImport = () => controller.abort();
    signal.addEventListener('abort', abortImport, { once: true });
    if (signal.aborted) controller.abort();
    const online = options.online || options.onlineJob;
    const card = online ? onlineImportDetails(document.getElementById('editor-scene').parentElement, options, controller) : null;
    try {
      if (typeof files === 'function') {
        const result = await files({ signal: importSignal, progress: text => { card?.update(text); status.textContent = text; } });
        files = result.files; options.onlineJob = result.job;
      }
      if (importSignal.aborted) throw new DOMException('Import cancelled.', 'AbortError');
      const names = files.map(f => f.name.toLowerCase());
      if (names.some(n => n.endsWith('.skp'))) throw new Error('SketchUp .skp is not supported; export Collada or glTF from SketchUp.');
      const settings = houseOnly ? { limit_mb: Infinity } : await request('import-settings');
      if (files.reduce((n, file) => n + file.size, 0) > settings.limit_mb * 1024 * 1024) throw new Error(`Models may be at most ${settings.limit_mb} MB.`);
      status.textContent = 'Loading model…';
      entry = await uploadFiles(files, text => { status.textContent = text; card?.update(text); }, importSignal); rememberImport(entry);
      model = await loadModel(entry.id, kit, undefined, { editor: true, source: true });
      if (!model) throw new Error('Could not load this model. Check that its buffers and textures are included.');
      const pieces = findPieces(model);
      if (!online && pieces.length > 1) {
        const host = document.getElementById('editor-scene')?.parentElement || document.body;
        const picked = await pickPieces(host, pieces, { signal });
        if (picked === null || !canEdit()) {
          if (!signal.aborted) status.textContent = 'Import cancelled.';
          return;
        }
        if (picked !== 'whole') {
          if (!picked.length) {
            if (!signal.aborted) status.textContent = 'No pieces selected.';
            return;
          }
          const created = [];
          let failed = null;
          try {
            for (let i = 0; i < picked.length; i++) {
              if (signal.aborted || !canEdit()) break;
              const { piece, name, kind } = picked[i];
              let pieceEntry = null, pieceModel = null, pieceAccepted = false;
              try {
                status.textContent = `Exporting piece ${i + 1} of ${picked.length}: ${name}…`;
                const buffer = await exportPiece(piece.node);
                if (signal.aborted || !canEdit()) break;
                if (buffer.byteLength > settings.limit_mb * 1024 * 1024) {
                  throw new Error(`${name} is larger than ${settings.limit_mb} MB.`);
                }
                const pieceFile = new File([buffer], safePieceFilename(name, i), { type: 'model/gltf-binary' });
                pieceEntry = await uploadFiles([pieceFile], text => {
                  if (!signal.aborted) status.textContent = `Piece ${i + 1} of ${picked.length}: ${text}`;
                }, signal);
                rememberImport(pieceEntry);
                pieceModel = await loadModel(pieceEntry.id, kit, undefined, { editor: true, source: true });
                if (!pieceModel) throw new Error(`Could not load exported piece "${name}".`);
                const pieceBudget = modelBudget(pieceModel, { resizeTextures: false });
                const pieceSize = new THREE.Box3().setFromObject(pieceModel).getSize(new THREE.Vector3()).toArray();
                const piecePicture = thumbnail(pieceModel);
                const patched = await request('imports/' + pieceEntry.id, 'PATCH', {
                  name, kind, thumbnail: piecePicture, size: pieceSize, triangles: Math.round(pieceBudget.triangles),
                });
                rememberImport(patched);
                pieceAccepted = true;
                created.push(patched);
                disposeObject(pieceModel);
                pieceModel = null;
                await changed(patched, { added: true });
              } catch (error) {
                failed = { name, error };
                throw error;
              } finally {
                if (pieceModel) disposeObject(pieceModel);
                if (pieceEntry && !pieceAccepted) {
                  cancel(pieceEntry.id);
                  await request('imports/' + pieceEntry.id, 'DELETE').catch(report);
                  forgetImport(pieceEntry.id);
                }
              }
            }
          } catch (error) {
            if (!created.length) throw error;
          } finally {
            // Queue background LOD builds after piece uploads finish so derived uploads
            // never compete with piece uploads against the server's 2-upload cap.
            if (!signal.aborted) {
              for (const patched of created) enqueue(patched, null, () => {}, true);
            }
          }
          if (failed && created.length > 0) {
            const reason = failed.error?.message || String(failed.error);
            const message = `${created.length} of ${picked.length} pieces added; ${failed.name} failed: ${reason}`;
            if (!signal.aborted) status.textContent = message;
            if (!failed.error?.cancelled) report(new Error(message));
          } else if (created.length > 0 && !signal.aborted) {
            status.textContent = created.length === 1
              ? 'Model added. Drag its thumbnail onto a floor, the ground or a wall.'
              : `${created.length} models added. Drag their thumbnails onto a floor, the ground or a wall.`;
          }
          return;
        }
      }
      const budget = modelBudget(model, { resizeTextures: false }), size = new THREE.Box3().setFromObject(model).getSize(new THREE.Vector3());
      const picture = thumbnail(model);
      const updates = { update: () => {} };
      job = enqueue(entry, model, text => updates.update(text), false); model = null; // The queue owns disposal.
      let answer;
      if (card) {
        updates.update = text => card.update(text);
        card.loaded(size.toArray(), picture, budget.triangles);
        job.promise.then(rows => card.update(rows.note || (rows.length === 2 ? 'Lighter versions ready.' : 'Model kept. Lighter versions could not be made this time.')));
        answer = await card.promise;
      } else answer = await details({ ...entry, triangles: budget.triangles, heavy: budget.heavy, warning: entry.warning || budget.warning }, options.kind || suggestKind(size.toArray()), picture, signal, job.promise, updates);
      if (!answer || !canEdit()) { if (online) throw new DOMException('Import cancelled.', 'AbortError'); return; }
      const { fix, ...fields } = answer;
      job.entry = await request('imports/' + entry.id, 'PATCH', { ...fields, thumbnail: picture, size: size.toArray(), triangles: budget.triangles,
        ...(options.onlineJob ? { online_job: options.onlineJob } : {}) });
      rememberImport(job.entry); accepted = job.accepted = true;
      let fixError = null;
      if (fix) {
        try {
          // Optional level uploads may advance the revision while the card is
          // open. Re-read and retry a revision conflict without replacing them.
          for (let attempt = 0; ; attempt++) {
            const latest = await modelRecord(entry.id, { refresh: true });
            try {
              job.entry = await request('models/' + entry.id, 'PATCH', { revision: latest.revision || 0, fix }, '');
              break;
            } catch (error) { if (error.status !== 409 || attempt >= 2) throw error; }
          }
        } catch (error) {
          if (error.name === 'AbortError') throw error;
          fixError = new Error('Model added, but the size fix could not be saved. Set its height in the Library.');
        }
      }
      rememberImport(job.entry);
      await changed(job.entry, { added: true, ...(online ? { online: true, place: options.place } : {}) });
      // The accepted model must still reach placement when only its optional
      // size correction failed. Cancellation never carries an accepted entry.
      if (fixError) throw Object.assign(fixError, { acceptedEntry: job.entry });
      status.textContent = 'Model added. Drag its thumbnail onto a floor, the ground or a wall.';
      if (online) return job.entry;
    } catch (error) { status.textContent = error.message; if (online) throw error; report(error); }
    finally {
      card?.close(); signal.removeEventListener('abort', abortImport);
      if (online && options.onlineJob && !accepted) await request('models/online/jobs/' + encodeURIComponent(options.onlineJob), 'DELETE', undefined, '').catch(() => {});
      if (model) disposeObject(model);
      if (entry && !accepted) {
        cancel(entry.id);
        await request('imports/' + entry.id, 'DELETE').catch(report);
        forgetImport(entry.id);
      }
      busy = false; picker.value = ''; showStatus();
    }
  }
  listen(el('library-import'), 'click', () => {
    const blocked = blockReason();
    if (blocked) {
      if (!signal.aborted && status) status.textContent = blocked;
      return;
    }
    picker.click();
  });
  listen(picker, 'change', () => add([...picker.files]));
  listen(canvas, 'dragover', event => { if (event.dataTransfer?.types.includes('Files')) { event.preventDefault(); event.dataTransfer.dropEffect = 'copy'; } });
  listen(canvas, 'drop', event => { if (event.dataTransfer?.files.length) { event.preventDefault(); add([...event.dataTransfer.files]); } });
  listen(el('library-import-limit'), 'change', async () => {
    if (houseOnly || !canEdit()) return;
    try { await request('import-settings', 'PUT', { limit_mb: Number(el('library-import-limit').value) }); }
    catch (error) { report(error); }
  });
  listen(el('library-import-unpacked-limit'), 'change', async () => {
    if (houseOnly || !canEdit()) return;
    try { await request('import-settings', 'PUT', { unpacked_limit_mb: Number(el('library-import-unpacked-limit').value) }); }
    catch (error) { report(error); }
  });
  return { add, cancel, status: backgroundStatus };
}
