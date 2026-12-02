"""Study aids phone pages in the served PWA:
- Class row -> Units list (with progress counts, test date, and hand-made unit)
- Unit page (study sheet, folded Coming up, Materials, moving the taught line)
- Flashcards (choice right, term wrong with reveal, Skip this one hides on server)
- Test detail sheet -> Study -> practice test run + attempt stored
- Add worksheet (2 files -> stubbed review -> edit -> Save -> listed with camera mark)
- Parent views the same child's unit page with identical progress counts
- Child My Day shows "Cards to review: N" and opens today's cards
- Guard: zero browser dialogs and zero root-relative /api/ requests

Run: venv/Scripts/python.exe -B -X utf8 chauffeur/tests/test_study_view_live.py
Optional STUDY_REVIEW_OUTPUT=<dir> writes screenshots.
"""
import atexit
from contextlib import asynccontextmanager
from datetime import date, timedelta
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'chauffeur'))
DATA = tempfile.mkdtemp(prefix='chauffeur_study_view_')
os.environ['CHAUFFEUR_DATA_DIR'] = DATA
atexit.register(lambda: shutil.rmtree(DATA, ignore_errors=True))

from live_app import live_app
from services import ha_api, model_pools, storage, study_aids, study_check, study_scan, study_store as ss

TODAY = date.today()
SEED = {}


def _d(n):
    return (TODAY + timedelta(days=n)).isoformat()


def seed():
    storage.add_member({'id': 'parent', 'name': 'Jordan Ellis', 'role': 'parent', 'color_code': '#287a72'})
    storage.add_member({'id': 'kid', 'name': 'Toby Ellis', 'role': 'child', 'is_child': True,
                        'stage_override': 'navigator', 'color_code': '#6366f1'})
    bio = storage.ensure_school_class('kid', 'bio_101', 'BIO.101')
    storage.update_school_class(bio['id'], {'name': 'Biology'})

    # Unit 1: 3 materials (one past the line), 2 sections, 6 cards.
    u1 = ss.create_unit('kid', 'bio_101', 'Cell Biology')
    m1, _ = ss.upsert_canvas_material(
        u1['id'], 'kid', 'item_1', type='Page', title='Cell Parts Notes', position=1,
        text='Mitochondria make energy. The cell membrane controls entry.',
        canvas_updated=None, readable=True, meta={'drip': True})
    m2, _ = ss.upsert_canvas_material(
        u1['id'], 'kid', 'item_2', type='Page', title='Membrane Transport', position=2,
        text='Osmosis moves water across a membrane.',
        canvas_updated=None, readable=True, meta={'drip': True})
    m3, _ = ss.upsert_canvas_material(
        u1['id'], 'kid', 'item_3', type='File', title='Cell Division Slides', position=3,
        text='Mitosis splits one cell into two identical cells.',
        canvas_updated=None, readable=True, meta={'drip': True})
    # auto_line is 0 (drip-fed, nothing unlocked yet); hand_line=2 makes m1 & m2 taught, m3 coming up.
    ss.update_unit(u1['id'], {'hand_line': 2})

    ss.add_section(
        u1['id'], 'Cell Structure',
        ['Mitochondria produce energy for the cell.', 'The cell membrane controls what enters and leaves.'],
        [m1['id']])
    ss.add_section(
        u1['id'], 'Cell Division',
        ['Mitosis creates two identical daughter cells.'],
        [m3['id']])

    c1 = ss.add_card(u1['id'], m1['id'], 'Which organelle makes energy for the cell?', {
        'kind': 'choice', 'choices': ['Nucleus', 'Mitochondria', 'Ribosome'],
        'correct_index': 1, 'correct': 'Mitochondria',
        'why': 'Mitochondria turn food into usable energy.'})
    c2 = ss.add_card(u1['id'], m1['id'], 'What is the outer boundary of an animal cell?', {
        'kind': 'term', 'correct': 'Cell membrane', 'accept': ['plasma membrane'],
        'why': 'The cell membrane controls what enters and leaves.'})
    c3 = ss.add_card(u1['id'], m1['id'], 'What stores genetic instructions in a cell?', {
        'kind': 'term', 'correct': 'DNA',
        'why': 'DNA holds the instructions for building proteins.'})
    c4 = ss.add_card(u1['id'], m1['id'], 'How many main statements are in cell theory?', {
        'kind': 'number', 'value': 3, 'tolerance': 0, 'correct': '3',
        'why': 'Cell theory has three main statements.'})
    ss.add_card(u1['id'], m2['id'], 'What is the movement of water across a membrane?', {
        'kind': 'term', 'correct': 'Osmosis',
        'why': 'Osmosis moves water from high to low concentration.'})
    ss.add_card(u1['id'], m3['id'], 'What process divides one cell into two identical cells?', {
        'kind': 'term', 'correct': 'Mitosis',
        'why': 'Mitosis produces two identical cells.'})

    # Reviews: c4 Known (not due today), c3 Learning (due today), c1/c2/c5 Not started (due today).
    ss.put_review('kid', c4['id'], box=3, due_on=TODAY + timedelta(days=4), last_status='right')
    ss.put_review('kid', c3['id'], box=1, due_on=TODAY, last_status='wrong')

    # Test task in 3 days linked to Unit 1, with one stored practice test (choice + term).
    from models.schemas import KidTask
    task = KidTask(
        id='bio_unit1_test', member_id='kid', source='ics', title='Biology Unit 1 Test',
        due_date=_d(3), kind='test', course_key='bio_101', course_label='BIO.101').model_dump()
    storage.add_kid_task(task)
    ss.set_test_units('bio_unit1_test', [u1['id']], by_hand=True)
    test = ss.save_test('bio_unit1_test', [u1['id']], [
        {'id': 'q1', 'prompt': 'Which structure produces energy in the cell?',
         'answer': {'kind': 'choice', 'choices': ['Vacuole', 'Mitochondria', 'Cell wall'],
                    'correct_index': 1, 'correct': 'Mitochondria',
                    'why': 'Mitochondria generate ATP energy.'},
         'material_id': m1['id']},
        {'id': 'q2', 'prompt': 'What controls what enters and leaves the cell?',
         'answer': {'kind': 'term', 'correct': 'Cell membrane', 'accept': ['plasma membrane'],
                    'why': 'The membrane is selectively permeable.'},
         'material_id': m1['id']},
    ], 'seed-hash')

    # Hand-made unit with no test.
    u2 = ss.create_unit('kid', 'bio_101', 'Lab Safety')

    storage.set_cached_schedule({'events': [], 'assignments': {}, 'matched_rules': {},
                                 'scheduled_errands': []})

    SEED.update(unit1_id=u1['id'], unit2_id=u2['id'], task_id='bio_unit1_test',
                test_id=test['id'], card1_id=c1['id'], card2_id=c2['id'], card_skip_id=c3['id'])


