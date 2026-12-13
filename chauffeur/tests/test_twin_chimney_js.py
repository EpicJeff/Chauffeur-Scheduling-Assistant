"""Chimney ten-foot roof maxima, caps, batching, picking and editor gizmo."""
import sys
import os
import tempfile
from twin_house_pieces_rig import test

DRIVER = r"""
const p=house(),b=p.buildings[0];
b.chimneys=[{id:'c1',at:[10,14],size_ft:[3,6],top_ft:3},
  {id:'c2',at:[20,4],size_ft:[3,3],top_ft:2,cap:false},
  {id:'c3',at:[30,8],size_ft:[3,3],top_ft:3}];
// Ridge crosses the footprint; checking corners alone would miss the maximum.
near(detail.chimneyTop(b.chimneys[0],[section]),20.5);
assert.equal(detail.chimneyGeometry(b.chimneys[0],[section]).length,2);
assert.equal(detail.chimneyGeometry(b.chimneys[1],[section]).length,1);
const t=await build(p);
const meshes=[];t.root.traverse(o=>{if(o.isMesh&&o.userData.ranges?.some(r=>r.kind==='chimney'))meshes.push(o);});
// The generator merges structural geometry per material; retained originals
// remain in pieces for precise picking, but are not additional scene draws.
for(const c of b.chimneys)assert.ok(t.pieces.has('b:'+c.id));
const scene=[];t.root.traverse(o=>{if(o.isMesh&&o.userData.snapRanges?.some(r=>r.kind==='chimney'))scene.push(o);});
assert.equal(scene.length,1,'one scene mesh per chimney material');
const {findPiece,deleteOperation}=await import(file('static/twin/editor/piece_operations.js'));
const {chimneyPlacement}=await import(file('static/twin/editor/place.js'));
assert.deepEqual(chimneyPlacement({kind:'roof',building:b,piece:section,point:[10.2,.4,12]}).at,[10,0]);
assert.throws(()=>chimneyPlacement({kind:'wall',building:b,piece:{exterior:false},point:[0,0,0]}));
const {transformCaps,transformOperation,transformOrigin}=await import(file('static/twin/editor/transform_caps.js'));
const ref={kind:'chimney',buildingId:'b',pieceId:'c1'};
assert.equal(findPiece(p,'c1','b').kind,'chimney');
assert.equal(deleteOperation(p,ref).op,'delete_chimney');
assert.equal(transformCaps(p,ref).move.x,true);
assert.deepEqual(transformOperation(p,ref,{move:[1,2,0]}).at,[11,16]);
assert.equal(transformOperation(p,ref,{move:[0,0,0]}),null,'zero chimney drag');
const {createCards}=await import(file('static/twin/editor/cards.js'));
const cardHost=document.createElement('section');cardHost.id='piece-card';document.body.append(cardHost);
const calls=[],cards=createCards({getPlan:()=>p,getKit:()=>kit,getLabel:()=>'',canEdit:()=>true,
  edit(){},op:async o=>calls.push(o),select(){},ask(){}});
cards.draw({pieceId:'c1',buildingId:'b'});
assert.ok(cardHost.querySelector('[aria-label="Width (ft)"]'));
assert.ok(cardHost.querySelector('[aria-label="Position X (ft)"]'));
assert.ok(cardHost.querySelector('[aria-label="Position Y (ft)"]'));
const cap=cardHost.querySelector('[aria-label="Cap"]');assert.ok(cap);cap.checked=false;
cap.dispatchEvent(new Event('change',{bubbles:true}));await cards.queue(()=>{});
assert.equal(calls[0].ops[0].op,'update_chimney');assert.equal(calls[0].ops[0].cap,false);
cards.draw({pieceId:'roof',buildingId:'b'});
assert.ok(cardHost.querySelector('[aria-label="Gambrel"]'));
assert.equal(cardHost.querySelector('[aria-label="Break height (ft)"]'),null);
b.roof.sections[0].gambrel={break_ft:4,lower_pitch:18};cards.draw({pieceId:'roof',buildingId:'b'});
assert.ok(cardHost.querySelector('[aria-label="Break height (ft)"]'),'external edit shows gambrel fields');
delete b.roof.sections[0].gambrel;cards.draw({pieceId:'roof',buildingId:'b'});
assert.equal(cardHost.querySelector('[aria-label="Break height (ft)"]'),null,'undo hides gambrel fields');
b.roofs=[{...section,area:square,edges:[{setting:'sloped',pitch:6},{setting:'gable'},{setting:'sloped',pitch:6},{setting:'gable'}],gambrel:{break_ft:4,lower_pitch:18}}];
cards.showRoofEdge({id:'roof',building:'b',edge:0});
assert.ok(cardHost.querySelector('[aria-label="Upper pitch"]'),'gambrel edge labels upper pitch');
cards.dispose();
// A wall stack reaches the ridge within ten feet of its footprint.
const endStack={at:[-2,15],size_ft:[2,2],top_ft:3};
near(detail.chimneyTop(endStack,[section],b),20.5,'gable-end stack reaches ridge');
const tenFootRoof={...section,rect:[0,0,20,20],ridge:'y',pitch:6};
assert.ok(detail.chimneyTop({at:[-1,10],size_ft:[2,2],top_ft:3},[tenFootRoof],b)>=17.9,'ridge ten feet from footprint');
// Roof directly beneath a ridge stack keeps the previous maximum.
near(detail.chimneyTop({at:[20,15],size_ft:[3,3],top_ft:3},[section],b),20.5);
near(detail.chimneyTop({at:[0,0],size_ft:[2,2],top_ft:3},
  [{...section,rect:[10,10,14,14],kind:'flat',plate:50}],b),13,'diagonal roof beyond ten feet does not count');
for(const noRoof of [false,true]) {
  const plan=house(),building=plan.buildings[0];
  building.roof.sections=noRoof?[]:[{...section,overhang:1}];
  building.chimneys=[{id:'outside',at:[20,-14],size_ft:[1.5,1.5],top_ft:3}];
  near(detail.chimneyTop(building.chimneys[0],building.roof.sections,building),13,'wall eave fallback');
  assert.deepEqual(transformOrigin(plan,{kind:'chimney',building,piece:building.chimneys[0]}),[20,-14,13],'gizmo uses wall eave fallback');
  assert.ok(detail.chimneyGeometry(building.chimneys[0],building.roof.sections,0,building).length);
  const built=await build(plan);assert.ok(built.pieces.get('b:outside')?.length,'fallback chimney has pick geometry');
}
const demo=await build(config.demo);assert.ok(demo.pieces.has('pieces-house:pieces-chimney'));
console.log('PASS highest roof within ten feet, distant eave fallback, caps, batching, picking and gizmo');
"""
if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='chimney_demo_') as scratch:
        os.environ['CHAUFFEUR_DATA_DIR'] = scratch
        from tools.demo_seed import house_pieces_demo_model
        from services.twin_model_bridge import flatten
        sys.exit(test(DRIVER, {'demo': flatten(house_pieces_demo_model())}))
