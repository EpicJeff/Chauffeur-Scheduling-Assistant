"""Shared test inputs for the traced template and street wall gates."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from subprocess import TimeoutExpired

from test_twin_neighbourhood_types_js import LOADER
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]


def run_shards(driver, payloads, timeout, *, omit=(), max_workers=None):
    with ThreadPoolExecutor(max_workers=max_workers or len(payloads)) as pool:
        jobs = [pool.submit(run_node, driver, payload, timeout, below_normal=True) for payload in payloads]
    # Print every shard before any check can raise, so no failure is hidden.
    results = []
    timed_out = []
    for shard, job in enumerate(jobs, 1):
        try:
            code, output = job.result()
        except TimeoutExpired as exc:
            timed_out.append(shard)
            output = exc.stdout or exc.output or ''
            if isinstance(output, bytes):
                output = output.decode('utf-8', errors='replace')
            if output:
                print(output, end='' if output.endswith('\n') else '\n')
            print(f'shard {shard} timed out')
            continue
        lines = (output or '').splitlines()
        for line in lines:
            if not line.startswith(omit):
                print(line)
        if code != 0:
            print(f'shard {shard} exited {code}')
        results.append((shard, code, lines))
    assert not timed_out, f'shards timed out: {timed_out}'
    return results


def run_wall_shards(driver, payload, roster_key, result_key, timeout, *, count=4):
    """Check the actual cases reported by every child against the full roster."""
    rosters = []
    rows = []
    failed = False
    payloads = [dict(payload, shard=i, shards=count) for i in range(count)]
    for _, code, lines in run_shards(driver, payloads, timeout):
        failed |= code != 0
        shard_rosters = [json.loads(line[len(roster_key):]) for line in lines if line.startswith(roster_key)]
        assert len(shard_rosters) == 1, 'wall shard failed to report its case roster'
        rosters.extend(shard_rosters)
        rows.extend(json.loads(line[len(result_key):]) for line in lines if line.startswith(result_key))
    assert all(roster == rosters[0] for roster in rosters)
    assert len(set(rosters[0])) == len(rosters[0]), 'unique wall case roster'
    assert sorted(row['caseId'] for row in rows) == sorted(rosters[0]), 'complete wall shard coverage'
    return int(failed), rows


def run_template_shards(driver, case_key, timeout, *, standalone=False, omit=(), **inputs):
    directory = ROOT / 'static/twin/neighbourhood/templates'
    templates = [json.loads(path.read_text(encoding='utf-8')) for path in sorted(directory.glob('*.json'))
                 if not path.name.endswith('.trace.json')]
    assert len({template['id'] for template in templates}) == len(templates), 'unique template ids'
    count = 4
    kit = template_kit()
    payloads = [dict(inputs, root=ROOT.as_posix(), kit=kit,
                     templates=templates[i::count], firstShard=i == 0) for i in range(count)]
    if standalone:
        payloads.insert(0, dict(inputs, root=ROOT.as_posix(), kit=kit, templates=[],
                                firstShard=False, standalone=True))
    reports = []
    failed = False
    result_key = 'SHARD_RESULT '
    for shard, code, lines in run_shards(driver, payloads, timeout, omit=omit, max_workers=4):
        results = [json.loads(line[len(result_key):]) for line in lines if line.startswith(result_key)]
        assert len(results) == 1, f'template shard {shard} failed to report its result (exit {code})'
        reports.extend(results)
        failed |= code != 0 or results[0]['failed'] != 0
        if code == 0:
            cases = [json.loads(line[len(case_key):]) for line in lines if line.startswith(case_key)]
            expected = [(t['id'], fit) for t in payloads[shard-1]['templates'] for fit in ('authored', 'min', 'max')]
            assert [(row['id'], row['fit']) for row in cases] == expected, f'incomplete template shard {shard}'
    return int(failed), reports


def template_kit():
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {k: {**v, 'files': {}} for k, v in manifest.items()}
    return kit


DRIVER_SETUP = LOADER.split('const {houseTypes', 1)[0] + r"""
const THREE=await import('three');
const R=await import(file('static/twin/twin_roof.js'));
const {buildTwin,contains}=await import(file('static/twin/twin_generator.js'));
const {bakeType,SLOTS,disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));
const T=await import(file('static/twin/neighbourhood/templates.js'));
const wallLength=w=>Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
let passed=0,failed=0;
const test=async(name,fn)=>{try{await fn();passed++;console.log('ok '+name);}catch(e){failed++;console.log('FAIL '+name+' '+e.stack);}};
"""

HORIZONTAL_RAYS = r"""
// Every probe is horizontal. Put each baked triangle in every height band
// it crosses, preserving its winding and original face index for part lookup.
function horizontalRayMeshes(geometries, material) {
 const bandHeight=.5;
 const bands=new Map();
 for(const geometry of geometries) {
  const {position}=geometry.attributes, index=geometry.index;
  const buckets=new Map();
  for(let start=0;start<index.count;start+=3) {
   const vertices=[index.getX(start),index.getX(start+1),index.getX(start+2)];
   const heights=vertices.map(i=>position.getY(i));
   const low=Math.floor((Math.min(...heights)-1e-7)/bandHeight);
   const high=Math.floor((Math.max(...heights)+1e-7)/bandHeight);
   for(let band=low;band<=high;band++) {
    if(!buckets.has(band))buckets.set(band,{indices:[],faces:[]});
    const bucket=buckets.get(band);
    bucket.indices.push(...vertices);
    bucket.faces.push(start);
   }
  }
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  for(const [band,{indices,faces}] of buckets) {
   const slice=new THREE.BufferGeometry();
   slice.setAttribute('position',position);
   slice.setIndex(indices);
   slice.boundingBox=geometry.boundingBox;
   slice.boundingSphere=geometry.boundingSphere;
   slice.userData=geometry.userData;
   const mesh=new THREE.Mesh(slice,material);
   mesh.userData.faceStarts=faces;
   if(!bands.has(band))bands.set(band,[]);
   bands.get(band).push(mesh);
  }
 }
 return {
  at:y=>bands.get(Math.floor(y/bandHeight))||[],
  dispose:()=>{for(const meshes of bands.values())for(const mesh of meshes)mesh.geometry.dispose();},
 };
}

"""


LOWER_ROOF_SIDE = r"""
const {roofPoint}=await import(file('static/twin/roof_supports.js'));
const inRoofRect=(section,point)=>roofPoint(section,point,true)
 .every((v,k)=>v>=section.rect[k]&&v<=section.rect[k+2]);

// The wall can separate two rooms on the same storey. Only a bearing
// rectangle ending at the wall tells us which side is below it.
function lowerRoofSide(roofs, sides) {
 const bears=sides.map((p,i)=>roofs.some(s=>inRoofRect(s,p)&&!inRoofRect(s,sides[1-i])));
 return bears[0]===bears[1]?null:bears[0]?0:1;
}
"""
