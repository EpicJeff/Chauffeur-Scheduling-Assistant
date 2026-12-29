"""Local, budgeted twin reads. Running compare or record-place spends money.

Offline callers can supply a reader and a per-kind ceiling. Build replays
never call a model. No model request is made at import time.
"""
import os
# Small solve matrices: many BLAS threads made solves about three times slower.
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
import argparse
import contextlib
import hashlib
import io
import inspect
import json
import math
import os
import re
from pathlib import Path
import sys
import tempfile
import threading
import uuid


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / 'tests' / 'fixtures' / 'twin_reads' / 'recorded'
DEFAULT_KEY = ROOT / 'tests' / 'fixtures' / 'twin_lot58_key.json'

PROVIDERS = {
    'gemini': {'llm_provider': 'gemini', 'key_file': 'gemini_paid_api_key.txt',
               'setting': 'llm_gemini_paid_api_key'},
    'claude': {'llm_provider': 'anthropic', 'key_file': 'claude_api_key.txt',
               'setting': 'llm_anthropic_api_key'},
    'openai': {'llm_provider': 'openai', 'key_file': 'openai_api_key.txt',
               'setting': 'llm_openai_api_key'},
}

COMPARE_READS = [
    {'kind': 'outline', 'page': 1, 'box': [0, 0, 1, 1]},
    {'kind': 'walls', 'page': 1, 'wing': 0},
    {'kind': 'walls', 'page': 1, 'wing': 1},
    {'kind': 'roof', 'page': 3, 'box': [0, 0, 1, 1]},
]


def default_data_dir():
    """Allocate fresh scratch storage outside the checkout, never live data."""
    parent = Path(tempfile.gettempdir()).resolve()
    if parent.is_relative_to(ROOT.parent):
        # TMP/TEMP may point into a checkout for other tools. Do not follow
        # that override when allocating this harness's isolated data.
        parent = Path.home()
    return tempfile.mkdtemp(prefix='chauffeur_twin_live_', dir=parent)


def _local_services():
    # Select storage before importing any services: storage binds its database
    # and other services derive their paths from it at import time.
    if not os.environ.get('CHAUFFEUR_DATA_DIR'):
        os.environ['CHAUFFEUR_DATA_DIR'] = default_data_dir()
    data_dir = Path(os.environ['CHAUFFEUR_DATA_DIR']).resolve()
    if data_dir.is_relative_to((ROOT / 'data').resolve()):
        raise ValueError('Choose scratch storage outside chauffeur/data.')
    print(f"Data directory: {Path(os.environ['CHAUFFEUR_DATA_DIR']).resolve()}")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from services import model_pools, storage, twin_cost, twin_reads, twin_register, twin_store
    return model_pools, storage, twin_cost, twin_reads, twin_register, twin_store


def _master_box(parent, box):
    """Compose a crop-relative wing into normalised full-sheet coordinates."""
    x0, y0, x1, y1 = parent
    return [x0 + box[0] * (x1 - x0), y0 + box[1] * (y1 - y0),
            x0 + box[2] * (x1 - x0), y0 + box[3] * (y1 - y0)]


def _redact(message, secrets):
    for secret in secrets:
        if secret:
            message = message.replace(secret, '[redacted]')
    return message


def _scrub(value, secrets):
    """Redact before JSON escaping, including secrets split across stream chunks."""
    if isinstance(value, str):
        return _redact(value, secrets)
    if isinstance(value, dict):
        return {_scrub(k, secrets): _scrub(v, secrets) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(v, secrets) for v in value]
    return value


def compare(pdf_path, budget, models, *, key_dir, out_dir, key_path,
            reader=None, ceiling=None):
    """Run four reads per provider and return scores against a local hand key.

    Only entries appended since this invocation count toward its budget;
    lifetime checkpoints remain enforced by twin_cost. Answers are saved
    before interpreting them, including returned error answers, with any
    echoed credentials redacted. The answer key is used only for scoring
    and is never supplied to the reader.
    """
    if not math.isfinite(budget) or budget < 0:
        raise ValueError('Budget must be a finite, non-negative dollar amount.')
    pools, storage, costs, reads, register, store = _local_services()
    started = len(costs.entries())
    run = 'compare:' + uuid.uuid4().hex
    read = reader or reads.read
    key = json.loads(Path(key_path).read_text(encoding='utf-8'))
    pdf_path = Path(pdf_path)
    pdf = pdf_path.read_bytes()
    rows, secrets = [], []

    def spent_since(index):
        return math.fsum(entry['usd'] for entry in costs.entries()[index:])

    for model in models:
        row = {'model': model, 'cost': 0.0, 'dimension_error_ft': None,
               'outline_rms_ft': None, 'walls': 0, 'roof_sections': 0,
               'roof_kinds': [], 'errors': []}
        rows.append(row)
        model_started = len(costs.entries())
        try:
            if model not in PROVIDERS:
                raise ValueError('Unknown provider; choose gemini, claude or openai.')
            provider = PROVIDERS[model]
            secret = (Path(key_dir) / provider['key_file']).read_text(encoding='utf-8').strip()
            secrets.append(secret)
            if not secret:
                raise ValueError('The provider key file is empty.')
            # A local pro-pool override could otherwise silently compare the
            # previous provider again. Use the selected provider's defaults.
            storage.patch_settings({'llm_provider': provider['llm_provider'],
                                    provider['setting']: secret, 'model_pool_pro': ''})
            source = store.save_source('drawing', pdf_path.name, pdf,
                                       content_type='application/pdf')
            destination = Path(out_dir) / model
            destination.mkdir(parents=True, exist_ok=True)
            outline, outline_crop = None, None

            for number, spec in enumerate(COMPARE_READS, 1):
                kind = spec['kind']
                step = f'{kind}-{number}'
                try:
                    if ceiling is None:
                        # A read sends one image and at most one provider request.
                        # Cover every eligible model, including unpriced models
                        # (which twin_cost.price charges at its highest rates).
                        candidates = pools.models_for('twin', storage.get_settings(), paid=True)
                        estimate = max(costs.price(candidate, 2000, reads.MAX_OUTPUT[kind])[0]
                                       for candidate in candidates)
                    else:
                        estimate = ceiling(kind)
                    if not math.isfinite(estimate) or estimate < 0:
                        raise ValueError('Read ceiling must be finite and non-negative.')
                    if spent_since(started) + estimate > budget:
                        row['stopped'] = 'budget'
                        break

                    box = spec.get('box')
                    wing = None
                    if 'wing' in spec:
                        # An absent wing must not discard a walls or roof read.
                        # Fall back to the outline read's own full crop extent.
                        parent = outline_crop['box'] if outline_crop else COMPARE_READS[0]['box']
                        box = parent
                        wings = (outline or {}).get('wings') or []
                        if len(wings) > spec['wing']:
                            candidate = wings[spec['wing']]
                            if isinstance(candidate, dict) and candidate.get('box'):
                                wing = candidate
                                box = _master_box(parent, wing['box'])
                    crop = store.crop(source, spec['page'], box)
                    if kind == 'outline':
                        outline_crop = crop
                    images = [{'mime': crop['mime'], 'b64': crop['b64']}]
                    context = {'page': spec['page'], 'box': crop['box'],
                               'level': 'L1', 'building': {'name': 'main'}}
                    if wing is not None and wing.get('name'):
                        context['wing'] = wing['name']
                    costs.require_clear()
                    answer = read(kind, images, context, run=run, step=step)
                    raw = json.dumps(answer, ensure_ascii=False, indent=2, allow_nan=False)
                    (destination / f'{step}.json').write_text(
                        _redact(raw, secrets) + '\n', encoding='utf-8')
                    if not isinstance(answer, dict):
                        raise ValueError(f'{kind} returned no answer object.')
                    if 'error' in answer:
                        raise ValueError(str(answer['error']))

                    if kind == 'outline':
                        outline = answer
                        dimension = answer['dimension']
                        scale = register.from_dimension(
                            store.crop_to_master(crop, dimension['a']),
                            store.crop_to_master(crop, dimension['b']), dimension['feet'])
                        pixels = [store.crop_to_master(crop, point) for point in answer['outline']]
                        width = (max(p[0] for p in pixels) - min(p[0] for p in pixels)) * scale
                        row['dimension_error_ft'] = abs(width - key['overall']['width_ft'])
                        reg = register.make(scale)
                        feet = [register.apply(reg, point) for point in pixels]
                        _, row['outline_rms_ft'] = register.fit_outline(feet, key['l1_outline_ft'])
                    elif kind == 'walls':
                        row['walls'] += len(answer['walls'])
                    else:
                        row['roof_sections'] = len(answer['sections'])
                        row['roof_kinds'] = sorted({section['kind'] for section in answer['sections']})
                except Exception as exc:
                    error = _redact(f'{step}: {type(exc).__name__}: {exc}', secrets)
                    row['errors'].append(error)
                    row['error'] = '; '.join(row['errors'])
        except Exception as exc:
            # Provider errors can contain credential-bearing URLs. Keep the
            # useful error but scrub every key loaded during this comparison.
            row['error'] = _redact(f'{type(exc).__name__}: {exc}', secrets)
        finally:
            row['cost'] = spent_since(model_started)
    return rows


