"""The phone's card catalog: what Argyle may show in Argyle home.

Argyle home (docs/design/argyle-home.md) answers with the phone app's OWN
surfaces. This module is the server's list of them and the one check every
`show_card` call passes through, so a model can never name a card the phone
cannot draw, or hand it a parameter the card would choke on.

A shown card rides the Argyle reply message as

    {'kind': 'app_card', 'card': <id>, 'params': {...}, 'title': <title>}

and the phone's registry (static/pwa_cards.js, `PWA_CARD_IDS`) draws it by
moving the builder's own node in. The two id lists are pinned equal by
tests/test_app_cards.py.

Parameter types:
  date  'today', 'tomorrow', a weekday name or YYYY-MM-DD. today and tomorrow
        are stored as words (the phone resolves them against its own clock,
        which is the clock the person is looking at); a weekday name is the
        next such day, today counting, resolved here to YYYY-MM-DD.
        Defaults to 'today'.
  enum  one of `values`; defaults to the first.
  id    a short opaque id (letters, digits, '_', '-', ':', '.'), at most 120
        characters; optional unless `required`.
"""
import re
from datetime import datetime, timedelta

CATALOG = {
    'next_thing': {'title': 'Next thing', 'params': {}},
    'needs_you': {'title': 'Needs you', 'params': {}},
    'day': {'title': 'Your day', 'params': {'date': {'type': 'date'}}},
    'plan_day': {'title': 'Plan', 'params': {'date': {'type': 'date'}}},
    'drive': {'title': 'Drive', 'params': {'event_id': {'type': 'id', 'required': True},
                                        'leg_id': {'type': 'id'}}},
    'chores': {'title': 'Chores',
               'params': {'segment': {'type': 'enum', 'values': ['mine', 'available', 'check']}}},
    'lists': {'title': 'Lists', 'params': {'list_id': {'type': 'id'}}},
    'tasks': {'title': 'Household tasks', 'params': {}},
    'projects': {'title': 'Projects', 'params': {'project_id': {'type': 'id'},
                                               'board_id': {'type': 'id'}}},
    'rewards': {'title': 'Rewards', 'params': {}},
    'meal': {'title': 'Dinner', 'params': {'date': {'type': 'date'}}},
}

CARD_IDS = list(CATALOG)

_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_ID = re.compile(r'^[A-Za-z0-9_.:\-]{1,120}$')
WEEKDAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')


def weekday_date(name, today=None):
    """The next date falling on weekday `name` (today counts), as YYYY-MM-DD,
    or None when `name` is not a weekday. `today` defaults to the local date."""
    name = str(name or '').strip().lower()
    if name not in WEEKDAYS:
        return None
    today = today or datetime.now().astimezone().date()
    ahead = (WEEKDAYS.index(name) - today.weekday()) % 7
    return (today + timedelta(days=ahead)).isoformat()


def _clean_value(card_id, name, spec, raw, today=None):
    kind = spec['type']
    if kind == 'date':
        if raw in (None, ''):
            return 'today'
        value = str(raw).strip().lower()
        if value in ('today', 'tomorrow') or _DATE.match(value):
            return value
        weekday = weekday_date(value, today)
        if weekday:
            return weekday
        raise ValueError(f"The {card_id} card needs a date as today, tomorrow, a weekday or YYYY-MM-DD, "
                         f"not {raw!r}.")
    if kind == 'enum':
        if raw in (None, ''):
            return spec['values'][0]
        value = str(raw).strip().lower()
        if value in spec['values']:
            return value
        raise ValueError(f"The {card_id} card's {name} is one of {', '.join(spec['values'])}.")
    if kind == 'id':
        if raw in (None, ''):
            if spec.get('required'):
                raise ValueError(f"The {card_id} card needs its {name}.")
            return None
        value = str(raw).strip()
        if _ID.match(value):
            return value
        raise ValueError(f"The {card_id} card's {name} is not a valid id.")
    raise ValueError(f"Unknown parameter type {kind!r}.")


def validate(card_id, params=None, today=None):
    """Return `(card_id, clean_params)` or raise ValueError with a plain
    sentence the model can read and correct. Unknown parameters are refused
    rather than dropped, so a misspelt one is noticed."""
    card_id = str(card_id or '').strip()
    meta = CATALOG.get(card_id)
    if meta is None:
        raise ValueError(f"There is no {card_id or 'unnamed'} card. Cards: {', '.join(CARD_IDS)}.")
    params = params or {}
    if not isinstance(params, dict):
        raise ValueError('Card parameters must be an object.')
    extra = sorted(set(params) - set(meta['params']))
    if extra:
        accepted = ("it takes: " + ', '.join(sorted(meta['params']))
                    if meta['params'] else "it takes no parameters")
        raise ValueError(f"The {card_id} card takes no {', '.join(extra)}; {accepted}.")
    clean = {}
    for name, spec in meta['params'].items():
        value = _clean_value(card_id, name, spec, params.get(name), today)
        if value is not None:
            clean[name] = value
    return card_id, clean


def message_card(card_id, params=None, today=None):
    """The card payload for an Argyle reply message (validated)."""
    card_id, clean = validate(card_id, params, today)
    return {'kind': 'app_card', 'card': card_id, 'params': clean,
            'title': CATALOG[card_id]['title']}


def tool_description():
    """One line per card, for the show_card tool's description."""
    lines = []
    for cid, meta in CATALOG.items():
        ps = ', '.join(
            f"{n} ({s['type']}{': ' + '|'.join(s['values']) if s['type'] == 'enum' else ''}"
            f"{', required' if s.get('required') else ''})"
            for n, s in meta['params'].items())
        lines.append(f"{cid}: {meta['title']}" + (f" — {ps}" if ps else ''))
    return '\n'.join(lines)
