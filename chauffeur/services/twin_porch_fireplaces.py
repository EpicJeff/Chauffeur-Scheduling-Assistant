"""Porch fireplaces; geometry mirrors static/twin/porch_fireplaces.js.

docs/design/porch-options.md, piece 3. Records live on `porches_detail[].fireplaces`.
"""
import math
import re

from services.twin_porch_stairs import stair_side, porch_stair_frame

OPS = ('add_porch_fireplace', 'update_porch_fireplace', 'delete_porch_fireplace')
FIELDS = ('at', 'placement', 'width_ft', 'depth_ft', 'surround_ft', 'firebox', 'mantel', 'hearth',
          'model', 'fire', 'materials')
PLACEMENTS = ('inset', 'bump_out')
WIDTH_FT = (3, 12, 6)
DEPTH_FT = (1, 4, 2)
SURROUND_FT = (2.5, 20, 4.5)
FIREBOX = {'width_in': (18, 72, 36), 'height_in': (18, 48, 30)}
MANTEL = {'height_in': (30, 96, 54), 'depth_in': (4, 16, 8), 'thick_in': (4, 12, 8)}
HEARTH = {'depth_in': (12, 36, 18), 'raise_in': (0, 18, 0)}
SLOTS = ('surround', 'upper', 'mantel', 'hearth')
FIRE_DOMAINS = ('switch', 'light', 'input_boolean', 'fan')
FIREBOX_DEPTH_FT = 16 / 12
FIREBOX_MARGIN_FT = 4 / 12
BACK_FT = 2 / 12
FIRE_ROW_FT = 2
LOG_LINE_FT = 4 / 12
EPS = 1e-6
ID = re.compile(r'pfire:[\s\S]{0,114}\Z')
ENTITY = re.compile(r'[a-z_]+\.[a-z0-9_]{1,200}\Z')
BUMP_OUT_TOO_DEEP_ERROR = 'The bump-out is too deep for the porch eave height; make it shallower.'


def bump_out_shed_pitch(z_high_top, thick, framing_bottom, run, porch_pitch):
    """Resolve a bump-out shed roof slope; mirrors bumpOutShedPitch() in JS."""
    min_slope = 1 / 12
    raw_slope = porch_pitch / 12
    avail_drop = (z_high_top - thick) - framing_bottom
    if not (run > 1e-6):
        return {'slope': raw_slope, 'flattened': False,
                'error': None if avail_drop >= -1e-9 else BUMP_OUT_TOO_DEEP_ERROR}
    if avail_drop >= raw_slope * run - 1e-9:
        return {'slope': raw_slope, 'flattened': False, 'error': None}
    if avail_drop >= min_slope * run - 1e-9:
        return {'slope': max(min_slope, avail_drop / run), 'flattened': True, 'error': None}
    return {'slope': min_slope, 'flattened': True, 'error': BUMP_OUT_TOO_DEEP_ERROR}


def _number(v):
    return type(v) in (int, float) and math.isfinite(v)


def _clamp(v, r):
    return min(r[1], max(r[0], v)) if _number(v) else r[2]


def _pick(raw, ranges):
    raw = raw if isinstance(raw, dict) else {}
    return {k: _clamp(raw.get(k), r) for k, r in ranges.items()}


def fireplace_ref(porch, index):
    return porch['fireplaces'][index].get('id') or f"pfire:{porch['id']}:{index}"


def porch_fireplace(fp):
    """The record with defaults; out-of-range numbers clamp, as porchFireplace()."""
    fp = fp or {}
    fire = fp.get('fire') if isinstance(fp.get('fire'), dict) else {}
    switch = fire.get('switch')
    return {**fp,
            'placement': fp.get('placement') if fp.get('placement') in PLACEMENTS else 'inset',
            'width_ft': _clamp(fp.get('width_ft'), WIDTH_FT), 'depth_ft': _clamp(fp.get('depth_ft'), DEPTH_FT),
            'surround_ft': _clamp(fp.get('surround_ft'), SURROUND_FT),
            'firebox': _pick(fp.get('firebox'), FIREBOX),
            'mantel': _pick(fp['mantel'], MANTEL) if isinstance(fp.get('mantel'), dict) else None,
            'hearth': _pick(fp['hearth'], HEARTH) if isinstance(fp.get('hearth'), dict) else None,
            'model': fp['model'] if isinstance(fp.get('model'), str) and fp['model'] else None,
            'fire': {'switch': switch if isinstance(switch, str) and switch else None, 'on': fire.get('on') is True},
            'materials': {**{k: None for k in SLOTS}, **(fp.get('materials') or {})}}


