"""Contract tests for the Argyle dressing editor (static/argyle_editor.js),
running the real ES module under ONE batched Node + jsdom process (so jsdom
loads once instead of 8+ times) plus real-Chrome layout, computed-style,
focus-trap, history Back-button, and child-mode verification.

Run from chauffeur/ with HA_BASE_URL unset:
  python tests/test_argyle_editor.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

from harness import check  # noqa: E402

CHROME_ARGS = [
    '--use-angle=d3d11',
    '--enable-gpu',
    '--ignore-gpu-blocklist',
]


def run_editor_node_batch(cases):
    """Run all jsdom editor scenarios inside ONE Node process so `require('jsdom')`
    runs once rather than per scenario; timeout is a hang guard only."""
    node = shutil.which('node')
    if not node:
        raise RuntimeError('node is not installed')
    editor_path = os.path.join(ROOT, 'static', 'argyle_editor.js')
    catalogue_path = os.path.join(ROOT, 'static', 'argyle_parts.json')

    driver = r"""
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { JSDOM } = require('jsdom');

const CONFIG = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const CATALOGUE = JSON.parse(readFileSync(CONFIG.cataloguePath, 'utf8'));
const EDITOR_URL = pathToFileURL(CONFIG.editorPath).href;
const flush = (ms = 25) => new Promise(r => setTimeout(r, ms));

const results = {};

for (const tc of CONFIG.cases) {
  const OPTS = tc.opts || {};
  const dom = new JSDOM('<!doctype html><html data-theme="light"><body><main id="app-shell"><button id="opener">Open</button><button id="outside-btn">Outside</button></main></body></html>', {
    url: 'http://localhost:8000/api/hassio_ingress/tok/app',
  });
  const { window } = dom;
  globalThis.window = window;
  globalThis.document = window.document;
  globalThis.history = window.history;
  globalThis.HTMLElement = window.HTMLElement;
  globalThis.Event = window.Event;
  globalThis.KeyboardEvent = window.KeyboardEvent;
  globalThis.MutationObserver = window.MutationObserver;
  globalThis.performance = { now: () => Date.now() };
  globalThis.requestAnimationFrame = (fn) => setTimeout(() => fn(Date.now()), 0);
  globalThis.cancelAnimationFrame = (id) => clearTimeout(id);
  globalThis.apiBase = '/api/hassio_ingress/tok/';
  // Each case owns a fresh window; module-bound DOM listeners belong to that
  // window too. Keep jsdom loaded once while isolating the editor module.
  const Editor = (await import(EDITOR_URL + '?case=' + encodeURIComponent(tc.name))).default;

  // Ban browser dialogs
  window.alert = globalThis.alert = () => { throw new Error('browser alert banned'); };
  window.confirm = globalThis.confirm = () => { throw new Error('browser confirm banned'); };
  window.prompt = globalThis.prompt = () => { throw new Error('browser prompt banned'); };

  const log = {
    previewLooks: [],
    moods: [],
    thumbs: [],
    releases: 0,
    releaseArgs: [],
    posts: [],
    confirms: [],
    alerts: [],
    appliedStates: [],
    queuedCaptures: [],
  };

  let currentMember = OPTS.memberId || 'avery';
  let confirmAnswer = OPTS.confirmAnswer !== undefined ? OPTS.confirmAnswer : true;
  let saveStatus = OPTS.saveStatus || 200;
  let saveDetail = OPTS.saveDetail || 'Server refused look';
  let deferSave = !!OPTS.deferSave;
  let deferOpen = !!OPTS.deferOpen;
  const deferredSaves = [];
  const deferredOpens = [];
  const deferredPreviews = [];
  const reducedMotion = !!OPTS.reducedMotion;

  window.matchMedia = (q) => ({
    matches: q.includes('reduced-motion') ? reducedMotion : false,
    addEventListener() {},
    removeEventListener() {},
  });
  window.promptConfirm = async (title, msg, yes, no) => {
    log.confirms.push({ title, msg, yes, no });
    return confirmAnswer;
  };
  window.showGlobalAlert = (msg) => { log.alerts.push(String(msg)); };

  const initialServer = OPTS.serverData || {
    status: 'success',
    own: null,
    look: { ...CATALOGUE.default },
    key: '0000000000000000',
    pictures: false,
    chosen: false,
    household: {
      look: { ...CATALOGUE.default, tint: '#4f8fd6' },
      key: '1111111111111111',
      pictures: true,
      chosen: true,
      description: 'sky clear glass',
    },
    can_set_household: OPTS.canSetHousehold !== undefined ? !!OPTS.canSetHousehold : true,
  };

  globalThis.fetch = async (url, init) => {
    const s = String(url);
    const method = (init && init.method) || 'GET';
    if (s.includes('argyle_parts.json')) {
      return { ok: true, status: 200, async json() { return CATALOGUE; } };
    }
    if (s.includes('api/argyle/look/me') && method === 'GET') {
      if (deferOpen) {
        return new Promise(resolve => deferredOpens.push(() => resolve({ ok: true, status: 200, async json() { return initialServer; } })));
      }
      return { ok: true, status: 200, async json() { return initialServer; } };
    }
    if ((s.includes('api/argyle/look/me') || s.endsWith('api/argyle/look')) && method === 'POST') {
      const body = JSON.parse(init.body);
      log.posts.push({ url: s, body });
      const makeResp = () => {
        if (saveStatus !== 200) {
          return { ok: false, status: saveStatus, async json() { return { detail: saveDetail }; } };
        }
        const isHH = !s.includes('/me');
        const resp = JSON.parse(JSON.stringify(initialServer));
        if (isHH) {
          resp.household.look = body.look || { ...CATALOGUE.default };
          resp.household.chosen = body.look !== null;
          resp.household.key = '9999999999999999';
          resp.household.pictures = false;
          if (resp.own === null) {
            resp.look = resp.household.look;
            resp.key = resp.household.key;
            resp.chosen = resp.household.chosen;
          }
        } else {
          resp.own = body.look;
          resp.look = body.look || resp.household.look;
          resp.key = body.look ? '8888888888888888' : resp.household.key;
          resp.chosen = body.look !== null || resp.household.chosen;
          resp.pictures = false;
        }
        return { ok: true, status: 200, async json() { return resp; } };
      };
      if (deferSave) {
        return new Promise(resolve => deferredSaves.push(() => resolve(makeResp())));
      }
      return makeResp();
    }
    return { ok: true, status: 200, async json() { return {}; } };
  };

  window.ArgyleCharacterConfig = {
    partsMetaUrl: 'static/argyle_parts.json',
    editorCssUrl: 'static/argyle_editor.css',
  };

  window.ArgyleCharacter = {
    getMemberId() { return currentMember; },
    applyLookState(data, meta) { log.appliedStates.push({ data, meta: meta || {} }); },
    queuePictureCapture(key, look) { log.queuedCaptures.push({ key, look }); },
    async acquireForEditor(hostEl, { initialLook }) {
      if (OPTS.noWebGL) {
        return { webglAvailable: false, reason: 'no-webgl2', release(arg) { log.releases++; log.releaseArgs.push(arg || null); } };
      }
      const fakeCanvas = document.createElement('canvas');
      fakeCanvas.className = 'argyle-char-canvas';
      hostEl.appendChild(fakeCanvas);
      log.previewLooks.push(JSON.parse(JSON.stringify(initialLook)));
      const borrowed = {
        webglAvailable: true,
        async setLook(lk) { log.previewLooks.push(JSON.parse(JSON.stringify(lk))); return true; },
        setMood(m) { log.moods.push(m); },
        setDark() {},
        renderOnce() {},
        async renderThumbnail(lk, size, thumbOpts) {
          log.thumbs.push({ lk: JSON.parse(JSON.stringify(lk)), size, group: thumbOpts && thumbOpts.group });
          return 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=';
        },
        release(arg) {
          fakeCanvas.remove();
          log.releases++;
          log.releaseArgs.push(arg || null);
        },
      };
      if (OPTS.deferPreview) await new Promise(resolve => deferredPreviews.push(resolve));
      return borrowed;
    },
  };

  Editor._resetForTests();
  const AsyncFn = Object.getPrototypeOf(async function () {}).constructor;
  const runner = new AsyncFn('Editor', 'log', 'flush', 'CATALOGUE', 'setConfirmAnswer', 'setCurrentMember', 'flushDeferredSaves', 'flushDeferredOpens', 'resolvePreview', tc.code);
  results[tc.name] = await runner(
    Editor, log, flush, CATALOGUE,
    (v) => { confirmAnswer = v; },
    (m) => { currentMember = m; },
    () => { while (deferredSaves.length) deferredSaves.shift()(); },
    () => { while (deferredOpens.length) deferredOpens.shift()(); },
    (index) => { deferredPreviews[index](); },
  );
  Editor._resetForTests();
  dom.window.close();
}

