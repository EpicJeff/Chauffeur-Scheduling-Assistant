"""Invented demo household and shared synthetic gutter geometry. No import-time I/O."""
import copy
import datetime as dt
from datetime import timedelta
import json
import math
import struct
from zoneinfo import ZoneInfo

from tools.demo_isolation import DEMO_TIMEZONE, fresh_data_folder

NAMES = ('Avery', 'Jordan', 'Pip', 'Milo')


def button_effects_sample():
    """Invented button wording for the narrow-phone review shot."""
    from services import action_effects
    targets = {'person': 'Dana', 'thing': 'Thursday Soccer practice and pickup',
               'request': 'take Thursday Soccer practice and pickup'}
    options = []
    for verb, kind in [('assign', 'assign'), ('ask', 'ask_pick'), ('message', 'message'),
                       ('plan', 'plan'), ('discuss', 'discuss')]:
        words = action_effects.describe(kind, targets)
        options.append({'id': verb, 'verb': verb, 'label': words['label'],
                        'effect': words['effect'], 'payload': {}})
    return {'kind': 'insight', 'id': 'demo-button-effects', 'title': 'Thursday needs a driver',
            'suggestion': 'Dana may be able to cover the pickup.', 'state': 'active',
            'status_note': 'Choose whether to assign, ask, or talk it over.',
            'options': options, 'next_step': options[0]}


def double_booked_schedule(schedule):
    """Opt-in question fixture; the existing demo schedule stays unchanged."""
    result = copy.deepcopy(schedule)
    first = result['events'][0]
    second = dict(first, id='demo-double-booked', source_event_ids=['demo::demo-double-booked'],
                  title='Cloud orchestra',
                  location='Imaginary music loft')
    result['events'].append(second)
    options = [dict(event_id=e['id'], title=e['title'], start=e['start'],
                    end=e['end'], location=e['location'],
                    conflicts_with=[other['id']])
               for e, other in ((first, second), (second, first))]
    result['double_bookings'] = [dict(key='demo-double-booked', person_id='p2',
        person_name='Pip', date=first['start'][:10], state='open', options=options,
        picked=None, not_going=[], assumed=[second['id']])]
    result['true_unassigned'] = [*result.get('true_unassigned', []), second['id']]
    result['unassigned'] = [*result.get('unassigned', []), second['id']]
    return result


PANEL_NAME = 'Moonkite demo panel'
DEMO_LAMP_ENTITY = 'light.demo_floor_lamp'
DEMO_MOWER_ENTITY = 'lawn_mower.demo_clover'
DEMO_CAMERA_ENTITY = 'camera.demo_porch'
DEMO_SPEAKER_ENTITY = 'media_player.demo_lounge'
DEMO_FIRE_ENTITIES = ('switch.demo_fire_pit', 'switch.demo_fire_table',
                      'switch.demo_fire_line', 'switch.demo_fire_trough')
DEMO_LAMP_FIXTURE_ID = 'fixture:3c5a6c72-9b4a-4e2d-8f12-71c0a9d4e801'
DEMO_SCONCE_FIXTURE_ID = 'fixture:7a1e8f24-6c3b-4d19-9a04-28b5e1c3f902'
DEMO_AREA_FIXTURE_ID = 'fixture:9b4d2e18-5f7a-4c31-8e62-14a9d7b2c305'
DEMO_PAID_KEY = 'demo-paid-key-placeholder'
# Explicit reviewed vocabulary, independent of the data collector below.
INVENTED_TEXT = frozenset((
    'Kitchen oven models', 'Demo short oven combo', 'Demo tall oven combo',
    'Kitchen appliance models', 'Demo panelled fridge', 'Demo narrow dishwasher', 'Demo beverage fridge',
    'Demo bathroom', 'Demo hex mosaic',
    'Demo Border Shrub', 'Demo Border Mix', 'Demo border',
    'Demo wood fire pit', 'Demo round gas table', 'Demo linear gas table', 'Demo fire trough', 'Demo firebox', 'Demo side firebox', 'Fire',
    'Front lawn', 'Back lawn',
    'Avery', 'Jordan', 'Pip', 'Milo', 'Avery demo calendar', 'Jordan demo calendar',
    'Pip demo calendar', 'Milo demo calendar', 'Demo home', 'Comet wagon', 'Cloudbug mini',
    'Moonkite team practice', 'Cloud orchestra', 'Paper comet workshop', 'Pretend Meadow',
    'Imaginary music loft', 'Make-believe craft studio', 'Moonbeam lantern', 'Starlight floor lamp',
    'Lounge speaker', 'Lounge speaker Crossfade', 'Lounge speaker Loudness', 'Demo Morning', 'The Invented Band',
    'Cloud room temperature', 'Cloud room', 'Demo ground', 'Demo cottage', 'Demo hip wing', 'Garden awning', 'Porch camera',
    'Demo mirror', 'Pane', 'Demo sofa', 'Demo fridge', 'Demo microwave', 'Kitchen models', 'Front door', 'Handle', 'Demo coffee table', 'Demo armchair', 'Demo floor lamp', 'Demo garden bench', 'Demo teak', 'Demo grill island RGB', 'Demo grill island RGBA', 'Stone', 'Cabinet', 'Counter', 'Demo garage sensor', 'Demo Weeping Maple',
    'Kitchen', 'Family room', 'Hall', 'Pebble vacuum', 'Cloud mop', 'Pebble vacuum dock', 'Cloud mop dock',
    'Seat', 'Frame', 'Cushion', 'Glass', 'Clover rover', 'Clover rover dock', 'Demo ceiling fan',
    'Demo lighting pack', 'Wall sconce', 'Table lamp', 'Side table', 'Planter',
    'Demo TV', 'Body', 'Screen', 'Demo wall sconce', 'Demo twin lamp', 'Brass', 'Shade', 'Mount', 'Bulb', 'Lower bulb', 'Upper bulb',
    'Ground', 'Living', 'Storage', 'Draft sitting room', 'Demo patio', 'Return moonkite books', 'Collect craft paper',
    'Pick up starfruit', 'Pretend market', 'Demo pantry', 'Oat clouds', 'Starfruit',
    'Rainbow pasta', 'Paper napkins', 'Water the moonflowers', 'Sort the craft shelf', 'Moonkite demo panel',
    # Presentation board demo seed (Task 7)
    'Demo concert outfit', 'Demo outfit ideas for an evening band concert', 'Pick one demo look', 'looks',
    'Dress or top', 'Skirt or layer', 'Tights', 'Heels', 'Dress', 'Dress options',
    'Look 1', 'Look 2', 'Look 3', 'Look 4', 'Look 5',
    'Velvet midi dress, knit cardigan, opaque tights, block heel',
    'Pleated blouse, satin A-line skirt, sheer tights, strap heel',
    'Wrap midi dress, cropped jacket, ribbed tights, low pump',
    'Black sheath dress, opaque tights, block heel',
    'Navy shift dress, opaque tights, block heel',
    'Demo Atelier', 'Demo Loom', 'Demo Hosiery', 'Demo Footwear', 'Demo Studio', 'Demo Emporium',
    'Velvet midi dress', 'Knit stage cardigan', 'Opaque black tights', 'Block heel pump',
    'Pleated black blouse', 'Satin A-line skirt', 'Sheer concert tights', 'Ankle strap heel',
    'Wrap concert dress', 'Cropped crepe jacket', 'Fleece-lined tights', 'Low pointed pump',
    'Black sheath dress', 'Navy shift dress',
    'MIDI DRESS', 'CARDIGAN', 'OPAQUE TIGHTS', 'BLOCK HEEL',
    'BLOUSE', 'A-LINE SKIRT', 'SHEER TIGHTS', 'STRAP HEEL',
    'WRAP DRESS', 'JACKET', 'WARM TIGHTS', 'LOW PUMP', 'SHEATH DRESS', 'SHIFT DRESS',
    'Length', 'Midi', 'Knee', 'Sleeve', 'Long', 'Pack', '2 pairs', 'Heel', '2 in', '1.5 in', 'Width', 'Regular',
    'Ships', "Couldn't open the page (that store blocks automated readers). Shown from search.",
    'Here are three concert outfit looks to compare.', 'I put together three concert outfit looks.',
    # Mixed-shapes & tray demo seed (Task 9)
    'Demo recital outfit', 'Demo dress and separates looks for a recital', 'Pick one recital look',
    'Top', 'Skirt', 'Shoes',
    'Dress look 1', 'Dress look 2', 'Separates look 1', 'Separates look 2',
    'Velvet midi dress, opaque tights, block heel',
    'Black sheath dress, sheer tights, low pump',
    'Pleated blouse, satin A-line skirt, opaque tights, strap heel',
    'Knit cardigan, pleated midi skirt, warm tights, block heel',
    'Pleated midi skirt', 'MIDI SKIRT',
    'I put together two dress looks and two separates looks.',
    # Invented grade standards demo
    'Water cycle', 'From the standards',
    'Explain how water changes between vapour, cloud droplets and rain.',
    'Describe the cloud kinds on a classroom weather chart.',
    # Study aids demo seed
    'Sky science', 'Clouds and rain', 'Clouds quiz', 'Rain quiz',
    'Cloud kinds', 'How rain forms', 'Puddles', 'Rainbow light',
    'Cumulus clouds are fluffy white puffs. Stratus clouds form low grey layers. Cirrus clouds are high wispy ice streaks. There are 3 main cloud kinds on our chart.',
    'Sun warmth evaporates water into vapour. Rising vapour cools and condenses into cloud droplets. Heavy droplets fall as rain. Water freezes at 0 C and boils at 100 C.',
    'Rain collects in puddles on flat ground. Some water soaks into soil as runoff slows. Warm sun dries a shallow puddle in 2 hours.',
    'Sunlight bends inside falling raindrops and splits into 7 rainbow colours. You see a rainbow when the sun is behind you and rain is ahead.',
    'Cumulus clouds look like fluffy white puffs.',
    'Stratus clouds spread in low grey layers.',
    'Cirrus clouds are high, wispy ice streaks.',
    'Warm sun turns water into invisible vapour.',
    'Cool air condenses vapour into cloud droplets.',
    'Heavy droplets join and fall as rain.',
    'Sunlight splits into 7 colours inside raindrops.',
    'Look away from the sun to spot a rainbow.',
    'Which cloud kind looks like fluffy white puffs?',
    'Stratus', 'Cumulus', 'Cirrus',
    'Cumulus clouds have puffy white tops on fair days.',
    'Which clouds spread in low grey layers across the sky?',
    'Stratus clouds hang low like a grey blanket.',
    'What high, wispy clouds are made of tiny ice crystals?',
    'cirrus clouds',
    'Cirrus clouds form high up where air is freezing.',
    'How many main cloud kinds are on our class chart?',
    '3', 'The chart lists cumulus, stratus, and cirrus.',
    'What turns liquid water into invisible vapour?',
    'Evaporation', 'evaporating',
    'Warmth from the sun lifts water as vapour.',
    'What happens when rising vapour cools into cloud droplets?',
    'Condensation', 'condensing',
    'Cooling vapour condenses onto tiny specks in the air.',
    'Why do cloud droplets finally fall as rain?',
    'They grow too heavy', 'They turn to dust', 'Wind stops blowing',
    'Joined droplets become too heavy to float in the cloud.',
    'At what temperature in C does water freeze?',
    '0 C', 'C', 'Liquid water freezes into ice at 0 C.',
    'At what temperature in C does water boil?',
    '100 C', 'Water boils into steam at 100 C.',
    'Where does rain go when it soaks into soft ground?',
    'Into soil', 'Back to clouds at once', 'Into solid rock',
    'Soil absorbs rainwater between tiny grains.',
    'What do we call rainwater flowing across flat ground?',
    'Runoff', 'surface runoff',
    'Runoff moves rain into puddles and streams.',
    'How many hours did the warm sun take to dry the test puddle?',
    '2 hr', 'hr', 'The shallow puddle dried in 2 hours of sun.',
    'How many colours appear in a rainbow band?',
    '7', 'Raindrops split sunlight into 7 rainbow colours.',
    'Where is the sun when you spot a rainbow ahead?',
    'Behind you', 'Straight above', 'Under the puddle',
    'Sunlight enters raindrops from behind you.',
    'What bends sunlight to make a rainbow?',
    'Raindrops', 'water drops',
    'Falling raindrops bend and split white sunlight.',
    # Argyle home built card demo seed
    'This week', 'Before the moonkite trip', 'Open lists', 'Drive hours',
    # Argyle home offer demo seed
    'Your day', 'Ask Jordan to cover it?', 'Ask Jordan to cover Moonkite team practice',
    'Directions to Pretend Meadow', 'Dinner tonight', 'Weekend ideas',
    # Something fun demo seed
    'Paper lantern craft', 'Fly kites at Pretend Meadow', 'Starlight botanical walk',
    'Moonbeam Conservatory', 'Demo Town Winter Lights',
    'Origami glider contest', 'Sketchbooks at Cloud Pond', 'Cloud Pond Overlook',
    'Moonkite meadow picnic',
    'Autumn kite festival', 'Finished the moonkite glider', 'Loved it', 'Fine', 'Not again',
    '10:30 AM to 11:15 AM', '10:30 AM to 11:30 AM', '5:30 PM to 7:30 PM', '1:00 PM to 2:30 PM'))


def visible_strings(value):
    """Collect authored human-facing labels, excluding ids, dates and enums."""
    result = set()
    if isinstance(value, dict):
        for key, child in value.items():
            if key in ('name', 'title', 'summary', 'location', 'home_location', 'label', 'friendly_name', 'panel_name'):
                if isinstance(child, str) and child:
                    result.add(child)
            result.update(visible_strings(child))
    elif isinstance(value, (list, tuple)):
        for child in value:
            result.update(visible_strings(child))
    return result


def demo_morning(instant=None):
    instant = instant or dt.datetime.now(ZoneInfo(DEMO_TIMEZONE))
    return instant.astimezone(ZoneInfo(DEMO_TIMEZONE)).replace(hour=8, minute=12, second=0, microsecond=0)


def household(today=None):
    """Pure data, relative to today. No credentials, addresses or security entities."""
    today = today or demo_morning().date()
    colors = ['#287a72', '#cf7c44', '#8b6ac8', '#397fb0']
    members = [dict(id=name.lower(), name=name, role='parent' if i < 2 else 'child',
                    color_code=colors[i], **({'driver_id': 'd' + str(i)} if i < 2 else
                    {'passenger_id': 'p' + str(i), 'stage_override': 'navigator'}))
               for i, name in enumerate(NAMES)]
    drivers = [dict(id='d' + str(i), name=NAMES[i], home_location='Demo home', color_code=colors[i])
               for i in range(2)]
    passengers = [dict(id='p' + str(i), name=NAMES[i], calendar_ids=['demo-' + str(i)])
                  for i in (2, 3)]
    cars = [dict(id='car' + str(i), name=name, seats=5, is_disabled=False)
            for i, name in enumerate(('Comet wagon', 'Cloudbug mini'))]
    calendars = {'demo-' + str(i): dict(summary=name + ' demo calendar', backgroundColor=colors[i])
                 for i, name in enumerate(NAMES)}
    events, assignments, car_assignments = [], {}, {}
    initial, final = {'d0': {}, 'd1': {}}, {'d0': {}, 'd1': {}}
    routes = {'d0': {}}
    for offset in range(7):
        if offset in (3, 4):
            continue  # A quiet run in the week card, between populated days.
        day = (today + timedelta(days=offset)).isoformat()
        for i, (title, place, hour) in enumerate([
                ('Moonkite team practice', 'Pretend Meadow', 9),
                ('Cloud orchestra', 'Imaginary music loft', 14),
                ('Paper comet workshop', 'Make-believe craft studio', 17)]):
            eid, did = f'demo-{offset}-{i}', 'd' + str(i % 2)
            events.append(dict(id=eid, title=title, start=f'{day}T{hour:02d}:00:00',
                               end=f'{day}T{hour + 1:02d}:00:00', location=place,
                               calendar_ids=['demo-' + str(2 + i % 2)], event_type='activity',
                               all_day=False, passengers=['p' + str(2 + i % 2)]))
            assignments[eid] = did
            car_assignments[eid] = 'car' + str(i % 2)
            initial[did][eid] = dict(travel_mins=12, buffer_before_mins=5,
                                    legs=[{'from':'home', 'to':'event', 'depart':f'{day}T{hour - 1:02d}:43:00', 'mins':12}])
            final[did][eid] = dict(travel_mins=12,
                                  legs=[{'from':'event', 'to':'home', 'depart':f'{day}T{hour + 1:02d}:05:00', 'mins':12}])
        # One home layover plus the evening return, using the scheduler's stamps.
        # Remove the equivalent final/initial edges so every trip appears once.
        routes['d0'][f'demo-{offset}-0'] = dict(to_event=f'demo-{offset}-2', travel_mins=24,
            home_waypoint=dict(to_home_mins=12, from_home_mins=12, layover_mins=391,
                               driver_home_location='Demo home'),
            legs=[{'from':'event', 'to':'home', 'depart':f'{day}T10:00:00', 'mins':12},
                  {'from':'home', 'to':'event', 'depart':f'{day}T16:43:00', 'mins':12}])
        del final['d0'][f'demo-{offset}-0']
        del initial['d0'][f'demo-{offset}-2']
    schedule = dict(events=events, assignments=assignments, car_assignments=car_assignments,
                    calendar_metadata=calendars, home_location='Demo home', drivers=drivers,
                    passengers=passengers, cars=cars, initial_edges=initial, final_edges=final,
                    route_edges=routes, unassigned=[], true_unassigned=[], conflicts=[],
                    scheduled_errands=[], completed_drives=[], in_progress_drives=[],
                    passenger_calendar_ids=['demo-2', 'demo-3'])
    devices = [
        dict(id='demo-lantern', name='Moonbeam lantern', area_id='demo-living',
             entities=[('light.demo_moonbeam', 'on', dict(brightness=190,
                       supported_color_modes=['brightness'], color_mode='brightness'))]),
        dict(id='demo-floor-lamp', name='Starlight floor lamp', area_id='demo-living',
             entities=[(DEMO_LAMP_ENTITY, 'on', dict(brightness=255, color_temp_kelvin=2700,
                       supported_color_modes=['color_temp'], color_mode='color_temp'))]),
        dict(id='demo-temperature', name='Cloud room temperature', area_id='demo-living',
             entities=[('sensor.demo_cloud_temperature', '21',
                        dict(unit_of_measurement='°C', device_class='temperature'))]),
    ]
    errands = [dict(id=f'demo-errand-{i}', title=title, duration_mins=10, location='Pretend market')
               for i, title in enumerate(('Return moonkite books', 'Collect craft paper', 'Pick up starfruit'))]
    shopping = dict(id='demo-shopping', name='Demo pantry', is_default=True)
    items = [dict(id=f'demo-item-{i}', list_id=shopping['id'], name=title)
             for i, title in enumerate(('Oat clouds', 'Starfruit', 'Rainbow pasta', 'Paper napkins'))]
    chores, routines = [], []
    for i, (title, member) in enumerate((('Water the moonflowers', 'pip'), ('Sort the craft shelf', 'milo'))):
        chores.append(dict(id=f'demo-chore-{i}', title=title, recurrence='daily',
                           state='claimed', claimed_by=member, points=10))
        routines.append(dict(id=f'demo-routine-{i}', member_id=member, title=title, time_of_day='18:00'))
    return dict(members=members, drivers=drivers, passengers=passengers, cars=cars,
                calendars=calendars, schedule=schedule, devices=devices, errands=errands,
                shopping=shopping, items=items, chores=chores, routines=routines,
                argyle_home_cards={
                    'argyle-home-day': {'card':'day', 'params':{'date':'today'}},
                    'argyle-home-family-day': {'card':'day', 'params':{'date':'today', 'scope':'family'}},
                    'argyle-home-week': {'card':'day', 'params':{'date':'today',
                        'through': (today + timedelta(days=6)).isoformat()}},
                    'argyle-home-family-week': {'card':'day', 'params':{'date':'today',
                        'through': (today + timedelta(days=6)).isoformat(), 'scope':'family'}},
                    'argyle-home-chores': {'card':'chores', 'params':{'segment':'available'}},
                    'argyle-home-drives': {'card':'plan_day', 'params':{'date':'today'}},
                    'argyle-home-dinner': {'card':'meal', 'params':{'date':'today'}},
                    'argyle-home-fun': {'card':'fun', 'params':{'batch':'demo-batch'}}},
                argyle_home_meal=dict(date=today.isoformat(), planned=True, hands_on_mins=20,
                    dishes=[dict(id='demo-dinner', role='entree', name='Rainbow pasta', image_url=None,
                                 hands_on_mins=20, sides=['Starfruit'], recipe_url=None)]),
                fun=dict(
                    ideas=[
                        dict(id='demo-fun-1', batch='demo-batch', title='Paper lantern craft', kind='home',
                             minutes=45, minutes_label='45 min',
                             why='Quiet table project with paper already in the cupboard.',
                             fits="You're all free from 10:30 AM.", place=None,
                             window=dict(date=today.isoformat(), start='10:30', end='11:15', label='10:30 AM to 11:15 AM'),
                             people=[dict(id='avery', name='Avery'), dict(id='pip', name='Pip'), dict(id='milo', name='Milo')],
                             source=None, check='', state='offered', mine=True, can_plan='add'),
                        dict(id='demo-fun-2', batch='demo-batch', title='Fly kites at Pretend Meadow', kind='nearby',
                             minutes=60, minutes_label='1 h',
                             why='Breezy open lawn with room to run.',
                             fits="Dry until 2:00 PM. You're all free from 10:30 AM.",
                             place=dict(name='Pretend Meadow', short_address='12 Cloudway, Demo Town',
                                        distance='1.4 mi', address='12 Cloudway, Demo Town'),
                             window=dict(date=today.isoformat(), start='10:30', end='11:30', label='10:30 AM to 11:30 AM'),
                             people=[dict(id='avery', name='Avery'), dict(id='pip', name='Pip'), dict(id='milo', name='Milo')],
                             source=None, check='Check opening hours before you go.', state='offered', mine=True, can_plan='add'),
                        dict(id='demo-fun-3', batch='demo-batch', title='Starlight botanical walk', kind='bigger',
                             minutes=120, minutes_label='2 h',
                             why='Evening lantern trail through the conservatory.',
                             fits="Dry until 8:00 PM. You're all free from 5:30 PM.",
                             place=dict(name='Moonbeam Conservatory', short_address='88 Fern Lane, Demo Town',
                                        distance='9.2 mi', address='88 Fern Lane, Demo Town'),
                             window=dict(date=today.isoformat(), start='17:30', end='19:30', label='5:30 PM to 7:30 PM'),
                             people=[dict(id='avery', name='Avery'), dict(id='jordan', name='Jordan'),
                                     dict(id='pip', name='Pip'), dict(id='milo', name='Milo')],
                             source=dict(title='Demo Town Winter Lights', url='https://example.invalid/demo-lights'),
                             check='', state='offered', mine=True, can_plan='add'),
                    ],
                    saved=[
                        dict(id='demo-fun-s1', batch=None, title='Origami glider contest', kind='home',
                             minutes=30, minutes_label='30 min', why='', fits='', place=None, window=None,
                             people=[dict(id='avery', name='Avery'), dict(id='pip', name='Pip')],
                             source=None, check='', state='saved', mine=True, can_plan='add'),
                        dict(id='demo-fun-s2', batch=None, title='Sketchbooks at Cloud Pond', kind='nearby',
                             minutes=90, minutes_label='1 h 30 min', why='', fits='',
                             place=dict(name='Cloud Pond Overlook', short_address='40 Willow Path, Demo Town',
                                        distance='2.3 mi', address='40 Willow Path, Demo Town'),
                             window=None, people=[dict(id='avery', name='Avery'), dict(id='jordan', name='Jordan')],
                             source=None, check='Check opening hours before you go.', state='saved', mine=False, can_plan='add'),
                    ],
                    planned=[
                        dict(id='demo-fun-p1', batch=None, title='Moonkite meadow picnic', kind='nearby',
                             minutes=90, minutes_label='1 h 30 min', why='', fits='',
                             place=dict(name='Pretend Meadow', short_address='12 Cloudway, Demo Town',
                                        distance='1.4 mi', address='12 Cloudway, Demo Town'),
                             window=dict(date=(today + timedelta(days=1)).isoformat(), start='13:00', end='14:30',
                                         label='1:00 PM to 2:30 PM'),
                             people=[dict(id='avery', name='Avery'), dict(id='jordan', name='Jordan'),
                                     dict(id='pip', name='Pip'), dict(id='milo', name='Milo')],
                             source=None, check='', state='planned', mine=True, can_plan='add'),
                    ],
                    web=True,
                ),
                areas=[dict(area_id='demo-living', name='Cloud room', floor_id='demo-ground')],
                floors=[dict(floor_id='demo-ground', name='Demo ground', level=0)], panel_name=PANEL_NAME)


def demo_plan(gutters_on=True):
    """Extend the gutter regression fixture with an actual hip-roofed wing."""
    plan = synthetic_plan(gutters_on=gutters_on)
    wing = plan['buildings'][1]
    wing['name'] = 'Demo hip wing'
    # Keep the live fixture's deliberately jammed roofs out of the demo.
    wing['roof']['sections'] = wing['roof']['sections'][:1]
    wing['roofs'] = wing['roofs'][:1]
    section = wing['roof']['sections'][0]
    section['kind'] = 'hip'
    if gutters_on:
        section['gutters'] = dict.fromkeys(('y0', 'x1', 'y1', 'x0'), True)
    else:
        section.pop('gutters', None)
    for edge in wing['roofs'][0]['edges']:
        if gutters_on:
            edge.update(setting='sloped', gutter=True)
        else:
            edge.update(setting='sloped')
            edge.pop('gutter', None)
    main = plan['buildings'][0]
    main['name'] = 'Demo cottage'
    main['rooms'][0]['ha_area'] = 'demo-living'
    return plan


def porch_corners_demo_model():
    """Invented patio with a pulled corner and clear quarter-point handles."""
    from services import twin_model_bridge, twin_model_ops
    model = twin_model_bridge.assemble(synthetic_plan())[0]
    building = model['buildings'][0]
    points = {j['id']: j['at'] for j in building['joints']}
    wall = next(w for w in building['walls'] if w.get('kind') == 'separator'
                and [points[j] for j in w['joints']] in ([[6, -8], [22, -8]], [[22, -8], [6, -8]]))
    first = points[wall['joints'][0]]
    # The demo stair is centred at x=14, away from this x=10 split.
    at = abs(10 - first[0])
    return twin_model_ops.apply(model, dict(op='split_wall', building=building['id'],
                                          wall=wall['id'], at=at, to=[10, -12]))[0]


def seed_chore_to_verify():
    """Eval/critic-only Verify row; keep the standard capture household unchanged."""
    _require_demo_storage('demo verify chore seed')
    from services import storage
    if not storage.update_chore('demo-chore-0', {'state': 'done'}):
        raise RuntimeError('demo verify chore seed needs the demo household')


def seed_ortho_views():
    """Use the invented cottage and hip wing for the orthographic Camera menu."""
    _require_demo_storage('demo orthographic views seed')
    from services import twin_model_bridge, twin_store
    twin_store.update_model(lambda before: twin_model_bridge.assemble(demo_plan())[0], 'edit', note='demo orthographic views')


def seed_bake_runner_token():
    """A set-token status for the config shot, without a usable runner secret."""
    _require_demo_storage('demo bake runner token seed')
    from services import storage
    storage.patch_settings({'bake_runner_token_hash': '0' * 64})


DEMO_BAKE_RUNNER_TOKEN = 'invented-demo-bake-runner-only'


def seed_bake_runner_page():
    """An empty isolated queue for the dedicated runner's idle status shot."""
    _require_demo_storage('demo bake runner page seed')
    import hashlib
    from services import storage
    storage.patch_settings({'bake_runner_token_hash': hashlib.sha256(DEMO_BAKE_RUNNER_TOKEN.encode()).hexdigest()})


def seed_publish_draft():
    """Invented cottage, published first, with an unpublished room-name edit."""
    _require_demo_storage('demo publish draft seed')
    from services import twin_model_bridge, twin_store
    first = twin_store.update_model(lambda before: twin_model_bridge.assemble(demo_plan())[0],
                                    'edit', note='demo published cottage')
    twin_store.publish(first)
    def rename(model):
        model['buildings'][0]['rooms'][0]['name'] = 'Draft sitting room'
        return model
    twin_store.update_model(rename, 'edit', note='demo unpublished room name')


def seed_low_model_status(copy_settings=False):
    """Published demo bench with a draft edit so Publish stays visible in the shot."""
    _require_demo_storage('demo Low model status seed')
    from services import twin_model_bridge, twin_store
    asset = seed_library_model()
    plan = demo_plan()
    plan.setdefault('site', {}).setdefault('furniture', []).append({
        'id': 'demo-low-bench', 'kind': 'bench', 'asset': asset, 'at': [18, -14],
        **({'texture_density': 64} if copy_settings else {}),
    })
    first = twin_store.update_model(lambda _: twin_model_bridge.assemble(plan)[0],
                                    'edit', note='demo published bench')
    twin_store.publish(first)

    def rename(model):
        model['buildings'][0]['rooms'][0]['name'] = 'Draft sitting room'
        return model

    twin_store.update_model(rename, 'edit', note='demo unpublished room name')


def seed_editor_pc_bake():
    """Invented draft and fixed queue read for the editor's PC progress shot."""
    seed_publish_draft()
    from services import twin_store
    return {
        'runner': {'name': 'demo-pc', 'connected': True, 'last_seen': None},
        'draft_round': twin_store.current_id(),
        'active': {'id': 'demo-pc-bake', 'round': twin_store.current_id(),
                   'key': 'a' * 16, 'publish': True, 'state': 'running',
                   'progress': {'done': 2, 'total': 6, 'phase': 'lights'},
                   'cancel_requested': False, 'error': None, 'publish_result': None},
        'recent': [],
    }


def seed_view_modes():
    """Demo cottage with a synthetic tree and pool so every view mode exercises cutouts, water and glass."""
    _require_demo_storage('demo view modes seed')
    from services import twin_model_bridge, twin_store
    plan = demo_plan()
    site = plan.setdefault('site', {})
    site.setdefault('planting', []).append(
        dict(id='demo-oak', kind='tree', preset='Oak Small', at=[28, -10], height=14, seed=7))
    site.setdefault('pool', dict(
        id='demo-pool', polygon=[[-6, -18], [4, -18], [4, -10], [-6, -10]], depth=4, coping=1))
    twin_store.update_model(lambda before: twin_model_bridge.assemble(plan)[0], 'edit', note='demo view modes')


def seed_render_quality():
    """Publish the invented cottage without a bake for the quality menu shot."""
    _require_demo_storage('demo render quality seed')
    from services import twin_model_bridge, twin_store
    seeded = twin_store.update_model(lambda _: twin_model_bridge.assemble(demo_plan())[0],
                                     'edit', note='demo render quality')
    twin_store.publish(seeded)


def seed_panel_test():
    """Invented published cottage and an explicitly synthetic saved measurement."""
    _require_demo_storage('demo panel test seed')
    from services import twin_panel_tests
    seed_render_quality()
    twin_panel_tests.save({'id': 'd' * 32, 'tier': 'low', 'gpu': 'Invented demo GPU',
        'state': 'finished', 'stage': 'rest-again', 'start_reason': 'settled',
        'load_ms': 800, 'lighting_state': 'missing', 'stages': [
            {'stage': 'rest', 'state': 'completed', 'frames': 300, 'mean_ms': 16.7,
             'median_ms': 16.6, 'worst_ms': 24, 'script_ms': 8, 'draws': 70,
             'triangles': 12000, 'width': 1920, 'height': 1080, 'memory': None, 'gpu_ms': None}]},
        ua='Chauffeur invented demo')


def seed_porch_corners():
    _require_demo_storage('demo porch corners seed')
    from services import twin_store
    twin_store.update_model(lambda before: porch_corners_demo_model(), 'edit', note='demo porch corner handles')


def seed_flat_ceiling():
    """A vaulted demo room for the Flat ceiling Properties switch shot."""
    _require_demo_storage('demo flat ceiling seed')
    from services import twin_store

    def place(before):
        model = copy.deepcopy(before)
        room = next(r for r in model['buildings'][0]['rooms'] if r['id'] == 'rm1')
        room['flat_ceiling'] = False
        return model

    twin_store.update_model(place, 'edit', note='demo flat ceiling switch')


def porch_screened_demo_model():
    """Invented cottage porch, pickets below the rail and the stair side open."""
    from services import twin_model_bridge, twin_model_ops
    model = twin_model_bridge.assemble(synthetic_plan(gutters_on=False))[0]
    return twin_model_ops.apply(model, dict(op='update_porch_sides', building='synth-house',
                                           porch='front-porch', type='screened', lower='pickets',
                                           skip=[[14, -8]]))[0]


def seed_porch_screened():
    _require_demo_storage('demo screened porch seed')
    from services import twin_store
    twin_store.update_model(lambda before: porch_screened_demo_model(), 'edit', note='demo screened porch sides')


def porch_door_demo_model():
    """Invented screened porch and a door centred on its stairs."""
    from services import twin_model_ops
    model = porch_screened_demo_model()
    model = twin_model_ops.apply(model, dict(op='update_porch_sides', building='synth-house',
                                             porch='front-porch', skip=[]))[0]
    # The demo porch's front edge is y=-8; add the stairs first so the door aligns.
    porch = next(p for p in model['buildings'][0]['porches_detail'] if p['id'] == 'front-porch')
    porch['stairs'] = []
    model = twin_model_ops.apply(model, dict(op='add_porch_stair', building='synth-house',
                                             porch='front-porch', at=[14, -8]))[0]
    return twin_model_ops.apply(model, dict(op='add_porch_door', building='synth-house',
                                            porch='front-porch', edge=0))[0]


def seed_porch_door():
    _require_demo_storage('demo porch door seed')
    from services import twin_store
    twin_store.update_model(lambda before: porch_door_demo_model(), 'edit', note='demo porch door')


def porch_fireplace_demo_model():
    """Invented screened porch with a lit, cantilevered bump-out fireplace."""
    from services import twin_model_ops
    model = porch_screened_demo_model()
    return twin_model_ops.apply(model, dict(op='add_porch_fireplace', building='synth-house',
        porch='front-porch', at=[7, -8], placement='bump_out', width_ft=6, depth_ft=2,
        mantel={}, hearth={}, fire={'on': True}))[0]


def seed_porch_fireplace():
    _require_demo_storage('demo porch fireplace seed')
    from services import twin_store
    twin_store.update_model(lambda before: porch_fireplace_demo_model(), 'edit', note='demo porch fireplace')


def piece_hosts_demo_model():
    """TV on a media panel and sconces on two distinct porch pieces; invented."""
    from services import twin_model_ops
    model = porch_fireplace_demo_model()
    model = twin_model_ops.apply(model, dict(op='update_porch_sides',building='synth-house',porch='front-porch',type='open'))[0]
    model = twin_model_ops.apply(model, dict(op='add_run',building='synth-house',wall='w2',side='left',
        at=18,kind='built_in',elements=[dict(type='media',width_in=72,upper=dict(type='panel'))]))[0]
    b = model['buildings'][0]
    run = b['runs'][-1]
    porch = next(p for p in b['porches_detail'] if p['id']=='front-porch')
    # Supply a stable id to an authored post, as the normal post editor does.
    post = porch['columns'][0];post['id'] = 'post:piece-demo'
    fireplace = porch['fireplaces'][0]
    placements = [
        ('house_tv', dict(kind='run',id=run['id']), [-3, .75/12, 5], [0,1,0]),
        ('house_sconce', dict(kind='porch_fireplace',id=fireplace['id'],porch=porch['id']), [2.4,0,5.5], [0,1,0]),
        ('house_sconce', dict(kind='porch_post',id=post['id'],porch=porch['id']), [-post.get('size',.5)/2,0,5], [-1,0,0]),
    ]
    for asset, ref, at, normal in placements:
        model = twin_model_ops.apply(model,dict(op='add_item',building=b['id'],asset=asset,
            **({'object_kind':'lamp'} if asset=='house_sconce' else {}),host=dict(piece=ref,at=at,normal=normal)))[0]
    return model


def piece_hosts_porch_camera(model=None):
    """Outside the porch's left edge, facing its fireplace and both sconces."""
    import math
    from services.twin_porch_fireplaces import porch_fireplace_frame
    from services.twin_model_hosts import world_point
    model = model if model is not None else piece_hosts_demo_model()
    b = model['buildings'][0]
    porch = next(p for p in b['porches_detail'] if p['id'] == 'front-porch')
    room = next(r for r in b['rooms'] if r['id'] == porch['id'])
    frame = porch_fireplace_frame(b, room, porch['fireplaces'][0])
    points = [world_point(b, i['host']) for i in b['items'] if i.get('host', {}).get('piece', {}).get('porch') == porch['id']]
    target = [sum(p[i] for p in points)/len(points) for i in range(3)]
    eye = [frame['face'][i]+frame['inward'][i]*8-frame['axis'][i]*14 for i in (0, 1)] + [target[2]+1]
    def world(p):
        a = math.radians(b.get('rotation', 0)); c, s = math.cos(a), math.sin(a)
        x = c*p[0]-s*p[1]+b.get('position', [0, 0])[0]
        y = s*p[0]+c*p[1]+b.get('position', [0, 0])[1]
        return [x*.3048, (p[2]+b.get('base', 0))*.3048, -y*.3048]
    return dict(position=world(eye), target=world(target))


def seed_piece_hosts():
    _require_demo_storage('demo piece hosts seed')
    from services import twin_store, twin_library
    for asset in ('house_tv','house_sconce'):
        twin_library.ensure(asset)
    twin_store.update_model(lambda _:piece_hosts_demo_model(),'edit',note='demo pieces hosting TV and lamps')


