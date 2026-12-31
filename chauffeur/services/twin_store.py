"""File-backed twin rounds and sources, with metadata in household settings."""
import base64
from copy import deepcopy
from datetime import datetime, timezone
import io
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import threading
import uuid
import weakref

from PIL import Image, ImageOps

from services.twin_timing import timed as _edit_timed
from services import storage, twin_model, twin_model_bridge, twin_pdf, twin_plan, twin_place
from services.twin_lighting_rev import lighting_fingerprint

DATA_DIR = os.path.join(os.path.dirname(storage.DB_PATH), 'twin')
HISTORY_KEEP = 50
logger = logging.getLogger(__name__)
_CHANGE_LISTENERS = []
_CHANGES = threading.local()


def add_change_listener(fn):
    """Observe published house changes; return an unsubscribe function."""
    _CHANGE_LISTENERS.append(fn)
    def remove():
        if fn in _CHANGE_LISTENERS:
            _CHANGE_LISTENERS.remove(fn)
    return remove


def _dispatch_change():
    for listener in tuple(_CHANGE_LISTENERS):
        try:
            listener()
        except Exception:
            logger.exception('Twin change listener failed')


class _StoreLock:
    """Defer publication until the outermost store lock leaves, including callers
    that pair several store operations under one lock (editor HTTP and builds)."""
    def __init__(self):
        self.lock = threading.RLock()

    def acquire(self, *args, **kwargs):
        return self.lock.acquire(*args, **kwargs)

    def _is_owned(self):
        return self.lock._is_owned()

    def release(self):
        self.lock.release()
        if not self._is_owned() and getattr(_CHANGES, 'pending', False):
            _CHANGES.pending = False
            _dispatch_change()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


_LOCK = _StoreLock()


def notify_change():
    from services.twin_street_houses import workspace
    if workspace.get():
        return
    if _LOCK._is_owned():
        _CHANGES.pending = True
    else:
        _dispatch_change()


LIFECYCLE = threading.RLock()
_MASTER_LOCKS = weakref.WeakValueDictionary()  # Only active page readers retain locks.
_READ_KEY = None
_READ_MODEL = _READ_PLAN = None
_PUBLISHED_READ_KEY = None
_PUBLISHED_READ_MODEL = _PUBLISHED_READ_PLAN = None
_READ_NORMALIZED = False
_READ_EPOCH = 0
_DRAFT_MATCH_KEY = None
_DRAFT_MATCH = False
_PUBLISHED_KEY_MISS = None
build_running = lambda: False  # Task 8 supplies the build runner's predicate.
stop_builds_for_start_over = lambda: None
_KINDS = {'draft', 'director', 'hand', 'revert', 'build', 'edit', 'start_over', 'load'}
HOUSE_STATE_KEYS = ('place', 'sources', 'page_roles', 'registrations')
_PAGE_ROLES = set(twin_place.BUILDING_ROLES) | set(twin_place.LOT_ROLES)
# Pillow identifies multi-picture phone JPEGs as MPO.
_PHOTO_MIMES = {'JPEG': 'image/jpeg', 'MPO': 'image/jpeg', 'PNG': 'image/png'}


class StaleRound(Exception):
    """A person's edit was based on a round that is no longer current."""


class StaleGeneration(ValueError):
    """A worker belongs to a house that has since been started over."""


def _state(settings=None):
    from services.twin_street_houses import workspace, workspace_dir
    if workspace.get():
        try:
            row = json.loads((workspace_dir() / 'state.json').read_text(encoding='utf-8'))
        except FileNotFoundError:
            row = {}
        row['published'] = row['published_key'] = None
    else:
        if settings is None:
            settings = storage.get_settings()
        row = deepcopy(settings.get('house_twin') or {})
    row.setdefault('current', None)
    row.setdefault('published', None)
    row.setdefault('published_key', None)
    row.setdefault('generation', 0)
    for key in ('rounds', 'fixes', 'sources', 'page_roles', 'registrations', 'tombstones'):
        row.setdefault(key, [])
    row.setdefault('history_cleaned', len(row['rounds']) <= HISTORY_KEEP)
    row.setdefault('pruned_runs', {})
    return row


def _save(row):
    from services.twin_street_houses import workspace, workspace_dir
    if workspace.get():
        row['published'] = row['published_key'] = None
        atomic_json(workspace_dir() / 'state.json', row)
        _invalidate_reads()
        return
    before = storage.get_settings().get('house_twin') or {}
    storage.patch_settings({'house_twin': row})
    _invalidate_reads()
    # Metadata-only writes (sources, performance, tombstones, stale rounds) do
    # not move the displayed house. Place includes lot bearing and buildings.
    if any(before.get(key) != row.get(key) for key in ('current', 'generation', 'place')):
        notify_change()


def _invalidate_reads():
    # Every store write funnels through _save, including metadata-only writes.
    # Callers hold the existing store lock; no lock scopes change for caching.
    global _READ_KEY, _READ_MODEL, _READ_PLAN, _READ_NORMALIZED, _READ_EPOCH
    _READ_KEY = None
    _READ_MODEL = _READ_PLAN = None
    _READ_NORMALIZED = False
    # Published round files are immutable. Their (root, generation, round) key
    # keeps this cache valid across edits and metadata-only saves.
    _READ_EPOCH += 1


def _write_through(row, text, normalized=False):
    # The round just published is the next read (the op's response, then the next edit's
    # 'before'): keep it instead of re-reading the file we just wrote. Old flat-plan rounds
    # still go through _read_round, which converts them. A private parse of the written
    # text, so no caller can reach it except through the copying readers.
    global _READ_KEY, _READ_MODEL, _READ_PLAN, _READ_NORMALIZED
    model = json.loads(text)
    if model.get('schema') != twin_model.SCHEMA:
        return
    from services.twin_awning_migration import migrate_awnings
    model, _ = migrate_awnings(model)
    _READ_KEY, _READ_MODEL, _READ_PLAN, _READ_NORMALIZED = _read_key(row), model, None, normalized


def current_is_normalized() -> bool:
    """True when the current model is exactly what update_model published after
    twin_model.normalize, so normalizing it again changes nothing."""
    with _LOCK:
        return _READ_NORMALIZED and _READ_KEY == _read_key(_state())


def _read_key(row):
    # DATA_DIR also isolates test stores / switched data roots with reused ids.
    return (str(state_root().resolve()), row['generation'], row['current'])


def _place(row):
    """Migrate a private state snapshot; caller holds _LOCK and saves on success."""
    if 'place' not in row:
        plan = _read_round(row, row['current']) if row['current'] is not None else None
        row['place'] = twin_place.migrate(row, plan)
        for source in row['sources']:
            if source['kind'] == 'drawing' and source.get('part') is None:
                pages = [p for p in row['page_roles'] if p['source'] == source['id']]
                source['part'] = next((p.get('building', 'house') for p in pages if p['role'] != 'plot'),
                                      twin_place.LOT if pages else 'house')
        for page in row['page_roles']:
            if page['role'] == 'plot':
                page['building'] = twin_place.LOT
            else:
                page.setdefault('building', 'house')
    return row['place']


def _place_state():
    from services.twin_street_houses import workspace
    row = _state()
    migrated = 'place' not in row
    _place(row)
    followed = _follow_drawing_rows(row)
    cleared = _clear_plot_read(row)
    if not workspace.get() and (cleared or migrated or followed):
        _save(row)
    return row


