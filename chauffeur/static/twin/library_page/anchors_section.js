// Anchors section for the Library Models properties panel.
// Re-synced in place via propSyncFns so saves never rebuild the panel or steal focus.
import * as THREE from 'three';
import { copyPoint, copyDir, modelDir, anchorRotation, normalizeRotation, rotationFromDir, lightShape, fitsFirebox, copyBackMount } from '../model_anchors.js';
import {
  DIRECTIONS, suggestAnchors, pointInside, withoutAnchor, movedAnchor, newAnchorId, withAnchor,
  inchesToMetres, metresToInches,
} from './anchors.js';
import { node, button } from './properties.js';

const MAX_ANCHORS = 32;
const MAX_COORD_M = 1e4;
const SNAP_COS = Math.cos(20 * Math.PI / 180);

const DIRECTION_PRESETS = Object.freeze([
  ['down', 'Down', new THREE.Vector3(...DIRECTIONS.down)],
  ['up', 'Up', new THREE.Vector3(...DIRECTIONS.up)],
  ['out', 'Front', new THREE.Vector3(...DIRECTIONS.out)],
  ['back', 'Back', new THREE.Vector3(...DIRECTIONS.back)],
  ['left', 'Left', new THREE.Vector3(...DIRECTIONS.left)],
  ['right', 'Right', new THREE.Vector3(...DIRECTIONS.right)],
]);

const KIND_LABELS = Object.freeze({ light: 'Light', mount: 'Mount', effect: 'Fire' });

export function snapMountNormal(normal) {
  const unit = normal ? normal.clone() : new THREE.Vector3(...DIRECTIONS.down);
  if (unit.lengthSq() <= 1e-12) return new THREE.Vector3(...DIRECTIONS.down);
  unit.normalize();
  let best = null, bestDot = SNAP_COS;
  for (const [, , vec] of DIRECTION_PRESETS) {
    const dot = unit.dot(vec);
    if (dot >= bestDot) { bestDot = dot; best = vec; }
  }
  return best ? best.clone() : unit;
}

function formatInches(metres) {
  const value = metresToInches(Number(metres) || 0);
  const rounded = Math.round(value * 10) / 10;
  return (Object.is(rounded, -0) ? 0 : rounded).toFixed(1);
}

function roundMetres(inches) {
  return Math.round(inchesToMetres(inches) * 1e6) / 1e6;
}

