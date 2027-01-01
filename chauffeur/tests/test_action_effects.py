"""Buttons that say what they do (docs/design/double-booked.md, section 6).

Run from chauffeur/:  python tests/test_action_effects.py
"""
from harness import check

from services import action_effects as ae


def scenario_targets_make_the_label():
    got = ae.describe('assign', {'person': 'Dana', 'thing': 'Thursday pickup'})
    check(got['label'] == 'Assign Dana to Thursday pickup', got)
    got = ae.describe('ask_pick', {'person': 'Dana', 'request': 'take Thursday pickup'})
    check(got['label'] == 'Ask Dana to take Thursday pickup', got)


def scenario_a_missing_target_never_leaves_a_hole():
    for kind in ae._WORDS:
        for targets in (None, {}, {'person': ''}, {'thing': None}, {'person': 'Dana'}):
            label = ae.describe(kind, targets)['label']
            check(label and '{' not in label and 'None' not in label, (kind, targets, label))


def scenario_a_brace_in_a_name_is_only_a_name():
    got = ae.describe('assign', {'person': '{thing}', 'thing': 'A  {0}\n{x}'})
    check(got['label'] == 'Assign {thing} to A {0} {x}', got)


def scenario_action_names_share_their_kind():
    check(ae.kind_of('reassign_driver') == ae.kind_of('assign') == 'assign', 'one kind')
    check(ae.describe('reassign_driver', {'person': 'D', 'thing': 'X'})
          == ae.describe('assign', {'person': 'D', 'thing': 'X'}), 'same words')


def scenario_every_proposable_action_is_worded():
    from services import chat_actions
    unworded = [a for a in chat_actions.ADMIN_ACTIONS if ae.kind_of(a) == 'run']
    check(not unworded, f'no words for {unworded}')


def scenario_an_unknown_action_never_sounds_safe():
    got = ae.describe('something_new')
    check(got['kind'] == 'run' and 'as soon as you tap' in got['effect'], got)
    for bad in (None, '', 7):
        check(ae.describe(bad)['kind'] == 'run', bad)


def scenario_only_kinds_that_change_nothing_say_so():
    calm = {k for k, w in ae._WORDS.items()
            if 'Nothing changes yet' in w[2] or 'Nothing is sent yet' in w[2]}
    check(calm == {'ask_pick', 'message', 'prepare', 'discuss', 'open'}, calm)


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('scenario_'):
            fn()
            print('PASS', name)
