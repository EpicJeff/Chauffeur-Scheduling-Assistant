"""Authored street roofs survive opening in the real editor workspace."""
import os
import tempfile
import sys
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='street-dormers-')
import twin_street_edits as E
from services import twin_street_houses as street


def test_all_roofs():
    failures = {}
    assert len(street.builtins()) == 42
    for ident in sorted(street.builtins()):
        base = E.built(ident)['plan']
        opened = street.open_work(ident, 'original')['opened']
        for b in base['buildings']:
            actual = next(x for x in opened['buildings'] if x['id'] == b['id'])
            roofs = {s['id']: s for s in actual['roof']['sections']}
            for s in b['roof']['sections']:
                t = roofs.get(s['id'])
                if not t or any(s.get(k) != t.get(k) for k in ('kind', 'level')) or any(
                    abs(a-c) > .35 for a,c in zip(s['rect']+[s['plate']], t['rect']+[t['plate']])):
                    failures.setdefault(ident, []).append(s['id'])
    assert not failures, failures
    print('OK all 42 plans preserve every authored roof on opening')


def test_dormer_edits():
    from services import twin_store as store
    from twin_editor_dom import run_node
    from copy import deepcopy
    rows=[]
    for ident,wall in [('foursquare_a','upper-w1'),('prairie_a','upper-w0'),('bungalow_a','main-w0')]:
        ed=E.Editor(street,store,ident)
        try:
            roof=next(r for r in ed.model()['roofs'] if r['id']=='front-dormer')
            assert 'dormer_of' not in roof
            b=ed.plan()['buildings'][0]
            window=next(o for o in b['openings'] if o['kind']=='window' and next(w for w in b['walls'] if w['id']==o['wall'])['level']=='front-dormer')
            ops=[('wall '+str(by),dict(op='move_wall',wall=wall,by=by)) for by in [-2,2]]
            ops += [('repaint',next(E.repaint(b,ed.model()))),('delete window',dict(op='delete',id=window['id'])),('delete roof',dict(op='delete',id='front-dormer')),('move roof',dict(op='move_roof',id='front-dormer',by=[1,0]))]
            for name,op in ops:
                ed.reset(); before=deepcopy(ed.plan())
                try: ed.save(op)
                except ValueError as exc:
                    assert str(exc);print('REFUSED',ident,name,str(exc));continue
                rows.append(dict(label=ident+' '+name,base=E.built(ident),opened=ed.row['opened'],edited=ed.plan()))
                ed.reset(); assert ed.plan()==before, (ident,name,'undo')
        finally: ed.close()
    driver = r"""
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const x=JSON.parse(readFileSync(process.argv[2],'utf8'));
const {templateFromEdit}=await import(pathToFileURL(x.root+'/static/twin/neighbourhood/template_edit.js'));
const outputs=[];
for(const r of x.rows){
 let t;try{t=templateFromEdit(r.base,r.opened,r.edited).template;}
 catch(e){console.log('REFUSED '+r.label+': '+e.message);continue;}
 const a=r.edited.buildings[0].roof.sections.find(s=>s.id==='front-dormer');
 const b=t.plan.buildings[0].roof.sections.find(s=>s.id==='front-dormer');
 assert.equal(!!a,!!b,r.label);
 if(a){for(const k of ['kind','level','plate'])assert.deepEqual(b[k],a[k],r.label+' '+k);}
if(!r.label.includes('again')&&(r.label.includes('repaint')||r.label.includes('delete window'))){
 const original=r.base.plan.buildings[0].roof.sections.find(s=>s.id==='front-dormer');
 const clean=s=>{s=structuredClone(s);delete s.dormer_of;return s;};
 assert.deepEqual(clean(b),clean(original),r.label+' exact roof');
 }
 outputs.push({label:r.label,template:t});console.log('OK '+r.label);
}
writeFileSync(x.output,JSON.stringify(outputs));
"""
    import json
    import base64
    with tempfile.TemporaryDirectory(prefix='dormer-roundtrips-') as scratch:
        output=Path(scratch)/'results.json'
        def convert(batch):
            code,text=run_node(driver,dict(root=Path(__file__).resolve().parents[1].as_posix(),rows=batch,output=str(output)))
            print(text);assert code==0
            return json.loads(output.read_text())
        results=convert(rows)
        for turn in range(2):
            again=[]
            for r in results:
                t=r['template'];ident=t['id'];row=street.open_work(ident)
                light=(street.ASSETS/'light'/(ident+'.bin')).read_bytes()
                street.save_copy(ident,dict(round=row['round'],generation=row['generation'],template=t,light=base64.b64encode(light).decode(),thumbnail=None))
                row=street.open_work(ident,'copy')
                token=street.workspace.set(ident)
                try:
                    from services import twin_edit
                    model=store.current_model()['buildings'][0]
                    assert not any(d['id']=='front-dormer' for d in model.get('dormers',[]))
                    for roof in model['roofs']:
                        if roof['id']=='front-dormer': assert 'dormer_of' not in roof
                    # Exercise the converter on an actual second edit. First
                    # undo a move in this reopened copy, then keep a new move.
                    before=deepcopy(store.current());start=store.current_id()
                    roof=next((x for x in model['roofs'] if x['id']=='front-dormer'),model['roofs'][0])
                    op=dict(op='move_roof',building=model['id'],id=roof['id'],by=[1,0])
                    twin_edit.save(op,'test',generation=store.generation())
                    assert store.current()!=before, (r['label'],'second edit')
                    store.revert(start,generation=store.generation())
                    assert store.current()==before, (r['label'],'second edit undo')
                    twin_edit.save(dict(op,by=[0,.5]),'test',generation=store.generation())
                    edited=deepcopy(store.current())
                    assert edited!=row['opened'], (r['label'],'conversion must run')
                finally: street.workspace.reset(token)
                again.append(dict(label=r['label']+' again',base=t,opened=row['opened'],edited=edited))
            results=convert(again)


