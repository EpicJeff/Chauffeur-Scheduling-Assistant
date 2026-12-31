"""Every operation the street editor allows saves to the street, or says what it left out.

Run from chauffeur/: python tests/test_twin_neighbourhood_template_every_op_js.py
A new operation fails this test until it is given a case here.
"""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from twin_editor_dom import run_node
import twin_street_edits as E

# A plain two-storey house, a traced dormer with porches, a wrap porch, and
# the plan whose walls the editor opens in pieces.
PLANS = ('colonial_c', 'bungalow_a', 'craftsman_c', 'transitional_d')
BRICK = dict(id='painted_trim', color='#884433')


def one(**op):
    return lambda b, m: iter([op])


def on(kind, **op):
    """An operation on the newest record of a kind."""
    return lambda b, m: iter([dict(op, id=b[kind][-1]['id'])] if b.get(kind) else [])


def named(kind, name, **op):
    return lambda b, m: iter([dict(op, **{name: b[kind][-1]['id']})] if b.get(kind) else [])


def porch_piece(kind, name, **op):
    def places(b, m):
        porch = b['porches'][-1]
        pieces = porch.get(kind, [])
        if name is None:
            yield dict(op, porch=porch['id'])
        elif pieces:
            yield dict(op, porch=porch['id'], **{name: pieces[-1].get('id') or f"{name}:{porch['id']}:{len(pieces) - 1}"})
    return places


def setting(kind, field, *values, test=lambda p: True):
    def places(b, m):
        rows = m[kind] if kind in ('roofs', 'dormers') else b[kind]
        for piece in rows:
            if test(piece):
                for value in values:
                    yield dict(op='set', id=piece['id'], field=field, value=value)
    return places


def window(field, *values):
    return setting('openings', field, *values, test=lambda o: o['kind'] == 'window' and o.get('wall'))


def inside_walls(b):
    return [w for w in b['walls'] if not w.get('exterior') and w.get('kind') != 'separator'] or E.outside_walls(b)


def new_wall(b, m, **extra):
    """Across the ground floor, from outside wall to outside wall."""
    level = E.ground(b)['id']
    walls = E.outside_walls(b, level)
    x0, x1 = (f(p[0] for w in walls for p in (w['from'], w['to'])) for f in (min, max))
    y0, y1 = (f(p[1] for w in walls for p in (w['from'], w['to'])) for f in (min, max))
    for share in (.45, .55, .35, .65, .3, .7):
        x, y = x0 + (x1 - x0) * share, y0 + (y1 - y0) * share
        for a, c in (([x, y0], [x, y0 + 8]), ([x0, y], [x0 + 8, y]), ([x, y0], [x, y1]), ([x0, y], [x1, y])):
            yield dict(op='add_wall', level=level, **{'from': a, 'to': c}, **extra)


def middle(room):
    xs, ys = zip(*room['polygon'])
    return [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2]


def rooms(b, porch=False):
    return [r for r in b['rooms'] if (r.get('kind') == 'porch') == porch and E.LIVE(r) and len(r.get('polygon') or []) > 2]


def move_corner(b, m):
    level = E.ground(b)['id']
    for by in (.5, -.5):
        for j in m['joints']:
            if j['level'] == level:
                yield dict(op='move_joint', joint=j['id'], to=[j['at'][0] + by, j['at'][1]])


def move_corners(b, m):
    for op in E.move_wall(b, m):
        wall = next(w for w in m['walls'] if w['id'] == op['wall'])
        at = {j['id']: j['at'] for j in m['joints']}
        k = 0 if abs(at[wall['joints'][0]][0] - at[wall['joints'][1]][0]) < 1e-6 else 1
        yield dict(op='move_joints', joints=[dict(joint=j, to=[v + (op['by'] if i == k else 0) for i, v in enumerate(at[j])])
                                             for j in wall['joints']])


def move_room(b, m):
    for room in rooms(b):
        for by in ([.5, 0], [-.5, 0], [0, .5], [0, -.5]):
            yield dict(op='move_room', room=room['id'], by=by)


def split_wall(b, m):
    for wall in inside_walls(b) + E.outside_walls(b):
        yield dict(op='split_wall', wall=wall['id'], at=math.dist(wall['from'], wall['to']) / 2)


def draw_room(b, m):
    for room in rooms(b):
        x, y = middle(room)
        yield dict(op='draw_room', level=room['level'], polygon=[[x - 2, y - 2], [x + 2, y - 2], [x + 2, y + 2], [x - 2, y + 2]])


def split_room(b, m):
    for room in rooms(b):
        xs, ys = zip(*room['polygon'])
        x, y = middle(room)
        yield {'op': 'split_room', 'room': room['id'], 'from': [x, min(ys)], 'to': [x, max(ys)]}
        yield {'op': 'split_room', 'room': room['id'], 'from': [min(xs), y], 'to': [max(xs), y]}


