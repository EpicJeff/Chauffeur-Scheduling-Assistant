"""Trust tiers and the default-deny guard (the auth arc, slice S1).

Full brief: `docs/auth_design.md`. The state this replaces: the app is
published publicly by the cloudflared add-on with no Cloudflare Access, 417
routes are registered, and five of them check anything at all. The only thing
in front of the family's messages, schedules, home address and photos is that
nobody has guessed the hostname.

Three properties are load-bearing here, and all three are about not breaking
the house on the way to locking it:

  1. **Default deny, but only once we know the table is right.** Every route
     is classified in `RULES` below and `resolve()` returns None for anything
     unmatched. A test fails on any unclassified route, so the next route
     somebody adds cannot be public by accident — which is exactly how this
     state was reached. That discipline is `settings_registry.audit()`'s,
     pointed at routes instead of settings.

  2. **Audit mode first.** With `auth_enforce` off (the default, and the only
     behaviour S1 ships) the guard refuses NOTHING. It records what it would
     have refused, so the family can use the house normally — the wall panel
     at 6am, phones, Argyle, the Android share sheet — and the record says
     which real callers the table got wrong. Flipping to enforce before that
     evidence exists means discovering the panel cannot reach its board on a
     school morning.

  3. **A tier is a SET, not a rank.** The kiosk pages are read by a parent in
     a browser AND by a panel bolted to a wall; `/api/chat` is Argyle's and
     nobody else's. Ranking those on one axis forces a lie in one direction or
     the other, so a rule names exactly who may call it.

Identity is resolved but NOT yet enforced or derived from — S2 makes the token
the identity everywhere and stops trusting the client-asserted member id the
PWA sends today.
"""
import hashlib
import hmac
import time
from typing import Optional

# --- tiers ------------------------------------------------------------------

PUBLIC = 'public'    # no proof; the tier IS the allowlist
MEMBER = 'member'    # a signed-in family member
PARENT = 'parent'    # a member whose role is parent
DEVICE = 'device'    # an enrolled wall panel: a place, not a person
SERVICE = 'service'  # the HA component / agent stack

# Allow-sets, named for what they mean rather than built ad hoc at each rule.
ANYONE = frozenset()                              # public
SIGNED_IN = frozenset({MEMBER, PARENT})           # any family member
WALL = frozenset({MEMBER, PARENT, DEVICE})        # people and panels
WALL_OR_SERVICE = frozenset({MEMBER, PARENT, DEVICE, SERVICE})
PARENTS = frozenset({PARENT})                     # admin
ROBOTS = frozenset({SERVICE, PARENT})             # Argyle, and a human debugging it

# --- the table --------------------------------------------------------------
# (method_or_ANY, path_template_or_prefix, allowed_tiers)
#
# Matched in order, first hit wins, so a specific rule sits above the prefix it
# carves out of. A path ending in '*' is a prefix match on the ROUTE TEMPLATE
# (e.g. '/api/members/{member_id}/auth'), never on the concrete path — matching
# raw paths would make a member id containing a slash into an auth decision.
ANY = '*'

