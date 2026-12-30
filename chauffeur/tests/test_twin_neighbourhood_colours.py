"""Offline house picks: persistence, matching and HTTP integration."""
from test_twin_neighbourhood import (FetchTests, raw, PLAN, tn, storage, auth, main,
    run_node, ROOT, unittest, threading, patch, TestClient)
from services import twin_neighbourhood_colours as colours

class MatchingTests(unittest.TestCase):
    def test_five_polled_files_keep_the_stat_cache(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory, patch.object(tn, '_loaded', {}):
            paths = [Path(directory) / (name + '.json') for name in ('raw','state','style','woods','colours')]
            for path in paths:
                path.write_text('{}', encoding='utf-8')
                tn._load(path)
            # Refreshing raw must not evict the four files revision() polls.
            paths[0].write_text('{"new":true}', encoding='utf-8')
            tn._load(paths[0])
            with patch.object(Path, 'read_text', side_effect=AssertionError('unchanged JSON read again')):
                for path in paths[1:]:
                    self.assertEqual(tn._load(path), {})

    def record(self, identity='old', x=0, area=100, rid='r'):
        return dict(rid=rid,id=identity,at_m=[x,0],area_m2=area,colours={'wall':'#abcdef'},materials={})

    def test_distance_area_and_running_ids(self):
        r=self.record()
        for distance,area,expected in [(9.9/tn.FT,100,True),(10.1/tn.FT,100,False),(0,129,True),(0,131,False)]:
            self.assertEqual(bool(colours.match([r],{'new':(distance,0,area)})),expected)
        self.assertEqual(colours.match([self.record('estimate-0')],{'estimate-0':(100,0,100)}),{})
        self.assertEqual(colours.match([self.record('unknown-0')],{'unknown-0':(100,0,100)}),{})
        self.assertEqual(colours.match([r],{}),{})
        self.assertIs(colours.match([r],{'new':(0,0,100)})['new'],r)
        self.assertIn('new',colours.match([r],{'new':(0,0,100)}))

    def test_exact_first_then_global_pairs_and_ties(self):
        a,b=self.record('a',0,rid='a'),self.record('b',1,rid='b')
        self.assertIs(colours.match([a,b],{'a':(1,0,100),'b':(0,0,100)})['a'],a)
        self.assertEqual(list(colours.match([a],{'z':(1,0,100),'c':(-1,0,100)})),['c'])
        self.assertIs(colours.match([b,a],{'c':(.5,0,100)})['c'],a)

class ColourTests(unittest.TestCase):
    setUp = FetchTests.setUp
    wait = FetchTests.wait
    def test_parallel_home_corrupt_and_rematching(self):
        tn.refresh(); self.wait()
        first=tn._read(_private=True); ids=list(first['_places'])
        errors=[]
        def save(identity):
            try: colours.save({'house':identity,'colours':{'wall':'#abcdef'},'materials':{}})
            except Exception as e: errors.append(e)
        threads=[threading.Thread(target=save,args=(i,)) for i in ids]
        for t in threads: t.start()
        for t in threads: t.join(10)
        self.assertEqual(errors,[])
        home_key=tn._home_key('Fixture home')
        self.assertEqual(len(colours.read(first,home_key)['houses']),len(ids))
        with patch.object(colours,'match',wraps=colours.match) as matching:
            colours.read(first,home_key); colours.read(first,home_key)
            self.assertEqual(matching.call_count,0)
        text=colours._path().read_text()
        self.assertEqual(colours.read(first,'other')['houses'],{})
        self.assertEqual(colours._path().read_text(),text)
        with patch.object(tn,'_home_key',return_value='other'):
            colours.save({'house':ids[0],'colours':{},'materials':{}})
        self.assertEqual(colours._path().read_text(),text)
        gone={**first,'_places':{}}
        self.assertEqual(colours.read(gone,home_key)['houses'],{})
        self.assertEqual(len(colours.read(first,home_key)['houses']),len(ids))
        changed=raw()
        for b in changed['buildings']: b['id']='changed-'+b['id']
        for bearing,shift in [(12,[30,-40]),(270,[-50,10])]:
            compiled=tn.compile_neighbourhood(changed,PLAN,bearing,'map',shift)
            self.assertEqual(len(colours.read(compiled,home_key)['houses']),len(compiled['houses']))
        colours._path().write_text('{broken',encoding='utf-8')
        self.assertEqual(colours.read(first,home_key)['houses'],{})

    def test_js_lists(self):
        code,out=run_node("""
import {pathToFileURL} from 'node:url'; import {readFileSync} from 'node:fs';
const i=JSON.parse(readFileSync(process.argv[2]));
const c=await import(pathToFileURL(i.root+'/static/twin/neighbourhood/colours.js'));
if(JSON.stringify(c.PARTS)!==JSON.stringify(i.parts)) throw Error('parts');
for(const k of ['wall','roof']) if(JSON.stringify(c.MATERIAL_CHOICES[k])!==JSON.stringify(i.materials[k])) throw Error(k);
""",{'root':ROOT.as_posix(),'parts':colours.PARTS,'materials':colours.MATERIAL_CHOICES})
        self.assertEqual(code,0,out)

    def test_roundtrip_validation_and_cache(self):
        tn.refresh(); self.wait()
        first=tn.read(); cached=tn._cache; identity=first['houses'][0]['id']
        storage.add_member({'id':'colour-parent','name':'Parent','role':'parent'})
        headers={'X-Member-Token':storage.create_member_token('colour-parent',proof='password')}
        client=TestClient(main.app); url='/api/house/twin/neighbourhood/colours'
        body={'house':identity,'colours':{'wall':'#ABCDEF'},'materials':{'roof':'slate'}}
        before=tn.revision()
        response=client.put(url,headers=headers,json=body)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['house_colours']['houses'][identity]['colours'],{'wall':'#abcdef'})
        self.assertNotEqual(before,tn.revision()); self.assertIs(tn._cache,cached)
        self.assertEqual(first['stamp'],tn.read()['stamp']); self.assertNotIn('_places',tn.read())
        for invalid in [dict(body,extra=True),dict(body,colours={'bad':'#abcdef'}),dict(body,colours={'wall':'red'}),dict(body,materials={'roof':'bad'})]:
            self.assertEqual(client.put(url,headers=headers,json=invalid).status_code,422)
        self.assertEqual(client.put(url,headers=headers,json=dict(body,house='absent')).status_code,409)
        with patch.object(tn,'_read',return_value={'status':'none'}):
            self.assertEqual(client.put(url,headers=headers,json=body).status_code,409)
        with patch.object(auth,'enforcing',return_value=True):
            for tier in (auth.DEVICE,auth.MEMBER,auth.PUBLIC,auth.SERVICE):
                with patch.object(auth,'identify',return_value={'tier':tier}):
                    self.assertIn(client.put(url,json=body).status_code,(401,403))
        self.assertEqual(client.put(url,headers=headers,json=dict(body,colours={},materials={})).json()['house_colours']['houses'],{})

del FetchTests
if __name__=='__main__': unittest.main()
