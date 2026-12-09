"""Cards Argyle builds itself: the parts, the one server check, and the refresh.

Argyle home (docs/design/argyle-home.md, piece 2) answers open questions the
catalog (services/app_cards.py) does not cover with a card composed from a
small fixed set of parts. This module is the only door such a card passes
through: `validate()` refuses anything outside the parts list (a refused card
falls back to a bubble), and `resolve()` refreshes a kept card from fresh
read-only tool results with no model call.

A built card rides the Argyle reply message as

    {'kind': 'built_card',
     'header':  {'label'?, 'title', 'line'?},
     'parts':   [part, ...],          # 1..MAX_PARTS
     'buttons': [button, ...],        # 0..MAX_BUTTONS
     'sources': [{'tool', 'args'}],   # 0..MAX_SOURCES, read-only tools only
     'as_of':   ISO time the values were read (set by the server, never the model)}

Parts (`type` picks the shape; every string is plain text, no HTML, no links):
  facts   {'rows': [{'label', 'value', 'member'?, 'bind'?}], 'each'?}
  list    {'items': [{'text', 'ref'?: {'kind': chore|task|list_item, 'id'}}], 'each'?}
          a tick shows only on an item with a ref (a real chore, task or list item)
  number  {'value', 'caption'?, 'bind'?}
  times   {'rows': [{'time', 'title'}], 'each'?}
  people  {'members': [member id, ...]}
  image   {'source': avatar|moment|board, 'id'}
  note    {'text'}

Rich parts (docs/design/argyle-cards-fit.md) name a real record; the model
never writes their look. The server fills `data` from the record for the
viewer (`resolve_rich`), and the phone draws it with one fixed design:
  event   {'id', 'leg_id'?}        title, time, place, who
  place   {'event_id', 'leg_id'?} or {'place_id'}  place, address, map, drive time, leave by
  dish    {'id'}                   photo, name, hands-on time, sides, recipe
  person  {'id'}                   a family member: name, avatar
  board   {'id'}                   title, cover, top picks
`data` from the model is refused. A record the viewer cannot see, or one
that no longer exists, resolves to `data: None` and the phone leaves the part
out.

Buttons (`kind` picks the shape, `label` on every one):
  open_card    {'card', 'params'}  a catalog card, checked by app_cards.validate
  open_screen  {'screen'}          one of SCREENS
  reply        {'text'}            sends the text to Argyle, as a chip does
  propose      {'action_type', 'summary', 'payload'}  makes an action proposal
               through chat_actions.create_action_proposal on tap; the person
               still approves it like any chat proposal

Binding (what makes a card keepable). A path is "<source index>:<dot path>",
for example "0:totals.miles" or "1:items.0.title". A scalar may carry
`bind`: its literal value is what Argyle read just now, and a refresh replaces
it with the value at the path. A facts, list or times part may carry `each`
instead of fixed rows:
  facts  {'from': path to a list, 'label': field, 'value': field, 'member'?: field}
  list   {'from': path, 'text': field, 'ref_kind'?: chore|task|list_item, 'ref_id'?: field}
  times  {'from': path, 'time': field, 'title': field}
A part with `each` still carries the rows Argyle filled from that same read.
A card is keepable when it has at least one source and at least one bind or
each (otherwise a refresh would change nothing).

Run the tests from chauffeur/:  python tests/test_built_cards.py
"""
import json
import re
from datetime import datetime

from services import app_cards

MAX_PARTS = 8
MAX_ROWS = 12
MAX_ITEMS = 20
MAX_BUTTONS = 4
MAX_SOURCES = 3
MAX_PAYLOAD_BYTES = 4000

# Read-only tools a kept card may rerun on the server. Each reads the family's
# own schedule and household for the acting member and changes nothing.
SOURCE_TOOLS = (
    'get_calendar_events', 'get_drive_digest', 'get_household_tasks',
    'get_household_load', 'list_chores', 'get_shopping_list_items',
    'get_point_balances', 'get_family_goals', 'get_routine_status',
    'get_eating_plan', 'get_tonights_plate', 'get_week_dinners', 'get_weather',
    'list_programs',
)