RULES = [
    # This route checks its own bearer token.
    ('GET', '/api/usage/records', ANYONE, None),
    ('POST', '/api/usage', WALL, None),
    ('POST', '/api/me/argyle_home', SIGNED_IN, None),
    ('POST', '/api/me/argyle_home/open', SIGNED_IN, 'chat.agent'),
    ('POST', '/api/me/nav_app', SIGNED_IN, None),
    ('GET', '/api/schedule/directions', WALL, 'calendar.events'),
    # Event visibility is checked in the handler, with a non-disclosing 404.
    ('GET', '/api/argyle/route_map', SIGNED_IN, None),
    ('GET', '/api/argyle/meal', SIGNED_IN, 'meals.plan'),
    ('GET', '/api/me/kept_cards', SIGNED_IN, 'chat.agent'),
    ('POST', '/api/me/kept_cards', SIGNED_IN, 'chat.agent'),
    ('DELETE', '/api/me/kept_cards/{card_id}', SIGNED_IN, 'chat.agent'),
    ('POST', '/api/me/kept_cards/{card_id}/refresh', SIGNED_IN, 'chat.agent'),
    ('POST', '/api/me/card_proposal', SIGNED_IN, 'chat.agent'),
    ('POST', '/api/me/card_offer', SIGNED_IN, 'chat.agent'),
    # --- public: the things that must answer before anyone can sign in ------
    (ANY, '/health', ANYONE, None),
    (ANY, '/manifest.json', ANYONE, None),
    # HA's icon-shape chunks, proxied for the REAL ha-icon the hosted
    # built-in cards render — it fetches them relative to the page. The
    # content is SVG path data, the same files HA serves any browser before
    # sign-in; nothing about the household rides in an icon's outline.
    ('GET', '/static/mdi/{fname}', ANYONE, None),
    # Same class: HA's fingerprinted UI translation files, fetched
    # page-relative by the borrowed frontend chunks. Strings, served to any
    # browser by HA itself before sign-in.
    ('GET', '/static/translations/{path:path}', ANYONE, None),
    # The vector family map's font glyphs (main.map_glyphs): outlines of
    # Noto Sans, the same files any browser fetches before sign-in.
    ('GET', '/static/vendor/map-style/glyphs/{fontstack}/{glyph_range}.pbf', ANYONE, None),
    (ANY, '/sw.js', ANYONE, None),
    (ANY, '/api/vapid_public_key', ANYONE, None),
    # Sign-in itself. `/auth` mints the token, so it cannot require one; it is
    # the single most attackable route in the app and S4 gives it persistent,
    # per-IP rate limiting to match.
    ('POST', '/api/members/{member_id}/auth', ANYONE, None),
    # The picker's data (S8, Decision 4 built at last). ANYONE in the TABLE,
    # gated in the HANDLER: `_gate_family_listing` answers a caller with any
    # tier, or anonymous on trusted ground (vouched device / LAN / ingress) —
    # which is the only place the faces picker exists any more. Off trusted
    # ground the front door is the login page, which needs no list. The tier
    # table cannot express "trusted ground", so the handler owns the rest.
    (ANY, '/api/library', SIGNED_IN, None),
    (ANY, '/api/library/*', SIGNED_IN, None),
    ('GET', '/api/members', ANYONE, None),
    ('GET', '/api/drivers', ANYONE, None),
    # "Where am I standing?" — one boolean about the caller's own ground,
    # which is how the PWA picks its front door. Open like this-device: the
    # answer contains nothing the request did not arrive with.
    ('GET', '/api/account/ground', ANYONE, None),
    # Accounts (S3). All public by necessity — every one of these is reached
    # by somebody who has no credential yet, which is the entire point of
    # them. Their protection is the token in the link, not a tier:
    #   * `/account/set-password` + `/api/account/link` carry a single-use,
    #     expiring token that only we could have mailed to that address.
    #   * `/api/account/login` is the front door.
    #   * `/api/account/forgot` answers identically whether or not the address
    #     exists, so it leaks nothing to probe.
    # `/api/members/{id}/invite` is NOT here — issuing an account is
    # administration and stays parent-only under the members rules below.
    (ANY, '/account/set-password', ANYONE, None),
    ('GET', '/api/account/link/{token}', ANYONE, None),
    # First-run: both are guarded by the INGRESS check inside the handler,
    # not by a tier — the whole point is that they answer to somebody who has
    # no account yet. `/setup` reports only whether a household is claimed and
    # which parents exist by name, and `/claim` closes permanently the moment
    # one parent holds a password.
    ('GET', '/api/account/setup', ANYONE, None),
    ('POST', '/api/account/claim', ANYONE, None),
    # Echoes back only the caller's OWN headers; says nothing about the
    # household. Open so it can answer when nothing else will.
    ('GET', '/api/account/env', ANYONE, None),
    # Pairing (S6). The two the DEVICE calls are open by necessity — a screen
    # with no credential is exactly who calls them — and neither grants
    # anything on its own: the request only produces a code somebody still has
    # to approve, and the status poll is keyed on a device id the screen
    # minted and nobody else knows. Approval itself is parent-only, below.
    ('POST', '/api/account/devices/pair-request', ANYONE, None),
    ('GET', '/api/account/devices/pair-status', ANYONE, None),
    # "What am I called?", answered for the caller's OWN device and nothing
    # else. Open for the same reason as the two above: the id in the header is
    # one the screen minted, so the answer contains nothing it did not arrive
    # with, and a wall panel naming itself to Music Assistant has no
    # credential to offer. Deliberately NOT under /api/account/devices/, which
    # is the parent-only list a lost tablet gets revoked from.
    ('GET', '/api/account/this-device', ANYONE, None),
    # The device list is where a lost tablet gets revoked, so it is admin —
    # as is saying yes to a screen, and minting Argyle's credential.
    (ANY, '/api/account/devices', PARENTS, None),
    (ANY, '/api/account/devices/*', PARENTS, None),
    ('POST', '/api/account/service-token', PARENTS, None),
    ('GET', '/api/account/runner-token', PARENTS, None),
    ('POST', '/api/account/runner-token', PARENTS, None),
    ('DELETE', '/api/account/runner-token', PARENTS, None),
    ('POST', '/api/account/set-password', ANYONE, None),
    ('POST', '/api/account/login', ANYONE, None),
    ('POST', '/api/account/forgot', ANYONE, None),

    # --- parent-only: administration and anything that hands over the house --
    # These are the routes where "open" was worth a whole compromise.
    (ANY, '/api/download_db', PARENTS, None),
    (ANY, '/api/debug_db', PARENTS, None),
    (ANY, '/api/debug/*', PARENTS, None),
    (ANY, '/api/admin/*', PARENTS, None),
    (ANY, '/api/test/*', PARENTS, None),
    (ANY, '/api/cache/*', PARENTS, None),
    (ANY, '/api/members/{member_id}/pin/clear', PARENTS, None),
    (ANY, '/api/members/{member_id}/pin', SIGNED_IN, None),   # own PIN; S4 tightens
    ('POST', '/api/members/*', PARENTS, None),                # create/edit members
    ('PUT', '/api/members/{member_id}/school-grade', SIGNED_IN, 'lists.kid_tasks'),  # adult/child ownership in handler
    ('PUT', '/api/members/*', PARENTS, None),
    ('PATCH', '/api/members/*', PARENTS, None),
    ('DELETE', '/api/members/*', PARENTS, None),
    (ANY, '/api/settings/*', PARENTS, None),
    (ANY, '/api/scope/*', PARENTS, None),   # S14: the editor's metadata
    (ANY, '/api/settings', PARENTS, None),
    # The paid-key fallback's status and the parent's own switch (the
    # AI drawer; services/paid_fallback.py). Administration like the
    # settings it sits beside; there is deliberately no agent tool.
    ('GET', '/api/ai/paid-fallback', PARENTS, None),
    ('POST', '/api/ai/paid-fallback', PARENTS, None),
    (ANY, '/api/ics_feeds/*', PARENTS, None),
    ('GET', '/api/calendar_health', PARENTS, None),   # which calendars are being skipped
    (ANY, '/api/drivers/*', PARENTS, None),
    (ANY, '/api/passengers/*', PARENTS, None),
    (ANY, '/api/rules/*', PARENTS, None),
    (ANY, '/api/priority_rules/*', PARENTS, None),
    (ANY, '/api/errand_rules/*', PARENTS, None),
    (ANY, '/api/status-tiers/*', PARENTS, None),
    (ANY, '/api/stages/*', PARENTS, None),
    (ANY, '/api/themes/*', PARENTS, None),
    (ANY, '/api/calendars/*', PARENTS, None),
    (ANY, '/api/walmart/*', PARENTS, None),
    (ANY, '/api/ha_sensors/*', PARENTS, None),
    # Editing the household rulebook is administration, even on a panel.
    ('GET', '/api/ha/control/rules', PARENTS, None),
    ('POST', '/api/ha/control/rules', PARENTS, None),
    # The music card's HA lanes, carved out ABOVE the admin prefix below
    # (first hit wins): the board's music card lists players and sends
    # transport commands from a wall, and the artwork proxy is drawn as a bare
    # <img> by panels and the PWA alike — an image request can carry no header,
    # so the token rides the query string (identify() reads it there).
    # Everything else under /api/ha stays administration.
    ('GET', '/api/ha/media_players', WALL, 'music'),
    ('POST', '/api/ha/media_players/{entity_id}/command', WALL, 'music'),
    ('GET', '/api/ha/image64/{encoded}', WALL, 'music'),
    # The hosted built-in cards' lanes (services/ha_frontend), carved out the
    # same way and for the same reason: a wall panel is what mounts HA's own
    # cards, and the bundle, its chunks, the theme and a sensor's history are
    # all read on the panel's own tier. The chunk files and the icon shapes
    # are the same unauthenticated statics HA hands any browser pre-sign-in —
    # but everything above them stays behind the wall tier because history
    # and registries ARE household data.
    # ...except the frontend's own code and its default theme sheet, which
    # a browser can only request with a `<script>`/`<link>` tag — no headers,
    # so no token — and which are the same unauthenticated statics HA hands
    # any browser before sign-in. Nothing of the household is in them
    # (`frontend_file_allowed` keeps the lane to /frontend_latest/). Found
    # 2026-10-12: the wall tier alone left the runtime refused with a 401
    # it could never have satisfied.
    ('GET', '/api/ha/frontend/latest/{fname}', ANYONE, None),
    ('GET', '/api/ha/frontend/theme/{app_hash}.css', ANYONE, None),
    ('GET', '/api/ha/frontend/*', WALL, None),
    # The hosted camera elements' two lanes — a frame and the MJPEG stream —
    # drawn as bare <img> by panels, same as the artwork proxy above them.
    # HA additionally validates its own per-camera access token.
    ('GET', '/api/camera_proxy/{entity_id}', WALL, None),
    ('GET', '/api/camera_proxy_stream/{entity_id}', WALL, None),
    # The hosted CUSTOM cards' lanes (services/ha_cards; the card host in
    # static/ha_card_host.js), found the day after the flip: a wall mounts
    # the card, so it fetches the card's own JavaScript, its icons and the
    # live state refresher on the panel's tier, and an interactive tile calls
    # a service — decided at the SERVER by the household control grid.
    # The editor's reads (the catalog, the resource registry) stay
    # administration below.
    ('GET', '/api/ha/stream', WALL_OR_SERVICE, None),
    ('GET', '/api/ha/card/states', WALL, None),
    ('GET', '/api/ha/card/resource', WALL, None),
    ('GET', '/api/ha/card/mdi/{name}', WALL, None),
    ('POST', '/api/ha/card/service', WALL, None),
    # Device actuation follows the household grid inside the endpoint; panels
    # and signed-in children must reach it for the same decision as cards.
    ('POST', '/api/ha/toggle', WALL, None),
    ('POST', '/api/ha/card/climate', WALL, None),
    # HA-relative artwork (entity_picture, area pictures) drawn as a bare
    # <img> by the board's picture tiles; the proxy allowlists its paths.
    ('GET', '/api/ha/image', WALL, None),
    ('POST', '/api/ha/control/grant', WALL, None),
    ('POST', '/api/ha/control/held/{held_id}', WALL, None),
    (ANY, '/api/ha/*', PARENTS, None),
    (ANY, '/api/telemetry/*', PARENTS, None),
    (ANY, '/api/push_subscriptions/*', PARENTS, None),
    # NOTE: the admin PAGES are public shells; their DATA is parent-gated
    # above and below. See the shell-vs-data note in the wall section.
    (ANY, '/config', ANYONE, None),
    (ANY, '/people', ANYONE, None),
    (ANY, '/dashboard', ANYONE, None),
    (ANY, '/dashboard_v2', ANYONE, None),
    (ANY, '/settings', ANYONE, None),
    (ANY, '/mind', ANYONE, None),
    (ANY, '/work', ANYONE, None),
    (ANY, '/rhythms', ANYONE, None),
    # School: same admin-page shape as Mind — a shell anyone can load; its
    # data is the parent-gated settings, members, feeds and stages APIs.
    (ANY, '/school', ANYONE, None),
    # Drive setup: the Drives page's admin sibling (Schedule group) — a shell
    # anyone can load; its data is the parent-gated settings, rules, cars,
    # commitments and outside-hands APIs. Same sign-in gate as /dashboard_v2.
    (ANY, '/drive_setup', ANYONE, None),
    (ANY, '/kitchen', ANYONE, None),
    (ANY, '/house', ANYONE, None),
    ('GET', '/house/twin/bake-runner', PARENTS, None),
    (ANY, '/house/twin', ANYONE, None),
    (ANY, '/house/editor', ANYONE, None),
    (ANY, '/house/library', ANYONE, None),
    # Missions: public redirect to Projects; mission APIs remain gated below.
    (ANY, '/missions', ANYONE, None),
    # Study (task 2): same admin-page shape as Mind — a shell anyone can
    # load, the data behind it gated at /api/study/state below.
    (ANY, '/study', ANYONE, None),
    # Threads: public redirect to Projects; thread APIs retain their own gates.
    (ANY, '/threads', ANYONE, None),
    # Programs: public redirect to Projects; program APIs retain their own gates.
    (ANY, '/programs', ANYONE, None),
    # Projects share the public shell; /api/projects* requires a signed-in member.
    (ANY, '/projects', ANYONE, None),
    # The program library page: a public shell; /api/library* requires a signed-in member.
    (ANY, '/library', ANYONE, None),

    # FastAPI's generated docs. Found UNCLASSIFIED by the S1 test, which is
    # the first thing it caught and on its own worth the file: `/docs` is a
    # complete, interactive map of all 417 routes with a try-it-out console
    # attached, and it has been served to the public internet next to an app
    # with no authentication. Parents-only here; S8 should consider switching
    # them off outright, since nobody in this household reads them.
    (ANY, '/docs', PARENTS, None),
    (ANY, '/docs/*', PARENTS, None),
    (ANY, '/redoc', PARENTS, None),
    (ANY, '/openapi.json', PARENTS, None),

    # --- Argyle ------------------------------------------------------------
    # NOT robots-only, and the live audit is what said so: the Argyle bar is
    # drawn on member surfaces (the PWA's FAB) and on wall panels, and each of
    # those callers POSTs /api/chat as itself. Anonymous is the only refusal.
    ('GET', '/api/chat/conversation', WALL, 'chat.agent'),
    (ANY, '/api/chat/*', WALL_OR_SERVICE, 'chat.agent'),
    (ANY, '/api/app-voice/*', SIGNED_IN, 'chat.agent'),
    # The bar's read side is an EventSource, which can set no headers — the
    # token rides the query string. /api/v2/converse below stays robots-only:
    # it is the HA Assist webhook, and no browser surface posts it.
    ('GET', '/api/v2/chat/stream', WALL_OR_SERVICE, 'chat.agent'),
    (ANY, '/api/v2/*', ROBOTS, 'chat.agent'),
    (ANY, '/api/voice/identity', PARENTS, None),
    (ANY, '/api/voice/identity/*', PARENTS, None),
    ('POST', '/api/voice/audio', ROBOTS, None),
    (ANY, '/api/voice/recognition', PARENTS, None),
    (ANY, '/api/voice/recognition/*', PARENTS, None),
    (ANY, '/api/announce/*', ROBOTS, 'music'),

    # --- the wall: pages and payloads a panel legitimately draws ------------
    #
    # SHELL vs DATA, and it is a rule rather than a convenience: **every HTML
    # page is public; the family's information lives behind /api.** Forced by
    # the fact that the ways IN are drawn by the shells themselves — the
    # sign-in overlay lives in the admin pages, and the pairing screen lives
    # in nav. Gate the page and a refused browser gets a bare 403 with no way
    # to fix it: a wall panel could never show the code that would let it in,
    # and a parent could never reach the box that would sign them in. The
    # templates carry no household data of their own; every one of them
    # fetches what it draws.
    (ANY, '/', ANYONE, None),
    (ANY, '/home', ANYONE, None),
    (ANY, '/board/{slug}', ANYONE, None),
    (ANY, '/api/home_board/*', WALL, None),
    (ANY, '/api/panel/*', WALL, None),
    (ANY, '/api/schedule/*', WALL, None),
    (ANY, '/api/weather/*', WALL, None),
    (ANY, '/api/presence/*', WALL, 'presence.moments'),
    (ANY, '/api/moments/*', WALL, 'presence.moments'),
    # The generic photo-in endpoint (routine items, shopping items) — before
    # the media wildcard so it does not inherit the moments facet: attaching
    # a product photo is list work, not a moment.
    (ANY, '/api/media/photo', WALL, None),
    (ANY, '/api/media/*', WALL, 'presence.moments'),
    (ANY, '/api/music/*', WALL, 'music'),
    # The panel screen player: the app's one WebSocket. A browser's WebSocket
    # API can set no headers, so the token rides the query string — identify()
    # reads query params for exactly this class of caller.
    (ANY, '/api/sendspin/ws', WALL, 'music'),
    # Trip backgrounds are CSS/<img> urls drawn by the trip pages AND the trip
    # kiosk; no header is possible there either, so the token rides the query.
    ('GET', '/api/unsplash/background', WALL, None),
    (ANY, '/api/announce', WALL, 'music'),
    # Kiosk-capable destinations: a parent opens these in a browser and a panel
    # draws the same page with ?panel=true. Both, therefore, or one of the two
    # is a lie (see property 3 above).
    (ANY, '/chores', ANYONE, None),
    (ANY, '/routines', ANYONE, None),
    (ANY, '/meals', ANYONE, None),
    (ANY, '/lists', ANYONE, None),
    (ANY, '/shopping', ANYONE, None),   # redirects to /meals
    (ANY, '/calendar', ANYONE, None),
    (ANY, '/errands', ANYONE, None),
    (ANY, '/occasions', ANYONE, None),
    (ANY, '/moments', ANYONE, None),
    (ANY, '/moment', ANYONE, None),
    (ANY, '/map', ANYONE, None),
    (ANY, '/music', ANYONE, None),
    (ANY, '/trips', ANYONE, None),
    (ANY, '/trip', ANYONE, None),
    (ANY, '/intake', ANYONE, None),
    (ANY, '/app', ANYONE, None),
    # Interactive board actions — a wall may claim a chore and check a routine;
    # that is the whole point of `interactive` tiles.
    (ANY, '/api/chores/*', WALL, 'chores.board'),
    (ANY, '/api/routines/*', WALL, 'routines'),
    # Avatars: a panel may READ a look (boards draw them) but the write is
    # gated a second time inside the endpoint, per-member, by PIN or token.
    # The ledger, not this table, decides what a person may actually wear.
    ('GET', '/api/avatar/*', WALL, None),
    (ANY, '/api/avatar/*', SIGNED_IN, None),
    # Pets, gated exactly like avatars and for the same reasons: a panel READS
    # them because boards draw the family's critters, and every write is gated
    # a second time inside the endpoint, per-member, by PIN or parenthood.
    # Nothing a pets write can reach is earned -- species, look, name and
    # element are free -- so there is nothing here for a tier to protect
    # beyond "this is mine to change".
    ('GET', '/api/pets', WALL, 'pets'),
    ('GET', '/api/pets/*', WALL, 'pets'),
    (ANY, '/api/pets', SIGNED_IN, 'pets'),
    (ANY, '/api/pets/*', SIGNED_IN, 'pets'),
    (ANY, '/api/points/*', WALL, 'points.balances'),
    (ANY, '/api/rewards/*', WALL, 'rewards'),
    (ANY, '/api/redemptions/*', WALL, 'rewards'),
    (ANY, '/api/shopping/*', WALL, 'lists.shopping'),
    (ANY, '/api/kid-tasks/*', WALL, 'lists.kid_tasks'),
    (ANY, '/api/kids/*', WALL, None),
    (ANY, '/api/meals/*', WALL, 'meals.plan'),
    (ANY, '/api/prep-kits/*', WALL, 'meals.prep'),
    (ANY, '/api/prep_status/*', WALL, 'meals.prep'),
    (ANY, '/api/packing/*', WALL, 'meals.prep'),
    (ANY, '/api/stream/*', WALL, None),

    # --- signed-in members: the ordinary app ------------------------------
    (ANY, '/api/messages/*', SIGNED_IN, None),
    (ANY, '/api/channels/*', SIGNED_IN, None),
    (ANY, '/api/events/*', SIGNED_IN, 'calendar.events'),
    # The cancellation record: what was called off, when, why — the
    # reschedule memory. Calendar-shaped, so it wears the calendar facet.
    ('POST', '/api/double-bookings/{key}/choose', SIGNED_IN, 'calendar.events'),
    ('POST', '/api/double-bookings/{key}/undo', SIGNED_IN, 'calendar.events'),
    (ANY, '/api/cancellations', SIGNED_IN, 'calendar.events'),
    # Learned errand preferences: what the household's steers taught the
    # pass. A parent's list, like the errand rules beside it.
    (ANY, '/api/errands/preferences/*', PARENTS, None),
    (ANY, '/api/errands/habits/*', PARENTS, None),
    # What the family taught Argyle (services/argyle_memory.py): a parent's list.
    ('POST', '/api/argyle/check', PARENTS, None),
    (ANY, '/api/argyle/memories', PARENTS, None),
    (ANY, '/api/argyle/memories/*', PARENTS, None),
    # First match wins: personal style must precede the parent wildcard.
    (ANY, '/api/argyle/look/me', SIGNED_IN, None),
    ('POST', '/api/argyle/look/pictures', SIGNED_IN, None),
    ('GET', '/api/argyle/look/pictures/*', WALL, None),
    ('GET', '/api/argyle/look', WALL, None),
    ('POST', '/api/argyle/look', PARENTS, None),
    (ANY, '/api/argyle/style/me', SIGNED_IN, None),
    (ANY, '/api/argyle/style', PARENTS, None),
    (ANY, '/api/argyle/style/*', PARENTS, None),
    # Where Argyle fell short (services/argyle_gaps.py): a parent's list and note.
    (ANY, '/api/argyle/gaps', PARENTS, None),
    (ANY, '/api/argyle/gaps.md', PARENTS, None),
    (ANY, '/api/argyle/gaps/*', PARENTS, None),
    (ANY, '/api/errands/*', SIGNED_IN, 'lists.errands'),
    (ANY, '/api/overrides/*', SIGNED_IN, 'schedule.assignment'),
    (ANY, '/api/occasions/*', SIGNED_IN, 'occasions'),
    (ANY, '/api/trip/*', SIGNED_IN, 'trips.detail'),
    (ANY, '/api/trips/*', SIGNED_IN, 'trips.gallery'),
    (ANY, '/api/proposals/*', SIGNED_IN, None),
    (ANY, '/api/action-proposals/*', SIGNED_IN, None),
    (ANY, '/api/ingest/*', SIGNED_IN, None),
    (ANY, '/api/status/*', SIGNED_IN, 'presence.status'),
    (ANY, '/api/requests/*', SIGNED_IN, None),
    (ANY, '/api/household-tasks/*', SIGNED_IN, 'lists.household_tasks'),
    (ANY, '/api/household-load/*', SIGNED_IN, None),
    (ANY, '/api/commitments/*', SIGNED_IN, None),
    # Needs You. SIGNED_IN at the route, because a helper is a signed-in member
    # and the route guard is not where role is decided here — the handlers
    # refuse a child/helper/guest by role (`_needs_you_actor`), the same
    # discipline the cancel routes use. The findings themselves carry a child's
    # care gaps and an adult's protected time, so this pair of gates is the
    # point rather than belt-and-braces.
    (ANY, '/api/findings/*', SIGNED_IN, None),
    (ANY, '/api/findings', SIGNED_IN, None),
    # Mind insight lane: same discipline — SIGNED_IN at the route, role
    # decided in the handler (`_mind_actor`) for dismiss/act/admin.
    (ANY, '/api/mind/*', SIGNED_IN, None),
    (ANY, '/api/house-watch', SIGNED_IN, None),
    (ANY, '/api/house-watch/*', SIGNED_IN, None),
    # Situations and asks (spec 2026-10-09-situations-design): reads filter
    # by viewer, writes gate inside; the recipient of an ask may answer it.
    (ANY, '/api/situations', SIGNED_IN, None),
    (ANY, '/api/situations/*', SIGNED_IN, None),
    (ANY, '/api/subjects/*', SIGNED_IN, None),
    # Projects apply the owner's audience and action permissions in the service.
    (ANY, '/api/projects', SIGNED_IN, None),
    (ANY, '/api/projects/*', SIGNED_IN, None),
    (ANY, '/api/fun', SIGNED_IN, None),
    (ANY, '/api/fun/*', SIGNED_IN, None),
    (ANY, '/api/deletion/*', SIGNED_IN, None),
    (ANY, '/api/asks', SIGNED_IN, None),
    (ANY, '/api/asks/*', SIGNED_IN, None),
    # Missions: reads for any signed-in member; launching/approving/answering
    # is parent/adult work decided in the handler (`_mind_actor`, reused).
    ('POST', '/api/missions/{mission_id}/plan/answers', SIGNED_IN, None),
    (ANY, '/api/missions/*', SIGNED_IN, None),
    # The browse network check (Missions drawer): SIGNED_IN at the route,
    # `_mind_actor` refuses a child in the handler.
    (ANY, '/api/browse/netcheck', SIGNED_IN, None),
    # The Study's one read (task 2): same discipline — SIGNED_IN at the
    # route, role decided in the handler (`_mind_actor`).
    (ANY, '/api/study/state', SIGNED_IN, None),
    ('POST', '/api/study/trips/{event_id}/locate', SIGNED_IN, None),
    # The Kitchen: family-safe by construction, read by wall DEVICES.
    (ANY, '/api/kitchen/state', WALL_OR_SERVICE, None),
    # The Home: the dollhouse (H1) — same family-safe-by-construction read.
    (ANY, '/api/house/state', WALL_OR_SERVICE, None),
    ('GET', '/api/house/neighborhood', WALL_OR_SERVICE, None),
    ('GET', '/api/house/twin', WALL_OR_SERVICE, None),
    ('GET', '/api/house/twin/revision', WALL_OR_SERVICE, None),
    ('POST', '/api/house/twin/publish', PARENTS, None),
    ('POST', '/api/house/twin/draft/reset', PARENTS, None),
    ('GET', '/api/house/twin/weather-state', WALL_OR_SERVICE, None),
    ('PUT', '/api/house/twin/weather-sources', PARENTS, None),
    ('GET', '/api/house/twin/stage', PARENTS, None),
    ('PUT', '/api/house/twin/stage', PARENTS, None),
    ('GET', '/api/house/twin/neighbourhood', PARENTS, None),
    ('GET', '/api/house/street-houses', PARENTS, None),
    ('POST', '/api/house/street-houses/{id}/open', PARENTS, None),
    ('PUT', '/api/house/street-houses/{id}', PARENTS, None),
    ('DELETE', '/api/house/street-houses/{id}', PARENTS, None),
    ('GET', '/api/house/twin/street-houses', WALL, None),
    ('GET', '/api/house/twin/street-houses/{id}/{rev}.bin', WALL, None),
    ('GET', '/api/house/twin/neighbourhood/style', PARENTS, None),
    ('POST', '/api/house/twin/neighbourhood/style', PARENTS, None),
    ('PUT', '/api/house/twin/neighbourhood/style/mix', PARENTS, None),
    ('PUT', '/api/house/twin/neighbourhood/woods', PARENTS, None),
    ('POST', '/api/house/twin/neighbourhood/refresh', PARENTS, None),
    ('PUT', '/api/house/twin/neighbourhood/shift', PARENTS, None),
    ('PUT', '/api/house/twin/neighbourhood/colours', PARENTS, None),
    ('PUT', '/api/house/twin/mirror', PARENTS, None),
    ('PUT', '/api/house/twin/probe-cloud', PARENTS, None),
    ('GET', '/api/house/twin/glance', WALL, None),
    ('GET', '/api/house/twin/light-looks', WALL_OR_SERVICE, None),
    ('PUT', '/api/house/twin/light-looks', PARENTS, None),
    ('PUT', '/api/house/twin/glance', PARENTS, None),
    ('GET', '/api/house/twin/energy', WALL_OR_SERVICE, None),
    ('PUT', '/api/house/twin/energy', PARENTS, None),
    ('GET', '/api/house/atlases/{key}', WALL_OR_SERVICE, None),
    ('HEAD', '/api/house/atlases/{key}', WALL_OR_SERVICE, None),
    ('PUT', '/api/house/atlases/{key}', PARENTS, None),
    ('POST', '/api/house/panel-tests', WALL_OR_SERVICE, None),
    ('GET', '/api/house/panel-tests', PARENTS, None),
    ('GET', '/api/house/cooked', WALL_OR_SERVICE, None),
    ('GET', '/api/house/cooked-status', WALL_OR_SERVICE, None),
    ('GET', '/api/house/cooked/{key}/files/{id}', WALL_OR_SERVICE, None),
    ('PUT', '/api/house/cooked/{key}', PARENTS, None),
    ('PUT', '/api/house/cooked/{key}/files/{id}', PARENTS, None),
    ('GET', '/api/house/baked', WALL_OR_SERVICE, None),
    ('GET', '/api/house/baked/{key}', WALL_OR_SERVICE, None),
    ('PUT', '/api/house/baked/{key}', PARENTS, None),
    ('GET', '/api/house/baked/{key}/{layer}.png', WALL_OR_SERVICE, None),
    ('GET', '/api/house/baked/{key}/points.bin', WALL_OR_SERVICE, None),
    ('PUT', '/api/house/baked/{key}/{layer}.png', PARENTS, None),
    ('PUT', '/api/house/baked/{key}/points.bin', PARENTS, None),
    ('GET', '/api/house/looks', WALL_OR_SERVICE, None),
    ('GET', '/api/house/looks/{key}.glb', WALL_OR_SERVICE, None),
    ('PUT', '/api/house/looks', PARENTS, None),
    ('PUT', '/api/house/looks/{key}.glb', PARENTS, None),
    ('GET', '/api/house/bakes', PARENTS, None),
    ('GET', '/api/house/bake-queue', PARENTS, None),
    ('POST', '/api/house/bake-queue', PARENTS, None),
    ('POST', '/api/house/bake-queue/launch-code', PARENTS, None),
    ('POST', '/api/house/bake-queue/claim', PARENTS, None),
    ('GET', '/api/house/bake-queue/jobs/{job_id}/house', PARENTS, None),
    ('POST', '/api/house/bake-queue/jobs/{job_id}/progress', PARENTS, None),
    ('POST', '/api/house/bake-queue/jobs/{job_id}/begin-commit', PARENTS, None),
    ('POST', '/api/house/bake-queue/jobs/{job_id}/finish', PARENTS, None),
    ('POST', '/api/house/bake-queue/jobs/{job_id}/cancel', PARENTS, None),
    ('POST', '/api/house/bakes/{key}/{page}.png', PARENTS, None),
    ('GET', '/api/house/bakes/{key}/{page}.png', WALL_OR_SERVICE, None),
    ('POST', '/api/house/bakes/{key}/grid/{name}.bin', PARENTS, None),
    ('GET', '/api/house/bakes/{key}/grid/{name}.bin', WALL_OR_SERVICE, None),
    ('POST', '/api/house/bakes/{key}/raw/{name}.bin', PARENTS, None),
    ('GET', '/api/house/bakes/{key}/raw/{name}.bin', PARENTS, None),
    ('GET', '/api/house/bakes/{key}', WALL_OR_SERVICE, None),
    ('PUT', '/api/house/bakes/{key}', PARENTS, None),
    # Ruling B17: one desk bakes a key at a time; a child's view asks and gets 403 (M4).
    ('POST', '/api/house/bakes/{key}/lease', PARENTS, None),
    ('GET', '/api/house/ha/link', PARENTS, None),
    ('GET', '/api/house/live', WALL, None),
    ('POST', '/api/house/sound/listen', WALL, 'music'),
    ('POST', '/api/house/sound/stop', WALL, 'music'),
    ('GET', '/api/house/twin/mowers/{object_id}/areas', WALL, None),
    ('GET', '/api/house/twin/mowers/{object_id}/job', WALL, None),
    ('POST', '/api/house/twin/mowers/{object_id}/mow', WALL, None),
    ('GET', '/api/house/twin/cleaners/{object_id}/rooms', WALL, None),
    ('GET', '/api/house/twin/cleaners/{object_id}/path', WALL, None),
    ('POST', '/api/house/twin/cleaners/{object_id}/clean', WALL, None),
    ('POST', '/api/house/twin/cleaners/{object_id}/floor', WALL, None),
    ('GET', '/api/house/camera/{entity_id}', WALL_OR_SERVICE, None),
    ('GET', '/api/house/camera/{entity_id}/webrtc/config', WALL_OR_SERVICE, None),
    ('POST', '/api/house/camera/{entity_id}/webrtc', WALL_OR_SERVICE, None),
    ('POST', '/api/house/camera/{entity_id}/webrtc/{session}/keep', WALL_OR_SERVICE, None),
    ('DELETE', '/api/house/camera/{entity_id}/webrtc/{session}', WALL_OR_SERVICE, None),
    ('POST', '/api/house/ha/identify', PARENTS, None),
    ('POST', '/api/house/twin/perf', WALL_OR_SERVICE, None),
    ('GET', '/api/house/twin/perf', PARENTS, None),
    ('GET', '/api/house/twin/library/{asset_id}/{name:path}', WALL_OR_SERVICE, None),
    ('GET', '/api/house/materials', PARENTS, None),
    ('GET', '/api/house/editor/plants', PARENTS, None),
    ('POST', '/api/house/editor/plants', PARENTS, None),
    ('PATCH', '/api/house/editor/plants/{plant_id}', PARENTS, None),
    ('POST', '/api/house/editor/plants/{plant_id}/duplicate', PARENTS, None),
    ('GET', '/api/house/twin/plants', WALL_OR_SERVICE, None),
    ('GET', '/api/house/editor/plant-mixes', PARENTS, None),
    ('POST', '/api/house/editor/plant-mixes', PARENTS, None),
    ('PATCH', '/api/house/editor/plant-mixes/{mix_id}', PARENTS, None),
    ('POST', '/api/house/editor/plant-mixes/{mix_id}/duplicate', PARENTS, None),
    ('GET', '/api/house/twin/plant-mixes', WALL_OR_SERVICE, None),
    ('GET', '/api/house/materials/{id}', PARENTS, None),
    # Online sources: search, thumbnail proxy, download job and its status (material library Task 7).
    ('GET', '/api/house/materials/sources/{source}', PARENTS, None),
    ('GET', '/api/house/materials/sources/{source}/{source_id}/thumb', PARENTS, None),
    ('POST', '/api/house/materials/sources/{source}/{source_id}/download', PARENTS, None),
    ('GET', '/api/house/materials/jobs/{job_id}', PARENTS, None),
    ('GET', '/api/house/models/sources/{source}', PARENTS, None),
    ('GET', '/api/house/models/sources/{source}/{source_id}/thumb', PARENTS, None),
    ('GET', '/api/house/models/sources/sketchfab/token', PARENTS, None),
    ('PUT', '/api/house/models/sources/sketchfab/token', PARENTS, None),
    ('POST', '/api/house/models/sources/{source}/{source_id}/download', PARENTS, None),
    ('GET', '/api/house/models/online/jobs/{job}', PARENTS, None),
    ('GET', '/api/house/models/online/jobs/{job}/files/{name:path}', PARENTS, None),
    ('DELETE', '/api/house/models/online/jobs/{job}', PARENTS, None),
    ('GET', '/api/house/twin/materials/manifest', WALL_OR_SERVICE, None),
    ('GET', '/api/house/twin/materials/{id}/{file:path}', WALL_OR_SERVICE, None),
    ('POST', '/api/house/materials', PARENTS, None),
    ('PATCH', '/api/house/materials/{id}', PARENTS, None),
    ('POST', '/api/house/materials/{id}/duplicate', PARENTS, None),
    ('POST', '/api/house/materials/{id}/maps/{slot}', PARENTS, None),
    ('DELETE', '/api/house/materials/{id}/maps/{slot}', PARENTS, None),
    ('POST', '/api/house/materials/{id}/undo', PARENTS, None),
    ('POST', '/api/house/materials/{id}/redo', PARENTS, None),
    ('POST', '/api/house/materials/{id}/reset', PARENTS, None),
    ('DELETE', '/api/house/materials/{id}', PARENTS, None),
    ('GET', '/api/house/twin/imports', WALL_OR_SERVICE, None),
    ('GET', '/api/house/models', WALL_OR_SERVICE, None),
    ('GET', '/api/house/models/{asset_id}', WALL_OR_SERVICE, None),
    ('PATCH', '/api/house/models/{asset_id}', PARENTS, None),
    ('POST', '/api/house/models/{asset_id}/undo', PARENTS, None),
    ('POST', '/api/house/models/{asset_id}/redo', PARENTS, None),
    ('POST', '/api/house/models/{asset_id}/reset', PARENTS, None),
    ('GET', '/api/house/twin/imports/{asset_id}/{name:path}', WALL_OR_SERVICE, None),
    ('GET', '/api/house/twin/kit/{kit_id}', WALL_OR_SERVICE, None),
    ('POST', '/api/house/twin/sources', PARENTS, None),
    ('GET', '/api/house/twin/sources', PARENTS, None),
    ('PUT', '/api/house/twin/plan', PARENTS, None),
    ('POST', '/api/house/twin/revert', PARENTS, None),
    ('GET', '/api/house/twin/fixes', PARENTS, None),
    ('GET', '/api/house/twin/cost', PARENTS, None),
    ('POST', '/api/house/twin/cost/ack', PARENTS, None),
    ('POST', '/api/house/twin/draft', PARENTS, None),
    ('POST', '/api/house/twin/critique', PARENTS, None),
    ('GET', '/api/house/twin/rounds/{round_id}', PARENTS, None),
    ('POST', '/api/house/editor/say', PARENTS, None),
    ('POST', '/api/house/editor/sheets/suggest', PARENTS, None),
    ('POST', '/api/house/editor/imports/uploads', PARENTS, None),
    ('PUT', '/api/house/editor/imports/uploads/{upload_id}/{index}', PARENTS, None),
    ('POST', '/api/house/editor/imports/uploads/{upload_id}/finish', PARENTS, None),
    ('DELETE', '/api/house/editor/imports/uploads/{upload_id}', PARENTS, None),
    ('POST', '/api/house/editor/session', PARENTS, None),
    ('GET', '/api/house/editor/houses', PARENTS, None),
    ('POST', '/api/house/editor/houses', PARENTS, None),
    ('POST', '/api/house/editor/houses/upload', PARENTS, None),
    ('GET', '/api/house/editor/houses/current/download', PARENTS, None),
    ('GET', '/api/house/editor/houses/{sid}/download', PARENTS, None),
    ('POST', '/api/house/editor/houses/{sid}/load', PARENTS, None),
    ('PATCH', '/api/house/editor/houses/{sid}', PARENTS, None),
    ('DELETE', '/api/house/editor/houses/{sid}', PARENTS, None),
    ('POST', '/api/house/editor/place/lot/bearing/map', PARENTS, None),
    (ANY, '/api/house/editor/*', PARENTS, None),
    # The facade generator (spec 2026-09-15 §3.2): reads are family-safe
    # (a wall builds from the active facade); every write is a parent's.
    ('GET', '/api/house/facades', WALL_OR_SERVICE, None),
    ('POST', '/api/house/facades', PARENTS, None),
    ('POST', '/api/house/facades/preview', PARENTS, None),
    ('POST', '/api/house/facades/draft', PARENTS, None),
    ('POST', '/api/house/facades/photo', PARENTS, None),
    ('POST', '/api/house/facades/critique', PARENTS, None),
    ('PUT', '/api/house/facades/active', PARENTS, None),
    ('PUT', '/api/house/facades/{fid}', PARENTS, None),
    ('DELETE', '/api/house/facades/{fid}', PARENTS, None),
    ('GET', '/api/house/programs/{program_id}/session', WALL, None),
    # Possession of this one short-lived token permits only revoking it.
    ('POST', '/api/house/session/end', ANYONE, None),
    # Threads: open loops with somebody outside the family. Same discipline —
    # SIGNED_IN at the route, `_mind_actor` (reused, not rebuilt) refuses a
    # child/helper/guest in the handler for every write; reads are open to
    # any signed-in member, same as the findings list.
    (ANY, '/api/threads/*', SIGNED_IN, None),
    (ANY, '/api/threads', SIGNED_IN, None),
    # Negotiation's hand path (task 8): SIGNED_IN at the route, same
    # `_needs_you_actor` reused (not rebuilt) in every handler to refuse a
    # child/helper/guest — the deal surface is parent/adult work end to end.
    (ANY, '/api/negotiation/*', SIGNED_IN, None),
    # Programs (task 5): SIGNED_IN at the route. Unlike Threads and
    # Negotiation, role alone does not gate a write in the handler —
    # OWNERSHIP does (`_program_permission_or_refuse`, main.py): a child
    # acts freely on their OWN program (proposes, logs a session, marks a
    # milestone, pauses/resumes/drops), and acting on somebody ELSE's, or
    # approving (claims the week) at all, reuses `_mind_actor` +
    # `_approver_of_record`, exactly as Mind's approve tap does.
    # The ONE program route a wall panel may call, and it has to come before
    # the wildcard below to be reachable at all. It is a celebration-only
    # PROJECTION (`programs.celebrations`) — whose milestone is close, what got
    # practised, who just reached one — never the program payload, which
    # carries somebody's aim in their own words, their curated plan and every
    # session they logged. A panel is a place in a hallway anybody walks past,
    # so what it may read is decided by what the endpoint returns, not by
    # widening the read it was refused.
    ('GET', '/api/programs/celebrations', WALL, None),
    # The second, and last, program route a wall panel may call: the SCENES
    # of one practice window's lesson, and nothing else about it — no id, no
    # model, no edited flag, no created_at. Same principle as celebrations
    # above (a narrow projection, never a widened read of the row beside
    # it), and the same disclosure `/api/practice-windows` below already
    # makes: that route is WALL and already hands a panel this session's
    # title, phase, rotation label, steps and cited url — the material the
    # script is built FROM. A lesson holds no record of a person to leak;
    # there is no field in `program_lessons` for one. What it buys is the
    # wall playing the same lesson as the phone, which is the whole point of
    # a shared screen in the room where the practising happens.
    ('GET', '/api/programs/{program_id}/lesson-scenes', WALL, None),
    # The room half of a lesson's voice: one line, said out loud through
    # the announce path, in the room the session is running in. WALL for
    # the same reason the scenes above are -- the wall is where a family
    # practises, and a board that can draw the lesson but not speak it is
    # the quiet degradation this arc exists to remove.
    #
    # This one PUTS SOMETHING INTO A ROOM rather than answering a
    # question, which is a different kind of route and is guarded
    # differently: the handler caps the length, runs the strictest of the
    # two content screens over every line regardless of where it claims to
    # come from, and rate-limits the whole process to one line every few
    # seconds. It reads nothing and stores nothing, so there is no
    # disclosure here at all -- the exposure is a speaker, and that is
    # what those three guards are for.
    ('POST', '/api/lessons/speak', WALL, None),
    # The same line as a clip for a browser that is its own speaker; the
    # same screens, the same cap, nothing stored.
    ('POST', '/api/lessons/voice', WALL, None),
    # The same speaker, later. A wait beat arms one call into a room for
    # when the dough is up; identical screens and caps to the route above,
    # queued in app_state rather than said now. WALL for the same reason:
    # kitchen work is exactly the kind of session that happens in front of
    # a board rather than a phone.
    ('POST', '/api/lessons/wait', WALL, None),
    # The escape hatch: two sentences about the beat somebody is stuck on.
    # WALL because the kid stuck at the piano is the use case and the
    # piano is in the room with the board. It reads one lesson's own scene
    # -- material a panel may already fetch through lesson-scenes above --
    # and returns model text about it; it stores nothing, names nobody,
    # and cannot add or replace a beat. What it DOES spend is the
    # household's free-tier quota, which is why the handler carries a
    # per-program gap and a settable daily cap that a household can set
    # to zero.
    ('POST', '/api/programs/{program_id}/lesson-help', WALL, None),
    # WHEN the household's practice windows are, for the surfaces that draw a
    # day -- the wall's calendar card included, which is why this is WALL and
    # not SIGNED_IN. It carries a title, a name and an hour, which is the same
    # disclosure `celebrations` above already makes, plus the time; it carries
    # no session log, no counts and no commitments that did not come from a
    # program.
    #
    # It also carries WHAT the session is -- the phase, the steps, which
    # session of a rotation, and the lesson (a link for a cited plan, the
    # app's own words for one it wrote). That is a widening in degree and not
    # in kind: the calendar has drawn a practice window's steps in its event
    # description since the window became an event, and the same reasoning
    # holds -- a plan is not a record. What stays out is anything that counts:
    # no totals, no ordering, nothing that reads as one person short of
    # another.
    ('GET', '/api/practice-windows', WALL, None),
    (ANY, '/api/programs/*', SIGNED_IN, None),
    (ANY, '/api/programs', SIGNED_IN, None),
    (ANY, '/api/coverage/*', SIGNED_IN, 'schedule.carpool_contacts'),
    (ANY, '/api/assist-contacts/*', SIGNED_IN, 'schedule.carpool_contacts'),
    (ANY, '/api/assist-coverage/*', SIGNED_IN, None),
    (ANY, '/api/assist-history/*', SIGNED_IN, None),
    (ANY, '/api/cars/*', SIGNED_IN, None),
    (ANY, '/api/places/*', SIGNED_IN, None),
    (ANY, '/api/maps/*', SIGNED_IN, None),
    (ANY, '/api/calendar/*', SIGNED_IN, 'calendar.events'),
    (ANY, '/api/school/*', SIGNED_IN, 'lists.kid_tasks'),
    ('GET', '/api/study/test-eve', SIGNED_IN, 'lists.kid_tasks'),
    ('GET', '/api/study/classes/{class_id}/standards', SIGNED_IN, 'lists.kid_tasks'),
    ('PUT', '/api/study/classes/{class_id}/subject', SIGNED_IN, 'lists.kid_tasks'),
    ('POST', '/api/study/classes/{class_id}/standards/lookup', SIGNED_IN, 'lists.kid_tasks'),
    ('POST', '/api/study/classes/{class_id}/standards/pick', SIGNED_IN, 'lists.kid_tasks'),
    ('POST', '/api/study/classes/{class_id}/standards/link', SIGNED_IN, 'lists.kid_tasks'),
    ('POST', '/api/study/classes/{class_id}/standards/refresh', SIGNED_IN, 'lists.kid_tasks'),
    ('DELETE', '/api/study/classes/{class_id}/standards', SIGNED_IN, 'lists.kid_tasks'),
    ('DELETE', '/api/study/units/{unit_id}/standards/{code}', SIGNED_IN, 'lists.kid_tasks'),
    ('POST', '/api/study/tests/{task_id}/short-review', SIGNED_IN, 'lists.kid_tasks'),
    (ANY, '/api/study/*', SIGNED_IN, 'lists.kid_tasks'),
    (ANY, '/api/drive_status/*', SIGNED_IN, 'drives.status_writes'),
    (ANY, '/api/drive_sheet/*', SIGNED_IN, 'drives.sheet'),
    ('GET', '/api/family/days', SIGNED_IN, 'calendar.events'),
    (ANY, '/api/family/*', SIGNED_IN, 'presence.location'),
    (ANY, '/api/unsplash/*', SIGNED_IN, None),
    (ANY, '/api/push_subscribe/*', SIGNED_IN, None),
    ('GET', '/api/members/{member_id}/days', SIGNED_IN, None),  # member/adult ownership in handler
    (ANY, '/api/members/*', SIGNED_IN, None),   # reads; the writes are gated above
    (ANY, '/api/sendspin/*', SIGNED_IN, 'music'),
]

