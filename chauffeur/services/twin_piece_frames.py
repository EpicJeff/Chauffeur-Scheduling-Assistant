"""Piece-local frames; mirror static/twin/piece_frames.js without render imports."""
import math
from services.twin_runs import run_frame, floor_piece, floor_piece_frame
from services.twin_porch_stairs import porch_stair_frame
from services.twin_porch_doors import porch_door_frame
from services.twin_porch_fireplaces import porch_fireplace_frame

PIECE_KINDS = ('run', 'porch', 'porch_fireplace', 'porch_post', 'porch_stair', 'porch_door', 'stair', 'chimney')
SITE_PIECE_KINDS = ('pad', 'retaining_wall', 'fence', 'pool', 'spa', 'fire_pit', 'yard_fireplace')
PORCH_COLLECTIONS = dict(porch_post='columns', porch_stair='stairs', porch_door='doors', porch_fireplace='fireplaces')


def _live(p):
    return p is not None and p.get('state') not in ('ghost', 'proposal')


def _porches(b):
    from services.twin_plan import porches
    return b.get('porches_detail', []) if 'porches_detail' in b else porches(b)


def piece_record(building, ref):
    """Stable authored ids only; no mutable index-derived pick references."""
    if isinstance(ref, dict) and ref.get('site') is True:
        return site_piece_record(building, ref)
    if not isinstance(ref, dict) or ref.get('kind') not in PIECE_KINDS or not isinstance(ref.get('id'), str):
        return None
    kind = ref['kind']
    if kind == 'porch':
        return next((p for p in _porches(building) if p.get('id') == ref['id']), None)
    if kind in PORCH_COLLECTIONS:
        if not isinstance(ref.get('porch'), str):
            return None
        po = next((p for p in _porches(building) if p.get('id') == ref['porch']), {})
        records = po.get(PORCH_COLLECTIONS[kind], [])
    else:
        records = building.get(dict(run='runs', stair='stairs', chimney='chimneys')[kind], [])
    return next((p for p in records if p.get('id') == ref['id']), None)


def _frame(origin, axis, level):
    return dict(origin=origin, yaw_deg=math.degrees(math.atan2(axis[1], axis[0])), level=level)


def piece_frame(building, ref):
    if isinstance(ref, dict) and ref.get('site') is True:
        return site_piece_frame(building, ref)
    p = piece_record(building, ref)
    if not _live(p) or not _live(building):
        return None
    first = min(building.get('levels', []), key=lambda l: l['elevation'], default={})
    kind = ref['kind']
    if kind == 'run':
        f = floor_piece_frame(building, p) if floor_piece(p) else run_frame(building, p)
        if f is None:
            return None
        # Floor piece: footprint centre. Wall run: resolved wall-face start,
        # the generator's frame; neither origin changes with run depth.
        return _frame([*(f['centre'] if floor_piece(p) else f['face']), f['floor']], f['along'],
                      (f.get('room') or f.get('wall') or {}).get('level'))
    if kind in PORCH_COLLECTIONS or kind == 'porch':
        porch_id = ref['id'] if kind == 'porch' else ref['porch']
        po = next(p for p in _porches(building) if p.get('id') == porch_id)
        room = next((r for r in building.get('rooms', []) if r['id'] == porch_id), None)
        if not _live(po) or room is not None and not _live(room):
            return None
        level = (room or {}).get('level', po.get('level', first.get('id')))
        elevation = next((l.get('elevation', 0) for l in building.get('levels', []) if l['id'] == level), 0)
        floor = (po.get('floor') if po.get('floor') is not None else elevation) + (room or {}).get('floor_offset_ft', 0)
        if kind == 'porch':
            polygon = po.get('polygon') or (room or {}).get('polygon') or []
            if len(polygon) < 3 or math.dist(polygon[0], polygon[1]) < 1e-9:
                return None
            return _frame([*polygon[0], floor], [polygon[1][i]-polygon[0][i] for i in (0, 1)], level)
        # Post: foot centre; unchanged by size and roof-height edits.
        if kind == 'porch_post':
            return _frame([*p['at'], floor], [1, 0], level)
        side_room = room or dict(po, kind='porch', level=level)
        f = dict(porch_stair=porch_stair_frame, porch_door=porch_door_frame,
                 porch_fireplace=porch_fireplace_frame)[kind](building, side_room, p)
        # Door/stair/fireplace: side-line centre on porch floor. Width grows
        # around it and fireplace depth does not move it.
        return _frame([*[f['a'][i]+f['axis'][i]*f['length']/2 for i in (0, 1)], floor], f['axis'], level) if f else None
    if kind == 'chimney':
        # Footprint centre at building datum; independent of roof/top edits.
        return _frame([*p['at'], 0], [1, 0], first.get('id'))
    # Interior stair: first flight's foot centre, independent of riser/width.
    start, end = (p['path'][:2] if len(p.get('path', [])) >= 3 else (p.get('from'), p.get('to')))
    if not start or not end or math.dist(start, end) < 1e-9:
        return None
    elevation = next((l.get('elevation', 0) for l in building.get('levels', []) if l['id'] == p.get('level')), 0)
    return _frame([*start, elevation], [end[i]-start[i] for i in (0, 1)], p.get('level'))


