"""Provenance-checked, read-only presentation boards (search-first schema)."""
import copy
import io
import json
import math
import os
import re
import shutil
import time
from uuid import uuid4
from tinydb import Query
from services import storage, page_lookup, page_facts, boards_contract as C

_URL = re.compile(r'(?:[a-z][a-z0-9+.-]*://|www\.)', re.I)
_CURRENCIES = {'dollar':'USD','dollars':'USD','euro':'EUR','euros':'EUR','pound':'GBP','pounds':'GBP',
               'us dollars':'USD','u.s. dollars':'USD','british pounds':'GBP','pounds sterling':'GBP',
               'canadian dollars':'CAD','hong kong dollars':'HKD','australian dollars':'AUD',
               'new zealand dollars':'NZD','singapore dollars':'SGD','taiwan dollars':'TWD',
               'yen':'JPY','yuan':'CNY','renminbi':'CNY','rupees':'INR','indian rupees':'INR',
               'swiss francs':'CHF','mexican pesos':'MXN','brazilian reais':'BRL','rand':'ZAR',
               'south african rand':'ZAR','swedish kronor':'SEK','norwegian kroner':'NOK',
               'danish kroner':'DKK','korean won':'KRW','south korean won':'KRW','rubles':'RUB',
               'turkish lira':'TRY','zloty':'PLN','baht':'THB','dirhams':'AED','shekels':'ILS'}
# Recognize ISO codes, not arbitrary three-letter words such as API. Codes that
# are also ordinary English words require capitals; named currencies ignore case.
_CURRENCY_CODES = '''AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD
CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD
HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD
MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG
QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SLL SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD
TWD TZS UAH UGX USD UYU UZS VED VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWG'''.split()
_CODE_WORDS = {'ALL','BAM','CUP','GEL','MAD','MOP','PEN','SOS','TOP','TRY'}
_CURRENCY = (r'(?i:' + '|'.join(re.escape(name) for name in sorted(_CURRENCIES,key=len,reverse=True)) +
             '|' + '|'.join(code for code in _CURRENCY_CODES if code not in _CODE_WORDS) +
             ')|' + '|'.join(_CODE_WORDS))
_CURRENCIES.update({code.lower():code for code in _CURRENCY_CODES})
_AMOUNT = r'[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?!\d|[,.]\d)'
_SYMBOLS = {'$':'USD','\u20ac':'EUR','\u00a3':'GBP','\u00a5':'JPY','\u20b9':'INR','\u20a9':'KRW','\u20bd':'RUB'}
_MONEY = re.compile(r'(?<![\w.])(?:(?P<prefix>'+_CURRENCY+r')\s*)?'
                    r'(?P<symbol>['+''.join(_SYMBOLS)+r'])?\s*(?P<amount>'+_AMOUNT+r')'
                    r'(?:\s*(?P<currency>'+_CURRENCY+r')\b)?')

def _money_claims(text):
    for match in _MONEY.finditer(text):
        symbol=match.group('symbol')
        qualifiers={_CURRENCIES[value.lower()] for value in (match.group('prefix'),match.group('currency')) if value}
        if not symbol and not qualifiers: continue
        currency=next(iter(qualifiers)) if len(qualifiers)==1 else _SYMBOLS.get(symbol) if not qualifiers else None
        # A dollar sign is used by several currencies; an explicit qualifier
        # supplies its identity. Other symbols must agree with the qualifier.
        if symbol and qualifiers and (len(qualifiers)!=1 or (symbol!='$' and currency!=_SYMBOLS[symbol])):
            currency=None
        yield float(match.group('amount').replace(',','')),currency

