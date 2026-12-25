"""Cycles fixtures for comparing vertex interpolation with dense face light."""
import json
from unittest.mock import patch

from baked_cycles_fixture import fixture, source


def face(x, y, z):
    import numpy as np

    xx, zz = np.meshgrid(x, z)
    vertices = np.stack([xx, np.full(xx.shape, y), zz], axis=-1).reshape(-1, 3)
    cells = np.arange(len(vertices)).reshape(xx.shape)[:-1, :-1].ravel()
    a, b, c, d = cells, cells + 1, cells + 1 + len(x), cells + len(x)
    return vertices, np.concatenate([np.stack([a, d, c], axis=1), np.stack([a, c, b], axis=1)])


def box(low, high):
    import numpy as np

    sides = []
    for axis in range(3):
        x, y, z = np.roll(np.arange(3), axis - 1)
        for bounds, order in ((low, slice(None, None, -1)), (high, slice(None))):
            verts, tris = face([low[x], high[x]], bounds[y], [low[z], high[z]])
            sides.append(verts[tris[:, order]][..., np.argsort([x, y, z])])
    return np.concatenate(sides)


def evaluate(folder, name, x, z, lamp, blockers, distances, *, frame=None, gap=False):
    import numpy as np
    from bake_layers import CyclesBake, SceneExport, z_up
    from point_light import planar_point_edges

    vertices, tris = face(x, 0., z)
    door = frame is not None
    owners = []
    if door:
        first = len(tris) + len(blockers)
        owners = [dict(id='slab', first=0, count=first, casts=True, box=None),
                  dict(id='frame', first=first, count=len(frame), casts=True, box=None)]
        blockers = np.concatenate([blockers, frame])
    path = fixture(folder, name, [], [], models=vertices[tris], blockers=blockers, owners=owners)
    point = np.full((len(tris) + len(blockers), 3), -1, dtype='<i4')
    point[:len(tris)] = tris
    point.tofile(path / 'point.i32')
    scene = SceneExport(path)
    bake = CyclesBake(scene)
    kind = 'sky' if lamp is None else 'lamp'
    lamp = None if lamp is None else dict(id=name, samples=[lamp])
    bake.light(kind, lamp)
    if gap:
        moved = bake.planar_edges[-1][:len(vertices)]
        baseline = scene.point_geometry(0)[2]
        assert (np.linalg.norm((moved - baseline)[len(x):-len(x):len(x)], axis=1) > .04).all()

    # A UV-mapped copy of the whole face, invisible to transport rays, gives
    # one independent 4,096-sample reading per texel at its centre.
    width, height = (192, 128) if door else (112, 96)
    grid, indices = face(x[[0, -1]], .001, z[[0, -1]])
    images = bake._images('Dense reference', 256, 1)
    uv = (grid[:, [0, 2]] - [x[0], z[0]]) / [np.ptp(x), np.ptp(z)]
    target = bake._mesh('Dense reference', z_up(grid[indices]), None,
                        (uv[indices] * [width, height] + 1) / 256,
                        np.full(2, -1), np.zeros(2, int), images)
    for ray in ('camera', 'diffuse', 'glossy', 'transmission', 'volume_scatter', 'shadow'):
        setattr(target, f'visible_{ray}', False)
    rgb, covered = bake._bake(target, images, 256, 4096, 'raw')
    region = np.s_[0, 1:height+1, 1:width+1]
    assert covered[region].all()
    reference = rgb[region].mean(axis=-1)
    bake.scene.collection.objects.unlink(target)

    xx, zz = np.meshgrid(x[0] + (np.arange(width) + .5) * np.ptp(x) / width,
                         z[0] + (np.arange(height) + .5) * np.ptp(z) / height)
    col, row = np.searchsorted(x, xx) - 1, np.searchsorted(z, zz) - 1
    u = (xx - x[col]) / (x[col+1] - x[col])
    v = (zz - z[row]) / (z[row+1] - z[row])
    lower = row * len(x) + col
    edge = xx - x[0] < .02

    def measure(rgb):
        values = rgb[:len(vertices)].mean(axis=1)
        # Both sides of the same index diagonal used by the receiver mesh.
        interpolated = ((1 - np.maximum(u, v)) * values[lower]
                        + np.minimum(u, v) * values[lower + len(x) + 1]
                        + np.maximum(u - v, 0) * values[lower + 1]
                        + np.maximum(v - u, 0) * values[lower + len(x)])
        error = np.abs(interpolated - reference) / reference.mean()
        result = dict(rms=float(np.sqrt(np.mean(error**2))), worst=float(error.max()),
                      touchingEdgePeak=float(error[edge].max()))
        if door:
            # The physical jamb shadow occupies the first few centimetres.
            # Measure its spill across the rest of the first column of triangles.
            band = (xx >= .04) & (xx < x[1])
            result['spillRms'] = float(np.sqrt(np.mean(error[band]**2)))
            result['spillWorst'] = float(error[band].max())
            result['leftEdge'] = values[::len(x)].tolist()
            result['worstEdgeDistance'] = float(xx.flat[error.argmax()] - x[0])
        return result

    actual = measure(bake.points())
    rows = {}
    geometry = scene.point_geometry

    def legacy_edges(triangles, faces, coords, normals, buried):
        mesh = np.zeros_like(coords)
        present = triangles >= 0
        mesh[triangles[present]] = faces[present]
        return planar_point_edges(triangles, faces, mesh, normals, buried)

    for distance in distances:
        with patch.object(scene, 'point_geometry', lambda: geometry(distance)):
            if distance is None:
                with patch('bake_layers.planar_point_edges', side_effect=legacy_edges):
                    sample = CyclesBake(scene)
            else:
                sample = CyclesBake(scene)
        sample.light(kind, lamp)
        rows[str(distance)] = measure(sample.points())
        if door and distance is None:
            jamb = next(obj for obj, owner, _, _ in sample.casters if owner == 'frame')
            sample.scene.collection.objects.unlink(jamb)
            clear = measure(sample.points())['leftEdge']
            assert min(clear[1:-1]) > .3, clear
            rows['withoutFrame'] = {'leftEdge': clear}
    print(json.dumps(dict(check=name, referenceMean=float(reference.mean()),
                          referenceMin=float(reference.min()), actual=actual, sweep=rows)), flush=True)
    return actual, rows


