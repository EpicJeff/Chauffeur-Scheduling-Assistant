"""Pure integration adapters: describe areas and plan ordered HA service calls.

Area keys are HA switch entity ids, so entity renames are handled just like other
twin HA links. Device labels and entity-id prefixes never identify an area.
"""


class Generic:
    def active_areas(self, mower_eid, states, registry):
        return None

    def areas(self, mower_eid, states, registry, services):
        return {'supported': False, 'reason': "This mower's integration can't start by area.", 'areas': []}

    def start(self, mower_eid, keys, states, registry, services):
        raise ValueError(self.areas(mower_eid, states, registry, services)['reason'])

    def shapes(self, mower_eid, states, registry, services):
        return None


class Mammotion(Generic):
    def active_areas(self, mower_eid, states, registry):
        by_id = states if isinstance(states, dict) else {r['entity_id']: r for r in states}
        return [a['key'] for a in self.areas(mower_eid, states, registry, [])['areas']
                if by_id.get(a['key'], {}).get('state') == 'on']

    def areas(self, mower_eid, states, registry, services):
        mower = next((r for r in registry if r.get('entity_id') == mower_eid), {})
        device = mower.get('device_id')
        by_id = states if isinstance(states, dict) else {r['entity_id']: r for r in states}
        areas = []
        for row in registry:
            eid = row.get('entity_id') or ''
            if (not device or row.get('device_id') != device or row.get('platform') != 'mammotion'
                    or not eid.startswith('switch.') or row.get('disabled_by')):
                continue
            state = by_id.get(eid) or {}
            attrs = state.get('attributes') or {}
            # HA's compact registry list may omit translation_key. Upstream area
            # switches also expose a numeric hash; unrelated switches do not.
            if row.get('translation_key') not in ('area', 'area_plain') and type(attrs.get('hash')) is not int:
                continue
            if not state or state.get('state') in ('unavailable', 'unknown'):
                continue
            name = row.get('name') or attrs.get('friendly_name') or row.get('original_name') or eid
            areas.append({'key': eid, 'name': name})
        areas.sort(key=lambda a: (a['name'].casefold(), a['key']))
        return {'supported': bool(areas), 'reason': None if areas else 'This mower has no available map areas.', 'areas': areas}

    def start(self, mower_eid, keys, states, registry, services):
        result = self.areas(mower_eid, states, registry, services)
        if not result['supported']:
            raise ValueError(result['reason'])
        known = {area['key'] for area in result['areas']}
        if not isinstance(keys, (list, tuple)) or not keys or any(not isinstance(key, str) or key not in known for key in keys):
            raise ValueError('Choose available map areas for this mower.')
        keys = list(dict.fromkeys(keys))
        if any(row.get('domain') == 'mammotion' and 'start_mow' in (row.get('services') or {}) for row in services):
            return [('mammotion', 'start_mow', {'entity_id': mower_eid, 'areas': keys})]
        # Clear the old selection first, then select in the requested order.
        calls = [('switch', 'turn_off', {'entity_id': key}) for key in sorted(known - set(keys))]
        calls.extend(('switch', 'turn_on', {'entity_id': key}) for key in keys)
        return [*calls, ('lawn_mower', 'start_mowing', {'entity_id': mower_eid})]


def adapter_for(mower_eid, registry):
    platform = next((row.get('platform') for row in registry if row.get('entity_id') == mower_eid), None)
    return Mammotion() if platform == 'mammotion' else Generic()
