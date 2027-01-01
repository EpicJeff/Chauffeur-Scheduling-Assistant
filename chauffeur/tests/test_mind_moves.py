"""Driver eligibility is enforced through real think, plan and binding paths."""
import datetime
from unittest.mock import patch
from harness import check
from services import mind, storage, coverage_options

NOW = datetime.datetime.now()
MEMBERS = [{'id': 'a', 'name': 'Dana', 'driver_id': 'da'},
           {'id': 'b', 'name': 'Kim', 'driver_id': 'db'},
           {'id': 'c', 'name': 'Milo', 'driver_id': 'dc', 'status': 'archived'},
           {'id': 'h', 'name': 'Lee'}]
DRIVERS = [{'id': 'da', 'name': 'Dana'}, {'id': 'db', 'name': 'Kim', 'is_disabled': True},
           {'id': 'dc', 'name': 'Milo'}]
EVENT = {'id': 'family@calendar::one', 'title': 'Practice', 'start': NOW.isoformat()}


def reset():
    storage.mind_insights_table.truncate()
    storage.app_state_table.truncate()


def scenario_moves():
    with (patch.object(storage, 'get_all_members', return_value=MEMBERS),
          patch.object(storage, 'get_all_drivers', return_value=DRIVERS),
          patch.object(storage, 'get_cached_schedule', return_value={'events': [EVENT]}),
          patch.object(storage, 'get_settings', return_value={'mind_enabled': True, 'llm_gemini_api_key': 'fake'})):
        check(len(coverage_options.rota()) == 1, 'one eligible driver')
        for name in ('Kim', 'Milo', 'Lee'):
            for move in ({'type': 'assign', 'person': name, 'event': mind.ref('e', EVENT['id'])},
                         {'type': 'ask', 'person': name, 'event': mind.ref('e', EVENT['id']), 'request': 'pickup'},
                         None):
                reset()
                insight = {'slug': 'test', 'line': 'Busy week', 'refs': [mind.ref('e', EVENT['id'])],
                           'approach': f'Ask {name} to drive' if move is None else 'Settle this', 'move': move}
                with patch.object(mind, '_pool_call', return_value={'insights': [insight]}):
                    check(mind.deep_think(NOW, force=True)['status'] == 'thought', 'real think')
                row = storage.get_mind_insights(state='active')[0]
                check(row['approach'] == '' and row['move'] is None, f'{name} refused: {row}')
            for owner in ('', name, next(m['id'] for m in MEMBERS if m['name'] == name)):
                text = f'Ask {name} to drive' if not owner else 'Do the pickup'
                with patch.object(mind, '_pool_call', return_value={'steps': [{'text': text, 'owner': owner}]}) as pool:
                    check(mind.make_plan(row['id'], now=NOW)['status'] == 'no_plan', f'{name} plan refused')
                    check('## WHO CAN DRIVE' in pool.call_args.args[3], 'planner receives the rota snapshot')
            for bind in (False, True):
                pid = storage.add_action_proposal({'action_type': 'reassign_driver', 'payload': {'driver_name': name}})
                if bind:
                    storage.update_mind_insight(row['id'], {'plan_json': {'steps': [
                        {'id': 's', 'text': 'Arrange pickup', 'kind': 'tool', 'status': 'open'}]}})
                with patch.object(mind, '_agent_request', return_value={'card': {'proposal_id': pid}}):
                    res = mind.bind_step(row['id'], 's') if bind else mind.propose_fix(row['id'])
                check(res['status'] == 'no_move' and name in res['note'], f'{name} bound proposal refused')
                check(storage.get_action_proposal(pid)['status'] == 'dismissed', 'proposal dismissed')
        check(not mind.drives_nobody('Kimono pickup', ['Kim']), 'whole word only')
        reset()
        insight.update(approach='Ask Lee to bring snacks', move={'type': 'ask', 'person': 'Lee', 'request': 'bring snacks'})
        with patch.object(mind, '_pool_call', return_value={'insights': [insight]}):
            mind.deep_think(NOW, force=True)
        check(storage.get_mind_insights(state='active')[0]['move']['person_id'] == 'h', 'non-driving ask survives')
        rota = coverage_options.rota()
        for bad in (None, [], 2, 2.5, True, 'assign', {}, {'type': []}, {'type': {}},
                    {'type': 'assign', 'person': {}, 'event': []}, {'type': 'message', 'person': 4, 'text': {}}):
            check(mind.resolve_move(bad, [EVENT], MEMBERS, rota) is None, f'malformed move {bad}')
            reset()
            with patch.object(mind, '_pool_call', return_value={'insights': [dict(insight, move=bad)]}):
                check(mind.deep_think(NOW, force=True)['status'] == 'thought', 'bad move never crashes think')
            check(storage.get_mind_insights()[0]['move'] is None, 'bad move stored as missing')
        check(mind.resolve_move({'type': 'assign', 'person': 'dana', 'event': mind.ref('e', EVENT['id'])},
                                [EVENT], MEMBERS, rota)['driver_id'] == 'da', 'eligible assign')
        check(mind.resolve_move({'type': 'message', 'person': 'Dana', 'text': 42},
                                [], MEMBERS, rota)['text'] == '42', 'fields coerced')
        ambiguous = MEMBERS + [{'id': 'other', 'name': 'Dana Other'}]
        check(mind.resolve_move({'type': 'message', 'person': 'Dana', 'text': 'hello'},
                                [], ambiguous, rota) is None, 'ambiguous first name')
        private = dict(EVENT, visibility='private', title='Never store this')
        resolved = mind.resolve_move({'type': 'assign', 'person': 'Dana', 'event': mind.ref('e', EVENT['id'])},
                                     [private], MEMBERS, rota)
        check(resolved['event_title'] == 'Busy', 'private title never enters resolved move')
        check(mind.resolve_move({'type': 'message', 'person': 'robot', 'text': 'hello'}, [],
                                [{'id': 'robot', 'name': 'robot', 'system': True}], rota) is None, 'no system target')
        before = mind.snapshot(NOW)
        with patch.object(storage, 'get_all_drivers', return_value=[]):
            after = mind.snapshot(NOW)
        check('## WHO CAN DRIVE' in before and 'Dana' in before, 'snapshot names real drivers')
        check(mind.snapshot_hash(before) != mind.snapshot_hash(after), 'rota participates in hash')


