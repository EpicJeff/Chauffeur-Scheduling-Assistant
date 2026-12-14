"""Read a room's MA state and mirror it exclusively on a leased twin queue.

No HA service calls, grouping, volume writes or room playback commands belong
here. The single maintenance loop in main expires copies abandoned by a page.
"""
import logging
import math
import re
import threading
import time

from services import ha_api, ma_api
from services.music_queue import _ma_player_id

_now = time.time
_monotonic = time.monotonic
_sleep = time.sleep
_lock = threading.RLock()
_leases = {}
_provider_cache = (0, {})
_player_cache = (0, [])
_log = logging.getLogger(__name__)
TWIN_ID = r'^chauffeur-twin-[A-Za-z0-9_-]+$'
PROVIDER_URI = r'(spotify|apple_music|tidal|deezer):(?:track:)?([^:]+)'
MA_URI = r'^(?:[\w-]+--[\w-]+|library)://'


def is_twin_player(row):
    """Shared exclusion for MA player records and HA entity states."""
    attrs = row.get('attributes') or {}
    return (str(row.get('player_id') or row.get('id') or '').startswith('chauffeur-twin-')
            or str(attrs.get('mass_player_id') or '').startswith('chauffeur-twin-')
            or str(attrs.get('friendly_name') or row.get('display_name')
                   or row.get('name') or '').startswith('Chauffeur twin'))


def _number(value, default=0):
    try:
        n = float(value)
        return n if math.isfinite(n) else default
    except (ValueError, TypeError):
        return default


def live_position(media, state, now=None):
    elapsed = max(0, _number(media.get('elapsed_time')))
    if state == 'playing':
        now = _now() if now is None else now
        elapsed += max(0, now - _number(media.get('elapsed_time_last_updated'), now))
    return elapsed


def _state(row):
    return str(row.get('playback_state') or row.get('state') or 'idle').lower()


def _providers():
    global _provider_cache
    stamp, mapping = _provider_cache
    if _monotonic() >= stamp:
        try:
            rows = ma_api.command('providers')
        except Exception:
            rows = None
        if isinstance(rows, dict):
            rows = list(rows.values())
        mapping = {}
        for row in rows or []:
            if isinstance(row, dict) and row.get('domain') and row.get('instance_id'):
                mapping.setdefault(row['domain'], row['instance_id'])
        _provider_cache = (_monotonic() + (300 if mapping else 10), mapping)
    return mapping


def _players():
    global _player_cache
    stamp, rows = _player_cache
    if _monotonic() >= stamp:
        try:
            answer = ma_api.command('players/all')
        except Exception:
            answer = None
        if answer is None:
            # ma_api.command reports every failure as None; a brief outage keeps the last known identities.
            _player_cache = (_monotonic() + 10, rows)
            return rows
        if isinstance(answer, dict):
            answer = answer.get('players') or answer.get('items') or []
        rows = [row for row in answer if isinstance(row, dict)] if isinstance(answer, list) else []
        _player_cache = (_monotonic() + (60 if rows else 10), rows)
    return rows


def _player_name(name):
    return ' '.join(str(name or '').casefold().split())


