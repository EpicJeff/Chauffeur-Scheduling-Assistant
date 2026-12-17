"""Kitchen runs; keep static/twin/kitchen_runs.js in step with this file."""
from copy import deepcopy
import math
import re
from services.twin_wall_face import wall_face_frame, wall_face_line
from services import twin_porch_fireplaces as porch

OPS = ('add_run', 'update_run', 'delete_run')
FIELDS = ('kind', 'host', 'at', 'elements', 'style', 'uppers', 'corners', 'materials')
STYLE_OPTIONS = dict(door=('slab','shaker','raised','glass'), hardware=('bar','knob','cup','none'))
STYLE_DEFAULTS = dict(door='shaker', hardware='bar', toe_kick=True, crown=False)
UPPERS = dict(bottom_in=(48,60,54), height_in=(12,48,36))
SIZES = dict(counter_top_in=36, counter_thickness_in=1.5, base_depth_in=24,
             counter_depth_in=25.5, upper_depth_in=12, tall_depth_in=24,
             toe_kick_height_in=4, toe_kick_depth_in=3, crown_in=3,
             fridge_height_in=70, fridge_depth_in=30, minimum_upper_width_in=9)
SLOTS = ('box','doors','counter','backsplash','hardware','appliance')
ELEMENT_TYPES = {}
for _type, _name, _width, _variants in [
    ('base','Base',(9,48,18),('doors','drawers')), ('sink','Sink',(24,48,36),()),
    ('dishwasher','Dishwasher',(18,24,24),()), ('range','Range',(24,48,30),()),
    ('cooktop','Cooktop',(24,48,36),()), ('oven_tower','Oven tower',(27,33,30),('oven_micro','double_oven')),
    ('fridge','Fridge',(24,48,36),('bare','panel')), ('pantry','Pantry',(12,36,24),()),
    ('filler','Filler',(1,6,3),())]:
    _upper = 'hood' if _type in ('range','cooktop') else 'none' if _type in ('oven_tower','pantry') else 'cabinet'
    ELEMENT_TYPES[_type] = dict(name=_name, width_in=_width, variants=_variants, upper=_upper,
        uppers=('none',) if _type in ('oven_tower','pantry') else ('cabinet','glass','shelf','none') + (('hood',) if _type in ('range','cooktop') else ()),
        model=_type in ('dishwasher','range','oven_tower','fridge'))
EPS = 1e-6
CHOOSE_WALL = 'Choose a wall for the kitchen run.'
NO_ROOM = 'Put the kitchen run on a wall inside a room.'


def kitchen_run(run):
    r = deepcopy(run)
    r['kind'] = r.get('kind', 'kitchen')
    r['style'] = {**STYLE_DEFAULTS, **r.get('style', {})}
    r['uppers'] = {**{k:v[2] for k,v in UPPERS.items()}, **r.get('uppers', {})}
    r['corners'] = {**dict(start='blind', end='blind'), **r.get('corners', {})}
    r['materials'] = r.get('materials', {})
    for e in r.get('elements', []):
        spec = ELEMENT_TYPES[e['type']]
        e.setdefault('width_in', spec['width_in'][2])
        if spec['variants']:
            e.setdefault('variant', spec['variants'][0])
        e.setdefault('upper', dict(type=spec['upper']))
    return r


