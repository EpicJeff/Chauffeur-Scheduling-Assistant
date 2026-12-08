"""Where Argyle fell short is recorded, not noticed (services/argyle_gaps.py).

Three signals: the router's own view of a turn (tool errors, unknown tools, no answer),
the model's report_gap call made BEFORE it says it cannot, and a parent's vocabulary
correction. Deduplicated, listed under Config › People, exportable as a note.

Run from chauffeur/:  python tests/test_argyle_gaps.py
"""
import types
import unittest
from unittest.mock import patch

from harness import check  # noqa: F401  (harness isolates CHAUFFEUR_DATA_DIR)

from services import agent_router, agent_tools_v2, argyle_gaps, argyle_memory, ha_api, storage

PARENT = {'id': 'm_mom', 'name': 'Lorena', 'role': 'parent'}
KID = {'id': 'm_lily', 'name': 'Lily', 'role': 'child'}


def _route(text, rounds, **kw):
    """`rounds` is a list of model replies; the last one repeats if the loop asks for more."""
    orig = agent_router.call_gemma_with_fallback
    seen = {'prompts': [], 'systems': []}

    def fake(prompt, tools_, system):
        seen['prompts'].append(prompt)
        seen['systems'].append(system)
        seen.setdefault('declared', {t['name'] for t in tools_})
        i = min(len(seen['prompts']) - 1, len(rounds) - 1)
        return dict(rounds[i])
    agent_router.call_gemma_with_fallback = fake
    try:
        return agent_router.process_agent_request(text, **kw), seen
    finally:
        agent_router.call_gemma_with_fallback = orig


