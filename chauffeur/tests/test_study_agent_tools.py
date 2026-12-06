"""Role-aware Argyle study tools, exercising registration and dispatch."""
from unittest import mock
from contextlib import ExitStack
from test_study_routes import seed, SECRET, summary_fixture, pool_fixture
from harness import check
from services import storage, study_aids as sa, study_store as ss, agent_tools_v2 as tools


def scenario_summary_cost_and_parity():
    units = summary_fixture()
    expected = {u['id']: sa.progress('student', u['id']) for u in units}
    fronts = [c['front'] for c in sa.todays_cards('student', limit=1000) if c['unit_id'] == units[0]['id']]
    actor = storage.get_member('student')
    with ExitStack() as stack:
        calls = {name: stack.enter_context(mock.patch.object(ss, name, wraps=getattr(ss, name)))
                 for name in ('list_reviews', 'list_materials', 'list_cards', 'get_test_units')}
        tasks = stack.enter_context(mock.patch.object(storage, 'get_kid_tasks', wraps=storage.get_kid_tasks))
        r = tools.execute_tool('get_study_units', {}, actor=actor)
        for counts in expected.values():
            check(f"{counts['known']} known, {counts['learning']} learning, {counts['not_started']} not started ({counts['total']} total)" in r['message'], 'tool progress parity')
        check('Canvas test' in r['message'], 'tool uses earliest matched test')
        check(calls['list_reviews'].call_count == 1, 'tool reads reviews once')
        check(tasks.call_count == 1 and calls['get_test_units'].call_count == 2, 'tool resolves test links once')
        for name in ('list_materials', 'list_cards'):
            check([c.args[0] for c in calls[name].call_args_list] == [u['id'] for u in units], 'tool reads each unit once: ' + name)
    with mock.patch.object(ss, 'list_materials', wraps=ss.list_materials) as materials, mock.patch.object(ss, 'list_cards', wraps=ss.list_cards) as cards:
        r = tools.execute_tool('get_study_aids', {'unit_name': 'Cells'}, actor=actor)
        check(all(front in r['message'] for front in fronts) and 'Reviewed later?' not in r['message'] and 'Coming up?' not in r['message'], 'tool due fronts match service')
        check(materials.call_count == cards.call_count == 1, 'aids read only the selected unit once')


def scenario_blank_and_ambiguous_inputs():
    u, m, card, test, other = seed()
    single = ss.create_unit('student', 'math', 'Single')
    ss.add_scan_material(single['id'], 'student', 'Only material', 'Lesson')
    actor = storage.get_member('student')
    for blank in ('', '   '):
        r = tools.execute_tool('set_taught_line', {'unit_name': 'Single', 'up_to': blank}, actor=actor)
        check(r == {'status': 'error', 'message': 'Say which material you covered up to, or clear.'}, 'blank boundary refused')
        check(ss.get_unit(single['id'])['hand_line'] is None, 'blank does not mutate')
    storage.ensure_school_class('student', 'math', 'Math')
    r = tools.execute_tool('get_study_units', {'class_name': '   '}, actor=actor)
    check(r['status'] == 'success' and 'Cells' in r['message'] and 'Single' in r['message'], 'blank class omitted')
    r = tools.execute_tool('get_study_aids', {'unit_name': 'Cells', 'test_name': '   '}, actor=actor)
    check(r['status'] == 'success' and 'A lesson' in r['message'], 'blank test omitted')
    ss.update_unit(other['id'], {'name': 'Cells'})
    storage.add_kid_task(dict(id='sibling-exam', member_id='sibling', title='Cell test', kind='test', status='open'))
    for name, args in [('get_study_aids', {'unit_name': 'Cells'}),
                       ('get_study_aids', {'test_name': 'Cell test'}),
                       ('set_taught_line', {'unit_name': 'Cells', 'up_to': 'clear'}),
                       ('make_practice_test', {'test_name': 'Cell test'})]:
        r = tools.execute_tool(name, args, actor=storage.get_member('parent'))
        check(r['status'] == 'error' and 'Student: ' in r['message'] and 'Sibling: ' in r['message'], 'ambiguity names each child: ' + name)


