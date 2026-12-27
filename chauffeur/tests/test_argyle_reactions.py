"""Focused real-home DOM regressions, sharing the phone's existing harness."""
import test_pwa_home as home
import json
import pathlib
import subprocess
import re
import ast


def test_quiet_input_labels_have_real_producers():
    root = pathlib.Path(home.ROOT)
    source = (root / 'static/pwa_home.js').read_text(encoding='utf-8')
    pattern = re.search(r'/\^\((No usable speech[^)]+)\)/', source).group(1)
    voice = (root / 'static/app_voice.js').read_text(encoding='utf-8')
    labels = re.findall(r"['\"]([^'\"\n]+)['\"]", voice)
    server = ast.parse((root / 'services/app_voice.py').read_text(encoding='utf-8'))
    labels += [node.value for node in ast.walk(server) if isinstance(node, ast.Constant) and isinstance(node.value, str)]
    for prefix in pattern.split('|'):
        assert any(label.startswith(prefix) for label in labels), 'Quiet-input label has no producer: ' + prefix

CASE = r"""
  async quiet_voice_stops() {
    for (const hidden of [false,true]) {
      const {w,ctx}=fresh();let state;
      w.ArgyleOrb.setState=(el,s)=>{state=s;};
      w.PwaHome.open();await flush();w.document.querySelector('.ah-mic-btn').click();await flush();
      ctx.host.status('Listening…','listening');
      if(hidden) Object.defineProperty(w.document,'hidden',{value:true,configurable:true});
      ctx.host.status('','idle');await flush();
      if(state!=='idle') throw Error('quiet stop must rest, hidden='+hidden+': '+state);
      w.PwaHome.close('test');
    }
    return {errors:[]};
  },
  async unreadable_reply_rests() {
    const {w,ctx}=fresh();let state;
    w.ArgyleOrb.setState=(el,s)=>{state=s;};
    w.PwaHome.open();await flush();await w.PwaHome.ask('Please do the test action');
    const original=w.fetch;
    w.fetch=async(url,opts)=>String(url).includes('/messages?')?{ok:false}:original(url,opts);
    await w.PwaHome.onStream('dm_argyle');await flush();
    if(state!=='couldnt') throw Error('unreadable reply should react: '+state);
    w._clock.advance(2700);
    if(state!=='idle') throw Error('unreadable reply must rest: '+state);
    return {errors:ctx.errors};
  },
  async late_reply_after_timeout() {
    const {w,ctx}=fresh();let state;
    w.ArgyleOrb.setState=(el,s)=>{state=s;};
    w.PwaHome.open();await flush();await w.PwaHome.ask('Please do the test action');
    w._clock.advance(45000);
    if(state!=='idle') throw Error('45s note must rest: '+state);
    if(!w.document.querySelector('.ah-bubble-body').textContent.includes('Messages')) throw Error('missing note');
    ctx.messages=[{id:'u1',sender_member_id:'parent'}, {id:'a1',sender_member_id:'argyle',body:'Done',argyle_outcome:'done'}];
    await w.PwaHome.onStream('dm_argyle');await flush();
    if(state!=='done') throw Error('late reply must still react: '+state);
    return {errors:ctx.errors};
  },
  async tap_followup_keeps_reaction() {
    const {w,ctx}=fresh();let state;
    w.ArgyleOrb.setState=(el,s)=>{state=s;};
    w.PwaHome.open();await flush();await w.PwaHome.ask('Please do the test action');
    ctx.messages=[{id:'u1',sender_member_id:'parent'}, {id:'a1',sender_member_id:'argyle',body:'Approve?',card:{kind:'action_proposal',proposal_id:'p1'}}];
    await w.PwaHome.onStream('dm_argyle');await flush();
    w.dispatchEvent(new w.CustomEvent('argyle-home-action',{detail:{context:w.PwaHome.reactionContext(),positive:true,status:'success'}}));
    if(state!=='done') throw Error('tap must react: '+state);
    ctx.messages.push({id:'a2',sender_member_id:'argyle',body:'Approved.'});
    await w.PwaHome.onStream('dm_argyle');await flush();
    if(state!=='done') throw Error('followup cancelled tap: '+state);
    w._clock.advance(1700);
    if(state!=='idle') throw Error('tap reaction did not expire');
    return {errors:ctx.errors};
  },
  async pushed_screen_covers_character() {
    const {w,ctx,vmc}=fresh();let covered=false;
    w.ArgyleCharacter={setCovered:v=>{covered=v;}};
    new vm.Script(navSrc).runInContext(vmc);
    w.PwaHome.open();await flush();
    w.PwaNav.push({id:'test',title:'Test',render:()=>{}});
    if(!covered) throw Error('pushed screen did not cover character');
    w.PwaNav.pop();
    if(covered) throw Error('pop did not uncover character');
    return {errors:ctx.errors};
  },
  async speech_input_failures() {
    const {w,ctx}=fresh();let state;
    w.ArgyleOrb.setState=(el,s)=>{state=s;};
    const assert=(x,msg)=>{if(!x) throw Error(msg+': '+state);};
    w.PwaHome.open();await flush();w.document.querySelector('.ah-mic-btn').click();await flush();
    ctx.host.status('No usable speech was recognized. Try again.', 'error');
    assert(state!=='couldnt','mic refusal does not react');
    w.document.querySelector('.ah-mic-btn').click();await flush();
    ctx.host.status('Recognizing speech', 'thinking');
    ctx.host.status('No usable speech was recognized. Try again.', 'error');
    assert(state!=='couldnt','silence does not react');
    return {errors:ctx.errors};
  },
  async offer_reactions() {
    const {w,ctx}=fresh();let state;
    w.ArgyleOrb.setState=(el,s)=>{state=s;};
    const assert=(x,msg)=>{if(!x) throw Error(msg+': '+state);};
    w.PwaHome.open();await flush();await w.PwaHome.ask('Please show a possible action');
    const offer={label:'Do it', action_type:'ask_deal', summary:'Do the action',payload:{event_id:'ev1'}};
    const card={kind:'app_card',card:'drive',params:{event_id:'ev1'},offer};
    ctx.messages=[{id:'u1',sender_member_id:'parent'}, {id:'a1',sender_member_id:'argyle',body:'Here',card}];
    await w.PwaHome.onStream('dm_argyle');await flush();
    assert(state==='idle','an offer is not asking');
    const original=w.fetch;
    w.fetch=async(url,opts)=>{if(String(url).endsWith('api/me/card_offer')) throw TypeError('offline');return original(url,opts);};
    w.document.querySelector('.ah-beat-offer .ah-offer-btn').click();await flush();
    assert(state==='couldnt','offer network error');
    assert(!w.document.querySelector('.ah-beat-offer .ah-offer-btn').disabled,'offer remains retryable');
    return {errors:ctx.errors};
  },
  async tap_reactions() {
    const env=fresh(), {w,ctx,vmc}=env;let state;
    w.ArgyleOrb.setState=(el,s)=>{state=s;};
    const assert=(x,msg)=>{if(!x) throw Error(msg+': '+state);};
    const template=fs.readFileSync(homePath.replace('static'+require('path').sep+'pwa_home.js','templates'+require('path').sep+'app.html'),'utf8');
    for(const name of ['actOnProposal','answerAsk']) {
      const match=template.match(new RegExp('async function '+name+'\\([^]*?\\n        \\}'));
      new vm.Script(match[0]).runInContext(vmc);
    }
    w.PwaHome.open();await flush();await w.PwaHome.ask('Please do the test action');
    ctx.messages=[{id:'u1',sender_member_id:'parent'}, {id:'a1',sender_member_id:'argyle',body:'Approve?',
      card:{kind:'action_proposal',proposal_id:'p1',actions:[{act:'approve',label:'Approve'}]}}];
    await w.PwaHome.onStream('dm_argyle');await flush();assert(state==='asking','proposal waits');
    w.refreshThread=async()=>{};
    w.fetch=async()=>({ok:true,json:async()=>({status:'success'})});
    const result=await w.actOnProposal('p1','approve');assert(result.status==='success','return retained');assert(state==='done','approved');
    w.PwaHome.showCard('lists',{});
    await w.answerAsk('ask1','no');assert(state==='idle','no gives no reaction');
    w.fetch=async()=>({ok:false,json:async()=>({detail:'failed'})});
    await w.answerAsk('ask2','yes');assert(state==='couldnt','yes error');
    w.PwaHome.showCard('lists',{});
    w.fetch=async()=>({ok:true,json:async()=>({status:'pending'})});
    await w.actOnProposal('p2','approve');assert(state==='idle','pending gives no reaction');
    return {errors:ctx.errors};
  },
  async speech_reactions() {
    const {w,ctx}=fresh();let state,level;
    w.ArgyleOrb.setState=(el,s,l)=>{state=s;level=l;};
    const assert=(x,msg)=>{if(!x) throw Error(msg+': '+state);};
    w.PwaHome.open();await flush();
    w.document.querySelector('.ah-mic-btn').click();await flush();
    ctx.host.transcript('Please make the list');
    ctx.host.status('', 'thinking');
    ctx.messages=[{id:'u1',sender_member_id:'parent',body:'Please make the list'},
      {id:'a1',sender_member_id:'argyle',body:'Done',argyle_outcome:'done'}];
    ctx.host.reply('Done');ctx.host.status('', 'speaking');await flush();
    assert(state==='speaking','speech wins');ctx.host.level(.7);assert(level===.7,'speaking level');
    ctx.host.status('', 'idle');await flush();assert(state==='done','held reaction');
    ctx.host.status('', 'starting');assert(state==='listening','listening cancels');
    w._clock.advance(1700);assert(state==='listening','old timer cannot win');
    w.PwaHome.close('test');return {errors:ctx.errors};
  },
  async cut_off_reaction() {
    const {w,ctx}=fresh();let state;
    w.ArgyleOrb.setState=(el,s)=>{state=s;};
    const assert=(x,msg)=>{if(!x) throw Error(msg+': '+state);};
    const turn=async(id,wait)=>{
      w.document.querySelector('.ah-mic-btn').click();await flush();
      ctx.host.transcript('Please make the list');ctx.host.status('', 'thinking');
      ctx.messages=[...ctx.messages,{id:'u'+id,sender_member_id:'parent',body:'Please make the list'},
        {id:'a'+id,sender_member_id:'argyle',body:'Done',argyle_outcome:'done'}];
      ctx.host.reply('Done');await flush();assert(state==='done','plays while speech is prepared');
      w._clock.advance(wait);
      ctx.host.status('', 'speaking');assert(state==='speaking','speech wins');
      ctx.host.status('', 'idle');await flush();
    };
    ctx.messages=[];w.PwaHome.open();await flush();
    await turn(1,50);assert(state==='done','cut off, so played after speech');
    await turn(2,1000);assert(state==='idle','already seen, not repeated');
    w.PwaHome.close('test');return {errors:ctx.errors};
  },
  async reactions() {
    const {w, ctx}=fresh(); const states=[];
    w.ArgyleOrb.setState=(el,state,level)=>{if(el.classList.contains('ah-orb-compact')) states.push({state,level});};
    const last=()=>states.at(-1)?.state;
    const assert=(x,msg)=>{if(!x) throw Error(msg+': '+JSON.stringify(states));};
    w.PwaHome.open();await flush();
    await w.PwaHome.ask('Please make the test list');
    assert(last()==='thinking','waiting');
    ctx.messages=[{id:'u1',sender_member_id:'parent',body:'Please make the test list'},
      {id:'a1',sender_member_id:'argyle',body:'Created.',argyle_outcome:'done'}];
    await w.PwaHome.onStream('dm_argyle');await flush();
    assert(last()==='done','reply reaction');
    w._clock.advance(1700);assert(last()==='idle','reaction expires');
    await w.PwaHome.onStream('dm_argyle');assert(last()==='idle','rerender must not replay');
    await w.PwaHome.ask('Please ask for confirmation');
    ctx.messages.push({id:'u2',sender_member_id:'parent'}, {id:'a2',sender_member_id:'argyle',body:'Which one?',argyle_pending_question:true});
    await w.PwaHome.onStream('dm_argyle');await flush();assert(last()==='asking','pending question');
    w.PwaHome.dismissCard();assert(last()==='idle','dismiss ends asking');
    ctx.postStatus=503;await w.PwaHome.ask('Please try this action');assert(last()==='couldnt','failed send');
    w.PwaHome.close('test');w._clock.advance(2700);
    w.PwaHome.open();await flush();assert(last()!=='couldnt','close clears timers');
    return {errors:ctx.errors};
  },
"""

