"""Kitchen and built-in runs; keep static/twin/kitchen_runs.js in step."""
from copy import deepcopy
import math
import re
from services.twin_wall_face import wall_face_frame, wall_face_line, wall_face_rects, _seg_dist, _inside
from services import twin_porch_fireplaces as porch

OPS = ('add_run', 'update_run', 'delete_run')
FIELDS = ('kind', 'host', 'at', 'elements', 'style', 'uppers', 'corners', 'materials', 'fill', 'top',
          'rotation', 'faces', 'seating', 'ends', 'extension', 'backsplash', 'back',
          'form', 'length_in', 'width_in', 'height_in', 'legs', 'counter_in', 'depth_in')
TABLE_RANGES = dict(length_in=(24,192,72), width_in=(18,60,36), height_in=(28,44,36))
TABLE_SLOTS = ('top','base')
_TABLE_FIELDS = (*TABLE_RANGES,'legs')
_TABLE_CABINETS = ('elements','faces','seating','ends','back','uppers','appliances','appliance','upper')
TABLE_NO_CABINETS = 'A table has no cabinets. Switch it to Island to add them.'
def _table_cabinets(r):
    return r.get('kind')=='island' and r.get('form')=='table' and any(k in r for k in _TABLE_CABINETS)
STYLE_OPTIONS = dict(door=('slab','shaker','raised','glass'), hardware=('bar','knob','cup','none'))
STYLE_DEFAULTS = dict(door='shaker', hardware='bar', toe_kick=True, crown=False)
UPPERS = dict(bottom_in=(24,120,54), height_in=(6,96,36))
EXTENSION_RANGE = (12, 72, 36)
ISLAND_TYPES = ('base', 'sink', 'dishwasher', 'range', 'cooktop', 'filler', 'rangetop', 'beverage_fridge', 'appliance_bay')
ISLAND_SLOTS = ('box', 'doors', 'counter', 'hardware', 'appliance', 'sink')
ISLAND_DEFAULTS = dict(rotation=0, faces='front', seating=dict(side='back', overhang_in=12),
                       ends=dict(left='panel', right='panel'))
_ISLAND_FACES = ('front', 'both')
_SEATING_SIDES = ('back', 'left', 'right', 'none')
_SEATING_OVERHANG = (6, 24, 12)
_ISLAND_ENDS = ('panel', 'full_panel', 'waterfall', 'legs', 'cabinet', 'shelves', 'none')
def _storage_end(value): return value in ('cabinet', 'shelves')
_TALL_KITCHEN_TYPES = ('oven_tower', 'pantry', 'fridge', 'wine_column')
# Tall bodies whose stacked upper is only a topper: no lower tier to glaze.
_STACKED_TALL_TYPES = ('oven_tower', 'pantry', 'wine_column')
_WALKWAY_MIN_IN = 36
_PENINSULA_GAP_IN = 1
_WALKWAY_SIDES = dict(front='in front of', back='behind', left='left of', right='right of')
SIZES = dict(counter_top_in=36, counter_thickness_in=1.5, base_depth_in=24,
             counter_depth_in=25.5, upper_depth_in=12, tall_depth_in=24,
             toe_kick_height_in=4, toe_kick_depth_in=3, crown_in=3,
             fridge_height_in=70, fridge_depth_in=30, minimum_upper_width_in=9)
HOOK_RAIL_BAND_IN = (61.5, 66.5)
MICROWAVE_MESSAGES = (
    'An over-the-range microwave needs its top 66 in or more above the floor.',
    'The cabinet over the microwave is under 10 in. Raise the uppers or shorten the microwave.',
    'Over-the-range microwaves are 30 in wide.')

SLOTS = ('box','doors','counter','backsplash','hardware','appliance','hood','sink')
ELEMENT_TYPES = {}
for _type, _name, _width, _variants in [
    ('base','Base',(9,48,18),('doors','drawers')), ('sink','Sink',(24,48,36),()),
    ('dishwasher','Dishwasher',(18,24,24),()), ('range','Range',(24,48,30),()),
    ('cooktop','Cooktop',(24,48,36),()), ('oven_tower','Oven tower',(27,33,30),('oven_micro','double_oven')),
    ('fridge','Fridge',(24,48,36),('bare','panel')), ('pantry','Pantry',(6,36,24),()),
    ('filler','Filler',(1,96,3),('plain','fluted')),
    ('rangetop','Rangetop',(24,48,36),('drawers','doors')), ('beverage_fridge','Beverage fridge',(15,24,24),()),
    ('wine_column','Wine column',(18,48,24),('single','double')), ('appliance_bay','Appliance bay',(18,36,24),())]:
    _upper = 'hood' if _type in ('range','cooktop','rangetop') else 'none' if _type in ('oven_tower','pantry','wine_column') else 'filler' if _type=='filler' else 'cabinet'
    ELEMENT_TYPES[_type] = dict(name=_name, width_in=_width, variants=_variants, upper=_upper,
        uppers=('filler','none','cabinet','glass','shelf','stacked','niche','floating_shelf') if _type=='filler' else ('none','stacked') if _type in ('oven_tower','pantry','wine_column') else ('cabinet','glass','shelf','none','stacked','niche','floating_shelf') + (('hood','chimney_hood','microwave') if _type in ('range','cooktop','rangetop') else ()),
        model=_type in ('dishwasher','range','oven_tower','fridge','cooktop','sink','rangetop','beverage_fridge','wine_column','appliance_bay'))
EPS = 1e-6
BUILT_IN_SLOTS = ('box','doors','top','back','seat','hardware','appliance')
BUILT_IN_PRESETS = ('bookcase_wall','fireplace_alcoves','mudroom_bench','laundry_wall','nook_bench','window_seat','desk','hook_rail')
def preset_count(name): return 2 if name == 'fireplace_alcoves' else 1
BUILT_IN_UPPERS = ('cabinet','glass','shelf','stacked','panel','cubbies','lockers','hooks','none')
BUILT_IN_TYPES = {}
for _type, _name, _width, _variants, _depth, _top, _upper in [
    ('cabinet','Cabinet',(9,48,24),('doors','drawers'),15,30,'cabinet'),
    ('shelves','Shelves',(12,48,30),(),12,30,'shelf'),
    ('tall','Tall',(12,36,24),(),15,None,'none'),
    ('bookcase','Bookcase',(12,48,30),(),12,None,'none'),
    ('desk','Desk',(30,72,42),(),24,30,'shelf'),
    ('seat','Seat',(24,96,48),('cubbies','drawers','doors','open'),18,18,'none'),
    ('media','Media',(36,96,60),('doors','open'),18,24,'panel'),
    ('laundry','Laundry',(24,66,60),('side_by_side','stacked','single'),30,40,'cabinet'),
    ('hook_rail','Hook rail',(12,96,36),(),1,0,'none'),
    ('filler','Filler',(1,96,3),(),None,None,'none')]:
    BUILT_IN_TYPES[_type] = dict(name=_name,width_in=_width,variants=_variants,depth_in=_depth,top_in=_top,
        upper=_upper,uppers=('none',) if _type in ('tall','bookcase','filler','hook_rail') else BUILT_IN_UPPERS,model=_type=='laundry')

BATH_SLOTS = ('box','doors','counter','hardware','fixture','mirror','tile','pan','frame')
BATH_RANGES = dict(counter_in=(30,38,34),depth_in=(16,24,21))
BATH_UPPERS = dict(bottom_in=(36,60,40),top_in=(66,96,84))
BATH_PRESETS = ('single_vanity','double_vanity','vanity_tower','toilet','alcove_tub','walk_in_shower','tub_shower')
BATH_TYPES = {}
for _type,_name,_width,_variants,_upper in [
        ('vanity','Vanity',(18,72,36),('doors','drawers','open','floating'),'mirror'),
        ('vessel_vanity','Vessel vanity',(18,72,30),('doors','drawers','open','floating'),'mirror'),
        ('drawers','Drawers',(12,36,18),(),'none'),('tower','Linen tower',(12,24,18),('counter','floor'),'none'),
        ('knee','Makeup knee',(24,48,30),(),'mirror'),('filler','Filler',(1,96,3),(),'none'),
        ('toilet','Toilet',(30,36,30),('floor','wall_hung'),'none'),('tub','Tub',(54,72,60),('alcove','drop_in'),'none'),('shower','Shower',(32,72,48),('alcove','walk_in'),'none')]:
    BATH_TYPES[_type]=dict(name=_name,width_in=_width,variants=_variants,upper=_upper,
        uppers=('none',) if _type in ('tower','filler','tub','shower') else ('none','shelf','medicine') if _type=='toilet' else ('mirror','medicine','shelf','none'),model=_type in ('vanity','vessel_vanity','toilet','tub','shower'))

def bath_upper_defaults(e,width=None):
    if width is None: width=e.get('width_in',BATH_TYPES[e['type']]['width_in'][2])
    return (dict(mount='surface',width_in=min(max(12,width-4),24,width),height_in=26) if (e.get('upper') or {}).get('type')=='medicine'
            else dict(frame='frameless',width_in=min(max(12,width-4),68,width),height_in=36))

def _types(run): return BATH_TYPES if run.get('kind')=='bath' else BUILT_IN_TYPES if run.get('kind')=='built_in' else ELEMENT_TYPES
def takes_panels(e):
    return e['type'] in ('dishwasher','beverage_fridge','wine_column','laundry') or e['type']=='fridge' and e.get('variant','bare')=='bare'


def element_footprint_in(run,e):
    """Authored width is the opening; finished panels reserve extra run inches."""
    panels=e.get('panels','both') if takes_panels(e) else 'none'
    return e.get('width_in',_spec(run,e)['width_in'][2]) + (.75 * (2 if panels=='both' else 0 if panels=='none' else 1))


def laundry_minimum_in(e):
    return 27 if e.get('variant')=='stacked' else 24 if e.get('variant')=='single' else 54

def element_spec(run,e):
    spec=BUILT_IN_TYPES['shelves'] if run.get('kind')=='island' and e['type']=='shelves' else _types(run)[e['type']]
    if run.get('kind')=='island': return {**spec,'upper':'none','uppers':('none',)}
    return {**spec,'upper':'none','uppers':('none',),'top_in':80} if run.get('kind')=='built_in' and e['type']=='laundry' and e.get('variant')=='stacked' else spec
_spec = element_spec
CHOOSE_WALL = 'Choose a wall for the kitchen run.'
NO_ROOM = 'Put the kitchen run on a wall inside a room.'
NO_ISLAND_ROOM = 'Put the island on a room floor.'


def floor_piece(run): return run.get('kind') in ('island','bath_floor')


def _legacy_hutches(r):
    elements=r.get('elements',[])
    stacked=[isinstance(e,dict) and isinstance(e.get('upper'),dict) and e['upper'].get('type')=='stacked' for e in elements]
    for i,e in enumerate(elements):
        if isinstance(e,dict) and isinstance(e.get('upper'),dict) and e['upper'].get('type')=='hutch':
            e['upper']={**e['upper'],'type':'stacked' if any(stacked[j] for j in (i-1,i+1) if 0<=j<len(elements)) else 'cabinet','hutch':True}

def _element_features(r):
    """Validate before domain type checks, preserving the specific refusals."""
    _legacy_hutches(r)
    elements=r.get('elements',[])
    for i,e in enumerate(elements + (r['back'].get('elements',[]) if isinstance(r.get('back'),dict) else [])):
        if not isinstance(e,dict): continue
        if 'faces' in e:
            if r.get('kind','kitchen')!='kitchen' or e.get('type')!='pantry': return 'Only a pantry can face the end.'
            if e['faces'] not in ('front','end'): return 'Choose front or end for pantry faces.'
            if e['faces']=='front': del e['faces']
            elif i not in (0,len(elements)-1): return 'Only the first or last element can face the end.'
            elif isinstance(r.get('extension'),dict) and ((i==0 and r['extension'].get('end')=='start') or (i==len(elements)-1 and r['extension'].get('end')=='end')):
                return "A turned pantry can't face an extension; remove the extension or face it front."
        u=e.get('upper')
        if isinstance(u,dict) and 'hutch' in u:
            if type(u['hutch']) is not bool: return 'Choose true or false for a hutch.'
            if not u['hutch']: del u['hutch']
            elif r.get('kind','kitchen')!='kitchen' or e.get('type')!='base': return 'A hutch stands on a base cabinet.'
            elif u.get('type') not in ('cabinet','glass','stacked'): return 'A hutch goes under a cabinet, glass or stacked upper.'


def kitchen_run(run):
    r = deepcopy(run)
    _legacy_hutches(r)
    if r.get('kind')=='bath_floor':
        r.setdefault('rotation',0); r.setdefault('materials',{})
        r['elements']=[{**dict(width_in=66,variant='oval',filler='left'),**e} for e in r.get('elements',[])]
        return r
    if r.get('kind')=='island' and r.get('form')=='table':
        r.setdefault('rotation',0)
        for k,v in TABLE_RANGES.items(): r.setdefault(k,v[2])
        r.setdefault('legs','corner'); r.setdefault('materials',{})
        return r
    r['kind'] = r.get('kind', 'kitchen')
    r['style'] = {**STYLE_DEFAULTS, **r.get('style', {})}
    if r['kind']=='built_in':
        r['style'].setdefault('face_frame',True)
        r.setdefault('fill',False); r.setdefault('top','ceiling')
    else: r['style'].pop('face_frame',None)
    if r['kind']=='bath':
        r['style'].pop('crown',None); r.setdefault('fill',False)
        for k,v in BATH_RANGES.items(): r.setdefault(k,v[2])
        r['uppers']={**{k:v[2] for k,v in BATH_UPPERS.items()},**r.get('uppers',{})}
    if r['kind']=='kitchen':
        r.setdefault('backsplash','uppers')
        r['uppers'] = {**{k:v[2] for k,v in UPPERS.items()}, **r.get('uppers', {})}
        r['corners'] = {**dict(start='blind', end='blind'), **r.get('corners', {})}
        if isinstance(r.get('extension'), dict):
            r['extension'] = {**dict(length_in=EXTENSION_RANGE[2]), **r['extension']}
    elif r['kind']=='island':
        r.setdefault('rotation', ISLAND_DEFAULTS['rotation'])
        r.setdefault('faces', ISLAND_DEFAULTS['faces'])
        r['seating'] = {**ISLAND_DEFAULTS['seating'], **(r.get('seating') or {})}
        r['ends'] = {**ISLAND_DEFAULTS['ends'], **(r.get('ends') or {})}
        if any(_storage_end(r['ends'][k]) for k in ('left','right')): r['ends'].setdefault('depth_in',12)
        if r['faces']=='both': r['back']={**dict(depth_in=24),**r.get('back',{})}
        else: r.pop('back',None)
    r['materials'] = r.get('materials', {})
    for e in r.get('elements', []) + r.get('back', {}).get('elements', []):
        spec = element_spec(r,e)
        if not (r['kind'] in ('built_in','bath') and r['fill']): e.setdefault('width_in', spec['width_in'][2])
        if spec['variants'] and e.get('variant') is None:
            e['variant'] = spec['variants'][0]
        e.setdefault('upper', dict(type=spec['upper']))
        if takes_panels(e): e.setdefault('panels','both')
        if r['kind']=='bath':
            if e['type'] in ('vanity','vessel_vanity'): e.setdefault('sinks',1)
            if e['type']=='tub': e.setdefault('depth_in',30); e.setdefault('shower','none')
            if e['type']=='shower':
                e.setdefault('depth_in',36)
                if e['variant']=='walk_in': e.setdefault('glass_side','left')
                _migrate_shower_model(e)
            if e['upper']['type'] in ('mirror','medicine'): e['upper']={**bath_upper_defaults(e),**e['upper']}
    return r


