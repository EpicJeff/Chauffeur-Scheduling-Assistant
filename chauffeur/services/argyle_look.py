"""Personal Argyle looks and immutable, validated still sets."""
import base64
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
from PIL import Image
from services import storage, deletion

CATALOGUE = json.loads((Path(__file__).resolve().parents[1] / 'static/argyle_parts.json').read_text(encoding='utf-8'))
DEFAULT = CATALOGUE['default']
GROUPS = {'finish': 'finishes', 'eyes': 'eyes', 'hat': 'hats', 'glasses': 'glasses', 'scarf': 'scarves'}
PARTS = ('hat', 'glasses', 'scarf')
NAMES = tuple(f'{state}_{theme}' for state in ('idle', 'listening', 'thinking', 'speaking', 'done', 'couldnt', 'asking', 'small') for theme in ('light', 'dark'))
LOOK_REVISION = 0


def signal_household():
    global LOOK_REVISION
    LOOK_REVISION += 1


def color(value):
    return value.lower() if isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value) else None


def choices(field):
    return {row['id']: row for row in CATALOGUE[GROUPS[field]]}


def clean(value):
    if not isinstance(value, dict):
        return None
    out = copy.deepcopy(DEFAULT)
    for field in ('tint', 'iris'):
        out[field] = color(value.get(field)) or DEFAULT[field]
    for field in ('finish', 'eyes'):
        v = value.get(field)
        if isinstance(v, str) and v in choices(field):
            out[field] = v
    for field in PARTS:
        v = value.get(field)
        ident = v.get('id') if isinstance(v, dict) else None
        row = choices(field).get(ident) if isinstance(ident, str) else None
        out[field] = {'id': ident, 'color': color(v.get('color')) or row['color']} if row else None
    return out


def household():
    return clean(storage.get_settings().get('argyle_look'))


def own(member):
    return clean(member.get('argyle_look')) if isinstance(member, dict) else None


def for_member(member):
    return own(member) or household() or copy.deepcopy(DEFAULT)


def set_own(member_id, look):
    if look is not None and not isinstance(look, dict):
        raise ValueError("Send a look as an object, or null to reset.")
    with storage.db_lock:
        deletion.check()
        if not storage.update_member(member_id, {'argyle_look': clean(look)}):
            raise ValueError('Member not found')


def set_household(look):
    if look is not None and not isinstance(look, dict):
        raise ValueError("Send a look as an object, or null to reset.")
    with storage.db_lock:
        deletion.check()
        storage.patch_settings({'argyle_look': clean(look)})
        signal_household()


def key(look):
    value = {'look': clean(look) or DEFAULT, 'version': CATALOGUE['version']}
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:16]


def root():
    return Path(storage.DB_PATH).parent / 'argyle_looks'


def picture_path(look_key, name, *, household=False):
    if not isinstance(look_key, str) or not re.fullmatch('[0-9a-f]{16}', look_key) or name not in NAMES:
        raise ValueError('Invalid picture name')
    return (root() / 'household' if household else root()) / look_key / (name + '.webp')


def pictures(look_key, *, household=False):
    try:
        return all(picture_path(look_key, name, household=household).is_file() and picture_path(look_key, name, household=household).stat().st_size > 0 for name in NAMES)
    except (ValueError, TypeError, OSError):
        return False


def cleanup():
    with storage.db_lock:
        _cleanup()


def _cleanup():
    used = {key(for_member(None))}
    # Include archived records, not just the active People list.
    used.update(key(own(m)) for m in storage.members_table.all() if own(m) is not None)
    if not root().exists():
        return
    for folder in list(root().iterdir()) + (list((root() / 'household').iterdir()) if (root() / 'household').is_dir() else []):
        if folder.is_dir() and folder.name.startswith('.save-') and folder.stat().st_mtime < time.time() - 86400:
            shutil.rmtree(folder)
            continue
        if re.fullmatch('[0-9a-f]{16}', folder.name) and folder.name not in used and folder.stat().st_mtime < time.time() - 30 * 86400:
            shutil.rmtree(folder)


def _authorize_household(member_id):
    member = storage.get_member(member_id) if member_id else None
    if not member or member.get('role') != 'parent' or member.get('status', 'active') != 'active':
        raise PermissionError('A parent publishes household pictures.')


