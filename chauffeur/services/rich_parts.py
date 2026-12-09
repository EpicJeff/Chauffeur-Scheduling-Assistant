"""Record-backed card parts. All reads pass through the viewer's boundary."""
import re
from datetime import datetime, timedelta
from urllib.parse import urlencode, urlsplit

from services import access, built_cards, scope, storage


def text(value):
    if not isinstance(value, str):
        return ''
    return re.sub(r'[\x00-\x1f\x7f]', '', re.sub(r'<[^>]*>', '', value)).strip()


def url(value):
    value = text(value)
    parsed = urlsplit(value)
    if parsed.scheme in ('http', 'https') and parsed.netloc and not parsed.username and not parsed.password:
        return value
    if value and not parsed.scheme and not value.startswith(('/', '\\')) and '\\' not in value:
        return value
    # Avatars are generated server-side as data images.
    if value.startswith('data:image/'):
        return value
    return None


def visible_event(event_id, viewer):
    if not viewer or access.is_house(viewer):
        return None
    schedule = scope.redact_schedule_blob(access.cached_schedule(viewer), viewer)
    if scope.reach(viewer, 'calendar.events') == scope.NONE:
        return None
    event = next((e for e in schedule.get('events') or [] if str(e.get('id')) == str(event_id)), None)
    return (event, schedule) if event else None


def _driver(event, schedule):
    assignments = {**(schedule.get('assignments') or {}), **(schedule.get('ghost_assignments') or {})}
    did = assignments.get(event['id'])
    member = next((m for m in storage.get_all_members() if did and m.get('driver_id') == did), None)
    return did, member


def _person(member):
    return {'member_id': member['id'], 'name': text(member.get('name'))}


def event(part, viewer):
    found = visible_event(part['id'], viewer)
    if not found:
        return None
    ev, sched = found
    if part.get('leg_id') and not route_context(part['id'], part['leg_id'], viewer):
        return None
    from services import drive_sheet
    _, driver = _driver(ev, sched)
    people = drive_sheet.ride_members_for_event(ev, ev['id'], sched)
    allowed = scope.sees_people(viewer, storage.get_all_members(), sched)
    people = [m for m in people if allowed is None or m['id'] in allowed]
    return {'title': text(ev.get('title')), 'start': text(ev.get('start')), 'end': text(ev.get('end')),
            'all_day': bool(ev.get('all_day') or ev.get('is_all_day')),
            'place_name': text(ev.get('place_name') or ev.get('location')),
            'address': text(ev.get('address') or ev.get('location')),
            'who': [_person(m) for m in people], 'driver': _person(driver) if driver else None}


