"""Offline end-to-end local place builds. Run as a plain Python script."""
import builtins
import contextlib
import io
import json
import math
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
from unittest.mock import call, patch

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
    def __init__(self, draft=None, rooms=None):
        super().__init__(recorded('draft-pool-house.json') if draft is None else draft,
                         recorded('draft_rooms-pool-house.json') if rooms is None else rooms)

    def __call__(self, kind, images, context, *, run, step):
        if kind == 'sheet_roles':
            result = {'pages': [{'page': 1, 'role': 'floor', 'level': 'Main'},
                                {'page': 2, 'role': 'floor', 'level': 'Loft'},
                                {'page': 3, 'role': 'roof', 'level': None}]}
            self.kinds.append(kind)
        elif kind == 'heights':
            self.kinds.append(kind)
            result = {'photos': []}
        elif kind == 'roof_measure':
            self.kinds.append(kind)
            result = {'photos': [], 'unsupported': []}
        elif kind == 'facade_measure':
            self.kinds.append(kind)
            result = {'corners': [], 'floors': [], 'eaves': [], 'openings': []}
        else:
            result = super().__call__(kind, images, context, run=run, step=step)
        twin_cost.record('step:' + kind, [{'model': 'anthropic:claude-sonnet-5-5',
                         'input_tokens': 2000, 'output_tokens': 100}], run)
        result['diagnostic'] = SECRET
        return result


def inputs(root):
    pdf = Path(_pdf(pages=5))
    photo = root / 'photo.jpg'
    photo.write_bytes(_jpeg())
    return dict(buildings=[f'pool-house:pool_house:Pool House={pdf}',
                           f'main-house:main_house:Main House={pdf}:1,2,3,4,5'],
                plot=str(pdf) + ':1', photos=[photo],
                photo_building=[f'main-house={photo}'])