def porch_fireplace_frame(building, room, fp):
    """See porchFireplaceFrame() in the JS contract."""
    side = stair_side(building, room, fp)
    if side is None:
        return None
    d = porch_fireplace(fp)
    length = min(side['span'][1] - side['span'][0], d['width_ft'])
    start = max(side['span'][0], min(side['span'][1] - length, side['along'] - length / 2))
    axis, out = side['axis'], side['out']
    a = [side['a'][i] + axis[i] * start for i in (0, 1)]
    b = [a[i] + axis[i] * length for i in (0, 1)]
    inward = [-out[0] + 0, -out[1] + 0]
    depth = d['depth_ft']
    sign = 1 if d['placement'] == 'inset' else -1

    def shift(p):
        return [p[i] + inward[i] * depth * sign for i in (0, 1)]
    mid = [(a[i] + b[i]) / 2 for i in (0, 1)]
    firebox = {'width_ft': max(0, min(d['firebox']['width_in'] / 12, length - 2 * FIREBOX_MARGIN_FT)),
               'height_ft': max(0, min(d['firebox']['height_in'] / 12, d['surround_ft'] - FIREBOX_MARGIN_FT)),
               'depth_ft': min(FIREBOX_DEPTH_FT, depth - BACK_FT)}
    return dict(edge=side['edge'], a=a, axis=axis, out=out, inward=inward, length=length, start=start,
                span=side['span'], placement=d['placement'], depth_ft=depth,
                face=shift(mid) if d['placement'] == 'inset' else mid,
                footprint=[a, b, shift(b), shift(a)], firebox=firebox)


def fireplace_gaps(building, room, porch):
    """{edge: [[start, end], ...]} the porch's fireplaces take."""
    gaps = {}
    for fp in (porch or {}).get('fireplaces', []):
        frame = porch_fireplace_frame(building, room, fp)
        if frame is not None:
            gaps.setdefault(frame['edge'], []).append([frame['start'], frame['start'] + frame['length']])
    return gaps


def porch_fireplace_overlap_error(building, room, porch):
    """A fireplace overlaps another fireplace, a door or stairs on its side."""
    from services.twin_porch_doors import porch_door_frame
    porch = porch or {}
    fires = [f for x in porch.get('fireplaces', []) if (f := porch_fireplace_frame(building, room, x))]
    others = [f for f in [porch_door_frame(building, room, d) for d in porch.get('doors', [])]
              + [porch_stair_frame(building, room, s) for s in porch.get('stairs', [])] if f]

    def hit(f, o):
        return o['edge'] == f['edge'] and min(f['start'] + f['length'], o['start'] + o['length']) \
            > max(f['start'], o['start']) + 1e-9
    if any(hit(f, o) for i, f in enumerate(fires) for o in fires[:i]):
        return 'Those fireplaces overlap each other on this porch.'
    if any(hit(f, o) for f in fires for o in others):
        return 'A fireplace cannot overlap a door or stairs on this porch.'
    return None


def fireplace_lit(fp, states=None, stale=False):
    """A linked switch decides (stale/unavailable/missing = off); else fire.on."""
    fire = porch_fireplace(fp)['fire']
    if not fire['switch']:
        return fire['on']
    row = (states or {}).get(fire['switch'])
    if stale or not row or row.get('stale') or row.get('reachable') is False:
        return False
    return row.get('state') == 'on'


def built_in_fire_row(frame, fp):
    """The built-in firebox's fire row, building-local feet, z above the porch floor."""
    d = porch_fireplace(fp)
    half = max(0, min(FIRE_ROW_FT, frame['firebox']['width_ft'] - .5)) / 2
    back = frame['firebox']['depth_ft'] / 2
    z = ((d['hearth'] or {}).get('raise_in') or 0) / 12 + LOG_LINE_FT
    c = [frame['face'][i] - frame['inward'][i] * back for i in (0, 1)]
    return {'from': [c[0] - frame['axis'][0] * half, c[1] - frame['axis'][1] * half, z],
            'to': [c[0] + frame['axis'][0] * half, c[1] + frame['axis'][1] * half, z]}