def piece_vector(frame, vector):
    a = math.radians(frame['yaw_deg'])
    c, s = math.cos(a), math.sin(a)
    return [c*vector[0]-s*vector[1], s*vector[0]+c*vector[1], vector[2]]


def piece_refs(building):
    for kind, collection in (('run', 'runs'), ('stair', 'stairs'), ('chimney', 'chimneys')):
        for p in building.get(collection, []):
            if p.get('id'):
                yield dict(kind=kind, id=p['id'])
    for porch in _porches(building):
        if not porch.get('id'):
            continue
        yield dict(kind='porch', id=porch['id'])
        for kind, collection in PORCH_COLLECTIONS.items():
            for p in porch.get(collection, []):
                if p.get('id'):
                    yield dict(kind=kind, id=p['id'], porch=porch['id'])


def piece_identity(ref):
    base = ref.get('kind'), ref.get('id'), ref.get('porch')
    return (*base, True, ref.get('segment')) if ref.get('site') is True else base


def piece_identities(model):
    """Deletion history needs identities, including retained ghost records only."""
    return {'site': dict(piece_identities={piece_identity(r) for r in site_piece_refs(model)}),
            'buildings': [dict(id=b['id'], piece_identities={piece_identity(r) for r in piece_refs(b)})
                          for b in model.get('buildings', [])]}


def _segment_changes(before, after):
    """Endpoint identities for vertex edits only; point drags keep local records."""
    changes = {}
    for collection, field, kind, closed in (('fence', 'polyline', 'fence', False),
            ('hardscape', 'points', 'pad', False), ('terraces', 'polygon', 'retaining_wall', True)):
        for old in _rows(before.get('site', {}).get(collection)):
            new = next((p for p in _rows(after.get('site', {}).get(collection)) if p.get('id') == old.get('id')), None)
            a, b = old.get(field, []), (new or {}).get(field, [])
            if not a or not b or abs(len(a)-len(b)) != 1:
                continue
            inserting = len(b) > len(a)
            longer, shorter = (b, a) if inserting else (a, b)
            vertex = next((i for i in range(len(longer)) if longer[:i]+longer[i+1:] == shorter), None)
            if vertex is None:
                continue
            segments = lambda points: [(points[i], points[(i+1) % len(points)]) for i in range(len(points) if closed else len(points)-1)]
            old_segments, new_segments = segments(a), segments(b)
            mapping = {}
            for i, endpoints in enumerate(old_segments):
                match = next((j for j, pair in enumerate(new_segments) if pair == endpoints), None)
                if match is not None:
                    mapping[i] = [match]
                elif inserting:
                    # Prepending/appending an open line creates a new segment;
                    # all old segments already matched above. Polygons wrap.
                    first = (vertex-1) % len(b)
                    mapping[i] = [first, vertex]
                else:
                    # Terrace edges carry wall attributes: the editor splices
                    # the outgoing edge, retaining the incoming wall record.
                    removed = vertex if closed else max(0, vertex-1)
                    mapping[i] = [] if i == removed else [i-1 if i > removed else i]
            changes[kind, old.get('id')] = mapping
    return changes


def _polygon_frame_changes(before, after):
    """Reshapes can move the polygon datum; rigid transforms carry the hosts."""
    changes = {}
    for ref in site_piece_refs(before):
        if ref['kind'] not in ('pad', 'pool', 'spa') or 'segment' in ref:
            continue
        a = site_piece_record(before, ref).get('polygon', [])
        b = (site_piece_record(after, ref) or {}).get('polygon', [])
        if a == b:
            continue
        old, new = piece_frame(before, ref), piece_frame(after, ref)
        if not old or not new or old == new:
            continue
        turn = dict(yaw_deg=new['yaw_deg']-old['yaw_deg'])
        def follows(i):
            delta = piece_vector(turn, [a[i][0]-a[0][0], a[i][1]-a[0][1], 0])
            return math.dist([b[0][j]+delta[j] for j in (0, 1)], b[i]) <= 1e-7
        if len(a) == len(b) and all(follows(i) for i in range(len(a))):
            continue
        changes[ref['kind'], ref['id']] = old, new
    return changes