def yard_piece_hosts_demo_model():
    """Three yard mounts; the authored fireplace substitutes for an unavailable shed."""
    from services import twin_model_ops as ops
    model=yard_fireplace_demo_model()
    model=ops.apply(model,dict(op='add_site_shape',list='fence',id='fence:yard-host-demo',
        type='panel',height=6,polyline=[[36,-27],[44,-27]]))[0]
    pad=model['site']['hardscape'][-1]; fireplace=model['site']['fireplaces'][-1]
    mounts=[('Fence lantern',dict(kind='fence',id='fence:yard-host-demo',site=True,segment=0),[0,2.5/24,5],[0,1,0]),
            ('Outdoor sconce',dict(kind='yard_fireplace',id=fireplace['id'],site=True),[2.4,1.5,5],[0,1,0]),
            ('Patio lamp',dict(kind='pad',id=pad['id'],site=True),[17,8,.3],[0,0,1])]
    for name,ref,at,normal in mounts:
        model=ops.apply(model,dict(op='add_site_item',list='furniture',asset='house_sconce',object_kind='lamp',
            host=dict(piece=ref,at=at,normal=normal)))[0]
        model['site']['furniture'][-1]['name']=name
    return model


def seed_yard_piece_hosts():
    _require_demo_storage('demo yard piece hosts seed')
    from services import twin_store, twin_library
    twin_library.ensure('house_sconce')
    twin_store.update_model(lambda _:yard_piece_hosts_demo_model(),'edit',note='demo lantern and lamps on yard structures')


def room_fireplace_demo_model():
    """Invented living room with a lit breast fireplace on its back wall."""
    from services.twin_model_bridge import assemble
    from services import twin_model_ops
    plan = synthetic_plan(gutters_on=False)
    plan['buildings'] = [plan['buildings'][0]]
    model = assemble(plan)[0]
    return twin_model_ops.apply(model, dict(op='add_fireplace', building='synth-house',
        wall='w2', side='left', at=18, placement='breast', width_ft=6, depth_ft=2, band_in=4,
        mantel={'style': 'full'}, hearth={}, fire={'on': True},
        materials={'surround': {'id': 'granite'}, 'mantel': {'id': 'floor', 'color': '#6b4a2f'}, 'hearth': {'id': 'granite'}}))[0]


def bath_vanities_demo_model(wet=False, shower_options=False, pan_material=None, lights_style='sconces'):
    """Separate invented bathroom; existing demo fixtures stay byte-identical."""
    from services.twin_model_bridge import assemble
    from services import twin_model_ops
    outline=[[0,0],[12,0],[12,10],[0,10]]
    plan=dict(units='ft',site={},materials={},buildings=[dict(id='synth-house',name='Demo bathroom',position=[0,0],base=0,
        levels=[dict(id='L1',name='Ground',elevation=0,ceiling=9,outline=outline)],
        rooms=[dict(id='rm1',name='Demo bathroom',level='L1',polygon=outline,flat_ceiling=False)],
        walls=[dict(id=f'w{i}',level='L1',exterior=True,from_=outline[i],to=outline[(i+1)%4],height=9,thickness=.5) for i in range(4)],
        openings=[dict(id='bath-window',wall='w0',kind='window',at=6,width=5,sill=3,head=7),
                  dict(id='bath-door',wall='w0',kind='door',at=2,width=2.5,sill=0,head=7)],runs=[],items=[],fixtures=[],stairs=[],roof=dict(sections=[]))])
    for wall in plan['buildings'][0]['walls']: wall['from']=wall.pop('from_')
    model=assemble(plan)[0]
    model=twin_model_ops.apply(model,dict(op='add_run',building='synth-house',kind='bath',wall='w2',side='left',at=10,
        elements=[dict(type='vanity',width_in=72,sinks=2,upper=dict(type='mirror',frame='framed',width_in=68)),dict(type='tower',width_in=18)],
        materials=dict(doors=dict(id='floor',color='#6b4a2f'),counter=dict(id='granite',color='#ddd9cf'))))[0]
    model=twin_model_ops.apply(model,dict(op='add_run',building='synth-house',kind='bath',wall='w1',side='left',at=6,
        materials=dict(doors=dict(id='floor',color='#6b4a2f'),counter=dict(id='granite',color='#ddd9cf')),
        elements=[dict(type='vessel_vanity',width_in=36,variant='floating',upper=dict(type='medicine',mount='surface'))]))[0]

    # Invented sconces on the framed mirror, stored through the same one-batch
    # fixture + upper.lights contract used by the card (no live HA required).
    entity='light.demo_bathroom_vanity'
    ids=[f'fixture:00000000-0000-4000-8000-00000000003{i}' for i in (7,8)]
    from services.twin_bath_lights import mirror_fixtures
    b=model['buildings'][0];run=b['runs'][0]
    fixtures=mirror_fixtures(model,b,run,0,lights_style)
    ids=ids[:len(fixtures)]
    lights=[dict(op='add_light_fixture',entity_id=entity,fixture={**fixture,'id':fid})
        for fid,fixture in zip(ids,fixtures)]
    elements=copy.deepcopy(model['buildings'][0]['runs'][0]['elements'])
    elements[0]['upper']['lights']=dict(style=lights_style,entity=entity,ids=ids)
    model=twin_model_ops.apply(model,dict(op='batch',ops=[*lights,dict(op='update_run',building='synth-house',run='run:0',elements=elements)]))[0]
    if wet:
        from services.twin_model_bridge import flatten
        plan=flatten(model);b=plan['buildings'][0]
        # Keep the original bathroom and mirror ids and poses intact.
        second=[[14,0],[24,0],[24,10],[14,10]]
        b['rooms'].append(dict(id='rm2',name='Demo shower room',level='L1',polygon=second,flat_ceiling=True))
        b['levels'][0]['outline']=[[0,0],[24,0],[24,10],[0,10]]
        for i in range(4):
            b['walls'].append(dict(id=f'wet-w{i}',level='L1',exterior=True,**{'from':second[i],'to':second[(i+1)%4]},height=9,thickness=.5))
        model=assemble(plan,previous=model)[0]
        for wall,at,items in [('w3',9.75,[dict(type='toilet'),dict(type='tub',shower='glass')]),
                # The compact semi shower sits in the corner with its opening
                # beside the tiled wall: that wall's front edge exposes metal
                # trim at eye height. The framed door stays next to it.
                ('wet-w2',9.75 if shower_options else 8.5,
                    [dict(type='shower',variant='walk_in',width_in=42,depth_in=32,frame='semi',trim='metal'),
                     # Only the left side is tiled. Head and valve use the back.
                     dict(type='shower',variant='walk_in',width_in=72,depth_in=42,front='door',frame='framed',tile_top='glass',trim='metal',
                          bench=dict(wall='back'),fixtures=[dict(kind='rain',wall='ceiling'),dict(kind='handheld',wall='left',at_in=24),dict(kind='head',wall='back',at_in=58)])]
                    if shower_options else [dict(type='shower',variant='walk_in'),dict(type='toilet')])]:
            materials=dict(pan=pan_material or dict(color='#40535d')) if shower_options and wall=='wet-w2' else {}
            model=twin_model_ops.apply(model,dict(op='add_run',building='synth-house',kind='bath',wall=wall,side='left',at=at,elements=items,materials=materials))[0]
        # The back filler grows the footprint; keep the new door's 30 in swing clear.
        model=twin_model_ops.apply(model,dict(op='add_run',building='synth-house',kind='bath_floor',room='rm2',at=[19,2.0 if shower_options else 3],
            elements=[dict(type='freestanding_tub',variant='slipper',filler='back' if shower_options else 'left')]))[0]
    return model


def bath_model_mirror_demo_model(asset='demo-mirror'):
    """The existing invented bathroom, with marked Library glass on both uppers."""
    model=bath_vanities_demo_model()
    for run in model['buildings'][0]['runs']:
        upper=run['elements'][0]['upper']
        upper['model']=asset
        if upper['type']=='mirror': upper['frame']='frameless'
    return model


def _bath_mirror_parts():
    materials=[dict(_pbr((.98,.985,.99),roughness=.03,metallic=1),name='Pane'),
               dict(_pbr((.08,.08,.09),roughness=.65),name='Frame')]
    pane,frame=parts=[_MeshPart(i) for i in range(2)]
    pane.add_beveled_box(0,.45,.005,1.55,.85,.005,bevel=.001,steps=1)
    for x in [-.79,.79]: frame.add_beveled_box(x,.45,0,.03,.9,.015,bevel=.002,steps=1)
    for y in [.015,.885]: frame.add_beveled_box(0,y,0,1.55,.03,.015,bevel=.002,steps=1)
    return materials,parts


