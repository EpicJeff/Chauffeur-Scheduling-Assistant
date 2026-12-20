"""Mirror-owned bathroom lamps. Keep editor/bath_lights.js placement in step."""
import math
from services import twin_runs, twin_fixtures

DEFAULT_MODELS = dict(sconces='house_sconce', bar='house_vanity_bar', pendants='house_pendant')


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
        drop=max(.125,ceiling_z-max(70/12,bottom+h-4/12))
        result=[fixture(clamp(x),ceiling_z,10/12,True) for x in xs]
        if model=='house_pendant':
            for lamp in result: lamp['pendant_drop_ft']=drop
        return result
    outside=w/2+4/12; on_mirror=centre-outside<lo or centre+outside>hi
    inset=max(0,min(w/2-4/12,centre-lo,hi-centre))
    return [fixture(clamp(centre+sign*(inset if on_mirror else outside)),bottom+h/2,(.25/12 if on_mirror else 0)) for sign in (-1,1)]


def follow_run(plan, building, run):
    """Update only surviving owned ids; missing fixtures are deliberately absent.

    Count changes mint additional pendants only when the old ownership was
    intact. A hand-deleted id is never a request to recreate that light.
    """
    import uuid
    if not run or run.get('kind')!='bath': return
    for index,e in enumerate(run.get('elements',[])):
        lights=e.get('upper',{}).get('lights')
        if not lights or e['upper'].get('type')!='mirror': continue
        rows=plan.get('light_fixtures',{}).get(lights['entity'],[])
        fixtures=mirror_fixtures(plan,building,run,index)
        intact=bool(lights['ids']) and all(any(f['id']==fid for f in rows) for fid in lights['ids'])
        for i,fid in enumerate(lights['ids']):
            prior=next((v for v in rows if v['id']==fid),None)
            if prior is None: continue
            if i>=len(fixtures): rows.remove(prior)
            else:
                value=twin_fixtures.validate({**{k:prior[k] for k in ('share',) if k in prior},**fixtures[i],'id':fid})
                twin_fixtures._in_lot(plan,value)
                prior.clear();prior.update(value)
        if intact and len(fixtures)>len(lights['ids']):
            for f in fixtures[len(lights['ids']):]:
                fid='fixture:'+str(uuid.uuid4());value=twin_fixtures.validate({**f,'id':fid})
                twin_fixtures._in_lot(plan,value);rows.append(value);lights['ids'].append(fid)
        lights['ids']=lights['ids'][:len(fixtures)]


def mirror_layout(run):
    if not run or run.get('kind')!='bath': return None
    return {**{k:run.get(k) for k in ('host','at','fill','uppers')},
        'elements':[{**{k:e.get(k) for k in ('type','width_in','sinks')},
            'upper':{**{k:e.get('upper',{}).get(k) for k in ('type','width_in','height_in')},'light_style':e.get('upper',{}).get('lights',{}).get('style')}} for e in run.get('elements',[])]}


def sync_models(plan, building, before, run):
    """A run/Argyle model-only edit swaps lamps without resetting hand positions."""
    if run.get('kind')!='bath': return
    old={(l['entity'],fid):l.get('model') for e in (before or {}).get('elements',[])
         if (l:=e.get('upper',{}).get('lights')) for fid in l['ids']}
    for index,e in enumerate(run.get('elements',[])):
        lights=e.get('upper',{}).get('lights')
        if not lights: continue
        defaults=None
        for fid in lights['ids']:
            if (lights['entity'],fid) in old and old[lights['entity'],fid]==lights.get('model'): continue
            prior=next((v for v in plan.get('light_fixtures',{}).get(lights['entity'],[]) if v['id']==fid),None)
            if prior is None: continue
            if defaults is None: defaults=mirror_fixtures(plan,building,run,index)[0]
            change=dict(shape='model',model=defaults['model'],scale_axes=defaults.get('scale_axes'),pendant_drop_ft=defaults.get('pendant_drop_ft'))
            if prior['shape']!='model':
                # Legacy lines become a model mounted at their centre. Points
                # retain their position; their wall's outward normal seats the lamp.
                at=prior.get('at') or [(a+b)/2 for a,b in zip(prior['path'][0],prior['path'][-1])]
                change.update(at=at,mount_normal=defaults['mount_normal'],rotation_deg=0,offset_ft=prior.get('offset_ft',0))
            twin_fixtures.apply_op(plan,dict(op='update_light_fixture',entity_id=lights['entity'],id=fid,change=change))
