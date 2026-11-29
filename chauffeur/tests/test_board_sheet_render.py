"""Presentation boards UI rendering and interactions (Task 6).

Tests the board card (`renderBoardCard` and `renderMissionDoneCard` in
templates/app.html), the pure sheet renderers and deep-link parser in
static/board_sheet.js (via tests/pwa_pure.py), and the live DOM sheet lifecycle
(fetch, navigation, Escape, 404 state) in jsdom — all against the Task 1
contract fixture tests/fixtures/board_view_v1.json.

Named `test_board_sheet_render.py` because `tests/test_board_render.py` already
belongs to the wall home board (`home.html`).

Run from chauffeur/ with HA_BASE_URL unset:
    python tests/test_board_sheet_render.py
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pwa_pure import ROOT, STATIC, TEMPLATES, check, pure_source, read, run_node  # noqa: E402
from services import boards_contract as C  # noqa: E402

FIXTURE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'board_view_v1.json')
FIXTURE_V2_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'board_view_v2.json')
FIXTURE_V3_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'board_view_v3.json')
FIXTURE_V4_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'board_view_v4.json')
FIXTURE = json.load(open(FIXTURE_PATH, encoding='utf-8'))
FIXTURE_V2 = json.load(open(FIXTURE_V2_PATH, encoding='utf-8'))
FIXTURE_V3 = json.load(open(FIXTURE_V3_PATH, encoding='utf-8'))
FIXTURE_V4 = json.load(open(FIXTURE_V4_PATH, encoding='utf-8'))
SCRATCH = tempfile.mkdtemp(prefix='chauffeur_board_sheet_render_')

# Byte-for-byte SHA-256 digests of slice-1 renders (board_view_v1.json).
# optionsHtml, hero1 and hero2 updated in slice 2 Task 7 when hero tiles gained
# data-board-item-id / photo-viewer buttons; compareHtml and listHtml updated in
# fix round 1 when columns and list groups gained data-option-id attributes.
V1_RENDER_SHA256 = {
    'optionsHtml': '554d5c60c1bec12909d984e30e0095ffc1092d31be76d5fab76a4047649acbf0',
    'compareHtml': '9b1890bee053f824ee763385107d3a00c13081a7dd6f55a705ab098a233b9ef6',
    'listHtml': 'a8b9c39b4276cedb4986e62c34716a8c80884e417655144aa6320d8aaac409e6',
    'hero1': '73d8701900a3f3192dd0e8500cfb927af04bcc6235798ca0a0e39d5c63b3b40f',
    'hero2': 'ac7a50092ebf4e79a3fe4653a5b91996a39ef3b362987c6b860ebf604f6b3397',
}


def _app_card_chunk():
    src = read(TEMPLATES, 'app.html')
    start = src.index('function renderCard(card)')
    end = src.index('async function answerAsk(', start)
    return src[start:end]


CARD_HARNESS = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [,, chunkPath, casesPath] = process.argv;
const cases = JSON.parse(fs.readFileSync(casesPath, 'utf8'));
const dom = new JSDOM('<!doctype html><body></body>');
global.window = dom.window;
global.document = dom.window.document;
function myRole() { return 'parent'; }
function mfEscape(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
eval(fs.readFileSync(chunkPath, 'utf8'));
const out = {};
for (const [name, card] of Object.entries(cases)) {
  try {
    const html = renderCard(card);
    const wrap = dom.window.document.createElement('div');
    wrap.innerHTML = html;
    const inlineHandlers = [];
    for (const el of Array.from(wrap.querySelectorAll('*'))) {
      for (const attr of Array.from(el.attributes)) {
        if (/^on/i.test(attr.name)) inlineHandlers.push(el.tagName + ':' + attr.name);
      }
    }
    out[name] = {
      html,
      text: wrap.textContent,
      scripts: wrap.querySelectorAll('script').length,
      inlineHandlers,
      imgs: Array.from(wrap.querySelectorAll('img')).map(i => i.getAttribute('src')),
      openBtns: Array.from(wrap.querySelectorAll('[data-board-open]')).map(b => ({
        tag: b.tagName,
        projectId: b.getAttribute('data-project-id'),
        boardId: b.getAttribute('data-board-id'),
        text: b.textContent.trim(),
      })),
    };
  } catch (e) {
    out[name] = { error: String(e && e.stack || e) };
  }
}
console.log(JSON.stringify(out));
"""


_CARDS_CACHE = {}


def _run_cards():
    if 'v' in _CARDS_CACHE:
        return _CARDS_CACHE['v']
    node = shutil.which('node')
    if not node:
        _CARDS_CACHE['v'] = None
        return None
    chunk_path = os.path.join(SCRATCH, 'card_chunk.js')
    with open(chunk_path, 'w', encoding='utf-8') as f:
        f.write(_app_card_chunk())
    harness_path = os.path.join(SCRATCH, 'card_harness.js')
    with open(harness_path, 'w', encoding='utf-8') as f:
        f.write(CARD_HARNESS)
    cases = {
        'card0': FIXTURE['cards'][0],
        'card1': FIXTURE['cards'][1],
        'card2': FIXTURE['cards'][2],
        'v2_card0': FIXTURE_V2['cards'][0],
        'v2_card2': FIXTURE_V2['cards'][2],
        'v3_card_board': FIXTURE_V3['cards']['board'],
        'v3_card_round': FIXTURE_V3['cards']['round'],
        'v3_card_combined': FIXTURE_V3['cards']['combined'],
        'many_hero': {
            **FIXTURE['cards'][0],
            'hero': [
                f'api/projects/0f1e2d3c4b5a69788796a5b4c3d2e1f0/boards/b0a7d1e2f3a4b5c6d7e8f90a1b2c3d4e/image/lk_000000000{i}'
                for i in range(1, 7)
            ],
        },
        'hostile': {
            'kind': 'board',
            'board_id': "b1' onclick='alert(1)",
            'project_id': 'p1" onmouseover="alert(2)',
            'title': FIXTURE['views']['options']['options'][2]['title'],
            'summary_line': '<img src=x onerror=alert(1)> · O\'Neil "&" <b>',
            'kept': 1,
            'hero': [FIXTURE['cards'][0]['hero'][0]],
            'note': "O'Neil \"&\" <b> <script>x</script>",
        },
        'done_with_board': FIXTURE['mission_done'],
        'done_without_board': {**FIXTURE['mission_done'], 'boards': []},
        'done_hostile_board': {
            **FIXTURE['mission_done'],
            'boards': [{
                'board_id': "bid'1",
                'project_id': "pid'2",
                'title': FIXTURE['views']['options']['options'][2]['title'],
            }],
        },
        'done_null_board_entries': {
            **FIXTURE['mission_done'],
            'boards': [
                None,
                {},
                {'board_id': '', 'project_id': 'p0', 'title': 'Missing id'},
                {'board_id': 'b0a7d1e2f3a4b5c6d7e8f90a1b2c3d4e', 'project_id': '0f1e2d3c4b5a69788796a5b4c3d2e1f0', 'title': 'Valid board'},
            ],
        },
        'bad_hero_paths': {
            **FIXTURE['cards'][0],
            'hero': [
                '\\\\evil.com/x',
                '//evil.com/x',
                'https://evil.com/x.jpg',
                'api/../x',
                '/api/projects/0f1e2d3c4b5a69788796a5b4c3d2e1f0/boards/b0a7d1e2f3a4b5c6d7e8f90a1b2c3d4e/image/lk_0000000001',
            ],
        },
    }
    cases_path = os.path.join(SCRATCH, 'card_cases.json')
    with open(cases_path, 'w', encoding='utf-8') as f:
        json.dump(cases, f)
    proc = subprocess.run([node, harness_path, chunk_path, cases_path],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"card harness failed:\n{proc.stderr[-1500:]}")
    _CARDS_CACHE['v'] = json.loads(proc.stdout.strip().splitlines()[-1])
    return _CARDS_CACHE['v']


PURE_WANTED = [
    'boardSheetHtml',
    'boardCompareHtml',
    'boardListHtml',
    'boardHeroHtml',
    'parseBoardHash',
]

PURE_PROBE = r"""
const fixture = %(fixture)s;
const out = {
  document_defined: typeof document !== 'undefined',
  window_defined: typeof window !== 'undefined',
  optionsHtml: boardSheetHtml(fixture.views.options),
  compareHtml: boardSheetHtml(fixture.views.compare),
  compareDirect: boardCompareHtml(fixture.views.compare),
  listHtml: boardSheetHtml(fixture.views.list),
  listDirect: boardListHtml(fixture.views.list),
  unknownHtml: boardSheetHtml(Object.assign({}, fixture.views.list, { layout: 'map' })),
  hero1: boardHeroHtml(fixture.views.options.options[0]),
  hero2: boardHeroHtml(fixture.views.options.options[1]),
  hashSimple: parseBoardHash('#board-abc-def'),
  hashGood: parseBoardHash(fixture.deep_links.good),
  hashBad: fixture.deep_links.bad.map(h => parseBoardHash(h)),
  hashEmpty: [parseBoardHash(''), parseBoardHash('#other'), parseBoardHash(null)],
  badImgSheet: boardSheetHtml((() => {
    const v = JSON.parse(JSON.stringify(fixture.views.options));
    v.options[0].items = [
      { id: 'b1', slot_id: 's0', title: 'Bad1', url: 'https://demo.invalid/1', store: 'S', image: '\\\\evil.com/x', price: null, facts: [] },
      { id: 'b2', slot_id: 's1', title: 'Bad2', url: 'https://demo.invalid/2', store: 'S', image: '//evil.com/x', price: null, facts: [] },
      { id: 'b3', slot_id: 's2', title: 'Bad3', url: 'https://demo.invalid/3', store: 'S', image: 'https://evil.com/x.jpg', price: null, facts: [] },
      { id: 'b4', slot_id: 's3', title: 'Bad4', url: 'https://demo.invalid/4', store: 'S', image: 'api/../x', price: null, facts: [] },
    ];
    v.options = [v.options[0]];
    return v;
  })()),
};
console.log(JSON.stringify(out));
"""


_PURE_CACHE = {}


def _run_pure():
    if 'v' in _PURE_CACHE:
        return _PURE_CACHE['v']
    src = pure_source('board_sheet.js', PURE_WANTED)
    script = src + '\n' + (PURE_PROBE % {'fixture': json.dumps(FIXTURE)})
    _PURE_CACHE['v'] = run_node(script)
    return _PURE_CACHE['v']


JSDOM_INSPECT = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [,, inputPath] = process.argv;
const inputs = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
const out = {};
for (const [key, html] of Object.entries(inputs)) {
  const dom = new JSDOM('<!doctype html><body>' + html + '</body>');
  const doc = dom.window.document;
  const all = Array.from(doc.querySelectorAll('*'));
  const inlineHandlers = [];
  for (const el of all) {
    for (const attr of Array.from(el.attributes)) {
      if (/^on/i.test(attr.name)) inlineHandlers.push(el.tagName + ':' + attr.name);
    }
  }
  const forbiddenAttrs = ['data-board-react', 'data-board-keep', 'data-board-more', 'data-board-copy', 'data-board-commit'];
  const foundForbidden = [];
  for (const attr of forbiddenAttrs) {
    if (doc.querySelector('[' + attr + ']')) foundForbidden.push(attr);
  }
  const screens = Array.from(doc.querySelectorAll('[data-board-screen]'));
  out[key] = {
    text: doc.body.textContent,
    scripts: doc.querySelectorAll('script').length,
    inlineHandlers,
    foundForbidden,
    screens: screens.map(s => ({
      text: s.textContent,
      hasTotal: !!s.querySelector('[data-board-total]'),
      totalText: s.querySelector('[data-board-total]') ? s.querySelector('[data-board-total]').textContent.trim() : null,
      imgs: Array.from(s.querySelectorAll('img')).map(i => ({
        src: i.getAttribute('src'),
        loading: i.getAttribute('loading'),
      })),
      placeholders: s.querySelectorAll('[data-board-img-placeholder]').length,
    })),
    links: Array.from(doc.querySelectorAll('a[href]')).map(a => ({
      href: a.getAttribute('href'),
      rel: a.getAttribute('rel'),
      target: a.getAttribute('target'),
      text: a.textContent.trim(),
    })),
    tables: doc.querySelectorAll('table').length,
    tableHeaders: Array.from(doc.querySelectorAll('table thead th')).map(th => th.textContent.trim()),
    tableRowLabels: Array.from(doc.querySelectorAll('table tbody tr th, table tbody tr td:first-child')).map(c => c.textContent.trim()),
    scrollHint: doc.querySelector('[data-board-scroll-hint]') ? doc.querySelector('[data-board-scroll-hint]').textContent.trim() : null,
    listItems: doc.querySelectorAll('[data-board-list-item]').length,
    imgs: Array.from(doc.querySelectorAll('img')).map(i => i.getAttribute('src')),
    placeholders: doc.querySelectorAll('[data-board-img-placeholder]').length,
  };
}
console.log(JSON.stringify(out));
"""


def _inspect_html(html_map):
    node = shutil.which('node')
    if not node:
        return None
    inp = os.path.join(SCRATCH, 'inspect_in.json')
    script = os.path.join(SCRATCH, 'inspect.js')
    with open(inp, 'w', encoding='utf-8') as f:
        json.dump(html_map, f)
    with open(script, 'w', encoding='utf-8') as f:
        f.write(JSDOM_INSPECT)
    proc = subprocess.run([node, script, inp], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"jsdom inspect failed:\n{proc.stderr[-1500:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


SHEET_RUNTIME_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM } = require('jsdom');
const [,, tplPath, jsPath, fixturePath] = process.argv;
const fixture = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));
const tplRaw = fs.readFileSync(tplPath, 'utf8')
  .replace(/<script[^>]*src=[^>]*><\/script>/gi, '')
  .replace(/\{#[\s\S]*?#\}/g, '')
  .replace(/\{%[\s\S]*?%\}/g, '')
  .replace(/\{\{[\s\S]*?\}\}/g, '');
const jsSrc = fs.readFileSync(jsPath, 'utf8');

async function runCase(mode) {
  const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
    url: 'http://localhost/app',
    runScripts: 'outside-only',
  });
  const w = dom.window;
  const calls = [];
  w.chfBase = mode === 'nested' ? '../' : '';
  w.fetch = async (url) => {
    calls.push(String(url));
    if (mode === '404') {
      return { ok: false, status: 404, json: async () => ({ detail: 'This board is no longer available.' }) };
    }
    return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(fixture.views.options)) };
  };
  const vmc = dom.getInternalVMContext();
  new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);

  const pid = fixture.views.options.project_id;
  const bid = fixture.views.options.id;
  w.dispatchEvent(new w.CustomEvent('chf-board-open', { detail: { projectId: pid, boardId: bid } }));
  await new Promise(r => setTimeout(r, 30));

  const overlay = w.document.querySelector('[data-board-sheet]');
  const openHidden = overlay ? overlay.hidden : null;
  const bodyText = overlay ? overlay.textContent : '';
  const activeBefore = overlay ? overlay.getAttribute('data-active-index') : null;

  // ArrowRight advances screen
  w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
  const activeAfterRight = overlay ? overlay.getAttribute('data-active-index') : null;

  // Escape closes
  w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  const closedHidden = overlay ? overlay.hidden : null;

  w.close();
  return { calls, openHidden, bodyText, activeBefore, activeAfterRight, closedHidden };
}

(async () => {
  const out = {
    ok: await runCase('ok'),
    nested: await runCase('nested'),
    notFound: await runCase('404'),
  };
  console.log(JSON.stringify(out));
})();
"""


def _run_sheet_runtime():
    node = shutil.which('node')
    if not node:
        return None
    tpl_path = os.path.join(TEMPLATES, 'components', 'board_sheet.html')
    js_path = os.path.join(STATIC, 'board_sheet.js')
    check(os.path.exists(tpl_path), f"missing {tpl_path}")
    check(os.path.exists(js_path), f"missing {js_path}")
    script = os.path.join(SCRATCH, 'sheet_runtime.js')
    with open(script, 'w', encoding='utf-8') as f:
        f.write(SHEET_RUNTIME_HARNESS)
    proc = subprocess.run([node, script, tpl_path, js_path, FIXTURE_PATH],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"sheet runtime failed:\n{proc.stderr[-1500:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


# --- Scenarios ---------------------------------------------------------------

def scenario_card_renders():
    got = _run_cards()
    if got is None:
        return
    c0 = got['card0']
    check('error' not in c0, c0.get('error'))
    check('Concert outfit' in c0['text'], f"card title missing: {c0['html']}")
    check('3 looks · from $118' in c0['text'], f"summary_line missing: {c0['html']}")
    check('0 kept' not in c0['text'], f"zero kept must not be drawn: {c0['html']}")
    check(len(c0['imgs']) == 3, f"3 hero imgs expected, got {c0['imgs']}")
    for src in c0['imgs']:
        check(src and not src.startswith('/'), f"image src must be relative: {src}")
    check(len(c0['openBtns']) == 1, f"one Open button expected: {c0['openBtns']}")
    btn = c0['openBtns'][0]
    check(btn['projectId'] == FIXTURE['cards'][0]['project_id'] and btn['boardId'] == FIXTURE['cards'][0]['board_id'],
          f"Open button data attributes wrong: {btn}")
    check('onclick=' not in c0['html'].lower(), f"no onclick allowed in generated HTML: {c0['html']}")

    c2 = got['card2']
    check('2 kept' in c2['text'], f"kept count > 0 must show: {c2['text']}")
    check('3 more looks around your kept dress and heels' in c2['text'], f"note must show: {c2['text']}")

    many = got['many_hero']
    check(len(many['imgs']) <= 4, f"at most 4 hero images on card, got {len(many['imgs'])}")


def scenario_card_hostile_strings():
    got = _run_cards()
    if got is None:
        return
    h = got['hostile']
    check('error' not in h, h.get('error'))
    check(h['scripts'] == 0, f"<script> executed/parsed in card: {h['html']}")
    check(not h['inlineHandlers'], f"inline handler leaked into card DOM: {h['inlineHandlers']}")
    check("Look \"3\" <script>x</script> it's" in h['text'], f"hostile title did not render as text: {h['text']}")
    check("O'Neil \"&\" <b>" in h['text'], f"hostile store/note did not render as text: {h['text']}")
    check('&#39;' in h['html'], f"single quotes must be escaped: {h['html']}")
    check(len(h['openBtns']) == 1 and h['openBtns'][0]['boardId'] == "b1' onclick='alert(1)",
          f"single quote broke attribute boundary: {h['openBtns']}")

    pure = _run_pure()
    if pure is None:
        return
    insp = _inspect_html({'options': pure['optionsHtml']})['options']
    check(insp['scripts'] == 0, "no <script> elements in sheet HTML")
    check(not insp['inlineHandlers'], f"no inline event handlers in sheet HTML: {insp['inlineHandlers']}")
    check("Look \"3\" <script>x</script> it's" in insp['text'], "option 3 hostile title renders as text")
    check("O'Neil \"&\" <b>" in insp['text'], "hostile store renders as text")
    check('<img src=x onerror=alert(1)>' in insp['text'], "hostile note renders as text")
    check('&#39;' in pure['optionsHtml'], "sheet escapes single quotes")


def scenario_sheet_options_compare_list():
    pure = _run_pure()
    if pure is None:
        return
    check(not pure['document_defined'] and not pure['window_defined'],
          "pure functions must run without document or window")
    insp = _inspect_html({
        'options': pure['optionsHtml'],
        'compare': pure['compareHtml'],
        'list': pure['listHtml'],
        'unknown': pure['unknownHtml'],
        'hero1': pure['hero1'],
        'hero2': pure['hero2'],
    })

    # Options layout
    opt = insp['options']
    check('Concert outfit' in opt['text'] and '3 looks · from $118' in opt['text'], "header shows title and summary_line")
    check(len(opt['screens']) == 3, f"options board must render 3 screens, got {len(opt['screens'])}")
    check(opt['screens'][0]['hasTotal'] and '$118' in opt['screens'][0]['totalText'],
          f"option 1 shows $118 total: {opt['screens'][0]}")
    check(not opt['screens'][1]['hasTotal'], f"option 2 with null total must show no total: {opt['screens'][1]}")
    check('null' not in opt['screens'][1]['text'].lower(), f"null leaked into option 2 text: {opt['screens'][1]['text']}")
    check(opt['screens'][2]['hasTotal'] and '$167' in opt['screens'][2]['totalText'],
          f"option 3 shows $167 total: {opt['screens'][2]}")
    # Facts on option 1
    check('Heel' in opt['screens'][0]['text'] and '2 in' in opt['screens'][0]['text'], "facts render as label/value")
    # Off-screen options load images lazily
    check(all(i['loading'] == 'lazy' for i in opt['screens'][1]['imgs']),
          f"off-screen option 2 images should be lazy: {opt['screens'][1]['imgs']}")
    check(all(i['loading'] == 'lazy' for i in opt['screens'][2]['imgs']),
          f"off-screen option 3 images should be lazy: {opt['screens'][2]['imgs']}")
    # Null image renders placeholder, not broken <img>
    check(opt['screens'][1]['placeholders'] >= 1, "null image renders a placeholder tile")
    check(all(i['src'] and not i['src'].startswith('/') for s in opt['screens'] for i in s['imgs']),
          "every sheet image src is relative")

    # Hero collage
    check(len(insp['hero1']['imgs']) == 3, f"look 1 hero collage has 3 images: {insp['hero1']['imgs']}")

    # Compare layout
    cmp_ = insp['compare']
    check(cmp_['tables'] >= 1, "compare board renders a table")
    # 1 label column + 3 item columns = 4 headers
    check(len(cmp_['tableHeaders']) == 4, f"compare table should have 1 label + 3 item columns: {cmp_['tableHeaders']}")
    for want in ('Lakeside Day Camp', 'Maker Camp', 'Nature Explorers'):
        check(any(want in h for h in cmp_['tableHeaders']), f"column header {want} missing: {cmp_['tableHeaders']}")
    for row_lbl in ('Price', 'Store', 'Dates', 'Ages', 'Distance', 'Hours'):
        check(any(row_lbl.lower() in r.lower() for r in cmp_['tableRowLabels']),
              f"compare row {row_lbl} missing: {cmp_['tableRowLabels']}")

    # List layout
    lst = insp['list']
    check(lst['listItems'] == 3, f"list board renders 3 items, got {lst['listItems']}")
    check('Water bottle, 24 oz' in lst['text'] and '$18' in lst['text'] and '$8.50' in lst['text'],
          f"list items and formatted prices render: {lst['text']}")

    # Unknown layout falls back to list
    check(insp['unknown']['listItems'] == 3, "unknown layout falls back to list layout")

    # Every outbound link across all layouts has rel="noopener noreferrer" and target="_blank"
    for name in ('options', 'compare', 'list'):
        links = insp[name]['links']
        check(len(links) >= 3, f"{name} board should have outbound links, got {len(links)}")
        for lk in links:
            check(lk['href'].startswith(('http://', 'https://')), f"{name} link scheme must be http(s): {lk}")
            check(lk['target'] == '_blank', f"{name} link missing target=_blank: {lk}")
            check(lk['rel'] == 'noopener noreferrer', f"{name} link missing rel=noopener noreferrer: {lk}")


def scenario_sheet_draws_no_controls_when_can_false():
    pure = _run_pure()
    if pure is None:
        return
    insp = _inspect_html({
        'options': pure['optionsHtml'],
        'compare': pure['compareHtml'],
        'list': pure['listHtml'],
    })
    for name, data in insp.items():
        check(not data['foundForbidden'], f"{name} board drew gated controls when can is all false: {data['foundForbidden']}")


def scenario_done_card_board_line():
    got = _run_cards()
    if got is None:
        return
    d = got['done_with_board']
    check('error' not in d, d.get('error'))
    check('Three looks from $118 to $167.' in d['text'], "done card keeps summary")
    check('Concert outfit' in d['text'], f"done card shows board title: {d['html']}")
    check(len(d['openBtns']) == 1, f"done card has Open button for board: {d['openBtns']}")
    btn = d['openBtns'][0]
    check(btn['projectId'] == FIXTURE['mission_done']['boards'][0]['project_id']
          and btn['boardId'] == FIXTURE['mission_done']['boards'][0]['board_id'],
          f"done card Open button attrs: {btn}")
    check('onclick=' not in d['html'].lower(), "done card board line uses no onclick")

    empty = got['done_without_board']
    check(len(empty['openBtns']) == 0, "done card with empty boards draws no Open button")

    hostile = got['done_hostile_board']
    check(hostile['scripts'] == 0 and '&#39;' in hostile['html'], f"done card escapes hostile board title: {hostile['html']}")


def scenario_deep_link_parses():
    pure = _run_pure()
    if pure is None:
        return
    check(pure['hashSimple'] == {'projectId': 'abc', 'boardId': 'def'}, f"simple hash: {pure['hashSimple']}")
    check(pure['hashGood'] == {
        'projectId': FIXTURE['views']['options']['project_id'],
        'boardId': FIXTURE['views']['options']['id'],
    }, f"good fixture hash: {pure['hashGood']}")
    for raw, parsed in zip(FIXTURE['deep_links']['bad'], pure['hashBad']):
        check(parsed is None, f"bad hash {raw!r} must return null, got {parsed!r}")
    for parsed in pure['hashEmpty']:
        check(parsed is None, f"empty/other hash must return null, got {parsed!r}")


def scenario_sheet_runtime_and_wiring():
    rt = _run_sheet_runtime()
    if rt is None:
        return
    pid = FIXTURE['views']['options']['project_id']
    bid = FIXTURE['views']['options']['id']
    check(rt['ok']['calls'] == [f'api/projects/{pid}/boards/{bid}'], f"expected fetch URL: {rt['ok']['calls']}")
    check(rt['ok']['openHidden'] is False, "sheet becomes visible on chf-board-open")
    check('Concert outfit' in rt['ok']['bodyText'], "sheet renders fetched board")
    check(rt['ok']['activeBefore'] == '0' and rt['ok']['activeAfterRight'] == '1',
          f"ArrowRight advances active option: {rt['ok']['activeBefore']} -> {rt['ok']['activeAfterRight']}")
    check(rt['ok']['closedHidden'] is True, "Escape closes sheet")

    check(rt['nested']['calls'] == [f'../api/projects/{pid}/boards/{bid}'],
          f"nested base prefix respected: {rt['nested']['calls']}")

    check('This board is no longer available.' in rt['notFound']['bodyText'],
          f"404 state copy missing: {rt['notFound']['bodyText']}")

    # Template wiring checks
    app_src = read(TEMPLATES, 'app.html')
    check("components/board_sheet.html" in app_src, "app.html includes components/board_sheet.html")
    check("chf-board-open" in app_src and "hashchange" in app_src, "app.html wires delegated click and hashchange")
    admin_src = read(TEMPLATES, 'components', 'projects_admin.html')
    check("components/board_sheet.html" in admin_src, "projects_admin.html includes components/board_sheet.html")
    proj_src = read(TEMPLATES, 'components', 'projects_page.html')
    check("r.kind === 'board'" in proj_src and "chf-board-open" in proj_src,
          "projects_page.html openRow dispatches chf-board-open for board rows")


FIX1_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM } = require('jsdom');
const [,, tplPath, jsPath, cssPath, fixturePath] = process.argv;
const fixture = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));
const tplRaw = fs.readFileSync(tplPath, 'utf8')
  .replace(/<script[^>]*src=[^>]*><\/script>/gi, '')
  .replace(/\{#[\s\S]*?#\}/g, '')
  .replace(/\{%[\s\S]*?%\}/g, '')
  .replace(/\{\{[\s\S]*?\}\}/g, '');
const jsSrc = fs.readFileSync(jsPath, 'utf8');
const pwaCss = fs.readFileSync(cssPath, 'utf8');
const argyleRuleMatch = pwaCss.match(/\[data-audience="adult"\]\s*\.pwa-argyle\s*\{[^}]*\}/);
const argyleRule = argyleRuleMatch ? argyleRuleMatch[0] : '';

const flush = (ms) => new Promise(r => setTimeout(r, ms || 30));

function makeDom(url) {
  const html = '<!doctype html><html data-audience="adult"><head><style>' + argyleRule + '</style></head><body>'
    + '<button id="opener" type="button">Open board</button>'
    + '<div id="pwa-argyle-overlay" class="pwa-argyle"></div>'
    + tplRaw
    + '</body></html>';
  const dom = new JSDOM(html, { url: url || 'http://localhost/app', runScripts: 'outside-only' });
  const w = dom.window;
  w.chfBase = '';
  const vmc = dom.getInternalVMContext();
  return { dom, w, vmc };
}

function nextPop(w) {
  return new Promise(resolve => {
    let done = false;
    const fin = v => { if (!done) { done = true; resolve(v); } };
    w.addEventListener('popstate', () => setTimeout(() => fin('pop'), 0), { once: true });
    setTimeout(() => fin('timeout'), 200);
  });
}

async function runAll() {
  const out = {};

  // 1. z-index above .pwa-argyle and below 400 + overscroll-behavior: contain
  {
    const { w } = makeDom('http://localhost/app');
    const ov = w.document.querySelector('[data-board-sheet]');
    const argyle = w.document.getElementById('pwa-argyle-overlay');
    const ovStyle = w.getComputedStyle(ov);
    const argStyle = w.getComputedStyle(argyle);
    out.zindex = {
      boardZ: parseInt(ovStyle.zIndex, 10),
      argyleZ: parseInt(argStyle.zIndex, 10),
      overscroll: ovStyle.overscrollBehavior || ovStyle.getPropertyValue('overscroll-behavior'),
    };
    w.close();
  }

  // 2. Stale 500 error for board A (slow res.json() after fetch resolves) must not overwrite newer board B
  {
    const { w, vmc } = makeDom('http://localhost/app');
    let releaseAJson, markAJsonStarted;
    const aJsonStarted = new Promise(r => { markAJsonStarted = r; });
    const aJsonPromise = new Promise(r => { releaseAJson = r; });
    w.fetch = async (url) => {
      if (String(url).includes('boarda')) {
        return {
          ok: false,
          status: 500,
          json: async () => { markAJsonStarted(); return await aJsonPromise; },
        };
      }
      return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(fixture.views.options)) };
    };
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
    const pA = w.openBoardSheet('0f1e2d3c4b5a69788796a5b4c3d2e1f0', 'boarda');
    await aJsonStarted; // A is now parked inside `await res.json()` of the non-ok branch!
    const pB = w.openBoardSheet('0f1e2d3c4b5a69788796a5b4c3d2e1f0', fixture.views.options.id);
    await pB;
    releaseAJson({ detail: 'Server exploded for A' });
    await pA;
    await flush();
    const ov = w.document.querySelector('[data-board-sheet]');
    out.staleError = {
      hidden: ov.hidden,
      text: ov.textContent,
    };
    w.close();
  }

  // 3 & 10a. Deep link open -> close button clears hash & leaves clean history
  {
    const pid = fixture.views.options.project_id;
    const bid = fixture.views.options.id;
    const { w, vmc } = makeDom('http://localhost/app#board-' + pid + '-' + bid);
    let backCalls = 0;
    const realBack = w.history.back.bind(w.history);
    w.history.back = () => { backCalls++; return realBack(); };
    w.fetch = async () => ({ ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(fixture.views.options)) });
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
    const lenBefore = w.history.length;
    await w.openBoardSheet(pid, bid);
    const hashWhileOpen = w.location.hash;
    const stateWhileOpen = w.history.state;
    const p = nextPop(w);
    w.document.querySelector('[data-board-close]').click();
    await p;
    await flush(40);
    out.deepLinkCloseBtn = {
      lenBefore,
      lenAfter: w.history.length,
      hashWhileOpen,
      stateWhileOpen,
      hashAfterClose: w.location.hash,
      stateAfterClose: w.history.state,
      backCalls,
      hidden: w.document.querySelector('[data-board-sheet]').hidden,
    };
    w.close();
  }

  // 10b. Normal open -> Android Back (popstate) closes without calling history.back() again
  {
    const pid = fixture.views.options.project_id;
    const bid = fixture.views.options.id;
    const { w, vmc } = makeDom('http://localhost/app');
    w.history.replaceState({ pwaOverlay: 'argyle' }, '');
    let backCalls = 0;
    const realBack = w.history.back.bind(w.history);
    w.history.back = () => { backCalls++; return realBack(); };
    w.fetch = async () => ({ ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(fixture.views.options)) });
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
    await w.openBoardSheet(pid, bid);
    const stateOpen = w.history.state;
    const p = nextPop(w);
    realBack(); // simulated hardware Back
    await p;
    await flush(40);
    out.androidBack = {
      stateOpen,
      stateAfterBack: w.history.state,
      hidden: w.document.querySelector('[data-board-sheet]').hidden,
      extraBackCalls: backCalls,
    };
    w.close();
  }

  // 6 & 8. Focus restore, Tab trap, and Escape blocked by .pwa-prompt-overlay
  {
    const pid = fixture.views.options.project_id;
    const bid = fixture.views.options.id;
    const { w, vmc } = makeDom('http://localhost/app');
    w.fetch = async () => ({ ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(fixture.views.options)) });
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
    const opener = w.document.getElementById('opener');
    opener.focus();
    await w.openBoardSheet(pid, bid);
    const ov = w.document.querySelector('[data-board-sheet]');

    // Escape ignored when .pwa-prompt-overlay is present
    const promptDiv = w.document.createElement('div');
    promptDiv.className = 'pwa-prompt-overlay';
    w.document.body.appendChild(promptDiv);
    w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    const openUnderPrompt = !ov.hidden;
    promptDiv.remove();

    // Tab wraps from last focusable back to first inside dialog
    const focusables = Array.from(ov.querySelectorAll('a[href], button:not([disabled])')).filter(el => !el.closest('[hidden]'));
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    let tabWrappedToFirst = false;
    if (first && last) {
      last.focus();
      const tabEv = new w.KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true });
      w.document.dispatchEvent(tabEv);
      tabWrappedToFirst = w.document.activeElement === first && tabEv.defaultPrevented;
    }

    // Escape closes and restores focus to opener
    const escEv = new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    const p = nextPop(w);
    w.document.dispatchEvent(escEv);
    await p;
    await flush(30);
    out.focusAndEscape = {
      openUnderPrompt,
      tabWrappedToFirst,
      escPrevented: escEv.defaultPrevented,
      closed: ov.hidden,
      focusRestored: w.document.activeElement === opener,
    };
    w.close();
  }

  // 5. Compare scroll cue toggles has-more-right on overflow and clears at end
  {
    const pid = fixture.views.compare.project_id;
    const bid = fixture.views.compare.id;
    const { w, vmc } = makeDom('http://localhost/app');
    w.fetch = async () => ({ ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(fixture.views.compare)) });
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
    await w.openBoardSheet(pid, bid);
    const stage = w.document.querySelector('[data-board-compare-stage]');
    const wrap = w.document.querySelector('[data-board-table-wrap]');
    const hint = w.document.querySelector('[data-board-scroll-hint]');
    let scrollLeft = 0;
    if (wrap) {
      Object.defineProperty(wrap, 'clientWidth', { configurable: true, get: () => 350 });
      Object.defineProperty(wrap, 'scrollWidth', { configurable: true, get: () => 560 });
      Object.defineProperty(wrap, 'scrollLeft', { configurable: true, get: () => scrollLeft, set: v => { scrollLeft = v; } });
      wrap.dispatchEvent(new w.Event('scroll'));
    }
    const atStart = {
      hasMore: !!(stage && stage.classList.contains('has-more-right')),
      hintHidden: hint ? hint.hidden : null,
      hintText: hint ? hint.textContent.trim() : null,
    };
    if (wrap) {
      scrollLeft = 210;
      wrap.dispatchEvent(new w.Event('scroll'));
    }
    const atEnd = {
      hasMore: !!(stage && stage.classList.contains('has-more-right')),
    };
    out.compareScroll = { atStart, atEnd };
    w.close();
  }

  console.log(JSON.stringify(out));
}

