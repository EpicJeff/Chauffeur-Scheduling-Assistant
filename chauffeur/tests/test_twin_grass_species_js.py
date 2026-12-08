"""Lawn species contract: the blade each type grows, coverage blade counts, triangle cost."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from twin_editor_dom import run_node  # noqa: E402

DRIVER = r"""
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const S = await import(pathToFileURL(input.module).href);
const F = await import(new URL('./grass_field.js', pathToFileURL(input.module)));
const out = {ids: Object.keys(S.GRASS_SPECIES), species: S.GRASS_SPECIES, fallback: S.grassSpecies('bog') === S.GRASS_SPECIES.kentucky_bluegrass,
  triangles: {}, coverage: {}, tops: {}, lean: [5, 12, 3, 8, 4, 7, 1].map(S.leanStep),
  bluegrass: S.bladeLayout(S.GRASS_SPECIES.kentucky_bluegrass), layoutCounts: {}, unitWidths: {}};
for (const [id, sp] of Object.entries(S.GRASS_SPECIES)) {
  out.triangles[id] = S.clumpTriangles(sp);
  out.coverage[id] = [1, 2, .75, .5, .2, 0, NaN].map(s => S.coverageBlades(sp, s));
  out.tops[id] = S.speciesTop(sp);
  out.layoutCounts[id] = S.bladeLayout(sp, S.coverageBlades(sp, .5)).length;
  out.unitWidths[id] = [.5, F.speciesWidthMm(id), 12].map(mm => {
    const gain = F.widthGain(sp, mm);
    return {mm, drawn: Math.max(...sp.rows.map(row => row[1])) * 2 * 304.8 * gain,
      blades: S.coverageBlades(sp, gain)};
  });
}
// Today's bladeGeometry() placement, written out.
out.today = Array.from({length: 5}, (_, b) => {
  const a = b * 2.39996, reach = .13 * Math.sqrt((b + .5) / 5);
  return {angle: a, ox: Math.cos(a + 1.1) * reach, oz: Math.sin(a + 1.1) * reach,
    height: .29 + b * .0175, lean: .1 + .08 * ((b * 3) % 5) / 5};
});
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


_OUT = {}


def out():
    if 'value' not in _OUT:
        code, output = run_node(DRIVER, {'module': str(ROOT / 'static/twin/yard_grass_species.js')})
        assert code == 0, output
        _OUT['value'] = json.loads(output.strip().splitlines()[-1])
    return _OUT['value']


def species_match_the_type_choices():
    fields = json.loads((ROOT / 'static/twin/yard_look_fields.json').read_text(encoding='utf-8'))
    spec = fields['lawn']['type']
    assert out()['ids'] == spec['choices'], (out()['ids'], spec['choices'])
    assert set(spec['labels']) == set(spec['choices'])
    assert spec['default'] == 'kentucky_bluegrass'
    assert set(spec['aliases'].values()) <= set(spec['choices'])
    assert out()['fallback'] is True


def bluegrass_is_todays_clump():
    sp = out()['species']['kentucky_bluegrass']
    assert sp['blades'] == 5 and sp['rows'] == [[0, .046], [.6, .038], [1, 0]] and sp['colour'] == [1, 1, 1]
    for got, want in zip(out()['bluegrass'], out()['today']):
        for key, value in want.items():
            assert abs(got[key] - value) < 1e-12, (key, got, want)
    assert out()['triangles']['kentucky_bluegrass'] == 15


def triangle_cost_matches_the_design():
    assert out()['triangles'] == {
        'kentucky_bluegrass': 15, 'perennial_ryegrass': 21, 'fine_fescue': 12, 'tall_fescue': 12,
        'bermuda': 16, 'zoysia': 24, 'st_augustine': 12, 'centipede': 15}, out()['triangles']


def every_profile_is_well_formed():
    for sid, sp in out()['species'].items():
        rows = sp['rows']
        assert rows[0][0] == 0 and rows[-1][0] == 1 and rows[0][1] > 0, sid
        assert all(a[0] < b[0] for a, b in zip(rows, rows[1:])), sid
        assert all(r[1] >= 0 for r in rows) and all(r[1] > 0 for r in rows[:-1]), sid
        assert len(sp['colour']) == 3 and all(.8 <= c <= 1.2 for c in sp['colour']), sid
        assert sp['blades'] >= 1 and sp['reach'] > 0 and sp['height'] > 0, sid
        # Culling bounds assume no blade taller than this before Cut.
        assert out()['tops'][sid] <= .4, (sid, out()['tops'][sid])


def coverage_adds_blades_for_thin_blades_only():
    for sid, counts in out()['coverage'].items():
        n = out()['species'][sid]['blades']
        one, two, three_quarters, half, fifth, zero, nan = counts
        assert one == n and two == n and zero == n and nan == n, (sid, counts)
        assert three_quarters == -(-n * 4 // 3), (sid, counts)
        assert half == 2 * n, (sid, counts)
        assert fifth == 3 * n, (sid, counts)
        assert out()['layoutCounts'][sid] == 2 * n


def lean_step_visits_every_blade():
    assert out()['lean'] == [3, 5, 4, 3, 3, 3, 3], out()['lean']


def widths_are_real_mm_and_coverage_uses_gain():
    for sid, widths in out()['unitWidths'].items():
        species = out()['species'][sid]
        for width in widths:
            assert abs(width['drawn'] - width['mm']) < 1e-12, (sid, width)
            assert species['blades'] <= width['blades'] <= 3 * species['blades']


check('species_match_the_type_choices', species_match_the_type_choices)
check('bluegrass_is_todays_clump', bluegrass_is_todays_clump)
check('triangle_cost_matches_the_design', triangle_cost_matches_the_design)
check('every_profile_is_well_formed', every_profile_is_well_formed)
check('coverage_adds_blades_for_thin_blades_only', coverage_adds_blades_for_thin_blades_only)
check('lean_step_visits_every_blade', lean_step_visits_every_blade)
check('widths_are_real_mm_and_coverage_uses_gain', widths_are_real_mm_and_coverage_uses_gain)

if __name__ == '__main__':
    sys.exit(1 if failures else 0)
