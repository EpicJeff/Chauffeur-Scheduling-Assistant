"""Drive the real terrain editor's corner controls and focus under Node."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_terrain_tools_js import DRIVER as EDITOR

ROOT = Path(__file__).resolve().parents[1]
DRIVER = EDITOR.split('terrain.show();const card=')[0] + r"""
terrain.show();const card=descendants(shell).find(n=>n.id==='terrain-card');
const tick=()=>new Promise(r=>setTimeout(r,0));
const rows=()=>descendants(card).filter(n=>n.tag==='details'&&n.dataset.corner!==undefined);
const edges=()=>descendants(card).filter(n=>n.tag==='details'&&n.dataset.edge!==undefined);
const group=()=>descendants(card).find(n=>n.dataset.keepPlace==='corner-heights');
const input=(host,title)=>{const n=descendants(host).find(n=>n['aria-label']===title);assert.ok(n,title);return n;};
const change=async(host,title,value)=>{const n=input(host,title);n.value=String(value);n.dispatchEvent(new Event('change'));await tick();};
const click=async(host,text)=>{const matches=descendants(host).filter(n=>n.tag==='button'&&(n['aria-label']||n.textContent)===text);assert.equal(matches.length,1,text);matches[0].dispatchEvent(new Event('click'));await tick();};
const note=()=>descendants(card).some(n=>n.textContent==='Setting this replaces the corner blends.');
const pad={id:'pad',polygon:[[15,15],[25,15],[25,25],[15,25]],height:1,blend:6,rise_ft:[0,.5,2,1.5],blends:[2,4,6,8],
 edges:[{edge:'sharp',wall:{material:'block'}},{edge:'sharp',stair:{riser_in:7,tread_in:11}},
 {edge:'sharp',stair:{riser_in:7,tread_in:11,treads:false}},{edge:'slope'}]};
plan.site.terraces=[pad];terrain.choose('terraces','pad');
assert.equal(rows().length,4);assert.ok(!group());assert.ok(note());
assert.equal(descendants(rows()[2]).find(n=>n.tag==='summary').textContent,'Corner 3 \u00b7 +3 ft');
assert.equal(input(rows()[2],'Corner 3 Height (ft)').value,3);
for(let i=0;i<4;i++)for(const title of ['Height (ft)','Blend (ft)','Down 0.5 ft','Up 0.5 ft'])
 assert.equal(descendants(card).filter(n=>['input','button'].includes(n.tag)&&(n['aria-label']||n.textContent)===`Corner ${i+1} ${title}`).length,1);
for(const title of ['Blend (ft)','Down 0.5 ft','Up 0.5 ft'])
 assert.equal(descendants(card).filter(n=>['input','button'].includes(n.tag)&&(n['aria-label']||n.textContent)===title).length,1,'pad-wide control stays unique');
