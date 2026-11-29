"""Presentation validation and public shape tests."""
import copy
import os
import json
from pathlib import Path
import traceback
from harness import check
from services import storage, boards as b, boards_contract as C

MISSION = {'id': 'mission', 'project_id': 'a' * 32, 'created_by': 'parent', 'goal': 'Concert outfit'}
def seed():
    storage.lookups_table.truncate(); storage.boards_table.truncate()
    for i, price in enumerate((118, 140, 167)):
        storage.lookups_table.insert(dict(id='lk_' + str(i) * 10, mission_id='mission', title='Shoes',
            url='https://store.test/item', final_url='https://store.test/final', image_url='https://store.test/i.png',
            store='Store', price=price, currency='USD', available=True))
    return dict(title='Concert outfit', layout='options', noun='looks', slots=[{'role': 'Shoes'}],
                options=[dict(title='Look ' + str(i), items=[dict(slot=0, lookup='lk_' + str(i) * 10, facts=[])]) for i in range(3)], commit='buy')

def build(action=None, *, last_attempt=False):
    fields, error = b.build_from_present(action or seed(), MISSION, last_attempt=last_attempt)
    check(error is None, error)
    return b.create(fields)

def scenario_present_builds_from_lookups():
    a = seed(); a['options'][0]['items'][0].update(url='javascript:x', price=1, store='Fake', image='bad')
    board = build(a); item = board['options'][0]['items'][0]
    check(item['url'] == 'https://store.test/final' and item['price']['amount'] == 118 and item['store'] == 'Store', item)
    a.pop('noun'); check(build(a)['noun'] == 'options', 'default noun')

def scenario_slot_growth_moves_shortlist_into_keeps():
    board=build(seed()); ids=[o['items'][0]['id'] for o in board['options'][:2]]
    board=b.update(board['id'],board['version'],lambda row:row.update(shortlist=ids))
    action=seed()  # seed resets the table; restore our existing board below
    storage.boards_table.insert(board)
    action['slots'][0]['role']='Top'
    fields,error=b.build_from_present(action,MISSION,board);check(not error,error)
    grown=b.append_round(board['id'],fields,MISSION)
    slot=board['slots'][0]['id']
    check(len(grown['slots'])==2 and grown['keeps']=={slot:ids[-1]} and not grown['shortlist'],grown)
    check(grown['rounds'][-1]['kept_at_start'][slot]==ids[-1],'winning selection recorded')
    check(ids[0] in str(grown['rounds'][-1]['kept_at_start']),'displaced selection recorded')

def scenario_round_adds_dress_slot_and_keeps_existing_slots():
    action=seed(); action['slots'].append({'role':'Tights'})
    for o in action['options']: o['items'].append(dict(slot=1, lookup='lk_1111111111'))
    board=build(action); kept=board['options'][0]['items'][1]
    board=b.update(board['id'],board['version'],lambda row:row['keeps'].update({kept['slot_id']:kept['id']}))
    mid='second';storage.lookups_table.update({'mission_id':mid},lambda r:r['id']!='lk_1111111111')
    action['slots'][0]['role']='Dress';action['slots'][1]['role']='tights'
    # A kept tights record cannot also stand in for the dress in this option.
    action['options'][1]['items'][0]['lookup']='lk_0000000000'
    fields,error=b.build_from_present(action,{**MISSION,'id':mid},board)
    check(error is None,error)
    board=b.append_round(board['id'],fields,{**MISSION,'id':mid})
    check([s['role'] for s in board['slots']]==['Shoes','Tights','Dress'],board['slots'])
    check(board['options'][-1]['items'][1]['id']==kept['id'],'reuse kept identity')
    check(board['options'][-1]['round']==1 and len(board['rounds'])==2,board)

def scenario_summary_wrong_count_sentence_removed():
    board=build();board['noun']='dresses'
    check(b.drop_wrong_counts('Found six black dresses. Pair with tights.',board)=='Pair with tights.','only wrong sentence')
    board['noun']='looks'
    check(b.drop_wrong_counts('Three looks from $108.',board)=='Three looks from $108.','correct count')
    check(b.drop_wrong_counts('Found 9 items! Try these.',board)=='Try these.','digits and pieces')

