"""The learned-house hand and conversation paths share these operations."""
import datetime as dt
import logging
import re
import threading
import time
import uuid
from copy import deepcopy
from services import house_habits, storage, ha_api, house, house_checks as checks, house_places, house_watch as watch, house_finder as finder, control_rules

log = logging.getLogger(__name__)
_jobs = threading.Lock()
_looking = False
_request = None
_retry_first = False
KEYS = ('enabled', 'sensitivity', 'quiet_start', 'quiet_end', 'adults')


class Refusal(Exception):
    def __init__(self, detail, status=422, needs=None):
        self.detail, self.status, self.needs = detail, status, needs


def background(fn, *args):
    def run():
        try: fn(*args)
        except Exception: log.exception('Learned house background work failed')
    threading.Thread(target=run, name='house-learned', daemon=True).start()


def person(who, asks=False):
    member = storage.get_member(who.member_id) if who.member_id else None
    if not member or not storage.member_has_access(member) or member.get('system') or not (
        member.get('role') == 'parent' or asks and member.get('role') == 'adult' and watch._settings()['adults']):
        raise Refusal('You do not have access.', 403)
    return member


def _check(cid):
    c = storage.get_house_check(cid)
    if not c or c.get('retired'): raise Refusal('This check is retired or missing.', 404)
    return c


def _result(value, status=409):
    if value.get('error'):
        raise Refusal(value['error'], 403 if value.get('needs') or value.get('forbidden') else status, value.get('needs'))
    return value