def record_error(value):
    """Validate atomically, then replace with the default-free canonical record."""
    if isinstance(value,dict) and value.get('kind')=='bath_floor': return _bath_floor_record_error(value)
    if isinstance(value,dict) and _table_cabinets(value): return TABLE_NO_CABINETS
    if not isinstance(value, dict) or set(value) - set(FIELDS) - {'id'}:
        return 'Choose valid kitchen run settings.'
    if 'id' in value and (not isinstance(value['id'], str) or not re.fullmatch(r'run:[0-9]+',value['id'])):
        return 'Choose a kitchen run id like run:0.'
    kind = value.get('kind', 'kitchen')
    if kind not in ('kitchen','built_in','island','bath','bath_floor'):
        return 'Choose kitchen, built_in, island, bath or bath_floor for the run kind.'
    built = kind == 'built_in'
    island = kind == 'island'
    host = value.get('host')
    if island:
        if not isinstance(host, dict) or set(host) != {'floor'} or not isinstance(host.get('floor'), str):
            return 'Choose a room floor for the island.'
        at = value.get('at')
        if not isinstance(at, list) or len(at) != 2 or not all(porch._number(v) for v in at):
            return 'Choose a finite [x, y] plan position for the island.'
    else:
        if (not isinstance(host, dict) or set(host) != {'wall','side'} or not isinstance(host.get('wall'), str)
                or host.get('side') not in ('left','right')):
            return 'Choose a wall and side for the kitchen run.'
        if not porch._number(value.get('at')):
            return 'Choose a finite kitchen run position.'
    if kind=='bath': return _bath_record_error(value)
    if 'counter_in' in value or 'depth_in' in value: return 'Counter height and run depth are for bathrooms.'
    if 'form' in value:
        if not island: return 'Form and table sizes belong to islands.'
        if value['form'] not in ('island','table'): return 'Choose island or table for the island form.'
    if island and value.get('form')=='table': return _table_record_error(value)
    if any(k in value for k in _TABLE_FIELDS): return 'Table sizes and legs belong to tables.'
    if not isinstance(value.get('elements'), list) or not value['elements']:
        return 'Choose at least 1 kitchen run element.'
    r = deepcopy(value)
    r['kind'] = kind
    r.pop('form',None)
    if 'backsplash' in r:
        if kind!='kitchen': return 'Backsplash height is for wall kitchens.'
        if r['backsplash'] not in ('uppers','full'): return 'Choose uppers or full for backsplash height.'
        if r['backsplash']=='uppers': del r['backsplash']
    if island:
        r['at'] = [r['at'][0] + 0, r['at'][1] + 0]
        if 'uppers' in r: return "Islands don't have uppers; remove uppers settings."
        if 'corners' in r: return "Islands don't own corners; remove corners settings."
        if 'fill' in r: return "Islands don't fill a wall span; remove fill."
        if 'top' in r: return "Islands are counter-height; remove top."
        if 'extension' in r: return 'Counter extensions belong on wall kitchen runs.'
        if 'rotation' in r:
            rot = r['rotation']
            if not porch._number(rot): return 'Choose a finite island rotation in degrees.'
            rot = rot % 360
            if rot >= 360: rot = 0
            rot = rot + 0
            if rot == 0: del r['rotation']
            else: r['rotation'] = rot
        if 'faces' in r:
            if r['faces'] not in _ISLAND_FACES: return 'Choose front or both for island faces.'
            if r['faces'] == ISLAND_DEFAULTS['faces']: del r['faces']
        if 'seating' in r:
            s = r['seating']
            if not isinstance(s, dict) or set(s) - {'side', 'overhang_in'}: return 'Choose valid island seating settings.'
            if 'side' in s:
                if s['side'] not in _SEATING_SIDES: return 'Choose back, left, right or none for island seating side.'
                if s['side'] == ISLAND_DEFAULTS['seating']['side']: del s['side']
            if 'overhang_in' in s:
                lo, hi, default = _SEATING_OVERHANG
                if not porch._number(s['overhang_in']) or not lo <= s['overhang_in'] <= hi:
                    return f'Choose an island seating overhang from {lo} to {hi} in.'
                if s['overhang_in'] == default: del s['overhang_in']
            if not s: del r['seating']
        if 'back' in r:
            back=r['back']
            if not isinstance(back,dict) or set(back)-{'depth_in','elements'} or ('elements' in back and not isinstance(back['elements'],list)):
                return 'Choose valid island back settings.'
            if 'depth_in' in back:
                if not porch._number(back['depth_in']) or not 9<=back['depth_in']<=24: return 'Choose a back depth from 9 to 24 in.'
                if back['depth_in']==24: del back['depth_in']
            if not back.get('elements'): back.pop('elements',None)
            if r.get('faces')!='both' or not back: del r['back']
        if 'ends' in r:
            ends_val = r['ends']
            if not isinstance(ends_val, dict) or set(ends_val) - {'left', 'right','depth_in'} or any(v not in _ISLAND_ENDS for k,v in ends_val.items() if k!='depth_in'):
                return 'Choose panel, full_panel, waterfall, legs, cabinet, shelves or none for each island end.'
            if 'depth_in' in ends_val and (not porch._number(ends_val['depth_in']) or not 9<=ends_val['depth_in']<=18):
                return 'Choose an end depth from 9 to 18 in.'
            if ends_val.get('depth_in')==12 or not any(_storage_end(ends_val.get(k)) for k in ('left','right')): ends_val.pop('depth_in',None)
            for side in ('left','right'):
                if _storage_end(ends_val.get(side)) and (r.get('seating') or {}).get('side')==side:
                    return f'Seating on the {side} needs legs, a panel or nothing on that end.'
            r['ends'] = {k: v for k, v in ends_val.items() if v != 'panel'}
            if not r['ends']: del r['ends']
    else:
        if any(k in r for k in ('rotation', 'faces', 'seating', 'ends')):
            return 'Rotation, faces, seating and ends belong to islands.'
        if 'back' in r: return 'Back rows belong to islands.'
        if built:
            if 'uppers' in r or 'corners' in r: return 'Built-ins use element uppers and do not own corners; remove uppers and corners settings.'
            if 'extension' in r: return 'Counter extensions belong on wall kitchen runs.'
            if 'fill' in r:
                if type(r['fill']) is not bool: return 'Choose true or false for built-in fill.'
                if not r['fill']: del r['fill']
            if 'top' in r:
                top=r['top']
                if top=='ceiling': del r['top']
                elif not isinstance(top,dict) or set(top)!={'height_in'} or not porch._number(top['height_in']) or not 48<=top['height_in']<=144:
                    return 'Choose ceiling or a built-in top height from 48 to 144 in.'
        else:
            r.pop('fill',None);r.pop('top',None)
            if 'extension' in r:
                ext = r['extension']
                if ext is None: del r['extension']
                else:
                    lo, hi, default = EXTENSION_RANGE
                    if (not isinstance(ext, dict) or set(ext) - {'end', 'length_in'}
                            or ext.get('end') not in ('start', 'end')
                            or ('length_in' in ext and (not porch._number(ext['length_in']) or not lo <= ext['length_in'] <= hi))):
                        return f'Choose extension end start or end and a length from {lo} to {hi} in.'
                    if ext.get('length_in') == default: del ext['length_in']
    if error:=_element_features(r): return error
    for e in r['elements'] + r.get('back',{}).get('elements',[]):
        back=island and any(e is v for v in r.get('back',{}).get('elements',[]))
        if back:
            if isinstance(e,dict) and 'forward_in' in e: return 'Pull-forward is for the front of an island.'
            if isinstance(e,dict) and e.get('type')=='sink' and e.get('style')=='apron': return 'An apron sink goes on the front of an island.'
            if not isinstance(e,dict) or e.get('type') not in ('base','shelves','filler'): return 'Back rows take base cabinets, shelves or fillers.'
        if not isinstance(e, dict) or set(e) - {'type','width_in','depth_in','variant','upper','model','backsplash','style','faucet_model','forward_in','alcove','panels','faces'} or not isinstance(e.get('type'), str):
            return 'Choose a valid built-in element; kitchen elements cannot be used on built-ins.' if built else 'Choose a valid island element.' if island else 'Choose a valid kitchen run element.'
        if island:
            if e['type'] in _TALL_KITCHEN_TYPES:
                return f"Tall elements can't stand in an island; put the {ELEMENT_TYPES[e['type']]['name'].lower()} on a wall run."
            if not back and e['type'] not in ISLAND_TYPES:
                return 'Choose a valid island element; built-in elements cannot be used on islands.' if e['type'] in BUILT_IN_TYPES else 'Choose a valid island element.'
        elif e['type'] not in _types(r):
            return 'Choose a valid built-in element; kitchen elements cannot be used on built-ins.' if built else 'Choose a valid kitchen run element.'
        spec = element_spec(r,e); name = spec['name']
        if 'panels' in e:
            if e['type']=='range': return 'A range has no side panels.'
            if e['type']=='rangetop': return 'A rangetop sits on its drawers; it has no side panels.'
            if not takes_panels(e): return 'Only an appliance takes side panels.'
            if e['panels'] not in ('both','left','right','none'): return 'Choose both, left, right or none for side panels.'
            if e['panels']=='both': del e['panels']
        if 'forward_in' in e:
            if built: return 'Pull-forward is for kitchens and islands.'
            if not porch._number(e['forward_in']) or not 0<=e['forward_in']<=3: return 'Choose a pull-forward from 0 to 3 in.'
            if e['forward_in']==0: del e['forward_in']
        if 'alcove' in e:
            if e['type']!='fridge': return 'Only a fridge takes an alcove.'
            if type(e['alcove']) is not bool: return 'Choose true or false for a fridge alcove.'
            if e['alcove'] and e.get('variant')=='panel': return 'A panelled fridge is already built in.'
            if e['alcove'] and 'upper' in e and e['upper']!={'type':'cabinet'}: return 'A fridge alcove has its own bridge cabinet.'
            if not e['alcove']: del e['alcove']
        if isinstance(e.get('upper'),dict) and e['upper'].get('type')=='microwave':
            if built or island: return 'An over-the-range microwave goes over a range or cooktop on a wall run.'
            if e['type'] not in ('range','cooktop','rangetop'): return 'An over-the-range microwave goes over a range, cooktop or rangetop.'
            if 'depth_in' in e['upper']: return 'An over-the-range microwave is 15.5 in deep.'
        if 'style' in e:
            if e['type']!='sink': return 'Only a sink takes a sink style.'
            if e['style'] not in ('undermount','apron','drop_in'): return 'Choose undermount, apron or drop_in for the sink style.'
            if e['style']=='undermount': del e['style']
        if 'backsplash' in e:
            if kind!='kitchen': return 'Backsplash height is for wall kitchens.'
            if e['type'] in _TALL_KITCHEN_TYPES: return 'A tall element has no backsplash.'
            if e['backsplash'] not in ('uppers','full'): return 'Choose uppers or full for backsplash height.'
            if e['backsplash']=='uppers': del e['backsplash']
        if 'faucet_model' in e:
            if e['type']!='sink': return 'Only a sink takes a faucet model.'
            if e['faucet_model'] is None: del e['faucet_model']
            elif not isinstance(e['faucet_model'],str) or not e['faucet_model'] or len(e['faucet_model'])>200: return 'Choose a Library model for the appliance.'
        if not built and ('depth_in' in e or isinstance(e.get('upper'),dict) and 'depth_in' in e['upper']):
            return 'Element and upper depth are for built-ins only.'
        if 'depth_in' in e:
            if e['type']=='hook_rail': return 'Hook rails have no depth setting.'
            if not porch._number(e['depth_in']) or not 6 <= e['depth_in'] <= 36: return 'Choose a built-in depth from 6 to 36 in.'
            if e['depth_in'] == spec['depth_in']: del e['depth_in']
        if built and e['type']=='laundry' and e.get('variant')=='single' and porch._number(e.get('width_in')) and not 24<=e['width_in']<=36:
            return 'Choose a single Laundry width from 24 to 36 in.'
        if 'width_in' in e:
            lo, hi, default = spec['width_in']
            if not porch._number(e['width_in']) or not lo <= e['width_in'] <= hi:
                return f'Choose a {name} width from {lo} to {hi} in.'
            if e['width_in'] == default and not (built and r.get('fill')): del e['width_in']
        if 'variant' in e:
            if built and e['type']=='laundry' and e['variant'] is None: del e['variant']
            else:
                if e['variant'] not in spec['variants']: return f'Choose a valid {name} variant.'
                if e['variant'] == spec['variants'][0]: del e['variant']
        if e['type']=='wine_column' and e.get('variant')=='double' and e.get('width_in',spec['width_in'][2])<36:
            return 'Choose a double Wine column width of at least 36 in.'
        if built and e['type']=='laundry' and e.get('variant','side_by_side')=='side_by_side' and e.get('width_in',spec['width_in'][2])<54:
            return 'Choose a side-by-side Laundry width of at least 54 in.'
        if built and e['type']=='laundry' and e.get('variant')=='stacked' and e.get('width_in',spec['width_in'][2])<27:
            return 'Choose a stacked Laundry width of at least 27 in.'
        if built and e['type']=='laundry' and e.get('variant')=='single' and not 24<=e.get('width_in',spec['width_in'][2])<=36 and not (r.get('fill') and 'width_in' not in e):
            return 'Choose a single Laundry width from 24 to 36 in.'
        if not built and not island and isinstance(e.get('upper'),dict):
            if e['upper'].get('type')=='niche' and e.get('width_in',spec['width_in'][2])<24: return 'A niche needs an upper at least 24 in wide.'
        if 'upper' in e:
            u = e['upper']
            if not isinstance(u, dict) or set(u) - {'type','depth_in','height_in','model','glass','hutch'} or u.get('type') not in spec['uppers']:
                return "Islands can't have uppers." if island else f'Choose a valid upper for {name}.'
            if 'glass' in u:
                if u['type']!='stacked': return 'Glass doors are for stacked uppers; use the Glass upper for a single cabinet.'
                if u['glass'] not in ('solid','lower','top','both'): return 'Choose solid, lower, top or both for stacked glass doors.'
                if u['glass']=='lower' and e['type'] in _STACKED_TALL_TYPES: return 'Glass lower needs an upper cabinet below the stacked top; tall elements only take solid, top or both.'
            if 'height_in' in u:
                if u['type']!='microwave' or not porch._number(u['height_in']) or not 14<=u['height_in']<=20: return 'Choose a microwave height from 14 to 20 in.'
                if u['height_in']==17: del u['height_in']
            if 'model' in u:
                if u['type'] not in ('hood','chimney_hood','microwave'): return 'Choose a Library model only for an appliance.'
                if u['model'] is None: del u['model']
                elif not isinstance(u['model'],str) or not u['model'] or len(u['model'])>200: return 'Choose a Library model for the appliance.'
            if 'depth_in' in u:
                if u['type']=='hooks': return 'Hook rails have no depth setting.'
                if not porch._number(u['depth_in']) or not 6 <= u['depth_in'] <= 24: return 'Choose a built-in upper depth from 6 to 24 in.'
                if u['depth_in'] == (15 if u['type']=='lockers' else 12): del u['depth_in']
            if u['type'] == spec['upper'] and len(u)==1: del e['upper']
        if 'model' in e:
            if not spec['model']: return 'Choose a Library model only for an appliance.'
            if e['model'] is None: del e['model']
            elif not isinstance(e['model'], str) or not e['model'] or len(e['model']) > 200:
                return 'Choose a Library model for the appliance.'
    if 'style' in r:
        s = r['style']
        defaults={**STYLE_DEFAULTS, 'face_frame':True}
        if not isinstance(s, dict) or set(s) - set(defaults): return 'Choose valid kitchen run style settings.'
        if not built: s.pop('face_frame',None)
        for k,v in list(s.items()):
            if k in STYLE_OPTIONS and v not in STYLE_OPTIONS[k] or k not in STYLE_OPTIONS and type(v) is not bool:
                return 'Choose valid kitchen run style settings.'
            if v == defaults[k]: del s[k]
        if not s: del r['style']
    if 'uppers' in r:
        u = r['uppers']
        if not isinstance(u, dict) or set(u) - set(UPPERS): return 'Choose valid kitchen run upper settings.'
        for k,v in list(u.items()):
            lo,hi,default = UPPERS[k]
            if not porch._number(v) or not lo <= v <= hi:
                label = 'bottom height' if k == 'bottom_in' else 'height'
                return f'Choose an upper {label} from {lo} to {hi} in.'
            if v == default: del u[k]
        if not u: del r['uppers']
    if 'corners' in r:
        c = r['corners']
        if not isinstance(c, dict) or set(c) - {'start','end'} or any(v not in ('blind','lazy_susan') for v in c.values()):
            return 'Choose blind or lazy_susan for each run corner.'
        r['corners'] = {k:v for k,v in c.items() if v != 'blind'}
        if not r['corners']: del r['corners']
    if 'materials' in r:
        from services.twin_library import normalize_material_slot
        slots = ISLAND_SLOTS if island else BUILT_IN_SLOTS if built else SLOTS
        words = ('Choose null or a Library material for each island material slot.' if island
                 else 'Choose null or a Library material for each built-in material slot.' if built
                 else 'Choose null or a Library material for each kitchen run material slot.')
        if not isinstance(r['materials'],dict) or set(r['materials']) - set(slots): return words
        try: clean = {k:normalize_material_slot(v) for k,v in r['materials'].items()}
        except (ValueError, TypeError): return words
        r['materials'] = {k:v for k,v in clean.items() if v is not None}
        if not r['materials']: del r['materials']
    value.clear(); value.update(r)
    return None


