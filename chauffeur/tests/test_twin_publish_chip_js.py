"""Exercise publish UI actions with the real chip and app confirm path."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
DRIVER = r"""
const {createStatusChip}=await import(file('static/twin/editor/status_chip.js'));
const {confirmDraftReset}=await import(file('static/twin/editor/dialog.js'));
const flush=async()=>{for(let i=0;i<20;i++)await new Promise(r=>setImmediate(r));};
let snapshot,bake,posts,starts,refreshes,resets,answer,dialogs,fail,release,missingRuntime=false;
const host=document.createElement('div');document.body.append(host);
const chip=createStatusChip(host,{
 getSnapshot:()=>snapshot,getRuntime:()=>missingRuntime?undefined:({state:()=>bake,start:()=>{starts++;bake.baking=true;return new Promise(r=>release=r);},cancel:()=>{bake.baking=false;}}),
 post:async(path,body)=>{posts.push([path,body]);if(fail)throw new Error(fail);},
 refresh:async()=>{refreshes++;snapshot.published.matches=true;},reset:async()=>{resets++;},confirmReset:confirmDraftReset
});
window.promptConfirm=async(...args)=>{dialogs.push(args);return answer;};
function init(){snapshot={current_round:2,lighting:'new',published:{round:1,lighting:'old',matches:false}};bake={key:'key',complete:false,baking:false,stale:['lamp'],done:0,total:2};posts=[];starts=refreshes=resets=0;dialogs=[];answer=false;fail=null;chip.update({});}
const said=()=>{const walk=n=>n.hidden?'':n.textContent;return [...host.children].map(walk).join(' ');};
const button=label=>[...host.querySelectorAll('button')].find(n=>n.textContent===label);
const press=async label=>{const n=button(label);assert.ok(n&&!n.hidden,'visible '+label);n.click();await flush();};
init();snapshot.published.matches=true;chip.update({});assert.match(said(),/Live/);assert.equal(button('Publish').hidden,true);
snapshot.published.matches=false;chip.update({});assert.match(said(),/Draft not live/);
const link=host.querySelector('a');assert.equal(link.getAttribute('target'),'_blank');assert.equal(link.getAttribute('rel'),'noopener');assert.match(link.getAttribute('href'),/house\/twin\?draft=1$/);
bake={...bake,complete:true,stale:[]};await press('Publish');assert.deepEqual(posts,[['publish',{round:2,key:'key'}]]);assert.equal(refreshes,1);assert.match(said(),/Live/);
init();bake={...bake,complete:true,stale:[],staleGrids:['lamp']};await press('Publish');assert.equal(starts,1);await press('Cancel');release();await flush();assert.equal(posts.length,0);
init();snapshot.lighting='old';bake.blocked='Saving edits; bake when they land';await press('Publish');assert.equal(posts.length,0);assert.match(said(),/Saving edits/);
init();snapshot.lighting='old';await press('Publish');assert.equal(posts.length,0);assert.equal(starts,1);
bake={...bake,baking:false,complete:true,stale:[]};release();await flush();assert.deepEqual(posts,[['publish',{round:2,key:'key'}]]);
init();await press('Publish');assert.equal(starts,1);assert.match(said(),/Publishing: baking 0 of 2/);assert.equal(posts.length,0);
bake.done=1;chip.update({});assert.match(said(),/Publishing: baking 1 of 2/);
bake={...bake,baking:false,complete:true,stale:[],done:2};release();await flush();assert.equal(posts.length,1);assert.deepEqual(posts[0][1],{round:2,key:'key'});
init();await press('Publish');snapshot.current_round=3;chip.update({});assert.match(said(),/Edit made: publish cancelled/);bake={...bake,baking:false,complete:true,stale:[]};release();await flush();assert.equal(posts.length,0);
init();bake={...bake,complete:true,stale:[]};fail='Bake this house before publishing.';await press('Publish');assert.match(said(),/Bake this house before publishing\./);
init();bake={...bake,complete:true,stale:[]};fail='Only a parent can publish.';await press('Publish');assert.match(said(),/Only a parent can publish/);
init();await press('Back to published');assert.equal(resets,0);assert.equal(posts.length,0);assert.ok(dialogs[0].join(' ').includes('Put the draft back to the published house? Your unpublished edits stay in history.'));
answer=true;await press('Back to published');assert.deepEqual(posts,[['draft/reset',{}]]);assert.equal(resets,1);
init();bake.blocked='Switch off Unlit to bake';await press('Publish');assert.match(said(),/Switch off Unlit to bake/);assert.equal(starts,0);
init();await press('Publish');bake.blocked='Saving edits; bake when they land';chip.update({});assert.match(said(),/Edit made: publish cancelled/);release();await flush();assert.equal(posts.length,0);
init();await press('Publish');await press('Cancel');bake={...bake,baking:false,complete:true,stale:[]};release();await flush();assert.equal(posts.length,0);
init();await press('Publish');bake.error='Bake failed';bake.baking=false;release();await flush();assert.match(said(),/Bake failed/);assert.equal(posts.length,0);
// A runtime can stop after invalidation without reporting an error.
init();await press('Publish');chip.update({});bake.baking=false;chip.update({});
assert.match(said(),/Lighting bake stopped: publish cancelled/);assert.equal(button('Cancel').hidden,true);
release();await flush();assert.equal(posts.length,0);
// Retry backoff is still a live publish intent, even between runs.
init();await press('Publish');chip.update({});bake.baking=false;bake.retryAt=Date.now()+5000;chip.update({});
assert.equal(button('Cancel').hidden,false);await press('Cancel');release();await flush();assert.equal(posts.length,0);
// A pressed bake repairs old errors and damaged pages; wait for it to stop.
init();bake.error='Earlier bake failed';await press('Publish');assert.equal(starts,1);
chip.update({});assert.equal(button('Cancel').hidden,false);assert.equal(posts.length,0);
bake={...bake,error:null,baking:false,complete:true,stale:[]};release();await flush();assert.equal(posts.length,1);
init();await press('Publish');bake.error='Damaged page';chip.update({});
assert.equal(button('Cancel').hidden,false);assert.equal(posts.length,0);
bake={...bake,error:null,baking:false,complete:true,stale:[]};release();await flush();assert.equal(posts.length,1);
init();missingRuntime=true;await press('Publish');assert.match(said(),/Lighting bake is not available on this view\./);
assert.equal(posts.length,0);assert.equal(starts,0);missingRuntime=false;
init();await press('Publish');assert.equal(button('Cancel').getAttribute('title'),'Cancel publish and stop the bake');
await press('Cancel');release();await flush();
// Auto-clearing the note must remove its flex gap as well as its text.
const nativeTimeout=setTimeout;let clearNotice;
globalThis.setTimeout=(fn,ms)=>{if(ms===5000){clearNotice=fn;return 0;}return nativeTimeout(fn,ms);};
init();bake.blocked='Switch off Unlit to bake';await press('Publish');
const note=host.querySelector('.editor-publish').children.at(-1);assert.equal(note.hidden,false);
clearNotice();assert.equal(note.textContent,'');assert.equal(note.hidden,true);globalThis.setTimeout=nativeTimeout;
// Cook status keeps Live and permits a publish without new edits.
let cooked={cooked:null,current:false},cookJob=null,online=false,cookPosts=[],cookCancels=[];
const cookHost=document.createElement('div');document.body.append(cookHost);
const cookSnapshot={current_round:2,published:{round:1,key:'existing',matches:true}};
const cookChip=createStatusChip(cookHost,{getSnapshot:()=>cookSnapshot,getRuntime:()=>({state:()=>({})}),
 post:async(path,body)=>cookPosts.push([path,body]),refresh:async()=>{},
 queue:{cooked:()=>cooked,cookJob:()=>cookJob,connected:()=>online,active:()=>null,
 cancel:async id=>cookCancels.push(id),subscribe:()=>()=>{},onFinished:()=>()=>{}}});