def seed_bath_model_mirror():
    from pathlib import Path
    root=_require_demo_storage('demo model mirror seed')
    from services import twin_imports,twin_model_records,twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo model mirror seed refused non-demo twin store')
    label='Demo mirror'
    materials,parts=_bath_mirror_parts()
    if not {label,*(m['name'] for m in materials)} <= INVENTED_TEXT:
        raise RuntimeError('demo mirror text must be invented')
    entry=twin_imports.create({'demo_mirror.glb':_pack_glb(materials,parts)},label,'furniture')
    record=twin_model_records.update(entry['id'],dict(parts_version=1,
        parts=[dict(key=m['name'],name=m['name'],triangles=len(p.indices)//3,has_uv=p.uvs is not None,opaque=True)
               for m,p in zip(materials,parts)]),entry['revision'])
    twin_model_records.update(entry['id'],dict(materials={'Pane':dict(material='mirror')}),record['revision'])
    twin_store.update_model(lambda _:bath_model_mirror_demo_model(entry['id']),'edit',note='demo Library mirror glass')
    return entry['id']


def seed_bath_vanities(fake=None, wet=False, publish=False, lights_style='sconces'):
    _require_demo_storage('demo bathroom seed')
    from services import twin_store
    if wet:
        from services import twin_materials
        # A repeating invented hex mosaic, made here rather than fetched.
        if not (twin_materials.root()/'demo_hex_mosaic'/'material.json').exists():
            twin_materials.create(dict(name='Demo hex mosaic',params=dict(tint='#ffffff',roughness=.8,tile_ft=[1,1])), 'demo',material_id='demo_hex_mosaic')
            twin_materials.set_image('demo_hex_mosaic','base_color',_demo_png(256,_hex_mosaic,False),'demo')
    seeded = twin_store.update_model(lambda _: bath_vanities_demo_model(wet=wet,shower_options=wet,pan_material=dict(id='demo_hex_mosaic'),lights_style=lights_style), 'edit', note='demo bath vanities')
    # The viewer shows the published house, so viewer shots need it published.
    if publish:
        twin_store.publish(seeded)
    if fake is None:
        return
    # The invented vanity light exists and is on, so the bathroom bakes it.
    light = 'light.demo_bathroom_vanity'
    attrs = dict(friendly_name='Demo vanity light', brightness=255, color_temp_kelvin=3000,
                 supported_color_modes=['color_temp'], color_mode='color_temp')
    if not any(d.get('id') == 'demo-bath-vanity' for d in fake.devices):
        fake.devices.append(dict(id='demo-bath-vanity', name='Demo vanity light', area_id='demo-living',
                                 entities=[(light, 'on', attrs)]))
    fake.states[light] = dict(entity_id=light, state='on', attributes=attrs)


def kitchen_demo_model():
    """Invented L kitchen in the demo cottage, with a sink under its window."""
    from services.twin_model_bridge import assemble
    from services import twin_model_ops
    plan = synthetic_plan(gutters_on=False)
    building = plan['buildings'][0]
    plan['buildings'] = [building]
    building['rooms'][0]['name'] = 'Kitchen'
    building['openings'].append(dict(id='kitchen-window', wall='w2', kind='window',
                                    at=8.375, width=3, sill=3.5, head=7))
    model = assemble(plan)[0]
    # w2 runs west, w1 north. The lower id owns the back/east blind corner;
    # the returning base starts 24 in away from that corner square.
    # Keep the sink centred and the corner end flush after its outside panels.
    for wall, at, elements in [
        ('w2', 9.875, [dict(type='sink', width_in=36), dict(type='dishwasher', width_in=24),
                      dict(type='base', width_in=18, variant='drawers'), dict(type='base', width_in=36, upper=dict(type='floating_shelf'))]),
        ('w1', 19.75, [dict(type='base', width_in=18, upper=dict(type='stacked')), dict(type='range', width_in=30, upper=dict(type='chimney_hood')),
                       dict(type='base', width_in=18, variant='drawers', upper=dict(type='stacked')), dict(type='pantry', width_in=24),
                       dict(type='fridge', width_in=36, variant='bare')]),
    ]:
        model = twin_model_ops.apply(model, dict(op='add_run', building='synth-house',
                                                wall=wall, side='left', at=at, elements=elements,
                                                **(dict(backsplash='full') if wall=='w1' else {})))[0]
    # Split at 17 ft, behind the range: the run spans 9.25-19.75 ft
    # and must still read as one run across the joined walls.
    model = twin_model_ops.apply(model, dict(op='split_wall', building='synth-house', wall='w1', at=17))[0]
    model = twin_model_ops.apply(model, dict(op='update_run', building='synth-house', run='run:0',
                                           extension=dict(end='start', length_in=36)))[0]
    model = twin_model_ops.apply(model, dict(op='add_run', building='synth-house', kind='island',
        host=dict(floor='rm1'), at=[27, 14], rotation=180,
        elements=[dict(type='sink', width_in=36), dict(type='dishwasher', width_in=24),
                  dict(type='base', width_in=18, variant='drawers')],
        seating=dict(side='back', overhang_in=12), ends=dict(left='waterfall', right='legs')))[0]
    return model


def island_demo_model():
    """Two invented islands, including shallow back storage and side-facing ends."""
    from services import twin_model_ops
    model = kitchen_demo_model()
    return twin_model_ops.apply(model, dict(op='add_run', building='synth-house', kind='island',
        host=dict(floor='rm1'), at=[16, 10], rotation=180, faces='both', back=dict(depth_in=12),
        elements=[dict(type='base', width_in=36), dict(type='base', width_in=24)],
        seating=dict(side='back', overhang_in=12), ends=dict(left='cabinet', right='shelves')))[0]


def kitchen_table_demo_model():
    """The invented kitchen with a table sharing the wall counter's front edge."""
    from services import twin_model_ops
    model = kitchen_demo_model()
    return twin_model_ops.apply(model, dict(op='add_run', building='synth-house', kind='island',
        form='table', host=dict(floor='rm1'), at=[32.125, 16.625], rotation=90,
        length_in=72, width_in=36, height_in=36, legs='corner'))[0]


def seed_kitchen(back_ends=False, table=False):
    _require_demo_storage('demo kitchen seed')
    from services import twin_store
    twin_store.update_model(lambda _: kitchen_table_demo_model() if table else island_demo_model() if back_ends else kitchen_demo_model(), 'edit', note='demo L kitchen')


def kitchen_fixtures_demo_model():
    """Separate invented apron/OTR look; preserve the chimney and cost fixtures."""
    from copy import deepcopy
    from services import twin_model_ops
    model = kitchen_demo_model()
    for run in list(model['buildings'][0]['runs']):
        if run.get('kind')=='island': continue
        elements=deepcopy(run['elements'])
        for element in elements:
            if element['type']=='sink': element['style']='apron'
            if element['type']=='range': element['upper']=dict(type='microwave')
        model=twin_model_ops.apply(model,dict(op='update_run',building='synth-house',run=run['id'],elements=elements))[0]
    return model


def kitchen_end_pantry_demo_model():
    """Invented north-wall end pantry, matching filler and stacked hutch."""
    from services.twin_model_bridge import assemble
    from services import twin_model_ops
    plan=synthetic_plan(gutters_on=False)
    plan['buildings']=[plan['buildings'][0]]
    model=assemble(plan)[0]
    model=twin_model_ops.apply(model,dict(op='add_run',building='synth-house',wall='w2',side='left',at=19.75,
        style=dict(crown=True),elements=[dict(type='pantry',width_in=9,faces='end'),
        dict(type='base',width_in=30),dict(type='filler',width_in=3,variant='fluted'),
        dict(type='base',width_in=30,upper=dict(type='stacked',hutch=True)),dict(type='base',width_in=24)],
        materials=dict(doors=dict(id='floor',color='#8b6342'),counter=dict(id='granite',color='#ddd9cf'))))[0]
    # Section 4 of the approved design puts the rear storage end in this demo too.
    return twin_model_ops.apply(model,dict(op='add_run',building='synth-house',kind='island',
        host=dict(floor='rm1'),at=[21,13],elements=[dict(type='base',width_in=36),dict(type='base',width_in=24)],
        ends=dict(left='cabinet',right='panel'),seating=dict(side='back',overhang_in=12)))[0]



def seed_kitchen_end_pantry():
    _require_demo_storage('demo end pantry seed')
    from services import twin_store
    twin_store.update_model(lambda _: kitchen_end_pantry_demo_model(),'edit',note='demo end pantry fillers and hutch')


def kitchen_models_demo_model(fridge='demo-fridge', microwave='demo-microwave'):
    """A separate invented wall shows both corrected Library fronts from the room."""
    from services.twin_model_bridge import assemble
    from services import twin_model_ops
    plan = synthetic_plan(gutters_on=False)
    building = plan['buildings'][0]
    plan['buildings'] = [building]
    building['rooms'][0]['name'] = 'Kitchen models'
    model = assemble(plan)[0]
    return twin_model_ops.apply(model, dict(op='add_run', building='synth-house', wall='w2',
        side='left', at=20.75, elements=[
            dict(type='fridge', width_in=36, panels='none', model=fridge, upper=dict(type='none')),
            dict(type='range', width_in=30, upper=dict(type='microwave', model=microwave)),
        ]))[0]


def seed_kitchen_models():
    from pathlib import Path
    root = _require_demo_storage('demo kitchen models seed')
    from services import twin_imports, twin_model_records, twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo kitchen models seed refused non-demo twin store')
    assets = {}
    for key, label, inches, authored, turn in [
        ('fridge', 'Demo fridge', (30, 70, 30), 90, 270),
        ('microwave', 'Demo microwave', (30, 17, 15.5), -90, 90),
    ]:
        if not {label, 'Kitchen models', 'Body', 'Front door', 'Handle'} <= INVENTED_TEXT:
            raise RuntimeError('demo kitchen models seed text must be invented')
        entry = twin_imports.create({f'demo_{key}.glb': demo_kitchen_model_glb(inches, authored)}, label, 'furniture')
        raw_size = [inches[i] * .0254 for i in (2, 1, 0)]
        entry = twin_imports.rename(entry['id'], label, size=raw_size)
        twin_model_records.update(entry['id'], {'fix': {'turn': turn}}, entry['revision'])
        assets[key] = entry['id']
    twin_store.update_model(lambda _: kitchen_models_demo_model(**assets), 'edit', note='demo Library fridge and microwave fronts')
    return assets


def kitchen_oven_models_demo_model(short='import-demo-oven-short', tall='import-demo-oven-tall'):
    """Two invented 30 inch towers, with short and tall room-facing models."""
    from services.twin_model_bridge import assemble
    from services import twin_model_ops
    plan = synthetic_plan(gutters_on=False)
    building = plan['buildings'][0]
    plan['buildings'] = [building]
    building['rooms'][0]['name'] = 'Kitchen oven models'
    building['openings'] = [o for o in building.get('openings', []) if o.get('wall') != 'w2']
    model = assemble(plan)[0]
    model = twin_model_ops.apply(model, dict(op='add_run', building='synth-house', wall='w2',
        side='left', at=20.75, elements=[
            dict(type='oven_tower', width_in=30, model=short, upper=dict(type='none')),
            dict(type='oven_tower', width_in=30, model=tall, upper=dict(type='none')),
        ]))[0]
    # Neighbouring bases give the wide frame a cabinet scale reference.
    for at in (15.75, 22.75):
        model = twin_model_ops.apply(model, dict(op='add_run', building='synth-house', wall='w2',
            side='left', at=at, elements=[dict(type='base', width_in=24, upper=dict(type='none'))]))[0]
    return model


def kitchen_appliance_models_demo_model(fridge='import-demo-appliance-fridge', dishwasher='import-demo-appliance-dishwasher', beverage='import-demo-appliance-beverage'):
    """Invented narrower appliances and the cabinetry that closes around them."""
    from services.twin_model_bridge import assemble
    from services import twin_model_ops
    plan = synthetic_plan(gutters_on=False)
    building = plan['buildings'][0]
    plan['buildings'] = [building]
    building['rooms'][0]['name'] = 'Kitchen appliance models'
    building['openings'] = [o for o in building.get('openings', []) if o.get('wall') != 'w2']
    model = assemble(plan)[0]
    return twin_model_ops.apply(model, dict(op='add_run', building='synth-house', wall='w2',
        side='left', at=20.75, elements=[
            dict(type='base', width_in=24, upper=dict(type='none')),
            dict(type='fridge', variant='panel', width_in=36, model=fridge, upper=dict(type='cabinet')),
            dict(type='dishwasher', width_in=24, model=dishwasher, upper=dict(type='none')),
            dict(type='beverage_fridge', width_in=24, model=beverage, upper=dict(type='none')),
            dict(type='base', width_in=24, upper=dict(type='none')),
        ]))[0]


def seed_kitchen_appliance_models():
    from pathlib import Path
    root = _require_demo_storage('demo kitchen appliance models seed')
    from services import twin_imports, twin_model_records, twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo kitchen appliance models seed refused non-demo twin store')
    assets = {}
    for key, label, inches in [
        ('fridge', 'Demo panelled fridge', (33, 68, 26)),
        ('dishwasher', 'Demo narrow dishwasher', (22.5, 33, 24)),
        ('beverage', 'Demo beverage fridge', (23, 32, 23)),
    ]:
        if not {label, 'Kitchen appliance models', 'Body', 'Front door', 'Handle'} <= INVENTED_TEXT:
            raise RuntimeError('demo kitchen appliance models seed text must be invented')
        entry = twin_imports.create({f'demo_appliance_{key}.glb': demo_kitchen_model_glb(inches, 90)}, label, 'furniture')
        entry = twin_imports.rename(entry['id'], label, size=[inches[i] * .0254 for i in (2, 1, 0)])
        twin_model_records.update(entry['id'], {'fix': {'turn': 270}}, entry['revision'])
        assets[key] = entry['id']
    twin_store.update_model(lambda _: kitchen_appliance_models_demo_model(**assets), 'edit', note='demo Library appliance openings')
    return assets


def seed_kitchen_oven_models():
    from pathlib import Path
    root = _require_demo_storage('demo kitchen oven models seed')
    from services import twin_imports, twin_model_records, twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo kitchen oven models seed refused non-demo twin store')
    assets = {}
    for key, label, inches in [
        ('short', 'Demo short oven combo', (27, 40, 24)),
        ('tall', 'Demo tall oven combo', (29, 54, 24)),
    ]:
        if not {label, 'Kitchen oven models', 'Body', 'Front door', 'Handle'} <= INVENTED_TEXT:
            raise RuntimeError('demo kitchen oven models seed text must be invented')
        entry = twin_imports.create({f'demo_oven_{key}.glb': demo_kitchen_model_glb(inches, 90)}, label, 'furniture')
        entry = twin_imports.rename(entry['id'], label, size=[inches[i] * .0254 for i in (2, 1, 0)])
        twin_model_records.update(entry['id'], {'fix': {'turn': 270}}, entry['revision'])
        assets[key] = entry['id']
    twin_store.update_model(lambda _: kitchen_oven_models_demo_model(**assets), 'edit', note='demo Library oven tower openings')
    return assets


def kitchen_appliances_demo_model():
    """Separate invented Task 25 wall; never changes the pinned kitchens."""
    from services.twin_model_bridge import assemble
    from services import twin_model_ops
    plan=synthetic_plan(gutters_on=False)
    building=plan['buildings'][0]
    plan['buildings']=[building]
    building['rooms'][0]['name']='Kitchen appliances'
    # The north wall has 36 ft, enough for this 20 ft composition clear of ends.
    building['openings']=[o for o in building.get('openings',[]) if o.get('wall')!='w2']
    model=assemble(plan)[0]
    elements=[dict(type='sink',width_in=36,style='apron'),
              dict(type='beverage_fridge'),dict(type='filler',variant='fluted',forward_in=2),
              dict(type='rangetop',forward_in=2,upper=dict(type='chimney_hood')),
              dict(type='filler',variant='fluted',forward_in=2),dict(type='appliance_bay'),
              dict(type='wine_column',width_in=36,variant='double'),dict(type='fridge',alcove=True)]
    return twin_model_ops.apply(model,dict(op='add_run',building=building['id'],wall='w2',side='left',at=28,
        elements=elements,style=dict(crown=True),backsplash='full'))[0]


def kitchen_stacked_tall_demo_model():
    """Opt-in north-wall towers, aligned stacks and all per-tier glass choices."""
    from services import twin_model_ops
    model=kitchen_appliances_demo_model()
    elements=[dict(type='base',width_in=36,upper=dict(type='stacked',glass='top')),
              dict(type='oven_tower',width_in=30,variant='double_oven',upper=dict(type='stacked')),
              dict(type='pantry',width_in=24,upper=dict(type='stacked',glass='both')),
              dict(type='wine_column',width_in=24,upper=dict(type='stacked')),
              dict(type='base',width_in=30,upper=dict(type='stacked',glass='both')),
              dict(type='fridge',width_in=36,upper=dict(type='stacked')),
              dict(type='base',width_in=30,upper=dict(type='stacked',glass='lower'))]
    return twin_model_ops.apply(model,dict(op='update_run',building='synth-house',run='run:0',elements=elements))[0]


def seed_kitchen_stacked_tall():
    _require_demo_storage('demo stacked tall seed')
    from services import twin_store
    twin_store.update_model(lambda _: kitchen_stacked_tall_demo_model(), 'edit', note='demo stacked tall and glass tiers')


def kitchen_panels_demo_model():
    """Invented panel choices beside glass appliances and the fridge alcove."""
    from copy import deepcopy
    from services import twin_model_ops
    model=kitchen_appliances_demo_model()
    from services.twin_model_bridge import flatten
    r=flatten(model)['buildings'][0]['runs'][0]
    elements=deepcopy(r['elements'])
    elements[1]['panels']='right'
    elements[6]['panels']='left'
    return twin_model_ops.apply(model,dict(op='update_run',building='synth-house',run=r['id'],elements=elements))[0]


def seed_kitchen_panels():
    _require_demo_storage('demo kitchen panels seed')
    from services import twin_store
    twin_store.update_model(lambda _: kitchen_panels_demo_model(), 'edit', note='demo appliance side panels')


def seed_kitchen_appliances():
    _require_demo_storage('demo kitchen appliances seed')
    from services import twin_store
    twin_store.update_model(lambda _: kitchen_appliances_demo_model(), 'edit', note='demo kitchen appliances and storage')


def seed_kitchen_fixtures():
    _require_demo_storage('demo kitchen fixtures seed')
    from services import twin_store
    twin_store.update_model(lambda _: kitchen_fixtures_demo_model(), 'edit', note='demo apron sink and OTR microwave')


def built_ins_demo_model():
    """Invented living-room fireplace wall with alcove built-ins and a mudroom bench."""
    from services.twin_model_bridge import assemble
    from services import twin_model_ops
    plan = synthetic_plan(gutters_on=False)
    building = plan['buildings'][0]
    plan['buildings'] = [building]
    for opening in building['openings']:
        if opening['id'] == 'win1':
            opening['at'] = 31
    model = assemble(plan)[0]
    model = twin_model_ops.apply(model, dict(op='add_fireplace', building='synth-house',
        wall='w2', side='left', at=18, placement='breast', width_ft=6, depth_ft=2, band_in=4,
        mantel={'style': 'full'}, hearth={}, fire={'on': True},
        materials={'surround': {'id': 'granite'}, 'mantel': {'id': 'floor', 'color': '#6b4a2f'}, 'hearth': {'id': 'granite'}}))[0]
    for x in (10, 26):
        model = twin_model_ops.apply(model, dict(op='add_wall', building='synth-house', level='L1',
            **{'from': [x, 0], 'to': [x, 22]}))[0]
    b = model['buildings'][0]
    joints = {j['id']: j['at'] for j in b['joints']}
    for room in b['rooms']:
        if room.get('kind') == 'porch':
            continue
        mid_x = sum(joints[j][0] for j in room['joints']) / len(room['joints'])
        room['name'] = 'Mudroom' if mid_x < 10 else 'Living' if mid_x < 26 else 'Study'
    fp = b['fireplaces'][0]
    model = twin_model_ops.apply(model, dict(op='add_run', building='synth-house',
        wall=fp['host']['wall'], side=fp['host']['side'], kind='built_in', preset='fireplace_alcoves'))[0]
    b = model['buildings'][0]
    joints = {j['id']: j['at'] for j in b['joints']}
    mud_wall = next(w for w in b['walls']
                    if abs(joints[w['joints'][0]][1] - 22) < 1e-6 and abs(joints[w['joints'][1]][1] - 22) < 1e-6
                    and max(joints[w['joints'][0]][0], joints[w['joints'][1]][0]) <= 10 + 1e-6)
    p0, p1 = joints[mud_wall['joints'][0]], joints[mud_wall['joints'][1]]
    mud_side = 'left' if p1[0] < p0[0] else 'right'
    mud_at = 7.0 if mud_side == 'left' else 3.0
    return twin_model_ops.apply(model, dict(op='add_run', building='synth-house',
        wall=mud_wall['id'], side=mud_side, kind='built_in', preset='mudroom_bench', at=mud_at,
        materials={'seat': {'id': 'floor', 'color': '#8b6342'}}))[0]


def seed_built_ins():
    _require_demo_storage('demo built-ins seed')
    from services import twin_store
    twin_store.update_model(lambda _: built_ins_demo_model(), 'edit', note='demo fireplace alcoves and mudroom bench')


def laundry_demo_model(variant='single'):
    """Invented mudroom laundry, sharing the built-in demo's wall and camera."""
    model=built_ins_demo_model()
    run=next(r for r in model['buildings'][0]['runs'] if any(e['type']=='seat' for e in r['elements']))
    run['elements']=[dict(type='laundry',variant=variant,width_in=27 if variant=='single' else 60,
                          upper=dict(type='cabinet'))]
    return model


def seed_laundry_single():
    _require_demo_storage('demo single laundry seed')
    from services import twin_store
    twin_store.update_model(lambda _: laundry_demo_model(), 'edit', note='demo single-unit laundry')


def seed_room_fireplace():
    _require_demo_storage('demo room fireplace seed')
    from services import twin_store
    twin_store.update_model(lambda before: room_fireplace_demo_model(), 'edit', note='demo room fireplace')


def yard_fireplace_demo_model():
    """Separate invented patio fixture; all existing demo scenes keep their pins."""
    from services.twin_model_bridge import assemble
    from services import twin_model_ops
    plan = synthetic_plan(gutters_on=False)
    plan['buildings'] = [plan['buildings'][0]]
    model = assemble(plan)[0]
    model = twin_model_ops.apply(model, dict(op='add_site_shape', list='hardscape',
        polygon=[[25,-28],[48,-28],[48,-13],[25,-13]],material='paving'))[0]
    return twin_model_ops.apply(model, dict(op='add_site_shape',list='fireplaces',at=[30,-20],rotation=270,
        width_ft=6,depth_ft=3,height_ft=7,chimney={'height_ft':5},band_in=4,
        mantel={'style':'full'},hearth={},fire={'on':True},
        materials={'mantel':{'id':'floor','color':'#6b4a2f'}}))[0]


def seed_yard_fireplace():
    _require_demo_storage('demo outdoor fireplace seed')
    from services import twin_store
    twin_store.update_model(lambda _: yard_fireplace_demo_model(),'edit',note='demo outdoor fireplace and patio')


def fire_lookdev_demo_model():
    """Every fire type, including wood smoke, in the invented front yard (feet)."""
    from services import twin_model_ops
    model = porch_fireplace_demo_model()
    for spec in (
        dict(shape='round', at=[3, -17], radius=2, fuel='wood', entity=DEMO_FIRE_ENTITIES[0]),
        dict(shape='round', at=[14, -17], radius=1.5, fuel='gas', glass='amber', entity=DEMO_FIRE_ENTITIES[1]),
        dict(shape='rect', at=[19, -17], width=4, depth=2, fuel='gas', entity=DEMO_FIRE_ENTITIES[2]),
    ):
        model = twin_model_ops.apply(model, dict(op='add_site_shape', list='fire_pit', **spec))[0]
    return twin_model_ops.apply(model, dict(op='add_effect_fixture', fixture=dict(
        id='effect:3a92f851-770a-4de7-9c92-d2877446a321', type='fire', shape='line',
        ref='absolute', path=[[26, -17, 2], [30, -17, 2]],
        entity=DEMO_FIRE_ENTITIES[3], size_min=.5, size_max=1.5)))[0]


def seed_fire_lookdev(fake):
    """Only isolated demo storage and the installed fake HA are changed."""
    _require_demo_storage('demo fire look-dev seed')
    from services import twin_store
    twin_store.update_model(lambda before: fire_lookdev_demo_model(), 'edit', note='demo fire look-dev')
    for entity, name in zip(DEMO_FIRE_ENTITIES, (
            'Demo wood fire pit', 'Demo round gas table', 'Demo linear gas table', 'Demo fire trough')):
        fake.states[entity] = dict(entity_id=entity, state='on', attributes={'friendly_name': name})


def porch_ends_demo_model():
    """Invented porch gable with a pent, for the Ends and automatic beam shot."""
    from services import twin_model_bridge, twin_model_roofs
    plan = synthetic_plan(gutters_on=False)
    building = plan['buildings'][0]
    section = dict(id='r2', roof='r2', kind='gable', ridge='y', rect=[6, -8, 22, 0],
                   plate=9, pitch=6, overhang=1, level='L1', gable_ends={'y0': 'pent'})
    building['roof']['sections'] = [s if s['id'] != 'r2' else section for s in building['roof']['sections']]
    building['roofs'] = [r if r['id'] != 'r2' else twin_model_roofs.from_section(section) for r in building['roofs']]
    return twin_model_bridge.assemble(plan)[0]


def seed_porch_ends():
    _require_demo_storage('demo porch ends seed')
    from services import twin_store
    twin_store.update_model(lambda before: porch_ends_demo_model(), 'edit', note='demo porch beams and gable ends')


def dormer_open_demo_model():
    """Invented vaulted room with an open cross-gable dormer, for interior shots."""
    from services.twin_model_bridge import assemble
    plan = synthetic_plan(gutters_on=False)
    building = plan['buildings'][0]
    plan['buildings'] = [building]
    outline = [[0, 0], [20, 0], [20, 16], [0, 16]]
    building.update(
        levels=[dict(id='L1', name='Ground', elevation=0, ceiling=8, outline=outline)],
        rooms=[dict(id='demo-dormer-room', name='Living', level='L1', polygon=outline,
                    flat_ceiling=False, ceiling_material={'color': '#eeeeee'}, wall_material={'color': '#ddeeff'})],
        walls=[dict(id=f'demo-dormer-wall-{i}', level='L1', **{'from': p, 'to': outline[(i + 1) % 4]},
                    height=8, thickness=.5, exterior=True, state='settled') for i, p in enumerate(outline)],
        stairs=[], openings=[], porches=[], roofs=[], dormers=[],
        roof={'sections': [
            dict(id='demo-parent', roof='demo-parent', kind='gable', ridge='x', rect=[0, 0, 20, 16],
                 plate=8, pitch=8, overhang=.5, level='L1'),
            dict(id='demo-dormer', roof='demo-parent', kind='gable', ridge='y', rect=[6, 2, 12, 9],
                 plate=14, pitch=8, overhang=.5, level='L1', dormer_of=[0, 0, 20, 16])], 'extensions': []})
    return assemble(plan)[0]


def seed_dormer_open():
    _require_demo_storage('demo open dormer seed')
    from services import twin_store
    twin_store.update_model(lambda _: dormer_open_demo_model(), 'edit', note='demo open dormer')


def stairwell_demo_model():
    """Invented two-storey box, with the upstairs room leaving the flight out."""
    from services.twin_model_bridge import assemble
    plan = synthetic_plan()
    building = plan['buildings'][0]
    outline = [[0, 0], [20, 0], [20, 20], [0, 20]]
    building.update(
        levels=[dict(id='L1', name='Ground', elevation=0, ceiling=9, outline=outline),
                dict(id='L2', name='Storage', elevation=9, ceiling=9, outline=outline)],
        rooms=[dict(id='rm1', name='Living', level='L1', polygon=outline),
               dict(id='stairwell-upper', name='Storage', level='L2',
                    polygon=[[0, 0], [20, 0], [20, 20], [0, 20], [0, 5.5], [14, 5.5], [14, 2.5], [0, 2.5]])],
        walls=[dict(id=f'{level}-stairwall-{i}', level=level, **{'from': point, 'to': outline[(i + 1) % 4]},
                    height=9, thickness=.5, exterior=True, state='settled')
               for level in ('L1', 'L2') for i, point in enumerate(outline)],
        stairs=[dict(id='demo-stairwell', level='L1', to_level='L2', **{'from': [2, 4], 'to': [14, 4]},
                     width=3, rise_to=9, risers=15, style='solid', rail='both', ceiling='sloped', state='settled')],
        openings=[], porches=[], roofs=[],
        roof={'sections': [dict(id='stairwell-roof', kind='gable', level='L2', rect=[0, 0, 20, 20],
                                plate=18, pitch=6, ridge='y', overhang=1)], 'extensions': []})
    return assemble(plan)[0]


def stacked_stairs_demo_model(before=False):
    """Invented three-storey box, front wall left off as a section, with two flights stacked
    in one stairwell. Before shows today's solid flights with full-length openings; after,
    closed flights cut only for headroom."""
    from services.twin_model_bridge import assemble
    plan = synthetic_plan()
    building = plan['buildings'][0]
    outline = [[0, 0], [20, 0], [20, 20], [0, 20]]
    levels = [('L1', 'Ground', 0), ('L2', 'Upper', 10), ('L3', 'Attic', 20)]
    building.update(
        levels=[dict(id=lid, name=name, elevation=z, ceiling=9, outline=outline) for lid, name, z in levels],
        rooms=[dict(id=f'stack-{lid}', name=name, level=lid, polygon=outline) for lid, name, _ in levels],
        walls=[dict(id=f'{lid}-stackwall-{i}', level=lid, **{'from': point, 'to': outline[(i + 1) % 4]},
                    height=10, thickness=.5, exterior=True, state='settled')
               for lid, _, _ in levels for i, point in enumerate(outline) if i],
        stairs=[dict(id=f'demo-stack-{n}', level=lid, to_level=up, **{'from': [2, 4], 'to': [16, 4]},
                     width=3, rise_to=rise, risers=16, rail='both', state='settled',
                     **({'style': 'solid'} if before else {'style': 'closed', 'opening': 'headroom'}))
                for n, (lid, up, rise) in enumerate((('L1', 'L2', 10), ('L2', 'L3', 20)), 1)],
        openings=[], porches=[], roofs=[],
        roof={'sections': [dict(id='stack-roof', kind='gable', level='L3', rect=[0, 0, 20, 20],
                                plate=29, pitch=6, ridge='y', overhang=1)], 'extensions': []})
    return assemble(plan)[0]


def railings_demo_model(before=False):
    """Invented two-storey box, front wall left off as a section, with one flight beside a
    half-length partition. Before shows today's post rail on both sides; after, a wood
    spindle railing that reads the wall, a balustrade where it stops, and the upstairs guard."""
    model = stacked_stairs_demo_model()
    from services.twin_model_bridge import assemble, flatten
    plan = flatten(model)
    building = plan['buildings'][0]
    building['levels'] = building['levels'][:2]
    building['rooms'] = [r for r in building['rooms'] if r['level'] != 'L3']
    building['walls'] = [w for w in building['walls'] if w['level'] != 'L3']
    building['walls'].append(dict(id='L1-rail-partition', level='L1', **{'from': [2, 5.75], 'to': [9, 5.75]},
                                  height=10, thickness=.5, state='settled'))
    stair = building['stairs'][0]
    building['stairs'] = [stair]
    if not before:
        stair['railing'] = {'look': 'wood_spindles', 'left': 'auto', 'right': 'auto', 'guard': True}
    building['roof']['sections'][0].update(level='L2', plate=19)
    return assemble(plan)[0]


def wall_fit_demo_model():
    """Invented two-storey box, front wall left off as a section: a 9 ft ceiling under a
    10 ft floor (a 1 ft floor band), full-height walls, and a flight 4 in wider than its
    open-plan hall, run along the back wall, so the wall rail crosses the band and the
    opening crosses the hall and wall lines."""
    model = stacked_stairs_demo_model()
    from services.twin_model_bridge import assemble, flatten
    plan = flatten(model)
    building = plan['buildings'][0]
    outline = [[0, 0], [20, 0], [20, 20], [0, 20]]
    building['levels'] = [dict(l, outline=outline) for l in building['levels'][:2]]
    building['rooms'] = [
        dict(id='fit-living', name='Living', level='L1',
             polygon=[[0, 0], [20, 0], [20, 16.5], [6, 16.5], [6, 20], [0, 20]]),
        dict(id='fit-hall', name='Hall', level='L1', polygon=[[6, 16.5], [20, 16.5], [20, 20], [6, 20]]),
        dict(id='fit-upper', name='Upper', level='L2', polygon=outline)]
    building['walls'] = [dict(id=f'{lid}-fitwall-{i}', level=lid, **{'from': point, 'to': outline[(i + 1) % 4]},
                              thickness=.5, exterior=True, state='settled')
                         for lid in ('L1', 'L2') for i, point in enumerate(outline) if i]
    building['stairs'] = [dict(id='demo-wall-fit', level='L1', to_level='L2', **{'from': [2, 18.25], 'to': [16, 18.25]},
                               width=3.83, rise_to=10, risers=16, rail='both', state='settled',
                               style='closed', opening='headroom',
                               railing={'look': 'wood_spindles', 'left': 'auto', 'right': 'auto', 'guard': True})]
    building['roof']['sections'] = [dict(id='fit-roof', kind='gable', level='L2', rect=[0, 0, 20, 20],
                                         plate=19, pitch=6, ridge='y', overhang=1)]
    return assemble(plan)[0]


def stair_band_demo_model():
    """Invented wall-fit section with a 1.2 ft ceiling-to-slab band."""
    model = wall_fit_demo_model()
    b = model['buildings'][0]
    b['levels'][0]['ceiling'] = 8
    for wall in b['walls']:
        if wall['level'] == 'L1':
            wall['height'] = 8
    return model


def stair_auto_demo_model():
    """Invented hall: 44 in between wall lines, about 40 in between faces."""
    from services.twin_model_bridge import assemble, flatten
    from services.twin_stairs import fit_stair_width
    plan = flatten(wall_fit_demo_model())
    b = plan['buildings'][0]
    low, high = 16, 16 + 44 / 12
    b['walls'] = [w for w in b['walls'] if w['level'] != 'L1'] + [
        dict(id=f'auto-hall-{i}', level='L1', **{'from': [0, y], 'to': [20, y]},
             height=10, thickness=.33, state='settled') for i, y in enumerate((low, high))]
    b['rooms'] = [r for r in b['rooms'] if r['level'] != 'L1'] + [
        dict(id='auto-hall', name='Hall', level='L1',
             polygon=[[0, low], [20, low], [20, high], [0, high]])]
    b['stairs'][0].update(width=3, width_auto=True,
                         **{'from': [2, (low + high) / 2], 'to': [16, (low + high) / 2]})
    model = assemble(plan)[0]
    b = model['buildings'][0]
    b['stairs'][0].update(fit_stair_width(b, b['stairs'][0]) or {})
    return model


def landings_demo_model(before=False):
    """Invented two-storey box, 30 by 20 ft, front wall left off as a section. After: an L
    stair and a U stair with a 3 ft well, closed, head clearance, wood spindles and guards.
    Before: the one straight 16 ft flight the same rise needed until now."""
    model = stacked_stairs_demo_model()
    from services.twin_model_bridge import assemble, flatten
    plan = flatten(model)
    building = plan['buildings'][0]
    outline = [[0, 0], [30, 0], [30, 20], [0, 20]]
    building['levels'] = [dict(l, outline=outline) for l in building['levels'][:2]]
    building['rooms'] = [dict(r, polygon=outline) for r in building['rooms'] if r['level'] != 'L3']
    building['walls'] = [dict(id=f'{lid}-landwall-{i}', level=lid, **{'from': point, 'to': outline[(i + 1) % 4]},
                              height=10, thickness=.5, exterior=True, state='settled')
                         for lid in ('L1', 'L2') for i, point in enumerate(outline) if i]
    look = dict(width=3, level='L1', to_level='L2', rise_to=10, risers=16, rail='both', state='settled',
                style='closed', opening='headroom',
                railing={'look': 'wood_spindles', 'left': 'auto', 'right': 'auto', 'guard': True})
    paths = ([('demo-straight', [[2, 3], [18, 3]])] if before else
             [('demo-l', [[2, 3], [11, 3], [11, 13]]), ('demo-u', [[15, 3], [26, 3], [26, 9], [15, 9]])])
    building['stairs'] = [dict(look, id=sid, **{'from': path[0], 'to': path[-1]},
                               **({'path': path} if len(path) > 2 else {})) for sid, path in paths]
    building['roof']['sections'] = [dict(id='landings-roof', kind='gable', level='L2', rect=[0, 0, 30, 20],
                                         plate=19, pitch=6, ridge='x', overhang=1)]
    return assemble(plan)[0]


def first_person_demo_model():
    """Invented two-storey house for viewer navigation: Living and Storage joined by a
    passage, the front door to the yard, and a stair up to a Loft over the whole floor."""
    from services.twin_model_bridge import assemble
    plan = demo_plan()
    building = plan['buildings'][0]
    outline = building['levels'][0]['outline']
    building['rooms'][0]['polygon'] = [[0, 0], [24, 0], [24, 22], [0, 22]]
    building['rooms'].append(dict(id='fp-storage', name='Storage', level='L1',
                                 polygon=[[24, 0], [36, 0], [36, 22], [24, 22]]))
    building['walls'].append(dict(id='fp-divider', level='L1', **{'from': [24, 0], 'to': [24, 22]},
                                  height=10, thickness=.5, state='settled'))
    building['openings'].append(dict(id='fp-passage', wall='fp-divider', at=11, width=5,
                                     sill=0, head=8, kind='passage', state='settled'))
    building['levels'].append(dict(id='L2', name='Upper', elevation=10, ceiling=9, outline=outline))
    building['walls'] += [dict(id=f'fp-upper-{i}', level='L2', **{'from': p, 'to': outline[(i + 1) % 4]},
                               height=9, thickness=.5, exterior=True, state='settled')
                          for i, p in enumerate(outline)]
    # The Loft leaves the flight open below it, so the stair lands just past its head.
    building['rooms'].append(dict(id='fp-loft', name='Loft', level='L2', polygon=[
        [0, 0], [36, 0], [36, 22], [0, 22], [0, 20.5], [16, 20.5], [16, 17.5], [0, 17.5]]))
    building['stairs'] = [dict(id='fp-stair', level='L1', to_level='L2', **{'from': [2, 19], 'to': [16, 19]},
                               width=3, rise_to=10, risers=16, style='solid', rail='both', ceiling='sloped',
                               state='settled')]
    for section in building['roof']['sections']:
        if section['id'] == 'r1': section.update(level='L2', plate=19)
    return assemble(plan)[0]


def seed_first_person():
    _require_demo_storage('demo first person seed')
    from services import twin_store
    twin_store.update_model(lambda before: first_person_demo_model(), 'edit', note='demo first person rooms and passage')


def seed_stairwell_ceiling():
    _require_demo_storage('demo stairwell ceiling seed')
    from services import twin_store
    twin_store.update_model(lambda before: stairwell_demo_model(), 'edit', note='demo stairwell ceiling choice')


def seed_stacked_stairs(before=False):
    _require_demo_storage('demo stacked stairs seed')
    from services import twin_store
    twin_store.update_model(lambda _: stacked_stairs_demo_model(before), 'edit', note='demo stacked stairs')


def seed_stair_wall_fit(variant='wallfit'):
    _require_demo_storage('demo stair wall fit seed')
    from services import twin_store
    model = {'wallfit': wall_fit_demo_model, 'band': stair_band_demo_model, 'auto': stair_auto_demo_model}[variant]
    twin_store.update_model(lambda _: model(), 'edit', note='demo stair wall fit')


def seed_stair_railings(before=False):
    _require_demo_storage('demo stair railings seed')
    from services import twin_store
    twin_store.update_model(lambda _: railings_demo_model(before), 'edit', note='demo stair railings')


def seed_stair_landings(before=False):
    _require_demo_storage('demo stair landings seed')
    from services import twin_store
    twin_store.update_model(lambda _: landings_demo_model(before), 'edit', note='demo L and U stairs')


def seed_water_drive(fake):
    """Invented pool pump, only in isolated demo storage."""
    _require_demo_storage('demo water drive seed')
    from services import twin_store

    def place(before):
        model = copy.deepcopy(before)
        pool = model['site'].get('pool')
        if not pool:
            pool = model['site']['pool'] = dict(id='demo-pool',
                polygon=[[34, 8], [60, 8], [60, 26], [34, 26]], depth=5, coping=1)
        pool['drive'] = dict(entity='switch.demo_pool_pump', sensor='sensor.demo_pool_rpm',
            sensor_min=1000, sensor_max=3450, strength=1, waves_max=1, caustics_max=1)
        return model

    twin_store.update_model(place, 'edit', note='demo water drive card')
    for entity, state, name in [('switch.demo_pool_pump', 'on', 'Demo pool pump'),
                                 ('sensor.demo_pool_rpm', '2200', 'Demo pool pump speed')]:
        fake.states[entity] = dict(entity_id=entity, state=state,
            attributes={'friendly_name': name, **({'unit_of_measurement': 'rpm'} if entity.startswith('sensor.') else {})})


def seed_sound(fake, *, capture_time=None):
    """Water, fire, a moving mower and ceiling fan in the opt-in isolated demo."""
    _require_demo_storage('demo sound seed')
    seed_water_drive(fake)
    seed_robot_mower(fake, capture_time=capture_time or demo_morning().isoformat())
    from services import twin_store

    def place(before):
        model = copy.deepcopy(before)
        building = model['buildings'][0]
        room = next(r for r in building['rooms'] if r.get('ha_area') == 'demo-living')
        if not any(d.get('id') == 'device:demo-sound-fan' for d in building['devices']):
            building['devices'].append(dict(id='device:demo-sound-fan', device='demo-sound-fan',
                host=dict(ceiling=room['id'], u=.5, v=.5), offset=.5, src={'person': True}))
        site = model['site']
        pits = site.get('fire_pit') or []
        if isinstance(pits, dict):
            pits = [pits]
        if not pits:
            # Open back yard: beyond the house/awning, shed, pools and demo oak.
            pits.append(dict(id='demo-sound-pit', shape='round', at=[55, 32], radius=2, fuel='wood'))
        pits[0]['entity'] = 'switch.demo_sound_fire'
        site['fire_pit'] = pits
        fixtures = model.setdefault('effect_fixtures', [])
        water = next((f for f in fixtures if f.get('type') in ('waterfall', 'fountain')), None)
        if water is None:
            water = dict(id='effect:00000000-0000-4000-8000-000000000004', type='fountain', shape='point',
                         ref='absolute', at=[45, 16, 0], strength=1, size_min=1, size_max=6)
            fixtures.append(water)
        water['entity'] = 'switch.demo_sound_water'
        for key in ('sensor', 'sensor_attribute', 'sensor_min', 'sensor_max'):
            water.pop(key, None)
        water['strength'] = 1
        return model

    twin_store.update_model(place, 'edit', note='demo sound water and fire')
    for entity in ('switch.demo_sound_fire', 'switch.demo_sound_water'):
        fake.states[entity] = dict(entity_id=entity, state='on', attributes={})
    fan = 'fan.demo_sound_ceiling'
    attrs = dict(friendly_name='Demo ceiling fan', percentage=60)
    if not any(d.get('id') == 'demo-sound-fan' for d in fake.devices):
        fake.devices.append(dict(id='demo-sound-fan', name='Demo ceiling fan', area_id='demo-living',
                                 entities=[(fan, 'on', attrs)]))
    fake.states[fan] = dict(entity_id=fan, state='on', attributes=attrs)


def seed_cleaning_mode(fake, *, capture_time=None):
    """Three invented ground-floor rooms and two parked robots; no real HA."""
    _require_demo_storage('demo cleaning mode seed')
    from services import ha_api, twin_store
    from services.twin_model_bridge import assemble
    plan = demo_plan()
    building = plan['buildings'][0]
    outline = [[0, 0], [30, 0], [30, 20], [0, 20]]
    names = [('kitchen', 'Kitchen', [[0, 0], [15, 0], [15, 10], [0, 10]]),
             ('family', 'Family room', [[15, 0], [30, 0], [30, 20], [15, 20]]),
             ('hall', 'Hall', [[0, 10], [15, 10], [15, 20], [0, 20]])]
    building.update(levels=[dict(id='L1', name='Ground', elevation=0, ceiling=9, outline=outline)],
        rooms=[dict(id='clean-'+key, name=name, level='L1', ha_area='demo-clean-'+key, polygon=polygon)
               for key, name, polygon in names],
        walls=[dict(id='clean-wall-'+str(i), level='L1', **{'from':point, 'to':outline[(i+1)%4]},
                    height=9, thickness=.5, exterior=True, state='settled') for i, point in enumerate(outline)],
        openings=[], stairs=[], porches=[], roofs=[], roof={'sections': [], 'extensions': []})
    # Doorway gaps keep the three spaces connected without erasing their walls.
    building['walls'].extend(dict(id='clean-interior-'+str(i), level='L1',
        **{'from':start, 'to':end}, height=9, thickness=.35,
        exterior=False, state='settled') for i, (start, end) in enumerate([
            ([15, 0], [15, 7]), ([15, 10], [15, 17]),
            ([0, 10], [6, 10]), ([9, 10], [15, 10])]))
    plan['buildings'] = [building]
    model = assemble(plan)[0]
    owner = model['buildings'][0]
    owner['items'] = []
    for i, (key, kind, name) in enumerate([('vacuum', 'robot_vacuum', 'Pebble vacuum'), ('mop', 'robot_mop', 'Cloud mop')]):
        dock = 'demo-cleaner-dock-'+key
        owner['items'].extend([
            dict(id=dock, name=name+' dock', object_kind='cleaner_dock', asset='builtin-cleaner-dock',
                 robot='demo-cleaner-'+key, host={'floor':'clean-hall', 'u':.25+i*.5, 'v':.92}, rotation=180),
            dict(id='demo-cleaner-'+key, name=name, object_kind=kind, asset='builtin-'+kind.replace('_','-'),
                 host={'floor':'clean-hall', 'u':.25+i*.5, 'v':.5}, rotation=0, dock=dock,
                 vacuum_entity='vacuum.demo_cleaner_'+key)])
    twin_store.publish(twin_store.update_model(lambda before: model, 'edit', note='demo cleaning mode'))
    for key, name, _ in names:
        fake.areas.append(dict(area_id='demo-clean-'+key, name=name, floor_id='demo-ground'))
    stamp = ((capture_time or demo_morning())-dt.timedelta(minutes=30)).isoformat()
    for key, name, state, battery in [('vacuum', 'Pebble vacuum', 'cleaning', '83'), ('mop', 'Cloud mop', 'docked', '95')]:
        eid = 'vacuum.demo_cleaner_'+key
        entities = [(eid, state, {'supported_features':16384+4+16}),
                    ('sensor.demo_cleaner_'+key+'_battery', battery, {'device_class':'battery'})]
        if key == 'vacuum':
            entities.extend([('sensor.demo_cleaner_current', 'Family room', {'area_id':'demo-clean-family'}),
                ('sensor.demo_cleaner_last_kitchen', stamp, {'region_id':'kitchen', 'pmap_id':'demo'}),
                ('sensor.demo_cleaner_last_hall', stamp, {'region_id':'hall', 'pmap_id':'demo'}),
                ('binary_sensor.demo_cleaner_bin', 'off', {})])
        fake.devices.append(dict(id='demo-cleaner-device-'+key, name=name, area_id='demo-clean-hall', entities=entities))
        for entity, value, attrs in entities:
            fake.states[entity] = dict(entity_id=entity, state=value, attributes={'friendly_name':name, **attrs})
    registry = ha_api.get_entity_registry
    fake.orig.setdefault('get_entity_registry', registry)
    def cleaner_registry(ttl=300):
        rows = registry(ttl)
        for row in rows:
            if row['entity_id'].startswith('vacuum.demo_cleaner_'):
                row.update(platform='roomba_plus', options={'vacuum': {'area_mapping': {
                    'demo-clean-'+key: ['demo_'+key] for key, _, _ in names if key != 'hall'}}})
            key = {'sensor.demo_cleaner_current':'current_room', 'sensor.demo_cleaner_last_kitchen':'region_last_cleaned',
                   'sensor.demo_cleaner_last_hall':'region_last_cleaned', 'binary_sensor.demo_cleaner_bin':'bin_full'}.get(row['entity_id'])
            if key:
                row.update(platform='roomba_plus', translation_key=key)
        return rows
    ha_api.get_entity_registry = cleaner_registry
    history = ha_api.get_history
    fake.orig.setdefault('get_history', history)
    ha_api.get_history = lambda eid, *args, **kw: [] if eid.startswith('vacuum.demo_cleaner_') else history(eid, *args, **kw)


def seed_cleaning_live(fake, *, capture_time=None):
    """A fixed vacuum and a part-day path; Kitchen is done by coverage alone."""
    seed_cleaning_mode(fake, capture_time=capture_time)
    from services import ha_api, twin_store
    now = capture_time or demo_morning()
    model = twin_store.current_model()
    building = model['buildings'][0]
    vacuum = next(p for p in building['items'] if p['id'] == 'demo-cleaner-vacuum')
    # Built-in dock at (3.75, 19.2), yaw 180, park .42m into Hall.
    # Convert the designed plan feet directly to the right-handed metre map.
    dock_at = [3.75, 19.2-.42/.3048]
    dock = next(p for p in building['items'] if p['id'] == vacuum['dock'])
    dock.update(map_anchor={'x':dock_at[0]*.3048, 'y':dock_at[1]*.3048}, map_rotation_deg=0, map_mirror=False)
    twin_store.publish(twin_store.update_model(lambda before: model, 'edit', note='demo live cleaning path'))
    # Kitchen serpentine, then through the doorway to Family room.
    plan_points = [dock_at]
    for i in range(5):
        y = 1+i*2
        plan_points.extend([(1 if i%2==0 else 14, y), (14 if i%2==0 else 1, y)])
    plan_points.extend([(10, 8), (15, 8), (22, 8), (22, 12)])
    points = [dict(last_updated=(now-dt.timedelta(minutes=2*(len(plan_points)-1-i))).isoformat(),
                   attributes={'x_mm':x*304.8, 'y_mm':y*304.8}) for i, (x, y) in enumerate(plan_points)]
    eid = 'device_tracker.demo_cleaner_pose'
    device = next(d for d in fake.devices if d['id'] == 'demo-cleaner-device-vacuum')
    attrs = points[-1]['attributes']
    device['entities'].append((eid, 'not_home', attrs))
    fake.states[eid] = dict(entity_id=eid, state='not_home', last_updated=now.isoformat(), attributes=attrs)
    for sensor in ('sensor.demo_cleaner_last_kitchen', 'sensor.demo_cleaner_last_hall'):
        fake.states[sensor]['state'] = 'unknown'
    old = ha_api.get_attribute_history
    fake.orig.setdefault('get_attribute_history', old)
    ha_api.get_attribute_history = lambda entity, since, ttl=30: points if entity == eid else old(entity, since, ttl)


def seed_cleaning_upstairs(fake, *, capture_time=None):
    """One invented robot, two floors and independent map calibration."""
    seed_cleaning_live(fake, capture_time=capture_time)
    from services import ha_api, twin_store
    from services.twin_model_bridge import flatten, assemble
    now = capture_time or demo_morning()
    plan = flatten(twin_store.current_model())
    building = plan['buildings'][0]
    outline = [[0, 0], [30, 0], [30, 20], [0, 20]]
    building['levels'].append(dict(id='L2', name='Upstairs', elevation=10, ceiling=9, outline=outline))
    building['rooms'].extend([
        dict(id='clean-study', name='Study', level='L2', ha_area='demo-clean-study', polygon=[[0,0],[15,0],[15,20],[0,20]]),
        dict(id='clean-landing', name='Landing', level='L2', ha_area='demo-clean-landing', polygon=[[15,0],[30,0],[30,20],[15,20]])])
    building['walls'].extend(dict(id='clean-up-wall-'+str(i), level='L2',
        **{'from':p, 'to':outline[(i+1)%4]}, height=9, thickness=.5, exterior=True, state='settled') for i,p in enumerate(outline))
    building['walls'].append(dict(id='clean-up-interior', level='L2',
        **{'from':[15,0], 'to':[15,15]}, height=9, thickness=.35, exterior=False, state='settled'))
    building['items'].append(dict(id='demo-cleaner-dock-upstairs', name='Upstairs dock',
        object_kind='cleaner_dock', asset='builtin-cleaner-dock', robot='demo-cleaner-vacuum',
        host={'floor':'clean-landing', 'u':.25, 'v':.92}, rotation=180,
        map_anchor={'x':0,'y':0}, map_rotation_deg=0, map_mirror=False))
    model = assemble(plan)[0]
    twin_store.publish(twin_store.update_model(lambda before: model, 'edit', note='demo upstairs cleaning'))
    for key,name in [('study','Study'),('landing','Landing')]:
        fake.areas.append(dict(area_id='demo-clean-'+key, name=name, floor_id='demo-upper'))
    registry = ha_api.get_entity_registry
    def upstairs_registry(ttl=300):
        rows = registry(ttl)
        for row in rows:
            if row['entity_id'] == 'vacuum.demo_cleaner_vacuum':
                row['options']['vacuum']['area_mapping'].update({
                    'demo-clean-study':['demo2_study'], 'demo-clean-landing':['rid_demo2/landing']})
        return rows
    ha_api.get_entity_registry = upstairs_registry
    arrival = (now-dt.timedelta(minutes=15)).isoformat()
    fake.states['sensor.demo_cleaner_current'].update(state='Landing', last_changed=arrival,
        attributes={'area_id':'demo-clean-landing'})
    fake.states['sensor.demo_cleaner_last_kitchen'].update(state=arrival, last_changed=arrival,
        attributes={'region_id':'study','pmap_id':'demo2'})
    points = [dict(last_updated=(now-dt.timedelta(minutes=10-i*2)).isoformat(),
        attributes={'x_mm':x*304.8,'y_mm':y*304.8,'pmap_id':'demo2'})
        for i,(x,y) in enumerate([(0,0),(-3,0),(-6,-3),(-8,-6),(-6,-8),(0,-6)])]
    eid = 'device_tracker.demo_cleaner_pose'
    fake.states[eid].update(last_updated=now.isoformat(), attributes=points[-1]['attributes'])
    old = ha_api.get_attribute_history
    ha_api.get_attribute_history = lambda entity, since, ttl=30: points if entity == eid else old(entity, since, ttl)


def seed_mowing_mode(fake):
    """Viewer selection shot shares the editor's invented Mammotion map."""
    seed_mow_zones(fake)


def seed_mowing_coverage(fake):
    """An invented half-cut front lawn, including recorder rows for mid-job open."""
    _require_demo_storage('demo mowing coverage seed')
    seed_mow_zones(fake)
    from services import ha_api
    now = dt.datetime.now(dt.timezone.utc)
    start = now - dt.timedelta(minutes=12)
    history = [((start-dt.timedelta(minutes=1)).isoformat(), 'docked'), (start.isoformat(), 'mowing')]
    # The built-in dock parks 0.20 m forward from its authored [12,-16].
    origin = (12, -16 + .20/.3048)
    points = []
    for row in range(7):
        y = -27.35 + row * 1.2
        for step in range(27):
            x = 8.65 + (step if row % 2 == 0 else 26-step)
            lat = 40 + (y-origin[1])*.3048/110540
            lon = (x-origin[0])*.3048/(111320*math.cos(math.radians(40)))
            points.append(((start+dt.timedelta(seconds=len(points)*3)).isoformat(), lat, lon))
    old_history, old_positions = ha_api.get_history, ha_api.get_position_history
    fake.orig.setdefault('get_history', old_history)
    fake.orig.setdefault('get_position_history', old_positions)
    ha_api.get_history = lambda eid, hours=24, ttl=300: history if eid == DEMO_MOWER_ENTITY else old_history(eid, hours, ttl=ttl)
    ha_api.get_position_history = lambda eid, since, end_iso=None: points if eid == 'device_tracker.demo_clover' else old_positions(eid, since, end_iso)
    fake.states['switch.demo_clover_front']['state'] = 'on'
    fake.states['sensor.demo_clover_progress']['state'] = '50'
    fake.states['device_tracker.demo_clover']['attributes'].update(latitude=points[-1][1], longitude=points[-1][2])


def seed_mow_zones(fake):
    """Invented map areas and ordinary editable zones, isolated from real HA."""
    _require_demo_storage('demo mowing zones seed')
    seed_robot_mower(fake)
    from services import ha_api, twin_store
    registry = ha_api.get_entity_registry
    area_ids = ['switch.demo_clover_front', 'switch.demo_clover_back']
    for eid, name, area_hash in zip(area_ids, ['Front lawn', 'Back lawn'], [1234, 9876]):
        attrs = {'friendly_name': name, 'hash': area_hash, 'order': None}
        fake.devices[-1]['entities'].append((eid, 'off', attrs))
        fake.states[eid] = dict(entity_id=eid, state='off', attributes=attrs)
    fake.orig.setdefault('get_entity_registry', registry)
    ha_api.get_entity_registry = lambda ttl=300: [dict(row, platform='mammotion')
        if row['entity_id'] in [DEMO_MOWER_ENTITY, *area_ids] else row for row in registry(ttl)]
    fake.orig.setdefault('get_services', ha_api.get_services)
    ha_api.get_services = lambda ttl=300: [dict(domain='mammotion', services={'start_mow': {'fields': {'areas': {}}}})]

    def zones(before):
        model = copy.deepcopy(before)
        model['site']['mow_zones'] = [dict(id='demo-zone-front', name='Front lawn', mower='demo-mower',
            area=area_ids[0], polygon=[[8,-28],[35,-28],[35,-12],[8,-12]]),
            dict(id='demo-zone-back', name='Back lawn', mower='demo-mower', area=area_ids[1],
                 polygon=[[38,-28],[60,-28],[60,-12],[38,-12]])]
        return model
    twin_store.update_model(zones, 'edit', note='demo mowing zones')


def seed_robot_mower(fake, *, capture_time=None):
    """Built-in mower mowing an invented lawn, only in isolated demo storage."""
    _require_demo_storage('demo robot mower seed')
    from services import twin_store, twin_site

    site = twin_site.site
    twin_site.site = lambda **kw: dict(site(**kw), front_bearing_deg=180)

    def place(before):
        model = copy.deepcopy(before)
        model['site']['furniture'] = [dict(id='demo-mower-dock', name='Clover rover dock',
            object_kind='mower_dock', asset='builtin-mower-dock', at=[12, -16], rotation=0),
            dict(id='demo-mower', name='Clover rover', object_kind='mower', asset='builtin-mower',
                 at=[18, -22], rotation=0, dock='demo-mower-dock', mower_entity=DEMO_MOWER_ENTITY,
                 gps_anchor={'lat':40, 'lon':0})]
        model['site']['lot'] = [[-8,-30],[65,-30],[65,40],[-8,40]]
        return model

    twin_store.update_model(place, 'edit', note='demo robot mower')
    entities = [(DEMO_MOWER_ENTITY, 'mowing', {'supported_features':7}),
        ('device_tracker.demo_clover', 'not_home', {'latitude':40 - 6*.3048/110540,
            'longitude':6*.3048/(111320*math.cos(math.radians(40)))}),
        ('sensor.demo_clover_battery', '78', {'device_class':'battery', 'unit_of_measurement':'%'}),
        ('sensor.demo_clover_progress', '31', {'unit_of_measurement':'%'})]
    fake.devices.append(dict(id='demo-clover', name='Clover rover', area_id='demo-living', entities=entities))
    for eid, state, attrs in entities:
        fake.states[eid] = dict(entity_id=eid, state=state,
            last_updated=capture_time or dt.datetime.now(dt.timezone.utc).isoformat(),
            attributes={'friendly_name':'Clover rover', **attrs})


def seed_mower_equipment_editor(fake):
    """Invented linked, unpinned mower for the editor's equipment and GPS hint."""
    _require_demo_storage('demo mower equipment editor seed')
    seed_robot_mower(fake)
    from services import twin_store

    def unpin(before):
        model = copy.deepcopy(before)
        for item in model['site']['furniture']:
            if item.get('object_kind') == 'mower':
                item.pop('gps_anchor', None)
        return model

    twin_store.update_model(unpin, 'edit', note='demo mower equipment editor')


def demo_camera_frame(frame=0):
    """A small invented porch picture with a moving cloud; no image input."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    image = Image.new('RGB', (640, 360), '#b8d9e8')
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 180, 640, 360), fill='#87a86b')
    draw.polygon([(210, 360), (410, 360), (348, 190), (295, 190)], fill='#dfcfad')
    draw.rectangle((0, 0, 72, 360), fill='#d4c2a6')
    draw.rectangle((568, 0, 640, 360), fill='#d4c2a6')
    draw.polygon([(0, 0), (640, 0), (568, 48), (72, 48)], fill='#716456')
    cloud = 160 + frame % 80
    draw.ellipse((cloud, 70, cloud + 110, 105), fill='#f5f8fa')
    for x in (125, 470):
        draw.ellipse((x - 40, 162, x + 40, 245), fill='#547d53')
    draw.rectangle((86, 300, 255, 336), fill='#263b3f')
    draw.text((98, 312), f'DEMO PORCH  {frame:04d}', fill='white')
    output = BytesIO(); image.save(output, format='JPEG', quality=85)
    return output.getvalue()


def seed_speaker(fake, playing=True):
    """One placed speaker with settings switches first, only for opt-in captures."""
    _require_demo_storage('demo speaker seed')
    from services import twin_store
    entities = [
        ('switch.demo_lounge_crossfade', 'on', {'friendly_name': 'Lounge speaker Crossfade'}),
        ('switch.demo_lounge_loudness', 'on', {'friendly_name': 'Lounge speaker Loudness'}),
        (DEMO_SPEAKER_ENTITY, 'playing', {'friendly_name': 'Lounge speaker',
            'media_title': 'Demo Morning', 'media_artist': 'The Invented Band', 'volume_level': .3}),
    ]
    fake.devices.append(dict(id='demo-lounge-speaker', name='Lounge speaker',
                             area_id='demo-living', entities=entities))
    for eid, state, attrs in entities:
        fake.states[eid] = dict(entity_id=eid, state=state, attributes=copy.deepcopy(attrs))
    set_demo_speaker(fake, 'playing' if playing else 'idle')

    def place(before):
        model = copy.deepcopy(before)
        model['buildings'][0]['devices'].append(dict(id='device:demo-lounge-speaker',
            device='demo-lounge-speaker', host=dict(wall='w0', side='right', at=16, z=5),
            offset=.2, src={'person': True}))
        return model

    twin_store.update_model(place, 'edit', note='demo lounge speaker')


def set_demo_speaker(fake, state):
    """Change invented playback without calling any Home Assistant service."""
    _require_demo_storage('demo speaker state')
    if state not in ('playing', 'idle'):
        raise ValueError('demo speaker state must be playing or idle')
    reading = fake.states[DEMO_SPEAKER_ENTITY]
    reading['state'] = state
    if state == 'playing':
        reading['attributes'].update(media_title='Demo Morning', media_artist='The Invented Band')
    else:
        reading['attributes'].pop('media_title', None)
        reading['attributes'].pop('media_artist', None)


def seed_camera(fake):
    """One placed fake camera; only the opt-in captures call this seed."""
    _require_demo_storage('demo camera seed')
    from services import ha_api, twin_store
    from threading import Event
    fake.devices.append(dict(id='demo-porch-camera', name='Porch camera', area_id='demo-living',
        entities=[(DEMO_CAMERA_ENTITY, 'idle', {})]))
    fake.states[DEMO_CAMERA_ENTITY] = dict(entity_id=DEMO_CAMERA_ENTITY, state='idle',
        attributes={'friendly_name': 'Porch camera'})

    def place(before):
        model = copy.deepcopy(before)
        building = model['buildings'][0]
        building['devices'].append(dict(id='device:demo-porch-camera', device='demo-porch-camera',
            host=dict(wall='w0', side='right', at=10, z=7), offset=.2, src={'person': True}))
        model.setdefault('camera_views', {})[DEMO_CAMERA_ENTITY] = dict(aim=[10, -24, 3], fov_deg=70)
        return model

    twin_store.update_model(place, 'edit', note='demo porch camera')
    previous_ws = ha_api.ws_command

    def ws(command, **fields):
        if command == 'camera/capabilities' and fields.get('entity_id') == DEMO_CAMERA_ENTITY:
            return {'frontend_stream_types': ['mjpeg']}
        return previous_ws(command, **fields)

    class CameraStream:
        headers = {'Content-Type': 'multipart/x-mixed-replace; boundary=demo-frame'}

        def __init__(self):
            self.closed = Event()

        def iter_content(self, chunk_size=32768):
            frame = 0
            while not self.closed.is_set():
                picture = demo_camera_frame(frame)
                yield (b'--demo-frame\r\nContent-Type: image/jpeg\r\nContent-Length: ' +
                    str(len(picture)).encode('ascii') + b'\r\n\r\n' + picture + b'\r\n')
                frame += 1
                if self.closed.wait(.2):
                    break

        def close(self):
            self.closed.set()

    previous_fetch, previous_stream = ha_api.fetch_binary, ha_api.stream_binary
    ha_api.ws_command = ws
    ha_api.fetch_binary = lambda path, **kw: (demo_camera_frame(), 'image/jpeg') if path.split('?')[0] == '/api/camera_proxy/' + DEMO_CAMERA_ENTITY else previous_fetch(path, **kw)
    ha_api.stream_binary = lambda path, **kw: CameraStream() if path.split('?')[0] == '/api/camera_proxy_stream/' + DEMO_CAMERA_ENTITY else previous_stream(path, **kw)


def seed_garage_link(fake):
    """Picked contact sensor for the garage Properties shot, in isolated demo data."""
    _require_demo_storage('demo garage link seed')
    from services import twin_store

    def place(before):
        model = copy.deepcopy(before)
        door = next(o for o in model['buildings'][0]['openings'] if o['id'] == 'door1')
        door.update(kind='garage', width=8, entity='binary_sensor.demo_garage')
        return model

    twin_store.update_model(place, 'edit', note='demo garage entity card')
    fake.states['binary_sensor.demo_garage'] = {
        'entity_id': 'binary_sensor.demo_garage', 'state': 'off',
        'attributes': {'friendly_name': 'Demo garage sensor', 'device_class': 'garage_door'}}


def seed_path_widths():
    """Invented driveway apron and tapered pavers, only in the isolated demo."""
    _require_demo_storage('demo path widths seed')
    from services import twin_store
    from services.twin_site_shapes import PAVER_DEFAULTS

    def place(before):
        model = copy.deepcopy(before)
        paths = [
            {'id': 'demo-driveway-widths', 'kind': 'path',
             'points': [[-10, -3], [-10, -12], [-10, -21]], 'width': 10,
             'widths': [None, None, 18], 'width_blend': 'smooth',
             'material': 'patio_concrete', 'edging': 'curb'},
            {'id': 'demo-paver-widths', 'kind': 'path',
             'points': [[14, -8], [14, -15], [14, -24]], 'width': 4,
             'widths': [None, None, 2.5], 'width_blend': 'straight',
             'material': 'paving', 'preset': 'paver',
             'pavers': {**PAVER_DEFAULTS, 'layout': 'running_bond', 'edge': 'cut', 'joint': 'sand'}},
        ]
        ids = {p['id'] for p in paths} | {'walk1'}
        model['site']['hardscape'] = [p for p in model['site'].get('hardscape', []) if p['id'] not in ids] + paths
        return model

    twin_store.update_model(place, 'edit', note='demo path widths')


def seed_yard_look():
    """Authored look values for the opt-in yard cards shot, only in isolated demo data."""
    from services import twin_store, twin_yard_look

    def place(before):
        model = copy.deepcopy(before)
        twin_yard_look.apply(model['site'], 'lawn', {'type': 'perennial_ryegrass', 'cut': .7, 'blades_per_sqft': 480,
            'seed': 42, 'tint': '#70934f', 'tint_amount': .2, 'variation': 1.6})
        twin_yard_look.apply(model['site'], 'water', {'color': '#479ba8', 'clarity': .7,
            'waves': .35, 'flow_dir': 120, 'flow_speed': .15})
        return model

    twin_store.update_model(place, 'edit', note='demo yard look cards')


def seed_slow_frame_guard():
    """Invented measurements for a deterministic paused editor panel, without GPU throttling."""
    return {'grass': {'drawnNow': 2100000, 'triangles': 3000000, 'tier': 'high'},
            'stats': {'drawCalls': 412, 'triangles': 3400000, 'fps': 8}, 'frame_ms': 125}


def seed_grass_distance():
    """Invented custom radii for the opt-in Grass distance card shot."""
    from services import twin_store, twin_yard_look

    def place(before):
        model = copy.deepcopy(before)
        twin_yard_look.apply(model['site'], 'lawn', {'blades_near_ft': 20, 'blades_far_ft': 300})
        return model

    twin_store.update_model(place, 'edit', note='demo grass distance')


def seed_lawn_blades():
    """Thin fine fescue makes coverage and its counter visible with invented data."""
    from services import twin_store, twin_yard_look

    def place(before):
        model = copy.deepcopy(before)
        twin_yard_look.apply(model['site'], 'lawn', {'type': 'fine_fescue', 'width_mm': .5})
        return model

    twin_store.update_model(place, 'edit', note='demo lawn blade counter')


def seed_pad_edge_focus():
    """Add an invented wall/stair pad to the capture worker's isolated model."""
    from services import twin_store

    def place(before):
        model = copy.deepcopy(before)
        pad = {
            'id': 'demo-edge-pad', 'polygon': [[-16, -16], [-4, -16], [-4, -4], [-16, -4]],
            'height': 3, 'blend': 0,
            'edges': [
                {'edge': 'slope'},
                {'edge': 'sharp', 'wall': {'material': 'block', 'thickness_in': 8, 'above_in': 0,
                    'cap': {'thickness_in': 2, 'overhang_in': 1}, 'rail': {'style': 'cable', 'height_in': 36}}},
                {'edge': 'sharp', 'stair': {'riser_in': 7, 'tread_in': 11, 'treads': True,
                    'rail': {'style': 'pickets', 'height_in': 36}}},
                {'edge': 'sharp'},
            ],
        }
        model['site']['terraces'] = [p for p in model['site'].get('terraces', []) if p['id'] != pad['id']] + [pad]
        return model

    twin_store.update_model(place, 'edit', note='demo pad edge focus')


def house_pieces_demo_model(details=True, real_windows=False):
    """An invented Dutch-colonial-shaped house, with all ordinary editor details."""
    from services.twin_model_bridge import assemble
    outline = [[0, 0], [40, 0], [40, 30], [0, 30]]
    level = dict(id='pieces-floor', name='Main floor', elevation=0, ceiling=10, outline=outline)
    section = dict(id='pieces-roof', kind='gable', ridge='x', pitch=6, plate=10,
                   overhang=1, rect=[0, 0, 40, 30])
    walls = [dict(id=f'pieces-wall-{i}', level=level['id'], **{'from': p}, to=outline[(i+1)%4],
                  height=10, thickness=.5, exterior=True) for i, p in enumerate(outline)]
    windows = [dict(id=f'pieces-window-{i}', wall='pieces-wall-0', kind='window', at=at,
                    width=3, sill=2, head=7) for i, at in enumerate((8, 20, 32))]
    if real_windows:
        for window, window_type, grille in zip(windows, ('double_hung', 'casement', 'slider'), ('top_only', 'prairie', 'colonial')):
            window.update(window_type=window_type, grille=grille, grille_rows=0, grille_cols=0)
        windows[0].update(width=9, panels=3)
    building = dict(id='pieces-house', name='Demo house', position=[0, 0], rotation=0, base=0,
                    levels=[level], walls=walls, rooms=[dict(id='pieces-room', name='Main room',
                    level=level['id'], polygon=outline)], openings=windows,
                    roof=dict(sections=[section], extensions=[]))
    if details:
        section['gambrel'] = dict(break_ft=4, lower_pitch=18)
        level['materials'] = dict(cladding_split=dict(height_ft=3, material={'id': 'porch_brick'}))
        building['chimneys'] = [dict(id='pieces-chimney', at=[33, 11], size_ft=[3, 3], top_ft=3, cap=True)]
        for window in windows:
            window['shutters'] = dict(style='louvred')
    return assemble(dict(units='ft', buildings=[building], site={'lot': [[-15,-15],[55,-15],[55,45],[-15,45]]}))[0]


def shutters_demo_model():
    """Five invented windows, one of each style, with ordinary editable slots."""
    model = house_pieces_demo_model(details=False)
    building = model['buildings'][0]
    template = building['openings'][0]
    building['openings'] = [dict(copy.deepcopy(template), id=f'shutters-window-{i}', at=5+7.5*i,
        shutters={'style': style, 'width_ft': 1.5, 'dogs': True},
        materials={'shutter': {'id': 'painted_trim'}, 'shutter_hardware': {'id': 'black_metal'}})
        for i, style in enumerate(('louvred', 'panel', 'flat_panel', 'board_batten', 'bahama'))]
    return model


def seed_shutters():
    _require_demo_storage('demo shutters seed')
    from services import twin_store
    twin_store.update_model(lambda before: shutters_demo_model(), 'edit', note='demo five shutter styles')


def seed_house_pieces(details=True, real_windows=False):
    _require_demo_storage('demo house pieces seed')
    from services import twin_store
    twin_store.update_model(lambda before: house_pieces_demo_model(details, real_windows), 'edit', note='demo house pieces')


def seed_sloped_pad():
    """Invented patio and four edge treatments, only in its isolated worker."""
    from services import twin_store

    def place(before):
        model = copy.deepcopy(before)
        pad = {
            'id': 'demo-sloped-pad', 'polygon': [[-16, -16], [-4, -16], [-4, -4], [-16, -4]],
            'height': 1, 'blend': 6, 'rise_ft': [0, .5, 2, 1.5], 'blends': [2, 4, 6, 3],
            'edges': [
                {'edge': 'sharp', 'stair': {'riser_in': 7, 'tread_in': 11, 'treads': True}},
                {'edge': 'sharp', 'wall': {'material': 'block', 'thickness_in': 8, 'above_in': 0,
                    'top': 'stepped', 'cap': {'thickness_in': 2, 'overhang_in': 1}}},
                {'edge': 'sharp', 'wall': {'material': 'block', 'thickness_in': 8, 'above_in': 0}},
                {'edge': 'sharp', 'stair': {'riser_in': 7, 'tread_in': 11, 'treads': False}},
            ],
        }
        site = model['site']
        site['terraces'] = [p for p in site.get('terraces', []) if p['id'] != pad['id']] + [pad]
        patio = {'id': 'demo-sloped-patio', 'kind': 'patio', 'polygon': copy.deepcopy(pad['polygon']), 'material': 'patio_concrete'}
        site['hardscape'] = [p for p in site.get('hardscape', []) if p['id'] != patio['id']] + [patio]
        return model

    twin_store.update_model(place, 'edit', note='demo sloped patio corner focus')


def seed_grade_marks():
    """Invented lawn hill and berm beside the isolated sloped patio."""
    from services import twin_store
    seed_sloped_pad()

    def place(before):
        model = copy.deepcopy(before)
        marks = [
            {'id': 'demo-grade-point', 'kind': 'point', 'points': [[-20, 12]],
             'heights': [2.5], 'blends': [8]},
            {'id': 'demo-grade-line', 'kind': 'line',
             'points': [[-20, -24], [-12, -25], [-4, -25], [4, -24]],
             'heights': [1.5, 2.5, 2.5, 1.0], 'blends': [6, 6, 6, 6]},
        ]
        ids = {m['id'] for m in marks}
        model['site']['grade_marks'] = [m for m in model['site'].get('grade_marks', []) if m['id'] not in ids] + marks
        return model

    twin_store.update_model(place, 'edit', note='demo elevation point and berm')



def seed_reference_slope():
    """Invented back-lot grade change, using only ordinary pad and mark data."""
    from services import twin_store

    def place(before):
        model = copy.deepcopy(before)
        site = model['site']
        wall = {'edge': 'sharp', 'wall': {'material': 'block', 'thickness_in': 8,
                'above_in': 0, 'top': 'stepped',
                'cap': {'thickness_in': 2, 'overhang_in': 1}}}
        # Five 9-foot courses, descending west (viewer right). Back edge is
        # beyond the house's y=27 awning, clear of all existing demo pads.
        upper = {'id': 'demo-ref-upper-lawn', 'height': 0, 'blend': 1,
                 'polygon': [[45, 34], [36, 34], [27, 34], [18, 34], [9, 34], [0, 34], [0, 28], [45, 28]],
                 'rise_ft': [3, 2.4, 1.8, 1.2, .6, 0, 0, 3],
                 'edges': [copy.deepcopy(wall) for _ in range(5)] + [{'edge': 'slope'} for _ in range(3)]}
        # A 4-foot stair faces the camera on the west edge. A 2-foot wall
        # return connects its landing to the first lawn course at (45,34).
        patio = {'id': 'demo-ref-patio-pad', 'height': 3, 'blend': 0,
                 'polygon': [[45, 28], [65, 28], [65, 40], [45, 40], [45, 36], [45, 34]],
                 'edges': [copy.deepcopy(wall) for _ in range(6)]}
        patio['edges'][3] = {'edge': 'sharp', 'stair': {'riser_in': 7, 'tread_in': 11, 'treads': True}}
        # Shared edge has no second wall. Separate pad walls meet at (45,34).
        patio['edges'][5] = {'edge': 'sharp'}
        hardscape = {'id': 'demo-ref-patio', 'kind': 'patio',
                     'polygon': copy.deepcopy(patio['polygon']), 'material': 'patio_concrete'}
        marks = [{'id': 'demo-ref-lower-fall', 'kind': 'line',
                  'points': [[-23, 52], [70, 52]], 'heights': [-1, -.5], 'blends': [12, 12]},
                 {'id': 'demo-ref-lower-fall-far', 'kind': 'line',
                  'points': [[-23, 72], [70, 72]], 'heights': [-2, -1.5], 'blends': [25, 25]}]
        # The lower lawn runs on past the wall so the low view stands on it.
        site['lot'] = [[-25, -30], [75, -30], [75, 85], [-25, 85]]
        for key, pieces in (('terraces', [upper, patio]), ('hardscape', [hardscape]), ('grade_marks', marks)):
            ids = {piece['id'] for piece in pieces}
            site[key] = [piece for piece in site.get(key, []) if piece['id'] not in ids] + pieces
        # The site supports one pool. This opt-in worker starts with no pool;
        # its datum follows groundAt at the first corner, including the pad.
        site['pool'] = {'id': 'demo-ref-pool', 'polygon': [[52, 30], [62, 30], [62, 37], [52, 37]],
                        'depth': 4, 'coping': 1}
        return model

    twin_store.update_model(place, 'edit', note='demo reference stepped lawn and raised pool patio')


def seed(today=None):
    """Load only invented data into the caller's already-isolated service store."""
    directory = fresh_data_folder()  # MUST precede every service import/write
    import sys
    from pathlib import Path
    existing = sys.modules.get('services.storage')
    if existing is not None and not Path(existing.DB_PATH).resolve().is_relative_to(directory):
        raise RuntimeError('demo storage was imported outside this run')
    harnesses = str(Path(__file__).resolve().parents[1] / 'tests')
    if harnesses not in sys.path:
        sys.path.insert(0, harnesses)
    from models.schemas import Car, Chore, Errand, RoutineItem, ShoppingItem, ShoppingList
    from services import storage, twin_store, twin_library
    from house_ha_fake import FakeHA
    import test_twin_view_live as assets

    from tools.demo_isolation import assert_household
    # A previously imported storage module must not point at another store.
    if not Path(storage.DB_PATH).resolve().is_relative_to(directory):
        raise RuntimeError('demo storage was imported outside this run')
    today = today or demo_morning().date()
    data = household(today)
    data['data_dir'] = str(directory)
    plan = demo_plan()
    if not visible_strings(dict(data, plan=plan)) <= INVENTED_TEXT:
        raise RuntimeError('demo seed text is outside the invented vocabulary')
    storage.patch_settings(dict(auth_enforce=True, timezone=DEMO_TIMEZONE, usage_log_enabled=True,
        home_location='Demo home', calendar_metadata=data['calendars'],
        panel_house_home=False, panel_screensaver_enabled=False,
        panel_allow_unsafe_controls=False, house_twin_glance=['drives', 'chores', 'lists'],
        panel_widgets=['drives', 'calendar', 'chores', 'routines', 'lists', 'errands']))
    # Member records must precede driver/passenger records (ensure_members).
    for member in data['members']:
        storage.add_member(member)
    for driver in data['drivers']:
        storage.add_driver(driver)
    for passenger in data['passengers']:
        storage.add_passenger(passenger)
    for car in data['cars']:
        storage.add_car(Car(**car).model_dump())
    for errand in data['errands']:
        storage.add_errand(Errand(**errand).model_dump())
    shopping = ShoppingList(**data['shopping'])
    storage.add_shopping_list(shopping.model_dump())
    for item in data['items']:
        storage.add_shopping_item(ShoppingItem(**item).model_dump())
    for chore in data['chores']:
        storage.add_chore(Chore(**chore).model_dump())
    for routine in data['routines']:
        storage.add_routine(RoutineItem(**routine).model_dump())
    # Cache after errands, whose writes invalidate schedules. Every day is
    # available to real endpoint builders without invoking a solver or feed.
    schedule = data['schedule']
    storage.set_cached_schedule(schedule)
    for offset in range(-7, 15):
        day = (today + timedelta(days=offset)).isoformat()
        daily = copy.deepcopy(schedule)
        daily['events'] = [e for e in schedule['events'] if e['start'].startswith(day)]
        storage.save_cached_daily_schedule(day, daily, 'demo')
    twin_library._urlopen = assets._stub_urlopen
    twin_store.push_round(plan, 'build')
    fake = FakeHA(areas=data['areas'], floors=data['floors'],
                  devices=data['devices']).install()
    from services import ha_api, calendar, maps, twin_site
    # Even an unanticipated HA endpoint cannot fall through to a real host.
    ha_api._request = lambda *a, **kw: None
    ha_api.states_unreachable = lambda: False
    ha_api.get_weather_forecast = lambda *a, **kw: []
    # No credential discovery, even if a secondary page asks for calendars.
    calendar.get_calendar_service = lambda: None
    # Board builders may ask for coordinates even without a map tile. Invented
    # labels are deliberately not sent to a geocoder or neighbourhood service.
    maps.geocode_address = lambda *a, **kw: None
    twin_site.start_bearing_job = lambda: None
    # Keep the fictional solar site metadata. Cached shadows come from the
    # US-local page-load morning; that round-4 lighting was visually approved.
    site = twin_site.site
    twin_site.site = lambda **kw: dict(site(**kw), lat=40, lon=0, source='demo', timezone='Etc/UTC')
    assert_household(storage, directory)
    return data, fake


def neighbourhood_woods_demo():
    """Invented woods shares for the woods editor capture."""
    return dict(oak=35, ash=20, aspen=10, pine=25, brush=10)


def neighbourhood_mix_demo():
    """Invented kept style and hand mix for the drawer capture."""
    from services import twin_neighbourhood_style as styles
    profile=styles.plan_profile(None)
    profile.update(style='Ranch',source='vision',mix=[{'kit':'ranch','weight':.7},{'kit':'minimal_traditional','weight':.3}])
    styles._stamp(profile)
    return dict(profile=profile,kept=True,running=False,mix_source='hand',
                mix=[{'kit':'ranch','weight':.5},{'kit':'split_level','weight':.3},{'kit':'minimal_traditional','weight':.2}],
                read_mix=profile['mix'])


def neighbourhood_demo(style='plan'):
    """Invented local-feet map for captures; no address or external lookup.

    Neighbours are real v2 records from the server's builder, in the plan-only
    style or an invented brick style, so captures show what households get.
    """
    import base64
    import struct
    from shapely.geometry import LineString, Point, Polygon
    from shapely.strtree import STRtree
    from services import twin_neighbourhood_houses as records, twin_neighbourhood_style as styles
    box = lambda x, y, w, h: [[x, y], [x+w, y], [x+w, y+h], [x, y+h]]
    heights = b''.join(struct.pack('<h', round(((-1200+i*12)*.02+(-1200+j*12)*.01)*10))
                       for j in range(201) for i in range(201))
    profile = styles.plan_profile(None)
    if style == 'brick':
        profile.update(style='Brick colonial', storeys={'1': .2, '1.5': .2, '2': .6}, roof={'gable': .3, 'hip': .5, 'cross': .2},
                       pitch=[7, 10], overhang_ft=1.5, plate_ft=9, garage='front', stoop=.8, shrubs=.8,
                       cladding=[{'material': 'red_brick_03', 'weight': .7}, {'material': 'white_plaster_02', 'weight': .3}],
                       wall_colours=['#a56b52', '#9b6250', '#b27a60', '#ece6da'], trim_colour='#f4f3ef',
                       roof_colours=['#3b3c3e', '#4a4038'], window={'width_ft': 3, 'height_ft': 5, 'spacing_ft': 7, 'grids': True})
        styles._stamp(profile)
    street = [[-600, -100], [600, -100]]
    roads = [dict(id='demo-street', cls='street', width_ft=26, points=street)]
    lines = [(LineString(street), 26)]
    sizes = [(34, 26), (42, 28), (30, 24), (38, 30), (44, 26), (32, 28)]
    shapes = []
    for i, x in enumerate([-520, -430, -340, -250, -160, 150, 240, 330, 420, 510]):
        w, d = sizes[i % 6]
        shapes.append(box(x, -58, w, d))  # ~30 ft front yards
    for i, x in enumerate(range(-540, 540, 90)):
        w, d = sizes[(i+3) % 6]
        shapes.append(box(x, -142-d, w, d))
    shapes[2] = [[-340, -58], [-300, -58], [-300, -34], [-318, -34], [-318, -20], [-340, -20]]  # an L outline
    region = Point(0, 0).buffer(1100)
    timing = {'roof_s': 0}
    houses = [records.record(f'demo-neighbour-{i}', Polygon(o), None, False, profile, lines, timing, LineString(street))
              for i, o in enumerate(shapes)]
    index = STRtree([Polygon(h['outline']) for h in houses])
    for h in houses: records.planting(h, profile, lines, index, region)
    return dict(status='ready', version=2, stamp='demo-neighbourhood-'+profile['stamp'][:8],
                fetched_at='2026-12-11T00:00:00Z', missing=[], radius_ft=1100,
                frame=dict(bearing_deg=0, bearing_source='default', anchor='geocode', shift_ft=[0, 0]),
                ground=dict(origin=[-1200, -1200], step_ft=12, cols=201, rows=201,
                            heights_b64=base64.b64encode(heights).decode('ascii')),
                roads=roads, houses=houses,
                cover=[dict(kind='wood', rings=[box(-400, 100, 800, 350)])],
                style=dict(name=profile['style'], source=profile['source'], stamp=profile['stamp']))


def neighbourhood_house_card_demo():
    """Invented household-wide finish picks for the street-house card shot."""
    data = neighbourhood_demo()
    data['house_colours'] = {'stamp': 'demo-house-card', 'houses': {
        'demo-neighbour-5': {'colours': {'wall': '#b9c7ad', 'trim': '#f5f1e7', 'roof': '#4a4845'},
                             'materials': {'wall': 'lap_siding_smooth', 'roof': 'asphalt_shingle'}}}}
    return data


def neighbourhood_birds_demo():
    """Invented street and a fixed flock seed for the bird capture."""
    data = neighbourhood_demo()
    data['seed'] = 61
    return data


def neighbourhood_yards_demo():
    """Invented front planting for the named neighbourhood yard capture."""
    data = neighbourhood_demo('brick')
    data['stamp'] += '-front-yards'
    data['woods_mix'] = neighbourhood_woods_demo()
    return data


def synthetic_plan(gutters_on=True):
    """A synthetic gable+porch house with a hip wing so corners, mitres and downspouts show clearly."""
    poly = [[0, 0], [36, 0], [36, 22], [0, 22]]
    walls = [
        {'id': f'w{i}', 'from': poly[i], 'to': poly[(i + 1) % 4],
         'exterior': True, 'height': 10, 'thickness': 0.5, 'level': 'L1'}
        for i in range(4)
    ]
    edges = [
        {'setting': 'sloped', 'pitch': 6, **({'gutter': True} if gutters_on else {})},
        {'setting': 'gable', 'pitch': 6},
        {'setting': 'sloped', 'pitch': 6, **({'gutter': True} if gutters_on else {})},
        {'setting': 'gable', 'pitch': 6},
    ]
    section = {
        'id': 'r1', 'roof': 'r1', 'kind': 'gable', 'ridge': 'x', 'pitch': 6,
        'plate': 10, 'overhang': 1.25, 'level': 'L1', 'rect': [0, 0, 36, 22],
        'plane_edges': {'y0': 0, 'x1': 1, 'y1': 2, 'x0': 3},
        **({'gutters': {'y0': True, 'y1': True}} if gutters_on else {}),
    }
    porch_section = {
        'id': 'r2', 'roof': 'r2', 'kind': 'shed', 'low_side': 'y0', 'pitch': 3,
        'plate': 8.5, 'overhang': 1, 'level': 'L1', 'rect': [6, -8, 22, 0],
        'plane_edges': {'y0': 0, 'x1': 1, 'y1': 2, 'x0': 3},
    }
    porch_roof = {
        'id': 'r2', 'area': [[6, -8], [22, -8], [22, 0], [6, 0]], 'overhang': 1,
        'edges': [
            {'setting': 'sloped', 'pitch': 3},
            {'setting': 'gable', 'pitch': 3},
            {'setting': 'gable', 'pitch': 3},
            {'setting': 'gable', 'pitch': 3},
        ],
    }
    awning_section = dict(id='demo-awning', roof='demo-awning', name='Garden awning',
                          kind='shed', low_side='y1', pitch=2, plate=8.5, overhang=.4,
                          level='L1', rect=[8, 22, 24, 27], fascia=False, thickness_ft=.3,
                          support=dict(kind='brace', style='arched', count=3, inset_ft=.6, size_ft=.3),
                          ends={'1':'closed','3':'closed'}, underside=dict(kind='flat',drop_ft=.8),
                          host=dict(wall='w2', edge=0))
    awning_roof = {**awning_section, 'area': [[8,22],[24,22],[24,27],[8,27]],
                   'edges': [dict(setting=s, pitch=2) for s in ('gable','gable','sloped','gable')]}
    awning_roof.pop('rect'); awning_roof.pop('roof')
    building = {
        'id': 'synth-house', 'name': 'Main House', 'position': [0, 0], 'base': 0, 'rotation': 0,
        'levels': [{'id': 'L1', 'name': 'Ground', 'elevation': 0, 'ceiling': 10, 'outline': poly}],
        'rooms': [{'id': 'rm1', 'name': 'Living', 'level': 'L1', 'polygon': poly}],
        'walls': walls,
        'openings': [
            {'id': 'door1', 'wall': 'w0', 'at': 14, 'width': 3.5, 'sill': 0, 'head': 7, 'kind': 'door'},
            {'id': 'win1', 'wall': 'w0', 'at': 27, 'width': 4, 'sill': 3, 'head': 7, 'kind': 'window'},
        ],
        'porches': [{
            'id': 'front-porch', 'name': 'Demo patio', 'level': 'L1', 'polygon': [[6, -8], [22, -8], [22, 0], [6, 0]],
            'floor': 0.5, 'columns': [{'at': [6.5, -7.5], 'size': 0.5}, {'at': [21.5, -7.5], 'size': 0.5}],
            'stairs': [{'id': 'pstair:front-porch:0', 'at': [14, -8], 'width_ft': 4,
                        'riser_in': 7, 'tread_in': 11, 'treads': True}],
            **({'gutter': True} if gutters_on else {}),
        }],
        'roof': {'sections': [section, porch_section, awning_section], 'extensions': []},
        'roofs': [{'id': 'r1', 'area': poly, 'overhang': 1.25, 'edges': edges}, porch_roof, awning_roof],
    }
    shed_poly = [[0, 0], [14, 0], [14, 12], [0, 12]]
    shed_walls = [
        {'id': f'sw{i}', 'from': shed_poly[i], 'to': shed_poly[(i + 1) % 4],
         'exterior': True, 'height': 9, 'thickness': 0.5, 'level': 'L1'}
        for i in range(4)
    ]
    shed_section = {
        'id': 'sr1', 'roof': 'sr1', 'kind': 'gable', 'ridge': 'x', 'pitch': 5,
        'plate': 9, 'overhang': 1, 'level': 'L1', 'rect': [0, 0, 14, 12],
        'plane_edges': {'y0': 0, 'x1': 1, 'y1': 2, 'x0': 3},
        **({'gutters': {'y0': True, 'y1': True}} if gutters_on else {}),
    }
    shed_roof = {
        'id': 'sr1', 'area': shed_poly, 'overhang': 1,
        'edges': [
            {'setting': 'sloped', 'pitch': 5, **({'gutter': True} if gutters_on else {})},
            {'setting': 'gable', 'pitch': 5},
            {'setting': 'sloped', 'pitch': 5, **({'gutter': True} if gutters_on else {})},
            {'setting': 'gable', 'pitch': 5},
        ],
    }
    # Side carport flat roof + jammed upper shed eave right above it (0.96 in gap) so the live fixture includes an outlet-blocked spill.
    carport_section = {
        'id': 'sr_low', 'roof': 'sr_low', 'kind': 'flat', 'ridge': 'x', 'pitch': 0,
        'plate': 8.32, 'overhang': 0, 'level': 'L1', 'rect': [14, 0, 21, 12],
        'plane_edges': {'y0': 0, 'x1': 1, 'y1': 2, 'x0': 3},
    }
    carport_roof = {
        'id': 'sr_low', 'area': [[14, 0], [21, 0], [21, 12], [14, 12]], 'overhang': 0,
        'edges': [{'setting': 'gable', 'pitch': 0} for _ in range(4)],
    }
    jammed_section = {
        'id': 'sr_jam', 'roof': 'sr_jam', 'kind': 'shed', 'low_side': 'x1', 'pitch': 4,
        'plate': 9.15, 'overhang': 1, 'level': 'L1', 'rect': [14, 2, 16, 10],
        'plane_edges': {'y0': 0, 'x1': 1, 'y1': 2, 'x0': 3},
        **({'gutters': {'x1': True}} if gutters_on else {}),
    }
    jammed_roof = {
        'id': 'sr_jam', 'area': [[14, 2], [16, 2], [16, 10], [14, 10]], 'overhang': 1,
        'edges': [
            {'setting': 'gable', 'pitch': 4},
            {'setting': 'sloped', 'pitch': 4, **({'gutter': True} if gutters_on else {})},
            {'setting': 'gable', 'pitch': 4},
            {'setting': 'gable', 'pitch': 4},
        ],
    }
    shed = {
        'id': 'garden-shed', 'name': 'Garden Shed', 'position': [42, 4], 'base': 0, 'rotation': 0,
        'levels': [{'id': 'L1', 'name': 'Ground', 'elevation': 0, 'ceiling': 9, 'outline': shed_poly}],
        'rooms': [{'id': 'srm1', 'name': 'Storage', 'level': 'L1', 'polygon': shed_poly}],
        'walls': shed_walls,
        'openings': [{'id': 'sdoor', 'wall': 'sw0', 'at': 7, 'width': 3, 'sill': 0, 'head': 7, 'kind': 'door'}],
        'porches': [],
        'roof': {'sections': [shed_section, carport_section, jammed_section], 'extensions': []},
        'roofs': [shed_roof, carport_roof, jammed_roof],
    }
    return {
        'units': 'ft',
        'buildings': [building, shed],
        'site': {
            'lot': [[-25, -30], [75, -30], [75, 45], [-25, 45]],
            'hardscape': [
                {'id': 'walk1', 'kind': 'walkway', 'polygon': [[12, -25], [16, -25], [16, -8], [12, -8]]},
            ],
            'beds': [
                {'id': 'bed1', 'polygon': [[-3, -4], [5, -4], [5, 0], [-3, 0]], 'elevation': 0},
                {'id': 'bed2', 'polygon': [[31, -4], [39, -4], [39, 0], [31, 0]], 'elevation': 0},
            ],
        },
    }



# Shared outlet framing from the gutter live acceptance (scene metres).
GUTTER_OUTLET_CAMERA = """async (wide = false) => {
              const v = window.__twin;
              v.levels.go({ level: 'house' }, { immediate: true });
              if (v.precipitation?.group) v.precipitation.group.visible = false;
              v.controls.minDistance = 0.2;
              v.controls.maxPolarAngle = Math.PI * 0.85;
              let spout;
              if (wide) {
                // Rain meshes are allocated lazily and are absent on dry days.
                // Read the renderer's shared static placement; never run a
                // second placement pass just to choose a camera.
                const {cachedGutterPlacement} = await import(new URL(
                  (window.chfBase || '') + 'static/twin/gutters.js', location.href).href);
                const placement = cachedGutterPlacement(v.plan);
                spout = placement?.spouts.find(s => s.run.startsWith('synth-house:')
                  && s.mount === 'wall' && s.top[0] > 9 && s.top[2] > -2);
                if (!spout || !placement.runs.some(r => r.id === spout.run))
                  throw new Error('no rendered synthetic cottage gutter/downspout to frame');
                window.__demoGutterFrame = {spout:spout.id, run:spout.run};
              } else {
                const pours = (v.eaves.data.instances || []).filter(i => i.pour);
                spout = (pours.find(p => p.mount === 'wall' && p.top[0] > 9
                  && p.top[0] < 12 && p.top[2] > -2) || pours[0])?.spout;
              }
              if (!spout) throw new Error('no synthetic downspout to frame');
              const sTop = spout.top; // [x, y, z] at gutter bottom outlet
              const target = wide ? [sTop[0], sTop[1] * 0.52, sTop[2]]
                : [sTop[0] - 0.14, sTop[1] - 0.14, sTop[2] - 0.18];
              const pos = wide ? [target[0] + 3.4, target[1] + 1.0, target[2] + 4.2]
                : [target[0] + 1.15, target[1] - 0.30, target[2] + 1.15];
              v.setCameraState({ position: pos, target });
            }"""


def _norm3(x, y, z):
    length = math.sqrt(x * x + y * y + z * z)
    return (x / length, y / length, z / length) if length > 1e-9 else (0.0, 1.0, 0.0)


def _rotate_xyz(p, rx=0.0, ry=0.0, rz=0.0):
    x, y, z = p
    if rx:
        c, s = math.cos(rx), math.sin(rx)
        y, z = c * y - s * z, s * y + c * z
    if ry:
        c, s = math.cos(ry), math.sin(ry)
        x, z = c * x + s * z, -s * x + c * z
    if rz:
        c, s = math.cos(rz), math.sin(rz)
        x, y = c * x - s * y, s * x + c * y
    return (x, y, z)


class _MeshPart:
    def __init__(self, material_index, uvs=None):
        self.material = material_index
        self.positions = []
        self.normals = []
        self.colors = []
        self.indices = []
        self.uvs = uvs

    def add_beveled_box(self, cx, cy, cz, sx, sy, sz, bevel=0.03, steps=2, rx=0.0, ry=0.0, rz=0.0, color=(1.0, 1.0, 1.0)):
        """Watertight rounded/beveled box with outward CCW winding and smooth bevel normals."""
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        r = max(1e-4, min(bevel, hx * 0.48, hy * 0.48, hz * 0.48))

        def axis_stops(h):
            f = min(0.95, r / h)
            ring = [f * k / steps for k in range(steps)]
            pos_side = [1.0 - f] + [1.0 - d for d in reversed(ring)]
            return [-v for v in reversed(pos_side)] + pos_side

        gx_s, gy_s, gz_s = axis_stops(hx), axis_stops(hy), axis_stops(hz)
        # 6 faces: (fixed_axis, fixed_val, u_axis, v_axis, flip_winding)
        # Ensure cross(du, dv) points outward on every face.
        faces = (
            (2, 1.0, 0, 1, False),   # +Z: u=+X, v=+Y -> +X x +Y = +Z
            (2, -1.0, 0, 1, True),   # -Z
            (0, 1.0, 2, 1, True),    # +X: u=+Z, v=+Y -> +Z x +Y = -X -> flip
            (0, -1.0, 2, 1, False),  # -X
            (1, 1.0, 0, 2, True),    # +Y: u=+X, v=+Z -> +X x +Z = -Y -> flip
            (1, -1.0, 0, 2, False),  # -Y
        )
        stops = (gx_s, gy_s, gz_s)
        extents = (hx, hy, hz)
        for fixed_a, fixed_v, ua, va, flip in faces:
            us, vs = stops[ua], stops[va]
            nu, nv = len(us), len(vs)
            base = len(self.positions)
            for j, v in enumerate(vs):
                for i, u in enumerate(us):
                    g = [0.0, 0.0, 0.0]
                    g[fixed_a] = fixed_v
                    g[ua] = u
                    g[va] = v
                    raw = [g[k] * extents[k] for k in range(3)]
                    inner = [max(-extents[k] + r, min(extents[k] - r, raw[k])) for k in range(3)]
                    delta = [raw[k] - inner[k] for k in range(3)]
                    dlen = math.sqrt(delta[0] ** 2 + delta[1] ** 2 + delta[2] ** 2)
                    if dlen > 1e-7:
                        n = (delta[0] / dlen, delta[1] / dlen, delta[2] / dlen)
                        p = (inner[0] + n[0] * r, inner[1] + n[1] * r, inner[2] + n[2] * r)
                    else:
                        n = [0.0, 0.0, 0.0]
                        n[fixed_a] = fixed_v
                        n = tuple(n)
                        p = tuple(raw)
                    pr = _rotate_xyz(p, rx, ry, rz)
                    nr = _norm3(*_rotate_xyz(n, rx, ry, rz))
                    self.positions.append((pr[0] + cx, pr[1] + cy, pr[2] + cz))
                    self.normals.append(nr)
                    self.colors.append(color)
                    if self.uvs is not None:
                        self.uvs.append(((u + 1) / 2, (v + 1) / 2))
            for j in range(nv - 1):
                for i in range(nu - 1):
                    a = base + j * nu + i
                    b = a + 1
                    c = a + nu
                    d = c + 1
                    if flip:
                        self.indices.extend((a, c, d, a, d, b))
                    else:
                        self.indices.extend((a, b, d, a, d, c))

    def add_frustum(self, x0, y0, z0, r0, x1, y1, z1, r1, segs=16, cap_bottom=True, cap_top=True, color=(1.0, 1.0, 1.0)):
        """Cylinder / tapered frustum (supports splayed legs via distinct bottom/top centres)."""
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        dr = r0 - r1
        slope_h = math.hypot(dy, dr) or 1.0
        ny_side = dr / slope_h
        nr_side = dy / slope_h
        base = len(self.positions)
        for i in range(segs + 1):
            ang = 2.0 * math.pi * i / segs
            ca, sa = math.cos(ang), math.sin(ang)
            n = _norm3(ca * nr_side, ny_side, sa * nr_side)
            self.positions.append((x0 + r0 * ca, y0, z0 + r0 * sa))
            self.normals.append(n)
            self.colors.append(color)
            self.positions.append((x1 + r1 * ca, y1, z1 + r1 * sa))
            self.normals.append(n)
            self.colors.append(color)
        for i in range(segs):
            b0 = base + i * 2
            t0 = b0 + 1
            b1 = b0 + 2
            t1 = b0 + 3
            self.indices.extend((b0, t0, t1, b0, t1, b1))
        if cap_bottom and r0 > 1e-5:
            cb = len(self.positions)
            self.positions.append((x0, y0, z0))
            self.normals.append((0.0, -1.0, 0.0))
            self.colors.append(color)
            for i in range(segs + 1):
                ang = 2.0 * math.pi * i / segs
                self.positions.append((x0 + r0 * math.cos(ang), y0, z0 + r0 * math.sin(ang)))
                self.normals.append((0.0, -1.0, 0.0))
                self.colors.append(color)
            for i in range(segs):
                self.indices.extend((cb, cb + 1 + i, cb + 2 + i))
        if cap_top and r1 > 1e-5:
            ct = len(self.positions)
            self.positions.append((x1, y1, z1))
            self.normals.append((0.0, 1.0, 0.0))
            self.colors.append(color)
            for i in range(segs + 1):
                ang = 2.0 * math.pi * i / segs
                self.positions.append((x1 + r1 * math.cos(ang), y1, z1 + r1 * math.sin(ang)))
                self.normals.append((0.0, 1.0, 0.0))
                self.colors.append(color)
            for i in range(segs):
                self.indices.extend((ct, ct + 2 + i, ct + 1 + i))

    def add_hollow_shade(self, cx, y0, cz, r0, y1, r1, wall=0.012, segs=24, color=(1.0, 1.0, 1.0)):
        """Open-ended tapered drum lamp shade with outer wall, inner wall, and top/bottom rims."""
        self.add_frustum(cx, y0, cz, r0, cx, y1, cz, r1, segs=segs, cap_bottom=False, cap_top=False, color=color)
        ir0, ir1 = max(0.01, r0 - wall), max(0.01, r1 - wall)
        dy = y1 - y0
        dr = ir0 - ir1
        slope_h = math.hypot(dy, dr) or 1.0
        ny_in = -dr / slope_h
        nr_in = -dy / slope_h
        base = len(self.positions)
        for i in range(segs + 1):
            ang = 2.0 * math.pi * i / segs
            ca, sa = math.cos(ang), math.sin(ang)
            n = _norm3(ca * nr_in, ny_in, sa * nr_in)
            self.positions.append((cx + ir0 * ca, y0, cz + ir0 * sa))
            self.normals.append(n)
            self.colors.append(color)
            self.positions.append((cx + ir1 * ca, y1, cz + ir1 * sa))
            self.normals.append(n)
            self.colors.append(color)
        for i in range(segs):
            b0 = base + i * 2
            t0 = b0 + 1
            b1 = b0 + 2
            t1 = b0 + 3
            self.indices.extend((b0, b1, t1, b0, t1, t0))
        for y, ro, ri, ny, flip in ((y0, r0, ir0, -1.0, False), (y1, r1, ir1, 1.0, True)):
            rb = len(self.positions)
            for i in range(segs + 1):
                ang = 2.0 * math.pi * i / segs
                ca, sa = math.cos(ang), math.sin(ang)
                self.positions.append((cx + ro * ca, y, cz + ro * sa))
                self.normals.append((0.0, ny, 0.0))
                self.colors.append(color)
                self.positions.append((cx + ri * ca, y, cz + ri * sa))
                self.normals.append((0.0, ny, 0.0))
                self.colors.append(color)
            for i in range(segs):
                a = rb + i * 2
                if flip:
                    self.indices.extend((a, a + 1, a + 3, a, a + 3, a + 2))
                else:
                    self.indices.extend((a, a + 2, a + 3, a, a + 3, a + 1))


def _pack_glb(materials, parts, images=()):
    """Pack multi-material MeshParts into a self-contained binary glTF 2.0 (.glb).

    images: PNG bytes embedded in the BIN chunk; texture i samples image i."""
    blob = bytearray()
    buffer_views = []
    accessors = []
    primitives = []

    def append_bytes(data, target=None):
        while len(blob) % 4:
            blob.append(0)
        offset = len(blob)
        blob.extend(data)
        bv = {'buffer': 0, 'byteOffset': offset, 'byteLength': len(data)}
        if target is not None:
            bv['target'] = target
        idx = len(buffer_views)
        buffer_views.append(bv)
        return idx

    for part in parts:
        if not part.indices:
            continue
        pos_data = struct.pack(f'<{len(part.positions) * 3}f', *(c for p in part.positions for c in p))
        nrm_data = struct.pack(f'<{len(part.normals) * 3}f', *(c for n in part.normals for c in n))
        col_data = struct.pack(f'<{len(part.colors) * 3}f', *(c for col in part.colors for c in col))
        use_u32 = len(part.positions) > 65535
        idx_fmt = 'I' if use_u32 else 'H'
        idx_type = 5125 if use_u32 else 5123
        idx_data = struct.pack(f'<{len(part.indices)}{idx_fmt}', *part.indices)
        pos_bv = append_bytes(pos_data, 34962)
        nrm_bv = append_bytes(nrm_data, 34962)
        col_bv = append_bytes(col_data, 34962)
        idx_bv = append_bytes(idx_data, 34963)
        mins = [min(p[k] for p in part.positions) for k in range(3)]
        maxs = [max(p[k] for p in part.positions) for k in range(3)]
        pos_acc = len(accessors)
        accessors.append({'bufferView': pos_bv, 'componentType': 5126, 'count': len(part.positions),
                          'type': 'VEC3', 'min': mins, 'max': maxs})
        nrm_acc = len(accessors)
        accessors.append({'bufferView': nrm_bv, 'componentType': 5126, 'count': len(part.normals), 'type': 'VEC3'})
        col_acc = len(accessors)
        accessors.append({'bufferView': col_bv, 'componentType': 5126, 'count': len(part.colors), 'type': 'VEC3'})
        idx_acc = len(accessors)
        accessors.append({'bufferView': idx_bv, 'componentType': idx_type, 'count': len(part.indices), 'type': 'SCALAR'})
        primitives.append({'attributes': {'POSITION': pos_acc, 'NORMAL': nrm_acc, 'COLOR_0': col_acc},
                           'indices': idx_acc, 'material': part.material})
        if part.uvs is not None:
            if len(part.uvs) != len(part.positions):
                raise ValueError('Each UV part needs one UV per vertex')
            uv_data = struct.pack(f'<{len(part.uvs) * 2}f', *(c for uv in part.uvs for c in uv))
            uv_bv = append_bytes(uv_data, 34962)
            primitives[-1]['attributes']['TEXCOORD_0'] = len(accessors)
            accessors.append({'bufferView': uv_bv, 'componentType': 5126, 'count': len(part.uvs), 'type': 'VEC2'})

    image_views = [append_bytes(png) for png in images]
    while len(blob) % 4:
        blob.append(0)
    doc = {
        'asset': {'version': '2.0', 'generator': 'chauffeur-demo-seed'},
        'scene': 0,
        'scenes': [{'nodes': [0]}],
        'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': primitives}],
        'materials': materials,
        'buffers': [{'byteLength': len(blob)}],
        'bufferViews': buffer_views,
        'accessors': accessors,
    }
    if image_views:
        doc['images'] = [{'bufferView': view, 'mimeType': 'image/png'} for view in image_views]
        doc['textures'] = [{'source': i} for i in range(len(image_views))]
    json_bytes = json.dumps(doc, separators=(',', ':')).encode('utf-8')
    while len(json_bytes) % 4:
        json_bytes += b' '
    total = 12 + 8 + len(json_bytes) + 8 + len(blob)
    header = struct.pack('<4sII', b'glTF', 2, total)
    json_chunk = struct.pack('<II', len(json_bytes), 0x4E4F534A) + json_bytes
    bin_chunk = struct.pack('<II', len(blob), 0x004E4942) + bytes(blob)
    return header + json_chunk + bin_chunk


