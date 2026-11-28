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
FIXTURE = json.load(open(FIXTURE_PATH, encoding='utf-8'))
FIXTURE_V2 = json.load(open(FIXTURE_V2_PATH, encoding='utf-8'))
SCRATCH = tempfile.mkdtemp(prefix='chauffeur_board_sheet_render_')

# Byte-for-byte SHA-256 digests of slice-1 renders (board_view_v1.json) before v2 edits.
V1_RENDER_SHA256 = {
    'optionsHtml': '30a59f382093a4cc2abf7c6e2faca61db6b1211d7324011405c42b1a846b588f',
    'compareHtml': 'd8d4386fa3ae99e542cea6e4c9dbe58f959884af7794246048a57895fbe04728',
    'listHtml': 'ed22c2bb909027a18f28fc7e8c3c2f531f71a9de9c27eab2a4112ac2d8f1f67d',
    'hero1': '5b1ffb96225b2f1bba76c2afb0641dba2e87dbaf2e586f46d9b842eb7f7c9ad9',
    'hero2': '209032295e92dc8260b137994ccacdf025885d825df53d0d29e0d8e21f1bbbee',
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
    // Intercept history.back to deliver the late popstate with the underlying 'home' state asynchronously
    w2.history.back = () => {
      setTimeout(() => {
        w2.dispatchEvent(new w2.PopStateEvent('popstate', { state: { marker: 'home' } }));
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
    const nativeTextAfterPop = ov1.textContent.slice(0, 120);
    // Closing the reopened sheet afterwards returns cleanly to home
    const pClose2 = nextEvent(w, 'popstate');
    w.document.querySelector('[data-board-close]').click();
    await pClose2;
    await flush(40);
    out.fastReopen = {
      nativePopFired: popRes.fired,
      nativePopState: popRes.state,
      nativeHidden: nativeHiddenAfterPop,
      nativeText: nativeTextAfterPop,
      nativeStateAfterSecondClose: w.history.state,
      latePopHidden: ov2.hidden,
      latePopText: ov2.textContent.slice(0, 120),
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


def scenario_fix2_fast_reopen_survives_late_popstate():
    got = _run_fix2()
    if got is None:
        return
    fr = got['fastReopen']
    check(fr['nativeHidden'] is False, f"sheet must stay open after fast reopen (native jsdom): {fr}")
    check(fr['nativeStateAfterSecondClose'] and fr['nativeStateAfterSecondClose'].get('marker') == 'home',
          f"closing reopened sheet afterwards must land back on home: {fr}")
    check(fr['latePopHidden'] is False, f"sheet must stay open when late popstate from close arrives: {fr}")
    check('Summer camp' in fr['latePopText'] or 'Lakeside' in fr['latePopText'],
          f"reopened compare board should remain rendered: {fr}")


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
  const items = Array.from(doc.querySelectorAll('[data-board-item-id]')).map(el => ({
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
    check('allow-popups' in tokens, f"footer iframe sandbox must include allow-popups: {fr['sandbox']!r}")
    check('allow-scripts' not in tokens and 'allow-same-origin' not in tokens,
          f"footer iframe sandbox must never allow scripts or same-origin: {fr['sandbox']!r}")
    check(fr['srcdoc'] == FIXTURE_V2['views']['options']['search_footers'][0],
          f"footer srcdoc must match search_footers[0] verbatim")
    check(opt['scripts'] == 0 and not opt['inlineHandlers'],
          f"footer must not inject scripts or inline handlers into outer DOM")

    for empty_key in ('compareHtml', 'contactHtml', 'listHtml'):
        d = v2['dom'][empty_key]
        check(not d['iframes'] and not d['hasFooterWrap'], f"{empty_key} with empty search_footers must emit no iframe")

    hostile = v2['dom']['hostileFooterHtml']
    check(hostile['scripts'] == 0 and not hostile['inlineHandlers'],
          f"hostile footer escaped srcdoc boundary: scripts={hostile['scripts']} handlers={hostile['inlineHandlers']}")
    check(len(hostile['iframes']) == 1 and hostile['iframes'][0]['sandbox'] == 'allow-popups',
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
    scenario_fix2_fast_reopen_survives_late_popstate,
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
