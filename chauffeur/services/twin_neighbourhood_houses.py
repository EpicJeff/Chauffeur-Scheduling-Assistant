"""Pure, seeded v2 scenery records; no household plan or network writes."""
from copy import deepcopy
from collections import OrderedDict
import hashlib
import json
import math
import random
import threading
import time

from shapely.geometry import LineString, Point, Polygon
from services import twin_blocks, twin_roof_derive

_CACHE = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_CAP = 4096


def _draw(rng, weights):
    return rng.choices(list(weights),weights=list(weights.values()),k=1)[0]


def _local(polygon):
    corners = list(polygon.minimum_rotated_rectangle.exterior.coords)
    a,b = max(zip(corners,corners[1:]),key=lambda ab:math.dist(*ab))
    angle = math.atan2(b[1]-a[1],b[0]-a[0]) % math.pi
    c,s = math.cos(angle),math.sin(angle)
    outline = list(polygon.exterior.coords)[:-1]; ox,oy = outline[0]
    local = [[(x-ox)*c+(y-oy)*s,-(x-ox)*s+(y-oy)*c] for x,y in outline]
    n = len(local); snapped = True
    # Merge the coordinate on each near-axis edge, then snap to half a foot.
    for axis in (0,1):
        parent = list(range(n))
        def root(i):
            while parent[i]!=i: i=parent[i]
            return i
        for i in range(n):
            j=(i+1)%n; dx,dy=abs(local[j][0]-local[i][0]),abs(local[j][1]-local[i][1])
            if min(dx,dy)>math.tan(math.radians(8))*max(dx,dy)+1e-6: snapped=False
            if abs(local[j][axis]-local[i][axis])<=math.tan(math.radians(8))*abs(local[j][1-axis]-local[i][1-axis])+1e-6:
                parent[root(i)] = root(j)
        groups = {}
        for i in range(n): groups.setdefault(root(i),[]).append(i)
        for indices in groups.values():
            value = round(sum(local[i][axis] for i in indices)/len(indices)*2)/2
            for i in indices: local[i][axis]=value
    candidate = Polygon(local)
    snapped = snapped and candidate.is_valid and candidate.area>1 and abs(candidate.area-polygon.area)<max(2,.1*polygon.area)
    if not snapped:
        local = [[(x-ox)*c+(y-oy)*s,-(x-ox)*s+(y-oy)*c] for x,y in outline]
    else:
        centre=polygon.centroid
        cx,cy=(centre.x-ox)*c+(centre.y-oy)*s,-(centre.x-ox)*s+(centre.y-oy)*c
        centre_local=candidate.centroid
        dx,dy=cx-centre_local.x,cy-centre_local.y
        local=[[x+dx,y+dy] for x,y in local]
    dx,dy = local[0]; ox,oy = ox+dx*c-dy*s,oy+dx*s+dy*c
    local = [[x-dx,y-dy] for x,y in local]
    outline = [[round(ox+x*c-y*s,6),round(oy+x*s+y*c,6)] for x,y in local]
    return outline,local,{'origin':outline[0],'angle_deg':math.degrees(angle)},snapped