def scenario_count_line_sets_and_single_slot_wording():
    board=build(seed_v2())
    check(b.count_line(board)==C.COUNT_LINE_ONE.format(n=3,noun='looks',c=2,u=1),b.count_line(board))
    board['slots'].append({'id':'other','role':'Top'})
    check(b.count_line(board)==C.COUNT_LINE_SETS.format(n=3,noun='looks',m=3,c=2,u=1),b.count_line(board))
    board['options'][0]['items'].append(copy.deepcopy(board['options'][1]['items'][0]))
    check(b.counts(board)==(2,1),'distinct pieces')

def scenario_slice1_board_without_card_messages_still_appends():
    board=build(); action=seed(); storage.boards_table.insert(board)
    fields,error=b.build_from_present(action,MISSION,board);check(not error,error)
    result=b.append_round(board['id'],fields,MISSION)
    check(len(result['options'])==6 and len(result['rounds'])==2,result)

def scenario_unknown_lookup_drops_item_and_option():
    a = seed(); a['options'][0]['items'][0]['lookup'] = 'lk_fake'
    check(b.build_from_present(a,MISSION)[0] is None,'bad option refuses before last attempt')
    check(len(build(a,last_attempt=True)['options']) == 2, 'invalid option dropped on last attempt')
    a = seed(); a['slots'].append({'role': 'Top'})
    for option in a['options']: option['items'].append(dict(slot=1, lookup='lk_1111111111'))
    a['options'][0]['items'][1]['lookup'] = 'lk_fake'
    check(len(build(a,last_attempt=True)['options']) == 2, 'incomplete multi-slot option dropped')

def scenario_too_few_options_refuses_with_note():
    a = seed()
    for o in a['options'][:2]: o['items'][0]['lookup'] = 'lk_fake'
    fields, note = b.build_from_present(a, MISSION)
    check(fields is None and 'lookup' in note.lower(), note)
    check(b.build_from_present(seed(), {'id':'mission'})[0] is None, 'project required')

def scenario_limits():
    for mutate in (lambda a: a.update(options=a['options'] * 3), lambda a: a.update(slots=[{'role':'x'}]*7)):
        a = seed(); mutate(a); check(b.build_from_present(a, MISSION)[0] is None, 'limits')
    a=seed_v2();a['options'][0]['items'][0]['show']=['sizes']*5
    fields,note=b.build_from_present(a,MISSION,last_attempt=True)
    early,error=b.build_from_present(a,MISSION)
    check(early is None and 'show selects 5' in error,'excess facts refuse early')
    check(not note and len(fields['options'])==3 and fields['options'][0]['items'][0]['facts']==[dict(label='Sizes',value='6 to 11',source='page')],(fields,note))

def scenario_null_facts_and_bad_items_are_local():
    a=seed();a['options'][0]['items'][0]['facts']=None
    check(build(a)['options'][0]['items'][0]['facts']==[],'null facts normalize to empty')

def scenario_invalid_slot_and_facts_only_drop_the_item():
    for bad in (dict(slot=9,lookup='lk_0000000000'),dict(slot=0,lookup='lk_0000000000',facts='bad'),None):
        a=seed();a['options'][0]['items'].append(bad)
        check(b.build_from_present(a,MISSION)[0] is None,'bad piece refuses before last attempt')
        fields,note=b.build_from_present(a,MISSION,last_attempt=True)
        if isinstance(bad,dict) and bad.get('facts')=='bad':
            check(not note and len(fields['options'])==3 and fields['options'][0]['items'][1]['facts']==[],(fields,note))
        else:
            check(not note and len(fields['options'])==2,'last attempt leaves off the whole failing option')

def scenario_unknown_layout_becomes_list():
    a = seed(); a['layout'] = 'new'; a['options'] = a['options'][:1]
    check(build(a)['layout'] == 'list', 'unknown layout')

