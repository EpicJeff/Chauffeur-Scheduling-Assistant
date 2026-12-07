"""The yard look contract: field table, validation, merge, and the JS packing."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from services import twin_yard_look as L  # noqa: E402
from twin_editor_dom import run_node  # noqa: E402

DRIVER = r"""
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const M = await import(pathToFileURL(input.module).href);
const F = await import(new URL('./grass_field.js', pathToFileURL(input.module)));
const migrationCases = [
  {density: .2509, scale: .555}, {density: -1, scale: -1}, {density: 99, scale: 99},
  {density: 1, scale: 2, blades_per_sqft: 725, width_mm: 4.321},
  ...Object.keys(M.YARD_LOOK_FIELDS.lawn.type.aliases).map(type => ({type, density: .5, scale: 1})),
  ...Object.keys(F.SPECIES_WIDTH_MM).map(type => ({type, density: .4, scale: 1.23})),
];
const out = {widths: F.SPECIES_WIDTH_MM, widthGain: M.lawnLookVector({})[1],
  migrationCases, migrations: migrationCases.map(values => M.normalizeLook('lawn', values)),
  migrated: M.normalizeLook('lawn', {type: 'fine_fescue', density: .5, scale: 2}),
  fields: M.YARD_LOOK_FIELDS, presets: M.LAWN_PRESETS ?? null,
  aliased: ['lawn', 'fine', 'thick', 'meadow', 'tall', 'zoysia'].map(type => M.normalizeLook('lawn', {type}).type),
  malformedTypes: [['meadow'], {toString: () => 'meadow'}, true, 1, '__proto__'].map(type => M.normalizeLook('lawn', {type})),
  empty: M.siteLook({}), lawnToday: M.lawnLookVector({}), waterToday: M.waterLookVectors({}),
  clamped: M.normalizeLook('lawn', {cut: 9, seed: 3.6, tint: ' #AABBCC ', type: 'bog', density: 'x', extra: 1}),
  water: M.waterLookVectors({flow_dir: 0, flow_speed: 1, waves: 1, clarity: 0}),
  gustOff: M.waterGustGain({}, 12), gustOn: M.waterGustGain({gusts: true}, 6), gustCap: M.waterGustGain({gusts: true}, 99)};
