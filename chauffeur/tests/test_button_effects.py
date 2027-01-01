"""Action words are tied to the current targets, never an insight's prose."""
from unittest.mock import patch
from harness import check
from services import storage, situations, mind, chat_actions, coverage_options, agent_tools_v2, asks
import json
import subprocess
from pathlib import Path

PERSON = {'id': 'dana', 'name': 'Dana', 'driver_id': 'driver', 'role': 'adult'}
ACTOR = {'id': 'jordan', 'name': 'Jordan', 'role': 'parent'}
EVENT = {'id': 'one', 'title': 'Soccer', 'start': '2027-01-07T16:00:00'}


def scenario_moves():
    with (patch.object(storage, 'get_all_members', return_value=[PERSON, ACTOR]),
          patch.object(coverage_options, 'rota', return_value=[{'driver_id': 'driver', 'member_id': 'dana', 'name': 'Dana'}]),
          patch.object(situations.access, 'cached_schedule', return_value={'events': [EVENT]})):
        for kind in ('assign', 'ask', 'message', 'plan'):
            move = mind.resolve_move({'type': kind, 'person': 'dana', 'event': mind.ref('e', 'one'),
                                      'request': 'take Thursday Soccer', 'text': 'Hello'}, [EVENT], [PERSON], coverage_options.rota())
            row = {'move': move, 'approach': 'Model prose must not label a button'}
            opts = situations._options_insight(row)
            check(opts[0]['verb'] == kind, str(opts))
            check(bool(opts[0]['effect']), 'effect supplied')
            check('Model prose' not in opts[0]['label'], 'deterministic label')
            if kind == 'assign':
                check(opts[0]['label'] == 'Assign Dana to Thursday Soccer', str(opts[0]))
                check(opts[1]['payload']['unlocks']['payload']['event_id'] == 'one', 'ask binds exact event')
                with patch.object(agent_tools_v2, 'assign_driver_to_event', return_value={'status': 'success'}) as run:
                    with patch.object(storage, 'update_mind_insight'):
                        situations._run('insight', 'i', 'assign', opts[0]['payload'], ACTOR, row)
                    check(run.call_args.args[:2] == ('one', 'driver'), 'exact assignment')
                with patch.object(coverage_options, 'rota', return_value=[]):
                    check(situations._options_insight(row)[0]['verb'] == 'plan', 'disabled driver removed')
                with patch.object(situations.access, 'cached_schedule', return_value={'events': [dict(EVENT, start='2027-01-08T16:00:00')]}):
                    check(situations._options_insight(row)[0]['verb'] == 'plan', 'moved event removed')
        for action in chat_actions.ADMIN_ACTIONS:
            words = chat_actions.describe_proposal(action, {})
            check(words['label'] and words['effect'], action)
            check('None' not in str(words) and '{' not in words['label'], action)


