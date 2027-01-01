"""Pure JS tests for static/house_learned.js under Node.

Covers wording for every detector kind, place status, stage, importance, mode,
history answer, and silent reason; filter counts and grouping order; request
body builders and validation; sticky reply and error parsing; and bans on
browser dialogs.

Run from chauffeur/:  python tests/test_house_learned_js.py
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS_PATH = os.path.join(HERE, 'static', 'house_learned.js')
TPL_PATH = os.path.join(HERE, 'templates', 'components', 'house_learned.html')


def _node():
    node = shutil.which('node')
    if not node:
        raise unittest.SkipTest('node is not installed')
    return node


def run_js(script, payload=None):
    d = tempfile.mkdtemp(prefix='chf_house_learned_js_')
    try:
        harness = os.path.join(d, 'run.cjs')
        data = os.path.join(d, 'input.json')
        with open(data, 'w', encoding='utf-8') as f:
            json.dump(payload or {}, f)
        code = (
            "const fs = require('fs');\n"
            # Evaluated, not required: a package.json above the worktree may call .js files ES modules.
            "const mod = { exports: {} };\n"
            f"new Function('module', fs.readFileSync({json.dumps(JS_PATH)}, 'utf8'))(mod);\n"
            "const HL = mod.exports;\n"
            "const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));\n"
            "const out = {};\n"
            "(async () => {\n"
            + script
            + "\nprocess.stdout.write(JSON.stringify(out) + '\\n');\n"
            "})().catch(e => { console.error(e && e.stack || e); process.exit(1); });\n"
        )
        with open(harness, 'w', encoding='utf-8') as f:
            f.write(code)
        r = subprocess.run([_node(), harness, data], capture_output=True, text=True,
                           encoding='utf-8', timeout=30)
        if r.returncode != 0 or not r.stdout.strip():
            raise AssertionError(f'node failed ({r.returncode}): {r.stderr[-2500:]}')
        return json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        shutil.rmtree(d, ignore_errors=True)


class HouseLearnedJsTest(unittest.TestCase):
    def test_automatic_controls(self):
        out = run_js(r"""
          out.on = HL.automaticPayload('light.driveway', true, 'driveway-check');
          out.off = HL.automaticPayload('switch.porch', false);
          out.labels = [HL.automaticButtonLabel(true), HL.automaticButtonLabel(false)];
        """)
        self.assertEqual(out['on'], {'entity_id':'light.driveway','automatic':True,'check_id':'driveway-check'})
        self.assertEqual(out['off'], {'entity_id':'switch.porch','automatic':False})
        self.assertEqual(out['labels'], ['Ask about it','Comes on by itself'])

    def test_automatic_page_action(self):
        with open(TPL_PATH, encoding='utf-8') as fh:
            template=fh.read()
        script=template.split('function houseLearnedPage()',1)[1].split('</script>',1)[0]
        out=run_js(r"""
          const assert = require('assert');
          const page = new Function('window', 'function houseLearnedPage()' + input.script + '; return houseLearnedPage();')({HouseLearned:HL});
          page.base = () => '/fixture/';
          page.load = async () => { out.loads = (out.loads || 0) + 1; };
          page.setRowMessage = (id, msg) => { out.row = {id, ...msg}; };
          globalThis.fetch = async (url, options) => {
            assert.strictEqual(page.automaticBusy['light.driveway'], true);
            assert.strictEqual(page.rowBusy['check-1'], true);
            out.request = {url, method:options.method, body:JSON.parse(options.body)};
            return {ok:true, status:200, json:async () => ({message:'Saved.'})};
          };
          await page.setAutomatic('light.driveway', true, 'check-1');
          assert.deepEqual(page.automaticBusy, {});
          assert.deepEqual(page.rowBusy, {});
          assert.equal(page.automaticMessages['light.driveway'].text, 'Saved.');
          globalThis.fetch = async () => ({ok:false,status:403,json:async () => ({detail:'Sign in again.',needs:'pin'})});
          await page.setAutomatic('light.driveway', true, 'check-1');
          assert.strictEqual(out.row.needsPin, true);
          assert.equal(out.row.text, 'Sign in again.');
          globalThis.fetch = async () => { throw new Error('offline'); };
          await page.setAutomatic('light.driveway', false);
          out.offline = page.automaticMessages['light.driveway'].text;
          assert.equal(page.automaticMessages['light.driveway'].kind, 'error');
          assert.deepEqual(page.automaticBusy, {});
        """, {'script':script})
        self.assertEqual(out['request'], {'url':'/fixture/api/house-watch/automatic','method':'PUT',
            'body':{'entity_id':'light.driveway','automatic':True,'check_id':'check-1'}})
        self.assertEqual(out['loads'],1)
        self.assertEqual(out['offline'],'Could not reach the server.')

    def test_always_automatic_removal_confirmation(self):
        with open(TPL_PATH,encoding='utf-8') as fh: template=fh.read()
        script=template.split('function houseLearnedPage()',1)[1].split('</script>',1)[0]
        out=run_js(r"""
          const page = new Function('window', 'function houseLearnedPage()' + input.script + '; return houseLearnedPage();')({HouseLearned:HL});
          page.setAutomatic = async (...args) => { out.calls = (out.calls || []).concat([args]); };
          await page.removeAutomaticCheck({id:'a',light:'light.a',mode:'always'});
          out.confirm = page.confirmAutomatic.a;
          out.before = out.calls || [];
          page.confirmAutomatic.a = false;
          await page.removeAutomaticCheck({id:'b',light:'light.b',mode:'ask'});
        """,{'script':script})
        self.assertTrue(out['confirm']); self.assertEqual(out['before'],[])
        self.assertEqual(out['calls'],[['light.b',True,'b']])

    def test_detector_kinds_and_place_statuses(self):
        out = run_js(r"""
          out.kinds = {
            presence: HL.detectorKindLabel('presence', 'Hallway mmWave'),
            motion: HL.detectorKindLabel('motion', 'Pantry Motion'),
            camera_motion: HL.detectorKindLabel('camera_motion', 'East Cam'),
            camera_person: HL.detectorKindLabel('camera_person', 'East Cam'),
            cam_person_name: HL.detectorKindLabel('camera', 'Porch Camera Person'),
            cam_motion_name: HL.detectorKindLabel('camera', 'Porch Camera Motion'),
            unknown: HL.detectorKindLabel('radar', 'Desk'),
          };
          out.statuses = {
            occupied: HL.placeStatusLabel('occupied'),
            empty: HL.placeStatusLabel('empty'),
            unknown: HL.placeStatusLabel('unknown'),
            missing: HL.placeStatusLabel(null),
          };
        """)
        self.assertEqual(out['kinds'], {
            'presence': 'presence detector',
            'motion': 'motion',
            'camera_motion': 'camera motion',
            'camera_person': 'camera person',
            'cam_person_name': 'camera person',
            'cam_motion_name': 'camera motion',
            'unknown': 'radar',
        })
        self.assertEqual(out['statuses'], {
            'occupied': 'Someone is there',
            'empty': 'Empty',
            'unknown': 'Cannot tell',
            'missing': 'Cannot tell',
        })

    def test_stages_answers_and_silent_reasons(self):
        reasons = [
            'House watching is off',
            'Watching has not been started',
            'This check is off',
            'Above your sensitivity setting',
            'Would have asked on 8 of 10 days',
            'Waiting for replay',
            'Argyle cannot tell yet whether Copper Shed is empty',
            'No reading from Loft Motion in East Workshop',
        ]
        out = run_js(r"""
          out.stages = {
            reading: HL.stageLabel('reading'),
            thinking: HL.stageLabel('thinking'),
            testing: HL.stageLabel('testing'),
            none: HL.stageLabel(null),
          };
          out.answers = {
            auto: HL.answerLabel({ auto: true, answer: 'always', state: 'answered' }),
            do_act: HL.answerLabel({ auto: false, answer: 'do', state: 'answered' }),
            always: HL.answerLabel({ auto: false, answer: 'always', state: 'answered' }),
            not_now: HL.answerLabel({ auto: false, answer: 'not_now', state: 'answered' }),
            never: HL.answerLabel({ auto: false, answer: 'never', state: 'answered' }),
            open: HL.answerLabel({ auto: false, state: 'open' }),
            ended: HL.answerLabel({ auto: false, state: 'ended' }),
            failed: HL.answerLabel({ auto: false, state: 'failed' }),
          };
          out.silent = input.reasons.map(r => HL.silentReasonText({ speaks: false, silent_reason: r }));
          out.speaking = HL.silentReasonText({ speaks: true, silent_reason: 'Ignored' });
          out.waiting_on = HL.waitingText({ waiting: true });
          out.waiting_off = HL.waitingText({ waiting: false });
          out.mins = [HL.forMinutesText(0), HL.forMinutesText(1), HL.forMinutesText(12)];
          out.days = [HL.historyDaysText(null), HL.historyDaysText(1), HL.historyDaysText(10)];
          out.watching = [
            HL.watchingCountText([]),
            HL.watchingCountText([{ speaks: true }, { speaks: false }]),
            HL.watchingCountText([{ speaks: true }, { speaks: true }, { speaks: false }]),
          ];
          out.replay_ready = HL.replaySummary({
            status: 'ready', days: 10, asks_count: 3,
            recent: [{ at: '1' }, { at: '2' }, { at: '3' }, { at: '4' }, { at: '5' }, { at: '6' }],
          });
          out.same_day = HL.formatIsoRange('2026-12-24T14:05:00', '2026-12-24T14:18:00');
          out.two_days = HL.formatIsoRange('2026-12-24T23:50:00', '2026-12-25T00:10:00');
          out.replay_one = HL.replaySummary({ status: 'frequent', days: 1, asks_count: 1, recent: [] });
          out.replay_untested = HL.replaySummary({ status: 'untested', days: 0, asks_count: 0, reason: 'Too little history.' });
        """, {'reasons': reasons})

        self.assertEqual(out['stages']['reading'], 'Reading device history')
        self.assertEqual(out['stages']['thinking'], 'Working out what to watch')
        self.assertEqual(out['stages']['testing'], 'Testing checks against history')
        self.assertEqual(out['stages']['none'], 'Looking around the house')
        self.assertEqual(out['answers']['auto'], 'Acted automatically')
        self.assertEqual(out['answers']['do_act'], 'said yes')
        self.assertEqual(out['answers']['not_now'], 'said not this time')
        self.assertEqual(out['answers']['never'], "said don't ask again")
        self.assertEqual(out['silent'], reasons)
        self.assertEqual(out['speaking'], '')
        self.assertEqual(out['waiting_on'], 'Asks until the device has been seen in the wanted state')
        self.assertEqual(out['waiting_off'], '')
        self.assertEqual(out['mins'], ['', 'For 1 minute', 'For 12 minutes'])
        self.assertEqual(out['days'], ['', 'Tested on 1 day of history', 'Tested on 10 days of history'])
        self.assertEqual(out['watching'], ['Watching 0 checks', 'Watching 1 check', 'Watching 2 checks'])
        self.assertEqual(out['replay_ready']['text'], 'Would have asked 3 times in 10 days')
        self.assertEqual(len(out['replay_ready']['recent']), 5)
        self.assertEqual(out['same_day'].count('Dec'), 1, out['same_day'])
        self.assertEqual(out['two_days'].count('Dec'), 2, out['two_days'])
        self.assertEqual(out['replay_one']['text'], 'Would have asked 1 time in 1 day')
        self.assertFalse(out['replay_untested']['tested'])
        self.assertEqual(out['replay_untested']['text'], 'Too little history.')

    def test_strip_states_and_polling_intervals(self):
        out = run_js(r"""
          const base = {
            connected: true,
            settings: { enabled: true },
            started: true,
            finder: { running: false, done: 0, total: 0, rooms_done: 0, rooms_total: 0 },
            request: null,
            checks: [],
          };
          out.states = {
            disconnected: HL.stripState({ ...base, connected: false }),
            off: HL.stripState({ ...base, settings: { enabled: false } }),
            looking: HL.stripState({ ...base, finder: { ...base.finder, running: true } }),
            ready: HL.stripState({ ...base, started: false }),
            watching: HL.stripState(base),
          };
          out.progress = HL.lookingProgress({ stage: 'reading', done: 12, total: 40, rooms_done: 3, rooms_total: 8 });
          out.poll = {
            idle: HL.pollIntervalMs(base),
            finder: HL.pollIntervalMs({ ...base, finder: { running: true } }),
            request: HL.pollIntervalMs({ ...base, request: { state: 'looking' } }),
            replay: HL.pollIntervalMs({ ...base, checks: [{ replay: { status: 'untested', reason: 'Waiting for replay.' } }] }),
            disconnected: HL.pollIntervalMs({ ...base, connected: false, finder: { running: true } }),
          };
        """)
        self.assertEqual(out['states'], {
            'disconnected': 'disconnected',
            'off': 'off',
            'looking': 'looking',
            'ready': 'ready',
            'watching': 'watching',
        })
        self.assertEqual(out['progress'], {
            'stageText': 'Reading device history',
            'itemsText': '12 of 40',
            'roomsText': '3 of 8 rooms',
            'percent': 30,
        })
        self.assertEqual(out['poll'], {
            'idle': 60000,
            'finder': 3000,
            'request': 3000,
            'replay': 3000,
            'disconnected': 60000,
        })

    def test_grouping_sorting_and_filter_counts(self):
        checks = [
            {'id': 'c1', 'title': 'Workshop fan', 'importance': 'minor', 'mode': 'ask', 'new': False},
            {'id': 'c2', 'title': 'Copper Shed door', 'importance': 'urgent', 'mode': 'always', 'new': False},
            {'id': 'c3', 'title': 'Attic heater', 'importance': 'important', 'mode': 'ask', 'new': False},
            {'id': 'c4', 'title': 'Cellar leak', 'importance': 'urgent', 'mode': 'ask', 'new': True},
            {'id': 'c5', 'title': 'Patio speakers', 'importance': 'minor', 'mode': 'off', 'new': True},
            {'id': 'c6', 'title': 'Bench lamp', 'importance': 'important', 'mode': 'off', 'new': False},
            {'id': 'c7', 'title': 'Alley gate', 'importance': 'urgent', 'mode': 'ask', 'new': False},
        ]
        out = run_js(r"""
          out.counts = HL.filterCounts(input.checks);
          out.all = HL.groupChecks(input.checks, 'all').map(g => ({
            key: g.key, folded: g.defaultFolded, ids: g.items.map(c => c.id),
          }));
          out.off = HL.groupChecks(input.checks, 'off').map(g => ({
            key: g.key, folded: g.defaultFolded, ids: g.items.map(c => c.id),
          }));
          out.always = HL.groupChecks(input.checks, 'always').map(g => ({
            key: g.key, ids: g.items.map(c => c.id),
          }));
          out.newOnly = HL.groupChecks(input.checks, 'new').map(g => ({
            key: g.key, ids: g.items.map(c => c.id),
          }));
        """, {'checks': checks})

        self.assertEqual(out['counts'], {'all': 7, 'new': 2, 'asking': 4, 'always': 1, 'off': 2})
        self.assertEqual(out['all'], [
            {'key': 'new', 'folded': False, 'ids': ['c4', 'c5']},
            {'key': 'urgent', 'folded': False, 'ids': ['c7', 'c2']},
            {'key': 'important', 'folded': False, 'ids': ['c3']},
            {'key': 'minor', 'folded': False, 'ids': ['c1']},
            {'key': 'off', 'folded': True, 'ids': ['c6']},
        ])
        # Under Off filter, even a new+off check appears and the Off group is unfolded.
        self.assertEqual(out['off'], [
            {'key': 'off', 'folded': False, 'ids': ['c6', 'c5']},
        ])
        self.assertEqual(out['always'], [{'key': 'urgent', 'ids': ['c2']}])
        self.assertEqual(out['newOnly'], [{'key': 'new', 'ids': ['c4', 'c5']}])

    def test_request_body_builders_and_validation(self):
        out = run_js(r"""
          out.settings_full = HL.settingsPayload({
            house_watch_enabled: true,
            house_watch_sensitivity: 'high',
            house_watch_quiet_start: '23:00',
            house_watch_quiet_end: '07:00',
            house_watch_adults: false,
            ignored_key: 'nope',
          });
          out.settings_short = HL.settingsPayload({ sensitivity: 'low' });
          out.mode = HL.checkModePayload('always');
          out.clear_hours = HL.clearHoursPayload();
          out.edit_ok = HL.checkEditPayload(
            { for_minutes: '15', between_start: '21:00', between_end: '06:00' },
            { for_minutes: 5, between: null, importance: 'important' }
          );
          out.edit_clear = HL.checkEditPayload(
            { for_minutes: '5', between_start: '', between_end: '' },
            { for_minutes: 5, between: { start: '21:00', end: '06:00' } }
          );
          out.edit_noop = HL.checkEditPayload(
            { for_minutes: '5', between_start: '21:00', between_end: '06:00' },
            { for_minutes: 5, between: { start: '21:00', end: '06:00' } }
          );
          out.edit_half = HL.checkEditPayload(
            { for_minutes: '5', between_start: '21:00', between_end: '' },
            { for_minutes: 5, between: null }
          );
          out.edit_same = HL.checkEditPayload(
            { for_minutes: '5', between_start: '21:00', between_end: '21:00' },
            { for_minutes: 5, between: null }
          );
          out.edit_bad_mins = HL.checkEditPayload(
            { for_minutes: '2000', between_start: '', between_end: '' },
            { for_minutes: 5, between: null }
          );
          out.watch_ok = HL.watchForPayload('  freezer door left open  ');
          out.watch_empty = HL.watchForPayload('   ');
          out.place_ok = HL.placeEditPayload({
            name: '  East Workshop  ',
            outdoor: true,
            sources: [{ entity_id: 'binary_sensor.east_motion', kind: 'motion', name: 'East Motion', proven: true }],
            signs: [{ entity_id: 'light.east_bench', name: 'East Bench Light' }],
          });
          out.place_empty = HL.placeEditPayload({ name: '   ', outdoor: false, sources: [], signs: [] });
        """)
        self.assertEqual(out['settings_full'], {
            'enabled': True, 'sensitivity': 'high', 'quiet_start': '23:00', 'quiet_end': '07:00', 'adults': False,
        })
        self.assertEqual(out['settings_short'], {'sensitivity': 'low'})
        self.assertEqual(out['mode'], {'mode': 'always'})
        self.assertEqual(out['clear_hours'], {'between': None})
        self.assertEqual(out['edit_ok'], {'body': {'for_minutes': 15, 'between': {'start': '21:00', 'end': '06:00'}}})
        self.assertEqual(out['edit_clear'], {'body': {'between': None}})
        self.assertEqual(out['edit_noop'], {'body': None})
        self.assertIn('error', out['edit_half'])
        self.assertIn('error', out['edit_same'])
        self.assertIn('error', out['edit_bad_mins'])
        self.assertEqual(out['watch_ok'], {'body': {'text': 'freezer door left open'}})
        self.assertIn('error', out['watch_empty'])
        self.assertEqual(out['place_ok'], {
            'body': {
                'name': 'East Workshop',
                'outdoor': True,
                'sources': [{'entity_id': 'binary_sensor.east_motion', 'kind': 'motion'}],
                'signs': ['light.east_bench'],
            },
        })
        self.assertIn('error', out['place_empty'])

    def test_detector_options_sticky_replies_and_errors(self):
        out = run_js(r"""
          const places = [
            { id: 'p1', name: 'Copper Shed', sources: [{ entity_id: 'binary_sensor.shed_m', name: 'Shed Motion', kind: 'motion' }] },
            { id: 'p2', name: 'Lantern Porch', sources: [{ entity_id: 'binary_sensor.porch_c', name: 'Porch Camera Person', kind: 'camera' }] },
          ];
          const loose = [{ entity_id: 'binary_sensor.hall_p', name: 'Hall Presence', kind: 'presence' }];
          out.choices = HL.detectorOptions(places, loose, 'p1', ['binary_sensor.shed_m']);
          out.sticky_widened = HL.isStickyCheckReply('always', undefined, {
            check: { mode: 'ask' }, message: 'This check is back to Ask because it would act more often.',
          });
          out.sticky_manual_ask = HL.isStickyCheckReply('always', 'ask', {
            check: { mode: 'ask' }, message: 'I will ask about this check.',
          });
          out.place_blind = HL.placeReplyNotices({
            message: 'Place updated.', reverted: ['Shed lamp'], blind: ['Shed heater'], automatic: ['Garage door'],
          });
          out.place_plain = HL.placeReplyNotices({ message: 'Place updated.', reverted: [], blind: [], automatic: [] });
          out.err_pin = HL.parseError(403, { detail: 'Say your PIN to silence this alarm.', needs: 'pin' });
          out.err_409 = HL.parseError(409, { detail: 'This check just changed. Look again.' });
          out.err_403 = HL.parseError(403, { detail: 'You do not have access.' });
        """)
        self.assertEqual(len(out['choices']['loose']), 1)
        self.assertEqual(out['choices']['loose'][0]['kindLabel'], 'presence detector')
        self.assertEqual(len(out['choices']['movable']), 1)
        self.assertEqual(out['choices']['movable'][0]['fromPlaceName'], 'Lantern Porch')
        self.assertEqual(out['choices']['movable'][0]['kindLabel'], 'camera person')
        self.assertTrue(out['sticky_widened'])
        self.assertFalse(out['sticky_manual_ask'])
        self.assertTrue(out['place_blind']['sticky'])
        self.assertEqual(out['place_blind']['blind'], ['Shed heater'])
        self.assertEqual(out['place_blind']['reverted'], ['Shed lamp'])
        self.assertEqual(out['place_blind']['automatic'], ['Garage door'])
        self.assertFalse(out['place_plain']['sticky'])
        self.assertTrue(out['err_pin']['needsPin'])
        self.assertFalse(out['err_pin']['forbidden'])
        self.assertTrue(out['err_409']['conflict'])
        self.assertTrue(out['err_403']['forbidden'])

    def test_no_browser_dialogs_or_root_fetches(self):
        for path in (JS_PATH, TPL_PATH):
            with open(path, encoding='utf-8') as fh:
                src = fh.read()
            self.assertIsNone(re.search(r'(?<![\w.$])(alert|confirm|prompt)\s*\(', src),
                              f'browser dialog found in {path}')
            self.assertIsNone(re.search(r"fetch\(\s*['\"]/api/", src),
                              f'root-relative fetch found in {path}')


if __name__ == '__main__':
    unittest.main(verbosity=2)
