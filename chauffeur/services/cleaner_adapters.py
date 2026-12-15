"""Pure room-cleaning adapters. Registry identities survive entity renames.

HA stores options.vacuum.area_mapping as {area_id: [segment_id, ...]}.
Roomba+ region_last_cleaned sensors carry pmap_id/region_id, not an HA
area; resolve through that mapping, never the sensor's room/device label.
"""
from datetime import datetime
import math

CLEAN_AREA = 16384
UNSUPPORTED = "This robot's integration can't clean by room."


def _states(states):
    return states if isinstance(states, dict) else {s['entity_id']: s for s in states or []}


def _robot(eid, registry):
    return next((r for r in registry or [] if r.get('entity_id') == eid), {})


def _mapping(eid, registry):
    options = _robot(eid, registry).get('options')
    vacuum = options.get('vacuum') if isinstance(options, dict) else None
    value = vacuum.get('area_mapping') if isinstance(vacuum, dict) else None
    return value if isinstance(value, dict) else None


def position_reading(source, state):
    """Read the sniffed attribute paths, in metres; reject strings and booleans."""
    values = []
    for axis in ('x', 'y'):
        value = (state or {}).get('attributes') or {}
        for key in source[axis]:
            value = value.get(key) if isinstance(value, dict) else None
        if type(value) not in (int, float) or not math.isfinite(value):
            return None
        value *= source['unit_m']
        if not math.isfinite(value):
            return None
        values.append(value)
    return values


class Generic:
    def position_source(self, vacuum_eid, states, registry):
        by_id, device = _states(states), _robot(vacuum_eid, registry).get('device_id')
        order = {'device_tracker': 0, 'sensor': 1, 'camera': 2}
        others = [r['entity_id'] for r in registry or [] if device and r.get('device_id') == device
                  and r.get('entity_id') and r['entity_id'] != vacuum_eid and not r.get('disabled_by')]
        others.sort(key=lambda eid: order.get(eid.partition('.')[0], 3))
        for eid in [vacuum_eid, *others]:
            for x, y in [(['x_mm'], ['y_mm']), *[([key, 'x'], [key, 'y']) for key in
                                                    ('vacuum_position', 'position', 'robot_position')]]:
                source = dict(entity=eid, x=x, y=y, unit_m=.001, mirror=None)
                if position_reading(source, by_id.get(eid)) is not None:
                    return source
        return None

    def clean_support(self, vacuum_eid, states, registry):
        features = ((_states(states).get(vacuum_eid) or {}).get('attributes') or {}).get('supported_features', 0)
        supported = type(features) is int and bool(features & CLEAN_AREA)
        mapping = _mapping(vacuum_eid, registry)
        areas = ([area for area, segments in mapping.items() if isinstance(area, str) and area
                  and isinstance(segments, list) and any(isinstance(s, str) and s for s in segments)]
                 if mapping is not None else None)
        return dict(supported=supported, reason=None if supported else UNSUPPORTED, areas=areas)

    def clean(self, vacuum_eid, area_ids, states, registry):
        support = self.clean_support(vacuum_eid, states, registry)
        if not support['supported']:
            raise ValueError(support['reason'])
        if (not isinstance(area_ids, (list, tuple)) or not area_ids
                or any(not isinstance(a, str) or not a for a in area_ids)):
            raise ValueError('Choose one or more linked rooms to clean.')
        if support['areas'] is not None and any(a not in support['areas'] for a in area_ids):
            raise ValueError('Every selected room must link to an area mapped for this robot.')
        return [('vacuum', 'clean_area', {'entity_id': vacuum_eid, 'cleaning_area_id': list(dict.fromkeys(area_ids))})]

    def last_cleaned(self, vacuum_eid, states, registry):
        return None

    def current_area(self, vacuum_eid, states, registry):
        return None

    def current_area_at(self, vacuum_eid, states, registry):
        return None

    def last_map(self, vacuum_eid, states, registry):
        return None

    def position_map(self, vacuum_eid, states, registry):
        return None

    def care(self, vacuum_eid, states, registry):
        return []