const cookButton=label=>[...cookHost.querySelectorAll('button')].find(b=>b.textContent===label);
assert.equal(cookButton('Publish').hidden,false);assert.match(cookHost.textContent,/No cooked house yet. Start the bake PC to make one./);
cookButton('Publish').click();await flush();assert.deepEqual(cookPosts,[['publish',{round:1,key:'existing'}]]);
cooked={cooked:{key:'old'},current:false};online=true;cookJob={id:'cook',state:'running',kind:'cooked',progress:{phase:'cooked:write',done:1,total:3}};
cookChip.update({});assert.equal(cookButton('Publish').hidden,true);assert.equal(cookButton('Cancel').hidden,false);
assert.match(cookHost.textContent,/Cooking the house on the PC \(1 of 3\)/);
cookSnapshot.published.matches=false;cookChip.update({});assert.equal(cookButton('Publish').hidden,false);
cookButton('Cancel').click();await flush();assert.deepEqual(cookCancels,['cook']);
// In-tab publish Cancel stays enabled even if an older cookJob has cancel_requested.
let tabRelease, tabBake={key:'key',complete:false,baking:false,stale:['lamp'],done:0,total:2};
let tabCancels=0;
const tabHost=document.createElement('div');document.body.append(tabHost);
const tabChip=createStatusChip(tabHost,{
 getSnapshot:()=>({current_round:2,published:{round:1,matches:false}}),
 getRuntime:()=>({state:()=>tabBake,start:()=>{tabBake.baking=true;return new Promise(r=>tabRelease=r);},cancel:()=>{tabCancels++;tabBake.baking=false;}}),
 post:async()=>{},refresh:async()=>{},
 queue:{cooked:()=>({cooked:{key:'old'},current:false}),cookJob:()=>({id:'cook',state:'running',kind:'cooked',cancel_requested:true}),
  connected:()=>false,active:()=>null,cancel:async()=>{},subscribe:()=>()=>{},onFinished:()=>()=>{}}
});
const tabBtn=label=>[...tabHost.querySelectorAll('button')].find(b=>b.textContent===label);
tabBtn('Publish').click();await flush();
assert.equal(tabBtn('Cancel').hidden,false);
assert.equal(tabBtn('Cancel').disabled,false,'in-tab publish Cancel must not be disabled by a cancelling cookJob');
tabBtn('Cancel').click();await flush();
assert.equal(tabCancels,1);
tabRelease();await flush();
tabChip.dispose();
cookChip.dispose();
chip.dispose();console.log('PASS publish chip');process.exit(0);
"""
if __name__ == '__main__':
 code, output=run_node(PRELUDE+DRIVER, {'root':Path(__file__).resolve().parents[1].as_posix()})
 print(output);raise SystemExit(code)