def _login(page, key):
    token = storage.create_member_token(key)
    values = {'chauffeur_member_id': key, 'chauffeur_member_token': token,
              'chauffeur_member_token_for': key, 'chauffeur_view': 'myday',
              'chauffeur_theme': 'dark'}
    page.add_init_script('Object.entries(' + json.dumps(values) +
                         ').forEach(([k,v])=>localStorage.setItem(k,v));')


def _install_guards(page):
    dialogs = []
    page.on('dialog', lambda d: (dialogs.append(d.message), d.dismiss()))
    page.add_init_script("""() => {
        window.__rootApiCalls = [];
        const origFetch = window.fetch.bind(window);
        window.fetch = function(input, init) {
            const url = typeof input === 'string' ? input : (input && input.url) || '';
            if (url.startsWith('/api/')) window.__rootApiCalls.push(url);
            return origFetch(input, init);
        };
    }""")
    return dialogs


def _assert_guards(page, errors, dialogs):
    root_calls = page.evaluate('window.__rootApiCalls || []')
    assert not dialogs, f'Browser dialog fired: {dialogs}'
    assert not root_calls, f'Root-relative /api/ fetch detected: {root_calls}'
    assert not errors, f'Page errors: {errors}'


def _stub(page):
    def static_asset(route):
        if route.request.resource_type in ('script', 'stylesheet'):
            route.fulfill(response=route.fetch(max_retries=2))
        else:
            route.continue_()
    page.route('**/static/**', static_asset)
    page.route('**/api/stream*', lambda r: r.fulfill(status=204, body=''))
    page.route('**/api/v2/chat/stream*', lambda r: r.fulfill(status=204, body=''))
    page.route('**/api/music/favorites*', lambda r: r.fulfill(json={'items': []}))
    page.route('**/api/schedule?*', lambda r: r.fulfill(json={'events': [], 'assignments': {}}))


