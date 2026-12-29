"""Build deterministic light houses offline; --check only reads file headers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT/'static/twin/neighbourhood/templates'
OUTPUT = ROOT/'static/twin/neighbourhood/light'
DRIVER = r"""
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';
import fs from 'node:fs';
const input=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const file=p=>pathToFileURL(input.root+'/'+p).href;
registerHooks({resolve(spec,ctx,next){
 if(spec==='three')return {url:file('static/vendor/three-r187/three.module.js'),shortCircuit:true};
 if(spec.startsWith('three/addons/'))return {url:file('static/vendor/three-r187/addons/'+spec.slice(13)),shortCircuit:true};
 return next(spec,ctx);
},load(url,ctx,next){return url.startsWith('file:')&&url.endsWith('.js')?{...next(url,{...ctx,format:'module'}),format:'module'}:next(url,ctx);}});
const {lightHash,buildLightHouse}=await import(file('tools/neighbourhood_light_builder.mjs'));
const {encodeLight}=await import(file('static/twin/neighbourhood/light.js'));
if(input.check){
 let failed=false;
 for(const template of input.templates){
  if(template.optional?.length){console.log(template.id+': non-empty optional list is not supported');failed=true;continue;}
  const path=input.output+'/'+template.id+'.bin';
  try{const b=fs.readFileSync(path);if(b.length<8||b.readUInt32LE(0)!==0x314c424e||b.readUInt32LE(4)>b.length-8)throw Error('invalid header');const h=JSON.parse(b.subarray(8,8+b.readUInt32LE(4)).toString());
   if(h.id!==template.id||h.hash!==lightHash(template)||h.version!==1){console.log(template.id+': stale');failed=true;}
  }catch(error){console.log(template.id+': '+(error.code==='ENOENT'?'missing':'invalid'));failed=true;}
 }
 process.exitCode=failed?1:0;
}else{
 const t=input.templates[0],house=await buildLightHouse(t,input.kit),bytes=encodeLight(house);
 fs.writeFileSync(input.output+'/'+t.id+'.bin',bytes);
 console.log(JSON.stringify({id:t.id,full:house.log.fullTriangles,light:house.meshes.reduce((n,m)=>n+m.index.length/3,0),bytes:bytes.length,log:house.log}));
}
"""

def run_node(payload):
    # Scratch belongs in the OS TEMP directory, never beside shipped files.
    with tempfile.TemporaryDirectory(prefix='chauffeur-light-') as temp:
        driver=Path(temp)/'driver.mjs';data=Path(temp)/'input.json'
        driver.write_text(DRIVER,encoding='utf-8');data.write_text(json.dumps(payload),encoding='utf-8')
        command=['node',str(driver),str(data)]
        flags=0
        if os.name=='nt':flags=subprocess.BELOW_NORMAL_PRIORITY_CLASS
        else:command=['nice','-n','5',*command]
        result=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',creationflags=flags,timeout=1200)
        return result.returncode,result.stdout+result.stderr

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ids',nargs='*');parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    templates=[json.loads(p.read_text(encoding='utf-8')) for p in sorted(TEMPLATES.glob('*.json')) if not p.name.endswith('.trace.json')]
    known={t['id'] for t in templates}
    if set(args.ids)-known:parser.error('Unknown plans: '+', '.join(sorted(set(args.ids)-known)))
    selected=[t for t in templates if not args.ids or t['id'] in args.ids]
    for t in selected:
        if t.get('optional'):parser.error(t['id']+': non-empty optional list is not supported')
    extras=sorted(p for p in OUTPUT.glob('*.bin') if p.stem not in known)
    payload=dict(root=ROOT.as_posix(),output=OUTPUT.as_posix(),templates=selected,check=args.check)
    if args.check:
        code,output=run_node(payload)
        print(output,end='')
        for p in extras:print(p.name+': extra')
        return int(bool(code or extras))
    kit=json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest=json.loads((ROOT/'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest']={k:{**v,'files':{}} for k,v in manifest.items()}
    OUTPUT.mkdir(parents=True,exist_ok=True)
    failed=False
    with ThreadPoolExecutor(max_workers=3) as pool:
        for code,output in pool.map(run_node,[dict(payload,templates=[t],kit=kit) for t in selected]):
            print(output,end='',flush=True);failed |= code!=0
    if not failed and not args.ids:
        for p in extras:p.unlink()
    return int(failed)

if __name__=='__main__':
    raise SystemExit(main())