def scenario_execution_and_staleness():
    storage.members_table.truncate()
    storage.mind_insights_table.truncate()
    for person in (PERSON, ACTOR):
        storage.add_member(person)
    move = {'type': 'assign', 'person_id': 'dana', 'driver_id': 'driver',
            'event_id': 'one', 'event_start': EVENT['start']}
    iid = storage.add_mind_insight({'line': 'A ride', 'slug': 'ride', 'identity': 'ride:1', 'move': move})
    with (patch.object(coverage_options, 'rota', return_value=[{'driver_id': 'driver', 'member_id': 'dana', 'name': 'Dana'}]),
          patch.object(situations.access, 'cached_schedule', return_value={'events': [EVENT, dict(EVENT, id='two')]}),
          patch.object(situations, 'request_refresh')):
        option = situations.view('insight', iid, ACTOR)['next_step']
        with patch.object(storage, 'add_override') as write:
            res = situations.act('insight', iid, 'assign', option['id'], actor=ACTOR)
            check(res['status'] == 'success' and res['schedule_dirty'], str(res))
            check(write.call_args.args[0]['event_id'] == 'one', 'same name does not select second event')
        storage.update_mind_insight(iid, {'state': 'active', 'move': dict(move, type='message', text='Hi')})
        with patch.object(agent_tools_v2, 'assign_driver_to_event') as run:
            check(situations.act('insight', iid, 'assign', option['id'], actor=ACTOR)['status'] == 'refused', 'changed move refused')
            check(not run.called, 'stale action never runs')
        message = situations.view('insight', iid, ACTOR)['next_step']
        check(message['label'] == 'Message Dana', 'redraw shows new words')
        with patch.object(agent_tools_v2, '_post_chat_message', return_value={'id': 'stored'}) as post:
            check(situations.act('insight', iid, 'message', message['id'], {'text': '  '}, ACTOR)['status'] == 'refused', 'blank refused')
            for role in ('child', 'helper', 'guest'):
                check(situations.act('insight', iid, 'message', message['id'], {'text': 'Hi'}, dict(ACTOR, role=role))['status'] == 'refused', role)
            check(not post.called, 'refusals send nothing')
            res = situations.act('insight', iid, 'message', message['id'], {'text': ' Edited words '}, ACTOR)
            check(res['status'] == 'success', str(res))
            check(post.call_args.args[1]['id'] == 'jordan' and post.call_args.args[2] == 'Edited words', 'sender and edited text')
            check(set(post.call_args.args[0]['member_ids']) == {'jordan', 'dana'}, 'right recipient')
            situations.act('insight', iid, 'message', message['id'], {'text': 'again'}, ACTOR)
            check(post.call_count == 1, 'duplicate tap sends once')
        pid = storage.add_action_proposal({'action_type': 'create_event', 'payload': {'title': 'Picnic'}})
        step = {'id': 's', 'kind': 'tool', 'text': 'Add the picnic', 'status': 'open', 'proposal_json': {'proposal_id': pid}}
        storage.update_mind_insight(iid, {'state': 'in_hand', 'plan_json': {'steps': [step]}})
        old = situations.view('insight', iid, ACTOR)['next_step']
        new_pid = storage.add_action_proposal({'action_type': 'add_errand', 'payload': {'title': 'Snacks'}})
        step['proposal_json']['proposal_id'] = new_pid
        storage.update_mind_insight(iid, {'plan_json': {'steps': [step]}})
        with patch.object(chat_actions, 'act_on_proposal') as run:
            check(situations.act('insight', iid, 'do', old['id'], actor=ACTOR)['status'] == 'refused', 'rebound step refused')
            check(not run.called, 'new proposal never approved by old tap')
        for moved in (True, False):
            with (patch.object(storage, 'add_override') as write,
                  patch.object(coverage_options, 'rota', return_value=[] if not moved else [{'driver_id': 'driver'}]),
                  patch.object(situations.access, 'cached_schedule', return_value={'events': [dict(EVENT, start='2027-01-08T16:00:00')] if moved else [EVENT]})):
                check(agent_tools_v2.assign_driver_to_event('one', 'driver', EVENT['start'])['status'] == 'error', 'execution validates time and rota')
                check(not write.called, 'no stale override')


def scenario_drive_yes():
    with (patch.object(coverage_options, 'rota', return_value=[{'driver_id': 'driver', 'name': 'Dana'}]),
          patch.object(situations.access, 'cached_schedule', return_value={'events': [EVENT, dict(EVENT, id='two')]}),
          patch.object(storage, 'add_override') as write):
        ask = {'id': 'a', 'asked_by': 'jordan', 'unlocks': {'action_type': 'reassign_driver',
               'payload': {'event_id': 'one', 'driver_id': 'driver', 'event_start': EVENT['start']}}}
        asks._effect(ask)
        check(write.call_args.args[0]['event_id'] == 'one', 'yes assigns exact occurrence')
        write.reset_mock()
        with patch.object(situations.access, 'cached_schedule', return_value={'events': [dict(EVENT, start='2027-01-08T16:00:00')]}):
            try:
                asks._effect(ask)
                check(False, 'moved event must fail')
            except RuntimeError:
                pass
        check(not write.called, 'moved occurrence never assigned')


