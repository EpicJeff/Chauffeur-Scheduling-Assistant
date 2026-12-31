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
from functools import lru_cache

from services import twin_store as store, twin_plan, twin_model_bridge

workspace = ContextVar('street_house_workspace', default=None)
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
        if not re.fullmatch(r'[a-f0-9]{64}', row['rev']):
            raise ValueError('Invalid copy revision.')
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
            pointer = _pointer(ident)
            working = False
            if (root(ident) / 'work/state.json').exists():
                token = workspace.set(ident)
                try:
                    baseline = _json(root(ident) / 'work/baseline.json')
                    working = store.current() != baseline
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
            if source == 'work' and (folder / 'state.json').exists():
                return {'id': ident, 'round': store.current_id(), 'opened': opened_plan(ident),
                        'template': base_template(ident), 'from': 'work'}
            saved = _copy(ident) if source != 'original' else None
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
            if folder.exists():
                shutil.rmtree(folder)
            row = store._state()
            store._append_round(row, model, 'load')
            store.atomic_json(folder / 'opened.json', opened)
            store.atomic_json(folder / 'base.json', template)
            store.atomic_json(folder / 'baseline.json', opened)
            return {'id': ident, 'round': row['current'], 'opened': opened, 'template': template,
                    'from': 'copy' if saved else 'original'}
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
            previous = _pointer(ident)
            # Every immutable payload is durable before the atomic pointer moves.
            for suffix, content in (('.json', data), ('.bin', light)):
                _write_bytes(folder / (rev + suffix), content)
            store.atomic_json(folder / 'copy.json', {'rev': rev, 'thumbnail': thumbnail})
            # Updating the dirty marker and retiring old files are best effort after commit.
            try:
                store.atomic_json(folder / 'work/baseline.json', store.current())
                if previous and previous['rev'] != rev:
                    for suffix in ('.json', '.bin'):
                        (folder / (previous['rev'] + suffix)).unlink(missing_ok=True)
            except OSError:
                log.warning('Could not clean up street house %s', ident)
        finally:
            workspace.reset(token)
    store.notify_change()
    return {'id': ident, 'rev': rev}


def delete(ident):
    with store.LIFECYCLE, store._LOCK:
        shutil.rmtree(root(ident), ignore_errors=False) if root(ident).exists() else None
        store._invalidate_reads()
    store.notify_change()
    return {'id': ident, 'deleted': True}


def light_path(ident, rev):
    with store.LIFECYCLE:
        row = _copy(ident)
        if not row or row['rev'] != rev:
            raise ValueError('No such street house revision.')
        return root(ident) / (rev + '.bin')
