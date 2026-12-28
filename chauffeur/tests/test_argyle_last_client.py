"""Reviewer probes, not part of the change. Run from chauffeur/."""
import json
import os
import sys

ROOT = str(__import__('pathlib').Path(__file__).resolve().parents[1])
sys.path.insert(0, os.path.join(ROOT, 'tests'))
sys.path.insert(0, ROOT)
from test_argyle_look_client import CLIENT_HARNESS, _load_scripts, run_node  # noqa: E402


def go(name, tail, opts='{}'):
    try:
        got = run_node(CLIENT_HARNESS + '\nconst h = makeClientHarness(' + opts + ');\n' + _load_scripts() + tail)
    except BaseException:
        raise
    
    if name == 'broken-household-picture-loop': assert len(got['posts']) <= 1, got
    if name == 'second-loss-in-background': assert got['told'][-1] is False, got
    if name == 'abort-while-booting-home-closed': assert not got['ready'], got
    if name == 'capture-boot-cancelled-preview': assert got['posts'] == 1 and got['contexts'] <= 2, got
    print(name, json.dumps(got), flush=True)


LOOK = "const look={tint:'#2fa79a',iris:'#8454f0',finish:'clear',eyes:'round',hat:{id:'crown',color:'#d9ab42'},glasses:null,scarf:null};const K='aaaa1111aaaa1111';"

# 2. A household picture that keeps failing to load on a parent's phone: does it upload for ever?
go('broken-household-picture-loop', r"""
(async()=>{
 const {hero,tab}=h.makeSlots();""" + LOOK + r"""
 const data={own:null,look,key:K,picture_key:'h-'+K,pictures:true,chosen:true,can_set_household:PARENT,
   household:{look,key:K,picture_key:'h-'+K,pictures:true,chosen:true}};
 h.setLookMeHandler(()=>({status:200,body:data}));
 ArgyleOrb.attach(hero);ArgyleOrb.attach(tab);
 await ArgyleCharacter.setMember('p');ArgyleCharacter.onGreetingReady();await h.flushAll(40);
 const rounds=[];
 for(let i=0;i<6;i++){
   const img=tab.querySelector('.argyle-char-still-img');
   const src=img.getAttribute('src')||img.src||'';
   if(src.includes('/h-'+K+'/')){ if(img.onerror) img.onerror({type:'error',target:img}); else img.dispatchEvent({type:'error',target:img}); }
   await h.flushAll(120);
   rounds.push([src.slice(-60),h.stats.picturePosts.length]);
 }
 console.log(JSON.stringify({rounds,posts:h.stats.picturePosts.map(p=>p.scope)}));
})();""".replace('PARENT', 'true'))

# 3. Editor closed while its preview is still booting, home open behind it.
go('abort-while-booting', r"""
(async()=>{
 const {hero,tab}=h.makeSlots();
 ArgyleOrb.attach(hero);
 await ArgyleCharacter.setMember('p');
 ArgyleCharacter.onGreetingReady();
 const ac=new AbortController();
 const p=ArgyleCharacter.acquireForEditor(tab,{initialLook:{tint:'#123456'},signal:ac.signal});
 await h.flushMicrotasks().then(()=>{});
 ac.abort();
 const a=await p;a.release();
 await h.flushAll(100);
 const s=ArgyleCharacter._stats();
 console.log(JSON.stringify({live:hero.classList.contains('argyle-char-live'),ready:s.ready,borrowed:s.editorBorrowed,contexts:h.stats.webgl2Contexts,stats:s}));
})();""")

go('abort-while-booting-home-closed', r"""
(async()=>{
 const {hero,tab}=h.makeSlots();
 ArgyleOrb.attach(hero);
 await ArgyleCharacter.setMember('p');
 ArgyleCharacter.onHomeClosed();
 const ac=new AbortController();
 const p=ArgyleCharacter.acquireForEditor(tab,{initialLook:{tint:'#123456'},signal:ac.signal});
 await h.flushMicrotasks();
 ac.abort();
 const a=await p;a.release();
 await h.flushAll(100);
 const s=ArgyleCharacter._stats();
 console.log(JSON.stringify({ready:s.ready,contexts:h.stats.webgl2Contexts,disposes:h.stats.webgl2Disposes}));
})();""")

# 4. WebGL lost twice within five minutes with the editor open.
go('second-loss-in-background', r"""
(async()=>{
 const {hero,tab}=h.makeSlots();
 ArgyleOrb.attach(hero);
 await ArgyleCharacter.setMember('p');ArgyleCharacter.onGreetingReady();await h.flushAll(30);
 const told=[];
 const c=await ArgyleCharacter.acquireForEditor(tab,{initialLook:{tint:'#123456'},onAvailabilityChange:v=>told.push(v)});
 await h.flushAll(5);
 for(let i=0;i<2;i++){
  h.setDocumentHidden(true);h.triggerContextLoss();await h.flushAll(3);h.setDocumentHidden(false);await h.flushAll(60);
 }
 console.log(JSON.stringify({told,available:c.webglAvailable,canvases:tab.querySelectorAll('canvas').length,fallback:ArgyleCharacter._stats().fallbackReason}));
})();""")

# 5. Home closed: a quiet picture capture is booting while the editor opens and closes.
#    The capture keeps its renderer: one upload, and no context beyond the one home opens.
go('capture-boot-cancelled-preview', r"""
(async()=>{
 const {hero,tab}=h.makeSlots();
 const look={tint:'#2fa79a',iris:'#8454f0',finish:'clear',eyes:'round',hat:null,glasses:null,scarf:null};
 const K='aaaa1111aaaa1111';
 const hh={look:{...look,tint:'#8866c6'},key:'0000000000000000',picture_key:'h-0000000000000000',pictures:false,chosen:false};
 h.setLookMeHandler(()=>({status:200,body:{own:look,look,key:K,picture_key:K,pictures:false,chosen:true,can_set_household:false,household:hh}}));
 ArgyleOrb.attach(hero);
 ArgyleCharacter.onHomeClosed();
 await ArgyleCharacter.setMember('p');
 await h.flushMicrotasks();
 h.runOneIdle();
 const ac=new AbortController();
 const p=ArgyleCharacter.acquireForEditor(tab,{initialLook:look,signal:ac.signal});
 ac.abort();(await p).release();
 await h.flushAll(400);
 const posts=h.stats.picturePosts.length;
 ArgyleCharacter.onHomeOpened();ArgyleCharacter.onGreetingReady();
 await h.flushAll(400);
 console.log(JSON.stringify({posts,contexts:h.stats.webgl2Contexts,disposes:h.stats.webgl2Disposes}));
})();""")