def scenario_totals_and_summary_line():
    fixture = json.loads((Path(__file__).parent / 'fixtures/board_view_v1.json').read_text(encoding='utf-8'))
    for v in fixture['views'].values():
        check(b.summary_line(v) == v['summary_line'], 'fixture summary: ' + v['layout'])
        check([b._total(o) for o in v['options']] == [o['total'] for o in v['options']], 'fixture totals')
    board = build(); check(b.summary_line(board) == '3 looks' + C.SEPARATOR + 'from $118', b.summary_line(board))
    board['slots'].append({'id':'extra','role':'Top'})
    board['options'][0]['items'].append({**board['options'][0]['items'][0], 'price':None})
    check(b.view(board, {})['options'][0]['total'] is None, 'missing price has no partial total')
    board['options'][2]['items'][0]['price']['currency'] = 'EUR'
    check('from' not in b.summary_line(board), 'mixed currencies')
    for o in board['options']:
        for i in o['items']: i['price'] = None
    check(b.summary_line(board) == '3 looks', 'no prices')
    board['layout'] = 'list'; check(b.summary_line(board) == '4 looks', 'list counts items, never price')

def scenario_view_matches_contract():
    board = build(); v = b.view(board, {})
    check(set(v) == C.VIEW_KEYS and set(b.card(board)) == C.CARD_KEYS and set(b.row(board)) == C.ROW_KEYS, 'top keys')
    check(set(b.row(board)['sheet']) == C.ROW_SHEET_KEYS, 'row sheet')
    for o in v['options']:
        check(set(o) == C.OPTION_KEYS, 'option keys')
        for i in o['items']:
            check(set(i) == C.ITEM_KEYS and C.IMAGE_PATH.fullmatch(i['image']), i)
    check(set(v['can']) == C.CAN_KEYS and not any(v['can'].values()), 'read-only')

def scenario_spoken():
    board = build()
    check(b.spoken(board) == 'I found 3 looks for Concert outfit, from 118 to 167 dollars. Open the board on your phone to pick.', b.spoken(board))
    for o in board['options']: o['items'][0]['price']['amount'] = 118
    check(b.spoken(board) == 'I found 3 looks for Concert outfit, at 118 dollars. Open the board on your phone to pick.', b.spoken(board))
    board['title'] = 'The concert outfit'
    check('for the concert outfit' in b.spoken(board), 'only leading The is lowercased')
    board['title'] = 'Concert outfit'
    for o in board['options']: o['items'][0]['price'] = None
    check(b.spoken(board) == 'I found 3 looks for Concert outfit. Open the board on your phone to pick.', b.spoken(board))

def scenario_delete_for_project_removes_lookups_and_dir():
    board = build(); os.makedirs(b.image_dir(board['id']), exist_ok=True)
    check(b.delete_for_project(MISSION['project_id']) == [board['id']], 'deleted ids')
    check(not b.for_project(MISSION['project_id']) and not storage.lookups_table.all() and not os.path.exists(b.image_dir(board['id'])), 'cleanup')


def seed_v2():
    action = seed()
    storage.finds_table.truncate()
    for n, record in enumerate(page_lookup_rows()):
        storage.lookups_table.update(dict(checked='page' if n else 'search', price_source='page' if n else 'search',
            facts=[dict(key='price', label='Price', value='$118', source='search'),
                   dict(key='sizes', label='Sizes', value='6 to 11', source='page'),
                   dict(key='shipping', label='Ships', value='Free', source='search'),
                   dict(key='ages', label='Ages', value='8 to 12', source='page'),
                   dict(key='hours', label='Hours', value='9 to 3', source='page')],
            missing=['shipping', 'license'], requested_labels={'license':'License'}, check_note=C.NOT_IN_TIME if not n else None),
            lambda row: row['id']==record['id'])
    for option in action['options']:
        item = option['items'][0]
        item['record'] = item.pop('lookup')
        item['show'] = ['shipping', 'price', 'sizes', 'unknown', 'ages']
    return action

def page_lookup_rows():
    return storage.lookups_table.all()

