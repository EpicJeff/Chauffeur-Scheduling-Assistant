"""Apply photographic measurements to a draft. No persistence or external reads.

Protection records carry absolute plan segments, including the original read
geometry of edited/deleted openings, so generated ids need not match saved ids.
"""
from copy import deepcopy
import hashlib
import json
import math
import re
import logging

logger = logging.getLogger(__name__)

import numpy as np

from services import twin_facade_photos as photos

FIELDS = ('levels', 'walls', 'openings', 'stairs')


def source(fragment):
    return {'building': {k: deepcopy(fragment['building'][k]) for k in FIELDS if k in fragment['building']},
            'checks': deepcopy(fragment.get('checks', {}))}


def restore(fragment, saved):
    for k in FIELDS:
        fragment['building'].pop(k, None)
    fragment['building'].update(deepcopy(saved['building']))
    if saved['checks']:
        fragment['checks'] = deepcopy(saved['checks'])
    else:
        fragment.pop('checks', None)


def _frame(w):
    a = np.array(w['from'], dtype=float)
    d = np.array(w['to'], dtype=float)-a
    length = float(np.linalg.norm(d))
    return a, d/length, length


def _point(o, walls):
    w = walls.get(o.get('wall'))
    if w is None:
        return None
    a, u, _ = _frame(w)
    return a+u*o['at']


def _host(point, run, walls, width):
    candidates = []
    for w in walls.values():
        if not w.get('exterior') or w['level'] != run['level']:
            continue
        a, u, length = _frame(w)
        if max(abs(photos._cross(u, np.array(run[k])-a)) for k in ('from', 'to')) > .06:
            continue
        at = float((point-a)@u)
        if not -1e-8 <= at <= length+1e-8 or width > length:
            continue
        fitted = min(length-width/2, max(width/2, at))
        if abs(fitted-at) <= .5+1e-9:
            candidates.append((abs(fitted-at), w['id'], fitted))
    return min(candidates) if candidates else None


def _on_run(point, run):
    a, u, length = _frame(run)
    return abs(photos._cross(u, point-a)) <= .06 and -.01 <= (point-a)@u <= length+.01


def _same_line(piece, run):
    # A wall piece as it was drawn, compared with the joined drawn wall.
    ra, ru, reach = _frame(run)
    pa, pu, length = _frame(piece)
    ends = [(p-ra)@ru for p in (pa, pa+pu*length)]
    return bool(abs(float(pu@ru)) > .99 and min(ends) < reach and max(ends) > 0
                and max(abs(photos._cross(ru, np.array(piece[k])-ra)) for k in ('from', 'to')) <= .06)


def _project_protected(protected, runs):
    """Use wall provenance first, then the nearest local parallel run within a foot."""
    result = deepcopy(protected)
    for row in result.get('openings', []):
        provenance = row.get('wall_geometry')
        if provenance and not any(_same_line(provenance, run) for run in runs if run['level'] == row['level']):
            provenance = None  # The drawing no longer holds that wall.
        projected = []
        for g in row.get('geometry', []):
            if 'from' not in g or 'to' not in g:
                projected.append(g)
                continue
            a, u, length = _frame(g)
            center = a+u*length/2
            choices = []
            for run in runs:
                if run['level'] != row['level']:
                    continue
                ra, ru, reach = _frame(run)
                if abs(float(u@ru)) < .99 or not -.01 <= (center-ra)@ru <= reach+.01:
                    continue
                across = abs(photos._cross(ru, center-ra))
                if _same_line(provenance, run) if provenance else across <= 1:
                    choices.append((across, run['id'], ra, ru))
            if choices:
                _, _, ra, ru = min(choices, key=lambda c:c[:2])
                g = {k:(ra+ru*((np.array(g[k])-ra)@ru)).tolist() for k in ('from','to')}
            projected.append(g)
        row['geometry'] = projected
    return result