runAll().catch(e => { console.error(e && e.stack || e); process.exit(1); });
"""


_FIX1_CACHE = {}


def _run_fix1():
    if 'v' in _FIX1_CACHE:
        return _FIX1_CACHE['v']
    node = shutil.which('node')
    if not node:
        _FIX1_CACHE['v'] = None
        return None
    tpl_path = os.path.join(TEMPLATES, 'components', 'board_sheet.html')
    js_path = os.path.join(STATIC, 'board_sheet.js')
    css_path = os.path.join(STATIC, 'pwa_shell.css')
    script = os.path.join(SCRATCH, 'fix1_runtime.js')
    with open(script, 'w', encoding='utf-8') as f:
        f.write(FIX1_HARNESS)
    proc = subprocess.run([node, script, tpl_path, js_path, css_path, FIXTURE_PATH],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"fix1 harness failed:\n{proc.stderr[-1500:]}")
    _FIX1_CACHE['v'] = json.loads(proc.stdout.strip().splitlines()[-1])
    return _FIX1_CACHE['v']


def scenario_fix1_zindex_and_overscroll():
    got = _run_fix1()
    if got is None:
        return
    z = got['zindex']
    check(z['argyleZ'] == 300, f"expected .pwa-argyle z-index 300, got {z}")
    check(z['argyleZ'] < z['boardZ'] < 400, f"board overlay z-index must be > 300 and < 400, got {z}")
    check(z['overscroll'] == 'contain', f"overlay must set overscroll-behavior: contain, got {z}")


def scenario_fix1_stale_error_does_not_overwrite():
    got = _run_fix1()
    if got is None:
        return
    se = got['staleError']
    check(se['hidden'] is False, "newer board B stays open")
    check('Concert outfit' in se['text'] and 'Server exploded for A' not in se['text'],
          f"stale 500 from board A overwrote board B: {se['text'][:200]}")


def scenario_fix1_image_paths_held_to_contract():
    cards = _run_cards()
    if cards is None:
        return
    bad_card = cards['bad_hero_paths']
    check('error' not in bad_card, bad_card.get('error'))
    check(bad_card['imgs'] == [], f"card hero must drop non-contract image paths: {bad_card['imgs']}")

    pure = _run_pure()
    if pure is None:
        return
    insp = _inspect_html({'bad': pure['badImgSheet']})['bad']
    check(insp['imgs'] == [], f"sheet must emit no <img> for non-contract paths: {insp['imgs']}")
    check(insp['placeholders'] >= 4, f"non-contract image paths must render placeholders: {insp['placeholders']}")


def scenario_fix1_done_card_null_guard():
    cards = _run_cards()
    if cards is None:
        return
    d = cards['done_null_board_entries']
    check('error' not in d, d.get('error'))
    check(len(d['openBtns']) == 1 and d['openBtns'][0]['boardId'] == 'b0a7d1e2f3a4b5c6d7e8f90a1b2c3d4e',
          f"done card should skip null/empty board entries cleanly: {d['openBtns']}")


def scenario_fix1_deep_link_clear_and_android_back():
    got = _run_fix1()
    if got is None:
        return
    dl = got['deepLinkCloseBtn']
    check(dl['hidden'] is True, "sheet closed")
    check(dl['hashAfterClose'] == '', f"closing deep-linked sheet must clear hash: {dl}")
    check(dl['stateWhileOpen'] and dl['stateWhileOpen'].get('pwaOverlay') == 'board',
          f"opening sheet pushes pwaOverlay board state: {dl}")
    check(dl['backCalls'] == 1, f"button close pops pushed board state once: {dl}")

    ab = got['androidBack']
    check(ab['stateOpen'] and ab['stateOpen'].get('pwaOverlay') == 'board', f"board state pushed: {ab}")
    check(ab['hidden'] is True, f"Android Back closes sheet: {ab}")
    check(ab['stateAfterBack'] and ab['stateAfterBack'].get('pwaOverlay') == 'argyle',
          f"Back returns cleanly to underlying Argyle state: {ab}")
    check(ab['extraBackCalls'] == 0, f"Back close must not call history.back() a second time: {ab}")


def scenario_fix1_focus_trap_restore_and_prompt_escape():
    got = _run_fix1()
    if got is None:
        return
    fe = got['focusAndEscape']
    check(fe['openUnderPrompt'] is True, "Escape must not close sheet while .pwa-prompt-overlay is present")
    check(fe['tabWrappedToFirst'] is True, "Tab must stay trapped inside open board dialog")
    check(fe['escPrevented'] is True and fe['closed'] is True, "Escape closes sheet and prevents underlying overlay close")
    check(fe['focusRestored'] is True, "closing sheet must restore focus to opener")


def scenario_fix1_compare_scroll_cue():
    got = _run_fix1()
    if got is None:
        return
    cs = got['compareScroll']
    check(cs['atStart']['hasMore'] is True, f"overflowing compare table must show right-edge cue: {cs}")
    check(cs['atStart']['hintHidden'] is False and cs['atStart']['hintText'] == 'Swipe to see all 3',
          f"overflowing compare table must show 'Swipe to see all 3' hint: {cs}")
    check(cs['atEnd']['hasMore'] is False, f"right-edge fade must clear when scrolled to the end: {cs}")


FIX2_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM } = require('jsdom');
const [,, tplPath, jsPath, fixturePath] = process.argv;
const fixture = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));
const tplRaw = fs.readFileSync(tplPath, 'utf8')
  .replace(/<script[^>]*src=[^>]*><\/script>/gi, '')
  .replace(/\{#[\s\S]*?#\}/g, '')
  .replace(/\{%[\s\S]*?%\}/g, '')
  .replace(/\{\{[\s\S]*?\}\}/g, '');
const jsSrc = fs.readFileSync(jsPath, 'utf8');

const flush = (ms) => new Promise(r => setTimeout(r, ms || 30));

function makeDom(url) {
  const html = '<!doctype html><html data-audience="adult"><body>'
    + '<button id="opener" type="button">Open board</button>'
    + tplRaw
    + '</body></html>';
  const dom = new JSDOM(html, { url: url || 'http://localhost/app', runScripts: 'outside-only' });
  const w = dom.window;
  w.chfBase = '';
  const vmc = dom.getInternalVMContext();
  return { dom, w, vmc };
}

function nextEvent(w, name, timeoutMs) {
  return new Promise(resolve => {
    let done = false;
    const fin = v => { if (!done) { done = true; resolve(v); } };
    w.addEventListener(name, ev => setTimeout(() => fin({ fired: true, state: ev.state }), 0), { once: true });
    setTimeout(() => fin({ fired: false, state: null }), timeoutMs || 250);
  });
}

async function runAll() {
  const out = {};
  const pid = fixture.views.options.project_id;
  const bid = fixture.views.options.id;
  const bid2 = fixture.views.compare.id;

  // 1. Stale {pwaOverlay: 'board'} left on current history entry after a reload while sheet is closed.
  {
    const { w, vmc } = makeDom('http://localhost/app?prev=1');
    w.history.replaceState({ marker: 'prev' }, '');
    w.history.pushState({ pwaOverlay: 'board', marker: 'reloaded' }, '', 'http://localhost/app?cur=1');
    const realBack = w.history.back.bind(w.history);
    w.fetch = async () => ({ ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(fixture.views.options)) });
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);

    const hrefBefore = w.location.href;
    const lenBefore = w.history.length;

    await w.openBoardSheet(pid, bid);
    const lenWhileOpen = w.history.length;
    const pClose = nextEvent(w, 'popstate');
    w.document.querySelector('[data-board-close]').click();
    await pClose;
    await flush(40);

    const hrefAfterClose = w.location.href;
    const stateAfterClose = w.history.state;
    const lenAfterClose = w.history.length;
    const hiddenAfterClose = w.document.querySelector('[data-board-sheet]').hidden;

    const pBack = nextEvent(w, 'popstate');
    realBack();
    await pBack;
    await flush(40);

    out.staleAfterReload = {
      hrefBefore,
      lenBefore,
      lenWhileOpen,
      hrefAfterClose,
      stateAfterClose,
      lenAfterClose,
      hiddenAfterClose,
      hrefAfterExtraBack: w.location.href,
      stateAfterExtraBack: w.history.state,
    };
    w.close();
  }

  // 2. Fast reopen immediately after close survives the late popstate from close's history.back().
  {
    const { w, vmc } = makeDom('http://localhost/app');
    w.history.replaceState({ marker: 'home' }, '');
    w.fetch = async (url) => {
      const view = String(url).includes(bid2) ? fixture.views.compare : fixture.views.options;
      return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(view)) };
    };
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);

    await w.openBoardSheet(pid, bid);
    const popLog = [];
    w.addEventListener('popstate', ev => { popLog.push(ev.state); });

    // Close triggers async history.back(), then immediately reopen before popstate fires.
    // Simulate browser delivering the in-flight popstate for the prior 'home' entry after reopen.
    const pPop = nextEvent(w, 'popstate');
    w.document.querySelector('[data-board-close]').click();
    const reopenPromise = w.openBoardSheet(pid, bid2);
    // Also dispatch a late popstate carrying the prior non-board state if jsdom's relative back landed on pushed state
    const popRes = await pPop;
    await reopenPromise;
    await flush(40);

    // Also test the exact Chromium ordering where history.back()'s popstate carries the pre-sheet state
    const { w: w2, vmc: vmc2 } = makeDom('http://localhost/app');
    w2.history.replaceState({ marker: 'home' }, '');
    w2.fetch = async () => ({ ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(fixture.views.compare)) });
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc2);
    // Spy on navigation during popstate; deliver late popstate with pre-sheet 'home' state asynchronously
    let inPop2 = false;
    const popNav2 = [];
    const realPush2 = w2.history.pushState.bind(w2.history);
    w2.history.pushState = (s, t, u) => { if (inPop2) popNav2.push('pushState'); return realPush2(s, t, u); };
    w2.history.back = () => {
      if (inPop2) popNav2.push('back');
      setTimeout(() => {
        inPop2 = true;
        w2.dispatchEvent(new w2.PopStateEvent('popstate', { state: { marker: 'home' } }));
        inPop2 = false;
      }, 15);
    };
    await w2.openBoardSheet(pid, bid);
    const pLate = nextEvent(w2, 'popstate');
    w2.document.querySelector('[data-board-close]').click();
    const reopenPromise2 = w2.openBoardSheet(pid, bid2);
    await pLate;
    await reopenPromise2;
    await flush(40);

    const ov1 = w.document.querySelector('[data-board-sheet]');
    const ov2 = w2.document.querySelector('[data-board-sheet]');
    const nativeHiddenAfterPop = ov1.hidden;
    const nativeStateAfterReopen = w.history.state;
    // Closing the reopened sheet afterwards closes cleanly
    const pClose2 = nextEvent(w, 'popstate');
    w.document.querySelector('[data-board-close]').click();
    await pClose2;
    await flush(40);
    out.fastReopen = {
      nativePopFired: popRes.fired,
      nativeHidden: nativeHiddenAfterPop,
      nativeStateAfterReopen,
      nativeHiddenAfterSecondClose: ov1.hidden,
      latePopHidden: ov2.hidden,
      latePopNavCalls: popNav2,
    };
    w.close();
    w2.close();
  }

  // 3. Hash navigation into a running page: location.hash = '#board-...' fires hashchange.
  {
    const { w, vmc } = makeDom('http://localhost/app?prior=1');
    w.history.replaceState({ marker: 'prior' }, '');
    w.history.pushState({ marker: 'app' }, '', 'http://localhost/app');
    const realBack = w.history.back.bind(w.history);
    w.fetch = async () => ({ ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(fixture.views.options)) });
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);

    // Wire the app.html hashchange listener (dispatches chf-board-open)
    w.addEventListener('hashchange', () => {
      const parsed = w.parseBoardHash(w.location.hash);
      if (parsed) {
        w.dispatchEvent(new w.CustomEvent('chf-board-open', {
          detail: Object.assign({}, parsed, { fromHashChange: true }),
        }));
      }
    });

    const lenBefore = w.history.length;
    const pHash = nextEvent(w, 'hashchange');
    w.location.hash = '#board-' + pid + '-' + bid;
    await pHash;
    await flush(50);

    const ov = w.document.querySelector('[data-board-sheet]');
    const openHidden = ov.hidden;
    const lenWhileOpen = w.history.length;
    const stateWhileOpen = w.history.state;

    const pClose = nextEvent(w, 'popstate');
    w.document.querySelector('[data-board-close]').click();
    await pClose;
    await flush(40);

    const closedHidden = ov.hidden;
    const hashAfterClose = w.location.hash;
    const hrefAfterClose = w.location.href;
    const stateAfterClose = w.history.state;
    const lenAfterClose = w.history.length;

    const pBack = nextEvent(w, 'popstate');
    realBack();
    await pBack;
    await flush(40);

    out.hashNavRunning = {
      lenBefore,
      openHidden,
      lenWhileOpen,
      stateWhileOpen,
      closedHidden,
      hashAfterClose,
      hrefAfterClose,
      stateAfterClose,
      lenAfterClose,
      hrefAfterBack: w.location.href,
      stateAfterBack: w.history.state,
    };
    w.close();
  }

  console.log(JSON.stringify(out));
}

runAll().catch(e => { console.error(e && e.stack || e); process.exit(1); });
"""

_FIX2_CACHE = {}


def _run_fix2():
    if 'v' in _FIX2_CACHE:
        return _FIX2_CACHE['v']
    node = shutil.which('node')
    if not node:
        _FIX2_CACHE['v'] = None
        return None
    tpl_path = os.path.join(TEMPLATES, 'components', 'board_sheet.html')
    js_path = os.path.join(STATIC, 'board_sheet.js')
    script = os.path.join(SCRATCH, 'fix2_runtime.js')
    with open(script, 'w', encoding='utf-8') as f:
        f.write(FIX2_HARNESS)
    proc = subprocess.run([node, script, tpl_path, js_path, FIXTURE_PATH],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"fix2 harness failed:\n{proc.stderr[-1500:]}")
    _FIX2_CACHE['v'] = json.loads(proc.stdout.strip().splitlines()[-1])
    return _FIX2_CACHE['v']


def scenario_fix2_stale_board_state_after_reload():
    got = _run_fix2()
    if got is None:
        return
    sr = got['staleAfterReload']
    check(sr['hiddenAfterClose'] is True, f"sheet must close on X: {sr}")
    check(sr['hrefAfterClose'] == sr['hrefBefore'],
          f"closing after stale reloaded board state must keep starting location: {sr}")
    check(sr['stateAfterClose'] and sr['stateAfterClose'].get('marker') == 'reloaded',
          f"closing must land back on the starting entry, not pop below it: {sr}")
    check(sr['lenWhileOpen'] == sr['lenBefore'] + 1,
          f"opening over stale board state must still push its own entry: {sr}")
    check(sr['hrefAfterExtraBack'] == 'http://localhost/app?prev=1'
          and sr['stateAfterExtraBack'] and sr['stateAfterExtraBack'].get('marker') == 'prev',
          f"entry below starting one must remain intact for Back: {sr}")


def scenario_fix2_reopen_reconciles_with_history_state():
    got = _run_fix2()
    if got is None:
        return
    fr = got['fastReopen']
    check(fr['nativeHidden'] is False and fr['nativeStateAfterReopen']
          and fr['nativeStateAfterReopen'].get('pwaOverlay') == 'board',
          f"reopened sheet must match pushed board state: {fr}")
    check(fr['nativeHiddenAfterSecondClose'] is True, f"closing reopened sheet must hide it: {fr}")
    check(fr['latePopHidden'] is True,
          f"late popstate carrying home state must reconcile sheet closed so screen matches history.state: {fr}")
    check(fr['latePopNavCalls'] == [],
          f"popstate reconciliation must never call history.back/pushState: {fr}")


def scenario_fix2_hash_navigation_into_running_page():
    got = _run_fix2()
    if got is None:
        return
    hn = got['hashNavRunning']
    check(hn['openHidden'] is False, f"hashchange navigation must open sheet: {hn}")
    check(hn['stateWhileOpen'] and hn['stateWhileOpen'].get('pwaOverlay') == 'board',
          f"hash-navigated entry should be marked as board overlay: {hn}")
    check(hn['closedHidden'] is True, f"sheet must close on X: {hn}")
    check(hn['hashAfterClose'] == '', f"closing hash-navigated sheet must leave no #board- hash: {hn}")
    check(hn['lenAfterClose'] <= hn['lenBefore'] + 1,
          f"history.length must grow by at most 1 compared with before navigation: {hn}")
    check(hn['hrefAfterClose'] == 'http://localhost/app'
          and hn['stateAfterClose'] and hn['stateAfterClose'].get('marker') == 'app',
          f"closing must return to the running app entry: {hn}")
    check(hn['hrefAfterBack'] == 'http://localhost/app?prior=1'
          and hn['stateAfterBack'] and hn['stateAfterBack'].get('marker') == 'prior',
          f"single Back after closing must reach prior entry, never a duplicate /app: {hn}")


V2_PROBE = r"""
const v1 = %(v1)s;
const v2 = %(v2)s;

function v1WithNullV2Fields(view) {
  const copy = JSON.parse(JSON.stringify(view));
  copy.search_footers = [];
  for (const opt of copy.options || []) {
    if (opt.total) opt.total.source = null;
    for (const item of opt.items || []) {
      if (item.price) item.price.source = null;
      for (const f of item.facts || []) f.source = null;
      item.checked = null;
      item.missing = [];
      item.check_note = null;
    }
  }
  return copy;
}

const eurTotalView = JSON.parse(JSON.stringify(v2.views.options));
eurTotalView.options = [eurTotalView.options[1]];
eurTotalView.options[0].total = { amount: 95.5, currency: 'EUR', source: 'search' };

const fallbackPlaceholderView = JSON.parse(JSON.stringify(v2.views.options));
fallbackPlaceholderView.options = [{
  id: 'fb1',
  title: 'Fallback test',
  note: null,
  round: 0,
  total: null,
  items: [
    { id: 'fb_title', slot_id: 's0', title: 'velvet dress', url: 'https://demo.invalid/1', store: '', image: null, price: null, facts: [], checked: 'search', missing: [], check_note: null },
    { id: 'fb_icon', slot_id: 's1', title: '123 ---', url: 'https://demo.invalid/2', store: '   ', image: null, price: null, facts: [], checked: 'search', missing: [], check_note: null },
  ],
}];

const hostileFooterView = JSON.parse(JSON.stringify(v2.views.options));
hostileFooterView.search_footers = [
  '"><script>alert(1)</script><div onclick="alert(2)">hi</div>',
];

const phoneEdgeView = JSON.parse(JSON.stringify(v2.views.contact));
phoneEdgeView.options = [{
  id: 'pe1',
  title: 'Phone edge cases',
  note: null,
  round: 0,
  total: null,
  items: [
    {
      id: 'p_plus', slot_id: 's0', title: 'Plus Phone', url: 'https://demo.invalid/p1', store: 'Plus Co',
      image: null, price: null, checked: 'page', missing: [], check_note: null,
      facts: [{ label: 'Phone', value: '+1 (555) 010-0199', source: 'page' }],
    },
    {
      id: 'p_midplus', slot_id: 's0', title: 'Dirty Phone', url: 'https://demo.invalid/p2', store: 'Dirty Co',
      image: null, price: null, checked: 'page', missing: [], check_note: null,
      facts: [{ label: 'Phone', value: '555+010-0199" onclick=x', source: 'page' }],
    },
    {
      id: 'p_nullsrc', slot_id: 's0', title: 'V1 Phone', url: 'https://demo.invalid/p3', store: 'Old Co',
      image: null, price: null, checked: null, missing: [], check_note: null,
      facts: [{ label: 'Phone', value: '(555) 010-0100', source: null }],
    },
  ],
}];

const compareExtraView = JSON.parse(JSON.stringify(v2.views.compare));
compareExtraView.options[0].items[0].facts.push({ label: 'Phone', value: '+1 (555) 010-0141', source: 'page' });
compareExtraView.options[1].items[0].facts.push({ label: 'Phone', value: '(555) 010-0142', source: 'search' });
// option 2 has neither Phone fact nor 'Phone' in missing -> should stay em-dash

const comparePriceFactView = JSON.parse(JSON.stringify(v2.views.compare));
comparePriceFactView.options[1].items[0].price = null;
comparePriceFactView.options[1].items[0].facts.unshift({
  key: 'price', label: 'Price', value: '$250 resident; $315 nonresident', source: 'page',
});
comparePriceFactView.options[2].items[0].price = null;
comparePriceFactView.options[2].items[0].facts.unshift({
  key: 'price', label: 'Price', value: '$70 / day', source: 'search',
});

const comparePriceLabelFallbackView = JSON.parse(JSON.stringify(v2.views.compare));
comparePriceLabelFallbackView.options[0].items[0].price = null;
comparePriceLabelFallbackView.options[0].items[0].facts.unshift({
  label: 'Price', value: 'Free', source: 'page',
});
comparePriceLabelFallbackView.options[1].items[0].price = null;
comparePriceLabelFallbackView.options[1].items[0].missing = ['Price'];
comparePriceLabelFallbackView.options[2].items[0].price = null;
comparePriceLabelFallbackView.options[2].items[0].missing = [];

const out = {
  optionsHtml: boardSheetHtml(v2.views.options),
  compareHtml: boardSheetHtml(v2.views.compare),
  contactHtml: boardSheetHtml(v2.views.contact),
  listHtml: boardSheetHtml(v2.views.list),
  eurTotalHtml: boardSheetHtml(eurTotalView),
  fallbackPlaceholderHtml: boardSheetHtml(fallbackPlaceholderView),
  hostileFooterHtml: boardSheetHtml(hostileFooterView),
  phoneEdgeHtml: boardSheetHtml(phoneEdgeView),
  compareExtraHtml: boardSheetHtml(compareExtraView),
  comparePriceFactHtml: boardSheetHtml(comparePriceFactView),
  comparePriceLabelFallbackHtml: boardSheetHtml(comparePriceLabelFallbackView),
  v1NullOptionsHtml: boardSheetHtml(v1WithNullV2Fields(v1.views.options)),
  v1NullCompareHtml: boardSheetHtml(v1WithNullV2Fields(v1.views.compare)),
  v1NullListHtml: boardSheetHtml(v1WithNullV2Fields(v1.views.list)),
};
console.log(JSON.stringify(out));
"""