class ArgyleGapsTests(unittest.TestCase):
    def setUp(self):
        self.orig = {}

        def stub(mod, name, value):
            self.orig[(mod, name)] = getattr(mod, name)
            setattr(mod, name, value)
        self.stub = stub
        stub(ha_api, 'mode', lambda: 'supervisor')
        stub(ha_api, 'get_states', lambda ttl=5: [])
        stub(ha_api, 'get_entity_registry', lambda ttl=300: [])
        stub(ha_api, 'get_area_map', lambda ttl=60: [])
        stub(ha_api, 'get_device_registry', lambda ttl=300: [])
        stub(ha_api, 'get_exposed', lambda ttl=60: {})
        self.settings = {'calendar_ids': []}
        tests = self
        stub(storage, 'get_settings', lambda: dict(tests.settings))
        stub(storage, 'update_settings', lambda data: (tests.settings.clear(), tests.settings.update(data)))
        with storage.db_lock:
            storage.members_table.truncate()
            storage.argyle_gaps_table.truncate()
            storage.argyle_memories_table.truncate()
        storage.add_member(dict(PARENT))
        storage.add_member(dict(KID))

    def tearDown(self):
        for (mod, name), value in self.orig.items():
            setattr(mod, name, value)
        with storage.db_lock:
            storage.members_table.truncate()
            storage.argyle_gaps_table.truncate()
            storage.argyle_memories_table.truncate()

    # --- the store ----------------------------------------------------------------
    def test_the_same_gap_twice_is_one_row_counted_and_a_fixed_one_reopens(self):
        a = argyle_gaps.record('no_tool', asked='open the pod bay doors', source='chat', acting_member=PARENT,
                               tool='open_pod_bay_doors', message='Unknown tool: open_pod_bay_doors')
        b = argyle_gaps.record('no_tool', asked='pod bay doors please', source='voice', tool='open_pod_bay_doors',
                               message='Unknown tool: open_pod_bay_doors')
        self.assertEqual(a['id'], b['id'])
        rows = argyle_gaps.list_gaps()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['count'], rows[0]['asked'], rows[0]['source'], rows[0]['who_name']),
                         (2, 'pod bay doors please', 'voice', 'Lorena'))
        self.assertEqual(argyle_gaps.set_status(a['id'], 'fixed', version='2.499.721')['status'], 'success')
        self.assertEqual(argyle_gaps.list_gaps('open'), [])
        self.assertEqual(argyle_gaps.list_gaps('fixed')[0]['fixed_version'], '2.499.721')
        again = argyle_gaps.record('no_tool', asked='pod bay doors', tool='open_pod_bay_doors',
                                   message='Unknown tool: open_pod_bay_doors')
        self.assertEqual((again['status'], again['count'], again['reopened']), ('open', 3, True),
                         'a gap that comes back after a fix is open again, never silently counted under fixed')
        self.assertEqual(argyle_gaps.set_status(a['id'], 'nonsense')['status'], 'error')

    def test_service_trouble_and_refusals_are_never_gaps(self):
        for msg in ('Home Assistant is not connected.', 'The AI service is overloaded right now',
                    'That needs your phone.', 'Only a parent or adult can unlock that.', 'Which device do you mean?'):
            self.assertIsNone(argyle_gaps.record('tool_error', asked='x', tool='house', message=msg), msg)
        self.assertEqual(argyle_gaps.list_gaps('all'), [])

    # --- the router's own view of a turn -------------------------------------------
    def test_an_unknown_tool_and_a_failing_tool_are_recorded_from_the_turn(self):
        self.stub(ha_api, 'get_states', lambda ttl=5: (_ for _ in ()).throw(RuntimeError('boom')))
        res, seen = _route('open the pod bay doors and find the hall light', [
            {'tool_calls': [{'name': 'open_pod_bay_doors', 'arguments': {}},
                            {'name': 'house', 'arguments': {'action': 'find', 'query': 'hall light'}}], 'message': ''},
            {'tool_calls': [], 'message': 'I could not.'}], acting_member=PARENT)
        self.assertEqual(res['status'], 'success', res)
        rows = {r['kind']: r for r in argyle_gaps.list_gaps()}
        self.assertEqual(set(rows), {'no_tool', 'tool_error'}, rows)
        self.assertEqual(rows['no_tool']['tool'], 'open_pod_bay_doors')
        self.assertEqual(rows['no_tool']['asked'], 'open the pod bay doors and find the hall light')
        self.assertEqual((rows['no_tool']['who'], rows['no_tool']['source']), ('m_mom', 'admin'))
        self.assertEqual(rows['tool_error']['tool'], 'house')
        self.assertIn('could not answer', rows['tool_error']['message'])

    def test_a_turn_that_ends_with_no_answer_is_a_gap(self):
        res, _ = _route('what is the meaning of the garage', [{'tool_calls': [], 'message': ''}], acting_member=PARENT)
        self.assertEqual(res['status'], 'error')
        rows = argyle_gaps.list_gaps()
        self.assertEqual([r['kind'] for r in rows], ['no_answer'])
        self.assertEqual(rows[0]['asked'], 'what is the meaning of the garage')

    def test_saying_you_cannot_without_the_call_is_still_recorded(self):
        """Device 2026-10-29: Argyle said it could not do it yet and would note it for the
        developer, and no row appeared; it never called report_gap. The words are the signal."""
        res, _ = _route('water the garden', [
            {'tool_calls': [], 'message': "I can't do that yet, but I'll make a note for the developer."}],
            acting_member=PARENT, source='pwa')
        self.assertEqual(res['status'], 'success')
        rows = argyle_gaps.list_gaps()
        self.assertEqual([r['kind'] for r in rows], ['cannot'], rows)
        self.assertEqual(rows[0]['asked'], 'water the garden')
        self.assertIn("can't do that yet", rows[0]['message'])
        self.assertEqual(rows[0]['detail'], 'said without report_gap')
        # When the call WAS made there is one row, from the call, never a second from the words.
        with storage.db_lock:
            storage.argyle_gaps_table.truncate()
        _route('water the garden', [
            {'tool_calls': [{'name': 'report_gap', 'arguments': {'kind': 'cannot', 'what_was_missing': 'no irrigation tool'}}], 'message': ''},
            {'tool_calls': [], 'message': "I can't do that yet; it is noted."}], acting_member=PARENT)
        rows = argyle_gaps.list_gaps()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]['message'], 'no irrigation tool')

    def test_the_ways_argyle_says_it_cannot_all_count_and_plain_answers_never_do(self):
        for said in ("I don't have a tool for that.", "There is no way to water the garden from here.",
                     "I couldn't find a pool heater to control.", "No pool heater was found in Home Assistant.",
                     "That isn't possible yet.", "I've made a note of it.", "I noted that for the developer.",
                     "Sorry, I'm unable to start the car."):
            with storage.db_lock:
                storage.argyle_gaps_table.truncate()
            _route('do the thing', [{'tool_calls': [], 'message': said}], acting_member=PARENT)
            self.assertEqual([r['kind'] for r in argyle_gaps.list_gaps()], ['cannot'], said)
        for said in ('The hall light is on.', 'Lily has soccer at four.', 'Done, the garage is closed.'):
            with storage.db_lock:
                storage.argyle_gaps_table.truncate()
            _route('do the thing', [{'tool_calls': [], 'message': said}], acting_member=PARENT)
            self.assertEqual(argyle_gaps.list_gaps(), [], said)

    def test_claiming_to_remember_without_the_memory_tool_is_a_gap(self):
        """Device 2026-10-29: Argyle said it had remembered and no memory row appeared; the tool
        never ran. The claim leaves a gap row so the lie is visible."""
        _route('remember that I like short answers', [
            {'tool_calls': [], 'message': "Got it, I'll remember that you like short answers."}], acting_member=PARENT)
        rows = argyle_gaps.list_gaps()
        self.assertEqual([(r['kind'], r['tool']) for r in rows], [('unhelpful', 'memory')], rows)
        self.assertEqual(rows[0]['detail'], 'claimed to remember without the memory tool')
        with storage.db_lock:
            storage.argyle_gaps_table.truncate()
        _route('remember that I like short answers', [
            {'tool_calls': [{'name': 'memory', 'arguments': {'action': 'remember', 'text': 'likes short answers'}}], 'message': ''},
            {'tool_calls': [], 'message': 'Remembered: likes short answers.'}], acting_member=PARENT)
        self.assertEqual(argyle_gaps.list_gaps(), [], 'the tool ran; no gap')
        self.assertEqual([m['text'] for m in argyle_memory.list_memories()], ['likes short answers'])

    def test_a_person_notes_a_gap_by_hand_on_the_people_page(self):
        from fastapi.testclient import TestClient
        import main
        parent = {'X-Member-Token': storage.create_member_token('m_mom')}
        kid = {'X-Member-Token': storage.create_member_token('m_lily')}
        with patch.object(storage, 'get_settings', return_value={**storage.get_settings(), 'auth_enforce': True}):
            client = TestClient(main.app)
            self.assertIn(client.post('/api/argyle/gaps', json={'text': 'x'}, headers=kid).status_code, (401, 403))
            r = client.post('/api/argyle/gaps', json={'text': 'It said the doors were locked; the Kia was open.'}, headers=parent)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(client.post('/api/argyle/gaps', json={'text': '  '}, headers=parent).status_code, 400)
        rows = argyle_gaps.list_gaps()
        self.assertEqual((rows[0]['kind'], rows[0]['source'], rows[0]['who_name']), ('wrong', 'page', 'Lorena'))
        self.assertIn('Kia was open', rows[0]['asked'])
        src = open('templates/config.html', encoding='utf-8').read()
        block = src[src.index('<details id="argyle-gaps"'):src.index('<details id="argyle-memory"')]
        self.assertIn("'api/argyle/gaps', {method: 'POST'", block, 'no hand path to note a gap')
        self.assertNotIn("fetch('/api/", block, 'a root-relative URL leaves the add-on under HA ingress (device 2026-10-29)')
        self.assertIn('Could not load the gaps', src, 'a refused list must say so, never read as empty')

    def test_a_turn_with_only_good_results_records_nothing(self):
        _route('find the hall light', [
            {'tool_calls': [{'name': 'house', 'arguments': {'action': 'find', 'query': 'hall light'}}], 'message': ''},
            {'tool_calls': [], 'message': 'No such light.'}], acting_member=PARENT)
        self.assertEqual(argyle_gaps.list_gaps('all'), [])
        # A tool called with arguments it cannot use IS a gap: the model misused it, or the
        # tool should have coped ('what is on the calendar' with no dates, live 2026-10-29).
        _route('what is on the calendar', [
            {'tool_calls': [{'name': 'get_calendar_events', 'arguments': {}}], 'message': ''},
            {'tool_calls': [], 'message': 'Nothing today.'}], acting_member=PARENT)
        self.assertEqual([r['tool'] for r in argyle_gaps.list_gaps()], ['get_calendar_events'])

    # --- the model's own note ----------------------------------------------------------
    def test_report_gap_carries_the_persons_words_and_the_last_answer_from_the_router(self):
        """The model says what was missing; the router says what was asked, where, by whom and
        what Argyle had just said. The model's own 'asked' is never trusted."""
        history = [{'role': 'user', 'content': 'are all the doors locked'},
                   {'role': 'assistant', 'content': 'Yes, all the doors are locked.'}]
        res, seen = _route("that's wrong, the kia was unlocked", [
            {'tool_calls': [{'name': 'report_gap', 'arguments': {
                'kind': 'wrong', 'what_was_asked': 'MODEL SAID THIS', 'asked': 'MODEL SAID THIS',
                'what_was_missing': 'answered yes without reading every lock'}}], 'message': ''},
            {'tool_calls': [], 'message': 'Noted.'}], acting_member=PARENT, history=history, source='pwa')
        rows = argyle_gaps.list_gaps()
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        self.assertEqual(row['kind'], 'wrong')
        self.assertEqual(row['asked'], "that's wrong, the kia was unlocked")
        self.assertEqual(row['prior'], 'Yes, all the doors are locked.')
        self.assertEqual(row['message'], 'answered yes without reading every lock')
        self.assertEqual((row['source'], row['who_name']), ('pwa', 'Lorena'))
        self.assertIn("report_gap(kind='cannot')", seen['systems'][0],
                      'the prompt never tells the model to note a gap before saying it cannot')
        self.assertIn("report_gap(kind='wrong')", seen['systems'][0])

    def test_a_cannot_gap_keeps_what_was_tried_and_the_export_shows_it(self):
        """Solve-it rule (2026-12-08): a give-up says what the model tried, so the developer
        sees whether the data was missing or the model never looked."""
        res, seen = _route('navigate to the practice', [
            {'tool_calls': [{'name': 'report_gap', 'arguments': {
                'kind': 'cannot', 'what_was_missing': 'no way to open maps',
                'tried': 'get_calendar_events  found the practice at the meadow'}}], 'message': ''},
            {'tool_calls': [], 'message': 'I cannot open maps yet; it is noted.'}], acting_member=PARENT, source='pwa')
        row = argyle_gaps.list_gaps()[0]
        self.assertEqual(row['tried'], 'get_calendar_events found the practice at the meadow')
        self.assertIn('tried: get_calendar_events', argyle_gaps.report_markdown())
        again = argyle_gaps.report(kind='cannot', asked='navigate to the practice', what_was_missing='no way to open maps',
                                   tried='read the schedule again')
        self.assertEqual((again['gap']['count'], again['gap']['tried']), (2, 'read the schedule again'))
        system = seen['systems'][0]
        self.assertIn('SOLVE IT BEFORE YOU SAY NO', system)
        self.assertNotIn('WHEN YOU CANNOT', system, 'the old give-up rule is gone')
        self.assertIn('never ask for either', system)
        schema = next(t for t in agent_tools_v2.get_available_tools() if t['name'] == 'report_gap')
        self.assertIn('tried', schema['parameters']['properties'])

    def test_a_message_from_the_chat_is_from_the_speaker_when_the_model_leaves_it_out(self):
        """Eval 2026-12-08: the lite model sent no from_member and asked a signed-in parent
        "who is this from?". The router knows; it fills it in."""
        calls = []
        orig = agent_tools_v2.send_direct_message
        agent_tools_v2.send_direct_message = lambda *a, **kw: (calls.append(kw) or
                                                               {'status': 'success', 'message': 'Sent.'})
        try:
            _route('text Jordan I am running late', [
                {'tool_calls': [{'name': 'send_direct_message', 'arguments': {
                    'recipient_name': 'Jordan', 'message_text': 'Running late'}}], 'message': ''},
                {'tool_calls': [], 'message': 'Sent.'}], acting_member=PARENT, source='family')
            _route('text Jordan I am running late', [
                {'tool_calls': [{'name': 'send_direct_message', 'arguments': {
                    'recipient_name': 'Jordan', 'message_text': 'Late', 'from_member': 'Avery'}}], 'message': ''},
                {'tool_calls': [], 'message': 'Sent.'}], source='admin')
        finally:
            agent_tools_v2.send_direct_message = orig
        self.assertEqual(calls[0]['from_member'], PARENT['name'])
        self.assertEqual(calls[1]['from_member'], 'Avery', 'an explicit sender still passes through')

    def test_a_report_gap_turn_with_no_closing_line_never_shows_the_model_instruction(self):
        """Device 2026-11-28: the model called report_gap and wrote no closing line, so the
        router showed the tool's message, which was an instruction to the model."""
        for kind in ('cannot', 'wrong'):
            with storage.db_lock:
                storage.argyle_gaps_table.truncate()
            res, seen = _route('can you build a board with all the options', [
                {'tool_calls': [{'name': 'report_gap', 'arguments': {
                    'kind': kind, 'what_was_missing': 'tool to generate presentation boards from project items'}}], 'message': ''},
                {'tool_calls': [], 'message': ''}], acting_member=PARENT, source='pwa')
            reply = res['message']
            for leak in ('Tell the person', 'Answer again from the tools', 'tool to generate'):
                self.assertNotIn(leak, reply, (kind, reply))
            self.assertIn("noted" if kind == 'cannot' else 'wrong', reply.lower(), (kind, reply))
            self.assertIn('Tell the person' if kind == 'cannot' else 'Answer again', ' '.join(seen['prompts']),
                          'the model still reads its instruction in the tool result')
            self.assertEqual(len(argyle_gaps.list_gaps()), 1, kind)

    def test_report_gap_is_declared_once_and_reaches_voice(self):
        tools = [t for t in agent_tools_v2.get_available_tools() if t['name'] == 'report_gap']
        self.assertEqual(len(tools), 1)
        self.assertIn('before', tools[0]['description'].lower())
        self.assertNotIn('asked', tools[0]['parameters']['properties'], 'the person\'s words are the router\'s to give')
        res = agent_tools_v2.execute_tool('report_gap', {'kind': 'cannot', 'what_was_asked': 'water the garden',
                                                         'what_was_missing': 'no irrigation tool'}, actor=KID)
        self.assertEqual(res['status'], 'success', res)
        self.assertIn('cannot do that yet', res['message'])
        self.assertEqual(argyle_gaps.list_gaps()[0]['who_name'], 'Lily', 'a kid hitting a wall is still a gap')
        from services import voice_tools
        self.assertIn('report_gap', voice_tools.TOOLS)
        ctx = types.SimpleNamespace(level='unknown', member=lambda: None, verified_member=lambda: None,
                                    ha_instance_id='', service_revision='', provenance=lambda: {})
        res = voice_tools.dispatch('report_gap', {'kind': 'cannot', 'what_was_missing': 'cannot start the car',
                                                  'asked': 'start my car'}, ctx)
        self.assertEqual(res['status'], 'success', res)
        self.assertEqual(argyle_gaps.list_gaps()[0]['source'], 'voice')

    # --- a correction the family made by hand ---------------------------------------------
    def test_a_vocabulary_memory_is_a_gap_the_family_closed(self):
        self.stub(ha_api, 'get_states', lambda ttl=5: [{'entity_id': 'lock.a', 'state': 'locked', 'attributes': {}}])
        res = argyle_memory.remember(kind='vocabulary', phrase='the beach doors', text='the beach apartment locks',
                                     entity_ids=['lock.a'], acting_member=PARENT, source='voice')
        self.assertEqual(res['status'], 'success', res)
        rows = argyle_gaps.list_gaps()
        self.assertEqual([r['kind'] for r in rows], ['taught'])
        self.assertIn('the beach doors', rows[0]['asked'])
        self.assertEqual(rows[0]['source'], 'voice')

    # --- the page and the note ----------------------------------------------------------------
    def test_the_people_page_lists_marks_fixed_and_exports_as_a_parent_only(self):
        argyle_gaps.record('cannot', asked='water the garden', source='chat', acting_member=PARENT,
                           message='no irrigation tool')
        gid = argyle_gaps.list_gaps()[0]['id']
        from fastapi.testclient import TestClient
        import main
        parent = {'X-Member-Token': storage.create_member_token('m_mom')}
        kid = {'X-Member-Token': storage.create_member_token('m_lily')}
        with patch.object(storage, 'get_settings', return_value={**storage.get_settings(), 'auth_enforce': True}):
            client = TestClient(main.app)
            r = client.get('/api/argyle/gaps', headers=parent)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual([g['asked'] for g in r.json()['gaps']], ['water the garden'])
            self.assertIn(r.status_code, (200,))
            self.assertIn(client.get('/api/argyle/gaps', headers=kid).status_code, (401, 403))
            r = client.get('/api/argyle/gaps.md', headers=parent)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertIn('water the garden', r.text)
            self.assertIn('no irrigation tool', r.text)
            self.assertIn(client.get('/api/argyle/gaps.md', headers=kid).status_code, (401, 403))
            r = client.post(f'/api/argyle/gaps/{gid}/status', json={'status': 'fixed', 'version': '2.499.721'}, headers=kid)
            self.assertIn(r.status_code, (401, 403))
            r = client.post(f'/api/argyle/gaps/{gid}/status', json={'status': 'fixed', 'version': '2.499.721'}, headers=parent)
            self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(argyle_gaps.list_gaps('fixed')[0]['fixed_version'], '2.499.721')
        src = open('templates/config.html', encoding='utf-8').read()
        self.assertIn("'api/argyle/gaps", src, 'no hand path on the People page')
        block = src[src.index('<details id="argyle-gaps"'):src.index('<details id="argyle-memory"')]
        self.assertNotIn('confirm(', block.replace('promptConfirm(', ''), 'browser dialogs are banned')
        self.assertNotIn('prompt(', block.replace('promptInput(', '').replace('promptConfirm(', ''))


if __name__ == '__main__':
    unittest.main()
