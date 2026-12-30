"""Street house card uses real DOM handlers, saving and THREE outline."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const THREE=await import('three');
const {mountHouseCard}=await import(file('static/twin/neighbourhood/house_card.js'));
const {PARTS}=await import(file('static/twin/neighbourhood/colours.js'));
let picks=null,exists=true;const calls=[],order=[];
const n={updating:false,houseUpdating(){return this.updating;},housePicks:()=>picks,houseLook:()=>exists?{parts:PARTS,colours:Object.fromEntries(PARTS.map(p=>[p,picks?.colours?.[p]||'#aabbcc'])),materials:{wall:picks?.materials?.wall||'lap_siding_smooth',roof:'shingle'},picked:picks}:null,
 houseBox:()=>new THREE.Box3(new THREE.Vector3(),new THREE.Vector3(1,1,1)),setHousePicks:(id,p)=>{picks=p;},
 acceptHouseColours:async()=>order.push('answer'),releaseHousePicks:()=>order.push('release')};
const host=document.createElement('div');document.body.append(host);
const view={scene:new THREE.Scene(),renderer3:{domElement:host},neighbourhood:n,render(){},neighbourhoodEnabled:true};
const api=async(path,opts)=>{calls.push([path,opts]);return {ok:true,json:async()=>({house_colours:{stamp:'saved',houses:{a:picks}}})};};
const card=mountHouseCard(view,{api,canEdit:()=>true});
const back=document.createElement('button');document.body.append(back);back.focus();
card.open('a');const panel=document.getElementById('twin-house-card');assert.equal(panel.getAttribute('role'),'dialog');
assert.equal(panel.querySelector('h2').textContent,'Street house');assert.equal(panel.querySelectorAll('input').length,7);
const colour=panel.querySelector('input');colour.value='#ff0000';fire(colour,'input');tick();fire(colour,'change');
assert.equal(picks.colours.wall,'#ff0000');assert.equal(calls.length,0);
const button=text=>[...panel.querySelectorAll('button')].find(b=>b.textContent===text);
click(button('Undo'));assert.equal(picks,null);
colour.value='#00ff00';fire(colour,'input');tick();fire(colour,'change');
click(button('Back to automatic'));assert.equal(picks,null);click(button('Undo'));assert.equal(picks.colours.wall,'#00ff00');
const select=panel.querySelector('select');select.value='brick';fire(select,'change');assert.equal(colour.hidden,true);
click(button('Undo'));assert.equal(colour.hidden,false);
card.close();await new Promise(r=>setTimeout(r,0));assert.equal(calls.length,1);assert.deepEqual(order,['answer','release']);
assert.equal(document.activeElement,back);assert.equal(view.scene.children.length,0);
card.open('a');fire(document,'keydown',{key:'Escape'});assert.equal(card.current(),null);
card.open('a');exists=false;fire(host,'twinneighbourhoodchange');assert.equal(card.current(),null);
card.stop();assert.equal(panel.parentElement,null);
const pause=ms=>new Promise(r=>setTimeout(r,ms));
function rigCard({parts=['wall','roof'],api:send}={}){
 let local=undefined,saved=null,alive=true,paints=0;const order=[],calls=[];
 const node=document.createElement('div');document.body.append(node);
 const owner={updating:false,houseUpdating(){return this.updating;},housePicks:()=>local===undefined?saved:local,houseLook:()=>alive?{parts,colours:Object.fromEntries(parts.map(p=>[p,local?.colours?.[p]||saved?.colours?.[p]||'#abcdef'])),materials:{wall:local?.materials?.wall||'lap_siding_smooth',roof:local?.materials?.roof||'asphalt_shingle'}}:null,
  houseBox:()=>new THREE.Box3(new THREE.Vector3(),new THREE.Vector3(2,2,2)),setHousePicks:(id,p)=>{local=p;paints++;},
  acceptHouseColours:async data=>{saved=data.houses.a;order.push('answer');},releaseHousePicks:()=>{order.push('release');local=undefined;}};
 const view={scene:new THREE.Scene(),renderer3:{domElement:node},neighbourhood:owner,neighbourhoodEnabled:true,render(){}};
 const api=async(path,options)=>{calls.push([path,options]);return send?send(path,options):{ok:true,json:async()=>({house_colours:{houses:{a:local}}})};};
 const card=mountHouseCard(view,{api,canEdit:true});card.open('a');
 const panel=document.getElementById('twin-house-card'),button=text=>[...panel.querySelectorAll('button')].find(b=>b.textContent===text);
 const edit=(hex,part='wall')=>{const input=panel.querySelector(`[data-part="${part}"] input`);input.value=hex;fire(input,'input');tick();fire(input,'change');};
 return {card,panel,owner,view,calls,order,edit,button,get picks(){return local===undefined?saved:local;},get paints(){return paints;},gone(){alive=false;fire(node,'twinneighbourhoodchange');},stop(){card.stop();node.remove();}};
}
{
 const t=rigCard();assert.equal(t.panel.querySelectorAll('input').length,2);
 const input=t.panel.querySelector('input');for(const hex of ['#111111','#222222','#333333']){input.value=hex;fire(input,'input');}
 assert.equal(t.paints,0);tick();assert.equal(t.paints,1,'one repaint per frame');fire(input,'change');
 await pause(560);assert.equal(t.calls.length,0,'600ms quiet period');await pause(70);assert.equal(t.calls.length,1);
 assert.equal(t.picks.colours.wall,'#333333');assert.deepEqual(t.order,['answer','release']);
 t.edit('#444444');click(t.button('Undo'));assert.equal(t.picks.colours.wall,'#333333');
 const clear=t.panel.querySelector('[data-part="wall"] button');click(clear);assert.equal(t.picks,null);click(t.button('Undo'));assert.equal(t.picks.colours.wall,'#333333');
 t.edit('#555555');t.card.open('b');await pause(0);assert.equal(t.calls.length,2,'switch saves immediately');assert.equal(JSON.parse(t.calls[1][1].body).house,'a');t.stop();
}
{
 const pending=[];const t=rigCard({api:async(path,options)=>new Promise(resolve=>pending.push({resolve,body:JSON.parse(options.body)}))});
 t.edit('#111111');await pause(630);assert.equal(pending.length,1);
 t.edit('#222222');t.card.close();assert.equal(pending.length,1,'one request per house');
 pending[0].resolve({ok:true,json:async()=>({house_colours:{houses:{a:{colours:{wall:'#111111'},materials:{}}}}})});await pause(0);
 assert.equal(pending.length,2);assert.equal(pending[1].body.colours.wall,'#222222');assert.deepEqual(t.order,['answer'],'newer change retains hold');
 pending[1].resolve({ok:true,json:async()=>({house_colours:{houses:{a:{colours:{wall:'#222222'},materials:{}}}}})});await pause(0);
 assert.deepEqual(t.order,['answer','answer','release']);assert.equal(t.picks.colours.wall,'#222222');t.stop();
}
for(const [status,text] of [[500,'Not saved.'],[409,'The map changed. Open the house again.'],[403,'Only a parent can change this.']]){
 let failing=true;const alerts=[];window.showGlobalAlert=message=>alerts.push(message);
 const t=rigCard({api:async()=>failing?{ok:false,status}:{ok:true,json:async()=>({house_colours:{houses:{a:{colours:{wall:'#ff0000'},materials:{}}}}})}});
 t.edit('#ff0000');await pause(630);assert.equal(t.panel.querySelector('[role="status"]').textContent,text);assert.equal(t.picks.colours.wall,'#ff0000');assert.equal(t.button('Try again').hidden,false);
 if(status===500){failing=false;click(t.button('Try again'));await pause(0);assert.equal(t.panel.querySelector('[role="status"]').textContent,'');assert.deepEqual(t.order,['answer','release']);}
 else {t.card.close();await pause(0);assert.deepEqual(alerts,[text]);assert.ok(t.picks,'failure keeps hold');}
 t.stop();
}
{
 const t=rigCard();t.edit('#777777');fire(window,'pagehide');await pause(0);assert.equal(t.calls.length,1);assert.equal(t.calls[0][1].keepalive,true);t.stop();
}
{
 const t=rigCard();t.edit('#777777');t.gone();await pause(650);assert.equal(t.calls.length,0,'gone house never saved');assert.equal(t.card.current(),null);t.stop();
}
{
 const t=rigCard();t.owner.updating=true;const select=t.panel.querySelector('select');select.value='brick';fire(select,'change');
 assert.equal(t.panel.querySelector('[role="status"]').textContent,'Updating the house\u2026');assert.equal(t.panel.querySelector('input').hidden,true);
 t.owner.updating=false;await pause(270);assert.equal(t.panel.querySelector('[role="status"]').textContent,'');t.stop();
}

{
 const t=rigCard();const input=t.panel.querySelector('input');
 input.value='#123456';fire(input,'input');
 const select=t.panel.querySelector('select');select.value='brick';fire(select,'change');
 assert.equal(t.picks.colours.wall,'#123456','pending frame survives changing material');
 assert.equal(t.picks.materials.wall,'brick');click(t.button('Undo'));assert.equal(t.picks.colours.wall,'#123456');
 click(t.button('Undo'));assert.equal(t.picks,null,'colour drag and material are separate steps');
 const line=t.view.scene.children[0];assert.equal(line.isLineSegments,true);assert.equal(line.material.fog,false);assert.equal(t.view.scene.children.length,1);
 const geometry=line.geometry,material=line.material;let disposed=0;geometry.addEventListener('dispose',()=>disposed++);material.addEventListener('dispose',()=>disposed++);
 const swapped=new THREE.Box3(new THREE.Vector3(2,2,2),new THREE.Vector3(4,4,4));t.owner.houseBox=()=>swapped;
 fire(t.view.renderer3.domElement,'twinneighbourhoodchange');assert.equal(t.view.scene.children[0],line);assert.deepEqual(line.box,swapped);
 t.card.close();assert.equal(disposed,2);assert.equal(t.view.scene.children.length,0);t.stop();
}
{
 const t=rigCard();const first=t.panel.querySelector('button'),last=t.panel.querySelector('[data-part="roof"] select');
 first.focus();fire(document,'keydown',{key:'Tab',shiftKey:true});assert.ok(document.activeElement===last,'Shift+Tab wraps to the last material select');
 fire(document,'keydown',{key:'Tab'});assert.ok(document.activeElement===first,'Tab wraps back to Close');t.stop();
}
console.log('PASS street house card, persistence, failures, lifecycle and focus');
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    assert code == 0
