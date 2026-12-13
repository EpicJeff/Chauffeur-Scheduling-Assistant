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
                                low, high = (.40, .55) if mid == 'slate_roof' else (.55, .75)
                                self.assertTrue(low <= luminance <= high, (mid, luminance))
                                self.assertLessEqual(chroma, .03)
                            else:
                                self.assertGreater(chroma, .06)
                    print('RECIPE ' + json.dumps(dict(id=mid, seconds=round(elapsed, 3), sizes=sizes,
                                                       luminance=round(float(luminance), 5), chroma=round(float(chroma), 5))))

    def test_cache_atomic_no_network_and_reuse(self):
        from services import twin_store
        mid = 'lap_siding_cedar'
        real = recipes.generate
        with tempfile.TemporaryDirectory(prefix='mat43-cache-') as scratch, \
                patch.object(twin_store, 'DATA_DIR', scratch), \
                patch.object(twin_library, '_urlopen', side_effect=AssertionError('network')):
            target = Path(scratch) / 'library' / mid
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
