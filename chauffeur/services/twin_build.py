"""Restartable, piece-by-piece house builds from cropped drawing reads.

The lifecycle lock covers publication, never a reader call. Stopped streams
keep complete pieces as a partial round; only complete replies can be cached.
"""
from copy import deepcopy
import base64
import hashlib
import inspect
from io import BytesIO
from itertools import chain
import json
import logging
import math
import os
from pathlib import Path
import re
from statistics import median
import tempfile
import threading
import time
from urllib.parse import quote
import uuid

from PIL import Image

from services import (llm, llm_stream, twin_blocks, twin_compose, twin_cost, twin_details, twin_draft, twin_library,
                      twin_garage_wall, twin_joints, twin_place, twin_plan, twin_porch_photos, twin_reads, twin_register,
                      twin_model, twin_model_bridge, twin_model_graph, twin_roof_derive, twin_roof_issues,
                      twin_roof_photos, twin_roof_gables, twin_facade_photos, twin_facade_apply, twin_stairs, twin_store, twin_wing_roofs,
                      twin_stream)
from services.twin_site_shapes import pieces as site_pieces
from services.twin_floors import opening_reference
from services.twin_model_supports import CHOICE_FIELDS, carry_fields, frame_point, is_supported, normalize_host
from services.twin_model_roofs import choice_block, ownership_rect, valley_extended

_LOCK = threading.RLock()
_BUILDS = {}
_WORKERS = {}
_ACTIVE = ('running', 'paused', 'checkpoint')
_FULL = [0, 0, 1, 1]
_WALL_TOLERANCE = 1  # feet, shared by wall identity and rooms-read overlap trimming
_WALL_PARALLEL_COS = math.cos(math.radians(10))
_REATTACH_CLAMP_FT = .5
_SAME_ROOF_PLATE_TOLERANCE = 3  # feet
_SAME_ROOF_MIN_OVERLAP = .7
_MAX_READ_RISER_FT = 7.75 / 12
_DEFAULT_FLOOR_FRAMING_FT = 1.08
PHOTO_BATCH_LIMIT = twin_reads.PHOTO_BATCH_LIMIT
_MIN_PHOTO_CEILING_FT = 6
_MAX_PHOTO_CEILING_FT = 14
_HEIGHT_READ_LIMIT = 3
_HEIGHT_AGREEMENT_FT = .6 + 1e-9
_DRAWN_HEIGHT_SOURCES = ('note', 'section', 'elevation')
_OPENING_ROUNDING_FT = .01  # draft coordinates are printed to hundredths
_clock = time.monotonic
_REAL_READER = twin_reads.read
logger = logging.getLogger(__name__)
_LABELS = {'roof': 'Roof sections', 'pitch': 'Roof slopes', 'plot': 'Lot',
           'draft': 'Reading the drawings', 'draft_rooms': 'Rooms',
           'draft_tiles': 'Floor details', 'stair_detail': 'Stair detail',
           'site': 'Yard', 'compose': 'Plants and beds', 'finishes': 'Colours and finishes'}
STREAM_PATHS = {'building.levels': 'outline', 'building.walls': 'walls',
                'building.openings': 'doors and windows', 'building.fixtures': 'fixtures',
                'building.rooms': 'rooms', 'building.roof.sections': 'roofs',
                'rooms': 'rooms', 'walls': 'walls'}


class _ReadError(ValueError):
    """An unsuccessful reader reply leaves the step retryable, without a cache."""

    def __init__(self, message, *, dropped=False):
        super().__init__(message)
        self.dropped = dropped


def _step(kind, row=None, level=None, pause=None, name=None):
    row = row or {}
    sid = f'{kind}:{level}' if level else kind
    return {'id': sid, 'kind': kind, 'label': name or _LABELS.get(kind, kind.replace('_', ' ').capitalize()),
            'pause': pause, 'source': row.get('source'), 'page': row.get('page'),
            'level': level, 'box': deepcopy(row.get('box')), 'status': 'pending',
            'level_name': row.get('level') or level}


def _level_name(name):
    return ''.join((name or '').split()).casefold()


def _unique_floors(rows, name_key='level'):
    """One storey per named floor; unnamed sheets cannot be safely combined."""
    seen, floors = set(), []
    for row in rows:
        name = _level_name(row.get(name_key))
        if name and name in seen:
            continue
        seen.add(name)
        floors.append(row)
    return floors


def _rooms_steps(floors):
    """One independently retryable rooms read per named floor, with all its crops."""
    steps = []
    for index, row in enumerate(_unique_floors(floors)):
        level = f'L{index + 1}'
        name = row.get('level') or f'Floor {index + 1}'
        step = _step('draft_rooms', {**row, 'level': name}, level, name=f'Rooms, {name}')
        step['id'] = f'draft_rooms-{index + 1}'
        step['removed_steps'] = ['draft_rooms']
        step['pages'] = deepcopy([p for p in floors if p is row or (
            _level_name(row.get('level')) and _level_name(p.get('level')) == _level_name(row.get('level')))])
        steps.append(step)
    return steps


def rooms_reads(floors):
    """Describe the independently costed rooms reads for the supplied floors."""
    return _rooms_steps(floors)


def plan_steps(page_roles, photos, plot, *, part=None, placement=None, has_lot=False, compose=True):
    """Static skeleton; wing steps are inserted only after an accepted read."""
    if part == 'lot':
        steps = [_step('lot', plot[0]) if placement else _step('plot', plot[0], pause='lot_placement'),
                 _step('site', plot[0])]
        if compose:
            steps.append(_step('compose'))
        return steps
    steps = []
    floors = sorted((r for r in page_roles if r['role'] == 'floor'),
                    key=lambda r: (r['page'], r.get('box') or _FULL, r.get('source', '')))
    if part is not None and not floors:
        return [_step('shell')] + ([_step('compose')] if compose else [])
    if part is not None:
        return ([_step('draft'), *_rooms_steps(floors)]
                + ([_step('finishes')] if photos else [])
                + ([_step('fit', pause='lot_placement')] if has_lot else [])
                + ([_step('compose')] if compose else []))
    for index, row in enumerate(_unique_floors(floors)):
        level = f'L{index + 1}'
        row = {**row, 'level': row.get('level') or f'Floor {index + 1}'}
        kind, pause = ('outline', 'scale_outline') if index == 0 else ('registration', 'level_registration')
        steps.append(_step(kind, row, level, pause, f"{row.get('level') or level} outline"))
        steps.extend(_step(k, row, level, name=f"{row.get('level') or level} {k}")
                     for k in ('openings', 'rooms'))
    roof = next((r for r in page_roles if r['role'] == 'roof'), None)
    if roof:
        steps.append(_step('roof', roof))
        if photos:
            steps.append(_step('pitch'))
    if plot and part is None:
        steps.extend((_step('plot', plot[0], pause='lot_placement'), _step('site', plot[0])))
    if photos:
        steps.append(_step('finishes'))
    if part is not None and has_lot:
        steps.append(_step('fit', pause='lot_placement'))
    if compose:
        steps.append(_step('compose'))
    return steps


def _root(bid):
    if not isinstance(bid, str) or not re.fullmatch(r'[a-f0-9]{32}', bid):
        raise KeyError(bid)
    return Path(twin_store.DATA_DIR) / 'builds' / bid


def _atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         suffix='.tmp', delete=False) as file:
            temporary = Path(file.name)
            json.dump(value, file, ensure_ascii=False, allow_nan=False)
            file.flush()
            os.fsync(file.fileno())
        for attempt in range(5):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(.02)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def _get(bid):
    if bid not in _BUILDS:
        try:
            _BUILDS[bid] = json.loads((_root(bid) / 'state.json').read_text(encoding='utf-8'))
            build = _BUILDS[bid]
            # A settled piece page can reach disk just before state.json.
            # Its sequence numbers must never be reused after a restart.
            if isinstance(build.get('events'), list) and isinstance(build.get('seq'), int):
                build['seq'] = max([build['seq'], *(e['seq'] for e in _events(build, 0))])
        except FileNotFoundError:
            raise KeyError(bid) from None
    build = _BUILDS[bid]
    if build['generation'] != twin_store.generation():
        _BUILDS.pop(bid, None)
        raise twin_store.StaleGeneration('The house was started over.')
    # Old versions persisted consent. A loaded marker has no live attempt.
    if any('recompose' in step for step in build['steps']):
        for step in build['steps']:
            step.pop('recompose', None)
        _save(build)
    return build


def _save(build):
    if build['generation'] != twin_store.generation():
        raise twin_store.StaleGeneration('The house was started over.')
    _atomic(_root(build['id']) / 'state.json', build)


def _event(build, event_type, **fields):
    if event_type == 'settled':
        _page_pieces(build, fields['step'])
    build['seq'] += 1
    build['events'].append({'seq': build['seq'], 'type': event_type, **deepcopy(fields)})


def _page_pieces(build, step):
    pieces = [e for e in build['events'] if e['type'] == 'piece' and e.get('step') == step]
    if pieces:
        _atomic(_root(build['id']) / 'pieces' / f"{pieces[-1]['seq']}.json", pieces)
        seqs = {e['seq'] for e in pieces}
        build['events'] = [e for e in build['events'] if e['seq'] not in seqs]


def _events(build, since):
    events = [e for e in build['events'] if e['seq'] > since]
    for page in (_root(build['id']) / 'pieces').glob('*.json'):
        if int(page.stem) > since:
            events.extend(e for e in json.loads(page.read_text(encoding='utf-8')) if e['seq'] > since)
    # A crash between writing a page and saving state can leave both copies.
    return sorted({e['seq']: e for e in events}.values(), key=lambda e: e['seq'])


def _persisted_items(build, step):
    events = _events(build, 0)
    # A reset with `after` dropped only one refused attempt's pieces (they left the events then);
    # the pieces before it stay this step's.
    after = max((e['seq'] for e in events if e.get('step') == step['id']
                 and e['type'] in ('stream_reset', 'settled') and 'after' not in e), default=0)
    keys = {'level': 'levels', 'wall': 'walls', 'opening': 'openings',
            'fixture': 'fixtures', 'room': 'rooms', 'roof': 'sections'}
    paths = {keys[kind]: ('building.' if step['kind'] == 'draft' else '') + keys[kind]
             for kind in keys}
    paths['sections'] = 'building.roof.sections'
    return [(e.get('path') or paths[keys[e['kind']]], e['piece']) for e in events
            if e['type'] == 'piece' and e.get('step') == step['id'] and e['seq'] > after]


def _live(build, ticket):
    return (_BUILDS.get(build['id']) is build and build['state'] == 'running'
            and _WORKERS.get(build['id'], {}).get('ticket') == ticket
            and build['generation'] == twin_store.generation())


def running():
    with _LOCK:
        return any(b['state'] in _ACTIVE for b in _BUILDS.values())


def stop_for_start_over():
    """Called under LIFECYCLE: paused and checkpoint builds stop; a running one
    must be stopped first. A stopped read still in flight is let go, since its
    late answer is refused by the generation check."""
    with _LOCK:
        if any(b['state'] == 'running' for b in _BUILDS.values()):
            raise ValueError('Stop the build before starting over.')
        for build in _BUILDS.values():
            if build['state'] in ('paused', 'checkpoint'):
                build['state'] = 'stopped'
                _save(build)


def latest():
    """Return the current generation's most recently saved build id, if any."""
    with twin_store.LIFECYCLE, _LOCK:
        generation = twin_store.generation()
        saved = []
        for bid, build in _BUILDS.items():
            if build['generation'] != generation:
                continue
            try:
                modified = (_root(bid) / 'state.json').stat().st_mtime_ns
            except FileNotFoundError:
                continue
            saved.append((modified, bid))
        return max(saved)[1] if saved else None


def status(build_id, since=0):
    with twin_store.LIFECYCLE, _LOCK:
        build = _get(build_id)
        if build['state'] == 'stopped':
            _spend(build)
        runtime = _WORKERS.get(build_id, {})
        return deepcopy({'part': build['inputs'].get('part'), 'next': build.get('next'),
                         'streaming': build['state'] == 'running' and bool(runtime.get('stream')),
                         'stopping': build['state'] == 'stopped' and bool(runtime.get('busy')),
                         'roof_flags': [flag for step in build['steps'] for flag in step.get('roof_flags', [])],
                          **{key: (_events(build, since)
                               if key == 'events' else build[key])
                         for key in ('id', 'state', 'steps', 'events', 'seq', 'pause', 'cost')}})


def height_read_estimate(photos):
    return _HEIGHT_READ_LIMIT * twin_cost.estimate('heights', min(PHOTO_BATCH_LIMIT, photos)) if photos else 0


def remaining_estimate(build_id):
    with twin_store.LIFECYCLE, _LOCK:
        build = _get(build_id)
        # Running: what is left. Stopped or at a checkpoint: what Continue would read.
        if build['state'] not in ('running', 'stopped', 'checkpoint'):
            return None
        pages = [p for p in twin_store.page_roles() if p.get('building') == build['inputs'].get('part')]
        photos = sum(twin_store.source_image_count(source) for source in build['inputs'].get('photos', []))
        remaining = []
        for step in build['steps']:
            kind = step['kind']
            if step['status'] == 'done' or kind not in twin_reads.MAX_OUTPUT:
                continue
            images = (len(step['pages'] if 'pages' in step else _draft_pages(build, floors_only=True)) if kind == 'draft_rooms'
                      else len(pages) + photos if kind == 'draft' else photos if kind == 'finishes' else 1)
            estimate = step.get('estimate')
            if estimate is None:
                estimate = twin_cost.estimate(kind, images)
                if kind == 'draft' and photos:
                    estimate += height_read_estimate(photos)
                    estimate += twin_cost.estimate('porch_measure', min(PHOTO_BATCH_LIMIT, photos))
                    estimate += min(6, photos) * twin_cost.estimate('facade_measure', 2)
                    estimate += twin_cost.estimate_roof_measure(photos)
                    estimate += twin_cost.estimate_gable_trace(photos)
                if kind == 'draft_tiles':
                    estimate = sum(_page_tile_count(row) for row in step['pages'][:1]) * twin_cost.estimate(kind, 2)
                elif kind == 'stair_detail':
                    estimate = twin_cost.estimate(kind, len({row['view_level'] for row in step['pages']}))
            if kind == 'draft' and not any(s['kind'] in ('draft_tiles', 'stair_detail')
                                           for s in build['steps']):
                estimate += sum(detail_estimates(_draft_pages(build, floors_only=True)).values())
            remaining.append(estimate)
        return math.fsum(remaining)


def _launch(build, reader, inline):
    ticket = uuid.uuid4().hex
    previous_state = build['state']
    build['state'] = 'running'
    try:
        _save(build)
    except Exception:
        build['state'] = previous_state
        raise
    _WORKERS[build['id']] = {'reader': reader, 'inline': inline, 'ticket': ticket,
                             'busy': True, 'cancels': []}
    return ticket


def _dispatch(build, ticket, reader, inline):
    if inline:
        _run(build, ticket, reader)
    else:
        threading.Thread(target=_run, args=(build, ticket, reader), daemon=True,
                         name=f"twin-build-{build['id'][:8]}").start()


def start(inputs, *, reader=None, inline=False):
    reader = reader or twin_reads.read
    with twin_store.LIFECYCLE, _LOCK:
        if running() or any(worker.get('busy') for worker in _WORKERS.values()):
            raise ValueError('A build is already running.')
        inputs = deepcopy(inputs)
        # Chaining and composition are engine decisions, never caller options.
        inputs.update(compose=True, then=[])
        skipped = []
        if inputs.get('part') == 'place':
            place = twin_store.place()
            pages = twin_store.page_roles()
            parts = ['lot'] if any(r['role'] == 'plot' and r.get('building') == 'lot'
                                  for r in pages) else []
            drawings, shells = [], []
            for building in place['buildings']:
                if any(r['role'] == 'floor' and r.get('building') == building['id'] for r in pages):
                    drawings.append(building['id'])
                elif building.get('footprint'):
                    shells.append(building['id'])
                else:
                    skipped.append(f"Skipped {building['name']}: it has no footprint yet.")
            parts.extend(drawings + shells)
            if not parts:
                raise ValueError('Add a building with drawings or a footprint first.')
            inputs.update(part=parts[0], then=parts[1:], compose=len(parts) == 1)
        build = _create(inputs)
        if inputs.get('then'):
            build['chain_names'] = {b['id']: b['name'] for b in twin_store.place()['buildings']}
        for message in skipped:
            _event(build, 'log', text=message)
        ticket = _launch(build, reader, inline)
    _dispatch(build, ticket, reader, inline)
    return build['id']


def _create(inputs):
    """Create one part under LIFECYCLE then _LOCK; caller saves and dispatches."""
    inputs = deepcopy(inputs)
    inputs.pop('shell', None)
    part = inputs.get('part')
    place = twin_store.place() if part is not None else None
    pages = twin_store.page_roles()
    plot = [r for r in pages if r['role'] == 'plot'
            and (part is None or r.get('building') == 'lot')]
    placement = None
    plot_read = None
    if part == 'lot':
        inputs.pop('building', None)
        inputs['photos'] = []
        roles = []
        if not plot:
            raise ValueError('Add a plot plan to the lot first.')
        candidate = place['lot'].get('placement') or {}
        if candidate.get('confirmed') and all(candidate.get(k) == plot[0].get(k) for k in ('source', 'page', 'box')):
            placement = deepcopy(candidate)
        candidate_read = place['lot'].get('read') or {}
        if all(candidate_read.get(k) == plot[0].get(k) for k in ('source', 'page', 'box')):
            plot_read = deepcopy(candidate_read)
    else:
        if part is not None:
            part_building = next((b for b in place['buildings'] if b['id'] == part), None)
            if part_building is None:
                raise ValueError('Choose a building in your place.')
            inputs['building'] = {k: part_building[k] for k in ('id', 'name', 'kind')}
            inputs['photos'] = twin_store.photos_for(part)
        building = inputs['building']
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,64}', building['id']):
            raise ValueError('A building needs a valid id.')
        roles = [r for r in pages if r.get('building', 'house') == building['id']]
        if not any(r['role'] == 'floor' for r in roles):
            if part is None:
                raise ValueError('Confirm floor page roles for this building before building.')
            inputs['shell'] = twin_place.shell_building(part_building, 'shell')
    photos = {s['id'] for s in twin_store.sources() if s['kind'] == 'photo'}
    photo_ids = inputs.get('photos', [])
    if (not isinstance(photo_ids, list)
            or any(not isinstance(source, str) or source not in photos for source in photo_ids)):
        raise ValueError('Every photo id must name an existing photo source.')
    bid = uuid.uuid4().hex
    current = twin_store.current()
    has_lot = bool((current or {}).get('site', {}).get('lot')
                   or (place and ((place['lot'].get('placement') or {}).get('outline')
                                  or (place['lot'].get('read') or {}).get('lot'))))
    build = {'id': bid, 'inputs': deepcopy(inputs), 'generation': twin_store.generation(),
             'state': 'running', 'steps': plan_steps(roles, inputs.get('photos', []), plot,
                 part=part, placement=placement, has_lot=has_lot, compose=inputs['compose']),
             'placement': placement, 'plot_read': plot_read, 'next': None,
             'events': [], 'seq': 0, 'pause': None, 'cost': 0,
             'existing': bool(part != 'lot' and current
                              and any(b['id'] == building['id'] for b in current['buildings']))}
    _BUILDS[bid] = build
    return build


def _chain(build):
    """Save a stopped successor and its handoff while both locks are held.

    The reverse link lets recovery reuse a successor saved just before a crash
    that prevented saving its predecessor's next pointer.
    """
    if (build['generation'] != twin_store.generation() or build['state'] != 'done'
            or build.get('next') or build.get('chain_error') or not build['inputs'].get('then')):
        return None
    # A pause may last indefinitely. Only hand off parts still buildable now;
    # new parts are left for the person's next whole-place Build.
    buildings = {b['id']: b for b in twin_store.place()['buildings']}
    pages = twin_store.page_roles()
    remaining = []
    for part in build['inputs']['then']:
        building = buildings.get(part)
        reason = None
        if building is None:
            reason = 'it is no longer part of your place.'
        elif not building.get('footprint') and not any(
                r['role'] == 'floor' and r.get('building') == part for r in pages):
            reason = 'it has no footprint yet.'
        if reason:
            name = (building or {}).get('name') or build.get('chain_names', {}).get(part) or part.replace('_', ' ').capitalize()
            _event(build, 'log', text=f'Skipped {name}: {reason}')
        else:
            remaining.append(part)
    build['inputs']['then'] = remaining
    if not remaining:
        # Reuse the ordinary composition path, with no paid reads or new build.
        build['inputs']['compose'] = True
        step = _step('compose')
        build['steps'].append(step)
        step['status'] = 'running'
        _event(build, 'stage', step=step['id'], label=step['label'])
        _settle(build, step, {'fragment': {}, 'problems': []})
        step['status'] = 'done'
        _save(build)
        return None
    successor = next((b for b in _BUILDS.values()
                      if b.get('previous') == build['id'] and b['generation'] == build['generation']
                      and b['inputs'].get('part') == remaining[0]), None)
    if successor is None:
        successor = _create({'part': remaining[0], 'then': remaining[1:], 'compose': len(remaining) == 1})
        successor.update(state='stopped', previous=build['id'], chain_names=deepcopy(build.get('chain_names', {})))
        _save(successor)
    build['next'] = successor['id']
    _event(build, 'next', id=successor['id'])
    _save(build)
    return successor


def _chain_failed(build):
    """A failed handoff is visible and terminal, including during recovery."""
    logger.exception('This build could not continue to the next building.')
    build['chain_error'] = True
    _event(build, 'error', text='The next part could not be built. Try building the remaining parts again.')
    _save(build)


def _clear_recompose(build, ticket=None):
    runtime = _WORKERS.get(build['id'], {})
    if ticket is not None and runtime.get('ticket') != ticket:
        return
    runtime.pop('recompose', None)
    for step in build['steps']:
        step.pop('recompose', None)


def _recompose_allowed(build, step):
    runtime = _WORKERS.get(build['id'], {})
    return bool(build.get('state') == 'running' and runtime.get('busy')
                and runtime.get('recompose') == (step['id'], runtime.get('ticket')))


def stop(build_id):
    cancels = []
    with twin_store.LIFECYCLE, _LOCK:
        build = _get(build_id)
        _clear_recompose(build)
        if build['state'] != 'done':
            build['state'] = 'stopped'
            _save(build)
            runtime = _WORKERS.get(build_id, {})
            for cancel in runtime.get('cancels', []):
                call = runtime.get('calls', {}).get(cancel)
                if call and (call['parser'].complete or not call['pieces_enabled']):
                    try:
                        call['reply'] = llm.decode_json_reply(
                            ''.join(call['text']),
                            lenient=call['kind'] in twin_reads.THINKING or call['kind'] in twin_reads.DETAIL_KINDS)
                    except llm.JSONReplyError:
                        pass
                    else:
                        call['keep_complete'] = True
                if call and call.get('keep_complete'):
                    cancels.append(cancel)
                elif call and call['parser'].pending and not call['stopping']:
                    call['stopping'] = True
                    timer = threading.Timer(1, cancel.cancel)
                    timer.daemon = True
                    call['timer'] = timer
                    timer.start()
                elif not call or not call['stopping']:
                    cancels.append(cancel)
    # Closing a response may wake a reader that needs the lifecycle lock.
    for cancel in cancels:
        cancel.cancel()
    return status(build_id)


def resume(build_id, *, reader=None, inline=None, _recompose_step=None):
    with twin_store.LIFECYCLE, _LOCK:
        build = _get(build_id)
        if build['state'] in ('running', 'done'):
            return status(build_id)
        _clear_recompose(build)
        if any(b['id'] != build_id and b['state'] in _ACTIVE for b in _BUILDS.values()):
            raise ValueError('A build is already running.')
        runtime = _WORKERS.get(build_id, {})
        if runtime.get('busy'):
            raise ValueError('The build is still stopping; wait for its read to return.')
        reader = reader or runtime.get('reader') or twin_reads.read
        inline = runtime.get('inline', False) if inline is None else inline
        ticket = _launch(build, reader, inline)
        if _recompose_step is not None:
            _WORKERS[build_id]['recompose'] = (_recompose_step, ticket)
    try:
        _dispatch(build, ticket, reader, inline)
    except Exception:
        with twin_store.LIFECYCLE, _LOCK:
            _clear_recompose(build, ticket)
            _idle(build, ticket)
            if _WORKERS.get(build_id, {}).get('ticket') == ticket and build['state'] == 'running':
                build['state'] = 'stopped'
                _save(build)
        raise
    return status(build_id)


def recover():
    with twin_store.LIFECYCLE, _LOCK:
        recovered = []
        for path in (Path(twin_store.DATA_DIR) / 'builds').glob('*/state.json'):
            try:
                build = _get(path.parent.name)
                _clear_recompose(build)
                if (build['id'] != path.parent.name or build['state'] not in (*_ACTIVE, 'stopped', 'done', 'failed')
                        or not isinstance(build['steps'], list) or not isinstance(build['events'], list)
                        or not isinstance(build['inputs'].get('part') or build['inputs'].get('building', {}).get('id'), str)
                        or not isinstance(build['seq'], int) or 'pause' not in build or 'cost' not in build):
                    raise ValueError('Incomplete build state')
                if (any(not isinstance(s, dict) or not {'id', 'kind', 'label', 'status', 'level', 'source', 'page', 'box', 'pause'} <= s.keys()
                        for s in build['steps'])
                        or any(not isinstance(e, dict) or not {'seq', 'type'} <= e.keys() for e in build['events'])
                        or (build['state'] == 'paused' and (not isinstance(build['pause'], dict)
                            or not {'kind', 'step', 'registration'} <= build['pause'].keys()))):
                    raise ValueError('Incomplete build steps or pause')
                if build['state'] == 'running' or (build['state'] == 'stopped'
                        and any(step['status'] == 'running' for step in build['steps'])):
                    build['state'] = 'stopped'
                    for step in build['steps']:
                        if step['status'] != 'running':
                            continue
                        items = _persisted_items(build, step)
                        ticket = uuid.uuid4().hex
                        _WORKERS[build['id']] = {'ticket': ticket, 'busy': False,
                                                'stream': {'step': step['id'], 'items': items}}
                        _safe_keep_partial(build, step, ticket)
                        step['status'] = 'pending'
                        _event(build, 'question', step=step['id'], text='The read was interrupted. Read it again.')
                    _save(build)
                recovered.append(build)
            except twin_store.StaleGeneration:
                continue
            except (ValueError, KeyError, TypeError, OSError):
                _BUILDS.pop(path.parent.name, None)
                logger.warning('Skipped a build record that could not be read.', exc_info=True)
                continue
        # Load every saved successor before reconciling a missing forward link.
        # Recovered successors wait for Resume rather than starting paid reads.
        for build in recovered:
            try:
                _chain(build)
            except twin_store.StaleGeneration:
                continue
            except Exception:
                _chain_failed(build)


def _forget():
    """Test seam: forget process-local readers, tickets and state."""
    with twin_store.LIFECYCLE, _LOCK:
        _BUILDS.clear()
        _WORKERS.clear()


def _cache_path(build, step):
    return _root(build['id']) / 'steps' / (quote(step['id'], safe='') + '.json')


def _house(plan, build):
    if build['inputs'].get('part') == 'lot':
        return None
    return next(b for b in plan['buildings'] if b['id'] == build['inputs']['building']['id'])


def _base(plan, build, lot=None):
    plan = deepcopy(plan) if plan else {'units': 'ft', 'buildings': [], 'site': {}, 'materials': {}}
    if build['inputs'].get('part') == 'lot':
        if lot is not None:
            plan['site']['lot'] = deepcopy(lot)
        return twin_plan.normalize(plan)[0]
    bid = build['inputs']['building']['id']
    identity = deepcopy(build['inputs']['building'])
    if build['inputs'].get('part') is not None:
        current = next((b for b in twin_store.place()['buildings'] if b['id'] == bid), None)
        if current is not None:
            identity = {k: current[k] for k in ('id', 'name', 'kind')}
    levels = [{'id': s['level'], 'name': s['level_name'], 'elevation': i * 9, 'ceiling': 9}
              for i, s in enumerate(s for s in build['steps'] if s['kind'] in ('outline', 'registration'))]
    if 'shell' in build['inputs']:
        levels = deepcopy(build['inputs']['shell']['levels'])
    if any(s['kind'] == 'draft' for s in build['steps']):
        levels = [{'id': f'L{i + 1}', 'name': r.get('level') or f'Floor {i + 1}',
                   'elevation': i * 9, 'ceiling': 9}
                  for i, r in enumerate(_unique_floors(_draft_pages(build, floors_only=True)))]
    if not levels:
        raise ValueError('No floor sheets are confirmed for this building.')
    if not any(b['id'] == bid for b in plan['buildings']):
        others = [twin_register.to_world(b, p) for b in plan['buildings']
                  for level in b['levels'] for p in level.get('outline', [])]
        position = [_bounds(others)[2] + 10, 0] if others else [0, 0]
        plan['buildings'].append({**identity, 'levels': levels,
                                  'position': position, 'rotation': 0, 'walls': [], 'openings': [],
                                  'rooms': [], 'roof': {'sections': []}})
    else:
        house = _house(plan, build)
        if build['inputs'].get('part') is not None:
            house.update(identity)
        # A settled draft owns its levels. Later rooms/finish/compose steps must
        # not resurrect empty floor-sheet placeholders that its merge dropped.
        if not any(s['kind'] == 'draft' for s in build['steps']):
            house['levels'].extend(l for l in levels if not any(old['id'] == l['id'] for old in house['levels']))
    return twin_plan.normalize(plan)[0]


def _frame(build):
    """Where the build's building stands, or where its first round will put it: a building added
    in Your files is not in the plan until then, and its streamed pieces need a frame to stand in."""
    if build['inputs'].get('part') == 'lot' or not build['inputs'].get('building'):
        return None
    try:
        house = _house(_base(twin_store.current(), build), build)
    except Exception:
        logger.warning('The building frame for the streamed pieces could not be worked out.', exc_info=True)
        return None
    return {'id': house['id'], 'position': list(house.get('position') or [0, 0]),
            'rotation': house.get('rotation') or 0, 'base': house.get('base') or 0,
            'levels': [{k: level[k] for k in ('id', 'name', 'elevation', 'ceiling') if k in level}
                       for level in house.get('levels', [])]}


def _outline(plan, build, level=None):
    house = _house(plan, build)
    return next(l.get('outline', []) for l in house['levels'] if level is None or l['id'] == level)


def _map(crop, reg, point):
    return twin_register.apply(reg, twin_store.crop_to_master(crop, point))


def _dimension(crop, dim):
    return twin_register.from_dimension(twin_store.crop_to_master(crop, dim['a']),
                                        twin_store.crop_to_master(crop, dim['b']), dim['feet'])


def _fit(reg, moving, fixed):
    move, rms = twin_register.fit_outline(moving, fixed)
    # A rigid fit lives in feet; compose it after the sheet registration.
    offset = twin_register.to_world({'position': move['offset'], 'rotation': move['angle']}, reg['offset'])
    return twin_register.make(reg['scale'], reg['angle'] + move['angle'], reg['origin_px'], offset), rms


def _bounds(points):
    return [min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points)]


def _corners(box):
    x0, y0, x1, y1 = box
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _shape_mismatch(moving, fixed):
    """Check size after rigid alignment, independently of the edge-fit RMS."""
    def area(points):
        return abs(sum(a[0] * b[1] - b[0] * a[1]
                       for a, b in zip(points, points[1:] + points[:1]))) / 2
    a, b = _bounds(moving), _bounds(fixed)
    return (abs(area(moving) - area(fixed)) > .1 * area(fixed) + 1e-6
            or any(abs((a[i + 2] - a[i]) - (b[i + 2] - b[i])) > 2 + 1e-6 for i in (0, 1)))


def _roof_registration(build, result, plan):
    first = next(s for s in build['steps'] if s['kind'] == 'outline')
    floor_reg = twin_store.registration(first['source'], first['page'], first['level'])
    reg = twin_register.make(floor_reg['scale'])
    enclosed = _outline(plan, build)
    eaves = _grow(enclosed, 1)
    crop, fragment = result['crop'], result['fragment']
    moving = [_map(crop, reg, p) for p in fragment['outline']]
    # New answers trace enclosed walls. Cached reads may trace one-foot eaves;
    # retain that allowance without fitting an enclosed outline to a larger one.
    trial, trial_rms = _fit(reg, moving, enclosed)
    matches_enclosed = not _shape_mismatch([_map(crop, trial, p) for p in fragment['outline']], enclosed)
    fixed = enclosed if matches_enclosed else eaves
    reg, rms = (trial, trial_rms) if matches_enclosed else _fit(reg, moving, fixed)
    mismatch = _shape_mismatch([_map(crop, reg, p) for p in fragment['outline']], fixed)
    return reg, rms, mismatch


def _grow(poly, amount):
    """Offset each footprint edge outward and intersect adjoining edges."""
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1]))
    edges = []
    for a, b in zip(poly, poly[1:] + poly[:1]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length:
            sign = 1 if area > 0 else -1
            edges.append(([a[0] + sign * dy / length * amount,
                           a[1] - sign * dx / length * amount], [dx, dy]))
    grown = []
    for (a, u), (b, v) in zip(edges[-1:] + edges[:-1], edges):
        cross = u[0] * v[1] - u[1] * v[0]
        t = ((b[0] - a[0]) * v[1] - (b[1] - a[1]) * v[0]) / cross if abs(cross) > 1e-12 else 0
        grown.append([a[0] + t * u[0], a[1] + t * u[1]])
    return grown


def _nearest(point, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = max(0, min(1, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / length2)) if length2 else 0
    return math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dy), t * math.sqrt(length2)


def _inside(point, polygon):
    """Building-local feet, including points on the boundary."""
    inside = False
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        if _nearest(point, a, b)[0] < 1e-7:
            return True
        if (a[1] > point[1]) != (b[1] > point[1]):
            if point[0] < a[0] + (point[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
                inside = not inside
    return inside


def _supported_walls(walls, anchors):
    # Prune unsupported ends before finding anchored components. Looking only
    # at already-settled walls deadlocks mutually supporting T junctions.
    candidates = list(walls)
    while candidates:
        supported = [w for w in candidates if all(
            any(_nearest(p, a, b)[0] <= 2 for a, b in anchors)
            or any(other is not w and _nearest(p, other['from'], other['to'])[0] <= 2
                   for other in candidates) for p in (w['from'], w['to']))]
        if len(supported) == len(candidates):
            break
        candidates = supported
    reached = []
    while candidates:
        ready = [w for w in candidates if any(
            _nearest(p, a, b)[0] <= 2 for p in (w['from'], w['to']) for a, b in anchors)]
        if not ready:
            break
        for wall in ready:
            reached.append(wall)
            anchors.append((wall['from'], wall['to']))
            candidates.remove(wall)
    return reached


def _piece(build, step, piece_kind, index, **fields):
    identity = f'{piece_kind}:{uuid.uuid4().hex}'
    return {'id': identity, 'state': 'ghost', 'src': {'sheet': step['source'] or '',
            'page': step['page'] or 1, 'step': step['id']}, **fields}


def _geometry(piece, kind, house):
    if kind == 'opening':
        wall = next((w for w in house['walls'] if w['id'] == piece.get('wall')), None)
        if wall:
            length = math.dist(wall['from'], wall['to'])
            if piece.get('state') == 'ghost' and 'position' in piece:
                center = piece['position']
                return {key: [center[i] + (wall['to'][i] - wall['from'][i]) / length * d for i in (0, 1)]
                        for key, d in (('from', -piece['width'] / 2), ('to', piece['width'] / 2))}
            return {key: [wall['from'][i] + (wall['to'][i] - wall['from'][i]) / length * d for i in (0, 1)]
                    for key, d in (('from', piece['at'] - piece['width'] / 2), ('to', piece['at'] + piece['width'] / 2))}
        section = next((s for s in house['roof']['sections'] if s['id'] == piece.get('section')), None)
        if section and 'gable' in piece:
            axis = 1 if section['ridge'] == 'x' else 0
            edge = section['rect'][1 - axis + (0 if piece['gable'] == 'front' else 2)]
            center = piece.get('y' if axis else 'x')
            if center is None:
                # Normalize will explain/drop an unreadable gable opening;
                # identity matching must not abort the rest of the draft.
                return {}
            return {key: ([edge, d] if axis else [d, edge])
                    for key, d in (('from', center - piece['width'] / 2),
                                   ('to', center + piece['width'] / 2))}
    return {key: piece[key] for key in ('from', 'to', 'polygon', 'rect', 'position', 'at', 'points', 'polyline') if key in piece}


def _near_geometry(a, b, kind=None):
    if a.keys() != b.keys() or not a:
        return False
    if kind == 'opening' and 'from' in a:
        return math.dist([(a['from'][i] + a['to'][i]) / 2 for i in (0, 1)],
                         [(b['from'][i] + b['to'][i]) / 2 for i in (0, 1)]) <= 1
    if kind == 'room' and 'polygon' in a:
        return math.dist(_centroid(a['polygon']), _centroid(b['polygon'])) <= 1
    if kind == 'roof' and 'rect' in a:
        return all(math.dist(x, y) <= 1 for x, y in zip(_corners(a['rect']), _corners(b['rect'])))
    if 'from' in a:
        return all(_nearest(a[key], b['from'], b['to'])[0] <= _WALL_TOLERANCE for key in ('from', 'to'))
    if 'at' in a or 'position' in a:
        return all(math.dist(a[key], b[key]) <= 1 for key in a)
    def points(g):
        if 'rect' in g:
            return _corners(g['rect'])
        return next(g[key] for key in ('polygon', 'points', 'polyline') if key in g)
    aa, bb = points(a), points(b)
    closed = 'rect' in b or 'polygon' in b
    edges = list(zip(bb, bb[1:] + (bb[:1] if closed else [])))
    return bool(edges) and all(min(_nearest(p, x, y)[0] for x, y in edges) <= 1 for p in aa)


def _deleted(piece, kind, house, build, tombstones=None, *, matched_tombstones=None):
    level = piece.get('level')
    if kind == 'opening':
        level = next((w['level'] for w in house['walls'] if w['id'] == piece.get('wall')), None)
        if 'gable' in piece:
            level = next((s.get('level') for s in house['roof']['sections']
                          if s['id'] == piece.get('section')), None)
    src = piece.get('src', {})
    # Most openings end up owned by a detail read, which names another sheet
    # than the draft. Deleting one must also hold against the draft's copy,
    # unless the person kept that copy and removed a double of it. A neighbour
    # they moved to this place is no copy: its own drawn place decides.
    detail_deletions = (kind == 'opening' and src.get('step') == 'draft' and not any(
        o.get('state') != 'ghost' and _matches(piece, o, 'opening', house,
                                               original=bool(o.get('src', {}).get('person')))
        for o in (house or {}).get('openings', [])))
    matches = (t for t in (twin_store.tombstones() if tombstones is None else tombstones)
               # A deleted refused read is no wall: _merge_list applies it.
               if t['kind'] == kind and not t.get('refused_read') and (t['kind'] == kind and t['level'] == level
               and (t.get('building') is None or t['building'] == (house or {}).get('id'))
               and ((t['src'].get('sheet') == src.get('sheet') and t['src'].get('page') == src.get('page'))
                    or (detail_deletions and (t['src'].get('step') or '').startswith(('draft_tiles-', 'draft_rooms-')))
                    or (kind == 'opening' and src.get('step', '').startswith('draft_tiles-')
                        and (t['src'].get('step') or '').startswith('draft')))
               and (_near_geometry(_match_geometry(piece, kind, house),
                                   t.get('read_geometry') or t['geometry'], kind)
                    or (kind == 'opening' and piece.get('kind') == 'garage'
                        and t.get('opening_kind') == 'garage'
                        and _near_geometry(_geometry(piece, kind, house), t['geometry'], kind)))
               or (kind == 'wall' and t['kind'] == kind and t['level'] == level
                   and t.get('building') in (None, house.get('id'))
                   and _near_geometry(_geometry(piece, kind, house), t['geometry'], kind))))
    if matched_tombstones is None:
        return next(matches, None) is not None
    matched = list(matches)
    matched_tombstones.extend((stone, _geometry(piece, kind, house)) for stone in matched)
    return bool(matched)


def _centroid(points):
    edges = list(zip(points, points[1:] + points[:1]))
    area2 = sum(a[0] * b[1] - b[0] * a[1] for a, b in edges)
    if abs(area2) < 1e-9:
        return [sum(p[i] for p in points) / len(points) for i in (0, 1)]
    return [sum((a[i] + b[i]) * (a[0] * b[1] - b[0] * a[1])
                for a, b in edges) / (3 * area2) for i in (0, 1)]


def _porch_level(piece, house):
    return piece.get('level') or next((l['id'] for l in (house or {}).get('levels', [])), None)


def _opening_heights_overlap(a, b):
    if any(key not in opening for opening in (a, b) for key in ('head', 'sill')):
        return False
    shorter = min(a['head'] - a['sill'], b['head'] - b['sill'])
    overlap = min(a['head'], b['head']) - max(a['sill'], b['sill'])
    return shorter > 0 and overlap > 0 and overlap + 1e-6 >= shorter / 2


def _same_wall_opening(a, b):
    """Compare observations measured along the same settled wall."""
    if ('wall' not in a or a.get('wall') != b.get('wall') or a['kind'] != b['kind']
            or not _opening_heights_overlap(a, b)):
        return False
    distance = abs(a['at'] - b['at'])
    return (distance < (a['width'] + b['width']) / 2
            and distance <= min(a['width'], b['width']) / 2 + 1e-6)


def _matches(a, b, kind, house, *, original=False):
    if kind == 'roof' and is_supported(a) != is_supported(b):
        return a['id'] == b['id']
    def level(p):
        if kind == 'opening':
            if 'wall' in p:
                return next((w['level'] for w in house['walls'] if w['id'] == p['wall']), None)
            return next((s.get('level') for s in house['roof']['sections']
                         if s['id'] == p.get('section')), None)
        return _porch_level(p, house) if kind == 'porch' else p.get('level')
    if level(a) != level(b) or (kind == 'site' and a.get('kind') != b.get('kind')):
        return False
    if kind == 'fixture' and (twin_plan.fixture_kind(a.get('kind')) != twin_plan.fixture_kind(b.get('kind'))
                              or a.get('surface') != b.get('surface')):
        return False
    ga = _match_geometry(a, kind, house)
    gb = (_geometry(b, kind, house) if kind == 'wall' and not original
          else _match_geometry(b, kind, house))
    if ((original and not (kind == 'roof' and valley_extended(b, b['rect'])))
            or (kind == 'opening' and a.get('facade_drawn_geometry'))):
        gb = b.get('read_geometry') or gb
    if kind == 'wall':
        return any(math.dist(ga['from'], x) <= _WALL_TOLERANCE
                   and math.dist(ga['to'], y) <= _WALL_TOLERANCE
                   for x, y in ((gb['from'], gb['to']), (gb['to'], gb['from'])))
    if kind == 'opening':
        if (not original and not any(p.get('src', {}).get('person') for p in (a,b))
                and (_facade_measured(a) or _facade_measured(b))):
            return _facade_opening_distance(a, b, house) is not None
        if 'from' not in ga or 'from' not in gb:
            return False
        if 'wall' in a and 'wall' in b and any(
                p.get('src', {}).get('step', '').startswith(('draft_rooms', 'draft_tiles')) for p in (a, b)):
            if a['kind'] != b['kind']:
                return False
            if a['wall'] == b['wall']:
                if not original:
                    return _same_wall_opening(a, b)
                # Compare a hand edit at its original station on the wall.
                return math.dist(_centroid([ga['from'], ga['to']]),
                                 _centroid([gb['from'], gb['to']])) <= min(a['width'], b['width']) / 2
            # A joint split changes the carrier ID but leaves its line intact.
            if not original and not _opening_heights_overlap(a, b):
                return False
            start, end = ga['from'], ga['to']
            length = math.dist(start, end)
            if not length or any(abs((end[0] - start[0]) * (p[1] - start[1])
                                     - (end[1] - start[1]) * (p[0] - start[0]))
                                 > _OPENING_ROUNDING_FT * length for p in (gb['from'], gb['to'])):
                return False
        # A wall opening and a gable opening may stack on the same plan point.
        # Their absolute sill heights are checked by cross-carrier deduplication.
        if ('wall' in a) != ('wall' in b):
            return False
        return math.dist([(ga['from'][i] + ga['to'][i]) / 2 for i in (0, 1)],
                         [(gb['from'][i] + gb['to'][i]) / 2 for i in (0, 1)]) <= 1
    if kind == 'room':
        return math.dist(_centroid(ga['polygon']), _centroid(gb['polygon'])) <= 1
    if kind == 'roof':
        return all(math.dist(x, y) <= 1 for x, y in zip(_corners(ga['rect']), _corners(gb['rect'])))
    return _near_geometry(ga, gb)


def _facade_measured(opening):
    return (not opening.get('src', {}).get('person') and any(opening.get(k) for k in
            ('facade_place_measured', 'facade_width_measured', 'facade_heights_measured', 'facade_size_measured')))


def _facade_opening_distance(a, b, house):
    if any(p.get('src', {}).get('person') for p in (a,b)):
        return None
    if a.get('kind') != b.get('kind') or 'wall' not in a or 'wall' not in b:
        return None
    walls = {w['id']:w for w in house['walls']}
    wa, wb = walls.get(a['wall']), walls.get(b['wall'])
    if (not wa or not wb or wa['level'] != wb['level'] or not _parallel_opening_walls(wa, wb)
            or not _opening_heights_overlap(a, b)):
        return None
    distances = []
    for p in (a, b):
        geometries = [_geometry(p, 'opening', house)]
        drawn = p.get('facade_drawn_geometry') or (p.get('read_geometry') if p.get('facade_place_measured') else None)
        if drawn:
            geometries.append(drawn)
        distances.append(geometries)
    fits = []
    for ga in distances[0]:
        for gb in distances[1]:
            if not all('from' in g and 'to' in g for g in (ga,gb)):
                continue
            x, y = (_centroid([g['from'],g['to']]) for g in (ga,gb))
            av = [ga['to'][i]-ga['from'][i] for i in (0,1)]
            length = math.hypot(*av)
            if length and abs(av[0]*(y[1]-x[1])-av[1]*(y[0]-x[0])) <= .1*length:
                d = math.dist(x,y)
                if d <= min(math.dist(ga['from'],ga['to']), math.dist(gb['from'],gb['to']))/2+1e-6:
                    fits.append(d)
    # The photos can move a frame by more than its own width. An observation
    # between the drawn and the measured place is still that same frame.
    for moved, seen in (distances, distances[::-1]):
        if len(moved) == 2 and all('from' in g and 'to' in g for g in (*moved, seen[0])):
            x, y, p = (_centroid([g['from'], g['to']]) for g in (*moved, seen[0]))
            if math.dist(x,y) <= 3+1e-9 and math.dist(x, p)+math.dist(p, y) <= math.dist(x, y)+.01:
                fits.append(min(math.dist(x, p), math.dist(p, y)))
    return min(fits) if fits else None


def _match_geometry(piece, kind, house):
    if kind == 'opening' and not piece.get('src', {}).get('person') and piece.get('facade_drawn_geometry'):
        return piece['facade_drawn_geometry']
    if kind == 'roof' and valley_extended(piece, piece['rect']):
        return {'rect': piece['block']}
    if (piece.get('src', {}).get('person') or piece.get('survey_depth') or piece.get('photo_depth')) and piece.get('read_geometry'):
        return piece['read_geometry']
    if kind == 'porch' and piece.get('src', {}).get('person'):
        room = next((r for r in (house or {}).get('rooms', []) if r['id'] == piece['id']), None)
        if room and room.get('read_geometry'):
            return room['read_geometry']
    return _geometry(piece, kind, house)


def _wall_part_deletions(house, tombstones):
    return [stone for stone in tombstones if stone['kind'] == 'wall' and stone.get('wall_run')
            and stone.get('building') == house['id']]


def _cut_deleted_wall_parts(incoming, existing, stones, *, matched_tombstones=None):
    """Subtract newly recorded part deletions and retain matching sibling carriers."""
    clipped = []
    kept = set()
    for wall in incoming:
        length = math.dist(wall['from'], wall['to'])
        src = wall.get('src', {})
        cuts, runs = [], set()
        for stone in stones:
            if stone['level'] != wall['level']:
                continue
            original = stone['src']
            same_page = all(original.get(field) == src.get(field) for field in ('sheet', 'page'))
            traces = (stone['read_geometry'], stone['geometry']) if same_page else (stone['geometry'],)
            for trace in traces:
                span = _wall_span_on_trace(wall, trace, _WALL_TOLERANCE, length)
                if span is None:
                    continue
                cuts.append({**trace, 'level': wall['level'], 'exterior': wall.get('exterior')})
                runs.add(stone['wall_run'])
                if matched_tombstones is not None and length >= _WALL_TOLERANCE:
                    matched_tombstones.append((stone, _wall_slice(wall, span, length)))
                break
        if not cuts:
            clipped.append(wall)
            continue
        siblings = [old for old in existing if old['level'] == wall['level']
                    and old['id'].split('~')[0] in runs and old.get('state') != 'ghost'
                    and _same_wall_type(wall, old)]
        for part in _rooms_wall_remainders([wall], cuts, tentative=True):
            covered = []
            for old in siblings:
                trace = {**old, **twin_joints.read_wall_part(old)}
                size = math.dist(trace['from'], trace['to'])
                span = _wall_span_on_trace(trace, part, _WALL_TOLERANCE, size)
                if span is not None and span[1] - span[0] >= max(.5 * size, size - _WALL_TOLERANCE):
                    kept.add(old['id'])
                    covered.append(trace)
            clipped.extend(_rooms_wall_remainders([part], covered, tentative=True))
    return clipped, kept


def _cut_deleted_refused_read(piece, stones, house):
    """A deleted refused read stays away where no wall stands. Where one does,
    the deletion says nothing about it, so that stretch can be read again."""
    if not any(t['level'] == piece.get('level') and any(
            geometry and _near_geometry(_geometry(piece, 'wall', house), geometry, 'wall')
            for geometry in (t['geometry'], t.get('read_geometry'))) for t in stones):
        return [piece]
    size = math.dist(piece['from'], piece['to'])
    # A read that would not replace the drawn wall would stand beside it as a
    # second one, so there the deletion holds.
    standing = [w for w in house['walls'] if w.get('state') != 'ghost' and w.get('kind') != 'separator'
                and _same_wall_type(w, piece) and (not _draft_interior(w) or _wall_span_on_trace(
                    _drawn_line(w), piece, _DRAWN_REACH, math.dist(w['from'], w['to'])) is not None)]
    gaps = [{**piece, **_wall_slice(piece, gap, size)} for gap in _uncovered_spans(piece, standing, _WALL_TOLERANCE)
            if gap[1] - gap[0] >= 1e-6]
    return _rooms_wall_remainders([piece], gaps, tentative=True, tolerance=.01) if gaps else [piece]


def _merge_list(existing, incoming, kind, house, build, step=None, *, tombstones=None, wall_anchors=(),
                match_original_walls=False, retained_wall_parts=None, matched_tombstones=None):
    protected_walls = {o.get('wall') for o in (house or {}).get('openings', []) if o.get('src', {}).get('person')}
    protected_sections = {o.get('section') for o in (house or {}).get('openings', [])
                          if o.get('src', {}).get('person')}
    def protected(p):
        return (p.get('src', {}).get('person') or (kind == 'wall' and p['id'] in protected_walls)
                or (kind == 'roof' and p['id'] in protected_sections))
    def length(p):
        geometry = _match_geometry(p, kind, house)
        return math.dist(geometry['from'], geometry['to'])
    if tombstones is None:
        tombstones = twin_store.tombstones()
    kept = set()
    if kind == 'wall':
        if retained_wall_parts is not None:
            kept.update(retained_wall_parts)
        elif stones := _wall_part_deletions(house, tombstones):
            incoming, kept = _cut_deleted_wall_parts(incoming, [*existing, *wall_anchors], stones)
    if kind == 'wall' and step and step['kind'] == 'draft_rooms':
        marked = [t for t in tombstones if t['kind'] == 'wall' and t.get('refused_read')
                  and t.get('building') in (None, house.get('id'))]
        incoming = [part for piece in incoming for part in _cut_deleted_refused_read(piece, marked, house)]
    active = [p for p in incoming if not _deleted(
        p, kind, house, build, tombstones, matched_tombstones=matched_tombstones)]
    merged = list(existing)
    tentative = []
    replacements = []
    if kind == 'wall' and step and step['kind'] == 'draft_rooms':
        live_tiles = [w for w in merged if _tentative_tile_wall(w) and w.get('state') != 'ghost']
        tentative = [w for w in live_tiles if not protected(w)]
        replacements = [w for w in tentative
                        if _rooms_replace_tentative(w, [*active, *wall_anchors], house)]
        retained = [w for w in tentative if w not in replacements]
        if retained:
            active = _rooms_wall_remainders(active, retained, tentative=True, tolerance=twin_joints.TILE_NUDGE)
        protected_tiles = [w for w in live_tiles if protected(w)]
        if protected_tiles:
            active = _rooms_wall_remainders(active, protected_tiles, tentative=True)
    def keep_run(wall):
        # The connected model splits a read wall at its T joints into parts
        # id, id~2, id~3. A read of the whole wall matched to the person's
        # part is the same wall, so its other parts stay too.
        base = wall['id'].split('~')[0]
        kept.update(p['id'] for p in merged if p.get('level') == wall.get('level')
                    and p['id'].split('~')[0] == base)

    def separate_draft(wall):
        return (kind == 'wall' and step and step['kind'] == 'draft_rooms'
                and _draft_interior(wall) and not protected(wall))

    def refused_read(wall):
        # A rooms wall that was refused says nothing about the drawn wall:
        # it must not take that wall's place when the drawings are read again.
        return (kind == 'wall' and step and step['kind'] in ('draft', 'draft_tiles') and wall.get('state') == 'ghost'
                and wall.get('src', {}).get('step', '').startswith('draft_rooms') and not protected(wall))

    def leftover_beside(piece, wall):
        # The end a rooms wall leaves of a drawn wall keeps that wall's whole
        # line. Once a person edits it, it still is not the wall read here while
        # this step's own wall is live and the leftover covers under 1 ft of it.
        # A read that runs further over the leftover still belongs to the person.
        # A whole wall a person moved is as long as its line and keeps its read.
        if (kind != 'wall' or not step or step['kind'] != 'draft_rooms'
                or length(wall) - math.dist(wall['from'], wall['to']) < _WALL_TOLERANCE):
            return False
        span = _wall_span_on_trace(piece, wall, _WALL_TOLERANCE, math.dist(piece['from'], piece['to']))
        if span is not None and span[1] - span[0] >= _WALL_TOLERANCE:
            return False
        return any(p.get('state') != 'ghost' and not protected(p) and p.get('src', {}).get('step') == step['id']
                   and p['id'].split('~')[0] != wall['id'].split('~')[0] and _matches(piece, p, kind, house)
                   for p in merged)

    facade_pairs = {}
    facade_pairing = kind == 'opening' and any(_facade_measured(p) for p in (*existing,*active))
    if facade_pairing:
        pairs = []
        def station(p):
            # Published measured pieces retain the drawing in read_geometry;
            # fresh measured pieces have not yet consumed facade_drawn_geometry.
            g = ((None if p.get('src', {}).get('person') else p.get('facade_drawn_geometry'))
                 or p.get('read_geometry') or _geometry(p, 'opening', house))
            return _centroid([g['from'],g['to']])
        for i, piece in enumerate(active):
            for old in existing:
                person = any(p.get('src', {}).get('person') for p in (piece,old))
                measured = not person and (_facade_measured(piece) or _facade_measured(old))
                distance = _facade_opening_distance(piece, old, house) if measured else None
                # Everything the photos did not measure keeps the ordinary
                # rules: gable frames, doors named differently, a person's.
                # So does a draft read of a measured opening, by its drawing.
                plain = distance is None and (
                    not measured and _matches(piece,old,kind,house)
                    or (person or step and step['kind']=='draft') and _matches(piece,old,kind,house,original=True))
                if plain:
                    distance = math.dist(station(piece),station(old))
                if distance is not None and old.get('state') != 'ghost':
                    drawn_distance = math.dist(station(piece),station(old))
                    # The drawn place decides. Photos leave a window's drawn
                    # place empty, so a person may add another there: it was
                    # never read, so it only takes a read nobody else claims,
                    # also when a new read lands nearer to it. It is never
                    # removed for want of a read.
                    added = bool(protected(old) and not old.get('read_geometry'))
                    pairs.append((added, round(drawn_distance, 2), not protected(old), plain, distance,
                                  tuple(station(old)), tuple(station(piece)), i, old))
        used = set()
        for *_, i, old in sorted(pairs, key=lambda p:p[:-2]):
            identity = old['id']
            if i not in facade_pairs and identity not in used:
                facade_pairs[i] = old
                used.add(identity)
    for piece_index, piece in enumerate(active):
        correcting = [w for w in replacements if _same_wall_type(w, piece)
                      and _wall_span_on_trace(piece, w, _WALL_TOLERANCE, length(piece)) is not None]
        correction = next((w for w in correcting if w in merged and _rooms_tentative_match(w, piece, house)), None)
        if kind == 'wall':
            # A zoomed read can split a wall the whole-floor read already saw.
            # Retain the longer carrier and its provenance, so openings, hand
            # edits and later rereads still refer to the same wall.
            covering = next((p for p in merged if p.get('level') == piece.get('level')
                             and not separate_draft(p) and not refused_read(p)
                             and p.get('src', {}).get('step') != piece.get('src', {}).get('step')
                             and (not step or step['kind'] != 'draft_tiles' or protected(p)
                                  or not _matches(piece, p, kind, house))
                             and (not correcting or protected(p)
                                  or (p.get('state') != 'ghost' and _same_wall_type(piece, p)
                                      and not _uncovered_spans(piece, [p], .05)))
                             and p not in tentative
                             and length(p) >= length(piece)
                             and _near_geometry(_geometry(piece, kind, house),
                                                _match_geometry(p, kind, house), kind)
                             and not leftover_beside(piece, p)), None)
            if covering:
                piece['id'] = covering['id']
                kept.add(covering['id'])
                if protected(covering):
                    keep_run(covering)
                if covering.get('src', {}).get('person') and not covering.get('read_geometry'):
                    covering['read_geometry'] = deepcopy(_geometry(covering, kind, house))
                if not protected(covering) and piece.get('state') == 'settled':
                    covering['state'] = 'settled'
                    covering.pop('why', None)
                continue
        candidates = [p for p in merged if not separate_draft(p) and not refused_read(p) and (p is correction or p not in tentative)]
        if correcting:
            # The endpoint identity tolerance can mistake adjacent short
            # pieces for each other. Require reciprocal span coverage here.
            candidates = [p for p in candidates if p is correction or protected(p)
                          or (_same_wall_type(p, piece) and _parallel_opening_walls(p, piece)
                              and (p.get('src', {}).get('step') != piece.get('src', {}).get('step')
                                   or _rooms_tentative_match(p, piece, house)))]
        old = next((p for p in sorted(candidates, key=lambda p: (not protected(p), p is not correction))
                    if (p is correction or _matches(piece, p, kind, house)
                        or (kind == 'porch' and protected(p) and not p.get('read_geometry')
                            and _porch_level(p, house) == _porch_level(piece, house)
                            and p.get('src', {}).get('step') == piece.get('src', {}).get('step')
                            and ((p.get('name') and p.get('name') == piece.get('name')
                                  and sum(q.get('name') == p.get('name') and _porch_level(q, house) == _porch_level(p, house) for q in incoming) == 1
                                  and sum(q.get('name') == p.get('name') and _porch_level(q, house) == _porch_level(p, house) for q in existing) == 1)
                                 or (sum(_porch_level(q, house) == _porch_level(p, house) for q in incoming) == 1
                                     and sum(_porch_level(q, house) == _porch_level(p, house) for q in existing) == 1)))
                        or (kind == 'wall' and not protected(p) and p.get('level') == piece.get('level')
                            and p.get('src', {}).get('step') != piece.get('src', {}).get('step')
                            and _near_geometry(_geometry(p, kind, house), _geometry(piece, kind, house), kind))
                        or (protected(p) and _matches(piece, p, kind, house, original=True)
                            and not leftover_beside(piece, p)))), None)
        if facade_pairing:
            old = facade_pairs.get(piece_index)
        if old is None and kind == 'wall' and match_original_walls:
            # The previous check may have shifted this read or split it at a
            # newly found T joint. Keep its identity when replaying the read.
            old = next((p for p in candidates if p['id'] not in kept
                        and '~' not in p['id'] and p.get('read_geometry')
                        and p.get('src', {}).get('step') == step['id']
                        and _same_wall_type(piece, p)
                        and _matches(piece, p, kind, house, original=True)), None)
            if old is not None and not any(protected(p) and p['id'].startswith(old['id'] + '~') for p in merged):
                merged = [p for p in merged if not (p['id'].startswith(old['id'] + '~')
                          and p.get('level') == old.get('level')
                          and p.get('read_geometry') == old['read_geometry'])]
        if old is None and kind == 'opening' and piece['kind'] == 'garage' and step and step.get('kind') == 'draft':
            # A drawing correction changes the host, while the next whole-sheet
            # read may still describe the door at the original location.
            old = next((p for p in candidates if p['kind'] == 'garage' and p['id'] not in kept
                        and p.get('src', {}).get('step') == step['id']
                        and _matches(piece, p, kind, house, original=True)), None)
        # Keep the extraction geometry when a later hand edit moves a piece.
        # A reread must not duplicate it back at its former location.
        piece['read_geometry'] = (piece.pop('facade_drawn_geometry', None) or
                                 ({'rect': ownership_rect(piece)} if kind == 'roof'
                                  else _geometry(piece, kind, house)))
        if old:
            piece['id'] = old['id']
            kept.add(old['id'])
            if kind == 'wall' and protected(old):
                keep_run(old)
            if old.get('src', {}).get('person') and not old.get('read_geometry'):
                old['read_geometry'] = deepcopy(piece['read_geometry'])
            # A roof choice owns its form. The valley end follows the rebuilt carrier.
            if (kind == 'roof' and protected(old) and piece.get('src', {}).get('step') == 'roof_blocks'
                    and choice_block(old) and choice_block(piece)
                    and (valley_extended(old, old['rect']) or (old['rect'] == old['block']
                         and valley_extended(piece, piece['rect'])))
                    and _near_geometry({'rect': old['block']}, {'rect': piece['block']}, 'roof')):
                old['rect'] = deepcopy(piece['rect'])
                for key in ('valley_rect', 'valley_edges'):
                    old.pop(key, None)
                    if key in piece:
                        old[key] = deepcopy(piece[key])
            if not protected(old):
                if kind == 'opening' and _facade_measured(old) and step:
                    detail_read = step['kind'] in ('draft_tiles','draft_rooms')
                    keep_place = old.get('facade_place_measured') and (detail_read or not piece.get('facade_place_measured'))
                    place_fields = ('wall', 'at', 'read_geometry', 'facade_place_measured') if keep_place else ()
                    for key in (*place_fields, 'facade_added'):
                        if key in old:
                            piece[key] = deepcopy(old[key])
                    printed = _printed_opening(piece) or piece.get('printed_width') or piece.get('facade_printed_size')
                    for mark, fields in (('facade_width_measured', ('width',)),
                                         ('facade_heights_measured', ('sill','head'))):
                        if ((old.get(mark) or old.get('facade_size_measured')) and not printed
                                and (detail_read or not piece.get(mark))):
                            piece[mark] = True
                            for key in fields:
                                piece[key] = old[key]
                        elif printed:
                            piece.pop(mark, None)
                    piece.pop('facade_size_measured', None)
                    wall = next(w for w in house['walls'] if w['id']==piece['wall'])
                    length = math.dist(wall['from'],wall['to'])
                    at = max(piece['width']/2, min(length-piece['width']/2,piece['at']))
                    if piece['width'] <= length and abs(at-piece['at']) <= .5+1e-9:
                        piece['at'] = at
                    else:
                        piece['width'] = old['width']
                if kind == 'roof':
                    carry_fields(old, piece, overwrite=True)
                piece.pop('facade_printed_size', None)
                merged[merged.index(old)] = deepcopy(piece)
                if kind == 'wall':
                    # A wider read can cover several earlier fragments.
                    merged = [p for p in merged if p['id'] == piece['id'] or protected(p) or p in tentative
                              or separate_draft(p)
                              or p.get('level') != piece.get('level')
                              or p.get('src', {}).get('step') == piece.get('src', {}).get('step')
                              or not _near_geometry(_geometry(p, kind, house),
                                                    _geometry(piece, kind, house), kind)]
        else:
            # UUIDs also avoid IDs of removed pieces and tombstones.
            used = {p['id'] for p in merged}
            while piece['id'] in used:
                piece['id'] = f'{kind}:{uuid.uuid4().hex}'
            kept.add(piece['id'])
            piece.pop('facade_printed_size', None)
            merged.append(deepcopy(piece))
    if replacements:
        # A proposed correction can still be absorbed by another carrier.
        # Keep only any part of its trace the actual surviving walls leave open.
        carriers = [w for w in merged if w not in tentative and w.get('state') != 'ghost'
                    and w.get('kind') != 'separator']
        carriers.extend(w for w in wall_anchors if w.get('state') != 'ghost' and w.get('kind') != 'separator')
        kept_walls = []
        for wall in merged:
            if wall not in replacements:
                kept_walls.append(wall)
            elif _rooms_wall_gaps(wall, carriers):
                kept_walls.extend(_rooms_wall_remainders([wall], carriers, tentative=True,
                                                        tolerance=_WALL_TOLERANCE))
        merged = kept_walls
    if tentative:
        # Older publications can already contain multiple copies of a trace.
        reviewed = [w for w in live_tiles if protected(w)]
        unique = []
        for wall in merged:
            if not _tentative_tile_wall(wall) or wall.get('state') == 'ghost' or protected(wall):
                unique.append(wall)
                continue
            length = math.dist(wall['from'], wall['to'])
            if any((span := _wall_span_on_trace(wall, other, twin_details.LINE_TOLERANCE, length))
                   and span[1] - span[0] > twin_joints.TILE_NUDGE
                   for other in reviewed if _same_wall_type(wall, other)):
                parts = _rooms_wall_remainders([wall], reviewed, tentative=True,
                                               tolerance=twin_details.LINE_TOLERANCE)
            else:
                parts = [wall]
            unique.extend(parts)
            reviewed.extend(parts)
        merged = unique
    if step and (step.get('reread') or build.get('existing')):
        removed = {step['id'], *step.get('removed_steps', [])}
        # Block/floor reads do not own independent awnings. A roof read (even
        # one with no awnings left), or an explicit supported-roof read, does.
        keep_supports = (kind == 'roof' and step.get('kind') != 'roof'
                         and not any(is_supported(p) for p in incoming))
        if kind == 'opening' and retained_wall_parts:
            kept.update(p['id'] for p in merged if p.get('wall') in retained_wall_parts)
        merged = [p for p in merged if protected(p) or (keep_supports and is_supported(p)) or p['id'] in kept
                  or p.get('src', {}).get('step') not in removed]
    if kind == 'opening':
        for p in merged:
            p.pop('facade_printed_size', None)
    return merged


def _ghost(build, step, piece, why=''):
    geometry = {k: deepcopy(piece[k]) for k in
                ('id', 'level', 'from', 'to', 'wall', 'at', 'position', 'polygon', 'rect', 'outline', 'lot') if k in piece}
    if piece.get('state') == 'ghost' and 'position' in geometry:
        geometry.pop('wall', None)
        geometry.pop('at', None)
    _event(build, 'ghost', step=step['id'], piece=geometry, why=why)


def _reattach(house, old_house, ghosts, *, notes=None, clip_openings=False):
    for opening in house['openings']:
        if opening.get('src', {}).get('person'):
            continue
        old_wall = next((w for w in old_house['walls'] if w['id'] == opening.get('wall')), None)
        if old_wall is None:
            continue
        wall = next((w for w in house['walls'] if w['id'] == old_wall['id']), None)
        if wall and wall['from'] == old_wall['from'] and wall['to'] == old_wall['to']:
            continue
        geometry = _geometry(opening, 'opening', old_house)
        point = [(geometry['from'][i] + geometry['to'][i]) / 2 for i in (0, 1)]
        walls = [w for w in house['walls'] if w['level'] == old_wall['level']]
        hit = min(((*_nearest(point, w['from'], w['to']), w) for w in walls),
                  key=lambda h: h[0], default=None)
        reasons = []
        if hit:
            distance, at, wall = hit
            # Ghosts also need a valid carrier or normalize drops them. Retain
            # the original centre separately when the carrier needs checking.
            length = math.dist(wall['from'], wall['to'])
            half = opening['width'] / 2
            clamped = max(half, min(length - half, at))
            limit = _REATTACH_CLAMP_FT + 1e-9
            # A new split can cut into the end of a generated opening. If a
            # full-width shift would be too large, keep the part on its span.
            if clip_openings and abs(clamped - at) > limit and distance <= 1 and wall.get('state') != 'ghost':
                start, end = max(0, at - half), min(length, at + half)
                centre = (start + end) / 2
                if end > start and abs(centre - at) <= limit and opening['width'] - (end - start) <= 2 * limit:
                    opening.setdefault('read_geometry', geometry)
                    opening['width'] = end - start
                    clamped = centre
                    if notes is not None:
                        notes.append(f"Clipped {opening['kind']} on {old_wall['level']} at {point} ft "
                                     f"from {2 * half:g} to {opening['width']:g} ft to fit the replacement wall.")
            opening.update(wall=wall['id'], at=clamped)
            if distance > 1:
                reasons.append('No replacement wall is within 1 ft of this opening.')
            if abs(clamped - at) > limit or opening['width'] > length:
                reasons.append('The opening was clamped to the replacement wall span.')
            if wall.get('state') == 'ghost':
                reasons.append('The nearest wall is still a ghost.')
        else:
            reasons.append('There is no replacement wall on this floor.')
        if reasons:
            opening.update(state='ghost', why=' '.join(reasons), position=point)
            ghosts.append(opening)
            if notes is not None:
                notes.append(f"Review {opening['kind']} on {old_wall['level']} at {point} ft: {opening['why']}")


def _spend(build):
    cost = math.fsum(e['usd'] for e in twin_cost.entries() if e.get('run') == build['id'])
    if cost != build['cost']:
        build['cost'] = cost
        _event(build, 'cost', cost=cost)


def _draft_pages(build, *, floors_only=False):
    roles = ('floor',) if floors_only else ('floor', 'roof', 'elevation', 'other')
    return sorted((r for r in twin_store.page_roles()
                   if r.get('building') == build['inputs']['building']['id'] and r['role'] in roles),
                  key=lambda r: (r['page'], r.get('box') or _FULL, r['source']))


def _draft_levels(fragment, pages, *, partial=False):
    """Share level identities between a draft merge and its sheet registrations."""
    names = {}
    for page in fragment.get('pages', []):
        sheet = next((r for i, r in enumerate(pages) if r.get('image', i) == page['image']), None)
        if sheet and sheet['role'] == 'floor' and _level_name(sheet.get('level')):
            names.setdefault(page['level'], sheet.get('level'))
    floors = _unique_floors([p for p in pages if p['role'] == 'floor'])
    floor_keys = {_level_name(f.get('level')) for f in floors} - {''}
    levels, remap, named = [], {}, {}
    for original in sorted(fragment.get('building', {}).get('levels', []),
                           key=lambda l: l['elevation']):
        level = deepcopy(original)
        own_key = _level_name(level.get('name'))
        fallback = (floors[len(levels)].get('level')
                    if not partial and len(levels) < len(floors)
                    and own_key not in named and own_key not in floor_keys else None)
        name = names.get(level['id']) or (fallback if _level_name(fallback) else None)
        level['name'] = name or level['name']
        key = _level_name(level['name'])
        previous = named.get(key) if key else None
        if previous is not None:
            remap[level['id']] = previous['id']
            if not previous.get('outline') and level.get('outline'):
                previous['outline'] = level['outline']
            if level.get('half'):
                previous['half'] = True
            continue
        lid = level['id'] if partial else f'L{len(levels) + 1}'
        remap[level['id']] = lid
        level['id'] = lid
        levels.append(level)
        if key:
            named[key] = level
    return levels, remap


def _accepted_rooms_steps(build, result, house):
    """Use the accepted draft's level/page pairing; dropped floors get no read."""
    sheets = result.get('sheets', [])
    _, remap = _draft_levels(result['fragment'], sheets)
    assigned = {p['image']: remap.get(p['level']) for p in result['fragment'].get('pages', [])}
    floors = [s for s in sheets if s['role'] == 'floor']
    def floor_key(row):
        return _level_name(row.get('level')) or (row['source'], row['page'], tuple(row.get('box') or _FULL))
    fallback = {floor_key(row): f'L{i+1}'
                for i, row in enumerate(_unique_floors(floors))}
    by_level = {}
    for row in floors:
        lid = assigned.get(row['image']) or fallback.get(floor_key(row))
        # Persist only page selection, not the crop's raster metadata.
        by_level.setdefault(lid, []).append({k: deepcopy(v) for k, v in row.items()
                                            if k not in ('image', 'crop')})
    previous = {s['id']: s for s in build['steps'] if s['kind'] == 'draft_rooms'}
    rooms = []
    for index, level in enumerate(sorted(house['levels'], key=lambda l: l['elevation'])):
        pages = by_level.get(level['id'], [])
        if not pages or level.get('state') == 'ghost':
            continue
        name = level.get('name') or f'Floor {index+1}'
        step = _step('draft_rooms', {**pages[0], 'level': name}, level['id'], name=f'Rooms, {name}')
        step.update(id=f"draft_rooms-{level['id'][1:]}", pages=pages, removed_steps=['draft_rooms'])
        old = previous.get(step['id'])
        if old is not None:
            step['removed_steps'] = list(dict.fromkeys([*old.get('removed_steps', []), 'draft_rooms']))
            step = {**old, **{k: v for k, v in step.items() if k != 'status'}}
        rooms.append(step)
    return rooms


def _retire_obsolete_rooms(build, rooms, house, notes):
    """Retire reads and their openings against the selected successor steps."""
    previous = {s['id'] for s in build['steps'] if s['kind'] == 'draft_rooms'}
    obsolete = set(previous) - {s['id'] for s in rooms}
    # The combined historical read is retired level by level by its successors.
    obsolete.discard('draft_rooms')
    successors = {s['level'] for s in rooms}
    obsolete.update(s['id'] for s in build['steps'] if s['kind'] == 'draft_tiles'
                    and s['level'] not in successors)
    protected_walls = {o.get('wall') for o in house.get('openings', []) if o.get('src', {}).get('person')}
    removed_walls = set()
    removed = set()
    for key in ('walls', 'rooms'):
        kept = []
        for piece in house.get(key, []):
            src = piece.get('src', {})
            retired = (src.get('step') in obsolete or
                       (src.get('step') == 'draft_rooms' and piece.get('level') not in successors))
            if retired and not src.get('person') and not (key == 'walls' and piece['id'] in protected_walls):
                removed.add(piece['id'])
                if key == 'walls':
                    removed_walls.add(piece['id'])
            else:
                kept.append(piece)
        if key in house:
            house[key] = kept
    if 'openings' in house:
        kept = []
        for opening in house['openings']:
            src = opening.get('src', {})
            if (opening.get('wall') in removed_walls or src.get('step') in obsolete) and not src.get('person'):
                removed.add(opening['id'])
            else:
                kept.append(opening)
        house['openings'] = kept
    if 'flags' in house:
        house['flags'] = [f for f in house['flags'] if f.get('source_step') not in obsolete]
    if removed:
        note = 'Removed the rooms read for a floor that is no longer part of this build.'
        if note not in notes:
            notes.append(note)
    return removed


def _sync_rooms_steps(build, rooms):
    rest = [s for s in build['steps'] if s['kind'] != 'draft_rooms']
    at = next(i for i, s in enumerate(rest) if s['kind'] == 'draft')+1
    build['steps'] = rest[:at] + rooms + rest[at:]


def detail_estimates(floors):
    """Budget the floor views and one flight between each pair of storeys."""
    floors = _unique_floors(floors)
    tiles = sum(_page_tile_count(row) for row in floors)
    levels = len(floors)
    return {'draft_tiles': tiles * twin_cost.estimate('draft_tiles', 2),
            'stair_detail': max(0, levels - 1) * twin_cost.estimate('stair_detail', min(3, levels))}


def _page_tile_count(row):
    size = twin_store.master_size(row['source'], row['page'])
    if size is None:
        return twin_details.GRID_SIZE ** 2
    box = twin_details.pixel_box(row.get('box') or _FULL, size)
    return len(twin_details.tile_grid(box, native=max(size) >= 7199))


def _sync_detail_steps(build, house, floor_plans=None, notes=None):
    steps = [s for s in build['steps'] if s['kind'] not in ('draft_tiles', 'stair_detail')]
    previous = {s['id']: s for s in build['steps']}
    rooms = [s for s in steps if s['kind'] == 'draft_rooms']
    pages = {s['level']: [row for row in s['pages']
                         if twin_store.registration(row['source'], row['page'], s['level'])] for s in rooms}
    levels = sorted((l for l in house['levels'] if l.get('state') != 'ghost'), key=lambda l: l['elevation'])
    by_level = {l['id']: i for i, l in enumerate(levels)}
    floor_indices = {}
    for room in rooms:
        level = room['level']
        candidates = pages[level]
        if level not in by_level or not candidates:
            continue
        chosen = (floor_plans or {}).get(level)
        index = next((i for i, row in enumerate(candidates)
                      if chosen and _floor_view_key(row) == _floor_view_key(chosen)), None)
        if index is None:
            index = 0
            if chosen and notes is not None:
                notes.append(f"Floor details on {room['level_name']}: chosen sheet {chosen['page']} is unavailable. "
                             f"Using sheet {candidates[0]['page']}.")
        floor_indices[level] = index

    def preserve(step):
        old = previous.get(step['id'])
        if old:
            step = {**old, **{key: value for key, value in step.items() if key != 'status'}}
        return step

    stairs = []
    for index, stair in enumerate(house.get('stairs', []), 1):
        lower = by_level.get(stair['level'])
        if lower is None or stair.get('state') == 'ghost' or stair.get('src', {}).get('person'):
            continue
        upper = by_level.get(stair.get('to_level'))
        if upper is None:
            upper = next((i for i in range(lower + 1, len(levels))
                          if abs(levels[i]['elevation'] - stair.get('rise_to', -1)) <= .01), None)
        if upper is None or upper <= lower:
            continue
        lower_id, upper_id = levels[lower]['id'], levels[upper]['id']
        if not pages.get(lower_id) or not pages.get(upper_id):
            continue
        view_levels = [lower_id, upper_id, *[l['id'] for l in levels[upper + 1:upper + 2]]]
        views = [dict(row, view_level=lid) for lid in view_levels for row in pages.get(lid, [])]
        preferred = []
        for lid in view_levels:
            if lid in floor_indices:
                candidates, first = pages[lid], floor_indices[lid]
                preferred.extend(dict(row, view_level=lid)
                                 for row in [candidates[first], *candidates[:first], *candidates[first + 1:]])
        step = _step('stair_detail', level=lower_id, name=f'Stair detail, {index}')
        step.update(id=f'stair_detail-{index}', stair=stair['id'], upper=upper_id, pages=views,
                    preferred_pages=preferred)
        stairs.append(preserve(step))

    result = []
    for step in steps:
        if step['kind'] == 'draft':
            result.extend([step, *stairs])
            continue
        if step['kind'] == 'draft_rooms' and step['level'] in floor_indices:
            level = step['level']
            # Retain the sheet's original ordinal for older multi-page recordings.
            index = floor_indices[level]
            chosen = pages[level][index]
            detail = _step('draft_tiles', chosen, level=level, name=f"Floor details, {step['level_name']}")
            detail.update(id=f"draft_tiles-{by_level[level] + 1}", pages=[chosen], page_index=index + 1)
            result.append(preserve(detail))
            if notes is not None:
                for row in step['pages']:
                    if _floor_view_key(row) != _floor_view_key(chosen):
                        notes.append(f"Floor details on {step['level_name']}: sheet {row['page']} not tiled.")
        result.append(step)
    build['steps'] = result


def _drop_empty_levels(house, notes):
    occupied = {p.get('level') for key in ('walls', 'rooms', 'stairs', 'fixtures', 'lights')
                for p in house.get(key, [])}
    occupied.update(s.get('to_level') for s in house.get('stairs', []))
    rises = [s.get('rise_to') for s in house.get('stairs', [])]
    rises = [r for r in rises if type(r) in (int, float) and math.isfinite(r)]
    for level in house['levels']:
        if any(abs(r - level['elevation']) <= 1e-6 for r in rises):
            occupied.add(level['id'])
    kept = []
    for level in house['levels']:
        if level.get('outline') or level['id'] in occupied or level.get('src', {}).get('person'):
            kept.append(level)
        elif notes is not None:
            notes.append(f"Dropped empty level {level['name']}: no outline, walls, rooms, fixtures, lights or stairs reaching it.")
    house['levels'] = kept


def _migrate_crop_draft(house, draft, step, tombstones, notes):
    before, stones, old_notes = deepcopy(house), deepcopy(tombstones), list(notes)
    try:
        _migrate_crop_draft_frame(house, draft, step, tombstones, notes)
    except Exception:
        logger.info('Crop-frame migration could not fit the drawings', exc_info=True)
        house.clear()
        house.update(before)
        tombstones[:] = stones
        notes[:] = old_notes
        _crop_draft_poor_fit(house, step, notes)


def _crop_draft_poor_fit(house, step, notes):
    line = 'Some of your changes may need moving: the new reading of the drawings sits differently.'
    if line not in notes:
        notes.append(line)
    levels = sorted((l for l in house.get('levels', []) if l.get('outline')),
                    key=lambda l: l['elevation'])
    remap = {level['id']: f'L{i + 1}' for i, level in enumerate(levels)}
    collections = [house.get(key, []) for key in
                   ('walls', 'openings', 'rooms', 'stairs', 'fixtures', 'lights')]
    collections += [house['roof'].get('sections', []), house['roof'].get('extensions', []),
                    twin_plan.porches(house), levels]
    for collection in collections:
        for piece in collection:
            if 'level' in piece:
                piece['level'] = remap.get(piece['level'], piece['level'])
            if not piece.get('src', {}).get('person') and piece.get('src', {}).get('step'):
                piece['src'] = {'sheet': '', 'page': 1, 'step': step['id']}
    for level in levels:
        level['id'] = remap[level['id']]
    house['levels'] = levels


def _migrate_crop_draft_frame(house, draft, step, tombstones, notes):
    """Change the old read frame once, alongside publication of the draft."""
    steps = {(w.get('src') or {}).get('step', '') for w in house['walls']}
    if 'draft' in steps or not any(s.startswith(('walls:', 'outline:')) for s in steps):
        return
    old_levels = sorted((l for l in house['levels'] if l.get('outline')),
                        key=lambda l: l['elevation'])
    new_levels = sorted(draft.get('levels', []), key=lambda l: l['elevation'])
    if not new_levels:
        return
    try:
        move, rms = twin_register.fit_outline(old_levels[0]['outline'], new_levels[0]['outline'])
    except (IndexError, ValueError):
        move, rms = None, math.inf
    good = rms <= 2 and abs(move['angle']) <= 1
    if not good:
        _crop_draft_poor_fit(house, step, notes)
        return
    level_ids = {level['id']: f'L{i + 1}' for i, level in enumerate(old_levels)}

    def point(p):
        return twin_register.to_world({'position': move['offset'], 'rotation': move['angle']}, p)

    def direction(side):
        vectors = {'x0': [-1, 0], 'x1': [1, 0], 'y0': [0, -1], 'y1': [0, 1]}
        vector = twin_register._rotate(vectors[side], move['angle'])
        return min(vectors, key=lambda key: math.dist(vector, vectors[key]))

    def geometry(piece):
        for key in ('from', 'to', 'position', 'at'):
            if isinstance(piece.get(key), (list, tuple)):
                piece[key] = point(piece[key])
        for key in ('outline', 'polygon', 'points', 'polyline'):
            if key in piece:
                piece[key] = [point(p) for p in piece[key]]
        if 'rect' in piece:
            corners = [point(p) for p in _corners(piece['rect'])]
            piece['rect'] = _bounds(corners)
        for column in piece.get('columns', []):
            geometry(column)
        if piece.get('read_geometry'):
            geometry(piece['read_geometry'])
        for key in ('survey_depth', 'photo_depth'):
            if piece.get(key):
                geometry(piece[key])
        for column in piece.get('photo_drawn_columns', []):
            geometry(column)

    gables = {o['id']: _geometry(o, 'opening', house) for o in house['openings'] if 'gable' in o}
    porch_alias = house.get('porch')
    house['porches'] = twin_plan.porches(house)
    if porch_alias:
        house['porch'] = next(p for p in house['porches'] if p['id'] == porch_alias['id'])
    collections = [house.get(key, []) for key in
                   ('levels', 'walls', 'openings', 'rooms', 'stairs', 'fixtures', 'lights')]
    collections += [house['roof']['sections'], house['roof'].get('extensions', []), house['porches']]
    seen = set()
    for collection in collections:
        for piece in collection:
            if id(piece) in seen:
                continue
            seen.add(id(piece))
            if good:
                geometry(piece)
                if piece.get('ridge') in ('x', 'y'):
                    piece['ridge'] = direction(piece['ridge'] + '1')[0]
                if piece.get('low_side') in ('x0', 'x1', 'y0', 'y1'):
                    piece['low_side'] = direction(piece['low_side'])
                if piece.get('pitches'):
                    piece['pitches'] = {direction(side): pitch for side, pitch in piece['pitches'].items()}
            if 'level' in piece:
                piece['level'] = level_ids.get(piece['level'], piece['level'])
            if not piece.get('src', {}).get('person') and piece.get('src', {}).get('step'):
                # Retire every crop read in this draft merge, even if its
                # geometry has no match. Retained carriers keep stable ids.
                piece['src'] = {'sheet': '', 'page': 1, 'step': step['id']}
    for level in old_levels:
        level['id'] = level_ids[level['id']]
    house['levels'] = old_levels
    if good:
        for opening in house['openings']:
            if opening['id'] not in gables:
                continue
            endpoints = [point(p) for p in gables[opening['id']].values()]
            section = next(s for s in house['roof']['sections'] if s['id'] == opening['section'])
            axis = 1 if section['ridge'] == 'x' else 0
            center = [(endpoints[0][i] + endpoints[1][i]) / 2 for i in (0, 1)]
            opening.pop('x' if axis else 'y', None)
            opening['y' if axis else 'x'] = center[axis]
            opening['gable'] = min(('front', 'rear'), key=lambda side:
                abs(center[1 - axis] - section['rect'][1 - axis + (0 if side == 'front' else 2)]))
        for stone in tombstones:
            if stone.get('building') != house['id']:
                continue
            geometry(stone['geometry'])
            if stone.get('read_geometry'):
                geometry(stone['read_geometry'])
            stone['level'] = level_ids.get(stone['level'], stone['level'])
            stone['src'] = {'sheet': '', 'page': 1, 'step': step['id']}
        if house.get('position_from') == 'person':
            # new = Rfit * old + offset. Compose the inverse fit with the
            # old lot transform so every migrated point stays put on the lot.
            house['rotation'] = (house['rotation'] - move['angle']) % 360
            delta = twin_register._rotate(move['offset'], house['rotation'])
            house['position'] = [house['position'][i] - delta[i] for i in (0, 1)]


def _rooms_wall_remainders(walls, hosts, *, tentative=False, tolerance=_WALL_TOLERANCE):
    """Subtract settled carriers from near-parallel room-read retraces, in read order."""
    result = []
    for wall in walls:
        origin = wall['from']
        length = math.dist(origin, wall['to'])
        if length < _WALL_TOLERANCE:
            # A whole read wall under 1 ft is deliberately dropped as read noise.
            continue
        direction = [(wall['to'][i] - origin[i]) / length for i in (0, 1)]
        intervals = [(0, length)]
        cut_hosts = {}
        for host in hosts:
            if host.get('level') != wall.get('level') or (tentative and not _same_wall_type(wall, host)):
                continue
            vector = [host['to'][i] - host['from'][i] for i in (0, 1)]
            host_length = math.hypot(*vector)
            if not host_length or abs(sum(vector[i] * direction[i] for i in (0, 1))) < (
                    _WALL_PARALLEL_COS * host_length):
                continue
            offsets = [[host[key][i] - origin[i] for i in (0, 1)] for key in ('from', 'to')]
            if tentative:
                span = _wall_span_on_trace(wall, host, tolerance, length)
                if span is None:
                    continue
                lo, hi = span
            else:
                if any(abs(p[0] * direction[1] - p[1] * direction[0]) > tolerance for p in offsets):
                    continue
                lo, hi = sorted(sum(p[i] * direction[i] for i in (0, 1)) for p in offsets)
            remaining = []
            for start, end in intervals:
                if hi <= start or lo >= end:
                    remaining.append((start, end))
                    continue
                if lo > start:
                    remaining.append((start, lo))
                    cut_hosts[lo] = host
                if hi < end:
                    remaining.append((hi, end))
                    cut_hosts[hi] = host
            intervals = remaining
        intervals = [(start, end) for start, end in intervals if end - start >= _WALL_TOLERANCE]
        for index, (start, end) in enumerate(intervals):
            part = deepcopy(wall)
            if start != 0 or end != length:
                part.update({'from': [origin[i] + direction[i] * start for i in (0, 1)],
                             'to': [origin[i] + direction[i] * end for i in (0, 1)]})
                carriers = [cut_hosts[edge] for edge in (start, end) if edge in cut_hosts]
                if not tentative and carriers and all(host is carriers[0] for host in carriers):
                    # A clipped retrace within the carrier's thickness is
                    # a continuation of that wall, even if the read drifts.
                    host = carriers[0]
                    projected = {key: twin_joints._project(part[key], host) for key in ('from', 'to')}
                    if all(math.dist(part[key], point) <= host.get('thickness', .33) / 2
                           for key, point in projected.items()):
                        part.update(projected)
            if index:
                part['id'] = f'wall:{uuid.uuid4().hex}'
            result.append(part)
    return result


def _rooms_fixed_walls(house, level=None):
    """Context and merge must agree on the walls the rooms read may change."""
    host_ids = {o.get('wall') for o in house['openings'] if o.get('state') != 'ghost'}
    return [w for w in house['walls'] if w.get('state') != 'ghost'
            and (level is None or w['level'] == level)
            and not _tentative_tile_wall(w)
            and (w.get('exterior') or w['id'] in host_ids
                 or w.get('src', {}).get('step', '').startswith('draft_tiles-'))]


def _rooms_checked_trace(wall, anchors):
    """Place a repeated rooms trace on its checked opening carrier."""
    from services.twin_wall_check import ALIGNED, NEAR

    for anchor in anchors:
        original = anchor.get('read_geometry') or {}
        if (anchor.get('src', {}).get('person') or not _same_wall_type(wall, anchor)
                or not {'from', 'to'} <= original.keys() or not _parallel_opening_walls(wall, anchor)):
            continue
        if not any(all(math.dist(wall[key], original[end]) <= 1e-6 for key, end in zip(('from', 'to'), keys))
                   for keys in (('from', 'to'), ('to', 'from'))):
            continue
        projected = {key: twin_joints._project(wall[key], anchor) for key in ('from', 'to')}
        if ALIGNED < max(math.dist(wall[key], point) for key, point in projected.items()) <= NEAR + 1e-6:
            return {**wall, **projected}
    return wall


_tentative_tile_wall = twin_joints.tentative_tile_wall


def _same_wall_type(a, b):
    return a.get('level') == b.get('level') and bool(a.get('exterior')) == bool(b.get('exterior'))


def _draft_interior(wall):
    return (wall.get('src', {}).get('step') == 'draft' and not wall.get('exterior')
            and wall.get('role') != 'roof_bounded' and wall.get('kind') != 'separator')


# How far beside the line a wall was drawn on a rooms read still replaces it.
_DRAWN_REACH = .5 + 1e-9


def _drawn_line(wall):
    """The wall on the line it was drawn on, which a check may have moved it off."""
    observed = wall.get('read_geometry') or wall
    if math.dist(observed['from'], observed['to']) <= 1e-9:
        return wall
    return {key: twin_joints._project(wall[key], observed) for key in ('from', 'to')}


def _reconcile_rooms_carriers(house, step, notes, merged=None):
    """Use the rooms datum for overlapping draft runs and their continuations."""
    walls = house['walls']
    protected = {o.get('wall') for o in house['openings'] if o.get('src', {}).get('person')}
    reads = [w for w in walls if w.get('src', {}).get('step') == step['id']
             and not w.get('exterior') and w.get('role') != 'roof_bounded'
             and w.get('kind') != 'separator' and w.get('state') not in ('ghost', 'proposal')]
    candidates = []
    for draft in walls:
        if (not _draft_interior(draft) or draft.get('state') == 'ghost'
                or draft.get('src', {}).get('person') or draft['id'] in protected):
            continue
        length = math.dist(draft['from'], draft['to'])
        draft_line = _drawn_line(draft)
        matches = [(span[1] - span[0], read) for read in reads if _same_wall_type(draft, read)
                   and (span := _wall_span_on_trace(draft_line, read, _DRAWN_REACH, length)) is not None]
        if matches:
            overlap, read = max(matches, key=lambda match: match[0])
            offset = max(math.dist(draft_line[key], twin_joints._project(draft_line[key], read))
                         for key in ('from', 'to'))
            candidates.append((offset, -overlap, draft['id'], read, draft_line))
    carriers = {}
    accepted = {}
    for _, _, wid, read, line in sorted(candidates, key=lambda match: match[:3]):
        traces = accepted.setdefault(read['id'], [])
        length = math.dist(line['from'], line['to'])
        if any(_wall_span_on_trace(line, other, 1 + 1e-9, length) is not None
               and any(math.dist(line[key], twin_joints._project(line[key], other)) > 1e-6 for key in ('from', 'to'))
               for other in traces):
            continue  # overlapping draft faces may describe a chase
        traces.append(line)
        carriers[wid] = read
    if not carriers:
        return

    original = deepcopy(walls)
    replacements, moved = [], []
    used = {w['id'] for w in walls}
    for wall in walls:
        carrier = carriers.get(wall['id'])
        if carrier is None:
            replacements.append(wall)
            continue
        projected = {key: twin_joints._project(wall[key], carrier) for key in ('from', 'to')}
        trace = {**wall, **projected}
        length = math.dist(trace['from'], trace['to'])
        moved.append((wall, carrier, trace))
        covers = [w for w in reads if _same_wall_type(w, carrier)
                  and all(math.dist(w[k], twin_joints._project(w[k], carrier)) < 1e-6 for k in ('from', 'to'))]
        spans = [(lo, hi) for lo, hi in _uncovered_spans(trace, covers, 1e-6) if hi - lo >= 1e-6]
        if not spans and merged is not None:
            merged.add(wall['id'])
        for index, (lo, hi) in enumerate(spans):
            part = twin_model_bridge._wall_slice(trace, lo / length, hi / length)
            if index:
                suffix = 2
                while f"{wall['id']}~{suffix}" in used:
                    suffix += 1
                part['id'] = f"{wall['id']}~{suffix}"
                used.add(part['id'])
            replacements.append(part)

    # A branch which met the removed run can reach the new datum along its
    # own line. Leave unrelated tips and person geometry at their read points.
    for wall in replacements:
        if (wall.get('exterior') or wall.get('kind') == 'separator' or wall.get('state') == 'ghost'
                or wall.get('src', {}).get('person') or wall['id'] in protected):
            continue
        for end in ('from', 'to'):
            point = wall[end]
            for old, carrier, trace in moved:
                if (not _same_wall_type(wall, old) or _parallel_opening_walls(wall, old)
                        or not twin_joints._touches_wall(point, [old], 1e-6)):
                    continue
                delta = twin_model_graph._delta(wall['from'], wall['to'])
                axis = twin_model_graph._delta(carrier['from'], carrier['to'])
                cross = twin_model_graph._cross(delta, axis)
                if abs(cross) < 1e-9:
                    continue
                t = twin_model_graph._cross(twin_model_graph._delta(point, carrier['from']), axis) / cross
                landing = [p + t * d for p, d in zip(point, delta)]
                ends = [landing if key == end else wall[key] for key in ('from', 'to')]
                if (math.dist(point, landing) <= 1 and twin_joints._touches_wall(landing, [trace, carrier], 1e-6)
                        and twin_joints.keeps_direction(wall, ends)):
                    wall[end] = landing
                    break

    house['walls'] = replacements
    _reattach({**house, 'walls': [w for w in replacements if w.get('kind') != 'separator']},
              {'walls': original, 'roof': house['roof']}, [], notes=notes, clip_openings=True)


def _rooms_wall_gaps(wall, pieces):
    return any(end - start > twin_details.LINE_TOLERANCE for start, end in _uncovered_spans(
        wall, (p for p in pieces if _same_wall_type(p, wall)), _WALL_TOLERANCE))


def _rooms_tentative_match(wall, piece, house):
    if not _same_wall_type(wall, piece) or _rooms_wall_gaps(wall, [piece]):
        return False
    return (not _uncovered_spans(wall, [piece], twin_joints.TILE_NUDGE)
            or (_matches(piece, wall, 'wall', house) and not _rooms_wall_gaps(piece, [wall])))


def _rooms_replace_tentative(wall, pieces, house):
    length = math.dist(wall['from'], wall['to'])
    covering = [p for p in pieces if _same_wall_type(p, wall)
                and _wall_span_on_trace(wall, p, _WALL_TOLERANCE, length) is not None]
    if not covering:
        return False
    if _rooms_wall_gaps(wall, covering):
        # A partial rooms read confirms its own span even when it sits exactly
        # on the trace. Retire the overlap and keep the uncovered tile length.
        return any((span := _wall_span_on_trace(wall, p, _WALL_TOLERANCE, length))
                   and span[1] - span[0] > twin_joints.TILE_NUDGE for p in covering)
    # An exact same-line split keeps its original carrier and opening offsets.
    return any(_rooms_tentative_match(wall, p, house) or any(
        end - start > 1e-6 for start, end in _uncovered_spans(p, [wall], 1e-6)) for p in covering)


def _tile_room_partitions(rooms, walls, house):
    """Recover omitted solid partitions where a tile trace backs a shared read edge."""
    protected = {o.get('wall') for o in house['openings'] if o.get('src', {}).get('person')}
    tentative = [w for w in house['walls'] if _tentative_tile_wall(w)
                 and w.get('state') != 'ghost' and w['id'] not in protected]
    if not tentative:
        return []
    fixed = [w for w in house['walls'] if w not in tentative and w.get('state') != 'ghost'
             and w.get('kind') != 'separator']
    boundaries = []
    for room in rooms:
        polygon = room['polygon']
        if not twin_plan._polygon(polygon) or room.get('state') == 'ghost':
            continue
        for i, (a, b) in enumerate(zip(polygon, polygon[1:] + polygon[:1])):
            boundaries.append((room, i in room.get('virtual', []),
                               {'level': room['level'], 'from': a, 'to': b, 'exterior': False}))
    inferred = []
    for i, (room, virtual, edge) in enumerate(boundaries):
        if virtual:
            continue
        length = math.dist(edge['from'], edge['to'])
        traces = [w for w in tentative if _same_wall_type(w, edge)
                  and _wall_span_on_trace(edge, w, twin_joints.TILE_NUDGE, length) is not None]
        if not traces:
            continue
        for other, other_virtual, boundary in boundaries[i + 1:]:
            if room is other or other_virtual or not _same_wall_type(edge, boundary):
                continue
            shared = _wall_span_on_trace(edge, boundary, twin_details.LINE_TOLERANCE, length)
            if shared is None or shared[1] - shared[0] < _WALL_TOLERANCE:
                continue
            origin = edge['from']
            partition = {**edge, **{key: [a + (b - a) * distance / length for a, b in zip(origin, edge['to'])]
                                    for key, distance in zip(('from', 'to'), shared)}}
            span_length = shared[1] - shared[0]
            backing = [trace for trace in traces
                       if _wall_span_on_trace(partition, trace, twin_joints.TILE_NUDGE, span_length)]
            gaps = _uncovered_spans(partition, backing, twin_joints.TILE_NUDGE)
            if span_length - sum(hi - lo for lo, hi in gaps) < span_length / 2 - 1e-6:
                # The unmatched trace stays at its observed position and extent.
                continue
            trace = backing[0]
            partition.update(id=trace['id'], height=trace['height'], thickness=trace['thickness'],
                             role='interior')
            inferred.extend(_rooms_wall_remainders([partition], [*fixed, *walls, *inferred],
                                                    tentative=True, tolerance=twin_details.LINE_TOLERANCE))
    return inferred


def _scope_rooms(fragment, level, notes=None):
    """Also guard cached/partial answers, which can bypass the read parser."""
    if level is None:  # Historical unscoped build state.
        return fragment
    scoped = {}
    for key in ('rooms', 'walls'):
        scoped[key] = []
        for piece in fragment.get(key, []):
            if piece.get('level') == level:
                scoped[key].append(piece)
            elif notes is not None:
                notes.append(f"Left out a {key[:-1]} outside the requested level.")
    return scoped


def _fit_read_opening(opening, source, walls):
    """Carry a read centre onto its surviving wall, within the existing wall tolerance."""
    length = math.dist(source['from'], source['to'])
    if not length:
        return None
    direction = [(source['to'][i] - source['from'][i]) / length for i in (0, 1)]
    point = [source['from'][i] + direction[i] * opening['at'] for i in (0, 1)]
    candidates = []
    for wall in walls:
        if (wall['level'] != source['level'] or bool(wall.get('exterior')) != bool(source.get('exterior'))
                or wall.get('state') == 'ghost'):
            continue
        span = math.dist(wall['from'], wall['to'])
        if span < opening['width']:
            continue
        projection = sum((wall['to'][i] - wall['from'][i]) * direction[i] for i in (0, 1))
        if abs(projection) < _WALL_PARALLEL_COS * span:
            continue
        distance, at = _nearest(point, wall['from'], wall['to'])
        half = opening['width'] / 2
        if distance <= _WALL_TOLERANCE and half - _OPENING_ROUNDING_FT <= at <= span - half + _OPENING_ROUNDING_FT:
            candidate = {**opening, 'wall': wall['id'], 'at': max(half, min(span - half, at))}
            if twin_plan._opening_error(candidate, {wall['id']: wall}, {}) is None:
                candidates.append((wall['id'] != opening['wall'], distance, wall['id'], candidate))
    return min(candidates, key=lambda row: row[:3])[-1] if candidates else None


def _rooms_read_openings(draft, source_walls, house, build, step, tombstones, notes, retained_wall_parts=None):
    if not draft and not any(o.get('src', {}).get('step') in
                             {step['id'], *step.get('removed_steps', [])} for o in house['openings']):
        return
    fixed = {w['id']: w for w in _rooms_fixed_walls(house, step.get('level'))}
    incoming = []
    for index, read in enumerate(draft):
        source = source_walls.get(read.get('wall')) or fixed.get(read.get('wall'))
        if not source or source.get('exterior') or (step.get('level') and source['level'] != step['level']):
            continue
        candidate = _fit_read_opening(read, source, house['walls'])
        if candidate is None:
            if notes is not None:
                notes.append('An interior opening read has no fitting wall on the requested level.')
            continue
        candidate.pop('id', None)
        # Existing observations own their openings. A rooms read can supply
        # the kind when it disagrees with the tile about a door or passage.
        existing = [o for o in house['openings'] if o.get('state') != 'ghost'
                    and o.get('src', {}).get('step') != step['id']]
        if any(_same_wall_opening(candidate, o) for o in existing):
            continue
        tile = next((o for o in existing if o.get('src', {}).get('step', '').startswith('draft_tiles-')
                     and not o.get('src', {}).get('person')
                     and {o['kind'], candidate['kind']} == {'door', 'passage'}
                     and _same_wall_opening({**candidate, 'kind': o['kind']}, o)), None)
        if tile:
            candidate.update(at=tile['at'], width=tile['width'])
            candidate.pop('leaf_count', None)
            if 'leaf_count' in tile:
                candidate['leaf_count'] = tile['leaf_count']
        incoming.append(_piece(build, step, 'opening', index, state='settled', **candidate))
    house['openings'] = _merge_list(house['openings'], incoming, 'opening', house, build, step,
                                   tombstones=tombstones, retained_wall_parts=retained_wall_parts)


def _detail_source(read, step):
    image = read['images'][0]
    return {key: image[key] for key in ('sheet', 'page')} | {'step': step['id'], 'images': read['images']}


def _wall_span_on_trace(trace, wall, tolerance, length):
    a, b = wall['from'], wall['to']
    span = math.dist(a, b)
    if not length or not span or not _parallel_opening_walls(trace, wall):
        return None
    ux, uy = ((v - u) / span for u, v in zip(a, b))
    offsets = [(p[0] - a[0], p[1] - a[1]) for p in (trace['from'], trace['to'])]
    lo, hi = 0, 1
    for (start, end), low, high in (
        ([x * ux + y * uy for x, y in offsets], 0, span),
        ([x * uy - y * ux for x, y in offsets], -tolerance, tolerance),
    ):
        delta = end - start
        if abs(delta) < 1e-9:
            if not low <= start <= high:
                return None
            continue
        enter, leave = sorted(((low - start) / delta, (high - start) / delta))
        lo, hi = max(lo, enter), min(hi, leave)
    return (lo * length, hi * length) if hi > lo else None


def _wall_slice(wall, span, length):
    return {end: [a + (b - a) * station / length for a, b in zip(wall['from'], wall['to'])]
            for end, station in zip(('from', 'to'), span)}


def _uncovered_spans(trace, walls, tolerance, *, exterior_faces=False):
    """Return distances along a trace outside the parallel wall segments."""
    length = math.dist(trace['from'], trace['to'])
    spans = []
    for wall in walls:
        band = tolerance + (wall.get('thickness', .5) if exterior_faces and wall.get('exterior') else 0)
        span = _wall_span_on_trace(trace, wall, band, length)
        if span is not None:
            spans.append(span)
    rest, covered = [], 0
    for start, end in sorted(spans):
        if start > covered:
            rest.append((covered, start))
        covered = max(covered, end)
    if covered < length:
        rest.append((covered, length))
    return rest


def _merge_tile_graph(build, step, graph, house, notes):
    level = step['level']
    ceiling = next(l['ceiling'] for l in house['levels'] if l['id'] == level)
    original = {'walls': deepcopy(house['walls']), 'roof': house['roof']}
    settled = [w for w in house['walls'] if w['level'] == level and w.get('state') != 'ghost']
    perimeter = [w for w in settled if w.get('exterior') or w.get('role') == 'roof_bounded']
    draft_walls = [w for w in settled if w.get('src', {}).get('step') == 'draft' and w not in perimeter]
    flags = [f for f in house.get('flags', []) if f.get('source_step') != step['id']]
    incoming, remap, proposals = [], {}, []
    traces = {w['id']: w for w in graph['walls'] + graph['perimeter']}
    perimeter_hosts = {w['id'] for w in graph['perimeter']}
    tolerance = twin_details.LINE_TOLERANCE
    exterior_traces = perimeter_hosts.copy()

    def interval_parts(read, rest, length):
        if rest == [(0, length)] and not read.get('exterior'):
            yield read
            return
        for start, end in rest:
            if end - start >= 1 - 1e-9:
                yield {**read, **{key: [a + (b - a) * d / length for a, b in zip(read['from'], read['to'])]
                                  for key, d in (('from', start), ('to', end))}}

    def uncovered(read):
        length = math.dist(read['from'], read['to'])
        rest = _uncovered_spans(read, perimeter, tolerance,
                                exterior_faces=read['id'] in exterior_traces)
        if rest != [(0, length)]:
            perimeter_hosts.add(read['id'])
        yield from interval_parts(read, rest, length)

    def outside_draft(read):
        for part in uncovered(read):
            rest = _uncovered_spans(part, draft_walls, twin_joints.TILE_NUDGE)
            yield from interval_parts(part, rest, math.dist(part['from'], part['to']))

    for read in graph['walls']:
        parts = remap[read['id']] = []
        agree = next((w for w in draft_walls if any(
            max(math.dist(read['from'], w[a]), math.dist(read['to'], w[b])) < twin_joints.TILE_NUDGE
            for a, b in (('from', 'to'), ('to', 'from')))), None)
        if agree is not None:
            notes.append(f"Floor details on {level}: tile agrees with draft wall {agree['id']} within 0.5 ft.")
            parts.append(agree)
            continue
        # A fragment can overlay the draft even when its endpoints do not match.
        # Its uncovered reach is the only part that can add to the drawing.
        for index, part in enumerate(outside_draft(read)):
            old = next((w for w in settled if w not in perimeter and _matches(part, w, 'wall', house)), None)
            piece = {key: part[key] for key in ('id', 'from', 'to', 'level', 'exterior', 'confidence') if key in part}
            if index:
                piece['id'] = twin_details._stable_id('wall', level, house.get('id'), read['id'], *part['from'], *part['to'])
            piece.update(src=_detail_source(read, step), state='settled', height=(old or {}).get('height', ceiling),
                         thickness=read.get('thickness', (old or {}).get('thickness', .33)))
            incoming.append(piece)
            parts.append(piece)
    for read in graph['perimeter']:
        proposals.extend({**part, 'class': read.get('class', 'solid'), 'images': list(read['images'])}
                         for part in uncovered(read))
    proposals.sort(key=lambda w: -math.dist(w['from'], w['to']))
    for proposal in twin_details._joined_runs(proposals):
        line = (f"Review perimeter proposal on {level}: {proposal['from']} to {proposal['to']} ft "
                f"(sheet {proposal['images'][0]['page']}, tile {proposal['images'][0]['tile']}).")
        notes.append(line)
        flags.append({'level': level, 'at': [(a + b) / 2 for a, b in zip(proposal['from'], proposal['to'])],
                      'text': line, 'source_step': step['id']})
    if flags or 'flags' in house:
        house['flags'] = flags
    held_back = graph.get('held_back', 0)
    tentative = sum(_tentative_tile_wall(w) for w in incoming)
    if held_back or tentative:
        notes.append(f"Floor details on {level}: skipped {held_back} low-confidence wall/opening "
                     f"observations and left {tentative} walls unfixed for the rooms read.")
    interior = [w for w in house['walls'] if w['level'] == level
                and not w.get('exterior') and w.get('role') != 'roof_bounded']
    house['walls'] = [w for w in house['walls'] if w not in interior] + _merge_list(
        interior, incoming, 'wall', house, build, step)
    _reattach(house, original, [], notes=notes)

    openings = _tile_openings(step, graph['openings'], house, notes, traces, perimeter_hosts, remap)
    house['openings'] = _merge_list(house['openings'], openings, 'opening', house, build, step)


def _tile_openings(step, reads, house, notes, traces, perimeter_hosts, remap):
    level = step['level']
    walls = {w['id']: w for w in house['walls'] if w['level'] == level and w.get('state') != 'ghost'}
    openings = []
    for read in reads:
        host = read.get('wall')
        source = traces.get(host) or walls.get(host)
        preferred = {p['id'] for p in remap.get(host, [])} or {host}
        candidates = []
        for wall in walls.values():
            if (wall['id'] not in preferred and source is not None
                    and ((host not in perimeter_hosts and bool(wall.get('exterior')) != bool(source.get('exterior')))
                         or not _parallel_opening_walls(source, wall))):
                continue
            dist, at = _nearest(read['centre'], wall['from'], wall['to'])
            span = math.dist(wall['from'], wall['to'])
            half = read['width'] / 2
            if (dist <= .5 and span >= read['width'] and
                    half - .10 <= at <= span - half + .10):
                candidates.append((wall['id'] not in preferred, dist, wall['id'], max(half, min(span - half, at))))
        if not candidates:
            notes.append(f"Review {read['kind']} on {level} at {read['centre']} ft: no fitting wall carrier.")
            continue
        _, _, wall_id, at = min(candidates)
        piece = {key: read[key] for key in ('id', 'kind', 'width', 'sill', 'head', 'leaf_count', 'confidence')
                 if key in read}
        piece.update(wall=wall_id, at=at, src=_detail_source(read, step), state='settled')
        old = next((o for o in house['openings'] if o.get('wall') == wall_id and o['kind'] == piece['kind']
                    and abs(o['at'] - at) <= min(o['width'], piece['width']) / 2), None)
        measured_candidates = []
        for o in house['openings']:
            carrier = walls.get(o.get('wall'))
            if (not _facade_measured(o) or o['kind']!=piece['kind'] or not carrier
                    or carrier['level']!=level or not _parallel_opening_walls(carrier,walls[wall_id])):
                continue
            g = o.get('facade_drawn_geometry') or o.get('read_geometry') or _geometry(o,'opening',house)
            drawn_distance = math.dist(_centroid([g['from'],g['to']]),read['centre'])
            current = _geometry(o,'opening',house)
            current_distance = math.dist(_centroid([current['from'],current['to']]),read['centre'])
            if min(drawn_distance,current_distance) <= min(o['width'],piece['width'])/2+1e-6:
                measured_candidates.append((drawn_distance,current_distance,o['at'],o))
        if measured_candidates:
            old = min(measured_candidates,key=lambda p:p[:3])[-1]
        piece.setdefault('sill', old['sill'] if old else min(3, walls[wall_id]['height'] / 2)
                         if piece['kind'] == 'window' else 0)
        if old:
            piece.setdefault('head', old['head'])
        piece = twin_reads._draft_opening_size(piece, house, None, notes)
        piece.pop('head_defaulted', None)
        if twin_plan._opening_error(piece, walls, {}) is None:
            openings.append(piece)
        else:
            notes.append(f"Review {read['kind']} on {level} at {read['centre']} ft: the read size does not fit.")
    return openings


def _parallel_opening_walls(a, b):
    av = [a['to'][i] - a['from'][i] for i in (0, 1)]
    bv = [b['to'][i] - b['from'][i] for i in (0, 1)]
    return abs(sum(x * y for x, y in zip(av, bv))) >= _WALL_PARALLEL_COS * math.hypot(*av) * math.hypot(*bv)


def _dedupe_wall_openings(house, notes):
    """Repeat the observation check after joints have moved/split carriers."""
    walls = {wall['id']: wall for wall in house['walls']}
    kept = {}
    dropped = set()

    def priority(opening):
        src = opening.get('src', {})
        step = src.get('step', '')
        return (not src.get('person'), step != 'draft', step.startswith('draft_tiles-'))

    for opening in sorted(house['openings'], key=priority):
        wall = walls.get(opening.get('wall'))
        if wall is None or opening.get('state') == 'ghost':
            continue
        prior_openings = kept.setdefault(wall['level'], [])
        src = opening.get('src', {})
        if (src.get('step', '').startswith('draft') and not src.get('person')
                and any(_same_wall_opening(opening, prior)
                        or _same_tile_opening(opening, wall, prior, walls[prior['wall']], house)
                        for prior in prior_openings)):
            dropped.add(opening['id'])
            notes.append(f"Dropped overlapping {opening['kind']} {opening['id']} because another drawing observation covers it.")
        else:
            prior_openings.append(opening)
    if dropped:
        house['openings'] = [o for o in house['openings'] if o['id'] not in dropped]
    return dropped


def _same_tile_opening(tile, wall, prior, other, house):
    prior_step = prior.get('src', {}).get('step', '')
    if (not tile.get('src', {}).get('step', '').startswith('draft_tiles-')
            or (prior_step != 'draft' and not prior_step.startswith('draft_rooms'))):
        return False
    if tile['kind'] != prior['kind'] and {tile['kind'], prior['kind']} != {'door', 'passage'}:
        return False
    if wall is other:
        return _same_wall_opening({**tile, 'kind': prior['kind']}, prior)
    if not _opening_heights_overlap(tile, prior) or not _parallel_opening_walls(wall, other) or min(
            math.dist(wall[a], other[b]) for a in ('from', 'to') for b in ('from', 'to')) > _OPENING_ROUNDING_FT:
        return False
    # Use the tile observation before clipping moved its centre into the split.
    a, b = other['from'], other['to']
    length = math.dist(a, b)
    if length <= 1e-6:
        return False
    direction = [(y - x) / length for x, y in zip(a, b)]
    geometry = tile.get('read_geometry') or _geometry(tile, 'opening', house)
    lo, hi = sorted(sum((x - y) * d for x, y, d in zip(geometry[key], a, direction))
                    for key in ('from', 'to'))
    half = prior['width'] / 2
    overlap = min(hi, prior['at'] + half) - max(lo, prior['at'] - half)
    return overlap + 1e-6 >= min(hi - lo, prior['width']) / 4


def _printed_stair_rise(stair):
    count = stair.get('riser_count')
    if count is None and stair.get('risers_source') == 'drawn':
        count = stair.get('risers')
    height = stair.get('riser_height_in')
    if type(count) in (int, float) and count > 0 and float(count).is_integer() and height and height > 0:
        rise = count * (height / 12)
        if math.isfinite(rise):
            return int(count), rise
    return None


def _apply_stair_elevations(stairs, levels, drawn, notes):
    """Resolve printed flight dimensions after draft level IDs are remapped."""
    ordered = sorted(levels, key=lambda level: level['elevation'])
    by_id = {level['id']: level for level in ordered}
    incoming = {}
    for stair in stairs:
        printed = _printed_stair_rise(stair)
        start = by_id.get(stair.get('level'))
        if not printed or start is None:
            continue
        above = [l for l in ordered if l['elevation'] > start['elevation']]
        reach = stair.get('rise_to')
        if not stair.get('to_level') and reach is not None:
            matches = [l for l in above if abs(l['elevation'] - reach) <= .01]
            if len(matches) == 1:
                stair['to_level'] = matches[0]['id']
        if any(l['id'] == stair.get('to_level') for l in above):
            incoming.setdefault(stair['to_level'], []).append((start, printed[1]))
    for index, level in enumerate(ordered[1:], 1):
        lid = level['id']
        if lid not in incoming or (lid, 'elevation') in drawn or level.get('src', {}).get('person'):
            continue
        heights = [start['elevation'] + rise for start, rise in incoming[lid]]
        upper = ordered[index + 1]['elevation'] if index + 1 < len(ordered) else math.inf
        if (max(heights) - min(heights) <= .01
                and ordered[index - 1]['elevation'] < heights[0] < upper):
            level['elevation'] = heights[0]
        elif notes is not None:
            notes.append(f"Review printed stair rises to {lid}: they disagree with each other or the floor order.")


def _orient_read_stair(stair, up_end, arrival, notes, index):
    if (up_end not in ('from', 'to') or arrival is None or stair.get('src', {}).get('person')
            or len(stair.get('path') or ()) > 2):
        return
    opposite = 'to' if up_end == 'from' else 'from'
    arrow_distance = math.dist(arrival, stair[up_end])
    opposite_distance = math.dist(arrival, stair[opposite])
    radius = max(stair['width'], .25 * math.dist(stair['from'], stair['to']))
    if arrow_distance <= radius and 2 * arrow_distance < opposite_distance:
        top = up_end
    elif opposite_distance <= radius and 2 * opposite_distance < arrow_distance:
        top = opposite
        if notes is not None:
            notes.append(f"Review stair {stair.get('id', index)}: the upper landing and the lower UP arrow disagree.")
    else:
        top = None
        if notes is not None:
            notes.append(f"Review stair {stair.get('id', index)}: the landing does not clearly identify the top.")
    if top == 'from':
        stair['from'], stair['to'] = stair['to'], stair['from']


def _read_stairs(stairs, levels, framing=None, *, notes=None):
    by_id = {l['id']: l for l in levels}
    framing = framing or {}
    kept = []
    for index, stair in enumerate(stairs, 1):
        up_end = stair.pop('up_end', None)
        arrival = stair.pop('arrives_at', None)
        _orient_read_stair(stair, up_end, arrival, notes, index)
        printed_rise = _printed_stair_rise(stair)
        stair.pop('riser_count', None)
        stair.pop('riser_height_in', None)
        risers_source = stair.pop('risers_source', None)
        start = by_id.get(stair.get('level'))
        destination = by_id.get(stair.get('to_level'))
        reach = destination['elevation'] if destination is not None else stair.get('rise_to')
        if printed_rise and start is not None:
            count, rise = printed_rise
            printed_reach = start['elevation'] + rise
            if destination is None or abs(printed_reach - reach) <= .01:
                stair.update(rise_to=printed_reach if destination is None else reach, risers=count)
                kept.append(stair)
                continue
            if notes is not None:
                notes.append(f"Review stair {stair.get('id', index)}: printed rise disagrees with the destination elevation.")
        if start is not None and reach is not None and reach > start['elevation']:
            printed = stair.get('risers')
            computed = math.ceil((reach - start['elevation']) / _MAX_READ_RISER_FT)
            if (notes is not None and risers_source == 'drawn' and printed is not None
                    and abs(printed - computed) > 1):
                notes.append(f"Review stair {stair.get('id', index)}: printed {printed:g} risers, computed {computed}.")
            stair['rise_to'] = reach
            stair['risers'] = computed
        elif start is not None and (stair.get('risers') or 0) <= 0:
            rise = start['ceiling'] + framing.get(start['id'], _DEFAULT_FLOOR_FRAMING_FT)
            stair['risers'] = math.ceil(rise / _MAX_READ_RISER_FT)
        if (stair.get('risers') or 0) > 0:
            kept.append(stair)
        elif notes is not None:
            notes.append(f"Review stair {stair.get('id', index)}: unknown starting level and no positive riser count.")
    return kept


def _drawn_heights(fragment):
    return {(h['level'], h['field']): h['value'] for h in fragment.get('checks', {}).get('heights', [])
            if h['source'] in _DRAWN_HEIGHT_SOURCES and (h['field'] != 'framing' or h['value'] > 0)}


def _drawn_entry_inches(building):
    """Legacy entry scale for photos that did not identify a plan opening."""
    lowest = min(building['levels'], key=lambda level: level['elevation'], default=None)
    if lowest is None:
        return None
    exterior = {wall['id'] for wall in building.get('walls', [])
                if wall['level'] == lowest['id'] and wall.get('exterior')}
    tallest = max((_entry_span_inches(door) for door in building.get('openings', [])
                   if door['kind'] == 'door' and door.get('wall') in exterior
                   and not door.get('head_defaulted')), default=0)
    return tallest if 80 <= tallest <= 108 else None


def _entry_span_inches(opening):
    # A retry must use the same assumed scale even after a head or sill moves.
    return opening.get('height_read_original_inches', (opening['head'] - opening.get('sill', 0)) * 12)


def _height_openings(building):
    ground = min(building['levels'], key=lambda level: level['elevation'], default={}).get('id')
    lookup = {}
    geometry = twin_porch_photos.contexts(building, opening_lookup=lookup)
    kinds = {kind for group in twin_reads.HEIGHT_REFERENCE_OPENINGS.values() for kind in group}
    rows = [{key: o[key] for key in ('id', 'side', 'kind', 'width_in')} for o in geometry['openings']
            if o['storey'] == ground and o['kind'] in kinds]
    return rows, {o['id']: lookup[o['id']] for o in rows}


def _opening_photo_inches(ref, width):
    corners = ref.get('corners')
    if ref.get('square_on') is not True or not corners:
        return None
    tl, tr, br, bl = corners
    span = ref['bottom'] - ref['top']
    if (abs((tl[1] + tr[1]) / 2 - ref['top']) > .05 * span
            or abs((bl[1] + br[1]) / 2 - ref['bottom']) > .05 * span):
        return None
    sides = (math.dist(tl, bl), math.dist(tr, br))
    widths = (math.dist(tl, tr), math.dist(bl, br))
    # Allow more marking error across the narrower horizontal edges.
    if (abs(sides[0] - sides[1]) > .04 * (sum(sides) / 2)
            or abs(widths[0] - widths[1]) > .06 * (sum(widths) / 2)):
        return None
    implied = width * sum(sides) / sum(widths)
    standards = (80, 84, 96) if ref['kind'] == 'entry' else (84, 96)
    # Foreshortening inflates the apparent height. Allow less undershoot.
    return min((n for n in standards if .97 * n <= implied <= 1.06 * n),
               key=lambda n: abs(n - implied), default=None)


def _measured_openings(photos, openings):
    sizes, accepted = {}, {}
    for photo in photos:
        ref = photo['reference']
        oid = ref.get('opening')
        opening = openings.get(oid)
        if not opening or opening['kind'] not in twin_reads.HEIGHT_REFERENCE_OPENINGS.get(ref['kind'], ()):
            continue
        inches = _opening_photo_inches(ref, opening['width'] * 12)
        if inches is not None:
            sizes[oid] = min(inches, sizes.get(oid, inches))
            accepted[photo['photo']] = oid
    return sizes, {index: sizes[oid] for index, oid in accepted.items()}


def _printed_opening(opening):
    return opening.get('size_source') in ('tag', 'callout')


def _printed_door_height(opening):
    return _printed_opening(opening) and not opening.get('head_defaulted')


def _photo_reference_scale(ref, entry_inches, opening, measured_inches):
    kind = ref['kind']
    if kind == 'printed':
        return ref['inches'], 'read', 1
    if kind == 'entry' and opening and _printed_door_height(opening):
        return _entry_span_inches(opening), 'drawn', 1
    if measured_inches is not None:
        return measured_inches, 'measured', 2
    if kind == 'entry':
        if opening:
            span = _entry_span_inches(opening)
            entry_inches = span if not opening.get('head_defaulted') and 80 <= span <= 108 else None
        return entry_inches or twin_reads.HEIGHT_REFERENCE_INCHES[kind], 'assumed', 4
    if kind == 'siding':
        return ref['inches'], 'read', 3
    return twin_reads.HEIGHT_REFERENCE_INCHES[kind], 'default', 3


def _measure_photo_heights(photos, *, entry_inches=None, openings=None, measured_inches=None):
    measurements, rejected = {}, {}
    openings = openings or {}
    measured_inches = measured_inches or {}
    for photo in photos:
        ref = photo['reference']
        kind = ref['kind']
        inches, source, rank = _photo_reference_scale(
            ref, entry_inches, openings.get(ref.get('opening')), measured_inches.get(photo['photo']))
        base, span = ref['bottom'], ref['bottom'] - ref['top']
        size = inches / 12
        for lid, rows in photo['levels'].items():
            if 'floor' not in rows or 'plate' not in rows:
                continue
            ceiling = size * (rows['floor'] - rows['plate']) / span
            measure = dict(photo=photo['photo'], reference=kind, reference_inches=inches,
                           reference_source=source, rank=rank, used=False, ceiling=ceiling)
            if not _MIN_PHOTO_CEILING_FT <= ceiling <= _MAX_PHOTO_CEILING_FT:
                measure['reason'] = f'Ceiling outside {_MIN_PHOTO_CEILING_FT} to {_MAX_PHOTO_CEILING_FT} ft.'
                rejected.setdefault(lid, []).append(measure)
                continue
            measurements.setdefault(lid, []).append(dict(measure, floor=size * (base - rows['floor']) / span,
                                                         plate=size * (base - rows['plate']) / span))
    return measurements, rejected


def _snap_photo_ceiling(height):
    standard = min((8, 9, 10, 12), key=lambda size: abs(size - height))
    return standard if abs(standard - height) <= .6 + 1e-9 else round(height * 4) / 4


def _ceiling_door_head(ceiling):
    return 8 if ceiling >= 10 else 7 if ceiling >= 9 else 80 / 12


def _move_photo_opening_heads(building, original, openings, sizes, photos_by_read):
    levels = {l['id']: l for l in building['levels']}
    walls = {w['id']: w['level'] for w in building.get('walls', [])}
    measured = {id(openings[oid]): inches / 12 for oid, inches in sizes.items()}
    garage_labels = {}
    for batch in photos_by_read:
        for photo in batch:
            ref = photo['reference']
            opening = openings.get(ref.get('opening'))
            if opening and opening['kind'] == 'garage' and ref['kind'] in ('garage_7', 'garage_8'):
                garage_labels.setdefault(id(opening), set()).add(twin_reads.HEIGHT_REFERENCE_INCHES[ref['kind']] / 12)
    for opening in building.get('openings', []):
        lid = walls.get(opening.get('wall'))
        window = opening['kind'] == 'window'
        if (lid not in original or 'gable' in opening
                or opening.get('size_source') == 'photo'
                or (not window and _printed_door_height(opening))
                or opening.get('src', {}).get('person')):
            continue
        sill = opening.get('sill', 0)
        if id(opening) in measured:
            head = measured[id(opening)]
        elif labels := garage_labels.get(id(opening)):
            if len(labels) != 1:
                continue
            head, = labels
        else:
            old_default = _ceiling_door_head(original[lid][1])
            head = _ceiling_door_head(levels[lid]['ceiling'])
            if old_default == head or abs(opening['head'] - old_default) > .01:
                continue
            if (_printed_opening(opening) if window else sill > 0):
                sill += head - opening['head']
        if 0 <= sill < head and (head, sill) != (opening['head'], opening.get('sill', 0)):
            opening.setdefault('height_read_original_inches', _entry_span_inches(opening))
            opening.update(head=head, sill=sill)


def _height_read_openings(building, photos):
    return _height_openings(building)[1] if any('opening' in p['reference'] for p in photos) else {}


def _measure_height_read(building, photos, openings):
    entry_inches = _drawn_entry_inches(building) if any(p['reference']['kind'] == 'entry' for p in photos) else None
    sizes, measured_inches = _measured_openings(photos, openings)
    measured, rejected = _measure_photo_heights(photos, entry_inches=entry_inches,
                                                openings=openings, measured_inches=measured_inches)
    return sizes, measured, rejected


def _height_summary(measured):
    summary = {}
    for lid, rows in measured.items():
        rank = min(row['rank'] for row in rows)
        summary[lid] = (rank, median(row['ceiling'] for row in rows if row['rank'] == rank))
    return summary


def _height_reads_agree(building, replies, lowest):
    summaries = []
    for reply in replies:
        photos = reply.get('fragment', {}).get('photos', [])
        _, measured, _ = _measure_height_read(building, photos, _height_read_openings(building, photos))
        summaries.append(_height_summary(measured))
    first, second = summaries
    return (lowest in first and first.keys() == second.keys()
            and all(abs(value - second[lid][1]) <= _HEIGHT_AGREEMENT_FT for lid, (_, value) in first.items()))


def _height_read_group(votes):
    """Pick the largest group at the best rank, breaking ties by spread."""
    rank = min(rank for _, rank, _ in votes)
    values = sorted((value, index) for index, quality, value in votes if quality == rank)
    if len(values) == 1:
        value, index = values[0]
        return rank, {index: value}
    best, spread = [], math.inf
    for start, (low, _) in enumerate(values):
        for end in range(start + 1, len(values)):
            width = values[end][0] - low
            if width > _HEIGHT_AGREEMENT_FT:
                break
            size = end - start + 1
            if size > len(best) or (size == len(best) and width < spread - 1e-9):
                best, spread = values[start:end + 1], width
    return rank, {index: value for value, index in best}


def _photo_level_elevation(levels, i, original, drawn, chosen_levels, *, use_drawn=True):
    level = levels[i]
    lid = level['id']
    new_elevation = drawn.get((lid, 'elevation')) if use_drawn else None
    if i and new_elevation is None:
        below = levels[i - 1]
        bottom, ceiling = original[below['id']]
        framing = drawn.get((lid, 'framing'), _DEFAULT_FLOOR_FRAMING_FT)
        if lid in chosen_levels or below['id'] in chosen_levels or (below['elevation'], below['ceiling']) != (bottom, ceiling):
            new_elevation = round(below['elevation'] + below['ceiling'] + framing, 2)
    if new_elevation is not None:
        level['elevation'] = new_elevation


def _photo_height_dependents(building, original):
    by_id = {l['id']: l for l in building['levels']}
    for wall in building.get('walls', []):
        lid = wall['level']
        if lid in original and abs(wall['height'] - original[lid][1]) <= .01 and not wall.get('src', {}).get('person'):
            wall['height'] = by_id[lid]['ceiling']
    for stair in building.get('stairs', []):
        if stair.get('to_level') or stair['level'] not in original or stair.get('src', {}).get('person'):
            continue
        for lid, (old_elevation, _) in original.items():
            if old_elevation > original[stair['level']][0] and abs(stair['rise_to'] - old_elevation) <= .01:
                stair['rise_to'] = by_id[lid]['elevation']
                break


def _apply_photo_heights(fragment, photo_read):
    photo_reads = [photo_read] if isinstance(photo_read, dict) else photo_read
    photos_by_read = [reply.get('photos', []) for reply in photo_reads]
    building = fragment['building']
    openings = _height_read_openings(building, (photo for batch in photos_by_read for photo in batch))
    measured, rejected, votes, opening_sizes = {}, {}, {}, {}
    multiple = len(photo_reads) > 1
    for index, batch in enumerate(photos_by_read):
        sizes, rows, outliers = _measure_height_read(building, batch, openings)
        for oid, size in sizes.items():
            opening_sizes.setdefault(oid, []).append(size)
        for lid, (rank, value) in _height_summary(rows).items():
            votes.setdefault(lid, []).append((index, rank, value))
        for source, target in ((rows, measured), (outliers, rejected)):
            for lid, marks in source.items():
                if multiple:
                    for mark in marks:
                        mark['read'] = index
                target.setdefault(lid, []).extend(marks)

    sizes = {oid: min(values, key=lambda size: (-values.count(size), size)) for oid, values in opening_sizes.items()}
    choices = {lid: _height_read_group(level_votes) for lid, level_votes in votes.items()}
    chosen_levels = {lid for lid, (_, group) in choices.items() if group}
    levels = sorted(building['levels'], key=lambda level: level['elevation'])
    original = {l['id']: (l['elevation'], l['ceiling']) for l in levels}
    if not measured and not rejected:
        if openings:
            _move_photo_opening_heads(building, original, openings, sizes, photos_by_read)
        return
    drawn = _drawn_heights(fragment)
    evidence = fragment.setdefault('checks', {}).setdefault('heights', [])
    evidence[:] = [h for h in evidence if not (h.get('scale_ref') == 'pixel rows'
                   and h['source'] == 'photo' and (h['level'] in measured or h['level'] in rejected))]
    for i, level in enumerate(levels):
        lid = level['id']
        rows = measured.get(lid, [])
        best_rank, group = choices.get(lid, (None, {}))
        # Apply drawn elevations whenever any photo read measured a storey.
        _photo_level_elevation(levels, i, original, drawn, chosen_levels, use_drawn=bool(measured))

        raw = snapped = None
        notes = []
        if rows:
            printed = drawn.get((lid, 'ceiling'))
            plate = drawn.get((lid, 'plate'))
            if printed is None and plate is not None and plate > level['elevation']:
                printed = round(plate - level['elevation'], 2)
            name = level.get('name') or lid
            if group:
                raw = median(group.values())
                snapped = _snap_photo_ceiling(raw)
                for row in rows:
                    row['used'] = printed is None and row['rank'] == best_rank and row.get('read', 0) in group
            if printed is not None:
                level['ceiling'] = printed
            elif group:
                level['ceiling'] = snapped
                if multiple and len(votes[lid]) == 1:
                    notes.append(f'Only one photo read could measure the height of {name}; check it.')
                if best_rank == 4:
                    notes.append(f'Storey height for {name} is assumed from an entry door and should be checked.')
            else:
                notes.append(f'Photo reads disagree on the height of {name}; check it.')
        if rows or lid in rejected:
            evidence.append(dict(level=lid, field='ceiling', source='photo', scale_ref='pixel rows',
                                 raw=raw, snap=snapped, value=level['ceiling'], measurements=rows,
                                 rejected=rejected.get(lid, [])))
            if notes:
                evidence[-1]['note'] = ' '.join(notes)

    lowest_group = choices.get(levels[0]['id'], (None, {}))[1] if levels else {}
    label_reads = [photos_by_read[index] for index in lowest_group] if lowest_group else photos_by_read
    _move_photo_opening_heads(building, original, openings, sizes, label_reads)
    _photo_height_dependents(building, original)


# Stair ends read from drawings can be off by about half a foot. Allow 8 in
# of headroom uncertainty from the resulting shift along the stair pitch.
_STAIR_HEADROOM_READ_TOLERANCE_FT = 8 / 12
_STAIR_HEADROOM_FLAG = 'I turned this stair round so there is headroom under it. Check it.'


def _reverse_flight(stair):
    stair['from'], stair['to'] = stair['to'], stair['from']


def _read_flight_direction(stair):
    if stair.get('direction_read', {}).get('top') == stair['from']:
        _reverse_flight(stair)


def _check_stair_headroom(house, notes):
    levels = {l['id']: l['elevation'] for l in house['levels'] if l.get('state') != 'ghost'}
    stairs = sorted((s for s in house['stairs'] if s.get('state') not in ('ghost', 'proposal')
                     and len(s.get('path') or ()) <= 2 and s['level'] in levels
                     and s['rise_to'] > levels[s['level']]), key=lambda s: (levels[s['level']], s['id']))
    editable = {s['id'] for s in stairs if not s.get('src', {}).get('person')}
    # Start from the read directions every time, so detail order and rereads
    # of either flight give the same choice and the same flag.
    for stair in house['stairs']:
        repair_style = stair.pop('headroom_repair_style', None)
        if repair_style and not stair.get('src', {}).get('person') and stair.get('style') == repair_style:
            stair.pop('style')
        if stair['id'] in editable:
            _read_flight_direction(stair)
    tops = {s['id']: s['to'] for s in stairs}
    pairs = [(a, b, overlap) for a in stairs for b in stairs
             if levels[a['level']] < levels[b['level']]
             and (a.get('to_level') == b['level'] or (not a.get('to_level')
                  and abs(a['rise_to'] - levels[b['level']]) <= .01))
             and (overlap := twin_stairs.stacked_overlap(a, b))]

    read_minimum = twin_stairs.HEADROOM_FT - _STAIR_HEADROOM_READ_TOLERANCE_FT

    def headroom(pair):
        a, b, overlap = pair
        return twin_stairs.stacked_headroom(a, b, levels[a['level']], levels[b['level']], overlap)

    def clear(pair):
        return headroom(pair) >= read_minimum - 1e-9

    def resistance(stair):
        read = stair.get('direction_read', {})
        score = read.get('top_score', 0) - read.get('bottom_score', 0)
        return score if stair['to'] == tops[stair['id']] else -score

    def confident(stair):
        read = stair.get('direction_read', {})
        side = 'top_score' if stair['to'] == tops[stair['id']] else 'bottom_score'
        return resistance(stair) > 0 and read.get(side, 0) >= .6

    for pair in pairs:
        if clear(pair):
            continue
        lower, upper, _ = pair
        both_uncertain = not (confident(lower) or confident(upper))
        for stair in sorted((upper, lower), key=resistance):
            other = lower if stair is upper else upper
            if stair['id'] not in editable or (confident(stair) and resistance(other) < resistance(stair)):
                continue
            # A drawing read has no style. Give the overhead flight a soffit
            # when repairing the stack, since the renderer's default fills
            # the flight down to its foot elevation.
            close_upper = upper['id'] in editable and 'style' not in upper
            already_clear = [p for p in pairs if any(s is stair or (close_upper and s is upper)
                                                    for s in p[:2]) and clear(p)]
            if close_upper:
                upper['style'] = 'closed'
            _reverse_flight(stair)
            near_clear = (stair is upper and both_uncertain
                          and headroom(pair) >= read_minimum - 8 / 12 - 1e-9)
            if (clear(pair) or near_clear) and all(map(clear, already_clear)):
                if close_upper:
                    upper['headroom_repair_style'] = upper['style']
                break
            _reverse_flight(stair)
            if close_upper:
                upper.pop('style')
    reviewed = set()
    for pair in pairs:
        measured = headroom(pair)
        if measured < twin_stairs.HEADROOM_FT - 1e-9:
            lower, upper, _ = pair
            reviewed.add(upper['id'])
            notes.append(f"Review stairs {lower['id']} and {upper['id']}: measured headroom is "
                         f"{measured:.2f} ft, below 6 ft 8 in.")

    # Keep the landing check for clear, unchanged stacks. A headroom repair
    # or an unresolved collision already carries its own review message.
    for upper in stairs:
        if upper['id'] in reviewed or upper['to'] != tops[upper['id']]:
            continue
        aligned = [a for a, b, _ in pairs if b is upper and a['to'] == tops[a['id']]
                   and (_near_geometry(_geometry(a, 'stair', house), _geometry(b, 'stair', house))
                        or _near_geometry(_geometry(b, 'stair', house), _geometry(a, 'stair', house)))]
        if aligned and all(math.dist(s['to'], upper['from']) > _WALL_TOLERANCE for s in aligned):
            notes.append(f"Review stair {upper['id']}: the upper flight starts away from the lower flight's landing.")

    flags = [f for f in house.get('flags', []) if f.get('text') != _STAIR_HEADROOM_FLAG]
    for stair in stairs:
        sid = stair['id']
        if stair['to'] != tops[sid]:
            stair.setdefault('direction_read', {'top': tops[sid]})
            flags.append({'level': stair['level'], 'at': _centroid([stair['from'], stair['to']]),
                          'piece': sid, 'text': _STAIR_HEADROOM_FLAG})
    if flags or 'flags' in house:
        house['flags'] = flags


def _dedupe_draft_openings(house, notes=None):
    """Retire cross-level copies of one physical opening, keeping stacked windows."""
    levels = sorted(house['levels'], key=lambda l: l['elevation'])
    if not levels:
        return
    floors = {l['id']: l['elevation'] for l in levels}
    walls = {w['id']: w for w in house['walls']}
    sections = {s['id']: s for s in house['roof']['sections']}
    rows = []
    for piece in house['openings']:
        wall, section = walls.get(piece.get('wall')), sections.get(piece.get('section'))
        if wall is not None:
            level = wall.get('level')
            if level not in floors or math.dist(wall['from'], wall['to']) <= 1e-6:
                continue
            base = floors[level]
        elif section is not None and 'gable' in piece:
            base = section['plate']
            level = section.get('level') or max((l for l in levels if l['elevation'] <= base),
                key=lambda l: l['elevation'], default=levels[0])['id']
        else:
            continue
        geometry = _geometry(piece, 'opening', house)
        if 'from' not in geometry or 'to' not in geometry:
            continue
        point = [(geometry['from'][i]+geometry['to'][i])/2 for i in (0, 1)]
        if wall is None:
            point = frame_point(section, point)
        sill = base+piece['sill']
        storey = max((l for l in levels if l['elevation'] <= sill+1e-6),
                     key=lambda l: l['elevation'], default=levels[0])['id']
        kind = 'door' if piece['kind'] in ('door', 'slider', 'bifold', 'passage', 'opening') else piece['kind']
        rows.append(dict(piece=piece, point=point, level=level, storey=storey, sill=sill, kind=kind, wall=wall,
                         valid=wall is None or level == storey))
    kept, dropped = [], set()
    for row in sorted(rows, key=lambda r: (r['piece'].get('state') == 'ghost', not r['valid'],
                                           not r['piece'].get('src', {}).get('person'), r['wall'] is None,
                                           r['piece']['id'])):
        duplicate = next((r for r in kept if r['valid'] and r['piece'].get('state') != 'ghost'
            and (r['level'] != row['level'] or (r['wall'] is None) != (row['wall'] is None))
            and r['storey'] == row['storey'] and r['kind'] == row['kind']
            and abs(r['sill']-row['sill']) <= .5+1e-6 and math.dist(r['point'], row['point']) <= .5+1e-6), None)
        if duplicate and not row['piece'].get('src', {}).get('person'):
            dropped.add(row['piece']['id'])
            if notes is not None:
                notes.append(f"An opening read on two levels was kept once on {duplicate['storey']}, whose elevation range holds its sill.")
        else:
            kept.append(row)
    house['openings'] = [o for o in house['openings'] if o['id'] not in dropped]


def _resolve_drawn_dormers(sections, existing=()):
    """Convert read parent ids to roof rects, using the drawn junction dimensions."""
    parents = {s.get('drawn_gable', s['id']): s for s in existing if not s.get('dormer_of')}
    parents.update({s['id']: s for s in sections if not s.get('dormer_of')})
    for section in sections:
        target = section.get('dormer_of')
        span, centre = section.pop('span', None), section.pop('centre', None)
        if not isinstance(target, str):
            continue
        section.pop('dormer_of')
        parent = parents.get(target)
        if (not parent or section['kind'] != 'gable' or parent.get('ridge') not in ('x', 'y')
                or parent['ridge'] == section['ridge']):
            continue
        section['dormer_of'] = list(parent['rect'])
        axis = 'xy'.index(parent['ridge'])
        rect = list(section['rect'])
        width = span if span is not None else rect[axis + 2] - rect[axis]
        station = centre if centre is not None else (rect[axis] + rect[axis + 2]) / 2
        if parent['rect'][axis] <= station <= parent['rect'][axis + 2]:
            rect[axis], rect[axis + 2] = station - width / 2, station + width / 2
            section['rect'] = rect


def _merge_draft(build, step, fragment, house, *, tombstones=None, notes=None, partial=False, materials=None,
                 match_original_walls=False, matched_wall_tombstones=None):
    """The read already uses building feet. Merge identities before references."""
    draft = deepcopy(fragment.get('building', {}) if step['kind'] == 'draft' else fragment)
    # Keep scale-selection metadata in the cached fragment, outside house pieces.
    facade_active = any(_facade_measured(o) for o in house.get('openings', []))
    for opening in draft.get('openings', []):
        if facade_active and _printed_opening(opening):
            opening['facade_printed_size'] = True
        if step['kind'] == 'draft' and opening.get('kind') == 'garage' and opening.get('size_source') == 'tag':
            # The rooms step can adjust a garage width later. Keep the fact
            # that this width came from the drawing after discarding the tag.
            opening['printed_width'] = True
        for field in ('head_defaulted', 'size_source', 'size_tag', 'height', 'height_read_original_inches'):
            opening.pop(field, None)
    if step['kind'] == 'draft_rooms':
        draft = {**_scope_rooms(draft, step.get('level'), notes), 'openings': draft.get('openings', [])}
    framing = {}
    if step['kind'] == 'draft':
        levels, remap = _draft_levels(fragment, _draft_pages(build), partial=partial)
        drawn = {(remap.get(lid, lid), field): val for (lid, field), val in _drawn_heights(fragment).items()}
        framing = {lower['id']: drawn[(upper['id'], 'framing')] for lower, upper in zip(levels, levels[1:])
                   if (upper['id'], 'framing') in drawn}
        draft['levels'] = levels
        for level in levels:
            level.update(state='settled', src={'sheet': '', 'page': 1, 'step': step['id']})
            old = next((l for l in house['levels'] if l['id'] == level['id']), None)
            if old and old.get('src', {}).get('person'):
                level.update(deepcopy(old))
        if not levels:
            return
        authored_levels = {p.get('level') for key in ('walls', 'rooms', 'stairs', 'fixtures', 'lights', 'anchors')
                           for p in house.get(key, []) if p.get('src', {}).get('person')}
        authored_hosts = {o.get('wall') for o in house['openings'] if o.get('src', {}).get('person')}
        authored_levels.update(w['level'] for w in house['walls'] if w['id'] in authored_hosts)
        retained = []
        for old in house['levels']:
            if old['id'] in remap.values():
                continue
            if partial or old.get('src', {}).get('person'):
                retained.append(old)
            elif old['id'] in authored_levels:
                retained.append({**old, 'state': 'ghost',
                    'why': 'This floor was not returned by the drawings read; your changes were kept.'})
                if notes is not None:
                    notes.append(f"Kept your changes on {old.get('name') or old['id']}; the floor is a ghost because it was not returned by the drawings read.")
        house['levels'] = levels + retained
        for key in ('walls', 'rooms', 'stairs', 'fixtures'):
            for piece in draft.get(key, []):
                piece['level'] = remap.get(piece.get('level'), piece.get('level'))
                if key == 'stairs' and 'to_level' in piece:
                    piece['to_level'] = remap.get(piece['to_level'], piece['to_level'])
        for porch in twin_plan.porches(draft):
            if 'level' in porch:
                porch['level'] = remap.get(porch['level'], porch['level'])
        for section in draft.get('roof', {}).get('sections', []):
            if 'level' in section:
                section['level'] = remap.get(section['level'], section['level'])
        _apply_stair_elevations(draft.get('stairs', []), levels, drawn, notes)
        if notes is not None and not partial:
            for height in fragment.get('checks', {}).get('heights', []):
                evidence = {**height, 'level': remap.get(height['level'], height['level'])}
                if height.get('note'):
                    notes.append(height['note'])
                notes.append('Height evidence: ' + json.dumps(evidence, ensure_ascii=False, allow_nan=False))

    def pieces(key, kind, values=None):
        result = []
        for i, p in enumerate(draft.get(key, []) if values is None else values):
            piece = _piece(build, step, kind, i, **{'state': 'settled', **{k: v for k, v in p.items() if k != 'id'}})
            if kind == 'opening' and p.get('id', '').startswith('facade-window:'):
                piece['id'] = p['id']
            result.append(piece)
        return result

    # A roof-only historical answer can retire this step's old walls below.
    # Their lines still locate its attachment; they never re-enter the house.
    migration_walls = (deepcopy(house['walls']) if not draft.get('walls') and any(
        e.get('kind') in ('awning', 'shed_continuation')
        for e in draft.get('roof', {}).get('extensions', [])) else None)
    walls = pieces('walls', 'wall')
    source_walls = {w['id']: w for w in draft.get('walls', []) if 'id' in w}
    old_ids = [w.get('id') for w in draft.get('walls', [])]
    # Perimeter and person carriers stay fixed. Read openings on a draft
    # interior run can follow a confirmed rooms carrier.
    fixed = []
    retained_wall_parts = None
    if step['kind'] == 'draft_rooms':
        inferred = _tile_room_partitions(draft.get('rooms', []), walls, house)
        walls += pieces('', 'wall', inferred)
        if notes is not None:
            notes.extend(f"Recovered wall on {wall['level']} along a shared room edge "
                         f"from {wall['from']} to {wall['to']} ft." for wall in inferred)
        host_ids = {o.get('wall') for o in house['openings'] if o.get('state') != 'ghost'}
        hand_hosts = {o.get('wall') for o in house['openings'] if o.get('src', {}).get('person')}
        fixed = _rooms_fixed_walls(house, step.get('level'))
        trim_hosts = [w for w in fixed if (w['id'] in host_ids and
                      (not _draft_interior(w) or w['id'] in hand_hosts or w.get('src', {}).get('person')))
                      or w.get('src', {}).get('step', '').startswith('draft_tiles-')]
        if tombstones is None:
            tombstones = twin_store.tombstones()
        if stones := _wall_part_deletions(house, tombstones):
            walls, retained_wall_parts = _cut_deleted_wall_parts(
                walls, house['walls'], stones, matched_tombstones=matched_wall_tombstones)
        if match_original_walls:
            # A checked opening carrier may be beyond the ordinary one-foot
            # rooms merge tolerance. Replay its identical read on the fixed
            # carrier so the old wall and its opening cannot be added again.
            carriers = [w for w in trim_hosts if not w.get('exterior')]
            walls = [_rooms_checked_trace(w, carriers) for w in walls]
            source_walls = {key: _rooms_checked_trace(w, carriers) for key, w in source_walls.items()}
        proposals = [w for w in walls if w.get('exterior') or w.get('role') == 'roof_bounded']
        walls = proposals + _rooms_wall_remainders([w for w in walls if w not in proposals], trim_hosts)
        # Other levels and ghost exterior geometry cannot participate in identity
        # matching or retirement; only this level's live carriers are anchors.
        fixed += [w for w in house['walls'] if (step.get('level') is not None
                  and w.get('level') != step['level']) or (w.get('exterior') and w.get('state') == 'ghost')]
    fixed_ids = {w['id'] for w in fixed}
    existing = [w for w in house['walls'] if w['id'] not in fixed_ids]
    house['walls'] = fixed + _merge_list(existing, walls, 'wall', house, build, step,
                                        tombstones=tombstones, wall_anchors=fixed,
                                        match_original_walls=match_original_walls,
                                        retained_wall_parts=retained_wall_parts,
                                        matched_tombstones=matched_wall_tombstones)
    if step['kind'] == 'draft_rooms':
        tentative_ids = {w['id'] for w in existing if _tentative_tile_wall(w)}
        if tentative_ids:
            openings = [o for o in house['openings'] if o.get('wall') in tentative_ids]
            _reattach({**house, 'openings': openings}, {'walls': existing, 'roof': house['roof']}, [],
                      notes=notes, clip_openings=True)
        flags = [f for f in house.get('flags', []) if f.get('source_step') != step['id']
                 or not f.get('text', '').startswith('Review tentative wall')]
        for wall in house['walls']:
            if (wall.get('state') == 'ghost' or not _tentative_tile_wall(wall)
                    or step.get('level') not in (None, wall['level'])):
                continue
            line = f"Review tentative wall on {wall['level']}: no matching rooms partition."
            flags.append({'level': wall['level'], 'at': _centroid([wall['from'], wall['to']]),
                          'text': line, 'piece': wall['id'], 'source_step': step['id']})
            if notes is not None:
                notes.append(line)
        house['flags'] = flags
    if step['kind'] == 'draft':
        wall_ids = dict(zip(old_ids, (w['id'] for w in walls)))
        incoming_ids = set(wall_ids.values())
        retired = set()
        for carrier in house['walls']:
            if carrier['id'] in incoming_ids or carrier.get('src', {}).get('person'):
                continue
            source_step = carrier.get('src', {}).get('step', '')
            if source_step != 'draft' and not source_step.startswith(('walls:', 'outline:')):
                continue
            vector = [carrier['to'][i] - carrier['from'][i] for i in (0, 1)]
            carrier_length = math.hypot(*vector)
            def parallel(wall):
                direction = [wall['to'][i] - wall['from'][i] for i in (0, 1)]
                return carrier_length > 0 and abs(sum(a * b for a, b in zip(vector, direction))) >= (
                    _WALL_PARALLEL_COS * carrier_length * math.hypot(*direction))
            openings = [o for o in house['openings'] if o.get('wall') == carrier['id']
                        and o.get('src', {}).get('person')]
            if not openings:
                continue
            replacements = []
            for opening in openings:
                geometry = _geometry(opening, 'opening', house)
                center = [(geometry['from'][i] + geometry['to'][i]) / 2 for i in (0, 1)]
                hit = min(((*_nearest(center, w['from'], w['to']), w) for w in house['walls']
                           if w['id'] in incoming_ids and w['level'] == carrier['level']
                           and parallel(w)
                           and math.dist(w['from'], w['to']) >= opening['width']),
                          key=lambda h: h[0], default=None)
                if hit is None or hit[0] > 2:
                    break
                _, at, wall = hit
                length = math.dist(wall['from'], wall['to'])
                replacements.append((opening, wall['id'], max(opening['width'] / 2,
                    min(length - opening['width'] / 2, at))))
            if len(replacements) == len(openings):
                for opening, wall_id, at in replacements:
                    opening.update(wall=wall_id, at=at)
                retired.add(carrier['id'])
            elif notes is not None:
                line = 'Kept an earlier wall because your opening has no replacement wall within 2 ft.'
                if line not in notes:
                    notes.append(line)
        house['walls'] = [w for w in house['walls'] if w['id'] not in retired]
    rooms = pieces('rooms', 'room')
    other_rooms = [r for r in house['rooms'] if step['kind'] == 'draft_rooms'
                   and step.get('level') is not None and r.get('level') != step['level']]
    house['rooms'] = other_rooms + _merge_list([r for r in house['rooms'] if r not in other_rooms],
        rooms, 'room', house, build, step, tombstones=tombstones)
    # Virtual edges index the raw read polygon, which settling can reshape.
    for room in house['rooms']:
        room.pop('virtual', None)
    if step['kind'] != 'draft':
        _rooms_read_openings(draft['openings'], source_walls, house, build, step, tombstones, notes,
                             retained_wall_parts)
        return
    # Cached pre-migration answers must enter the roof identity/tombstone path,
    # using the walls just merged above and any settled parent omitted by the read.
    roof = draft.get('roof', {})
    legacy_extensions = any(e.get('kind') in ('awning', 'shed_continuation')
                            for e in roof.get('extensions', []))
    for section in roof.get('sections', []):
        if 'parent_block_rect' in section:
            # The saved plan uses the parent's rect for roof joins.
            section['dormer_of'] = section.pop('parent_block_rect')
        if section.get('host'):
            section['host']['wall'] = wall_ids.get(section['host']['wall'], section['host']['wall'])
    _resolve_drawn_dormers(roof.get('sections', []), house['roof']['sections'])
    for extension in roof.get('extensions', []):
        if 'wall' in extension:
            extension['wall'] = wall_ids.get(extension['wall'], extension['wall'])
    parent_fields = {}
    migration_house = house if migration_walls is None else {**house, 'walls': migration_walls}
    migrated = twin_reads._migrate_read_fragment({'building': draft},
        {'building': migration_house, 'materials': materials or {}}, final=True, parent_fields=parent_fields)
    draft = migrated['building']
    if notes is not None:
        notes.extend(line for line in migrated.get('notes', []) if line not in notes)
    context_parents = [s for s in house['roof']['sections'] if s['id'] in parent_fields]
    for parent in context_parents:
        for key, value in parent_fields[parent['id']].items():
            parent.setdefault(key, value)
    roof = draft.get('roof', {})
    current_choices = twin_plan._roof_entries(house['roof'], 'choices')
    choices = [c for c in twin_plan._roof_entries(roof, 'choices') if not any(
        max(abs(a - b) for a, b in zip(c['rect'], current['rect'])) <= 1
        for current in current_choices)] + current_choices
    house['roof']['choices'] = deepcopy(choices)
    flags = twin_plan._roof_entries(roof if 'flags' in roof else house['roof'], 'flags')
    house['roof']['flags'] = [deepcopy(f) for f in flags if not any(
        max(abs(a - b) for a, b in zip(f['block_rect'], c['rect'])) <= 1 for c in choices)]
    sections = pieces('', 'roof', roof.get('sections', []))
    old_sections = [s['id'] for s in roof.get('sections', [])]
    for section, read_id in zip(sections, old_sections):
        if 'block' not in section and section['kind'] in ('gable', 'hip'):
            section.setdefault('drawn_gable', read_id)
    # A person's gable window protects its old carrier in _merge_list. Move
    # the window first so the first block rebuild can retire that old roof.
    replaced = [s for s in house['roof']['sections'] if not s.get('src', {}).get('person') and not is_supported(s)
                and any(not is_supported(t) and t.get('block') and _roof_overlap(s['rect'], t['rect']) > 0 for t in sections)
                and not any(_matches(t, s, 'roof', house) for t in sections)]
    incoming_ids = [s['id'] for s in sections]
    _remap_roof_attachments(house['openings'], house['roof'].get('extensions', []), replaced, sections)
    house['roof']['sections'] = [s for s in house['roof']['sections'] if s not in replaced]
    roof_step = {**step, 'removed_steps': [*step.get('removed_steps', []), 'roof_blocks']}
    house['roof']['sections'] = _merge_list(house['roof']['sections'], sections, 'roof', house, build, roof_step,
                                            tombstones=tombstones)
    live_ids = {s['id'] for s in house['roof']['sections']}
    house['roof']['sections'].extend(s for s in context_parents if s['id'] not in live_ids)
    merged_ids = dict(zip(incoming_ids, (s['id'] for s in sections)))
    for attachment in [*house['openings'], *house['roof'].get('extensions', [])]:
        if attachment.get('section') in merged_ids:
            attachment['section'] = merged_ids[attachment['section']]
    section_ids = dict(zip(old_sections, (s['id'] for s in sections)))
    if migration_walls is not None:
        live_walls = {w['id'] for w in house['walls']}
        for section in house['roof']['sections']:
            if section['id'] in section_ids.values() and is_supported(section):
                normalize_host(section, house, notes if notes is not None else [])
                for edge in section.get('edges', []):
                    if edge.get('wall') and edge['wall'] not in live_walls:
                        for key in ('wall', 'wall_offset', 'wall_along_offset'):
                            edge.pop(key, None)
    live_ids = {s['id'] for s in house['roof']['sections']}
    for flag in draft.get('flags', []) if legacy_extensions else []:
        if flag.get('kind') != 'roof':
            continue
        flag = {**flag, 'id': section_ids.get(flag.get('id'), flag.get('id'))}
        if flag['id'] in live_ids and not any(f.get('kind') == 'roof' and f.get('id') == flag['id']
                                            for f in house.get('flags', [])):
            house.setdefault('flags', []).append(flag)
    openings = pieces('openings', 'opening')
    for opening in openings:
        if 'wall' in opening:
            read_id = opening['wall']
            opening['wall'] = wall_ids.get(read_id, read_id)
            if read_id in source_walls:
                candidate = _fit_read_opening(opening, source_walls[read_id], house['walls'])
                if candidate:
                    opening.update(candidate)
        if 'section' in opening:
            opening['section'] = section_ids.get(opening['section'], opening['section'])
        # Keep readable geometry through normalize so the post-snap check can
        # show an invalid opening as a ghost instead of losing it.
        reason = twin_plan._opening_error(opening, {w['id']: w for w in house['walls']},
                                          {s['id']: s for s in house['roof']['sections']})
        if reason in ('outside the wall span', 'head is above the wall height'):
            opening.update(state='ghost', why='This opening extends beyond its wall span or height.')
    house['openings'] = _merge_list(house['openings'], openings, 'opening', house, build, step,
                                   tombstones=tombstones)
    _dedupe_draft_openings(house, notes)
    extensions = pieces('', 'extension', roof.get('extensions', []))
    for extension in extensions:
        extension['section'] = section_ids.get(extension['section'], extension['section'])
    house['roof']['extensions'] = _merge_list(house['roof'].get('extensions', []), extensions,
                                             'extension', house, build, step, tombstones=tombstones)
    # Keep the legacy field as an alias when that is what the read supplied.
    # Merge the complete collection through the usual person-edit protections.
    legacy = house.get('porch')
    read_porches = pieces('', 'porch', twin_plan.porches(draft))
    house['porches'] = _merge_list(twin_plan.porches(house), read_porches,
                                  'porch', house, build, step, tombstones=tombstones)
    # Retain the observations for review even when the normal merge keeps a hand edit.
    photo_measures = {p['id']: p['photo_measure'] for p in read_porches if 'photo_measure' in p}
    for porch in house['porches']:
        if porch['id'] in photo_measures:
            porch['photo_measure'] = deepcopy(photo_measures[porch['id']])
        elif step['kind'] == 'draft' and not partial:
            porch.pop('photo_measure', None)
    if not (legacy or {}).get('src', {}).get('person'):
        house['porch'] = (next((p for p in house['porches']
                               if p['polygon'] == draft['porch']['polygon']), None)
                          if draft.get('porch') else None)
    stairs = _read_stairs(draft.get('stairs', []), house['levels'], framing, notes=notes)
    house['stairs'] = _merge_list(house.get('stairs', []), pieces('stairs', 'stair', stairs),
                                  'stair', house, build, step, tombstones=tombstones)
    if 'fixtures' in draft:
        fixtures = pieces('fixtures', 'fixture')
        for fixture in fixtures:
            if 'wall' in fixture:
                fixture['wall'] = wall_ids.get(fixture['wall'], fixture['wall'])
        # Flat output keeps anchors for the renderer. Only a new fixture read
        # converts generated anchors back to read pieces for identity merging.
        anchors = [p for p in house.get('anchors', []) if 'surface' in p]
        ids = {p['id'] for p in anchors if not p.get('src', {}).get('person')}
        existing = house.get('fixtures', []) + anchors
        house['anchors'] = [p for p in house.get('anchors', []) if p['id'] not in ids]
        house['lights'] = [p for p in house.get('lights', []) if p['id'] not in ids]
        house['fixtures'] = [p for p in existing if 'rect' in p] + _merge_list(
            [p for p in existing if 'rect' not in p], fixtures, 'fixture', house, build, step,
            tombstones=tombstones)
    if not partial:
        _drop_empty_levels(house, notes)


_PORCH_ROOF_NO_SUPPORT = 'This porch roof has no porch or columns beneath it.'
_ROOF_NO_BEARING = 'This roof section does not meet its bearing walls within 3 ft.'


def _check_draft(house):
    """Check the snapped building, keeping failures visible and explainable."""
    def ghost(piece, why):
        if not piece.get('src', {}).get('person'):
            piece.update(state='ghost', why=why)

    def area(poly):
        return abs(sum(a[0] * b[1] - b[0] * a[1]
                       for a, b in zip(poly, poly[1:] + poly[:1]))) / 2

    def boundary(poly):
        points = list(poly)
        for a, b in zip(poly, poly[1:] + poly[:1]):
            count = max(1, math.ceil(math.dist(a, b) * 2))
            points.extend([[a[j] + (b[j] - a[j]) * k / count for j in (0, 1)]
                           for k in range(1, count)])
        return points

    def within(point, poly, margin):
        return bool(poly) and (_inside(point, poly) or min(
            _nearest(point, a, b)[0] for a, b in zip(poly, poly[1:] + poly[:1])) <= margin + 1e-6)

    levels = sorted(house['levels'], key=lambda l: l['elevation'])
    first_failed = False
    for i, level in enumerate(levels):
        outline = level.get('outline', [])
        level_walls = [w for w in house['walls'] if w['level'] == level['id']]
        walls = [w for w in level_walls if w.get('exterior')]
        # Boundary knee walls also close exterior-wall runs under the roof.
        # A half storey may have only these runs, with gable ends left open.
        knee_walls = [w for w in level_walls if not w.get('exterior')
                      and outline and all(min(_nearest(p, a, b)[0]
                          for a, b in zip(outline, outline[1:] + outline[:1])) <= .1 + 1e-6
                          for p in boundary([w['from'], w['to']]))]
        closing = walls + knee_walls
        if level.get('half'):
            walls = closing = level_walls
        open_walls = [w for w in walls if any(not any(
            other is not w and _nearest(p, other['from'], other['to'])[0] <= .1 + 1e-6
            for other in closing) and not (level.get('half') and not w.get('exterior')
                and any(math.dist(p, corner) <= .1 + 1e-6 for corner in outline))
            for p in (w['from'], w['to']))]
        failing = open_walls
        why = ''
        level_failed = not walls and not level.get('half')
        if level_failed or open_walls:
            why = "This floor's exterior walls do not close."
        if i:
            below = levels[i - 1].get('outline', [])
            outline = level.get('outline', [])
            # Vertices alone miss an edge crossing a recess in an L-shaped
            # floor below. Check the boundary at half-foot intervals too.
            if below and any(not within(p, below, 2) for p in boundary(outline)):
                why = 'The upper floor extends more than 2 ft beyond the floor below.'
                failing = walls
                level_failed = True
            elif below and area(outline) < .2 * area(below):
                why = 'The upper floor is less than a fifth of the floor below.'
                failing = walls
                level_failed = True
        if why:
            if level_failed:
                ghost(level, why)
            for wall in failing:
                ghost(wall, why)
        if i == 0:
            first_failed = level_failed or (bool(walls) and all(w.get('state') == 'ghost' for w in walls))
    for section in house['roof']['sections']:
        if is_supported(section):
            continue
        if twin_joints.section_on_porch(house, section):
            if (not section.get('src', {}).get('person') and section.get('state') == 'ghost'
                    and section.get('why') in (_PORCH_ROOF_NO_SUPPORT, _ROOF_NO_BEARING)):
                section['state'] = 'settled'
                section.pop('why')
            continue
        bearing = [l for l in levels if l['elevation'] + .5 < section['plate']
                   <= l['elevation'] + l['ceiling'] + 2]
        corners = _corners(ownership_rect(section))
        # Inner edges can join other roof sections over the house interior.
        if any(all(within(p, l.get('outline', []), 3) for p in boundary(corners)) for l in bearing):
            continue
        if twin_joints.section_outside_outline(house, section):
            ghost(section, _PORCH_ROOF_NO_SUPPORT)
        else:
            ghost(section, _ROOF_NO_BEARING)
    walls = {w['id']: w for w in house['walls']}
    sections = {s['id']: s for s in house['roof']['sections']}
    for opening in house['openings']:
        if opening.get('state') == 'ghost' and opening.get('position') and opening.get('why') and 'section' in opening:
            continue
        reason = twin_plan._opening_error(opening, walls, sections)
        if reason:
            ghost(opening, 'This opening extends beyond its wall span or height.')
        elif opening.get('src', {}).get('step') == 'draft' and not opening.get('src', {}).get('person'):
            opening['state'] = 'settled'
            opening.pop('why', None)
    return first_failed


def _published_room_notes(house):
    names = {level['id']: level['name'] for level in house['levels']}
    notes = []
    unclosed = [twin_model._flag_room(f) for f in house.get('flags', []) if f.get('text') == twin_model.NOT_CLOSED]
    for outline, rooms in (('published', house['rooms']), ('unclosed', unclosed)):
        for room in rooms:
            if not room or room.get('state') in ('ghost', 'proposal') or room.get('level') not in names:
                continue
            polygon = room.get('polygon')
            if not isinstance(polygon, list) or not all(twin_plan._point(p) for p in polygon):
                continue
            corners, area = len({tuple(p) for p in polygon}), twin_model._area(polygon)
            if corners < 4 or area < 2:
                notes.append(f"Review room {room.get('name', 'Room')} on {names[room['level']]}: "
                             f"its {outline} outline has {corners} corners and {area:.2f} sq ft.")
    return notes


def _keep_walls_of_refused_reads(house, previous, refused, fitted, step, notes):
    """A refused read never replaces a live wall: put back what it displaced.

    Only the stretch the refused read lies along comes back, with the openings
    it had. What a valid read moved or opened elsewhere stays as that read has
    it. The refused read stays a ghost of its own and keeps its own openings."""
    back = []
    carriers = [w for w in house['walls'] if w.get('state') != 'ghost' and w.get('kind') != 'separator']
    now = {w['id']: w for w in house['walls']}
    house['flags'] = [f for f in house.get('flags', []) if f.get('source_step') != step['id']
                      or not f.get('text', '').startswith('Kept the earlier wall')]
    for old in previous['walls']:
        current = now.get(old['id'])
        live = current is not None and current.get('state') != 'ghost'
        # The merge cuts a tentative tile wall and leaves the rest under its id.
        if live and not _tentative_tile_wall(old):
            continue
        placed = fitted(old)
        if placed is None:
            continue
        length = math.dist(placed['from'], placed['to'])
        along = [w for w in refused if _same_wall_type(w, old)]
        elsewhere = [] if any(w['id'] == old['id'] for w in refused) else [
            {**placed, **_wall_slice(placed, gap, length)} for gap in _uncovered_spans(placed, along, _WALL_TOLERANCE)]
        # Drops anything under 1 ft, as every other cut of a read wall does.
        parts = _rooms_wall_remainders([placed], carriers + elsewhere, tentative=True)
        if not parts:
            continue
        if live:
            parts[0]['id'] = f'wall:{uuid.uuid4().hex}'
        elif current is not None:
            # The merge gave the refused read this wall's id. They are two walls.
            current['id'] = f'wall:{uuid.uuid4().hex}'
            for opening in house.get('openings', []):
                if opening.get('wall') == old['id']:
                    opening['wall'] = current['id']
        house['walls'] += parts
        back.append((old, parts))
        line = (f"Kept the earlier wall on {old['level']}: the new read of it "
                "extends outside the floor's outline.")
        house['flags'].extend({'level': old['level'], 'at': _centroid([part['from'], part['to']]),
                               'text': line, 'piece': part['id'], 'source_step': step['id']} for part in parts)
        if notes is not None:
            notes.append(line)

    ghosts = {w['id'] for w in refused}
    for old, parts in back:
        for opening in previous['openings']:
            if opening.get('wall') != old['id']:
                continue
            index, current = next(((i, o) for i, o in enumerate(house['openings']) if o['id'] == opening['id']),
                                  (None, None))
            # A valid read may have taken this opening along to its own wall.
            if current is not None and current.get('state') != 'ghost' and current.get('wall') not in ghosts and any(
                    w['id'] == current.get('wall') and _parallel_opening_walls(old, w) for w in carriers):
                continue
            restored = deepcopy(opening)
            if opening.get('state') == 'ghost':
                if current is None or current.get('wall') not in ghosts:
                    continue
            else:
                place = _geometry(opening, 'opening', {'walls': [old], 'roof': house['roof']})
                centre = _centroid([place['from'], place['to']])
                if not any(_nearest(centre, w['from'], w['to'])[0] <= .05 for w in parts):
                    continue
            _reattach({'walls': parts, 'openings': [restored]}, {'walls': [old], 'roof': house['roof']}, [],
                      notes=notes, clip_openings=True)
            if index is None:
                house['openings'].append(restored)
            else:
                house['openings'][index] = restored


def _check_draft_rooms(house, step, notes=None, merged=None, previous=None):
    """Contain complete edges, including crossings of a concave outline."""
    outlines = {l['id']: l.get('outline', []) for l in house['levels']}
    anchors = {lid: list(zip(poly, poly[1:] + poly[:1])) for lid, poly in outlines.items()}
    wall_lines = {}
    for wall in house['walls']:
        if wall.get('exterior') and wall.get('state') != 'ghost':
            wall_lines.setdefault(wall['level'], []).append((wall['from'], wall['to']))

    def snap(point, lid):
        candidates = []
        for a, b in anchors.get(lid, []):
            distance, along = _nearest(point, a, b)
            length = math.dist(a, b)
            target = [a[i] + (b[i] - a[i]) * along / length for i in (0, 1)] if length else list(a)
            candidates.append((distance, target))
        for a, b in wall_lines.get(lid, []):
            length2 = sum((b[i] - a[i]) ** 2 for i in (0, 1))
            if not length2 or _nearest(point, a, b)[0] > .5 + 1e-6:
                continue
            t = sum((point[i] - a[i]) * (b[i] - a[i]) for i in (0, 1)) / length2
            target = [a[i] + t * (b[i] - a[i]) for i in (0, 1)]
            # Use the nearby wall's line past a corner only into the floor.
            # Clamping an interior vertex to that corner distorts shared
            # room edges; extending outward would keep an overshoot outside.
            if _inside(target, outlines.get(lid, [])):
                candidates.append((math.dist(point, target), target))
        nearest = min(candidates, key=lambda row: row[0], default=None)
        return nearest[1] if nearest and nearest[0] <= .5 + 1e-6 else list(point)

    def cross(a, b):
        return a[0] * b[1] - a[1] * b[0]

    def contained(points, outline):
        if not outline:
            return False
        edges = list(zip(outline, outline[1:] + outline[:1]))

        def inside(p):
            return _inside(p, outline) or any(_nearest(p, a, b)[0] <= .25 + 1e-6 for a, b in edges)

        if not all(inside(p) for p in points):
            return False
        for a, b in zip(points, points[1:]):
            direction = [b[i] - a[i] for i in (0, 1)]
            cuts = [0, 1]
            for c, d in edges:
                edge = [d[i] - c[i] for i in (0, 1)]
                offset = [c[i] - a[i] for i in (0, 1)]
                denominator = cross(direction, edge)
                if abs(denominator) <= 1e-12:
                    continue
                t, u = cross(offset, edge) / denominator, cross(offset, direction) / denominator
                if 0 <= t <= 1 and 0 <= u <= 1:
                    cuts.append(t)
            cuts.sort()
            if any(not inside([a[i] + direction[i] * (lo + hi) / 2 for i in (0, 1)])
                   for lo, hi in zip(cuts, cuts[1:])):
                return False
        return True

    refused = []
    for key, noun in (('rooms', 'room'), ('walls', 'interior wall')):
        for piece in house[key]:
            if piece.get('src', {}).get('step') != step['id'] or piece.get('src', {}).get('person'):
                continue
            if step.get('level') is not None and piece.get('level') != step['level']:
                continue
            if key == 'rooms':
                piece['polygon'] = [snap(p, piece['level']) for p in piece['polygon']]
            elif not piece.get('exterior') and piece.get('role') != 'roof_bounded':
                ends = [snap(piece[end], piece['level']) for end in ('from', 'to')]
                if twin_joints.keeps_direction(piece, ends):
                    piece['from'], piece['to'] = ends
            points = (piece['polygon'] + piece['polygon'][:1] if key == 'rooms'
                      else [piece['from'], piece['to']])
            if not contained(points, outlines.get(piece['level'], [])):
                piece.update(state='ghost', why=f"This {noun} extends outside its floor's outline.")
                if key == 'walls':
                    refused.append(piece)

    if previous and refused:
        def fitted(wall):
            outline = outlines.get(wall['level'], [])
            if contained([wall['from'], wall['to']], outline):
                return wall
            # The same half foot at the floor edge that a new read gets.
            ends = [snap(wall[end], wall['level']) for end in ('from', 'to')]
            if twin_joints.keeps_direction(wall, ends) and contained(ends, outline):
                return {**wall, 'from': ends[0], 'to': ends[1]}

        _keep_walls_of_refused_reads(house, previous, refused, fitted, step, notes)
    elif previous and house.get('flags'):
        house['flags'] = [f for f in house['flags'] if f.get('source_step') != step['id']
                          or not f.get('text', '').startswith('Kept the earlier wall')]

    _reconcile_rooms_carriers(house, step, notes, merged)

    # A subsequent rooms pass can restore a wall that was temporarily absent
    # during model assembly. Reuse the saved read centre, not the ghost marker.
    walls = {w['id']: w for w in house['walls'] if w.get('state') != 'ghost'}
    for opening in house.get('openings', []):
        src = opening.get('src', {})
        wall = walls.get(opening.get('wall'))
        geometry = opening.get('read_geometry', {})
        if (not wall or src.get('person') or src.get('step') != 'draft'
                or opening.get('ghost_by') != 'hosts' or not {'from', 'to'} <= geometry.keys()):
            continue
        if step.get('level') and wall['level'] != step['level']:
            continue
        centre = [(a + b) / 2 for a, b in zip(geometry['from'], geometry['to'])]
        distance, at = _nearest(centre, wall['from'], wall['to'])
        candidate = {**opening, 'at': at}
        reference = opening_reference(house, wall, at)[0]
        if distance > _WALL_TOLERANCE or twin_plan._opening_error(candidate, walls, {}, reference):
            continue
        why = opening.pop('hosts_why', None)
        opening.update(state='settled', at=at)
        for key in ('ghost_by', 'why', 'position'):
            opening.pop(key, None)
        if 'flags' in house:
            house['flags'] = [f for f in house['flags']
                              if not (f.get('piece') == opening['id'] and f.get('text') == why)]


def _pause_draft(build, step):
    build['pause'] = {'id': f"{build['id']}:{step['id']}:{build['seq'] + 1}",
                      'kind': 'draft', 'step': step['id'], 'registration': None,
                      'why': 'The drawings could not be read as one building.'}
    build['state'] = 'paused'
    step['status'] = 'paused'
    _event(build, 'question', step=step['id'], text=build['pause']['why'])


def _images_context(build, step, sheets=None):
    context = {'level': step['level'],
               'box': deepcopy(step['box'] or _FULL)}
    if 'building' in build['inputs']:
        context['building'] = deepcopy(build['inputs']['building'])
    if step['kind'] in ('draft', 'draft_rooms'):
        images, pages = [], []
        rows = (step['pages'] if step['kind'] == 'draft_rooms' and 'pages' in step
                else _draft_pages(build, floors_only=step['kind'] == 'draft_rooms'))
        for row in rows:
            crop = twin_store.crop(row['source'], row['page'], row.get('box') or _FULL, max_side=2576)
            if sheets is not None:
                sheets.append({**deepcopy(row), 'image': len(images),
                               'crop': {k: crop[k] for k in ('box', 'size', 'master')}})
            pages.append({'image': len(images), 'role': row['role'], 'level_name': row.get('level')})
            images.append({'mime': crop['mime'], 'b64': crop['b64']})
        context['pages'] = pages
        if step['kind'] == 'draft':
            images.extend(image for source in build['inputs'].get('photos', [])[:4]
                          for image in twin_store.source_images(source))
        else:
            house = _house(twin_store.current(), build)
            level = step.get('level')
            context['level_name'] = step.get('level_name')
            walls = _rooms_fixed_walls(house, level)
            wall_ids = {w['id'] for w in walls}
            replaced = {step['id'], *step.get('removed_steps', [])}
            elevations = {l['id']: l['elevation'] for l in house['levels']}
            context['settled'] = deepcopy(dict(
                levels=[l for l in house['levels'] if l.get('state') != 'ghost'
                        and (level is None or l['id'] == level)], walls=walls,
                openings=[o for o in house['openings'] if o.get('state') != 'ghost' and o.get('wall') in wall_ids
                          and (o.get('src', {}).get('person') or o.get('src', {}).get('step') not in replaced)],
                stairs=[s for s in house.get('stairs', []) if s.get('state') != 'ghost'
                        and (level is None or s.get('level') == level or s.get('to_level') == level
                              or (type(s.get('rise_to')) in (int, float) and math.isfinite(s['rise_to'])
                                  and level in elevations and abs(s['rise_to']-elevations[level]) <= 1e-6))]))
            tentative = [w for w in house['walls'] if w.get('state') != 'ghost'
                         and (level is None or w['level'] == level) and _tentative_tile_wall(w)]
            if tentative:
                tentative_ids = {w['id'] for w in tentative}
                context['tentative_floor_details'] = deepcopy({
                    'walls': tentative, 'openings': [o for o in house['openings']
                        if o.get('state') != 'ghost' and o.get('wall') in tentative_ids
                        and (o.get('src', {}).get('person') or o.get('src', {}).get('step') not in replaced)]
                })
            if tentative or any(w.get('src', {}).get('step', '').startswith('draft_tiles-') for w in walls):
                context['stitched_floor_details'] = True
        return images, context, None
    plan = twin_store.current()
    if plan and build['inputs'].get('part') != 'lot':
        house = _house(_base(plan, build), build)
        context['settled'] = {'outline': deepcopy(next((l.get('outline', []) for l in house['levels']
                                                       if l['id'] == step['level']), []))}
        sections = [s for s in house['roof']['sections'] if not is_supported(s)]
        if sections:
            bounds = _bounds([p for s in sections for p in _corners(s['rect'])])
            def where(s):
                x, y = _centroid(_corners(s['rect']))
                def band(v, lo, hi):
                    return (v - lo) / (hi - lo) if hi > lo else .5
                horizontal = 'left' if band(x, bounds[0], bounds[2]) < 1/3 else 'right' if band(x, bounds[0], bounds[2]) > 2/3 else ''
                depth = 'front' if band(y, bounds[1], bounds[3]) < 1/3 else 'rear' if band(y, bounds[1], bounds[3]) > 2/3 else ''
                return '-'.join(filter(None, (depth, horizontal))) or 'middle'
            context['sections'] = [{'id': s['id'], 'kind': s['kind'], 'ridge': s.get('ridge'),
                                    'size_ft': [s['rect'][2] - s['rect'][0], s['rect'][3] - s['rect'][1]],
                                    'where': where(s)} for s in sections]
        else:
            context['sections'] = []
    if step['kind'] in ('pitch', 'finishes'):
        if step['kind'] == 'finishes':
            kit = twin_library.kit('modern_farmhouse')
            context['kit_materials'] = deepcopy(kit['materials'])
            context['allowed_asset_ids'] = sorted({v['asset'] for v in kit['materials'].values()})
        images = [image for source in build['inputs'].get('photos', []) for image in twin_store.source_images(source)]
        return images, context, None
    crop = twin_store.crop(step['source'], step['page'], context['box'])
    context['box'] = crop['box']
    return [{'mime': crop['mime'], 'b64': crop['b64']}], context, {k: crop[k] for k in ('box', 'size', 'master')}


def _start_draft_heartbeat(build, step, ticket, context, finished, mode, *, started=None):
    clock = _clock

    def heartbeat(started):
        due = 15
        while not finished.wait(0.1):
            try:
                elapsed = max(0, int(clock() - started))
                if elapsed < due:
                    continue
                with twin_store.LIFECYCLE, _LOCK:
                    if finished.is_set() or not _live(build, ticket):
                        return
                    name = context['building']['name']
                    text = ('Checking the roofs against the photos, ' if mode == 'roof_observe'
                            else 'Measuring storey heights from photos, ' if mode == 'heights'
                            else 'Measuring storey heights and windows from photos, ' if mode == 'facade_measure'
                            else 'Measuring porches from photos, ' if mode == 'porch_measure'
                            else 'Measuring roofs from photos, ' if mode == 'roof_measure'
                            else 'Tracing roof edges in photos, ' if mode == 'gable_trace'
                            else f'Reading the rooms of the {name} drawings, ' if step['kind'] == 'draft_rooms'
                            else f'Reading the {name} drawings {mode}, ')
                    _event(build, 'log', step=step['id'],
                           text=text + f'{elapsed // 60}:{elapsed % 60:02d} so far.')
                    _save(build)
                due = elapsed + 15
            except Exception:
                logger.info('Draft heartbeat stopped', exc_info=True)
                return

    pulse = threading.Thread(target=heartbeat, args=(clock() if started is None else started,), daemon=True,
                             name=f"twin-heartbeat-{build['id'][:8]}")
    pulse.start()
    return pulse


def _read(build, step, reader, ticket, kind, images, context, *, checkpoint_checked=False, height_read=None):
    product = (reader is _REAL_READER and reader is twin_reads.read
               and build['inputs'].get('part') is not None)
    parameters = inspect.signature(reader).parameters
    reader_options = {'height_read': height_read} if height_read is not None and 'height_read' in parameters else {}
    accepts_stream = all(name in parameters for name in ('cancel', 'on_text'))
    if not product and not accepts_stream:
        options = {'checkpoint_checked': True} if checkpoint_checked and reader is _REAL_READER else {}
        return reader(kind, images, context, run=build['id'], step=step['id'], **options, **reader_options)

    cancel = llm_stream.Cancel()
    pieces_enabled = kind in ('draft', 'draft_level', 'draft_rooms')
    paths = {path: stage for path, stage in STREAM_PATHS.items()
             if path.startswith('building.') == (kind != 'draft_rooms')}
    stream = {'step': step['id'], 'items': [], 'stage': None, 'kind': kind}
    call = {'parser': twin_stream.Pieces(paths), 'stopping': False, 'text': [], 'kind': kind,
            'pieces_enabled': pieces_enabled}
    with twin_store.LIFECYCLE, _LOCK:
        if not _live(build, ticket):
            raise twin_reads.Cancelled('Read stopped.')
        runtime = _WORKERS[build['id']]
        runtime['cancels'].append(cancel)
        runtime.setdefault('calls', {})[cancel] = call
        if pieces_enabled:
            if kind == 'draft_level':
                previous = runtime.get('stream', {})
                if previous.get('kind') == 'draft_level':
                    stream = previous
                else:
                    _reset_stream(build, step)
            runtime['stream'] = stream
        # Where this call's pieces start, so a retry can drop only its own.
        call['seq_from'], call['items_from'] = build['seq'], len(stream['items'])

    def on_reset():
        # After a malformed or truncated reply, clear that attempt's text and pieces.
        # A Stop during the retry keeps only the retry's pieces.
        with twin_store.LIFECYCLE, _LOCK:
            call['text'] = []
            call['parser'] = twin_stream.Pieces(paths)
            valid = (_BUILDS.get(build['id']) is build and runtime.get('ticket') == ticket
                     and build['generation'] == twin_store.generation())
            if not pieces_enabled or not valid:
                return
            del stream['items'][call['items_from']:]
            stream['stage'] = None
            refused = {e['seq'] for e in build['events'] if e['type'] == 'piece'
                       and e.get('step') == step['id'] and e['seq'] > call['seq_from']}
            if refused:
                build['events'] = [e for e in build['events'] if e['seq'] not in refused]
                _event(build, 'stream_reset', step=step['id'], after=call['seq_from'])
                _save(build)

    def on_text(text):
        if not pieces_enabled:
            with twin_store.LIFECYCLE, _LOCK:
                if _live(build, ticket) and not cancel.cancelled:
                    call['text'].append(text)
            return
        with twin_store.LIFECYCLE, _LOCK:
            valid = (_BUILDS.get(build['id']) is build and runtime.get('ticket') == ticket
                     and build['generation'] == twin_store.generation())
            if not valid or cancel.cancelled or (not _live(build, ticket) and not call['stopping']):
                return
            call['text'].append(text)
            parser = call['parser']

            def stage(value):
                if value != stream['stage']:
                    stream['stage'] = value
                    _event(build, 'stage', step=step['id'], stage=value)

            # Observe array boundaries even when a blocking provider delivers
            # the entire answer in one callback, or the next item is incomplete.
            previous_stage = stream['stage']
            for char in text:
                pieces = parser.feed(char)
                for name, path, piece in pieces:
                    stage(name)
                    if kind == 'draft_level':
                        piece = _scoped_piece(path, piece, context['level'])
                    if kind == 'draft_rooms' and context.get('level') and piece.get('level') != context['level']:
                        continue
                    piece_kind = {'levels': 'level', 'walls': 'wall', 'openings': 'opening',
                                  'fixtures': 'fixture', 'rooms': 'room', 'sections': 'roof'}[path.rsplit('.', 1)[-1]]
                    stream['items'].append((path, piece))
                    _event(build, 'piece', step=step['id'], stage=name, kind=piece_kind, piece=piece,
                           path=path, scope=context.get('level') if kind == 'draft_level' else None)
                if call['stopping'] and pieces:
                    cancel.cancel()
                    break
                stage(parser.stage)
            now = _clock()
            if (stream['stage'] != previous_stage or now - stream.get('saved_at', now) >= 2):
                _save(build)
                stream['saved_at'] = now
            stream.setdefault('saved_at', now)

    try:
        try:
            if product:
                reset = {'on_reset': on_reset} if _accepts(twin_reads.read_stream, 'on_reset') else {}
                raw = twin_reads.read_stream(kind, context, images, cancel=cancel, on_text=on_text,
                                             run=build['id'], step=step['id'], **reset)
            else:
                reset = {'on_reset': on_reset} if _accepts(reader, 'on_reset') else {}
                raw = reader(kind, images, context, run=build['id'], step=step['id'],
                             cancel=cancel, on_text=on_text, **reset, **reader_options)
        except twin_reads.Cancelled:
            if not call.get('keep_complete'):
                raise
            raw = call['reply']
        with twin_store.LIFECYCLE, _LOCK:
            if cancel.cancelled and not call.get('keep_complete'):
                raise twin_reads.Cancelled('Read stopped.')
        return raw
    finally:
        with twin_store.LIFECYCLE, _LOCK:
            runtime['cancels'].remove(cancel)
            runtime['calls'].pop(cancel, None)
            if call.get('timer'):
                call['timer'].cancel()


def _accepts(fn, name):
    try:
        parameters = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in parameters or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values())


def _scoped_piece(path, piece, scope):
    piece = deepcopy(piece)
    if scope != 'roof':
        if path == 'building.walls' and 'id' in piece:
            piece['id'] = f"{scope}:{piece['id']}"
        if path in ('building.openings', 'building.fixtures') and 'wall' in piece:
            piece['wall'] = f"{scope}:{piece['wall']}"
    return piece


def _reset_stream(build, step):
    build['events'] = [e for e in build['events'] if not (e['type'] == 'piece' and e.get('step') == step['id'])]
    _event(build, 'stream_reset', step=step['id'])


def _safe_keep_partial(build, step, ticket):
    try:
        _keep_partial(build, step, ticket)
    except Exception:
        logger.exception('The arrived pieces could not be kept.')


def _keep_partial(build, step, ticket):
    runtime = _WORKERS.get(build['id'], {})
    stream = runtime.get('stream')
    if (runtime.get('ticket') != ticket or not stream or stream['step'] != step['id']
            or stream.get('published') or not stream['items']):
        return
    raw = {}
    for path, piece in stream['items']:
        target = raw
        keys = path.split('.')
        for key in keys[:-1]:
            target = target.setdefault(key, {})
        target.setdefault(keys[-1], []).append(deepcopy(piece))
    fragment, _ = twin_reads.parse(step['kind'], raw)

    def mutate(current):
        plan = _base(current, build)
        house = _house(plan, build)
        # A partial read adds arrived pieces; unarrived pieces of an earlier
        # read remain until a complete reread can reconcile them.
        partial_step = {k: v for k, v in step.items() if k not in ('reread', 'removed_steps')}
        _merge_draft({**build, 'existing': False}, partial_step, fragment, house,
                     tombstones=twin_store.tombstones(), partial=True, materials=plan.get('materials', {}))
        return plan

    twin_store.update_current(mutate, kind='build', step={'id': step['id'], 'label': step['label']},
                              generation=build['generation'], cost=build['cost'], partial=True)
    stream['published'] = True
    # Continue must also retire generated pieces a fresh reply no longer contains.
    step['reread'] = True


def _read_draft(build, step, reader, ticket, images, context, sheets):
    """Run the paid pair together; only the draft can publish plan geometry."""
    finished = threading.Event()

    def read(kind, read_images, read_context):
        return _read(build, step, reader, ticket, kind, read_images, read_context, checkpoint_checked=True)

    def outline():
        try:
            sheet = next(s for s in sheets if s['role'] == 'floor')
            crop = sheet['crop']
            raw = read('outline', [images[sheet['image']]],
                       {'level': 'L1', 'box': crop['box'], 'building': context['building']})
            if isinstance(raw, dict) and raw.get('error'):
                raise _ReadError(raw['error'])
            fragment, _ = twin_reads.parse('outline', raw)
            reg, _ = _registration(build, _step('outline', sheet, 'L1'),
                                   {'fragment': fragment, 'crop': crop}, None)
            points = [_map(crop, reg, p) for p in fragment['outline']]
            with twin_store.LIFECYCLE, _LOCK:
                if not finished.is_set() and _live(build, ticket):
                    for i, (a, b) in enumerate(zip(points, points[1:] + points[:1])):
                        _ghost(build, step, {'id': f'draft-outline:{i}', 'level': 'L1', 'from': a, 'to': b,
                                             'outline': points},
                               'First look at the outline while the drawings are read.')
                    _save(build)
        except Exception:
            # A first look is disposable, including unusable geometry.
            logger.info('First-look outline dropped', exc_info=True)
        finally:
            with twin_store.LIFECYCLE, _LOCK:
                if (_BUILDS.get(build['id']) is build
                        and build['generation'] == twin_store.generation()
                        and _WORKERS.get(build['id'], {}).get('ticket') == ticket):
                    _spend(build)
                    _save(build)

    threading.Thread(target=outline, daemon=True, name=f"twin-outline-{build['id'][:8]}").start()
    pulse = _start_draft_heartbeat(build, step, ticket, context, finished, 'as one set')
    try:
        return read('draft', images, context)
    finally:
        finished.set()
        pulse.join()


def _floor_view_key(row):
    return row['source'], row['page'], tuple(row.get('box') or _FULL)


def _register_draft(result, house):
    """Fit each drawn floor's sheet to the same remapped levels as the draft."""
    fragment = result['fragment']
    _, remap = _draft_levels(fragment, result.get('sheets', []))
    surviving = {level['id'] for level in house['levels']}
    sheets = {s['image']: s for s in result.get('sheets', []) if s['role'] == 'floor'}
    anchored = set()
    floor_plans = {}
    def person(reg):
        return reg and (reg.get('source') == 'person'
                        or reg.get('src', {}).get('person'))
    for page in fragment.get('pages', []):
        sheet = sheets.get(page['image'])
        level = remap.get(page['level'])
        if sheet is None or level not in surviving:
            continue
        try:
            key = (sheet['source'], sheet['page'], level)
            if key in anchored:
                continue
            if person(twin_store.registration(*key)):
                anchored.add(key)
                floor_plans.setdefault(level, sheet)
                continue
            anchors = page['anchors']
            reg, _ = twin_register.from_points(
                [twin_store.crop_to_master(sheet['crop'], a['px']) for a in anchors],
                [a['at'] for a in anchors])
            reg['source'] = 'draft'
            twin_store.set_registration(*key, reg)
            anchored.add(key)
            floor_plans.setdefault(level, sheet)
        except Exception:
            logger.info('Draft sheet could not be lined up', exc_info=True)
            continue
    drawn = {(s['source'], s['page']) for s in sheets.values()}
    for row in twin_store.registrations():
        key = (row['source'], row['page'], row['level'])
        if key[:2] in drawn and key not in anchored and not person(row['reg']):
            try:
                twin_store.clear_registration(*key)
            except Exception:
                logger.info('Old draft sheet placement could not be cleared', exc_info=True)
    return floor_plans


def _draft_preview(build, step, fragment):
    """Check a fresh read without publishing it or reusing a previous draft."""
    plan = _base(None, build)
    _merge_draft(build, step, fragment, _house(plan, build), materials=plan.get('materials', {}))
    plan, _ = twin_plan.normalize(plan)
    house = _house(plan, build)
    twin_joints.snap(house)
    failed = _check_draft(house)
    return house, failed


def _cache_result(build, step, ticket, result):
    with twin_store.LIFECYCLE, _LOCK:
        # A stop keeps paid replies. Only a new generation or worker discards them.
        if (build['generation'] != twin_store.generation()
                or _BUILDS.get(build['id']) is not build
                or _WORKERS.get(build['id'], {}).get('ticket') != ticket):
            return None
        _atomic(_cache_path(build, step), result)
    return result


def _read_draft_levels(build, step, reader, ticket, images, context, progress):
    started = _clock()
    fragment = {'building': {'levels': [], 'walls': [], 'openings': [], 'rooms': [],
                             'roof': {'sections': [], 'extensions': []}, 'porches': [], 'stairs': []},
                'pages': [], 'checks': {}, 'notes': []}
    problems, reads = [], progress['level_reads']
    settled = {'levels': [], 'walls': [], 'openings': []}
    floors = [page for page in context['pages'] if page['role'] == 'floor']
    scopes = [(f'L{i + 1}', page.get('level_name'))
              for i, page in enumerate(_unique_floors(floors, 'level_name'))] + [('roof', None)]
    with twin_store.LIFECYCLE, _LOCK:
        if not _live(build, ticket):
            return None
        _reset_stream(build, step)
        stream = {'step': step['id'], 'kind': 'draft_level', 'items': [], 'stage': None}
        _WORKERS[build['id']]['stream'] = stream
        # Completed scopes are paid replies, including after a restart.
        for read in reads:
            scope = read['context']['level']
            house = read['fragment'].get('building', {})
            for path in STREAM_PATHS:
                if not path.startswith('building.'):
                    continue
                value = house
                for key in path.split('.')[1:]:
                    value = value.get(key, {}) if isinstance(value, dict) else {}
                if isinstance(value, list):
                    stream['items'].extend((path, _scoped_piece(path, piece, scope)) for piece in value)
        sentence = 'The drawings were read one floor at a time.'
        if not any(e['type'] == 'log' and e.get('step') == step['id'] and e.get('text') == sentence
                   for e in build['events']):
            _event(build, 'log', step=step['id'], text=sentence)
            _save(build)
    for index, (scope, name) in enumerate(scopes):
        with twin_store.LIFECYCLE, _LOCK:
            if not _live(build, ticket):
                return None
        read_context = {**deepcopy(context), 'level': scope, 'level_name': name,
                        'settled': deepcopy(settled)}
        if index < len(reads):
            part, issues = reads[index]['fragment'], reads[index]['problems']
        else:
            twin_cost.require_clear()
            finished = threading.Event()
            pulse = _start_draft_heartbeat(build, step, ticket, context, finished, 'one floor at a time',
                                            started=started)
            try:
                raw = _read(build, step, reader, ticket, 'draft_level', images, read_context,
                            checkpoint_checked=True)
            finally:
                finished.set()
                pulse.join()
            if isinstance(raw, dict) and raw.get('error'):
                raise _ReadError(raw['error'], dropped=raw.get('dropped', False))
            part, issues = twin_reads.parse('draft_level', raw, read_context)
            if isinstance(raw, dict):
                issues = list(raw.get('problems') or []) + issues
            reads.append({'context': read_context, 'fragment': part, 'problems': issues})
            if _cache_result(build, step, ticket, progress) is None:
                return None
        problems.extend(issues)
        incoming = deepcopy(part.get('building', {}))
        if scope == 'roof':
            usable = bool(incoming.get('roof', {}).get('sections')) and not incoming.get('levels')
        else:
            usable = (len(incoming.get('levels', [])) == 1
                      and incoming['levels'][0]['id'] == scope)
        if not usable:
            return fragment, problems, reads, True
        if scope != 'roof':
            # Separate replies may both call their first wall w1. Keep their
            # references distinct and never revise a settled lower floor.
            incoming['walls'] = [w for w in incoming.get('walls', []) if w['level'] == scope]
            wall_ids = {w['id']: f"{scope}:{w['id']}" for w in incoming['walls'] if 'id' in w}
            for wall in incoming['walls']:
                if 'id' in wall:
                    wall['id'] = wall_ids[wall['id']]
            incoming['openings'] = [{**o, 'wall': wall_ids[o['wall']]}
                                    for o in incoming.get('openings', []) if o.get('wall') in wall_ids]
            for key in ('rooms', 'stairs'):
                incoming[key] = [p for p in incoming.get(key, []) if p['level'] == scope]
            if 'fixtures' in incoming:
                incoming['fixtures'] = [p for p in incoming['fixtures'] if p['level'] == scope]
            for fixture in incoming.get('fixtures', []):
                if 'wall' in fixture:
                    fixture['wall'] = wall_ids.get(fixture['wall'], fixture['wall'])
            incoming.pop('roof', None)
        else:
            for key in ('walls', 'rooms', 'stairs', 'fixtures'):
                incoming.pop(key, None)
            incoming['openings'] = [o for o in incoming.get('openings', []) if 'gable' in o]
            # Floor reads own their porches, including columns. A roof read
            # may add a distinct porch, but cannot replace a nearby floor one.
            incoming['porches'] = [p for p in twin_plan.porches(incoming) if not any(
                _matches(p, floor, 'porch', {}) for floor in twin_plan.porches(fragment['building']))]
            incoming.pop('porch', None)
        for key in ('levels', 'walls', 'openings', 'rooms', 'porches', 'stairs'):
            fragment['building'][key].extend(deepcopy(incoming.get(key, [])))
        if 'fixtures' in incoming:
            fragment['building'].setdefault('fixtures', []).extend(deepcopy(incoming['fixtures']))
        if incoming.get('porch'):
            fragment['building']['porches'].append(deepcopy(incoming['porch']))
            fragment['building'].setdefault('porch', deepcopy(incoming['porch']))
        for key in ('sections', 'extensions'):
            fragment['building']['roof'][key].extend(deepcopy(incoming.get('roof', {}).get(key, [])))
        fragment['pages'].extend(deepcopy(part.get('pages', [])))
        for key, value in part.get('checks', {}).items():
            if key == 'heights':
                fragment['checks'].setdefault(key, []).extend(deepcopy(value))
            else:
                fragment['checks'][key] = deepcopy(value)
        fragment['notes'].extend(part.get('notes', []))
        house, first_failed = _draft_preview(build, step, fragment)
        level = next((l for l in house['levels'] if l['id'] == scope), None)
        if first_failed or (scope != 'roof' and level is None):
            return fragment, problems, reads, True
        settled = {key: deepcopy([p for p in house[key] if p.get('state') != 'ghost'
                                  and (key != 'walls' or p.get('exterior'))])
                   for key in settled}
        with twin_store.LIFECYCLE, _LOCK:
            if _live(build, ticket):
                _spend(build)
                _save(build)
    return fragment, problems, reads, False


def _draft_roof_issues(draft, covered=()):
    # Normalize a private copy, retaining read ids for located warnings.
    try:
        draft = deepcopy(draft)
        _resolve_drawn_dormers(draft.get('roof', {}).get('sections', []))
        plan, _ = twin_plan.normalize({'units': 'ft', 'buildings': [draft]})
        return twin_roof_issues.roof_issues(plan['buildings'][0], covered=covered)
    except Exception:
        # Advisory warnings must never prevent the roof read or settlement.
        return []


def _rect_gap(a, b):
    return sum(max(0, a[i] - b[i + 2], b[i] - a[i + 2]) for i in (0, 1))


def _rect_contact(a, b):
    """Shared length on both axes, so a long common edge beats a corner."""
    return sum(max(0, min(a[i + 2], b[i + 2]) - max(a[i], b[i])) for i in (0, 1))


def _roof_overlap(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def _remap_roof_attachments(openings, extensions, sources, targets):
    """Move attachments by their physical edge, never by roof area alone."""
    sources = {s['id']: s for s in sources}
    target_ids = {s['id'] for s in targets}
    for opening in openings:
        source = sources.get(opening.get('section'))
        if not source or (source['id'] in target_ids and source.get('state') != 'ghost') or 'gable' not in opening:
            continue
        along = 0 if source['ridge'] == 'x' else 1
        across = 1 - along
        point = [0, 0]
        point[along] = source['rect'][along + (0 if opening['gable'] == 'front' else 2)]
        # Older draft replies used x even for the span of a ridge-x gable.
        # Read that coordinate before rewriting it to the canonical axis.
        point[across] = opening.get('y' if across else 'x', opening.get('x' if across else 'y'))
        if point[across] is None:
            continue
        centre = frame_point(source, point)
        identity = source.get('drawn_gable', source['id'])
        source_angle = (source.get('roof_frame') or {}).get('angle', 0)
        matches = []
        for target in targets:
            if (_roof_overlap(source['rect'], target['rect']) <= 0
                    or target.get('state') == 'ghost'
                    or target['kind'] not in ('gable', 'hip')
                    or (source.get('level') and target.get('level') and source['level'] != target['level'])):
                continue
            drawn = target.get('drawn_gable') == identity
            axis = 0 if target['ridge'] == 'x' else 1
            span = 1 - axis
            projected = frame_point(target, centre, inverse=True)
            target_angle = (target.get('roof_frame') or {}).get('angle', 0)
            same_axis = axis == along and math.isclose(source_angle, target_angle, rel_tol=0, abs_tol=1e-6)
            for end, gable in enumerate(('front', 'rear')):
                if same_axis and gable != opening['gable']:
                    continue
                style = target.get('ends', {}).get(f'{target["ridge"]}{end}', target['kind'])
                distance = abs(projected[axis] - target['rect'][axis + 2 * end])
                if style not in ('gable', 'clip') or distance > (3 if drawn and axis == along else 1) + 1e-6:
                    continue
                candidate = {**opening, 'section': target['id'], 'gable': gable}
                candidate.pop('x' if span else 'y', None)
                candidate['y' if span else 'x'] = projected[span]
                plate_delta = source['plate'] - target['plate']
                if not opening.get('src', {}).get('person'):
                    candidate.update(sill=opening['sill'] + plate_delta, head=opening['head'] + plate_delta)
                if twin_plan._opening_error(candidate, {}, {target['id']: target}) is None:
                    rank = (not drawn, axis != along, distance, abs(plate_delta))
                    matches.append((rank, candidate))
        matches.sort(key=lambda match: match[0])
        ambiguous = (len(matches) > 1 and matches[0][0][:2] == matches[1][0][:2]
                     and all(abs(a - b) <= .1 for a, b in zip(matches[0][0][2:], matches[1][0][2:])))
        if matches and not ambiguous:
            candidate = matches[0][1]
            opening.pop('x' if 'y' in candidate else 'y', None)
            opening.update(candidate)
        else:
            why = ('This window fits more than one gable on the new roof; please place it.' if ambiguous
                   else 'This window has no matching gable on the new roof; please place it.')
            opening.update(state='ghost', position=centre, why=why)
    for extension in extensions:
        source = sources.get(extension.get('section'))
        if not source or (source['id'] in target_ids and source.get('state') != 'ghost'):
            continue
        candidates = [s for s in targets if s.get('state') != 'ghost'
                      and _roof_overlap(source['rect'], s['rect']) > 0]
        if extension.get('kind') == 'awning':
            # The read awning hangs on this section's front edge. A carrier
            # must cover its complete span on that same edge.
            candidates = [s for s in candidates if abs(s['rect'][1] - source['rect'][1]) <= 1
                          and s['rect'][0] <= extension['x0'] and s['rect'][2] >= extension['x1']]
        if candidates:
            target = max(candidates, key=lambda s: _roof_overlap(source['rect'], s['rect']))
            extension['section'] = target['id']
        else:
            extension.update(state='ghost', position=[(source['rect'][0] + source['rect'][2]) / 2,
                                                       source['rect'][1]],
                             why='This roof extension has no matching roof edge; please place it.')


def _roof_observations(raw, context):
    """Combine per-photo side reports before deriving any roof form.

    Ordinary sides are single reports. A side seen differently in multiple
    photos can carry a list; validate each report through the shipped parser.
    """
    answer = deepcopy(raw)
    if not isinstance(answer, dict) or not isinstance(answer.get('blocks'), dict):
        return twin_reads.parse('roof_observe', answer, context)
    conflicts = []
    for bid, block in answer.get('blocks', {}).items():
        if not isinstance(block, dict) or not isinstance(block.get('sides'), dict):
            continue
        for side, reports in block.get('sides', {}).items():
            if not isinstance(reports, list):
                continue
            valid = []
            for report in reports:
                parsed, _ = twin_reads.parse('roof_observe', {
                    'blocks': {bid: {'sides': {side: report}}}}, context)
                value = parsed.get('blocks', {}).get(bid, {}).get('sides', {}).get(side)
                if value:
                    valid.append(value)
            seen = [r for r in valid if r['kind'] != 'hidden']
            if len({r['kind'] for r in seen}) > 1:
                conflicts.append((bid, side))
            block['sides'][side] = (seen or valid or [{'kind': 'hidden'}])[0]
    parsed, problems = twin_reads.parse('roof_observe', answer, context)
    if not twin_reads._usable('roof_observe', parsed, problems):
        return parsed, problems
    for bid, side in conflicts:
        parsed.setdefault('blocks', {}).setdefault(bid, {}).setdefault('sides', {})[side] = {'kind': 'conflict'}
    return parsed, problems


def _roof_photo_selection(mapped, limit=PHOTO_BATCH_LIMIT):
    """Greedily cover new block sides, with stable ties and unrelated photos last."""
    if len(mapped) <= limit:
        return list(range(len(mapped)))
    remaining, chosen, covered = set(range(len(mapped))), [], set()
    coverage = [{(b['id'], side) for b in item['fragment'].get('blocks', []) for side in b['sides']}
                if item['fragment'].get('from_side') != 'none' else set()
                for item in mapped]
    while remaining and len(chosen) < limit:
        index = min(remaining, key=lambda i: (-len(coverage[i] - covered), -len(coverage[i]), i))
        chosen.append(index)
        covered.update(coverage[index])
        remaining.remove(index)
    return sorted(chosen)


def _roof_evidence(block, sections, porch_roof, *, photos):
    rect = block['rect']
    candidates = [s for s in sections if not is_supported(s) and not porch_roof(s)
                  and twin_roof_derive._number(s.get('plate'), None) is not None
                  and not isinstance(s.get('dormer_of'), str)
                  and _roof_overlap(rect, s['rect']) > 0]
    # A neighbouring roof can overlap this block in plan, particularly
    # where a lower roof extends under an upper roof to form a valley.
    same_roof = [s for s in candidates
                 if abs(s['plate'] - block['plate']) <= _SAME_ROOF_PLATE_TOLERANCE
                 and _roof_overlap(rect, s['rect']) >= _SAME_ROOF_MIN_OVERLAP * max(
                     _roof_overlap(rect, rect), _roof_overlap(s['rect'], s['rect']))]
    source = max(same_roof or candidates,
                 key=lambda s: (_roof_overlap(rect, s['rect']),
                                -abs(s['plate'] - block['plate'])), default=None)
    fields = ('ridge', 'pitch', 'pitch_source', 'pitches')
    if same_roof:
        fields += ('kind', 'ends', 'low_side', 'gambrel')
    plan = {k: deepcopy(source[k]) for k in fields if k in source} if source else {}
    if plan.get('pitch_source') == 'photos' and not photos:
        plan['pitch_source'] = 'default'
    plan['dormers'] = deepcopy(source.get('dormers', [])) if source else []
    if same_roof and source['kind'] in ('gable', 'hip'):
        plan['drawn_gable'] = source.get('drawn_gable', source['id'])
    if source and source.get('ridge') in ('x', 'y'):
        for section in sections:
            if (section is source or section.get('kind') != 'gable' or is_supported(section)
                    or twin_roof_derive._number(section.get('plate'), None) is None
                    or section.get('ridge') == source['ridge'] or porch_roof(section)):
                continue
            parent_id = section.get('dormer_of')
            explicit = parent_id == source['id']
            if isinstance(parent_id, str) and not explicit:
                continue
            r = section['rect']
            overlap = _roof_overlap(rect, r)
            if overlap <= 0 or overlap >= _roof_overlap(rect, source['rect']) / 2:
                continue
            along = 0 if source['ridge'] == 'x' else 1
            across = 1 - along
            front = r[across] + r[across + 2] < rect[across] + rect[across + 2]
            eave = rect[across if front else across + 2]
            shares_eave = r[across] - .5 <= eave <= r[across + 2] + .5
            same_plate = abs(section['plate'] - source['plate']) < .5
            # A lower cross gable needs a junction at the raised roof's
            # eave. A neighbouring wing merely touching it has no overlap.
            if not explicit and (overlap < _roof_overlap(r, r) / 2
                                 or not (same_plate or shares_eave and section['plate'] < source['plate'])):
                continue
            side = (('front' if front else 'rear') if along == 0 else ('left' if front else 'right'))
            plan['dormers'].append(dict(side=side, centre=section.get('centre', (r[along] + r[along + 2]) / 2),
                                        width=section.get('span', r[along + 2] - r[along]),
                                        drawn_gable=section.get('drawn_gable', section['id']),
                                        level=section.get('level'), plate=section['plate'] if not same_plate else None,
                                        **{k: deepcopy(section[k]) for k in ('pitch', 'pitch_source', 'pitches')
                                           if k in section and section.get('pitch_source') in ('drawn', 'elevation')},
                                        edge=r[across if front else across + 2]))
    return plan


def _block_roof_evidence(blocks, sections, porch_roof, *, photos):
    return {block['id']: _roof_evidence(block, sections, porch_roof, photos=photos) for block in blocks}


def _roof_section_blocks_merge(section, rect, *, use_block=False):
    if section.get('dormer_of'):
        return False
    own = (section.get('block') if use_block else None) or ownership_rect(section)
    return all(min(own[i + 2], rect[i + 2]) - max(own[i], rect[i]) >= .5 for i in (0, 1))


def _roof_photo_blocks(blocks, observations, evidence, choices, protected):
    result = []
    for block in blocks:
        obs, plan = observations.get(block['id'], {}), evidence[block['id']]
        kinds = {side: obs.get('sides', {}).get(side, {}).get('kind', 'hidden')
                 for side in twin_roof_derive._SIDES}
        ends = dict(plan.get('ends', {}))
        source = plan.get('pitch_source')
        form_evidence = twin_roof_derive.has_drawn_roof_form(plan)
        if form_evidence and plan.get('kind') in ('gable', 'hip') and plan.get('ridge'):
            for i in (0, 1):
                ends.setdefault(plan['ridge'] + str(i), plan['kind'])
        ridge, _ = twin_roof_derive.ridge_direction(block['rect'], kinds, plan, ends)
        profile = {**block, 'ridge': ridge, 'plan_ridge': plan.get('ridge'),
                   'plan_kind': plan.get('kind'), 'plan_ends': ends, 'plan_gambrel': plan.get('gambrel'),
                   'plan_form_evidence': form_evidence,
                   'protected': (any(_roof_overlap(block['rect'], item['rect']) > 0 for item in choices)
                                 or any(_roof_section_blocks_merge(section, block['rect']) for section in protected))}
        if low := obs.get('low_side') or plan.get('low_side'):
            profile['low_side'] = low
            profile['guessed_shed'] = not obs.get('low_side') and not form_evidence
        profile['pitch'], _ = twin_roof_derive.pitch_from_evidence(
            'shed' if profile.get('low_side') else plan.get('kind', 'gable'),
            drawn=plan.get('pitch') if source in (None, 'drawn') else None,
            elevation=plan.get('pitch') if source == 'elevation' else None,
            photos=obs.get('pitch', plan.get('pitch') if source == 'photos' else None))
        if source in (None, 'drawn', 'elevation') and 'pitch' in plan:
            profile['plan_pitch'] = plan['pitch']
            profile['plan_pitches'] = plan.get('pitches', {})
        result.append(profile)
    return result


def _outer_roof_members(block, members, side):
    end = twin_roof_derive._SIDES[side]
    axis = (end[0] == 'y')
    edge = axis + 2 * int(end[1])
    return sorted((item for item in members if abs(item['rect'][edge] - block['rect'][edge]) <= 1.5),
                  key=lambda item: item['rect'][3 - axis] - item['rect'][1 - axis], reverse=True)


def _span_observation(span, members, observations):
    sides = {}
    for side in twin_roof_derive._SIDES:
        for member in _outer_roof_members(span, members, side):
            observed = observations.get(member['id'], {}).get('sides', {}).get(side)
            if observed and observed['kind'] != 'hidden':
                sides[side] = observed
                break
    return {'sides': sides}


def _estimated_roof_spans(blocks, observations, evidence, choices, protected, measurements,
                          source_sections, house, floors, occupied):
    by_id = {b['id']: b for b in blocks}
    contrary = [set(ids) for ids in measurements.get('contrary_spans', [])]
    if 'contrary_spans' not in measurements:
        contrary.extend({key} for key in measurements.get('blocks', {})
                        if key not in {s['id'] for s in measurements.get('merges', [])})
    breaks = [set(ids) for ids in measurements.get('breaks', [])]

    def obstructed(rect, owner=None, core=None):
        def owns(block):
            return (owner is not None and block
                    and max(abs(a - b) for a, b in zip(block, owner.get('block') or owner['rect'])) <= 1)

        # Block owners share the widened strips with the wing. A freehand
        # roof can claim that space itself, so test its full drawn footprint.
        return (any(not owns(c['rect']) and _roof_overlap(c['rect'], core or rect) > 0 for c in choices)
                or any(not owns(s.get('block')) and _roof_section_blocks_merge(
                    s, core if core is not None and s.get('block') else rect, use_block=core is not None)
                       for s in protected))

    for span in measurements.get('unmeasured_spans', []):
        if (occupied.intersection(span['members']) or obstructed(span['rect'])
                or not all(key in by_id for key in span['members'])):
            continue
        members = [by_id[key] for key in span['members']]
        upper = [b for b in members if b['storey'] == 'upper']
        guarded = members if span.get('gable_span') else upper
        # A printed roof can sit a little off the walls or cover only part of its block.
        reach, share = (_SAME_ROOF_PLATE_TOLERANCE, .5) if span.get('gable_span') else (1, .8)
        apart = [s for s in source_sections if not span.get('gable_span') or twin_roof_derive.has_drawn_roof_form(s)]
        if span.get('gable_span'):
            whole = [s for s in apart if (plate := twin_roof_derive._number(s.get('plate'), None)) is not None
                     and all(abs(plate - b['plate']) <= reach and twin_wing_roofs.covers(s, b, .8) for b in members)]
            if whole:
                # The drawing shows one roof here too, perhaps a little short of the walls. Only another
                # printed roof along the same ridge keeps the blocks apart; a cross gable does not.
                apart = [s for s in apart if s not in whole and s.get('ridge') == span['ridge']]
        if any((plate := twin_roof_derive._number(s.get('plate'), None)) is not None
               and abs(plate - b['plate']) <= reach and twin_wing_roofs.covers(s, b, share)
               for b in guarded for s in apart):
            continue
        plans = _merged_roof_evidence(
            [span], blocks, evidence, source_sections, lambda _: False, True, {span['id']})
        # Guessed hips on the separate blocks do not establish the ends of
        # the shared roof. Observed and explicitly drawn ends still apply.
        plan = plans[span['id']]
        if not twin_roof_derive.has_drawn_roof_form(plan):
            plan.pop('kind', None)
        obs = {span['id']: _span_observation(span, members, observations)}
        if span.get('gable_span'):
            obs[span['id']]['pitch'] = span['pitch']
        roofs, _ = twin_roof_derive.derive_roof([span], obs, plans, [])
        section = roofs[0]
        if (section['kind'] in ('gable', 'hip') and twin_wing_roofs.clears(section, members, floors)
                and not any(twin_wing_roofs.opening_above(section, b, house, floors) for b in upper)
                and not twin_roof_photos.contradicts_span(span, members, measurements, floors, section=section)):
            yield {**span, 'wing_profile': twin_wing_roofs.profile(section),
                   **({} if span.get('gable_span') else {'wing_flag': twin_wing_roofs.PHOTO_FLAG})}

    neighbours = None
    for span, members, source in twin_wing_roofs.draft_spans(blocks, source_sections):
        ids = set(span['members'])
        if occupied & ids:
            continue
        source_pitch = source.get('pitch_source')
        pitch = twin_roof_derive._number(source.get('pitch'), None)
        if source_pitch is None and pitch is not None:
            pitch, provenance = twin_roof_derive._pitch(pitch), 'drawn'
        else:
            seen = observations.get(span['id'], {}).get('pitch')
            pitch, provenance = twin_roof_derive.pitch_from_evidence(
                source['kind'], drawn=pitch if source_pitch == 'drawn' else None,
                elevation=pitch if source_pitch == 'elevation' else None,
                photos=seen or (pitch if source_pitch == 'photos' else None))
        section = {**span, **twin_wing_roofs.profile(source), 'pitch': pitch, 'pitch_source': provenance}
        if twin_wing_roofs.clears(section, members, floors):
            if (not obstructed(span['rect']) and not any(ids >= other for other in contrary)
                    and not any(twin_wing_roofs.opening_above(section, b, house, floors)
                                for b in members if b['storey'] == 'upper')
                    and not twin_roof_photos.contradicts_span(span, members, measurements, floors, section=section)):
                yield {**span, 'wing_profile': twin_wing_roofs.profile(section),
                       'wing_flag': twin_wing_roofs.DRAFT_FLAG}
            continue
        if neighbours is None:
            roofs, _ = twin_roof_derive.derive_roof(blocks, observations, evidence, choices, measurements)
            neighbours = dict(zip(by_id, roofs))
        sides = _span_observation(span, members, observations)['sides']
        widened = twin_wing_roofs.widen(span, members, section, blocks, neighbours, house, floors, measurements, sides,
                                       [*(s for s in protected if s.get('block') and not s.get('dormer_of')), *choices])
        if widened:
            owner = widened.pop('wing_owner', None)
            if (not obstructed(widened['rect'], owner, core=span['rect'])
                    and (owner or not any(ids >= other for other in contrary + breaks))):
                yield widened


def _merge_photo_roofs(blocks, observations, choices, protected, measurements, evidence, *, floors,
                       dormer_parents=(), source_sections=(), house=None):
    by_id = {block['id']: block for block in blocks}
    photo_spans = (measurements or {}).get('merges', [])
    spans = [(span, True) for span in photo_spans]
    saved = [(s, s['block'], True) for s in protected if s.get('block') and not s.get('dormer_of')]
    candidates = [*saved, *((c, c['rect'], False) for c in choices),
                  *((parent, parent['rect'], False) for parent in dormer_parents)]
    contrary_spans = [set(span) for span in (measurements or {}).get('contrary_spans', [])]
    if measurements and 'contrary_spans' not in measurements:
        # Older results still identify individually measured blocks.
        single_measurements = set(measurements.get('blocks', {})) - {span['id'] for span in photo_spans}
        contrary_spans.extend({key} for key in single_measurements)
    for choice, rect, person_section in candidates:
        saved_parent = any(choice is parent for parent in dormer_parents)
        if any(max(abs(a - b) for a, b in zip(rect, block['rect'])) <= 1 for block in blocks):
            continue
        members = [block for block in blocks if all(rect[i] - 1 <= block['rect'][i]
                   and block['rect'][i + 2] <= rect[i + 2] + 1 for i in (0, 1))]
        if len(members) < 2:
            continue
        member_ids = {b['id'] for b in members}
        if saved_parent and any(span <= member_ids for span in contrary_spans):
            continue
        if any(other is not choice and max(abs(a - b) for a, b in zip(other['rect'], member['rect'])) <= 1
               for other in choices for member in members):
            continue
        if any(section is not choice and _roof_section_blocks_merge(section, member['rect'])
               for section in protected for member in members):
            continue
        kind = choice.get('kind')
        pitch = twin_roof_derive._number(choice.get('pitch'), 0)
        if kind not in ('gable', 'hip', 'shed', 'flat') or (kind != 'flat' and pitch <= 0):
            continue
        # A saved choice carries the prior union dimensions through refits
        # and regenerations that have no usable photo span.
        largest = max(members, key=lambda b: _roof_overlap(b['rect'], b['rect']))
        obs = observations.get(largest['id'], {})
        plan = evidence.get(largest['id'], {})
        kinds = {side: obs.get('sides', {}).get(side, {}).get('kind', 'hidden')
                 for side in twin_roof_derive._SIDES}
        ridge, _ = twin_roof_derive.ridge_direction(largest['rect'], kinds, plan, plan.get('ends', {}))
        if choice.get('ridge') in ('x', 'y'):
            ridge = choice['ridge']
        low_side = choice.get('low_side') or ('y0' if ridge == 'x' else 'x0')
        if kind == 'shed':
            ridge = 'y' if low_side.startswith('x') else 'x'
        span = twin_roof_photos.span_block(members, blocks, ridge=ridge)
        if span is None or max(abs(a - b) for a, b in zip(rect, span['rect'])) > 1:
            continue
        section = {**span, **choice, 'rect': span['rect'], 'level': span['level'], 'ridge': ridge,
                   'pitch': twin_roof_derive._pitch(pitch) if kind in ('gable', 'hip') else pitch,
                   'low_side': low_side}
        clears = twin_roof_photos.clears_upper_floor(section, members, floors)
        owns_span = person_section and all(abs(a - b) <= 1 for a, b in zip(choice['rect'], span['rect']))
        if (clears or owns_span or
                twin_roof_photos.clears_upper_floor(section, members, floors, allowance=section['pitch'] / 12)):
            if saved_parent:
                span['carried_pitch'] = (section['pitch'], choice.get('pitch_source', 'default'))
                # A smaller measured span can describe only the visible part.
                # Give a full measurement first place, and keep the saved roof
                # ahead of smaller spans that did not contradict it.
                index = next((i for i, (other, _) in enumerate(spans)
                              if other in photo_spans and set(other['members']) < member_ids), len(spans))
                spans.insert(index, (span, clears))
            else:
                spans.append((span, clears))
    replaced, merged, covered = set(), {}, []
    estimated = _estimated_roof_spans(blocks, observations, evidence, choices, protected,
                                     measurements or {}, source_sections, house or {}, floors, replaced)
    original_observations = observations
    for span, clears in chain(spans, ((span, span.get('wing_clears', True)) for span in estimated)):
        if replaced.intersection(span['members']):
            continue
        members = [by_id[key] for key in span['members']]
        if observations is original_observations:
            observations = deepcopy(observations)
        if any(member['id'] in original_observations for member in members):
            observations[span['id']] = _span_observation(span, members, original_observations)
        replaced.update(span['members'])
        merged[span['id']] = span
        if clears:
            covered.extend((f"roof-{span['id']}", member['level'], member['rect']) for member in members
                           if member['level'] != span['level'])
    if not merged:
        return blocks, observations, covered
    return [merged.get(b['id'], b) for b in blocks if b['id'] not in replaced or b['id'] in merged], observations, covered


def _merged_roof_evidence(blocks, original, evidence, sections, porch_roof, photos, measured_spans):
    result = _block_roof_evidence(blocks, sections, porch_roof, photos=photos)
    by_id = {block['id']: block for block in original}
    for block in blocks:
        if not block.get('members'):
            continue
        members = [by_id[key] for key in block['members']]
        plan = result[block['id']]
        plan.pop('low_side', None)
        if plan.get('pitch_source') in ('default', 'photos') and plan.get('kind') in ('shed', 'flat'):
            plan.pop('kind')
        measured = block['id'] in measured_spans and not block.get('carried_pitch')
        if measured and not twin_roof_derive.has_drawn_roof_form(plan):
            plan.pop('ends', None)
        plan['ridge'] = block['ridge']
        for side, end in twin_roof_derive._SIDES.items():
            outer = _outer_roof_members(block, members, side)
            for member in outer:
                drawn = evidence[member['id']]
                if end in drawn.get('ends', {}) and (not measured or twin_roof_derive.has_drawn_roof_form(drawn)):
                    plan.setdefault('ends', {})[end] = drawn['ends'][end]
                    break
            for member in outer:
                for dormer in evidence[member['id']].get('dormers', []):
                    if dormer['side'] == side and dormer not in plan['dormers']:
                        plan['dormers'].append(dormer)
        explicit = next((evidence[member['id']] for member in members
                         if 'pitch' in evidence[member['id']]
                         and evidence[member['id']].get('pitch_source') in (None, 'drawn', 'elevation')), None)
        if explicit:
            plan.update(pitch=explicit['pitch'], pitch_source=explicit.get('pitch_source') or 'drawn')
    return result


def _roof_measure_images(diagram, photos, overlays, indices):
    images = [diagram, *photos, *overlays]
    size = sum(len(image['b64']) for image in images)
    count = len(overlays)
    while count and size > twin_draft.MAX_REQUEST_B64:
        size -= len(images.pop()['b64'])
        count -= 1
    return images, indices[:count]


def _gable_cameras(progress, geometry):
    """Gable photos use selection positions; facade photos use all-photo indices."""
    state = progress['roof_read']
    facade = {p['photo']: p for p in progress.get('facade_solve', {}).get('photos', []) if p.get('used')}
    rows = {p['photo']: p for p in state['reply']['fragment'].get('photos', [])}
    refs = {o['id']: o for o in geometry['openings']}
    cameras = {}
    for position, index in enumerate(state['indices']):
        camera = twin_roof_gables.camera(facade.get(index))
        if camera is None:
            try:
                solved = twin_roof_photos._roof_camera(refs,
                    progress.get('porch_opening_marks', {}).get(str(index), []),
                    rows.get(position, {}).get('openings', []), state['sizes'][position], geometry['ground'])
                camera = twin_roof_gables.camera(roof_camera=solved)
            except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                raise
            except Exception:
                continue  # One unsolved photo cannot discard the other views.
        if camera is not None:
            cameras[position] = camera
    return cameras


def _facade_protected(house, tombstones):
    """Snapshot hand ownership before the provisional merge assigns read ids."""
    levels = {l['id']: deepcopy(l) for l in house.get('levels', []) if l.get('src', {}).get('person')}
    walls = {w['id']: w for w in house.get('walls', [])}
    openings = []
    for o in house.get('openings', []):
        w = walls.get(o.get('wall'))
        if w and o.get('src', {}).get('person'):
            geometry = [_geometry(o, 'opening', house)]
            if o.get('read_geometry'):
                geometry.append(deepcopy(o['read_geometry']))
            openings.append({'id': o['id'], 'kind': o['kind'], 'level': w['level'], 'geometry': geometry,
                             **({'wall_geometry': deepcopy(w['read_geometry'])} if w.get('read_geometry') else {})})
    for stone in tombstones:
        if stone['kind']=='opening' and stone.get('building') in (None, house.get('id')):
            openings.append({'kind': stone.get('opening_kind', 'window'), 'deleted': True,
                             'level': stone['level'], 'geometry': [deepcopy(stone['geometry']),
                             deepcopy(stone.get('read_geometry') or stone['geometry'])]})
    return {'levels': levels, 'openings': openings}


def _read_roof_blocks(build, step, reader, ticket, result):
    """Cache paid observations separately; publish only the complete derived roof."""
    context = result['context']
    draft = result['fragment'].get('building', {})
    progress = result.setdefault('roof_blocks', {'maps': []})
    # A retry restores the geometry from before roof derivation. Derived sections
    # must not become printed evidence or remap attachments onto themselves.
    geometry_fields = ('roof', 'openings')
    if 'source_geometry' in progress:
        for key in geometry_fields:
            draft.pop(key, None)
        draft.update(deepcopy(progress['source_geometry']))
    else:
        progress['source_geometry'] = {key: deepcopy(draft[key]) for key in geometry_fields if key in draft}
    if 'facade_source' in progress:
        twin_facade_apply.restore(result['fragment'], progress['facade_source'])
        result['fragment'].pop('_facade_source', None)
    progress.pop('derive_error', None)
    covered = []
    result['roof_blocks_pending'] = True
    if _cache_result(build, step, ticket, result) is None:
        return None
    try:
        photo_sources = [(source, image) for source in build['inputs'].get('photos', [])
                         for image in twin_store.source_images(source)]
        photos = [image for _, image in photo_sources]

        def read(kind, read_images, ctx, *, height_read=None):
            with twin_store.LIFECYCLE, _LOCK:
                if not _live(build, ticket):
                    return None
            twin_cost.require_clear()
            finished = threading.Event()
            mode = kind if kind in ('heights', *twin_reads.PHOTO_MEASURES) else 'roof_observe'
            pulse = _start_draft_heartbeat(build, step, ticket, context, finished, mode)
            try:
                options = {'height_read': height_read} if height_read is not None else {}
                raw = _read(build, step, reader, ticket, kind, read_images, ctx, checkpoint_checked=True, **options)
                if kind in twin_reads.PHOTO_MEASURES and isinstance(raw, dict) and raw.get('skipped'):
                    return {'skipped': True}
                if isinstance(raw, dict) and raw.get('error'):
                    raise _ReadError(raw['error'])
                fragment, problems = (_roof_observations(raw, ctx) if kind == 'roof_observe'
                                      else twin_reads.parse(kind, raw, ctx))
                if not twin_reads._usable(kind, fragment, problems):
                    raise _ReadError('; '.join(problems) or 'No usable photo observations.')
                if kind in ('heights', *twin_reads.PHOTO_MEASURES) and isinstance(raw, dict):
                    problems = [*(raw.get('problems') or []), *problems]
                return {'fragment': fragment, 'problems': problems, 'reply': raw}
            finally:
                finished.set()
                pulse.join()

        def photo_error(exc):
            error = re.sub(r'sk-[A-Za-z0-9_-]{10,}', '[redacted]', str(exc))
            return re.sub(r'(\b(?:key|token)=)[^&\s]+', r'\1[redacted]', error, flags=re.I)

        def log_photo_failure(message, exc):
            with twin_store.LIFECYCLE, _LOCK:
                if _live(build, ticket):
                    _event(build, 'log', step=step['id'], text=f'{message} {photo_error(exc)}')
                    _save(build)

        if photos and not progress.get('heights', {}).get('fragment'):
            progress.pop('heights', None)  # Old caches may contain a failed read.
            height_photos, sizes, photo_indices = [], [], []
            for index, photo in enumerate(photos):
                try:
                    with Image.open(BytesIO(base64.b64decode(photo['b64'], validate=True))) as raster:
                        raster.load()
                        size = list(raster.size)
                except Exception as exc:
                    log_photo_failure(f'Skipped photo {index + 1} for heights.', exc)
                    continue
                height_photos.append(photo)
                sizes.append(size)
                photo_indices.append(index)
                if len(height_photos) == PHOTO_BATCH_LIMIT:
                    break
        else:
            height_photos = []
        if height_photos:
            try:
                levels = sorted(draft['levels'], key=lambda l: l['elevation'])
                openings, _ = _height_openings(draft)
                height_context = {'building': deepcopy(context['building']), 'photo_count': len(height_photos),
                                  'photo_sizes': sizes, 'openings': openings,
                                  'levels': [{'id': l['id'], 'name': l['name']} for l in levels]}
                saved = progress.get('height_reads', [])
                if len(saved) >= _HEIGHT_READ_LIMIT and not any('fragment' in reply for reply in saved):
                    progress.pop('height_reads')
                replies = progress.setdefault('height_reads', [])
                while len(replies) < _HEIGHT_READ_LIMIT:
                    if len(replies) == 2 and _height_reads_agree(draft, replies, levels[0]['id']):
                        break
                    try:
                        reply = read('heights', height_photos, height_context, height_read=len(replies))
                        if reply is None:
                            return None
                        if reply['reply'].get('legacy_heights_end'):
                            # A replay made before repeat reads keeps its original evidence.
                            break
                        for key in ('photos', 'unsupported'):
                            for row in reply['fragment'].get(key, []):
                                row['photo'] = photo_indices[row['photo']]
                    except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                        raise
                    except Exception as exc:
                        reply = {'error': photo_error(exc)}
                    replies.append(reply)
                    if _cache_result(build, step, ticket, result) is None:
                        return None
                    with twin_store.LIFECYCLE, _LOCK:
                        if not _live(build, ticket):
                            return None

                usable = [reply for reply in replies if 'fragment' in reply]
                if usable:
                    for index, reply in enumerate(replies):
                        if 'error' in reply:
                            log_photo_failure(f'Photo height read {index + 1} failed.', reply['error'])
                    updated = deepcopy(result['fragment'])
                    _apply_photo_heights(updated, [reply.get('fragment', {}) for reply in replies])
                    if updated['building']['levels'] != draft['levels']:
                        # A resumed height read can change the diagram used by earlier maps.
                        progress['maps'] = []
                        progress.pop('observe', None)
                        progress.pop('porch_contract', None)
                        progress.pop('roof_contract', None)
                    result['fragment'] = updated
                    draft = updated['building']
                    if 'facade_source' in progress:
                        updated.pop('_facade_source', None)
                        progress['facade_source'] = twin_facade_apply.source(updated)
                        progress.pop('facade_contract', None)
                    if 'openings' in draft:
                        # Roof retries restore this geometry before remapping gable attachments.
                        progress['source_geometry']['openings'] = deepcopy(draft['openings'])
                    # Preserve a usable single fragment for consumers of older caches.
                    progress['heights'] = next((r for r in usable if r['fragment'].get('photos')), usable[0])
                else:
                    errors = dict.fromkeys(reply['error'] for reply in replies)
                    log_photo_failure('Photo heights could not be measured; kept draft heights.', ' '.join(errors))
                    progress.pop('height_reads')
            except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                raise
            except Exception as exc:
                log_photo_failure('Photo heights could not be measured; kept draft heights.', exc)
            if _cache_result(build, step, ticket, result) is None:
                return None

        with twin_store.LIFECYCLE, _LOCK:
            current = deepcopy(twin_store.current())
            stones = deepcopy(twin_store.tombstones())
        original_house = _house(_base(current, build), build)
        protected_house, protected_stones = deepcopy(original_house), deepcopy(stones)
        _migrate_crop_draft(protected_house, draft, step, protected_stones, [])
        facade_protected = _facade_protected(protected_house, protected_stones)
        _, facade_levels = _draft_levels(result['fragment'], _draft_pages(build))
        inverse_levels = {value:key for key,value in facade_levels.items()}
        facade_protected['levels'] = {inverse_levels.get(k,k):v for k,v in facade_protected['levels'].items()}
        for opening in facade_protected['openings']:
            opening['level'] = inverse_levels.get(opening['level'], opening['level'])
        previous_roofs = list(protected_house['roof']['sections'])

        def rebuild_geometry():
            plan = _base(deepcopy(current), build)
            house = _house(plan, build)
            _migrate_crop_draft(house, draft, step, [], [])
            _merge_draft(build, step, result['fragment'], house, tombstones=stones, materials=plan.get('materials', {}))
            normalized, _ = twin_plan.normalize({'units': 'ft', 'buildings': [house]})
            house = normalized['buildings'][0]
            twin_joints.snap(house)
            _check_draft(house)
            blocks = twin_blocks.blocks(house)
            _, remap = _draft_levels(result['fragment'], _draft_pages(build))
            plates = {remap.get(lid, lid): value for (lid, field), value in _drawn_heights(result['fragment']).items()
                      if field == 'plate'}
            for block in blocks:
                if block['level'] in plates:
                    block['plate'] = plates[block['level']]
            return house, blocks, remap

        house, blocks, remap = rebuild_geometry()
        read_context = {'building': deepcopy(context['building']), 'blocks': blocks}
        diagram = ({'mime': 'image/png', 'b64': base64.b64encode(
            twin_blocks.block_diagram(house, blocks)).decode('ascii')} if photos else None)

        observations = {}
        selected = []
        try:
            for photo in photos[len(progress['maps']):]:
                reply = read('photo_map', [diagram, photo], read_context)
                if reply is None:
                    return None
                progress['maps'].append(reply)
                if _cache_result(build, step, ticket, result) is None:
                    return None
            selected = [j for j in _roof_photo_selection(progress['maps'])
                        if progress['maps'][j]['fragment'].get('from_side') != 'none'
                        and progress['maps'][j]['fragment'].get('blocks')]
            if selected:
                photo_map = {i: progress['maps'][j]['fragment'] for i, j in enumerate(selected)}
                if 'observe' not in progress:
                    progress['observe'] = read('roof_observe', [diagram, *[photos[j] for j in selected]],
                                               {**read_context, 'photo_map': photo_map})
                    if progress['observe'] is None or _cache_result(build, step, ticket, result) is None:
                        return None
                observations = progress['observe']['fragment'].get('blocks', {})
        except (twin_cost.CheckpointReached, twin_reads.Cancelled):
            raise
        except Exception as exc:
            progress['error'] = str(exc)
            observations = {}

        facade_indices = [j for j in _roof_photo_selection(progress['maps'])
                          if j < len(photos) and progress['maps'][j]['fragment'].get('from_side') in twin_facade_photos._ANGLES
                          and progress['maps'][j]['fragment'].get('blocks')][:6]
        if facade_indices:
            geometry = twin_facade_photos.contexts(draft)
            if geometry['walls']:
                if progress.get('facade_read_contract') != twin_facade_photos.FACADE_CONTRACT:
                    for key in ('facade_reads', 'facade_solve', 'facade_contract', 'facade_flags'):
                        progress.pop(key, None)
                    progress['facade_read_contract'] = twin_facade_photos.FACADE_CONTRACT
                progress.setdefault('facade_source', twin_facade_apply.source(result['fragment']))
                replies = progress.setdefault('facade_reads', {})
                for index in facade_indices:
                    if str(index) in replies:
                        continue
                    side = progress['maps'][index]['fragment']['from_side']
                    try:
                        png, visible, corners = twin_facade_photos.sketch(geometry, side)
                        if not visible:
                            reply = {'skipped': True}
                        else:
                            with Image.open(BytesIO(base64.b64decode(photos[index]['b64']))) as raster:
                                size = list(raster.size)
                            reply = read('facade_measure', [{'mime':'image/png', 'b64':base64.b64encode(png).decode('ascii')}, photos[index]], {
                                'building': read_context['building'], 'photo': index, 'side': side, 'photo_size': size,
                                'walls': [{k:w[k] for k in ('id','level','from','to')} for w in geometry['walls'] if w['id'] in visible],
                                'corners': corners})
                            if reply is None:
                                return None
                            if not reply.get('skipped'):
                                reply.update(photo=index, side=side, size=size)
                        replies[str(index)] = reply
                    except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                        raise
                    except Exception as exc:
                        replies[str(index)] = {'error': photo_error(exc)}
                        log_photo_failure(f'Facade photo {index+1} could not be measured.', exc)
                    if _cache_result(build, step, ticket, result) is None:
                        return None
                usable = [dict(photo=r['photo'], side=r['side'], size=r['size'], marks=r['fragment'])
                          for _, r in sorted(replies.items()) if 'fragment' in r]
                failed = any('error' in r for r in replies.values())
                if not usable and failed:
                    result['facade_measure_pending'] = True
                    # Only failed photos are retried. Completed/skipped reads survive.
                    progress['facade_reads'] = {k:r for k,r in replies.items() if 'error' not in r}
                else:
                    facade_solve_failed = False
                    result.pop('facade_measure_pending', None)
                    if usable:
                        with twin_store.LIFECYCLE, _LOCK:
                            if not _live(build, ticket):
                                return None
                        try:
                            def check_facade_live():
                                with twin_store.LIFECYCLE, _LOCK:
                                    if not _live(build, ticket):
                                        raise twin_reads.Cancelled('Facade measurement stopped.')
                                twin_cost.require_clear()
                            finished = threading.Event()
                            pulse = _start_draft_heartbeat(build, step, ticket, context, finished, 'facade_measure')
                            try:
                                solved = twin_facade_photos.solve(geometry, usable, check_live=check_facade_live)
                            finally:
                                finished.set()
                                pulse.join(timeout=1)
                            progress['facade_solve'] = solved
                            solved_with_marks = {**solved, 'reads':usable}
                            progress['facade_flags'] = twin_facade_apply.apply(result['fragment'], geometry, solved_with_marks,
                                                                             protected=facade_protected)
                            result['fragment'].pop('_facade_source', None)
                            updated_house, updated_blocks, updated_remap = rebuild_geometry()
                            identity = lambda rows: [(b['id'], b['level'], b['rect']) for b in rows]
                            if identity(updated_blocks) != identity(blocks):
                                twin_facade_apply.restore(result['fragment'], progress['facade_source'])
                                progress['facade_flags'] = []
                                log_photo_failure('Facade measurements changed roof block footprints; kept draft geometry.', '')
                            else:
                                house, blocks = updated_house, updated_blocks
                                remap = updated_remap
                                read_context['blocks'] = blocks
                                progress['source_geometry']['openings'] = deepcopy(draft.get('openings', []))
                        except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                            raise
                        except Exception as exc:
                            twin_facade_apply.restore(result['fragment'], progress['facade_source'])
                            progress['facade_flags'] = []
                            facade_solve_failed = True
                            result['facade_measure_pending'] = True
                            progress.pop('facade_contract', None)
                            log_photo_failure('Facade measurements could not be applied; kept draft geometry.', exc)
                    if not facade_solve_failed:
                        progress['facade_contract'] = twin_facade_photos.FACADE_CONTRACT
                result['fragment'].pop('_facade_source', None)
                if _cache_result(build, step, ticket, result) is None:
                    return None

        if photos and progress.get('porch_contract') != twin_porch_photos.PORCH_CONTRACT:
            progress.pop('porch_measurements', None)
            progress.pop('porch_diagnostics', None)
            progress.pop('porch_opening_marks', None)
            try:
                geometry = twin_porch_photos.contexts(draft)
                porch_context = twin_porch_photos.prompt_context(geometry)
                if porch_context['porches'] and len(porch_context['openings']) >= 2:
                    maps = progress['maps']
                    selected = twin_porch_photos.photo_selection(maps, len(photos), geometry, PHOTO_BATCH_LIMIT)
                    sizes = []
                    for index in selected:
                        with Image.open(BytesIO(base64.b64decode(photos[index]['b64']))) as raster:
                            sizes.append(list(raster.size))
                    reply = read('porch_measure', [photos[j] for j in selected], {
                        **porch_context, 'building': read_context['building'], 'photo_sizes': sizes,
                        'photo_map': {i: maps[j]['fragment'] for i, j in enumerate(selected) if j < len(maps)},
                    })
                    if reply is None:
                        return None
                    if not reply.get('skipped'):
                        def check_live():
                            with twin_store.LIFECYCLE, _LOCK:
                                if not _live(build, ticket):
                                    raise twin_reads.Cancelled('Porch measurement stopped.')

                        measurements, diagnostics = twin_porch_photos.recommendations(
                            geometry, reply['fragment'], photo_sizes=sizes,
                            photo_numbers=[str(index + 1) for index in selected], check_live=check_live)
                        progress['porch_measurements'] = measurements
                        progress['porch_opening_marks'] = {
                            str(selected[row['photo']]): row['openings'] for row in reply['fragment']['photos']}
                        progress['porch_diagnostics'] = {'photos': diagnostics, 'problems': reply['problems'],
                                                        'notes': [m['notes'] for m in measurements]}
                progress['porch_contract'] = twin_porch_photos.PORCH_CONTRACT
                result.pop('porch_measure_pending', None)
            except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                raise
            except Exception as exc:
                result['porch_measure_pending'] = True
                log_photo_failure('Porch photos could not be measured. Kept draft geometry.', exc)
            if _cache_result(build, step, ticket, result) is None:
                return None

        roof = deepcopy(draft.get('roof', {}))
        sections = roof.get('sections', [])

        def porch_roof(section):
            r = section['rect']
            centre = [(r[0] + r[2]) / 2, (r[1] + r[3]) / 2]
            plate = twin_roof_derive._number(section.get('plate'), math.inf)
            return any(_inside(centre, p['polygon']) and plate <= p.get('floor', 0) + 12
                       for p in twin_plan.porches(draft))

        preliminary_evidence = {}
        choices = deepcopy([c for c in twin_plan._roof_entries(house['roof'], 'choices') if not is_supported(c)])
        protected = [s for s in house['roof']['sections']
                     if s.get('src', {}).get('person') and not is_supported(s)]
        # The provisional drawing merge can retire a measured parent before
        # roof blocks are derived. The edited dormer still refers to that roof.
        dormer_parents = [s for s in previous_roofs
                          if not s.get('dormer_of') and not is_supported(s) and s.get('state') != 'ghost'
                          and any(d.get('dormer_of') == s['rect'] for d in protected)]
        original_blocks = blocks
        floors = {level['id']: level['elevation'] for level in house['levels']}
        measurements = None
        if photos:
            try:
                needs_read = progress.get('roof_contract') != twin_roof_photos.ROOF_CONTRACT
                if needs_read:
                    progress.pop('roof_contract', None)
                    progress.pop('roof_read', None)
                    progress.pop('roof_measurements', None)
                    progress.pop('roof_diagnostics', None)
                    progress.pop('gable_read', None)
                    progress.pop('gable_contract', None)
                    progress.pop('gable_measurements', None)
                geometry = twin_roof_photos.contexts(draft, blocks)
                if needs_read:
                    # Use mapped views first, retaining an opening-only fallback
                    # when photo mapping itself could not be completed.
                    indices = _roof_photo_selection(progress['maps']) or list(range(min(PHOTO_BATCH_LIMIT, len(photos))))
                    sizes = []
                    if blocks and len(geometry['openings']) >= 2:
                        selected_photos = [photos[j] for j in indices]
                        for photo in selected_photos:
                            with Image.open(BytesIO(base64.b64decode(photo['b64']))) as raster:
                                sizes.append(list(raster.size))
                        porch_openings = progress.get('porch_opening_marks', {})
                        porch_marks = {i: porch_openings.get(str(j), []) for i, j in enumerate(indices)}
                        overlays, overlay_photos = twin_roof_photos.photo_overlays(
                            geometry, selected_photos, sizes, porch_marks,
                            facade_photos={i: p for i, j in enumerate(indices)
                                           for p in progress.get('facade_solve', {}).get('photos', [])
                                           if p.get('photo') == j and p.get('used')})
                        images, overlay_photos = _roof_measure_images(diagram, selected_photos, overlays, overlay_photos)
                        reply = read('roof_measure', images, {
                            'overlay_photos': overlay_photos,
                            'known_openings': twin_roof_photos.porch_solved(geometry, sizes, porch_marks),
                            **twin_roof_photos.prompt_context(geometry), 'building': read_context['building'],
                            'photo_sizes': sizes, 'photo_map': {
                                i: progress['maps'][j]['fragment'] for i, j in enumerate(indices)
                                if j < len(progress['maps'])},
                        })
                        if reply is None:
                            return None
                        progress['roof_read'] = {'reply': reply, 'indices': indices, 'sizes': sizes}
                    progress['roof_contract'] = twin_roof_photos.ROOF_CONTRACT
                    if _cache_result(build, step, ticket, result) is None:
                        return None
                read_state = progress.get('roof_read')
                if read_state and not read_state['reply'].get('skipped'):
                    readings = read_state['reply']
                    indices = read_state['indices']
                    preliminary_evidence = {
                        b['id']: _roof_evidence(b, sections, porch_roof, photos=True) for b in blocks}
                    geometry['blocks'] = _roof_photo_blocks(
                        blocks, observations, preliminary_evidence, choices, protected)
                    geometry['floors'] = floors

                    def check_live():
                        with twin_store.LIFECYCLE, _LOCK:
                            if not _live(build, ticket):
                                raise twin_reads.Cancelled('Roof measurement stopped.')

                    measurements, diagnostics = twin_roof_photos.recommendations(
                        geometry, readings['fragment'], photo_sizes=read_state['sizes'],
                        photo_numbers=[str(i + 1) for i in indices], check_live=check_live,
                        extra_openings={i: progress.get('porch_opening_marks', {}).get(str(j), [])
                                        for i, j in enumerate(indices)})
                    progress['roof_measurements'] = measurements
                    progress['roof_diagnostics'] = {'photos': diagnostics, 'problems': readings['problems']}
                result.pop('roof_measure_pending', None)
            except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                raise
            except Exception as exc:
                if 'roof_read' not in progress:
                    progress.pop('roof_contract', None)
                progress.pop('roof_measurements', None)
                progress.pop('roof_diagnostics', None)
                result['roof_measure_pending'] = True
                log_photo_failure('Roof photos could not be measured. Kept the estimated roof.', exc)
            if _cache_result(build, step, ticket, result) is None:
                return None

        gable_cameras = None
        read_state = progress.get('roof_read')
        if read_state and not read_state['reply'].get('skipped'):
            try:
                try:
                    gable_cameras = _gable_cameras(
                        progress, twin_roof_photos.contexts(draft, original_blocks))
                except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                    raise
                except Exception as exc:
                    log_photo_failure('Roof cameras could not be solved; keeping all gable crops.', exc)
                if progress.get('gable_contract') != twin_roof_gables.GABLE_CONTRACT:
                    progress.pop('gable_read', None)
                    progress.pop('gable_contract', None)
                    progress.pop('gable_measurements', None)
                    # A failed measurement is retried on resume and may bring a photo's camera:
                    # trace every photo now rather than leave its roof out or buy this read twice.
                    settled = gable_cameras is not None and not (
                        result.get('facade_measure_pending') or result.get('porch_measure_pending'))
                    crops = twin_roof_gables.find_crops(
                        [photos[j] for j in read_state['indices']], read_state['reply']['fragment'],
                        usable=set(gable_cameras) if settled else None)
                    if crops:
                        reply = read('gable_trace', [c['image'] for c in crops], {
                            'building': read_context['building'], 'crops': twin_roof_gables.trace_context(crops)})
                        if reply is None:
                            return None
                        progress['gable_read'] = {'reply': reply, 'crops': [
                            {k: v for k, v in c.items() if k != 'image'} for c in crops]}
                    progress['gable_contract'] = twin_roof_gables.GABLE_CONTRACT
                result.pop('gable_measure_pending', None)
            except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                raise
            except Exception as exc:
                result['gable_measure_pending'] = True
                log_photo_failure('Roof edges could not be traced. Kept the estimated roof.', exc)
            if _cache_result(build, step, ticket, result) is None:
                return None

        if not preliminary_evidence:
            preliminary_evidence = _block_roof_evidence(blocks, sections, porch_roof, photos=bool(photos))
        gable_state = progress.get('gable_read')
        gable_inputs = None
        if gable_state and not gable_state['reply'].get('skipped'):
            try:
                gable_inputs = (
                    twin_roof_gables.trace_edges(gable_state['crops'], gable_state['reply']['fragment']),
                    gable_cameras if gable_cameras is not None else
                    _gable_cameras(progress, twin_roof_photos.contexts(draft, original_blocks)))
                proven = twin_roof_gables.spans(*gable_inputs, original_blocks)
                merged_ids = {key for span in (measurements or {}).get('merges', []) for key in span['members']}
                contrary = [set(pair) for kind in ('contrary_spans', 'breaks')
                            for pair in (measurements or {}).get(kind, [])]
                proven = [{**span, 'gable_span': True} for span in proven
                          if not merged_ids.intersection(span['members'])
                          and not any(pair <= set(span['members']) for pair in contrary)]
                if proven:
                    measurements = {'blocks': {}, 'flags': [], 'merges': [], 'contrary_spans': [],
                                    **(measurements or {}), 'unmeasured_spans': [
                                        *proven, *(measurements or {}).get('unmeasured_spans', [])]}
            except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                raise
            except Exception as exc:
                result['gable_measure_pending'] = True
                log_photo_failure('Roof edges could not be measured. Kept the estimated roof.', exc)
        blocks, observations, covered = _merge_photo_roofs(
            blocks, observations, choices, protected, measurements, preliminary_evidence, floors=floors,
            dormer_parents=dormer_parents, house=house,
            source_sections=[s for s in sections if twin_roof_derive._number(s.get('plate'), None) is not None
                             and not porch_roof(s)
                             and not twin_joints.section_on_porch(house, s)])
        if measurements:
            unresolved = twin_roof_photos.unresolved_spans(
                {**measurements, 'unmeasured_spans': [s for s in measurements.get('unmeasured_spans', [])
                                                     if not s.get('gable_span')]}, original_blocks, blocks)
            if unresolved:
                measurements = {**measurements, 'flags': [*measurements['flags'], *unresolved]}
        draft_levels = {new: old for old, new in reversed(list(remap.items()))}
        covered = [(sid, draft_levels.get(level, level), rect) for sid, level, rect in covered]
        if blocks is original_blocks:
            evidence = preliminary_evidence
        else:
            evidence = _merged_roof_evidence(
                blocks, original_blocks, preliminary_evidence, sections, porch_roof, bool(photos),
                {span['id'] for span in (measurements or {}).get('merges', [])})
        legacy_coverage = []
        for section in protected:
            block_rect = section.get('block')
            if section.get('dormer_of') or (block_rect and not choice_block(section)):
                continue
            if not block_rect and not section.get('read_geometry'):
                continue  # Only a legacy read section can migrate to a choice.
            rect = block_rect or section.get('read_geometry', {}).get('rect') or section['rect']
            block = next((b for b in blocks if max(abs(a - v) for a, v in zip(rect, b['rect'])) <= 1), None)
            if block is None and not block_rect:
                under = [b for b in blocks if _roof_overlap(section['rect'], b['rect']) >=
                         _roof_overlap(b['rect'], b['rect']) / 2]
                block = max(under, key=lambda b: (_roof_overlap(section['rect'], b['rect']), b['id']), default=None)
                if block:
                    legacy_coverage.extend(b['rect'] for b in under)
                    place = twin_roof_derive._place(block, blocks)[4:-5]
                    line = f'Kept your earlier roof over the {place}; please check it.'
                    progress.setdefault('legacy_lines', [])
                    if line not in progress['legacy_lines']:
                        progress['legacy_lines'].append(line)
            if block is None or any(max(abs(a - v) for a, v in zip(c['rect'], block['rect'])) <= 1
                                    for c in choices):
                continue
            choices.append({**{k: deepcopy(section[k]) for k in
                              ('kind', 'ridge', 'ends', 'pitch', 'plate', 'overhang', 'low_side', *CHOICE_FIELDS) if k in section},
                            'rect': deepcopy(block['rect']), 'src': {'person': True}})
        if not measurements or not (measurements['blocks'] or measurements['flags']):
            derived, flags = twin_roof_derive.derive_roof(deepcopy(blocks), deepcopy(observations), deepcopy(evidence), deepcopy(choices))
        else:
            derived, flags = twin_roof_derive.derive_roof(deepcopy(blocks), deepcopy(observations), deepcopy(evidence), deepcopy(choices), deepcopy(measurements))
        if sections and not derived:
            raise ValueError('No roof sections could be derived from the wall blocks.')

        protected_sources = [s for s in sections if not is_supported(s) and any(
            not valley_extended(p, p['rect']) and
            _near_geometry({'rect': s['rect']}, p.get('read_geometry') or {'rect': p['rect']}, 'roof')
            for p in protected)]
        porch_sections = [s for s in sections if not is_supported(s) and twin_joints.section_on_porch(house, s)]
        # Invalid read pieces remain visible as diagnostic ghosts. They must
        # not supply a footprint for new, apparently settled roofs.
        failed_sources = [s for s in sections if not is_supported(s) and any(
            not is_supported(p) and p.get('state') == 'ghost' and _near_geometry(
                {'rect': s['rect']}, p.get('read_geometry') or {'rect': p['rect']}, 'roof')
            for p in house['roof']['sections']) and s not in porch_sections]
        for source in failed_sources:
            why = _PORCH_ROOF_NO_SUPPORT if twin_joints.section_outside_outline(house, source) else _ROOF_NO_BEARING
            source.update(state='ghost', why=why)
        kept = [s for s in sections if is_supported(s) or s.get('src', {}).get('person') or s in protected_sources
                or s in failed_sources or s in porch_sections or porch_roof(s)]
        # Use the person's carrier, including its level and form. Keeping the
        # raw draft carrier here can create a second roof beside a block roof
        # whose level was assigned during derivation.
        kept = [deepcopy(next(p for p in protected if not valley_extended(p, p['rect']) and _near_geometry(
                    {'rect': s['rect']}, p.get('read_geometry') or {'rect': p['rect']}, 'roof')))
                if s in protected_sources else s for s in kept]
        gable_state = progress.get('gable_read')
        if gable_state and not gable_state['reply'].get('skipped'):
            try:
                if gable_inputs is None:
                    raise ValueError('The gable traces and cameras could not be prepared.')
                candidates = derived + kept
                target_blocks = _roof_photo_blocks(blocks, observations, evidence, choices, protected)
                measured_gables = twin_roof_gables.measure(
                    *gable_inputs,
                    twin_roof_gables.targets(candidates, target_blocks))
                progress['gable_measurements'] = measured_gables

                def add_gable_line(section, text):
                    # A porch or other roof from the drawings has no block; file its line with the nearest one.
                    owner = next((b for b in blocks if section.get('block') == b['rect']
                                  or section.get('parent_block_rect') == b['rect']), None)
                    if owner is None and blocks:
                        owner = min(blocks, key=lambda b: (_rect_gap(section['rect'], b['rect']),
                                                           -_rect_contact(section['rect'], b['rect'])))
                        if not _roof_overlap(section['rect'], owner['rect']) > 0:
                            text = 'For the lower roof beside this one: ' + text[0].lower() + text[1:]
                    if owner is None:
                        return
                    previous = next((f for f in flags if f['block'] == owner['id']), None)
                    if previous is None:
                        flags.append({'block': owner['id'], 'text': text})
                    elif text not in previous['text']:
                        previous['text'] += ' ' + text

                if measured_gables['pitches']:
                    final, final_flags = twin_roof_derive.derive_roof(
                        deepcopy(blocks), deepcopy(observations), deepcopy(evidence), deepcopy(choices),
                        deepcopy(measurements), gables={**measured_gables, 'baseline': derived,
                                                       'blocks': original_blocks, 'floors': floors, 'house': house})
                    final_kept, kept_lines = deepcopy(kept), []
                    for section in final_kept:
                        line, _ = twin_roof_derive.apply_gable(section, measured_gables['pitches'].get(section['id']),
                            protected=section in protected_sources or section in failed_sources)
                        if line:
                            kept_lines.append((section, line))
                    derived, flags, kept = final, final_flags, final_kept
                    for section, line in kept_lines:
                        add_gable_line(section, line)
                for flag in measured_gables['flags']:
                    section = next((s for s in candidates if s['id'] == flag['section']), None)
                    if section is None or section in protected_sources or section.get('src', {}).get('person'):
                        continue
                    owner = next((b for b in blocks if section.get('block') == b['rect']
                                  or section.get('parent_block_rect') == b['rect']), None)
                    measured = measured_gables['pitches'].get(flag['section'])
                    if measured:
                        # The slope may have been refused; then the line about its middle value is untrue.
                        now = next((s for s in derived + kept if s['id'] == flag['section']), {})
                        if now.get('pitch_source') != 'photos' or now.get('pitch') != measured['pitch']:
                            continue
                    chosen_pitch = any('pitch' in c and max(abs(a-b) for a, b in zip(
                        c['rect'], section.get('block') or section['rect'])) <= 1 for c in choices)
                    height_pitch = (owner and not section.get('parent_block_rect') and owner['id'] in (measurements or {}).get('blocks', {})
                                    and section.get('pitch_source') == 'photos'
                                    and flag['section'] not in measured_gables['pitches'])
                    # A cross gable found in the photos only borrows its parent's printed slope.
                    printed = section.get('pitch_source') in ('drawn', 'elevation') and not section.get('parent_block_rect')
                    if not measured and (section.get('pitch_source') == 'person' or printed or chosen_pitch or height_pitch):
                        continue
                    add_gable_line(section, flag['text'])
                result.pop('gable_measure_pending', None)
            except (twin_cost.CheckpointReached, twin_reads.Cancelled):
                raise
            except Exception as exc:
                result['gable_measure_pending'] = True
                log_photo_failure('Roof edges could not be measured. Kept the estimated roof.', exc)
        twin_wing_roofs.extend_valleys(blocks, derived, measurements or {}, protected, choices)
        carriers = derived[:len(blocks)]
        legacy_ids = {s['id']: old['id'] for s in carriers for old in protected_sources
                      if _near_geometry({'rect': s['rect']}, {'rect': old['rect']}, 'roof')}
        dropped_blocks = [s['rect'] for s in carriers if s['id'] in legacy_ids or s['rect'] in legacy_coverage]
        derived = [s for s in derived if s['rect'] not in dropped_blocks
                   and s.get('parent_block_rect') not in dropped_blocks]
        roof['sections'] = kept + derived
        openings = deepcopy(draft.get('openings', []))
        _remap_roof_attachments(openings, roof.get('extensions', []),
                               sections, roof['sections'])
        rects = {b['id']: b['rect'] for b in [*original_blocks, *blocks]}
        progress['flags'] = [{**f, 'block_rect': deepcopy(rects[f['block']])} for f in flags]
        roof['choices'] = choices
        roof['flags'] = deepcopy(progress['flags'])
        draft['roof'] = roof
        if 'openings' in draft:
            draft['openings'] = openings
    except (twin_cost.CheckpointReached, twin_reads.Cancelled):
        raise
    except Exception as exc:
        # Derivation is advisory too: retain the unmodified draft on an internal failure.
        progress['derive_error'] = str(exc)
    progress['issues'] = _draft_roof_issues(draft, covered)
    result.pop('roof_blocks_pending', None)
    result.pop('roof_check_pending', None)
    return _cache_result(build, step, ticket, result)


def _obtain_details(build, step, reader, ticket, progress=None):
    kind = step['kind']
    level = step['level']
    base_context = {'building': build['inputs']['building'], 'level': level}
    skip = getattr(reader, 'skip_detail', None)
    if skip and skip(base_context['building']['id'], step):
        return {'fragment': {}, 'problems': [], 'detail_reads': {}, 'skip_detail': True,
                'missing_recordings': True}
    house = _house(twin_store.current(), build)
    replies = progress['detail_pending'] if progress else {}
    failures = progress.get('detail_failures', {}) if progress else {}
    recorded_grid = getattr(reader, 'legacy_tile_grid', None)
    legacy_grid = (progress.get('legacy_tile_grid', True) if progress else
                   bool(kind == 'draft_tiles' and recorded_grid and recorded_grid(base_context['building']['id'], step)))
    review_notes = []

    def read(key, images, context, provenance, legacy_provenance):
        if key not in replies:
            twin_cost.require_clear()
            raw = _read(build, {**step, 'id': key}, reader, ticket, kind, images,
                        {**context, 'detail_coordinates': 'pixels'})
            metadata = raw if isinstance(raw, dict) else {}
            diagnostics = metadata.get('read_diagnostics', [])
            error = metadata.get('error')
            with twin_store.LIFECYCLE, _LOCK:
                if diagnostics and _live(build, ticket):
                    for diagnostic in diagnostics:
                        _event(build, 'log', step=step['id'],
                               text=f"{key}: {diagnostic['error']}\nRaw reply: {diagnostic['raw_reply']!r}")
                    _save(build)
            if error:
                failures[key] = {'error': error, 'read_diagnostics': diagnostics}
            else:
                failures.pop(key, None)
                parsed, problems = twin_reads.parse(kind, raw, context)
                legacy = metadata.get('legacy_detail_coordinates')
                sizes = metadata.get('detail_image_sizes')
                if sizes:
                    if kind == 'draft_tiles':
                        provenance = twin_details.resize_view(provenance, sizes[0])
                    else:
                        provenance = [twin_details.resize_view(view, size)
                                      for view, size in zip(provenance, sizes)]
                elif metadata.get('legacy_detail_raster'):
                    provenance = legacy_provenance()
                if kind == 'draft_tiles' and legacy:
                    provenance = {**provenance, 'coordinates': 'feet'}
                replies[key] = {'fragment': parsed, 'problems': problems, 'provenance': provenance,
                                'coordinates': 'feet' if legacy else 'pixels'}
                if diagnostics:
                    replies[key]['read_diagnostics'] = diagnostics
            pending = {'detail_pending': replies, 'detail_failures': failures, 'legacy_tile_grid': legacy_grid}
            if _cache_result(build, step, ticket, pending) is None:
                raise twin_reads.Cancelled('Read stopped.')
            if error:
                raise _ReadError(f'{key}: {error}', dropped=metadata.get('dropped', False))
        return replies[key]

    if kind == 'draft_tiles':
        walls = [w for w in house['walls'] if w['level'] == level and w.get('state') != 'ghost']
        wall_ids = {w['id'] for w in walls}
        settled = {'levels': [l for l in house['levels'] if l['id'] == level], 'walls': walls,
                   'openings': [o for o in house['openings'] if o.get('wall') in wall_ids and o.get('state') != 'ghost'],
                   'stairs': [s for s in house.get('stairs', []) if level in (s['level'], s.get('to_level'))]}
        tiles = []
        for page in step['pages'][:1]:
            reg = twin_store.registration(page['source'], page['page'], level)
            if reg is None:
                continue
            for images, tile in twin_details.tile_reads(page, reg, legacy=legacy_grid):
                key = f"{step['id']}-p{step.get('page_index', 1)}-t{tile['tile']}"
                value = read(key, images, {**base_context, 'settled': settled, 'tile': tile,
                                           'legacy_tile_grid': legacy_grid}, tile,
                             lambda: twin_details.legacy_tile_view(tile))
                if not value.get('skipped'):  # Historical detail caches.
                    tiles.append((value['provenance'], value['fragment']))
        perimeter = [w for w in walls if w.get('state', 'settled') == 'settled'
                     and (w.get('exterior') or w.get('role') == 'roof_bounded')]
        fragment = twin_details.stitch(level, tiles, building=base_context['building']['id'],
                                       perimeter_walls=perimeter, notes=review_notes)
        usable = any(fragment.values())
    else:
        stair = next((s for s in house.get('stairs', []) if s['id'] == step['stair']), None)
        images, views = [], []
        recorded_pages = getattr(reader, 'recorded_stair_pages', None)
        recorded = recorded_pages(base_context['building']['id'], step) if recorded_pages else None
        pages = step['pages']
        if recorded is None:
            pages = step.get('preferred_pages', pages)
        elif recorded:
            pages = recorded
        if stair is not None:
            for page in pages:
                view_level = page['view_level']
                if not views and view_level != level:
                    break
                if any(v['level'] == view_level for v in views):
                    continue
                reg = twin_store.registration(page['source'], page['page'], view_level)
                crop = twin_details.stair_crop(page, reg, stair, views[0] if views else None) if reg else None
                if crop:
                    image, view = crop
                    role = 'lower' if view_level == level else 'upper' if view_level == step['upper'] else 'above'
                    views.append({**view, 'image': len(images), 'level': view_level, 'role': role,
                                  'floor_box': page.get('box') or _FULL})
                    images.append(image)
        if not views or not any(v['role'] == 'upper' for v in views):
            missing = 'upper' if views else 'lower'
            review_notes.append(f"Review stair {step['stair']}: no usable {missing} drawing crop.")
            fragment, usable = {}, False
        else:
            if not images or len(images) != len(views) or not all(images):
                raise _ReadError('Stair detail requires an image for each drawing crop.')
            context = {**base_context, 'upper_level': step['upper'], 'stair': stair, 'views': views}
            def legacy_views():
                lower = views[0]
                x0, y0, x1, y1 = lower['box']
                size = [x1 - x0, y1 - y0]
                return [twin_details.resize_view(view, size) for view in views]

            value = read(step['id'], images, context, views, legacy_views)
            fragment = value['fragment']
            direction = {}
            usable = bool(_stair_detail_evidence(step, stair, fragment, value, review_notes, direction) or direction)
    problems = [problem for value in replies.values() for problem in value['problems']]
    return {'fragment': fragment, 'problems': problems, 'detail_reads': replies, 'skip_detail': not usable,
            'detail_failures': failures, 'detail_notes': review_notes}


def _stair_detail_evidence(step, stair, fragment, value, notes, direction=None):
    transform = (value['provenance'][0]['pixel_to_feet'] if value.get('coordinates') == 'pixels' else None)
    return twin_details.stair_orientation(stair, fragment, step['level'], step['upper'],
                                         transform=transform, notes=notes, direction=direction)


def _drawn_walls(sheets, level, cache_dir):
    from services import twin_drawn_walls

    records = []
    for sheet in sheets:
        if sheet['role'] != 'floor':
            continue
        source, page = sheet['source'], sheet['page']
        reg = twin_store.registration(source, page, level)
        if reg is None:
            continue
        crop = sheet.get('box') or _FULL
        key = hashlib.sha256(json.dumps((source, page, level, crop, reg), sort_keys=True).encode()).hexdigest()
        path = cache_dir / (key + '.json')
        if path.is_file():
            records.append(json.loads(path.read_text(encoding='utf-8')))
            continue
        with twin_store.master_image(source, page) as image:
            x0, y0, x1, y1 = crop
            box = (math.floor(x0 * image.width), math.floor(y0 * image.height),
                   math.ceil(x1 * image.width), math.ceil(y1 * image.height))
            scale = 1 / reg['scale']
            record = {'source': source, 'page': page, 'level': level,
                      'rows': twin_drawn_walls.find(image, scale, box=box),
                      'ink': twin_drawn_walls.ink_map(image, scale, box=box)}
        _atomic(path, record)
        records.append(record)
    return records


def _obtain(build, step, reader, ticket):
    path = _cache_path(build, step)
    progress = None
    if path.is_file():
        result = json.loads(path.read_text(encoding='utf-8'))
        if 'detail_pending' in result:
            progress = result
        elif not result.get('error') and step['kind'] in ('draft_tiles', 'stair_detail'):
            return result
        roof_contract = result.get('roof_blocks', {}).get('roof_contract')
        stale_roof = (step['kind'] == 'draft' and build['inputs'].get('photos')
                      and roof_contract is not None and roof_contract != twin_roof_photos.ROOF_CONTRACT)
        facade_contract = result.get('roof_blocks', {}).get('facade_contract')
        stale_facade = (step['kind'] == 'draft' and build['inputs'].get('photos')
                        and facade_contract is not None and facade_contract != twin_facade_photos.FACADE_CONTRACT)
        gable_contract = result.get('roof_blocks', {}).get('gable_contract')
        stale_gable = (step['kind'] == 'draft' and build['inputs'].get('photos')
                       and gable_contract is not None and gable_contract != twin_roof_gables.GABLE_CONTRACT)
        if stale_roof or stale_facade or stale_gable or any(result.get(key) for key in ('roof_blocks_pending', 'roof_check_pending',
                                                        'porch_measure_pending', 'facade_measure_pending', 'roof_measure_pending', 'gable_measure_pending')):
            return _read_roof_blocks(build, step, reader, ticket, result)
        if result.get('fallback_pending'):
            progress = result
        elif not result.get('error') and progress is None:
            return result
        elif result.get('error'):
            # Older builds may have cached an unsuccessful reply. Resume retries it.
            path.unlink()
    if step['kind'] in ('draft_tiles', 'stair_detail'):
        result = _obtain_details(build, step, reader, ticket, progress)
    elif step['kind'] == 'plot' and build.get('plot_read') and not step.get('reread'):
        stored = build['plot_read']
        result = {'fragment': deepcopy(stored['fragment']), 'crop': deepcopy(stored['crop']),
                  'plot_read': deepcopy(stored), 'problems': []}
    elif step['kind'] == 'shell':
        shell = deepcopy(build['inputs']['shell'])
        for piece in [*shell['walls'], *shell['openings'], *shell['roof']['sections']]:
            piece['src']['step'] = step['id']
        result = {'fragment': shell, 'problems': []}
    elif step['kind'] in ('compose', 'lot'):
        result = {'fragment': {}, 'problems': []}
    elif step['kind'] == 'fit':
        result = {'fragment': _building_fit(build), 'problems': []}
    else:
        sheets = []
        images, context, crop = _images_context(build, step, sheets)
        if step['kind'] == 'draft':
            with twin_store.LIFECYCLE, _LOCK:
                photos = sum(twin_store.source_image_count(source) for source in build['inputs'].get('photos', []))
                step['estimate'] = (twin_cost.estimate('draft', len(images)) + twin_cost.estimate('outline', 1)
                                    + photos * twin_cost.estimate('photo_map', 2)
                                    + (twin_cost.estimate('roof_observe', 1 + min(PHOTO_BATCH_LIMIT, photos))
                                        + height_read_estimate(photos)
                                        + twin_cost.estimate('porch_measure', min(PHOTO_BATCH_LIMIT, photos))
                                        + min(6, photos) * twin_cost.estimate('facade_measure', 2)
                                        + twin_cost.estimate_roof_measure(photos)
                                        + twin_cost.estimate_gable_trace(photos)
                                        if photos else 0))
                _save(build)
        if progress is not None:
            raw = progress['whole_draft']['reply']
            context, sheets = progress['context'], progress['sheets']
        else:
            twin_cost.require_clear()
            if step['kind'] == 'draft':
                raw = _read_draft(build, step, reader, ticket, images, context, sheets)
            elif step['kind'] == 'draft_rooms':
                finished = threading.Event()
                pulse = _start_draft_heartbeat(build, step, ticket, context, finished, '')
                try:
                    raw = _read(build, step, reader, ticket, step['kind'], images, context)
                finally:
                    finished.set()
                    pulse.join()
            else:
                raw = _read(build, step, reader, ticket, step['kind'], images, context)
        truncated = step['kind'] == 'draft' and isinstance(raw, dict) and raw.get('truncated')
        if isinstance(raw, dict) and raw.get('error') and not truncated:
            raise _ReadError(raw['error'], dropped=raw.get('dropped', False))
        fragment, problems = twin_reads.parse(step['kind'], raw,
            context if step['kind'] == 'draft_rooms' else None) if not truncated else ({}, [])
        if isinstance(raw, dict) and not truncated:
            problems = list(raw.get('problems') or []) + problems
        fallback = step['kind'] == 'draft' and (progress is not None or truncated
            or not fragment.get('building', {}).get('levels') or _draft_preview(build, step, fragment)[1])
        if fallback:
            original = (progress['whole_draft'] if progress is not None else
                        {'fragment': fragment, 'problems': problems, 'reply': raw})
            if progress is None:
                progress = {'fallback_pending': True, 'whole_draft': original, 'level_reads': [],
                            'context': context, 'sheets': sheets, 'fragment': {}, 'problems': []}
                if _cache_result(build, step, ticket, progress) is None:
                    return None
            outcome = _read_draft_levels(build, step, reader, ticket, images, context, progress)
            if outcome is None:
                return None
            fragment, problems, reads, failed = outcome
        result = {'fragment': fragment, 'problems': problems, 'crop': crop,
                  'error': raw.get('error') if isinstance(raw, dict) and not fallback else None}
        if fallback:
            result.update(whole_draft=original, level_reads=reads, fallback_failed=failed)
        if step['kind'] in ('draft', 'draft_rooms'):
            result['context'] = context
        if step['kind'] == 'draft_rooms' and step.get('level') and not result.get('error'):
            try:
                records = _drawn_walls(sheets, step['level'], _root(build['id']) / 'wall-ink')
                if records:
                    result['drawn_walls'] = records
            except Exception:
                logger.info('Could not find the walls drawn for %s', step['label'], exc_info=True)
        if step['kind'] == 'draft':
            result['sheets'] = sheets
            if fragment.get('building', {}).get('levels') and not result.get('fallback_failed'):
                return _read_roof_blocks(build, step, reader, ticket, result)
        if step['kind'] == 'walls' and isinstance(raw, dict) and isinstance(raw.get('walls'), list):
            result['wall_count'] = len(raw['walls'])
    return _cache_result(build, step, ticket, result)


def _registration(build, step, result, plan):
    fragment, crop = result['fragment'], result['crop']
    scale = _dimension(crop, fragment['dimension'])
    pixels = [twin_store.crop_to_master(crop, p) for p in fragment['outline']]
    reg = twin_register.make(scale, origin_px=[min(p[0] for p in pixels), max(p[1] for p in pixels)])
    rms = 0.0
    if step['kind'] == 'registration':
        below = f"L{int(step['level'][1:]) - 1}"
        if fragment.get('lower_outline'):
            reg, rms = _fit(reg, [_map(crop, reg, p) for p in fragment['lower_outline']], _outline(plan, build, below))
        else:
            # Keep the dimension's scale; an unlocated bonus needs a person.
            fixed = _bounds(_outline(plan, build, below))
            moving = _bounds([_map(crop, reg, p) for p in fragment['outline']])
            reg['offset'] = [fixed[0] - moving[0], fixed[1] - moving[1]]
    return reg, rms


def _plot_registration(crop, fragment):
    from services import twin_place
    return twin_place.plot_registration(crop, fragment)


def _plot_body_disagrees(outline, footprint, rms):
    return rms > 2 or twin_place.survey_body_area_disagrees(outline, footprint)


def _plot_ring_fit(outline, ring, axis, porches, survey, preferred, *, heading=None, person_heading=None):
    """Fit the enclosed trace and resolve comparable square fits with survey evidence."""
    square = twin_register.square_outline_candidates(outline, ring, axis)
    if not square:
        move, rms = twin_register.fit_outline(outline, ring, preferred_angle=preferred)
        return ring, {'position': move['offset'], 'rotation': move['angle']}, rms, False

    candidates = []
    for move, rms in square:
        enclosed = twin_place.enclosed_plot_outline(ring, outline, porches, move, survey_axis=axis)
        if enclosed != ring:
            (move, rms), = twin_register.fit_outline_candidates(outline, enclosed, fixed_angles=[move['angle']])
        candidates.append((enclosed, {'position': move['offset'], 'rotation': move['angle']}, rms))
    best = min(row[2] for row in candidates)
    scale_error = survey.get('scale_uncertainty', 0) * math.sqrt(twin_model._area(outline))
    # Sub-foot differences are often trace noise. Include a fraction of the
    # residual when the drawing and trace already disagree about the shape.
    tolerance = min(.75, max(.05, .25 * best, scale_error))
    if heading is not None:
        # A separately accepted (possibly dragged) footprint has its own
        # translation. Keep the heading settled on its matching survey body.
        enclosed, pose, rms = min(candidates, key=lambda row: twin_register.angle_distance(row[1]['rotation'], heading))
        return enclosed, pose, rms, False
    near = [row for row in candidates if row[2] <= best + tolerance]
    if person_heading is not None:
        near = [min(near, key=lambda row: twin_register.angle_distance(row[1]['rotation'], person_heading))]
    if len(near) > 1 and survey.get('projections'):
        local_axis = twin_register.survey_axis(outline)
        support = [twin_place.printed_porch_support(survey, pose, outline, porches, local_axis) if enclosed == ring
                   else 0 for enclosed, pose, _ in near]
        best_support = max(support)
        near = [row for row, score in zip(near, support, strict=True) if score == best_support]
    outer = survey.get('outline') or ring
    if len(near) > 1 and (outer != ring or any(enclosed != ring for enclosed, _, _ in near)):
        errors = twin_place.full_footprint_errors(outline, porches, outer, [pose for _, pose, _ in near])
        best_error = min(errors)
        near = [row for row, error in zip(near, errors, strict=True) if error <= best_error + tolerance]
    ambiguous = len(near) > 1
    if ambiguous:
        old, _ = twin_register.fit_outline(outline, ring, preferred_angle=preferred)
        near.sort(key=lambda row: twin_register.angle_distance(row[1]['rotation'], old['angle']))
    enclosed, pose, rms = near[0]
    return enclosed, pose, rms, ambiguous


def _shift_survey(survey, pose, delta):
    def shift(point):
        return [coordinate + correction for coordinate, correction in zip(point, delta)]

    for key in ('body_outline', 'outline', 'projection_body'):
        if key in survey:
            survey[key] = [shift(point) for point in survey[key]]
    return {**pose, 'position': shift(pose['position'])}


def _same_plot_ring(footprint, trace):
    if not trace:
        return False
    footprint = twin_place.clean_outline(footprint)
    trace = twin_place.clean_outline(trace)
    if len(footprint) != len(trace):
        return False
    # Ignore registration roundoff and ring order, but keep their lot coordinates.
    count = len(trace)
    return any(all(math.dist(p, trace[(start + step * i) % count]) <= .001
                   for i, p in enumerate(footprint))
               for start in range(count) for step in (1, -1))


def _apply_placement_survey(house, survey, pose, review):
    if house.get('position_from') == 'person' and (survey.get('lot_tie_shift') or survey.get('placement_review')):
        survey = dict(survey)
        if delta := survey.pop('lot_tie_shift', None):
            pose = _shift_survey(survey, pose, [-value for value in delta])
        survey.pop('placement_review', None)
    return twin_place.apply_survey(house, survey, pose, review=review)


def _survey_placement(house, floor, footprint, axis, survey):
    """Place a building and register an independently traced survey body."""
    outline = floor['outline']
    locked = house.get('position_from') == 'person'
    porches = []
    for porch in twin_plan.porches(house):
        if porch.get('state') in ('ghost', 'proposal') or porch.get('level', floor['id']) != floor['id']:
            continue
        original = porch.get('survey_depth') or porch.get('photo_depth') or {}
        polygon = original.get('polygon') if not porch.get('src', {}).get('person') else None
        porches.append({**porch, 'polygon': polygon or porch['polygon']})
    body = survey.get('body_outline')
    preferred = house['rotation'] if body else None
    survey_body = None
    if body:
        survey_body, survey_pose, survey_rms, ambiguous = _plot_ring_fit(
            outline, body, survey['axis'], porches, survey, preferred,
            person_heading=house['rotation'] if locked else None)
    if not body or footprint != body:
        enclosed, pose, rms, _ = _plot_ring_fit(
            outline, footprint, axis, porches, {}, preferred,
            heading=survey_pose['rotation'] if body else None)
    else:
        enclosed, pose, rms = survey_body, survey_pose, survey_rms
    review = _plot_body_disagrees(outline, enclosed, rms)
    if body:
        review |= _plot_body_disagrees(outline, survey_body, survey_rms)
        if survey_body != body:
            survey['body_outline'] = survey_body
            if survey.pop('projections', None):
                survey['projection_review'] = ('Check the site survey projection depths. The recorded body '
                                               'edges include a porch beyond the enclosed walls.')
            survey.pop('projection_body', None)
    else:
        survey_pose = pose

    notes = []
    if not locked:
        if body and ambiguous:
            notes.append("Check the building's facing on the site survey. More than one heading fits the outline.")
        traces = [ring for ring in (body, survey_body, survey.get('outline')) if ring]
        if survey.get('lot_ties') and (not traces or any(_same_plot_ring(footprint, ring) for ring in traces)):
            delta, tie_notes = twin_place.lot_tie_shift(outline, pose, survey)
            notes.extend(tie_notes)
            if any(delta):
                survey['lot_tie_shift'] = delta
                survey_pose = _shift_survey(survey, survey_pose, delta)
                pose = _shift_survey({}, pose, delta)
    else:
        pose = {'position': deepcopy(house['position']), 'rotation': house['rotation']}
    if notes:
        survey['placement_review'] = notes
    return pose, survey_pose, rms, review


def _building_fit(build):
    plan = _base(twin_store.current(), build)
    house = _house(plan, build)
    place = twin_store.place()
    target = next((b for b in place['buildings'] if b['id'] == house['id']), {})
    footprint = target.get('footprint')
    transform = {'position': deepcopy(house['position']), 'rotation': house['rotation']}
    survey = twin_place.accepted_survey(target, place.get('lot', {}))
    floor = (twin_place.ground_level(house) if survey.get('body_outline') or survey.get('lot_ties')
             else min(house['levels'], key=lambda level: level['elevation']))
    rms = None
    survey_pose = transform
    review = False
    if house.get('position_from') == 'person' and not survey:
        return {'transform': transform, 'why': '', 'survey': {}, 'survey_pose': survey_pose, 'survey_review': review}
    if footprint:
        axis = None
        if target.get('footprint_from') == 'plot':
            lot = place.get('lot', {})
            plot = lot.get('placement') or lot.get('read') or {}
            boundary = plot.get('outline') or plot.get('lot') or plan.get('site', {}).get('lot') or []
            axis = twin_register.survey_axis(footprint, boundary, plot.get('street_edge') or [])
        transform, survey_pose, rms, review = _survey_placement(house, floor, footprint, axis, survey)
        why = "The drawings and the plot plan disagree about this building's shape. Check where it sits." if review else ''
    else:
        review = True
        others = [twin_register.to_world(b, p) for b in plan['buildings'] if b['id'] != house['id']
                  for level in b['levels'] for p in level.get('outline', [])]
        if others:
            transform = {'position': [_bounds(others)[2] + 10, 0], 'rotation': 0}
        why = 'This building has no footprint on the lot yet. Drag it into place.'
    if house.get('position_from') == 'person':
        why = ''
    return {'transform': transform, 'why': why, 'rms': rms, 'survey': survey,
            'survey_pose': survey_pose, 'survey_review': review}


def _check_lot_page(step):
    page = next((r for r in twin_store.page_roles() if r['role'] == 'plot' and r.get('building') == 'lot'), None)
    if page is None or any(page.get(k) != step.get(k) for k in ('source', 'page', 'box')):
        raise ValueError('The plot plan changed while it was being read. Read it again.')


def _pause(build, step, result):
    fragment = result['fragment']
    is_lot = build['inputs'].get('part') == 'lot'
    plan = None if is_lot else _base(twin_store.current(), build)
    pause = {'id': f"{build['id']}:{step['id']}:{build['seq'] + 1}",
             'kind': step['pause'], 'step': step['id'], 'why': fragment.get('why', ''),
             'confidence': fragment.get('confidence', 0)}
    if step['kind'] in ('outline', 'registration'):
        pause['registration'], pause['rms'] = _registration(build, step, result, plan)
        bounds = _bounds([_map(result['crop'], pause['registration'], p) for p in fragment['outline']])
        pause.update(dimension_ft=fragment['dimension']['feet'],
                     size_ft=[bounds[2] - bounds[0], bounds[3] - bounds[1]])
        if step['kind'] == 'registration' and not fragment.get('lower_outline'):
            pause['why'] = (pause['why'] + ' The floor below is not shown. Scale comes from the dimension; check this outline against the floor below.').strip()
        elif step['kind'] == 'registration':
            below = f"L{int(step['level'][1:]) - 1}"
            moving = [_map(result['crop'], pause['registration'], p) for p in fragment['lower_outline']]
            if _shape_mismatch(moving, _outline(plan, build, below)):
                pause['why'] = (pause['why'] + ' The floor outlines do not match in size. Check that both trace enclosed walls without open porches or decks.').strip()
    elif step['kind'] == 'roof':
        reg, rms, _ = _roof_registration(build, result, plan)
        pause.update(kind='level_registration', registration=reg, rms=rms,
                     why='The roof and floor outlines do not match in size. Check that both trace enclosed walls without open porches or decks.')
    elif step['kind'] == 'fit':
        pause.update(registration=twin_register.make(1), transform=deepcopy(fragment['transform']),
                     rms=fragment.get('rms'))
    else:
        if is_lot:
            _check_lot_page(step)
            from services import twin_place_reads
            page = {k: step[k] for k in ('source', 'page', 'box')}
            reg = (result['plot_read']['registration'] if result.get('plot_read') else
                   twin_place_reads.plot_read_record(page, result['crop'], fragment)['registration'])
        else:
            reg = _plot_registration(result['crop'], fragment)
        if not fragment.get('street_edge'):
            pause['why'] = (pause['why'] + ' The street edge was guessed from the longest lot edge.').strip()
        house = _house(plan, build) if plan else None
        transform = {'position': house['position'], 'rotation': house['rotation']} if house else None
        if house and not build['existing']:
            match = next((b for b in fragment.get('buildings', [])
                          if b['name'].lower() in (house['id'].lower(), house.get('name', '').lower())), None)
            if match is None:
                def area(points):
                    return abs(sum(a[0] * b[1] - b[0] * a[1]
                                   for a, b in zip(points, points[1:] + points[:1]))) / 2
                choices = [b for b in fragment.get('buildings', []) if 'pool' not in b['name'].lower()]
                match = min(choices, key=lambda b: abs(area([_map(result['crop'], reg, p) for p in b['outline']])
                                                       - area(_outline(plan, build))), default=None)
            if match:
                lot = [_map(result['crop'], reg, p) for p in fragment['lot']]
                survey = twin_place.survey_building(match, result['crop'], reg, lot,
                                                   fragment.get('street_edge') or [])
                body = survey.get('body_outline')
                footprint = body or [_map(result['crop'], reg, p) for p in match['outline']]
                floor = twin_place.ground_level(house) if body or survey.get('lot_ties') else house['levels'][0]
                transform, survey_pose, _, review = _survey_placement(
                    house, floor, footprint, survey.get('axis'), survey)
                if body or survey.get('dimensions') or survey.get('placement_review'):
                    pause['survey_fit'] = {'evidence': survey, 'pose': survey_pose, 'review': review}
                    if review:
                        pause['why'] = (pause['why'] + " The drawings and the plot plan disagree about this "
                                        "building's shape. Check where it sits.").strip()
                    pause['why'] = ' '.join(filter(None, [pause['why'], *survey.get('placement_review', [])]))
            elif len(plan['buildings']) > 1:
                others = [twin_register.to_world(b, p) for b in plan['buildings'] if b is not house
                          for l in b['levels'] for p in l.get('outline', [])]
                if others:
                    transform = {'position': [_bounds(others)[2] + 10, 0], 'rotation': 0}
        pause['registration'] = reg
        if transform is not None:
            pause['transform'] = transform
    build['pause'] = pause
    build['state'] = 'paused'
    step['status'] = 'paused'
    if step['kind'] != 'fit':
        reg = pause['registration']
        key = 'outline' if step['level'] or step['kind'] == 'roof' else 'lot'
        _ghost(build, step, {'id': step['level'] or step['id'], key:
                             [_map(result['crop'], reg, p) for p in fragment[key]]}, pause['why'])
    _event(build, 'pause', **pause)


def _expand(build, step, result):
    if step.get('expanded'):
        return
    parent = result['crop']['box']
    wings = [{'name': 'main', 'box': _FULL}] + [
        w for w in (result['fragment'].get('wings') or []) if w['name'] != 'main']
    previous = {s.get('wing_id', s['id']): s for s in build['steps']
                if s['kind'] == 'walls' and s['level'] == step['level']}
    children, used = [], set()
    for index, wing in enumerate(wings):
        name = re.sub(r'[^A-Za-z0-9_.-]', '-', wing['name'])[:24] or 'main'
        if name in used:
            name = f'{name}-{index + 1}'
        used.add(name)
        box = wing['box']
        master_box = [parent[0] + box[0] * (parent[2] - parent[0]),
                      parent[1] + box[1] * (parent[3] - parent[1]),
                      parent[0] + box[2] * (parent[2] - parent[0]),
                      parent[1] + box[3] * (parent[3] - parent[1])]
        child = _step('walls', {**step, 'box': master_box, 'level': step['level_name']}, step['level'],
                      name=f"{step['level_name']} {wing['name']} walls")
        child['id'] += ':' + name
        if child['id'] in previous:
            old = previous[child['id']]
            child['wing_id'] = child['id']
            child['id'] = old['id']
            if old.get('removed_steps'):
                child['removed_steps'] = list(old['removed_steps'])
            path = _cache_path(build, old)
            cached = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
            crop = cached.get('crop') if not cached.get('error') else None
            if crop:
                reg = twin_store.registration(step['source'], step['page'], step['level'])
                shift = max(math.hypot((a[0] - b[0]) * crop['master'][0],
                                       (a[1] - b[1]) * crop['master'][1]) * reg['scale']
                            for a, b in zip(_corners(crop['box']), _corners(master_box)))
                if shift > 1:
                    # This is a different read, with its own cache and provenance.
                    child['id'] = f"{child['wing_id']}:{uuid.uuid4().hex[:8]}"
                    child['removed_steps'] = [old['id'], *old.get('removed_steps', [])]
                    _event(build, 'log', step=child['id'],
                           text=f"{child['label']}: crop changed by {twin_register.feet_inches(shift)}; reading again.")
                else:
                    child.update(box=deepcopy(crop['box']), replay=True)
            child['reread'] = True
        if build.get('existing'):
            child['reread'] = True
        children.append(child)
    previous_ids = {s['id'] for s in previous.values()}
    build['steps'][:] = [s for s in build['steps'] if s['id'] not in previous_ids]
    obsolete = previous_ids - {s['id'] for s in children}
    if obsolete:
        children[-1].update(reread=True, removed_steps=sorted(obsolete | set(children[-1].get('removed_steps', []))))
    index = build['steps'].index(step)
    build['steps'][index + 1:index + 1] = children
    step['expanded'] = True


def yard_occupied(plan=None):
    """Only authored work blocks automatic layout; untouched reads may reflow."""
    site = (plan if plan is not None else twin_store.current() or {}).get('site', {})
    if any(bool(value) for value in site.get('compose_overrides', {}).values()):
        return True
    for name in ('planting', 'beds', 'edges'):
        for piece in site.get(name, []):
            if piece.get('state') in ('ghost', 'proposal'):
                continue
            source = piece.get('src') or {}
            if source.get('person'):
                return True
            if piece.get('by') == 'compose':
                continue
            if source.get('step') == 'site' and not piece.get('by'):
                continue
            return True
    return False


def _apply_drawn_walls(house, build, step, records, *, matched_wall_tombstones=()):
    from services import twin_drawn_walls, twin_wall_check

    level = step['level']
    pages = []

    def sheet_clear(reg, band):
        def clear(a, b):
            return band(twin_register.invert(reg, a), twin_register.invert(reg, b), 1 / reg['scale'])
        return clear

    for record in records:
        if record['level'] != level:
            continue
        reg = twin_store.registration(record['source'], record['page'], level)
        if reg is None:
            continue
        rows = [{**row, 'from': twin_register.apply(reg, row['from']),
                 'to': twin_register.apply(reg, row['to']),
                 'thickness': row['thickness'] * reg['scale']} for row in record['rows']]
        pages.append((rows, sheet_clear(reg, twin_drawn_walls.ink_reader(record['ink']))))
    if not pages:
        return None

    candidate = deepcopy(house)
    stones = [t for t in twin_store.tombstones() if not t.get('refused_read')]
    garage_flags = [f for f in candidate.get('flags', []) if f.get('level') == level
                    and f.get('source') == twin_wall_check.FLAG_SOURCE and f.get('text') == twin_garage_wall.MOVED]

    read_traces = []
    for stone, observed in matched_wall_tombstones:
        if stone['level'] != level or stone.get('building') not in (None, house['id']):
            continue
        for geometry in (stone['geometry'], stone.get('read_geometry') or {}):
            if not {'from', 'to'} <= geometry.keys():
                continue
            length = math.dist(geometry['from'], geometry['to'])
            # Identity already matched the read to this tombstone. Project only
            # its parallel extent, even if the person moved the deleted wall.
            span = _wall_span_on_trace(geometry, observed, math.inf, length)
            if span is not None:
                read_traces.append(_wall_slice(geometry, span, length))

    def deleted(wall):
        matched = _deleted(wall, 'wall', house, build, stones)
        traces = []
        # A joined drawn line can contain a deleted wall plus more of the
        # same line. The ordinary identity check compares both endpoints.
        for stone in stones:
            if (stone['kind'] != 'wall' or stone['level'] != level
                    or stone.get('building') not in (None, house['id'])):
                continue
            for geometry in (stone['geometry'], stone.get('read_geometry') or {}):
                if not {'from', 'to'} <= geometry.keys():
                    continue
                traces.append(geometry)
                if not matched:
                    length = math.dist(geometry['from'], geometry['to'])
                    span = _wall_span_on_trace(geometry, wall, _WALL_TOLERANCE, length)
                    matched = span is not None and span[1] - span[0] >= .8 * length
        length = math.dist(wall['from'], wall['to'])

        def coverage(traces, tolerance):
            if not length:
                return 0
            uncovered = _uncovered_spans(wall, traces, tolerance)
            return 1 - sum(end - start for start, end in uncovered) / length

        close = twin_wall_check.JOIN + twin_wall_check.EPS
        return (matched, coverage(traces, _WALL_TOLERANCE), coverage(traces, close),
                coverage(read_traces, close) + twin_wall_check.EPS >= twin_wall_check.DELETED_COVERAGE)

    source = {'sheet': step['source'] or '', 'page': step['page'] or 1, 'step': step['id']}
    rows, clear = pages[0]
    report = twin_wall_check.check(candidate, level, rows, clear, step_id=step['id'],
                                   source=source, deleted=deleted, additional_sheets=pages[1:])
    walls = {w['id']: w for w in candidate['walls']}

    def deleted_garage(door, line, portion, *, original):
        if original and _deleted(door, 'opening', candidate, build, stones):
            return True
        return any(stone['kind'] == 'opening' and stone['level'] == level
                   and stone.get('building') in (None, candidate['id'])
                   and stone.get('opening_kind') in (None, 'garage')
                   and any({'from', 'to'} <= trace.keys()
                           and (run := line.project(trace, .5))
                           and (stone.get('opening_kind') == 'garage' or twin_garage_wall.size_class(run.length))
                           and twin_garage_wall.overlap(portion, (run.lo, run.hi)) + 1e-7 >= run.length / 2
                           for trace in (stone['geometry'], stone.get('read_geometry') or {}))
                   for stone in stones)

    def valid_garage(door):
        floor, _ = opening_reference(candidate, walls[door['wall']], door['at'])
        return twin_plan._opening_error(door, walls, {}, floor) is None

    active_doors = {o['id']: o for o in candidate['openings'] if o['kind'] == 'garage'
                    and not o.get('src', {}).get('person') and o.get('state') not in ('ghost', 'proposal')}
    restored_flags = []
    for flag in garage_flags:
        door = active_doors.get(flag.get('piece'))
        if door and door.get('wall') in walls:
            trace = _geometry(door, 'opening', candidate)
            point = [(a + b) / 2 for a, b in zip(trace['from'], trace['to'])]
            if math.dist(point, flag['at']) <= twin_wall_check.EPS:
                restored_flags.append(flag)
    if restored_flags:
        flags = candidate.setdefault('flags', [])
        flags.extend(f for f in restored_flags if f not in flags)
    sheets = [page_rows for page_rows, _ in pages]
    vacated_garages = []
    # A move can free a differently sized run for another door. Resolve
    # those moves now so a replay cannot pick up an extra correction.
    while vacated := twin_garage_wall.relocate(
            candidate, level, sheets, deleted=deleted_garage, valid=valid_garage,
            geometry=lambda door: _geometry(door, 'opening', candidate)):
        vacated_garages.extend(vacated)
    twin_facade_apply.settle_flags(candidate)
    report['vacated_garages'] = vacated_garages
    old_ids = {wall['id'] for wall in house['walls']}
    report['split'] = any('~' in wall['id'] and wall['id'] not in old_ids for wall in candidate['walls'])
    house.update(candidate)
    return report


def _recover_garage_windows(build, level, house, vacated):
    """Retry only saved tile windows on the wall spans the doors left."""
    for step in build['steps']:
        if step['kind'] != 'draft_tiles' or step['level'] != level:
            continue
        path = _cache_path(build, step)
        if not path.is_file():
            continue
        graph = json.loads(path.read_text(encoding='utf-8')).get('fragment', {})
        reads = [o for o in graph.get('openings', []) if o['kind'] == 'window']
        if not reads:
            continue
        perimeter = graph.get('perimeter', [])
        traces = {w['id']: w for w in graph.get('walls', []) + perimeter}
        openings = _tile_openings(step, reads, house, [], traces, {w['id'] for w in perimeter}, {})
        recovered = [o for o in openings if any(twin_garage_wall.openings_overlap(o, door) for door in vacated)
                     and not any(p.get('state') != 'ghost' and twin_garage_wall.openings_overlap(o, p)
                                 for p in house['openings'])]
        if recovered:
            house['openings'] = _merge_list(house['openings'], recovered, 'opening', house, build)


def _wall_check_receipts(build, step, result):
    """Identify the cached read and the registrations it settled with."""
    pages = result['drawn_walls']
    registrations = [twin_store.registration(page['source'], page['page'], step['level'])
                     for page in pages if page['level'] == step['level']]
    payload = (build['id'], step['id'], step['level'], result['fragment'], pages)
    return tuple(hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
                 for value in ((*payload, registrations), payload))


def _published_wall_check(step, receipt, read):
    current = twin_store.current_id()
    for record in reversed(twin_store.rounds()):
        if current is None or record['id'] > current:
            continue
        if record['kind'] in ('load', 'revert', 'start_over'):
            break
        published = record.get('step') or {}
        if record['kind'] == 'build' and published.get('id') == step['id']:
            # A cache replay may see newer registration settings. A fresh
            # read can recheck the floor under those settings.
            if (published.get('wall_check_receipt') == receipt
                    or (not step.get('reread') and published.get('wall_check_read') == read)):
                return published
            break
    return None


def _publish_stair_headroom(build, round_step, notes):
    current = twin_store.current()
    house = _house(current, build)
    if not house or not house.get('stairs'):
        return
    before = deepcopy((house['stairs'], house.get('flags', [])))
    _check_stair_headroom(house, notes)
    if before != (house['stairs'], house.get('flags', [])):
        twin_store.update_current(lambda _: current, kind='build', step=round_step,
                                  generation=build['generation'], cost=build['cost'])


def _settle(build, step, result, decision=None):
    """Merge against the latest round while LIFECYCLE and the module lock are held."""
    fragment, crop = result['fragment'], result.get('crop')
    kind = step['kind']
    round_step = {'id': step['id'], 'label': step['label']}
    pending_stairs = any(s is not step and s['kind'] == 'stair_detail' and s['status'] != 'done'
                         for s in build['steps'])
    wall_check_receipt = None
    if kind == 'draft_rooms' and result.get('drawn_walls'):
        previous_check = None
        try:
            wall_check_receipt, wall_check_read = _wall_check_receipts(build, step, result)
            previous_check = _published_wall_check(step, wall_check_receipt, wall_check_read)
        except Exception:
            logger.info('Could not verify a previous wall check for %s', step['label'], exc_info=True)
        if previous_check is not None and build['generation'] == twin_store.generation():
            # The room read describes one carrier, while the published house
            # already has two. Reapplying the read could rebuild it across a
            # person's edit, or project the whole trace onto the door's piece.
            events = [e for e in build['events'] if e.get('step') == step['id']]
            logged = {e.get('text') for e in events if e['type'] == 'log'}
            for note in previous_check.get('wall_check_notes', ()):
                if note not in logged:
                    _event(build, 'log', step=step['id'], text=note)
            if not any(e['type'] == 'settled' for e in events):
                house = _house(twin_store.current(), build)
                pieces = [p for name in ('walls', 'openings', 'rooms') for p in house.get(name, ())
                          if p.get('src', {}).get('step') == step['id'] and p.get('state') != 'ghost']
                _event(build, 'settled', step=step['id'], pieces=pieces)
            for field in ('reread', 'recompose', 'replay', 'removed_steps'):
                step.pop(field, None)
            return
    if result.get('skip_detail'):
        missing = result.get('missing_recordings') or any(
            r.get('skipped') for r in result['detail_reads'].values())
        for note in result.get('detail_notes', []):
            _event(build, 'log', step=step['id'], text=note)
        if kind == 'stair_detail' and not pending_stairs:
            notes = []
            _publish_stair_headroom(build, round_step, notes)
            for note in notes:
                if not any(e.get('text') == note for e in build['events']):
                    _event(build, 'log', step=step['id'], text=note)
        _event(build, 'log', step=step['id'], text=(
            'Skipped missing optional detail recordings.' if missing else
            'The detail crops supplied no usable changes.'))
        step.pop('reread', None)
        return
    recompose = kind == 'compose' and _recompose_allowed(build, step)
    if kind == 'compose':
        _clear_recompose(build)
    def from_step(piece):
        source = piece.get('src', {}).get('step')
        return source == step['id'] or (kind == 'draft' and source == 'roof_blocks')

    roof_blocks = result.get('roof_blocks', {})
    if kind == 'draft':
        step['roof_flags'] = deepcopy(roof_blocks.get('flags', []))
        if not roof_blocks.get('logged'):
            if 'error' in roof_blocks:
                _event(build, 'log', step=step['id'], text=
                       'The roofs could not be checked against the photos; they follow the drawings.')
            if 'derive_error' in roof_blocks:
                _event(build, 'log', step=step['id'], text=
                       'The roofs could not be built from the walls; they are shown as first read.')
            for text in dict.fromkeys(f['text'] for f in step['roof_flags']):
                _event(build, 'log', step=step['id'], text=text)
            for text in roof_blocks.get('legacy_lines', []):
                _event(build, 'log', step=step['id'], text=text)
            roof_blocks['logged'] = True
            _atomic(_cache_path(build, step), result)
    if kind == 'draft' and roof_blocks.get('issues') and not roof_blocks.get('issues_logged'):
        sections = {s['id']: s for s in fragment.get('building', {}).get('roof', {}).get('sections', [])}
        logged = set()
        for issue in roof_blocks['issues']:
            section = sections.get(issue.get('section'))
            area = 'the upper floor'
            text = issue['text']
            if issue.get('section'):
                text = text.replace(f"Section {issue['section']}", 'This section')
            if section:
                x0, y0, x1, y1 = section['rect']
                area = f'x {x0:g} to {x1:g} ft, y {y0:g} to {y1:g} ft'
            if not text.startswith(("The upper floor's wall", 'The roof over ')):
                text = f'The roof over {area} still needs checking: {text}'
            if text not in logged:
                _event(build, 'log', step=step['id'], text=text)
                logged.add(text)
        roof_blocks['issues_logged'] = True
        _atomic(_cache_path(build, step), result)
    if kind == 'draft' and not fragment.get('building', {}).get('levels'):
        _pause_draft(build, step)
        return
    notes, settled, ghosts = list(result.get('detail_notes', [])), [], []
    if kind == 'draft_rooms' and any('outside the requested level' in p for p in result.get('problems', [])):
        notes.append(f"Left out rooms or walls outside the requested level, {step.get('level_name') or step.get('level')}.")
    decision = decision or {}
    is_lot = build['inputs'].get('part') == 'lot'
    lot_state = None
    lot_outline = None
    draft_tombstones = None
    if is_lot and kind in ('lot', 'plot', 'site'):
        _check_lot_page(step)
    if is_lot and kind == 'lot':
        lot_outline = build['placement']['outline']
    elif is_lot and kind == 'plot':
        from services import twin_place_reads
        reg = build['pause']['registration']
        page = {k: deepcopy(step[k]) for k in ('source', 'page', 'box')}
        lot_state = deepcopy(twin_store.place()['lot'])
        if result.get('plot_read'):
            record = lot_state.get('read')
            if (not record or record['id'] != result['plot_read']['id']
                    or record['registration'] != reg):
                raise ValueError('This plot plan read is out of date. Read it again.')
        else:
            record = twin_place_reads.plot_read_record(
                page, crop, fragment, registration=reg,
                cost=math.fsum(e['usd'] for e in twin_cost.entries()
                               if e.get('run') == build['id'] and e.get('stage') == 'step:plot'))
        lot_outline = record['lot']
        lot_state['placement'] = {**page, 'outline': lot_outline, 'street_edge': record['street_edge'],
                                  'registration': reg, 'confirmed': True}
        lot_state['read'] = record

    def mutate(current):
        nonlocal draft_tombstones
        matched_wall_tombstones = [] if kind == 'draft_rooms' and result.get('drawn_walls') else None
        # Inspect states before _base normalizes the legacy read format (which
        # does not retain proposal state). Neither ghosts nor proposals fill a yard.
        keep_yard = kind == 'compose' and not recompose and yard_occupied(current or {})
        if kind == 'draft':
            draft_tombstones = twin_store.tombstones()
        plan = _base(current, build, lot_outline)
        house = _house(plan, build)
        level = next((l for l in (house or {}).get('levels', []) if l['id'] == step['level']), None)
        reg = twin_store.registration(step['source'], step['page'], step['level']) if crop else None
        if kind in ('draft', 'shell'):
            house['flags'] = [flag for flag in house.get('flags', []) if flag.get('source') not in ('porch photos', 'facade photos')]
        before_rooms = None
        if kind == 'draft_rooms':
            before_rooms = deepcopy({'openings': house['openings'], 'walls': [
                w for w in house['walls'] if w.get('state') not in ('ghost', 'proposal')
                and not w.get('exterior') and w.get('role') != 'roof_bounded'
                and w.get('kind') != 'separator' and step.get('level') in (None, w['level'])]})
        if kind in ('draft', 'draft_rooms'):
            incoming = fragment
            if kind == 'draft':
                _migrate_crop_draft(house, fragment.get('building', {}), step, draft_tombstones, notes)
                if measurements := roof_blocks.get('porch_measurements'):
                    incoming = deepcopy(fragment)
                    for porch, measurement in zip(twin_plan.porches(incoming['building']), measurements, strict=True):
                        porch['photo_measure'] = measurement
            _merge_draft(build, step, incoming, house, tombstones=draft_tombstones, notes=notes,
                         materials=plan.get('materials', {}),
                         match_original_walls=matched_wall_tombstones is not None,
                         matched_wall_tombstones=matched_wall_tombstones)
            if kind == 'draft':
                _, level_ids = _draft_levels(incoming, _draft_pages(build))
                house.setdefault('flags', []).extend({**deepcopy(flag), 'level': level_ids.get(flag['level'], flag['level'])}
                                                     for flag in roof_blocks.get('facade_flags', []))
            twin_facade_apply.settle_flags(house)
            if (kind == 'draft' and not any(s['kind'] == 'fit' for s in build['steps'])
                    and any(p.get('photo_measure') for p in twin_plan.porches(house))):
                notes.extend(twin_place.apply_survey(house, {}, {}))
        elif kind == 'draft_tiles':
            _merge_tile_graph(build, step, fragment, house, notes)
        elif kind == 'stair_detail':
            stair = next((s for s in house['stairs'] if s['id'] == step['stair']), None)
            if stair and not stair.get('src', {}).get('person') and len(stair.get('path') or ()) <= 2:
                _read_flight_direction(stair)
                value = result['detail_reads'].get(step['id'], {})
                direction = {}
                evidence = _stair_detail_evidence(step, stair, fragment, value, None, direction)
                before = stair['from']
                if evidence:
                    _orient_read_stair(stair, evidence['up_end'], evidence['arrives_at'], notes, step['id'])
                    if stair['from'] != before:
                        x, y = evidence['arrives_at']
                        notes.append(f"Stair detail reversed stair {stair['id']} (upper landing at {x:g}, {y:g} ft).")
                if direction:
                    top, bottom = ('to', 'from') if stair['from'] == before else ('from', 'to')
                    stair['direction_read'] = {'top': stair['to'], 'top_score': direction.get(top, 0),
                                               'bottom_score': direction.get(bottom, 0)}
                if evidence:
                    settled.append(stair)
        elif kind == 'shell':
            shell = deepcopy(fragment)
            generated_levels = {w['level'] for w in house['walls']
                                if w.get('src', {}).get('step') == step['id']}
            if house.get('position_from') != 'person':
                house.update(position=[0, 0], rotation=0)
            for incoming_level in shell['levels']:
                old_level = next(l for l in house['levels'] if l['id'] == incoming_level['id'])
                if not old_level.get('src', {}).get('person'):
                    old_level.update(incoming_level)
                    old_level['src'] = {'sheet': '', 'page': 1, 'step': step['id']}
            # _merge_list assigns the retained wall ids back to incoming walls.
            # The door must reference those ids, including a wall moved by hand.
            wall_ids = [w['id'] for w in shell['walls']]
            house['walls'] = _merge_list(house['walls'], shell['walls'], 'wall', house, build, step)
            remap = dict(zip(wall_ids, (w['id'] for w in shell['walls'])))
            live_walls = {w['id'] for w in house['walls']}
            incoming = []
            for opening in shell['openings']:
                opening['wall'] = remap[opening['wall']]
                if opening['wall'] in live_walls:
                    incoming.append(opening)
            house['openings'] = _merge_list(house['openings'], incoming, 'opening', house, build, step)
            house['roof']['sections'] = _merge_list(
                house['roof']['sections'], shell['roof']['sections'], 'roof', house, build, step)
            incoming_ids = {l['id'] for l in shell['levels']}
            # A Room the model derived from the generated walls is not content
            # of its own: it neither keeps a level nor outlives it.
            occupied = {p.get('level') for key in ('walls', 'rooms', 'stairs', 'fixtures', 'lights')
                        for p in house.get(key, []) if not twin_model.derived_room(p)}
            house['levels'] = [l for l in house['levels'] if l['id'] in incoming_ids
                               or l.get('src', {}).get('person') or l['id'] in occupied
                               or (l.get('src', {}).get('step') != step['id'] and l['id'] not in generated_levels)]
            kept_levels = {l['id'] for l in house['levels']}
            house['rooms'] = [r for r in house.get('rooms', [])
                              if r.get('level') in kept_levels or not twin_model.derived_room(r)]
        elif kind in ('outline', 'registration'):
            reg = decision.get('registration', build['pause']['registration'])
            if not level.get('src', {}).get('person'):
                level['outline'] = [_map(crop, reg, p) for p in fragment['outline']]
                level.update(state='settled', src={'sheet': step['source'], 'page': step['page'], 'step': step['id']})
            bounds = _bounds(level['outline'])
            notes.append(f"{level['name']} outline: {twin_register.feet_inches(bounds[2] - bounds[0])} by {twin_register.feet_inches(bounds[3] - bounds[1])}")
        elif kind == 'walls':
            incoming = [_piece(build, step, 'wall', i, level=step['level'],
                               **{'from': _map(crop, reg, w['from']), 'to': _map(crop, reg, w['to'])},
                               height=level['ceiling'], thickness=w.get('thickness_in', 6 if w['exterior'] else 4) / 12,
                               exterior=w['exterior']) for i, w in enumerate(fragment.get('walls', []))]
            outline = level.get('outline', [])
            anchors = list(zip(outline, outline[1:] + outline[:1]))
            replaced = {step['id'], *step.get('removed_steps', [])}
            anchors.extend((w['from'], w['to']) for w in house['walls']
                           if w['level'] == step['level'] and w.get('state') != 'ghost'
                           and w.get('src', {}).get('step') not in replaced)
            ready = _supported_walls(incoming, anchors)
            for wall in ready:
                wall['state'] = 'settled'
            pending = [w for w in incoming if w not in ready]
            for wall in pending:
                wall['why'] = 'Wall ends do not form a supported connection to the outline or a settled wall.'
                ghosts.append(wall)
            old_house = deepcopy(house)
            house['walls'] = _merge_list(house['walls'], incoming, 'wall', house, build, step)
            _reattach(house, old_house, ghosts, notes=notes)
        elif kind == 'openings':
            incoming = []
            walls = [w for w in house['walls'] if w['level'] == step['level']]
            for i, opening in enumerate(fragment.get('openings', [])):
                point = _map(crop, reg, opening['at'])
                if not walls:
                    ghosts.append(_piece(build, step, 'opening', i, at=point,
                                         why='There is no wall on this floor.'))
                    continue
                distance, at, wall = min(((*_nearest(point, w['from'], w['to']), w) for w in walls), key=lambda hit: hit[0])
                piece = _piece(build, step, 'opening', i, kind=opening['kind'], wall=wall['id'], at=at,
                               width=opening['width_ft'], sill=opening['sill_ft'], head=opening['head_ft'])
                settled_distance = min((_nearest(point, w['from'], w['to'])[0] for w in walls
                                        if w.get('state') != 'ghost'), default=math.inf)
                if distance > 2 or settled_distance > 2:
                    piece['why'] = 'This opening is more than 2 ft from any settled wall.'
                    # Keep the read centre; it has not been snapped to this wall.
                    piece['position'] = point
                elif wall.get('state') == 'ghost':
                    piece['why'] = 'The nearest wall is still a ghost.'
                else:
                    piece['state'] = 'settled'
                reason = twin_plan._opening_error(piece, {w['id']: w for w in walls}, {})
                if reason:
                    piece.update(state='ghost', why=piece.get('why') or f'This opening needs checking: {reason}.')
                if piece['state'] == 'ghost':
                    piece['position'] = point
                    # The plan format requires a valid wall reference even for
                    # ghosts. Keep the unsnapped centre in position; wall/at
                    # are only a valid carrier until a person resolves it.
                    if reason:
                        carriers = [w for w in walls if math.dist(w['from'], w['to']) >= piece['width']
                                    and w['height'] >= piece['head']]
                        if carriers:
                            _, at, carrier = min(((*_nearest(point, w['from'], w['to']), w) for w in carriers),
                                                 key=lambda hit: hit[0])
                            piece.update(wall=carrier['id'], at=max(piece['width'] / 2,
                                         min(math.dist(carrier['from'], carrier['to']) - piece['width'] / 2, at)))
                    ghosts.append(piece)
                incoming.append(piece)
            house['openings'] = _merge_list(house['openings'], incoming, 'opening', house, build, step)
        elif kind == 'rooms':
            incoming = [_piece(build, step, 'room', i, level=step['level'], name=r['name'] or f"{level['name']} room {i + 1}",
                               polygon=[_map(crop, reg, p) for p in r['polygon']], state='settled')
                        for i, r in enumerate(fragment.get('rooms', []))]
            house['rooms'] = _merge_list(house['rooms'], incoming, 'room', house, build, step)
            notes.append(f"{level['name']}: {sum(w['level'] == step['level'] for w in house['walls'])} walls, "
                         f"{sum(o.get('wall') in {w['id'] for w in house['walls'] if w['level'] == step['level']} for o in house['openings'])} openings, "
                         f"{sum(r['level'] == step['level'] for r in house['rooms'])} rooms")
        elif kind == 'roof':
            reg, rms, _ = _roof_registration(build, result, plan)
            if (build.get('pause') or {}).get('step') == step['id']:
                reg = decision.get('registration', build['pause']['registration'])
            if rms > 1.5:
                _event(build, 'question', step=step['id'], text=f'Roof outline fit differs by {twin_register.feet_inches(rms)}. Please check it.')
            incoming = []
            for i, section in enumerate(fragment.get('sections', [])):
                points = [_map(crop, reg, p) for p in _corners(section['box'])]
                turn = round(reg['angle'] / 90) % 4
                ridge = section['ridge'] if turn % 2 == 0 else ('y' if section['ridge'] == 'x' else 'x')
                side = section.get('low_side')
                if side:
                    center = [(section['box'][0] + section['box'][2]) / 2, (section['box'][1] + section['box'][3]) / 2]
                    edge = center[:]
                    edge[0 if side[0] == 'x' else 1] = section['box'][{'x0': 0, 'y0': 1, 'x1': 2, 'y1': 3}[side]]
                    a, b = _map(crop, reg, center), _map(crop, reg, edge)
                    axis = 0 if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else 1
                    side = ('x' if axis == 0 else 'y') + ('1' if b[axis] > a[axis] else '0')
                incoming.append(_piece(build, step, 'roof', i, kind=section['kind'], rect=_bounds(points), ridge=ridge,
                                       low_side=side, plate=max((l['elevation'] + l['ceiling'] for l in house['levels']
                                           if _inside(_centroid(points), l.get('outline', []))),
                                           default=min(l['elevation'] + l['ceiling'] for l in house['levels'])),
                                       overhang=0, pitch=6, pitch_source='default', state='settled'))
            house['roof']['sections'] = _merge_list(house['roof']['sections'], incoming, 'roof', house, build, step)
        elif kind == 'pitch':
            for pitch in fragment.get('pitches', []):
                for section in house['roof']['sections']:
                    if section['id'] == pitch['section'] and not section.get('src', {}).get('person'):
                        section.update(pitch=pitch['pitch'], pitch_source='photos')
            notes.append(f"Roof: {len(house['roof']['sections'])} sections, pitches estimated from photos")
        elif kind == 'plot':
            reg = build['pause']['registration']
            plan['site']['lot'] = [_map(crop, reg, p) for p in fragment['lot']]
            if house is not None:
                transform = decision.get('transform', build['pause']['transform'])
                if house.get('position_from') != 'person':
                    house.update(deepcopy(transform))
                    if 'transform' in decision:
                        house['position_from'] = 'person'
                if survey_fit := build['pause'].get('survey_fit'):
                    notes.extend(_apply_placement_survey(house, survey_fit['evidence'], survey_fit['pose'],
                                                         survey_fit['review']))
                notes.append(f"Placed {house.get('name', house['id'])} on the lot, turned {house['rotation']:g}\N{DEGREE SIGN}")
        elif kind == 'fit':
            if house.get('position_from') != 'person':
                house.update(deepcopy(decision.get('transform', fragment['transform'])))
                if 'transform' in decision:
                    house['position_from'] = 'person'
            else:
                notes.append('Kept the building where you placed it.')
            if 'survey' in fragment:
                notes.extend(_apply_placement_survey(house, fragment['survey'], fragment['survey_pose'],
                                                     fragment['survey_review']))
            elif any(p.get('photo_measure') for p in twin_plan.porches(house)):
                notes.extend(twin_place.apply_survey(house, {}, {}))
        elif kind == 'site':
            reg = ((twin_store.place()['lot'].get('placement') or build.get('placement'))['registration']
                   if is_lot else twin_store.registration(step['source'], step['page'], None))
            site = plan['site']
            for name in ('pool', 'fire_pit'):
                old = site.get(name)
                if name in fragment:
                    raw = fragment[name]
                    fields = ({'polygon': [_map(crop, reg, p) for p in raw['polygon']], 'depth': raw.get('depth_ft', 5)}
                              if name == 'pool' else {'at': _map(crop, reg, raw['at']), 'radius': raw['radius_ft']})
                    piece = _piece(build, step, 'site', name, **fields, state='settled')
                    if isinstance(old, list) or not (old or {}).get('src', {}).get('person'):
                        pieces = _merge_list(site_pieces(old), [piece], 'site', house, build, step)
                        site[name] = pieces if isinstance(old, list) else pieces[-1] if pieces else None
                elif (step.get('reread') or build.get('existing')) and old:
                    kept = [p for p in site_pieces(old) if p.get('src', {}).get('person') or p.get('src', {}).get('step') != step['id']]
                    site[name] = kept if isinstance(old, list) else kept[0] if kept else None
            incoming = [_piece(build, step, 'site', i, kind=h['kind'], polygon=[_map(crop, reg, p) for p in h['polygon']], state='settled')
                        for i, h in enumerate(fragment.get('hardscape', []))]
            site['hardscape'] = _merge_list(site['hardscape'], incoming, 'site', house, build, step)
            incoming = [_piece(build, step, 'site', f'edge-{i}', points=[_map(crop, reg, w[p]) for p in ('from', 'to')],
                               height=w['height_ft'], state='settled') for i, w in enumerate(fragment.get('retaining_walls', []))]
            site['edges'] = _merge_list(site['edges'], incoming, 'site', house, build, step)
        elif kind == 'finishes':
            kit = twin_library.kit('modern_farmhouse')
            if build['inputs'].get('part') is not None:
                materials = {}
                allowed = {v['asset'] for v in kit['materials'].values()}
                for role, value in fragment.get('materials', {}).items():
                    problems = []
                    validated = twin_draft._materials({'materials': {role: value}}, kit, problems)
                    if role not in kit['materials']:
                        notes.append('A finish outside the kit was left out.')
                    elif not problems or value.get('id') not in allowed:
                        materials[role] = validated[role]
                        if problems:
                            notes.append(f"Used the kit default for the {role.replace('_', ' ')} finish.")
                    else:
                        notes.append(f"The {role.replace('_', ' ')} finish had an invalid colour and was left out.")
                target_materials = house.setdefault('materials', {})
            else:
                problems = []
                materials = twin_draft._materials({'materials': fragment.get('materials', {})}, kit, problems)
                if problems:
                    notes.append('Some finishes used the kit defaults.')
                target_materials = plan['materials']
            target_materials.update({k: v for k, v in materials.items()
                                     if not (isinstance(target_materials.get(k), dict)
                                             and target_materials[k].get('src', {}).get('person'))})
        elif kind == 'compose':
            yard = {name: deepcopy(plan['site'][name]) for name in ('beds', 'planting', 'edges')}
            protected = {name: [p for p in plan['site'][name] if p.get('src', {}).get('person')]
                         for name in ('beds', 'planting', 'edges')}
            plan, compose_notes = twin_compose.compose(plan, twin_library.kit('modern_farmhouse'), seed=1)
            if keep_yard:
                plan['site'].update(yard)
                notes.append('Kept your yard. Plants and beds are laid out only in an empty yard.')
                notes.extend(n for n in compose_notes if n.startswith('Foundations were skipped'))
            else:
                notes.extend(compose_notes)
            for name, people in (() if keep_yard else protected.items()):
                for piece in plan['site'][name]:
                    if piece.get('by') == 'compose' and not piece.get('src', {}).get('person'):
                        piece['src'] = {'sheet': '', 'page': 1, 'step': step['id']}
                plan['site'][name] = _merge_list(
                    people, [p for p in plan['site'][name] if not p.get('src', {}).get('person')],
                    'site', house, build)
        if kind == 'draft' and house:
            rooms = _accepted_rooms_steps(build, result, house)
            _retire_obsolete_rooms(build, rooms, house, notes)
        collections = [house['walls'], house['openings'],
                       house['rooms'], house['roof']['sections']] if house else []
        generated = [p for pieces in collections for p in pieces if from_step(p)]
        for piece in generated:
            if 'confidence' in fragment:
                if not piece.get('src', {}).get('person'):
                    piece['confidence'] = fragment['confidence']
            if kind not in ('draft', 'draft_rooms', 'draft_tiles') and not piece.get('src', {}).get('person'):
                ghosts.append(piece)
        normalized, problems = twin_plan.normalize(plan)
        if problems:
            logger.warning('%s: some pieces need checking against the drawing.', step['label'])
        target = _house(normalized, build)
        merged_walls = set()
        wall_check_removed = set()
        if target is not None:
            if kind == 'stair_detail' and not pending_stairs:
                _check_stair_headroom(target, notes)
                if settled:
                    settled[:] = [s for s in target['stairs'] if s['id'] == step['stair']]
            if kind == 'draft_tiles':
                notes.extend(twin_joints.snap(target, fixed_walls=[
                    w['id'] for w in target['walls'] if w.get('src', {}).get('step') != step['id']],
                    preserve_directions=True))
            elif kind != 'stair_detail':
                notes.extend(twin_joints.snap(target, preserve_directions=True))
            if kind == 'draft_rooms':
                _check_draft_rooms(target, step, notes, merged_walls, before_rooms)
                if result.get('drawn_walls'):
                    before_check = {wall['id'] for wall in target['walls']}
                    try:
                        report = _apply_drawn_walls(target, build, step, result['drawn_walls'],
                                                    matched_wall_tombstones=matched_wall_tombstones)
                    except Exception:
                        logger.info('Could not check the walls drawn for %s', step['label'], exc_info=True)
                    else:
                        if report:
                            if report['vacated_garages']:
                                _recover_garage_windows(build, step['level'], target, report['vacated_garages'])
                            if report['split'] and wall_check_receipt:
                                round_step.update(wall_check_receipt=wall_check_receipt,
                                                  wall_check_read=wall_check_read,
                                                  wall_check_notes=report['notes'])
                            wall_check_removed = before_check - {wall['id'] for wall in target['walls']}
                            logged = {event.get('text') for event in build['events']
                                      if event.get('step') == step['id'] and event['type'] == 'log'}
                            notes.extend(note for note in report['notes'] if note not in logged)
            if kind in ('draft', 'draft_rooms', 'draft_tiles'):
                duplicates = _dedupe_wall_openings(target, notes)
                if duplicates:
                    collections = [[p for p in pieces if p['id'] not in duplicates] for pieces in collections]
            if kind == 'draft':
                if _check_draft(target) or result.get('fallback_failed'):
                    _pause_draft(build, step)
                # Checks can ghost another level. Use one final successor set
                # for both geometry retirement and the persisted step list.
                rooms = _accepted_rooms_steps(build, result, target)
                retired = _retire_obsolete_rooms(build, rooms, target, notes)
                # Include pieces already dropped by normalize in the deliberate
                # retirement, so their absence cannot become a geometry warning.
                retired.update(_retire_obsolete_rooms(build, rooms, house, notes))
                # Intentional retirement is not invalid geometry, including an
                # opening on a retired wall that normalize already left out.
                collections = [[p for p in pieces if p.get('id') not in retired
                                and p.get('wall') not in retired] for pieces in collections]
                _sync_rooms_steps(build, rooms)
            # fit/compose publish placement and landscaping, rather than reads
            # of this building. Check its joints with its last settled read.
            reads = [s for s in build['steps'] if s['kind'] not in
                     ('fit', 'compose', 'plot', 'site', 'lot')]
            if reads and step is reads[-1]:
                notes.extend(twin_joints.report(target))
        target_collections = [target['walls'], target['openings'], target['rooms'], target['roof']['sections']] if target else []
        if kind in ('draft', 'draft_rooms', 'draft_tiles'):
            extra = target['levels'] + target['roof'].get('extensions', []) + target.get('stairs', [])
            extra.extend(twin_plan.porches(target))
            ghosts.extend(p for p in [*extra, *(p for c in target_collections for p in c)]
                          if from_step(p) and p.get('state') == 'ghost')
            settled.extend(p for p in extra if p.get('src', {}).get('step') == step['id']
                           and p.get('state') != 'ghost')
        if kind == 'walls' and result.get('wall_count', len(incoming)):
            settled_ids = {w['id'] for w in target['walls'] if w.get('state') != 'ghost'}
            if sum(w['id'] in settled_ids for w in incoming) < result.get('wall_count', len(incoming)) / 2:
                _event(build, 'question', step=step['id'], text='Fewer than half of these walls could settle. Please check the walls.')
        for collection in target_collections:
            settled.extend(p for p in collection if from_step(p) and p.get('state') != 'ghost')
        checked = list(zip(collections, target_collections,
                           ('wall', 'opening', 'room', 'roof section'),
                           ('walls', 'openings', 'rooms', 'roof sections')))
        for name, singular, plural in (
                ('hardscape', 'paved area', 'paved areas'), ('edges', 'yard edge', 'yard edges'),
                ('beds', 'planting bed', 'planting beds'), ('planting', 'plant', 'plants'),
                ('furniture', 'furnishing', 'furnishings'), ('terraces', 'terrace', 'terraces')):
            checked.append((plan['site'].get(name, []), normalized['site'][name], singular, plural))
        for name, noun in (('pool', 'pool'), ('fire_pit', 'fire pit')):
            before, after = plan['site'].get(name), normalized['site'].get(name)
            checked.append((site_pieces(before), site_pieces(after), noun, noun + 's'))
        dropped = set()
        summaries = []
        for pieces, kept_pieces, singular, plural in checked:
            kept_ids = {p.get('id') for p in kept_pieces}
            missing = [p for p in pieces if p.get('id') not in kept_ids
                       and (singular != 'wall' or p.get('id') not in merged_walls | wall_check_removed)]
            if not missing:
                continue
            dropped.update(p.get('id') for p in missing)
            count = len(missing)
            verb = 'was' if count == 1 else 'were'
            noun = singular if count == 1 else plural
            if singular == 'opening' and all(
                    twin_plan._opening_error(p, {w['id']: w for w in house['walls']}, {}) == 'outside the wall span'
                    for p in missing):
                reason = 'outside its wall' if count == 1 else 'outside their walls'
            else:
                reason = 'invalid after checking the drawing'
            summaries.append(f'{count} {noun} {verb} {reason} and {verb} left out')
        if merged_walls:
            count = len(merged_walls)
            notes.append('1 draft wall was merged into a rooms wall.' if count == 1 else
                         f'{count} draft walls were merged into rooms walls.')
        if dropped:
            notes.append('; '.join(summaries) + '.')
            ghosts[:] = [p for p in ghosts if p['id'] not in dropped]
        elif problems:
            notes.append('Some pieces need checking against the drawing.')
        if kind in ('outline', 'registration'):
            settled.append(next(l for l in target['levels'] if l['id'] == step['level']))
        for name in ('hardscape', 'edges', 'planting', 'beds', 'furniture'):
            settled.extend(p for p in normalized['site'][name] if p.get('src', {}).get('step') == step['id'])
        settled.extend(p for name in ('pool', 'fire_pit') for p in site_pieces(normalized['site'].get(name))
                       if p.get('src', {}).get('step') == step['id'])
        return normalized

    def publish_state(row):
        if draft_tombstones is not None:
            row['tombstones'] = deepcopy(draft_tombstones)
        if lot_state is not None:
            row['place']['lot'] = deepcopy(lot_state)
            twin_store._set_registration(row, step['source'], step['page'], None, build['pause']['registration'])

    twin_store.update_current(mutate, kind='build', step=round_step,
                              generation=build['generation'], cost=build['cost'],
                              state_mutator=publish_state,
                              preserve_joint_order=kind == 'draft_rooms' and bool(result.get('drawn_walls')))
    if not is_lot:
        published = _house(twin_store.current(), build)
        if published is not None:
            notes.extend(_published_room_notes(published))
        if kind == 'draft':
            floor_plans = _register_draft(result, published)
            _sync_detail_steps(build, published, floor_plans, notes)
            if not any(s['kind'] == 'stair_detail' and s['status'] != 'done' for s in build['steps']):
                _publish_stair_headroom(build, round_step, notes)
    if kind in ('outline', 'registration', 'plot') and not is_lot:
        reg = decision.get('registration', build['pause']['registration']) if kind != 'plot' else build['pause']['registration']
        if 'registration' in decision:
            reg = {**reg, 'source': 'person'}
        twin_store.set_registration(step['source'], step['page'], step['level'], reg)
    if kind in ('outline', 'registration'):
        _expand(build, step, result)
    step.pop('reread', None)
    step.pop('recompose', None)
    step.pop('replay', None)
    step.pop('removed_steps', None)
    for note in notes:
        if not note.startswith('Review stairs ') or not any(e.get('text') == note for e in build['events']):
            _event(build, 'log', step=step['id'], text=note)
    for ghost in {p['id']: p for p in ghosts}.values():
        _ghost(build, step, ghost, ghost.get('why', ''))
    _event(build, 'settled', step=step['id'], pieces=settled)


def answer(build_id, step_id, decision):
    with twin_store.LIFECYCLE, _LOCK:
        build = _get(build_id)
        if build['state'] != 'paused' or build['pause']['step'] != step_id:
            raise ValueError('This step is not waiting for an answer.')
        step = next(s for s in build['steps'] if s['id'] == step_id)
        if not isinstance(decision, dict) or len(decision) != 1:
            raise ValueError('Accept the step or provide its registration or placement.')
        decision = deepcopy(decision)
        if decision.get('skip') is True:
            # Skipping walks the editor's queue; it never settles or resumes a step.
            return status(build_id)
        if step['kind'] == 'draft':
            raise ValueError('The drawings could not be read as one building. Try again.')
        if 'registration' in decision:
            if step['kind'] not in ('outline', 'registration', 'roof'):
                raise ValueError('This step needs a placement decision.')
            try:
                reg = decision['registration']
                if not isinstance(reg, dict):
                    raise ValueError()
                origin, offset = reg.get('origin_px', [0, 0]), reg.get('offset', [0, 0])
                if (not isinstance(origin, (list, tuple)) or len(origin) != 2
                        or not isinstance(offset, (list, tuple)) or len(offset) != 2
                        or not all(type(v) in (int, float) and math.isfinite(v)
                                   for v in [reg['scale'], reg.get('angle', 0), *origin, *offset])):
                    raise ValueError()
                decision['registration'] = twin_register.make(reg['scale'], reg.get('angle', 0), origin, offset)
            except (KeyError, TypeError, ValueError, OverflowError):
                raise ValueError('Registration needs a positive scale, angle and two-number origin and offset.') from None
        elif 'transform' in decision:
            transform = decision['transform']
            if (step['kind'] not in ('plot', 'fit') or build['inputs'].get('part') == 'lot' or not isinstance(transform, dict)
                    or not isinstance(transform.get('position'), (list, tuple)) or len(transform['position']) != 2
                    or not all(type(v) in (int, float) and -1e308 <= v <= 1e308
                               for v in [*transform['position'], transform.get('rotation')])):
                raise ValueError('Placement needs a position and rotation.')
            decision['transform'] = {'position': list(transform['position']), 'rotation': transform['rotation']}
        elif decision.get('accept') is not True:
            raise ValueError('Accept the step or provide its registration or placement.')
        try:
            result = json.loads(_cache_path(build, step).read_text(encoding='utf-8'))
            _settle(build, step, result, decision)
        except twin_store.StaleGeneration:
            raise
        except Exception as exc:
            logger.exception('%s could not be accepted.', step['label'])
            _event(build, 'question', step=step['id'], text='This step needs checking. Adjust it or read it again.')
            _save(build)
            return status(build_id)
        step['status'] = 'done'
        build['pause'] = None
        runtime = _WORKERS.get(build_id, {})
        reader = runtime.get('reader') or twin_reads.read
        inline = runtime.get('inline', False)
        ticket = _launch(build, reader, inline)
    _dispatch(build, ticket, reader, inline)
    return status(build_id)


def reread(build_id, step_id, *, reader=None, inline=None, confirm=False):
    with twin_store.LIFECYCLE, _LOCK:
        build = _get(build_id)
        step = next((s for s in build['steps'] if s['id'] == step_id), None)
        if step is None:
            raise ValueError('Unknown build step.')
        if build['state'] == 'running':
            raise ValueError('Stop the build before rereading a step.')
        if _WORKERS.get(build_id, {}).get('busy'):
            raise ValueError('The build is still stopping; wait for its read to return.')
        if step['kind'] == 'compose' and yard_occupied() and confirm is not True:
            raise ValueError('Re-laying plants and beds may change your yard. Send confirm: true only after you approve it.')
        step['reread'] = True
        if step['kind'] == 'draft':
            # Rooms use this exact settled geometry, and placement uses its
            # outline. A new draft invalidates their cached answers too.
            for dependent in build['steps'][build['steps'].index(step) + 1:]:
                dependent.update(status='pending', reread=True)
                _cache_path(build, dependent).unlink(missing_ok=True)
        if step['kind'] in ('draft_tiles', 'stair_detail'):
            levels = {step['level'], step.get('upper')}
            for dependent in build['steps']:
                if dependent['kind'] == 'draft_rooms' and dependent['level'] in levels:
                    dependent.update(status='pending', reread=True)
                    _cache_path(build, dependent).unlink(missing_ok=True)
        if step['kind'] in ('outline', 'registration'):
            # Reproject cached coordinates through the accepted registration,
            # keeping each answer's original crop.
            # Higher registrations depend on the outline immediately below them.
            first = int(step['level'][1:])
            for dependent in build['steps']:
                if dependent['level'] and int(dependent['level'][1:]) >= first:
                    dependent.update(status='pending', reread=True, replay=True)
                    if dependent['kind'] in ('outline', 'registration'):
                        dependent.pop('expanded', None)
        _cache_path(build, step).unlink(missing_ok=True)
        step['status'] = 'pending'
        build['pause'] = None
        build['state'] = 'stopped'
        _save(build)
    return resume(build_id, reader=reader, inline=inline,
                  _recompose_step=step_id if step['kind'] == 'compose' and confirm is True else None)


def _idle(build, ticket):
    """Clear the worker's busy flag in the same lock that publishes its last
    state, so a tap right after a pause never sees a build still stopping."""
    runtime = _WORKERS.get(build['id'], {})
    if runtime.get('ticket') == ticket:
        runtime['busy'] = False


def _run(build, ticket, reader):
    successor = next_ticket = None
    step = None
    try:
        while True:
            result = None
            with twin_store.LIFECYCLE, _LOCK:
                if not _live(build, ticket):
                    return
                step = next((s for s in build['steps'] if s['status'] != 'done'), None)
                if step is None:
                    first_done = not any(e['type'] == 'done' for e in build['events'])
                    build['state'] = 'done'
                    _event(build, 'done')
                    _save(build)
                    _idle(build, ticket)
                    successor = _chain(build) if first_done else None
                    if successor is not None:
                        inline = _WORKERS[build['id']]['inline']
                        next_ticket = _launch(successor, reader, inline)
                    break
                step['status'] = 'running'
                _WORKERS[build['id']].pop('stream', None)
                if step['kind'] in ('draft', 'draft_rooms'):
                    _reset_stream(build, step)
                frame = _frame(build) if step['kind'] in ('draft', 'draft_rooms') else None
                _event(build, 'stage', step=step['id'], label=step['label'], **({'frame': frame} if frame else {}))
                _save(build)
            result = _obtain(build, step, reader, ticket)
            with twin_store.LIFECYCLE, _LOCK:
                if not _live(build, ticket) or result is None:
                    return
                _spend(build)
                if result['problems']:
                    logger.warning('%s: some parts of this drawing need checking.', step['label'])
                    _event(build, 'log', step=step['id'], text='Some parts of this drawing need checking.')
                if result.get('error'):
                    raise ValueError(result['error'])
                if step['kind'] == 'roof' and _roof_registration(build, result, _base(twin_store.current(), build))[2]:
                    _pause(build, step, result)
                    _save(build)
                    _idle(build, ticket)
                    return
                if step['pause'] and (step['kind'] != 'fit' or result['fragment'].get('why')):
                    _pause(build, step, result)
                    _save(build)
                    _idle(build, ticket)
                    return
                _settle(build, step, result)
                if build['state'] == 'paused':
                    _save(build)
                    _idle(build, ticket)
                    return
                step['status'] = 'done'
                _save(build)
        if successor is not None:
            _dispatch(successor, next_ticket, reader, inline)
    except (twin_store.StaleGeneration, twin_reads.Cancelled):
        return
    except twin_cost.CheckpointReached as exc:
        with twin_store.LIFECYCLE, _LOCK:
            if _live(build, ticket):
                _clear_recompose(build, ticket)
                _spend(build)
                build['state'] = 'checkpoint'
                step['status'] = 'pending'
                _event(build, 'checkpoint', step=step['id'], checkpoint=exc.checkpoint, total=exc.total)
                _save(build)
                _idle(build, ticket)
    except Exception as exc:
        with twin_store.LIFECYCLE, _LOCK:
            if _live(build, ticket):
                _clear_recompose(build, ticket)
                _spend(build)
                cached = _cache_path(build, step).is_file()
                retryable = cached or isinstance(exc, _ReadError)
                build['state'] = 'stopped' if retryable else 'failed'
                step['status'] = 'pending'
                streaming = _WORKERS.get(build['id'], {}).get('stream')
                if retryable and streaming:
                    _safe_keep_partial(build, step, ticket)
                logger.exception('%s could not finish.', step['label'])
                if step['kind'] in twin_reads.DETAIL_KINDS:
                    _event(build, 'log', step=step['id'], text=str(exc))
                _event(build, 'question' if retryable else 'error', step=step['id'],
                       text=('The reply ended before it was complete. Read it again.' if getattr(exc, 'dropped', False) else
                              ('The drawings could not be read.' + (' Read it again.' if streaming else '')) if step['kind'] == 'draft' else
                             'This drawing could not be read. Check the page and try reading it again.'))
                if cached and step['pause'] and isinstance(result, dict) and not result.get('error'):
                    try:
                        _pause(build, step, result)
                    except Exception:
                        pass
                _save(build)
                _idle(build, ticket)
            elif (_BUILDS.get(build['id']) is build and build['state'] == 'done'
                  and _WORKERS.get(build['id'], {}).get('ticket') == ticket
                  and build['generation'] == twin_store.generation()):
                _chain_failed(build)
                if successor is not None and next_ticket is not None:
                    _idle(successor, next_ticket)
                    successor['state'] = 'stopped'
                    _save(successor)
    finally:
        with twin_store.LIFECYCLE, _LOCK:
            try:
                if (_BUILDS.get(build['id']) is build
                        and _WORKERS.get(build['id'], {}).get('ticket') == ticket
                        and (_WORKERS[build['id']].get('recompose')
                             or any(s.get('recompose') for s in build['steps']))):
                    _clear_recompose(build, ticket)
                    if build['generation'] == twin_store.generation():
                        _save(build)
                if (step is not None and step['status'] != 'done' and build['state'] == 'stopped'
                        and _BUILDS.get(build['id']) is build
                        and _WORKERS.get(build['id'], {}).get('ticket') == ticket
                        and build['generation'] == twin_store.generation()):
                    _spend(build)
                    _safe_keep_partial(build, step, ticket)
                    step['status'] = 'pending'
                    _save(build)
            finally:
                _idle(build, ticket)


twin_store.build_running = running
twin_store.stop_builds_for_start_over = stop_for_start_over
