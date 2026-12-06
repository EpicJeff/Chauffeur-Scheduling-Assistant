"""Study-aid persistence, with scoped cascades and retained practice history.

All table access is under storage.db_lock. The small write helpers fence every
mutation against a cancelled deletion worker, including each step of a cascade.
"""
from copy import deepcopy
import datetime as dt
import hashlib
import time
import uuid

from tinydb import Query

from services import deletion, storage, study_check

CARD_RULES = 3


def _date(value=None):
    if value is None:
        value = dt.date.today()
    if isinstance(value, dt.datetime):
        value = value.date()
    if isinstance(value, str):
        value = dt.date.fromisoformat(value)
    return value.isoformat()


def _hash(text):
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()


def _rows(table, condition):
    return [deepcopy(dict(row)) for row in table.search(condition)]


def _first(table, condition):
    rows = _rows(table, condition)
    return rows[0] if rows else None


def _next(table, field, condition):
    return max((row[field] for row in table.search(condition)), default=0) + 1


def _insert(table, row):
    deletion.check()
    table.insert(deepcopy(row))
    return deepcopy(row)


def _update(table, condition, fields, allowed):
    row = _first(table, condition)
    if row is None:
        return None
    changes = deepcopy({key: value for key, value in fields.items() if key in allowed})
    if changes:
        deletion.check()
        table.update(changes, condition)
        row.update(changes)
    return row


def _remove(table, condition):
    deletion.check()
    return len(table.remove(condition))


def create_unit(member_id, class_key, name, *, canvas_course_id=None,
                canvas_module_id=None, position=None, today=None):
    name = name.strip()[:120]
    if not name:
        raise ValueError('A unit needs a name.')
    with storage.db_lock:
        if position is None:
            position = _next(storage.study_units_table, 'position',
                             (Query().member_id == member_id) & (Query().class_key == class_key))
        return _insert(storage.study_units_table, {
            'id': uuid.uuid4().hex, 'member_id': member_id, 'class_key': class_key,
            'canvas_course_id': canvas_course_id, 'canvas_module_id': canvas_module_id,
            'name': name, 'position': position, 'auto_line': None, 'hand_line': None,
            'last_read': None, 'status_line': '', 'card_rules': CARD_RULES,
            'created_at': time.time()})


def get_unit(unit_id):
    with storage.db_lock:
        return _first(storage.study_units_table, Query().id == unit_id)


def list_units(member_id, class_key=None):
    with storage.db_lock:
        condition = Query().member_id == member_id
        if class_key is not None:
            condition &= Query().class_key == class_key
        return sorted(_rows(storage.study_units_table, condition),
                      key=lambda r: (r['class_key'], r['position'], r['created_at']))


def find_canvas_unit(member_id, canvas_course_id, canvas_module_id):
    with storage.db_lock:
        return _first(storage.study_units_table, (Query().member_id == member_id)
                      & (Query().canvas_course_id == canvas_course_id)
                      & (Query().canvas_module_id == canvas_module_id))


def update_unit(unit_id, fields):
    if 'name' in fields:
        name = fields['name']
        name = name.strip()[:120] if isinstance(name, str) else ''
        if not name:
            raise ValueError('A unit needs a name.')
        fields = dict(fields, name=name)
    with storage.db_lock:
        return _update(storage.study_units_table, Query().id == unit_id, fields,
                       {'name', 'position', 'auto_line', 'hand_line', 'last_read', 'status_line',
                        'card_rules', 'rebuild_sections', 'rebuild_hidden', 'standards',
                        'standards_removed', 'standards_topics_hash'})


def _delete_cards(condition):
    card_ids = [row['id'] for row in storage.study_cards_table.search(condition)]
    if card_ids:
        _remove(storage.study_pending_table, Query().card_id.one_of(card_ids))
        _remove(storage.study_reviews_table, Query().card_id.one_of(card_ids))
        _remove(storage.study_cards_table, condition)


