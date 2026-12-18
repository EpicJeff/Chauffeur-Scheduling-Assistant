"""The house tool (docs/superpowers/specs/2026-10-27-house-tool-design.md).

Argyle reads and controls Home Assistant devices through one tool, `house`.
Reads are open to anyone; writes respect HA's Assist exposure unless the
household lifts it; locks, alarms and garage doors need a parent or adult
(signed in, admin chat, or a VERIFIED voice). Every act reads the entity
back. Stubbed ha_api, the real services.house and the real tool entry point.

Run from chauffeur/:  python tests/test_house_tool.py
"""
import types
import unittest

from harness import check  # noqa: F401  (harness isolates CHAUFFEUR_DATA_DIR)

from services import agent_tools_v2, ha_api, house, maps, storage

LAMP_TOKEN = 'eyJ-secret-should-never-leave'
EV9_PARTS = ('engine', 'defrost', 'trunk', 'hood', 'front_left_door', 'front_right_door', 'back_left_door',
             'back_right_door', 'sunroof', 'locked')
TV_APPS = ('Netflix', 'YouTube', 'Disney+', 'Prime Video', 'Hulu', 'Max', 'Plex', 'Spotify', 'Paramount+',
           'Peacock', 'Apple TV', 'YouTube TV', 'Sling TV', 'Frndly TV')
# Live shape 2026-10-29: the Tesla Powerwall is ONE HA device ("My Home", Garage) with ~50 entities;
# only the entity names say Powerwall. (entity id, name, state, unit, device_class)
POWERWALL = (
    ('sensor.powerwall_version', 'Powerwall Version', 'unavailable', None, None),
    ('sensor.powerwall_percentage_charged', 'Powerwall Percentage charged', '40.129133242027', '%', 'battery'),
    ('sensor.powerwall_battery_power', 'Powerwall Battery power', '0.0', 'kW', 'power'),
    ('sensor.powerwall_solar_power', 'Powerwall Solar power', '10.119', 'kW', 'power'),
    ('sensor.powerwall_grid_power', 'Powerwall Grid power', '-8.495', 'kW', 'power'),
    ('sensor.powerwall_battery_charged', 'Powerwall Battery charged', '9.535', 'kWh', 'energy'),
    ('sensor.my_home_battery_exported', 'Powerwall Battery exported', '7.721', 'kWh', 'energy'),
    ('sensor.powerwall_island_status', 'Powerwall Island status', 'on_grid', None, 'enum'),
    ('number.powerwall_backup_reserve', 'Powerwall Backup reserve', '20', '%', 'battery'),
    ('binary_sensor.powerwall_grid_status', 'Powerwall Grid status', 'on', None, 'power'),
    ('switch.powerwall_storm_watch', 'Powerwall Storm watch', 'off', None, 'switch'),
    ('select.powerwall_operation_mode', 'Powerwall Operation mode', 'autonomous', None, None),
)
# Live 2026-10-29: HA's binary sensors speak in on/off; the device_class says what on MEANS.
# The EV9's 'Locked' sensor (device_class lock) reads on while the car is UNLOCKED.
EV9_CLASS = {'engine': 'running', 'trunk': 'door', 'hood': 'door', 'front_left_door': 'door',
             'front_right_door': 'door', 'back_left_door': 'door', 'back_right_door': 'door', 'locked': 'lock'}
# Live 2026-10-29: the Mercedes integration (mbapi2020) names the device by its VIN; only the device
# registry's manufacturer and model say Mercedes and GLS.
GLS_VIN = '4JGFF5KE8NA725308'
GLS_PARTS = {'front_left_door': 'door', 'front_right_door': 'door', 'trunk': 'door', 'locked': 'lock'}
EV9_ADDRESS = '12 Maple Lane, Example Township, Cary, Wake County, North Carolina, 27500, United States'


def _states():
    return [
        {'entity_id': 'light.office_lamp', 'state': 'on', 'last_changed': '2026-10-27T10:00:00+00:00',
         'attributes': {'friendly_name': 'Office Lamp', 'brightness': 128, 'color_mode': 'brightness',
                        'access_token': LAMP_TOKEN, 'supported_color_modes': ['brightness']}},
        {'entity_id': 'media_player.office_tv_2', 'state': 'on', 'last_changed': '2026-10-27T09:00:00+00:00',
         'attributes': {'friendly_name': 'Office TV', 'access_token': 'tv-token', 'entity_picture': '/api/x',
                        'app_id': 'com.att.tv', 'app_name': 'com.att.tv', 'device_class': 'tv'}},
        {'entity_id': 'remote.office_tv', 'state': 'on', 'last_changed': '2026-10-27T09:00:00+00:00',
         'attributes': {'friendly_name': 'Office TV', 'current_activity': 'com.att.tv', 'activity_list': list(TV_APPS)}},
        {'entity_id': 'media_player.living_room_tv_2', 'state': 'off', 'last_changed': '2026-10-27T09:00:00+00:00',
         'attributes': {'friendly_name': 'Living Room TV', 'device_class': 'tv'}},
        {'entity_id': 'remote.living_room_tv', 'state': 'off', 'last_changed': '2026-10-27T09:00:00+00:00',
         'attributes': {'friendly_name': 'Living Room TV', 'current_activity': None, 'activity_list': ['Netflix', 'YouTube']}},
        {'entity_id': 'remote.living_room', 'state': 'on', 'last_changed': '2026-10-27T09:00:00+00:00',
         'attributes': {'friendly_name': 'Living Room Apple TV'}},
        {'entity_id': 'remote.sunroom_tv', 'state': 'unavailable', 'last_changed': '2026-10-27T09:00:00+00:00',
         'attributes': {'friendly_name': 'Sunroom TV'}},
        {'entity_id': 'media_player.office_cast', 'state': 'playing', 'last_changed': '2026-10-27T09:00:00+00:00',
         'attributes': {'friendly_name': 'Office Google TV Media Player', 'app_name': 'YouTube',
                        'media_title': 'Peppa Pig Tales', 'media_artist': 'Peppa Pig Stories',
                        'media_position': 209.7, 'media_duration': 1994.6, 'media_content_type': 'video'}},
        {'entity_id': 'light.front_porch_column_1', 'state': 'off', 'last_changed': '2026-10-27T08:00:00+00:00',
         'attributes': {'friendly_name': 'Front Porch Column 1'}},
        {'entity_id': 'light.hall', 'state': 'off', 'last_changed': '2026-10-27T08:00:00+00:00',
         'attributes': {'friendly_name': 'Hall Light'}},
        {'entity_id': 'lock.front_door', 'state': 'locked', 'last_changed': '2026-10-27T07:00:00+00:00',
         'attributes': {'friendly_name': 'Front Door'}},
        # Live 2026-10-29: a house lock that is offline; "are all the doors locked" must say so.
        # Live 2026-10-29: locks named Pool House Kitchen / Pool House Changing Room with NO HA area were
        # 'not associated with the pool house'. A name that starts with a room's name is in that room.
        {'entity_id': 'lock.pool_house_kitchen', 'state': 'unlocked', 'last_changed': '2026-10-27T07:00:00+00:00',
         'attributes': {'friendly_name': 'Pool House Kitchen'}},
        {'entity_id': 'light.pool_house_deck', 'state': 'off', 'last_changed': '2026-10-27T07:00:00+00:00',
         'attributes': {'friendly_name': 'Deck'}},
        {'entity_id': 'lock.pool_house', 'state': 'unavailable', 'last_changed': '2026-10-27T07:00:00+00:00',
         'attributes': {'friendly_name': 'Pool House'}},
        {'entity_id': 'cover.main_garage', 'state': 'closed', 'last_changed': '2026-10-27T06:00:00+00:00',
         'attributes': {'friendly_name': 'Main Garage', 'device_class': 'garage'}},
        # Device 2026-10-29: "heat the pool to 83" found no pool heater; the entity was water_heater.pool,
        # named just "Pool". What a thing IS (its HA domain) is one of its names.
        {'entity_id': 'water_heater.pool', 'state': 'eco', 'last_changed': '2026-10-27T06:00:00+00:00',
         'attributes': {'friendly_name': 'Pool', 'temperature': 80, 'current_temperature': 78, 'min_temp': 60,
                        'max_temp': 104, 'operation_mode': 'eco', 'operation_list': ['eco', 'heat_pump', 'off']}},
        {'entity_id': 'sensor.garage_temp', 'state': '61', 'last_changed': '2026-10-27T06:00:00+00:00',
         'attributes': {'friendly_name': 'Garage Climate', 'device_class': 'temperature', 'unit_of_measurement': '°F'}},
        {'entity_id': 'cover.office_blind', 'state': 'open', 'last_changed': '2026-10-27T06:00:00+00:00',
         'attributes': {'friendly_name': 'Office Blind', 'device_class': 'blind'}},
        {'entity_id': 'light.hidden_strip', 'state': 'on', 'last_changed': '2026-10-27T06:00:00+00:00',
         'attributes': {'friendly_name': 'Office Strip'}},
        *[{'entity_id': f'binary_sensor.ev9_{k}', 'state': 'on' if k == 'locked' else 'off',
           'last_changed': '2026-10-27T06:00:00+00:00',
           'attributes': {'friendly_name': f'Kia EV9 {k.replace("_", " ").title()}',
                          **({'device_class': EV9_CLASS[k]} if k in EV9_CLASS else {})}}
          for k in EV9_PARTS],
        {'entity_id': 'device_tracker.ev9_location', 'state': 'home', 'last_changed': '2026-10-27T14:13:16+00:00',
         'last_updated': '2026-10-27T14:13:16+00:00',
         'attributes': {'friendly_name': 'Kia EV9 Location', 'source_type': 'gps', 'latitude': 35.780736,
                        'longitude': -78.915669, 'gps_accuracy': 0, 'in_zones': ['zone.home', 'zone.bus_stop']}},
        {'entity_id': 'sensor.garage_kia_ev9_geocoded_location', 'last_changed': '2026-10-27T14:13:16+00:00',
         'state': EV9_ADDRESS, 'attributes': {'friendly_name': 'Kia EV9 Geocoded Location'}},
        *[{'entity_id': f'binary_sensor.{GLS_VIN.lower()}_{k}', 'state': 'off', 'last_changed': '2026-10-29T06:00:00+00:00',
           'attributes': {'friendly_name': f'{GLS_VIN} {k.replace("_", " ").title()}', 'device_class': dc}}
          for k, dc in GLS_PARTS.items()],
        {'entity_id': f'device_tracker.{GLS_VIN.lower()}', 'state': 'home', 'last_changed': '2026-10-29T06:00:00+00:00',
         'attributes': {'friendly_name': f'{GLS_VIN} Device Tracker', 'source_type': 'gps', 'latitude': 35.78, 'longitude': -78.91}},
        {'entity_id': f'sensor.{GLS_VIN.lower()}_odometer', 'state': '45193.8', 'last_changed': '2026-10-29T06:00:00+00:00',
         'attributes': {'friendly_name': f'{GLS_VIN} Odometer', 'unit_of_measurement': 'km', 'device_class': 'distance'}},
        # Live 2026-10-29: a doorbell camera's 'Front Door Motion' outranked both cars for 'car doors'.
        *[{'entity_id': f'binary_sensor.front_door_{k}', 'state': 'off', 'last_changed': '2026-10-29T06:00:00+00:00',
           'attributes': {'friendly_name': f'Front Door {k.title()}', 'device_class': 'motion'}}
          for k in ('motion', 'person', 'vehicle', 'package')],
        {'entity_id': 'device_tracker.van', 'state': 'not_home', 'last_changed': '2026-10-27T15:00:00+00:00',
         'last_updated': '2026-10-27T15:00:00+00:00',
         'attributes': {'friendly_name': 'Van', 'latitude': 35.79, 'longitude': -78.78, 'gps_accuracy': 12}},
        {'entity_id': 'person.lorena_wilson', 'state': 'home', 'last_changed': '2026-10-27T13:00:00+00:00',
         'last_updated': '2026-10-27T13:00:00+00:00',
         'attributes': {'friendly_name': 'Lorena Wilson', 'source': 'device_tracker.lorena_phone',
                        'device_trackers': ['device_tracker.lorena_phone'], 'latitude': 35.70, 'longitude': -78.70,
                        'gps_accuracy': 20, 'user_id': 'u1'}},
        {'entity_id': 'device_tracker.lorena_phone', 'state': 'home', 'last_changed': '2026-10-27T13:00:00+00:00',
         'attributes': {'friendly_name': "Lorena's Phone", 'source_type': 'gps', 'latitude': 35.70, 'longitude': -78.70}},
        {'entity_id': 'person.jeff_wilson_2', 'state': 'not_home', 'last_changed': '2026-10-27T12:00:00+00:00',
         'last_updated': '2026-10-27T12:30:00+00:00',
         'attributes': {'friendly_name': 'Jeff Wilson', 'source': 'device_tracker.jeff_phone',
                        'device_trackers': ['device_tracker.jeffs_iphone_2', 'device_tracker.jeff_phone'],
                        'latitude': 35.81, 'longitude': -78.81, 'gps_accuracy': 5}},
        {'entity_id': 'device_tracker.jeff_phone', 'state': 'not_home', 'last_changed': '2026-10-27T12:00:00+00:00',
         'attributes': {'friendly_name': "Jeff's Phone", 'source_type': 'gps', 'latitude': 35.81, 'longitude': -78.81}},
        {'entity_id': 'device_tracker.jeffs_iphone_2', 'state': 'not_home', 'last_changed': '2026-10-27T11:00:00+00:00',
         'attributes': {'friendly_name': 'Jeff\u2019s iPhone (2)', 'source_type': 'gps', 'latitude': 35.80, 'longitude': -78.80}},
        {'entity_id': 'person.lily', 'state': 'unknown', 'last_changed': '2026-10-01T00:00:00+00:00',
         'attributes': {'friendly_name': 'Lily', 'device_trackers': []}},
        {'entity_id': 'device_tracker.lillian_bus', 'state': 'GREEN LEVEL HS', 'last_changed': '2026-10-27T07:30:00+00:00',
         'attributes': {'friendly_name': 'LILLIAN Bus', 'source_type': 'gps', 'latitude': 35.75, 'longitude': -78.95}},
        *[{'entity_id': eid, 'state': state, 'last_changed': '2026-10-29T06:00:00+00:00',
           'attributes': {'friendly_name': name, **({'unit_of_measurement': unit} if unit else {}),
                          **({'device_class': dc} if dc else {})}}
          for eid, name, state, unit, dc in POWERWALL],
        {'entity_id': 'automation.charge_powerwall_nightly', 'state': 'off', 'last_changed': '2026-10-29T06:00:00+00:00',
         'attributes': {'friendly_name': 'Powerwall - Charge Nightly'}},
    ]


