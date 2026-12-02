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

    # Unit 1: 3 source materials, unreadable link/file fixtures, 2 sections, 6 cards.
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
    for index, (reason, title) in enumerate([
            ('sign-in', 'Shared reading'), ('video', 'Class video'), ('tool', 'Class tool'),
            ('too large', 'Large handout'), ('blocked', 'Unavailable reading')]):
        ss.upsert_canvas_material(u1['id'], 'kid', f'item_3#link{index}', type='Link',
            title=title, position=3, text='', canvas_updated=None, readable=False,
            meta={'parent': 'item_3', 'url': 'https://docs.google.com/document/d/demo/edit',
                  'unread_reason': reason, 'drip': True})
    ss.upsert_canvas_material(u1['id'], 'kid', 'item_3_unreadable', type='File',
        title='Unreadable file', position=3, text='', canvas_updated=None, readable=False, meta={'drip': True})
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
    page.add_init_script("""(() => {
        window.__rootApiCalls = [];
        const origFetch = window.fetch.bind(window);
        window.fetch = function(input, init) {
            const url = typeof input === 'string' ? input : (input && input.url) || '';
            if (url.startsWith('/api/')) window.__rootApiCalls.push(url);
            return origFetch(input, init);
        };
    })();""")
    return dialogs


def _assert_guards(page, errors, dialogs):
    assert page.evaluate('Array.isArray(window.__rootApiCalls)'), 'Root /api/ guard did not run'
    root_calls = page.evaluate('window.__rootApiCalls')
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


def _browser_ctx(served, prefer_chrome=False):
    """Launch via live_app, falling back to installed Chrome channel if bundled Chromium is missing."""
    from playwright.sync_api import sync_playwright

    class _FallbackBrowser:
        def __init__(self):
            self._inner = None
            self._pw = None
            self._b = None

        def __enter__(self):
            if prefer_chrome:
                self._pw = sync_playwright().start()
                self._b = self._pw.chromium.launch(channel='chrome')
                return self._b.new_page(viewport={'width': 390, 'height': 844},
                                        reduced_motion='reduce', has_touch=True)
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
    assert page.evaluate('Array.isArray(window.__rootApiCalls)'), 'window.__rootApiCalls missing after load'
    return errors, dialogs


def _prove_root_api_guard(page):
    page.route('**/api/__probe', lambda r: r.fulfill(status=204, body=''))
    try:
        page.evaluate("async () => { await fetch('/api/__probe').catch(() => {}); }")
        recorded = page.evaluate('window.__rootApiCalls.slice()')
        assert '/api/__probe' in recorded, f'Guard did not record /api/__probe: {recorded!r}'
        page.evaluate('window.__rootApiCalls.length = 0')
    finally:
        page.unroute('**/api/__probe')