def delete_unit(unit_id):
    with storage.db_lock:
        if get_unit(unit_id) is None:
            return False
        for test in _rows(storage.study_tests_table, Query().unit_ids.any([unit_id])):
            _remove(storage.study_pending_table, Query().test_id == test['id'])
        for material in list_materials(unit_id):
            delete_material(material['id'])
        _delete_cards(Query().unit_id == unit_id)
        _delete_questions(Query().unit_id == unit_id)
        _remove(storage.study_points_table, Query().unit_id == unit_id)
        _remove(storage.study_sections_table, Query().unit_id == unit_id)
        _remove(storage.study_test_units_table, Query().unit_id == unit_id)
        _remove(storage.study_units_table, Query().id == unit_id)
        return True


def upsert_canvas_material(unit_id, member_id, canvas_item_id, *, type, title,
                           position, text, canvas_updated, readable, today=None, meta=None):
    if canvas_item_id is None or canvas_item_id == '':
        raise ValueError('A Canvas material needs an item id.')
    with storage.db_lock:
        condition = ((Query().unit_id == unit_id) & (Query().canvas_item_id == canvas_item_id)
                     & (Query().source == 'canvas'))
        row = _first(storage.study_materials_table, condition)
        fields = {'unit_id': unit_id, 'member_id': member_id, 'canvas_item_id': canvas_item_id,
                  'source': 'canvas', 'type': type, 'title': title, 'position': position,
                  'text': text, 'text_hash': _hash(text), 'canvas_updated': canvas_updated,
                  'readable': readable}
        if meta is not None:
            fields['meta'] = meta
        if row is not None:
            changed = row['text_hash'] != fields['text_hash']
            if changed:
                fields.update(chunk_hash=None, chunk_at=0)
                fields['meta'] = dict(row.get('meta') or {}) if meta is None else dict(meta)
                for key in ('kept_cards', 'outline_hash', 'outline_points', 'outline_deferred', 'outline_empty'):
                    fields['meta'].pop(key, None)
            # Canvas refresh owns its metadata, but must retain digest bookkeeping
            # across daily refreshes of the same text.
            if not changed and meta is not None:
                fields['meta'] = dict(meta)
                for key in ('kept_cards', 'outline_hash', 'outline_points', 'outline_deferred', 'outline_empty'):
                    if key in (row.get('meta') or {}):
                        fields['meta'][key] = row['meta'][key]
            if (row.get('meta') or {}).get('rebuild') or (fields.get('meta') or {}).get('rebuild'):
                fields['meta'] = dict(fields.get('meta', row.get('meta')) or {})
                if readable and text:
                    fields['meta']['rebuild'] = True
                else:
                    fields['meta'].pop('rebuild', None)
            return _update(storage.study_materials_table, condition, fields, fields.keys()), changed
        fields.setdefault('meta', {})
        fields.update(id=uuid.uuid4().hex, added_on=_date(today), hidden=False, digested_hash=None,
                      chunk_hash=None, chunk_at=0)
        return _insert(storage.study_materials_table, fields), True


def add_scan_material(unit_id, member_id, title, text, today=None, position=None):
    with storage.db_lock:
        if position is None:
            position = _next(storage.study_materials_table, 'position', Query().unit_id == unit_id)
        return _insert(storage.study_materials_table, {
            'id': uuid.uuid4().hex, 'unit_id': unit_id, 'member_id': member_id,
            'source': 'scan', 'canvas_item_id': None, 'canvas_updated': None,
            'type': 'scan', 'title': title,
            'position': position,
            'text': text, 'text_hash': _hash(text), 'readable': True,
            'added_on': _date(today), 'hidden': False, 'digested_hash': None,
            'chunk_hash': None, 'chunk_at': 0, 'meta': {}})


def get_material(material_id):
    with storage.db_lock:
        return _first(storage.study_materials_table, Query().id == material_id)


def add_standard_material(unit_id, member_id, text, today=None):
    """Standards supplement: always taught, but never moves the taught line."""
    with storage.db_lock:
        return _insert(storage.study_materials_table, {
            'id': uuid.uuid4().hex, 'unit_id': unit_id, 'member_id': member_id,
            'source': 'standard', 'canvas_item_id': None, 'canvas_updated': None,
            'type': 'standard', 'title': 'From the standards', 'position': 0,
            'text': text, 'text_hash': _hash(text), 'readable': True,
            'added_on': _date(today), 'hidden': False, 'digested_hash': None,
            'chunk_hash': None, 'chunk_at': 0, 'meta': {}})


