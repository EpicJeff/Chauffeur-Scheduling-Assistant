"""Mirror-owned bathroom lamps. Keep editor/bath_lights.js placement in step."""
import math
from copy import deepcopy
from services import twin_runs, twin_fixtures

DEFAULT_MODELS = dict(sconces='house_sconce', bar='house_vanity_bar', pendants='house_pendant')


def light_entity(lights, i):
    entities=lights.get('entities') or []
    entity=entities[i] if 0<=i<len(entities) else None
    return lights['entity'] if entity is None else entity


def next_light_entity(plan, lights):
    used={entity for entity,rows in plan.get('light_fixtures', {}).items() if rows} | set(lights.get('entities', []))
    for b in plan.get('buildings', []):
        for r in b.get('runs', []):
            if r.get('kind')!='bath' or r.get('state') in ('ghost','proposal'): continue
            for e in r.get('elements', []):
                if e.get('upper', {}).get('type')!='mirror': continue
                other=e.get('upper', {}).get('lights', {})
                used.update(other.get('entities', []))
                if other.get('entity'): used.add(other['entity'])
    n=1
    while f"{lights['entity']}_{n}" in used: n+=1
    return f"{lights['entity']}_{n}"


def lamp_error(lamp, style):
    if not lamp or not any(lamp.get(k)=='lamp' for k in ('kind','category','object_kind')) or not any(a.get('kind')=='light' for a in (lamp.get('anchors') or [])):
        return 'Choose a lamp model with a light point.'
    mount=next((a for a in (lamp.get('anchors') or []) if a.get('kind')=='mount'), None)
    direction=mount.get('dir', [0,-1,0]) if mount else [0,0,1]
    ceiling=direction[1]>max(abs(direction[0]),abs(direction[2]))
    wall=abs(direction[1])<=max(abs(direction[0]),abs(direction[2]))
    if not (mount is not None and ceiling if style=='pendants' else wall):
        return 'Choose a ceiling lamp for pendants.' if style=='pendants' else 'Choose a wall lamp for sconces or a bar.'


def reset_style_model(before, run):
    """A carried model incompatible with a new style returns to its default."""
    from services import twin_model_records
    for old,e in zip(before.get('elements',[]),run.get('elements',[])):
        prior=old.get('upper',{}).get('lights',{}); lights=e.get('upper',{}).get('lights',{})
        if lights.get('model') and prior.get('style')!=lights.get('style') and prior.get('model')==lights['model']:
            try: error=lamp_error(twin_model_records.get(lights['model']),lights['style'])
            except (KeyError,ValueError): continue
            if error: lights.pop('model')


def pendant_min_drop():
    from services import twin_library
    frame=twin_library.manifest()['house_pendant']
    mount=next(a for a in frame['anchors'] if a['kind']=='mount')
    # Authored shade, canopy and a one-inch cord clearance; metres to feet.
    return (frame['cord']['shade_height']+mount['at'][1]-frame['cord']['top'])/.3048+1/12


def owned_ids(plan):
    return {fid for b in plan.get('buildings',[]) for r in b.get('runs',[]) if r.get('kind')=='bath'
            for e in r.get('elements',[]) if e.get('upper',{}).get('type')=='mirror'
            for fid in e['upper'].get('lights',{}).get('ids',[])}


def placement_snapshot(plan, building_id=None):
    """Only lit mirrors, with no mesh generation or whole-plan copy."""
    result={}
    for b in plan.get('buildings',[]):
        if building_id is not None and b['id']!=building_id: continue
        for r in b.get('runs',[]):
            if r.get('kind')!='bath' or r.get('state') in ('ghost','proposal'): continue
            expected=[]
            for i,e in enumerate(r.get('elements',[])):
                lights=e.get('upper',{}).get('lights')
                if lights and e['upper'].get('type')=='mirror' and twin_runs.run_frame(b,r):
                    # Ignore model-only differences: those keep hand positions.
                    try: fixtures=mirror_fixtures(plan,b,r,i,model=DEFAULT_MODELS[lights['style']])
                    except ValueError: fixtures=None
                    expected.append((i,tuple(light_entity(lights,j) for j in range(len(lights['ids']))),tuple(lights['ids']),fixtures))
            if expected: result[b['id'],r['id']]=(expected,deepcopy(r))
    return result


def _placements_equal(a, b):
    """Normalization noise must not erase hand-adjusted lamp positions."""
    if type(a) in (int,float) and type(b) in (int,float): return abs(a-b)<=1e-6
    if isinstance(a,dict) and isinstance(b,dict):
        return a.keys()==b.keys() and all(_placements_equal(a[k],b[k]) for k in a)
    if isinstance(a,(list,tuple)) and isinstance(b,(list,tuple)):
        return len(a)==len(b) and all(_placements_equal(x,y) for x,y in zip(a,b))
    return a==b