def route_context(event_id, leg_id, viewer):
    """Addresses from the visible schedule's leg; never trust a client address."""
    found = visible_event(event_id, viewer)
    if not found:
        return None
    ev, sched = found
    from services import leave_by, maps
    home = maps.get_home_location()
    if not leg_id:
        return ev, sched, home, ev.get('address') or ev.get('location')
    events = {str(e['id']): e for e in sched.get('events') or []}
    for kind in ('initial_edges', 'route_edges', 'final_edges'):
        for edges in (sched.get(kind) or {}).values():
            for source, edge in edges.items():
                source_ev = events.get(str(source))
                if not source_ev:
                    continue
                origin = source_ev.get('location')
                if kind == 'initial_edges':
                    if str(source) != str(event_id):
                        continue
                    origin = edge.get('driver_home_location') or home
                    pickup = (edge.get('pickup_waypoint') or {}).get('pickup_location')
                    legs = leave_by.initial_legs(edge, leave_by._parse(ev.get('start')), leave_by.margin_mins())
                    stops = [pickup, ev.get('location')] if len(legs) == 2 else [ev.get('location')]
                    ids = [f'init_{source}_{i+1}' for i in range(len(stops))] if len(legs) == 2 else [f'init_{source}']
                elif kind == 'final_edges':
                    if str(source) != str(event_id):
                        continue
                    origin_home = edge.get('driver_home_location') or home
                    dropoff = (edge.get('dropoff_waypoint') or {}).get('dropoff_location') or home
                    legs = leave_by.final_legs(edge, leave_by._parse(ev.get('end')))
                    stops = [dropoff, origin_home] if len(legs) == 2 else [origin_home]
                    ids = [f'final_{source}_1', f'final_{source}'] if len(legs) == 2 else [f'final_{source}']
                else:
                    target = str(edge.get('to_event') or '')
                    target_ev = events.get(target)
                    if not target_ev or str(event_id) not in (str(source), target):
                        continue
                    stops = []
                    waypoint = edge.get('home_waypoint') or {}
                    if waypoint:
                        stops.append(waypoint.get('driver_home_location') or home)
                    pickup = edge.get('pickup_waypoint') or {}
                    if pickup and (not waypoint or leave_by._i(waypoint.get('from_home_mins')) > 0):
                        stops.append(pickup.get('pickup_location') or home)
                    stops.append(target_ev.get('location'))
                    legs = leave_by.route_legs(edge, leave_by._parse(source_ev.get('end')),
                        leave_by._parse(target_ev.get('start')), leave_by.margin_mins())
                    base = f'route_{source}_{target}'
                    ids = [f'{base}_{i+1}' for i in range(len(stops))] if len(stops) > 1 else [base]
                    # The drive-sheet's durable numbered ids omit the target.
                    aliases = [f'route_{source}_{i+1}' for i in range(len(stops))]
                    if len(stops) > 1 and leg_id in aliases:
                        ids = aliases
                if leg_id in ids:
                    index = ids.index(leg_id)
                    if index >= len(legs):
                        return None
                    leg = legs[index]
                    stamped = {**ev, 'leave_at': leg['depart'].isoformat(),
                               'leave_label': leave_by.clock(leg['depart']), 'travel_mins': leg['mins']}
                    return stamped, sched, ([origin] + stops)[index], stops[index]
    return None


def place(part, viewer):
    if 'place_id' in part:
        if not viewer or access.is_house(viewer):
            return None
        from services import agent_tools_v2, argyle_places, phone_actions
        try:
            address = argyle_places.lookup(part['place_id'], viewer)
            if not address:
                return None
            action = {'kind': 'route', 'label': f'Directions to {address}',
                      'url': phone_actions.route_url(address, phone_actions.nav_app(viewer))}
        except Exception:
            return None
        minutes = None
        try:
            travel = agent_tools_v2.get_travel_time(destination=address)
            if travel.get('status') == 'success':
                minutes = travel.get('travel_mins')
        except Exception:
            pass
        return {'title': text(address), 'place_name': text(address), 'address': text(address),
                'map_url': 'api/argyle/route_map?' + urlencode({'place_id': part['place_id']}),
                'drive_mins': minutes, 'leave_by': None, 'leave_label': None,
                'directions': None if action.get('status') == 'error' else action}
    context = route_context(part['event_id'], part.get('leg_id'), viewer)
    if not context:
        return None
    ev, sched, _, destination = context
    from services import leave_by, phone_actions
    did, _ = _driver(ev, sched)
    row = dict(ev)
    try:
        if not part.get('leg_id'):
            row = leave_by.stamp_departure(row, sched, did, datetime.fromisoformat(ev['start'].replace('Z', '+00:00')))
    except (ValueError, KeyError, TypeError):
        pass
    action = phone_actions.build('route', str(ev['id']), viewer)
    if part.get('leg_id') and destination:
        action = {'kind': 'route', 'label': f'Directions to {text(destination)}',
                  'url': phone_actions.route_url(destination, phone_actions.nav_app(viewer))}
    return {'title': text(ev.get('title')), 'start': text(ev.get('start')),
            'place_name': text(ev.get('place_name') or destination), 'address': text(destination),
            'map_url': 'api/argyle/route_map?' + urlencode({k: v for k, v in part.items() if k in ('event_id', 'leg_id')}),
            'drive_mins': row.get('travel_mins'), 'leave_by': row.get('leave_at'),
            'leave_label': text(row.get('leave_label')) or None,
            'directions': None if action.get('status') == 'error' else action}


