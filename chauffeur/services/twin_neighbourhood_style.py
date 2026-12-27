"""A kept, metered architectural profile; plan edits never rewrite it."""
import hashlib
import json
import logging
import math
from pathlib import Path
import re
import threading

from services import model_pools, storage, twin_cost, twin_library, twin_store

PROMPT = """You are an architectural style analyst. Describe what is typical of
a neighbourhood this house belongs in, not a copy of this house. Use the labelled
household photos and house-only renders, grounded by the supplied plan numbers.
Return JSON only with these fields (all distances in feet):
{"style":"architectural style, at most 40 characters",
"mix":[{"kit":"<id>","weight":0.5}],
"storeys":{"1":0.5,"1.5":0.2,"2":0.3},
"roof":{"gable":0.5,"hip":0.2,"cross":0.3},"pitch":[3,14],
"overhang_ft":1.5,"plate_ft":9,
"cladding":[{"material":"allowed wall id","weight":1}],
"wall_colours":["#c8c0b0","#dedbd3","#b5b0a6"],"trim_colour":"#f4f3ef",
"roof_colours":["#383532","#514a43"],"roof_materials":["allowed roof id"],
"window":{"width_ft":3,"height_ft":4.5,"spacing_ft":8,"grids":false},
"garage":"front","stoop":0.5,"shrubs":0.5,"front_trees":1}
Choose 1 to 5 kits that fit the neighbourhood this house belongs in, using
only ids from Allowed kits, with non-negative weights.
Weights must be non-negative. Pitch is x/12 in 3..14; overhang 0.5..3;
plate 7.5..12; window width 2..6, height 3..7, spacing 4..16.
Choose only from the supplied wall and roof material lists, 1..3 cladding and
1..2 roof materials. Supply 3..5 wall colours and 2..3 roof colours, six-digit
hex only. Garage is front, side or none. Stoop and shrubs are probabilities
in 0..1; front_trees is an expected count in 0..2. Cross means a gable main
block with a gable wing on L/T outlines. Never return personal details,
addresses, coordinates, image data or credentials.
"""
_LOCK = threading.Lock()
_job = None
logger = logging.getLogger(__name__)
_WALL = {'wall','walls','wall_material','siding','interior_wall','base','porch_brick'}
_ROOF = {'roof','roofs','roof_material'}
_FIELDS = {'style','storeys','roof','pitch','overhang_ft','plate_ft','cladding',
           'wall_colours','trim_colour','roof_colours','roof_materials','window',
           'garage','stoop','shrubs','front_trees','mix'}
_REQUIRED = _FIELDS - {'mix'}  # Profiles kept before kit mixes remain valid.
_KIT_DIR = Path(__file__).resolve().parents[1] / 'static/twin/neighbourhood/kits'
_catalogue_cache = None
_catalogue_lock = threading.Lock()
_kit_warnings = set()


def kit_catalogue():
    """Public kit metadata, cached until the index or one of its files changes."""
    global _catalogue_cache
    def mtime(path):
        try:
            stat = path.stat()
            return (stat.st_mtime_ns,stat.st_size)
        except OSError: return None
    def warn(identity):
        if identity not in _kit_warnings:
            _kit_warnings.add(identity)
            logger.warning('Skipping invalid or missing neighbourhood kit: %s',identity)
    with _catalogue_lock:
        index = _KIT_DIR / 'index.json'
        if _catalogue_cache:
            previous = _catalogue_cache[0]
            key = (mtime(index),tuple((v,mtime(_KIT_DIR / (v+'.json'))) for v,_ in previous[1]))
            if key==previous: return [dict(row) for row in _catalogue_cache[1]]
        try:
            data = json.loads(index.read_text(encoding='utf-8'))
            if data.get('version')!=1 or not isinstance(data.get('kits'),list): raise ValueError()
            ids = data['kits']
        except (OSError,ValueError,AttributeError):
            warn('index'); return []
        if any(not isinstance(v,str) or not re.fullmatch(r'[a-z0-9_-]{1,48}',v) for v in ids): warn('index entries')
        ids = [v for v in ids if isinstance(v,str) and re.fullmatch(r'[a-z0-9_-]{1,48}',v)]
        key = (mtime(index),tuple((v,mtime(_KIT_DIR / (v+'.json'))) for v in ids))
        if _catalogue_cache and _catalogue_cache[0]==key:
            return [dict(row) for row in _catalogue_cache[1]]
        rows = []; seen = set()
        for identity in ids:
            try:
                kit = json.loads((_KIT_DIR / (identity+'.json')).read_text(encoding='utf-8'))
                source = kit['source']
                if (kit['id']!=identity or kit.get('version') not in (1,2) or identity in seen
                        or not isinstance(kit['name'],str) or not kit['name'].strip()
                        or not all(isinstance(source[k],str) for k in ('era','notes'))): raise ValueError()
                rows.append({'id':identity,'name':kit['name'],'era':source['era'],'notes':source['notes']})
                seen.add(identity)
            except (OSError,ValueError,KeyError,TypeError,AttributeError): warn(identity)
        _catalogue_cache = (key,rows)
        return [dict(row) for row in rows]


