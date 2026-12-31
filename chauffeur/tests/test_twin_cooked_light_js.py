"""The hold on Baked's light during a cook, through the real viewer lifecycle."""
from test_twin_baked_layout_js import PREFIX, ROOT, run
from twin_editor_dom import run_node
from test_twin_baked_loading_js import _setup

SETUP = _setup.replace(
    'createReflections:()=>({apply(){},step:()=>false,dispose(){}})',
    'createReflections:()=>({settled:true,apply(){},step:()=>false,dispose(){}})',
).replace(
    'hasState:()=>true,',
    'hasState:()=>true,cookSource(){return {identity:frame};},',
)

HOLD = r"""
const h=harness();
await h.viewer.rebuild({root:h.root,plan:{},round:23});await h.tick();
const source=h.viewer.cookSource();assert(source);assert(source.current());
const initial=h.viewer.shownSky;
const release=h.viewer.holdLight();
assert.throws(()=>h.viewer.holdLight(),/already held/);
// Same values in a new object caused the real-house failure. Changed values
// must be held as well, with the last one winning on release.
h.viewer.light({look:{}});await h.tick();assert(source.current());
h.viewer.light({look:{exposure:2},invented:'earlier'});
const latest={look:{exposure:3},invented:'latest'};
h.viewer.light(latest);await h.tick();assert(source.current());
assert.equal(h.viewer.shownSky,initial);
release();await h.tick();assert.equal(h.viewer.shownSky,latest);assert(!source.current());
const after=h.viewer.cookSource();assert(after);release();await h.tick();assert(after.current(),'release is idempotent');
const next=h.viewer.holdLight();h.viewer.light({look:{}});next();await h.tick();assert(!after.current());
h.viewer.dispose();assert.throws(()=>h.viewer.holdLight(),/unavailable/);release();next();
console.log('PASS equal and changed sky values held across actual viewer steps; latest replayed; nested hold rejected; release idempotent');
"""

LAMPS = r"""
const calls=[];
""" + SETUP.replace('createBakedGlow:()=>({setLamps(){},dispose(){}})',
                     'createBakedGlow:()=>({setLamps(items){calls.push(items);},dispose(){}})') + r"""
const h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
calls.length=0;
const release=h.viewer.holdLight();
h.viewer.lamps([],()=>false);h.viewer.evening([]);
h.viewer.lamps([],()=>true);h.viewer.evening([]);
await h.tick();assert.equal(calls.length,0,'lamp and evening calls do no work under the hold');
release();assert.equal(calls.length,1,'only the last lamp list is installed');
await h.tick();assert.equal(calls.length,1);h.viewer.dispose();
console.log('PASS lamps and evening deferred, latest list installed once');
"""

INVALIDATION = r"""
const h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
const source=h.viewer.cookSource(),release=h.viewer.holdLight();assert(source.current());
h.a.geometry.attributes.position.version++;h.viewer.modelsChanged();await h.tick();
assert(!source.current(),'hold must not mask a real geometry or presentation change');
h.viewer.dispose();assert.doesNotThrow(release);
const d=harness();await d.viewer.rebuild({root:d.root,plan:{}});await d.tick();
const done=d.viewer.holdLight();d.viewer.light({look:{}});d.viewer.dispose();assert.doesNotThrow(done);
console.log('PASS real geometry changes invalidate held cooks; dispose cancels queued calls');
"""

CONTEXT = 'const calls=[];' + SETUP.replace('createBakedGlow:()=>({setLamps(){},dispose(){}})',
    'createBakedGlow:()=>({setLamps(items){calls.push(items);},dispose(){}})').replace(
    'const viewer=createBakedViewer({renderer:{domElement:new EventTarget()}',
    'const canvas=new EventTarget();const viewer=createBakedViewer({renderer:{domElement:canvas}',
).replace('return {viewer,a,b,root,frames,notices,visibility,tick,',
          'return {viewer,canvas,a,b,root,frames,notices,visibility,tick,') + r"""
const h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
const source=h.viewer.cookSource(),release=h.viewer.holdLight();
const newest={look:{exposure:9}},list=[];h.viewer.light(newest);h.viewer.lamps(list,()=>true);
h.canvas.dispatchEvent(new Event('webglcontextlost',{cancelable:true}));
assert(!source.current());assert.doesNotThrow(release);assert.equal(h.viewer.cookSource(),null);
assert.throws(()=>h.viewer.holdLight(),/unavailable/);
h.canvas.dispatchEvent(new Event('webglcontextrestored'));
for(let i=0;i<20&&!h.viewer.shownSky;i++)await h.tick();
assert.equal(h.viewer.shownSky,newest,'the held sky is what comes back');h.viewer.dispose();
console.log('PASS context loss ends the hold and keeps the newest light; stale release harmless');
"""

if __name__ == '__main__':
    run(SETUP + HOLD)
    run(LAMPS)
    run(SETUP + INVALIDATION)
    run(CONTEXT)

    # Mutation check in the Node module loader, never in the worktree: removing
    # the hold must make the real lifecycle assertion fail.
    mutation = r"""
registerHooks({load(url, ctx, next) {
    const result=next(url,ctx);
    if (url.endsWith('/baked/viewer.js')) return {...result, source:String(result.source).replace(
        "if (!lightHold) return false;", "return false;")};
    return result;
}});
"""
    code, output = run_node(PREFIX + mutation + SETUP + HOLD,
                            {'root': ROOT.as_posix()}, timeout=90)
    assert code != 0 and 'AssertionError' in output, output
    print('PASS negative control: bypassing the hold fails the sky lifecycle assertion')
