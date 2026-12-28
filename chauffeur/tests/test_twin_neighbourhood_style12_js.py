"""Focused regressions for the bungalow trace and the steep Tudor contact."""
import json
import sys
from test_twin_neighbourhood_template_set_js import DRIVER as SET_DRIVER, EVIDENCE, STRETCH_EXCEPTIONS
from twin_neighbourhood_template_gate import DRIVER_SETUP, ROOT, template_kit
from twin_editor_dom import run_node

FAULTS = SET_DRIVER[SET_DRIVER.index("const {porchRoofEdges}"):SET_DRIVER.index("function bungalowProfile")]
DRIVER = DRIVER_SETUP + FAULTS + r"""
for(const template of input.templates){
 for(const fit of [0,-1,1]){
  const delta=[0,fit*template.depth_ft*T.axisLimit(template,'y')];
  const plan=T.stretchPlan(template.plan,template,delta),body=plan.buildings[0];
  for(const [name,check]of bungalowFaults(body))await test(name+' '+fit,check);
 }
}
console.log(JSON.stringify({passed,failed}));
if(failed)process.exitCode=1;
"""
if __name__=='__main__':
 t=json.loads((ROOT/'static/twin/neighbourhood/templates/bungalow_a.json').read_text(encoding='utf-8'))
 from test_twin_neighbourhood_template_set_js import compile_trace
 trace=json.loads((ROOT/'static/twin/neighbourhood/templates/bungalow_a.trace.json').read_text(encoding='utf-8'))
 assert compile_trace(trace)==t, 'bungalow compiler parity'
 exported=json.loads((ROOT/'tests/fixtures/neighbourhood_template_bungalow_a.house.json').read_text(encoding='utf-8'))
 assert exported['model']==t['plan'], 'bungalow export parity'
 if '--roofs' in sys.argv:
  from test_twin_neighbourhood_gable_details_js import DRIVER as ROOF_DRIVER, FAR_SLOPE_PINS
  templates=[t]
  code,out=run_node(ROOF_DRIVER,dict(root=ROOT.as_posix(),kit=template_kit(),templates=templates,farSlopePins=FAR_SLOPE_PINS),timeout=600)

 else:
  code,out=run_node(DRIVER,dict(root=ROOT.as_posix(),kit=template_kit(),templates=[t]),timeout=180)
  print(out,flush=True)
  if code==0:
   code,out=run_node(SET_DRIVER,dict(root=ROOT.as_posix(),kit=template_kit(),templates=[t],evidence=EVIDENCE,stretchExceptions=STRETCH_EXCEPTIONS,donorFixtures=[]),timeout=850)
 print('\n'.join(line for line in out.splitlines() if not line.startswith('SHARD_RESULT ')),flush=True)
 sys.exit(code)