def _wait_held(page, held, count=1, timeout_ms=3000):
    for _ in range(max(1, timeout_ms // 50)):
        if len(held) >= count:
            return
        page.wait_for_timeout(50)
    assert len(held) >= count, f'Expected {count} held request(s), got {len(held)}'


def check_kid_flow(served, output):
    """Scenarios 7, 1, 2, 3, 4, 5, and 8 for the child at 390x844."""
    with _browser_ctx(served) as page:
        errors, dialogs = _open(served, page, 'kid')
        _prove_root_api_guard(page)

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
        for title, label in [('Shared reading', "Can't read this · needs sign-in"),
                             ('Class video', "Can't read this · video"),
                             ('Class tool', "Can't read this · Canvas tool"),
                             ('Large handout', "Can't read this · too large"),
                             ('Unavailable reading', "Can't read this"),
                             ('Unreadable file', "Can't read this file")]:
            row_text = mats.locator('[data-study-material-id]', has_text=title).inner_text()
            assert label in row_text, row_text
            if title == 'Unavailable reading':
                assert "Can't read this \u00b7" not in row_text, row_text
                assert "Can't read this file" not in row_text, row_text
            if title != 'Unreadable file':
                assert 'docs.google.com' in row_text, row_text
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


def check_review_fixes(served):
    """Regression coverage for stale responses, Skip/Next race, test unit picker, and server errors."""
    # Seed isolated data for race, picker, and error checks without perturbing earlier scenarios.
    u3 = ss.create_unit('kid', 'bio_101', 'Genetics')
    mg, _ = ss.upsert_canvas_material(
        u3['id'], 'kid', 'gen_1', type='Page', title='Base Pairs', position=1,
        text='Adenine pairs with thymine. DNA holds genetic code in the nucleus.',
        canvas_updated=None, readable=True, meta={})
    ss.add_card(u3['id'], mg['id'], 'Which base pairs with A?', {
        'kind': 'choice', 'choices': ['C', 'T', 'G'],
        'correct_index': 1, 'correct': 'T', 'why': 'A pairs with T in DNA.'})
    ss.add_card(u3['id'], mg['id'], 'Which molecule carries genetic code?', {
        'kind': 'choice', 'choices': ['Lipid', 'DNA', 'Starch'],
        'correct_index': 1, 'correct': 'DNA', 'why': 'DNA stores heredity.'})
    ss.add_card(u3['id'], mg['id'], 'Where are chromosomes located?', {
        'kind': 'choice', 'choices': ['Nucleus', 'Membrane', 'Vacuole'],
        'correct_index': 0, 'correct': 'Nucleus', 'why': 'Chromosomes live in the nucleus.'})

    hist = storage.ensure_school_class('kid', 'hist_101', 'HIST.101')
    storage.update_school_class(hist['id'], {'name': 'World History'})
    from models.schemas import KidTask
    hist_task = KidTask(
        id='hist_quiz_unlinked', member_id='kid', source='ics', title='World History Quiz',
        due_date=_d(4), kind='test', course_key='hist_101', course_label='HIST.101').model_dump()
    storage.add_kid_task(hist_task)

    with _browser_ctx(served) as page:
        errors, dialogs = _open(served, page, 'kid')

        # 1a. Stale answer response after Close: sheet must stay closed.
        page.evaluate(f"pwaStudyOpenUnit('kid', '{u3['id']}')")
        study = page.locator('#pwa-study-body')
        study.locator('[data-study-practice-cards]').wait_for()
        study.locator('[data-study-practice-cards]').click()
        study.locator('text=Which base pairs with A?').wait_for()

        held_ans = []
        ans_pat = '**/api/study/cards/*/answer'
        page.route(ans_pat, lambda r: held_ans.append(r))
        try:
            study.locator('[data-study-choice]', has_text='T').click()
            _wait_held(page, held_ans)
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")
            held_ans.pop(0).continue_()
        finally:
            while held_ans:
                held_ans.pop(0).continue_()
            page.unroute(ans_pat)
        page.wait_for_timeout(400)
        assert not page.evaluate("!!document.getElementById('pwa-study-overlay')"), (
            'Stale answer response re-opened the closed study sheet'
        )

        # 1b. Opening Unit A then Unit B quickly: Unit B must stay on screen.
        held_a = []
        unit_a_pat = f"**/api/study/units/{SEED['unit1_id']}?*"
        page.route(unit_a_pat, lambda r: held_a.append(r))
        try:
            page.evaluate(f"pwaStudyOpenUnit('kid', '{SEED['unit1_id']}')")
            _wait_held(page, held_a)
            page.evaluate(f"pwaStudyOpenUnit('kid', '{SEED['unit2_id']}')")
            study.locator('text=Lab Safety').wait_for()
            held_a.pop(0).continue_()
        finally:
            while held_a:
                held_a.pop(0).continue_()
            page.unroute(unit_a_pat)
        page.wait_for_timeout(400)
        unit_b_text = study.inner_text()
        assert 'Lab Safety' in unit_b_text and 'Cell Biology' not in unit_b_text, (
            f'Stale Unit A overwrote Unit B: {unit_b_text!r}'
        )
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")

        # 2. Hide a card with hide request held, tap Next: Next is disabled, and after
        #    release the card shown is the one right after the skipped card (card 2, not card 3).
        page.evaluate(f"pwaStudyOpenUnit('kid', '{u3['id']}')")
        study.locator('[data-study-practice-cards]').wait_for()
        study.locator('[data-study-practice-cards]').click()
        study.locator('text=Which base pairs with A?').wait_for()
        study.locator('[data-study-choice]', has_text='T').click()
        study.locator('[data-study-next]').wait_for()

        held_hide = []
        hide_pat = '**/api/study/cards/*/hide'
        page.route(hide_pat, lambda r: held_hide.append(r))
        try:
            study.locator('[data-study-skip]').click()
            _wait_held(page, held_hide)
            assert study.locator('[data-study-next]').is_disabled(), 'Next must be disabled while Skip/hide is in flight'
            assert study.locator('[data-study-skip]').is_disabled(), 'Skip must be disabled while Skip/hide is in flight'
            # Even a forced tap on Next must not advance while hide is in flight.
            study.locator('[data-study-next]').click(force=True)
            held_hide.pop(0).continue_()
        finally:
            while held_hide:
                held_hide.pop(0).continue_()
            page.unroute(hide_pat)

        study.locator('text=Which molecule carries genetic code?').wait_for()
        after_skip_text = study.inner_text()
        assert '2 of 3' in after_skip_text, f'Expected card 2 of 3 right after skipped card, got {after_skip_text!r}'
        assert 'Where are chromosomes located?' not in after_skip_text, (
            f'Skipped past card 2 to card 3: {after_skip_text!r}'
        )
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")

        # 3. Unlinked test in a class with no units while another class has units:
        #    picker offers none and shows "No units for this class yet." + New unit button.
        page.evaluate(
            f"pwaStudyOpenTest('kid', 'hist_quiz_unlinked', "
            f"{{title: 'World History Quiz', due_date: '{_d(4)}', class_key: 'hist_101'}})"
        )
        study.locator('text=Which unit is this test on?').wait_for()
        picker_text = study.inner_text()
        assert study.locator('[data-study-pick-unit]').count() == 0, (
            f'Other classes units leaked into picker: {picker_text!r}'
        )
        assert 'Cell Biology' not in picker_text and 'Lab Safety' not in picker_text, picker_text
        assert 'No units for this class yet.' in picker_text, picker_text
        new_unit_btn = study.locator('[data-study-new-unit]')
        assert new_unit_btn.is_visible() and 'New unit' in new_unit_btn.inner_text(), picker_text
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")

        # 5a. Units GET returning 403 with a detail: detail (escaped) and Try again show (never empty list).
        err_detail = 'Only parents or Toby can open <this> class.'
        units_pat = '**/api/study/units?*'
        page.route(units_pat, lambda r: r.fulfill(status=403, json={'detail': err_detail}))
        try:
            page.evaluate("pwaStudyOpenUnits('kid', 'bio_101', 'Biology')")
            study.locator('[data-study-retry]').wait_for()
            err_text = study.inner_text()
            assert err_detail in err_text, f'Expected server detail in {err_text!r}'
            assert 'Try again' in study.locator('[data-study-retry]').inner_text(), err_text
            assert 'No units yet' not in err_text, err_text
        finally:
            page.unroute(units_pat)
        # Clicking Try again recovers and loads the units.
        study.locator('[data-study-retry]').click()
        study.locator('text=Cell Biology').wait_for()
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")

        # 5b. Failed units GET during unlinked test load shows detail + Try again and never enters picker.
        picker_err = 'Units temporarily unavailable for this class.'
        page.route(units_pat, lambda r: r.fulfill(status=403, json={'detail': picker_err}))
        try:
            page.evaluate(
                f"pwaStudyOpenTest('kid', 'hist_quiz_unlinked', "
                f"{{title: 'World History Quiz', due_date: '{_d(4)}', class_key: 'hist_101'}})"
            )
            study.locator('[data-study-retry]').wait_for()
            err_text = study.inner_text()
            assert picker_err in err_text, f'Expected server detail in {err_text!r}'
            assert 'Which unit is this test on?' not in err_text, err_text
        finally:
            page.unroute(units_pat)
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")

        _assert_guards(page, errors, dialogs)


def check_final_review_fixes(served, review_shots=None):
    """Final review scenarios:
    - Today deck renders cards from {cards, pending_count}.
    - Two upcoming tests linked to one unit: second test goes straight to Make practice test (no picker, no units fetch).
    - Missing state.info.class_key falls back to GET's class_key in picker.
    - pending_count > 0 on Today deck: POSTs pending/check once, shows waiting line, then checked result or not-checked-yet.
    - pending_count > 0 on unit page (including failed check silently cleared) and test page (refetches last_attempt).
    - none + message shows both message and Make practice test button; waiting shows Refresh and Refresh reloads.
    """
    from models.schemas import KidTask

    # Second upcoming test linked to Unit 1 (Cell Biology already has bio_unit1_test due _d(3)).
    quiz2 = KidTask(
        id='bio_unit1_quiz2', member_id='kid', source='ics', title='Biology Unit 1 Review Quiz',
        due_date=_d(5), kind='test', course_key='bio_101', course_label='BIO.101').model_dump()
    storage.add_kid_task(quiz2)
    ss.set_test_units('bio_unit1_quiz2', [SEED['unit1_id']], by_hand=True)

    # Unlinked history test to check GET class_key fallback when state.info.class_key is omitted.
    hist_task2 = KidTask(
        id='hist_midterm_no_info_ck', member_id='kid', source='ics', title='World History Midterm',
        due_date=_d(6), kind='test', course_key='hist_101', course_label='HIST.101').model_dump()
    storage.add_kid_task(hist_task2)

    # Dedicated unit + explain cards + stored test with pending question for pending-check coverage.
    u_pend = ss.create_unit('kid', 'bio_101', 'Enzymes & Energy')
    m_pend, _ = ss.upsert_canvas_material(
        u_pend['id'], 'kid', 'enz_1', type='Page', title='Enzyme Notes', position=1,
        text='Enzymes lower activation energy. Heat can denature an enzyme shape.',
        canvas_updated=None, readable=True, meta={})
    c_p1 = ss.add_card(u_pend['id'], m_pend['id'], 'How do enzymes speed up reactions?', {
        'kind': 'explain', 'correct': 'They lower the activation energy needed for the reaction.',
        'key_points': ['lower activation energy'], 'why': 'Lower activation energy lets reactions happen faster.'})
    c_p2 = ss.add_card(u_pend['id'], m_pend['id'], 'What happens when an enzyme gets too hot?', {
        'kind': 'explain', 'correct': 'It denatures and loses its active site shape.',
        'key_points': ['denatures', 'loses shape'], 'why': 'Heat disrupts the folded protein structure.'})

    # Seed a stored test with a finished attempt holding 1 pending question.
    pend_task = KidTask(
        id='bio_enzyme_check', member_id='kid', source='ics', title='Enzymes Checkpoint',
        due_date=_d(2), kind='test', course_key='bio_101', course_label='BIO.101').model_dump()
    storage.add_kid_task(pend_task)
    ss.set_test_units('bio_enzyme_check', [u_pend['id']], by_hand=True)
    pend_test = ss.save_test('bio_enzyme_check', [u_pend['id']], [
        {'id': 'q_exp', 'prompt': 'Explain why enzymes speed up chemical reactions.',
         'answer': {'kind': 'explain', 'correct': 'They lower activation energy.',
                    'key_points': ['lower activation energy'], 'why': 'Lower activation energy speeds reactions.'},
         'material_id': m_pend['id']},
    ], 'enzyme-hash')

    orig_grade = study_check.grade
    try:
        with _browser_ctx(served, prefer_chrome=bool(review_shots)) as page:
            errors, dialogs = _open(served, page, 'kid')
            study = page.locator('#pwa-study-body')

            # 1. Two upcoming tests linked to one unit: second test goes straight to New practice test
            #    (no picker and no GET /api/study/units).
            unit_gets = []
            units_pat = '**/api/study/units?*'
            page.route(units_pat, lambda r: (unit_gets.append(r.request.url), r.continue_()))
            try:
                page.evaluate(
                    f"pwaStudyOpenTest('kid', 'bio_unit1_quiz2', "
                    f"{{title: 'Biology Unit 1 Review Quiz', due_date: '{_d(5)}'}})"
                )
                study.locator('[data-study-make-test]').wait_for()
                second_text = study.inner_text()
                assert 'New practice test' in second_text, second_text
                assert 'Which unit is this test on?' not in second_text, second_text
                assert not unit_gets, f'Linked test should not fetch units: {unit_gets}'
            finally:
                page.unroute(units_pat)
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            # 1b. Unlinked test opened without state.info.class_key uses GET's class_key for the picker.
            page.evaluate(
                f"pwaStudyOpenTest('kid', 'hist_midterm_no_info_ck', "
                f"{{title: 'World History Midterm', due_date: '{_d(6)}'}})"
            )
            study.locator('text=Which unit is this test on?').wait_for()
            picker_text = study.inner_text()
            assert study.locator('[data-study-pick-unit]').count() == 0, picker_text
            assert 'Cell Biology' not in picker_text, picker_text
            assert 'No units for this class yet.' in picker_text, picker_text
            assert study.locator('[data-study-new-unit]').is_visible(), picker_text
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            # 2a. Today deck with pending_count=2 and grader unavailable (still_pending=2, checked=[]):
            #     renders cards from {cards, pending_count}, shows waiting amber line while held,
            #     POSTs pending/check once, then shows "not checked yet" line.
            ss.save_pending('kid', 'card', 'They lower activation energy.', card_id=c_p1['id'])
            ss.save_pending('kid', 'card', 'It freezes solid.', card_id=c_p2['id'])
            study_check.grade = lambda q, a, g, **kw: {
                'status': 'pending', 'by': 'grader', 'note': '',
                'missing': [], 'correct': a.get('correct', ''), 'why': a.get('why', ''),
            }
            held_pend = []
            pend_posts = []
            pend_pat = '**/api/study/pending/check'
            def _hold_pend(route):
                pend_posts.append(route.request.url)
                held_pend.append(route)
            page.route(pend_pat, _hold_pend)
            try:
                page.evaluate("pwaStudyOpenToday('kid')")
                study.locator('[data-study-counter]').wait_for()
                _wait_held(page, held_pend)
                waiting_text = study.inner_text()
                assert 'Checking 2 earlier answers' in waiting_text, waiting_text
                assert 'No cards to review right now.' not in waiting_text, waiting_text
                held_pend.pop(0).continue_()
                study.locator('[data-study-pending-banner]', has_text='not checked yet').wait_for()
                still_text = study.locator('[data-study-pending-banner]').inner_text()
                assert "2 answers not checked yet. They'll be checked next time." in still_text, still_text
                page.wait_for_timeout(200)
                assert len(pend_posts) == 1, f'Expected 1 pending/check POST, got {len(pend_posts)}'
            finally:
                while held_pend:
                    held_pend.pop(0).continue_()
                page.unroute(pend_pat)
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            # 2b. Today deck with pending_count=2 and grader back (1 right, 1 wrong):
            #     POSTs pending/check once and shows "2 earlier answers checked: 1 right, 1 to practise again".
            study_check.grade = lambda q, a, g, **kw: {
                'status': 'right' if 'activation' in str(g).lower() else 'wrong',
                'by': 'grader', 'note': 'Checked.',
                'missing': [], 'correct': a.get('correct', ''), 'why': a.get('why', ''),
            }
            pend_posts_ok = []
            page.route(pend_pat, lambda r: (pend_posts_ok.append(r.request.url), r.continue_()))
            try:
                page.evaluate("pwaStudyOpenToday('kid')")
                study.locator('[data-study-counter]').wait_for()
                study.locator('[data-study-pending-banner]', has_text='earlier answers checked').wait_for()
                checked_text = study.locator('[data-study-pending-banner]').inner_text()
                assert '2 earlier answers checked: 1 right, 1 to practise again' in checked_text, checked_text
                if review_shots:
                    page.screenshot(path=str(Path(review_shots, 'study-today-pending.png')))
                page.wait_for_timeout(250)
                assert len(pend_posts_ok) == 1, f'Expected 1 pending/check POST, got {len(pend_posts_ok)}'
            finally:
                page.unroute(pend_pat)
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            # 2c. Unit page and Test page with pending_count > 0:
            #     - failed pending/check shows nothing new and never blocks the page
            #     - test page refetches after a check that changed something so last_attempt updates
            ss.save_pending('kid', 'question', 'They lower activation energy.',
                            test_id=pend_test['id'], question_id='q_exp')
            attempt = study_aids.record_attempt('kid', pend_test['id'],
                                                [{'question_id': 'q_exp', 'status': 'pending'}])
            ss.attach_pending(attempt)

            page.route(pend_pat, lambda r: r.fulfill(status=500, json={'detail': 'Temporary outage'}))
            try:
                page.evaluate(f"pwaStudyOpenUnit('kid', '{u_pend['id']}')")
                study.locator('text=Enzymes & Energy').wait_for()
                page.wait_for_timeout(250)
                assert study.locator('[data-study-pending-banner]').count() == 0, (
                    f'Failed pending/check must show nothing new: {study.inner_text()!r}'
                )
            finally:
                page.unroute(pend_pat)
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            # Test page opens with 1 pending question -> checks once -> refetches -> last_attempt updates.
            test_pend_posts = []
            page.route(pend_pat, lambda r: (test_pend_posts.append(r.request.url), r.continue_()))
            try:
                page.evaluate(
                    f"pwaStudyOpenTest('kid', 'bio_enzyme_check', "
                    f"{{title: 'Enzymes Checkpoint', due_date: '{_d(2)}', class_key: 'bio_101'}})"
                )
                study.locator('[data-study-start-test]').wait_for()
                study.locator('[data-study-pending-banner]', has_text='earlier answer checked').wait_for()
                study.locator('text=Last practice: 1 of 1, today').wait_for()
                test_text = study.inner_text()
                assert '1 earlier answer checked: 1 right, 0 to practise again' in test_text, test_text
                assert 'not checked yet' not in test_text, test_text
                assert len(test_pend_posts) == 1, f'Expected 1 pending/check POST on test page, got {len(test_pend_posts)}'
            finally:
                page.unroute(pend_pat)
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            # 3a. none + message shows BOTH the amber message and the Make practice test button.
            ss.update_unit(SEED['unit1_id'], {'status_line': "Waiting for today's AI allowance"})
            try:
                page.evaluate(
                    f"pwaStudyOpenTest('kid', 'bio_unit1_quiz2', "
                    f"{{title: 'Biology Unit 1 Review Quiz', due_date: '{_d(5)}', class_key: 'bio_101'}})"
                )
                study.locator('[data-study-make-test]').wait_for()
                msg_el = study.locator('[data-study-build-msg]')
                assert msg_el.is_visible(), f'Expected amber message on none stage: {study.inner_text()!r}'
                assert "Waiting for today's AI allowance" in msg_el.inner_text(), msg_el.inner_text()
                assert study.locator('[data-study-make-test]').is_visible(), 'Make practice test button must stay visible'
                if review_shots:
                    page.screenshot(path=str(Path(review_shots, 'study-test-message.png')))
            finally:
                ss.update_unit(SEED['unit1_id'], {'status_line': ''})
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            # 3b. waiting shows "being made" text + Refresh button (no polling loop), and Refresh reloads.
            test_gets = []
            quiz2_pat = '**/api/study/tests/bio_unit1_quiz2?*'
            page.route(quiz2_pat, lambda r: (test_gets.append(r.request.url), r.continue_()))
            with study_aids._BUILD_LOCK:
                study_aids._BUILDING_TESTS.add('bio_unit1_quiz2')
            try:
                page.evaluate(
                    f"pwaStudyOpenTest('kid', 'bio_unit1_quiz2', "
                    f"{{title: 'Biology Unit 1 Review Quiz', due_date: '{_d(5)}', class_key: 'bio_101'}})"
                )
                study.locator('[data-study-test-waiting]').wait_for()
                wait_text = study.inner_text()
                assert 'being made' in wait_text, wait_text
                refresh_btn = study.locator('[data-study-test-refresh]')
                assert refresh_btn.is_visible() and 'Refresh' in refresh_btn.inner_text(), wait_text
                page.wait_for_timeout(400)
                assert len(test_gets) == 1, f'Waiting stage must not poll automatically: {test_gets}'

                with study_aids._BUILD_LOCK:
                    study_aids._BUILDING_TESTS.discard('bio_unit1_quiz2')
                refresh_btn.click()
                study.locator('[data-study-make-test]').wait_for()
                assert len(test_gets) == 2, f'Expected Refresh to reload once (2 GETs total), got {len(test_gets)}'
            finally:
                with study_aids._BUILD_LOCK:
                    study_aids._BUILDING_TESTS.discard('bio_unit1_quiz2')
                page.unroute(quiz2_pat)
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            _assert_guards(page, errors, dialogs)
    finally:
        study_check.grade = orig_grade


def check_round2_fixes(served):
    """Round 2 review fixes:
    1. Active practice run keeps its own test_id and question snapshot when recovery GET
       returns a different test_id after Start (across answers, finish, and retry).
    2. One pending/check POST per open of a unit frame across same-frame re-renders
       (while held and after settling), updating the current render; a new open may check again.
    """
    from models.schemas import KidTask

    u_r2 = ss.create_unit('kid', 'bio_101', 'Photosynthesis')
    m_r2a, _ = ss.upsert_canvas_material(
        u_r2['id'], 'kid', 'photo_1', type='Page', title='Light Reactions', position=1,
        text='Chloroplasts use sunlight to make chemical energy.',
        canvas_updated=None, readable=True, meta={'drip': True})
    m_r2b, _ = ss.upsert_canvas_material(
        u_r2['id'], 'kid', 'photo_2', type='Page', title='Calvin Cycle', position=2,
        text='Plants take in carbon dioxide to build sugars.',
        canvas_updated=None, readable=True, meta={'drip': True})
    ss.update_unit(u_r2['id'], {'hand_line': 1})
    c_r2_pend = ss.add_card(u_r2['id'], m_r2a['id'], 'Explain how chloroplasts capture light energy.', {
        'kind': 'explain', 'correct': 'Chlorophyll in chloroplasts absorbs sunlight.',
        'key_points': ['chlorophyll', 'sunlight'], 'why': 'Pigments capture light energy.'})

    photo_task = KidTask(
        id='bio_photo_test', member_id='kid', source='ics', title='Photosynthesis Test',
        due_date=_d(4), kind='test', course_key='bio_101', course_label='BIO.101').model_dump()
    storage.add_kid_task(photo_task)
    ss.set_test_units('bio_photo_test', [u_r2['id']], by_hand=True)
    orig_test = ss.save_test('bio_photo_test', [u_r2['id']], [
        {'id': 'q1', 'prompt': 'Which organelle carries out photosynthesis?',
         'answer': {'kind': 'choice', 'choices': ['Nucleus', 'Chloroplast', 'Ribosome'],
                    'correct_index': 1, 'correct': 'Chloroplast',
                    'why': 'Chloroplasts carry out photosynthesis.'},
         'material_id': m_r2a['id']},
        {'id': 'q2', 'prompt': 'Which gas do plants take in for photosynthesis?',
         'answer': {'kind': 'term', 'correct': 'Carbon dioxide', 'accept': ['co2'],
                    'why': 'Plants take in carbon dioxide.'},
         'material_id': m_r2b['id']},
    ], 'photo-v1')

    # Seed one finished attempt with 1 pending question so opening bio_photo_test triggers pending/check + recovery GET.
    ss.save_pending('kid', 'question', 'Chloroplast',
                    test_id=orig_test['id'], question_id='q1')
    att = study_aids.record_attempt('kid', orig_test['id'], [
        {'question_id': 'q1', 'status': 'pending'},
        {'question_id': 'q2', 'status': 'right'},
    ])
    ss.attach_pending(att)

    orig_grade = study_check.grade
    try:
        study_check.grade = lambda q, a, g, **kw: {
            'status': 'right', 'by': 'grader', 'note': 'Good.',
            'missing': [], 'correct': a.get('correct', ''), 'why': a.get('why', ''),
        }
        with _browser_ctx(served) as page:
            errors, dialogs = _open(served, page, 'kid')
            study = page.locator('#pwa-study-body')

            # --- Must 1: recovery GET held across Start returns a different test_id + questions.
            #     Answers, finish, and missed-question retry must all keep orig_test['id'].
            test_get_count = [0]
            held_recovery = []
            answer_urls = []
            finish_urls = []
            photo_get_pat = '**/api/study/tests/bio_photo_test?*'
            ans_pat = '**/api/study/tests/*/answer'
            fin_pat = '**/api/study/tests/*/finish'

            def _route_photo_get(route):
                test_get_count[0] += 1
                if test_get_count[0] == 1:
                    route.continue_()
                else:
                    held_recovery.append(route)

            page.route(photo_get_pat, _route_photo_get)
            page.route(ans_pat, lambda r: (answer_urls.append(r.request.url), r.continue_()))
            page.route(fin_pat, lambda r: (finish_urls.append(r.request.url), r.continue_()))
            try:
                page.evaluate(
                    f"pwaStudyOpenTest('kid', 'bio_photo_test', "
                    f"{{title: 'Photosynthesis Test', due_date: '{_d(4)}', class_key: 'bio_101'}})"
                )
                study.locator('[data-study-start-test]').wait_for()
                _wait_held(page, held_recovery, count=1)

                # Start the run while recovery GET is still in flight.
                study.locator('[data-study-start-test]').click()
                study.locator('text=Which organelle carries out photosynthesis?').wait_for()

                # Release the recovery GET with a brand-new test_id and colliding q1/q2 ids.
                held_recovery.pop(0).fulfill(json={
                    'status': 'ready',
                    'test_id': 'test_rebuilt_new_999',
                    'unit_ids': [u_r2['id']],
                    'questions': [
                        {'id': 'q1', 'prompt': 'REBUILT Q1: What pigment absorbs light?',
                         'answer_kind': 'choice', 'choices': ['Hemoglobin', 'Chlorophyll', 'Keratin']},
                        {'id': 'q2', 'prompt': 'REBUILT Q2: Where does the Calvin cycle occur?',
                         'answer_kind': 'term'},
                    ],
                    'last_attempt': '2 of 2, today',
                    'pending_count': 0,
                })
                page.wait_for_timeout(200)

                # Answer Q1 (right) and Q2 (wrong) on the original snapshot.
                study.locator('[data-study-choice]', has_text='Chloroplast').click()
                study.locator('text=Right').wait_for()
                study.locator('[data-study-next]').click()

                study.locator('text=Which gas do plants take in for photosynthesis?').wait_for()
                assert 'REBUILT Q2' not in study.inner_text(), study.inner_text()
                study.locator('[data-study-answer]').fill('oxygen')
                study.locator('[data-study-check]').click()
                study.locator('text=Not quite').wait_for()
                study.locator('[data-study-next]').click()

                study.locator('[data-study-attempt-line]').wait_for()
                assert len(answer_urls) == 2, f'Expected 2 answer POSTs, got {answer_urls}'
                for u in answer_urls:
                    assert f"/api/study/tests/{orig_test['id']}/answer" in u, (
                        f"Answer POST used wrong test_id (expected {orig_test['id']}): {u}"
                    )
                    assert 'test_rebuilt_new_999' not in u, f'Answer POST leaked new test_id: {u}'
                assert len(finish_urls) == 1, f'Expected 1 finish POST, got {finish_urls}'
                assert f"/api/study/tests/{orig_test['id']}/finish" in finish_urls[0], (
                    f"Finish POST used wrong test_id (expected {orig_test['id']}): {finish_urls[0]}"
                )
                assert 'test_rebuilt_new_999' not in finish_urls[0], finish_urls[0]

                # Retry the missed question: retry answer POST must also keep orig_test['id'].
                study.locator('[data-study-retry-missed]').click()
                study.locator('text=Which gas do plants take in for photosynthesis?').wait_for()
                study.locator('[data-study-answer]').fill('Carbon dioxide')
                study.locator('[data-study-check]').click()
                study.locator('text=Right').wait_for()
                assert len(answer_urls) == 3, f'Expected 3 answer POSTs after retry, got {answer_urls}'
                assert f"/api/study/tests/{orig_test['id']}/answer" in answer_urls[2], (
                    f"Retry answer POST used wrong test_id: {answer_urls[2]}"
                )
            finally:
                while held_recovery:
                    held_recovery.pop(0).abort()
                page.unroute(photo_get_pat)
                page.unroute(ans_pat)
                page.unroute(fin_pat)
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            # --- Must 2: one pending/check POST per open of a unit frame across same-frame re-renders.
            # Seed 1 pending card so unit GET returns pending_count=1.
            ss.save_pending('kid', 'card', 'Chlorophyll absorbs sunlight.', card_id=c_r2_pend['id'])
            held_pend = []
            pend_posts = []
            pend_pat = '**/api/study/pending/check'

            def _hold_pend(route):
                pend_posts.append(route.request.url)
                held_pend.append(route)

            page.route(pend_pat, _hold_pend)
            try:
                page.evaluate(f"pwaStudyOpenUnit('kid', '{u_r2['id']}')")
                study.locator('[data-study-materials]').wait_for()
                _wait_held(page, held_pend, count=1)
                assert 'Checking 1 earlier answer' in study.inner_text(), study.inner_text()

                # Tap "Use automatic line" while pending/check is held -> same-frame re-render.
                mats = study.locator('[data-study-materials]')
                if mats.get_attribute('open') is None:
                    mats.locator('summary').click()
                study.locator('[data-study-auto-line]').click()
                study.locator('[data-study-materials]').wait_for()
                # Wait for the re-render where hand_line is cleared (auto-line button gone).
                page.wait_for_function(
                    "!document.querySelector('#pwa-study-body [data-study-auto-line]')"
                    " && !!document.querySelector('#pwa-study-body [data-study-materials]')"
                )
                page.wait_for_timeout(150)
                assert len(pend_posts) == 1, (
                    f'Same-frame re-render while held must not POST pending/check again: {len(pend_posts)}'
                )
                assert 'Checking 1 earlier answer' in study.inner_text(), (
                    f'Re-render while held must keep waiting banner: {study.inner_text()!r}'
                )

                # Release the single held check with {checked: [], still_pending: 1}.
                held_pend.pop(0).fulfill(json={'checked': [], 'still_pending': 1})
                study.locator('[data-study-pending-banner]', has_text='not checked yet').wait_for()
                banner_now = study.locator('[data-study-pending-banner]').inner_text()
                assert "1 answer not checked yet. They'll be checked next time." in banner_now, banner_now
                assert len(pend_posts) == 1, f'Expected 1 pending/check POST after settle, got {len(pend_posts)}'

                # Repeat same-frame line taps AFTER it settles: set hand line, then tap Use automatic line again.
                mats = study.locator('[data-study-materials]')
                if mats.get_attribute('open') is None:
                    mats.locator('summary').click()
                mats.locator('[data-study-line-btn]').first.click()
                page.wait_for_function(
                    "!!document.querySelector('#pwa-study-body [data-study-auto-line]')"
                )
                mats = study.locator('[data-study-materials]')
                if mats.get_attribute('open') is None:
                    mats.locator('summary').click()
                study.locator('[data-study-auto-line]').click()
                page.wait_for_function(
                    "!document.querySelector('#pwa-study-body [data-study-auto-line]')"
                    " && !!document.querySelector('#pwa-study-body [data-study-materials]')"
                )
                page.wait_for_timeout(200)
                assert len(pend_posts) == 1, (
                    f'Re-render after settle must still have only 1 pending/check POST, got {len(pend_posts)}'
                )
                banner_after = study.locator('[data-study-pending-banner]').inner_text()
                assert "1 answer not checked yet. They'll be checked next time." in banner_after, banner_after

                # Closing and opening the unit again creates a new frame, which may check again.
                page.locator('#pwa-study-overlay [aria-label="Close"]').click()
                page.wait_for_function("!document.getElementById('pwa-study-overlay')")
                page.evaluate(f"pwaStudyOpenUnit('kid', '{u_r2['id']}')")
                study.locator('[data-study-materials]').wait_for()
                _wait_held(page, held_pend, count=1)
                assert len(pend_posts) == 2, f'New unit open should check again (expected 2 POSTs), got {len(pend_posts)}'
                held_pend.pop(0).fulfill(json={'checked': [], 'still_pending': 1})
                study.locator('[data-study-pending-banner]', has_text='not checked yet').wait_for()
            finally:
                while held_pend:
                    held_pend.pop(0).abort()
                page.unroute(pend_pat)
            page.locator('#pwa-study-overlay [aria-label="Close"]').click()
            page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            _assert_guards(page, errors, dialogs)
    finally:
        study_check.grade = orig_grade


def check_full_coverage_and_draws(served):
    """Full coverage UI and practice test draw flow:
    - Unit page shows coverage line and Covers lines; tapping Covers expands topics, counts,
      coming up badge, and a named gap, and folds back on second tap.
    - Coverage line shows both 'being built' and 'not covered' when both apply.
    - Practice test: New practice test POSTs /draw (not /build); small_pool message appears when pool < 10;
      finishing a draw and tapping Take another draws a different 15-question set from a pool > 15.
    """
    from models.schemas import KidTask

    u_cov = ss.create_unit('kid', 'bio_101', 'Ecology')
    mc1, _ = ss.upsert_canvas_material(
        u_cov['id'], 'kid', 'eco_1', type='Page', title='Food Webs and Carbon', position=1,
        text='Producers capture energy. Decomposers recycle carbon.',
        canvas_updated=None, readable=True, meta={'drip': True})
    mc2, _ = ss.upsert_canvas_material(
        u_cov['id'], 'kid', 'eco_2', type='Page', title='Water Movement', position=2,
        text='Evaporation, condensation, precipitation, and transpiration cycle water.',
        canvas_updated=None, readable=True, meta={'drip': True})
    mc3, _ = ss.upsert_canvas_material(
        u_cov['id'], 'kid', 'eco_3', type='Page', title='Major Biomes', position=3,
        text='Desert biomes receive very little yearly rainfall.',
        canvas_updated=None, readable=True, meta={'drip': True})
    ss.update_unit(u_cov['id'], {'hand_line': 2})

    gap_text = 'Transpiration releases water vapour from plant leaves.'
    point_defs = [
        (mc1, 'Food Webs', 'Producers convert sunlight into food energy.', True, 0),
        (mc1, 'Food Webs', 'Consumers obtain energy by eating other organisms.', True, 0),
        (mc1, 'Carbon Cycle', 'Plants take in carbon dioxide during photosynthesis.', True, 0),
        (mc1, 'Carbon Cycle', 'Respiration releases carbon dioxide back to the air.', True, 0),
        (mc1, 'Carbon Cycle', 'Decomposers return carbon from dead matter to soil.', True, 0),
        (mc2, 'Water Cycle', 'Evaporation turns liquid water into water vapour.', True, 0),
        (mc2, 'Water Cycle', 'Condensation forms clouds from cooling water vapour.', True, 0),
        (mc2, 'Water Cycle', 'Precipitation falls as rain, snow, sleet, or hail.', True, 0),
        (mc2, 'Water Cycle', gap_text, False, 2),
        (mc3, 'Biomes', 'Deserts receive less than 25 cm of rain each year.', True, 0),
    ]
    by_topic = {}
    q_seq = 0
    for mat, topic, text, has_bullet, tries in point_defs:
        pt = ss.add_point(u_cov['id'], mat['id'], topic, text)
        if tries:
            ss.update_point(pt['id'], {'tries': tries})
        if has_bullet:
            by_topic.setdefault(topic, []).append((mat['id'], pt['id'], text))
        ans = {
            'kind': 'choice', 'choices': [f'Fact {q_seq + 1}', 'Unrelated A', 'Unrelated B'],
            'correct_index': 0, 'correct': f'Fact {q_seq + 1}', 'why': text,
        }
        ss.add_card(u_cov['id'], mat['id'], f'Card for {text}', ans, point_id=pt['id'])
        per_point = 2 if mat['id'] != mc3['id'] else 1
        for k in range(per_point):
            q_seq += 1
            q_ans = {
                'kind': 'choice', 'choices': [f'Right {q_seq}', f'Wrong A {q_seq}', f'Wrong B {q_seq}'],
                'correct_index': 0, 'correct': f'Right {q_seq}', 'why': text,
            }
            ss.add_question(
                u_cov['id'], pt['id'], mat['id'], 'why' if k else 'recall',
                f'Pool Q{q_seq} ({topic}): {text}', q_ans,
            )
    for topic, entries in by_topic.items():
        ss.add_section(
            u_cov['id'], topic,
            [t for _, _, t in entries],
            list(dict.fromkeys(mid for mid, _, _ in entries)),
            topic=topic, bullet_points=[[pid] for _, pid, _ in entries],
        )

    eco_task = KidTask(
        id='eco_unit_test', member_id='kid', source='ics', title='Ecology Unit Test',
        due_date=_d(3), kind='test', course_key='bio_101', course_label='BIO.101').model_dump()
    storage.add_kid_task(eco_task)
    ss.set_test_units('eco_unit_test', [u_cov['id']], by_hand=True)

    # Small-pool unit with both 'being built' and 'not covered' points.
    u_small = ss.create_unit('kid', 'bio_101', 'Weather Tools')
    ms1, _ = ss.upsert_canvas_material(
        u_small['id'], 'kid', 'wt_1', type='Page', title='Gauges', position=1,
        text='Thermometers measure temperature. Barometers measure pressure. Anemometers measure wind.',
        canvas_updated=None, readable=True, meta={})
    sp1 = ss.add_point(u_small['id'], ms1['id'], 'Instruments', 'Thermometers measure air temperature.')
    sp2 = ss.add_point(u_small['id'], ms1['id'], 'Instruments', 'Barometers measure air pressure.')
    sp3 = ss.add_point(u_small['id'], ms1['id'], 'Instruments', 'Anemometers measure wind speed.')
    ss.update_point(sp3['id'], {'tries': 2})
    ss.add_section(u_small['id'], 'Instruments', [sp1['text']], [ms1['id']],
                   topic='Instruments', bullet_points=[[sp1['id']]])
    for i, sp in enumerate((sp1, sp2, sp3), 1):
        ans = {'kind': 'choice', 'choices': [f'Tool {i}', 'Other'], 'correct_index': 0, 'correct': f'Tool {i}', 'why': sp['text']}
        if sp['id'] == sp1['id']:
            ss.add_card(u_small['id'], ms1['id'], f'Card {i}?', ans, point_id=sp['id'])
        ss.add_question(u_small['id'], sp['id'], ms1['id'], 'recall', f'Small Q{i}?', ans)
    small_task = KidTask(
        id='eco_small_quiz', member_id='kid', source='ics', title='Weather Tools Quiz',
        due_date=_d(4), kind='test', course_key='bio_101', course_label='BIO.101').model_dump()
    storage.add_kid_task(small_task)
    ss.set_test_units('eco_small_quiz', [u_small['id']], by_hand=True)

    with _browser_ctx(served) as page:
        errors, dialogs = _open(served, page, 'kid')
        study = page.locator('#pwa-study-body')

        # 1. Unit page shows coverage line and Covers lines; tapping expands & folds.
        page.evaluate(f"pwaStudyOpenUnit('kid', '{u_cov['id']}')")
        study.locator('[data-study-coverage]').wait_for()
        cov_text = study.locator('[data-study-coverage]').inner_text()
        assert cov_text.strip() == '10 points · 1 not covered', f'Unexpected coverage line: {cov_text!r}'

        sheet_covers = study.locator('[data-study-covers="sheet"]')
        sheet_btn = sheet_covers.locator('[data-study-covers-toggle]')
        sheet_list = sheet_covers.locator('[data-study-covers-list]')
        assert sheet_btn.evaluate('el => el.tagName') == 'BUTTON', 'Covers toggle must be a real button'
        assert sheet_btn.get_attribute('aria-expanded') == 'false'
        assert not sheet_list.is_visible(), 'Covers list must start folded'
        summary_text = sheet_btn.inner_text()
        assert 'Covers: Food Webs, Carbon Cycle, Water Cycle, +1 more · 1 gap' in summary_text, summary_text

        cards_covers = study.locator('[data-study-covers="cards"]')
        cards_summary = cards_covers.locator('[data-study-covers-toggle]').inner_text()
        assert 'Covers: Food Webs, Carbon Cycle, Water Cycle, +1 more' in cards_summary, cards_summary
        assert 'gap' not in cards_summary, cards_summary

        # Tap to expand Study sheet Covers.
        sheet_btn.click()
        assert sheet_btn.get_attribute('aria-expanded') == 'true'
        sheet_list.wait_for(state='visible')
        expanded_text = sheet_list.inner_text()
        assert 'Food Webs' in expanded_text and '2 points' in expanded_text, expanded_text
        assert 'Carbon Cycle' in expanded_text and '3 points' in expanded_text, expanded_text
        assert 'Water Cycle' in expanded_text and '4 points' in expanded_text, expanded_text
        assert gap_text in expanded_text, expanded_text
        assert 'Biomes' in expanded_text and 'coming up' in expanded_text and '1 point' in expanded_text, expanded_text

        # Tap again to fold.
        sheet_btn.click()
        assert sheet_btn.get_attribute('aria-expanded') == 'false'
        assert not sheet_list.is_visible(), 'Second tap must fold Covers list'
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")

        # 1b. Unit with both building and not_covered points shows both parts.
        page.evaluate(f"pwaStudyOpenUnit('kid', '{u_small['id']}')")
        study.locator('[data-study-coverage]').wait_for()
        small_cov = study.locator('[data-study-coverage]').inner_text().strip()
        assert small_cov == '3 points · 1 being built · 1 not covered', small_cov
        for kind in ('sheet', 'cards'):
            covers = study.locator(f'[data-study-covers="{kind}"]')
            covers.locator('[data-study-covers-toggle]').click()
            missing = covers.locator('[data-study-covers-missing]').inner_text()
            assert f"Being built: {sp2['text']}" in missing, missing
            assert f"Not covered: {sp3['text']}" in missing, missing
            assert f"Not covered: {sp2['text']}" not in missing, missing
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")

        # 2. Small-pool practice test: New practice test draws and shows small_pool notice.
        page.evaluate(
            f"pwaStudyOpenTest('kid', 'eco_small_quiz', "
            f"{{title: 'Weather Tools Quiz', due_date: '{_d(4)}', class_key: 'bio_101'}})"
        )
        study.locator('[data-study-make-test]').wait_for()
        assert 'New practice test' in study.locator('[data-study-make-test]').inner_text()
        study.locator('[data-study-make-test]').click()
        study.locator('[data-study-small-pool]').wait_for()
        sp_text = study.locator('[data-study-small-pool]').inner_text()
        assert 'Only 3 questions so far; more come as the unit is taught.' in sp_text, sp_text
        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")

        # 3. Practice test with pool > 15: New practice test POSTs /draw, finish, Take another gives different set.
        post_urls = []
        def _watch_req(req):
            if '/api/study/tests/eco_unit_test/' in req.url and req.method == 'POST':
                post_urls.append(req.url)
        page.on('request', _watch_req)
        try:
            page.evaluate(
                f"pwaStudyOpenTest('kid', 'eco_unit_test', "
                f"{{title: 'Ecology Unit Test', due_date: '{_d(3)}', class_key: 'bio_101'}})"
            )
            study.locator('[data-study-make-test]').wait_for()
            assert 'New practice test' in study.locator('[data-study-make-test]').inner_text()
            with page.expect_response(
                lambda r: r.url.endswith('/api/study/tests/eco_unit_test/draw') and r.request.method == 'POST'
            ) as draw1_info:
                study.locator('[data-study-make-test]').click()
            draw1 = draw1_info.value.json()
            study.locator('[data-study-start-test]').wait_for()
            assert len(post_urls) == 1 and post_urls[0].endswith('/draw'), post_urls
            assert all('/build' not in u for u in post_urls), post_urls
            assert study.locator('[data-study-small-pool]').count() == 0, 'Pool of 18 must not show small_pool note'

            test_covers = study.locator('[data-study-covers="test"]')
            test_covers.wait_for()
            assert 'Covers:' in test_covers.inner_text(), test_covers.inner_text()

            # Complete all 15 questions of Draw 1.
            study.locator('[data-study-start-test]').click()
            study.locator('[data-study-covers="test"]').wait_for()
            for i in range(15):
                study.locator('[data-study-counter]', has_text=f'{i + 1} of 15').wait_for()
                study.locator('[data-study-choice="0"]').click()
                study.locator('[data-study-next]').wait_for()
                study.locator('[data-study-next]').click()

            study.locator('[data-study-attempt-line]').wait_for()
            take_another = study.locator('[data-study-take-another]')
            take_another.wait_for()
            assert 'Take another' in take_another.inner_text()
            with page.expect_response(
                lambda r: r.url.endswith('/api/study/tests/eco_unit_test/draw') and r.request.method == 'POST'
            ) as draw2_info:
                take_another.click()
            draw2 = draw2_info.value.json()
            study.locator('[data-study-start-test]').wait_for()

            assert len(post_urls) == 2 and post_urls[1].endswith('/draw'), post_urls
            assert draw1['test_id'] != draw2['test_id'], 'Take another must create a new draw'
            set1 = {q['prompt'] for q in draw1['questions']}
            set2 = {q['prompt'] for q in draw2['questions']}
            assert len(set1) == 15 and len(set2) == 15, (len(set1), len(set2))
            assert set1 != set2, 'Take another with pool > 15 must give a different question set'
        finally:
            page.remove_listener('request', _watch_req)

        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")
        _assert_guards(page, errors, dialogs)


def check_draw_race_guard(served):
    """Delayed /draw must disable conflicting run actions and never replace an active run.
    - On intro: tapping New practice test disables Start and New practice test while /draw is out;
      releasing /draw shows the new intro with controls re-enabled.
    - Forced active run while /draw is out: late /draw response never replaces the in-progress run
      or clears runStarted/runTestId/results.
    - On done: tapping Take another disables Try the missed ones and Take another while /draw is out;
      releasing /draw shows the new intro, and a forced retry run is never replaced by a late response.
    """
    from models.schemas import KidTask

    u_race = ss.create_unit('kid', 'bio_101', 'Cell Transport')
    m_race, _ = ss.upsert_canvas_material(
        u_race['id'], 'kid', 'tr_1', type='Page', title='Transport Notes', position=1,
        text='Diffusion moves solutes down a gradient. Active transport requires ATP energy.',
        canvas_updated=None, readable=True, meta={})
    pts = [
        ss.add_point(u_race['id'], m_race['id'], 'Diffusion', 'Diffusion moves solutes from high to low concentration.'),
        ss.add_point(u_race['id'], m_race['id'], 'Active Transport', 'Active transport uses ATP energy to move molecules.'),
    ]
    ss.add_section(
        u_race['id'], 'Transport',
        [p['text'] for p in pts], [m_race['id']],
        topic='Transport', bullet_points=[[p['id']] for p in pts],
    )
    for idx, pt in enumerate(pts, 1):
        ans = {
            'kind': 'choice',
            'choices': [f'Correct {idx}', f'Distractor A {idx}', f'Distractor B {idx}'],
            'correct_index': 0, 'correct': f'Correct {idx}', 'why': pt['text'],
        }
        ss.add_card(u_race['id'], m_race['id'], f'Transport Card {idx}?', ans, point_id=pt['id'])
        ss.add_question(u_race['id'], pt['id'], m_race['id'], 'recall', f'Transport Q{idx}: {pt["text"]}', ans)

    race_task = KidTask(
        id='bio_transport_test', member_id='kid', source='ics', title='Cell Transport Test',
        due_date=_d(3), kind='test', course_key='bio_101', course_label='BIO.101').model_dump()
    storage.add_kid_task(race_task)
    ss.set_test_units('bio_transport_test', [u_race['id']], by_hand=True)

    draw_pat = '**/api/study/tests/bio_transport_test/draw'

    with _browser_ctx(served) as page:
        errors, dialogs = _open(served, page, 'kid')
        study = page.locator('#pwa-study-body')

        # Open and create initial draw so we start on intro with an existing test.
        page.evaluate(
            f"pwaStudyOpenTest('kid', 'bio_transport_test', "
            f"{{title: 'Cell Transport Test', due_date: '{_d(3)}', class_key: 'bio_101'}})"
        )
        study.locator('[data-study-make-test]').wait_for()
        study.locator('[data-study-make-test]').click()
        study.locator('[data-study-start-test]').wait_for()
        first_test_id = page.evaluate('pwaStudyTopFrame().testId')
        assert first_test_id, 'Initial draw must populate testId'

        # 1. Delay /draw from intro: Start and New practice test must be disabled while out;
        #    releasing /draw shows the new intro with controls enabled.
        held_draw = []
        page.route(draw_pat, lambda r: held_draw.append(r))
        try:
            study.locator('[data-study-new-test]').click()
            _wait_held(page, held_draw, count=1)
            assert study.locator('[data-study-start-test]').is_disabled(), (
                'Start must be disabled while a /draw request is in flight'
            )
            assert study.locator('[data-study-new-test]').is_disabled(), (
                'New practice test must be disabled while a /draw request is in flight'
            )
            assert 'Making your practice test' in study.locator('[data-study-new-test]').inner_text()
            # Even a forced click on Start must not enter a run while /draw is in flight.
            study.locator('[data-study-start-test]').click(force=True)
            assert page.evaluate("pwaStudyTopFrame().stage") == 'intro', (
                'Forced click on disabled Start must not enter run while draw is in flight'
            )
            held_draw.pop(0).continue_()
            page.wait_for_function(
                f"(() => {{ const f = pwaStudyTopFrame(); return !!f && f.stage === 'intro' "
                f"&& !f.drawing && f.testId && f.testId !== {json.dumps(first_test_id)}; }})()"
            )
            assert not study.locator('[data-study-start-test]').is_disabled(), 'Start must re-enable after draw completes'
            assert not study.locator('[data-study-new-test]').is_disabled(), 'New practice test must re-enable after draw completes'
            assert 'New practice test' in study.locator('[data-study-new-test]').inner_text()
        finally:
            while held_draw:
                held_draw.pop(0).continue_()
            page.unroute(draw_pat)

        second_test_id = page.evaluate('pwaStudyTopFrame().testId')
        assert second_test_id and second_test_id != first_test_id

        # 2. Active run already in progress (forced via page state while /draw is held)
        #    must NEVER be replaced when the late /draw response arrives.
        held_draw = []
        page.route(draw_pat, lambda r: held_draw.append(r))
        try:
            study.locator('[data-study-new-test]').click()
            _wait_held(page, held_draw, count=1)
            assert study.locator('[data-study-start-test]').is_disabled()

            # Force the frame directly into an active run (bypassing the disabled button).
            page.evaluate("""(() => {
                const st = pwaStudyTopFrame();
                st.runStarted = true;
                st.runTestId = st.testId;
                st.runQuestions = st.questions.slice();
                st.runCovers = st.covers || null;
                st.isRetry = false;
                st.index = 0;
                st.results = [];
                st.missedItems = [];
                st.reveal = null;
                st.busy = false;
                st.checking = false;
                st.draft = '';
                st.stage = 'run';
                studyRenderTest('kid', st);
            })()""")
            study.locator('[data-study-counter]', has_text='1 of 2').wait_for()

            # Answer Q1 wrong so answers & missedItems exist in the active run.
            study.locator('[data-study-choice="1"]').click()
            study.locator('text=Not quite').wait_for()

            # Now release the late /draw response; active run and its answer must stay intact.
            with page.expect_response(lambda r: r.url.endswith('/api/study/tests/bio_transport_test/draw')):
                held_draw.pop(0).continue_()
            page.wait_for_timeout(250)

            snap = page.evaluate("""(() => {
                const st = pwaStudyTopFrame();
                return {
                    stage: st.stage,
                    runStarted: st.runStarted,
                    runTestId: st.runTestId,
                    resultsLen: (st.results || []).length,
                    missedLen: (st.missedItems || []).length,
                    drawing: !!st.drawing,
                };
            })()""")
            assert snap['stage'] == 'run', f'Late draw replaced active run: {snap!r}'
            assert snap['runStarted'] is True, f'Late draw cleared runStarted: {snap!r}'
            assert snap['runTestId'] == second_test_id, f'Late draw changed runTestId: {snap!r}'
            assert snap['resultsLen'] == 1 and snap['missedLen'] == 1, f'Late draw lost answers: {snap!r}'
            assert snap['drawing'] is False, f'Late draw left drawing flag stuck true: {snap!r}'
            assert study.locator('[data-study-start-test]').count() == 0, 'Late draw rendered intro over active run'
            assert study.locator('[data-study-next]').is_visible(), 'Active run Next button disappeared after late draw'
        finally:
            while held_draw:
                held_draw.pop(0).continue_()
            page.unroute(draw_pat)

        # Finish Q2 (right) to reach 'done' with 1 missed question (both Try the missed ones and Take another visible).
        study.locator('[data-study-next]').click()
        study.locator('[data-study-counter]', has_text='2 of 2').wait_for()
        study.locator('[data-study-choice="0"]').click()
        study.locator('text=Right').wait_for()
        study.locator('[data-study-next]').click()
        study.locator('[data-study-attempt-line]').wait_for()
        study.locator('[data-study-retry-missed]').wait_for()
        study.locator('[data-study-take-another]').wait_for()

        # 3. On done: Take another with delayed /draw disables Try the missed ones and Take another,
        #    and a forced retry run is never replaced by the late response.
        held_draw = []
        page.route(draw_pat, lambda r: held_draw.append(r))
        try:
            study.locator('[data-study-take-another]').click()
            _wait_held(page, held_draw, count=1)
            assert study.locator('[data-study-take-another]').is_disabled(), (
                'Take another must be disabled while /draw is in flight'
            )
            assert study.locator('[data-study-retry-missed]').is_disabled(), (
                'Try the missed ones must be disabled while Take another /draw is in flight'
            )
            study.locator('[data-study-retry-missed]').click(force=True)
            assert page.evaluate("pwaStudyTopFrame().stage") == 'done', (
                'Forced click on disabled Try the missed ones must not start retry run while draw is in flight'
            )

            # Force retry run in progress through page state and release late /draw response.
            page.evaluate("""(() => {
                const st = pwaStudyTopFrame();
                st.runQuestions = (st.missedItems || []).map(m => m.question);
                st.isRetry = true;
                st.index = 0;
                st.results = [];
                st.reveal = null;
                st.busy = false;
                st.checking = false;
                st.draft = '';
                st.stage = 'run';
                studyRenderTest('kid', st);
            })()""")
            study.locator('[data-study-counter]', has_text='1 of 1').wait_for()

            with page.expect_response(lambda r: r.url.endswith('/api/study/tests/bio_transport_test/draw')):
                held_draw.pop(0).continue_()
            page.wait_for_timeout(250)

            retry_snap = page.evaluate("""(() => {
                const st = pwaStudyTopFrame();
                return {stage: st.stage, isRetry: !!st.isRetry, runTestId: st.runTestId, drawing: !!st.drawing};
            })()""")
            assert retry_snap['stage'] == 'run' and retry_snap['isRetry'] is True, (
                f'Late Take another draw replaced active retry run: {retry_snap!r}'
            )
            assert retry_snap['runTestId'] == second_test_id, retry_snap
            assert retry_snap['drawing'] is False, retry_snap
        finally:
            while held_draw:
                held_draw.pop(0).continue_()
            page.unroute(draw_pat)

        # Finish the 1-question retry to reach retry_done, then verify Take another with delayed /draw settles cleanly to intro.
        study.locator('[data-study-choice="0"]').click()
        study.locator('text=Right').wait_for()
        study.locator('[data-study-next]').click()
        study.locator('[data-study-take-another]').wait_for()
        assert page.evaluate("pwaStudyTopFrame().stage") == 'retry_done'

        held_draw = []
        page.route(draw_pat, lambda r: held_draw.append(r))
        try:
            study.locator('[data-study-take-another]').click()
            _wait_held(page, held_draw, count=1)
            assert study.locator('[data-study-take-another]').is_disabled()
            held_draw.pop(0).continue_()
            study.locator('[data-study-start-test]').wait_for()
            assert not study.locator('[data-study-start-test]').is_disabled()
            assert page.evaluate("pwaStudyTopFrame().stage") == 'intro'
        finally:
            while held_draw:
                held_draw.pop(0).continue_()
            page.unroute(draw_pat)

        page.locator('#pwa-study-overlay [aria-label="Close"]').click()
        page.wait_for_function("!document.getElementById('pwa-study-overlay')")
        _assert_guards(page, errors, dialogs)


def check_draw_deferred_recovery(served):
    """Recovery GET landing while /draw is out must apply if /draw fails or returns waiting."""
    from models.schemas import KidTask

    u_def = ss.create_unit('kid', 'bio_101', 'Cellular Respiration')
    m_def, _ = ss.upsert_canvas_material(
        u_def['id'], 'kid', 'resp_1', type='Page', title='ATP Notes', position=1,
        text='Cellular respiration breaks down glucose to release ATP energy.',
        canvas_updated=None, readable=True, meta={})
    def_task = KidTask(
        id='bio_resp_deferred', member_id='kid', source='ics', title='Respiration Quiz',
        due_date=_d(3), kind='test', course_key='bio_101', course_label='BIO.101').model_dump()
    storage.add_kid_task(def_task)
    ss.set_test_units('bio_resp_deferred', [u_def['id']], by_hand=True)
    def_test = ss.save_test('bio_resp_deferred', [u_def['id']], [
        {'id': 'q_resp', 'prompt': 'Explain how cells release energy from glucose.',
         'answer': {'kind': 'explain', 'correct': 'Cellular respiration breaks down glucose to make ATP.',
                    'key_points': ['glucose', 'ATP'], 'why': 'Cells use ATP for energy.'},
         'material_id': m_def['id']},
    ], 'resp-hash')

    get_pat = '**/api/study/tests/bio_resp_deferred?*'
    draw_pat = '**/api/study/tests/bio_resp_deferred/draw'
    pend_pat = '**/api/study/pending/check'

    orig_grade = study_check.grade
    try:
        study_check.grade = lambda q, a, g, **kw: {
            'status': 'right', 'by': 'grader', 'note': 'Good.',
            'missing': [], 'correct': a.get('correct', ''), 'why': a.get('why', ''),
        }
        with _browser_ctx(served) as page:
            errors, dialogs = _open(served, page, 'kid')
            study = page.locator('#pwa-study-body')

            for mode in ('error', 'waiting'):
                ss.save_pending('kid', 'question', 'Cellular respiration breaks down glucose to make ATP.',
                                test_id=def_test['id'], question_id='q_resp')
                att = study_aids.record_attempt('kid', def_test['id'], [{'question_id': 'q_resp', 'status': 'pending'}])
                ss.attach_pending(att)

                get_count = [0]
                held_recovery = []
                held_draw = []
                pend_posts = []

                def _route_get(route):
                    get_count[0] += 1
                    if get_count[0] == 1:
                        route.continue_()
                    else:
                        held_recovery.append(route)

                page.route(get_pat, _route_get)
                page.route(draw_pat, lambda r: held_draw.append(r))
                page.route(pend_pat, lambda r: (pend_posts.append(r.request.url), r.continue_()))
                try:
                    page.evaluate(
                        f"pwaStudyOpenTest('kid', 'bio_resp_deferred', "
                        f"{{title: 'Respiration Quiz', due_date: '{_d(3)}', class_key: 'bio_101'}})"
                    )
                    study.locator('[data-study-new-test]').wait_for()
                    _wait_held(page, held_recovery, count=1)

                    assert page.evaluate('pwaStudyTopFrame().pendingCount') == 1, f'[{mode}] Expected initial pendingCount 1'
                    init_last = page.evaluate('pwaStudyTopFrame().lastAttempt') or ''
                    assert 'not checked yet' in init_last, f'[{mode}] Expected unchecked initial lastAttempt, got {init_last!r}'

                    study.locator('[data-study-new-test]').click()
                    _wait_held(page, held_draw, count=1)
                    assert study.locator('[data-study-new-test]').is_disabled(), f'[{mode}] New practice test must disable while drawing'
                    assert study.locator('[data-study-start-test]').is_disabled(), f'[{mode}] Start must disable while drawing'

                    with page.expect_response(
                        lambda r: '/api/study/tests/bio_resp_deferred?' in r.url and r.request.method == 'GET'
                    ) as rec_info:
                        held_recovery.pop(0).continue_()
                    rec_json = rec_info.value.json()
                    assert rec_json.get('pending_count') == 0 and rec_json.get('last_attempt') == '1 of 1, today', rec_json
                    page.wait_for_timeout(150)

                    # Recovery must stay deferred while /draw is still in flight.
                    assert study.locator('[data-study-new-test]').is_disabled(), f'[{mode}] Deferred recovery must not apply while drawing'
                    assert page.evaluate('pwaStudyTopFrame().drawing') is True
                    assert page.evaluate('pwaStudyTopFrame().pendingCount') == 1

                    if mode == 'error':
                        held_draw.pop(0).fulfill(status=500, json={'detail': 'Draw service unavailable'})
                    else:
                        held_draw.pop(0).fulfill(status=200, json={'status': 'waiting'})

                    page.wait_for_function("(() => { const f = pwaStudyTopFrame(); return !!f && !f.drawing; })()")
                    intro_text = study.inner_text()
                    assert 'Last practice: 1 of 1, today' in intro_text, (
                        f'[{mode}] Expected recovered Last practice line in {intro_text!r}'
                    )
                    assert 'not checked yet' not in intro_text, (
                        f'[{mode}] Stale unchecked text remained in {intro_text!r}'
                    )
                    snap = page.evaluate("""(() => {
                        const f = pwaStudyTopFrame();
                        return {
                            stage: f.stage,
                            lastAttempt: f.lastAttempt,
                            pendingCount: f.pendingCount,
                            drawing: !!f.drawing,
                            deferredRecovery: f.deferredRecovery || null,
                        };
                    })()""")
                    assert snap['stage'] == 'intro', f'[{mode}] {snap!r}'
                    assert snap['lastAttempt'] == '1 of 1, today', f'[{mode}] {snap!r}'
                    assert snap['pendingCount'] == 0, f'[{mode}] {snap!r}'
                    assert snap['drawing'] is False, f'[{mode}] {snap!r}'
                    assert snap['deferredRecovery'] is None, f'[{mode}] {snap!r}'
                    assert not study.locator('[data-study-new-test]').is_disabled(), (
                        f'[{mode}] New practice test must re-enable after draw settles'
                    )
                    assert not study.locator('[data-study-start-test]').is_disabled(), (
                        f'[{mode}] Start must re-enable after draw settles'
                    )
                    assert 'New practice test' in study.locator('[data-study-new-test]').inner_text()
                    if mode == 'waiting':
                        assert "Waiting for today's AI allowance." in study.locator('[data-study-build-msg]').inner_text()
                    page.wait_for_timeout(150)
                    assert len(pend_posts) == 1, f'[{mode}] Expected 1 pending/check POST, got {len(pend_posts)}'
                finally:
                    while held_recovery:
                        held_recovery.pop(0).abort()
                    while held_draw:
                        held_draw.pop(0).abort()
                    page.unroute(get_pat)
                    page.unroute(draw_pat)
                    page.unroute(pend_pat)
                page.locator('#pwa-study-overlay [aria-label="Close"]').click()
                page.wait_for_function("!document.getElementById('pwa-study-overlay')")

            _assert_guards(page, errors, dialogs)
    finally:
        study_check.grade = orig_grade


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
    review_shots = None
    if '--review-shots' in sys.argv:
        idx = sys.argv.index('--review-shots')
        if idx + 1 < len(sys.argv):
            review_shots = sys.argv[idx + 1]
            Path(review_shots).mkdir(parents=True, exist_ok=True)
    elif output:
        review_shots = output
    check_kid_flow(served, output)
    print('PASS  kid: My Day, Units, unit page + line, flashcards + skip, practice test, add worksheet')
    check_parent_flow(served, output)
    print('PASS  parent: child unit page progress parity + adult skin + no dialogs/root /api/')
    check_review_fixes(served)
    print('PASS  review fixes: stale responses, skip/next lock, class-scoped picker, 403 detail + retry')
    check_final_review_fixes(served, review_shots=review_shots)
    print('PASS  final review: today wrapper, linked second test, pending check, honest waiting + refresh')
    check_round2_fixes(served)
    print('PASS  round 2 fixes: active test snapshot preserved across Start, one pending/check per unit open')
    check_full_coverage_and_draws(served)
    print('PASS  full coverage & draws: coverage line, Covers expand/fold, small_pool, /draw + Take another')
    check_draw_race_guard(served)
    print('PASS  draw race guard: delayed /draw disables conflicting controls and never replaces an active run')
    check_draw_deferred_recovery(served)
    print('PASS  draw deferred recovery: pending-check refresh applies when /draw fails or waits')


if __name__ == '__main__':
    run()
