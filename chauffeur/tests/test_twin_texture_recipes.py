"""Authored PBR recipes: encoded output, periodicity and real cache publication."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

os.environ.pop('HA_BASE_URL', None)
os.environ.setdefault('CHAUFFEUR_DATA_DIR', tempfile.mkdtemp(prefix='mat43-data-'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_library, twin_materials, twin_texture_recipes as recipes


class RecipeTests(unittest.TestCase):
    def test_encoded_maps(self):
        assets = {k: v for k, v in twin_library.manifest().items() if v['source'] == 'authored'}
        self.assertEqual(set(assets), set(recipes.RECIPES))
        self.assertEqual(len(assets), 12)
        with tempfile.TemporaryDirectory(prefix='mat43-') as scratch:
            for mid, entry in assets.items():
                with self.subTest(material=mid):
                    first, second = Path(scratch) / mid, Path(scratch) / (mid + '-again')
                    start = time.perf_counter()
                    recipes.generate(mid, first)
                    elapsed = time.perf_counter() - start
                    recipes.generate(mid, second)
                    self.assertEqual(set(p.name for p in first.iterdir()), set(entry['files']))
                    sizes = {}
                    for filename in entry['files']:
                        path = first / filename
                        sizes[filename] = path.stat().st_size
                        self.assertEqual(path.read_bytes(), (second / filename).read_bytes())
                        with Image.open(path) as image:
                            self.assertEqual(image.size, (1024, 1024))
                            pixels = np.asarray(image, dtype=float)
                        for axis in (0, 1):
                            seam = np.abs(np.take(pixels, 0, axis) - np.take(pixels, -1, axis)).mean()
                            interior = np.abs(np.diff(pixels, axis=axis)).mean()
                            self.assertLessEqual(seam, interior * 1.5, (mid, filename, axis, seam, interior))
                        if '_nor_' in filename:
                            vectors = pixels / 127.5 - 1
                            lengths = np.linalg.norm(vectors, axis=2)
                            self.assertLess(np.abs(lengths - 1).mean(), .025)
                            self.assertGreater(vectors[:, :, 2].mean(), .85)
                        if '_diff_' in filename:
                            srgb = pixels / 255
                            linear = np.where(srgb <= .04045, srgb / 12.92, ((srgb + .055) / 1.055) ** 2.4)
                            luminance = (linear @ np.array([.2126, .7152, .0722])).mean()
                            chroma = np.ptp(srgb.mean(axis=(0, 1)))
                            if entry.get('tintable', True):
                                low, high = (.57, .67) if mid == 'slate_roof' else (.76, .84)
                                self.assertTrue(low <= luminance <= high, (mid, luminance))
                                self.assertLessEqual(chroma, .03)
                            else:
                                self.assertGreater(chroma, .06)
                                low, high = {'brick_red': (.18, 1), 'brick_brown': (.12, 1),
                                             'brick_buff': (.30, .40)}[mid]
                                self.assertTrue(low <= luminance <= high, (mid, luminance))
                    print('RECIPE ' + json.dumps(dict(id=mid, seconds=round(elapsed, 3), sizes=sizes,
                                                       luminance=round(float(luminance), 5), chroma=round(float(chroma), 5))))

    def test_cache_atomic_no_network_and_reuse(self):
        from services import twin_store
        mid = 'lap_siding_cedar'
        real = recipes.generate
        with tempfile.TemporaryDirectory(prefix='mat43-cache-') as scratch, \
                patch.object(twin_store, 'DATA_DIR', scratch), \
                patch.object(twin_library, '_urlopen', side_effect=AssertionError('network')):
            revision = twin_library.manifest()[mid]['recipe_revision']
            target = Path(scratch) / 'library' / f'{mid}-r{revision}'
            def observe(asset_id, stage):
                self.assertFalse(target.exists())
                self.assertNotEqual(Path(stage), target)
                real(asset_id, stage)
                self.assertFalse(target.exists())
            with patch.object(recipes, 'generate', side_effect=observe) as generate:
                self.assertEqual(Path(twin_library.ensure(mid)), target)
                stamps = {p.name: p.stat().st_mtime_ns for p in target.iterdir()}
                self.assertEqual(Path(twin_library.ensure(mid)), target)
                self.assertEqual(generate.call_count, 1)
                self.assertEqual(stamps, {p.name: p.stat().st_mtime_ns for p in target.iterdir()})
            self.assertEqual(list(target.parent.iterdir()), [target])

    def test_physical_lap_wedge_and_shadow(self):
        n = recipes.SIZE-1
        for mid in ('lap_siding_smooth', 'lap_siding_cedar', 'dutch_lap_vinyl'):
            with self.subTest(material=mid):
                height, srgb, _ = recipes._fields(mid, n)
                tile = recipes.RECIPES[mid][1]
                courses = 8 if mid == 'dutch_lap_vinyl' else 6
                inches = ((np.arange(n)/n*courses+.35)%1)*tile[1]*12/courses
                face = (inches>2) & (inches<2.6)
                shadow = (inches>.05) & (inches<.30)
                linear = recipes._linear(srgb).mean(axis=2)
                # Exclude the symmetric JPEG border, not the end joints.
                ratio = np.median(linear[shadow, 16:-16])/np.median(linear[face, 16:-16])
                self.assertTrue(.64 <= ratio <= .71, (mid, 'butt shadow', ratio))
                normals = recipes._normal(height, tile)*2-1
                tilt = np.degrees(np.arctan2(normals[face,16:-16,1], normals[face,16:-16,2]))
                self.assertTrue(-7 <= np.median(tilt) <= -5, (mid, 'face tilt', np.median(tilt)))

    def test_brick_recess_and_uniform_faces(self):
        n = recipes.SIZE-1
        x, y = np.meshgrid(np.arange(n)/n, np.arange(n)/n)
        course = np.floor(y*12+.35).astype(int)%12
        v = (y*12+.35)%1
        u = (x*6+(course%2)*.5+.23)%1
        centre = (v>.35)&(v<.65)
        left, right = centre&(u>.18)&(u<.30), centre&(u>.70)&(u<.82)
        mortar = (v<.025)&(u>.3)&(u<.7)
        face = centre&(u>.3)&(u<.7)
        for mid in ('brick_red','brick_brown','brick_buff','brick_painted'):
            height, srgb, _ = recipes._fields(mid,n)
            depth = np.median(height[face])-np.median(height[mortar])
            self.assertAlmostEqual(depth, .375/12, delta=.002, msg=mid)
            # Old flashed ends were a directional gradient across selected
            # bricks. Compare both ends over the same rows and brick cells.
            value = recipes._linear(srgb).mean(axis=2)
            delta = abs(np.mean(value[left])-np.mean(value[right]))
            self.assertLess(delta, .012, (mid, 'directional face smear', delta))

    def test_recipe_revision_bypasses_previous_cache(self):
        from services import twin_store
        mid = 'three_tab_shingle'
        with tempfile.TemporaryDirectory(prefix='mat43-upgrade-') as scratch, patch.object(twin_store, 'DATA_DIR', scratch):
            old = Path(scratch)/'library'/mid
            old.mkdir(parents=True)
            (old/'old.jpg').write_bytes(b'previous recipe')
            target = Path(twin_library.ensure(mid))
            self.assertNotEqual(target, old)
            self.assertEqual((old/'old.jpg').read_bytes(), b'previous recipe')
            self.assertEqual(set(p.name for p in target.iterdir()), set(twin_library.manifest()[mid]['files']))

    def test_failed_generation_publishes_nothing(self):
        from services import twin_store
        with tempfile.TemporaryDirectory(prefix='mat43-failure-') as scratch, \
                patch.object(twin_store, 'DATA_DIR', scratch), \
                patch.object(recipes, 'generate', side_effect=RuntimeError('recipe failure')):
            with self.assertRaises(OSError):
                twin_library.ensure('brick_red')
            self.assertEqual(list((Path(scratch) / 'library').iterdir()), [])

    def test_builtin_metadata(self):
        entry = twin_library.manifest()['lap_siding_cedar']
        record = twin_materials._builtin('lap_siding_cedar')
        self.assertEqual(record['name'], entry['name'])
        self.assertEqual(record['params']['tile_ft'], [12, 3.5])
        self.assertEqual(set(record['maps']), {'base_color', 'normal', 'roughness'})
        self.assertEqual(record['params']['tint'], '#ffffff')
        self.assertFalse(twin_materials._builtin('brick_red')['tintable'])


if __name__ == '__main__':
    unittest.main()
