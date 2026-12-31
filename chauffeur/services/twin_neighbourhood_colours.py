"""Household picks, independent of the compiled street and its stamp."""
import copy
import math
import re
import secrets
import threading
from services import twin_neighbourhood as tn

PARTS = ('wall','wall2','trim','trim2','door','garage','roof')
MATERIAL_CHOICES = {
    'wall': ('brick','stone','stucco','lap_siding','board_and_batten','shingle_siding','brick_brown','brick_buff','painted_brick','lap_siding_smooth','dutch_lap'),
    'roof': ('asphalt_shingle','clay_tile','standing_seam','slate','three_tab','cedar_shake')}
_lock = threading.RLock()
_cache = None


def _path():
    return tn._path('colours')


def _write(value):
    tn._write(_path(),value)


def validate(body):
    if not isinstance(body,dict) or set(body)!={'house','colours','materials'}:
        raise ValueError('Give a house, colours and materials.')
    if not isinstance(body['house'],str) or not body['house']:
        raise ValueError('Give a house id.')
    colours,materials = body['colours'],body['materials']
    if not isinstance(colours,dict) or any(k not in PARTS or not isinstance(v,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',v) for k,v in colours.items()):
        raise ValueError('Give valid house parts and six-digit colours.')
    if not isinstance(materials,dict) or any(k not in MATERIAL_CHOICES or not isinstance(v,str) or v not in MATERIAL_CHOICES[k] for k,v in materials.items()):
        raise ValueError('Give valid wall and roof materials.')
    return {k:v.lower() for k,v in colours.items()},dict(materials)


def match(records, places):
    """Stable ids first, then globally closest unclaimed pairs in map metres."""
    result,used = {},set()
    ordered = sorted(enumerate(records),key=lambda r:r[1]['rid'])
    for index,record in ordered:
        identity=record['id']
        if not identity.startswith(('estimate-','unknown-')) and identity in places and identity not in result:
            result[identity]=record; used.add(index)
    pairs=[]
    for index,record in ordered:
        if index in used: continue
        x,y=record['at_m']; area=record['area_m2']
        for identity,(px,py,pa) in places.items():
            if identity in result: continue
            distance=math.hypot(px-x,py-y)
            if distance<=10/tn.FT and abs(pa-area)<=.3*area:
                pairs.append((distance,record['rid'],identity,index))
    for _,_,identity,index in sorted(pairs):
        if index not in used and identity not in result:
            result[identity]=records[index]; used.add(index)
    return result


def _load(home_key):
    value=tn._load(_path())
    if value.get('home_key')!=home_key: return {'home_key':home_key,'stamp':None,'records':[]}
    try:
        if not isinstance(value['records'],list): raise ValueError()
        for r in value['records']:
            if not isinstance(r['rid'],str) or not isinstance(r['id'],str): raise ValueError()
            if len(r['at_m'])!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in r['at_m']): raise ValueError()
            if type(r['area_m2']) not in (int,float) or not math.isfinite(r['area_m2']) or r['area_m2']<=0: raise ValueError()
            validate({'house':r['id'],'colours':r['colours'],'materials':r['materials']})
        if not isinstance(value['stamp'],str): raise ValueError()
        return value
    except (KeyError,TypeError,ValueError):
        return {'home_key':home_key,'stamp':None,'records':[]}


def _matched(compiled,data):
    global _cache
    key=(str(_path()),data['home_key'],data['stamp'])
    if _cache is None or _cache[0] is not compiled or _cache[1]!=key:
        _cache=(compiled,key,match(data['records'],compiled.get('_places',{})))
    return _cache[2]


def _payload(compiled,data):
    return {'stamp':data['stamp'],'houses':{identity:{'colours':copy.deepcopy(r['colours']),'materials':copy.deepcopy(r['materials'])}
            for identity,r in _matched(compiled,data).items()}}


def read(compiled,home_key):
    with _lock:
        return _payload(compiled,_load(home_key))


def save(body):
    colours,materials=validate(body)
    # Resolve only the published street, as seen by the family viewer.
    compiled=tn._read(_private=True)
    if compiled.get('status')!='ready': raise RuntimeError('There is no ready map.')
    home,_,_,_=tn._context()
    if body['house'] not in compiled['_places']:
        raise RuntimeError('That house is not in the published street.')
    home_key=tn._home_key(home)
    with _lock:
        data=_load(home_key)
        record=_matched(compiled,data).get(body['house'])
        if record is None and not colours and not materials:
            return {'house_colours':_payload(compiled,data)}
        records=list(data['records'])
        if record is not None: records=[r for r in records if r['rid']!=record['rid']]
        if colours or materials:
            x,y,area=compiled['_places'][body['house']]
            records.append(dict(rid=record['rid'] if record else secrets.token_hex(16),id=body['house'],at_m=[x,y],area_m2=area,colours=colours,materials=materials))
        data=dict(home_key=home_key,stamp=secrets.token_hex(16),records=records)
        _write(data)
        result={'house_colours':_payload(compiled,data)}
    tn.twin_store.notify_change()
    return result


def revision():
    with _lock:
        return tn._load(_path()).get('stamp')