def _pack_glb_nodes(materials, named_parts):
    """Pack named multi-piece groups into a binary glTF 2.0 (.glb) for collection splitting."""
    blob = bytearray()
    buffer_views = []
    accessors = []
    meshes = []
    nodes = [{'name': 'DemoCollection', 'children': []}]

    def append_bytes(data, target=None):
        while len(blob) % 4:
            blob.append(0)
        offset = len(blob)
        blob.extend(data)
        bv = {'buffer': 0, 'byteOffset': offset, 'byteLength': len(data)}
        if target is not None:
            bv['target'] = target
        idx = len(buffer_views)
        buffer_views.append(bv)
        return idx

    for piece_name, translation, parts in named_parts:
        primitives = []
        for part in parts:
            if not part.indices:
                continue
            pos_data = struct.pack(f'<{len(part.positions) * 3}f', *(c for p in part.positions for c in p))
            nrm_data = struct.pack(f'<{len(part.normals) * 3}f', *(c for n in part.normals for c in n))
            col_data = struct.pack(f'<{len(part.colors) * 3}f', *(c for col in part.colors for c in col))
            use_u32 = len(part.positions) > 65535
            idx_fmt = 'I' if use_u32 else 'H'
            idx_type = 5125 if use_u32 else 5123
            idx_data = struct.pack(f'<{len(part.indices)}{idx_fmt}', *part.indices)
            pos_bv = append_bytes(pos_data, 34962)
            nrm_bv = append_bytes(nrm_data, 34962)
            col_bv = append_bytes(col_data, 34962)
            idx_bv = append_bytes(idx_data, 34963)
            mins = [min(p[k] for p in part.positions) for k in range(3)]
            maxs = [max(p[k] for p in part.positions) for k in range(3)]
            pos_acc = len(accessors)
            accessors.append({'bufferView': pos_bv, 'componentType': 5126, 'count': len(part.positions),
                              'type': 'VEC3', 'min': mins, 'max': maxs})
            nrm_acc = len(accessors)
            accessors.append({'bufferView': nrm_bv, 'componentType': 5126, 'count': len(part.normals), 'type': 'VEC3'})
            col_acc = len(accessors)
            accessors.append({'bufferView': col_bv, 'componentType': 5126, 'count': len(part.colors), 'type': 'VEC3'})
            idx_acc = len(accessors)
            accessors.append({'bufferView': idx_bv, 'componentType': idx_type, 'count': len(part.indices), 'type': 'SCALAR'})
            primitives.append({'attributes': {'POSITION': pos_acc, 'NORMAL': nrm_acc, 'COLOR_0': col_acc},
                               'indices': idx_acc, 'material': part.material})
        mesh_index = len(meshes)
        meshes.append({'name': piece_name, 'primitives': primitives})
        node_index = len(nodes)
        node = {'name': piece_name, 'mesh': mesh_index}
        if translation:
            node['translation'] = list(translation)
        nodes.append(node)
        nodes[0]['children'].append(node_index)

    while len(blob) % 4:
        blob.append(0)
    doc = {
        'asset': {'version': '2.0', 'generator': 'chauffeur-demo-seed'},
        'scene': 0,
        'scenes': [{'nodes': [0]}],
        'nodes': nodes,
        'meshes': meshes,
        'materials': materials,
        'buffers': [{'byteLength': len(blob)}],
        'bufferViews': buffer_views,
        'accessors': accessors,
    }
    json_bytes = json.dumps(doc, separators=(',', ':')).encode('utf-8')
    while len(json_bytes) % 4:
        json_bytes += b' '
    total = 12 + 8 + len(json_bytes) + 8 + len(blob)
    header = struct.pack('<4sII', b'glTF', 2, total)
    json_chunk = struct.pack('<II', len(json_bytes), 0x4E4F534A) + json_bytes
    bin_chunk = struct.pack('<II', len(blob), 0x004E4942) + bytes(blob)
    return header + json_chunk + bin_chunk


