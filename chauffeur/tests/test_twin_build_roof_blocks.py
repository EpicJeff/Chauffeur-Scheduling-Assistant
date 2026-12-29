"""The draft's roof comes from the blocks and the photos (brief
.superpowers/sdd/2026-11-08-house-editor-roofs-from-photos/task-5-brief.md;
spec docs/superpowers/specs/2026-11-08-house-editor-roofs-from-photos-design.md
sections 2, 3, 6 and 8).

In the draft step, after the draft fragment is merged (or after the per-level
fallback), the build computes blocks (services.twin_blocks), runs one
'photo_map' read per tagged photo (images: the block diagram PNG, then that
photo), then one 'roof_observe' read (images: the block diagram, then the
photos in order; context['photo_map'] keyed by zero-based photo index), builds
plan evidence from the draft's roof sections, calls
services.twin_roof_derive.derive_roof and replaces every draft roof section
that is not a porch roof and has no src.person with the derived sections.
Supported roof sections (the migrated awning) are kept. Each flag is logged once, plainly, and the
flags are stored on the draft step. roof_check is no longer called.
require_clear() runs before each read.

Flags on the step: step['roof_flags'] is a list of {block_rect, text, ...},
the same shape the build status exposes in Task 6 (plan Task 6 Interfaces:
roof_flags: [{block_rect, text}]).

The reader is a stub keyed by kind (built on test_twin_build's fake, as
test_twin_build_roof_check.py does): 'draft' and 'draft_level' answer the
recorded household draft (draft-main-house.json), 'draft_rooms' no rooms,
'outline' an error (the first look is disposable), 'finishes' no materials,
'photo_map' a per-photo answer chosen by which photo it is shown, and
'roof_observe' the household's round-2 observations with the third garage
corrected (tests/test_twin_roof_derive.py, test_household_truth), keyed by
the block ids the build supplies in context['blocks'] (matched to the
household blocks by rect). 'roof_check' answers no corrections, so the
current code runs through and the tests fail on the missing wiring.

Photos: front 22, right 26, left 23 and rear 20, as on the device; a pool-house
photo tagged to the main house stands in for Review Focus 2.

Run from chauffeur/:  env -u HA_BASE_URL python tests/test_twin_build_roof_blocks.py
"""
import base64
import copy
import io
import json
import os
import re
import sys
import tempfile
import traceback
from unittest.mock import patch

# Always a scratch data dir (the engine harness wipes its data dir); keep one
# an importing test module already made.
if not os.environ.get('CHAUFFEUR_DATA_DIR', '').startswith(tempfile.gettempdir()):
    os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_twin_build_roof_blocks_')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from services import twin_build as tb  # noqa: E402
from services import twin_store as ts  # noqa: E402
from services import twin_cost as tc  # noqa: E402
from services import twin_blocks, twin_plan  # noqa: E402
import test_twin_build as engine_tests  # noqa: E402
from test_twin_build import Reader, _pdf, check  # noqa: E402
from test_twin_roof_derive import HOUSE, _house_observations  # noqa: E402

RECORDED = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'twin_reads', 'recorded', 'claude')
READS = ('draft', 'draft_level', 'heights', 'photo_map', 'roof_observe', 'roof_check', 'draft_rooms')
NO_CORRECTIONS = {'changes': [], 'add': [], 'remove': [], 'notes': []}
HIDDEN = {'front': {'kind': 'hidden'}, 'rear': {'kind': 'hidden'},
          'left': {'kind': 'hidden'}, 'right': {'kind': 'hidden'}}
TOL = 1.0

# The household's blocks by the spike's letters (test_twin_roof_derive.HOUSE):
# A middle, B right upper, C left wing, D garage front, E rear right, F third garage.
TRUTH = {b['id']: b['rect'] for b in HOUSE}

# Porch roofs as read (draft-main-house.json): kept, never replaced.
PORCH_ROOFS = {'r_porch_shed': ('shed', None, 'y0', [14.33, 6.33, 37, 13.33]),
               'r_porch_gable': ('gable', 'y', None, [14.33, 6.33, 23.5, 14.33]),
               'r_screen': ('gable', 'y', None, [14.33, 50, 31, 66])}
# Draft sections that are not porch roofs and must not survive at their read rects.
REPLACED = {'r_garage': [37, 0, 59, 30], 'r_side': [57, 22, 70, 42],
            'r_rear': [43.33, 40, 59, 65.33], 'r_bkfst': [31, 48, 43.33, 59]}

COLOURS = {'front': (200, 60, 60), 'right': (60, 200, 60), 'left': (60, 60, 200),
           'rear': (200, 200, 60), 'pool': (60, 200, 200)}
HOUSE_PHOTOS = ('front', 'right', 'left', 'rear')
# What each photo shows, by the spike's block letters, left to right in the photo.
PHOTO_MAPS = {
    'front': ('front', [('C', ['front']), ('A', ['front']), ('B', ['front']), ('D', ['front', 'left']),
                        ('F', ['front'])]),
    'right': ('right', [('D', ['right']), ('F', ['right']), ('E', ['right'])]),
    'left': ('left', [('C', ['left', 'front']), ('A', ['left'])]),
    'rear': ('rear', [('E', ['rear', 'left']), ('A', ['rear']), ('C', ['rear'])]),
}


# --- fixtures, reader and helpers ----------------------------------------------

def recorded(name):
    with open(os.path.join(RECORDED, name), encoding='utf-8') as f:
        return json.load(f)


def _fixture_blocks():
    """The household's blocks from the recorded draft, as test_twin_blocks builds them."""
    plan, _ = twin_plan.normalize({'units': 'ft', 'buildings': [recorded('draft-main-house.json')['building']]})
    return twin_blocks.blocks(plan['buildings'][0])


def _near(rect, want, tol=TOL):
    return (isinstance(rect, (list, tuple)) and len(rect) == 4
            and all(abs(float(a) - float(b)) <= tol for a, b in zip(rect, want)))


def _letter(rect):
    """The spike letter of the household block at rect, or None (a sliver)."""
    best = None
    for letter, want in TRUTH.items():
        gap = max(abs(float(a) - float(b)) for a, b in zip(rect, want))
        if gap <= 1.5 and (best is None or gap < best[0]):
            best = (gap, letter)
    return best[1] if best else None


def _observations(**overrides):
    """Round-2 observations (the third garage corrected); the middle's front
    dormer carries the rough centre and width the read asks for."""
    obs = _house_observations()
    obs['A']['sides']['front'] = {'kind': 'dormer', 'centre': 30, 'width': 15}
    for letter, value in overrides.items():
        obs[letter] = value
    return obs


def _jpeg(colour):
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (64, 48), colour).save(buf, format='JPEG')
    return buf.getvalue()


class BlocksReader(Reader):
    """Answers the recorded household draft by kind; photo_map by which photo
    it is shown; roof_observe with the given observations by block rect."""

    def __init__(self, labels, observations=None, trace=None):
        super().__init__()
        self.draft = recorded('draft-main-house.json')
        self.labels = labels                     # photo b64 -> label
        self.observations = _observations() if observations is None else observations
        self.trace = trace
        self.kinds = []
        self.seen = []

    def _ids(self, context):
        return {_letter(b['rect']): b['id'] for b in context.get('blocks') or []
                if isinstance(b, dict) and _letter(b.get('rect') or [0, 0, 0, 0])}

    def __call__(self, kind, images, context, *, run, step):
        self.kinds.append(kind)
        if self.trace is not None and kind != 'outline':
            self.trace.append(kind)
        self.seen.append({'kind': kind, 'step': step, 'images': len(images),
                          'mimes': [i.get('mime') for i in images],
                          'photos': [self.labels.get(i.get('b64')) for i in images],
                          'context': copy.deepcopy(context)})
        if kind in ('draft', 'draft_level'):
            return copy.deepcopy(self.draft)
        if kind == 'draft_rooms':
            return {'rooms': [], 'walls': []}
        if kind == 'outline':
            return {'error': 'The model did not answer in 120 s.'}
        if kind == 'finishes':
            return {'materials': {}}
        if kind == 'roof_check':
            return copy.deepcopy(NO_CORRECTIONS)
        if kind == 'heights':
            return {'photos': []}
        if kind == 'facade_measure':
            return {'skipped': True}
        if kind in ('porch_measure', 'roof_measure'):
            return {'photos': [], 'unsupported': []}
        if kind == 'photo_map':
            label = self.labels.get(images[-1].get('b64')) if images else None
            if label not in PHOTO_MAPS:
                return {'from_side': 'none', 'blocks': []}
            ids = self._ids(context)
            side, blocks = PHOTO_MAPS[label]
            return {'from_side': side, 'blocks': [{'id': ids[letter], 'sides': list(sides)}
                                                  for letter, sides in blocks if letter in ids]}
        if kind == 'roof_observe':
            out = {}
            for b in context.get('blocks') or []:
                letter = _letter(b['rect'])
                out[b['id']] = copy.deepcopy(self.observations.get(letter, {'sides': HIDDEN}))
            return {'blocks': out}
        return super().__call__(kind, images, context, run=run, step=step)


def _main_house(photos=HOUSE_PHOTOS):
    """The Main house as the household set it up: two floor pages, a roof page
    and the given tagged photos. Returns {photo b64: label}."""
    engine_tests._fresh()
    source = ts.save_source('drawing', 'house.pdf', _pdf(3))   # legacy upload: Main house, id house
    ts.set_page_roles([
        {'source': source, 'page': 1, 'role': 'floor', 'level': 'Main floor', 'box': None, 'building': 'house'},
        {'source': source, 'page': 2, 'role': 'floor', 'level': 'Second floor', 'box': None, 'building': 'house'},
        {'source': source, 'page': 3, 'role': 'roof', 'level': None, 'box': None, 'building': 'house'}])
    labels = {}
    for label in photos:
        sid = ts.save_source('photo', f'{label}.jpg', _jpeg(COLOURS[label]), part='house')
        labels[ts.source_images(sid)[0]['b64']] = label
    check(len(labels) == len(photos), ('test setup: every photo is its own image', len(labels)))
    return labels