def _plot_page(row):
    """The single confirmed plot region on the lot, including its provenance."""
    sources = {s['id'] for s in row['sources'] if s['kind'] == 'drawing'}
    pages = [p for p in row['page_roles'] if p['role'] == 'plot'
             and p.get('building') == twin_place.LOT and p['source'] in sources]
    if len(pages) != 1:
        return None
    return {key: deepcopy(pages[0].get(key)) for key in ('source', 'page', 'box')}


def _clear_plot_read(row):
    """Keep confirmed placement, but discard suggestions tied to an old page."""
    lot = _place(row)['lot']
    page = _plot_page(row)
    changed = False
    for key in ('read', 'placement'):
        value = lot.get(key)
        if value is None or (key == 'placement' and value.get('confirmed')):
            continue
        if {k: value.get(k) for k in ('source', 'page', 'box')} != page:
            lot[key] = None
            changed = True
    return changed


def place() -> dict:
    with _LOCK:
        return deepcopy(_place_state()['place'])


def set_front_bearing(value) -> dict:
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value < 360:
        raise ValueError('Choose a front bearing from 0 to 359 degrees.')
    with LIFECYCLE, _LOCK:
        row = _place_state()
        row['place']['lot']['front_bearing_deg'] = value
        row['place']['lot']['front_bearing_override'] = True
        _save(row)
        return deepcopy(row['place']['lot'])


def clear_front_bearing_override() -> dict:
    with LIFECYCLE, _LOCK:
        row = _place_state()
        row['place']['lot']['front_bearing_override'] = False
        _save(row)
        return deepcopy(row['place']['lot'])


def set_map_bearing(value):
    with LIFECYCLE, _LOCK:
        row = _place_state()
        lot, before = row['place']['lot'], deepcopy(row['place']['lot'])
        if value is None:
            lot.pop('map_bearing_deg', None)
            lot.pop('map_bearing_source', None)
        else:
            bearing = value['bearing_deg']
            if type(bearing) not in (int,float) or not math.isfinite(bearing) or not 0 <= bearing < 360 or value.get('source') not in ('footprint','street'):
                raise ValueError('Invalid map bearing.')
            lot.update(map_bearing_deg=bearing, map_bearing_source=value['source'])
        if lot != before:
            _save(row)


def _drawing_parts(row):
    """Rows own their pages; row-less pages still belong to the source part."""
    parts = set()
    for source in row['sources']:
        if source['kind'] != 'drawing':
            continue
        pages = [p for p in row['page_roles'] if p['source'] == source['id']]
        parts.update(p['building'] for p in pages)
        assigned = {p['page'] for p in pages}
        if any(page not in assigned for page in range(1, source['pages'] + 1)):
            parts.add(source.get('part'))
    return parts - {None}


def drawing_parts() -> set:
    with _LOCK:
        return _drawing_parts(_place_state())


def _follow_drawing_rows(row):
    """Follow a sole row owner only when every stored page has role rows."""
    changed = False
    for source in row['sources']:
        if source['kind'] == 'drawing':
            rows = [p for p in row['page_roles'] if p['source'] == source['id']]
            parts = {p['building'] for p in rows}
            assigned = {p['page'] for p in rows}
            if (len(parts) == 1 and source.get('part') not in parts
                    and all(page in assigned for page in range(1, source['pages'] + 1))):
                source['part'] = next(iter(parts))
                changed = True
    return changed


def _check_part(place, part):
    if not isinstance(part, str) or (
            part != twin_place.LOT and not any(b['id'] == part for b in place['buildings'])):
        raise ValueError('Choose a part of your place.')


def _building_name(place, name, bid=None):
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        raise ValueError('Give the building a name of at most 100 characters.')
    name = name.strip()
    if any(b['id'] != bid and b['name'].casefold() == name.casefold() for b in place['buildings']):
        raise ValueError(f'There is already a building called {name}.')
    return name


def _check_building_kind(kind):
    if not isinstance(kind, str) or kind not in twin_place.KINDS:
        raise ValueError('Choose a kind of building.')


def _add_building(place, bid, name, kind):
    building = {'id': bid, 'name': name, 'kind': kind, 'footprint': None,
                'footprint_from': None, 'shell': twin_place.shell_for(kind), 'shell_from': 'default'}
    place['buildings'].append(building)
    return building


def _legacy_house(place, bid='house'):
    kind = {'house': 'main_house', 'pool_house': 'pool_house'}.get(bid) if isinstance(bid, str) else None
    if kind and not any(b['id'] == bid for b in place['buildings']):
        _add_building(place, bid, twin_place.KINDS[kind], kind)


def add_building(name: str, kind: str) -> dict:
    with _LOCK:
        row = _state()
        registry = _place(row)
        name = _building_name(registry, name)
        _check_building_kind(kind)
        bid = twin_place.new_id(name, {b['id'] for b in registry['buildings']})
        building = _add_building(registry, bid, name, kind)
        _save(row)
        return deepcopy(building)


def _update_place_building(row, bid, fields):
    """Validate and update only the private snapshot, shared with hand edits."""
    registry = _place(row)
    building = next((b for b in registry['buildings'] if b['id'] == bid), None)
    if building is None:
        raise ValueError('Choose a building in your place.')
    allowed = {'name', 'kind', 'shell', 'shell_from', 'footprint', 'footprint_from'}
    if not isinstance(fields, dict) or fields.keys() - allowed:
        raise ValueError('Choose a building detail to change.')
    checked = deepcopy(building)
    if 'name' in fields:
        checked['name'] = _building_name(registry, fields['name'], bid)
    if 'kind' in fields:
        _check_building_kind(fields['kind'])
        checked['kind'] = fields['kind']
    if 'shell' in fields:
        if not isinstance(fields['shell'], dict):
            raise ValueError('A shell needs its dimensions and roof shape.')
        checked['shell'] = twin_place.check_shell({**building['shell'], **fields['shell']})
        checked['shell_from'] = fields.get('shell_from', 'person')
    if 'shell_from' in fields and ('shell' not in fields or fields['shell_from'] not in ('person', 'photos')):
        raise ValueError('Shell dimensions must come from a person or photos.')
    if 'footprint' in fields:
        checked['footprint'] = twin_place.check_footprint(fields['footprint'])
    if 'footprint_from' in fields:
        if fields['footprint_from'] not in ('plot', 'typed', 'drawn'):
            raise ValueError('A footprint must come from a plot, typed points or a drawing.')
        checked['footprint_from'] = fields['footprint_from']
    building.update(checked)
    return building


def update_building(bid: str, fields: dict) -> dict:
    with LIFECYCLE, _LOCK:
        row = _state()
        registry = _place(row)
        old = next((deepcopy(b) for b in registry['buildings'] if b['id'] == bid), None)
        building = _update_place_building(row, bid, fields)
        plan = _read_round(row, row['current']) if row['current'] is not None else None
        if (plan is not None and any(b['id'] == bid for b in plan['buildings'])
                and any(old[key] != building[key] for key in ('name', 'kind'))):
            def rename(current):
                target = next(b for b in current['buildings'] if b['id'] == bid)
                if old['name'] != building['name']:
                    target['name'] = building['name']
                if 'kind' in fields:
                    target['kind'] = building['kind']
                return current

            note = (f'Renamed {old["name"]} to {building["name"]}' if old['name'] != building['name']
                    else f'Changed {building["name"]} to {twin_place.KINDS[building["kind"]]}')
            def update_state(state):
                state['place'], state['page_roles'], state['sources'] = registry, row['page_roles'], row['sources']

            update_model(rename, kind='edit', note=note, state_mutator=update_state,
                         building_fields={bid: ('name', 'kind')})
            return deepcopy(building)
        _save(row)
        return deepcopy(building)


