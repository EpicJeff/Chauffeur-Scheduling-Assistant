"""Where every setting lives, and what it means.

The problem this solves, measured on 2026-08-07: `templates/config.html` had
grown to 5,631 lines carrying 83 `Settings` fields, all saved through one
whole-object POST. Every arc added to it and none ever took anything out.

The observation that shaped the fix: **the app has been decentralising
settings for a year without calling it that.** ICS feeds live on the driver
form. Pairings live on the dish row. Meal rules live in the "How we eat"
panel. Bus fields live on the member card. Every one of those went where the
family was already looking, and every one works. What is left in config.html
is the residue.

So the paradigm shift was half-finished, not unstarted. This registry is the
missing half: **a searchable index, so decentralisation does not destroy the
one thing a big config page was actually good at** — somewhere to look when
you half-remember a setting but not which page owns it.

Rules for adding an entry:

- Every key in `models.schemas.Settings` must appear here. `audit()` fails
  loudly on any that does not, and a test calls it — a registry that silently
  falls behind the model is worse than none, because the index would then lie
  about being complete.
- `page` + `anchor` point at the surface that OWNS the setting, which is not
  always the config page. Moving a setting to its feature is a change of two
  strings here plus the UI move.
- `help` is the sentence you would say out loud. It is what the index searches
  alongside the label, so it should contain the words a person would actually
  type.
"""

from typing import Dict, List, Optional

# group -> (icon, human title). Ordered as the index renders them.
GROUPS = [
    ('daily', '📅', 'The daily schedule'),
    ('household', '🏠', 'Household'),
    ('panel', '🖥️', 'The wall panel'),
    ('meals', '🍽️', 'Meals & shopping'),
    ('kitchen', '🍳', 'The kitchen'),
    ('kids', '🎒', 'Kids & school'),
    ('cars', '🚗', 'Cars'),
    ('digests', '📨', 'Digests & nudges'),
    ('intake', '📬', 'Email intake'),
    ('integrations', '🔌', 'Integrations'),
    ('ai', '✨', 'AI & the assistant'),
    ('maps', '🗺️', 'Maps & quotas'),
    ('solver', '⚙️', 'Solver behaviour'),
    ('mind', '🧠', 'The Mind'),
    ('threads', '🧵', 'Threads'),
    ('negotiation', '🤝', 'Negotiation'),
    ('programs', '🎯', 'Programs'),
    ('missions', '🚀', 'Missions'),
]

_CONFIG = 'config'
# Everything that decides how drives get assigned (v2.499.253).
_DRIVE = 'dashboard_v2'


def _e(key, group, label, help_text, page=_CONFIG, anchor='general', ui_marker=None, item=False):
    # `ui_marker` is for the honest exception: a control that does not name its
    # setting anywhere. The status-tier editor is one component shared by Chores
    # and Routines, keyed by `kind` and saving through /api/status-tiers, so the
    # words `chore_status_tiers` appear nowhere on screen. Declaring the marker
    # keeps the coverage audit truthful without weakening it into a guess.
    return {'key': key, 'group': group, 'label': label, 'help': help_text,
            'page': page, 'anchor': anchor, 'ui_marker': ui_marker, **({'item': True} if item else {})}