def _house():
    return next(b for b in ts.current()['buildings'] if b['id'] == 'house')


def _trouble(st):
    return [e for e in st['events'] if e['type'] in ('error', 'question')][-3:]


def _read_rect(section):
    return (section.get('read_geometry') or {}).get('rect') or section['rect']


def _at(house, rect, tol=0.05):
    return [s for s in house['roof']['sections'] if _near(_read_rect(s), rect, tol)]


def _roof(house):
    return sorted((s['kind'], s.get('ridge'), s.get('low_side'), [round(v, 2) for v in _read_rect(s)],
                   s.get('ends'), s.get('state')) for s in house['roof']['sections'])


def _end(section, end):
    ends = section.get('ends') or {}
    return ends.get(end, 'hip' if section['kind'] == 'hip' else 'gable')


def _order(reader):
    return [k for k in reader.kinds if k in READS]


def _without_metered_details(trace):
    pairs = list(zip(trace[::2], trace[1::2]))
    check(len(trace) == 2 * len(pairs) and all(checkpoint == 'clear' for checkpoint, _ in pairs), trace)
    return [value for pair in pairs if pair[1] not in ('draft_tiles', 'stair_detail') for value in pair]


def _calls(reader, kind):
    return [c for c in reader.seen if c['kind'] == kind]


def _build(reader):
    """Inline build with no pauses expected: a flag never pauses."""
    b = tb.start({'part': 'house'}, reader=reader, inline=True)
    st = tb.status(b)
    check(st['state'] == 'done', ('the build finishes without a pause', st['state'], st.get('pause'), _trouble(st)))
    return b, st


def _draft_step(st):
    return next(s for s in st['steps'] if s['kind'] == 'draft')


def _flags(st):
    flags = _draft_step(st).get('roof_flags')
    check(isinstance(flags, list), ('the draft step stores its roof flags as step["roof_flags"]',
                                    sorted(_draft_step(st))))
    for f in flags:
        rect = f.get('block_rect') if isinstance(f, dict) else None
        check(isinstance(f, dict) and isinstance(f.get('text'), str) and isinstance(rect, (list, tuple))
              and len(rect) == 4 and all(isinstance(v, (int, float)) for v in rect),
              ('each flag is {block_rect, text}', f))
    return flags


def _flag_for(flags, rect):
    return [f for f in flags if _near(f['block_rect'], rect)]


def _plain(flags, blocks):
    ids = {b['id']: b['rect'] for b in blocks}
    for f in flags:
        text = f['text']
        check(text.strip() and text[0].isupper() and text.rstrip()[-1] in '.!?', ('a flag is a plain sentence', text))
        check('roof-' not in text and not re.search(r'\b[Bb]lock [A-Z]\b', text)
              and not re.search(r'[\[\]{}_=<>|]', text), ('a flag names no id', text))
        own = next((bid for bid, rect in ids.items() if _near(f['block_rect'], rect)), None)
        if own and own != 'A':   # 'A' is also the article
            check(not re.search(rf'\b{own}\b', text), ('a flag names no block letter', text))


def _logged_once(build_events, flags, why):
    """Each flag has its one plain line: a text is logged at least once and
    never more often than flags carry it. Returns the counts."""
    lines = [e for e in build_events if e['type'] == 'log']
    counts = {}
    for text in sorted({f['text'] for f in flags}):
        hits = [e for e in lines if e.get('text') == text]
        carried = sum(f['text'] == text for f in flags)
        check(1 <= len(hits) <= carried, (why, 'each flag is logged once', text, len(hits), carried))
        check(all(e.get('step') == 'draft' for e in hits), (why, 'the flag line belongs to the draft step', hits))
        counts[text] = len(hits)
    return counts


def _main_sections(house):
    """The one main section over each household block, by spike letter."""
    out = {}
    for letter, rect in TRUTH.items():
        found = [s for s in house['roof']['sections'] if _near(_read_rect(s), rect)]
        check(len(found) == 1, ('one roof section over the block', letter, rect, _roof(house)))
        check(found[0].get('state') != 'ghost', ('the derived section settles', letter, found[0].get('why')))
        out[letter] = found[0]
    return out


def _no_hip(house):
    for s in house['roof']['sections']:
        check(s['kind'] != 'hip' and 'hip' not in (s.get('ends') or {}).values(),
              ('there are no hips anywhere', s['kind'], s.get('ends'), _read_rect(s)))


def _map_entries(call, labels_by_photo=None):
    """roof_observe's photo_map as [(label of the photo at that index, entry)]."""
    photo_map = call['context'].get('photo_map')
    check(isinstance(photo_map, dict), ('roof_observe gets the photo map in context["photo_map"]',
                                        sorted(call['context'])))
    out = []
    for key, entry in photo_map.items():
        index = int(key)
        check(0 <= index and 1 + index < call['images'],
              ('a photo map index names a photo among roof_observe\'s images', key, call['images']))
        out.append((call['photos'][1 + index], entry))
    return out


def _check_entry(label, entry, ids):
    """The entry for the photo at that index is that photo's own answer, never another's."""
    side, blocks = PHOTO_MAPS[label]
    check(isinstance(entry, dict) and entry.get('from_side') == side,
          ('the map entry is the answer for the photo at that index', label, entry))
    check([b.get('id') for b in entry.get('blocks') or []] == [ids[l] for l, _ in blocks if l in ids],
          ('the map entry lists that photo\'s blocks in order', label, entry))


# --- tests ---------------------------------------------------------------------

def test_reads_in_order():
    labels = _main_house()
    reader = BlocksReader(labels)
    _build(reader)
    check(_order(reader) == ['draft', 'heights', 'heights', 'heights',
                             'photo_map', 'photo_map', 'photo_map', 'photo_map', 'roof_observe',
                             'draft_rooms', 'draft_rooms'],
          ('three heights reads without measurements precede the roof photo reads', reader.kinds))
    check('roof_check' not in reader.kinds, ('roof_check is no longer called', reader.kinds))
    blocks = _fixture_blocks()
    maps = _calls(reader, 'photo_map')
    for call in maps:
        check(call['step'] == 'draft', ('photo_map runs inside the draft step', call['step']))
        check(call['images'] == 2 and call['mimes'][0] == 'image/png' and call['photos'][1] in HOUSE_PHOTOS,
              ('photo_map sees the block diagram, then one photo', call['mimes'], call['photos']))
        given = [b.get('rect') for b in call['context'].get('blocks') or []]
        check(all(any(_near(r, b['rect']) for r in given) for b in blocks),
              ('photo_map context["blocks"] holds every block with its rect', given))
    check(sorted(c['photos'][1] for c in maps) == sorted(HOUSE_PHOTOS),
          ('each photo is mapped once', [c['photos'] for c in maps]))
    observe = _calls(reader, 'roof_observe')[0]
    check(observe['step'] == 'draft', ('roof_observe runs inside the draft step', observe['step']))
    check(observe['images'] == 1 + len(HOUSE_PHOTOS) and observe['mimes'][0] == 'image/png'
          and sorted(observe['photos'][1:]) == sorted(HOUSE_PHOTOS),
          ('roof_observe sees the block diagram, then the photos', observe['mimes'], observe['photos']))
    given = observe['context'].get('blocks') or []
    check(all(any(_near(g.get('rect'), b['rect']) for g in given) for b in blocks),
          ('roof_observe context["blocks"] holds every block', given))
    ids = {_letter(g['rect']): g['id'] for g in given if _letter(g['rect'])}
    entries = _map_entries(observe)
    check(sorted(label for label, _ in entries) == sorted(HOUSE_PHOTOS),
          ('every photo is in the map once', [label for label, _ in entries]))
    for label, entry in entries:
        _check_entry(label, entry, ids)
    measure = _calls(reader, 'roof_measure')
    check(len(measure) == 1 and measure[0]['mimes'][0] == 'image/png'
          and measure[0]['photos'][1:] == observe['photos'][1:]
          and len(measure[0]['context']['openings']) >= 2, measure)
    check(reader.kinds.index('porch_measure') < reader.kinds.index('roof_measure'), reader.kinds)


