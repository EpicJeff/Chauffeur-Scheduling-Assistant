"""Phone house questions, executable node DOM harness; all data invented."""
from harness import check
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class HouseAsk(unittest.TestCase):
    def test_endpoint_contract_and_notification(self):
        import json
        import time
        from test_house_watch_endpoints import Endpoints
        from services import storage
        import main
        fixture = Endpoints()
        fixture.setUp()
        try:
            aid = storage.save_house_ask(dict(check_id='quill', opened_ts=time.time(), state='open', recipients=['parent'], text='Quill lamp?'))
            response = fixture.call('GET', '/asks')
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            links = [main._card_notification_path(fixture.members[0], 'house_ask', {'id': value}, '/app') for value in (aid, 'test-quill')]
            source = (ROOT / 'static/pwa_cards.js').read_text(encoding='utf-8') + (ROOT / 'static/pwa_house_ask.js').read_text(encoding='utf-8')
            script = source + '\nconst assert=require("assert"); const payload=' + json.dumps(payload) + '; const links=' + json.dumps(links) + ';' + r"""
const selected=pwaHouseAskRows(payload.asks);assert.equal(selected.length,1);
assert.equal(selected[0].text,'Quill lamp?');assert(selected[0].buttons.length);
assert.equal(pwaHouseAskState(selected[0]),'');assert(selected[0].opened_ts>0);assert('answer' in selected[0]);
for(const link of links) {const card=pwaCardFromQuery(link.slice(link.indexOf('?')));assert.equal(card.card,'house_ask');assert(card.params.id);}
"""
            subprocess.run(['node','-'],input=script,text=True,check=True,timeout=20)
        finally:
            fixture.doCleanups()

    def test_pin_device_refusal_and_worker_token(self):
        source=(ROOT/'templates/app.html').read_text(encoding='utf-8')
        def function(name):
            start=source.index('async function '+name+'(')
            return source[start:source.index('\n        }',start)+10]
        script=r"""
const assert=require('assert');
let selectedMemberId='quill', membersData=[{id:'quill',name:'Quill',has_pin:true}], apiBase='/';
const values=new Map(),alerts=[];let mirrors=0,requests=0;
const localStorage={getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v)};
const showGlobalAlert=s=>alerts.push(s),promptForPin=async()=>({action:'ok',value:'1234'});
const mirrorTokenToServiceWorker=async()=>{mirrors++;assert.equal(values.get('chauffeur_member_token'),'new-proof');};
let replies=[];const fetch=async()=>{requests++;assert(requests<=3);return replies.shift();};
const refusal=detail=>({ok:false,status:403,json:async()=>({detail})});
const success={ok:true,status:200,json:async()=>({token:'new-proof'})};
"""+function('ensureMemberAuth')+'\n'+function('pwaProveMember')+r"""
(async()=>{
 replies=[refusal('Sign in on this device first.')];assert.equal(await pwaProveMember(),false);assert.equal(requests,1);assert.deepEqual(alerts,['Sign in on this device first.']);
 requests=0;replies=[refusal('Wrong PIN'),success];assert.equal(await pwaProveMember(),true);assert.equal(requests,2);assert.equal(mirrors,1);assert.equal(alerts[1],'Wrong PIN');
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(['node','-'],input=script,text=True,capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_review_breaks_are_caught(self):
        breaks=[
            ("encodeURIComponent(e.row.id)","'another-question'"),
            ('JSON.stringify({answer:value})',"JSON.stringify({answer:'do'})"),
            ('if (!alive()) return;\n                [res, data] = await post();','[res, data] = await post();'),
            ("owner === selectedMemberId","true"),
            ("e.row = {...e.row, state:'gone', buttons:[], result:null};",'e.row = e.row;'),
            ('denied = true; rows = []; entries.clear();','rows = []; entries.clear();'),
            ("row.importance === 'urgent' && row.state === 'open'","row.state === 'open'"),
            ("b.answer === 'do' && !primary","false"),
            ("text('span',b.effect,'ah-house-effect')","text('span','','ah-house-effect')"),
            ('[404,409,410].includes(res.status)','[404,410].includes(res.status)'),
        ]
        for old,new in breaks:
            case=HouseAsk('test_card');case.breaks=[(old,new)]
            result=unittest.TestResult();case.run(result)
            self.assertTrue(result.errors or result.failures,old)

    def test_card(self):
        source = (ROOT / 'static/pwa_cards.js').read_text(encoding='utf-8') + (ROOT / 'static/pwa_house_ask.js').read_text(encoding='utf-8')
        for old,new in getattr(self,'breaks',[]):
            self.assertIn(old,source); source=source.replace(old,new,1)
        script = r"""