def remove_building(bid: str) -> None:
    with LIFECYCLE, _LOCK:
        row = _state()
        registry = _place(row)
        if not any(b['id'] == bid for b in registry['buildings']):
            raise ValueError('Choose a building in your place.')
        if bid in _drawing_parts(row):
            raise ValueError('Move or remove this building\'s pages first.')
        plan = _read_round(row, row['current']) if row['current'] is not None else None
        if plan is not None and any(b['id'] == bid for b in plan['buildings']):
            raise ValueError('This building is part of the house. Delete it from the house first.')
        registry['buildings'] = [b for b in registry['buildings'] if b['id'] != bid]
        for sid, parts in registry['photo_tags'].items():
            registry['photo_tags'][sid] = [part for part in parts if part != bid]
        for source in row['sources']:
            if source['kind'] == 'photo' and source.get('part') == bid:
                source['part'] = None
        _save(row)


def move_page(source: str, page: int, part: str, region: int | None = None) -> list[dict]:
    with _LOCK:
        row = _state()
        _check_part(_place(row), part)
        _source_page(row, source, page)
        moved = [p for p in row['page_roles'] if p['source'] == source and p['page'] == page]
        if not moved:
            item = {'source': source, 'page': page, 'building': part,
                    'role': 'other', 'level': None, 'box': None}
            row['page_roles'].append(item)
            moved = [item]
        if region is not None:
            if type(region) is not int or not 0 <= region < len(moved):
                raise ValueError('Choose a region on this page.')
            moved = [moved[region]]
        roles = twin_place.LOT_ROLES if part == twin_place.LOT else twin_place.BUILDING_ROLES
        for item in moved:
            item['building'] = part
            if item['role'] not in roles:
                item['role'], item['level'] = 'other', None
        _follow_drawing_rows(row)
        _clear_plot_read(row)
        _save(row)
        return deepcopy(moved)


def set_photo_tags(source: str, parts: list[str]) -> list[str]:
    with _LOCK:
        row = _state()
        registry = _place(row)
        if not any(s['id'] == source and s['kind'] == 'photo' for s in row['sources']):
            raise ValueError('Choose a photo in your place.')
        if not isinstance(parts, list):
            raise ValueError('Choose the parts shown in this photo.')
        for part in parts:
            _check_part(registry, part)
        tags = list(dict.fromkeys(parts))
        registry['photo_tags'][source] = tags
        _save(row)
        return tags[:]


def photos_for(part: str) -> list[str]:
    with _LOCK:
        row = _place_state()
        registry = row['place']
        _check_part(registry, part)
        return [s['id'] for s in row['sources'] if s['kind'] == 'photo'
                and part in (registry['photo_tags'].get(s['id']) or [twin_place.LOT])]


def set_lot(lot: dict) -> None:
    if not isinstance(lot, dict):
        raise ValueError('The lot needs its placement and drawing read.')
    with _LOCK:
        row = _state()
        _place(row)['lot'] = deepcopy(lot)
        _save(row)


def generation() -> int:
    from services.twin_street_houses import workspace
    with _LOCK:
        if workspace.get():
            return _state()['generation']
        return (storage.get_settings().get('house_twin') or {}).get('generation', 0)


def read_epoch() -> int:
    with _LOCK:
        return _READ_EPOCH


def start_over() -> None:
    """Clear the house and its files, retaining spend and panel measurements."""
    with LIFECYCLE, _LOCK:
        stop_builds_for_start_over()
        if build_running():
            raise ValueError('Stop the build before starting over.')
        next_generation = _state()['generation'] + 1
        root = Path(DATA_DIR).resolve()
        targets = [root / name for name in ('rounds', 'sources', 'runs', 'builds')]
        # Validate every target before deleting any files, including on Windows.
        if any(not target.resolve().is_relative_to(root) for target in targets):
            raise ValueError('Twin files must stay within the twin data directory.')
        # Invalidate late workers and clear pointers before any fallible deletion.
        _save({'generation': next_generation, 'place': twin_place.empty_place(),
               'published': None, 'published_key': None})
        (root / 'fixes.jsonl').unlink(missing_ok=True)
        for target in targets:
            if target.is_symlink():
                target.unlink()
            elif target.exists():
                shutil.rmtree(target)


def add_tombstone(piece: dict) -> None:
    if (not isinstance(piece, dict) or not isinstance(piece.get('kind'), str)
            or 'level' not in piece
            or (piece['level'] is not None and not isinstance(piece['level'], str))
            or not isinstance(piece.get('geometry'), dict)
            or not isinstance(piece.get('src'), dict)):
        raise ValueError('A deleted piece needs kind, level, geometry and src.')
    with _LOCK:
        row = _state()
        row['tombstones'].append(deepcopy(piece))
        _save(row)


def tombstones() -> list[dict]:
    with _LOCK:
        return _state()['tombstones']


def perf_results() -> list[dict]:
    """Panel measurements, oldest first, independent of plan revisions."""
    with _LOCK:
        return deepcopy(storage.get_settings().get('house_twin_perf') or [])