def _normalise_mix(rows):
    if not rows: return []
    scale = max(r['weight'] for r in rows)
    total = sum(r['weight']/scale for r in rows)
    result = [{'kit':r['kit'],'weight':max(.001,round((r['weight']/scale)/total,3))} for r in rows]
    result[-1]['weight'] = round(1-sum(r['weight'] for r in result[:-1]),3)
    # Keep every chosen kit, borrowing any rounding shortfall from the largest.
    if result[-1]['weight']<.001:
        largest = max(result[:-1],key=lambda r:r['weight'])
        largest['weight'] = round(largest['weight']+result[-1]['weight']-.001,3)
        result[-1]['weight'] = .001
    return result


def validate_mix(value, maximum=5, allowed=None):
    if allowed is None: allowed = {r['id'] for r in kit_catalogue()}
    seen = set(); rows = []
    for row in value if isinstance(value,list) else []:
        if not isinstance(row,dict): continue
        identity,weight = row.get('kit'),row.get('weight')
        if (not isinstance(identity,str) or identity not in allowed or identity in seen
                or type(weight) not in (int,float)): continue
        try: weight = float(weight)
        except (OverflowError,ValueError): continue
        if not math.isfinite(weight) or weight<=0: continue
        seen.add(identity); rows.append({'kit':identity,'weight':weight})
        if len(rows)>=maximum: break
    return _normalise_mix(rows)


def _plan_shape(plan):
    main = _main(plan)
    levels = [lv for lv in main.get('levels',[]) if lv.get('state')!='ghost']
    sections = (main.get('roof') or {}).get('sections') or []
    storeys = min(2,max(1,len(levels)-.5*sum(bool(lv.get('half')) for lv in levels)))
    roof = 'hip' if sections and all(s.get('kind')=='hip' for s in sections) else 'cross' if len(sections)>1 else 'gable'
    return main,levels,sections,storeys,roof


def plan_mix(plan, allowed=None):
    from shapely.geometry import Polygon
    main,levels,_,storeys,roof = _plan_shape(plan)
    level = min((lv for lv in levels if lv.get('elevation',-1)>=0),
                key=lambda lv:lv['elevation'],default=next(iter(levels),{}))
    outline = level.get('outline') or []
    area = Polygon(outline).area if len(outline)>=3 else 0
    if storeys==1:
        ids,weights = (('ranch','minimal_traditional','mid_century'),(.5,.25,.25)) if roof=='hip' else (
            (('minimal_traditional','bungalow','ranch'),(.4,.3,.3)) if area<1400 else
            (('ranch','contemporary_farmhouse','raised_ranch'),(.5,.25,.25)))
    elif storeys==1.5: ids,weights = ('cape_cod','bungalow','craftsman'),(.4,.3,.3)
    elif roof=='hip': ids,weights = ('foursquare','prairie','colonial'),(.4,.3,.3)
    else: ids,weights = ('colonial','neo_traditional','farmhouse'),(.4,.3,.3)
    rows = [{'kit':k,'weight':w} for k,w in zip(ids,weights)]
    if any(o.get('kind') in ('garage','garage_door') for o in main.get('openings',[])):
        min(rows,key=lambda r:r['weight'])['kit'] = 'suburban_garage' if storeys==1 else 'suburban_1990s'
    if allowed is None: allowed = [r['id'] for r in kit_catalogue()]
    return _normalise_mix([r for r in rows if r['kit'] in allowed] or [{'kit':k,'weight':1} for k in allowed])


