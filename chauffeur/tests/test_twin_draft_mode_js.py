"""Draft routing uses the real editor marker and viewer query."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
DRIVER = r"""
const {draftMode,withDraft}=await import(file('static/twin/draft_mode.js'));
for(const search of ['', '?other=1']){
 location.search=search;assert.equal(draftMode(),false);assert.equal(withDraft('api/x'),'api/x');assert.equal(withDraft('api/x?q=2'),'api/x?q=2');
}
location.search='?draft=1';assert.equal(draftMode(),true);
assert.equal(withDraft('api/x'),'api/x?draft=1');assert.equal(withDraft('api/x?q=2'),'api/x?q=2&draft=1');
assert.equal(withDraft('api/x?draft=1'),'api/x?draft=1');
location.search='';const marker=document.createElement('main');marker.setAttribute('data-twin-editor','');document.body.append(marker);
assert.equal(draftMode(),true);assert.equal(withDraft('api/x'),'api/x?draft=1');
console.log('PASS draft routing');process.exit(0);
"""
if __name__ == '__main__':
 code, output=run_node(PRELUDE+DRIVER, {'root':Path(__file__).resolve().parents[1].as_posix()})
 print(output);raise SystemExit(code)
