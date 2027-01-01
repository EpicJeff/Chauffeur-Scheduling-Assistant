"""The closed form of a house check (docs/design/argyle-notices-the-house.md).

Argyle proposes checks; only this module decides whether one is acceptable,
what it may do and how loudly it may speak. Everything here is pure: no Home
Assistant, no storage, no model. Callers bring the catalogue and the world.
"""
from dataclasses import dataclass, field
import datetime
import hashlib
import json
import re

IMPORTANCE = ('urgent', 'important', 'minor')
SENSITIVITY = {'low': ('urgent',), 'medium': ('urgent', 'important'), 'high': IMPORTANCE}
SENSITIVITY_DEFAULT = 'medium'
MODES = ('ask', 'always', 'off')
MAX_FOR_MINUTES = 24 * 60

# service -> (may "Always do this" cover it, button, effect line). A service
# missing here can never be proposed: unlock, open and disarm are absent on purpose.
ACTIONS = {
    'light.turn_on': (True, 'Turn on {name}', 'Turns it on now.'),
    'light.turn_off': (True, 'Turn off {name}', 'Turns it off now.'),
    'media_player.media_pause': (True, 'Pause {name}', 'Pauses it now.'),
    'media_player.turn_off': (True, 'Turn off {name}', 'Turns it off now.'),
    'fan.turn_off': (True, 'Turn off {name}', 'Turns it off now.'),
    'switch.turn_off': (True, 'Turn off {name}', 'Turns it off now.'),
    'cover.close_cover': (True, 'Close {name}', 'Closes it now and checks that it shut.'),
    'lock.lock': (True, 'Lock {name}', 'Locks it now and checks that it locked.'),
    'valve.close_valve': (True, 'Close {name}', 'Closes it now and checks that it shut.'),
    'climate.set_temperature': (True, 'Set {name} to {temperature}\u00b0', 'Changes the set point now.'),
    'switch.turn_on': (False, 'Turn on {name}', 'Turns it on now.'),
    'alarm_control_panel.alarm_arm_away': (False, 'Arm {name} (away)', 'Arms it now.'),
    'alarm_control_panel.alarm_arm_home': (False, 'Arm {name} (home)', 'Arms it now.'),
    'alarm_control_panel.alarm_arm_night': (False, 'Arm {name} (night)', 'Arms it now.'),
}
# These notify every time, even when they run on "Always do this".
ALWAYS_TELL = ('cover.close_cover', 'lock.lock', 'valve.close_valve')

HAZARD_CLASSES = frozenset({'moisture', 'smoke', 'gas', 'carbon_monoxide'})
_OPENING_CLASSES = frozenset({'door', 'garage_door', 'lock'})
_ENTRY_COVERS = frozenset({'garage', 'door', 'gate'})
_OPEN = frozenset({'open', 'opening'})
_UNLOCKED = frozenset({'unlocked', 'unlocking', 'open', 'opening', 'jammed'})
NO_READING = frozenset({'', 'unknown', 'unavailable', 'none'})

_ENTITY_TYPES = ('state', 'above', 'below')
_TIME_TYPES = ('between', 'dark', 'weekday')
_DRIVE_TYPES = ('first_drive_before', 'drive_within')
WEEKDAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
NIGHT_ENDS = 4  # Before this hour "tomorrow morning" still means today.
MAX_DRIVE_MINUTES = 12 * 60
_FIELDS = {
    'state': {'entity_id', 'states'}, 'above': {'entity_id', 'value'}, 'below': {'entity_id', 'value'},
    'nobody_home': set(), 'somebody_home': set(), 'place_empty': {'place_id'},
    'between': {'start', 'end'}, 'dark': set(), 'weekday': {'days'},
    'first_drive_before': {'time'}, 'drive_within': {'minutes'},
}
_CLOCK = re.compile(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]')


def drive_words(condition):
    if condition['type'] == 'first_drive_before':
        return 'Someone leaves before ' + condition['time'] + ' the next morning'
    if condition['type'] == 'drive_within':
        return 'Someone leaves within ' + str(condition['minutes']) + (' minute' if condition['minutes'] == 1 else ' minutes')


def display_days(days, asked=None):
    total = max(1, int(float(days) + .5)) if days and days > 0 else 0
    return total if asked is None else (min(total, max(0, int(asked + .5))), total)