// Callbacks must read the latest plan, even before a card refresh arrives.
pad.rise_ft[0]=.25;
await change(rows()[2],'Corner 3 Height (ft)',4);
assert.deepEqual(ops.at(-1),{op:'update_pad',id:'pad',rise_ft:[.25,.5,3,1.5]});
pad.blends[0]=3;
await change(rows()[1],'Corner 2 Blend (ft)',9);assert.deepEqual(ops.at(-1).blends,[3,9,6,8]);
await click(rows()[2],'Corner 3 Down 0.5 ft');assert.deepEqual(ops.at(-1).rise_ft,[.25,.5,2.5,1.5]);
await click(rows()[2],'Corner 3 Up 0.5 ft');assert.deepEqual(ops.at(-1).rise_ft,[.25,.5,3,1.5]);
await change(card,'Pad height (ft)',2);assert.deepEqual(ops.at(-1),{op:'update_pad',id:'pad',height:2});assert.deepEqual(pad.rise_ft,[.25,.5,3,1.5]);
await click(card,'Up 0.5 ft');assert.equal(ops.at(-1).height,2.5);assert.deepEqual(pad.rise_ft,[.25,.5,3,1.5]);
await change(card,'Blend (ft)',5);assert.deepEqual(ops.at(-1),{op:'update_pad',id:'pad',blend:5});
delete pad.blends;delete pad.rise_ft;terrain.refresh();assert.ok(!note());
await change(rows()[1],'Corner 2 Height (ft)',3);assert.deepEqual(ops.at(-1).rise_ft,[0,.5,0,0]);
await change(rows()[3],'Corner 4 Blend (ft)',7);assert.deepEqual(ops.at(-1).blends,[5,5,5,7]);
// Range text and corner labels coexist with the handles.
pad.height=1;pad.rise_ft=[0,.5,2,1.5];terrain.refresh();
assert.ok(descendants(card).some(n=>n.textContent==='Pad 1 \u00b7 +1 to +3 ft'));
const overlay=view.renderer3.domElement.parentElement.children.filter(n=>n.className==='editor-handles').at(-1);
assert.ok(descendants(overlay).some(n=>n.className==='editor-terrain-label'&&n.textContent==='+1 to +3 ft'));
assert.equal(descendants(overlay).filter(n=>n.className==='editor-terrain-label'&&/^\+\d+(\.\d+)? ft$/.test(n.textContent)).length,4);
// Insert/remove previews use ground at the preview points, never shifted saved indices.
const {groundAt}=await import(file('static/twin/twin_ground.js'));
for(const insert of [true,false]){
 const handle=terrain.handles().find(h=>h.index===1&&!!h.insert===insert);
 const e={button:0,pointerId:9,clientX:handle.screen[0],clientY:handle.screen[1],altKey:!insert,shiftKey:true};
 assert.ok(terrain.pointerDown(e));terrain.pointerMove({...e,clientX:e.clientX+20});
 const preview=terrain.handles(),labels=descendants(overlay).filter(n=>n.className==='editor-terrain-label').slice(1);
 assert.equal(preview.filter(h=>!h.insert).length,insert?5:3);
 let corner=0;
 for(const h of preview){
  const height=groundAt(plan,...h.at),rect=view.renderer3.domElement.getBoundingClientRect();
  const v=new THREE.Vector3(h.at[0]*.3048,(height+.08)*.3048,-h.at[1]*.3048).project(view.camera);
  const expected=[rect.left+(v.x+1)*rect.width/2,rect.top+(1-v.y)*rect.height/2];
  assert.ok(h.screen.every((n,i)=>Math.abs(n-expected[i])<1e-6),'preview handle follows ground');
  if(!h.insert){
   const label=labels[corner++],rounded=Math.round(height*1000)/1000;
   assert.equal(label.textContent,`${rounded>0?'+':''}${rounded} ft`);
   assert.ok(Math.abs(parseFloat(label.style.left)-h.screen[0]-36)<1e-6,'label clears handle horizontally');
   assert.ok(Math.abs(parseFloat(label.style.top)-h.screen[1]+28)<1e-6,'label clears handle vertically');
  }
 }
 terrain.pointerUp(e,true);
}
const h=terrain.handles().find(h=>!h.insert&&h.index===2),event={button:0,pointerId:7,clientX:h.screen[0],clientY:h.screen[1]},before=ops.length;
assert.ok(terrain.pointerDown(event));terrain.pointerUp(event,false);
assert.equal(ops.length,before);assert.deepEqual(rows().map(n=>!!n.open),[false,false,true,false]);assert.ok(edges().every(n=>!n.open));
assert.deepEqual(terrain.handles().filter(h=>h.focused).map(h=>h.index),[2]);
edges()[1].open=true;edges()[1].dispatchEvent(new Event('toggle'));assert.ok(rows().every(n=>!n.open));
rows()[0].open=true;rows()[0].dispatchEvent(new Event('toggle'));assert.ok(edges().every(n=>!n.open));
terrain.choose('terraces','pad',{edge:1});assert.ok(rows().every(n=>!n.open));
terrain.choose('terraces','pad',{corner:2});assert.ok(rows()[2].open);
pad.polygon.push([14,20]);pad.rise_ft.push(0);pad.blends.push(5);pad.edges.push({edge:'slope'});terrain.refresh();
assert.ok(rows().every(n=>!n.open));assert.ok(!terrain.handles().some(h=>h.focused));
pad.polygon=Array.from({length:13},(_,i)=>[20+5*Math.cos(i*2*Math.PI/13),20+5*Math.sin(i*2*Math.PI/13)]);
delete pad.rise_ft;delete pad.blends;pad.edges=pad.polygon.map(()=>({edge:'slope'}));terrain.choose('terraces','pad');
assert.ok(group()&&!group().open);assert.equal(rows().length,13);assert.ok(rows().every(n=>n.parentElement===group()));
terrain.choose('terraces','pad',{corner:12});assert.ok(group().open&&rows()[12].open);
group().open=false;group().dispatchEvent(new Event('toggle'));
assert.ok(rows().every(n=>!n.open));assert.ok(!terrain.handles().some(h=>h.focused));
await change(card,'Pad height (ft)',1.5);assert.ok(!group().open,'save preserves collapsed group');
await change(card,'Pad height (ft)',1);
terrain.choose('terraces','pad',{corner:1});assert.ok(group().open&&rows()[1].open);
assert.ok(descendants(card).some(n=>n.textContent==='Pad 1 \u00b7 +1 ft'),'flat row unchanged');
pad.height=-1.23456;terrain.refresh();assert.ok(descendants(card).some(n=>n.textContent==='Pad 1 \u00b7 \u22121.23456 ft'),'flat row precision unchanged');pad.height=1;
// Read-only still shows values, but every corner input and button is disabled.
writable=false;terrain.refresh();assert.ok(rows().every(row=>descendants(row).filter(n=>['input','button'].includes(n.tag)).every(n=>n.disabled)));
writable=true;Object.assign(pad,{polygon:[[15,15],[25,15],[25,25],[15,25]],rise_ft:[0,.5,2,1.5],edges:[{edge:'sharp',wall:{material:'block'}},{edge:'sharp',stair:{riser_in:7}},{edge:'sharp',stair:{riser_in:7}},{edge:'slope'}]});terrain.choose('terraces','pad');
await change(card,'Edge 1 Top','stepped');assert.equal(ops.at(-1).edges[0].wall.top,'stepped');
await change(card,'Edge 1 Top','follow');assert.ok(!('top' in ops.at(-1).edges[0].wall));
const fallNotes=()=>descendants(card).filter(n=>n.textContent?.startsWith('Edge falls '));
assert.equal(fallNotes().length,1);assert.equal(fallNotes()[0].textContent,'Edge falls 18 in along its length; the stair stays level at the high corner.');
pad.rise_ft=[0,0,7/12,0];terrain.refresh();assert.equal(fallNotes().length,0,'exactly one riser is not warned');
abort.abort();view.dispose();console.log('Passed: corner operations, range labels, mutually exclusive focus, grouping, read-only, wall top and stair fall');
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': kit})
    print(output)
    sys.exit(code or 0)