export function mountAnchorsSection(host, {
  getRecord,
  getModel,
  getFrame = () => getRecord(),
  patchModel,
  getPlacing,
  setPlacing,
  getSelectedId,
  setSelectedId,
  setStatus = () => {},
  report = () => {},
  setGizmoTool = () => {},
  signal,
}) {
  const section = node('section', null, 'library-map library-anchors');
  section.dataset.modelAnchors = '';
  section.append(node('h3', 'Anchors'));

  const actionBar = node('div', null, 'editor-actions library-anchor-actions');
  const addLightBtn = button('Add light point', 'add-light-anchor', () => {
    setPlacing(getPlacing() === 'light' ? null : 'light');
  }, signal);
  const addMountBtn = button('Add mount point', 'add-mount-anchor', () => {
    setPlacing(getPlacing() === 'mount' ? null : 'mount');
  }, signal);
  const addFireBtn=button('Add fire point','add-fire-anchor',()=>setPlacing(getPlacing()==='fire'?null:'fire'),signal);
  actionBar.append(addLightBtn, addMountBtn, addFireBtn);
  section.append(actionBar);
  const transformBar=node('div',null,'editor-actions library-anchor-actions');
  transformBar.append(button('Move (W)','anchor-move',()=>setGizmoTool('move'),signal),
    button('Rotate (E)','anchor-rotate',()=>setGizmoTool('rotate'),signal));
  section.append(transformBar);

  const placingBar = node('div', null, 'library-anchor-placing');
  placingBar.dataset.anchorPlacing = '';
  placingBar.hidden = true;
  const placingText = node('span', '');
  const cancelPlaceBtn = button('Cancel', 'cancel-anchor-place', () => setPlacing(null), signal);
  placingBar.append(placingText, cancelPlaceBtn);
  section.append(placingBar);

  const suggestBox = node('div', null, 'library-anchor-suggest');
  suggestBox.dataset.anchorSuggestion = '';
  suggestBox.hidden = true;
  const suggestText = node('p', 'Suggested: one light point and a mount', 'place-muted');
  const useSuggestBtn = button('Use suggestion', 'use-anchor-suggestion', async () => {
    setPlacing(null);
    const record = getRecord();
    const model = getModel();
    const frame = getFrame();
    if (!record || !model || !frame || frame.id !== record.id) {
      setStatus('Wait for the model to load');
      return;
    }
    const targetId = frame.id;
    const suggestionRecord = { ...record, id: frame.id, fix: frame.fix, size: frame.size };
    const suggested = suggestAnchors(model, suggestionRecord);
    if (!suggested.length) return;
    await patchModel(latest => {
      if (latest.id !== targetId) {
        setStatus('Model changed before suggestion was saved');
        return null;
      }
      return { anchors: suggested };
    }, { targetId });
  }, signal);
  suggestBox.append(suggestText, useSuggestBtn);
  section.append(suggestBox);

  const defaultMountBox = node('div', null, 'library-anchor-suggest');
  defaultMountBox.dataset.defaultMount = '';
  defaultMountBox.hidden = true;
  const useDefaultMountBtn = button('Use as mount point', 'use-default-mount', async () => {
    const record = getRecord(), frame = getFrame();
    if (!record || !getModel() || !frame || frame.id !== record.id) {
      setStatus('Wait for the model to load');
      return;
    }
    if (!fitsFirebox(record) || record.anchors?.some(a => a.kind === 'mount')
      || (record.anchors || []).length >= MAX_ANCHORS) return;
    const targetId = frame.id, mount = copyBackMount(frame);
    setPlacing(null);
    let placedId = null;
    await patchModel(latest => {
      const anchors = latest.anchors || [];
      if (latest.id !== targetId || !fitsFirebox(latest) || anchors.some(a => a.kind === 'mount')
        || anchors.length >= MAX_ANCHORS) return null;
      placedId = newAnchorId('mount', anchors);
      return { anchors: withAnchor(anchors, { ...mount, id: placedId, name: 'Mount', rotation_deg: rotationFromDir(mount.dir) }) };
    }, { targetId });
    if (placedId && getRecord()?.id === targetId && getRecord()?.anchors?.some(a => a.id === placedId)) {
      setSelectedId(placedId);
    }
  }, signal);
  defaultMountBox.append(node('p', 'Default mount: the back of the model as rotated. It faces into the fireplace.', 'place-muted'), useDefaultMountBtn);
  section.append(defaultMountBox);

  const listHost = node('div', null, 'library-anchor-list');
  listHost.dataset.anchorList = '';
  section.append(listHost);
  host.append(section);

  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && getPlacing()) {
      setPlacing(null);
    }
  }, { signal });

  const rowMap = new Map(); // id -> { kind, el, abort, sync(anchor, record, selected, inside) }
  let lastInsideKey = null, lastInsideModel = null;
  const insideById = new Map();
  let lastSuggestKey = null, lastSuggestModel = null, cachedSuggestions = [];

  function computeInside(record, model, frame) {
    const key = JSON.stringify([
      (record?.anchors || []).filter(a => a.kind === 'light').map(a => [a.id, a.at, a.glow_part]),
      record?.glow || [],
      frame?.id || null,
      frame?.fix || null,
      frame?.size || null,
    ]);
    if (model === lastInsideModel && key === lastInsideKey) return;
    lastInsideModel = model;
    lastInsideKey = key;
    insideById.clear();
    if (!model || !record || !frame || frame.id !== record.id) return;
    const skipParts = record.glow || [];
    for (const a of record.anchors || []) {
      if (a.kind !== 'light') continue;
      insideById.set(a.id, pointInside(model, copyPoint(frame, a.at), { skipParts:[...skipParts,...(a.glow_part ? [a.glow_part] : [])] }));
    }
  }

  function computeSuggestions(record, model, frame) {
    if (!model || !record || !frame || frame.id !== record.id || (record.anchors || []).length > 0) {
      lastSuggestKey = null;
      lastSuggestModel = null;
      cachedSuggestions = [];
      return cachedSuggestions;
    }
    const key = JSON.stringify([
      record.id, record.name || '', record.kind || '',
      record.glow || [], frame.fix || null, frame.size || null,
      (record.parts || []).map(p => [p.key, p.name]),
    ]);
    if (model !== lastSuggestModel || key !== lastSuggestKey) {
      lastSuggestModel = model;
      lastSuggestKey = key;
      cachedSuggestions = suggestAnchors(model, { ...record, id: frame.id, fix: frame.fix, size: frame.size });
    }
    return cachedSuggestions;
  }

  function createRow(initialAnchor) {
    const anchorId = initialAnchor.id;
    const kind = initialAnchor.kind;
    const rowAbort = new AbortController();
    const rs = rowAbort.signal;

    const el = node('div', null, 'library-anchor-row');
    el.dataset.anchorRow = anchorId;
    el.dataset.anchorKind = kind;
    el.setAttribute('aria-selected', 'false');

    const selectSelf = event => {
      if (event?.target?.closest?.('[data-action="delete-anchor"]')) return;
      if (getSelectedId() !== anchorId) setSelectedId(anchorId);
    };
    el.addEventListener('click', selectSelf, { signal: rs });
    el.addEventListener('focusin', selectSelf, { signal: rs });

    // Row header: editable name, kind label, Delete button.
    const head = node('div', null, 'library-anchor-head');
    const nameInput = node('input');
    nameInput.type = 'text';
    nameInput.maxLength = 60;
    nameInput.dataset.anchorField = 'name';
    nameInput.setAttribute('aria-label', `${KIND_LABELS[kind] || kind} anchor name`);
    nameInput.addEventListener('change', () => {
      const targetId = getRecord()?.id;
      if (!targetId) return;
      const nextName = nameInput.value.trim().slice(0, 60);
      patchModel(latest => {
        if (latest.id !== targetId) {
          setStatus('Model changed before anchor was updated');
          return null;
        }
        if (!(latest.anchors || []).some(a => a.id === anchorId)) return null;
        return { anchors: movedAnchor(latest.anchors, anchorId, { name: nextName }) };
      }, { targetId });
    }, { signal: rs });

    const kindBadge = node('span', KIND_LABELS[kind] || kind, 'library-anchor-kind');
    kindBadge.dataset.anchorKindLabel = '';

    const deleteBtn = button('Delete', 'delete-anchor', () => {
      const targetId = getRecord()?.id;
      if (!targetId) return;
      if (getSelectedId() === anchorId) setSelectedId(null);
      patchModel(latest => {
        if (latest.id !== targetId) {
          setStatus('Model changed before anchor was deleted');
          return null;
        }
        if (!(latest.anchors || []).some(a => a.id === anchorId)) return null;
        return { anchors: withoutAnchor(latest.anchors, anchorId) };
      }, { targetId });
    }, rs);
    deleteBtn.dataset.anchorDelete = anchorId;
    head.append(nameInput, kindBadge, deleteBtn);

    // X / Y / Z fields in inches (model frame, one decimal).
    const coordsRow = node('div', null, 'library-anchor-coords');
    const axisInputs = ['X', 'Y', 'Z'].map((axisName, axisIndex) => {
      const label = node('label', `${axisName} (in)`);
      const input = node('input');
      input.type = 'number';
      input.step = '0.1';
      input.dataset.anchorAxis = String(axisIndex);
      input.setAttribute('aria-label', `${axisName} position in inches`);
      input.addEventListener('change', () => {
        const inches = input.value.trim() ? Number(input.value) : NaN;
        const metres = Number.isFinite(inches) ? roundMetres(inches) : NaN;
        if (!Number.isFinite(metres) || Math.abs(metres) > MAX_COORD_M) {
          report(new Error('Enter a valid position in inches.'));
          sync();
          return;
        }
        const targetId = getRecord()?.id;
        if (!targetId) return;
        patchModel(latest => {
          if (latest.id !== targetId) {
            setStatus('Model changed before anchor was moved');
            return null;
          }
          const existing = (latest.anchors || []).find(a => a.id === anchorId);
          if (!existing) return null;
          const nextAt = [...existing.at];
          nextAt[axisIndex] = metres;
          return { anchors: movedAnchor(latest.anchors, anchorId, { at: nextAt }) };
        }, { targetId });
      }, { signal: rs });
      label.append(input);
      coordsRow.append(label);
      return input;
    });

    const rotationRow = node('div', null, 'library-anchor-coords');
    const rotationInputs = ['Pitch','Yaw','Roll'].map((name,i) => {
      const label = node('label', `${name} (degrees)`), input = node('input');
      input.type = 'number'; input.step = '1'; input.dataset.anchorRotation = String(i);
      input.setAttribute('aria-label', `${name} rotation in degrees`);
      input.addEventListener('change', () => {
        const value = input.value.trim() ? Number(input.value) : NaN;
        if (!Number.isFinite(value)) { report(new Error('Enter a finite rotation in degrees.')); sync(); return; }
        const targetId = getRecord()?.id;
        if (!targetId) return;
        patchModel(latest => {
          if (latest.id !== targetId) return null;
          const anchor = latest.anchors?.find(a => a.id === anchorId); if (!anchor) return null;
          const rotation_deg = anchorRotation(anchor); rotation_deg[i] = value;
          return {anchors:movedAnchor(latest.anchors,anchorId,{rotation_deg:normalizeRotation(rotation_deg)})};
        }, {targetId});
      }, {signal:rs});
      label.append(input); rotationRow.append(label); return input;
    });

    // Quick directions retain the displayed copy frame, including its turn fix.
    const dirRow = node('div', null, 'editor-actions library-anchor-dirs');
    dirRow.setAttribute('role', 'group');
    dirRow.setAttribute('aria-label', 'Anchor direction');
    const dirButtons = DIRECTION_PRESETS.map(([key, label, vec]) => {
      const btn = button(label, `anchor-dir-${key}`, () => {
        const record = getRecord();
        const frame = getFrame() || record;
        if (!record || !frame || frame.id !== record.id) {
          setStatus('Wait for the model to load');
          return;
        }
        const targetId = frame.id;
        const dir = modelDir(frame, vec);
        patchModel(latest => {
          if (latest.id !== targetId) {
            setStatus('Model changed before anchor direction was saved');
            return null;
          }
          if (!(latest.anchors || []).some(a => a.id === anchorId)) return null;
          return { anchors: movedAnchor(latest.anchors, anchorId, { rotation_deg:rotationFromDir(dir) }) };
        }, { targetId });
      }, rs);
      btn.dataset.anchorDir = key;
      btn.setAttribute('aria-pressed', 'false');
      dirRow.append(btn);
      return [key, vec, btn];
    });

    const positionTitle=node('h4','Position (inches)'), rotationTitle=node('h4','Rotation (degrees)');
    el.append(head, positionTitle, coordsRow, rotationTitle, rotationRow, dirRow);

    let lineInput=null,lineCoords=null,toInputs=[];
    if(kind==='effect' && initialAnchor.effect==='fire') {
      dirRow.hidden=true;
      const lineLabel=node('label','Line');lineInput=node('input');lineInput.type='checkbox';lineInput.setAttribute('aria-label','Line');lineLabel.prepend(lineInput);el.append(lineLabel);
      const patchFire=make=>{const targetId=getRecord()?.id;if(!targetId)return;return patchModel(latest=>{
        if(latest.id!==targetId)return null;
        const a=latest.anchors?.find(a=>a.id===anchorId);if(!a)return null;
        return {anchors:movedAnchor(latest.anchors,anchorId,make(a))};
      },{targetId});};
      lineInput.addEventListener('change',()=>patchFire(a=>({to:lineInput.checked?a.at.map((v,i)=>v+(i===0?.3048:0)):null})),{signal:rs});
      lineCoords=node('div',null,'library-anchor-coords');el.append(lineCoords);
      toInputs=['X','Y','Z'].map((axis,i)=>{
        const label=node('label',`To ${axis} (in)`),input=node('input');input.type='number';input.step='0.1';input.setAttribute('aria-label',`To ${axis} position in inches`);
        input.addEventListener('change',()=>{
          const v=input.value.trim()?roundMetres(Number(input.value)):NaN;
          if(!Number.isFinite(v)||Math.abs(v)>MAX_COORD_M){report(new Error('Enter a valid position in inches.'));sync();return;}
          patchFire(a=>{const to=[...(a.to||a.at)];to[i]=v;return {to};});
        },{signal:rs});label.append(input);lineCoords.append(label);return input;
      });
    }

    // Light-specific controls: Spot toggle, Cone angle (10-160), Share (> 0), inside warning.
    let shapeInput = null, areaControls = null, lineControls = null, glowSelect = null, glowPick = null, sizeInputs = [], endInputs = [], widthInput = null;
    let spotInput = null, coneWrap = null, coneInput = null, shareInput = null, warningEl = null;
    if (kind === 'light') {
      const lightOpts = node('div', null, 'library-anchor-light-opts');
      const patchLight = make => {
        const targetId = getRecord()?.id; if (!targetId) return;
        return patchModel(latest => {
          if (latest.id !== targetId) return null;
          const a = latest.anchors?.find(a => a.id === anchorId); if (!a) return null;
          return {anchors:movedAnchor(latest.anchors,anchorId,make(a))};
        }, {targetId});
      };
      const shapeLabel = node('label', 'Shape'); shapeInput = node('select'); shapeInput.setAttribute('aria-label','Light shape');
      for (const [value,text] of [['point','Point'],['spot','Spot'],['area','Area'],['line','Line']]) {
        const option = node('option',text); option.value=value; shapeInput.append(option);
      }
      shapeInput.addEventListener('change',()=>{
        const shape=shapeInput.value;
        patchLight(a=>({shape, cone_deg:shape==='spot'?(a.cone_deg ?? 60):null,
          size:shape==='area'?(a.size || [.5,.3]):null,
          to:shape==='line'?(a.to || a.at.map((v,i)=>v+(i===0?.3048:0))):null,
          glow_part:shape==='area'?a.glow_part:null}));
      },{signal:rs});
      shapeLabel.append(shapeInput); lightOpts.append(shapeLabel);
      areaControls=node('div',null,'library-anchor-coords');
      sizeInputs=['Width','Height'].map((name,i)=>{
        const label=node('label',`${name} (in)`), input=node('input'); input.type='number';input.step='0.1';
        input.min=String(metresToInches(.01));input.max=String(metresToInches(5));input.setAttribute('aria-label',`${name} in inches`);
        input.addEventListener('change',()=>{
          const v=input.value.trim()?roundMetres(Number(input.value)):NaN;
          if(!Number.isFinite(v)||v<.01||v>5){report(new Error('Area size must be from 0.01 to 5 metres.'));sync();return;}
          patchLight(a=>{const size=[...(a.size || [.5,.3])];size[i]=v;return {size};});
        },{signal:rs});label.append(input);areaControls.append(label);return input;
      });
      const glowLabel=node('label','Glow part');glowSelect=node('select');glowSelect.setAttribute('aria-label','Glow part');
      glowSelect.addEventListener('change',()=>{const glow_part=glowSelect.value || null;patchLight(()=>({glow_part}));},{signal:rs});glowLabel.append(glowSelect);
      glowPick=button('Pick part','pick-anchor-glow',()=>setPlacing(getPlacing()===`glow:${anchorId}`?null:`glow:${anchorId}`),rs);
      areaControls.append(glowLabel,glowPick);
      lineControls=node('div',null,'library-anchor-coords');
      lineControls.append(node('h4','End point (inches)'));
      endInputs=['X','Y','Z'].map((name,i)=>{
        const label=node('label',`End ${name} (in)`),input=node('input');input.type='number';input.step='0.1';input.setAttribute('aria-label',`End ${name} in inches`);
        input.addEventListener('change',()=>{
          const v=input.value.trim()?roundMetres(Number(input.value)):NaN;
          if(!Number.isFinite(v)||Math.abs(v)>MAX_COORD_M){report(new Error('Enter a valid position in inches.'));sync();return;}
          patchLight(a=>{const to=[...(a.to||a.at)];to[i]=v;return {to};});
        },{signal:rs});label.append(input);lineControls.append(label);return input;
      });
      const widthLabel=node('label','Width (in)');widthInput=node('input');widthInput.type='number';widthInput.min='.25';widthInput.max='2';widthInput.step='.05';widthInput.setAttribute('aria-label','Line width in inches');
      widthInput.value=initialAnchor.width_in ?? .5;
      widthInput.addEventListener('change',()=>{
        const v=Number(widthInput.value);if(!Number.isFinite(v)||v<.25||v>2){report(new Error('Line width must be from 0.25 to 2 inches.'));sync();return;}
        patchLight(()=>({width_in:v}));
      },{signal:rs});widthLabel.append(widthInput);lineControls.append(widthLabel);

      const spotLabel = node('label', 'Spot', 'library-anchor-spot');
      spotInput = node('input');
      spotInput.type = 'checkbox';
      spotInput.dataset.anchorSpot = '';
      spotInput.setAttribute('aria-label', 'Spot light');
      spotInput.addEventListener('change', () => {
        const targetId = getRecord()?.id;
        if (!targetId) return;
        const coneDeg = spotInput.checked ? 60 : null;
        patchModel(latest => {
          if (latest.id !== targetId) {
            setStatus('Model changed before anchor was updated');
            return null;
          }
          if (!(latest.anchors || []).some(a => a.id === anchorId)) return null;
          return { anchors: movedAnchor(latest.anchors, anchorId, { shape:coneDeg==null?'point':'spot', cone_deg: coneDeg }) };
        }, { targetId });
      }, { signal: rs });
      spotLabel.prepend(spotInput);

      coneWrap = node('label', 'Cone (°)', 'library-anchor-cone');
      coneInput = node('input');
      coneInput.type = 'number';
      coneInput.min = '10';
      coneInput.max = '160';
      coneInput.step = '1';
      coneInput.dataset.anchorCone = '';
      coneInput.setAttribute('aria-label', 'Spot cone angle in degrees');
      coneInput.addEventListener('change', () => {
        const deg = Number(coneInput.value);
        if (!Number.isFinite(deg) || deg < 10 || deg > 160) {
          report(new Error('Cone angle must be from 10 to 160 degrees.'));
          sync();
          return;
        }
        const targetId = getRecord()?.id;
        if (!targetId) return;
        patchModel(latest => {
          if (latest.id !== targetId) {
            setStatus('Model changed before anchor was updated');
            return null;
          }
          if (!(latest.anchors || []).some(a => a.id === anchorId)) return null;
          return { anchors: movedAnchor(latest.anchors, anchorId, { cone_deg: deg }) };
        }, { targetId });
      }, { signal: rs });
      coneWrap.append(coneInput);

      const shareWrap = node('label', 'Share', 'library-anchor-share');
      shareInput = node('input');
      shareInput.type = 'number';
      shareInput.min = '0.1';
      shareInput.max = '1000';
      shareInput.step = '0.1';
      shareInput.dataset.anchorShare = '';
      shareInput.setAttribute('aria-label', 'Light share');
      shareInput.addEventListener('change', () => {
        const val = Number(shareInput.value);
        if (!Number.isFinite(val) || val <= 0 || val > 1000) {
          report(new Error('Share must be above 0 and at most 1000.'));
          sync();
          return;
        }
        const targetId = getRecord()?.id;
        if (!targetId) return;
        patchModel(latest => {
          if (latest.id !== targetId) {
            setStatus('Model changed before anchor was updated');
            return null;
          }
          if (!(latest.anchors || []).some(a => a.id === anchorId)) return null;
          return { anchors: movedAnchor(latest.anchors, anchorId, { share: val }) };
        }, { targetId });
      }, { signal: rs });
      shareWrap.append(shareInput);

      lightOpts.append(spotLabel, coneWrap, shareWrap);

      warningEl = node(
        'p',
        'This light point is inside the model. Light will be blocked unless the part around it glows.',
        'library-anchor-warning',
      );
      warningEl.dataset.anchorInsideWarning = '';
      warningEl.hidden = true;

      el.append(lightOpts, areaControls, lineControls, warningEl);
    }

    function syncRow(anchor, record, selected, inside) {
      el.classList.toggle('is-selected', !!selected);
      el.setAttribute('aria-selected', String(!!selected));
      if (document.activeElement !== nameInput) nameInput.value = anchor.name || '';
      const at = anchor.at || [0, 0, 0];
      positionTitle.hidden=coordsRow.hidden=rotationTitle.hidden=rotationRow.hidden=!selected;
      const rotation = anchorRotation(anchor);
      rotationInputs.forEach((input,i)=>{if(document.activeElement!==input)input.value=String(Math.round(rotation[i]*1e6)/1e6);});
      axisInputs.forEach((input, i) => {
        if (document.activeElement !== input) input.value = formatInches(at[i]);
      });
      const currentCopyDir = copyDir(record, anchor.dir || DIRECTIONS.down);
      for (const [, vec, btn] of dirButtons) {
        btn.setAttribute('aria-pressed', String(currentCopyDir.dot(vec) > 0.999));
      }
      if(lineInput){lineInput.checked=!!anchor.to;lineCoords.hidden=!anchor.to;toInputs.forEach((input,i)=>{if(document.activeElement!==input)input.value=formatInches((anchor.to||anchor.at)[i]);});}
      if (kind === 'light') {
        const shape=lightShape(anchor), isSpot=shape==='spot';
        shapeInput.value=shape;
        if(document.activeElement!==widthInput)widthInput.value=String(anchor.width_in ?? .5);
        areaControls.hidden=shape!=='area';lineControls.hidden=shape!=='line';
        spotInput.parentElement.hidden=!['point','spot'].includes(shape);
        sizeInputs.forEach((input,i)=>{if(document.activeElement!==input)input.value=formatInches((anchor.size||[.5,.3])[i]);});
        endInputs.forEach((input,i)=>{if(document.activeElement!==input)input.value=formatInches((anchor.to||anchor.at)[i]);});
        const parts=[{key:'',name:'None'},...(getRecord()?.parts || [])];
        if(glowSelect.dataset.parts!==JSON.stringify(parts)){
          glowSelect.replaceChildren();for(const p of parts){const option=node('option',p.name || p.key);option.value=p.key;glowSelect.append(option);}glowSelect.dataset.parts=JSON.stringify(parts);
        }
        glowSelect.value=anchor.glow_part || '';glowPick.setAttribute('aria-pressed',String(getPlacing()===`glow:${anchorId}`));
        spotInput.checked = isSpot;
        coneWrap.hidden = !isSpot;
        if (document.activeElement !== coneInput) coneInput.value = String(anchor.cone_deg ?? 60);
        if (document.activeElement !== shareInput) shareInput.value = String(anchor.share ?? 1);
        warningEl.hidden = !inside;
      }
    }

    return { kind, el, abort: rowAbort, sync: syncRow };
  }

  function sync() {
    const record = getRecord();
    const model = getModel();
    const frame = getFrame();
    const modelReady = !!(model && record && frame && frame.id === record.id);
    const anchors = record?.anchors || [];
    const placing = getPlacing();
    const selectedId = getSelectedId();

    const hasMount = anchors.some(a => a.kind === 'mount');
    const atLimit = anchors.length >= MAX_ANCHORS;
    defaultMountBox.hidden = !anchors.length || !fitsFirebox(record) || hasMount;
    useDefaultMountBtn.disabled = !modelReady || atLimit;
    useDefaultMountBtn.title = !modelReady ? 'Wait for the model to load'
      : atLimit ? `At most ${MAX_ANCHORS} anchors per model` : '';
    addLightBtn.disabled = !modelReady || atLimit;
    addLightBtn.title = !modelReady
      ? 'Wait for the model to load'
      : atLimit ? `At most ${MAX_ANCHORS} anchors per model` : '';
    addLightBtn.setAttribute('aria-pressed', String(placing === 'light'));
    addFireBtn.disabled=!modelReady||atLimit;addFireBtn.title=addLightBtn.title;addFireBtn.setAttribute('aria-pressed',String(placing==='fire'));

    addMountBtn.disabled = !modelReady || (atLimit && !hasMount);
    addMountBtn.title = !modelReady
      ? 'Wait for the model to load'
      : hasMount
        ? 'Replaces the existing mount point'
        : atLimit ? `At most ${MAX_ANCHORS} anchors per model` : '';
    addMountBtn.setAttribute('aria-pressed', String(placing === 'mount'));

    placingBar.hidden = !placing;
    if (placing) {
      placingText.textContent = placing.startsWith('glow:') ? 'Click the model part that lights up' : placing === 'mount'
        ? 'Click the model to place the mount point'
        : placing==='fire'?'Click the model to place the fire point':'Click the model to place the light point';
    }

    computeSuggestions(record, model, frame);
    suggestBox.hidden = anchors.length > 0;
    useSuggestBtn.disabled = !modelReady;

    computeInside(record, model, frame);

    const activeIds = new Set(anchors.map(a => a.id));
    for (const [id, entry] of [...rowMap.entries()]) {
      if (!activeIds.has(id)) {
        entry.abort.abort();
        entry.el.remove();
        rowMap.delete(id);
      }
    }

    const desiredEls = [];
    transformBar.hidden=!selectedId;
    for (const anchor of anchors) {
      let entry = rowMap.get(anchor.id);
      if (entry && entry.kind !== anchor.kind) {
        entry.abort.abort();
        entry.el.remove();
        rowMap.delete(anchor.id);
        entry = null;
      }
      if (!entry) {
        entry = createRow(anchor);
        rowMap.set(anchor.id, entry);
      }
      entry.sync(anchor, modelReady ? frame : record, selectedId === anchor.id, !!insideById.get(anchor.id));
      desiredEls.push(entry.el);
    }

    // Only touch DOM order if needed so focused elements stay focused.
    const curChildren = Array.from(listHost.children);
    const sameOrder = curChildren.length === desiredEls.length
      && desiredEls.every((el, i) => curChildren[i] === el);
    if (!sameOrder) {
      for (let i = 0; i < desiredEls.length; i++) {
        const el = desiredEls[i];
        const at = listHost.children[i];
        if (at !== el) listHost.insertBefore(el, at || null);
      }
    }
  }

  function dispose() {
    for (const entry of rowMap.values()) {
      entry.abort.abort();
      entry.el.remove();
    }
    rowMap.clear();
  }

  signal?.addEventListener('abort', dispose, { once: true });

  return {
    sync,
    getSuggested: () => {
      const record = getRecord();
      return (record?.anchors || []).length === 0 ? cachedSuggestions : [];
    },
    dispose,
  };
}
