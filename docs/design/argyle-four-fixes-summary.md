# Argyle: four fixes (summary)

Full design: `docs/design/argyle-four-fixes.md`. Each fix lands as its own piece, in this order.

**1. Scrolling a tall card no longer dismisses it.** Today any 65 px downward swipe dismisses, whatever the scroll. Fix: a swipe down dismisses only when the card's scroller was at the top when the finger went down and is still at the top when it lifts. Short cards behave as now. Applies to the greeting card, answer cards and the card sheet.

**2. Glass orb in dark mode.** Cause: the shader's dark setting is hard-wired to halfway, and the still image (no-WebGL fallback) is a light-mode render, so on a dark board it reads as a flat milky sticker with a pale ring and a grey glyph. Fix: follow the page theme; retune the dark look as real glass on dark (deeper amethyst body, less milk, crisp Fresnel rim and highlights, soft bloom instead of a ring); white glyph; a dark still image. Light mode unchanged. Same one draw per orb, no new textures. Before/after shots of panel, tab bar and Argyle home states in both themes.

**3. "Navigate to <event>" finds the event.** Cause: the event match needs the exact title word-for-word; any small difference falls through to a world-wide maps search for the words (Philadelphia). Fix: forgiving title match (punctuation, joined words, filler like "the ... event" ignored), nearest occurrence wins, two places still asks. A name that matches no event is checked against the schedule first, then routed near home rather than world-wide. Two loose-wording asks join the live check.

**4. Things that need you show up when you come back.** Cause: finished boards are checked only when Argyle home is first built; coming back never re-checks, and the server never tells the app something new is waiting. Fix: the server sends a `waiting` stream message when a board finishes or a mission waits on a yes; the app re-checks on that, on returning to the foreground and on a cache restore, and redraws the greeting. It never replaces what you are looking at: a new item waits until you are back on the greeting. Re-checks are coalesced.
