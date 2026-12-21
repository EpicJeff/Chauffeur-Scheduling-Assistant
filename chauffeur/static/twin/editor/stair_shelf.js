import { headClearance, railingStretches, fitStairWidth } from '../twin_stairs.js';
import { HEADROOM_FT } from '../twin_ceilings.js';
import { stairShape, stairTurn, stairShapePath } from '../stair_path.js';
import { stairProblem } from './local_ops.js';

export function stairClearanceField(building, stair) {
  const value = stair.from && stair.to ? headClearance(building, stair) : Infinity;
  return { value, warning: value < HEADROOM_FT - 1e-7, format: height => {
    if (!Number.isFinite(height)) return 'Unobstructed';
    const inches = Math.round(height * 12);
    return `${Math.floor(inches / 12)} ft ${inches % 12} in`;
  } };
}

// Same plain label/select fields as porch_foundation_shelf; shared by Add and selection.
export function stairShelf(host, stair, building, { canEdit, change, report, draft = false }) {
  const section = document.createElement('section'); host.append(section);
  const from = building.levels.find(l => l.id === stair.level);
  const targets = building.levels.filter(l => l.elevation > from.elevation).sort((a, b) => a.elevation - b.elevation);
  const target = stair.to_level || targets.find(l => l.elevation === stair.rise_to)?.id || '';
  let current=stair;
  let widthInput, autoInput;
  const shapeInputs={};
  const refreshShape=()=>{
    const shape=stairShape(current),input=shapeInputs.shape;
    if (!input) return;
    input.querySelector('option[value="custom"]')?.remove();
    if (shape==='custom') { const option=document.createElement('option');option.value='custom';option.textContent='Custom';input.append(option); }
    input.value=shape;shapeInputs.turn.value=stairTurn(current);shapeInputs.turn.parentElement.hidden=!['L','U'].includes(shape);
    if (autoInput) {
      autoInput.checked=!!current.width_auto;
      autoInput.disabled=!canEdit()||shape!=='straight';
      autoInput.title=shape!=='straight'?'Auto width works on straight stairs only.':!canEdit()?'Editing is unavailable.':'';
      autoInput.parentElement.title=autoInput.title;
      autoInput.parentElement.style.color=autoInput.disabled?'var(--editor-muted)':'';
      widthInput.value=String(current.width??3);
    }
  };
  let railing = stair.railing ? {look: 'wood_spindles', left: 'auto', right: 'auto', guard: true, ...stair.railing}
    : {look: 'posts', left: ['left', 'both'].includes(stair.rail) ? 'open' : 'none',
      right: ['right', 'both'].includes(stair.rail) ? 'open' : 'none', guard: false};
  const stretches = stair.from && stair.to ? railingStretches(building, {...stair, railing: {...railing, left: 'auto', right: 'auto'}}) : null;
  const sides = side => [[ 'auto', railing[side] === 'auto' && stretches?.[side]?.length
    ? `Auto: ${stretches[side].filter((s, i, runs) => i === 0 || s.kind !== runs[i - 1].kind).map(s => s.kind).join(', then ')}` : 'Auto'],
    ['wall', 'Wall handrail'], ['open', 'Balustrade'], ['none', 'None']];
  for (const [field, title, choices, value] of [
    ['width', 'Width (ft)', null, stair.width ?? 3],
    ['shape', 'Shape', [['straight','Straight'],['L','L'],['U','U']], stairShape(stair)],
    ['turn', 'Turn', [['left','Left'],['right','Right']], stairTurn(stair)],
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
    if (field==='width') {
      widthInput=input;
      const autoLabel=document.createElement('label');autoLabel.textContent='Auto';autoLabel.className='editor-material-line';
      autoInput=document.createElement('input');autoInput.type='checkbox';autoInput.setAttribute('aria-label','Auto width');
      const row=document.createElement('div');row.className='editor-actions';
      input.style.width='5rem';autoLabel.append(autoInput);row.append(label,autoLabel);section.append(row);
      autoInput.addEventListener('change',()=>{
        if(!canEdit()||stairShape(current)!=='straight'){refreshShape();return;}
        const enabled=autoInput.checked,previous=current;
        if(!draft)current={...current};
        if(enabled){current.width_auto=true;Object.assign(current,fitStairWidth(building,current)||{});}
        else delete current.width_auto;
        refreshShape();
        const next=current;
        Promise.resolve().then(()=>change('width',enabled?'auto':Number(widthInput.value))).catch(error=>{
          if(!draft&&current===next)current=previous;refreshShape();report(error);
        });
      });
    }
    if (['shape','turn'].includes(field)) {
      shapeInputs[field]=input;input.disabled=draft||!canEdit();
      if (draft) input.title='Click turns while drawing to make an L or U.';
      else if (field==='turn') input.title='Left is your left hand walking up the stairs.';
      input.addEventListener('change',()=>{
        if (draft||!canEdit()) { refreshShape();return; }
        const shape=shapeInputs.shape.value,turn=shapeInputs.turn.value;
        const path=stairShapePath(current,shape,turn,from.elevation);
        if (!path) { refreshShape();return; }
        const extra=shape==='straight'?{from:path[0],to:path.at(-1)}:{};
        const next={...current,from:path[0],to:path.at(-1),path:shape==='straight'?null:path};
        if(shape!=='straight')delete next.width_auto;
        const problem=stairProblem(building,next,building);
        if (problem) { refreshShape();report(new Error(problem));return; }
        const previous=current;current=next;
        Promise.resolve().then(()=>{
          if (!canEdit()) { if(current===next)current=previous;refreshShape();return; }
          return change('path',next.path,extra);
        }).catch(error=>{
          if (current===next)current=previous;refreshShape();report(error);
        });
        refreshShape();
      });
      continue;
    }
    if (field === 'left' || field === 'right') input.setAttribute('title', 'Left is your left hand walking up the stairs.');
    input.addEventListener('change', () => {
      if (!canEdit()) return;
      const value = field === 'width' ? Number(input.value) : input.value;
      if (field === 'width' && (!input.value.trim() || !Number.isFinite(value) || value < 2 || value > 8)) {
        report(new Error('Choose a stair width from 2 to 8 ft.')); return;
      }
      if (field === 'to_level' && !value) return;
      const previous=current;
      if(field==='width'){
        if(draft){current.width=value;delete current.width_auto;}
        else {current={...current,width:value};delete current.width_auto;}
        refreshShape();
      }
      const next=current;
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
      }).catch(error=>{
        if(field==='width'&&!draft&&current===next)current=previous;
        refreshShape();report(error);
      });
    });
  }
  refreshShape();
  if (stair.from && stair.to) {
    const field = stairClearanceField(building, stair), label = document.createElement('label'), output = document.createElement('output');
    label.textContent = 'Head clearance'; output.setAttribute('aria-label', 'Head clearance'); output.textContent = field.format(field.value);
    output.classList.toggle('editor-warning', field.warning); label.append(output); section.append(label);
  }
  return { refreshShape };
}
