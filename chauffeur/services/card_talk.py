"""Talking to the card: the screen context, beat offers and card links.

Argyle home (docs/design/argyle-home.md, piece 3). Three small contracts the
server and the phone share:

Screen context. An ask sent from Argyle home while a card is up carries the
card as the message's `context`:

    {'kind': 'card', 'card': <catalog id>, 'params': {...}}
    {'kind': 'built_card', 'card': <the built card as the phone holds it>}

`screen_context()` checks it (catalog cards through app_cards.validate, built
cards through built_cards.validate) and returns the compact form stored on the
message; anything else is None, and a bad context never refuses the message.
`context_prompt()` is the line the agent turn adds to its system prompt, so
"move that to 4" or "ask Dana" acts on what the person is looking at.

    {'kind': 'card', 'card', 'params', 'title'}
    {'kind': 'built_card', 'title', 'lines': [plain text, ...]}

Beat offers. `show_card` and `compose_card` take an optional `offer`, the one
action Argyle suggests above the card ("Ask Dana to cover it?"):

    {'label', 'action_type', 'summary', 'payload'}

`validate_offer()` checks it exactly like a built card's propose button, with
the label required. The reply's card carries it as `card['offer']`. Tapping it
is the person's yes: the server reads the offer from the stored message (never
from the phone), runs it through the action-proposal path and records

    card['offer']['outcome'] = {'status': 'done'|'pending'|'error', 'message'}

so a second tap or a redraw shows the outcome instead of acting twice.

Card links. A notification about something a card shows opens Argyle home
with that card up. `deep_link()` adds the card to the notification's existing
relative path, so a person without Argyle home still lands where they do today:

    deep_link('drive', {'event_id': 'ev1'}, '/app')
        -> '/app?card=drive&card_event_id=ev1'

The phone reads it with pwaCardFromQuery (static/pwa_cards.js), whose
PWA_CARD_PARAMS is pinned to the catalog's parameter names.

Run the tests from chauffeur/:  python tests/test_card_talk.py
"""
from urllib.parse import urlencode

from services import app_cards, built_cards

MAX_CONTEXT_LINES = 30
MAX_CONTEXT_CHARS = 1500
LINK_PREFIX = 'card_'
OUTCOMES = ('done', 'pending', 'error')


def deep_link(card_id, params=None, path='/app'):
    """`path` with the card added as `card=<id>` and `card_<param>=<value>`.
    Raises ValueError for a card or parameter the catalog refuses."""
    card_id, clean = app_cards.validate(card_id, params)
    query = [('card', card_id)] + [(LINK_PREFIX + k, v) for k, v in clean.items()]
    path = path or '/app'
    return path + ('&' if '?' in path else '?') + urlencode(query)


def _built_lines(card):
    lines = []
    header = card['header']
    for key in ('label', 'line'):
        if header.get(key):
            lines.append(header[key])
    for part in card['parts']:
        kind = part['type']
        if kind == 'facts':
            lines += [f"{r['label']}: {r['value']}" for r in part['rows']]
        elif kind == 'list':
            for item in part['items']:
                ref = item.get('ref')
                lines.append(item['text'] + (f" ({ref['kind']} {ref['id']})" if ref else ''))
        elif kind == 'number':
            lines.append(part['value'] + (f" {part['caption']}" if part.get('caption') else ''))
        elif kind == 'times':
            lines += [f"{r['time']} {r['title']}" for r in part['rows']]
        elif kind == 'people':
            lines.append('People: ' + ', '.join(part['members']))
        elif kind == 'note':
            lines.append(part['text'])
    out, used = [], 0
    for line in lines[:MAX_CONTEXT_LINES]:
        if used + len(line) > MAX_CONTEXT_CHARS:
            break
        out.append(line)
        used += len(line)
    return out


def screen_context(raw, member_ids=None):
    """The checked, compact screen context for a message, or None."""
    if not isinstance(raw, dict):
        return None
    try:
        if raw.get('kind') == 'card':
            card_id, params = app_cards.validate(raw.get('card'), raw.get('params'))
            return {'kind': 'card', 'card': card_id, 'params': params,
                    'title': app_cards.CATALOG[card_id]['title']}
        if raw.get('kind') == 'built_card' and isinstance(raw.get('card'), dict):
            held = {k: v for k, v in raw['card'].items() if k not in ('kind', 'as_of', 'offer')}
            card = built_cards.validate(held, member_ids=member_ids)
            return {'kind': 'built_card', 'title': card['header']['title'],
                    'lines': _built_lines(card)}
    except (ValueError, TypeError):
        return None
    return None


def context_prompt(ctx):
    """The system-prompt line for a screen context ('' for none)."""
    if not isinstance(ctx, dict):
        return ''
    tail = ("When they say that, this, it, there or then, they mean what this card shows. "
            "Read it with your tools before you act on it; never guess what it holds.\n")
    if ctx.get('kind') == 'card':
        params = ', '.join(f'{k}={v}' for k, v in (ctx.get('params') or {}).items())
        return (f"\nOn screen: the person is looking at the {ctx.get('title') or ctx.get('card')} card"
                + (f" ({params})" if params else '') + '. ' + tail)
    if ctx.get('kind') == 'built_card':
        rows = ''.join(f'- {line}\n' for line in ctx.get('lines') or [])
        return (f"\nOn screen: the person is looking at a card you made, \"{ctx.get('title')}\". "
                "It shows (a kind and id in parentheses name that item):\n" + rows + tail)
    return ''


def validate_offer(raw):
    """A checked beat offer, or ValueError with a plain sentence."""
    if not isinstance(raw, dict):
        raise ValueError('An offer must be an object.')
    if not isinstance(raw.get('label'), str) or not raw['label'].strip():
        raise ValueError('An offer needs a label, the question the button asks.')
    return built_cards.validate_proposal(raw)
