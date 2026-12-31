"""Pure validation and normalization of the twin's source plan, in feet.

Recoverable omissions and invalid items produce English notes. Only unsupported
units or a plan without a usable building or lot prevent normalization altogether.
"""

from copy import deepcopy
from math import hypot, isfinite
import re


SCHEMA = 'chauffeur.twin.plan/2'
CAPS = {'walls': 400, 'openings': 400, 'rooms': 120,
        'furniture': 120, 'roof_sections': 40, 'terraces': 40}


def fixture_kind(value):
    """Use the same fixture identity when reading, merging and hosting."""
    words = set(re.findall(r'[a-z]+', str(value).lower()))
    for names, kind in (({'camera'}, 'camera'),
                        ({'smoke', 'co', 'detector', 'thermostat', 'sensor'}, 'sensor'),
                        ({'fan'}, 'fan'), ({'light', 'lamp', 'pendant'}, 'light'),
                        ({'outlet', 'receptacle'}, 'outlet'), ({'switch', 'dimmer'}, 'switch')):
        if words & names:
            return kind
    return str(value).lower().strip()


def porches(building: dict) -> list[dict]:
    """All porch pieces, collection first in conflicts with the legacy alias.

    Identity wins when both pieces have ids; otherwise compare polygons.
    Return the original pieces so provenance and person edits stay attached.
    """
    result = []
    collection = building.get('porches') or []
    for index, porch in enumerate([*collection, building.get('porch')]):
        if not porch or any(
                (p['id'] == porch['id'] if p.get('id') and porch.get('id')
                 else p.get('polygon') == porch.get('polygon')) for p in result):
            continue
        if index == len(collection):
            result.insert(0, porch)
        else:
            result.append(porch)
    return result


def _number(value):
    return (type(value) in (int, float)
            and (isinstance(value, int) or isfinite(value)))


def _point(value):
    return (isinstance(value, (list, tuple)) and len(value) == 2
            and all(_number(v) for v in value))


def _roof_entries(roof, key):
    """Keep usable geometry-keyed roof choices and review flags."""
    entries = roof.get(key, [])
    rect_key = 'block_rect' if key == 'flags' else 'rect'
    return [entry for entry in entries if isinstance(entry, dict)
            and isinstance(entry.get(rect_key), (list, tuple)) and len(entry[rect_key]) == 4
            and all(_number(v) for v in entry[rect_key])
            and (key != 'flags' or isinstance(entry.get('text'), str))] if isinstance(entries, list) else []


def _polygon(value):
    return isinstance(value, list) and len(value) >= 3 and all(_point(p) for p in value)


def _numeric_fields(item, names):
    return all(name not in item or _number(item[name]) for name in names)


def _downspout_fractions(value):
    """Numbers snap to corners; an exact {at: fraction} stays authored."""
    return (isinstance(value, list) and len(value) <= 8
            and all(_downspout_entry(v) for v in value))


def _downspout_entry(value):
    if isinstance(value, dict):
        if set(value) != {'at'}:
            return False
        value = value['at']
    return _number(value) and 0 <= value <= 1


GUTTER_FLAGS = frozenset(('no-outside-corner', 'hang', 'stub', 'inner-end', 'clipped-end',
                          'no-safe-landing', 'no-outlet', 'outlet-blocked', 'merged-override',
                          'placed-off-corner', 'over-opening', 'no-support'))


def _gutter_ack(value):
    return (isinstance(value, list) and len(value) <= len(GUTTER_FLAGS)
            and all(isinstance(flag, str) and flag in GUTTER_FLAGS for flag in value)
            and len(set(value)) == len(value))


def _gutter_flag(piece, notes):
    if 'gutter' in piece and type(piece['gutter']) is not bool:
        piece.pop('gutter')
        notes.append(f'Dropped invalid gutter flag on {piece.get("id", "attachment")}; expected a boolean.')
    if 'gutter_ack' in piece and not _gutter_ack(piece['gutter_ack']):
        piece.pop('gutter_ack')
        notes.append(f'Dropped invalid gutter acknowledgement on {piece.get("id", "attachment")}.')


def _section_gutters(section, notes):
    """Keep side-keyed authored drainage; never add defaults to old plans."""
    sides = ('x0', 'x1', 'y0', 'y1')
    for field in ('gutters', 'downspouts'):
        if field not in section:
            continue
        values = section.pop(field)
        kept = {}
        if isinstance(values, dict):
            for side, value in values.items():
                boundary = ('plane_edges' not in section
                            or isinstance(section['plane_edges'], dict)
                            and type(section['plane_edges'].get(side)) is int
                            and section['plane_edges'][side] >= 0)
                eave = side in sides and (section['kind'] == 'flat'
                        or section['kind'] == 'shed' and side == section['low_side']
                        or section['kind'] in ('hip', 'gable')
                        and (side[0:1] != section['ridge']
                             or section.get('ends', {}).get(side, section['kind']) == 'hip'))
                if (field == 'downspouts' and side in sides and boundary
                        and isinstance(value, list) and len(value) <= 8):
                    cleaned = []
                    for index, entry in enumerate(value):
                        if _downspout_entry(entry):
                            cleaned.append(deepcopy(entry))
                        else:
                            notes.append(f'Roof section {section["id"]}: dropped invalid downspouts on {side}[{index}].')
                    kept[side] = cleaned
                    continue
                valid = (value is True and eave if field == 'gutters'
                         else _downspout_fractions(value))
                if side in sides and boundary and valid:
                    kept[side] = deepcopy(value)
                elif field != 'gutters' or value is not False:
                    notes.append(f'Roof section {section["id"]}: dropped invalid {field} on {side}.')
        else:
            notes.append(f'Roof section {section["id"]}: dropped invalid {field}; expected an object.')
        if kept:
            section[field] = kept


def _items(owner, name, notes, cap_name=None):
    items = owner.get(name, [])
    if not isinstance(items, list):
        notes.append(f'Dropped invalid {name} list; expected a list.')
        return []
    cap = CAPS.get(cap_name or name)
    if cap is not None and len(items) > cap:
        notes.append(f'Dropped {len(items) - cap} items from {name}; the cap is {cap}.')
        return items[:cap]
    return items


def _lookup(items, key):
    return items.get(key) if isinstance(key, str) else None


def _piece_meta(items, kind, notes):
    """Reserve supplied identities before silently filling gaps, per kind."""
    def valid_id(value):
        return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:~-]{1,64}', value)

    pieces = [item for item in items if isinstance(item, dict)]
    reserved = {item['id'] for item in pieces if valid_id(item.get('id'))}
    used = set()
    n = 1
    for item in pieces:
        item_id = item.get('id')
        if not valid_id(item_id) or item_id in used:
            while f'{kind}-{n}' in reserved or f'{kind}-{n}' in used:
                n += 1
            item_id = item['id'] = f'{kind}-{n}'
        used.add(item_id)
        # An absent state means settled; do not turn an unchanged save into edits.
        if 'state' in item and item['state'] not in ('ghost', 'settled'):
            notes.append(f'{kind} {item_id}: dropped invalid state; absent means settled.')
            del item['state']
        if 'src' in item:
            src = item.pop('src')
            if isinstance(src, dict) and src.get('person') is True:
                item['src'] = {'person': True}
                for key, value_type in (('sheet', str), ('page', int)):
                    if type(src.get(key)) is value_type:
                        item['src'][key] = src[key]
                if src != item['src']:
                    notes.append(f'{kind} {item_id}: dropped invalid or unsupported src fields.')
            elif (isinstance(src, dict) and isinstance(src.get('sheet'), str)
                  and type(src.get('page')) is int and isinstance(src.get('step'), str)):
                item['src'] = {key: src[key] for key in ('sheet', 'page', 'step')}
                if src['step'].startswith('draft_tiles-') and kind in ('wall', 'opening'):
                    images = src.get('images')
                    if isinstance(images, list):
                        item['src']['images'] = [image for image in images if isinstance(image, dict)
                            and isinstance(image.get('sheet'), str) and type(image.get('page')) is int
                            and type(image.get('tile')) is int and isinstance(image.get('box'), list)
                            and len(image['box']) == 4 and all(type(p) is int for p in image['box'])
                            and isinstance(image.get('pixels'), list) and all(
                                isinstance(p, list) and len(p) == 2 and all(_number(v) for v in p)
                                for p in image['pixels'])]
                joins = src.get('joins')
                if (kind == 'wall' and src['step'] == 'wall_jog' and isinstance(joins, list)
                        and len(joins) == 2 and all(isinstance(end, list) and len(end) == 2
                                                   and valid_id(end[0]) and end[1] in ('from', 'to')
                                                   for end in joins)):
                    item['src']['joins'] = joins
            else:
                notes.append(f'{kind} {item_id}: dropped invalid src.')
        if 'confidence' in item and (not _number(item['confidence'])
                                        or not 0 <= item['confidence'] <= 1):
            del item['confidence']
            notes.append(f'{kind} {item_id}: dropped invalid confidence.')
        if 'why' in item:
            if not isinstance(item['why'], str):
                del item['why']
                notes.append(f'{kind} {item_id}: dropped invalid why.')
            elif len(item['why']) > 200:
                item['why'] = item['why'][:200]
                notes.append(f'{kind} {item_id}: shortened why to 200 characters.')