def list_materials(unit_id, include_hidden=True):
    with storage.db_lock:
        condition = Query().unit_id == unit_id
        if not include_hidden:
            condition &= Query().hidden == False  # noqa: E712 (Query expression)
        return sorted(_rows(storage.study_materials_table, condition), key=lambda r: r['position'])


def update_material(material_id, fields):
    with storage.db_lock:
        fields = {key: value for key, value in fields.items()
                  if key in {'title', 'position', 'hidden', 'digested_hash', 'text', 'meta',
                             'chunk_hash', 'chunk_at'}}
        if 'text' in fields:
            fields['text_hash'] = _hash(fields['text'])
            row = get_material(material_id)
            if row and row['text_hash'] != fields['text_hash']:
                fields.update(chunk_hash=None, chunk_at=0)
                meta = fields.get('meta')
                fields['meta'] = dict(row.get('meta') or {}) if meta is None else dict(meta)
                for key in ('kept_cards', 'outline_hash', 'outline_points', 'outline_deferred', 'outline_empty'):
                    fields['meta'].pop(key, None)
        return _update(storage.study_materials_table, Query().id == material_id,
                       fields, fields.keys())


def move_material(material_id, unit_id, position=None):
    with storage.db_lock:
        current = get_material(material_id)
        if current is None:
            return None
        if current['unit_id'] == unit_id:
            if position is None:
                return current
            return _update(storage.study_materials_table, Query().id == material_id,
                           {'position': position}, {'position'})
        if position is None:
            position = _next(storage.study_materials_table, 'position', Query().unit_id == unit_id)
        fields = {'unit_id': unit_id, 'digested_hash': None, 'chunk_hash': None, 'chunk_at': 0,
                  'meta': {k: v for k, v in (current.get('meta') or {}).items()
                           if k not in {'kept_cards', 'rebuild', 'outline_hash', 'outline_points', 'outline_deferred', 'outline_empty'}},
                  'position': position}
        row = _update(storage.study_materials_table, Query().id == material_id, fields, fields.keys())
        cards = sorted(_rows(storage.study_cards_table, Query().material_id == material_id),
                       key=lambda card: card['seq'])
        next_seq = _next(storage.study_cards_table, 'seq', Query().unit_id == unit_id)
        for i, card in enumerate(cards):
            _update(storage.study_cards_table, Query().id == card['id'],
                    {'unit_id': unit_id, 'seq': next_seq + i}, {'unit_id', 'seq'})
        for table in (storage.study_points_table, storage.study_questions_table):
            rows = sorted(_rows(table, Query().material_id == material_id), key=lambda r: r['seq'])
            seq = _next(table, 'seq', Query().unit_id == unit_id)
            for i, child in enumerate(rows):
                _update(table, Query().id == child['id'], {'unit_id': unit_id, 'seq': seq + i}, {'unit_id', 'seq'})
        _drop_material_from_sections(material_id)
        return row


def _drop_material_from_sections(material_id):
    """Remove references and empty sections; caller holds storage.db_lock."""
    for section in _rows(storage.study_sections_table, Query().material_ids.any([material_id])):
        remaining = [mid for mid in section['material_ids'] if mid != material_id]
        if remaining:
            point_ids = {r['id'] for r in storage.study_points_table.search(Query().material_id == material_id)}
            pairs = [(bullet, [pid for pid in ids if pid not in point_ids])
                     for bullet, ids in zip(section['bullets'], section.get('bullet_points') or [])]
            fields = {'material_ids': remaining}
            if section.get('topic'):
                fields.update(bullets=[b for b, ids in pairs if ids],
                              bullet_points=[ids for b, ids in pairs if ids])
                if not fields['bullets']:
                    _remove(storage.study_sections_table, Query().id == section['id'])
                    continue
            _update(storage.study_sections_table, Query().id == section['id'],
                    fields, fields.keys())
        else:
            _remove(storage.study_sections_table, Query().id == section['id'])