V2_JSDOM_INSPECT = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [,, inputPath] = process.argv;
const inputs = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
const out = {};
for (const [key, html] of Object.entries(inputs)) {
  const dom = new JSDOM('<!doctype html><body>' + html + '</body>');
  const doc = dom.window.document;
  const inlineHandlers = [];
  for (const el of Array.from(doc.querySelectorAll('*'))) {
    for (const attr of Array.from(el.attributes)) {
      if (/^on/i.test(attr.name)) inlineHandlers.push(el.tagName + ':' + attr.name);
    }
  }
  const items = Array.from(doc.querySelectorAll('.chf-board-item[data-board-item-id], .chf-board-list-item[data-board-item-id]')).map(el => ({
    id: el.getAttribute('data-board-item-id'),
    text: el.textContent,
    priceText: el.querySelector('.chf-board-item-price') ? el.querySelector('.chf-board-item-price').textContent : null,
    priceIsSearch: !!(el.querySelector('.chf-board-item-price') && el.querySelector('.chf-board-item-price').classList.contains('is-search')),
    facts: Array.from(el.querySelectorAll('.chf-board-fact')).map(f => ({
      text: f.textContent,
      isSearch: f.classList.contains('is-search'),
      label: f.querySelector('.chf-board-fact-k') ? f.querySelector('.chf-board-fact-k').textContent : null,
      value: f.querySelector('.chf-board-fact-v') ? f.querySelector('.chf-board-fact-v').textContent : null,
      srcText: f.querySelector('.chf-board-src') ? f.querySelector('.chf-board-src').textContent : null,
      telLinks: Array.from(f.querySelectorAll('a[href^="tel:"]')).map(a => ({
        href: a.getAttribute('href'),
        text: a.textContent,
      })),
    })),
    missingText: el.querySelector('[data-board-missing]') ? el.querySelector('[data-board-missing]').textContent : null,
    checkNoteText: el.querySelector('[data-board-check-note]') ? el.querySelector('[data-board-check-note]').textContent : null,
    placeholderInitial: el.querySelector('.chf-board-placeholder-initial') ? el.querySelector('.chf-board-placeholder-initial').textContent : null,
    placeholderHasSvg: !!el.querySelector('.chf-board-placeholder-icon'),
  }));
  const screens = Array.from(doc.querySelectorAll('[data-board-screen]')).map(s => ({
    optionId: s.getAttribute('data-option-id'),
    totalText: s.querySelector('[data-board-total]') ? s.querySelector('[data-board-total]').textContent.trim() : null,
    heroInitials: Array.from(s.querySelectorAll('.chf-board-hero .chf-board-placeholder-initial')).map(x => x.textContent),
    heroSvgs: s.querySelectorAll('.chf-board-hero .chf-board-placeholder-icon').length,
    text: s.textContent,
  }));
  const iframes = Array.from(doc.querySelectorAll('iframe')).map(f => ({
    sandbox: f.getAttribute('sandbox'),
    srcdoc: f.getAttribute('srcdoc'),
    dataFooter: f.getAttribute('data-board-search-footer'),
  }));
  const tableRows = Array.from(doc.querySelectorAll('table tbody tr, table tfoot tr')).map(tr => ({
    section: tr.parentElement ? tr.parentElement.tagName.toLowerCase() : '',
    label: tr.querySelector('th') ? tr.querySelector('th').textContent.trim() : '',
    cells: Array.from(tr.querySelectorAll('td')).map(td => ({
      text: td.textContent.trim(),
      isSearch: td.classList.contains('is-search'),
      isMissing: td.classList.contains('chf-board-cmp-missing'),
      telLinks: Array.from(td.querySelectorAll('a[href^="tel:"]')).map(a => ({
        href: a.getAttribute('href'),
        text: a.textContent,
      })),
    })),
  }));
  const tableHeaderInitials = Array.from(doc.querySelectorAll('table thead th')).map(th =>
    th.querySelector('.chf-board-placeholder-initial') ? th.querySelector('.chf-board-placeholder-initial').textContent : null
  );
  out[key] = {
    text: doc.body.textContent,
    scripts: doc.querySelectorAll('script').length,
    inlineHandlers,
    items,
    screens,
    iframes,
    hasFooterWrap: !!doc.querySelector('[data-board-search-footers]'),
    tableRows,
    tableHeaderInitials,
  };
}
console.log(JSON.stringify(out));
"""

_V2_CACHE = {}


def _run_v2():
    if 'v' in _V2_CACHE:
        return _V2_CACHE['v']
    src = pure_source('board_sheet.js', PURE_WANTED)
    script = src + '\n' + (V2_PROBE % {'v1': json.dumps(FIXTURE), 'v2': json.dumps(FIXTURE_V2)})
    raw = run_node(script)
    if raw is None:
        _V2_CACHE['v'] = None
        return None
    node = shutil.which('node')
    inp = os.path.join(SCRATCH, 'v2_inspect_in.json')
    js = os.path.join(SCRATCH, 'v2_inspect.js')
    with open(inp, 'w', encoding='utf-8') as f:
        json.dump(raw, f)
    with open(js, 'w', encoding='utf-8') as f:
        f.write(V2_JSDOM_INSPECT)
    proc = subprocess.run([node, js, inp], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"v2 jsdom inspect failed:\n{proc.stderr[-1500:]}")
    _V2_CACHE['v'] = {'raw': raw, 'dom': json.loads(proc.stdout.strip().splitlines()[-1])}
    return _V2_CACHE['v']


def _item_by_id(dom_entry, item_id):
    for it in dom_entry['items']:
        if it['id'] == item_id:
            return it
    raise AssertionError(f"item {item_id} not found in {[i['id'] for i in dom_entry['items']]}")


def scenario_v2_search_tag_and_missing_line():
    v2 = _run_v2()
    if v2 is None:
        return
    opt = v2['dom']['optionsHtml']
    # Option 1: page facts/prices carry no search class or suffix; i2 has missing=['Ships']
    i1 = _item_by_id(opt, 'i1')
    check(not i1['priceIsSearch'] and i1['priceText'] == '$79', f"page price must stay plain: {i1}")
    check(all(not f['isSearch'] and f['srcText'] is None for f in i1['facts']), f"page facts must stay plain: {i1['facts']}")
    check(i1['missingText'] is None and i1['checkNoteText'] is None, f"complete page item has no notes: {i1}")

    i2 = _item_by_id(opt, 'i2')
    check(i2['missingText'] == "Couldn't find: Ships.", f"i2 missing line wrong: {i2['missingText']!r}")
    check(i2['checkNoteText'] is None, f"page-checked i2 has no check note: {i2['checkNoteText']!r}")

    # Option 2: i5 mixes page and search facts; i7 is search-only
    i5 = _item_by_id(opt, 'i5')
    check(len(i5['facts']) == 2, f"i5 facts: {i5['facts']}")
    check(not i5['facts'][0]['isSearch'] and i5['facts'][0]['srcText'] is None, f"i5 page fact: {i5['facts'][0]}")
    check(i5['facts'][1]['isSearch'] and i5['facts'][1]['srcText'] == ' \u00b7 from search',
          f"i5 search fact must have is-search and suffix: {i5['facts'][1]}")

    i7 = _item_by_id(opt, 'i7')
    check(i7['priceIsSearch'] and i7['priceText'] == '$34 \u00b7 from search', f"i7 search price wrong: {i7}")
    check(len(i7['facts']) == 1 and i7['facts'][0]['isSearch'] and i7['facts'][0]['srcText'] == ' \u00b7 from search',
          f"i7 search fact wrong: {i7['facts']}")
    check(i7['missingText'] == "Couldn't find: Ships.", f"i7 missing line wrong: {i7['missingText']!r}")

    # Option 3: multi-item missing preserves label casing verbatim
    i9 = _item_by_id(opt, 'i9')
    check(i9['missingText'] == "Couldn't find: Price, Ships.", f"i9 missing line wrong: {i9['missingText']!r}")

    # List layout also draws search price, missing line and check note
    lst = v2['dom']['listHtml']
    li2 = _item_by_id(lst, 'i2')
    check(li2['missingText'] == "Couldn't find: Price.", f"list i2 missing wrong: {li2['missingText']!r}")
    li3 = _item_by_id(lst, 'i3')
    check(li3['priceIsSearch'] and li3['priceText'] == '$8.50 \u00b7 from search', f"list i3 search price wrong: {li3}")
    check(li3['checkNoteText'] == "Couldn't open the page (that store blocks automated readers). Shown from search.",
          f"list i3 check note wrong: {li3['checkNoteText']!r}")

    # Board card renders v2 summary_line ("from about") and empty hero cleanly
    cards = _run_cards()
    if cards is not None:
        vc0 = cards['v2_card0']
        check('error' not in vc0 and '3 looks \u00b7 from about $118' in vc0['text'], f"v2 card 0 wrong: {vc0}")
        vc2 = cards['v2_card2']
        check('error' not in vc2 and '3 plumbers' in vc2['text'] and vc2['imgs'] == [] and len(vc2['openBtns']) == 1,
              f"v2 card 2 (empty hero) wrong: {vc2}")


def scenario_v2_open_page_note_and_placeholder_initial():
    v2 = _run_v2()
    if v2 is None:
        return
    opt = v2['dom']['optionsHtml']
    i7 = _item_by_id(opt, 'i7')
    want_note = "Couldn't open the page (that store blocks automated readers). Shown from search."
    check(i7['checkNoteText'] == want_note, f"i7 check_note must render verbatim: {i7['checkNoteText']!r}")
    check(i7['placeholderInitial'] == 'B' and not i7['placeholderHasSvg'],
          f"Big Demo Store placeholder must show initial 'B': {i7}")
    check('B' in opt['screens'][1]['heroInitials'],
          f"Option 2 hero placeholder must show store initial 'B': {opt['screens'][1]}")

    i9 = _item_by_id(opt, 'i9')
    check(i9['checkNoteText'] == 'Not checked in time. Shown from search.',
          f"i9 check_note verbatim: {i9['checkNoteText']!r}")
    check(i9['placeholderInitial'] == 'D', f"Demo Hosiery placeholder initial 'D': {i9}")

    fb = v2['dom']['fallbackPlaceholderHtml']
    fb_title = _item_by_id(fb, 'fb_title')
    check(fb_title['placeholderInitial'] == 'V' and not fb_title['placeholderHasSvg'],
          f"empty store falls back to uppercase title initial 'V': {fb_title}")
    fb_icon = _item_by_id(fb, 'fb_icon')
    check(fb_icon['placeholderInitial'] is None and fb_icon['placeholderHasSvg'],
          f"non-letter store and title fall back to SVG icon: {fb_icon}")


def scenario_v2_total_about():
    v2 = _run_v2()
    if v2 is None:
        return
    screens = v2['dom']['optionsHtml']['screens']
    check(screens[0]['totalText'] == '$124', f"page total must stay plain '$124': {screens[0]['totalText']!r}")
    check(screens[1]['totalText'] == 'about $118', f"search total must read 'about $118': {screens[1]['totalText']!r}")
    check(screens[2]['totalText'] is None and 'null' not in screens[2]['text'].lower(),
          f"null total must stay absent: {screens[2]['totalText']!r}")
    eur = v2['dom']['eurTotalHtml']['screens'][0]
    check(eur['totalText'] == 'about 95.50 EUR', f"non-USD search total wrong: {eur['totalText']!r}")


def scenario_v2_footer_iframe_sandboxed():
    v2 = _run_v2()
    if v2 is None:
        return
    opt = v2['dom']['optionsHtml']
    check(opt['hasFooterWrap'] and len(opt['iframes']) == 1, f"expected 1 search footer iframe: {opt['iframes']}")
    fr = opt['iframes'][0]
    tokens = (fr['sandbox'] or '').split()
    check('allow-popups' in tokens and 'allow-popups-to-escape-sandbox' in tokens,
          f"footer iframe sandbox must include both popup tokens: {fr['sandbox']!r}")
    check('allow-scripts' not in tokens and 'allow-same-origin' not in tokens,
          f"footer iframe sandbox must never allow scripts or same-origin: {fr['sandbox']!r}")
    check(fr['srcdoc'] == C.FOOTER_BASE + FIXTURE_V2['views']['options']['search_footers'][0],
          f"footer srcdoc must prefix FOOTER_BASE before raw search_footers[0]")
    check(opt['scripts'] == 0 and not opt['inlineHandlers'],
          f"footer must not inject scripts or inline handlers into outer DOM")

    for empty_key in ('compareHtml', 'contactHtml', 'listHtml'):
        d = v2['dom'][empty_key]
        check(not d['iframes'] and not d['hasFooterWrap'], f"{empty_key} with empty search_footers must emit no iframe")

    hostile = v2['dom']['hostileFooterHtml']
    check(hostile['scripts'] == 0 and not hostile['inlineHandlers'],
          f"hostile footer escaped srcdoc boundary: scripts={hostile['scripts']} handlers={hostile['inlineHandlers']}")
    check(len(hostile['iframes']) == 1 and hostile['iframes'][0]['sandbox'] == C.FOOTER_SANDBOX,
          f"hostile footer must stay sandboxed: {hostile['iframes']}")
    check('<script>alert(1)</script>' in (hostile['iframes'][0]['srcdoc'] or ''),
          "hostile footer string stays inside srcdoc attribute")


def scenario_v2_hostile_fact_and_note_render_as_text():
    v2 = _run_v2()
    if v2 is None:
        return
    opt = v2['dom']['optionsHtml']
    raw = v2['raw']['optionsHtml']
    check(opt['scripts'] == 0, f"no <script> elements allowed in v2 sheet: {opt['scripts']}")
    check(not opt['inlineHandlers'], f"no inline handlers allowed in v2 sheet: {opt['inlineHandlers']}")
    i8 = _item_by_id(opt, 'i8')
    check(i8['facts'][0]['value'] == '"<script>x</script> it\'s',
          f"hostile fact value must render as literal text: {i8['facts']}")
    i10 = _item_by_id(opt, 'i10')
    check(i10['checkNoteText'] == 'Couldn\'t open the page (<img src=x onerror=alert(1)> it\'s "odd"). Shown from search.',
          f"hostile check_note must render as literal text: {i10['checkNoteText']!r}")
    check('&#39;' in raw, "single quotes must be escaped in v2 sheet HTML")


def scenario_v2_compare_missing_cell():
    v2 = _run_v2()
    if v2 is None:
        return
    cmp_ = v2['dom']['compareHtml']
    tbody_rows = [r for r in cmp_['tableRows'] if r['section'] == 'tbody']
    rows = {r['label']: r['cells'] for r in tbody_rows}
    # Top Price row (from item.price): Lakeside $310 (page), Maker $395 (page), Nature $340 · from search (search)
    price_cells = tbody_rows[0]['cells']
    check(tbody_rows[0]['label'] == 'Price', f"first tbody row must be Price: {tbody_rows[0]}")
    check(price_cells[0]['text'] == '$310' and not price_cells[0]['isSearch'], f"Lakeside price: {price_cells[0]}")
    check(price_cells[2]['text'] == '$340 \u00b7 from search' and price_cells[2]['isSearch'],
          f"Nature price search tag: {price_cells[2]}")
    # The item price is the only Price row; the server never shows price as a fact.
    check([r['label'] for r in tbody_rows].count('Price') == 1, f"one Price row: {[r['label'] for r in tbody_rows]}")
    # Fact rows: Ages & Hours missing cells read "not found", search cells have is-search + suffix
    ages = rows['Ages']
    check(ages[0]['text'] == '6 to 12' and not ages[0]['isSearch'] and not ages[0]['isMissing'], f"Lakeside ages: {ages[0]}")
    check(ages[2]['text'] == 'not found' and ages[2]['isMissing'], f"Nature missing Ages cell must read 'not found': {ages[2]}")
    hours = rows['Hours']
    check(hours[0]['text'] == '9:00 to 3:00', f"Lakeside hours: {hours[0]}")
    check(hours[1]['text'] == 'not found' and hours[1]['isMissing'], f"Maker missing Hours cell must read 'not found': {hours[1]}")
    check(hours[2]['text'] == 'not found' and hours[2]['isMissing'], f"Nature missing Hours cell must read 'not found': {hours[2]}")
    dates = rows['Dates']
    check(not dates[0]['isSearch'] and dates[2]['isSearch'] and dates[2]['text'] == 'Jul 13 to 17 \u00b7 from search',
          f"Nature search Dates cell wrong: {dates}")
    # Column header placeholder initial for Nature Explorers (Demo Reviews -> D)
    check(cmp_['tableHeaderInitials'][3] == 'D', f"Compare search-only thumb initial 'D': {cmp_['tableHeaderInitials']}")
    # Column footer carries missing line & check note
    foot_rows = [r for r in cmp_['tableRows'] if r['section'] == 'tfoot']
    check(len(foot_rows) == 1, f"expected compare footer row for missing/check notes: {foot_rows}")
    check("Couldn't find: Hours." in foot_rows[0]['cells'][1]['text'], f"Maker footer: {foot_rows[0]['cells'][1]}")
    check("Couldn't find: Ages, Hours." in foot_rows[0]['cells'][2]['text']
          and "Couldn't open the page (that store blocks automated readers). Shown from search." in foot_rows[0]['cells'][2]['text'],
          f"Nature footer: {foot_rows[0]['cells'][2]}")
    # Absent cell NOT listed in missing still renders em-dash (and compare phone follows page-only tel: rule)
    extra_rows = {r['label']: r['cells'] for r in v2['dom']['compareExtraHtml']['tableRows'] if r['section'] == 'tbody'}
    phone_cells = extra_rows['Phone']
    check(phone_cells[0]['telLinks'] == [{'href': 'tel:+15550100141', 'text': '+1 (555) 010-0141'}],
          f"compare page Phone must be tel: link: {phone_cells[0]}")
    check(not phone_cells[1]['telLinks'] and phone_cells[1]['isSearch'] and 'from search' in phone_cells[1]['text'],
          f"compare search Phone must be plain text with suffix: {phone_cells[1]}")
    check(phone_cells[2]['text'] == '\u2014' and not phone_cells[2]['isMissing'],
          f"compare absent non-missing cell stays em-dash: {phone_cells[2]}")


def scenario_v2_phone_tel_only_from_page():
    v2 = _run_v2()
    if v2 is None:
        return
    contact = v2['dom']['contactHtml']
    # i1: page phone -> tel: link
    i1 = _item_by_id(contact, 'i1')
    p1 = [f for f in i1['facts'] if f['label'] == 'Phone'][0]
    check(not p1['isSearch'] and p1['srcText'] is None, f"page phone has no search tag: {p1}")
    check(p1['telLinks'] == [{'href': 'tel:5550100141', 'text': '(555) 010-0141'}],
          f"page phone must be tel: link with digits only: {p1}")
    # i2, i3: search phone -> plain text with search suffix, NO tel: link
    for iid, num in (('i2', '(555) 010-0142'), ('i3', '(555) 010-0143')):
        it = _item_by_id(contact, iid)
        pf = [f for f in it['facts'] if f['label'] == 'Phone'][0]
        check(pf['telLinks'] == [], f"search phone {iid} must NOT be a tel: link: {pf}")
        check(pf['isSearch'] and pf['srcText'] == ' \u00b7 from search' and pf['value'] == num,
              f"search phone {iid} must render as plain text with suffix: {pf}")

    # Edge cases: leading '+', embedded '+', hostile chars, null source
    edge = v2['dom']['phoneEdgeHtml']
    check(edge['scripts'] == 0 and not edge['inlineHandlers'], f"phone edge cases leaked handlers: {edge}")
    p_plus = _item_by_id(edge, 'p_plus')['facts'][0]
    check(p_plus['telLinks'] == [{'href': 'tel:+15550100199', 'text': '+1 (555) 010-0199'}],
          f"leading '+' preserved in tel href: {p_plus}")
    p_mid = _item_by_id(edge, 'p_midplus')['facts'][0]
    check(p_mid['telLinks'] == [{'href': 'tel:5550100199', 'text': '555+010-0199" onclick=x'}],
          f"only leading '+' and digits allowed in tel href: {p_mid}")
    p_null = _item_by_id(edge, 'p_nullsrc')['facts'][0]
    check(p_null['telLinks'] == [] and not p_null['isSearch'],
          f"slice-1 phone with source=null must not link: {p_null}")


def scenario_v1_fixture_renders_as_before():
    pure = _run_pure()
    v2 = _run_v2()
    if pure is None or v2 is None:
        return
    for key, want_sha in V1_RENDER_SHA256.items():
        got_sha = hashlib.sha256(pure[key].encode('utf-8')).hexdigest()
        check(got_sha == want_sha,
              f"v1 {key} drifted from slice-1 byte-for-byte render: got {got_sha}, want {want_sha}")
    # Also verify v1 views carrying explicit null/empty v2 keys (boards.view() output for stored v1 boards)
    for v1_key, null_key in (
        ('optionsHtml', 'v1NullOptionsHtml'),
        ('compareHtml', 'v1NullCompareHtml'),
        ('listHtml', 'v1NullListHtml'),
    ):
        check(v2['raw'][null_key] == pure[v1_key],
              f"stored v1 view ({null_key}) must render byte-for-byte identically to slice-1 {v1_key}")


def scenario_v2_copy_matches_contract_constants():
    v2 = _run_v2()
    if v2 is None:
        return
    opt_text = v2['dom']['optionsHtml']['text']
    cmp_text = v2['dom']['compareHtml']['text']
    contact = v2['dom']['contactHtml']
    # Hold rendered output to every Python copy constant in services/boards_contract.py
    check(f'5 to 12{C.SEPARATOR}{C.FROM_SEARCH}' in opt_text,
          f"search fact must use contract SEPARATOR + FROM_SEARCH ({C.SEPARATOR!r}, {C.FROM_SEARCH!r})")
    check(f'$34{C.SEPARATOR}{C.FROM_SEARCH}' in opt_text,
          "search price must use contract SEPARATOR + FROM_SEARCH")
    check(f'{C.ABOUT_WORD} $118' in opt_text,
          f"search total must use contract ABOUT_WORD ({C.ABOUT_WORD!r})")
    check(f'{C.MISSING_PREFIX}Ships.' in opt_text and f'{C.MISSING_PREFIX}Price, Ships.' in opt_text,
          f"missing line must use contract MISSING_PREFIX ({C.MISSING_PREFIX!r})")
    check(C.NOT_FOUND in cmp_text,
          f"compare missing cell must use contract NOT_FOUND ({C.NOT_FOUND!r})")
    i1 = _item_by_id(contact, 'i1')
    phone_facts = [f for f in i1['facts'] if f['label'] == C.PHONE_LABEL]
    check(len(phone_facts) == 1 and len(phone_facts[0]['telLinks']) == 1,
          f"page fact labeled contract PHONE_LABEL ({C.PHONE_LABEL!r}) must render as tel: link")


IMG_ERROR_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM } = require('jsdom');
const [,, tplPath, jsPath, v1Path, v2Path] = process.argv;
const v1 = JSON.parse(fs.readFileSync(v1Path, 'utf8'));
const v2 = JSON.parse(fs.readFileSync(v2Path, 'utf8'));
const tplRaw = fs.readFileSync(tplPath, 'utf8')
  .replace(/<script[^>]*src=[^>]*><\/script>/gi, '')
  .replace(/\{#[\s\S]*?#\}/g, '')
  .replace(/\{%[\s\S]*?%\}/g, '')
  .replace(/\{\{[\s\S]*?\}\}/g, '');
const jsSrc = fs.readFileSync(jsPath, 'utf8');

function snapHost(host) {
  return {
    initial: host.querySelector('.chf-board-placeholder-initial')
      ? host.querySelector('.chf-board-placeholder-initial').textContent : null,
    hasIcon: !!host.querySelector('.chf-board-placeholder-icon'),
    isCompact: !!host.querySelector('.chf-board-placeholder-sm'),
    label: host.querySelector('.chf-board-placeholder-label')
      ? host.querySelector('.chf-board-placeholder-label').textContent : null,
  };
}

async function runView(view, selectors) {
  const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
    url: 'http://localhost/app',
    runScripts: 'outside-only',
  });
  const w = dom.window;
  w.chfBase = '';
  w.fetch = async () => ({ ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(view)) });
  const vmc = dom.getInternalVMContext();
  new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
  await w.openBoardSheet(view.project_id, view.id);
  const res = {};
  for (const [name, sel] of Object.entries(selectors)) {
    const img = w.document.querySelector(sel);
    if (!img) { res[name] = { missing: true }; continue; }
    const host = img.parentElement;
    img.dispatchEvent(new w.Event('error'));
    res[name] = snapHost(host);
  }
  w.close();
  return res;
}

(async () => {
  const out = {
    v2Options: await runView(v2.views.options, {
      hero: '[data-board-screen="0"] img[data-board-img="hero"]',
      thumb: '[data-board-screen="0"] img[data-board-img="thumb"]',
    }),
    v2Compare: await runView(v2.views.compare, {
      compare: 'img[data-board-img="compare"]',
    }),
    v2List: await runView(v2.views.list, {
      list: 'img[data-board-img="list"]',
    }),
    v1Options: await runView(v1.views.options, {
      hero: '[data-board-screen="0"] img[data-board-img="hero"]',
    }),
  };
  console.log(JSON.stringify(out));
})();
"""


def scenario_v2_img_error_falls_back_to_initial():
    node = shutil.which('node')
    if not node:
        return
    tpl_path = os.path.join(TEMPLATES, 'components', 'board_sheet.html')
    js_path = os.path.join(STATIC, 'board_sheet.js')
    script = os.path.join(SCRATCH, 'img_error_runtime.js')
    with open(script, 'w', encoding='utf-8') as f:
        f.write(IMG_ERROR_HARNESS)
    proc = subprocess.run([node, script, tpl_path, js_path, FIXTURE_PATH, FIXTURE_V2_PATH],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"img error harness failed:\n{proc.stderr[-1500:]}")
    got = json.loads(proc.stdout.strip().splitlines()[-1])

    # v2 options item i1: title "Black midi dress", store "Demo Dresses" -> store initial 'D' (not title 'B')
    hero = got['v2Options']['hero']
    check(hero['initial'] == 'D' and not hero['hasIcon'] and not hero['isCompact'] and hero['label'] == 'Black midi dress',
          f"v2 hero img error must fall back to store initial 'D' without icon: {hero}")
    thumb = got['v2Options']['thumb']
    check(thumb['initial'] == 'D' and not thumb['hasIcon'] and thumb['isCompact'] and thumb['label'] is None,
          f"v2 thumb img error must fall back to compact store initial 'D' without icon: {thumb}")

    # v2 compare & list images also fall back to compact store initial ('Demo Parks' -> 'D', 'Demo Outdoors' -> 'D')
    cmp_img = got['v2Compare']['compare']
    check(cmp_img['initial'] == 'D' and not cmp_img['hasIcon'] and cmp_img['isCompact'],
          f"v2 compare img error must fall back to compact store initial 'D': {cmp_img}")
    lst_img = got['v2List']['list']
    check(lst_img['initial'] == 'D' and not lst_img['hasIcon'] and lst_img['isCompact'],
          f"v2 list img error must fall back to compact store initial 'D': {lst_img}")

    # slice-1 item keeps generic photo icon fallback
    v1_hero = got['v1Options']['hero']
    check(v1_hero['initial'] is None and v1_hero['hasIcon'],
          f"v1 hero img error must keep generic photo icon: {v1_hero}")