def validate_settings(values):
    if not isinstance(values, dict) or set(values) - set(KEYS):
        raise Refusal('Unknown house watching setting.')
    for key, value in values.items():
        valid = (type(value) is bool if key in ('enabled', 'adults') else
                 value in checks.SENSITIVITY if key == 'sensitivity' and isinstance(value,str) else
                 isinstance(value,str) and re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',value) if key in ('quiet_start','quiet_end') else False)
        if not valid: raise Refusal('Invalid value for ' + key + '.')
    return values


def authorize_settings(who, values):
    validate_settings(values)
    if values.get('enabled') is False and watch._settings()['enabled']:
        for c in storage.get_house_checks():
            if not c.get('retired') and c.get('mode') != 'off': _proof(c, who)


def save_settings(who, values):
    person(who)
    with storage.db_lock:
        authorize_settings(who, values)
        return apply_settings(values)


def apply_settings(values):
    global _retry_first
    validate_settings(values)
    with storage.db_lock:
        settings = dict(storage.get_settings())
        was_on = settings.get('house_watch_enabled',False)
        settings.update({'house_watch_'+k:v for k,v in values.items()})
        storage.update_settings(settings)
    background(watch.reload)
    state = finder.status()
    finished = storage.get_app_state('house.learned.look_finished', False)
    if state.get('last_run_ts') and state.get('rooms_done',0)>0 and not state.get('running') and not state.get('last_error'):
        finished = True
        storage.set_app_state('house.learned.look_finished', True)
    if not was_on and settings.get('house_watch_enabled') and not finished:
        parents = [m for m in storage.get_all_members() if m.get('role')=='parent' and storage.member_has_access(m)]
        if parents:
            try: launch(control_rules.Who('parent',parents[0]['id'],None,False))
            except Refusal:
                if _looking: _retry_first=True
    return {'settings': {k:settings.get('house_watch_'+k,watch.DEFAULTS[k]) for k in KEYS}}


def launch(who, text=None):
    global _looking, _request
    person(who)
    if not watch._settings()['enabled'] or ha_api.mode() == 'unconfigured': raise Refusal('House watching is not enabled or connected.',409)
    if text is not None and (not isinstance(text,str) or not text.strip()): raise Refusal('Say what Argyle should watch for.')
    with _jobs:
        if _looking or finder.status()['running']: raise Refusal('Argyle is already looking.',409)
        _looking = True
        job = dict(id=uuid.uuid4().hex,text=text,state='looking',message='Argyle is looking; the result will be on the page.',check_id=None)
        if text is not None: _request = job
    def run():
        global _looking, _retry_first
        try:
            result = finder.look_again(who) if text is None else finder.watch_for(text,who)
            state=finder.status()
            if text is None and 'changed' in result and not result.get('error') and not state.get('last_error') and state.get('rooms_done',0)>0:
                storage.set_app_state('house.learned.look_finished', True)
            job.update(state='failed' if result.get('error') else 'done', message=result.get('error') or result.get('message') or 'Argyle has finished looking.', check_id=(result.get('check') or {}).get('id'))
        finally:
            with _jobs: _looking=False
            retry=_retry_first; _retry_first=False
            if retry and watch._settings()['enabled'] and not storage.get_app_state('house.learned.look_finished',False):
                try: launch(who)
                except Refusal: pass
    background(run)
    return deepcopy(job)


def start(who):
    person(who)
    with storage.db_lock:
        s=dict(storage.get_settings())
        if not s.get('house_watch_enabled'): raise Refusal('House watching is not enabled.',409)
        s['house_watch_started']=True; storage.update_settings(s)
    background(watch.reload)
    return {'started':True}


def asks(who):
    person(who,True)
    cutoff=time.time()-86400
    return {'asks':[watch.ask_view(a) for a in storage.get_house_asks() if who.member_id in a.get('recipients',[]) and (a['state']=='open' or a['state'] in ('answered','ended','failed') and (a.get('answered_ts') or a['opened_ts']) >= cutoff)]}


def answer(who, aid, value):
    person(who,True)
    a=storage.get_house_ask(aid)
    # Check recipient before disclosing an id to an otherwise allowed adult.
    if a and who.member_id not in a.get('recipients',[]): raise Refusal('You are not a recipient.',403)
    if not a: raise Refusal('This question is missing.',404)
    if value not in ('do','not_now','always','never'): raise Refusal('Unknown answer.')
    blocked=watch._blocked(storage.get_house_check(a['check_id'])) if value=='always' else False
    result=watch.answer(aid,value,who)
    if result.get('error') and result.get('answered_by'):
        result['error'] += ' Answered by ' + result['answered_by'] + '.'
    result = _result(result)
    if value in ('always','never'):
        storage.update_house_check(a['check_id'], {'new':False})
    result['message']=('I have sent it. After this I will ask until the device has been seen in the wanted state.' if blocked else 'I have sent it and will do this each time this situation returns. You will hear if it is not confirmed.') if value=='always' else {'do':'I have sent it. You will hear if it is not confirmed.','not_now':'I will stay quiet until this situation ends.','never':'This check is retired.'}[value]
    return result


def _version(c):
    return {k:deepcopy(c.get(k)) for k in ('conditions','for_minutes','importance','mode','retired','changed_ts')}


def _proof(c, who):
    if (c.get('importance') == 'urgent' or c.get('source') == 'hazard') and not who.proven:
        decision=watch._proof_decision(who)
        raise Refusal(decision.message,403,decision.needs)


def _speaking(c):
    s=watch._settings()
    return c.get('mode')=='always' or (s['enabled'] and s['started'] and c.get('mode')!='off' and checks.may_ask(c['importance'],s['sensitivity'],False) and (c.get('source')=='hazard' or c.get('switched_on') or c.get('replay',{}).get('status')=='ready' or c.get('source')=='habit' and c.get('replay',{}).get('status')=='frequent'))


def _edit_evidence(c, fields, mode):
    if _speaking(c): fields['switched_on']=True
    if mode!='always':
        fields['replay']=dict(status='untested',days=0,asks=[],reason='Waiting for replay.')
        ended=any(a['id']==c.get('episode') and a['state'] in ('silent','open') and not a.get('question_sent') for a in storage.get_house_asks())
        watch._end_asks(c['id'])
        fields['question_only']=True
        if ended: fields['episode']=None


def edit_check(who,cid,values):
    person(who)
    if not isinstance(values,dict) or not values or set(values)-{'mode','importance','for_minutes','between','shown'}: raise Refusal('Unknown check field.')
    old=_check(cid); new=deepcopy(old)
    shown=values.get('shown')
    values={k:v for k,v in values.items() if k!='shown'}
    if 'mode' in values and (not isinstance(values['mode'],str) or values['mode'] not in checks.MODES): raise Refusal('Unknown mode.')
    if 'importance' in values and (not isinstance(values['importance'],str) or values['importance'] not in checks.IMPORTANCE): raise Refusal('Unknown importance.')
    if values.get('mode') in ('off','always') or 'importance' in values and checks.IMPORTANCE.index(values['importance'])>checks.IMPORTANCE.index(old['importance']):
        _proof(old,who)
    if set(values)=={'mode'}:
        result=_result(watch.set_mode(cid,values['mode'],who,shown=shown))
        storage.update_house_check(cid,{'new':False})
        return {'check':storage.get_house_check(cid),'waiting':result.get('waiting',False),'message':_mode_message(values['mode'],result.get('waiting'))}
    evidence=bool(set(values)&{'between','for_minutes'})
    if 'for_minutes' in values: new['for_minutes']=values['for_minutes']
    if 'between' in values:
        new['conditions']=[c for c in new['conditions'] if c['type']!='between']
        if values['between'] is not None:
            if not isinstance(values['between'],dict) or set(values['between'])!={'start','end'}: raise Refusal('A time window needs start and end.')
            new['conditions'].append({'type':'between',**values['between']})
    if 'between' in values and new.get('source') == 'habit' and new.get('habit', {}).get('days'):
        days = (house_habits.saved_weekdays(new['habit']['days'], values['between']['start'])
                if values['between'] else list(new['habit']['days']))
        new['conditions'] = [c for c in new['conditions'] if c['type'] != 'weekday']
        if len(days) < 7: new['conditions'].append(dict(type='weekday', days=days))
    if 'importance' in values: new['importance']=values['importance']
    if evidence:
        rows=house._catalogue()
        catalogue={r['entity_id']:(r.get('_state') or {}).get('attributes',{}) for r in rows}
        action=new.get('action') or {}; temperature=action.get('data',{}).get('temperature')
        try: clean=checks.validate(new,catalogue,[p['id'] for p in storage.get_house_places()],{action.get('entity_id'):(temperature,temperature)} if temperature is not None else {})
        except ValueError as e: raise Refusal(str(e))
        new.update(conditions=clean['conditions'],for_minutes=clean['for_minutes'])
    # Hours so short that nobody is told silence an alarm as surely as Off does.
    alarm={**new,'importance':'urgent' if 'urgent' in (old['importance'],new['importance']) else new['importance']}
    if evidence and not finder._narrower(new,old) and (new['conditions'],new['for_minutes'])!=(old['conditions'],old.get('for_minutes',0)): _proof(alarm,who)
    mode=values.get('mode',old.get('mode','ask'))
    if mode in ('off','always'): _proof(alarm,who)
    widened=mode=='always' and old.get('mode')=='always' and 'mode' not in values and not finder._narrower(old,new)
    if widened: mode='ask'
    if mode=='always':
        if not checks.can_always(new,watch._catalogue()): raise Refusal('Automatic control is not permitted.',403)
        decision=watch._permission(new,who)
        if not decision.allowed: raise Refusal(decision.message,403,decision.needs)
    with storage.db_lock:
        person(who)
        if _version(_check(cid))!=_version(old): raise Refusal('This check just changed. Look again.',409)
        fields=dict(new=False,changed_by=who.member_id,changed_ts=time.time(),edited_by_person=True)
        if evidence:
            fields.update(conditions=new['conditions'],for_minutes=new['for_minutes'],evidence_changed_ts=time.time())
            _edit_evidence(old,fields,mode)
        if 'importance' in values: fields.update(importance=values['importance'],importance_by_person=True)
        storage.update_house_check(cid,fields)
        if mode!=old.get('mode') or 'mode' in values:
            result=_result(watch.set_mode(cid,mode,who,_approved=True))
        else: result={}
    if evidence: finder.retest([cid])
    background(watch.reload)
    return {'check':storage.get_house_check(cid),'waiting':result.get('waiting',mode=='always' and watch._blocked(new)),'message':'This check is back to Ask because it would act more often.' if widened else _mode_message(mode,result.get('waiting')) if 'mode' in values else 'Check updated.'}


def _mode_message(mode, waiting=False):
    return ('I will ask until the device has been seen in the wanted state.' if waiting else 'I will do this each time this situation returns.') if mode=='always' else 'This check is off.' if mode=='off' else 'I will ask about this check.'


def forget(who,cid):
    person(who); _proof(_check(cid),who)
    value = _result(watch.retire(cid,who))
    storage.update_house_check(cid, {'new':False})
    return {'check':{**value,'new':False}, 'message':'This check is retired.'}


def _still(entity_id, lights):
    return [c['title'] for c in storage.get_house_checks() if not c.get('retired') and c.get('mode') != 'off'
            and entity_id in finder.about_lights(c, lights, include_urgent=True)]


def set_automatic(who, entity_id, value, check_id=None):
    person(who)
    if type(value) is not bool or not isinstance(entity_id, str) or check_id is not None and not isinstance(check_id,str):
        raise Refusal('Choose a light or switch and true or false.')
    rows = house._catalogue()
    lights = {r['entity_id'] for r in rows if r['domain'] in {'light','switch'}}
    if entity_id not in lights: raise Refusal('This light or switch is missing.')
    with storage.db_lock:
        person(who)
        named = storage.get_house_check(check_id) if check_id else None
        if named and named.get('source') == 'habit':
            raise Refusal('This is a habit. Turn it off or forget it instead.')
        if value and named and watch.action_in_flight(named):
            raise Refusal('Argyle is using this device. Try again in a moment.',409)
        if check_id and (not named or entity_id not in finder.about_lights(named, lights, include_urgent=True)):
            raise Refusal('This check is not about that light or switch.')
        if value and named: _proof(named, who)
        corrections = deepcopy(storage.get_app_state(finder._AUTOMATIC_BY_PERSON, {}))
        corrections[entity_id] = 'automatic' if value else 'regular'
        storage.set_app_state(finder._AUTOMATIC_BY_PERSON, corrections)
        if value:
            finder.remove_automatic(storage.get_house_checks(), {entity_id})
            if named and storage.get_house_check(named['id']):
                watch._end_asks(named['id'])
                storage.remove_house_check(named['id'])
    background(watch.reload)
    still = _still(entity_id, lights)
    return {'message':('I will not suggest this again. Still on your list: '+', '.join(still)+'.' if still else 'I will not ask about this being left on.') if value else
            'I will treat this like any other light. New checks can come with the next look.'}


def edit_place(who,pid,values):
    person(who)
    if not isinstance(values,dict) or not values or set(values)-{'name','outdoor','sources','signs'}: raise Refusal('Unknown place field.')
    previous=storage.get_house_places()
    if not any(p['id']==pid for p in previous): raise Refusal('This place is missing.',404)
    rows=house._catalogue()
    keys=('id','name','outdoor','sources','signs','by_person')
    places=[{k:deepcopy(p[k]) for k in keys} for p in previous]
    target=next(p for p in places if p['id']==pid); target.update(values,by_person=True)
    if not isinstance(target['sources'],list): raise Refusal('Sources must be a list.')
    if any(not isinstance(s,dict) or not isinstance(s.get('entity_id'),str) for s in target['sources']): raise Refusal('A source needs an entity and a kind.')
    taken={s['entity_id'] for s in target['sources']}
    for p in places:
        if p['id']!=pid:
            before=p['sources']; p['sources']=[s for s in before if s['entity_id'] not in taken]
            if before!=p['sources']: p['by_person']=True
    try: places=house_places.clean(places,rows,previous)
    except ValueError as e: raise Refusal(str(e))
    before={p['id']:p for p in previous}
    def fields(p, keys): return {k:p.get(k) for k in keys}
    def ids(p): return {s['entity_id'] for s in p['sources']}
    # A detector Home Assistant now calls by another kind is still the same evidence.
    def evidence(p): return (p['outdoor'],ids(p),set(p['signs']))
    own=('name','outdoor','sources','signs')
    changed={p['id'] for p in places if fields(p,own)!=fields(before[p['id']],own)}
    changed_evidence={p['id'] for p in places if evidence(p)!=evidence(before[p['id']])}
    unsafe={p['id'] for p in places if p['outdoor']!=before[p['id']]['outdoor'] or not {s['entity_id'] for s in before[p['id']]['sources']} <= {s['entity_id'] for s in p['sources']} or not set(before[p['id']]['signs']) <= set(p['signs'])}
    proven={eid for p in previous for eid in p.get('proven',[])}
    def usable(p): return bool({s['entity_id'] for s in p['sources']} & proven)
    blind_places={p['id'] for p in places if not usable(p)} & changed_evidence
    # A dead detector or a playing radio added to a place keeps it from ever reading
    # empty, so adding can quiet an urgent check as surely as taking proof away.
    lost={p['id'] for p in places if (usable(before[p['id']]) and not usable(p)) or ids(p)-ids(before[p['id']]) or set(p['signs'])-set(before[p['id']]['signs'])}
    # "Every phone is out" also looks for movement in every indoor place, so a detector
    # that starts counting as indoor can hold such a check back.
    def indoor(rows): return {eid for p in rows if not p.get('outdoor') for eid in ids(p)}
    more_motion=bool(indoor(places)-indoor(previous))
    indoor_places={p['id'] for rows in (previous,places) for p in rows if not p.get('outdoor')}
    def places_used(c):
        kinds={x['type'] for x in c['conditions']}
        return {x['place_id'] for x in c['conditions'] if x['type']=='place_empty'} | (indoor_places if 'nobody_home' in kinds else set())
    affected=[]; reverted=[]; automatic=[]; blind=[]; blind_names=set()
    snapshot=storage.get_house_checks()
    for c in snapshot:
        if c.get('retired'): continue
        uses={x['place_id'] for x in c['conditions'] if x['type']=='place_empty'}
        if uses & lost or more_motion and any(x['type']=='nobody_home' for x in c['conditions']): _proof(c,who)
        if uses & blind_places:
            blind.append(c['title']); blind_names.update(p['name'] for p in places if p['id'] in uses & blind_places)
    with storage.db_lock:
        if storage.get_house_places()!=previous or any(_version(storage.get_house_check(c['id']) or {})!=_version(c) for c in snapshot): raise Refusal('This check just changed. Look again.',409)
        for c in snapshot:
            uses=places_used(c)
            if c.get('retired') or not uses & changed_evidence: continue
            affected.append(c['id']); updates={}; mode=c.get('mode')
            if mode=='always' and uses & unsafe:
                mode='ask'; updates.update(mode=mode,always_by=None,always_reason='Place evidence changed; please choose again.'); reverted.append(c['title'])
            elif mode=='always': automatic.append(c['title'])
            _edit_evidence(c,updates,mode)
            updates['evidence_changed_ts']=time.time()
            storage.update_house_check(c['id'],updates)
        for p in places:
            if p['id'] in changed:
                old=before[p['id']]
                storage.save_house_place({**old,**p,'proven':sorted(proven & {s['entity_id'] for s in p['sources']})})
    if affected: finder.retest(affected); background(watch.reload)
    return {'place':storage.get_house_place(pid),'reverted':reverted,'automatic':automatic,'blind':blind,'message':'Place updated.'+(' Back to Ask: '+', '.join(reverted)+'.' if reverted else '')+ ''.join(' '+t+' acts by itself and uses this place.' for t in automatic)+(' Argyle cannot tell whether '+', '.join(sorted(blind_names))+' is empty now, so these stay quiet: '+', '.join(blind)+'.' if blind else '')}


def test_question(who,cid,send):
    member=person(who); c=_check(cid)
    action=c.get('action'); rows=house._catalogue()
    name=next((r['name'] for r in rows if action and r['entity_id']==action['entity_id']),'the device')
    view=watch.ask_view(dict(id='test-'+uuid.uuid4().hex,check_id=cid,state='open',text=c['question'],device_name=name))
    send(member,{**view,'test':True})
    return {'message':'Test question sent.'}


def weekday_words(days):
    if days==list(checks.WEEKDAYS[:5]): return 'Monday to Friday'
    if days==list(checks.WEEKDAYS[5:]): return 'Saturday and Sunday'
    names=dict(zip(checks.WEEKDAYS,('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday')))
    return ', '.join(names[d] for d in days)


def _state_words(name, condition, attrs):
    kind=condition['type']
    if kind in ('above','below'):
        unit=attrs.get('unit_of_measurement')
        return name+' is '+kind+' '+str(condition['value'])+(' '+unit if unit else '')
    domain=condition['entity_id'].split('.')[0]; dc=attrs.get('device_class')
    verb='is'; mapping={}
    if domain=='cover' or dc in ('door','window','garage_door','gate','opening'): mapping={'on':'open','off':'closed'}
    elif domain=='lock': mapping={'on':'unlocked','off':'locked'}
    elif dc=='moisture': mapping={'on':'wet','off':'dry'}
    elif dc in ('smoke','gas','carbon_monoxide'):
        verb='detects'; label=dc.replace('_',' '); mapping={'on':label,'off':'no '+label}
    elif dc in ('motion','occupancy','presence'):
        verb='sees'; mapping={'on':'someone','off':'nobody'}
    values=[mapping.get(v,v.lower().replace('_',' ')) for v in condition['states']]
    return name+' '+verb+' '+' or '.join(values)


def overview(who):
    person(who)
    settings=watch._settings(); connected=ha_api.mode()!='unconfigured'
    out=dict(connected=connected,settings={k:settings[k] for k in KEYS},started=settings['started'],watcher=watch.health(),finder=finder.status(),request=deepcopy(_request),history_days=None,checks=[],places=[],loose_detectors=[],automatic=[])
    if not connected: return out
    # An untouched, disabled feature has no device evidence to display, so it asks
    # Home Assistant nothing and reports the connection as last seen.
    if not settings['enabled'] and not storage.get_house_checks() and not storage.get_house_places() and not storage.get_app_state(finder._AUTOMATIC,{}) and not storage.get_app_state(finder._AUTOMATIC_BY_PERSON,{}):
        if ha_api.states_unreachable(): house._catalogue()
        out['connected']=not ha_api.states_unreachable(); return out
    rows=house._catalogue()
    if ha_api.states_unreachable(): out['connected']=False; return out
    names={r['entity_id']:(r.get('name') if r.get('name') and r['entity_id'] not in r['name'] else r['entity_id'].partition('.')[2].replace('_',' ').capitalize() or 'Device') for r in rows}
    lights={r['entity_id'] for r in rows if r['domain'] in {'light','switch'}}
    evidence=storage.get_app_state(finder._AUTOMATIC,{})
    corrections=storage.get_app_state(finder._AUTOMATIC_BY_PERSON,{})
    automatic=finder.automatic_set(rows)
    for eid in (set(evidence)|set(corrections)) & lights:
        correction=corrections.get(eid); value=evidence.get(eid,{})
        why=('You said it comes on by itself.' if correction=='automatic' else
             'You said to ask about this one.' if correction=='regular' else
             'Came on and went off '+str(value.get('times',0))+' times while every phone I can see was out.' if value.get('reason')=='away' else
             'Comes on and goes off at set times.' if value.get('reason')=='timer' else
             ('Built into a camera and goes off by itself.' if value.get('camera',True) else 'Has its own motion detector and goes off by itself.') if value.get('times',0) else
             'Built into a camera.')
        out['automatic'].append(dict(entity_id=eid,name=names[eid],automatic=eid in automatic,by_person=correction in ('automatic','regular'),why=why,still=_still(eid,lights)))
    out['automatic'].sort(key=lambda r:(r['name'].casefold(),r['entity_id']))
    states={r['entity_id']:r.get('state') for r in rows}
    attributes={r['entity_id']:(r.get('_state') or {}).get('attributes',{}) for r in rows}
    places=storage.get_house_places(); place_names={p['id']:p['name'] for p in places}
    members={m['id']:m.get('name') for m in storage.get_all_members()}
    history={}
    for a in storage.get_house_asks(): history.setdefault(a['check_id'],[]).append(a)
    seen={r['entity_id']:(r.get('state'),watch._local((r.get('_state') or {}).get('last_changed'))) for r in rows}
    for p in places:
        out['places'].append({**{k:p.get(k) for k in ('id','name','outdoor','by_person')},'status':house_places.status(p,seen,dt.datetime.now(),set(p.get('proven',[]))), 'sources':[{**s,'name':names.get(s['entity_id'],'Detector'),'proven':s['entity_id'] in p.get('proven',[]),'state':states.get(s['entity_id'])} for s in p['sources']], 'signs':[{'entity_id':e,'name':names.get(e,'Device')} for e in p['signs']]})
    used={s['entity_id'] for p in places for s in p['sources']}
    out['loose_detectors']=[{k:d[k] for k in ('entity_id','name','kind')} for d in house_places.candidates(rows) if d['entity_id'] not in used]
    for c in storage.get_house_checks():
        if c.get('retired'): continue
        replay=c.get('replay') or {}; days=checks.display_days(replay.get('days'))
        if days and replay.get('status') in ('ready','frequent'): out['history_days']=max(out['history_days'] or 0,days)
        silent=None
        if not settings['enabled']: silent='House watching is off'
        elif not settings['started']: silent='Watching has not been started'
        elif c.get('mode')=='off': silent='This check is off'
        elif c.get('mode')!='always':
            if not checks.may_ask(c['importance'],settings['sensitivity'],False): silent='Above your sensitivity setting'
            elif replay.get('status')!='ready' and c.get('source')!='hazard' and not (c.get('source')=='habit' and replay.get('status')=='frequent') and not c.get('switched_on'):
                asked,total=checks.display_days(replay.get('days'),replay.get('asks_days',len({dt.datetime.fromisoformat(a['at']).astimezone().date() for a in replay.get('asks',[])})))
                silent=('Would have asked on '+str(asked)+' of '+str(total)+' days') if replay.get('status')=='frequent' else 'Waiting for replay'
        if silent is None and c.get('source')=='habit' and not house_habits.touched(c, history.get(c['id'], [])): silent=watch._reason(c,dt.datetime.now())
        blind=[p['name'] for p in places if any(x.get('place_id')==p['id'] for x in c['conditions']) and not set(p.get('proven',[])) & {s['entity_id'] for s in p['sources']}]
        if blind and silent is None: silent='Argyle cannot tell yet whether '+', '.join(blind)+' is empty'
        mute=[names.get(s['entity_id'],'A detector')+' in '+p['name'] for p in places if any(x.get('place_id')==p['id'] for x in c['conditions']) for s in p['sources'] if str(states.get(s['entity_id']) or '').casefold() in checks.NO_READING]
        if mute and silent is None: silent='No reading from '+', '.join(mute)
        watches=[]
        for x in c['conditions']:
            kind=x['type']; name=names.get(x.get('entity_id'),'Device')
            if kind in checks._DRIVE_TYPES:
                watches.append(checks.drive_words(x))
                continue
            if kind=='weekday' and c.get('source')=='habit':
                window = next((v for v in c['conditions'] if v['type']=='between'), None)
                night = bool(window and house_habits.at_night(window['start']))
                watches.append(weekday_words((c.get('habit',{}).get('days') if night else x['days']) or x['days'])+(' nights' if night else ''))
                continue
            watches.append(_state_words(name,x,attributes.get(x.get('entity_id'),{})) if kind in ('state','above','below') else 'Nobody is detected in '+place_names.get(x['place_id'],'this place') if kind=='place_empty' else 'Between '+x['start']+' and '+x['end'] if kind=='between' else weekday_words(x['days']) if kind=='weekday' else {'nobody_home':'Every phone I can see is out','somebody_home':'Someone is home','dark':'After dark'}.get(kind,'A condition this page does not know'))
        action=c.get('action')
        entry={k:c.get(k) for k in ('id','title','question','why','importance','importance_by_person','mode','source','new','for_minutes','always_reason','habit','changed_ts')}
        entry['light']=None if c.get('source')=='habit' else next(iter(finder.about_lights(c,lights)),None)
        entry['habit_offer']=c.get('source')=='habit' and c.get('mode') in ('ask','off') and not c.get('changed_by') and not c.get('edited_by_person') and not c.get('always_by') and not any(a.get('answer') for a in history.get(c['id'],[]))
        entry.update(between=next(({k:x[k] for k in ('start','end')} for x in c['conditions'] if x['type']=='between'),None),watches=watches,action=checks.button(c,names.get(action['entity_id'],'Device')) if action and checks.action_allowed(c,attributes) else None,can_always=checks.can_always(c,attributes), replay=dict(status=replay.get('status','untested'),days=days,asks_count=replay.get('asks_count',len(replay.get('asks',[]))),true_days=replay.get('true_days',0),tested_days=replay.get('tested_days',days),recent=[] if replay.get('drives_assumed') else replay.get('asks',[])[-5:],reason=replay.get('reason'),drives_assumed=bool(replay.get('drives_assumed'))),speaks=silent is None,silent_reason=silent,waiting=c.get('mode')=='always' and watch._blocked(c),always_by=members.get(c.get('always_by')),narrowed='Argyle narrowed this check.' if c.get('narrowed_from') else None,last=[{**{k:a.get(k) for k in ('opened_ts','state','answer','result','auto')},'answered_by':members.get(a.get('answered_by'))} for a in sorted(history.get(c['id'],[]),key=lambda a:a['opened_ts'],reverse=True)[:5]])
        out['checks'].append(entry)
    return out


def tool(who,args):
    person(who, args.get('action')=='answer')
    action=args.get('action','list')
    if action=='list':
        data=overview(who)
        open_asks=[]
        for a in asks(who)['asks']:
            if a['state']=='open':
                c=storage.get_house_check(a['check_id']) or {}
                open_asks.append(dict(id=a['id'],title=c.get('title','House question'),text=a.get('text')))
        return {'message':'Your checks are on the Learned page.', 'checks':[{k:c[k] for k in ('id','title','mode','importance','speaks','silent_reason','source','habit','habit_offer','watches')} for c in data['checks']], 'asks':open_asks, 'automatic':data.get('automatic',[])}
    if action=='watch_for': return launch(who,args.get('text',''))
    ask=action=='answer'; query=args.get('ask' if ask else 'check','')
    rows=[a for a in storage.get_house_asks() if who.member_id in a.get('recipients',[]) and a['state']=='open'] if ask else [c for c in storage.get_house_checks() if not c.get('retired')]
    def title(row): return (storage.get_house_check(row['check_id']) or {}).get('title','') if ask else row['title']
    def words(text): return {v for w in re.findall(r'\w+',text.casefold()) if w not in {'the','about','a','an','this','that'} and (v:=w.rstrip('s'))}
    if action=='comes_on_by_itself' and args.get('device'):
        device_query=args['device']
        devices=[r for r in house._catalogue() if r['domain'] in {'light','switch'}]
        matches=[r for r in devices if r['entity_id']==device_query] or [r for r in devices if words(device_query) and words(device_query)<=words(r['name'])]
        if not matches: raise Refusal('No matching light or switch.',404)
        if len(matches)>1: return {'matches':[dict(id=r['entity_id'],title=r['name']) for r in matches],'message':'Which one?'}
        device_id=matches[0]['entity_id']
        if args.get('check'):
            named=[r for r in rows if r['id']==args['check']] or [r for r in rows if words(args['check']) and words(args['check'])<=words(title(r))]
            if not named: raise Refusal('No matching question or check.',404)
            if len(named)>1: return {'matches':[dict(id=r['id'],title=title(r)) for r in named],'message':'Which one?'}
            return set_automatic(who,device_id,args.get('automatic',True),named[0]['id'])
        return set_automatic(who,device_id,args.get('automatic',True))
    matches=rows if ask and not query and len(rows)==1 else [r for r in rows if r['id']==query] or [r for r in rows if words(query) and words(query)<=words(title(r))]
    if not matches: raise Refusal('No matching question or check.',404)
    if len(matches)>1: return {'matches':[dict(id=r['id'],title=title(r)) for r in matches],'message':'Which one?'}
    cid=matches[0]['id']
    if action=='comes_on_by_itself':
        if matches[0].get('source')=='habit': raise Refusal('This is a habit. Turn it off or forget it instead.')
        lights={r['entity_id'] for r in house._catalogue() if r['domain'] in {'light','switch'}}
        entities=finder.about_lights(matches[0],lights,include_urgent=True)
        if not entities: raise Refusal('This check is not about a light or switch being on.')
        if len(entities)>1: return {'matches':[dict(id=e,title=e) for e in entities],'message':'Which device? Repeat the check with the device.'}
        return set_automatic(who,entities[0],args.get('automatic',True),cid)
    if action=='answer': return answer(who,cid,args.get('answer'))
    if action=='set_mode': return edit_check(who,cid,{'mode':args.get('mode')})
    if action=='forget': return forget(who,cid)
    raise Refusal('Unknown house watching action.')