def delete_material(material_id):
    with storage.db_lock:
        if get_material(material_id) is None:
            return False
        for test in storage.study_tests_table.all():
            ids = [q['id'] for q in test['questions'] if q.get('material_id') == material_id]
            if ids:
                _remove(storage.study_pending_table, (Query().test_id == test['id'])
                        & Query().question_id.one_of(ids))
        _delete_cards(Query().material_id == material_id)
        questions = _rows(storage.study_questions_table, Query().material_id == material_id)
        if questions:
            _remove(storage.study_question_seen_table, Query().question_id.one_of([q['id'] for q in questions]))
        _drop_material_from_sections(material_id)
        _remove(storage.study_questions_table, Query().material_id == material_id)
        _remove(storage.study_points_table, Query().material_id == material_id)
        _remove(storage.study_materials_table, Query().id == material_id)
        return True


def add_section(unit_id, heading, bullets, material_ids, today=None, *, topic=None, bullet_points=None):
    with storage.db_lock:
        return _insert(storage.study_sections_table, {
            'id': uuid.uuid4().hex, 'unit_id': unit_id, 'heading': heading,
            'bullets': list(bullets), 'material_ids': list(material_ids), 'added_on': _date(today),
            'topic': topic, 'bullet_points': deepcopy(bullet_points or [[] for _ in bullets]),
            'seq': _next(storage.study_sections_table, 'seq', Query().unit_id == unit_id)})


def list_sections(unit_id):
    with storage.db_lock:
        return sorted(_rows(storage.study_sections_table, Query().unit_id == unit_id),
                      key=lambda r: r['seq'])


def update_section(section_id, fields):
    with storage.db_lock:
        fields = {key: list(value) if key in ('bullets', 'material_ids', 'bullet_points') else deepcopy(value)
                  for key, value in fields.items()
                  if key in {'heading', 'bullets', 'material_ids', 'topic', 'bullet_points'}}
        return _update(storage.study_sections_table, Query().id == section_id, fields, fields.keys())


def delete_section(section_id):
    with storage.db_lock:
        return bool(_remove(storage.study_sections_table, Query().id == section_id))


def add_card(unit_id, material_id, front, answer, today=None, *, point_id=None):
    answer = study_check.sanitize_answer(answer)
    front = front.strip()[:study_check.MAX_TEXT] if isinstance(front, str) else ''
    if answer is None or not front:
        return None
    with storage.db_lock:
        return _insert(storage.study_cards_table, {
            'id': uuid.uuid4().hex, 'unit_id': unit_id, 'material_id': material_id,
            'point_id': point_id,
            'front': front, 'answer': answer, 'added_on': _date(today), 'hidden': False,
            'seq': _next(storage.study_cards_table, 'seq', Query().unit_id == unit_id)})


def get_card(card_id):
    with storage.db_lock:
        return _first(storage.study_cards_table, Query().id == card_id)


def tag_card(card_id, point_id):
    with storage.db_lock:
        return _update(storage.study_cards_table, Query().id == card_id, {'point_id': point_id}, {'point_id'})


def add_point(unit_id, material_id, topic, text, today=None, *, source=None, standard_code=None):
    if (not isinstance(topic, str) or not 1 <= len(topic.strip()) <= 80
            or not isinstance(text, str) or not 1 <= len(text.strip()) <= 200):
        return None
    with storage.db_lock:
        return _insert(storage.study_points_table, dict(
            id=uuid.uuid4().hex, unit_id=unit_id, material_id=material_id, topic=topic.strip(),
            text=text.strip(), seq=_next(storage.study_points_table, 'seq', Query().unit_id == unit_id),
            added_on=_date(today), hidden=False, tries=0, source=source, standard_code=standard_code))


def list_points(unit_id, include_hidden=True):
    with storage.db_lock:
        rows = _rows(storage.study_points_table, Query().unit_id == unit_id)
        return sorted((r for r in rows if include_hidden or not r.get('hidden')), key=lambda r: r['seq'])


