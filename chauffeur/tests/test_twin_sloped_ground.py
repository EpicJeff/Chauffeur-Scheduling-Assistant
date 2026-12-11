"""Executable JS/Python terrain parity, frozen legacy values and slope continuity."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services.twin_terrain import ground_at

SQUARE = [[0, 0], [20, 0], [20, 12], [0, 12]]
FLAT = dict(polygon=SQUARE, height=1.5, blend=6,
            edges=[{'edge': e} for e in ('slope', 'sharp', 'slope', 'slope')])
# Captured from ground_at before the sloped-pad integration.
LEGACY = [[-6,6,0],[-3,6,.75],[0,6,1.5],[10,6,1.5],[20,6,1.5],
          [20.001,6,0],[23,6,0],[10,-3,.75],[-3,-3,.3106601717798214],
          [19,-3,.25049408851471267],[21,-3,0],[10,15,.75],[100,100,0]]
LEGACY_JS = [p[2] for p in LEGACY]
LEGACY_JS[8] = .31066017177982114


def run():
    square = dict(polygon=SQUARE, height=1, rise_ft=[0,2,3,-1], blends=[6,2,4,10])
    ell = dict(polygon=[[0,0],[16,0],[16,6],[6,6],[6,14],[0,14]], height=-2,
               rise_ft=[0,1,4,2,.5,3], blends=[2,4,3,6,8,4],
               edges=[{'edge': e} for e in ('slope','sharp','slope','slope','slope','slope')])
    grid = [[x/2,y/2] for x in range(-22,65) for y in range(-22,53)]
    cases = [dict(pads=pads, points=grid) for pads in ([FLAT],[square],[ell],[square,ell],[ell,square])]
    legacy_case = len(cases)
    cases.append(dict(pads=[FLAT], points=[p[:2] for p in LEGACY]))
    cases += [dict(pads=[{**square, 'blends': [0,0,0,0]}], points=grid),
              dict(pads=[{**square, 'height': 0, 'rise_ft': [0,0,0,0], 'blend': 0,
                          'blends': [0,2,4,10]}], points=grid)]
    continuity = []
    for pads in ([square],[ell],[square,ell]):
        pad = pads[-1]
        for i,a in enumerate(pad['polygon']):
            if pad.get('edges', [{}]*len(pad['polygon']))[i].get('edge') == 'sharp':
                continue
            b = pad['polygon'][(i+1)%len(pad['polygon'])]
            dx,dy = b[0]-a[0],b[1]-a[1]
            length = math.hypot(dx,dy)
            for t in (.01,.25,.5,.75,.99):
                x,y = a[0]+t*dx,a[1]+t*dy
                points = [[x+s*dy/length*1e-5,y-s*dx/length*1e-5] for s in (-1,1)]
                continuity.append(len(cases))
                cases.append(dict(pads=pads,points=points))
    script = r"""
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const {groundAt}=await import(pathToFileURL(process.argv[1]).href);
const cases=JSON.parse(readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(cases.map(c=>c.points.map(p=>groundAt({site:{terraces:c.pads}},...p)))));
"""
    result = subprocess.run([shutil.which('node'),'--input-type=module','-e',script,
                             str(ROOT/'static/twin/twin_ground.js')], input=json.dumps(cases),
                            capture_output=True,text=True,timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    for case, actual in zip(cases,values):
        for p,h in zip(case['points'],actual):
            assert abs(h-ground_at(case['pads'],p)) < 1e-9, (p,h)
    assert values[legacy_case] == LEGACY_JS, values[legacy_case]
    assert [ground_at([FLAT],p[:2]) for p in LEGACY] == [p[2] for p in LEGACY]
    assert ground_at([square], [20,12]) == 4
    assert ground_at([square], [10,-2]) == 1
    for i in continuity:
        assert abs(values[i][0]-values[i][1]) < 1e-4, (cases[i],values[i])
    print('PASS sloped ground: legacy exact, seven grids JS/Python parity, slope-band continuity')


def measure():
    from test_twin_ground_js import PREFIX
    script = PREFIX + r"""
const {buildYard}=await import(file('static/twin/twin_yard.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const rect=(x,y,w,h)=>[[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
const flatPlan={units:'ft',buildings:[],materials:{},site:{lot:rect(0,0,110,100),
 terraces:[[8,8,20,15,-1],[40,30,25,20,1],[70,60,20,25,-2]].map(([x,y,w,h,height],i)=>
  ({id:'pad-'+i,polygon:rect(x,y,w,h),height,blend:6}))}};
const slopedPlan=structuredClone(flatPlan);
slopedPlan.site.terraces.forEach(p=>p.rise_ft=[0,.5,1,-.5]);
const run=async plan=>{const start=performance.now();const yard=await buildYard(plan,kit,'high',{viewing:true});
 const elapsed=performance.now()-start;disposeObject(yard.group);return elapsed;};
for(let i=0;i<2;i++){await run(flatPlan);await run(slopedPlan);}
const flatRuns=[],slopedRuns=[];
for(let i=0;i<5;i++){
 if(i%2){slopedRuns.push(await run(slopedPlan));flatRuns.push(await run(flatPlan));}
 else {flatRuns.push(await run(flatPlan));slopedRuns.push(await run(slopedPlan));}
}
const median=a=>[...a].sort((a,b)=>a-b)[2];
console.log(JSON.stringify({metric:'buildYard CPU, high tier, 110x100 ft invented lot, three pads',
 warmups:2,flat:flatRuns,sloped:slopedRuns,flatMedian:median(flatRuns),slopedMedian:median(slopedRuns),
 percentMore:100*(median(slopedRuns)/median(flatRuns)-1)}));
"""
    kit = json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    with tempfile.TemporaryDirectory(prefix='sloped_ground_measure_') as directory:
        driver, data = Path(directory)/'driver.mjs', Path(directory)/'input.json'
        driver.write_text(script,encoding='utf-8')
        data.write_text(json.dumps(dict(root=ROOT.as_posix(),flat={},kit=kit)),encoding='utf-8')
        result = subprocess.run([shutil.which('node'),str(driver),str(data)],capture_output=True,text=True,timeout=300)
        assert result.returncode == 0, result.stderr
        print(result.stdout,end='')


if __name__ == '__main__':
    measure() if '--measure' in sys.argv else run()