def scenario_ask_ledger_and_targets():
    with (patch.object(coverage_options, 'rota', return_value=[{'driver_id': 'driver', 'member_id': 'dana', 'name': 'Dana'}]),
          patch.object(situations.access, 'cached_schedule', return_value={'events': [EVENT]}),
          patch.object(situations, 'request_refresh'), patch.object(asks, '_touch'),
          patch.object(agent_tools_v2, '_post_chat_message', return_value={'id': 'demo-message'}), patch.object(storage, 'add_override') as write):
        move = {'type': 'ask', 'person_id': 'dana', 'driver_id': 'driver',
                'event_id': 'one', 'event_start': EVENT['start'], 'request': 'drive Soccer'}
        row = {'move': move}
        option = situations._options_insight(row)[0]
        for moved in (False, True):
            storage.asks_table.truncate()
            p = option['payload']
            result = asks.create('insight', None, p['to'], p['what'], 'chauffeur', 'jordan',
                                 unlocks=p['unlocks'], draft_mode='template')
            check(result['status'] == 'success', str(result))
            with patch.object(situations.access, 'cached_schedule', return_value={'events': [dict(EVENT, start='2027-01-08T16:00:00') if moved else EVENT]}):
                answer = asks.answer(result['ask']['id'], 'yes', PERSON)
            check(answer['outcome'] == ('stale' if moved else 'applied'), str(answer))
        check(write.call_count == 1 and write.call_args.args[0]['event_id'] == 'one', 'yes applies exactly once; moved yes is stale')
        row['move']['request'] = 'bring snacks'
        check(situations._options_insight(row)[0]['payload']['unlocks'] is None, 'non-driving request has no assignment')
    for target in (dict(PERSON, system=True), dict(PERSON, status='archived'), dict(PERSON, status='disabled'), ACTOR):
        with patch.object(storage, 'get_member', return_value=target), patch.object(agent_tools_v2, '_post_chat_message') as post:
            check(asks.tell(target['id'], 'Hi', ACTOR)['status'] == 'refused', 'unavailable or self target refused')
            check(not post.called, 'no post for refused target')


def scenario_discuss_endpoint():
    import main
    from fastapi import HTTPException
    from services import triage, access
    iid = storage.add_mind_insight({'line': 'Discuss a ride', 'slug': 'discuss', 'identity': 'discuss:1'})
    before = storage.get_mind_insight(iid)
    with (patch.object(main, '_piece_viewer', return_value=ACTOR),
          patch.object(triage, 'set_focus') as focus):
        result = main.situations_act('insight', iid, {'verb': 'discuss', 'option_id': 'discuss'})
        check(result['open']['kind'] == 'argyle', str(result))
        check(focus.call_args.args == ('channel:' + result['open']['channel_id'], 'insight', iid, 'Discuss a ride'), 'focus set')
        check(storage.get_mind_insight(iid) == before, 'discuss leaves the entire row untouched')
    with patch.object(main, '_piece_viewer', return_value=access.HOUSE):
        try:
            main.situations_act('insight', iid, {'verb': 'discuss'})
            check(False, 'admin stand-in refused')
        except HTTPException as exc:
            check(exc.status_code == 403, 'admin gets 403')


def scenario_words_in_chat_never_send_a_message():
    for verb in ('message', 'discuss'):
        with patch.object(agent_tools_v2, '_post_chat_message') as post:
            res = agent_tools_v2.act_on_situation(ref='x', verb=verb, text='Hi', acting_member=ACTOR)
            check(res['status'] == 'error' and not post.called, str(res))


def scenario_a_message_that_fails_gives_the_insight_back():
    storage.members_table.truncate()
    for person in (PERSON, ACTOR):
        storage.add_member(person)
    iid = storage.add_mind_insight({'line': 'Tell her', 'slug': 'tell', 'identity': 'tell:1',
                                    'move': {'type': 'message', 'person_id': 'dana', 'text': 'Hi'}})
    with patch.object(situations, 'request_refresh'):
        option = situations.view('insight', iid, ACTOR)['next_step']
        check(option['verb'] == 'message', str(option))
        check(all(o['verb'] != 'message' for o in situations.view('insight', iid, dict(PERSON))['options']),
              'nobody is offered a message to themselves')
        with patch.object(agent_tools_v2, '_post_chat_message', side_effect=RuntimeError('down')):
            try:
                situations.act('insight', iid, 'message', option['id'], {'text': 'Hi'}, ACTOR)
            except RuntimeError:
                pass
        check(storage.get_mind_insight(iid)['state'] == 'active', 'not marked handled')
        with patch.object(agent_tools_v2, '_post_chat_message', return_value=None):
            result = situations.act('insight', iid, 'message', option['id'], {'text': 'Hi'}, ACTOR)
            check(result['status'] == 'error', str(result))
        check(storage.get_mind_insight(iid)['state'] == 'active', 'empty store restores insight')