def scenario_a_passenger_is_not_a_driver():
    off = ['Sam', 'Lee', 'Kim']   # two children, and somebody whose driving is off
    for text in ("Ask Dana to drive Lee to chess club", "Ask Dana to cover Lee's ride",
                 "Drive Kim to the doctor", "Ask Dana to pick up Sam on Thursday",
                 "Assign Dana to Lee's ride", "Move Lee's ride to Dana",
                 "Ask Dana about a ride for Sam", "Ask Kim to bring snacks"):
        check(not mind.drives_nobody(text, off), f'kept: {text}')
    for text in ("Ask Kim to take Thursday's pickup", "Have Kim cover the ride", "Kim could drive on Thursday",
                 "Assign Kim to Thursday pickup", "Give the Thursday ride to Kim", "See if Kim can do the pickup",
                 "Kim drives Sam to soccer", "Ask Dana or Kim to take the drop-off"):
        check(mind.drives_nobody(text, off), f'refused: {text}')
    with (patch.object(storage, 'get_all_members', return_value=MEMBERS),
          patch.object(storage, 'get_all_drivers', return_value=DRIVERS)):
        steps = mind._parse_steps([{'text': 'Ask Dana to drive Lee to practice', 'kind': 'tool'},
                                   {'text': 'Be ready for the pickup', 'owner': 'Lee'}], MEMBERS, NOW)
        check(len(steps) == 2, f'a passenger keeps the steps: {steps}')


