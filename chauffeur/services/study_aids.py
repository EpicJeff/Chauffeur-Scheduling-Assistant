"""Taught material, test links and per-member study scheduling.

Persistence stays in study_store. Dates use the local calendar; timestamps
used for unlock signals are compared as UTC instants.
"""
import datetime as dt
import re

from services import storage, study_store


BOX_INTERVALS = {1: 1, 2: 2, 3: 4, 4: 7, 5: 14}
_CANVAS_PATH = re.compile(r'/courses/\d+/(?:assignments|quizzes|discussion_topics)/(\d+)')
_CANVAS_FRAGMENT = re.compile(r'(?:assignment|quiz)_(\d+)')
_STATUSES = ('right', 'wrong', 'pending')


def _now(value=None):
    if value is None:
        return dt.datetime.now().astimezone()
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value)
    return value.astimezone()


def _today(value=None):
    if value is None:
        return dt.date.today()
    if isinstance(value, dt.datetime):
        return value.astimezone().date()
    return dt.date.fromisoformat(value) if isinstance(value, str) else value


def _has_passed(value, now):
    try:
        stamp = dt.datetime.fromisoformat(value)
        return stamp.astimezone(dt.timezone.utc) <= now.astimezone(dt.timezone.utc)
    except (ValueError, TypeError, OverflowError, OSError):
        return False


def _compute_line(unit, materials, now):
    """Compute the current boundary without changing the saved automatic line."""
    signals = []
    drip = False
    for material in materials:
        meta = material.get('meta') or {}
        if material.get('hidden') or meta.get('gone'):
            continue
        drip = drip or bool(meta.get('drip'))
        if ((meta.get('drip') and _has_passed(meta.get('unlock_at'), now))
                or _has_passed(meta.get('due_at'), now)
                or meta.get('completed') is True or material['source'] == 'scan'):
            signals.append(material['position'])
    auto = max(signals) if signals else (0 if drip else None)
    hand = unit['hand_line']
    effective = hand if auto is None else auto if hand is None else max(hand, auto)
    return {'auto': auto, 'hand': hand, 'effective': effective}


def taught_line(unit_id, now=None):
    unit = study_store.get_unit(unit_id)
    if unit is None:
        return {'auto': None, 'hand': None, 'effective': None}
    line = _compute_line(unit, study_store.list_materials(unit_id), _now(now))
    if unit['auto_line'] != line['auto']:
        study_store.update_unit(unit_id, {'auto_line': line['auto']})
    return line


def is_taught(material, line):
    return not material.get('hidden', False) and (
        line['effective'] is None or material['position'] <= line['effective'])


def set_hand_line(unit_id, position):
    if position is not None and (type(position) is not int or position < 0):
        raise ValueError('The taught position must be a nonnegative integer or None.')
    study_store.update_unit(unit_id, {'hand_line': position})
    return taught_line(unit_id)


def _canvas_id(task):
    url = task.get('url') or ''
    matches = _CANVAS_PATH.findall(url) or _CANVAS_FRAGMENT.findall(url)
    return matches[-1] if matches else None


def _match_units(task, units, materials_by_unit):
    """Match a task against supplied unit/material snapshots, including gone items."""
    content_id = _canvas_id(task)
    if content_id is None:
        return []
    course_key = task.get('course_key')
    if not course_key:
        courses = re.findall(r'/courses/(\d+)/', task.get('url') or '')
        course_key = f'course_{courses[-1]}' if courses else None
    ids = []
    for unit in units:
        if unit['member_id'] != task['member_id'] or (course_key and unit['class_key'] != course_key):
            continue
        if any(str((m.get('meta') or {}).get('content_id')) == content_id
               for m in materials_by_unit.get(unit['id'], [])):
            ids.append(unit['id'])
    return ids


def link_test(task):
    links = study_store.get_test_units(task['id'])
    hand = [row['unit_id'] for row in links if row['by_hand']]
    if hand:
        return hand
    units = study_store.list_units(task['member_id']) if _canvas_id(task) is not None else []
    materials = {unit['id']: study_store.list_materials(unit['id']) for unit in units}
    ids = _match_units(task, units, materials)
    if ids != [row['unit_id'] for row in links]:
        study_store.set_test_units(task['id'], ids, by_hand=False)
    return ids


def set_test_units(task_id, unit_ids, by_hand=True):
    # Validate the whole pick before replacing any existing links.
    ids = list(unit_ids)
    with storage.db_lock:
        task = storage.get_kid_task(task_id)
        if task is None:
            raise ValueError('The test task does not exist.')
        for unit_id in ids:
            unit = study_store.get_unit(unit_id)
            if unit is None or unit['member_id'] != task['member_id']:
                raise ValueError('Every unit must belong to the task member.')
        rows = study_store.set_test_units(task_id, ids, by_hand=by_hand)
    return [row['unit_id'] for row in rows]


def _upcoming_tests(member_id, today, units, materials_by_unit):
    """Resolve each upcoming task once, retaining stored links without writing."""
    for task in storage.get_kid_tasks(member_id, include_done=False):
        if (task.get('status') == 'done' or task.get('kind') != 'test'
                or not task.get('due_date') or task['due_date'] < today):
            continue
        rows = study_store.get_test_units(task['id'])
        if rows:
            ids = [row['unit_id'] for row in rows]
        else:
            if _canvas_id(task) is not None:
                for unit in units:
                    if unit['id'] not in materials_by_unit:
                        materials_by_unit[unit['id']] = study_store.list_materials(unit['id'])
            ids = _match_units(task, units, materials_by_unit)
        yield task, ids


