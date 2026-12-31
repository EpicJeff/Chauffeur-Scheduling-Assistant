"""Whole cooked houses. Lock order: lifecycle -> store -> queue -> baked.

There is no cooked lock: the store lock owns cook writes and retention. Baked
retention reads only the atomic cook manifests, without acquiring the store
lock (and imports this module locally). This avoids a baked -> store inversion.
Hashes are verified at upload; manifest reads check sizes of immutable hash names.
"""
from copy import deepcopy
import json
import logging
import os
from pathlib import Path
import shutil
import time

from services import twin_store, twin_baked
from services.twin_cooked_format import MAX_FILE_BYTES, check_key, check_file, file_id, validate_cook

_LOGGER = logging.getLogger(__name__)
_PRUNE_MARKER = '.pruning'


def _root():
    return Path(twin_store.DATA_DIR) / 'cooked'


def _complete(directory):
    try:
        body = validate_cook(json.loads((directory / 'cook.json').read_text(encoding='utf-8')))
        if body['key'] != directory.name:
            return None
        if any((directory / row['id']).stat().st_size != row['bytes'] for row in body['files']):
            return None
        if twin_baked.manifest(body['baked']) is None:
            return None
        return body
    except (OSError, ValueError, RecursionError):
        return None


def _ordered():
    rows = []
    for directory in _root().glob('*'):
        try:
            check_key(directory.name)
            rows.append(((directory / 'cook.json').stat().st_mtime_ns, directory))
        except (ValueError, OSError):
            pass
    return sorted(rows, reverse=True)


def retained_baked_keys():
    # Called under the baked lock. Do not call _complete (or take store locks).
    keys = set()
    for _, directory in _ordered():
        try:
            body = validate_cook(json.loads((directory / 'cook.json').read_text(encoding='utf-8')))
            if body['key'] == directory.name and all((directory / r['id']).stat().st_size == r['bytes'] for r in body['files']):
                keys.add(body['baked'])
        except (ValueError, OSError, RecursionError):
            pass
    return keys


def manifest(key):
    check_key(key)
    with twin_store._LOCK:
        return deepcopy(_complete(_root() / key))


def current():
    with twin_store._LOCK:
        return next((body for _, directory in _ordered() if (body := _complete(directory))), None)


def status():
    with twin_store._LOCK:
        body = current()
        published = twin_store.published_id()
        made = (_root() / body['key'] / 'cook.json').stat().st_mtime if body else None
        return {'cooked': {k: body[k] for k in ('key', 'round')} | {'made': made} if body else None,
                'published_round': published,
                'current': bool(body and body['round'] == published and body['baked'] == twin_baked.current_key())}


def save_file(key, id, data):
    check_key(key)
    check_file(id)
    if len(data) > MAX_FILE_BYTES or file_id(data) != id:
        raise ValueError('The cooked file must match its SHA-256 and fit within 64 MB.')
    with twin_store._LOCK:
        directory = _root() / key
        try:
            (directory / _PRUNE_MARKER).unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass
        twin_baked._write(directory / id, data)


def read_file(key, id):
    check_key(key)
    check_file(id)
    with twin_store._LOCK:
        body = _complete(_root() / key)
        if body and any(row['id'] == id for row in body['files']):
            return _root() / key / id
        raise FileNotFoundError(id)


def open_file(key, id):
    check_key(key)
    check_file(id)
    with twin_store._LOCK:
        body = _complete(_root() / key)
        if not body or not any(row['id'] == id for row in body['files']):
            raise FileNotFoundError(id)
        handle = (_root() / key / id).open('rb')
        try:
            size = os.fstat(handle.fileno()).st_size
        except Exception:
            handle.close()
            raise
        return handle, size


def save_manifest(key, body):
    check_key(key)
    validate_cook(body)
    if body['key'] != key:
        raise ValueError('The cook key must match its folder.')
    with twin_store._LOCK, twin_baked._LOCK:
        if body['round'] != twin_store.published_id():
            raise ValueError('The published house changed. Cook the published house again.')
        directory = _root() / key
        try:
            matches = all((directory / r['id']).stat().st_size == r['bytes'] for r in body['files'])
        except OSError:
            matches = False
        if not matches or twin_baked.manifest(body['baked']) is None:
            raise ValueError('The cooked house files or finished light are incomplete.')
        twin_store.atomic_json(directory / 'cook.json', body)
        _prune_after_save()
        return body


def _prune_after_save():
    keep = [d for _, d in _ordered() if _complete(d)][:2]
    cutoff = time.time() - 86400
    try:
        others = list(_root().iterdir())
    except FileNotFoundError:
        return
    except OSError:
        _LOGGER.warning('Unable to list cooked house folders during prune.', exc_info=True)
        return
    for other in others:
        if other in keep:
            complete = _complete(other)
            if complete is None:
                continue
            listed = {r['id'] for r in complete['files']} | {'cook.json'}
            try:
                files = list(other.iterdir())
            except FileNotFoundError:
                continue
            except OSError:
                _LOGGER.warning('Unable to list cooked house files for %s.', other.name, exc_info=True)
                continue
            for file in files:
                try:
                    if file.is_file() and file.name not in listed:
                        file.unlink()
                except FileNotFoundError:
                    pass
                except OSError:
                    _LOGGER.warning('Unable to remove extra cooked file %s for %s.', file.name, other.name, exc_info=True)
            continue
        try:
            if not other.is_dir():
                continue
            marker = other / _PRUNE_MARKER
            is_complete = _complete(other) is not None
            if not is_complete and not marker.exists() and other.stat().st_mtime >= cutoff:
                continue
        except FileNotFoundError:
            continue
        except OSError:
            _LOGGER.warning('Unable to inspect old cooked house folder %s.', other.name, exc_info=True)
            continue
        manifest_path = other / 'cook.json'
        try:
            if manifest_path.exists():
                manifest_path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            _LOGGER.warning('Unable to remove cooked manifest for %s; leaving folder intact.', other.name, exc_info=True)
            continue
        try:
            shutil.rmtree(other)
        except FileNotFoundError:
            pass
        except OSError:
            _LOGGER.warning('Unable to remove old cooked house files for %s.', other.name, exc_info=True)
            try:
                marker.write_bytes(b'')
            except OSError:
                pass
