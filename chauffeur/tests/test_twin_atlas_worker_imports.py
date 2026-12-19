"""Module workers get no import map: every module the atlas worker loads must use
relative imports only. A bare 'three' anywhere in its graph fails every bake
with "Atlas worker failed." in the browser, while Node-based tests still pass."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'static' / 'twin'
IMPORT = re.compile(r"""(?:^|[\s;])(?:import|export)\s[^'"]*?from\s*['"]([^'"]+)['"]|(?:^|[\s;])import\s*['"]([^'"]+)['"]|import\(\s*['"]([^'"]+)['"]\s*\)""", re.M)


def worker_graph(entry):
    seen, bare, stack = set(), [], [entry.resolve()]
    while stack:
        path = stack.pop()
        if path in seen or not path.exists():
            continue
        seen.add(path)
        for match in IMPORT.finditer(path.read_text(encoding='utf-8')):
            spec = next(s for s in match.groups() if s)
            if spec.startswith('.'):
                stack.append((path.parent / spec.split('?')[0]).resolve())
            else:
                bare.append(f'{path.relative_to(ROOT.parent.parent)}: {spec}')
    return seen, bare


def test_atlas_worker_graph_has_no_bare_imports():
    seen, bare = worker_graph(ROOT / 'bake' / 'atlas_worker.js')
    assert len(seen) > 5, seen
    assert not bare, 'Atlas worker graph imports through the page import map:\n' + '\n'.join(bare)


def test_atlas_does_not_reach_key_inputs():
    seen, _ = worker_graph(ROOT / 'bake' / 'atlas_worker.js')
    assert (ROOT / 'bake' / 'key_inputs.js').resolve() not in seen


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
            print('ok', name)