def _levels(building, notes):
    levels = {}
    for index, level in enumerate(_items(building, 'levels', notes)):
        name = level.get('id', index) if isinstance(level, dict) else index
        if isinstance(level, dict) and 'ceiling' not in level:
            level['ceiling'] = 9
            notes.append(f'Level {name}: defaulted missing ceiling to 9 feet.')
        if (not isinstance(level, dict)
                or not isinstance(level.get('id'), str) or not level['id']
                or level['id'] in levels
                or not _number(level.get('elevation'))
                or not _number(level.get('ceiling')) or level['ceiling'] <= 0):
            notes.append(f'Dropped level {name}: invalid or duplicate level data.')
            continue
        # Half-storeys keep the same outline, slab and wall data as any level.
        # An absent flag means false; preserve that absence on existing plans.
        if 'half' in level and type(level['half']) is not bool:
            del level['half']
            notes.append(f'Level {name}: dropped invalid half flag; absent means false.')
        levels[level['id']] = level
    building['levels'] = sorted(levels.values(), key=lambda level: level['elevation'])
    return levels


def _walls(building, levels, notes):
    walls = {}
    items = _items(building, 'walls', notes)
    _piece_meta(items, 'wall', notes)
    for index, wall in enumerate(items):
        name = wall.get('id', index) if isinstance(wall, dict) else index
        reason = None
        if (not isinstance(wall, dict)
                or not isinstance(wall.get('id'), str) or not wall['id']):
            reason = 'invalid wall data'
        elif _lookup(levels, wall.get('level')) is None:
            reason = f"unknown level {wall.get('level')}"
        elif not _point(wall.get('from')) or not _point(wall.get('to')):
            reason = 'invalid endpoints'
        elif wall['from'] == wall['to'] or hypot(
                wall['to'][0] - wall['from'][0], wall['to'][1] - wall['from'][1]) == 0:
            reason = 'zero length'
        elif not _number(wall.get('height')) or wall['height'] <= 0:
            reason = 'invalid height'
        else:
            wall.setdefault('exterior', False)
            wall.setdefault('thickness', 0.5 if wall['exterior'] else 0.33)
            if wall.get('kind') == 'separator':
                wall['thickness'] = 0
            elif not _number(wall['thickness']) or wall['thickness'] <= 0:
                reason = 'invalid thickness'
        if reason:
            notes.append(f'Dropped wall {name}: {reason}.')
        else:
            if 'outside_faces' in wall:
                # Only a saved street house names the faces seen from outside.
                faces = wall['outside_faces']
                if (wall['exterior'] is not True or not isinstance(faces, list)
                        or faces not in (['left'], ['right'], ['left', 'right'], ['right', 'left'])):
                    del wall['outside_faces']
                    notes.append(f'Wall {name}: dropped invalid outside faces.')
            walls[wall['id']] = wall
    building['walls'] = list(walls.values())
    return walls


