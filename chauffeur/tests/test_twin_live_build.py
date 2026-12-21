"""Offline end-to-end local place builds. Run as a plain Python script."""
import builtins
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
import time
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_live_build_')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_twin_live_tool import _tool, _keys, _pdf, check
from test_twin_build_draft_replay import ReplayReader, recorded, _jpeg
from services import twin_store, twin_cost
import test_twin_build as engine_tests

SECRET = 'sk-SECRET-claude_api_key.txt'


def model_difference(a, b, path='model'):
    if type(a) is not type(b):
        return f'{path}: {type(a)} != {type(b)}'
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return f'{path}: keys differ'
        return next((why for k in a if (why := model_difference(a[k], b[k], path + '.' + k))), '')
    if isinstance(a, list):
        if len(a) != len(b):
            return f'{path}: lengths differ'
        return next((why for i, (x, y) in enumerate(zip(a, b))
                     if (why := model_difference(x, y, path + f'[{i}]'))), '')
    return f'{path}: {a!r} != {b!r}' if a != b else ''


class Reader(ReplayReader):
    def __init__(self):
        super().__init__(recorded('draft-pool-house.json'), recorded('draft_rooms-pool-house.json'))

    def __call__(self, kind, images, context, *, run, step):
        if kind == 'sheet_roles':
            result = {'pages': [{'page': 1, 'role': 'floor', 'level': 'Main'},
                                {'page': 2, 'role': 'floor', 'level': 'Loft'},
                                {'page': 3, 'role': 'roof', 'level': None}]}
            self.kinds.append(kind)
        else:
            result = super().__call__(kind, images, context, run=run, step=step)
        twin_cost.record('step:' + kind, [{'model': 'anthropic:claude-sonnet-5-5',
                         'input_tokens': 2000, 'output_tokens': 100}], run)
        result['diagnostic'] = SECRET
        return result


def inputs(root):
    pdf = Path(_pdf())
    photo = root / 'photo.jpg'
    photo.write_bytes(_jpeg())
    return dict(buildings=[f'pool-house:pool_house:Pool House={pdf}',
                           f'main-house:main_house:Main House={pdf}:1,2,3'],
                plot=str(pdf) + ':1', photos=[photo],
                photo_building=[f'main-house={photo}'])


def run(root, *, reader=None, replay=None, budget=10, ceiling=lambda kind: .01,
        stream_reader=None, roles=None):
    engine_tests._fresh()
    return _tool().build_place(**inputs(root), budget=budget, models=['claude'],
        key_dir=None if replay else _keys(), record_dir=None if replay else root / 'reads',
        replay_dir=replay, out=root / 'generated.chauffeur-house.json', reader=reader,
        stream_reader=stream_reader, ceiling=ceiling, roles=roles)


def scenario_record_replay_and_redaction():
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_case_'))
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        first = run(root, reader=Reader())
    check(first == 0, (first, output.getvalue(), (root / 'generated.chauffeur-house.json.notes.txt').read_text()))
    doc = json.loads((root / 'generated.chauffeur-house.json').read_text())
    check(len(doc['model']['buildings']) == 2, doc.keys())
    notes = (root / 'generated.chauffeur-house.json.notes.txt').read_text()
    check('lot_placement' in notes and 'accept' in notes and 'sheet_roles' in notes, notes)
    steps = json.loads(notes.split('Step log:\n', 1)[1])
    check([s['part'] for s in steps] == ['lot', 'pool-house', 'main-house'], steps)
    for state in steps:
        for event in state['events']:
            if event['type'] == 'pause':
                check(f"Answered {state['part']}/{event['step']} {event['kind']}" in notes,
                      'every actual pause answered and logged')
    tags = doc['state']['place']['photo_tags']
    check(list(tags.values()) == [['main-house']], tags)
    footprints = doc['state']['place']['buildings']
    check(any(b['id'] == 'main-house' and b.get('footprint_from') == 'plot'
              for b in footprints), 'named plot footprint accepted through setup service')
    saved = list((root / 'reads').glob('*.json'))
    check(saved, 'model answers recorded')
    for path in saved:
        row = json.loads(path.read_text())
        check({'answer', 'usage', 'model', 'kind', 'step', 'context_digest'} <= row.keys(), row.keys())
    check(SECRET not in output.getvalue(), 'stdout redacted')
    check(all(SECRET not in p.read_text() for p in [*saved, root / 'generated.chauffeur-house.json',
               root / 'generated.chauffeur-house.json.notes.txt']), 'artifacts redacted')
    original_import = builtins.__import__

    def guard(name, *args, **kwargs):
        check(name not in ('anthropic', 'openai', 'google.genai'), 'provider imported in replay')
        return original_import(name, *args, **kwargs)

    with (patch('builtins.__import__', guard),
          patch('services.twin_reads.read', side_effect=AssertionError('paid read')),
          patch('services.twin_reads.read_stream', side_effect=AssertionError('paid stream'))):
        check(run(root, replay=root / 'reads') == 0, 'replay completes')
        replayed = json.loads((root / 'generated.chauffeur-house.json').read_text())
        check(doc['model'] == replayed['model'], 'identical generated model JSON')
        # Exercise the actual CLI in a new process with fresh storage and no keys.
        args = inputs(root)
        command = [sys.executable, str(_tool().ROOT / 'tools' / 'twin_live.py'), 'build']
        for building in args['buildings']:
            command.extend(['--building', building])
        command.extend(['--plot', args['plot'], '--photos', str(args['photos'][0]),
                        '--photo-building', args['photo_building'][0], '--replay', str(root / 'reads'),
                        '--out', str(root / 'cli.json'), '--data-dir', str(root / 'cli-data')])
        completed = subprocess.run(command, capture_output=True, text=True, timeout=120)
        check(completed.returncode == 0 and 'Spent $0.0000' in completed.stdout,
              (completed.returncode, completed.stdout, completed.stderr))
        check(doc['model'] == json.loads((root / 'cli.json').read_text())['model'],
              model_difference(doc['model'], json.loads((root / 'cli.json').read_text())['model']))
        missing = sorted(saved)[0]
        missing.unlink()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            check(run(root, replay=root / 'reads') == 1, 'missing read fails')
        check(missing.stem in output.getvalue(), output.getvalue())