def cascade_piece_items(before, after, *, reindex_site=True):
    """Delete dependents in the same transaction, including generic deletes.

    Ghost/lost pieces still have records and must retain their items.
    """
    def existed(building, ref):
        return (piece_identity(ref) in building['piece_identities'] if 'piece_identities' in building
                else piece_record(building, ref) is not None)
    def site_exists(plan, ref):
        identities = plan.get('site', {}).get('piece_identities')
        return piece_identity(ref) in identities if identities is not None else site_piece_record(plan, ref) is not None and site_segment_exists(plan, ref)
    changes = _segment_changes(before, after) if reindex_site else {}
    polygon_frames = _polygon_frame_changes(before, after) if reindex_site else {}
    def keep_segment(ref, point=None, vectors=()):
        if not ref or ref.get('site') is not True:
            return True
        frames = polygon_frames.get((ref.get('kind'), ref.get('id'))) if 'segment' not in ref else None
        if frames and point is not None:
            old, new = frames
            inverse = dict(yaw_deg=-new['yaw_deg'])
            world = piece_vector(old, point)
            point[:] = piece_vector(inverse, [old['origin'][i]+world[i]-new['origin'][i] for i in range(3)])
            for vector in vectors:
                if vector is not None:
                    vector[:] = piece_vector(inverse, piece_vector(old, vector))
        choices = changes.get((ref.get('kind'), ref.get('id')), {}).get(ref.get('segment'))
        if choices is None:
            return True
        if not choices:
            return False
        old = piece_frame(before, ref)
        target = choices[0]
        world = [old['origin'][i]+v for i,v in enumerate(piece_vector(old, point))] if old and point is not None else None
        if world is not None and len(choices) == 2:
            record = site_piece_record(after, ref)
            points = record.get('polyline', record.get('points', record.get('polygon', [])))
            def distance(segment):
                a, b = points[segment], points[(segment+1) % len(points)]
                delta = [b[i]-a[i] for i in (0,1)]
                t = max(0, min(1, sum((world[i]-a[i])*delta[i] for i in (0,1))/(sum(v*v for v in delta) or 1)))
                return sum((world[i]-a[i]-t*delta[i])**2 for i in (0,1))
            # Pointer inserts need not be collinear. min keeps the first half
            # on ties, including a point exactly at the inserted vertex.
            target = min(choices, key=distance)
        ref['segment'] = target
        if world is not None and (new := piece_frame(after, ref)) and old != new:
            record = site_piece_record(after, ref)
            points = record.get('polyline', record.get('points', record.get('polygon', [])))
            length = math.dist(points[target], points[(target+1) % len(points)])
            along = piece_vector(dict(yaw_deg=-new['yaw_deg']), [world[i]-new['origin'][i] for i in range(3)])[0]
            # The face turned: retain across/height and face-relative vectors.
            point[0] = max(0, min(length, along))
        return True
    for collection in ('furniture', 'devices'):
        if collection in after.get('site', {}):
            def keep_item(item):
                h = item.get('host') or {}
                ref = h.get('piece')
                if not ref or ref.get('site') is not True:
                    return True
                was_present = site_exists(before, ref)
                return keep_segment(ref, h.get('at'), (h.get('normal'),)) and (not was_present or site_exists(after, ref))
            after['site'][collection] = [i for i in after['site'][collection] if keep_item(i)]
    for b in after.get('buildings', []):
        old = next((p for p in before.get('buildings', []) if p['id'] == b['id']), None)
        if old is not None:
            removed = set()
            for collection in ('items', 'devices'):
                prior = {i['id'] for i in b.get(collection, [])}
                if collection in b:
                    b[collection] = [i for i in b[collection] if not (ref := (i.get('host') or {}).get('piece'))
                                     or not existed(old, ref) or piece_record(b, ref) is not None]
                removed.update(prior - {i['id'] for i in b.get(collection, [])})
            for name in ('flags', 'checked_flags'):
                if removed and name in b:
                    b[name] = [f for f in b[name] if not isinstance(f.get('piece'), str) or f['piece'] not in removed]
    def deleted(anchor):
        h = (anchor or {}).get('host', {})
        if h.get('kind') != 'piece':
            return False
        ref = dict(kind=h.get('piece_kind'), id=h.get('id'), **({'porch': h['porch']} if 'porch' in h else {}))
        if h.get('site') is True:
            ref.update(site=True, **({'segment':h['segment']} if 'segment' in h else {}))
            was_present = site_exists(before, ref)
            if not keep_segment(ref, anchor.get('local'), (anchor.get('normal'), anchor.get('facing'))):
                return True
            if 'segment' in ref:
                h['segment']=ref['segment']
            return was_present and not site_exists(after, ref)
        old = next((b for b in before.get('buildings', []) if b['id'] == h.get('building')), None)
        new = next((b for b in after.get('buildings', []) if b['id'] == h.get('building')), None)
        return old is not None and existed(old, ref) and (new is None or piece_record(new, ref) is None)
    for rows in after.get('light_fixtures', {}).values():
        rows[:] = [f for f in rows if not any(deleted(a) for a in [f.get('anchor'), *(f.get('anchors') or [])])]


