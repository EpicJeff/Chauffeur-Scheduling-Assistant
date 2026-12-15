import { headClearance, railingStretches } from '../twin_stairs.js';
import { HEADROOM_FT } from '../twin_ceilings.js';

export function stairClearanceField(building, stair) {
  const value = stair.from && stair.to ? headClearance(building, stair) : Infinity;
  return { value, warning: value < HEADROOM_FT - 1e-7, format: height => {
    if (!Number.isFinite(height)) return 'Unobstructed';
    const inches = Math.round(height * 12);
    return `${Math.floor(inches / 12)} ft ${inches % 12} in`;
  } };
}

// Same plain label/select fields as porch_foundation_shelf; shared by Add and selection.
export function stairShelf(host, stair, building, { canEdit, change, report }) {
  const section = document.createElement('section'); host.append(section);
  const from = building.levels.find(l => l.id === stair.level);
  const targets = building.levels.filter(l => l.elevation > from.elevation).sort((a, b) => a.elevation - b.elevation);
  const target = stair.to_level || targets.find(l => l.elevation === stair.rise_to)?.id || '';
  let railing = stair.railing ? {look: 'wood_spindles', left: 'auto', right: 'auto', guard: true, ...stair.railing}
    : {look: 'posts', left: ['left', 'both'].includes(stair.rail) ? 'open' : 'none',
      right: ['right', 'both'].includes(stair.rail) ? 'open' : 'none', guard: false};
  const stretches = stair.from && stair.to ? railingStretches(building, {...stair, railing: {...railing, left: 'auto', right: 'auto'}}) : null;
  const sides = side => [[ 'auto', railing[side] === 'auto' && stretches?.[side]?.length
    ? `Auto: ${stretches[side].filter((s, i, runs) => i === 0 || s.kind !== runs[i - 1].kind).map(s => s.kind).join(', then ')}` : 'Auto'],
    ['wall', 'Wall handrail'], ['open', 'Balustrade'], ['none', 'None']];
  for (const [field, title, choices, value] of [
    ['width', 'Width (ft)', null, stair.width ?? 3],
    ['to_level', 'To level', [...(!target ? [['', `Height ${stair.rise_to} ft`]] : []), ...targets.map(l => [l.id, l.name || l.id])], target],
    ['style', 'Style', ['closed', 'solid', 'open'], stair.style || 'solid'],
    ['opening', 'Opening above', [['headroom', 'Head clearance'], ['full', 'Full length']], stair.opening || 'full'],
    ['ceiling', 'Ceiling', ['flat', 'sloped'], stair.ceiling || 'flat'],
    ['look', 'Railing', [['posts', 'Simple posts'], ['wood_spindles', 'Wood spindles'], ['metal_spindles', 'Metal spindles'], ['knee_wall', 'Knee wall']], railing.look],
    ['left', 'Left side', sides('left'), railing.left],
    ['right', 'Right side', sides('right'), railing.right],
    ['guard', 'Guard upstairs', [['true', 'On'], ['false', 'Off']], railing.guard],
  ]) {
    const label = document.createElement('label'); label.textContent = title;
    const input = document.createElement(choices ? 'select' : 'input');
    if (choices) for (const choice of choices) {
      const [value, text] = Array.isArray(choice) ? choice : [choice, choice[0].toUpperCase() + choice.slice(1)];
      const option = document.createElement('option'); option.value = value; option.textContent = text; input.append(option);
    } else { input.type = 'number'; input.min = '2'; input.max = '8'; input.step = 'any'; }
    input.value = String(value); input.setAttribute('aria-label', title); input.disabled = !canEdit(); label.append(input); section.append(label);
    if (field === 'left' || field === 'right') input.setAttribute('title', 'Left is your left hand walking up the stairs.');
    input.addEventListener('change', () => {
      if (!canEdit()) return;
      const value = field === 'width' ? Number(input.value) : input.value;
      if (field === 'width' && (!input.value.trim() || !Number.isFinite(value) || value < 2 || value > 8)) {
        report(new Error('Choose a stair width from 2 to 8 ft.')); return;
      }
      if (field === 'to_level' && !value) return;
      Promise.resolve().then(() => {
        if (!canEdit()) return;
        if (['look', 'left', 'right', 'guard'].includes(field)) {
          const previous = railing;
          const next = {...railing, [field]: field === 'guard' ? value === 'true' : value};
          railing = next;
          return Promise.resolve(change('railing', next)).catch(error => {
            if (railing === next) railing = previous;
            throw error;
          });
        }
        return change(field, value);
      }).catch(report);
    });
  }
  if (stair.from && stair.to) {
    const field = stairClearanceField(building, stair), label = document.createElement('label'), output = document.createElement('output');
    label.textContent = 'Head clearance'; output.setAttribute('aria-label', 'Head clearance'); output.textContent = field.format(field.value);
    output.classList.toggle('editor-warning', field.warning); label.append(output); section.append(label);
  }
}
