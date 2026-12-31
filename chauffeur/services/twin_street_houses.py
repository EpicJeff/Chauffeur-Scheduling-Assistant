"""Built-in street plans, isolated editor workspaces and atomic saved copies."""
import base64
from contextvars import ContextVar
from copy import deepcopy
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import time
import uuid
from functools import lru_cache

from services import twin_store as store, twin_plan, twin_model_bridge
from services.twin_porch_clip import inside

workspace = ContextVar('street_house_workspace', default=None)
_work_root = ContextVar('street_house_work_root', default=None)
RESET_MESSAGE = 'This street house was reset. Open it again.'
ASSETS = Path(__file__).resolve().parents[1] / 'static/twin/neighbourhood'
log = logging.getLogger(__name__)
# What reading a missing or damaged file raises. Any other OSError means the file
# could not be read just now: it must surface, because a retry may well succeed.
DAMAGED = (FileNotFoundError, ValueError, LookupError, TypeError, AttributeError)
HEADERS = {'version', 'id', 'class', 'elastic', 'max_stretch', 'frontage_ft',
           'depth_ft', 'fixed_axes', 'optional', 'source', 'accent_finishes', 'natural_bricks', 'plan',
           'stretch', 'street_slab', 'fit_outline', 'derived_openings_skipped'}


@lru_cache(maxsize=1)
def builtins():
    return {p.stem: p for p in (ASSETS / 'templates').glob('*.json')
            if not p.name.endswith('.trace.json')}


def root(ident):
    if not isinstance(ident, str) or not re.fullmatch(r'[a-z0-9_-]{1,48}', ident) or ident not in builtins():
        raise ValueError('No such street house.')
    return Path(store.DATA_DIR) / 'street_houses' / ident


def workspace_dir():
    override = _work_root.get()
    if override is not None:
        return override
    return root(workspace.get()) / 'work'


def _meta_path():
    return Path(store.DATA_DIR) / 'street_houses' / 'meta.json'


def _read_meta():
    try:
        data = _json(_meta_path())
        return data if isinstance(data, dict) else {}
    except DAMAGED:
        return {}


def _work_counters(ident):
    gen, high = 0, 0
    folder = root(ident) / 'work'
    try:
        state = _json(folder / 'state.json')
        if isinstance(state, dict):
            if type(state.get('generation')) is int:
                gen = max(gen, state['generation'])
            if type(state.get('last_round')) is int:
                high = max(high, state['last_round'])
            if type(state.get('current')) is int:
                high = max(high, state['current'])
            for item in state.get('rounds', []):
                if isinstance(item, dict) and type(item.get('id')) is int:
                    high = max(high, item['id'])
    except DAMAGED:
        pass
    # The round files still say how far a workspace got when its state does not.
    for path in (folder / 'rounds').glob('*.json'):
        if re.fullmatch(r'[0-9]{1,15}', path.stem):
            high = max(high, int(path.stem))
    return gen, high


def _next_counters(ident):
    meta = _read_meta()
    entry = meta.get(ident) if isinstance(meta.get(ident), dict) else {}
    saved_gen = entry['generation'] if type(entry.get('generation')) is int else 0
    saved_round = entry['last_round'] if type(entry.get('last_round')) is int else 0
    work_gen, work_round = _work_counters(ident)
    # The clock keeps generations rising even when meta.json was damaged and the
    # workspace is gone. Milliseconds, so two opens in one second still differ.
    return max(saved_gen, work_gen, int(time.time() * 1000)) + 1, max(saved_round, work_round)


def _record_counters(ident, gen, last_round):
    meta = _read_meta()
    entry = meta.get(ident) if isinstance(meta.get(ident), dict) else {}
    saved_gen = entry['generation'] if type(entry.get('generation')) is int else 0
    saved_round = entry['last_round'] if type(entry.get('last_round')) is int else 0
    meta[ident] = {'generation': max(saved_gen, gen), 'last_round': max(saved_round, last_round)}
    store.atomic_json(_meta_path(), meta)


def _usable(ident):
    """False for a missing or damaged workspace; a failed read is raised."""
    folder = root(ident) / 'work'
    try:
        state = _json(folder / 'state.json')
        current, rounds = state.get('current'), state.get('rounds')
        if type(state.get('generation', 0)) is not int or type(current) is not int:
            return False
        if not isinstance(rounds, list) or not all(isinstance(r, dict) and type(r.get('id')) is int for r in rounds):
            return False
        if not any(r['id'] == current for r in rounds):
            return False
        (folder / 'rounds' / f'{current}.json').stat()
        if not isinstance(_json(folder / 'opened.json'), dict):
            return False
        return isinstance(base_template(ident), dict)
    except DAMAGED:
        return False