def _rows(value):
    return value if isinstance(value, list) else [value] if isinstance(value, dict) else []


def site_piece_record(plan, ref):
    """Only real authored yard records; never fallback pick ids or shed guesses."""
    if not isinstance(ref, dict) or ref.get('site') is not True or ref.get('kind') not in SITE_PIECE_KINDS or not isinstance(ref.get('id'), str):
        return None
    site = plan.get('site', {})
    kind = ref['kind']
    rows = (_rows(site.get('pool')) if kind == 'pool' else
            [f for f in (site.get('pool') or {}).get('features', []) if f.get('kind') == 'spa'] if kind == 'spa' else
            _rows(site.get('fence')) if kind == 'fence' else
            _rows(site.get('fire_pit')) if kind == 'fire_pit' else
            site.get('fireplaces', []) if kind == 'yard_fireplace' else
            site.get('terraces', []) if kind == 'retaining_wall' else
            [*site.get('terraces', []), *[r for r in site.get('hardscape', []) if r.get('kind') in (None, 'pad', 'path')]])
    matches = [r for r in rows if r.get('id') == ref['id']]
    return matches[0] if len(matches) == 1 else None


def site_segment_exists(plan, ref):
    p = site_piece_record(plan, ref)
    if p is None:
        return False
    path = ref['kind']=='pad' and p.get('kind')=='path'
    if ref['kind'] not in ('fence', 'retaining_wall') and not path:
        return 'segment' not in ref
    points = p.get('points', []) if path else p.get('polyline', []) if ref['kind'] == 'fence' else p.get('polygon', [])
    i = ref.get('segment')
    valid=type(i) is int and 0 <= i < len(points)-(1 if ref['kind'] == 'fence' or path else 0)
    return valid and (ref['kind']!='retaining_wall' or bool(((p.get('edges') or [])[i:i+1] or [{}])[0].get('wall')) and ((p.get('edges') or [])[i:i+1] or [{}])[0].get('edge')=='sharp')


def site_piece_refs(plan):
    site = plan.get('site', {})
    for kind, rows in [('pad', [*site.get('terraces', []), *[r for r in site.get('hardscape', []) if r.get('kind') in (None,'pad','path')]]),
                       ('retaining_wall', site.get('terraces', [])), ('fence', _rows(site.get('fence'))),
                       ('pool', _rows(site.get('pool'))), ('spa', (site.get('pool') or {}).get('features', [])),
                       ('fire_pit', _rows(site.get('fire_pit'))), ('yard_fireplace', site.get('fireplaces', []))]:
        for p in rows:
            if not p.get('id') or kind == 'spa' and p.get('kind') != 'spa':
                continue
            path=kind=='pad' and p.get('kind')=='path'
            for extra in ([dict(segment=i) for i in range(len(p.get('points' if path else 'polyline' if kind == 'fence' else 'polygon', []))-(1 if kind == 'fence' or path else 0))]
                          if kind in ('fence','retaining_wall') or path else [{}]):
                ref=dict(kind=kind, id=p['id'], site=True, **extra)
                if site_segment_exists(plan,ref):
                    yield ref