def _roof(building, notes):
    roof = building.get('roof')
    if roof is None:
        building['roof'] = {'sections': [], 'extensions': []}
        return {}
    if not isinstance(roof, dict):
        building['roof'] = {'sections': [], 'extensions': []}
        notes.append('Dropped invalid roof; expected an object.')
        return {}
    migrating = 'sections' not in roof and 'main' in roof
    if migrating:
        main = roof['main']
        roof['sections'] = ([{
            'id': 'roof-main', 'kind': 'gable',
            'rect': [main.get(k) for k in ('x0', 'y0', 'x1', 'y1')],
            'ridge': main.get('ridge_axis') if main.get('ridge_axis') in ('x', 'y') else 'y',
            'pitch': main.get('pitch'),
            'plate': main.get('plate'), 'overhang': main.get('overhang', 1),
            'pitch_source': 'drawn',
        }] if isinstance(main, dict) else [])
        if not isinstance(main, dict):
            notes.append('Dropped invalid roof main and extensions.')
        # P0 always drew a gable; missing/invalid ridge metadata means y.
        # Gable coordinates and extension geometry stay unchanged.
        openings = building.get('openings', [])
        if isinstance(openings, list):
            for opening in openings:
                if isinstance(opening, dict) and 'gable' in opening:
                    opening['section'] = 'roof-main'

    def pitch_value(value, name, minimum=1):
        if not _number(value) or not minimum <= value <= 24:
            value = max(minimum, min(24, value)) if _number(value) else minimum
            notes.append(f'Roof section {name}: pitch clamped to {value}.')
        return value

    sections = {}
    items = _items(roof, 'sections', notes, 'roof_sections')
    _piece_meta(items, 'roof', notes)
    sides = ('x0', 'x1', 'y0', 'y1')
    for index, section in enumerate(items):
        name = section.get('id', index) if isinstance(section, dict) else index
        rect = section.get('rect') if isinstance(section, dict) else None
        if (not isinstance(section, dict)
                or not isinstance(rect, (list, tuple)) or len(rect) != 4
                or not all(_number(v) for v in rect)
                or rect[0] >= rect[2] or rect[1] >= rect[3]
                or not _number(section.get('plate')) or section['plate'] <= 0
                or section.get('kind') not in ('hip', 'gable', 'shed', 'flat')
                or (section['kind'] in ('hip', 'gable') and section.get('ridge') not in ('x', 'y'))
                or (section['kind'] == 'shed' and section.get('low_side') not in sides)):
            notes.append(f'Dropped roof section {name}: invalid bounds, kind, direction or plate.')
            continue
        from services.twin_model_supports import is_supported
        minimum_pitch = 0 if is_supported(section) else 1
        section['pitch'] = 0 if section['kind'] == 'flat' else pitch_value(section.get('pitch'), name, minimum_pitch)
        if 'ends' in section:
            ends = section.pop('ends')
            closed = {k:v for k,v in ends.items() if isinstance(k, str) and k.isdigit()} if isinstance(ends, dict) and is_supported(section) else {}
            if isinstance(ends, dict) and section['kind'] in ('gable', 'hip'):
                allowed = (f"{section['ridge']}0", f"{section['ridge']}1")
                section['ends'] = {end: style for end, style in ends.items()
                                   if end in allowed and style in ('gable', 'hip', 'clip')}
                for end, style in ends.items():
                    if end in closed: continue
                    if end not in section['ends']:
                        words = {'x0': 'the left end', 'x1': 'the right end',
                                 'y0': 'the front end', 'y1': 'the back end'}.get(end, 'an unknown end')
                        notes.append(f'Roof section {name}: dropped invalid end style on {words}.')
            else:
                if not closed: notes.append(f'Roof section {name}: dropped invalid ends.')
            if closed: section['ends'] = {**section.get('ends', {}), **closed}
        if 'pitches' in section:
            pitches = section.pop('pitches')
            if isinstance(pitches, dict):
                section['pitches'] = {side: (0 if section['kind'] == 'flat'
                                           else pitch_value(value, f'{name}.{side}', minimum_pitch))
                                      for side, value in pitches.items() if side in sides}
                if any(side not in sides for side in pitches):
                    notes.append(f'Roof section {name}: dropped unknown pitch sides.')
            else:
                notes.append(f'Roof section {name}: dropped invalid pitches.')
        from services.twin_house_pieces import gambrel
        try:
            gambrel(section)
        except ValueError as error:
            section.pop('gambrel', None)
            notes.append(f'Roof section {name}: dropped invalid gambrel. {error}')
        overhang = section.get('overhang', 1)
        if not _number(overhang) or not 0 <= overhang <= 4:
            overhang = max(0, min(4, overhang)) if _number(overhang) else 1
            notes.append(f'Roof section {name}: overhang clamped to {overhang}.')
        section['overhang'] = overhang
        if section.get('pitch_source', 'default') not in ('drawn', 'photos', 'elevation', 'person', 'card', 'default'):
            notes.append(f'Roof section {name}: defaulted invalid pitch_source.')
            section['pitch_source'] = 'default'
        section.setdefault('pitch_source', 'default')
        section['rect'] = list(rect)
        from services.twin_model_supports import normalize_support, normalize_host
        normalize_support(section, notes)
        normalize_host(section, building, notes)
        _section_gutters(section, notes)
        sections[section['id']] = section
    extensions = []
    for index, extension in enumerate(_items(roof, 'extensions', notes)):
        if isinstance(extension, dict) and extension.get('kind') == 'awning':
            _gutter_flag(extension, notes)
        if migrating and isinstance(extension, dict):
            extension['section'] = 'roof-main'
        if isinstance(extension, dict) and extension.get('kind') == 'awning':
            # Migration turns even an incomplete old attachment into a located,
            # editable roof ghost. Do not discard it before that conversion.
            extensions.append(extension)
            continue
        section = _lookup(sections, extension.get('section')) if isinstance(extension, dict) else None
        if (isinstance(extension, dict) and section is None and extension.get('state') == 'ghost'
                and extension.get('why') and _point(extension.get('position'))
                and _number(extension.get('pitch')) and 0 < extension['pitch'] <= 24
                and (extension.get('kind') == 'awning'
                     and all(_number(extension.get(k)) for k in ('x0', 'x1', 'depth', 'eave'))
                     and extension['x0'] < extension['x1'] and extension['depth'] > 0
                     or extension.get('kind') == 'shed_continuation' and _number(extension.get('to_x'))
                     and _numeric_fields(extension, ('overhang',)))):
            extensions.append(extension)
            continue
        valid = section is not None
        if valid and extension.get('kind') == 'shed_continuation':
            valid = (all(_number(extension.get(k)) for k in ('to_x', 'pitch'))
                     and extension['to_x'] > section['rect'][2]
                     and _numeric_fields(extension, ('overhang',)))
        elif valid and extension.get('kind') == 'awning':
            valid = (all(_number(extension.get(k)) for k in ('x0', 'x1', 'depth', 'pitch', 'eave'))
                     and extension['x0'] < extension['x1'] and extension['depth'] > 0
                     and _numeric_fields(extension, ('brackets',)))
            if 'wall' in extension and (not isinstance(extension['wall'], str)
                                        or not any(w['id'] == extension['wall'] for w in building['walls'])):
                notes.append(f'Roof extension {index}: dropped invalid or unknown wall reference; kept the awning.')
                del extension['wall']
        else:
            valid = False
        if valid and 0 < extension['pitch'] <= 24:
            extensions.append(extension)
        else:
            notes.append(f'Dropped roof extension {index}: malformed extension.')
    building['roof'] = {'sections': list(sections.values()), 'extensions': extensions}
    if isinstance(roof.get('choices'), list):
        building['roof']['choices'] = deepcopy(_roof_entries(roof, 'choices'))
    if isinstance(roof.get('flags'), list):
        building['roof']['flags'] = deepcopy(_roof_entries(roof, 'flags'))
    return sections


def _opening_error(opening, walls, sections, floor_reference=0):
    if not isinstance(opening, dict):
        return 'invalid opening data'
    width, sill, head = (opening.get(key) for key in ('width', 'sill', 'head'))
    if not all(_number(value) for value in (width, sill, head)):
        return 'width, sill and head must be finite numbers'
    if sill < 0:
        return 'sill must not be negative'
    if width <= 0 or sill >= head:
        return 'width must be positive and sill must be below head'
    if ('wall' in opening) == ('gable' in opening):
        return 'reference exactly one wall or gable'
    if 'wall' in opening:
        wall = _lookup(walls, opening['wall'])
        if wall is None:
            return 'unknown wall'
        at = opening.get('at')
        length = hypot(wall['to'][0] - wall['from'][0],
                       wall['to'][1] - wall['from'][1])
        if not _number(at) or at - width / 2 < -1e-6 or at + width / 2 > length + 1e-6:
            return 'outside the wall span'
        if head + floor_reference > wall['height'] + 1e-6:
            return 'head is above the wall height'
    else:
        if opening['gable'] not in ('front', 'rear'):
            return 'unknown gable (expected front or rear)'
        section = _lookup(sections, opening.get('section'))
        if section is None or section['kind'] not in ('gable', 'hip'):
            return 'unknown gable section'
        end = f"{section['ridge']}{0 if opening['gable'] == 'front' else 1}"
        if section.get('ends', {}).get(end, section['kind']) not in ('gable', 'clip'):
            return 'unknown gable section'
        axis = 1 if section['ridge'] == 'x' else 0
        centre = opening.get('y' if axis else 'x')
        lo, hi = section['rect'][axis], section['rect'][axis + 2]
        if (not all(_number(value) for value in (centre, lo, hi))
                or lo >= hi or centre - width / 2 < lo - 1e-6
                or centre + width / 2 > hi + 1e-6):
            return 'outside the roof gable span'
        if section.get('ends', {}).get(end) == 'clip':
            across = ('y0', 'y1') if axis else ('x0', 'x1')
            pitches = section.get('pitches') or {}
            a, b = (pitches.get(side, section['pitch']) / 12 for side in across)
            rise = (hi - lo) * a * b / (a + b)
            if head > rise * 2 / 3 + 1e-6:
                return 'head is above the clipped gable height'
    return None


def _openings(building, walls, sections, notes):
    openings = []
    for index, opening in enumerate(_items(building, 'openings', notes)):
        if (isinstance(opening, dict) and opening.get('kind') in ('door', 'slider', 'passage')
                and 'sill' not in opening):
            opening['sill'] = 0
            notes.append(f'Opening {index}: defaulted missing sill to 0 feet.')
        reference = 0
        wall = walls.get(opening.get('wall')) if isinstance(opening, dict) else None
        if wall and _number(opening.get('at')):
            from services.twin_floors import opening_reference
            reference = opening_reference(building, wall, opening['at'])[0]
        reason = _opening_error(opening, walls, sections, reference)
        if (reason in ('unknown wall', 'outside the wall span', 'head is above the wall height',
                       'unknown gable (expected front or rear)', 'unknown gable section',
                       'outside the roof gable span', 'head is above the clipped gable height')
                and isinstance(opening, dict) and opening.get('state') == 'ghost'
                and opening.get('why') and _point(opening.get('position'))
                and any(f.get('piece') == opening.get('id')
                        for f in building.get('flags', []) if isinstance(f, dict))):
            # The connected bridge retains located failures for hand repair.
            reason = None
        if (reason in ('unknown gable section', 'outside the roof gable span', 'head is above the clipped gable height')
                and opening.get('state') == 'ghost' and opening.get('why')
                and _point(opening.get('position'))):
            # A replaced roof may leave an opening without a matching end.
            # Keep its located diagnostic for a person to place, not a hole.
            reason = None
        if (reason in ('outside the wall span', 'head is above the wall height')
                and opening.get('state') == 'ghost' and opening.get('why')
                and opening.get('src', {}).get('step') == 'draft'):
            # Draft checks retain readable, referenced failures for hand repair.
            # The generator displays them clamped to their carrier as ghost
            # outlines, excluding them from wall holes and opening frames.
            reason = None
        if reason:
            name = (opening.get('wall', opening.get('gable', index))
                    if isinstance(opening, dict) else index)
            notes.append(f'Dropped opening on {name}: {reason}.')
        else:
            openings.append(opening)
    _piece_meta(openings, 'opening', notes)
    building['openings'] = openings


