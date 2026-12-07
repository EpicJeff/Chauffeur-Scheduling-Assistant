"""Invented settled geometry shared by the clipping route and Node tests."""
SIZE = 'Leave at least 4 ft of porch here, or end the drag at the wall.'
TURN = 'A porch that turns a corner takes a Shed or no roof.'
IRREGULAR = "This porch's shape is too irregular for a Shed. Choose None."
DEPTH = 'The sides of this porch differ too much in depth for one Shed. Choose None.'


def house(points, non_exterior=()):
    from test_twin_add_porch_ops import _house, _b
    model = _house()
    b = _b(model)
    b['joints'] = [dict(id=f'cj{i}', at=p, level='L1') for i, p in enumerate(points)]
    b['walls'] = [dict(id=f'cw{i}', joints=[f'cj{i}', f'cj{(i+1)%len(points)}'],
                       level='L1', kind='solid', exterior=i not in non_exterior, height=9, thickness=.5)
                  for i in range(len(points))]
    b['rooms'] = [dict(id='clip-house', name='House', kind='room', level='L1',
                       polygon=points, joints=[j['id'] for j in b['joints']], state='settled')]
    b['levels'][0]['footprint'] = [j['id'] for j in b['joints']]
    return model


def cases():
    step = [[0,0],[12,0],[12,-4],[24,-4],[24,10],[0,10]]
    bay = [[0,0],[12,0],[12,-4],[20,-4],[20,0],[32,0],[32,10],[0,10]]
    split = [[0,0],[12,0],[12,-12],[16,-12],[16,0],[32,0],[32,10],[0,10]]
    angled = [[0,0],[12,0],[16,-4],[24,-4],[24,10],[0,10]]
    # The bridge above y=0 leaves an open back on the larger, left-hand piece.
    # A deep pier splits it from a smaller straight porch on the right. Its
    # left boundary is a real wall but is not marked as an exterior roof host.
    split_turn = [[0,0],[12,0],[12,-4],[24,-4],[24,4],[32,4],[32,-14],[36,-14],[36,0],[44,0],[44,10],[0,10]]
    return [
        dict(name='step', house=step, press=[4,0], drag=[20,-10],
             expected=[[4,0],[12,0],[12,-4],[20,-4],[20,-10],[4,-10]]),
        dict(name='inside corner', house=step, press=[4,0], drag=[20,-4],
             expected=[[4,0],[12,0],[12,-4],[4,-4]]),
        dict(name='outside corner', house=step, press=[4,0], drag=[30,-10],
             expected=[[4,0],[12,0],[12,-4],[24,-4],[24,0],[30,0],[30,-10],[4,-10]]),
        dict(name='U around bay', house=bay, press=[4,0], drag=[28,-10],
             expected=[[4,0],[12,0],[12,-4],[20,-4],[20,0],[28,0],[28,-10],[4,-10]]),
        dict(name='two pieces', house=split, press=[4,0], drag=[28,-8],
             expected=[[4,0],[12,0],[12,-8],[4,-8]],
             unhosted=[[16,0],[28,0],[28,-8],[16,-8]]),
        dict(name='sliver closes', house=[[0,0],[12,0],[12,-9.5],[24,-9.5],[24,10],[0,10]],
             press=[4,0], drag=[20,-10], expected=[[4,0],[12,0],[12,-9.5],[4,-9.5]]),
        dict(name='bay sliver splits', house=[[0,0],[12,0],[12,-9.5],[20,-9.5],[20,0],[32,0],[32,10],[0,10]],
             press=[4,0], drag=[28,-10], expected=[[4,0],[12,0],[12,-9.5],[4,-9.5]]),
        dict(name='thin part', house=[[0,0],[12,0],[12,-8],[24,-8],[24,10],[0,10]],
             press=[4,0], drag=[20,-10], reason=SIZE),
        # The edge [24,0]-[30,0] has no outside wall backing its high side.
        dict(name='past facade gable', house=step, press=[4,0], drag=[30,-10], roof='gable', reason=TURN,
             expected=[[4,0],[12,0],[12,-4],[24,-4],[24,0],[30,0],[30,-10],[4,-10]]),
        dict(name='past facade shed', house=step, press=[4,0], drag=[30,-10], roof='shed', reason=IRREGULAR,
             expected=[[4,0],[12,0],[12,-4],[24,-4],[24,0],[30,0],[30,-10],[4,-10]]),
        dict(name='step Shed', house=step, press=[4,0], drag=[20,-10], roof='shed',
             expected=[[4,0],[12,0],[12,-4],[20,-4],[20,-10],[4,-10]]),
        dict(name='inside corner Gable', house=step, press=[4,0], drag=[20,-4], roof='gable',
             expected=[[4,0],[12,0],[12,-4],[4,-4]]),
        dict(name='bay U Shed', house=bay, press=[4,0], drag=[28,-10], roof='shed',
             expected=[[4,0],[12,0],[12,-4],[20,-4],[20,0],[28,0],[28,-10],[4,-10]]),
        dict(name='angled cut None', house=angled, press=[4,0], drag=[20,-10],
             expected=[[4,0],[12,0],[16,-4],[20,-4],[20,-10],[4,-10]]),
        dict(name='angled cut roof', house=angled, press=[4,0], drag=[20,-10], roof='shed',
             reason='On an angled wall, choose None for the porch roof.'),
        *[dict(name=f'plain overhang {label}', house=[[0,0],[24,0],[24,10],[0,10]],
               press=[4,0], drag=[28,-6], roof=roof,
               expected=[[4,0],[28,0],[28,-6],[4,-6]])
          for label, roof in [('None', 'none'), ('Shed', 'shed'), ('Gable', 'gable')]],
        *wrap_cases(),
        dict(name='two pieces Shed', house=split, press=[4,0], drag=[28,-8], roof='shed',
             expected=[[4,0],[12,0],[12,-8],[4,-8]],
             unhosted=[[16,0],[28,0],[28,-8],[16,-8]]),
        *[dict(name='largest piece turns ' + roof, house=split_turn, press=[4,0], drag=[40,-10],
               roof=roof, reason=reason, non_exterior=[5],
               expected=[[4,0],[12,0],[12,-4],[24,-4],[24,0],[32,0],[32,-10],[4,-10]],
               smaller=[[36,0],[40,0],[40,-10],[36,-10]])
          for roof, reason in [('gable', TURN), ('shed', IRREGULAR)]],
    ]


