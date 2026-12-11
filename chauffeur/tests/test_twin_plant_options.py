"""Plant species contract: one range table, the same cleaner on the server and in the page."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from services import twin_plants
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]

CASES = [
    {'branch': {'levels': 2.6, 'length': {'0': 500}, 'sections': {'1': 7.4}}},
    {'leaves': {'type': 'aspen', 'count': -3, 'tint': 0x88cc44}, 'bark': {'flatShading': True}},
    {'type': 'evergreen', 'branch': {'force': {'strength': 0.5, 'direction': {'y': 1}}}},
    {'branch': {'children': {'3': 4}}},            # level 3 has no children setting
    {'leaves': {'type': 'maple'}},
    {'bark': {'tint': -1}},
    {'bark': {'textured': 1}},
    {'leaves': {'size': 'big'}},
    {'trellis': {'enabled': True}},
    [],
]

DRIVER = r"""
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const input = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const mod = await import(pathToFileURL(input.root + '/static/twin/plant_species.js'));
const table = (await import(pathToFileURL(input.root + '/static/twin/plant_options.js'))).default;
const answers = input.cases.map(c => { try { return { ok: mod.cleanOptions(c) }; } catch (e) { return { error: e.message }; } });
const key = [
  mod.plantLookKey({ preset: 'Oak Medium' }, {}),
  mod.plantLookKey({ preset: 'Oak Medium', species: 'plant-a' }, { 'plant-a': { id: 'plant-a', revision: 3 } }),
  mod.plantLookKey({ preset: 'Oak Medium', species: 'plant-gone' }, { 'plant-a': { id: 'plant-a', revision: 3 } }),
];
console.log(JSON.stringify({ answers, table, key }));
"""


def python_answer(case):
    try:
        return {'ok': twin_plants.clean_options(case)}
    except ValueError as exc:
        return {'error': str(exc)}


def main():
    table = json.loads((ROOT / 'static/twin/plant_options.json').read_text(encoding='utf-8'))
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'cases': CASES})
    if code is None:
        print(out)
        return
    assert code == 0, out
    result = json.loads(out.strip().splitlines()[-1])
    assert result['table'] == table, 'plant_options.js drifted from plant_options.json'
    expected = [python_answer(case) for case in CASES]
    for case, js, py in zip(CASES, result['answers'], expected):
        # JSON has one number type: compare values, not int/float spelling.
        assert json.dumps(js, sort_keys=True) == json.dumps(py, sort_keys=True) or js == py, (case, js, py)
    assert expected[0]['ok'] == {'branch': {'levels': 3, 'length': {'0': 100.0}, 'sections': {'1': 7}}}, expected[0]
    assert expected[1]['ok']['leaves']['count'] == 0
    assert expected[2]['ok']['branch']['force']['strength'] == 0.1
    for index in range(3, len(CASES)):
        assert 'error' in expected[index], (CASES[index], expected[index])
    assert result['key'] == ['Oak Medium', 'plant-a@3', 'Oak Medium'], result['key']
    print('ok test_twin_plant_options')


if __name__ == '__main__':
    main()