def follow_placements(before, plan, building_id=None):
    replaced=set()
    for (bid,rid),(expected,run) in placement_snapshot(plan,building_id).items():
        old=before.get((bid,rid))
        b=next(b for b in plan['buildings'] if b['id']==bid)
        current=next(r for r in b['runs'] if r['id']==rid)
        prior={e[0]:e for e in old[0]} if old else {}
        for entry in expected:
            index=entry[0]
            if entry[3] is None: continue
            # Entity-only rebinds retain hand placement.
            previous=prior.get(index)
            if not _placements_equal((previous[0],previous[2],previous[3]) if previous else None,(entry[0],entry[2],entry[3])):
                replaced.update(follow_run(plan,b,current,indices={index}))
            else:
                # Card batches already moved these rows. Plain update_run must
                # perform the same move without erasing hand placement.
                fixtures=plan.get('light_fixtures',{})
                for fid,source,target in zip(entry[2],previous[1],entry[1]):
                    if source==target: continue
                    rows=fixtures.get(source,[])
                    fixture=next((f for f in rows if f['id']==fid),None)
                    if fixture is None: continue
                    rows.remove(fixture)
                    fixtures.setdefault(target,[]).append(fixture)
                    if not rows: fixtures.pop(source,None)
                    meta=plan.get('light_fixtures_meta',{})
                    output=meta.get(source,{}).get('output_lm')
                    if output is not None and meta.get(target,{}).get('output_lm') is None:
                        plan.setdefault('light_fixtures_meta',{}).setdefault(target,{})['output_lm']=output
                sync_models(plan,b,old[1],current,indices={index})
    return replaced


def mirror_fixtures(plan, building, run, index, style=None, model=None):
    p=twin_runs.kitchen_run(run); e=p['elements'][index]; f=twin_runs.run_frame(building,run)
    span=f and f['elements'][index]
    if not span or e['upper']['type']!='mirror': raise ValueError('Lights go on a mirror.')
    lights=e['upper'].get('lights',{})
    style=style or lights.get('style'); model=model or lights.get('model') or DEFAULT_MODELS.get(style)
    if style not in DEFAULT_MODELS: raise ValueError('Choose sconces, bar or pendants for the lights.')
    centre=(span['lo_ft']+span['hi_ft'])/2
    w=min(e['upper']['width_in']/12,span['hi_ft']-span['lo_ft']); h=e['upper']['height_in']/12; bottom=p['uppers']['bottom_in']/12
    lo=max(span['lo_ft'],f['line']['start'])+3/12; hi=min(span['hi_ft'],f['line']['end'])-3/12
    if lo>hi: raise ValueError('Move the mirror inside the wall to place its lights.')
    clamp=lambda x:max(lo,min(hi,x))
    rotation=math.radians(building.get('rotation',0)); c=math.cos(rotation); s=math.sin(rotation); pos=building.get('position',[0,0])
    base=twin_fixtures._building_base(plan,building)
    def point(x,z,off):
        local=[f['face'][i]+f['along'][i]*(x-f['start_ft'])+f['inward'][i]*off for i in (0,1)]
        return [pos[0]+local[0]*c-local[1]*s,pos[1]+local[0]*s+local[1]*c,base+f['floor']+z]
    wall=next(v for v in building['walls'] if v['id']==run['host']['wall'])
    joints={j['id']:j['at'] for j in building.get('joints',[])}
    a=wall.get('from') or joints[wall['joints'][0]]; end=wall.get('to') or joints[wall['joints'][1]]
    yaw=math.atan2(end[1]-a[1],end[0]-a[0]); wc=math.cos(yaw); ws=math.sin(yaw)
    level=next((v for v in building.get('levels',[]) if v['id']==wall.get('level')), {})
    normal=[f['inward'][0]*c-f['inward'][1]*s,f['inward'][0]*s+f['inward'][1]*c,0]
    def fixture(x,z,off,ceiling=False,axes=None):
        at=point(x,z,off); dx=at[0]-pos[0];dy=at[1]-pos[1]
        lx=dx*c+dy*s-a[0];ly=-dx*s+dy*c-a[1]
        result=dict(shape='model',ref='absolute',at=at,model=model,mount_normal=[0,0,-1] if ceiling else normal,
            rotation_deg=0,offset_ft=0,anchor=dict(host=dict(kind='wall',id=wall['id'],building=building['id'],frame='piece'),
                local=[lx*wc+ly*ws,-lx*ws+ly*wc,at[2]-base-level.get('elevation',0)]))
        if axes: result['scale_axes']=axes
        return result
    ceiling=f['room'].get('ceiling') if f.get('room') and f['room'].get('flat_ceiling') is not False else None
    if not isinstance(ceiling,(int,float)) or not math.isfinite(ceiling): ceiling=(f.get('level') or {}).get('ceiling',9)
    ceiling_z=(f.get('level') or {}).get('elevation',0)+ceiling-f['floor']
    if style=='bar':
        z=bottom+h-1/12 if bottom+h+3/12>=ceiling_z-3/12 else bottom+h+3/12
        width=clamp(centre+(w-4/12)/2)-clamp(centre-(w-4/12)/2)
        return [fixture(centre,z,((1.5 if e['upper'].get('frame')=='framed' else .25)/12 if z<bottom+h else 0),axes=[max(.05,width/2),1,1] if model=='house_vanity_bar' else None)]
    if style=='pendants':
        # Same quarter-span basin centres as bath_parts.js. The bundled 30 in
        # drop is fitted by extending only its cord to the mirror's 70 in minimum shade bottom.
        xs=[span['lo_ft']+(span['hi_ft']-span['lo_ft'])*q for q in (.25,.75)] if e.get('sinks',1)==2 else [centre]
        drop=max(pendant_min_drop(),ceiling_z-max(70/12,bottom+h-4/12))
        result=[fixture(clamp(x),ceiling_z,10/12,True) for x in xs]
        if model=='house_pendant':
            for lamp in result: lamp['pendant_drop_ft']=drop
        return result
    outside=w/2+4/12; on_mirror=centre-outside<lo or centre+outside>hi
    inset=max(0,min(w/2-4/12,centre-lo,hi-centre))
    return [fixture(clamp(centre+sign*(inset if on_mirror else outside)),bottom+h/2,(.25/12 if on_mirror else 0)) for sign in (-1,1)]


