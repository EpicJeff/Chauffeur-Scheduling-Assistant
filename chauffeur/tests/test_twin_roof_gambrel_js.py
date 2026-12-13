"""Gambrel planes, end area, asymmetry, saltbox and local/server edit parity."""
import os
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from twin_house_pieces_rig import test

DRIVER = r"""
for(const sample of config.planeSamples) {
  const planes=roof.planes(sample.section);
  for(const [x,y,z] of sample.points)assert.ok(Math.abs(Math.min(...planes.map(p=>p[0]*x+p[1]*y+p[2]))-z)<.01,'Python/JS profile parity');
}
const s={...section,gambrel:{break_ft:4,lower_pitch:18}};
assert.equal(roof.planes(s).length,4);
assert.equal(detail.gambrelProblem({...s,pitch:0})!==null,true);
assert.equal(detail.gambrelProblem({...s,pitches:{y0:0}})!==null,true);
assert.equal(detail.gambrelProblem({...s,support:{kind:'post'}})!==null,true);
assert.equal(detail.gambrelProblem({...s,pitch:undefined,ridge:undefined,ends:{x0:'hip'}})!==null,true,'same ridge default as Python');
assert.equal(detail.gambrelProblem({...s,pitch:undefined,ridge:undefined}),null,'same upper pitch default as Python');
assert.ok(roof.planes({...s,pitch:0}).every(p=>p.every(Number.isFinite)),'malformed zero pitch cannot produce NaN');
const {dormerEdgeAt}=await import(file('static/twin/editor/roof_tools.js'));
const pickSection={...s,pitches:{y0:12,y1:6}};
const pickRoof={area:square,plate:10,pitch:6,edges:[{setting:'sloped'},{setting:'gable'},{setting:'sloped'},{setting:'gable'}]};
for(const y of [.5,3,10,10.8])assert.equal(dormerEdgeAt(pickRoof,pickSection,[20,y]).index,0,'front lower/raised upper face');
for(const y of [11,15,27,29.5])assert.equal(dormerEdgeAt(pickRoof,pickSection,[20,y]).index,2,'rear lower/raised upper face');
const {supportGeometry}=await import(file('static/twin/roof_supports.js'));
const supportRoof={...s,support:{kind:'post',size_ft:.5,at:{0:[20,5]}},thickness_ft:.25};
const post=supportGeometry(supportRoof,[{at:[20,5],edge:0}],{THREE,groundAt:()=>0})[0].geometry;
const pos=post.attributes.position;
for(let i=0;i<pos.count;i++)if(pos.getY(i)>2)near(pos.getY(i),roof.sectionHeight(s,pos.getX(i),-pos.getZ(i))-.25,'fallback follows gambrel');
for(const y of [0,30])near(roof.sectionHeight(s,20,y),10,'eave');
near(roof.sectionHeight(s,20,4/1.5),14,'break');
near(roof.sectionHeight(s,20,15),10+4*(1-.5/1.5)+15*.5,'ridge');
const g=roof.gableEnds([s],0);
assert.equal(g.length,54);
for(const end of [0,40]){
  const triangles=[];for(let i=0;i<g.length;i+=9)if(g[i]===end)triangles.push(g.slice(i,i+9));
  const points=triangles.flatMap(t=>[0,3,6].map(i=>[t[i+1],t[i+2]]));
  assert.equal(new Set(points.map(p=>p.join(','))).size,5);
  const area=triangles.reduce((sum,t)=>sum+Math.abs((t[4]-t[1])*(t[8]-t[2])-(t[7]-t[1])*(t[5]-t[2]))/2,0);
  const run=4/1.5,peak=4*(1-.5/1.5)+15*.5;
  near(area,run*4+(30-2*run)*(4+peak)/2,'integral');
}
assert.ok(roof.gableEnds([s,{kind:'shed',rect:[-5,0,0,30],low_side:'x0',plate:5,pitch:3,overhang:0}],0,0).length);
const asym={...s,pitches:{y0:12,y1:5}};
for(const y of [0,1,4/1.5,10,20,29,30]){
  const l=1.5,b=4;
  const expected=10+Math.min(l*y,l*(30-y),y+b*(1-1/l),(30-y)*5/12+b*(1-(5/12)/l));
  near(roof.sectionHeight(asym,20,y),expected,'asymmetric');
}
const salt={...section,pitches:{y0:12,y1:5}};
const rear={kind:'shed',rect:[0,30,40,40],low_side:'y1',pitch:5,plate:10-10*5/12,overhang:0};
const a=roof.planes(salt).find(p=>p.side==='y1'),b=roof.planes(rear)[0];
a.forEach((v,i)=>near(v,b[i],'coplanar saltbox'));
near(roof.sectionHeight(salt,20,30),roof.sectionHeight(rear,20,30));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const job of config.parity){
  const local=applyLocal(job.before,job.op);assert.ok(local,'local supported');
  assert.deepEqual(local.plan.buildings[0].roof.sections[0],job.after.buildings[0].roof.sections[0]);
}
const {extractEaves}=await import(file('static/twin/sky/eave_streams.js'));
const p=house();p.buildings[0].roof.sections=[s];await build(p);
const eaves=extractEaves(p);assert.equal(eaves.length,2);assert.ok(eaves.every(e=>Math.abs(e.a[1]-10*.3048)<1e-5));
const over={...s,overhang:1};p.buildings[0].roof.sections=[over];
assert.ok(extractEaves(p).every(e=>Math.abs(e.a[1]-8.5*.3048)<1e-5),'eaves use lower pitch');
console.log('PASS gambrel planes, eaves, break, ridge, pentagon integral, floor carry, asymmetric pitches, saltbox and local parity');
"""