def scenario_present_show_keys_fill_values():
    board=build(seed_v2()); item=board['options'][0]['items'][0]
    check(item['facts']==[dict(label='Ships',value='Free',source='search'),dict(label='Sizes',value='6 to 11',source='page'),
                          dict(label='Ages',value='8 to 12',source='page')], item)
    check(item['price']==dict(amount=118,currency='USD',source='search'),item)
    action=seed_v2(); action['options'][0]['items'][0]['show']=['price','sizes','shipping','ages','hours']
    check(len(build(action)['options'][0]['items'][0]['facts'])==4,'price skipped before four-fact bound')
    action=seed_v2(); action['options'][0]['items'][0].update(title='Fake', price=1, facts=[])
    check(build(action)['options'][0]['items'][0]['title']=='Shoes','record owns values')

def scenario_label_value_facts_refused():
    action=seed_v2(); action['options'][0]['items'][0]['facts']=[dict(label='Sizes',value='invented')]
    fields,note=b.build_from_present(action,MISSION)
    check(fields is None and 'Use show' in note,note)

def scenario_note_with_money_or_url_refused():
    for text in ('$49','49 dollars','49 US dollars','49 USD','49 euros','49 pounds','\u20ac49','\u00a349','https://x.com','www.x.com'):
        action=seed_v2(); action['options'][0]['note']=text
        fields,note=b.build_from_present(action,MISSION)
        check(fields is None and note,(text,fields,note))
    action=seed_v2(); action['options'][0]['note']='Sizes 6 to 11, 2 inch heels'
    check(b.build_from_present(action,MISSION)[1] is None,'ordinary numbers allowed')

def scenario_summary_amount_must_be_a_board_total():
    for text in ('Three looks from about $118.','From 118 dollars to 167 USD.'):
        action=seed_v2(); action['summary']=text
        check(b.build_from_present(action,MISSION)[1] is None,text)
    for text in ('$99','118 EUR','\u20ac118','https://x.com','$118 and $99'):
        action=seed_v2(); action['summary']=text
        check(b.build_from_present(action,MISSION)[0] is None,text)
    action=seed_v2(); action['slots'].append(dict(role='Top'))
    for option in action['options']: option['items'].append(dict(slot=1,record='lk_1111111111',show=[]))
    action['summary']='from $118'
    check(b.build_from_present(action,MISSION)[0] is None,'an item price is not a multi-item total')
    action['summary']='from $258'
    check(b.build_from_present(action,MISSION)[1] is None,'complete sum allowed')
    action=seed_v2(); storage.lookups_table.update({'currency':'EUR'})
    action['summary']='From 118 EUR.'
    check(b.build_from_present(action,MISSION)[1] is None,'matching non-USD total')

def scenario_money_currency_qualifiers_and_ordinary_numbers():
    for text in ('From about $118 CAD.', 'From 99 HKD.', 'From 99 Canadian dollars.',
                 'From USD $118 CAD.', 'From 118 Hong Kong dollars.', 'From \u20ac118 USD.', 'From \u00a3118 USD.'):
        action=seed_v2(); action['summary']=text
        check(b.build_from_present(action,MISSION)[0] is None,text)
    for text in ('49 HKD', '49 Canadian dollars', 'HKD 49', '$49 CAD'):
        action=seed_v2(); action['options'][0]['note']=text
        check(b.build_from_present(action,MISSION)[0] is None,text)
    for currency, texts in (
            ('USD', ('$118 USD', 'USD $118', '118 US dollars')),
            ('CAD', ('$118 CAD', 'CAD $118', '118 Canadian dollars')),
            ('HKD', ('$118 HKD', 'HKD 118', '118 Hong Kong dollars'))):
        for text in texts:
            action=seed_v2(); storage.lookups_table.update({'currency':currency}); action['summary']='From '+text+'.'
            check(b.build_from_present(action,MISSION)[1] is None,(currency,text))
    for text in ('49 API calls, sizes 6 to 11, 2 inch heels', '118 seats across 3 rooms', '49 all together'):
        action=seed_v2(); action['summary']=text; action['options'][0]['note']=text
        check(b.build_from_present(action,MISSION)[1] is None,text)

def scenario_search_only_item_kept():
    board=build(seed_v2()); item=board['options'][0]['items'][0]
    check(item['checked']=='search' and item['check_note']==C.check_line(C.NOT_IN_TIME),item)
    check(item['missing']==['Ships','License'],item)
    check(item['image'] is None,'search-only record has no item photo')
    v=b.view(board,{})['options'][0]['items'][0]
    check(v['checked']=='search' and v['missing']==item['missing'] and v['check_note']==item['check_note'],v)

