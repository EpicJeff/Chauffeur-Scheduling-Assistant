"""Single-runner bake queue, persisted beside the bake keys.

Read jobs on every operation; runner presence is transient and stays in memory.
Lock order is lifecycle -> store -> queue -> bakes, matching publish/store reads.
"""
from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
import json
import logging
from pathlib import Path
import re
import secrets
import threading
import time

from services import twin_baked, twin_bakes, twin_publish, twin_store, twin_cooked

_LOCK = threading.RLock()
_UNFINISHED = {'queued', 'running'}
_SILENT = 120  # Seconds without a heartbeat before a running job counts as lost.
# Export can block the page. A committed upload also needs time for the page to
# retry its receipt and reload with the completed bridge job still in hand.
_SILENT_BAKED = 600
_BAKED_PHASES = {'baked:export', 'baked:light', 'baked:upload'}
_PAGE_RECENT = 30
_BAKER_RECENT = 300
_RUNNER = {'name': None, 'last_seen': None, 'baker': None}
_KINDS = ('lightmap', 'baked', 'cooked')
_BAKER_STATES = ('ready', 'no-blender', 'old-launcher')
_LOG = logging.getLogger(__name__)
_RUNNER_UPDATE_ID = 'runner-update'


def _now():
    return time.time()


@lru_cache(maxsize=1)
def baker_scripts():
    folder = Path(__file__).resolve().parents[1] / 'tools' / 'bake_runner' / 'baked'
    digest = sha256()
    for file in sorted(folder.glob('*.py'), key=lambda file: file.name):
        digest.update(file.name.encode('utf-8') + b'\0')
        digest.update(file.read_bytes().replace(b'\r\n', b'\n') + b'\0')
    return digest.hexdigest()


def _path():
    return twin_bakes.root() / 'bake_queue.json'


def _load():
    try:
        state = json.loads(_path().read_text(encoding='utf-8'))
        if not isinstance(state, dict) or not isinstance(state.get('jobs'), list):
            raise ValueError('Bake queue jobs must be a list.')
        required = {'id', 'state', 'round', 'key', 'heartbeat', 'updated', 'created', 'cancel_requested'}
        if any(not isinstance(job, dict) or not required.issubset(job) for job in state['jobs']):
            raise ValueError('Bake queue jobs must be objects with all required fields.')
        for job in state['jobs']:
            job.setdefault('force', False)
            job.setdefault('kind', 'lightmap')
        return {'jobs': state['jobs']}
    except FileNotFoundError:
        return {'jobs': []}
    except ValueError as exc:
        _LOG.warning('Corrupt bake queue; preserving as bake_queue.json.bad: %s', exc)
        _path().replace(_path().with_suffix('.json.bad'))
        return {'jobs': []}


def _save(state):
    unfinished = [j for j in state['jobs'] if j['state'] in _UNFINISHED]
    finished = sorted((j for j in state['jobs'] if j['state'] not in _UNFINISHED),
                      key=lambda j: j['updated'], reverse=True)[:10]
    dependencies = {j.get('waiting_for') for j in unfinished}
    finished += [j for j in state['jobs'] if j['id'] in dependencies and j not in finished and j not in unfinished]
    state['jobs'] = unfinished + finished
    twin_store.atomic_json(_path(), state)


def _job(state, job_id):
    for job in state['jobs']:
        if job['id'] == job_id:
            return job
    raise LookupError('Bake job not found.')


def check_runner(runner):
    if not isinstance(runner, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,64}', runner):
        raise ValueError('Invalid bake runner name.')
    return runner


def _check_runner_update(job_id):
    if job_id == _RUNNER_UPDATE_ID:
        raise PermissionError('The PC bake runner needs to reload.')


def _seen(runner, now):
    if _RUNNER['name'] != runner:
        _RUNNER['baker'] = None
    _RUNNER.update(name=runner, last_seen=now)


def _silent_limit(job):
    phase = (job.get('progress') or {}).get('phase')
    if job['kind'] in ('baked', 'cooked') and (job.get('committing') or phase in _BAKED_PHASES or str(phase).startswith('cooked:')):
        return _SILENT_BAKED
    return _SILENT