# A runner's parent tier is deliberately limited, even during auth audit mode.
# New house reads join this scope only by review.
RUNNER_ROUTES = frozenset({
    ('GET', '/api/house/panel-tests'),
    ('GET', '/house/twin/bake-runner'),
    ('GET', '/api/house/bake-queue'),
    ('POST', '/api/house/bake-queue/launch-code'),
    ('POST', '/api/house/bake-queue/claim'),
    ('GET', '/api/house/bake-queue/jobs/{job_id}/house'),
    ('POST', '/api/house/bake-queue/jobs/{job_id}/progress'),
    ('POST', '/api/house/bake-queue/jobs/{job_id}/begin-commit'),
    ('POST', '/api/house/bake-queue/jobs/{job_id}/finish'),
    ('GET', '/api/house/twin'),
    ('GET', '/api/house/twin/revision'),
    ('GET', '/api/house/twin/rounds/{round_id}'),
    ('GET', '/api/house/twin/kit/{kit_id}'),
    ('GET', '/api/house/twin/stage'),
    ('GET', '/api/house/twin/neighbourhood'),
    ('GET', '/api/house/cooked'),
    ('GET', '/api/house/cooked-status'),
    ('GET', '/api/house/cooked/{key}/files/{id}'),
    ('PUT', '/api/house/cooked/{key}'),
    ('PUT', '/api/house/cooked/{key}/files/{id}'),
    ('GET', '/api/house/baked'),
    ('GET', '/api/house/baked/{key}'),
    ('PUT', '/api/house/baked/{key}'),
    ('GET', '/api/house/baked/{key}/{layer}.png'),
    ('GET', '/api/house/baked/{key}/points.bin'),
    ('PUT', '/api/house/baked/{key}/{layer}.png'),
    ('PUT', '/api/house/baked/{key}/points.bin'),
    ('GET', '/api/house/twin/light-looks'),
    ('GET', '/api/house/twin/materials/manifest'),
    ('GET', '/api/house/twin/materials/{id}/{file:path}'),
    ('GET', '/api/house/twin/imports'),
    ('GET', '/api/house/twin/imports/{asset_id}/{name:path}'),
    ('GET', '/api/house/twin/library/{asset_id}/{name:path}'),
    ('GET', '/api/house/twin/plants'),
    ('GET', '/api/house/twin/plant-mixes'),
    ('GET', '/api/house/models'),
    ('GET', '/api/house/models/{asset_id}'),
    ('GET', '/api/house/facades'),
    ('GET', '/api/house/neighborhood'),
    ('GET', '/api/house/atlases/{key}'),
    ('HEAD', '/api/house/atlases/{key}'),
    ('PUT', '/api/house/atlases/{key}'),
    ('GET', '/api/house/looks'),
    ('GET', '/api/house/looks/{key}.glb'),
    ('GET', '/api/house/bakes'),
    ('GET', '/api/house/bakes/{key}'),
    ('GET', '/api/house/bakes/{key}/{page}.png'),
    ('GET', '/api/house/bakes/{key}/grid/{name}.bin'),
    ('GET', '/api/house/bakes/{key}/raw/{name}.bin'),
    ('POST', '/api/house/bakes/{key}/lease'),
    ('POST', '/api/house/bakes/{key}/{page}.png'),
    ('POST', '/api/house/bakes/{key}/grid/{name}.bin'),
    ('POST', '/api/house/bakes/{key}/raw/{name}.bin'),
    ('PUT', '/api/house/bakes/{key}'),
})