def site_piece_frame(plan, ref):
    from services.twin_terrain import ground_at
    p = site_piece_record(plan, ref)
    if not _live(p) or not site_segment_exists(plan, ref):
        return None
    site = plan['site']; kind = ref['kind']
    if kind=='spa' and not _live(site.get('pool')):
        return None
    ground = lambda at: ground_at(site.get('terraces', []), at, site.get('grade_marks'))
    if kind=='pad' and p.get('kind')=='path':
        # Swept paving: authored segment start at draped ground + elevation.
        a,b=p['points'][ref['segment']:ref['segment']+2]
        return _frame([*a,ground(a)+p.get('elevation',0)],[b[j]-a[j] for j in (0,1)],None) if math.dist(a,b)>1e-9 else None
    if kind in ('fence', 'retaining_wall'):
        points = p['polyline' if kind == 'fence' else 'polygon']; i=ref['segment']
        a, b = points[i], points[(i+1)%len(points)]
        if math.dist(a,b) < 1e-9:
            return None
        if kind == 'retaining_wall' and not ((p.get('edges') or [])[i:i+1] or [{}])[0].get('wall'):
            return None
        # Fence: segment start at draped ground + elevation. Retaining wall:
        # terrace edge start at pad surface (the generator's top datum).
        return _frame([*a, ground(a)+(p.get('elevation',0) if kind=='fence' else 0)], [b[j]-a[j] for j in (0,1)], None)
    if kind in ('pad', 'pool', 'spa'):
        points=p.get('polygon', [])
        if len(points)<3 or math.dist(points[0],points[1])<1e-9:
            return None
        # Pad: first polygon vertex on draped ground/elevation. Pool/spa:
        # first outline vertex at the shared pool datum; coping is local z.
        datum = (site.get('pool') or {}).get('polygon',points)[0] if kind in ('pool','spa') else points[0]
        elevation = (site.get('pool') or {}).get('elevation',0) if kind in ('pool','spa') else p.get('elevation',0)
        seat = .12 if kind in ('pool','spa') and (site['pool'].get('coping',1) or 0)>0 else 0
        return _frame([*points[0],ground(datum)+elevation-seat], [points[1][j]-points[0][j] for j in (0,1)], None)
    if kind == 'yard_fireplace':
        from services.twin_yard_fireplaces import outline
        # Footprint centre at highest body corner, same floor as its generator.
        return dict(origin=[*p['at'],max(ground(q) for q in outline(p,False))],yaw_deg=p.get('rotation',0),level=None)
    # Fire pit: ring centroid on ground + elevation, yaw authored on the ring.
    points=p.get('polygon')
    at=[sum(q[j] for q in points)/len(points) for j in (0,1)] if points else p.get('at')
    return dict(origin=[*at,ground(at)+p.get('elevation',0)],yaw_deg=p.get('rotation',0),level=None) if at else None


def _chimney_top(building, p):
    """Mirror house_pieces.chimneyTop's footprint and 10-foot roof reach."""
    from services.twin_solar import faces, point, clip
    x,y = p['at']; w,d = p.get('size_ft',[3,3]); highest=nearby=None
    for face in faces(building):
        polygon=[point(face['plane'],uv)[:2] for uv in face['polygon']]
        def height(q):
            a,b,c=face['plane']
            return a*q[0]+b*q[1]+c
        footprint=polygon
        for line in ([1,0,-x+w/2],[-1,0,x+w/2],[0,1,-y+d/2],[0,-1,y+d/2]):
            footprint=clip(footprint,line)
        for q in footprint:
            highest=max(highest if highest is not None else -math.inf,height(q))
        near=polygon
        for i in range(128):
            angle=i*math.pi/64; a,b=math.cos(angle),math.sin(angle)
            limit=a*x+b*y+abs(a)*w/2+abs(b)*d/2+10
            near=clip(near,[-a,-b,limit])
        for q in near:
            nearby=max(nearby if nearby is not None else -math.inf,height(q))
    if highest is None:
        nearest=math.inf
        joints={j['id']:j['at'] for j in building.get('joints',[])}
        for wall in building.get('walls',[]):
            if not wall.get('exterior'):
                continue
            a=wall.get('from') or joints.get((wall.get('joints') or [None])[0])
            end=wall.get('to') or joints.get((wall.get('joints') or [None,None])[-1])
            if a is None or end is None:
                continue
            delta=[end[i]-a[i] for i in (0,1)]; length2=sum(v*v for v in delta)
            t=max(0,min(1,sum((p['at'][i]-a[i])*delta[i] for i in (0,1))/(length2 or 1)))
            distance=math.hypot(x-a[0]-t*delta[0],y-a[1]-t*delta[1])
            if distance<nearest:
                nearest=distance
                level=next((l for l in building.get('levels',[]) if l['id']==wall.get('level')), {})
                highest=level.get('elevation',0)+wall.get('height',level.get('ceiling',8))
        if highest is None:
            from services.twin_model_roofs import to_sections
            sections=[s for r in building.get('roofs',[]) for s in to_sections(r)]
            highest=sections[0].get('plate',8) if sections else 8
    return max(highest,nearby if nearby is not None else -math.inf)+p.get('top_ft',3)