def scenario_tools():
    u, m, card, test, other = seed()
    names = ['get_study_units', 'get_study_aids', 'make_practice_test', 'set_taught_line']
    schemas = {t['name'] for t in tools.get_available_tools()}
    with mock.patch.object(sa, 'draw_practice_test', return_value={'status': 'waiting'}) as draw:
        for name in names:
            check(name in schemas and name in tools.TOOL_SCHEMAS and name in tools.TOOL_HANDLERS, 'registered ' + name)
            for actor in ['student', 'parent', 'helper']:
                args = dict(member_name='Student', unit_name='cells', test_name='cell test', up_to='cell lesson')
                r = tools.execute_tool(name, args, actor=storage.get_member(actor))
                check(SECRET not in r['message'], 'never answers')
                check((r['status'] == 'error') == (actor == 'helper'), f'{name} {actor}: {r}')
            r = tools.execute_tool(name, dict(member_name='Sibling', unit_name='Other', up_to='clear'), actor=storage.get_member('student'))
            check(r['status'] == 'error', 'child cannot cross identity')
        check(draw.call_args.args == ('exam', 'student'), 'draw called with task and student member')
    check(ss.get_unit(u['id'])['hand_line'] == m['position'], 'title sets position')
    parent = storage.get_member('parent')
    all_units = tools.execute_tool('get_study_units', {}, actor=parent)
    check('Cells' in all_units['message'] and 'Other' in all_units['message'], 'parent sees every child')
    filtered = tools.execute_tool('get_study_units', {'class_name': 'sCiEnCe'}, actor=parent)
    check('Cells' in filtered['message'] and 'Other' not in filtered['message'], 'class names matched across children')
    for result, words in [(test, 'ready'), ({'status': 'no key'}, 'provider key'), ({'status': 'none'}, 'no taught material')]:
        with mock.patch.object(sa, 'draw_or_build', return_value=result):
            reply = tools.execute_tool('make_practice_test', {'test_name': 'cell test'}, actor=storage.get_member('student'))
            check(words in reply['message'] and SECRET not in reply['message'], 'plain draw outcome without answers')
    pending = ss.upsert_canvas_material(u['id'], 'student', '3', type='Page', title='Coming soon',
        position=3, text='Future text', canvas_updated=None, readable=True)[0]
    ss.add_section(u['id'], 'Future section', ['Future bullet'], [pending['id']])
    ss.add_card(u['id'], pending['id'], 'Future front', {'kind': 'term', 'correct': SECRET})
    sheet = tools.execute_tool('get_study_aids', {'unit_name': 'cells'}, actor=storage.get_member('student'))
    check('A lesson' in sheet['message'] and 'Name the cell?' in sheet['message'], 'taught sheet and due fronts')
    check('Future' not in sheet['message'] and SECRET not in sheet['message'], 'coming up and answers absent')
    r = tools.execute_tool('set_taught_line', {'up_to': 'clear', 'unit_name': 'cells'}, actor=storage.get_member('student'))
    check(r['status'] == 'success' and ss.get_unit(u['id'])['hand_line'] is None, 'clear')
    r = tools.execute_tool('get_study_aids', {'test_name': 'cell test'}, actor=storage.get_member('student'))
    check('Name it?' in r['message'] and SECRET not in r['message'], 'question prompts only')
    ss.create_unit('student', 'science', 'Cells two')
    r = tools.execute_tool('set_taught_line', {'unit_name': 'cell', 'up_to': 'clear'}, actor=storage.get_member('student'))
    check('Which' in r['message'] and 'Cells two' in r['message'], 'ambiguity asks')


def scenario_router_dispatch():
    from services import agent_router, ha_api
    seed()
    with ExitStack() as stack:
        for name, result in [('get_states', []), ('get_entity_registry', []), ('get_area_map', []),
                             ('get_device_registry', []), ('get_exposed', {})]:
            stack.enter_context(mock.patch.object(ha_api, name, return_value=result))
        stack.enter_context(mock.patch.object(sa, 'draw_practice_test', return_value={'status': 'waiting'}))
        stack.enter_context(mock.patch('services.model_pools.call_pool_json', side_effect=AssertionError('Live pool')))
        for name in ['get_study_units', 'get_study_aids', 'make_practice_test', 'set_taught_line']:
            reply = {'message': '', 'tool_calls': [{'name': name, 'arguments': {
                'unit_name': 'cells', 'test_name': 'cell test', 'up_to': 'clear'}}]}
            with mock.patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[reply, {'message': '', 'tool_calls': []}]), mock.patch.object(tools, 'execute_tool', wraps=tools.execute_tool) as dispatch:
                result = agent_router.process_agent_request('Study please', source='pwa', acting_member=storage.get_member('student'))
                check(dispatch.call_count == 1 and dispatch.call_args.kwargs['actor']['id'] == 'student', 'router carries actor: ' + name)
                check(result['status'] == 'success' and SECRET not in result['message'], 'router completes: ' + name)
        check({'get_study_units', 'get_study_aids'} <= agent_router.PROPOSE_ONLY_READS, 'reads allowed on proposal rail')
        check(not {'make_practice_test', 'set_taught_line'} & agent_router.PROPOSE_ONLY_READS, 'writes excluded from read rail')