def _stale(state, now, reclaiming=None, page_id=None, cook_reclaiming=None):
    # Callers hold the store and queue locks so a cancelled job's receipt can be checked.
    changed = False
    for job in state['jobs']:
        heartbeat = job['heartbeat']
        other_recent_page = (job.get('claimed_page') != page_id
                             and heartbeat is not None and now - heartbeat < _PAGE_RECENT)
        owner = cook_reclaiming if job['kind'] == 'cooked' else reclaiming
        abandoned = (job['kind'] in ('baked', 'cooked') and owner is not None
                     and job['claimed_by'] == owner and not other_recent_page)
        if job['state'] == 'running' and (abandoned or heartbeat is None or now - heartbeat >= _silent_limit(job)):
            if job['cancel_requested']:
                if job.get('manifest_saved') or _saved_job_result(job, _ready_manifest(job)):
                    job.update(state='done', error=None)
                elif job.get('committing'):
                    job.update(state='failed', error=('The PC stopped while saving the cooked house. Publish again.'
                                                     if job['kind'] == 'cooked' else 'The PC stopped while saving the lighting. Bake again.'))
                else:
                    job['state'] = 'cancelled'
            elif job['kind'] == 'cooked' and _saved_job_result(job, _ready_manifest(job)):
                job.update(state='done', error=None)
            elif job['kind'] in ('baked', 'cooked'):
                job['stale_runs'] = job.get('stale_runs', 0) + 1
                if job['stale_runs'] >= 2:
                    job.update(state='failed', error=(
                        'The bake stopped twice before it finished. Check the bake PC, then bake again.'))
                else:
                    job['state'] = 'queued'
            else:
                job['state'] = 'queued'
                if job.get('committing') or job.get('manifest_saved'):
                    job['interrupted_save'] = True
            job.pop('committing', None)
            job.pop('cooked_key', None)
            job.pop('claimed_page', None)
            job['last_runner_activity'] = heartbeat
            job.update(claimed_by=None, heartbeat=None, updated=now)
            changed = True
    return changed


def _claimed(state, job_id, runner):
    check_runner(runner)
    job = _job(state, job_id)
    if job['state'] != 'running' or job['claimed_by'] != runner:
        raise PermissionError('This runner has not claimed the bake job.')
    return job


def _public(job):
    """A job as the editor sees it: the lamp count, not the ids behind it."""
    return deepcopy({k: v for k, v in job.items() if k not in ('baked_ids', 'claimed_page', 'last_runner_activity')})


def _claim_order(job):
    # Retrying a Baked job gives the lamp jobs already waiting a turn.
    return bool(job.get('stale_runs')), job['created']


def _new_job(round_id, key, publish, asked_by, force, kind, now):
    return {'id': secrets.token_hex(8), 'round': round_id, 'key': key, 'kind': kind,
            'publish': publish, 'force': force, 'state': 'queued',
            'progress': {'done': 0, 'total': 0, 'phase': 'queued'},
            'asked_by': asked_by, 'created': now, 'updated': now,
            'claimed_by': None, 'heartbeat': None, 'cancel_requested': False,
            'error': None, 'publish_result': None}


def request_cook():
    with twin_store.LIFECYCLE, twin_store._LOCK, _LOCK:
        round_id = twin_store.published_id()
        if round_id is None or twin_cooked.status()['current']:
            return None
        return enqueue(round_id, twin_store.published_bake_key(), False, 'publish', kind='cooked')


def _cancel_cook_light(state, cook):
    for job in state['jobs']:
        if job.get('for_cook') != cook['id']:
            continue
        if job['state'] == 'queued':
            job.update(state='cancelled', error=cook.get('error'), updated=_now())
        elif job['state'] == 'running':
            job.update(cancel_requested=True, updated=_now())


def _dependency_ready(state, cook):
    if not cook.get('waiting_for'):
        return True
    light = next((j for j in state['jobs'] if j['id'] == cook['waiting_for']), None)
    if not light or light['state'] in ('failed', 'cancelled'):
        cook.update(state=light['state'] if light else 'failed', updated=_now(),
                    error=light.get('error') or 'Finished light did not complete.' if light else 'Finished light job was lost.')
        return False
    return light['state'] == 'done'