def dish(part, viewer):
    if (not viewer or access.is_house(viewer) or viewer.get('role') == 'child'
            or scope.reach(viewer, 'meals.plan') == scope.NONE):
        return None
    record = storage.get_dish(part['id'])
    if not record:
        return None
    sides = [storage.get_dish(i) for i in record.get('always_with') or []]
    hands = (int(record.get('prep_ahead_mins') or 0) + int(record.get('finish_mins') or 0)
             if any(k in record for k in ('prep_ahead_mins', 'finish_mins')) else None)
    return {'name': text(record.get('name')), 'image_url': url(record.get('image_url')),
            'hands_on_mins': hands, 'sides': [text(d.get('name')) for d in sides if d],
            'recipe_url': url(record.get('recipe_url') or record.get('link'))}


def person(part, viewer):
    if not viewer or access.is_house(viewer):
        return None
    member = storage.get_member(part['id'])
    allowed = scope.sees_people(viewer, storage.get_all_members(), access.cached_schedule(viewer))
    if not member or member.get('system') or (allowed is not None and member['id'] not in allowed):
        return None
    from services import avatar_render
    return {'name': text(member.get('name')), 'avatar_url': url(avatar_render.effective_image(member)),
            'color': text(member.get('color_code') or member.get('color')) or None}


def board(part, viewer):
    from services import boards
    record = boards.get(part['id'])
    if not viewer or access.is_house(viewer) or not record or not boards.can_see(record, viewer):
        return None
    picks = []
    for option in record.get('options') or []:
        if 'drop' in (record.get('reactions', {}).get(option.get('id'), {}) or {}).values():
            continue
        item = next(iter(option.get('items') or []), {})
        image = item.get('image')
        image_url = f"api/projects/{record['project_id']}/boards/{record['id']}/image/{image}" if image else None
        picks.append({'title': text(option.get('title') or item.get('title')), 'image_url': image_url})
    return {'title': text(record.get('title')), 'cover_url': next((p['image_url'] for p in picks if p['image_url']), None),
            'picks': picks[:3], 'count': len(picks), 'project_id': record.get('project_id')}


def meal_date(value):
    today = datetime.now().astimezone().date()
    if value in (None, '', 'today'):
        return today.isoformat()
    if value == 'tomorrow':
        return (today + timedelta(days=1)).isoformat()
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('Use today, tomorrow or YYYY-MM-DD.')
    return datetime.strptime(value, '%Y-%m-%d').date().isoformat()


def meal_data(date, viewer):
    from services import meals
    day = meal_date(date)
    if (not viewer or access.is_house(viewer) or viewer.get('role') == 'child'
            or scope.reach(viewer, 'meals.plan') == scope.NONE):
        return {'date': day, 'planned': False, 'dishes': [], 'hands_on_mins': None}
    plate = meals.showing_plate(day)
    records = meals.plate_display_order(plate.get('dishes') or [])
    main_ids = {c['id'] for c in storage.get_dish_categories() if c.get('is_main')}
    dishes = []
    visible_records = []
    for record in records:
        data = dish({'id': record['id']}, viewer)
        if data is not None:
            visible_records.append(record)
            role = 'entree' if record.get('type') == 'meal' or main_ids.intersection(record.get('category_ids') or []) else 'side'
            dishes.append({**data, 'id': record['id'], 'role': role})
    totals = meals.plate_totals(visible_records, day) if visible_records else None
    return {'date': day, 'planned': bool(dishes), 'dishes': dishes,
            'hands_on_mins': (int(totals.get('prep_ahead_mins') or 0) + int(totals.get('finish_mins') or 0)) if totals else None}


built_cards.RICH_RESOLVERS.update(event=event, place=place, dish=dish, person=person, board=board)
