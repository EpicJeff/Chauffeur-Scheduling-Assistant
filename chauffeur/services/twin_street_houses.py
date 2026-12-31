"""Built-in street plans, isolated editor workspaces and atomic saved copies."""
import base64
from contextvars import ContextVar
from copy import deepcopy
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import uuid
from functools import lru_cache

from services import twin_store as store, twin_plan, twin_model_bridge

workspace = ContextVar('street_house_workspace', default=None)
_work_root = ContextVar('street_house_work_root', default=None)
RESET_MESSAGE = 'This street house was reset. Open it again.'
ASSETS = Path(__file__).resolve().parents[1] / 'static/twin/neighbourhood'
log = logging.getLogger(__name__)
HEADERS = {'version', 'id', 'class', 'elastic', 'max_stretch', 'frontage_ft',
           'depth_ft', 'fixed_axes', 'optional', 'source', 'accent_finishes', 'plan',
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
    except (OSError, ValueError, TypeError):
        return {}


def _work_counters(ident):
    gen, high = 0, 0
    try:
        state = _json(root(ident) / 'work/state.json')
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
    except (OSError, ValueError, TypeError):
        pass
    return gen, high


def _next_counters(ident):
    meta = _read_meta()
    entry = meta.get(ident) if isinstance(meta.get(ident), dict) else {}
    saved_gen = entry['generation'] if type(entry.get('generation')) is int else 0
    saved_round = entry['last_round'] if type(entry.get('last_round')) is int else 0
    work_gen, work_round = _work_counters(ident)
    return max(saved_gen, work_gen) + 1, max(saved_round, work_round)


def _record_counters(ident, gen, last_round):
    meta = _read_meta()
    entry = meta.get(ident) if isinstance(meta.get(ident), dict) else {}
    saved_gen = entry['generation'] if type(entry.get('generation')) is int else 0
    saved_round = entry['last_round'] if type(entry.get('last_round')) is int else 0
    meta[ident] = {'generation': max(saved_gen, gen), 'last_round': max(saved_round, last_round)}
    store.atomic_json(_meta_path(), meta)


def workspace_ready(ident):
    try:
        folder = root(ident) / 'work'
    except ValueError:
        return False
    try:
        state = _json(folder / 'state.json')
        if not isinstance(state, dict):
            return False
        current = state.get('current')
        rounds = state.get('rounds')
        if type(current) is not int or not isinstance(rounds, list):
            return False
        if not any(isinstance(r, dict) and r.get('id') == current for r in rounds):
            return False
        if not (folder / 'rounds' / f'{current}.json').is_file():
            return False
        if not isinstance(_json(folder / 'opened.json'), dict):
            return False
        if not isinstance(_json(folder / 'baseline.json'), dict):
            return False
        if (folder / 'base.json').exists() and not isinstance(_json(folder / 'base.json'), dict):
            return False
        return True
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def documents():
    """Yield every saved street copy plan and street workspace round document."""
    for ident in sorted(builtins()):
        folder = root(ident)
        if not folder.is_dir():
            continue
        try:
            copy = _copy(ident)
            if copy and isinstance(copy.get('template'), dict):
                plan = copy['template'].get('plan')
                if isinstance(plan, dict):
                    yield plan
        except (OSError, ValueError, KeyError, TypeError):
            log.warning('Could not inspect street house copy: %s', ident)
        rounds_dir = folder / 'work/rounds'
        if rounds_dir.is_dir():
            for path in sorted(rounds_dir.glob('*.json')):
                if path.name.endswith('.state.json'):
                    continue
                try:
                    doc = _json(path)
                    if isinstance(doc, dict):
                        yield doc
                except (OSError, ValueError, TypeError):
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
            working = False
            if workspace_ready(ident):
                token = workspace.set(ident)
                try:
                    baseline = _json(root(ident) / 'work/baseline.json')
                    working = store.current() != baseline
                except (OSError, ValueError, KeyError, TypeError):
                    log.warning('Damaged street house workspace: %s', ident)
                    working = False
                finally:
                    workspace.reset(token)
            result.append({**{k: template[k] for k in ('id', 'frontage_ft', 'depth_ft')},
                           'name': plan_name(ident),
                           **({'thumbnail': pointer.get('thumbnail')} if pointer else {}),
                           'style': styles.get(ident, []), 'edited': bool(pointer),
                           'rev': pointer['rev'] if pointer else None, 'working': working})
    return result


def open_work(ident, source='work'):
    folder = root(ident) / 'work'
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
                    return {'id': ident, 'round': current_round, 'generation': gen,
                            'opened': opened, 'template': template, 'from': 'work'}
                except (OSError, ValueError, KeyError, TypeError):
                    log.warning('Damaged street house workspace %s; rebuilding', ident)
            saved = None
            if source != 'original':
                try:
                    saved = _copy(ident)
                except (OSError, ValueError, KeyError, TypeError):
                    log.warning('Damaged street house copy %s; falling back to original', ident)
                    saved = None
            template = saved['template'] if saved else _json(builtins()[ident])
            plan, _ = twin_plan.normalize(template['plan'])
            model, _ = twin_model_bridge.assemble(plan)
            if not saved:
                model['buildings'][0]['name'] = plan_name(ident)
            # Traced dormers wholly inside a shed plane have no hosted eave.
            # The legacy bridge collapses their depth to zero. Preserve those
            # authored planes as independently editable roofs in this workspace.
            from services import twin_model_roofs
            for building in model['buildings']:
                authored = next(b for b in plan['buildings'] if b['id'] == building['id'])
                sections = {s['id']: s for s in authored.get('roof', {}).get('sections', [])}
                roofs = {r['id']: r for r in building['roofs']}
                for dormer in list(building.get('dormers', [])):
                    flat = twin_model_bridge._dormer_sections(dormer, roofs.get(dormer.get('roof')))
                    if flat and all(s['rect'][0] < s['rect'][2] and s['rect'][1] < s['rect'][3] for s in flat):
                        continue
                    section = sections.get(dormer['id'])
                    if section:
                        building['roofs'].append(twin_model_roofs.from_section(section))
                        building['dormers'].remove(dormer)
            opened = twin_model_bridge.flatten(model)
            next_gen, last_round = _next_counters(ident)
            folder.parent.mkdir(parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix='.work-', dir=folder.parent))
            old = None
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
                if folder.exists():
                    old = folder.parent / f'.work-old-{uuid.uuid4().hex}'
                    os.rename(folder, old)
                os.rename(stage, folder)
                stage = None
            except Exception:
                if old is not None and old.exists() and not folder.exists():
                    try:
                        os.rename(old, folder)
                    except OSError:
                        pass
                raise
            finally:
                if stage is not None and stage.exists():
                    shutil.rmtree(stage, ignore_errors=True)
                if old is not None and old.exists():
                    shutil.rmtree(old, ignore_errors=True)
                store._invalidate_reads()
            _record_counters(ident, next_gen, row['current'])
            return {'id': ident, 'round': row['current'], 'generation': row['generation'],
                    'opened': opened, 'template': template, 'from': 'copy' if saved else 'original'}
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
            if 'generation' in body and body['generation'] is not None:
                if type(body['generation']) is not int:
                    raise ValueError('Invalid street house generation.')
                if body['generation'] != store.generation():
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
            except (OSError, ValueError, KeyError, TypeError):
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
                    older = previous.get('previous_rev')
                    if older and older not in (rev, previous['rev']):
                        (folder / (older + '.bin')).unlink(missing_ok=True)
            except OSError:
                log.warning('Could not clean up street house %s', ident)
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