def _range_error(value, ranges, words):
    """Validate a nested numeric dict in place, dropping defaults."""
    if not isinstance(value, dict) or set(value) - set(ranges):
        return words
    for k, (low, high, default) in ranges.items():
        if k in value:
            if not _number(value[k]) or not low <= value[k] <= high:
                return f'{words[:-1]}: {k.replace("_", " ")} from {low:g} to {high:g}.'
            if value[k] == default:
                value.pop(k)
    return None


def record_error(value):
    """Canonicalise a fireplace record in place; return the refusal words or None.

    Stored form: at always (and id once minted); placement and numbers only
    when they differ from the default; firebox only with a non-default field;
    mantel/hearth present ({} = defaults) or absent (None removes); model
    only when set; fire only with a switch or on: true; materials only with
    at least one Library slot.
    """
    from services.twin_library import normalize_material_slot
    if not isinstance(value, dict) or set(value) - set(FIELDS) - {'id'}:
        return 'Choose valid fireplace settings.'
    at = value.get('at')
    if not isinstance(at, (list, tuple)) or len(at) != 2 or not all(_number(v) for v in at):
        return 'Choose a finite fireplace position.'
    value['at'] = list(at)
    if 'id' in value and (not isinstance(value['id'], str) or not ID.fullmatch(value['id'])):
        return 'Choose a fireplace id starting with pfire: and at most 120 characters.'
    if 'placement' in value:
        if value['placement'] not in PLACEMENTS:
            return 'Choose inset or bump-out for the fireplace.'
        if value['placement'] == PLACEMENTS[0]:
            value.pop('placement')
    for field, (low, high, default), label in (
            ('width_ft', WIDTH_FT, 'width'), ('depth_ft', DEPTH_FT, 'depth'),
            ('surround_ft', SURROUND_FT, 'surround height')):
        if field in value:
            if not _number(value[field]) or not low <= value[field] <= high:
                return f'Choose a fireplace {label} from {low:g} to {high:g} ft.'
            if value[field] == default:
                value.pop(field)
    if 'firebox' in value:
        if (words := _range_error(value['firebox'], FIREBOX, 'Choose a valid firebox size.')):
            return words
        if not value['firebox']:
            value.pop('firebox')
    for field, ranges, words in (('mantel', MANTEL, 'Choose a valid mantel.'),
                                 ('hearth', HEARTH, 'Choose a valid hearth.')):
        if field in value:
            if value[field] is None:
                value.pop(field)
            elif (err := _range_error(value[field], ranges, words)):
                return err
    if 'model' in value:
        if value['model'] is None:
            value.pop('model')
        elif not isinstance(value['model'], str) or not value['model'] or len(value['model']) > 200:
            return 'Choose a Library model for the firebox.'
    if 'fire' in value:
        fire = value['fire']
        if not isinstance(fire, dict) or set(fire) - {'switch', 'on'}:
            return 'Choose a fire switch or turn the fire on or off.'
        if fire.get('switch') is not None:
            s = fire['switch']
            if not isinstance(s, str) or not ENTITY.fullmatch(s) or s.split('.')[0] not in FIRE_DOMAINS:
                return 'Choose a switch, light, input boolean or fan for the fire.'
        else:
            fire.pop('switch', None)
        if 'on' in fire:
            if type(fire['on']) is not bool:
                return 'Turn the fire on or off.'
            if not fire['on']:
                fire.pop('on')
        if fire:
            value['fire'] = fire
        else:
            value.pop('fire')
    if 'materials' in value:
        slots = value['materials']
        if not isinstance(slots, dict) or set(slots) - set(SLOTS):
            return 'Choose null or a Library material for each fireplace material slot.'
        try:
            slots = {k: normalize_material_slot(v) for k, v in slots.items()}
        except ValueError:
            return 'Choose null or a Library material for each fireplace material slot.'
        slots = {k: v for k, v in slots.items() if v is not None}
        if slots:
            value['materials'] = slots
        else:
            value.pop('materials')
    return None