def scenario_v2_compare_single_price_row_with_price_fact():
    v2 = _run_v2()
    if v2 is None:
        return
    tbody = [r for r in v2['dom']['comparePriceFactHtml']['tableRows'] if r['section'] == 'tbody']
    price_rows = [r for r in tbody if r['label'] == 'Price']
    check(len(price_rows) == 1, f"expected exactly one Price row, got {[r['label'] for r in tbody]}")
    cells = price_rows[0]['cells']
    check(cells[0]['text'] == '$310' and not cells[0]['isSearch'], f"col 0 parsed page price: {cells[0]}")
    check(cells[1]['text'] == '$250 resident; $315 nonresident' and not cells[1]['isSearch'],
          f"col 1 page Price fact must render in Price row: {cells[1]}")
    check(cells[2]['text'] == f'$70 / day{C.SEPARATOR}{C.FROM_SEARCH}' and cells[2]['isSearch'],
          f"col 2 search Price fact must render with search tag: {cells[2]}")

    # Label-only fallback (no key) + missing ('not found') + neither (em-dash)
    fb_tbody = [r for r in v2['dom']['comparePriceLabelFallbackHtml']['tableRows'] if r['section'] == 'tbody']
    fb_price = [r for r in fb_tbody if r['label'] == 'Price']
    check(len(fb_price) == 1, f"label-only Price fact must not add second Price row: {[r['label'] for r in fb_tbody]}")
    fb_cells = fb_price[0]['cells']
    check(fb_cells[0]['text'] == 'Free' and not fb_cells[0]['isSearch'], f"label-only Price fact: {fb_cells[0]}")
    check(fb_cells[1]['text'] == C.NOT_FOUND and fb_cells[1]['isMissing'], f"missing Price stays 'not found': {fb_cells[1]}")
    check(fb_cells[2]['text'] == '\u2014' and not fb_cells[2]['isMissing'], f"absent Price stays em-dash: {fb_cells[2]}")


# --- Version 3 (slice 2 Task 6) ----------------------------------------------

V3_PURE_WANTED = [
    'BOARD_COPY',
    'boardSheetHtml',
    'boardPollHtml',
    'boardKeepToggleHtml',
    'boardTrayHtml',
    'boardFindMoreHtml',
    'boardInitialActiveIndex',
]

V3_PROBE = r"""
const v3 = %(v3)s;
const clone = x => JSON.parse(JSON.stringify(x));

const parentNoPurchase = clone(v3.views.options_parent);
parentNoPurchase.purchase = null;

const parentOneSlotBuy = clone(v3.views.contact);
parentOneSlotBuy.commit = 'buy';
parentOneSlotBuy.can.commit = true;
parentOneSlotBuy.purchase = null;

const kidNoPurchase = clone(v3.views.options);
kidNoPurchase.purchase = null;

const canAllFalse = clone(parentNoPurchase);
for (const k of Object.keys(canAllFalse.can)) canAllFalse.can[k] = false;

const compareLinkedCopy = clone(v3.views.compare);
compareLinkedCopy.copied_from = {
  title: 'Summer day camps',
  board_id: 'c0a1e2f3a4b5c6d7e8f90a1b2c3d4e5f',
  project_id: '0f1e2d3c4b5a69788796a5b4c3d2e1f0',
};

const searchSamplesHtml = {};
for (const [state, sample] of Object.entries(v3.search_samples)) {
  const v = clone(v3.views.options);
  v.search = sample;
  v.can.find_more = state !== 'off';
  searchSamplesHtml[state] = boardFindMoreHtml(v);
}
const offChildView = clone(v3.views.options);
offChildView.search = { state: 'off', label: null, used: 0, cap: 6, note: null, link: null };
offChildView.can.find_more = false;
searchSamplesHtml.off_child = boardFindMoreHtml(offChildView);

const prevRound0 = clone(v3.views.options);
prevRound0.rounds = [prevRound0.rounds[0]];
prevRound0.options = prevRound0.options.filter(o => o.round === 0);

const out = {
  copy: BOARD_COPY,
  kidHtml: boardSheetHtml(v3.views.options),
  parentHtml: boardSheetHtml(v3.views.options_parent),
  parentNoPurchaseHtml: boardSheetHtml(parentNoPurchase),
  parentOneSlotBuyHtml: boardSheetHtml(parentOneSlotBuy),
  kidNoPurchaseHtml: boardSheetHtml(kidNoPurchase),
  compareHtml: boardSheetHtml(v3.views.compare),
  compareLinkedCopyHtml: boardSheetHtml(compareLinkedCopy),
  contactHtml: boardSheetHtml(v3.views.contact),
  listHtml: boardSheetHtml(v3.views.list),
  canAllFalseHtml: boardSheetHtml(canAllFalse),
  pollLook1Html: boardPollHtml(v3.views.options.options[0], v3.views.options),
  pollLook3Html: boardPollHtml(v3.views.options.options[2], v3.views.options),
  keepKeptHtml: boardKeepToggleHtml(v3.views.options.options[0].items[1], v3.views.options),
  keepOpenHtml: boardKeepToggleHtml(v3.views.options.options[0].items[0], v3.views.options),
  keepDisabledHtml: boardKeepToggleHtml(v3.views.options.options[0].items[1], canAllFalse),
  trayOptionsHtml: boardTrayHtml(v3.views.options),
  trayCompareHtml: boardTrayHtml(v3.views.compare),
  trayListHtml: boardTrayHtml(v3.views.list),
  searchSamplesHtml,
  newRoundActiveIdx: boardInitialActiveIndex(v3.views.options, prevRound0, 'o1', 0),
  sameRoundPreserveIdx: boardInitialActiveIndex(v3.views.options, v3.views.options, 'o2', 1),
};
console.log(JSON.stringify(out));
"""

V3_JSDOM_INSPECT = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [,, inputPath] = process.argv;
const inputs = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
const out = {};
for (const [key, html] of Object.entries(inputs)) {
  const dom = new JSDOM('<!doctype html><body>' + html + '</body>');
  const doc = dom.window.document;
  const inlineHandlers = [];
  for (const el of Array.from(doc.querySelectorAll('*'))) {
    for (const attr of Array.from(el.attributes)) {
      if (/^on/i.test(attr.name)) inlineHandlers.push(el.tagName + ':' + attr.name);
    }
  }
  const screens = Array.from(doc.querySelectorAll('[data-board-screen]')).map(s => ({
    optionId: s.getAttribute('data-option-id'),
    text: s.textContent,
    pollText: s.querySelector('[data-board-poll]') ? s.querySelector('[data-board-poll]').textContent.trim() : null,
    roundNoteText: s.querySelector('[data-board-round-note]') ? s.querySelector('[data-board-round-note]').textContent.trim() : null,
    reacts: Array.from(s.querySelectorAll('[data-board-react]')).map(b => ({
      kind: b.getAttribute('data-board-react'),
      optionId: b.getAttribute('data-option-id'),
      pressed: b.getAttribute('aria-pressed'),
      text: b.textContent.trim(),
    })),
    keeps: Array.from(s.querySelectorAll('[data-board-keep]')).map(b => ({
      itemId: b.getAttribute('data-board-item-id'),
      pressed: b.getAttribute('aria-pressed'),
      text: b.textContent.trim(),
    })),
    moreLike: Array.from(s.querySelectorAll('[data-board-more-like]')).map(b => ({
      optionId: b.getAttribute('data-option-id'),
      disabled: b.disabled,
      text: b.textContent.trim(),
    })),
    buys: Array.from(s.querySelectorAll('[data-board-buy]')).map(b => ({
      optionId: b.getAttribute('data-option-id'),
      text: b.textContent.trim(),
    })),
    boughtText: s.querySelector('[data-board-bought]') ? s.querySelector('[data-board-bought]').textContent.trim() : null,
  }));
  const droppedFold = doc.querySelector('[data-board-dropped-fold]');
  const trayTiles = Array.from(doc.querySelectorAll('[data-board-tray-item]')).map(t => ({
    itemId: t.getAttribute('data-board-tray-item'),
    text: t.textContent.trim(),
  }));
  const findMoreBtn = doc.querySelector('[data-board-find-more]');
  const findMoreNoteBtn = doc.querySelector('[data-board-find-more-note]');
  const searchOff = doc.querySelector('[data-board-search-off]');
  const searchOffLink = searchOff ? searchOff.querySelector('a[href]') : null;
  const menuBtn = doc.querySelector('[data-board-menu]');
  const copyBtn = doc.querySelector('[data-board-copy]');
  const combineBtns = Array.from(doc.querySelectorAll('[data-board-combine]')).map(b => ({
    targetId: b.getAttribute('data-target-id'),
    targetTitle: b.getAttribute('data-target-title'),
    text: b.textContent.trim(),
  }));
  const copiedFromEl = doc.querySelector('[data-board-copied-from]');
  const copiedFromOpen = copiedFromEl ? (copiedFromEl.matches('[data-board-open]') ? copiedFromEl : copiedFromEl.querySelector('[data-board-open]')) : null;
  const controlAttrs = [
    'data-board-react', 'data-board-keep', 'data-board-unkeep', 'data-board-restore',
    'data-board-find-more', 'data-board-find-more-note', 'data-board-more-like',
    'data-board-menu', 'data-board-copy', 'data-board-combine', 'data-board-buy',
  ];
  const presentControls = controlAttrs.filter(a => !!doc.querySelector('[' + a + ']'));
  out[key] = {
    text: doc.body.textContent,
    scripts: doc.querySelectorAll('script').length,
    inlineHandlers,
    screens,
    droppedSummary: droppedFold && droppedFold.querySelector('summary') ? droppedFold.querySelector('summary').textContent.trim() : null,
    droppedText: droppedFold ? droppedFold.textContent : null,
    restores: Array.from(doc.querySelectorAll('[data-board-restore]')).map(b => ({
      optionId: b.getAttribute('data-option-id'),
      text: b.textContent.trim(),
    })),
    trayTiles,
    findMore: findMoreBtn ? {
      state: findMoreBtn.getAttribute('data-search-state'),
      disabled: findMoreBtn.disabled,
      text: findMoreBtn.textContent.trim(),
    } : null,
    findMoreNote: findMoreNoteBtn ? {
      disabled: findMoreNoteBtn.disabled,
      text: findMoreNoteBtn.textContent.trim(),
    } : null,
    searchOff: searchOff ? {
      text: searchOff.textContent.trim(),
      href: searchOffLink ? searchOffLink.getAttribute('href') : null,
    } : null,
    hasMenu: !!menuBtn,
    copyText: copyBtn ? copyBtn.textContent.trim() : null,
    combineBtns,
    copiedFrom: copiedFromEl ? {
      text: copiedFromEl.textContent.trim(),
      isLink: !!copiedFromOpen,
      projectId: copiedFromOpen ? copiedFromOpen.getAttribute('data-project-id') : null,
      boardId: copiedFromOpen ? copiedFromOpen.getAttribute('data-board-id') : null,
    } : null,
    presentControls,
    keeps: Array.from(doc.querySelectorAll('[data-board-keep]')).map(b => ({
      itemId: b.getAttribute('data-board-item-id'),
      pressed: b.getAttribute('aria-pressed'),
      text: b.textContent.trim(),
    })),
  };
}
console.log(JSON.stringify(out));
"""

_V3_CACHE = {}


def _run_v3():
    if 'v' in _V3_CACHE:
        return _V3_CACHE['v']
    src = pure_source('board_sheet.js', V3_PURE_WANTED)
    script = src + '\n' + (V3_PROBE % {'v3': json.dumps(FIXTURE_V3)})
    raw = run_node(script)
    if raw is None:
        _V3_CACHE['v'] = None
        return None
    node = shutil.which('node')
    html_map = {k: v for k, v in raw.items() if isinstance(v, str)}
    for st, h in raw['searchSamplesHtml'].items():
        html_map['search_' + st] = h
    inp = os.path.join(SCRATCH, 'v3_inspect_in.json')
    js = os.path.join(SCRATCH, 'v3_inspect.js')
    with open(inp, 'w', encoding='utf-8') as f:
        json.dump(html_map, f)
    with open(js, 'w', encoding='utf-8') as f:
        f.write(V3_JSDOM_INSPECT)
    proc = subprocess.run([node, js, inp], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"v3 jsdom inspect failed:\n{proc.stderr[-1500:]}")
    _V3_CACHE['v'] = {'raw': raw, 'dom': json.loads(proc.stdout.strip().splitlines()[-1])}
    return _V3_CACHE['v']


V3_RUNTIME_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM } = require('jsdom');
const [,, tplPath, jsPath, fixturePath] = process.argv;
const fixture = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));
const tplRaw = fs.readFileSync(tplPath, 'utf8')
  .replace(/<script[^>]*src=[^>]*><\/script>/gi, '')
  .replace(/\{#[\s\S]*?#\}/g, '')
  .replace(/\{%[\s\S]*?%\}/g, '')
  .replace(/\{\{[\s\S]*?\}\}/g, '');
const jsSrc = fs.readFileSync(jsPath, 'utf8');
const clone = x => JSON.parse(JSON.stringify(x));
const flush = (ms) => new Promise(r => setTimeout(r, ms || 30));

async function runRuntime() {
  const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
    url: 'http://localhost/app',
    runScripts: 'outside-only',
  });
  const w = dom.window;
  w.chfBase = '../';
  const calls = [];
  const alerts = [];
  const confirms = [];
  const inputs = [];
  let confirmAnswer = true;
  let inputAnswer = 'cheaper shoes';
  let nextMode = 'normal';

  w.showGlobalAlert = (msg) => { alerts.push(String(msg)); };
  w.promptConfirm = async (title, msg) => { confirms.push({ title: String(title || ''), msg: String(msg || '') }); return confirmAnswer; };
  w.promptInput = async (title, msg) => { inputs.push({ title: String(title || ''), msg: String(msg || '') }); return inputAnswer; };

  let currentView = clone(fixture.views.options_parent);
  currentView.purchase = null;

  w.fetch = async (url, init) => {
    const method = (init && init.method) || 'GET';
    const body = init && init.body ? JSON.parse(init.body) : null;
    calls.push({ method, url: String(url), body });
    if (method === 'GET' && String(url).includes('/boards/b2a7d1e2f3a4b5c6d7e8f90a1b2c3d4e')) {
      const target = clone(fixture.views.options_parent);
      target.id = 'b2a7d1e2f3a4b5c6d7e8f90a1b2c3d4e';
      target.title = 'Concert shoes';
      target.version = 3;
      return { ok: true, status: 200, json: async () => target };
    }
    if (method === 'GET') {
      return { ok: true, status: 200, json: async () => clone(currentView) };
    }
    if (nextMode === '409') {
      nextMode = 'normal';
      const fresh = clone(currentView);
      fresh.version = 99;
      fresh.title = 'Concert outfit (fresh)';
      currentView = fresh;
      return { ok: false, status: 409, json: async () => ({ message: 'The board changed; look again.', board: clone(fresh) }) };
    }
    if (String(url).endsWith('/react')) {
      const next = clone(currentView);
      next.version += 1;
      next.options[0].mine = body.reaction;
      next.options[0].poll.like = body.reaction === 'like' ? ['Avery', 'Sam'] : ['Avery'];
      currentView = next;
      return { ok: true, status: 200, json: async () => ({ status: 'success', board: clone(next) }) };
    }
    if (String(url).endsWith('/find_more')) {
      const next = clone(currentView);
      next.version += 1;
      if (next.search.state === 'over_child') {
        next.search = clone(fixture.search_samples.asked);
        currentView = next;
        return { ok: true, status: 'asked', json: async () => ({ status: 'asked', board: clone(next) }) };
      }
      if (nextMode === 'new_round') {
        nextMode = 'normal';
        const rIdx = next.rounds.length;
        next.rounds.push({ index: rIdx, note: body.note || 'new', started_at: 1795009999, by_name: 'Sam', live: false });
        const oNew = clone(next.options[0]);
        oNew.id = 'o_new';
        oNew.title = 'Look 6 (round 2)';
        oNew.round = rIdx;
        oNew.dropped = false;
        next.options.push(oNew);
      } else {
        next.search = clone(fixture.search_samples.live);
      }
      currentView = next;
      return { ok: true, status: 200, json: async () => ({ status: 'success', board: clone(next) }) };
    }
    if (String(url).endsWith('/buy')) {
      const next = clone(currentView);
      next.version += 1;
      next.purchase = { option_id: body.option_id, by_name: 'Sam', at: 1795008000 };
      currentView = next;
      return { ok: true, status: 200, json: async () => ({ status: 'success', board: clone(next) }) };
    }
    if (String(url).endsWith('/copy')) {
      const copied = clone(fixture.views.compare);
      copied.id = 'copy_board_1';
      copied.title = 'Concert outfit (copy)';
      return { ok: true, status: 200, json: async () => ({ status: 'success', board: copied }) };
    }
    if (String(url).endsWith('/combine')) {
      const combined = clone(currentView);
      combined.id = 'b2a7d1e2f3a4b5c6d7e8f90a1b2c3d4e';
      combined.title = 'Concert shoes';
      combined.version = 4;
      return { ok: true, status: 200, json: async () => ({ status: 'success', board: combined, left_behind: [] }) };
    }
    return { ok: true, status: 200, json: async () => ({ status: 'success', board: clone(currentView) }) };
  };

  const vmc = dom.getInternalVMContext();
  new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);

  const pid = currentView.project_id;
  const bid = currentView.id;
  await w.openBoardSheet(pid, bid);

  // 1. Tap Like (toggle off since mine === 'like') -> 1 POST, 0 extra GETs
  const callsBeforeLike = calls.length;
  w.document.querySelector('[data-board-screen="0"] [data-board-react="like"]').click();
  await flush(40);
  const likeCalls = calls.slice(callsBeforeLike);
  const likePressedAfter = w.document.querySelector('[data-board-screen="0"] [data-board-react="like"]').getAttribute('aria-pressed');

  // 2. 409 stale -> re-renders fresh board and calls showGlobalAlert(STALE)
  nextMode = '409';
  w.document.querySelector('[data-board-screen="0"] [data-board-react="like"]').click();
  await flush(40);
  const titleAfter409 = w.document.querySelector('.chf-board-title').textContent;
  const alertsAfter409 = alerts.slice();

  // 3. Find more (over_adult) -> promptConfirm(FIND_MORE_CONFIRM), then POST with over_limit: true, new round auto-jumps
  nextMode = 'new_round';
  const callsBeforeFind = calls.length;
  w.document.querySelector('[data-board-find-more]').click();
  await flush(40);
  const findAdultCalls = calls.slice(callsBeforeFind);
  const activeAfterNewRound = w.document.querySelector('[data-board-sheet]').getAttribute('data-active-index');
  const activeOptionIdAfterNewRound = w.document.querySelectorAll('[data-board-screen]')[Number(activeAfterNewRound)].getAttribute('data-option-id');

  // 4. Add a note -> promptInput then POST with note
  currentView.search = clone(fixture.search_samples.room);
  await w.openBoardSheet(pid, bid);
  const callsBeforeNote = calls.length;
  w.document.querySelector('[data-board-find-more-note]').click();
  await flush(40);
  const noteCalls = calls.slice(callsBeforeNote);

  // 5. over_child -> POST without confirm, server answers status: 'asked' -> button disabled "Asked a parent"
  currentView.search = clone(fixture.search_samples.over_child);
  await w.openBoardSheet(pid, bid);
  const confirmsBeforeChild = confirms.length;
  w.document.querySelector('[data-board-find-more]').click();
  await flush(40);
  const childFindBtn = w.document.querySelector('[data-board-find-more]');
  const childResult = {
    confirmsAdded: confirms.length - confirmsBeforeChild,
    disabled: childFindBtn.disabled,
    text: childFindBtn.textContent.trim(),
  };

  // 6. Buy this look -> POST buy -> Chosen to buy shown, Buy buttons gone
  currentView.purchase = null;
  await w.openBoardSheet(pid, bid);
  const callsBeforeBuy = calls.length;
  w.document.querySelector('[data-board-screen="0"] [data-board-buy]').click();
  await flush(40);
  const buyCalls = calls.slice(callsBeforeBuy);
  const buyCountAfter = w.document.querySelectorAll('[data-board-buy]').length;
  const boughtTextAfter = w.document.querySelector('[data-board-bought]') ? w.document.querySelector('[data-board-bought]').textContent.trim() : null;

  // 7. Combine via menu -> promptConfirm naming both boards -> opens target board
  w.document.querySelector('[data-board-menu]').click();
  const confirmsBeforeCombine = confirms.length;
  const callsBeforeCombine = calls.length;
  w.document.querySelector('[data-board-combine]').click();
  await flush(60);
  const combineConfirm = confirms[confirmsBeforeCombine] || null;
  const combineCalls = calls.slice(callsBeforeCombine);
  const titleAfterCombine = w.document.querySelector('.chf-board-title').textContent;

  // 8. Copy via menu -> opens copied board
  currentView = clone(fixture.views.options_parent);
  await w.openBoardSheet(pid, bid);
  w.document.querySelector('[data-board-menu]').click();
  const callsBeforeCopy = calls.length;
  w.document.querySelector('[data-board-copy]').click();
  await flush(40);
  const copyCalls = calls.slice(callsBeforeCopy);
  const titleAfterCopy = w.document.querySelector('.chf-board-title').textContent;

  w.close();
  return {
    likeCalls, likePressedAfter,
    titleAfter409, alertsAfter409,
    findAdultCalls, confirmForOverAdult: confirms[0] || null,
    activeAfterNewRound, activeOptionIdAfterNewRound,
    noteCalls, inputs,
    childResult,
    buyCalls, buyCountAfter, boughtTextAfter,
    combineConfirm, combineCalls, titleAfterCombine,
    copyCalls, titleAfterCopy,
  };
}

runRuntime().then(out => console.log(JSON.stringify(out))).catch(e => { console.error(e && e.stack || e); process.exit(1); });
"""

_V3_RT_CACHE = {}


def _run_v3_runtime():
    if 'v' in _V3_RT_CACHE:
        return _V3_RT_CACHE['v']
    node = shutil.which('node')
    if not node:
        _V3_RT_CACHE['v'] = None
        return None
    tpl_path = os.path.join(TEMPLATES, 'components', 'board_sheet.html')
    js_path = os.path.join(STATIC, 'board_sheet.js')
    script = os.path.join(SCRATCH, 'v3_runtime.js')
    with open(script, 'w', encoding='utf-8') as f:
        f.write(V3_RUNTIME_HARNESS)
    proc = subprocess.run([node, script, tpl_path, js_path, FIXTURE_V3_PATH],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"v3 runtime failed:\n{proc.stderr[-1500:]}")
    _V3_RT_CACHE['v'] = json.loads(proc.stdout.strip().splitlines()[-1])
    return _V3_RT_CACHE['v']


def scenario_v3_poll_and_reactions():
    v3 = _run_v3()
    if v3 is None:
        return
    kid = v3['dom']['kidHtml']
    s0 = kid['screens'][0]
    check(s0['optionId'] == 'o1', f"first active screen should be o1: {s0['optionId']}")
    check(s0['pollText'] == f'{C.POLL_MARK} Avery{C.SEPARATOR}{C.POLL_MARK} Sam',
          f"poll line mismatch: {s0['pollText']!r}")
    reacts = {r['kind']: r for r in s0['reacts']}
    check(set(reacts) == {'like', 'drop'}, f"expected like and drop buttons: {s0['reacts']}")
    check(reacts['like']['pressed'] == 'true' and reacts['like']['optionId'] == 'o1', f"like state: {reacts['like']}")
    check(reacts['drop']['pressed'] == 'false' and reacts['drop']['optionId'] == 'o1', f"drop state: {reacts['drop']}")
    # Drops must not be listed in poll_line
    poll3 = v3['dom']['pollLook3Html']
    check("Zo'e" not in poll3['text'], f"drops must not appear in poll line: {poll3['text']!r}")


def scenario_v3_keep_and_tray():
    v3 = _run_v3()
    if v3 is None:
        return
    kid = v3['dom']['kidHtml']
    # Kept items i2 and i3 are pressed on EVERY option where they appear (Look 1, Look 4, Look 5)
    by_opt = {s['optionId']: s for s in kid['screens']}
    for oid in ('o1', 'o4', 'o5'):
        keeps = {k['itemId']: k for k in by_opt[oid]['keeps']}
        check(keeps['i2']['pressed'] == 'true' and keeps['i2']['text'] == C.KEPT_LABEL, f"{oid} i2 kept: {keeps['i2']}")
        check(keeps['i3']['pressed'] == 'true' and keeps['i3']['text'] == C.KEPT_LABEL, f"{oid} i3 kept: {keeps['i3']}")
    o1_i1 = {k['itemId']: k for k in by_opt['o1']['keeps']}['i1']
    check(o1_i1['pressed'] == 'false' and o1_i1['text'] == C.KEEP_LABEL, f"o1 i1 unkept: {o1_i1}")
    # Tray shows each kept item ONCE
    tray_ids = [t['itemId'] for t in kid['trayTiles']]
    check(tray_ids == ['i2', 'i3'], f"tray must show kept items once in slot order: {tray_ids}")
    # Compare shortlist shows 2 kept items in tray and Keep toggles in compare table
    cmp_ = v3['dom']['compareHtml']
    check([t['itemId'] for t in cmp_['trayTiles']] == ['i1', 'i3'], f"compare tray shortlist: {cmp_['trayTiles']}")
    cmp_keeps = {k['itemId']: k['pressed'] for k in cmp_['keeps']}
    check(cmp_keeps == {'i1': 'true', 'i2': 'false', 'i3': 'true'}, f"compare keep toggles: {cmp_keeps}")
    # List shortlist shows 1 kept item
    lst = v3['dom']['listHtml']
    check([t['itemId'] for t in lst['trayTiles']] == ['i1'], f"list tray shortlist: {lst['trayTiles']}")
    # Keep toggle empty when can.keep is false
    check(v3['raw']['keepDisabledHtml'] == '', f"keep toggle must be empty when can.keep is false: {v3['raw']['keepDisabledHtml']!r}")


def scenario_v3_dropped_fold_and_restore():
    v3 = _run_v3()
    if v3 is None:
        return
    kid = v3['dom']['kidHtml']
    screen_ids = [s['optionId'] for s in kid['screens']]
    check(screen_ids == ['o1', 'o2', 'o4', 'o5'], f"dropped o3 must be excluded from swipe screens: {screen_ids}")
    check(kid['droppedSummary'] == C.DROPPED_FOLD.format(n=1), f"dropped fold summary: {kid['droppedSummary']!r}")
    check(len(kid['restores']) == 1 and kid['restores'][0] == {'optionId': 'o3', 'text': C.BRING_BACK},
          f"restore button: {kid['restores']}")


def scenario_v3_find_more_all_six_states():
    v3 = _run_v3()
    if v3 is None:
        return
    for st in ('room', 'over_child', 'over_adult', 'asked', 'live'):
        d = v3['dom']['search_' + st]
        fm = d['findMore']
        check(fm is not None and fm['text'] == C.SEARCH_LABELS[st], f"state {st} label mismatch: {fm}")
        want_disabled = st in ('asked', 'live')
        check(fm['disabled'] is want_disabled, f"state {st} disabled={fm['disabled']}, want {want_disabled}")
        check(d['findMoreNote'] is not None and d['findMoreNote']['text'] == C.ADD_NOTE, f"state {st} add note button missing: {d['findMoreNote']}")
        check(d['findMoreNote']['disabled'] is want_disabled, f"state {st} add note disabled mismatch")
    off = v3['dom']['search_off']
    check(off['findMore'] is None, f"off state must draw no button: {off}")
    check(off['searchOff'] is not None and 'Missions are turned off.' in off['searchOff']['text'], f"off parent note missing: {off}")
    check(off['searchOff']['href'] is None,
          f"off link must not render outside admin (CHF_BOARD_ADMIN unset): {off['searchOff']}")
    off_child = v3['dom']['search_off_child']
    check(off_child['findMore'] is None and off_child['searchOff'] is None, f"off child must draw nothing: {off_child}")
    # More like this on active options
    kid_s0 = v3['dom']['kidHtml']['screens'][0]
    check(len(kid_s0['moreLike']) == 1 and kid_s0['moreLike'][0] == {'optionId': 'o1', 'disabled': False, 'text': C.MORE_LIKE_THIS},
          f"more like this on option: {kid_s0['moreLike']}")


def scenario_v3_menu_copy_combine_and_copied_from():
    v3 = _run_v3()
    if v3 is None:
        return
    kid = v3['dom']['kidHtml']
    check(kid['hasMenu'] is True, "menu drawn when copy/combine allowed")
    check(kid['copyText'] == C.COPY_LABEL, f"copy menu item: {kid['copyText']!r}")
    check(len(kid['combineBtns']) == 1 and kid['combineBtns'][0]['targetId'] == 'b2a7d1e2f3a4b5c6d7e8f90a1b2c3d4e'
          and kid['combineBtns'][0]['targetTitle'] == 'Concert shoes', f"combine menu items: {kid['combineBtns']}")
    check(C.COMBINE_LABEL in kid['text'], "Combine with… label present in menu")
    # Compare private copy: no menu, plain text Copied from
    cmp_ = v3['dom']['compareHtml']
    check(cmp_['hasMenu'] is False and cmp_['copyText'] is None and not cmp_['combineBtns'], f"private copy has no menu: {cmp_}")
    check(cmp_['copiedFrom'] == {'text': C.COPIED_FROM.format(title='Summer day camps'), 'isLink': False, 'projectId': None, 'boardId': None},
          f"copied_from with null ids must be plain text: {cmp_['copiedFrom']}")
    # Copied from with ids: link/button
    linked = v3['dom']['compareLinkedCopyHtml']
    check(linked['copiedFrom'] == {
        'text': C.COPIED_FROM.format(title='Summer day camps'),
        'isLink': True,
        'projectId': '0f1e2d3c4b5a69788796a5b4c3d2e1f0',
        'boardId': 'c0a1e2f3a4b5c6d7e8f90a1b2c3d4e5f',
    }, f"copied_from with ids must be a link: {linked['copiedFrom']}")