def _plain_text(text, *, totals=None):
    if _URL.search(text):
        raise ValueError('Keep URLs out of option notes and summary; use the record link.')
    claims=list(_money_claims(text))
    # A stray symbol is still a money claim, rather than an escape from validation.
    remainder=_MONEY.sub('',text)
    if any(symbol in remainder for symbol in _SYMBOLS) or (claims and totals is None):
        raise ValueError('Keep money amounts out of option notes; prices come from records.')
    if totals is not None and any(not any(currency==total['currency'] and math.isclose(amount,total['amount'],abs_tol=0.000001)
                                         for total in totals) for amount,currency in claims):
        raise ValueError('Every money amount in summary must match a computed board total and currency.')

def build_from_present(action: dict, mission: dict):
    if not mission.get('project_id'):
        return None, 'This mission has no project to hold a board.'
    try:
        title = action.get('title')
        if not isinstance(title, str) or not title.strip() or len(title) > 80:
            raise ValueError('Give the board a title of at most 80 characters.')
        noun = action.get('noun', 'options')
        if not isinstance(noun, str) or not re.fullmatch(r'[A-Za-z][A-Za-z ]{0,19}', noun):
            raise ValueError('Use a plural noun of at most 20 letters and spaces.')
        layout = action.get('layout') if action.get('layout') in C.LAYOUTS else 'list'
        slots, options = action.get('slots'), action.get('options')
        minimum = 1 if layout == 'list' else 2
        if not isinstance(slots, list) or not 1 <= len(slots) <= 6:
            raise ValueError('Use 1 to 6 slots.')
        if not isinstance(options, list) or not minimum <= len(options) <= 8:
            raise ValueError(f'Use {minimum} to 8 options.')
        for index, slot in enumerate(slots, 1):
            if not isinstance(slot, dict) or 'role' not in slot:
                raise ValueError(f'Slot {index} needs a role.')
        slots = [dict(id=uuid4().hex, role=str(s['role'])[:80]) for s in slots]
        lookups = {r['id']: r for r in page_lookup.for_mission(mission['id'])}
        built, dropped, fatal = [], [], []
        def text_check(text, context, *, totals=None):
            try: _plain_text(text, totals=totals)
            except ValueError as error:
                link = re.search(r'(?:[a-z][a-z0-9+.-]*://|www\.)\S*', text, re.I)
                money = None
                for match in _MONEY.finditer(text):
                    try: _plain_text(match.group(0), totals=totals)
                    except ValueError:
                        money = match.group(0).strip(); break
                remainder = _MONEY.sub('', text)
                claim = link.group(0) if link else money or next((s for s in remainder if s in _SYMBOLS), text)
                fatal.append(f'{context} contains {json.dumps(claim, ensure_ascii=False)}: {error}')
        for option_index, option in enumerate(options, 1):
            context = f'Option {option_index}'
            if not isinstance(option, dict):
                fatal.append(f'{context} must be an object with 1 to 6 items.'); continue
            if option.get('title'):
                context += ' (' + json.dumps(str(option['title'])[:60], ensure_ascii=False) + ')'
            items = option.get('items')
            if not isinstance(items, list) or not 1 <= len(items) <= 6:
                fatal.append(f'{context} needs 1 to 6 items; got {len(items) if isinstance(items, list) else "no item list"}.')
                continue
            kept, item_errors = [], []
            for item_index, item in enumerate(items, 1):
                if not isinstance(item, dict):
                    item_errors.append(f'{context}, item {item_index} must be an object.'); continue
                slot = item.get('slot')
                if type(slot) is not int or not 0 <= slot < len(slots):
                    item_errors.append(f'{context}, item {item_index} has invalid slot {slot!r}; use 0 to {len(slots)-1}.'); continue
                item_context = f'{context}, slot {slot + 1} ({slots[slot]["role"]})'
                legacy_facts = item.get('facts')
                if isinstance(legacy_facts, list) and legacy_facts:
                    fatal.append(f'{item_context}: Use show with fact keys from the record; do not type label/value facts.')
                    continue
                if legacy_facts is not None and not isinstance(legacy_facts, list):
                    item_errors.append(f'{item_context}: facts must be an empty list or omitted; use show for keys.'); continue
                show = item.get('show') or []
                if not isinstance(show, list) or any(not isinstance(key, str) for key in show):
                    item_errors.append(f'{item_context}: show must be a list of fact-key strings.'); continue
                lookup_id = item.get('record', item.get('lookup'))
                record = lookups.get(lookup_id) if isinstance(lookup_id, str) else None
                if not record:
                    item_errors.append(f'{item_context}: record {lookup_id} is not from this mission; use a lookup from this mission.'); continue
                if not page_lookup.http_url(record.get('final_url') or record.get('url')):
                    item_errors.append(f'{item_context}: record {lookup_id} has no usable HTTP(S) page URL.'); continue
                available = {f['key']: f for f in record.get('facts') or []}
                amount = record.get('price'); currency = record.get('currency')
                price = {'amount': amount, 'currency': currency, 'source': record.get('price_source')} if (
                    isinstance(amount, (int, float)) and not isinstance(amount, bool)
                    and math.isfinite(amount) and amount > 0 and currency) else None
                # A parsed price owns its line. Ambiguous price text must remain visible.
                show = [key for key in show if key != 'price' and key in available]
                if len(show) > C.MAX_FACTS:
                    item_errors.append(f'{item_context}: show selects {len(show)} available facts (maximum {C.MAX_FACTS}): {", ".join(show)}.'); continue
                if price is None and 'price' in available:
                    show = (['price'] + show)[:C.MAX_FACTS]
                facts = [dict(label=available[key]['label'], value=page_facts.fact_value(key, available[key]['value']),
                              source=available[key].get('source')) for key in show if key in available]
                kept.append(dict(id=uuid4().hex, slot_id=slots[slot]['id'], title=record.get('title') or '',
                    url=record.get('final_url') or record['url'], store=record.get('store') or '',
                    image=lookup_id if record.get('checked') != 'search' and not record.get('image_failed') and page_lookup.http_url(record.get('image_url')) else None,
                    price=price, facts=facts, lookup_id=lookup_id, checked=record.get('checked'),
                    missing=[page_facts.LABELS.get(key) or (record.get('requested_labels') or {}).get(key) or page_facts.humanize(key)
                             for key in record.get('missing') or []],
                    check_note=C.check_line(record.get('check_note')) if record.get('checked') == 'search' else None))
            if not kept or (len(slots) > 1 and layout == 'options' and
                            {i['slot_id'] for i in kept} != {s['id'] for s in slots}):
                absent = [f'slot {index} ({s["role"]})' for index, s in enumerate(slots, 1)
                          if s['id'] not in {i['slot_id'] for i in kept}]
                if len(slots) > 1 and layout == 'options':
                    dropped.append(f'{context} is missing ' + ', '.join(absent) + '.')
                elif not kept:
                    dropped.append(f'{context} has no usable items.')
                dropped.extend(item_errors)
                continue
            dropped.extend(item_errors)
            text_check(str(option.get('note') or ''), context + ' note')
            text_check(str(option.get('title') or ''), context + ' title')
            built.append(dict(id=uuid4().hex, title=str(option.get('title') or '')[:140],
                              note=str(option.get('note') or '')[:300] or None, round=0, items=kept))
        if len(built) < minimum:
            count = len(built)
            why = f'Only {count} complete option' + (' remains' if count == 1 else 's remain') + f' (need {minimum}): '
            return None, page_facts.short_value(why + '; '.join(dropped + fatal), 600)
        text_check(str(action.get('summary') or ''), 'Board summary',
                   totals=[total for option in built if (total := _total(option)) is not None])
        if fatal:
            return None, page_facts.short_value('; '.join(fatal + dropped), 600)
        return dict(project_id=mission['project_id'], thread_id=mission.get('thread_id') or (
                    mission.get('origin_ref') if mission.get('origin_kind') == 'thread' else None),
                    title=title.strip(), ask=mission.get('goal') or '', layout=layout, noun=noun.strip(),
                    slots=slots, options=built, commit=action.get('commit') if action.get('commit') in C.COMMITS else 'none',
                    mission_id=mission['id'], started_by=mission.get('created_by')), None
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return None, str(exc) or 'Check the board structure and look up every item.'

