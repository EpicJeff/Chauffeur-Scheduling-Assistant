"""Look critic contracts with browser/model mocked; plain script."""
import json
from contextlib import nullcontext
import os
from pathlib import Path
import sys
import tempfile
import subprocess
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import argyle_look as look


def scores(overall=4):
    return dict.fromkeys(look.SCORE_KEYS, overall) | {'note': 'Demo card is clear.'}


class LookTests(unittest.TestCase):
    def test_parse(self):
        good = json.dumps(scores())
        self.assertEqual(look.parse_scores(good), scores())
        self.assertEqual(look.parse_scores('```json\n' + good + '\n```'), scores())
        for bad in ('{}', 'bad JSON', json.dumps(scores() | {'overall': 6}),
                    json.dumps(scores() | {'uses_media': 0}), json.dumps(scores() | {'overall': True}),
                    json.dumps(scores() | {'overall': 4.5}), json.dumps(scores() | {'note': None})):
            self.assertIn('error', look.parse_scores(bad))

    def test_summary_and_report_order(self):
        rows = [dict(id='look-good', theme='light', width=390, height=844,
                     screenshot='shots/good.png', **scores(5)),
                dict(id='look-low', theme='dark', width=360, height=780,
                     screenshot='shots/low.png', **scores(2)),
                dict(id='look-error', theme='light', width=390, height=844,
                     screenshot='shots/error.png', error='model error')]
        self.assertEqual(look.summary(rows), {'scored': 2, 'min_overall': 2, 'under_4': 1, 'errors': 1})
        report = look.markdown(rows, 'no-map')
        self.assertLess(report.index('look-low'), report.index('look-good'))
        self.assertIn('Demo card is clear.', report)
        self.assertIn('no-map', report)

    def test_stub_cli_and_shot_plan_no_browser_or_key(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            source = folder / 'eval.json'
            source.write_text(json.dumps({'rows': [
                {'id': 'look-today', 'ask': 'Today?', 'reply': {'body': 'Demo', 'card': {'kind': 'app_card', 'card': 'plan_day'}, 'device_action': None}},
                {'id': 'look-go-there', 'ask': 'Go?', 'reply': {'body': 'Demo', 'card': None, 'device_action': {'kind': 'route'}}},
                {'id': 'look-text', 'reply': {'body': 'Words only', 'card': None, 'device_action': None}},
            ]}), encoding='utf-8')
            def render(plan, out, no_map=False):
                self.assertTrue(no_map)
                self.assertEqual(len(plan), 8)
                self.assertEqual({(s['width'], s['height'], s['theme']) for s in plan},
                                 {(390,844,'light'), (390,844,'dark'), (360,780,'light'), (360,780,'dark')})
                self.assertTrue(all(s['reply']['body'] == 'Demo' for s in plan))
                return plan
            with patch.object(look, 'render_shots', side_effect=render) as browser, \
                 patch.object(look, 'vision_scores') as model:
                self.assertEqual(look.main(['--eval', str(source), '--out', str(folder / 'out'), '--stub', '--no-map']), 0)
                browser.assert_called_once()
                model.assert_not_called()
            report = json.loads((folder / 'out' / 'look.json').read_text(encoding='utf-8'))
            self.assertEqual(report['totals']['scored'], 8)
            self.assertEqual(report['map_mode'], 'no-map')
            self.assertTrue(all(r['overall'] == 4 for r in report['rows']))
            self.assertEqual(len(look.shot_plan(json.loads(source.read_text())['rows'], only='look-today')), 4)

    def test_failed_model_does_not_leak_key_and_retries(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            source, keyfile = folder / 'eval.json', folder / 'demo-secret.txt'
            secret = 'SYNTHETIC_KEY_FOR_TEST'
            source.write_text(json.dumps([{'id':'look-today', 'reply':{'card':{'kind':'app_card'}}}]), encoding='utf8')
            keyfile.write_text(secret, encoding='utf8')
            with patch.object(look, 'render_shots', side_effect=lambda plan, *a, **kw: plan), \
                 patch.object(look, 'vision_scores', side_effect=RuntimeError(secret)) as model, \
                 patch.object(look.time, 'sleep'):
                look.main(['--eval',str(source),'--out',str(folder/'out'),'--key-file',str(keyfile)])
                self.assertEqual(model.call_count, 12)
            for path in (folder/'out').iterdir():
                if path.is_file():
                    self.assertNotIn(secret, path.read_text(encoding='utf8'))
            # A valid answer echoing a key is redacted too.
            with patch.object(look, 'render_shots', side_effect=lambda plan, *a, **kw: plan), \
                 patch.object(look, 'vision_scores', return_value=scores() | {'note':secret}), \
                 patch.object(look.time, 'sleep'):
                look.main(['--eval',str(source),'--out',str(folder/'out'),'--key-file',str(keyfile)])
            self.assertNotIn(secret, (folder/'out'/'look.json').read_text())
            self.assertNotIn(secret, (folder/'out'/'look.md').read_text())

    def test_no_map_handler_and_reply_path_cleaned_up(self):
        from tools import demo_capture as demo
        page = Mock()
        sample = {'prompt':'Go?', 'user':{'id':'demo-user'}, 'reply':{'id':'demo-reply'}}
        with demo.argyle_reply(page, sample, no_map=True):
            handler = next(c.args[1] for c in page.route.call_args_list if c.args[0] == '**/api/argyle/route_map?*')
            route = Mock()
            handler(route)
            route.fulfill.assert_called_once_with(status=204, body='')
        self.assertEqual(page.unroute.call_count, page.route.call_count)
        expressions = [c.args[0] for c in page.evaluate.call_args_list]
        self.assertIn('(s) => PwaHome.ask(s.prompt)', expressions)
        self.assertIn('PwaHome.pull()', expressions)

    def test_real_capture_layer_uses_fresh_pages_and_shared_helpers(self):
        from tools import demo_capture as demo, demo_seed
        sys.path.insert(0, str(ROOT / 'tests'))
        desktop, context, served = Mock(), Mock(), Mock(port=12345)
        pages = [Mock() for _ in range(4)]
        for page in pages:
            page.context = context
        desktop.context.browser.new_context.return_value = nullcontext(context)
        context.new_page.side_effect = pages
        plan = look.shot_plan([dict(id='look-today', ask='Today?', reply={
            'body':'Demo answer', 'card':{'kind':'app_card','card':'plan_day'}})])
        data = dict(capture_time=demo_seed.demo_morning().isoformat(), panel_token='DEMO',
                    _isolation=Mock(), argyle_home_meal={}, look_tokens={'avery':'DEMO'})
        with tempfile.TemporaryDirectory() as scratch, \
             patch.object(demo, '_open_browser', return_value=nullcontext(desktop)), \
             patch.object(demo, 'navigate') as navigate, \
             patch.object(demo, '_settle'), patch.object(demo, '_assert_household'):
            rows = look._capture_look_pages(served, data, 'DEMO', Path(scratch), plan, True)
        self.assertEqual(len(rows), 4)
        self.assertTrue(all('error' not in r for r in rows), rows)
        self.assertEqual(navigate.call_count, 4)
        options = [c.kwargs for c in desktop.context.browser.new_context.call_args_list]
        self.assertEqual([(o['viewport'],o['color_scheme']) for o in options], [
            ({'width':390,'height':844},'light'), ({'width':390,'height':844},'dark'),
            ({'width':360,'height':780},'light'), ({'width':360,'height':780},'dark')])
        self.assertEqual(context.route.call_count, 4, 'once per fresh context')
        for page in pages:
            page.close.assert_called_once_with()
            page.screenshot.assert_called_once()
            self.assertFalse(page.screenshot.call_args.kwargs['full_page'])
            self.assertTrue(any('await PwaHome.ask' in c.args[0] for c in page.evaluate.call_args_list))
            self.assertIn('PwaHome.pull()', [c.args[0] for c in page.evaluate.call_args_list])
            map_handler = next(c.args[1] for c in page.route.call_args_list
                               if c.args[0] == '**/api/argyle/route_map?*')
            request = Mock()
            map_handler(request)
            request.fulfill.assert_called_once_with(status=204, body='')

    def test_vision_request_style_and_parse_with_mock_transport(self):
        import base64
        response = Mock()
        response.read.return_value = json.dumps({'candidates':[{'content':{'parts':[{'text':json.dumps(scores())}]}}]}).encode()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with tempfile.TemporaryDirectory() as scratch:
            shot = Path(scratch)/'demo.png'
            shot.write_bytes(b'demo-png')
            with patch.object(look.urllib.request, 'urlopen', return_value=response) as transport:
                self.assertEqual(look.vision_scores(shot, 'DEMO_KEY', look.DEFAULT_MODEL), scores())
        request = transport.call_args.args[0]
        self.assertNotIn('DEMO_KEY', request.full_url)
        payload = json.loads(request.data)
        self.assertEqual(payload['contents'][0]['parts'][1]['inline_data'],
                         {'mime_type':'image/png','data':base64.b64encode(b'demo-png').decode()})

    def test_render_supervisor_is_key_free_and_collects_shots(self):
        from tools import demo_capture as demo
        plan = look.shot_plan([{'id':'look-today','reply':{'card':{'kind':'app_card'}}}])
        process, assign = Mock(), Mock()
        process.wait.return_value = process.poll.return_value = 0
        def start(cmd, **kwargs):
            stage = Path(cmd[cmd.index('--out') + 1])
            self.assertNotIn('SYNTHETIC_KEY', json.dumps(cmd) + json.dumps(kwargs, default=str))
            rows = []
            for shot in plan:
                (stage / shot['screenshot']).write_bytes(b'demo-png')
                rows.append({k: shot[k] for k in ('id','width','height','theme','screenshot')})
            (stage / 'render.json').write_text(json.dumps(rows), encoding='utf8')
            return process
        with tempfile.TemporaryDirectory() as scratch, \
             patch.dict(look.os.environ, {'UNSAFE_DEMO_KEY':'SYNTHETIC_KEY'}), \
             patch.object(demo, 'process_tree', return_value=nullcontext(assign)), \
             patch.object(demo, '_resume_worker') as resume, \
             patch.object(look.subprocess, 'Popen', side_effect=start):
            rows = look.render_shots(plan, Path(scratch))
            self.assertEqual(len(rows), 4)
            self.assertEqual(len(list((Path(scratch)/'shots').glob('*.png'))), 4)
            assign.assert_called_once_with(process)
            resume.assert_called_once_with(process)

    def test_worker_seeds_only_demo_under_guard_with_browser_mocked(self):
        # Run the real worker entrypoint in a fresh interpreter; never start a
        # browser or server. The guard refuses fixtures and external network.
        from tools.demo_isolation import worker_environment
        code = '''
import sys
from pathlib import Path
from contextlib import contextmanager
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
from tools import argyle_look as look, demo_capture as demo
from tools.demo_seed import demo_morning
@contextmanager
def server(data, now):
    import main  # load datetime C API users before freezing, as serve_demo does
    yield None, 'DEMO_TOKEN'
def browser(served, data, token, out, plan, no_map):
    from services import storage
    assert data['_isolation'].active
    assert {m['id'] for m in storage.get_all_members()} == {'avery','jordan','pip','milo'}
    assert data['look_board']['board_id']
    assert all(m['argyle_home'] for m in storage.get_all_members())
    assert len(plan) == 4 and no_map
    return [{k:s[k] for k in ('id','width','height','theme','screenshot')} for s in plan]
plan = look.shot_plan([{'id':'look-board','capture_time':demo_morning().isoformat(),
    'reply':{'card':{'kind':'built_card','parts':[{'type':'board'}]}}}])
with patch.object(demo, 'serve_demo', server), patch.object(look, '_capture_look_pages', browser):
    look._render_worker(plan, Path(sys.argv[2]), True)
'''
        with tempfile.TemporaryDirectory() as scratch:
            data, out = Path(scratch)/'chauffeur_demo_look_test', Path(scratch)/'out'
            data.mkdir()
            out.mkdir()
            result = subprocess.run([sys.executable,'-I','-B','-c',code,str(ROOT),str(out)],
                                    cwd=ROOT, env=worker_environment(data), text=True,
                                    capture_output=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(len(json.loads((out/'render.json').read_text(encoding='utf8'))), 4)


if __name__ == '__main__':
    unittest.main()