def _pbr(rgb, roughness=0.75, metallic=0.0, emissive=None):
    mat = {'pbrMetallicRoughness': {'baseColorFactor': [*rgb, 1.0],
                                    'metallicFactor': metallic, 'roughnessFactor': roughness}}
    if emissive is not None:
        mat['emissiveFactor'] = list(emissive)
    return mat


def demo_sofa_glb():
    """Invented 3-seat mid-century sofa (~2.22 m wide x 0.90 m deep x 0.86 m tall, faces +Z)."""
    # One vertex-coloured PBR material keeps shader warm-up fast while preserving multi-tone cushions/pillows/legs.
    materials = [_pbr((1.0, 1.0, 1.0), roughness=0.84)]
    mesh = _MeshPart(0)
    body_col = (0.20, 0.34, 0.42)
    cushion_col = (0.27, 0.43, 0.51)
    pillow_col = (0.80, 0.60, 0.38)
    wood_col = (0.19, 0.11, 0.06)
    # 4 splayed tapered wooden legs
    for sx in (-1, 1):
        for sz in (-1, 1):
            mesh.add_frustum(sx * 0.98, 0.0, sz * 0.35, 0.020, sx * 0.93, 0.15, sz * 0.31, 0.032, segs=12, color=wood_col)
    # Lower base deck / plinth
    mesh.add_beveled_box(0.0, 0.215, 0.0, 2.18, 0.15, 0.84, bevel=0.035, steps=2, color=body_col)
    # Slightly reclined outer backrest shell
    mesh.add_beveled_box(0.0, 0.53, -0.34, 2.18, 0.56, 0.17, bevel=0.04, steps=2, rx=-0.10, color=body_col)
    # Left and right rounded track arms
    for sx in (-1, 1):
        mesh.add_beveled_box(sx * 1.00, 0.41, 0.03, 0.20, 0.44, 0.84, bevel=0.055, steps=2, color=body_col)
    # 3 distinct plump beveled seat cushions with visible seams
    for i in (-1, 0, 1):
        mesh.add_beveled_box(i * 0.605, 0.365, 0.085, 0.585, 0.17, 0.72, bevel=0.052, steps=2, color=cushion_col)
    # 3 distinct plump reclined back cushions
    for i in (-1, 0, 1):
        mesh.add_beveled_box(i * 0.605, 0.625, -0.19, 0.58, 0.42, 0.19, bevel=0.06, steps=2, rx=-0.14, color=cushion_col)
    # 2 angled accent throw pillows tucked into the corners
    mesh.add_beveled_box(-0.76, 0.57, 0.02, 0.36, 0.34, 0.13, bevel=0.05, steps=2, rx=-0.18, ry=0.52, color=pillow_col)
    mesh.add_beveled_box(0.76, 0.57, 0.02, 0.36, 0.34, 0.13, bevel=0.05, steps=2, rx=-0.18, ry=-0.52, color=pillow_col)
    return _pack_glb(materials, [mesh])


def demo_coffee_table_glb():
    """Invented beveled walnut coffee table (~1.26 m x 0.68 m x 0.45 m) with books and ceramic bowl."""
    materials = [_pbr((1.0, 1.0, 1.0), roughness=0.45)]
    mesh = _MeshPart(0)
    top_col = (0.38, 0.23, 0.13)
    leg_col = (0.24, 0.14, 0.08)
    bowl_col = (0.88, 0.83, 0.74)
    book1_col = (0.58, 0.23, 0.19)
    book2_col = (0.24, 0.36, 0.46)
    mesh.add_beveled_box(0.0, 0.425, 0.0, 1.26, 0.05, 0.68, bevel=0.018, steps=2, color=top_col)
    mesh.add_beveled_box(0.0, 0.382, 0.0, 1.06, 0.048, 0.50, bevel=0.008, steps=1, color=leg_col)
    mesh.add_beveled_box(0.0, 0.155, 0.0, 1.02, 0.028, 0.46, bevel=0.010, steps=1, color=top_col)
    for sx in (-1, 1):
        for sz in (-1, 1):
            mesh.add_frustum(sx * 0.56, 0.0, sz * 0.28, 0.018, sx * 0.48, 0.40, sz * 0.22, 0.028, segs=12, color=leg_col)
    mesh.add_beveled_box(-0.26, 0.466, 0.04, 0.28, 0.032, 0.21, bevel=0.006, steps=1, ry=0.14, color=book1_col)
    mesh.add_beveled_box(-0.24, 0.494, 0.03, 0.24, 0.026, 0.18, bevel=0.005, steps=1, ry=-0.10, color=book2_col)
    mesh.add_frustum(0.28, 0.450, -0.04, 0.065, 0.28, 0.525, -0.04, 0.115, segs=18, color=bowl_col)
    return _pack_glb(materials, [mesh])


def demo_armchair_glb():
    """Invented mid-century accent armchair (~0.84 m wide x 0.82 m deep x 0.86 m tall, faces +Z)."""
    materials = [_pbr((1.0, 1.0, 1.0), roughness=0.72)]
    mesh = _MeshPart(0)
    body_col = (0.60, 0.33, 0.19)
    cushion_col = (0.68, 0.40, 0.24)
    wood_col = (0.19, 0.11, 0.06)
    for sx in (-1, 1):
        for sz in (-1, 1):
            mesh.add_frustum(sx * 0.34, 0.0, sz * 0.32, 0.018, sx * 0.29, 0.18, sz * 0.27, 0.028, segs=12, color=wood_col)
    mesh.add_beveled_box(0.0, 0.235, 0.0, 0.80, 0.13, 0.76, bevel=0.032, steps=2, color=body_col)
    mesh.add_beveled_box(0.0, 0.54, -0.31, 0.78, 0.56, 0.14, bevel=0.038, steps=2, rx=-0.14, color=body_col)
    for sx in (-1, 1):
        mesh.add_beveled_box(sx * 0.35, 0.42, 0.02, 0.13, 0.40, 0.74, bevel=0.042, steps=2, color=body_col)
    mesh.add_beveled_box(0.0, 0.37, 0.07, 0.57, 0.16, 0.64, bevel=0.048, steps=2, color=cushion_col)
    mesh.add_beveled_box(0.0, 0.62, -0.17, 0.56, 0.40, 0.17, bevel=0.055, steps=2, rx=-0.16, color=cushion_col)
    return _pack_glb(materials, [mesh])


def demo_floor_lamp_glb():
    """Invented floor lamp with stepped brass base, slender pole, and glowing linen drum shade (~1.68 m tall)."""
    materials = [
        _pbr((0.24, 0.19, 0.13), roughness=0.35, metallic=0.65),  # 0: brushed antique bronze/brass
        _pbr((0.96, 0.90, 0.78), roughness=0.85, metallic=0.0,
             emissive=(0.75, 0.58, 0.32)),                        # 1: warm lit linen drum shade
    ]
    metal, shade = _MeshPart(0), _MeshPart(1)
    metal.add_frustum(0.0, 0.0, 0.0, 0.17, 0.0, 0.028, 0.0, 0.155, segs=24)
    metal.add_frustum(0.0, 0.028, 0.0, 0.085, 0.0, 0.052, 0.0, 0.042, segs=20)
    metal.add_frustum(0.0, 0.05, 0.0, 0.017, 0.0, 1.44, 0.0, 0.015, segs=16)
    metal.add_frustum(0.0, 1.38, 0.0, 0.032, 0.0, 1.48, 0.0, 0.026, segs=16)
    shade.add_hollow_shade(0.0, 1.28, 0.0, 0.24, 1.68, 0.18, wall=0.014, segs=28)
    return _pack_glb(materials, [metal, shade])


def demo_kitchen_model_glb(inches, authored):
    """Invented boxes with a dark door and bright handle; authored front is +/-X."""
    w, h, d = [v * .0254 for v in inches]
    inch = .0254
    materials = [dict(_pbr((.60, .64, .68), metallic=.4), name='Body'),
                 dict(_pbr((.06, .10, .14)), name='Front door'),
                 dict(_pbr((.85, .65, .25), metallic=.6), name='Handle')]
    body, door, handle = parts = [_MeshPart(i) for i in range(3)]
    body.add_beveled_box(0, h/2, -.75*inch, w, h, d-1.5*inch, bevel=.001, steps=1)
    door.add_beveled_box(0, h/2, d/2-1.25*inch, w-inch, h-inch, .5*inch, bevel=.001, steps=1)
    handle.add_beveled_box(w/3, h/2, d/2-.5*inch, inch, h*.6, inch, bevel=.001, steps=1)
    for part in parts:
        part.positions = [_rotate_xyz(p, 0, math.radians(authored), 0) for p in part.positions]
        part.normals = [_rotate_xyz(n, 0, math.radians(authored), 0) for n in part.normals]
    return _pack_glb(materials, parts)


def demo_furniture_glbs():
    """Return invented GLB bytes for the living room furniture pieces."""
    return {
        'sofa': ('Demo sofa', 'demo_sofa.glb', demo_sofa_glb()),
        'coffee_table': ('Demo coffee table', 'demo_coffee_table.glb', demo_coffee_table_glb()),
        'armchair': ('Demo armchair', 'demo_armchair.glb', demo_armchair_glb()),
        'floor_lamp': ('Demo floor lamp', 'demo_floor_lamp.glb', demo_floor_lamp_glb()),
    }


def _garden_bench_parts():
    """Four original materials, each kept as one glTF primitive (metres, faces +Z)."""
    materials = [
        dict(_pbr((0.78, 0.78, 0.76)), name='Seat'),
        dict(_pbr((0.12, 0.20, 0.19), roughness=0.4, metallic=0.6), name='Frame'),
        dict(_pbr((0.24, 0.46, 0.52), roughness=0.9), name='Cushion'),
        dict(_pbr((0.65, 0.87, 0.91), roughness=0.15), name='Glass', alphaMode='BLEND'),
    ]
    materials[3]['pbrMetallicRoughness']['baseColorFactor'][3] = 0.35
    seat, frame, cushion, glass = parts = [_MeshPart(i, uvs=[] if i != 1 else None) for i in range(4)]
    # Slatted seat and back leave the wood override easy to see around the cushion.
    for z in (-0.22, -0.07, 0.08, 0.23):
        seat.add_beveled_box(-0.15, 0.43, z, 1.12, 0.055, 0.12, bevel=0.012)
    for y in (0.62, 0.75, 0.88):
        seat.add_beveled_box(-0.15, y, -0.28, 1.12, 0.10, 0.05, bevel=0.012)
    for x in (-0.75, 0.45):
        for z in (-0.25, 0.25):
            frame.add_beveled_box(x, 0.21, z, 0.055, 0.42, 0.055, bevel=0.009)
        frame.add_beveled_box(x, 0.64, 0, 0.065, 0.055, 0.62, bevel=0.012)
        frame.add_beveled_box(x, 0.65, -0.28, 0.055, 0.50, 0.055, bevel=0.009)
    # Small side table shares the frame material; the top is its own translucent part.
    frame.add_beveled_box(0.63, 0.27, 0.04, 0.045, 0.54, 0.045, bevel=0.008)
    cushion.add_beveled_box(-0.15, 0.50, 0.06, 0.78, 0.09, 0.39, bevel=0.03)
    glass.add_beveled_box(0.63, 0.56, 0.04, 0.29, 0.018, 0.38, bevel=0.004)
    return materials, parts


def seed_library_plants():
    """One invented species for the opt-in Library Plants shot, in demo storage."""
    from pathlib import Path
    root = _require_demo_storage('demo plant species seed')
    from services import twin_plants, twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo plant species seed refused non-demo twin store')
    existing = next((record for record in twin_plants.catalogue(include_archived=True)['species']
                     if record['name'] == 'Demo Weeping Maple'), None)
    fields = dict(name='Demo Weeping Maple', kind='tree', season='deciduous', base='Oak Medium',
                  options={'branch': {'angle': {'1': 85}, 'force': {'direction': {'y': -1}, 'strength': 0.02}},
                           'leaves': {'count': 8, 'tint': 0xC88343}})
    record = (twin_plants.update(existing['id'], dict(fields, archived=False), 'demo') if existing
              else twin_plants.create(fields, 'demo'))
    return record['id']


def seed_bed_mix():
    """An invented 150 sq ft bed and four-row mix, only in isolated demo storage."""
    from pathlib import Path
    root = _require_demo_storage('demo bed mix seed')
    from services import twin_plant_mixes, twin_plants, twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo bed mix seed refused non-demo twin store')
    species_fields = dict(name='Demo Border Shrub', kind='shrub', season='deciduous', base='Bush 1',
                          options={'branch': {'levels': 1}, 'leaves': {'count': 10}})
    old = next((r for r in twin_plants.catalogue(include_archived=True)['species']
                if r['name'] == species_fields['name']), None)
    species = (twin_plants.update(old['id'], dict(species_fields, archived=False), 'demo') if old
               else twin_plants.create(species_fields, 'demo'))
    rows = [dict(id='r-' + digit * 8, plant=plant, height_ft=[2, 3], width_ft=[2, 3], depth_ft=[2, 3])
            for digit, plant in zip('abcd', ({'preset': 'Bush 1'}, {'preset': 'Bush 2'},
                                            {'species': species['id']}, {'preset': 'Bush 3'}))]
    fields = dict(name='Demo Border Mix', fill=.8, inset_ft=.5, rows=rows)
    old = next((r for r in twin_plant_mixes.catalogue(include_archived=True)['mixes']
                if r['name'] == fields['name']), None)
    mix = (twin_plant_mixes.update(old['id'], dict(fields, archived=False), 'demo') if old
           else twin_plant_mixes.create(fields, 'demo'))
    def place(before):
        model = copy.deepcopy(before)
        site = model.setdefault('site', {})
        bed = dict(id='demo-bed-mix', name='Demo border', polygon=[[10, -36], [25, -36], [25, -26], [10, -26]],
                   elevation=.2, height=.5, plants={'mix': mix['id'], 'seed': 1})
        site['beds'] = [b for b in site.get('beds', []) if b.get('id') != bed['id']] + [bed]
        return model
    twin_store.publish(twin_store.update_model(place, 'edit', note='demo bed planting mix'))
    return mix['id']