if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='gambrel_') as scratch:
        os.environ['CHAUFFEUR_DATA_DIR'] = scratch
        from services import twin_edit, twin_plan
        from services.twin_model_bridge import assemble, flatten
        raw = {'schema': 2, 'units': 'ft', 'buildings': [{'id': 'b', 'levels': [{'id': 'L', 'elevation': 0, 'ceiling': 10}],
            'walls': [], 'rooms': [], 'openings': [], 'roof': {'sections': [{'id': 'roof', 'kind': 'gable', 'rect': [0, 0, 40, 30], 'ridge': 'x', 'pitch': 6, 'plate': 10, 'overhang': 0}]}}]}
        before = flatten(assemble(twin_plan.normalize(raw)[0])[0])
        parity = []
        for value in ({'break_ft': 4, 'lower_pitch': 18}, None):
            op = dict(op='set', building='b', piece='roof', field='gambrel', value=value)
            after, _ = twin_edit.apply(before, op)
            parity.append(dict(before=before, op=op, after=after))
            before = after
        from services import twin_roof_issues, twin_model_roofs, twin_solar
        plane_samples = []
        for ridge in ('x', 'y'):
            across = ('y0', 'y1') if ridge == 'x' else ('x0', 'x1')
            section = {**raw['buildings'][0]['roof']['sections'][0], 'ridge': ridge,
                       'pitches': dict(zip(across, (12, 6))), 'gambrel': {'break_ft': 4, 'lower_pitch': 18}}
            planes = twin_roof_issues._planes(section)
            points = [[x, y, min(a*x+b*y+c for a,b,c in planes)]
                      for x in (0, 1, 3, 10, 20, 30, 39, 40) for y in (0, 1, 3, 10, 15, 20, 29, 30)]
            plane_samples.append(dict(section=section, points=points))
        code = test(DRIVER, {'parity': parity, 'planeSamples': plane_samples})
        if code:
            sys.exit(code)
        parent = twin_model_roofs.from_section(plane_samples[0]['section'])
        dormer = twin_model_roofs.dormer_sections(dict(id='d', edge=0, at=20, width=4, pitch=8), parent)[0]
        faces = twin_solar.faces({'roofs': [parent]})
        assert len(faces) == 4, faces
        assert sorted(tuple(face['plane']) for face in faces) == sorted(twin_roof_issues._planes(plane_samples[0]['section']))
        expected_depth = (15 + 4*(1-.5/1.5) - 4*(1-1/1.5)) / 1.5
        assert abs(dormer['rect'][3] - expected_depth) < .01, dormer
        print('PASS Python dormer crest depth from raised asymmetric gambrel planes')