def _finish_cooked(state, job, ok, error, key, needs_light):
    if type(needs_light) is not bool:
        raise ValueError('needsLight must be a boolean.')
    if needs_light and not job['cancel_requested']:
        if job.get('waiting_for'):
            job.update(state='failed', error='Finished light still does not fit the house after baking. Bake again.')
            return
        light = next((j for j in state['jobs'] if j['kind'] == 'baked' and j['round'] == job['round']
                      and j['state'] in _UNFINISHED and not j['cancel_requested']), None)
        if light is None:
            # A cook must never replace a person's finished-light job, even
            # one for another round. Add its owned dependency in this transaction.
            light = _new_job(job['round'], '0' * 32, False, 'cook', False, 'baked', _now())
            light['for_cook'] = job['id']
            state['jobs'].insert(0, light)
        job.pop('cooked_key', None)
        job.update(state='queued', waiting_for=light['id'], claimed_by=None, heartbeat=None,
                   progress={'phase': 'cooked:light', 'done': 0, 'total': 0})
        return
    committed = job.pop('committing', False)
    job.pop('cooked_key', None)
    try:
        body = twin_cooked.manifest(key) if ok and key else None
    except (ValueError, OSError):
        body = None
    if body and body['round'] == job['round']:
        job.update(state='done', error=None, cookedKey=key)
    elif job['cancel_requested'] and not (committed and error):
        job.update(state='cancelled')
    else:
        job.update(state='failed', error=(error or 'The cooked house is missing or incomplete.')[:300])


def enqueue(round_id, key, publish, asked_by, force=False, kind='lightmap'):
    twin_bakes.check_key(key)
    if type(round_id) is not int:
        raise ValueError('Choose a house round.')
    if type(publish) is not bool:
        raise ValueError('Publish must be a boolean.')
    if type(force) is not bool:
        raise ValueError('Force must be a boolean.')
    if kind not in _KINDS:
        raise ValueError('Choose a valid bake kind.')
    if kind in ('baked', 'cooked') and (publish or force):
        raise ValueError('Baked lighting does not support publish or force.')
    with twin_store.LIFECYCLE, twin_store._LOCK, _LOCK:
        if not any(r['id'] == round_id for r in twin_store.rounds()):
            raise LookupError('House round not found.')
        if kind == 'cooked' and (round_id != twin_store.published_id() or key != twin_store.published_bake_key()):
            raise ValueError('Cook the published house with its published bake key.')
        state, now = _load(), _now()
        for job in state['jobs']:
            if (job['state'] in _UNFINISHED and not job['cancel_requested']
                    and job['round'] == round_id and job['key'] == key and job['kind'] == kind):
                # The runner reads force at claim: a running job cannot take it,
                # so its successor carries the publish it was asked for.
                if force and not job['force'] and job['state'] == 'running':
                    publish = publish or job['publish']
                    continue
                if kind == 'baked' and job.get('for_cook'):
                    # A person's explicit Bake makes this shared job theirs.
                    # Cancelling or replacing the cook must now leave it alone.
                    job.pop('for_cook')
                    job.update(asked_by=asked_by, updated=now)
                    _save(state)
                if publish and not job['publish'] or force and not job['force']:
                    job.update(publish=job['publish'] or publish, force=job['force'] or force, updated=now)
                    _save(state)
                return _public(job)
        for job in state['jobs']:
            if kind == 'cooked' and job['kind'] == kind and job['state'] in _UNFINISHED:
                _cancel_cook_light(state, job)
            if job['kind'] != kind:
                continue
            if job['state'] == 'queued':
                job.update(state='cancelled', error='replaced', updated=now)
            elif job['state'] == 'running':
                job.update(cancel_requested=True, error='replaced', updated=now)
        job = _new_job(round_id, key, publish, asked_by, force, kind, now)
        state['jobs'].insert(0, job)
        _save(state)
        return _public(job)


