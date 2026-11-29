"""The settings registry (2026-08-07).

Config had reached 5,631 lines and 83 fields saved as one object. The fix is
to move settings onto the surfaces that own them and replace the big page with
a searchable index — so the load-bearing property is that the index stays
COMPLETE. A registry that quietly falls behind the model is worse than none,
because the index would then claim to list everything while hiding whatever
was added last.

Run from chauffeur/:  python tests/test_settings_registry.py
"""
import atexit
import os
import shutil
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="chauffeur_settings_test_")
os.environ["CHAUFFEUR_DATA_DIR"] = _TMP
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import settings_registry as reg   # noqa: E402


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def scenario_every_setting_is_listed_and_nothing_is_stale():
    """THE test. Add a field to `Settings` without registering it and this
    fails — which is the only thing keeping the index honest."""
    a = reg.audit()
    check(not a['missing'],
          f"settings missing from the registry: {a['missing']}")
    check(not a['stale'],
          f"registry entries with no matching setting: {a['stale']}")


def scenario_no_setting_is_unreachable():
    """The "none get lost" guarantee, mechanically enforced.

    The registry says where each setting lives; this checks the claim against
    the template. A registry entry pointing at a page that does not carry the
    control is the silent failure the index would otherwise hide — and it
    would be worse than the old 5,631-line config page, where at least
    everything really was on it.

    Run at the start of the migration this found TEN settings with no hand
    path anywhere (days-to-solve, sides, dessert, the three prep-reminder
    keys, and the four Walmart keys). None were introduced by the move; they
    had simply never had one.
    """
    u = reg.audit_ui()['unreachable']
    check(not u,
          "settings with no way to change them by hand: "
          + ', '.join(f"{e['key']} ({e['why']})" for e in u))


def scenario_only_light_looks_is_an_item_preference():
    # This setting is per light and edited on the light's own control, so it
    # has no drawer anchor. No other entry may bypass the drawer-anchor audit.
    check([e['key'] for e in reg.ENTRIES if e.get('item')] == ['house_twin_light_looks'],
          'only light looks may carry the item flag')
    entry = next(e for e in reg.ENTRIES if e['key'] == 'house_twin_light_looks')
    entry.pop('item')
    try:
        flagged = reg.audit_ui()['unreachable']
        check(any(e['key'] == entry['key'] and 'outside the settings drawer' in e['why'] for e in flagged),
              'the per-light control requires the item exception with its existing anchor')
    finally:
        entry['item'] = True


FAKE_PAGE = """<div x-data="page()">
  <!-- llm_gemini_model moved away; this comment is not a control -->
  {# nor is this: llm_ollama_model #}
  <input x-model="llmOllamaUrl">
  {% include 'part.html' %}
</div>
<script>function page(){ return { llmProvider: "",
  save(){ post({ llm_provider: this.llmProvider }); } }; }</script>
"""
FAKE_PART = """<span x-text="webResearchCap"></span>
<script>const k = "serpapi_reserve";</script>
"""


def scenario_a_key_only_a_script_mentions_is_not_reachable():
    """The loophole the first version had (closed v2.499.258).

    config.html read `llm_provider` and the three model keys on load and
    re-posted them on every save, with no control on screen, and the audit
    called them reachable because the words were in the file. A key that
    only `<script>` (or a comment) mentions is loaded and saved, never
    changed by hand — so it must be flagged; a markup binding must not be.
    """
    import tempfile
    tpl = tempfile.mkdtemp(prefix='registry_audit_')
    with open(os.path.join(tpl, 'fake.html'), 'w', encoding='utf-8') as fh:
        fh.write(FAKE_PAGE)
    with open(os.path.join(tpl, 'part.html'), 'w', encoding='utf-8') as fh:
        fh.write(FAKE_PART)
    fake = [reg._e(k, 'ai', 'Fake ' + k.replace('_', ' '), 'a fake entry for this scenario',
                   page='fake')
            for k in ('llm_provider', 'llm_gemini_model', 'llm_ollama_model',
                      'llm_ollama_url', 'web_research_cap', 'serpapi_reserve')]
    real = reg.ENTRIES
    reg.ENTRIES = fake
    try:
        flagged = {e['key'] for e in reg.audit_ui(tpl)['unreachable']}
    finally:
        reg.ENTRIES = real
    check(flagged == {'llm_provider', 'llm_gemini_model', 'llm_ollama_model', 'serpapi_reserve'},
          f"script- and comment-only keys must be flagged, markup bindings must not: {sorted(flagged)}")