def _rule_matches(rule_method, rule_path, method, path):
    if rule_method != ANY and rule_method != method:
        return False
    if rule_path.endswith('/*'):
        return path.startswith(rule_path[:-1]) or path == rule_path[:-2]
    return path == rule_path


def resolve(method: str, path_template: str) -> Optional[frozenset]:
    """The allowed tiers for a route, or None if it is unclassified.

    None is not 'deny' and not 'allow' — it means the table has not been
    taught about this route, which is a bug in the table that the test catches
    before it can become a hole in the app."""
    for rule in RULES:
        if _rule_matches(rule[0], rule[1], method, path_template):
            return rule[2]
    return None


def resolve_facet(method: str, path_template: str) -> Optional[str]:
    """The scope facet a route serves, or None — which is EXPLICIT here
    (family-network S7): every RULES row carries a fourth element, either a
    facet name from scope.FACETS or None for auth/infra/administration/shells
    and the welded payloads whose enforcement lives in their assemblers (S9).
    A test refuses any row that answers neither."""
    for rule in RULES:
        if _rule_matches(rule[0], rule[1], method, path_template):
            return rule[3] if len(rule) > 3 else None
    return None


# --- who is calling ---------------------------------------------------------

def arrived_via_tunnel(headers) -> bool:
    """Did this request come in off the public internet?

    cloudflared sets `CF-Connecting-IP` on everything it forwards, and an
    outside caller cannot strip it — they have no other way in. So the ABSENCE
    of it (and of any forwarding header) means the request reached us directly,
    which on this deployment means the LAN. Conservative on purpose: anything
    that looks forwarded counts as external, so a misread fails toward
    requiring credentials rather than away from it."""
    return bool(headers.get('cf-connecting-ip')
                or headers.get('x-forwarded-for')
                or headers.get('cf-ray'))


