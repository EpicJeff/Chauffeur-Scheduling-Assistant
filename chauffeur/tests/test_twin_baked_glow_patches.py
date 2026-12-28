"""Check glow geometry on invented walls and fixtures in Blender."""
import math
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baked_cycles_fixture import BAKER, fixture, launch, panel, source


def check(folder):
    import numpy as np

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BAKER))
    from bake_layers import SceneExport, lamp_sources
    from glow_patches import GlowGeometry, lamp_glow as fit_glow, solid_tree

    def lamp_glow(data, lamp, geometry):
        return fit_glow(data, lamp, geometry, sources=lamp_sources(lamp))

    def wall(x, z=0, radius=.8):
        return panel(0, 0, z, radius)[..., [1, 0, 2]] + [x, 0, 0]

    def lamp(name, origin, **fields):
        return dict(id=name, samples=[source(origin, 4, range=3, **fields)])

    uplight = lamp('uplight', [0, 0, 0], axis=[1, .1, 0], outer=-.1, inner=.25)
    far = lamp('far', [-5, 0, 0])
    started = perf_counter()
    data = SceneExport(fixture(folder, 'wall', wall(.22), [], lamps=[uplight, far]))
    burial_mask = data.areas > 1e-12
    burial_tree = solid_tree(data.pos[burial_mask])
    geometry = GlowGeometry(data, burial_tree=burial_tree, burial_mask=burial_mask)
    assert geometry.tree is burial_tree
    assert GlowGeometry(data, burial_tree=burial_tree, burial_mask=~burial_mask).tree is not burial_tree
    glow = lamp_glow(data, uplight, geometry)
    assert glow == lamp_glow(data, uplight, geometry)
    assert lamp_glow(data, far, geometry) == dict(patches=[], bulbs=[dict(position=[-5, 0, 0], walls=[])])
    data.info['lamps'].remove(far)
    assert glow == lamp_glow(data, uplight, GlowGeometry(data))
    assert glow['bulbs'] == []
    patch, = glow['patches']
    assert np.linalg.norm(np.asarray(patch['position']) - [.22, 0, 0]) < .05, patch
    assert np.allclose(patch['normal'], [-1, 0, 0]), patch
    distance = np.linalg.norm(patch['position'])
    exact = 4 * .5 * (.22 / distance) / (math.pi * distance**2) * (1 - (distance / 3)**4)**2
    assert np.allclose(patch['e'], exact, rtol=.25), (patch, exact)

    split = np.concatenate([wall(.22, -.28, .15), wall(.22, .28, .15)])
    data = SceneExport(fixture(folder, 'gap', split, []))
    patches = lamp_glow(data, uplight, GlowGeometry(data))['patches']
    assert {np.sign(p['position'][2]) for p in patches} == {-1, 1}, patches
    assert all(abs(p['position'][2]) >= .13 for p in patches)

    bulb = lamp('bulb', [0, 0, 0], fixture='shade')
    bulb['samples'][0]['weight'] = .5
    bulb['samples'].append(bulb['samples'][0].copy())
    room = np.concatenate([wall(.2, radius=2), wall(.3, radius=2)[..., [2, 1, 0]]])
    shade = wall(.08, radius=.1)
    surround = panel(0, .09, 0, .2)
    owners = [dict(id='fixture:shade', first=4, count=2, casts=True, box=None),
              dict(id='surround', first=6, count=2, casts=True, box=[-.2, -.1, -.2, .2, .1, .2])]
    path = fixture(folder, 'corner', room, [], models=np.concatenate([shade, surround]), owners=owners)
    data = SceneExport(path)
    glow = lamp_glow(data, bulb, GlowGeometry(data))
    row, = glow['bulbs']
    exported = dict(bulb, samples=[dict(sample, axis=[0, 0, 0], normal=[0, 0, 0]) for sample in bulb['samples']])
    assert lamp_glow(data, exported, GlowGeometry(data))['bulbs'] == glow['bulbs'], 'the export writes zeros for no direction'
    assert row['position'] == [0, 0, 0]
    assert np.allclose(row['walls'], [[.2, 0, 0], [0, 0, .3]]), row
    assert glow['patches'] and all(p['position'][0] == .2 or p['position'][2] == .3 for p in glow['patches'])

    data = SceneExport(fixture(folder, 'distant', wall(1), []))
    assert lamp_glow(data, bulb, GlowGeometry(data))['bulbs'][0]['walls'] == []
    data = SceneExport(fixture(folder, 'single', wall(.2, radius=2), []))
    assert lamp_glow(data, bulb, GlowGeometry(data))['bulbs'][0]['walls'] == [[.2, 0, 0]]
    print(f'Glow geometry checks took {perf_counter() - started:.3f} s.')


if __name__ == '__main__':
    if '--' in sys.argv:
        check(Path(sys.argv[-1]))
    else:
        launch(__file__)