def claim(runner, *, version_matches=True, legacy=False, kinds=None, baker=None, page_id=None):
    check_runner(runner)
    if kinds is None:
        kinds = ['lightmap']
    if not isinstance(kinds, list) or any(kind not in _KINDS for kind in kinds):
        raise ValueError('Choose valid runner bake kinds.')
    if baker is not None and baker not in _BAKER_STATES:
        raise ValueError('Choose a valid baker status.')
    if page_id is not None and (not isinstance(page_id, str) or not re.fullmatch(r'[0-9a-f]{32}', page_id)):
        raise ValueError('Invalid bake runner page ID.')
    with twin_store._LOCK, _LOCK:
        state, now = _load(), _now()
        _seen(runner, now)
        _RUNNER['baker'] = baker
        changed = _stale(state, now, reclaiming=runner if baker is not None else None, page_id=page_id,
                         cook_reclaiming=runner if baker is not None or page_id is not None else None)
        for dependent in state['jobs']:
            if dependent['state'] == 'queued' and dependent['kind'] == 'cooked':
                before = dependent['state']
                _dependency_ready(state, dependent)
                changed |= before != dependent['state']
        job = None
        if (version_matches or legacy) and not any(j['state'] == 'running' for j in state['jobs']):
            queued = [j for j in state['jobs'] if j['state'] == 'queued' and j['kind'] in kinds and _dependency_ready(state, j)]
            if queued and legacy:
                # An older page reloads when the offered job answers 409.
                job = {'id': _RUNNER_UPDATE_ID, 'round': 0, 'key': '', 'force': False, 'kind': 'lightmap'}
            elif queued:
                job = min(reversed(queued), key=_claim_order)
                job.pop('committing', None)
                job.pop('cooked_key', None)
                job.pop('manifest_saved', None)
                job.update(state='running', claimed_by=runner, heartbeat=now, updated=now)
                if page_id is not None:
                    job['claimed_page'] = page_id
                changed = True
        if changed:
            _save(state)
        return deepcopy(job)


def _record_baked(job, baked, baked_ids):
    if baked is not None and (type(baked) is not int or baked < 0):
        raise ValueError('The baked count must be a non-negative integer.')
    if baked_ids is not None:
        if (not isinstance(baked_ids, list) or len(baked_ids) > 400
                or any(not isinstance(lamp, str) or not 0 < len(lamp) <= 200 for lamp in baked_ids)):
            raise ValueError('Invalid baked lamp IDs.')
        lamps = set(job.get('baked_ids', ())).union(baked_ids)
        if len(lamps) > 400:
            raise ValueError('Too many baked lamp IDs.')
        job.update(baked_ids=sorted(lamps), baked=len(lamps))
    elif baked is not None and 'baked_ids' not in job:
        job['baked'] = baked


def progress(job_id, runner, done, total, phase, baked=None, baked_ids=None):
    _check_runner_update(job_id)
    if (type(done) is not int or type(total) is not int or not 0 <= done <= total
            or not isinstance(phase, str) or len(phase) > 300):
        raise ValueError('Invalid bake progress.')
    with _LOCK:
        state, now = _load(), _now()
        job = _claimed(state, job_id, runner)
        if job['kind'] == 'lightmap':
            _record_baked(job, baked, baked_ids)
        _seen(runner, now)
        job.update(heartbeat=now, updated=now, progress={'done': done, 'total': total, 'phase': phase})
        # Progress always persists the heartbeat that stale detection reads.
        _save(state)
        return {'cancel': job['cancel_requested'] and not job.get('committing', False)}


def begin_commit(job_id, runner, cooked_key=None):
    """Order the first page or Baked layer upload with Cancel and replacement."""
    _check_runner_update(job_id)
    with _LOCK:
        state, now = _load(), _now()
        job = _claimed(state, job_id, runner)
        if job['kind'] == 'cooked':
            twin_cooked.check_key(cooked_key)
        if job['cancel_requested'] and not job.get('committing'):
            return {'commit': False}
        _seen(runner, now)
        job.update(committing=True, heartbeat=now, updated=now)
        if job['kind'] == 'cooked':
            job['cooked_key'] = cooked_key
        _save(state)
        return {'commit': True}


def _mismatch(value):
    if (not isinstance(value, dict) or set(value) != {'key', 'parts'}
            or not isinstance(value['key'], str) or len(value['key']) > 64
            or not isinstance(value['parts'], list) or len(value['parts']) > 400):
        return None
    for part in value['parts']:
        if (not isinstance(part, dict) or set(part) != {'id', 'label', 'key'}
                or any(not isinstance(part[field], str) or len(part[field]) > limit
                       for field, limit in (('id', 200), ('label', 200), ('key', 64)))):
            return None
    return deepcopy(value)