def test_derived_roof_replaces_draft_roof():
    labels = _main_house()
    reader = BlocksReader(labels)
    _build(reader)
    house = _house()
    _no_hip(house)
    by = _main_sections(house)
    # Middle: side gable, gable end on its left.
    check((by['A']['kind'], by['A'].get('ridge')) == ('gable', 'x') and _end(by['A'], 'x0') == 'gable',
          ('the middle is a side gable with its gable end on the left', by['A']))
    # Left wing: side gable, gable end facing left.
    check((by['C']['kind'], by['C'].get('ridge')) == ('gable', 'x') and _end(by['C'], 'x0') == 'gable',
          ('the left wing is a side gable facing left', by['C']))
    # Right upper: side gable (the draft read it as a hip).
    check((by['B']['kind'], by['B'].get('ridge')) == ('gable', 'x'), ('the right upper is a side gable', by['B']))
    # Garage wing: front-facing gable.
    check((by['D']['kind'], by['D'].get('ridge')) == ('gable', 'y') and _end(by['D'], 'y0') == 'gable',
          ('the garage wing is a front-facing gable', by['D']))
    # Third garage: gable end to the right, ridge parallel to the street.
    check((by['F']['kind'], by['F'].get('ridge')) == ('gable', 'x') and _end(by['F'], 'x1') == 'gable',
          ('the third garage has its gable end to the right, ridge along the street', by['F']))
    # The front dormer over the upper windows: centre about 30, about 15 wide.
    dormers = [s for s in house['roof']['sections'] if s['kind'] == 'gable' and s.get('ridge') == 'y'
               and abs(s['plate'] - 20) <= 0.01 and _read_rect(s)[1] <= 14.5
               and abs((_read_rect(s)[0] + _read_rect(s)[2]) / 2 - 30) <= 1]
    check(len(dormers) == 1, ('the middle has one front gable dormer at about 30 ft', _roof(house)))
    d = _read_rect(dormers[0])
    check(abs((d[2] - d[0]) - 15) <= 1 and dormers[0].get('state') != 'ghost',
          ('the dormer is about 15 ft wide and settles', d, dormers[0].get('why')))

    # Porch roofs stay as read.
    for sid, (kind, ridge, low, rect) in PORCH_ROOFS.items():
        found = _at(house, rect)
        check(len(found) == 1, ('a porch roof is kept', sid, _roof(house)))
        check((found[0]['kind'], found[0].get('ridge'), found[0].get('low_side')) == (kind, ridge, low)
              and found[0].get('state') != 'ghost', ('the porch roof keeps its read form', sid, found[0]))
    # The other draft sections are replaced, not kept beside the derived ones.
    for sid, rect in REPLACED.items():
        check(not _at(house, rect), ('a draft roof section is replaced by the derived roof', sid, _roof(house)))
    # The awning keeps its span, depth, eave and wall beside the derived garage.
    awnings = [s for s in house['roof']['sections'] if s.get('support')]
    check(len(awnings) == 1 and awnings[0].get('state') != 'ghost',
          ('the awning is kept as an ordinary supported roof', awnings))
    shade = awnings[0]
    source = reader.draft['building']['roof']['extensions'][0]
    check(not house['roof'].get('extensions') and
          (shade['kind'], shade['support']['kind'], shade['support']['count'],
           shade.get('thickness_ft'), shade.get('fascia')) == ('shed', 'bracket', source['brackets'], .3, False),
          ('the awning keeps its ordinary slab and bracket record', shade))
    rect = shade['rect']
    check(abs(rect[0]-source['x0']) < .01 and abs(rect[2]-source['x1']) < .01
          and abs(rect[3]-rect[1]-source['depth']) < .01 and abs(shade['plate']-source['eave']) < .01,
          ('the awning keeps the read geometry', shade, source))
    host = next((w for w in house['walls'] if w['id'] == shade.get('host', {}).get('wall')), None)
    check(host is not None and host['level'] == shade['level'], ('the host wall exists on its floor', shade, host))
    garage = _read_rect(by['D'])
    check(abs(host['from'][1]-host['to'][1]) < .1 and abs(host['from'][1]-garage[1]) < .1
          and garage[0] <= (rect[0]+rect[2])/2 <= garage[2],
          ('the awning sits at the derived garage front wall', shade, host, garage))


def test_no_photos_no_reads():
    _main_house(photos=())
    trace = []
    real = tc.require_clear

    def counted():
        trace.append('clear')
        return real()

    reader = BlocksReader({}, trace=trace)
    with patch.object(tc, 'require_clear', side_effect=counted):
        b, st = _build(reader)
    check(_order(reader) == ['draft', 'draft_rooms', 'draft_rooms'],
          ('no photos: no photo_map, no roof_observe, no roof_check', reader.kinds))
    check(_without_metered_details(trace)[:4] == ['clear', 'draft', 'clear', 'draft_rooms'],
          ('nothing is checked or spent for a photo read', trace))
    step = _draft_step(st)
    check(abs(step['estimate'] - (tc.estimate('draft', 3) + tc.estimate('outline', 1))) < 0.005,
          ('the estimate is the draft and the first look only', step['estimate']))
    check(tc.entries() == [], 'no cost is recorded')

    house = _house()
    _no_hip(house)
    by = _main_sections(house)
    # The plan evidence decides the ridge: the draft section that overlaps the block most.
    for letter, ridge in (('A', 'y'), ('B', 'x'), ('C', 'x'), ('D', 'y'), ('E', 'y'), ('F', 'x')):
        check((by[letter]['kind'], by[letter].get('ridge')) == ('gable', ridge),
              ('with no photos the plan gives the ridge and every end is a gable', letter,
               by[letter]['kind'], by[letter].get('ridge')))
    flags = _flags(st)
    blocks = _fixture_blocks()
    for blk in blocks:
        check(_flag_for(flags, blk['rect']), ('every block is flagged', blk['id'], blk['rect'], flags))
    _plain(flags, blocks)
    _logged_once(st['events'], flags, 'no photos')


def test_unrelated_photo_ignored():
    labels = _main_house(photos=('front', 'pool', 'right', 'left', 'rear'))
    pool = next(b64 for b64, label in labels.items() if label == 'pool')
    reader = BlocksReader(labels)
    _build(reader)
    maps = _calls(reader, 'photo_map')
    check(sorted(c['photos'][1] for c in maps) == sorted(labels.values()),
          ('every tagged photo, the pool-house one too, gets a photo_map read', [c['photos'] for c in maps]))
    observe = _calls(reader, 'roof_observe')
    check(len(observe) == 1, ('one roof_observe read', reader.kinds))
    check(observe[0]['images'] == 5, ('only the diagram and four house photos are observed', observe[0]))
    ids = {_letter(g['rect']): g['id'] for g in observe[0]['context'].get('blocks') or [] if _letter(g['rect'])}
    entries = _map_entries(observe[0])
    check('pool' not in [label for label, _ in entries],
          ('the photo that shows none of the blocks is left out of the map', [label for label, _ in entries]))
    check(sorted(label for label, _ in entries) == sorted(HOUSE_PHOTOS),
          ('the four house photos stay in the map', [label for label, _ in entries]))
    for label, entry in entries:
        check(entry.get('from_side') != 'none' and entry.get('blocks'),
              ('no map entry says it shows nothing', label, entry))
        _check_entry(label, entry, ids)
    check(pool in labels, 'test setup')
    # It is ignored, never mapped wrongly: the roof still comes out right.
    house = _house()
    _no_hip(house)
    by = _main_sections(house)
    check((by['A'].get('ridge'), by['F'].get('ridge'), by['D'].get('ridge')) == ('x', 'x', 'y'),
          ('the roof is derived from the house photos', _roof(house)))


def test_unseen_end_flagged_never_pauses():
    labels = _main_house()
    # The third garage: only its front slope is seen; its right end is not.
    third = {'sides': {**copy.deepcopy(HIDDEN), 'front': {'kind': 'slope'}}, 'pitch': 8,
             'slope_vs_neighbours': 'same'}
    reader = BlocksReader(labels, observations=_observations(F=third))
    bid, st = _build(reader)
    check(not _trouble(st) and st.get('pause') is None, ('a flag never pauses or asks', _trouble(st), st.get('pause')))
    house = _house()
    by = _main_sections(house)
    f = by['F']
    check((f['kind'], f.get('ridge')) == ('gable', 'x') and _end(f, 'x1') == 'gable',
          ('the unseen right end is made a gable', f['kind'], f.get('ridge'), f.get('ends')))
    flags = _flags(st)
    mine = _flag_for(flags, TRUTH['F'])
    check(mine, ('the third garage is flagged', flags))
    # R17: the right upper's unseen ends are shared, so they decide nothing.
    check(not any('not visible' in f['text'] for f in _flag_for(flags, TRUTH['B'])),
          ('shared right upper ends are not flagged', flags))
    blocks = _fixture_blocks()
    _plain(flags, blocks)
    first = _logged_once(st['events'], flags, 'first settle')

    # Settling the cached draft again never logs a flag twice.
    build = tb._BUILDS[bid]
    step = next(s for s in build['steps'] if s['kind'] == 'draft')
    for _ in range(2):
        result = json.loads(tb._cache_path(build, step).read_text(encoding='utf-8'))
        with ts.LIFECYCLE, tb._LOCK:
            tb._settle(build, step, result)
    again = _logged_once(build['events'], flags, 'repeated settles')
    check(again == first, ('settling the cached draft again logs no flag line again', first, again))
    check(reader.kinds.count('roof_observe') == 1, ('settling a cached result never rereads', reader.kinds))


def test_estimate_and_checkpoint():
    labels = _main_house()
    trace = []
    real = tc.require_clear

    def counted():
        trace.append('clear')
        return real()

    reader = BlocksReader(labels, trace=trace)
    with patch.object(tc, 'require_clear', side_effect=counted):
        _, st = _build(reader)
    trace = _without_metered_details(trace)
    end = trace.index('draft_rooms') + 1 if 'draft_rooms' in trace else len(trace)
    check(trace[:end] == ['clear', 'draft'] + ['clear', 'heights'] * 3 + ['clear', 'photo_map'] * len(HOUSE_PHOTOS)
          + ['clear', 'roof_observe'] + ['clear', 'facade_measure'] * min(6, len(HOUSE_PHOTOS))
          + ['clear', 'porch_measure', 'clear', 'roof_measure', 'clear', 'draft_rooms'],
          ('one require_clear before each read', trace[:end]))

    draft = _calls(reader, 'draft')[0]
    maps = _calls(reader, 'photo_map')
    observe = _calls(reader, 'roof_observe')
    check(len(maps) == len(HOUSE_PHOTOS) and len(observe) == 1, ('test setup: the photo reads ran', reader.kinds))
    photo_map = sum(tc.estimate('photo_map', c['images']) for c in maps)
    roof_observe = tc.estimate('roof_observe', observe[0]['images'])
    heights = 3 * tc.estimate('heights', len(HOUSE_PHOTOS))
    porch_measure = tc.estimate('porch_measure', len(HOUSE_PHOTOS))
    facade_measure = min(6, len(HOUSE_PHOTOS)) * tc.estimate('facade_measure', 2)
    facade_calls = _calls(reader, 'facade_measure')
    check(len(facade_calls) == min(6, len(HOUSE_PHOTOS)) and all(c['images'] == 2 for c in facade_calls),
          ('one sketch and photo per facade read', facade_calls))
    roof_measure = tc.estimate('roof_measure', 1 + 2 * len(HOUSE_PHOTOS))
    gable_trace = tc.estimate_gable_trace(len(HOUSE_PHOTOS))
    wanted = (tc.estimate('draft', draft['images']) + tc.estimate('outline', 1) + photo_map
              + roof_observe + heights + porch_measure + facade_measure + roof_measure
              + gable_trace)
    step = _draft_step(st)
    check(isinstance(step.get('estimate'), (int, float)) and abs(step['estimate'] - wanted) < 0.005,
          ('the draft step estimate includes each photo read, no roof_check',
           step.get('estimate'), wanted))

    # The sheets estimate (main._house_editor_sheets, called directly) carries the same reads.
    import main
    build_estimate = main._house_editor_sheets()['estimates']['build']['house']
    check('roof_check' not in build_estimate, ('the build estimate drops roof_check', build_estimate))
    check(abs(build_estimate.get('photo_map', -1) - photo_map) < 0.005
          and abs(build_estimate.get('heights', -1) - heights) < 0.005
          and abs(build_estimate.get('roof_observe', -1) - roof_observe) < 0.005
          and abs(build_estimate.get('porch_measure', -1) - porch_measure) < 0.005
          and abs(build_estimate.get('facade_measure', -1) - facade_measure) < 0.005
          and abs(build_estimate.get('roof_measure', -1) - roof_measure) < 0.005
          and abs(build_estimate.get('gable_trace', -1) - gable_trace) < 0.005,
          ('the build estimate has photo_map per photo and roof_observe', build_estimate, photo_map, roof_observe))
    details = tb.detail_estimates([r for r in ts.page_roles() if r['role'] == 'floor'])
    check(all(build_estimate[kind] == estimate for kind, estimate in details.items()), build_estimate)
    total = (build_estimate['draft'] + build_estimate['draft_rooms'] + photo_map + roof_observe + heights
             + porch_measure + facade_measure + roof_measure + gable_trace
             + tc.estimate('finishes', len(HOUSE_PHOTOS)) + sum(details.values()))
    check(abs(build_estimate['total'] - total) < 0.005, ('the total adds the photo reads', build_estimate, total))


