"""Read a room's MA state and mirror it exclusively on a leased twin queue.

No HA service calls, grouping, volume writes or room playback commands belong
here. The single maintenance loop in main expires copies abandoned by a page.
"""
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


def listen(room, entity_id, twin_player_id):
    twin = twin_player_id
    if not re.fullmatch(TWIN_ID, twin):
        raise ValueError('Invalid twin player id')
    # Check before HA lookup and every MA operation, without holding the lease
    # lock across discovery's registry/state/player-list reads.
    if not ma_api.token():
        return {'state': 'unavailable', 'reason': 'no_token'}
    pid = _room_player_id(entity_id)
    with _lock:
        # Discovery may take time; recheck before touching any leased queue.
        if not ma_api.token():
            return {'state': 'unavailable', 'reason': 'no_token'}

        def unavailable(reason):
            if twin in _leases:
                try:
                    _stop(twin)
                except Exception:
                    _leases[twin]['until'] = 0
            return {'state': 'unavailable', 'reason': reason}

        if not pid or pid.startswith('chauffeur-twin-'):
            return unavailable('not_ma')
        try:
            player = ma_api.command('players/get', player_id=pid)
            if not isinstance(player, dict):
                return unavailable('refused')
            if not player:
                # MA answers null for a player it does not know (removed or renamed).
                return unavailable('not_ma')
            state = _state(player)
            lease = _leases.get(twin)
            if state not in ('playing', 'paused'):
                if lease:
                    _stop(twin)
                return {'state': 'idle'}
            media = player.get('current_media') or {}
            # Some MA versions put elapsed fields on the player, others on media.
            position = {**player, **media}
            title = media.get('title') or media.get('name') or ''
            artist = media.get('artist') or ''
            status = dict(state=state, title=title, artist=artist)
            if state == 'paused':
                queue = ma_api.command('player_queues/get', queue_id=twin) or {}
                if _state(queue) == 'playing' and ma_api.command('player_queues/pause', queue_id=twin) is None:
                    return unavailable('refused')
                if not lease and _state(queue) in ('playing', 'paused'):
                    lease = _leases[twin] = dict(uri=((queue.get('current_item') or {}).get('media_item') or {}).get('uri'),
                                                room=room, latency=1.0)
                if lease:
                    lease['until'] = _monotonic() + 60
                return status
            queue = ma_api.command('player_queues/get', queue_id=pid) or {}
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
            twin_queue = ma_api.command('player_queues/get', queue_id=twin) or {}
            twin_uri = ((twin_queue.get('current_item') or {}).get('media_item') or {}).get('uri')
            same = twin_uri == uri or (lease and lease['uri'] == uri)
            latency = lease['latency'] if lease else 1.0
            started = False
            # Lease before play, so a timeout/refusal is still stopped and retried.
            lease = _leases[twin] = dict(uri=uri, room=room, until=_monotonic() + 60, latency=latency)
            if not same or _state(twin_queue) not in ('playing', 'paused'):
                start = _monotonic()
                if ma_api.command('player_queues/play_media', queue_id=twin, media=uri, timeout=5) is None:
                    return unavailable('refused')
                deadline = start + 5
                while True:
                    twin_queue = ma_api.command('player_queues/get', queue_id=twin,
                                                timeout=max(.1, deadline - _monotonic())) or {}
                    if _monotonic() > deadline:
                        return unavailable('refused')
                    if _state(twin_queue) == 'playing':
                        latency = max(0, min(3, _monotonic() - start))
                        lease['latency'] = latency
                        started = True
                        break
                    if _monotonic() >= deadline:
                        return unavailable('refused')
                    _sleep(min(.1, deadline - _monotonic()))
            elif _state(twin_queue) == 'paused':
                if ma_api.command('player_queues/play', queue_id=twin) is None:
                    return unavailable('refused')
                started = True
            live = live_position(position, state)
            if started or abs(live_position(twin_queue, 'playing') - live) > 2:
                if ma_api.command('player_queues/seek', queue_id=twin, position=round(live + latency)) is None:
                    return unavailable('refused')
            lease['until'] = _monotonic() + 60
            return status
        except Exception:
            return unavailable('refused')


def stop(twin_player_id):
    if not re.fullmatch(TWIN_ID, twin_player_id):
        raise ValueError('Invalid twin player id')
    with _lock:
        if ma_api.token():
            _stop(twin_player_id)
        return {'state': 'idle'}


def expire_leases():
    with _lock:
        if not _leases or not ma_api.token():
            return
        for twin, lease in list(_leases.items()):
            if lease['until'] <= _monotonic():
                try:
                    _stop(twin)
                except Exception:
                    pass  # Leave the expired lease for the next maintenance tick.