def update_point(point_id, fields):
    with storage.db_lock:
        return _update(storage.study_points_table, Query().id == point_id, fields,
                       {'topic', 'hidden', 'tries', 'superseded'})


def add_question(unit_id, point_id, material_id, style, prompt, answer, today=None):
    answer = study_check.sanitize_answer(answer)
    if (style not in ('recall', 'why') or answer is None or not isinstance(prompt, str)
            or not 1 <= len(prompt.strip()) <= 600):
        return None
    with storage.db_lock:
        return _insert(storage.study_questions_table, dict(
            id=uuid.uuid4().hex, unit_id=unit_id, point_id=point_id, material_id=material_id,
            style=style, prompt=prompt.strip(), answer=answer, added_on=_date(today), hidden=False,
            seq=_next(storage.study_questions_table, 'seq', Query().unit_id == unit_id)))


def list_questions(unit_id, include_hidden=True):
    with storage.db_lock:
        rows = _rows(storage.study_questions_table, Query().unit_id == unit_id)
        return sorted((r for r in rows if include_hidden or not r.get('hidden')), key=lambda r: r['seq'])


def set_question_hidden(question_id, hidden):
    with storage.db_lock:
        return _update(storage.study_questions_table, Query().id == question_id,
                       {'hidden': bool(hidden)}, {'hidden'})


def put_question_seen(member_id, question_id, right, today=None, *, attempt_id=None):
    if right is not None and type(right) is not bool:
        raise ValueError('A question result must be true, false or pending.')
    with storage.db_lock:
        condition = (Query().member_id == member_id) & (Query().question_id == question_id)
        fields = dict(seen_on=_date(today), right=right)
        if right is not None:
            attempt = _first(storage.study_attempts_table, Query().id == attempt_id) if attempt_id else None
            stamp = dt.datetime.now() if today is None or _date(today) == _date() else dt.datetime.combine(dt.date.fromisoformat(_date(today)), dt.time())
            fields.update(checked_right=right, checked_at=(attempt or {}).get('checked_at')
                          or (attempt or {}).get('taken_at') or stamp.isoformat(timespec='microseconds'))
        else:
            previous = _first(storage.study_question_seen_table, condition)
            if previous and previous.get('right') is not None and 'checked_right' not in previous:
                fields.update(checked_right=previous['right'], checked_at=previous['seen_on'])
        if attempt_id is not None:
            fields['attempt_id'] = attempt_id
        existing = _first(storage.study_question_seen_table, condition)
        if existing:
            if attempt_id is None and 'attempt_id' in existing:
                deletion.check()
                def _replace(doc):
                    doc.update(fields)
                    doc.pop('attempt_id', None)
                storage.study_question_seen_table.update(_replace, condition)
                return _first(storage.study_question_seen_table, condition)
            return _update(storage.study_question_seen_table, condition, fields, fields.keys())
        return _insert(storage.study_question_seen_table, dict(member_id=member_id, question_id=question_id, **fields))


def list_question_seen(member_id, question_ids=None, *, include_checked=False):
    with storage.db_lock:
        condition = Query().member_id == member_id
        if question_ids is not None:
            condition &= Query().question_id.one_of(list(question_ids))
        rows = _rows(storage.study_question_seen_table, condition)
        if not include_checked:
            for row in rows:
                row.pop('checked_right', None)
                row.pop('checked_at', None)
        return rows


def _delete_questions(condition):
    ids = [r['id'] for r in storage.study_questions_table.search(condition)]
    if ids:
        _remove(storage.study_question_seen_table, Query().question_id.one_of(ids))
        _remove(storage.study_questions_table, condition)


def update_card_answer(card_id, answer):
    answer = study_check.sanitize_answer(answer)
    if answer is None:
        return None
    with storage.db_lock:
        return _update(storage.study_cards_table, Query().id == card_id, {'answer': answer}, {'answer'})


def delete_card(card_id):
    with storage.db_lock:
        exists = get_card(card_id) is not None
        _delete_cards(Query().id == card_id)
        return exists