def _migrate_shower_model(e):
    if not isinstance(e.get('fixtures'),list): return
    head=next((v for v in e['fixtures'] if isinstance(v,dict) and v.get('kind')=='head'),None)
    if head is not None and e.get('model') and not head.get('model'): head['model']=e['model']
    e.pop('model',None)


def _shower_record_error(e):
    if 'bench' in e:
        if e['type']!='shower': return 'Only a shower takes a bench.'
        b=e['bench']
        if not isinstance(b,dict) or set(b)-{'wall','depth_in','height_in'}: return 'Choose a valid shower bench.'
        if b.get('wall') not in ('back','left','right'): return 'Choose back, left or right for the bench wall.'
        for k,lo,hi,default,label in [('depth_in',12,20,15,'depth'),('height_in',16,20,18,'height')]:
            if k in b:
                if not porch._number(b[k]) or not lo<=b[k]<=hi: return f'Choose a bench {label} from {lo} to {hi} in.'
                if b[k]==default: del b[k]
    if 'fixtures' in e:
        if e['type']!='shower': return 'Only a shower takes fixtures.'
        if not isinstance(e['fixtures'],list): return 'Choose a list of shower fixtures.'
        if len(e['fixtures'])>6: return 'Choose at most 6 shower fixtures.'
        for v in e['fixtures']:
            if not isinstance(v,dict) or set(v)-{'kind','wall','at_in','model'}: return 'Choose a valid shower fixture.'
            if v.get('kind') not in ('head','rain','handheld','valve','body_spray'): return 'Choose head, rain, handheld, valve or body_spray for the fixture kind.'
            if v.get('wall') not in ('back','left','right','ceiling'): return 'Choose back, left, right or ceiling for the fixture wall.'
            if v['wall']=='ceiling' and v['kind']!='rain': return 'Only a rain fixture goes on the ceiling.'
            if v['kind']=='rain' and v['wall']!='ceiling': return 'A rain fixture goes on the ceiling.'
            if 'at_in' in v and (not porch._number(v['at_in']) or v['at_in']<0): return 'Choose a finite fixture position of at least 0 in.'
            if 'model' in v:
                if v['model'] is None: del v['model']
                elif not isinstance(v['model'],str) or not v['model'] or len(v['model'])>200: return 'Choose a Library model.'
        _migrate_shower_model(e)
    return None


def _bath_record_error(value):
    r=deepcopy(value)
    if any(k in r for k in ('top','corners','extension','rotation','faces','seating','ends','backsplash','back','form',*_TABLE_FIELDS)):
        return 'Choose valid bathroom settings.'
    if not isinstance(r.get('elements'),list) or not r['elements']: return 'Choose at least 1 kitchen run element.'
    if error:=_element_features(r): return error
    if 'fill' in r:
        if not isinstance(r['fill'],bool): return 'Choose true or false for bathroom fill.'
        if not r['fill']: del r['fill']
    for k,(lo,hi,default) in BATH_RANGES.items():
        if k in r:
            label='counter height' if k=='counter_in' else 'depth'
            if not porch._number(r[k]) or not lo<=r[k]<=hi: return f'Choose a bathroom {label} from {lo} to {hi} in.'
            if r[k]==default: del r[k]
    for e in r['elements']:
        if not isinstance(e,dict) or not isinstance(e.get('type'),str) or e['type'] not in BATH_TYPES:
            return 'Choose a vanity, vessel vanity, drawers, tower, knee, toilet, tub, shower or filler.'
        if set(e)-{'type','width_in','variant','sinks','upper','model','faucet_model','depth_in','shower','glass_side','tile_top','frame','trim','front','bench','fixtures'}: return 'Choose a valid bathroom element.'
        s=BATH_TYPES[e['type']]; name=s['name']; width=e.get('width_in',s['width_in'][2])
        if 'width_in' in e:
            lo,hi,default=s['width_in']
            if not porch._number(width) or not lo<=width<=hi: return f'Choose a {name} width from {lo} to {hi} in.'
            if width==default and not r.get('fill'): del e['width_in']
        if 'variant' in e:
            if e['variant'] not in s['variants']: return f'Choose a valid {name} variant.'
            if e['variant']==s['variants'][0]: del e['variant']
        vanity=e['type'] in ('vanity','vessel_vanity')
        if 'faucet_model' in e and not vanity and e['type']!='tub': return 'Only a vanity or tub takes a faucet model.'
        if ('sinks' in e and not vanity) or ('model' in e and not s['model']): return 'Only a vanity takes a sink.'
        if 'depth_in' in e:
            if e['type'] not in ('tub','shower'): return 'Only a tub or shower takes a depth.'
            lo,hi,default=(30,32,30) if e['type']=='tub' else (32,60,36)
            if not porch._number(e['depth_in']) or not lo<=e['depth_in']<=hi: return f"Choose a {e['type']} depth from {lo} to {hi} in."
            if e['depth_in']==default: del e['depth_in']
        if 'shower' in e:
            if e['type']!='tub': return 'Only a tub takes a shower.'
            if e['shower'] not in ('none','head','glass'): return 'Choose none, head or glass for the tub shower.'
            if e['shower']!='none' and e.get('variant')=='drop_in': return 'A drop-in tub cannot take a shower.'
            if e['shower']=='none': del e['shower']
        if 'glass_side' in e:
            if e['type']!='shower' or e.get('variant')!='walk_in': return 'Only a walk-in shower takes a glass side.'
            if e['glass_side'] not in ('left','right'): return 'Choose left or right for the glass side.'
            if e['glass_side']=='left': del e['glass_side']
        for key,choices,label in [('tile_top',('ceiling','glass'),'a tile top'),('frame',('none','semi','framed'),'a shower frame'),('trim',('bullnose','metal','none'),'a tile trim'),('front',('panel','door'),'a front')]:
            if key not in e: continue
            allowed=(e['type']=='shower' and e.get('variant')=='walk_in') if key=='front' else (e['type']=='shower' or e['type']=='tub' and e.get('shower')=='glass')
            if not allowed: return 'Only a walk-in shower takes a front.' if key=='front' else f'Only a shower or tub with glass takes {label}.'
            if e[key] not in choices: return {'tile_top':'Choose ceiling or glass for the tile top.','frame':'Choose frameless, semi-frameless or framed for the shower frame.','trim':'Choose bullnose, metal or none for the tile trim.','front':'Choose panel or door for the walk-in front.'}[key]
            if e[key]==choices[0]: del e[key]
        if 'sinks' in e:
            if not porch._number(e['sinks']) or e['sinks'] not in (1,2): return 'Choose 1 or 2 sinks.'
            if e['sinks']==2 and width<60: return 'Choose a double vanity width of at least 60 in.'
            if e['sinks']==1: del e['sinks']
        for key in ('model','faucet_model'):
            if key in e:
                if e[key] is None: del e[key]
                elif not isinstance(e[key],str) or not e[key] or len(e[key])>200: return 'Choose a Library model.'
        if error:=_shower_record_error(e): return error
        if 'upper' in e:
            u=e['upper']
            if not isinstance(u,dict) or u.get('type') not in s['uppers']: return f'Choose a valid upper for {name}.'
            mirror=u['type']=='mirror'; medicine=u['type']=='medicine'
            allowed={'type','frame','width_in','height_in','model','lights'} if mirror else {'type','mount','width_in','height_in','model'} if medicine else {'type'}
            if 'lights' in u:
                if not mirror: return 'Lights go on a mirror.'
                lights=u['lights']
                if not isinstance(lights,dict) or set(lights)-{'style','entity','ids','model','entities'} or lights.get('style') not in ('sconces','bar','pendants'):
                    return 'Choose sconces, bar or pendants for the lights.'
                if not isinstance(lights.get('entity'),str) or not re.fullmatch(r'light\.[a-z0-9_]+',lights['entity']): return 'Choose a light entity for the mirror lights.'
                if not isinstance(lights.get('ids'),list) or any(not isinstance(fid,str) for fid in lights['ids']): return 'Choose fixture ids for the mirror lights.'
                if 'entities' in lights and (not isinstance(lights['entities'],list) or len(lights['entities'])!=len(lights['ids']) or any(not isinstance(v,str) or not re.fullmatch(r'light\.[a-z0-9_]+',v) for v in lights['entities'])):
                    return 'Choose a light entity for each mirror light.'
                if 'model' in lights:
                    from services import twin_model_records
                    if lights['model'] is None: del lights['model']
                    else:
                        asset=twin_model_records.canonical_asset_id(lights['model'])
                        try: lamp=twin_model_records.get(asset) if isinstance(asset,str) and re.fullmatch(r'[A-Za-z0-9_-]+',asset) else None
                        except (KeyError, ValueError): lamp=None
                        from services.twin_bath_lights import lamp_error
                        if error:=lamp_error(lamp,lights['style']): return error
                        lights['model']=asset
            if set(u)-allowed: return f'Choose a valid upper for {name}.'
            defaults=bath_upper_defaults(e,width)
            if 'frame' in u and u['frame'] not in ('frameless','framed'): return 'Choose frameless or framed for the mirror.'
            if 'mount' in u and u['mount'] not in ('surface','recessed'): return 'Choose surface or recessed for the medicine cabinet.'
            for key,lo,hi in [('width_in',12,36 if medicine else 72),('height_in',20 if medicine else 18,36 if medicine else 48)]:
                if key in u:
                    subject='medicine cabinet' if medicine else 'mirror'; label='width' if key=='width_in' else 'height'
                    if not porch._number(u[key]) or not lo<=u[key]<=hi: return f'Choose a {subject} {label} from {lo} to {hi} in.'
                    if key=='width_in' and u[key]>width: return 'A mirror cannot be wider than its element.'
            if 'model' in u:
                if u['model'] is None: del u['model']
                elif not isinstance(u['model'],str) or not u['model'] or len(u['model'])>200: return 'Choose a Library model.'
            for k,v in defaults.items():
                if u.get(k)==v: del u[k]
            if u['type']==s['upper'] and len(u)==1: del e['upper']
    if 'style' in r:
        if not isinstance(r['style'],dict): return 'Choose valid kitchen run style settings.'
        if any(k in r['style'] for k in ('face_frame','crown')): return 'Face frames and crown are for built-ins and kitchens.'
        for k,v in list(r['style'].items()):
            if k not in ('door','hardware','toe_kick') or (v not in STYLE_OPTIONS[k] if k in STYLE_OPTIONS else not isinstance(v,bool)): return 'Choose valid kitchen run style settings.'
            if v==STYLE_DEFAULTS[k]: del r['style'][k]
        if not r['style']: del r['style']
    if 'uppers' in r:
        if not isinstance(r['uppers'],dict) or set(r['uppers'])-set(BATH_UPPERS): return 'Choose valid bathroom upper settings.'
        for k,v in list(r['uppers'].items()):
            lo,hi,default=BATH_UPPERS[k]; label='bottom' if k=='bottom_in' else 'top'
            if not porch._number(v) or not lo<=v<=hi: return f'Choose a bathroom upper {label} from {lo} to {hi} in.'
            if v==default: del r['uppers'][k]
        if not r['uppers']: del r['uppers']
    if 'materials' in r:
        words='Choose null or a Library material for each bathroom material slot.'
        if not isinstance(r['materials'],dict) or set(r['materials'])-set(BATH_SLOTS): return words
        clean={}
        from services import twin_room_fireplaces as room_fp
        for k,v in r['materials'].items():
            f=dict(host=dict(wall='wall',side='left'),at=0,materials=dict(surround=v))
            if room_fp.record_error(f): return words
            if f.get('materials',{}).get('surround'): clean[k]=f['materials']['surround']
        if clean: r['materials']=clean
        else: del r['materials']
    value.clear(); value.update(r)
    return None


def _library_material_error(value):
    """Validate a run material directly, without constructing another piece."""
    from services.twin_library import material_slot_error
    return 'Choose a Library material.' if material_slot_error(value) else None


