"""Window package validation and resize rules shared by every editing path."""
import math
from decimal import Decimal, ROUND_HALF_UP

FIELDS = ('unit_widths', 'unit_types', 'transom')


def finite(value):
    return type(value) in (int, float) and -1e5 <= value <= 1e5 and math.isfinite(value)


def rounded_widths(values, width):
    result = [float(Decimal(str(v)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)) for v in values]
    # Decimal feet avoid turning a valid 1 ft last unit into 0.9999999999999996.
    result[-1] = float(Decimal(str(width)) - sum(Decimal(str(v)) for v in result[:-1]))
    return result


def rescale(piece, old_width):
    values = piece.get('unit_widths')
    if values is None or piece['width'] == old_width:
        return
    scaled = [v * piece['width'] / old_width for v in values]
    result = rounded_widths(scaled, piece['width'])
    piece['unit_widths'] = result if min(scaled) >= 1 and min(result) >= 1 else None


def reconcile(piece, previous, changes):
    if piece.get('kind') != 'window':
        for field in FIELDS:
            piece.pop(field, None)
        return
    if piece.get('panels', 1) != previous.get('panels', 1):
        for field in ('unit_widths', 'unit_types'):
            if field not in changes:
                piece[field] = None
    elif 'width' in changes and 'unit_widths' not in changes:
        rescale(piece, previous['width'])
    validate(piece)


def validate(piece):
    from services.twin_objects import SCHEMA
    panels, width = piece.get('panels', 1), piece.get('width')
    widths, types, transom = (piece.get(k) for k in FIELDS)
    if piece.get('kind') != 'window':
        if any(piece.get(k) is not None for k in FIELDS):
            raise ValueError('Unit widths, unit types and transoms belong to windows.')
        return
    if widths is not None:
        message = f'Unit widths must add up to the window width ({width:g} ft), one per unit, each at least 1 ft.'
        if (type(panels) is not int or panels < 2 or not isinstance(widths, list) or len(widths) != panels
                or not all(finite(v) and v >= 1 for v in widths)
                or not finite(width) or abs(sum(widths) - width) > .010000001):
            raise ValueError(message)
        normalized = rounded_widths(widths, width)
        if min(normalized) < 1:
            raise ValueError(message)
        piece['unit_widths'] = normalized
    if types is not None and (type(panels) is not int or panels < 2 or not isinstance(types, list) or len(types) != panels
            or any(v is not None and (not isinstance(v, str) or v not in SCHEMA['opening']['window_type']['choices']) for v in types)):
        raise ValueError('Choose one valid window type per unit, or Same as window; use at least two units.')
    if types is not None and all(v is None for v in types):
        piece['unit_types'] = None
    if transom is not None:
        if (not isinstance(transom, dict) or set(transom) != {'height_ft', 'grille'}
                or not finite(transom['height_ft']) or not .75 <= transom['height_ft'] <= 3
                or not isinstance(transom['grille'], str) or transom['grille'] not in ('none', 'colonial', 'match')):
            raise ValueError('A transom needs a height from 0.75 to 3 ft and grille None, Colonial or Match units below.')
        if finite(piece.get('head')) and transom['height_ft'] >= piece['head'] - piece.get('sill', 0) - .16:
            raise ValueError('Leave room for the window units below the transom.')


def no_room(previous, piece, reason):
    """Keep the geometric refusal, adding the card's transom context."""
    if piece.get('transom') and piece.get('head', 0) > previous.get('head', 0):
        height = piece['transom']['height_ft']
        reason = reason.replace('Invalid opening: ', '').rstrip('.')
        if reason == 'head is above the wall height':
            reason = 'the window would pass the top of the wall'
        return f'No room for a {height:g} ft transom: {reason}.'
    return str(reason)
