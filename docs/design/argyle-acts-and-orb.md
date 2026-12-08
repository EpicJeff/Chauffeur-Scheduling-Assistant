# Argyle acts on the phone, no zoom, glass orb

Three owner asks in one build, landed as three pieces in this order.

## Piece 1: typing to Argyle no longer zooms the page

**Cause.** iOS Safari zooms the page when an input under 16px gets focus. The
Argyle home ask field is 15px (14.5px with an asked line above it).

**Change.** Every Argyle text field (home ask field, Argyle DM composer, any
other PWA input under 16px found by a sweep of `pwa_shell.css` and
`pwa_child_shell.css`) goes to 16px. No `maximum-scale` / `user-scalable=no`:
pinch zoom stays for anyone who needs it. Layout heights stay as they are.

**Once landed:** tap the field, type, and the page stays put.

## Piece 2: Argyle solves asks it has no tool for

**Goal.** When the information exists, Argyle finds it and delivers it through
a general output (an answer, a card it composes, an action on the phone)
instead of saying it cannot. The volleyball route is one test case among many.

**Why it gives up today** (read from the code):

1. *The prompt steers it to give up.* The only rule about unfamiliar asks is
   "before you say you cannot, call `report_gap`". Nothing says "first try to
   combine what you have". `compose_card` is offered but never prompted.
2. *The model is the light tier.* Chat turns run on flash-lite (Gemma as
   overflow) with about 125 tools pasted into the prompt as JSON. Light models
   match an ask to one tool; they rarely plan a chain of reads into an output.
3. *No general hands.* Reads are rich, but outputs are specific write tools
   plus cards. Opening a route, a call or a text has no tool at all, so even a
   perfect plan has nowhere to go.
4. *No measurement.* Nothing tells us how often it composes versus gives up.

**The fix, in four parts.**

**a. Measure first: a resourcefulness eval.** About 40 asks with no
purpose-built tool where the information exists (directions to a practice,
text the coach I'm late, a card of this week's pickups, how many games this
month, who drives Thursday and their number). Seeded demo household, real
model, scored per ask: solved / composed a card or action / gave up / wrong.
Run before any change and after each part; numbers reported per run. The
owner's real gap log is read locally for asks marked "cannot" where the data
existed, to shape the set (nothing from it leaves this PC).

**b. A solve-it rule replaces the give-up rule.** "When no tool matches: find
the facts with read tools, then deliver them with the nearest general output:
an answer, `compose_card`, `show_card` or `open_on_phone`. Report a gap only
after that, and record what you tried." The gap log gains a *tried* field, so
the gaps that remain are real missing data or hands.

**c. Escalate give-ups to the stronger model.** When the light model's turn
ends in `report_gap(kind='cannot')`, the same turn reruns once on the flash
tier with the solve-it framing and a short plan step (facts needed, tools to
read them, output). Only give-up turns pay this; normal turns stay fast. Uses
the existing heavy pool order and the capped paid fallback; each escalation is
logged with its outcome so the eval and the log show whether it earns its cost.

**d. General hands: `open_on_phone`.** One new tool with a small fixed set of
kinds:

| kind | input | opens |
|---|---|---|
| `route` | event id, place name or address | directions in the person's navigation app |
| `call` | member/contact id or number | the dialer |
| `text` | member/contact id or number, optional body | the messages app |
| `link` | an https URL already in a tool result | the browser |

App pages stay with the existing `show_card`. The server resolves every target
(event -> location, member -> phone) and builds the URL; the model never writes
a URL or number itself, so it cannot invent one.

**Navigation app setting.** Each person picks Google Maps (default), Apple
Maps or Waze in *Profile & appearance*. Stored per member through
`settings_registry`. Route links: Google `https://www.google.com/maps/dir/?api=1&destination=`,
Apple `https://maps.apple.com/?daddr=`, Waze `https://waze.com/ul?q=&navigate=yes`.
All three open the app when installed and fall back to the browser.

**On the phone.** The reply carries `device_action {kind, label, url}`.
Argyle home and the Argyle DM show it as one large button under the line
("Directions to Lincoln Gym in Google Maps"). One tap opens it. It does not open
by itself: browsers block opening an app without a tap, and the tap is the
person's confirmation for calls and texts.

**Tests.** Stubbed-model TestClient runs for each `open_on_phone` kind and
for the escalation path (lite gives up, flash composes, one escalation only).
The eval is the measure of behaviour; it runs on demand, not in the gate.

**Hand path.** Event details get a *Directions* button built by the same server
function with the same setting, so a person can do by hand what Argyle does.
The existing Apple-only link in `maps.py` moves onto that function.

**Panel and speaker.** No phone to open there: Argyle says the address and
"ask me from your phone to open it". Pushing the link to the phone is a later idea.

**Once landed:** ask Argyle for things it has no tool for and it works them
out from what the app knows, ending in an answer, a card or one tap on the
phone. The eval numbers before and after say how much better it got.

## Piece 3: glass fluid orb

The chosen v3 look: lavender glass sphere, refraction, soft absorption, milky
swirl inside, softbox highlights, one look on light and dark pages. The
prototype source was lost with the old worktree; it is rebuilt from the saved
clips, stills and notes, and shown to the owner before it goes in.

- **Where:** everywhere `ArgyleOrb` draws today (Argyle home, DM ask button).
- **States:** idle (slow drift), listening (ripples, driven by mic level when
  the recognizer gives one), thinking (swirl), speaking (glow pulse).
- **Pipeline:** one WebGL1 canvas per page, one full-quad draw, one program,
  no textures (environment is procedural). Canvas capped at DPR 2 and the orb's
  CSS size. Renders only while visible; 30 fps idle, 60 while active.
- **Fallback:** a pre-rendered still of the same orb when WebGL is missing, on
  `prefers-reduced-motion`, on the Low tier, or when the cost check fails.
- **Cost first.** Before wiring it in, measure: ALU instruction count, compile
  time, GPU ms per frame at the largest size (96 CSS px at DPR 2), on this PC
  with 6x CPU throttle and on the Pi panel. Budget: under 1 ms GPU per frame on
  the Pi, compile under 50 ms; over budget means the still on that device.

**Once landed:** Argyle is the glass orb, and it shows what it is doing.

## Makers

Piece 1: Claude (me, small CSS), Codex review. Piece 2: eval set and the
prompt/escalation rules by me (they are design work), `open_on_phone`, the
setting and the Directions button by Codex, Gemini review.
Piece 3: Gemini (shader, can drive a browser), Codex review, my look check.