def scenario_budget_and_unsafe_storage():
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_budget_'))
    reader = Reader()
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        check(run(root, reader=reader, budget=.001) == 1, 'budget stops build')
    check(not reader.kinds and 'stopped: budget' in output.getvalue(), output.getvalue())
    # Use the real pricing ceiling as well as the injected deterministic one.
    with contextlib.redirect_stdout(output):
        check(run(root, reader=reader, budget=0, ceiling=None) == 1, 'default ceiling stops before read')
    check(not reader.kinds, 'no paid call below the first real ceiling')
    tool = _tool()
    with patch.dict(os.environ, {'CHAUFFEUR_DATA_DIR': str(tool.ROOT / 'data' / 'scratch')}):
        try:
            tool._local_services()
        except ValueError as exc:
            check('chauffeur/data' in str(exc), str(exc))
        else:
            raise AssertionError('unsafe storage accepted')


def scenario_pause_decisions():
    tool = _tool()
    for kind in ('scale_outline', 'level_registration', 'lot_placement'):
        notes = []
        tool._accept_build_pause({'id': 'fake', 'part': 'house',
                'pause': {'kind': kind, 'step': 'test', 'registration': {'scale': 1},
                          'transform': {'position': [0, 0], 'rotation': 0}}},
                lambda *args: notes.append(args), notes=[])
        check(notes == [('fake', 'test', {'accept': True})], notes)
    for pause in ({'kind': 'draft', 'step': 'draft', 'registration': None},
                  {'kind': 'unknown', 'step': 'x'},
                  {'kind': 'lot_placement', 'step': 'fit', 'registration': None}):
        try:
            tool._accept_build_pause({'id': 'fake', 'pause': pause}, lambda *a: None, notes=[])
        except ValueError as exc:
            check(pause['kind'] in str(exc), str(exc))
        else:
            raise AssertionError('pause without suggestion accepted')


def scenario_stream_record_replay():
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_stream_'))
    reader = Reader()
    calls = []

    def stream(kind, context, images, *, run, step, cancel, on_text, on_reset):
        calls.append(kind)
        on_text('{"discarded":true}')
        on_reset()
        answer = reader(kind, images, context, run=run, step=step)
        text = json.dumps(answer)
        # Deliberately split the credential between deltas.
        offset = text.index(SECRET) + 5
        on_text(text[:offset])
        on_text(text[offset:])
        return answer

    check(run(root, reader=reader, stream_reader=stream) == 0, 'stream build completes')
    model = json.loads((root / 'generated.chauffeur-house.json').read_text())['model']
    check('draft' in calls, calls)
    check(any('reset' in str(json.loads(p.read_text()).get('stream'))
              for p in (root / 'reads').glob('*.json')), 'stream retry saved')
    for path in (root / 'reads').glob('*.json'):
        row = json.loads(path.read_text())
        check(SECRET not in ''.join(e.get('text', '') for e in row.get('stream', [])),
              'credential split between chunks is scrubbed')
    check(run(root, replay=root / 'reads') == 0, 'stream replay completes')
    check(model == json.loads((root / 'generated.chauffeur-house.json').read_text())['model'],
          'stream replay has same model')


