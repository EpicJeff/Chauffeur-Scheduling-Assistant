"""The live harness household keeps its scene, batches and atlas without overrides."""
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(os.environ.get('CHAUFFEUR_TEST_BASELINE_ROOT', Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT))
os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_surface_household_')
from services import twin_model_bridge as bridge
from test_twin_tree_once_js import PREFIX
from twin_editor_dom import run_node

DRIVER = PREFIX + r"""
const {createHash} = await import('node:crypto');
const {buildTwin} = await import(file('static/twin/twin_generator.js'));
const {buildYard} = await import(file('static/twin/twin_yard.js'));
const {buildAtlas} = await import(file('static/twin/bake/atlas.js'));
const hash=value=>createHash('sha256').update(JSON.stringify(value)).digest('hex');
const bytes=a=>a ? createHash('sha256').update(new Uint8Array(a.buffer,a.byteOffset,a.byteLength)).digest('hex') : null;
for (const tier of ['low','high']) {
 const house=buildTwin(input.plan,input.kit,tier,{viewing:true});await house.ready;
 const yard=await buildYard(input.plan,input.kit,tier,{viewing:true});house.root.add(yard.group);
 house.root.updateMatrixWorld(true);
 const geometry=[], materials=[], unique=new Set();let draws=0;
 house.root.traverseVisible(o=>{
  if(!o.isMesh||o.layers.isEnabled(31))return;
  const mats=Array.isArray(o.material)?o.material:[o.material];mats.forEach(m=>unique.add(m.uuid));
  draws+=Array.isArray(o.material)?o.geometry.groups.filter(g=>o.material[g.materialIndex]?.visible).length:Number(o.material.visible);
  geometry.push([Object.fromEntries(Object.entries(o.geometry.attributes).map(([k,a])=>[k,bytes(a.array)])),
    bytes(o.geometry.index?.array),o.geometry.groups,o.matrixWorld.elements,bytes(o.instanceMatrix?.array)]);
  materials.push(mats.map(m=>[m.name,m.userData.materialKey??null,m.color?.getHex(),m.transparent,m.opacity,m.side,m.depthWrite]));
 });
 const atlas=buildAtlas(house.root,input.plan,{room:{density:1,page:1024,gutter:2}});
 const layout={key:atlas.key,pages:atlas.room.pages,rooms:atlas.room.rooms,
   charts:atlas.room.charts.map(c=>({id:c.id,key:c.key,page:c.page,rect:c.rect,room:c.room,density:c.density,faces:c.faces}))};
 console.log(JSON.stringify({tier,geometry:hash(geometry),materials:hash(materials),instances:unique.size,draws,atlas:hash(layout),atlasKey:atlas.key}));
}
"""


def census():
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    plan = bridge.flatten(bridge.assemble(fixture)[0])
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'plan': plan, 'kit': kit}, timeout=300)
    assert code == 0, output
    return [json.loads(line) for line in output.splitlines() if line.startswith('{"tier"')]


if __name__ == '__main__':
    got = census()
    print(json.dumps(got, indent=2))
    if '--census' not in sys.argv:
        # Updated for v2.499.949 (weatherOpen vertex attr, 029da6d5), v2.499.953 (28621a71: high lawn split into
        # 24 culled tile InstancedMeshes -> +23 draws and +23 duplicate 'yard blades' per-mesh entries in `materials`;
        # collapsing those 24 entries back to 1 yields the exact pre-28621a71 SHA-256 aae1cf53...), v2.499.964
        # (reach-atlas-12 4/ft outdoor bake density, ff4d70a7), and wet-sun-edges (exact projected roof drip-line
        # clipping on horizontal ground/hardscape/porch faces; every house rebakes once). Material hashes and
        # draw calls (121/182) are unchanged. Wet receivers reuses the ordinary coping
        # material rather than an underwater clone: instances drop 41/45 -> 40/44; atlas is unchanged.
        # Real doors and every opening window_frame leave the atlas on every tier; draws stay unchanged.
        # Meeting-rail caps and narrower sash tracks change geometry only; atlas, materials and draws stay pinned.
        # The previous 84e5... atlas key and 132 low-tier draws were already stale on main.
        # Main's 0d274d84f roof-solid clipping merge first moved the atlas key to 4114....
        # Main's c567390db batched Low plant cards, reducing 132 draws to 103.
        # This build's continuing-wall fix changes geometry and the atlas from main at 6b63a9331.
        # Materials, instance counts and draw counts match that main revision.
        expected = [
            {'tier': 'low', 'geometry': 'fa8dafc685a0e49d299781ab99fee48427356c98ee5f1c7c7624b67f547f5d40',
             'materials': '97d8e50457269d9f94e2a2517f0a1b8fd4d4f6269523234b69af977455d3eb5f',
             'instances': 42, 'draws': 103, 'atlas': 'c920253b2deb3b4b42008b3f4ea83bcc45eb83d064c60ff9ebdc32fbab63b411',
             'atlasKey': '02a65fb59046ea9f0ccef26b7456b057'},
            {'tier': 'high', 'geometry': '07b7d448e07840b439fd70bf50ed48b8e31bc5835a786321e6e5903c867fccd9',
             'materials': 'c45be3b4acb57a451805b61982c693e4601a71b68b20273e40e0321553f78508',
             'instances': 51, 'draws': 177, 'atlas': 'adae1918ac9fb6ce446940067ca1721ffd74b40a414156f924e5eac45cf1607a',
             'atlasKey': '02a65fb59046ea9f0ccef26b7456b057'},
        ]
        # The editor's cheap freshness compares BAKE_GENERATOR_VERSION, not the atlas key. When the
        # pinned keys move, the generator stamp must move with them, or the editor chip says up to date
        # while every viewer 404s on the new key. Re-pin both together.
        import re
        PINNED_GENERATOR = 'windows-wall-cap-1'
        generator = re.search(r"BAKE_GENERATOR_VERSION = '([^']+)'",
                              (ROOT / 'static/twin/bake/key_inputs.js').read_text(encoding='utf-8')).group(1)
        keys_moved = [g.get('atlasKey') for g in got] != [e.get('atlasKey') for e in expected]
        assert not (keys_moved and generator == PINNED_GENERATOR), (
            'atlas key changed: bump BAKE_GENERATOR_VERSION in static/twin/bake/key_inputs.js, '
            'then re-pin PINNED_GENERATOR and the expected keys here')
        assert generator == PINNED_GENERATOR, 'BAKE_GENERATOR_VERSION moved: re-pin PINNED_GENERATOR with the new keys'
        assert got == expected, 'household geometry/material/batch/atlas differs from main'
