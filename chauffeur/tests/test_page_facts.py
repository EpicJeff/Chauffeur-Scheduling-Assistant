"""Saved, invented pages exercise the sourced page readers without network."""
from pathlib import Path
import traceback
from harness import check
from services import page_facts as f, web

PAGES = Path(__file__).parent / 'fixtures' / 'pages'
def page(name): return (PAGES / (name + '.html')).read_text(encoding='utf-8')
def read(name): return f.structured(page(name), 'https://demo.test/item')

def scenario_product_variants_sizes_shipping():
    d = read('product_variants')
    check(d['price'] == '49' and d['sizes'] == '6 to 11', d)
    check('2' in d['shipping'] and '4' in d['shipping'] and d['colors'] == 'Black, Navy', d)
    check(f.structured_price(page('product_variants'), 'https://demo.test') == (49.0, 'USD'), d)
    untyped = '<script type="application/ld+json">{"@type":"Product","offers":{"price":"0","priceCurrency":"USD","availability":"https://schema.org/InStock"}}</script>'
    check(f.structured(untyped, 'https://demo.test') == {'price': '0', 'availability': 'Yes'}, 'untyped nested offer')

def scenario_declared_untyped_children_are_read():
    html = '''<script type="application/ld+json">{"@type":"ProductGroup","hasVariant":[
    {"size":"6","color":"Black","offers":{"price":49,"priceCurrency":"USD",
    "availability":"https://schema.org/InStock","shippingDetails":{"shippingRate":{"value":0},
    "deliveryTime":{"transitTime":{"minValue":2,"maxValue":4}}}}},
    {"size":"7","color":"Navy"},{"size":"8"}],
    "unrelated":{"price":900,"priceCurrency":"EUR","size":"99"}}</script>'''
    d = f.structured(html, 'https://demo.test')
    check(d['price'] == '49' and d['availability'] == 'Yes' and d['sizes'] == '6 to 8', d)
    check(d['colors'] == 'Black, Navy' and d['shipping'] == 'free, 2 to 4 days', d)
    check(f.structured_price(html, 'https://demo.test') == (49.0, 'USD'), d)
    unrelated = '<script type="application/ld+json">{"arbitrary":{"price":900,"priceCurrency":"EUR"}}</script>'
    check(f.structured_price(unrelated, 'https://demo.test') == (None, None), 'arbitrary dictionary is not an offer')

def scenario_event_course_dates_ages():
    d = read('event_course')
    check('2027-07-05' in d['dates'] and d['ages'] == '6-11' and 'Springfield' in d['location'], d)
    check('09:00' in d['times'], d)

def scenario_plumber_phone_hours_area():
    d = read('plumber')
    check(d['phone'] == '555-0101' and '08:00' in d['hours'] and d['area'] == 'Springfield', d)
    check('4.8' in d['rating'] and '12' in d['rating'], d)

def scenario_hotel_and_recipe_readers():
    h, r = read('hotel'), read('recipe')
    check(h['checkin'] == '15:00' and 'Pool' in h['amenities'] and 'Springfield' in h['address'], h)
    check(r['time'] == 'PT30M' and r['serves'] == '4' and r['diet'] == 'VegetarianDiet', r)
    for values in (h, r): check(all(len(v) <= 40 for v in values.values()), values)

def scenario_generic_keeps_quoted_fact_and_drops_unquoted():
    text = web.html_to_text(page('camp_noschema'))
    calls = []
    def call(system, prompt):
        calls.append((system, prompt))
        return {'ages': {'value': '6 to 11', 'quote': 'We welcome ages 6 to 11.'},
                'hours': {'value': '9 to 5', 'quote': 'Camp runs 9 to 5.'},
                'price': {'value': '1299', 'quote': 'The price is $199.'},
                'unrequested': {'value': 'true', 'quote': 'Springfield'}}
    d = f.generic(text, f.normalize(['ages', 'hours', 'price']), call)
    check(d == {'ages': {'value': '6 to 11', 'quote': 'We welcome ages 6 to 11.'}}, d)
    check(len(calls) == 1 and text in calls[0][1] and 'data' in calls[0][0].lower(), calls)