const uniform = () => ({value: {v: null, set(...a) { this.v = a; }}});
const grass = {grassLook: uniform()}, surface = {waterLookA: uniform(), waterLookB: uniform()};
const mats = [{userData: {grassUniforms: grass}}, {userData: {waterSurface: surface}}, {userData: {}}];
const root = {traverse(fn) { for (const material of mats) fn({material}); fn({material: [mats[0]]}); }};
M.applyYardLook(root, {site: {look: {lawn: {cut: .66}, water: {waves: 0}}}});
out.applied = {grass: grass.grassLook.value.v, a: surface.waterLookA.value.v, b: surface.waterLookB.value.v};
console.log(JSON.stringify(out));
"""

failures = []


def check(name, fn):
    try:
        fn()
        print('PASS', name)
    except Exception as exc:  # noqa: BLE001
        failures.append(name)
        print('FAIL', name, repr(exc))


def close(a, b):
    assert len(a) == len(b) and all(abs(x - y) < 1e-9 for x, y in zip(a, b)), (a, b)


def py_normalize():
    assert L.normalize('lawn', {'cut': 5, 'seed': 7.4, 'tint': '#A1B2C3'}) == {'cut': 1.0, 'seed': 7, 'tint': '#a1b2c3'}
    assert L.normalize('water', {'gusts': True, 'flow_dir': -4}) == {'gusts': True, 'flow_dir': 0.0}
    for part, bad in (('lawn', {'nope': 1}), ('lawn', {'cut': 'tall'}), ('lawn', {'type': 'bog'}),
                      ('water', {'gusts': 1}), ('water', {'color': 'blue'}), ('sky', {}), ('lawn', [])):
        try:
            L.normalize(part, bad)
        except ValueError:
            continue
        raise AssertionError(f'accepted {part} {bad}')
    # A type is a blade, not slider values: picking one writes only the type.
    assert not hasattr(L, 'preset') and 'lawn_presets' not in L.FIELDS
    aliases = {'lawn': 'kentucky_bluegrass', 'fine': 'fine_fescue', 'thick': 'st_augustine',
               'meadow': 'perennial_ryegrass', 'tall': 'tall_fescue'}
    for old, new in aliases.items():
        assert L.normalize('lawn', {'type': old}) == {'type': new}, old
    for malformed in (['meadow'], {'type': 'meadow'}, True, 1, '__proto__'):
        try:
            L.normalize('lawn', {'type': malformed})
        except ValueError:
            continue
        raise AssertionError(f'accepted malformed type {malformed!r}')
    assert L.normalize('lawn', {'type': 'zoysia', 'cut': .5}) == {'type': 'zoysia', 'cut': .5}


def py_apply_merges_and_clears():
    site = {'lot': []}
    L.apply(site, 'lawn', {'cut': .5, 'density': .5})
    L.apply(site, 'lawn', {'blades_per_sqft': None, 'variation': 2})
    assert site['look'] == {'lawn': {'cut': .5, 'variation': 2.0}}
    L.apply(site, 'water', {'waves': .2})
    L.apply(site, 'lawn', {}, replace=True)
    assert site['look'] == {'water': {'waves': .2}}
    L.apply(site, 'water', {'waves': None})
    assert 'look' not in site


def py_save_canonicalizes_legacy_type_without_resetting_sliders():
    site = {'look': {'lawn': {'type': 'meadow', 'cut': .7, 'scale': .5}}}
    L.apply(site, 'lawn', {'density': .8})
    assert site['look']['lawn'] == {'type': 'perennial_ryegrass', 'cut': .7, 'width_mm': 1.5, 'blades_per_sqft': 480}
    L.apply(site, 'lawn', {'type': None})
    assert 'type' not in site['look']['lawn']


def py_integer_rounding_matches_js():
    assert L.normalize('lawn', {'seed': 42.5}) == {'seed': 43}


def py_distance_fields_validate_and_clamp():
    near, far = 'blades_near_ft', 'blades_far_ft'
    for key, lo, hi, label in ((near, 2, 200, 'Full density (ft)'), (far, 10, 1000, 'Blade distance (ft)')):
        spec = L.FIELDS['lawn'][key]
        assert spec == dict(kind='number', min=lo, max=hi, default=None, step=.1, scale='log', label=label)
        for bad in ('bad', True, [], {}, float('nan'), float('inf'), 10**400):
            try:
                L.normalize('lawn', {key: bad})
            except ValueError:
                continue
            raise AssertionError(f'accepted invalid distance {key}')
    assert L.normalize('lawn', {near: 200, far: 10}) == {near: 200, far: 300}
    assert L.normalize('lawn', {near: -1, far: 9999}) == {near: 2, far: 1000}
    for a, b, want_a, want_b in ((9.2, 13.8, 9.2, 13.8), (9.3, 10, 9.3, 14),
                                (9.4, 14.1, 9.4, 14.1), (12.345, 20.678, 12.3, 20.7)):
        expected = {near: want_a, far: want_b}
        assert L.normalize('lawn', {near: a, far: b}) == expected
        site = {'look': {'lawn': {near: a, far: b}}}
        L.apply(site, 'lawn', {'cut': .5})
        assert site['look']['lawn'] == {**expected, 'cut': .5}


def py_lawn_units_migrate_and_follow_type():
    # Legacy type aliases resolve their species width during migration.
    assert L.normalize('lawn', {'type': 'fine', 'scale': 1}) == {'type': 'fine_fescue', 'width_mm': 1}
    assert L.normalize('lawn', {'type': 'fine_fescue', 'scale': 2, 'density': .5}) == {
        'type': 'fine_fescue', 'width_mm': 2, 'blades_per_sqft': 300}
    assert L.normalize('lawn', {'scale': 99, 'density': 99}) == {'width_mm': 12, 'blades_per_sqft': 5000}
    assert L.normalize('lawn', {'scale': -1, 'density': -1}) == {'width_mm': .5, 'blades_per_sqft': 25}
    assert L.normalize('lawn', {'scale': .555, 'density': .2509}) == {'width_mm': 1.67, 'blades_per_sqft': 151}
    assert L.normalize('lawn', {'scale': 2, 'density': 1, 'width_mm': 4.321, 'blades_per_sqft': 725}) == {
        'width_mm': 4.321, 'blades_per_sqft': 725}
    site = {'look': {'lawn': {'type': 'fine_fescue', 'scale': 2, 'density': .5}}}
    L.apply(site, 'lawn', {'type': 'st_augustine'})
    assert site['look']['lawn'] == {'type': 'st_augustine', 'width_mm': 2, 'blades_per_sqft': 300}
    L.apply(site, 'lawn', {'scale': .5, 'density': .75})
    assert site['look']['lawn']['width_mm'] == 4.5
    assert site['look']['lawn']['blades_per_sqft'] == 450
    L.apply(site, 'lawn', {'width_mm': None})
    L.apply(site, 'lawn', {'type': 'bermuda'})
    assert 'width_mm' not in site['look']['lawn']
    assert L.species_width_mm(site['look']['lawn']['type']) == 2
    L.apply(site, 'lawn', {'width_mm': 1.234})
    L.apply(site, 'lawn', {'type': 'fine_fescue'})
    assert site['look']['lawn']['width_mm'] == 1.234


def py_huge_integer_is_invalid():
    for key in ('seed', 'cut'):
        try:
            L.normalize('lawn', {key: 10**400})
        except ValueError as exc:
            assert str(exc) == f'{L.FIELDS["lawn"][key]["label"]} has an invalid value.'
        else:
            raise AssertionError(f'accepted huge {key}')


def py_lawn_ops_refuse_invalid_units_before_migration():
    import copy
    for old, new in (('density', 'blades_per_sqft'), ('scale', 'width_mm')):
        for bad in ('bad', True, [], {}, float('nan'), float('inf'), -float('inf'), 10**400):
            for values in ({old: bad}, {old: bad, new: 2}, {old: 1, new: bad}, {new: bad}):
                site = {'look': {'lawn': {'cut': .7, 'type': 'fine_fescue'}}}
                before = copy.deepcopy(site)
                for call in (lambda: L.normalize('lawn', values), lambda: L.apply(site, 'lawn', values)):
                    try:
                        call()
                    except ValueError:
                        pass
                    else:
                        raise AssertionError(f'accepted {values!r}')
                assert site == before
        site = {'look': {'lawn': {old: 1, 'cut': .7}}}
        L.apply(site, 'lawn', {old: None})
        assert site['look']['lawn'] == {'cut': .7}
        assert L.migrate_lawn_look({old: 'bad', 'cut': .7}) == {'cut': .7}
        site = {'look': {'lawn': {old: 'bad', 'cut': .7}}}
        L.apply(site, 'lawn', {'seed': 42})
        assert site['look']['lawn'] == {'cut': .7, 'seed': 42}


def js_contract():
    code, output = run_node(DRIVER, {'module': str(ROOT / 'static/twin/yard_look.js')})
    if code is None:
        print(output)
        return
    assert code == 0, output
    out = json.loads(output.strip().splitlines()[-1])
    fields = json.loads((ROOT / 'static/twin/yard_look_fields.json').read_text(encoding='utf-8'))
    assert out['fields'] == {'lawn': fields['lawn'], 'water': fields['water']}, 'JS table differs from JSON'
    assert out['presets'] is None, 'LAWN_PRESETS is gone: a type no longer writes sliders'
    assert out['aliased'] == ['kentucky_bluegrass', 'fine_fescue', 'st_augustine', 'perennial_ryegrass', 'tall_fescue', 'zoysia'], out['aliased']
    assert out['malformedTypes'] == [{}, {}, {}, {}, {}], out['malformedTypes']
    assert out['widths'] == L.SPECIES_WIDTH_MM
    assert out['migrations'] == [L.normalize('lawn', case) for case in out['migrationCases']]
    assert out['migrated'] == {'type': 'fine_fescue', 'width_mm': 2, 'blades_per_sqft': 300}
    close(out['lawnToday'], [1, 3 / (.046 * 2 * 304.8), 1, 1])
    close(out['waterToday']['a'], [1, 0, 1, 1])
    close(out['waterToday']['b'], [1, 1, 0, 0])
    assert out['empty']['lawn']['type'] == 'kentucky_bluegrass' and out['empty']['water']['gusts'] is False
    assert out['clamped'] == {'seed': 4, 'cut': 1, 'tint': '#aabbcc'}, out['clamped']
    close(out['water']['a'][:1], [0])
    close(out['water']['b'], [2, 1, 1.5, 0])
    assert out['gustOff'] == 1 and out['gustOn'] == 2 and out['gustCap'] == 3
    close(out['applied']['grass'], [2, out['widthGain'], 1, 1])
    close(out['applied']['a'], [1, 0, 1, 1])
    close(out['applied']['b'], [0, 1, 0, 0])


check('python_normalize_clamps_and_refuses', py_normalize)
check('python_apply_merges_and_clears', py_apply_merges_and_clears)
check('python_save_canonicalizes_legacy_type_without_resetting_sliders', py_save_canonicalizes_legacy_type_without_resetting_sliders)
check('python_integer_rounding_matches_js', py_integer_rounding_matches_js)
check('python_distance_fields_validate_and_clamp', py_distance_fields_validate_and_clamp)
check('python_lawn_units_migrate_and_follow_type', py_lawn_units_migrate_and_follow_type)
check('python_huge_integer_is_invalid', py_huge_integer_is_invalid)
check('python_lawn_ops_refuse_invalid_units_before_migration', py_lawn_ops_refuse_invalid_units_before_migration)
check('js_table_matches_json_and_packs_today_as_unit_gains', js_contract)

if __name__ == '__main__':
    sys.exit(1 if failures else 0)
