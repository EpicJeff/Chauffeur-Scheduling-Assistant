"""Executable regressions for second Argyle fix round."""
import json
import re
import subprocess
import sys
from pathlib import Path
from jinja2 import Template
from test_argyle_look_client import CLIENT_HARNESS, _load_scripts, run_node
ROOT = Path(__file__).resolve().parents[1]

def test_same_key_and_switch():
    tail = r"""
(async()=>{
 const {hero,tab,tile}=h.makeSlots();
 ArgyleCharacter.setMember('a',{skipFetch:true});ArgyleOrb.attach(hero);
 ArgyleCharacter.onGreetingReady();await h.flushAll(30);
 h.setDeferPartsLoad(true);
 const payload={look:{tint:'#123456',hat:{id:'crown',color:'#aabbcc'}},key:'aaaaaaaaaaaaaaaa',chosen:true,pictures:true};
 ArgyleCharacter.applyLookState(payload);await h.flushMicrotasks();
 ArgyleCharacter.applyLookState(payload);
 h.setDeferPartsLoad(false);h.resolveAllPartLoads();await h.flushAll(30);
 if(!hero.classList.contains('argyle-char-live')) throw Error('same-key answer stranded live canvas');
 ArgyleCharacter.setMember('b',{skipFetch:true});
 for(const slot of [hero,tab,tile]) if(slot.querySelector('.argyle-char-canvas')) throw Error('old canvas remains in slot during member switch');
 console.log(JSON.stringify({ok:true}));
})();
"""
    run_node(CLIENT_HARNESS+'\nconst h=makeClientHarness();\n'+_load_scripts()+tail)

def test_rejected_apply_releases_hold():
    source=_load_scripts().replace(
        'async function applyLookToCharacter(look, { forEditor = false, renderNow = true } = {}) {',
        'async function applyLookToCharacter(look, { forEditor = false, renderNow = true } = {}) { if (globalThis.rejectApply) throw Error("injected apply failure");')
    # Expose the hold predicate only in this test copy of the real script.
    source=source.replace('        applyLookState,','        applyLookState,\n        testHolding: isHoldingForFetch,')
    tail=r"""
(async()=>{
 const {hero}=h.makeSlots();ArgyleCharacter.setMember('a',{skipFetch:true});ArgyleOrb.attach(hero);
 ArgyleCharacter.onGreetingReady();await h.flushAll(30);
 globalThis.rejectApply=true;
 ArgyleCharacter.applyLookState({look:{tint:'#123456'},key:'aaaaaaaaaaaaaaaa',chosen:true,pictures:true});
 await h.flushMicrotasks();
 if(ArgyleCharacter.testHolding())throw Error('apply rejection held forever');
 ArgyleCharacter.setMember('b',{skipFetch:true});
 ArgyleCharacter.setMember('a',{skipFetch:true});await h.flushMicrotasks();
 if(ArgyleCharacter.testHolding())throw Error('cached member apply rejection held forever');
 console.log(JSON.stringify({ok:true}));
})();
"""
    run_node(CLIENT_HARNESS+'\nconst h=makeClientHarness();\n'+source+tail)

def test_save():
    src=(ROOT/'static/argyle_editor.js').read_text(encoding='utf-8')
    fn=src[src.index('async function doSave()'):src.index('async function requestClose(')]
    script=r"""
 let draft={look:{}},saving=false,sessionGen=1,openedMemberId='parent',scope='household',catalogueCache={},serverData,baseline,undoStack=[];
 const jobs=[];const window={ArgyleCharacter:{applyLookState(){},queuePictureCapture(key,look){jobs.push({key,look});}}};
 const setError=(s)=>{if(s)throw Error(s)},syncHeaderAndActions=()=>{},getCurrentMemberId=()=> 'parent',cloneLook=x=>x,resolveApiBase=()=>'',buildBaselineForScope=()=>({}),cloneSnapshot=x=>x;
 const fetch=async()=>({ok:true,json:async()=>({chosen:true,pictures:true,key:'own',look:{},household:{chosen:true,pictures:false,key:'house',picture_key:'household:house',look:{}}})});
 const forceClose=({captureJobs})=>jobs.push(...captureJobs);
 """+fn+r"""
 (async()=>{await doSave();if(jobs.length!==1||jobs[0].key!=='household:house')throw Error('household save queued duplicate or wrong scope: '+JSON.stringify(jobs));})();
 """
    out=subprocess.run(['node','-e',script],capture_output=True,text=True)
    assert out.returncode==0,out.stderr
    # An inheriting parent draws just the household set; a child still draws personal pictures.
    for parent, expected in ((True, 1), (False, 2)):
        variant=script.replace("chosen:true,pictures:true,key:'own'", "own:null,can_set_household:"+str(parent).lower()+",chosen:true,pictures:false,key:'own'")
        variant=variant.replace("jobs.length!==1||jobs[0].key!=='household:house'", "jobs.length!=="+str(expected))
        out=subprocess.run(['node','-e',variant],capture_output=True,text=True)
        assert out.returncode==0,out.stderr

def test_tabs():
    src=(ROOT/'templates/config.html').read_text(encoding='utf-8')
    nav=src[src.index('<nav class="flex-none'):src.index('</nav>',src.index('<nav class="flex-none'))]
    for people in (False,True):
        rendered=Template(nav).render(people_page=people)
        clicks=re.findall(r'@click="([^"]+)"',rendered)
        assert clicks[1]=="activeTab = 'family'",clicks
        for i,tab in ((0,'general'),(2,'boards')):
            assert clicks[i]==(f"window.location.href = 'config#{tab}'" if people else f"activeTab = '{tab}'"),clicks

def test_partial_recorder_import():
    import ast
    import types
    from unittest.mock import patch
    tree=ast.parse((ROOT/'services/storage.py').read_text(encoding='utf-8'))
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_argyle_check_recorder')
    ns={}
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'storage.py','exec'),ns)
    with patch.dict(sys.modules,{'services.argyle_check':types.ModuleType('services.argyle_check')}):
        assert ns['_argyle_check_recorder']() is None
    import contextvars
    loaded=types.ModuleType('services.argyle_check')
    loaded.active=contextvars.ContextVar('test_active',default='recorder')
    with patch.dict(sys.modules,{'services.argyle_check':loaded}):
        assert ns['_argyle_check_recorder']()=='recorder'

if __name__=='__main__':
    for test in (test_same_key_and_switch,test_rejected_apply_releases_hold,test_save,test_tabs,test_partial_recorder_import):
        try: test(); print('PASS',test.__name__)
        except Exception as e: print('FAIL',test.__name__,str(e)); sys.exitcode=1
    sys.exit(getattr(sys,'exitcode',0))