def record_error(value):
    """Validate atomically, then replace with the default-free canonical record."""
    if not isinstance(value, dict) or set(value) - set(FIELDS) - {'id'}:
        return 'Choose valid kitchen run settings.'
    host = value.get('host')
    if (not isinstance(host, dict) or set(host) != {'wall','side'} or not isinstance(host.get('wall'), str)
            or host.get('side') not in ('left','right')):
        return 'Choose a wall and side for the kitchen run.'
    if not porch._number(value.get('at')):
        return 'Choose a finite kitchen run position.'
    if 'id' in value and (not isinstance(value['id'], str) or not re.fullmatch(r'run:[0-9]+',value['id'])):
        return 'Choose a kitchen run id like run:0.'
    if value.get('kind', 'kitchen') != 'kitchen':
        return 'Choose kitchen for the run kind.'
    if not isinstance(value.get('elements'), list) or not value['elements']:
        return 'Choose at least 1 kitchen run element.'
    r = deepcopy(value)
    r['kind'] = 'kitchen'
    for e in r['elements']:
        if not isinstance(e, dict) or set(e) - {'type','width_in','variant','upper','model'} or not isinstance(e.get('type'), str) or e['type'] not in ELEMENT_TYPES:
            return 'Choose a valid kitchen run element.'
        spec = ELEMENT_TYPES[e['type']]; name = spec['name']
        if 'width_in' in e:
            lo, hi, default = spec['width_in']
            if not porch._number(e['width_in']) or not lo <= e['width_in'] <= hi:
                return f'Choose a {name} width from {lo} to {hi} in.'
            if e['width_in'] == default: del e['width_in']
        if 'variant' in e:
            if e['variant'] not in spec['variants']: return f'Choose a valid {name} variant.'
            if e['variant'] == spec['variants'][0]: del e['variant']
        if 'upper' in e:
            u = e['upper']
            if not isinstance(u, dict) or set(u) != {'type'} or u['type'] not in spec['uppers']:
                return f'Choose a valid upper for {name}.'
            if u['type'] == spec['upper']: del e['upper']
        if 'model' in e:
            if not spec['model']: return 'Choose a Library model only for an appliance.'
            if e['model'] is None: del e['model']
            elif not isinstance(e['model'], str) or not e['model'] or len(e['model']) > 200:
                return 'Choose a Library model for the appliance.'
    if 'style' in r:
        s = r['style']
        if not isinstance(s, dict) or set(s) - set(STYLE_DEFAULTS): return 'Choose valid kitchen run style settings.'
        for k,v in list(s.items()):
            if k in STYLE_OPTIONS and v not in STYLE_OPTIONS[k] or k not in STYLE_OPTIONS and type(v) is not bool:
                return 'Choose valid kitchen run style settings.'
            if v == STYLE_DEFAULTS[k]: del s[k]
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
        words = 'Choose null or a Library material for each kitchen run material slot.'
        if not isinstance(r['materials'],dict) or set(r['materials']) - set(SLOTS): return words
        try: clean = {k:normalize_material_slot(v) for k,v in r['materials'].items()}
        except (ValueError, TypeError): return words
        r['materials'] = {k:v for k,v in clean.items() if v is not None}
        if not r['materials']: del r['materials']
    value.clear(); value.update(r)
    return None


def run_frame(building, run):
    value = {k:deepcopy(v) for k,v in run.items() if k in (*FIELDS,'id')}
    if record_error(value): return None
    parsed = kitchen_run(value)
    frame = wall_face_frame(building, value['host'], value['at'])
    if frame is None: return None
    line = wall_face_line(building, value['host'])
    # The authored end can lie on a room boundary or outside the wall. Prefer
    # the midpoint's room and floor, keeping the face at the authored position.
    width = sum(e['width_in'] for e in parsed['elements'])/12
    direction = -1 if value['host']['side'] == 'left' else 1
    probe_at = max(line['start']+EPS, min(line['end']-EPS, value['at']+direction*width/2))
    probe = wall_face_frame(building, value['host'], probe_at)
    if probe and probe['room'] is not None:
        frame.update(room=probe['room'], floor=probe['floor'])
    cursor = value['at']; elements = []
    for index,e in enumerate(parsed['elements']):
        end = cursor + direction*e['width_in']/12
        elements.append(dict(index=index,type=e['type'],lo_ft=min(cursor,end),hi_ft=max(cursor,end)))
        cursor = end
    return {**frame, 'line':line, 'width_ft':width, 'left_ft':min(value['at'],cursor), 'right_ft':max(value['at'],cursor), 'elements':elements}


def run_error(building, run):
    value = {k:deepcopy(v) for k,v in run.items() if k in (*FIELDS,'id')}
    if error := record_error(value): return error
    frame = run_frame(building, run)
    if frame is None: return CHOOSE_WALL
    return NO_ROOM if frame['room'] is None else None


def _lost(record): return record.get('state') in ('ghost','proposal')
def _name(e): return 'Drawers' if e['type'] == 'base' and e.get('variant') == 'drawers' else ELEMENT_TYPES[e['type']]['name']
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
def _upper_bottom(parsed,e): return SIZES['fridge_height_in'] if e['type']=='fridge' and e['variant']=='bare' else parsed['uppers']['bottom_in']


def run_upper_cuts(building, run):
    f = run_frame(building,run)
    if f is None: return []
    parsed = kitchen_run(run); out=[]
    for e,span in zip(parsed['elements'],f['elements']):
        if e['upper']['type']=='none': continue
        intervals=[(span['lo_ft'],span['hi_ft'])]
        for o in building.get('openings',[]):
            if _lost(o) or o.get('kind')!='window' or not all(porch._number(o.get(k)) for k in ('at','width','head')) or o['head']*12<=(f['floor']-(f['level'] or {}).get('elevation',0))*12+_upper_bottom(parsed,e): continue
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
    f=run_frame(building,run)
    if f is None: return []
    cuts=run_upper_cuts(building,run); parsed=kitchen_run(run)
    return [f"Upper over the {_name(e).lower()} stops at the window" for e,s in zip(parsed['elements'],f['elements'])
            if e['upper']['type']!='none' and sum(c['hi_ft']-c['lo_ft'] for c in cuts if c['element']==s['index']) < s['hi_ft']-s['lo_ft']-EPS]