def scenario_v3_buy_and_chosen_state():
    v3 = _run_v3()
    if v3 is None:
        return
    # Parent, multi-slot, no purchase yet -> Buy this look on each active option
    p_open = v3['dom']['parentNoPurchaseHtml']
    check(all(len(s['buys']) == 1 and s['buys'][0]['text'] == C.BUY_LOOK for s in p_open['screens']),
          f"parent multi-slot should show BUY_LOOK on every active option: {[s['buys'] for s in p_open['screens']]}")
    # Parent, one-slot, no purchase yet -> Buy this
    p_one = v3['dom']['parentOneSlotBuyHtml']
    check(all(len(s['buys']) == 1 and s['buys'][0]['text'] == C.BUY_ONE for s in p_one['screens']),
          f"parent single-slot should show BUY_ONE: {[s['buys'] for s in p_one['screens']]}")
    # After purchase is set -> Buy gone on every option, Chosen to buy on option o1
    p_bought = v3['dom']['parentHtml']
    check(all(len(s['buys']) == 0 for s in p_bought['screens']),
          f"buy buttons must vanish after purchase: {[s['buys'] for s in p_bought['screens']]}")
    check(p_bought['screens'][0]['boughtText'] and C.BOUGHT_LABEL in p_bought['screens'][0]['boughtText'],
          f"chosen option must show BOUGHT_LABEL: {p_bought['screens'][0]['boughtText']!r}")
    check(all(s['boughtText'] is None for s in p_bought['screens'][1:]), "only chosen option shows BOUGHT_LABEL")
    # Kid with no purchase -> no Buy button
    k_open = v3['dom']['kidNoPurchaseHtml']
    check(all(len(s['buys']) == 0 for s in k_open['screens']), "kid never sees Buy buttons")


def scenario_v3_hostile_strings_escaped():
    v3 = _run_v3()
    if v3 is None:
        return
    kid = v3['dom']['kidHtml']
    raw = v3['raw']['kidHtml']
    check(kid['scripts'] == 0, f"no <script> in v3 sheet: {kid['scripts']}")
    check(not kid['inlineHandlers'], f"no inline handlers in v3 sheet: {kid['inlineHandlers']}")
    check('&#39;' in raw, "single quotes escaped in v3 sheet")
    # Round 1 hostile note rendered as literal text
    o4 = [s for s in kid['screens'] if s['optionId'] == 'o4'][0]
    check(o4['roundNoteText'] and 'dress <img src=x onerror=alert(1)> "options" it\'s' in o4['roundNoteText'],
          f"hostile round note must render as literal text: {o4['roundNoteText']!r}")
    # Dropped o3 hostile title/note/store rendered as literal text inside dropped fold
    check("Look \"3\" <script>x</script> it's" in (kid['droppedText'] or ''),
          f"dropped hostile title missing: {kid['droppedText']!r}")
    check('<img src=x onerror=alert(1)>' in (kid['droppedText'] or ''),
          f"dropped hostile note missing: {kid['droppedText']!r}")


def scenario_no_control_without_can():
    v3 = _run_v3()
    if v3 is None:
        return
    d = v3['dom']['canAllFalseHtml']
    check(not d['presentControls'], f"drew controls when every can flag is false: {d['presentControls']}")


def scenario_v3_copy_matches_contract_constants():
    v3 = _run_v3()
    if v3 is None:
        return
    cp = v3['raw']['copy']
    check(cp['SEARCH_LABELS'] == C.SEARCH_LABELS, f"SEARCH_LABELS drift: {cp['SEARCH_LABELS']} vs {C.SEARCH_LABELS}")
    for key in ('FIND_MORE_CONFIRM', 'DROPPED_FOLD', 'BRING_BACK', 'LIKE_LABEL', 'DROP_LABEL',
                'KEEP_LABEL', 'KEPT_LABEL', 'MORE_LIKE_THIS', 'ADD_NOTE', 'COPY_LABEL',
                'COPIED_FROM', 'COMBINE_LABEL', 'COMBINE_CONFIRM', 'BUY_LOOK', 'BUY_ONE',
                'BOUGHT_LABEL', 'OPEN_AT', 'SEARCHED_ON_GOOGLE', 'STALE', 'POLL_MARK',
                'FOOTER_SANDBOX', 'FOOTER_BASE',
                'ASK_BUY', 'ASKED_BUY', 'REMOVE', 'SEARCH_LABEL_MONTH', 'FIND_MORE_CONFIRM_MONTH'):
        want = getattr(C, key)
        check(cp.get(key) == want, f"BOARD_COPY.{key} drift: got {cp.get(key)!r}, want {want!r}")
    v4 = _run_v4()
    if v4 is not None:
        dom = v4['dom']
        check(C.BUY_LOOK in dom['tray_complete_parent']['text'], f"rendered complete_parent missing BUY_LOOK ({C.BUY_LOOK!r})")
        check(C.ASK_BUY in dom['tray_complete_child']['text'], f"rendered complete_child missing ASK_BUY ({C.ASK_BUY!r})")
        check(C.ASKED_BUY in dom['tray_asked_buy_child']['text'], f"rendered asked_buy_child missing ASKED_BUY ({C.ASKED_BUY!r})")
        check(C.REMOVE in dom['viewerKept']['text'], f"rendered kept viewer missing REMOVE ({C.REMOVE!r})")
        check(C.SEARCH_LABEL_MONTH in dom['searchOverMonth']['text'], f"rendered month search missing SEARCH_LABEL_MONTH ({C.SEARCH_LABEL_MONTH!r})")
        check(C.SEARCH_OFF in dom['tray_blocked_parent']['text'], f"rendered blocked tray missing SEARCH_OFF ({C.SEARCH_OFF!r})")
        check(C.TRAY_MIXED in dom['tray_mixed_parent']['text'], f"rendered mixed tray missing TRAY_MIXED ({C.TRAY_MIXED!r})")
        check(v4['raw']['confirmMonthText'] == C.FIND_MORE_CONFIRM_MONTH,
              f"month confirm text drift: {v4['raw']['confirmMonthText']!r} vs {C.FIND_MORE_CONFIRM_MONTH!r}")


def scenario_v3_cards_and_step_link():
    cards = _run_cards()
    if cards is not None:
        r = cards['v3_card_round']
        check('error' not in r, r.get('error'))
        check('2 kept' in r['text'], f"v3 round card kept count: {r['text']}")
        check('2 more looks around your kept tights and heels 2"' in r['text'], f"v3 round card note: {r['text']}")
        cb = cards['v3_card_combined']
        check('error' not in cb, cb.get('error'))
        check(C.COMBINED_INTO.format(title='Concert outfit') in cb['text'], f"v3 combined card note: {cb['text']}")
    proj_src = read(TEMPLATES, 'components', 'projects_page.html')
    check('data-step-link' in proj_src and 'noopener noreferrer' in proj_src and 'r.link' in proj_src,
          "projects_page.html must render r.link on step rows with rel=noopener noreferrer")


def scenario_409_rerenders_and_alerts():
    v3 = _run_v3()
    if v3 is not None:
        check(v3['raw']['newRoundActiveIdx'] == 2,
              f"new round (o4 at active index 2) must open on first option of newest round, got {v3['raw']['newRoundActiveIdx']}")
        check(v3['raw']['sameRoundPreserveIdx'] == 1,
              f"same round must preserve current option index 1, got {v3['raw']['sameRoundPreserveIdx']}")
    rt = _run_v3_runtime()
    if rt is None:
        return
    # 1. Like sends 1 POST with version, 0 extra GETs
    check(len(rt['likeCalls']) == 1 and rt['likeCalls'][0]['method'] == 'POST'
          and rt['likeCalls'][0]['url'].startswith('../api/projects/')
          and rt['likeCalls'][0]['url'].endswith('/react')
          and rt['likeCalls'][0]['body'] == {'option_id': 'o1', 'reaction': None, 'version': 7},
          f"react write: {rt['likeCalls']}")
    check(rt['likePressedAfter'] == 'false', f"like toggle off state: {rt['likePressedAfter']}")
    # 2. 409 re-renders fresh board and alerts STALE
    check(rt['titleAfter409'] == 'Concert outfit (fresh)', f"409 must re-render fresh board: {rt['titleAfter409']!r}")
    check(C.STALE in rt['alertsAfter409'], f"409 must call showGlobalAlert(STALE): {rt['alertsAfter409']}")
    # 3. over_adult confirms FIND_MORE_CONFIRM then posts with over_limit: true, and new round jumps to o_new
    check(rt['confirmForOverAdult'] and C.FIND_MORE_CONFIRM.format(n=6) in rt['confirmForOverAdult']['msg'],
          f"over_adult confirm copy: {rt['confirmForOverAdult']}")
    check(len(rt['findAdultCalls']) == 1 and rt['findAdultCalls'][0]['body'].get('over_limit') is True
          and rt['findAdultCalls'][0]['body'].get('version') == 99,
          f"over_adult find_more write: {rt['findAdultCalls']}")
    check(rt['activeOptionIdAfterNewRound'] == 'o_new',
          f"new round refresh must jump to newest round option o_new: {rt['activeOptionIdAfterNewRound']}")
    # 4. Add a note calls promptInput and sends note
    check(len(rt['noteCalls']) == 1 and rt['noteCalls'][0]['body'].get('note') == 'cheaper shoes',
          f"add note find_more write: {rt['noteCalls']}")
    # 5. over_child posts without confirm and turns button into disabled "Asked a parent"
    check(rt['childResult']['confirmsAdded'] == 0 and rt['childResult']['disabled'] is True
          and rt['childResult']['text'] == C.SEARCH_LABELS['asked'],
          f"over_child flow: {rt['childResult']}")
    # 6. Buy posts and shows Chosen to buy with Buy buttons gone
    check(len(rt['buyCalls']) == 1 and rt['buyCalls'][0]['url'].endswith('/buy')
          and rt['buyCountAfter'] == 0 and C.BOUGHT_LABEL in (rt['boughtTextAfter'] or ''),
          f"buy flow: calls={rt['buyCalls']} count={rt['buyCountAfter']} text={rt['boughtTextAfter']!r}")
    # 7. Combine confirms naming both boards and opens target board
    want_combine_msg = C.COMBINE_CONFIRM.format(source='Concert outfit (fresh)', target='Concert shoes')
    check(rt['combineConfirm'] and want_combine_msg in rt['combineConfirm']['msg'],
          f"combine confirm copy: {rt['combineConfirm']} vs {want_combine_msg!r}")
    check(any(c['method'] == 'POST' and c['url'].endswith('/combine') for c in rt['combineCalls']),
          f"combine POST missing: {rt['combineCalls']}")
    check(rt['titleAfterCombine'] == 'Concert shoes', f"combine must open target board: {rt['titleAfterCombine']!r}")
    # 8. Copy posts and opens copied board
    check(len(rt['copyCalls']) == 1 and rt['copyCalls'][0]['url'].endswith('/copy'), f"copy POST: {rt['copyCalls']}")
    check(rt['titleAfterCopy'] == 'Concert outfit (copy)', f"copy must open new board: {rt['titleAfterCopy']!r}")


# --- Task 7: Photo viewer, search footer fix, hero item ids -----------------

T7_PURE_WANTED = [
    'BOARD_COPY',
    'boardHeroHtml',
    'boardSearchFootersHtml',
    'boardPhotoViewerHtml',
    'boardSheetHtml',
]

T7_PROBE = r"""
const v3 = %(v3)s;
const clone = x => JSON.parse(JSON.stringify(x));
const noCanView = clone(v3.views.options);
for (const k of Object.keys(noCanView.can)) noCanView.can[k] = false;

const searchItemOpt = clone(v3.views.options.options[1]);
const hostileOpt = clone(v3.views.options.options[2]);

const out = {
  heroLook1: boardHeroHtml(v3.views.options.options[0]),
  heroLook2: boardHeroHtml(v3.views.options.options[1]),
  footersV3: boardSearchFootersHtml(v3.views.options),
  footersEmpty: boardSearchFootersHtml(v3.views.compare),
  viewerLook1Item1: boardPhotoViewerHtml(v3.views.options.options[0], 'i1', v3.views.options),
  viewerLook1Item2: boardPhotoViewerHtml(v3.views.options.options[0], 'i2', v3.views.options),
  viewerNoKeep: boardPhotoViewerHtml(v3.views.options.options[0], 'i1', noCanView),
  viewerSearchPrice: boardPhotoViewerHtml(searchItemOpt, 'i7', v3.views.options),
  viewerHostile: boardPhotoViewerHtml(hostileOpt, 'i8', v3.views.options),
};
console.log(JSON.stringify(out));
"""

T7_INSPECT = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [,, inputPath] = process.argv;
const inputs = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
const out = {};
for (const [key, html] of Object.entries(inputs)) {
  const dom = new JSDOM('<!doctype html><body>' + html + '</body>');
  const doc = dom.window.document;
  const inlineHandlers = [];
  for (const el of Array.from(doc.querySelectorAll('*'))) {
    for (const attr of Array.from(el.attributes)) {
      if (/^on/i.test(attr.name)) inlineHandlers.push(el.tagName + ':' + attr.name);
    }
  }
  const tiles = Array.from(doc.querySelectorAll('.chf-board-hero-tile')).map(t => ({
    tag: t.tagName,
    itemId: t.getAttribute('data-board-item-id'),
    photoOpen: t.hasAttribute('data-board-photo-open'),
    imgSrc: t.querySelector('img') ? t.querySelector('img').getAttribute('src') : null,
  }));
  const iframes = Array.from(doc.querySelectorAll('iframe')).map(f => ({
    sandbox: f.getAttribute('sandbox'),
    srcdoc: f.getAttribute('srcdoc'),
  }));
  const openAt = doc.querySelector('[data-board-open-at]');
  const viewerImg = doc.querySelector('[data-board-viewer] img');
  const viewerKeep = doc.querySelector('[data-board-viewer] [data-board-keep]');
  const footerLabel = doc.querySelector('[data-board-search-footers-label]');
  out[key] = {
    text: doc.body.textContent,
    scripts: doc.querySelectorAll('script').length,
    inlineHandlers,
    tiles,
    iframes,
    footerLabel: footerLabel ? footerLabel.textContent.trim() : null,
    viewerImgSrc: viewerImg ? viewerImg.getAttribute('src') : null,
    viewerPriceText: doc.querySelector('[data-board-viewer] .chf-board-item-price')
      ? doc.querySelector('[data-board-viewer] .chf-board-item-price').textContent.trim() : null,
    openAt: openAt ? {
      href: openAt.getAttribute('href'),
      target: openAt.getAttribute('target'),
      rel: openAt.getAttribute('rel'),
      text: openAt.textContent.trim(),
    } : null,
    viewerKeep: viewerKeep ? {
      itemId: viewerKeep.getAttribute('data-board-item-id'),
      pressed: viewerKeep.getAttribute('aria-pressed'),
      text: viewerKeep.textContent.trim(),
    } : null,
  };
}
console.log(JSON.stringify(out));
"""

T7_RUNTIME_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM } = require('jsdom');
const [,, tplPath, jsPath, fixturePath] = process.argv;
const fixture = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));
const tplRaw = fs.readFileSync(tplPath, 'utf8')
  .replace(/<script[^>]*src=[^>]*><\/script>/gi, '')
  .replace(/\{#[\s\S]*?#\}/g, '')
  .replace(/\{%[\s\S]*?%\}/g, '')
  .replace(/\{\{[\s\S]*?\}\}/g, '');
const jsSrc = fs.readFileSync(jsPath, 'utf8');
const clone = x => JSON.parse(JSON.stringify(x));
const flush = (ms) => new Promise(r => setTimeout(r, ms || 30));

async function runViewerRuntime() {
  const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
    url: 'http://localhost/app',
    runScripts: 'outside-only',
  });
  const w = dom.window;
  w.chfBase = '';
  const calls = [];
  let current = clone(fixture.views.options);
  w.fetch = async (url, init) => {
    const method = (init && init.method) || 'GET';
    const body = init && init.body ? JSON.parse(init.body) : null;
    calls.push({ method, url: String(url), body });
    if (method === 'POST' && String(url).endsWith('/keep')) {
      const next = clone(current);
      next.version += 1;
      if (body.keep) next.keeps.s0 = body.item_id;
      else delete next.keeps.s0;
      current = next;
      return { ok: true, status: 200, json: async () => ({ status: 'success', board: clone(next) }) };
    }
    return { ok: true, status: 200, json: async () => clone(current) };
  };
  const vmc = dom.getInternalVMContext();
  new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);

  await w.openBoardSheet(current.project_id, current.id);
  // Move to Look 2 (index 1) first to prove closing viewer returns to the SAME option
  w.boardSheetSetActive(1);
  const heroBtn = w.document.querySelector('[data-board-screen="1"] [data-board-photo-open]');
  const heroImgSrc = heroBtn.querySelector('img').getAttribute('src');
  const callsBeforeOpen = calls.length;
  heroBtn.click();
  await flush(20);
  const viewer = w.document.querySelector('[data-board-viewer]');
  const openedItemId = viewer ? viewer.getAttribute('data-viewer-item-id') : null;
  const viewerImgSrc = viewer && viewer.querySelector('img') ? viewer.querySelector('img').getAttribute('src') : null;
  const fetchesOnOpen = calls.length - callsBeforeOpen;
  const stateWhileViewerOpen = w.history.state;

  // ArrowRight steps to next photo in Look 2 (i5)
  w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
  await flush(10);
  const afterNextItemId = w.document.querySelector('[data-board-viewer]')
    ? w.document.querySelector('[data-board-viewer]').getAttribute('data-viewer-item-id') : null;

  // Escape closes ONLY the viewer, leaving board sheet open on Look 2 (index 1)
  w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
  await flush(40);
  const viewerAfterEsc = !!w.document.querySelector('[data-board-viewer]');
  const sheetHiddenAfterEsc = w.document.querySelector('[data-board-sheet]').hidden;
  const activeAfterEsc = w.document.querySelector('[data-board-sheet]').getAttribute('data-active-index');

  // Reopen viewer on Look 1, tap Keep inside viewer -> updates viewer & sheet
  w.boardSheetSetActive(0);
  w.document.querySelector('[data-board-screen="0"] [data-board-photo-open]').click();
  await flush(20);
  w.document.querySelector('[data-board-viewer] [data-board-keep]').click();
  await flush(40);
  const viewerKeepAfter = w.document.querySelector('[data-board-viewer] [data-board-keep]')
    ? w.document.querySelector('[data-board-viewer] [data-board-keep]').getAttribute('aria-pressed') : null;

  w.close();
  return {
    heroImgSrc, viewerImgSrc, openedItemId, fetchesOnOpen, stateWhileViewerOpen,
    afterNextItemId, viewerAfterEsc, sheetHiddenAfterEsc, activeAfterEsc, viewerKeepAfter,
  };
}

runViewerRuntime().then(out => console.log(JSON.stringify(out))).catch(e => { console.error(e && e.stack || e); process.exit(1); });
"""

_T7_CACHE = {}


def _run_t7():
    if 'v' in _T7_CACHE:
        return _T7_CACHE['v']
    src = pure_source('board_sheet.js', T7_PURE_WANTED)
    script = src + '\n' + (T7_PROBE % {'v3': json.dumps(FIXTURE_V3)})
    raw = run_node(script)
    if raw is None:
        _T7_CACHE['v'] = None
        return None
    node = shutil.which('node')
    inp = os.path.join(SCRATCH, 't7_inspect_in.json')
    js = os.path.join(SCRATCH, 't7_inspect.js')
    with open(inp, 'w', encoding='utf-8') as f:
        json.dump(raw, f)
    with open(js, 'w', encoding='utf-8') as f:
        f.write(T7_INSPECT)
    proc = subprocess.run([node, js, inp], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"t7 jsdom inspect failed:\n{proc.stderr[-1500:]}")
    _T7_CACHE['v'] = {'raw': raw, 'dom': json.loads(proc.stdout.strip().splitlines()[-1])}
    return _T7_CACHE['v']


def scenario_footer_sandbox_and_base_target():
    t7 = _run_t7()
    if t7 is None:
        return
    f = t7['dom']['footersV3']
    check(f['footerLabel'] == C.SEARCHED_ON_GOOGLE, f"footer label mismatch: {f['footerLabel']!r}")
    check(len(f['iframes']) == 2, f"v3 options has 2 footers: {len(f['iframes'])}")
    for idx, fr in enumerate(f['iframes']):
        tokens = (fr['sandbox'] or '').split()
        check('allow-popups' in tokens and 'allow-popups-to-escape-sandbox' in tokens,
              f"footer {idx} sandbox missing popup tokens: {fr['sandbox']!r}")
        check('allow-scripts' not in tokens and 'allow-same-origin' not in tokens,
              f"footer {idx} sandbox unsafe: {fr['sandbox']!r}")
        raw_html = FIXTURE_V3['views']['options']['search_footers'][idx]
        check(fr['srcdoc'] == C.FOOTER_BASE + raw_html,
              f"footer {idx} srcdoc must start with FOOTER_BASE + raw HTML")
    check(t7['raw']['footersEmpty'] == '', "empty search_footers renders nothing")


def scenario_hero_tiles_carry_item_ids():
    t7 = _run_t7()
    if t7 is None:
        return
    h1 = t7['dom']['heroLook1']['tiles']
    check([t['itemId'] for t in h1] == ['i1', 'i2', 'i3'], f"Look 1 hero tiles must carry item ids: {h1}")
    check(all(t['photoOpen'] and t['tag'] == 'BUTTON' for t in h1), f"imaged hero tiles must be photo-open buttons: {h1}")
    h2 = t7['dom']['heroLook2']['tiles']
    check([t['itemId'] for t in h2] == ['i4', 'i5', 'i6', 'i7'], f"Look 2 hero tiles must carry item ids: {h2}")
    check(all(t['photoOpen'] for t in h2[:3]) and not h2[3]['photoOpen'],
          f"null-image tile i7 keeps item id but does not open photo viewer: {h2}")


def scenario_photo_viewer_html_and_open_at_link():
    t7 = _run_t7()
    if t7 is None:
        return
    v1 = t7['dom']['viewerLook1Item1']
    want_img = FIXTURE_V3['views']['options']['options'][0]['items'][0]['image']
    check(v1['viewerImgSrc'] == want_img, f"viewer must reuse exact image URL: {v1['viewerImgSrc']!r} vs {want_img!r}")
    check('Black midi dress' in v1['text'] and 'Demo Dresses' in v1['text'] and v1['viewerPriceText'] == '$79',
          f"viewer metadata: {v1}")
    check(v1['openAt'] and v1['openAt']['href'] == 'https://demo.invalid/demo-dresses/1'
          and v1['openAt']['target'] == '_blank' and v1['openAt']['rel'] == 'noopener noreferrer'
          and C.OPEN_AT.format(store='Demo Dresses') in v1['openAt']['text'],
          f"Open at link wrong: {v1['openAt']}")
    check(v1['viewerKeep'] == {'itemId': 'i1', 'pressed': 'false', 'text': C.KEEP_LABEL}, f"viewer keep: {v1['viewerKeep']}")
    v2 = t7['dom']['viewerLook1Item2']
    check(v2['viewerKeep'] == {'itemId': 'i2', 'pressed': 'true', 'text': C.REMOVE}, f"viewer kept state: {v2['viewerKeep']}")
    no_keep = t7['dom']['viewerNoKeep']
    check(no_keep['viewerKeep'] is None, f"viewer must hide Keep when can.keep is false: {no_keep}")
    sp = t7['dom']['viewerSearchPrice']
    check(sp['viewerPriceText'] == f'$34{C.SEPARATOR}{C.FROM_SEARCH}', f"viewer search price mark: {sp['viewerPriceText']!r}")
    vh = t7['dom']['viewerHostile']
    check(vh['scripts'] == 0 and not vh['inlineHandlers'], f"viewer hostile escaping failed: {vh}")
    check(C.OPEN_AT.format(store='O\'Neil "&" <b>') in (vh['openAt']['text'] if vh['openAt'] else ''),
          f"viewer hostile store escaped as text: {vh['openAt']}")

    # Live runtime check: hero tap -> 0 new fetches -> ArrowRight -> Escape returns to same option -> Keep updates viewer
    node = shutil.which('node')
    if node:
        tpl_path = os.path.join(TEMPLATES, 'components', 'board_sheet.html')
        js_path = os.path.join(STATIC, 'board_sheet.js')
        script = os.path.join(SCRATCH, 't7_runtime.js')
        with open(script, 'w', encoding='utf-8') as f:
            f.write(T7_RUNTIME_HARNESS)
        proc = subprocess.run([node, script, tpl_path, js_path, FIXTURE_V3_PATH],
                              capture_output=True, text=True, encoding='utf-8',
                              errors='replace', cwd=SCRATCH, timeout=60)
        check(proc.returncode == 0, f"t7 viewer runtime failed:\n{proc.stderr[-1500:]}")
        rt = json.loads(proc.stdout.strip().splitlines()[-1])
        check(rt['openedItemId'] == 'i4' and rt['viewerImgSrc'] == rt['heroImgSrc'],
              f"viewer must open on tapped hero item with same URL: {rt}")
        check(rt['fetchesOnOpen'] == 0, f"photo viewer must not fetch anything new: {rt['fetchesOnOpen']}")
        check(rt['stateWhileViewerOpen'] and rt['stateWhileViewerOpen'].get('pwaOverlay') == 'board-photo',
              f"viewer must push history state: {rt['stateWhileViewerOpen']}")
        check(rt['afterNextItemId'] == 'i5', f"ArrowRight advances to next photo i5: {rt['afterNextItemId']}")
        check(rt['viewerAfterEsc'] is False and rt['sheetHiddenAfterEsc'] is False and rt['activeAfterEsc'] == '1',
              f"Escape closes only viewer and stays on Look 2 (index 1): {rt}")
        check(rt['viewerKeepAfter'] == 'true', f"Keep inside viewer updates pressed state: {rt['viewerKeepAfter']}")


# --- Fix round 1 scenarios (6 review findings) -------------------------------

