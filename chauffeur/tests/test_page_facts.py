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
    check(f.structured(untyped, 'https://demo.test') == {'availability': 'In stock'}, 'untyped nested offer, zero is unpriced')

def scenario_declared_untyped_children_are_read():
    html = '''<script type="application/ld+json">{"@type":"ProductGroup","hasVariant":[
    {"size":"6","color":"Black","offers":{"price":49,"priceCurrency":"USD",
    "availability":"https://schema.org/InStock","shippingDetails":{"shippingRate":{"value":0},
    "deliveryTime":{"transitTime":{"minValue":2,"maxValue":4}}}}},
    {"size":"7","color":"Navy"},{"size":"8"}],
    "unrelated":{"price":900,"priceCurrency":"EUR","size":"99"}}</script>'''
    d = f.structured(html, 'https://demo.test')
    check(d['price'] == '49' and d['availability'] == 'In stock' and d['sizes'] == '6 to 8', d)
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

def scenario_realweb_free_labels_and_short_values():
    names = ['water_heater_repair', 'service_fee', 'after--hours  help', 'Wi-Fi', 'ADA access']
    labels = [x['label'] for x in f.normalize(names)]
    check(labels == ['Water heater repair', 'Service fee', 'After--hours help', 'Wi-Fi', 'ADA access'], labels)
    check(f.normalize(['Drop-off_time'])[0]['label'] == 'Drop-off time', 'hyphens stay')
    check([x['key'] for x in f.normalize(names)] ==
          ['water_heater_repair', 'service_fee', 'after_hours_help', 'wi_fi', 'ada_access'], 'keys unchanged')
    for value, limit, expected in [('  short\n text ', 40, 'short text'),
                                  ('Traditional and tankless water heater repair', 40, 'Traditional and tankless water heater…'),
                                  ('abcdefghij', 5, 'abcd…'), ('hello world', 6, 'hello…')]:
        check(f.short_value(value, limit) == expected, (value, expected))
    text = 'Traditional and tankless water heater repair'
    out = f.generic(text, f.normalize(['water_heater_repair']),
                    lambda *a: {'water_heater_repair': {'value': text, 'quote': text}})
    check(out['water_heater_repair']['value'] == f.short_value(text), out)


def scenario_realweb_availability_only_products():
    import json
    for kind in ('Plumber', 'LocalBusiness', 'Event'):
        node = {'@type': kind, 'offers': {'@type': 'Offer', 'availability': 'https://schema.org/InStock'}}
        html = '<script type="application/ld+json">' + json.dumps(node) + '</script>'
        check('availability' not in f.structured(html, 'https://demo.test'), kind)
    for enum, expected in [('InStock', 'In stock'), ('OutOfStock', 'Out of stock'), ('SoldOut', 'Sold out'),
                           ('PreOrder', 'Pre-order'), ('BackOrder', 'Back order'),
                           ('LimitedAvailability', 'Limited'), ('InStoreOnly', 'In store only')]:
        for product in ('Product', 'ProductGroup'):
            html = '<script type="application/ld+json">' + json.dumps([
                {'@type': product}, {'@type': 'Offer', 'availability': 'https://schema.org/' + enum}]) + '</script>'
            check(f.structured(html, 'https://demo.test')['availability'] == expected, (enum, product))
    check(f.normalize(['availability'])[0]['label'] == 'Availability', 'domain-neutral label')
    out = f.generic('Available this week', f.normalize(['availability']),
                    lambda *a: {'availability': {'value': 'This week', 'quote': 'Available this week'}})
    check(out['availability']['value'] == 'This week', out)


