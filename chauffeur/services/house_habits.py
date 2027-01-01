"""Pure manual-habit discovery. IO and persistence belong to the finder.

An entry without a known preceding state is never evidence. Logbook coverage
starts at the first returned entry, not at the requested recorder boundary.
"""
import datetime as dt
import math
import statistics
from collections import defaultdict
from services import house_checks as checks

MAX_DAYS = 30
MIN_COVERED_DAYS = 8
MIN_DONE_DAYS = 6
MIN_FRACTION = .60
CLUSTER_FRACTION = .80
MAX_SPAN_MINUTES = 60
MACHINE_SPAN_MINUTES = 3
MACHINE_STEP_MINUTES = 2
EVENING_STARTS = 17  # Words only: from here to NIGHT_ENDS a habit is said as "nights".
RECENT_WEEKEND_DAYS = 4
RECENT_DAYS = 7
MIN_RECENT = 2
OWN_SECONDS = 120
GROUP_SECONDS = 2
ROUND_MINUTES = 5
WINDOW_MINUTES = 120
MISSING_RUNS = 3
# Action target and the situation that it ends. Never act on an already done
# device; these are ordinary state conditions, shared with live and replay.
STATES = {
    'light.turn_on': ('on', ['off']), 'light.turn_off': ('off', ['on']),
    'switch.turn_off': ('off', ['on']), 'fan.turn_off': ('off', ['on']),
    'media_player.media_pause': ('paused', ['playing']),
    'media_player.turn_off': ('off', ['on','playing','paused']),
    'cover.close_cover': ('closed', ['open']), 'lock.lock': ('locked', ['unlocked']),
    'valve.close_valve': ('closed', ['open']),
}

def local(value):
    if isinstance(value, str): value=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
    return dt.datetime.fromtimestamp(value.timestamp())

def eligible(rows):
    catalogue={r['entity_id']:(r.get('_state') or {}).get('attributes',{}) for r in rows}
    return [(r,service) for r in rows for service in STATES
            if service.split('.')[0]==r['entity_id'].split('.')[0]
            and checks.can_always({'action':dict(entity_id=r['entity_id'],service=service,data={})},catalogue)]

def night_day(at):
    return (at-dt.timedelta(hours=checks.NIGHT_ENDS)).date()

def at_night(around):
    hour=int(around[:2])
    return hour>=EVENING_STARTS or hour<checks.NIGHT_ENDS

def clock(minutes):
    minutes=int(minutes)%1440
    return f'{minutes//60:02d}:{minutes%60:02d}'