# A relay with one of these in its name may unlock, open or disarm something.
# The name decides, so the rule errs towards refusing: any word that contains
# one of them counts, however it is joined, unless it is a known ordinary word.
_ENTRY = ('garage', 'gate', 'door', 'security', 'barrier', 'entry', 'entrance', 'shutter')
_RELAY = ('opener', 'lock', 'strike', 'latch', 'deadbolt', 'siren', 'alarm', 'disarm', 'armed', 'intercom', 'buzzer', 'buzz')
# "arm" hides in ordinary words, so those are named; "windowarm" and "housearming" are not among them.
_ARM_ORDINARY = re.compile(r'(?:platewarmer|mugwarmer|bottlewarmer|footwarmer|warmlight|warmwhite|farmlight|farmer|harmonyhub|armchairlamp|charming|warm|warmer|warming|lukewarm|prewarm|bedwarming|towelwarmer|farm|farms|farmhouse|windfarm|antfarm|pharmacy|pharmaceutical|harmony|harmonic|harmonica|army|armchair|armoire|armrest|charm|swarm|garment|garmin|harman|solarmonitor|parmesan|carmen|karma|marmot|armadillo|starmix|barmirror)s?|(?:swing|monitor)arms?(?:lamps?|lights?)?')
_NEVER = frozenset({'bolt','vault','burglary','burglar','intruder','intrusion','perimeter','panic','awaymode'})

_ORDINARY = frozenset({'clock', 'block', 'blocker', 'locker', 'outdoor', 'indoor', 'doorway', 'doorbell', 'gateway', 'carpentry', 'thunderbolt', 'vaulted'})
# What a switch plainly feeds. Turning one of these off is safe in a garage or
# beside a gate. "Outlet" and "plug" are absent: they do not say what is connected.
_FEEDS = re.compile(r'(?:[^\W\d_]*(?:light|lamp|lighting|lantern)|led|bulb|heater|heating|fan|freezer|fridge|refrigerator|'
                    r'dehumidifier|humidifier|charger|tv|television|radio|stereo|speaker|compressor|vacuum|printer)s?')


def _relay_parts(words):
    found = set()
    fixture_arm = all(i > 0 and words[i-1] in ('swing', 'monitor') and (i+1 == len(words) or words[i+1] not in ('home','away','night','stay','mode','on','off')) for i,w in enumerate(words) if w in ('arm','arms')) and any(_FEEDS.fullmatch(w) for w in words)
    words = [w for i,w in enumerate(words) if not (w == 'bolt' and i > 0 and words[i-1] == 'chevy')]
    for word in words + [a+b for a,b in zip(words, words[1:]) if a not in _ORDINARY and b not in _ORDINARY and ((a+b).removesuffix('s') in _RELAY or any(part in a+b for part in _NEVER))]:
        if word in _ORDINARY or word.removesuffix('s') in _ORDINARY:
            continue
        found |= {part for part in _NEVER if part in word}
        found |= {part for part in _RELAY + _ENTRY if part in word}
        if 'arm' in word and not _ARM_ORDINARY.fullmatch(word) and not (word in ('arm','arms') and fixture_arm):
            found.add('arm')
    return found


def action_allowed(check, catalogue=None):
    action = check.get('action')
    if not action or action.get('service') not in ACTIONS:
        return False
    if action['service'] not in ('switch.turn_on', 'switch.turn_off'):
        return True
    eid = action['entity_id']
    attrs = (catalogue or {}).get(eid) or {}
    # Each name must be harmless alone: an id that says "light" excuses nothing in "Front gate".
    for text in (eid.partition('.')[2], str(attrs.get('friendly_name') or '')):
        words = re.findall(r'[^\W\d_]+', text.casefold())
        parts = _relay_parts(words)
        if action['service'] == 'switch.turn_off' and any(_FEEDS.fullmatch(w) for w in words):
            parts -= set(_ENTRY)  # "Garage heater" is a heater; "door lock light" is still refused.
        if parts:
            return False
    return True


def _possible(conditions, minutes):
    for eid in {c.get('entity_id') for c in conditions if 'entity_id' in c}:
        rows = [c for c in conditions if c.get('entity_id') == eid]
        states = [set(c['states']) for c in rows if c['type'] == 'state']
        if states and not set.intersection(*states):
            raise ValueError('The device cannot be in both of these states at once.')
        above = [c['value'] for c in rows if c['type'] == 'above']
        below = [c['value'] for c in rows if c['type'] == 'below']
        if above and below and max(above) >= min(below):
            raise ValueError('The reading cannot be above and below those limits at once.')
    windows = [c for c in conditions if c['type'] == 'between']
    if not windows:
        return
    opened = [all((c['start'] <= f'{m//60:02}:{m%60:02}' < c['end']) if c['start'] < c['end'] else
                  (f'{m//60:02}:{m%60:02}' >= c['start'] or f'{m//60:02}:{m%60:02}' < c['end']) for c in windows) for m in range(1440)]
    if not any(opened):
        raise ValueError('These time windows never overlap.')
    if any(c['type'] == 'weekday' for c in conditions):
        for m, active in enumerate(opened):
            clock = f'{m//60:02}:{m%60:02}'
            if active and len({c['start'] > c['end'] and clock < c['end'] for c in windows}) > 1:
                raise ValueError('These windows disagree about which day opened them.')
    longest = run = 0
    for value in opened * 2:
        run = run + 1 if value else 0
        longest = max(longest, run)
    if minutes >= min(1440, longest):
        raise ValueError('The duration must be shorter than the time these windows leave open.')


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value \
        and abs(value) != float('inf')


