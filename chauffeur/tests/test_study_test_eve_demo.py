"""Test the invented eve seed and two-still capture orchestration without a browser."""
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
from tools.demo_seed import demo_morning, seed, seed_study_test_eve
os.environ.pop('CHAUFFEUR_DATA_DIR', None)
try:
    seed_study_test_eve()
except RuntimeError:
    pass
else:
    raise AssertionError('seed must refuse missing demo storage')
with tempfile.TemporaryDirectory(prefix='chauffeur_demo_') as folder, tempfile.TemporaryDirectory() as output:
    with worker_isolation(Path(folder), Path(output)):
        today = demo_morning().date()
        seed(today)
        from services import storage, study_aids
        from unittest.mock import patch
        with patch('services.model_pools.call_pool_json', side_effect=AssertionError('No AI')):
            meta = seed_study_test_eve(today)
        rows = study_aids.test_eve_rows(today, member_ids=['pip'])
        assert len(rows) == 2, rows
        assert {row['ready'] == 'no_aids' for row in rows} == {True, False}
        messages = storage.get_channel_messages(meta['channel_id'])
        card = messages[-1]['card']
        assert card['kind'] == 'study_eve'
        assert {t['action'] for t in card['tests']} == {'review', 'pick_unit'}
        assert [t['label'] for t in card['tests']] == [study_aids.test_eve_card_label(r) for r in rows]
        assert all(study_aids.test_eve_line(r) in messages[-1]['body'] for r in rows)
        assert {row['test_title'] for row in rows} == {'Clouds quiz', 'Rain quiz'}
        assert {row['course'] for row in rows} == {'Sky science'}
        assert all('practice' not in t['label'] and 'Sky science' not in t['label'] for t in card['tests'])
        assert all(t['member_id'] == 'pip' for t in card['tests'])
        storage.db.close()
print('PASS isolated test-eve demo seed')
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
    with patch.object(demo_seed, 'seed_study_test_eve', return_value={'channel_id': 'demo-briefing'}) as seed, \
         patch.object(live_app, 'goto_retry'), patch.object(demo, '_wait_surface'), \
         patch.object(demo, '_save_still') as save:
        demo._capture_pages(served, data, 'PLANTED_DEMO_TOKEN', Path('unused'), ['study-test-eve'])
    seed.assert_called_once_with(now.date())
    assert [call.args[1] for call in save.call_args_list] == ['study-test-eve', 'study-test-eve-school']
    assert demo._still_names(['study-test-eve']) == ['study-test-eve', 'study-test-eve-school']
    assert desktop.context.browser.new_context.call_args.kwargs['is_mobile']
    assert '"chauffeur_member_id": "avery"' in page.add_init_script.call_args.args[0]
    assert [call.args[0] for call in page.evaluate.call_args_list] == ['(id) => openChannel(id)', "() => pwaSchoolOpen('pip')"]
    print('PASS parent briefing and School capture orchestration')