def record_place(sheets_path, plot_page, photos, budget, models, *, key_dir,
                 out_dir, reader=None, ceiling=None, plot_path=None):
    """Record setup reads without publishing or accepting a place.

    Like compare, use local scratch storage and count only ledger entries
    appended during this invocation. Each saved answer includes its own
    metered usage and actual model, including answers reporting an error.
    The plot page belongs to plot_path when supplied, otherwise sheets_path.
    With no photos, skip photo_parts and record that fact in the result row.
    """
    if not math.isfinite(budget) or budget < 0:
        raise ValueError('Budget must be a finite, non-negative dollar amount.')
    if type(plot_page) is not int or plot_page < 1:
        raise ValueError('Choose a positive plot page number.')
    photos = [Path(photo) for photo in photos]
    if len(photos) > 4:
        raise ValueError('Choose zero to four photos.')
    pools, storage, costs, reads, _, store = _local_services()
    started = len(costs.entries())
    run = 'record-place:' + uuid.uuid4().hex
    read = reader or reads.read
    sheets_path = Path(sheets_path)
    pdf = sheets_path.read_bytes()
    plot_path = Path(plot_path) if plot_path is not None else None
    plot_pdf = plot_path.read_bytes() if plot_path is not None else None
    rows, secrets = [], []

    def spent_since(index):
        return math.fsum(entry['usd'] for entry in costs.entries()[index:])

    for model in models:
        row = {'model': model, 'cost': 0.0, 'errors': []}
        if not photos:
            row['notes'] = ['No photos supplied; photo_parts skipped.']
        rows.append(row)
        model_started = len(costs.entries())
        try:
            if model not in PROVIDERS:
                raise ValueError('Unknown provider; choose gemini, claude or openai.')
            provider = PROVIDERS[model]
            secret = (Path(key_dir) / provider['key_file']).read_text(encoding='utf-8').strip()
            secrets.append(secret)
            if not secret:
                raise ValueError('The provider key file is empty.')
            storage.patch_settings({'llm_provider': provider['llm_provider'],
                                    provider['setting']: secret, 'model_pool_pro': ''})
            source = store.save_source('drawing', sheets_path.name, pdf,
                                       content_type='application/pdf')
            plot_source = source if plot_path is None else store.save_source(
                'drawing', plot_path.name, plot_pdf, content_type='application/pdf')
            # Validate the requested plot page before starting any paid reads.
            plot = store.crop(plot_source, plot_page, [0, 0, 1, 1])
            photo_images = []
            for photo in photos:
                sid = store.save_source('photo', photo.name, photo.read_bytes())
                photo_images.extend(store.source_images(sid))
            part = {'id': 'house', 'name': 'Main house', 'kind': 'main_house',
                    'has_drawings': True}
            parts = [part, {'id': 'pool_house', 'name': 'Pool house', 'kind': 'pool_house',
                            'has_drawings': True},
                     {'id': 'lot', 'name': 'Lot', 'kind': 'lot',
                            'has_drawings': True}]
            requests = [
                ('plot', 'plot-place', [{'mime': plot['mime'], 'b64': plot['b64']}],
                 {'page': plot_page, 'box': plot['box']}),
            ]
            if photos:
                requests.append(('photo_parts', 'photo_parts', photo_images, {'parts': parts}))
            requests.append(
                ('sheet_roles', 'sheet_roles-hint', store.source_images(source),
                 {'part': part, 'parts': parts}))
            destination = Path(out_dir) / model
            destination.mkdir(parents=True, exist_ok=True)
            for kind, step, images, context in requests:
                try:
                    if ceiling is None:
                        candidates = pools.models_for('twin', storage.get_settings(), paid=True)
                        inputs = 1500 + 1600 * len(images) + math.ceil(
                            len(json.dumps({'step': step, 'context': context})) / 4)
                        estimate = max(costs.price(candidate, inputs, reads.MAX_OUTPUT[kind])[0]
                                       for candidate in candidates)
                    else:
                        estimate = ceiling(kind)
                    if not math.isfinite(estimate) or estimate < 0:
                        raise ValueError('Read ceiling must be finite and non-negative.')
                    if spent_since(started) + estimate > budget:
                        row['stopped'] = 'budget'
                        break
                    costs.require_clear()
                    before = len(costs.entries())
                    answer = read(kind, images, context, run=run, step=step)
                    usage = costs.entries()[before:]
                    recorded = {'answer': answer, 'usage': usage,
                                'model': usage[-1]['model'] if usage else model}
                    raw = json.dumps(recorded, ensure_ascii=False, indent=2, allow_nan=False)
                    (destination / f'{step}.json').write_text(
                        _redact(raw, secrets) + '\n', encoding='utf-8')
                    if not isinstance(answer, dict):
                        raise ValueError(f'{kind} returned no answer object.')
                    if 'error' in answer:
                        raise ValueError(str(answer['error']))
                except Exception as exc:
                    row['errors'].append(_redact(f'{step}: {type(exc).__name__}: {exc}', secrets))
                    row['error'] = '; '.join(row['errors'])
        except Exception as exc:
            error = _redact(f'{type(exc).__name__}: {exc}', secrets)
            row['errors'].append(error)
            row['error'] = '; '.join(row['errors'])
        finally:
            row['cost'] = spent_since(model_started)
    print(f'Spent ${spent_since(started):.4f}')
    return rows