def scenario_a_yes_only_assigns_when_it_was_about_driving():
    for request, yes in (('take Thursday Soccer', True), ('drive Sam to Soccer', False), ('cover the pickup', True),
                         ('take the cake to Soccer', False), ('bring snacks to Soccer', False), ('take photos', False)):
        check(mind.asks_to_drive(request, 'Soccer') is yes, request)


def scenario_a_driver_alert_keeps_every_way_out():
    pid = storage.add_action_proposal({'action_type': 'reassign_driver', 'summary': 'S',
                                       'payload': {'driver_name': 'Dana', 'event_name': 'Soccer'}})
    with (patch.object(situations.access, 'cached_schedule', return_value={'events': [EVENT]}),
          patch.object(coverage_options, 'ladder', return_value={'actions': []})):
        opts = situations._options_finding({'kind': 'unassigned', 'subject_id': 'one', 'proposal_id': pid})
    check(any(o['verb'] == 'ask' for o in opts), 'somebody can still be asked')


def scenario_a_thing_to_talk_over_leads_with_talking():
    opts = situations._options_insight({'move': {'type': 'discuss'}})
    check([o['verb'] for o in opts[:2]] == ['discuss', 'plan'], str(opts))


def scenario_a_dismissed_proposal_is_not_a_dead_end():
    pid = storage.add_action_proposal({'action_type': 'create_event', 'payload': {'title': 'X'}})
    storage.update_action_proposal(pid, {'status': 'dismissed'})
    opts = situations._options_insight({'proposal_json': {'proposal_id': pid}})
    check(opts[0]['verb'] == 'plan', str(opts))
    opts = situations._options_insight({'plan_json': {'steps': [
        {'id': 's', 'kind': 'tool', 'text': 'Add it', 'status': 'open', 'proposal_json': {'proposal_id': pid}}]}})
    check(opts[0]['verb'] == 'prepare' and opts[0]['detail'] == 'Add it', str(opts))


def scenario_cards_and_js():
    for action in chat_actions.ADMIN_ACTIONS:
        pid = storage.add_action_proposal({'action_type': action, 'payload': {'title': '<img onerror=bad>', 'driver_name': 'Dana', 'event_name': 'Soccer'}})
        card = chat_actions.build_card(pid, action, 'Summary', 'proposed')
        check(card['effect'] and card['actions'] and all(a['label'] for a in card['actions']), action)
    script = r'''
const fs = require('fs'), vm = require('vm'), assert = require('assert');
global.window = {}; vm.runInThisContext(fs.readFileSync('static/situations.js', 'utf8'));
const S = window.Situations;
const options = [{id:'message:x',verb:'message',label:'Message <Dana>',effect:'Words <first>',payload:{text:'Hi'}},
 {id:'discuss',verb:'discuss',label:'Talk it over',effect:'Opens a chat.'}];
const s = {kind:'insight',id:'i',options,next_step:options[0],suggestion:'<suggestion>'};
assert(!S.cardHtml(s,{canWrite:true}).includes('Message &lt;Dana&gt;'), 'an admin page has no sender');
const html = S.cardHtml(s,{canWrite:true,memberId:'jordan'});
assert(html.includes('Words &lt;first&gt;')); assert(!html.includes('data-sit-act="discuss"'));
const kept=S.cardHtml({kind:'insight',id:'i',suggestion:'',options:[{id:'assign',verb:'assign',label:'Assign Dana',effect:'Changes the schedule.'}],next_step:{id:'assign'}},{canWrite:true});
assert(kept.includes('Assign Dana') && !kept.includes('Argyle suggests:'));
assert(html.includes('overflow-wrap:anywhere')); assert(html.includes('Argyle suggests: &lt;suggestion&gt;'));
assert(S.cardHtml(s,{canWrite:true,openChat(){}}).includes('data-sit-act="discuss"'));
const ro = S.cardHtml(s,{canWrite:true,memberId:'jordan',readOnly:true}); assert(!ro.includes('<button')); assert(!ro.includes('Words &lt;first&gt;'));
let hits=0; global.fetch=async()=>{hits++;return {ok:false,json:async()=>({detail:'Moved'})}};
global.promptInput=window.promptInput=async()=>null;
(async()=>{await S.act(s,options[0],{});assert.equal(hits,0);
global.promptInput=window.promptInput=async()=> 'Edited';let changed=0;
await S.act(s,options[0],{onChange(){changed++}});assert.equal(hits,1);assert.equal(changed,1);
const source=fs.readFileSync('templates/app.html','utf8');
const start=source.indexOf('        function renderCard('), end=source.indexOf('        function builtMessageCardAllowed',start);
global.mfEscape=x=>String(x??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
global.currentMemberRole=()=> 'parent';vm.runInThisContext(source.slice(start,end));
const rendered=renderCard({kind:'action_proposal',title:'<img>',effect:'<effect>',status:'proposed',actions:[{label:'Add <thing>',act:'approve'}]});
assert(!rendered.includes('<img>'));assert(rendered.includes('&lt;effect&gt;'));assert(rendered.includes('Add &lt;thing&gt;'));
})().catch(e=>{console.error(e);process.exitCode=1});
'''
    result = subprocess.run(['node', '-e', script], capture_output=True, text=True)
    check(result.returncode == 0, result.stdout + result.stderr)


