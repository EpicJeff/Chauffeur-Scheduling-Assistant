"""Offline raw tiles, placed neighbourhood, persistence and real HTTP entry points."""
import base64
import copy
import hashlib
import hmac
from contextlib import ExitStack
from datetime import datetime, timezone
import io
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='neighbourhood_')
os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PIL import Image
from fastapi.testclient import TestClient
from services import house_map as hm, storage, twin_neighbourhood as tn, twin_site, twin_store, auth
import main
from twin_editor_dom import run_node
FETCH_RAW = hm.fetch_raw


def building(x, y, w=10, d=12, **kw):
    return dict(id=f'{x}:{y}', type='house', outline=[[x-w/2,y-d/2],[x+w/2,y-d/2],
                [x+w/2,y+d/2],[x-w/2,y+d/2]], **kw)


PLAN = {'buildings': [{'kind':'main_house', 'position':[10,20], 'rotation':90,
         'levels':[{'outline':[[0,0],[20,0],[20,10],[0,10]]}]}],
        'site':{'lot':[[-20,-20],[50,-20],[50,70],[-20,70]]}}


def raw():
    return {'roads':[{'id':'road','class':'street','points':[[-400,30],[400,30]]}],
            'buildings':[building(2,0), building(60,0,height=7), building(-60,0,w=15,d=15)],
            'addresses':[], 'terrain':[{'kind':'wood','rings':[[[80,80],[150,80],[150,150],[80,150]]]}],
            'missing':[], 'dem':tn.pack_grid([-360,-360],4,181,181,
                [100 + (x-90)/18 for y in range(181) for x in range(181)]),
            'stamp':'fixture','fetched_at':'2026-12-11T15:00:00Z'}