def room_kind(kind):
    return lambda b, m: (dict(op='set_room_kind', room=r['id'], kind=kind) for r in reversed(rooms(b, kind == 'room')))


def roofs(op, **extra):
    return lambda b, m: (dict(op=op, id=r['id'], **extra) for r in m['roofs'])


def edges(op, *choices, sloped=True):
    return lambda b, m: (dict(op=op, roof=r['id'], edge=i, **c) for r in m['roofs'] for i, e in enumerate(r['edges'])
                         for c in choices if not sloped or e['setting'] == 'sloped')


def roof_area(b, m, **extra):
    walls = E.outside_walls(b, E.ground(b)['id'])
    x = max(p[0] for w in walls for p in (w['from'], w['to']))
    yield dict(op='draw_roof', level=E.ground(b)['id'], area=[[x, -4], [x + 5, -4], [x + 5, 4], [x, 4]], **extra)


def solar(b, m):
    from services import twin_solar
    for face in twin_solar.faces(m):
        x, y = (sum(p[i] for p in face['polygon']) / len(face['polygon']) for i in (0, 1))
        yield dict(op='add_solar_zone', roof=face['roof'], plane=list(face['plane']), rect=[x - 2, y - 3, x + 2, y + 3])


def stair(b, m):
    low = E.ground(b)
    tall = low['elevation'] + 8
    for room in rooms(b):
        x, y = middle(room)
        yield {'op': 'add_stair', 'level': low['id'], 'from': [x, y - 6], 'to': [x, y + 6], 'rise_to': tall}


def cabinet(b, m):
    for wall in E.outside_walls(b, E.ground(b)['id']):
        for side in ('left', 'right'):
            yield dict(op='add_run', wall=wall['id'], side=side)


def wall_host(op, **extra):
    return lambda b, m: (dict(op=op, host=dict(wall=w['id'], side='left', at=2, z=4), **extra) for w in E.outside_walls(b))


def item(b, m):
    for room in rooms(b):
        yield dict(op='add_item', asset='sofa_01', host=dict(floor=room['id'], u=.5, v=.5))


def move_window(b, m):
    for o in b['openings']:
        if o['kind'] == 'window' and o.get('wall'):
            for by in (.25, -.25):
                yield dict(op='move_hosted', id=o['id'], at=o['at'] + by)


def smaller(b, m):
    for o in b['openings']:
        if o['kind'] == 'window' and o.get('wall'):
            yield dict(op='resize_opening', id=o['id'], width=o['width'] - .2)


def chimney(b, m):
    x, y = middle(dict(polygon=E.ground(b)['outline']))
    yield dict(op='add_chimney', at=[x, y], size_ft=[2, 2], top_ft=3)


def paint(target, kind=None):
    def places(b, m):
        for piece in (m if kind in ('roofs', 'dormers') else b)[kind] if kind else [b]:
            yield dict(op='set_material', material=BRICK, target=target(piece))
    return places


def back(b, m):
    a = b['walls'][0]
    yield dict(op='batch', ops=[dict(op='set', id=o['id'], field='sill', value=o['sill'] + .1)
                                for o in b['openings'] if o['kind'] == 'window'][:2] + [
        dict(op='set_material', target=dict(wall=a['id'], side='right'), material=BRICK)])


PORCH = E.add_porch
OPEN_PORCH = lambda b, m: E.add_porch(b, m, roof='none')
CABINETS, STAIRS, SOLAR = ('The indoor cabinets were left out.', 'The indoor stairs were left out.', 'The solar panels were left out.')
ITEMS, EQUIPMENT, LIGHTS = ('The items were left out.', 'The switches, meters and other equipment were left out.', 'The lights were left out.')
FIRE = 'The indoor fireplace was left out.'
INSIDE_FIRE, OUTSIDE_FIRE = E.add_fireplace, E.CORE['add outside fireplace'][0]
AWNING = lambda b, m: roof_area(b, m, support=dict(kind='post', count=2), pitch=2)


def porch_corner(b, m):
    porch = b['porches'][-1]['polygon']
    for j in sorted(m['joints'], key=lambda j: min(math.dist(j['at'], p) for p in porch))[:10]:
        for d in ([0, 1], [0, -1], [1, 0], [-1, 0]):
            yield dict(op='move_joint', joint=j['id'], to=[j['at'][i] + d[i] for i in (0, 1)])