def _bath_floor_record_error(value):
    settings='Choose valid freestanding tub settings.'
    if set(value)-{'id','kind','host','at','rotation','elements','materials'}: return settings
    if 'id' in value and (not isinstance(value['id'],str) or not re.fullmatch(r'run:[0-9]+',value['id'])): return 'Choose a kitchen run id like run:0.'
    host=value.get('host')
    if not isinstance(host,dict) or set(host)!={'floor'} or not isinstance(host.get('floor'),str): return settings
    at=value.get('at')
    if not isinstance(at,list) or len(at)!=2 or not all(porch._number(v) for v in at): return 'Choose a finite [x, y] plan position for the tub.'
    if not isinstance(value.get('elements'),list) or len(value['elements'])!=1: return 'A freestanding tub has one element.'
    r=deepcopy(value); e=r['elements'][0]
    if not isinstance(e,dict) or e.get('type')!='freestanding_tub' or set(e)-{'type','width_in','variant','filler','model','faucet_model'}: return settings
    if 'width_in' in e:
        if not porch._number(e['width_in']) or not 54<=e['width_in']<=72: return 'Choose a freestanding tub width from 54 to 72 in.'
        if e['width_in']==66: del e['width_in']
    for key,choices,words in [('variant',('oval','slipper'),'Choose oval or slipper for the tub shape.'),('filler',('left','right','back','none'),'Choose left, right, back or none for the tub filler.')]:
        if key in e:
            if e[key] not in choices: return words
            if e[key]==choices[0]: del e[key]
    if e.get('filler') == 'none':
        e.pop('faucet_model', None)
    for key in ('model','faucet_model'):
        if key in e:
            if e[key] is None: del e[key]
            elif not isinstance(e[key],str) or not e[key] or len(e[key])>200: return 'Choose a Library model.'
    if 'rotation' in r:
        if not porch._number(r['rotation']): return 'Choose a finite tub rotation in degrees.'
        r['rotation']=r['rotation']%360+0
        if r['rotation']==0: del r['rotation']
    if 'materials' in r:
        words='Choose null or a Library material for each freestanding tub material slot.'
        if not isinstance(r['materials'],dict) or set(r['materials'])-{'fixture','hardware'}: return words
        from services.twin_library import normalize_material_slot
        clean={}
        for k,v in r['materials'].items():
            if _library_material_error(v): return words
            material=normalize_material_slot(v, validate_id=False)
            if material: clean[k]=material
        if clean: r['materials']=clean
        else: del r['materials']
    r['at']=[v+0 for v in r['at']]
    value.clear();value.update(r)
    return None


def _table_record_error(value):
    if set(value)-{'id','kind','host','at','rotation','form','materials',*_TABLE_FIELDS}:
        return 'Choose valid table settings.'
    r=deepcopy(value)
    for k,(lo,hi,default) in TABLE_RANGES.items():
        if k in r:
            if not porch._number(r[k]) or not lo<=r[k]<=hi: return f'Choose a table {k[:-3]} from {lo} to {hi} in.'
            if r[k]==default: del r[k]
    if 'legs' in r:
        if r['legs'] not in ('corner','inset'): return 'Choose corner or inset for table legs.'
        if r['legs']=='corner': del r['legs']
    if 'rotation' in r:
        if not porch._number(r['rotation']): return 'Choose a finite island rotation in degrees.'
        r['rotation']=r['rotation']%360+0
        if r['rotation']==0: del r['rotation']
    if 'materials' in r:
        from services.twin_library import normalize_material_slot
        words='Choose null or a Library material for each table material slot.'
        if not isinstance(r['materials'],dict) or set(r['materials'])-set(TABLE_SLOTS): return words
        try: clean={k:normalize_material_slot(v) for k,v in r['materials'].items()}
        except (ValueError,TypeError): return words
        r['materials']={k:v for k,v in clean.items() if v is not None}
        if not r['materials']: del r['materials']
    r['at']=[v+0 for v in r['at']]
    value.clear();value.update(r)
    return None


def floor_piece_frame(building, run):
    """Shared floor-piece coordinate frame and reserved footprint in plan feet."""
    value = {k: deepcopy(v) for k, v in run.items() if k in (*FIELDS, 'id')}
    if not floor_piece(value) or record_error(value):
        return None
    floor_id = value['host']['floor']
    room = next((rm for rm in building.get('rooms', []) if rm.get('id') == floor_id and not _lost(rm)), None)
    if room is None:
        return None
    level = next((l for l in building.get('levels', []) if l.get('id') == room.get('level')), None)
    floor = (level or {}).get('elevation', 0) + (room.get('floor_offset_ft') or 0)
    parsed = kitchen_run(value)
    rad = math.radians(parsed['rotation'])
    c, s = math.cos(rad), math.sin(rad)
    along = [c + 0, s + 0]
    inward = [-s + 0, c + 0]
    if parsed.get('kind')=='bath_floor':
        e=parsed['elements'][0];w=e['width_in']/12;d=32/12
        lo=-10/12 if e['filler']=='left' else 0;hi=w+(10/12 if e['filler']=='right' else 0)
        centre=[v+0 for v in parsed['at']];cx=(lo+hi)/2
        back=-10/12 if e['filler']=='back' else 0;cz=(back+d)/2
        def to_plan(x,z): return [v+(x-cx)*along[i]+(z-cz)*inward[i]+0 for i,v in enumerate(centre)]
        return dict(room=room,level=level,floor=floor,centre=centre,along=along,inward=inward,
                    box=dict(lo=[0,0],hi=[w,d]),counter=dict(lo=[lo,back],hi=[hi,d]),
                    footprint=[to_plan(lo,back),to_plan(hi,back),to_plan(hi,d),to_plan(lo,d)])
    if parsed.get('form')=='table':
        w,d=parsed['length_in']/12,parsed['width_in']/12
        centre=[v+0 for v in parsed['at']]
        def to_plan(x,z): return [v+(x-w/2)*along[i]+(z-d/2)*inward[i]+0 for i,v in enumerate(centre)]
        return dict(room=room,level=level,floor=floor,centre=centre,along=along,inward=inward,
                    box=dict(lo=[0,0],hi=[w,d]),counter=dict(lo=[0,0],hi=[w,d]),
                    footprint=[to_plan(0,0),to_plan(w,0),to_plan(w,d),to_plan(0,d)])
    bw = sum(element_footprint_in(parsed,e) for e in parsed['elements']) / 12
    bd = (24 + (parsed['back']['depth_in'] if parsed['faces']=='both' else 0)) / 12
    ov = (SIZES['counter_depth_in'] - SIZES['base_depth_in']) / 12
    side = parsed['seating']['side']
    so = parsed['seating']['overhang_in'] / 12
    leg_ov = (3.5 + 1.5) / 12
    def end_overhang(end):
        return leg_ov if parsed['ends'][end]=='legs' else ov
    lo_x = -(so if side == 'left' else end_overhang('left'))
    hi_x = bw + (so if side == 'right' else end_overhang('right'))
    lo_z = -ov - max((e.get('forward_in',0) for e in parsed['elements']),default=0)/12
    hi_z = bd + (so if side == 'back' else ov)
    cx, cz = (lo_x + hi_x) / 2, (-ov + hi_z) / 2
    centre = [parsed['at'][0] + 0, parsed['at'][1] + 0]
    def to_plan(ix, iz):
        dx, dz = ix - cx, iz - cz
        return [centre[0] + dx * along[0] + dz * inward[0] + 0,
                centre[1] + dx * along[1] + dz * inward[1] + 0]
    footprint = [to_plan(lo_x, lo_z), to_plan(hi_x, lo_z), to_plan(hi_x, hi_z), to_plan(lo_x, hi_z)]
    return dict(room=room, level=level, floor=floor, centre=centre, along=along, inward=inward,
                box=dict(lo=[0, 0], hi=[bw, bd]),
                counter=dict(lo=[lo_x, lo_z], hi=[hi_x, hi_z]),
                footprint=footprint)


island_frame = floor_piece_frame


def run_span(building,run):
    """Reservation and resolved footprints (including panels); fixed fills may overrun."""
    if floor_piece(run): return None
    widths=[element_footprint_in(run,e) for e in run.get('elements',[])]
    direction=-1 if run['host']['side']=='left' else 1
    start=run['at']
    if run.get('kind') in ('built_in','bath') and run.get('fill'):
        spans=_free_spans(building,run['host']['wall'],run['host']['side'],exclude=run,ignore_fill=True)
        span=next(((a,b) for a,b in spans if a-EPS<=start<=b+EPS),None)
        lo,hi=span if span else (start,start)
        shared=[i for i,e in enumerate(run['elements']) if 'width_in' not in e]
        remaining=(hi-lo)*12-sum(element_footprint_in(run,e) for e in run['elements'] if 'width_in' in e)
        for i in shared: widths[i]=max(0,remaining/len(shared))
        # Keep the free reservation separate from fixed-width gaps/overruns.
        # The frame places every resolved width from its room-facing start.
        return dict(lo_ft=lo,hi_ft=hi,widths_in=widths)
    end=start+direction*sum(widths)/12
    lo,hi=min(start,end),max(start,end)
    if run.get('kind','kitchen')=='kitchen' and isinstance(run.get('extension'),dict):
        ext_ft=run['extension'].get('length_in',EXTENSION_RANGE[2])/12
        if run['extension'].get('end')=='start':
            ea,eb=start,start-direction*ext_ft
        else:
            ea,eb=end,end+direction*ext_ft
        lo,hi=min(lo,ea,eb),max(hi,ea,eb)
    return dict(lo_ft=lo,hi_ft=hi,widths_in=widths)


def run_frame(building, run):
    if floor_piece(run): return None
    value = {k:deepcopy(v) for k,v in run.items() if k in (*FIELDS,'id')}
    if record_error(value): return None
    parsed = kitchen_run(value)
    span=run_span(building,value)
    start=span['hi_ft'] if value['host']['side']=='left' else span['lo_ft']
    frame = wall_face_frame(building, value['host'], start, outside_corners=True)
    if frame is None: return None
    line = wall_face_line(building, value['host'], outside_corners=True)
    direction = -1 if value['host']['side'] == 'left' else 1
    elem_start = start if (value.get('kind') in ('built_in','bath') and value.get('fill')) else value['at']
    cursor = elem_start; elements = []
    for index,(e,inches) in enumerate(zip(parsed['elements'],span['widths_in'])):
        end = cursor + direction*inches/12
        elements.append(dict(index=index,type=e['type'],lo_ft=min(cursor,end),hi_ft=max(cursor,end)))
        cursor = end
    ext = None
    if parsed['kind'] == 'kitchen' and isinstance(parsed.get('extension'), dict):
        ext_ft = parsed['extension']['length_in'] / 12
        if parsed['extension']['end'] == 'start':
            ea, eb = elem_start, elem_start - direction * ext_ft
        else:
            ea, eb = cursor, cursor + direction * ext_ft
        ext = dict(lo_ft=min(ea, eb), hi_ft=max(ea, eb))
    left_ft = min(elem_start, cursor, ext['lo_ft']) if ext else min(elem_start, cursor)
    right_ft = max(elem_start, cursor, ext['hi_ft']) if ext else max(elem_start, cursor)
    width = right_ft - left_ft
    # The authored end can lie on a room boundary or outside the wall. Prefer
    # the midpoint's room and floor, keeping the face at the authored position.
    probe_at = max(line['start']+EPS, min(line['end']-EPS, (left_ft+right_ft)/2))
    probe = wall_face_frame(building, value['host'], probe_at, outside_corners=True)
    if probe and probe['room'] is not None:
        frame.update(room=probe['room'], floor=probe['floor'])
    return {**frame, 'line':line, 'start_ft':start, 'width_ft':width, 'left_ft':left_ft, 'right_ft':right_ft, 'elements':elements, 'extension':ext}


def run_error(building, run):
    value = {k:deepcopy(v) for k,v in run.items() if k in (*FIELDS,'id')}
    if error := record_error(value): return error
    if floor_piece(value):
        return None if island_frame(building, value) is not None else ('Put the tub on a room floor.' if value.get('kind')=='bath_floor' else NO_ISLAND_ROOM)
    frame = run_frame(building, run)
    if frame is None: return CHOOSE_WALL
    if frame['room'] is None: return NO_ROOM
    records=[r for r in building.get('runs',[]) if r.get('id')!=run.get('id')]+[run]
    if any(e.get('faces')=='end' for r in records for e in (r.get('elements') or []) if isinstance(e,dict)):
        probe={**building,'runs':records}
        for c in run_corners(probe):
            if run.get('id') not in (c['owner'],c['other']): continue
            for key in ('owner','other'):
                neighbour=next(r for r in records if r.get('id')==c[key])
                if neighbour['elements'][0 if c[key+'_end']=='start' else -1].get('faces')=='end':
                    return "A turned pantry can't share a corner; turn the corner off or face it front."
    return None


def _lost(record): return record.get('state') in ('ghost','proposal')
def _name(e): return 'Drawers' if e['type'] == 'base' and e.get('variant') == 'drawers' else {**BATH_TYPES,**BUILT_IN_TYPES,**ELEMENT_TYPES}[e['type']]['name']
def _overlap(a,b,c,d): return max(0, min(b,d)-max(a,c))
def _line_span(line,wall,lo,hi,side=None):
    entry=next((e for e in line['walls'] if e['wall']==wall and (side is None or e['side']==side)),None)
    if entry is None: return None
    sign=-1 if entry['reversed'] else 1
    a,b=entry['offset_ft']+sign*lo,entry['offset_ft']+sign*hi
    return min(a,b),max(a,b)

def _host_span(line,record,lo,hi):
    host=record.get('host')
    return _line_span(line,host.get('wall'),lo,hi,host.get('side')) if isinstance(host,dict) and host.get('side') in ('left','right') else None

def _line_ends(building,frame):
    return frame['line']['a_point'], frame['line']['b_point']
def upper_bottom(parsed,e):
    if parsed.get('kind')=='bath': return parsed['uppers']['bottom_in']
    if parsed.get('kind')=='built_in':
        return (element_spec(parsed,e)['top_in'] or 0)+(18 if e['upper']['type'] in ('cabinet','glass','stacked') else 0)
    return SIZES['fridge_height_in'] if e['type']=='fridge' and e['variant']=='bare' else parsed['uppers']['bottom_in']
_upper_bottom = upper_bottom

def stacked_bottom(parsed,e):
    return 72 if e['type']=='fridge' else upper_bottom(parsed,e)

def hood_canopy_sides(parsed,frame,span):
    neighbours=[next((n for n in frame['elements'] if abs(n['hi_ft']-span['lo_ft'])<EPS),None),
                next((n for n in frame['elements'] if abs(n['lo_ft']-span['hi_ft'])<EPS),None)]
    return [dict(element=n['index'] if n is not None else None,
                 clear=n is not None and parsed['elements'][n['index']]['type'] not in ('oven_tower','pantry','fridge','wine_column')) for n in neighbours]


def run_upper_cuts(building, run, counter=False):
    if run.get('kind')=='bath': return []
    f = run_frame(building,run)
    if f is None: return []
    parsed = kitchen_run(run); out=[]
    for e,span in zip(parsed['elements'],f['elements']):
        if e['upper']['type']=='none' or counter and not e['upper'].get('hutch'): continue
        intervals=[(span['lo_ft'],span['hi_ft'])]
        if parsed['kind']=='kitchen' and e['upper']['type']=='chimney_hood':
            out.append(dict(element=span['index'],lo_ft=span['lo_ft'],hi_ft=span['hi_ft'])); continue
        for o in building.get('openings',[]):
            if _lost(o) or o.get('kind')!='window' or not all(porch._number(o.get(k)) for k in ('at','width','head')) or o['head']*12<=(f['floor']-(f['level'] or {}).get('elevation',0))*12+(SIZES['counter_top_in'] if counter else _upper_bottom(parsed,e)): continue
            opening_span=_line_span(f['line'],o.get('wall'),o['at']-o['width']/2,o['at']+o['width']/2)
            if opening_span is None: continue
            lo,hi=opening_span
            remaining=[]
            for a,b in intervals:
                if hi<=a+EPS or lo>=b-EPS:
                    remaining.append((a,b))
                else:
                    remaining.extend(part for part in ((a,min(b,lo)),(max(a,hi),b))
                                     if part[1]-part[0]>=SIZES['minimum_upper_width_in']/12-EPS)
            intervals=remaining
        out.extend(dict(element=span['index'],lo_ft=a,hi_ft=b) for a,b in intervals)
    return out