def unit_tests(unit_id, today=None):
    unit = study_store.get_unit(unit_id)
    if unit is None:
        return []
    units = study_store.list_units(unit['member_id'])
    tests = [task for task, ids in _upcoming_tests(
        unit['member_id'], _today(today).isoformat(), units, {}) if unit_id in ids]
    return sorted(tests, key=lambda task: task['due_date'])


def record_card(member_id, card_id, result, today=None):
    status = result.get('status') if isinstance(result, dict) else result
    if study_store.get_card(card_id) is None or status not in _STATUSES:
        raise ValueError('A review needs an existing card and a checked status.')
    review = study_store.get_review(member_id, card_id)
    if status == 'pending':
        return review
    today = _today(today)
    box = 1 if status == 'wrong' else min(5, (review['box'] if review else 1) + 1)
    return study_store.put_review(
        member_id, card_id, box=box, due_on=today + dt.timedelta(days=BOX_INTERVALS[box]),
        last_status=status, today=today)


def _unit_deck(member_id, unit, materials=None):
    if unit is None or unit['member_id'] != member_id:
        return []
    if materials is None:
        materials = study_store.list_materials(unit['id'])
    line = _compute_line(unit, materials, _now())
    materials = {m['id']: m for m in materials}
    return [card for card in study_store.list_cards(unit['id'], include_hidden=False)
            if card.get('material_id') is None or (
                card['material_id'] in materials and is_taught(materials[card['material_id']], line))]


def todays_cards(member_id, limit=30, today=None):
    if limit <= 0:
        return []
    today = _today(today).isoformat()
    units = study_store.list_units(member_id)
    materials_by_unit = {}
    soonest = {}
    for task, ids in _upcoming_tests(member_id, today, units, materials_by_unit):
        for unit_id in ids:
            soonest[unit_id] = min(soonest.get(unit_id, task['due_date']), task['due_date'])
    reviews = {row['card_id']: row for row in study_store.list_reviews(member_id)}
    urgent = []
    for index, unit in enumerate(units):
        due_date = soonest.get(unit['id'])
        urgent.append((due_date is None, due_date or '', index, unit))
    cards = []
    for _, _, _, unit in sorted(urgent, key=lambda row: row[:3]):
        deck = _unit_deck(member_id, unit, materials_by_unit.get(unit['id']))
        due = [card for card in deck if card['id'] not in reviews
               or reviews[card['id']]['due_on'] <= today]
        due.sort(key=lambda card: (0, reviews[card['id']]['due_on'], card['seq'])
                 if card['id'] in reviews else (1, '', card['seq']))
        cards.extend(due[:limit - len(cards)])
        if len(cards) >= limit:
            break
    return cards


def unit_deck(member_id, unit_id):
    return _unit_deck(member_id, study_store.get_unit(unit_id))


def progress(member_id, unit_id):
    deck = unit_deck(member_id, unit_id)
    counts = {'known': 0, 'learning': 0, 'not_started': 0, 'total': len(deck)}
    if not deck:
        return counts
    reviews = {row['card_id']: row for row in study_store.list_reviews(member_id)}
    for card in deck:
        review = reviews.get(card['id'])
        bucket = 'not_started' if review is None else 'known' if review['box'] >= 3 else 'learning'
        counts[bucket] += 1
    return counts


def record_attempt(member_id, test_id, results, now=None):
    test = study_store.get_test(test_id)
    if test is None:
        raise ValueError('The practice test does not exist.')
    questions = {q['id']: q for q in test['questions']}
    kept = {}
    for result in results:
        if not isinstance(result, dict):
            continue
        qid = result.get('question_id')
        if qid is None:
            continue
        if qid in questions:
            if result.get('status') not in _STATUSES:
                raise ValueError('An attempt needs checked statuses.')
            if qid not in kept:
                kept[qid] = result['status']
    if not kept:
        raise ValueError('The attempt contains no questions from this test.')
    now = _now(now)
    missed = [qid for qid, status in kept.items() if status == 'wrong']
    pending = [qid for qid, status in kept.items() if status == 'pending']
    material_ids = {questions[qid].get('material_id') for qid in missed} - {None}
    for material_id in material_ids:
        material = study_store.get_material(material_id)
        if material is None:
            continue
        for card in study_store.list_cards(material['unit_id'], include_hidden=False):
            if card.get('material_id') == material_id:
                record_card(member_id, card['id'], 'wrong', now.date())
    return study_store.add_attempt(member_id, test_id, right=sum(s == 'right' for s in kept.values()),
                                   total=len(kept), missed=missed, pending=pending, now=now)


def attempt_line(attempt, today=None):
    taken = _now(attempt['taken_at']).date()
    days = (_today(today) - taken).days
    if days == 0:
        label = 'today'
    elif days == 1:
        label = 'yesterday'
    elif 2 <= days <= 6:
        label = taken.strftime('%A')
    else:
        label = f'{taken:%b} {taken.day}'
    line = f"{attempt['right']} of {attempt['total']}, {label}"
    pending = len(attempt.get('pending') or [])
    if pending:
        line += f', {pending} not checked yet'
    return line