def hosted_awning(b, m):
    """A roof held by an outside wall, on whichever side is free."""
    for wall in E.outside_walls(b, E.ground(b)['id']):
        a, c = wall['from'], wall['to']
        n = math.dist(a, c)
        t = [(c[i] - a[i]) / n for i in (0, 1)]
        if n < 8:
            continue
        for out in ([t[1], -t[0]], [-t[1], t[0]]):
            p, q = ([a[i] + t[i] * s for i in (0, 1)] for s in (n / 2 - 3, n / 2 + 3))
            area = [p, q, *([v[i] + out[i] * 4 for i in (0, 1)] for v in (q, p))]
            yield dict(op='draw_roof', level=E.ground(b)['id'], area=area, pitch=2, host=dict(wall=wall['id'], edge=0),
                       support=dict(kind='bracket', count=2))


def slant_host(b, m):
    """Less than one degree: any further and the editor lets go of the roof."""
    joints = {j['id']: j['at'] for j in m['joints']}
    wall = next(w for w in m['walls'] if w['id'] == m['roofs'][-1]['host']['wall'])
    p, q = (joints[j] for j in wall['joints'])
    k = 0 if abs(p[0] - q[0]) < 1e-6 else 1
    for joint in wall['joints']:
        for by in (.1, -.1):
            to = list(joints[joint])
            to[k] += by
            yield dict(op='move_joint', joint=joint, to=to)


LAMP_ID = 'fixture:00000000-0000-4000-8000-000000000001'
LAMP = one(op='add_light_fixture', entity_id='light.demo', fixture=dict(id=LAMP_ID, shape='point', ref='absolute', at=[0, 0, 5], offset_ft=0))