def caller_ip(headers) -> Optional[str]:
    """The caller's address, for rate limiting.

    `CF-Connecting-IP` is the only one worth believing: cloudflared sets it
    and an outside caller cannot overwrite it. `X-Forwarded-For` is
    client-supplied and would let an attacker rotate the header to get a fresh
    budget per guess, so it is deliberately NOT consulted — a rate limit keyed
    on something the attacker controls is decoration."""
    return (headers.get('cf-connecting-ip') or '').strip() or None


def arrived_via_ingress(headers) -> bool:
    """Did this request come through Home Assistant's ingress?

    This is the strongest identity claim available before anybody has an
    account, and it is what the first-run bootstrap stands on: supervisor does
    not serve ingress to an anonymous browser, so **arriving here means HA
    already authenticated the person.** That is a verified claim, unlike "it
    came from the LAN", which is every guest phone and smart plug on the wifi.

    THE SAFETY RULE, and it is the whole reason this is not a one-line header
    check: these headers are trivially forged by anyone who can reach the app.
    Through the cloudflared tunnel a stranger could simply send
    `X-Hass-Is-Admin: true` and claim to be the owner. So the headers are only
    believed when the request did NOT arrive through the tunnel — supervisor
    is on the other side of that boundary, and nothing outside can put itself
    there. Header trust without the origin check would be a hole far worse
    than the one this arc is closing.
    """
    # NOT `arrived_via_tunnel` — that treats `X-Forwarded-For` as evidence of
    # the public internet, and **supervisor sets X-Forwarded-For itself when
    # it proxies ingress to the add-on**. Using it here made every genuine
    # ingress request look external, so the first-run panel could never
    # appear: the header the check leaned on is one the proxy we are trying to
    # RECOGNISE also sends.
    #
    # The discriminator that actually works on this deployment is Cloudflare's
    # own: cloudflared stamps `CF-Connecting-IP` and `CF-Ray` on everything it
    # forwards, and an outside caller cannot remove them because they have no
    # other way in. Supervisor never sends them. So: an ingress signal, and no
    # sign of the tunnel.
    #
    # Worth knowing if the front door ever changes: behind a plain reverse
    # proxy that sets no CF headers, `X-Ingress-Path` could be forged from
    # outside. This is sound for cloudflared specifically, which is what the
    # household runs.
    if headers.get('cf-connecting-ip') or headers.get('cf-ray'):
        return False
    # Header names for the user identity differ by supervisor version, so all
    # the plausible spellings count — being wrong about which one is why this
    # needed `/api/account/env` to answer from the box rather than from a
    # guess.
    return bool(headers.get('x-ingress-path')
                or headers.get('x-hass-user-id')
                or headers.get('x-remote-user-id')
                or headers.get('x-remote-user-name'))