def workspace_ready(ident):
    try:
        root(ident)
    except ValueError:
        return False
    return _usable(ident)


def _baseline(ident):
    """What the unsaved-changes marker compares with, or None when it is missing or damaged."""
    try:
        value = _json(root(ident) / 'work/baseline.json')
        return value if isinstance(value, dict) else None
    except DAMAGED:
        return None


def _has_edits(ident):
    folder = root(ident) / 'work'
    return (folder / 'state.json').exists() or any((folder / 'rounds').glob('*.json'))


def _sweep(ident):
    """Remove what a stopped open or save left behind; never the workspaces or the pointer."""
    folder = root(ident)
    try:
        entries = list(folder.iterdir())
    except OSError:
        return
    try:
        pointer = _pointer(ident) or {}
        keep = {pointer.get('rev'), pointer.get('previous_rev')}
    except (OSError, *DAMAGED):
        keep = None  # Nobody knows which copy is current, so every copy stays.
    for path in entries:
        try:
            if path.name.startswith('.work-') and path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            elif path.name.startswith('tmp') and path.is_file():
                path.unlink()
            elif keep is not None and re.fullmatch(r'[a-f0-9]{64}\.(json|bin)', path.name) and path.stem not in keep:
                path.unlink()
        except OSError:
            log.warning('Could not remove a street house leftover: %s/%s', ident, path.name)


def documents(ids=()):
    """Yield every saved street copy plan and street workspace round document.

    With ids, files whose text holds none of them are skipped without parsing:
    there can be 50 rounds for each of 42 plans.
    """
    needles = [value.encode('utf-8') for value in ids]

    def mentioned(content):
        return not needles or any(needle in content for needle in needles)

    for ident in sorted(builtins()):
        folder = root(ident)
        if not folder.is_dir():
            continue
        try:
            pointer = _pointer(ident)
            if pointer and mentioned((folder / (pointer['rev'] + '.json')).read_bytes()):
                plan = _copy(ident)['template'].get('plan')
                if isinstance(plan, dict):
                    yield plan
        except (OSError, *DAMAGED):
            log.warning('Could not inspect street house copy: %s', ident)
        # A workspace that was set aside may still be recovered, with its materials.
        for work in ('work', 'work-damaged'):
            for path in sorted((folder / work / 'rounds').glob('*.json')):
                if path.name.endswith('.state.json'):
                    continue
                try:
                    content = path.read_bytes()
                    doc = json.loads(content) if mentioned(content) else None
                    if isinstance(doc, dict):
                        yield doc
                except (OSError, ValueError):
                    log.warning('Could not inspect street house round %s/%s', ident, path.name)


def _json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def _bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8')


def _write_bytes(target, content):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _pointer(ident):
    try:
        row = _json(root(ident) / 'copy.json')
        if not isinstance(row, dict) or not isinstance(row.get('rev'), str) or not re.fullmatch(r'[a-f0-9]{64}', row['rev']):
            raise ValueError('Invalid copy revision.')
        prev = row.get('previous_rev')
        if prev is not None and (not isinstance(prev, str) or not re.fullmatch(r'[a-f0-9]{64}', prev)):
            raise ValueError('Invalid previous copy revision.')
        return row
    except FileNotFoundError:
        return None


def revision():
    rows = []
    for ident in sorted(builtins()):
        try:
            row = _pointer(ident)
            if row:
                rows.append([ident, row['rev']])
        except (OSError, ValueError, KeyError, TypeError):
            log.warning('Damaged street house pointer: %s', ident)
    return rows


def _copy(ident):
    row = _pointer(ident)
    if not row:
        return None
    rev = row['rev']
    template = (root(ident) / (rev + '.json')).read_bytes()
    light = (root(ident) / (rev + '.bin')).read_bytes()
    if hashlib.sha256(template + light).hexdigest() != rev:
        raise ValueError('Damaged street house copy.')
    return {'id': ident, 'rev': rev, 'template': json.loads(template)}


def copies():
    with store.LIFECYCLE:
        rows = []
        for ident, _ in revision():
            try:
                rows.append(_copy(ident))
            except (OSError, ValueError, KeyError, TypeError):
                log.warning('Damaged street house copy: %s', ident)
        return {'copies': rows}


def opened_plan(ident):
    return _json(root(ident) / 'work/opened.json')


def plan_name(ident):
    return ident.replace('_', ' ').replace('-', ' ').title()