def test_conflicts_without_photo_indices_and_missing_block():
    labels = _main_house()

    class PartialReader(BlocksReader):
        def __call__(self, kind, images, context, **kwargs):
            out = super().__call__(kind, images, context, **kwargs)
            if kind == 'roof_observe':
                ids = self._ids(context)
                out['blocks'][ids['C']]['sides']['left'] = [{'kind': 'gable_end'}, {'kind': 'slope'}]
                del out['blocks'][ids['F']]
            return out

    reader = PartialReader(labels)
    _, st = _build(reader)
    by = _main_sections(_house())
    flags = _flags(st)
    check(any('looks different between photos' in f['text'] for f in _flag_for(flags, TRUTH['C'])), flags)
    check(any('not visible' in f['text'] for f in _flag_for(flags, TRUTH['F'])), flags)
    check(by['A']['ridge'] == 'x' and by['D']['ridge'] == 'y',
          ('a missing block does not discard the other observations', by))
    check(not any('could not be checked' in e.get('text', '') for e in st['events']), st['events'])


def test_plan_evidence_requires_overlapping_nonporch_source():
    _main_house(photos=())
    reader = BlocksReader({})
    # A low porch roof remains, but there is no main roof anywhere in the read.
    reader.draft['building']['roof']['sections'] = [s for s in reader.draft['building']['roof']['sections']
                                                   if s['id'] == 'r_porch_shed']
    reader.draft['building']['roof']['sections'].append(
        {'id': 'unrelated', 'kind': 'gable', 'ridge': 'x', 'rect': [1000, 1000, 1020, 1020],
         'plate': 10, 'pitch': 13, 'overhang': 1})
    reader.draft['building']['roof']['extensions'] = []
    real = tb.twin_roof_derive.derive_roof
    seen = []

    def derive(blocks, observations, evidence, choices):
        seen.append(copy.deepcopy(evidence))
        return real(blocks, observations, evidence, choices)

    with patch.object(tb.twin_roof_derive, 'derive_roof', side_effect=derive):
        _build(reader)
    check(seen and all(not e.get('ridge') and 'pitch' not in e for e in seen[0].values()), seen)
    check(all(s['pitch'] != 3 for s in _house()['roof']['sections'] if s.get('block')),
          ('a porch pitch is never assigned to an unroofed block', _roof(_house())))


def test_person_dormer_edit_does_not_choose_block():
    from services import twin_edit
    labels = _main_house()
    _build(BlocksReader(labels))
    before = _house()
    dormer = next(s for s in before['roof']['sections'] if s.get('dormer_of'))
    check('block' not in dormer, ('a dormer is marked only with dormer_of', dormer))
    baseline = {letter: (s['kind'], s['ridge'], s['pitch']) for letter, s in _main_sections(before).items()}
    twin_edit.save({'op': 'set', 'piece': dormer['id'], 'building': 'house', 'field': 'pitch', 'value': 11}, 'tester')
    # Also exercise a dormer saved by the previous version, which copied block.
    def legacy(plan):
        d = next(s for s in plan['buildings'][0]['roof']['sections'] if s['id'] == dormer['id'])
        d['block'] = list(d.pop('dormer_of'))
        return plan
    ts.update_current(legacy, 'edit')
    _build(BlocksReader(labels))
    after = _house()
    check({letter: (s['kind'], s['ridge'], s['pitch']) for letter, s in _main_sections(after).items()} == baseline,
          ('editing a dormer leaves every block choice unchanged', _roof(after)))
    kept = [s for s in after['roof']['sections'] if s['id'] == dormer['id']]
    check(len(kept) == 1 and kept[0]['pitch'] == 11 and kept[0]['src'].get('person'), kept)


def test_first_block_rebuild_moves_person_gable_window():
    from services import twin_edit
    from test_twin_build_draft import DraftReader, _drawn_house, _accept_all
    _drawn_house(photos=0)
    reader = DraftReader()
    # In this legacy read the garage carrier continues rearward; the plan
    # evidence agrees with the window's front-facing gable.
    next(s for s in reader.answer['building']['roof']['sections'] if s['id'] == 'right_block')['ridge'] = 'y'
    # Seed the pre-block building through the real draft merge/build path.
    with patch.object(tb, '_read_roof_blocks', side_effect=lambda build, step, reader, ticket, result: result):
        bid = tb.start({'part': 'house'}, reader=reader, inline=True)
        check(_accept_all(bid)['state'] == 'done', 'legacy draft builds')
    opening = next(o for o in _house()['openings'] if o.get('section'))
    twin_edit.save({'op': 'set', 'piece': opening['id'], 'building': 'house', 'field': 'sill',
                    'value': opening['sill'] + .1}, 'tester')
    saved = next(o for o in _house()['openings'] if o['id'] == opening['id'])
    bid = tb.start({'part': 'house'}, reader=reader, inline=True)
    check(_accept_all(bid)['state'] == 'done', 'the first block rebuild finishes')
    after = _house()
    kept = next(o for o in after['openings'] if o['id'] == opening['id'])
    check(kept.get('state') != 'ghost' and kept['sill'] == saved['sill'] and kept['src'].get('person'), kept)
    host = next(s for s in after['roof']['sections'] if s['id'] == kept['section'])
    check(host.get('block') and host['id'] != opening['section'], ('the window moves to a block carrier', host))
    for block in twin_blocks.blocks(after):
        roofs = [s for s in after['roof']['sections'] if _near(_read_rect(s), block['rect'])]
        check(len(roofs) == 1, ('one roof per block after the first migration', block, roofs))
    check(not any(s['id'] == opening['section'] for s in after['roof']['sections']),
          'the person window does not protect an obsolete roof')


def test_legacy_person_carrier_drops_generated_dormer():
    from services import twin_edit
    from test_twin_build_draft import DraftReader, _drawn_house, _accept_all
    _drawn_house(photos=0)
    with patch.object(tb, '_read_roof_blocks', side_effect=lambda build, step, reader, ticket, result: result):
        bid = tb.start({'part': 'house'}, reader=DraftReader(), inline=True)
        check(_accept_all(bid)['state'] == 'done', 'legacy draft builds')
    main = next(s for s in _house()['roof']['sections'] if s['plate'] > 15 and s['ridge'] == 'x')
    twin_edit.save({'op': 'set', 'piece': main['id'], 'building': 'house', 'field': 'pitch', 'value': 7}, 'tester')
    bid = tb.start({'part': 'house'}, reader=DraftReader(), inline=True)
    check(_accept_all(bid)['state'] == 'done', 'legacy person carrier rebuilds')
    house = _house()
    check(any(s['id'] == main['id'] and s['pitch'] == 7 for s in house['roof']['sections']),
          ('the legacy person carrier survives', _roof(house)))
    check(not any(s.get('dormer_of') and _near(s['dormer_of'], main['rect'])
                  and not s.get('src', {}).get('person') for s in house['roof']['sections']),
          ('a dropped generated carrier does not leave its dormer', _roof(house)))


def test_unmatched_attachments_stay_located_ghosts():
    _main_house(photos=())
    from test_twin_build_draft import DraftReader
    reader = DraftReader()
    # Put the original garage roof far away, retaining its window and awning.
    source = next(s for s in reader.answer['building']['roof']['sections'] if s['id'] == 'front_wing')
    source['rect'] = [137, 0, 159, 30]
    for o in reader.answer['building']['openings']:
        if o.get('section') == 'front_wing':
            o['x'] += 100
    extension = reader.answer['building']['roof']['extensions'][0]
    extension['x0'] += 100
    extension['x1'] += 100
    _, st = _build(reader)
    house = _house()
    windows = [o for o in house['openings'] if o.get('section') and o.get('x', 0) > 100]
    check(windows and all(o.get('state') == 'ghost' and o.get('position') and o.get('why') for o in windows), windows)
    awnings = [s for s in house['roof']['sections'] if s.get('support')]
    check(len(awnings) == 1 and awnings[0].get('state') == 'ghost' and awnings[0].get('why'), awnings)
    check(not house['roof'].get('extensions') and awnings[0]['support']['kind'] == 'bracket',
          ('the unmatched attachment stays an ordinary supported roof', awnings))
    check(awnings[0]['rect'][0] > 100 and not awnings[0].get('host') and awnings[0].get('position'),
          ('an unrelated awning stays located and never binds to the first wall', awnings[0]))


