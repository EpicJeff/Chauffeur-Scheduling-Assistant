"""Service publication, SSE and backup regression checks on invented data."""
from harness import check
import asyncio
import io
import os
from pathlib import Path
import tempfile
import subprocess
import json
import unittest
import zipfile
from unittest.mock import patch
from argyle_look_helpers import LookFixture, images
from services import argyle_look as looks, storage
import main


class Updates(LookFixture, unittest.TestCase):
    def test_named_dressing_capture_and_invented_seed(self):
        from tools import demo_capture, demo_seed
        self.assertIn('argyle-dressing-phone', demo_capture.OPT_IN_SHOTS)
        self.assertIn('argyle-dressing-phone', demo_capture.SURFACE_LABELS)
        storage.add_member({'id': 'avery', 'name': 'Avery', 'role': 'parent', 'status': 'active'})
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            demo_seed.seed_argyle_look()
            self.assertTrue(looks.pictures(looks.key(looks.household()), household=True))
            self.assertFalse(looks.pictures(looks.key(looks.household())))
            outfit = looks.own(storage.get_member('avery'))
            self.assertEqual(outfit['hat']['id'], 'crown')
            self.assertEqual(outfit['scarf']['id'], 'knitted')

    def test_service_changes_and_first_household_pictures_signal_stream(self):
        async def exercise():
            response = await main.stream_events()
            stream = response.body_iterator
            self.assertTrue((await anext(stream)).startswith('data: hello:'))
            from services import agent_tools_v2
            for mutate in (lambda: looks.set_household({'hat': {'id': 'crown'}}),
                           lambda: agent_tools_v2.look(action='set', scope='household', tint='#123456', acting_member=storage.get_member('look-test')),
                           lambda: looks.save_pictures(looks.key(looks.household()), images(), household=True, member_id='look-test')):
                mutate()
                self.assertEqual(await anext(stream), 'data: look\n\n')
            await stream.aclose()
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            asyncio.run(exercise())

    def test_nav_announces_look_and_each_reconnect_without_board_update(self):
        source = (Path(__file__).resolve().parents[1] / 'templates/nav.html').read_text(encoding='utf-8')
        handler = source.split('chfEs.onmessage = ', 1)[1].split('// EventSource gives up', 1)[0].strip().rstrip(';')
        script = """
let chfBootId=null,chfTwinDebounce=null,chfUpdateDebounce=null;
const events=[];let reloads=0;
const document={dispatchEvent(e){events.push(e.type)}};
class CustomEvent{constructor(type){this.type=type}}
const window={location:{reload(){reloads++}}};
const clearTimeout=()=>{}; const setTimeout=fn=>fn();
const handler=HANDLER;
handler({data:'hello:one'});
handler({data:'hello:one'});
handler({data:'look'});
handler({data:'unknown'});
console.log(JSON.stringify({events,reloads}));
""".replace('HANDLER', handler)
        result = subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {'events': ['chf-argyle-look', 'chf-argyle-look'], 'reloads': 0})

    def test_role_rechecked_after_picture_validation(self):
        original = looks.Image.open
        def demote(*args, **kwargs):
            storage.update_member('look-test', {'role': 'child'})
            return original(*args, **kwargs)
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)), patch.object(looks.Image, 'open', side_effect=demote):
            with self.assertRaises(PermissionError):
                looks.save_pictures(looks.key(looks.for_member(None)), images(), household=True, member_id='look-test')
            self.assertFalse(list(Path(tmp).rglob('*.webp')))

    def test_backup_excludes_staging_and_reads_completed_sets_safely(self):
        async def content(response):
            return b''.join([piece async for piece in response.body_iterator])
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / 'data'
            look_root = data / 'argyle_looks'
            stage = look_root / 'household' / '.save-in-progress'
            stage.mkdir(parents=True)
            (stage / 'idle_light.webp').write_bytes(b'partial')
            old_cwd = os.getcwd()
            try:
                os.chdir(tmp)
                with patch.object(looks, 'root', lambda: look_root):
                    looks.save_pictures(looks.key({}), images())
                    looks.save_pictures(looks.key({}), images(), household=True, member_id='look-test')
                    snapshot = looks.backup_pictures
                    def cleanup_after_snapshot():
                        saved = snapshot()
                        import shutil
                        shutil.rmtree(look_root)
                        return saved
                    with patch.object(looks, 'backup_pictures', side_effect=cleanup_after_snapshot):
                        archive = zipfile.ZipFile(io.BytesIO(asyncio.run(content(main.download_db()))))
                self.assertFalse(any('.save-' in name for name in archive.namelist()))
                self.assertEqual(len([n for n in archive.namelist() if n.endswith('.webp')]), 32)
            finally:
                os.chdir(old_cwd)


if __name__ == '__main__':
    unittest.main()