def scenario_coverage_and_draw_tools():
    u, m, card, test, other = seed()
    p1 = ss.add_point(u['id'], m['id'], 'Cell parts', 'Nucleus holds DNA.')
    p2 = ss.add_point(u['id'], m['id'], 'Energy', 'Mitochondria make ATP.')
    ss.add_section(u['id'], 'Cell parts', ['Nucleus holds DNA.'], [m['id']],
                   topic='Cell parts', bullet_points=[[p1['id']]])
    ss.add_card(u['id'], m['id'], 'Holds DNA?', {'kind': 'term', 'correct': SECRET}, point_id=p1['id'])
    ss.add_question(u['id'], p1['id'], m['id'], 'recall', 'What holds DNA?', {'kind': 'term', 'correct': SECRET})
    ss.add_question(u['id'], p2['id'], m['id'], 'why', 'Why do cells need mitochondria?',
                    {'kind': 'term', 'correct': SECRET})
    student = storage.get_member('student')
    parent = storage.get_member('parent')
    helper = storage.get_member('helper')
    aids = tools.execute_tool('get_study_aids', {'unit_name': 'Cells'}, actor=student)
    check(aids['status'] == 'success' and SECRET not in aids['message'], 'aids ok without answers')
    check(aids.get('coverage') == sa.coverage(u['id']), 'get_study_aids includes coverage dict')
    check('Cell parts' in aids['message'] and 'Energy' in aids['message'], 'topics in message')
    check('2 points' in aids['message'] and '1 covered' in aids['message'], 'coverage counts in message')
    with mock.patch('services.model_pools.call_pool_json', side_effect=AssertionError('Live pool')):
        made = tools.execute_tool('make_practice_test', {'test_name': 'Cell test'}, actor=student)
        check(made['status'] == 'success' and made.get('draw') is True and made.get('test_id'), 'returns a draw')
        check(SECRET not in made['message'] and 'Cell parts' in made['message'] and 'Energy' in made['message'],
              'draw message names topics without answers')
        saved = ss.get_test(made['test_id'])
        check(saved and saved.get('draw') is True and saved.get('member_id') == 'student' and len(saved['questions']) == 2,
              'draw persisted for student')
        made_parent = tools.execute_tool('make_practice_test', {'member_name': 'Student', 'test_name': 'Cell test'}, actor=parent)
        check(made_parent['status'] == 'success' and made_parent.get('draw') is True, 'parent draws for child')
        denied = tools.execute_tool('make_practice_test', {'member_name': 'Student', 'test_name': 'Cell test'}, actor=helper)
        check(denied['status'] == 'error', 'helper still refused')
    test_aids = tools.execute_tool('get_study_aids', {'test_name': 'Cell test'}, actor=student)
    check(test_aids['status'] == 'success' and test_aids.get('covers')
          and 'Cell parts' in test_aids['message'] and 'What holds DNA?' in test_aids['message']
          and SECRET not in test_aids['message'], 'test aids include drawn topics and prompts without answers')


def scenario_empty_pool_builds_for_argyle():
    u, m, *_ = seed()
    sa.set_test_units('exam', [u['id']])
    def build(uid, *, foreground):
        check(uid == u['id'] and foreground, 'Argyle builds linked unit in foreground')
        p = ss.add_point(uid, m['id'], 'Cells', 'Cells have membranes.')
        ss.add_question(uid, p['id'], m['id'], 'recall', 'What surrounds cells?',
                        {'kind': 'term', 'correct': SECRET})
        return {'status': 'updated'}
    with mock.patch.object(sa, 'update_unit', side_effect=build) as upd:
        reply = tools.execute_tool('make_practice_test', {'test_name': 'Cell test'},
                                   actor=storage.get_member('student'))
    check(upd.call_count == 1 and reply.get('test_id') and reply.get('draw'),
          'Argyle builds empty pool and returns a drawn test')
    check('ready' in reply['message'] and SECRET not in reply['message'], 'ready reply keeps answers private')
    with mock.patch.object(sa, 'draw_or_build', return_value={
            'status': 'waiting', 'message': 'Building the question pool from the unit. Try again in a minute.'}):
        reply = tools.execute_tool('make_practice_test', {'test_name': 'Cell test'},
                                   actor=storage.get_member('student'))
    check(reply['message'] == 'Building the question pool from the unit. Try again in a minute.',
          'Argyle uses the honest service waiting message')