console.log(JSON.stringify(results));
process.exit(0);
"""
    with tempfile.TemporaryDirectory() as tmp:
        driver_path = os.path.join(tmp, 'editor_batch.mjs')
        cfg_path = os.path.join(tmp, 'cfg.json')
        with open(driver_path, 'w', encoding='utf-8') as fh:
            fh.write(driver)
        with open(cfg_path, 'w', encoding='utf-8') as fh:
            json.dump({
                'editorPath': editor_path,
                'cataloguePath': catalogue_path,
                'cases': cases,
            }, fh)
        out = subprocess.run([node, driver_path, cfg_path], capture_output=True, text=True, timeout=180)
    check(out.returncode == 0, 'node editor batch failed: ' + (out.stderr or out.stdout).strip()[:2000])
    lines = [l for l in out.stdout.strip().splitlines() if l.strip()]
    return json.loads(lines[-1])


def scenario_jsdom_editor_contracts():
    server_with_own = {
        'status': 'success',
        'own': {'tint': '#d65f86', 'iris': '#2f9e6b', 'finish': 'milky', 'eyes': 'almond',
                'hat': {'id': 'crown', 'color': '#e2b23c'}, 'glasses': None, 'scarf': None},
        'look': {'tint': '#d65f86', 'iris': '#2f9e6b', 'finish': 'milky', 'eyes': 'almond',
                 'hat': {'id': 'crown', 'color': '#e2b23c'}, 'glasses': None, 'scarf': None},
        'key': 'aaaaaaaaaaaaaaaa', 'pictures': True, 'chosen': True,
        'household': {
            'look': {'tint': '#4f8fd6', 'iris': '#2f7fd8', 'finish': 'clear', 'eyes': 'round', 'hat': {'id': 'cap', 'color': '#3f6fb5'}, 'glasses': None, 'scarf': None},
            'key': 'bbbbbbbbbbbbbbbb', 'pictures': True, 'chosen': True, 'description': 'cap',
        },
        'can_set_household': False,
    }

    cases = [
        {
            'name': 'stale_preview_does_not_clear_new_controller',
            'opts': {'deferPreview': True},
            'code': r"""
  const first = Editor.open(); await flush(); Editor.forceClose();
  const second = Editor.open(); await flush();
  resolvePreview(1); await second;
  resolvePreview(0); await first;
  Editor.forceClose(); await flush();
  return {releases:log.releases, canvases:document.querySelectorAll('canvas').length};