def run(root, *, reader=None, replay=None, resume=None, budget=10, ceiling=lambda kind: .01,
        stream_reader=None, roles=None, tool=None):
    engine_tests._fresh()
    return (tool or _tool()).build_place(**inputs(root), budget=budget, models=['claude'],
        key_dir=None if replay else _keys(), record_dir=None if replay or resume else root / 'reads',
        replay_dir=replay, resume_dir=resume, out=root / 'generated.chauffeur-house.json', reader=reader,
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
    roof_reads = [(path.stem, json.loads(path.read_text())['kind']) for path in sorted(saved)]
    check([(key, kind) for key, kind in roof_reads if kind in ('photo_map', 'roof_observe')] == [
        ('main-house-draft-3', 'photo_map'), ('main-house-draft-4', 'roof_observe'),
    ], roof_reads)
    check([(key, kind) for key, kind in roof_reads if kind == 'roof_measure'] ==
          [('main-house-roof_measure', 'roof_measure')], roof_reads)
    for path in saved:
        row = json.loads(path.read_text())
        check({'answer', 'usage', 'model', 'kind', 'step', 'context_digest'} <= row.keys(), row.keys())
        check(not (row['kind'] == 'outline' and row['step'] == 'draft'),
              'disposable first look must not be recorded')
    check(notes.count('Skipping disposable first-look outline reads') == 1, notes)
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


def scenario_heights_record_resume_and_legacy_replay():
    class HeightsReader(Reader):
        def __init__(self):
            polygon = [[.2, .2], [.45, .2], [.45, .5], [.2, .5]]
            super().__init__(engine_tests.draft_answer(polygon), {'rooms': [], 'walls': []})

        def __call__(self, kind, images, context, *, run, step):
            if kind == 'heights':
                self.kinds.append(kind)
                lid = context['levels'][0]['id']
                return {'photos': [{'photo': 0, 'reference': {'kind': 'garage_7', 'bottom': 200, 'top': 130},
                                    'levels': {lid: {'floor': 200, 'plate': 101}}}]}
            return super().__call__(kind, images, context, run=run, step=step)

    def levels(root):
        model = json.loads((root / 'generated.chauffeur-house.json').read_text())['model']
        return next(b for b in model['buildings'] if b['id'] == 'main-house')['levels']

    def ceiling(root):
        return levels(root)[0]['ceiling']

    class FailingHeightsReader(HeightsReader):
        def __call__(self, kind, images, context, *, run, step):
            if kind == 'heights':
                self.kinds.append(kind)
                raise OSError('height fixture timed out: ' + SECRET)
            return super().__call__(kind, images, context, run=run, step=step)

    root = Path(tempfile.mkdtemp(prefix='twin_live_heights_'))
    recordings = root / 'reads'
    path = recordings / 'main-house-heights.json'
    check(run(root, reader=FailingHeightsReader()) == 0 and ceiling(root) == 9, 'fallback build')
    notes = (root / 'generated.chauffeur-house.json.notes.txt').read_text()
    check('height fixture timed out' in notes and SECRET not in notes, 'failure reason is logged and redacted')
    check(not list(recordings.glob('main-house-heights*.json')), 'failed heights replies were not recorded')
    check(run(root, replay=recordings) == 0 and ceiling(root) == 9, 'old replay keeps draft height')
    notes = (root / 'generated.chauffeur-house.json.notes.txt').read_text()
    check('Missing optional recording main-house-heights; kept draft heights.' in notes, 'legacy replay log')
    reader = HeightsReader()
    check(run(root, resume=recordings, reader=reader) == 0, 'resume after failed heights')
    check(reader.kinds == ['heights', 'heights'], reader.kinds)
    saved = path.read_bytes()
    second = recordings / 'main-house-heights-2.json'
    check(second.exists() and not (recordings / 'main-house-heights-3.json').exists(), 'two agreeing reads')
    check(json.loads(saved)['kind'] == 'heights' and ceiling(root) == 10, 'recorded measured height')
    recorded_levels = levels(root)
    check(not (recordings / 'pool-house-heights.json').exists(), 'untagged building')
    second.unlink()
    legacy = json.loads(saved)
    legacy.pop('height_read')
    path.write_text(json.dumps(legacy), encoding='utf-8')
    check(run(root, replay=recordings) == 0 and levels(root) == recorded_levels, 'old single reply keeps the levels')
    notes = (root / 'generated.chauffeur-house.json.notes.txt').read_text()
    check(notes.count('Missing optional recording main-house-heights-') == 1, notes)
    check('Only one photo read could measure' not in notes, 'a legacy single read keeps its original evidence')
    reader = HeightsReader()
    check(run(root, resume=recordings, reader=reader) == 0, 'resume with missing second heights read')
    check(reader.kinds == ['heights'] and ceiling(root) == 10, reader.kinds)
    reader = HeightsReader()
    check(run(root, resume=recordings, reader=reader) == 0 and not reader.kinds, 'resume with recorded heights')
    empty = json.dumps({'kind': 'heights', 'step': 'draft', 'answer': {'photos': []}})
    path.write_text(empty, encoding='utf-8')
    reader = HeightsReader()
    check(run(root, resume=recordings, reader=reader) == 0, 'resume with a recorded empty heights answer')
    check(reader.kinds == ['heights'] and ceiling(root) == 10, (reader.kinds, ceiling(root)))
    check(path.read_text(encoding='utf-8') == empty, 'empty recording was preserved')
    for answer in ({'error': 'old failure'}, {'error': True}, {'error': '', 'photos': []}, {'photos': None}):
        path.write_text(json.dumps({'kind': 'heights', 'step': 'draft', 'answer': answer}), encoding='utf-8')
        reader = HeightsReader()
        check(run(root, resume=recordings, reader=reader) == 0, 'resume with an unusable heights recording')
        check(reader.kinds == ['heights'] and path.read_bytes() == saved and ceiling(root) == 10,
              (answer, reader.kinds))

    class FirstReadFails(HeightsReader):
        def __call__(self, kind, images, context, *, run, step):
            if kind == 'heights' and 'heights' not in self.kinds:
                self.kinds.append(kind)
                return {'error': 'fixture failure on first read'}
            return super().__call__(kind, images, context, run=run, step=step)

    root = Path(tempfile.mkdtemp(prefix='twin_live_height_gap_'))
    recordings = root / 'reads'
    reader = FirstReadFails()
    check(run(root, reader=reader) == 0 and ceiling(root) == 10, 'build with failed first read')
    recorded_levels = levels(root)
    check(reader.kinds.count('heights') == 3, reader.kinds)
    check(sorted(p.name for p in recordings.glob('main-house-heights*.json')) ==
          ['main-house-heights-2.json', 'main-house-heights-3.json'], 'failed first read leaves its ordinal empty')
    check(run(root, replay=recordings) == 0 and levels(root) == recorded_levels, 'replay with failed first read')
    notes = (root / 'generated.chauffeur-house.json.notes.txt').read_text()
    check('Replayed main-house-heights-2.' in notes and 'Replayed main-house-heights-3.' in notes and
          'Replayed main-house-heights.' not in notes, notes)


def scenario_roof_contract_resume_refreshes_once():
    from services import model_pools, storage, twin_reads

    engine_tests._fresh()
    tool = _tool()
    answer = {'photos': [], 'unsupported': []}
    context = {'building': {'id': 'invented'}, 'photo_sizes': [[120, 90]], 'overlay_photos': []}
    calls = []

    def read(kind, images, ctx, *, run, step):
        calls.append(kind)
        return answer

    with tempfile.TemporaryDirectory(prefix='twin_live_roof_contract_') as root:
        recordings = Path(root)
        path = recordings / 'invented-roof_measure.json'
        old = {'answer': answer, 'kind': 'roof_measure', 'step': 'draft', 'roof_contract': 1}
        path.write_text(json.dumps(old), encoding='utf-8')
        options = dict(reads=twin_reads, costs=twin_cost, pools=model_pools, storage=storage, budget=1,
                       model='claude', secrets=[], record_dir=None, reader=read, ceiling=lambda kind: .01)
        invoke = ('roof_measure', [], context)
        replay = tool._BuildReader(**options, replay_dir=recordings)
        check(replay(*invoke, run='test', step='draft') == answer and not calls, 'legacy offline replay is free')
        resume = tool._BuildReader(**options, replay_dir=None, resume_dir=recordings)
        check(resume(*invoke, run='test', step='draft') == answer, 'contract 1 reply refreshes')
        check(json.loads(path.read_text(encoding='utf-8'))['roof_contract'] == 3, 'contract 3 is recorded')
        resume = tool._BuildReader(**options, replay_dir=None, resume_dir=recordings)
        check(resume(*invoke, run='test', step='draft') == answer and calls == ['roof_measure'],
              'the next resume reuses the contract 3 reply')
        old['roof_contract'] = 2
        path.write_text(json.dumps(old), encoding='utf-8')
        replay = tool._BuildReader(**options, replay_dir=recordings)
        check(replay(*invoke, run='test', step='draft') == answer and len(calls) == 1, 'contract 2 replay stays free')
        resume = tool._BuildReader(**options, replay_dir=None, resume_dir=recordings)
        check(resume(*invoke, run='test', step='draft') == answer and len(calls) == 2, 'contract 2 also refreshes')


def scenario_gable_trace_record_resume_and_legacy_skip():
    from services import model_pools, storage, twin_reads
    from services.twin_roof_gables import GABLE_CONTRACT

    engine_tests._fresh()
    tool = _tool()
    answer = {'gables': []}
    context = {'building': {'id': 'invented'}, 'crops': []}
    calls = []
    with tempfile.TemporaryDirectory(prefix='twin_live_gable_contract_') as root:
        recordings = Path(root)
        options = dict(reads=twin_reads, costs=twin_cost, pools=model_pools, storage=storage, budget=1,
                       model='claude', secrets=[], record_dir=None,
                       reader=lambda kind, *a, **kw: calls.append(kind) or answer, ceiling=lambda kind: .01)
        invoke = ('gable_trace', [], context)
        replay = tool._BuildReader(**options, replay_dir=recordings)
        check(replay._key('gable_trace', context, 'draft') == 'invented-gable_trace', 'stable crop key')
        check(replay(*invoke, run='test', step='draft') == {'skipped': True} and not calls,
              'missing legacy trace is optional')
        check(any('skipped gable' in note for note in replay.notes), replay.notes)
        resume = tool._BuildReader(**options, replay_dir=None, resume_dir=recordings)
        check(resume(*invoke, run='test', step='draft') == answer, 'missing crop read refreshes')
        path = recordings/'invented-gable_trace.json'
        saved = json.loads(path.read_text(encoding='utf-8'))
        check(saved['gable_contract'] == GABLE_CONTRACT and calls == ['gable_trace'], saved)
        resume = tool._BuildReader(**options, replay_dir=None, resume_dir=recordings)
        check(resume(*invoke, run='test', step='draft') == answer and len(calls) == 1, 'current contract cached')
        saved['gable_contract'] = 0
        path.write_text(json.dumps(saved), encoding='utf-8')
        replay = tool._BuildReader(**options, replay_dir=recordings)
        check(replay(*invoke, run='test', step='draft') == answer and len(calls) == 1, 'old contract replays freely')
        resume = tool._BuildReader(**options, replay_dir=None, resume_dir=recordings)
        check(resume(*invoke, run='test', step='draft') == answer and len(calls) == 2, 'old trace refreshes once')
        # Another choice of crops: the saved crop numbers no longer fit.
        other = ('gable_trace', [], {**context, 'crops': [{'crop': 0, 'faces': 'left'}]})
        replay = tool._BuildReader(**options, replay_dir=recordings)
        check(replay(*other, run='test', step='draft') == {'skipped': True} and len(calls) == 2, 'other crops never replay')
        check(any('other gable crops' in note for note in replay.notes), replay.notes)
        resume = tool._BuildReader(**options, replay_dir=None, resume_dir=recordings)
        check(resume(*other, run='test', step='draft') == answer and len(calls) == 3, 'other crops are read again')
        saved = json.loads(path.read_text(encoding='utf-8'))
        saved.pop('context_digest')
        path.write_text(json.dumps(saved), encoding='utf-8')
        replay = tool._BuildReader(**options, replay_dir=recordings)
        check(replay(*invoke, run='test', step='draft') == answer and len(calls) == 3, 'a recording without a digest still replays')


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
    with patch.dict(os.environ), contextlib.redirect_stdout(output):
        check(tool.main(['build', '--building', 'house:main_house:House=unused.pdf',
                         '--plot', 'unused.pdf', '--replay', str(root / 'reads'),
                         '--out', str(root / 'unsafe.json'), '--data-dir',
                         str(tool.ROOT / 'data' / 'scratch')]) == 1,
              'CLI refuses storage inside chauffeur/data')
    check('chauffeur/data' in output.getvalue(), output.getvalue())
    check(not (root / 'unsafe.json').exists(), 'unsafe build has no output')


def scenario_real_ceiling():
    tool = _tool()
    pools, storage, costs, reads, _, _ = tool._local_services()
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_ceiling_'))
    context = {'building': {'id': 'a'}, 'label': '\u00e9' * 17}
    for model in ('claude', 'gemini'):
        storage.patch_settings({'llm_provider': tool.PROVIDERS[model]['llm_provider'],
                                'model_pool_pro': ''})
        candidates = pools.models_for('twin', storage.get_settings(), paid=True)
        for kind in ('draft', 'outline', 'photo_map', 'heights'):
            # Exercise provider caps too, rather than only today's equal limits.
            with patch.dict(reads.OUTPUT_CAP, {'anthropic': 32000, 'gemini': 48000}):
                inputs_per_attempt = (math.ceil((len(reads.PROMPTS[kind]) + len(json.dumps(
                    {'step': kind, 'context': context}, ensure_ascii=False))) / 4)
                    + costs.IMAGE_TOKENS.get(kind, 1600) * 8)
                estimates, expected_calls = [], []
                for candidate in candidates:
                    provider, _ = pools.split_model(candidate)
                    limit = reads.MAX_OUTPUT[kind]
                    if kind in reads.THINKING:
                        limit = min(limit, reads.OUTPUT_CAP[provider])
                    outputs = 2 * limit if kind in reads.THINKING else 3 * limit
                    estimates.append(costs.price(candidate, 2 * inputs_per_attempt, outputs)[0])
                    expected_calls.append(call(candidate, 2 * inputs_per_attempt, outputs))
                expected = max(estimates)
                calls = []
                wrapper = tool._BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
                    budget=expected + 1e-9, model=model, secrets=[],
                    record_dir=root / f'{model}-{kind}', replay_dir=None,
                    reader=lambda *a, **kw: calls.append(kind) or {})
                with patch.object(pools, 'models_for', return_value=candidates), \
                        patch.object(costs, 'price', wraps=costs.price) as pricing:
                    wrapper(kind, [{}] * 8, context, run='ceiling', step=kind)
                check(calls == [kind], (model, kind, calls))
                check(pricing.call_args_list == expected_calls, pricing.call_args_list)
        # The real, uncapped draft ceiling must fit the default ten-dollar budget.
        calls = []
        wrapper = tool._BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
            budget=10, model=model, secrets=[], record_dir=root / f'{model}-default',
            replay_dir=None, reader=lambda *a, **kw: calls.append('draft') or {})
        with patch.object(pools, 'models_for', return_value=candidates):
            estimate = wrapper._ceiling('draft', [{}] * 8, context, 'draft')
            check(0 < estimate < 10, (model, estimate))
            wrapper('draft', [{}] * 8, context, run='ceiling', step='draft')
        check(calls == ['draft'], (model, 'draft with eight images fits under $10'))
        print(f'  {model} draft / eight images ceiling: ${estimate:.4f}')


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
                                     {'page': 3, 'role': 'roof', 'level': None},
                                     {'page': 4, 'role': 'elevation', 'level': None},
                                     {'page': 5, 'role': 'skip', 'level': None}]
                                 for bid in ('pool-house', 'main-house')}))
    reader = Reader()
    drafts = []
    def observe(kind, images, context, **kw):
        if kind == 'draft':
            drafts.append([page['role'] for page in context['pages']])
        return reader(kind, images, context, **kw)
    check(run(root, reader=observe, roles=roles) == 0, 'explicit roles build completes')
    check(drafts == [['floor', 'floor', 'roof', 'elevation']] * 2, drafts)
    check('sheet_roles' not in reader.kinds, reader.kinds)
    model = json.loads((root / 'generated.chauffeur-house.json').read_text())['model']
    check(run(root, replay=root / 'reads', roles=roles) == 0, 'explicit roles replay completes')
    check(model == json.loads((root / 'generated.chauffeur-house.json').read_text())['model'],
          'explicit roles replay has same model')
    for invalid, message in (([], 'must be an object'), ({}, 'pool-house'),
                             ({'pool-house': None, 'main-house': []}, 'Invalid page roles')):
        roles.write_text(json.dumps(invalid))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            check(run(root, reader=reader, replay=root / 'reads', roles=roles) == 1,
                  'invalid roles fail clearly')
        check('ValueError' in output.getvalue() and message in output.getvalue(), output.getvalue())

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
    entered, release = threading.Event(), threading.Event()
    def charged(kind, images, context, *, run, step):
        calls.append(kind)
        entered.set()
        check(release.wait(5), 'provider released')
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
    workers[0].start()
    try:
        check(entered.wait(5), 'first read dispatched')
        workers[1].start()
        workers[1].join(timeout=2)
        check(not workers[1].is_alive(), 'budget reservation checked while provider is blocked')
    finally:
        release.set()
    for worker in workers:
        if worker.ident is not None:
            worker.join(timeout=5)
    check(calls == ['finishes'] and len(failures) == 1 and 'stopped: budget' in failures[0],
          (calls, failures))
    check(wrapper.reserved == 0, 'actual spend settles the reservation')
    wrapper = tool._BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
        budget=1, model='claude', secrets=[], record_dir=root / 'paired', replay_dir=None,
        reader=lambda kind, *a, **kw: {'kind': kind}, ceiling=lambda kind: .001)
    # Force the reverse scheduling order, then retry: never swap or overwrite.
    for kind in ('draft', 'outline', 'draft'):
        wrapper(kind, [], {'building': {'id': 'a'}}, run='test', step='draft')
    saved = {p.stem: json.loads(p.read_text())['kind'] for p in (root / 'paired').glob('*.json')}
    check(saved == {'a-draft': 'outline', 'a-draft-2': 'draft', 'a-draft-3': 'draft'}, saved)


