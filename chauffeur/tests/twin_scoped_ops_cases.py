"""Named building-local edits on the raw two-building reader fixture."""
import copy

from services import twin_model_roofs as roofs, twin_solar
from test_twin_model_ops_more import _two_rooms
from test_twin_awning_materials import patio


def cases(raw):
    model = copy.deepcopy(raw)
    building = next(b for b in model['buildings'] if b['id'] == 'pool-house')

    def annex(source, prefix):
        # Controlled rooms on separate level ids supplement the real pool house;
        # the original reader geometry and the raw main-house stay in the fixture.
        ids = {p['id'] for value in source.values() if isinstance(value, list)
               for p in value if isinstance(p, dict) and 'id' in p}
        def rename(value):
            if isinstance(value, str):
                return prefix + value if value in ids else value
            if isinstance(value, dict):
                return {k: rename(v) for k, v in value.items()}
            return [rename(v) for v in value] if isinstance(value, list) else value
        for key, value in source.items():
            if isinstance(value, list):
                building.setdefault(key, []).extend(rename(value))

    annex(_two_rooms(), 'scope:')
    annex(patio()['buildings'][0], 'patio:')
    building['openings'].append(dict(id='scope:window', wall='scope:s1', at=3, width=2,
                                      kind='window', sill=3, head=7, state='settled'))
    building['anchors'].append(dict(id='scope:anchor', kind='outlet', device=None,
                                    host={'wall': 'scope:s2', 'side': 'left', 'at': 4, 'z': 2}, offset=0))
    building['items'].append(dict(id='scope:item', asset='test-chair', rotation=0, scale=1,
                                  host={'floor': 'scope:kitchen', 'u': .5, 'v': .5}))
    building['roofs'].append(roofs.from_section(dict(id='scope:roof', level='scope:L1',
        rect=[60, 0, 80, 10], kind='gable', ridge='x', plate=9, pitch=6, overhang=1)))
    building['stairs'].append(dict(id='scope:stair', level='scope:L1',
        **{'from': [2, 2], 'to': [8, 2]}, width=3, rise_to=3, style='solid', rail='both'))
    building['dormers'].append(dict(id='scope:dormer', roof='scope:roof', edge=0,
                                   at=5, width=3, pitch=3, state='settled'))
    porch = next(p for p in building['porches_detail'] if p['id'] == 'patio:patio')
    porch['stairs'] = [dict(id='pstair:scope', at=[8, 0], width_ft=3, riser_in=7,
                            tread_in=11, treads=True)]
    porch['columns'][0]['id'] = 'scope:post'
    porch['columns'][1]['id'] = 'scope:post2'
    proposal = dict(id='scope:proposal', kind='opening', against='scope:window',
                    piece={**copy.deepcopy(building['openings'][-1]), 'width': 2.5})
    building['proposals'].append(proposal)
    face = next(f for f in twin_solar.faces(building) if f['roof'] == 'scope:roof')
    zones = []
    for x in range(61, 79, 2):
        for y in range(1, 9, 2):
            zone = dict(id=f'scope:solar{len(zones)}', roof='scope:roof', plane=face['plane'],
                        rect=[x, y, x + 1, y + 1], panel_width=.4, panel_height=.4)
            if twin_solar.error(building, zone, zones) is None:
                zones.append(zone)
    assert len(zones) >= 2
    building.setdefault('solar_zones', []).append(zones[0])
    # Every row is independently applied to this same baseline.
    values = [
        dict(op='move_joint', joint='scope:j2', to=[21, 0]),
        dict(op='move_joints', joints=[dict(joint='scope:j2', to=[21, 0])]),
        dict(op='move_wall', wall='scope:e', by=-.25),
        dict(op='move_room', room='scope:dining', by=[.25, 0]),
        dict(op='split_wall', wall='scope:e', at=5),
        dict(op='add_wall', level='scope:L1', **{'from': [30, 0], 'to': [30, 10]}),
        dict(op='draw_room', level='scope:L1', polygon=[[30, 0], [40, 0], [40, 10], [30, 10]]),
        dict(op='split_room', room='scope:kitchen', **{'from': [0, 5], 'to': [12, 5]}),
        dict(op='move_hosted', id='scope:window', at=3.25),
        dict(op='resize_opening', id='scope:window', width=2.5),
        dict(op='add_opening', wall='scope:s2', at=4, width=2, kind='window'),
        dict(op='delete', id='scope:window'),
        dict(op='delete', id='scope:e'),
        dict(op='delete', id='scope:dining'),
        dict(op='delete', id='scope:anchor'),
        dict(op='set_room_kind', room='scope:kitchen', kind='porch'),
        dict(op='add_porch', level='scope:L1', roof='none',
             polygon=[[0, -5], [12, -5], [12, 0], [0, 0]]),
        dict(op='add_porch_post', porch='patio:patio', at=[8, 1], size=.5),
        dict(op='update_porch_post', porch='patio:patio', post='scope:post', at=[2, 1]),
        dict(op='delete_porch_post', porch='patio:patio', post='scope:post'),
        dict(op='add_porch_stair', porch='patio:patio', at=[16, 4], width_ft=3),
        dict(op='update_porch_stair', porch='patio:patio', stair='pstair:scope', at=[9, 0]),
        dict(op='delete_porch_stair', porch='patio:patio', stair='pstair:scope'),
        dict(op='move_posts_to_roof', porch='patio:patio', roof='patio:shade'),
        dict(op='set_porch_foundation', id='patio:patio', foundation={'type': 'solid'}),
        dict(op='set_foundation', foundation={'mode': 'fixed', 'offset_ft': 1}),
        dict(op='add_solar_zone', **zones[1]),
        dict(op='update_solar_zone', id=zones[0]['id'], count=1),
        dict(op='add_stair', level='scope:L1', **{'from': [2, 2], 'to': [8, 2]}, rise_to=3),
        dict(op='update_stair', id='scope:stair', width=4),
        dict(op='set_roof_support', id='patio:shade', support={'kind': 'post', 'count': 2}),
        dict(op='move_roof', id='scope:roof', by=[.25, 0]),
        dict(op='draw_roof', level='scope:L1', area=[[30, 0], [40, 0], [40, 10], [30, 10]], plate=9),
        dict(op='roof_over', rooms=['scope:kitchen']),
        dict(op='set_roof_edge', roof='scope:roof', edge=0, gutter=True),
        dict(op='move_roof_edge', roof='scope:roof', edge=0, by=.25),
        dict(op='add_dormer', roof='scope:roof', edge=0, at=12, width=3, pitch=3),
        dict(op='move_dormer', id='scope:dormer', at=6),
        dict(op='add_level', name='Scope upper', elevation=30, ceiling=8),
        dict(op='move_building', to=[100, 100]),
        dict(op='rotate_building', rotation=15),
        dict(op='move', piece='scope:window', by=[.25, 0]),
        dict(op='rotate', to=15),
        dict(op='set', piece='scope:kitchen', field='name', value='Legacy scope kitchen'),
        dict(op='delete', piece='scope:window'),
        dict(op='add_item', asset='test-chair', host={'floor': 'scope:kitchen', 'u': .5, 'v': .5}),
        dict(op='add_anchor', kind='outlet', host={'wall': 'scope:s2', 'side': 'left', 'at': 6, 'z': 2}),
        dict(op='add_equipment', kind='parking', host={'floor': 'scope:kitchen', 'u': .5, 'v': .5}),
        dict(op='set', id='scope:kitchen', field='name', value='Scope kitchen'),
        dict(op='set_object', id='scope:item', properties={'scale': 1.2}),
        dict(op='set_material', target={'room': 'scope:kitchen', 'surface': 'floor'},
             material={'id': 'wood_floor', 'color': '#a0784f'}),
        dict(op='accept_proposal', id='scope:proposal'),
        dict(op='dismiss_proposal', id='scope:proposal'),
    ]
    return model, [{**op, 'building': 'pool-house'} for op in values]