""",
        },
        {
            'name': 'back_during_save_restores_entry',
            'opts': {'deferSave': True, 'saveStatus': 503},
            'code': r"""
  await Editor.open();
  document.querySelector('[data-tint="#d65f86"]').click();
  document.querySelector('.ale-save-btn').click();
  history.back(); await flush(80);
  const restored = !!history.state?.argyleEditor;
  flushDeferredSaves(); await flush();
  history.back(); await flush(80);
  return {restored, closed:!Editor.isOpen(), state:history.state};
""",
        },
        {
            'name': 'every_choice_and_thumb_refresh_and_cache_clear',
            'opts': {},
            'code': r"""
  document.getElementById('opener').focus();
  await Editor.open();
  const root = document.getElementById('argyle-look-editor');
  const shellInertWhileOpen = document.getElementById('app-shell').hasAttribute('inert');

  // 1. Colour swatch + free picker
  root.querySelector('[data-tint="#2fa79a"]').click();
  const tintPicker = root.querySelector('#ale-tint-picker');
  tintPicker.value = '#123456';
  tintPicker.dispatchEvent(new Event('input', { bubbles: true }));
  tintPicker.dispatchEvent(new Event('change', { bubbles: true }));

  // 2. Eyes tab: almond + iris swatch + free picker
  root.querySelector('#ale-tab-eyes').click();
  root.querySelector('[data-eyes="almond"]').click();
  root.querySelector('[data-iris="#2f9e6b"]').click();
  const irisPicker = root.querySelector('#ale-iris-picker');
  irisPicker.value = '#abcdef';
  irisPicker.dispatchEvent(new Event('change', { bubbles: true }));

  // 3. Finish tab: pearl
  root.querySelector('#ale-tab-finish').click();
  root.querySelector('[data-finish="pearl"]').click();

  // 4. Hat tab: check "None" is first, pick beanie, drag & end colour picker -> thumbnail refreshes with new colour
  root.querySelector('#ale-tab-hat').click();
  const hatTiles = [...root.querySelectorAll('.ale-part-tile')];
  const hatFirstIsNone = hatTiles[0].dataset.partId === 'none';
  const tileCanvases = root.querySelectorAll('.ale-part-tile canvas').length;
  root.querySelector('[data-part-id="beanie"]').click();
  await flush(40);
  const thumbsBeforeDrag = log.thumbs.length;
  const hatPicker = root.querySelector('#ale-hat-color-picker');
  hatPicker.value = '#ff00aa';
  hatPicker.dispatchEvent(new Event('input', { bubbles: true }));
  hatPicker.dispatchEvent(new Event('change', { bubbles: true }));
  await flush(45);
  const beanieThumbAfterDrag = log.thumbs.slice(thumbsBeforeDrag).find(t => t.lk.hat && t.lk.hat.id === 'beanie' && t.lk.hat.color === '#ff00aa');
  const thumbGroupsUsed = [...new Set(log.thumbs.map(t => t.group))];

  // 5. Glasses tab: check None first, pick star, then Back to its own colour
  root.querySelector('#ale-tab-glasses').click();
  const glassesFirstIsNone = root.querySelectorAll('.ale-part-tile')[0].dataset.partId === 'none';
  root.querySelector('[data-part-id="star"]').click();
  root.querySelector('[data-part-color="#4f8fd6"]').click();
  const beforeResetGlasses = Editor._stats().draft.look.glasses.color;
  root.querySelector('[data-ale-reset-color]').click();
  const afterResetGlasses = Editor._stats().draft.look.glasses.color;

  // 6. Scarf tab: check None first, pick bowtie, then test None clears it, then pick knitted
  root.querySelector('#ale-tab-scarf').click();
  const scarfFirstIsNone = root.querySelectorAll('.ale-part-tile')[0].dataset.partId === 'none';
  root.querySelector('[data-part-id="bowtie"]').click();
  root.querySelector('[data-part-id="none"]').click();
  const afterNoneScarf = Editor._stats().draft.look.scarf;
  root.querySelector('[data-part-id="knitted"]').click();

  // Mood tap cycles preview mood
  root.querySelector('.ale-preview-btn').click();
  root.querySelector('.ale-preview-btn').click();

  const cacheBeforeSave = Editor._stats().thumbCacheSize;
  // Save explicitly
  root.querySelector('.ale-save-btn').click();
  await flush(30);
  const cacheAfterSave = Editor._stats().thumbCacheSize;
  const shellInertAfterClose = document.getElementById('app-shell').hasAttribute('inert');
  const focusedAfterClose = document.activeElement && document.activeElement.id;

  return {
    shellInertWhileOpen, shellInertAfterClose, focusedAfterClose,
    hatFirstIsNone, glassesFirstIsNone, scarfFirstIsNone,
    tileCanvases, beforeResetGlasses, afterResetGlasses, afterNoneScarf,
    beanieThumbUpdated: !!beanieThumbAfterDrag,
    thumbGroupsUsed,
    cacheBeforeSave, cacheAfterSave,
    moods: log.moods,
    thumbCount: log.thumbs.length,
    lastPreview: log.previewLooks[log.previewLooks.length - 1],
    posts: log.posts,
    releases: log.releases,
    releaseArgs: log.releaseArgs,
    isOpenAfterSave: Editor.isOpen(),
    appliedStates: log.appliedStates,
  };