def _rooms(building, levels, notes):
    rooms = []
    for index, room in enumerate(_items(building, 'rooms', notes)):
        name = room.get('name', index) if isinstance(room, dict) else index
        reason = None
        if not isinstance(room, dict):
            reason = 'invalid room data'
        elif _lookup(levels, room.get('level')) is None:
            reason = f"unknown level {room.get('level')}"
        else:
            polygon = room.get('polygon')
            if (not isinstance(polygon, list) or len(polygon) < 3
                    or not all(_point(point) for point in polygon)):
                reason = 'polygon needs at least three valid points'
        if reason:
            notes.append(f'Dropped room {name}: {reason}.')
        else:
            from services.twin_floors import offset_error
            value = room.get('floor_offset_ft', 0)
            if offset_error(value):
                notes.append(f'Room {name}: defaulted invalid floor_offset_ft to 0.')
                value = 0
            room['floor_offset_ft'] = value
            _room_flat_ceiling(room, notes)
            rooms.append(room)
    _piece_meta(rooms, 'room', notes)
    building['rooms'] = rooms


def _room_flat_ceiling(room, notes, kind='Room'):
    """Keep the default implicit on room and porch records."""
    if 'porch_beam' in room:
        value = room['porch_beam']
        if value is not False or kind != 'Porch' and room.get('kind') != 'porch':
            if type(value) is not bool:
                notes.append(f"{kind} {room.get('id')}: dropped invalid porch_beam.")
            room.pop('porch_beam', None)
    if 'flat_ceiling' not in room:
        return
    value = room['flat_ceiling']
    if type(value) is not bool:
        notes.append(f"{kind} {room.get('name') or room.get('id')}: dropped invalid flat_ceiling.")
    if value is not False:
        room.pop('flat_ceiling')


def _item_slots(building, notes):
    """Shared load repair for connected items and their flat drawing records."""
    from services.twin_surface_kinds import ITEM_PARTS, clean_slots
    for collection, kind in (('openings', 'opening'), ('porches', 'porch'),
                             ('porches_detail', 'porch'), ('stairs', 'stair'),
                             ('fixtures', 'fixture'), ('items', 'fixture')):
        pieces = building.get(collection, [])
        for piece in pieces if isinstance(pieces, list) else []:
            if not isinstance(piece, dict):
                continue
            if 'materials' not in piece or (kind == 'fixture' and 'rect' not in piece):
                continue
            # The beam renderer reads trim from the flat porch drawing record.
            allowed = ITEM_PARTS[kind] + ('trim',) if collection == 'porches' else ITEM_PARTS[kind]
            value = clean_slots(piece['materials'], allowed, notes,
                                piece.get('name') or piece.get('kind') or kind)
            if value:
                piece['materials'] = value
            else:
                piece.pop('materials', None)


def _details(building, levels, notes):
    def porch_detail(porch):
        if (not isinstance(porch, dict) or not _polygon(porch.get('polygon'))
                or not _numeric_fields(porch, ('floor',))):
            notes.append('Dropped porch: invalid polygon or floor.')
            return None
        else:
            porch.setdefault('floor', 0)
            _room_flat_ceiling(porch, notes, 'Porch')
            _gutter_flag(porch, notes)
            from services import twin_porches
            # Legacy flat porches keep their exact shape; absence means posts.
            if 'foundation' in porch:
                twin_porches.normalize_foundation(porch, notes)
            columns = []
            for index, column in enumerate(_items(porch, 'columns', notes)):
                if (isinstance(column, dict) and _point(column.get('at'))
                        and _number(column.get('size')) and column['size'] > 0):
                    if 'id' in column and (not isinstance(column['id'], str)
                            or not column['id'].startswith('post:') or len(column['id']) > 120):
                        column.pop('id')
                        notes.append(f'Stripped invalid id from porch column {index}.')
                    columns.append(column)
                else:
                    notes.append(f'Dropped porch column {index}: invalid at or size.')
            porch['columns'] = columns
            if 'screened' in porch and type(porch['screened']) is not bool:
                del porch['screened']
            return porch

    if building.get('porch') is not None:
        building['porch'] = porch_detail(building['porch'])
    if 'porches' in building:
        porches = [p for item in _items(building, 'porches', notes)
                   if (p := porch_detail(item)) is not None]
        _piece_meta(porches, 'porch', notes)
        building['porches'] = porches
    for name in ('stairs', 'fixtures', 'lights'):
        valid_items = []
        for index, item in enumerate(_items(building, name, notes)):
            valid = isinstance(item, dict)
            if valid and name == 'stairs':
                if 'path' in item:
                    from services.twin_stairs import stair_path_shape_problem
                    path = item['path']
                    if path is None:
                        item.pop('path')
                    elif stair_path_shape_problem(path):
                        item.pop('path')
                        notes.append(f'Dropped invalid stair path on {item.get("id", index)}; expected 3 to 5 points with 90 degree turns.')
                    else:
                        item['from'], item['to'] = list(path[0]), list(path[-1])
                        if len(path) == 2:
                            item.pop('path')
                if 'railing' in item:
                    from services.twin_stairs import stair_railing
                    try:
                        item['railing'] = stair_railing(item['railing'])
                    except ValueError:
                        item.pop('railing')
                        notes.append(f'Dropped invalid stair railing on {item.get("id", index)}; expected look and sides.')
                if 'opening' in item and item['opening'] not in ('full', 'headroom'):
                    item.pop('opening')
                    notes.append(f'Dropped invalid stair opening on {item.get("id", index)}; expected full or headroom.')
                if item.get('opening') == 'full':
                    item.pop('opening')
                if 'ceiling' in item and item['ceiling'] not in ('flat', 'sloped'):
                    item.pop('ceiling')
                    notes.append(f'Dropped invalid stair ceiling on {item.get("id", index)}; expected flat or sloped.')
                if item.get('path') and item.get('ceiling') == 'sloped':
                    item.pop('ceiling')
                    notes.append(f'Dropped sloped stair ceiling on {item.get("id", index)}; sloped stair ceilings work on straight stairs only.')
                valid = (_point(item.get('from')) and _point(item.get('to'))
                         and all(_number(item.get(k)) and item[k] > 0 for k in ('width', 'risers'))
                         and _number(item.get('rise_to'))
                         and _lookup(levels, item.get('level')) is not None)
                if valid:
                    valid = (item.get('style', 'solid') in ('solid', 'closed', 'open')
                             and item.get('rail', 'none') in ('none', 'left', 'right', 'both'))
            elif valid and name == 'lights':
                valid = _point(item.get('at')) and _lookup(levels, item.get('level')) is not None
            elif valid and name == 'fixtures' and 'rect' not in item:
                valid = (_point(item.get('at')) and _lookup(levels, item.get('level')) is not None
                         and isinstance(item.get('kind'), str)
                         and item.get('surface') in ('ceiling', 'wall', 'floor')
                         and ('wall' not in item or isinstance(item['wall'], str)))
            elif valid:
                rect = item.get('rect')
                valid = (isinstance(rect, (list, tuple)) and len(rect) == 4
                         and all(_number(v) for v in rect)
                         and _lookup(levels, item.get('level')) is not None
                         and _numeric_fields(item, ('height', 'z0')))
            if valid:
                valid_items.append(item)
            else:
                notes.append(f'Dropped {name} entry {index}: invalid coordinates, dimensions or level.')
        if name == 'stairs':
            _piece_meta(valid_items, 'stair', notes)
        building[name] = valid_items