def scenario_realweb_phone_format_and_heading_rejection():
    import json
    for phone, expected in [('+17349739194', '(734) 973-9194'), ('7349739194', '(734) 973-9194'),
                            ('+447349739194', '+447349739194'), ('555-0101', '555-0101')]:
        html = '<script type="application/ld+json">' + json.dumps({'@type': 'Plumber', 'telephone': phone}) + '</script>'
        check(f.structured(html, 'https://demo.test')['phone'] == expected, phone)
        out = f.generic(phone, f.normalize(['phone']), lambda *a: {'phone': {'value': phone, 'quote': phone}})
        check(out['phone']['value'] == expected, out)
    for heading in (' SHIPPING! ', 'Ships', 'delivery', 'Shipping time'):
        name = 'shipping'
        check(f.generic(heading, f.normalize([name]), lambda *a: {name: {'value': heading, 'quote': heading}}) == {}, heading)
    calls = []
    out = f.generic('Shipping costs $5.', f.normalize(['shipping']),
                    lambda system, prompt: calls.append(system) or {'shipping': {'value': '$5', 'quote': 'Shipping costs $5.'}})
    check(out['shipping']['value'] == '$5' and 'heading, tab or link' in calls[0], (out, calls))


def scenario_realweb_zero_prices_are_missing():
    # Minimal ProductGroup/variant/Offer excerpt from the saved JCPenney page.
    html = '''<script type="application/ld+json">{"@type":"ProductGroup","hasVariant":[
    {"@type":"Product","size":"5","offers":{"@type":"Offer","price":"0.00",
    "priceCurrency":"USD","availability":"https://schema.org/OutOfStock"}}]}</script>'''
    check(f.structured_price(html, 'https://demo.test') == (None, None), 'script placeholder is unpriced')
    check('price' not in f.structured(html, 'https://demo.test'), 'no zero price fact')
    for value in ('$0', '$0.00', '-$10'):
        check(f.parse_price(value) == (None, None), value)
        check(f.generic(value, f.normalize(['price']), lambda *a: {'price': {'value': value, 'quote': value}}) == {}, value)
    for value in ('$250 resident; $315 nonresident', '$70 / day, $325 / week'):
        check(f.parse_price(value) == (None, None), value)
        check('price' in f.generic(value, f.normalize(['price']), lambda *a: {'price': {'value': value, 'quote': value}}), value)
    check(not f.nonpositive_price('$250 non-resident'), 'a hyphenated qualifier is not a negative amount')


def scenario_round4_price_separators_and_leading_minus():
    import json
    for value in ('Adults - $15', 'Suggested donation - $20', 'Free - $10', '$250 non-resident'):
        check(not f.nonpositive_price(value) and f.parse_price(value) == (None, None), value)
        out = f.generic(value, f.normalize(['price']), lambda *a: {'price': {'value': value, 'quote': value}})
        check(out['price']['value'] == value, out)
        html = '<script type="application/ld+json">' + json.dumps({'@type': 'LocalBusiness', 'priceRange': value}) + '</script>'
        check(f.structured(html, 'https://demo.test')['price'] == value, value)
    for value in ('-$5', '−5.00', '$-5', '−$5', '  -5 USD'):
        check(f.nonpositive_price(value) and f.parse_price(value) == (None, None), value)
        check(f.generic(value, f.normalize(['price']), lambda *a: {'price': {'value': value, 'quote': value}}) == {}, value)


def scenario_round4_free_fact_keeps_its_name():
    text = 'Free parking on site'
    out = f.generic(text, f.normalize(['free parking']),
                    lambda *a: {'free_parking': {'value': 'Free parking', 'quote': text}})
    check(out == {'free_parking': {'value': 'Free parking', 'quote': text}}, out)


def scenario_round4_free_schema_prices():
    import json
    for kind in ('Event', 'EducationEvent', 'Course', 'CourseInstance', 'LocalBusiness', 'Plumber', 'Hotel'):
        for sibling in (False, True):
            node = {'@type': kind}
            offer = {'@type': 'Offer', 'price': '0.00', 'priceCurrency': 'USD'}
            if not sibling: node['offers'] = offer
            html = '<script type="application/ld+json">' + json.dumps([node, offer] if sibling else node) + '</script>'
            check(f.structured(html, 'https://demo.test')['price'] == 'Free', (kind, sibling))
            check(f.structured_price(html, 'https://demo.test') == (None, None), kind)
    for kind in ('Product', 'ProductGroup'):
        html = '<script type="application/ld+json">' + json.dumps([
            {'@type': kind}, {'@type': 'Offer', 'price': 0, 'priceCurrency': 'USD'}]) + '</script>'
        check('price' not in f.structured(html, 'https://demo.test'), kind)