def run_upper_messages(building,run):
    if run.get('kind')=='bath': return []
    f=run_frame(building,run)
    if f is None: return []
    cuts=run_upper_cuts(building,run); parsed=kitchen_run(run)
    return [f"Upper over the {_name(e).lower()} stops at the window" for e,s in zip(parsed['elements'],f['elements'])
            if e['upper']['type']!='none' and sum(c['hi_ft']-c['lo_ft'] for c in cuts if c['element']==s['index']) < s['hi_ft']-s['lo_ft']-EPS]


def _ends(run,frame):
    return dict(start=frame['right_ft'],end=frame['left_ft']) if run['host']['side']=='left' else dict(start=frame['left_ft'],end=frame['right_ft'])


def upper_depth_in(e):
    return e.get('upper',{}).get('depth_in',15 if e.get('upper',{}).get('type')=='lockers' else 12)


def element_depth_in(p,e):
    if p.get('kind')=='bath': return p.get('depth_in',21)
    depth=e.get('depth_in',element_spec(p,e)['depth_in'])
    if depth is not None: return depth
    k=next(i for i,n in enumerate(p['elements']) if n is e)
    def near(step):
        for j in range(k+step,len(p['elements']) if step>0 else -1,step):
            n=p['elements'][j];d=n.get('depth_in',element_spec(p,n)['depth_in'])
            if d is not None: return d
        return 0
    return max(near(-1),near(1)) or 15


def run_depth(run):
    if run.get('kind')=='bath_floor': return 32
    if run.get('kind')=='bath': return max([run.get('depth_in',21)+1]+[bath_element_depth(run,e) for e in run.get('elements',[])])
    if run.get('kind')=='island' and run.get('form')=='table': return run.get('width_in',36)
    if run.get('kind')=='island': return SIZES['base_depth_in']+(run.get('back',{}).get('depth_in',24) if run.get('faces')=='both' else 0)
    if run.get('kind')!='built_in': return SIZES['base_depth_in']
    p=kitchen_run(run)
    return max((max(element_depth_in(p,e),upper_depth_in(e) if e['upper']['type']!='none' else 0) for e in p['elements']),default=0)
_run_depth = run_depth


def _round_tenth(inches):
    return math.floor(inches * 10 + .5) / 10


def _ccw(poly):
    area2 = sum(a[0]*b[1] - b[0]*a[1] for a, b in zip(poly, poly[1:] + poly[:1]))
    return list(reversed(poly)) if area2 < 0 else poly


def _wall_run_footprint(run, frame):
    forward = max([0] + [e.get('forward_in', 0) for e in run.get('elements', [])])
    depth = (run_depth(run) + forward + (SIZES['counter_depth_in'] - SIZES['base_depth_in']
                               if run.get('kind', 'kitchen') == 'kitchen' else 0)) / 12
    pts = [[frame['face'][j] + frame['along'][j] * (at - frame['start_ft']) + frame['inward'][j] * d for j in (0, 1)]
           for at, d in [(frame['left_ft'], 0), (frame['right_ft'], 0), (frame['right_ft'], depth), (frame['left_ft'], depth)]]
    return _ccw(pts)


def _fireplace_footprint(building, fp):
    if _lost(fp) or not porch._number(fp.get('at')):
        return None
    placement = 'flush' if fp.get('placement') == 'flush' else 'breast'
    parsed = porch.porch_fireplace(fp)
    depth = parsed['depth_ft'] if placement == 'breast' else 0
    if depth <= EPS:
        return None
    frame = wall_face_frame(building, fp.get('host'), fp.get('at'))
    if frame is None:
        return None
    half = parsed['width_ft'] / 2
    pts = [[frame['face'][j] + frame['along'][j] * u + frame['inward'][j] * d for j in (0, 1)]
           for u, d in [(-half, 0), (half, 0), (half, depth), (-half, depth)]]
    return frame['wall'].get('level'), _ccw(pts)


def _sat_overlap_ft(poly_a, poly_b):
    """Minimum penetration depth (ft) between two convex polygons, or 0 if separated."""
    min_ov = math.inf
    for poly in (poly_a, poly_b):
        for a, b in zip(poly, poly[1:] + poly[:1]):
            ex, ey = b[0] - a[0], b[1] - a[1]
            length = math.hypot(ex, ey)
            if length <= EPS:
                continue
            nx, ny = -ey / length, ex / length
            pa = [p[0]*nx + p[1]*ny for p in poly_a]
            pb = [p[0]*nx + p[1]*ny for p in poly_b]
            ov = min(max(pa), max(pb)) - max(min(pa), min(pb))
            if ov <= EPS:
                return 0.0
            if ov < min_ov:
                min_ov = ov
    return 0.0 if min_ov is math.inf else min_ov


def _poly_dist(poly, p):
    return min(_seg_dist(p, a, b) for a, b in zip(poly, poly[1:] + poly[:1]))


def _seg_intersect_t(a, b, c, d):
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    denom = rx * sy - ry * sx
    if abs(denom) <= 1e-12:
        return None
    qpx, qpy = c[0] - a[0], c[1] - a[1]
    t = (qpx * sy - qpy * sx) / denom
    u = (qpx * ry - qpy * rx) / denom
    return t if EPS < t < 1 - EPS and -EPS <= u <= 1 + EPS else None


def _clip_strip_min_v(poly, origin, edge_dir, out, length):
    """Clear distance along `out` from side [0..length] to polygon, or None."""
    pts = [((p[0]-origin[0])*edge_dir[0] + (p[1]-origin[1])*edge_dir[1],
            (p[0]-origin[0])*out[0] + (p[1]-origin[1])*out[1]) for p in poly]
    for bound, sign in ((0.0, 1.0), (length, -1.0)):
        clipped = []
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            da, db = sign * (a[0] - bound), sign * (b[0] - bound)
            if da >= -EPS:
                clipped.append(a)
            if (da < -EPS and db > EPS) or (da > EPS and db < -EPS):
                t = da / (da - db)
                clipped.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        pts = clipped
        if not pts:
            return None
    us = [p[0] for p in pts]
    if max(us) - min(us) <= EPS:
        return None
    vs = [p[1] for p in pts]
    if max(vs) <= -EPS:
        return None
    return 0.0 if min(vs) <= EPS else min(vs)


def _island_fit(building, run):
    f = island_frame(building, run)
    if f is None:
        return []
    parsed=kitchen_run(run)
    issues = []
    if parsed.get('back',{}).get('elements'):
        storage_ends=sum(_storage_end(parsed['ends'][side]) for side in ('left','right'))
        span=max(0,sum(element_footprint_in(parsed,e) for e in parsed['elements'])-storage_ends*parsed['ends'].get('depth_in',12))
        space='space between the end cabinets' if storage_ends else 'island box'
        delta=sum(element_footprint_in(parsed,e) for e in parsed['back']['elements'])-span
        if abs(delta)>=.05:
            inches=_round_tenth(abs(delta))
            issues.append(dict(element=None,kind='overrun' if delta>0 else 'underfill',overrun_in=inches,
                               message=f"Back row {'runs' if delta>0 else 'is'} {inches:g} in {'past' if delta>0 else 'short of'} the {space}."))
    if parsed.get('kind')=='island' and parsed.get('form')!='table':
        needed=sum(_storage_end(parsed['ends'][side]) for side in ('left','right'))*parsed['ends'].get('depth_in',12)-sum(element_footprint_in(parsed,e) for e in parsed['elements'])
        if needed>=.05:
            inches=_round_tenth(needed)
            issues.append(dict(element=None,kind='end',overrun_in=inches,message=f'End cabinets need {inches:g} in more island length.'))
        if parsed['faces']=='both' and EPS < -needed < 6-EPS:
            issues.append(dict(element=None,kind='end',message='The space between the end cabinets is under 6 in; no back cabinet fits.'))
        zone_end=f['box']['hi'][1] if parsed['faces']=='both' and parsed['seating']['side']!='back' else f['counter']['hi'][1]
        for side in ('left','right'):
            if _storage_end(parsed['ends'][side]) and zone_end-SIZES['base_depth_in']/12-(.75/12 if parsed['faces']=='front' else 0)<9/12-EPS:
                issues.append(dict(element=None,kind='end',message=f'No room behind the front run for the {side} end cabinet; it needs 9 in of counter overhang.'))
    noun = 'tub' if parsed.get('kind')=='bath_floor' else 'table' if parsed.get('form') == 'table' else 'island'
    title = noun.capitalize()
    poly = f['room'].get('polygon') or []
    fp = f['footprint']
    level_id = f['room'].get('level')
    # 1. Room polygon containment
    has_room_issue = False
    if len(poly) >= 3:
        out_ft = max((0.0 if _poly_dist(poly, p) <= EPS or _inside(poly, p) else _poly_dist(poly, p)) for p in fp)
        if out_ft <= EPS:
            # Handle concave (L-shaped) rooms where all 4 corners are inside yet an edge crosses outside.
            for a, b in zip(fp, fp[1:] + fp[:1]):
                ts = sorted({0.0, 1.0, *(t for c, d in zip(poly, poly[1:] + poly[:1])
                                         if (t := _seg_intersect_t(a, b, c, d)) is not None)})
                for t0, t1 in zip(ts, ts[1:]):
                    mid = [a[0] + (b[0] - a[0]) * (t0 + t1) / 2, a[1] + (b[1] - a[1]) * (t0 + t1) / 2]
                    if not _inside(poly, mid):
                        d = _poly_dist(poly, mid)
                        if d > out_ft:
                            out_ft = d
        if out_ft * 12 >= .05:
            has_room_issue = True
            inches = _round_tenth(out_ft * 12)
            issues.append(dict(element=None, kind='room', overrun_in=inches,
                               message=f'{title} runs {inches:g} in outside the room.'))
    # Collect level obstacles for overlap and walkway checks.
    xs = [p[0] for p in fp]
    ys = [p[1] for p in fp]
    wall_bounds = [min(xs) - 10, min(ys) - 10, max(xs) + 10, max(ys) + 10]
    wall_rects = list(wall_face_rects(building, level_id, wall_bounds))
    walkway_obstacles = list(wall_rects)
    if not has_room_issue:
        for rect in wall_rects:
            ov = _sat_overlap_ft(fp, rect) * 12
            if ov >= .05:
                inches = _round_tenth(ov)
                issues.append(dict(element=None, kind='overlap', overrun_in=inches,
                                   message=f'{title} overlaps a wall by {inches:g} in.'))
    for other in building.get('runs', []):
        if other is run or (run.get('id') is not None and other.get('id') == run.get('id')) or _lost(other):
            continue
        if floor_piece(other):
            g = island_frame(building, other)
            if g is None or g['room'].get('level') != level_id:
                continue
            obs = g['footprint']
            walkway_obstacles.append(obs)
            ov = _sat_overlap_ft(fp, obs) * 12
            if ov >= .05:
                inches = _round_tenth(ov)
                label = 'another tub' if other.get('kind')=='bath_floor' else 'another table' if other.get('form') == 'table' else 'another island'
                issues.append(dict(element=None, kind='overlap', overrun_in=inches,
                                   message=f'{title} overlaps {label} by {inches:g} in.'))
        else:
            g = run_frame(building, other)
            if g is None or g['wall'].get('level') != level_id:
                continue
            obs = _wall_run_footprint(other, g)
            walkway_obstacles.append(obs)
            ov = _sat_overlap_ft(fp, obs) * 12
            if ov >= (.25+EPS if parsed.get('form')=='table' and other.get('kind','kitchen')=='kitchen' else .05):
                inches = _round_tenth(ov)
                label = 'a built-in' if other.get('kind') == 'built_in' else 'a bathroom run' if other.get('kind') == 'bath' else 'a kitchen run'
                issues.append(dict(element=None, kind='overlap', overrun_in=inches,
                                   message=f'{title} overlaps {label} by {inches:g} in.'))
    for other in building.get('fireplaces', []):
        res = _fireplace_footprint(building, other)
        if res is None or res[0] != level_id:
            continue
        ov = _sat_overlap_ft(fp, res[1]) * 12
        if ov >= .05:
            inches = _round_tenth(ov)
            issues.append(dict(element=None, kind='overlap', overrun_in=inches,
                               message=f'{title} overlaps a fireplace by {inches:g} in.'))
    if parsed.get('kind')=='bath_floor': return issues
    # 3. Walkway clearance on each of the four counter sides.
    p0, p1, p2, p3 = fp
    along, inward = f['along'], f['inward']
    cw = f['counter']['hi'][0] - f['counter']['lo'][0]
    cd = f['counter']['hi'][1] - f['counter']['lo'][1]
    sides = [
        ('front', p0, along, [-inward[0], -inward[1]], cw),
        ('back', p3, along, inward, cw),
        ('left', p0, inward, [-along[0], -along[1]], cd),
        ('right', p1, inward, along, cd),
    ]
    for side_name, origin, edge_dir, out, length in sides:
        best = None
        for obs in walkway_obstacles:
            d = _clip_strip_min_v(obs, origin, edge_dir, out, length)
            if d is not None and (best is None or d < best):
                best = d
        if best is None:
            continue
        gap_in = best * 12
        # _clip_strip_min_v never goes negative (penetration clamps to 0); the SAT pass above reports overlap.
        if 0 <= gap_in <= _PENINSULA_GAP_IN + 1e-4:
            continue
        overrun = _WALKWAY_MIN_IN - gap_in
        if overrun >= .05:
            overrun_r = _round_tenth(overrun)
            gap_r = _round_tenth(_WALKWAY_MIN_IN - overrun_r)
            issues.append(dict(element=None, kind='walkway', overrun_in=overrun_r,
                               message=f'Walkway {_WALKWAY_SIDES[side_name]} the {noun} is {gap_r:g} in; {_WALKWAY_MIN_IN} in is the usual minimum.'))
    return issues


def _corner_pairs(building,include_butts=False):
    frames=[(r,run_frame(building,r)) for r in building.get('runs',[])
            if not _lost(r) and not floor_piece(r) and isinstance(r.get('id'),str) and re.fullmatch(r'run:[0-9]+',r['id'])]
    frames=[(r,f) for r,f in frames if f and f['room']]
    frames.sort(key=lambda pair:int(pair[0]['id'].split(':')[1]))
    result=[]
    for i,(owner,f) in enumerate(frames):
        for other,g in frames[i+1:]:
            if f['wall']['id']==g['wall']['id'] or f['room']['id']!=g['room']['id'] or f['wall'].get('level')!=g['wall'].get('level') or abs(f['along'][0]*g['along'][1]-f['along'][1]*g['along'][0])<1e-4: continue
            # Intersect the actual interior faces, including legacy offsets.
            d=[g['face'][j]-f['face'][j] for j in (0,1)]
            cross=lambda a,b:a[0]*b[1]-a[1]*b[0]
            t=cross(d,g['along'])/cross(f['along'],g['along'])
            corner=[f['face'][j]+t*f['along'][j] for j in (0,1)]
            u=sum((corner[j]-g['face'][j])*g['along'][j] for j in (0,1))
            at_f=_ends(owner,f)['start']+t; at_g=_ends(other,g)['start']+u
            # Only joining wall ends form a corner (not crossing walls).
            distance,fi,gi=min((math.dist(p,q),fi,gi) for fi,p in enumerate(_line_ends(building,f)) for gi,q in enumerate(_line_ends(building,g)))
            if distance>EPS: continue
            # Each wall must extend from the join into the other face's room
            # side. Reflex corners point away from at least one inward vector.
            dot=lambda a,b:sum(a[j]*b[j] for j in (0,1))
            interior_f=[v*(1 if fi==0 else -1) for v in f['along']]
            interior_g=[v*(1 if gi==0 else -1) for v in g['along']]
            if dot(f['inward'],interior_g)<=EPS or dot(g['inward'],interior_f)<=EPS: continue
            ef,af=min(_ends(owner,f).items(),key=lambda item:abs(item[1]-at_f))
            eg,ag=min(_ends(other,g).items(),key=lambda item:abs(item[1]-at_g))
            roomward=(ag-at_g)*(1 if dot(f['inward'],g['along'])>0 else -1)
            depth=_run_depth(owner)/12
            if abs(af-at_f)>1/12+EPS or not -1/12-EPS<=roomward<=depth+1/12+EPS: continue
            if owner.get('kind') in ('built_in','bath') or other.get('kind') in ('built_in','bath'):
                if include_butts: result.append(dict(owner=owner['id'],owner_end=ef,other=other['id'],other_end=eg,corner=corner,butt=True))
                continue
            style=kitchen_run(owner)['corners'][ef]
            elem_w=lambda fr:sum(s['hi_ft']-s['lo_ft'] for s in fr['elements'])
            if style=='lazy_susan' and min(elem_w(f),elem_w(g))<3-EPS: style='blind'
            result.append(dict(owner=owner['id'],owner_end=ef,other=other['id'],other_end=eg,corner=corner,style=style))
    return result