FIX_R1_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM } = require('jsdom');
const [,, tplPath, jsPath, ccPath, appPath, projPath, fixturePath, argylePath] = process.argv;
const fixture = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));
const tplRaw = fs.readFileSync(tplPath, 'utf8')
  .replace(/<script[^>]*src=[^>]*><\/script>/gi, '')
  .replace(/\{#[\s\S]*?#\}/g, '')
  .replace(/\{%[\s\S]*?%\}/g, '')
  .replace(/\{\{[\s\S]*?\}\}/g, '');
const jsSrc = fs.readFileSync(jsPath, 'utf8');
const ccSrc = fs.readFileSync(ccPath, 'utf8');
const appSrc = fs.readFileSync(appPath, 'utf8');
const projSrc = fs.readFileSync(projPath, 'utf8');
const argyleSrc = fs.readFileSync(argylePath, 'utf8');

const clone = x => JSON.parse(JSON.stringify(x));
const flush = (ms) => new Promise(r => setTimeout(r, ms || 30));

function extractRange(src, startMarker, endMarker) {
  const s = src.indexOf(startMarker);
  const e = src.indexOf(endMarker, s);
  if (s < 0 || e < 0) throw new Error('missing markers: ' + startMarker + ' .. ' + endMarker);
  return src.slice(s, e);
}

const ccModalHtml = extractRange(ccSrc, '<div id="cc-confirm-modal"', '<!-- Global Alert Modal -->');
const ccConfirmJs = extractRange(ccSrc, 'let pendingCCConfirmCallback = null;', 'window.promptInput = function');
const appConfirmJs = extractRange(appSrc, 'function _pwaModal(inner, wire)', 'window.promptInput = function');
const projScript = extractRange(projSrc, 'function projectsPage(', '</script>');

function nextPop(w) {
  return new Promise(resolve => {
    let done = false;
    const fin = v => { if (!done) { done = true; resolve(v); } };
    w.addEventListener('popstate', ev => setTimeout(() => fin({ fired: true, state: ev.state }), 0), { once: true });
    setTimeout(() => fin({ fired: false, state: null }), 250);
  });
}

async function runAll() {
  const out = {};
  const hostileTarget = '<img src=x onerror="window.pwned=1"> **bold** O\'Neil';

  // 1a. Combine confirm through REAL admin openCCConfirmModal / promptConfirm (control_center.html)
  {
    const dom = new JSDOM('<!doctype html><body>' + ccModalHtml + '<div id="cc-alert-modal"><div id="cc-alert-message"></div></div>' + tplRaw + '</body>', {
      url: 'http://localhost/projects',
      runScripts: 'outside-only',
    });
    const w = dom.window;
    w.chfBase = '';
    w.CHF_BOARD_ADMIN = true;
    const vmc = dom.getInternalVMContext();
    // Load real openCCConfirmModal + promptConfirm from control_center.html
    new vm.Script(ccConfirmJs, { filename: 'cc_confirm.js' }).runInContext(vmc);
    const v = clone(fixture.views.options);
    v.title = '<b>Source</b>';
    v.combine_with = [{ id: 'b2a7d1e2f3a4b5c6d7e8f90a1b2c3d4e', title: hostileTarget }];
    w.fetch = async () => ({ ok: true, status: 200, json: async () => clone(v) });
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
    await w.openBoardSheet(v.project_id, v.id);
    w.document.querySelector('[data-board-menu]').click();
    w.document.querySelector('[data-board-combine]').click();
    await flush(30);
    const msgEl = w.document.getElementById('cc-confirm-message');
    out.adminConfirm = {
      text: msgEl ? msgEl.textContent : '',
      childElements: msgEl ? msgEl.querySelectorAll('*').length : -1,
      pwned: !!w.pwned,
    };
    if (typeof w.closeCCConfirmModal === 'function') w.closeCCConfirmModal();
    w.close();
  }

  // 1b. Combine confirm through REAL phone _pwaModal / promptConfirm (app.html)
  {
    const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
      url: 'http://localhost/app',
      runScripts: 'outside-only',
    });
    const w = dom.window;
    w.chfBase = '';
    w.mfEscape = s => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    const vmc = dom.getInternalVMContext();
    new vm.Script(appConfirmJs, { filename: 'app_confirm.js' }).runInContext(vmc);
    const v = clone(fixture.views.options);
    v.title = '<b>Source</b>';
    v.combine_with = [{ id: 'b2a7d1e2f3a4b5c6d7e8f90a1b2c3d4e', title: hostileTarget }];
    w.fetch = async () => ({ ok: true, status: 200, json: async () => clone(v) });
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
    await w.openBoardSheet(v.project_id, v.id);
    w.document.querySelector('[data-board-menu]').click();
    w.document.querySelector('[data-board-combine]').click();
    await flush(30);
    const pop = w.document.querySelector('.pwa-prompt-overlay');
    out.phoneConfirm = {
      text: pop ? pop.textContent : '',
      imgs: pop ? pop.querySelectorAll('img').length : -1,
      bolds: pop ? pop.querySelectorAll('b').length : -1,
      pwned: !!w.pwned,
    };
    w.close();
  }

  // 2. boardRelativeUrl & projects_page safeStepLink hostile URLs
  {
    const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
      url: 'http://localhost/app',
      runScripts: 'outside-only',
    });
    const w = dom.window;
    w.chfBase = '';
    w.CHF_BOARD_ADMIN = true;
    const vmc = dom.getInternalVMContext();
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
    new vm.Script(projScript, { filename: 'projects_page.js' }).runInContext(vmc);
    const badRel = ['java\nscript:alert(1)', '/\\\\evil.test/x', '/\\evil.test/x', '//evil.test', 'javascript:alert(1)'];
    const relResults = {};
    for (const candidate of [...badRel, 'work?tab=projects#missions-settings']) {
      const v = clone(fixture.views.compare);
      v.search = { state: 'off', label: null, used: 0, cap: 6, note: 'Missions are turned off.', link: candidate };
      const div = w.document.createElement('div');
      div.innerHTML = w.boardFindMoreHtml(v);
      const a = div.querySelector('a[href]');
      relResults[candidate] = {
        text: div.textContent.trim(),
        href: a ? a.getAttribute('href') : null,
      };
    }
    const pageObj = w.projectsPage('admin');
    const stepCases = {
      goodHttps: pageObj.safeStepLink('https://demo.invalid/item/1'),
      badHttp: pageObj.safeStepLink('http://demo.invalid/item/1'),
      badJs: pageObj.safeStepLink('javascript:alert(1)'),
      badNewline: pageObj.safeStepLink('https://demo.invalid/\nitem'),
      badBackslash: pageObj.safeStepLink('https://demo.invalid\\item'),
      badRelative: pageObj.safeStepLink('work?tab=projects'),
    };
    out.urls = { relResults, stepCases };
    w.close();
  }

  // 3. Compare & List layouts (controls, dropped fold, restore POST)
  {
    const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
      url: 'http://localhost/app',
      runScripts: 'outside-only',
    });
    const w = dom.window;
    w.chfBase = '';
    const calls = [];
    const cmpFull = clone(fixture.views.compare);
    cmpFull.commit = 'buy';
    cmpFull.can = { react: true, keep: true, find_more: true, copy: false, combine: false, commit: true };
    cmpFull.search = clone(fixture.search_samples.room);
    cmpFull.options[0].poll = { like: ['Avery', 'Sam'], drop: [] };
    cmpFull.options[0].mine = 'like';
    cmpFull.options[2].poll = { like: [], drop: ['Sam'] };
    cmpFull.options[2].dropped = true;
    cmpFull.dropped_count = 1;

    const cmpBought = clone(cmpFull);
    cmpBought.purchase = { option_id: 'o1', by_name: 'Sam', at: 1795007200 };

    const cmpNoCan = clone(cmpFull);
    for (const k of Object.keys(cmpNoCan.can)) cmpNoCan.can[k] = false;

    const listBuy = clone(fixture.views.list);
    listBuy.commit = 'buy';
    listBuy.can.commit = true;
    listBuy.purchase = null;

    const listNoCan = clone(listBuy);
    for (const k of Object.keys(listNoCan.can)) listNoCan.can[k] = false;

    let servedCompare = clone(cmpFull);
    w.fetch = async (url, init) => {
      const method = (init && init.method) || 'GET';
      const body = init && init.body ? JSON.parse(init.body) : null;
      calls.push({ method, url: String(url), body });
      if (method === 'POST' && String(url).endsWith('/restore')) {
        const next = clone(servedCompare);
        next.version += 1;
        next.options[2].dropped = false;
        next.options[2].poll.drop = [];
        next.dropped_count = 0;
        servedCompare = next;
        return { ok: true, status: 200, json: async () => ({ status: 'success', board: clone(next) }) };
      }
      return { ok: true, status: 200, json: async () => clone(servedCompare) };
    };
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(dom.getInternalVMContext());

    function snap(html) {
      const d = w.document.createElement('div');
      d.innerHTML = html;
      return {
        colOptionIds: Array.from(d.querySelectorAll('table thead th[data-option-id]')).map(x => x.getAttribute('data-option-id')),
        groupOptionIds: Array.from(d.querySelectorAll('.chf-board-list-group[data-option-id]')).map(x => x.getAttribute('data-option-id')),
        polls: Array.from(d.querySelectorAll('[data-board-poll]')).map(x => x.textContent.trim()),
        reacts: d.querySelectorAll('[data-board-react]').length,
        keeps: d.querySelectorAll('[data-board-keep]').length,
        moreLikes: d.querySelectorAll('[data-board-more-like]').length,
        buys: Array.from(d.querySelectorAll('[data-board-buy]')).map(x => ({ oid: x.getAttribute('data-option-id'), text: x.textContent.trim() })),
        bought: Array.from(d.querySelectorAll('[data-board-bought]')).map(x => x.textContent.trim()),
        droppedSummary: d.querySelector('[data-board-dropped-fold] summary') ? d.querySelector('[data-board-dropped-fold] summary').textContent.trim() : null,
        restores: Array.from(d.querySelectorAll('[data-board-restore]')).map(x => x.getAttribute('data-option-id')),
      };
    }

    await w.openBoardSheet(cmpFull.project_id, cmpFull.id);
    const callsBeforeRestore = calls.length;
    w.document.querySelector('[data-board-restore]').click();
    await flush(40);
    const restoreCalls = calls.slice(callsBeforeRestore);
    const colsAfterRestore = Array.from(w.document.querySelectorAll('table thead th[data-option-id]')).map(x => x.getAttribute('data-option-id'));

    out.layouts = {
      cmpFull: snap(w.boardSheetHtml(cmpFull)),
      cmpBought: snap(w.boardSheetHtml(cmpBought)),
      cmpNoCan: snap(w.boardSheetHtml(cmpNoCan)),
      listBuy: snap(w.boardSheetHtml(listBuy)),
      listNoCan: snap(w.boardSheetHtml(listNoCan)),
      restoreCalls,
      colsAfterRestore,
    };
    w.close();
  }

  // 4. Write lock ownership: pending write A from closed sheet cannot unlock write B in reopened sheet
  {
    const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
      url: 'http://localhost/app',
      runScripts: 'outside-only',
    });
    const w = dom.window;
    w.chfBase = '';
    const v = clone(fixture.views.options);
    let resolveA, resolveB;
    const postCalls = [];
    w.fetch = (url, init) => {
      const method = (init && init.method) || 'GET';
      if (method === 'GET') {
        return Promise.resolve({ ok: true, status: 200, json: async () => clone(v) });
      }
      const idx = postCalls.length;
      postCalls.push({ url: String(url), body: JSON.parse(init.body) });
      if (idx === 0) {
        return new Promise(r => { resolveA = () => r({ ok: true, status: 200, json: async () => ({ status: 'success', board: clone(v) }) }); });
      }
      if (idx === 1) {
        return new Promise(r => { resolveB = () => r({ ok: true, status: 200, json: async () => ({ status: 'success', board: clone(v) }) }); });
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ status: 'success', board: clone(v) }) });
    };
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(dom.getInternalVMContext());

    await w.openBoardSheet(v.project_id, v.id);
    // Start write A
    w.document.querySelector('[data-board-screen="0"] [data-board-react="like"]').click();
    await flush(10);
    // Close and reopen sheet while A is still pending
    w.closeBoardSheet();
    await w.openBoardSheet(v.project_id, v.id);
    // Start write B
    w.document.querySelector('[data-board-screen="0"] [data-board-react="like"]').click();
    await flush(10);
    // Finish A while B is still in flight
    resolveA();
    await flush(25);
    // Tap during B -> must send nothing
    w.document.querySelector('[data-board-screen="0"] [data-board-react="like"]').click();
    await flush(15);
    const postsDuringB = postCalls.length;
    // Finish B -> next tap must succeed
    resolveB();
    await flush(25);
    w.document.querySelector('[data-board-screen="0"] [data-board-react="like"]').click();
    await flush(20);
    const postsAfterB = postCalls.length;
    out.writeLock = { postsDuringB, postsAfterB };
    w.close();
  }

  // 5. Fix round 3: State-driven history model (no flags, no nav in popstate, Argyle overlap)
  {
    const runStateSeq = async (fn) => {
      const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
        url: 'http://localhost/app',
        runScripts: 'outside-only',
      });
      const w = dom.window;
      w.chfBase = '';
      w.selectedMemberId = 'demo';
      w.apiBase = '/';
      w.history.replaceState({ marker: 'home' }, '');
      const v = clone(fixture.views.options);
      w.fetch = async (url) => {
        if (String(url).endsWith('/channels/dm')) {
          return { ok: true, status: 200, json: async () => ({ id: 'dm-demo' }) };
        }
        return { ok: true, status: 200, json: async () => clone(v) };
      };
      const vmc = dom.getInternalVMContext();
      new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
      new vm.Script(argyleSrc, { filename: 'pwa_argyle.js' }).runInContext(vmc);
      let inPop = false;
      const popNavCalls = [];
      const realBack = w.history.back.bind(w.history);
      const realGo = w.history.go.bind(w.history);
      const realPush = w.history.pushState.bind(w.history);
      w.history.back = () => { if (inPop) popNavCalls.push('back'); return realBack(); };
      w.history.go = (d) => { if (inPop) popNavCalls.push('go:' + d); return realGo(d); };
      w.history.pushState = (s, t, u) => { if (inPop) popNavCalls.push('pushState'); return realPush(s, t, u); };
      w.addEventListener('popstate', () => { inPop = true; }, true);
      w.addEventListener('popstate', () => { inPop = false; }, false);
      const snap = () => {
        const meta = vm.runInContext(
          '({boardToken:_boardBoardToken, photoToken:_boardPhotoToken, hasFlags:(typeof _boardSheetClosing!=="undefined"||typeof _boardViewerClosing!=="undefined"||typeof _boardSheetPendingBack!=="undefined")})',
          vmc
        );
        const st = w.history.state;
        const sheetOpen = !w.document.querySelector('[data-board-sheet]').hidden;
        const viewerOpen = !!w.document.querySelector('[data-board-viewer]');
        const argyleOpen = !!(w.PwaArgyle && w.PwaArgyle.isOpen());
        const stateHasLiveBoard = !!(st && meta.boardToken
          && (st.pwaOverlay === 'board' || st.pwaOverlay === 'board-photo')
          && st.boardToken === meta.boardToken);
        const stateHasLivePhoto = !!(st && meta.boardToken && meta.photoToken
          && st.pwaOverlay === 'board-photo'
          && st.boardToken === meta.boardToken
          && st.photoToken === meta.photoToken);
        return {
          state: st,
          length: w.history.length,
          sheetOpen,
          viewerOpen,
          argyleOpen,
          hasFlags: meta.hasFlags,
          popNavCalls: popNavCalls.slice(),
          noVisWithoutState: (!sheetOpen || stateHasLiveBoard) && (!viewerOpen || stateHasLivePhoto),
          noHiddenWithLiveEntry: (sheetOpen || !stateHasLiveBoard) && (viewerOpen || !stateHasLivePhoto),
        };
      };
      const openAll = async (photo) => {
        await w.openBoardSheet(v.project_id, v.id);
        if (photo) w.document.querySelector('[data-board-screen="0"] [data-board-photo-open]').click();
      };
      const extra = await fn({ w, v, openAll, snap });
      await flush(80);
      const res = Object.assign({ final: snap() }, extra || {});
      w.close();
      return res;
    };

    out.stateModel = {
      viewerBack: await runStateSeq(async ({ w, openAll }) => {
        await openAll(true);
        w.history.back();
      }),
      sheetBack: await runStateSeq(async ({ w, openAll }) => {
        await openAll(false);
        w.history.back();
      }),
      threeCycles: await runStateSeq(async ({ w, openAll }) => {
        await openAll(false);
        const hero = () => w.document.querySelector('[data-board-screen="0"] [data-board-photo-open]');
        hero().click();
        await flush(15);
        const lenAfterFirst = w.history.length;
        w.document.querySelector('[data-board-viewer-close]').click();
        await flush(40);
        for (let i = 0; i < 3; i++) {
          hero().click();
          await flush(15);
          w.document.querySelector('[data-board-viewer-close]').click();
          await flush(40);
        }
        const lenAfterCycles = w.history.length;
        w.history.back();
        return { lenAfterFirst, lenAfterCycles };
      }),
      closePhotoThenSheet: await runStateSeq(async ({ w, openAll }) => {
        await openAll(true);
        w.document.querySelector('[data-board-viewer-close]').click();
        w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
      }),
      argyleDuringPendingDismiss: await runStateSeq(async ({ w, openAll, snap }) => {
        await openAll(true);
        w.closeBoardPhotoViewer();
        w.closeBoardSheet();
        await w.PwaArgyle.open();
        await flush(50);
        const beforeDismiss = snap();
        w.document.querySelector('.pwa-argyle-dismiss').click();
        return { beforeDismiss };
      }),
      goMinus3FromArgyle: await runStateSeq(async ({ w, openAll }) => {
        w.history.replaceState({ marker: 'prior' }, '');
        w.history.pushState({ marker: 'home' }, '');
        await openAll(true);
        w.closeBoardPhotoViewer();
        w.closeBoardSheet();
        await w.PwaArgyle.open();
        await flush(50);
        w.history.go(-3);
      }),
      reopenSheetPhotoThenTwoBacks: await runStateSeq(async ({ w, openAll, snap }) => {
        await openAll(true);
        w.closeBoardSheet();
        await openAll(true);
        await flush(50);
        const beforeBacks = snap();
        w.history.back();
        await flush(50);
        const afterFirstBack = snap();
        w.history.back();
        return { beforeBacks, afterFirstBack };
      }),
      argyleOverViewerBoardClose: await runStateSeq(async ({ w, openAll }) => {
        await openAll(true);
        await w.PwaArgyle.open();
        w.closeBoardSheet();
      }),
    };
  }

  // 6. Focus trap inside photo viewer (Tab, Shift+Tab) and focus restore on Escape
  {
    const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
      url: 'http://localhost/app',
      runScripts: 'outside-only',
    });
    const w = dom.window;
    w.chfBase = '';
    const v = clone(fixture.views.options);
    w.fetch = async () => ({ ok: true, status: 200, json: async () => clone(v) });
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(dom.getInternalVMContext());

    await w.openBoardSheet(v.project_id, v.id);
    const openerHero = w.document.querySelector('[data-board-screen="0"] [data-board-photo-open]');
    openerHero.focus();
    openerHero.click();
    await flush(20);
    const viewer = w.document.querySelector('[data-board-viewer]');
    const focusables = Array.from(viewer.querySelectorAll('a[href], button:not([disabled])'));
    const initialInViewer = viewer.contains(w.document.activeElement);
    // Tab from last -> wraps to first inside viewer
    focusables[focusables.length - 1].focus();
    const tabEv = new w.KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true });
    w.document.dispatchEvent(tabEv);
    const tabWrappedToFirst = w.document.activeElement === focusables[0] && tabEv.defaultPrevented;
    // Shift+Tab from first -> wraps to last inside viewer
    focusables[0].focus();
    const shiftTabEv = new w.KeyboardEvent('keydown', { key: 'Tab', shiftKey: true, bubbles: true, cancelable: true });
    w.document.dispatchEvent(shiftTabEv);
    const shiftTabWrappedToLast = w.document.activeElement === focusables[focusables.length - 1] && shiftTabEv.defaultPrevented;
    // Tab while on first element -> stays inside viewer (does not jump to board menu)
    focusables[0].focus();
    const tabMidEv = new w.KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true });
    w.document.dispatchEvent(tabMidEv);
    const midFocus = w.document.activeElement;
    const midInViewer = viewer.contains(midFocus);
    // Escape closes viewer and restores focus to originating hero button
    const pEsc = nextPop(w);
    w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    await pEsc;
    await flush(30);
    out.viewerFocus = {
      focusableCount: focusables.length,
      initialInViewer,
      tabWrappedToFirst,
      shiftTabWrappedToLast,
      midInViewer,
      viewerClosed: !w.document.querySelector('[data-board-viewer]'),
      sheetStillOpen: !w.document.querySelector('[data-board-sheet]').hidden,
      focusRestoredToHero: w.document.activeElement === openerHero,
    };
    w.close();
  }

  // 7. Fix round 2: Focus restoration after Keep redraw (Escape, Back, and hero-gone fallback)
  {
    const runRedrawCase = async (dismissMode) => {
      const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
        url: 'http://localhost/app',
        runScripts: 'outside-only',
      });
      const w = dom.window;
      w.chfBase = '';
      w.history.replaceState({ marker: 'home' }, '');
      const stateView = clone(fixture.views.options);
      w.fetch = async (url, init) => {
        const method = (init && init.method) || 'GET';
        if (method === 'POST' && String(url).endsWith('/keep')) {
          const body = JSON.parse(init.body);
          const item = stateView.options.flatMap(o => o.items).find(i => i.id === body.item_id);
          if (item && body.keep) stateView.keeps[item.slot_id] = item.id;
          else if (item) delete stateView.keeps[item.slot_id];
          stateView.version += 1;
          if (dismissMode === 'gone') {
            for (const it of stateView.options[0].items) it.image = null;
          }
          return { ok: true, status: 200, json: async () => ({ status: 'success', board: clone(stateView) }) };
        }
        return { ok: true, status: 200, json: async () => clone(stateView) };
      };
      new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(dom.getInternalVMContext());
      await w.openBoardSheet(stateView.project_id, stateView.id);
      const origHero = w.document.querySelector('[data-board-screen="0"] [data-board-photo-open]');
      origHero.focus();
      origHero.click();
      await flush(15);
      w.document.querySelector('[data-board-viewer] [data-board-keep]').click();
      await flush(35);
      const replacementHero = w.document.querySelector('[data-board-screen="0"] [data-board-photo-open]');
      if (dismissMode === 'back') {
        const pb = nextPop(w);
        w.history.back();
        await pb;
        await flush(30);
      } else {
        const pe = nextPop(w);
        w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
        await pe;
        await flush(30);
      }
      const active = w.document.activeElement;
      const panel = w.document.querySelector('[data-board-panel]');
      const res = {
        originalConnected: origHero.isConnected,
        replacementConnected: !!(replacementHero && replacementHero.isConnected),
        activeTag: active ? active.tagName : null,
        activeConnected: !!(active && active.isConnected),
        activeInsidePanel: !!(active && panel && (active === panel || panel.contains(active))),
        focusOnReplacementHero: !!(replacementHero && active === replacementHero),
        viewerClosed: !w.document.querySelector('[data-board-viewer]'),
        sheetOpen: !w.document.querySelector('[data-board-sheet]').hidden,
      };
      w.close();
      return res;
    };
    out.focusAfterRedraw = {
      escape: await runRedrawCase('escape'),
      back: await runRedrawCase('back'),
      gone: await runRedrawCase('gone'),
    };
  }

  // 8. Fix round 2: Rapid double dismissal vs normal double dismissal
  {
    const runDoubleDismiss = async (rapid) => {
      const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
        url: 'http://localhost/app',
        runScripts: 'outside-only',
      });
      const w = dom.window;
      w.chfBase = '';
      w.history.replaceState({ marker: 'home' }, '');
      const lenHome = w.history.length;
      const v = clone(fixture.views.options);
      w.fetch = async () => ({ ok: true, status: 200, json: async () => clone(v) });
      new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(dom.getInternalVMContext());

      await w.openBoardSheet(v.project_id, v.id);
      w.document.querySelector('[data-board-screen="0"] [data-board-photo-open]').click();
      await flush(15);

      if (rapid) {
        w.document.querySelector('[data-board-viewer-close]').click();
        w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
        await flush(80);
      } else {
        const p1 = nextPop(w);
        w.document.querySelector('[data-board-viewer-close]').click();
        await p1;
        await flush(25);
        const p2 = nextPop(w);
        w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
        await p2;
        await flush(25);
      }
      const stateAfter = w.history.state;
      const lenAfter = w.history.length;
      const sheetClosed = w.document.querySelector('[data-board-sheet]').hidden;
      const viewerClosed = !w.document.querySelector('[data-board-viewer]');

      // Reopening sheet from home should sit cleanly at home + 1, and one Back returns home
      await w.openBoardSheet(v.project_id, v.id);
      const lenAfterReopen = w.history.length;
      const pBack = nextPop(w);
      w.history.back();
      await pBack;
      await flush(30);
      const stateAfterReopenBack = w.history.state;
      const closedAfterReopenBack = w.document.querySelector('[data-board-sheet]').hidden;
      w.close();
      return {
        lenHome,
        stateAfter,
        lenAfter,
        sheetClosed,
        viewerClosed,
        lenAfterReopen,
        stateAfterReopenBack,
        closedAfterReopenBack,
      };
    };
    out.doubleDismiss = {
      rapid: await runDoubleDismiss(true),
      normal: await runDoubleDismiss(false),
    };
  }

  console.log(JSON.stringify(out));
}