def scenario_a_first_name_is_enough_to_approve():
    full = [{'id': 'da', 'name': 'Dana Avery'}]
    with (patch.object(storage, 'get_all_members', return_value=[{'id': 'a', 'name': 'Dana Avery', 'driver_id': 'da'}]),
          patch.object(storage, 'get_all_drivers', return_value=full)):
        pid = storage.add_action_proposal({'action_type': 'reassign_driver', 'payload': {'driver_name': 'Dana'}})
        check(mind._refused_driver_card({'proposal_id': pid}) is None, 'first name accepted')


def scenario_people_who_left_are_not_offered():
    gone = [{'id': 'c', 'name': 'Milo', 'status': 'archived'}, {'id': 'd', 'name': 'Pip', 'status': 'disabled'}]
    for name in ('Milo', 'Pip'):
        check(mind.resolve_move({'type': 'message', 'person': name, 'text': 'hi'}, [], gone, []) is None, name)
    check(mind.resolve_move({'type': 'ask', 'person': 'Lee', 'request': 'take Thursday pickup'},
                            [], MEMBERS, []) is None, 'a drive ask without an event still needs a driver')


def scenario_review_requests():
    for text in ('pick up the cake for Soccer', 'cover snacks for Soccer', 'drop off the permission form',
                 'pick up cleats before Soccer', 'confirm who is driving', 'check whether Lee still needs a ride',
                 'let Jordan drive to Soccer', 'bring water and not drive'):
        check(not mind.asks_to_drive(text, 'Soccer'), text)
    for text in ('take Thursday Soccer', 'cover the Thursday ride', 'drive to Soccer', 'do the pickup'):
        check(mind.asks_to_drive(text, 'Soccer', '2027-01-07T16:00:00'), text)
    check(not mind.asks_to_drive('take Friday Soccer', 'Soccer', '2027-01-07T16:00:00'), 'wrong weekday')


def scenario_taking_a_person_is_a_drive():
    for text in ('Ask Lee to take Sam to soccer', 'Ask Sam to pick up Dana from practice', 'Have Lee drop off Dana'):
        check(mind.drives_nobody(text, ['Sam', 'Lee'], ['Dana Avery']), f'refused: {text}')
    for text in ('Ask Dana to take Sam to soccer', 'Ask Lee to take the cake to soccer', 'Ask Sam to pick up the toys'):
        check(not mind.drives_nobody(text, ['Sam', 'Lee'], ['Dana Avery']), f'kept: {text}')
    check(mind.asks_to_drive('Take Soccer.', 'Soccer'), 'a full stop is not an errand')


def scenario_review_passengers():
    for text in ('Ask Dana to cover the pickup while Lee does piano', 'Ask Dana to give a ride to Sam',
                 'Ask Dana to take Sam to soccer because Lee does karate then',
                 'Have Dana drive so Sam can do homework in the car', 'Dana covers pickup on days Sam does chess'):
        check(not mind.drives_nobody(text, ['Lee', 'Sam']), text)
    with (patch.object(storage, 'get_all_members', return_value=MEMBERS),
          patch.object(storage, 'get_all_drivers', return_value=DRIVERS)):
        for text in ('pick up the toys', 'take the bins to the curb', 'pack the water bottles', 'bring snacks', 'cover snacks for Practice'):
            move = mind.resolve_move({'type': 'ask', 'person': 'Lee', 'event': mind.ref('e', EVENT['id']),
                                      'request': text}, [EVENT], MEMBERS, coverage_options.rota())
            check(move is not None and not move['driver_id'], text)
            check(len(mind._parse_steps([{'text': text, 'owner': 'Lee'}], MEMBERS, NOW)) == 1, text)
        with patch.object(storage, 'get_all_members', return_value=MEMBERS + [{'id': 'sam', 'name': 'Sam'}]):
            check(len(mind._parse_steps([{'text': 'Ask Dana to drive so Sam can do homework on the way'}], MEMBERS, NOW)) == 1, 'passenger clause keeps plan')
        for text in ('Handle the pickup', 'Carpool to Practice', 'Do the school run'):
            check(not mind._parse_steps([{'text': text, 'owner': 'Lee'}], MEMBERS, NOW), text)