def _surface_slots(building, notes):
    """Clean overrides only; never materialize defaults on an untouched surface."""
    from services.twin_library import normalize_material_slot
    from services.twin_surface_kinds import clean_slots

    def ref(owner, key):
        if key not in owner:
            return
        try:
            # These fields predate the Library and may name procedural assets.
            value = normalize_material_slot(owner[key], validate_id=False)
        except ValueError:
            value = None
            notes.append(f'Reset invalid {key} material on {owner.get("id", "surface")}.')
        if value is None:
            owner.pop(key)
        else:
            owner[key] = value

    for owner in [building, *building.get('levels', [])]:
        if 'materials' in owner:
            has_split = isinstance(owner['materials'], dict) and 'cladding_split' in owner['materials']
            split = owner['materials'].pop('cladding_split') if has_split else None
            owner['materials'] = clean_slots(owner['materials'], None, notes, owner.get('id', 'House'), validate_id=False)
            if has_split:
                owner['materials']['cladding_split'] = split
    for wall in building.get('walls', []):
        if 'faces' in wall:
            faces = clean_slots(wall['faces'], ('left', 'right'), notes, wall.get('id', 'Wall'), validate_id=False)
            if faces:
                wall['faces'] = faces
            else:
                wall.pop('faces')
    for room in building.get('rooms', []):
        for key in ('floor_material', 'ceiling_material', 'wall_material'):
            ref(room, key)
    for roof in [*building.get('roofs', []), *building.get('dormers', []),
                 *building.get('roof', {}).get('sections', [])]:
        ref(roof, 'material')
        if 'materials' in roof:
            roof['materials'] = clean_slots(roof['materials'], None, notes, roof.get('id', 'Roof'))
            if not roof['materials']:
                roof.pop('materials')
        if 'plane_materials' not in roof:
            continue
        values = roof['plane_materials']
        # Flat sections retain the whole area's map, including edges belonging
        # to other sections. Bounds are checked on the authored area model.
        count = len(roof['edges']) if isinstance(roof.get('edges'), list) else None
        valid = {}
        if isinstance(values, dict):
            for key, value in values.items():
                if (isinstance(key, str) and key.isascii() and key.isdecimal()
                        and str(int(key)) == key and (count is None or int(key) < count)):
                    valid[key] = value
                else:
                    notes.append(f'Reset invalid roof plane edge {key}.')
        else:
            notes.append('Reset invalid roof plane materials; expected an object.')
        valid = clean_slots(valid, None, notes, roof.get('id', 'Roof'))
        if valid:
            roof['plane_materials'] = valid
        else:
            roof.pop('plane_materials')


def _bed_plants(bed, notes):
    """Recover optional scatter settings without losing a usable bed outline."""
    if 'plants' not in bed:
        return
    plants = bed['plants']
    if (not isinstance(plants, dict) or not isinstance(plants.get('mix'), str)
            or not re.fullmatch(r'mix-[A-Za-z0-9_-]+', plants['mix'])):
        bed.pop('plants')
        notes.append('Dropped bed plants: choose a valid planting mix.')
        return

    def seed(value):
        return type(value) is int and 0 <= value <= 2147483647

    def finite(value):
        try:
            return _number(value) and isfinite(value)
        except OverflowError:
            return False

    def point(value):
        return _point(value) and all(finite(v) for v in value)

    clean = {'mix': plants['mix'], 'seed': plants.get('seed', 1)}
    if not seed(clean['seed']):
        clean['seed'] = 1
        notes.append('Reset bed plants seed: use a whole number from 0 to 2147483647.')

    if 'fill' in plants and plants['fill'] is not None:
        if finite(plants['fill']) and .1 <= plants['fill'] <= 1:
            clean['fill'] = plants['fill']
        else:
            notes.append('Choose bed fill from 10 to 100 percent.')

    def hole(value):
        return (isinstance(value, list) and len(value) == 3 and all(finite(v) for v in value)
                and 0.1 <= value[2] <= 20)

    def pin(value):
        return (isinstance(value, dict) and isinstance(value.get('row'), str) and bool(value['row'])
                and point(value.get('at')) and isinstance(value.get('size'), list) and len(value['size']) == 3
                and all(finite(v) and 0.2 <= v <= 60 for v in value['size'])
                and finite(value.get('rotation')) and seed(value.get('seed'))
                and ('from' not in value or hole(value['from'])))

    for key, valid in (('holes', hole), ('pins', pin)):
        if key not in plants:
            continue
        entries = plants[key]
        if not isinstance(entries, list):
            clean[key] = []
            notes.append(f'Dropped bed plants {key}: expected a list.')
            continue
        kept = [entry for entry in entries if valid(entry)]
        if len(kept) != len(entries):
            notes.append(f'Dropped invalid bed plants {key}.')
        if key == 'pins':
            kept = [
                {
                    **{field: entry[field] for field in ('row', 'at', 'size', 'rotation', 'seed')},
                    **({'from': list(entry['from'])} if 'from' in entry else {}),
                }
                for entry in kept
            ]
        clean[key] = kept
    bed['plants'] = clean