def _text(raw, key, limit):
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'A check needs a {key}.')
    return ' '.join(value.split())[:limit]


def _condition(raw, catalogue, places):
    if not isinstance(raw, dict) or not isinstance(raw.get('type'), str) or raw['type'] not in _FIELDS:
        raise ValueError('Unknown condition.')
    kind = raw['type']
    if set(raw) - {'type'} != _FIELDS[kind]:
        raise ValueError(f'The {kind} condition has the wrong fields.')
    if kind in _ENTITY_TYPES and (not isinstance(raw['entity_id'], str) or raw['entity_id'] not in catalogue):
        raise ValueError('A condition names a device this house does not have.')
    if kind == 'state':
        states = raw['states']
        if not isinstance(states, list) or not states or any(
                not isinstance(s, str) or s.strip().lower() in NO_READING for s in states):
            raise ValueError('A state condition needs real states.')
        return {**raw, 'states': sorted({s.strip().casefold() for s in states})}
    if kind in ('above', 'below') and not _number(raw['value']):
        raise ValueError('A reading needs a number.')
    if kind == 'place_empty' and (not isinstance(raw['place_id'], str) or raw['place_id'] not in places):
        raise ValueError('A condition names a place Argyle cannot sense.')
    if kind == 'between' and (not all(isinstance(raw[k], str) and _CLOCK.fullmatch(raw[k])
                                      for k in ('start', 'end')) or raw['start'] == raw['end']):
        raise ValueError('A time window needs two different HH:MM times.')
    if kind == 'weekday':
        days = raw['days']
        if not isinstance(days, list) or not days or any(d not in WEEKDAYS for d in days) or len(set(days)) == 7:
            raise ValueError('Name one to six days of the week.')
        return {**raw, 'days': [d for d in WEEKDAYS if d in days]}
    if kind == 'first_drive_before' and (not isinstance(raw['time'], str) or not _CLOCK.fullmatch(raw['time'])):
        raise ValueError('An early drive needs an HH:MM time.')
    if kind == 'drive_within' and (type(raw['minutes']) is not int or not 1 <= raw['minutes'] <= MAX_DRIVE_MINUTES):
        raise ValueError('The time before a drive is out of range.')
    return dict(raw)


def _action(raw, conditions, climate_ranges):
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {'entity_id', 'service', 'data'}:
        raise ValueError('An action is one device and one service.')
    service, entity_id, data = raw.get('service'), raw.get('entity_id'), raw.get('data', {})
    if not isinstance(data, dict):
        raise ValueError('Action data must be an object.')
    if not isinstance(service, str) or service not in ACTIONS:
        raise ValueError('Argyle may not offer that action.')
    if not isinstance(entity_id, str) or entity_id.partition('.')[0] != service.partition('.')[0]:
        raise ValueError('The action does not fit the device.')
    # The state that made Argyle ask is read again before acting, so it must be a condition.
    if not any(c['type'] == 'state' and c['entity_id'] == entity_id for c in conditions):
        raise ValueError("The action's own device state must be one of the conditions.")
    if service == 'climate.set_temperature':
        low, high = climate_ranges.get(entity_id) or (None, None)
        if set(data) != {'temperature'} or not _number(data['temperature']) or low is None \
                or not low <= data['temperature'] <= high:
            raise ValueError('The set point is outside what this house uses.')
    elif data:
        raise ValueError('This action takes no extra data.')
    return {'entity_id': entity_id, 'service': service, 'data': dict(data)}