def test_multi_image_photo_estimates_match_build():
    labels = _main_house(photos=('front',))
    real = ts.source_images

    def images(source, *args, **kwargs):
        result = real(source, *args, **kwargs)
        return result * 6 if result and result[0].get('b64') in labels else result

    metadata = copy.deepcopy(ts.sources())
    for source in metadata:
        if source['kind'] == 'photo':
            source['image_count'] = 6
    with patch.object(ts, 'source_images', side_effect=images), patch.object(ts, 'sources', return_value=metadata):
        reader = BlocksReader(labels)
        _, st = _build(reader)
        import main
        estimate = main._house_editor_sheets()['estimates']['build']['house']
    check(len(_calls(reader, 'photo_map')) == 6, reader.kinds)
    check(estimate['photo_map'] == 6 * tc.estimate('photo_map', 2)
          and estimate['roof_observe'] == tc.estimate('roof_observe', 7)
          and estimate['heights'] == 3 * tc.estimate('heights', 6)
          and estimate['porch_measure'] == tc.estimate('porch_measure', 6)
          and estimate['facade_measure'] == 6 * tc.estimate('facade_measure', 2)
          and estimate['roof_measure'] == tc.estimate('roof_measure', 13)
          and estimate['gable_trace'] == tc.estimate_gable_trace(6)
          and estimate['draft'] == tc.estimate('draft', _calls(reader, 'draft')[0]['images']), estimate)
    expected = tc.estimate('draft', _calls(reader, 'draft')[0]['images']) + tc.estimate('outline', 1)
    check(abs(_draft_step(st)['estimate'] - expected - estimate['photo_map'] - estimate['roof_observe']
              - estimate['heights'] - estimate['porch_measure'] - estimate['facade_measure']
              - estimate['roof_measure'] - estimate['gable_trace']) < .005,
          ('both estimates count images', _draft_step(st), estimate))


def test_cross_gable_evidence_ignores_touching_wing_and_porch():
    _main_house(photos=())
    reader = BlocksReader({})
    common = {'kind': 'gable', 'plate': 20, 'pitch': 8, 'overhang': 1}
    reader.draft['building']['roof']['sections'] = [
        {**common, 'id': 'main', 'ridge': 'x', 'rect': [14.33, 13.33, 37.33, 52]},
        {**common, 'id': 'centre-front', 'ridge': 'y', 'rect': [22.665, 13.33, 37.335, 31]},
        {**common, 'id': 'touching-wing', 'ridge': 'y', 'rect': [37.33, 19.33, 59, 43]},
        {**common, 'id': 'porch', 'ridge': 'y', 'rect': [15, 14, 21, 24]},
    ]
    reader.draft['building']['roof']['extensions'] = []
    reader.draft['building']['porches'] = [
        {'polygon': [[15, 14], [21, 14], [21, 24], [15, 24]], 'floor': 10}]
    seen = []
    real = tb.twin_roof_derive.derive_roof
    def derive(blocks, observations, evidence, choices):
        result = real(blocks, observations, evidence, choices)
        seen.append((copy.deepcopy(blocks), copy.deepcopy(evidence), copy.deepcopy(result[0])))
        return result
    with patch.object(tb.twin_roof_derive, 'derive_roof', side_effect=derive):
        _, st = _build(reader)
    check(not _trouble(st) and seen, st)
    blocks, evidence, sections = seen[0]
    middle = next(b for b in blocks if _near(b['rect'], TRUTH['A'], 1.5))
    dormers = evidence[middle['id']]['dormers']
    check(len(dormers) == 1, ('only the centre-front cross gable is dormer evidence', dormers))
    check(dormers[0]['side'] == 'front' and abs(dormers[0]['centre'] - 30) < .1
          and abs(dormers[0]['width'] - 14.67) < .1, dormers)
    check(any(s.get('parent_block_rect') and abs((s['rect'][0] + s['rect'][2]) / 2 - 30) < .1
              for s in sections), sections)


def test_garbage_observation_uses_drawings_and_logs_once():
    # Reject unusable parses before missing context blocks can mask failure.
    for raw in ({'blocks': 'x'}, {'blocks': {'A': {'pitch': 8}}}):
        fragment, problems = tb._roof_observations(raw, {'blocks': [{'id': 'A'}]})
        check(not tb.twin_reads._usable('roof_observe', fragment, problems), (fragment, problems))
        check(not fragment.get('blocks'), ('no padding of an unusable answer', fragment))
    labels = _main_house()
    class GarbageReader(BlocksReader):
        def __call__(self, kind, *args, **kwargs):
            if kind == 'roof_observe':
                return {'blocks': 'x'}
            return super().__call__(kind, *args, **kwargs)
    observed = []
    derive = tb.twin_roof_derive.derive_roof
    def record(blocks, observations, evidence, choices):
        observed.append(copy.deepcopy(observations))
        return derive(blocks, observations, evidence, choices)
    with patch.object(tb.twin_roof_derive, 'derive_roof', side_effect=record):
        bid, status = _build(GarbageReader(labels))
    check(status['state'] == 'done' and observed == [{}], (status, observed))
    line = 'The roofs could not be checked against the photos; they follow the drawings.'
    check(sum(e.get('text') == line for e in status['events']) == 1, status['events'])
    check(any('not visible' in f['text'] for f in _flags(status)), _flags(status))
    build = tb._BUILDS[bid]
    step = next(s for s in build['steps'] if s['kind'] == 'draft')
    result = json.loads(tb._cache_path(build, step).read_text(encoding='utf-8'))
    with ts.LIFECYCLE, tb._LOCK:
        tb._settle(build, step, result)
    check(sum(e.get('text') == line for e in build['events']) == 1, build['events'])


def test_remapped_person_window_uses_merged_carrier_id():
    labels = _main_house()
    _build(BlocksReader(labels))
    plan = ts.current()
    house = next(b for b in plan['buildings'] if b['id'] == 'house')
    target = next(s for s in house['roof']['sections'] if s.get('block') and _near(s['block'], TRUTH['C']))
    opening = next(o for o in house['openings'] if o.get('section') == target['id'] and o.get('gable') == 'front')
    legacy = copy.deepcopy(target)
    legacy['id'] = 'earlier-left-carrier'
    legacy['rect'][2] -= 3
    legacy.pop('block', None)
    legacy['src']['step'] = 'draft'
    legacy['read_geometry'] = {'rect': list(legacy['rect'])}
    house['roof']['sections'].append(legacy)
    opening['section'] = legacy['id']
    opening['src']['person'] = True
    oid, target_id = opening['id'], target['id']
    ts.push_round(twin_plan.normalize(plan)[0], 'build')
    _build(BlocksReader(labels))
    house = _house()
    kept = next(o for o in house['openings'] if o['id'] == oid)
    check(kept['section'] == target_id and any(s['id'] == kept['section'] for s in house['roof']['sections']), kept)
    check(kept.get('state') != 'ghost' and kept['src'].get('person'), kept)
    check(not any(s['id'] == legacy['id'] for s in house['roof']['sections']), house['roof']['sections'])


def test_measurement_precedence_and_alignment():
    from services.twin_roof_derive import derive_roof, _ridge
    blocks = [{'id': name, 'rect': rect, 'level': 'down', 'plate': 9}
              for name, rect in (('A', [0, 0, 30, 20]), ('B', [30, 1, 58, 17]))]
    observations = {'A': {'sides': {'left': {'kind': 'gable_end'}}}}
    measurement = {'height': 15, 'error': .7, 'pitch': 7.2, 'pitch_error': .84, 'ridge': 'x',
                   'ends': {'x0': 'gable'}, 'photos': ['1']}
    data = {'blocks': {'A': measurement}, 'flags': []}
    check(derive_roof(blocks, observations, {}, []) == derive_roof(blocks, observations, {}, [], None),
          'Omitting measurements and passing None give the same roof.')
    sections, _ = derive_roof(blocks, observations, {}, [], data)
    check(sections[0]['pitch'] == 7.2 and sections[0]['pitch_source'] == 'photos', sections)
    check(abs(_ridge(sections[0])[0] - _ridge(sections[1])[0]) < 1e-8, sections)
    for source in ('drawn', 'elevation'):
        sections, _ = derive_roof(blocks, observations, {'A': {'pitch': 10, 'pitch_source': source}}, [], data)
        check(sections[0]['pitch'] == 10 and sections[0]['pitch_source'] == source, sections)
    sections, _ = derive_roof(blocks, observations, {}, [{'rect': blocks[0]['rect'], 'pitch': 11}], data)
    check(sections[0]['pitch'] == 11 and sections[0]['pitch_source'] == 'person', sections)


def test_measured_ends_keep_drawings_and_choices_quiet():
    from services.twin_roof_derive import derive_roof
    block = {'id': 'A', 'rect': [0, 0, 36, 20], 'level': 'down', 'plate': 9}
    observed = {'A': {'sides': {'left': {'kind': 'slope'}}}}
    measured = {'ridge': 'x', 'ends': {'x0': 'hip'}, 'pitch': 8, 'pitch_error': 1,
                'height': 15.7, 'error': 1, 'photos': ['1']}
    data = {'blocks': {'A': measured}, 'flags': [{'block': 'A', 'text': 'Check the front eave.'}]}
    plan = {'ridge': 'x', 'kind': 'gable', 'ends': {'x0': 'gable'}, 'pitch': 8}
    for source in (None, 'drawn', 'elevation', 'default', 'photos'):
        drawn = source in (None, 'drawn', 'elevation')
        evidence = {**plan, 'pitch_source': source}
        sections, flags = derive_roof([block], observed, {'A': evidence}, [], data)
        check(sections[0]['ends']['x0'] == ('gable' if drawn else 'hip'), (source, sections))
        check(len(flags) == 1 and 'Check the front eave.' in flags[0]['text'], flags)
        check(('kept the gable' in flags[0]['text']) == drawn, flags)
    choice = {'rect': block['rect'], 'kind': 'gable', 'pitch': 7}
    sections, flags = derive_roof([block], observed, {'A': plan}, [choice], data)
    check(sections[0]['pitch'] == 7 and not flags, (sections, flags))