# operation: (steps, note or None). Several cases may share an operation: "name / case".
CASES = {
    'move_joint': ([move_corner], None),
    'move_joint / porch corner': ([PORCH, porch_corner], None),
    'draw_roof / on a wall': ([hosted_awning], None),
    'move_joint / slants a held roof': ([hosted_awning, slant_host], 'REFUSED A roof on this house is turned at an angle, because the wall '
                                        'that holds it is slanted. Straighten that wall and save again.'),
    'move_joints': ([move_corners], None),
    'move_wall': ([E.move_wall], None),
    'move_wall / with a porch': ([PORCH, E.move_wall], None),
    'move_room': ([move_room], None),
    'add_wall': ([new_wall], None),
    'split_wall': ([split_wall], None),
    'split_wall / outside': ([lambda b, m: (dict(op='split_wall', wall=w['id'], at=math.dist(w['from'], w['to']) / 3)
                                            for w in E.outside_walls(b))], None),
    'draw_room': ([draw_room], None),
    'split_room': ([split_room], None),
    'delete / wall': ([new_wall, lambda b, m: iter([dict(op='delete', id=b['walls'][-1]['id'])])], None),
    'delete / door': ([lambda b, m: (dict(op='delete', id=o['id']) for o in b['openings'] if o['kind'] == 'door')], None),
    'delete / roof': ([lambda b, m: (dict(op='delete', id=r['id']) for r in reversed(m['roofs']))], None),
    'delete / porch': ([lambda b, m: (dict(op='delete', id=p['id']) for p in b['porches'])], None),
    'delete / dormer': ([E.add_dormer, on('dormers', op='delete')], None),
    'batch': ([back], None),
    'add_opening / door': ([lambda b, m: (dict(o, kind='door', width=3, sill=0, head=7) for o in E.add_window(b, m))], None),
    'add_opening / after a porch': ([PORCH, E.add_window], None),
    'move_hosted': ([move_window], None),
    'resize_opening': ([smaller], None),
    'set_object / opening': ([lambda b, m: (dict(op='set_object', id=o['id'], properties=dict(window_type='casement', grille='prairie'))
                                            for o in b['openings'] if o['kind'] == 'window')], None),
    'set / unit widths': ([window('panels', 2, 3), window('unit_types', ['fixed', 'casement'], ['fixed', 'casement', 'fixed'])], None),
    'set / transom': ([window('transom', dict(height_ft=1, grille='none'))], None),
    'set / shutters': ([window('shutters', dict(style='louvered', width_ft=1), dict(style='panel'))], None),
    'set / door look': ([setting('openings', 'door_style', 'flush', test=lambda o: o['kind'] == 'door'),
                         setting('openings', 'glass', 'half', test=lambda o: o['kind'] == 'door')], None),
    'set / kind': ([window('kind', 'door', 'passage')], None),
    'set / wall': ([setting('walls', 'height', 7.5, 8.5), setting('walls', 'thickness', .4)], None),
    'set / lower cladding': ([setting('levels', 'cladding_split', dict(height_ft=3, material=BRICK))], None),
    'set / room': ([setting('rooms', 'name', 'Den'), setting('rooms', 'floor_offset_ft', -.5), setting('rooms', 'flat_ceiling', False)], None),
    'set / floor': ([setting('levels', 'ceiling', 8.5, 9.5)], None),
    'set / roof': ([setting('roofs', 'pitch', 7, 9), setting('roofs', 'overhang', 1.25), setting('roofs', 'plate', 9.5, 19)], None),
    'set / building': ([lambda b, m: iter([dict(op='set', id=b['id'], field='base', value=2.5)])], None),
    'set_material / parts': ([paint(lambda w: dict(wall=w['id'], side='right'), 'walls'), paint(lambda r: dict(roof=r['id'], plane=0), 'roofs'),
                              paint(lambda r: dict(room=r['id'], surface='walls'), 'rooms'), paint(lambda r: dict(room=r['id'], surface='ceiling'), 'rooms'),
                              paint(lambda o: dict(opening=o['id'], part='casing'), 'openings')], None),
    'set_material / dormer': ([E.add_dormer, paint(lambda d: dict(dormer=d['id']), 'dormers')], None),
    'set_room_kind': ([room_kind('porch')], None),
    'set_room_kind / back': ([PORCH, room_kind('room')], None),
    'add_level': ([one(op='add_level', name='Attic', elevation=30, ceiling=7)], None),
    'set_foundation': ([one(op='set_foundation', foundation=dict(mode='fixed', offset_ft=1, thickness_ft=1.5))], None),
    'add_chimney': ([chimney], None),
    'update_chimney': ([chimney, named('chimneys', 'chimney', op='update_chimney', top_ft=4, cap=False)], None),
    'delete_chimney': ([chimney, named('chimneys', 'chimney', op='delete_chimney')], None),
    'add_porch / gable': ([lambda b, m: E.add_porch(b, m, roof='gable')], None),
    'add_porch / no roof': ([OPEN_PORCH], None),
    'set_porch_foundation': ([PORCH, on('porches', op='set_porch_foundation', foundation=dict(type='enclosed'))], None),
    'add_porch_post': ([PORCH, porch_piece('columns', None, op='add_porch_post')], None),
    'update_porch_post': ([PORCH, porch_piece('columns', 'post', op='update_porch_post', size=.6)], None),
    'delete_porch_post': ([PORCH, porch_piece('columns', 'post', op='delete_porch_post')], None),
    'add_porch_stair': ([PORCH, porch_piece('stairs', None, op='add_porch_stair', rail=dict(style='pickets'))], None),
    'update_porch_stair': ([PORCH, porch_piece('stairs', None, op='add_porch_stair'),
                            porch_piece('stairs', 'stair', op='update_porch_stair', width_ft=3, treads=False)], None),
    'delete_porch_stair': ([PORCH, porch_piece('stairs', None, op='add_porch_stair'),
                            porch_piece('stairs', 'stair', op='delete_porch_stair')], None),
    'update_porch_sides': ([PORCH, porch_piece('sides', None, op='update_porch_sides', type='railing', lower='pickets', rail_in=38,
                                               materials=dict(frame=BRICK))], None),
    'add_porch_door': ([PORCH, porch_piece('sides', None, op='update_porch_sides', type='screened'),
                        porch_piece('doors', None, op='add_porch_door')], None),
    'update_porch_door': ([PORCH, porch_piece('doors', None, op='add_porch_door'),
                           porch_piece('doors', 'door', op='update_porch_door', width_ft=2.5, height_in=84, hinge='right', swing='in')], None),
    'delete_porch_door': ([PORCH, porch_piece('doors', None, op='add_porch_door'),
                           porch_piece('doors', 'door', op='delete_porch_door')], None),
    'add_porch_fireplace': ([PORCH, porch_piece('fireplaces', None, op='add_porch_fireplace', width_ft=4, mantel={}, hearth={},
                                                fire=dict(switch='switch.demo'))], None),
    'update_porch_fireplace': ([PORCH, porch_piece('fireplaces', None, op='add_porch_fireplace', width_ft=4),
                                porch_piece('fireplaces', 'fireplace', op='update_porch_fireplace', depth_ft=1.5, surround_ft=5, band_in=4,
                                            firebox=dict(width_in=30), placement='bump_out')], None),
    'delete_porch_fireplace': ([PORCH, porch_piece('fireplaces', None, op='add_porch_fireplace', width_ft=4),
                                porch_piece('fireplaces', 'fireplace', op='delete_porch_fireplace')], None),
    'set_material / porch': ([PORCH, lambda b, m: iter([dict(op='set_material', material=BRICK,
        target=dict(porch=b['porches'][-1]['id'], part='column'))])], None),
    'set / porch': ([PORCH, on('porches', op='set', field='flat_ceiling', value=False), on('porches', op='set', field='gutter', value=True)], None),
    'draw_roof': ([AWNING], None),
    'roof_over': ([OPEN_PORCH, lambda b, m: iter([dict(op='roof_over', rooms=[b['porches'][-1]['id']])])], None),
    'move_roof': ([AWNING, on('roofs', op='move_roof', by=[0, 1])], None),
    'set_roof_support': ([PORCH, lambda b, m: iter([dict(op='set_roof_support', id=m['roofs'][-1]['id'], thickness_ft=.4,
                                                          support=dict(kind='post', count=3, size_ft=.5), underside=dict(kind='flat', drop_ft=.5))])], None),
    'move_posts_to_roof': ([PORCH, lambda b, m: iter([dict(op='move_posts_to_roof', porch=b['porches'][-1]['id'], roof=m['roofs'][-1]['id'])])], None),
    'set_roof_edge': ([edges('set_roof_edge', dict(gutter=True, downspouts=[.1, .9])), edges('set_roof_edge', dict(setting='clip', clip=2))], None),
    'move_roof_edge': ([edges('move_roof_edge', dict(by=.5))], None),
    'add_dormer': ([E.add_dormer], None),
    'move_dormer': ([E.add_dormer, on('dormers', op='move_dormer', width=5)], None),
    'move_building': ([one(op='move_building', to=[5, 5])], None),
    'rotate_building': ([one(op='rotate_building', rotation=360)], None),
    'accept_proposal': (None, 'only a drawing being read makes proposals; a street house has none'),
    'dismiss_proposal': (None, 'only a drawing being read makes proposals; a street house has none'),
    # Carried when it shows outside, left out when it does not.
    'add_fireplace / outside': ([OUTSIDE_FIRE], None),
    'update_fireplace / outside': ([OUTSIDE_FIRE, named('fireplaces', 'fireplace', op='update_fireplace', surround_ft=5, mantel={},
                                                        hearth=dict(raise_in=6), fire=dict(switch='switch.demo'))], None),
    'delete_fireplace / outside': ([OUTSIDE_FIRE, named('fireplaces', 'fireplace', op='delete_fireplace')], None),
    'add_fireplace': ([INSIDE_FIRE], FIRE),
    'update_fireplace': ([INSIDE_FIRE, named('fireplaces', 'fireplace', op='update_fireplace', band_in=3)], FIRE),
    'delete_fireplace': ([INSIDE_FIRE, named('fireplaces', 'fireplace', op='delete_fireplace')], None),
    # Left out, with a line in the note.
    'add_run': ([cabinet], CABINETS),
    'update_run': ([cabinet, named('runs', 'run', op='update_run', style=dict(door='slab'))], CABINETS),
    'delete_run': ([cabinet, named('runs', 'run', op='delete_run')], None),
    'add_stair': ([stair], STAIRS),
    'update_stair': ([stair, on('stairs', op='update_stair', width=3.5)], STAIRS),
    'add_solar_zone': ([solar], SOLAR),
    'update_solar_zone': ([solar, on('solar_zones', op='update_solar_zone', gap=.2)], SOLAR),
    'set_solar_source': ([lambda b, m: iter([dict(op='set_solar_source', roof=m['roofs'][0]['id'])])], None),
    'add_equipment': ([wall_host('add_equipment', kind='meter')], EQUIPMENT),
    'add_anchor': ([wall_host('add_anchor', kind='outlet')], EQUIPMENT),
    'add_anchor / light': ([lambda b, m: (dict(op='add_anchor', kind='light', host=dict(ceiling=r['id'], u=.5, v=.5)) for r in rooms(b))], LIGHTS),
    'add_item': ([item], ITEMS),
    'add_light_fixture': ([LAMP], LIGHTS),
    'update_light_fixture': ([LAMP, one(op='update_light_fixture', entity_id='light.demo', id=LAMP_ID, change=dict(at=[1, 1, 5]))], LIGHTS),
    'delete_light_fixture': ([LAMP, one(op='delete_light_fixture', entity_id='light.demo', id=LAMP_ID)], None),
    'set_light_output': ([one(op='set_light_output', entity_id='light.demo', output_lm=500)], None),
}
# The yard, its plants and the household's devices: another part of the plan,
# which the converter puts back as it was. One case stands for each group.
YARD = {'add_pad', 'update_pad', 'delete_pad', 'reorder_pad', 'add_grade_mark', 'update_grade_mark', 'delete_grade_mark',
        'add_pool_feature', 'update_pool_feature', 'delete_pool_feature', 'set_bed_plants', 'shuffle_bed_plants',
        'make_bed_plants_editable', 'make_bed_plant_editable', 'remove_bed_plant', 'move_bed_plant', 'move_site_item',
        'delete_site_item', 'add_site_item', 'add_site_shape', 'update_site_shape', 'make_yard_room', 'set_yard_look'}