def check_point_insets(folder):
    import numpy as np

    x = np.linspace(0, .87, 4)
    z = np.linspace(0, 2.1, 8)
    body = box((0, -.04, 0), (.87, 0, 2.1))
    # The mesh under test already supplies the front of the slab.
    body = body[~(body[..., 1] == 0).all(axis=1)]
    frame = np.concatenate([box((-.07, -.08, -.07), (-.004, .047, 2.17)),
                            box((.874, -.08, -.07), (.94, .047, 2.17)),
                            box((-.004, -.08, 2.104), (.874, .047, 2.17))])
    door, sweep = evaluate(folder, 'door frame', x, z, source([-.85, 1.35, 1.1], 7),
                           body, [None, .01, .02, .03, .05], frame=frame)
    legacy = sweep['None']
    assert legacy['spillRms'] > .5 and max(legacy['leftEdge']) < .05
    assert door['rms'] <= .65 * legacy['rms']
    # Limit the artificial shadow across the first row of triangles. The
    # narrow physical shadow is still included in the full-face comparison.
    assert door['spillRms'] <= .06 and door['spillWorst'] <= .16

    closed_frame = np.concatenate([box((-.07, -.08, -.07), (0, .047, 2.17)),
                                   box((.87, -.08, -.07), (.94, .047, 2.17)),
                                   box((0, -.08, 2.1), (.87, .047, 2.17))])
    zero_gap, before = evaluate(folder, 'door touching jamb', x, z, source([-.85, 1.35, 1.1], 7),
                                body, [None], frame=closed_frame)
    assert zero_gap['rms'] <= .65 * before['None']['rms'], (zero_gap, before)

    def area(origin, half_width, half_depth):
        return source(origin, 7, piece=dict(u=[half_width, 0, 0], v=[0, 0, half_depth]), normal=[0, -1, 0])

    nearby_wall = box((-.12, -.35, -.4), (-.002, .05, 2.5))
    cabinet_gap, _ = evaluate(folder, 'cabinet side with 2 mm gap', x, z, None,
                              nearby_wall, [], gap=True)
    assert cabinet_gap['rms'] <= .05, cabinet_gap
    wall = box((-.12, -.35, -.4), (0, .38, 2.5))
    cabinet, before = evaluate(folder, 'cabinet side at wall', np.linspace(0, .87, 11), np.linspace(0, 2.1, 15),
                               area([-.15, 1.3, 1.06], .45, .35), wall, [None])
    # A fine cabinet grid confines the error to the contact. Limit whole-face
    # RMS to 3% of mean reference light, as for filtered point lighting.
    assert cabinet['rms'] <= .03, (cabinet, before)