def save_perf(body: dict) -> dict:
    if body.get('kind') == 'edit_timing':
        records = body.get('records')
        if not isinstance(records, list) or not 1 <= len(records) <= 30 or not all(isinstance(r, dict) for r in records):
            raise ValueError('An edit timing report needs 1 to 30 records.')
        try:
            size = len(json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8'))
        except (TypeError, ValueError) as exc:
            raise ValueError('Edit timing records must be finite JSON data.') from exc
        if size > 256 * 1024:
            raise ValueError('An edit timing report must be at most 256 KB.')
        record = {'kind': 'edit_timing', 'records': deepcopy(records)}
    else:
        record = {}
        for key in ('tier', 'gpu', 'ua', 'at'):
            value = body.get(key)
            if not isinstance(value, str) or len(value) > 300:
                raise ValueError(f'{key} must be a string of at most 300 characters.')
            record[key] = value
        if record['tier'] not in ('low', 'high'):
            raise ValueError('tier must be low or high.')
        for key in ('fpsAvg', 'fpsP5', 'drawCalls', 'triangles'):
            value = body.get(key)
            if type(value) not in (int, float) or value < 0 or (type(value) is float and not math.isfinite(value)):
                raise ValueError(f'{key} must be a finite non-negative number.')
            record[key] = value
    with _LOCK:
        rows = storage.get_settings().get('house_twin_perf') or []
        storage.patch_settings({'house_twin_perf': [*rows, record][-20:]})
    return record


def _read_round(row, round_id):
    if type(round_id) is not int or not any(r['id'] == round_id for r in row['rounds']):
        raise KeyError(round_id)
    with open(rounds_root() / f'{round_id}.json', encoding='utf-8') as file:
        plan = json.load(file)
    if plan.get('schema') == twin_model.SCHEMA:
        from services.twin_awning_migration import migrate_awnings
        from services.twin_objects import drop_legacy_cleaner_fields
        return drop_legacy_cleaner_fields(migrate_awnings(plan)[0])
    return twin_model_bridge.assemble(twin_plan.normalize(plan)[0])[0]


@_edit_timed('read')
def current(*, model=None) -> dict | None:
    """Return the flat view; a locked caller may supply its current model snapshot."""
    with _LOCK:
        return deepcopy(_current_plan_ref(model=model))


def _current_plan_ref(*, model=None):
    """Internal cached view; caller holds _LOCK and must not mutate it."""
    global _READ_PLAN
    if model is None:
        model = _current_model_ref()
    if model is None:
        return None
    if _READ_PLAN is None:
        _READ_PLAN = twin_model_bridge.flatten(model)
    return _READ_PLAN


@_edit_timed('read')
def current_model(*, settings=None) -> dict | None:
    with _LOCK:
        return deepcopy(_current_model_ref(settings=settings))


def _current_model_ref(*, settings=None):
    """Internal cached model; caller holds _LOCK and must not mutate it."""
    global _READ_KEY, _READ_MODEL, _READ_PLAN, _READ_NORMALIZED
    row = _state(settings)
    key = _read_key(row)
    if key != _READ_KEY:
        _READ_MODEL = _read_round(row, row['current']) if row['current'] is not None else None
        _READ_PLAN = None
        _READ_KEY = key
        _READ_NORMALIZED = False
    return _READ_MODEL


def prime_reads(round_id, model, plan, normalized):
    """Cache a just-published edit and its flat view, retaining its validation scope."""
    with _LOCK:
        global _READ_KEY, _READ_MODEL, _READ_PLAN, _READ_NORMALIZED
        row = _state()
        if row['current'] != round_id:
            return
        _READ_KEY = _read_key(row)
        _READ_MODEL, _READ_PLAN = deepcopy(model), deepcopy(plan)
        _READ_NORMALIZED = normalized


def current_id() -> int | None:
    with _LOCK:
        return _state()['current']


def published_id() -> int | None:
    """Lazily preserve the upgrade's displayed house, through the normal save path."""
    from services import twin_bakes
    from services.twin_street_houses import workspace
    if workspace.get():
        return None
    with _LOCK:
        row = _state()
        if row['published'] is None or not any(r['id'] == row['published'] for r in row['rounds']):
            if row['current'] is None:
                return None
            row['published'] = row['current']
            row['published_key'] = twin_bakes.key_for_round(row['published'])
            _save(row)
        return row['published']


def published_model() -> dict | None:
    with _LOCK:
        return deepcopy(_published_model_ref())


def _published_model_ref():
    """Internal cached model; caller holds _LOCK and must not mutate it."""
    global _PUBLISHED_READ_KEY, _PUBLISHED_READ_MODEL, _PUBLISHED_READ_PLAN
    round_id = published_id()
    row = _state()
    key = (str(state_root().resolve()), row['generation'], round_id)
    if key != _PUBLISHED_READ_KEY:
        if round_id == row['current']:
            _PUBLISHED_READ_MODEL = _current_model_ref()
            _PUBLISHED_READ_PLAN = _READ_PLAN
        else:
            _PUBLISHED_READ_MODEL = _read_round(row, round_id) if round_id is not None else None
            _PUBLISHED_READ_PLAN = None
        _PUBLISHED_READ_KEY = key
    return _PUBLISHED_READ_MODEL


def published() -> dict | None:
    with _LOCK:
        return deepcopy(_published_plan_ref())


def _published_plan_ref():
    """Internal cached view; caller holds _LOCK and must not mutate it."""
    global _PUBLISHED_READ_PLAN
    model = _published_model_ref()
    if model is None:
        return None
    if _PUBLISHED_READ_PLAN is None:
        if _PUBLISHED_READ_KEY == _read_key(_state()):
            _PUBLISHED_READ_PLAN = _current_plan_ref()
        else:
            _PUBLISHED_READ_PLAN = twin_model_bridge.flatten(model)
    return _PUBLISHED_READ_PLAN


def invalidate_bake_key_miss():
    """A manifest save may complete an existing directory without changing its mtime."""
    global _PUBLISHED_KEY_MISS
    with _LOCK:
        _PUBLISHED_KEY_MISS = None


def published_bake_key() -> str | None:
    from services import twin_bakes
    with _LOCK:
        global _PUBLISHED_KEY_MISS
        row = _state()
        if row['published_key'] is None and row['published'] is not None:
            root = Path(DATA_DIR) / 'bakes'
            try:
                modified = root.stat().st_mtime_ns
            except OSError:
                modified = None
            memo = (str(state_root().resolve()), row['generation'], row['published'], _READ_EPOCH, modified)
            if memo == _PUBLISHED_KEY_MISS:
                return None
            key = twin_bakes.key_for_round(row['published'])
            if key is not None:
                row['published_key'] = key
                _save(row)
            else:
                _PUBLISHED_KEY_MISS = memo
        return row['published_key']


def publish(round_id: int, key: str | None = None) -> dict:
    from services import twin_bakes
    if type(round_id) is not int:
        raise ValueError('Choose a house round.')
    if key is not None:
        twin_bakes.check_key(key)
    with LIFECYCLE, _LOCK:
        row = _state()
        if not any(r['id'] == round_id for r in row['rounds']):
            raise KeyError(round_id)
        row['published'], row['published_key'] = round_id, key
        _save(row)
        notify_change()
        return {'published': round_id, 'key': key}


def draft_matches_published() -> bool:
    with _LOCK:
        global _DRAFT_MATCH_KEY, _DRAFT_MATCH
        round_id = published_id()
        row = _state()
        draft_id = row['current']
        memo = (str(state_root().resolve()), _READ_EPOCH, round_id, draft_id)
        if memo == _DRAFT_MATCH_KEY:
            return _DRAFT_MATCH
        if round_id == draft_id:
            matches = True
        else:
            lighting = {r['id']: r.get('lighting') for r in row['rounds']}
            matches = (lighting.get(round_id) == lighting.get(draft_id)
                       and _published_plan_ref() == _current_plan_ref())
        _DRAFT_MATCH_KEY, _DRAFT_MATCH = memo, matches
        return matches


def reset_draft() -> int:
    with LIFECYCLE, _LOCK:
        round_id = published_id()
        if round_id is None:
            raise ValueError('There is no published house.')
        if draft_matches_published():
            return current_id()
        return revert(round_id)


def rounds() -> list[dict]:
    with _LOCK:
        return _state()['rounds']


def round_lighting(round_id) -> str | None:
    """Saved evidence only: pre-fingerprint rounds and an empty house are unknown."""
    with _LOCK:
        return next((r.get('lighting') for r in _state()['rounds'] if r['id'] == round_id), None)


def _check_base(base):
    if base is not None and (type(base) is not int or base < 1):
        raise ValueError('The base must be a round id.')


def house_state(row):
    """Only the editor's place and source references, never history or bytes."""
    _place(row)
    return {key: deepcopy(row[key]) for key in HOUSE_STATE_KEYS}


def atomic_json(target, value):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent,
                                         suffix='.tmp', delete=False) as file:
            temporary = Path(file.name)
            json.dump(value, file, ensure_ascii=False, allow_nan=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def state_root():
    from services.twin_street_houses import workspace, workspace_dir
    return workspace_dir() if workspace.get() else Path(DATA_DIR)


def rounds_root():
    return state_root() / 'rounds'


def round_state_path(round_id):
    return rounds_root() / f'{round_id}.state.json'


def _prune_history(row):
    """Prepare retention in the private row; unlink only after it is published."""
    if not row['history_cleaned']:
        return []
    older = row['rounds'][:-HISTORY_KEEP]
    anchor = next((r['id'] for r in reversed(older) if round_state_path(r['id']).is_file()), None)
    dropped = [r for r in older if r['id'] not in (row['current'], row.get('published'), anchor)]
    ids = {r['id'] for r in dropped}
    row['rounds'] = [r for r in row['rounds'] if r['id'] not in ids]
    for record in dropped:
        if record.get('run') and record['kind'] in ('draft', 'director'):
            tally = row['pruned_runs'].setdefault(record['run'], {'draft': False, 'director': 0})
            if record['kind'] == 'draft':
                tally['draft'] = True
            else:
                tally['director'] += 1
    return dropped


def _delete_round_files(dropped):
    for record in dropped:
        for path in (rounds_root() / f'{record["id"]}.json', round_state_path(record['id'])):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.warning('Could not remove old house round %s', path, exc_info=True)


def _save_with_fixes(row, changes=()):
    """Roll back the appended bytes if the settings mutation refuses publication."""
    rows = [*row['fixes'], *changes]
    path = state_root() / 'fixes.jsonl'
    offset = path.stat().st_size if path.exists() else 0
    existed = path.exists()
    try:
        if rows:
            path.parent.mkdir(parents=True, exist_ok=True)
            data = ''.join(json.dumps(r, ensure_ascii=False, allow_nan=False) + '\n' for r in rows).encode('utf-8')
            with path.open('ab') as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
        row['fixes'] = []
        _save(row)
    except Exception:
        if path.exists():
            with path.open('r+b') as file:
                file.truncate(offset)
            if not existed:
                path.unlink()
        raise


def draft_finished(run):
    with _LOCK:
        row = _state()
        return bool(row['pruned_runs'].get(run, {}).get('draft') or any(
            r['kind'] == 'draft' and r.get('run') == run for r in row['rounds']))


def director_round_count(run):
    with _LOCK:
        row = _state()
        return row['pruned_runs'].get(run, {}).get('director', 0) + sum(
            r['kind'] == 'director' and r.get('run') == run for r in row['rounds'])


@_edit_timed('round')
def _append_round(row, plan, kind, note='', cost=None, run=None, base=None, changes=(), step=None, partial=False,
                  *, restored_from=None, normalized=False, raw_building_edit=()):
    """Called with _LOCK held; file, pointer and fixes form one mutation."""
    round_id = max(max((r['id'] for r in row['rounds']), default=0), row.get('last_round', 0)) + 1
    at = datetime.now(timezone.utc).isoformat()
    stale = base is not None and base != row['current']
    record = {'id': round_id, 'kind': kind, 'created': at, 'note': note,
              'cost': cost, 'run': run, 'stale': stale, 'lighting': lighting_fingerprint(plan)}
    if step is not None:
        record['step'] = deepcopy(step)
    if partial:
        record['partial'] = True
    if restored_from is not None:
        record['restored_from'] = restored_from
    if raw_building_edit:
        record['raw_building_edit'] = list(raw_building_edit)
    root = rounds_root()
    root.mkdir(parents=True, exist_ok=True)
    target = root / f'{round_id}.json'
    # A same-directory temp file keeps the rename on the same filesystem.
    temp_path = None
    try:
        # Serialized once: the file and the write-through read cache share this text.
        text = json.dumps(plan, ensure_ascii=False, allow_nan=False)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=root,
                                         suffix='.tmp', delete=False) as file:
            temp_path = Path(file.name)
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_path, target)
        row['rounds'].append(record)
        if not stale:
            if row['published'] is None and row['current'] is not None and state_root() == Path(DATA_DIR):
                row['published'] = row['current']
            row['current'] = round_id
        if kind == 'load':
            atomic_json(round_state_path(round_id), house_state(row))
        dropped = _prune_history(row)
        _save_with_fixes(row, ({**change, 'round': round_id, 'at': at} for change in changes))
        if not stale:
            _write_through(row, text, normalized)
    except Exception:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        round_state_path(round_id).unlink(missing_ok=True)
        raise
    _delete_round_files(dropped)
    return round_id