def scenario_round5_free_to_paid_schema_ranges():
    import json
    shapes = [({'@type': 'AggregateOffer', 'lowPrice': '0.00', 'highPrice': '350.00', 'priceCurrency': 'USD'}, 'Free to $350'),
              ([{'@type': 'Offer', 'price': 0, 'priceCurrency': 'USD'},
                {'@type': 'Offer', 'price': 15, 'priceCurrency': 'USD'}], 'Free to $15'),
              ({'@type': 'Offer', 'price': 0, 'priceCurrency': 'USD'}, 'Free'),
              ({'@type': 'AggregateOffer', 'lowPrice': 0, 'highPrice': 350.5, 'priceCurrency': 'EUR'}, 'Free to €350.50'),
              ({'@type': 'AggregateOffer', 'lowPrice': 0, 'highPrice': 350, 'priceCurrency': 'CHF'}, 'Free to 350 CHF')]
    for kind in ('Event', 'EducationEvent', 'Course', 'CourseInstance', 'LocalBusiness', 'Plumber'):
        for offers, expected in shapes:
            html = '<script type="application/ld+json">' + json.dumps({'@type': kind, 'offers': offers}) + '</script>'
            check(f.structured(html, 'https://demo.test')['price'] == expected, (kind, expected))
            check(f.structured_price(html, 'https://demo.test') == (None, None), (kind, offers))
    siblings = '<script type="application/ld+json">' + json.dumps([
        {'@type': 'Event'}, {'@type': 'Offer', 'price': 15, 'priceCurrency': 'USD'},
        {'@type': 'Offer', 'price': 0, 'priceCurrency': 'USD'}]) + '</script>'
    check(f.structured(siblings, 'https://demo.test')['price'] == 'Free to $15', 'paid-first sibling offers')
    check(f.structured_price(siblings, 'https://demo.test') == (None, None), 'sibling range is not a single price')
    for kind in ('Product', 'ProductGroup'):
        html = '<script type="application/ld+json">' + json.dumps({'@type': kind, 'offers': {
            '@type': 'AggregateOffer', 'lowPrice': 0, 'highPrice': 40, 'priceCurrency': 'USD'}}) + '</script>'
        check('price' not in f.structured(html, 'https://demo.test'), kind)
        check(f.structured_price(html, 'https://demo.test') == (None, None), kind)
    check(f.parse_price('Free to $350') == (None, None), 'range text cannot become a single price')


def fit_html(nodes):
    import json
    return '<script type="application/ld+json">'+json.dumps(nodes)+'</script>'

def scenario_fit_for_from_audience_gender_and_age():
    for gender,age,expected in [('male',13,"Boys'"),('female',17,"Girls'"),('female',18,"Women's"),('male',None,"Men's")]:
        audience=dict(suggestedGender=gender)
        if age is not None:audience['suggestedMaxAge']=age
        values=f.structured(fit_html({'@type':'Product','audience':audience}),'https://demo.invalid')
        check(values.get('fit_for')==expected,values)

def scenario_fit_for_from_breadcrumb():
    nodes=[{'@type':'Product','category':'Shirts'},dict(**{'@type':'BreadcrumbList'},itemListElement=[{'item':{'name':"Girls'"}},{'name':'Tops'}])]
    check(f.structured(fit_html(nodes),'https://demo.invalid')['fit_for']=="Girls'",'breadcrumb')
    nodes[0]['audience']={'audienceType':"Women's"}
    check(f.structured(fit_html(nodes),'https://demo.invalid')['fit_for']=="Women's",'audience first')
    check(f.structured(fit_html({'@type':'Product','category':"Boys' Shirts"}),'https://demo.invalid')['fit_for']=="Boys'",'category')
    check(f.structured("<title>Women's Demo blouse</title>",'https://demo.invalid')['fit_for']=="Women's",'page title')

