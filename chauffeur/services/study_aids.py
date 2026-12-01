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
    except (ValueError, TypeError, OverflowError):
        return False


def taught_line(unit_id, now=None):
    unit = study_store.get_unit(unit_id)
    if unit is None:
        return {'auto': None, 'hand': None, 'effective': None}
    now = _now(now)
    signals = []
    drip = False
    for material in study_store.list_materials(unit_id, include_hidden=False):
        meta = material.get('meta') or {}
        if meta.get('gone'):
            continue
        drip = drip or bool(meta.get('drip'))
        if ((meta.get('drip') and _has_passed(meta.get('unlock_at'), now))
                or _has_passed(meta.get('due_at'), now)
                or meta.get('completed') is True or material['source'] == 'scan'):
            signals.append(material['position'])
    auto = max(signals) if signals else (0 if drip else None)
    hand = unit['hand_line']
    effective = hand if auto is None else auto if hand is None else max(hand, auto)
    if unit['auto_line'] != auto:
        study_store.update_unit(unit_id, {'auto_line': auto})
    return {'auto': auto, 'hand': hand, 'effective': effective}


def is_taught(material, line):
    return not material.get('hidden', False) and (
        line['effective'] is None or material['position'] <= line['effective'])


def set_hand_line(unit_id, position):
    if position is not None and type(position) is not int:
        raise ValueError('The taught position must be an integer or None.')
    study_store.update_unit(unit_id, {'hand_line': position})
    return taught_line(unit_id)


def link_test(task):
    links = study_store.get_test_units(task['id'])
    hand = [row['unit_id'] for row in links if row['by_hand']]
    if hand:
        return hand
    url = task.get('url') or ''
    matches = _CANVAS_PATH.findall(url) or _CANVAS_FRAGMENT.findall(url)
    ids = []
    if matches:
        content_id = matches[-1]
        for unit in study_store.list_units(task['member_id']):
            if unit['class_key'] != task.get('course_key'):
                continue
            if any(str((m.get('meta') or {}).get('content_id')) == content_id
                   for m in study_store.list_materials(unit['id'])):
                ids.append(unit['id'])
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


def unit_tests(unit_id, today=None):
    unit = study_store.get_unit(unit_id)
    if unit is None:
        return []
    today = _today(today).isoformat()
    tests = []
    for task in storage.get_kid_tasks(unit['member_id'], include_done=True):
        if (task.get('status') == 'done' or task.get('kind') != 'test'
                or not task.get('due_date') or task['due_date'] < today):
            continue
        rows = study_store.get_test_units(task['id'])
        ids = [row['unit_id'] for row in rows] if rows else link_test(task)
        if unit_id in ids:
            tests.append(task)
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


def _unit_deck(member_id, unit):
    if unit is None or unit['member_id'] != member_id:
        return []
    line = taught_line(unit['id'])
    materials = {m['id']: m for m in study_store.list_materials(unit['id'])}
    return [card for card in study_store.list_cards(unit['id'], include_hidden=False)
            if card.get('material_id') is None or (
                card['material_id'] in materials and is_taught(materials[card['material_id']], line))]


def todays_cards(member_id, limit=30, today=None):
    today = _today(today)
    units = study_store.list_units(member_id)
    urgent = []
    for index, unit in enumerate(units):
        tests = unit_tests(unit['id'], today)
        urgent.append((not bool(tests), tests[0]['due_date'] if tests else '', index, unit))
    cards = []
    for _, _, _, unit in sorted(urgent, key=lambda row: row[:3]):
        deck = _unit_deck(member_id, unit)
        reviews = {row['card_id']: row for row in study_store.list_reviews(member_id, [c['id'] for c in deck])}
        due = [card for card in deck if card['id'] not in reviews
               or reviews[card['id']]['due_on'] <= today.isoformat()]
        due.sort(key=lambda card: (0, reviews[card['id']]['due_on'], card['seq'])
                 if card['id'] in reviews else (1, '', card['seq']))
        cards.extend(due)
    return cards[:max(0, limit)]


def unit_deck(member_id, unit_id):
    return _unit_deck(member_id, study_store.get_unit(unit_id))


def progress(member_id, unit_id):
    deck = unit_deck(member_id, unit_id)
    reviews = {row['card_id']: row for row in study_store.list_reviews(member_id, [c['id'] for c in deck])}
    counts = {'known': 0, 'learning': 0, 'not_started': 0, 'total': len(deck)}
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
        qid = result['question_id']
        if qid in questions and qid not in kept:
            if result['status'] not in _STATUSES:
                raise ValueError('An attempt needs checked statuses.')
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