def seed_plant_costs():
    """A thousand invented Low-tier hand plants for the live cost card shot."""
    mix_id = seed_bed_mix()  # Includes the isolated-storage check.
    from services import twin_store
    def place(before):
        model = copy.deepcopy(before)
        site = model.setdefault('site', {})
        site['planting'] = [p for p in site.get('planting', []) if not p.get('id', '').startswith('demo-cost-')]
        site['planting'] += [dict(id=f'demo-cost-{i}', preset='Bush 1', height=2, seed=i,
                                  at=[30 + (i % 40) * .5, -40 - (i // 40) * .5]) for i in range(1000)]
        return model
    twin_store.publish(twin_store.update_model(place, 'edit', note='demo plant cost readout'))
    return mix_id


DEMO_SPECIES_PLANTING = 'demo-species-maple'
DEMO_SPECIES_BASE_PLANTING = 'demo-species-base-oak'


def seed_plant_species():
    """The invented species planted in the yard beside its unedited base, for the opt-in twin shot."""
    from services import twin_store
    species_id = seed_library_plants()
    planted = [dict(id=DEMO_SPECIES_PLANTING, kind='tree', species=species_id, preset='Oak Medium',
                    at=[10, -36], height=25, seed=1),
               dict(id=DEMO_SPECIES_BASE_PLANTING, kind='tree', preset='Oak Medium',
                    at=[34, -36], height=25, seed=1)]
    ids = {p['id'] for p in planted}

    def place(before):
        model = copy.deepcopy(before)
        site = model.setdefault('site', {})
        site['planting'] = [p for p in site.get('planting', []) if p.get('id') not in ids] + planted
        return model

    twin_store.update_model(place, 'edit', note='demo species planting')
    return species_id


def online_model_demo():
    """Pure recorded catalogue for the online shot; no account or network."""
    names = ['Demo garden bench', 'Demo floor lamp', 'Demo oak door', 'Demo casement window',
             'Demo fern planter', 'Demo reading chair', 'Demo stone vase', 'Demo wall sconce']
    return [dict(source='sketchfab' if i % 2 == 0 else 'polyhaven', source_id=f'demo-model-{i}',
                 name=name, author='Paper Kite Studio' if i % 2 == 0 else 'Cloud Workshop',
                 licence={'label': 'CC BY 4.0' if i % 2 == 0 else 'CC0',
                          'url': 'https://creativecommons.org/licenses/by/4.0/' if i % 2 == 0
                          else 'https://creativecommons.org/publicdomain/zero/1.0/'},
                 thumbnail=f'api/house/models/sources/{"sketchfab" if i % 2 == 0 else "polyhaven"}/demo-model-{i}/thumb',
                 page=f'https://{"sketchfab.com/3d-models" if i % 2 == 0 else "polyhaven.com/a"}/demo-model-{i}',
                 triangles=420000 if i == 0 else 1200 + i * 870, bytes=123456,
                 tags=[], categories=['furniture']) for i, name in enumerate(names)]


def online_model_thumbnail(index):
    """Small invented furniture silhouettes, generated locally for the demo."""
    import io
    from PIL import Image, ImageDraw
    picture = Image.new('RGB', (256, 192), '#26313b')
    draw = ImageDraw.Draw(picture)
    colour = ['#b88d62', '#e1c991', '#9a714f', '#9cc6d6', '#80ac7d', '#af957b', '#acb3c1', '#dac37e'][index % 8]
    draw.ellipse((35, 142, 225, 176), fill='#1b242d')
    if index in (0, 5):
        draw.rounded_rectangle((45, 55, 210, 119), radius=8, fill=colour)
        draw.rectangle((48, 113, 208, 135), fill=colour)
        for x in (55, 190): draw.rectangle((x, 130, x + 10, 158), fill=colour)
    elif index in (2, 3):
        draw.rectangle((77, 22, 178, 161), outline=colour, width=12)
        draw.rectangle((91, 36, 164, 147), fill=colour)
        draw.line((128, 36, 128, 147), fill='#374956', width=4)
    elif index in (1, 7):
        draw.rectangle((122, 70, 131, 154), fill=colour)
        draw.polygon([(89, 35), (164, 35), (182, 84), (71, 84)], fill=colour)
        draw.ellipse((94, 148, 160, 160), fill=colour)
    else:
        draw.polygon([(89, 103), (165, 103), (151, 160), (103, 160)], fill=colour)
        for x, y in ((80, 50), (125, 29), (162, 61)):
            draw.ellipse((x, y, x+35, y+65), fill=colour)
    out = io.BytesIO(); picture.save(out, format='PNG'); return out.getvalue()


def seed_library_model():
    """Import an invented four-part model and set one model-wide material default."""
    from pathlib import Path
    import os

    data_dir = os.environ.get('CHAUFFEUR_DATA_DIR')
    if not data_dir:
        raise RuntimeError('demo model seed requires a chauffeur_demo_ folder')
    root = Path(data_dir).resolve()
    if not root.name.startswith('chauffeur_demo_') or not root.is_dir():
        raise RuntimeError('demo model seed refused non-demo folder')
    from services import storage, twin_imports, twin_materials, twin_model_records, twin_store
    if not Path(storage.DB_PATH).resolve().is_relative_to(root):
        raise RuntimeError('demo model seed refused non-demo storage')
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo model seed refused non-demo twin store')

    label = 'Demo garden bench'
    materials, parts = _garden_bench_parts()
    if not {label, *(mat['name'] for mat in materials)} <= INVENTED_TEXT:
        raise RuntimeError('demo model text outside invented vocabulary')
    entry = twin_imports.create({'demo_garden_bench.glb': _pack_glb(materials, parts)}, label, 'furniture')
    # Mirrors model_levels.stampParts: one unique named material per primitive,
    # indexed triangles, authored UV presence, and BLEND is non-opaque.
    stamped = twin_model_records.update(entry['id'], {
        'parts': [dict(key=mat['name'], name=mat['name'], triangles=len(part.indices) // 3,
                       has_uv=part.uvs is not None, opaque=mat.get('alphaMode', 'OPAQUE') == 'OPAQUE')
                  for mat, part in zip(materials, parts)],
        'parts_version': 1,
    }, entry['revision'])
    teak = twin_materials.create({'name': 'Demo teak', 'params': {'tint': '#9a5b2e', 'roughness': 0.6}}, 'avery')
    twin_model_records.update(entry['id'], {
        'materials': {'Seat': {'material': teak['id'], 'texture': 'real'}},
    }, stamped['revision'])
    return entry['id']


def seed_library_compare():
    """Seed the invented bench with a custom Mid reducer for the Compare shot."""
    from services import twin_model_records
    from services.twin_model_parts import DEFAULT_LOD_REDUCE
    asset = seed_library_model()
    record = twin_model_records.get(asset)
    twin_model_records.update(asset, {
        'lod_reduce': [DEFAULT_LOD_REDUCE, dict(DEFAULT_LOD_REDUCE, method='merge', drift=2, doubled=True),
                       DEFAULT_LOD_REDUCE],
    }, record['revision'])
    return asset


def seed_library_anchor_rotation():
    """Invented model and selected light point for the rotation/gizmo capture."""
    asset = seed_library_model()
    from services import twin_model_records
    record = twin_model_records.get(asset)
    twin_model_records.update(asset, {'anchors': [
        dict(id='light-1', kind='light', name='Light', at=[0, .6, 0],
             rotation_deg=[25, 40, 30], share=1),
    ]}, record['revision'])
    return asset


def seed_library_default_mount():
    """Invented open-front firebox with a fire point and no authored mount."""
    from pathlib import Path
    root = _require_demo_storage('demo firebox seed')
    from services import twin_imports, twin_model_records, twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo firebox seed refused non-demo twin store')
    material = dict(_pbr((.20, .23, .25), roughness=.7), name='Body')
    body = _MeshPart(0)
    body.add_beveled_box(0, .3, -.18, .9, .6, .04, bevel=.005)
    for x in (-.43, .43):
        body.add_beveled_box(x, .3, 0, .04, .6, .4, bevel=.005)
    for y in (.02, .58):
        body.add_beveled_box(0, y, 0, .9, .04, .4, bevel=.005)
    entry = twin_imports.create({'demo_firebox.glb': _pack_glb([material], [body])}, 'Demo firebox', 'decor')
    entry = twin_imports.rename(entry['id'], entry['name'], size=[.9, .6, .4])
    twin_model_records.update(entry['id'], {'anchors': [dict(
        id='fire-1', kind='effect', effect='fire', name='Fire', at=[0, .12, .05], rotation_deg=[0, 0, 0]),
    ]}, entry['revision'])
    return entry['id']


def seed_side_firebox(*, turn=0, mount=False):
    """Invented insert authored open toward +X, with its back panel at -X."""
    from pathlib import Path
    root = _require_demo_storage('demo side firebox seed')
    from services import twin_imports, twin_model_records, twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo side firebox seed refused non-demo twin store')
    material = dict(_pbr((.20, .23, .25), roughness=.7), name='Body')
    body = _MeshPart(0)
    # The library-default-mount box, rotated so depth is X and width is Z.
    body.add_beveled_box(-.18, .3, 0, .04, .6, .9, bevel=.005)
    for z in (-.43, .43):
        body.add_beveled_box(0, .3, z, .4, .6, .04, bevel=.005)
    for y in (.02, .58):
        body.add_beveled_box(0, y, 0, .4, .04, .9, bevel=.005)
    label = 'Demo side firebox'
    if not {label, material['name'], 'Fire', 'Mount'} <= INVENTED_TEXT:
        raise RuntimeError('demo side firebox text outside invented vocabulary')
    entry = twin_imports.create({'demo_side_firebox.glb': _pack_glb([material], [body])}, label, 'decor')
    entry = twin_imports.rename(entry['id'], entry['name'], size=[.4, .6, .9])
    anchors = [dict(id='fire-1', kind='effect', effect='fire', name='Fire',
                    at=[.05, .12, 0], rotation_deg=[0, 0, 0])]
    if mount:
        anchors.append(dict(id='mount', kind='mount', name='Mount', at=[-.2, .3, 0], dir=[-1, 0, 0]))
    twin_model_records.update(entry['id'], {'fix': {'turn': turn}, 'anchors': anchors}, entry['revision'])
    return entry['id']


def seed_fireplace_model(variant):
    """Assign the side-authored insert through the same operation as the editor."""
    variants = {'turn0': (0, False), 'turn90': (270, False), 'mount': (0, True)}
    turn, mount = variants[variant]
    # +X rotated about +Y by 270 degrees becomes copy +Z, the opening's front.
    asset = seed_side_firebox(turn=turn, mount=mount)
    from services import twin_model_ops, twin_porch_fireplaces, twin_store

    def place(before):
        model = porch_fireplace_demo_model()
        porch = next(p for p in model['buildings'][0]['porches_detail'] if p['id'] == 'front-porch')
        return twin_model_ops.apply(model, dict(op='update_porch_fireplace', building='synth-house',
            porch='front-porch', fireplace=twin_porch_fireplaces.fireplace_ref(porch, 0), model=asset))[0]

    twin_store.update_model(place, 'edit', note='demo side firebox placement')
    return asset


def _hex_mosaic(x,y):
    """Eight seamless rows of invented dark hex tiles and light grout."""
    for row in range(y//32-1,y//32+2):
        for col in range(x//32-1,x//32+2):
            dx=abs(x-(col+(row%2)/2)*32);dy=abs(y-row*32)
            if max(dx,.5*dx+.75*dy)<15:
                tone=54+((row%8)*13+(col%8)*7)%25
                return (tone,tone+13,tone+19)
    return (194,193,184)


def _demo_png(size, pixel, alpha):
    """Square 8-bit PNG: colour type 6 (RGBA, alpha 255 everywhere) when alpha, else type 2 (RGB)."""
    import zlib
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    rows = b''.join(b'\x00' + b''.join(bytes(pixel(x, y)) + (b'\xff' if alpha else b'')
                                        for x in range(size)) for y in range(size))
    ihdr = struct.pack('>IIBBBBB', size, size, 8, 6 if alpha else 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')


def _slate(x, y):
    # Invented ledgestone courses: 8 px rows, staggered joints, per-stone tone.
    row, joint = y // 8, (x + (y // 8) * 11) % 21
    if y % 8 == 0 or joint == 0:
        return (52, 50, 48)
    tone = 96 + ((row * 37 + (x + row * 11) // 21 * 53) % 48)
    return (tone, tone - 6, tone - 12)


def grill_island_glb(alpha):
    """Invented outdoor grill island (1.8 x 0.92 x 0.75 m, front +Z).

    Stone cladding is alphaMode MASK on an opaque texture, as some exporters
    write it: RGB PNG when alpha is False, RGBA PNG with alpha 255 when True.
    Cabinet doors sit just inside the cladding on both ends, so ambient
    occlusion that skips the stone shows their outlines through it."""
    stone = dict(_pbr((1, 1, 1), roughness=.9), name='Stone', alphaMode='MASK')
    stone['pbrMetallicRoughness']['baseColorTexture'] = {'index': 0}
    materials = [stone, dict(_pbr((.16, .16, .17), roughness=.45, metallic=.6), name='Cabinet'),
                 dict(_pbr((.86, .84, .80), roughness=.3), name='Counter')]
    cladding, cabinet, counter = _MeshPart(0, uvs=[]), _MeshPart(1), _MeshPart(2)
    w, h, d = 1.8, .88, .75
    cladding.add_beveled_box(0, h / 2, 0, w, h, d, bevel=.005)
    for x in (-w / 2 + .03, w / 2 - .03):
        for z in (-.18, .18):
            cabinet.add_beveled_box(x, .44, z, .02, .6, .3, bevel=.004)
    for x in (-.45, .45):
        cabinet.add_beveled_box(x, .44, d / 2 + .012, .7, .62, .02, bevel=.004)
    counter.add_beveled_box(0, h + .02, 0, w + .06, .04, d + .06, bevel=.006)
    png = _demo_png(64, _slate, alpha)
    return _pack_glb(materials, [cladding, cabinet, counter], [png])


DEMO_GRILL_ISLANDS = (('demo-grill-island-rgba', 'Demo grill island RGBA', True, [12.0, -16.0]),
                      ('demo-grill-island-rgb', 'Demo grill island RGB', False, [20.0, -16.0]))


def seed_grill_islands():
    """Two invented islands side by side: the same stone saved RGBA (left) and RGB (right)."""
    from pathlib import Path
    root = _require_demo_storage('demo grill island seed')
    from services import twin_imports, twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo grill island seed refused non-demo twin store')
    placed = []
    for item_id, label, alpha, at in DEMO_GRILL_ISLANDS:
        if label not in INVENTED_TEXT:
            raise RuntimeError('demo grill island text outside invented vocabulary')
        asset = twin_imports.create({item_id + '.glb': grill_island_glb(alpha)}, label, 'furniture')['id']
        placed.append(dict(id=item_id, name=label, asset=asset, object_kind='furniture', at=list(at),
                           rotation=0, scale=1.0, casts_shadow=True))

    def place(before):
        model = copy.deepcopy(before)
        site = model.setdefault('site', {})
        ids = {p['id'] for p in placed}
        site['furniture'] = [p for p in site.get('furniture', []) if p.get('id') not in ids] + placed
        return model

    twin_store.update_model(place, 'edit', note='demo grill islands')
    return [p['asset'] for p in placed]


def furnish_demo_room():
    """Import invented GLB furniture and place them + the floor lamp fixture in Demo cottage Living."""
    from pathlib import Path
    import os

    data_dir = os.environ.get('CHAUFFEUR_DATA_DIR')
    if not data_dir:
        raise RuntimeError('demo furnish requires a chauffeur_demo_ folder')
    root = Path(data_dir).resolve()
    if not root.name.startswith('chauffeur_demo_') or not root.is_dir():
        raise RuntimeError('demo furnish refused non-demo folder')
    from services import storage, twin_imports, twin_store
    if not Path(storage.DB_PATH).resolve().is_relative_to(root):
        raise RuntimeError('demo furnish refused non-demo storage')
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo furnish refused non-demo twin store')

    glbs = demo_furniture_glbs()
    assets = {}
    for key, (label, filename, payload) in glbs.items():
        if label not in INVENTED_TEXT:
            raise RuntimeError(f'demo furniture label outside invented vocabulary: {label}')
        entry = twin_imports.create({filename: payload}, label, 'furniture')
        assets[key] = entry['id']

    # Demo cottage rm1 is [0..36] x [0..22] ft. Group furniture in the west-north living area:
    # - Floor lamp at (7.0, 17.5) ft with its point light fixture inside the drum shade at z=4.85 ft.
    # - Sofa at (13.0, 18.2) ft facing south (rotation=0) -> casts shadow east and onto north wall.
    # - Coffee table at (13.0, 12.6) ft -> sits in the bright lamp pool and casts a crisp table shadow SE.
    # - Armchair at (6.8, 11.4) ft facing ENE (rotation=115) -> lit on lamp-facing side, casts shadow S/SW.
    items = [
        {'id': 'demo-sofa', 'name': 'Demo sofa', 'asset': assets['sofa'], 'object_kind': 'furniture',
         'host': {'floor': 'rm1', 'u': 13.0 / 36.0, 'v': 18.2 / 22.0}, 'rotation': 0, 'scale': 1.0,
         'casts_shadow': True},
        {'id': 'demo-coffee-table', 'name': 'Demo coffee table', 'asset': assets['coffee_table'], 'object_kind': 'furniture',
         'host': {'floor': 'rm1', 'u': 13.0 / 36.0, 'v': 12.6 / 22.0}, 'rotation': 0, 'scale': 1.0,
         'casts_shadow': True},
        {'id': 'demo-armchair', 'name': 'Demo armchair', 'asset': assets['armchair'], 'object_kind': 'furniture',
         'host': {'floor': 'rm1', 'u': 6.8 / 36.0, 'v': 11.4 / 22.0}, 'rotation': 115, 'scale': 1.0,
         'casts_shadow': True},
        {'id': 'demo-floor-lamp', 'name': 'Demo floor lamp', 'asset': assets['floor_lamp'], 'object_kind': 'furniture',
         'host': {'floor': 'rm1', 'u': 7.0 / 36.0, 'v': 17.5 / 22.0}, 'rotation': 0, 'scale': 1.0,
         'casts_shadow': True},
    ]
    if not visible_strings(items) <= INVENTED_TEXT:
        raise RuntimeError('demo furniture items contain text outside invented vocabulary')

    lamp_fixture = {
        'id': DEMO_LAMP_FIXTURE_ID,
        'shape': 'point',
        'ref': 'floor',
        'building': 'synth-house',
        'level': 'L1',
        'at': [7.0, 17.5, 4.85],
    }

    def place(before):
        model = copy.deepcopy(before)
        main = next(b for b in model['buildings'] if b['id'] == 'synth-house')
        existing_ids = {item['id'] for item in items}
        main['items'] = [i for i in main.get('items', []) if i.get('id') not in existing_ids] + items
        fixtures = dict(model.get('light_fixtures') or {})
        fixtures[DEMO_LAMP_ENTITY] = [lamp_fixture]
        model['light_fixtures'] = fixtures
        meta = dict(model.get('light_fixtures_meta') or {})
        meta[DEMO_LAMP_ENTITY] = {'output_lm': 750}
        model['light_fixtures_meta'] = meta
        return model

    twin_store.update_model(place, 'edit', note='demo living room furniture and floor lamp')
    return assets


DEMO_LINE_FIXTURE_ID = 'fixture:5d0c2e1a-7b3f-4c6a-9e21-3a8f0b6c4d12'
# Demo patio is [6..22] x [-8..0] ft; its posts stand at x 6.5 and 21.5, y -7.5.
# One L strip under the patio ceiling, clear of the posts: a 12 ft leg along the
# front edge, then a 6.3 ft leg along the east edge back to the house wall.
DEMO_LINE_PATH = [[8.0, -6.5, 8.2], [20.0, -6.5, 8.2], [20.0, -0.2, 8.2]]


DEMO_MODEL_YARD_ID = 'demo-light-yard-bench'
DEMO_MODEL_ITEM_ID = 'demo-light-house-table'
DEMO_MODEL_SPOT_ID = 'fixture:2db4c670-56c9-4dc3-8d31-90a43bb3ac11'
DEMO_MODEL_POINT_ID = 'fixture:2db4c670-56c9-4dc3-8d31-90a43bb3ac12'
DEMO_MODEL_YARD_AT = [14.0, -14.0]
DEMO_MODEL_ITEM_AT = [13.0, 12.6]
DEMO_MODEL_MOVE_BY = [4.0, 0.0]
DEMO_MODEL_TURN_DEG = 90.0
# Authored GLB metres, +Y up: the bench's top back slat and a clear part of
# the coffee tabletop (away from its books and bowl). Imported models are
# bottom-centred by twin_library.js before their placement frame is applied.
DEMO_MODEL_BENCH_SURFACE_M = [0.35, 0.93, -0.28]
DEMO_MODEL_TABLE_SURFACE_M = [0.05, 0.45, 0.20]
DEMO_MODEL_STANDOFF_FT = 1 / 12


def seed_light_on_model():
    """Two invented model-surface lights, only in the isolated capture store."""
    root = _require_demo_storage('demo light on model seed')
    from pathlib import Path
    from services import twin_fixtures as tf, twin_imports, twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo light on model seed refused non-demo twin store')
    bench_asset = seed_library_model()
    # Reuse the coffee-table asset from seed_lamp_models, without its extra lamps.
    label, filename, payload = demo_furniture_glbs()['coffee_table']
    table_asset = twin_imports.create({filename: payload}, label, 'furniture')['id']
    bench_parts = _garden_bench_parts()[1]
    vertices = [p for part in bench_parts for p in part.positions]
    lo = [min(p[k] for p in vertices) for k in range(3)]
    hi = [max(p[k] for p in vertices) for k in range(3)]
    bench_origin = [(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2]

    def place(before):
        model = copy.deepcopy(before)
        yard = dict(id=DEMO_MODEL_YARD_ID, name='Demo garden bench', asset=bench_asset,
                    object_kind='furniture', at=list(DEMO_MODEL_YARD_AT), rotation=0,
                    scale=1.0, casts_shadow=True)
        item = dict(id=DEMO_MODEL_ITEM_ID, name=label, asset=table_asset,
                    object_kind='furniture', level='L1',
                    host=dict(floor='rm1', u=DEMO_MODEL_ITEM_AT[0] / 36, v=DEMO_MODEL_ITEM_AT[1] / 22),
                    rotation=0, scale=1.0, casts_shadow=True)
        site = model.setdefault('site', {})
        site['furniture'] = [p for p in site.get('furniture', []) if p.get('id') != yard['id']] + [yard]
        house = next(b for b in model['buildings'] if b['id'] == 'synth-house')
        house['items'] = [p for p in house.get('items', []) if p.get('id') != item['id']] + [item]
        fixtures = []
        for fid, host, surface, origin in (
                (DEMO_MODEL_SPOT_ID, dict(kind='furniture', id=yard['id']), DEMO_MODEL_BENCH_SURFACE_M, bench_origin),
                (DEMO_MODEL_POINT_ID, dict(kind='item', id=item['id'], building=house['id'], frame='piece'),
                 DEMO_MODEL_TABLE_SURFACE_M, [0, 0, 0])):
            frames = tf._anchor_frame(model, host)[1]
            x, up, z = [(v - origin[k]) / .3048 for k, v in enumerate(surface)]
            at = tf._anchor_transform([x, -z, up], frames)
            at[2] += DEMO_MODEL_STANDOFF_FT
            fixture = dict(id=fid, shape='point', ref='absolute', at=at,
                           anchor=dict(host=host, local=tf._anchor_transform(at, frames, inverse=True)))
            if fid == DEMO_MODEL_SPOT_ID:
                fixture.update(shape='spot', aim=[at[0], at[1] + 4, 0], cone_deg=50, softness=.3)
            fixtures.append(tf.validate(fixture))
        model.setdefault('light_fixtures', {})[DEMO_LAMP_ENTITY] = fixtures
        model.setdefault('light_fixtures_meta', {})[DEMO_LAMP_ENTITY] = {'output_lm': 750}
        return model

    twin_store.update_model(place, 'edit', note='demo lights anchored to yard bench and house table')



DEMO_TV_FIXTURE_ID = 'fixture:00000000-0000-4000-8000-000000000056'
DEMO_TV_AT = [12, 17, 3]


def demo_tv_glb():
    """Invented TV with a separate UV screen and an embedded colour-bar PNG."""
    import base64
    from io import BytesIO
    from PIL import Image, ImageDraw
    body, screen = _MeshPart(0), _MeshPart(1, uvs=[])
    body.add_beveled_box(0, .45, -.01, 1.4, .9, .1, bevel=.015, steps=1)
    screen.positions = [(-.64, .09, .06), (.64, .09, .06), (.64, .81, .06), (-.64, .81, .06)]
    screen.normals = [(0, 0, 1)] * 4
    screen.colors = [(1, 1, 1)] * 4
    screen.uvs = [(0, 1), (1, 1), (1, 0), (0, 0)]
    screen.indices = [0, 1, 2, 0, 2, 3]
    materials = [dict(_pbr((.025, .03, .04), roughness=.6), name='Body'),
                 dict(_pbr((1, 1, 1), roughness=.7), name='Screen')]
    materials[1]['pbrMetallicRoughness']['baseColorTexture'] = {'index': 0}
    png = Image.new('RGB', (256, 144))
    draw = ImageDraw.Draw(png)
    for i, colour in enumerate(('#ffee66', '#5ee8ed', '#75dc76', '#ee66b5', '#6489ee', '#ed665b', '#dddddd', '#182540')):
        draw.rectangle((i * 32, 0, i * 32 + 31, 143), fill=colour)
    draw.rectangle((16, 100, 239, 127), fill='#24304b')
    draw.ellipse((113, 109, 143, 119), fill='#f8e9a3')
    image = BytesIO(); png.save(image, format='PNG')
    packed = _pack_glb(materials, [body, screen])
    json_length = struct.unpack_from('<I', packed, 12)[0]
    doc = json.loads(packed[20:20 + json_length])
    doc['images'] = [{'uri': 'data:image/png;base64,' + base64.b64encode(image.getvalue()).decode('ascii')}]
    doc['textures'] = [{'sampler': 0, 'source': 0}]
    doc['samplers'] = [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 33071, 'wrapT': 33071}]
    encoded = json.dumps(doc, separators=(',', ':')).encode('utf-8')
    encoded += b' ' * (-len(encoded) % 4)
    binary_chunk = packed[20 + json_length:]
    return (struct.pack('<4sII', b'glTF', 2, 20 + len(encoded) + len(binary_chunk))
            + struct.pack('<II', len(encoded), 0x4E4F534A) + encoded + binary_chunk)


def seed_tv_glow():
    """Opt-in demo only: TV's own screen is the area anchor's glowing part."""
    root = _require_demo_storage('demo TV glow seed')
    from pathlib import Path
    from services import twin_imports, twin_model_records, twin_store
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo TV glow seed refused non-demo twin store')
    entry = twin_imports.create({'demo_tv.glb': demo_tv_glb()}, 'Demo TV', 'lamp')
    record = twin_model_records.update(entry['id'], {
        'parts': [dict(key='Body', name='Body', triangles=108, has_uv=False, opaque=True),
                  dict(key='Screen', name='Screen', triangles=2, has_uv=True, opaque=True)],
        'parts_version': 1,
    }, entry['revision'])
    twin_model_records.update(entry['id'], {'anchors': [dict(
        id='screen', kind='light', name='Screen', shape='area', at=[0, .45, .061],
        rotation_deg=[-90, 0, 0], size=[1.28, .72], glow_part='Screen', share=1)]}, record['revision'])

    def place(before):
        model = copy.deepcopy(before)
        model.setdefault('light_fixtures', {})[DEMO_LAMP_ENTITY] = [dict(
            id=DEMO_TV_FIXTURE_ID, shape='model', model=entry['id'], ref='floor',
            building='synth-house', level='L1', at=list(DEMO_TV_AT), mount_normal=[0, 0, 1])]
        model.setdefault('light_fixtures_meta', {})[DEMO_LAMP_ENTITY] = {'output_lm': 1200}
        return model
    twin_store.update_model(place, 'edit', note='demo TV own-image screen light')

def seed_editor_light_preview():
    """Four invented light shapes for the isolated editor preview capture."""
    root = _require_demo_storage('demo editor light preview seed')
    from pathlib import Path
    from services import twin_store, twin_fixtures
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo editor preview seed refused non-demo twin store')

    def place(before):
        model = copy.deepcopy(before)
        rows = []
        for index, shape in enumerate(('point', 'spot', 'line', 'area'), 61):
            f = dict(id=f'fixture:00000000-0000-4000-8000-{index:012d}', shape=shape,
                     ref='floor', building='synth-house', level='L1', share=1)
            if shape == 'line':
                f.update(path=[[8, 12, 7], [8, 18, 7], [15, 18, 7]], facing='down', width_in=.5)
            else:
                f['at'] = {'point': [10, 14, 6], 'spot': [17, 14, 7], 'area': [13, 18, 7]}[shape]
            if shape == 'spot':
                f.update(aim=[17, 17, 0], cone_deg=50, softness=.3)
            if shape == 'area':
                f.update(size_ft=[2, 2], facing='down', rotation_deg=0)
            rows.append(twin_fixtures.validate(f))
        model['light_fixtures'] = {DEMO_LAMP_ENTITY: rows}
        model['light_fixtures_meta'] = {DEMO_LAMP_ENTITY: {'output_lm': 600}}
        return model

    twin_store.update_model(place, 'edit', note='demo editor light preview shapes')


def seed_line_corner():
    """One invented L-shaped LED strip under the demo patio ceiling, on the demo floor lamp entity."""
    _require_demo_storage('demo line corner seed')
    from services import twin_store
    line_fixture = {
        'id': DEMO_LINE_FIXTURE_ID,
        'shape': 'line',
        'ref': 'floor',
        'building': 'synth-house',
        'level': 'L1',
        'path': [list(p) for p in DEMO_LINE_PATH],
        'facing': 'down',
        'width_in': 0.5,
    }

    def place(before):
        model = copy.deepcopy(before)
        fixtures = dict(model.get('light_fixtures') or {})
        fixtures[DEMO_LAMP_ENTITY] = [line_fixture]
        model['light_fixtures'] = fixtures
        meta = dict(model.get('light_fixtures_meta') or {})
        meta[DEMO_LAMP_ENTITY] = {'output_lm': 300}
        model['light_fixtures_meta'] = meta
        return model

    twin_store.update_model(place, 'edit', note='demo L-shaped patio strip light')


# Shade-match scene east of the demo patio: the view-modes oak over an invented
# concrete court. The patio (covered slab) and the house front wall under it
# give the covered and vertical shade in the same frame.
DEMO_SHADE_TREE = dict(id='demo-oak', kind='tree', preset='Oak Large', at=[30, -14], height=30, seed=7)
DEMO_SHADE_PAVING = [[22, -24], [42, -24], [42, -5], [22, -5]]


def seed_shade_match():
    """Invented oak over a concrete court beside the demo patio, for the shade-match captures."""
    _require_demo_storage('demo shade match seed')
    from services import twin_store

    def place(before):
        model = copy.deepcopy(before)
        site = model.setdefault('site', {})
        site['planting'] = [p for p in site.get('planting', []) if p.get('id') != DEMO_SHADE_TREE['id']] + [dict(DEMO_SHADE_TREE)]
        court = {'id': 'demo-shade-court', 'kind': 'walkway', 'polygon': [list(p) for p in DEMO_SHADE_PAVING],
                 'material': 'patio_concrete'}
        site['hardscape'] = [p for p in site.get('hardscape', []) if p.get('id') != court['id']] + [court]
        return model

    twin_store.update_model(place, 'edit', note='demo shade match oak and court')


def _wall_sconce_parts():
    """Invented brass and frosted-shade wall sconce (metres, +y up, bottom-centred, back at z=-0.11)."""
    materials = [
        dict(_pbr((0.36, 0.27, 0.14), roughness=0.32, metallic=0.78), name='Brass'),
        dict(_pbr((0.97, 0.92, 0.80), roughness=0.55, metallic=0.0, emissive=(0.45, 0.34, 0.18)), name='Shade'),
    ]
    brass, shade = _MeshPart(0), _MeshPart(1)
    # Backplate spans z=-0.11..-0.09, y=0.0..0.28 so bottom-centre sits at (0,0,0) with shade max z=+0.11.
    brass.add_beveled_box(0.0, 0.14, -0.10, 0.11, 0.28, 0.02, bevel=0.006, steps=2)
    # Horizontal arm from backplate to socket collar at (0, 0.14, 0.03).
    brass.add_beveled_box(0.0, 0.14, -0.035, 0.024, 0.024, 0.13, bevel=0.005, steps=1)
    # Vertical socket cup supporting the lantern shade.
    brass.add_frustum(0.0, 0.125, 0.03, 0.028, 0.0, 0.175, 0.03, 0.036, segs=18)
    # Open tapered lantern shade centred at (0, 0.17..0.41, 0.03) with max z = 0.03 + 0.08 = +0.11.
    shade.add_hollow_shade(0.0, 0.17, 0.03, 0.062, 0.41, 0.080, wall=0.010, segs=24)
    return materials, [brass, shade]


def demo_wall_sconce_glb():
    """Invented wall sconce GLB with distinct Brass and glowing Shade parts."""
    materials, parts = _wall_sconce_parts()
    return _pack_glb(materials, parts)


def _twin_lamp_parts():
    """Invented two-shade brass floor lamp parts (metres, +y up, bottom-centred, height 1.72 m)."""
    materials = [
        dict(_pbr((0.30, 0.23, 0.13), roughness=0.34, metallic=0.72), name='Brass'),
        dict(_pbr((0.97, 0.91, 0.78), roughness=0.75, metallic=0.0, emissive=(0.65, 0.48, 0.24)), name='Shade'),
    ]
    brass, shade = _MeshPart(0), _MeshPart(1)
    brass.add_frustum(0.0, 0.0, 0.0, 0.17, 0.0, 0.03, 0.0, 0.155, segs=24)
    brass.add_frustum(0.0, 0.03, 0.0, 0.065, 0.0, 0.055, 0.0, 0.034, segs=18)
    brass.add_frustum(0.0, 0.05, 0.0, 0.016, 0.0, 1.66, 0.0, 0.014, segs=16)
    brass.add_frustum(0.0, 1.66, 0.0, 0.026, 0.0, 1.72, 0.0, 0.008, segs=14)
    # Two offset horizontal arms carrying staggered glowing drum shades.
    brass.add_beveled_box(0.10, 1.16, 0.0, 0.20, 0.02, 0.02, bevel=0.004, steps=1)
    brass.add_beveled_box(-0.10, 1.42, 0.0, 0.20, 0.02, 0.02, bevel=0.004, steps=1)
    brass.add_frustum(0.20, 1.15, 0.0, 0.024, 0.20, 1.19, 0.0, 0.030, segs=16)
    brass.add_frustum(-0.20, 1.41, 0.0, 0.024, -0.20, 1.45, 0.0, 0.030, segs=16)
    shade.add_hollow_shade(0.20, 1.17, 0.0, 0.11, 1.35, 0.09, wall=0.010, segs=24)
    shade.add_hollow_shade(-0.20, 1.43, 0.0, 0.11, 1.61, 0.09, wall=0.010, segs=24)
    return materials, [brass, shade]


def demo_twin_lamp_glb():
    """Invented two-shade brass floor lamp (metres, +y up, bottom-centred, height 1.72 m)."""
    materials, parts = _twin_lamp_parts()
    return _pack_glb(materials, parts)


def demo_collection_glb():
    """Invented 4-piece lighting & decor collection GLB for Library piece splitting."""
    materials = [
        dict(_pbr((0.36, 0.27, 0.14), roughness=0.35, metallic=0.72), name='Brass'),
        dict(_pbr((0.96, 0.90, 0.78), roughness=0.72, metallic=0.0, emissive=(0.35, 0.26, 0.14)), name='Shade'),
        dict(_pbr((1.0, 1.0, 1.0), roughness=0.68, metallic=0.0), name='Body'),
    ]
    # Piece 1: Wall sconce
    sconce_brass, sconce_shade = _MeshPart(0), _MeshPart(1)
    sconce_brass.add_beveled_box(0.0, 0.14, -0.10, 0.11, 0.28, 0.02, bevel=0.006, steps=2)
    sconce_brass.add_beveled_box(0.0, 0.14, -0.035, 0.024, 0.024, 0.13, bevel=0.005, steps=1)
    sconce_shade.add_hollow_shade(0.0, 0.17, 0.03, 0.062, 0.41, 0.080, wall=0.010, segs=20)
    # Piece 2: Table lamp
    lamp_body, lamp_shade = _MeshPart(2), _MeshPart(1)
    lamp_body.add_frustum(0.0, 0.0, 0.0, 0.09, 0.0, 0.18, 0.0, 0.12, segs=18, color=(0.18, 0.46, 0.52))
    lamp_body.add_frustum(0.0, 0.18, 0.0, 0.12, 0.0, 0.34, 0.0, 0.055, segs=18, color=(0.18, 0.46, 0.52))
    lamp_shade.add_hollow_shade(0.0, 0.32, 0.0, 0.18, 0.56, 0.14, wall=0.010, segs=20)
    # Piece 3: Side table
    table = _MeshPart(2)
    table.add_frustum(0.0, 0.52, 0.0, 0.28, 0.0, 0.56, 0.0, 0.28, segs=20, color=(0.42, 0.26, 0.14))
    for sx in (-1, 1):
        for sz in (-1, 1):
            table.add_frustum(sx * 0.17, 0.0, sz * 0.17, 0.016, sx * 0.14, 0.52, sz * 0.14, 0.022, segs=10, color=(0.28, 0.17, 0.09))
    # Piece 4: Planter
    planter = _MeshPart(2)
    planter.add_frustum(0.0, 0.0, 0.0, 0.13, 0.0, 0.30, 0.0, 0.18, segs=18, color=(0.68, 0.36, 0.24))
    planter.add_beveled_box(0.0, 0.44, 0.0, 0.32, 0.28, 0.32, bevel=0.11, steps=2, color=(0.24, 0.48, 0.26))
    return _pack_glb_nodes(materials, [
        ('Wall sconce', (-1.05, 0.0, 0.0), [sconce_brass, sconce_shade]),
        ('Table lamp', (-0.35, 0.0, 0.0), [lamp_body, lamp_shade]),
        ('Side table', (0.35, 0.0, 0.0), [table]),
        ('Planter', (1.05, 0.0, 0.0), [planter]),
    ])


def seed_library_collection():
    """Import an invented 4-piece collection into the isolated demo folder."""
    from pathlib import Path
    import os

    data_dir = os.environ.get('CHAUFFEUR_DATA_DIR')
    if not data_dir:
        raise RuntimeError('demo collection seed requires a chauffeur_demo_ folder')
    root = Path(data_dir).resolve()
    if not root.name.startswith('chauffeur_demo_') or not root.is_dir():
        raise RuntimeError('demo collection seed refused non-demo folder')
    from services import storage, twin_imports, twin_store
    if not Path(storage.DB_PATH).resolve().is_relative_to(root):
        raise RuntimeError('demo collection seed refused non-demo storage')
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo collection seed refused non-demo twin store')

    label = 'Demo lighting pack'
    piece_names = ('Wall sconce', 'Table lamp', 'Side table', 'Planter')
    if not {label, *piece_names} <= INVENTED_TEXT:
        raise RuntimeError('demo collection text outside invented vocabulary')
    entry = twin_imports.create({'demo_lighting_pack.glb': demo_collection_glb()}, label, 'furniture')
    return entry['id']


def seed_lamp_models():
    """Seed a modelled wall sconce fixture and a placed lamp object with light anchors in Demo cottage."""
    from pathlib import Path
    import os

    data_dir = os.environ.get('CHAUFFEUR_DATA_DIR')
    if not data_dir:
        raise RuntimeError('demo lamp models seed requires a chauffeur_demo_ folder')
    root = Path(data_dir).resolve()
    if not root.name.startswith('chauffeur_demo_') or not root.is_dir():
        raise RuntimeError('demo lamp models seed refused non-demo folder')
    from services import storage, twin_imports, twin_model_records, twin_store
    if not Path(storage.DB_PATH).resolve().is_relative_to(root):
        raise RuntimeError('demo lamp models seed refused non-demo storage')
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo lamp models seed refused non-demo twin store')

    # Furnish the living corner with existing invented furniture so shadows and scale read clearly.
    glbs = demo_furniture_glbs()
    assets = {}
    for key in ('sofa', 'coffee_table', 'armchair'):
        label, filename, payload = glbs[key]
        if label not in INVENTED_TEXT:
            raise RuntimeError(f'demo furniture label outside invented vocabulary: {label}')
        assets[key] = twin_imports.create({filename: payload}, label, 'furniture')['id']

    sconce_materials, sconce_parts = _wall_sconce_parts()
    sconce_label = 'Demo wall sconce'
    if not {sconce_label, *(m['name'] for m in sconce_materials), 'Mount', 'Bulb'} <= INVENTED_TEXT:
        raise RuntimeError('demo wall sconce text outside invented vocabulary')
    sconce_entry = twin_imports.create(
        {'demo_wall_sconce.glb': _pack_glb(sconce_materials, sconce_parts)}, sconce_label, 'lamp')
    sconce_stamped = twin_model_records.update(sconce_entry['id'], {
        'parts': [dict(key=mat['name'], name=mat['name'], triangles=len(part.indices) // 3,
                       has_uv=part.uvs is not None, opaque=mat.get('alphaMode', 'OPAQUE') == 'OPAQUE')
                  for mat, part in zip(sconce_materials, sconce_parts)],
        'parts_version': 1,
    }, sconce_entry['revision'])
    twin_model_records.update(sconce_entry['id'], {
        'glow': ['Shade'],
        'anchors': [
            {'id': 'mount', 'kind': 'mount', 'name': 'Mount', 'at': [0.0, 0.14, -0.11], 'dir': [0.0, 0.0, -1.0]},
            {'id': 'bulb', 'kind': 'light', 'name': 'Bulb', 'at': [0.0, 0.28, 0.03], 'dir': [0.0, 1.0, 0.0], 'share': 1.0},
        ],
    }, sconce_stamped['revision'])
    assets['wall_sconce'] = sconce_entry['id']

    twin_materials, twin_parts = _twin_lamp_parts()
    twin_label = 'Demo twin lamp'
    if not {twin_label, *(m['name'] for m in twin_materials), 'Lower bulb', 'Upper bulb'} <= INVENTED_TEXT:
        raise RuntimeError('demo twin lamp text outside invented vocabulary')
    twin_entry = twin_imports.create(
        {'demo_twin_lamp.glb': _pack_glb(twin_materials, twin_parts)}, twin_label, 'lamp')
    twin_stamped = twin_model_records.update(twin_entry['id'], {
        'parts': [dict(key=mat['name'], name=mat['name'], triangles=len(part.indices) // 3,
                       has_uv=part.uvs is not None, opaque=mat.get('alphaMode', 'OPAQUE') == 'OPAQUE')
                  for mat, part in zip(twin_materials, twin_parts)],
        'parts_version': 1,
    }, twin_entry['revision'])
    twin_model_records.update(twin_entry['id'], {
        'glow': ['Shade'],
        'anchors': [
            {'id': 'lower', 'kind': 'light', 'name': 'Lower bulb', 'at': [0.20, 1.25, 0.0], 'dir': [0.0, -1.0, 0.0], 'share': 1.0},
            {'id': 'upper', 'kind': 'light', 'name': 'Upper bulb', 'at': [-0.20, 1.51, 0.0], 'dir': [0.0, -1.0, 0.0], 'share': 1.0},
        ],
    }, twin_stamped['revision'])
    assets['twin_lamp'] = twin_entry['id']

    items = [
        {'id': 'demo-sofa', 'name': 'Demo sofa', 'asset': assets['sofa'], 'object_kind': 'furniture',
         'host': {'floor': 'rm1', 'u': 13.0 / 36.0, 'v': 18.2 / 22.0}, 'rotation': 0, 'scale': 1.0,
         'casts_shadow': True},
        {'id': 'demo-coffee-table', 'name': 'Demo coffee table', 'asset': assets['coffee_table'], 'object_kind': 'furniture',
         'host': {'floor': 'rm1', 'u': 13.0 / 36.0, 'v': 12.6 / 22.0}, 'rotation': 0, 'scale': 1.0,
         'casts_shadow': True},
        {'id': 'demo-armchair', 'name': 'Demo armchair', 'asset': assets['armchair'], 'object_kind': 'furniture',
         'host': {'floor': 'rm1', 'u': 6.8 / 36.0, 'v': 11.4 / 22.0}, 'rotation': 115, 'scale': 1.0,
         'casts_shadow': True},
        {'id': 'demo-twin-lamp', 'name': 'Demo twin lamp', 'asset': assets['twin_lamp'], 'object_kind': 'lamp',
         'emissive': True, 'emissive_color': '#ffd89a',
         'host': {'floor': 'rm1', 'u': 7.5 / 36.0, 'v': 18.0 / 22.0}, 'rotation': 25, 'scale': 1.0,
         'casts_shadow': True},
    ]
    if not visible_strings(items) <= INVENTED_TEXT:
        raise RuntimeError('demo lamp models items contain text outside invented vocabulary')

    sconce_fixture = {
        'id': DEMO_SCONCE_FIXTURE_ID,
        'shape': 'model',
        'model': assets['wall_sconce'],
        'ref': 'floor',
        'building': 'synth-house',
        'level': 'L1',
        'at': [13.0, 21.75, 5.6],
        'mount_normal': [0.0, -1.0, 0.0],
        'rotation_deg': 0.0,
        'offset_ft': 0.0,
    }

    def place(before):
        model = copy.deepcopy(before)
        main = next(b for b in model['buildings'] if b['id'] == 'synth-house')
        existing_ids = {item['id'] for item in items}
        main['items'] = [i for i in main.get('items', []) if i.get('id') not in existing_ids] + items
        fixtures = dict(model.get('light_fixtures') or {})
        fixtures[DEMO_LAMP_ENTITY] = [sconce_fixture]
        model['light_fixtures'] = fixtures
        meta = dict(model.get('light_fixtures_meta') or {})
        meta[DEMO_LAMP_ENTITY] = {'output_lm': 260}
        model['light_fixtures_meta'] = meta
        return model

    twin_store.update_model(place, 'edit', note='demo modelled wall sconce and anchored lamp object')
    return assets


def seed_gizmo():
    """Seed demo furniture, modelled wall sconce, ceiling area light, yard bench and preset tree for 3D gizmo captures."""
    assets = seed_lamp_models()
    from services import twin_imports, twin_store

    bench_label = 'Demo garden bench'
    if bench_label not in INVENTED_TEXT:
        raise RuntimeError(f'demo gizmo furniture label outside invented vocabulary: {bench_label}')
    bench_entry = twin_imports.create(
        {'demo_garden_bench.glb': _pack_glb(*_garden_bench_parts())},
        bench_label, 'furniture',
    )
    assets['garden_bench'] = bench_entry['id']

    area_fixture = {
        'id': DEMO_AREA_FIXTURE_ID,
        'shape': 'area',
        'ref': 'floor',
        'building': 'synth-house',
        'level': 'L1',
        'at': [18.0, 12.0, 9.8],
        'size_ft': [4.0, 2.0],
        'facing': 'down',
        'rotation_deg': 25.0,
        'offset_ft': 0.0,
    }
    yard_bench = {
        'id': 'demo-yard-bench',
        'name': bench_label,
        'asset': assets['garden_bench'],
        'object_kind': 'furniture',
        'at': [22.0, -14.0],
        'rotation': 25.0,
        'scale': 1.0,
        'casts_shadow': True,
    }
    yard_tree = {
        'id': 'demo-yard-oak',
        'kind': 'tree',
        'preset': 'Oak Small',
        'at': [31.0, -12.0],
        'height': 10.0,
        'seed': 7,
    }

    def place(before):
        model = copy.deepcopy(before)
        fixtures = dict(model.get('light_fixtures') or {})
        existing = [f for f in fixtures.get('light.demo_moonbeam', []) if f.get('id') != DEMO_AREA_FIXTURE_ID]
        fixtures['light.demo_moonbeam'] = [*existing, area_fixture]
        model['light_fixtures'] = fixtures
        site = model.setdefault('site', {})
        site['furniture'] = [f for f in site.get('furniture', []) if f.get('id') != yard_bench['id']] + [yard_bench]
        site['planting'] = [p for p in site.get('planting', []) if p.get('id') != yard_tree['id']] + [yard_tree]
        return model

    twin_store.update_model(place, 'edit', note='demo gizmo ceiling area light, yard bench and preset tree')
    return assets


def _render_board_tile(shape, bg_rgb, label):
    """Render a crisp flat silhouette product tile as RGB JPEG bytes (offline, Pillow-only)."""
    import io
    from PIL import Image, ImageDraw, ImageFont

    size = 480
    img = Image.new('RGB', (size, size), bg_rgb)
    draw = ImageDraw.Draw(img)
    # Keep silhouette and label inside the central y=[86..394] safe band so both
    # 1:1 thumbnails and ~1.45:1 hero collage tiles (object-fit: cover) show them unclipped.
    accent = tuple(max(0, c - 18) for c in bg_rgb)
    fg = (238, 242, 248)
    label_fg = (212, 220, 234)

    if shape == 'dress':
        # Sweetheart/V-neck bodice + flared A-line midi dress silhouette
        draw.polygon([
            (208, 108), (224, 108), (240, 130), (256, 108), (272, 108),
            (288, 140), (270, 190), (318, 326), (162, 326), (210, 190), (192, 140),
        ], fill=fg)
        draw.line([(208, 192), (272, 192)], fill=accent, width=4)
    elif shape == 'top':
        # Tailored long-sleeve cardigan / blouse / cropped jacket silhouette
        draw.polygon([
            (196, 120), (222, 120), (240, 144), (258, 120), (284, 120),
            (352, 174), (334, 286), (302, 280), (300, 196), (290, 320),
            (190, 320), (180, 196), (178, 280), (146, 286), (128, 174),
        ], fill=fg)
        draw.line([(240, 144), (240, 320)], fill=accent, width=4)
    elif shape == 'skirt':
        # High-waist pleated A-line skirt silhouette
        draw.rounded_rectangle((190, 132, 290, 156), radius=6, fill=fg)
        draw.polygon([(192, 154), (288, 154), (334, 324), (146, 324)], fill=fg)
        for top_x, bot_x in ((218, 198), (240, 240), (262, 282)):
            draw.line([(top_x, 162), (bot_x, 316)], fill=accent, width=4)
    elif shape == 'tights':
        # Waistband + two sleek tapered legs
        draw.rounded_rectangle((184, 114, 296, 158), radius=10, fill=fg)
        draw.rounded_rectangle((184, 150, 228, 326), radius=14, fill=fg)
        draw.rounded_rectangle((252, 150, 296, 326), radius=14, fill=fg)
        draw.line([(190, 136), (290, 136)], fill=accent, width=4)
    elif shape == 'heels':
        # Side-profile 2-inch block heel pump silhouette
        draw.polygon([
            (132, 214), (174, 214), (200, 258), (266, 274), (350, 274),
            (358, 294), (338, 304), (248, 304), (184, 272), (166, 272),
            (166, 304), (138, 304), (138, 246), (128, 228),
        ], fill=fg)
    else:
        raise ValueError(f'unknown demo board tile shape: {shape}')

    try:
        font = ImageFont.load_default(size=22)
    except TypeError:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), label, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((size - tw) / 2, 362 - th / 2), label, fill=label_fg, font=font)

    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=86)
    return buf.getvalue()


def seed_board():
    """Seed an invented concert-outfit options board, lookups, cached tiles and Argyle DM card."""
    from pathlib import Path
    import os
    import time

    data_dir = os.environ.get('CHAUFFEUR_DATA_DIR')
    if not data_dir:
        raise RuntimeError('demo board seed requires a chauffeur_demo_ folder')
    root = Path(data_dir).resolve()
    if not root.name.startswith('chauffeur_demo_') or not root.is_dir():
        raise RuntimeError('demo board seed refused non-demo folder')
    from models.schemas import ChatMessage
    from services import boards, boards_contract as C, page_facts, projects, storage
    if not Path(storage.DB_PATH).resolve().is_relative_to(root):
        raise RuntimeError('demo board seed refused non-demo storage')

    project_title = 'Demo concert outfit'
    goal = 'Demo outfit ideas for an evening band concert'
    done_when = 'Pick one demo look'
    noun = 'looks'
    slots = [
        {'role': 'Dress or top'},
        {'role': 'Skirt or layer'},
        {'role': 'Tights'},
        {'role': 'Heels'},
    ]
    dm_intro = 'Here are three concert outfit looks to compare.'
    dm_card_body = 'I put together three concert outfit looks.'
    blocked_note = C.check_line('That store blocks automated readers.')
    search_only_id = 'lk_0000000008'
    blocked_reason = 'That store blocks automated readers.'
    # Missing fact keys per record; the board shows their labels ('shipping' reads 'Ships').
    missing_by_id = {
        'lk_0000000003': ['shipping'],
        'lk_0000000008': ['shipping'],
    }

    # 3 looks x 4 slots = 12 invented lookups; Look 1 ($148, all page-checked) is lowest so
    # summary stays "3 looks · from $148". Look 2 ($154) holds the search-only heels item.
    spec = [
        ('Look 1', 'Velvet midi dress, knit cardigan, opaque tights, block heel', [
            ('lk_0000000001', 0, 'Velvet midi dress', 'Demo Atelier', 74, 'dress', (34, 46, 66), 'MIDI DRESS',
             [{'label': 'Length', 'value': 'Midi'}]),
            ('lk_0000000002', 1, 'Knit stage cardigan', 'Demo Loom', 36, 'top', (52, 62, 74), 'CARDIGAN',
             [{'label': 'Sleeve', 'value': 'Long'}]),
            ('lk_0000000003', 2, 'Opaque black tights', 'Demo Hosiery', 12, 'tights', (49, 46, 112), 'OPAQUE TIGHTS',
             [{'label': 'Pack', 'value': '2 pairs'}]),
            ('lk_0000000004', 3, 'Block heel pump', 'Demo Footwear', 26, 'heels', (64, 62, 66), 'BLOCK HEEL',
             [{'label': 'Heel', 'value': '2 in'}, {'label': 'Width', 'value': 'Regular'}]),
        ]),
        ('Look 2', 'Pleated blouse, satin A-line skirt, sheer tights, strap heel', [
            ('lk_0000000005', 0, 'Pleated black blouse', 'Demo Studio', 38, 'top', (42, 58, 72), 'BLOUSE', []),
            ('lk_0000000006', 1, 'Satin A-line skirt', 'Demo Atelier', 54, 'skirt', (68, 44, 66), 'A-LINE SKIRT',
             [{'label': 'Length', 'value': 'Knee'}]),
            ('lk_0000000007', 2, 'Sheer concert tights', 'Demo Hosiery', 10, 'tights', (56, 48, 96), 'SHEER TIGHTS', []),
            ('lk_0000000008', 3, 'Ankle strap heel', 'Demo Emporium', 52, 'heels', (58, 56, 62), 'STRAP HEEL',
             [{'label': 'Heel', 'value': '2 in'}]),
        ]),
        ('Look 3', 'Wrap midi dress, cropped jacket, ribbed tights, low pump', [
            ('lk_0000000009', 0, 'Wrap concert dress', 'Demo Atelier', 82, 'dress', (38, 54, 58), 'WRAP DRESS', []),
            ('lk_000000000a', 1, 'Cropped crepe jacket', 'Demo Loom', 44, 'top', (46, 52, 68), 'JACKET', []),
            ('lk_000000000b', 2, 'Fleece-lined tights', 'Demo Hosiery', 14, 'tights', (44, 52, 92), 'WARM TIGHTS', []),
            ('lk_000000000c', 3, 'Low pointed pump', 'Demo Footwear', 32, 'heels', (54, 54, 58), 'LOW PUMP',
             [{'label': 'Heel', 'value': '1.5 in'}]),
        ]),
    ]

    words = {project_title, goal, done_when, noun, dm_intro, dm_card_body, blocked_note,
             'Dress', 'Dress options', 'Look 4', 'Black sheath dress, opaque tights, block heel',
             'Black sheath dress', 'SHEATH DRESS', 'Look 5', 'Navy shift dress, opaque tights, block heel',
             'Navy shift dress', 'SHIFT DRESS'}
    words.update(s['role'] for s in slots)
    for keys in missing_by_id.values():
        words.update(page_facts.LABELS[k] for k in keys)
    for opt_title, opt_note, items in spec:
        words.update((opt_title, opt_note))
        for _lid, _slot, title, store, _price, _shape, _bg, tile_label, facts in items:
            words.update((title, store, tile_label))
            for fact in facts:
                words.update((fact['label'], fact['value']))
    if not words <= INVENTED_TEXT:
        raise RuntimeError(f'demo board text outside invented vocabulary: {sorted(words - INVENTED_TEXT)}')

    actor = storage.get_member('avery') or {'id': 'avery', 'name': 'Avery', 'role': 'parent'}
    created = projects.create({
        'title': project_title,
        'goal': goal,
        'done_when': done_when,
        'owner_member_id': actor['id'],
        'audience': 'household',
    }, actor)
    if created.get('status') != 'success':
        raise RuntimeError(f'demo board project create failed: {created}')
    project = created['project']

    now = time.time()
    mission_id = storage.add_mission({
        'goal': goal,
        'origin_kind': 'manual',
        'created_by': actor['id'],
        'project_id': project['id'],
        'status': 'done',
        'summary': dm_card_body,
        'finished_at': now,
    })
    if not mission_id:
        raise RuntimeError('demo board mission create failed')

    tiles = []
    options_action = []
    for opt_title, opt_note, items in spec:
        action_items = []
        for lid, slot_idx, title, store, price, shape, bg, tile_label, facts in items:
            slug = store.lower().replace(' ', '-')
            url = f'https://demo.invalid/{slug}/{lid}'
            is_search = lid == search_only_id
            src = 'search' if is_search else 'page'
            named = page_facts.normalize([f['label'] for f in facts])
            sourced = [{'key': n['key'], 'label': n['label'], 'value': f['value'], 'source': src, 'url': url}
                       for n, f in zip(named, facts)]
            missing = list(missing_by_id.get(lid, []))
            record = {
                'id': lid,
                'mission_id': mission_id,
                'origin': 'search' if is_search else 'page',
                'url': url,
                'final_url': None if is_search else url,
                'title': title,
                'store': store,
                'image_url': None if is_search else f'https://demo.invalid/images/{lid}.jpg',
                'price': float(price),
                'currency': 'USD',
                'price_source': src,
                'available': True,
                'facts': sourced,
                'requested': [n['key'] for n in named] + missing,
                'requested_labels': {n['key']: n['label'] for n in named},
                'missing': missing,
                'checked': src,
                'check_note': blocked_reason if is_search else None,
                'find_id': None,
                'fetched_at': now,
            }
            with storage.db_lock:
                storage.lookups_table.insert(record)
            action_items.append({'slot': slot_idx, 'record': lid, 'show': [n['key'] for n in named]})
            if not is_search:
                tiles.append((lid, shape, bg, tile_label))
        options_action.append({'title': opt_title, 'note': opt_note, 'items': action_items})

    action = {
        'action': 'present',
        'title': project_title,
        'layout': 'options',
        'noun': noun,
        'slots': slots,
        'options': options_action,
        'commit': 'buy',
        'summary': dm_card_body,
    }
    fields, note = boards.build_from_present(action, storage.get_mission(mission_id))
    if note or not fields:
        raise RuntimeError(f'demo board build failed: {note}')
    board = boards.create(fields)

    # Slice 2 demo state runs through the real board writers: the poll, the Kept tray,
    # then a second round built and appended exactly as a finished Find more mission does.
    members = {mid: storage.get_member(mid) for mid in ('avery', 'pip', 'milo')}
    if not all(members.values()):
        raise RuntimeError('demo board seed needs the demo household')
    for option_index, member_id, reaction in ((0, 'avery', 'like'), (0, 'pip', 'like'), (2, 'milo', 'drop')):
        board = boards.react(board, members[member_id], board['options'][option_index]['id'], reaction,
                             board['version'])
    look1_items = board['options'][0]['items']
    for slot_index in (2, 3):  # Tights and Heels from Look 1
        slot_id = board['slots'][slot_index]['id']
        item = next(i for i in look1_items if i['slot_id'] == slot_id)
        board = boards.keep(board, members['pip'], item['id'], True, board['version'])

    round_note = 'Dress options'
    round_mission_id = storage.add_mission({
        'goal': boards.round_goal(board, round_note),
        'origin_kind': 'manual',
        'created_by': 'pip',
        'project_id': project['id'],
        'board_id': board['id'],
        'board_note': round_note,
        'board_kept_at_start': copy.deepcopy(board['keeps']),
        'status': 'done',
        'summary': round_note,
        'finished_at': now + 60,
    })
    if not round_mission_id:
        raise RuntimeError('demo board round mission create failed')
    round_spec = [
        ('Look 4', 'Black sheath dress, opaque tights, block heel',
         ('lk_000000000d', 'Black sheath dress', 118, (40, 48, 72), 'SHEATH DRESS')),
        ('Look 5', 'Navy shift dress, opaque tights, block heel',
         ('lk_000000000e', 'Navy shift dress', 126, (36, 44, 80), 'SHIFT DRESS')),
    ]
    kept_lookups = [i['lookup_id'] for i in look1_items if i['id'] in board['keeps'].values()]
    round_options = []
    for opt_title, opt_note, (lid, title, price, bg, tile_label) in round_spec:
        url = f'https://demo.invalid/demo-atelier/{lid}'
        named = page_facts.normalize(['Length'])
        with storage.db_lock:
            storage.lookups_table.insert({
                'id': lid,
                'mission_id': round_mission_id,
                'origin': 'page',
                'url': url,
                'final_url': url,
                'title': title,
                'store': 'Demo Atelier',
                'image_url': f'https://demo.invalid/images/{lid}.jpg',
                'price': float(price),
                'currency': 'USD',
                'price_source': 'page',
                'available': True,
                'facts': [{'key': named[0]['key'], 'label': named[0]['label'], 'value': 'Midi',
                           'source': 'page', 'url': url}],
                'requested': [named[0]['key']],
                'requested_labels': {named[0]['key']: named[0]['label']},
                'missing': [],
                'checked': 'page',
                'check_note': None,
                'find_id': None,
                'fetched_at': now + 60,
            })
        tiles.append((lid, 'dress', bg, tile_label))
        round_options.append({'title': opt_title, 'note': opt_note, 'items': [
            {'slot': 0, 'record': lid, 'show': [named[0]['key']]},
            {'slot': 1, 'record': kept_lookups[0], 'show': []},
            {'slot': 2, 'record': kept_lookups[1], 'show': []},
        ]})
    round_action = {
        'action': 'present',
        'title': project_title,
        'layout': 'options',
        'noun': noun,
        'slots': [{'role': 'Dress'}, {'role': 'Tights'}, {'role': 'Heels'}],
        'options': round_options,
        'commit': 'buy',
        'summary': round_note,
    }
    round_mission = storage.get_mission(round_mission_id)
    fields, note = boards.build_from_present(round_action, round_mission, board)
    if note or not fields:
        raise RuntimeError(f'demo board round build failed: {note}')
    board = boards.append_round(board['id'], fields, round_mission)

    img_dir = Path(boards.image_dir(board['id'])).resolve()
    if not img_dir.is_relative_to(root):
        raise RuntimeError('demo board image cache outside demo folder')
    img_dir.mkdir(parents=True, exist_ok=True)
    for lid, shape, bg, tile_label in tiles:
        (img_dir / f'{lid}.jpg').write_bytes(_render_board_tile(shape, bg, tile_label))

    # Post into Avery's Argyle DM without inserting a 5th member row (assert_household enforces the 4 demo humans).
    dm = storage.get_or_create_dm(storage.ARGYLE_MEMBER_ID, actor['id'])
    card = boards.card(board)
    for offset, (body, payload) in enumerate(((dm_intro, None), (dm_card_body, card))):
        msg = ChatMessage(
            channel_id=dm['id'],
            sender_member_id=storage.ARGYLE_MEMBER_ID,
            ts=now - 10 + offset,
            body=body,
            card=payload,
            refs=[{'kind': 'project', 'id': project['id']}, {'kind': 'mission', 'id': mission_id}],
        ).model_dump()
        storage.add_chat_message(msg)

    return {'project_id': project['id'], 'board_id': board['id']}


def _require_demo_storage(label='demo board seed'):
    """Refuse to write outside an isolated chauffeur_demo_ data folder."""
    from pathlib import Path
    import os
    data_dir = os.environ.get('CHAUFFEUR_DATA_DIR')
    if not data_dir:
        raise RuntimeError(f'{label} requires a chauffeur_demo_ folder')
    root = Path(data_dir).resolve()
    if not root.name.startswith('chauffeur_demo_') or not root.is_dir():
        raise RuntimeError(f'{label} refused non-demo folder')
    from services import storage
    if not Path(storage.DB_PATH).resolve().is_relative_to(root):
        raise RuntimeError(f'{label} refused non-demo storage')
    return root


def seed_board_month_cap(over_cap=True):
    """Enable Missions + synthetic demo Paid key in demo settings and set the
    real web._month_count app_state either at the monthly cap or back to 0."""
    import time
    _require_demo_storage('demo board month cap')
    from services import storage, web
    storage.patch_settings({'missions_enabled': True, 'llm_gemini_paid_api_key': DEMO_PAID_KEY})
    cap = int((storage.get_settings() or {}).get('web_research_cap') or web.DEFAULT_MONTHLY_CAP)
    month = time.strftime('%Y-%m')
    storage.set_app_state('web_research_calls', {month: cap} if over_cap else {})
    return cap


def seed_board_keeps(board_id, item_ids, member_id='avery'):
    """Apply keeps on an existing demo board exclusively via boards.keep."""
    _require_demo_storage('demo board keep')
    from services import boards, storage
    member = storage.get_member(member_id)
    board = boards.get(board_id)
    if not member or not board:
        raise RuntimeError('demo board keep needs an existing demo board and member')
    for item_id in item_ids:
        board = boards.keep(board, member, item_id, True, board['version'])
    return board


def seed_mixed_board():
    """Seed an invented mixed-shapes recital board (2 dress looks + 2 separates
    looks, commit='buy') via boards.build_from_present and boards.create."""
    from pathlib import Path
    import time

    root = _require_demo_storage('demo mixed board seed')
    from services import boards, page_facts, projects, storage

    project_title = 'Demo recital outfit'
    goal = 'Demo dress and separates looks for a recital'
    done_when = 'Pick one recital look'
    noun = 'looks'
    slots = [
        {'role': 'Dress'},
        {'role': 'Top'},
        {'role': 'Skirt'},
        {'role': 'Tights'},
        {'role': 'Shoes'},
    ]
    summary = 'I put together two dress looks and two separates looks.'

    # 2 dress looks (Dress, Tights, Shoes) + 2 separates looks (Top, Skirt, Tights, Shoes).
    # Dress look 1 totals $112 ($74 + $12 + $26) so keeping its 3 pieces yields "Your look: 3 pieces, $112".
    spec = [
        ('Dress look 1', 'Velvet midi dress, opaque tights, block heel', [
            ('lk_0000000101', 0, 'Velvet midi dress', 'Demo Atelier', 74, 'dress', (34, 46, 66), 'MIDI DRESS',
             [{'label': 'Length', 'value': 'Midi'}]),
            ('lk_0000000102', 3, 'Opaque black tights', 'Demo Hosiery', 12, 'tights', (49, 46, 112), 'OPAQUE TIGHTS',
             [{'label': 'Pack', 'value': '2 pairs'}]),
            ('lk_0000000103', 4, 'Block heel pump', 'Demo Footwear', 26, 'heels', (64, 62, 66), 'BLOCK HEEL',
             [{'label': 'Heel', 'value': '2 in'}]),
        ]),
        ('Dress look 2', 'Black sheath dress, sheer tights, low pump', [
            ('lk_0000000104', 0, 'Black sheath dress', 'Demo Atelier', 86, 'dress', (40, 48, 72), 'SHEATH DRESS',
             [{'label': 'Length', 'value': 'Knee'}]),
            ('lk_0000000105', 3, 'Sheer concert tights', 'Demo Hosiery', 14, 'tights', (60, 56, 108), 'SHEER TIGHTS', []),
            ('lk_0000000106', 4, 'Low pointed pump', 'Demo Footwear', 34, 'heels', (56, 54, 62), 'LOW PUMP',
             [{'label': 'Heel', 'value': '1.5 in'}]),
        ]),
        ('Separates look 1', 'Pleated blouse, satin A-line skirt, opaque tights, strap heel', [
            ('lk_0000000107', 1, 'Pleated black blouse', 'Demo Studio', 38, 'top', (42, 58, 72), 'BLOUSE',
             [{'label': 'Sleeve', 'value': 'Long'}]),
            ('lk_0000000108', 2, 'Satin A-line skirt', 'Demo Atelier', 54, 'skirt', (54, 44, 68), 'A-LINE SKIRT',
             [{'label': 'Length', 'value': 'Midi'}]),
            ('lk_0000000109', 3, 'Opaque black tights', 'Demo Hosiery', 12, 'tights', (49, 46, 112), 'OPAQUE TIGHTS',
             [{'label': 'Pack', 'value': '2 pairs'}]),
            ('lk_000000010a', 4, 'Ankle strap heel', 'Demo Footwear', 36, 'heels', (62, 50, 58), 'STRAP HEEL',
             [{'label': 'Heel', 'value': '2 in'}]),
        ]),
        ('Separates look 2', 'Knit cardigan, pleated midi skirt, warm tights, block heel', [
            ('lk_000000010b', 1, 'Knit stage cardigan', 'Demo Loom', 42, 'top', (52, 62, 74), 'CARDIGAN',
             [{'label': 'Sleeve', 'value': 'Long'}]),
            ('lk_000000010c', 2, 'Pleated midi skirt', 'Demo Studio', 58, 'skirt', (46, 52, 76), 'MIDI SKIRT',
             [{'label': 'Length', 'value': 'Midi'}]),
            ('lk_000000010d', 3, 'Fleece-lined tights', 'Demo Hosiery', 16, 'tights', (52, 48, 100), 'WARM TIGHTS', []),
            ('lk_000000010e', 4, 'Block heel pump', 'Demo Footwear', 26, 'heels', (64, 62, 66), 'BLOCK HEEL',
             [{'label': 'Heel', 'value': '2 in'}]),
        ]),
    ]

    words = {project_title, goal, done_when, noun, summary, *(s['role'] for s in slots)}
    for opt_title, opt_note, items in spec:
        words.update((opt_title, opt_note))
        for _lid, _slot, title, store, _price, _shape, _bg, tile_label, facts in items:
            words.update((title, store, tile_label))
            for f in facts:
                words.update((f['label'], f['value']))
    if not (words <= INVENTED_TEXT):
        raise RuntimeError(f'demo mixed board seed outside INVENTED_TEXT: {sorted(words - INVENTED_TEXT)}')

    actor = storage.get_member('avery')
    if not actor:
        raise RuntimeError('demo mixed board seed needs the demo household')
    created = projects.create({
        'title': project_title,
        'goal': goal,
        'done_when': done_when,
        'owner_member_id': actor['id'],
        'audience': 'household',
    }, actor)
    if created.get('status') != 'success':
        raise RuntimeError(f'demo mixed board project create failed: {created}')
    project = created['project']
    now = time.time()
    mission_id = storage.add_mission({
        'goal': goal,
        'origin_kind': 'manual',
        'created_by': actor['id'],
        'project_id': project['id'],
        'status': 'done',
        'summary': summary,
        'finished_at': now,
    })
    if not mission_id:
        raise RuntimeError('demo mixed board mission create failed')

    options_action = []
    tiles = []
    for opt_title, opt_note, items in spec:
        action_items = []
        for lid, slot_idx, title, store, price, shape, bg, tile_label, facts in items:
            slug = store.lower().replace(' ', '-')
            url = f'https://demo.invalid/{slug}/{lid}'
            img_url = f'https://demo.invalid/images/{lid}.jpg'
            named = page_facts.normalize([f['label'] for f in facts])
            rec_facts = []
            show_keys = []
            requested = []
            req_labels = {}
            for entry, raw in zip(named, facts):
                key = entry['key']
                rec_facts.append({'key': key, 'label': entry['label'], 'value': raw['value'],
                                  'source': 'page', 'url': url})
                show_keys.append(key)
                requested.append(key)
                req_labels[key] = entry['label']
            with storage.db_lock:
                storage.lookups_table.insert({
                    'id': lid,
                    'mission_id': mission_id,
                    'origin': 'page',
                    'url': url,
                    'final_url': url,
                    'title': title,
                    'store': store,
                    'image_url': img_url,
                    'price': float(price),
                    'currency': 'USD',
                    'price_source': 'page',
                    'available': True,
                    'facts': rec_facts,
                    'requested': requested,
                    'requested_labels': req_labels,
                    'missing': [],
                    'checked': 'page',
                    'check_note': None,
                    'find_id': None,
                    'fetched_at': now,
                })
            action_items.append({'slot': slot_idx, 'record': lid, 'show': show_keys})
            tiles.append((lid, shape, bg, tile_label))
        options_action.append({'title': opt_title, 'note': opt_note, 'items': action_items})

    action = {
        'action': 'present',
        'title': project_title,
        'layout': 'options',
        'noun': noun,
        'slots': slots,
        'options': options_action,
        'commit': 'buy',
        'summary': summary,
    }
    fields, note = boards.build_from_present(action, storage.get_mission(mission_id))
    if note or not fields:
        raise RuntimeError(f'demo mixed board build failed: {note}')
    board = boards.create(fields)

    img_dir = Path(boards.image_dir(board['id'])).resolve()
    if not img_dir.is_relative_to(root):
        raise RuntimeError('demo mixed board image cache outside demo folder')
    img_dir.mkdir(parents=True, exist_ok=True)
    for lid, shape, bg, tile_label in tiles:
        (img_dir / f'{lid}.jpg').write_bytes(_render_board_tile(shape, bg, tile_label))

    # Enable Missions + demo Paid key with month count at 0 so Find more is active.
    seed_board_month_cap(over_cap=False)

    dress_look = board['options'][0]['items']
    return {
        'project_id': project['id'],
        'board_id': board['id'],
        'separates_index': 2,
        'dress_item_id': dress_look[0]['id'],
        'tights_item_id': dress_look[1]['id'],
        'shoes_item_id': dress_look[2]['id'],
    }


def seed_study_standards(today=None):
    """Invented grade, public-link source and one supplemental study point."""
    root = _require_demo_storage('demo standards seed')
    from services import storage, standards, study_store
    from tools.demo_isolation import assert_household

    today = today or demo_morning().date()
    meta = seed_study(today)
    standards.set_grade('pip', '7', today)
    storage.update_settings({**(storage.get_settings() or {}), 'school_state': 'TN'})
    cls = next(c for c in storage.get_school_classes('pip') if c['key'] == 'course_900101')
    # Invented example codes and wording, not a claim about a real curriculum.
    rows = [dict(code='7.DEMO.1', text='Explain how water changes between vapour, cloud droplets and rain.', topic='Water cycle'),
            dict(code='7.DEMO.2', text='Describe the cloud kinds on a classroom weather chart.', topic='Cloud kinds')]
    if not {'Water cycle', *(r['text'] for r in rows)} <= INVENTED_TEXT:
        raise RuntimeError('demo standards text outside invented vocabulary')
    storage.update_school_class(cls['id'], dict(subject='Science', standards_source='link:https://curriculum.example/science-7',
        standards=rows, standards_read_at=dt.datetime.combine(today, dt.time(8), tzinfo=ZoneInfo(DEMO_TIMEZONE)).isoformat(),
        standards_grade='7', standards_status=''))
    study_store.update_unit(meta['unit_id'], {'standards': [r['code'] for r in rows]})
    material = study_store.add_standard_material(meta['unit_id'], 'pip', rows[0]['text'], today=today)
    point = study_store.add_point(meta['unit_id'], material['id'], 'Water cycle', rows[0]['text'],
        today=today, source='standard', standard_code=rows[0]['code'])
    study_store.add_section(meta['unit_id'], 'Water cycle', [rows[0]['text']], [material['id']],
        today=today, topic='Water cycle', bullet_points=[[point['id']]])
    # Keep the supplemental point in the initial viewport of the unit still.
    storage.study_sections_table.update({'seq': -1}, doc_ids=[next(r.doc_id for r in storage.study_sections_table.all()
        if r['unit_id'] == meta['unit_id'] and r['topic'] == 'Water cycle')])
    assert_household(storage, root)
    return dict(meta, class_id=cls['id'])


def seed_study_test_eve(today=None):
    """Two invented upcoming tests and a real briefing card in Avery's DM."""
    root = _require_demo_storage('demo test-eve seed')
    from models.schemas import ChatMessage, KidTask
    from services import storage, study_aids
    from tools.demo_isolation import assert_household

    today = today or demo_morning().date()
    meta = seed_study(today)
    tomorrow = (today + timedelta(days=1)).isoformat()
    storage.update_kid_task(meta['task_id'], {'due_date': tomorrow})
    storage.add_kid_task(KidTask(
        id='demo-rain-quiz', member_id='pip', source='manual', title='Rain quiz',
        due_date=tomorrow, kind='test', kind_locked=True,
        course_key=storage.get_kid_task(meta['task_id'])['course_key'], course_label='Sky science',
    ).model_dump())
    rows = study_aids.test_eve_rows(today, member_ids=['pip'])
    tests = [dict(task_id=r['task_id'], member_id=r['member_id'],
                  label=study_aids.test_eve_card_label(r),
                  action='pick_unit' if r['ready'] == 'no_aids' else 'review') for r in rows]
    dm = storage.get_or_create_dm(storage.ARGYLE_MEMBER_ID, 'avery')
    storage.add_chat_message(ChatMessage(
        channel_id=dm['id'], sender_member_id=storage.ARGYLE_MEMBER_ID,
        ts=dt.datetime.combine(today, dt.time(8, 10), tzinfo=ZoneInfo(DEMO_TIMEZONE)).timestamp(),
        body='Tests coming up\n' + '\n'.join(study_aids.test_eve_line(r) for r in rows),
        card={'kind': 'study_eve', 'tests': tests},
    ).model_dump())
    assert_household(storage, root)
    return dict(meta, channel_id=dm['id'])


def seed_study(today=None):
    """Seed an invented Sky science unit, points, cards, pool, draw and attempt for Pip."""
    root = _require_demo_storage('demo study seed')
    from models.schemas import KidTask
    from services import storage, study_aids, study_store
    from tools.demo_isolation import assert_household

    if not storage.get_member('pip'):
        raise RuntimeError('demo study seed needs the demo household')
    if today is None:
        today = demo_morning().date()
    elif isinstance(today, dt.datetime):
        today = today.date()
    elif isinstance(today, str):
        today = dt.date.fromisoformat(today)

    canvas_course_id = 900101
    canvas_module_id = 900201
    class_key = f'course_{canvas_course_id}'
    class_name = 'Sky science'
    unit_name = 'Clouds and rain'
    test_title = 'Clouds quiz'

    material_spec = [
        (1, 'Cloud kinds',
         'Cumulus clouds are fluffy white puffs. Stratus clouds form low grey layers. '
         'Cirrus clouds are high wispy ice streaks. There are 3 main cloud kinds on our chart.', -14),
        (2, 'How rain forms',
         'Sun warmth evaporates water into vapour. Rising vapour cools and condenses into cloud droplets. '
         'Heavy droplets fall as rain. Water freezes at 0 C and boils at 100 C.', -10),
        (3, 'Puddles',
         'Rain collects in puddles on flat ground. Some water soaks into soil as runoff slows. '
         'Warm sun dries a shallow puddle in 2 hours.', -6),
        (4, 'Rainbow light',
         'Sunlight bends inside falling raindrops and splits into 7 rainbow colours. '
         'You see a rainbow when the sun is behind you and rain is ahead.', 4),
    ]
    section_spec = [
        (0, 'Cloud kinds', [
            'Cumulus clouds look like fluffy white puffs.',
            'Stratus clouds spread in low grey layers.',
            'Cirrus clouds are high, wispy ice streaks.',
        ], (0, 1, 2)),
        (1, 'How rain forms', [
            'Warm sun turns water into invisible vapour.',
            'Cool air condenses vapour into cloud droplets.',
            'Heavy droplets join and fall as rain.',
        ], (3, 4, 5)),
        (3, 'Rainbow light', [
            'Sunlight splits into 7 colours inside raindrops.',
            'Look away from the sun to spot a rainbow.',
        ], (7, 8)),
    ]
    point_spec = [
        (0, 'Cloud kinds', 'Cumulus clouds look like fluffy white puffs.', 0),
        (0, 'Cloud kinds', 'Stratus clouds spread in low grey layers.', 0),
        (0, 'Cloud kinds', 'Cirrus clouds are high, wispy ice streaks.', 0),
        (1, 'How rain forms', 'Warm sun turns water into invisible vapour.', 0),
        (1, 'How rain forms', 'Cool air condenses vapour into cloud droplets.', 0),
        (1, 'How rain forms', 'Heavy droplets join and fall as rain.', 0),
        # Left off the study sheet with tries=2 so a named gap shows on the unit page.
        (2, 'Puddles', 'Runoff moves rain into puddles and streams.', 2),
        (3, 'Rainbow light', 'Sunlight splits into 7 colours inside raindrops.', 0),
        (3, 'Rainbow light', 'Look away from the sun to spot a rainbow.', 0),
    ]
    card_point_indices = (0, 1, 2, 2, 3, 4, 5, 4, 6, 6, 6, 6, 7, 8, 7)
    pool_spec = (
        (0, 0, 'recall'),
        (1, 1, 'recall'),
        (2, 3, 'recall'),
        (3, 4, 'recall'),
        (4, 5, 'recall'),
        (5, 6, 'why'),
        (6, 11, 'recall'),
        (7, 12, 'recall'),
        (8, 13, 'recall'),
    )
    draw_pool_indices = (0, 2, 3, 4, 5, 6)

    card_spec = [
        # 12 taught cards across materials 0, 1, 2 (4 choice, 4 number, 4 term)
        (0, 'Which cloud kind looks like fluffy white puffs?', {
            'kind': 'choice', 'choices': ['Stratus', 'Cumulus', 'Cirrus'],
            'correct_index': 1, 'correct': 'Cumulus',
            'why': 'Cumulus clouds have puffy white tops on fair days.'}),
        (0, 'Which clouds spread in low grey layers across the sky?', {
            'kind': 'choice', 'choices': ['Stratus', 'Cirrus', 'Cumulus'],
            'correct_index': 0, 'correct': 'Stratus',
            'why': 'Stratus clouds hang low like a grey blanket.'}),
        (0, 'What high, wispy clouds are made of tiny ice crystals?', {
            'kind': 'term', 'correct': 'Cirrus', 'accept': ['cirrus clouds'],
            'why': 'Cirrus clouds form high up where air is freezing.'}),
        (0, 'How many main cloud kinds are on our class chart?', {
            'kind': 'number', 'value': 3, 'tolerance': 0, 'correct': '3',
            'why': 'The chart lists cumulus, stratus, and cirrus.'}),
        (1, 'What turns liquid water into invisible vapour?', {
            'kind': 'term', 'correct': 'Evaporation', 'accept': ['evaporating'],
            'why': 'Warmth from the sun lifts water as vapour.'}),
        (1, 'What happens when rising vapour cools into cloud droplets?', {
            'kind': 'term', 'correct': 'Condensation', 'accept': ['condensing'],
            'why': 'Cooling vapour condenses onto tiny specks in the air.'}),
        (1, 'Why do cloud droplets finally fall as rain?', {
            'kind': 'choice', 'choices': ['They grow too heavy', 'They turn to dust', 'Wind stops blowing'],
            'correct_index': 0, 'correct': 'They grow too heavy',
            'why': 'Joined droplets become too heavy to float in the cloud.'}),
        (1, 'At what temperature in C does water freeze?', {
            'kind': 'number', 'value': 0, 'tolerance': 0, 'unit': 'C', 'correct': '0 C',
            'why': 'Liquid water freezes into ice at 0 C.'}),
        (2, 'At what temperature in C does water boil?', {
            'kind': 'number', 'value': 100, 'tolerance': 0, 'unit': 'C', 'correct': '100 C',
            'why': 'Water boils into steam at 100 C.'}),
        (2, 'Where does rain go when it soaks into soft ground?', {
            'kind': 'choice', 'choices': ['Into soil', 'Back to clouds at once', 'Into solid rock'],
            'correct_index': 0, 'correct': 'Into soil',
            'why': 'Soil absorbs rainwater between tiny grains.'}),
        (2, 'What do we call rainwater flowing across flat ground?', {
            'kind': 'term', 'correct': 'Runoff', 'accept': ['surface runoff'],
            'why': 'Runoff moves rain into puddles and streams.'}),
        (2, 'How many hours did the warm sun take to dry the test puddle?', {
            'kind': 'number', 'value': 2, 'tolerance': 0, 'unit': 'hr', 'correct': '2 hr',
            'why': 'The shallow puddle dried in 2 hours of sun.'}),
        # 3 past-the-line cards on material 3 (Rainbow light)
        (3, 'How many colours appear in a rainbow band?', {
            'kind': 'number', 'value': 7, 'tolerance': 0, 'correct': '7',
            'why': 'Raindrops split sunlight into 7 rainbow colours.'}),
        (3, 'Where is the sun when you spot a rainbow ahead?', {
            'kind': 'choice', 'choices': ['Behind you', 'Straight above', 'Under the puddle'],
            'correct_index': 0, 'correct': 'Behind you',
            'why': 'Sunlight enters raindrops from behind you.'}),
        (3, 'What bends sunlight to make a rainbow?', {
            'kind': 'term', 'correct': 'Raindrops', 'accept': ['water drops'],
            'why': 'Falling raindrops bend and split white sunlight.'}),
    ]
    words = {class_name, unit_name, test_title}
    for _pos, title, text, _unlock_offset in material_spec:
        words.update((title, text))
    for _idx, topic, text, _tries in point_spec:
        words.update((topic, text))
    for _idx, heading, bullets, _pt_indices in section_spec:
        words.add(heading)
        words.update(bullets)
    for _idx, front, ans in card_spec:
        words.add(front)
        words.add(ans['correct'])
        if ans.get('why'):
            words.add(ans['why'])
        words.update(ans.get('choices') or [])
        words.update(ans.get('accept') or [])
        if ans.get('unit'):
            words.add(ans['unit'])
    if not words <= INVENTED_TEXT:
        raise RuntimeError(f'demo study text outside invented vocabulary: {sorted(words - INVENTED_TEXT)}')

    cls = storage.ensure_school_class('pip', class_key, class_name)
    storage.update_school_class(cls['id'], {'name': class_name})

    unit = study_store.find_canvas_unit('pip', canvas_course_id, canvas_module_id)
    if unit is None:
        unit = study_store.create_unit(
            'pip', class_key, unit_name,
            canvas_course_id=canvas_course_id,
            canvas_module_id=canvas_module_id,
            position=1, today=today,
        )
    materials = []
    for pos, title, text, unlock_offset in material_spec:
        unlock_at = dt.datetime.combine(
            today + timedelta(days=unlock_offset),
            dt.time(13, 0),
            tzinfo=dt.timezone.utc,
        ).isoformat()
        meta = {
            'content_id': f'demo-page-{pos}',
            'unlock_at': unlock_at,
            'due_at': None,
            'completed': None,
            'module_position': 1,
            'drip': True,
            'gone': False,
        }
        mat, _ = study_store.upsert_canvas_material(
            unit['id'], 'pip', f'demo-item-{pos}',
            type='Page', title=title, position=pos, text=text,
            canvas_updated=unlock_at, readable=True, today=today, meta=meta,
        )
        mat = study_store.update_material(mat['id'], {'digested_hash': mat['text_hash']})
        materials.append(mat)
    study_store.update_unit(unit['id'], {'hand_line': 3})
    now = dt.datetime.combine(today, dt.time(8, 12), tzinfo=ZoneInfo(DEMO_TIMEZONE))
    line = study_aids.taught_line(unit['id'], now=now)
    if line != {'auto': 3, 'hand': 3, 'effective': 3}:
        raise RuntimeError(f'demo study taught line mismatch: {line}')
    unit = study_store.get_unit(unit['id'])

    points = []
    for mat_idx, topic, text, tries in point_spec:
        point = study_store.add_point(unit['id'], materials[mat_idx]['id'], topic, text, today=today)
        if point is None:
            raise RuntimeError(f'demo study point rejected: {text}')
        if tries:
            point = study_store.update_point(point['id'], {'tries': tries})
        points.append(point)

    for mat_idx, heading, bullets, pt_indices in section_spec:
        study_store.add_section(
            unit['id'], heading, bullets, [materials[mat_idx]['id']], today=today,
            topic=heading, bullet_points=[[points[pi]['id']] for pi in pt_indices],
        )

    cards = []
    for (mat_idx, front, ans), pt_idx in zip(card_spec, card_point_indices):
        card = study_store.add_card(
            unit['id'], materials[mat_idx]['id'], front, ans, today=today,
            point_id=points[pt_idx]['id'],
        )
        if card is None:
            raise RuntimeError(f'demo study card rejected: {front}')
        cards.append(card)

    # Known 5 (boxes 3..4, due later), Learning 4 (boxes 1..2, due today), Not started 3 (no review).
    for idx, box in enumerate((4, 3, 4, 3, 3)):
        study_store.put_review('pip', cards[idx]['id'], box=box,
                               due_on=today + timedelta(days=4), last_status='right',
                               today=today - timedelta(days=3))
    for offset, (box, status) in enumerate(((2, 'right'), (1, 'wrong'), (2, 'right'), (1, 'wrong'))):
        study_store.put_review('pip', cards[5 + offset]['id'], box=box,
                               due_on=today, last_status=status,
                               today=today - timedelta(days=1))

    task = KidTask(
        id='demo-clouds-quiz',
        member_id='pip',
        source='manual',
        title=test_title,
        due_date=(today + timedelta(days=3)).isoformat(),
        kind='test',
        kind_locked=True,
        course_key=class_key,
        course_label=class_name,
    ).model_dump()
    storage.add_kid_task(task)
    study_store.set_test_units(task['id'], [unit['id']], by_hand=True)

    pool_questions = []
    for pt_idx, card_idx, style in pool_spec:
        mat_idx, prompt, raw_ans = card_spec[card_idx]
        pq = study_store.add_question(
            unit['id'], points[pt_idx]['id'], materials[mat_idx]['id'], style, prompt, raw_ans, today=today,
        )
        if pq is None:
            raise RuntimeError(f'demo study pool question rejected: {prompt}')
        pool_questions.append(pq)

    questions = []
    for q_num, pool_idx in enumerate(draw_pool_indices, 1):
        pq = pool_questions[pool_idx]
        pt = next(p for p in points if p['id'] == pq['point_id'])
        questions.append({
            'id': f'q{q_num}',
            'pool_id': pq['id'],
            'point_id': pq['point_id'],
            'material_id': pq['material_id'],
            'topic': pt['topic'],
            'style': pq['style'],
            'prompt': pq['prompt'],
            'answer': copy.deepcopy(pq['answer']),
        })
    test = study_store.save_draw(
        task['id'], 'pip', [unit['id']], questions,
        today=today - timedelta(days=2),
    )
    attempt_at = dt.datetime.combine(today - timedelta(days=2), dt.time(16, 15))
    missed_ids = ['q4', 'q6']
    attempt = study_store.add_attempt('pip', test['id'], right=4, total=6,
                                      missed=missed_ids, pending=[], now=attempt_at)
    for q in questions:
        study_store.put_question_seen(
            'pip', q['pool_id'], q['id'] not in missed_ids,
            today=today - timedelta(days=2), attempt_id=attempt['id'],
        )

    # Confirm the seeded vocabulary matches INVENTED_TEXT via the shared collector as well.
    seeded_payload = dict(cls=cls, unit=unit, materials=materials, points=points,
                          cards=cards, pool_questions=pool_questions, task=task, test=test)
    if not visible_strings(seeded_payload) <= INVENTED_TEXT:
        raise RuntimeError('demo study seed text is outside the invented vocabulary')
    assert_household(storage, root)
    return {
        'member_id': 'pip',
        'class_key': class_key,
        'class_id': cls['id'],
        'unit_id': unit['id'],
        'task_id': task['id'],
        'test_id': test['id'],
        'attempt_id': attempt['id'],
        'first_choice_index': questions[0]['answer']['correct_index'],
    }


def argyle_home_built_demo(today=None):
    """Invented built card and kept chip for the argyle_home_built demo shot."""
    now = demo_morning()
    if today is not None:
        now = now.replace(year=today.year, month=today.month, day=today.day)
    from services import built_cards
    member_ids = {name.lower() for name in NAMES}
    built = built_cards.validate({
        'header': {
            'label': 'This week',
            'title': 'Before the moonkite trip',
            'line': 'Three open items and two afternoon rides.',
        },
        'parts': [
            {'type': 'number', 'value': '3', 'caption': 'open items left', 'bind': '0:open_count'},
            {'type': 'facts', 'rows': [
                {'label': 'Avery', 'value': '2 drives · 48 min', 'member': 'avery'},
                {'label': 'Jordan', 'value': '1 drive · 24 min', 'member': 'jordan'},
            ]},
            {'type': 'list', 'items': [
                {'text': 'Water the moonflowers', 'ref': {'kind': 'chore', 'id': 'demo-chore-0'}},
                {'text': 'Oat clouds', 'ref': {'kind': 'list_item', 'id': 'demo-item-0'}},
                {'text': 'Pack rain coats'},
            ]},
            {'type': 'times', 'rows': [
                {'time': '2:00 PM', 'title': 'Cloud orchestra'},
                {'time': '5:00 PM', 'title': 'Paper comet workshop'},
            ]},
        ],
        'buttons': [
            {'kind': 'open_card', 'label': 'Open lists', 'card': 'lists', 'params': {}},
        ],
        'sources': [{'tool': 'get_shopping_list_items', 'args': {'list_name': 'Demo pantry'}}],
    }, member_ids=member_ids, now=now)
    kept = built_cards.validate({
        'header': {
            'label': 'This week',
            'title': 'Drive hours',
            'line': 'Three family drives logged this week.',
        },
        'parts': [
            {'type': 'number', 'value': '1 h 12 m', 'caption': 'driving this week', 'bind': '0:total'},
            {'type': 'facts', 'rows': [
                {'label': 'Avery', 'value': '48 min', 'member': 'avery'},
                {'label': 'Jordan', 'value': '24 min', 'member': 'jordan'},
            ]},
        ],
        'sources': [{'tool': 'get_drive_digest', 'args': {}}],
    }, member_ids=member_ids, now=now)
    return {
        'card': built,
        'kept': kept,
        'prompt': 'What is left before the moonkite trip?',
        'beat': 'Here is your check before the moonkite trip.',
    }


def seed_argyle_ideas_settings():
    from services import storage
    _require_demo_storage('Argyle ideas settings seed')
    storage.update_settings({**storage.get_settings(), 'fun_offers_enabled': True,
                             'fun_offers_per_week': 3, 'fun_memories_enabled': True})


DEMO_MEMORY_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="780" height="480" viewBox="0 0 780 480">'
    '<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
    '<stop offset="0%" stop-color="#cfe2f2"/><stop offset="65%" stop-color="#f5e6cf"/>'
    '<stop offset="100%" stop-color="#f7d8b5"/></linearGradient></defs>'
    '<rect width="780" height="480" fill="url(#sky)"/>'
    '<circle cx="620" cy="108" r="44" fill="#fbe094"/>'
    '<path d="M0 320 Q180 250 380 300 T780 280 L780 480 L0 480 Z" fill="#89ad78"/>'
    '<path d="M0 370 Q240 310 520 355 T780 340 L780 480 L0 480 Z" fill="#6d945f"/>'
    '<path d="M230 160 L272 118 L314 160 L272 214 Z" fill="#d96b43"/>'
    '<path d="M272 118 L272 214 M230 160 L314 160" stroke="#fff6e8" stroke-width="3"/>'
    '<path d="M272 214 Q256 265 292 315 T248 405" fill="none" stroke="#5a4b3c" stroke-width="2.5" stroke-dasharray="6 5"/>'
    '<path d="M445 190 L476 160 L507 190 L476 230 Z" fill="#3b7d8c"/>'
    '<path d="M476 160 L476 230 M445 190 L507 190" stroke="#eef7f9" stroke-width="2.5"/>'
    '<path d="M476 230 Q494 275 466 320 T500 390" fill="none" stroke="#5a4b3c" stroke-width="2" stroke-dasharray="5 5"/>'
    '</svg>'
)


def argyle_home_suggestions_demo(today=None):
    """Invented Argyle home suggestion fixtures (idea offer, memory, celebration, follow-up)."""
    today = today or demo_morning().date()
    samples = {
        'argyle-home-offer': {
            'suggestion': {
                'id': 'demo-offer-1', 'kind': 'idea', 'lead': True,
                'line': 'Saturday looks open from 10:30 AM. How about Fly kites at Pretend Meadow?',
                'title': '', 'text': '',
                'card': {'card': 'fun', 'params': {'batch': 'demo-offer-batch', 'idea': 'demo-offer-idea-1'}},
                'image': None, 'open': None, 'choices': [],
            },
            'fun': {
                'ideas': [{
                    'id': 'demo-offer-idea-1', 'batch': 'demo-offer-batch',
                    'title': 'Fly kites at Pretend Meadow', 'kind': 'nearby',
                    'minutes': 60, 'minutes_label': '1 h',
                    'why': 'Breezy open lawn with room to run.',
                    'fits': "Dry until 2:00 PM. You're all free from 10:30 AM.",
                    'place': {'name': 'Pretend Meadow', 'short_address': '12 Cloudway, Demo Town',
                              'distance': '1.4 mi', 'address': '12 Cloudway, Demo Town'},
                    'window': {'date': today.isoformat(), 'start': '10:30', 'end': '11:30',
                               'label': '10:30 AM to 11:30 AM'},
                    'people': [{'id': 'avery', 'name': 'Avery'}, {'id': 'jordan', 'name': 'Jordan'},
                               {'id': 'pip', 'name': 'Pip'}, {'id': 'milo', 'name': 'Milo'}],
                    'source': None, 'check': 'Check opening hours before you go.',
                    'state': 'offered', 'mine': False, 'can_plan': 'add',
                }],
                'saved': [], 'planned': [], 'web': True,
            },
        },
        'argyle-home-memory': {
            'suggestion': {
                'id': 'demo-memory-1', 'kind': 'memory', 'lead': True,
                'line': '2 years ago this week: Autumn kite festival.',
                'title': 'Autumn kite festival',
                'text': 'Clear afternoon at Pretend Meadow with paper comets.',
                'card': None,
                'image': 'api/moments/demo-memory-1/media',
                'open': {'channel_id': 'demo-memory-ch', 'message_id': 'demo-memory-1'},
                'choices': [],
            },
            'image_svg': DEMO_MEMORY_SVG,
        },
        'argyle-home-celebration': {
            'suggestion': {
                'id': 'demo-celebration-1', 'kind': 'celebration', 'lead': True,
                'line': 'Well done, Pip.',
                'title': 'Finished the moonkite glider',
                'text': 'Pip reached a milestone.',
                'card': None, 'image': None, 'open': None, 'choices': [],
            },
        },
        'argyle-home-followup': {
            'suggestion': {
                'id': 'after:demo-fun-p1', 'kind': 'followup', 'lead': True,
                'line': 'How was Moonkite meadow picnic?',
                'title': '', 'text': '',
                'card': None, 'image': None, 'open': None,
                'choices': [
                    {'id': 'loved', 'label': 'Loved it'},
                    {'id': 'fine', 'label': 'Fine'},
                    {'id': 'not_again', 'label': 'Not again'},
                ],
            },
        },
    }
    if not visible_strings(samples) <= INVENTED_TEXT:
        raise RuntimeError('argyle home suggestions demo text is outside the invented vocabulary')
    return samples


def seed_argyle_home_built(today=None):
    """Seed one kept card for Avery and return the built card demo fixture."""
    from services import storage
    sample = argyle_home_built_demo(today)
    if not visible_strings(sample) <= INVENTED_TEXT:
        raise RuntimeError('argyle_home_built demo seed text is outside the invented vocabulary')
    storage.add_kept_card('avery', sample['kept'])
    return sample


def argyle_home_offer_demo(today=None):
    """Invented reply card with an offer button for the argyle_home_offer demo shot."""
    from services import app_cards, card_talk
    card = app_cards.message_card('day', {'date': 'today'})
    card['offer'] = card_talk.validate_offer({
        'label': 'Ask Jordan to cover it?',
        'action_type': 'ask_deal',
        'summary': 'Ask Jordan to cover Moonkite team practice',
        'payload': {'event_id': 'demo-0-0'},
    })
    return {
        'card': card['card'],
        'params': card['params'],
        'title': card['title'],
        'offer': card['offer'],
        'message_id': 'demo-offer-msg-1',
        'prompt': 'Can Jordan take Moonkite practice?',
        'beat': 'Jordan is free at 9:00 AM and can cover the ride to Pretend Meadow.',
    }


def seed_argyle_home_offer(today=None):
    """Validate and return the reply card offer fixture for argyle_home_offer."""
    sample = argyle_home_offer_demo(today)
    if not visible_strings(sample) <= INVENTED_TEXT:
        raise RuntimeError('argyle_home_offer demo seed text is outside the invented vocabulary')
    return sample


def argyle_phone_action_demo(today=None):
    """Invented phone handoff built by the production URL builder."""
    from services import phone_actions
    action = phone_actions.build('route', 'Pretend Meadow', {'nav_app': 'waze'})
    card = argyle_rich_parts_demo()['argyle-rich-map']['card']
    # The live reply path merges Directions from the device action into the card.
    card['parts'][0]['data'].pop('directions', None)
    prompt = 'Navigate to Moonkite team practice'
    sample = {'prompt': prompt, 'user': {'id': 'demo-phone-user', 'sender_member_id': 'avery', 'body': prompt},
              'reply': {'id': 'demo-phone-reply', 'sender_member_id': 'argyle',
                        'body': action['label'] + ' is ready.', 'device_action': action, 'card': card}}
    if not visible_strings(sample) <= INVENTED_TEXT:
        raise RuntimeError('phone action demo text is outside the invented vocabulary')
    return sample







def seed_argyle_project_card():
    """The named project/board card uses the existing invented board seed."""
    return {'card': 'projects', 'params': seed_board()}


def seed_house_watch(fake=None):
    """Eight invented checks and a garage question, only in demo storage."""
    import os
    import time
    from pathlib import Path
    from services import storage
    root = Path(os.environ.get('CHAUFFEUR_DATA_DIR', '')).resolve()
    if (not root.name.startswith('chauffeur_demo_') or not root.is_dir()
            or not Path(storage.DB_PATH).resolve().is_relative_to(root)):
        raise RuntimeError('house-watch seed requires isolated demo storage')
    if not storage.get_member('avery'):
        raise RuntimeError('house-watch seed needs the demo household')
    now = time.time()
    storage.patch_settings(dict(house_watch_enabled=True, house_watch_started=True,
        house_watch_sensitivity='high', house_watch_quiet_start='22:00', house_watch_quiet_end='06:00'))
    storage.set_app_state('house.finder.automatic', {'light.demo_driveway_spotlight':
        dict(reason='away',times=14,usual_minutes=3,ts=now,phones_only=True)})
    places = [('garage','Demo garage','presence'),('pool','Demo pool house','motion'),('porch','Demo porch','camera')]
    devices = []
    devices.append(dict(id='demo-driveway-camera',name='Driveway camera spotlight',area_id='demo-watch-porch',entities=[
        ('light.demo_driveway_spotlight','off',dict(friendly_name='Driveway camera spotlight')),
        ('camera.demo_driveway','idle',dict(friendly_name='Driveway camera'))]))
    for key, name, kind in places:
        eid = 'binary_sensor.demo_'+key+'_presence'
        source_kind = 'motion' if kind=='camera' else kind
        storage.save_house_place(dict(id='demo-'+key,name=name,outdoor=key=='porch',by_person=False,
            sources=[dict(entity_id=eid,kind=source_kind)], signs=[],proven=[eid]))
        entities = [(eid,'off',dict(device_class='occupancy' if kind=='presence' else 'motion',friendly_name=name+' detector'))]
        if kind=='camera': entities.append(('camera.demo_house_porch','idle',dict(friendly_name='Demo porch camera')))
        devices.append(dict(id='demo-watch-'+key,name=name,area_id='demo-watch-'+key,entities=entities))
    specs = [('garage','Demo garage left open','urgent','ask','cover','open','cover.close_cover'),
        ('pool-lamp','Demo pool house lamp','important','ask','light','on','light.turn_off'),
        ('porch-lamp','Demo porch lamp','minor','always','light','on','light.turn_off'),
        ('fan','Demo pool house fan','minor','off','fan','on','fan.turn_off'),
        ('window','Demo garage window','important','ask','binary_sensor','on',None),
        ('leak','Demo pool house leak','urgent','ask','binary_sensor','off',None),
        ('lock','Demo porch lock','urgent','ask','lock','locked','lock.lock'),
        ('speaker','Demo pool house speaker','minor','ask','media_player','playing','media_player.media_pause')]
    for i,(key,title,importance,mode,domain,state,service) in enumerate(specs):
        eid=domain+'.demo_watch_'+key.replace('-','_')
        condition=dict(type='state',entity_id=eid,states=['open' if domain=='cover' else 'unlocked' if domain=='lock' else 'on' if key=='leak' else state])
        conditions=[condition]
        if service: conditions.append(dict(type='nobody_home'))
        replay=dict(status='frequent' if mode=='off' else 'ready',days=12,asks_count=10 if mode=='off' else 2,
            asks_days=10 if mode=='off' else 2, asks=[dict(at=dt.datetime.fromtimestamp(now-86400).astimezone().isoformat())],
            reason='Would have asked too often.' if mode=='off' else None)
        storage.save_house_check(dict(id='demo-watch-'+key,title=title,question='Every phone I can see is out. Close the Demo garage?' if key=='garage' else title+' needs attention.',
            why='The Demo garage has been open for six minutes.' if key=='garage' else 'An invented house check.',
            conditions=conditions,for_minutes=6,importance=importance,mode=mode,new=key=='window',
            source='hazard' if key=='leak' else 'model',action=dict(entity_id=eid,service=service,data={}) if service else None,
            replay=replay,always_by='avery' if mode=='always' else None))
        device_name=title.removesuffix(' left open')
        attrs=dict(friendly_name=device_name)
        if domain=='cover': attrs['device_class']='garage'
        if key=='leak': attrs['device_class']='moisture'
        if key=='window': attrs['device_class']='window'
        devices.append(dict(id='demo-watch-device-'+key,name=device_name,area_id='demo-watch-garage' if key=='garage' else 'demo-watch-pool',entities=[(eid,state,attrs)]))
    for i,(answer,member,auto) in enumerate([('do','avery',False),('not_now','jordan',False),('always','avery',True)]):
        storage.save_house_ask(dict(id='demo-watch-past-'+str(i),check_id='demo-watch-garage',opened_ts=now-(i+1)*86400,
            answered_ts=now-(i+1)*86400+20,state='answered',answer=answer,answered_by=member,auto=auto,
            recipients=['avery','jordan'],text='Demo garage was open.',device_name='Demo garage',
            result='Demo garage is confirmed closed.' if answer!='not_now' else 'Quiet until this situation ends.'))
    aid='demo-watch-garage-open'
    storage.save_house_ask(dict(id=aid,check_id='demo-watch-garage',opened_ts=now-60,state='open',
        recipients=['avery','jordan'],text='Every phone I can see is out and the Demo garage has been open six minutes. Close it?',device_name='Demo garage'))
    storage.update_house_check('demo-watch-garage',dict(episode=aid))
    if fake is not None:
        for key,name,_ in places:
            fake.areas.append(dict(area_id='demo-watch-'+key,name=name))
        fake.devices.extend(devices)
        for d in devices:
            for eid,state,attrs in d['entities']:
                fake.states[eid]=dict(entity_id=eid,state=state,attributes=attrs,last_changed=dt.datetime.fromtimestamp(now-3600).astimezone().isoformat())
    return dict(ask_id=aid,check_id='demo-watch-garage')


def seed_house_habits(fake=None):
    """Invented habit offer; reuse the house shot's isolated database guard."""
    from services import storage, house_checks
    import os
    from pathlib import Path
    root=Path(os.environ.get('CHAUFFEUR_DATA_DIR','')).resolve()
    if not root.name.startswith('chauffeur_demo_') or not Path(storage.DB_PATH).resolve().is_relative_to(root):
        raise RuntimeError('habits seed requires isolated demo storage')
    eid='light.demo_quill_porch'
    c=house_checks.validate(dict(title='Turn off the Quill porch light at 23:10',question='Turn it off now?',why='Done by hand on 18 of 21 days.',importance='minor',conditions=[dict(type='state',entity_id=eid,states=['on']),dict(type='between',start='23:10',end='01:10')],for_minutes=0,action=dict(entity_id=eid,service='light.turn_off',data={})),{eid:{}})
    storage.save_house_check(dict(c,id='demo-habit-quill',source='habit',mode='ask',new=True,retired=False,habit=dict(days_done=18,days_counted=21,around='23:00',span_minutes=20),replay=dict(status='frequent',days=21,asks_count=18,asks=[])))
    car='binary_sensor.demo_quill_plugged'
    drive=house_checks.validate(dict(title='Quill car is not plugged in',question='Plug the Quill car in?',why='There is an early drive the next morning.',importance='important',conditions=[dict(type='state',entity_id=car,states=['off']),dict(type='between',start='21:00',end='04:00'),dict(type='first_drive_before',time='07:30')],for_minutes=0,action=None),{car:{}})
    storage.save_house_check(dict(drive,id='demo-drive-quill',source='model',mode='ask',new=True,retired=False,replay=dict(status='ready',days=10,true_days=10,tested_days=10,asks_count=1,asks=[],drives_assumed=True,reason='It asks only before a drive.')))
    if fake is not None:
        fake.states[car]=dict(entity_id=car,state='off',attributes=dict(friendly_name='Quill car plugged in'))
        fake.devices.append(dict(id='demo-drive-quill-device',name='Quill car plugged in',area_id='demo-watch-porch',entities=[(car,'off',dict(friendly_name='Quill car plugged in'))]))
        fake.states[eid]=dict(entity_id=eid,state='on',attributes=dict(friendly_name='Quill porch light'))
        fake.devices.append(dict(id='demo-habit-quill-device',name='Quill porch light',area_id='demo-watch-porch',entities=[(eid,'on',dict(friendly_name='Quill porch light'))]))


def seed_argyle_waiting(shot):
    """Invented waiting/finished state, only in the isolated capture database."""
    import os
    import time
    from pathlib import Path
    from services import boards, projects, situations, storage
    root = Path(os.environ.get('CHAUFFEUR_DATA_DIR', '')).resolve()
    if (not root.name.startswith('chauffeur_demo_') or not root.is_dir()
            or not Path(storage.DB_PATH).resolve().is_relative_to(root)):
        raise RuntimeError('waiting-card seed requires isolated demo storage')
    if shot not in ('argyle-home-mission-ask', 'argyle-home-board-ready'):
        raise ValueError('Unknown waiting shot')
    actor = storage.get_member('avery')
    if not actor:
        raise RuntimeError('waiting-card seed needs the demo household')
    created = projects.create({'title': 'Demo dinner out', 'goal': 'Demo dinner out',
        'done_when': 'Pick a demo restaurant', 'owner_member_id': actor['id'], 'audience': 'household'}, actor)
    if created.get('status') != 'success':
        raise RuntimeError('Could not seed the demo dinner project')
    project = created['project']
    waiting = shot == 'argyle-home-mission-ask'
    mid = storage.add_mission({'goal': 'Demo dinner out', 'created_by': actor['id'],
        'origin_kind': 'manual', 'project_id': project['id'], 'tier': 'mission',
        'status': 'waiting_user' if waiting else 'done'})
    if waiting:
        storage.update_mission(mid, {'plan': {'state': 'proposed', 'rev': 1, 'questions': [],
            'stages': [{'id': 'demo-restaurants', 'title': 'Find demo restaurants', 'kind': 'work',
                        'goal': 'Demo dinner out', 'state': 'pending', 'makes': ['Demo restaurant options']}],
            'steps': []}})
        storage.add_mission_step(mid, {'kind': 'ask', 'name': 'plan',
                                      'result_json': {'question': 'Does this plan look good?'}})
        return {'situations': [situations.view('mission', mid, actor)], 'ready_boards': []}
    options = []
    for i, title in enumerate(('Demo Moonflower Cafe', 'Demo Starfruit Kitchen')):
        lid = f'lk_d00d00000{i}'
        storage.lookups_table.insert({'id': lid, 'mission_id': mid, 'origin': 'search',
            'title': title, 'store': title, 'url': f'https://demo.invalid/dinner/{i}',
            'final_url': None, 'image_url': None, 'price': None, 'currency': 'USD',
            'available': None, 'facts': [], 'checked': 'search', 'requested': []})
        options.append({'title': title, 'items': [{'slot': 0, 'lookup': lid, 'facts': []}]})
    fields, error = boards.build_from_present({'title': 'Demo dinner out', 'layout': 'options',
        'noun': 'restaurants', 'slots': [{'role': 'Restaurant'}], 'options': options,
        'commit': 'none'}, storage.get_mission(mid))
    if error:
        raise RuntimeError(error)
    board = boards.create(fields, search_finished=True)
    storage.update_mission(mid, {'board_id': board['id']})
    storage.set_app_state('argyle_home:avery', {'last_opened_at': time.time()-60, 'announced': {}})
    return {'situations': [], 'ready_boards': [{'project_id': project['id'],
        'board_id': board['id'], 'title': board['title']}]}


def argyle_rich_parts_demo():
    """Invented viewer-resolved records; no services or household reads."""
    samples = {'argyle-rich-map': {'prompt': 'Moonkite team practice',
                         'beat': 'Here it is.',
                         'card': {'kind': 'built_card',
                                  'header': {'title': 'Moonkite team practice'},
                                  'parts': [{'type': 'place',
                                             'data': {'title': 'Moonkite team practice',
                                                      'start': '2026-12-10T17:00:00',
                                                      'place_name': 'Pretend Meadow',
                                                      'address': '12 Pretend Lane',
                                                      'map_url': 'api/argyle/route_map?event_id=demo-rich',
                                                      'drive_mins': 12,
                                                      'leave_label': '4:38 PM',
                                                      'directions': {'kind': 'route',
                                                                     'label': 'Directions to Pretend '
                                                                              'Meadow',
                                                                     'url': 'https://maps.example.org/?q=Pretend%20Meadow'}}}],
                                  'buttons': [],
                                  'sources': []}},
     'argyle-rich-map-204': {'prompt': 'Moonkite team practice',
                             'beat': 'Here it is.',
                             'card': {'kind': 'built_card',
                                      'header': {'title': 'Moonkite team practice'},
                                      'parts': [{'type': 'place',
                                                 'data': {'title': 'Moonkite team practice',
                                                          'start': '2026-12-10T17:00:00',
                                                          'place_name': 'Pretend Meadow',
                                                          'address': '12 Pretend Lane',
                                                          'map_url': 'api/argyle/route_map?event_id=demo-rich-empty',
                                                          'drive_mins': 12,
                                                          'leave_label': '4:38 PM',
                                                          'directions': {'kind': 'route',
                                                                         'label': 'Directions to '
                                                                                  'Pretend Meadow',
                                                                         'url': 'https://maps.example.org/?q=Pretend%20Meadow'}}}],
                                      'buttons': [],
                                      'sources': []},
                             'map_status': 204},
     'argyle-rich-event': {'prompt': 'Cloud orchestra',
                           'beat': 'Here it is.',
                           'card': {'kind': 'built_card',
                                    'header': {'title': 'Cloud orchestra'},
                                    'parts': [{'type': 'event',
                                               'data': {'title': 'Cloud orchestra',
                                                        'start': '2026-12-10T17:00:00',
                                                        'end': '2026-12-10T18:00:00',
                                                        'place_name': 'Imaginary music loft',
                                                        'who': [{'member_id': 'pip', 'name': 'Pip'}],
                                                        'driver': {'member_id': 'avery',
                                                                   'name': 'Avery'}}}],
                                    'buttons': [],
                                    'sources': []}},
     'argyle-rich-dish': {'prompt': 'Dinner tonight',
                          'beat': 'Here it is.',
                          'card': {'kind': 'built_card',
                                   'header': {'title': 'Dinner tonight'},
                                   'parts': [{'type': 'dish',
                                              'data': {'name': 'Rainbow pasta',
                                                       'image_url': 'https://demo.invalid/rich/dish.svg',
                                                       'hands_on_mins': 20,
                                                       'sides': ['Starfruit', 'Oat clouds'],
                                                       'recipe_url': 'https://example.org/demo-recipe'}}],
                                   'buttons': [],
                                   'sources': []}},
     'argyle-rich-dish-empty': {'prompt': 'Dinner tonight',
                                'beat': 'Here it is.',
                                'card': {'kind': 'built_card',
                                         'header': {'title': 'Dinner tonight'},
                                         'parts': [{'type': 'dish',
                                                    'data': {'name': 'Rainbow pasta',
                                                             'image_url': None,
                                                             'hands_on_mins': 20,
                                                             'sides': ['Starfruit', 'Oat clouds'],
                                                             'recipe_url': 'https://example.org/demo-recipe'}}],
                                         'buttons': [],
                                         'sources': []}},
     'argyle-rich-board': {'prompt': 'Weekend ideas',
                           'beat': 'Here it is.',
                           'card': {'kind': 'built_card',
                                    'header': {'title': 'Weekend ideas'},
                                    'parts': [{'type': 'board',
                                               'data': {'title': 'Weekend ideas',
                                                        'cover_url': 'https://demo.invalid/rich/board.svg',
                                                        'picks': [{'title': 'Look 1',
                                                                   'image_url': 'https://demo.invalid/rich/board.svg'},
                                                                  {'title': 'Look 2',
                                                                   'image_url': 'https://demo.invalid/rich/board.svg'},
                                                                  {'title': 'Look 3',
                                                                   'image_url': 'https://demo.invalid/rich/board.svg'}],
                                                        'count': 8,
                                                        'project_id': 'demo-project'}}],
                                    'buttons': [],
                                    'sources': []}},
     'argyle-rich-person': {'prompt': 'Avery',
                            'beat': 'Here it is.',
                            'card': {'kind': 'built_card',
                                     'header': {'title': 'Avery'},
                                     'parts': [{'type': 'person',
                                                'data': {'name': 'Avery',
                                                         'color': '#287a72',
                                                         'avatar_url': 'https://demo.invalid/rich/avatar.svg'}}],
                                     'buttons': [],
                                     'sources': []}}}
    if not visible_strings(samples) <= INVENTED_TEXT:
        raise RuntimeError('rich part demo text is outside the invented vocabulary')
    return samples


def seed_argyle_look():
    """Invented household appearance for the settings shot."""
    import base64
    import io
    from pathlib import Path
    from PIL import Image
    from services import argyle_look

    look = argyle_look.clean({})
    argyle_look.set_household(look)
    values = {}
    for name in argyle_look.NAMES:
        side = 128 if name.startswith('small') else 256
        image = Image.new('RGBA', (side, side))
        # Use shipped character art; demo seeding never renders a second character.
        source = Path(__file__).resolve().parents[1] / 'static' / 'argyle_stills' / (name + '.webp')
        with Image.open(source) as still:
            image = still.convert('RGBA').resize((side, side))
        buffer = io.BytesIO()
        image.save(buffer, 'PNG')
        values[name] = 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()
    argyle_look.save_pictures(argyle_look.key(look), values, household=True, member_id='avery')
    argyle_look.set_own('avery', {'tint': '#2fa79a', 'hat': {'id': 'crown', 'color': '#d9ab42'}, 'scarf': {'id': 'knitted', 'color': '#d65f86'}})


def seed_street_editor():
    """A public built-in plan in the demo's isolated street workspace."""
    root = _require_demo_storage('demo street editor seed')
    from pathlib import Path
    from services import twin_store, twin_street_houses
    if not Path(twin_store.DATA_DIR).resolve().is_relative_to(root):
        raise RuntimeError('demo street editor seed refused non-demo twin store')
    return twin_street_houses.open_work('cape_cod_a', 'original')


def neighbourhood_plans_demo():
    """Invented plan rows for the lazy parent settings list."""
    return [dict(id='cape_cod_a', name='Cape Cod A', style=['cape_cod'],
                 frontage_ft=30, depth_ft=42, edited=True, working=False),
            dict(id='cape_cod_b', name='Cape Cod B', style=['cape_cod'],
                 frontage_ft=32, depth_ft=40, edited=False, working=True)]


# Shared invented cooked room: used by the viewer round-trip and demo shot.
COOKED_VIEWER_FIXTURE = r"""
const {writeCookedScene}=await import(file('static/twin/cooked/writer.js'));
const {writeCookedLight}=await import(file('static/twin/cooked/light_writer.js'));
const {daylightLook}=await baked('daylight');
const {bakedMaterial}=await baked('frame_material');
const {installStageHaze}=await import(file('static/twin/sky/stage_haze.js'));
const F=await import(file('static/twin/cooked/format.js'));
const key='a'.repeat(32);
const manifest={version:1,key,inputs:key,layout:'fixture',page:64,pages:1,vertexPages:0,models:[],points:null,
 layers:[{id:'lamp',kind:'lamp',lamp:'invented',scale:1,tiles:[0],columns:1,bytes:100}]};
const cameraData={position:[0,0,4],target:[0,0,0],up:[0,1,0],fov:38,near:.1,far:100};
async function fixture(renderer={toneMapping:THREE.ACESFilmicToneMapping,toneMappingExposure:1,outputColorSpace:THREE.SRGBColorSpace},sum={texture:null},includeLow=false,includePanel=false) {
 const host=new THREE.Scene();host.background=new THREE.Color(.1,.1,.1);
 const geometry=new THREE.PlaneGeometry(2,2);
 geometry.setAttribute('uv3',geometry.attributes.uv.clone());
 geometry.setAttribute('lmLightPage',new THREE.Float32BufferAttribute([0,0,0,0],1));
 geometry.setAttribute('bakedPlace',new THREE.Float32BufferAttribute([0,0,0,0],1));
 const rich=bakedMaterial(new THREE.MeshStandardMaterial({color:0x8499bb,roughness:.35}),{sum,manifest,kind:'surface',rich:'rich',vertexGlow:false});
 const mesh=new THREE.Mesh(geometry,rich);mesh.name='rich wall';host.add(mesh);
 const room=new THREE.Mesh(new THREE.PlaneGeometry(8,8),new THREE.MeshBasicMaterial({color:0x335544}));room.position.z=-1;room.name='room';host.add(room);
 const rows=[{start:0,end:6,shown:true}],batch={mesh,saved:geometry.index.array,rows};
 const views=[{name:'overview',camera:cameraData,limits:{},show(){room.visible=true;}},
 {name:'kitchen',camera:{...cameraData,position:[.4,.2,3]},limits:{minDistance:1,maxDistance:10},show(){room.visible=false;}}];
 const depthMaterial=new THREE.MeshBasicMaterial({colorWrite:false});
 const depthMesh=new THREE.Mesh(geometry,depthMaterial),depthGroup=new THREE.Group();depthGroup.renderOrder=-Infinity;depthGroup.add(depthMesh);host.add(depthGroup);
 const depth={mesh:depthMesh,saved:geometry.index.array,rows};
 const plant=new THREE.InstancedMesh(new THREE.PlaneGeometry(.2,.2),new THREE.MeshBasicMaterial({color:0x448844}),2);
 plant.name='two plants';plant.setMatrixAt(0,new THREE.Matrix4().makeTranslation(-1.3,-.8,0));plant.setMatrixAt(1,new THREE.Matrix4().makeTranslation(1.3,-.8,0));host.add(plant);
 const panelPieces=[];
 if(includePanel) {
  const picture=new THREE.DataTexture(new Uint8Array(Array.from({length:4},()=>[80,130,90,255]).flat()),2,2);picture.needsUpdate=true;
  const furniture=new THREE.Mesh(new THREE.PlaneGeometry(.5,.5),new THREE.MeshBasicMaterial({map:picture}));
  furniture.name='invented furniture';furniture.userData.modelRecord=true;host.add(furniture);panelPieces.push(furniture);
  const lawn=new THREE.Mesh(new THREE.PlaneGeometry(.5,.5),new THREE.MeshBasicMaterial({name:'lawn',map:picture}));
  lawn.name='invented lawn';lawn.userData.yardPart='lawn';host.add(lawn);panelPieces.push(lawn);
 }
 const lowPieces=[];
 if(includeLow) {
  const pane=new THREE.MeshStandardMaterial({color:0x88bbff,transparent:true,opacity:.3,roughness:.1,depthWrite:false});
  pane.userData={paneBaseOpacity:.3,viewingOpaque:true};
  const stone=new THREE.MeshStandardMaterial({color:0x888899,emissive:0x112233});
  const diffuser=new THREE.MeshStandardMaterial({color:0x555555,emissive:0xffcc99,emissiveIntensity:1});
  diffuser.userData={fixtureModelGlow:'invented'};
  for(const [i,material] of [pane,stone,diffuser].entries()) {
   const piece=new THREE.Mesh(new THREE.PlaneGeometry(.35,.35),material);piece.position.set(-.6+i*.6,.4,.3);piece.name=['clear pane','frozen stone','lamp diffuser'][i];host.add(piece);lowPieces.push(piece);
  }
 }
 // The live house always has haze: its far edge fades into the sky.
 const haze=installStageHaze(host,{horizon:()=>new THREE.Color(.5,.3,.6)});haze.set({centre:[0,0],radius:1});haze.prepare(host);
 host.onBeforeRender({getRenderTarget:()=>null,toneMappingExposure:renderer.toneMappingExposure});
 const look=daylightLook({look:{sun:0,ambient:0}});
 const source={frame:{color:[batch],depth:[depth],plantNodes:[plant],nodes:[room,...panelPieces]},baked:key,round:1,scene:host,renderer,look,
 lamps:[{id:'lamp',members:['invented'],name:'Room lamp',on:true,rgb:[1,.8,.6],onRgb:[1,.8,.6],glow:{rgb:[1,.8,.6],level:1}}],
 day:{cookSource:()=>({current:{sun:{rgb:[0,0,0]}},cache:null})},reflections:{texture:null},
 beforeRender(){host.updateMatrixWorld(true);}};
 const {scene,packer}=await writeCookedScene({source,views,pause:async()=>{}});
 await writeCookedLight({scene,packer,source,pause:async()=>{}});
 const packed=await packer.finish(scene,{baked:key,round:1});
 const referenceDiffusers=[];
 // Reference glass uses Baked's builder; low references are detached CPU-lit
 // pieces made before the reader runs. The GPU gate checks their saved buffers,
 // bindings and live lamp switches through the actual loader and mount.
 if(includeLow) {
  const {cookLowPiece}=await import(file('static/twin/cooked/low_pieces.js'));
  for(const piece of lowPieces) {
   const reference=await cookLowPiece(piece,{material:piece.material,start:0,end:piece.geometry.index.count},source,cameraData,async()=>{});
   for(const row of reference.userData.cookedDiffusers) referenceDiffusers.push({...row,base:new Float32Array(row.base),attribute:reference.geometry.attributes.color});
   host.remove(piece);host.add(reference);
  }
 }
 return {scene,packed,host,mesh,room,rich,views,referenceDiffusers,live:[rich,room.material,plant.material,depthMaterial]};
}
"""
