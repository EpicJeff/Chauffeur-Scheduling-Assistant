"""Hand porches through the real op route, persistence, history and build bridge."""
from copy import deepcopy
import os
import json
import math
from pathlib import Path
import sys
import tempfile

os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_add_porch_')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_twin_model_ops_more import _house, _b, _client, _people, _enforced
from services import storage, twin_store as ts, twin_model_bridge as bridge, twin_porches, twin_model_ops as ops, twin_model_roofs as roofs

POLYGON = [[2, 0], [10, 0], [10, -6], [2, -6]]


def seed(model=None):
    storage.patch_settings({'house_twin': None, 'house_twin_cost': None})
    ts.push_round(bridge.flatten(model or _house()), 'build')


def post(client, operation, status=200):
    response = client.post('/api/house/editor/op', headers=_people()['parent'], json={'op': operation})
    assert response.status_code == status, response.text
    return response.json()


def add(client, roof='shed', **kwargs):
    return post(client, dict(op='add_porch', building='B1', level='L1', polygon=POLYGON, roof=roof, **kwargs))


def garden(model, ends, state='settled'):
    building = _b(model)
    building['joints'] += [dict(id='garden-a', level='L1', at=ends[0]), dict(id='garden-b', level='L1', at=ends[1])]
    building['walls'].append(dict(id='garden', level='L1', joints=['garden-a', 'garden-b'],
                                  state=state, kind='solid', exterior=False, height=9, thickness=.5))
    return model


def seed_proposal(model):
    seed()
    # Preserve the raw connected snapshot: ordinary fixture normalization drops
    # proposal states before porch snapping gets a chance to exercise its rule.
    with ts.LIFECYCLE, ts._LOCK:
        ts._append_round(ts._state(), deepcopy(model), 'build', normalized=True)


