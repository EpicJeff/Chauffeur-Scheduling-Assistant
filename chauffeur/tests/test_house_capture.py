"""tools/house_capture.py: the argument parser and the scratch data dir (no browser).

Run from chauffeur/: python tests/test_house_capture.py
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

CHAUFFEUR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(CHAUFFEUR, 'tools'))
sys.path.insert(0, CHAUFFEUR)

import house_capture as C  # noqa: E402

ALL = ['overview', 'pool-house', 'patio-join-outside', 'patio-join-under',
       'front-porch-roofs', 'garage-valley', 'office-wall', 'front-bay', 'dormer-outside',
       'upper-ceiling-east', 'upper-ceiling-north', 'upper-ceiling-hall',
       'tpl-front', 'tpl-front-left', 'tpl-garage', 'tpl-rear-right']


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def rejected(argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try:
            C.parse_args(argv)
        except SystemExit as exc:
            return exc.code != 0, err.getvalue()
    return False, err.getvalue()


def test_parser_accepts_the_views():
    args = C.parse_args(['--house', 'h.json', '--out', 'o'])
    check(args.views == ALL and args.tier == 'high', ('every view by default, tier high', args.views, args.tier))
    args = C.parse_args(['--house', 'h.json', '--out', 'o', '--tier', 'low',
                         '--views', 'overview,patio-join-outside,patio-join-under'])
    check(args.tier == 'low' and args.views == ['overview', 'patio-join-outside', 'patio-join-under'], args)
    check(C.parse_args(['--house', 'h', '--out', 'o', '--views', ','.join(ALL)]).views == ALL, 'every named view parses')
    for name in ALL[-4:]:
        check(C.VIEWS[name][0] == 'house', ('template building id', name))
    template = json.loads((Path(CHAUFFEUR) / 'tests/fixtures/neighbourhood_template_suburban_1990s_a.house.json').read_text(encoding='utf-8'))
    base = template['model']['buildings'][0]['base']
    for name in ('tpl-front', 'tpl-front-left', 'tpl-garage'):
        check(C.VIEWS[name][1][2] + base == 5.5, 'template street view stays at world eye level')
    garage = next(w for w in template['model']['buildings'][0]['walls'] if w['id'] == 'garage-w0')
    check(abs(C.VIEWS['tpl-garage'][2][1] - garage['from'][1] - 9.2) < 1e-7,
          'garage close-up follows the recessed face after recentering')


def test_parser_rejects_an_unknown_view():
    failed, text = rejected(['--house', 'h.json', '--out', 'o', '--views', 'overview,roof-from-mars'])
    check(failed and 'roof-from-mars' in text, ('an unknown view is refused by name', text))
    failed, _ = rejected(['--house', 'h.json', '--out', 'o', '--tier', 'ultra'])
    check(failed, 'an unknown tier is refused')


def test_data_dir_is_fresh_scratch():
    live = os.path.join(CHAUFFEUR, 'data')
    saved = os.environ.get('CHAUFFEUR_DATA_DIR')
    os.environ['CHAUFFEUR_DATA_DIR'] = live
    try:
        first, second = C.scratch_data_dir(), C.scratch_data_dir()
    finally:
        if saved is None:
            os.environ.pop('CHAUFFEUR_DATA_DIR', None)
        else:
            os.environ['CHAUFFEUR_DATA_DIR'] = saved
    try:
        repo = os.path.normcase(os.path.dirname(CHAUFFEUR))
        temp = os.path.normcase(os.path.realpath(tempfile.gettempdir()))
        for path in (first, second):
            real = os.path.normcase(os.path.realpath(path))
            check(os.path.isdir(path) and not os.listdir(path), ('a new, empty folder', path))
            check(real.startswith(temp + os.sep), ('inside the system temp folder', path))
            check(not real.startswith(repo + os.sep), ('outside the repository', path))
            check(real != os.path.normcase(os.path.realpath(live)), ('never the environment data dir', path))
        check(first != second, 'each run gets its own folder')
    finally:
        for path in (first, second):
            os.rmdir(path)


def test_capture_caches_catalogue_bytes_instead_of_test_textures():
    from services import twin_library, twin_store
    fetched = []

    def catalogue(request, timeout):
        fetched.append(request.full_url)
        return io.BytesIO(('catalogue bytes for ' + request.full_url).encode())

    with tempfile.TemporaryDirectory(prefix='chauffeur_capture_assets_') as scratch, \
            patch.object(twin_store, 'DATA_DIR', scratch), \
            patch.object(twin_library, '_urlopen'), patch.object(C, 'urlopen', catalogue):
        C.capture_library(twin_library)
        for mid in ('brown_planks_05', 'bitumen', 'red_brick_03'):
            directory = Path(twin_library.ensure(mid))
            files = twin_library.manifest()[mid]['files']
            for filename, url in files.items():
                check((directory / filename).read_bytes() == ('catalogue bytes for ' + url).encode(),
                      ('capture preserves each actual catalogue file', mid, filename))
            before = len(fetched)
            twin_library.ensure(mid)
            check(len(fetched) == before, 'ordinary cache avoids repeat downloads')
        check(len(set(fetched)) == len(fetched) > 3, 'distinct catalogue assets were requested')


def test_clock_pin_redraws_the_sun_shadow():
    # The viewer redraws the sun shadow at most once a minute; a capture pinning
    # the clock must ask for it now, or the map keeps the real time's sun.
    script = ('let calls=null; globalThis.window={__twin:{setClock:(...a)=>{calls=a;}}};\n'
              f'({C.PIN_CLOCK_JS})({json.dumps(C.DEFAULT_CLOCK)});\n'
              'console.log(JSON.stringify(calls));\n')
    run = subprocess.run(['node', '-'], input=script, capture_output=True, text=True, timeout=60)
    check(run.returncode == 0, ('the pin script runs', run.stderr))
    check(json.loads(run.stdout) == [C.DEFAULT_CLOCK, {'shadows': True}], ('clock and sun shadow pinned', run.stdout))


if __name__ == '__main__':
    tests = [test_parser_accepts_the_views, test_parser_rejects_an_unknown_view, test_data_dir_is_fresh_scratch,
             test_capture_caches_catalogue_bytes_instead_of_test_textures, test_clock_pin_redraws_the_sun_shadow]
    failed = []
    for fn in tests:
        try:
            fn()
        except Exception as exc:
            failed.append(fn.__name__)
            print('  FAIL', fn.__name__, type(exc).__name__, exc)
        else:
            print('  ok  ', fn.__name__)
    print(f'{len(tests) - len(failed)}/{len(tests)} passed')
    sys.exit(1 if failed else 0)
