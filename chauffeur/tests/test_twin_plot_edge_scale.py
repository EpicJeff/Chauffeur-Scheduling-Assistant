"""Offline plot edge scale regressions; run as a plain Python script."""
import copy
import math
import os
import sys
import tempfile
import traceback

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_plot_edge_scale_')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from services import twin_place as tp, twin_reads, twin_register as tr
import test_twin_place_reads as place


def invented_plot():
    return dict(lot=[[.1, .1], [.6, .1], [.6, .6006666666666667], [.1, .6006666666666667]],
                street_edge=[0, 1], buildings=[],
                edges=[dict(edge=i, feet=feet) for i, feet in enumerate((100, 150.2, 100, 150.2))])


CROP = dict(box=[0, 0, 1, 1], master=[2000, 3000])


def parsed(answer):
    fragment, problems = twin_reads.parse('plot', answer)
    assert not problems, problems
    assert twin_reads._usable('plot', fragment, problems), fragment
    return fragment


def test_short_scale_segment_uses_printed_edges():
    # Synthetic survey coordinates reproducing the short scale-endpoint error.
    crop = dict(box=[0, 0, 1, 1], master=[1458, 2400])
    answer = dict(lot=[[.293, .3635], [.685, .3635], [.685, .7225], [.293, .7225]],
                  street_edge=[0, 1], buildings=[], edges=invented_plot()['edges'],
                  scale=dict(a=[.293, .6355], b=[.293, .7125], feet=150.2))
    fragment = parsed(answer)
    before = copy.deepcopy(fragment)
    reg = tp.plot_registration(crop, fragment)
    lot = [tr.apply(reg, tp.to_master(crop, p)) for p in fragment['lot']]
    assert abs(math.dist(lot[0], lot[1]) - 100) < .5, lot
    assert abs(math.dist(lot[1], lot[2]) - 150.2) < .5, lot
    bar = tr.from_dimension(tp.to_master(crop, answer['scale']['a']),
                            tp.to_master(crop, answer['scale']['b']), 150.2)
    disagreement = abs(bar / reg['scale'] - 1) * 100
    note = f'plot scale bar disagrees with printed lot edges by {disagreement:.0f}%; used the edges'
    assert note in reg.get('notes', []), reg
    assert fragment == before, 'registration must not mutate the read fragment'
    record = place.tpr.plot_read_record(dict(source='invented', page=1, box=None), crop, fragment)
    assert note in record['registration']['notes'], record


def test_edges_only_and_crop_aspect():
    for crop, expected in ((CROP, .1), (dict(box=[.2, .1, .8, .7], master=[2000, 3000]), 1 / 6)):
        fragment = parsed(invented_plot())
        reg = tp.plot_registration(crop, fragment)
        assert math.isclose(reg['scale'], expected), reg
        assert not reg.get('notes'), reg
    # Include edge n-1 -> 0, and require only one printed length.
    answer = invented_plot()
    answer['edges'] = [answer['edges'][-1]]
    assert math.isclose(tp.plot_registration(CROP, parsed(answer))['scale'], .1)


def test_scale_only_and_agreement_threshold():
    answer = invented_plot()
    answer.pop('edges')
    answer['scale'] = dict(a=[.1, .1], b=[.6, .1], feet=125)
    assert math.isclose(tp.plot_registration(CROP, parsed(answer))['scale'], .125)
    answer['edges'] = []
    assert math.isclose(tp.plot_registration(CROP, parsed(answer))['scale'], .125)
    answer['edges'] = invented_plot()['edges']
    for feet, warns in ((104.9, False), (105, False), (105.1, True),
                        (94.9, True), (95, False), (95.1, False)):
        answer['scale']['feet'] = feet
        reg = tp.plot_registration(CROP, parsed(answer))
        assert math.isclose(reg['scale'], .1), reg
        assert bool(reg.get('notes')) == warns, (feet, reg)
    # A subpixel scale bar cannot veto usable printed edge lengths.
    answer['scale']['b'] = [.10001, .1]
    assert math.isclose(tp.plot_registration(CROP, parsed(answer))['scale'], .1)
    answer.pop('edges')
    try:
        tp.plot_registration(CROP, parsed(answer))
    except ValueError:
        pass
    else:
        raise AssertionError('scale-only subpixel bars must still fail')


def test_disagreeing_edges_use_median():
    for scales, expected in (((.1, .1, .9), .1), ((.1, .12, .14, .8), .13)):
        answer = invented_plot()
        pixels = [tp.to_master(CROP, p) for p in answer['lot']]
        answer['edges'] = [dict(edge=i, feet=scale * math.dist(pixels[i], pixels[(i + 1) % 4]))
                           for i, scale in enumerate(scales)]
        reg = tp.plot_registration(CROP, parsed(answer))
        assert math.isclose(reg['scale'], expected), reg