def _browser_ctx(served):
    """Launch via live_app, falling back to installed Chrome channel if bundled Chromium is missing."""
    from playwright.sync_api import sync_playwright

    class _FallbackBrowser:
        def __init__(self):
            self._inner = None
            self._pw = None
            self._b = None

        def __enter__(self):
            try:
                self._inner = served.browser(reduced_motion='reduce', has_touch=True)
                return self._inner.__enter__()
            except Exception as exc:
                if 'Executable' not in str(exc) and 'browser' not in str(exc).lower():
                    raise
                self._inner = None
                self._pw = sync_playwright().start()
                self._b = self._pw.chromium.launch(channel='chrome')
                return self._b.new_page(viewport={'width': 390, 'height': 844},
                                        reduced_motion='reduce', has_touch=True)

        def __exit__(self, *exc):
            if self._inner is not None:
                return self._inner.__exit__(*exc)
            try:
                if self._b:
                    self._b.close()
            finally:
                if self._pw:
                    self._pw.stop()
            return False

    return _FallbackBrowser()


def _open(served, page, key):
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    dialogs = _install_guards(page)
    page.set_viewport_size({'width': 390, 'height': 844})
    _stub(page)
    _login(page, key)
    page.goto(served.url('app'), wait_until='domcontentloaded')
    page.wait_for_timeout(500)
    if page.locator('#pin-modal-skip').is_visible():
        page.locator('#pin-modal-skip').click()
    page.wait_for_selector('#screen-schedule:not(.hidden)')
    page.wait_for_function('membersData.length > 0')
    return errors, dialogs