runAll().catch(e => { console.error(e && e.stack || e); process.exit(1); });
"""

_FIX_R1_CACHE = {}


def _run_fix_r1():
    if 'v' in _FIX_R1_CACHE:
        return _FIX_R1_CACHE['v']
    node = shutil.which('node')
    if not node:
        _FIX_R1_CACHE['v'] = None
        return None
    script = os.path.join(SCRATCH, 'fix_r1_runtime.js')
    with open(script, 'w', encoding='utf-8') as f:
        f.write(FIX_R1_HARNESS)
    proc = subprocess.run([
        node, script,
        os.path.join(TEMPLATES, 'components', 'board_sheet.html'),
        os.path.join(STATIC, 'board_sheet.js'),
        os.path.join(TEMPLATES, 'components', 'control_center.html'),
        os.path.join(TEMPLATES, 'app.html'),
        os.path.join(TEMPLATES, 'components', 'projects_page.html'),
        FIXTURE_V3_PATH,
        os.path.join(STATIC, 'pwa_argyle.js'),
    ], capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"fix_r1 harness failed:\n{proc.stderr[-1500:]}")
    _FIX_R1_CACHE['v'] = json.loads(proc.stdout.strip().splitlines()[-1])
    return _FIX_R1_CACHE['v']


def scenario_fix_r1_combine_confirm_real_helpers():
    got = _run_fix_r1()
    if got is None:
        return
    hostile = '<img src=x onerror="window.pwned=1"> **bold** O\'Neil'
    adm = got['adminConfirm']
    check(adm['childElements'] == 0 and not adm['pwned'], f"admin promptConfirm created HTML elements: {adm}")
    check(hostile in adm['text'] and '<b>Source</b>' in adm['text'],
          f"admin promptConfirm must show literal hostile titles: {adm}")
    ph = got['phoneConfirm']
    check(ph['imgs'] == 0 and ph['bolds'] == 0 and not ph['pwned'], f"phone promptConfirm created HTML elements: {ph}")
    check(hostile in ph['text'] and '<b>Source</b>' in ph['text'],
          f"phone promptConfirm must show literal hostile titles: {ph}")


def scenario_fix_r1_relative_and_step_urls():
    got = _run_fix_r1()
    if got is None:
        return
    rel = got['urls']['relResults']
    for bad in ('java\nscript:alert(1)', '/\\\\evil.test/x', '/\\evil.test/x', '//evil.test', 'javascript:alert(1)'):
        check(rel[bad]['href'] is None and 'Missions are turned off.' in rel[bad]['text'],
              f"hostile search.link {bad!r} must render plain text with no href: {rel[bad]}")
    good = rel['work?tab=projects#missions-settings']
    check(good['href'] == 'work?tab=projects#missions-settings', f"valid relative search.link missing href: {good}")
    st = got['urls']['stepCases']
    check(st['goodHttps'] == 'https://demo.invalid/item/1', f"valid https step link rejected: {st}")
    for k in ('badHttp', 'badJs', 'badNewline', 'badBackslash', 'badRelative'):
        check(st[k] == '', f"step link {k} must be rejected: {st[k]!r}")


def scenario_fix_r1_compare_and_list_controls():
    got = _run_fix_r1()
    if got is None:
        return
    lay = got['layouts']
    cf = lay['cmpFull']
    check(cf['colOptionIds'] == ['o1', 'o2'], f"dropped compare option o3 must leave table: {cf['colOptionIds']}")
    check(cf['polls'] == [f'{C.POLL_MARK} Avery{C.SEPARATOR}{C.POLL_MARK} Sam'], f"compare poll line: {cf['polls']}")
    check(cf['reacts'] == 4, f"2 active compare columns x 2 react buttons = 4: {cf['reacts']}")
    check(cf['moreLikes'] == 2, f"2 active compare columns get More like this: {cf['moreLikes']}")
    check(cf['buys'] == [{'oid': 'o1', 'text': C.BUY_ONE}, {'oid': 'o2', 'text': C.BUY_ONE}], f"compare Buy this: {cf['buys']}")
    check(cf['droppedSummary'] == C.DROPPED_FOLD.format(n=1) and cf['restores'] == ['o3'], f"compare dropped fold: {cf}")
    cb = lay['cmpBought']
    check(cb['buys'] == [] and len(cb['bought']) == 1 and C.BOUGHT_LABEL in cb['bought'][0], f"compare bought state: {cb}")
    cn = lay['cmpNoCan']
    check(cn['reacts'] == 0 and cn['keeps'] == 0 and cn['moreLikes'] == 0 and cn['buys'] == [] and cn['restores'] == [],
          f"compare with can all false must draw no controls: {cn}")
    check(len(lay['restoreCalls']) == 1 and lay['restoreCalls'][0]['url'].endswith('/restore')
          and lay['restoreCalls'][0]['body'] == {'option_id': 'o3', 'version': 2},
          f"compare Bring back must POST restore: {lay['restoreCalls']}")
    check(lay['colsAfterRestore'] == ['o1', 'o2', 'o3'], f"compare restore brings column back: {lay['colsAfterRestore']}")
    lb = lay['listBuy']
    check(lb['groupOptionIds'] == ['o1'], f"list group preserves data-option-id: {lb['groupOptionIds']}")
    check(lb['reacts'] == 0 and lb['polls'] == [] and lb['moreLikes'] == 0 and lb['droppedSummary'] is None,
          f"list layout gets no poll, Drop or More like this: {lb}")
    check(lb['keeps'] == 3, f"list layout keeps per-item Keep toggles: {lb['keeps']}")
    check(lb['buys'] == [{'oid': 'o1', 'text': C.BUY_ONE}], f"list layout Buy this: {lb['buys']}")
    ln = lay['listNoCan']
    check(ln['keeps'] == 0 and ln['buys'] == [], f"list with can all false draws no controls: {ln}")


def scenario_fix_r1_write_lock_ownership():
    got = _run_fix_r1()
    if got is None:
        return
    wl = got['writeLock']
    check(wl['postsDuringB'] == 2, f"finishing obsolete write A must not unlock write B (got {wl['postsDuringB']} posts)")
    check(wl['postsAfterB'] == 3, f"finishing write B must release lock for write C (got {wl['postsAfterB']} posts)")


def scenario_fix_r3_state_model_history_and_argyle():
    got = _run_fix_r1()
    if got is None:
        return
    sm = got['stateModel']
    for name, seq in sm.items():
        fin = seq['final']
        check(fin['hasFlags'] is False, f"{name}: closing/pending flags must be removed: {fin}")
        check(fin['popNavCalls'] == [], f"{name}: popstate must never call back/go/pushState: {fin}")
        check(fin['noVisWithoutState'] is True and fin['noHiddenWithLiveEntry'] is True,
              f"{name}: screen must match history.state with no stranded overlay: {fin}")

    vb = sm['viewerBack']['final']
    check(vb['sheetOpen'] is True and vb['viewerOpen'] is False
          and vb['state'] and vb['state'].get('pwaOverlay') == 'board',
          f"Back on viewer closes viewer and leaves sheet open on board state: {vb}")

    sb = sm['sheetBack']['final']
    check(sb['sheetOpen'] is False and sb['viewerOpen'] is False
          and sb['state'] == {'marker': 'home'},
          f"Back on sheet closes sheet cleanly to home: {sb}")

    tc = sm['threeCycles']
    check(tc['lenAfterCycles'] == tc['lenAfterFirst'],
          f"three open/close cycles must not grow history length: {tc}")
    check(tc['final']['sheetOpen'] is False and tc['final']['state'] == {'marker': 'home'},
          f"Back after cycles closes sheet cleanly to home: {tc}")

    cp = sm['closePhotoThenSheet']['final']
    check(cp['sheetOpen'] is False and cp['viewerOpen'] is False and cp['state'] == {'marker': 'home'},
          f"close photo then immediately Escape sheet must return to home: {cp}")

    ad = sm['argyleDuringPendingDismiss']
    check(ad['beforeDismiss']['argyleOpen'] is True and ad['beforeDismiss']['sheetOpen'] is False,
          f"Argyle opened during pending close must stay open with sheet closed: {ad}")
    check(ad['final']['argyleOpen'] is False and ad['final']['sheetOpen'] is False
          and ad['final']['viewerOpen'] is False,
          f"dismissing Argyle after pending close must leave all overlays closed with 0 popstate nav: {ad}")

    g3 = sm['goMinus3FromArgyle']['final']
    check(g3['state'] == {'marker': 'home'} and g3['sheetOpen'] is False
          and g3['viewerOpen'] is False and g3['argyleOpen'] is False,
          f"history.go(-3) from Argyle over photo must stop at home (never navigate to prior): {g3}")

    rp = sm['reopenSheetPhotoThenTwoBacks']
    check(rp['beforeBacks']['sheetOpen'] is True and rp['beforeBacks']['viewerOpen'] is True
          and rp['beforeBacks']['state'] and rp['beforeBacks']['state'].get('pwaOverlay') == 'board-photo',
          f"reopened sheet+photo must sit on live board-photo state: {rp['beforeBacks']}")
    check(rp['afterFirstBack']['sheetOpen'] is True and rp['afterFirstBack']['viewerOpen'] is False
          and rp['afterFirstBack']['state'] and rp['afterFirstBack']['state'].get('pwaOverlay') == 'board',
          f"first Back after reopen must close viewer and land on board state: {rp['afterFirstBack']}")
    check(rp['final']['sheetOpen'] is False and rp['final']['viewerOpen'] is False,
          f"second Back after reopen must close sheet cleanly (never stranded): {rp['final']}")

    ao = sm['argyleOverViewerBoardClose']['final']
    check(ao['argyleOpen'] is True and ao['sheetOpen'] is False and ao['viewerOpen'] is False
          and ao['state'] == {'pwaOverlay': 'argyle'},
          f"closing board while Argyle is current must hide board without navigating off Argyle: {ao}")


def scenario_fix_r1_viewer_focus_trap_and_restore():
    got = _run_fix_r1()
    if got is None:
        return
    vf = got['viewerFocus']
    check(vf['focusableCount'] >= 3, f"viewer should expose close, open-at, keep controls: {vf}")
    check(vf['initialInViewer'] is True, f"opening viewer must focus inside viewer: {vf}")
    check(vf['tabWrappedToFirst'] is True, f"Tab at end of viewer must wrap to first viewer control: {vf}")
    check(vf['shiftTabWrappedToLast'] is True, f"Shift+Tab at start of viewer must wrap to last viewer control: {vf}")
    check(vf['midInViewer'] is True, f"Tab inside viewer must stay inside viewer: {vf}")
    check(vf['viewerClosed'] is True and vf['sheetStillOpen'] is True and vf['focusRestoredToHero'] is True,
          f"Escape must close viewer and restore focus to hero button: {vf}")


def scenario_fix_r2_focus_restore_after_redraw():
    got = _run_fix_r1()
    if got is None:
        return
    fr = got['focusAfterRedraw']
    for mode in ('escape', 'back'):
        c = fr[mode]
        check(c['originalConnected'] is False and c['replacementConnected'] is True,
              f"{mode}: Keep redraw must replace the original hero node: {c}")
        check(c['viewerClosed'] is True and c['sheetOpen'] is True,
              f"{mode}: viewer must close and sheet stay open: {c}")
        check(c['focusOnReplacementHero'] is True and c['activeTag'] != 'BODY',
              f"{mode}: focus must restore to live replacement hero after Keep redraw: {c}")
    gone = fr['gone']
    check(gone['viewerClosed'] is True and gone['sheetOpen'] is True,
          f"gone: viewer must close when photos disappear on redraw: {gone}")
    check(gone['activeConnected'] is True and gone['activeInsidePanel'] is True and gone['activeTag'] != 'BODY',
          f"gone: focus must fall back to a connected element inside panel, never BODY: {gone}")


def scenario_fix_r2_rapid_double_dismissal():
    got = _run_fix_r1()
    if got is None:
        return
    dd = got['doubleDismiss']
    for label in ('rapid', 'normal'):
        c = dd[label]
        check(c['sheetClosed'] is True and c['viewerClosed'] is True,
              f"{label}: both viewer and sheet must be closed: {c}")
        check(c['stateAfter'] == {'marker': 'home'},
              f"{label}: history.state must return to pre-sheet home state: {c}")
        check(c['lenAfterReopen'] == c['lenHome'] + 1,
              f"{label}: reopening sheet from home must sit at home + 1: {c}")
        check(c['closedAfterReopenBack'] is True and c['stateAfterReopenBack'] == {'marker': 'home'},
              f"{label}: Back after reopen must close sheet cleanly to home: {c}")
    check(dd['rapid']['lenAfter'] == dd['normal']['lenAfter'],
          f"rapid double dismissal must match normal history length: {dd}")


# --- Version 4 (slice 2 fixes, Task 8) ---------------------------------------

V4_PURE_WANTED = [
    'BOARD_COPY',
    'boardSheetHtml',
    'boardCompareHtml',
    'boardTrayHtml',
    'boardFindMoreHtml',
    'boardPhotoViewerHtml',
    'boardFindMoreConfirmText',
]

V4_PROBE = r"""
const v4 = %(v4)s;
const v3 = %(v3)s;
const clone = x => JSON.parse(JSON.stringify(x));

const compareMixed = clone(v4.views.mixed);
compareMixed.layout = 'compare';
compareMixed.slots.push({ id: 'm_unused', role: 'Jacket' });

const compareOnlyDresses = clone(compareMixed);
compareOnlyDresses.options[2].dropped = true;
compareOnlyDresses.options[3].dropped = true;

const compareV3TwoSlot = clone(v3.views.compare);
compareV3TwoSlot.slots.push({ id: 's1', role: 'Add-on' });
compareV3TwoSlot.options[0].items.push({
  id: 'i1b',
  slot_id: 's0',
  title: 'Lakeside Extended Care',
  url: 'https://demo.invalid/demo-parks/24',
  store: 'Demo Parks',
  image: 'api/projects/1a2b3c4d5e6f708192a3b4c5d6e7f801/boards/c1a1e2f3a4b5c6d7e8f90a1b2c3d4e5f/image/lk_0000000018',
  price: { amount: 75, currency: 'USD', source: 'page' },
  facts: [{ label: 'Hours', value: '3:00 to 5:30', source: 'page' }],
  checked: 'page',
  missing: [],
  check_note: null,
});

const trayViews = {};
for (const [name, sample] of Object.entries(v4.tray_samples)) {
  const base = sample.viewer === 'parent' ? clone(v4.views.mixed) : clone(v4.views.mixed_child);
  base.keeps = clone(sample.keeps);
  base.tray = clone(sample.tray);
  if (sample.tray.action === 'bought') base.purchase = clone(v4.views.mixed.purchase);
  if (sample.search_state === 'off') {
    base.search = clone(sample.viewer === 'parent' ? v4.search_samples.off : v4.search_samples.off_child);
    base.can.find_more = false;
  } else if (sample.search_state === 'over_child') {
    base.search = clone(v4.search_samples.over_child_month);
    base.can.find_more = true;
  } else {
    base.search = clone(v4.search_samples[sample.search_state] || v4.search_samples.room);
    base.can.find_more = sample.search_state !== 'off';
  }
  trayViews['tray_' + name] = boardTrayHtml(base);
}

const overMonthView = clone(v4.views.mixed);
overMonthView.search = clone(v4.search_samples.over_adult_month);
overMonthView.can.find_more = true;

const boughtWithoutName = clone(v4.views.mixed);
boughtWithoutName.purchase = null;
const boughtHostileName = clone(v4.views.mixed);
boughtHostileName.purchase.by_name = '<img src=x onerror=bad> & "quote"';

const out = Object.assign({
  mixedHtml: boardSheetHtml(v4.views.mixed),
  mixedChildHtml: boardSheetHtml(v4.views.mixed_child),
  boughtWithoutNameHtml: boardTrayHtml(boughtWithoutName),
  boughtHostileNameHtml: boardTrayHtml(boughtHostileName),
  compareMixedHtml: boardCompareHtml(compareMixed),
  compareOnlyDressesHtml: boardCompareHtml(compareOnlyDresses),
  compareV4SingleHtml: boardCompareHtml(v4.views.compare),
  compareV3TwoSlotHtml: boardCompareHtml(compareV3TwoSlot),
  shortlistTrayHtml: boardTrayHtml(v4.views.compare),
  viewerKept: boardPhotoViewerHtml(v4.views.mixed.options[1], 'j4', v4.views.mixed),
  searchOverMonth: boardFindMoreHtml(overMonthView),
  confirmMonthText: boardFindMoreConfirmText(v4.search_samples.over_adult_month),
  confirmDayText: boardFindMoreConfirmText(v4.search_samples.over_adult),
}, trayViews);
console.log(JSON.stringify(out));
"""

V4_JSDOM_INSPECT = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [,, inputPath] = process.argv;
const inputs = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
const out = {};
for (const [key, html] of Object.entries(inputs)) {
  const dom = new JSDOM('<!doctype html><body>' + html + '</body>');
  const doc = dom.window.document;
  const screens = Array.from(doc.querySelectorAll('[data-board-screen]')).map(s => ({
    optionId: s.getAttribute('data-option-id'),
    items: Array.from(s.querySelectorAll('.chf-board-item[data-board-item-id]')).map(el => ({
      id: el.getAttribute('data-board-item-id'),
      role: el.querySelector('.chf-board-slot-role') ? el.querySelector('.chf-board-slot-role').textContent.trim() : null,
      title: el.querySelector('.chf-board-item-title') ? el.querySelector('.chf-board-item-title').textContent.trim() : '',
      text: el.textContent,
    })),
  }));
  const tbodyRows = Array.from(doc.querySelectorAll('table tbody tr')).map(tr => ({
    slotId: tr.getAttribute('data-board-slot-row'),
    label: tr.querySelector('th') ? tr.querySelector('th').textContent.trim() : '',
    cells: Array.from(tr.querySelectorAll('td')).map(td => ({
      text: td.textContent.trim(),
      isBlank: td.hasAttribute('data-board-slot-blank'),
      isMissing: td.classList.contains('chf-board-cmp-missing'),
      itemId: td.getAttribute('data-board-item-id'),
    })),
  }));
  const trayLine = doc.querySelector('[data-board-tray-line]');
  const trayAction = doc.querySelector('[data-board-tray-action]');
  const trayButton = trayAction ? trayAction.querySelector('button') : null;
  const trayBadge = trayAction ? trayAction.querySelector('[data-board-bought]') : null;
  const trayBuy = doc.querySelector('[data-board-tray-buy]');
  const askBuy = doc.querySelector('[data-board-ask-buy]');
  const findMore = doc.querySelector('[data-board-find-more]');
  const findMoreNote = doc.querySelector('[data-board-find-more-note]');
  const searchOffEls = Array.from(doc.querySelectorAll('[data-board-search-off]')).map(el => ({
    text: el.textContent.trim(),
    href: el.querySelector('a[href]') ? el.querySelector('a[href]').getAttribute('href') : null,
  }));
  const trayTiles = Array.from(doc.querySelectorAll('[data-board-tray-item]')).map(t => {
    const openBtn = t.querySelector('[data-board-tray-open]');
    const rmBtn = t.querySelector('[data-board-unkeep]');
    return {
      itemId: t.getAttribute('data-board-tray-item'),
      openTag: openBtn ? openBtn.tagName : null,
      openOptionId: openBtn ? openBtn.getAttribute('data-option-id') : null,
      openItemId: openBtn ? openBtn.getAttribute('data-board-item-id') : null,
      openAriaLabel: openBtn ? openBtn.getAttribute('aria-label') : null,
      hasRemove: !!rmBtn,
    };
  });
  out[key] = {
    text: doc.body.textContent,
    screens,
    tbodyRows,
    keeps: Array.from(doc.querySelectorAll('[data-board-keep]')).map(b => ({
      itemId: b.getAttribute('data-board-item-id'),
      pressed: b.getAttribute('aria-pressed'),
      text: b.textContent.trim(),
    })),
    cmpThumbs: Array.from(doc.querySelectorAll('.chf-board-cmp-thumb')).map(el => {
      const img = el.querySelector('img');
      const ph = el.querySelector('[data-board-img-placeholder]');
      return {
        tileTitle: el.getAttribute('data-board-tile-title'),
        imgSrc: img ? img.getAttribute('src') : null,
        imgKind: img ? img.getAttribute('data-board-img') : null,
        imgStore: img ? img.getAttribute('data-board-store') : null,
        imgInitial: img ? img.getAttribute('data-board-initial') : null,
        hasPlaceholder: !!ph,
        placeholderInitial: ph && ph.querySelector('.chf-board-placeholder-initial')
          ? ph.querySelector('.chf-board-placeholder-initial').textContent : null,
      };
    }),
    slotCards: Array.from(doc.querySelectorAll('.chf-board-cmp-slot-card')).map(el => ({
      itemId: el.getAttribute('data-board-item-id'),
      title: el.querySelector('.chf-board-cmp-slot-title') ? el.querySelector('.chf-board-cmp-slot-title').textContent.trim() : '',
    })),
    trayLine: trayLine ? {
      text: trayLine.textContent.trim(),
      href: trayLine.querySelector('a[href]') ? trayLine.querySelector('a[href]').getAttribute('href') : null,
    } : null,
    trayActionKind: trayAction ? trayAction.getAttribute('data-board-tray-action') : null,
    trayButton: trayButton ? {
      text: trayButton.textContent.trim(), disabled: trayButton.disabled,
      ariaDisabled: trayButton.getAttribute('aria-disabled'),
      classes: trayButton.className,
    } : null,
    trayBadge: trayBadge ? { tag: trayBadge.tagName, text: trayBadge.textContent.trim(), classes: trayBadge.className } : null,
    trayBuy: trayBuy ? { text: trayBuy.textContent.trim(), disabled: trayBuy.disabled } : null,
    askBuy: askBuy ? { text: askBuy.textContent.trim(), disabled: askBuy.disabled } : null,
    findMore: findMore ? {
      state: findMore.getAttribute('data-search-state'),
      text: findMore.textContent.trim(),
      disabled: findMore.disabled,
    } : null,
    findMoreNote: findMoreNote ? { text: findMoreNote.textContent.trim(), disabled: findMoreNote.disabled } : null,
    searchOffEls,
    trayTiles,
    linksCount: doc.querySelectorAll('a[href]').length,
  };
}
console.log(JSON.stringify(out));
"""

_V4_CACHE = {}


def _run_v4():
    if 'v' in _V4_CACHE:
        return _V4_CACHE['v']
    src = pure_source('board_sheet.js', V4_PURE_WANTED)
    script = src + '\n' + (V4_PROBE % {'v4': json.dumps(FIXTURE_V4), 'v3': json.dumps(FIXTURE_V3)})
    raw = run_node(script)
    if raw is None:
        _V4_CACHE['v'] = None
        return None
    node = shutil.which('node')
    html_map = {k: v for k, v in raw.items() if isinstance(v, str) and not k.startswith('confirm')}
    inp = os.path.join(SCRATCH, 'v4_inspect_in.json')
    js = os.path.join(SCRATCH, 'v4_inspect.js')
    with open(inp, 'w', encoding='utf-8') as f:
        json.dump(html_map, f)
    with open(js, 'w', encoding='utf-8') as f:
        f.write(V4_JSDOM_INSPECT)
    proc = subprocess.run([node, js, inp], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"v4 jsdom inspect failed:\n{proc.stderr[-1500:]}")
    _V4_CACHE['v'] = {'raw': raw, 'dom': json.loads(proc.stdout.strip().splitlines()[-1])}
    return _V4_CACHE['v']


V4_RUNTIME_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const { JSDOM } = require('jsdom');
const [,, tplPath, jsPath, v4Path] = process.argv;
const v4 = JSON.parse(fs.readFileSync(v4Path, 'utf8'));
const tplRaw = fs.readFileSync(tplPath, 'utf8')
  .replace(/<script[^>]*src=[^>]*><\/script>/gi, '')
  .replace(/\{#[\s\S]*?#\}/g, '')
  .replace(/\{%[\s\S]*?%\}/g, '')
  .replace(/\{\{[\s\S]*?\}\}/g, '');
const jsSrc = fs.readFileSync(jsPath, 'utf8');
const clone = x => JSON.parse(JSON.stringify(x));
const flush = (ms) => new Promise(r => setTimeout(r, ms || 35));

function makeDom(url, isAdmin) {
  const dom = new JSDOM('<!doctype html><body>' + tplRaw + '</body>', {
    url: url || 'http://localhost/app',
    runScripts: 'outside-only',
  });
  const w = dom.window;
  w.chfBase = '../';
  if (isAdmin) w.CHF_BOARD_ADMIN = true;
  return { dom, w, vmc: dom.getInternalVMContext() };
}

async function runAll() {
  const out = {};

  // 1. Tile tap opens viewer with Remove; shared item opens on first option in board order; X does not open viewer
  {
    const { w, vmc } = makeDom('http://localhost/app', false);
    const calls = [];
    let current = clone(v4.views.mixed);
    w.fetch = async (url, init) => {
      const method = (init && init.method) || 'GET';
      const body = init && init.body ? JSON.parse(init.body) : null;
      calls.push({ method, url: String(url), body });
      if (method === 'POST' && String(url).endsWith('/keep')) {
        const next = clone(current);
        next.version += 1;
        for (const sid of Object.keys(next.keeps)) {
          if (next.keeps[sid] === body.item_id && !body.keep) delete next.keeps[sid];
        }
        current = next;
        return { ok: true, status: 200, json: async () => ({ status: 'success', board: clone(next) }) };
      }
      return { ok: true, status: 200, json: async () => clone(current) };
    };
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
    await w.openBoardSheet(current.project_id, current.id);

    const openBtn = w.document.querySelector('[data-board-tray-item="j4"] [data-board-tray-open]');
    const callsBeforeTap = calls.length;
    openBtn.click();
    await flush(25);
    const viewer = w.document.querySelector('[data-board-viewer]');
    const viewerKeep = viewer ? viewer.querySelector('[data-board-keep]') : null;
    const tapInfo = {
      tag: openBtn ? openBtn.tagName : null,
      ariaLabel: openBtn ? openBtn.getAttribute('aria-label') : null,
      fetchesOnOpen: calls.length - callsBeforeTap,
      optionId: viewer ? viewer.getAttribute('data-option-id') : null,
      itemId: viewer ? viewer.getAttribute('data-viewer-item-id') : null,
      keepText: viewerKeep ? viewerKeep.textContent.trim() : null,
      keepPressed: viewerKeep ? viewerKeep.getAttribute('aria-pressed') : null,
    };

    // Clicking Remove inside viewer posts keep:false
    const callsBeforeRemove = calls.length;
    viewerKeep.click();
    await flush(35);
    const removeCalls = calls.slice(callsBeforeRemove);
    const keepAfterRemove = w.document.querySelector('[data-board-viewer] [data-board-keep]');
    const afterRemoveInfo = {
      calls: removeCalls,
      keepText: keepAfterRemove ? keepAfterRemove.textContent.trim() : null,
      keepPressed: keepAfterRemove ? keepAfterRemove.getAttribute('aria-pressed') : null,
    };
    w.closeBoardPhotoViewer();
    await flush(25);

    // Clicking X on tile j5 posts keep:false and does NOT open viewer
    const callsBeforeX = calls.length;
    w.document.querySelector('[data-board-tray-item="j5"] [data-board-unkeep]').click();
    await flush(35);
    const xInfo = {
      calls: calls.slice(callsBeforeX),
      viewerOpen: !!w.document.querySelector('[data-board-viewer]'),
    };

    // Shared item (v4.views.options where i2 is in o1, o4, o5) -> opens on first option o1
    current = clone(v4.views.options);
    await w.openBoardSheet(current.project_id, current.id);
    w.document.querySelector('[data-board-tray-item="i2"] [data-board-tray-open]').click();
    await flush(25);
    const sharedViewer = w.document.querySelector('[data-board-viewer]');
    const sharedInfo = {
      optionId: sharedViewer ? sharedViewer.getAttribute('data-option-id') : null,
      itemId: sharedViewer ? sharedViewer.getAttribute('data-viewer-item-id') : null,
    };
    w.close();
    out.tileViewer = { tapInfo, afterRemoveInfo, xInfo, sharedInfo };
  }

  // 2. Tray Buy (parent) and Ask-Buy (child) POST payloads + 409 handling
  {
    const { w, vmc } = makeDom('http://localhost/app', false);
    const calls = [];
    const alerts = [];
    w.showGlobalAlert = (m) => alerts.push(String(m));
    const parentComplete = clone(v4.views.mixed);
    parentComplete.keeps = clone(v4.tray_samples.complete_parent.keeps);
    parentComplete.tray = clone(v4.tray_samples.complete_parent.tray);
    parentComplete.purchase = null;
    let current = clone(parentComplete);
    let next409 = false;
    w.fetch = async (url, init) => {
      const method = (init && init.method) || 'GET';
      const body = init && init.body ? JSON.parse(init.body) : null;
      calls.push({ method, url: String(url), body });
      if (method === 'GET') {
        return { ok: true, status: 200, json: async () => clone(current) };
      }
      if (next409) {
        next409 = false;
        const fresh = clone(current);
        fresh.version += 10;
        fresh.title = 'Band concert outfit (fresh)';
        current = fresh;
        return { ok: false, status: 409, json: async () => ({ message: 'The board changed; look again.', board: clone(fresh) }) };
      }
      if (String(url).endsWith('/ask-buy')) {
        const next = clone(current);
        next.version += 1;
        next.tray = clone(v4.tray_samples.asked_buy_child.tray);
        current = next;
        return { ok: true, status: 200, json: async () => ({ status: 'asked', board: clone(next) }) };
      }
      const next = clone(current);
      next.version += 1;
      next.tray = clone(v4.tray_samples.bought_parent.tray);
      next.purchase = clone(v4.views.mixed.purchase);
      current = next;
      return { ok: true, status: 200, json: async () => ({ status: 'success', board: clone(next) }) };
    };
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);

    // Parent clicks tray Buy this look
    await w.openBoardSheet(current.project_id, current.id);
    const c0 = calls.length;
    w.document.querySelector('[data-board-tray-buy]').click();
    await flush(35);
    const buyCall = calls.slice(c0)[0] || null;
    const buyCalls = calls.slice(c0);
    const boughtBadge = w.document.querySelector('[data-board-tray-action="bought"] [data-board-bought]');
    const buyAfter = {
      text: boughtBadge ? boughtBadge.textContent.trim() : null,
      tag: boughtBadge ? boughtBadge.tagName : null,
      hasBuy: !!w.document.querySelector('[data-board-tray-buy]'),
      hasAsk: !!w.document.querySelector('[data-board-ask-buy]'),
    };

    // 409 on tray Buy
    current = clone(parentComplete);
    await w.openBoardSheet(current.project_id, current.id);
    next409 = true;
    w.document.querySelector('[data-board-tray-buy]').click();
    await flush(35);
    const buy409 = {
      title: w.document.querySelector('.chf-board-title').textContent,
      alerts: alerts.slice(),
    };

    // Child clicks tray Ask a parent to buy
    const childComplete = clone(v4.views.mixed_child);
    childComplete.keeps = clone(v4.tray_samples.complete_child.keeps);
    childComplete.tray = clone(v4.tray_samples.complete_child.tray);
    current = childComplete;
    await w.openBoardSheet(current.project_id, current.id);
    const c1 = calls.length;
    w.document.querySelector('[data-board-ask-buy]').click();
    await flush(35);
    const askBuyCall = calls.slice(c1)[0] || null;
    const askBtnAfter = w.document.querySelector('[data-board-ask-buy]');

    // 409 on ask-buy
    current = clone(childComplete);
    await w.openBoardSheet(current.project_id, current.id);
    alerts.length = 0;
    next409 = true;
    w.document.querySelector('[data-board-ask-buy]').click();
    await flush(35);
    const ask409 = {
      title: w.document.querySelector('.chf-board-title').textContent,
      alerts: alerts.slice(),
    };
    w.close();
    out.trayActions = {
      buyCall,
      buyCalls,
      buyAfter,
      buy409,
      askBuyCall,
      askAfter: askBtnAfter ? { text: askBtnAfter.textContent.trim(), disabled: askBtnAfter.disabled } : null,
      ask409,
    };
  }

  // 3. Admin-only search.link (PWA vs Admin) for BOTH boardFindMoreHtml and blocked tray
  {
    const testEnv = (isAdmin) => {
      const { w, vmc } = makeDom(isAdmin ? 'http://localhost/projects' : 'http://localhost/app', isAdmin);
      new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);
      const offView = clone(v4.views.mixed);
      offView.search = clone(v4.search_samples.off);
      offView.can.find_more = false;
      const d1 = w.document.createElement('div');
      d1.innerHTML = w.boardFindMoreHtml(offView);
      const blockedView = clone(offView);
      blockedView.keeps = clone(v4.tray_samples.blocked_parent.keeps);
      blockedView.tray = clone(v4.tray_samples.blocked_parent.tray);
      const d2 = w.document.createElement('div');
      d2.innerHTML = w.boardTrayHtml(blockedView);
      const res = {
        findMoreText: d1.textContent.trim(),
        findMoreLink: d1.querySelector('a[href]') ? d1.querySelector('a[href]').getAttribute('href') : null,
        trayLineText: d2.querySelector('[data-board-tray-line]') ? d2.querySelector('[data-board-tray-line]').textContent.trim() : null,
        trayLineLink: d2.querySelector('[data-board-tray-line] a[href]') ? d2.querySelector('[data-board-tray-line] a[href]').getAttribute('href') : null,
        trayTotalLinks: d2.querySelectorAll('a[href]').length,
      };
      w.close();
      return res;
    };
    out.adminLink = { pwa: testEnv(false), admin: testEnv(true) };
  }

  // 4. Month vs Day confirm copy on over_adult
  {
    const { w, vmc } = makeDom('http://localhost/app', false);
    const confirms = [];
    const calls = [];
    w.promptConfirm = async (title, msg) => { confirms.push({ title: String(title || ''), msg: String(msg || '') }); return true; };
    let current = clone(v4.views.mixed);
    current.keeps = clone(v4.tray_samples.partial_parent.keeps);
    current.tray = clone(v4.tray_samples.partial_parent.tray);
    current.search = clone(v4.search_samples.over_adult_month);
    current.can.find_more = true;
    w.fetch = async (url, init) => {
      const method = (init && init.method) || 'GET';
      const body = init && init.body ? JSON.parse(init.body) : null;
      calls.push({ method, url: String(url), body });
      if (method === 'GET') return { ok: true, status: 200, json: async () => clone(current) };
      return { ok: true, status: 200, json: async () => ({ status: 'success', board: clone(current) }) };
    };
    new vm.Script(jsSrc, { filename: 'board_sheet.js' }).runInContext(vmc);

    await w.openBoardSheet(current.project_id, current.id);
    const monthBtnLabel = w.document.querySelector('[data-board-find-more]').textContent.trim();
    w.document.querySelector('[data-board-find-more]').click();
    await flush(35);
    const monthConfirm = confirms[0] || null;
    const monthPost = calls.find(c => c.method === 'POST') || null;

    // Now test day reason
    current.search = clone(v4.search_samples.over_adult);
    await w.openBoardSheet(current.project_id, current.id);
    w.document.querySelector('[data-board-find-more]').click();
    await flush(35);
    const dayConfirm = confirms[1] || null;
    w.close();
    out.monthConfirm = { monthBtnLabel, monthConfirm, monthPost, dayConfirm };
  }

  console.log(JSON.stringify(out));
}