def ingress_is_admin(headers) -> bool:
    """An HA ADMIN specifically. Supervisor forwards `X-Hass-Is-Admin` with
    ingress requests; a household where everyone has an HA login should not
    have every one of them able to claim the first parent account."""
    if not arrived_via_ingress(headers):
        return False
    flag = str(headers.get('x-hass-is-admin') or '').strip().lower()
    # Absent is treated as allowed, and that is doing real work rather than
    # being lax: supervisor may not send an admin flag at all, and refusing on
    # its absence would make first-run impossible on exactly the installs
    # where it is missing — the failure the household just hit. The ingress
    # boundary is what is actually being trusted; the flag only narrows it
    # further when it happens to be there.
    return flag in ('', '1', 'true', 'yes')


def _member_from(headers, query) -> Optional[dict]:
    """The identity a VALID member token proves, or None. Shared by the two
    places `identify` reads it: on its own, and alongside a device token."""
    from services import storage
    token = headers.get('x-member-token') or query.get('member_token')
    if not token:
        return None
    try:
        member = storage.get_member_by_token(token)
    except Exception:
        member = None
    if not member:
        return None
    tier = PARENT if member.get('role') == 'parent' else MEMBER
    return {'tier': tier, 'member': member}


def runner_page_cookie(stored_hash):
    return hmac.new(stored_hash.encode(), b'bake-runner-page', 'sha256').hexdigest()