# Successful source results; absent upstream measurements remain null, never guessed.
SOURCE_SHAPES = {
    'get_calendar_events': 'events:[{id,title,location,start,end,assigned_driver}]',
    'get_drive_digest': 'events:[{id,title,start,end}], totals:{legs,miles (null: not measured)}, drivers:[{id,member_id,name,legs}]',
    'get_household_tasks': 'tasks:[{id,title,assignee_id,due,done}], count',
    'get_household_load': 'household:[{member_id,name,tasks,drives,total}], assisting:[{member_id,name,tasks,drives,total}]',
    'list_chores': 'chores:[{id,title,assignee_id,due,done,state}] (offered chores only), open_chores:[same fields, unfinished only]',
    'get_shopping_list_items': 'items:[{id,name,list,checked}], count (open items only)',
    'get_point_balances': 'balances:[{member_id,name,balance}]',
    'get_family_goals': 'goals:[{id,title,cost,pool:{pledged,remaining,funded}}]',
    'get_routine_status': 'items:[{id,title,checked}], member_id, date',
    'get_eating_plan': 'plan:{date,people:[{member_id,name,role,slots,first}],cook_window_mins,nobody_can_eat}',
    'get_tonights_plate': 'dishes:[{id,name,short_name}], date',
    'get_week_dinners': 'days:[{date,weekday,dishes:[{id,name,short_name}],pinned}]',
    'get_weather': 'days:[{date,weekday,condition,high,low,precipitation}]',
    'list_programs': 'programs:[{id,title,runners:{named:[{run_id,name,project_id,project_title,current}],hidden}}]',
}


def message_for_viewer(message, viewer):
    """Withhold adult-built content and scope offers to the personal DM owner."""
    from services.agent_router import _is_admin_member
    if (message and (message.get('card') or {}).get('kind') == 'built_card'
            and not _is_admin_member(viewer)):
        return {**message, 'card': None}
    if ((message or {}).get('card') or {}).get('kind') == 'built_card' and any(
            p.get('type') in RICH_PARTS for p in message['card'].get('parts') or []):
        # A stored reply may be read by a different adult, or after its record
        # becomes private. Never forward the original viewer's hydrated data.
        from services import rich_parts  # noqa: F401 - installs the record resolvers
        message = {**message, 'card': resolve_rich(message['card'], viewer)}
    card = (message or {}).get('card') or {}
    if card.get('kind') in ('app_card', 'built_card') and 'offer' in card:
        from services import storage
        channel = storage.get_channel(message.get('channel_id')) or {}
        if (not _is_admin_member(viewer) or channel.get('kind') != 'dm'
                or set(channel.get('member_ids') or []) != {viewer.get('id'), 'argyle'}):
            return {**message, 'card': {key: value for key, value in card.items() if key != 'offer'}}
    return message


SCREENS = ('myday', 'drives', 'chores', 'messages', 'family', 'projects',
           'map', 'library', 'more')
REF_KINDS = ('chore', 'task', 'list_item')
IMAGE_SOURCES = ('avatar', 'moment', 'board')
PART_TYPES = ('facts', 'list', 'number', 'times', 'people', 'image', 'note',
              'event', 'place', 'dish', 'person', 'board')
# Rich part -> (its id field, optional fields). Place's alternative id is
# checked separately in _part. See the module docstring.
RICH_PARTS = {'event': ('id', ('leg_id',)), 'place': ('event_id', ('leg_id', 'place_id')),
              'dish': ('id', ()), 'person': ('id', ()), 'board': ('id', ())}

# Rich part -> resolver(part, viewer) -> data dict or None. Filled in by the
# services that own each record (plan Task 2); a type with no resolver
# resolves to None.
RICH_RESOLVERS = {}
BUTTON_KINDS = ('open_card', 'open_screen', 'reply', 'propose')

