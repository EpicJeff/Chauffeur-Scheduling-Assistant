"""Card costs for invented demo and dense streets; demo uses only pure record and profile code."""
import json
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_neighbourhood_view_js import DRIVER as VIEW
ROOT=Path(__file__).resolve().parents[1]
DRIVER=VIEW.split("await check('template loader")[0]+r"""
for(const variant of ['shell','typed'])for(const street of ['demo','dense'])for(const tier of ['low','medium','high','max']){
 let data=input.demo;
 if(street==='dense'){
  data=fixture();data.houses=Array.from({length:500},(_,i)=>house(-380+(i%25)*31,-320+Math.floor(i/25)*32,'gable',0,20,14));
  data.houses.forEach(h=>h.shrubs=Array(4).fill([0,0,2]));
 }
 const p={buildings:[],site:{lot:ring(-50,-75,100,150),grade_marks:[]}},v=mount(data,{plan:p,tier,...(variant==='typed'?{kit:input.kit}:{})});
 assert.equal(await v.ready,true);for(let i=0;i<2000&&!v.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>setTimeout(r,5));
 const cards=v.group.getObjectByName('neighbourhood-woods');assert.ok(cards);const plants=cards.userData.woodPlants;
 const shrubs=[...plants.shrubs].filter(Boolean).length;
 assert.ok(shrubs<=({low:160,medium:400,high:600,max:600}[tier]));
 const row={variant,street,tier,shrubs,frontTrees:v.metrics.yardTrees,cards:cards.count,cardTriangles:cards.count*4,...v.counts(),placementMs:v.metrics.yardPlacementMs,cpuMs:v.metrics.yardPlacementCpuMs,longestHouseMs:v.metrics.yardLongestHouseMs,longestStepMs:v.metrics.yardLongestStepMs};
 if(street==='dense'&&tier==='low')assert.ok(row.triangles<=50000);
 console.log('YARD_STREET',JSON.stringify(row));v.dispose();
}
const bare=structuredClone(input.demo);bare.cover=[];
const bareView=mount(bare,{tier:'high',kit:input.kit});assert.equal(await bareView.ready,true);
for(let i=0;i<2000&&!bareView.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>setTimeout(r,5));
assert.ok(bareView.metrics.yardShrubs>0);assert.equal(bareView.group.children.filter(o=>o.name==='neighbourhood-woods').length,1);console.log('YARD_WITHOUT_WOOD',JSON.stringify(bareView.counts()));bareView.dispose();

"""
if __name__=='__main__':
    # Execute only the source module's pure profile helpers. Importing its job
    # and storage integrations would be unnecessary for invented demo records.
    import ast
    import hashlib
    import math
    import re
    from types import ModuleType, SimpleNamespace
    sys.path.insert(0,str(ROOT))
    source=ast.parse((ROOT/'services/twin_neighbourhood_style.py').read_text(encoding='utf-8'))
    names={'_main','_plan_shape','_normalise_mix','plan_mix','_number','_colour','_palette','_stamp','plan_profile'}
    pure=ast.Module(body=[node for node in source.body if isinstance(node,ast.FunctionDef) and node.name in names],type_ignores=[])
    env=dict(hashlib=hashlib,json=json,math=math,re=re)
    for node in source.body:
        if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) and node.targets[0].id in ('_WALL','_ROOF'):
            env[node.targets[0].id]=ast.literal_eval(node.value)
    public=lambda name:json.loads((ROOT/'twin_kits'/f'{name}.json').read_text(encoding='utf-8'))
    env['twin_library']=SimpleNamespace(kit=public)
    exec(compile(pure,'pure_demo_profile','exec'),env)
    ids=json.loads((ROOT/'static/twin/neighbourhood/kits/index.json').read_text(encoding='utf-8'))['kits']
    styles=ModuleType('services.twin_neighbourhood_style')
    styles.plan_profile=lambda plan:env['plan_profile'](plan,allowed=ids)
    styles._stamp=env['_stamp']
    sys.modules[styles.__name__]=styles
    from tools.demo_seed import neighbourhood_yards_demo
    demo=neighbourhood_yards_demo()
    kit=public('modern_farmhouse');kit['manifest']={key:{**value,'files':{}} for key,value in json.loads((ROOT/'twin_library/manifest.json').read_text(encoding='utf-8')).items()}
    code,out=run_node(DRIVER,{'root':ROOT.as_posix(),'kit':kit,'demo':demo},timeout=900)
    print(out)
    sys.exit(1 if code is None else code)
