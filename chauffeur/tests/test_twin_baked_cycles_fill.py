"""Opt-in Cycles fixture for up, side, down, cover and contact shading."""
from base64 import b64encode
from hashlib import sha256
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
    from bake_layers import CyclesBake, SceneExport, fill_weights
    from pack_layers import fill_gutter, pack_layer, rgb_png

    open_sky = np.array([0, .5, .5, 1, 0, 0, 0])
    normal_up = np.array([2**-.5, 2**-.5, .5, 2**-.5, 1, 0, -1])
    facing = np.column_stack((open_sky, (1 + normal_up) / 2, np.ones(len(normal_up))))
    env = np.empty_like(facing)
    visibility = np.tile([.5, 0, 0], (len(facing), 1))
    fill_weights(facing, env, visibility, np.ones(len(facing), bool))
    strength = 1 - .4 * (1 - .5**2)
    open_lobes = np.array([[.5, .5, 0], [.5, .5, 0], [.25, .75, 0], [.5, .5, 0],
                           [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    # High's weather_surface.js mixes the open hemisphere colour toward
    # ground by cov and applies a separate 70% attenuation to environment.
    cov = ((1 - open_sky) * np.clip(2 * normal_up - .4, 0, 1))[:, None]
    np.testing.assert_allclose(facing, strength * ((1 - cov) * open_lobes + cov * [0, 0, 1]))
    np.testing.assert_allclose(env, strength * (1 - .7 * cov) * open_lobes)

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
    for face in (1, 3, 5, 7, 15):
        scene.info['materials'].append({**scene.info['materials'][scene.mat[face]], 'envShare': .3})
        scene.mat[face] = len(scene.info['materials']) - 1
    scene.info['fillMasks'] = [dict(width=2, height=1, alpha=b64encode(zlib.compress(bytes([0, 255]))).decode())]
    scene.uv[24:] = [0, .5]
    scene.uv[22:24] = [[[0, 0], [0, 1], [1, 1]], [[0, 0], [1, 1], [1, 0]]]
    scene.uv[8:10, :, 1] = (22.3 + (scene.uv[8:10, :, 1] * 64 - 22) * .05) / 64
    bake = CyclesBake(scene)
    _, covered = bake.surface(1, 'color')
    started = perf_counter()
    distance = 2.5
    bake.scene.world.light_settings.distance = distance
    (rgb, points), (env, env_points) = bake.fill()
    assert bake.scene.world.light_settings.distance == distance
    fill_gutter(rgb, covered, scene.info['charts'])
    _, _, _, packed = pack_layer(np.concatenate((rgb, points)))
    png = rgb_png(packed)
    env_started = perf_counter()
    fill_gutter(env, covered, scene.info['charts'])
    scale, tiles, columns, env_packed = pack_layer(np.concatenate((env, env_points)))
    env_bytes = len(rgb_png(env_packed))
    env_row = dict(id='fill-env', kind='fill-env', scale=scale, tiles=tiles, columns=columns, bytes=env_bytes)
    print(json.dumps(dict(seconds=perf_counter() - started, bytes=len(png), envBytes=env_bytes,
                          envManifestBytes=len(json.dumps(env_row)) + 2, envPackSeconds=perf_counter() - env_started,
                          sha256=sha256(png).hexdigest(), up=rgb[0, 8, 8].tolist(),
                          down=rgb[0, 8, 24].tolist(), wall=rgb[0, 9:12, 40].tolist(),
                          roof=rgb[0, 26, 8].tolist(), thin=rgb[0, 22:24, 24].tolist(),
                          model=points.reshape(-1, 3)[:6].tolist(), glass=rgb[0, 26, 40].tolist(),
                          mask=rgb[0, 41, [5, 10]].tolist())), flush=True)
    np.testing.assert_allclose(rgb[0, 8, 8], [1, 0, 0], atol=.03)
    np.testing.assert_allclose(rgb[0, 8, 24], [0, 0, 1], atol=.03)
    np.testing.assert_allclose(rgb[0, 9, 40], [0, 1, 0], atol=.03)
    assert rgb[0, 4, 40, 1] < .92
    assert rgb[0, 9, 40, 1] > .95
    np.testing.assert_allclose(rgb[0, 26, 8, :2], [0, 0], atol=.03)
    assert .6 <= rgb[0, 26, 8, 2] < .75
    # The sum of the three fill weights is contact, independent of facing.
    assert rgb[0, 26, 40].sum() > .95
    np.testing.assert_allclose(rgb[0, 26, 40], [1, 0, 0], atol=.03)
    np.testing.assert_allclose(rgb[0, 41, [5, 10]], [[1, 0, 0], [0, 0, 1]], atol=.03)
    strip = rgb[0, 22:30, 20:28].reshape(-1, 3)
    assert (strip[:, 0] > .97).any()
    np.testing.assert_allclose(points.reshape(-1, 3)[:6], np.tile([1, 0, 0], (6, 1)), atol=.03)
    # The hemisphere weights sum to contact. The open/covered facing values
    # are pinned independently above, as are the wall and ceiling directions.
    for x, y, hemi_weights, env_weights in (
        (4, 4, [1, 0, 0], [1, 0, 0]),
        (20, 4, [0, 0, 1], [0, 0, 1]),
        (36, 4, [0, 1, 0], [0, 1, 0]),
        (4, 22, [0, 0, 1], [.3, 0, 0]),
    ):
        for dx, dy, share in ((2, 5, 1), (5, 2, .3)):
            hemi = rgb[0, y + dy, x + dx]
            contact = hemi.sum()
            np.testing.assert_allclose(hemi, contact * np.array(hemi_weights), atol=.03)
            np.testing.assert_allclose(env[0, y + dy, x + dx], contact * share * np.array(env_weights), atol=.03)
    np.testing.assert_allclose(env_points.reshape(-1, 3)[:6], [[1, 0, 0]] * 6, atol=.03)

    # Open ground beside a wall is open in every texel. The facing pass has one
    # sample and receivers glow in it: when they counted as lamps, that sample
    # could pick the wall instead of the sun and call the texel covered.
    wall = panel(0, 5, 0, 5)[..., [1, 2, 0]] + [-6, 0, 0]
    yard = SceneExport(fixture(folder, 'yard', np.concatenate((panel(0, 0, 0, 4), wall)),
                               [(0, 4, 4, 40), (2, 4, 50, 8)]))
    bake = CyclesBake(yard)
    bake.surface(1, 'color')
    (rgb, _), _ = bake.fill()
    ground = rgb[0, 6:42, 6:42]
    covered = float((ground[..., 2] > .1).mean())
    print('open ground called covered', covered, flush=True)
    assert covered == 0


if __name__ == '__main__':
    if '--' in sys.argv:
        calibrate(Path(sys.argv[sys.argv.index('--') + 1]))
    else:
        launch(__file__)