def scenario_disposable_outline_refused():
    tool = _tool()
    pools, storage, costs, reads, _, _ = tool._local_services()
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_first_look_'))
    calls, refusals = [], []
    for mode in ('record', 'replay'):
        wrapper = tool._BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
            budget=0, model='claude', secrets=[], record_dir=root / 'reads' if mode == 'record' else None,
            replay_dir=root / 'missing' if mode == 'replay' else None,
            reader=lambda *a, **kw: calls.append('paid'),
            ceiling=lambda kind: calls.append('ceiling') or .01)
        before = len(costs.entries())
        def first_look():
            for _ in range(2):
                try:
                    wrapper('outline', [], {'building': {'id': 'a'}}, run='test', step='draft')
                except RuntimeError as exc:
                    refusals.append(str(exc))
        worker = threading.Thread(target=first_look, name='twin-outline-test')
        worker.start()
        worker.join(timeout=5)
        check(not worker.is_alive(), 'first look refused at once')
        check(not wrapper.failure and not wrapper.counts, (wrapper.failure, wrapper.counts))
        check(len(costs.entries()) == before, 'first look incurs no spend')
    check(len(refusals) == 4 and not calls, (refusals, calls))
    check(not list((root / 'reads').glob('*.json')), 'no first-look recording')


def scenario_late_failure_has_no_output():
    tool = _tool()
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_late_failure_'))
    release, wrappers = threading.Event(), []
    original_reader, original_join = tool._BuildReader, threading.Thread.join
    def make_reader(**kwargs):
        wrapper = original_reader(**kwargs)
        wrappers.append(wrapper)
        def late_failure():
            release.wait()
            wrapper.failure = 'late reader failure'
        threading.Thread(target=late_failure, daemon=True, name='twin-outline-late-test').start()
        return wrapper
    def join(worker, *args, **kwargs):
        if worker.name == 'twin-outline-late-test':
            release.set()
        return original_join(worker, *args, **kwargs)
    from services import twin_house_saves
    with patch.object(tool, '_BuildReader', side_effect=make_reader), \
            patch.object(threading.Thread, 'join', join), \
            patch.object(twin_house_saves, 'current_document', wraps=twin_house_saves.current_document) as export:
        check(run(root, reader=Reader(), tool=tool) == 1, 'late failure exits one')
    check(wrappers[0].failure == 'late reader failure', wrappers[0].failure)
    check(not export.called, 'failure detected before document export')
    check(not (root / 'generated.chauffeur-house.json').exists(), 'failed build leaves no --out')


