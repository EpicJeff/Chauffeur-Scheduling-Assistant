"""Scenery map controls execute their real load, refresh, shift and auth paths."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const {mountNeighbourhoodDrawer}=await import(file('static/twin/neighbourhood/drawer.js'));
const node=id=>document.getElementById('twin-neighbourhood-'+id);
const calls=[],view={reloadNeighbourhood:async()=>calls.push('reload')};
let reply={status:'ready',fetched_at:'2026-12-11T00:00:00Z',missing:['elevation','land_cover','footprints'],frame:{shift_ft:[2,-3]}},http=200;
const api=async(path,init)=>{calls.push([path,init]);return {status:http,ok:http===200,json:async()=>reply};};
const drawer=mountNeighbourhoodDrawer(view,{api});
await drawer.reload();assert.match(node('status').textContent,/Ready/);assert.equal(node('x').value,'2');assert.equal(node('y').value,'-3');
assert.equal(node('missing').textContent,'No elevation · No land cover · No building footprints');
node('x').value='15';node('y').value='-20';click(node('save'));await new Promise(r=>setTimeout(r,0));
assert.deepEqual(JSON.parse(calls.find(c=>Array.isArray(c)&&c[0].endsWith('/shift'))[1].body),{shift_ft:[15,-20]});assert.equal(calls.includes('reload'),false,'revision watcher owns the map reload');
assert.equal(calls.length,2,'shift save performs no redundant GET');
click(node('reset'));await new Promise(r=>setTimeout(r,0));assert.deepEqual(JSON.parse(calls.filter(c=>Array.isArray(c)&&c[0].endsWith('/shift')).at(-1)[1].body),{shift_ft:[0,0]});
reply={...reply,refresh:{running:true,error:null,at:null}};await drawer.reload();assert.equal(node('status').textContent,'Fetching…');assert.equal(node('x').value,'2');assert.equal(node('refresh').disabled,true);
reply={...reply,refresh:{running:false,error:'Offline.',at:'2026-12-11T01:00:00Z'}};await drawer.reload();assert.equal(node('status').textContent,'Refresh failed: Offline.');assert.equal(node('x').value,'2');assert.equal(node('save').disabled,false);
const keptMissing=node('missing').textContent;
reply={status:'fetching'};await click(node('refresh'));
assert.equal(node('status').textContent,'Fetching\u2026');assert.equal(node('x').value,'2');assert.equal(node('y').value,'-3');
assert.equal(node('missing').textContent,keptMissing,'refresh acknowledgement keeps map metadata');assert.equal(node('refresh').disabled,true);
reply={status:'ready',frame:{shift_ft:[2,-3]},missing:[]};await drawer.reload();assert.equal(node('save').disabled,false,'kept map remains available after refresh');
http=422;reply={detail:'Each shift must be between -200 and 200 feet.'};click(node('save'));await new Promise(r=>setTimeout(r,0));assert.match(node('message').textContent,/between -200 and 200/);
http=409;reply={detail:'Already fetching'};click(node('refresh'));await new Promise(r=>setTimeout(r,0));assert.equal(node('message').textContent,'Already fetching');assert.equal(node('refresh').disabled,true);assert.equal(node('status').textContent,'Fetching\u2026');
http=200;reply={status:'none',reason:'No map key.'};await drawer.reload();assert.equal(node('status').textContent,'No map: No map key.');assert.equal(node('save').disabled,true);assert.equal(node('refresh').disabled,false);
reply={status:'unavailable',reason:'Offline.'};await drawer.reload();assert.equal(node('status').textContent,'Failed: Offline.');
reply={status:'fetching'};click(node('refresh'));await new Promise(r=>setTimeout(r,0));assert.equal(node('refresh').disabled,true);
http=403;await drawer.reload();assert.equal(node('actions').hidden,true);const before=calls.length;click(node('refresh'));click(node('reset'));assert.equal(calls.length,before);
drawer.stop();await drawer.reload();assert.equal(calls.length,before);
const get=document.getElementById.bind(document);document.getElementById=id=>id==='twin-neighbourhood-settings'?null:get(id);
const wall=mountNeighbourhoodDrawer(view,{api});await wall.reload();assert.equal(calls.length,before);wall.stop();
console.log('PASS neighbourhood drawer');
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    sys.exit(1 if code is None else code)