def _blocked(point, level, protected, width=None):
    for row in protected.get('openings', []):
        if row['level'] != level:
            continue
        geometry = row.get('geometry', [])
        if width is not None and not row.get('deleted'):
            geometry = geometry[:1]  # Collision uses the person's actual place.
        for g in geometry:
            if 'from' in g and 'to' in g:
                a, u, length = _frame(g)
                if width is None:
                    if np.linalg.norm(point-(a+u*length/2))<=1:
                        return True
                elif abs(photos._cross(u, point-a)) <= .15 and -width/2+1e-8 < (point-a)@u < length+width/2-1e-8:
                    return True
    return False


def _overlap(a, b, walls):
    wa, wb = walls.get(a.get('wall')), walls.get(b.get('wall'))
    if not wa or not wb or wa['level'] != wb['level']:
        return False
    pa, pb = _point(a, walls), _point(b, walls)
    _, u, _ = _frame(wa)
    return (abs(photos._cross(u, pb-pa)) < .1
            and abs((pb-pa)@u) < (a['width']+b['width'])/2-1e-8
            and min(a['head'], b['head']) > max(a.get('sill', 0), b.get('sill', 0))+.01)


def _full_frame(measure, solved):
    # The solver deliberately returns dimensions, not parser metadata. Inspect
    # the cached parsed marks supplied by the build for the single-photo rule.
    for read in solved.get('reads', []):
        if read['photo'] not in measure['photos']:
            continue
        for mark in read['marks'].get('openings', []):
            if mark['wall'] != measure['wall'] or mark['kind'] != 'window' or not all(mark['corners']):
                continue
            record = next((p for p in solved['photos'] if p['photo']==read['photo'] and p.get('used')), None)
            if not record or not record.get('camera'):
                continue
            camera = np.array(record['camera'])
            w = solved['_walls'][measure['wall']]
            a, u, _ = _frame(w)
            center = np.array(measure['center'])
            pts = [[*(center+u*d), w['base']+z] for d, z in
                   [(-measure['width']/2, measure['sill']), (measure['width']/2, measure['head'])]]
            uv, depth = photos._project(camera, np.array(pts))
            marked = np.array(mark['corners'])
            if min(depth)>0 and np.linalg.norm(uv.mean(0)-marked.mean(0)) <= 12:
                return True
    return False


def _visible(o, run, context, solved, accepted):
    """All four frame corners must be in shot and unoccluded, conservatively."""
    center = o['_center']
    a, u, _ = _frame(run)
    points = np.array([[*(center+u*d), context['levels'][run['level']]['base']+z]
                       for d in (-o['width']/2, o['width']/2) for z in (o.get('sill',0), o['head'])])
    for p in solved.get('photos', []):
        if not p.get('used') or not p.get('camera') or (p['photo'], run['id']) not in accepted:
            continue
        camera = np.array(p['camera'])
        direction = camera[1:3]-center
        if direction@np.array(run['normal'])/np.linalg.norm(direction)+1e-9 < math.sin(math.radians(35)):
            continue
        read = next((r for r in solved.get('reads', []) if r['photo']==p['photo']), None)
        if read is None:
            continue
        uv, depth = photos._project(camera, points)
        size = np.array(read['size'])
        if min(depth)<=0 or not np.all((uv >= size*.05) & (uv <= size*.95)):
            continue
        hidden = False
        for q in context['walls']:
            if q['id']==run['id']:
                continue
            qa, qu, length = _frame(q)
            normal = np.array([*q['normal'], 0])
            for point in points:
                ray = point-camera[1:4]
                den = ray@normal
                if abs(den)<1e-9:
                    continue
                t = (np.array([*qa, q['base']])-camera[1:4])@normal/den
                hit = camera[1:4]+ray*t
                if (1e-6<t<1-1e-6 and 0 <= (hit[:2]-qa)@qu <= length
                        and q['base'] <= hit[2] <= solved.get('plates', {}).get(q['level'], {}).get('value', context['levels'][q['level']]['plate'])):
                    hidden = True
        if not hidden:
            return True
    return False