def run():
    from twin_porch_clip_cases import cases, house, rectangle, turn_cases, corner_cases, coverage_cases, TURN
    from services import twin_porch_stairs as sides
    # Unit distances and inward orientation must match the client on both axes.
    for length in (8, 80):
        for vertical in (False, True):
            rotate = lambda p: [-p[1], p[0]] if vertical else p
            room = [rotate(p) for p in [[0,0],[length,0],[length,10],[0,10]]]
            for reverse_wall in (False, True):
                a, b = (room[1], room[0]) if reverse_wall else (room[0], room[1])
                for reverse_room in (False, True):
                    solid = list(reversed(room)) if reverse_room else room
                    for depth, turn in ((0, False), (.5e-9, False), (2e-9, True)):
                        poly = [rotate(p) for p in [[2,-6],[6,-6],[6,depth],[2,depth]]]
                        assert ops._porch_turns_corner(poly, a, b, [dict(kind='room', polygon=solid)]) == turn
    house_room = dict(kind='room', polygon=[[0,0],[24,0],[24,10],[0,10]])
    porch_room = dict(kind='porch', polygon=[[2,0],[8,0],[8,-6],[2,-6]])
    for rooms in ([house_room, porch_room], [porch_room, house_room]):
        assert not ops._porch_turns_corner([[8,0],[16,0],[16,-6],[8,-6]], [0,0], [24,0], rooms)
    # Outside wall coverage is a union: contiguous splits/overlaps are fine,
    # but an actual gap on the host line refuses, independent of winding/axis.
    for vertical in (False, True):
        rotate = lambda p: [-p[1], p[0]] if vertical else p
        room = dict(kind='room', polygon=[rotate(p) for p in house_room['polygon']])
        poly = [rotate(p) for p in [[2,0],[6,0],[6,-6],[2,-6]]]
        for reverse in (False, True):
            a, b = map(rotate, ([24,0],[0,0]) if reverse else ([0,0],[24,0]))
            for gap, turn in ((0, False), (.5e-9, False), (2e-9, True)):
                edges = [(rotate([0,0]), rotate([4,0])), (rotate([4+gap,0]), rotate([24,0]))]
                assert ops._porch_turns_corner(poly, a, b, [room], edges) == turn
    for case in coverage_cases():
        for vertical in (False, True):
            rotate = lambda p: [-p[1], p[0]] if vertical else p
            room = dict(kind='room', polygon=[rotate(p) for p in house_room['polygon']])
            c, d = case['edge']
            poly = [rotate(p) for p in [c, d, [d[0], -6], [c[0], -6]]]
            edges = [tuple(map(rotate, edge)) for edge in case['walls']]
            for reverse in (False, True):
                a, b = map(rotate, ([24,0],[0,0]) if reverse else ([0,0],[24,0]))
                assert ops._porch_turns_corner(poly, a, b, [room], edges) == case['turns'], case['name']
        print('  ok host-line coverage', case['name'])
    client = _client()
    with _enforced():
        for case in corner_cases():
            for roof_kind in ('none', 'shed', 'gable'):
                seed(house(case['house']))
                result = post(client, dict(op='add_porch', building='B1', level='L1',
                                          polygon=case['polygon'], roof=roof_kind))
                room = next(r for r in _b(result['model'])['rooms'] if r['kind'] == 'porch')
                assert ops.twin_model._same_outline(room['polygon'], case['polygon']), case['name']
            print('  ok unhosted', case['name'], 'prefers a roofable wall')
        for case in cases():
            if case.get('smaller'):
                # Both components contact the house. The larger one's 12 ft
                # contact outranks the smaller one's 10 ft, even though only
                # the smaller rectangle would accept a simple roof.
                model = house(case['house'], case.get('non_exterior', ())); b = _b(model); positions = ops._positions(b)
                contacts = lambda polygon: max(sum((ov[1]-ov[0]) if (ov := ops._collinear_overlap(
                    *(positions[j] for j in w['joints']), a, z)) else 0 for a,z in ops.roofs._segments(polygon))
                    for w in b['walls'] if w.get('exterior'))
                assert contacts(case['expected']) == 12 and contacts(case['smaller']) == 10
                left_host = b['walls'][2]; small_host = b['walls'][8]
                assert ops._porch_turns_corner(case['expected'], *(positions[j] for j in left_host['joints']), b['rooms'])
                assert not ops._porch_turns_corner(case['smaller'], *(positions[j] for j in small_host['joints']), b['rooms'])
                kept, _ = ops.apply(model, dict(op='add_porch',building='B1',level='L1',polygon=rectangle(case),roof='none'))
                porch = next(r for r in _b(kept)['rooms'] if r['kind'] == 'porch')
                assert ops.twin_model._same_outline(porch['polygon'],case['expected'])
            for explicit_host in (False, True):
                seed(house(case['house'], case.get('non_exterior', ()))); before = ts.current_model(); count = len(ts.rounds())
                operation = dict(op='add_porch', building='B1', level='L1',
                                 polygon=rectangle(case), roof=case.get('roof', 'none'))
                if explicit_host:
                    operation['host_wall'] = 'cw0'
                reason = case.get('reason') if explicit_host else case.get('unhosted_reason', case.get('reason'))
                result = post(client, operation, 400 if reason else 200)
                if reason:
                    assert result['error'] == reason, (case['name'], result)
                    assert ts.current_model() == before and len(ts.rounds()) == count
                    continue
                building = _b(result['model'])
                room = next(r for r in building['rooms'] if r['kind'] == 'porch')
                if case.get('pitches'):
                    legs = building['roofs']
                    assert sorted(r['pitch'] for r in legs) == case['pitches'], legs
                    assert {r['roof_group'] for r in legs} == {room['id']}
                    assert len({r['plate'] for r in legs}) == 1
                    sections = _b(result['plan'])['roof']['sections']
                    assert all(s['roof_group'] == room['id'] for s in sections)
                    heights = [s['plate'] + s['pitch']/12 * (s['rect'][2]-s['rect'][0]
                               if s['low_side'][0] == 'x' else s['rect'][3]-s['rect'][1]) for s in sections]
                    assert max(heights)-min(heights) < 1e-8, heights
                    assert any(ops.twin_model._overlap(a['area'], b['area']) > 1
                               for i,a in enumerate(legs) for b in legs[i+1:]), legs
                    print('  measured', case['name'], 'pitches', [r['pitch'] for r in legs],
                          'plates', [r['plate'] for r in legs], 'wall heights', heights)
                expected = case['expected'] if explicit_host else case.get('unhosted', case['expected'])
                assert ops.twin_model._same_outline(room['polygon'], expected), (case['name'], room)
                assert all(ops.twin_model._overlap(room['polygon'], other['polygon']) < 1e-9
                           for other in building['rooms'] if other['id'] != room['id'])
                positions = ops._positions(building)
                expected_house = []
                for i, (a, b) in enumerate(ops.roofs._segments(room['polygon'])):
                    length = math.dist(a, b)
                    covered = sorted(ov for w in building['walls'] if w.get('exterior') and w['kind'] != 'separator'
                                     if (ov := ops._collinear_overlap(a,b,*(positions[j] for j in w['joints']))))
                    cursor, longest = 0, 0
                    for lo, hi in covered + [(length,length)]:
                        longest = max(longest,lo-cursor);cursor = max(cursor,hi)
                    if longest < 2:
                        expected_house.append(i)
                if case['name'].startswith('plain overhang'):
                    assert not expected_house, 'the partly open back side keeps its handle'
                else:
                    assert expected_house
                assert [i for i in range(len(room['polygon'])) if sides.is_house_side(building,room,i)] == expected_house
                assert sides.side_handle_edges(building,room) == [i for i in range(len(room['polygon'])) if i not in expected_house]
                for edge in expected_house:
                    middle = sides.room_side(room,edge)['middle']
                    error = post(client,dict(op='add_porch_stair',building='B1',porch=room['id'],at=middle),400)
                    assert error['error'] == sides.OPEN, error
            print('  ok server clipping, Argyle rectangle and house sides:', case['name'])

        from twin_porch_clip_cases import wrap_cases
        for case in [c for c in wrap_cases() if c['name'] in ('wrap unequal', 'wrap depth limit')]:
            seed(house(case['house']))
            result = post(client, dict(op='add_porch', building='B1', level='L1',
                                      polygon=case['polygon'], roof='shed', host_wall='cw0'))
            records = _b(result['model'])['roofs']
            # These free ends formerly inherited another leg's shortened eave.
            free_axis, free_at = (0, 4) if case['name'] == 'wrap unequal' else (1, 6)
            found = []
            for record in records:
                for edge,(a,b) in zip(record['edges'], ops.roofs._segments(record['area'])):
                    if abs(a[free_axis]-free_at) < 1e-8 and abs(b[free_axis]-free_at) < 1e-8:
                        found.append(edge.get('overhang_ft', record['overhang']))
            assert found and all(v == 1 for v in found), (case['name'], found)
            steeper = max(records, key=lambda r:r['pitch'])
            changed = post(client, dict(op='set', building='B1', id=steeper['id'], field='overhang', value=2))
            changed_records = _b(changed['model'])['roofs']
            assert all(r['overhang'] == 2 for r in changed_records), changed_records
            record = next(r for r in changed_records if r['id'] == steeper['id'])
            eave = next(e for e in record['edges'] if e['setting'] == 'sloped')
            assert abs(eave['overhang_ft']-2*3/record['pitch']) < 1e-8, record
            for member in changed_records:
                for edge,(a,b) in zip(member['edges'], ops.roofs._segments(member['area'])):
                    if abs(a[free_axis]-free_at) < 1e-8 and abs(b[free_axis]-free_at) < 1e-8:
                        assert edge.get('overhang_ft', member['overhang']) == 2
            # Real eave extraction consumes server sections, not reconstructed
            # test rectangles. The perpendicular endpoints meet in 3D.
            from test_twin_roof_mitre_js import eave_separation
            assert eave_separation(_b(changed['plan'])) < 1e-8
            print('  ok', case['name'], 'free ends grow to 2 ft; edited eaves meet at separation 0')
            # Re-matching the group's pitches above 3:12 uses its shallowest
            # pitch as the common drop, rather than a hard-coded 3:12 eave.
            rematched = deepcopy(changed['model'])
            for member in _b(rematched)['roofs']:
                member['pitch'] *= 4/3
                for edge in member['edges']:
                    if edge['setting'] == 'sloped':
                        edge['pitch'] = member['pitch']
            group = steeper['roof_group']
            ops._porch_group_overhang(_b(rematched), group, 2)
            shallowest = min(_b(rematched)['roofs'], key=lambda r:r['pitch'])
            shallow_eave = next(e for e in shallowest['edges'] if e['setting'] == 'sloped')
            assert shallowest['pitch'] == 4
            assert shallow_eave.get('overhang_ft', shallowest['overhang']) == 2
            assert eave_separation(_b(bridge.flatten(rematched))) < 1e-8
            # A person changing one derived edge value owns that edge thereafter.
            edited = deepcopy(_b(changed['model']))
            personal = next(r for r in edited['roofs'] if r['id'] == steeper['id'])
            edge = next(e for e in personal['edges'] if e['setting'] == 'sloped')
            edge['overhang_ft'] = .123
            ops._porch_group_overhang(edited, personal['roof_group'], 3)
            assert edge['overhang_ft'] == .123
            before_offsets = deepcopy([r['edges'] for r in edited['roofs']])
            personal['pitch'] += 1
            for edge in personal['edges']:
                edge['pitch'] = personal['pitch']
            ops._porch_group_overhang(edited, personal['roof_group'], 4)
            assert all(
                a.get('overhang_ft') == b.get('overhang_ft')
                for old,new in zip(before_offsets, [r['edges'] for r in edited['roofs']]) for a,b in zip(old,new))
            # A broken hip makes siblings independent, including their free rakes.
            for field in ('pitch', 'plate'):
                seed(changed['model'])
                broken = post(client, dict(op='set', building='B1', id=steeper['id'],
                                           field=field, value=record[field]+1))
                before = deepcopy(_b(broken['model'])['roofs'])
                independent = post(client, dict(op='set', building='B1', id=steeper['id'],
                                                field='overhang', value=3))
                after = _b(independent['model'])['roofs']
                for old, new in zip(before, after):
                    assert new['overhang'] == (3 if old['id'] == steeper['id'] else old['overhang'])
                    if old['id'] != steeper['id']:
                        assert new == old, (field, old, new)
                    assert new.get('derived_overhangs') == old.get('derived_overhangs')
                    assert [e.get('overhang_ft') for e in new['edges']] == [e.get('overhang_ft') for e in old['edges']]
                print('  ok', case['name'], field, 'break keeps sibling overhangs independent')

        # Real exterior risers at steps and bays do not turn behind the host.
        for case in (cases()[0], cases()[1], cases()[3]):
            model = house(case['house'])
            for roof_kind in ('shed', 'gable'):
                seed(model)
                result = post(client, dict(op='add_porch', building='B1', level='L1',
                                          polygon=rectangle(case), host_wall='cw0', roof=roof_kind))
                building = _b(result['model'])
                solid = [r for r in building['rooms'] if r['kind'] != 'porch']
                assert building['roofs']
                for roof in building['roofs']:
                    assert all(ops.twin_model._overlap(roof['area'], room['polygon']) < 1e-9 for room in solid)
                sections = _b(result['plan'])['roof']['sections']
                assert len(sections) == {'inside corner': 1, 'step': 2, 'U around bay': 3}[case['name']]
                assert all(s['kind'] == roof_kind for s in sections), sections
                if roof_kind == 'shed':
                    assert len({s['plate']-s['pitch']/12*s['rect'][1] for s in sections}) == 1
                    porch = next(r for r in building['rooms'] if r['kind'] == 'porch')
                    assert {r['roof_group'] for r in building['roofs']} == {porch['id']}
            print('  ok clipped', case['name'], 'roof squares without room overlap; shed rectangles share a plane')

        # The reported regression: an already-clear inside-corner rectangle.
        seed(house([[0,0],[12,0],[12,-6],[24,-6],[24,10],[0,10]]))
        inside = ts.current_model()
        for roof_kind in ('shed', 'gable'):
            seed(inside)
            post(client, dict(op='add_porch', building='B1', level='L1', host_wall='cw0',
                              polygon=[[4,0],[12,0],[12,-5],[4,-5]], roof=roof_kind))
        print('  ok already-clear inside corner accepts Shed and Gable')

        for case in turn_cases():
            for roof_kind in ('none', 'shed', 'gable'):
                seed(house(case['house'])); before = ts.current_model(); count = len(ts.rounds())
                result = post(client, dict(op='add_porch', building='B1', level='L1',
                                          polygon=case['polygon'], host_wall=f"cw{case['host']}", roof=roof_kind),
                              case['expected_status'][roof_kind])
                if case['expected_status'][roof_kind] == 400:
                    from twin_porch_clip_cases import IRREGULAR
                    assert result['error'] == (TURN if roof_kind == 'gable' else IRREGULAR), (case['name'], result)
                    assert ts.current_model() == before and len(ts.rounds()) == count
            print('  ok behind-host', case['name'], 'uses the Shed leg gate and refuses Gable atomically')

        for scenario, ends, expected in [
            ('joint', [[3.3, -6.6], [0, -10]], [[3.3, 0], [10, 0], [10, -6.6], [3.3, -6.6]]),
            ('wall', [[10.5, -2], [10.5, -12]], [[4, 0], [10.5, 0], [10.5, -6], [4, -6]]),
        ]:
            seed(garden(_house(), ends))
            result = post(client, dict(op='add_porch', building='B1', level='L1', roof='none',
                                       polygon=[[4, 0], [10, 0], [10, -6], [4, -6]]))
            room = next(r for r in _b(result['model'])['rooms'] if r['kind'] == 'porch')
            assert {tuple(p) for p in room['polygon']} == {tuple(p) for p in expected}, room
            print('  ok', scenario, 'far-corner target saves through the route')

        model = garden(_house(), [[10.5, -2], [10.5, -12]], 'proposal')
        assert ops._joint(deepcopy(_b(model)), 'L1', [10, -6], snap=True)['at'] == [10.5, -6]
        assert ops._joint(deepcopy(_b(model)), 'L1', [10, -6], snap=True, skip_proposals=True)['at'] == [10, -6]
        seed_proposal(model)
        assert next(w for w in _b(ts.current_model())['walls'] if w['id'] == 'garden')['state'] == 'proposal'
        assert not any(w['id'] == 'garden' for w in _b(bridge.flatten(ts.current_model()))['walls'])
        rectangle = [[4, 0], [10, 0], [10, -6], [4, -6]]
        result = post(client, dict(op='add_porch', building='B1', level='L1', roof='none', polygon=rectangle))
        room = next(r for r in _b(result['model'])['rooms'] if r['kind'] == 'porch')
        assert {tuple(p) for p in room['polygon']} == {tuple(p) for p in rectangle}, room
        print('  ok porch snapping and drawing skip proposal walls; other joint callers retain their rule')

        seed_proposal(garden(_house(), [[7, -3], [7, -9]], 'proposal'))
        before_joints = {j['id'] for j in _b(ts.current_model())['joints']}
        result = post(client, dict(op='add_porch', building='B1', level='L1', roof='none', polygon=rectangle))
        building = _b(result['model'])
        room = next(r for r in building['rooms'] if r['kind'] == 'porch')
        assert {tuple(p) for p in room['polygon']} == {tuple(p) for p in rectangle}, room
        added_joints = [j['at'] for j in building['joints'] if j['id'] not in before_joints]
        assert len(added_joints) == 4 and {tuple(p) for p in added_joints} == {tuple(p) for p in rectangle}, added_joints
        print('  ok proposal crossing a porch edge adds only the porch corners, no crossing joint')

        seed(garden(_house(), [[11.5, -6.6], [0, -10]]))
        before = ts.current_model(); count = len(ts.rounds())
        error = post(client, dict(op='add_porch', building='B1', level='L1', roof='none',
                                 polygon=[[4, 0], [11.4, 0], [11.4, -6], [4, -6]]), 400)
        assert error['error'] == 'A porch corner lands just off another corner or wall: end it on that corner or at least 1 ft away.', error
        assert ts.current_model() == before and len(ts.rounds()) == count
        print('  ok incompatible corner targets refuse atomically with the honest snap reason')

        seed()
        corner_by_corner = [[2, 0], [11.4, 0], [11.4, -8], [6, -8], [6, -4], [2, -4]]
        expected = [[2, 0], [12, 0], [12, -8], [6, -8], [6, -4], [2, -4]]
        result = post(client, dict(op='add_porch', building='B1', level='L1', roof='none', polygon=corner_by_corner))
        room = next(r for r in _b(result['model'])['rooms'] if r['kind'] == 'porch')
        assert len(room['polygon']) == 6 and {tuple(p) for p in room['polygon']} == {tuple(p) for p in expected}, room
        print('  ok corner-by-corner L porch snaps its near-joint end and retains its notch')

        for roof_kind in ('shed', 'none'):
            for polygon, expected in [
                ([[2, 0], [11.25, 0], [11.25, -6], [2, -6]],
                 [[2, 0], [12, 0], [12, -6], [2, -6]]),
                ([[.6, 0], [8, 0], [8, -6], [.6, -6]],
                 [[0, 0], [8, 0], [8, -6], [0, -6]]),
                ([[2, .5], [10, .5], [10, -6], [2, -6]], POLYGON),
                (POLYGON, POLYGON),
            ]:
                seed()
                result = post(client, dict(op='add_porch', building='B1', level='L1',
                                           polygon=polygon, roof=roof_kind))
                room = next(r for r in _b(result['model'])['rooms'] if r['kind'] == 'porch')
                assert {tuple(p) for p in room['polygon']} == {tuple(p) for p in expected}, room
                saved_room = next(r for r in _b(ts.current_model())['rooms'] if r['kind'] == 'porch')
                assert saved_room['polygon'] == room['polygon']
            print('  ok', roof_kind, 'corner snaps keep both ends square and distant corners unchanged')

        for roof_kind, pitch in [('shed', 3), ('gable', 6), ('none', None)]:
            seed(); before = ts.current_model(); count = len(ts.rounds()); base = ts.current_id()
            result = add(client, roof_kind, host_wall='s1')
            assert result['words'].startswith('Added the porch.'), result['words']
            assert len(ts.rounds()) == count + 1
            building = _b(result['model'])
            room = next(r for r in building['rooms'] if r['kind'] == 'porch')
            detail = next(p for p in building['porches_detail'] if p['id'] == room['id'])
            assert room['name'] == 'Porch' and room['level'] == 'L1'
            assert room['foundation'] == twin_porches.DEFAULT
            assert detail['screened'] is False and detail['columns']
            assert all(c['shape'] == 'square' and c['size'] == .5 for c in detail['columns'])
            assert detail['polygon'] == room['polygon'] and detail['floor'] == 0
            # Feed the same polygon/detail through the real build bridge, then
            # compare every domain field; identity/provenance belongs to its author.
            flat = bridge.flatten(before)
            _b(flat)['porches'] = [deepcopy(detail)]
            built = _b(bridge.assemble(flat)[0])
            build_room = next(r for r in built['rooms'] if r['id'] == room['id'])
            for key in ('id', 'kind', 'name', 'level', 'polygon', 'foundation', 'state'):
                assert room[key] == build_room[key], (key, room, build_room)
            assert detail == next(p for p in built['porches_detail'] if p['id'] == room['id'])
            old_points = ops._positions(_b(before)); points = ops._positions(building)
            for wall in building['walls']:
                if wall['kind'] == 'solid':
                    a, b = (points[j] for j in wall['joints'])
                    assert any(ops._collinear_overlap(a, b, *(old_points[j] for j in old['joints']))
                               for old in _b(before)['walls'] if old['kind'] == 'solid')
            roofs = [r for r in building['roofs'] if r['id'] not in {r['id'] for r in _b(before)['roofs']}]
            assert len(roofs) == (0 if roof_kind == 'none' else 1)
            if roofs:
                roof = roofs[0]
                assert roof['pitch'] == pitch and roof['overhang'] == 1
                assert abs(sum(abs(p[0]) for p in roof['area']) - sum(abs(p[0]) for p in room['polygon'])) < 1e-8
                section = next(r for r in _b(result['plan'])['roof']['sections'] if r['roof'] == roof['id'])
                assert section['kind'] == roof_kind
                assert section.get('low_side') == 'y0' if roof_kind == 'shed' else section['ridge'] == 'y'
                assert section['rect'] == [2, -6, 10, 0]
            saved = ts.current_model()
            # Save/load uses the same public path a person uses in Houses.
            response = client.post('/api/house/editor/houses', headers=_people()['parent'], json={'name': 'Hand porch'})
            assert response.status_code == 200, response.text
            save_id = response.json()['save']['id']
            ts.revert(base)
            assert ts.current_model() == before, 'one undo removes the porch and its roof'
            loaded = client.post(f'/api/house/editor/houses/{save_id}/load', headers=_people()['parent'])
            assert loaded.status_code == 200, loaded.text
            assert ts.current_model() == saved
            print('  ok', roof_kind, 'build parity, roof, one history step, undo and named save/load')

        seed(); before = ts.current_model(); count = len(ts.rounds())
        for polygon, words in [
            ([[.2, 0], [.8, 0], [.8, -.5], [.2, -.5]], 'A porch needs at least 4 by 4 feet.'),
            ([[30, 0], [38, 0], [38, -6], [30, -6]], 'Draw the porch against an outside wall.'),
            ([[2, 0], [5, 0], [5, -6], [2, -6]], 'A porch needs at least 4 by 4 feet.'),
            ([[2, 0], [10, 0], [10, 6], [2, 6]], 'Draw the porch against an outside wall.'),
            ([[12, 2], [12, 8], [18, 8], [18, 2]], 'Draw the porch against an outside wall.'),
        ]:
            error = post(client, dict(op='add_porch', building='B1', level='L1', polygon=polygon, roof='shed'), 400)
            assert error['error'] == words, error
            assert ts.current_model() == before and len(ts.rounds()) == count
        for extra in ({'roof': 'hip'}, {'host_wall': 'mid'}, {'level': 'missing'}):
            operation = dict(op='add_porch', building='B1', level='L1', polygon=POLYGON, roof='shed')
            operation.update(extra); post(client, operation, 400)
            assert ts.current_model() == before
        print('  ok refusals are atomic and use the required words')

        seed()
        concave = [[2, 0], [10, 0], [10, -8], [6, -8], [6, -4], [2, -4]]
        result = post(client, dict(op='add_porch', building='B1', level='L1', polygon=concave, roof='shed'))
        sections = _b(result['plan'])['roof']['sections']
        assert len(sections) == 2 and all(s['kind'] == 'shed' and s['low_side'] == 'y0' and s['pitch'] == 3 for s in sections), sections
        assert len({s['plate'] - s['pitch'] / 12 * s['rect'][1] for s in sections}) == 1, 'the concave shed must stay on one continuous plane'
        seed()
        angled = [[2, 0], [10, 0], [12, -6], [2, -6]]
        result = post(client, dict(op='add_porch', building='B1', level='L1', polygon=angled, roof='none'))
        assert next(r for r in _b(result['model'])['rooms'] if r['kind'] == 'porch')['polygon'] == angled
        assert not _b(result['model'])['roofs']
        seed()
        post(client, dict(op='add_wall', building='B1', level='L1', **{'from': [6, 0], 'to': [6, -6]}))
        before = ts.current_model(); count = len(ts.rounds())
        error = post(client, dict(op='add_porch', building='B1', level='L1', polygon=POLYGON, roof='shed'), 400)
        assert error['error'] == 'A wall divides this porch. Draw the porch on one side of it.', error
        assert ts.current_model() == before and len(ts.rounds()) == count
        print('  ok concave shed, angled unroofed porch and atomic refusal of a divided footprint')

        seed(); rid = _b(ts.current_model())['rooms'][0]['id']
        post(client, dict(op='roof_over', building='B1', rooms=[rid], pitch=6))
        post(client, dict(op='set_material', building='B1', target={'room': rid, 'surface': 'floor'}, material={'id': 'wood_planks'}))
        original = ts.current_model()
        for kind, words in [('porch', 'Made this room a porch.'), ('room', 'Made this porch a room.')]:
            count = len(ts.rounds())
            result = post(client, dict(op='set_room_kind', building='B1', room=rid, kind=kind))
            assert result['words'].startswith(words), result['words']
            assert len(ts.rounds()) == count + 1
            building = _b(result['model']); room = next(r for r in building['rooms'] if r['id'] == rid)
            assert room['kind'] == kind
            assert building['walls'] == _b(original)['walls'] and building['roofs'] == _b(original)['roofs']
            if kind == 'porch':
                assert room['foundation'] == twin_porches.DEFAULT
                post(client, dict(op='set_material', building='B1', target={'porch': rid, 'part': 'column'}, material={'id': 'trim'}))
                custom = deepcopy(twin_porches.DEFAULT); custom['post_in'] = 10
                post(client, dict(op='set_porch_foundation', building='B1', id=rid, foundation=custom))
                again = post(client, dict(op='set_room_kind', building='B1', room=rid, kind='porch'))
                assert next(r for r in _b(again['model'])['rooms'] if r['id'] == rid)['foundation'] == custom
            else:
                assert 'foundation' not in room
                assert not any(p['id'] == rid for p in building['porches_detail'])
                assert room.get('porch_materials') == {'column': {'id': 'trim'}}, 'Type must keep the porch material overrides'
                expected = deepcopy(next(r for r in _b(original)['rooms'] if r['id'] == rid))
                expected['porch_materials'] = {'column': {'id': 'trim'}}
                for key in ('src',): expected.pop(key, None)
                actual = deepcopy(room); actual.pop('src', None)
                assert actual == expected
        post(client, dict(op='set_room_kind', building='B1', room=rid, kind='deck'), 400)
        restored = post(client, dict(op='set_room_kind', building='B1', room=rid, kind='porch'))
        detail = next(p for p in _b(restored['model'])['porches_detail'] if p['id'] == rid)
        assert detail['materials'] == {'column': {'id': 'trim'}}
        print('  ok Type both ways preserves the room, walls, roof and existing porch choices')

        household = bridge.assemble(json.loads((Path(__file__).parent / 'fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8')))[0]
        seed(household)
        before = ts.current_model(); base = ts.current_id(); count = len(ts.rounds())
        building = next(b for b in before['buildings'] if any(r['kind'] == 'porch' for r in b['rooms']))
        rid = next(r['id'] for r in building['rooms'] if r['kind'] == 'porch')
        result = post(client, dict(op='delete', building=building['id'], id=rid))
        after = next(b for b in result['model']['buildings'] if b['id'] == building['id'])
        assert result['words'].startswith('Deleted the porch.')
        assert not any(r['id'] == rid for r in after['rooms'])
        assert not any(p['id'] == rid for name in ('porches_detail', 'porches') for p in after.get(name, []))
        assert not after.get('porch') or after['porch'].get('id') != rid
        assert after['roofs'] == building['roofs']
        assert len(ts.rounds()) == count + 1
        ts.revert(base); assert ts.current_model() == before
        # A legacy leftover must remain until a person deletes it, and all
        # aliases for it must disappear in that one operation.
        seed()
        orphan = dict(id='orphan-porch', polygon=deepcopy(POLYGON), floor=0, level='L1', columns=[{'at': [2, -6], 'size': .5}])
        def leftover(model):
            b = _b(model)
            b['porches_detail'] = [deepcopy(orphan)]
            b['porches'] = [deepcopy(orphan)]
            b['porch'] = deepcopy(orphan)
            return model
        ts.update_model(leftover)
        before = ts.current_model(); base = ts.current_id()
        assert _b(before)['porches_detail'], 'no automatic load-time cleanup'
        result = post(client, dict(op='delete', building='B1', id='orphan-porch'))
        after = _b(result['model'])
        assert result['words'].startswith('Deleted the porch.')
        assert not after['porches_detail'] and not after.get('porches') and not after.get('porch')
        assert after['rooms'] == _b(before)['rooms'] and after['walls'] == _b(before)['walls']
        ts.revert(base); assert ts.current_model() == before
        print('  ok household porch deletion and legacy orphan cleanup are complete, explicit and undoable')


if __name__ == '__main__':
    try:
        run()
    finally:
        storage.db.close()