def scenario_review_exact_finding():
    late = dict(EVENT, id='two', start='2027-01-07T18:00:00')
    with (patch.object(situations.access, 'cached_schedule', return_value={'events': [EVENT, late]}),
          patch.object(coverage_options, 'ladder', return_value={'actions': [{'action_type': 'reassign_driver',
               'payload': {'event_name': 'Soccer', 'driver_name': 'Dana', 'target_date': '2027-01-07'}}],
               'driver': {'id': 'driver'}})):
        option = situations._options_finding({'kind': 'unassigned', 'subject_id': 'two'})[0]
        check(option['payload'].get('event_id') == 'two' and option['payload'].get('driver_id') == 'driver', str(option))
        check('6:00 PM Soccer' in option['label'], option['label'])
        with patch.object(storage, 'add_override') as write:
            result = agent_tools_v2.assign_driver_to_event_fuzzy('Soccer', 'Dana', '2027-01-07')
            check(result['status'] == 'error' and not write.called, str(result))
        with (patch.object(storage, 'get_all_drivers', return_value=[{'id': 'driver', 'name': 'Dana'}]),
              patch.object(storage, 'add_override') as write):
            for title in ('Soccer 6 PM', '6:00 PM Soccer'):
                check(agent_tools_v2.assign_driver_to_event_fuzzy(title, 'Dana', '2027-01-07')['status'] == 'success', title)
                check(write.call_args.args[0]['event_id'] == 'two', title)


def scenario_review_proposal_steps():
    pid = storage.add_action_proposal({'action_type': 'create_event', 'summary': 'Picnic at 6 PM in the park',
                                      'payload': {'title': 'Picnic'}})
    step = {'id': 's', 'text': 'Arrange Picnic', 'kind': 'tool', 'status': 'open', 'proposal_json': {'proposal_id': pid}}
    row = {'plan_json': {'steps': [step]}}
    option = situations._options_insight(row)[0]
    check('Arrange Picnic' in option.get('detail', '') and '6 PM' in option.get('detail', ''), str(option))
    storage.update_action_proposal(pid, {'status': 'approved'})
    option = situations._options_insight(row)[0]
    check(option['verb'] == 'done', str(option))
    iid = storage.add_mind_insight(dict(row, slug='approved-step', line='Picnic'))
    check(mind.close_step(iid, 's', 'done')['status'] == 'success', 'tool step closes')


def scenario_review_failed_store():
    with (patch.object(storage, 'get_member', return_value=PERSON),
          patch.object(agent_tools_v2, '_post_chat_message', return_value=None)):
        check(asks.tell('dana', 'Hi', ACTOR) == {'status': 'error', 'message': 'The message was not sent. Try again.'}, 'empty store result')
    with patch.object(storage, 'get_member', return_value=ACTOR):
        result = asks.create('insight', None, {'member_id': 'jordan'}, 'bring snacks', 'in_person', 'jordan')
        check(result.get('message') == 'That is you. Pick somebody else.', str(result))