def create(fields):
    now = time.time(); board = copy.deepcopy(fields)
    board.update(id=uuid4().hex, version=1, keeps={}, shortlist=[], reactions={}, copied_from=None,
                 rounds=[dict(mission_id=fields['mission_id'], started_by=fields.get('started_by'),
                              started_at=now, note=None, kept_at_start={})], created_at=now, updated_at=now)
    with storage.db_lock: storage.boards_table.insert(board)
    return board

def get(board_id):
    with storage.db_lock: return storage.boards_table.get(Query().id == board_id)

def can_see(board, viewer):
    """A board may expose only what its project and source mission expose."""
    from services import access, projects, planned
    if not board: return False
    project = storage.get_project(board['project_id'])
    if not (access.project_visible(project, viewer) if access.is_house(viewer) else projects.can_see(project, viewer)):
        return False
    rounds = board.get('rounds') or []
    mission_id = rounds[0].get('mission_id') if rounds else board.get('mission_id')
    source = storage.get_mission(mission_id) if mission_id else None
    # _dm_person withholds the card's words from a keeper-only projection.
    return source is None or (access.record_visible('mission', source, viewer) and not planned.is_keeper(source, viewer))

def discard(board_id):
    """Roll back a presentation refused by its work stage; retain its lookups."""
    with storage.db_lock:
        storage.boards_table.remove(Query().id == board_id)