def _site(site, notes):
    from services import twin_terrain
    if 'fireplaces' in site:
        from services import twin_yard_fireplaces as fires
        from copy import deepcopy
        kept = []
        seen = set()
        records = site['fireplaces'] if isinstance(site['fireplaces'], list) else []
        reserved = {r['id'] for r in records if isinstance(r, dict) and isinstance(r.get('id'), str)}
        serial = 0
        for raw in records:
            if not isinstance(raw, dict):
                continue
            value = {k: deepcopy(v) for k, v in raw.items() if k in (*fires.FIELDS, 'id')}
            if 'id' not in value:
                while f'yard_fire:{serial}' in reserved or f'yard_fire:{serial}' in seen:
                    serial += 1
                value['id'] = f'yard_fire:{serial}'
            error = fires.SETTINGS if any(k in raw for k in ('surround_ft', 'placement')) else fires.record_error(value)
            if error or value['id'] in seen:
                notes.append('Dropped outdoor fireplace: ' + (error or 'duplicate id.'))
                continue
            seen.add(value['id'])
            kept.append({**{k:v for k,v in raw.items() if k not in (*fires.FIELDS,'id')}, **value})
        site['fireplaces'] = kept
    if site.get('lot') is not None and not _polygon(site['lot']):
        site['lot'] = None
        notes.append('Dropped site lot: invalid polygon.')
    pool = site.get('pool')
    if pool is not None and (not isinstance(pool, dict) or not _polygon(pool.get('polygon'))
                             or not _numeric_fields(pool, ('depth', 'coping', 'elevation'))):
        site['pool'] = None
        notes.append('Dropped site pool: invalid polygon or dimensions.')
    from services import twin_site_shapes

    def slots(name, piece):
        # A material the Library no longer has resets that feature to its default look;
        # the feature itself is kept.
        if isinstance(piece, dict) and 'materials' in piece:
            if name in ('pool', 'spa', 'ledge', 'steps'):
                from services.twin_surface_kinds import clean_slots
                piece['materials'] = clean_slots(piece['materials'], twin_site_shapes.SLOTS[name], notes,
                                                f'Reset {name} materials')
            else:
                try:
                    piece['materials'] = twin_site_shapes.material_slots(name, piece['materials'])
                except ValueError:
                    piece['materials'] = {}
                    notes.append(f'Reset {name} materials: unknown Library material.')
            if not piece['materials']:
                piece.pop('materials')
        for edge in piece.get('edges', []) if isinstance(piece, dict) and name == 'terraces' and isinstance(piece.get('edges'), list) else []:
            if not isinstance(edge, dict):
                continue
            for kind, allowed in (('wall', {'face', 'cap'}), ('stair', {'riser', 'tread'})):
                value = edge.get(kind)
                if not isinstance(value, dict):
                    continue
                for owner, keys in ((value, allowed), (value.get('rail'), {'rail'})):
                    if isinstance(owner, dict) and 'materials' in owner:
                        from services.twin_library import material_slot_error
                        refs = owner['materials']
                        if not isinstance(refs, dict) or set(refs) - keys or any(material_slot_error(v) for v in refs.values()):
                            owner.pop('materials')
                            notes.append(f'Reset retaining {kind} materials: unknown Library material.')
    slots('pool', site.get('pool'))
    pool = site.get('pool')
    if isinstance(pool, dict) and 'features' in pool:
        values, kept, seen = pool['features'], [], set()
        if not isinstance(values, list):
            notes.append('Dropped pool features: expected a list.')
            values = []
        for value in values:
            try:
                # Missing Library assets reset only their slots, like other yard shapes.
                if isinstance(value, dict) and value.get('kind') in ('spa', 'ledge', 'steps'):
                    slots(value['kind'], value)
                feature = twin_site_shapes.pool_feature(pool, value)
                if len(kept) >= 12 or feature['id'] in seen:
                    raise ValueError('At most 12 features with unique ids.')
                kept.append(feature)
                seen.add(feature['id'])
            except ValueError as exc:
                notes.append(f'Dropped pool feature: {exc}')
        pool['features'] = kept
    for name in ('fire_pit', 'fence'):
        value = site.get(name)
        kept = []
        for piece in value if isinstance(value, list) else [value] if value is not None else []:
            slots(name, piece)
            try:
                if not isinstance(piece, dict) or not _numeric_fields(piece, ('elevation',)):
                    raise ValueError('invalid ground feature')
                if name == 'fire_pit':
                    twin_site_shapes.fire_properties(piece)
                    piece.setdefault('shape', 'round')
                    if piece['shape'] == 'round':
                        piece.setdefault('radius', 2)
                        # Preserve the old read contract: a legacy positive
                        # radius is not dropped when an unrelated edit normalizes.
                        if not _point(piece.get('at')) or not _number(piece['radius']) or piece['radius'] <= 0:
                            raise ValueError('invalid round pit')
                # Legacy fence heights remain readable. New drawings/edits use 2..10.
                if name != 'fire_pit' or piece['shape'] != 'round':
                    twin_site_shapes.validate(name, piece, legacy_height=name == 'fence')
                kept.append(piece)
            except ValueError:
                notes.append(f'Dropped site {name}: invalid outline or dimensions.')
        site[name] = kept if isinstance(value, list) else kept[0] if kept else None
    for name in ('beds', 'planting', 'furniture', 'edges', 'hardscape', 'terraces', 'yard_rooms', 'mow_zones'):
        kept = []
        for index, item in enumerate(_items(site, name, notes)):
            valid = isinstance(item, dict)
            if valid and (name in twin_site_shapes.SLOTS or name == 'terraces'):
                slots(name, item)
            if valid and name in ('yard_rooms', 'mow_zones'):
                try:
                    twin_site_shapes.validate(name, item)
                except ValueError:
                    valid = False
            elif valid and name == 'terraces':
                valid = twin_terrain.pad_error(item) is None
            elif valid and name in ('beds', 'hardscape'):
                if name == 'hardscape' and item.get('kind') == 'path':
                    from services import twin_site_shapes
                    try:
                        twin_site_shapes.validate(name, item)
                    except ValueError:
                        valid = False
                else:
                    valid = _polygon(item.get('polygon')) and _numeric_fields(item, ('height', 'elevation'))
                if valid and name == 'beds':
                    _bed_plants(item, notes)
            elif valid and name == 'edges':
                points = item.get('polygon', item.get('points', item.get('polyline')))
                valid = (isinstance(points, list) and len(points) >= (3 if 'polygon' in item else 2) and all(_point(p) for p in points)
                         and _numeric_fields(item, ('elevation',)))
            elif valid:
                valid = (_point(item.get('at'))
                         and _numeric_fields(item, ('height', 'rotation', 'scale', 'elevation', 'seed')))
            if valid:
                kept.append(item)
            else:
                label = item.get('id', index) if isinstance(item, dict) else index
                notes.append(f'Dropped {name} entry {label}: invalid coordinates or dimensions.')
        site[name] = kept
    # Optional: do not add an empty field to older plans. Never truncate marks:
    # add_grade_mark owns the cap refusal, rather than _items' read-time cap.
    if 'grade_marks' in site:
        from services.twin_grade_marks import grade_mark_error
        marks = site['grade_marks']
        kept_marks = []
        if not isinstance(marks, list):
            notes.append('Dropped invalid elevation points and lines list.')
        else:
            for mark in marks:
                if error := grade_mark_error(mark):
                    notes.append('Dropped elevation point or line: ' + error)
                else:
                    kept_marks.append(mark)
            if len(kept_marks) > 60:
                notes.append('A lot can have at most 60 elevation points and lines. Remove extra marks before adding more.')
        site['grade_marks'] = kept_marks
        _piece_meta(kept_marks, 'mark', notes)
    pieces = [item for name in ('pool', 'fire_pit', 'fence')
              if isinstance((item := site.get(name)), dict)]
    pieces.extend(item for name in ('fire_pit', 'fence') if isinstance(site.get(name), list) for item in site[name])
    pieces.extend(item for name in ('beds', 'planting', 'furniture', 'edges', 'hardscape', 'terraces', 'yard_rooms', 'mow_zones')
                  for item in site[name])
    _piece_meta(pieces, 'site', notes)
    kept = []
    seen = set()
    for item in _items(site, 'devices', notes):
        try:
            twin_site_shapes.yard_device_point(site, item)
            if not isinstance(item.get('device'), str) or not item['device'].strip() or item['device'] in seen:
                raise ValueError('Choose a device once.')
            item.setdefault('id', 'device:' + item['device'])
            seen.add(item['device'])
            kept.append(item)
        except (ValueError, TypeError, KeyError):
            notes.append('Dropped site device: invalid yard room placement.')
    site['devices'] = kept