def save_manifest(key, body, owner):
    if 'bakeJob' not in body:
        return twin_bakes.save_manifest(key, body, owner)
    job_id = body['bakeJob']
    if not isinstance(job_id, str) or not re.fullmatch(r'[0-9a-f]{16}', job_id):
        raise ValueError('Invalid bake job ID.')
    # Order the manifest write with Cancel. Once saved, the manifest records
    # the job that wrote it even if the runner missed the server's response.
    with twin_store._LOCK, _LOCK:
        try:
            state = _load()
            job = _job(state, job_id)
        except LookupError as exc:
            raise twin_bakes.BakeLeaseConflict('The PC bake job has ended.') from exc
        if (job['kind'] != 'lightmap' or job['state'] != 'running'
                or (job['cancel_requested'] and not job.get('committing'))
                or job['key'] != key or job['round'] != body.get('round')):
            raise twin_bakes.BakeLeaseConflict('The PC bake job has ended or changed.')
        saved = twin_bakes.save_manifest(key, body, owner)
        if saved.get('complete') is True:
            job['manifest_saved'] = True
        else:
            job['partial_manifest_saved'] = True
            job.pop('committing', None)
            job.pop('manifest_saved', None)
        try:
            _save(state)
        except OSError:
            if saved.get('complete') is not True:
                raise
            _LOG.exception('Could not update bake queue after storing complete manifest for job %s', job_id)
        return saved


def _ready_manifest(job):
    if job['kind'] == 'cooked':
        body = twin_cooked.current()
        return body if body and body['round'] == job['round'] else None
    if job['kind'] == 'baked':
        return None
    try:
        manifest = twin_bakes.read_manifest(job['key'])
    except (OSError, ValueError):
        return None
    lighting = twin_store.round_lighting(job['round'])
    if (isinstance(manifest, dict) and manifest.get('complete') is True
            and type(manifest.get('round')) is int and lighting is not None
            and lighting == twin_store.round_lighting(manifest['round'])):
        return manifest
    return None


def _saved_job_result(job, manifest):
    if job['kind'] == 'cooked':
        key = job.get('cooked_key')
        return bool(job.get('committing') and key and manifest
                    and manifest['key'] == key and manifest['round'] == job['round'])
    if not manifest or manifest['round'] != job['round'] or manifest.get('bakeJob') != job['id']:
        return False
    lights = manifest.get('lights')
    return not job['force'] or (isinstance(lights, dict) and all(
        isinstance(entry, dict) and entry.get('forceRound') == job['id'] for entry in lights.values()))


def _finish_baked(job, ok, error, baked_key, message):
    manifest = None
    # A failed upload or readback still belongs in the result after a late Cancel.
    commit_failed = job.pop('committing', False) and (ok or bool(error))
    if ok:
        try:
            manifest = twin_baked.manifest(baked_key)
        except (ValueError, OSError):
            pass
    if manifest is not None:
        job.update(state='done', error=None, bakedKey=baked_key)
        if message:
            job['message'] = message[:300]
    elif job['cancel_requested'] and not commit_failed:
        job['state'] = 'cancelled'
    else:
        job.update(state='failed', error=(error[:300] if not ok and error else
                                         'The baked lighting is missing or incomplete. Bake again.'))