const assert = require('assert');
class El {
 constructor(tag) {this.tag=tag;this.children=[];this.className='';this.textContent='';this.disabled=false;}
 append(...nodes) { for(const n of nodes) {n.parent=this;this.children.push(n);} }
 remove() { if(this.parent) this.parent.children=this.parent.children.filter(n=>n!==this); }
 replaceChildren(...nodes) {this.children=[];this.append(...nodes);}
 insertBefore(n,before) {n.parent=this;this.children.splice(this.children.indexOf(before),0,n);}
 focus() {document.activeElement=this;}
 setAttribute() {}
 querySelector(s) {return this.children.find(n=>n.className===s.slice(1)) || null;}
}
let visibility, hidden=false, pendingTimers=new Map(), serial=0;
global.document={createElement:t=>new El(t),documentElement:{hasAttribute:()=>false},
 get hidden(){return hidden;},addEventListener:(n,fn)=>visibility=fn,removeEventListener:()=>visibility=null};
global.location={search:''};
global.currentMemberRole=()=> 'parent';
global.setTimeout=(fn,ms)=>{pendingTimers.set(++serial,{fn,ms});return serial;};
global.clearTimeout=id=>pendingTimers.delete(id);
global.selectedMemberId='quill';
let expectedId='x', expectedAnswer='do';
let rows=[], posts=0, reads=0, response=null, offline=false, finish, readStatus=200;
global.fetch=async(url,opts)=>{
 if(opts) {assert.equal(url,'/api/house-watch/asks/'+encodeURIComponent(expectedId)+'/answer'); assert.deepEqual(JSON.parse(opts.body),{answer:expectedAnswer}); posts++; if(finish) await new Promise(r=>finish=r); if(offline) throw Error();
 if(!response) rows=rows.map(a=>a.id===expectedId?{...a,state:'answered'}:a);
 return response || {ok:true,json:async()=>({message:'Sent.'})}; }
 reads++; return {ok:readStatus===200,status:readStatus,json:async()=>({asks:rows.map(a=>({...a}))})};
};
const flush=async()=>{for(let i=0;i<60;i++) await Promise.resolve();};
const row=(id,extra={})=>({id,text:'<img onerror=quill>',state:'open',importance:'important',buttons:[{answer:'do',label:'Close Quill',effect:'Closes Quill'},{answer:'not_now',label:'Not this time',effect:'Quiet'}],...extra});
""" + source + r"""
(async()=>{
 assert.deepEqual(pwaHouseAskRows([row('old',{opened_ts:1}),row('new',{opened_ts:2}),row('urgent',{importance:'urgent'})]).map(a=>a.id),['urgent','new','old']);
 for(const [answer,words] of Object.entries({do:'said yes',always:'said always do this',not_now:'said not this time',never:"said don't ask again"})) assert(pwaHouseAskState(row('x',{answered_by:'Testerson',answer})).includes(words));
 assert(pwaHouseAskState(null,'test-quill').startsWith('This was a test'));
 assert.equal(pwaHouseAskState(null,'gone'),'This question is no longer here.');
 assert.equal(pwaHouseAskState(row('x',{state:'ended'})),'This is over. Nothing to do.');
 assert(pwaHouseAskState(row('x',{auto:true,result_status:'done',result:'Confirmed'})).includes('I did this by myself. Confirmed'));
 for(const phrase of ['house questions','house question','what did you notice']) assert.equal(pwaCardMatch(phrase).card,'house_ask');
 assert.equal(pwaCardFromQuery('?card=house_ask&card_id=test-quill').params.id,'test-quill');
 const dismissed=new Set(pwaHouseQuestionIds({questions:'a,b,c'}));
 assert(pwaHouseQuestionsDismissed({questions:'a,b'},dismissed));assert(pwaHouseQuestionsDismissed({id:'a'},dismissed));assert(!pwaHouseQuestionsDismissed({questions:'a,b,d'},dismissed));
 const now=new Date(), drive={kind:'drive',eventId:'quill',start:new Date(+now-1000),end:new Date(+now+1000)};
 const input={rows:[drive],needs:[{kind:'mission_ask',title:'Mission'}],houseAsks:[row('x',{importance:'urgent'})],suggestion:{id:'s',lead:true}};
 assert.deepEqual(pwaGreetingCandidates(input,now).slice(0,3).map(a=>a.card),['drive','house_ask','needs_you']);
 input.houseAsks=[row('x')];assert.deepEqual(pwaGreetingCandidates(input,now).slice(0,3).map(a=>a.card),['drive','needs_you','house_ask']);
 input.houseAsks.push(row('y'));assert.equal(pwaGreetingCandidates(input,now)[2].why,'2 questions about the house');
 rows=[row('x'),row('y')];const host=new El('div'), restore=pwaMountHouseAsk(host,{});await flush();
 const wrap=host.children[0], first=wrap.children[0], second=wrap.children[1], actions=first.children[2], btn=actions.children[0];
 assert.equal(first.children[1].textContent,'<img onerror=quill>');assert.equal(btn.children[0].textContent,'Close Quill');assert(btn.className.includes('ah-house-answer-primary'));assert.equal(btn.children[1].textContent,'Closes Quill');assert.equal(first.children[0].textContent,'');
 const tick=async()=>{const t=[...pendingTimers.values()][0];pendingTimers.clear();if(t) await t.fn();await flush();};
 btn.focus();await tick();assert.strictEqual(document.activeElement,btn);assert.strictEqual(wrap.children[0],first);assert.strictEqual(actions.children[0],btn);
 assert.equal([...pendingTimers.values()][0].ms,10000);
 finish=true;btn.onclick();btn.onclick();assert.equal(posts,1);assert(actions.children.every(b=>b.disabled));finish();finish=null;await flush();
 assert.equal([...pendingTimers.values()][0].ms,3000);
 assert.strictEqual(wrap.children[1],second);assert.strictEqual(second.children[2].children[0].disabled,false);
 const realNow=Date.now;Date.now=()=>realNow()+90001;await tick();
 assert(first.children[3].textContent.includes('Still checking. The result will show here.'));Date.now=realNow;
 rows=[row('x',{state:'answered',answered_by:'Testerson',answer:'do',result:'Confirmed'}),row('y')];await tick();
 assert.equal(first.children[3].textContent,'Confirmed');assert.equal(pwaHouseAskShowing,1);
 rows=[row('x',{state:'answered'}),row('y',{state:'answered',answered_by:'Testerson',answer:'do',result:'Shut'})];await tick();
 assert.equal(second.children[3].textContent,'Testerson answered: said yes. Shut');assert.equal(second.children[2].children.length,0);
 rows=[row('x',{state:'answered'}),row('late',{importance:'urgent'})];visibility();await flush();
 assert.equal(wrap.children[0].children[1].textContent,rows[1].text);assert.equal(wrap.children[0].children[0].textContent,'Urgent');assert.equal(wrap.children.length,3);
 hidden=true;visibility();assert.equal(pendingTimers.size,0);let before=reads;await tick();assert.equal(reads,before);
 hidden=false;visibility();await flush();restore();restore();assert.equal(pendingTimers.size,0);assert.equal(visibility,null);assert.equal(pwaHouseAskShowing,0);
 // Refusals including PIN never retry a POST; connection loss enables another deliberate tap.
 for(const mode of ['pin','refusal','offline']) {
  expectedId='z'; rows=[row('z')]; response=mode==='offline'?null:{ok:false,status:403,json:async()=>({detail:'Quill proof needed',needs:mode==='pin'?'pin':null})};offline=mode==='offline';
  const h=new El('div'),stop=pwaMountHouseAsk(h,{id:'z'});await flush();const q=h.children[0].children[0],b=q.children[2].children[0],n=posts;
  b.onclick();await flush();assert.equal(posts,n+1);assert.equal(b.disabled,false);assert(q.children[3].textContent.includes(mode==='offline'?'Could not reach the house':'Quill proof needed'));stop();
 }
 offline=false;response=null;
 { // The PIN step carries the same answer once more, and only after the PIN was right.
  for(const proved of [true,false]) {
   expectedId='p'; rows=[row('p')];response={ok:false,status:403,json:async()=>({detail:'Enter your PIN',needs:'pin'})};
   global.pwaProveMember=async()=>{if(proved) response=null;return proved;};
   const h=new El('div'),stop=pwaMountHouseAsk(h,{id:'p'});await flush();const q=h.children[0].children[0],n=posts;
   q.children[2].children[0].onclick();await flush();assert.equal(posts,n+(proved?2:1));assert.equal(q.children[3].textContent,proved?'Sent.':'Enter your PIN');stop();
  }
  delete global.pwaProveMember;response=null;
 }
 { // Losing the connection while waiting ends the wait, and the message clears when it returns.
  expectedId='w'; rows=[row('w')];const h=new El('div'),stop=pwaMountHouseAsk(h,{id:'w'});await flush();const q=h.children[0].children[0];
  q.children[2].children[0].onclick();await flush();const good=global.fetch;global.fetch=async()=>{throw Error();};
  await tick();assert.equal(h.children[0].querySelector('.ah-house-retry').textContent,'Try again');assert(q.children[3].textContent.startsWith('Could not reach the house. Try again. Sent.'));
  const real=Date.now;Date.now=()=>real()+90001;await tick();assert.equal(pendingTimers.size?[...pendingTimers.values()][0].ms:10000,10000);
  Date.now=real;global.fetch=good;visibility();await flush();assert(!q.children[3].textContent.includes('Could not reach'));stop();
 }


 { // A slow action keeps polling quickly after its initial wait.
  expectedId='slow';rows=[row('slow')];const h=new El('div'),stop=pwaMountHouseAsk(h,{});await flush();
  await h.children[0].children[0].children[2].children[0].onclick();
  const real=Date.now;Date.now=()=>real()+90001;await tick();Date.now=real;
  assert.equal([...pendingTimers.values()][0].ms,10000);
  rows=[row('slow',{state:'answered',result:'Finally done'})];await tick();
  assert.equal(h.children[0].children[0].children[3].textContent,'Finally done');assert.equal([...pendingTimers.values()][0].ms,30000);stop();
 }
 { // A poll started before acceptance must not restore the old answer buttons.
  expectedId='race';rows=[row('race')];const h=new El('div'),stop=pwaMountHouseAsk(h,{});await flush();
  const good=fetch;let release;
  global.fetch=(url,opts)=>opts?good(url,opts):new Promise(resolve=>{release=()=>resolve({ok:true,status:200,json:async()=>({asks:[row('race')]})});});
  visibility();await flush();await h.children[0].children[0].children[2].children[0].onclick();
  release();await flush();assert.equal(pwaHouseAskShowing,1);assert(h.children[0].children[0].children[2].children.every(b=>b.disabled));
  global.fetch=good;stop();
 }
 { // A transient first read failure offers a retry that sends another read.
  readStatus=500;rows=[];const h=new El('div'),stop=pwaMountHouseAsk(h,{});await flush();const n=reads;
  readStatus=200;assert.equal([...pendingTimers.values()][0].ms,30000);await h.children[0].querySelector('.ah-house-retry').onclick();await flush();assert.equal(reads,n+1);stop();
 }
 { // A forbidden read is remembered until this card closes.
  rows=[row('denied')];const h=new El('div'),stop=pwaMountHouseAsk(h,{});await flush();expectedId='denied';await h.children[0].children[0].children[2].children[0].onclick();assert.equal(pwaHouseAskShowing,1);readStatus=403;await tick();assert.equal(pwaHouseAskShowing,0);assert.equal(h.children[0].children.length,1);assert.equal(h.children[0].children[0].textContent,'You do not have access to house questions.');const n=reads;visibility();await flush();assert.equal(reads,n);assert.equal(pendingTimers.size,0);stop();
  const h2=new El('div'),stop2=pwaMountHouseAsk(h2,{});await flush();assert.equal(h2.children[0].children[0].textContent,'You do not have access to house questions.');assert.equal(pendingTimers.size,0);stop2();readStatus=200;
 }
 { // A good read expires a vanished row; a failed read preserves the question.
  rows=[row('gone')];const h=new El('div'),stop=pwaMountHouseAsk(h,{});await flush();const q=h.children[0].children[0];
  const good=fetch;global.fetch=async()=>{throw Error();};await tick();assert.equal(q.children[2].children.length,2);
  global.fetch=good;rows=[];visibility();await flush();assert.equal(q.children[3].textContent,'This question is no longer here.');assert.equal(q.children[2].children.length,0);stop();
 }
 { // An accepted answer can be asked again; release greeting and enable another answer.
  expectedId='again';rows=[row('again')];const h=new El('div'),stop=pwaMountHouseAsk(h,{});await flush();const q=h.children[0].children[0];
  await q.children[2].children[0].onclick();assert.equal(pwaHouseAskShowing,1);
  rows=[row('again')];visibility();await flush();assert.equal(pwaHouseAskShowing,0);assert.equal(q.children[2].children.length,2);assert(!q.children[2].children[0].disabled);assert.equal(q.children[3].textContent,'');stop();
 }
 for(const value of ['do','not_now','always','never']) {
  expectedId='encoded/id';expectedAnswer=value;rows=[row(expectedId,{buttons:[{answer:value,label:value,effect:'Effect'}]})];
  response={ok:false,status:403,json:async()=>({detail:'Proof',needs:'pin'})};
  global.pwaProveMember=async()=>{response=null;return true;};
  const h=new El('div'),stop=pwaMountHouseAsk(h,{id:expectedId});await flush();const n=posts;
  await h.children[0].children[0].children[2].children[0].onclick();assert.equal(posts,n+2);stop();
 }
 expectedAnswer='do';
 for(const change of ['during-proof','before-tap']) {
  selectedMemberId='quill';expectedId='owner';rows=[row('owner')];response={ok:false,status:403,json:async()=>({detail:'Proof',needs:'pin'})};
  global.pwaProveMember=async()=>{selectedMemberId='testerson';return true;};
  const h=new El('div'),stop=pwaMountHouseAsk(h,{});await flush();const n=posts;
  if(change==='before-tap') selectedMemberId='testerson';
  await h.children[0].children[0].children[2].children[0].onclick();assert.equal(posts,n+(change==='before-tap'?0:1));stop();
 }
 selectedMemberId='quill';delete global.pwaProveMember;response=null;
 { expectedId='conflict';rows=[row('conflict')];const h=new El('div'),stop=pwaMountHouseAsk(h,{});await flush();const q=h.children[0].children[0];const n=reads;
   response={ok:false,status:409,json:async()=>({detail:'No longer open'})};rows=[row('conflict',{state:'answered',answered_by:'Testerson'})];
   await q.children[2].children[0].onclick();assert(reads>n);assert.equal(q.children[2].children.length,0);stop();response=null;
 }
 const two=pwaGreetingCandidates({houseAsks:[row('a'),row('b')]},new Date()).find(a=>a.card==='house_ask');
 const three=pwaGreetingCandidates({houseAsks:[row('a'),row('b'),row('c')]},new Date()).find(a=>a.card==='house_ask');assert.notEqual(pwaCardKey(two.card,two.params),pwaCardKey(three.card,three.params));
 assert(pwaHouseAskState(row('x',{auto:true,state:'answered',result_status:'not confirmed',result:'Unknown'})).startsWith('I tried this by myself'));
 assert(pwaHouseAskState(row('x',{auto:true,state:'failed',result:'It did not shut.'})).startsWith('I tried this by myself'));
 for(const id of ['test-quill','missing']) {rows=[];const h=new El('div'),stop=pwaMountHouseAsk(h,{id});await flush();assert(h.children[0].children[0].textContent.includes(id==='missing'?'no longer here':'was a test'));stop();}
 for(const role of ['child','helper','guest']) {global.currentMemberRole=()=>role;assert.equal(pwaMountHouseAsk(new El('div'),{}),null);}
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(['node', '-'], input=script, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)

if __name__ == '__main__':
    unittest.main()
