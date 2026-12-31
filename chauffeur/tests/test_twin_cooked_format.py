"""The server's check of a cooked house's file list."""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services import twin_cooked_format as cooked  # noqa: E402


def sample():
    files = [{'id': cooked.file_id(data), 'bytes': len(data), 'gzip': False, 'unpacked': len(data)} for data in (b'scene', b'walls', b'light')]
    cook = {'version': 2, 'key': '', 'baked': 'a' * 32, 'round': 7, 'scene': files[0]['id'], 'files': files}
    cook['key'] = cooked.cook_key(cook)
    return cook


def refused(change):
    cook = copy.deepcopy(sample())
    change(cook)
    try:
        cooked.validate_cook(cook)
    except ValueError:
        return
    raise AssertionError('An invalid cooked house was accepted.')


def main():
    cook = sample()
    assert cooked.validate_cook(cook) is cook
    turned = copy.deepcopy(cook)
    turned['files'].reverse()
    assert cooked.cook_key(turned) == cook['key'], 'the order of the files does not matter'
    for name in list(cook):
        refused(lambda c, name=name: c.pop(name))
    for name, value in (('version', True), ('version', 1), ('key', 'b' * 32), ('key', None), ('baked', 'A' * 32), ('round', True),
                        ('round', -1), ('round', 8), ('scene', 'c' * 64), ('files', []), ('files', None), ('extra', 1)):
        refused(lambda c, name=name, value=value: c.update({name: value}))
    for value in ({}, None, {'id': '../x', 'bytes': 1}, {'id': 'd' * 64, 'bytes': 0},
                  {'id': 'd' * 64, 'bytes': cooked.MAX_FILE_BYTES + 1}, {'id': 'd' * 64, 'bytes': 1.0}, cook['files'][1]):
        refused(lambda c, value=value: c['files'].append(value))
    for bad in ('', 'a' * 31, 'A' * 32, '../' + 'a' * 29, 'a' * 32 + '\n', None):
        try:
            cooked.check_key(bad)
        except ValueError:
            continue
        raise AssertionError(f'accepted {bad!r}')
    row = dict(lamps=['lamp'], start=0, count=3, gain=1, base=dict(type='Float32Array', itemSize=3, normalized=False))
    from copy import deepcopy
    check = lambda rows: cooked.validate_diffusers(rows, vertices=6, lamp_ids={'lamp'}, accessor_count=lambda a: 3)
    check([row])
    for key, value in [('lamps', []), ('lamps', ['unknown']), ('start', -1), ('count', 7), ('gain', float('nan')), ('gain', True), ('extra', 1)]:
        bad = deepcopy(row); bad[key] = value
        try:
            check([bad])
        except ValueError:
            continue
        raise AssertionError(f'accepted invalid diffuser {key}')
    try:
        check([row, row])
    except ValueError:
        pass
    else:
        raise AssertionError('accepted overlapping diffuser ranges')
    print('PASS cooked house file list and strict diffuser ranges')


if __name__ == '__main__':
    main()