# The declarations. Grouped by what a person is trying to DO, not by which
# model the field happens to sit on.
ENTRIES: List[dict] = [
    *[_e('house_watch_' + key, 'mind', label, help_text, page='work?tab=learned', anchor='learned')
      for key, label, help_text in (
          ('enabled', 'Watch the house', 'Let Argyle find things worth watching in the house.'),
          ('sensitivity', 'House sensitivity', 'Low asks about urgent checks; Medium includes important checks; High includes minor checks.'),
          ('quiet_start', 'House quiet hours start', 'Only urgent house questions during quiet hours.'),
          ('quiet_end', 'House quiet hours end', 'When ordinary house questions may resume.'),
          ('adults', 'Ask other adults', 'Include adults as well as parents in house questions.'))],
    _e('usage_log_enabled', 'household', 'Usage log',
       'Keep local anonymous counts of page opens, phone tabs, Argyle requests and house saves. No names or message text.',
       page='settings', anchor='privacy'),
    # --- the daily schedule
    _e('calendar_ids', 'daily', 'Family calendars',
       'Which Google calendars feed the schedule and the solver.'),
    _e('default_calendar_id', 'daily', 'Default calendar',
       'Where a newly created event lands when nothing else decides.'),
    _e('days_to_show', 'daily', 'Days shown', 'How far ahead the dashboard displays.',
       page=_DRIVE, anchor='horizons'),
    _e('days_to_build', 'daily', 'Days solved', 'How far ahead the solver plans drivers.',
       page=_DRIVE, anchor='horizons'),
    _e('time_format_24h', 'daily', '24-hour clock', 'Show times as 14:30 rather than 2:30pm.'),
    _e('timezone', 'daily', 'Time zone',
       "The family's time zone, like America/Chicago. Clock times from email intake, "
       "programs and stays are read in it and every event Chauffeur creates is stamped "
       "with it. Blank follows the default calendar's own zone."),
    _e('home_location', 'household', 'Home address',
       'The address every route starts and ends at. Re-saving forces a fresh geocode.'),
    _e('trip_hashtags', 'household', 'Trip hashtags',
       'Event hashtags that mark something as a trip rather than a normal day.',
       page='trips', anchor='trip-hashtags'),
    _e('route_cache_duration_mins', 'household', 'Route cache',
       'How long a computed travel time is reused before being looked up again.'),
    _e('house_facades', 'household', 'Saved house facades',
       'Street elevations of the Home you have saved: from a photo or drawn by hand.',
       anchor='home'),
    _e('house_facade_active', 'household', 'Active house facade',
       'Which saved facade the Home builds its street face from.', anchor='home'),

    # --- the wall panel (owned by the home board, which is the thing being
    # configured — you pick the tiles while looking at them)
    _e('panel_widgets', 'panel', 'Home board tiles',
       'Which tiles the wall panel home screen shows, and in what order. '
       'A tile with nothing to say hides itself either way.',
       page='home', anchor='board-settings', ui_marker='tile-add'),
    _e('panel_tabs', 'panel', 'Shelf buttons (old form)',
       'The wall panel shelf, as one curated list. Superseded by the board '
       'order and the hidden list below, which is what the Boards tab writes; '
       'this is still read when those are empty, so a shelf curated before '
       'v2.232.0 keeps working exactly as it did.',
       page='config', anchor='boards', ui_marker='startBoardDrag'),
    _e('panel_board_order', 'panel', 'Board order',
       'The order your boards and the app pages sit in, left to right along '
       'the wall panel shelf. Drag them into place on the Boards tab. Six or '
       'seven fit at a size a thumb can hit; the rest move into a More button, '
       'so the order decides what stays one tap away.',
       page='config', anchor='boards', ui_marker='startBoardDrag'),
    _e('panel_board_hidden', 'panel', 'Boards hidden from the shelf',
       'Boards you have switched off on the Boards tab. They still exist and '
       'still have an address — they just do not get a button on the wall '
       'panel shelf.',
       page='config', anchor='boards', ui_marker='setShelf'),
    _e('panel_house_home', 'panel', 'Use The House as Home',
       'Open the selected house experience as Home, with the Home board as fallback when 3D is unavailable.',
       page='config', anchor='boards'),
    _e('house_twin_glance', 'panel', 'House glance tiles',
       'Choose and order entity tiles with coloured icons and optional labels for the household or an enrolled panel.',
       page='house/twin', anchor='twin-glance-settings'),
    _e('house_twin_stage_radius_ft', 'panel', 'House stage radius',
       'Fade the scenery into the sky beyond this radius (30 to 1000 feet). Automatic is 120 feet beyond the farthest lot corner.',
       page='house/twin', anchor='twin-stage-settings'),
    _e('house_twin_mirror_still_hz', 'panel', 'Pool mirror refresh when still',
       'Refresh every frame or 30, 15, 10 (default), 5 or 2 times per second while the camera is still. '
       'Moving cameras refresh every frame. No effect on Low or Medium, which have no planar mirror.',
       page='house/twin', anchor='twin-stage-settings'),
    _e('house_twin_probe_cloud_s', 'panel', 'Cloud reflection refresh interval',
       'How often drifting clouds refresh what glass, water and shiny surfaces reflect: 4, 10, 30 (default) or 60 seconds. '
       'Time of day, weather and edits always refresh at once. Medium and High have probes; Low has none.',
       page='house/twin', anchor='twin-stage-settings'),
    _e('house_twin_light_looks', 'panel', 'Light colours in the twin',
       'Hold a light marker or expand its room controls to assign effect palettes or a fixed display colour. '
       'This changes only the twin, never the real light.',
       page='house/twin', anchor='twin-canvas', ui_marker='twin-canvas', item=True),
    _e('house_twin_idle_enabled', 'panel', 'House idle face',
       'Show the clock, weather and a slow house orbit after a minute. Off on desks, on on panels by default.',
       page='house/twin', anchor='twin-glance-settings'),
    _e('twin_import_limit_mb', 'panel', 'Model import size limit',
       'Maximum uploaded size in MB for one model and its textures (1 to 200, default 50).',
       page='house/editor', anchor='library-import-settings', ui_marker='library-import-limit'),
    _e('lawn_grass_type', 'panel', 'Lawn grass type',
       'Cool-season (fescue, bluegrass, rye) or warm-season (Bermuda, zoysia, St. Augustine). '
       'Choose beside Lawn in House materials, under Yard, to follow seasonal dormancy.',
       page='house/editor', anchor='menu-house-materials', ui_marker='menu-house-materials'),
    _e('twin_import_unpacked_limit_mb', 'panel', 'Unpacked model size limit',
       'Maximum unpacked size in MB for one model (1 to 1000, default 200).',
       page='house/editor', anchor='library-import-settings', ui_marker='library-import-unpacked-limit'),
    _e('house_twin_energy', 'panel', 'Energy sources',
       'Map solar, Powerwall battery, grid, house load and car charging readings, power signs and roof panels.',
       page='house/twin', anchor='twin-energy-settings'),
    _e('house_hybrid_enabled', 'panel', 'Use the new House experience',
       'Use the photographic rooms for everyone opening The House. Turn off to return to the original 3D house.',
       page='config', anchor='boards'),
    _e('panel_home_board', 'panel', 'Home board',
       'Which board the wall panel treats as home: what /home shows, where an '
       'idle panel returns to, and what the shelf Home button opens. Set it '
       'with the house marker on the Boards tab, so you can build your own '
       'home screen and hide the one that ships.',
       page='config', anchor='boards', ui_marker='makeHome'),
    # Superseded by `panel_pages`: every board carries its own grid now, and
    # these three are what the FIRST page is built from when a household has
    # never made one. They are still real settings — an un-migrated install
    # reads them — but the control that changes them is the per-board field,
    # which names the page rather than the key. `ui_marker` is what that
    # honest exception is for.
    _e('panel_grid_columns', 'panel', 'Board columns',
       'How many columns a board is divided into. Tile widths are spans of '
       'these, so 12 gives you halves, thirds, quarters and sixths. Set per '
       'board, under Boards.',
       page='home', anchor='board-settings', ui_marker="page().columns"),
    _e('ha_control', 'integrations', 'Who can control what',
       'Home Assistant device control for each role, the wall panel and unknown voices; '
       'choose which kinds need proof of who you are, or turn all device control off.',
       page='config', anchor='people', ui_marker='data-control-rules'),
    _e('panel_pages', 'panel', 'Boards',
       'Every board this household has — the wall panel\'s home screen plus '
       'any others you have made. Each one carries its own tiles, layout, '
       'grid and background, so a hallway board and a kitchen board can be '
       'genuinely different screens rather than the same screen twice.',
       page='config', anchor='boards', ui_marker='newBoard'),
    _e('panel_grid_row_height', 'panel', 'Board row height',
       'What one row of a board grid is worth, in pixels. Tile sizes are '
       'measured in these, so a 2-row tile is twice this tall. Set per board, '
       'under Boards.',
       page='home', anchor='board-settings', ui_marker="page().row_height"),
    _e('panel_tile_spans', 'panel', 'Tile sizes',
       'How much room each tile gets on its board, in columns and rows. Set on '
       'the tile itself, or by dragging its corner in Arrange.',
       page='home', anchor='board-settings', ui_marker='setSpan'),
    _e('panel_talk_greeting', 'panel', 'Tap-to-talk greeting',
       "What the room's speaker says when someone taps the mic on a wall panel's "
       "Argyle chat, before it listens. Blank uses 'How can I help?'.",
       page='config', anchor='boards'),
    _e('argyle_look', 'ai', 'Argyle look', 'The household Argyle appearance.', page='people', anchor='argyle-look'),
    _e('argyle_style', 'ai', 'How Argyle talks',
       'The household speaking style: Plain and brief, Warm, Playful or Custom.',
       page='config', anchor='people'),
    _e('argyle_style_custom', 'ai', 'Custom Argyle style',
       'A short description of how Argyle speaks to the household, never an instruction.',
       page='config', anchor='people'),
    _e('panel_talk_glow', 'panel', 'Glow while the speaker listens',
       "A soft rainbow glow around the wall panel's edges while its room's voice "
       "satellite is in a conversation, started by a tap or a wake word.",
       page='config', anchor='boards'),
    _e('panel_background', 'panel', 'Panel background',
       'The photograph the wall panel floats on. A web address, or just a '
       'phrase like "mountains at dusk" to have one found for you.',
       page='config', anchor='boards'),
    _e('panel_shipped_backgrounds', 'panel', 'Pictures for the app\'s boards',
       'A photograph for one of the boards this app ships — Chores, Meals, '
       'Trips and the rest. Those boards are not editable, but their picture '
       'is yours to choose: a web address, or a phrase like "quiet kitchen". '
       'Leave one blank and it uses the panel background.',
       page='config', anchor='boards'),
    _e('panel_theme', 'panel', 'Panel theme',
       'Light, dark, follow the device, or follow the sun. Auto matches Home '
       'Assistant while the panel is embedded in a dashboard, but falls back '
       'to the tablet outside it; Sun asks Home Assistant where the sun is, so '
       'it works the same on the wall and over the tunnel.',
       page='config', anchor='boards'),
    _e('panel_theme_sunset_offset_minutes', 'panel', 'Sunset switch offset',
       'Minutes after sunset the panel goes dark. Negative for before.',
       page='config', anchor='boards'),
    _e('panel_theme_sunrise_offset_minutes', 'panel', 'Sunrise switch offset',
       'Minutes after sunrise the panel goes light. Usually the negative of '
       'the sunset offset — the same darkness of sky comes BEFORE sunrise.',
       page='config', anchor='boards'),
    _e('panel_idle_return_seconds', 'panel', 'Return home when idle',
       'How long the wall panel sits untouched on some other page before it '
       'goes back to the home board. Zero leaves it wherever it was left.',
       page='config', anchor='boards'),
    _e('panel_screensaver_enabled', 'panel', 'Screensaver',
       'Whether the panel ever shows the idle photo slideshow at all.',
       page='config', anchor='boards'),
    _e('panel_screensaver_idle_seconds', 'panel', 'Screensaver after idle',
       'How long the panel sits untouched before it dims into the photo '
       'slideshow. Zero turns the screensaver off.',
       page='config', anchor='boards'),
    _e('panel_screensaver_source', 'panel', 'Screensaver pictures',
       'Where the slideshow pictures come from: the family\'s own Moments '
       'photos, image files in the Home Assistant media folder, or the panel '
       'wallpaper slow-panned.',
       page='config', anchor='boards'),
    _e('panel_screensaver_media_path', 'panel', 'Media folder',
       'Folder in the HA media share to scan for pictures (when the source '
       'is the media folder). Either a name inside the share (photos) or the '
       'full path (/media/photos). Empty scans the whole share.',
       page='config', anchor='boards'),
    _e('panel_screensaver_dwell_seconds', 'panel', 'Seconds per photo',
       'How long each picture holds before crossfading to the next.',
       page='config', anchor='boards'),

    # --- meals & shopping
    _e('car_dining', 'meals', 'Eating in the car',
       'Whether this family eats full meals, handheld food, snacks or nothing in the car.',
       page='meals?tab=meals', anchor='dining'),
    _e('venue_dining', 'meals', 'Eating at a venue',
       'The same question for sitting at a practice or a game.',
       page='meals?tab=meals', anchor='dining'),
    _e('grocery_weekday', 'meals', 'Shop day',
       'The day the big grocery run happens. Unset means work it out from the schedule.',
       page='meals?tab=meals', anchor='planning'),
    _e('household_headcount', 'meals', 'Cooking for',
       'How many people a normal dinner feeds. Decides how far a dish stretches '
       'and whether it makes a second night. Override any single night on the plate.',
       page='meals?tab=meals', anchor='plate'),
    _e('grocery_plan_lead_days', 'meals', 'Plan ahead by',
       'How many days before the shop to ask "how does this look?".',
       page='meals?tab=meals', anchor='planning'),
    _e('grocery_cadence_days', 'meals', 'Days between shops',
       'How many nights one grocery run has to cover. Seven for most families; '
       'set it longer and the plan covers the extra nights instead of leaving '
       'them unbought.',
       page='meals?tab=meals', anchor='planning'),
    _e('meal_week_enabled', 'meals', 'Plan the week',
       'Propose the whole span the next grocery run has to buy for.',
       page='meals?tab=meals', anchor='planning'),
    _e('propose_shopping_errands', 'meals', 'Offer a shopping trip',
       'Suggest an errand for a list that has no trip attached.',
       page='meals?tab=meals', anchor='planning'),
    _e('errand_dedicated_trip_mins', 'daily', 'Prefer errands on the way',
       'How many extra minutes a passing drive may add before a separate trip '
       'from home is worth it. Errands land on a route someone already drives '
       'unless a trip from home beats it by this much.',
       page='errands?tab=errands', anchor='errand-settings'),
    _e('errand_kids_home_margin_mins', 'daily', 'Kids home before quiet hours by',
       'Minutes before kid quiet hours a drive home carrying a kid must arrive '
       'for an errand to ride it. A kid with a timed bedtime routine must be '
       'home by its first item instead.',
       page='errands?tab=errands', anchor='errand-settings'),
    _e('errand_near_mins', 'daily', 'Near stops are one outing',
       "Errands whose places are within this many minutes' drive of each other "
       'go in one outing: the one with the tighter day or window is placed first '
       'and the others chain beside it. 0 turns it off.',
       page='errands?tab=errands', anchor='errand-settings'),
    _e('propose_invitations', 'meals', 'Notice party invitations',
       "When a child has a party on the calendar, offer to track the present.",
       page='meals?tab=meals', anchor='planning'),
    _e('walmart_search_method', 'meals', 'Finding products',
       'Search for products automatically, or just get a link to search yourself. '
       'Searching can spend the SerpApi allowance your trip planning shares.',
       page='meals?tab=meals', anchor='walmart'),
    _e('gift_lead_days', 'household', 'Present lead time',
       'How many days before a party the present has to be in hand.',
       page='occasions', anchor='gifts'),
    _e('prep_reminders_enabled', 'meals', 'Prep reminders',
       'Remind about soaking, thawing and marinating that happens outside the cook window.',
       page='meals?tab=meals', anchor='prep'),
    _e('prep_reminder_time', 'meals', 'Night-before reminder',
       'When the evening prep nudge goes out.',
       page='meals?tab=meals', anchor='prep'),
    _e('prep_morning_time', 'meals', 'Morning reminder', 'When the morning-of prep nudge goes out.',
       page='meals?tab=meals', anchor='prep'),
    _e('walmart_store_id', 'meals', 'Walmart store',
       'Localises cart links and prices to your store.',
       page='meals?tab=meals', anchor='walmart'),
    _e('walmart_impact_publisher_id', 'meals', 'Walmart affiliate publisher',
       'Only needed if the household has onboarded as an affiliate. The plain cart link needs none of it.',
       page='meals?tab=meals', anchor='walmart'),
    _e('walmart_impact_ad_id', 'meals', 'Walmart affiliate ad id',
       'Part of the same affiliate trio; leave blank unless you have onboarded.',
       page='meals?tab=meals', anchor='walmart'),
    _e('walmart_impact_campaign_id', 'meals', 'Walmart affiliate campaign',
       'Part of the same affiliate trio; leave blank unless you have onboarded.',
       page='meals?tab=meals', anchor='walmart'),

    # --- the kitchen (owned by the meals surface, not the config page)
    _e('kitchen_ovens', 'kitchen', 'Ovens',
       'How many ovens the kitchen has. Two dishes at different temperatures cannot share one.',
       page='meals?tab=meals', anchor='kitchen', ui_marker='kitchen.ovens'),
    _e('kitchen_burners', 'kitchen', 'Burners',
       'How many rings the hob has. A dish holds its ring while somebody stands at it.',
       page='meals?tab=meals', anchor='kitchen', ui_marker='kitchen.burners'),
    _e('kitchen_cooks', 'kitchen', 'Usually cooking',
       'How many pairs of hands normally cook. Hands-on work divides between them.',
       page='meals?tab=meals', anchor='kitchen', ui_marker='kitchen.cooks'),

    # --- kids & school. The school calendar is on the School page
    # (v2.499.250); the kid digest and kid quiet hours are a section of the
    # Routines view on /rhythms (v2.499.256) — they are about the child's
    # evening, beside the routines board that shows the same 🌙 cards.
    _e('kid_digest_enabled', 'kids', 'Kid evening digest',
       'A calm look at tomorrow, sent to each child in the evening.',
       page='rhythms?tab=routines', anchor='kid-evenings'),
    _e('kid_digest_time', 'kids', 'Kid digest time', 'When the evening digest goes out.',
       page='rhythms?tab=routines', anchor='kid-evenings'),
    _e('kid_digest_cutover_time', 'kids', 'Digest cutover',
       'After this time the digest talks about tomorrow rather than today.',
       page='rhythms?tab=routines', anchor='kid-evenings'),
    _e('kid_quiet_start', 'kids', 'Kid quiet hours start',
       'No push reaches a child after this time.', page='rhythms?tab=routines', anchor='kid-evenings'),
    _e('kid_quiet_end', 'kids', 'Kid quiet hours end', 'Pushes resume from here.',
       page='rhythms?tab=routines', anchor='kid-evenings'),
    _e('study_daily_calls', 'kids', 'Study aid AI calls per day',
       'How many automatic AI calls a day may build flashcards, study sheets and question pools '
       'across the household (default 20, 0 turns automatic building off). '
       'Tapped actions like Update now are not counted.', page='school', anchor='study'),
    _e('school_state', 'kids', 'School state',
       'Two-letter US state or DC for grade standards.', page='school', anchor='study'),
    _e('standards_api_key', 'kids', 'Standards API key',
       'Common Standards Project key for standards lookup; write-only.', page='school', anchor='study'),
    _e('study_eve_days_before', 'kids', 'Test-eve check days before',
       'Evenings before a test to show readiness (1 to 7, default 1).', page='school', anchor='study'),
    _e('study_review_questions', 'kids', 'Short review questions',
       'Questions in a short review (3 to 15, default 5).', page='school', anchor='study'),
    _e('school_calendar_id', 'kids', 'School calendar',
       'A district calendar whose all-day closure events mark days out of session.',
       page='school', anchor='calendar'),
    _e('school_year_start', 'kids', 'School year starts',
       'How summer is known without guessing from event titles.',
       page='school', anchor='calendar'),
    _e('school_year_end', 'kids', 'School year ends',
       'The other end of the year, so summer is known rather than guessed.',
       page='school', anchor='calendar'),
    _e('school_closed_keywords', 'kids', 'No-school keywords',
       'Words in an all-day event title that mean school is closed.',
       page='school', anchor='calendar', ui_marker='keywordFields'),
    _e('school_half_day_keywords', 'kids', 'Half-day keywords',
       'Words in an all-day event title that mean a half day or early release.',
       page='school', anchor='calendar', ui_marker='keywordFields'),
    _e('school_delayed_keywords', 'kids', 'Late-start keywords',
       'Words in an all-day event title that mean a late start or delayed opening.',
       page='school', anchor='calendar', ui_marker='keywordFields'),
    _e('school_first_day_keywords', 'kids', 'First-day-of-school keywords',
       'Words in an event title that mark the first day of the school year.',
       page='school', anchor='calendar', ui_marker='keywordFields'),
    _e('school_last_day_keywords', 'kids', 'Last-day-of-school keywords',
       'Words in an event title that mark the last day of the school year.',
       page='school', anchor='calendar', ui_marker='keywordFields'),

    # --- cars
    _e('car_battery_warn_pct', 'cars', 'Battery warning',
       'Charge level below which the car is flagged before a drive.',
       page=_DRIVE, anchor='car-alerts'),
    _e('car_fuel_warn_pct', 'cars', 'Fuel warning',
       'Tank level below which the car is flagged before a drive.',
       page=_DRIVE, anchor='car-alerts'),
    _e('car_auto_errand', 'cars', 'Auto fuel errands',
       'Propose a fuel or charge stop on a route without being asked.',
       page=_DRIVE, anchor='car-alerts'),
    _e('car_fuel_station', 'cars', 'Preferred station', 'Where a fuel stop is proposed by default.',
       page=_DRIVE, anchor='car-alerts'),

    # --- digests & nudges
    _e('tomorrow_digest_enabled', 'digests', 'Tomorrow digest',
       "An evening summary of tomorrow's driving for the parents.",
       page=_DRIVE, anchor='tomorrow-digest'),
    _e('tomorrow_digest_time', 'digests', 'Tomorrow digest time', 'When it goes out.',
       page=_DRIVE, anchor='tomorrow-digest'),
    _e('weekly_digest_enabled', 'digests', 'Weekly digest',
       'A weekly family round-up, including anything waiting in intake.'),
    _e('weekly_digest_day', 'digests', 'Weekly digest day', 'Which day it goes out.'),
    _e('weekly_digest_time', 'digests', 'Weekly digest time', 'What time it goes out.'),
    _e('proactive_watchers_enabled', 'digests', 'Proactive nudges',
       'Let the app raise unassigned events, stale proposals and approaching occasions on its own.',
       page='work?tab=mind', anchor='heads-ups'),
    _e('weather_entity', 'digests', 'Weather entity',
       'The Home Assistant entity the digests read the forecast from.'),
    _e('weather_rain_sensor', 'panel', 'Local rain sensor',
       'Optional on/off rain or precipitation rate sensor; overrides the house weather rain.',
       page='house/twin', anchor='twin-weather-settings'),
    _e('weather_wind_speed_sensor', 'panel', 'Local wind speed sensor',
       'Optional local wind speed instead of the weather entity wind.',
       page='house/twin', anchor='twin-weather-settings'),
    _e('weather_wind_direction_sensor', 'panel', 'Local wind direction sensor',
       'Optional local wind bearing in degrees clockwise from north.',
       page='house/twin', anchor='twin-weather-settings'),
    _e('weather_temperature_sensor', 'panel', 'Local outdoor temperature sensor',
       'Optional local air temperature for snow melting and surface drying.',
       page='house/twin', anchor='twin-weather-settings'),

    # --- intake
    _e('ingest_email_enabled', 'intake', 'Email intake',
       'Poll a dedicated mailbox and turn what arrives into proposals.',
       page='intake', anchor='settings'),
    _e('ingest_email_host', 'intake', 'IMAP host', 'The mail server to poll.',
       page='intake', anchor='settings'),
    _e('ingest_email_user', 'intake', 'Mailbox address', 'The dedicated address the family forwards to.',
       page='intake', anchor='settings'),
    _e('ingest_email_password', 'intake', 'App password',
       'An app password, never the account password.', page='intake', anchor='settings', ui_marker='passwordInput'),
    _e('ingest_daily_limit', 'intake', 'AI requests per day for email intake',
       'How many emails the AI may read a day (default 500). Past it, mail '
       'waits in line until midnight; nothing is skipped.',
       page='intake', anchor='ingest-daily-limit', ui_marker='ingestDailyLimit'),
    # The flip (auth arc S8). On the People surface with everything else that
    # decides who may reach the house, and DELIBERATELY next to the audit
    # report — the arc's rule is flip on evidence, so the evidence is drawn
    # beside the switch rather than remembered from another page.
    _e('auth_enforce', 'integrations', 'Enforce sign-in',
       'Off, Chauffeur only records what it would have refused (audit mode). '
       'On, every request must prove who it is: members sign in, screens '
       'pair, Argyle presents its token. Refuses to turn on while anyone '
       'would be locked out.', page='config', anchor='people'),
    # Argyle's credential (auth arc S7). On the People surface with the other
    # things that grant access, rather than in the integrations pile: what a
    # family is doing here is deciding who may reach their house.
    _e('service_token', 'integrations', 'Argyle service token',
       'The credential the Home Assistant integration presents. Paste it into '
       'the Chauffeur integration in HA after generating it.',
       page='config', anchor='people'),
    _e('bake_runner_token_hash', 'integrations', 'Bake runner token',
       'The hashed credential for the PC bake runner. Generate or revoke it beside Argyle\'s token.',
       page='config', anchor='bake-runner', ui_marker='runnerTokenSet'),
    _e('service_local_grace', 'integrations', 'Trust local requests',
       'While on, anything reaching Chauffeur from your own network without a '
       'token is treated as Argyle. Turn it off once the Home Assistant '
       'integration has its token — leaving it on means a permanently trusted '
       'network.', page='config', anchor='people'),
    _e('house_control_unexposed', 'integrations', 'Argyle controls unexposed devices',
       'Off, Argyle only switches devices exposed to Home Assistant Assist (it can always read any device). '
       'On, Argyle may control any device. Locks, alarms and garage doors always need a parent or adult.',
       page='config', anchor='people'),
    # Outbound mail (auth arc S3). Lives on the People surface, beside the
    # invite button that uses it — a family configures a sender because they
    # are trying to invite somebody, not because they set out to configure
    # mail. Its own credentials, with a toggle to mirror intake's.
    _e('smtp_use_intake', 'integrations', 'Send from the intake mailbox',
       'Reuse the intake mailbox to send invites instead of its own account. '
       'Off by default: the intake mailbox reads everything that arrives, so '
       'bounces and out-of-office replies to invites would become proposals.',
       page='config', anchor='people'),
    _e('smtp_host', 'integrations', 'SMTP host',
       'The outgoing mail server for invites and password resets.',
       page='config', anchor='people'),
    _e('smtp_port', 'integrations', 'SMTP port',
       'Usually 587 (STARTTLS) or 465 (SSL).', page='config', anchor='people'),
    _e('smtp_user', 'integrations', 'SMTP account',
       'The account that authenticates to the mail server.',
       page='config', anchor='people'),
    _e('smtp_password', 'integrations', 'SMTP password',
       'An app password, never the account password.',
       page='config', anchor='people'),
    _e('smtp_from', 'integrations', 'Send invites as',
       'The From address on invites. Most providers reject a From the '
       'account does not own, so keep it the same or a verified alias.',
       page='config', anchor='people'),
    _e('ingest_sender_defaults', 'intake', 'Sender routing',
       'Which calendar a given sender usually belongs to.', page='intake', anchor='intake-senders'),
    _e('ingest_sender_blocklist', 'intake', 'Blocked senders',
       'Addresses and domains whose mail is skipped instead of read.',
       page='intake', anchor='intake-blocked'),

    # --- integrations
    _e('sketchfab_api_token', 'integrations', 'Sketchfab API token',
       'Downloads from Sketchfab need this token; get it at sketchfab.com/settings/password.',
       page='house/editor', anchor='online-model-token'),
    _e('public_base_url', 'integrations', 'Public URL',
       'The address push notifications, invites and share links point back '
       'to — just the address, with no page after it: '
       'https://chauffeur.example.com, not .../app. Everything that uses it '
       'adds its own page, so a page here lands people on /app/app or a 404.'),
    _e('ha_base_url', 'integrations', 'Home Assistant URL', 'Where Home Assistant lives.'),
    _e('ha_browser_url', 'panel', 'Home Assistant address for the panel',
       'Where a BROWSER reaches Home Assistant, for the dashboard tile — '
       'e.g. http://homeassistant.local:8123. Leave empty when the panel '
       'is opened through Home Assistant itself, which is the only '
       'arrangement where framing a dashboard reliably works.',
       page='config', anchor='boards'),
    _e('ha_token', 'integrations', 'Home Assistant token', 'A long-lived access token.'),
    _e('ma_server_url', 'integrations', 'Music Assistant URL', 'Where Music Assistant lives.'),
    _e('ma_token', 'integrations', 'Music Assistant token',
       'A long-lived token from Music Assistant (Settings → Profile). Without '
       'it music still works through Home Assistant; with it the queue, '
       'provider filters, playlists and removable favourites appear.'),
    _e('stage_cutoffs', 'kids', 'When the kid stages change',
       'The three ages where a child moves from Sprout to Explorer to '
       'Navigator to Copilot — roughly preschool, elementary, middle and high '
       'school. Change them to match your schools.',
       page='config', anchor='growing-up'),
    _e('runway_cues_enabled', 'kids', 'Runway voice cues',
       'When a morning or bedtime runway falls genuinely behind, the child\'s '
       'room hears one short sentence through its speaker — once per stalled '
       'item, never repeating. Each child also needs a cue room picked on the '
       'Routines page; no room means no cues for that child.',
       page='routines', anchor='runway', ui_marker='saveRunwayCues'),
    _e('leave_margin_mins', 'daily', 'Leave margin',
       'Extra minutes before every departure from home: the leave-by time is '
       'the start, minus the drive, minus any arrive-early buffer, minus these '
       'minutes. The same number on the Drives list, the Schedule, the '
       'time-to-leave notifications, the wall and the kids’ leave-by.',
       page='dashboard_v2', anchor='leave-margin'),
    _e('assist_ready_buffer_mins', 'household', 'Be-ready buffer for covered rides',
       'When somebody outside the house drives, the wall says "be ready at" — '
       'the start time minus the drive from here minus these minutes. How '
       'early everyone should be standing by the door before the car arrives.',
       page=_DRIVE, anchor='outside-hands', ui_marker='assistReadyBuffer'),
    _e('announce_targets', 'integrations', 'Room announcement speakers',
       'Pin which speaker Argyle announces through in a room; unpinned rooms '
       'pick the voice satellite, then whichever player is already on.',
       page='map', anchor='announce', ui_marker='announce-pin-select'),
    _e('voice_conversation_mode', 'integrations', 'Conversation mode',
       'Voice satellites keep listening after Argyle answers, so you can reply '
       'without the wake word. Silence, a sign-off like thanks, or two turns '
       'from a voice Argyle does not know end it.',
       page='map', anchor='announce', ui_marker='voice-conversation-mode'),

    # --- AI
    _e('llm_provider', 'ai', 'Model provider',
       'Gemini, Claude, OpenAI, or a local Ollama. Everything Argyle does runs on the one chosen.'),
    _e('llm_anthropic_api_key', 'ai', 'Claude API key', 'Every call runs on this key when Claude is the provider.'),
    _e('llm_openai_api_key', 'ai', 'OpenAI API key', 'Every call runs on this key when OpenAI is the provider.'),
    _e('llm_anthropic_daily_cap', 'ai', 'Claude requests per day',
       'Billed requests per day before the app stops calling until midnight. Default 500; 0 for no cap.'),
    _e('llm_openai_daily_cap', 'ai', 'OpenAI requests per day',
       'Billed requests per day before the app stops calling until midnight. Default 500; 0 for no cap.'),
    _e('model_pool_lite', 'ai', 'Lite model pool',
       'Comma-separated ids for chat and background work; an entry may be anthropic:<id> or openai:<id>. '
       'Blank means the provider default.'),
    _e('model_pool_flash', 'ai', 'Flash model pool',
       'Comma-separated ids for heavy, Mind and vision work; prefixes as above.'),
    _e('model_pool_gemma', 'ai', 'Gemma model pool',
       'Comma-separated Gemma ids for free background volume (Gemini only).'),
    _e('llm_gemini_api_key', 'ai', 'Gemini API key',
       'The key every extraction, suggestion and chat turn runs on.'),
    _e('llm_paid_fallback_mode', 'ai', 'Paid fallback mode',
       'When the free tier is throttled, ask a parent (default), switch to the '
       'paid key automatically, or stay off. Background work always stays free.',
       page=_CONFIG, anchor='general'),
    _e('llm_paid_fallback_failures', 'ai', 'Failures before paid fallback',
       'How many foreground calls must fail in 30 minutes before asking or '
       'switching to the paid key. Default 3.', page=_CONFIG, anchor='general'),
    _e('llm_paid_fallback_daily_cap', 'ai', 'Paid fallback daily request cap',
       'Maximum paid fallback requests per local day, including failed requests. '
       'Default 300; fallback ends at local midnight.', page=_CONFIG, anchor='general'),
    _e('llm_gemini_model', 'ai', 'Gemini model', 'Overrides the default model pool.'),
    _e('web_research_enabled', 'ai', 'Web research',
       'Lets Argyle look things up on the web and answer with sources. Off '
       'means it never reaches outside the house.'),
    _e('web_research_via', 'ai', 'Research searches with',
       'Your main AI model searches the web itself (Gemini, Claude and OpenAI '
       'all can) unless you pick Brave or SerpApi. Research only ever uses '
       'the one chosen.'),
    _e('web_search_api_key', 'ai', 'Web search key',
       'Brave Search key, used only when research is set to search with '
       'Brave.'),
    _e('web_research_cap', 'ai', 'Research questions per month',
       'Hard ceiling on web research runs (default 150).'),
    _e('serpapi_reserve', 'ai', 'SerpApi reserve',
       'Calls of the shared 250/month SerpApi allowance that research may '
       'never spend — they stay for flight and gift lookups (default 100).'),
    _e('serpapi_monthly_limit', 'ai', 'SerpApi monthly allowance',
       'The plan ceiling the reserve is measured against (default 250).'),
    _e('llm_ollama_url', 'ai', 'Ollama URL', 'Where a local model server lives.'),
    _e('llm_ollama_model', 'ai', 'Ollama model', 'Which local model to call.'),
    _e('chat_suggestions_enabled', 'ai', 'Chat suggestions',
       'Offer example prompts on each page.'),
    _e('enable_ai_rules', 'ai', 'AI scheduling rules', 'Let the assistant author solver rules.',
       page=_DRIVE, anchor='routing-rules'),
    _e('enable_ai_priority_rules', 'ai', 'AI priority rules', 'The same for driver priority.',
       page=_DRIVE, anchor='priority-rules'),
    _e('suggested_routes_enabled', 'ai', 'Suggested routes',
       'Offer route ideas alongside the solved schedule.',
       page=_DRIVE, anchor='solver-behavior'),

    # --- maps & quotas
    _e('disable_mapbox', 'maps', 'Turn Mapbox off', 'Stops every Mapbox call at once.'),
    _e('disable_mapbox_matrix', 'maps', 'No travel-time matrix', 'Falls back to straight-line estimates.', ui_marker='enableMapboxMatrix'),
    _e('disable_mapbox_directions', 'maps', 'No directions', 'Stops route geometry lookups.', ui_marker='enableMapboxDirections'),
    _e('disable_mapbox_category', 'maps', 'No category search', 'Stops "find a petrol station near" lookups.', ui_marker='enableMapboxCategory'),
    _e('mapbox_matrix_limit', 'maps', 'Matrix call limit', 'Monthly cap before the app stops asking.'),
    _e('mapbox_directions_limit', 'maps', 'Directions limit',
       'Monthly cap on route geometry lookups before the app stops asking.'),
    _e('mapbox_geocode_limit', 'maps', 'Geocode limit',
       'Monthly cap on turning an address into coordinates.'),
    _e('mapbox_searchbox_limit', 'maps', 'Search limit',
       'Monthly cap on place searches, which is what trip planning uses.'),
    _e('mapbox_category_limit', 'maps', 'Category limit',
       'Monthly cap on nearby-category lookups such as fuel stations.'),
    _e('enable_mapbox_map_loads', 'maps', 'Interactive maps', 'Whether map tiles load at all.'),
    _e('mapbox_map_loads_limit', 'maps', 'Map load limit', 'Monthly cap on interactive map loads.'),
    _e('traffic_live_enabled', 'maps', 'Day-of traffic',
       'Re-price each drive with real traffic on the day: a predictive pass '
       'in the morning and a live check an hour before leaving. Two small '
       'Directions requests per drive per day; leave-by times and pushes '
       'only ever move EARLIER. Planning stays on typical times.',
       page=_DRIVE, anchor='traffic'),
    _e('traffic_morning_hour', 'maps', 'Morning traffic pass',
       'The hour (0-23) the day\'s drives get their predictive traffic '
       'estimates. Default 6.',
       page=_DRIVE, anchor='traffic'),
    _e('routing_avoid_tolls', 'maps', 'Avoid toll roads',
       'Price every drive without toll roads. Off, Mapbox happily routes '
       'over the toll road and quotes its faster time whether or not you '
       'would take it. Flipping this clears every cached drive time so the '
       'schedule re-prices under the new policy.',
       page=_DRIVE, anchor='traffic'),

    # --- solver
    _e('enable_standard_rules', 'solver', 'Scheduling rules', 'Apply the hand-written solver rules.',
       page=_DRIVE, anchor='routing-rules'),
    _e('enable_standard_priority_rules', 'solver', 'Priority rules',
       'Apply hand-written driver priority rules.',
       page=_DRIVE, anchor='priority-rules'),
    _e('load_balancing_enabled', 'solver', 'Balance the load',
       'Spread driving across parents rather than optimising route length alone.',
       page=_DRIVE, anchor='solver-behavior'),
    _e('load_balancing_metric', 'solver', 'Balance by',
       'Whether fairness is measured in trips or in minutes.',
       page=_DRIVE, anchor='solver-behavior'),
    _e('chore_status_tiers', 'solver', 'Chore status tiers',
       'The point thresholds behind the chore status colours.',
       page='chores', anchor='tiers', ui_marker='statusTiersEditor'),
    _e('routine_status_tiers', 'solver', 'Routine status tiers',
       'The streak thresholds behind the routine status colours.',
       page='routines', anchor='tiers', ui_marker='statusTiersEditor'),
    # The two whole-feature switches. Both on the CHORES page, beside the
    # economy each one belongs to.
    _e('critters_enabled', 'kids', 'Critters',
       'Turn the critter game on or off for the whole family. Off hides every '
       'critter, the arena and the pet tiles from the wall and the app; '
       'nothing is deleted and XP keeps adding up, so turning it back on '
       'finds every pet where it was.',
       page='chores', anchor='petxp'),
    _e('rewards_enabled', 'kids', 'Rewards',
       'Turn the rewards store and family goals on or off, for a break. Off, '
       'nobody can ask for a reward or pledge points, and the wall and app '
       'stop showing them. Points keep adding up and nothing is deleted.',
       page='chores', anchor='rewards'),
    # Pet xp. All three live on the CHORES page because that is where the
    # economy is already tuned, even though routines mint too -- one home for
    # the rates beats two half-homes.
    _e('pet_xp_per_chore_point', 'kids', 'Pet XP per chore point',
       'How much pet experience a verified chore mints, per point it is worth. '
       'Separate from points: a chore pays both, and xp never becomes points.',
       page='chores', anchor='petxp'),
    _e('pet_xp_per_routine', 'kids', 'Pet XP per routine',
       'Experience for ticking off one routine item. Once per item per day, '
       'however many times it is tapped.',
       page='chores', anchor='petxp'),
    _e('pet_xp_routine_all_bonus', 'kids', 'Pet XP for a full routine day',
       'A bonus the first time every routine due today is done.',
       page='chores', anchor='petxp'),
    _e('pet_xp_daily_grant', 'kids', 'Daily pet XP for everyone',
       'A small amount of pet experience every member gets each day just for '
       'using the app, so adults with no chores can play too.',
       page='chores', anchor='petxp'),
    _e('pet_pvp_enabled', 'kids', 'Battles between family',
       'Whether children may challenge each other. Off, only the practice '
       'opponents remain. Family battles are always level-matched.',
       page='chores', anchor='petxp'),
    _e('pet_pvp_pair_cap', 'kids', 'Family battles a day',
       'How many battles between the same two people pay experience each day.',
       page='chores', anchor='petxp'),
    _e('pet_pve_daily_cap', 'kids', 'Rewarded battles a day',
       'How many battles pay experience each day. Past it the fight still '
       'happens and the replay still plays -- only the reward stops.',
       page='chores', anchor='petxp'),

    # --- The Mind ---
    _e('fun_offers_enabled', 'mind', 'Bring up ideas',
       'Let Argyle bring up a shared idea on home.', page='work?tab=mind', anchor='fun-offers'),
    _e('fun_offers_per_week', 'mind', 'How many a week',
       'At most this many a week. Nothing on packed or hard days.', page='work?tab=mind', anchor='fun-offers'),
    _e('fun_memories_enabled', 'mind', 'Photo memories',
       'Let Argyle bring up a photo from this week in an earlier year.', page='work?tab=mind', anchor='fun-offers'),
    _e('mind_enabled', 'mind', 'The Mind',
       'Argyle watches whole-family state and keeps a small set of noticed '
       'insights. Off means completely off — no reads, no LLM calls.', page='work?tab=mind', anchor='mind-general'),
    _e('mind_wake_start', 'mind', 'Wakes at',
       'The Mind only thinks between these times (default 06:00).', page='work?tab=mind', anchor='mind-general'),
    _e('mind_wake_end', 'mind', 'Sleeps at',
       'Thinking stops here (default 22:00). Equal times = always awake.', page='work?tab=mind', anchor='mind-general'),
    _e('mind_think_cadence_min', 'mind', 'Thinks every (minutes)',
       'How often the deep reflection runs while awake (default 60).', page='work?tab=mind', anchor='mind-general'),
    _e('mind_sentinel_cadence_s', 'mind', 'Listens every (seconds)',
       'How often changed state is checked for noticings (default 120).', page='work?tab=mind', anchor='mind-general'),
    _e('mind_max_insights', 'mind', 'Insights kept',
       'The most insights shown at once; the Mind curates down to this (default 7).',
       page='work?tab=mind', anchor='mind-general'),
    _e('mind_cap_think', 'mind', 'Daily think cap',
       'Hard ceiling on deep-think LLM calls per day (default 20).', page='work?tab=mind', anchor='mind-general'),
    _e('mind_cap_sentinel', 'mind', 'Daily listen cap',
       'Hard ceiling on sentinel LLM calls per day (default 400).', page='work?tab=mind', anchor='mind-general'),
    _e('mind_cap_promote', 'mind', 'Daily promote cap',
       'Hard ceiling on urgency-check LLM calls per day (default 50).', page='work?tab=mind', anchor='mind-general'),
    _e('mind_cap_handle', 'mind', 'Daily handle cap',
       'Hard ceiling on Handle-it proposal runs per day (default 30).', page='work?tab=mind', anchor='mind-general'),
    _e('mind_direct_categories', 'mind', 'Graduated categories',
       'Insight categories approved for direct delivery (phase B). Empty until '
       'you graduate one from the Mind page.', page='work?tab=mind', anchor='mind-general'),
    _e('situation_cap_notes', 'mind', 'Daily status-note cap',
       "Hard ceiling on the one-line status notes Argyle writes when a finding, insight, "
       "thread or mission changes (default 60). Over the cap the card shows the plain facts.",
       page='work?tab=mind', anchor='mind-general'),
    _e('ask_cap_drafts', 'mind', 'Daily ask-draft cap',
       "Hard ceiling on drafted asks per day (default 40). Over the cap a template draft is used.",
       page='work?tab=mind', anchor='mind-general'),
    _e('reply_cap_reads', 'mind', 'Daily reply-reading cap',
       "Hard ceiling on replies Argyle reads from the family mailbox per day (default 40). Over the cap "
       "a reply is filed on its thread unread, and the card says to read it.",
       page='work?tab=mind', anchor='mind-general'),

    # --- Missions (a multi-step agent loop on the paid pro model) ---
    _e('missions_enabled', 'missions', 'Missions',
       'Argyle can work multi-step missions (research, compare, draft, '
       'propose) on the paid pro model. Off means completely off — no LLM '
       'calls, no ticks.', page='work?tab=projects', anchor='missions-settings'),
    _e('llm_gemini_paid_api_key', 'missions', 'Paid Gemini API key',
       'Billed key used ONLY by missions (the pro pool). Regular Chauffeur '
       'traffic stays on the free key.', page='work?tab=projects', anchor='missions-settings'),
    _e('model_pool_pro', 'missions', 'Pro model pool',
       'Comma-separated pro models missions may use '
       '(default gemini-4-carbon, gemini-4-argon, gemini-3.1-pro-preview).', page='work?tab=projects', anchor='missions-settings'),
    _e('mission_cap_lookups', 'missions', 'Page look-ups per mission',
       'Pages one mission may look up for a board (default 30).', page='work?tab=projects', anchor='missions-settings'),
    _e('mission_cap_finds', 'missions', 'Finds per mission',
       'Option searches one mission may run (default 6).', page='work?tab=projects', anchor='missions-settings'),
    _e('find_check_seconds', 'missions', 'Seconds to check option pages',
       'Wall-clock page-check allowance after each option search (default 90).', page='work?tab=projects', anchor='missions-settings'),
    _e('board_rounds_per_day', 'missions', 'Board rounds per day',
       'Household allowance for more options on boards (default 6). Children can ask a parent for another round.', page='work?tab=projects', anchor='missions-settings'),
    _e('mission_cap_launch', 'missions', 'Daily launch cap',
       'Missions that may be started per day (default 3).', page='work?tab=projects', anchor='missions-settings'),
    _e('mission_step_cap', 'missions', 'Steps per mission',
       'LLM calls one mission may spend before it must stop (default 40).',
       page='work?tab=projects', anchor='missions-settings'),
    _e('mission_cap_pro_calls', 'missions', 'Daily pro-call cap',
       'Total paid-model calls per day across all missions (default 120).',
       page='work?tab=projects', anchor='missions-settings'),
    _e('thread_cap_photo_reads', 'missions', 'Daily photo-read cap',
       'Hard ceiling on photos Argyle reads off a thread per day (default 20). Over the cap a photo is '
       'kept but not read.',
       page='work?tab=projects', anchor='missions-settings'),
    _e('contact_first_name', 'missions', 'Contact card: first name',
       "The family's own contact details, filled once. A mission releases them to a site only after a parent "
       "approves that site, once per mission.",
       page='work?tab=projects', anchor='contact-card'),
    _e('contact_last_name', 'missions', 'Contact card: last name', "The family's surname as a site's form would want it. Released only per site per mission, after a parent approves.", page='work?tab=projects', anchor='contact-card'),
    _e('contact_email', 'missions', 'Contact card: email', "The household email a site may write to. Released only per site per mission, after a parent approves.", page='work?tab=projects', anchor='contact-card'),
    _e('contact_phone', 'missions', 'Contact card: phone', "The household phone a site may call or text. Released only per site per mission, after a parent approves.", page='work?tab=projects', anchor='contact-card'),
    _e('contact_street', 'missions', 'Contact card: street', "The street address a technician would come to. Released only per site per mission, after a parent approves.", page='work?tab=projects', anchor='contact-card'),
    _e('contact_apt', 'missions', 'Contact card: apt / suite', "Apartment, suite or unit, if any. Released with the street address, per site per mission.", page='work?tab=projects', anchor='contact-card'),
    _e('contact_city', 'missions', 'Contact card: city', "The city of the household address. Released only per site per mission, after a parent approves.", page='work?tab=projects', anchor='contact-card'),
    _e('contact_state', 'missions', 'Contact card: state', "The state or province of the household address. Released only per site per mission, after a parent approves.", page='work?tab=projects', anchor='contact-card'),
    _e('contact_zip', 'missions', 'Contact card: ZIP', "The ZIP or postal code of the household address. Released only per site per mission, after a parent approves.", page='work?tab=projects', anchor='contact-card'),
    _e('contact_preferred', 'missions', 'Contact card: preferred contact',
       'How the household prefers a site to reach it: text, email or phone. Released per site per mission like the rest of the card.', page='work?tab=projects', anchor='contact-card'),
    _e('missions_captcha_attempts', 'missions', 'Let Argyle attempt human-verification checks',
       "Off by default. On, a browse may tick a CAPTCHA checkbox and try at most two image challenges, then hands "
       "the page to you.",
       page='work?tab=projects', anchor='browse'),
    _e('missions_submit_enabled', 'missions', 'Argyle may book and submit forms with your approval',
       "On by default. A browse that reaches a Book, Confirm, Submit or Send button stops and asks; a parent taps Book it and the "
       "browser presses once. Payment is never pressed, on or off. Off: the browser stops at such a button and hands you the page.",
       page='work?tab=projects', anchor='browse'),
    _e('mission_cap_browse_turns', 'missions', 'Daily browse-turn cap',
       "Hard ceiling on browser actions Argyle takes per day across missions (default 400), billed on the paid key.",
       page='work?tab=projects', anchor='browse'),

    # --- Threads (open loops with people outside the family) ---
    _e('thread_stall_days', 'threads', 'Stalls after (days)',
       'How many days of no movement before an open thread counts as quiet '
       'and becomes a finding (default 7). A thread with a next-action date '
       'in the past stalls immediately regardless of this.',
       page='work?tab=projects', anchor='threads-settings'),

    # --- Negotiation (the smallest change that makes a day work) ---
    _e('negotiation_enabled', 'negotiation', 'Look for deals',
       'When a day cannot be covered, work out what would fix it before saying '
       'so. Off means findings go back to reporting the conflict.', page='work?tab=mind', anchor='negotiation'),
    _e('negotiation_sweep_budget', 'negotiation', 'Background tries',
       'How many re-solves one background sweep may spend looking for a deal '
       '(default 8). The sweep runs unattended, so this is kept small.',
       page='work?tab=mind', anchor='negotiation'),
    _e('negotiation_deep_budget', 'negotiation', 'On-demand tries',
       'How many re-solves a Find a way tap may spend (default 40). Somebody '
       'is waiting on purpose, so it goes further down the same queue.',
       page='work?tab=mind', anchor='negotiation'),
    _e('negotiation_shift_mins', 'negotiation', 'How far a thing may move',
       'The minute steps a deal may ask an event to move, smallest first '
       '(default 15 then 30).', page='work?tab=mind', anchor='negotiation'),
    _e('negotiation_solve_seconds', 'negotiation', 'Seconds per try',
       'Time limit on each re-solve (default 2). The daily solve gets five; a '
       'negotiation runs many in one question.', page='work?tab=mind', anchor='negotiation'),

    # --- Programs (an ambition with a plan attached) ---
    _e('programs_enabled', 'programs', 'Programs',
       'Find real plans for what people want to do, claim the time, and count '
       'what happens. Off means no asks, no re-baselining and no findings.',
       page='work?tab=projects', anchor='programs-settings'),
    _e('programs_ask_grace_hours', 'programs', 'Ask after (hours)',
       'How long after a practice window ends before asking whether it '
       'happened (default 2). Quiet hours are always honoured on top of this.',
       page='work?tab=projects', anchor='programs-pacing'),
    _e('programs_rebaseline_days', 'programs', 'Look back (days)',
       'How far back the check for a struggling program looks (default 21).',
       page='work?tab=projects', anchor='programs-pacing'),
    _e('programs_rebaseline_cooldown_days', 'programs', 'Re-baseline at most every (days)',
       'The minimum gap between two timeline stretches, so a plan cannot '
       'chatter about bending (default 14).', page='work?tab=projects', anchor='programs-pacing'),
    _e('programs_generate_enabled', 'programs', 'Make a plan when none is found',
       'When research turns up no published program for an aim, let the app '
       'write one and label it as made by the app (default on). Off means '
       'those programs claim practice time and carry no plan at all.',
       page='work?tab=projects', anchor='programs-settings'),
    _e('program_lessons_enabled', 'programs', 'Lesson scripts',
       'Write lesson scripts in a per-program job on the library page, with '
       'a nightly retry — the session still shows its plain steps with this off '
       '(default on).', page='work?tab=projects', anchor='lessons'),
    _e('lesson_max_attempts', 'programs', 'Tries per lesson',
       'How many times the library page job and nightly retry may spend a model call on one lesson that '
       'keeps failing before it stops and leaves the plain steps (default 3, '
       '1-20). Outages, quota and paused models never count. Regenerate on '
       'the lesson starts the count over.', page='work?tab=projects', anchor='lessons'),
    _e('lesson_pool', 'programs', 'Lesson writing model',
       'Which model pool writes lesson scripts: best available (Flash first, then Lite, then Gemma; default) or '
       'low cost (Gemma first). Used when a program is created, by Write lessons and Regenerate, and by the nightly retry.',
       page='work?tab=projects', anchor='lessons'),
    _e('lesson_help_daily_cap', 'programs', 'Questions a day during a session',
       'How many times anybody in the house may tap Explain this inside a '
       'lesson before the app stops answering for the day (default 20). '
       'Zero switches it off. Nothing asked or answered is ever recorded.',
       page='work?tab=projects', anchor='lessons'),
    _e('programs_research_pages', 'programs', 'Pages to read',
       'How many real pages a curation run reads before proposing a plan '
       '(default 4). One run per program, cached for its life.',
       page='work?tab=projects', anchor='programs-pacing'),
]