""",
        },
        {
            'name': 'surprise_undo_start_over_same_household',
            'opts': {'serverData': server_with_own, 'canSetHousehold': False},
            'code': r"""
  await Editor.open();
  const root = document.getElementById('argyle-look-editor');
  const startLook = JSON.stringify(Editor._stats().draft.look);
  root.querySelector('[data-ale-action="surprise"]').click();
  const afterSurprise = JSON.stringify(Editor._stats().draft.look);
  root.querySelector('[data-ale-action="undo"]').click();
  const afterUndo = JSON.stringify(Editor._stats().draft.look);
  root.querySelector('[data-ale-action="start-over"]').click();
  const afterStartOver = Editor._stats().draft.look;
  root.querySelector('[data-ale-action="same-household"]').click();
  const afterSame = Editor._stats().draft;
  root.querySelector('.ale-save-btn').click();
  await flush();
  return {
    changedBySurprise: afterSurprise !== startLook,
    undoMatched: afterUndo === startLook,
    afterStartOver,
    afterSame,
    post: log.posts[0],
  };
""",
        },
        {
            'name': 'nonparent_hides_household',
            'opts': {'canSetHousehold': False},
            'code': r"""
  await Editor.open();
  const root = document.getElementById('argyle-look-editor');
  return { scopeHidden: root.querySelector('.ale-scope-wrap').hidden };
""",
        },
        {
            'name': 'parent_household_scope',
            'opts': {'canSetHousehold': True},
            'code': r"""
  await Editor.open();
  const root = document.getElementById('argyle-look-editor');
  const scopeHidden = root.querySelector('.ale-scope-wrap').hidden;
  root.querySelector('[data-scope="household"]').click();
  const bannerHidden = root.querySelector('.ale-household-banner').hidden;
  const saveLabel = root.querySelector('.ale-save-btn').textContent;
  root.querySelector('[data-tint="#58a85f"]').click();
  root.querySelector('.ale-save-btn').click();
  await flush();
  return { scopeHidden, bannerHidden, saveLabel, posts: log.posts, queuedCaptures: log.queuedCaptures, releaseArgs: log.releaseArgs };
""",
        },
        {
            'name': 'unsaved_stay_then_leave',
            'opts': {},
            'code': r"""
  await Editor.open();
  const root = document.getElementById('argyle-look-editor');
  root.querySelector('[data-tint="#e07f4f"]').click();
  setConfirmAnswer(false);
  root.querySelector('.ale-back-btn').click();
  await flush();
  const stillOpenAfterCancel = Editor.isOpen();
  const keptTint = Editor._stats().draft.look.tint;
  setConfirmAnswer(true);
  root.querySelector('.ale-back-btn').click();
  await flush();
  return {
    stillOpenAfterCancel, keptTint,
    closedAfterConfirm: !Editor.isOpen(),
    confirmsCount: log.confirms.length,
    releases: log.releases,
  };
""",
        },
        {
            'name': 'failed_save_keeps_draft',
            'opts': {'saveStatus': 403, 'saveDetail': 'Only a parent can change that.'},
            'code': r"""
  await Editor.open();
  const root = document.getElementById('argyle-look-editor');
  root.querySelector('[data-tint="#d65f86"]').click();
  root.querySelector('#ale-tab-hat').click();
  root.querySelector('[data-part-id="wizard"]').click();
  root.querySelector('.ale-save-btn').click();
  await flush();
  const errEl = root.querySelector('.ale-error');
  return {
    stillOpen: Editor.isOpen(),
    errHidden: errEl.hidden,
    errText: errEl.textContent,
    dirty: Editor._stats().dirty,
    keptDraft: Editor._stats().draft.look,
  };
""",
        },
        {
            'name': 'no_webgl_and_save',
            'opts': {'noWebGL': True},
            'code': r"""
  await Editor.open();
  const root = document.getElementById('argyle-look-editor');
  const noteVisible = !root.querySelector('.ale-nowebgl-box').hidden;
  const noteText = root.querySelector('.ale-nowebgl-note').textContent;
  const previewHidden = root.querySelector('.ale-preview-btn').hidden;
  root.querySelector('[data-tint="#4f8fd6"]').click();
  root.querySelector('#ale-tab-hat').click();
  root.querySelector('[data-part-id="sunhat"]').click();
  const summaryText = root.querySelector('.ale-nowebgl-summary').textContent;
  root.querySelector('.ale-save-btn').click();
  await flush();
  return { noteVisible, noteText, previewHidden, summaryText, posts: log.posts, closed: !Editor.isOpen() };
""",
        },
        {
            'name': 'reduced_motion_holds_idle',
            'opts': {'reducedMotion': True},
            'code': r"""
  await Editor.open();
  const root = document.getElementById('argyle-look-editor');
  root.querySelector('.ale-preview-btn').click();
  return { moods: log.moods, pill: root.querySelector('.ale-preview-mood-pill').textContent };
