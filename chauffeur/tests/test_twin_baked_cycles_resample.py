"""Compare adaptive point sampling against the two-pass bake on a bounce-lit door."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baked_cycles_fixture import BAKER, fixture, launch, panel


def calibrate(folder):
    import numpy as np

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BAKER))
    from bake_layers import CyclesBake, SceneExport

    coords = np.array([[2.5, height * .3048, side * .3048]
                       for height in range(8) for side in range(4)])
    cell = np.arange(len(coords)).reshape(8, 4)[:-1, :-1].ravel()
    tris = np.concatenate([np.column_stack([cell, cell+1, cell+5]),
                           np.column_stack([cell, cell+5, cell+4])])
    reflector = panel(0, 0, 0, .75)[..., [1, 2, 0]] + [0, 1.05, .45]
    path = fixture(folder, 'noisy bounce door', [], [], models=coords[tris], blockers=reflector)
    point_ids = np.full((len(tris) + len(reflector), 3), -1, dtype='<i4')
    point_ids[:len(tris)] = tris
    point_ids.tofile(path / 'point.i32')
    bake = CyclesBake(SceneExport(path))
    bake.light('sun', [1, 0, 0])
    cycles = bake.scene.cycles
    interior = np.arange(len(coords)).reshape(8, 4)[1:-1, 1:-1].ravel()

    def values(pixels):
        return pixels[interior].mean(axis=1)

    cycles.seed = 73
    reference = values(bake._point_pass(16384, True))
    assert (reference > 0).all()
    before, after = [], []
    for seed in (0, 13, 29, 61, 103, 157, 211, 281):
        cycles.seed = seed
        with patch.object(bake, '_resample_points', return_value=0):
            before.append(values(bake.points(indirect=True)) / reference - 1)
        after.append(values(bake.points(indirect=True)) / reference - 1)
        assert cycles.seed == seed
        assert bake.last_readback['resampledPoints'] > 0, bake.last_readback

    old_bias, new_bias = np.mean(before), np.mean(after)
    old_noise, new_noise = np.std(before), np.std(after)
    print(json.dumps(dict(check='bounce door resampling', oldNoise=float(old_noise), newNoise=float(new_noise),
                          oldBias=float(old_bias), newBias=float(new_bias), **bake.last_readback)), flush=True)
    assert new_noise <= .5 * old_noise, (old_noise, new_noise)
    # Allow one percentage point for finite seed and reference sampling.
    assert abs(new_bias) <= abs(old_bias) + .01, (old_bias, new_bias)
    assert abs(new_bias) <= .02, new_bias


if __name__ == '__main__':
    if '--' in sys.argv:
        calibrate(Path(sys.argv[-1]))
    else:
        launch(__file__)