def base_template(ident):
    try:
        return _json(root(ident) / 'work/base.json')
    except FileNotFoundError:
        # Older workspaces did not record their source; fall back to the built-in.
        return _json(builtins()[ident])


def list_plans():
    styles = {}
    for path in sorted((ASSETS / 'kits').glob('*.json')):
        for ident in _json(path).get('templates', []):
            styles.setdefault(ident, []).append(path.stem)
    result = []
    with store.LIFECYCLE, store._LOCK:
        for ident, path in sorted(builtins().items()):
            template = _json(path)
            try:
                pointer = _pointer(ident)
            except (OSError, ValueError, KeyError, TypeError):
                log.warning('Damaged street house pointer: %s', ident)
                pointer = None
            token = workspace.set(ident)
            try:
                working = False
                if workspace_ready(ident):
                    baseline = _baseline(ident)
                    working = store.current() != baseline or baseline is None
            except DAMAGED:
                log.warning('Damaged street house workspace: %s', ident)
            except OSError:
                # Not readable just now: say unsaved rather than hide a person's edits.
                log.warning('Could not read street house workspace: %s', ident)
                working = True
            finally:
                workspace.reset(token)
            result.append({**{k: template[k] for k in ('id', 'frontage_ft', 'depth_ft')},
                           'name': plan_name(ident),
                           **({'thumbnail': pointer.get('thumbnail')} if pointer else {}),
                           'style': styles.get(ident, []), 'edited': bool(pointer),
                           'rev': pointer['rev'] if pointer else None, 'working': working})
    return result


def _saved_size(ident):
    """The size of the house on the street now, or None while it has no copy."""
    try:
        saved = _copy(ident)
    except DAMAGED:
        return None
    return {key: saved['template'].get(key) for key in ('frontage_ft', 'depth_ft')} if saved else None


def _outside_face(building, wall):
    """The face the twin takes for the outside one; twin_generator.wallNormal."""
    outline = next((l.get('outline') for l in building['levels'] if l['id'] == wall['level']), None) or []
    (x0, y0), (x1, y1) = wall['from'], wall['to']
    length = math.hypot(x1 - x0, y1 - y0)
    if len(outline) < 3 or not length:
        return None
    return 'left' if inside(outline, [(x0 + x1) / 2 + (y1 - y0) / length * .1,
                                      (y0 + y1) / 2 - (x1 - x0) / length * .1]) else 'right'


def _keep_outside_faces(plan, opened, model):
    """Opening joins corners, which can shift a wall over its floor's outline.

    The outline then names the wrong face as the outside one. Such a wall says
    which one the street shows. The next save works the faces out again.
    """
    was, now = plan['buildings'][0], opened['buildings'][0]
    held = {w['id']: w for w in model['buildings'][0]['walls']}
    for wall in now['walls']:
        if not wall.get('exterior') or wall.get('kind') == 'separator':
            continue
        whole = max((w for w in was['walls'] if w['level'] == wall['level'] and w.get('exterior')
                     and re.fullmatch(re.escape(w['id']) + r'(~\d+)*', wall['id'])),
                    key=lambda w: len(w['id']), default=None)
        if whole is None:
            continue
        shown = (whole.get('outside_faces') or [_outside_face(was, whole)])[0]
        ahead = sum((wall['to'][i] - wall['from'][i]) * (whole['to'][i] - whole['from'][i]) for i in (0, 1))
        if shown and ahead < 0:
            shown = 'left' if shown == 'right' else 'right'
        usual = _outside_face(now, wall)
        if shown and usual and shown != (wall.get('outside_faces') or [usual])[0]:
            for row in (wall, held[wall['id']]):
                row['outside_faces'] = [shown]


