"""Real editor operations on the street plans, for the template tests.

Every edit goes through twin_edit.save in a workspace opened by open_work, so
the tests see the fields the editor really writes.
"""
import itertools
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BLUE = '#336699'
LIVE = lambda p: p.get('state') not in ('ghost', 'proposal')


def ground(b):
    return min(b['levels'], key=lambda l: abs(l['elevation']))


def outside_walls(b, level=None):
    walls = [w for w in b['walls'] if w.get('exterior') and w.get('kind') != 'separator' and LIVE(w)
             and (level is None or w['level'] == level)]
    return sorted(walls, key=lambda w: -math.dist(w['from'], w['to']))


def gaps(b, wall, width):
    """Middles of the clear runs of a wall, widest first."""
    length, at = math.dist(wall['from'], wall['to']), 0
    out = []
    taken = sorted((o['at'] - o['width'] / 2, o['at'] + o['width'] / 2) for o in b['openings'] if o.get('wall') == wall['id'])
    for lo, hi in [*taken, (length, length)]:
        if lo - at >= width + 1:
            out.append((lo - at, (lo + at) / 2))
        at = max(at, hi)
    return [middle for _, middle in sorted(out, reverse=True)]


def repaint(b, model):
    siding = b['materials'].get('siding') or {'id': 'lap_siding_cedar'}
    yield dict(op='set_material', target=dict(building=b['id'], role='siding'), material=dict(siding, color=BLUE))


def delete_window(b, model):
    for o in b['openings']:
        if o['kind'] == 'window':
            yield dict(op='delete', id=o['id'])


def add_window(b, model):
    for wall in outside_walls(b):
        for at in gaps(b, wall, 2):
            yield dict(op='add_opening', wall=wall['id'], kind='window', at=at, width=2, sill=3, head=6)


def move_wall(b, model):
    for by in (1, -1, 2, -2):
        for wall in outside_walls(b)[:8]:
            yield dict(op='move_wall', wall=wall['id'], by=by)


def add_dormer(b, model):
    for roof in sorted(model['roofs'], key=lambda r: bool(r.get('porch') or r.get('support'))):
        area = roof['area']
        edges = sorted(range(len(area)), key=lambda i: -math.dist(area[i], area[(i + 1) % len(area)]))
        for i in edges:
            length = math.dist(area[i], area[(i + 1) % len(area)])
            if roof['edges'][i]['setting'] == 'sloped' and length > 6:
                for share in (.5, .3, .7):
                    yield dict(op='add_dormer', roof=roof['id'], edge=i, at=length * share, width=4, pitch=8)


def add_porch(b, model, roof='shed'):
    level = ground(b)['id']
    for wall in outside_walls(b, level):
        a, c = wall['from'], wall['to']
        length = math.dist(a, c)
        along = [(c[i] - a[i]) / length for i in (0, 1)]
        for width in (10, 6):
            if length < width + 1:
                continue
            for share in (.5, .2, .8):
                start = max(.5, min(length - width - .5, length * share - width / 2))
                p, q = ([a[i] + along[i] * s for i in (0, 1)] for s in (start, start + width))
                for out in ([along[1], -along[0]], [-along[1], along[0]]):
                    yield dict(op='add_porch', level=level, roof=roof, host_wall=wall['id'],
                               polygon=[p, q, *([[v[i] + out[i] * 6 for i in (0, 1)] for v in (q, p)])])


def add_fireplace(b, model, **extra):
    for wall in outside_walls(b, ground(b)['id']):
        for at in gaps(b, wall, 4):
            for side in ('left', 'right'):
                yield dict(op='add_fireplace', host=dict(wall=wall['id'], side=side), at=at, width_ft=4, **extra)


def add_item(b, model):
    for room in b['rooms']:
        yield dict(op='add_item', asset='sofa_01', host=dict(floor=room['id'], u=.5, v=.5))


def drawn_dormer(b, op):
    s = next((s for s in b['roof']['sections'] if s['id'] == b['dormers'][-1]['id']), None)
    return LIVE(b['dormers'][-1]) and s is not None and s['rect'][2] - s['rect'][0] > 1 and s['rect'][3] - s['rect'][1] > 1


# name: (places to try, whether the editor really drew it)
CORE = {
    'repaint': (repaint, None),
    'delete window': (delete_window, None),
    'add window': (add_window, None),
    'move wall': (move_wall, None),
    'add dormer': (add_dormer, drawn_dormer),
    'add porch': (add_porch, None),
    'add fireplace': (add_fireplace, None),
    'add outside fireplace': (lambda b, m: add_fireplace(b, m, placement='flush'), None),
    'add furniture': (add_item, None),
}


class Editor:
    """One street workspace; each edit starts from the opened house."""

    def __init__(self, street, store, ident):
        self.street, self.store = street, store
        self.token = street.workspace.set(ident)
        self.row = street.open_work(ident, 'original')
        self.start = self.row['round']
        self.changed = False

    def close(self):
        self.street.workspace.reset(self.token)

    def reset(self):
        if not self.changed:
            return
        self.changed = False
        try:
            self.store.revert(self.start, generation=self.store.generation())
        except KeyError:  # Only the newest rounds are kept.
            self.start = self.street.open_work(self.row['id'], 'original')['round']

    def save(self, op):
        from services import twin_edit
        body = self.row['opened']['buildings'][0]
        op = {k: v for k, v in op.items()}
        if op['op'] == 'batch':
            op['ops'] = [dict(building=body['id'], **o) for o in op['ops']]
        else:
            op.setdefault('building', body['id'])
        twin_edit.save(op, 'test', generation=self.store.generation())
        self.changed = True

    def plan(self):
        return self.store.current()

    def model(self):
        return self.store.current_model()['buildings'][0]

    def first(self, places, drawn=None, limit=40, keep=False):
        """Save the first place the editor accepts. Returns the plan or None."""
        if not keep:
            self.reset()
        b, model = self.plan()['buildings'][0], self.model()
        self.refused = 'No place to try.'
        for op in itertools.islice(places(b, model), limit):
            try:
                self.save(op)
            except ValueError as exc:
                self.refused = str(exc)
                continue
            plan = self.plan()
            if drawn is None or drawn(plan['buildings'][0], op):
                return plan
            self.refused = 'The editor could not draw it there.'
            self.reset()
        return None


def built(ident):
    from services import twin_street_houses as street
    return json.loads(street.builtins()[ident].read_text(encoding='utf-8'))