runAll().catch(e => { console.error(e && e.stack || e); process.exit(1); });
"""

_V4_RT_CACHE = {}


def _run_v4_runtime():
    if 'v' in _V4_RT_CACHE:
        return _V4_RT_CACHE['v']
    node = shutil.which('node')
    if not node:
        _V4_RT_CACHE['v'] = None
        return None
    tpl_path = os.path.join(TEMPLATES, 'components', 'board_sheet.html')
    js_path = os.path.join(STATIC, 'board_sheet.js')
    script = os.path.join(SCRATCH, 'v4_runtime.js')
    with open(script, 'w', encoding='utf-8') as f:
        f.write(V4_RUNTIME_HARNESS)
    proc = subprocess.run([node, script, tpl_path, js_path, FIXTURE_V4_PATH],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', cwd=SCRATCH, timeout=60)
    check(proc.returncode == 0, f"v4 runtime failed:\n{proc.stderr[-1500:]}")
    _V4_RT_CACHE['v'] = json.loads(proc.stdout.strip().splitlines()[-1])
    return _V4_RT_CACHE['v']


def scenario_mixed_shapes_option_draws_own_items_only():
    v4 = _run_v4()
    if v4 is None:
        return
    screens = {s['optionId']: s for s in v4['dom']['mixedHtml']['screens']}
    check(list(screens) == ['p1', 'p2', 'p3', 'p4'], f"expected 4 mixed screens: {list(screens)}")
    # Dress looks: Dress, Tights, Shoes ONLY (no Top or Skirt)
    for oid, want_ids in (('p1', ['j1', 'j2', 'j3']), ('p2', ['j4', 'j5', 'j6'])):
        items = screens[oid]['items']
        check([i['id'] for i in items] == want_ids, f"{oid} items mismatch: {items}")
        roles = [i['role'] for i in items]
        check(roles == ['Dress', 'Tights', 'Shoes'], f"{oid} roles must be own items only: {roles}")
        check('Top' not in roles and 'Skirt' not in roles, f"{oid} drew unused slot roles: {roles}")
    check("Girls'" in screens['p1']['items'][0]['text'] and C.FIT_LABEL in screens['p1']['items'][0]['text'],
          f"For fact missing on j1: {screens['p1']['items'][0]}")
    # Separates looks: Top, Skirt, Tights, Shoes ONLY (no Dress)
    for oid, want_ids in (('p3', ['j7', 'j8', 'j9', 'j10']), ('p4', ['j11', 'j12', 'j13', 'j14'])):
        items = screens[oid]['items']
        check([i['id'] for i in items] == want_ids, f"{oid} items mismatch: {items}")
        roles = [i['role'] for i in items]
        check(roles == ['Top', 'Skirt', 'Tights', 'Shoes'], f"{oid} roles must be own items only: {roles}")
        check('Dress' not in roles, f"{oid} drew unused Dress role: {roles}")


def scenario_compare_rows_only_used_slots_blank_cell():
    v4 = _run_v4()
    if v4 is None:
        return
    rows = v4['dom']['compareMixedHtml']['tbodyRows']
    labels = [r['label'] for r in rows]
    check(labels == ['Dress', 'Top', 'Skirt', 'Tights', 'Shoes'],
          f"multi-slot compare must draw only used slots (no unused Jacket): {labels}")
    by_label = {r['label']: r['cells'] for r in rows}
    # Dress row: p1/p2 filled, p3/p4 blank (not NOT_FOUND, not em-dash)
    dress_cells = by_label['Dress']
    check(len(dress_cells) == 4, f"expected 4 option columns: {dress_cells}")
    check('Girls knee-length black dress' in dress_cells[0]['text'] and not dress_cells[0]['isBlank'], f"p1 dress: {dress_cells[0]}")
    check('Long-sleeve jersey dress' in dress_cells[1]['text'] and not dress_cells[1]['isBlank'], f"p2 dress: {dress_cells[1]}")
    for idx in (2, 3):
        c = dress_cells[idx]
        check(c['isBlank'] and c['text'] == '' and not c['isMissing'] and C.NOT_FOUND not in c['text'],
              f"separates col {idx} in Dress row must be blank, not NOT_FOUND: {c}")
    # Top and Skirt rows: p1/p2 blank, p3/p4 filled
    for slot_lbl in ('Top', 'Skirt'):
        cells = by_label[slot_lbl]
        for idx in (0, 1):
            c = cells[idx]
            check(c['isBlank'] and c['text'] == '' and not c['isMissing'] and C.NOT_FOUND not in c['text'],
                  f"dress col {idx} in {slot_lbl} row must be blank: {c}")
        for idx in (2, 3):
            check(not cells[idx]['isBlank'] and len(cells[idx]['text']) > 0, f"separates col {idx} in {slot_lbl}: {cells[idx]}")
    # Tights and Shoes: all 4 filled
    for slot_lbl in ('Tights', 'Shoes'):
        check(all(not c['isBlank'] and len(c['text']) > 0 for c in by_label[slot_lbl]),
              f"all 4 options use {slot_lbl}: {by_label[slot_lbl]}")
    # When separates options are dropped, Top and Skirt rows disappear (only used-in-view slots remain)
    dress_only_labels = [r['label'] for r in v4['dom']['compareOnlyDressesHtml']['tbodyRows']]
    check(dress_only_labels == ['Dress', 'Tights', 'Shoes'],
          f"slots used only by dropped options must have no row: {dress_only_labels}")
    # Single-slot compare still keeps NOT_FOUND for missing facts
    single_rows = {r['label']: r['cells'] for r in v4['dom']['compareV4SingleHtml']['tbodyRows']}
    check(single_rows['Ages'][2]['text'] == C.NOT_FOUND and single_rows['Ages'][2]['isMissing'],
          f"single-slot compare must keep NOT_FOUND for missing facts: {single_rows['Ages']}")


def scenario_tray_line_and_button_per_state_parent_and_child():
    v4 = _run_v4()
    if v4 is None:
        return
    for name, sample in FIXTURE_V4['tray_samples'].items():
        d = v4['dom']['tray_' + name]
        t = sample['tray']
        state = t['state']
        action = t['action']
        if state == 'none':
            check(d['trayLine'] is None, f"{name}: none state must draw no status line: {d}")
            check(d['trayTiles'] == [], f"{name}: none state has no tiles: {d}")
            check(d['findMore'] is not None, f"{name}: none state draws Find more as today: {d}")
            continue
        check(d['trayLine'] is not None and d['trayLine']['text'] == t['line'],
              f"{name}: tray line must render verbatim {t['line']!r}, got {d['trayLine']!r}")
        check(len(d['trayTiles']) == t['pieces'], f"{name}: tile count {len(d['trayTiles'])} != {t['pieces']}")
        if action == 'find_more':
            check(d['findMore'] is not None and d['findMoreNote'] is not None, f"{name}: find_more row missing: {d}")
            check(d['trayBuy'] is None and d['askBuy'] is None, f"{name}: unexpected buy/ask button: {d}")
            if name == 'partial_child':
                check(d['findMore']['text'] == C.SEARCH_LABELS['over_child'], f"{name} label: {d['findMore']}")
        elif action == 'buy':
            check(d['trayBuy'] == {'text': C.BUY_LOOK, 'disabled': False}, f"{name}: expected BUY_LOOK button: {d}")
            check(d['findMore'] is None and d['askBuy'] is None, f"{name}: only BUY_LOOK button expected: {d}")
        elif action == 'ask_buy':
            check(d['askBuy'] == {'text': C.ASK_BUY, 'disabled': False}, f"{name}: expected ASK_BUY button: {d}")
            check(d['findMore'] is None and d['trayBuy'] is None, f"{name}: only ASK_BUY button expected: {d}")
        elif action == 'asked_buy':
            check(d['askBuy'] == {'text': C.ASKED_BUY, 'disabled': True}, f"{name}: expected disabled ASKED_BUY button: {d}")
            check(d['findMore'] is None and d['trayBuy'] is None, f"{name}: only ASKED_BUY button expected: {d}")
        elif action == 'bought':
            check(d['trayBadge'] and d['trayBadge']['text'] == C.BOUGHT_LABEL + C.SEPARATOR + FIXTURE_V4['views']['mixed']['purchase']['by_name'],
                  f"{name}: expected BOUGHT_LABEL badge and buyer: {d}")
            check(d['findMore'] is None and d['trayBuy'] is None and d['askBuy'] is None,
                  f"{name}: only BOUGHT_LABEL button expected: {d}")
        else:
            check(d['trayBuy'] is None and d['askBuy'] is None and d['findMore'] is None,
                  f"{name}: action None must draw no button: {d}")
            if state == 'blocked':
                check(len(d['searchOffEls']) == 1, f"{name}: blocked line must not be duplicated: {d['searchOffEls']}")

    # Shortlist tray renders as today (no status line, shortlist tiles + off note)
    sl = v4['dom']['shortlistTrayHtml']
    check(sl['trayLine'] is None and len(sl['trayTiles']) == 2, f"shortlist tray must draw as today: {sl}")

    # Runtime check: tray Buy posts {option_id: null, items: [...], version}, Ask-Buy posts /ask-buy {version}, 409 alerts STALE
    rt = _run_v4_runtime()
    if rt is not None:
        ta = rt['trayActions']
        check(ta['buyCall'] and ta['buyCall']['url'].startswith('../api/projects/') and ta['buyCall']['url'].endswith('/buy')
              and ta['buyCall']['body'] == {'option_id': None, 'items': ['j4', 'j5', 'j6'], 'version': 4},
              f"tray buy POST payload wrong: {ta['buyCall']}")
        check(ta['buy409']['title'] == 'Band concert outfit (fresh)' and C.STALE in ta['buy409']['alerts'],
              f"tray buy 409 must re-render and alert STALE: {ta['buy409']}")
        check(ta['askBuyCall'] and ta['askBuyCall']['url'].startswith('../api/projects/') and ta['askBuyCall']['url'].endswith('/ask-buy')
              and ta['askBuyCall']['body'] == {'version': 4},
              f"tray ask-buy POST payload wrong: {ta['askBuyCall']}")
        check(ta['askAfter'] == {'text': C.ASKED_BUY, 'disabled': True},
              f"ask-buy success must disable button as ASKED_BUY: {ta['askAfter']}")
        check(ta['ask409']['title'] == 'Band concert outfit (fresh)' and C.STALE in ta['ask409']['alerts'],
              f"tray ask-buy 409 must re-render and alert STALE: {ta['ask409']}")


def scenario_tray_bought_draws_chosen_to_buy():
    v4 = _run_v4()
    if v4 is None:
        return
    for name in ('bought_parent', 'bought_child'):
        d = v4['dom']['tray_' + name]
        check(d['trayActionKind'] == 'bought', f"{name}: bought action missing: {d}")
        check(d['trayBadge'] == {
            'text': C.BOUGHT_LABEL + C.SEPARATOR + FIXTURE_V4['views']['mixed']['purchase']['by_name'],
            'tag': 'SPAN', 'classes': 'chf-board-bought-badge',
        }, f"{name}: bought must use the option purchase badge with its buyer: {d}")
        check(d['trayButton'] is None, f"{name}: bought must not be a button")
        for attr in ('data-board-tray-buy', 'data-board-ask-buy', 'data-board-buy'):
            check(attr not in v4['raw']['tray_' + name], f"{name}: bought must not offer Buy/Ask")
    check(v4['dom']['boughtWithoutNameHtml']['trayBadge']['text'] == C.BOUGHT_LABEL,
          'unknown buyer must draw the label without a separator')
    hostile = v4['dom']['boughtHostileNameHtml']['trayBadge']
    check(hostile['text'] == C.BOUGHT_LABEL + C.SEPARATOR + '<img src=x onerror=bad> & "quote"'
          and '<img src=x' not in v4['raw']['boughtHostileNameHtml'], 'buyer must render as escaped text')
    rt = _run_v4_runtime()
    if rt is not None:
        ta = rt['trayActions']
        check(ta['buyAfter'] == {
            'text': C.BOUGHT_LABEL + C.SEPARATOR + FIXTURE_V4['views']['mixed']['purchase']['by_name'],
            'tag': 'SPAN', 'hasBuy': False, 'hasAsk': False,
        },
              f"successful kept buy must redraw Chosen to buy: {ta['buyAfter']}")
        check(ta['buyCalls'] == [ta['buyCall']] and ta['buyCall']['method'] == 'POST',
              f"successful kept buy must use its response with no extra request: {ta['buyCalls']}")


def scenario_tray_tile_fixed_width_and_row_scrolls_at_390():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  skip  playwright not installed — skipping Chromium tray geometry check")
        return
    tpl_raw = read(TEMPLATES, 'components', 'board_sheet.html')
    tpl_clean = re.sub(r'<script[^>]*src=[^>]*></script>', '', tpl_raw, flags=re.I)
    tpl_clean = re.sub(r'\{#[\s\S]*?#\}', '', tpl_clean)
    tpl_clean = re.sub(r'\{%[\s\S]*?%\}', '', tpl_clean)
    tpl_clean = re.sub(r'\{\{[\s\S]*?\}\}', '', tpl_clean)
    js_src = read(STATIC, 'board_sheet.js')

    view_four = json.loads(json.dumps(FIXTURE_V4['views']['mixed']))
    view_four['keeps'] = {'m1': 'j7', 'm2': 'j8', 'm3': 'j9', 'm4': 'j10'}
    view_four['tray'] = {
        'state': 'complete',
        'line': 'Your look: 4 pieces, $103.',
        'action': 'buy',
        'shape': ['m1', 'm2', 'm3', 'm4'],
        'total': {'amount': 103, 'currency': 'USD', 'source': 'page'},
        'pieces': 4,
    }

    html = (
        '<!doctype html><html data-audience="adult"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<style>body{margin:0;font-family:system-ui,-apple-system,sans-serif;}</style>'
        '</head><body>' + tpl_clean + '</body></html>'
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={'width': 390, 'height': 844})
        page.set_content(html)
        page.add_script_tag(content=js_src)
        page.evaluate("""(v) => {
            const ov = document.querySelector('[data-board-sheet]');
            ov.hidden = false;
            ov.setAttribute('data-open', 'true');
            ov.querySelector('[data-board-panel]').innerHTML = window.boardSheetHtml(v);
        }""", view_four)
        got = page.evaluate("""() => {
            const row = document.querySelector('[data-board-tray-items]');
            const tiles = Array.from(document.querySelectorAll('.chf-board-tray-tile'));
            const first = tiles[0];
            const thumb = first ? first.querySelector('.chf-board-tray-thumb') : null;
            const role = first ? first.querySelector('.chf-board-tray-role') : null;
            const title = first ? first.querySelector('.chf-board-tray-title') : null;
            return {
                tileCount: tiles.length,
                widths: tiles.map(t => Math.round(t.getBoundingClientRect().width * 10) / 10),
                flexShrink: first ? getComputedStyle(first).flexShrink : null,
                thumbW: thumb ? Math.round(thumb.getBoundingClientRect().width * 10) / 10 : null,
                thumbH: thumb ? Math.round(thumb.getBoundingClientRect().height * 10) / 10 : null,
                scrollWidth: row ? row.scrollWidth : 0,
                clientWidth: row ? row.clientWidth : 0,
                overflowX: row ? getComputedStyle(row).overflowX : null,
                scrollSnapType: row ? getComputedStyle(row).scrollSnapType : null,
                roleWrap: role ? getComputedStyle(role).whiteSpace : null,
                roleEllipsis: role ? getComputedStyle(role).textOverflow : null,
                titleWrap: title ? getComputedStyle(title).whiteSpace : null,
                titleEllipsis: title ? getComputedStyle(title).textOverflow : null,
            };
        }""")
        browser.close()
    check(got['tileCount'] == 4, f"expected 4 tiles: {got}")
    check(all(abs(w - 148.0) <= 0.5 for w in got['widths']), f"every tile at 390px must be 148px wide: {got}")
    check(got['flexShrink'] == '0', f"tiles must have flex-shrink 0: {got}")
    check(abs(got['thumbW'] - 40.0) <= 0.5 and abs(got['thumbH'] - 40.0) <= 0.5, f"tile thumb must be 40px: {got}")
    check(got['scrollWidth'] > got['clientWidth'], f"4-tile row must scroll sideways at 390px: {got}")
    check(got['overflowX'] == 'auto', f"tray row overflow-x must be auto: {got}")
    check(got['roleWrap'] == 'nowrap' and got['roleEllipsis'] == 'ellipsis', f"role line must ellipsis: {got}")
    check(got['titleWrap'] == 'nowrap' and got['titleEllipsis'] == 'ellipsis', f"title line must ellipsis: {got}")


def scenario_tile_tap_opens_viewer_with_remove():
    rt = _run_v4_runtime()
    if rt is None:
        return
    tv = rt['tileViewer']
    tap = tv['tapInfo']
    check(tap['tag'] == 'BUTTON', f"tile target must be a focusable button: {tap}")
    check(tap['ariaLabel'] and 'Long-sleeve jersey dress' in tap['ariaLabel'],
          f"tile aria-label must include item title: {tap}")
    check(tap['fetchesOnOpen'] == 0, f"tile tap viewer must not fetch: {tap}")
    check(tap['optionId'] == 'p2' and tap['itemId'] == 'j4',
          f"tile tap must open viewer on holding option p2 and item j4: {tap}")
    check(tap['keepText'] == C.REMOVE and tap['keepPressed'] == 'true',
          f"viewer keep control for kept item must read {C.REMOVE!r}: {tap}")
    ar = tv['afterRemoveInfo']
    check(len(ar['calls']) == 1 and ar['calls'][0]['url'].endswith('/keep')
          and ar['calls'][0]['body'] == {'item_id': 'j4', 'keep': False, 'version': 4},
          f"clicking Remove inside viewer must toggle keep off: {ar}")
    check(ar['keepText'] == C.KEEP_LABEL and ar['keepPressed'] == 'false',
          f"after Remove, viewer button flips back to Keep: {ar}")
    xi = tv['xInfo']
    check(xi['viewerOpen'] is False and len(xi['calls']) == 1 and xi['calls'][0]['body']['item_id'] == 'j5'
          and xi['calls'][0]['body']['keep'] is False,
          f"tapping tile X must unkeep without opening viewer: {xi}")
    sh = tv['sharedInfo']
    check(sh['optionId'] == 'o1' and sh['itemId'] == 'i2',
          f"shared kept item i2 must open on first option in board order (o1): {sh}")


def scenario_search_link_only_on_admin():
    rt = _run_v4_runtime()
    if rt is not None:
        pwa = rt['adminLink']['pwa']
        adm = rt['adminLink']['admin']
        check(C.SEARCH_OFF in pwa['findMoreText'] and pwa['findMoreLink'] is None,
              f"PWA boardFindMoreHtml must show plain text with no link: {pwa}")
        check(C.SEARCH_OFF in pwa['trayLineText'] and pwa['trayLineLink'] is None and pwa['trayTotalLinks'] == 0,
              f"PWA blocked tray must show plain text with no link: {pwa}")
        check(C.SEARCH_OFF in adm['findMoreText'] and adm['findMoreLink'] == '../work?tab=projects#missions-settings',
              f"Admin boardFindMoreHtml must wrap note in search.link: {adm}")
        check(C.SEARCH_OFF in adm['trayLineText'] and adm['trayLineLink'] == '../work?tab=projects#missions-settings',
              f"Admin blocked tray must wrap note in search.link: {adm}")
    admin_src = read(TEMPLATES, 'components', 'projects_admin.html')
    check('CHF_BOARD_ADMIN' in admin_src, "projects_admin.html must set window.CHF_BOARD_ADMIN = true")
    check(admin_src.index('CHF_BOARD_ADMIN') < admin_src.index('components/board_sheet.html'),
          "projects_admin.html must set CHF_BOARD_ADMIN before including board_sheet.html")
    app_src = read(TEMPLATES, 'app.html')
    check('CHF_BOARD_ADMIN' not in app_src, "app.html (PWA and wall panel) must never set CHF_BOARD_ADMIN")


def scenario_month_confirm_copy():
    rt = _run_v4_runtime()
    if rt is None:
        return
    mc = rt['monthConfirm']
    check(mc['monthBtnLabel'] == C.SEARCH_LABEL_MONTH, f"month label mismatch: {mc}")
    check(mc['monthConfirm'] and C.FIND_MORE_CONFIRM_MONTH in mc['monthConfirm']['msg'],
          f"month confirm must use FIND_MORE_CONFIRM_MONTH: {mc['monthConfirm']}")
    check(mc['monthPost'] and mc['monthPost']['url'].endswith('/find_more') and mc['monthPost']['body'].get('over_limit') is True,
          f"confirmed month find_more must POST over_limit: true: {mc['monthPost']}")
    check(mc['dayConfirm'] and C.FIND_MORE_CONFIRM.format(n=6) in mc['dayConfirm']['msg'],
          f"day confirm must keep FIND_MORE_CONFIRM: {mc['dayConfirm']}")


def scenario_multi_slot_compare_renders_every_item_in_a_slot():
    v4 = _run_v4()
    if v4 is None:
        return
    d = v4['dom']['compareV3TwoSlotHtml']
    # Only the used slot s0 renders; unused s1 has no row
    check([r['slotId'] for r in d['tbodyRows']] == ['s0'], f"only used slot s0 should render: {d['tbodyRows']}")
    # Every item across all options renders in board order, including both items in o1's first slot
    card_ids = [c['itemId'] for c in d['slotCards']]
    check(card_ids == ['i1', 'i1b', 'i2', 'i3'], f"expected all 4 items in board order: {d['slotCards']}")
    for title in ('Lakeside Day Camp', 'Lakeside Extended Care', 'Maker Camp', 'Nature Explorers'):
        check(title in d['text'], f"missing item title {title!r} in multi-slot compare output")
    # First option's slot cell holds both i1 and i1b in order
    o1_cell_text = d['tbodyRows'][0]['cells'][0]['text']
    check('Lakeside Day Camp' in o1_cell_text and 'Lakeside Extended Care' in o1_cell_text,
          f"option 1 slot cell must contain both items: {o1_cell_text!r}")
    check(o1_cell_text.index('Lakeside Day Camp') < o1_cell_text.index('Lakeside Extended Care'),
          f"option 1 slot cell items out of board order: {o1_cell_text!r}")
    # All 4 Keep controls render (1 per item)
    keep_ids = [k['itemId'] for k in d['keeps']]
    check(keep_ids == ['i1', 'i1b', 'i2', 'i3'], f"expected 4 Keep controls for all 4 items: {d['keeps']}")


def scenario_multi_slot_compare_keeps_photos():
    v4 = _run_v4()
    if v4 is None:
        return
    d = v4['dom']['compareV3TwoSlotHtml']
    thumbs = d['cmpThumbs']
    check(len(thumbs) == 4, f"expected 4 compare thumbs (1 per item), got {len(thumbs)}: {thumbs}")
    imgs = [t for t in thumbs if t['imgSrc']]
    placeholders = [t for t in thumbs if t['hasPlaceholder']]
    check(len(imgs) == 3, f"expected 3 <img> elements (i1, i1b, i2), got {imgs}")
    check(len(placeholders) == 1, f"expected 1 placeholder (i3), got {placeholders}")
    check(len(imgs) + len(placeholders) == 4, f"imgs + placeholders must equal item count (4): {thumbs}")
    for im in imgs:
        check(im['imgKind'] == 'compare' and im['imgInitial'] == '1' and im['imgStore'],
              f"multi-slot compare img must keep compare kind and fallback attrs: {im}")
    check(placeholders[0]['placeholderInitial'] == 'D',
          f"search-only null-image item i3 (Demo Reviews) must keep store initial 'D': {placeholders[0]}")
    # Also verify mixed multi-slot compare (14 items: 12 images + 2 search-only placeholders)
    m_thumbs = v4['dom']['compareMixedHtml']['cmpThumbs']
    m_imgs = [t for t in m_thumbs if t['imgSrc']]
    m_phs = [t for t in m_thumbs if t['hasPlaceholder']]
    check(len(m_thumbs) == 14 and len(m_imgs) == 12 and len(m_phs) == 2,
          f"mixed multi-slot compare must render 12 imgs + 2 placeholders for 14 items: {len(m_thumbs)} ({len(m_imgs)}/{len(m_phs)})")


SCENARIOS = [
    scenario_card_renders,
    scenario_card_hostile_strings,
    scenario_sheet_options_compare_list,
    scenario_sheet_draws_no_controls_when_can_false,
    scenario_done_card_board_line,
    scenario_deep_link_parses,
    scenario_sheet_runtime_and_wiring,
    scenario_fix1_zindex_and_overscroll,
    scenario_fix1_stale_error_does_not_overwrite,
    scenario_fix1_image_paths_held_to_contract,
    scenario_fix1_done_card_null_guard,
    scenario_fix1_deep_link_clear_and_android_back,
    scenario_fix1_focus_trap_restore_and_prompt_escape,
    scenario_fix1_compare_scroll_cue,
    scenario_fix2_stale_board_state_after_reload,
    scenario_fix2_reopen_reconciles_with_history_state,
    scenario_fix2_hash_navigation_into_running_page,
    scenario_v2_search_tag_and_missing_line,
    scenario_v2_open_page_note_and_placeholder_initial,
    scenario_v2_total_about,
    scenario_v2_footer_iframe_sandboxed,
    scenario_v2_hostile_fact_and_note_render_as_text,
    scenario_v2_compare_missing_cell,
    scenario_v2_phone_tel_only_from_page,
    scenario_v1_fixture_renders_as_before,
    scenario_v2_copy_matches_contract_constants,
    scenario_v2_img_error_falls_back_to_initial,
    scenario_v2_compare_single_price_row_with_price_fact,
    scenario_v3_poll_and_reactions,
    scenario_v3_keep_and_tray,
    scenario_v3_dropped_fold_and_restore,
    scenario_v3_find_more_all_six_states,
    scenario_v3_menu_copy_combine_and_copied_from,
    scenario_v3_buy_and_chosen_state,
    scenario_v3_hostile_strings_escaped,
    scenario_no_control_without_can,
    scenario_v3_copy_matches_contract_constants,
    scenario_v3_cards_and_step_link,
    scenario_409_rerenders_and_alerts,
    scenario_footer_sandbox_and_base_target,
    scenario_hero_tiles_carry_item_ids,
    scenario_photo_viewer_html_and_open_at_link,
    scenario_fix_r1_combine_confirm_real_helpers,
    scenario_fix_r1_relative_and_step_urls,
    scenario_fix_r1_compare_and_list_controls,
    scenario_fix_r1_write_lock_ownership,
    scenario_fix_r3_state_model_history_and_argyle,
    scenario_fix_r1_viewer_focus_trap_and_restore,
    scenario_fix_r2_focus_restore_after_redraw,
    scenario_fix_r2_rapid_double_dismissal,
    scenario_mixed_shapes_option_draws_own_items_only,
    scenario_compare_rows_only_used_slots_blank_cell,
    scenario_tray_line_and_button_per_state_parent_and_child,
    scenario_tray_bought_draws_chosen_to_buy,
    scenario_tray_tile_fixed_width_and_row_scrolls_at_390,
    scenario_tile_tap_opens_viewer_with_remove,
    scenario_search_link_only_on_admin,
    scenario_month_confirm_copy,
    scenario_multi_slot_compare_renders_every_item_in_a_slot,
    scenario_multi_slot_compare_keeps_photos,
]

if __name__ == '__main__':
    failed = 0
    try:
        for fn in SCENARIOS:
            try:
                fn()
                print(f"PASS {fn.__name__}")
            except Exception:
                failed += 1
                print(f"FAIL {fn.__name__}")
                traceback.print_exc()
        print(f"\n{len(SCENARIOS) - failed}/{len(SCENARIOS)} scenarios passed")
    finally:
        shutil.rmtree(SCRATCH, ignore_errors=True)
    raise SystemExit(1 if failed else 0)