""",
        },
        {
            'name': 'force_close_signout_and_member_change_drops_late_save',
            'opts': {'memberId': 'avery', 'deferSave': True},
            'code': r"""
  await Editor.open();
  const root = document.getElementById('argyle-look-editor');
  root.querySelector('[data-tint="#2fa79a"]').click();
  root.querySelector('#ale-tab-hat').click();
  await flush(30);
  // Start a save, then switch member + forceClose BEFORE the response arrives!
  const appliedBefore = log.appliedStates.length;
  root.querySelector('.ale-save-btn').click();
  setCurrentMember('jordan');
  Editor.forceClose();
  const confirmsOnForce = log.confirms.length;
  const statsAfterForce = Editor._stats();
  // Late save response arrives for Avery while Jordan is now active: must NOT apply to Jordan!
  flushDeferredSaves();
  await flush(30);
  return {
    confirmsOnForce,
    isOpen: Editor.isOpen(),
    draft: statsAfterForce.draft,
    undoDepth: statsAfterForce.undoDepth,
    thumbCacheSize: statsAfterForce.thumbCacheSize,
    appliedAfterLateSave: log.appliedStates.length - appliedBefore,
  };
""",
        },
        {
            'name': 'late_open_after_member_change_ignored',
            'opts': {'memberId': 'avery', 'deferOpen': True},
            'code': r"""
  const p = Editor.open();
  setCurrentMember('pip');
  Editor.forceClose();
  flushDeferredOpens();
  const opened = await p;
  return { opened, isOpen: Editor.isOpen(), appliedCount: log.appliedStates.length };