def scenario_roles_and_terminal_pause():
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_roles_'))
    roles = root / 'roles.json'
    roles.write_text(json.dumps({bid: [{'page': 1, 'role': 'floor', 'level': 'Main'},
                                     {'page': 2, 'role': 'floor', 'level': 'Loft'},
                                     {'page': 3, 'role': 'roof', 'level': None}]
                                 for bid in ('pool-house', 'main-house')}))
    reader = Reader()
    check(run(root, reader=reader, roles=roles) == 0, 'explicit roles build completes')
    check('sheet_roles' not in reader.kinds, reader.kinds)
    model = json.loads((root / 'generated.chauffeur-house.json').read_text())['model']
    check(run(root, replay=root / 'reads', roles=roles) == 0, 'explicit roles replay completes')
    check(model == json.loads((root / 'generated.chauffeur-house.json').read_text())['model'],
          'explicit roles replay has same model')

    # Run an actual engine pause with no usable draft suggestion; do not invent
    # an acceptance or loop forever. Stub only that read, not the engine.
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_no_suggestion_'))
    bad = Reader()
    def no_draft(kind, images, context, *, run, step):
        if kind in ('draft', 'draft_level'):
            return {'building': {'levels': [], 'walls': [], 'openings': [], 'roof': {'sections': []}}}
        return bad(kind, images, context, run=run, step=step)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        check(run(root, reader=no_draft) == 1, 'unusable draft stops')
    check('Pause draft: no suggestion to accept' in output.getvalue(), output.getvalue())


def scenario_repeated_keys_and_error_redaction():
    tool = _tool()
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_reader_'))
    pools, storage, costs, reads, _, _ = tool._local_services()
    wrapper = tool._BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
        budget=1, model='claude', secrets=[SECRET], record_dir=root / 'reads', replay_dir=None,
        reader=lambda *a, **kw: {'error': SECRET}, ceiling=lambda kind: .01)
    for _ in range(2):
        check(wrapper('outline', [], {'building': {'id': 'a'}}, run='test', step='outline:L1')
              == {'error': '[redacted]'}, 'error answer recorded and scrubbed before use')
    names = sorted(p.name for p in (root / 'reads').glob('*.json'))
    check(names == ['a-outline-L1-2.json', 'a-outline-L1.json'], names)
    replay = tool._BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
        budget=0, model='claude', secrets=[], record_dir=None, replay_dir=root / 'reads')
    for _ in range(2):
        check(replay('outline', [], {'building': {'id': 'a'}}, run='test', step='outline:L1')
              == {'error': '[redacted]'}, 'repeated key replayed in order')
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_exception_'))
    def secret_error(*args, **kwargs):
        raise ValueError('Provider failed: ' + SECRET)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        check(run(root, reader=secret_error) == 1, 'provider error stops build')
    check(SECRET not in output.getvalue() and '[redacted]' in output.getvalue(), output.getvalue())
    check(SECRET not in (root / 'generated.chauffeur-house.json.notes.txt').read_text(),
          'exception redacted in notes')


def scenario_concurrent_budget_and_paired_keys():
    tool = _tool()
    pools, storage, costs, reads, _, _ = tool._local_services()
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_concurrent_'))
    calls, failures = [], []
    def charged(kind, images, context, *, run, step):
        calls.append(kind)
        time.sleep(.05)
        costs.record('step:' + kind, [{'model': 'anthropic:claude-sonnet-5-5',
                     'input_tokens': 5000, 'output_tokens': 200}], run)
        return {'materials': {}}
    wrapper = tool._BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
        budget=.02, model='claude', secrets=[], record_dir=root / 'budget', replay_dir=None,
        reader=charged, ceiling=lambda kind: .015)
    def invoke(step):
        try:
            wrapper('finishes', [], {'building': {'id': 'a'}}, run='test', step=step)
        except RuntimeError as exc:
            failures.append(str(exc))
    workers = [threading.Thread(target=invoke, args=(f'finish-{i}',)) for i in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    check(calls == ['finishes'] and len(failures) == 1 and 'stopped: budget' in failures[0],
          (calls, failures))
    wrapper = tool._BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
        budget=1, model='claude', secrets=[], record_dir=root / 'paired', replay_dir=None,
        reader=lambda kind, *a, **kw: {'kind': kind}, ceiling=lambda kind: .001)
    # Force the reverse scheduling order, then retry: never swap or overwrite.
    for kind in ('draft', 'outline', 'draft'):
        wrapper(kind, [], {'building': {'id': 'a'}}, run='test', step='draft')
    saved = {p.stem: json.loads(p.read_text())['kind'] for p in (root / 'paired').glob('*.json')}
    check(saved == {'a-draft': 'outline', 'a-draft-2': 'draft', 'a-draft-3': 'draft'}, saved)


if __name__ == '__main__':
    import traceback
    failed = 0
    for fn in (scenario_record_replay_and_redaction, scenario_budget_and_unsafe_storage,
               scenario_pause_decisions, scenario_stream_record_replay,
               scenario_roles_and_terminal_pause, scenario_repeated_keys_and_error_redaction,
               scenario_concurrent_budget_and_paired_keys):
        try:
            fn()
            print('ok', fn.__name__)
        except Exception:
            failed += 1
            traceback.print_exc()
    sys.exit(bool(failed))
