# Argyle's cards fit the answer (summary, rev 2)

Full design: docs/design/argyle-cards-fit.md

**Why it falls short.** Cards in Argyle home are full app screens clipped to 244 px from the top (tabs, past items, an empty 8 AM grid). `show_card` only takes today or tomorrow, there is no dinner card, the projects card takes no id, and phone actions are a bare bubble. Plan approvals only post to chat.

**Design owned by parts, not the model (the answer to whack-a-mole)**
- Rich parts that point at real records: event, place (route map), dish (photo), person, board. Argyle names the record; the renderer draws it well. Fix a part once, every card using it improves.
- Layout rules live in the renderer: image or map leads when one exists, one headline, one primary action, long lists fold.
- The server attaches the right card when Argyle answers about a known record in plain text.
- A look critic: the eval screenshots every answer's card at phone size and a vision model scores it on a rubric (leads with the answer, uses the image, no text wall, action visible). Run nightly; taste becomes a number.

**Rules**
1. Every card gets a compact view that leads with the answer. No blind clip; Show all still opens the full screen; nothing removed.
2. Known subjects answer with a card; text only when none fits.
3. Argyle never claims work it has not started.
4. Anything waiting on you is a Needs you card with Approve on it, shown first when you come back; a finished board leads the next greeting once.

**Cards**
- Day: any weekday; today starts at now.
- Drives: list of next drives with leave by.
- Chores: your OK first with Verify on the row; no tabs.
- Dinner (new): dish photo, hands-on time, sides, recipe link.
- Go there (new look): event name and time, place, a static route map (Mapbox, already used, within its cap), drive time, leave by, Directions. No map key: a drawn placeholder, never a broken image.
- Projects: opens the right project or board, never another project's.

**Check.** Fixed asks at phone sizes, light and dark, judged on compact-card screenshots; look critic at least 4/5 on each; restaurant flow end to end including leaving and reopening the app.

**Pieces**
1. Cards that answer: rich parts, compact views, Dinner and Go there cards, server-attached cards, look critic. Once landed: Thursday, drives, chores, dinner and directions give a good-looking card without tapping.
2. Waiting when you come back. Once landed: the restaurant flow works end to end.

**Split.** Codex: server, parts data, prompt, Needs you feed, eval and critic. Gemini: card views, route map look, screenshots. Claude: contract, reviews, look checks.

Estimate: likely 24 h, worst 44 h.