def _site_wall_sides(plan, ref):
    """Generator's high-ground side at the agent's centred wall-face point."""
    from services.twin_terrain import ground_at
    p=site_piece_record(plan,ref); i=ref['segment']; points=p['polygon']
    a,b=points[i],points[(i+1)%len(points)]; length=math.dist(a,b)
    left=[-(b[1]-a[1])/length,(b[0]-a[0])/length]; mid=[(a[j]+b[j])/2 for j in (0,1)]
    site=plan['site']; sides=[ground_at(site.get('terraces',[]),[mid[j]+sign*left[j]*1e-5 for j in (0,1)],site.get('grade_marks')) for sign in (-1,1)]
    inward=1 if sum(q[0]*points[(j+1)%len(points)][1]-q[1]*points[(j+1)%len(points)][0] for j,q in enumerate(points))>0 else -1
    return (inward if abs(sides[1]-sides[0])<1e-9 else 1 if sides[1]>sides[0] else -1),sides


def piece_bounds(building, ref):
    """Authored body bounds in the registered frame, for agent face placement.

    Render hits remain authoritative for hand placement and build-time reseating.
    x runs along the piece; front follows its exposed/inward side.
    """
    p, f = piece_record(building, ref), piece_frame(building, ref)
    if p is None or f is None:
        raise ValueError('The host piece is missing.')
    if ref.get('site') is True:
        kind = ref['kind']
        if kind == 'yard_fireplace':
            w,d=p.get('width_ft',6),p.get('depth_ft',3)
            return [-w/2,-d/2,0],[w/2,d/2,p.get('height_ft',7)]
        if kind == 'fence':
            points=p['polyline']; i=ref['segment']; length=math.dist(points[i],points[i+1])
            post = 2.5/12 if p.get('type')=='panel' else 2/12 if p.get('type') in ('metal', 'cable') else 4/12
            # Default front targets a post face, a real surface even for open infill.
            return [-post/2,-post/2,0],[post/2,post/2,p.get('height',6)]
        if kind == 'retaining_wall':
            points=p['polygon']; i=ref['segment']; wall=p['edges'][i]['wall']
            from services.twin_terrain import wall_top
            site=building['site']; pads=site.get('terraces',[]); marks=site.get('grade_marks')
            top=wall_top(pads,p,i,.5,marks)-f['origin'][2]
            side,heights=_site_wall_sides(building,ref)
            ys=[-side*.04,side*wall.get('thickness_in',8)/12]
            return [0,min(ys),min(heights)-.5-f['origin'][2]],[math.dist(points[i],points[(i+1)%len(points)]),max(ys),top]
        if kind == 'fire_pit' and not p.get('polygon'):
            r=p.get('radius',2)
            return [-r,-r,0],[r,r,p.get('height_in',18)/12+.16]
        if kind=='pad' and p.get('kind')=='path':
            i=ref['segment']; length=math.dist(p['points'][i],p['points'][i+1]); half=p.get('width',3)/2
            return [0,-half,0],[length,half,.3]
        inverse=dict(yaw_deg=-f['yaw_deg'])
        points=[piece_vector(inverse,[q[0]-f['origin'][0],q[1]-f['origin'][1],0]) for q in p['polygon']]
        z = (.45 if kind=='pool' else .45+((p.get('raise_in',12)/12) if p.get('mode','raised')=='raised' else 0) if kind=='spa'
             else p.get('height_in',18)/12+.16 if kind=='fire_pit' else .3)
        return [min(q[0] for q in points),min(q[1] for q in points),0],[max(q[0] for q in points),max(q[1] for q in points),z]
    kind = ref['kind']
    level = next((l for l in building.get('levels', []) if l['id'] == f['level']), {})
    height = level.get('ceiling', 9)
    if kind == 'run':
        from services.twin_runs import kitchen_run, run_depth, run_top, element_spec, bath_element_top
        r = kitchen_run(p)
        fr = floor_piece_frame(building, p) if floor_piece(p) else run_frame(building, p)
        depth = run_depth(p)/12
        width = fr['box']['hi'][0]-fr['box']['lo'][0] if floor_piece(p) else fr['width_ft']
        top = None if floor_piece(p) else run_top(building,p)
        cap=(top or {}).get('top_in',height*12)
        if floor_piece(p):
            height=(r.get('height_in') or 37.5)/12
        elif r['kind']=='built_in':
            height=max((cap if e['upper']['type']!='none' else min(cap,element_spec(r,e)['top_in'] or cap)
                        for e in r['elements']),default=cap)/12
        elif r['kind']=='bath':
            height=max((bath_element_top(r,e,cap) for e in r['elements']),default=cap)/12
        else:
            upper_top=r['uppers']['bottom_in']+r['uppers']['height_in']
            height=max((cap if e['upper']['type'] in ('stacked','chimney_hood') else upper_top
                        if e['upper']['type']!='none' or e['type'] in ('oven_tower','pantry','wine_column') or e['type']=='fridge' and e['variant']=='panel'
                        else 70 if e['type']=='fridge' else 37.5 for e in r['elements']),default=37.5)/12
        if floor_piece(p):
            inverse=dict(f,yaw_deg=-f['yaw_deg'])
            corners=[piece_vector(inverse,[q[0]-f['origin'][0],q[1]-f['origin'][1],0]) for q in fr['footprint']]
            return [min(q[0] for q in corners),min(q[1] for q in corners),0], [max(q[0] for q in corners),max(q[1] for q in corners),height]
        # runFrame.along is wall direction; a right-side run faces -local y.
        sign = 1 if p['host']['side'] == 'left' else -1
        return [min(0, -sign*width), min(0, sign*depth), 0], [max(0, -sign*width), max(0, sign*depth), height]
    if kind == 'porch_fireplace':
        from services.twin_porch_fireplaces import porch_fireplace
        r = porch_fireplace(p); w, d = r['width_ft'], r['depth_ft']
        # The side axis follows the polygon; compute the actual face in frame.
        po = next(po for po in _porches(building) if po['id'] == ref['porch'])
        room = next((r for r in building.get('rooms', []) if r['id'] == ref['porch']), dict(po, kind='porch', level=f['level']))
        fr = porch_fireplace_frame(building, room, p)
        inverse = dict(f, yaw_deg=-f['yaw_deg'])
        face = piece_vector(inverse, [fr['face'][0]-f['origin'][0], fr['face'][1]-f['origin'][1], 0])
        back = piece_vector(inverse, [fr['out'][0]*d, fr['out'][1]*d, 0])
        return [-w/2, min(face[1], face[1]+back[1]), 0], [w/2, max(face[1], face[1]+back[1]), height]
    if kind == 'porch_post':
        size = p.get('size', .5)
        return [-size/2, -size/2, 0], [size/2, size/2, p.get('height', height)]
    if kind == 'chimney':
        w, d = p.get('size_ft', [3, 3])
        return [-w/2, -d/2, 0], [w/2, d/2, _chimney_top(building,p)]
    if kind == 'porch':
        inverse = dict(f, yaw_deg=-f['yaw_deg'])
        points = [piece_vector(inverse, [q[0]-f['origin'][0], q[1]-f['origin'][1], 0]) for q in p['polygon']]
        return [min(q[0] for q in points), min(q[1] for q in points), 0], [max(q[0] for q in points), max(q[1] for q in points), height]
    if kind == 'stair':
        path = p.get('path') or [p['from'],p['to']]
        inverse = dict(f,yaw_deg=-f['yaw_deg'])
        points = [piece_vector(inverse,[q[0]-f['origin'][0],q[1]-f['origin'][1],0]) for q in path]
        half = p.get('width',3)/2
        return [min(q[0] for q in points),min(q[1] for q in points)-half,0], [max(q[0] for q in points),max(q[1] for q in points)+half,p.get('rise_to',height)-f['origin'][2]]
    if kind in ('porch_door','porch_stair'):
        po = next(po for po in _porches(building) if po['id'] == ref['porch'])
        room = next((r for r in building.get('rooms', []) if r['id'] == ref['porch']),dict(po,kind='porch',level=f['level']))
        fr = (porch_door_frame if kind=='porch_door' else porch_stair_frame)(building,room,p)
        w = fr['length']
        if kind=='porch_door':
            return [-w/2,-.125,0], [w/2,.125,fr['height_ft']]
        from services.twin_porch_stairs import porch_stair_footprint
        polygon = porch_stair_footprint(building,room,p,po)
        inverse = dict(f,yaw_deg=-f['yaw_deg'])
        points = [piece_vector(inverse,[q[0]-f['origin'][0],q[1]-f['origin'][1],0]) for q in polygon]
        return [min(q[0] for q in points),min(q[1] for q in points),-max(0,f['origin'][2])], [max(q[0] for q in points),max(q[1] for q in points),0]
    w = p.get('width_ft', 3)
    return [-w/2, -.25, 0], [w/2, .25, p.get('height_ft', height)]