def _pdf_spec(value):
    """Split an optional page suffix without splitting a Windows drive."""
    path, colon, suffix = str(value).rpartition(':')
    if colon and re.fullmatch(r'[1-9][0-9]*(?:,[1-9][0-9]*)*', suffix):
        pages = [int(page) for page in suffix.split(',')]
        if len(set(pages)) != len(pages):
            raise ValueError('Choose each PDF page only once.')
        return Path(path), pages
    return Path(value), None


def _building_spec(value):
    identity, equals, source = value.partition('=')
    fields = identity.split(':', 2)
    bid = fields[0]
    if not equals or not re.fullmatch(r'[A-Za-z0-9_.-]{1,40}', bid) or bid == 'lot':
        raise ValueError('Building must be id:kind:name=PDF[:pages], with a filename-safe id other than lot.')
    kind = fields[1] if len(fields) > 1 else 'main_house'
    name = fields[2] if len(fields) > 2 else bid.replace('-', ' ')
    path, pages = _pdf_spec(source)
    return {'id': bid, 'kind': kind, 'name': name, 'path': path, 'pages': pages}


def _accept_build_pause(status, answer, *, notes):
    pause = status['pause'] or {}
    kind = pause.get('kind', 'unknown')
    suggested = (kind in ('scale_outline', 'level_registration') and pause.get('registration')
                 or kind == 'lot_placement' and (pause.get('transform')
                     if status.get('part') != 'lot' else pause.get('registration')))
    if not suggested:
        raise ValueError(f'Pause {kind}: no suggestion to accept; stopped.')
    decision = {'accept': True}
    notes.append(f"Answered {status.get('part')}/{pause['step']} {kind}: {json.dumps(decision)}")
    answer(status['id'], pause['step'], decision)


def _accept_plot_suggestions(store, place_reads, notes):
    """Associate unambiguous named footprints, as on the editor's setup page."""
    place = store.place()
    used = set()

    def normal(value):
        return re.sub(r'[^a-z0-9]', '', value.lower())

    for suggestion in (place['lot'].get('read') or {}).get('suggestions', []):
        name = normal(suggestion['name'])
        choices = []
        for building in place['buildings']:
            aliases = {normal(building[k]) for k in ('id', 'name', 'kind')}
            if building['kind'] == 'main_house':
                aliases.add('house')
            if building['id'] not in used and name in aliases:
                choices.append(building['id'])
        if len(choices) == 1:
            bid = choices[0]
            place_reads.answer_suggestion(suggestion['id'], 'accept', building=bid)
            used.add(bid)
            notes.append(f"Accepted plot suggestion {suggestion['id']} ({suggestion['name']}) for {bid}.")
        else:
            notes.append(f"Plot suggestion {suggestion['id']} ({suggestion['name']}): no unambiguous building match.")
    place_reads.confirm_placement(None, [])
    notes.append('Answered lot_placement setup: accept suggested street edge and building footprints.')


@contextlib.contextmanager
def _local_build_ids():
    """Stable scratch identities let a replay reproduce the model JSON.

    Product services mint UUIDs for sources and pieces. This standalone,
    inline harness scopes deterministic UUIDs to its isolated build only;
    the original allocator is restored even on a failed read.
    """
    original, counters, lock = uuid.uuid4, {}, threading.Lock()

    def allocate():
        caller = inspect.currentframe().f_back
        module = caller.f_globals.get('__name__', '')
        if not module.startswith('services.twin_'):
            return original()
        # Provider requests and conditional library/temp-file writes must not
        # shift piece identities. Count each product allocation site separately.
        site = f'{module}:{caller.f_code.co_name}:{caller.f_lineno}'
        with lock:
            counters[site] = counters.get(site, 0) + 1
            number = counters[site]
        return uuid.uuid5(uuid.NAMESPACE_URL, f'chauffeur/twin-live/{site}/{number}')

    uuid.uuid4 = allocate
    try:
        yield
    finally:
        # The engine's disposable first look runs on a daemon thread. Drain it
        # before restoring identities/redirection or reading the final ledger.
        _drain_build_outlines()
        uuid.uuid4 = original


def _drain_build_outlines():
    for worker in threading.enumerate():
        if worker.name.startswith('twin-outline-'):
            worker.join()


