import { HALVED_LOOK, lookSizeWarning } from '../prepare_look.js';
import { copyLook, lookKey } from '../model_looks.js';
import { drawCount, LOOK_REASONS, lowLookControls, textureSize } from '../low_look_controls.js';
import { LOOK_DEFAULTS } from '../model_parts.js';
import { node } from './properties.js';

export function mergedModelPlan(record, kit) {
  const copy = {asset:record.id, host:{}, piece:{}};
  const planned = copyLook(copy, record, undefined, {}, kit);
  const hasBump = planned.hasBump ?? (planned.reason === 'keep_materials'
    && copyLook({...copy, piece:{keep_materials:false}}, record, undefined, {}, kit).hasBump);
  return {...planned, hasBump,
    key:planned.look ? lookKey(planned.look) : null};
}

function mb(bytes, approx = '') {
  const size = bytes / (1024 * 1024);
  return size < 0.1 ? 'under 0.1 MB' : `${approx}${Number(size.toPrecision(2))} MB`;
}

export function mergedCost({reason, preview}) {
  if (reason) return LOOK_REASONS[reason];
  if (!preview) return 'Press Merged above the model to see its cost.';
  const {info, bytes} = preview;
  const warning = lookSizeWarning(bytes.byteLength);
  if (warning) return warning;
  return `${drawCount(info.draws)} instead of ${info.originalDraws.toLocaleString()} · ${textureSize(info)}`
    + ` · ${mb(info.textureBytes, 'about ')} of texture memory · ${mb(bytes.byteLength)} file`
    + (info.halved ? `. ${HALVED_LOOK}` : '');
}

export function mountMergedModel({record, plan, result, save, report, signal}) {
  const section = node('section', null, 'library-map');
  section.dataset.mergedModel = '';
  section.append(node('h3', 'Merged model (Low)'),
    node('p', 'Low draws this model as one mesh with one texture, so it costs fewer draws.', 'place-muted'));
  const row = node('fieldset', null, 'library-lod-row');
  section.append(row);
  const update = lowLookControls({host:row, report, signal,
    save:(field,value) => save(latest => (latest[field] ?? LOOK_DEFAULTS[field]) === value
      ? null : {[field]:value})});
  const cost = node('p', '', 'place-muted'), bump = node('p', '', 'place-muted');
  cost.dataset.lookCost = '';
  cost.setAttribute('aria-live', 'polite');
  section.append(cost, bump);
  const sync = () => {
    const planned = plan(), preview = result(planned.key);
    update({piece:record(), hasBump:planned.hasBump, reason:planned.reason});
    cost.textContent = mergedCost({reason:planned.reason, preview});
    bump.hidden = !planned.hasBump || !preview;
    bump.textContent = bump.hidden ? '' : `Bump detail adds ${mb(preview.info.width * preview.info.height * 4 * 4 / 3, 'about ')} of texture memory.`;
  };
  sync();
  return {section, sync};
}