def scenario_invented_record_dropped():
    action=seed_v2(); action['options'][0]['items'][0]['record']='lk_fake'
    check(len(build(action,last_attempt=True)['options'])==2,'invented record local dropping')
    action=seed_v2(); action['options'][0]['items'][0]['record']='lk_foreign'
    storage.lookups_table.insert(dict(id='lk_foreign',mission_id='other',url='https://x.test'))
    check(len(build(action,last_attempt=True)['options'])==2,'foreign mission record dropped')

def scenario_lookup_alias_accepted():
    action=seed_v2()
    for option in action['options']:
        item=option['items'][0];item['lookup']=item.pop('record')
    check(len(build(action)['options'])==3,'lookup alias')

def scenario_total_about_when_any_search_price():
    board=build(seed_v2())
    check(b.summary_line(board)=='3 looks \u00b7 from about $118',b.summary_line(board))
    check(b.card(board)['summary_line']==b.row(board)['subtitle']==b.summary_line(board),'shared summary')
    fixture=json.loads((Path(__file__).parent/'fixtures/board_view_v2.json').read_text(encoding='utf-8'))
    for name,v in fixture['views'].items():
        check(b.summary_line(v)==v['summary_line'],name)
        computed=[None if b._total(o) is None else dict(**b._total(o),source=b._total_source(o)) for o in v['options']]
        check(computed==[o['total'] for o in v['options']],(name,computed))

def scenario_missing_price_total_null():
    board=build(seed_v2()); board['options'][0]['items'][0]['price']=None
    check(b.view(board,{})['options'][0]['total'] is None,'missing price never partial')

def scenario_spoken_counts_unchecked():
    board=build(seed_v2())
    check(b.counts(board)==(2,1),b.counts(board))
    text=b.spoken(board)
    check('about 118' in text and '2 checked on the store page, 1 from search only.' in text,text)
    check("wouldn't let" not in text,'timeout is not a blocking store')
    for option in board['options']: option['items'][0]['checked']='page'
    check('from search only' not in b.spoken(board),'all checked spoken stays concise')

def scenario_search_footers_follow_round_order():
    board=build(seed_v2()); board['rounds'].append(dict(mission_id='second'))
    for mid,html,at in [('second','second-footer',1),('mission','later-footer',3),('other','private-footer',0),('mission','first-footer',2)]:
        storage.finds_table.insert(dict(id=html,mission_id=mid,suggestions_html=html,at=at))
    check(b.view(board,{})['search_footers']==['first-footer','later-footer','second-footer'],'round then find order')

def scenario_v1_board_view_unchanged():
    fixture=json.loads((Path(__file__).parent/'fixtures/board_view_v1.json').read_text(encoding='utf-8'))
    for name,old in fixture['views'].items():
        stored=copy.deepcopy(old)
        for option in stored['options']:
            for item in option['items']:
                if item['image']: item['image']=item['image'].rsplit('/',1)[-1]
        expected=copy.deepcopy(old); expected['search_footers']=[]
        # Contract v3 keys arrive with their empty defaults; a stored slice-1 board draws as before.
        expected['can']={k:False for k in C.CAN_KEYS}
        expected.update(search=dict(state='off',label=None,used=0,cap=6,note=C.SEARCH_OFF,link=None,reason=None),rounds=[],
                        combine_with=[],purchase=None,dropped_count=0)
        # Contract v4: a read-only tray (nothing kept on a stored slice-1 board).
        multi=old['layout']=='options' and len(old['slots'])>1
        expected['tray']=dict(state=('partial' if old['keeps'] else 'none') if multi else 'shortlist',line=None,action=None,
                              shape=[],total=None,pieces=len(old['keeps']) if multi else len(old['shortlist']))
        for option in expected['options']:
            option.update(poll=dict(like=[],drop=[]),mine=None,dropped=False)
            if option['total']: option['total']['source']=None
            for item in option['items']:
                item.update(checked=None,missing=[],check_note=None)
                if item['price']:item['price']['source']=None
                for fact in item['facts']:fact['source']=None
        check(b.view(stored,{})==expected,name)
        check(b.counts(stored)==(0,0),'old sources are unknown')