def run_corners(building,butts=False): return _corner_pairs(building,bool(butts))


def run_fit(building,run,corners=None,plan=None):
    if floor_piece(run): return _island_fit(building,run)
    f=run_frame(building,run)
    if f is None or f['room'] is None: return []
    parsed=kitchen_run(run); issues=[]; corner_spans=[]
    if corners is None:
        corners = run_corners(building, butts=True)
    elif any(r.get('kind') in ('built_in','bath') and not _lost(r) for r in building.get('runs',[])) and not any(p.get('butt') for p in corners):
        corners=[*corners,*[p for p in _corner_pairs(building,True) if p.get('butt')]]
    corner_owners = {p['owner'] for p in corners if p['other'] == run.get('id')}
    other_frames = [(other, run_frame(building, other)) for other in building.get('runs', [])
                    if not _lost(other) and not floor_piece(other) and other.get('id') != run.get('id')
                    and (other.get('id') in corner_owners or _host_span(f['line'], other, 0, 0) is not None)]
    run_spans = [span for other, g in other_frames if g
                 and (span := _host_span(f['line'], other, g['left_ft'], g['right_ft'])) is not None]
    opening_spans = []
    for o in building.get('openings', []):
        if _lost(o) or not all(porch._number(o.get(k)) for k in ('at', 'width')):
            continue
        if o.get('kind') == 'window' and not porch._number(o.get('sill')):
            continue
        span = _line_span(f['line'], o.get('wall'), o['at']-o['width']/2, o['at']+o['width']/2)
        if span is not None:
            opening_spans.append((o, span))
    fireplace_spans = []
    for other in building.get('fireplaces', []):
        if _lost(other) or not porch._number(other.get('at')):
            continue
        half = porch.porch_fireplace(other)['width_ft']/2
        span = _host_span(f['line'], other, other['at']-half, other['at']+half)
        if span is not None:
            fireplace_spans.append(span)
    for pair in corners:
        if pair['owner']==run.get('id') and not pair.get('butt'):
            if parsed.get('extension') and parsed['extension']['end']==pair['owner_end']:
                issues.append(dict(element=None,kind='corner',overrun_in=0,message="Counter extension can't turn the corner; end the run with a base cabinet 36 in or wider."))
            else:
                index=0 if pair['owner_end']=='start' else len(parsed['elements'])-1
                element=parsed['elements'][index]
                if not (element['type']=='base' and element['width_in']>=36):
                    issues.append(dict(element=index,kind='corner',overrun_in=0,message=f"{_name(element)} can't turn the corner; end the run with a base cabinet 36 in or wider."))
        if pair['other']!=run.get('id'): continue
        owner, owner_frame = next(((r,g) for r,g in other_frames if r.get('id')==pair['owner']), (None,None))
        if not owner_frame or not owner_frame['room']: continue
        owner_parsed=kitchen_run(owner)
        elements=owner_parsed['elements']
        element=elements[0 if pair['owner_end']=='start' else -1]
        if not pair.get('butt') and ((owner_parsed.get('extension') and owner_parsed['extension']['end']==pair['owner_end']) or not (element['type']=='base' and element['width_in']>=36)): continue
        at=_ends(run,f)['start']+sum((pair['corner'][j]-f['face'][j])*f['along'][j] for j in (0,1))
        toward=(1 if sum(owner_frame['inward'][j]*f['along'][j] for j in (0,1))>0 else -1)*_run_depth(owner)/12
        corner_spans.append((min(at,at+toward),max(at,at+toward),bool(pair.get('butt'))))
    def add(index,kind,inches,words):
        if inches<.05: return
        inches=_round_tenth(inches)
        label='Counter extension' if index is None else _name(parsed['elements'][index])
        issues.append(dict(element=index,kind=kind,overrun_in=inches,message=f'{label} {words.format(inches=f"{inches:g}")}'))
    ceiling=f['room'].get('ceiling') if f['room'].get('flat_ceiling') is not False else None
    if not porch._number(ceiling): ceiling=(f['level'] or {}).get('ceiling')
    ceiling_in=((f['level'] or {}).get('elevation',0)+ceiling-f['floor'])*12 if porch._number(ceiling) else None
    bath=parsed['kind']=='bath'
    wet_top=run_top(building,run)['top_in'] if bath else 108
    built=parsed['kind']=='built_in'
    built_top=run_top(building,run)['top_in'] if built else None
    kitchen_ceiling=run_top(building,{**run,'top':'ceiling'})['top_in'] if not built and any(e['upper']['type'] in ('stacked','chimney_hood') for e in parsed['elements']) else None
    ceiling_limit=(run_top(building,{**run,'top':'ceiling'})['top_in'] if isinstance(run.get('top'),dict) else built_top) if built else ceiling_in
    if (built or bath) and run.get('fill'):
        spans=_free_spans(building,run['host']['wall'],run['host']['side'],exclude=run,ignore_fill=True)
        free=next(((a,b) for a,b in spans if a-EPS<=run['at']<=b+EPS),None)
        if free is None: issues.append(dict(element=0,kind='fill',overrun_in=0,message='No free span at the bathroom position.' if bath else 'No free span at the built-in position.'))
        else:
            add(0,'fill',f['width_ft']*12-(free[1]-free[0])*12,'needs {inches} in more free space.')
        for e,s,raw in zip(parsed['elements'],f['elements'],run['elements']):
            if 'width_in' not in raw:
                minimum=laundry_minimum_in(e) if e['type']=='laundry' else _spec(parsed,e)['width_in'][0]
                opening=(s['hi_ft']-s['lo_ft'])*12-element_footprint_in(parsed,{**e,'width_in':0})
                add(s['index'],'fill',minimum-opening,'needs {inches} in more width to reach its minimum.')
                if e['type']=='laundry' and e['variant']=='single': add(s['index'],'fill',opening-36,'exceeds its maximum width by {inches} in.')
    for e,s in zip(parsed['elements'],f['elements']):
        i=s['index']; lo=s['lo_ft']; hi=s['hi_ft']
        if bath and e['upper']['type']=='mirror' and e['upper'].get('lights'):
            from services.twin_bath_lights import light_entity
            lights=e['upper']['lights']; entities={light_entity(lights,j) for j in range(len(lights['ids']))}; seen=set()
            for other in (plan or {}).get('buildings',[building]):
                for r in other.get('runs',[]):
                    if r.get('kind')!='bath' or r.get('state') in ('ghost','proposal'): continue
                    room=(run_frame(other,r) or {}).get('room')
                    if not room or (other['id']==building['id'] and room['id']==(f.get('room') or {}).get('id')): continue
                    if any(any(light_entity(l,j) in entities for j in range(len(l['ids']))) for e in r.get('elements',[]) if e.get('upper',{}).get('type')=='mirror' and (l:=e['upper'].get('lights'))):
                        key=(other['id'],room['id'])
                        if key not in seen:
                            seen.add(key);issues.append(dict(element=i,kind='switch_share',message=f"These lights share a switch with {room.get('name') or room['id']}."))
        if bath and e['upper']['type']=='mirror' and e['upper'].get('lights') and max(lo,f['line']['start'])+3/12>min(hi,f['line']['end'])-3/12:
            issues.append(dict(element=i,kind='lights',message='The mirror lights cannot be placed; move the mirror inside the wall.'))
        if bath and e['upper']['type'] in ('mirror','medicine') and parsed['uppers']['bottom_in']<parsed['counter_in']+4:
            issues.append(dict(element=i,kind='uppers',message='The mirror starts below the backsplash. Raise the uppers bottom.'))
        if bath and e['upper'].get('lights',{}).get('style')=='pendants' and ceiling_in is not None:
            from services.twin_bath_lights import pendant_min_drop
            target=max(70,parsed['uppers']['bottom_in']+e['upper'].get('height_in',30)-4)
            if ceiling_in-target < pendant_min_drop()*12:
                issues.append(dict(element=i,kind='lights',message='Ceiling too low for the pendant shade target; using the minimum safe drop.'))
        if e['upper']['type']=='microwave':
            height=e['upper'].get('height_in',17)
            for bad,message in zip((parsed['uppers']['bottom_in']+height<66,
                                    parsed['uppers']['height_in']-height<10,abs(e['width_in']-30)>EPS),MICROWAVE_MESSAGES):
                if bad: issues.append(dict(kind='microwave',element=i,message=message))
        add(i,'wall_end',max(f['line']['start']-lo,hi-f['line']['end'],0)*12,'runs {inches} in past the wall end.')
        tall=e['type'] in ('oven_tower','pantry','wine_column') or e['type']=='fridge' and e['variant']=='panel'
        base=e['type'] not in ('oven_tower','pantry','fridge','wine_column')
        upper_top=built_top if built else parsed['uppers']['top_in'] if bath else parsed['uppers']['bottom_in']+parsed['uppers']['height_in']
        top=upper_top if tall or e['upper']['type']!='none' else SIZES['fridge_height_in'] if e['type']=='fridge' else SIZES['counter_top_in']+SIZES['counter_thickness_in']
        if parsed['style'].get('crown') and (tall or e['upper']['type']!='none'): top+=SIZES['crown_in']
        if e['type']=='fridge' and e['variant']=='bare': top=max(top,SIZES['fridge_height_in'])
        if not built:
            neighbours=parsed['elements'][max(0,i-1):i]+parsed['elements'][i+1:i+2]
            if e['upper']['type']=='chimney_hood' or e['upper']['type']=='filler' and any(n['upper']['type']=='stacked' for n in neighbours):
                top=kitchen_ceiling
            if e['upper']['type']=='floating_shelf': top=upper_bottom(parsed,e)+18+(2 if e['type']=='fridge' else 0)
            if e['upper']['type']=='chimney_hood':
                for side in hood_canopy_sides(parsed,f,s):
                    if not side['clear']:
                        issues.append(dict(element=i,kind='run' if side['element'] is None else 'corner',overrun_in=3,message='The hood canopy needs 3 in beside it.'))
        lower_top=None
        if built:
            lower_top=_spec(parsed,e)['top_in']
            if lower_top is None: lower_top=built_top
            if e['type']=='hook_rail': lower_top=HOOK_RAIL_BAND_IN[1]
            top=built_top if e['upper']['type']!='none' else lower_top
        if bath: top=bath_element_top(parsed,e,wet_top)
        for o,span in opening_spans:
            overlap=_overlap(lo,hi,*span)
            if overlap<=EPS: continue
            if o.get('kind')!='window': add(i,'door',overlap*12,'overlaps a door by {inches} in.')
            elif bath:
                off=(f['floor']-(f['level'] or {}).get('elevation',0))*12; sill=o['sill']*12-off; head=o.get('head',math.inf)*12-off
                if any(b>sill+EPS and a<head-EPS for a,b in bath_bands(parsed,e,wet_top)): add(i,'window',overlap*12,'crosses a window by {inches} in.')
            elif built:
                sill=o['sill']*12-(f['floor']-(f['level'] or {}).get('elevation',0))*12
                head=o.get('head',math.inf)*12-(f['floor']-(f['level'] or {}).get('elevation',0))*12
                lower_bottom=HOOK_RAIL_BAND_IN[0] if e['type']=='hook_rail' else 0
                if lower_top>sill+EPS and head>lower_bottom+EPS:
                    if e['type'] in ('tall','bookcase','filler') or e['type']=='laundry' and e['variant']=='stacked': add(i,'window',overlap*12,'crosses a window by {inches} in.')
                    else: add(i,'sill',lower_top-sill,'needs a window sill {inches} in higher.')
            else:
                if base: add(i,'sill',SIZES['counter_top_in']+SIZES['counter_thickness_in']+(f['floor']-(f['level'] or {}).get('elevation',0))*12-o['sill']*12,'needs a window sill {inches} in higher.')
                offset=(f['floor']-(f['level'] or {}).get('elevation',0))*12
                if e['upper']['type']=='chimney_hood' and o.get('head',math.inf)*12>offset+66 and o['sill']*12<offset+kitchen_ceiling:
                    add(i,'window',overlap*12,'crosses a window by {inches} in.')
        if not built and e['upper']['type']=='stacked':
            add(i,'ceiling',stacked_bottom(parsed,e)+24-kitchen_ceiling,'needs a ceiling {inches} in higher.')
            if e['type']=='oven_tower' or e['type']=='wine_column' and e.get('model'):
                nominal=84 if e['type']=='wine_column' or e.get('variant')=='double_oven' else 72
                split=kitchen_ceiling-min(18,(kitchen_ceiling-parsed['uppers']['bottom_in'])/3)
                deficit=nominal-split
                if deficit>EPS:
                    # Include the split's movement when the ceiling rises.
                    inches=math.ceil(nominal+min(18,(nominal-parsed['uppers']['bottom_in'])/2)-kitchen_ceiling-EPS)
                    subject='ovens' if e['type']=='oven_tower' else 'wine column'
                    issues.append(dict(element=i,kind='ceiling',overrun_in=inches,appliance=True,message=f'{_name(e)} needs a ceiling {inches} in higher for its {subject}.'))
        elif not built and e['upper']['type']=='chimney_hood': add(i,'ceiling',83-kitchen_ceiling,'needs a ceiling {inches} in higher.')
        elif ceiling_limit is not None: add(i,'ceiling',max(top,built_top if built and isinstance(run.get('top'),dict) else top)-ceiling_limit,'passes the ceiling by {inches} in.')
        for span in fireplace_spans:
            add(i,'fireplace',_overlap(lo,hi,*span)*12,'overlaps a fireplace by {inches} in.')
        for span in run_spans:
            add(i,'run',_overlap(lo,hi,*span)*12,'overlaps another run by {inches} in.')
        for a,b,butt in corner_spans:
            add(i,'corner',_overlap(lo,hi,a,b)*12,'overlaps the corner run by {inches} in.' if butt else 'overlaps the corner cabinet by {inches} in.')
    if f['extension']:
        lo, hi = f['extension']['lo_ft'], f['extension']['hi_ft']
        add(None, 'wall_end', max(f['line']['start']-lo, hi-f['line']['end'], 0)*12, 'runs {inches} in past the wall end.')
        for o, span in opening_spans:
            if o.get('kind') != 'window':
                add(None, 'door', _overlap(lo, hi, *span)*12, 'overlaps a door by {inches} in.')
        for span in fireplace_spans:
            add(None, 'fireplace', _overlap(lo, hi, *span)*12, 'overlaps a fireplace by {inches} in.')
        for span in run_spans:
            add(None, 'run', _overlap(lo, hi, *span)*12, 'overlaps another run by {inches} in.')
        for a, b, butt in corner_spans:
            add(None, 'corner', _overlap(lo, hi, a, b)*12, 'overlaps the corner run by {inches} in.' if butt else 'overlaps the corner cabinet by {inches} in.')
    if bath: issues.extend(_bath_clearance(building,run,parsed,f))
    return issues