def finish(job_id, runner, ok, error=None, mismatch=None, baked=None, baked_ids=None, message=None,
           baked_key=None, cooked_key=None, needs_light=False):
    _check_runner_update(job_id)
    if (type(ok) is not bool or (error is not None and not isinstance(error, str))
            or (message is not None and not isinstance(message, str))):
        raise ValueError('Invalid bake result.')
    with twin_store.LIFECYCLE, twin_store._LOCK, _LOCK:
        state, now = _load(), _now()
        job = _claimed(state, job_id, runner)
        if job['kind'] == 'cooked':
            _finish_cooked(state, job, ok, error, cooked_key, needs_light)
            _seen(runner, now)
            job['updated'] = now
            if job['state'] != 'queued':
                job['heartbeat'] = now
            _save(state)
            return deepcopy(job)
        if job['kind'] == 'baked':
            _finish_baked(job, ok, error, baked_key, message)
            _seen(runner, now)
            job.update(updated=now, heartbeat=now)
            _save(state)
            return deepcopy(job)
        _record_baked(job, baked, baked_ids)
        _seen(runner, now)
        job.update(updated=now, heartbeat=now)
        cancelled = job['cancel_requested']
        # A real save or readback failure still belongs in the result after a late Cancel.
        commit_failed = job.pop('committing', False) and not ok and bool(error)
        manifest = _ready_manifest(job)
        saved = job.get('manifest_saved') or _saved_job_result(job, manifest)
        if cancelled and not commit_failed:
            if saved:
                job.update(state='done', error=None)
            else:
                job['state'] = 'cancelled'
        elif not ok:
            job.update(state='failed', error=error[:300] if error is not None else None)
            if saved:
                job['manifest_saved'] = True
            diagnostic = _mismatch(mismatch)
            if diagnostic is not None:
                job['mismatch'] = diagnostic
        elif not manifest:
            job.update(state='failed', error='manifest-incomplete')
        else:
            job['state'] = 'done'
            if job['publish']:
                if twin_store.current_id() != job['round']:
                    job['publish_result'] = 'skipped-draft-changed'
                else:
                    try:
                        twin_publish.publish(job['round'], job['key'])
                        job['publish_result'] = 'published'
                    except twin_publish.PublishError:
                        job['publish_result'] = 'skipped-not-ready'
        if job['state'] == 'done':
            if message and job.get('baked') != 0:
                job['message'] = message[:300]
            twin_bakes.discard_raw_if_complete(job['key'])
        _save(state)
        if job.get('publish_result') == 'published':
            try:
                request_cook()
            except Exception:
                _LOG.exception('Could not request cook after queued publish')
        return deepcopy(job)


def cancel(job_id):
    with _LOCK:
        state = _load()
        job = _job(state, job_id)
        if job['kind'] == 'cooked':
            _cancel_cook_light(state, job)
        if job['state'] == 'queued':
            job.update(state='cancelled', updated=_now())
        elif job['state'] == 'running':
            job.update(cancel_requested=True, updated=_now())
        _save(state)
        return _public(job)


def get(job_id):
    _check_runner_update(job_id)
    with _LOCK:
        return deepcopy(_job(_load(), job_id))


def status():
    with twin_store._LOCK, _LOCK:
        state, now = _load(), _now()
        changed = _stale(state, now)
        for job in state['jobs']:
            if job['kind'] == 'cooked' and job['state'] == 'queued':
                before = job['state']
                _dependency_ready(state, job)
                changed |= before != job['state']
        if changed:
            _save(state)
        running = next((j for j in state['jobs'] if j['state'] == 'running'), None)
        runner = _RUNNER
        if running and running['claimed_by'] != runner['name']:
            runner = {'name': running['claimed_by'], 'last_seen': running['heartbeat'], 'baker': None}
        connected = bool(running) or runner['last_seen'] is not None and now - runner['last_seen'] <= 30
        runner = {**runner, 'connected': connected}
        if runner['baker'] is None and (running or any(
                seen is not None and now - seen < _BAKER_RECENT
                for j in state['jobs'] for seen in (j['heartbeat'], j.get('last_runner_activity')))):
            runner['checking_baker'] = True
        queued = [j for j in state['jobs'] if j['state'] == 'queued']
        active = running
        if active is None:
            ready = [j for j in queued if _dependency_ready(state, j)]
            active = min(reversed(ready or queued), key=_claim_order, default=None)
        queued_publish = next((j for j in queued if j['publish']), None)
        lighting = (running if running and running['kind'] != 'cooked' and not running.get('for_cook')
                    else min(reversed([j for j in queued if j['kind'] != 'cooked' and not j.get('for_cook')]),
                             key=_claim_order, default=None))
        recent = sorted((j for j in state['jobs'] if j['state'] not in _UNFINISHED),
                        key=lambda j: j['updated'], reverse=True)[:10]
        return {'runner': runner, 'active': _public(active) if active else None,
                'queued_publish': _public(queued_publish) if queued_publish else None,
                'lighting_job': _public(lighting) if lighting else None,
                'recent': [_public(job) for job in recent], 'draft_round': twin_store.current_id(),
                'cooked': twin_cooked.status(),
                'cook_job': next((_public(j) for j in state['jobs'] if j['kind'] == 'cooked' and j['state'] in _UNFINISHED), None)}