def scenario_review_view_filters():
    row = {'id': 'i', 'line': 'A ride', 'move': {'type': 'message', 'person_id': 'dana', 'text': 'Hi'}, 'approach': ''}
    with patch.object(storage, 'get_all_members', return_value=[PERSON, ACTOR]):
        for viewer in (None, situations.access.HOUSE, dict(ACTOR, role='child'), dict(ACTOR, role='helper')):
            card = situations.view('insight', 'i', viewer, row=row)
            check(card and all(o['verb'] != 'message' for o in card['options']), str(card))


def scenario_review_unlinked_and_alias():
    driver = {'driver_id': 'driver', 'name': 'Dana', 'member_id': ''}
    with (patch.object(storage, 'get_all_members', return_value=[ACTOR]),
          patch.object(coverage_options, 'rota', return_value=[driver]),
          patch.object(situations.access, 'cached_schedule', return_value={'events': [EVENT]})):
        move = mind.resolve_move({'type': 'assign', 'person': 'Dana', 'event': mind.ref('e', 'one')}, [EVENT], [ACTOR], [driver])
        opts = situations._options_insight({'move': move})
        check(opts[0]['verb'] == 'assign' and all(o['verb'] not in ('ask', 'message') for o in opts), str(opts))
        check(mind.resolve_move({'type': 'ask', 'person': 'Dana', 'request': 'bring snacks'}, [], [ACTOR], [driver]) is None, 'unlinked ask refused')
    with (patch.object(storage, 'get_all_members', return_value=[PERSON]),
          patch.object(coverage_options, 'rota', return_value=[dict(driver, name='Jordan', member_id='dana')])):
        snapshot = mind.snapshot()
        section = snapshot.split('## WHO CAN DRIVE')[1].split('## ')[0]
        check('Dana' in section and 'Jordan' not in section, section)


def scenario_review_local_words():
    import datetime
    from zoneinfo import ZoneInfo
    from services import double_booking
    local = lambda value: datetime.datetime.fromisoformat(str(value).replace('Z', '+00:00')).replace(tzinfo=datetime.timezone.utc).astimezone(ZoneInfo('America/New_York'))
    ev = dict(EVENT, start='2027-01-08T01:30:00Z')
    with (patch.object(double_booking, 'local_time', side_effect=local),
          patch.object(situations.access, 'cached_schedule', return_value={'events': [ev]}),
          patch.object(storage, 'get_all_members', return_value=[PERSON, ACTOR]),
          patch.object(coverage_options, 'rota', return_value=[{'driver_id': 'driver', 'member_id': 'dana', 'name': 'Dana'}]),
          patch.object(coverage_options, 'ladder', return_value={'actions': [{'action_type': 'reassign_driver',
              'payload': {'event_name': 'Soccer', 'driver_name': 'Dana', 'target_date': '2027-01-08'}}], 'driver': {'id': 'driver'}})):
        move = mind.resolve_move({'type': 'assign', 'person': 'Dana', 'event': mind.ref('e', 'one')}, [ev], [PERSON], coverage_options.rota())
        for option in (situations._options_insight({'move': move})[0],
                       situations._options_finding({'kind': 'unassigned', 'subject_id': 'one'})[0]):
            check('Thursday Soccer' in option['label'], str(option))
            check(option['payload']['event_start'] == ev['start'], 'payload unchanged')
        # A past date displays as a date rather than a weekday; the local date must still win.
        words = chat_actions.describe_proposal('reassign_driver', {'event_name': 'Soccer', 'driver_name': 'Dana', 'start': ev['start']})
        check('Thursday' in words['label'] or '2027-01-07' in words['label'], str(words))
        plain = chat_actions.describe_proposal('reassign_driver', {'event_name': 'Soccer', 'driver_name': 'Dana', 'start': '2027-01-08'})
        check('Friday' in plain['label'] or '2027-01-08' in plain['label'], str(plain))