DEVICES = {'place_device', 'unplace_device', 'set_ha_display', 'set_camera_view', 'set_climate_zone', 'pin_cleaner_map',
           'clear_cleaner_map', 'pin_mower_gps', 'clear_mower_gps', 'add_effect_fixture', 'update_effect_fixture', 'delete_effect_fixture'}
CASES['add_pad / yard'] = ([one(op='add_pad', polygon=[[40, 40], [50, 40], [50, 50], [40, 50]], height=.5)], 'The site was left out.')
CASES['set_climate_zone / devices'] = ([one(op='set_climate_zone', entity='climate.demo', scope='house')],
                                       'The heating and cooling zones were left out.')

# These change nothing the street shows. Every other case must be seen in the saved plan.
NOTHING_TO_SHOW = {
    'move_building': 'where a house stands is the street\'s own choice', 'rotate_building': 'a full turn',
    'set_solar_source': 'where solar readings come from', 'set_light_output': 'the brightness of a lamp',
    'delete / dormer': 'the new dormer was taken away again',
    'delete_chimney': 'the new chimney was taken away again', 'delete_fireplace': 'the new fireplace was taken away again',
    'delete_fireplace / outside': 'the new fireplace was taken away again', 'delete_run': 'the new cabinets were taken away again',
    'delete_light_fixture': 'the new lamp was taken away again',
}