def follow_run(plan, building, run, *, indices=None):
    """Update only surviving owned ids; missing fixtures are deliberately absent.

    Count changes mint additional pendants only when the old ownership was
    intact. A hand-deleted id is never a request to recreate that light.
    """
    import uuid
    replaced=set()
    if not run or run.get('kind')!='bath': return replaced
    used={f['id'] for rows in plan.get('light_fixtures',{}).values() for f in rows}
    for index,e in enumerate(run.get('elements',[])):
        if indices is not None and index not in indices: continue
        lights=e.get('upper',{}).get('lights')
        if not lights or e['upper'].get('type')!='mirror': continue
        fixtures=mirror_fixtures(plan,building,run,index)
        intact=bool(lights['ids']) and all(any(f['id']==fid for f in plan.get('light_fixtures',{}).get(light_entity(lights,i),[])) for i,fid in enumerate(lights['ids']))
        for i,fid in enumerate(lights['ids']):
            rows=plan.get('light_fixtures',{}).get(light_entity(lights,i),[])
            prior=next((v for v in rows if v['id']==fid),None)
            if prior is None: continue
            if i>=len(fixtures): rows.remove(prior)
            else:
                value=twin_fixtures.validate({**{k:prior[k] for k in ('share',) if k in prior},**fixtures[i],'id':fid})
                twin_fixtures._in_lot(plan,value)
                prior.clear();prior.update(value)
                replaced.add(fid)
        if intact and len(fixtures)>len(lights['ids']):
            for slot,f in enumerate(fixtures[len(lights['ids']):],start=len(lights['ids'])):
                name=f'chauffeur:bath:{building["id"]}:{run["id"]}:{index}:{slot}'
                salt=0
                while True:
                    fid='fixture:'+str(uuid.uuid5(uuid.NAMESPACE_URL,name+(f':{salt}' if salt else '')))
                    if fid not in used: break
                    salt+=1
                used.add(fid)
                value=twin_fixtures.validate({**f,'id':fid})
                twin_fixtures._in_lot(plan,value)
                if 'entities' in lights: lights['entities'].append(next_light_entity(plan,lights))
                plan.setdefault('light_fixtures',{}).setdefault(light_entity(lights,slot),[]).append(value)
                lights['ids'].append(fid)
                replaced.add(fid)
        lights['ids']=lights['ids'][:len(fixtures)]
        if 'entities' in lights: lights['entities']=lights['entities'][:len(fixtures)]
    return replaced


def sync_models(plan, building, before, run, *, indices=None):
    """A run/Argyle model-only edit swaps lamps without resetting hand positions."""
    if run.get('kind')!='bath': return
    old={fid:l.get('model') for e in (before or {}).get('elements',[])
         if (l:=e.get('upper',{}).get('lights')) for fid in l['ids']}
    for index,e in enumerate(run.get('elements',[])):
        if indices is not None and index not in indices: continue
        lights=e.get('upper',{}).get('lights')
        if not lights: continue
        defaults=None
        for i,fid in enumerate(lights['ids']):
            if fid in old and old[fid]==lights.get('model'): continue
            prior=next((v for v in plan.get('light_fixtures',{}).get(light_entity(lights,i),[]) if v['id']==fid),None)
            if prior is None: continue
            if defaults is None: defaults=mirror_fixtures(plan,building,run,index)[0]
            change=dict(shape='model',model=defaults['model'],scale_axes=defaults.get('scale_axes'),pendant_drop_ft=defaults.get('pendant_drop_ft'))
            if prior['shape']!='model':
                # Legacy lines become a model mounted at their centre. Points
                # retain their position; their wall's outward normal seats the lamp.
                at=prior.get('at') or [(a+b)/2 for a,b in zip(prior['path'][0],prior['path'][-1])]
                change.update(at=at,mount_normal=defaults['mount_normal'],rotation_deg=0,offset_ft=prior.get('offset_ft',0))
            twin_fixtures.apply_op(plan,dict(op='update_light_fixture',entity_id=light_entity(lights,i),id=fid,change=change))