def _cluster(values):
    values=sorted(values); needed=math.ceil(len(values)*CLUSTER_FRACTION)
    circle=values+[v+1440 for v in values]
    start=min(range(len(values)),key=lambda i:circle[i+needed-1]-circle[i])
    selected=circle[start:start+needed]
    return selected[0],selected[-1],selected[len(selected)//2]

def touched(c, asks=()):
    return bool(c.get('changed_by') or c.get('edited_by_person') or c.get('always_by') or c.get('mode')=='always'
                or any(a.get('check_id')==c['id'] and a.get('answer') for a in asks))

def saved_weekdays(days, start):
    """Habit days name nights; conditions name the window's opening date."""
    shift = int(start < '04:00')
    return [checks.WEEKDAYS[(checks.WEEKDAYS.index(day) + shift) % 7] for day in days]

def find(devices, logbook, now, own_actions=()):
    if not isinstance(logbook,list) or not logbook: return []
    entries=[]
    for row in logbook:
        try:
            if not isinstance(row,dict) or not isinstance(row.get('entity_id'),str): continue
            at=local(row['when']); eid=row['entity_id']; state=row['state'].casefold() if isinstance(row.get('state'),str) else None
            if now-dt.timedelta(days=MAX_DAYS)<=at<now: entries.append((at.timestamp(),at,eid,state,row))
        except (KeyError,TypeError,ValueError,OverflowError,OSError): continue
    entries.sort(key=lambda x:x[0])
    by_device=defaultdict(list)
    for e in entries: by_device[e[2]].append(e)
    own=defaultdict(list)
    for eid,stamp in own_actions: own[eid].append(stamp)
    # Sliding per-state window: O(n), including devices outside the candidates.
    grouped=set(); windows=defaultdict(list); positions=defaultdict(int)
    for e in entries:
        stamp,_,eid,state,row=e
        context=row.get('context') or {}
        if not isinstance(context,dict): continue
        if row.get('context_user_id') or context.get('user_id'): continue
        window=windows[state]; window.append(e); pos=positions[state]
        while window[pos][0]<stamp-GROUP_SECONDS: pos+=1
        positions[state]=pos
        if any(peer[2]!=eid for peer in window[pos:-1]):
            grouped.update((peer[0],peer[2]) for peer in window[pos:])
    out=[]
    catalogue={r['entity_id']:(r.get('_state') or {}).get('attributes',{}) for r in devices}
    for device,service in eligible(devices):
        eid=device['entity_id']; events=by_device[eid]
        if not events: continue
        coverage=max(now-dt.timedelta(days=MAX_DAYS),events[0][1])
        first=night_day(coverage)+dt.timedelta(days=coverage.hour<checks.NIGHT_ENDS)
        dates=[first+dt.timedelta(days=i) for i in range((night_day(now)-first).days)]
        if len(dates)<MIN_COVERED_DAYS: continue
        target,before=STATES[service]; done={}; people={}; previous=None
        carried_person=None; carried_machine=False
        for stamp,at,_,state,row in events:
            prior=previous; previous=state
            context=row.get('context') or {}
            if not isinstance(context,dict): continue
            cause=str(row.get('context_domain') or context.get('domain') or '').lower()
            entity=str(row.get('context_entity_id') or '')
            machine=cause in ('automation','script','scene') or entity.startswith(('automation.','script.','scene.')) or bool(row.get('context_parent_id') or context.get('parent_id'))
            person=row.get('context_user_id') or context.get('user_id')
            if state in checks.MOVING:
                if prior not in checks.MOVING: carried_person=None; carried_machine=False
                carried_machine=carried_machine or machine
                if person or cause or entity: carried_person=person
                continue
            if prior in checks.MOVING:
                machine=machine or carried_machine
                if not (person or cause or entity): person=carried_person
            carried_person=None; carried_machine=False
            if state!=target or prior is None or prior in checks.NO_READING or state==prior: continue
            day=night_day(at)
            if day not in dates: continue
            if machine: continue
            if ((stamp,eid) in grouped and not person) or any(0<=stamp-s<=OWN_SECONDS for s in own[eid]): continue
            done[day]=at.hour*60+at.minute+at.second/60
            people[day]=bool(person)
        # A smooth unnamed timer must not reappear under a narrower day group
        # just because skipping weekdays makes its day-to-day steps larger.
        all_days=sorted(done)
        all_steps=[abs((done[b]-done[a]+720)%1440-720) for a,b in zip(all_days,all_days[1:])]
        if all_steps and not any(people.values()) and statistics.median(all_steps)<MACHINE_STEP_MINUTES: continue
        for weekdays in (range(7),range(5),(5,6)):
            counted=[d for d in dates if d.weekday() in weekdays]
            days=[d for d in counted if d in done]
            if len(days)<MIN_DONE_DAYS or len(days)<len(counted)*MIN_FRACTION: continue
            if len(weekdays)==7 and any(sum(d in done for d in dates if d.weekday() in group)<sum(d.weekday() in group for d in dates)*MIN_FRACTION for group in (range(5),(5,6))): continue
            recent=counted[-(RECENT_WEEKEND_DAYS if len(weekdays)==2 else RECENT_DAYS):]
            if len(set(days)&set(recent))<MIN_RECENT: continue
            lo,hi,around=_cluster([done[d] for d in days])
            if hi-lo>MAX_SPAN_MINUTES: continue
            if hi-lo<MACHINE_SPAN_MINUTES and not any(people[d] for d in days): continue
            # The cluster, not rounding, decides which night these hours mean.
            if lo < checks.NIGHT_ENDS*60 <= hi: continue
            due=math.ceil(hi/ROUND_MINUTES)*ROUND_MINUTES
            # Keep a rounded opening on the same night as all its evidence.
            if hi < checks.NIGHT_ENDS*60 <= due:
                due = checks.NIGHT_ENDS*60 - 1
            action=dict(entity_id=eid,service=service,data={})
            title=checks.ACTIONS[service][1].format(name=device.get('name') or 'the device')
            conditions=[dict(type='state',entity_id=eid,states=before),dict(type='between',start=clock(due),end=clock(due+WINDOW_MINUTES))]
            if len(weekdays)<7: conditions.append(dict(type='weekday',days=saved_weekdays([checks.WEEKDAYS[i] for i in weekdays], clock(due))))
            habit=dict(days=[checks.WEEKDAYS[i] for i in weekdays],days_done=len(days),days_counted=len(counted),around=clock(round(around)),night=at_night(clock(round(around))),span_minutes=round(hi-lo,1))
            c=checks.validate(dict(title=title+' at '+clock(due),question='You usually '+('turn this off' if target=='off' else 'turn this on' if target=='on' else 'pause this' if target=='paused' else 'lock this' if target=='locked' else 'close this')+' around '+habit['around']+'. '+('Turn it off' if target=='off' else 'Turn it on' if target=='on' else 'Pause it' if target=='paused' else 'Lock it' if target=='locked' else 'Close it')+' now?',why=f'Done by hand on {len(days)} of {len(counted)} days.',importance='minor',conditions=conditions,for_minutes=0,action=action),catalogue)
            out.append({**c,'source':'habit','habit':habit})
            break
    return out