def push_round(plan: dict, kind: str, note: str = '', cost: float | None = None,
               run: str | None = None, base: int | None = None, step: dict | None = None,
               generation: int | None = None) -> int:
    with LIFECYCLE, _LOCK:
        row = _state()
        if generation is not None and generation != row['generation']:
            raise StaleGeneration('The house was started over. Discard this result.')
        if kind not in _KINDS:
            raise ValueError('Unknown twin round kind.')
        _check_base(base)
        previous = _read_round(row, row['current']) if row['current'] is not None else None
        plan, _ = twin_plan.normalize(plan)
        model, _ = twin_model_bridge.assemble(plan, previous=previous, preserve_read_rooms=kind == 'build')
        return _append_round(row, model, kind, note, cost, run, base, step=step)


def update_current(mutator, kind, note='', step=None, cost=None, generation=None, *, state_mutator=None,
                   partial=False, preserve_joint_order=False) -> int:
    """Publish a latest-plan mutation and any paired state changes in one save."""
    with LIFECYCLE, _LOCK:
        row = _state()
        if generation is not None and generation != row['generation']:
            raise StaleGeneration('The house was started over. Discard this result.')
        if kind not in _KINDS:
            raise ValueError('Unknown twin round kind.')
        before = _read_round(row, row['current']) if row['current'] is not None else None
        flat = twin_model_bridge.flatten(before) if before is not None else None
        plan, _ = twin_plan.normalize(mutator(flat))
        model, _ = twin_model_bridge.assemble(plan, previous=before, preserve_read_rooms=kind == 'build',
                                              preserve_read_lines=kind == 'build',
                                              preserve_joint_order=preserve_joint_order)
        if state_mutator is not None:
            state_mutator(row)
        return _append_round(row, model, kind, note=note, cost=cost, step=step, partial=partial)


def _director_normalize(model):
    """A director round may never publish a connected model that still drifts."""
    first, _ = twin_model.normalize(model)
    second, _ = twin_model.normalize(first)
    if _director_json(first) != _director_json(second):
        def changed(a, b, path=''):
            if _director_json(a) == _director_json(b):
                return []
            if isinstance(a, dict) and isinstance(b, dict):
                return [p for k in sorted(a.keys() | b.keys()) for p in
                        (changed(a[k], b[k], f'{path}.{k}'.lstrip('.'))
                         if k in a and k in b else [f'{path}.{k}'.lstrip('.')])]
            if isinstance(a, list) and isinstance(b, list):
                return [p for i in range(max(len(a), len(b))) for p in
                        (changed(a[i], b[i], f'{path}[{i}]')
                         if i < len(a) and i < len(b) else [f'{path}[{i}]'])]
            return [path]
        raise twin_plan.DirectorUnsafe('The art director could not produce a stable plan. '
                                       'Changed records: ' + ', '.join(changed(first, second)) +
                                       '. Nothing was saved.')
    return first