def scenario_every_entry_carries_an_owner_and_words_to_search_on():
    for e in reg.ENTRIES:
        check(e['page'] and e['anchor'],
              f"{e['key']} has nowhere to send you")
        check(e['group'] in dict((g, t) for g, _i, t in reg.GROUPS),
              f"{e['key']} is in an unknown group {e['group']}")
        check(len(e['help'] or '') > 15,
              f"{e['key']} has no help text worth searching")
        # Only the real failure: a raw key pasted in as a label. "Trip
        # hashtags" for `trip_hashtags` is not a miss — some keys are already
        # the words a person would say, and forcing a synonym makes it worse.
        check(e['label'] and '_' not in e['label'],
              f"{e['key']} has a raw key for a label, got {e['label']!r}")


def scenario_search_finds_things_by_the_word_you_would_say():
    """Somebody looking for the oven types "oven", not `kitchen_ovens`."""
    for term, want in (('oven', 'kitchen_ovens'),
                       ('quiet', 'kid_quiet_start'),
                       ('shop day', 'grocery_weekday'),
                       ('thaw', 'prep_reminders_enabled')):
        hits = {s['key'] for g in reg.search(term) for s in g['settings']}
        check(want in hits, f"searching {term!r} did not find {want}: {sorted(hits)}")


def scenario_the_index_never_reveals_a_secret():
    """An index is a findability tool and has no business being a second place
    a token can leak from."""
    vals = {'ha_token': 'super-secret', 'llm_gemini_api_key': 'AIza-secret',
            'ingest_email_password': 'hunter2', 'home_location': '1 Home St'}
    rows = {s['key']: s for g in reg.index(vals) for s in g['settings']}
    for k in ('ha_token', 'llm_gemini_api_key', 'ingest_email_password'):
        check(rows[k]['is_secret'], f"{k} is not marked secret")
        check(rows[k]['value'] == 'set',
              f"{k} leaked its value as {rows[k]['value']!r}")
    check(rows['home_location']['value'] == '1 Home St',
          "an ordinary value is still shown, or the index is useless")


def scenario_the_kitchen_points_at_the_page_that_owns_it():
    """The first setting deliberately moved off the config page. If this ever
    reverts, the decentralisation stopped."""
    for k in ('kitchen_ovens', 'kitchen_burners', 'kitchen_cooks'):
        own = reg.owner(k)
        check(own['page'] == 'meals?tab=meals' and own['anchor'] == 'kitchen',
              f"{k} should live with the meals, got {own}")


def scenario_an_empty_search_is_the_whole_index():
    check(len(reg.search('')) == len(reg.index()),
          "a blank box lists everything rather than nothing")


def scenario_a_drawer_page_keeps_its_settings_in_the_drawer():
    """Placement rule 1, enforced: on a page that has a settings drawer,
    every registry anchor of that page sits inside the drawer. Config is a
    settings page and is exempt."""
    tpl = tempfile.mkdtemp(prefix='reg_drawer_')
    with open(os.path.join(tpl, 'demo.html'), 'w', encoding='utf-8') as fh:
        fh.write("{% call settings_drawer('demo', 'Demo') %}"
                 "{% call settings_section('inside', 'In') %}<input x-model=\"s.thread_stall_days\">{% endcall %}"
                 "{% endcall %}"
                 "<div id=\"outside\"><input x-model=\"s.gift_lead_days\"></div>")
    spans = reg._drawer_spans(open(os.path.join(tpl, 'demo.html'), encoding='utf-8').read())
    check(len(spans) == 1, f'one drawer, nested section call included: {spans}')
    saved = reg.ENTRIES[:]
    try:
        reg.ENTRIES[:] = [
            reg._e('thread_stall_days', 'threads', 'a', 'b', page='demo', anchor='inside'),
            reg._e('gift_lead_days', 'meals', 'a', 'b', page='demo', anchor='outside'),
            reg._e('days_to_show', 'daily', 'a', 'b', page='demo'),
        ]
        why = {e['key']: e['why'] for e in reg.audit_ui(tpl)['unreachable']}
    finally:
        reg.ENTRIES[:] = saved
    check('thread_stall_days' not in why, 'an anchor inside the drawer was flagged')
    check('outside the settings drawer' in why.get('gift_lead_days', ''),
          'an anchor outside the drawer was not flagged')
    check('needs a real anchor' in why.get('days_to_show', ''),
          'a general anchor on a drawer page was not flagged')