def _ends(run,frame):
    sign=-1 if run['host']['side']=='left' else 1
    return dict(start=run['at'],end=run['at']+sign*frame['width_ft'])


def run_corners(building):
    frames=[(r,run_frame(building,r)) for r in building.get('runs',[])
            if not _lost(r) and isinstance(r.get('id'),str) and re.fullmatch(r'run:[0-9]+',r['id'])]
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
            at_f=owner['at']+t; at_g=other['at']+u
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
            if abs(af-at_f)>1/12+EPS or not -1/12-EPS<=roomward<=SIZES['base_depth_in']/12+1/12+EPS: continue
            style=kitchen_run(owner)['corners'][ef]
            if style=='lazy_susan' and min(f['width_ft'],g['width_ft'])<3-EPS: style='blind'
            result.append(dict(owner=owner['id'],owner_end=ef,other=other['id'],other_end=eg,corner=corner,style=style))
    return result


def run_fit(building,run,corners=None):
    f=run_frame(building,run)
    if f is None or f['room'] is None: return []
    parsed=kitchen_run(run); issues=[]; corner_spans=[]
    corners = run_corners(building) if corners is None else corners
    corner_owners = {p['owner'] for p in corners if p['other'] == run.get('id')}
    other_frames = [(other, run_frame(building, other)) for other in building.get('runs', [])
                    if not _lost(other) and other.get('id') != run.get('id')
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
        if pair['owner']==run.get('id'):
            index=0 if pair['owner_end']=='start' else len(parsed['elements'])-1
            element=parsed['elements'][index]
            if not (element['type']=='base' and element['width_in']>=36):
                issues.append(dict(element=index,kind='corner',overrun_in=0,message=f"{_name(element)} can't turn the corner; end the run with a base cabinet 36 in or wider."))
        if pair['other']!=run.get('id'): continue
        owner, owner_frame = next(((r,g) for r,g in other_frames if r.get('id')==pair['owner']), (None,None))
        if not owner_frame or not owner_frame['room']: continue
        elements=kitchen_run(owner)['elements']
        element=elements[0 if pair['owner_end']=='start' else -1]
        if not (element['type']=='base' and element['width_in']>=36): continue
        at=run['at']+sum((pair['corner'][j]-f['face'][j])*f['along'][j] for j in (0,1))
        toward=(1 if sum(owner_frame['inward'][j]*f['along'][j] for j in (0,1))>0 else -1)*SIZES['base_depth_in']/12
        corner_spans.append((min(at,at+toward),max(at,at+toward)))
    def add(index,kind,inches,words):
        if inches<.05: return
        inches=math.floor(inches*10+.5)/10
        name=_name(parsed['elements'][index])
        issues.append(dict(element=index,kind=kind,overrun_in=inches,message=f'{name} {words.format(inches=f"{inches:g}")}'))
    ceiling=f['room'].get('ceiling') if f['room'].get('flat_ceiling') is not False else None
    if not porch._number(ceiling): ceiling=(f['level'] or {}).get('ceiling')
    ceiling_in=((f['level'] or {}).get('elevation',0)+ceiling-f['floor'])*12 if porch._number(ceiling) else None
    for e,s in zip(parsed['elements'],f['elements']):
        i=s['index']; lo=s['lo_ft']; hi=s['hi_ft']
        add(i,'wall_end',max(f['line']['start']-lo,hi-f['line']['end'],0)*12,'runs {inches} in past the wall end.')
        tall=e['type'] in ('oven_tower','pantry') or e['type']=='fridge' and e['variant']=='panel'
        base=e['type'] not in ('oven_tower','pantry','fridge')
        upper_top=parsed['uppers']['bottom_in']+parsed['uppers']['height_in']
        top=upper_top if tall or e['upper']['type']!='none' else SIZES['fridge_height_in'] if e['type']=='fridge' else SIZES['counter_top_in']+SIZES['counter_thickness_in']
        if parsed['style']['crown'] and (tall or e['upper']['type']!='none'): top+=SIZES['crown_in']
        if e['type']=='fridge' and e['variant']=='bare': top=max(top,SIZES['fridge_height_in'])
        for o,span in opening_spans:
            overlap=_overlap(lo,hi,*span)
            if overlap<=EPS: continue
            if o.get('kind')!='window': add(i,'door',overlap*12,'overlaps a door by {inches} in.')
            elif o.get('kind')=='window' and base: add(i,'sill',SIZES['counter_top_in']+SIZES['counter_thickness_in']+(f['floor']-(f['level'] or {}).get('elevation',0))*12-o['sill']*12,'needs a window sill {inches} in higher.')
        if ceiling_in is not None: add(i,'ceiling',top-ceiling_in,'passes the ceiling by {inches} in.')
        for span in fireplace_spans:
            add(i,'fireplace',_overlap(lo,hi,*span)*12,'overlaps a fireplace by {inches} in.')
        for span in run_spans:
            add(i,'run',_overlap(lo,hi,*span)*12,'overlaps another run by {inches} in.')
        for a,b in corner_spans:
            add(i,'corner',_overlap(lo,hi,a,b)*12,'overlaps the corner cabinet by {inches} in.')
    return issues


def _free_spans(building,wall,side):
    f=wall_face_line(building,dict(wall=wall,side=side))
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
        if not _lost(o) and (g:=run_frame(building,o)):
            span=_host_span(f,o,g['left_ft'],g['right_ft'])
            if span is not None: blocked.append(span)
    cursor=f['start']; spans=[]
    for a,b in sorted(blocked)+[(f['end'],f['end'])]:
        stop=min(a,f['end'])
        if stop>cursor+EPS and wall_face_frame(building,dict(wall=wall,side=side),(cursor+stop)/2)['room']:
            spans.append((cursor,stop))
        cursor=max(cursor,b)
    return spans


def default_run_at(building,wall,side='left',width_ft=3):
    wall=wall.get('id') if isinstance(wall,dict) else wall
    spans=[s for s in _free_spans(building,wall,side) if s[1]-s[0]>=width_ft-EPS]
    if not spans: return None
    # Equal spans: choose the leftmost as seen from the room.
    a,b=max(spans,key=lambda s:(s[1]-s[0],s[1] if side=='left' else -s[0]))
    return b if side=='left' else a


def default_run_elements(span_ft):
    return [dict(type='sink',width_in=36),dict(type='dishwasher',width_in=24),dict(type='base',width_in=18,variant='drawers')] if span_ft>=6.5-EPS else [dict(type='base',width_in=36)]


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
        if index is None: porch._fail('That kitchen run is missing.')
    return b,index


def apply_op(model,op,actor='person'):
    from services.twin_model_ops import _person
    b,index=validate_target(model,op); records=deepcopy(b.get('runs',[])); adding=op['op']==OPS[0]
    if op['op']==OPS[2]: records.pop(index)
    else:
        if not adding and not any(k in op for k in FIELDS): porch._fail('Choose kitchen run settings to change.')
        r={} if adding else {k:deepcopy(v) for k,v in records[index].items() if k in (*FIELDS,'id')}
        r.update({k:deepcopy(op[k]) for k in FIELDS if k in op})
        if adding:
            r['id']=op.get('id') if op.get('id') is not None else next_id(b)
            r['host']=deepcopy(op.get('host') if op.get('host') is not None else dict(wall=op.get('wall'),side=op.get('side') if op.get('side') is not None else 'left'))
            if any(o.get('id')==r['id'] for o in records): porch._fail('That kitchen run id is already in use.')
            host=r['host']
            if 'elements' not in r:
                spans=_free_spans(b,host.get('wall'),host.get('side')) if isinstance(host,dict) else []
                r['elements']=default_run_elements(max((z-a for a,z in spans),default=0))
        defaulting=adding and r.get('at') is None
        if defaulting: r['at']=0
        if error:=record_error(r): porch._fail(error)
        if defaulting:
            width=sum(e['width_in'] for e in kitchen_run(r)['elements'])/12
            at=default_run_at(b,r['host']['wall'],r['host']['side'],width)
            if at is None:
                f=wall_face_line(b,r['host'])
                at=(f['end'] if r['host']['side']=='left' else f['start']) if f else 0
            r['at']=at
        if error:=run_error(b,r): porch._fail(error)
        if not adding:
            r.update({k:v for k,v in records[index].items() if k not in (*FIELDS,'id','state','why','ghost_by','normalize_why')})
        _person(r)
        if adding: records.append(r)
        else: records[index]=r
    b['runs']=records
    words=dict(zip(OPS,('Added the kitchen run.','Changed the kitchen run.','Removed the kitchen run.')))[op['op']]
    if op['op']!=OPS[2]: words+=''.join(' '+i['message'] for i in run_fit(b,r))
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