BY_KEY: Dict[str, dict] = {e['key']: e for e in ENTRIES}
GROUP_TITLES = {g: (icon, title) for g, icon, title in GROUPS}


def audit() -> dict:
    """Which keys the registry has drifted away from.

    Called by a test. A registry that quietly falls behind the model is worse
    than no registry at all, because the index would then claim to be complete
    while hiding whatever was added last.
    """
    from models.schemas import Settings
    # The structured rulebook has its own strict validator and save endpoint.
    # The old schema field remains readable for migration, with no editor.
    # Structured display preferences have a dedicated store and endpoint, like
    # the control rulebook; they never invalidate schedules on a display save.
    model = (set(Settings.model_fields) - {'panel_allow_unsafe_controls'}) | {'twin_import_limit_mb', 'twin_import_unpacked_limit_mb', 'ha_control', 'house_twin_glance', 'house_twin_idle_enabled', 'house_twin_energy', 'house_twin_light_looks', 'house_twin_stage_radius_ft', 'house_twin_mirror_still_hz', 'house_twin_probe_cloud_s'}
    listed = set(BY_KEY)
    # These feature-owned values use the shared validator, not Settings.
    model |= {'house_watch_' + k for k in ('enabled','sensitivity','quiet_start','quiet_end','adults')}
    return {'missing': sorted(model - listed), 'stale': sorted(listed - model)}