def resolve_piece_host(building, host):
    """Expand the agent's face shorthand; stored hosts only contain at/normal."""
    if not isinstance(host, dict) or 'piece' not in host or 'face' not in host:
        return host
    if isinstance(host['piece'], dict):
        if 'site' in building and host['piece'].get('site') is not True:
            raise ValueError('A site item cannot host on a building piece.')
        if 'site' not in building and host['piece'].get('site') is True:
            raise ValueError('A building item cannot host on a site piece.')
    if set(host) - {'piece', 'face', 'u', 'z'}:
        raise ValueError('Choose a piece face or explicit at and normal.')
    face = host['face']
    if face not in ('front', 'top', 'left', 'right'):
        raise ValueError('Choose front, top, left or right for the piece face.')
    lo, hi = piece_bounds(building, host['piece'])
    at = [(a+b)/2 for a,b in zip(lo, hi)]
    ref = host['piece']; p = piece_record(building, ref)
    sign = 1
    if ref.get('site') is True and ref['kind']=='retaining_wall':
        sign=-_site_wall_sides(building,ref)[0]
    elif ref['kind'] == 'run' and not floor_piece(p):
        sign = 1 if p['host']['side'] == 'left' else -1
    elif ref['kind'] in ('porch_fireplace', 'porch_door', 'porch_stair'):
        f = piece_frame(building, ref)
        po = next(po for po in _porches(building) if po['id'] == ref['porch'])
        room = next((r for r in building.get('rooms', []) if r['id'] == ref['porch']), dict(po, kind='porch', level=f['level']))
        fr = dict(porch_fireplace=porch_fireplace_frame, porch_door=porch_door_frame,
                  porch_stair=porch_stair_frame)[ref['kind']](building, room, p)
        inward = piece_vector(dict(f, yaw_deg=-f['yaw_deg']), [*(fr['inward'] if 'inward' in fr else [-v for v in fr['out']])[:2], 0])
        sign = 1 if inward[1] > 0 else -1
    # Viewer faces the front: their left is +x when front is +y.
    axis, end, normal = {'front':(1, int(sign > 0), [0,sign,0]), 'top':(2, 1, [0,0,1]),
                         'left':(0, int(sign > 0), [sign,0,0]),
                         'right':(0, int(sign < 0), [-sign,0,0])}[face]
    at[axis] = (lo, hi)[end][axis]
    for key, coordinate in (('u', 1 if axis == 0 else 0), ('z', 2)):
        if key in host:
            value = host[key]
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError('Choose finite piece face coordinates.')
            if coordinate == axis:
                raise ValueError('Height on the top face is fixed by the piece.')
            at[coordinate] = lo[coordinate]+value if key == 'u' else value
            if not lo[coordinate]-1e-6 <= at[coordinate] <= hi[coordinate]+1e-6:
                raise ValueError('Keep the coordinates within the piece face.')
    return dict(piece=dict(host['piece']), at=at, normal=normal)