def test_measured_direction_beats_guesses_and_formats_photo_list():
    from services.twin_roof_derive import derive_roof

    block = {'id': 'A', 'rect': [0, 0, 28, 20], 'level': 'down', 'plate': 9}
    measured = {'ridge': 'x', 'ends': {'x0': 'hip'}, 'pitch': 11, 'pitch_error': .5,
                'height': 18.2, 'error': 1, 'photos': ['4', '5', '6']}
    flag = 'Check the front eave.'
    data = {'blocks': {'A': measured}, 'flags': [{'block': 'A', 'text': flag + ' ' + flag}]}
    guess = {'ridge': 'y', 'kind': 'shed', 'low_side': 'x0', 'pitch': 6, 'pitch_source': 'default'}
    sections, flags = derive_roof([block], {}, {'A': guess}, [], data)
    check(sections[0]['ridge'] == 'x' and sections[0]['ends']['x0'] == 'hip', sections)
    check(len(flags) == 1 and 'photos 4, 5 and 6' in flags[0]['text'], flags)
    check(flags[0]['text'].count(flag) == 1, flags)
    for evidence in ({**guess, 'pitch_source': 'drawn'}, {**guess, 'pitch_source': 'elevation'}):
        sections, _ = derive_roof([block], {}, {'A': evidence}, [], data)
        check(sections[0]['kind'] == 'shed' and sections[0]['low_side'] == 'x0', sections)
    gambrel = {'break_ft': 4, 'lower_pitch': 20}
    sections, _ = derive_roof([block], {}, {'A': {'kind': 'gable', 'ridge': 'y', 'gambrel': gambrel}}, [], data)
    check(sections[0]['ridge'] == 'y' and sections[0]['gambrel'] == gambrel, sections)


def test_saved_union_requires_clearance_and_no_member_edits():
    from test_twin_roof_photos import A, SPAN
    floors = {'down': 0, 'up': 10}
    saved = {'rect': A['rect'], 'kind': 'gable', 'ridge': 'x', 'plate': 9, 'pitch': 5}
    newer = {'rect': SPAN[0]['rect'], 'kind': 'hip', 'ridge': 'x', 'pitch': 7}
    rear = [dict(SPAN[0], rect=[0, 10, 40, 24]), dict(SPAN[1], rect=[0, 0, 40, 10])]
    for choice, member_edit in ((saved, []), (saved, [dict(newer, rect=rear[0]['rect'])])):
        blocks, _, covered = tb._merge_photo_roofs(rear, {}, [choice, *member_edit], [], None, {}, floors=floors)
        check(blocks == rear and not covered, (blocks, covered))
        if member_edit:
            sections, _ = tb.twin_roof_derive.derive_roof(blocks, {}, {}, [choice, *member_edit])
            check(sections[0]['kind'] == 'hip' and sections[0]['pitch'] == 7, sections)
    steep = {**saved, 'pitch': 12}
    protected = {**steep, 'block': steep['rect']}
    for picks, sections in (([steep], []), ([], [protected])):
        blocks, _, covered = tb._merge_photo_roofs(SPAN, {}, picks, sections, None, {}, floors=floors)
        check(len(blocks) == 1 and covered, (blocks, covered))
        for extra_picks, extra_sections in (([newer], []), ([], [{**newer, 'block': newer['rect']}])):
            blocks, _, covered = tb._merge_photo_roofs(
                SPAN, {}, [*picks, *extra_picks], [*sections, *extra_sections], None, {}, floors=floors)
            check(blocks == SPAN and not covered, (blocks, covered))
    for fields in ({'kind': 'hip'}, {'ends': {'x0': 'hip'}}, {'plate': 5},
                   {'kind': 'shed', 'low_side': 'x0'}, {'kind': 'flat'}):
        blocks, _, covered = tb._merge_photo_roofs(SPAN, {}, [{**steep, **fields}], [], None, {}, floors=floors)
        check(blocks == SPAN and not covered, (fields, blocks, covered))


def test_smaller_photo_span_does_not_veto_a_saved_dormer_parent():
    from services import twin_roof_photos
    from test_twin_roof_photos import A, SPAN

    parent = {'rect': A['rect'], 'kind': 'gable', 'ridge': 'x', 'pitch': 12, 'pitch_source': 'photos'}
    span = twin_roof_photos.span_block(SPAN[:2], SPAN, ridge='x')
    measurements = {'merges': [span], 'blocks': {span['id']: {'pitch': 11}}}
    roofs, _, _ = tb._merge_photo_roofs(SPAN, {}, [], [], measurements, {}, floors={'down': 0, 'up': 10},
                                        dormer_parents=[parent])
    check(len(roofs) == 1 and roofs[0]['rect'] == A['rect'] and roofs[0]['carried_pitch'] == (12, 'photos'),
          roofs)


def _attic_draft():
    from test_twin_roof_photos import ATTIC
    building = copy.deepcopy(ATTIC)
    building['id'] = 'house'
    building['name'] = 'Invented house'
    building.update(rooms=[], stairs=[], roof={'sections': [], 'extensions': []})
    for wall in building['walls']:
        wall.update(height=9, thickness=.5)
    for level, name in zip(building['levels'], ('Ground floor', 'Upper floor')):
        level['name'] = name
        for i, (a, b) in enumerate(zip(level['outline'], level['outline'][1:] + level['outline'][:1])):
            if any(w['level'] == level['id'] and {tuple(w['from']), tuple(w['to'])} == {tuple(a), tuple(b)}
                   for w in building['walls']):
                continue
            building['walls'].append({'id': f"{level['id']}-{i}", 'level': level['id'],
                                      'from': a, 'to': b, 'exterior': True, 'kind': 'exterior',
                                      'height': level['ceiling'], 'thickness': .5})
    return building


def test_saved_union_small_refit_and_porch_overlap():
    from test_twin_roof_photos import A, SPAN
    floors = {'down': 0, 'up': 10}
    pick = {**A, 'kind': 'gable', 'ridge': 'x', 'pitch': 9}
    refitted = [dict(SPAN[0], rect=[0, 8, 40, 17.5]), SPAN[1],
                dict(SPAN[2], rect=[0, 17.5, 40, 24])]
    porch = {'rect': [7, -5, 22, .3], 'kind': 'shed', 'pitch': 4}
    for original, sections in ((refitted, []), (SPAN, [porch])):
        blocks, _, _ = tb._merge_photo_roofs(original, {}, [pick], sections, None, {}, floors=floors)
        check(len(blocks) == 1, (original, sections, blocks))
    for reach, expected in ((.3, False), (.5, True)):
        profiles = tb._roof_photo_blocks(SPAN, {}, {b['id']: {} for b in SPAN}, [],
                                        [dict(porch, rect=[7, -5, 22, reach])])
        check(profiles[1]['protected'] == expected, profiles)


def _attic_sources(building, *, photo=False, second_photo=False):
    from PIL import Image
    from test_twin_roof_photos import SIZE
    engine_tests._fresh()
    sheet = ts.save_source('drawing', 'attic.pdf', _pdf(2))
    ts.set_page_roles([{'source': sheet, 'page': i, 'role': 'floor', 'building': 'house',
                        'box': None, 'level': level['name']} for i, level in enumerate(building['levels'], 1)])
    if photo:
        raster = io.BytesIO()
        Image.new('RGB', SIZE, 'tan').save(raster, format='JPEG')
        ts.save_source('photo', 'attic.jpg', raster.getvalue(), part='house')
        if second_photo:
            raster = io.BytesIO()
            Image.new('RGB', SIZE, 'blue').save(raster, format='JPEG')
            ts.save_source('photo', 'attic-detail.jpg', raster.getvalue(), part='house')
    return sheet


def test_legacy_roof_still_checks_real_warnings():
    from test_twin_build_draft import DraftReader
    building = _attic_draft()
    sheet = _attic_sources(building)
    legacy = {'id': 'old-roof', 'rect': [0, 0, 40, 24], 'level': 'down',
              'kind': 'hip', 'ridge': 'y', 'pitch': 7, 'plate': 9, 'overhang': 1}
    building['roof']['sections'] = [legacy]
    reader = DraftReader(answer={'building': building})
    with patch.object(tb, '_read_roof_blocks', side_effect=lambda build, step, reader, ticket, result: result):
        build = tb.start({'part': 'house', 'compose': False}, reader=reader, inline=True)
        check(engine_tests._accept_all(build)['state'] == 'done', tb.status(build))
    plan = ts.current()
    house = next(b for b in plan['buildings'] if b['id'] == 'house')
    roof = house['roof']['sections'][0]
    roof.pop('block', None)
    roof.update(src={'person': True, 'sheet': sheet, 'page': 1}, read_geometry={'rect': list(legacy['rect'])})
    ts.push_round(plan, 'build')
    build = tb.start({'part': 'house', 'compose': False}, reader=reader, inline=True)
    state = engine_tests._accept_all(build)
    cached = json.loads(tb._cache_path(state, _draft_step(state)).read_text(encoding='utf8'))['roof_blocks']
    check(cached.get('legacy_lines'), cached)
    check(any(issue['kind'] == 'hip_point' for issue in cached['issues']), cached)