""",
        },
    ]

    all_got = run_editor_node_batch(cases)
    check(all_got['stale_preview_does_not_clear_new_controller']['releases'] == 2
          and all_got['stale_preview_does_not_clear_new_controller']['canvases'] == 0,
          f'stale preview stranded a controller: {all_got["stale_preview_does_not_clear_new_controller"]}')
    check(all_got['back_during_save_restores_entry']['restored'] and all_got['back_during_save_restores_entry']['closed'],
          f'Back during save consumed history: {all_got["back_during_save_restores_entry"]}')

    # 1. Every choice + thumb refresh + cache clear + inert/focus
    got = all_got['every_choice_and_thumb_refresh_and_cache_clear']
    check(got['hatFirstIsNone'] and got['glassesFirstIsNone'] and got['scarfFirstIsNone'], f'None must be first: {got}')
    check(got['tileCanvases'] == 0, f'thumbnails must not create live canvases: {got}')
    check(got['thumbCount'] > 0, f'did not render real-Drop thumbnails: {got}')
    check('hat' in got['thumbGroupsUsed'], f'thumbnails did not pass group framing: {got}')
    check(got['beanieThumbUpdated'], f'beanie thumbnail did not refresh after colour drag: {got}')
    check(got['cacheBeforeSave'] > 0 and got['cacheAfterSave'] == 0, f'thumbCache was not cleared on close: {got}')
    check(got['shellInertWhileOpen'] and not got['shellInertAfterClose'], f'page beneath was not made inert/restored: {got}')
    check(got['focusedAfterClose'] == 'opener', f'focus did not return to opener: {got}')
    check(got['beforeResetGlasses'] == '#4f8fd6' and got['afterResetGlasses'] == '#e2b23c', f'Back to its own colour failed: {got}')
    check(got['afterNoneScarf'] is None, f'None did not clear scarf: {got}')
    check(got['moods'] == ['done', 'listening'], f'mood tap did not cycle: {got}')
    expected = {
        'tint': '#123456',
        'iris': '#abcdef',
        'finish': 'pearl',
        'eyes': 'almond',
        'hat': {'id': 'beanie', 'color': '#ff00aa'},
        'glasses': {'id': 'star', 'color': '#e2b23c'},
        'scarf': {'id': 'knitted', 'color': '#d9604c'},
    }
    check(got['lastPreview'] == expected, f'preview mismatch: {got["lastPreview"]} != {expected}')
    check(len(got['posts']) == 1 and got['posts'][0]['url'].endswith('api/argyle/look/me') and got['posts'][0]['body'] == {'look': expected},
          f'save body mismatch: {got["posts"]}')
    check(not got['isOpenAfterSave'] and got['releases'] == 1, f'editor did not close/release cleanly: {got}')
    check(got['releaseArgs'][0] and got['releaseArgs'][0].get('captureJobs'), f'save did not hand captureJobs to release: {got["releaseArgs"]}')
    check(got['appliedStates'][-1]['meta'].get('memberId') == 'avery', f'applyLookState not tied to member: {got["appliedStates"]}')

    # 2. Surprise / Undo / Start over / Same as household
    got_s = all_got['surprise_undo_start_over_same_household']
    check(got_s['changedBySurprise'] and got_s['undoMatched'], f'Surprise/Undo failed: {got_s}')
    check(got_s['afterStartOver']['tint'] == '#8866c6' and got_s['afterStartOver']['hat'] is None and got_s['afterStartOver']['finish'] == 'clear',
          f'Start over did not return to default Drop: {got_s["afterStartOver"]}')
    check(got_s['afterSame']['followingHousehold'] is True and got_s['afterSame']['look']['hat']['id'] == 'cap',
          f'Same as household did not preview household look: {got_s["afterSame"]}')
    check(got_s['post']['url'].endswith('api/argyle/look/me') and got_s['post']['body'] == {'look': None},
          f'Same as household did not POST look:null: {got_s["post"]}')

    # 3 & 4. Parent-only household scope
    check(all_got['nonparent_hides_household']['scopeHidden'] is True, 'non-parent must not see household scope')
    gp = all_got['parent_household_scope']
    check(not gp['scopeHidden'] and not gp['bannerHidden'], f'parent must see clearly separated household scope: {gp}')
    check('household' in gp['saveLabel'].lower(), f'household save button should say household: {gp}')
    check(len(gp['posts']) == 1 and gp['posts'][0]['url'].endswith('api/argyle/look') and gp['posts'][0]['body']['look']['tint'] == '#58a85f',
          f'household save wrong: {gp["posts"]}')
    check(not gp['queuedCaptures'] and len(gp['releaseArgs'][0]['captureJobs']) == 1, f'household capture must be handed off exactly once: {gp}')

    # 5 & 6. Unsaved prompt & failed save
    gu = all_got['unsaved_stay_then_leave']
    check(gu['stillOpenAfterCancel'] and gu['keptTint'] == '#e07f4f', f'cancelling unsaved prompt failed: {gu}')
    check(gu['closedAfterConfirm'] and gu['confirmsCount'] == 2 and gu['releases'] == 1, f'confirming leave failed: {gu}')
    gf = all_got['failed_save_keeps_draft']
    check(gf['stillOpen'] and not gf['errHidden'] and 'Only a parent' in gf['errText'], f'failed save error missing: {gf}')
    check(gf['dirty'] and gf['keptDraft']['tint'] == '#d65f86' and gf['keptDraft']['hat']['id'] == 'wizard', f'failed save lost draft: {gf}')

    # 7 & 8. No WebGL & reduced motion
    gnw = all_got['no_webgl_and_save']
    check(gnw['noteVisible'] and 'preview' in gnw['noteText'].lower() and gnw['previewHidden'], f'no-WebGL notice missing: {gnw}')
    check('Sun hat' in gnw['summaryText'] and len(gnw['posts']) == 1 and gnw['closed'], f'no-WebGL save failed: {gnw}')
    grm = all_got['reduced_motion_holds_idle']
    check(grm['moods'] == ['idle'], f'reduced motion must hold preview still: {grm}')

    # 9 & 10. Force close on sign-out/member change + member-bound save & open
    gfc = all_got['force_close_signout_and_member_change_drops_late_save']
    check(gfc['confirmsOnForce'] == 0 and not gfc['isOpen'], f'forceClose asked confirm or stayed open: {gfc}')
    check(gfc['draft'] is None and gfc['undoDepth'] == 0 and gfc['thumbCacheSize'] == 0, f'forceClose did not drop state: {gfc}')
    check(gfc['appliedAfterLateSave'] == 0, f'late save applied to new member: {gfc}')
    glo = all_got['late_open_after_member_change_ignored']
    check(not glo['opened'] and not glo['isOpen'] and glo['appliedCount'] == 0, f'late open applied after member change: {glo}')


def scenario_browser_layout_dark_focus_history_and_child():
    """Real Chrome verification of dark-mode computed styles, title descenders,
    mood pill clearance, 360x640 compact top & 2+ tile rows, keyboard Tab trap,
    phone Back button from Argyle home / Profile / tab, and child sign-in."""
    from live_app import live_app
    from tools import demo_seed
    from services import storage

    def seed():
        data = demo_seed.household()
        for m in data['members']:
            if m['id'] == 'avery':
                m['argyle_home'] = True
            storage.add_member(m)
        for d in data['drivers']:
            storage.add_driver(d)
        for p in data['passengers']:
            storage.add_passenger(p)
        for c in data['cars']:
            storage.add_car(c)
        storage.patch_settings({'auth_enforce': False})

    served = live_app(seed)
    if served is None:
        return
    try:
        with served.browser(launch_args=CHROME_ARGS) as page:
            page.set_viewport_size({'width': 360, 'height': 640})
            page.add_init_script("""
                for (const id of ['avery', 'jordan', 'pip', 'milo']) {
                    localStorage.setItem('chauffeur_pin_offered_' + id, '1');
                }
            """)
            page.goto(served.url('app'))
            page.wait_for_selector('#driver-list button', timeout=20000)

            # Sign in as Avery (parent)
            page.locator('#driver-list button', has_text='Avery').first.click()
            page.wait_for_selector('#screen-schedule:not(.hidden)', timeout=20000)
            page.wait_for_timeout(400)

            # Ensure Argyle home is open, then open editor from Argyle home
            page.evaluate("() => { window.PwaHome && !window.PwaHome.isOpen() && window.PwaHome.open(); }")
            page.wait_for_selector('#pwa-home:not([hidden])', timeout=15000)

            # --- Item 9a: Clean Back from Argyle home + focus return to opener ---
            page.locator('#pwa-home .ah-dress-btn').click()
            page.wait_for_selector('#argyle-look-editor:not([hidden])', timeout=15000)
            page.wait_for_function("() => !!document.querySelector('#argyle-look-editor .ale-swatch-btn')", timeout=15000)
            page.go_back()
            page.wait_for_function("() => !window.ArgyleEditor.isOpen()", timeout=10000)
            page.wait_for_timeout(120)
            check(page.evaluate("() => window.PwaHome.isOpen() && document.activeElement === document.querySelector('#pwa-home .ah-dress-btn')"),
                  'clean Back from Argyle home did not land on Argyle home with focus restored to dress button')

            # Re-open from Argyle home for layout, dark mode, focus trap, and dirty Back tests
            page.locator('#pwa-home .ah-dress-btn').click()
            page.wait_for_selector('#argyle-look-editor:not([hidden])', timeout=15000)
            page.wait_for_function("() => !!document.querySelector('#argyle-look-editor .ale-swatch-btn')", timeout=15000)

            # --- Item 1, 2, 3, 5 in Light & Dark at 360x640 ---
            for theme in ('light', 'dark'):
                page.evaluate("(t) => window.applyTheme(t)", theme)
                page.wait_for_timeout(120)
                # Ensure a hat, glasses, scarf are chosen so chosen tiles exist in every tab
                page.locator('#ale-tab-colour').click()
                page.locator('.ale-swatch-btn[data-tint="#4f8fd6"]').click()
                page.locator('#ale-tab-eyes').click()
                page.locator('.ale-choice-card[data-eyes="round"]').click()
                page.locator('#ale-tab-finish').click()
                page.locator('.ale-choice-card[data-finish="clear"]').click()
                page.locator('#ale-tab-hat').click()
                page.locator('.ale-part-tile[data-part-id="beanie"]').click()
                page.wait_for_timeout(120)

                metrics = page.evaluate("""() => {
                    const root = document.getElementById('argyle-look-editor');
                    const title = root.querySelector('#ale-title');
                    const stage = root.querySelector('.ale-preview-stage').getBoundingClientRect();
                    const pill = root.querySelector('.ale-preview-mood-pill').getBoundingClientRect();
                    const chips = [...root.querySelectorAll('.ale-action-chip')].filter(el => !el.hidden);
                    const chipRects = chips.map(el => { const r = el.getBoundingClientRect(); return { top: r.top, h: r.height, right: r.right }; });
                    const panelRect = root.querySelector('.ale-panel').getBoundingClientRect();
                    const tileRects = [...root.querySelectorAll('.ale-part-tile')].map(el => el.getBoundingClientRect());
                    const visibleTiles = tileRects.filter(r => r.top >= panelRect.top - 2 && r.bottom <= panelRect.bottom + 2).length;
                    const chosenTile = root.querySelector('.ale-part-tile[aria-pressed="true"]');
                    const unchosenTile = root.querySelector('.ale-part-tile[aria-pressed="false"]');
                    const csChosen = getComputedStyle(chosenTile);
                    const csUnchosen = getComputedStyle(unchosenTile);
                    const selTab = root.querySelector('.ale-tab[aria-selected="true"]');
                    const unselTab = root.querySelector('.ale-tab[aria-selected="false"]');
                    return {
                        overflowX: root.scrollWidth - root.clientWidth,
                        titleClip: title.scrollHeight - title.clientHeight,
                        pillOverlapsStage: pill.top < stage.bottom - 1,
                        chipCount: chips.length,
                        chipTopSpread: chipRects.length ? Math.max(...chipRects.map(c => c.top)) - Math.min(...chipRects.map(c => c.top)) : 0,
                        minChipH: chipRects.length ? Math.min(...chipRects.map(c => c.h)) : 0,
                        visibleHatTiles: visibleTiles,
                        tileBorderDiff: csChosen.borderColor !== csUnchosen.borderColor,
                        tileBgDiff: csChosen.backgroundColor !== csUnchosen.backgroundColor,
                        tabBgDiff: getComputedStyle(selTab).backgroundColor !== getComputedStyle(unselTab).backgroundColor,
                    };
                }""")
                check(metrics['overflowX'] <= 1, f'{theme} horizontal overflow: {metrics}')
                check(metrics['titleClip'] <= 0, f'{theme} title descenders clipped: {metrics}')
                check(not metrics['pillOverlapsStage'], f'{theme} mood pill overlaps preview stage: {metrics}')
                check(metrics['chipTopSpread'] < 4 and metrics['minChipH'] >= 43.5, f'{theme} action chips wrapped or <44px: {metrics}')
                check(metrics['visibleHatTiles'] >= 6, f'{theme} fewer than 2 rows (6 tiles) visible at 360x640: {metrics}')
                check(metrics['tileBorderDiff'] and metrics['tileBgDiff'], f'{theme} chosen part tile not visually marked: {metrics}')
                check(metrics['tabBgDiff'], f'{theme} selected tab not visually marked: {metrics}')

                # Also verify Finish choice cards in this theme!
                page.locator('#ale-tab-finish').click()
                card_diff = page.evaluate("""() => {
                    const c = document.querySelector('.ale-choice-card[aria-pressed="true"]');
                    const u = document.querySelector('.ale-choice-card[aria-pressed="false"]');
                    return getComputedStyle(c).borderColor !== getComputedStyle(u).borderColor
                        && getComputedStyle(c).backgroundColor !== getComputedStyle(u).backgroundColor;
                }""")
                check(card_diff, f'{theme} chosen Finish card not visually marked')

            # --- Item 12: Keyboard Tab trap & inert siblings ---
            inert_ok = page.evaluate("""() => {
                const ed = document.getElementById('argyle-look-editor');
                const siblings = [...document.body.children].filter(el => el !== ed);
                return siblings.length > 0 && siblings.every(el => el.hasAttribute('inert'));
            }""")
            check(inert_ok, 'page beneath editor is not inert')
            # Focus last focusable element and press Tab -> wraps inside editor
            page.evaluate("""() => {
                const btns = [...document.querySelectorAll('#argyle-look-editor button:not([disabled]):not([hidden])')];
                btns[btns.length - 1].focus();
            }""")
            page.keyboard.press('Tab')
            in_editor_after_tab = page.evaluate("() => document.getElementById('argyle-look-editor').contains(document.activeElement)")
            check(in_editor_after_tab, 'Tab escaped out of editor')

            # --- Item 9: Phone Back button with unsaved changes -> Keep editing -> Back -> Leave ---
            page.go_back()
            page.wait_for_selector('.pwa-prompt-overlay', timeout=10000)
            page.locator('.pwa-prompt-overlay button', has_text='Keep editing').click()
            page.wait_for_timeout(150)
            check(page.evaluate("() => window.ArgyleEditor.isOpen() && window.PwaHome.isOpen()"),
                  'Keep editing did not keep editor open on Argyle home')

            page.go_back()
            page.wait_for_selector('.pwa-prompt-overlay', timeout=10000)
            page.locator('.pwa-prompt-overlay button', has_text='Leave').click()
            page.wait_for_timeout(200)
            check(page.evaluate("() => !window.ArgyleEditor.isOpen() && window.PwaHome.isOpen()"),
                  'Leave did not land back on Argyle home')

            # --- Item 9b: From a tab (full app pushed from Argyle home) directly & via Profile sheet ---
            page.evaluate("() => window.PwaHome.openFullApp('family')")
            page.wait_for_timeout(200)
            check(page.evaluate("() => !window.PwaHome.isOpen()"), 'did not enter full app tab')

            # Direct open from tab -> Back closes only the editor and lands back on tab!
            page.evaluate("() => window.pwaOpenArgyleEditor()")
            page.wait_for_selector('#argyle-look-editor:not([hidden])', timeout=15000)
            page.wait_for_function("() => !!document.querySelector('#argyle-look-editor .ale-swatch-btn')", timeout=15000)
            page.go_back()
            page.wait_for_function("() => !window.ArgyleEditor.isOpen()", timeout=10000)
            page.wait_for_timeout(150)
            check(page.evaluate("() => !window.PwaHome.isOpen() && currentView === 'family'"),
                  'Back from editor opened on tab did not land back on tab')

            # Open Profile sheet -> Your Argyle -> Save -> lands back on tab -> further Back returns to Argyle home!
            page.locator('#pwa-identity').click()
            page.wait_for_selector('#pwa-profile[open]', timeout=10000)
            page.locator('#pwa-profile-actions button[data-feature="argyle-look"]').click()
            page.wait_for_selector('#argyle-look-editor:not([hidden])', timeout=15000)
            page.locator('.ale-swatch-btn[data-tint="#2fa79a"]').click()
            page.locator('.ale-save-btn').click()
            page.wait_for_function("() => !window.ArgyleEditor.isOpen()", timeout=15000)
            page.wait_for_timeout(250)
            check(page.evaluate("() => !window.PwaHome.isOpen() && currentView === 'family'"),
                  'Save from Profile on tab did not land back on tab')

            # Further Back should do what it did before the editor existed: return from fullApp to Argyle home!
            page.go_back()
            page.wait_for_timeout(250)
            check(page.evaluate("() => window.PwaHome.isOpen()"),
                  'further Back after Save did not return to Argyle home')

            # --- Item 15: Demo child (Pip) ---
            page.evaluate("() => clearDriver()")
            page.wait_for_selector('#driver-list button', timeout=15000)
            page.locator('#driver-list button', has_text='Pip').first.click()
            page.wait_for_selector('#screen-schedule:not(.hidden)', timeout=15000)
            page.wait_for_timeout(300)
            check(page.evaluate("() => document.documentElement.dataset.audience === 'child'"), 'Pip not in child audience')

            # Open child's Profile sheet -> Your Argyle row works and editor fits at 360x640
            page.locator('#pwa-identity').click()
            page.wait_for_selector('#pwa-profile[open]', timeout=10000)
            page.locator('#pwa-profile-actions button[data-feature="argyle-look"]').click()
            page.wait_for_selector('#argyle-look-editor:not([hidden])', timeout=15000)
            page.wait_for_function("() => !!document.querySelector('#argyle-look-editor .ale-swatch-btn')", timeout=15000)
            child_fit = page.evaluate("""() => {
                const root = document.getElementById('argyle-look-editor');
                const scopeHidden = root.querySelector('.ale-scope-wrap').hidden;
                return {
                    overflowX: root.scrollWidth - root.clientWidth,
                    scopeHidden,
                    titleText: root.querySelector('#ale-title').textContent,
                };
            }""")
            check(child_fit['overflowX'] <= 1 and child_fit['scopeHidden'], f'child editor fit/scope fault: {child_fit}')
            page.locator('.ale-swatch-btn[data-tint="#d9a62e"]').click()
            page.locator('.ale-save-btn').click()
            page.wait_for_function("() => !window.ArgyleEditor.isOpen()", timeout=15000)
            check(not served.errors(), f'browser console/page errors: {served.errors()}')
    finally:
        served.stop()


SCENARIOS = [
    scenario_jsdom_editor_contracts,
    scenario_browser_layout_dark_focus_history_and_child,
]

if __name__ == '__main__':
    for fn in SCENARIOS:
        fn()
        print('  ok   ', fn.__name__)
    print(f'PASSED {len(SCENARIOS)} argyle editor scenarios')