def check_kid_flow(served, output):
    """Scenarios 7, 1, 2, 3, 4, 5, and 8 for the child at 390x844."""
    with _browser_ctx(served) as page:
        errors, dialogs = _open(served, page, 'kid')

        # Scenario 7: My Day for child with due cards shows "Cards to review: N".
        page.evaluate("setView('myday')")
        page.evaluate('void renderMyDay()')
        due_row = page.locator('[data-study-due-row]')
        due_row.wait_for()
        due_text = due_row.inner_text()
        assert 'Cards to review: 4' in due_text, f'Expected Cards to review: 4, got {due_text!r}'
        due_row.click()
        study = page.locator('#pwa-study-body')
        study.wait_for()
        page.wait_for_selector('#pwa-study-body >> text=1 of 4')
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")

        # Scenario 1: School -> class Units -> both units, progress counts, and test date.
        page.evaluate("pwaSchoolOpen('kid')")
        school = page.locator('#pwa-school-body')
        school.locator('summary:has-text("Classes")').wait_for()
        details_cls = school.locator('details:has(summary:has-text("Classes"))')
        if details_cls.get_attribute('open') is None:
            details_cls.locator('summary').click()
        units_btn = school.locator('[data-study-units]').first
        units_btn.wait_for()
        units_btn.click()

        study = page.locator('#pwa-study-body')
        study.locator('text=Cell Biology').wait_for()
        units_text = study.inner_text()
        assert 'Cell Biology' in units_text and 'Lab Safety' in units_text, units_text
        assert 'Known 1 · Learning 1 · Not started 3' in units_text, units_text
        assert 'Biology Unit 1 Test' in units_text, units_text
        test_day = str((TODAY + timedelta(days=3)).day)
        assert test_day in units_text, f'Expected test date day {test_day} in {units_text!r}'
        if output:
            page.screenshot(path=str(Path(output, 'study-units-list.png')))

        # Scenario 2: Unit page shows study sheet, folded Coming up, Materials;
        # "Covered up to here" on first material moves the line and re-renders.
        study.locator('[data-study-unit-id]', has_text='Cell Biology').click()
        study.locator('text=Cell Structure').wait_for()
        unit_text = study.inner_text()
        assert 'Covered up to: Membrane Transport' in unit_text, unit_text
        assert 'Mitochondria produce energy for the cell.' in unit_text, unit_text

        coming = study.locator('[data-study-coming-up]')
        assert coming.count() == 1 and coming.get_attribute('open') is None, 'Coming up must start folded'
        coming.locator('summary').click()
        coming_text = coming.inner_text()
        assert 'Cell Division' in coming_text and '1' in coming_text, coming_text

        mats = study.locator('[data-study-materials]')
        assert mats.count() == 1 and mats.get_attribute('open') is None, 'Materials must start folded'
        mats.locator('summary').click()
        mats_text = mats.inner_text()
        assert 'Cell Parts Notes' in mats_text and 'Membrane Transport' in mats_text and 'Cell Division Slides' in mats_text, mats_text
        if output:
            page.screenshot(path=str(Path(output, 'study-unit-page.png')))

        first_mat = mats.locator('[data-study-material-id]').first
        first_mat.locator('[data-study-line-btn]').click()
        study.locator('text=Covered up to: Cell Parts Notes').wait_for()

        # Scenario 3: Flashcards: choice right, term wrong (reveal shows correct + why), Skip this one hides card.
        study.locator('[data-study-practice-cards]').click()
        study.locator('text=Which organelle makes energy for the cell?').wait_for()
        study.locator('[data-study-choice]', has_text='Mitochondria').click()
        study.locator('text=Right').wait_for()
        rev1 = study.inner_text()
        assert 'Mitochondria' in rev1 and 'Mitochondria turn food into usable energy.' in rev1, rev1
        if output:
            page.screenshot(path=str(Path(output, 'study-card-reveal.png')))
        study.locator('[data-study-next]').click()

        study.locator('text=What is the outer boundary of an animal cell?').wait_for()
        study.locator('[data-study-answer]').fill('cytoplasm')
        study.locator('[data-study-check]').click()
        study.locator('text=Not quite').wait_for()
        rev2 = study.inner_text()
        assert 'Cell membrane' in rev2 and 'The cell membrane controls what enters and leaves.' in rev2, rev2
        study.locator('[data-study-next]').click()

        study.locator('text=What stores genetic instructions in a cell?').wait_for()
        study.locator('[data-study-skip]').click()
        page.wait_for_timeout(300)
        skipped_card = ss.get_card(SEED['card_skip_id'])
        assert skipped_card and skipped_card['hidden'] is True, f'Expected card hidden on server: {skipped_card}'

        # Close study sheet and test Scenario 4: Test detail sheet -> Study -> Practice test.
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")
        page.evaluate(f"openKidTaskDetail('{SEED['task_id']}')")
        detail = page.locator('.pwa-prompt-overlay').last
        detail.locator('[data-study]').wait_for()
        detail.locator('[data-study]').click()

        study = page.locator('#pwa-study-body')
        study.locator('[data-study-start-test]').wait_for()
        study.locator('[data-study-start-test]').click()

        # Q1 choice right
        study.locator('text=Which structure produces energy in the cell?').wait_for()
        study.locator('[data-study-choice]', has_text='Mitochondria').click()
        study.locator('text=Right').wait_for()
        study.locator('[data-study-next]').click()

        # Q2 term wrong -> 1 of 2 + Try the missed ones
        study.locator('text=What controls what enters and leaves the cell?').wait_for()
        study.locator('[data-study-answer]').fill('ribosome')
        study.locator('[data-study-check]').click()
        study.locator('text=Not quite').wait_for()
        study.locator('[data-study-next]').click()

        study.locator('[data-study-attempt-line]').wait_for()
        res_text = study.inner_text()
        assert '1 of 2' in res_text, res_text
        assert 'Try the missed ones' in res_text, res_text
        if output:
            page.screenshot(path=str(Path(output, 'study-test-result.png')))

        attempts = ss.list_attempts('kid', SEED['test_id'])
        assert len(attempts) == 1 and attempts[0]['right'] == 1 and attempts[0]['total'] == 2, attempts

        # Scenario 5: Add worksheet: set 2 files -> review shows stubbed text -> edit -> Save -> unit lists 📷 worksheet.
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")
        page.evaluate(f"pwaStudyOpenUnit('kid', '{SEED['unit1_id']}')")
        study = page.locator('#pwa-study-body')
        study.locator('[data-study-add-worksheet]').wait_for()
        study.locator('[data-study-add-worksheet]').click()

        file_input = study.locator('input[type="file"][data-study-worksheet-input]')
        file_input.wait_for(state='attached')
        file_input.set_input_files([
            {'name': 'page1.jpg', 'mimeType': 'image/jpeg', 'buffer': b'\xff\xd8\xff\xd9'},
            {'name': 'page2.jpg', 'mimeType': 'image/jpeg', 'buffer': b'\xff\xd8\xff\xd9'},
        ])
        study.locator('[data-study-ws-text]').wait_for()
        review_text = study.inner_text()
        assert "Photos aren't kept, only this text." in review_text, review_text
        assert 'Organelles: nucleus controls the cell' in study.locator('[data-study-ws-text]').input_value()
        study.locator('[data-study-ws-title]').fill('Cell Organelles Worksheet')
        study.locator('[data-study-ws-text]').fill('Organelles: nucleus controls the cell; ribosome builds proteins.')
        study.locator('[data-study-ws-save]').click()

        study.locator('[data-study-materials]').wait_for()
        mats = study.locator('[data-study-materials]')
        if mats.get_attribute('open') is None:
            mats.locator('summary').click()
        mats_after = mats.inner_text()
        assert 'Cell Organelles Worksheet' in mats_after and '📷' in mats_after, mats_after

        _assert_guards(page, errors, dialogs)


