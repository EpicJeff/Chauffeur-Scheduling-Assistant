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
    # Cross the nearest-edge switch, not just the polygon boundary.
    outline = ell['polygon']
    switches = [
        ('sloped reflex bisector', dict(polygon=outline, height=-2, rise_ft=[0,1,4,2,.5,3], blend=6), [8.5,8.5]),
        ('corner-blend reflex bisector', dict(polygon=outline, height=2, blends=[2,4,3,8,8,4]), [10.8,10.8]),
        # The horizontal notch edge has exhausted its narrow band here;
        # the vertical notch edge still contributes its wider band.
        ('farther wide edge', dict(polygon=outline, height=2, blends=[2,2,2,2,12,4]), [10,10]),
    ]
    switch_cases = []
    for name, pad, (x,y) in switches:
        switch_cases.append((name,len(cases)))
        cases.append(dict(pads=[pad], points=[[x-1e-6,y+1e-6],[x+1e-6,y-1e-6]]))
    # Sweep through both mid-edges and close to either side of the reflex corner.
    sweep_cases = []
    for i,t in ((0,.5),(2,.5),(2,.999),(3,.001),(3,.5)):
        pad = switches[0][1]
        a,b = outline[i],outline[(i+1)%len(outline)]
        dx,dy = b[0]-a[0],b[1]-a[1]
        length = math.hypot(dx,dy)
        x,y = a[0]+t*dx,a[1]+t*dy
        sweep_cases.append(len(cases))
        cases.append(dict(pads=[pad],points=[[x+s*dy/length,y-s*dx/length]
                     for s in (-1e-5,-1e-6,-1e-10,0,1e-10,1e-6,1e-5)]))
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
    for name,i in switch_cases:
        py = [ground_at(cases[i]['pads'],p) for p in cases[i]['points']]
        print(f'{name}: JS jump {abs(values[i][0]-values[i][1]):.12g} ft; Python jump {abs(py[0]-py[1]):.12g} ft')
        assert abs(values[i][0]-values[i][1]) < 1e-4, (name,values[i])
        assert abs(py[0]-py[1]) < 1e-4, (name,py)
        if name == 'farther wide edge':
            assert min(values[i]) > .01, 'farther wide band must still reach'
    sweep_jump = max(abs(a-b) for i in sweep_cases for a,b in zip(values[i],values[i][1:]))
    print(f'Boundary sweep maximum adjacent jump: {sweep_jump:.12g} ft')
    assert sweep_jump < 1e-4
    print('PASS sloped ground: legacy exact, seven grids JS/Python parity, slope-band continuity')