class RoombaPlus(Generic):
    def last_map(self, vacuum_eid, states, registry):
        latest = None
        for key, state in self._sensors(vacuum_eid, states, registry):
            pmap = (state.get('attributes') or {}).get('pmap_id')
            if key != 'region_last_cleaned' or not isinstance(pmap, str) or not pmap:
                continue
            stamp = None
            for at in (state.get('state'), state.get('last_changed')):
                try:
                    candidate = datetime.fromisoformat((at or '').replace('Z', '+00:00'))
                    if candidate.tzinfo is not None:
                        stamp = candidate
                        break
                except (TypeError, ValueError):
                    pass
            if stamp is None:
                continue
            if latest is None or stamp > latest[0]:
                latest = (stamp, pmap, at)
        return (latest[1], latest[2]) if latest else None

    def position_map(self, vacuum_eid, states, registry):
        source = self.position_source(vacuum_eid, states, registry)
        state = _states(states).get(source['entity'], {}) if source else {}
        pmap = (state.get('attributes') or {}).get('pmap_id')
        return (pmap, state.get('last_updated')) if isinstance(pmap, str) and pmap else None

    def current_area_at(self, vacuum_eid, states, registry):
        for key, state in self._sensors(vacuum_eid, states, registry):
            if key == 'current_room' and self.current_area(vacuum_eid, states, registry):
                return state.get('last_changed')
        return None

    def position_source(self, vacuum_eid, states, registry):
        # The task-1 contract records x_mm/y_mm on the robot's tracker.
        # No left-handed convention is recorded, so do not invent an axis flip.
        device, by_id = _robot(vacuum_eid, registry).get('device_id'), _states(states)
        fallback = None
        for row in registry or []:
            eid = row.get('entity_id') or ''
            if device and row.get('device_id') == device and eid.startswith('device_tracker.') and not row.get('disabled_by'):
                source = dict(entity=eid, x=['x_mm'], y=['y_mm'], unit_m=.001, mirror=None)
                if position_reading(source, by_id.get(eid)) is not None:
                    return source
                if row.get('platform') == 'roomba_plus' and fallback is None:
                    fallback = source
        return fallback or super().position_source(vacuum_eid, states, registry)

    def _sensors(self, eid, states, registry):
        robot, by_id = _robot(eid, registry), _states(states)
        device, uid = robot.get('device_id'), robot.get('unique_id')
        for row in registry or []:
            sensor = row.get('entity_id') or ''
            if (not device or row.get('device_id') != device or row.get('platform') != 'roomba_plus'
                    or row.get('disabled_by') or sensor.partition('.')[0] not in ('sensor', 'binary_sensor')):
                continue
            state = by_id.get(sensor) or {}
            if state.get('state') in (None, 'unknown', 'unavailable'):
                continue
            key = row.get('translation_key')
            if not key and uid and isinstance(row.get('unique_id'), str) and row['unique_id'].startswith(uid + '_'):
                suffix = row['unique_id'][len(uid) + 1:]
                key = 'region_last_cleaned' if suffix.startswith('last_cleaned_') else suffix
            yield key, state

    def last_cleaned(self, vacuum_eid, states, registry):
        mapping = _mapping(vacuum_eid, registry) or {}
        out = {}
        for key, state in self._sensors(vacuum_eid, states, registry):
            if key != 'region_last_cleaned':
                continue
            attrs = state.get('attributes') or {}
            rid, pmap = attrs.get('region_id'), attrs.get('pmap_id')
            if rid is None:
                continue
            rid = str(rid)
            if pmap:
                candidates = {f'{pmap}_{rid}', f'rid_{pmap}/{rid}'}
                areas = {a for a, segments in mapping.items() if isinstance(segments, list) and candidates.intersection(segments)}
            else:
                # Prime has globally unique region ids; if a mapping is
                # ambiguous, keep the room unknown rather than guess a floor.
                areas = {a for a, segments in mapping.items() if isinstance(segments, list) and any(
                    isinstance(s, str) and (s == f'rid_{rid}' or s.startswith('rid_') and s.endswith('/' + rid))
                    for s in segments)}
            try:
                stamp = datetime.fromisoformat(state['state'].replace('Z', '+00:00'))
                if stamp.tzinfo is None:
                    continue
            except (TypeError, ValueError):
                continue
            if len(areas) == 1:
                area = next(iter(areas))
                if area not in out or stamp > datetime.fromisoformat(out[area].replace('Z', '+00:00')):
                    out[area] = state['state']
        return out

    def current_area(self, vacuum_eid, states, registry):
        for key, state in self._sensors(vacuum_eid, states, registry):
            if key == 'current_room':
                area = (state.get('attributes') or {}).get('area_id')
                return area if isinstance(area, str) and area else None
        return None

    def care(self, vacuum_eid, states, registry):
        values = {key: state for key, state in self._sensors(vacuum_eid, states, registry)}
        out = []
        if state := values.get('bin_full'):
            full = state['state'] == 'on'
            out.append(dict(label='Bin', value='Full' if full else 'Not full', warn=full))
        if state := values.get('mop_pad'):
            raw = state['state']
            out.append(dict(label='Pad', value=raw.replace('_', ' ').capitalize(), warn=raw in ('no_pad', 'no_plate')))
        if state := values.get('mop_tank_level') or values.get('tank_level'):
            raw = state['state']
            value = raw
            try:
                number = float(raw)
                warn = math.isfinite(number) and number <= 20
                if math.isfinite(number):
                    value = f'{raw}%'
            except (ValueError, TypeError):
                warn = False
            out.append(dict(label='Tank', value=value, warn=warn))
        return out


def adapter_for(vacuum_eid, registry):
    return RoombaPlus() if _robot(vacuum_eid, registry).get('platform') == 'roomba_plus' else Generic()