def list_cards(unit_id, include_hidden=True):
    with storage.db_lock:
        condition = Query().unit_id == unit_id
        if not include_hidden:
            condition &= Query().hidden == False  # noqa: E712 (Query expression)
        return sorted(_rows(storage.study_cards_table, condition), key=lambda r: r['seq'])


def set_card_hidden(card_id, hidden: bool):
    with storage.db_lock:
        return _update(storage.study_cards_table, Query().id == card_id, {'hidden': bool(hidden)}, {'hidden'})


def get_review(member_id, card_id):
    with storage.db_lock:
        return _first(storage.study_reviews_table,
                      (Query().member_id == member_id) & (Query().card_id == card_id))


def put_review(member_id, card_id, *, box, due_on, last_status, today=None):
    with storage.db_lock:
        condition = (Query().member_id == member_id) & (Query().card_id == card_id)
        row = _first(storage.study_reviews_table, condition)
        stamp = today if isinstance(today, dt.datetime) else dt.datetime.now() if today is None or _date(today) == _date() else dt.datetime.combine(dt.date.fromisoformat(_date(today)), dt.time())
        fields = {'box': max(1, min(5, box)), 'due_on': _date(due_on), 'last_status': last_status,
                  'reviewed_at': stamp.isoformat(timespec='microseconds')}
        if last_status == 'wrong':
            fields['last_miss_at'] = fields['reviewed_at']
        if row is not None:
            return _update(storage.study_reviews_table, condition, fields, fields.keys())
        fields.update(member_id=member_id, card_id=card_id, first_seen=_date(today))
        return _insert(storage.study_reviews_table, fields)


def list_reviews(member_id, card_ids=None):
    with storage.db_lock:
        condition = Query().member_id == member_id
        if card_ids is not None:
            condition &= Query().card_id.one_of(list(card_ids))
        return _rows(storage.study_reviews_table, condition)


def save_test(task_id, unit_ids, questions, material_hash, today=None):
    with storage.db_lock:
        task = storage.get_kid_task(task_id) or {}
        return _insert(storage.study_tests_table, {
            'id': uuid.uuid4().hex, 'task_id': task_id, 'unit_ids': list(unit_ids),
            'member_id': task.get('member_id'),
            'questions': list(questions), 'built_on': _date(today), 'material_hash': material_hash})


def save_draw(task_id, member_id, unit_ids, questions, today=None, *, kind=None, sent_by=None):
    with storage.db_lock:
        return _insert(storage.study_tests_table, dict(
            id=uuid.uuid4().hex, task_id=task_id, member_id=member_id, unit_ids=list(unit_ids),
            questions=deepcopy(list(questions)), built_on=_date(today), draw=True, material_hash=None,
            kind=kind, sent_by=sent_by))


def list_tests(task_id=None, member_id=None):
    with storage.db_lock:
        tasks = {t['id'] for t in storage.get_kid_tasks(member_id, include_done=True)} if member_id is not None else set()
        if task_id is not None:
            rows = _rows(storage.study_tests_table, Query().task_id == task_id)
        elif member_id is not None:
            rows = _rows(storage.study_tests_table, Query().member_id == member_id)
            seen = {r['id'] for r in rows}
            # Old AI-built tests predate member_id. Use indexed task lookups;
            # exists/one_of would fall back to decoding the whole SQLite table.
            for tid in sorted(tasks):
                for row in _rows(storage.study_tests_table, Query().task_id == tid):
                    if row['id'] not in seen and row.get('member_id') in (None, member_id):
                        rows.append(row)
                        seen.add(row['id'])
        else:
            rows = [deepcopy(dict(r)) for r in storage.study_tests_table.all()]
        if member_id is not None:
            rows = [r for r in rows if r.get('member_id') == member_id
                    or (not r.get('member_id') and r.get('task_id') in tasks)]
        return rows


def list_pending_reviews():
    """Read only the delivery queue, without copying historical test payloads."""
    with storage.db_lock:
        return _rows(storage.study_tests_table,
                     (Query().delivery_pending == True) & (Query().kind == 'review'))


