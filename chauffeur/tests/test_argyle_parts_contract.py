"""The parts list that the server and the phone share. Plain script."""
import json
import re
from pathlib import Path

CATALOG = json.loads((Path(__file__).resolve().parents[1] / 'static/argyle_parts.json').read_text(encoding='utf-8'))
HEX = re.compile(r'#[0-9a-f]{6}$')
WORN = {'hat': 'hats', 'glasses': 'glasses', 'scarf': 'scarves'}


def scenario_ids_are_unique_and_labelled():
    for key in ('tints', 'irises', 'finishes', 'eyes', *WORN.values()):
        rows = CATALOG[key]
        assert rows and len({r['id'] for r in rows}) == len(rows), key
        assert len({r['label'] for r in rows}) == len(rows), key


def scenario_colours_are_plain_hex():
    for key in ('tints', 'irises'):
        assert all(HEX.match(r['id']) for r in CATALOG[key]), key
    for key in WORN.values():
        assert all(HEX.match(r['color']) for r in CATALOG[key]), key


def scenario_default_is_todays_drop():
    look = CATALOG['default']
    assert set(look) == {'tint', 'iris', 'finish', 'eyes', *WORN}
    assert all(look[k] is None for k in WORN)
    source = (Path(__file__).resolve().parents[1] / 'static/argyle_character.js').read_text(encoding='utf-8')
    built_in = source.split('DEFAULT_LOOK = Object.freeze({', 1)[1].split('})', 1)[0]
    for key in ('tint', 'iris'):
        assert f"{key}: '{look[key]}'" in built_in, key
        assert look[key] in {r['id'] for r in CATALOG[key + ('s' if key == 'tint' else 'es')]}, key
    assert look['finish'] in {r['id'] for r in CATALOG['finishes']}
    assert look['eyes'] in {r['id'] for r in CATALOG['eyes']}


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('scenario_'):
            fn()
            print('  ok   ', name)