def runner_cookies(headers):
    return [value for part in headers.get('cookie', '').split(';')
            for name, sep, value in [part.strip().partition('=')]
            if sep and name == 'chf_bake_runner']


def _route_identity(who, method, path_template):
    if who.get('via') == 'runner-cookie' and (method, path_template) not in RUNNER_ROUTES:
        return {'tier': None, 'member': None}
    return who


def identify_for(request):
    """Apply the guard's cookie scope to identities used inside handlers too."""
    scope = getattr(request, 'scope', {}) or {}
    method = getattr(request, 'method', None)
    path = getattr(scope.get('route'), 'path', scope.get('path'))
    return _route_identity(identify(getattr(request, 'headers', {}) or {},
                                   getattr(request, 'query_params', {}) or {},
                                   method=method, path_template=path), method, path)


def identify(headers, query, *, method=None, path_template=None) -> dict:
    """Best available identity for a request. S1 only OBSERVES this — nothing
    is enforced and nothing derives from it yet (S2 does that).

    Query-parameter fallbacks are not laziness: `EventSource` cannot set
    headers, so the SSE routes under /api/stream have no other way to carry a
    token."""
    from services import storage

    runner = headers.get('x-runner-token')
    code = query.get('runner_code') if (method, path_template) == ('GET', '/house/twin/bake-runner') else None
    if runner or code is not None:
        from services import runner_launch
        try:
            expected = (storage.get_settings() or {}).get('bake_runner_token_hash')
        except Exception:
            expected = None
        digest = hashlib.sha256(str(runner).encode()).hexdigest() if runner else runner_launch.resolve(code)
        if expected and digest and hmac.compare_digest(str(digest), str(expected)):
            return {'tier': PARENT, 'member': None, 'runner': True}
        # A bad or spent launch code must not be rescued by an older cookie.
        if code is not None:
            return {'tier': None, 'member': None}

    # VALIDATED, not merely present (fixed in S6). S1 returned the device tier
    # for anybody who sent the header at all, which would have made the header
    # its own password — the exact shape of hole this arc exists to close. It
    # was dark, so it was never reachable, but it must be right before the flip
    # rather than at it.
    device = headers.get('x-device-token') or query.get('device_token')
    if device:
        try:
            row = storage.get_device_by_token(device)
        except Exception:
            row = None
        if row:
            # A PERSON at the place outranks the place (found 2026-10-28, on
            # the wall after the flip). nav's wrapper stamps every panel
            # request with the device token; a child who has just typed
            # their PIN into the pets or avatar overlay sends the member
            # token too, and taking the device token first threw that proof
            # away -- every SIGNED_IN write refused the panel as furniture
            # ("Requires member or parent") with a valid PIN in hand. A
            # validated member token proves who, the device token only
            # where; when both arrive the who wins and the where is kept.
            # A stale member token (expired, signed out) changes nothing,
            # so a panel can never lose its own tier to one.
            person = _member_from(headers, query)
            if person:
                person['device'] = row
                return person
            return {'tier': DEVICE, 'device': row, 'member': None}

    service = headers.get('x-service-token') or query.get('service_token')
    if service:
        try:
            expected = (storage.get_settings() or {}).get('service_token')
        except Exception:
            expected = None
        if expected and hmac.compare_digest(str(service), str(expected)):
            return {'tier': SERVICE, 'member': None}

    person = _member_from(headers, query)
    if person:
        return person

    # A member or device token wins over the ambient runner cookie. The
    # scoped guard confines cookie-authenticated requests to RUNNER_ROUTES.
    page_cookies = runner_cookies(headers)
    if page_cookies:
        try:
            expected = (storage.get_settings() or {}).get('bake_runner_token_hash')
        except Exception:
            expected = None
        if expected and any(hmac.compare_digest(value.encode(), runner_page_cookie(str(expected)).encode())
                            for value in page_cookies):
            return {'tier': PARENT, 'member': None, 'runner': True, 'via': 'runner-cookie'}

    # The local-origin grace for Argyle (Decision 6). Dated, not permanent:
    # S7 gave the component a real service token, and `service_local_grace`
    # ends this once it has actually been updated and reconfigured. Ending it
    # is a deliberate act rather than a side effect of deploying, because the
    # alternative is an Argyle that goes quiet with no obvious cause.
    if not arrived_via_tunnel(headers):
        try:
            grace = (storage.get_settings() or {}).get('service_local_grace', True)
        except Exception:
            grace = True
        if grace:
            return {'tier': SERVICE, 'member': None, 'via': 'local-grace'}

    return {'tier': None, 'member': None}


