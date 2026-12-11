"""Run the shared fire flicker in Node: range, determinism, phase spread, GLSL parity."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'static' / 'twin' / 'effects' / 'fire_flicker.js'
SCRIPT = r"""
import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';
registerHooks({load(url,ctx,next){return url.endsWith('.js')
  ? {...next(url,{...ctx,format:'module'}),format:'module'} : next(url,ctx);}});
const {fireFlicker,firePhase,FIRE_FLICKER_GLSL,FIRE_FLICKER_MIN,FIRE_FLICKER_MAX}=await import(pathToFileURL(process.argv[2]).href);
const checks=[],test=(name,fn)=>checks.push([name,fn]);
test('stays_in_range_and_uses_most_of_it',()=>{
 let lo=Infinity,hi=-Infinity;
 for(let i=0;i<200000;i++){const v=fireFlicker(i*.0137,(i%17)*.4);lo=Math.min(lo,v);hi=Math.max(hi,v);}
 assert.ok(lo>=FIRE_FLICKER_MIN-1e-9&&hi<=FIRE_FLICKER_MAX+1e-9,`${lo} ${hi}`);
 assert.ok(lo<.82&&hi>1.03,`range too narrow ${lo} ${hi}`);
});
test('deterministic',()=>{for(const t of [0,1.5,1234.567])assert.equal(fireFlicker(t,2),fireFlicker(t,2));});
test('moves_frame_to_frame',()=>{
 let moved=0;for(let i=0;i<60;i++)if(Math.abs(fireFlicker(i/60)-fireFlicker((i+1)/60))>1e-3)moved++;
 assert.ok(moved>40,`only ${moved} of 60 frames moved`);
});
test('phases_decorrelate_fires',()=>{
 const a=firePhase('pit-1'),b=firePhase('pit-2');
 assert.notEqual(a,b);assert.equal(a,firePhase('pit-1'));assert.ok(a>=0&&a<Math.PI*2);
 let same=0;for(let i=0;i<500;i++)if(Math.abs(fireFlicker(i*.05,a)-fireFlicker(i*.05,b))<.01)same++;
 assert.ok(same<100,`${same} near-identical samples`);
});
test('glsl_matches_js',()=>{
 assert.match(FIRE_FLICKER_GLSL,/^float fireFlicker\(float t,float phase\)\{/);
 const body=FIRE_FLICKER_GLSL.replace(/^float fireFlicker\(float t,float phase\)\{/,'').replace(/\}$/,'')
  .replace('float s=0.;','let s=0;').replace(/\bsin\(/g,'Math.sin(').replace(/(\d)\.(?!\d)/g,'$1.0');
 const glsl=new Function('t','phase',body);
 for(const [t,p] of [[0,0],[3.3,1.1],[77.7,5.9]])assert.ok(Math.abs(glsl(t,p)-fireFlicker(t,p))<1e-4);
});
let failed=0;
for(const [name,fn] of checks){try{fn();console.log('ok',name);}catch(error){failed++;console.log('FAIL',name,error.message);}}
process.exit(failed?1:0);
"""


def main():
    node = shutil.which('node')
    if not node:
        print('node not found'); return 1
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.mjs', prefix='fire_flicker_', delete=False) as stream:
        stream.write(SCRIPT)
        tmp = Path(stream.name)
    try:
        result = subprocess.run([node, str(tmp), str(MODULE)], capture_output=True, text=True, timeout=60)
    finally:
        tmp.unlink(missing_ok=True)
    print(result.stdout, end='')
    if result.returncode:
        print(result.stderr, end='')
    return result.returncode


if __name__ == '__main__':
    sys.exit(main())