def _director_json(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def update_model(mutator, kind='edit', note='', changes=(), generation=None, *, state_mutator=None,
                 return_model=False, preserve_room_polygons=False, cost=None, run=None,
                 base=None, building_fields=None, building_ids=None) -> int | None | tuple[int | None, dict, bool]:
    """Publish a connected edit; validated building_fields preserve the raw house."""
    with LIFECYCLE, _LOCK:
        row = _state()
        was_normalized = _READ_NORMALIZED and _READ_KEY == _read_key(row)
        if generation is not None and generation != row['generation']:
            raise StaleGeneration('The house was started over. Discard this result.')
        if kind not in _KINDS:
            raise ValueError('Unknown twin round kind.')
        _check_base(base)
        if row['current'] is None:
            raise ValueError('There is no house yet.')
        before = (deepcopy(_READ_MODEL) if _READ_MODEL is not None and _READ_KEY == _read_key(row)
                  else _read_round(row, row['current']))
        if building_fields is not None:
            # Setup actions validate their scalar fields and may restore or
            # clear stale survey evidence. Refuse unrelated structural changes.
            if kind != 'edit' or not building_fields or any(
                    not set(fields) <= {'name', 'kind', 'position', 'rotation', 'survey_body'}
                    for fields in building_fields.values()):
                raise ValueError('Choose a building detail to change.')
            model = mutator(deepcopy(before))
            expected = deepcopy(before)
            for building in expected['buildings']:
                if building['id'] in building_fields:
                    candidate = next(b for b in model['buildings'] if b['id'] == building['id'])
                    for field in building_fields[building['id']]:
                        if field == 'survey_body' and field not in candidate:
                            building.pop(field, None)
                        elif field in candidate:
                            building[field] = deepcopy(candidate[field])
            if model != expected:
                raise ValueError('The building edit changed unrelated house records. Nothing was saved.')
            normalized = False
        elif kind == 'director':
            from services import twin_cost
            if director_round_count(run) >= twin_cost.ROUND_CAP:
                raise twin_plan.DirectorUnsafe('round cap reached')
            candidate = mutator(deepcopy(before))
            twin_plan.assert_director_preserved(before, candidate)
            # Graft only the accepted additions/roles onto the raw stored house.
            # Normalization is a read-only stability check, never the published data.
            model = deepcopy(before)
            for name in twin_plan.DIRECTOR_LISTS:
                additions = candidate['site'].get(name, [])[len(before['site'].get(name, [])):]
                if additions:
                    model['site'].setdefault(name, []).extend(deepcopy(additions))
            if 'materials' in candidate:
                model['materials'] = deepcopy(candidate['materials'])
            checked = _director_normalize(model)
            normalized = _director_json(model) == _director_json(checked)
        else:
            model, _ = twin_model.normalize(mutator(before), preserve_room_polygons=preserve_room_polygons, building_ids=building_ids)
            normalized = building_ids is None or was_normalized
        if state_mutator is not None:
            state_mutator(row)
        if kind == 'director':
            twin_plan.assert_director_preserved(before, model)
            if _director_json(before) == _director_json(model):
                return (None, deepcopy(before), was_normalized) if return_model else None
        elif building_fields is None:
            _follow_place(row, model)
        round_id = _append_round(row, model, kind, note=note, changes=changes, normalized=normalized,
                                 cost=cost, run=run, base=base,
                                 raw_building_edit=tuple(building_fields or ()))
        return (round_id, deepcopy(_READ_MODEL), normalized) if return_model else round_id


def _restore_load_state(row, target):
    """Return to the place on the other side of a load, never an ordinary edit."""
    records = {r['id']: r for r in row['rounds']}
    # Revert appends a new round. Its logical position is the round it copied;
    # using its new id would miss a redo forward onto the load just undone.
    current = records.get(row['current'], {}).get('restored_from', row['current'])
    target = records[target].get('restored_from', target)
    if current is None:
        return False, target
    low, high = sorted((target, current))
    crossed = [r['id'] for r in row['rounds'] if r['kind'] == 'load' and low < r['id'] <= high]
    if not crossed:
        return False, target
    earlier = sorted((r['id'] for r in row['rounds'] if r['id'] <= target), reverse=True)
    later = sorted(r['id'] for r in row['rounds'] if target <= r['id'] < min(crossed))
    for candidate in [*earlier, *later]:
        path = round_state_path(candidate)
        if path.exists():
            row.update(json.loads(path.read_text(encoding='utf-8')))
            return True, target
    return False, target


def revert(round_id: int, generation=None) -> int:
    """Copy a historical plan into a new current round and return its int id."""
    from services.twin_street_houses import workspace, workspace_ready, RESET_MESSAGE
    with _LOCK:
        # The household may leave it out; a street workspace must say which house it means.
        expected = generation if generation is not None or workspace.get() else _state()['generation']
    with LIFECYCLE, _LOCK:
        if workspace.get() and (expected is None or not workspace_ready(workspace.get())):
            raise StaleGeneration(RESET_MESSAGE)
        row = _state()
        if expected != row['generation']:
            raise StaleGeneration(RESET_MESSAGE if workspace.get()
                                  else 'The house was started over. Discard this result.')
        if not workspace.get() and build_running():
            raise ValueError('Stop the build before returning to an earlier house.')
        plan = _read_round(row, round_id)
        restored, origin = _restore_load_state(row, round_id)
        previous = max((r['id'] for r in row['rounds']
                        if r['id'] < row['current'] and not r.get('stale')), default=None)
        undoing_director = round_id == previous and any(
            r['id'] == row['current'] and r['kind'] == 'director' for r in row['rounds'])
        low, high = sorted((round_id, row['current']))
        # History permits multi-round jumps in either direction. An ordinary
        # edit at either endpoint must not hide raw edits inside the span.
        raw_buildings = {bid for record in row['rounds'] if low <= record['id'] <= high
                         for bid in record.get('raw_building_edit', ())}
        if not restored and raw_buildings:
            # The historical model owns these details on undo/redo. Reapplying
            # the newer registry name here would corrupt the restored house.
            details = {b['id']: b for b in twin_place.migrate({}, plan)['buildings']}
            for building in _place(row)['buildings']:
                if building['id'] in raw_buildings and building['id'] in details:
                    for field in ('name', 'kind'):
                        building[field] = details[building['id']][field]
        if not restored and not undoing_director:
            _follow_place(row, plan)
        _follow_tombstones(row, round_id)
        return _append_round(row, plan, 'revert', restored_from=origin,
                             raw_building_edit=sorted(raw_buildings))


def _follow_tombstones(row, round_id):
    """A delete made after the round returned to is undone, so is its tombstone
    (M13); returning to the delete's round again (redo) restores it."""
    stones = row.get('tombstones', []) + row.get('undone_tombstones', [])
    later = lambda t: isinstance(t.get('round'), int) and t['round'] > round_id
    row['tombstones'] = [t for t in stones if not later(t)]
    row['undone_tombstones'] = [t for t in stones if later(t)]


def _follow_place(row, plan):
    """Reconcile a normalized whole-plan save in the same state mutation."""
    registry = _place(row)
    by_id = {b['id']: b for b in registry['buildings']}
    for migrated in twin_place.migrate({}, plan)['buildings']:
        if migrated['id'] not in by_id:
            registry['buildings'].append(migrated)
            by_id[migrated['id']] = migrated
    for building in plan['buildings']:
        record = by_id[building['id']]
        building['name'] = record['name']
        # Legacy plans have no kind field; retain that implicit representation.
        if 'kind' in building:
            building['kind'] = record['kind']


def _leaf(plan, path):
    value = plan
    for key, selector in re.findall(r'([^.[\]]+)|\[([^\]]+)\]', path):
        try:
            if not selector:
                value = value[key]
            elif selector.startswith(('id=', 'name=')):
                field, selected = selector.split('=', 1)
                value = next(item for item in value if isinstance(item, dict)
                             and field in item and str(item[field]) == selected)
            else:
                value = value[int(selector)]
        except (KeyError, IndexError, TypeError, ValueError, StopIteration):
            return None
    return deepcopy(value)


def _fix_kind(path, plan=None):
    if path.startswith('site.compose_overrides'):
        return None
    match = re.fullmatch(r'(site\.(?:furniture|devices)\[[^\]]+\])\.at(?:\[\d+\])?', path)
    if match and plan is not None:
        item = _leaf(plan, match[1]) or {}
        if (item.get('host') or {}).get('piece', {}).get('site') is True:
            return None  # Yard-hosted at is derived; host-local edits log normally.
    if path.startswith('site.'):
        feature = path[5:].split('.', 1)[0].split('[', 1)[0]
        return 'extraction' if feature in ('lot', 'hardscape', 'pool', 'fire_pit', 'fireplaces') else 'yard'
    return 'extraction'


def save_hand_edit(plan: dict, reason: str, base: int | None = None) -> int:
    with LIFECYCLE, _LOCK:
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError('A hand edit needs a reason.')
        _check_base(base)
        row = _state()
        if base is not None and base != row['current']:
            raise StaleRound('The twin has changed. Reload it before saving this edit.')
        previous = _read_round(row, row['current']) if row['current'] is not None else None
        before = twin_model_bridge.flatten(previous) if previous is not None else None
        if before is not None:
            plan = twin_plan.record_compose_overrides(before, plan)
        normalized, _ = twin_plan.normalize(plan)
        _follow_place(row, normalized)
        # Keep raw geometry for the fix log, but log only accepted names/kinds.
        plan = deepcopy(plan)
        by_id = {b['id']: b for b in normalized['buildings']}
        for building in plan.get('buildings', []):
            if isinstance(building, dict) and building.get('id') in by_id:
                accepted = by_id[building['id']]
                building['name'] = accepted['name']
                if 'kind' in building:
                    building['kind'] = accepted['kind']
        # The first save establishes the plan; it corrects no previous leaves.
        # Log the person's edits before normalization drops dependent geometry
        # (e.g. an opening on a removed wall) and shifts positional list items.
        changes = [] if before is None else [
            {'path': path, 'kind': kind, 'before': _leaf(before, path), 'after': _leaf(plan, path),
             'reason': reason}
            for path in twin_plan.diff_paths(before, plan)
            if (kind := _fix_kind(path, plan)) is not None
        ]
        model, _ = twin_model_bridge.assemble(normalized, previous=previous)
        return _append_round(row, model, 'hand', note=reason, base=base, changes=changes)


def fixes() -> list[dict]:
    with _LOCK:
        path = state_root() / 'fixes.jsonl'
        rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line] if path.exists() else []
        return rows + _state()['fixes']


