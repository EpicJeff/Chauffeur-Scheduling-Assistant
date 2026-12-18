"""Three metered, resumable foreground calls to draft a household twin."""
from copy import deepcopy
import json
import logging
import math
import os
from pathlib import Path
import re
import threading
import uuid

from services import (ha_api, model_pools, storage, twin_compose, twin_cost,
                      twin_library, twin_plan, twin_store)


_RULES = """
All lengths and coordinates are in feet (units: ft); roof pitch is rise per 12.
Axes: x left to right seen from the front, y from the front wall to the rear,
z up. Points [x,y] are horizontal; elevation, sill and head describe z.
return only what the drawings show; omit what you cannot read
Return only the requested JSON fragment, with no prose or Markdown.
"""

BUILDING_PROMPT = """Read the drawing pages and return {"buildings": [...]}.
Each building uses this schema (optional details may be omitted):
{
  "id": "building_id", "name": "Building name", "position": [0,0],
  "levels": [{"id":"L1", "name":"Ground floor", "elevation":0, "ceiling":10}],
  "walls": [{"id":"front", "level":"L1", "from":[0,0], "to":[30,0],
             "height":10, "thickness":0.5, "exterior":true}],
  "openings": [{"wall":"front", "kind":"door", "at":5, "width":3,
                "sill":0, "head":8, "panels":1}],
  "rooms": [{"name":"Room name", "level":"L1", "polygon":[[0,0],[10,0],[10,10]],
             "ha_area":"optional HA area id"}],
  "stairs": [{"level":"L1", "from":[1,1], "to":[10,1], "width":4,
              "risers":17, "rise_to":11}],
  "roof": {"sections":[{"id":"main-roof", "level":"L1", "kind":"gable",
                        "ridge":"y", "rect":[0,0,30,20], "pitch":11, "plate":10, "overhang":1},
                       {"id":"porch-roof", "level":"L1", "kind":"shed", "low_side":"x1",
                        "rect":[30,0,37,20], "pitch":3, "plate":10, "overhang":1},
                       {"id":"window-shade", "level":"L1", "kind":"shed", "low_side":"y0",
                        "rect":[17,-4,30,0], "pitch":2, "plate":9, "overhang":0,
                        "support":{"kind":"bracket", "count":3, "inset_ft":0.6, "size_ft":0.3},
                        "host":{"wall":"front", "edge":2}, "thickness_ft":0.3, "fascia":false}]},
  "porch": {"polygon":[[30,0],[37,0],[37,20],[30,20]], "floor":0.5,
            "columns":[{"at":[36,1], "size":0.667}]},
  "fixtures": [{"kind":"counter", "level":"L1", "rect":[1,1,5,3], "height":3}],
  "lights": [{"room":"Room name", "kind":"recessed", "at":[5,5], "level":"L1"}]
}
The numbers above explain the schema; they are not evidence about this house.
Include readable walls, openings, rooms, stairs, roof, porch, fixtures, and
lights from electrical sheets. IDs must match within each building. Opening
at is distance along its wall to its centre; sill/head are heights above the
referenced level, not world elevations. Gable openings instead use
{"gable":"front" or "rear", "x":15, "kind":"window", "width":3, "sill":2, "head":8}.
An opening references exactly one wall or gable. Rooms need level IDs and
polygons with at least three points. Use provided HA area names for unnamed
rooms when suitable; otherwise leave names blank for descriptive labels.
An awning is an ordinary roof section with a support kind (bracket, corbel,
brace, cable or post), never an extension. Its plate is its lowest eave height,
and its level is the host wall's level. Canonical edge indices are y0=0, x1=1,
y1=2, x0=3; host.edge is the parallel edge at the named wall. Omit host when
there is no wall. Count is an integer 0..40; absent means 2, while 0 is a
cantilever with no visible supports. Wall-supported lean-tos are shed
sections without support. Give every roof its own section; emit no extensions.
""" + _RULES