def problems(h):
    """Server mirror of fixed contract.js houseProblems (covered through Node).

    Avoid requiring a Node process in the Home Assistant add-on at runtime.
    """
    def finite(v): return type(v) in (int,float) and math.isfinite(v)
    def point(v): return isinstance(v,list) and len(v)==2 and all(finite(x) for x in v)
    def identity(v): return isinstance(v,str) and bool(v)
    def positive(v): return finite(v) and v>0
    def colour(v):
        import re
        return isinstance(v,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',v)
    n = len(h.get('outline',[])); edge=lambda e:type(e) is int and 0<=e<n
    bad=[]
    if not identity(h.get('id')) or n<3 or not all(point(v) for v in h['outline']) or type(h.get('estimated')) is not bool or h.get('height_source') not in ('map','estimate'): bad.append('shape')
    if not point(h.get('local',{}).get('origin')) or not finite(h.get('local',{}).get('angle_deg')): bad.append('local')
    if not finite(h.get('storeys')) or not 1<=h['storeys']<=4 or not positive(h.get('plate_ft')) or not positive(h.get('height_ft')): bad.append('storeys')
    def section(s):
        r=s.get('rect'); ends=s.get('ends',{})
        return (s.get('kind') in ('gable','hip','flat') and isinstance(r,list) and len(r)==4 and all(finite(v) for v in r)
            and r[2]>r[0] and r[3]>r[1] and positive(s.get('plate')) and finite(s.get('overhang')) and s['overhang']>=0
            and (s['kind']=='flat' or s.get('ridge') in ('x','y') and positive(s.get('pitch')) and s['pitch']<=24)
            and isinstance(ends,dict) and all(k in ('x0','x1','y0','y1') and v in ('gable','hip') for k,v in ends.items()))
    if not isinstance(h.get('sections'),list) or not h['sections'] or not all(section(s) for s in h['sections']): bad.append('sections')
    if not edge(h.get('front')): bad.append('front')
    if not isinstance(h.get('openings'),list) or any(o.get('kind') not in ('window','door','garage') or not edge(o.get('edge')) or not finite(o.get('at_ft')) or not positive(o.get('width_ft')) or not positive(o.get('height_ft')) or not finite(o.get('sill_ft')) or o['sill_ft']<0 or type(o.get('storey')) is not int or o['storey']<0 for o in h['openings']): bad.append('openings')
    st=h.get('stoop')
    if st is not None and (not edge(st.get('edge')) or not finite(st.get('at_ft')) or not positive(st.get('width_ft')) or not positive(st.get('depth_ft')) or not finite(st.get('height_ft')) or st['height_ft']<0): bad.append('stoop')
    f=h.get('finish',{})
    if not identity(f.get('cladding')) or not identity(f.get('roof_material')) or not all(colour(f.get(k)) for k in ('wall','roof','trim')): bad.append('finish')
    if any(not isinstance(h.get(k),list) or any(not isinstance(v,list) or len(v)!=3 or not all(finite(x) for x in v) or v[2]<=0 for v in h[k]) for k in ('shrubs','trees')): bad.append('planting')
    return bad


def _sections(local, squared, height, pitch, profile, roof, tall, timing):
    poly=Polygon(local); x0,y0,x1,y1=poly.bounds
    fallback = {'kind':'flat' if tall else 'gable','rect':[x0,y0,x1,y1],
                'plate':height,'overhang':0 if tall else profile['overhang_ft']}
    if not tall: fallback.update(ridge='x' if x1-x0>=y1-y0 else 'y',pitch=pitch)
    result=[]
    if squared and not tall:
        start=time.perf_counter()
        try:
            blocks=twin_blocks.blocks({'levels':[{'id':'L1','elevation':0,'ceiling':height,'outline':local}],'walls':[]})
            sections,_=twin_roof_derive.derive_roof(blocks,{}, {}, [])
            result=[{k:deepcopy(v) for k,v in section.items() if k in ('kind','ridge','rect','pitch','plate','overhang','ends')} for section in sections]
        except Exception: pass
        finally: timing['roof_s']+=time.perf_counter()-start
    result=result or [fallback]
    for section in result:
        section.update(plate=height,overhang=0 if tall else profile['overhang_ft'])
        if not tall:
            section.update(pitch=pitch,kind='hip' if roof=='hip' else 'gable')
            section['ends']={k:'hip' if roof=='hip' else 'gable' for k in ('x0','x1','y0','y1')}
    return result


def _runs(local,edge,sections):
    """Front-facing block spans in distances along the outline edge."""
    a,b=local[edge],local[(edge+1)%len(local)]; length=math.dist(a,b)
    axis=0 if abs(b[0]-a[0])>=abs(b[1]-a[1]) else 1
    if abs(b[1-axis]-a[1-axis])>1e-5: return []
    lo,hi=sorted((a[axis],b[axis])); result=[]
    for section in sections:
        r=section['rect']
        if min(abs(a[1-axis]-r[1-axis]),abs(a[1-axis]-r[3-axis]))>1e-5: continue
        start,end=max(lo,r[axis]),min(hi,r[axis+2])
        if end<=start: continue
        u,v=sorted((abs(start-a[axis]),abs(end-a[axis])))
        if v<=length+1e-5: result.append((u,v))
    return result


def record(identity, polygon, mapped_height, estimated, profile, road_lines, timing, front_road=None):
    # The outline hash includes all placement-dependent inputs. A changed road
    # or height cannot reuse front/openings from a previous map copy.
    outline_hash=hashlib.sha256(polygon.wkb+json.dumps([identity,mapped_height,estimated,
        [(list(line.coords),width) for line,width in road_lines],
        list(front_road.coords) if front_road is not None else None],separators=(',',':')).encode()).hexdigest()
    key=(outline_hash,profile['stamp'])
    with _CACHE_LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return deepcopy(_CACHE[key])
    rng=random.Random(identity+'|'+profile['stamp'])
    outline,local,frame,squared=_local(polygon)
    poly=Polygon(outline); plate=profile['plate_ft']; mapped=mapped_height is not None
    weights=dict(profile['storeys'])
    if poly.area<1200: weights['2']=0
    if poly.area>2600: weights['2']=max(weights['2']*3,sum(weights.values()))
    if not sum(weights.values()): weights['1']=1
    storeys=max(1,min(4,math.floor(mapped_height/plate+.5))) if mapped else float(_draw(rng,weights))
    height=math.floor(storeys)*plate
    pitch=profile['pitch'][1] if storeys==1.5 else rng.uniform(*profile['pitch'])
    roof=_draw(rng,profile['roof'])
    sections=_sections(local,squared,height,pitch,profile,roof,mapped and mapped_height>30,timing)
    edges=list(zip(outline,outline[1:]+outline[:1])); lengths=[math.dist(a,b) for a,b in edges]
    def road_distance(i):
        if not road_lines: return 0
        a,b=edges[i]; p=Point((a[0]+b[0])/2,(a[1]+b[1])/2)
        if front_road is not None: return front_road.distance(p)
        return min((line.distance(p) for line,_ in road_lines),default=0)
    front=min(range(len(edges)),key=lambda i:(round(road_distance(i),6),-lengths[i],i))
    openings=[]
    def fits(edge,at,width,storey):
        return (lengths[edge]>=6 and at-width/2>=2-1e-6 and at+width/2<=lengths[edge]-2+1e-6
                and all(abs(at-o['at_ft'])>=(width+o['width_ft'])/2+1.5-1e-6 for o in openings if o['edge']==edge and o['storey']==storey))
    def add(kind,edge,at,width,height,sill,storey=0):
        openings.append(dict(kind=kind,edge=edge,at_ft=round(at,5),width_ft=width,height_ft=height,sill_ft=sill,storey=storey))
    garage_edge=front
    if profile['garage']=='side':
        a,b=edges[front]; fx,fy=(b[0]-a[0])/lengths[front],(b[1]-a[1])/lengths[front]
        ends=[i for i,(a,b) in enumerate(edges) if abs(((b[0]-a[0])*fx+(b[1]-a[1])*fy)/max(lengths[i],1e-9))<.15]
        garage_edge=min(ends,key=lambda i:(road_distance(i),-lengths[i])) if ends else front
    if profile['garage']!='none':
        for lo,hi in sorted(_runs(local,garage_edge,sections),key=lambda r:-(r[1]-r[0])):
            if not 20<=hi-lo<=26: continue
            # Two bays fit an end wall; a shared front also needs a person door.
            width=18 if garage_edge!=front and hi-lo>=22 and rng.random()<.5 else 9
            at=lo+2+width/2
            if fits(garage_edge,at,width,0): add('garage',garage_edge,at,width,7,0)
            break
    door=None
    runs=_runs(local,front,sections) or [(0,lengths[front])]
    lo,hi=max(runs,key=lambda r:r[1]-r[0]); centre=(lo+hi)/2
    for at in sorted([centre]+[2+1.5+i*.5 for i in range(max(0,int((lengths[front]-7)*2)+1))],key=lambda v:abs(v-centre)):
        if fits(front,at,3,0):
            add('door',front,at,3,6.8,0); door=openings[-1]; break
    window=profile['window']; width=window['width_ft']
    for edge,length in enumerate(lengths):
        spacing=window['spacing_ft']*(1 if edge==front else 2)
        count=max(0,math.floor((length-4-width)/spacing)+1)
        for storey in range(math.floor(storeys)):
            for j in range(count):
                at=length/2+(j-(count-1)/2)*spacing
                if fits(edge,at,width,storey): add('window',edge,at,width,window['height_ft'],2.5,storey)
    stoop=({'edge':front,'at_ft':door['at_ft'],'width_ft':6,'depth_ft':4,'height_ft':1}
           if door and rng.random()<profile['stoop'] else None)
    # Finish draws have a separate stream: placement changes must not recolour houses.
    finish_rng=random.Random(identity+'|'+profile['stamp']+'|finish')
    f={'cladding':_draw(finish_rng,{v['material']:v['weight'] for v in profile['cladding']}),
       'wall':finish_rng.choice(profile['wall_colours']),'roof_material':finish_rng.choice(profile['roof_materials']),
       'roof':finish_rng.choice(profile['roof_colours']),'trim':profile['trim_colour']}
    house=dict(id=identity,outline=outline,estimated=estimated,height_source='map' if mapped else 'estimate',
               local=frame,storeys=storeys,plate_ft=plate,height_ft=height,sections=sections,
               front=front,openings=openings,stoop=stoop,finish=f,shrubs=[],trees=[])
    if 'sections' in problems(house):
        house['sections']=_sections(local,False,height,pitch,profile,roof,mapped and mapped_height>30,timing)
    with _CACHE_LOCK:
        _CACHE[key]=deepcopy(house)
        if len(_CACHE)>_CACHE_CAP: _CACHE.popitem(last=False)
    return house


def planting(h,profile,road_lines,occupied,region):
    rng=random.Random(h['id']+'|'+profile['stamp']+'|planting')
    outline=h['outline']; edge=h['front']; a,b=outline[edge],outline[(edge+1)%len(outline)]
    length=math.dist(a,b); ux,uy=(b[0]-a[0])/length,(b[1]-a[1])/length
    ccw=Polygon(outline).exterior.is_ccw
    nx,ny=(uy,-ux) if ccw else (-uy,ux)
    spans=[(o['at_ft'],o['width_ft']/2+1.5) for o in h['openings'] if o['edge']==edge and o['storey']==0 and o['kind'] in ('door','garage')]
    if h['stoop']: spans.append((h['stoop']['at_ft'],h['stoop']['width_ft']/2+1.5))
    count=round(length/6*profile['shrubs'])
    for i in range(count):
        at=(i+.5)*length/count
        radius=rng.uniform(1.2,2.2)
        if at<radius or at>length-radius or any(abs(at-c)<r+radius for c,r in spans): continue
        p=Point(a[0]+at*ux+2*nx,a[1]+at*uy+2*ny)
        if region.covers(p): h['shrubs'].append([p.x,p.y,radius])
    expected=profile['front_trees']; count=min(2,math.floor(expected)+(rng.random()<expected%1))
    if not road_lines: return
    midpoint=Point((a[0]+b[0])/2,(a[1]+b[1])/2)
    distance=min(line.distance(midpoint) for line,_ in road_lines)
    for _ in range(count):
        for attempt in range(16):
            if distance/2<12: break
            depth=rng.uniform(12,min(30,distance/2)); at=rng.uniform(.15,.85)*length
            p=Point(a[0]+at*ux+depth*nx,a[1]+at*uy+depth*ny)
            # House half-way line is perpendicular to the ray to the nearest road.
            line,_=min(road_lines,key=lambda pair:pair[0].distance(midpoint))
            near=line.interpolate(line.project(midpoint)); vx,vy=near.x-midpoint.x,near.y-midpoint.y
            if (p.x-midpoint.x)*vx+(p.y-midpoint.y)*vy>distance*distance/2: continue
            if not region.covers(p) or len(occupied.query(p.buffer(2),predicate='intersects')): continue
            if any(line.distance(p)<width/2+4 for line,width in road_lines): continue
            if any(math.dist([p.x,p.y],t[:2])<8 for t in h['trees']): continue
            h['trees'].append([p.x,p.y,rng.uniform(18,40)]); break