def scenario_generic_control_exceptions_propagate():
    from services import budget_guard, deletion
    for control in (budget_guard.BudgetExhausted, deletion.Cancelled):
        def call(*args): raise control('probe control')
        try: f.generic('We welcome ages 6 to 11.',f.normalize(['ages']),call)
        except control: pass
        else: raise AssertionError('generic swallowed '+control.__name__)

def scenario_quote_number_check_ignores_separators():
    text = 'Price: $1,299.00. Other price: 1.299,00 €.'
    check(f.quote_ok('Price: $1,299.00', '1299', text), 'US separators')
    check(f.quote_ok('Other price: 1.299,00 €', '1299', text), 'European separators')
    check(not f.quote_ok('Price: $1,199.00', '1299', 'Price: $1,199.00'), 'different number')
    check(not f.quote_ok('No price here', '1299', 'No price here'), 'unquoted number')
    check(f.quote_ok('WE welcome\n ages 6 to 11.', '6 to 11', 'We welcome ages 6 to 11.'), 'normalised whitespace')

def scenario_normalize_synonyms_and_free_names():
    d = f.normalize(['cost', 'shipping time', 'license'])
    check([x['key'] for x in d] == ['price', 'shipping', 'license'], d)
    check([x['known'] for x in d] == [True, True, False], d)
    check(f.normalize(['  Emergency license!  '])[0] ==
          {'key': 'emergency_license', 'label': 'Emergency license!', 'known': False}, 'free label')

def scenario_malformed_optional_fields_are_independent():
    import json
    node = {'@type': 'Product', 'size': ['6', '7'], 'brand': 'Demo', 'telephone': '555-0101',
            'openingHoursSpecification': {'opens': 900, 'closes': '17:00'},
            'offers': {'price': 49, 'priceCurrency': 'USD', 'shippingDetails': {'deliveryTime': '2-4 days'}},
            'aggregateRating': {'ratingValue': 4.8, 'reviewCount': 12}}
    html = '<script type="application/ld+json">' + json.dumps(node) + '</script>'
    result = f.structured(html, 'https://demo.test')
    check(result['price'] == '49' and result['brand'] == 'Demo' and result['phone'] == '555-0101'
          and result['sizes'] == '6, 7' and result['rating'] == '4.8 (12 reviews)', result)
    check('shipping' not in result and 'hours' not in result, result)
    check(f.structured_price(html, 'https://demo.test') == (49, 'USD'), 'optional field cannot drop price')


def scenario_overflowing_structured_price_drops_only_price():
    import json
    for kind in ('Event', 'Product'):
        html = '<script type="application/ld+json">' + json.dumps({
            '@type': kind, 'brand': 'Demo', 'startDate': '2026-07-01',
            'offers': {'price': 10**400, 'priceCurrency': 'USD'}}) + '</script>'
        check(f.structured_price(html, 'https://demo.test/camp') == (None, None), 'overflow is not a valid price')
        values = f.structured(html, 'https://demo.test/camp')
        check(values['dates'] == '2026-07-01' and values['brand'] == 'Demo' and 'price' not in values, values)
        later = html + '<script type="application/ld+json">{"@type":"Offer","price":49,"priceCurrency":"USD"}</script>'
        check(f.structured_price(later, 'https://demo.test/camp') == (49, 'USD'), 'skip invalid price and keep later valid offer')


def scenario_shows_item_calibration():
    check(f.shows_item('Black velvet block heel shoes', 'Velvet block heel', 'Sizes 6 to 11'), 'real page')
    check(not f.shows_item('Velvet block heel', 'Demo shoe store', 'Sign in to shop our latest collection and find favourites.'), 'app shell')
    check(f.shows_item('Springfield Science Discovery', 'Summer camps', 'Welcome ' * 400 + 'Springfield Science Discovery July session'), 'deep session')
    check(f.shows_item('Black shoes', '', ''), 'stop list only')

if __name__ == '__main__':
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith('scenario_'):
            try: fn(); print('PASS', name)
            except Exception: failed += 1; print('FAIL', name); traceback.print_exc()
    count = len([name for name in globals() if name.startswith('scenario_')])
    print(f'{count-failed}/{count} scenarios passed')
    raise SystemExit(bool(failed))
