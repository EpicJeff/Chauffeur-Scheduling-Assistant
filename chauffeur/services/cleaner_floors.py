"""Pure dock discovery and timestamped floor resolution (no HA or storage IO).

Signals are (value, ISO time) pairs: room's value is its resolved dock id;
map and position values are pmap ids. Memory is the robot's mutable record.
"""
from datetime import datetime
from services import twin_objects


def robot_docks(plan, robot):
    def linked(dock):
        return bool(dock.get('id') and ((robot.get('id') and dock.get('robot') == robot['id'])
                                       or (robot.get('dock') and dock['id'] == robot['dock'])))

    candidates = []
    for building in twin_objects._rows(plan, 'buildings'):
        for collection in ('items', 'anchors'):
            for dock in twin_objects._rows(building, collection):
                if (twin_objects.kind(dock) != 'cleaner_dock' or dock.get('state') == 'ghost'
                        or not linked(dock)):
                    continue
                level = dock.get('level')
                host = dock.get('host') or {}
                for key, name in [('floor', 'rooms'), ('ceiling', 'rooms'), ('wall', 'walls'), ('roof', 'roofs')]:
                    if key in host:
                        level = next((p.get('level') for p in twin_objects._rows(building, name)
                                      if p.get('id') == host[key]), None)
                        break
                levels = twin_objects._rows(building, 'levels')
                index = next((i for i, p in enumerate(levels) if p.get('id') == level), 0)
                label = next((p.get('name') for p in levels if p.get('id') == level), None) or f'Level {index + 1}'
                candidates.append(dict(dock=dock['id'], building=building['id'], level=level,
                                       home=dock['id'] == robot.get('dock'), label=label))
    # Site docks remain valid calibration targets but have no indoor rooms.
    for dock in twin_objects._rows(plan.get('site'), 'furniture'):
        if (twin_objects.kind(dock) == 'cleaner_dock' and dock.get('state') != 'ghost'
                and linked(dock)):
            candidates.append(dict(dock=dock['id'], building=None, level=None,
                                   home=dock['id'] == robot.get('dock'), label='Outside'))
    selected = {}
    for row in candidates:
        key = (row['building'], row['level'])
        if key not in selected or row['home']:
            selected[key] = row
    docks = list(selected.values())
    if len({d['building'] for d in docks}) > 1:
        names = {b['id']: b.get('name') or b['id'] for b in twin_objects._rows(plan, 'buildings')}
        for dock in docks:
            if dock['building']:
                dock['label'] = f"{names.get(dock['building'], dock['building'])} · {dock['label']}"
    return docks


def floor_rooms(plan, docks):
    floors = {(d['building'], d['level']) for d in docks if d['building'] is not None and d['level'] is not None}
    return [dict(building=b['id'], room=r['id'], name=r.get('name', ''), area_id=r.get('ha_area'))
            for b in twin_objects._rows(plan, 'buildings') for r in twin_objects._rows(b, 'rooms')
            if (b['id'], r.get('level')) in floors and r.get('state') != 'ghost']


def dock_maps(plan, docks, mapping, resolve):
    out = {}
    for dock in docks:
        ids = set()
        for room in floor_rooms(plan, [dock]):
            segments = (mapping or {}).get(resolve(room['area_id']), [])
            for segment in segments if isinstance(segments, list) else []:
                if not isinstance(segment, str):
                    continue
                if segment.startswith('rid_'):
                    pmap, _, rid = segment[4:].partition('/')
                else:
                    pmap, _, rid = segment.rpartition('_')
                if pmap and rid:
                    ids.add(pmap)
        out[dock['dock']] = ids or None
    return out


def _time(value):
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return stamp.timestamp() if stamp.tzinfo else float('-inf')
    except (TypeError, ValueError, AttributeError):
        return float('-inf')


def resolve_floor(docks, maps, signals, memory):
    if not docks:
        return None
    known = {d['dock'] for d in docks}
    remembered = memory.get('dock') in known
    if len(docks) == 1:
        return dict(dock=docks[0]['dock'], by='only', since=memory.get('at') if remembered else None)
    for by in ('room', 'map', 'position'):
        signal = signals.get(by)
        if not signal:
            continue
        value, at = signal
        dock = value if by == 'room' and value in known else None
        if by != 'room':
            dock = next((d['dock'] for d in docks if value in (maps.get(d['dock']) or set())), None)
        if dock is None or remembered and memory.get('by') == 'picked' and _time(at) <= _time(memory.get('at')):
            continue
        if memory.get('dock') != dock:
            memory.clear()
            memory.update(dock=dock, at=at, by='seen')
        return dict(dock=dock, by=by, since=memory.get('at'))
    if remembered:
        return dict(dock=memory['dock'], by='picked' if memory.get('by') == 'picked' else 'remembered', since=memory.get('at'))
    return dict(dock=next((d['dock'] for d in docks if d['home']), docks[0]['dock']), by='home', since=None)
