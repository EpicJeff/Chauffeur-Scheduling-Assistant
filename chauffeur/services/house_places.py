"""Pure discovery and evidence for rooms and buildings. No HA access."""
import hashlib
import re
import unicodedata

QUIET_MINUTES = {'presence': 5, 'motion': 20, 'camera': 20}
_EXCLUDED = {'animal', 'animals', 'vehicle', 'vehicles', 'package', 'packages',
             'pet', 'pets', 'sound', 'doorbell'}
_PERSON = {'motion', 'person', 'people', 'human'}


def _class(row):
    return ((row.get('_state') or {}).get('attributes') or {}).get('device_class')


def _areas(rows):
    areas = {}
    for row in sorted(rows, key=lambda r: r['entity_id']):
        if row.get('_device_id') and row.get('area'):
            areas.setdefault(row['_device_id'], row['area'])
    return {r['entity_id']: r.get('area') or r.get('_device_area') or
            areas.get(r.get('_device_id'), '') for r in rows}


def candidates(rows):
    """Return person detectors, using device membership rather than names alone."""
    devices = {}
    for row in rows:
        if row.get('_device_id'):
            devices.setdefault(row['_device_id'], set()).add(row['domain'])
    areas = _areas(rows)
    result = []
    for row in rows:
        if row['domain'] != 'binary_sensor':
            continue
        dc = _class(row)
        words = set(re.findall(r'\w+', row.get('name', '').casefold().replace('_', ' ')))
        if words & _EXCLUDED or dc in _EXCLUDED:
            continue
        domains = devices.get(row.get('_device_id'), set())
        kind = None
        if dc == 'occupancy' or (dc == 'presence' and not domains & {'person', 'device_tracker'}):
            kind = 'presence'
        elif dc == 'motion':
            kind = 'camera' if 'camera' in domains else 'motion'
        elif not dc and 'camera' in domains and words & _PERSON:
            kind = 'camera'
        if kind:
            result.append(dict(entity_id=row['entity_id'], kind=kind, name=row['name'],
                               area=areas[row['entity_id']], device=row.get('_device_name') or ''))
    return result


def default_places(rows):
    found = candidates(rows)
    areas = _areas(rows)
    result, used = [], set()
    for area in sorted({c['area'] for c in found if c['area']}):
        slug = re.sub(r'[^a-z0-9]+', '-', unicodedata.normalize('NFKD', area)
                      .encode('ascii', 'ignore').decode().lower()).strip('-') or 'place'
        key = slug
        if key in used:
            key = slug + '-' + hashlib.sha256(area.encode()).hexdigest()[:8]
        while key in used:
            key += '-2'
        used.add(key)
        result.append(dict(id=key, name=area[:60], outdoor=False, by_person=False,
                           sources=[{'entity_id': c['entity_id'], 'kind': c['kind']}
                                    for c in sorted(found, key=lambda c: c['entity_id']) if c['area'] == area],
                           signs=sorted(r['entity_id'] for r in rows if areas[r['entity_id']] == area and
                                        (r['domain'] in {'media_player', 'light', 'switch'} or
                                         r['domain'] == 'binary_sensor' and _class(r) in
                                         {'door', 'garage_door', 'opening'}))))
    return result


def clean(raw, rows, stored=None):
    """Validate the closed place form and return independent copies."""
    if not isinstance(raw, list):
        raise ValueError('Places must be a list.')
    known = {r['entity_id'] for r in rows}
    allowed = {c['entity_id']: c['kind'] for c in candidates(rows)}
    ids, sources, result = set(), set(), []
    stored_sources={s['entity_id']:s['kind'] for p in (stored or []) for s in p['sources']}
    known.update(e for p in (stored or []) for e in p['signs'])
    for eid, kind in stored_sources.items(): allowed.setdefault(eid,kind)
    for p in raw:
        if not isinstance(p, dict) or set(p) != {'id', 'name', 'outdoor', 'sources', 'signs', 'by_person'}:
            raise ValueError('A place has the wrong fields.')
        if not isinstance(p['id'], str) or not p['id'].strip() or p['id'] in ids:
            raise ValueError('Each place needs a unique id.')
        if not isinstance(p['name'], str) or not p['name'].strip() or len(p['name']) > 60:
            raise ValueError('A place needs a name of at most 60 characters.')
        if type(p['outdoor']) is not bool or type(p['by_person']) is not bool:
            raise ValueError('Outdoor and by person must be true or false.')
        if not isinstance(p['sources'], list) or not isinstance(p['signs'], list):
            raise ValueError('Sources and signs must be lists.')
        copied = []
        for source in p['sources']:
            if not isinstance(source, dict) or set(source) != {'entity_id', 'kind'}:
                raise ValueError('A source needs an entity and a kind.')
            eid, kind = source['entity_id'], source['kind']
            if not isinstance(eid, str) or not isinstance(kind, str) or kind not in {allowed.get(eid), stored_sources.get(eid)} or eid not in allowed or eid in sources:
                raise ValueError('Each source must be a known person detector used in just one place.')
            sources.add(eid)
            copied.append(dict(source, kind=allowed[eid]))
        if any(not isinstance(e, str) or e not in known for e in p['signs']):
            raise ValueError('A sign must name a known entity.')
        ids.add(p['id'])
        result.append({**p, 'sources': copied, 'signs': list(dict.fromkeys(p['signs']))})
    return result


def proven(series):
    return {'on', 'off'} <= {state for _, state in series}


def record_sign(memory, eid, state, since):
    """Keep the last readable state and actual use time across radio outages.

    A first readable sample retains its timestamp for the first pass after a
    restart; subsequent timestamps alone never imply somebody used a device.
    """
    previous = memory.get(eid)
    if previous is None:
        previous = memory[eid] = dict(state=None, used=None)
        if state not in (None, '', 'unknown', 'unavailable', 'none'):
            previous.update(state=state, used=since)
        return previous['used']
    if state not in (None, '', 'unknown', 'unavailable', 'none'):
        if previous['state'] is not None and previous['state'] != state:
            previous['used'] = since
        previous['state'] = state
    return previous['used'] if previous else None


def status(place, seen, now, proven_ids, uses=None):
    """An on source or use sign wins; only proven clear sources can say empty."""
    sources = place['sources']
    if any(seen.get(s['entity_id'], (None, None))[0] == 'on' for s in sources):
        return 'occupied'
    for eid in place['signs']:
        state, since = seen.get(eid, (None, None))
        if uses is not None:
            since = uses.get(eid)
        domain = eid.partition('.')[0]
        if domain == 'media_player' and state == 'playing':
            return 'occupied'
        if domain in {'binary_sensor', 'light', 'switch'} and state not in {
                None, '', 'unknown', 'unavailable', 'none'} and since is not None \
                and 0 <= now.timestamp() - since.timestamp() < 600:
            return 'occupied'
    if any(seen.get(s['entity_id'], (None, None))[0] in
           (None, '', 'unknown', 'unavailable', 'none') for s in sources):
        return 'unknown'
    reliable = [s for s in sources if s['entity_id'] in proven_ids]
    if not reliable:
        return 'unknown'
    readings = [(s, *seen.get(s['entity_id'], (None, None))) for s in reliable]
    if any(state != 'off' or since is None for _, state, since in readings):
        return 'unknown'
    if any(now.timestamp() - since.timestamp() < QUIET_MINUTES[s['kind']] * 60
           for s, _, since in readings):
        return 'occupied'
    return 'empty'