def _camel(key: str) -> str:
    head, *rest = key.split('_')
    return head + ''.join(w[:1].upper() + w[1:] for w in rest)


def _markup_only(body: str) -> str:
    """A template with everything a person cannot operate taken out.

    A key that only appears inside `<script>` is LOADED and SAVED by a page,
    not CHANGED on it: config.html carried `llm_provider` and the three model
    keys that way for months — read on load, re-posted on every save, and not
    one control on screen — and the audit called them reachable because the
    word was in the file. Comments go too (HTML and Jinja): a note saying a
    setting moved away is the opposite of a control for it. What is left is
    markup, where an Alpine binding (`x-model="llmProvider"`) or a visible
    label is the only way a key can show up.
    """
    import re
    body = re.sub(r'<script\b[^>]*>.*?</script>', ' ', body, flags=re.S | re.I)
    body = re.sub(r'<style[^>]*>.*?</style>', ' ', body, flags=re.S | re.I)
    body = re.sub(r'<!--.*?-->', ' ', body, flags=re.S)
    body = re.sub(r'{#.*?#}', ' ', body, flags=re.S)
    return body


_CALL_TOKEN = None


def _drawer_spans(body: str, tab: str = None):
    """Where each `{% call settings_drawer(...) %}` ... `{% endcall %}` sits.

    Call blocks nest (a drawer holds `settings_section` calls), so the
    matching endcall is found by depth rather than by the first one.

    `tab` narrows to the drawers that serve that page tab (a drawer names
    its tabs, space separated, as its first argument)."""
    import re
    global _CALL_TOKEN
    if _CALL_TOKEN is None:
        _CALL_TOKEN = re.compile(r'{%-?\s*(call\b[^%]*?|endcall)\s*-?%}')
    spans, stack = [], []
    for m in _CALL_TOKEN.finditer(body):
        tok = m.group(1).strip()
        if tok == 'endcall':
            if stack:
                start, is_drawer = stack.pop()
                if is_drawer:
                    spans.append((start, m.end()))
        else:
            mine = 'settings_drawer(' in tok
            if mine and tab:
                named = re.match(r"call\s+settings_drawer\(\s*['\"]([^'\"]*)", tok)
                mine = bool(named) and tab in named.group(1).split()
            stack.append((m.start(), mine))
    return spans


