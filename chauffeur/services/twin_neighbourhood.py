"""Kept real surroundings, placed in the twin's feet without another map fetch."""
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import math
from pathlib import Path
import secrets
import struct
import tempfile
import threading
import time

from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree
from services import house_map, storage, twin_site, twin_store, twin_neighbourhood_houses as house_records

FT = 3.28084
RAW_VERSION = 3
COMPILE_VERSION = 3
RADIUS = 1100
NODATA = -32768
RAW_NODATA = -2147483648
_lock = threading.RLock()
_compile_lock = threading.Lock()
_job = None
_active = None
_cache = None
_failures = {}
_state_files = {}
_loaded = {}
_home_secrets = {}
logger = logging.getLogger(__name__)


def _hash(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def _path(name):
    return Path(storage.DB_PATH).with_name('house_neighbourhood_'+name+'.json')


def _load(path):
    try:
        stat = path.stat()
        signature = (stat.st_mtime_ns,stat.st_size,stat.st_ino)
        with _lock:
            cached = _loaded.get(str(path))
            if cached and cached[0]==signature: return cached[1]
            value = json.loads(path.read_text(encoding='utf-8'))
            value = value if isinstance(value,dict) else {}
            # Keep raw plus the state/style/woods/colours files revision polls.
            if len(_loaded)>8: _loaded.clear()
            _loaded[str(path)] = signature,value
            return value
    except (OSError,ValueError):
        return {}


def _write(path, value):
    """Unique temporary file beside its destination, then atomic replacement."""
    path.parent.mkdir(parents=True,exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,
                                         prefix=path.stem+'-',suffix='.tmp',delete=False) as stream:
            temp = Path(stream.name)
            json.dump(value,stream,separators=(',',':'),allow_nan=False)
        temp.replace(path)
        with _lock: _loaded.pop(str(path),None)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def pack_grid(origin, step, cols, rows, values):
    # Absolute elevations can exceed Int16 decimetres in mountain towns.
    # Int32 decimetres keep the expanded 223 x 223 raw DEM below 300 KB.
    values = [RAW_NODATA if v is None or not math.isfinite(v) else round(v*10) for v in values]
    return {'origin':origin,'step_m':step,'cols':cols,'rows':rows,'encoding':'i32dm',
            'heights_b64':base64.b64encode(struct.pack('<%di'%len(values),*values)).decode('ascii')}


def _sampler(grid):
    if not grid:
        return lambda x,y: None
    cols,rows = grid['cols'],grid['rows']
    values = struct.unpack('<%di'%(cols*rows),base64.b64decode(grid['heights_b64']))
    def sample(x,y):
        u,v = (x-grid['origin'][0])/grid['step_m'],(y-grid['origin'][1])/grid['step_m']
        if not (0<=u<=cols-1 and 0<=v<=rows-1): return None
        i,j = min(math.floor(u),cols-2),min(math.floor(v),rows-2)
        fu,fv = u-i,v-j
        total = 0
        for a,b,w in ((0,0,(1-fu)*(1-fv)),(1,0,fu*(1-fv)),(0,1,(1-fu)*fv),(1,1,fu*fv)):
            if not w: continue
            value = values[(j+b)*cols+i+a]
            if value == RAW_NODATA: return None
            total += value*w/10
        return total
    return sample


def project_point(point, bearing):
    e,south = point
    c,s = math.cos(math.radians(bearing)),math.sin(math.radians(bearing))
    return [(-e*c-south*s)*FT,(south*c-e*s)*FT]


def _polygons(geometry):
    if geometry.geom_type == 'Polygon': return [geometry]
    return [p for p in getattr(geometry,'geoms',[]) if p.geom_type=='Polygon']


def _buildings(raw):
    """Rejoin tile pieces by id, then remove overlapping buffer duplicates."""
    groups = {}
    for i,item in enumerate(raw.get('buildings') or []):
        try:
            poly = Polygon(item['outline']).buffer(0)
            identity = str(item.get('id') or 'unknown-'+str(i))
            group = groups.setdefault(identity,{'item':dict(item,id=identity),'pieces':[]})
            group['pieces'].append(poly)
        except (KeyError,TypeError,ValueError):
            continue
    result = []
    for group in groups.values():
        for i,p in enumerate(_polygons(unary_union(group['pieces']))):
            result.append((dict(group['item'],id=group['item']['id']+':'+str(i),
                                tone=int(_hash([group['item']['id'],list(p.exterior.coords)])[:8],16)/0xffffffff),p))
    return result


def _placement_inputs(plan):
    plan = plan or {}
    buildings = plan.get('buildings') or []
    building = next((b for b in buildings if b.get('kind')=='main_house'),None)
    if building is None:
        building = next((b for b in buildings if b.get('walls') or b.get('levels')),None)
    main = None
    if building:
        levels = building.get('levels') or []
        outline = levels[0].get('outline') if levels else None
        if not outline:
            hull = MultiPoint([p for w in building.get('walls',[]) for p in (w['from'],w['to'])]).convex_hull
            outline = list(hull.exterior.coords) if hull.geom_type=='Polygon' else []
        main = [outline,building.get('rotation') or 0,building.get('position') or [0,0]]
    return [(plan.get('site') or {}).get('lot') or [],main]


def _main_outline(plan):
    _,main = _placement_inputs(plan)
    if not main or not main[0] or len(main[0])<3: return Polygon()
    from shapely.affinity import rotate,translate
    return translate(rotate(Polygon(main[0]),main[1],origin=(0,0)),*main[2])


def _compile_key(raw,plan,bearing,source,shift,profile=None):
    from services import twin_neighbourhood_style
    profile = profile or twin_neighbourhood_style.profile(plan)
    return _hash([COMPILE_VERSION,raw['stamp'],bearing,source,_placement_inputs(plan),shift,profile['stamp']])


def placement(raw, plan, bearing, shift, buildings=None):
    plan = plan or {}
    points = (plan.get('site') or {}).get('lot') or []
    lot = Polygon(points).buffer(0) if len(points)>=3 else Polygon()
    candidates = [poly for _,poly in (buildings if buildings is not None else _buildings(raw)) if poly.covers(Point(0,0))]
    anchor = min(candidates,key=lambda p:p.area).centroid if candidates else Point(0,0)
    target = lot.centroid if not lot.is_empty else Point(0,0)
    if candidates:
        main = _main_outline(plan)
        if not main.is_empty: target = main.centroid
    ax,ay = project_point([anchor.x,anchor.y],bearing)
    tx,ty = target.x,target.y
    def project(point):
        x,y = project_point(point,bearing)
        return [x-ax+tx+shift[0],y-ay+ty+shift[1]]
    return project,anchor,target,lot


def compile_neighbourhood(raw, plan, bearing, source, shift, profile=None):
    from services import twin_neighbourhood_style
    started = time.perf_counter()
    profile = profile or twin_neighbourhood_style.profile(plan)
    timing = {'roof_s':0}
    buildings = _buildings(raw)
    project,anchor,target,lot = placement(raw,plan,bearing,shift,buildings)
    main = _main_outline(plan)
    covering = [p for _,p in buildings if p.covers(Point(0,0))]
    anchor_polygon = min(covering,key=lambda p:p.area) if covering else None
    region = target.buffer(RADIUS,quad_segs=128)
    missing = set(raw.get('missing') or [])
    if not raw.get('buildings'): missing.add('footprints')
    if not raw.get('terrain'): missing.add('land_cover')
    roads = []
    widths = {'street':26,'street_limited':26,'tertiary':30,'secondary':36,'primary':40}
    for i,road in enumerate(raw.get('roads') or []):
        cls = road.get('class')
        if cls not in widths or len(road.get('points',[]))<2: continue
        shape = LineString([project(p) for p in road['points']]).intersection(region)
        for j,line in enumerate([shape] if shape.geom_type=='LineString' else getattr(shape,'geoms',[])):
            if line.geom_type=='LineString' and len(line.coords)>=2:
                roads.append({'id':str(road.get('id',i))+':'+str(i)+':'+str(j),'cls':cls,'width_ft':widths[cls],
                              'points':[[round(x,3),round(y,3)] for x,y in line.coords]})
    candidates = [(item,p) for item,p in buildings
                  if item.get('type','building') in house_map._HOUSE_TYPES and 30<=p.area<=1200]
    tree = STRtree([p for _,p in candidates])
    kept, houses, donors, occupied = set(),[],[],[]
    places = {}
    ax,ay = project_point([anchor.x,anchor.y],bearing)
    c,s = math.cos(math.radians(bearing)),math.sin(math.radians(bearing))
    def map_place(poly):
        x = (poly.centroid.x-target.x-shift[0]+ax)/FT
        y = (poly.centroid.y-target.y-shift[1]+ay)/FT
        return (-c*x-s*y,-s*x+c*y,poly.area/(FT*FT))
    def emit(item,polygon,estimated=False,front_road=None):
        if polygon.is_empty or main.covers(polygon.centroid) or lot.covers(polygon.centroid) or (not lot.is_empty and polygon.intersection(lot).area>=.3*polygon.area): return
        height = item.get('height')
        mapped = type(height) in (int,float) and math.isfinite(height) and height>0
        original = _polygons(polygon)
        polygon = polygon.intersection(region).simplify(.49,preserve_topology=True)
        for part,poly in enumerate(_polygons(polygon)):
            if poly.area<1: continue
            identity = str(item['id'])+':'+str(part)
            source_poly = original[0] if len(original)==1 else max(original,key=lambda p:p.intersection(poly).area)
            places[identity] = map_place(source_poly)
            houses.append(house_records.record(identity,poly,height*FT if mapped else None,
                                                estimated,profile,road_lines,timing,front_road))
    road_lines = [(LineString(road['points']),road['width_ft']) for road in roads]
    # Every source building reserves space for address estimates, including shops.
    for item,p in buildings:
        occupied.append(Polygon([project(q) for q in p.exterior.coords]))
    for i,(item,p) in enumerate(candidates):
        if any(j in kept and p.intersection(candidates[j][1]).area>.7*min(p.area,candidates[j][1].area) for j in tree.query(p)): continue
        kept.add(i)
        poly = Polygon([project(q) for q in p.exterior.coords])
        rect = poly.minimum_rotated_rectangle
        coords = list(rect.exterior.coords)
        lengths = sorted(math.dist(a,b) for a,b in zip(coords,coords[1:]))
        donors.append((poly.centroid,lengths[0],lengths[-1]))
        if anchor_polygon is not None and p.equals(anchor_polygon): continue
        emit(item,poly)
    # Same local evidence, street distance and collision rules as address_lots,
    # in physical feet rather than its illustrative scene units.
    road_segments = [(a,b) for road in roads for a,b in zip(road['points'],road['points'][1:])]
    reserved = STRtree(occupied)
    estimates = []
    water = []
    cover = []
    grouped = {}
    for feature in raw.get('terrain') or []:
        if feature.get('kind') not in ('grass','park','scrub','crop','wood','water'): continue
        rings = [[project(p) for p in ring] for ring in feature.get('rings',[])]
        if not rings: continue
        poly = Polygon(rings[0],rings[1:]).buffer(0).intersection(region).difference(lot)
        grouped.setdefault(feature['kind'],[]).append(poly)
    for kind,polys in grouped.items():
        for p in _polygons(unary_union(polys).simplify(.49,preserve_topology=True)):
            if kind=='water': water.append(p)
            cover.append({'kind':kind,'rings':[[[round(x,3),round(y,3)] for x,y in ring.coords]
                          for ring in [p.exterior,*p.interiors]]})
    street = unary_union([LineString([a,b]).buffer(2.5*FT) for a,b in road_segments])
    from statistics import median
    for i,source_point in enumerate(sorted(set(tuple(p) for p in raw.get('addresses') or []))):
        point = project(source_point)
        p = Point(point)
        if not region.covers(p) or not road_segments or len(reserved.query(p.buffer(2*FT),predicate='intersects')): continue
        local = sorted((d for d in donors if d[0].distance(p)<80*FT),key=lambda d:d[0].distance(p))[:5]
        if not local: continue
        distance,front,segment = min((*house_map.closest(point,a,b),index) for index,(a,b) in enumerate(road_segments))
        if not 4*FT<=distance<=70*FT: continue
        w,d = median(v[1] for v in local),median(v[2] for v in local)
        angle = math.atan2(front[0]-p.x,front[1]-p.y)
        c,s = math.cos(angle),math.sin(angle)
        for scale in (1,.85,.7):
            poly = Polygon([(p.x+u*c+v*s,p.y-u*s+v*c) for u,v in
                            ((-w*scale/2,-d*scale/2),(w*scale/2,-d*scale/2),(w*scale/2,d*scale/2),(-w*scale/2,d*scale/2))])
            if poly.intersects(street) or len(reserved.query(poly,predicate='intersects')) or any(poly.intersects(q) for q in estimates+water): continue
            estimates.append(poly)
            emit({'id':'estimate-'+str(i)},poly,True,LineString(road_segments[segment]))
            break
    ground = None
    if raw.get('dem'):
        at = _sampler(raw['dem'])
        datum = at(anchor.x,anchor.y)
        if datum is not None:
            half,step = math.ceil(RADIUS/12)*12,12
            size = int(half*2/step)+1
            origin = [target.x-half,target.y-half]
            tx,ty = target.x,target.y
            ax,ay = project_point([anchor.x,anchor.y],bearing)
            c,s = math.cos(math.radians(bearing)),math.sin(math.radians(bearing))
            values = []
            for row in range(size):
                for col in range(size):
                    x = (origin[0]+col*step-tx-shift[0]+ax)/FT
                    y = (origin[1]+row*step-ty-shift[1]+ay)/FT
                    height = at(-c*x-s*y,-s*x+c*y)
                    if height is None and math.hypot(origin[0]+col*step-tx,origin[1]+row*step-ty)<=RADIUS:
                        missing.add('elevation')
                    values.append(NODATA if height is None else max(-32767,min(32767,round((height-datum)*FT*10))))
            ground = {'origin':origin,'step_ft':step,'cols':size,'rows':size,
                      'heights_b64':base64.b64encode(struct.pack('<%dh'%len(values),*values)).decode('ascii')}
    if ground is None: missing.add('elevation')
    planting_index = STRtree(occupied+estimates+[Polygon(h['outline']) for h in houses])
    valid=[]; dropped=0
    for house in houses:
        house_records.planting(house,profile,road_lines,planting_index,region)
        if house_records.problems(house): dropped+=1
        else: valid.append(house)
    elapsed = time.perf_counter()-started
    logger.info('Neighbourhood v2: %d houses, %d dropped; compile %.4fs, blocks/derive %.4fs (%.1f%%)',
                len(valid),dropped,elapsed,timing['roof_s'],100*timing['roof_s']/max(elapsed,1e-9))
    stamp = _compile_key(raw,plan,bearing,source,shift,profile)
    return {'status':'ready','version':2,'stamp':stamp,'fetched_at':raw['fetched_at'],
            'missing':sorted(missing),'radius_ft':RADIUS,
            'frame':{'bearing_deg':bearing,'bearing_source':source,
                     'anchor':'footprint' if covering else 'geocode','shift_ft':list(shift)},
            '_places':{h['id']:places[h['id']] for h in valid},
            'ground':ground,'roads':roads,'houses':valid,'cover':cover,
            'style':{'name':profile['style'],'source':profile['source'],'stamp':profile['stamp']}}


def _context():
    home,token,key = house_map.lookup_context()
    if not home: return home,token,None,'Set a home address to load surroundings.'
    if not token: return home,token,None,'Add a map key to load surroundings.'
    if key is None: return home,token,None,'Maps are disabled.'
    return home,token,_hash([key,RAW_VERSION]),None


def _home_secret():
    # Only the database holds the random key; kept map files cannot test addresses.
    path = str(storage.DB_PATH)
    if path in _home_secrets: return _home_secrets[path]
    with storage.db_lock:
        if path not in _home_secrets:
            secret = storage.get_app_state('twin_neighbourhood_home_secret')
            if not secret:
                secret = secrets.token_hex(32)
                storage.set_app_state('twin_neighbourhood_home_secret',secret)
            _home_secrets[path] = bytes.fromhex(secret)
        return _home_secrets[path]


def _feature_id(identity, index):
    if not identity: return 'unknown-'+str(index)
    return hmac.new(_home_secret(),str(identity).encode('utf-8'),hashlib.sha256).hexdigest()[:16]


def _home_key(home):
    if not home: return None
    return hmac.new(_home_secret(),home.encode('utf-8'),hashlib.sha256).hexdigest()


def _state(key,home):
    path = str(_path('state'))
    saved = _load(_path('state'))
    file_key = saved.get('key')
    if path in _state_files and _state_files[path]!=file_key:
        for identity in list(_failures):
            if identity[0]==path: _failures.pop(identity,None)
    _state_files[path] = file_key
    home_key = _home_key(home)
    saved = _failures.get((path,key)) or saved
    matches_home = saved.get('home_key')==home_key
    shift = saved.get('shift_ft',[0,0]) if matches_home else [0,0]
    state = dict(saved) if saved.get('key')==key else {'key':key}
    state.update(home_key=home_key,shift_ft=shift)
    return state


def _merge_refresh(data,old):
    """A partial same-frame fetch fills gaps without throwing away kept pieces."""
    if not old: return data
    if not any(data.get(p) for p in ('roads','buildings','addresses','terrain','dem')): return old
    missing = set(data.get('missing') or [])
    for piece,fields in (('footprints',('buildings','addresses')),('land_cover',('terrain',))):
        if piece not in missing: continue
        for field in fields:
            data[field] = list({_hash(item):item for item in (old.get(field) or [])+(data.get(field) or [])}.values())
        if piece not in (old.get('missing') or []) and old.get(fields[0]): missing.discard(piece)
    if 'elevation' in missing and old.get('dem'):
        if not data.get('dem'): data['dem'] = old['dem']
        else:
            grid = data['dem']; new_at,old_at = _sampler(grid),_sampler(old['dem'])
            values = []
            for row in range(grid['rows']):
                for col in range(grid['cols']):
                    x,y = grid['origin'][0]+col*grid['step_m'],grid['origin'][1]+row*grid['step_m']
                    value = new_at(x,y)
                    values.append(old_at(x,y) if value is None else value)
            data['dem'] = pack_grid(grid['origin'],grid['step_m'],grid['cols'],grid['rows'],values)
        grid = data['dem']
        values = struct.unpack('<%di'%(grid['cols']*grid['rows']),base64.b64decode(grid['heights_b64']))
        if RAW_NODATA not in values: missing.discard('elevation')
    data['missing'] = sorted(missing)
    return data


def _compiled(raw,plan,bearing,source,shift):
    global _cache
    from services import twin_neighbourhood_style
    # Serialise misses independently of fetch/state writes. Recheck after waiting.
    with _compile_lock:
        profile = twin_neighbourhood_style.profile(plan,persist=True)
        cache_key = _compile_key(raw,plan,bearing,source,shift,profile)
        with _lock:
            if _cache and _cache[0]==cache_key: return _cache[1]
        result = compile_neighbourhood(raw,plan,bearing,source,shift,profile)
        with _lock: _cache = cache_key,result
        return result


def _exact(home):
    cached = storage.get_cached_geocode(house_map.maps.extract_street_address(home))
    return not cached or cached.get('precision','exact')=='exact'


def _start(home,token,key):
    """Caller holds _lock; only one worker, even across map identity changes."""
    global _job,_active
    if _job and _job.is_alive(): return False
    identity = (str(_path('raw')),key)
    raw_path,state_path = _path('raw'),_path('state')
    _active = identity
    def run():
        global _active
        status,reason = None,None
        refresh_missing = []
        try:
            coords = house_map.maps.geocode_address(home)
            if not coords or not _exact(home):
                status,reason = 'none','The home address needs an exact map match.'
            elif not all(type(v) in (int,float) and math.isfinite(v) for v in coords) or not (abs(coords[0])<80 and abs(coords[1])<=180):
                status,reason = 'none','The home address has no supported map location.'
            else:
                data = house_map.fetch_raw(*coords,token)
                refresh_missing = list(data.get('missing') or [])
                # Only local feature fields cross the persistence boundary.
                data = {name:data.get(name) for name in ('roads','buildings','addresses','terrain','dem','missing')}
                fetched_at = datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
                data.update(key=key,raw_version=RAW_VERSION,fetched_at=fetched_at)
                warm = False
                current_home,_,current_key,_ = _context()
                with _lock:
                    if current_key==key and _path('raw')==raw_path:
                        old = _load(raw_path)
                        if old.get('key')!=key or old.get('raw_version')!=RAW_VERSION: old = {}
                        data = _merge_refresh(data,old)
                        if data is not old:
                            data['stamp'] = _hash(data)
                            _write(raw_path,data)
                        state = _state(key,current_home)
                        state.update(raw_stamp=data['stamp'],last_refresh={'at':fetched_at,'missing':refresh_missing})
                        _write(state_path,state)
                        warm = True
                if warm:
                    try:
                        site = twin_site.site()
                        _compiled(data,twin_store.published(),site['front_bearing_deg'],site['front_bearing_source'],state['shift_ft'])
                    except Exception as exc:
                        # No provider request runs here; the next GET can compile again.
                        logger.warning('%s: %s',type(exc).__name__,exc)
        except Exception:
            status,reason = 'unavailable','The map could not be fetched. Try Refresh map later.'
        finally:
            current_home,_,current_key,_ = _context()
            with _lock:
                if current_key==key and _path('state')==state_path:
                    state = _state(key,current_home)
                    state.update(attempted_at=time.time(),status=status,reason=reason)
                    try:
                        _write(state_path,state)
                        _failures.pop((str(state_path),key),None)
                    except OSError: _failures[(str(state_path),key)] = state
                _active = None
            twin_store.notify_change()
    _job = threading.Thread(target=run,name='twin-neighbourhood',daemon=True)
    _job.start()
    return True


def refresh():
    home,token,key,reason = _context()
    with _lock:
        if _job and _job.is_alive(): raise RuntimeError('The map is already being fetched.')
        if reason: return {'status':'none','reason':reason}
        _start(home,token,key)
    twin_store.notify_change()
    return {'status':'fetching','reason':'Fetching the neighbourhood map.'}


def read(*, draft=False):
    from services import twin_neighbourhood_style
    return {**_read(draft=draft), 'woods_mix': twin_neighbourhood_style.woods_mix()}


def _read(*, draft=False, _private=False):
    home,token,key,reason = _context()
    if reason: return {'status':'none','reason':reason}
    if not _exact(home): return {'status':'none','reason':'The home address needs an exact map match.'}
    started = False
    with _lock:
        raw = _load(_path('raw'))
        state = _state(key,home)
        running = bool(_job and _job.is_alive() and _active == (str(_path('raw')),key))
        if raw.get('key')!=key or raw.get('raw_version')!=RAW_VERSION: raw = {}
        if not raw:
            if _job and _job.is_alive(): return {'status':'fetching','reason':'Fetching the neighbourhood map.'}
            if state.get('status') and time.time()-state.get('attempted_at',0)<3600:
                return {'status':state['status'],'reason':state['reason']}
            started = _start(home,token,key)
    if started:
        twin_store.notify_change()
        return {'status':'fetching','reason':'Fetching the neighbourhood map.'}
    plan,site = (twin_store.current() if draft else twin_store.published()),twin_site.site()
    bearing,source = site['front_bearing_deg'],site['front_bearing_source']
    shift = state.get('shift_ft',[0,0])
    attempted = state.get('attempted_at')
    at = datetime.fromtimestamp(attempted,timezone.utc).isoformat().replace('+00:00','Z') if attempted is not None else None
    newer = attempted is not None and attempted > datetime.fromisoformat(raw['fetched_at'].replace('Z','+00:00')).timestamp()
    refresh = {'running':running,
               'error':state.get('reason') if newer and state.get('status') not in (None,'ok') else None,
               'at':at}
    # Refresh is volatile state; the compiled placement and its nested data stay
    # shared and untouched across reads, including while the worker is running.
    from services import twin_neighbourhood_style
    compiled = _compiled(raw,plan,bearing,source,shift)
    if _private: return compiled
    style = twin_neighbourhood_style.read(draft=draft)
    from services import twin_neighbourhood_colours
    public = {k:v for k,v in compiled.items() if not k.startswith('_')}
    return {**public,'house_colours':twin_neighbourhood_colours.read(compiled,_home_key(home)),
            'refresh':refresh,'mix':style['mix'],'mix_source':style['mix_source']}


def save_shift(body):
    if not isinstance(body,dict) or set(body)!={'shift_ft'}:
        raise ValueError('Give two shift distances in feet.')
    shift = body['shift_ft']
    if not isinstance(shift,list) or len(shift)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>200 for v in shift):
        raise ValueError('Each shift must be between -200 and 200 feet.')
    home,_,key,_ = _context()
    if key is None: raise RuntimeError('There is no map to shift yet.')
    with _lock:
        state = _state(key,home)
        state['shift_ft'] = list(shift)
        _write(_path('state'),state)
        _failures.pop((str(_path('state')),key),None)
    twin_store.notify_change()
    return {'shift_ft':list(shift)}


def revision():
    """No network, plan reads or fetches from the existing revision poll."""
    from services import twin_neighbourhood_colours, twin_street_houses
    colour_stamp = twin_neighbourhood_colours.revision()
    home,_,key,_ = _context()
    with _lock:
        state = _state(key,home)
        raw_stamp = state.get('raw_stamp')
        if raw_stamp is None:
            raw = _load(_path('raw'))
            raw_stamp = raw.get('stamp') if raw.get('key')==key else None
        return _hash([twin_street_houses.revision(),colour_stamp,_load(_path('woods')),key,raw_stamp,_load(_path('style')).get('stamp'),
                      state.get('shift_ft',[0,0]),state.get('attempted_at'),state.get('status'),_active])[:20]