LIMITS = {'label': 40, 'title': 80, 'line': 160, 'value': 80, 'text': 160,
          'caption': 80, 'time': 16, 'note': 400, 'button': 28, 'reply': 200,
          'summary': 200}
MISSING = '—'

_ID = re.compile(r'^[A-Za-z0-9_.:@\-]{1,400}$')
_FIELD = re.compile(r'^[A-Za-z0-9_]{1,40}$')
_PATH = re.compile(r'^(\d):([A-Za-z0-9_]{1,40}(?:\.[A-Za-z0-9_]{1,40}){0,5})$')
_MARKUP = re.compile(r'<\s*[A-Za-z/!?]|https?:|www\.|javascript:|data:', re.I)
_CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')


class _Ctx:
    def __init__(self, member_ids, n_sources):
        self.member_ids = member_ids
        self.n_sources = n_sources
        self.bound = False


def _text(value, what, limit_key, required=True):
    if value is None or value == '':
        if required:
            raise ValueError(f'The card needs {what}.')
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError(f'{what[0].upper() + what[1:]} must be plain text.')
    text = _CONTROL.sub('', str(value)).strip()
    if _MARKUP.search(text):
        raise ValueError(f'{what[0].upper() + what[1:]} must be plain text with no links or markup.')
    limit = LIMITS[limit_key]
    if len(text) > limit:
        raise ValueError(f'{what[0].upper() + what[1:]} is longer than {limit} characters.')
    if not text and required:
        raise ValueError(f'The card needs {what}.')
    return text or None


def _only(obj, allowed, what):
    if not isinstance(obj, dict):
        raise ValueError(f'{what[0].upper() + what[1:]} must be an object.')
    extra = sorted(set(obj) - set(allowed))
    if extra:
        raise ValueError(f"{what[0].upper() + what[1:]} takes no {', '.join(extra)}; it takes: {', '.join(sorted(allowed))}.")
    return obj


def _list(value, what, limit, minimum=0):
    if value is None:
        value = []
    if not isinstance(value, list):
        raise ValueError(f'{what[0].upper() + what[1:]} must be a list.')
    if len(value) > limit:
        raise ValueError(f'{what[0].upper() + what[1:]} holds at most {limit}.')
    if len(value) < minimum:
        raise ValueError(f'{what[0].upper() + what[1:]} needs at least {minimum}.')
    return value


def _id(value, what):
    if not isinstance(value, str) or not _ID.match(value.strip()):
        raise ValueError(f'{what[0].upper() + what[1:]} is not a valid id.')
    return value.strip()


def _member(value, ctx, what='a member'):
    mid = _id(value, what)
    if ctx.member_ids is not None and mid not in ctx.member_ids:
        raise ValueError(f'The card names {mid}, who is not a family member.')
    return mid


def _path(value, ctx):
    m = _PATH.match(value) if isinstance(value, str) else None
    if not m:
        raise ValueError('A bind path is "<source>:<field.path>", for example "0:totals.miles".')
    if int(m.group(1)) >= ctx.n_sources:
        raise ValueError(f'Bind path {value} names source {m.group(1)}, which the card does not have.')
    ctx.bound = True
    return value


def _field(value, what):
    if not isinstance(value, str) or not _FIELD.match(value):
        raise ValueError(f'{what[0].upper() + what[1:]} must be a field name.')
    return value


def _each(raw, fields, optional, ctx, extra=None):
    raw = _only(raw, ('from',) + fields + optional + tuple(extra or {}), 'each')
    out = {'from': _path(raw.get('from'), ctx)}
    for f in fields:
        out[f] = _field(raw.get(f), f'each.{f}')
    for f in optional:
        if raw.get(f) not in (None, ''):
            out[f] = _field(raw[f], f'each.{f}')
    for f, values in (extra or {}).items():
        if raw.get(f) not in (None, ''):
            if raw[f] not in values:
                raise ValueError(f"The each {f} is one of {', '.join(values)}.")
            out[f] = raw[f]
    return out