def _anchor_at(body: str, anchor: str):
    """Where an anchor is declared: a literal `id="..."`, or the section a
    `settings_section('...')` call stamps with that id at render time."""
    import re
    return (re.search(r'(?<![\w-])id="%s"' % re.escape(anchor), body)
            or re.search(r"settings_section\(\s*'%s'" % re.escape(anchor), body))


def audit_ui(templates_dir: str = None) -> dict:
    """Which registered settings have no way to change them by hand.

    This is the guarantee that nothing gets LOST while settings migrate off
    the config page. The registry says where each setting lives; this checks
    the claim by looking for the key — or its camelCase Alpine binding — in
    that page's template. A registry entry pointing at a page that does not
    actually carry the control is exactly the silent failure the index would
    otherwise hide, and it is worse than the old 5,631-line page: there, at
    least, everything really was on it.

    Ran once at the start of the migration and found SIX settings with no UI
    anywhere at all (sides per plate, dessert, the three prep-reminder keys,
    and the Walmart store id) — none of which the move introduced. They had
    simply never had a hand path.
    """
    import os
    import re
    base = templates_dir or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'templates')
    cache = {}

    def _read(rel, seen):
        """A template PLUS everything it includes.

        Following `{% include %}` is not optional: shared editors are how this
        app surfaces several settings (the status-tier editor is one component
        included by both Chores and Routines), and an audit that stopped at the
        page file reported those as unreachable when they are on screen. A
        false alarm here trains people to ignore the audit, which costs more
        than the audit is worth.
        """
        if rel in seen:
            return ''
        seen.add(rel)
        try:
            with open(os.path.join(base, rel), encoding='utf-8') as fh:
                body = fh.read()
        except OSError:
            return ''
        body = _markup_only(body)
        return re.sub(r"{%-?\s*include\s+'([^']+)'[^%]*%}",
                      lambda m: _read(m.group(1), seen), body)

    # `page` is the ROUTE a setting is linked to (`meals#planning`), and for
    # most destinations the template is that word plus `.html`. Not for all of
    # them: /meals and /lists are one template with two modes (see the header
    # of shopping.html), so the audit has to be told where to read. Kept as a
    # map of exceptions rather than importing main.py's routing table, which
    # would drag the whole app into a test that only wants to read files.
    PAGE_TEMPLATES = {'meals': 'shopping.html', 'lists': 'shopping.html', 'house/twin': 'house_twin.html', 'house/editor': 'house_editor.html',
                      'dashboard_v2': 'dashboard.html'}

    def _text(page):
        base = page.split('?')[0]
        if base not in cache:
            cache[base] = _read(PAGE_TEMPLATES.get(base, f'{base}.html'), set())
        return cache[base]

    missing = []
    for e in ENTRIES:
        body = _text(e['page'])
        if not body:
            missing.append({**e, 'why': f"no template for page '{e['page']}'"})
            continue
        # Tab-scoped entries answer to the drawer that serves their tab; an
        # entry with no tab on a multi-tab page (it lives on some other tab,
        # outside any drawer) is not this rule's business.
        tab = e['page'].partition('?tab=')[2] or None
        spans = [] if (not tab and re.search(r'<[^>]*\sdata-page-tab="', body)) else _drawer_spans(body, tab)
        # Item preferences belong on the interactive object, per the UI guide;
        # their marker and deep-link target are still checked below.
        if spans and not e.get('item') and e['page'].split('?')[0] != 'config':
            if e['anchor'] == 'general':
                missing.append({**e, 'why': f"a drawer page needs a real anchor (on '{e['page']}')"})
                continue
            at = _anchor_at(body, e['anchor'])
            if at and not any(a <= at.start() < b for a, b in spans):
                missing.append({**e, 'why': f"#{e['anchor']} sits outside the settings drawer on '{e['page']}'"})
                continue
        # Word-boundary match so `kitchen_ovens` is not satisfied by a comment
        # mentioning `kitchen_ovens_limit`, and the camelCase form catches the
        # Alpine bindings the config page is written in.
        needles = [e['key'], _camel(e['key'])]
        if e.get('ui_marker'):
            needles = [e['ui_marker']]
        pat = re.compile(r'\b(%s)\b' % '|'.join(re.escape(n) for n in needles))
        if not pat.search(body):
            missing.append({**e, 'why': f"not found on '{e['page']}'"})
            continue
        # The ANCHOR has to exist too, or the deep link drops the reader at the
        # top of the page to hunt. This is the half the first version missed:
        # grepping a template proves a control EXISTS, not that anything can
        # get you to it — and the settings drawer spent a version nested inside
        # an unrelated panel, so every link landed on a hidden element.
        if e['anchor'] != 'general' and not _anchor_at(body, e['anchor']):
            missing.append({**e,
                            'why': f"no #{e['anchor']} target on '{e['page']}'"})
    return {'unreachable': missing}


