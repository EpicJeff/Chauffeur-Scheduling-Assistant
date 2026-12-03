import { thumbnail } from '../model_levels.js';
import { suggestKind, schema } from '../objects.js';
import { pieceWorldSize, wrapPieceForWorld } from '../model_pieces.js';

export const MAX_PIECE_ROWS = 200;

const KIND_LABELS = {
  furniture: 'Furniture',
  decor: 'Decor',
  plant: 'Plant',
  door: 'Door',
  window: 'Window',
  car: 'Car',
  lamp: 'Lamp',
  other: 'Other',
};

const DEFAULT_KINDS = Object.keys(KIND_LABELS);

function kindOptions() {
  const fromSchema = schema()?.kinds ? Object.keys(schema().kinds) : null;
  const keys = fromSchema?.length ? fromSchema : DEFAULT_KINDS;
  return keys.map(value => [value, KIND_LABELS[value] || (value[0].toUpperCase() + value.slice(1))]);
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null && text !== '') node.textContent = text;
  if (className) node.className = className;
  return node;
}

/**
 * Present a grid of pieces from a multi-object file so the person can pick
 * which pieces to import as separate models, keep the file as one model, or cancel.
 *
 * Returns:
 *   - Array<{ piece, name, kind }> when "Import selected" is chosen
 *   - 'whole' when "Keep as one model" is chosen
 *   - null on Cancel, Escape, or AbortSignal abort
 */