FINISHES_PROMPT = """Read the household photos and return only
{"materials": {"role": {"id":"allowed_kit_asset", "color":"#rrggbb"}}}.
Use the material roles and allowed asset IDs supplied in the user prompt.
Match visible finishes and colours to these assets; use a role's kit default
when the photographs do not establish a finish. Do not change geometry.
""" + _RULES

SITE_PROMPT = """Read the plot plan and return {"site": {...}} using:
{
  "site": {
    "lot": [[0,0],[100,0],[100,100],[0,100]],
    "hardscape": [{"kind":"patio", "polygon":[[0,0],[10,0],[10,10]], "material":"paving"}],
    "pool": {"polygon":[[0,0],[10,0],[10,20],[0,20]], "depth":5, "coping":1},
    "fire_pit": {"at":[20,20], "radius":3},
    "fireplaces": [{"id":"yard_fire:0", "at":[25,25], "height_ft":7, "chimney":{"height_ft":5}}],
    "building_positions": {"building_id":[0,0]}
  }
}
The example numbers are schema examples only. Use the supplied building IDs
for building_positions, which locates each building's local origin on the lot.
Keep building-local geometry unchanged. Omit features absent or unreadable in
the plot plan. Do not invent planting or furnishings; composition adds those.
""" + _RULES

_LOCK = threading.Lock()
logger = logging.getLogger(__name__)
MAX_REQUEST_B64 = 18 * 1024 * 1024