def scenario_department_unisex_wins_and_ambiguous_none():
    for text,expected in [("Women's shirt","Women's"),("Womens shirt","Women's"),("mens","Men's"),("women's and men's",None),("boys unisex","Unisex"),("toddler","Kids'"),("childrens","Kids'"),("freshmen",None),("girlish",None)]:
        check(f.department(text)==expected,(text,f.department(text)))

def retail_fit(product=None, crumbs=(), title='Demo shirt'):
    nodes=[{'@type':'Product',**(product or {})}]
    if crumbs:nodes.append({'@type':'BreadcrumbList','itemListElement':[{'item':{'name':name}} for name in crumbs]})
    return f.structured('<title>'+title+'</title>'+fit_html(nodes),'https://demo.invalid/shirt').get('fit_for')

def scenario_fit_for_kids_boys_breadcrumb():
    check(retail_fit(crumbs=['Kids','Boys','Shirts'])=="Boys'",'gendered breadcrumb wins over Kids')

def scenario_fit_for_childrens_place_title():
    check(retail_fit(title="Boys' Oxford Shirt | The Children's Place")=="Boys'",'store name does not erase Boys')
    check(retail_fit({'name':"Boys' Oxford Shirt"},title="Boys' Oxford Shirt | The Children's Place")=="Boys'",'product title too')

def scenario_fit_for_toddler_boys_title():
    check(retail_fit(title='Toddler Boys Shirt')=="Boys'",'Toddler is not a conflict')
    check(f.department("Boys Shirt | Kids")==f.department("Boys' Button-Down | Kids' Clothing")=="Boys'",'review title shapes')

def scenario_fit_for_men_breadcrumb():
    check(retail_fit(crumbs=['Men','Shirts'])=="Men's",'plain Men breadcrumb')

def scenario_fit_for_womens_never_matches_mens():
    check(retail_fit(title="Women's Shirt")=="Women's",'Women is a whole word')

def scenario_fit_for_sources_have_order_and_unknown_falls_through():
    check(retail_fit({'audience':{'audienceType':"Women's"},'category':"Men's"},['Boys'])=="Women's",'audience first')
    check(retail_fit({'name':"Girls' Night Out Shirt",'category':"Women's"},['Women','Shirts'])=="Women's",'breadcrumb precedes category and title')
    check(retail_fit({'category':"Women's"},['Boys','Girls'],title="Men's Shirt")=="Women's",'ambiguous breadcrumb falls through')
    check(retail_fit({'category':"Men's"},title="Women's Shirt")=="Men's",'category precedes title')
    check(f.department("Kids Girls")=="Girls'" and f.department('Kids Boys Girls') is None,'specific gender or unknown')
    check(f.department('Kids Boys Girls Unisex')=='Unisex','Unisex wins')

def scenario_fits_table():
    table={'girl':{"Girls'","Women's","Kids'","Unisex"},'boy':{"Boys'","Men's","Kids'","Unisex"},
           'woman':{"Women's","Unisex"},'man':{"Men's","Unisex"},'child':{"Girls'","Boys'","Kids'","Unisex"},'adult':{"Men's","Women's","Unisex"}}
    for who,allowed in table.items():
        for fit in ("Men's","Women's","Boys'","Girls'","Kids'","Unisex"):
            check(f.fits(who,fit)==(fit in allowed),(who,fit))
    check(f.fits('girl',None) is None and f.fits('someone',"Men's") is None,'unknown passes')
    check(f.who_class('my daughter, age 13')=='girl' and f.who_class('woman and man')=='woman','first whole word')

if __name__ == '__main__':
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith('scenario_'):
            try: fn(); print('PASS', name)
            except Exception: failed += 1; print('FAIL', name); traceback.print_exc()
    count = len([name for name in globals() if name.startswith('scenario_')])
    print(f'{count-failed}/{count} scenarios passed')
    raise SystemExit(bool(failed))