def wrap_cases():
    solid = [[0,0],[24,0],[24,10],[0,10]]
    equal = [[4,0],[24,0],[24,6],[30,6],[30,-6],[4,-6]]
    unequal = [[4,0],[24,0],[24,6],[30,6],[30,-8],[4,-8]]
    end = [[-6,6],[0,6],[0,0],[24,0],[24,6],[30,6],[30,-6],[-6,-6]]
    ratio = [[4,0],[24,0],[24,6],[44,6],[44,-4],[4,-4]]
    limit = [[4,0],[24,0],[24,6],[40,6],[40,-4],[4,-4]]
    return [dict(name=name, house=solid, polygon=polygon, expected=polygon, roof=roof,
                 **({'reason':reason} if reason else {}), **({'pitches':pitches} if pitches else {}))
            for name,polygon,roof,reason,pitches in [
                ('wrap equal',equal,'shed',None,[3,3]),
                ('wrap unequal',unequal,'shed',None,[3,4]),
                ('wrap U',end,'shed',None,[3,3,3]),
                ('wrap depth limit',limit,'shed',None,[3,12]),
                ('wrap Gable',equal,'gable',TURN,None),
                ('wrap depth ratio',ratio,'shed',DEPTH,None)]]


def rectangle(case):
    if 'polygon' in case:
        return case['polygon']
    x,y = case['press']; u,v = case['drag']
    return [[x,y],[u,y],[u,v],[x,v]]


def open_ground_cases():
    """One press-to-drag rectangle can cross the house's outside corner."""
    solid = [[0,0],[24,0],[24,10],[0,10]]
    wrap = [[4,-6],[30,-6],[30,6],[24,6],[24,0],[4,0]]
    return [
        dict(name='open ground corner Shed', house=solid, press=[4,-6], drag=[30,6],
             roof='shed', expected=wrap, legs=2),
        dict(name='open ground corner None', house=solid, press=[4,-6], drag=[30,6],
             roof='none', expected=wrap),
        dict(name='open ground corner Gable', house=solid, press=[4,-6], drag=[30,6],
             roof='gable', expected=wrap, reason=TURN),
        dict(name='open ground misses wall', house=solid, press=[4,-6], drag=[20,-2],
             reason='Draw the porch against an outside wall.'),
        dict(name='open ground snaps to front', house=solid, press=[4,-6], drag=[20,.5],
             expected=[[4,-6],[20,-6],[20,0],[4,0]]),
        dict(name='open ground encloses room', house=solid, press=[-6,-6], drag=[30,16],
             # The existing server rejects the outer ring's room overlap before
             # reaching its enclosure check. Preserve that refusal for parity.
             reason='A porch corner lands just off another corner or wall: end it on that corner or at least 1 ft away.'),
    ]


def corner_cases():
    """The longest contact is the step front, but the facade can host a roof."""
    return [dict(name=name, house=cases()[0]['house'],
                 polygon=[[left,0],[12,0],[12,-4],[22,-4],[22,-10],[left,-10]])
            for name, left in [('review step repro', 4), ('corner-drawn step Shed', 8)]]


def coverage_cases():
    """Host-line coverage allows end overhangs, but never an open back or gap."""
    return [
        dict(name='overhang both ends Shed', edge=[[-4,0],[28,0]],
             walls=[[[0,0],[24,0]]], turns=False),
        dict(name='interior gap', edge=[[0,0],[30,0]],
             walls=[[[0,0],[10,0]], [[20,0],[30,0]]], turns=True),
        dict(name='no coverage', edge=[[26,0],[32,0]],
             walls=[[[0,0],[24,0]]], turns=True),
    ]


def turn_cases():
    """Corner-by-corner outlines that extend behind the pressed wall's line."""
    return [
        dict(name='classic front-to-side wrap', house=[[0,0],[24,0],[24,10],[0,10]],
             host=0, expected_status={'none':200,'shed':200,'gable':400}, polygon=[[4,0],[24,0],[24,6],[30,6],[30,-6],[4,-6]]),
        dict(name='bay U from bay front', house=cases()[3]['house'], host=2, expected_status={'none':200,'shed':400,'gable':400},
             polygon=cases()[3]['expected']),
    ]