def _number(value, lo, hi, default):
    return max(lo,min(hi,float(value))) if type(value) in (int,float) and math.isfinite(value) else default


def _colour(value, default):
    return value.lower() if isinstance(value,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',value) else default


def _stamp(profile):
    profile.pop('stamp',None)
    profile['stamp'] = hashlib.sha256(json.dumps(profile,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    return profile


def _main(plan):
    buildings = (plan or {}).get('buildings') or []
    return next((b for b in buildings if b.get('kind')=='main_house'),next(iter(buildings),{}))


def _weights(value, keys, fallback):
    value = value if isinstance(value,dict) else {}
    result = {k:_number(value.get(k),0,1e6,0) for k in keys}
    total = sum(result.values())
    return {k:v/total for k,v in result.items()} if total else dict(fallback)


def _palette(values, fallback, minimum, maximum):
    result = [_colour(v,None) for v in values] if isinstance(values,list) else []
    result = list(dict.fromkeys(v for v in result if v))[:maximum]
    for colour in fallback:
        if len(result)>=minimum: break
        if colour not in result: result.append(colour)
    while len(result)<minimum: result.append(fallback[0])
    return result


def plan_profile(plan, reason=None, *, allowed=None):
    """Build a fallback from this plan snapshot and the public kit catalogue."""
    plan = plan or {}; main,levels,sections,storeys,roof = _plan_shape(plan)
    pitches = [_number(s.get('pitch'),3,14,6) for s in sections if s.get('pitch') is not None]
    overhangs = [_number(s.get('overhang'),.5,3,1) for s in sections if s.get('overhang') is not None]
    plates = [_number(lv.get('ceiling'),7.5,12,9) for lv in levels]
    count = '1.5' if storeys==1.5 else str(int(storeys))
    materials = {**(plan.get('materials') or {}),**(main.get('materials') or {})}
    kit = twin_library.kit('modern_farmhouse')['materials']
    def slots(roles, default):
        choices = [v for k,v in materials.items() if k in roles and isinstance(v,dict) and isinstance(v.get('id'),str) and v['id']]
        return choices or [{'id':kit[default]['asset'],'color':kit[default]['color']}]
    walls,roofs = slots(_WALL,'siding'),slots(_ROOF,'roof')
    roof_mix = {k:0 for k in ('gable','hip','cross')}
    roof_mix[roof] = 1
    windows = [o for o in main.get('openings',[]) if o.get('kind')=='window']
    window = windows[0] if windows else {}
    head,sill = window.get('head',4.5),window.get('sill',0)
    height = head-sill if type(head) in (int,float) and type(sill) in (int,float) else 4.5
    p = {'style':'plan','mix':plan_mix(plan,allowed=allowed),'storeys':{k:float(k==count) for k in ('1','1.5','2')},
         'roof':roof_mix,'pitch':[min(pitches,default=6),max(pitches,default=6)],
         'overhang_ft':sum(overhangs)/len(overhangs) if overhangs else 1,
         'plate_ft':sum(plates)/len(plates) if plates else 9,
         'cladding':[{'material':v['id'],'weight':1/len(walls[:3])} for v in walls[:3]],
         'wall_colours':_palette([v.get('color') for v in walls],['#c3c6c2','#dedbd3','#b5b0a6'],3,5),
         'trim_colour':_colour((materials.get('trim') or {}).get('color'),'#f4f3ef'),
         'roof_colours':_palette([v.get('color') for v in roofs],['#3a2e27','#514a43'],2,3),
         'roof_materials':list(dict.fromkeys(v['id'] for v in roofs))[:2],
         'window':{'width_ft':_number(window.get('width'),2,6,3),'height_ft':_number(height,3,7,4.5),
                   'spacing_ft':8,'grids':False},
         'garage':'front' if any(o.get('kind') in ('garage','garage_door') for o in main.get('openings',[])) else 'none',
         'stoop':.5,'shrubs':.5,'front_trees':1,'source':'plan','reason':reason}
    return _stamp(p)


def material_lists(plan):
    """Catalogue rows currently carry no roles; resolve kit roles to their assets.

    Explicit roles on future rows are honoured. The plan's wall/roof choices
    remain allowed even when their library asset has been archived.
    """
    rows = twin_library.material_choices()
    kit = twin_library.kit('modern_farmhouse')['materials']
    result = {}
    main = _main(plan)
    slots = {**((plan or {}).get('materials') or {}),**(main.get('materials') or {})}
    for name,roles in (('walls',_WALL),('roofs',_ROOF)):
        ids = {v['asset'] for k,v in kit.items() if k in roles}
        values = {}
        for row in rows:
            role = row.get('roles',row.get('role',[]))
            role = [role] if isinstance(role,str) else role
            if row['id'] in ids or roles.intersection(role or []):
                values[row['id']] = {k:row.get(k) for k in ('id','name','color')}
        for key,value in slots.items():
            if key in roles and isinstance(value,dict) and isinstance(value.get('id'),str) and value['id']:
                values[value['id']] = {'id':value['id'],'name':value['id'],'color':_colour(value.get('color'),'#b8b0a4')}
        result[name] = list(values.values())
    return result


def profile_schema(answer, plan):
    """Whitelist the complete answer, clamp fields, and stamp canonical content."""
    if not isinstance(answer,dict) or 'error' in answer or not _REQUIRED.issubset(answer) or not isinstance(answer['style'],str) or not answer['style'].strip():
        raise ValueError('The style answer was incomplete.')
    fallback = plan_profile(plan); lists = material_lists(plan)
    label = ' '.join(re.sub(r"[^A-Za-z0-9 &'/-]",' ',answer['style']).split())[:40].strip()
    if not label: raise ValueError('The style answer had no usable name.')
    p = {'style':label, 'source':'vision','reason':None,'mix':validate_mix(answer.get('mix')) or fallback['mix']}
    p['storeys'] = _weights(answer['storeys'],('1','1.5','2'),fallback['storeys'])
    p['roof'] = _weights(answer['roof'],('gable','hip','cross'),fallback['roof'])
    pitch = answer['pitch']
    p['pitch'] = sorted(_number(v,3,14,6) for v in pitch) if isinstance(pitch,list) and len(pitch)==2 else fallback['pitch']
    for key,lo,hi in (('overhang_ft',.5,3),('plate_ft',7.5,12),('stoop',0,1),('shrubs',0,1),('front_trees',0,2)):
        p[key] = _number(answer[key],lo,hi,fallback[key])
    allowed = {v['id'] for v in lists['walls']}
    cladding = {}
    for row in answer['cladding'] if isinstance(answer['cladding'],list) else []:
        if isinstance(row,dict) and isinstance(row.get('material'),str) and row['material'] in allowed:
            cladding[row['material']] = _number(row.get('weight'),0,1e6,0)
    cladding = dict(list(cladding.items())[:3]); total = sum(cladding.values())
    p['cladding'] = ([{'material':k,'weight':v/total if total else 1/len(cladding)} for k,v in cladding.items()]
                     if cladding else fallback['cladding'])
    for name,minimum,maximum in (('wall_colours',3,5),('roof_colours',2,3)):
        p[name] = _palette(answer[name],fallback[name],minimum,maximum)
    p['trim_colour'] = _colour(answer['trim_colour'],fallback['trim_colour'])
    allowed = {v['id'] for v in lists['roofs']}
    p['roof_materials'] = list(dict.fromkeys(v for v in answer['roof_materials'] if isinstance(v,str) and v in allowed))[:2] if isinstance(answer['roof_materials'],list) else []
    p['roof_materials'] = p['roof_materials'] or fallback['roof_materials']
    window = answer['window'] if isinstance(answer['window'],dict) else {}
    p['window'] = {k:_number(window.get(k),lo,hi,fallback['window'][k]) for k,lo,hi in
                   (('width_ft',2,6),('height_ft',3,7),('spacing_ft',4,16))}
    p['window']['grids'] = window.get('grids') if type(window.get('grids')) is bool else False
    p['garage'] = answer['garage'] if answer['garage'] in ('front','side','none') else fallback['garage']
    return _stamp(p)


def _valid(saved):
    return bool(_REQUIRED.issubset(saved) and saved.get('stamp') and saved.get('source') in ('vision','plan'))


def profile(plan, persist=False):
    from services import twin_neighbourhood as tn
    with tn._lock:
        saved = dict(tn._load(tn._path('style')))
        if _valid(saved): return {k:v for k,v in saved.items() if k!='hand_mix'}
        if not persist: return plan_profile(plan)
        saved = plan_profile(plan,'Not read yet')
        saved['pending'] = True
        previous = dict(tn._load(tn._path('style')))
        tn._write(tn._path('style'),{**_stamp(saved),**({'hand_mix':previous['hand_mix']} if 'hand_mix' in previous else {})})
        return saved


def read(*, draft=False):
    from services import twin_neighbourhood as tn
    with tn._lock: saved = dict(tn._load(tn._path('style')))
    valid = _valid(saved)
    allowed = [r['id'] for r in kit_catalogue()]
    plan = twin_store.current() if draft else twin_store.published()
    p = {k:v for k,v in saved.items() if k!='hand_mix'} if valid else plan_profile(plan,allowed=allowed)
    stored_mix = validate_mix(p.get('mix'),len(allowed) if p['source']=='plan' else 5,allowed=allowed)
    read_mix = stored_mix or plan_mix(plan,allowed=allowed)
    hand = validate_mix(saved.get('hand_mix'),8,allowed=allowed)
    source = p['source'] if stored_mix else 'plan'
    return {'profile':p,'mix':hand or read_mix,'read_mix':read_mix,'mix_source':'hand' if hand else source,'running':_LOCK.locked(),
            'kept':valid and not saved.get('pending',False)}


def save_mix(body, *, draft=False):
    from services import twin_neighbourhood as tn
    if not isinstance(body,dict) or set(body)!={'mix'}:
        raise ValueError('Give a mix of known styles, or null to use the style read.')
    mix = validate_mix(body['mix'],8) if body['mix'] is not None else None
    if mix==[]: raise ValueError('Choose at least one known style with a positive weight.')
    with tn._lock:
        saved = dict(tn._load(tn._path('style')))
        if mix is None: saved.pop('hand_mix',None)
        else: saved['hand_mix'] = mix
        tn._write(tn._path('style'),saved)
    twin_store.notify_change()
    return read(draft=draft)


WOODS_KEYS = ('oak', 'ash', 'aspen', 'pine', 'brush')


def woods_mix():
    from services import twin_neighbourhood as tn
    with tn._lock:
        return tn._load(tn._path('woods')).get('mix')


def save_woods(body, *, draft=False):
    from services import twin_neighbourhood as tn
    message = 'Give oak, ash, aspen, pine and brush whole shares from 0 to 100, with at least one tree above zero, or null for automatic.'
    if not isinstance(body, dict) or set(body) != {'mix'}:
        raise ValueError(message)
    mix = body['mix']
    if mix is not None and (not isinstance(mix, dict) or set(mix) != set(WOODS_KEYS)
            or any(type(v) is not int or not 0 <= v <= 100 for v in mix.values())
            or not any(mix[k] > 0 for k in WOODS_KEYS[:4])):
        raise ValueError(message)
    with tn._lock:
        tn._write(tn._path('woods'), {'mix': mix})
    twin_store.notify_change()
    return {'woods_mix': mix}


def validate(run, renders, cameras):
    from services.twin_director import _validate
    _validate(run,renders,cameras,None)
    if len(renders)>4: raise ValueError('Provide one to four PNG renders with matching camera labels.')


def _perform(run, renders, cameras, *, draft=False):
    from services import twin_neighbourhood as tn
    plan = twin_store.current() if draft else twin_store.published(); usage = []
    result = plan_profile(plan,'The style read could not finish; using the plan.')
    reason = 'The model cost allowance refused the style read; using the plan.'
    try:
        twin_cost.require_clear()
        reason = 'Model settings could not be read; using the plan.'
        _,key = model_pools.credentials('twin',storage.get_settings())
        if not key:
            result = plan_profile(plan,'No model key is configured; using the plan.')
        else:
            reason = 'House images could not be prepared within the image budget; using the plan.'
            photos = [s for s in reversed(twin_store.sources()) if s['kind']=='photo'][:4]
            images = [image for s in photos for image in twin_store.source_images(s['id'])]
            images.extend({'mime':'image/png','b64':v} for v in renders)
            from services.twin_director import MAX_REQUEST_B64
            if sum(len(i['b64']) for i in images)>MAX_REQUEST_B64: raise ValueError('Image budget exceeded')
            main = _main(plan)
            from shapely.geometry import Polygon
            levels = main.get('levels') or []
            outline = levels[0].get('outline',[]) if levels else []
            numbers = {'plate_heights':[lv.get('ceiling') for lv in levels],
                       'roof_pitches':[s.get('pitch') for s in (main.get('roof') or {}).get('sections',[])],
                       'overhangs':[s.get('overhang') for s in (main.get('roof') or {}).get('sections',[])],
                       'footprint_area':Polygon(outline).area if len(outline)>=3 else 0,
                       'storeys':len(levels)}
            user = ('Plan numbers: '+json.dumps(numbers)+'\nAllowed materials: '+json.dumps(material_lists(plan))
                    +'\nAllowed kits: '+json.dumps(kit_catalogue())
                    +f'\nFirst {len(images)-len(renders)} images: household photos, newest first.'
                    +'\nFollowing render labels: '+json.dumps(cameras))
            reason = 'The style model call failed; using the plan.'
            answer = model_pools.call_pool_json('twin',key,PROMPT,user,images=images,strict_json=True,
                        max_models=1,thinking_level='low',timeout_s=180,usage=usage)
            reason = 'The style model returned an invalid answer; using the plan.'
            result = profile_schema(answer,plan)
    except Exception:
        # Provider/cost exceptions can contain credentials or URLs. Keep a fixed reason.
        result = plan_profile(plan,reason)
    finally:
        try: twin_cost.record('neighbourhood-style',usage,run)
        except Exception: pass
    with tn._lock:
        saved = dict(tn._load(tn._path('style')))
        tn._write(tn._path('style'),{**result,**({'hand_mix':saved['hand_mix']} if 'hand_mix' in saved else {})})
    # Warm the same placement that read() serves, before clients see its new
    # revision. This runs on the style worker; a failed warm leaves GET's retry.
    try:
        home,_,key,reason = tn._context()
        with tn._lock:
            raw = tn._load(tn._path('raw'))
            state = tn._state(key,home) if key and not reason else {}
        if not reason and key and raw.get('key')==key and raw.get('raw_version')==tn.RAW_VERSION:
            site = tn.twin_site.site()
            tn._compiled(raw,twin_store.published(),site['front_bearing_deg'],
                         site['front_bearing_source'],state.get('shift_ft',[0,0]))
    except Exception:
        logger.warning('Neighbourhood compile warm after style read failed; the next map read can retry.')
    twin_store.notify_change()
    return result


def read_style(run, renders, cameras, *, draft=False):
    validate(run,renders,cameras)
    if not _LOCK.acquire(blocking=False): return profile(twin_store.current() if draft else twin_store.published())
    try:
        return _perform(run,renders,cameras,draft=draft)
    finally:
        _LOCK.release()


def start(run, renders, cameras, *, draft=False):
    global _job
    validate(run,renders,cameras)
    if not _LOCK.acquire(blocking=False): raise RuntimeError('A style read is already running.')
    def work():
        try: _perform(run,renders,cameras,draft=draft)
        except Exception: pass  # Disk failure must still release single-flight state.
        finally: _LOCK.release()
    try:
        _job = threading.Thread(target=work,name='neighbourhood-style',daemon=True)
        _job.start()
    except Exception:
        _LOCK.release()
        raise
    return {'running':True}