class _BuildReader:
    """Record/replay the engine's synchronous and streaming reader interface."""

    def __init__(self, *, reads, costs, pools, storage, budget, model, secrets,
                 record_dir, replay_dir, resume_dir=None, reader=None, stream_reader=None, ceiling=None):
        self.reads, self.costs, self.pools, self.storage = reads, costs, pools, storage
        self.budget, self.model, self.secrets = budget, model, secrets
        self.resume_dir = Path(resume_dir) if resume_dir is not None else None
        self.record_dir = self.resume_dir if resume_dir is not None else Path(record_dir) if record_dir is not None else None
        self.replay_dir = self.resume_dir if resume_dir is not None else Path(replay_dir) if replay_dir is not None else None
        self.notes = []
        self.reader, self.stream_reader, self.ceiling = reader, stream_reader, ceiling
        self.started = len(costs.entries())
        self.counts, self.failure = {}, None
        self.paired_seen = set()
        self.missing_height_reads = set()
        self.lock = threading.RLock()
        self.reserved = 0
        # The ledger is shared and has no per-call identifier. Keep each read's
        # ledger slice together, without blocking budget/key bookkeeping on I/O.
        self.meter_lock = threading.Lock()
        if self.record_dir is not None:
            self.record_dir.mkdir(parents=True, exist_ok=True)
            if self.resume_dir is None and any(self.record_dir.glob('*.json')):
                raise ValueError('Record directory must contain no existing JSON recordings.')

    def spent(self):
        return math.fsum(entry['usd'] for entry in self.costs.entries()[self.started:])

    def __call__(self, kind, images, context, *, run, step, cancel=None, on_text=None, on_reset=None, height_read=None):
        # The editor's disposable preview is swallowed by its caller. Refuse it
        # before bookkeeping in both modes, without marking the build failed.
        if threading.current_thread().name.startswith('twin-outline-'):
            raise RuntimeError('Disposable first-look outline is disabled for local builds.')
        return self._call(kind, images, context, run=run, step=step,
                          cancel=cancel, on_text=on_text, on_reset=on_reset, height_read=height_read)

    def _key(self, kind, context, step, *, height_read=None):
        building = (context.get('building') or context.get('part') or {}).get('id', 'lot')
        if kind == 'facade_measure':
            return re.sub(r'[^A-Za-z0-9_.-]', '-', f"{building}-{kind}-{context.get('photo', 0)}")
        if kind in self.reads.PHOTO_MEASURES:
            return re.sub(r'[^A-Za-z0-9_.-]', '-', f'{building}-{kind}')
        stem = re.sub(r'[^A-Za-z0-9_.-]', '-', f"{building}-{kind if kind == 'heights' else step}")
        if height_read is not None:
            return stem if height_read == 0 else f'{stem}-{height_read + 1}'
        # Both paired reads carry step='draft'. Reserve their ordinals so OS
        # scheduling cannot swap the outline and draft recording on replay.
        paired = step == 'draft' and kind in ('outline', 'draft')
        if paired and (stem, kind) not in self.paired_seen:
            count = 1 if kind == 'outline' else 2
            self.paired_seen.add((stem, kind))
            self.counts[stem] = max(self.counts.get(stem, 0), count)
        else:
            count = max(self.counts.get(stem, 0), 2 if paired else 0) + 1
            self.counts[stem] = count
        return stem if count == 1 else f'{stem}-{count}'

    def skip_detail(self, building, step):
        """Skip the whole detail step if an old replay has no matching answers."""
        if self.replay_dir is None or self.resume_dir is not None:
            return False
        stem = re.sub(r'[^A-Za-z0-9_.-]', '-', f'{building}-{step["id"]}')
        pattern = f'{stem}-p*-t*.json' if step['kind'] == 'draft_tiles' else f'{stem}.json'
        if any(self.replay_dir.glob(pattern)):
            return False
        with self.lock:
            self.notes.append(f'Missing optional recordings for {stem}; skipped detail step.')
        return True

    def legacy_tile_grid(self, building, step):
        if self.replay_dir is None:
            return False
        stem = re.sub(r'[^A-Za-z0-9_.-]', '-', f'{building}-{step["id"]}')
        first = min(self.replay_dir.glob(f"{stem}-p{step.get('page_index', 1)}-t*.json"), default=None)
        if first is None:
            first = min(self.replay_dir.glob(f'{stem}-p*-t*.json'), default=None)
        if first is None:
            return False
        recorded = json.loads(first.read_text(encoding='utf-8'))
        return recorded.get('legacy_tile_grid',
                            not (recorded.get('detail_image_sizes') or recorded.get('capped_detail_raster')))

    def recorded_stair_pages(self, building, step):
        """Return recorded crop pages, or an empty list for the legacy page order."""
        if self.replay_dir is None:
            return None
        stem = re.sub(r'[^A-Za-z0-9_.-]', '-', f'{building}-{step["id"]}')
        with self.lock:
            ordinal = self.counts.get(stem, 0) + 1
            key = stem if ordinal == 1 else f'{stem}-{ordinal}'
            path = self.replay_dir / f'{key}.json'
            if not path.is_file():
                return None
            recorded = self._load_recording(path, key, 'stair_detail', step['id'])
            answer = recorded['answer']
            if self.resume_dir is not None and isinstance(answer, dict) and answer.get('error'):
                return None  # A failed resume read takes fresh crops.
        # Ingest assigns new source IDs. Keep the recorded crop and resolve its
        # sheet against this step's pages so registration uses the new ID.
        pages = step.get('pages', ())
        sources = {page['source'] for page in pages}
        restored = []
        for page in recorded.get('stair_pages', []):
            if page['source'] not in sources:
                matches = [candidate for candidate in pages if candidate['page'] == page['page']
                           and candidate['view_level'] == page['view_level']]
                if len(matches) > 1:
                    full = [0, 0, 1, 1]
                    box = page.get('box') or full
                    matches = [candidate for candidate in matches if (candidate.get('box') or full) == box]
                if len(matches) != 1:
                    return []
                page = {**page, 'source': matches[0]['source']}
            restored.append(page)
        return restored

    def _ceiling(self, kind, images, context, step):
        if self.ceiling is not None:
            return self.ceiling(kind)
        candidates = self.pools.models_for('twin', self.storage.get_settings(), paid=True)
        user = json.dumps({'step': step, 'context': context}, ensure_ascii=False, allow_nan=False)
        inputs = math.ceil((len(self.reads.PROMPTS[kind]) + len(user)) / 4)
        inputs += self.costs.IMAGE_TOKENS.get(kind, 1600) * len(images)
        estimates = []
        for candidate in candidates:
            limit = self.reads.MAX_OUTPUT[kind]
            if kind in self.reads.DRAFT_STREAM_KINDS:
                provider, _ = self.pools.split_model(candidate)
                cap = self.reads.OUTPUT_CAP.get(provider, 0)
                if cap:
                    limit = min(limit, cap)
                outputs = 2 * limit
            else:
                outputs = 3 * limit
            estimates.append(self.costs.price(candidate, 2 * inputs, outputs)[0])
        return max(estimates)

    def _height_read_error(self, answer, context):
        if isinstance(answer, dict) and 'error' in answer:
            return str(answer['error'] or 'No usable photo observations.')
        fragment, problems = self.reads.parse('heights', answer, context)
        if not self.reads._usable('heights', fragment, problems):
            return 'No usable photo observations.'
        return None

    def _load_recording(self, path, key, kind, step):
        if not path.is_file():
            raise ValueError(f'Missing recording: {key}')
        recorded = json.loads(path.read_text(encoding='utf-8'))
        if recorded['kind'] != kind or recorded['step'] != step:
            raise ValueError(f'Recording does not match read: {key}')
        return recorded

    def _recover_detail_reply(self, answer, kind, context, key):
        from services import llm

        for diagnostic in (answer, *reversed(answer.get('read_diagnostics', []))):
            raw = diagnostic.get('raw_reply')
            if not isinstance(raw, str):
                continue
            try:
                decoded = llm.decode_json_reply(raw, lenient=True)
            except llm.JSONReplyError:
                continue
            recovered = self.reads._finish_read(kind, decoded, context, [])
            if not recovered.get('error'):
                empty = kind == 'stair_detail' and not recovered.get('views')
                with self.lock:
                    self.notes.append(f'Decoded the recorded reply for {key} with the current decoder.'
                                      + (' Nothing found.' if empty else ''))
                return recovered
        return answer

    @staticmethod
    def _digest(context):
        return hashlib.sha256(json.dumps(context, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()

    def _call(self, kind, images, context, *, run, step, cancel, on_text, on_reset, height_read=None):
        roof_contract = None
        facade_contract = None
        gable_contract = None
        if kind == 'gable_trace':
            from services.twin_roof_gables import GABLE_CONTRACT

            gable_contract = GABLE_CONTRACT
        if kind == 'facade_measure':
            from services.twin_facade_photos import FACADE_CONTRACT

            facade_contract = FACADE_CONTRACT
        if kind == 'roof_measure':
            from services.twin_roof_photos import ROOF_CONTRACT

            roof_contract = ROOF_CONTRACT
        reservation = 0
        recorded = None
        try:
            with self.lock:
                if self.failure:
                    raise RuntimeError(self.failure)
                key = self._key(kind, context, step, height_read=height_read)
                path = self.replay_dir / f'{key}.json' if self.replay_dir is not None else None
                if (kind == 'heights' and path is not None and self.resume_dir is None
                        and not path.is_file()):
                    stem = key.rsplit('-heights', 1)[0] + '-heights'
                    base = self.replay_dir / f'{stem}.json'
                    third = self.replay_dir / f'{stem}-3.json'
                    if key == stem:
                        has_later = (self.replay_dir / f'{stem}-2.json').is_file() or third.is_file()
                        detail = 'no measurement for read 1.' if has_later else 'kept draft heights.'
                        self.notes.append(f'Missing optional recording {key}; {detail}')
                    elif stem not in self.missing_height_reads and (base.is_file() or third.is_file()):
                        self.missing_height_reads.add(stem)
                        self.notes.append(f'Missing optional recording {key}; no additional height measurement.')
                    legacy = key == f'{stem}-2' and not third.is_file() and (not base.is_file() or
                        'height_read' not in self._load_recording(base, stem, kind, step))
                    return {'photos': [], 'legacy_heights_end': True} if legacy else {'photos': []}
                if (kind in self.reads.PHOTO_MEASURES and path is not None and self.resume_dir is None
                        and not path.is_file()):
                    feature = {'porch_measure': 'porch', 'roof_measure': 'roof', 'facade_measure': 'facade',
                               'gable_trace': 'gable'}[kind]
                    self.notes.append(f'Missing optional recording {key}; skipped {feature} photo measurements.')
                    return {'skipped': True}
                if (kind in ('draft_tiles', 'stair_detail') and path is not None
                        and self.resume_dir is None and not path.is_file()):
                    raise ValueError(f'Incomplete detail recordings: missing {key}')
                replay = path is not None and (self.resume_dir is None or path.is_file())
                if replay and kind == 'gable_trace':
                    # Edges are filed by crop number, so they only fit the crops they were read from.
                    recorded = self._load_recording(path, key, kind, step)
                    if recorded.get('context_digest') not in (None, self._digest(context)):
                        if self.resume_dir is None:
                            self.notes.append(f'{key} was read from other gable crops; skipped gable photo measurements.')
                            return {'skipped': True}
                        self.notes.append(f'{key} was read from other gable crops; reading them again.')
                        replay = False
                if replay and self.resume_dir is not None and kind in self.reads.PHOTO_MEASURES:
                    recorded = self._load_recording(path, key, kind, step)
                    fragment, problems = self.reads.parse(kind, recorded['answer'], context)
                    replay = self.reads._usable(kind, fragment, problems) and not recorded['answer'].get('error')
                    if roof_contract is not None:
                        replay = replay and recorded.get('roof_contract') == roof_contract
                    if facade_contract is not None:
                        replay = replay and recorded.get('facade_contract') == facade_contract
                    if gable_contract is not None:
                        replay = replay and recorded.get('gable_contract') == gable_contract
                if replay and self.resume_dir is not None and kind == 'heights':
                    recorded = self._load_recording(path, key, kind, step)
                    # Retry failed recordings. A valid empty answer still replays.
                    replay = self._height_read_error(recorded['answer'], context) is None
                if replay and self.resume_dir is not None and kind in self.reads.DETAIL_KINDS:
                    recorded = self._load_recording(path, key, kind, step)
                    answer = recorded['answer']
                    replay = not (isinstance(answer, dict) and answer.get('error'))
                if not replay:
                    estimate = self._ceiling(kind, images, context, step)
                    if not math.isfinite(estimate) or estimate < 0:
                        raise ValueError('Read ceiling must be finite and non-negative.')
                    if self.spent() + self.reserved + estimate > self.budget:
                        raise ValueError('stopped: budget')
                    self.costs.require_clear()
                    reservation = estimate
                    self.reserved += reservation
            if replay:
                if recorded is None:
                    recorded = self._load_recording(path, key, kind, step)
            else:
                stream = []
                with self.meter_lock:
                    with self.lock:
                        if self.failure:
                            raise RuntimeError(self.failure)
                    before = len(self.costs.entries())
                    try:
                        if on_text is not None and (self.stream_reader is not None or self.reader is None):
                            stream_read = self.stream_reader or self.reads.read_stream
                            answer = stream_read(kind, context, images, run=run, step=step, cancel=cancel,
                                on_text=lambda text: stream.append({'text': text}),
                                on_reset=lambda: stream.append({'reset': True}))
                        else:
                            answer = (self.reader or self.reads.read)(kind, images, context, run=run, step=step)
                    except (self.costs.CheckpointReached, self.reads.Cancelled):
                        raise
                    except Exception as exc:
                        if kind not in ('heights', *self.reads.PHOTO_MEASURES):
                            raise
                        answer = {'error': f'{type(exc).__name__}: {exc}'}
                    with self.lock:
                        usage = self.costs.entries()[before:]
                        self.reserved -= reservation
                        reservation = 0
                if kind == 'heights':
                    error = self._height_read_error(answer, context)
                    if error:
                        return {'error': _redact(error, self.secrets)}
                # Buffer by attempt: a credential may span arbitrary deltas.
                # Reset boundaries are retained for faithful streamed replay.
                combined = []
                for event in stream:
                    if event.get('reset'):
                        combined.append(event)
                    elif combined and 'text' in combined[-1]:
                        combined[-1]['text'] += event['text']
                    else:
                        combined.append(dict(event))
                recorded = {'answer': answer, 'usage': usage,
                            'model': usage[-1]['model'] if usage else self.model,
                            'kind': kind, 'step': step,
                            'context_digest': self._digest(context), 'stream': combined}
                if kind == 'heights':
                    recorded['height_read'] = height_read
                if roof_contract is not None:
                    recorded['roof_contract'] = roof_contract
                if facade_contract is not None:
                    recorded['facade_contract'] = facade_contract
                if gable_contract is not None:
                    recorded['gable_contract'] = gable_contract
                if kind in ('draft_tiles', 'stair_detail'):
                    recorded['detail_coordinates'] = context.get('detail_coordinates', 'feet')
                    views = [context.get('tile', {})] if kind == 'draft_tiles' else context.get('views', [])
                    if views and all('size' in view for view in views):
                        recorded['detail_image_sizes'] = [view['size'] for view in views]
                    else:
                        recorded['capped_detail_raster'] = True
                    if kind == 'draft_tiles':
                        recorded['legacy_tile_grid'] = context.get('legacy_tile_grid', False)
                    elif views and all('floor_box' in view for view in views):
                        recorded['stair_pages'] = [{'source': v['sheet'], 'page': v['page'],
                                                    'box': v['floor_box'], 'view_level': v['level']} for v in views]
                recorded = _scrub(recorded, self.secrets)
                raw = json.dumps(recorded, ensure_ascii=False, indent=2, allow_nan=False)
                (self.record_dir / f'{key}.json').write_text(raw + '\n', encoding='utf-8')
                # Use the scrubbed answer too: credentials must never reach the
                # engine's caches, events, or generated model.
                recorded = json.loads(raw)
            with self.lock:
                self.notes.append(f"{'Replayed' if replay else 'Read'} {key}.")
            answer = recorded['answer']
            if replay and kind in self.reads.DIAGNOSTIC_KINDS and isinstance(answer, dict) and answer.get('error'):
                answer = self._recover_detail_reply(answer, kind, context, key)
            if on_text is not None:
                events = recorded.get('stream') or [{'text': json.dumps(answer)}]
                for event in events:
                    if event.get('reset'):
                        if on_reset is not None:
                            on_reset()
                    else:
                        on_text(event['text'])
            if kind in ('draft_tiles', 'stair_detail') and isinstance(answer, dict):
                if recorded.get('detail_coordinates') != 'pixels':
                    answer = {**answer, 'legacy_detail_coordinates': True}
                if replay and recorded.get('detail_image_sizes'):
                    answer = {**answer, 'detail_image_sizes': recorded['detail_image_sizes']}
                elif not (recorded.get('detail_image_sizes') or recorded.get('capped_detail_raster')):
                    answer = {**answer, 'legacy_detail_raster': True}
            return answer
        except Exception as exc:
            if kind == 'heights' and isinstance(exc, (self.costs.CheckpointReached, self.reads.Cancelled)):
                raise
            with self.lock:
                self.failure = self.failure or _redact(f'{type(exc).__name__}: {exc}', self.secrets)
            raise RuntimeError(self.failure) from None
        finally:
            with self.lock:
                self.reserved -= reservation


def build_place(buildings, plot, photos, budget, models, *, key_dir=None,
                record_dir=None, replay_dir=None, resume_dir=None, out, photo_building=(), roles=None,
                reader=None, stream_reader=None, ceiling=None):
    """Run the editor's whole-place build locally; return the CLI exit code.

    Reader and ceiling seams are exclusively for offline callers. Capture
    service diagnostics because even a swallowed exception can echo a key.
    """
    notes, secrets, log = [], [], io.StringIO()
    stderr = sys.stderr
    wrapped, costs, started, first = None, None, 0, None
    status_log, code = [], 1
    try:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log), _local_build_ids():
            if not math.isfinite(budget) or budget < 0:
                raise ValueError('Budget must be a finite, non-negative dollar amount.')
            if sum(directory is not None for directory in (record_dir, replay_dir, resume_dir)) != 1:
                raise ValueError('Choose exactly one of --record, --replay or --resume.')
            if (record_dir is not None or resume_dir is not None) and key_dir is None:
                raise ValueError('--key-dir is required with --record or --resume.')
            if len(models) != 1 or models[0] not in PROVIDERS:
                raise ValueError('Build needs exactly one provider: gemini, claude or openai.')
            specs = [_building_spec(value) for value in buildings]
            if not specs or len({b['id'] for b in specs}) != len(specs):
                raise ValueError('Choose at least one building, with unique ids.')
            pools, storage, costs, reads, _, store = _local_services()
            from services import twin_build, twin_house_saves, twin_place
            if Path(storage.DB_PATH).resolve().parent != Path(os.environ['CHAUFFEUR_DATA_DIR']).resolve():
                raise ValueError('Storage was already imported for a different data directory; run build in a fresh process.')
            started = len(costs.entries())
            if store.place()['buildings'] or store.sources() or store.current() is not None:
                raise ValueError('Build needs empty scratch storage; choose a fresh --data-dir.')
            if record_dir is not None or resume_dir is not None:
                provider = PROVIDERS[models[0]]
                secret = (Path(key_dir) / provider['key_file']).read_text(encoding='utf-8').strip()
                secrets.append(secret)
                if not secret:
                    raise ValueError('The provider key file is empty.')
                storage.patch_settings({'llm_provider': provider['llm_provider'],
                                        provider['setting']: secret, 'model_pool_pro': ''})
            wrapped = _BuildReader(reads=reads, costs=costs, pools=pools, storage=storage,
                budget=budget, model=models[0], secrets=secrets, record_dir=record_dir,
                replay_dir=replay_dir, resume_dir=resume_dir, reader=reader, stream_reader=stream_reader, ceiling=ceiling)
            notes.append('Skipping disposable first-look outline reads on twin-outline-* threads.')
            role_map = json.loads(Path(roles).read_text(encoding='utf-8')) if roles is not None else None
            if roles is not None:
                if not isinstance(role_map, dict):
                    raise ValueError('The --roles file must be an object keyed by building id.')
                for spec in specs:
                    if spec['id'] not in role_map:
                        raise ValueError(f"The --roles file is missing building {spec['id']}.")
            rows, sources = [], {}
            # The editor mints ids from names. The CLI also accepts explicit ids;
            # use the same validated store helpers to preserve those identities.
            for spec in specs:
                with store.LIFECYCLE, store._LOCK:
                    row = store._place_state()
                    place = row['place']
                    name = store._building_name(place, spec['name'])
                    store._check_building_kind(spec['kind'])
                    store._add_building(place, spec['id'], name, spec['kind'])
                    store._save(row)
                sources[spec['id']] = store.save_source('drawing', spec['path'].name,
                    spec['path'].read_bytes(), content_type='application/pdf', part=spec['id'])
            parts = [{k: b[k] for k in ('id', 'name', 'kind')} for b in specs]
            parts.append({'id': 'lot', 'name': 'Lot', 'kind': 'lot'})
            for spec in specs:
                source = sources[spec['id']]
                info = next(s for s in store.sources() if s['id'] == source)
                pages = spec['pages'] or list(range(1, info['pages'] + 1))
                if any(p > info['pages'] for p in pages):
                    raise ValueError(f"Page outside rendered PDF for {spec['id']}.")
                if role_map is not None:
                    chosen = role_map[spec['id']]
                    if not isinstance(chosen, list) or any(not isinstance(r, dict)
                            or r.get('role') not in twin_place.BUILDING_ROLES
                            or r.get('page') not in pages for r in chosen):
                        raise ValueError(f"Invalid page roles for {spec['id']}.")
                else:
                    # Same resized pages, context and parser as sheets/suggest.
                    import base64
                    from PIL import Image
                    images = []
                    for page in pages:
                        with Image.open(io.BytesIO(store.page_image(source, page))) as image, io.BytesIO() as output:
                            image.thumbnail((768, 768), Image.Resampling.LANCZOS)
                            image.save(output, format='PNG')
                            images.append({'mime': 'image/png', 'b64': base64.b64encode(output.getvalue()).decode('ascii')})
                    raw = wrapped('sheet_roles', images, {'source': source, 'pages': info['pages'],
                        'page_numbers': pages, 'part': next(p for p in parts if p['id'] == spec['id']),
                        'parts': parts}, run='suggest', step='sheet_roles')
                    fragment, problems = reads.parse('sheet_roles', raw)
                    problems = [p for p in problems if not p.partition(':')[0].endswith('.elsewhere')]
                    if raw.get('error') or problems or any(r['page'] > info['pages'] for r in fragment.get('pages', [])):
                        raise ValueError(f"Sheet roles could not be read for {spec['id']}: {raw.get('error') or problems}")
                    chosen = [dict(r) for r in fragment.get('pages', []) if r['page'] in pages]
                    for role in chosen:
                        if role['role'] not in twin_place.BUILDING_ROLES:
                            role.update(role='other', level=None)
                if not any(r['role'] == 'floor' for r in chosen):
                    raise ValueError(f"No floor page chosen for {spec['id']}.")
                notes.append(f"sheet_roles {spec['id']}: {json.dumps(chosen)}")
                rows.extend({**r, 'source': source, 'building': spec['id']} for r in chosen)
            if plot is not None:
                path, pages = _pdf_spec(plot)
                if pages is not None and len(pages) != 1:
                    raise ValueError('Choose one plot page.')
                source = store.save_source('drawing', path.name, path.read_bytes(),
                                           content_type='application/pdf', part='lot')
                rows.append({'source': source, 'page': (pages or [1])[0], 'role': 'plot',
                             'level': None, 'building': 'lot'})
            store.set_page_roles(rows)
            if plot is not None:
                from services import twin_place_reads
                twin_place_reads.read_plot(reader=wrapped)
                _accept_plot_suggestions(store, twin_place_reads, notes)
            assignments = {}
            for value in photo_building:
                bid, equals, filename = value.partition('=')
                if not equals or bid not in sources:
                    raise ValueError('--photo-building must be an existing BUILDING_ID=IMG.')
                assignments.setdefault(Path(filename).resolve(), []).append(bid)
            photo_paths = list(dict.fromkeys([*(Path(p).resolve() for p in photos), *assignments]))
            unassigned = sum(path not in assignments for path in photo_paths)
            if len(specs) > 1 and unassigned:
                print(f"Warning: {unassigned} unassigned photo(s) will be assigned to "
                      f"{specs[0]['id']} by default. Use --photo-building to assign each photo.",
                      file=stderr)
            for path in photo_paths:
                tags = assignments.get(path, [specs[0]['id']])
                source = store.save_source('photo', path.name, path.read_bytes(), part=tags[0])
                store.set_photo_tags(source, tags)
            first = twin_build.start({'part': 'place'}, inline=True, reader=wrapped)
            bid, seen, completed = first, set(), []
            while bid:
                if bid in seen:
                    raise ValueError('Build chain repeated a part.')
                seen.add(bid)
                st = twin_build.status(bid)
                while st['state'] == 'paused' and not wrapped.failure:
                    previous = st['pause']['id']
                    _accept_build_pause(st, twin_build.answer, notes=notes)
                    st = twin_build.status(bid)
                    if st['state'] == 'paused' and st['pause']['id'] == previous:
                        raise ValueError(f"Pause {st['pause']['kind']}: suggestion could not be accepted.")
                status_log.append(st)
                if wrapped.failure:
                    raise ValueError(wrapped.failure)
                if st['state'] != 'done':
                    raise ValueError(f"Build {st['part']} ended {st['state']}.")
                completed.append(st['part'])
                bid = st.get('next')
            _drain_build_outlines()
            if wrapped.failure:
                raise ValueError(wrapped.failure)
            expected = (['lot'] if plot is not None else []) + [spec['id'] for spec in specs]
            if completed != expected:
                raise ValueError(f'Build chain incomplete: completed {completed}; expected {expected}.')
            document = twin_house_saves.current_document('Generated house')
            target = Path(out)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(_scrub(document, secrets), ensure_ascii=False, indent=2,
                                         allow_nan=False) + '\n', encoding='utf-8')
            code = 0
        if wrapped is not None and wrapped.failure:
            raise ValueError(wrapped.failure)
    except Exception as exc:
        code = 1
        notes.append(f'{type(exc).__name__}: {exc}')
    finally:
        spent = math.fsum(e['usd'] for e in costs.entries()[started:]) if costs is not None else 0
        if first is not None:
            # Also retain a pause/failure snapshot when accepting it raised.
            bid, seen = first, set()
            while bid and bid not in seen:
                seen.add(bid)
                st = twin_build.status(bid)
                if not any(s['id'] == bid for s in status_log):
                    status_log.append(st)
                bid = st.get('next')
        failure_note = notes[-1] if notes else 'Build failed.'
        if wrapped is not None:
            notes.extend(wrapped.notes)
        text = '\n'.join(notes) + '\n' + log.getvalue()
        text += '\nStep log:\n' + json.dumps(_scrub(status_log, secrets), ensure_ascii=False, indent=2) + '\n'
        target = Path(out)
        target.parent.mkdir(parents=True, exist_ok=True)
        Path(str(target) + '.notes.txt').write_text(_redact(text, secrets), encoding='utf-8')
        print(_redact(f"{'Completed' if code == 0 else 'Failed'}: {target}", secrets))
        if code:
            print(_redact(failure_note, secrets))
        print(f'Spent ${spent:.4f}')
    return code


