"""Opt-in Cycles fixture for up, side, down, cover and contact shading."""
from base64 import b64encode
import json
from pathlib import Path
import sys
from time import perf_counter
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baked_cycles_fixture import BAKER, fixture, launch, panel


def calibrate(folder):
    import numpy as np

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BAKER))
    from bake_layers import CyclesBake, SceneExport
    from pack_layers import fill_gutter, pack_layer, rgb_png

    up = panel(0, 0, 0, .4)
    down = panel(4, 0, 0, .4, down=True)
    wall = panel(0, 8, 0, .8)[..., [1, 2, 0]]
    floor = panel(12, 0, 0, .4)
    corner = panel(8.4, -.8, 0, .4)
    thin = panel(16, 0, 0, .4)
    thin[..., 2] *= .01
    mirrored = panel(20, 0, 0, .4)
    mirrored[..., 0] = 40 - mirrored[..., 0]
    roof = panel(12, .3, 0, .8, down=True)
    glass = panel(24, .5, 0, .8)
    clear_sheet = panel(22, .3, 0, .8)
    clear_sheet[..., 0] = 22 + 4 * (clear_sheet[..., 0] - 22)
    leaves = panel(28, 2, 0, .5)
    surfaces = np.concatenate((up, down, wall, floor, thin, glass + [0, -.5, 0], leaves + [0, -2, 0]))
    path = fixture(folder, 'fill', surfaces, [(0, 4, 4), (2, 20, 4), (4, 36, 4), (6, 4, 22),
                   (8, 20, 22), (10, 36, 22), (12, 4, 40)], models=mirrored,
                   blockers=np.concatenate((roof, corner, glass, leaves, clear_sheet)))
    normals = np.zeros((26, 3, 3), '<f4')
    normals[14:16, :, 1] = 1
    normals.tofile(path / 'nor.f32')
    scene = SceneExport(path)
    scene.info['owners'] = [dict(id=None, first=14, count=6, casts=True, box=None),
                            dict(id='glass', first=20, count=2, casts=False, box=None)]
    scene.groups['blockers'] = slice(16, 22)
    scene.groups['fillBlockers'] = slice(22, 26)
    scene.mat[22:] = 2
    scene.info['materials'].append(dict(rgb=[0, 0, 0], side=2, fillMask=0, wrap=['extend', 'extend'], cutoff=.5))
    scene.info['materials'].append(dict(rgb=[.5, .5, .5], side=2))
    scene.mat[2:4] = 3
    scene.info['fillMasks'] = [dict(width=2, height=1, alpha=b64encode(zlib.compress(bytes([0, 255]))).decode())]
    scene.uv[24:] = [0, .5]
    scene.uv[22:24] = [[[0, 0], [0, 1], [1, 1]], [[0, 0], [1, 1], [1, 0]]]
    scene.uv[8:10, :, 1] = (22.3 + (scene.uv[8:10, :, 1] * 64 - 22) * .05) / 64
    bake = CyclesBake(scene)
    _, covered = bake.surface(1, 'color')
    started = perf_counter()
    distance = 2.5
    bake.scene.world.light_settings.distance = distance
    rgb, points = bake.fill()
    assert bake.scene.world.light_settings.distance == distance
    fill_gutter(rgb, covered, scene.info['charts'])
    _, _, _, packed = pack_layer(np.concatenate((rgb, points)))
    size = len(rgb_png(packed))
    print(json.dumps(dict(seconds=perf_counter() - started, bytes=size, up=rgb[0, 8, 8].tolist(),
                          down=rgb[0, 8, 24].tolist(), wall=rgb[0, 9:12, 40].tolist(),
                          roof=rgb[0, 26, 8].tolist(), thin=rgb[0, 22:24, 24].tolist(),
                          model=points.reshape(-1, 3)[:6].tolist(), glass=rgb[0, 26, 40].tolist(),
                          mask=rgb[0, 41, [5, 10]].tolist())), flush=True)
    np.testing.assert_allclose(rgb[0, 8, 8], [1, 0, 0], atol=.03)
    np.testing.assert_allclose(rgb[0, 8, 24], [0, 0, 1], atol=.03)
    np.testing.assert_allclose(rgb[0, 9, 40], [0, 1, 0], atol=.03)
    assert rgb[0, 4, 40, 1] < .85
    assert rgb[0, 9, 40, 1] > .95
    np.testing.assert_allclose(rgb[0, 26, 8, :2], [0, 0], atol=.03)
    assert .3 <= rgb[0, 26, 8, 2] < .5
    # The sum of the three fill weights is contact, independent of facing.
    assert rgb[0, 26, 40].sum() > .95
    np.testing.assert_allclose(rgb[0, 26, 40], [1, 0, 0], atol=.03)
    np.testing.assert_allclose(rgb[0, 41, [5, 10]], [[1, 0, 0], [0, 0, 1]], atol=.03)
    strip = rgb[0, 22:30, 20:28].reshape(-1, 3)
    assert (strip[:, 0] > .97).any()
    np.testing.assert_allclose(points.reshape(-1, 3)[:6], np.tile([1, 0, 0], (6, 1)), atol=.03)


if __name__ == '__main__':
    if '--' in sys.argv:
        calibrate(Path(sys.argv[sys.argv.index('--') + 1]))
    else:
        launch(__file__)