def _ref(raw):
    raw = _only(raw, ('kind', 'id'), 'an item ref')
    if raw.get('kind') not in REF_KINDS:
        raise ValueError(f"An item ref's kind is one of {', '.join(REF_KINDS)}.")
    return {'kind': raw['kind'], 'id': _id(raw.get('id'), "an item ref's id")}


def _part(raw, ctx):
    if not isinstance(raw, dict):
        raise ValueError('Each part must be an object.')
    kind = raw.get('type')
    if kind not in PART_TYPES:
        raise ValueError(f"A part's type is one of {', '.join(PART_TYPES)}.")
    if kind == 'facts':
        _only(raw, ('type', 'rows', 'each'), 'a facts part')
        rows = []
        for r in _list(raw.get('rows'), 'facts rows', MAX_ROWS):
            _only(r, ('label', 'value', 'member', 'bind'), 'a facts row')
            row = {'label': _text(r.get('label'), 'a fact label', 'label'),
                   'value': _text(r.get('value'), 'a fact value', 'value')}
            if r.get('member') not in (None, ''):
                row['member'] = _member(r['member'], ctx)
            if r.get('bind') not in (None, ''):
                row['bind'] = _path(r['bind'], ctx)
            rows.append(row)
        part = {'type': 'facts', 'rows': rows}
        if raw.get('each') is not None:
            part['each'] = _each(raw['each'], ('label', 'value'), ('member',), ctx)
        elif not rows:
            raise ValueError('A facts part needs rows.')
        return part
    if kind == 'list':
        _only(raw, ('type', 'items', 'each'), 'a list part')
        items = []
        for it in _list(raw.get('items'), 'list items', MAX_ITEMS):
            _only(it, ('text', 'ref'), 'a list item')
            item = {'text': _text(it.get('text'), 'a list item', 'text')}
            if it.get('ref') is not None:
                item['ref'] = _ref(it['ref'])
            items.append(item)
        part = {'type': 'list', 'items': items}
        if raw.get('each') is not None:
            part['each'] = _each(raw['each'], ('text',), ('ref_id',), ctx,
                                 extra={'ref_kind': REF_KINDS})
            if ('ref_id' in part['each']) != ('ref_kind' in part['each']):
                raise ValueError('A list each needs ref_kind and ref_id together.')
        elif not items:
            raise ValueError('A list part needs items.')
        return part
    if kind == 'number':
        _only(raw, ('type', 'value', 'caption', 'bind'), 'a number part')
        part = {'type': 'number', 'value': _text(raw.get('value'), 'a number', 'value')}
        caption = _text(raw.get('caption'), 'a caption', 'caption', required=False)
        if caption:
            part['caption'] = caption
        if raw.get('bind') not in (None, ''):
            part['bind'] = _path(raw['bind'], ctx)
        return part
    if kind == 'times':
        _only(raw, ('type', 'rows', 'each'), 'a times part')
        rows = []
        for r in _list(raw.get('rows'), 'time rows', MAX_ROWS):
            _only(r, ('time', 'title'), 'a time row')
            rows.append({'time': _text(r.get('time'), 'a time', 'time'),
                         'title': _text(r.get('title'), 'a time row title', 'text')})
        part = {'type': 'times', 'rows': rows}
        if raw.get('each') is not None:
            part['each'] = _each(raw['each'], ('time', 'title'), (), ctx)
        elif not rows:
            raise ValueError('A times part needs rows.')
        return part
    if kind == 'people':
        _only(raw, ('type', 'members'), 'a people part')
        members = [_member(m, ctx) for m in _list(raw.get('members'), 'people', MAX_ROWS, 1)]
        return {'type': 'people', 'members': members}
    if kind in RICH_PARTS:
        key, optional = RICH_PARTS[kind]
        if kind == 'place':
            if ('event_id' in raw) == ('place_id' in raw):
                raise ValueError('A place part needs exactly one of event_id or place_id.')
            if 'place_id' in raw:
                key, optional = 'place_id', ()
        _only(raw, ('type', key) + optional, f'a {kind} part')
        what = f"a {kind} part's {key}"
        part = {'type': kind, key: _member(raw.get(key), ctx, what) if kind == 'person'
                else _id(raw.get(key), what)}
        for name in optional:
            if raw.get(name) not in (None, ''):
                part[name] = _id(raw[name], f"a {kind} part's {name}")
        return part
    if kind == 'image':
        _only(raw, ('type', 'source', 'id'), 'an image part')
        if raw.get('source') not in IMAGE_SOURCES:
            raise ValueError(f"An image's source is one of {', '.join(IMAGE_SOURCES)}.")
        if raw['source'] == 'avatar':
            return {'type': 'image', 'source': 'avatar', 'id': _member(raw.get('id'), ctx)}
        return {'type': 'image', 'source': raw['source'], 'id': _id(raw.get('id'), "an image's id")}
    _only(raw, ('type', 'text'), 'a note part')
    return {'type': 'note', 'text': _text(raw.get('text'), 'a note', 'note')}