def for_project(project_id):
    with storage.db_lock:
        return sorted(storage.boards_table.search(Query().project_id == project_id),
                      key=lambda b: b.get('created_at', 0), reverse=True)

def lookup_ids(board):
    return {i['lookup_id'] for o in board.get('options', []) for i in o.get('items', []) if i.get('lookup_id')}

def surviving_lookup_ids():
    with storage.db_lock:
        return {lid for board in storage.boards_table.all() for lid in lookup_ids(board)}


def _source_mission_ids(board):
    mids = {r['mission_id'] for r in board.get('rounds', [])}
    mids.update(r['mission_id'] for lid in lookup_ids(board) if (r := page_lookup.get(lid)))
    return mids


def surviving_find_mission_ids(*, excluding_project=None):
    """Board ancestry retains search footers after its source mission is gone."""
    with storage.db_lock:
        return {mid for board in storage.boards_table.all()
                if board.get('project_id') != excluding_project
                for mid in _source_mission_ids(board)}

def image_dir(board_id):
    if not re.fullmatch('[0-9a-f]{32}', board_id): raise ValueError('Invalid board id.')
    return os.path.join(os.path.dirname(storage.DB_PATH), 'board_images', board_id)

def delete_for_project(project_id):
    with storage.db_lock:
        removed = for_project(project_id)
        keep = {lid for board in storage.boards_table.all() if board['project_id'] != project_id for lid in lookup_ids(board)}
        keep_find_mids = surviving_find_mission_ids(excluding_project=project_id)
        mids = {m['id'] for m in storage.missions_table.search(Query().project_id == project_id)}
        mids.update(f['mission_id'] for f in storage.finds_table.search(Query().project_id == project_id))
        for board in removed:
            mids.update(_source_mission_ids(board))
            try: shutil.rmtree(image_dir(board['id']))
            except FileNotFoundError: pass
        for mid in mids:
            page_lookup.delete_for_mission(mid, keep)
        storage.finds_table.remove(lambda f: (f.get('project_id') == project_id or f.get('mission_id') in mids)
                                  and f.get('mission_id') not in keep_find_mids)
        storage.boards_table.remove(Query().project_id == project_id)
        return [b['id'] for b in removed]