REGISTRY = [
    {'entity_id': 'light.office_lamp', 'name': None, 'original_name': 'Office Lamp', 'aliases': [],
     'area_id': 'office', 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'hue'},
    {'entity_id': 'media_player.office_tv_2', 'name': 'Office TV', 'original_name': None, 'aliases': [],
     'area_id': 'office', 'device_id': 'dev_office_tv', 'hidden_by': None, 'disabled_by': None, 'platform': 'androidtv_remote'},
    {'entity_id': 'remote.office_tv', 'name': None, 'original_name': 'Office TV', 'aliases': [],
     'area_id': None, 'device_id': 'dev_office_tv', 'hidden_by': None, 'disabled_by': None, 'platform': 'androidtv_remote'},
    {'entity_id': 'media_player.living_room_tv_2', 'name': None, 'original_name': 'Living Room TV', 'aliases': [],
     'area_id': None, 'device_id': 'dev_living_tv', 'hidden_by': None, 'disabled_by': None, 'platform': 'androidtv_remote'},
    {'entity_id': 'remote.living_room_tv', 'name': None, 'original_name': 'Living Room TV', 'aliases': [],
     'area_id': None, 'device_id': 'dev_living_tv', 'hidden_by': None, 'disabled_by': None, 'platform': 'androidtv_remote'},
    {'entity_id': 'remote.living_room', 'name': None, 'original_name': 'Living Room Apple TV', 'aliases': [],
     'area_id': 'living_room', 'device_id': 'dev_apple_tv', 'hidden_by': None, 'disabled_by': None, 'platform': 'apple_tv'},
    {'entity_id': 'remote.sunroom_tv', 'name': None, 'original_name': 'Sunroom TV', 'aliases': [],
     'area_id': 'sunroom', 'device_id': 'dev_sunroom_tv', 'hidden_by': None, 'disabled_by': None, 'platform': 'androidtv_remote'},
    # Device 2026-10-28: the Cast face of the Office TV sits in NO HA area; only its name says Office.
    {'entity_id': 'media_player.office_cast', 'name': None, 'original_name': 'Office Google TV Media Player', 'aliases': [],
     'area_id': None, 'device_id': 'dev_office_cast', 'hidden_by': None, 'disabled_by': None, 'platform': 'cast'},
    {'entity_id': 'light.front_porch_column_1', 'name': None, 'original_name': 'Front Porch Column 1',
     'aliases': ['front porch column one'], 'area_id': 'front_yard', 'device_id': None,
     'hidden_by': None, 'disabled_by': None, 'platform': 'hue'},
    {'entity_id': 'light.hall', 'name': None, 'original_name': 'Hall Light', 'aliases': [],
     'area_id': 'hall', 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'hue'},
    {'entity_id': 'lock.front_door', 'name': None, 'original_name': 'Front Door', 'aliases': [],
     'area_id': 'hall', 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'august'},
    {'entity_id': 'lock.pool_house_kitchen', 'name': None, 'original_name': 'Pool House Kitchen', 'aliases': [],
     'area_id': None, 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'august'},
    {'entity_id': 'light.pool_house_deck', 'name': None, 'original_name': 'Deck', 'aliases': [],
     'area_id': 'pool_house', 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'hue'},
    {'entity_id': 'lock.pool_house', 'name': None, 'original_name': 'Pool House', 'aliases': [],
     'area_id': None, 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'august'},
    {'entity_id': 'cover.main_garage', 'name': None, 'original_name': 'Main Garage', 'aliases': [],
     'area_id': 'garage', 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'myq'},
    {'entity_id': 'water_heater.pool', 'name': None, 'original_name': 'Pool', 'aliases': [],
     'area_id': 'pool', 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'pentair'},
    {'entity_id': 'sensor.garage_temp', 'name': None, 'original_name': 'Garage Climate', 'aliases': [],
     'area_id': 'garage', 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'x'},
    {'entity_id': 'cover.office_blind', 'name': None, 'original_name': 'Office Blind', 'aliases': [],
     'area_id': 'office', 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'somfy'},
    {'entity_id': 'light.hidden_strip', 'name': None, 'original_name': 'Office Strip', 'aliases': [],
     'area_id': 'office', 'device_id': None, 'hidden_by': 'user', 'disabled_by': None, 'platform': 'wled'},
    *[{'entity_id': f'binary_sensor.ev9_{k}', 'name': None, 'original_name': k.replace('_', ' ').title(), 'aliases': [],
       'area_id': None, 'device_id': 'dev_ev9', 'hidden_by': None, 'disabled_by': None, 'platform': 'kia_uvo'}
      for k in EV9_PARTS],
    {'entity_id': 'device_tracker.ev9_location', 'name': None, 'original_name': 'Location', 'aliases': [],
     'area_id': None, 'device_id': 'dev_ev9', 'hidden_by': None, 'disabled_by': None, 'platform': 'kia_uvo'},
    {'entity_id': 'sensor.garage_kia_ev9_geocoded_location', 'name': None, 'original_name': 'Geocoded Location',
     'aliases': [], 'area_id': None, 'device_id': 'dev_ev9', 'hidden_by': None, 'disabled_by': None, 'platform': 'kia_uvo'},
    {'entity_id': 'device_tracker.van', 'name': None, 'original_name': 'Van', 'aliases': [],
     'area_id': None, 'device_id': 'dev_van', 'hidden_by': None, 'disabled_by': None, 'platform': 'mobile_app'},
    *[{'entity_id': f'binary_sensor.front_door_{k}', 'name': None, 'original_name': k.title(), 'aliases': [],
       'area_id': 'front_yard', 'device_id': 'dev_doorbell', 'hidden_by': None, 'disabled_by': None, 'platform': 'reolink'}
      for k in ('motion', 'person', 'vehicle', 'package')],
    *[{'entity_id': eid, 'name': None, 'original_name': name, 'aliases': [], 'area_id': None, 'device_id': 'dev_gls',
       'hidden_by': None, 'disabled_by': None, 'platform': 'mbapi2020'}
      for eid, name in ((f'binary_sensor.{GLS_VIN.lower()}_{k}', k.replace('_', ' ').title()) for k in GLS_PARTS)],
    {'entity_id': f'device_tracker.{GLS_VIN.lower()}', 'name': None, 'original_name': 'Device Tracker', 'aliases': [],
     'area_id': None, 'device_id': 'dev_gls', 'hidden_by': None, 'disabled_by': None, 'platform': 'mbapi2020'},
    {'entity_id': f'sensor.{GLS_VIN.lower()}_odometer', 'name': None, 'original_name': 'Odometer', 'aliases': [],
     'area_id': None, 'device_id': 'dev_gls', 'hidden_by': None, 'disabled_by': None, 'platform': 'mbapi2020'},
    *[{'entity_id': eid, 'name': None, 'original_name': name, 'aliases': [], 'area_id': None,
       'device_id': 'dev_jeff_phone' if eid == 'device_tracker.jeff_phone' else None,
       'hidden_by': None, 'disabled_by': None, 'platform': platform}
      for eid, name, platform in (('person.lorena_wilson', 'Lorena Wilson', 'person'),
                                  ('device_tracker.lorena_phone', "Lorena's Phone", 'mobile_app'),
                                  ('person.jeff_wilson_2', 'Jeff Wilson', 'person'),
                                  ('device_tracker.jeff_phone', "Jeff's Phone", 'mobile_app'),
                                  ('device_tracker.jeffs_iphone_2', 'Jeff\u2019s iPhone (2)', 'icloud'),
                                  ('person.lily', 'Lily', 'person'),
                                  ('device_tracker.lillian_bus', 'LILLIAN Bus', 'hctb'))],
    *[{'entity_id': eid, 'name': None, 'original_name': name.replace('Powerwall ', ''), 'aliases': [], 'area_id': None,
       'device_id': 'dev_powerwall', 'hidden_by': None, 'disabled_by': None, 'platform': 'powerwall'}
      for eid, name, _s, _u, _d in POWERWALL],
    {'entity_id': 'automation.charge_powerwall_nightly', 'name': None, 'original_name': 'Powerwall - Charge Nightly',
     'aliases': [], 'area_id': None, 'device_id': None, 'hidden_by': None, 'disabled_by': None, 'platform': 'automation'},
]