def _button(raw):
    if not isinstance(raw, dict):
        raise ValueError('Each button must be an object.')
    kind = raw.get('kind')
    if kind not in BUTTON_KINDS:
        raise ValueError(f"A button's kind is one of {', '.join(BUTTON_KINDS)}.")
    label = _text(raw.get('label'), 'a button label', 'button')
    if kind == 'open_card':
        _only(raw, ('kind', 'label', 'card', 'params'), 'an open_card button')
        card, params = app_cards.validate(raw.get('card'), raw.get('params'))
        return {'kind': kind, 'label': label, 'card': card, 'params': params}
    if kind == 'open_screen':
        _only(raw, ('kind', 'label', 'screen'), 'an open_screen button')
        if raw.get('screen') not in SCREENS:
            raise ValueError(f"A screen is one of {', '.join(SCREENS)}.")
        return {'kind': kind, 'label': label, 'screen': raw['screen']}
    if kind == 'reply':
        _only(raw, ('kind', 'label', 'text'), 'a reply button')
        return {'kind': kind, 'label': label, 'text': _text(raw.get('text'), 'reply text', 'reply')}
    _only(raw, ('kind', 'label', 'action_type', 'summary', 'payload'), 'a propose button')
    return {'kind': kind, **validate_proposal({k: v for k, v in raw.items() if k != 'kind'})}


def validate_proposal(body):
    """Return a checked proposal's label, action type, summary and payload."""
    raw = _only(body, ('label', 'action_type', 'summary', 'payload'), 'a proposal')
    label = _text('Propose' if raw.get('label') is None else raw['label'], 'a button label', 'button')
    from services import chat_actions
    action_type = raw.get('action_type')
    if not isinstance(action_type, str) or action_type not in chat_actions.ADMIN_ACTIONS:
        raise ValueError(f'The button names {action_type!r}, which is not a proposable action.')
    payload = {} if raw.get('payload') is None else raw['payload']
    if not isinstance(payload, dict):
        raise ValueError("A proposal's payload must be an object.")
    if len(json.dumps(payload, default=str)) > MAX_PAYLOAD_BYTES:
        raise ValueError(f"A proposal's payload is larger than {MAX_PAYLOAD_BYTES} bytes.")
    return {'label': label, 'action_type': action_type,
            'summary': _text(raw.get('summary'), "a proposal's summary", 'summary'),
            'payload': payload}


def _source(raw):
    _only(raw, ('tool', 'args'), 'a source')
    if raw.get('tool') not in SOURCE_TOOLS:
        raise ValueError(f"A source is one of the read-only tools: {', '.join(SOURCE_TOOLS)}.")
    args = {} if raw.get('args') is None else raw['args']
    if not isinstance(args, dict):
        raise ValueError("A source's args must be an object.")
    if len(json.dumps(args, default=str)) > MAX_PAYLOAD_BYTES:
        raise ValueError(f"A source's args are larger than {MAX_PAYLOAD_BYTES} bytes.")
    return {'tool': raw['tool'], 'args': args}