def scenario_empty_pool_wait_messages_for_argyle():
    from services import model_pools
    for reply in (RuntimeError('wire failure'), {'deferred': True, 'retry_at': '2099-01-01T00:00:00Z'}):
        seed()
        with mock.patch.object(model_pools, 'credentials', return_value=('test-model', 'test-provider-key')), \
                mock.patch.object(model_pools, 'call_pool_json', side_effect=reply if isinstance(reply, Exception) else None,
                                  return_value=reply) as pool:
            result = tools.execute_tool('make_practice_test', {'test_name': 'Cell test'},
                                        actor=storage.get_member('student'))
        expected = ('Building the question pool from the unit. Try again in a minute.'
                    if isinstance(reply, Exception) else 'The AI provider is busy.')
        check(pool.call_count == 1 and result['message'] == expected,
              'Argyle passes the real foreground service wait message through')


def scenario_test_eve_tools():
    from services import agent_router, voice_tools
    pool_fixture(6)
    for name in ('study_test_eve', 'send_short_review'):
        check(name in tools.TOOL_HANDLERS and name in tools.TOOL_SCHEMAS and name in voice_tools.PRIVATE, 'registered private tool')
        for actor in ('parent', 'student', 'helper'):
            with mock.patch.object(tools, '_post_chat_message', return_value={'id': 'sent'}), \
                    mock.patch('services.model_pools.call_pool_json', side_effect=AssertionError('No AI')):
                result = tools.execute_tool(name, {'member_name': 'Student', 'test_name': 'Cell test'}, actor=storage.get_member(actor))
            check((result['status'] == 'error') == (actor == 'helper'), 'tool role permission')
            check(SECRET not in str(result), 'tool never gives answers')
        result = tools.execute_tool(name, {'member_name': 'Sibling', 'test_name': 'Other'}, actor=storage.get_member('student'))
        check(result['status'] == 'error', 'kid scope tool refusal')
    check('study_test_eve' in agent_router.PROPOSE_ONLY_READS and 'send_short_review' not in agent_router.PROPOSE_ONLY_READS, 'read rail classification')
    read = tools.execute_tool('study_test_eve', {'days': 7}, actor=storage.get_member('parent'))
    check(read['rows'][0]['task_id'] == 'exam' and read['lines'], 'read uses shared builder')
    from services import ha_api
    with ExitStack() as stack:
        for method, result in [('get_states', []), ('get_entity_registry', []), ('get_area_map', []),
                               ('get_device_registry', []), ('get_exposed', {})]:
            stack.enter_context(mock.patch.object(ha_api, method, return_value=result))
        stack.enter_context(mock.patch('services.model_pools.call_pool_json', side_effect=AssertionError('No AI')))
        for name in ('study_test_eve', 'send_short_review'):
            reply = {'message': '', 'tool_calls': [{'name': name, 'arguments': {'test_name': 'Cell test'}}]}
            with mock.patch.object(agent_router, 'call_gemma_with_fallback', return_value=reply), \
                    mock.patch.object(tools, 'execute_tool', wraps=tools.execute_tool) as dispatch:
                result = agent_router.process_agent_request('Study please', source='pwa', acting_member=storage.get_member('student'))
                check(dispatch.call_count == 1 and dispatch.call_args.kwargs['actor']['id'] == 'student', 'router carries actor for new tool')
                check(result['status'] == 'success' and SECRET not in str(result), 'router completes private study tool')


if __name__ == '__main__':
    scenario_test_eve_tools()
    scenario_empty_pool_wait_messages_for_argyle()
    scenario_empty_pool_builds_for_argyle()
    scenario_summary_cost_and_parity()
    scenario_blank_and_ambiguous_inputs()
    scenario_tools()
    scenario_router_dispatch()
    scenario_coverage_and_draw_tools()
    print('PASS study tools contract')
