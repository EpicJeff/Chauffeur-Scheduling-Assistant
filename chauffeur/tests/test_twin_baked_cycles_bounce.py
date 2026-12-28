"""Opt-in Cycles test: lamps keep half of their bounced light, within a limit; sun and sky keep all of it."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from baked_cycles_fixture import BAKER, fixture, launch, panel, source


def calibrate(folder):
    import numpy as np

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BAKER))
    from bake_layers import CyclesBake, LAMP_BOUNCE, LAMP_BOUNCE_LIMIT, SceneExport

    assert LAMP_BOUNCE == .5
    # A closed room of .8 grey, where higher bounce orders carry much of the light.
    floor, ceiling = panel(0, -1, 0, 1), panel(0, 1, 0, 1, down=True)
    pair = np.concatenate([floor, ceiling])
    walls = np.concatenate([ceiling, pair[..., [1, 2, 0]], pair[..., [2, 0, 1]]])
    shelf = panel(.4, -.9, .4, .02)
    lamp = dict(id='lamp', samples=[source([0, .5, 0], 7)])
    count = len(floor) + len(shelf) + len(walls)
    room = CyclesBake(SceneExport(fixture(folder, 'room', floor, [(0, 4, 4, 16)], models=shelf, blockers=walls,
                                          lamps=[lamp], colors=[1] * count)))

    def measure(share=None):
        room.light('lamp', lamp)
        if share is not None:
            room.bounce.default_value = share
        rgb, mask = room.surface(256)
        bounced, _ = room.surface(256, indirect=True)
        denoised, _ = room.surface(64, 'combined')
        return [float(value) for value in (rgb[mask].mean(), bounced[mask].mean(), denoised[mask].mean(),
                                           room.points()[:6].mean())]

    colour, mask = room.surface(1, 'color')
    np.testing.assert_allclose(colour[mask], .8, rtol=.01)
    none, half, full = measure(0), measure(), measure(1)
    print(json.dumps(dict(check='lamp bounce', none=none, half=half, full=full)), flush=True)
    assert none[1] < 1e-6 and full[1] > none[0], 'the room must be lit mostly by bounced light'
    np.testing.assert_allclose(half, np.mean([none, full], axis=0), rtol=.02)
    colour, _ = room.surface(1, 'color')
    np.testing.assert_allclose(colour[mask], .8, rtol=.01)

    # A lamp 4 cm under the ceiling: the limit takes the blotches off the floor
    # and costs about .3 of the bounced light there.
    hot = dict(id='hot', samples=[source([0, .96, 0], 7)])

    def grain(limit=None):
        room.light('lamp', hot)
        if limit is not None:
            room.scene.cycles.sample_clamp_indirect = limit
        rgb, mask = room.surface(64, indirect=True)
        values = rgb[mask].mean(axis=-1)
        return float(values.std() / values.mean()), float(values.mean())

    (limited, dim), (free, bright) = grain(), grain(0)
    print(json.dumps(dict(check='hot spot', limited=limited, free=free, kept=dim / bright)), flush=True)
    assert limited < .5 * free, 'the bounce limit must remove most of the grain'
    assert dim > .6 * bright, 'the bounce limit must keep most of the light'

    # An open floor beside a wall: the sky and the sun after a lamp keep their whole bounce.
    court = CyclesBake(SceneExport(fixture(folder, 'court', floor, [(0, 4, 4, 16)],
                                           blockers=panel(0, -1, 0, 1)[..., [1, 2, 0]], colors=[1] * 4)))
    for kind, value in (('sky', None), ('sun', [.6, .8, 0])):
        court.light(kind, value)
        first, mask = court.surface(256, indirect=True)
        court.light('lamp', lamp)
        assert court.scene.cycles.sample_clamp_indirect == LAMP_BOUNCE_LIMIT
        court.surface(16)
        court.light(kind, value)
        assert court.bounce.default_value == 1 and court.scene.cycles.sample_clamp_indirect == 0
        again, _ = court.surface(256, indirect=True)
        court.bounce.default_value = .5
        less, _ = court.surface(256, indirect=True)
        first, again, less = (float(rgb[mask].mean()) for rgb in (first, again, less))
        print(json.dumps(dict(check=f'{kind} bounce', first=first, again=again, halved=less)), flush=True)
        assert first > .01
        np.testing.assert_allclose([again, 2 * less], first, rtol=.02)


if __name__ == '__main__':
    if '--' in sys.argv:
        calibrate(Path(sys.argv[sys.argv.index('--') + 1]))
    else:
        launch(__file__)
