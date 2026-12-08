"""Build phone handoffs from stored people and schedule locations, never model URLs."""
import re
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

from services import access, storage

NAV_APPS = ('google', 'apple', 'waze')


def nav_app(member: dict | None) -> str:
    member = member or {}
    if member.get('nav_app') in NAV_APPS:
        return member['nav_app']
    driver = next((d for d in storage.get_all_drivers() if d.get('id') == member.get('driver_id')), None)
    provider = (driver or {}).get('preferred_maps_provider')
    return provider if provider in NAV_APPS else 'google'


def _error(message):
    return {'status': 'error', 'message': message}


def _number(value):
    """Only a phone number, with optional formatting, can become a dial target."""
    if not isinstance(value, str) or not re.fullmatch(r'\+?[\d\s().-]+', value):
        return ''
    digits = re.sub(r'\D', '', value)
    return digits if 3 <= len(digits) <= 15 and digits.isascii() else ''


def _person_number(target):
    digits = _number(target)
    if digits:
        return target, digits
    people = storage.get_all_members() + storage.get_all_drivers() + storage.get_assist_contacts()
    matches = [p for p in people if target.casefold() in
               (str(p.get('id') or '').casefold(), str(p.get('name') or '').casefold())]
    # A member often shares their driver's name; these are the same person.
    identities = {p.get('driver_id') or p.get('id') for p in matches}
    if len(identities) > 1:
        return target, ''
    for person in matches:
        digits = _number(person.get('phone_number') or person.get('phone'))
        if not digits and person.get('driver_id'):
            driver = next((d for d in storage.get_all_drivers() if d.get('id') == person['driver_id']), {})
            digits = _number(driver.get('phone_number'))
        if digits:
            return person.get('name') or target, digits
    return target, ''


def _event_order(event, now):
    """Upcoming occurrences first, then the most recent past occurrence."""
    try:
        start = datetime.fromisoformat(event.get('start') or '')
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        timestamp = start.timestamp()
    except (TypeError, ValueError, OverflowError):
        return (2, 0)
    return (0, timestamp) if timestamp >= now else (1, -timestamp)


def build(kind: str, target: str, member: dict | None, body: str = '') -> dict:
    if not isinstance(target, str) or not target.strip():
        return _error('Please name a destination, person, number or link.')
    target = target.strip()
    if any(ord(c) < 32 or ord(c) == 127 for c in target):
        return _error('That target contains invalid characters.')
    if kind == 'route':
        from services import scope
        blob = storage.get_cached_schedule() or {}
        viewer = member or access.HOUSE
        schedule = scope.redact_schedule_blob(access.cached_schedule(viewer, blob=blob), viewer)
        events = schedule.get('events', [])
        event = next((e for e in events if str(e.get('id')) == target), None)
        if event is not None:
            place = (event.get('location') or '').strip()
            if not place:
                return _error('That event has no location for directions.')
        elif any(str(e.get('id')) == target for e in blob.get('events', [])):
            return _error('That event is not available for directions.')
        else:
            title_target = target.casefold()
            matches = [e for e in events if (title := (e.get('title') or '').strip().casefold())
                       and (title in title_target or title_target in title)]
            located = [e for e in matches if (e.get('location') or '').strip()]
            locations = {(e.get('location') or '').strip() for e in located}
            if len(locations) == 1:
                event = min(located, key=lambda e: _event_order(e, datetime.now(timezone.utc).timestamp()))
                place = event['location'].strip()
            else:
                words = set(re.findall(r'\b\w+\b', re.sub(r"['\u2019]s\b", '', title_target)))
                first_names = {m['name'].split()[0].casefold() for m in storage.get_all_members()
                               if (m.get('name') or '').strip()}
                if len(locations) > 1 or words & first_names:
                    return _error('Look the event up with get_calendar_events and pass its id as the target.')
                place = target
        destination = quote(place, safe='')
        provider = nav_app(member)
        url = {'google': f'https://www.google.com/maps/dir/?api=1&destination={destination}',
               'apple': f'https://maps.apple.com/?daddr={destination}',
               'waze': f'https://waze.com/ul?q={destination}&navigate=yes'}[provider]
        return {'kind': kind, 'label': f'Directions to {place}', 'url': url}
    if kind in ('call', 'text'):
        name, digits = _person_number(target)
        if not digits:
            return _error(f"I don't have an unambiguous phone number for {target}.")
        if kind == 'text' and not isinstance(body, str):
            return _error('The text message body must be text.')
        url = f'tel:{digits}' if kind == 'call' else f'sms:{digits}?&body={quote(body, safe="")}'
        return {'kind': kind, 'label': f'{"Call" if kind == "call" else "Text"} {name}', 'url': url}
    if kind == 'link':
        try:
            parts = urlsplit(target)
            valid = parts.scheme in ('http', 'https') and parts.hostname and not parts.username and not parts.password
            _ = parts.port
        except ValueError:
            valid = False
        if not valid or any(c.isspace() for c in target) or '\\' in target:
            return _error('Please use a valid http or https link.')
        return {'kind': kind, 'label': parts.hostname, 'url': target}
    return _error('Choose route, call, text or link.')
