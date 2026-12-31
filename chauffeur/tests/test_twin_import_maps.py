"""Every module the 3D house and its editor import is versioned in the page's import map.

A module missing from the map loads by its bare URL, so a browser that cached the
old copy keeps it after an update. When that stale copy lacks an export the new
code imports, the whole page fails to load ("The house preview could not load.",
v2.499.795: twin_roof.js and twin_ground.js were missing). Clean test browsers
never see it, so this walks the real import graph from each page's entry modules
and checks every module against the map the template writes.

Run: python tests/test_twin_import_maps.py
"""
import os
import re
import json
import shutil
import subprocess
import sys

from jinja2 import Environment

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STATIC = os.path.join(ROOT, 'static')
IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s+)['"](\.{1,2}/[^'"]+\.js)['"]""")
WORKER = re.compile(r"""new\s+URL\(\s*['"](\.{1,2}/[^'"]+\.js)['"]\s*,\s*import\.meta\.url""")


def graph(entries):
    seen, stack = set(), [os.path.normpath(os.path.join(STATIC, e)) for e in entries]
    while stack:
        path = stack.pop()
        if path in seen:
            continue
        if not os.path.exists(path):
            raise AssertionError(f'an import points at a missing file: {os.path.relpath(path, STATIC)}')
        seen.add(path)
        source = open(path, encoding='utf-8').read()
        for rel in IMPORT.findall(source) + WORKER.findall(source):
            stack.append(os.path.normpath(os.path.join(os.path.dirname(path), rel)))
    return {os.path.relpath(p, STATIC).replace(os.sep, '/') for p in seen}


def twin_modules():
    """What main._twin_modules() lists: every .js under static/twin."""
    root = os.path.join(STATIC, 'twin')
    return sorted(os.path.relpath(os.path.join(folder, name), root).replace(os.sep, '/')[:-3]
                  for folder, _, files in os.walk(root) for name in files if name.endswith('.js'))


def mapped(template):
    """Every static/... .js path the template versions: literal entries and for-loops."""
    text = open(os.path.join(ROOT, 'templates', template), encoding='utf-8').read()
    paths = set(re.findall(r"'static/([A-Za-z0-9_./-]+\.js)'\s*\|\s*ver", text))
    if re.search(r"\{%\s*for name in twin_modules\(\)\s*%\}.*?\('static/twin/'\s*~\s*name\s*~\s*'\.js'\)\s*\|\s*ver", text, re.S):
        paths.update(f'twin/{name}.js' for name in twin_modules())
    for names, prefix in re.findall(
            r"\{%\s*for name in \[([^\]]*)\]\s*%\}.*?\('static/([A-Za-z0-9_./-]*)'\s*~\s*name\s*~\s*'\.js'\)",
            text, re.S):
        for name in re.findall(r"'([^']+)'", names):
            paths.add(f'{prefix}{name}.js')
    return paths


def check_page(template, entries):
    needed = graph(entries)
    have = mapped(template)
    assert 'twin/live/light_colours.js' in have, f'{template}: pure light colour resolver must be versioned'
    # three and its addons are mapped by bare specifier ('three'), not by path.
    missing = sorted(p for p in needed if p not in have and not p.startswith('vendor/three'))
    assert not missing, f'{template}: modules imported but not versioned in the import map: {missing}'
    return len(needed)


def test_house_twin_page():
    return check_page('house_twin.html', ['twin/viewer_start.js', 'twin/twin_view.js', 'twin/cooked/viewer.js'])


def test_house_editor_page():
    text = open(os.path.join(ROOT, 'templates', 'house_editor.html'), encoding='utf-8').read()
    entries = sorted(set(re.findall(r"import\(window\.chfBase \+ \{\{ '(static/twin/[A-Za-z0-9_./-]+\.js)'", text)))
    entries = [e[len('static/'):] for e in entries] or ['twin/editor/editor.js']
    return check_page('house_editor.html', entries + ['twin/editor/editor.js'])


def test_house_library_page():
    return check_page('house_library.html', ['twin/library_page/page.js'])


def test_rendered_pages_version_every_twin_module():
    # The real routes render the generated loop: every module, each with its own version.
    sys.path.insert(0, HERE)
    from test_twin_ha_routes import Ctx, seed
    seed()
    names = twin_modules()
    assert 'post' in names and 'reflection_probes' in names
    with Ctx() as c:
        for path in ['/house/twin', '/house/editor', '/house/library']:
            page = c.client.get(path, headers=c.mum)
            assert page.status_code == 200, f'{path}: {page.status_code}'
            missing = [n for n in names if f'static/twin/{n}.js?v=' not in page.text]
            assert not missing, f'{path}: not versioned in the rendered import map: {missing}'
    return len(names)


def test_lod_worker_urls():
    # A worker cannot see an import map. Execute the actual rendered config
    # against trailing-slash and HA ingress pages, using a distinct ver per file.
    node = shutil.which('node')
    assert node, 'Node is required to verify the worker URL configuration'
    env = Environment()
    env.filters['ver'] = lambda path: path + '?v=' + ('worker123' if path.endswith('/lod_worker.js') else 'wasm456')
    scripts = []
    for template, page in [('house_editor.html', 'editor'), ('house_twin.html', 'twin')]:
        text = open(os.path.join(ROOT, 'templates', template), encoding='utf-8').read()
        config = re.search(r'window\.chfLodWorker = \{.*?\n    \};', text, re.S)
        assert config, f'{template}: missing explicit versioned worker configuration'
        rendered = env.from_string(config.group()).render()
        for prefix in ['', '/api/hassio_ingress/session']:
            for slash in ['', '/']:
                href = f'https://house.test{prefix}/house/{page}{slash}'
                base = '../../' if slash else '../'
                scripts.append(f'''{{
                  const location={{href:{json.dumps(href)}}},window={{chfBase:{json.dumps(base)}}};
                  {rendered}
                  assert.equal(window.chfLodWorker.worker, 'https://house.test{prefix}/static/twin/lod_worker.js?v=worker123');
                  assert.equal(window.chfLodWorker.simplifier, 'https://house.test{prefix}/static/vendor/meshoptimizer-1.3.0/meshopt_simplifier.js?v=wasm456');
                }}''')
    result = subprocess.run([node, '--input-type=module', '-e', "import assert from 'node:assert/strict';\n" + '\n'.join(scripts)],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return len(scripts)


def test_worker_import_graphs():
    # Workers have no import map. Follow the files they actually load, including
    # classic-worker glue and transitive dynamic imports, before checking leaves.
    imports = re.compile(r'''(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s+|\bimportScripts\s*\(\s*)['"]([^'"]+)['"]''')
    seen, stack = set(), [os.path.join(STATIC, 'twin', p) for p in
                         ['bake/codec_worker.js', 'bake/atlas_worker.js', 'lod_worker.js']]
    while stack:
        path = os.path.normpath(stack.pop())
        if path in seen:
            continue
        seen.add(path)
        source = open(path, encoding='utf-8').read()
        # Generated wasm glue contains CommonJS strings, not ES imports. Strip
        # comments so prose such as "import 'three'" cannot masquerade as code.
        source = re.sub(r"""('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`)|/\*.*?\*/|//[^\n]*""",
                        lambda m: m.group(1) or '', source, flags=re.S)
        for expression in re.findall(r'\bimport\s*\(([^)]*)\)', source):
            if expression.strip().startswith(("'", '"')):
                continue
            # LOD imports the explicit URL passed by the page. Walk its real
            # configured on-disk target too, rather than ignoring variable imports.
            assert os.path.basename(path) == 'lod_worker.js' and expression.strip() == 'simplifierUrl', f'unresolved worker import: {path}: {expression}'
            targets = set()
            for template in ['house_editor.html', 'house_twin.html']:
                text = open(os.path.join(ROOT, 'templates', template), encoding='utf-8').read()
                config = re.search(r'window\.chfLodWorker = \{.*?\n    \};', text, re.S).group()
                targets.update(re.findall(r"'static/([^']*meshopt_simplifier\.js)'", config))
            assert targets, 'LOD dynamic import must have a known configured target'
            stack.extend(os.path.join(STATIC, target) for target in targets)
        for spec in imports.findall(source):
            assert spec.startswith(('./', '../', '/')), f'{os.path.relpath(path, STATIC)}: worker cannot resolve {spec!r}'
            target = os.path.join(STATIC, spec.removeprefix('/static/')) if spec.startswith('/') else os.path.join(os.path.dirname(path), spec)
            stack.append(target.split('?')[0])
    return len(seen)


def test_no_module_name_a_content_blocker_refuses():
    # Privacy filter lists (EasyPrivacy and the browsers that ship it) refuse any URL
    # ending in names like /fingerprint.js, so a module with such a name never loads.
    refused = re.compile(r'(^|[/_.-])(fingerprint|fingerprint2|analytics|tracking|tracker|telemetry|beacon|adsbygoogle|pixel)(\.min)?\.m?js$', re.I)
    static = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static')
    names = [os.path.relpath(os.path.join(folder, name), static).replace(os.sep, '/')
             for folder, _, files in os.walk(static) for name in files if name.endswith(('.js', '.mjs'))]
    bad = [name for name in names if refused.search(name)]
    assert not bad, f'content blockers refuse these file names: {bad}'
    assert refused.search('twin/bake/fingerprint.js') and not refused.search('twin/bake/geometry_key.js')
    return len(names)


if __name__ == '__main__':
    tests = [test_house_twin_page, test_house_editor_page, test_house_library_page,
             test_rendered_pages_version_every_twin_module, test_lod_worker_urls,
             test_worker_import_graphs, test_no_module_name_a_content_blocker_refuses]
    passed = 0
    for fn in tests:
        try:
            n = fn()
            passed += 1
            print(f'  ok   {fn.__name__} ({n} modules)')
        except AssertionError as exc:
            print(f'  FAIL {fn.__name__}: {exc}')
    print(f'{passed}/{len(tests)} import-map checks passed')
    sys.exit(0 if passed == len(tests) else 1)