def bath_element_depth(p,e):
    if e['type']=='toilet': return 22 if e.get('variant')=='wall_hung' else 28
    if e['type']=='tub': return e.get('depth_in',30)
    if e['type']=='shower': return e.get('depth_in',36)
    return p.get('depth_in',21)+1

def bath_bands(p,e,wet_top=108):
    if e['type']=='tub': return [(0,34 if e.get('variant')=='drop_in' else 84)]
    if e['type']=='shower': return [(0,wet_top)]
    bands=[(0,48 if e.get('variant')=='wall_hung' else 30)] if e['type']=='toilet' else [(0 if e.get('variant')=='floor' else p['counter_in'],p['uppers']['top_in'])] if e['type']=='tower' else [(12 if e.get('variant')=='floating' else 0,p['counter_in']+4)]
    if e['upper']['type'] in ('mirror','medicine'): bands.append((p['uppers']['bottom_in'],p['uppers']['bottom_in']+e['upper']['height_in']))
    if e['upper']['type']=='shelf': bands.append((p['uppers']['bottom_in']+18,p['uppers']['bottom_in']+19.5))
    return bands

def bath_element_top(p,e,wet_top=108): return max(b for a,b in bath_bands(p,e,wet_top))

# Insets are at most 0.5 in, so width-4 binds; the interior term documents the glass and tile insets.
def shower_door_in(s,f):
    width=(s['hi_ft']-s['lo_ft'])*12
    left=.5 if abs(s['lo_ft']-f['line']['start'])<=1/12+EPS else .375
    right=.5 if abs(s['hi_ft']-f['line']['end'])<=1/12+EPS else .375
    return min(width-4,30,width-left-right-2)

def shower_layout(e,s,f):
    """Mirror showerLayout: inches along each finished wall, before rendering."""
    def tiled(wall):
        return wall=='back' or wall=='left' and abs(s['lo_ft']-f['line']['start'])<=1/12+EPS or wall=='right' and abs(s['hi_ft']-f['line']['end'])<=1/12+EPS
    left=s['lo_ft']*12+(.5 if tiled('left') else .375)
    right=s['hi_ft']*12-(.5 if tiled('right') else .375)
    back=.5; front=e.get('depth_in',36)-.375
    fixtures=[]
    for index,v in enumerate(e.get('fixtures',[])):
        if v['wall']!='ceiling' and not tiled(v['wall']): continue
        length=right-left if v['wall']=='back' else front-back
        at=max(4,min(length-4,v.get('at_in',length/2)))
        x=left+at if v['wall']=='back' else (left+right)/2 if v['wall']=='ceiling' else left if v['wall']=='left' else right
        z=back if v['wall']=='back' else back+at
        extent={'head':[3,77,83],'handheld':[3,30,68],'body_spray':[1,35,53],'rain':[6,0,0]}.get(v['kind'])
        fixtures.append(dict(v,index=index,at=at,x=x,z=z,extent=extent))
    valves=[]
    for v in fixtures:
        if v['kind']=='valve' or v['kind'] in ('head','handheld') and not any(o['kind']!='valve' and o['wall']==v['wall'] and abs(o['at']-v['at'])<=8+EPS for o in valves): valves.append(v)
    overlaps=[]
    for wall in ('back','left','right','ceiling'):
        if any(v['wall']==wall and v['extent'] and o['wall']==wall and o['extent'] and abs(v['at']-o['at'])<v['extent'][0]+o['extent'][0]-EPS and (wall=='ceiling' or min(v['extent'][2],o['extent'][2])-max(v['extent'][1],o['extent'][1])>EPS)
               for i,v in enumerate(fixtures) for o in fixtures[i+1:]): overlaps.append(wall)
    return dict(left=left,right=right,back=back,front=front,tiled=tiled,fixtures=fixtures,valves=valves,overlaps=overlaps)


def _bath_clearance(building,run,p,f):
    obstacles=list(wall_face_rects(building,f['room']['level']))
    for other in building.get('runs',[]):
        if other.get('id')==run.get('id') or _lost(other): continue
        if floor_piece(other):
            g=island_frame(building,other)
            if g and g['room']['level']==f['room']['level']: obstacles.append(g['footprint'])
        else:
            g=run_frame(building,other)
            if g and g.get('room') and g['room']['level']==f['room']['level']: obstacles.append(_wall_run_footprint(other,g))
    for fp in building.get('fireplaces',[]):
        if _lost(fp): continue
        hit=_fireplace_footprint(building,fp)
        if hit and hit[0]==f['room']['level']: obstacles.append(hit[1])
    issues=[]
    for s in f['elements']:
        e=p['elements'][s['index']]; depth=bath_element_depth(p,e); width=(s['hi_ft']-s['lo_ft'])*12
        origin=[v+(s['lo_ft']-f['start_ft'])*f['along'][j]+depth/12*f['inward'][j] for j,v in enumerate(f['face'])]
        ds=[_clip_strip_min_v(poly,origin,f['along'],f['inward'],width/12) for poly in obstacles]
        def warn(message): issues.append(dict(element=s['index'],kind='clearance',message=message))
        if e['type'] in ('vanity','vessel_vanity','knee','toilet') and any(d is not None and d*12<21-EPS for d in ds):
            warn('Under 21 in of space in front of the toilet.' if e['type']=='toilet' else 'Under 21 in of space in front of the vanity.')
        if e['type']=='shower' and (e.get('variant')!='walk_in' or e.get('front')=='door'):
            swing=shower_door_in(s,f)
            if any(d is not None and d*12<swing-EPS for d in ds): warn(f'The shower door needs {_round_tenth(swing):g} in to swing open.')
        if e['type']=='shower':
            layout=shower_layout(e,s,f)
            if e.get('bench'):
                bench=e['bench']
                if not layout['tiled'](bench['wall']): issues.append(dict(element=s['index'],kind='bench',message='A bench needs a tiled wall; that side is glass.'))
                elif (layout['front']-layout['back'] if bench['wall']=='back' else layout['right']-layout['left'])-bench.get('depth_in',15)<24-EPS: warn('The bench leaves under 24 in to stand.')
            if any(v['wall']!='ceiling' and not layout['tiled'](v['wall']) for v in e.get('fixtures',[])): issues.append(dict(element=s['index'],kind='fixture',message='A fixture needs a tiled wall; that side is glass.'))
            for wall in layout['overlaps']: warn(f'Two fixtures overlap on the {wall} wall.')
        if e['type']=='toilet':
            if e.get('variant')=='wall_hung' and e['upper']['type']=='medicine' and p['uppers']['bottom_in']<46-EPS and p['uppers']['bottom_in']+e['upper']['height_in']>40+EPS:
                warn('The medicine cabinet covers the flush plate.')
            center=(s['lo_ft']+s['hi_ft'])/2
            side_origin=[v+width/24*f['along'][j] for j,v in enumerate(origin)]
            side=False
            for sign in (-1,1):
                side_obstacles=[poly for poly in obstacles if all(sum((v-side_origin[j])*f['along'][j]*sign for j,v in enumerate(pt))>=-EPS for pt in poly)]
                distances=[_clip_strip_min_v(poly,side_origin,f['inward'],[v*sign for v in f['along']],21/12) for poly in side_obstacles]
                if any(d is not None and d*12<15-EPS for d in distances): side=True
            for other in f['elements']:
                n=p['elements'][other['index']]
                if other['index']==s['index'] or n['type'] not in ('tub','shower','tower','vanity','vessel_vanity'): continue
                # Vanities are already deeper than the counter; taller than 34 in is the meaningful gate.
                if bath_element_depth(p,n)<=p['depth_in']+EPS or bath_element_top(p,n)<=34+EPS: continue
                if max(other['lo_ft']-center,center-other['hi_ft'],0)*12<15-EPS: side=True
            if side: warn('Under 15 in from the toilet centre to the side.')
    return issues

def bath_preset(building,wall,side,name,at=None):
    if name not in BATH_PRESETS: raise ValueError('Choose single_vanity, double_vanity, vanity_tower, toilet, alcove_tub, walk_in_shower or tub_shower.')
    elements=([dict(type='vanity',width_in=72,sinks=2,upper=dict(type='mirror',width_in=68))] if name=='double_vanity' else
              [dict(type='vanity',width_in=48),dict(type='tower',width_in=18)] if name=='vanity_tower' else
              [dict(type='toilet',width_in=30)] if name=='toilet' else [dict(type='shower',width_in=48,variant='walk_in')] if name=='walk_in_shower' else
              [dict(type='tub',width_in=60,**(dict(shower='glass') if name=='tub_shower' else {}))] if name in ('alcove_tub','tub_shower') else [dict(type='vanity',width_in=36)])
    width=sum(e['width_in'] for e in elements)/12
    pos=default_run_at(building,wall,side,width) if at is None else at
    r=dict(kind='bath',host=dict(wall=wall,side=side),at=pos if pos is not None else 0,elements=elements)
    error=record_error(r) or run_error(building,r)
    if error: raise ValueError(error)
    return [r]

def _free_spans(building,wall,side,exclude=None,ignore_fill=False):
    f=wall_face_line(building,dict(wall=wall,side=side), outside_corners=True)
    if not f: return []
    blocked=[]
    for o in building.get('openings',[]):
        if not _lost(o) and o.get('kind')!='window' and all(porch._number(o.get(k)) for k in ('at','width')):
            span=_line_span(f,o.get('wall'),o['at']-o['width']/2,o['at']+o['width']/2)
            if span is not None: blocked.append(span)
    for o in building.get('fireplaces',[]):
        if not _lost(o) and porch._number(o.get('at')):
            half=porch.porch_fireplace(o)['width_ft']/2
            span=_host_span(f,o,o['at']-half,o['at']+half)
            if span is not None: blocked.append(span)
    for o in building.get('runs',[]):
        if o is exclude or exclude and o.get('id') is not None and o.get('id')==exclude.get('id'): continue
        if floor_piece(o): continue
        if ignore_fill and o.get('kind') in ('built_in','bath') and o.get('fill'): continue
        if not _lost(o) and (g:=run_frame(building,o)):
            span=_host_span(f,o,g['left_ft'],g['right_ft'])
            if span is not None: blocked.append(span)
    cursor=f['start']; spans=[]
    for a,b in sorted(blocked)+[(f['end'],f['end'])]:
        stop=min(a,f['end'])
        if stop>cursor+EPS and wall_face_frame(building,dict(wall=wall,side=side),(cursor+stop)/2, outside_corners=True)['room']:
            spans.append((cursor,stop))
        cursor=max(cursor,b)
    return spans


def run_top(building,run):
    """Top above the room floor, and whether the room has a vaulted ceiling."""
    f=run_frame(building,run)
    if not f or not f['room']: return None
    vaulted=f['room'].get('flat_ceiling') is False
    authored=run.get('top')
    if isinstance(authored,dict): return dict(top_in=authored['height_in'],vaulted=vaulted)
    ceiling=f['room'].get('ceiling') if not vaulted else None
    if not porch._number(ceiling): ceiling=(f['level'] or {}).get('ceiling',9)
    top=((f['level'] or {}).get('elevation',0)+ceiling-f['floor'])*12
    from services.twin_model_supports import frame_point, is_supported
    from services.twin_roof_issues import _planes
    from services.twin_model_roofs import to_sections
    # Python also accepts authored roofs via to_sections; JS receives derived roof.sections.
    sections=(building.get('roof') or {}).get('sections')
    if sections is None: sections=[s for r in building.get('roofs',[]) if not _lost(r) for s in to_sections(r)]
    depth=_run_depth(run)/12
    polygon=[[f['face'][j]+f['along'][j]*(at-_ends(run,f)['start'])+f['inward'][j]*d for j in (0,1)]
             for at,d in [(f['left_ft'],0),(f['right_ft'],0),(f['right_ft'],depth),(f['left_ft'],depth)]]
    heights=[]
    for section in sections:
        if _lost(section) or not section.get('rect'): continue
        # Mirror ceiling_slots.roofLowersCeiling: thickness below a bearing
        # above the flat ceiling belongs to the wall, not the room interior.
        plate=section.get('plate')
        if not vaulted and (plate is None or plate >= (f['level'] or {}).get('elevation',0)+ceiling): continue
        poly=[frame_point(section,p,inverse=True) for p in polygon]
        rect=section['rect']
        # Clip the footprint to each roof, so a low point inside the run
        # (including an eave or slope bevel) is included exactly.
        for axis,edge,sign in [(0,rect[0],1),(0,rect[2],-1),(1,rect[1],1),(1,rect[3],-1)]:
            clipped=[]
            for a,b in zip(poly,poly[1:]+poly[:1]):
                da,db=sign*(a[axis]-edge),sign*(b[axis]-edge)
                if da>=-EPS: clipped.append(a)
                if (da<0)!=(db<0): clipped.append([a[j]+(b[j]-a[j])*da/(da-db) for j in (0,1)])
            poly=clipped
        area2=abs(sum(p[0]*q[1]-q[0]*p[1] for p,q in zip(poly,poly[1:]+poly[:1]))) if len(poly)>=3 else 0
        if area2<=EPS: continue
        planes=_planes({**section,'pitch':section.get('pitch',0)})
        thickness=(section.get('thickness_ft',.25) if is_supported(section) else .25) if not vaulted else .25
        for p in poly:
            height=min(a*p[0]+b*p[1]+c-thickness*(1 if vaulted else math.hypot(a,b,1))-.02 for a,b,c in planes)
            if height>f['floor']+EPS: heights.append(height)
    if heights:
        roof_top=(min(heights)-f['floor'])*12
        top=roof_top if vaulted else min(top,roof_top)
    return dict(top_in=top,vaulted=vaulted)


