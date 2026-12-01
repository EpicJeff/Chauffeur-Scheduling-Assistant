"""Contract tests for services/study_check.py: answers are checked, never
self-reported (owner rule 2026-12-01).

Load-bearing properties: an uncheckable answer shape is dropped by the
sanitizer; code decides choice/number/term outright (no model call); a
spelling slip is forgiven unless spelling is the point; units convert;
short/explain fall to the grader only when code cannot decide; a grader
failure is 'pending', never right and never wrong.

Run from chauffeur/:  python tests/test_study_check.py
"""
from unittest import mock

from harness import check  # noqa: F401  (harness isolates CHAUFFEUR_DATA_DIR)

from services import study_check as sc, model_pools


def _term(correct, accept=(), exact=False):
    return sc.sanitize_answer({'kind': 'term', 'correct': correct,
                               'accept': list(accept), 'exact_spelling': exact,
                               'why': 'because'})


def scenario_sanitize_drops_uncheckable():
    assert sc.sanitize_answer({'kind': 'essay', 'correct': 'x'}) is None
    assert sc.sanitize_answer({'kind': 'term', 'correct': '  '}) is None
    assert sc.sanitize_answer({'kind': 'choice', 'correct': 'b',
                               'choices': ['a', 'b'], 'correct_index': 5}) is None
    assert sc.sanitize_answer({'kind': 'choice', 'correct': 'a',
                               'choices': ['a'], 'correct_index': 0}) is None
    assert sc.sanitize_answer({'kind': 'number', 'correct': 'five'}) is None
    assert sc.sanitize_answer({'kind': 'explain', 'correct': 'x',
                               'key_points': []}) is None
    a = sc.sanitize_answer({'kind': 'term', 'correct': 'x' * 500,
                            'accept': ['', 'y'] + ['z'] * 20, 'exact_spelling': 'yes',
                            'why': 'w' * 900})
    assert a and len(a['correct']) == sc.MAX_TEXT and a['accept'][0] == 'y'
    assert len(a['accept']) <= sc.MAX_ACCEPT and a['exact_spelling'] is True
    assert len(a['why']) == sc.MAX_WHY


def scenario_choice_and_number_in_code():
    ch = sc.sanitize_answer({'kind': 'choice', 'correct': 'Mitochondria',
                             'choices': ['Nucleus', 'Mitochondria', 'Ribosome'],
                             'correct_index': 1, 'why': 'powerhouse'})
    assert sc.check_local(ch, 1)['status'] == 'right'
    assert sc.check_local(ch, 0)['status'] == 'wrong'
    num = sc.sanitize_answer({'kind': 'number', 'correct': '5 kg', 'value': 5,
                              'tolerance': 0.01, 'unit': 'kg', 'why': 'm=F/a'})
    for given, want in [('5', 'right'), ('5.0 kg', 'right'), ('5000 g', 'right'),
                        ('4.9 kg', 'wrong'), ('5 m', 'wrong'), ('five-ish', 'wrong')]:
        got = sc.check_local(num, given)
        assert got['status'] == want and got['by'] == 'code', (given, got)


def scenario_terms_and_spelling():
    t = _term('Photosynthesis', accept=['photo-synthesis'])
    assert sc.check_local(t, '  the photosynthesis. ')['status'] == 'right'
    slip = sc.check_local(t, 'photosynthesys')
    assert slip['status'] == 'right' and 'spelled' in (slip['note'] or '')
    assert sc.check_local(t, 'respiration')['status'] == 'wrong'
    spelling = _term('necessary', exact=True)
    assert sc.check_local(spelling, 'neccessary')['status'] == 'wrong'
    assert sc.check_local(_term('cell'), 'cel')['status'] == 'wrong'   # short word: no slack
    assert sc.check_local(_term('H2O'), 'H20')['status'] == 'wrong'    # digits: no slack


def scenario_short_and_explain_fall_to_grader():
    short = sc.sanitize_answer({'kind': 'short', 'correct': 'It traps heat',
                                'key_points': ['traps heat'], 'why': 'w'})
    assert sc.check_local(short, 'it traps heat')['status'] == 'right'
    assert sc.check_local(short, 'greenhouse gases keep warmth in')['status'] == 'undecided'
    ex = sc.sanitize_answer({'kind': 'explain', 'correct': 'x',
                             'key_points': ['cause', 'effect'], 'why': 'w'})
    assert sc.check_local(ex, '')['status'] == 'wrong'
    assert sc.check_local(ex, 'because of things')['status'] == 'undecided'


def scenario_grader_and_pending():
    ex = sc.sanitize_answer({'kind': 'explain', 'correct': 'x',
                             'key_points': ['cause', 'effect'], 'why': 'w'})
    with mock.patch.object(model_pools, 'credentials', return_value=('m', 'k')), \
         mock.patch.object(model_pools, 'call_pool_json',
                           return_value={'right': False, 'missing': ['effect'],
                                         'note': 'Say what happens next.'}) as call:
        got = sc.check('Why?', ex, 'because of the cause', settings={})
        assert got['status'] == 'wrong' and got['by'] == 'grader'
        assert got['missing'] == ['effect']
        assert call.call_args.args[0] == 'background'
        assert call.call_args.kwargs.get('background') is False
    with mock.patch.object(model_pools, 'credentials', return_value=('m', 'k')), \
         mock.patch.object(model_pools, 'call_pool_json',
                           return_value={'error': 'deferred', 'deferred': True}):
        assert sc.check('Why?', ex, 'because', settings={})['status'] == 'pending'
    with mock.patch.object(model_pools, 'credentials', return_value=('m', 'k')), \
         mock.patch.object(model_pools, 'call_pool_json', side_effect=RuntimeError('x')):
        assert sc.check('Why?', ex, 'because', settings={})['status'] == 'pending'
    # Code-decided answers never reach the grader.
    with mock.patch.object(model_pools, 'call_pool_json') as call:
        sc.check('Q', _term('cell'), 'cell', settings={})
        assert not call.called


SCENARIOS = [
    scenario_sanitize_drops_uncheckable,
    scenario_choice_and_number_in_code,
    scenario_terms_and_spelling,
    scenario_short_and_explain_fall_to_grader,
    scenario_grader_and_pending,
]

if __name__ == "__main__":
    import traceback
    failed = 0
    for fn in SCENARIOS:
        try:
            fn()
            print(f"PASS  {fn.__name__}")
        except Exception:
            failed += 1
            print(f"FAIL  {fn.__name__}")
            traceback.print_exc()
    raise SystemExit(1 if failed else 0)
