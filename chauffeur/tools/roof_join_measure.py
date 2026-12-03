"""In-memory base/current roof timing and unchanged-test triage; no checkout.

python tools/roof_join_measure.py timing --base HEAD --output .roof-timing.json
python tools/roof_join_measure.py triage --base HEAD --output .roof-triage.json
"""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import statistics
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
os.environ.pop('HA_BASE_URL', None)
import twin_editor_dom as DOM

PATHS = ['static/twin/' + p for p in
         ('twin_roof.js', 'twin_generator.js', 'gutters.js', 'sky/eave_streams.js',
          'sky/sky_cover.js', 'twin_solar.js')]
METRICS = ('joinedSections', 'roofSolids', 'solidPieces', 'roofRemovedPolygons', 'trimRoofPart',
           'splitRoofEdges', 'roofValleyEdge', 'visibleRoofAt',
           'eave_streams.buildingRoofMesh', 'gutters.buildingRoofMesh')
TESTS = ['test_twin_' + p for p in (
    'untouched_house_js.py', 'awning_independence_js.py', 'awning_final.py',
    'awning_golden_js.py', 'awning_migration_js.py', 'roof_material_js.py',
    'gutter_geometry_js.py')]


def sources(base, revision='HEAD'):
    return {p: subprocess.check_output(['git', 'show', revision + ':chauffeur/' + p],
                cwd=ROOT, encoding='utf-8') if base else (ROOT / p).read_text(encoding='utf-8')
            for p in PATHS}


from roof_profile import HOOK, instrument


DRIVER = DOM.PRELUDE.replace('const ALL = [];', HOOK + '\nconst ALL = [];') + r"""
globalThis.__roofProfile={};
const G=await import(file('static/twin/twin_generator.js'));
const {releaseBakeSource}=await import(file('static/twin/bake/source.js'));
const {_gutterPlacementStats}=await import(file('static/twin/gutters.js'));
_gutterPlacementStats.clearCache();
const t=performance.now(),out=G.buildTwin(input.plan,{materials:{}},'high',{viewing:true});
await out.ready;
const elapsed=performance.now()-t;
const functions=globalThis.__roofProfile;globalThis.__roofProfile={};
const E=await import(file('static/twin/sky/eave_streams.js'));
const coldStart=performance.now();E.eaveInstances(input.plan);
console.log(JSON.stringify({ms:elapsed,functions,coldEaves:{ms:performance.now()-coldStart,functions:globalThis.__roofProfile}}));
releaseBakeSource(out.root);out.root.traverse(o=>o.geometry?.dispose());
"""

ALTERNATING = DOM.PRELUDE + r"""
registerHooks({resolve(spec,ctx,next){
 const result=next(spec,ctx),version=ctx.parentURL&&new URL(ctx.parentURL).searchParams.get('roofMeasure');
 if(version&&result.url.startsWith(file('static/twin/'))){const u=new URL(result.url);u.searchParams.set('roofMeasure',version);return {...result,url:u.href};}
 return result;
},load(url,ctx,next){
 const u=new URL(url),version=u.searchParams.get('roofMeasure');
 if(!version)return next(url,ctx);
 u.searchParams.delete('roofMeasure');
 const p=Object.keys(input.versions[version]).find(p=>file(p)===u.href);
 return p?{format:'module',shortCircuit:true,source:input.versions[version][p]}
 :{...next(u.href,{...ctx,format:'module'}),format:'module'};
}});
globalThis.__roofProfile={};
const modules={};
for(const key of ['base','current']){
 const load=p=>import(file(p)+'?roofMeasure='+key);
 modules[key]={G:await load('static/twin/twin_generator.js'),E:await load('static/twin/sky/eave_streams.js'),
  U:await load('static/twin/gutters.js'),B:await load('static/twin/bake/source.js')};
}
const records={base:[],current:[]};
async function measure(key){
 const {G,E,U,B}=modules[key];U._gutterPlacementStats.clearCache();globalThis.__roofProfile={};
 const plan=structuredClone(input.plan),t=performance.now(),out=G.buildTwin(plan,{materials:{}},'high',{viewing:true});await out.ready;
 const ms=performance.now()-t,functions=globalThis.__roofProfile;globalThis.__roofProfile={};
 const coldStart=performance.now();E.eaveInstances(plan);
 const coldEaves={ms:performance.now()-coldStart,functions:globalThis.__roofProfile};
 B.releaseBakeSource(out.root);out.root.traverse(o=>o.geometry?.dispose());
 return {ms,functions,coldEaves};
}
for(const key of ['base','current'])await measure(key);
for(let i=0;i<5;i++)for(const key of ['base','current']){
 const row=await measure(key);records[key].push(row);console.log(`${i+1}/5 ${key}: ${row.ms.toFixed(1)} ms`);
}
console.log('RECORDS '+JSON.stringify(records));
"""