def open_work(ident, source='work'):
    folder = root(ident) / 'work'
    aside = root(ident) / 'work-damaged'
    if source not in ('work', 'copy', 'original'):
        raise ValueError('Choose work, copy or original.')
    with store.LIFECYCLE, store._LOCK:
        token = workspace.set(ident)
        try:
            if source == 'work' and workspace_ready(ident):
                try:
                    opened = opened_plan(ident)
                    template = base_template(ident)
                    current_round = store.current_id()
                    gen = store.generation()
                    if store.current() is None:
                        raise ValueError('Empty street house workspace.')
                    if _baseline(ident) is None:
                        # Only the unsaved-changes marker is lost. The plan as it was
                        # opened errs towards showing the edits as unsaved.
                        store.atomic_json(folder / 'baseline.json', opened)
                    _sweep(ident)
                    return {'id': ident, 'round': current_round, 'generation': gen,
                            'opened': opened, 'template': template, 'from': 'work',
                            'saved': _saved_size(ident)}
                except DAMAGED:
                    log.warning('Damaged street house workspace %s; rebuilding', ident)
            # Nobody asked to drop these edits, so a damaged workspace is set aside.
            keep = source == 'work' and _has_edits(ident)
            saved = None
            if source != 'original':
                try:
                    saved = _copy(ident)
                except DAMAGED:
                    log.warning('Damaged street house copy %s; falling back to original', ident)
            template = saved['template'] if saved else _json(builtins()[ident])
            plan, _ = twin_plan.normalize(template['plan'])
            # Both faces of a wall are seen only while the room beside it has no
            # roof. The editor cannot keep that right while a person works, and
            # the next save works it out again.
            for building in plan['buildings']:
                for wall in building['walls']:
                    if len(wall.get('outside_faces', ())) == 2:
                        del wall['outside_faces']
            model, _ = twin_model_bridge.assemble(plan)
            if not saved:
                model['buildings'][0]['name'] = plan_name(ident)
            # A hosted cross gable cannot describe every traced dormer. Keep
            # authored roofs independent when hosting changes their shape or
            # level (including planes that collapse inside a shed roof).
            from services import twin_model_roofs
            for building in model['buildings']:
                authored = next(b for b in plan['buildings'] if b['id'] == building['id'])
                sections = {s['id']: s for s in authored.get('roof', {}).get('sections', [])}
                roofs = {r['id']: r for r in building['roofs']}
                for dormer in list(building.get('dormers', [])):
                    flat = twin_model_bridge._dormer_sections(dormer, roofs.get(dormer.get('roof')))
                    section = sections.get(dormer['id'])
                    if section and any(
                        s.get('kind') == section.get('kind')
                        and s.get('level') == section.get('level')
                        and s['rect'][0] < s['rect'][2] and s['rect'][1] < s['rect'][3]
                        and all(abs(a - b) <= .35 for a, b in zip(
                            s['rect'] + [s['plate']], section['rect'] + [section['plate']]))
                        for s in flat
                    ):
                        continue
                    if section:
                        building['roofs'].append(twin_model_roofs.from_section(section))
                        building['dormers'].remove(dormer)
            opened = twin_model_bridge.flatten(model)
            _keep_outside_faces(template['plan'], opened, model)
            next_gen, last_round = _next_counters(ident)
            folder.parent.mkdir(parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix='.work-', dir=folder.parent))
            old, moved = None, []

            def move(source_path, target):
                os.rename(source_path, target)
                moved.append((source_path, target))

            try:
                stage_token = _work_root.set(stage)
                try:
                    row = store._state()
                    row['generation'] = next_gen
                    row['last_round'] = last_round
                    store._append_round(row, model, 'load')
                    store.atomic_json(stage / 'opened.json', opened)
                    store.atomic_json(stage / 'base.json', template)
                    store.atomic_json(stage / 'baseline.json', opened)
                finally:
                    _work_root.reset(stage_token)
                # Before the swap: a counter that ran ahead is harmless, one left behind is not.
                _record_counters(ident, next_gen, row['current'])
                if folder.exists():
                    retired = folder.parent / f'.work-old-{uuid.uuid4().hex}'
                    if not keep:
                        move(folder, retired)
                        old = retired
                    else:
                        if aside.exists():
                            move(aside, retired)
                            old = retired
                        move(folder, aside)
                os.rename(stage, folder)
                stage = None
            except Exception:
                for source_path, target in reversed(moved):
                    try:
                        os.rename(target, source_path)
                    except OSError:
                        log.warning('Could not put street house folder back: %s', target)
                        break
                old = None
                raise
            finally:
                if stage is not None and stage.exists():
                    shutil.rmtree(stage, ignore_errors=True)
                if old is not None and old.exists():
                    shutil.rmtree(old, ignore_errors=True)
                store._invalidate_reads()
            if source == 'original' and aside.exists():
                shutil.rmtree(aside, ignore_errors=True)
            _sweep(ident)
            return {'id': ident, 'round': row['current'], 'generation': row['generation'],
                    'opened': opened, 'template': template, 'from': 'copy' if saved else 'original',
                    'saved': _saved_size(ident)}
        finally:
            workspace.reset(token)