def scenario_review_copy_and_yes():
    with (patch.object(situations.access, 'cached_schedule', return_value={'events': [EVENT, dict(EVENT, id='copy')]}),
          patch.object(storage, 'get_all_drivers', return_value=[{'id': 'driver', 'name': 'Dana'}]),
          patch.object(storage, 'add_override') as write):
        check(agent_tools_v2.assign_driver_to_event_fuzzy('Soccer', 'Dana', '2027-01-07')['status'] == 'success', 'shared copies allowed')
        check(write.call_count == 1, 'one assignment')
    iid = storage.add_mind_insight({'slug': 'yes-retire', 'line': 'A ride'})
    aid = storage.add_ask({'situation_kind': 'insight', 'situation_id': iid, 'state': 'yes',
                'unlocks': {'action_type': 'reassign_driver', 'payload': {'event_id': 'one', 'driver_id': 'driver'}}})
    with patch.object(asks, '_effect'), patch.object(asks, '_touch'):
        result = asks.apply(aid)
        check(result['outcome'] == 'applied', str(result))
        check(storage.get_mind_insight(iid)['outcome'] == 'acted', 'yes retires insight')
    for status in ('dismissed', 'failed'):
        pid = storage.add_action_proposal({'action_type': 'create_event'})
        storage.update_action_proposal(pid, {'status': status})
        storage.update_mind_insight(iid, {'state': 'active', 'proposal_json': {'proposal_id': pid}})
        with patch.object(mind, '_agent_request', return_value={}) as agent, patch.object(storage, 'get_settings', return_value={'llm_gemini_api_key': 'fake'}):
            check(mind.propose_fix(iid)['status'] == 'no_move' and agent.called, status)


def scenario_review_study_filters():
    import datetime
    from services import study
    row = {'id': 'i', 'line': 'A ride', 'state': 'in_hand', 'move': {'type': 'message', 'person_id': 'dana', 'text': 'Hi'}}
    with patch.object(storage, 'get_mind_insights', return_value=[row]), patch.object(storage, 'get_all_members', return_value=[PERSON, ACTOR]):
        for viewer in (None, situations.access.HOUSE, dict(ACTOR, role='child'), dict(ACTOR, role='helper'), ACTOR):
            opts = study._desk(datetime.datetime.now(), viewer)[0]['options']
            check(any(o['verb'] == 'message' for o in opts) == (viewer == ACTOR), str(opts))
        for kind in ('assign', 'ask'):
            options = [situations._opt(kind, 'Action'), situations._opt('plan', 'Make a plan')]
            for viewer in (dict(ACTOR, role='child'), dict(ACTOR, role='helper')):
                check([o['verb'] for o in situations.insight_options_for_viewer(options, viewer)] == ['plan'], kind)
            check(situations.insight_options_for_viewer(options, situations.access.HOUSE) == options, 'house retains actions')



def scenario_typed_asks_write_their_own_words():
    with (patch.object(storage, 'get_all_members', return_value=[PERSON, ACTOR]),
          patch.object(coverage_options, 'rota', return_value=[{'driver_id':'driver','member_id':'dana','name':'Dana'}]),
          patch.object(situations.access, 'cached_schedule', return_value={'events':[EVENT]})):
        for drive in (True, False):
            move = mind.resolve_move({'type':'ask','person':'Dana','event':mind.ref('e','one'),
                                      'request':'bring snacks','drive':drive}, [EVENT], [PERSON], coverage_options.rota())
            option = situations._options_insight({'move':move})[0]
            check(option['payload']['what'] == ('take Thursday Soccer' if drive else 'bring snacks'), str(option))
            check(bool(option['payload']['unlocks']) == drive, str(option))
            storage.asks_table.truncate()
            p=option['payload']
            with (patch.object(storage,'get_member',side_effect=lambda mid: PERSON if mid=='dana' else ACTOR),
                  patch.object(agent_tools_v2,'_post_chat_message',return_value={'id':'demo-message'}),
                  patch.object(asks,'_touch'), patch.object(storage,'add_override') as write):
                result=asks.create('insight',None,p['to'],p['what'],'chauffeur','jordan',unlocks=p['unlocks'],draft_mode='template')
                check(result['status']=='success', str(result))
                check(result['ask']['what']==p['what'], 'sent commitment equals button words')
                answered=asks.answer(result['ask']['id'],'yes',PERSON)
                check(answered['outcome']==('applied' if drive else 'manual'), str(answered))
                check(write.call_count==int(drive), 'yes only assigns a typed drive')
                if drive:
                    check(write.call_args.args[0]['event_id']=='one', 'yes assigns exact event')




if __name__ == '__main__':
    for name, scenario in list(globals().items()):
        if not name.startswith('scenario_'):
            continue
        scenario()
        print('PASS', scenario.__name__)