def test_added_dormer_stays_hosted():
    import base64
    import json
    from services import twin_store as store
    from twin_editor_dom import run_node
    ed=E.Editor(street,store,'colonial_c')
    try:
        edited=ed.first(*E.CORE['add dormer'])
        assert edited, ed.refused
        added=ed.model()['dormers'][-1]
        ident=ed.row['id']
        driver=r"""
import {readFileSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const x=JSON.parse(readFileSync(process.argv[2],'utf8'));
const {templateFromEdit}=await import(pathToFileURL(x.root+'/static/twin/neighbourhood/template_edit.js'));
writeFileSync(x.output,JSON.stringify(templateFromEdit(x.base,x.opened,x.edited).template));
"""
        with tempfile.TemporaryDirectory(prefix='hosted-dormer-copy-') as scratch:
            output=Path(scratch)/'template.json'
            code,text=run_node(driver,dict(root=Path(__file__).resolve().parents[1].as_posix(),base=E.built(ident),
                                         opened=ed.row['opened'],edited=edited,output=str(output)))
            assert code==0,text
            template=json.loads(output.read_text(encoding='utf-8'))
        light=(street.ASSETS/'light'/(ident+'.bin')).read_bytes()
        street.save_copy(ident,dict(round=store.current_id(),generation=store.generation(),template=template,
                                   light=base64.b64encode(light).decode(),thumbnail=None))
        street.open_work(ident,'copy')
        model=store.current_model()['buildings'][0]
        reopened=next(d for d in model['dormers'] if d['id']==added['id'])
        assert reopened['roof']==added['roof']
        assert not any(r['id']==added['id'] for r in model['roofs'])
        section=next(s for s in store.current()['buildings'][0]['roof']['sections'] if s['id']==added['id'])
        assert section.get('dormer_of'), 'flattened hosted dormer keeps its parent bounds'
        print('OK add_dormer -> save_copy -> reopen stays hosted')
    finally: ed.close()



if __name__ == '__main__':
    test_all_roofs()
    test_dormer_edits()
    test_added_dormer_stays_hosted()