def test_merged_roof_person_edits():
    from services import twin_edit, twin_roof_photos
    from test_twin_build_draft import DraftReader
    from test_twin_roof_photos import A, marks, pose

    building = _attic_draft()

    class Reader(DraftReader):
        skip = False
        dormer = False
        separate_claim = False
        reread = None

        def __call__(self, kind, images, context, *, run, step):
            if kind in ('heights', 'porch_measure'):
                return {'photos': [], 'unsupported': []}
            if kind == 'photo_map':
                return {'from_side': 'front', 'blocks': [{'id': b['id'], 'sides': ['front']}
                                                         for b in context['blocks']]}
            if kind == 'roof_observe':
                front = min(context['blocks'], key=lambda b: b['rect'][1])
                return {'blocks': {front['id']: {'sides': {
                    'front': {'kind': 'dormer', 'centre': 19, 'width': 6}}}} if self.dormer and not self.skip else {}}
            if kind == 'roof_measure':
                if self.skip:
                    return {'skipped': True}
                blocks = context['blocks']
                shot = marks(twin_roof_photos.contexts(building, blocks), pose(),
                             points=((0, 12, 21), (40, 12, 21)), ids=[b['id'] for b in blocks],
                             eave=((6, 0, 9), (33, 0, 9)))
                ctx = twin_roof_photos.contexts(building, blocks)
                front = min(blocks, key=lambda b: b['rect'][1])['id']
                upper = max(blocks, key=lambda b: b['plate'])['id']
                photos = [shot]
                if self.reread == 'member':
                    photos = [marks(ctx, pose(), ids=[upper],
                                    points=((0, 12.5, 21), (40, 12.5, 21)),
                                    eave=((6, 8, 18), (33, 8, 18)))]
                if self.reread in ('break', 'unsolved break'):
                    shot['roofs'] = []
                    shot['breaks'] = [[front, upper]]
                    if self.reread == 'unsolved break':
                        shot['openings'] = shot['openings'][:1]
                if self.reread == 'no eave':
                    shot['roofs'][0].pop('eaves')
                if self.reread == 'one ridge end':
                    shot['roofs'][0]['ridge']['ends_seen'][0] = False
                if self.reread == 'front eave flag':
                    photos = [marks(ctx, pose(), ids=[front], points=None,
                                    eave=((6, 0, 11), (33, 0, 11)))]
                if len(context['photo_sizes']) == 2:
                    detail = (marks(ctx, pose(), index=1, ids=[front, upper],
                                    points=((0, 12, 26), (40, 12, 26)))
                              if self.reread == 'partial conflict'
                              else {'photo': 1, 'openings': [], 'roofs': [], 'breaks': []})
                    photos.append(detail)
                if self.separate_claim:
                    front = min(blocks, key=lambda b: b['rect'][1])
                    separate = marks(twin_roof_photos.contexts(building, blocks), pose(), points=None,
                                     ids=[front['id']], eave=((6, 0, 14), (33, 0, 14)))
                    shot['roofs'].extend(separate['roofs'])
                return {'photos': photos, 'unsupported': []}
            return super().__call__(kind, images, context, run=run, step=step)

    def build(reader):
        state = engine_tests._accept_all(tb.start({'part': 'house', 'compose': False}, reader=reader, inline=True))
        check(state['state'] == 'done', state)
        cached = json.loads(tb._cache_path(state, _draft_step(state)).read_text(encoding='utf8'))['roof_blocks']
        check(not cached.get('derive_error'), cached)
        return _house()['roof']['sections'], cached

    def edit(section, field, value):
        twin_edit.save({'op': 'set', 'building': 'house', 'piece': section['id'],
                        'field': field, 'value': value}, 'tester')

    for main_edit in (None, ('pitch', 11), ('pitch', 7), ('kind', 'hip')):
        _attic_sources(building, photo=True)
        reader = Reader(answer={'building': building})
        reader.dormer = main_edit in (None, ('pitch', 11))
        sections, _ = build(reader)
        main = next(s for s in sections if s.get('block') == A['rect'])
        if main_edit:
            edit(main, *main_edit)
            reader.separate_claim = True
        if reader.dormer:
            dormer = next(s for s in sections if s.get('dormer_of'))
            edit(dormer, 'pitch', 10)
        for skipped in (False, True) if main_edit is None else (False,):
            reader.skip = skipped
            sections, cached = build(reader)
            main_roofs = [s for s in sections if not s.get('dormer_of')]
            check(len(main_roofs) == 1 and main_roofs[0].get('block') == A['rect'], (main_edit, skipped, sections))
            if skipped:
                check(abs(main_roofs[0]['pitch'] - 12) < .1 and main_roofs[0]['pitch_source'] == 'photos',
                      main_roofs)
                check(not cached['issues'], cached['issues'])
            if reader.dormer:
                kept = next((s for s in sections if s['id'] == dormer['id']), {})
                check(kept.get('pitch') == 10 and kept.get('state') != 'ghost', (main_edit, skipped, sections))
            if main_edit:
                check(main_roofs[0][main_edit[0]] == main_edit[1] and not cached['flags'], (main_edit, cached))
                check(any(issue['kind'] == 'upper_walls_cut' for issue in cached['issues']), (main_edit, cached))

    def dormer_flags(did):
        return [f for f in _house()['flags'] if f.get('piece') == did]

    for mode in ('no eave', 'one ridge end', 'front eave flag', 'unsolved break',
                 'break', 'member', 'partial conflict'):
        _attic_sources(building, photo=True, second_photo=mode == 'partial conflict')
        reader = Reader(answer={'building': building})
        reader.dormer = True
        sections, _ = build(reader)
        main = next(s for s in sections if s.get('block') == A['rect'])
        dormer = next(s for s in sections if s.get('dormer_of'))
        did = dormer['id']
        edit(dormer, 'pitch', 10)
        reader.reread = mode
        sections, cached = build(reader)
        main_roofs = [s for s in sections if not s.get('dormer_of')]
        if mode in ('no eave', 'one ridge end', 'front eave flag', 'unsolved break'):
            check(len(main_roofs) == 1, (mode, sections))
            check(main_roofs[0]['pitch'] == main['pitch'] and main_roofs[0]['pitch_source'] == 'photos',
                  (mode, main_roofs))
            check(any(s['id'] == did and s['pitch'] == 10 for s in sections), (mode, sections))
            check(not dormer_flags(did), (mode, dormer_flags(did)))
            continue

        check(sorted(s['plate'] for s in main_roofs) == [9, 9, 18], (mode, sections))
        check(not cached['issues'], cached['issues'])
        flags = dormer_flags(did)
        check(len(flags) == 1 and 'now separate roofs' in flags[0]['text'], (mode, flags))
        if mode == 'break':
            check(flags[0]['at'] == [20, 4], flags)
            edit(main_roofs[-1], 'overhang', 2)
            check(dormer_flags(did) == flags, dormer_flags(did))
            lost = next(d for d in _house()['dormers'] if d['id'] == did)
            check(lost['why'] == flags[0]['text'], lost)
            current_round = ts.rounds()[-1]['id']
            twin_edit.save({'op': 'delete', 'building': 'house', 'id': did}, 'tester')
            check(not dormer_flags(did), dormer_flags(did))
            ts.revert(current_round)
            check(dormer_flags(did) == flags and any(d['id'] == did for d in _house()['dormers']), _house())
        if mode in ('break', 'member'):
            flag = flags[0]
            twin_edit.save({'op': 'set', 'building': 'house', 'field': 'flag_ok',
                            'value': {'index': _house()['flags'].index(flag), 'text': flag['text'], 'flag': flag}},
                           'tester')
            check(not dormer_flags(did) and flag in _house()['checked_flags'], _house()['flags'])
            edit(main_roofs[-1], 'overhang', 2.5)
            check(not dormer_flags(did), dormer_flags(did))
            build(reader)
            check(not dormer_flags(did) and flag in _house()['checked_flags'], _house()['flags'])

    lower = copy.deepcopy(building)
    lower['levels'] = lower['levels'][:1]
    lower['walls'] = [w for w in lower['walls'] if w['level'] == 'down']
    sheet = _attic_sources(lower)
    sections, _ = build(Reader(answer={'building': lower}))
    edit(sections[0], 'pitch', 5)
    ts.set_page_roles([{'source': sheet, 'page': i, 'role': 'floor', 'building': 'house',
                        'box': None, 'level': level['name']} for i, level in enumerate(building['levels'], 1)])
    sections, cached = build(Reader(answer={'building': building}))
    check(len(sections) == 1 and sections[0]['pitch'] == 5, sections)
    check(not cached['flags'] and any(i['kind'] == 'upper_walls_cut' for i in cached['issues']), cached)