def _room_player_id(entity_id):
    """Resolve only an unambiguous real room player; discovery is read-only."""
    pid = _ma_player_id(entity_id)
    if pid and not pid.startswith('chauffeur-twin-'):
        return pid
    state = ha_api.get_state(entity_id) or {}
    name = _player_name((state.get('attributes') or {}).get('friendly_name'))
    try:
        registry = ha_api.get_entity_registry() or []
    except Exception:
        registry = []
    entity = next((row for row in registry if row.get('entity_id') == entity_id), {})
    device_id = entity.get('device_id')
    siblings = {row.get('entity_id') for row in registry
                if device_id and row.get('device_id') == device_id}
    try:
        states = (ha_api.get_states() or []) if siblings or name else []
    except Exception:
        states = []
    real_states = [row for row in states if (row.get('entity_id') or '').startswith('media_player.')
                   and not is_twin_player(row) and isinstance((row.get('attributes') or {}).get('mass_player_id'), str)
                   and (row.get('attributes') or {}).get('mass_player_id')]
    # Identity tiers stop even when ambiguous: a weaker name cannot settle it.
    candidates = {(row.get('attributes') or {})['mass_player_id'] for row in real_states
                  if row['entity_id'] in siblings}
    if candidates:
        return next(iter(candidates)) if len(candidates) == 1 else None
    players = [row for row in _players() if isinstance(row.get('player_id'), str)
               and row['player_id'] and not is_twin_player(row)]
    candidates = {row['player_id'] for row in players
                  if row['player_id'] in (entity_id, entity.get('unique_id'))}
    if candidates:
        return next(iter(candidates)) if len(candidates) == 1 else None
    candidates = set()
    for row in real_states:
        eid = row['entity_id']
        attrs = row.get('attributes') or {}
        other_name = _player_name(attrs.get('friendly_name'))
        numbered_sibling = eid == entity_id + '_2' or entity_id == eid + '_2'
        same_name = other_name == name or numbered_sibling and (
            re.sub(r'(?: 2|_2)$', '', other_name) == re.sub(r'(?: 2|_2)$', '', name))
        if eid != entity_id and name and other_name and same_name:
            candidates.add(attrs['mass_player_id'])
    for row in players:
        if name and any(_player_name(row.get(key)) == name for key in ('display_name', 'name')):
            candidates.add(row['player_id'])
    return next(iter(candidates)) if len(candidates) == 1 else None


def _resolve(queue, media):
    uri = ((queue.get('current_item') or {}).get('media_item') or {}).get('uri')
    if _state(queue) in ('playing', 'paused') and uri:
        return uri
    uri = media.get('uri') or ''
    provider = re.fullmatch(PROVIDER_URI, uri)
    if provider:
        instance = _providers().get(provider[1])
        if instance:
            return f'{instance}://track/{provider[2]}'
    if re.match(MA_URI, uri):
        return uri
    radio = media.get('media_type') == 'radio' or uri.startswith(('http://', 'https://'))
    title = media.get('title') or media.get('name') or ''
    if not title:
        return None
    if radio:
        folded_title = title.casefold()
        result = ma_api.command('music/search', search_query=title, media_types=['radio'], limit=10) or {}
        match = next((r['uri'] for r in result.get('radio', []) if r.get('uri') and r.get('name')
                      and (folded_title in r['name'].casefold() or r['name'].casefold() in folded_title)), None)
        if match:
            return match
    artist = media.get('artist') or ''
    result = ma_api.command('music/search', search_query=f'{title} {artist}'.strip(), media_types=['track'], limit=10) or {}
    duration = _number(media.get('duration'), -1)
    return next((r['uri'] for r in result.get('tracks', []) if r.get('uri') and duration >= 0
                 and abs(_number(r.get('duration'), -100) - duration) <= 2), None)


def _stop(twin):
    result = ma_api.command('player_queues/stop', queue_id=twin)
    # A refused stop must remain eligible for the maintenance loop to retry.
    if result is not None:
        _leases.pop(twin, None)
    elif twin in _leases:
        _leases[twin]['until'] = 0
    return result


def _twin_available(twin):
    try:
        player = ma_api.command('players/get', player_id=twin)
        if not isinstance(player, dict):
            return None
        return player.get('available') if player else False
    except Exception:
        return None  # A failed read is not evidence of a lost attachment.


def _wait_for_attach(twin, available):
    deadline = _monotonic() + 3
    while available is False and _monotonic() < deadline:
        _sleep(min(.25, deadline - _monotonic()))
        available = _twin_available(twin)
    return available