def index(values: dict = None) -> List[dict]:
    """Every setting, grouped, with its current value — the one place to look.

    Values are included so the index answers "what is it set to" without a
    round trip to the owning page. Secrets are never returned as values, only
    as whether-they-are-set: an index is a findability tool and has no business
    being a second place a token can leak from.
    """
    vals = values if values is not None else {}
    out = []
    for group, icon, title in GROUPS:
        rows = []
        for e in ENTRIES:
            if e['group'] != group:
                continue
            raw = vals.get(e['key'])
            secret = any(w in e['key'] for w in ('token', 'password', 'api_key'))
            rows.append({**e,
                         'value': ('set' if raw else 'not set') if secret else raw,
                         'is_secret': secret})
        if rows:
            out.append({'group': group, 'icon': icon, 'title': title, 'settings': rows})
    return out


def search(term: str, values: dict = None) -> List[dict]:
    """Label, key and help text are all searched, which is why `help` has to
    contain the words a person would actually type — somebody looking for the
    oven will type "oven", not "kitchen_ovens"."""
    low = (term or '').strip().lower()
    if not low:
        return index(values)
    hits = []
    for grp in index(values):
        rows = [s for s in grp['settings']
                if low in s['label'].lower() or low in s['key'].lower()
                or low in (s['help'] or '').lower()]
        if rows:
            hits.append({**grp, 'settings': rows})
    return hits


def owner(key: str) -> Optional[dict]:
    e = BY_KEY.get(key)
    return {'page': e['page'], 'anchor': e['anchor']} if e else None