def print_table(rows, key_path=None):
    """Print scores and partial-run status without settings or credentials."""
    key = json.loads(Path(key_path or DEFAULT_KEY).read_text(encoding='utf-8'))
    roof = key['roof']
    cells = [['Model', 'Cost ($)', 'Dimension error (ft)', 'Outline RMS (ft)',
              'Key width (ft)', 'Walls', 'Key walls min', 'Roof sections',
              'Key roof sections', 'Roof kinds', 'Key roof kinds', 'Status']]
    for row in rows:
        def score(name):
            value = row.get(name)
            return '-' if value is None else f'{value:.3f}'

        status = row.get('error') or row.get('stopped') or 'ok'
        cells.append([str(row['model']), f"{row['cost']:.4f}",
                      score('dimension_error_ft'), score('outline_rms_ft'),
                      f"{key['overall']['width_ft']:g}", str(row['walls']),
                      str(key['l1_walls_min']), str(row['roof_sections']),
                      f"{roof['sections_min']}-{roof['sections_max']}",
                      ','.join(row['roof_kinds']) or '-',
                      ','.join(sorted(roof['kinds_present'])), ' '.join(str(status).split())])
    widths = [max(len(row[i]) for row in cells) for i in range(len(cells[0]))]
    for row in cells:
        print('  '.join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    comparison = commands.add_parser('compare', help='Run a paid, budgeted comparison locally.')
    comparison.add_argument('--sheets', required=True, type=Path)
    comparison.add_argument('--budget', required=True, type=float)
    comparison.add_argument('--models', required=True, help='Comma-separated gemini,claude,openai.')
    comparison.add_argument('--out', type=Path, default=DEFAULT_OUT)
    comparison.add_argument('--data-dir', type=Path,
                            help='Storage directory (default: CHAUFFEUR_DATA_DIR or fresh scratch).')
    recording = commands.add_parser('record-place', help='Record paid, budgeted setup reads locally.')
    recording.add_argument('--sheets', required=True, type=Path)
    recording.add_argument('--plot', type=Path, help='Separate plot PDF (default: --sheets).')
    recording.add_argument('--plot-page', required=True, type=int)
    recording.add_argument('--photos', nargs='*', type=Path, default=[])
    recording.add_argument('--budget', required=True, type=float)
    recording.add_argument('--models', required=True, help='Comma-separated gemini,claude,openai.')
    recording.add_argument('--out', type=Path, default=DEFAULT_OUT)
    recording.add_argument('--data-dir', type=Path,
                           help='Storage directory (default: CHAUFFEUR_DATA_DIR or fresh scratch).')
    build = commands.add_parser('build', help='Build a whole place in scratch storage; record or replay model reads.')
    build.add_argument('--building', action='append', required=True,
                       help='id:kind:name=PDF[:page,page,...]; repeat for each building.')
    build.add_argument('--plot', required=True, help='PDF[:page] for the lot.')
    build.add_argument('--photos', action='extend', nargs='*', type=Path, default=[])
    build.add_argument('--photo-building', action='extend', nargs='+', default=[], help='BUILDING_ID=IMG')
    build.add_argument('--models', default='claude', help='One of gemini, claude, openai.')
    build.add_argument('--key-dir', type=Path)
    build.add_argument('--budget', type=float, default=10)
    mode = build.add_mutually_exclusive_group(required=True)
    mode.add_argument('--record', type=Path)
    mode.add_argument('--replay', type=Path)
    mode.add_argument('--resume', type=Path, help='Replay existing reads; record missing reads into this directory.')
    build.add_argument('--out', type=Path, required=True)
    build.add_argument('--data-dir', type=Path)
    build.add_argument('--roles', type=Path)
    args = parser.parse_args(argv)
    models = [model.strip() for model in args.models.split(',') if model.strip()]
    if not models or any(model not in PROVIDERS for model in models):
        parser.error('--models must name gemini, claude or openai.')
    if not math.isfinite(args.budget) or args.budget < 0:
        parser.error('--budget must be a finite, non-negative dollar amount.')
    try:
        if args.data_dir is not None:
            os.environ['CHAUFFEUR_DATA_DIR'] = str(args.data_dir.resolve())
        if args.command == 'build':
            return build_place(args.building, args.plot, args.photos, args.budget, models,
                key_dir=args.key_dir, record_dir=args.record, replay_dir=args.replay, resume_dir=args.resume,
                out=args.out, photo_building=args.photo_building, roles=args.roles)
        if args.command == 'record-place':
            rows = record_place(args.sheets, args.plot_page, args.photos, args.budget,
                                models, key_dir=ROOT, out_dir=args.out, plot_path=args.plot)
            for row in rows:
                status = row.get('error') or row.get('stopped') or 'ok'
                print(f"{row['model']}: ${row['cost']:.4f} {status}")
        else:
            rows = compare(args.sheets, args.budget, models, key_dir=ROOT,
                           out_dir=args.out, key_path=DEFAULT_KEY)
            print_table(rows)
        from services import twin_cost as costs
        print(f'Local ledger total: ${costs.total():.4f}')
        return 1 if any(row.get('error') for row in rows) else 0
    except Exception as exc:
        # Do not echo arbitrary exception text from an entry point that can
        # handle credentials. Per-model diagnostics above are already scrubbed.
        action = {'build': 'Build', 'record-place': 'Recording', 'compare': 'Comparison'}[args.command]
        print(f'{action} could not finish ({type(exc).__name__}).', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