def scenario_resume_partial_recordings():
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_resume_'))
    check(run(root, reader=Reader()) == 0, 'full recording completes')
    target = root / 'generated.chauffeur-house.json'
    expected = json.loads(target.read_text())['model']
    notes_path = Path(str(target) + '.notes.txt')
    ordered_keys = [line[5:-1] for line in notes_path.read_text().splitlines() if line.startswith('Read ')]
    check(len(ordered_keys) > 2, ordered_keys)
    cached = {p.stem: p.read_bytes() for p in (root / 'reads').glob('*.json')}
    check(set(ordered_keys) == set(cached), 'all newly read keys are noted')
    # Valid completed reads with no measurable evidence must be recorded too.
    # An incomplete facade stub is a failed read and would rightly be retried.
    heights = [json.loads(raw)['answer'] for raw in cached.values()
               if json.loads(raw)['kind'] == 'heights']
    facades = [json.loads(raw)['answer'] for raw in cached.values()
               if json.loads(raw)['kind'] == 'facade_measure']
    check(len(heights) == 3 and all(a['photos'] == [] and 'error' not in a for a in heights), heights)
    check(len(facades) == 1 and all(a[key] == [] for a in facades
          for key in ('corners', 'floors', 'eaves', 'openings')), facades)
    def forbidden(*args, **kwargs):
        raise AssertionError('cached resume made a paid read or budget reservation')
    check(run(root, resume=root / 'reads', reader=forbidden, ceiling=forbidden, budget=0) == 0,
          'fully cached resume succeeds at zero budget')
    check(expected == json.loads(target.read_text())['model'], 'zero-budget resume keeps the complete model')
    missing = ordered_keys[-2:]
    for key in missing:
        (root / 'reads' / f'{key}.json').unlink()
    reader, ceilings = Reader(), []
    check(run(root, resume=root / 'reads', reader=reader, budget=.03,
              ceiling=lambda kind: ceilings.append(kind) or .01) == 0, 'partial resume completes')
    check(len(reader.kinds) == 2 and len(ceilings) == 2, (reader.kinds, ceilings))
    check(expected == json.loads(target.read_text())['model'], 'resumed model identical to full recording')
    notes = notes_path.read_text()
    for key, raw in cached.items():
        check((root / 'reads' / f'{key}.json').is_file(), key)
        check(f"{'Read' if key in missing else 'Replayed'} {key}." in notes, key)
        if key not in missing:
            check((root / 'reads' / f'{key}.json').read_bytes() == raw, 'cached recording untouched')
    for path in root.rglob('*'):
        if path.is_file():
            check(SECRET.encode() not in path.read_bytes(), 'fake key is absent from every written artifact')