def save_pictures(look_key, values, *, household=False, member_id=None):
    picture_path(look_key, NAMES[0], household=household)
    with storage.db_lock:
        deletion.check()
        if household:
            _authorize_household(member_id)
        if pictures(look_key, household=household):
            return True
    if not isinstance(values, dict) or set(values) != set(NAMES):
        raise ValueError('Send all sixteen pictures together.')
    encoded = {}
    for name, value in values.items():
        if not isinstance(value, str) or len(value) > 400 * 1024:
            raise ValueError('Picture is too large.')
        match = re.fullmatch(r'data:image/(png|webp);base64,([A-Za-z0-9+/=]+)', value)
        if not match:
            raise ValueError('Send PNG or WebP pictures.')
        try:
            with Image.open(io.BytesIO(base64.b64decode(match[2], validate=True))) as image:
                size = 128 if name.startswith('small_') else 256
                if image.format != match[1].upper() or image.size != (size, size):
                    raise ValueError('Picture has the wrong format or size.')
                rgba = image.convert('RGBA')
                if rgba.getchannel('A').getextrema()[0] == 255:
                    raise ValueError('Picture needs transparency.')
                # Fresh image prevents metadata from following the upload.
                fresh = Image.frombytes('RGBA', rgba.size, rgba.tobytes())
                buf = io.BytesIO()
                fresh.save(buf, 'WEBP', quality=88)
                encoded[name] = buf.getvalue()
        except Exception as exc:
            raise ValueError('Picture could not be read: ' + str(exc)) from exc
    with storage.db_lock:
        deletion.check()
        if household:
            _authorize_household(member_id)
            if look_key != key(for_member(None)):
                raise PermissionError('The household look changed. Draw its current pictures.')
        destination_root = root() / 'household' if household else root()
        destination_root.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix='.save-', dir=destination_root))
        try:
            for name, data in encoded.items():
                (temporary / (name + '.webp')).write_bytes(data)
            if not pictures(look_key, household=household):
                try:
                    destination = destination_root / look_key
                    if destination.exists():
                        shutil.rmtree(destination)
                    os.rename(temporary, destination)
                    if household:
                        signal_household()
                except OSError:
                    if not pictures(look_key, household=household):
                        raise
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
        try:
            cleanup()
        except Exception:
            pass
    return True


def backup_pictures():
    """Copy completed immutable sets while publication and cleanup are excluded.

    Compression and the rest of the database ZIP happen after releasing the lock.
    """
    with storage.db_lock:
        result = []
        for base in (root(), root() / 'household'):
            if not base.is_dir():
                continue
            for folder in base.iterdir():
                if not re.fullmatch('[0-9a-f]{16}', folder.name) or not folder.is_dir():
                    continue
                if pictures(folder.name, household=base.name == 'household'):
                    result.extend(('argyle_looks/' + file.relative_to(root()).as_posix(), file.read_bytes())
                                  for file in folder.iterdir() if file.name in {n + '.webp' for n in NAMES})
        return result


def merge(look, changes):
    if set(changes) - (set(DEFAULT) | {part + '_color' for part in PARTS}):
        raise ValueError('Choose a recognised look field.')
    out = copy.deepcopy(look)
    for field, value in sorted(changes.items(), key=lambda item: item[0].endswith('_color')):
        if value is None:
            continue
        if field in ('tint', 'iris') or field.endswith('_color'):
            rows = CATALOGUE['tints'] if field == 'tint' else CATALOGUE['irises'] if field == 'iris' else CATALOGUE['tints'] + CATALOGUE['irises']
            converted = color(value)
            if not converted and isinstance(value, str):
                converted = next((r['id'] for r in rows if r['label'].lower() == value.lower()), None)
            if not converted:
                raise ValueError('Choose a catalogue colour or a six-digit hex colour.')
            if field.endswith('_color'):
                part = field[:-6]
                if not out[part]:
                    raise ValueError('Put on ' + ('glasses' if part == 'glasses' else 'a ' + part) + ' before changing the colour.')
                out[part]['color'] = converted
            else:
                out[field] = converted
        elif field in PARTS:
            if value == 'none':
                out[field] = None
            elif isinstance(value, str) and value in choices(field):
                out[field] = {'id': value, 'color': choices(field)[value]['color']}
            else:
                raise ValueError('Choose one of: ' + ', '.join(r['label'] for r in choices(field).values()) + '.')
        elif field in ('finish', 'eyes'):
            if not isinstance(value, str) or value not in choices(field):
                raise ValueError('Choose one of: ' + ', '.join(r['label'] for r in choices(field).values()) + '.')
            out[field] = value
    return out