class CompileTests(unittest.TestCase):
    def profile(self, **kw):
        from services.twin_neighbourhood_style import plan_profile, _stamp
        p=plan_profile({}); p.update(kw)
        return _stamp(p)

    def assert_contract(self,houses):
        code,out=run_node("""
import {readFileSync} from 'node:fs'; import {pathToFileURL} from 'node:url';
const i=JSON.parse(readFileSync(process.argv[2]));
const c=await import(pathToFileURL(i.root+'/static/twin/neighbourhood/contract.js'));
for(const h of i.houses) {const bad=c.houseProblems(h);if(bad.length) throw Error(h.id+': '+bad);}
""",{'root':ROOT.as_posix(),'houses':houses})
        self.assertEqual(code,0,out)

    def record(self,points,profile=None,height=None,roads=None):
        from shapely.geometry import Polygon,LineString
        from services import twin_neighbourhood_houses as hr
        return hr.record('fixture-house',Polygon(points),height,False,profile or self.profile(),
                         [(LineString(line),26) for line in (roads or [[[-200,-60],[200,-60]]])],{'roof_s':0})

    def test_v2_rotated_frame_split_roof_and_fallbacks(self):
        from services import twin_neighbourhood_houses as hr
        from shapely.geometry import Polygon
        points=[[0,0],[40,0],[40,24],[0,24]]
        a=math.radians(27)
        rotated=[[100+x*math.cos(a)-y*math.sin(a),50+x*math.sin(a)+y*math.cos(a)] for x,y in points]
        h=self.record(rotated)
        self.assertEqual(h['local']['origin'],h['outline'][0]); self.assertAlmostEqual(h['local']['angle_deg'],27,places=4)
        self.assertEqual(len(h['sections']),1)
        for p in h['outline']:
            dx,dy=p[0]-h['local']['origin'][0],p[1]-h['local']['origin'][1]
            for v in (dx*math.cos(a)+dy*math.sin(a),-dx*math.sin(a)+dy*math.cos(a)):
                self.assertAlmostEqual(v*2,round(v*2),places=4)
        l=self.record([[0,0],[50,0],[50,16],[20,16],[20,40],[0,40]],self.profile(roof={'gable':0,'hip':1,'cross':0}))
        self.assertGreaterEqual(len(l['sections']),2)
        self.assertTrue(all(v=='hip' for s in l['sections'] for v in s['ends'].values()))
        tall=self.record(points,height=35)
        self.assertEqual(tall['sections'][0]['kind'],'flat'); self.assertEqual(tall['sections'][0]['overhang'],0)
        fallback=[]
        for module,name in ((hr.twin_blocks,'blocks'),(hr.twin_roof_derive,'derive_roof')):
            hr._CACHE.clear()
            with patch.object(module,name,side_effect=RuntimeError('fixture')): fallback.append(self.record(points))
        triangle=self.record([[0,0],[40,0],[20,24]])
        self.assertEqual(len(triangle['sections']),1)
        self.assert_contract([h,l,tall,triangle,*fallback])

    def test_front_openings_storeys_garage_and_stoop(self):
        p=self.profile(storeys={'1':0,'1.5':0,'2':1},garage='front',stoop=0)
        h=self.record([[0,0],[24,0],[24,60],[0,60]],p,height=20)
        self.assertEqual(h['front'],0); self.assertEqual(h['storeys'],2)
        self.assertTrue(any(o['kind']=='door' and o['edge']==h['front'] for o in h['openings']))
        self.assertTrue(any(o['kind']=='garage' and o['edge']==h['front'] for o in h['openings']))
        self.assertIsNone(h['stoop'])
        for o in h['openings']:
            length=math.dist(h['outline'][o['edge']],h['outline'][(o['edge']+1)%len(h['outline'])])
            self.assertGreaterEqual(o['at_ft']-o['width_ft']/2,2-1e-4)
            self.assertLessEqual(o['at_ft']+o['width_ft']/2,length-2+1e-4)
            for q in h['openings']:
                if q is o or q['edge']!=o['edge'] or q['storey']!=o['storey']: continue
                self.assertGreaterEqual(abs(o['at_ft']-q['at_ft'])-(o['width_ft']+q['width_ft'])/2,1.5-1e-4)
        self.assertEqual({o['storey'] for o in h['openings'] if o['kind']=='window'},{0,1})
        for width in (19,27,40):
            other=self.record([[0,0],[width,0],[width,40],[0,40]],p)
            self.assertFalse(any(o['kind']=='garage' for o in other['openings']))
        side=self.record([[0,0],[40,0],[40,24],[0,24]],self.profile(garage='side'))
        self.assertTrue(any(o['kind']=='garage' and o['edge']!=side['front'] for o in side['openings']))
        half=self.record([[0,0],[40,0],[40,40],[0,40]],self.profile(storeys={'1':0,'1.5':1,'2':0},pitch=[4,10]))
        self.assertEqual(half['storeys'],1.5); self.assertEqual(half['height_ft'],half['plate_ft'])
        self.assertTrue(all(s['pitch']==10 for s in half['sections']))
        small=self.record([[0,0],[24,0],[24,24],[0,24]],p)
        self.assertEqual(small['storeys'],1)
        self.assert_contract([h,side,half,small])

    def test_two_storeys_fit_typical_small_footprints(self):
        p=self.profile(storeys={'1':0,'1.5':0,'2':1})
        for width,depth,expected in ((34,26,2),(20,25,1),(20,30,2)):
            h=self.record([[0,0],[width,0],[width,depth],[0,depth]],p)
            self.assertEqual(h['storeys'],expected)

    def test_planting_clearance_zero_and_determinism(self):
        from services import twin_neighbourhood_houses as hr
        from shapely.geometry import Polygon,Point,LineString
        from shapely.strtree import STRtree
        points=[[0,0],[48,0],[48,40],[0,40]]
        roads=[(LineString([[-200,-90],[200,-90]]),26)]
        blocker=Polygon([[10,-40],[18,-40],[18,-10],[10,-10]])
        occupied=STRtree([Polygon(points),blocker]); region=Point(0,0).buffer(1000)
        p=self.profile(shrubs=1,front_trees=2,stoop=1)
        h=hr.record('plants',Polygon(points),None,False,p,roads,{'roof_s':0})
        hr.planting(h,p,roads,occupied,region)
        again=hr.record('plants',Polygon(points),None,False,p,roads,{'roof_s':0})
        hr.planting(again,p,roads,occupied,region)
        self.assertEqual(json.dumps(h),json.dumps(again)); self.assertTrue(h['shrubs']); self.assertTrue(h['trees'])
        self.assertIsNotNone(h['stoop'])
        for x,y,height in h['trees']:
            point=Point(x,y); self.assertFalse(blocker.covers(point)); self.assertFalse(Polygon(points).covers(point))
            self.assertGreaterEqual(roads[0][0].distance(point),17); self.assertLessEqual(-y,45)
            self.assertTrue(18<=height<=40)
        zero=self.profile(shrubs=0,front_trees=0)
        h=hr.record('plants',Polygon(points),None,False,zero,roads,{'roof_s':0})
        hr.planting(h,zero,roads,occupied,region)
        self.assertEqual(h['shrubs'],[]); self.assertEqual(h['trees'],[])

    def test_estimated_front_uses_its_own_road_and_bad_records_are_dropped(self):
        from services import twin_neighbourhood_houses as hr
        from shapely.geometry import Polygon,LineString
        points=[[0,0],[40,0],[40,30],[0,30]]
        own=LineString([[-200,-60],[200,-60]])
        roads=[(own,26),(LineString([[-8,-100],[-8,100]]),26)]
        h=hr.record('estimated',Polygon(points),None,True,self.profile(),roads,{'roof_s':0},own)
        self.assertEqual(h['front'],0); self.assertTrue(h['estimated']); self.assert_contract([h])
        r=raw(); r['dem']=None
        with patch.object(hr,'problems',return_value=['finish']),self.assertLogs(tn.logger,level='INFO') as logs:
            out=tn.compile_neighbourhood(r,PLAN,180,'map',[0,0])
        self.assertFalse(out['houses']); self.assertTrue(any('2 dropped' in line for line in logs.output))

    def test_frame_north_matches_sun(self):
        # Shared facts and sky/look agree on +x at F=90 (the brief says -x).
        for bearing, expected in ((180,[0,328.084]),(90,[328.084,0])):
            p=tn.project_point([0,-100],bearing)
            for a,b in zip(p,expected): self.assertAlmostEqual(a,b,places=3)
        driver = """
import {readFileSync} from 'node:fs'; import {pathToFileURL} from 'node:url';
const i=JSON.parse(readFileSync(process.argv[2]));
const {modelDirection}=await import(pathToFileURL(i.root+'/static/twin/sky/look.js'));
for(const f of [90,180]) { const d=modelDirection(0,0,f); console.log(JSON.stringify([d[0],d[2]])); }
"""
        code,out=run_node(driver,{'root':ROOT.as_posix()})
        self.assertEqual(code,0,out)
        vectors=[json.loads(line) for line in out.splitlines() if line.startswith('[')]
        for f,v in zip((90,180),vectors):
            p=tn.project_point([0,-1],f)
            self.assertAlmostEqual(p[0]/tn.FT,v[0],places=6)
            self.assertAlmostEqual(-p[1]/tn.FT,v[1],places=6)

    def test_anchor_fallback_rotation_shift_and_stamp(self):
        r=raw(); out=tn.compile_neighbourhood(r,PLAN,180,'map',[0,0])
        self.assertEqual(out['frame']['anchor'],'footprint')
        project, anchor, target, lot=tn.placement(r,PLAN,180,[0,0])
        self.assertAlmostEqual(project([2,0])[0],5)
        self.assertAlmostEqual(project([2,0])[1],30)
        r['buildings']=r['buildings'][1:]
        project,*_=tn.placement(r,PLAN,180,[3,-4])
        self.assertEqual([round(x,6) for x in project([0,0])],[18,21])
        shifted=tn.compile_neighbourhood(raw(),PLAN,180,'map',[3,-4])
        self.assertNotEqual(out['stamp'],shifted['stamp'])
        r=raw(); r['buildings'].append(building(0,0,w=30,d=30))
        project,anchor,_,_=tn.placement(r,PLAN,180,[0,0])
        self.assertAlmostEqual(anchor.x,2)  # Smallest covering footprint wins.
        # Non-main buildings first must not steal the anchor target.
        plan={'buildings':[{'position':[200,200],'levels':[{'outline':[[0,0],[10,0],[0,10]]}]},*PLAN['buildings']], 'site':PLAN['site']}
        project,*_=tn.placement(r,plan,180,[0,0])
        self.assertEqual([round(v,6) for v in project([2,0])],[5,30])

    def test_clipping_cover_holes_and_address_estimates(self):
        from shapely.geometry import Point,Polygon
        r=raw(); r['dem']=None; r['buildings']=[building(0,0),building(40,0)]
        r['addresses']=[[80,0],[80.1,0],[40,0],[0,0]]
        r['terrain']=[{'kind':'grass','rings':[[[-400,-400],[400,-400],[400,400],[-400,400]]]}]
        plan={'site':{'lot':[[-20,-20],[20,-20],[20,20],[-20,20]]}}
        out=tn.compile_neighbourhood(r,plan,180,'map',[0,0])
        guessed=[h for h in out['houses'] if h['estimated']]
        self.assertEqual(len(guessed),1)
        self.assertAlmostEqual(Polygon(guessed[0]['outline']).centroid.x,80*tn.FT,delta=.01)
        lot=Polygon(plan['site']['lot'])
        for c in out['cover']:
            p=Polygon(c['rings'][0],c['rings'][1:]); self.assertAlmostEqual(p.intersection(lot).area,0)
            self.assertTrue(len(c['rings'])>1)
        for points in ([p for road in out['roads'] for p in road['points']],
                       [p for c in out['cover'] for ring in c['rings'] for p in ring]):
            self.assertTrue(all(math.hypot(*p)<=1100.01 for p in points))
        r['addresses']=[]; r['buildings']=[]
        self.assertFalse(tn.compile_neighbourhood(r,plan,180,'map',[0,0])['houses'])

    def test_png_slope_through_raw_grid_and_plan_grid(self):
        from unittest.mock import MagicMock
        # An actual 512px Terrain-RGB PNG: elevation rises 10m per 100m east.
        latitude,longitude=40,-75
        n=2**14; cx=(longitude+180)/360*n
        meters=40075016.686*math.cos(math.radians(latitude))/n
        def get(url,**kw):
            tx=int(url.split('/')[-2])
            pixels=[]
            for row in range(512):
                for col in range(512):
                    height=100+((tx+(col+.5)/512)-cx)*meters*.1
                    code=round((height+10000)*10)
                    pixels.append((code>>16,(code>>8)&255,code&255))
            image=Image.new('RGB',(512,512)); image.putdata(pixels)
            png=io.BytesIO(); image.save(png,format='PNG')
            response=MagicMock(); response.__enter__.return_value=response; response.content=png.getvalue()
            return response
        with patch.object(hm.requests,'get',side_effect=get),patch.object(hm.maps,'check_usage_limits_and_spikes',return_value=True):
            dem,partial=hm._fetch_dem(latitude,longitude,'fixture-secret')
        self.assertFalse(partial)
        at=tn._sampler(dem); self.assertAlmostEqual(at(50,0)-at(-50,0),10,delta=.15)
        r=raw(); r['dem']=dem; r['buildings']=[]
        plan={'site':{'lot':[[-1,-1],[1,-1],[1,1],[-1,1]]}}
        out=tn.compile_neighbourhood(r,plan,180,'map',[0,0]); grid=out['ground']
        vals=struct.unpack('<%dh'%(grid['cols']*grid['rows']),base64.b64decode(grid['heights_b64']))
        mid=grid['cols']//2; index=mid*grid['cols']+mid
        self.assertAlmostEqual(vals[index]/10,0,delta=.2)
        self.assertAlmostEqual((vals[index+10]-vals[index])/10,12,delta=.4)
        # Empty corners outside the data radius are not missing usable DEM.
        rotated=tn.compile_neighbourhood(r,plan,45,'dial',[0,0])
        self.assertNotIn('elevation',rotated['missing'])

    def test_lot_overlap_dedupe_roofs_and_heights(self):
        r=raw(); r['dem']=None
        r['buildings']=[building(0,0),building(60,0,height=7),building(100,0,w=15,d=15),
            building(-60,0,w=8,d=8),building(-100,0,height=15)]
        # Concave L, below .85 rectangle ratio.
        r['buildings'].append({'id':'L','type':'house','outline':[[50,70],[70,70],[70,75],[55,75],[55,90],[50,90]]})
        r['buildings'].append(dict(r['buildings'][1],id='duplicate'))
        out=tn.compile_neighbourhood(r,{'site':{'lot':[[-20,-20],[20,-20],[20,20],[-20,20]]}},180,'map',[0,0])
        houses={h['id'].rsplit(':',2)[0]:h for h in out['houses']}
        self.assertNotIn('0:0',houses); self.assertNotIn('duplicate',houses)
        self.assertEqual(houses['60:0']['storeys'],3)
        self.assertEqual(houses['60:0']['height_ft'],27)
        self.assertIn(houses['100:0']['storeys'],(1,1.5,2))
        self.assertNotEqual(houses['-60:0']['storeys'],2)
        self.assertEqual(houses['-100:0']['sections'][0]['kind'],'flat')
        self.assertGreaterEqual(len(houses['L']['sections']),2)
        self.assertEqual(len(houses['60:0']['sections']),1)
        self.assertAlmostEqual(houses['60:0']['local']['angle_deg']%180,90)
        # Centroid outside; 40% overlap must still remove the house.
        r['buildings']=[building(0,0),building(10,0)]
        overlap_plan={'site':{'lot':[[-2,-30],[54,-30],[54,30],[-2,30]]}}
        from shapely.geometry import Polygon
        project,_,_,lot=tn.placement(r,overlap_plan,180,[0,0])
        poly=Polygon([project(p) for p in r['buildings'][1]['outline']])
        self.assertFalse(lot.covers(poly.centroid))
        self.assertGreaterEqual(poly.intersection(lot).area/poly.area,.3)
        out=tn.compile_neighbourhood(r,overlap_plan,180,'map',[0,0])
        self.assertFalse(out['houses'])

    def test_dem_png_formula_datum_slope_missing_and_contract(self):
        image=Image.new('RGB',(2,2)); image.putdata([(1,134,160),(1,134,4),(1,134,160),(1,134,4)])
        png=io.BytesIO(); image.save(png,format='PNG')
        w,h,values=hm.decode_dem(png.getvalue())
        self.assertEqual((w,h),(2,2)); self.assertAlmostEqual(values[0],0)
        self.assertAlmostEqual(values[1],-15.6)
        r=raw()
        # A covering footprint centred 20m east: geocode and anchor datums
        # differ by 32.8ft on this slope, far beyond the assertion tolerance.
        r['buildings']=[building(20,0,w=50,d=12)]
        r['dem']=tn.pack_grid([-444,-444],4,223,223,[100+(x-111)*2 for y in range(223) for x in range(223)])
        out=tn.compile_neighbourhood(r,{'site':{'lot':[[-1,-1],[1,-1],[1,1],[-1,1]]}},180,'map',[0,0])
        grid=out['ground']; vals=struct.unpack('<%dh'%(grid['cols']*grid['rows']),base64.b64decode(grid['heights_b64']))
        def at(x,y): return vals[round((y-grid['origin'][1])/12)*grid['cols']+round((x-grid['origin'][0])/12)]/10
        self.assertAlmostEqual(at(0,0),0,delta=.1)
        self.assertAlmostEqual(at(120,0)-at(0,0),60,delta=.2)
        self.assertEqual(grid['step_ft'],12); self.assertEqual(out['radius_ft'],1100)
        high=tn.pack_grid([0,0],1,2,2,[4500,4500.1,4500.2,None])
        self.assertEqual(tn._sampler(high)(0,0),4500)
        self.assertIsNone(tn._sampler(high)(1,1))
        driver="""
import {readFileSync} from 'node:fs'; import {pathToFileURL} from 'node:url';
const i=JSON.parse(readFileSync(process.argv[2])); const c=await import(pathToFileURL(i.root+'/static/twin/neighbourhood/contract.js'));
const e=c.validateNeighbourhood(i.payload); if(e.length) throw Error(JSON.stringify(e));
"""
        code,output=run_node(driver,{'root':ROOT.as_posix(),'payload':out}); self.assertEqual(code,0,output)
        for piece,missing in (('dem','elevation'),('terrain','land_cover'),('buildings','footprints')):
            r=raw(); r[piece]=None if piece=='dem' else []; r['missing']=[]
            out=tn.compile_neighbourhood(r,PLAN,180,'default',[0,0])
            self.assertIn(missing,out['missing'])
            if piece=='dem': self.assertIsNone(out['ground'])

    def test_clamp_shift_reach_and_tones(self):
        r=raw()
        r['dem']=tn.pack_grid([-444,-444],4,223,223,[100+(x-111)*40 for y in range(223) for x in range(223)])
        out=tn.compile_neighbourhood(r,{},180,'map',[0,0])
        values=struct.unpack('<%dh'%(out['ground']['cols']*out['ground']['rows']),base64.b64decode(out['ground']['heights_b64']))
        self.assertIn(32767,values); self.assertIn(-32767,values)
        self.assertNotIn(-32768,values)
        self.assertNotIn('elevation',out['missing'])
        mid=out['ground']['cols']//2
        self.assertEqual(values[mid*out['ground']['cols']+mid+90],32767)
        shifted=tn.compile_neighbourhood(r,{},180,'map',[200,200])
        self.assertNotIn('elevation',shifted['missing'])
        tones={h['id']:h['finish'] for h in out['houses']}
        for bearing,shift in ((180,[1,0]),(75,[0,0])):
            other=tn.compile_neighbourhood(r,{},bearing,'dial',shift)
            self.assertEqual(tones,{h['id']:h['finish'] for h in other['houses']})

    def test_no_lot_drops_anchor_main_overlap_and_unique_ids(self):
        r=raw(); r['dem']=None
        # Disjoint pieces of one map feature and repeated road ids survive uniquely.
        r['buildings'] += [dict(building(110,0),id='multi'),dict(building(150,0),id='multi')]
        r['roads'] *= 2
        plan={'buildings':[{'kind':'main_house','levels':[{'outline':[[-300,-100],[300,-100],[300,100],[-300,100]]}]}]}
        out=tn.compile_neighbourhood(r,plan,180,'map',[0,0])
        self.assertFalse(any(h['id'].startswith(('2:0:', '60:0:', '-60:0:')) for h in out['houses']))
        self.assertEqual(len(out['houses']),2)
        for kind in ('houses','roads'):
            self.assertEqual(len(out[kind]),len({p['id'] for p in out[kind]}))
        r['buildings']=[dict(building(60,0),id=0),dict(building(-60,0),id=0)]
        self.assertEqual({item['id'] for item,_ in tn._buildings(r)}, {'unknown-0:0','unknown-1:0'})

    def test_dem_seam_and_trim(self):
        # Pixel centres at -.25, .25, .75, 1.25, ... on a linear slope.
        tiles={(0,0):(2,2,[.25,.75,.25,.75]),(1,0):(2,2,[1.25,1.75,1.25,1.75]),
               (0,1):(2,2,[.25,.75,.25,.75]),(1,1):(2,2,[1.25,1.75,1.25,1.75])}
        for u in (.9,.99,1,1.01,1.1):
            self.assertAlmostEqual(hm._sample_dem_tiles(tiles,u,.5),u)
            self.assertAlmostEqual(hm._sample_dem_tiles(tiles,u,1),u)
        r=raw(); r['buildings'].append(building(1000,1000))
        r['roads'].append({'id':'outside','points':[[1000,1000],[1100,1100]]})
        r['terrain'].append({'kind':'wood','rings':[[[1000,1000],[1100,1000],[1000,1100]]]})
        hm._trim_neighbourhood(r)
        self.assertEqual(len(r['buildings']),3); self.assertEqual(len(r['roads']),1); self.assertEqual(len(r['terrain']),1)

    def test_1369_footprint_probe(self):
        from services import twin_neighbourhood_houses as hr
        hr._CACHE.clear()
        r=raw(); r.update(buildings=[building(x*18,y*18) for y in range(-18,19) for x in range(-18,19)],roads=[],terrain=[])
        r['dem']=tn.pack_grid([-352,-352],4,177,177,[100]*31329)
        roof_time=[0]
        original=hr._sections
        def measured(*args):
            before=args[-1]['roof_s']; value=original(*args); roof_time[0]+=args[-1]['roof_s']-before
            return value
        start=time.perf_counter()
        with patch.object(tn,'_buildings',wraps=tn._buildings) as build,patch.object(hr,'_sections',side_effect=measured):
            out=tn.compile_neighbourhood(r,{},180,'map',[0,0])
        elapsed=time.perf_counter()-start
        start=time.perf_counter(); warm=tn.compile_neighbourhood(r,{},180,'map',[0,0]); warm_time=time.perf_counter()-start
        self.assertEqual(out['houses'],warm['houses']); self.assert_contract(out['houses'])
        self.assertEqual(build.call_count,1); self.assertTrue(out['houses'])
        # Expanded kept DEM and reach trimming, as written by the worker.
        r['dem']=tn.pack_grid([-444,-444],4,223,223,[100]*49729)
        hm._trim_neighbourhood(r)
        with tempfile.TemporaryDirectory(prefix='neighbourhood_probe_') as directory:
            path=Path(directory)/'raw.json'; tn._write(path,r)
            size=path.stat().st_size; self.assertLess(size,2_000_000)
        print('1369-footprint compile seconds:',round(elapsed,6),'warm:',round(warm_time,6),
              'blocks/derive:',round(roof_time[0],6),'share:',round(100*roof_time[0]/elapsed,2),'expanded synthetic raw bytes:',size)


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack(); self.addCleanup(self.stack.close)
        self.directory=self.stack.enter_context(tempfile.TemporaryDirectory(prefix='neighbourhood_cache_'))
        for obj,name,value in ((storage,'DB_PATH',str(Path(self.directory)/'db.json')),
            (hm,'lookup_context',('Fixture home','fixture-secret','fixture-key')),
            (hm.maps,'get_map_option',False),(hm.maps,'geocode_address',(40,-75)),
            (storage,'get_cached_geocode',{'precision':'exact'}),(twin_store,'current',PLAN),(twin_store,'published',PLAN),
            (twin_site,'site',{'front_bearing_deg':180,'front_bearing_source':'map'})):
            self.stack.enter_context(patch.object(obj,name,return_value=value) if callable(getattr(obj,name)) else patch.object(obj,name,value))
        self.fetch=self.stack.enter_context(patch.object(hm,'fetch_raw',return_value=raw()))

    def wait(self):
        if tn._job: tn._job.join(10)
        self.assertFalse(tn._job and tn._job.is_alive())

    def test_profile_stamp_recompiles_kept_raw_without_fetch(self):
        from services.twin_neighbourhood_style import plan_profile, _stamp
        tn.refresh(); self.wait(); first=tn.read(); calls=self.fetch.call_count
        p=plan_profile(PLAN); p.update(style='new style',roof={'gable':0,'hip':1,'cross':0}); _stamp(p)
        tn._write(tn._path('style'),p)
        with patch.object(hm,'fetch_raw',side_effect=AssertionError('must not fetch')):
            second=tn.read()
        self.assertEqual(self.fetch.call_count,calls); self.assertNotEqual(first['stamp'],second['stamp'])
        self.assertNotEqual(first['houses'],second['houses']); self.assertEqual(second['style']['stamp'],p['stamp'])

    def test_home_marker_is_database_keyed_and_persists(self):
        secret_name='twin_neighbourhood_home_secret'
        storage.set_app_state(secret_name,None)
        tn.save_shift({'shift_ft':[10,20]})
        text=tn._path('state').read_text(encoding='utf-8')
        self.assertNotIn(tn._hash('Fixture home'),text)
        self.assertNotIn(hashlib.sha256(b'Fixture home').hexdigest(),text)
        secret=storage.get_app_state(secret_name)
        self.assertIsInstance(secret,str); self.assertEqual(len(bytes.fromhex(secret)),32)
        self.assertNotIn(secret,text)
        expected=hmac.new(bytes.fromhex(secret),b'Fixture home',hashlib.sha256).hexdigest()
        self.assertEqual(json.loads(text)['home_key'],expected)
        # A new in-memory state still uses the database marker, across token rotation.
        tn._loaded.clear(); tn._state_files.clear(); tn._failures.clear(); tn._home_secrets.clear()
        with patch.object(hm,'lookup_context',return_value=('Fixture home','rotated','new-key')):
            self.assertEqual(tn._state(tn._context()[2],'Fixture home')['shift_ft'],[10,20])
        self.assertEqual(storage.get_app_state(secret_name),secret)

    def test_state_requires_keyed_home_identity(self):
        key=tn._context()[2]
        tn._write(tn._path('state'),{'key':key,'home_key':tn._hash('Fixture home'),'shift_ft':[10,20]})
        self.assertEqual(tn._state(key,'Fixture home')['shift_ft'],[0,0])

    def test_home_secret_is_memoised_per_database(self):
        key=tn._context()[2]
        with patch.object(storage,'get_app_state',return_value='11'*32) as get, \
             patch.object(storage,'set_app_state') as put:
            first=tn._state(key,'Fixture home')['home_key']
            tn._state(key,'Fixture home'); tn.revision()
            self.assertEqual(get.call_count,1); put.assert_not_called()
            with patch.object(storage,'DB_PATH',str(Path(self.directory)/'other-db.json')), \
                 patch.object(storage,'get_app_state',return_value='22'*32) as other_get:
                second=tn._state(key,'Fixture home')['home_key']
                tn._state(key,'Fixture home')
                self.assertEqual(other_get.call_count,1)
            self.assertNotEqual(first,second)
            self.assertEqual(tn._state(key,'Fixture home')['home_key'],first)
            self.assertEqual(get.call_count,1)

    def test_same_size_shift_writes_and_replace_memo(self):
        tn.refresh(); self.wait()
        storage.add_member({'id':'nudge-parent','name':'Parent','role':'parent'})
        headers={'X-Member-Token':storage.create_member_token('nudge-parent',proof='password')}
        client=TestClient(main.app)
        # Freeze the filesystem's timestamp and size signature to force a tick collision.
        actual_stat=Path.stat
        def coarse_stat(path,*args,**kwargs):
            stat=actual_stat(path,*args,**kwargs)
            if path==tn._path('state'):
                from types import SimpleNamespace
                return SimpleNamespace(st_mtime_ns=1,st_size=stat.st_size,st_ino=stat.st_ino)
            return stat
        with patch.object(Path,'stat',coarse_stat):
            response=client.put('/api/house/twin/neighbourhood/shift',headers=headers,json={'shift_ft':[10,20]})
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(tn.read()['frame']['shift_ft'],[10,20])
            size=actual_stat(tn._path('state')).st_size
            response=client.put('/api/house/twin/neighbourhood/shift',headers=headers,json={'shift_ft':[11,20]})
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(actual_stat(tn._path('state')).st_size,size)
            self.assertNotIn(str(tn._path('state')),tuple(tn._loaded))
            self.assertEqual(tn.read()['frame']['shift_ft'],[11,20])
            # An independent atomic writer must also invalidate via its new file id.
            path=tn._path('state'); old_ino=actual_stat(path).st_ino
            text=path.read_text(encoding='utf-8').replace('[11,20]','[12,20]')
            replacement=path.with_suffix('.replacement'); replacement.write_text(text,encoding='utf-8')
            replacement.replace(path)
            self.assertNotEqual(actual_stat(path).st_ino,old_ino)
            self.assertEqual(tn.read()['frame']['shift_ft'],[12,20])

    def test_warm_failure_does_not_fail_fetch(self):
        with patch.object(tn,'_compiled',side_effect=RuntimeError('warm failure')), \
             self.assertLogs('services.twin_neighbourhood',level='WARNING') as logs:
            tn.refresh(); self.wait()
        self.assertEqual(len(logs.records),1)
        self.assertEqual(logs.records[0].levelname,'WARNING')
        self.assertEqual(logs.records[0].getMessage(),'RuntimeError: warm failure')
        self.assertIsNone(logs.records[0].exc_info)
        state=tn._load(tn._path('state'))
        self.assertIsNone(state.get('status')); self.assertIsNone(state.get('reason'))
        self.assertEqual(tn.read()['status'],'ready')
        # Losing the copy must allow a retry, rather than enter a failed-fetch cooldown.
        tn._path('raw').unlink()
        self.assertEqual(tn.read()['status'],'fetching'); self.wait()

    def test_revision_uses_one_context_lookup_outside_lock(self):
        tn.refresh(); self.wait()
        def context():
            self.assertFalse(tn._lock._is_owned())
            return 'Fixture home','fixture-secret','fixture-key'
        with patch.object(hm,'lookup_context',side_effect=context) as lookup:
            tn.revision()
            self.assertEqual(lookup.call_count,1)

    def test_woods_survive_refresh_shift_and_style_replacement(self):
        from services import twin_neighbourhood_style as style
        mix=dict(oak=40,ash=20,aspen=10,pine=20,brush=10)
        before=tn.revision()
        style.save_woods({'mix':mix})
        self.assertNotEqual(before,tn.revision())
        tn.refresh();self.wait()
        tn.save_shift({'shift_ft':[10,20]})
        tn._write(tn._path('style'),style.plan_profile({}))
        self.assertEqual(tn.read()['woods_mix'],mix)
        self.assertEqual(tn.read(draft=True)['woods_mix'],mix)
        style.save_woods({'mix':None})

    def test_revision_uses_state_stamp_and_falls_back_for_old_state(self):
        tn.refresh(); self.wait()
        with patch.object(tn,'_load',wraps=tn._load) as load:
            before=tn.revision()
            self.assertEqual([call.args[0] for call in load.call_args_list],[tn._path('colours'),tn._path('state'),tn._path('woods'),tn._path('style')])
        state=tn._load(tn._path('state')); state['raw_stamp']='new-stamp'
        tn._write(tn._path('state'),state)
        self.assertNotEqual(tn.revision(),before)
        # Old state files without the marker still derive the revision from raw.
        state.pop('raw_stamp'); tn._write(tn._path('state'),state)
        self.assertEqual(tn.revision(),before)

    def test_raw_fetch_repairs_invalid_shapes_and_drops_only_degenerate_rings(self):
        data=raw(); data.update(terrainStatus='available',footprintStatus='available')
        data['terrain'] += [
            {'kind':'wood','rings':[[[0,0],[1,1]]]},
            {'kind':'wood','rings':[[[0,0],[0,0],[0,0]]]},
            {'kind':'wood','rings':[[[0,0],[10,10],[0,10],[10,0]]]},
            {'kind':'wood','rings':[[[0,0],[10,0],[0,10]],[[1,1],[2,2]]]},
            {'kind':'wood','rings':[[[0,0],None,[0,10]]]},
        ]
        bowtie=copy.deepcopy(data['terrain'][3]['rings'])
        touching=[[70,0],[80,0],[80,10],[70,10],[70,0],[60,0],[60,-10],[70,-10],[70,0]]
        data['buildings'] += [dict(id='touching',type='house',outline=touching),
                              dict(id='degenerate',outline=[[1,1],[2,2]])]
        with patch.object(hm,'_fetch_features',return_value=data), \
             patch.object(hm,'_fetch_dem',return_value=(data['dem'],False)):
            result=FETCH_RAW(40,-75,'fixture-secret')
        self.assertEqual(len(result['terrain']),3)
        self.assertEqual(result['terrain'][1]['rings'],bowtie)
        self.assertEqual(len(result['terrain'][2]['rings']),1)
        self.assertEqual(len(result['buildings']),4)
        self.assertEqual(result['buildings'][-1]['outline'],touching)
        self.assertNotIn('land_cover',result['missing'])
        self.assertEqual(tn.compile_neighbourhood(dict(result,stamp='trimmed'),PLAN,180,'map',[0,0])['status'],'ready')

    def test_trim_repairs_touching_hole_without_rewriting_geometry(self):
        rings=[[[70,70],[170,70],[170,170],[70,170]],
               [[70,80],[90,80],[90,90],[70,90]]]
        data=raw(); data['terrain']=[{'kind':'wood','rings':copy.deepcopy(rings)}]
        hm._trim_neighbourhood(data)
        self.assertEqual(data['terrain'],[{'kind':'wood','rings':rings}])
        self.assertEqual(tn.compile_neighbourhood(data,PLAN,180,'map',[0,0])['status'],'ready')

    def test_draft_only_lot_edit_is_not_live(self):
        # Before the main house is authored, the lot centroid places the map.
        published=copy.deepcopy(PLAN); published['buildings']=[]
        with patch.object(twin_store,'published',return_value=published), patch.object(twin_store,'current',return_value=published):
            tn.refresh(); self.wait(); live=tn.read()
            draft=copy.deepcopy(published)
            draft['site']['lot']=[[-180,-150],[80,-150],[80,170],[-180,170]]
            with patch.object(twin_store,'current',return_value=draft):
                self.assertEqual(tn.read()['stamp'],live['stamp'])
                preview=tn.read(draft=True)
                self.assertNotEqual(preview['stamp'],live['stamp'])
                self.assertNotEqual(preview['roads'][0]['points'][0],live['roads'][0]['points'][0])
                self.assertEqual(tn.read()['stamp'],live['stamp'])

    def test_preview_route_uses_draft_only_for_parents(self):
        tn.refresh(); self.wait()
        storage.add_member({'id':'preview-parent','name':'Parent','role':'parent'})
        headers={'X-Member-Token':storage.create_member_token('preview-parent',proof='password')}
        client=TestClient(main.app); url='/api/house/twin/neighbourhood'
        with patch.object(tn,'read',wraps=tn.read) as read:
            self.assertEqual(client.get(url,headers=headers).status_code,200)
            self.assertFalse(read.call_args.kwargs['draft'])
            self.assertEqual(client.get(url+'?draft=1',headers=headers).status_code,200)
            self.assertTrue(read.call_args.kwargs['draft'])
        with patch.object(auth,'identify',return_value={'tier':auth.WALL}):
            self.assertEqual(client.get(url+'?draft=1').status_code,403)

    def test_cache_inputs_single_flight_and_warm(self):
        compile_fn=tn.compile_neighbourhood
        with patch.object(tn,'compile_neighbourhood',wraps=compile_fn) as compile_mock:
            tn.refresh(); self.wait()
            self.assertEqual(compile_mock.call_count,1)
            first=tn.read(); self.assertEqual(compile_mock.call_count,1)
            plan=copy.deepcopy(PLAN)
            plan['items']=[{'name':'lamp','position':[70,80]}]
            plan['buildings'][0]['levels'][0]['rooms']=[{'name':'New room name'}]
            with patch.object(twin_store,'published',return_value=plan):
                self.assertIs(tn.read()['ground'],first['ground'])
                self.assertEqual(tn.read()['stamp'],first['stamp'])
            self.assertEqual(compile_mock.call_count,1)
            for mutate in (lambda p:p['site']['lot'][0].__setitem__(0,-21),
                           lambda p:p['buildings'][0]['levels'][0]['outline'][0].__setitem__(0,1),
                           lambda p:p['buildings'][0].__setitem__('rotation',91),
                           lambda p:p['buildings'][0].__setitem__('position',[11,20])):
                p=copy.deepcopy(PLAN); mutate(p)
                with patch.object(twin_store,'published',return_value=p): self.assertNotEqual(tn.read()['stamp'],first['stamp'])
        tn._cache=None
        entered,release,second_started=threading.Event(),threading.Event(),threading.Event()
        results=[]; errors=[]
        def slow(*args):
            entered.set()
            if not release.wait(10): raise RuntimeError('test compile timed out')
            return compile_fn(*args)
        def read(second=False):
            if second: second_started.set()
            try: results.append(tn.read())
            except Exception as e: errors.append(e)
        with patch.object(tn,'compile_neighbourhood',side_effect=slow) as compile_mock:
            a=threading.Thread(target=read); b=threading.Thread(target=read,args=(True,))
            a.start(); self.assertTrue(entered.wait(10)); b.start(); self.assertTrue(second_started.wait(10))
            release.set(); a.join(10); b.join(10)
            self.assertFalse(a.is_alive() or b.is_alive()); self.assertFalse(errors)
            self.assertEqual(compile_mock.call_count,1); self.assertIs(results[0]['ground'],results[1]['ground'])

    def test_kept_refresh_state_is_per_read_and_never_mutates_compiled_cache(self):
        tn.refresh(); self.wait()
        first=tn.read(); cached=tn._cache[1]; snapshot=copy.deepcopy(cached)
        self.assertNotIn('refresh',cached)
        self.assertFalse(first['refresh']['running']); self.assertIsNone(first['refresh']['error'])
        self.assertTrue(first['refresh']['at'].endswith('Z'))
        entered,release=threading.Event(),threading.Event()
        def fail(*args):
            entered.set()
            if not release.wait(10): raise RuntimeError('test timed out')
            raise RuntimeError('offline')
        self.fetch.side_effect=fail
        try:
            tn.refresh(); self.assertTrue(entered.wait(10))
            running=tn.read(); self.assertTrue(running['refresh']['running'])
            self.assertIs(running['ground'],cached['ground'])
            with patch.object(tn,'_active',('different', 'key')):
                self.assertFalse(tn.read()['refresh']['running'])
        finally:
            release.set(); self.wait()
        failed=tn.read(); self.assertFalse(failed['refresh']['running'])
        self.assertIn('could not be fetched',failed['refresh']['error'])
        self.assertTrue(failed['refresh']['at'].endswith('Z'))
        self.assertEqual(cached,snapshot); self.assertNotIn('refresh',cached)
        self.assertIs(first['ground'],failed['ground']); self.assertIsNot(first,failed)
        home,_,key,_=tn._context(); state=tn._state(key,home)
        state['attempted_at']=datetime.fromisoformat(first['fetched_at'].replace('Z','+00:00')).timestamp()-1
        tn._write(tn._path('state'),state)
        self.assertIsNone(tn.read()['refresh']['error'],'old failure does not describe the kept map')
        self.fetch.side_effect=None
        tn.refresh(); self.wait(); self.assertIsNone(tn.read()['refresh']['error'])

    def test_partial_refresh_keeps_pieces_and_empty_keeps_file(self):
        tn.refresh(); self.wait(); before=tn.read()
        partial=raw(); partial.update(dem=None,terrain=[],buildings=[],missing=['elevation','land_cover','footprints'])
        self.fetch.return_value=partial
        tn.refresh(); self.wait(); after=tn.read()
        self.assertEqual(after['ground'],before['ground']); self.assertEqual(after['houses'],before['houses'])
        self.assertEqual(after['missing'],[])
        state=tn._load(tn._path('state'))
        self.assertEqual(state['last_refresh']['missing'],partial['missing']); self.assertIn('at',state['last_refresh'])
        # Successful samples replace old ones; missing samples retain old heights.
        partial=raw(); partial['missing']=['elevation']
        values=[200.0]*(181*181); values[90*181+90]=None
        partial['dem']=tn.pack_grid([-360,-360],4,181,181,values)
        self.fetch.return_value=partial
        tn.refresh(); self.wait()
        merged=tn._load(tn._path('raw'))
        self.assertEqual(tn._sampler(merged['dem'])(0,0),100)
        self.assertEqual(tn._sampler(merged['dem'])(4,0),200)
        self.assertNotIn('elevation',merged['missing'])
        previous=tn._path('raw').read_bytes()
        modified_at=tn._path('raw').stat().st_mtime_ns
        self.fetch.return_value=dict(roads=[],buildings=[],addresses=[],terrain=[],dem=None,missing=partial['missing'])
        tn.refresh(); self.wait(); self.assertEqual(previous,tn._path('raw').read_bytes())
        self.assertEqual(modified_at,tn._path('raw').stat().st_mtime_ns)

    def test_load_memo_shift_home_and_failure_overlay(self):
        tn.refresh(); self.wait(); tn.save_shift({'shift_ft':[10,20]})
        tn._loaded.clear()
        with patch.object(Path,'read_text',autospec=True,side_effect=Path.read_text) as read_text:
            tn.revision(); tn.read(); tn.revision(); tn.read()
            self.assertEqual(sum(args[0][0]==tn._path('raw') for args in read_text.call_args_list),1)
        with patch.object(hm,'lookup_context',return_value=('Fixture home','rotated','new-key')):
            self.assertEqual(tn._state(tn._context()[2],'Fixture home')['shift_ft'],[10,20])
            tn.save_shift({'shift_ft':[15,25]})
        self.assertEqual(tn._state(tn._context()[2],'Fixture home')['shift_ft'],[15,25])
        before=tn._path('state').read_bytes()
        with patch.object(hm,'lookup_context',return_value=('Fixture home',None,None)):
            storage.add_member({'id':'shift-parent','name':'Parent','role':'parent'})
            headers={'X-Member-Token':storage.create_member_token('shift-parent',proof='password')}
            response=TestClient(main.app).put('/api/house/twin/neighbourhood/shift',headers=headers,json={'shift_ft':[0,0]})
            self.assertEqual(response.status_code,409,response.text)
            self.assertEqual(response.json(),{'detail':'There is no map to shift yet.'})
        self.assertEqual(before,tn._path('state').read_bytes())
        key=tn._context()[2]; path=str(tn._path('state'))
        tn._state(key,'Fixture home'); tn._failures[(path,key)]={'key':key,'status':'unavailable','shift_ft':[99,99]}
        tn._write(tn._path('state'),{'key':'different','home_key':tn._hash('Other fixture'),'shift_ft':[5,5]})
        self.assertNotIn('status',tn._state(key,'Fixture home')); self.assertNotIn((path,key),tn._failures)

    def test_fetch_keep_refresh_failure_cooldown_revision_and_privacy(self):
        before=main._house_twin_revision({},None)['neighbourhood']
        tn.read(); self.wait(); out=tn.read(); self.assertEqual(out['status'],'ready')
        self.assertNotEqual(before,main._house_twin_revision({},None)['neighbourhood'])
        self.assertEqual(self.fetch.call_count,1); tn.read(); self.assertEqual(self.fetch.call_count,1)
        stamp=out['stamp']; revision=main._house_twin_revision({},None)['neighbourhood']
        tn.save_shift({'shift_ft':[12,-5]}); self.assertNotEqual(stamp,tn.read()['stamp'])
        self.assertNotEqual(revision,main._house_twin_revision({},None)['neighbourhood'])
        self.fetch.side_effect=RuntimeError('fixture-secret provider url')
        tn.refresh(); self.wait(); self.assertEqual(tn.read()['status'],'ready')
        self.assertEqual(self.fetch.call_count,2)
        for file in Path(self.directory).glob('house_neighbourhood*.json'):
            text=file.read_text(); self.assertLess(file.stat().st_size,2_000_000)
            for word in ('Fixture home','fixture-secret','latitude','longitude','"lat"','"lon"'):
                self.assertNotIn(word,text)
        print('synthetic raw bytes:',(Path(self.directory)/'house_neighbourhood_raw.json').stat().st_size)
        # No kept copy and failed fetch: GET waits an hour, manual refresh retries.
        (Path(self.directory)/'house_neighbourhood_raw.json').unlink()
        self.assertEqual(tn.read()['status'],'unavailable'); self.assertEqual(self.fetch.call_count,2)
        tn.refresh(); self.wait(); self.assertEqual(self.fetch.call_count,3)

    def test_identity_change_restart_compile_and_cooldown_expiry(self):
        tn.read(); self.wait(); first=tn.read()
        tn._cache=None; tn._failures.clear()  # A process restart keeps the files.
        self.assertEqual(tn.read()['stamp'],first['stamp']); self.assertEqual(self.fetch.call_count,1)
        with patch.object(tn,'COMPILE_VERSION',tn.COMPILE_VERSION+1):
            self.assertNotEqual(tn.read()['stamp'],first['stamp'])
        self.assertEqual(self.fetch.call_count,1)
        with patch.object(hm,'lookup_context',return_value=('Other fixture home','fixture-secret','other-key')):
            self.assertEqual(tn.read()['status'],'fetching'); self.wait()
            self.assertEqual(tn.read()['status'],'ready'); self.assertEqual(self.fetch.call_count,2)
        self.fetch.side_effect=RuntimeError('fixture-secret')
        tn.read(); self.wait()  # Original identity needs its copy again.
        self.assertEqual(tn.read()['status'],'unavailable')
        count=self.fetch.call_count
        tn._failures.clear(); self.assertEqual(tn.read()['status'],'unavailable')
        self.assertEqual(self.fetch.call_count,count)
        with patch.object(tn.time,'time',return_value=tn.time.time()+3601):
            self.assertEqual(tn.read()['status'],'fetching'); self.wait()
        self.assertEqual(self.fetch.call_count,count+1)

    def test_offline_none_and_worker_errors_are_plain(self):
        for context in ((None,None,None),('Fixture home',None,None),('Fixture home','fixture-secret',None)):
            with patch.object(hm,'lookup_context',return_value=context):
                self.assertEqual(tn.read()['status'],'none'); self.assertEqual(tn.refresh()['status'],'none')
        with patch.object(hm.maps,'geocode_address',return_value=None):
            tn.read(); self.wait(); self.assertEqual(tn.read()['status'],'none')
        self.fetch.side_effect=RuntimeError('fixture-secret provider url')
        tn.refresh(); self.wait()
        response=tn.read(); self.assertEqual(response['status'],'unavailable')
        self.assertNotIn('fixture-secret',json.dumps(response))

    def test_single_flight_routes_validation_and_none(self):
        release=threading.Event(); entered=threading.Event()
        def slow(*args): entered.set(); release.wait(10); return raw()
        self.fetch.side_effect=slow
        storage.add_member({'id':'neighbour-parent','name':'Parent','role':'parent'})
        headers={'X-Member-Token':storage.create_member_token('neighbour-parent',proof='password')}
        client=TestClient(main.app); url='/api/house/twin/neighbourhood'
        try:
            self.assertEqual(client.get(url,headers=headers).json()['status'],'fetching')
            self.assertTrue(entered.wait(2))
            self.assertEqual(client.post(url+'/refresh',headers=headers).status_code,409)
            self.assertEqual(client.put(url+'/shift',headers=headers,json={'shift_ft':[201,0]}).status_code,422)
            self.assertEqual(client.put(url+'/shift',headers=headers,json={'shift_ft':[4,5]}).status_code,200)
        finally: release.set(); self.wait()
        self.assertEqual(client.get(url,headers=headers).json()['status'],'ready')
        self.assertEqual(client.post(url+'/refresh',headers=headers).status_code,200); self.wait()
        for method,path in [('GET',url),('POST',url+'/refresh'),('PUT',url+'/shift')]:
            self.assertEqual(auth.resolve(method,path),auth.PARENTS)
        with patch.object(auth,'enforcing',return_value=True):
            for method,path in [('GET',url),('POST',url+'/refresh'),('PUT',url+'/shift')]:
                self.assertIn(client.request(method,path,**({'json':{'shift_ft':[0,0]}} if method=='PUT' else {})).status_code,(401,403))
        for shift in ([0], [True,0], ['1',0], [0,-201], None):
            self.assertEqual(client.put(url+'/shift',headers=headers,json={'shift_ft':shift}).status_code,422)
        with patch.object(hm,'lookup_context',return_value=('Fixture home',None,None)):
            self.assertEqual(tn.read()['status'],'none')
        with patch.object(storage,'get_cached_geocode',return_value={'precision':'city'}):
            tn.refresh(); self.wait(); self.assertEqual(tn.read()['status'],'none')

    def test_raw_fetch_decoded_features_dem_budget_and_partial(self):
        import mapbox_vector_tile
        # Keep anonymised ids deterministic for the numeric-token privacy checks.
        storage.set_app_state('twin_neighbourhood_home_secret','33'*32)
        image=Image.new('RGB',(4,4),(1,134,160)); out=io.BytesIO(); image.save(out,format='PNG')
        road_id,building_id=987654321,876543219
        tile={'road':{'features':[{'id':road_id,'properties':{'class':'primary'},'geometry':{'type':'LineString','coordinates':[[0,0],[4096,4096]]}}]},
              'building':{'features':[{'id':building_id,'properties':{'type':'house','height':8,'min_height':1},'geometry':{'type':'Polygon','coordinates':[[[0,0],[100,0],[100,100],[0,100],[0,0]]]}}]}}
        from unittest.mock import MagicMock
        calls=[]
        def get(url,**kw):
            calls.append(url); response=MagicMock(); response.__enter__.return_value=response
            response.content=out.getvalue() if url.endswith('pngraw') else b'tile'; return response
        with patch.object(hm.requests,'get',side_effect=get),patch.object(mapbox_vector_tile,'decode',return_value=tile),patch.object(hm.maps,'check_usage_limits_and_spikes',return_value=True) as budget:
            result=FETCH_RAW(40,-75,'fixture-secret')
        self.assertEqual(result['roads'][0]['class'],'primary')
        self.assertEqual(result['buildings'][0]['height'],8)
        self.assertEqual(result['buildings'][0]['min_height'],1)
        self.assertIsNotNone(result['dem']); self.assertEqual(len(calls),budget.call_count)
        self.assertTrue(1<=sum(url.endswith('pngraw') for url in calls)<=4)
        self.assertTrue(all('@2x.pngraw' in url for url in calls if url.endswith('pngraw')))
        self.assertGreaterEqual(-result['dem']['origin'][0]*tn.FT,1450)
        self.assertEqual(len(result['roads']),len({road['id'] for road in result['roads']}))
        self.fetch.return_value=result
        with patch.object(tn,'datetime') as clock:
            # Keep refresh metadata deterministic.
            clock.now.return_value=datetime(2026,12,11,15,tzinfo=timezone.utc)
            tn.refresh(); self.wait()
        storage.add_member({'id':'privacy-parent','name':'Parent','role':'parent'})
        headers={'X-Member-Token':storage.create_member_token('privacy-parent',proof='password')}
        response=TestClient(main.app).get('/api/house/twin/neighbourhood',headers=headers)
        self.assertEqual(response.status_code,200); self.assertEqual(response.json()['status'],'ready')
        self.assertEqual(len(response.json()['roads']),len({r['id'] for r in response.json()['roads']}))
        # The road zoom is latitude-dependent; absolute home/nearby tiles stay private.
        road_zoom=calls[0].split('/')[-3]
        road_urls=[url for url in calls if 'mapbox-streets-v8/'+road_zoom+'/' in url]
        tile_coords={url.split('/')[-2] for url in road_urls}
        tile_coords.update(url.split('/')[-1].split('.')[0] for url in road_urls)
        self.assertTrue(tile_coords)
        for text in (tn._path('raw').read_text(encoding='utf-8'),response.text):
            for value in [*tile_coords,str(road_id),str(building_id)]:
                self.assertIsNone(re.search(r'(?<![\d.])'+re.escape(value)+r'(?![\d.])',text),'Leaked provider id or absolute tile index: '+value)
        secret=storage.get_app_state('twin_neighbourhood_home_secret')
        local=lambda value:hmac.new(bytes.fromhex(secret),str(value).encode(),hashlib.sha256).hexdigest()[:16]
        kept=tn._load(tn._path('raw'))
        self.assertEqual(kept['raw_version'],3)
        self.assertTrue(all(r['id'].split(':')[0]==local(road_id) for r in kept['roads']))
        self.assertTrue(all(b['id']==local(building_id) for b in kept['buildings']))
        # The second real decode is anonymised again from the original provider ids.
        with patch.object(hm.requests,'get',side_effect=get),patch.object(mapbox_vector_tile,'decode',return_value=tile),patch.object(hm.maps,'check_usage_limits_and_spikes',return_value=True):
            self.fetch.return_value=FETCH_RAW(40,-75,'fixture-secret')
        tn.refresh(); self.wait()
        again=TestClient(main.app).get('/api/house/twin/neighbourhood',headers=headers)
        tones=lambda payload:{h['id']:h['finish'] for h in payload['houses']}
        self.assertTrue(tones(response.json()))
        self.assertEqual(tones(response.json()),tones(again.json()))
        self.assertEqual(kept['roads'],tn._load(tn._path('raw'))['roads'])
        # Missing and zero ids remain local ordinals, never one shared identity.
        tile['road']['features'][0]['id']=0
        tile['road']['features'].append(copy.deepcopy(tile['road']['features'][0]))
        tile['road']['features'][1].pop('id')
        tile['building']['features'][0]['id']=0
        tile['building']['features'].append(copy.deepcopy(tile['building']['features'][0]))
        tile['building']['features'][1].pop('id')
        with patch.object(hm.requests,'get',side_effect=get),patch.object(mapbox_vector_tile,'decode',return_value=tile),patch.object(hm.maps,'check_usage_limits_and_spikes',return_value=True):
            unknown=FETCH_RAW(40,-75,'fixture-secret')
        for field in ('roads','buildings'):
            self.assertTrue(unknown[field])
            self.assertTrue(all(item['id'].startswith('unknown-') for item in unknown[field]))
            self.assertEqual(len(unknown[field]),len({item['id'] for item in unknown[field]}))
        # Optional provider failures keep roads and name each missing piece.
        for failed,missing in (('pngraw','elevation'),('mapbox-terrain-v2','land_cover'),('/16/','footprints')):
            def partial(url,**kw):
                if failed in url: raise TimeoutError('fixture-secret')
                return get(url,**kw)
            with patch.object(hm.requests,'get',side_effect=partial),patch.object(mapbox_vector_tile,'decode',return_value=tile),patch.object(hm.maps,'check_usage_limits_and_spikes',return_value=True):
                result=FETCH_RAW(40,-75,'fixture-secret')
            self.assertIn(missing,result['missing']); self.assertTrue(result['roads'])
            if missing=='elevation': self.assertIsNone(result['dem'])


if __name__=='__main__': unittest.main(verbosity=2)