# The editor joins the halves again unless the wall is one it already holds in pieces.
CAN_BE_NOTHING = {'split_wall / outside'}

DRIVER = r"""
import {readFileSync,writeFileSync} from 'node:fs';import {pathToFileURL} from 'node:url';import assert from 'node:assert/strict';
const input=JSON.parse(readFileSync(process.argv[2],'utf8'));
const file=p=>pathToFileURL(input.root+'/static/twin/neighbourhood/'+p).href;
const {templateFromEdit}=await import(file('template_edit.js'));
const {templateProblems,stretchPlan,axisLimit}=await import(file('templates.js'));
const out=[];let failed=0;
// Where each opening and outside fireplace stands, whatever piece of wall it is measured along.
const places=b=>new Map([...b.openings.map(o=>[o.id,o.wall,o.at]),
 ...(b.fireplaces||[]).filter(f=>f.placement==='flush'&&!['ghost','proposal'].includes(f.state)).map(f=>['fireplace '+f.id,f.host?.wall,f.at])].flatMap(([id,wall,at])=>{
 const w=b.walls.find(w=>w.id===wall);if(!w)return [];
 const n=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
 return [[id,w.from.map((v,k)=>v+(w.to[k]-v)*at/n)]];
}));
// What the edit changed on the records the street shows, field by field, and
// whether the saved plan has it. Points may have moved with the whole house.
const HIDDEN=new Set(['src','joints','flags','flagged','choices','ha_area','fire','entity','device','read_geometry','wall','why','confidence']);
const strip=v=>Array.isArray(v)?v.map(strip):v&&typeof v==='object'?Object.fromEntries(Object.entries(v).filter(([k,w])=>!HIDDEN.has(k)&&w!=null).map(([k,w])=>[k,strip(w)])):v;
const number=v=>typeof v==='number',points=v=>Array.isArray(v)&&(v.length===2||v.length===4)&&v.every(number);
const text=v=>JSON.stringify(v);
function alike(a,b,shift,key,axis){
 if(['plane_edges','gutters','pitches'].includes(key))return text(a)===text(b);
 if(points(b)&&!['size_ft','base_size','downspouts','pitches'].includes(key))return points(a)&&a.length===b.length&&b.every((v,i)=>Math.abs(a[i]-v-shift[i%2])<(shift[0]||shift[1]?.08:1e-4));
 if(number(b)){const s=/^(x|x0|x1|to_x)$/.test(key)?shift[0]:/^(y|y0|y1|to_y)$/.test(key)?shift[1]:0;return number(a)&&Math.abs(a-b-s)<(s?.08:1e-4);}
 if(!b||typeof b!=='object')return a===b;
 if(!a||typeof a!=='object')return false;
 const ka=Object.keys(a),kb=Object.keys(b);return ka.length===kb.length&&kb.every(k=>alike(a[k],b[k],shift,Array.isArray(b)?key:k));
}
const live=b=>JSON.parse(text(b),(k,v)=>Array.isArray(v)?v.filter(r=>!['ghost','proposal'].includes(r?.state)):v);
const street=house=>{const b=live(house);return {walls:b.walls.filter(w=>w.kind!=='separator'),openings:b.openings,porches:b.porches||[],chimneys:b.chimneys||[],dormers:b.dormers||[],
 'roof sections':b.roof?.sections||[],'roof extensions':b.roof?.extensions||[],levels:b.levels,rooms:b.rooms||[],
 fireplaces:(b.fireplaces||[]).filter(f=>f.placement==='flush'),house:[{id:'house',materials:b.materials,foundation:b.foundation,base:b.base}]};};
const within=(ring,p)=>{let found=false;ring.forEach((a,i)=>{const b=ring[(i+1)%ring.length];if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<a[0]+(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1]))found=!found;});return found;};
function carried(was,now,saved,shift){
 const seen=[],lost=[];was=street(was);now=street(now);saved=street(saved);
 // Rooms are floors and inside finishes: what they are called and their
 // outline is settled by the walls, and only a drawn fireplace needs one.
 for(const kind of Object.keys(now)){
  for(const o of was[kind])if(!now[kind].some(v=>v.id===o.id)){seen.push(kind+' '+o.id+' gone');if(saved[kind].some(v=>v.id===o.id))lost.push(seen.at(-1));}
  for(const v of now[kind]){
   const o=was[kind].find(o=>o.id===v.id),s=saved[kind].find(o=>o.id===v.id),a=strip(o||{}),b=strip(v),c=strip(s||{});
   for(const key of new Set([...Object.keys(a),...Object.keys(b)])){
    if(alike(a[key],b[key],[0,0],key)&&alike(b[key],a[key],[0,0],key)||kind==='rooms'&&key==='polygon'||kind==='levels'&&key==='outline'||kind==='walls'&&['footprint','kind'].includes(key))continue;
    // The place along a wall is checked in the world instead.
    if(['openings','fireplaces'].includes(kind)&&['at','host'].includes(key))continue;
    // Every save fits the porches to the walls again, a hair at a time.
    if(kind==='porches'&&key==='polygon'&&o&&a[key].length===b[key].length&&b[key].every((p,i)=>Math.hypot(...p.map((n,k)=>n-a[key][i][k]))<.35))continue;
    const what=kind+' '+v.id+' '+key;seen.push(what);
    // The editor calls every drawn wall an inside wall. On the street one that
    // stands in the open is an outside wall, and only such a one.
    if(kind==='walls'&&key==='exterior'&&!o&&c[key]===true&&!was.levels.some(l=>within(l.outline,v.from.map((n,k)=>(n+v.to[k])/2))))continue;
    if(b[key]===undefined?c[key]!==undefined:!alike(c[key],b[key],shift,key))lost.push(what+': '+text(c[key])+' for '+text(b[key]));
   }
  }
 }
 // A window moved along its wall is only seen in the world.
 return {seen,lost};
}
for(const {base,opened,edited,label,note,nothing,maybe}of input.rows)try{
 if(note?.startsWith('REFUSED ')){assert.throws(()=>templateFromEdit(base,opened,edited),{message:note.slice(8)});continue;}
 const {template:t,notes}=templateFromEdit(base,opened,edited),text=JSON.stringify(t);
 assert.deepEqual(notes,note?[note]:[]);assert.deepEqual(templateProblems(t),[]);
 assert.ok(!text.includes('.demo'),'a household link was saved');
 const known=new Set([...Object.keys(base.plan.buildings[0]),...'roofs dormers fireplaces chimneys porches openings rooms foundation base materials'.split(' ')]);
 for(const key of Object.keys(t.plan.buildings[0]))assert.ok(known.has(key),'editor-only record: '+key);
 assert.ok(t.plan.buildings[0].walls.every(w=>!w.joints),'editor-only wall joints');
 for(const key of Object.keys(t.plan))assert.ok(Object.hasOwn(base.plan,key),'plan.'+key);
 if(note)assert.deepEqual({...t.plan.buildings[0]},base.plan.buildings[0]);  // The house itself is as it was.
 // Every door and window is where the editor shows it. The whole house may
 // move, to keep a changed footprint in the middle, and opening a plan
 // joins loose wall ends up to 0.07 ft apart.
 const saved=places(t.plan.buildings[0]),shown=places(edited.buildings[0]);let shift;
 assert.deepEqual([...saved.keys()].sort(),[...shown.keys()].sort(),'doors, windows and outside fireplaces');
 for(const [id,p]of saved){
  const d=p.map((v,k)=>v-shown.get(id)[k]);shift??=d;
  assert.ok(Math.hypot(d[0]-shift[0],d[1]-shift[1])<.15,'moved opening '+id+' by '+d);
 }
 if(!note){
  const first=places(opened.buildings[0]),moved=[...shown].filter(([id,p])=>!first.has(id)||Math.hypot(...p.map((v,k)=>v-first.get(id)[k]))>.01).map(v=>v[0]);
  const {seen,lost}=carried(opened.buildings[0],edited.buildings[0],t.plan.buildings[0],shift||[0,0]);
  assert.deepEqual(lost,[],'edited, but not in the saved plan');
  if(nothing||maybe&&!seen.length&&!moved.length)assert.deepEqual([seen,moved,seen.length||t.plan],[[],[],base.plan],'nothing the street shows');
  else{assert.ok(seen.length+moved.length,'the edit shows nowhere');assert.notDeepEqual(t.plan,base.plan,'nothing was saved');}
 }
 for(const [k,axis]of ['x','y'].entries())for(const sign of [-1,1]){
  const d=[0,0];d[k]=sign*axisLimit(t,axis)*(k?t.depth_ft:t.frontage_ft);
  const b=stretchPlan(t.plan,t,d).buildings[0];assert.ok(!/null/.test(JSON.stringify(b.walls)));
  for(const w of b.walls){const n=Math.hypot(...w.to.map((v,i)=>v-w.from[i]));
   for(const o of b.openings.filter(o=>o.wall===w.id))assert.ok(o.at-o.width/2>-1e-5&&o.at+o.width/2<n+1e-5,'opening off its wall '+o.id);}
 }
 out.push({label,template:t});
}catch(e){failed++;console.log('FAIL '+label+': '+e.message.slice(0,900)+(e.cause?' '+e.cause.message:''));}
writeFileSync(input.output,JSON.stringify(out));process.exitCode=failed?1:0;
"""