def validate(raw, catalogue, places=(), climate_ranges=None) -> dict:
    """A clean check, or ValueError. `catalogue` maps entity_id to attributes;
    `places` holds the ids of places with a usable source; `climate_ranges`
    maps a thermostat to the (low, high) set points seen in its history."""
    if not isinstance(raw, dict):
        raise ValueError('A check is an object.')
    rows = raw.get('conditions')
    if not isinstance(rows, list) or not rows:
        raise ValueError('A check needs conditions.')
    conditions = [_condition(row, catalogue, places) for row in rows]
    if not any(c['type'] in _ENTITY_TYPES for c in conditions):
        raise ValueError('A check must watch at least one device.')
    if {'nobody_home', 'somebody_home'} <= {c['type'] for c in conditions}:
        raise ValueError('Nobody home and somebody home cannot both hold.')
    days = [set(c['days']) for c in conditions if c['type'] == 'weekday']
    if days and not set.intersection(*days):
        raise ValueError('These days never fall together.')
    minutes = raw.get('for_minutes', 0)
    if not isinstance(minutes, int) or isinstance(minutes, bool) or not 0 <= minutes <= MAX_FOR_MINUTES:
        raise ValueError('The duration is out of range.')
    _possible(conditions, minutes)
    check = {'title': _text(raw, 'title', 80), 'question': _text(raw, 'question', 200),
             'why': _text(raw, 'why', 300), 'conditions': conditions, 'for_minutes': minutes,
             'action': _action(raw.get('action'), conditions, climate_ranges or {})}
    action = check['action']
    if action and not action_allowed(check, catalogue):
        raise ValueError('Argyle may not operate an entry or alarm relay.')
    check['importance'] = importance(check, catalogue, raw.get('importance'))
    check['identity'] = identity({**check, 'source':raw.get('source')})
    return check


def _urgent(condition, catalogue):
    if condition['type'] != 'state':
        return False
    domain = condition['entity_id'].partition('.')[0]
    device_class = (catalogue.get(condition['entity_id']) or {}).get('device_class')
    states = {s.casefold() for s in condition['states']}
    if domain == 'binary_sensor':
        return 'on' in states and device_class in HAZARD_CLASSES | _OPENING_CLASSES
    if domain == 'cover':
        return device_class in _ENTRY_COVERS and bool(states & _OPEN)
    return domain == 'lock' and bool(states & _UNLOCKED)


def importance(check, catalogue, proposed=None) -> str:
    """Code alone says urgent; a model may only choose between the other two."""
    if any(_urgent(c, catalogue) for c in check['conditions']):
        return 'urgent'
    return 'minor' if proposed == 'minor' else 'important'


def is_hazard(check, catalogue) -> bool:
    return any(c['type'] == 'state' and c['entity_id'].startswith('binary_sensor.') and 'on' in {s.casefold() for s in c['states']}
               and (catalogue.get(c['entity_id']) or {}).get('device_class') in HAZARD_CLASSES
               for c in check['conditions'])


def identity(check) -> str:
    """Devices, condition types and action; never words, values or hours. So a
    retired check stays retired when it comes back reworded or with new times."""
    action = check.get('action') or {}
    about = sorted([c['type'], c.get('entity_id') or c.get('place_id') or '']
                   for c in check['conditions'] if c['type'] not in _TIME_TYPES)
    key = [about, action.get('entity_id'), action.get('service')]
    if check.get('source') == 'hazard': key.append('hazard')
    return hashlib.sha1(json.dumps(key).encode()).hexdigest()[:16]


def can_always(check, catalogue=None) -> bool:
    action = check.get('action')
    return action_allowed(check, catalogue) and ACTIONS[action['service']][0]


def button(check, name) -> dict:
    """The exact action and its effect, written from the service, never the model."""
    action = check['action']
    _, label, effect = ACTIONS[action['service']]
    return {'label': label.format(name=name, **action['data']), 'effect': effect}


def may_ask(level, sensitivity, quiet=False) -> bool:
    if quiet and level != 'urgent':
        return False
    return level in SENSITIVITY.get(sensitivity, SENSITIVITY[SENSITIVITY_DEFAULT])


@dataclass
class World:
    """One moment of the house, live or replayed.

    `states` maps entity_id to its state string, `people` maps each tracked
    member to home/away/unknown, `places` maps place_id to occupied/empty/unknown,
    and `dark` is None when the sun is not known. `drives` holds the local times
    the household leaves on a drive, from `now` through the end of tomorrow; an
    empty list means none, and None means the schedule is not known."""
    now: datetime.datetime
    states: dict = field(default_factory=dict)
    people: dict = field(default_factory=dict)
    places: dict = field(default_factory=dict)
    dark: bool | None = None
    since: dict = field(default_factory=dict)
    drives: list | None = None


MOVING = frozenset({'opening', 'closing', 'unlocking', 'locking'})
MOVE_SECONDS = 120


def moving(state, since, now):
    """A transition is inconclusive for at most two minutes after it began."""
    return str(state).casefold() in MOVING and (since is None or now.timestamp() - since.timestamp() < MOVE_SECONDS)


