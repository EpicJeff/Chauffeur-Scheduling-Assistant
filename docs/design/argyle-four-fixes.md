# Argyle: four fixes (orb in dark, waiting on return, navigate to an event, scroll vs dismiss)

Build 2dfb66. Four separate bugs, each fixed and landed as its own piece.

## Piece 1: Scrolling a tall card no longer dismisses it

**Cause.** The greeting carousel, the answer card and the card sheet each dismiss on any downward swipe of 65 px or more (`static/pwa_home.js`). They never look at scroll position, so a swipe down to scroll back up a tall card throws it away.

**Fix.** One shared gesture helper. At touch start it finds the nearest vertical scroller between the touch target and the home root and records its `scrollTop`. A downward swipe dismisses only when that scroller was at the top at touch start **and** is still at the top at touch end. A short card with no scroller behaves exactly as today. Sideways swipes (runner-up, dismiss answer) are unchanged.

**Owner can:** scroll a long card up and down freely; pulling down from the top still dismisses.

## Piece 2: The glass orb in dark mode

**Cause.** The orb shader already has a light and a dark environment, but the renderer hard-wires the dark setting to 0.5 (halfway), and the still image used when WebGL is off is one light-mode render. On a dark board the orb reads as a flat, milky lavender sticker with a pale ring around it and a grey glyph.

**Fix.**
- The renderer reads the page theme (`html.dark`) and eases the dark setting to 0 or 1 when the theme flips; no per-frame DOM reads (a class observer sets a target).
- Retune the dark branch so it reads as real glass on a dark ground: deeper amethyst body, much less milky scatter, Beer absorption doing the colour, a crisp Fresnel rim and softbox highlights, the lower crescent kept. The halo becomes a soft emissive bloom rather than a pale ring.
- In dark mode the box-shadow ring goes; a faint violet glow replaces it. The glyph goes white at a higher opacity with a soft shadow, so it reads.
- A second still image, `argyle_orb_still_dark.png`, rendered from the same shader at dark = 1, used under `html.dark`.
- Light mode is unchanged.

**Cost.** Same single draw per orb, same program, one extra uniform write per frame (already written today), no new textures in the GL path. One more PNG (about the size of the current one).

**Checked by:** before/after captures of the panel, the phone tab bar orb, Argyle home (idle, listening, thinking) in dark and light, shown in the chat.

## Piece 3: "Navigate to <event>" finds the event

**Cause.** The phone route matcher (`services/phone_actions.py`) only accepts an event when the whole title appears word-for-word inside what was said, or the reverse. Small differences (a hyphen, "afterschool" vs "after school", a trailing name or "the ... event") miss, and the target then goes to maps as a bare name search, which lands anywhere (Philadelphia).

**Fix.**
- Normalised title matching: case, punctuation and hyphens folded, joined/split words compared both ways, filler words dropped ("the", "event", "on my calendar", "today", "my").
- A token match: every meaningful word of what was said appears in the title (or the title's words in what was said). Ties go to today's next occurrence, then the next upcoming one, then the latest past one, as today.
- Ambiguity stays safe: two events at different places still return "look it up and pass its id".
- A bare name that matches no event and has no address is no longer sent as a world-wide search. The tool tells the model to check the schedule first; if that finds nothing it routes with the household's town appended, so a store or venue name lands near home.
- Two asks added to the live check set: "navigate to <event title, loose wording>" must return the event's place card.

**Owner can:** say "navigate to after school academy" and get the event's address.

Open question (from review): a bare city name ("Navigate to Chicago") now gets the home town appended. The tool tells the model to add a town after a comma for a place that is not an event, which covers most of these asks. Revisit if live asks show misses.

## Piece 4: Things that need you show up when you come back

**Cause.** Finished boards are only checked once, when Argyle home is first built (`POST /api/me/argyle_home/open`). Coming back to the app (wake, switch back, reopen from the home screen) never re-checks, and nothing on the server tells the app that something new is waiting: the stream only says "update" for schedule changes, and the app only reacts to it when a driver is selected.

**Fix.**
- **Server pushes.** A new stream message, `waiting`, is sent when a board search finishes or a mission starts waiting on a yes. Existing listeners ignore unknown messages, so it is additive.
- **App listens and re-checks.** On `waiting`, on coming back to the foreground, and on a back/forward-cache restore, Argyle home re-reads waiting boards and Needs you (the same open call and situations read it already uses), then redraws the greeting.
- **It never yanks what you are looking at.** If you are mid-answer, typing, listening or in a card sheet, the new item waits and shows the next time you are back on the greeting. A new item leads the greeting once, as today.
- Re-checks are coalesced (at most one in flight, at most one every 10 s) so a burst of stream messages costs one request.

**Owner can:** leave the app, have a board finish, come back and see it, or see it arrive while the app is open.

## Out of scope

Anything else in Argyle home's layout; the panel's chat bar; voice.