def timing(args):
    from services.twin_model_bridge import assemble, flatten
    if args.fixture == 'box-join':
        def rect(x,y,X,Y):
            return [[x,y],[X,y],[X,Y],[x,Y]]
        house = dict(id='house',roof='house',level='L1',kind='gable',rect=[0,0,20,20],
                     ridge='y',plate=10,pitch=6,overhang=0,gutters={'x0':True,'x1':True})
        box = dict(id='box',roof='box',level='L1',kind='flat',rect=[18,2,28,18],
                   ridge='y',plate=9,pitch=0,overhang=0,thickness_ft=.4,
                   support={'kind':'post','count':0},underside={'kind':'flat','drop_ft':.5},
                   ends={str(i):'closed' for i in range(4)})
        plan = dict(materials={},site={},buildings=[dict(id='b',base=0,position=[0,0],rotation=0,
            levels=[dict(id='L1',elevation=0,ceiling=8,outline=rect(0,0,20,20))],
            roof=dict(sections=[house,box],flags=[],extensions=[]),
            **{key:[] for key in ('roofs','walls','rooms','openings','porches','stairs','fixtures','items','anchors','lights')})])
    else:
        fixture = json.loads((ROOT / args.fixture).read_text(encoding='utf-8'))
        model = fixture.get('model', fixture)
        plan = flatten(model) if any('joints' in b for b in model.get('buildings', [])) else flatten(assemble(model)[0])
    src = {key: instrument(sources(key == 'base', args.base))[0] for key in ('base', 'current')}
    if args.cold_processes:
        records = {'base': [], 'current': []}
        for i in range(5):
            for key in records:
                code, output = DOM.run_node(DRIVER, dict(root=ROOT.as_posix(),plan=plan,roofSources=src[key]),timeout=300)
                if code:
                    raise RuntimeError(output[-5000:])
                row = json.loads(next(line for line in output.splitlines() if line.startswith('{"ms"')))
                records[key].append(row)
                print(f'{i+1}/5 {key}: {row["ms"]:.1f} ms',flush=True)
    else:
        code, output = DOM.run_node(ALTERNATING, dict(root=ROOT.as_posix(),plan=plan,versions=src),timeout=900)
        if code:
            raise RuntimeError(output[-5000:])
        records = json.loads(next(line[8:] for line in output.splitlines() if line.startswith('RECORDS ')))
        print('\n'.join(line for line in output.splitlines() if '/5 ' in line),flush=True)
    medians = {}
    names = METRICS
    for key, rows in records.items():
        medians[key] = {'buildTwin': statistics.median(r['ms'] for r in rows),
            'functions': {n: {'ms': statistics.median(r['functions'].get(n, [0, 0])[0] for r in rows),
                              'calls': statistics.median(r['functions'].get(n, [0, 0])[1] for r in rows)}
                          for n in names},
            'coldEaves': {'ms': statistics.median(r['coldEaves']['ms'] for r in rows),
                'functions': {n: {'ms':statistics.median(r['coldEaves']['functions'].get(n,[0,0])[0] for r in rows),
                                  'calls':statistics.median(r['coldEaves']['functions'].get(n,[0,0])[1] for r in rows)} for n in names}}}
    return {'fixture': args.fixture, 'runs': records, 'medians': medians}


def triage(args):
    original = subprocess.run
    results = {}
    versions = {key: sources(key == 'base', args.base) for key in ('base', 'current')}
    for filename in TESTS:
        results[filename] = {}
        for key in ('base', 'current'):
            outputs = []
            selected = versions[key]
            def run(command, *positional, **kw):
                if isinstance(command, list) and len(command) == 3 and str(command[1]).endswith('.mjs'):
                    driver, job = map(Path, command[1:])
                    driver_bytes, job_bytes = driver.read_bytes(), job.read_bytes()
                    content = driver_bytes.decode('utf-8')
                    try:
                        if 'const ALL = [];' in content:
                            content = content.replace('const ALL = [];', HOOK + '\nconst ALL = [];', 1)
                            driver.write_text(content, encoding='utf-8')
                            payload = json.loads(job_bytes)
                            payload['roofSources'] = selected
                            job.write_text(json.dumps(payload), encoding='utf-8')
                        kw.update(capture_output=True, encoding='utf-8')
                        result = original(command, *positional, **kw)
                        outputs.append(result.stdout + result.stderr)
                        return result
                    finally:
                        driver.write_bytes(driver_bytes)
                        job.write_bytes(job_bytes)
                return original(command, *positional, **kw)
            with patch.object(subprocess, 'run', run), patch.object(sys, 'argv', [str(ROOT / 'tests' / filename)]):
                try:
                    runpy.run_path(sys.argv[0], run_name='__main__')
                    code = 0
                except SystemExit as e:
                    code = e.code
            output = '\n'.join(outputs)
            results[filename][key] = {'code': code, 'failures': re.findall(r'^\s*FAIL\s+([^\n]+)', output, re.M),
                                     'output': output}
            print(f'{filename} {key}: exit {code}', flush=True)
            Path(args.output).write_text(json.dumps(results, indent=2), encoding='utf-8')
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['timing', 'triage'])
    parser.add_argument('--base', default='HEAD', help='Git revision for the in-memory baseline')
    parser.add_argument('--output', required=True)
    parser.add_argument('--fixture', default='tests/fixtures/twin_model/household-2026-11-09.json')
    parser.add_argument('--cold-processes', action='store_true', help='One fresh Node process per measured build instead of warmed alternating graphs')
    args = parser.parse_args()
    result = timing(args) if args.mode == 'timing' else triage(args)
    Path(args.output).write_text(json.dumps(result, indent=2), encoding='utf-8')