def scenario_realweb_ambiguous_price_shown_first():
    for show in (['ages', 'hours'], ['sizes', 'shipping', 'ages', 'hours'], ['hours', 'price', 'ages']):
        action = seed_v2()
        lid = action['options'][0]['items'][0]['record']
        record = storage.lookups_table.get(lambda row: row['id'] == lid)
        record['facts'][0]['value'] = '$250 resident; $315 nonresident'
        storage.lookups_table.update(dict(price=None, facts=record['facts']), lambda row: row['id'] == lid)
        action['options'][0]['items'][0]['show'] = show
        item = b.view(build(action), {})['options'][0]['items'][0]
        check(item['price'] is None and item['facts'][0] ==
              dict(label='Price', value='$250 resident; $315 nonresident', source='search'), item)
        labels = {f['key']: f['label'] for f in record['facts']}
        expected = ['Price'] + [labels[key] for key in show if key != 'price']
        check([f['label'] for f in item['facts']] == expected[:C.MAX_FACTS], item)
    action = seed_v2()
    action['options'][0]['items'][0]['show'] = ['price', 'ages', 'hours']
    check(all(f['label'] != 'Price' for f in build(action)['options'][0]['items'][0]['facts']), 'parsed price has its own line')


def scenario_round4_filter_keys_before_cap_and_missing_labels():
    action = seed_v2()
    lid = action['options'][0]['items'][0]['record']
    row = storage.lookups_table.get(lambda r: r['id'] == lid)
    facts = [f for f in row['facts'] if f['key'] != 'sizes']
    facts[0]['value'] = '$250 resident; $315 nonresident'
    storage.lookups_table.update(dict(price=None, facts=facts, missing=['service_fee'], requested_labels={}), lambda r: r['id'] == lid)
    action['options'][0]['items'][0]['show'] = ['sizes', 'shipping', 'ages', 'hours', 'absent']
    item = b.view(build(action), {})['options'][0]['items'][0]
    check([f['label'] for f in item['facts']] == ['Price', 'Ships', 'Ages', 'Hours'], item)
    check(item['missing'] == ['Service fee'], item)


def scenario_round4_unusable_parsed_price_keeps_text():
    for amount, currency in ((0, 'USD'), (-1, 'USD'), (20, None)):
        action = seed_v2()
        lid = action['options'][0]['items'][0]['record']
        storage.lookups_table.update(dict(price=amount, currency=currency), lambda r: r['id'] == lid)
        action['options'][0]['items'][0]['show'] = []
        item = build(action)['options'][0]['items'][0]
        check(item['price'] is None and item['facts'] == [dict(label='Price', value='$118', source='search')], item)


def scenario_round6_detailed_refusal_notes():
    action = seed()
    action['options'][1].update(title='Satin Set', note='Costs $150')
    action['options'][2].update(note='Costs $170')
    fields, note = b.build_from_present(action, MISSION)
    check(fields is None and 'Option 2' in note and 'Satin Set' in note and '"$150"' in note, note)
    check('Option 3' in note and '"$170"' in note and len(note) <= 601, note)
    action = seed()
    storage.lookups_table.insert(dict(id='lk_ab12cd34ef', mission_id='other', url='https://demo.test/foreign'))
    for option in action['options'][:2]: option['items'][0]['lookup'] = 'lk_ab12cd34ef'
    fields, note = b.build_from_present(action, MISSION)
    check(fields is None and 'Option 1' in note and 'slot 1 (Shoes)' in note and 'lk_ab12cd34ef' in note
          and 'not from this mission' in note, note)
    action = seed()
    action['slots'].append({'role': 'Heels'})
    action['options'][1]['items'].append(dict(slot=1, lookup='lk_1111111111'))
    fields, note = b.build_from_present(action, MISSION)
    check(fields is None and 'Only 1 complete option remains (need 2)' in note, note)
    check('Option 1' in note and 'Option 3' in note and C.SINGLE_ITEM_REFUSAL in note, note)
    # Existing rules still allow a valid item with no displayed facts.
    action = seed(); action['options'][0]['items'][0]['show'] = ['absent']
    check(len(build(action)['options']) == 3, 'diagnostics must not create a new fact requirement')
    action = seed(); action['summary'] = 'From $118 to $99'
    fields, note = b.build_from_present(action, MISSION)
    check(fields is None and 'Board summary contains "$99"' in note, note)
    action = seed(); action['options'] *= 2
    for index, option in enumerate(action['options']):
        option.update(title='Long look name ' + 'x' * 45, note='Costs $150')
    fields, note = b.build_from_present(action, MISSION)
    check(fields is None and len(note) <= 600 and note.endswith('…'), note)