def normalize(raw: dict) -> tuple[dict, list[str]]:
    """Copy a plan, default optional lists, and drop invalid geometry with notes.

    Caps retain the first entries, with one aggregate note per truncated list.
    Gable coordinates use plan x. Wall openings measure sill and head from the
    inside room's floor (the higher floor for an interior opening).
    Connected-model extras (joints, footprints, faces, hosts, materials,
    proposals and flags) remain on the copied records without filtering.
    """
    raw = deepcopy(raw)
    if not isinstance(raw, dict) or raw.get('units') != 'ft':
        raise ValueError('Twin plan units must be ft.')
    from services import twin_objects
    twin_objects.validate_plan_model_materials(raw)
    twin_objects.validate_plan_mowers(raw)
    notes = []
    buildings = []
    for index, building in enumerate(_items(raw, 'buildings', notes)):
        if not isinstance(building, dict):
            notes.append(f'Dropped building {index}: invalid building data.')
            continue
        levels = _levels(building, notes)
        if not levels:
            notes.append(f"Dropped building {building.get('id', index)}: no valid levels.")
            continue
        if 'position' in building and not _point(building['position']):
            building['position'] = [0, 0]
            notes.append(f"Building {building.get('id', index)}: defaulted invalid position to [0, 0].")
        building.setdefault('position', [0, 0])
        rotation = building.get('rotation', 0)
        if not _number(rotation):
            rotation = 0
            notes.append(f"Building {building.get('id', index)}: defaulted invalid rotation to 0.")
        rotation %= 360
        # Tiny negative floats can round up to 360 during modulo.
        building['rotation'] = 0 if rotation == 360 else rotation
        base = building.get('base', 0)
        if not _number(base) or not -50 <= base <= 50:
            base = 0
            notes.append(f"Building {building.get('id', index)}: defaulted invalid base to 0.")
        building['base'] = base
        from services import twin_terrain
        twin_terrain.normalize_foundation(building, notes)
        if 'materials' in building:
            from services.twin_surface_kinds import clean_slots
            building['materials'] = clean_slots(building['materials'], None, notes,
                                                building.get('name') or 'House')
        walls = _walls(building, levels, notes)
        sections = _roof(building, notes)
        if any(e.get('kind') in ('awning', 'shed_continuation') for e in building['roof']['extensions']):
            from services.twin_awning_migration import migrate_awnings
            migrated, migration_notes = migrate_awnings({'materials': raw.get('materials', {}), 'buildings': [building]})
            building = migrated['buildings'][0]
            notes.extend(migration_notes)
            sections = _roof(building, notes)
        _rooms(building, levels, notes)
        _openings(building, walls, sections, notes)
        from services.twin_house_pieces import validate_building
        validate_building(building)
        _details(building, levels, notes)
        _item_slots(building, notes)
        _surface_slots(building, notes)
        buildings.append(building)
    site = raw.get('site')
    if 'site' in raw and not isinstance(site, dict):
        notes.append('Coerced invalid site to an empty object.')
    site = site if isinstance(site, dict) else {}
    _site(site, notes)
    from services import twin_terrain
    twin_terrain.validate_reads(buildings, site, notes)
    if not buildings and not _polygon(site.get('lot')):
        raise ValueError('Twin plan must contain at least one usable building.')
    site.setdefault('fence', None)
    site['compose_overrides'] = _compose_overrides(site.get('compose_overrides'), notes)
    materials = raw.get('materials', {})
    if not isinstance(materials, dict):
        notes.append('Coerced invalid materials to an empty object.')
        materials = {}
    from services.twin_surface_kinds import clean_slots
    materials = clean_slots(materials, None, notes, 'House', validate_id=False)
    return {'schema': SCHEMA, 'units': 'ft', 'materials': materials,
            'buildings': buildings, 'site': site}, notes


def _compose_overrides(value, notes):
    if value is None:
        return {'removed': [], 'moved': {}}
    if not isinstance(value, dict):
        notes.append('Coerced invalid compose_overrides to an empty object.')
        return {'removed': [], 'moved': {}}
    removed, moved = value.get('removed', []), value.get('moved', {})
    valid_removed = []
    if isinstance(removed, list):
        for item_id in removed:
            if isinstance(item_id, str) and item_id not in valid_removed:
                valid_removed.append(item_id)
    valid_moved = {key: list(at) for key, at in moved.items()
                   if isinstance(key, str) and _point(at)} if isinstance(moved, dict) else {}
    if removed != valid_removed or moved != valid_moved:
        notes.append('Dropped invalid or duplicate compose_overrides entries.')
    result = {'removed': valid_removed, 'moved': valid_moved}
    properties = value.get('properties', {})
    if isinstance(properties, dict):
        from services import twin_objects
        valid = {}
        for item_id, changes in properties.items():
            if not isinstance(item_id, str) or not isinstance(changes, dict):
                continue
            clean = {key: deepcopy(entry) for key, entry in changes.items() if key != 'model_materials'}
            if 'model_materials' in changes:
                try:
                    twin_objects.validate_model_materials_shape(changes['model_materials'])
                    clean['model_materials'] = deepcopy(changes['model_materials'])
                except ValueError:
                    notes.append('Dropped invalid composed model part materials.')
            try:
                candidate = {'object_kind': 'plant'}
                other = {key: entry for key, entry in clean.items() if key != 'model_materials'}
                # Species edits retain their fallback preset when compose runs again.
                # It is derived metadata, not a separately editable object field.
                if 'species' in other and 'preset' in other:
                    from services import twin_library
                    kit = twin_library.kit('modern_farmhouse')
                    if other.pop('preset') not in kit['shrubs'] + kit['backdrop_trees'] + kit['specimen_trees']:
                        raise ValueError('Choose a plant base preset from the library.')
                if other:
                    twin_objects.update(candidate, other, 'planting')
                if clean:
                    valid[item_id] = clean
            except ValueError:
                notes.append('Dropped invalid composed object properties.')
        if valid:
            result['properties'] = deepcopy(valid)
    return result


def record_compose_overrides(before: dict, after: dict, *, _inplace=False) -> dict:
    """Copy an edit and remember removed and repositioned compose items.

    Existing overrides from either snapshot survive subsequent edits. Geometry
    without an ``at`` (beds and edges) supports deletion, but not translation.
    """
    if (not isinstance(before, dict) or not isinstance(after, dict)
            or not isinstance(before.get('site', {}), dict)
            or not isinstance(after.get('site', {}), dict)):
        return after
    if any(not isinstance(plan.get('site', {}).get(name, []), list)
           for plan in (before, after) for name in ('planting', 'beds', 'edges')):
        return after
    # Atomic batches already own an isolated working model.
    result = after if _inplace else deepcopy(after)
    site = result.setdefault('site', {})
    overrides = _compose_overrides(before.get('site', {}).get('compose_overrides'), [])
    latest = _compose_overrides(site.get('compose_overrides'), [])
    for item_id in latest['removed']:
        if item_id not in overrides['removed']:
            overrides['removed'].append(item_id)
    overrides['moved'].update(latest['moved'])
    if latest.get('properties'):
        overrides.setdefault('properties', {}).update(deepcopy(latest['properties']))

    def composed(plan):
        return {item['id']: item for name in ('beds', 'planting', 'edges')
                for item in plan.get('site', {}).get(name, [])
                if isinstance(item, dict) and item.get('by') == 'compose'
                and isinstance(item.get('id'), str)}

    old, new = composed(before), composed(result)
    for item_id, item in old.items():
        if item_id not in new:
            if item_id not in overrides['removed']:
                overrides['removed'].append(item_id)
            overrides['moved'].pop(item_id, None)
        elif _point(new[item_id].get('at')) and new[item_id]['at'] != item.get('at'):
            overrides['moved'][item_id] = list(new[item_id]['at'])
    from services import twin_objects
    property_names = set(twin_objects.SCHEMA['common']) | {'object_kind'}
    property_names.update(key for values in twin_objects.SCHEMA['kinds'].values() for key in values)
    property_names.add('species')
    for item_id in old.keys() & new.keys():
        changes = {key: deepcopy(new[item_id][key]) for key in property_names
                   if key in new[item_id] and new[item_id][key] != old[item_id].get(key)}
        if 'species' in changes and 'preset' in new[item_id]:
            changes['preset'] = new[item_id]['preset']
        if changes:
            overrides.setdefault('properties', {}).setdefault(item_id, {}).update(changes)
    site['compose_overrides'] = overrides
    return result


DIRECTOR_LISTS = ('planting', 'beds', 'edges', 'furniture')


class DirectorUnsafe(ValueError):
    """The exact storage candidate could alter existing work."""


def director_piece_ids(plan):
    ids = set()
    def visit(value):
        if isinstance(value, dict):
            if isinstance(value.get('id'), str):
                ids.add(value['id'])
            for key, child in value.items():
                if key not in ('materials', 'read_geometry', 'compose_overrides'):
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(plan)
    return ids


def _director_removal(piece):
    for key, value in piece.items():
        key = str(key).lower().lstrip('_')
        if key in ('remove', 'delete', 'deleted', 'removed', 'removal') and value:
            return True
        if key in ('op', 'action', 'status', 'state') and isinstance(value, str):
            if value.lower() in ('remove', 'delete', 'deleted', 'removed', 'ghost', 'proposal'):
                return True
    return False