def mark_review_opened(test_id):
    with storage.db_lock:
        test = get_test(test_id)
        if test and test.get('kind') == 'review' and not test.get('opened_at'):
            return _update(storage.study_tests_table, Query().id == test_id,
                           {'opened_at': dt.datetime.now().isoformat()}, {'opened_at'})
        return test


def update_review_delivery(test_id, fields):
    with storage.db_lock:
        return _update(storage.study_tests_table, Query().id == test_id, fields,
                       {'delivery_pending', 'delivered_at'})


def latest_test(task_id):
    with storage.db_lock:
        rows = [r for r in _rows(storage.study_tests_table, Query().task_id == task_id)
                if r.get('kind') != 'review']
        return max(reversed(rows), key=lambda r: r['built_on'], default=None)


def get_test(test_id):
    with storage.db_lock:
        return _first(storage.study_tests_table, Query().id == test_id)


def delete_test(test_id):
    with storage.db_lock:
        _remove(storage.study_pending_table, Query().test_id == test_id)
        _remove(storage.study_attempts_table, Query().test_id == test_id)
        return bool(_remove(storage.study_tests_table, Query().id == test_id))


def add_attempt(member_id, test_id, *, right, total, missed, pending, now=None, answered=None):
    if now is None:
        now = dt.datetime.now()
    elif isinstance(now, str):
        now = dt.datetime.fromisoformat(now)
    if now.tzinfo is not None:
        now = now.astimezone().replace(tzinfo=None)
    with storage.db_lock:
        return _insert(storage.study_attempts_table, {
            'id': uuid.uuid4().hex, 'member_id': member_id, 'test_id': test_id,
            'taken_at': now.isoformat(timespec='seconds'), 'right': right, 'total': total,
            'checked_at': now.isoformat(timespec='microseconds'),
            'missed': list(missed), 'pending': list(pending),
            'answered': list(answered) if answered is not None else None})


def list_attempts(member_id, test_id=None):
    with storage.db_lock:
        condition = Query().member_id == member_id
        if test_id is not None:
            condition &= Query().test_id == test_id
        return sorted(reversed(_rows(storage.study_attempts_table, condition)),
                      key=lambda r: r['taken_at'], reverse=True)


def last_attempt(member_id, test_id):
    with storage.db_lock:
        rows = list_attempts(member_id, test_id)
        return rows[0] if rows else None


def set_test_units(task_id, unit_ids, by_hand):
    with storage.db_lock:
        unit_ids = list(dict.fromkeys(unit_ids))
        _remove(storage.study_test_units_table, Query().task_id == task_id)
        for unit_id in unit_ids:
            _insert(storage.study_test_units_table,
                    {'task_id': task_id, 'unit_id': unit_id, 'by_hand': bool(by_hand)})
        return get_test_units(task_id)


def get_test_units(task_id):
    with storage.db_lock:
        return [{'unit_id': row['unit_id'], 'by_hand': row['by_hand']}
                for row in storage.study_test_units_table.search(Query().task_id == task_id)]


def list_pending(member_id, test_id=None):
    with storage.db_lock:
        condition = Query().member_id == member_id
        if test_id is not None:
            condition &= Query().test_id == test_id
        return sorted(_rows(storage.study_pending_table, condition), key=lambda r: r['created_at'])


def list_retryable_pending(member_id, test_id=None):
    """Unfinished test submissions stay saved, but cannot be retried yet."""
    return [row for row in list_pending(member_id, test_id)
            if row['kind'] == 'card' or (row['kind'] == 'question' and row.get('attempt_id'))]