def acting_member(headers, query, claimed_id: Optional[str] = None) -> dict:
    """Who is really making this request (auth arc S2).

    The hole this closes: identity in this app has been CLIENT-ASSERTED. The
    PWA sends `sender_member_id` in the body and the server believes it, so
    any caller could post a message as any member — a child as a parent, an
    outsider as anyone. The token that would have settled it existed all along
    and was read by five routes.

    Precedence, and the reasoning for each step:

      * **A valid token wins, always.** It is the only thing here that was
        issued by us.
      * **Token present but naming somebody else** is impersonation with no
        legitimate caller behind it, so it is recorded and — once enforcing —
        refused. There is no surface that signs in as one member and acts as
        another; if one appears, it needs its own tier, not a loophole.
      * **No token falls back to the claim**, recorded. This is the whole
        installed base on the day S2 ships: the PWA sends its token on a
        handful of privileged calls and nothing else. Refusing here would log
        the family out of their own house to fix a bug they did not have.
    """
    from services import storage

    token = headers.get('x-member-token') or query.get('member_token')
    member = None
    if token:
        try:
            member = storage.get_member_by_token(token)
        except Exception:
            member = None

    if member:
        if claimed_id and claimed_id != member.get('id'):
            record_identity('mismatch', claimed_id, member.get('id'))
            return {'member': member, 'id': member.get('id'), 'source': 'token',
                    'mismatch': True, 'claimed': claimed_id}
        return {'member': member, 'id': member.get('id'), 'source': 'token',
                'mismatch': False}

    if claimed_id:
        record_identity('claimed', claimed_id, None)
        try:
            member = storage.get_member(claimed_id)
        except Exception:
            member = None
        return {'member': member, 'id': claimed_id, 'source': 'claimed',
                'mismatch': False}

    return {'member': None, 'id': None, 'source': 'none', 'mismatch': False}


def impersonation_refused(acting: dict) -> bool:
    """Should this act be stopped? Only a token that names someone else, and
    only once enforcing — same dark-ship discipline as the route guard."""
    return bool(acting.get('mismatch')) and enforcing()


# --- the audit record -------------------------------------------------------
# Deliberately in memory and deliberately small. Its whole job is to answer one
# question once — "what would break if we flipped this on?" — and then be
# thrown away. Persisting it would mean a schema and a migration for a thing
# with a two-week life.

_AUDIT = {}          # (method, path_template) -> {'n', 'tiers', 'saw', 'last'}
_AUDIT_CAP = 500     # a runaway route cannot eat the add-on's memory
_IDENTITY = {'claimed': 0, 'mismatch': 0, 'examples': []}


def record_identity(kind: str, claimed, resolved) -> None:
    """How often identity still comes from the client rather than the token.

    `claimed` counts are the migration's progress bar — they should fall to
    zero as surfaces start sending their token, and S8 must not flip while
    they are high. `mismatch` counts are different in kind: every one of them
    is a caller acting as somebody they are not."""
    _IDENTITY[kind] = _IDENTITY.get(kind, 0) + 1
    if kind == 'mismatch' and len(_IDENTITY['examples']) < 20:
        _IDENTITY['examples'].append({'claimed': claimed, 'token_says': resolved})


def record(method: str, path_template: str, allowed, saw) -> None:
    key = (method, path_template)
    entry = _AUDIT.get(key)
    if entry is None:
        if len(_AUDIT) >= _AUDIT_CAP:
            return
        entry = _AUDIT[key] = {'n': 0, 'tiers': sorted(allowed) if allowed else [],
                               'saw': set(), 'last': 0.0}
    entry['n'] += 1
    entry['saw'].add(saw or 'anonymous')
    entry['last'] = time.time()


def audit_report() -> dict:
    """What would have been refused, worst first. Read this before flipping
    `auth_enforce` on — that is the entire point of shipping S1 dark."""
    rows = [{'method': m, 'path': p, 'count': e['n'],
             'needs': e['tiers'], 'saw': sorted(e['saw']),
             'last': e['last']}
            for (m, p), e in _AUDIT.items()]
    rows.sort(key=lambda r: -r['count'])
    scope_rows = [{'method': m, 'path': p, 'facet': f, 'count': e['n'],
                   'saw': sorted(e['saw']), 'last': e['last']}
                  for (m, p, f), e in _SCOPE_AUDIT.items()]
    scope_rows.sort(key=lambda r: -r['count'])
    return {'would_deny': rows, 'routes': len(rows),
            'capped': len(_AUDIT) >= _AUDIT_CAP,
            'scope_would_deny': scope_rows,
            'identity': dict(_IDENTITY)}


_SCOPE_AUDIT = {}    # (method, path_template, facet) -> {'n', 'saw', 'last'}


def record_scope(method: str, path_template: str, facet: str, member) -> None:
    """A person whose scope does not reach this route's facet was here
    (family-network S7). Same job as record(): evidence for the flip, thrown
    away after. Every row is a surface some preset will lose at enforcement —
    quiet is the evidence, and a loud row is either a table error or a shell
    still showing somebody a door they may not open."""
    key = (method, path_template, facet)
    entry = _SCOPE_AUDIT.get(key)
    if entry is None:
        if len(_SCOPE_AUDIT) >= _AUDIT_CAP:
            return
        entry = _SCOPE_AUDIT[key] = {'n': 0, 'saw': set(), 'last': 0.0}
    entry['n'] += 1
    entry['saw'].add((member or {}).get('id') or 'unknown')
    entry['last'] = time.time()


def reset_audit() -> None:
    _AUDIT.clear()
    _SCOPE_AUDIT.clear()
    _IDENTITY.update(claimed=0, mismatch=0, examples=[])


# --- the guard --------------------------------------------------------------

def enforcing() -> bool:
    """Is the guard refusing anything yet?

    `auth_enforce` is a declared `Settings` field and a registry entry as of
    S8, with its control on Config → People (the Enforcement panel), drawn
    next to the audit report because the arc's rule is flip on evidence. The
    settings POST guards the transition (Decision 9): it refuses to turn this
    on while any active member holds neither a password nor a PIN, and names
    them. Absent reads as False, which is audit mode — the only safe reading
    of a missing key, and what every install predating the arc has.
    """
    try:
        from services import storage
        return bool((storage.get_settings() or {}).get('auth_enforce'))
    except Exception:
        # A settings read that fails must not lock the family out of the house.
        return False


def check_request(method: str, path_template: str, headers, query) -> Optional[dict]:
    """Returns None to allow, or a dict describing the refusal.

    In audit mode it always returns None, having written down what it would
    have said."""
    allowed = resolve(method, path_template)
    who = identify(headers, query, method=method, path_template=path_template)
    who = _route_identity(who, method, path_template)

    if who.get('runner') and (method, path_template) not in RUNNER_ROUTES:
        return {'status': 403, 'needs': ['bake runner scope'], 'saw': PARENT}

    if allowed is None:
        # Unclassified: the table is wrong. Record it loudly; never deny on it,
        # because a table gap is our bug and the family should not pay for it.
        record(method, path_template, None, who.get('tier'))
        return None

    if allowed is ANYONE or not allowed:
        return _check_scope(method, path_template, who)

    if who.get('tier') in allowed:
        return _check_scope(method, path_template, who)

    record(method, path_template, allowed, who.get('tier'))
    if not enforcing():
        return None
    return {'status': 401 if who.get('tier') is None else 403,
            'needs': sorted(allowed), 'saw': who.get('tier')}


def _check_scope(method: str, path_template: str, who: dict) -> Optional[dict]:
    """Family-network S7: the facet check, run only after the tier passes.

    Only a resolved MEMBER has a scope — a panel is a place and Argyle is a
    robot; tiers already govern them. Only a hard reach of 'none' can refuse,
    and only for a route-kind facet: field-kind facets are enforced where
    their data is assembled (S9) and instance-kind ones on the object (S8),
    so here they are recorded and never denied — a route refusal would break
    exactly the instance grants §7 promises are additive. Dark until
    `auth_enforce` flips, same as everything else in this file."""
    member = who.get('member')
    if member is None:
        return None
    facet = resolve_facet(method, path_template)
    if not facet:
        return None
    try:
        from services import scope
        if scope.reach(member, facet) != scope.NONE:
            return None
        record_scope(method, path_template, facet, member)
        if scope.FACETS.get(facet, {}).get('kind') != 'route':
            return None
        if not enforcing():
            return None
        return {'status': 403, 'needs': [facet], 'saw': who.get('tier'),
                'facet': facet}
    except Exception:
        # Scope must never take the house down.
        return None
