"""Offline facade read contract, including the real read entry point."""
import os
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('CHAUFFEUR_DATA_DIR', tempfile.mkdtemp(prefix='facade-read-'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_reads as reads, twin_cost, llm

CTX = {'photo': 3, 'side': 'front', 'photo_size': [1300, 900],
       'walls': [{'id': 'W1', 'level': 'main', 'from': [0, 0], 'to': [20, 0]}], 'corners': ['c1']}


def empty():
    return {key: [] for key in ('corners', 'floors', 'eaves', 'openings')}


def test_contract():
    assert 'facade_measure' in reads.PHOTO_MEASURES
    assert 'facade_measure' in reads.DIAGNOSTIC_KINDS
    assert 'facade_measure' not in reads.DRAFT_STREAM_KINDS
    assert reads.MAX_OUTPUT['facade_measure'] == 10000
    assert reads.THINKING['facade_measure'] == 'medium'
    assert reads.TIMEOUT['facade_measure'] == 300
    assert twin_cost.IMAGE_TOKENS['facade_measure'] == 3500
    with patch('services.storage.get_settings', return_value={}):
        assert twin_cost.estimate('facade_measure', 2) > 0
    fragment, problems = reads.parse('facade_measure', empty(), CTX)
    assert fragment == empty() and not problems
    assert reads._usable('facade_measure', fragment, problems)
    assert not reads._usable('facade_measure', {}, [])
    prompt = reads.PROMPTS['facade_measure']
    for text in ('bottom-left, bottom-right', 'top-right and top-left', 'Not garage doors',
                 'not a downspout', 'not a sloping gable edge', 'Do not estimate dimensions',
                 'one frame is one opening', 'bay:true', 'If a corner is hidden'):
        assert text in prompt, text


def test_parser():
    raw = {**empty(), 'walls_matched': 'ignored',
           'corners': [{'corner': 'c1', 'points': [[-25, 10], [20, 910]]},
                       {'corner': 'private-unknown', 'points': [[1, 2], [2, 3]]}],
           'floors': [{'wall': 'wrong', 'points': [[0, 0], [5, 0]]}],
           'openings': [
               {'wall': 'W1', 'kind': 'window', 'corners': [[20, 50], [40, 50], [40, None], None], 'bay': True},
               {'wall': 'W1', 'kind': 'door', 'corners': [[20, 50], [40, 50], None, None], 'bay': 'true'},
               {'wall': 'W1', 'kind': 'door', 'corners': [[20, 50], None, None, [20, 40]]},
               {'wall': 'W1', 'kind': 'window', 'corners': [[0, 0], [1, 1], [2, 2]]},
               {'wall': 'W1', 'kind': 'window', 'corners': [[0, 0], [float('inf'), 1], None, None]},
               {'wall': 'W1', 'kind': 'window', 'corners': [[-27, 0], [1, 1], None, None]},
               {'wall': 'W1', 'kind': 'window', 'corners': [[0, 0], [10**400, 1], None, None]}]}
    frag, problems = reads.parse('facade_measure', raw, CTX)
    assert len(frag['corners']) == 1 and not frag['floors']
    assert len(frag['openings']) == 2, frag
    assert frag['openings'][0]['corners'][2] is None
    assert frag['openings'][0]['bay'] is True and 'bay' not in frag['openings'][1]
    assert 'walls_matched' not in frag and len(problems) >= 6
    invalid, problems = reads.parse('facade_measure', {'openings': []}, CTX)
    assert not reads._usable('facade_measure', invalid, problems)


def test_read_entry():
    def reply(*args, **kwargs):
        return llm.decode_json_reply('Here are the visible marks.\n```json\n'+json.dumps(empty())+'\n```\nNothing else seen.',
                                     lenient=kwargs['strict_json']=='lenient')
    with patch('services.storage.get_settings', return_value={}), \
         patch('services.model_pools.credentials', return_value=('fake', 'fake')), \
         patch('services.model_pools.call_pool_json', side_effect=reply) as call, \
         patch.object(twin_cost, 'require_clear'), patch.object(twin_cost, 'record'):
        result = reads.read('facade_measure', [{'mime': 'image/png', 'b64': ''}] * 2,
                            CTX, run='invented', step='facade')
        assert not result.get('error'), result
        assert call.call_args.kwargs['strict_json'] == 'lenient'
        assert call.call_args.kwargs['max_output_tokens'] == 10000
        assert reads.read('facade_measure', [], CTX, run='invented', step='facade').get('error')


def test_recording_keys():
    spec = importlib.util.spec_from_file_location('facade_live_test', Path(__file__).resolve().parents[1]/'tools'/'twin_live.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    reader = object.__new__(module._BuildReader)
    reader.reads = reads
    assert reader._key('facade_measure', CTX, 'facade') == 'lot-facade_measure-3'
    assert reader._key('facade_measure', {**CTX, 'photo':4}, 'facade') != reader._key('facade_measure', CTX, 'facade')


TESTS = (test_contract, test_parser, test_read_entry, test_recording_keys)
if __name__ == '__main__':
    for test in TESTS:
        test()
        print('ok', test.__name__)