def measure(full=False):
    from test_twin_ground_js import PREFIX
    script = PREFIX + r"""
const {buildYard}=await import(file('static/twin/twin_yard.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const {groundAt}=await import(file('static/twin/twin_ground.js'));
const {rasterLawn}=await import(file('static/twin/grass_lawn_texture.js'));
const rect=(x,y,w,h)=>[[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
const flatPlan={units:'ft',buildings:[],materials:{},site:{lot:rect(0,0,110,100),
 terraces:[[8,8,20,15,-1],[40,30,25,20,1],[70,60,20,25,-2]].map(([x,y,w,h,height],i)=>
  ({id:'pad-'+i,polygon:rect(x,y,w,h),height,blend:6}))}};
const slopedPlan=structuredClone(flatPlan);
slopedPlan.site.terraces.forEach(p=>{p.rise_ft=[0,.5,1,-.5];p.blends=[6,4,8,6];});
const median=a=>[...a].sort((a,b)=>a-b)[2];
const samples=111*101, repeats=50;
let checksum=0;
const sample=plan=>{let sum=0;const start=performance.now();
 for(let pass=0;pass<repeats;pass++)for(let x=0;x<=110;x++)for(let y=0;y<=100;y++)sum+=groundAt(plan,x,y);
 checksum+=sum;return (performance.now()-start)*1e6/(samples*repeats);};
const lawn=plan=>rasterLawn(plan).timings.g;
for(let i=0;i<3;i++){sample(flatPlan);sample(slopedPlan);lawn(flatPlan);lawn(slopedPlan);}
const flatSamples=[],slopeSamples=[],flatG=[],slopeG=[];
for(let i=0;i<5;i++){
 const collect=(plan,s,g)=>{s.push(sample(plan));g.push(lawn(plan));};
 if(i%2){collect(slopedPlan,slopeSamples,slopeG);collect(flatPlan,flatSamples,flatG);}
 else {collect(flatPlan,flatSamples,flatG);collect(slopedPlan,slopeSamples,slopeG);}
}
const ratio=median(slopeSamples)/median(flatSamples);
console.log(JSON.stringify({metric:'groundAt ns/sample, 1 ft grid over 110x100 ft lot, three pads',
 warmups:3,repeats,samples,flat:flatSamples,sloped:slopeSamples,flatMedian:median(flatSamples),
 slopedMedian:median(slopeSamples),ratio,percentMore:100*(ratio-1),checksum}));
console.log(JSON.stringify({metric:'rasterLawn timings.g ms, fresh full raster, same lot',
 flat:flatG,sloped:slopeG,flatMedian:median(flatG),slopedMedian:median(slopeG),
 percentMore:100*(median(slopeG)/median(flatG)-1)}));
// Captured at this job's HEAD before the max-reach edge rejection.
assert.ok(Math.abs(checksum-(-854974.5338209689))<=Math.abs(-854974.5338209689)*1e-12,'flat and array direct samples remain frozen to 1e-12 relative tolerance');
assert.ok(ratio<3,'sloped groundAt per-sample cost must stay below 3x flat');
const dirtyRuns=plan=>{
 const previous=rasterLawn(plan),changed=structuredClone(plan);
 changed.site.terraces[0].height+=.25;
 const run=()=>rasterLawn(changed,{previous});
 for(let i=0;i<3;i++)run();
 const runs=Array.from({length:5},run),last=runs.at(-1);
 assert.ok(last.regions.g,'small pad edit retains a dirty rectangle');
 assert.deepEqual(last.data,rasterLawn(changed).data,'incremental result equals full raster');
 const g=runs.map(r=>r.timings.g);
 return {g,median:median(g),region:last.regions.g,width:last.width,height:last.height};
};
console.log(JSON.stringify({metric:'rasterLawn timings.g ms, incremental dirty rectangle, same lot',
 warmups:3,flat:dirtyRuns(flatPlan),array:dirtyRuns(slopedPlan)}));
if(JSON.parse(readFileSync(process.argv[2])).full){
const run=async plan=>{const start=performance.now();const yard=await buildYard(plan,kit,'high',{viewing:true});
 const elapsed=performance.now()-start;disposeObject(yard.group);return elapsed;};
for(let i=0;i<2;i++){await run(flatPlan);await run(slopedPlan);}
const flatRuns=[],slopedRuns=[];
for(let i=0;i<5;i++){
 if(i%2){slopedRuns.push(await run(slopedPlan));flatRuns.push(await run(flatPlan));}
 else {flatRuns.push(await run(flatPlan));slopedRuns.push(await run(slopedPlan));}
}
console.log(JSON.stringify({metric:'buildYard CPU, high tier, 110x100 ft invented lot, three pads',
 warmups:2,flat:flatRuns,sloped:slopedRuns,flatMedian:median(flatRuns),slopedMedian:median(slopedRuns),
 percentMore:100*(median(slopedRuns)/median(flatRuns)-1)}));
}
"""
    kit = json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    with tempfile.TemporaryDirectory(prefix='sloped_ground_measure_') as directory:
        driver, data = Path(directory)/'driver.mjs', Path(directory)/'input.json'
        driver.write_text(script,encoding='utf-8')
        data.write_text(json.dumps(dict(root=ROOT.as_posix(),flat={},kit=kit,full=full)),encoding='utf-8')
        result = subprocess.run([shutil.which('node'),str(driver),str(data)],capture_output=True,text=True,timeout=300)
        assert result.returncode == 0, result.stderr
        print(result.stdout,end='')


if __name__ == '__main__':
    run()
    measure(full='--measure' in sys.argv)
