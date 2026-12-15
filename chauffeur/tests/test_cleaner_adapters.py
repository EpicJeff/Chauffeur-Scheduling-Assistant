"""Invented registry rows following upstream Roomba+ and HA core formats."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from harness import check  # noqa: F401
from services import cleaner_adapters, ha_api

EID = 'vacuum.renamed_robot'
UID = 'roomba_plus_invented'
REGISTRY = [dict(entity_id=EID, platform='roomba_plus', device_id='robot', unique_id=UID,
                 options={'vacuum': {'area_mapping': {'studio': ['map_a_7'], 'hall': ['rid_8']},
                                     'last_seen_segments': [{'id': 'map_a_7', 'name': 'Studio', 'group': 'Map A'}]}})]
STATES = [dict(entity_id=EID, state='docked', attributes={'supported_features': 16384})]
for eid, key, suffix, value, attrs in [
    ('sensor.alpha', 'region_last_cleaned', 'last_cleaned_map_a_7', '2026-12-14T10:30:00+00:00', {'pmap_id': 'map_a', 'region_id': '7', 'last_duration_min': 12}),
    ('sensor.beta', 'region_last_cleaned', 'last_cleaned_8', '2026-12-14T10:40:00+00:00', {'pmap_id': None, 'region_id': '8'}),
    ('sensor.gamma', 'current_room', 'current_room', 'Studio', {'area_id': 'studio', 'area_name': 'Studio', 'current_room_source': 'estimate'}),
    ('binary_sensor.delta', 'bin_full', 'bin_full', 'on', {}),
    ('sensor.epsilon', 'mop_pad', 'mop_pad', 'reusable_wet', {}),
    ('sensor.zeta', 'mop_tank_level', 'mop_tank_level', '15', {'unit_of_measurement': '%'})]:
    REGISTRY.append(dict(entity_id=eid, platform='roomba_plus', device_id='robot',
                         translation_key=key, unique_id=UID + '_' + suffix))
    STATES.append(dict(entity_id=eid, state=value, attributes=attrs))


class CleanerAdapters(unittest.TestCase):
    def test_floor_signals_times_newest_map_and_generic(self):
        states = deepcopy(STATES)
        states[1]['last_changed'] = '2026-12-14T11:00:00Z'
        states[2].update(last_changed='2026-12-14T12:00:00Z', attributes={'pmap_id': 'pmapB'})
        states[3]['last_changed'] = '2026-12-14T12:30:00Z'
        rows = REGISTRY + [dict(entity_id='device_tracker.pose', device_id='robot', platform='roomba_plus')]
        states.append(dict(entity_id='device_tracker.pose', last_updated='2026-12-14T13:00:00Z',
                           attributes={'pmap_id': 'pmapC', 'x_mm': 0, 'y_mm': 0}))
        adapter = cleaner_adapters.RoombaPlus()
        self.assertEqual(adapter.last_map(EID, states, rows), ('pmapB', states[2]['state']))
        self.assertEqual(adapter.position_map(EID, states, rows), ('pmapC', states[-1]['last_updated']))
        self.assertEqual(adapter.current_area_at(EID, states, rows), states[3]['last_changed'])
        states[2]['state'] = 'unavailable'
        self.assertEqual(adapter.last_map(EID, states, rows), ('map_a', states[1]['state']))
        for name in ('last_map', 'position_map', 'current_area_at'):
            self.assertIsNone(getattr(cleaner_adapters.Generic(), name)(EID, states, rows))

    def test_last_map_uses_cleaned_time_across_ha_restart(self):
        states = deepcopy(STATES)
        states[1].update(state='2026-12-14T12:00:00Z', last_changed='2026-12-15T10:00:01Z')
        states[2].update(state='2026-12-14T11:00:00Z', last_changed='2026-12-15T10:00:02Z',
                         attributes={'pmap_id': 'older-map'})
        adapter = cleaner_adapters.RoombaPlus()
        self.assertEqual(adapter.last_map(EID, states, REGISTRY), ('map_a', states[1]['state']))
        for invalid in ('not-a-time', '2026-12-14T11:00:00'):
            states[2]['state'] = invalid
            self.assertEqual(adapter.last_map(EID, states, REGISTRY), ('older-map', states[2]['last_changed']))
        states[2]['last_changed'] = 'invalid'
        self.assertEqual(adapter.last_map(EID, states, REGISTRY), ('map_a', states[1]['state']))

    def test_position_shapes_order_finite_and_device_boundary(self):
        adapter = cleaner_adapters.Generic()
        rows = REGISTRY + [dict(entity_id=e, device_id=d) for e, d in
            [('sensor.pose', 'robot'), ('camera.pose', 'robot'), ('device_tracker.pose', 'robot'), ('device_tracker.other', 'other')]]
        shapes = [({'x_mm': 10, 'y_mm': 20}, ['x_mm'], ['y_mm'])] + [
            ({key: {'x': 10, 'y': 20}}, [key, 'x'], [key, 'y']) for key in ('vacuum_position', 'position', 'robot_position')]
        for attrs, x, y in shapes:
            states = [dict(entity_id=e, attributes=attrs) for e in ('sensor.pose', 'camera.pose', 'device_tracker.pose', 'device_tracker.other')]
            source = adapter.position_source(EID, states, rows)
            self.assertEqual(source, dict(entity='device_tracker.pose', x=x, y=y, unit_m=.001, mirror=None))
            states.append(dict(entity_id=EID, attributes=attrs))
            self.assertEqual(adapter.position_source(EID, states, rows)['entity'], EID)
        attrs = dict(x_mm=1, y_mm=2, position={'x': 3, 'y': 4})
        self.assertEqual(adapter.position_source(EID, {EID: dict(attributes=attrs)}, rows)['x'], ['x_mm'])
        for bad in (None, '3', True, float('nan'), float('inf')):
            self.assertIsNone(adapter.position_source(EID, {EID: dict(attributes={'x_mm': bad, 'y_mm': 2})}, rows))
        self.assertIsNone(adapter.position_source(EID, {'device_tracker.other': dict(attributes=attrs)}, rows))
        self.assertEqual(cleaner_adapters.RoombaPlus().position_source(EID,
            {'device_tracker.pose': dict(attributes=attrs)}, rows)['mirror'], None)
        self.assertEqual(cleaner_adapters.RoombaPlus().position_source(EID,
            {EID: dict(attributes=attrs), 'device_tracker.pose': dict(attributes=attrs)}, rows)['entity'], 'device_tracker.pose')

    def test_generic_bit_mapping_order_and_unknown(self):
        adapter = cleaner_adapters.Generic()
        self.assertEqual(adapter.clean_support(EID, STATES, REGISTRY), dict(supported=True, reason=None, areas=['studio', 'hall']))
        self.assertIsNone(adapter.clean_support(EID, STATES, [])['areas'])
        self.assertEqual(adapter.clean(EID, ['hall', 'studio'], STATES, REGISTRY),
                         [('vacuum', 'clean_area', {'entity_id': EID, 'cleaning_area_id': ['hall', 'studio']})])
        support = adapter.clean_support(EID, [], REGISTRY)
        self.assertFalse(support['supported'])
        self.assertEqual(support['reason'], "This robot's integration can't clean by room.")
        with self.assertRaises(ValueError):
            adapter.clean(EID, ['studio'], [], REGISTRY)
        with self.assertRaises(ValueError):
            adapter.clean(EID, ['other'], STATES, REGISTRY)
        self.assertIsNone(adapter.last_cleaned(EID, STATES, REGISTRY))
        self.assertIsNone(adapter.current_area(EID, STATES, REGISTRY))
        self.assertEqual(adapter.care(EID, STATES, REGISTRY), [])
        empty = deepcopy(REGISTRY); empty[0]['options']['vacuum']['area_mapping'] = {}
        self.assertEqual(adapter.clean_support(EID, STATES, empty)['areas'], [])

    def test_roomba_tracker_null_fallback_is_enabled_and_same_device(self):
        rows = REGISTRY + [dict(entity_id='device_tracker.' + name, platform='roomba_plus', device_id=device, disabled_by=disabled)
            for name, device, disabled in [('other', 'other', None), ('disabled', 'robot', 'user'), ('ready', 'robot', None)]]
        source = cleaner_adapters.RoombaPlus().position_source(EID, {}, rows)
        self.assertEqual(source, dict(entity='device_tracker.ready', x=['x_mm'], y=['y_mm'], unit_m=.001, mirror=None))
        self.assertIsNone(cleaner_adapters.position_reading(source, {'attributes': {'x_mm': None, 'y_mm': None}}))
        self.assertIsNone(cleaner_adapters.Generic().position_source(EID, {}, rows))

    def test_roomba_renames_unique_ids_and_device_boundaries(self):
        adapter = cleaner_adapters.adapter_for(EID, REGISTRY)
        self.assertIsInstance(adapter, cleaner_adapters.RoombaPlus)
        self.assertEqual(adapter.last_cleaned(EID, STATES, REGISTRY),
                         {'studio': STATES[1]['state'], 'hall': STATES[2]['state']})
        self.assertEqual(adapter.current_area(EID, STATES, REGISTRY), 'studio')
        self.assertEqual(adapter.care(EID, STATES, REGISTRY), [
            dict(label='Bin', value='Full', warn=True), dict(label='Pad', value='Reusable wet', warn=False),
            dict(label='Tank', value='15%', warn=True)])
        rows = deepcopy(REGISTRY)
        for row in rows: row.pop('translation_key', None)
        self.assertEqual(adapter.last_cleaned(EID, STATES, rows)['studio'], STATES[1]['state'])
        self.assertEqual(adapter.current_area(EID, STATES, rows), 'studio')
        for row in rows[1:]: row['device_id'] = 'another'
        self.assertEqual(adapter.last_cleaned(EID, STATES, rows), {})
        self.assertIsNone(adapter.current_area(EID, STATES, rows))
        self.assertIsInstance(cleaner_adapters.adapter_for(EID, []), cleaner_adapters.Generic)
        no_pad = deepcopy(STATES); no_pad[-2]['state'] = 'no_pad'
        self.assertTrue(adapter.care(EID, no_pad, REGISTRY)[1]['warn'])

    def test_multimap_unknown_unavailable_and_registry_options(self):
        rows = deepcopy(REGISTRY)
        rows[0]['options']['vacuum']['area_mapping']['other_floor'] = ['other_7']
        self.assertNotIn('other_floor', cleaner_adapters.RoombaPlus().last_cleaned(EID, STATES, rows))
        unavailable = [{**s, 'state': 'unavailable'} for s in STATES]
        self.assertEqual(cleaner_adapters.RoombaPlus().last_cleaned(EID, unavailable, rows), {})
        self.assertEqual(cleaner_adapters.RoombaPlus().care(EID, unavailable, rows), [])
        with patch.object(ha_api, '_entity_registry_cache', {'ts': 0., 'data': None}), \
             patch.object(ha_api, 'ws_command', return_value=REGISTRY):
            self.assertEqual(ha_api.get_entity_registry()[0]['options'], REGISTRY[0]['options'])

    def test_empty_map_id_uses_unambiguous_prime_mapping(self):
        states = deepcopy(STATES)
        states[2]['attributes']['pmap_id'] = ''
        adapter = cleaner_adapters.RoombaPlus()
        self.assertEqual(adapter.last_cleaned(EID, states, REGISTRY)['hall'], states[2]['state'])
        rows = deepcopy(REGISTRY)
        rows[0]['options']['vacuum']['area_mapping']['other_floor'] = ['rid_other/8']
        self.assertNotIn('hall', adapter.last_cleaned(EID, states, rows))

    def test_tank_percent_only_for_numeric_values(self):
        adapter = cleaner_adapters.RoombaPlus()
        for raw, value, warn in [('empty', 'empty', False), ('15', '15%', True), ('75.5', '75.5%', False), ('nan', 'nan', False), ('inf', 'inf', False), ('-inf', '-inf', False)]:
            with self.subTest(raw=raw):
                states = deepcopy(STATES); states[-1]['state'] = raw
                self.assertEqual(adapter.care(EID, states, REGISTRY)[-1], dict(label='Tank', value=value, warn=warn))


if __name__ == '__main__': unittest.main()