def image_bytes(board, lookup_id):
    """Only a member lookup's stored image, normalized once and cached locally."""
    from PIL import Image
    from services import deletion
    if not re.fullmatch(r'lk_[0-9a-f]{10}', lookup_id) or lookup_id not in lookup_ids(board):
        raise ValueError('No image on this board.')
    path = os.path.join(image_dir(board['id']), lookup_id + '.jpg')
    if os.path.isfile(path):
        with open(path, 'rb') as f: return f.read()
    record = page_lookup.get(lookup_id)
    if not record or not record.get('image_url') or record.get('image_failed'): raise ValueError('No image on this board.')
    try:
        _, status, data = page_lookup.fetch(record['image_url'], 5 * 1024 * 1024, images=True)
        if status in (404, 410): raise page_lookup.ImageContentError('The image could not be read.')
        if status != 200: raise ValueError('The image could not be read.')
        try:
            with Image.open(io.BytesIO(data), formats=['JPEG', 'PNG', 'WEBP', 'GIF']) as source:
                if source.width * source.height > 40_000_000: raise page_lookup.ImageContentError('That image is too large.')
                source.thumbnail((800, 800))
                if source.mode in ('RGBA', 'LA') or (source.mode == 'P' and 'transparency' in source.info):
                    rgba = source.convert('RGBA')
                    image = Image.new('RGB', source.size, 'white')
                    image.paste(rgba, mask=rgba.getchannel('A'))
                else:
                    image = source.convert('RGB')
                buf = io.BytesIO(); image.save(buf, format='JPEG', quality=82)
                data = buf.getvalue()
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            raise page_lookup.ImageContentError('The image could not be read.') from error
    except page_lookup.ImageContentError:
        with storage.db_lock:
            deletion.check()
            storage.lookups_table.update({'image_failed': True}, Query().id == lookup_id)
        raise
    with storage.db_lock:
        deletion.check()
        if not get(board['id']): raise ValueError('This board is no longer available.')
        os.makedirs(image_dir(board['id']), exist_ok=True)
        temp = path + '.' + uuid4().hex + '.tmp'
        try:
            with open(temp, 'wb') as f: f.write(data)
            os.replace(temp, path)
        finally:
            try: os.remove(temp)
            except FileNotFoundError: pass
    return data

def _total(option):
    prices = [i.get('price') for i in option['items']]
    if not prices or any(p is None for p in prices) or len({p['currency'] for p in prices}) != 1: return None
    return {'amount': round(sum(p['amount'] for p in prices), 2), 'currency': prices[0]['currency']}

def _prices(board):
    if board['layout'] == 'list': return []
    prices = ([dict(total, source=_total_source(o)) if (total := _total(o)) is not None else None for o in board['options']] if board['layout'] == 'options' and len(board['slots']) > 1
              else [i.get('price') for o in board['options'] for i in o['items']])
    prices = [p for p in prices if p is not None]
    return prices if len({p['currency'] for p in prices}) == 1 else []

def _number(amount):
    return str(int(amount)) if amount == int(amount) else f'{amount:.2f}'

def _count(board):
    return sum(len(o['items']) for o in board['options']) if board['layout'] == 'list' else len(board['options'])

def summary_line(board):
    text = f"{_count(board)} {board['noun']}"; prices = _prices(board)
    if prices:
        minimum = min(prices, key=lambda p: p['amount']); lo = minimum['amount']; currency = minimum['currency']
        text += C.SEPARATOR + 'from ' + (C.ABOUT_WORD + ' ' if minimum.get('source') == 'search' else '') + ('$' + _number(lo) if currency == 'USD' else _number(lo) + ' ' + currency)
    return text