def save_source(kind: str, filename: str, data: bytes, *, content_type: str | None = None,
                part: str | None = None) -> str:
    """Verify photos and render drawings before locking their storage writes."""
    if kind not in ('drawing', 'photo'):
        raise ValueError('A source must be a drawing or photo.')
    if not data:
        raise ValueError('The source is empty.')
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError('The source needs a filename.')
    with _LOCK:
        row = _state()
        if part is not None:
            registry = _place(row)
            _legacy_house(registry, part)
            _check_part(registry, part)
        source_generation = row['generation']
    if kind == 'drawing':
        pages = [(f"{page['page']}.png", base64.b64decode(page['b64']))
                 for page in twin_pdf.render_pages(data)]
        mime, suffix = 'application/pdf', '.pdf'
        total_pages = twin_pdf.page_count(data)
    else:
        try:
            with Image.open(io.BytesIO(data)) as image:
                mime = _PHOTO_MIMES.get(image.format)
                if mime is None:
                    raise ValueError('Photos must be JPEG or PNG images.')
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                upright = ImageOps.exif_transpose(image)
                upright.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
                with io.BytesIO() as output:
                    upright.convert('RGB').save(output, format='JPEG', quality=88)
                    derivative = output.getvalue()
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError('Photos must be readable JPEG or PNG images.') from exc
        suffix = '.png' if mime == 'image/png' else '.jpg'
        pages = []
    source_id = uuid.uuid4().hex
    record = {'id': source_id, 'kind': kind, 'filename': filename,
              'pages': len(pages) if kind == 'drawing' else 1, 'mime': mime,
              'part': 'house' if part is None and kind == 'drawing' else part}
    if kind == 'drawing':
        record['total_pages'] = total_pages
    root = Path(DATA_DIR) / 'sources' / source_id
    try:
        with LIFECYCLE, _LOCK:
            if source_generation != _state()['generation']:
                raise StaleGeneration('The house was started over during the upload.')
            root.mkdir(parents=True)
            (root / ('original' + suffix)).write_bytes(data)
            if kind == 'photo':
                (root / 'model.jpg').write_bytes(derivative)
            for name, png in pages:
                (root / name).write_bytes(png)
        if kind == 'drawing':
            for page in range(1, record['pages'] + 1):
                with twin_pdf.render_page(data, page, dpi=300, max_side=7200,
                                          grayscale=True) as master:
                    _write_master(root / f'master-{page}.png', master, source_generation)
        with _LOCK:
            if source_generation != _state()['generation']:
                raise StaleGeneration('The house was started over during the upload.')
            row = _state()
            registry = _place(row)
            if part is not None:
                _legacy_house(registry, part)
                _check_part(registry, part)
            elif kind == 'drawing':
                _legacy_house(registry)
            if kind == 'photo':
                registry['photo_tags'][source_id] = ([part] if part is not None else
                                                    [*[b['id'] for b in registry['buildings']], twin_place.LOT])
            row['sources'].append(record)
            _save(row)
    except Exception:
        with LIFECYCLE, _LOCK:
            if root.exists():
                shutil.rmtree(root)
        raise
    return source_id


def _write_master(target, image, source_generation):
    """Stream a PNG to an adjacent temporary file, then publish it atomically."""
    with LIFECYCLE:
        with _LOCK:
            if source_generation != _state()['generation']:
                raise StaleGeneration('The house was started over while rendering the sheet.')
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, suffix='.tmp', delete=False) as file:
                temp_path = Path(file.name)
                image.save(file, format='PNG')
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp_path, target)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)


def sources() -> list[dict]:
    with _LOCK:
        return _state()['sources']


def source_image_count(source) -> int:
    """Count upload metadata without opening or decoding the underlying file."""
    if isinstance(source, str):
        source = next((s for s in sources() if s['id'] == source), {})
    count = source.get('image_count', source.get('pages', 1))
    return count if type(count) is int and count > 0 else 1


def _source_page(row, source_id, page):
    source = next((s for s in row['sources'] if s['id'] == source_id), None)
    if source is None:
        raise ValueError('The source does not exist.')
    if type(page) is not int or not 1 <= page <= source['pages']:
        raise ValueError('Source page numbers are 1-based and must exist.')
    return source


def _box(box):
    if (not isinstance(box, (list, tuple)) or len(box) != 4
            or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in box)
            or box[0] >= box[2] or box[1] >= box[3]):
        raise ValueError('A box must be [x0, y0, x1, y1] within 0..1 with positive area.')
    return list(box)