def scenario_resume_order_checks_and_key_requirement():
    tool = _tool()
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_resume_order_'))
    pools, storage, costs, reads, _, _ = tool._local_services()
    directory = root / 'reads'
    directory.mkdir()
    saved = dict(kind='outline', step='outline:L1', answer={'cached': True})
    (directory / 'a-outline-L1.json').write_text(json.dumps(saved))
    calls = []
    wrapper = tool._BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
        budget=.01, model='claude', secrets=[SECRET], record_dir=None, replay_dir=None,
        resume_dir=directory, reader=lambda *a, **kw: calls.append('new') or {'diagnostic': SECRET},
        ceiling=lambda kind: .01)
    for _ in range(2):
        wrapper('outline', [], {'building': {'id': 'a'}}, run='test', step='outline:L1')
    check(calls == ['new'], calls)
    check((directory / 'a-outline-L1-2.json').is_file(), 'missing repeated ordinal is recorded')
    check(wrapper.notes == ['Replayed a-outline-L1.', 'Read a-outline-L1-2.'], wrapper.notes)
    # An existing mismatched key is a hard error, never a paid fallback.
    saved['kind'] = 'draft'
    (directory / 'a-outline-L1.json').write_text(json.dumps(saved))
    wrapper = tool._BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
        budget=1, model='claude', secrets=[], record_dir=None, replay_dir=None,
        resume_dir=directory, reader=lambda *a, **kw: calls.append('unexpected'), ceiling=lambda kind: .01)
    try:
        wrapper('outline', [], {'building': {'id': 'a'}}, run='test', step='outline:L1')
    except RuntimeError as exc:
        check('Recording does not match read' in str(exc), str(exc))
    else:
        raise AssertionError('resume ignored a recording order mismatch')
    check(calls == ['new'], calls)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        check(tool.build_place([], None, [], 1, ['claude'], resume_dir=directory,
              out=root / 'missing-key.json') == 1, 'resume requires key-dir')
    check('--key-dir is required' in output.getvalue(), output.getvalue())
    with patch.object(tool, 'build_place', return_value=0) as build:
        check(tool.main(['build', '--building', 'house:main_house:House=unused.pdf',
              '--plot', 'unused.pdf', '--resume', str(directory), '--key-dir', str(root),
              '--out', str(root / 'cli.json')]) == 0, 'resume CLI dispatch')
    check(build.call_args.kwargs['resume_dir'] == directory, build.call_args)
    for extra in ('--record', '--replay'):
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                tool.main(['build', '--building', 'house:main_house:House=unused.pdf',
                    '--plot', 'unused.pdf', '--resume', str(directory), extra, str(directory),
                    '--out', str(root / 'invalid.json')])
            except SystemExit as exc:
                check(exc.code == 2, 'resume modes are mutually exclusive')
            else:
                raise AssertionError('combined resume mode accepted')