def scenario_review_rota_names():
    members = [dict(MEMBERS[0]), dict(MEMBERS[2], driver_id='da')]
    with (patch.object(storage, 'get_all_members', return_value=members),
          patch.object(storage, 'get_all_drivers', return_value=[{'id': 'da', 'name': 'Kim'}])):
        rota = coverage_options.rota()
        check(len(rota) == 1 and rota[0]['member_id'] == 'a', 'active member wins')
        move = mind.resolve_move({'type': 'assign', 'person': 'Kim', 'event': mind.ref('e', EVENT['id'])}, [EVENT], members, rota)
        check(move and move['person_id'] == 'a', 'profile name follows linked person')
    with patch.object(storage, 'get_all_drivers', return_value=[]):
        check('Lee' not in mind._unavailable([{'id': 'h', 'name': 'Lee'}], [{'name': 'Lee Kim', 'driver_id': 'x'}]), 'ambiguous first name')


def scenario_review_keeps_valid_move():
    reset()
    with (patch.object(storage, 'get_all_members', return_value=MEMBERS),
          patch.object(storage, 'get_all_drivers', return_value=DRIVERS),
          patch.object(storage, 'get_cached_schedule', return_value={'events': [EVENT]}),
          patch.object(storage, 'get_settings', return_value={'mind_enabled': True, 'llm_gemini_api_key': 'fake'}),
          patch.object(mind, '_pool_call', return_value={'insights': [{'slug': 'valid', 'line': 'A drive',
                'refs': [mind.ref('e', EVENT['id'])], 'approach': 'Give the Thursday pickup to Lee',
                'move': {'type': 'assign', 'person': 'Dana', 'event': mind.ref('e', EVENT['id'])}}]})):
        mind.deep_think(NOW, force=True)
        row = storage.get_mind_insights()[0]
        check(row['move']['driver_id'] == 'da' and row['approach'] == '', str(row))
        from services import situations
        with patch.object(situations.access, 'cached_schedule', return_value={'events': [EVENT]}):
            card = situations.view('insight', row['id'], {'id': 'b', 'role': 'parent'})
            check(card['next_step']['verb'] == 'assign' and not card['suggestion'], str(card))