def spoken(board):
    title = board['title']; title = title[0].lower() + title[1:] if title.startswith('The ') else title
    text = f"I found {_count(board)} {board['noun']} for {title}"
    prices = _prices(board)
    if prices:
        lo, hi = min(p['amount'] for p in prices), max(p['amount'] for p in prices)
        about = C.ABOUT_WORD + ' ' if any(p.get('source') == 'search' for p in prices) else ''
        text += (f', at {about}{_number(lo)}' if lo == hi else f', from {about}{_number(lo)} to {_number(hi)}')
        text += ' ' + ('dollars' if prices[0]['currency'] == 'USD' else prices[0]['currency'])
    checked, unchecked = counts(board)
    text += '.'
    if unchecked:
        text += f' {checked} checked on the store page, {unchecked} from search only.'
    return text + ' Open the board on your phone to pick.'

def counts(board):
    items = [item for option in board.get('options', []) for item in option.get('items', [])]
    return sum(i.get('checked') == 'page' for i in items), sum(i.get('checked') == 'search' for i in items)

def count_line(board):
    checked, unchecked = counts(board)
    if not checked and not unchecked:
        return ''
    noun = 'items' if len(board.get('slots', [])) > 1 else board['noun']
    return f'{checked + unchecked} {noun} found; {checked} checked on the store page, {unchecked} from search only.'

def _total_source(option):
    # Contract v2: 'search' when any item price is from search, 'page' when all are, None for slice 1.
    sources = {(i.get('price') or {}).get('source') for i in option['items']}
    return 'search' if 'search' in sources else ('page' if sources == {'page'} else None)

def view(board, viewer):
    out = {k: copy.deepcopy(board[k]) for k in C.VIEW_KEYS_V1 - {'summary_line', 'can'}}
    out.update(summary_line=summary_line(board), can={k: False for k in C.CAN_KEYS}, search_footers=[])
    # Contract v3 bridge (slice 2 Task 1): the new keys with read-only defaults until Tasks 2-5 fill them.
    out.update(search=dict(state='off', label=None, used=0, cap=0, note=None, link=None),
               rounds=[dict(index=n, note=r.get('note'), started_at=r.get('started_at'), by_name=None, live=False)
                       for n, r in enumerate(board.get('rounds') or [])],
               combine_with=[], purchase=board.get('purchase'), dropped_count=0)
    for round in board.get('rounds') or []:
        with storage.db_lock:
            finds = storage.finds_table.search(Query().mission_id == round.get('mission_id'))
        out['search_footers'].extend(find['suggestions_html'] for find in sorted(finds, key=lambda f: f.get('at') or 0)
                                     if find.get('suggestions_html'))
    for option in out['options']:
        option.update(poll=dict(like=[], drop=[]), mine=None, dropped=False)
        option['total'] = _total(option)
        if option['total'] is not None:
            option['total']['source'] = _total_source(option)
        for item in option['items']:
            lid = item.get('image')
            if lid and (page_lookup.get(lid) or {}).get('image_failed'): lid = None
            item['image'] = f"api/projects/{board['project_id']}/boards/{board['id']}/image/{lid}" if lid else None
            # Slice-1 items carry no sources: the v2 keys are null or empty, drawn exactly as before.
            if item.get('price') is not None:
                item['price'].setdefault('source', None)
            item['facts'] = [dict(label=f['label'], value=f['value'], source=f.get('source')) for f in item.get('facts') or []]
            item.setdefault('checked', None); item.setdefault('missing', []); item.setdefault('check_note', None)
            for key in list(item):
                if key not in C.ITEM_KEYS: del item[key]
    return out

def card(board):
    v = view(board, None)
    return dict(kind='board', board_id=board['id'], project_id=board['project_id'], title=board['title'],
                summary_line=v['summary_line'], kept=len(board['keeps']) + len(board['shortlist']),
                hero=[i['image'] for i in v['options'][0]['items'] if i['image']][:C.MAX_HERO], note=None)

def row(board):
    kept = len(board['keeps']) + len(board['shortlist'])
    return dict(kind='board', group='now', title=board['title'],
                subtitle=summary_line(board) + (C.SEPARATOR + f'{kept} kept' if kept else ''),
                sheet=dict(kind='board', id=board['id'], project_id=board['project_id']), actions=[])