def built_in_preset(building,wall,side,name,at=None):
    """Return editable authored records; refusals are ValueError sentences."""
    wall=wall.get('id') if isinstance(wall,dict) else wall
    if name not in BUILT_IN_PRESETS: raise ValueError('Choose a built-in preset.')
    host=dict(wall=wall,side=side); line=wall_face_line(building,host, outside_corners=True)
    if not line: raise ValueError('Choose a wall for the built-in.')
    if at is not None and not porch._number(at): raise ValueError('Choose a finite built-in position.')
    probe=at if at is not None else (line['start']+line['end'])/2
    if name=='fireplace_alcoves':
        fires=[]
        for fire in building.get('fireplaces',[]):
            if _lost(fire) or not porch._number(fire.get('at')): continue
            half=porch.porch_fireplace(fire)['width_ft']/2
            span=_host_span(line,fire,fire['at']-half,fire['at']+half)
            if span: fires.append(span)
        if not fires: raise ValueError('Put a fireplace on this wall face before adding fireplace alcoves.')
        lo,hi=min(fires,key=lambda s:abs((s[0]+s[1])/2-probe))
        spans=_free_spans(building,wall,side)
        left=next((s for s in reversed(spans) if s[1]<=lo+EPS), (lo,lo))
        right=next((s for s in spans if s[0]>=hi-EPS), (hi,hi))
        return [dict(kind='built_in',host=deepcopy(host),at=(a+b)/2,fill=True,
                     elements=[dict(type='cabinet',variant='doors',upper=dict(type='shelf'))]) for a,b in (left,right)]
    elements={
        'bookcase_wall':[dict(type='bookcase'),dict(type='media',width_in=60,upper=dict(type='panel')),dict(type='bookcase')],
        'mudroom_bench':[dict(type='seat',width_in=48,variant='cubbies',upper=dict(type='lockers'))],
        'laundry_wall':[dict(type='tall'),dict(type='laundry',width_in=60,variant='side_by_side',upper=dict(type='cabinet')),dict(type='tall')],
        'nook_bench':[dict(type='seat',width_in=60,variant='drawers',upper=dict(type='stacked'))],
        'window_seat':[dict(type='seat',width_in=48,variant='drawers')],
        'desk':[dict(type='cabinet',width_in=18,variant='drawers',upper=dict(type='shelf')),dict(type='desk',width_in=42,upper=dict(type='shelf')),dict(type='cabinet',width_in=18,variant='drawers',upper=dict(type='shelf'))],
        'hook_rail':[dict(type='hook_rail',width_in=36)]}[name]
    r=dict(kind='built_in',host=host,at=probe,elements=elements)
    if name in ('bookcase_wall','laundry_wall'): r['fill']=True
    if name=='mudroom_bench': r['top']=dict(height_in=84)
    if name=='laundry_wall': r['style']=dict(crown=True)
    if name=='hook_rail': r['style']=dict(face_frame=False)
    width=sum(element_footprint_in(r,e) for e in elements)/12
    if at is None:
        if r.get('fill'): r['at']=_default_fill_at(building,wall,side,line)
        else:
            position=default_run_at(building,wall,side,width)
            r['at']=position if position is not None else (line['end'] if side=='left' else line['start'])
    if name=='window_seat':
        windows=[s for o in building.get('openings',[]) if not _lost(o) and o.get('kind')=='window' and porch._number(o.get('at'))
                 and (s:=_line_span(line,o.get('wall'),o['at'],o['at'])) is not None]
        if windows:
            centre=min(windows,key=lambda s:abs(s[0]-probe))[0]
            r['at']=centre+(width/2 if side=='left' else -width/2)
    return [r]


def _widest_span(building,wall,side='left',width_ft=0):
    wall=wall.get('id') if isinstance(wall,dict) else wall
    spans=[s for s in _free_spans(building,wall,side) if s[1]-s[0]>=width_ft-EPS]
    if not spans: return None
    # Equal spans: choose the leftmost as seen from the room.
    return max(spans,key=lambda s:(s[1]-s[0],s[1] if side=='left' else -s[0]))


def default_run_at(building,wall,side='left',width_ft=3):
    span=_widest_span(building,wall,side,width_ft)
    return (span[1] if side=='left' else span[0]) if span else None


def _default_fill_at(building,wall,side='left',line=None):
    span=_widest_span(building,wall,side,0)
    if span: return (span[0]+span[1])/2
    line=wall_face_line(building,dict(wall=wall,side=side), outside_corners=True) if line is None else line
    return (line['start']+line['end'])/2 if line else 0


def default_run_elements(span_ft):
    elements=[dict(type='sink',width_in=36),dict(type='dishwasher',width_in=24),dict(type='base',width_in=18,variant='drawers')]
    return elements if span_ft>=sum(element_footprint_in({},e) for e in elements)/12-EPS else [dict(type='base',width_in=36)]


def default_island_elements(short_side_ft):
    return default_run_elements(float('inf') if short_side_ft >= 10 - EPS else 0)


def fill_off_at(building, run, width_ft=None):
    """Anchor `at` when turning Fill off: prefer the end touching a fireplace or another run."""
    span = run_span(building, run)
    if span is None:
        return run.get('at', 0)
    lo, hi = span['lo_ft'], span['hi_ft']
    side = run['host']['side']
    if hi - lo <= EPS:
        return hi if side == 'left' else lo
    if width_ft is None:
        p = kitchen_run({**run, 'fill': False})
        width_ft = sum(element_footprint_in(p,e) for e in p['elements']) / 12
    line = wall_face_line(building, run['host'], outside_corners=True)
    obstacles = []
    if line:
        for o in building.get('fireplaces', []):
            if not _lost(o) and porch._number(o.get('at')):
                half = porch.porch_fireplace(o)['width_ft'] / 2
                sp = _host_span(line, o, o['at'] - half, o['at'] + half)
                if sp is not None:
                    obstacles.append(sp)
        for o in building.get('runs', []):
            if o is run or (run.get('id') is not None and o.get('id') == run.get('id')):
                continue
            if _lost(o) or floor_piece(o) or (o.get('kind') == 'built_in' and o.get('fill')):
                continue
            g = run_frame(building, o)
            if g and (sp := _host_span(line, o, g['left_ft'], g['right_ft'])) is not None:
                obstacles.append(sp)
    at_lo = any(abs(b - lo) <= EPS for _, b in obstacles)
    at_hi = any(abs(a - hi) <= EPS for a, _ in obstacles)
    if at_lo and not at_hi:
        return lo + width_ft if side == 'left' else lo
    if at_hi and not at_lo:
        return hi if side == 'left' else hi - width_ft
    return hi if side == 'left' else lo


def _polygon_centroid(poly):
    if not poly:
        return [0, 0]
    area2 = 0.0; cx = 0.0; cy = 0.0
    for a, b in zip(poly, poly[1:] + poly[:1]):
        cr = a[0] * b[1] - b[0] * a[1]
        area2 += cr; cx += (a[0] + b[0]) * cr; cy += (a[1] + b[1]) * cr
    if abs(area2) > 1e-8:
        return [cx / (3 * area2) + 0, cy / (3 * area2) + 0]
    return [sum(p[0] for p in poly) / len(poly) + 0, sum(p[1] for p in poly) / len(poly) + 0]


def _resolve_room(building, ref):
    if not isinstance(ref, str):
        return ref
    rooms = [rm for rm in building.get('rooms', []) if not _lost(rm)]
    if any(rm.get('id') == ref for rm in rooms):
        return ref
    matches = [rm for rm in rooms if (rm.get('name') or '').lower() == ref.lower()]
    if len(matches) == 1:
        return matches[0]['id']
    if len(matches) > 1:
        porch._fail(f'More than one room is named {ref}; use its room id.')
    return ref


def _kind_change_error(old_kind, new_kind):
    labels = dict(kitchen=('A kitchen', 'a kitchen'), built_in=('A built-in', 'a built-in'), island=('An island', 'an island'), bath=('A bathroom','a bathroom'), bath_floor=('A tub','a tub'))
    return f"{labels[old_kind][0]} can't become {labels[new_kind][1]}. Delete it and add {labels[new_kind][1]} instead."


def next_id(building):
    used={r.get('id') for r in building.get('runs',[])}; n=0
    while f'run:{n}' in used: n+=1
    return f'run:{n}'


def validate_target(model,op):
    b=next((b for b in model['buildings'] if b['id']==op.get('building')),None)
    if b is None: porch._fail('That building is missing.')
    index=None
    if op['op']!=OPS[0]:
        index=next((i for i,r in enumerate(b.get('runs',[])) if r.get('id')==op.get('run')),None)
        if index is None: porch._fail('That kitchen or built-in is missing.')
    return b,index


def apply_op(model,op,actor='person'):
    from services.twin_model_ops import _person
    b,index=validate_target(model,op); records=deepcopy(b.get('runs',[])); adding=op['op']==OPS[0]
    if adding and op.get('preset') is not None:
        if (op.get('kind') if op.get('kind') is not None else 'built_in') not in ('built_in','bath'): porch._fail('Choose built_in or bath for a preset.')
        host=op.get('host') if op.get('host') is not None else dict(wall=op.get('wall'),side=op.get('side') if op.get('side') is not None else 'left')
        if not isinstance(host,dict): porch._fail('Choose a wall and side for the built-in.')
        try: presets=(bath_preset if op.get('kind')=='bath' else built_in_preset)(b,host.get('wall'),host.get('side'),op['preset'],op.get('at'))
        except ValueError as error: porch._fail(str(error))
        trial=deepcopy(b); words=[]
        for i,preset in enumerate(presets):
            member={**op,**preset};member.pop('preset',None);member.pop('id',None)
            member.update({k:deepcopy(op[k]) for k in FIELDS if k in op and k not in ('host','at') and not (k=='kind' and op[k] is None)})
            if i==0 and op.get('id') is not None: member['id']=op['id']
            words.append(apply_op(dict(buildings=[trial]),member,actor))
        b['runs']=trial['runs']
        return ' '.join(words)
    if op['op']==OPS[2]: r=records.pop(index)
    else:
        previous = {} if adding else records[index]
        current_kind = previous.get('kind') or 'kitchen'
        if _table_cabinets({**op,'kind':op.get('kind',current_kind),'form':op.get('form',previous.get('form'))}): porch._fail(TABLE_NO_CABINETS)
        if not adding and not any(k in op for k in FIELDS) and not (floor_piece(previous) and 'room' in op):
            porch._fail('Choose kitchen run settings to change.')
        if not adding and 'kind' in op and op['kind'] in ('kitchen','built_in','island','bath','bath_floor'):
            if op['kind']!=current_kind:
                porch._fail(_kind_change_error(current_kind, op['kind']))
        r={} if adding else {k:deepcopy(v) for k,v in previous.items() if k in (*FIELDS,'id')}
        if current_kind=='island' and 'form' in op and op['form']!=previous.get('form','island'):
            inactive=('elements','style','faces','seating','ends','back','uppers','corners','fill','top','extension') if op['form']=='table' else _TABLE_FIELDS
            for k in (*inactive,'materials'): r.pop(k,None)
        r.update({k:deepcopy(op[k]) for k in FIELDS if k in op})
        if _table_cabinets({**op,'kind':r.get('kind'),'form':r.get('form')}): porch._fail(TABLE_NO_CABINETS)
        is_island = floor_piece(r)
        if not adding and is_island and 'room' in op and 'host' not in op:
            r['host'] = dict(floor=_resolve_room(b, op['room']))
        if adding:
            r['id']=op.get('id') if op.get('id') is not None else next_id(b)
            if is_island:
                if op.get('host') is not None:
                    r['host'] = deepcopy(op['host'])
                    if isinstance(r['host'], dict) and isinstance(r['host'].get('floor'), str):
                        r['host']['floor'] = _resolve_room(b, r['host']['floor'])
                else:
                    room_ref = op.get('room') if op.get('room') is not None else op.get('floor')
                    r['host'] = dict(floor=_resolve_room(b, room_ref)) if room_ref is not None else {}
            else:
                r['host']=deepcopy(op.get('host') if op.get('host') is not None else dict(wall=op.get('wall'),side=op.get('side') if op.get('side') is not None else 'left'))
            if any(o.get('id')==r['id'] for o in records): porch._fail('That kitchen run id is already in use.')
            host=r['host']
            if 'elements' not in r and not is_island:
                spans=_free_spans(b,host.get('wall'),host.get('side')) if isinstance(host,dict) else []
                r['elements']=[dict(type='vanity')] if r.get('kind')=='bath' else [dict(type='cabinet')] if r.get('kind')=='built_in' else default_run_elements(max((z-a for a,z in spans),default=0))
        if adding and r.get('kind')=='bath_floor' and 'elements' not in r: r['elements']=[dict(type='freestanding_tub')]
        if r.get('kind')=='island' and (adding or previous.get('form')=='table' and op.get('form')=='island') and 'elements' not in r and r.get('form')!='table':
            host=r.get('host')
            rm = next((rm for rm in b.get('rooms', []) if isinstance(host, dict) and rm.get('id') == host.get('floor') and not _lost(rm)), None)
            poly = (rm or {}).get('polygon') or []
            short_side = min(max(p[0] for p in poly)-min(p[0] for p in poly), max(p[1] for p in poly)-min(p[1] for p in poly)) if len(poly) >= 3 else 0
            r['elements'] = default_island_elements(short_side)
        defaulting=adding and r.get('at') is None
        if defaulting: r['at']=[0,0] if is_island else 0
        if not adding and r.get('kind')=='bath':
            from services.twin_bath_lights import reset_style_model
            reset_style_model(previous,r)
        if error:=record_error(r): porch._fail(error)
        if not adding and current_kind in ('built_in','bath') and previous.get('fill') and 'fill' in op and not op['fill'] and 'at' not in op:
            new_width = sum(element_footprint_in(r,e) for e in kitchen_run(r)['elements']) / 12
            r['at'] = fill_off_at(b, {**previous, 'host': r['host']}, new_width)
        if defaulting:
            if is_island:
                rm = next((rm for rm in b.get('rooms', []) if rm.get('id') == r['host']['floor'] and not _lost(rm)), None)
                if rm and rm.get('polygon'):
                    r['at'] = _polygon_centroid(rm['polygon'])
            elif r.get('kind') in ('built_in','bath') and r.get('fill'):
                r['at']=_default_fill_at(b,r['host']['wall'],r['host']['side'])
            else:
                width=sum(element_footprint_in(r,e) for e in kitchen_run(r)['elements'])/12
                at=default_run_at(b,r['host']['wall'],r['host']['side'],width)
                if at is None:
                    f=wall_face_line(b,r['host'], outside_corners=True)
                    at=(f['end'] if r['host']['side']=='left' else f['start']) if f else 0
                r['at']=at
        if error:=run_error(b,r): porch._fail(error)
        if not adding:
            r.update({k:v for k,v in previous.items() if k not in (*FIELDS,'id','state','why','ghost_by','normalize_why')})
        _person(r)
        if adding: records.append(r)
        else: records[index]=r
    b['runs']=records
    words=dict(zip(OPS,('Added the kitchen run.','Changed the kitchen run.','Removed the kitchen run.')))[op['op']]
    if r.get('kind')=='built_in': words=words.replace('kitchen run','built-in')
    elif r.get('kind')=='bath_floor': words=words.replace('kitchen run','tub')
    elif r.get('kind')=='bath': words=words.replace('kitchen run','bathroom')
    elif r.get('kind')=='island': words=words.replace('kitchen run','table' if r.get('form')=='table' else 'island')
    if op['op']!=OPS[2]: words+=''.join(' '+i['message'] for i in run_fit(b,r,plan=model))
    return words


def normalize_runs(building,notes=None):
    from services import twin_model
    if 'runs' not in building: return
    notes=[] if notes is None else notes
    for record in twin_model._list(building,'runs',notes,'run'):
        value={k:deepcopy(v) for k,v in record.items() if k in (*FIELDS,'id')}
        error=record_error(value)
        if not error:
            for key in FIELDS: record.pop(key,None)
            record.update(value); error=run_error(building,record)
        if error:
            if record.get('state')!='ghost' or record.get('ghost_by')=='normalize': record.update(state='ghost',ghost_by='normalize',why=error,normalize_why=error)
            notes.append(f"Kitchen run {record['id']}: {error}")
        elif record.get('ghost_by')=='normalize':
            record['state']='settled'; record.pop('ghost_by',None)
            if record.get('why')==record.pop('normalize_why',None): record.pop('why',None)


normalize = normalize_runs