def two_dress_board(n=2):
    board=build();board['options']=board['options'][:n];board['slots'][0]['role']='Dress';return board

def scenario_counts_owner_text_one_removed():
    text='Put together five complete black band concert outfit options for your daughter, including three knee-length dress looks and two knee-length skirt and button-down shirt looks, each paired with plain opaque black tights and closed-toe Mary Jane block heels around 2 inches in size 6 that can ship ahead of December 10.'
    check(b.drop_wrong_counts(text,two_dress_board())=='','wrong sentence removed')

def scenario_counts_owner_text_two_kept():
    text='I assembled complete online band concert outfit options on your board for the December 10 concert, featuring black knee-length dress sets as well as knee-length pleated skirt and black button-down shirt combinations in girls size 14 and large, each paired with opaque black tights and closed-toe size 6 Mary Jane block heels around 2 inches.'
    check(b.drop_wrong_counts(text,two_dress_board())==text,'date sizes and measurements')

def scenario_counts_found_3_dresses():
    check(b.drop_wrong_counts('Found 3 dresses',two_dress_board(3))=='Found 3 dresses','three dress options')
    check(b.drop_wrong_counts('Found 3 dresses',two_dress_board())=='','two dress options')

def scenario_counts_ignore_sizes_money_measures_dates():
    for text in ('size 6 shoes','$40 for dresses','2-inch heels for looks','December 10 dress options','age 13 girls looks','sizes 14 dress options','Jan 10 looks','6 pm looks'):
        check(b.drop_wrong_counts(text,two_dress_board())==text,text)

def scenario_counts_ignore_non_counts():
    for text in ('a two-piece set','top 3 picks for looks','under 2 weeks for looks','one of these looks','2 days for looks',
                 'Each dress look pairs one dress with opaque tights and Mary Janes.',
                 'Pick one look and I can order it.', 'Keep one piece in each slot to finish a look.',
                 'Option 2 is the cheapest of the dresses.', 'Looks 1 and 2 are the dresses I like most.',
                 'Each look has 2 pairs of tights.', 'The shoes come in size 6 or 7 shoes.',
                 'Fits ages 10 to 14 dresses.', 'Fits sizes 6 and 7 dresses.', 'Fits sizes 6-7 dresses.',
                 'Number 2 is a dress.', 'No. 2 is a dress.', '#2 is a dress.', '3 kinds of dresses',
                 'Dresses: 3.', '2 of them dresses'):
        check(b.drop_wrong_counts(text,two_dress_board())==text,text)

def scenario_counts_split_after_month_only_before_non_date():
    for text,expected in (
            ('Everything ships before the concert in May. Five looks are on your board.','Everything ships before the concert in May.'),
            ('They arrive in June. I found 5 looks.','They arrive in June.'),
            ('All arrive by Jan. Found five looks.','All arrive by Jan.'),
            ('They arrive Dec. 10. I found 5 looks.','They arrive Dec. 10.'),
            ('No. Five looks are on your board.','No.'),
            ('No. 3 is a dress. I found 5 looks.','No. 3 is a dress.')):
        check(b.drop_wrong_counts(text,two_dress_board())==expected,(text,expected))

if __name__ == '__main__':
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith('scenario_'):
            try: fn(); print('PASS', name)
            except Exception: failed += 1; print('FAIL', name); traceback.print_exc()
    raise SystemExit(bool(failed))