def _light(data, ident):
    if len(data) < 8:
        raise ValueError('Invalid light header.')
    magic, size = struct.unpack('<II', data[:8])
    if magic != 0x314c424e or size < 2 or size % 4 or 8 + size > len(data):
        raise ValueError('Invalid light header.')
    header = json.loads(data[8:8 + size])
    _bytes(header)  # finite numbers, including header metadata
    if not isinstance(header, dict) or header.get('version') != 1 or header.get('id') != ident or not isinstance(header.get('hash'), str) or not header['hash']:
        raise ValueError('Light version or id does not match.')


def save_copy(ident, body):
    folder = root(ident)
    with store.LIFECYCLE, store._LOCK:
        token = workspace.set(ident)
        try:
            if not workspace_ready(ident):
                raise store.StaleGeneration(RESET_MESSAGE)
            generation = body.get('generation')
            if generation is not None and type(generation) is not int:
                raise ValueError('Invalid street house generation.')
            if generation is None or generation != store.generation():
                raise store.StaleGeneration(RESET_MESSAGE)
            if type(body.get('round')) is not int or body['round'] != store.current_id():
                raise store.StaleRound('The street house has changed. Read it again before saving.')
            template = deepcopy(body.get('template'))
            if not isinstance(template, dict) or set(template) - HEADERS or template.get('id') != ident or template.get('optional') != []:
                raise ValueError('Invalid street house template header.')
            if len(_bytes(template)) > 2 * 1024 * 1024:
                raise ValueError('The template exceeds 2 MB.')
            plan = template.get('plan')
            if not isinstance(plan, dict) or len(plan.get('buildings', [])) != 1:
                raise ValueError('A street house needs exactly one building.')
            _, notes = twin_plan.normalize(plan)
            if notes:
                raise ValueError('The plan needs repairs: ' + '; '.join(notes))
            from services.twin_house_saves import _thumbnail
            thumbnail = _thumbnail(body.get('thumbnail'))
            encoded = body.get('light')
            if not isinstance(encoded, str) or len(encoded) > (1024 * 1024 + 2) // 3 * 4:
                raise ValueError('The light file exceeds 1 MB.')
            try:
                light = base64.b64decode(encoded, validate=True)
            except ValueError as exc:
                raise ValueError('Invalid light file encoding.') from exc
            if len(light) > 1024 * 1024:
                raise ValueError('The light file exceeds 1 MB.')
            _light(light, ident)
            template['source'] = _json(builtins()[ident])['source']
            data = _bytes(template)
            rev = hashlib.sha256(data + light).hexdigest()
            try:
                previous = _pointer(ident)
            except DAMAGED:
                previous = None
            previous_rev = (previous['rev'] if previous and previous['rev'] != rev
                            else previous.get('previous_rev') if previous else None)
            # Every immutable payload is durable before the atomic pointer moves.
            for suffix, content in (('.json', data), ('.bin', light)):
                _write_bytes(folder / (rev + suffix), content)
            pointer_row = {'rev': rev, 'thumbnail': thumbnail}
            if previous_rev and previous_rev != rev:
                pointer_row['previous_rev'] = previous_rev
            store.atomic_json(folder / 'copy.json', pointer_row)
            # Updating the dirty marker and retiring old files are best effort after commit.
            # Keep the previous light file for one revision so a view that has just read
            # the previous list still loads it cleanly.
            try:
                store.atomic_json(folder / 'work/baseline.json', store.current())
                if previous and previous['rev'] != rev:
                    (folder / (previous['rev'] + '.json')).unlink(missing_ok=True)
            except OSError:
                log.warning('Could not clean up street house %s', ident)
            _sweep(ident)
        finally:
            workspace.reset(token)
    store.notify_change()
    return {'id': ident, 'rev': rev}


def delete(ident):
    with store.LIFECYCLE, store._LOCK:
        next_gen, last_round = _next_counters(ident)
        _record_counters(ident, next_gen, last_round)
        shutil.rmtree(root(ident), ignore_errors=False) if root(ident).exists() else None
        store._invalidate_reads()
    store.notify_change()
    return {'id': ident, 'deleted': True}


def light_path(ident, rev):
    if not isinstance(rev, str) or not re.fullmatch(r'[a-f0-9]{64}', rev):
        raise ValueError('No such street house revision.')
    with store.LIFECYCLE:
        row = _pointer(ident)
        if not row:
            raise ValueError('No such street house revision.')
        if row['rev'] == rev:
            copy = _copy(ident)
            if not copy or copy['rev'] != rev:
                raise ValueError('No such street house revision.')
            return root(ident) / (rev + '.bin')
        if row.get('previous_rev') == rev:
            path = root(ident) / (rev + '.bin')
            if path.is_file():
                return path
        raise ValueError('No such street house revision.')