if __name__ == '__main__':
    test_quiet_input_labels_have_real_producers()
    # Advance reaction/timeout clocks without spending seconds on each pose.
    home.HARNESS = home.HARNESS.replace('function fresh(opts = {})', 'function baseFresh(opts = {})')
    clock = r'''
function fresh(opts={}) {
  const env=baseFresh(opts),w=env.w, timers=new Map();let now=0,id=100000;
  const original=w.setTimeout.bind(w),clear=w.clearTimeout.bind(w);
  Object.defineProperty(w.performance,'now',{value:()=>now});
  w.setTimeout=(fn,ms,...args)=>{
    if(ms<900) return original(fn,ms,...args);
    const key=++id;timers.set(key,{at:now+ms,fn:()=>fn(...args)});return key;
  };
  w.clearTimeout=key=>{timers.delete(key);clear(key);};
  w._clock={advance(ms){now+=ms;for(const [key,t] of [...timers]) if(t.at<=now){timers.delete(key);t.fn();}}};
  return env;
}
'''
    home.HARNESS = home.HARNESS.replace('const RUN = {', clock + 'const RUN = {')
    home.HARNESS = home.HARNESS.replace('const RUN = {', 'const RUN = {' + CASE)
    home.CASES = ['quiet_voice_stops', 'unreadable_reply_rests', 'late_reply_after_timeout',
                  'tap_followup_keeps_reaction', 'pushed_screen_covers_character',
                  'reactions', 'cut_off_reaction', 'speech_reactions', 'tap_reactions', 'offer_reactions', 'speech_input_failures']
    scratch = pathlib.Path(home.SCRATCH)
    (scratch / 'harness.js').write_text(home.HARNESS, encoding='utf-8')
    (scratch / 'helpers.js').write_text(home.extract_app_messages_helpers(), encoding='utf-8')
    (scratch / 'cases.json').write_text(json.dumps(home.CASES), encoding='utf-8')
    proc = subprocess.run(['node', str(scratch / 'harness.js'), home.MODULE, home.CARDS_MOD,
                           home.BUILT_MOD, home.SHELL_MOD, home.NAV_MOD, home.HOUSE_MOD,
                           str(scratch / 'helpers.js'), str(scratch / 'cases.json')],
                          cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert proc.returncode == 0, proc.stderr
    home._RESULT['data'] = json.loads(proc.stdout.strip().splitlines()[-1])
    failures = {name: result['error'] for name, result in home._RESULT['data'].items() if 'error' in result}
    assert not failures, json.dumps(failures, indent=2)
    for name in home.CASES:
        result = home._case(name)
        assert result is not None, 'Node/jsdom is required'
    print('reactions: all passed')