def scenario_a_style_rule_naming_page_tab_does_not_blind_the_drawer_check():
    """nav.html carries a <style> naming [data-page-tab]; that must not make
    every page look tabbed and silence the placement rule for tab-less entries."""
    tpl = tempfile.mkdtemp(prefix='reg_style_')
    with open(os.path.join(tpl, 'navx.html'), 'w', encoding='utf-8') as fh:
        fh.write('<style id="page-tab-style">[data-page-tab]{display:none}</style>')
    with open(os.path.join(tpl, 'demo.html'), 'w', encoding='utf-8') as fh:
        fh.write("{% include 'navx.html' %}"
                 "{% call settings_drawer('demo', 'Demo') %}"
                 "{% call settings_section('inside', 'In') %}<input x-model=\"s.thread_stall_days\">{% endcall %}"
                 "{% endcall %}"
                 "<div id=\"outside\"><input x-model=\"s.gift_lead_days\"></div>")
    saved = reg.ENTRIES[:]
    try:
        reg.ENTRIES[:] = [reg._e('gift_lead_days', 'meals', 'a', 'b', page='demo', anchor='outside')]
        why = {e['key']: e['why'] for e in reg.audit_ui(tpl)['unreachable']}
    finally:
        reg.ENTRIES[:] = saved
    check('outside the settings drawer' in why.get('gift_lead_days', ''),
          f'a style rule blinded the drawer check: {why}')


def scenario_a_tabless_entry_never_hides_inside_a_drawer():
    """On a tabbed page with drawers, an entry without `?tab=` is skipped by the
    drawer check. So such an entry must not point INTO a drawer: it would
    escape the very check that guards it."""
    import re
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'templates')
    cache = {}

    def read(rel, seen):
        if rel in seen:
            return ''
        seen.add(rel)
        try:
            with open(os.path.join(base, rel), encoding='utf-8') as fh:
                body = fh.read()
        except OSError:
            return ''
        return re.sub(r"{%-?\s*include\s+'([^']+)'[^%]*%}", lambda m: read(m.group(1), seen), body)

    bad = []
    for e in reg.ENTRIES:
        page = e['page'].split('?')[0]
        if '?tab=' in e['page'] or page == 'config':
            continue
        if page not in cache:
            cache[page] = read(reg.PAGE_TEMPLATES.get(page, f'{page}.html')
                               if hasattr(reg, 'PAGE_TEMPLATES') else f'{page}.html', set())
        body = cache[page]
        body = reg._markup_only(body)
        if not re.search(r'<[^>]*\sdata-page-tab="', body) or 'settings_drawer(' not in body:
            continue
        at = reg._anchor_at(body, e['anchor'])
        if at and any(a <= at.start() < b for a, b in reg._drawer_spans(body)):
            bad.append(f"{e['key']} -> {e['page']}#{e['anchor']}")
    check(not bad, f'entries inside a drawer must carry ?tab=: {bad}')


def scenario_web_research_cap_default_150_everywhere():
    from models.schemas import Settings
    from services import web
    check(Settings.model_fields['web_research_cap'].default==150,'schema default')
    entry=next(e for e in reg.ENTRIES if e['key']=='web_research_cap')
    check('default 150' in str(entry),'registry help')
    check(web.DEFAULT_MONTHLY_CAP==150,'web default')
    check(Settings(web_research_cap=75).web_research_cap==75,'saved value preserved')

SCENARIOS = [v for k, v in sorted(globals().items()) if k.startswith("scenario_")]

if __name__ == "__main__":
    for fn in SCENARIOS:
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"\n{len(SCENARIOS)}/{len(SCENARIOS)} settings-registry scenarios passed")