export function pickPieces(host, pieces, { signal, title, allowWhole = true, renderThumbnail = thumbnail } = {}) {
  if (signal?.aborted) return Promise.resolve(null);
  const all = Array.from(pieces || []);
  const shown = all.slice(0, MAX_PIECE_ROWS);
  const hiddenCount = Math.max(0, all.length - shown.length);
  const kinds = kindOptions();
  const kindSet = new Set(kinds.map(([v]) => v));

  return new Promise(resolve => {
    let settled = false;
    let observer = null;
    let thumbRaf = null;
    const thumbQueue = [];

    const backdrop = el('div', null, 'piece-grid-backdrop');
    backdrop.dataset.pieceGridBackdrop = '';

    const dialog = el('form', null, 'piece-grid-dialog');
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    dialog.setAttribute('aria-label', title || 'Choose pieces to import');
    dialog.dataset.pieceGrid = '';

    // Shrink-0 header (sibling: .houses-panel .place-header).
    const header = el('header', null, 'piece-grid-header');
    const headingWrap = el('div');
    headingWrap.append(
      el('h3', title || `Import pieces (${all.length})`),
      el('p', 'Choose which pieces to import as separate models. Uncheck any you do not need.', 'place-muted'),
    );
    if (hiddenCount > 0) {
      const overflow = el(
        'p',
        `Showing the first ${shown.length} of ${all.length} pieces (${hiddenCount} not shown).`,
        'place-muted piece-grid-overflow',
      );
      overflow.dataset.pieceGridOverflow = String(hiddenCount);
      headingWrap.append(overflow);
    }

    const selectBar = el('div', null, 'editor-actions piece-grid-select');
    const selectAllBtn = el('button', 'Select all');
    selectAllBtn.type = 'button';
    selectAllBtn.dataset.action = 'select-all';
    const selectNoneBtn = el('button', 'Select none');
    selectNoneBtn.type = 'button';
    selectNoneBtn.dataset.action = 'select-none';
    const countOut = el('output', '', 'place-muted');
    countOut.dataset.pieceGridCount = '';
    selectBar.append(selectAllBtn, selectNoneBtn, countOut);
    header.append(headingWrap, selectBar);

    // Scrolling body (sibling: .houses-panel .place-scroll).
    const body = el('div', null, 'piece-grid-body');
    const rows = [];

    const updateCount = () => {
      const checked = rows.filter(r => r.checkbox.checked).length;
      countOut.textContent = `${checked} of ${rows.length} selected`;
    };

    const scheduleThumb = item => {
      if (item.rendered || item.queued || settled) return;
      item.queued = true;
      thumbQueue.push(item);
      if (thumbRaf !== null) return;
      const runNext = () => {
        thumbRaf = null;
        if (settled || !thumbQueue.length) return;
        const next = thumbQueue.shift();
        if (!next.rendered) {
          next.rendered = true;
          try {
            const previewObj = wrapPieceForWorld(next.piece.node);
            const src = renderThumbnail(previewObj);
            if (typeof src === 'string' && src) next.img.src = src;
          } catch { /* Headless or canvas-less environments keep the neutral tile. */ }
        }
        if (thumbQueue.length && !settled) {
          thumbRaf = typeof requestAnimationFrame === 'function'
            ? requestAnimationFrame(runNext)
            : setTimeout(runNext, 0);
        }
      };
      thumbRaf = typeof requestAnimationFrame === 'function'
        ? requestAnimationFrame(runNext)
        : setTimeout(runNext, 0);
    };

    if (typeof IntersectionObserver === 'function') {
      observer = new IntersectionObserver(entries => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const idx = Number(entry.target.dataset.pieceRow);
          const item = rows[idx];
          if (item) {
            observer.unobserve(entry.target);
            scheduleThumb(item);
          }
        }
      }, { root: body, rootMargin: '120px' });
    }

    for (let i = 0; i < shown.length; i++) {
      const piece = shown[i];
      const row = el('div', null, 'piece-grid-row');
      row.dataset.pieceRow = String(i);

      const checkbox = el('input');
      checkbox.type = 'checkbox';
      checkbox.checked = true;
      checkbox.dataset.pieceCheck = String(i);
      checkbox.setAttribute('aria-label', `Include ${piece.name}`);
      checkbox.addEventListener('change', updateCount);

      const img = el('img', null, 'piece-grid-thumb');
      img.alt = '';
      img.width = 96;
      img.height = 76;

      const nameInput = el('input');
      nameInput.type = 'text';
      nameInput.value = piece.name;
      nameInput.maxLength = 100;
      nameInput.dataset.pieceName = String(i);
      nameInput.setAttribute('aria-label', `Piece ${i + 1} name`);

      const kindSelect = el('select');
      kindSelect.dataset.pieceKind = String(i);
      kindSelect.setAttribute('aria-label', `Piece ${i + 1} kind`);
      for (const [value, label] of kinds) {
        const opt = el('option', label);
        opt.value = value;
        kindSelect.append(opt);
      }
      const suggested = suggestKind(pieceWorldSize(piece.node));
      kindSelect.value = kindSet.has(suggested) ? suggested : (kinds[0]?.[0] || 'furniture');

      const tris = el('span', `${Math.round(piece.triangles || 0).toLocaleString()} tris`, 'place-muted piece-grid-tris');
      tris.dataset.pieceTriangles = String(i);

      row.append(checkbox, img, nameInput, kindSelect, tris);
      body.append(row);

      const item = { piece, row, checkbox, img, nameInput, kindSelect, rendered: false, queued: false };
      rows.push(item);
      if (observer) observer.observe(row);
    }
    updateCount();

    // Shrink-0 footer (sibling: .houses-panel .place-footer).
    const footer = el('footer', null, 'piece-grid-footer');
    const actions = el('div', null, 'editor-actions');
    const importBtn = el('button', 'Import selected', 'place-primary');
    importBtn.type = 'submit';
    importBtn.dataset.action = 'import-selected';
    actions.append(importBtn);

    let wholeBtn = null;
    if (allowWhole !== false) {
      wholeBtn = el('button', 'Keep as one model');
      wholeBtn.type = 'button';
      wholeBtn.dataset.action = 'keep-whole';
      actions.append(wholeBtn);
    }

    const cancelBtn = el('button', 'Cancel');
    cancelBtn.type = 'button';
    cancelBtn.dataset.action = 'cancel';
    actions.append(cancelBtn);
    footer.append(actions);

    dialog.append(header, body, footer);
    backdrop.append(dialog);

    const done = value => {
      if (settled) return;
      settled = true;
      observer?.disconnect();
      observer = null;
      if (thumbRaf !== null) {
        if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(thumbRaf);
        else clearTimeout(thumbRaf);
        thumbRaf = null;
      }
      thumbQueue.length = 0;
      signal?.removeEventListener('abort', onAbort);
      document.removeEventListener('keydown', onKeyDown);
      backdrop.remove();
      resolve(value);
    };

    const submit = () => {
      const selected = rows
        .filter(r => r.checkbox.checked)
        .map(r => ({
          piece: r.piece,
          name: r.nameInput.value.trim() || r.piece.name,
          kind: r.kindSelect.value,
        }));
      done(selected);
    };

    const onAbort = () => done(null);
    const onKeyDown = event => {
      if (event.key === 'Escape') {
        event.preventDefault?.();
        done(null);
      }
    };

    selectAllBtn.addEventListener('click', () => {
      for (const r of rows) r.checkbox.checked = true;
      updateCount();
    });
    selectNoneBtn.addEventListener('click', () => {
      for (const r of rows) r.checkbox.checked = false;
      updateCount();
    });
    importBtn.addEventListener('click', event => {
      event.preventDefault();
      submit();
    });
    dialog.addEventListener('submit', event => {
      event.preventDefault();
      submit();
    });
    wholeBtn?.addEventListener('click', () => done('whole'));
    cancelBtn.addEventListener('click', () => done(null));
    signal?.addEventListener('abort', onAbort, { once: true });
    document.addEventListener('keydown', onKeyDown);

    (host || document.body).append(backdrop);
    importBtn.focus?.();
  });
}