def part(index):
    ident, bad = PLANS[index], 0
    with tempfile.TemporaryDirectory(prefix='template-every-', ignore_cleanup_errors=True) as scratch, \
            patch.dict(os.environ, CHAUFFEUR_DATA_DIR=scratch):
        from services import twin_street_houses as street, twin_store as store, twin_plan, twin_model_ops
        allowed = set(twin_model_ops.MORE_OPS) | {'move_joint', 'move_joints', 'move_wall', 'move_room', 'add_wall', 'split_wall',
                                                  'draw_room', 'split_room', 'delete', 'batch'}
        missing = allowed - YARD - DEVICES - {name.split(' / ')[0] for name in CASES}
        assert not missing, f'operations with no street case: {sorted(missing)}'
        with patch.object(store, 'DATA_DIR', scratch):
            editor, rows = E.Editor(street, store, ident), []
            for name, (steps, note) in CASES.items():
                if steps is None:
                    continue
                editor.reset()
                refused = None
                for number, step in enumerate(steps):
                    if editor.first(step, keep=True) is None:
                        refused = number + 1, editor.refused
                        break
                if refused:
                    print(f'REFUSED {name}: {ident}: step {refused[0]}: {refused[1]}')
                    continue
                print(f'EDITED {name}')
                rows.append(dict(base=E.built(ident), opened=editor.row['opened'], edited=editor.plan(), label=f'{ident} {name}', note=note,
                                 nothing=name in NOTHING_TO_SHOW, maybe=name in CAN_BE_NOTHING))
            editor.close()
            output = Path(scratch) / 'templates.json'
            code, text = run_node(DRIVER, dict(root=ROOT.as_posix(), rows=rows, output=str(output)))
            assert code is not None, 'Node is required'
            print(text)
            for case in json.loads(output.read_text(encoding='utf-8')) if output.exists() else []:
                plan = case['template']['plan']
                fixed, notes = twin_plan.normalize(plan)
                if notes:
                    print('FAIL', case['label'], 'needs repairs', notes)
                    bad = 1
    return code or bad


def main():
    jobs = [subprocess.Popen([sys.executable, __file__, '--part', str(i)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8')) for i in range(len(PLANS))]
    texts = [job.communicate()[0] for job in jobs]  # All of them, before any check can raise.
    edited = {}
    for text in texts:
        for line in text.splitlines():
            if line.startswith('EDITED '):
                edited[line[7:]] = edited.get(line[7:], 0) + 1
            elif line.strip():
                print(line)
    for name, (steps, note) in CASES.items():
        print(f'{name}: ' + (f'saved on {edited.get(name, 0)} of {len(PLANS)} plans' + (f'; {note}' if note else '') if steps else f'not possible here: {note}'))
    assert all(job.returncode == 0 for job in jobs), 'an edit did not save'
    unseen = [name for name, (steps, _) in CASES.items() if steps and name not in edited]
    assert not unseen, f'the editor accepted these nowhere: {unseen}'
    print('ok every operation saves to the street')


if __name__ == '__main__':
    if '--part' in sys.argv:
        sys.exit(part(int(sys.argv[-1])))
    main()