def apply(fragment, context, solved, *, protected):
    """Mutate only the supplied draft; return deduplicated plain review flags.

    The saved source makes repeated application (and applying a newer solve to
    the same fragment) equivalent to a single application to the drawing.
    """
    from services import twin_build as build

    saved = fragment.setdefault('_facade_source', source(fragment))
    restore(fragment, saved)
    b = fragment['building']
    levels = sorted(b['levels'], key=lambda l: (l['elevation'], l['id']))
    original = {l['id']: (l['elevation'], l['ceiling']) for l in levels}
    drawn = build._drawn_heights(fragment)
    evidence = fragment.get('checks', {}).get('heights', [])
    active = set()
    # The provisional merge already honours these values. Use the same floors
    # here when converting absolute opening heights and propagating carriers.
    # This copies the person's value; it never substitutes a photo measurement.
    for l in levels:
        authored = protected.get('levels', {}).get(l['id'], {})
        for field in ('elevation','ceiling'):
            if field in authored and l[field]!=authored[field]:
                l[field] = authored[field]
                active.add(l['id'])
    stacked = all(abs(original[upper['id']][0] - (original[lower['id']][0] + original[lower['id']][1]
                       + drawn.get((upper['id'], 'framing'), build._DEFAULT_FLOOR_FRAMING_FT))) <= 1
                  for lower, upper in zip(levels, levels[1:]))
    if not stacked:
        logger.info('Facade heights kept: building has split levels.')
    for i, l in enumerate(levels):
        lid = l['id']
        if not stacked:
            continue
        if active and lid not in protected.get('levels', {}) and not l.get('src', {}).get('person'):
            build._photo_level_elevation(levels, i, original, drawn, active)
        plate = solved.get('plates', {}).get(lid)
        if (not plate or plate['error'] >= .35 or lid in protected.get('levels', {}) or l.get('src', {}).get('person')
                or re.search(r'\battic\b', l.get('name', ''), re.I)
                or (lid, 'ceiling') in drawn or (lid, 'plate') in drawn):
            continue
        raw = plate['value']-l['elevation']
        old = [h for h in evidence if h.get('source')=='photo' and h.get('scale_ref')=='pixel rows' and h['level']==lid]
        # One vote per READ, not one per photo in a read.
        per_read = {}
        for h in old:
            for r in h.get('measurements', []):
                if r.get('used'):
                    per_read.setdefault(r.get('read', 0), []).append(r)
        votes = [(i, min(r['rank'] for r in rs), build.median(r['ceiling'] for r in rs)) for i, rs in per_read.items()]
        group = build._height_read_group(votes)[1] if votes else {}
        if len(group)>=2 or (len(group)==1 and abs(next(iter(group.values()))-raw)<=.35+1e-9):
            continue
        ceiling = build._snap_photo_ceiling(raw)
        if not build._MIN_PHOTO_CEILING_FT <= ceiling <= build._MAX_PHOTO_CEILING_FT:
            continue
        l['ceiling'] = ceiling
        active.add(lid)
        fragment.setdefault('checks', {}).setdefault('heights', []).append(dict(
            level=lid, field='ceiling', source='photo', scale_ref='house photos', raw=raw,
            snap=ceiling, value=ceiling, error=plate['error'], photos=plate['photos']))
    build._photo_height_dependents(b, original)
    walls = {w['id']: w for w in b.get('walls', []) if 'from' in w and 'to' in w}
    # Drafts may use joints, just as contexts does.
    joints = {j['id']: j['at'] for j in b.get('joints', [])}
    for w in b.get('walls', []):
        if w['id'] not in walls and len(w.get('joints', []))==2:
            walls[w['id']] = {**w, 'from': joints[w['joints'][0]], 'to': joints[w['joints'][1]]}
    protected = {**protected, 'openings': list(protected.get('openings', []))}
    known = {p.get('id') for p in protected['openings']}
    for o in b.get('openings', []):
        if o.get('src', {}).get('person') and o['id'] not in known and o.get('wall') in walls:
            w = walls[o['wall']]
            a, u, _ = _frame(w)
            geometry = {k:(a+u*d).tolist() for k,d in [('from',o['at']-o['width']/2),('to',o['at']+o['width']/2)]}
            protected['openings'].append(dict(id=o['id'],kind=o['kind'],level=w['level'],geometry=[geometry]))
    runs = {w['id']: w for w in context['walls']}
    protected = _project_protected(protected, context['walls'])
    flags = {}

    def flag(w, reason, text):
        n = w['normal']
        side = ('right' if n[0]>0 else 'left') if abs(n[0])>abs(n[1]) else ('rear' if n[1]>0 else 'front')
        name = next((l.get('name') if l.get('name') and l['name']!=l['id'] else f'storey {i+1}'
                     for i,l in enumerate(levels) if l['id']==w['level']), 'storey')
        flags[(w['id'], reason)] = dict(level=w['level'], at=((np.array(w['from'])+w['to'])/2).tolist(),
                                       text=f'{side.capitalize()} wall, {name}: {text}', source='facade photos')

    candidates = []
    for o in b.get('openings', []):
        point = _point(o, walls)
        if point is None or not walls[o['wall']].get('exterior') or o.get('src', {}).get('person') or 'gable' in o:
            continue
        w = next((w for w in context['walls'] if walls[o['wall']]['level']==w['level'] and _on_run(point,w)), None)
        if w and not _blocked(point,w['level'],protected):
            candidates.append((o, w, point))
    measurements = sorted(solved.get('openings', []), key=lambda m: (m['wall'], tuple(m['center']), m['kind'], json.dumps(m,sort_keys=True)))
    good = []
    for m in measurements:
        w = runs.get(m['wall'])
        if w is None:
            continue
        if m.get('high'):
            flag(w,'high','The photos show an opening above the wall. Check it.')
        elif m['errors']['center']<=.75:
            good.append(m)
    pairs = []
    for mi, m in enumerate(good):
        for oi, (o, w, point) in enumerate(candidates):
            kind = 'door' if o['kind']=='slider' else o['kind']
            distance = float(np.linalg.norm(point-np.array(m['center'])))
            if m['wall']==w['id'] and m['level']==w['level'] and kind==m['kind'] and distance<=3+1e-9:
                pairs.append((distance, o['id'], mi, oi))
        # Hand openings and deletions participate in the SAME nearest-pair
        # ordering, reserving one frame without changing the person's piece.
        for p in protected['openings']:
            if p['level']!=m['level']:
                continue
            kind = 'door' if p.get('kind')=='slider' else p.get('kind','window')
            if kind!=m['kind']:
                continue
            identity = p.get('id') or hashlib.sha256(json.dumps(p,sort_keys=True).encode()).hexdigest()
            for g in p['geometry']:
                if 'from' not in g or 'to' not in g:
                    continue
                center = (np.array(g['from'])+g['to'])/2
                if _on_run(center,runs[m['wall']]):
                    distance = float(np.linalg.norm(center-np.array(m['center'])))
                    if distance<=3+1e-9:
                        pairs.append((distance,'protected:'+identity,mi,('protected',identity)))
    used_m, used_o, accepted = set(), set(), set()
    originals = {o['id']: deepcopy(o) for o in b.get('openings', [])}
    changed = set()
    for distance, _, mi, oi in sorted(pairs):
        if mi in used_m or oi in used_o:
            continue
        used_m.add(mi)
        used_o.add(oi)
        if isinstance(oi,tuple):
            accepted.update((p,good[mi]['wall']) for p in good[mi]['photos'])
            continue
        o, w, point = candidates[oi]
        m = good[mi]
        accepted.update((p,w['id']) for p in m['photos'])
        candidate = deepcopy(o)
        if not build._printed_opening(o):
            width_measured = heights_measured = False
            if m['errors']['width']<=.75:
                width = round(m['width']*4)/4
                if m['kind']=='garage':
                    standards = (8, 9, 10, 12, 16, 18)
                    if o['width'] in standards and abs(m['width']-o['width']) <= min(1, 3*m['errors']['width'])+1e-9:
                        width = o['width']
                    else:
                        nearest = min(standards, key=lambda v: abs(v-m['width']))
                        width = nearest if abs(nearest-m['width'])<=.5 else o['width']
                if abs(m['width']-o['width']) > max(.25, m['errors']['width'])+1e-9:
                    candidate['width'] = width
                width_measured = True
            head_ok = m.get('heights', True) and m['errors']['head']<=.5
            head_ok &= m['errors']['sill']<=.5
            if head_ok:
                delta = context['levels'][w['level']]['base']-next(l['elevation'] for l in levels if l['id']==w['level'])
                head = m['head']+delta if m['kind']=='window' else o.get('sill',0)+m['head']-m['sill']
                if abs(head-o['head']) > max(.25, m['errors']['head'])+1e-9:
                    candidate['head'] = round(head*4)/4
                if m['kind']=='window' and abs(m['sill']+delta-o.get('sill',0)) > max(.25, m['errors']['sill'])+1e-9:
                    candidate['sill'] = round((m['sill']+delta)*4)/4
                if m['kind']=='window' and candidate['head']-candidate.get('sill',0)<1:
                    # A drawn edge kept beside a measured one can close the
                    # frame. Then both measured edges belong together.
                    candidate['head'], candidate['sill'] = [round((m[k]+delta)*4)/4 for k in ('head','sill')]
                heights_measured = True
            height = walls[o['wall']]['height']
            overshoot = candidate['head']-height
            if 0<overshoot<=.5+1e-9:
                shift = candidate['head']-math.floor(height*4+1e-9)/4
                candidate['head'] -= shift
                if m['kind']=='window':
                    candidate['sill'] -= shift
            valid = (candidate['width']>0 and 0<=candidate.get('sill',0)<candidate['head']<=height
                     and (m['kind']!='window' or candidate['head']-candidate.get('sill',0)>=1))
            if not valid:
                candidate = deepcopy(o)
            elif width_measured or heights_measured:
                candidate['size_source'] = 'photo'
                if width_measured: candidate['facade_width_measured'] = True
                if heights_measured: candidate['facade_heights_measured'] = True
                candidate.pop('head_defaulted',None)
        target = np.array(m['center']) if distance>math.hypot(m['errors']['center'],.5) else point
        host = _host(target,w,walls,candidate['width'])
        if host and np.linalg.norm(_point({'wall':host[1],'at':host[2]},walls)-point)<=3+1e-9:
            candidate.update(wall=host[1], at=host[2])
            candidate['facade_place_measured'] = True
        elif candidate['width']!=o['width']:
            old_fit = _host(point,w,walls,candidate['width'])
            if old_fit is None or old_fit[1]!=o['wall'] or abs(old_fit[2]-o['at'])>1e-8:
                candidate['width'] = o['width']
        if candidate!=o:
            if _blocked(_point(candidate,walls),w['level'],protected,candidate['width']):
                flag(w,'overlap','Measured openings overlap. I kept the drawing. Check them.')
                continue
            old_wall = walls[o['wall']]
            a, u, _ = _frame(old_wall)
            candidate['facade_drawn_geometry'] = {k:(a+u*d).tolist() for k,d in
                                                 [('from',o['at']-o['width']/2),('to',o['at']+o['width']/2)]}
            o.clear()
            o.update(candidate)
            changed.add(o['id'])
    # Reject all participants together; checking after each move is order dependent.
    collisions = set()
    all_openings = b.setdefault('openings', [])
    for i, o in enumerate(all_openings):
        for q in all_openings[i+1:]:
            if (o['id'] in changed or q['id'] in changed) and _overlap(o,q,walls):
                collisions.update((o['id'],q['id']))
    for o in all_openings:
        if o['id'] in collisions:
            o.update(deepcopy(originals[o['id']]))
            for key in set(o)-set(originals[o['id']]):
                o.pop(key)
            w = next((w for _,w,p in candidates if _on_run(_point(o,walls),w) and w['level']==walls[o['wall']]['level']),None)
            if w:
                flag(w,'overlap','Measured openings overlap. I kept the drawing. Check them.')
    added = []
    metadata = {**solved, '_walls':runs}
    for mi, m in enumerate(good):
        if mi in used_m:
            continue
        w = runs[m['wall']]
        if m['kind']!='window':
            kind = 'garage door' if m['kind']=='garage' else 'door'
            flag(w,'unmatched '+m['kind'],f'The photos show a {kind} missing from the drawing. Check it.')
            if m['kind']=='garage':
                flags[(w['id'], 'unmatched garage')]['facade_missing'] = dict(kind='garage', center=m['center'], wall=[w['from'],w['to']])
            continue
        if m.get('heights') is False:
            flag(w,'unmatched window','The photos show a window missing from the drawing. Check it.')
            continue
        if m['errors']['width']>.75 or (len(set(m['photos']))<2 and not _full_frame(m,metadata)):
            continue
        # New frames use the same size bounds, absolute-height conversion and
        # piece fit as matched frames.
        delta = context['levels'][w['level']]['base']-next(l['elevation'] for l in levels if l['id']==w['level'])
        if max(m['errors']['sill'],m['errors']['head'])>.5:
            continue
        width = round(m['width']*4)/4
        host = _host(np.array(m['center']),w,walls,width)
        if not host:
            continue
        sill, head = [round((m[k]+delta)*4)/4 for k in ('sill','head')]
        height = walls[host[1]]['height']
        if 0<head-height<=.5:
            limit = math.floor(height*4+1e-9)/4
            sill, head = sill-(head-limit), limit
        if width<=0 or not 0<=sill<head<=height or head-sill<1:
            continue
        identity = [w['level'],w['from'],w['to'],[round(float(n),3) for n in m['center']]]
        o = dict(id='facade-window:'+hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:16],
                 wall=host[1], at=host[2], width=width, sill=sill, head=head, kind='window', size_source='photo',
                 facade_place_measured=True, facade_width_measured=True, facade_heights_measured=True, facade_added=True)
        if any(_overlap(o,q,walls) for q in all_openings):
            continue
        # A person's newly placed opening might not occur in the draft.
        if _blocked(_point(o,walls),w['level'],protected,o['width']):
            continue
        all_openings.append(o)
        added.append((o, w))
        accepted.update((p,w['id']) for p in m['photos'])
        flag(w,'added','I added this window from the photos. Check it.')
    for oi, (o,w,point) in enumerate(candidates):
        if oi in used_o or o['kind']!='window':
            continue
        # Even a rejected frame makes absence uncertain.
        if any(m['wall']==w['id'] and np.linalg.norm(np.array(m['center'])-point)<(m['width']+o['width'])/2 for m in measurements):
            continue
        if _visible({**o,'_center':point},w,context,solved,accepted):
            a, u, _ = _frame(w)
            offsets = [float((_point(q,walls)-point)@u) for q,run in added if run['id']==w['id']]
            if any(-5<=d<-3 for d in offsets) and any(3<d<=5 for d in offsets):
                flags.pop((w['id'], 'added'), None)
                flag(w,'missing','The photos show two windows either side of a drawn one. I added them and kept the drawn one. Check it.')
                continue
            flag(w,'missing','The drawing shows a window the photos do not show. I kept it. Check it.')
    return [flags[k] for k in sorted(flags)]


def settle_flags(house):
    """Remove a missing-garage flag once the finished geometry contains it."""
    if not any(f.get('facade_missing') for f in house.get('flags', [])):
        return
    walls = {w['id']: w for w in house.get('walls', []) if 'from' in w and 'to' in w}
    def resolved(flag):
        mark = flag.get('facade_missing')
        if not mark or mark.get('kind')!='garage':
            return False
        a, end = map(np.asarray, mark['wall'])
        u = (end-a)/np.linalg.norm(end-a)
        for o in house.get('openings', []):
            w = walls.get(o.get('wall'))
            if o.get('kind')!='garage' or not w or w['level']!=flag['level']:
                continue
            if max(abs(photos._cross(u, np.asarray(w[k])-a)) for k in ('from','to'))>.06:
                continue
            point = _point(o,walls)
            if np.linalg.norm(point-np.asarray(mark['center']))<=3+1e-9:
                return True
        return False
    house['flags'] = [f for f in house.get('flags', []) if not resolved(f)]
