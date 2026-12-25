import { copyLook, copyLookKit, LOOK_VERSION, modelCopies, planLooks } from '../model_looks.js';
import { cachedModelRecord, modelRecord, base } from '../twin_library.js';
import { drawCount, LOOK_REASONS, lowLookControls, textureSize } from '../low_look_controls.js';
import { node } from '../library_page/properties.js';

export function drawCopyOnLow(host, record, {getPlan, getKit, getPiece = () => record.piece, canEdit, save, report, ownSlot = () => {}}) {
  const kind = record.kind === 'fireplaces' ? 'yard_fireplace' : record.kind;
  const findCopy = (plan, kit) => modelCopies(plan, kit).find(copy => copy.host.kind === kind
    && copy.host.id === record.piece.id && copy.host.building === record.building?.id
    && (record.porchId == null || copy.host.porch === record.porchId));
  const initial = findCopy(getPlan(), getKit());
  if (!initial) return;
  const {asset} = initial;
  const details = node('details');
  details.dataset.copyOnLow = '';
  details.dataset.keepPlace = 'on-low';
  const status = node('p', '', 'place-muted');
  status.setAttribute('aria-live', 'polite');
  details.append(node('summary', 'On Low'));
  const life = new AbortController(), {signal} = life;
  let model = cachedModelRecord(asset, getKit()), stored, request, failed = false;
  const update = lowLookControls({host:details, copy:true, signal, report, save:async (field,value) => {
    await save({[field]:value});
    refresh();
  }});
  details.append(status);
  host.append(details);

  function refresh() {
    const plan = getPlan(), kit = getKit(), copy = findCopy(plan, kit);
    details.hidden = copy?.asset !== asset;
    if (details.hidden) return;
    const piece = getPiece() || copy.piece, effectiveKit = copyLookKit(plan, kit, copy);
    const result = copyLook({...copy,piece}, model, undefined, plan, effectiveKit);
    const hasBump = result.hasBump ?? (result.reason === 'keep_materials'
      && copyLook({...copy,piece:{...piece,keep_materials:false}}, model, undefined, plan, effectiveKit).hasBump);
    const autoBump = model?.normal_maps == null && copyLook({
      ...copy,piece:{...piece,normal_maps:null,keep_materials:false},
    }, model, undefined, plan, effectiveKit).look?.normals;
    update({piece,model:model || {},hasBump,autoBump,reason:result.reason,editable:canEdit() && !!model});
    if (!details.open) return;
    if (result.reason) { status.textContent = LOOK_REASONS[result.reason]; return; }
    const planned = planLooks(plan,{kit,records:{[asset]:model}});
    const key = planned.byCopy.get(copy.id), winner = planned.looks.get(key);
    const row = stored?.[key], density = winner?.density;
    const otherCopy = winner && planned.sources.get(key)?.copy.id !== copy.id;
    const original = row?.original_draws ?? `about ${model.parts.length}`;
    status.textContent = row ? `Merged: ${drawCount(row.draws)} instead of ${original}, ${textureSize(row)}`
      : failed ? 'The saved model looks could not be read.'
      : !stored && request ? 'Reading saved model looks…' : 'Will be prepared after Publish';
    if (otherCopy && density !== result.look.density)
      status.textContent += ` · Uses ${density === 'auto' ? 'Auto' : density}, asked for by another copy`;
    else if (otherCopy && winner.scale > result.look.scale)
      status.textContent += ' · Uses the resolution needed by another, larger copy';
  }
  async function read() {
    if (!details.open || signal.aborted) return;
    request?.abort();
    const turn = new AbortController();
    request = turn;
    failed = false;
    refresh();
    try {
      const response = await fetch(base() + 'api/house/looks', {signal:turn.signal,cache:'no-cache'});
      if (!response.ok) throw new Error();
      const body = await response.json();
      if (turn.signal.aborted) return;
      if (body.version !== LOOK_VERSION || !body.looks) throw new Error();
      stored = body.looks;
    } catch {
      if (turn.signal.aborted) return;
      stored = null;
      failed = true;
    } finally {
      if (request === turn) { request = null; refresh(); }
    }
  }
  function refreshModel(force = false) {
    modelRecord(asset, {refresh:force}).then(next => {
      if (!signal.aborted) { model = next; refresh(); }
    }).catch(() => { if (!signal.aborted) refresh(); });
  }
  details.addEventListener('toggle', () => {
    if (details.open) { refreshModel(true); read(); }
    else request?.abort();
  }, {signal});
  document.addEventListener('twin-looks-changed', read, {signal});
  document.addEventListener('chf-twin-update', () => {
    if (details.open) { refreshModel(true); read(); }
  }, {signal});
  document.addEventListener('visibilitychange', () => { if (!document.hidden) read(); }, {signal});
  ownSlot({refresh() { refresh(); refreshModel(); }, dispose() {
    life.abort();
    request?.abort();
    request = null;
  }});
  refresh();
  refreshModel();
}