def validate(card, member_ids=None, now=None):
    """Return the clean card (with `kind` and `as_of`) or raise ValueError with
    a plain sentence the model can read and correct. Unknown keys are refused
    rather than dropped. `member_ids`, when given, is the set of family member
    ids a person reference must belong to."""
    if isinstance(card, dict):
        misplaced = sorted(set(card) & set(PART_TYPES))
        if misplaced:
            kind = misplaced[0]
            raise ValueError(f'Put {kind} inside parts as {{type: "{kind}", ...}}; '
                             'a built card takes: buttons, header, parts, sources.')
    card = _only(card, ('header', 'parts', 'buttons', 'sources'), 'a built card')
    header = _only(card.get('header') or {}, ('label', 'title', 'line'), 'the header')
    try:
        clean_header = {'title': _text(header.get('title'), 'a title', 'title')}
    except ValueError as exc:
        if str(exc) == 'The card needs a title.':
            raise ValueError('The card needs a title. The card needs header: {title: "..."}.') from exc
        raise
    for key in ('label', 'line'):
        value = _text(header.get(key), f'a header {key}', key, required=False)
        if value:
            clean_header[key] = value
    sources = [_source(s) for s in _list(card.get('sources'), 'sources', MAX_SOURCES)]
    ctx = _Ctx(set(member_ids) if member_ids is not None else None, len(sources))
    parts = [_part(p, ctx) for p in _list(card.get('parts'), 'parts', MAX_PARTS, 1)]
    buttons = [_button(b) for b in _list(card.get('buttons'), 'buttons', MAX_BUTTONS)]
    as_of = (now or datetime.now()).isoformat(timespec='seconds')
    return {'kind': 'built_card', 'header': clean_header, 'parts': parts,
            'buttons': buttons, 'sources': sources, 'as_of': as_of}


def message_card(card, member_ids=None, now=None):
    """The card payload for an Argyle reply message (validated)."""
    return validate(card, member_ids=member_ids, now=now)


def keepable(card):
    """True when a refresh can change the card: it has sources and binds."""
    if not card.get('sources'):
        return False
    for part in card.get('parts') or []:
        if part.get('bind') or part.get('each'):
            return True
        if any(r.get('bind') for r in part.get('rows') or []):
            return True
    return False


def _lookup(results, path):
    """The value at "<i>:<a.b.0.c>" in results, or None when any step misses."""
    m = _PATH.match(path or '')
    if not m:
        return None
    i = int(m.group(1))
    node = results[i] if i < len(results) else None
    for seg in m.group(2).split('.'):
        if isinstance(node, dict):
            node = node.get(seg)
        elif isinstance(node, list) and seg.isdigit() and int(seg) < len(node):
            node = node[int(seg)]
        else:
            return None
    return node


def _scalar(value, limit_key):
    if value is None or isinstance(value, (dict, list)):
        return MISSING
    if isinstance(value, bool):
        value = 'yes' if value else 'no'
    text = _CONTROL.sub('', str(value)).strip()
    if _MARKUP.search(text):
        return MISSING
    return text[:LIMITS[limit_key]] or MISSING