def moving_ids(check, world):
    ids = {c['entity_id'] for c in check['conditions'] if c['type'] == 'state'}
    if check.get('action'):
        ids.add(check['action']['entity_id'])
    return {eid for eid in ids if moving(world.states.get(eid), world.since.get(eid), world.now)}


def _holds(c, world):
    """True, False, or None when the house cannot say."""
    kind = c['type']
    if kind in _ENTITY_TYPES:
        value = world.states.get(c['entity_id'])
        if value is None or str(value).strip().lower() in NO_READING:
            return None
        if kind == 'state':
            value = str(value).casefold()
            states = {s.casefold() for s in c['states']}
            if moving(value, world.since.get(c['entity_id']), world.now):
                return None
            if value in ('opening', 'closing') and 'open' in states:
                return True
            if value in ('unlocking', 'locking') and 'unlocked' in states:
                return True
            return value in states
        try:
            reading = float(value)
        except ValueError:
            return None
        if not _number(reading):
            return None
        return reading > c['value'] if kind == 'above' else reading < c['value']
    if kind in ('nobody_home', 'somebody_home'):
        where = list(world.people.values())
        somebody = True if 'home' in where else \
            (False if where and all(w == 'away' for w in where) else None)
        return somebody if kind == 'somebody_home' or somebody is None else not somebody
    if kind == 'place_empty':
        return {'empty': True, 'occupied': False}.get(world.places.get(c['place_id']))
    if kind == 'dark':
        return world.dark
    if kind == 'weekday':
        return WEEKDAYS[world.now.weekday()] in c['days']
    if kind in _DRIVE_TYPES:
        if world.drives is None:
            return None
        ahead = [d for d in world.drives if d.timestamp() >= world.now.timestamp()]
        if kind == 'drive_within':
            return any(d.timestamp() <= world.now.timestamp() + c['minutes'] * 60 for d in ahead)
        morning = world.now.date() + datetime.timedelta(days=0 if world.now.hour < NIGHT_ENDS else 1)
        return any(d.date() == morning and d.strftime('%H:%M') < c['time'] for d in ahead)
    start, end = window_bounds(c, world.now)
    return start.timestamp() <= world.now.timestamp() < end.timestamp()


def window_bounds(c, now):
    """A local window opens once, at the first occurrence of a repeated hour."""
    hour, minute = map(int, c['start'].split(':'))
    start = now.replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0)
    end_hour, end_minute = map(int, c['end'].split(':'))
    today_end = _window_instant(now.replace(hour=end_hour, minute=end_minute, second=0, microsecond=0, fold=0))
    if c['start'] > c['end'] and now.timestamp() < today_end.timestamp():
        start -= datetime.timedelta(days=1)
    hour, minute = map(int, c['end'].split(':'))
    end = start.replace(hour=hour, minute=minute)
    if c['start'] > c['end']: end += datetime.timedelta(days=1)
    return _window_instant(start), _window_instant(end)


def _window_instant(wall):
    # A skipped spring clock edge takes effect at the jump, not an hour later.
    # Round trips also work for naive host-local datetimes. Fold zero above
    # selects the first occurrence when the edge is repeated in autumn.
    while datetime.datetime.fromtimestamp(wall.timestamp(), wall.tzinfo).replace(tzinfo=None) != wall.replace(tzinfo=None):
        wall += datetime.timedelta(minutes=1)
    return wall


def unknown_beyond_movement(check, world):
    """Movement may pause a duration; missing independent evidence resets it."""
    return any(_holds(c, world) is None and not (
        c['type'] == 'state' and moving(world.states.get(c['entity_id']),
                                       world.since.get(c['entity_id']), world.now))
        for c in check['conditions'])


def evaluate(check, world, *, failed_attempt=False):
    """True when every condition holds now, False when one does not, None when
    one cannot be known. Only True may ever ask or act. Duration is the caller's."""
    windows = [c for c in check['conditions'] if c['type'] == 'between']
    opened = [window_bounds(c, world.now)[0] for c in windows]
    day = opened[0] if opened else world.now
    results = [WEEKDAYS[day.weekday()] in c['days'] if c['type'] == 'weekday' else _holds(c, world)
               for c in check['conditions']]
    if check.get('source') == 'habit' and opened and check.get('action') and not failed_attempt:
        since = world.since.get(check['action']['entity_id'])
        # An HA restart inside the window loses this evidence: skip that night.
        # A person changing the device inside the window always wins, in Ask too.
        results.append(bool(since and since.timestamp() < max(t.timestamp() for t in opened)))
    if False in results:
        return False
    return None if None in results else True