def _save(path, value):
    """Expose complete JSON only, so a stopped stage can be resumed safely."""
    temporary = path.with_name(f'.{path.name}-{uuid.uuid4().hex}.tmp')
    try:
        with temporary.open('w', encoding='utf-8') as file:
            json.dump(value, file, ensure_ascii=False, allow_nan=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _images(drawings, photos, site):
    if not isinstance(drawings, list) or not isinstance(photos, list):
        raise ValueError('Drawings and photos must be lists.')

    def pages(source):
        if not isinstance(source, dict) or not isinstance(source.get('id'), str):
            raise ValueError('A drawing or plot plan needs a source id.')
        return source_images(source['id'], source.get('pages'))

    def source_images(source_id, selected=None):
        if not isinstance(source_id, str) or not source_id:
            raise ValueError('A source id is required.')
        try:
            return twin_store.source_images(source_id, selected)
        except KeyError as exc:
            raise ValueError(f'Unknown twin source: {source_id}') from exc

    images = {
        'building': [image for source in drawings for image in pages(source)],
        'finishes': [image for source_id in photos for image in source_images(source_id)],
        'site': pages(site) if site is not None else [],
    }
    for stage, selected in images.items():
        if len(selected) > 16:
            raise ValueError(f'The {stage} stage accepts at most 16 pages or photos.')
        _check_image_budget(stage, selected)
    if not images['building']:
        raise ValueError('A twin draft needs at least one drawing page.')
    return images


def _check_image_budget(stage, images):
    if sum(len(image['b64']) for image in images) > MAX_REQUEST_B64:
        raise ValueError(f'The {stage} stage exceeds the 18 MiB image base64 budget.')


def _area_names():
    try:
        return list(dict.fromkeys(row['name'].strip() for row in ha_api.get_area_registry()
                                 if isinstance(row, dict) and isinstance(row.get('name'), str)
                                 and row['name'].strip()))
    except Exception:
        return []


def _stage(stage, root, key, prompt, user, images, run, settings):
    target = root / f'{stage}.json'
    if target.is_file():
        return json.loads(target.read_text(encoding='utf-8'))
    _check_image_budget(stage, images)
    usage = []
    twin_cost.require_clear()
    try:
        answer = model_pools.call_pool_json(
            'twin', key, prompt, user, images=images, strict_json=True,
            max_models=1, thinking_level='low',
            max_output_tokens={'building': 65536, 'finishes': 8192, 'site': 16384}[stage],
            timeout_s=300 if stage == 'building' else 180,
            usage=usage, settings=settings)
    except Exception as exc:
        logger.exception('Twin draft %s %s stage failed', run, stage)
        answer = {'error': str(exc)}
    finally:
        twin_cost.record(stage, usage, run)
    field = {'building': 'buildings', 'finishes': 'materials', 'site': 'site'}[stage]
    expected = list if stage == 'building' else dict
    if not isinstance(answer, dict):
        return {'error': f'{stage} returned an invalid JSON fragment.'}
    if 'error' in answer:
        return answer
    if not isinstance(answer.get(field), expected):
        return {'error': f'{stage} returned no valid {field} fragment.'}
    _save(target, answer)
    return answer


def _materials(answer, kit, notes):
    defaults = {role: {'id': value['asset'], 'color': value['color']}
                for role, value in kit['materials'].items()}
    if 'error' in answer:
        notes.append(f"finishes failed; using kit defaults: {answer['error']}")
        return defaults
    allowed = {value['asset'] for value in kit['materials'].values()}
    for role, value in answer['materials'].items():
        if role not in defaults:
            notes.append(f'Ignored finishes role {role}: not in the kit.')
            continue
        asset_id = value.get('id') if isinstance(value, dict) else value
        if not isinstance(value, dict) or not isinstance(asset_id, str) or asset_id not in allowed:
            notes.append(f'Replaced finishes asset {asset_id} for {role} with its kit default.')
            continue
        color = value.get('color')
        if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            notes.append(f'Used kit colour for finishes role {role}: invalid colour {color}.')
            color = defaults[role]['color']
        defaults[role] = {'id': asset_id, 'color': color}
    return defaults


def _unfinished_run(inputs):
    runs = Path(twin_store.DATA_DIR) / 'runs'
    if runs.is_dir():
        for path in sorted(runs.glob('*/run.json'), key=lambda p: p.stat().st_mtime, reverse=True):
            if twin_store.draft_finished(path.parent.name):
                continue
            metadata = json.loads(path.read_text(encoding='utf-8'))
            if metadata.get('inputs') == inputs:
                return path.parent.name
    return None


def draft(drawings: list[dict], photos: list[str], site: dict | None,
          kit_id: str = 'modern_farmhouse', run: str | None = None
          ) -> tuple[dict | None, list[str], str | None]:
    generation = twin_store.generation()
    notes = []
    if not _LOCK.acquire(blocking=False):
        return None, notes, 'a draft is already running'
    try:
        base = twin_store.current_id()
        inputs = {'drawings': drawings, 'photos': photos, 'site': site, 'kit': kit_id}
        if run is None:
            run = _unfinished_run(inputs) or uuid.uuid4().hex
        if not isinstance(run, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', run):
            raise ValueError('Invalid twin draft run id.')
        settings = storage.get_settings()
        _, key = model_pools.credentials('twin', settings)
        if not key:
            return None, notes, 'No model key is configured for twin drafting.'
        images = _images(drawings, photos, site)
        kit = twin_library.kit(kit_id)
        root = Path(twin_store.DATA_DIR) / 'runs' / run
        root.mkdir(parents=True, exist_ok=True)
        metadata_path = root / 'run.json'
        if metadata_path.is_file():
            metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
            if metadata['inputs'] != inputs:
                raise ValueError('A resumed draft must use the same sources, pages and kit.')
        else:
            metadata = {'base': base, 'inputs': inputs, 'area_names': _area_names()}
            _save(metadata_path, metadata)

        building = _stage('building', root, key, BUILDING_PROMPT,
                          'Read these drawing pages. HA area names: '
                          + json.dumps(metadata['area_names'], ensure_ascii=False),
                          images['building'], run, settings)
        if 'error' in building:
            return None, notes, f"building failed: {building['error']}"
        try:
            building_plan, building_notes = twin_plan.normalize({
                'units': 'ft', 'buildings': building['buildings']})
        except ValueError as exc:
            # An unusable read must not be replayed on the next draft attempt.
            (root / 'building.json').unlink(missing_ok=True)
            return None, notes, f'building failed: {exc}'
        building = {'buildings': building_plan['buildings']}
        notes.extend(building_notes)
        if images['finishes']:
            finishes = _stage('finishes', root, key, FINISHES_PROMPT,
                              'Match these photos using the kit material roles and defaults: '
                              + json.dumps(kit['materials']) + '\nAllowed asset IDs: '
                              + json.dumps(sorted({v['asset'] for v in kit['materials'].values()})),
                              images['finishes'], run, settings)
        else:
            finishes = {'materials': {}}
            notes.append('Skipped finishes: no photos; using kit defaults.')
        if images['site']:
            site_answer = _stage('site', root, key, SITE_PROMPT,
                                 'Read these plot plan pages. Buildings (local geometry): '
                                 + json.dumps(building['buildings']), images['site'], run, settings)
        else:
            site_answer = {'site': {}}
            notes.append('Skipped site: no plot pages; using an empty site.')
        site_data = {}
        if 'error' in site_answer:
            notes.append(f"site failed; using an empty site: {site_answer['error']}")
        else:
            site_data.update(site_answer['site'])
        positions = site_data.pop('building_positions', {})
        plan, normalized_notes = twin_plan.normalize({
            'units': 'ft', 'buildings': building['buildings'],
            'materials': _materials(finishes, kit, notes), 'site': site_data})
        notes.extend(normalized_notes)
        reserved_names = {room['name'].strip().casefold()
                          for building in plan['buildings'] for room in building['rooms']
                          if isinstance(room.get('name'), str) and room['name'].strip()}
        used_names, room_numbers = set(), {}
        for building in plan['buildings']:
            levels = {level['id']: level for level in building['levels']}
            position = positions.get(building.get('id')) if isinstance(positions, dict) else None
            if position is not None:
                if (isinstance(position, list) and len(position) == 2
                        and all(type(v) in (int, float) and math.isfinite(v) for v in position)):
                    building['position'] = deepcopy(position)
                else:
                    notes.append(f"Ignored invalid site position for {building.get('id')}.")
            for room in building['rooms']:
                name = room.get('name')
                name = name.strip() if isinstance(name, str) else ''
                if not name or name.casefold() in used_names:
                    level = levels[room['level']]
                    level_name = level.get('name')
                    level_name = (level_name.strip() if isinstance(level_name, str)
                                  and level_name.strip() else level['id'])
                    stem = f'{level_name} room'
                    number = room_numbers.get(stem.casefold(), 0) + 1
                    while f'{stem} {number}'.casefold() in reserved_names | used_names:
                        number += 1
                    room_numbers[stem.casefold()] = number
                    if name:
                        notes.append(f'Renamed duplicate room {name} to {stem} {number}.')
                    name = f'{stem} {number}'
                room['name'] = name
                used_names.add(name.casefold())
        plan, composed_notes = twin_compose.compose(plan, kit, seed=1)
        notes.extend(composed_notes)
        cost = math.fsum(entry['usd'] for entry in twin_cost.entries() if entry.get('run') == run)
        round_id = twin_store.push_round(plan, 'draft', '\n'.join(notes), cost=cost,
                                         run=run, base=metadata['base'], generation=generation)
        saved = next(row for row in twin_store.rounds() if row['id'] == round_id)
        return {'round': round_id, 'plan': plan, 'cost': cost, 'run': run,
                'stale': saved['stale']}, notes, None
    except twin_cost.CheckpointReached as exc:
        exc.run = run
        raise
    except Exception as exc:
        logger.exception('Twin draft %s failed', run)
        return None, notes, str(exc)
    finally:
        _LOCK.release()
