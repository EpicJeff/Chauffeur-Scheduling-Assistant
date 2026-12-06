"""Validate the invented standards seed and capture orchestration without a browser."""
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]

SEED = r'''
from pathlib import Path
import os
import tempfile
from tools.demo_isolation import worker_isolation
from tools.demo_seed import demo_morning, seed, seed_study_standards
os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed_study_standards()
except RuntimeError:
    pass
else:
    raise AssertionError('seed must refuse missing demo storage')
with tempfile.TemporaryDirectory(prefix='chauffeur_demo_') as folder, tempfile.TemporaryDirectory() as output:
    with worker_isolation(Path(folder), Path(output)):
        today = demo_morning().date()
        seed(today)
        from services import storage, standards, study_store
        from unittest.mock import patch
        with patch('services.model_pools.call_pool_json', side_effect=AssertionError('No AI')):
            meta = seed_study_standards(today)
        info = standards.class_info('pip', meta['class_id'], today)
        assert info['grade'] == '7' and info['subject'] == 'Science'
        assert info['source'] == 'link:https://curriculum.example/science-7'
        assert len(info['standards']) == 2 and not info['has_key']
        unit = study_store.get_unit(meta['unit_id'])
        assert len(standards.unit_standards(unit)) == 2
        points = study_store.list_points(unit['id'], False)
        point = next(p for p in points if p['source'] == 'standard')
        section = study_store.list_sections(unit['id'])[0]
        assert section['bullet_points'] == [[point['id']]]
        storage.db.close()
print('PASS isolated standards demo seed')
'''


if __name__ == '__main__':
    result = subprocess.run([sys.executable, '-B', '-c', SEED], cwd=ROOT,
                            text=True, encoding='utf-8', capture_output=True, timeout=60)
    print(result.stdout + result.stderr)
    if result.returncode:
        sys.exit(result.returncode)
    from tools import demo_capture as demo, demo_seed
    import live_app
    now = demo_seed.demo_morning()
    data = dict(demo_seed.household(now.date()), capture_time=now.isoformat(),
                panel_token='PLANTED_DEMO_TOKEN', _isolation=Mock())
    desktop, page, context = Mock(), Mock(), Mock()
    page.locator.return_value.is_visible.return_value = False
    context.new_page.return_value = page
    desktop.context.browser.new_context.return_value = nullcontext(context)
    served = Mock(port=12345)
    served.browser.return_value = nullcontext(desktop)
    with patch.object(demo_seed, 'seed_study_standards', return_value={'unit_id': 'demo-water'}) as seed, \
         patch.object(live_app, 'goto_retry'), patch.object(demo, '_wait_surface'), \
         patch.object(demo, '_save_still') as save:
        demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['study-standards'])
    seed.assert_called_once_with(now.date())
    assert [call.args[1] for call in save.call_args_list] == ['study-standards', 'study-standards-unit']
    assert demo._still_names(['study-standards']) == ['study-standards', 'study-standards-unit']
    desktop.locator.assert_called_with('[data-child="pip"] [data-standards-card]')
    assert page.evaluate.call_args.args == ("(id) => pwaStudyOpenUnit('pip', id)", 'demo-water')
    assert '"chauffeur_member_id": "avery"' in page.add_init_script.call_args.args[0]
    print('PASS School standards and parent unit capture orchestration')