def test_photo_roof_resume_and_keep_merged_edit():
    from services import twin_edit, twin_place, twin_roof_photos
    from test_twin_build_draft import DraftReader
    from test_twin_roof_photos import A, marks, pose

    building = _attic_draft()

    class Reader(DraftReader):
        def __init__(self):
            super().__init__(answer={'building': building})
            self.photo_calls = 0
            self.fail = True
            self.skip = False

        def __call__(self, kind, images, context, *, run, step):
            if kind in ('heights', 'porch_measure'):
                return {'photos': [], 'unsupported': []}
            if kind == 'photo_map':
                return {'from_side': 'front', 'blocks': [{'id': b['id'], 'sides': ['front']}
                                                         for b in context['blocks']]}
            if kind == 'roof_observe':
                return {'blocks': {}}
            if kind == 'roof_measure':
                self.photo_calls += 1
                if self.fail:
                    self.fail = False
                    tb.stop(run)
                    raise TimeoutError('invented read timeout')
                if self.skip:
                    return {'skipped': True}
                ids = [b['id'] for b in context['blocks']]
                check(len(ids) == 3, context['blocks'])
                metrology = twin_roof_photos.contexts(building, context['blocks'])
                shot = marks(metrology, pose(), points=((0, 12, 21), (40, 12, 21)), ids=ids,
                             eave=((6, 0, 9), (33, 0, 9)))
                return {'photos': [shot], 'unsupported': []}
            return super().__call__(kind, images, context, run=run, step=step)

    _attic_sources(building, photo=True)
    reader = Reader()
    build = tb.start({'part': 'house', 'compose': False}, reader=reader, inline=True)
    state = engine_tests._accept_all(build)
    check(state['state'] == 'stopped' and reader.photo_calls == 1, state)
    path = tb._cache_path(state, _draft_step(state))
    cached = json.loads(path.read_text(encoding='utf8'))
    check(cached.get('roof_measure_pending') and not cached['roof_blocks'].get('roof_contract'), cached.keys())
    with patch.object(twin_roof_photos, 'recommendations', side_effect=ValueError('invented calculation failure')) as calc:
        settle = tb._settle
        def interrupt(build, step, *args, **kwargs):
            if step['kind'] == 'draft':
                raise RuntimeError('invented interruption after the roof calculation')
            return settle(build, step, *args, **kwargs)

        with patch.object(tb, '_settle', side_effect=interrupt):
            for _ in range(3):
                tb.resume(build, reader=reader, inline=True)
                check(tb.status(build)['state'] in ('failed', 'stopped'), tb.status(build))
                cached = json.loads(path.read_text(encoding='utf8'))
                check(cached.get('roof_measure_pending') and cached['roof_blocks'].get('roof_read'), cached.keys())
        check(calc.call_count == 3 and reader.photo_calls == 2, (calc.call_count, reader.photo_calls))
    cached['roof_blocks']['roof_contract'] = 1
    cached.pop('roof_measure_pending', None)
    cached.pop('roof_blocks_pending', None)
    path.write_text(json.dumps(cached), encoding='utf8')
    with patch.object(tb, '_settle', side_effect=interrupt):
        tb.resume(build, reader=reader, inline=True)
        upgraded = json.loads(path.read_text(encoding='utf8'))
        check(upgraded['roof_blocks']['roof_contract'] == 3 and reader.photo_calls == 3, upgraded.keys())
    tb.resume(build, reader=reader, inline=True)
    state = engine_tests._accept_all(build)
    check(state['state'] == 'done' and reader.photo_calls == 3, state)
    house = _house()
    sections = house['roof']['sections']
    check(len(sections) == 1 and sections[0]['block'] == A['rect']
          and sections[0]['pitch_source'] == 'photos', (sections, _trouble(state)))
    roof = copy.deepcopy(sections[0])
    cached = json.loads(path.read_text(encoding='utf8'))
    check(not cached.get('roof_measure_pending'), cached.keys())
    check(not cached['roof_blocks']['issues'], cached['roof_blocks']['issues'])
    pose_ft = {'offset': [0, 0], 'angle': 0}
    survey = {'projections': [{'side': 'front', 'feet': 3.25, 'label': "3' 3\""}]}
    for evidence in (survey, survey, {}, survey):
        twin_place.apply_survey(house, evidence, pose_ft)
        check(house['roof']['sections'] == [roof], house['roof'])
    twin_edit.save({'op': 'set', 'building': 'house', 'piece': roof['id'],
                    'field': 'pitch', 'value': 11}, 'p1')
    reader.skip = True
    state = engine_tests._accept_all(tb.start({'part': 'house', 'compose': False}, reader=reader, inline=True))
    check(state['state'] == 'done', state)
    sections = _house()['roof']['sections']
    check(len(sections) == 1 and sections[0]['block'] == A['rect'] and sections[0]['pitch'] == 11, sections)
    photo = next(source['id'] for source in ts.sources() if source['kind'] == 'photo')
    ts.set_photo_tags(photo, [])
    photo_calls = reader.photo_calls
    state = engine_tests._accept_all(tb.start({'part': 'house', 'compose': False}, reader=reader, inline=True))
    check(state['state'] == 'done' and reader.photo_calls == photo_calls, state)
    sections = _house()['roof']['sections']
    check(len(sections) == 1 and sections[0]['block'] == A['rect'] and sections[0]['pitch'] == 11, sections)


def test_roof_read_appends_only_successful_overlays_in_photo_order():
    from PIL import Image
    from services import twin_porch_photos, twin_roof_photos
    from test_twin_build_draft import DraftReader
    from test_twin_porch_metrology import photo_house, pixel_marks, SIZE

    building = photo_house()
    building['roof']['sections'] = [
        {'id': 'body', 'kind': 'gable', 'rect': [-8, 0, 33, 21], 'plate': 10, 'pitch': 5,
         'ridge': 'x', 'overhang': .75},
        {'id': 'cover', 'kind': 'shed', 'rect': [2, -7, 20, 0], 'plate': 9, 'pitch': 2,
         'low_side': 'y0', 'overhang': .75},
    ]
    geometry = twin_porch_photos.contexts(building)
    calls = []

    class OverlayReader(DraftReader):
        def __call__(self, kind, images, context, *, run, step):
            if kind == 'heights':
                return {'photos': []}
            if kind == 'photo_map':
                return {'from_side': 'front', 'blocks': [{'id': b['id'], 'sides': ['front']}
                                                         for b in context['blocks']]}
            if kind == 'roof_observe':
                return {'blocks': {}}
            if kind == 'porch_measure':
                rows = [pixel_marks(geometry, photo=i) for i in range(len(images))]
                rows[1]['openings'] = rows[1]['openings'][:1]
                return {'photos': rows, 'unsupported': []}
            if kind == 'roof_measure':
                calls.append((images, context))
                return {'photos': [], 'unsupported': []}
            return super().__call__(kind, images, context, run=run, step=step)

    engine_tests._fresh()
    sheet = ts.save_source('drawing', 'invented.pdf', _pdf(1))
    ts.set_page_roles([{'source': sheet, 'page': 1, 'role': 'floor', 'building': 'house',
                        'box': None, 'level': 'Ground floor'}])
    sources = []
    for i, shade in enumerate((35, 75, 115, 155)):
        buf = io.BytesIO()
        Image.new('RGB', SIZE, (shade,) * 3).save(buf, 'JPEG')
        sources.append(ts.save_source('photo', f'invented-{i}.jpg', buf.getvalue(), part='house'))
    photo_images = [ts.source_images(source)[0] for source in sources]
    overlay = twin_roof_photos.overlay

    def draw(raster, *args):
        if raster.getpixel((0, 0))[0] == 115:
            raise OSError('invented overlay failure')
        return overlay(raster, *args)

    with patch.object(twin_roof_photos, 'overlay', side_effect=draw):
        state = engine_tests._accept_all(tb.start({'part': 'house', 'compose': False},
                                                  reader=OverlayReader(answer={'building': building}), inline=True))
    check(state['state'] == 'done' and len(calls) == 1, (state['state'], _trouble(state), len(calls)))
    images, context = calls[0]
    check(context['overlay_photos'] == [0, 3], context['overlay_photos'])
    check(context['known_openings'] == [0, 2, 3], context['known_openings'])
    check(len(images) == 7 and images[1:5] == photo_images, 'All clean photos must precede the overlays.')
    for image, shade in zip(images[5:], (35, 155)):
        check(image['mime'] == 'image/jpeg', image['mime'])
        with Image.open(io.BytesIO(base64.b64decode(image['b64']))) as raster:
            check(raster.size == SIZE and raster.getpixel((0, 0))[0] == shade, raster.size)


def test_saved_span_ignores_single_block_measurement():
    from services import twin_roof_derive, twin_roof_photos
    from test_twin_roof_photos import SPAN

    span = twin_roof_photos.span_block(SPAN, SPAN)
    span['carried_pitch'] = (12, 'photos')
    measured = {'blocks': {span['id']: {'height': 21, 'error': .2, 'pitch': 8, 'pitch_error': .2,
                                        'ridge': 'x', 'ends': {}, 'photos': ['1']}}}
    for evidence, expected in (({}, (12, 'photos')),
                               ({'pitch': 10, 'pitch_source': 'drawn'}, (10, 'drawn')),
                               ({'pitch': 11, 'pitch_source': 'elevation'}, (11, 'elevation'))):
        sections, _ = twin_roof_derive.derive_roof([span], {}, {span['id']: evidence}, [], measured)
        section = sections[0]
        check((section['pitch'], section['pitch_source']) == expected, section)


def test_roof_overlay_request_budget():
    from services.twin_draft import MAX_REQUEST_B64

    diagram = {'b64': 'A' * 1024}
    photos = [{'b64': 'B' * (5 * 1024 * 1024)}] * 3
    overlays = [{'b64': 'C' * (2 * 1024 * 1024)}] * 3
    images, indices = tb._roof_measure_images(diagram, photos, overlays, [0, 1, 2])
    check(images == [diagram, *photos, overlays[0]] and indices == [0], (len(images), indices))
    over_limit = [*photos, photos[0]]
    images, indices = tb._roof_measure_images(diagram, over_limit, overlays, [0, 1, 2])
    check(images == [diagram, *over_limit] and not indices, (len(images), indices))
    check(sum(len(image['b64']) for image in images) > MAX_REQUEST_B64, len(images))


TESTS = (
    test_saved_span_ignores_single_block_measurement,
    test_roof_overlay_request_budget,
    test_measurement_precedence_and_alignment,
    test_measured_ends_keep_drawings_and_choices_quiet,
    test_measured_direction_beats_guesses_and_formats_photo_list,
    test_saved_union_requires_clearance_and_no_member_edits,
    test_smaller_photo_span_does_not_veto_a_saved_dormer_parent,
    test_saved_union_small_refit_and_porch_overlap,
    test_legacy_roof_still_checks_real_warnings,
    test_photo_roof_resume_and_keep_merged_edit,
    test_roof_read_appends_only_successful_overlays_in_photo_order,
    test_merged_roof_person_edits,
    test_garbage_observation_uses_drawings_and_logs_once,
    test_remapped_person_window_uses_merged_carrier_id,
    test_cross_gable_evidence_ignores_touching_wing_and_porch,
    test_reads_in_order,
    test_derived_roof_replaces_draft_roof,
    test_no_photos_no_reads,
    test_unrelated_photo_ignored,
    test_unseen_end_flagged_never_pauses,
    test_estimate_and_checkpoint,
    test_conflicts_without_photo_indices_and_missing_block,
    test_plan_evidence_requires_overlapping_nonporch_source,
    test_person_dormer_edit_does_not_choose_block,
    test_first_block_rebuild_moves_person_gable_window,
    test_legacy_person_carrier_drops_generated_dormer,
    test_unmatched_attachments_stay_located_ghosts,
    test_multi_image_photo_estimates_match_build,
)


if __name__ == '__main__':
    failed = []
    for fn in TESTS:
        try:
            fn()
        except Exception as exc:
            failed.append(fn.__name__)
            print('  FAIL', fn.__name__, type(exc).__name__, ' '.join(str(exc).split())[:400])
            if not isinstance(exc, AssertionError):
                traceback.print_exc()
        else:
            print('  ok  ', fn.__name__)
    print(f'{len(TESTS) - len(failed)}/{len(TESTS)} passed')
    sys.exit(1 if failed else 0)