def scenario_unassigned_photo_warns_and_keeps_default():
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_photos_'))
    args = inputs(root)
    unassigned = root / 'unassigned.jpg'
    unassigned.write_bytes(_jpeg())
    args['photos'].append(unassigned)
    engine_tests._fresh()
    warning = io.StringIO()
    with contextlib.redirect_stderr(warning):
        code = _tool().build_place(**args, budget=10, models=['claude'], key_dir=_keys(),
                                   reader=Reader(), ceiling=lambda kind: .01,
                                   record_dir=root / 'reads', out=root / 'house.json')
    check(code == 0, code)
    check('unassigned' in warning.getvalue().lower()
          and 'pool-house' in warning.getvalue(), warning.getvalue())
    doc = json.loads((root / 'house.json').read_text())
    check(sorted(doc['state']['place']['photo_tags'].values()) == [['main-house'], ['pool-house']],
          doc['state']['place']['photo_tags'])


def scenario_cli_photos_and_error_label():
    tool = _tool()
    root = Path(tempfile.mkdtemp(prefix='twin_live_build_cli_'))
    args = ['build', '--building', 'house:main_house:House=unused.pdf', '--plot', 'unused.pdf',
            '--replay', str(root / 'reads'), '--out', str(root / 'house.json'),
            '--photos', 'first.jpg', 'second.jpg', '--photos', 'third.jpg']
    with patch.object(tool, 'build_place', return_value=0) as build:
        check(tool.main(args) == 0, 'CLI dispatch')
    check(build.call_args.args[2] == [Path('first.jpg'), Path('second.jpg'), Path('third.jpg')],
          build.call_args)
    error = io.StringIO()
    with patch.object(tool, 'build_place', side_effect=OSError('unwritable output')), \
            contextlib.redirect_stderr(error):
        check(tool.main(args) == 1, 'CLI error exit')
    check('Build could not finish (OSError)' in error.getvalue(), error.getvalue())


if __name__ == '__main__':
    import traceback
    failed = 0
    for fn in (scenario_record_replay_and_redaction, scenario_heights_record_resume_and_legacy_replay,
               scenario_roof_contract_resume_refreshes_once, scenario_gable_trace_record_resume_and_legacy_skip,
               scenario_budget_and_unsafe_storage,
               scenario_real_ceiling, scenario_pause_decisions, scenario_stream_record_replay,
               scenario_roles_and_terminal_pause, scenario_repeated_keys_and_error_redaction,
               scenario_concurrent_budget_and_paired_keys, scenario_disposable_outline_refused,
               scenario_late_failure_has_no_output, scenario_cli_photos_and_error_label,
               scenario_unassigned_photo_warns_and_keeps_default,
               scenario_resume_partial_recordings, scenario_resume_order_checks_and_key_requirement):
        try:
            fn()
            print('ok', fn.__name__)
        except Exception:
            failed += 1
            traceback.print_exc()
    sys.exit(bool(failed))
