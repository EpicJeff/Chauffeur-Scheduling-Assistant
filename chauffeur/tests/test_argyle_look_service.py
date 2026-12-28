import unittest, copy, base64, io, os, time
from unittest.mock import patch
from harness import check
from services import argyle_look as looks, storage
from PIL import Image
from argyle_look_helpers import LookFixture

class LookTests(LookFixture, unittest.TestCase):

    def test_cleanup_and_root_wipe_cover_both_namespaces(self):
        import tempfile
        from pathlib import Path
        import shutil
        looks.set_household({'hat': {'id': 'crown'}})
        active = looks.key(looks.household())
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp) / 'argyle_looks'):
            for base in (looks.root(), looks.root() / 'household'):
                for name in (active, '0' * 16, '.save-abandoned'):
                    folder = base / name
                    folder.mkdir(parents=True)
                    os.utime(folder, (0, 0))
            looks.cleanup()
            for base in (looks.root(), looks.root() / 'household'):
                self.assertTrue((base / active).exists())
                self.assertFalse((base / ('0' * 16)).exists())
                self.assertFalse((base / '.save-abandoned').exists())
            shutil.rmtree(looks.root())
            self.assertFalse(looks.pictures(active))
            self.assertFalse(looks.pictures(active, household=True))

    def test_clean(self):
        for v in (None, [], 3, 'bad'):
            self.assertIsNone(looks.clean(v))
        for v in ([], {}, 3, None):
            self.assertEqual(looks.clean({k: v for k in looks.DEFAULT}), looks.DEFAULT)
        self.assertEqual(looks.clean({'tint': '#ABCDEF'})['tint'], '#abcdef')
        self.assertEqual(looks.clean({'hat': {'id': 'beanie', 'color': []}})['hat']['color'], looks.choices('hat')['beanie']['color'])

    def test_inheritance_and_key(self):
        self.assertIsNone(looks.household())
        looks.set_household(looks.DEFAULT)
        self.assertIsNotNone(looks.household())
        looks.set_own('look-test', {'tint': '#123456'})
        self.assertEqual(looks.for_member(storage.get_member('look-test'))['tint'], '#123456')
        looks.set_own('look-test', None)
        self.assertEqual(looks.for_member(storage.get_member('look-test')), looks.DEFAULT)
        self.assertEqual(looks.key(looks.DEFAULT), looks.key(dict(reversed(list(looks.DEFAULT.items())))))
        with self.assertRaises(ValueError):
            looks.set_own('missing', {})

    @staticmethod

    def images(size=None, opaque=False, fmt='PNG'):
        from argyle_look_helpers import images
        return dict(images(size, opaque, fmt))

    def test_wrong_size_refused(self):
        with self.assertRaises(ValueError):
            looks.save_pictures(looks.key({}), self.images(size=64))

    def test_opaque_picture_refused(self):
        with self.assertRaises(ValueError):
            looks.save_pictures(looks.key({}), self.images(opaque=True))

    def test_fifteen_pictures_refused(self):
        with self.assertRaises(ValueError):
            looks.save_pictures(looks.key({}), dict(list(self.images().items())[:15]))

    def test_oversized_picture_refused(self):
        with self.assertRaises(ValueError):
            looks.save_pictures(looks.key({}), {n: 'x' * 410000 for n in looks.NAMES})

    def test_gif_refused(self):
        with self.assertRaises(ValueError):
            looks.save_pictures(looks.key({}), self.images(fmt='GIF'))

    def test_second_save_changes_nothing(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            key = looks.key({})
            looks.save_pictures(key, self.images())
            before = {n: looks.picture_path(key, n).read_bytes() for n in looks.NAMES}
            looks.save_pictures(key, {})
            self.assertEqual(before, {n: looks.picture_path(key, n).read_bytes() for n in looks.NAMES})

    def test_invalid_key_and_picture_name_refused(self):
        for key, name in (('../x', 'idle_light'), ('x' * 16, 'idle_light'), (looks.key({}), '../x'), (looks.key({}), 'idle_light/..')):
            with self.subTest(key=key, name=name), self.assertRaises(ValueError):
                looks.picture_path(key, name)

    def test_setters_refuse_malformed_without_changing_storage(self):
        looks.set_own('look-test', {})
        looks.set_household({})
        for bad in ([], 'x', 5):
            with self.assertRaises(ValueError):
                looks.set_own('look-test', bad)
            with self.assertRaises(ValueError):
                looks.set_household(bad)
            self.assertEqual(looks.own(storage.get_member('look-test')), looks.DEFAULT)
            self.assertEqual(looks.household(), looks.DEFAULT)

    def test_description_names_iris(self):
        self.assertIn('green', looks.description(looks.clean({'iris': '#2f9e6b'})))

    def test_incomplete_folder_heals(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            key = looks.key({})
            folder = Path(tmp) / key
            folder.mkdir()
            (folder / 'idle_light.webp').write_bytes(b'incomplete')
            looks.save_pictures(key, self.images())
            self.assertTrue(looks.pictures(key))

    def test_old_save_folder_removed(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            old = Path(tmp) / '.save-abandoned'
            old.mkdir()
            os.utime(old, (0, 0))
            recent = Path(tmp) / '.save-recent'
            recent.mkdir()
            looks.cleanup()
            self.assertFalse(old.exists())
            self.assertTrue(recent.exists())

    def test_concurrent_saves_leave_complete_set(self):
        import tempfile
        from pathlib import Path
        from concurrent.futures import ThreadPoolExecutor
        values = self.images()
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            key = looks.key({})
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(list(pool.map(lambda _: looks.save_pictures(key, values), range(2))), [True, True])
            self.assertEqual(set(p.name for p in (Path(tmp) / key).iterdir()), {n + '.webp' for n in looks.NAMES})

    def test_picture_format_must_match_data_name(self):
        values = {n: v.replace('image/png', 'image/webp') for n, v in self.images().items()}
        with self.assertRaises(ValueError):
            looks.save_pictures(looks.key({}), values)

    def test_extra_picture_refused(self):
        values = self.images()
        values['extra'] = next(iter(values.values()))
        with self.assertRaises(ValueError):
            looks.save_pictures(looks.key({}), values)

    def test_junk_for_every_saved_key(self):
        for field in looks.DEFAULT:
            for junk in ([], 3, {}, 'unknown', None):
                with self.subTest(field=field, junk=junk):
                    self.assertEqual(looks.clean({field: junk}), looks.DEFAULT)

    def test_cleanup_keeps_referenced_looks(self):
        import tempfile
        from pathlib import Path
        looks.set_household({'tint': '#123456'})
        looks.set_own('look-test', {'tint': '#234567'})
        storage.add_member({'id': 'archived', 'role': 'child', 'status': 'archived', 'argyle_look': {'tint': '#345678'}})
        keys = [looks.key(looks.household())] + [looks.key(looks.own(m)) for m in storage.members_table.all()]
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            for key in keys + ['0' * 16]:
                folder = Path(tmp) / key
                folder.mkdir()
                os.utime(folder, (0, 0))
            looks.cleanup()
            for key in keys:
                self.assertTrue((Path(tmp) / key).exists())
            self.assertFalse((Path(tmp) / ('0' * 16)).exists())


if __name__ == '__main__':
    unittest.main()