def test_edge_validation_and_no_scale_source():
    for edge in (-1, 4, True, 1.0, '0', None):
        answer = invented_plot()
        answer['edges'] = [dict(edge=edge, feet=100)]
        fragment, problems = twin_reads.parse('plot', answer)
        assert problems and fragment.get('edges') == [], (edge, fragment, problems)
        assert not twin_reads._usable('plot', fragment, problems)
    for feet in (0, -1, True, '100', None, float('inf'), float('nan')):
        answer = invented_plot()
        answer['edges'] = [dict(edge=0, feet=feet)]
        fragment, problems = twin_reads.parse('plot', answer)
        assert problems and fragment.get('edges') == [], (feet, fragment, problems)
    answer = invented_plot()
    answer['lot'][1] = None
    fragment, problems = twin_reads.parse('plot', answer)
    assert not fragment.get('edges'), (fragment, problems)
    answer = invented_plot()
    answer.pop('edges')
    fragment, problems = twin_reads.parse('plot', answer)
    assert not twin_reads._usable('plot', fragment, problems)


def test_null_scale_sources_are_absent():
    for field in ('scale', 'edges'):
        answer = invented_plot()
        if field == 'edges':
            answer['scale'] = dict(a=[.1, .1], b=[.6, .1], feet=100)
        answer[field] = None
        fragment = parsed(answer)
        assert field not in fragment, fragment
        assert math.isclose(tp.plot_registration(CROP, fragment)['scale'], .1)
    for extra in ({}, {'scale': None}, {'edges': None}, {'scale': None, 'edges': None}):
        answer = invented_plot()
        answer.pop('edges')
        answer.update(extra)
        fragment, problems = twin_reads.parse('plot', answer)
        assert problems == ['plot.scale: expected printed edges or a scale dimension'], problems
        assert not twin_reads._usable('plot', fragment, problems)


def test_invalid_scale_has_no_redundant_missing_source_problem():
    for scale in ({}, {'a': [.1, .1], 'b': [.6, .1], 'feet': -1}, 'invalid'):
        answer = invented_plot()
        answer.pop('edges')
        answer['scale'] = scale
        fragment, problems = twin_reads.parse('plot', answer)
        assert any(p.startswith('plot.scale') for p in problems), problems
        assert 'plot.scale: expected printed edges or a scale dimension' not in problems, problems
        assert not twin_reads._usable('plot', fragment, problems)


def test_duplicate_edges_keep_first():
    answer = invented_plot()
    answer['edges'] = [dict(edge=0, feet=100), dict(edge=0, feet=900),
                       dict(edge=0, feet=800), dict(edge=1, feet=150.2)]
    before = copy.deepcopy(answer)
    fragment = parsed(answer)
    assert fragment['edges'] == [answer['edges'][0], answer['edges'][-1]], fragment
    assert math.isclose(tp.plot_registration(CROP, fragment)['scale'], .1)
    assert answer == before
    # The registration boundary also handles directly supplied fragments.
    assert math.isclose(tp.plot_registration(CROP, answer)['scale'], .1)


def test_subpixel_edges_skip_and_fall_back():
    answer = invented_plot()
    answer['lot'].insert(1, [.10001, .1])
    answer['street_edge'] = [1, 2]
    answer['edges'] = [dict(edge=0, feet=100), dict(edge=2, feet=150.2)]
    fragment = parsed(answer)
    before = copy.deepcopy(fragment)
    assert math.isclose(tp.plot_registration(CROP, fragment)['scale'], .1)
    assert fragment == before
    answer['edges'] = answer['edges'][:1]
    answer['scale'] = dict(a=[.1, .1], b=[.6, .1], feet=100)
    assert math.isclose(tp.plot_registration(CROP, parsed(answer))['scale'], .1)
    answer.pop('scale')
    try:
        tp.plot_registration(CROP, parsed(answer))
    except ValueError:
        pass
    else:
        raise AssertionError('no usable edges or scale must fail')


def test_edges_only_real_read_is_saved():
    place._setup()
    # Run the actual parse, usability, registration and persistence entry point.
    answer = invented_plot()
    def read(kind, images, context, **kwargs):
        return copy.deepcopy(answer)
    result = place.tpr.read_plot(reader=read)
    record = result['read']
    assert record['fragment']['edges'] == invented_plot()['edges'], record
    assert record['lot'] and record['registration']['scale'] > 0, record
    answer['scale'] = dict(a=[.1, .1], b=[.101, .1], feet=100)
    result = place.tpr.read_plot(reader=read)
    notes = result['read']['registration']['notes']
    assert 'used the edges' in notes[0], notes
    assert place._lot()['read']['registration']['notes'] == notes


def test_plot_prompt_requests_edges_and_optional_scale():
    text = ' '.join(twin_reads.PROMPTS['plot'].lower().split())
    for words in ('"edges"', 'lot[i]', 'lot[(i+1)', 'optional', 'printed length'):
        assert words in text, words


if __name__ == '__main__':
    tests = [v for k, v in list(globals().items()) if k.startswith('test_') and callable(v)]
    failed = 0
    for test in tests:
        try:
            test()
            print('PASS', test.__name__)
        except Exception:
            failed += 1
            print('FAIL', test.__name__)
            traceback.print_exc()
    print(f'{len(tests) - failed}/{len(tests)} passed')
    sys.exit(bool(failed))