def save_pending(member_id, kind, given, *, card_id=None, test_id=None, question_id=None):
    if kind not in ('card', 'question'):
        raise ValueError('A pending answer needs a card or question.')
    with storage.db_lock:
        condition = (Query().member_id == member_id) & (Query().kind == kind)
        condition &= (Query().card_id == card_id) if kind == 'card' else (
            (Query().test_id == test_id) & (Query().question_id == question_id)
            & (Query().attempt_id == None))
        row = _first(storage.study_pending_table, condition)
        if row:
            fields = {'id': uuid.uuid4().hex, 'given': given, 'tries': 0}
            return _update(storage.study_pending_table, condition, fields, fields.keys())
        return _insert(storage.study_pending_table, dict(
            id=uuid.uuid4().hex, member_id=member_id, kind=kind, card_id=card_id,
            test_id=test_id, question_id=question_id, attempt_id=None,
            given=given, created_at=time.time(), tries=0))


def delete_pending(pending_id):
    with storage.db_lock:
        return _remove(storage.study_pending_table, Query().id == pending_id)


def bump_pending(pending_id):
    with storage.db_lock:
        row = _first(storage.study_pending_table, Query().id == pending_id)
        if row:
            return _update(storage.study_pending_table, Query().id == pending_id,
                           {'tries': row['tries'] + 1}, {'tries'})


def attach_pending(attempt):
    with storage.db_lock:
        condition = ((Query().member_id == attempt['member_id']) & (Query().test_id == attempt['test_id'])
                     & Query().question_id.one_of(attempt['pending']) & (Query().attempt_id == None))
        deletion.check()
        storage.study_pending_table.update({'attempt_id': attempt['id']}, condition)


def _is_latest_pool_attempt(member_id, pool_id, attempt):
    """Return True if attempt is still the latest answered occurrence of pool_id for member_id."""
    seen = _first(storage.study_question_seen_table,
                  (Query().member_id == member_id) & (Query().question_id == pool_id))
    return bool(seen and seen.get('attempt_id') == attempt['id'])


def resolve_pending_question(row, status):
    """Resolve only the saved member's pending question, once. Caller holds db_lock."""
    with storage.db_lock:
        condition = (Query().id == row['attempt_id']) & (Query().member_id == row['member_id'])
        attempt = _first(storage.study_attempts_table, condition)
        qid = row['question_id']
        if attempt and attempt['test_id'] == row['test_id'] and qid in attempt['pending']:
            fields = dict(pending=[q for q in attempt['pending'] if q != qid],
                          right=attempt['right'] + int(status == 'right'),
                          missed=list(dict.fromkeys(attempt['missed'] + ([qid] if status == 'wrong' else []))))
            _update(storage.study_attempts_table, condition, fields, fields.keys())
            test = get_test(row['test_id'])
            if test and test.get('draw'):
                question = next((q for q in test.get('questions') or [] if q.get('id') == qid), None)
                pool_id = question.get('pool_id') if question else None
                if pool_id and status in ('right', 'wrong') and _is_latest_pool_attempt(
                        row['member_id'], pool_id, attempt):
                    attempt_date = dt.datetime.fromisoformat(attempt['taken_at']).date()
                    put_question_seen(row['member_id'], pool_id, status == 'right',
                                      today=attempt_date, attempt_id=attempt['id'])
            return True
        return False


def delete_member_study(member_id):
    """Purge a member's content and progress; practice tests remain history."""
    with storage.db_lock:
        tables = (storage.study_units_table, storage.study_materials_table,
                  storage.study_sections_table, storage.study_cards_table,
                  storage.study_reviews_table, storage.study_tests_table,
                  storage.study_attempts_table, storage.study_test_units_table, storage.study_pending_table,
                  storage.study_points_table, storage.study_questions_table, storage.study_question_seen_table)
        before = sum(len(table) for table in tables)
        for unit in list_units(member_id):
            delete_unit(unit['id'])
        # Include materials whose unit was already removed, and their descendants.
        for material in _rows(storage.study_materials_table, Query().member_id == member_id):
            delete_material(material['id'])
            _delete_questions(Query().material_id == material['id'])
            _remove(storage.study_points_table, Query().material_id == material['id'])
        _remove(storage.study_reviews_table, Query().member_id == member_id)
        _remove(storage.study_attempts_table, Query().member_id == member_id)
        _remove(storage.study_pending_table, Query().member_id == member_id)
        _remove(storage.study_question_seen_table, Query().member_id == member_id)
        return before - sum(len(table) for table in tables)