def reframe_piece_items(building, before, ref, fixtures=()):
    """A merged wall can reverse its run frame without moving the actual face.

    Convert through the old plan point/normal, rather than assuming a fixed
    handedness or zero origin shift. A reversal negates both plan components.
    """
    old = before['piece_frames'].get(piece_identity(ref)) if 'piece_frames' in before else piece_frame(before, ref)
    new = piece_frame(building, ref)
    if old is None or new is None:
        return
    inverse = dict(new, yaw_deg=-new['yaw_deg'])
    for item in [*building.get('items', []), *building.get('devices', [])]:
        h = item.get('host') or {}
        target = h.get('piece')
        if not isinstance(target, dict) or any(target.get(k) != ref.get(k) for k in ('kind', 'id', 'porch')):
            continue
        at, normal = piece_vector(old, h['at']), piece_vector(old, h['normal'])
        h['at'] = piece_vector(inverse, [old['origin'][i]+at[i]-new['origin'][i] for i in range(3)])
        h['normal'] = piece_vector(inverse, normal)
    for fixture in fixtures:
        for anchor in [fixture.get('anchor'), *(fixture.get('anchors') or [])]:
            h = (anchor or {}).get('host', {})
            if (h.get('kind') != 'piece' or h.get('building') != building['id']
                    or h.get('piece_kind') != ref['kind'] or h.get('id') != ref['id']
                    or h.get('porch') != ref.get('porch')):
                continue
            at = piece_vector(old, anchor['local'])
            anchor['local'] = piece_vector(inverse, [old['origin'][i]+at[i]-new['origin'][i] for i in range(3)])
            for field in ('normal', 'facing'):
                if field in anchor:
                    anchor[field] = piece_vector(inverse, piece_vector(old, anchor[field]))