def scenario_second_review_contract():
    with (patch.object(storage, 'get_all_members', return_value=MEMBERS),
          patch.object(storage, 'get_all_drivers', return_value=DRIVERS)):
        rota = coverage_options.rota()
        people = MEMBERS + [{'id':'sam','name':'Sam'}]
        soccer = dict(EVENT, title='Soccer', start='2027-01-07T16:00:00')
        for text in ("pick up the kids from practice", "take both kids to soccer", "take Sam and Dana to soccer",
                     "pick Sam up from practice", "drop Sam off at soccer", "bring Sam home from practice",
                     "take Sam home", "get Sam from practice", "cover Thursday's Soccer", "take Thursday's Soccer",
                     "drop off the children", "pick up everybody", "take him home", "get her from practice"):
            check(mind.request_to_drive(text, people, 'Soccer'), text)
            check(mind.resolve_move({'type':'ask','person':'Lee','request':text,'event':mind.ref('e',soccer['id'])}, [soccer], people, rota) is None, text)
            check(mind.drives_nobody('Ask Lee to ' + text, ['Lee'], ['Sam', 'Dana'], ['Soccer']), text)
        for text in ("take Thursday's pickup", "cover Thursday\u2019s pickup", "take Thursday's Soccer",
                     "do the drop off", "cover the pick up", "handle the pickup", "do Thursday Soccer pickup"):
            check(mind.asks_to_drive(text, 'Soccer', '2027-01-07T16:00:00'), text)
        for text in ('drive Sam to Soccer', 'take a ride to Soccer', 'take the carpool to Soccer'):
            check(not mind.asks_to_drive(text, 'Soccer'), text)
        for drive in (True, False):
            move = mind.resolve_move({'type':'ask','person':'Dana','event':mind.ref('e', EVENT['id']),
                                      'request':'bring snacks', 'drive':drive}, [EVENT], MEMBERS, rota)
            check(move['drive'] == ('1' if drive else '') and bool(move['driver_id']) == drive, str(move))
        check(mind.resolve_move({'type':'ask','person':'Dana','request':'bring snacks','drive':True}, [], MEMBERS, rota) is None, 'event required')
        check(not mind._parse_steps([{'text':'Take the kids to soccer','owner':'Lee'}], MEMBERS, NOW), 'owner cannot drive')
        check(len(mind._parse_steps([{'text':'Take the trash out','owner':'Lee'}, {'text':'Take the SAT','owner':'Lee'}], MEMBERS, NOW)) == 2, 'uncited titles ignored')
        check(len(mind._parse_steps([{'text':'Take the trash out','owner':'Lee'}], MEMBERS, NOW, ['Trash'])) == 1, 'trailing words are an errand')
        child = {'id':'sam','name':'Sam'}
        with patch.object(coverage_options, 'rota', return_value=[{'driver_id':'x','name':'Sam Jones'}]):
            check(not mind._parse_steps([{'text':'Drive to soccer','owner':'Sam'}], [child], NOW), 'resolved child has no driver')
    with (patch.object(storage, 'get_all_members', return_value=[{'id':'a','name':'Jordan','driver_id':'da'}]),
          patch.object(coverage_options, 'rota', return_value=[{'driver_id':'da','member_id':'a','name':'Dad'}])):
        pid = storage.add_action_proposal({'action_type':'reassign_driver', 'payload':{'driver_name':'Jordan'}})
        check(mind._refused_driver_card({'proposal_id':pid, 'title':'Assign Jordan'}) is None, 'linked name accepted')
        check(storage.get_action_proposal(pid)['payload']['driver_name'] == 'Dad', 'payload uses profile')