def check_parent_flow(served, output):
    """Scenario 6 & 8: Parent opens the child's unit page and sees the same progress counts."""
    expected = study_aids.progress('kid', SEED['unit1_id'])
    expected_line = f"Known {expected['known']} · Learning {expected['learning']} · Not started {expected['not_started']}"
    with _browser_ctx(served) as page:
        errors, dialogs = _open(served, page, 'parent')
        page.evaluate("pwaSchoolOpen('kid')")
        school = page.locator('#pwa-school-body')
        school.locator('summary:has-text("Classes")').wait_for()
        details_cls = school.locator('details:has(summary:has-text("Classes"))')
        if details_cls.get_attribute('open') is None:
            details_cls.locator('summary').click()
        school.locator('[data-study-units]').first.click()

        study = page.locator('#pwa-study-body')
        study.locator('[data-study-unit-id]', has_text='Cell Biology').wait_for()
        assert expected_line in study.inner_text(), f'Expected {expected_line!r} in {study.inner_text()!r}'
        study.locator('[data-study-unit-id]', has_text='Cell Biology').click()
        study.locator('text=Cell Structure').wait_for()
        assert expected_line in study.inner_text(), f'Expected {expected_line!r} on parent unit page'
        # Verify adult skin attribute on sheet
        has_skin = page.evaluate("!!document.querySelector('#pwa-study-overlay .pwa-sheet[data-pwa-skin]')")
        assert has_skin, 'Adult study sheet must carry data-pwa-skin'
        _assert_guards(page, errors, dialogs)


def run():
    ha_api.get_states = lambda *a, **kw: []
    ha_api.get_state = lambda *a, **kw: None
    study_scan.read_worksheet = lambda member_id, images: {
        'title': 'Lab Diagram Sheet',
        'text': 'Organelles: nucleus controls the cell; ribosome makes proteins.',
        'error': None,
    }
    study_check.grade = lambda question, answer, given, **kw: {
        'status': 'right', 'by': 'grader', 'note': 'Good explanation.',
        'missing': [], 'correct': answer.get('correct', ''), 'why': answer.get('why', ''),
    }
    model_pools.call_pool_json = lambda *a, **kw: (_ for _ in ()).throw(AssertionError('Live pool call in test'))

    import main

    @asynccontextmanager
    async def isolated_lifespan(app):
        yield

    main.app.router.lifespan_context = isolated_lifespan
    served = live_app(seed)
    if served is None:
        return
    output = os.environ.get('STUDY_REVIEW_OUTPUT')
    if output:
        Path(output).mkdir(parents=True, exist_ok=True)
    check_kid_flow(served, output)
    print('PASS  kid: My Day, Units, unit page + line, flashcards + skip, practice test, add worksheet')
    check_parent_flow(served, output)
    print('PASS  parent: child unit page progress parity + adult skin + no dialogs/root /api/')


if __name__ == '__main__':
    run()
