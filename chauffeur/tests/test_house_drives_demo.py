"""Invented drive demo data and the opt-in details capture path."""
from harness import check
from pathlib import Path
from contextlib import nullcontext
from unittest.mock import Mock, patch
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]

class Demo(unittest.TestCase):
    def test_seed_and_capture(self):
        code='''
from types import SimpleNamespace
from tools.demo_capture import isolated_data
with isolated_data():
    from tools.demo_seed import seed_house_habits
    from services import storage
    fake=SimpleNamespace(states={},devices=[])
    seed_house_habits(fake)
    c=storage.get_house_check('demo-drive-quill')
    assert c['source']!='habit' and c['title']=='Quill car is not plugged in'
    assert dict(type='between',start='21:00',end='04:00') in c['conditions']
    assert dict(type='first_drive_before',time='07:30') in c['conditions']
    assert c['replay']['true_days']==10 and c['replay']['drives_assumed']
    assert 'binary_sensor.demo_quill_plugged' in fake.states
'''
        result=subprocess.run([sys.executable,'-B','-c',code],cwd=ROOT,capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        from tools import demo_capture as demo, demo_seed
        self.assertIn('house-drives',demo.OPT_IN_SHOTS)
        self.assertNotIn('house-drives',demo.SHOTS)
        data=dict(capture_time=demo_seed.demo_morning().isoformat(),panel_token='demo-token',_isolation=Mock(),argyle_home_meal=demo_seed.household()['argyle_home_meal'])
        desktop,served=Mock(),Mock(port=12345)
        served.browser.return_value=nullcontext(desktop)
        locators={}
        desktop.locator.side_effect=lambda selector:locators.setdefault(selector,Mock())
        with patch.object(demo,'_wait_surface'),patch.object(demo,'_save_still') as save:
            demo._capture_pages(served,data,'demo-token',Path('unused'),['house-drives'])
        self.assertEqual([c.args[1] for c in save.call_args_list],['house-drives'])
        desktop.locator.assert_any_call('[data-check-id="demo-drive-quill"] [data-check-toggle]')
        locators['[data-check-id="demo-drive-quill"] [data-check-toggle]'].click.assert_called_once()

if __name__=='__main__':unittest.main()