# Live shapes 2026-10-29: HA names the device, the person may rename it (name_by_user), and the
# integration says who made it and what it is. The Mercedes is named by its VIN.
DEVICES = [{'id': 'dev_ev9', 'name': 'EV9', 'name_by_user': 'Kia EV9', 'manufacturer': 'Kia USA', 'model': 'EV9',
            'area_id': 'garage'},
           {'id': 'dev_van', 'name': 'Van', 'area_id': None},
           {'id': 'dev_powerwall', 'name': 'My Home', 'name_by_user': 'Powerwall', 'manufacturer': 'Tesla',
            'model': 'Powerwall 3', 'area_id': 'garage'},
           {'id': 'dev_gls', 'name': GLS_VIN, 'name_by_user': None, 'manufacturer': 'Mercedes Benz',
            'model': 'Mercedes-Benz GLS 450 4MATIC SUV', 'area_id': 'garage'},
           {'id': 'dev_jeff_phone', 'name': 'Jeff iPhone', 'manufacturer': 'Apple', 'model': 'iPhone 15', 'area_id': None},
           {'id': 'dev_doorbell', 'name': 'Front Door', 'manufacturer': 'Reolink', 'model': 'Doorbell', 'area_id': 'front_yard'},
           {'id': 'dev_office_cast', 'name': 'GoogleTV1645', 'area_id': None},
           {'id': 'dev_office_tv', 'name': 'Office TV', 'area_id': 'office'},
           {'id': 'dev_living_tv', 'name': 'Living Room TV', 'area_id': 'living_room'},
           {'id': 'dev_apple_tv', 'name': 'Living Room Apple TV', 'area_id': 'living_room'}]

AREAS = [
    {'id': 'office', 'name': 'Office', 'entities': ['light.office_lamp', 'media_player.office_tv_2',
                                                    'remote.office_tv', 'cover.office_blind', 'light.hidden_strip']},
    {'id': 'living_room', 'name': 'Living Room', 'entities': ['media_player.living_room_tv_2', 'remote.living_room_tv',
                                                              'remote.living_room']},
    {'id': 'front_yard', 'name': 'Front Yard', 'entities': ['light.front_porch_column_1']},
    {'id': 'hall', 'name': 'Hall', 'entities': ['light.hall', 'lock.front_door']},
    {'id': 'pool_house', 'name': 'Pool House', 'entities': ['light.pool_house_deck']},
    {'id': 'pool', 'name': 'Pool', 'entities': []},
    {'id': 'garage', 'name': 'Garage', 'entities': ['cover.main_garage', 'device_tracker.ev9_location',
                                                    'sensor.garage_kia_ev9_geocoded_location',
                                                    *[f'binary_sensor.ev9_{k}' for k in EV9_PARTS],
                                                    *[row[0] for row in POWERWALL]]},
]

EXPOSED = {'water_heater.pool': True,
           'light.office_lamp': True, 'media_player.office_tv_2': True, 'light.front_porch_column_1': True,
           'lock.front_door': True, 'cover.main_garage': True, 'cover.office_blind': True, 'light.hall': False}

SERVICES = {'light': {'turn_on', 'turn_off', 'toggle'}, 'lock': {'lock', 'unlock'},
            'cover': {'open_cover', 'close_cover'}, 'media_player': {'turn_off', 'turn_on'},
            'remote': {'turn_on', 'turn_off', 'send_command'},
            'water_heater': {'set_temperature', 'set_operation_mode', 'turn_on', 'turn_off'}}


def voice(level, member=None):
    return types.SimpleNamespace(level=level, member=lambda: member,
                                 verified_member=lambda: member if level == 'verified' else None)


