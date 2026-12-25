"""Single-runner bake queue, persisted beside the bake keys.

Read jobs on every operation; runner presence is transient and stays in memory.
Lock order is lifecycle -> store -> queue -> bakes, matching publish/store reads.
"""
from copy import deepcopy
import json
import logging
import re
import secrets
import threading
import time

from services import twin_bakes, twin_publish, twin_store

_LOCK = threading.RLock()
_UNFINISHED = {'queued', 'running'}
_RUNNER = {'name': None, 'last_seen': None}
_LOG = logging.getLogger(__name__)
_RUNNER_UPDATE_ID = 'runner-update'


def _now():
    return time.time()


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
    _RUNNER.update(name=runner, last_seen=now)


def _stale(state, now):
    # Callers hold the store and queue locks so a cancelled job's receipt can be checked.
    changed = False
    for job in state['jobs']:
        heartbeat = job['heartbeat']
        if job['state'] == 'running' and (heartbeat is None or now - heartbeat >= 120):
            if job['cancel_requested']:
                if job.get('manifest_saved') or _saved_job_result(job, _ready_manifest(job)):
                    job.update(state='done', error=None)
                elif job.get('committing'):
                    job.update(state='failed', error='The PC stopped while saving the lighting. Bake again.')
                else:
                    job['state'] = 'cancelled'
            else:
                job['state'] = 'queued'
                if job.get('committing') or job.get('manifest_saved'):
                    job['interrupted_save'] = True
            job.pop('committing', None)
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
    return deepcopy({k: v for k, v in job.items() if k != 'baked_ids'})


def enqueue(round_id, key, publish, asked_by, force=False):
    twin_bakes.check_key(key)
    if type(round_id) is not int:
        raise ValueError('Choose a house round.')
    if type(publish) is not bool:
        raise ValueError('Publish must be a boolean.')
    if type(force) is not bool:
        raise ValueError('Force must be a boolean.')
    with twin_store.LIFECYCLE, twin_store._LOCK, _LOCK:
        if not any(r['id'] == round_id for r in twin_store.rounds()):
            raise LookupError('House round not found.')
        state, now = _load(), _now()
        for job in state['jobs']:
            if (job['state'] in _UNFINISHED and not job['cancel_requested']
                    and job['round'] == round_id and job['key'] == key):
                # The runner reads force at claim: a running job cannot take it,
                # so its successor carries the publish it was asked for.
                if force and not job['force'] and job['state'] == 'running':
                    publish = publish or job['publish']
                    continue
                if publish and not job['publish'] or force and not job['force']:
                    job.update(publish=job['publish'] or publish, force=job['force'] or force, updated=now)
                    _save(state)
                return _public(job)
        for job in state['jobs']:
            if job['state'] == 'queued':
                job.update(state='cancelled', error='replaced', updated=now)
            elif job['state'] == 'running':
                job.update(cancel_requested=True, error='replaced', updated=now)
        job = {'id': secrets.token_hex(8), 'round': round_id, 'key': key,
               'publish': publish, 'force': force, 'state': 'queued',
               'progress': {'done': 0, 'total': 0, 'phase': 'queued'},
               'asked_by': asked_by, 'created': now, 'updated': now,
               'claimed_by': None, 'heartbeat': None, 'cancel_requested': False,
               'error': None, 'publish_result': None}
        state['jobs'].insert(0, job)
        _save(state)
        return _public(job)


def claim(runner, *, version_matches=True, legacy=False):
    check_runner(runner)
    with twin_store._LOCK, _LOCK:
        state, now = _load(), _now()
        _seen(runner, now)
        changed = _stale(state, now)
        job = None
        if (version_matches or legacy) and not any(j['state'] == 'running' for j in state['jobs']):
            queued = [j for j in state['jobs'] if j['state'] == 'queued']
            if queued and legacy:
                # An older page reloads when the offered job answers 409.
                job = {'id': _RUNNER_UPDATE_ID, 'round': 0, 'key': '', 'force': False}
            elif queued:
                job = min(queued, key=lambda j: j['created'])
                job.pop('committing', None)
                job.pop('manifest_saved', None)
                job.update(state='running', claimed_by=runner, heartbeat=now, updated=now)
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
        _record_baked(job, baked, baked_ids)
        _seen(runner, now)
        job.update(heartbeat=now, updated=now, progress={'done': done, 'total': total, 'phase': phase})
        # Progress always persists the heartbeat that stale detection reads.
        _save(state)
        return {'cancel': job['cancel_requested'] and not job.get('committing', False)}


def begin_commit(job_id, runner):
    """Order the first page upload with Cancel and replacement."""
    _check_runner_update(job_id)
    with _LOCK:
        state, now = _load(), _now()
        job = _claimed(state, job_id, runner)
        if job['cancel_requested'] and not job.get('committing'):
            return {'commit': False}
        _seen(runner, now)
        job.update(committing=True, heartbeat=now, updated=now)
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
        if (job['state'] != 'running' or (job['cancel_requested'] and not job.get('committing'))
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
    if not manifest or manifest['round'] != job['round'] or manifest.get('bakeJob') != job['id']:
        return False
    lights = manifest.get('lights')
    return not job['force'] or (isinstance(lights, dict) and all(
        isinstance(entry, dict) and entry.get('forceRound') == job['id'] for entry in lights.values()))


def finish(job_id, runner, ok, error=None, mismatch=None, baked=None, baked_ids=None, message=None):
    _check_runner_update(job_id)
    if (type(ok) is not bool or (error is not None and not isinstance(error, str))
            or (message is not None and not isinstance(message, str))):
        raise ValueError('Invalid bake result.')
    with twin_store.LIFECYCLE, twin_store._LOCK, _LOCK:
        state, now = _load(), _now()
        job = _claimed(state, job_id, runner)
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
        return deepcopy(job)


def cancel(job_id):
    with _LOCK:
        state = _load()
        job = _job(state, job_id)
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
        if _stale(state, now):
            _save(state)
        runner = _RUNNER
        connected = runner['last_seen'] is not None and now - runner['last_seen'] <= 30
        active = next((j for j in state['jobs'] if j['state'] == 'running'), None)
        if active is None:
            queued = [j for j in state['jobs'] if j['state'] == 'queued']
            active = min(queued, key=lambda j: j['created']) if queued else None
        recent = sorted((j for j in state['jobs'] if j['state'] not in _UNFINISHED),
                        key=lambda j: j['updated'], reverse=True)[:10]
        return {'runner': {**runner, 'connected': connected}, 'active': _public(active) if active else None,
                'recent': [_public(job) for job in recent], 'draft_round': twin_store.current_id()}