def scenario_third_review_chores_are_not_drives():
    off, people, titles = ['Lee', 'Sam', 'Robin'], ['Dana'], ['Soccer', 'Science Fair', 'Piano practice']
    for text in ('Assign the dishes to Lee', 'Give the trash chore to Sam', 'Assign Lee to the dishes',
                 'Give the permission slip to Lee', 'Add a chore to feed the dog and assign it to Lee',
                 'Put Lee on dishes this week', 'Hand the sign-up sheet to Robin', 'Put Sam to bed after Soccer',
                 'Give the Soccer snacks to Lee', 'Assign Lee to pick up the toys', 'Assign Lee to take the bins to the curb',
                 'Hand the sign-up sheet to Robin before pickup', 'Assign Lee to pack the snacks for the ride',
                 'Ask Robin to get the kids to bed by 8', 'Ask Robin to get everyone to vote on dinner',
                 'Ask Robin to get Sam to practice piano', 'Ask Lee to wash the cleats and bring them to Soccer',
                 'Ask Lee to find the library books and bring them to school', 'Ask Robin to handle the Science Fair sign-up',
                 'Ask Lee to do Piano practice before Thursday', 'Ask Lee to bring cleats for the drive',
                 'Remind Lee to get dressed before Dana drives to Soccer', 'Ask Lee to take them to the recycling bin',
                 'Ask Robin to get someone to drive Lee to Soccer', 'Ask Robin to get Dana to drive',
                 'Ask Lee to get the cleats ready to drive to Soccer', 'Assign Robin to find a driver for Soccer',
                 'Assign Robin to find a backup driver', 'Assign Lee to text the driver',
                 'Assign Robin to ask Dana to be the driver', 'Give the phone number of the driver to Lee',
                 'Hand the driver list to Lee', 'Assign Lee to get the cleats ready'):
        check(not mind.drives_nobody(text, off, people, titles), text)
    for text in ('Assign Lee to Soccer', 'Assign Lee to Thursday Soccer', 'Give the Thursday pickup to Lee', 'Assign Soccer to Lee',
                 'Put Lee on the school run', 'Switch the drive to Lee', 'Assign Lee to take Sam to practice',
                 'Work out the Thursday pickup and assign it to Lee', 'Assign Lee to drive after school',
                 'Ask Robin to get the kids to Soccer', 'Ask Robin to get Sam home from practice',
                 'Ask Robin to handle Soccer this week', 'Ask Robin to get Sam and drive to practice',
                 'Ask Robin to take our kids to soccer', 'Ask Robin to pick up my kids',
                 "Switch Thursday's driver to Lee", 'Assign Lee to be the driver for Soccer',
                 'Swap the driver for Soccer to Lee', 'Put Lee on driver duty',
                 'Assign Lee to Soccer at 4 PM', 'Assign Soccer on Thursday at 4 to Lee', 'Ask Lee to get ready to drive Sam to Soccer'):
        check(mind.drives_nobody(text, off, people, titles), text)
    with (patch.object(storage, 'get_all_members', return_value=MEMBERS),
          patch.object(storage, 'get_all_drivers', return_value=DRIVERS)):
        rota = coverage_options.rota()
        event = dict(EVENT, title='Soccer')
        for text in ('get the kids to bed by 8', 'wash the cleats and bring them to Soccer', 'bring cleats for the drive',
                     'get Dana to drive Soccer'):
            move = mind.resolve_move({'type':'ask','person':'Lee','request':text,'drive':False,
                                      'event':mind.ref('e', event['id'])}, [event], MEMBERS, rota)
            check(move and not move['drive'], text)
        for text in ('give Sam a ride to soccer', 'collect Sam from practice', 'get the kids to Soccer'):
            check(mind.resolve_move({'type':'ask','person':'Lee','request':text,'drive':False,
                                     'event':mind.ref('e', event['id'])}, [event], MEMBERS + [{'id':'sam','name':'Sam'}], rota) is None, text)
        steps = mind._parse_steps([{'text':'Assign the dishes to Lee'}, {'text':'Give the trash chore to Lee'},
                                   {'text':'Get the kids to bed','owner':'Lee'}], MEMBERS, NOW, ['Soccer'])
        check(len(steps) == 3, str(steps))


def scenario_third_review_reworded_names():
    with (patch.object(storage, 'get_all_members', return_value=[{'id':'a','name':'Jordan Avery','driver_id':'da'}]),
          patch.object(coverage_options, 'rota', return_value=[{'driver_id':'da','member_id':'a','name':'Jordan Avery'}])):
        for name, before, after in (('Jordan', 'Jordan Avery drives Soccer', 'Jordan Avery drives Soccer'),
                                    ('Jordan', "Jordan drives Jordan's recital", "Jordan Avery drives Jordan's recital"),
                                    ('jordan', 'Jordan drives Soccer', 'Jordan Avery drives Soccer')):
            pid = storage.add_action_proposal({'action_type':'reassign_driver', 'summary':before, 'payload':{'driver_name':name}})
            check(mind._refused_driver_card({'proposal_id':pid}) is None, name)
            saved = storage.get_action_proposal(pid)
            check(saved['summary'] == after and saved['payload']['driver_name'] == 'Jordan Avery', str(saved))


if __name__ == '__main__':
    scenario_third_review_chores_are_not_drives()
    scenario_third_review_reworded_names()
    scenario_second_review_contract()
    scenario_taking_a_person_is_a_drive()
    scenario_review_keeps_valid_move()
    scenario_review_requests()
    scenario_review_passengers()
    scenario_review_rota_names()
    scenario_moves()
    scenario_a_passenger_is_not_a_driver()
    scenario_a_first_name_is_enough_to_approve()
    scenario_people_who_left_are_not_offered()
    print('test_mind_moves OK')