def resolve(card, results, now=None):
    """A fresh copy of a validated card with every bind and each filled from
    `results` (one tool result per source, in order). Pure: no model, no
    reads. A path that misses shows MISSING; an each that misses shows no rows.
    Member and ref ids read through `each` are kept only when they are valid
    ids; the caller checks them against the family before drawing."""
    results = list(results or [])
    out = json.loads(json.dumps(card))
    for part in out['parts']:
        kind = part['type']
        if kind == 'number' and part.get('bind'):
            part['value'] = _scalar(_lookup(results, part['bind']), 'value')
        for row in part.get('rows') or []:
            if row.get('bind'):
                row['value'] = _scalar(_lookup(results, row['bind']), 'value')
        each = part.get('each')
        if not each:
            continue
        rows = _lookup(results, each['from'])
        rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        if kind == 'facts':
            new = []
            for r in rows[:MAX_ROWS]:
                row = {'label': _scalar(r.get(each['label']), 'label'),
                       'value': _scalar(r.get(each['value']), 'value')}
                mid = r.get(each['member']) if each.get('member') else None
                if isinstance(mid, str) and _ID.match(mid):
                    row['member'] = mid
                new.append(row)
            part['rows'] = new
        elif kind == 'list':
            new = []
            for r in rows[:MAX_ITEMS]:
                item = {'text': _scalar(r.get(each['text']), 'text')}
                rid = r.get(each['ref_id']) if each.get('ref_id') else None
                if not isinstance(rid, bool) and isinstance(rid, (str, int)) and _ID.match(str(rid)):
                    item['ref'] = {'kind': each['ref_kind'], 'id': str(rid)}
                new.append(item)
            part['items'] = new
        elif kind == 'times':
            part['rows'] = [{'time': _scalar(r.get(each['time']), 'time'),
                             'title': _scalar(r.get(each['title']), 'text')}
                            for r in rows[:MAX_ROWS]]
    out['as_of'] = (now or datetime.now()).isoformat(timespec='seconds')
    return out


def resolve_rich(card, viewer):
    """A copy of a validated card with every rich part's `data` filled for
    `viewer` by RICH_RESOLVERS. A resolver that raises or returns a non-dict
    gives `data: None`. Other parts are unchanged."""
    out = json.loads(json.dumps(card))
    for part in out.get('parts') or []:
        if part.get('type') not in RICH_PARTS:
            continue
        resolver = RICH_RESOLVERS.get(part['type'])
        data = None
        if resolver is not None:
            try:
                data = resolver({k: v for k, v in part.items() if k != 'data'}, viewer)
            except Exception:  # noqa: BLE001 - a missing record never breaks the card
                data = None
        part['data'] = data if isinstance(data, dict) else None
    return out


def tool_description():
    """The parts and buttons, for the compose_card tool's description."""
    return (
        'card = {header: {title, label?, line?}, parts: [{type: "facts", rows: [...]}, '
        '{type: "list", items: [...]}, ...], buttons?: [{kind, label, ...}], sources?: [{tool,args}]}. '
        'Parts: {type: "facts", rows:[{label,value,member?,bind?}]}, '
        '{type: "list", items:[{text,ref?:{kind:'
        + '|'.join(REF_KINDS) + ',id}}]} (a ref only for a real chore, task or list item), '
        '{type: "number", value,caption?,bind?}, {type: "times", rows:[{time,title}]}, '
        '{type: "people", members:[member id]}, '
        '{type: "image", source:' + '|'.join(IMAGE_SOURCES) + ',id}, {type: "note", text}. '
        'Rich parts name a real record and draw it well (photo, map, times) with no other fields: '
        '{type: "event", id, leg_id?}, {type: "place", event_id, leg_id?} (route map and leave by), '
        '{type: "dish", id}, {type: "person", id}, {type: "board", id}. '
        'Prefer a rich part whenever the answer is about one event, place, dish, person or board. '
        f'At most {MAX_PARTS} parts, {MAX_ROWS} rows, {MAX_ITEMS} items. '
        'Buttons (at most ' + str(MAX_BUTTONS) + '): {kind: "open_card", label,card,params}, '
        '{kind: "open_screen", label,screen:' + '|'.join(SCREENS) + '}, '
        '{kind: "reply", label,text}, {kind: "propose", label,action_type,summary,payload}. '
        'Plain text only: no links, no markup. '
        'To let the person keep the card fresh, list the read-only tools you read as sources '
        '[{tool,args}] (' + ', '.join(SOURCE_TOOLS) + ') and bind values to them: '
        'bind "<source index>:<field.path>" on a number or facts row, or each {from:path, ...fields} '
        'on a facts, list or times part. Source result shapes: ' + json.dumps(SOURCE_SHAPES)
    )