def part_phrase(field, value, shade=None):
    label = choices(field)[value['id']]['label'].lower()
    if field == 'glasses' and label != 'sunglasses':
        label += ' glasses'
    label = (shade + ' ' if shade else '') + label
    return ('' if field == 'glasses' or value['id'] == 'headphones' else ('an ' if label[0] in 'aeiou' else 'a ')) + label


def finish_phrase(value):
    return 'a ' + choices('finish')[value]['label'].lower() + ' finish'


def description(look):
    labels = {r['id']: r['label'].lower() for r in CATALOGUE['tints'] + CATALOGUE['irises']}
    tints = {r['id']: r['label'].lower() for r in CATALOGUE['tints']}
    irises = {r['id']: r['label'].lower() for r in CATALOGUE['irises']}
    worn = []
    for f in PARTS:
        if look[f]:
            shade = labels.get(look[f]['color'])
            worn.append(part_phrase(f, look[f], shade))
    body = finish_phrase(look['finish'])
    if look['tint'] in tints:
        tint = tints[look['tint']]
        body = ('an ' if tint[0] in 'aeiou' else 'a ') + tint + ' ' + body[2:]
    return ((' and '.join(worn) if len(worn) < 3 else ', '.join(worn[:-1]) + ' and ' + worn[-1]) if worn else 'no accessories') + ', with ' + body + ' and ' + choices('eyes')[look['eyes']]['label'].lower() + ' eyes' + (' in ' + irises[look['iris']] if look['iris'] in irises else '')


def schema():
    props = {'action': {'type': 'string', 'enum': ['show', 'set', 'reset']},
             'scope': {'type': 'string', 'enum': ['me', 'household']}}
    for field in DEFAULT:
        props[field] = {'type': 'string'}
        if field in GROUPS:
            props[field]['enum'] = list(choices(field)) + (['none'] if field in PARTS else [])
    for field in ('tint', 'iris', 'hat_color', 'glasses_color', 'scarf_color'):
        props[field] = {'type': 'string', 'description': 'Six-digit #rrggbb or catalogue colour label; translate other colour words to hex.'}
    return {'name': 'look', 'description': 'Change Argyle looks, clothes, colour or eyes, or ask what it is wearing. Personal by default; household only on an explicit parent request. Not speaking style or family avatars.',
            'parameters': {'type': 'object', 'properties': props, 'required': ['action']}}


def change_description(before, after, owner='Your'):
    sentences = []
    for field in DEFAULT:
        if before[field] == after[field]:
            continue
        value = after[field]
        if field in PARTS:
            if value is None:
                sentences.append(owner + " Argyle has taken off its " + field + ".")
            elif before[field] and before[field]['id'] == value['id']:
                shade = next((r['label'].lower() for r in CATALOGUE['tints'] + CATALOGUE['irises'] if r['id'] == value['color']), None)
                sentences.append(owner + " Argyle's " + field + ((" are" if field == "glasses" else " is") + " now " + shade if shade else (" have" if field == "glasses" else " has") + " a new colour") + ".")
            else:
                sentences.append(owner + " Argyle now wears " + part_phrase(field, value) + ".")
        elif field in ('tint', 'iris'):
            rows = CATALOGUE['tints' if field == 'tint' else 'irises']
            shade = next((r['label'].lower() for r in rows if r['id'] == value), None)
            sentences.append(owner + " Argyle" + ((("'s eyes are" if field == "iris" else " is") + " now " + shade) if shade else (("'s eyes have" if field == "iris" else " has") + " a new colour")) + ".")
        else:
            sentences.append(owner + " Argyle now has " + (choices(field)[value]['label'].lower() + ' eyes' if field == 'eyes' else finish_phrase(value)) + ".")
    return ' '.join(sentences) or owner + ' Argyle looks the same.'