def overlay_director(plan: dict, revised: dict) -> tuple[dict, list[str]]:
    """Only append candidates; every existing site value is immutable."""
    merged, notes = deepcopy(plan), []
    site = revised.get('site')
    if not isinstance(site, dict):
        notes.append('Kept the site unchanged; no site additions were supplied.')
    else:
        if any(key not in site for key in plan['site']):
            notes.append('Kept omitted site values unchanged.')
        reserved = director_piece_ids(plan)
        for key, value in site.items():
            old = plan['site'].get(key)
            if key not in DIRECTOR_LISTS:
                if value != old:
                    label = {'yard_rooms': 'yard rooms', 'mow_zones': 'mowing zones', 'devices': 'yard devices',
                             'compose_overrides': 'saved yard edits'}.get(key, str(key).replace('_', ' '))
                    if isinstance(old, list) and (value is None or value == []
                            or isinstance(value, dict) and _director_removal(value)):
                        notes.append(f'The art director suggested removing {len(old)} {label}; nothing was changed.')
                    else:
                        count = len(value) if isinstance(value, list) else 1
                        notes.append(f'The art director suggested {count} changes to {label}; nothing was changed.')
                continue
            changed, removed = set(), set()
            anonymous_removals = 0
            if value is None or value == []:
                removed.update(p.get('id') for p in old or [] if isinstance(p, dict))
            elif not isinstance(value, list):
                if isinstance(value, dict) and _director_removal(value):
                    removed.update(p.get('id') for p in old or [] if isinstance(p, dict))
                else:
                    notes.append(f'Refused {key} additions: use a list of pieces.')
            else:
                for entry in value:
                    if not isinstance(entry, dict):
                        notes.append(f'Refused a {key} addition: use a piece object.')
                        continue
                    item_id = entry.get('id')
                    if _director_removal(entry):
                        if isinstance(item_id, str):
                            removed.add(item_id)
                        else:
                            anonymous_removals += 1
                    elif isinstance(item_id, str) and item_id in reserved:
                        changed.add(item_id)
                    else:
                        merged['site'].setdefault(key, []).append(deepcopy(entry))
            changed -= removed
            if changed or removed or anonymous_removals:
                singular, plural = {'planting': ('plant', 'plants'), 'beds': ('bed', 'beds'),
                                    'edges': ('edge planting', 'edge plantings'),
                                    'furniture': ('furnishing', 'furnishings')}[key]
                parts = []
                if changed:
                    parts.append(f'changing {len(changed)} {singular if len(changed) == 1 else plural}')
                if removed or anonymous_removals:
                    count = len(removed) + anonymous_removals
                    parts.append(f'removing {count}' + (f' {singular if count == 1 else plural}' if not changed else ''))
                notes.append('The art director suggested ' + ' and '.join(parts) + '; nothing was changed.')
    materials = revised.get('materials')
    if isinstance(materials, dict):
        for role, value in materials.items():
            if value is None or value == []:
                if isinstance(merged.get('materials'), dict):
                    merged['materials'].pop(role, None)
            else:
                merged.setdefault('materials', {})[role] = deepcopy(value)
    else:
        notes.append('Kept materials unchanged; no material changes were supplied.')
    return merged, notes


def assert_director_preserved(before: dict, after: dict, *, stored=True):
    """Compare exact JSON values, including numeric types, order and metadata."""
    import json
    if not isinstance(after, dict) or set(after) - {'materials'} != set(before) - {'materials'}:
        raise DirectorUnsafe('The art director could not keep every existing piece unchanged. Nothing was saved.')
    def same(a, b):
        return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)
    for key, value in before.items():
        if key == 'materials' or not stored and key not in ('site', 'buildings'):
            continue
        if key != 'site':
            valid = key in after and same(value, after[key])
        else:
            site = after.get('site', {})
            valid = isinstance(site, dict) and all(name in site and (
                isinstance(site[name], list) and same(old, site[name][:len(old)])
                if name in DIRECTOR_LISTS else same(old, site[name])) for name, old in value.items())
            if valid:
                valid = all(name in value or name in DIRECTOR_LISTS for name in site)
        if not valid:
            raise DirectorUnsafe('The art director could not keep every existing piece unchanged. Nothing was saved.')


def normalize_director(plan: dict, before: dict) -> tuple[dict, list[str]]:
    """Legacy flat-plan helper; connected director publication bypasses this."""
    import json
    notes = []
    for _ in range(8):
        normalized, problems = normalize(plan)
        notes.extend(problems)
        # The connected store checks and grafts raw records in update_model.
        if json.dumps(normalized, sort_keys=True, allow_nan=False) == json.dumps(plan, sort_keys=True, allow_nan=False):
            return normalized, list(dict.fromkeys(notes))
        plan = normalized
    raise DirectorUnsafe('The art director could not produce a stable plan. Nothing was saved.')


def merge_director(plan: dict, revised: dict) -> tuple[dict, list[str]]:
    merged, notes = overlay_director(plan, revised)
    normalized, problems = normalize_director(merged, plan)
    assert_director_preserved(plan, normalized, stored=False)
    return normalized, notes + problems


def diff_paths(a: dict, b: dict) -> list[str]:
    """Return changed leaves using stable list identities and numeric values."""
    missing = object()
    paths = set()

    def indexed(items):
        result = {}
        for index, item in enumerate(items):
            field = next((k for k in ('id', 'name') if isinstance(item, dict) and k in item), None)
            key = f'{field}={item[field]}' if field else str(index)
            result[key] = item
        return result

    def walk(left, right, path):
        if isinstance(left, dict) and isinstance(right, dict):
            for key in left.keys() | right.keys():
                walk(left.get(key, missing), right.get(key, missing),
                     f'{path}.{key}' if path else key)
        elif isinstance(left, list) and isinstance(right, list):
            if path.endswith('.columns'):
                # Ids are optional metadata. Match surviving columns across
                # the first mint and deletion without reporting shifted rows.
                old, new = list(enumerate(left)), list(enumerate(right))
                clean = lambda c: {k:v for k,v in c.items() if k != 'id'} if isinstance(c, dict) else c
                def pair(i, item, match):
                    old.remove((i,item)); new.remove(match)
                    key = f"id={item['id']}" if isinstance(item, dict) and item.get('id') else str(i)
                    walk(clean(item), clean(match[1]), f'{path}[{key}]')
                # Reserve every identified survivor before content can consume it.
                for i,item in list(old):
                    match = next(((j,c) for j,c in new if isinstance(item,dict) and isinstance(c,dict)
                                  and item.get('id') and item.get('id') == c.get('id')), None)
                    if match is not None:
                        pair(i,item,match)
                for i,item in list(old):
                    if isinstance(item,dict) and item.get('id'):
                        continue
                    match = next(((j,c) for j,c in new if clean(item) == clean(c)), None)
                    if match is not None:
                        pair(i,item,match)
                # A changed survivor has the same index before the first mint.
                if len(old) == len(new) and all(not isinstance(item,dict) or not item.get('id') for _,item in old):
                    for (i,item), (_,other) in zip(old,new):
                        walk(clean(item), clean(other), f'{path}[{i}]')
                else:
                    for rows, removed in ((old, True), (new, False)):
                        for i,item in rows:
                            key = f"id={item['id']}" if isinstance(item, dict) and item.get('id') else str(i)
                            walk(item if removed else missing, missing if removed else item, f'{path}[{key}]')
                return
            old, new = indexed(left), indexed(right)
            for key in old.keys() | new.keys():
                walk(old.get(key, missing), new.get(key, missing), f'{path}[{key}]')
        elif not (_number(left) and _number(right) and left == right):
            if type(left) is not type(right) or left != right:
                paths.add(path)

    walk(a, b, '')
    return sorted(paths)