def _log_decision(entity_id, room, twin, decision, stopped=False):
    log = _log.info if decision == 'stop:client' or (stopped and decision.startswith('stop:')) else _log.debug
    log('twin listen %s room=%s twin=%s decision=%s', entity_id, room,
        twin.removeprefix('chauffeur-twin-')[:8], decision)


def listen(room, entity_id, twin_player_id):
    twin = twin_player_id
    if not re.fullmatch(TWIN_ID, twin):
        raise ValueError('Invalid twin player id')

    def reply(status, decision, stopped=False):
        _log_decision(entity_id, room, twin, decision, stopped=stopped)
        return status

    # Check before HA lookup and every MA operation, without holding the lease
    # lock across discovery's registry/state/player-list reads.
    if not ma_api.token():
        return reply({'state': 'unavailable', 'reason': 'no_token'}, 'read_failed')
    try:
        pid = _room_player_id(entity_id)
    except Exception:
        with _lock:
            return reply(_leases.get(twin, {}).get('status', {'state': 'pending'}), 'read_failed')
    # Most renewals never need a start. Only poll attachment after the locked
    # attempt has found a resolvable song that actually needs to be started.
    available = _twin_available(twin) if pid and not pid.startswith('chauffeur-twin-') and ma_api.token() else None
    wait_needed = object()
    attach_waited = False

    def attempt():
        with _lock:
            # Discovery may take time; recheck before touching any leased queue.
            if not ma_api.token():
                return reply({'state': 'unavailable', 'reason': 'no_token'}, 'read_failed')

            def unavailable(reason):
                lease = _leases.get(twin)
                if (reason == 'not_ma' and lease and lease.get('room') == room
                        and lease.get('status', {}).get('state') == 'playing'):
                    lease['not_ma'] = lease.get('not_ma', 0) + 1
                    if lease['not_ma'] == 1:
                        return last_status('hold:not_ma')
                if twin in _leases:
                    try:
                        _stop(twin)
                    except Exception:
                        _leases[twin]['until'] = 0
                return reply({'state': 'unavailable', 'reason': reason}, 'stop:' + reason, stopped=bool(lease))

            def last_status(decision='read_failed'):
                # Failed reads never renew or revoke a lease. Maintenance still
                # expires an abandoned copy sixty seconds after its last answer.
                return reply(_leases.get(twin, {}).get('status', {'state': 'pending'}), decision)

            def disable_autofill(lease):
                if not lease.get('dstm'):
                    if ma_api.command('player_queues/dont_stop_the_music', queue_id=twin,
                                      dont_stop_the_music_enabled=False) is not None:
                        lease['dstm'] = True

            def answer(lease, status, decision='same'):
                if lease:
                    lease['until'] = _monotonic() + 60
                    lease['status'] = status
                    if status.get('state') == 'playing' and available is not False:
                        lease.pop('reconnect', None)
                return reply(status, decision)

            def reconnect(lease):
                if lease is None:
                    lease = _leases[twin] = dict(uri=None, room=room, latency=1.0)
                lease['reconnect'] = True
                return answer(lease, {'state': 'pending', 'reason': 'reconnect'}, 'reconnect')

            def queue_next(lease, queue, seekable):
                # Only direct MA/provider identities: never search metadata for a
                # future song, which could queue the wrong recording.
                try:
                    item = (queue.get('next_item') or {}) if seekable and _state(queue) in ('playing', 'paused') else {}
                    uri = (item.get('media_item') or {}).get('uri') or item.get('uri') or ''
                    next_uri = _resolve({}, {'uri': uri}) if (
                        re.fullmatch(PROVIDER_URI, uri) or re.match(MA_URI, uri)) else None
                    if not next_uri:
                        lease['next'] = None
                        return
                    current = queue.get('current_item') or {}
                    current_uri = (current.get('media_item') or {}).get('uri') or current.get('uri') or ''
                    resolved_current = _resolve({}, {'uri': current_uri}) if (
                        re.fullmatch(PROVIDER_URI, current_uri) or re.match(MA_URI, current_uri)) else None
                    if next_uri in (resolved_current, current_uri, lease.get('uri')):
                        lease['next'] = None
                    elif next_uri != lease.get('next'):
                        if ma_api.command('player_queues/play_media', queue_id=twin,
                                          media=next_uri, option='replace_next', timeout=5) is not None:
                            lease['next'] = next_uri
                except Exception:
                    pass  # Best effort: preserve playback and retry next renewal.

            if not pid or pid.startswith('chauffeur-twin-'):
                return unavailable('not_ma')
            try:
                player = ma_api.command('players/get', player_id=pid)
                if not isinstance(player, dict):
                    return last_status()
                if not player:
                    # An explicit empty player is distinct from a failed read.
                    return unavailable('not_ma')
                state = _state(player)
                lease = _leases.get(twin)
                if lease:
                    lease['not_ma'] = 0
                if state not in ('playing', 'paused'):
                    if lease:
                        _stop(twin)
                    return reply({'state': 'idle'}, 'stop:idle', stopped=bool(lease))
                media = player.get('current_media') or {}
                # Some MA versions put elapsed fields on the player, others on media.
                position = {**player, **media}
                title = media.get('title') or media.get('name') or ''
                artist = media.get('artist') or ''
                status = dict(state=state, title=title, artist=artist)
                if state == 'paused':
                    if lease:
                        lease.pop('boundary_wait', None)
                        lease.pop('ahead_wait', None)
                        lease.pop('starting', None)
                        if lease.get('reconnect') and available is False:
                            return answer(lease, status)
                    queue = ma_api.command('player_queues/get', queue_id=twin)
                    if queue is None:
                        return last_status()
                    pause_refused = (_state(queue) == 'playing'
                                     and ma_api.command('player_queues/pause', queue_id=twin) is None)
                    if pause_refused and _twin_available(twin) is not False:
                        return unavailable('refused')
                    if not lease and _state(queue) in ('playing', 'paused'):
                        lease = _leases[twin] = dict(uri=((queue.get('current_item') or {}).get('media_item') or {}).get('uri'),
                                                    room=room, latency=1.0, until=_monotonic() + 60)
                    if lease:
                        if pause_refused:
                            lease['reconnect'] = True
                            return answer(lease, status)
                        disable_autofill(lease)
                        if _state(queue) in ('playing', 'paused'):
                            try:
                                room_queue = ma_api.command('player_queues/get', queue_id=pid)
                                if isinstance(room_queue, dict):
                                    item = (room_queue.get('current_item') or {}) if _state(room_queue) in ('playing', 'paused') else {}
                                    duration = _number(media.get('duration') or item.get('duration') or
                                                       (item.get('media_item') or {}).get('duration'))
                                    queue_next(lease, room_queue, duration > 0)
                            except Exception:
                                pass  # Next-item maintenance cannot prevent a paused answer.
                    return answer(lease, status)
                queue = ma_api.command('player_queues/get', queue_id=pid)
                if queue is None:
                    return last_status()
                queue_uri = ((queue.get('current_item') or {}).get('media_item') or {}).get('uri')
                # AirPlay may report an empty URI but full song metadata. Search
                # that item; TV/line-in URIs without metadata cannot be resolved.
                media_uri = media.get('uri') or ''
                resolvable = re.fullmatch(PROVIDER_URI, media_uri) or re.match(MA_URI, media_uri)
                if not title and not resolvable and not (queue_uri and _state(queue) in ('playing', 'paused')):
                    return unavailable('no_item')
                uri = _resolve(queue, media)
                if not uri:
                    return unavailable('no_match')
                twin_queue = ma_api.command('player_queues/get', queue_id=twin)
                if twin_queue is None:
                    return last_status()
                twin_uri = ((twin_queue.get('current_item') or {}).get('media_item') or {}).get('uri')
                twin_item = twin_queue.get('current_item') or {}
                twin_duration = _number(twin_item.get('duration') or (twin_item.get('media_item') or {}).get('duration'))
                item = (queue.get('current_item') or {}) if _state(queue) in ('playing', 'paused') else {}
                duration = _number(media.get('duration') or item.get('duration') or
                                   (item.get('media_item') or {}).get('duration'))
                twin_ahead = bool(lease and twin_uri and twin_uri == lease.get('next') and twin_uri != uri)
                remaining = duration - live_position(position, state)
                # A refused pause leaves a stale playing queue. Neither boundary
                # hold can stand in for attachment when that twin is still lost.
                reconnect_needed = bool(lease and lease.get('reconnect') and available is False)
                wait_for_room = (not reconnect_needed and twin_ahead and _state(twin_queue) == 'playing' and duration > 0
                                 and (remaining <= 2 or uri == lease.get('uri') and remaining <= 5))
                if (not reconnect_needed and lease and _state(twin_queue) == 'playing' and twin_uri and twin_uri == lease.get('uri')
                        and uri == lease.get('next') and uri != twin_uri and twin_duration > 0
                        and twin_duration - live_position(twin_queue, 'playing') <= 5):
                    # The room reached the boundary first. Let the queued song
                    # advance gaplessly, but restart if the twin remains stuck.
                    waited_since = lease.setdefault('boundary_wait', _monotonic())
                    if _monotonic() - waited_since <= 6:
                        lease.pop('ahead_wait', None)
                        return answer(lease, status, 'next')
                if wait_for_room:
                    # Only wait near the room's boundary, and recover if it stalls
                    # or restarts the old song instead of following the twin.
                    waited_since = lease.setdefault('ahead_wait', _monotonic())
                    if _monotonic() - waited_since <= 6:
                        lease.pop('boundary_wait', None)
                        return answer(lease, lease.get('status', status), 'hold')
                same = twin_uri == uri or (lease and lease['uri'] == uri and not twin_ahead)
                advanced = bool(lease and twin_uri == uri and lease['uri'] != twin_uri
                                and _state(twin_queue) in ('playing', 'paused'))
                latency = lease['latency'] if lease else 1.0
                seekable = duration > 0
                started = False
                decision = 'next' if advanced else 'same'
                # Keep a refused song change retryable without tearing down a
                # previously playing lease. First starts retain refusal cleanup.
                changing = bool(lease and lease.get('uri') and (lease['uri'] != uri or twin_ahead))

                needs_start = not same or _state(twin_queue) not in ('playing', 'paused')
                # A refused pause can leave a stale playing queue after MA has
                # lost the twin. Its reconnect lease must wait on resume too.
                if (needs_start or _state(twin_queue) == 'paused'
                        or lease and lease.get('reconnect')) and available is False:
                    if not attach_waited:
                        return wait_needed
                    return reconnect(lease)
                if lease:
                    # Preserve expired holds until the attach retry has passed;
                    # revalidation must not start another six-second wait.
                    lease.pop('boundary_wait', None)
                    lease.pop('ahead_wait', None)

                def refused_start(known_available):
                    if known_available is False:
                        return reconnect(lease)
                    if changing:
                        return answer(lease, dict(status, state='pending'), 'start')
                    return unavailable('refused')

                # Lease before play, so refusals and abandoned starts can be cleaned up.
                if lease is None:
                    lease = _leases[twin] = dict(uri=None, room=room, until=_monotonic() + 60, latency=latency)
                disable_autofill(lease)
                if needs_start:
                    decision = 'start'
                    live = live_position(position, state)
                    if seekable:
                        if ma_api.command('player_queues/clear', queue_id=twin) is None:
                            known_available = _twin_available(twin)
                            if known_available is False or twin_item:
                                return refused_start(known_available)
                    start = _monotonic()
                    if ma_api.command('player_queues/play_media', queue_id=twin, media=uri,
                                      option='add' if seekable else 'replace', timeout=5) is None:
                        return refused_start(_twin_available(twin))
                    if seekable and ma_api.command('player_queues/play_index', queue_id=twin, index=0,
                                                   seek_position=round(live + latency)) is None:
                        return refused_start(_twin_available(twin))
                    # The restart went through, so the queued next item is gone. Cleared
                    # only now so a refused restart still reads as twin-ahead and retries.
                    lease.update(uri=uri, room=room, offset=None, starting=start, next=None)
                    deadline = start + 15
                    while True:
                        twin_queue = ma_api.command('player_queues/get', queue_id=twin,
                                                    timeout=max(.1, deadline - _monotonic()))
                        if twin_queue is None:
                            return last_status()
                        if _state(twin_queue) == 'playing':
                            started = True
                            break
                        remaining = deadline - _monotonic()
                        if remaining <= 0:
                            return answer(lease, dict(status, state='pending'), decision)
                        _sleep(min(.1, remaining))
                else:
                    if advanced:
                        lease['offset'] = None
                        lease['next'] = None  # The twin consumed the previously queued item.
                        # Leave this song change untouched; refill on its next renewal.
                        started = True  # Measure on the next renewal; never seek at a song change.
                    if _state(twin_queue) == 'paused':
                        if ma_api.command('player_queues/play', queue_id=twin) is None:
                            if _twin_available(twin) is False:
                                return reconnect(lease)
                            return unavailable('refused')
                        lease['offset'] = None
                        started = True
                if 'starting' in lease and _state(twin_queue) == 'playing':
                    lease['latency'] = max(0, min(3, _monotonic() - lease.pop('starting')))
                if not advanced:
                    queue_next(lease, queue, seekable)
                live = live_position(position, state)
                if not started:
                    offset = live_position(twin_queue, 'playing') - live
                    # A large first offset can be a room seek before renewal.
                    # Correct it instead of keeping the jump as the baseline.
                    if seekable and abs(offset - (lease.get('offset') or 0)) > 5:
                        decision = 'seek'
                        lease['offset'] = None
                        if ma_api.command('player_queues/seek', queue_id=twin,
                                          position=round(live + lease['latency'])) is None:
                            _log.warning('Twin music drift seek refused')
                    elif lease.get('offset') is None:
                        lease['offset'] = offset
                lease.update(uri=uri, room=room)
                return answer(lease, status, decision)
            except Exception:
                return last_status()

    result = attempt()
    if result is wait_needed:
        # No lease lock during polling. Re-read discovery, room, queue and lease
        # after waiting: another request may have changed them in the meantime.
        available = _wait_for_attach(twin, available)
        attach_waited = True
        if not ma_api.token():
            return reply({'state': 'unavailable', 'reason': 'no_token'}, 'read_failed')
        try:
            pid = _room_player_id(entity_id)
        except Exception:
            with _lock:
                return reply(_leases.get(twin, {}).get('status', {'state': 'pending'}), 'read_failed')
        result = attempt()
    return result


def stop(twin_player_id):
    if not re.fullmatch(TWIN_ID, twin_player_id):
        raise ValueError('Invalid twin player id')
    with _lock:
        _log_decision('client', _leases.get(twin_player_id, {}).get('room'), twin_player_id, 'stop:client')
        if ma_api.token():
            _stop(twin_player_id)
        return {'state': 'idle'}


def expire_leases():
    with _lock:
        if not _leases or not ma_api.token():
            return
        for twin, lease in list(_leases.items()):
            if lease['until'] <= _monotonic():
                if lease.get('reconnect'):
                    # MA already lost this attachment; stop would be refused
                    # forever. Abandoned reconnect leases need only be forgotten.
                    _leases.pop(twin, None)
                    continue
                try:
                    _stop(twin)
                except Exception:
                    pass  # Leave the expired lease for the next maintenance tick.