def set_page_roles(rows) -> None:
    """Replace all page roles only after every supplied row has validated."""
    if not isinstance(rows, list):
        raise ValueError('Page roles must be a list.')
    with _LOCK:
        row = _state()
        registry = _place(row)
        checked = []
        for item in rows:
            if not isinstance(item, dict):
                raise ValueError('A page role must be an object.')
            _source_page(row, item.get('source'), item.get('page'))
            if not isinstance(item.get('role'), str) or item['role'] not in _PAGE_ROLES:
                raise ValueError('Unknown page role.')
            building = item.get('building')
            if 'building' not in item:
                building = twin_place.LOT if item['role'] == 'plot' else 'house'
            _legacy_house(registry, building)
            _check_part(registry, building)
            roles = twin_place.LOT_ROLES if building == twin_place.LOT else twin_place.BUILDING_ROLES
            if item['role'] not in roles:
                raise ValueError('That page role does not fit this part of your place.')
            level = item.get('level')
            if level is not None and (not isinstance(level, str) or not level.strip() or len(level) > 80):
                raise ValueError('A level must be null or a non-empty string of at most 80 characters.')
            box = None if item.get('box') is None else _box(item['box'])
            checked.append({'source': item['source'], 'page': item['page'],
                            'role': item['role'], 'level': level,
                            'box': box, 'building': building})
        row['page_roles'] = checked
        _follow_drawing_rows(row)
        _clear_plot_read(row)
        _save(row)


def page_roles() -> list[dict]:
    with _LOCK:
        return _state()['page_roles']


def registrations() -> list[dict]:
    """Return the saved sheet placements without exposing store internals."""
    with _LOCK:
        return _state()['registrations']


def _set_registration(row, source_id, page, level, reg):
    """Validate a registration into a private snapshot for a single publication."""
    if not isinstance(reg, dict):
        raise ValueError('A registration must be an object.')
    _source_page(row, source_id, page)
    row['registrations'] = [r for r in row['registrations']
                            if (r['source'], r['page'], r['level']) != (source_id, page, level)]
    row['registrations'].append({'source': source_id, 'page': page,
                                 'level': deepcopy(level), 'reg': deepcopy(reg)})


def set_registration(source_id, page, level, reg) -> None:
    with _LOCK:
        row = _state()
        _set_registration(row, source_id, page, level, reg)
        _save(row)


def registration(source_id, page, level) -> dict | None:
    with _LOCK:
        return next((r['reg'] for r in _state()['registrations']
                     if (r['source'], r['page'], r['level']) == (source_id, page, level)), None)


def clear_registration(source_id, page, level) -> None:
    with _LOCK:
        row = _state()
        row['registrations'] = [r for r in row['registrations']
                                if (r['source'], r['page'], r['level']) != (source_id, page, level)]
        _save(row)


def page_image(source_id, page) -> bytes:
    """Return the model-sized PNG for the sheet underlay."""
    with _LOCK:
        source = _source_page(_state(), source_id, page)
        if source['kind'] != 'drawing':
            raise ValueError('A sheet must be a drawing source.')
        return (Path(DATA_DIR) / 'sources' / source['id'] / f'{page}.png').read_bytes()


def master_size(source_id, page):
    """Read only the PNG signature and IHDR; legacy masters stay lazy."""
    with _LOCK:
        source = _source_page(_state(), source_id, page)
        target = Path(DATA_DIR) / 'sources' / source['id'] / f'master-{page}.png'
        try:
            with target.open('rb') as file:
                header = file.read(24)
            if len(header) != 24 or header[:16] != b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR':
                return None
            width, height = struct.unpack('>II', header[16:24])
            return [width, height] if 0 < width <= 7200 and 0 < height <= 7200 else None
        except OSError:
            return None


def _master_image(source_id, page) -> Image.Image:
    """Backfill pre-master uploads without holding the store lock while rendering."""
    with _LOCK:
        # Validate first so invalid/unhashable source or page values still raise ValueError.
        _source_page(_state(), source_id, page)
        key = (source_id, page)
        page_lock = _MASTER_LOCKS.get(key)
        if page_lock is None:
            page_lock = threading.Lock()
            _MASTER_LOCKS[key] = page_lock
    with page_lock:
        with _LOCK:
            row = _state()
            source = _source_page(row, source_id, page)
            if source['kind'] != 'drawing':
                raise ValueError('A sheet must be a drawing source.')
            root = Path(DATA_DIR) / 'sources' / source['id']
            target = root / f'master-{page}.png'
            source_generation = row['generation']
            cached = target.read_bytes() if target.is_file() else None
        if cached is not None:
            try:
                image = Image.open(io.BytesIO(cached))
                try:
                    image.load()  # Detect truncated pixel data as well as invalid headers.
                except Exception:
                    image.close()
                    raise
                return image
            except (OSError, SyntaxError, ValueError):
                with LIFECYCLE, _LOCK:
                    if source_generation != _state()['generation']:
                        raise StaleGeneration('The house was started over while reading the sheet.')
                    target.unlink(missing_ok=True)
        with _LOCK:
            if source_generation != _state()['generation']:
                raise StaleGeneration('The house was started over while reading the sheet.')
            pdf = (root / 'original.pdf').read_bytes()
        image = twin_pdf.render_page(pdf, page, dpi=300, max_side=7200, grayscale=True)
        try:
            _write_master(target, image, source_generation)
        except Exception:
            image.close()
            raise
        return image


def master_image(source_id, page) -> Image.Image:
    """Open a full-resolution drawing page. The caller closes the image."""
    return _master_image(source_id, page)


def crop(source_id, page, box, max_side=2048) -> dict:
    """Crop the full-resolution sheet, shrinking only when needed for the caller."""
    box = _box(box)
    if type(max_side) is not int or max_side <= 0:
        raise ValueError('The crop size limit must be a positive integer.')
    with _master_image(source_id, page) as master:
        width, height = master.size
        bounds = (math.floor(box[0] * width), math.floor(box[1] * height),
                  math.ceil(box[2] * width), math.ceil(box[3] * height))
        with master.crop(bounds) as image:
            image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            with io.BytesIO() as output:
                image.save(output, format='PNG')
                return {'mime': 'image/png', 'b64': base64.b64encode(output.getvalue()).decode('ascii'),
                        'box': box, 'size': list(image.size), 'master': [width, height]}


def crop_to_master(crop, uv) -> list:
    """Map crop-normalised coordinates to pixels in the full-resolution master."""
    return twin_place.to_master(crop, uv)


def source_images(source_id: str, pages: list[int] | None = None) -> list[dict]:
    with _LOCK:
        source = next((s for s in _state()['sources'] if s['id'] == source_id), None)
        if source is None:
            raise KeyError(source_id)
        selected = list(range(1, source['pages'] + 1)) if pages is None else pages
        if not isinstance(selected, list) or any(type(p) is not int or not 1 <= p <= source['pages']
                                                 for p in selected):
            raise ValueError('Source page numbers are 1-based and must exist.')
        root = Path(DATA_DIR) / 'sources' / source['id']
        images = []
        for page in selected:
            if source['kind'] == 'drawing':
                path, mime = root / f'{page}.png', 'image/png'
            else:
                path, mime = root / 'model.jpg', 'image/jpeg'
                if not path.is_file():  # Sources uploaded before model derivatives existed.
                    mime = source['mime']
                    path = root / ('original.png' if mime == 'image/png' else 'original.jpg')
            images.append({'mime': mime, 'b64': base64.b64encode(path.read_bytes()).decode('ascii')})
        return images
