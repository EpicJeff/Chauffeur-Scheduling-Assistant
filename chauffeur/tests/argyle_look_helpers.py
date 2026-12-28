from unittest.mock import patch
from services import storage


class LookFixture:

    def setUp(self):
        self.settings = {}
        self.patches = [patch.object(storage, 'get_settings', lambda: self.settings), patch.object(storage, 'patch_settings', lambda d: self.settings.update(d))]
        for p in self.patches: p.start()
        storage.members_table.truncate()
        storage.add_member({'id': 'look-test', 'role': 'parent', 'status': 'active'})

    def tearDown(self):
        for p in self.patches: p.stop()
        storage.members_table.truncate()


from functools import lru_cache
import base64
import io
from PIL import Image
from services import argyle_look as looks


@lru_cache(maxsize=None)
def images(size=None, opaque=False, fmt='PNG'):
    result = {}
    for name in looks.NAMES:
        side = size or (128 if name.startswith('small') else 256)
        buffer = io.BytesIO()
        Image.new('RGBA', (side, side), (20, 30, 40, 255 if opaque else 0)).save(buffer, fmt)
        result[name] = 'data:image/' + fmt.lower() + ';base64,' + base64.b64encode(buffer.getvalue()).decode()
    return result