class HouseToolTests(unittest.TestCase):
    def test_task25_run_prompt_names_appliances_fields_and_sink_finish(self):
        text=agent_tools_v2.HouseDesignTool.model_fields['edit'].description
        for words in ['rangetop 24-48 (default 36)','beverage_fridge 15-24 (default 24)',
                      'wine_column 18-48 (default 24)','appliance_bay 18-36 (default 24)',
                      'forward_in 0-3','alcove true','plain/fluted','single/double',
                      'materials={box,doors,counter,hardware,appliance,sink}']:
            self.assertIn(words,text)

    def test_run_prompt_has_open_uppers_and_built_in_depths(self):
        text=agent_tools_v2.HouseDesignTool.model_fields['edit'].description
        self.assertIn('bottom_in 24-120, height_in 6-96',text)
        self.assertIn('depth_in 6-36',text)
        self.assertIn('upper.depth_in 6-24',text)

    def test_media_catalogue_excludes_hidden_twin_players(self):
        from unittest.mock import patch
        hidden = [{'entity_id': 'media_player.hidden', 'state': 'playing',
                   'attributes': {'friendly_name': 'Renamed', 'mass_player_id': 'chauffeur-twin-device'}},
                  {'entity_id': 'media_player.hidden_name', 'state': 'playing',
                   'attributes': {'friendly_name': 'Chauffeur twin abcd'}}]
        with patch.object(ha_api, 'get_states', return_value=hidden):
            self.assertEqual(house._catalogue(), [])

    def setUp(self):
        self.calls = []
        self.tv_ignores_launches = False
        self.tv_opens_browser = False
        self.tv_claims = None
        self.states = _states()
        self.settings = {}
        self.orig = {}

        def stub(mod, name, value):
            self.orig[(mod, name)] = getattr(mod, name)
            setattr(mod, name, value)
        tests = self

        def call_service(domain, service, data=None, return_response=False, timeout=None):
            tests.calls.append((domain, service, dict(data or {})))
            eid = (data or {}).get('entity_id')
            after = {('light', 'turn_on'): 'on', ('light', 'turn_off'): 'off', ('lock', 'unlock'): 'unlocked',
                     ('lock', 'lock'): 'locked', ('cover', 'open_cover'): 'open', ('media_player', 'turn_off'): 'off'}
            if (domain, service) == ('remote', 'turn_on') and not tests.tv_ignores_launches:
                # The TV never echoes a link: the twin reports the package id, the remote
                # reports the configured NAME when HA knows the id, else the package.
                twin = {'remote.office_tv': 'media_player.office_tv_2',
                        'remote.living_room_tv': 'media_player.living_room_tv_2'}.get(eid)
                sent = (data or {}).get('activity')
                hit = next(((n, p) for n, p, a, links in house.KNOWN_APPS if sent in (*links, p)), None)
                # Device 2026-10-29 (TCL Google TV): a link lands only when an installed app claims it;
                # an unclaimed https link opens the TV's browser; an unclaimed scheme does nothing at all.
                claimed = (tests.tv_claims is None or sent in tests.tv_claims) and not tests.tv_opens_browser
                if claimed:
                    package = hit[1] if hit else sent
                    shown = hit[0] if hit and hit[0] in TV_APPS else package
                elif str(sent).startswith(('http://', 'https://')):
                    package = shown = 'com.tcl.browser'
                else:
                    package = shown = None
                for s in tests.states:
                    if s['entity_id'] == eid:
                        s['state'] = 'on'
                        if sent and shown:
                            s['attributes']['current_activity'] = shown
                    if s['entity_id'] == twin:
                        s['state'] = 'on'
                        if sent and package:
                            s['attributes']['app_id'] = package
            for s in tests.states:
                if s['entity_id'] == eid and (domain, service) in after:
                    s['state'] = after[(domain, service)]
                    if (domain, service) == ('light', 'turn_on') and 'brightness_pct' in (data or {}):
                        s['attributes']['brightness'] = round(data['brightness_pct'] * 255 / 100)
            return []
        stub(ha_api, 'get_states', lambda ttl=5: tests.states)
        stub(ha_api, 'get_entity_registry', lambda ttl=300: REGISTRY)
        stub(ha_api, 'get_area_map', lambda ttl=60: AREAS)
        stub(ha_api, 'get_device_registry', lambda ttl=300: DEVICES)
        self.geocoded = []
        stub(maps, 'reverse_geocode', lambda lat, lon: (tests.geocoded.append((lat, lon)) or 'Target, 12 Elm St, Cary'))
        stub(ha_api, 'get_exposed', lambda ttl=60: dict(EXPOSED))
        stub(ha_api, 'call_service', call_service)
        stub(ha_api, 'has_service', lambda d, s: s in SERVICES.get(d, set()))
        stub(ha_api, 'get_history', lambda entity_id, hours=24: tests.history(entity_id, hours))
        stub(ha_api, 'mode', lambda: 'supervisor')
        stub(storage, 'get_settings', lambda: dict(tests.settings))
        stub(house, '_settle', lambda: None)  # no 0.6 s sleep in tests
        with storage.db_lock:
            storage.members_table.truncate()
        storage.add_member({'id': 'm_lorena', 'name': 'Lorena', 'role': 'parent', 'voice_aliases': ['Mom'],
                            'ha_person_entity': 'person.lorena_wilson'})
        storage.add_member({'id': 'm_lily', 'name': 'Lily', 'role': 'child', 'ha_person_entity': 'person.lily'})
        storage.add_member({'id': 'm_james', 'name': 'James', 'role': 'child'})
        from services import stages
        self.private_location = set()
        stub(stages, 'can', lambda member, capability: (capability != 'private_location'
                                                        or (member or {}).get('id') in tests.private_location))
        self.history_rows = []

    def history(self, entity_id, hours):
        return self.history_rows

    def tearDown(self):
        for (mod, name), value in self.orig.items():
            setattr(mod, name, value)
        with storage.db_lock:
            storage.members_table.truncate()

    def run_tool(self, **kw):
        return agent_tools_v2.house(**kw)

    # --- find ---------------------------------------------------------------
    def test_find_ranks_the_named_device_first_and_matches_aliases(self):
        res = self.run_tool(action='find', query='office lamp')
        self.assertEqual(res['status'], 'success')
        self.assertEqual(res['candidates'][0]['entity_id'], 'light.office_lamp')
        self.assertEqual(res['candidates'][0]['ha_area'], 'Office')
        self.assertNotIn('area', res['candidates'][0], 'the HA room must not be called a location-sounding "area"')
        ids = [c['entity_id'] for c in self.run_tool(action='find', query='front porch column one')['candidates']]
        self.assertEqual(ids[0], 'light.front_porch_column_1', 'the registry alias did not match')

    def test_find_skips_hidden_entities_and_filters_by_domain(self):
        ids = [c['entity_id'] for c in self.run_tool(action='find', query='office')['candidates']]
        self.assertNotIn('light.hidden_strip', ids)
        ids = [c['entity_id'] for c in self.run_tool(action='find', query='office', domain='light')['candidates']]
        self.assertEqual(ids, ['light.office_lamp'])

    def test_find_by_area_lists_the_rooms_devices(self):
        ids = {c['entity_id'] for c in self.run_tool(action='find', query='garage')['candidates']}
        self.assertIn('cover.main_garage', ids)

    # --- a device is many sensors (2026-10-29) --------------------------------
    def test_one_word_finds_every_sensor_on_the_device_with_units(self):
        """Live 2026-10-29: "what level is the Powerwall battery" found ONE entity, Powerwall Version
        (unavailable), and Argyle said unknown; the percentage sat on the same device unseen. A query
        that names a device answers with the whole device: every entity, unit and device_class."""
        res = self.run_tool(action='find', query='powerwall')
        self.assertEqual(res['status'], 'success', res)
        ids = [c['entity_id'] for c in res['candidates']]
        self.assertGreater(len(ids), 1, 'Powerwall Version alone was the live failure')
        self.assertTrue(all(c['device'] == 'Powerwall' for c in res['candidates'] if c['domain'] != 'automation'))
        dev = res['devices'][0]
        self.assertEqual(dev['device'], 'Powerwall', 'the name the person gave the device in HA wins')
        self.assertEqual((dev['make'], dev['model']), ('Tesla', 'Powerwall 3'))
        self.assertEqual(dev['ha_area'], 'Garage')
        rows = {r['entity_id']: r for r in dev['entities']}
        self.assertEqual(len(rows), len(POWERWALL), 'every entity on the device, not only the matching ones')
        pct = rows['sensor.powerwall_percentage_charged']
        self.assertEqual((pct['state'], pct['unit'], pct['device_class']), ('40.129133242027', '%', 'battery'))
        self.assertEqual(rows['sensor.powerwall_version']['state'], 'unavailable')
        self.assertNotIn('unit', rows['sensor.powerwall_version'])
        self.assertNotIn('automation.charge_powerwall_nightly', rows, 'off-device entities are not the device')
        self.assertEqual(self.calls, [])

    def test_a_devices_own_name_finds_its_sensors_too(self):
        for query, device, member in (('kia ev9', 'Kia EV9', 'binary_sensor.ev9_engine'),
                                      ('my home', 'Powerwall', 'sensor.powerwall_percentage_charged')):
            res = self.run_tool(action='find', query=query)
            self.assertEqual(res['devices'][0]['device'], device, res.get('devices'))
            self.assertIn(member, [r['entity_id'] for r in res['devices'][0]['entities']])

    def test_reading_a_device_by_name_answers_the_whole_device(self):
        res = self.run_tool(action='read', query='powerwall', acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['device']['device'], 'Powerwall')
        rows = {r['entity_id']: r for r in res['device']['entities']}
        self.assertEqual(rows['sensor.powerwall_percentage_charged']['unit'], '%')
        self.assertIn('automation.charge_powerwall_nightly', [c['entity_id'] for c in res['other']],
                      'matches off the device are still shown, apart')
        self.assertEqual(self.calls, [])

    def test_a_query_across_two_devices_stays_ambiguous_but_groups_them(self):
        res = self.run_tool(action='read', query='garage')
        self.assertEqual(res['status'], 'ambiguous', res)
        self.assertEqual({d['device'] for d in res['devices']}, {'Kia EV9', 'Powerwall', GLS_VIN})
        self.assertEqual(self.calls, [])

    def test_a_loose_word_never_drags_in_every_device_with_such_a_sensor(self):
        """Live 2026-10-29: 'powerwall battery' grouped 27 devices (phones, a mower, a siren)
        because any name with 'battery' scored above the fuzzy floor."""
        self.states.append({'entity_id': 'sensor.ev9_battery', 'state': '81', 'last_changed': '2026-10-29T06:00:00+00:00',
                            'attributes': {'friendly_name': 'Kia EV9 Battery', 'unit_of_measurement': '%',
                                           'device_class': 'battery'}})
        REGISTRY.append({'entity_id': 'sensor.ev9_battery', 'name': None, 'original_name': 'Battery', 'aliases': [],
                         'area_id': None, 'device_id': 'dev_ev9', 'hidden_by': None, 'disabled_by': None, 'platform': 'kia_uvo'})
        try:
            res = self.run_tool(action='find', query='powerwall battery')
            self.assertEqual([d['device'] for d in res['devices']], ['Powerwall'])
            res = self.run_tool(action='find', query='ev9 battery')
            self.assertEqual([d['device'] for d in res['devices']], ['Kia EV9'])
        finally:
            REGISTRY.pop()

    def test_candidate_rows_carry_unit_and_device_class_only_when_the_entity_has_them(self):
        row = self.run_tool(action='find', query='backup reserve')['candidates'][0]
        self.assertEqual((row['entity_id'], row['unit'], row['device_class']),
                         ('number.powerwall_backup_reserve', '%', 'battery'))
        lamp = self.run_tool(action='find', query='office lamp')['candidates'][0]
        self.assertNotIn('unit', lamp)
        self.assertNotIn('device_class', lamp)

    def test_a_device_with_too_many_entities_is_capped_with_a_count(self):
        for i in range(70):
            self.states.append({'entity_id': f'sensor.rack_{i}', 'state': str(i), 'last_changed': '2026-10-29T06:00:00+00:00',
                                'attributes': {'friendly_name': f'Rack Sensor {i}', 'unit_of_measurement': 'W'}})
            REGISTRY.append({'entity_id': f'sensor.rack_{i}', 'name': None, 'original_name': f'Sensor {i}', 'aliases': [],
                             'area_id': None, 'device_id': 'dev_rack', 'hidden_by': None, 'disabled_by': None, 'platform': 'x'})
        DEVICES.append({'id': 'dev_rack', 'name': 'Rack', 'area_id': None})
        try:
            dev = self.run_tool(action='find', query='rack sensor')['devices'][0]
            self.assertEqual(len(dev['entities']), 60)
            self.assertEqual(dev['more'], 10)
        finally:
            del REGISTRY[-70:]
            DEVICES.pop()

    def test_a_binary_sensor_reads_in_home_assistants_words_not_on_off(self):
        """Live 2026-10-29: "are the Kia doors locked" was answered yes while HA's card said Unlocked:
        the Locked sensor (device_class lock) was handed over as 'on', which MEANS unlocked."""
        rows = {r['entity_id']: r for r in self.run_tool(action='find', query='kia ev9')['devices'][0]['entities']}
        self.assertEqual((rows['binary_sensor.ev9_locked']['state'], rows['binary_sensor.ev9_locked']['raw_state']),
                         ('unlocked', 'on'))
        self.assertEqual(rows['binary_sensor.ev9_front_left_door']['state'], 'closed')
        self.assertEqual(rows['binary_sensor.ev9_engine']['state'], 'not running')
        self.assertEqual(rows['binary_sensor.ev9_defrost']['state'], 'off', 'no device_class, no translation')
        self.assertNotIn('raw_state', rows['binary_sensor.ev9_defrost'])
        self.assertEqual(rows['device_tracker.ev9_location']['state'], 'home')
        read = self.run_tool(action='read', entity_id='binary_sensor.ev9_locked')['entity']
        self.assertEqual((read['state'], read['raw_state']), ('unlocked', 'on'))
        self.assertEqual(self.run_tool(action='read', entity_id='lock.front_door')['entity']['state'], 'locked')
        self.assertEqual(self.run_tool(action='read', entity_id='light.office_lamp')['entity']['state'], 'on')
        cand = self.run_tool(action='find', query='ev9 locked')['candidates'][0]
        self.assertEqual((cand['entity_id'], cand['state']), ('binary_sensor.ev9_locked', 'unlocked'))

    def test_a_plural_word_finds_the_singular_name(self):
        ids = [c['entity_id'] for c in self.run_tool(action='find', query='kia doors')['candidates']]
        self.assertIn('binary_sensor.ev9_front_left_door', ids)
        self.assertEqual(self.run_tool(action='find', query='office lamps')['candidates'][0]['entity_id'],
                         'light.office_lamp')

    def test_a_car_named_by_its_vin_is_found_by_its_make_and_model(self):
        """Live 2026-10-29: "are the Mercedes doors closed" found no device; the Mercedes integration
        names the device by its VIN and only the registry's manufacturer and model say Mercedes GLS."""
        for query in ('mercedes', 'gls', 'the mercedes doors', 'benz'):
            res = self.run_tool(action='find', query=query)
            self.assertEqual([d['device'] for d in res['devices']], [GLS_VIN], (query, res.get('devices')))
            dev = res['devices'][0]
            self.assertEqual((dev['make'], dev['model']), ('Mercedes Benz', 'Mercedes-Benz GLS 450 4MATIC SUV'))
            rows = {r['entity_id']: r['state'] for r in dev['entities']}
            self.assertEqual(rows[f'binary_sensor.{GLS_VIN.lower()}_front_left_door'], 'closed')
        res = self.run_tool(action='read', query='mercedes')
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['device']['make'], 'Mercedes Benz')
        self.assertEqual(self.run_tool(action='find', query='tesla')['devices'][0]['device'], 'Powerwall')

    def test_car_names_every_car_and_never_a_phone(self):
        """Live 2026-10-29: "are the car doors closed" answered for the Kia alone. A car is a device
        with a tracker and doors, locks or an odometer; a phone has a tracker and nothing of a car."""
        for query in ('car doors', 'the cars', 'car locks'):
            res = self.run_tool(action='find', query=query)
            self.assertEqual({d['device'] for d in res['devices']}, {'Kia EV9', GLS_VIN}, (query, res.get('devices')))
            self.assertTrue(all(d['kind'] == 'car' for d in res['devices']))
        # 'vehicle' is also the doorbell's vehicle-detection sensor; the cars still come, marked as cars.
        res = self.run_tool(action='find', query='vehicle')
        self.assertLessEqual({'Kia EV9', GLS_VIN}, {d['device'] for d in res['devices'] if d.get('kind') == 'car'})
        ids = [c['entity_id'] for c in self.run_tool(action='find', query='car doors')['candidates']]
        self.assertIn('binary_sensor.ev9_front_left_door', ids)
        self.assertNotIn('binary_sensor.front_door_motion', ids, 'a doorbell is not a car door')
        res = self.run_tool(action='read', query='car doors')
        self.assertEqual(res['status'], 'success', res)
        doors = res['categories'][0]
        self.assertEqual({r['device'] for r in doors['entities']}, {'Kia EV9', GLS_VIN}, 'both cars, never one')
        self.assertNotIn('Jeff iPhone', repr(res))
        # Live 2026-10-29: the Mercedes integration exposes no door entity at all; silence is not 'closed'.
        self.states[:] = [s for s in self.states if not (s['entity_id'].startswith(f'binary_sensor.{GLS_VIN.lower()}_')
                                                         and s['attributes'].get('device_class') == 'door')]
        doors = self.run_tool(action='read', query='are the car doors closed')['categories'][0]
        self.assertEqual({r['device'] for r in doors['entities']}, {'Kia EV9'})
        self.assertIn(f'No doors reported by: {GLS_VIN}', doors['message'])
        self.assertEqual(self.calls, [])

    def test_a_name_that_starts_with_a_rooms_name_is_in_that_room(self):
        """Live 2026-10-29: "is the pool house locked" answered 'no locks in the pool house' for locks named
        Pool House Kitchen and Pool House Changing Room that sat in no HA area. The name is enough: an
        entity or device without an area whose name starts with a room's name is in that room, longest
        room name first (Pool House before Pool), and HA's own assignment always wins."""
        res = self.run_tool(action='find', query='pool house')
        ids = [c['entity_id'] for c in res['candidates']]
        self.assertIn('lock.pool_house_kitchen', ids, ids)
        self.assertIn('light.pool_house_deck', ids, 'the room\'s assigned entity is still there')
        row = next(c for c in res['candidates'] if c['entity_id'] == 'lock.pool_house_kitchen')
        self.assertEqual(row['ha_area'], 'Pool House')
        self.assertTrue(row['ha_area_inferred'], 'say when the room was read off the name, never off HA')
        deck = next(c for c in res['candidates'] if c['entity_id'] == 'light.pool_house_deck')
        self.assertNotIn('ha_area_inferred', deck)
        cat = self.run_tool(action='read', query='is the pool house locked')['categories'][0]
        self.assertEqual({r['entity_id'] for r in cat['entities']}, {'lock.pool_house_kitchen', 'lock.pool_house'})
        self.assertIn('unlocked: Pool House Kitchen', cat['message'])
        hall = self.run_tool(action='read', entity_id='light.hall')['entity']
        self.assertEqual(hall['ha_area'], 'Hall')

    # --- a category is every such thing in the house (2026-10-29) --------------
    def test_are_all_the_doors_locked_tallies_every_lock_and_door(self):
        """Live 2026-10-29: "are all the doors locked" found ONE entity (the Kia's Door Lock, by name
        coincidence) and voice said Yes while a house lock was offline and both cars were unlocked.
        A category word returns every such entity in the house and a tally the tool computed."""
        res = self.run_tool(action='find', query='are all the doors locked')
        self.assertEqual(res['status'], 'success', res)
        cats = {c['category']: c for c in res['categories']}
        self.assertEqual(set(cats), {'door', 'lock'})
        lock_ids = {r['entity_id'] for r in cats['lock']['entities']}
        self.assertEqual(lock_ids, {'lock.front_door', 'lock.pool_house', 'lock.pool_house_kitchen',
                                   'binary_sensor.ev9_locked', f'binary_sensor.{GLS_VIN.lower()}_locked'})
        tally = cats['lock']['tally']
        self.assertEqual(tally, {'locked': 2, 'unlocked': 2, 'unavailable': 1})
        msg = cats['lock']['message']
        self.assertIn('unlocked: Pool House Kitchen, Kia EV9 Locked (car)', msg)
        self.assertIn('unavailable: Pool House', msg)
        self.assertIn('locked: Front Door', msg)
        door_ids = {r['entity_id'] for r in cats['door']['entities']}
        self.assertIn('cover.main_garage', door_ids, 'a garage cover is a door')
        self.assertIn('binary_sensor.ev9_front_left_door', door_ids)
        self.assertNotIn('binary_sensor.front_door_motion', door_ids, 'a motion sensor named Front Door is not a door')
        self.assertEqual(cats['door']['tally'].get('closed'), len(door_ids))
        self.assertEqual(self.calls, [])

    def test_a_room_word_narrows_a_category_and_a_category_alone_is_the_whole_house(self):
        res = self.run_tool(action='find', query='office lights')
        self.assertEqual([r['entity_id'] for r in res['categories'][0]['entities']], ['light.office_lamp'])
        res = self.run_tool(action='find', query='the lights')
        ids = {r['entity_id'] for r in res['categories'][0]['entities']}
        self.assertEqual(ids, {'light.office_lamp', 'light.front_porch_column_1', 'light.hall', 'light.pool_house_deck'})
        self.assertEqual(res['categories'][0]['tally'], {'on': 1, 'off': 3})
        self.assertIn('off: Front Porch Column 1, Hall Light, Deck', res['categories'][0]['message'])
        res = self.run_tool(action='find', query='kitchen lights')
        self.assertEqual(res['categories'][0]['entities'], [], 'no light in a room that has none; never the whole house instead')
        self.assertIn('no lights', res['categories'][0]['message'])

    def test_battery_levels_tally_as_low_or_ok_never_as_numbers(self):
        for i, level in enumerate(('12', '85', 'unavailable')):
            self.states.append({'entity_id': f'sensor.b{i}_battery', 'state': level, 'last_changed': '2026-10-29T06:00:00+00:00',
                                'attributes': {'friendly_name': f'Thing {i} Battery', 'unit_of_measurement': '%',
                                               'device_class': 'battery'}})
        cat = self.run_tool(action='find', query='which batteries are low')['categories'][0]
        self.assertEqual(cat['tally'], {'low': 1, 'ok': 2, 'unavailable': 1}, 'the Powerwall at 40 % is a battery too')
        self.assertIn('low: Thing 0 Battery', cat['message'])
        self.assertEqual(next(r['state'] for r in cat['entities'] if r['entity_id'] == 'sensor.b0_battery'), '12')

    def test_read_of_a_category_question_answers_with_the_tally_and_never_one_entity(self):
        res = self.run_tool(action='read', query='all the doors locked', acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertNotIn('entity', res)
        self.assertEqual({c['category'] for c in res['categories']}, {'door', 'lock'})
        res = self.run_tool(action='find', query='front door')
        self.assertNotIn('categories', res, 'naming one thing is not a category question')
        self.assertEqual(res['candidates'][0]['entity_id'], 'lock.front_door')

    def test_the_tool_and_the_prompt_say_a_category_comes_with_a_tally(self):
        tool = next(t for t in agent_tools_v2.get_available_tools() if t['name'] == 'house')
        self.assertIn('tally', tool['description'])
        import inspect
        from services import agent_router
        self.assertIn('tally', inspect.getsource(agent_router))

    def test_the_tool_and_the_prompt_say_a_device_is_many_sensors(self):
        tool = next(t for t in agent_tools_v2.get_available_tools() if t['name'] == 'house')
        self.assertIn('devices', tool['description'])
        self.assertIn('device_class', tool['description'])
        import inspect
        from services import agent_router
        self.assertIn('device_class', inspect.getsource(agent_router),
                      'the system prompt never tells the model to pick the sensor that fits the question')

    # --- read ---------------------------------------------------------------
    def test_read_gives_brightness_as_percent_and_never_a_token(self):
        res = self.run_tool(action='read', entity_id='light.office_lamp')
        self.assertEqual(res['status'], 'success')
        ent = res['entity']
        self.assertEqual(ent['state'], 'on')
        self.assertEqual(ent['ha_area'], 'Office')
        self.assertNotIn('area', ent)
        self.assertEqual(ent['brightness_pct'], 50)
        self.assertNotIn('access_token', ent['attributes'])
        self.assertNotIn(LAMP_TOKEN, repr(res))
        self.assertTrue(ent['exposed'])
        tv = self.run_tool(action='read', entity_id='media_player.office_tv_2')['entity']
        self.assertNotIn('entity_picture', tv['attributes'])
        self.assertNotIn('tv-token', repr(tv))

    def test_read_of_an_unexposed_entity_is_still_a_read(self):
        res = self.run_tool(action='read', entity_id='light.hall', acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success')
        self.assertFalse(res['entity']['exposed'])

    def test_an_ambiguous_query_returns_candidates_and_touches_nothing(self):
        res = self.run_tool(action='act', query='office', service='turn_off',
                            acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(res['status'], 'ambiguous')
        self.assertGreater(len(res['candidates']), 1)
        self.assertEqual(self.calls, [])

    # --- history ------------------------------------------------------------
    def test_history_is_thinned_and_counts_changes(self):
        self.history_rows = [(f'2026-10-27T00:{i % 60:02d}:00+00:00', 'on' if i % 2 else 'off') for i in range(500)]
        res = self.run_tool(action='history', entity_id='light.office_lamp', hours=24)
        self.assertEqual(res['status'], 'success')
        self.assertLessEqual(len(res['points']), 50)
        self.assertEqual(res['changes'], 499)
        self.assertEqual(res['points'][0]['state'], 'off')
        self.assertEqual(res['points'][-1]['state'], 'on')

    # --- act ----------------------------------------------------------------
    def test_a_kid_can_turn_off_an_exposed_lamp_and_hears_the_state_after(self):
        res = self.run_tool(action='act', entity_id='light.office_lamp', service='turn_off',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(self.calls, [('light', 'turn_off', {'entity_id': 'light.office_lamp'})])
        self.assertEqual(res['state_after'], 'off')

    def test_what_a_thing_is_counts_as_one_of_its_names(self):
        """Device 2026-10-29: "heat the pool to 83 degrees" answered that no pool heater could be found;
        the entity was water_heater.pool, named "Pool". Renaming it to "Pool Heater" by hand made it
        work. The HA domain says what a thing is: a water_heater is a heater, a climate a thermostat,
        a light a light, a temperature sensor a temperature. Those words are the thing's names too."""
        res = self.run_tool(action='find', query='pool heater')
        self.assertEqual(res['candidates'][0]['entity_id'], 'water_heater.pool', res['candidates'][:3])
        res = self.run_tool(action='read', query='the pool heater')
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['entity']['entity_id'], 'water_heater.pool')
        res = self.run_tool(action='act', query='pool heater', service='set_temperature', data={'temperature': 83},
                            acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(self.calls[-1], ('water_heater', 'set_temperature', {'temperature': 83, 'entity_id': 'water_heater.pool'}))
        self.assertEqual(self.run_tool(action='find', query='office light')['candidates'][0]['entity_id'], 'light.office_lamp')
        self.assertEqual(self.run_tool(action='find', query='garage temperature')['candidates'][0]['entity_id'], 'sensor.garage_temp')
        self.assertEqual(self.run_tool(action='find', query='office blind')['candidates'][0]['entity_id'], 'cover.office_blind')
        self.assertEqual(self.run_tool(action='read', query='pool')['entity']['entity_id'], 'water_heater.pool',
                         'the pool heater is still found by its own name; the domain word is extra, never instead')

    def test_brightness_rides_the_call_as_given(self):
        res = self.run_tool(action='act', query='office lamp', service='light.turn_on', data={'brightness_pct': 20},
                            acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(self.calls[0], ('light', 'turn_on', {'entity_id': 'light.office_lamp', 'brightness_pct': 20}))
        self.assertEqual(res['brightness_pct'], 20)

    def test_entity_id_in_data_never_overrides_the_resolved_entity(self):
        self.run_tool(action='act', entity_id='light.office_lamp', service='turn_off',
                      data={'entity_id': 'lock.front_door'}, acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(self.calls, [('light', 'turn_off', {'entity_id': 'light.office_lamp'})])

    def test_an_unexposed_light_is_refused_until_the_household_allows_it(self):
        res = self.run_tool(action='act', entity_id='light.hall', service='turn_on',
                            acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(res['status'], 'refused')
        self.assertIn('not exposed', res['message'])
        self.assertIn('Config', res['message'])
        self.assertEqual(self.calls, [])
        self.settings['house_control_unexposed'] = True
        res = self.run_tool(action='act', entity_id='light.hall', service='turn_on',
                            acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['state_after'], 'on')

    def test_a_lock_needs_a_verified_parent_voice(self):
        named = voice('named', {'id': 'm_lorena', 'role': 'parent'})
        named.paired, named.recognized_this_turn, named.member_id = True, True, 'm_lorena'
        res = self.run_tool(action='act', entity_id='lock.front_door', service='unlock',
                            voice_context=named, source='voice')
        self.assertEqual(res['status'], 'refused')
        self.assertEqual(res['needs'], 'pin')
        self.assertEqual(res['message'], 'Say your PIN first, then ask again.')
        self.assertEqual(self.calls, [])
        res = self.run_tool(action='act', entity_id='lock.front_door', service='unlock',
                            voice_context=voice('verified', {'id': 'm_lorena', 'role': 'parent'}), source='voice')
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['state_after'], 'unlocked')

    def test_a_verified_kid_voice_still_cannot_unlock(self):
        res = self.run_tool(action='act', entity_id='lock.front_door', service='unlock',
                            voice_context=voice('verified', {'id': 'm_lily', 'role': 'child'}), source='voice')
        self.assertEqual(res['status'], 'refused')
        self.assertEqual(self.calls, [])

    def test_a_garage_door_needs_a_parent_but_a_blind_does_not(self):
        res = self.run_tool(action='act', entity_id='cover.main_garage', service='open_cover',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'refused')
        self.assertEqual(self.calls, [])
        res = self.run_tool(action='act', entity_id='cover.office_blind', service='open_cover',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        res = self.run_tool(action='act', entity_id='cover.main_garage', service='open_cover',
                            acting_member={'id': 'm_lorena', 'role': 'parent'}, proven=True)
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['state_after'], 'open')

    def test_the_admin_chat_counts_as_a_trusted_hand(self):
        res = self.run_tool(action='act', entity_id='lock.front_door', service='lock', source='admin')
        self.assertEqual(res['status'], 'success', res)

    def test_nobody_in_particular_is_not_a_trusted_hand(self):
        res = self.run_tool(action='act', entity_id='lock.front_door', service='lock')
        self.assertEqual(res['status'], 'refused')
        self.assertEqual(self.calls, [])

    def test_the_wall_panel_obeys_the_grid_defaults(self):
        from services import access
        res = self.run_tool(action='act', entity_id='light.office_lamp', service='turn_off',
                            acting_member=access.HOUSE, source='panel')
        self.assertEqual(res['status'], 'success', res)
        res = self.run_tool(action='act', entity_id='lock.front_door', service='unlock',
                            acting_member=access.HOUSE, source='panel')
        self.assertEqual(res['status'], 'refused')
        self.assertIsNone(res['needs'], 'the default panel Locks cell is No')
        self.assertEqual(self.calls, [('light', 'turn_off', {'entity_id': 'light.office_lamp'})])
        res = self.run_tool(action='act', entity_id='cover.main_garage', service='open_cover',
                            acting_member=access.HOUSE_PARENT, source='panel')
        self.assertEqual(res['status'], 'refused')
        self.assertIsNone(res['needs'], 'the default panel Garage cell is No')
        self.settings['panel_allow_unsafe_controls'] = True
        for eid, service in (('lock.front_door', 'unlock'), ('cover.main_garage', 'open_cover')):
            res = self.run_tool(action='act', entity_id=eid, service=service,
                                acting_member=access.HOUSE, source='panel', device_id='house-test-panel')
            self.assertEqual(res['status'], 'refused')
            self.assertEqual(res['needs'], 'identify')
            self.assertEqual(res['control_held']['message'], "Who's asking?")
        self.assertEqual(self.calls, [('light', 'turn_off', {'entity_id': 'light.office_lamp'})])

    def test_an_unknown_voice_may_still_switch_a_light(self):
        res = self.run_tool(action='act', entity_id='light.office_lamp', service='turn_off',
                            voice_context=voice('unknown'), source='voice')
        self.assertEqual(res['status'], 'success', res)

    def test_a_service_the_entity_does_not_have_is_an_error_and_calls_nothing(self):
        res = self.run_tool(action='act', entity_id='light.office_lamp', service='unlock',
                            acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(res['status'], 'error')
        self.assertEqual(self.calls, [])
        res = self.run_tool(action='act', entity_id='light.office_lamp', service='lock.turn_off',
                            acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(res['status'], 'error', 'a service from another domain was accepted')
        self.assertEqual(self.calls, [])

    # --- locate -------------------------------------------------------------
    def test_locate_a_car_answers_its_zone_and_address_never_its_ha_room(self):
        """Device run 2026-10-27: "where is the Kia EV9" came back "in the Garage",
        the HA area of forty EV9 entities, while the tracker said home and the
        geocoded sensor named the street."""
        res = self.run_tool(action='locate', query='Kia EV9')
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['entity_id'], 'device_tracker.ev9_location')
        self.assertEqual(res['zone'], 'home')
        self.assertEqual(res['address'], EV9_ADDRESS)
        self.assertEqual((res['latitude'], res['longitude']), (35.780736, -78.915669))
        self.assertEqual(res['last_updated'], '2026-10-27T14:13:16+00:00')
        self.assertNotIn('Garage', res['message'])
        self.assertIn('home', res['message'].lower())
        self.assertIn('Maple Lane', res['message'])
        self.assertEqual(self.geocoded, [], 'a geocoded sensor on the same device beats a lookup')

    def test_locate_away_without_a_geocoded_sensor_reverse_geocodes(self):
        res = self.run_tool(action='locate', query='van')
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['zone'], 'not_home')
        self.assertEqual(res['address'], 'Target, 12 Elm St, Cary')
        self.assertEqual(self.geocoded, [(35.79, -78.78)])
        self.assertIn('Target', res['message'])

    def test_locate_never_answers_from_a_non_tracker(self):
        res = self.run_tool(action='locate', query='office lamp')
        self.assertEqual(res['status'], 'error')
        self.assertIn('location', res['message'].lower())
        self.assertEqual(self.geocoded, [])

    def test_locate_by_entity_id_works_too(self):
        res = self.run_tool(action='locate', entity_id='device_tracker.van')
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['zone'], 'not_home')

    def test_the_tool_tells_the_model_the_room_is_not_a_location(self):
        tool = next(t for t in agent_tools_v2.get_available_tools() if t['name'] == 'house')
        self.assertIn('locate', tool['parameters']['properties']['action']['enum'])
        self.assertIn('ha_area', tool['description'])
        self.assertIn('locate', tool['description'])

    # --- locate people ------------------------------------------------------
    def test_a_first_name_finds_the_ha_person_and_answers_from_their_phone(self):
        """Device run 2026-10-27: "where is Lorena" said there was no location
        tracker, while person.lorena_wilson sat there with her phone attached."""
        res = self.run_tool(action='locate', query='Lorena', acting_member={'id': 'p9', 'role': 'parent'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['entity_id'], 'person.lorena_wilson')
        self.assertEqual(res['zone'], 'home')
        self.assertEqual(res['source'], "Lorena's Phone")
        self.assertIn('home', res['message'].lower())
        self.assertEqual(self.geocoded, [], 'nobody needs a street address for home')

    def test_a_spoken_alias_resolves_through_the_family_member(self):
        res = self.run_tool(action='locate', query='mom', acting_member={'id': 'k1', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['entity_id'], 'person.lorena_wilson')

    def test_a_person_beats_their_own_phones_and_away_gets_an_address(self):
        res = self.run_tool(action='locate', query='Jeff', acting_member={'id': 'p9', 'role': 'parent'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['entity_id'], 'person.jeff_wilson_2', 'the person entity, not one of the two phones')
        self.assertEqual(res['zone'], 'not_home')
        self.assertEqual(res['address'], 'Target, 12 Elm St, Cary')
        self.assertEqual(self.geocoded, [(35.81, -78.81)])
        self.assertIn('Jeff Wilson', res['message'])

    def test_naming_the_phone_itself_still_finds_the_phone(self):
        res = self.run_tool(action='locate', query="Jeff's phone", acting_member={'id': 'p9', 'role': 'parent'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['entity_id'], 'device_tracker.jeff_phone')

    def test_a_person_with_no_tracker_says_exactly_that_and_never_answers_with_the_bus(self):
        res = self.run_tool(action='locate', query='Lily', acting_member={'id': 'p9', 'role': 'parent'})
        self.assertEqual(res['status'], 'error')
        self.assertIn('person.lily', res['message'])
        self.assertIn('no device tracker', res['message'].lower())
        self.assertNotIn('bus', res['message'].lower())
        self.assertEqual(self.geocoded, [])

    def test_a_family_member_unknown_to_ha_is_told_apart_from_an_unknown_name(self):
        res = self.run_tool(action='locate', query='James', acting_member={'id': 'p9', 'role': 'parent'})
        self.assertEqual(res['status'], 'error')
        self.assertIn('James', res['message'])
        self.assertIn('person', res['message'].lower(), 'the fix is to link a person entity to James in Chauffeur or HA')
        self.assertNotIn('bus', res['message'].lower())

    def test_a_child_who_keeps_location_private_is_hidden_from_everyone_but_a_parent(self):
        self.states.append({'entity_id': 'device_tracker.lily_phone', 'state': 'not_home',
                            'last_changed': '2026-10-27T15:00:00+00:00',
                            'attributes': {'friendly_name': "Lily's Phone", 'source_type': 'gps',
                                           'latitude': 35.76, 'longitude': -78.96}})
        for st in self.states:
            if st['entity_id'] == 'person.lily':
                st['state'] = 'not_home'
                st['attributes'].update(device_trackers=['device_tracker.lily_phone'], source='device_tracker.lily_phone',
                                        latitude=35.76, longitude=-78.96)
        self.private_location.add('m_lily')
        from services import access
        for who, src in (({'id': 'k2', 'role': 'child'}, 'pwa'), (access.HOUSE, 'panel'), (None, 'voice')):
            res = self.run_tool(action='locate', query='Lily', acting_member=who, source=src,
                                voice_context=voice('unknown') if src == 'voice' else None)
            self.assertEqual(res['status'], 'refused', (who, src, res))
            self.assertIn('private', res['message'].lower())
            self.assertNotIn('35.76', repr(res))
        res = self.run_tool(action='locate', query='Lily', acting_member={'id': 'p9', 'role': 'parent'}, source='pwa')
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['zone'], 'not_home')
        self.assertEqual(self.geocoded, [(35.76, -78.96)])
        # Her phone is her whereabouts too: asking for the device is asking for her.
        self.geocoded.clear()
        res = self.run_tool(action='locate', query="Lily's phone", acting_member={'id': 'k2', 'role': 'child'}, source='pwa')
        self.assertEqual(res['status'], 'refused', res)
        self.assertNotIn('35.76', repr(res))
        res = self.run_tool(action='locate', entity_id='device_tracker.lily_phone', acting_member=None, source='panel')
        self.assertEqual(res['status'], 'refused', res)
        res = self.run_tool(action='locate', query="Lily's phone", acting_member={'id': 'p9', 'role': 'parent'}, source='pwa')
        self.assertEqual(res['status'], 'success', res)

    # --- app ----------------------------------------------------------------
    def test_find_lists_the_apps_a_tv_can_open(self):
        rows = {c['entity_id']: c for c in self.run_tool(action='find', query='office tv')['candidates']}
        self.assertEqual(rows['remote.office_tv']['apps'], list(TV_APPS))
        self.assertNotIn('apps', rows['media_player.office_tv_2'])
        lamp = self.run_tool(action='find', query='office lamp')['candidates'][0]
        self.assertNotIn('apps', lamp)

    def test_a_spoken_app_name_becomes_the_package_id_on_the_remote(self):
        res = self.run_tool(action='app', query='office tv', app='netflix', acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        # DEVICE-FOUND 2026-10-28: a package id launches nothing on a Google TV; the link does.
        self.assertEqual(self.calls, [('remote', 'turn_on', {'entity_id': 'remote.office_tv',
                                                             'activity': 'https://www.netflix.com/browse'})])
        self.assertEqual(res['entity_id'], 'remote.office_tv')
        self.assertEqual(res['app'], 'Netflix')
        self.assertEqual(res['app_id'], 'com.netflix.ninja')
        self.assertEqual(res['sent'], 'https://www.netflix.com/browse')
        self.assertTrue(res['landed'])
        self.assertIn('Netflix', res['message'])
        self.assertIn('Office TV', res['message'])

    def test_the_ways_people_say_an_app_all_land_on_the_right_package(self):
        for spoken, package, link in (
                ('Disney Plus', 'com.disney.disneyplus', 'https://www.disneyplus.com'),
                ('prime', 'com.amazon.amazonvideo.livingroom', 'https://app.primevideo.com'),
                ('HBO Max', 'com.wbd.stream', 'https://play.max.com'),
                ('you tube', 'com.google.android.youtube.tv', 'https://www.youtube.com'),
                ('paramount', 'com.cbs.ott', 'pplus://www.paramountplus.com/'),
                ('YouTube TV', 'com.google.android.youtube.tvunplugged', 'https://tv.youtube.com'),
                ('the Hulu app', 'com.hulu.livingroomplus', 'hulu://video/'),
                ('plex', 'com.plexapp.android', 'plex://'),
                ('kodi', 'org.xbmc.kodi', 'org.xbmc.kodi')):          # no link known: the package goes
            self.calls.clear()
            res = self.run_tool(action='app', entity_id='remote.office_tv', app=spoken,
                                acting_member={'id': 'm_lily', 'role': 'child'})
            self.assertEqual(res['status'], 'success', (spoken, res))
            self.assertEqual(self.calls[0][2]['activity'], link, spoken)
            self.assertEqual(res['app_id'], package, spoken)

    def test_a_package_id_or_a_link_is_sent_as_given(self):
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='tv.twitch.android.app',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(self.calls[0][2]['activity'], 'tv.twitch.android.app')
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='https://www.netflix.com/title/80057281',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(self.calls[1][2]['activity'], 'https://www.netflix.com/title/80057281')

    def test_a_launch_that_lands_in_the_browser_says_the_app_may_be_missing(self):
        """Live 2026-10-28: Hulu's link opened the TV's browser; HA said success all the same.
        2026-10-29: every link is tried before the browser is the answer, and the answer no
        longer claims the app is missing as the only reading (Paramount+ WAS installed)."""
        self.tv_opens_browser = True
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='hulu',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertFalse(res['landed'])
        self.assertEqual([c[2]['activity'] for c in self.calls], ['hulu://video/', 'https://www.hulu.com/'])
        self.assertEqual(res['tried'], ['hulu://video/', 'https://www.hulu.com/'])
        self.assertIn('browser', res['message'])
        self.assertIn('not be installed', res['message'])
        self.assertIn('link', res['message'])

    def test_an_app_goes_by_the_scheme_only_it_can_claim_before_its_web_link(self):
        """Device 2026-10-29 (Office TV, TCL Google TV): Paramount+ was installed and
        https://www.paramountplus.com opened the browser every time, because the TV app never
        verified that domain; pplus://www.paramountplus.com/ (its own scheme, from the manifest
        over ADB) launched it through HA's remote. The same held for Hulu (hulu://video/),
        Spotify (spotify://), Pluto (plutotv://pluto.tv), ESPN (sportscenter://x-callback-url),
        Sling (slingtv://sling.com) and DIRECTV (dtvnow://deeplink.directvnow.com). A scheme
        goes first because only the app can answer it; the browser can never take it."""
        self.tv_claims = {'pplus://www.paramountplus.com/'}   # the https link would open the browser
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='paramount plus',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertTrue(res['landed'], res)
        self.assertEqual(res['sent'], 'pplus://www.paramountplus.com/')
        self.assertEqual(res['tried'], ['pplus://www.paramountplus.com/'])
        self.assertEqual(len(self.calls), 1, 'a launch that landed is never followed by another link')
        self.assertIn('is on Paramount+', res['message'])
        for spoken, scheme in (('spotify', 'spotify://'), ('pluto', 'plutotv://pluto.tv'),
                               ('espn', 'sportscenter://x-callback-url'), ('sling', 'slingtv://sling.com'),
                               ('directv', 'dtvnow://deeplink.directvnow.com'), ('peacock', 'https://www.peacocktv.com/deeplink')):
            self.calls.clear()
            self.tv_claims = None
            res = self.run_tool(action='app', entity_id='remote.office_tv', app=spoken,
                                acting_member={'id': 'm_lily', 'role': 'child'})
            self.assertEqual(self.calls[0][2]['activity'], scheme, spoken)

    def test_a_scheme_nobody_claims_falls_through_to_the_web_link(self):
        """A TV whose Hulu build claims only the web link: the scheme changes nothing, the
        https link (WITH the trailing slash Hulu's filter demands) lands, and the answer is the
        landing, not the silence."""
        self.tv_claims = {'https://www.hulu.com/'}
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='hulu',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertTrue(res['landed'], res)
        self.assertEqual([c[2]['activity'] for c in self.calls], ['hulu://video/', 'https://www.hulu.com/'])
        self.assertEqual(res['sent'], 'https://www.hulu.com/')
        self.assertIn('is on Hulu', res['message'])

    def test_web_links_carry_the_path_the_app_filter_demands(self):
        """From the manifests over ADB 2026-10-29: Hulu and Spotify verify their domains but
        claim only path '/', so a bare 'https://www.hulu.com' misses and the browser opens;
        Peacock claims only /deeplink; Pluto claims /browse and friends but not '/'."""
        links = {name: links for name, package, aliases, links in house.KNOWN_APPS}
        self.assertIn('https://www.hulu.com/', links['Hulu'])
        self.assertIn('https://open.spotify.com/', links['Spotify'])
        self.assertEqual(links['Peacock'], ('https://www.peacocktv.com/deeplink',))
        self.assertIn('https://pluto.tv/browse', links['Pluto TV'])
        self.assertIn('https://www.paramountplus.com/', links['Paramount+'])
        for name, package, aliases, app_links in house.KNOWN_APPS:
            self.assertIsInstance(app_links, tuple, name)
        # verified-domain apps keep the exact web link the user watched work, first
        self.assertEqual(links['Netflix'][0], 'https://www.netflix.com/browse')
        self.assertEqual(links['Disney+'][0], 'https://www.disneyplus.com')
        self.assertEqual(links['YouTube'][0], 'https://www.youtube.com')

    def test_an_app_only_ha_knows_is_sent_under_the_name_ha_lists(self):
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='frndly',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(self.calls[0][2]['activity'], 'Frndly TV')
        self.assertEqual(res['app'], 'Frndly TV')

    def test_an_unknown_app_is_an_error_that_names_what_the_tv_has_and_touches_nothing(self):
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='nintendo',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'error')
        self.assertIn('nintendo', res['message'])
        self.assertIn('Netflix', res['message'])
        self.assertEqual(self.calls, [])
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='', acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'error')
        self.assertEqual(self.calls, [])

    def test_the_media_player_twin_or_the_room_finds_the_remote(self):
        res = self.run_tool(action='app', entity_id='media_player.office_tv_2', app='netflix',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['entity_id'], 'remote.office_tv')
        self.calls.clear()
        res = self.run_tool(action='app', query='office', app='youtube', acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(self.calls[0][2]['entity_id'], 'remote.office_tv')

    def test_part_of_a_tvs_name_is_enough_when_it_fits_one_tv(self):
        """Live 2026-10-28: 'pool house' found no TV while the Pool House Lounge TV sat there."""
        res = self.run_tool(action='app', query='living', app='netflix', acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(res['status'], 'refused', res)   # unexposed, but it was FOUND
        self.assertIn('Living Room TV', res['message'])
        self.assertEqual(self.calls, [])

    def test_a_tv_without_an_app_list_is_never_an_app_target(self):
        res = self.run_tool(action='app', query='living room apple tv', app='netflix',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'error', res)
        self.assertIn('Android TV', res['message'])
        self.assertEqual(self.calls, [])
        res = self.run_tool(action='app', query='office lamp', app='netflix', acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'error', res)
        self.assertEqual(self.calls, [])

    def test_a_tv_counts_as_exposed_when_either_twin_is(self):
        # remote.office_tv is not exposed; its media_player twin is. The TV is one thing.
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='netflix',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.calls.clear()
        res = self.run_tool(action='app', query='living room tv', app='netflix',
                            acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(res['status'], 'refused', res)
        self.assertIn('not exposed', res['message'])
        self.assertEqual(self.calls, [])
        self.settings['house_control_unexposed'] = True
        res = self.run_tool(action='app', query='living room tv', app='netflix',
                            acting_member={'id': 'm_lorena', 'role': 'parent'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(self.calls[0][2]['entity_id'], 'remote.living_room_tv')

    def test_an_offline_android_tv_is_offline_not_a_non_tv(self):
        """Live 2026-10-28: the Sunroom TV was unavailable, carried no app list, and was called
        'not an Android TV' while it sat in the Android TV Remote integration."""
        res = self.run_tool(action='app', query='sunroom tv', app='netflix', acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'error', res)
        self.assertIn('offline', res['message'])
        self.assertNotIn('not an Android TV', res['message'])
        self.assertEqual(self.calls, [])

    def test_a_tv_already_on_the_app_never_counts_as_a_landing(self):
        """Live 2026-10-28: 'open DIRECTV' on a TV already on DIRECTV read as landed although
        the launch itself had changed nothing."""
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='directv',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['app_id'], 'com.att.tv')
        self.assertFalse(res['landed'])
        self.assertTrue(res['already'])
        self.assertIn('already', res['message'])

    def test_reading_a_tv_stitches_its_faces_into_what_is_on(self):
        """Device 2026-10-28: the remote knows the app, the Cast entity in the same room knows the
        title; a read of either TV face answers with both."""
        for s in self.states:
            if s['entity_id'] == 'remote.office_tv':
                s['attributes']['current_activity'] = 'YouTube'
            if s['entity_id'] == 'media_player.office_tv_2':
                s['attributes'].update(app_id='com.google.android.youtube.tv', app_name='YouTube')
        for eid in ('remote.office_tv', 'media_player.office_tv_2'):
            res = self.run_tool(action='read', entity_id=eid)
            self.assertEqual(res['status'], 'success', res)
            tv = res['entity']['tv']
            self.assertEqual(tv['app'], 'YouTube')
            self.assertEqual(tv['title'], 'Peppa Pig Tales')
            self.assertEqual(tv['state'], 'playing')
            self.assertIn('YouTube', tv['message'])
            self.assertIn('Peppa Pig', tv['message'])
        lamp = self.run_tool(action='read', entity_id='light.office_lamp')['entity']
        self.assertNotIn('tv', lamp)

    def test_the_answer_is_honest_when_the_tv_does_not_report_the_app(self):
        self.tv_ignores_launches = True
        res = self.run_tool(action='app', entity_id='remote.office_tv', app='netflix',
                            acting_member={'id': 'm_lily', 'role': 'child'})
        self.assertEqual(res['status'], 'success', res)
        self.assertFalse(res['landed'])
        self.assertNotIn('is on Netflix', res['message'])
        self.assertIn('asked', res['message'].lower())

    def test_app_is_declared_and_reaches_the_tool_from_every_surface(self):
        tool = next(t for t in agent_tools_v2.get_available_tools() if t['name'] == 'house')
        self.assertIn('app', tool['parameters']['properties']['action']['enum'])
        self.assertIn('app', tool['parameters']['properties'])
        self.assertIn('Netflix', tool['description'])
        res = agent_tools_v2.execute_tool('house', {'action': 'app', 'query': 'office tv', 'app': 'netflix',
                                                    'acting_member': {'id': 'x', 'role': 'kid'}})
        self.assertEqual(res['status'], 'success', res)
        from services import voice_tools
        recorded = []
        self.orig[(voice_tools, 'record_action')] = voice_tools.record_action
        voice_tools.record_action = lambda ctx, name, principal=None, details=None, provenance=None: recorded.append(name)
        ctx = voice('unknown')
        ctx.ha_instance_id, ctx.service_revision = '', ''
        ctx.provenance = lambda: {}
        res = voice_tools.dispatch('house', {'action': 'app', 'query': 'office tv', 'app': 'disney plus'}, ctx)
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(recorded, ['house'])
        self.assertEqual(self.calls[-1][2]['activity'], 'https://www.disneyplus.com')
        self.assertEqual(res['app_id'], 'com.disney.disneyplus')
        import inspect
        from services import agent_router
        src = inspect.getsource(agent_router)
        branch = src[src.index("elif func_name == 'house':"):]
        self.assertIn("'app'", branch[:1400], 'the chat router drops the app argument before it reaches the tool')
        self.assertIn("action='app'", src, 'the system prompt never tells the model how to open an app')

    # --- degradation --------------------------------------------------------
    def test_no_home_assistant_means_a_plain_error_for_every_action(self):
        setattr(ha_api, 'mode', lambda: 'unconfigured')
        for action in ('find', 'read', 'history', 'act', 'locate', 'app'):
            res = self.run_tool(action=action, query='office lamp', entity_id='light.office_lamp', service='turn_off',
                                app='netflix', acting_member={'id': 'm_lorena', 'role': 'parent'})
            self.assertEqual(res['status'], 'error', action)
            self.assertIn('not connected', res['message'])
        self.assertEqual(self.calls, [])

    def test_an_unknown_action_is_an_error(self):
        self.assertEqual(self.run_tool(action='dance', query='x')['status'], 'error')

    # --- wiring -------------------------------------------------------------
    def test_the_tool_is_declared_once_and_runs_through_execute_tool(self):
        names = [t['name'] for t in agent_tools_v2.get_available_tools()]
        self.assertEqual(names.count('house'), 1)
        res = agent_tools_v2.execute_tool('house', {'action': 'read', 'entity_id': 'light.office_lamp',
                                                    'acting_member': {'id': 'x', 'role': 'parent'}})
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(res['entity']['brightness_pct'], 50)

    def test_voice_dispatch_reaches_the_tool_and_records_the_act(self):
        from services import voice_tools
        self.assertIn('house', voice_tools.TOOLS)
        recorded = []
        self.orig[(voice_tools, 'record_action')] = voice_tools.record_action
        voice_tools.record_action = lambda ctx, name, principal=None, details=None, provenance=None: recorded.append(name)
        ctx = voice('unknown')
        ctx.ha_instance_id, ctx.service_revision = '', ''
        ctx.provenance = lambda: {}
        res = voice_tools.dispatch('house', {'action': 'act', 'entity_id': 'light.office_lamp', 'service': 'turn_off'}, ctx)
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(recorded, ['house'])
        res = voice_tools.dispatch('house', {'action': 'read', 'entity_id': 'light.office_lamp'}, ctx)
        self.assertEqual(res['status'], 'success', res)


if __name__ == '__main__':
    unittest.main()
