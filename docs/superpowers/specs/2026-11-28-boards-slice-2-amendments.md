# Boards slice 2: amendments from the owner's device run

Status: APPROVED by the owner 2026-11-28 ("Approve all"). Amends `2026-11-27-presentation-boards-design.md` (sections 6.3, 7.3, 7.5, 11, 13) and `2026-11-28-boards-search-first-design.md` (search suggestions footer). Everything in the boards spec's slice 2 still stands unless changed here.

## 1. What the owner saw (v2.499.1017, 2026-11-28)

> "I ran the band concert outfit project and got 4 outfits but they were presented as 2 boards. Some outfits repeated items which is fine. They were all shirts and skirts options so I asked for dress options. It went back and searched for dresses and presented a new board with options but they were just dresses and not full outfits. Then I asked to see all of the options on one board and it said it couldn't do that and noted it for the developer. Overall, it was a success I think, but still a little wonky. Tapping the search chips at the bottom just made them disappear but if I long pressed them I could see the page. I'm not sure they add any value though. All I want is the link to the item on the store's site, which worked."

Causes, found in the code (the live data is not reachable from the dev shell):
- **Two boards from one run.** In a planned mission every WORK stage that ends in `present` calls `boards.create` (`services/missions.py:1919`). Two stages, two boards.
- **A third board of bare dresses.** A done mission refuses answers, so "show me dresses" started a new mission with no `board_id`. Its `present` made a new board, and nothing in its goal said the options are complete outfits.
- **"All on one board" refused.** No tool or control can move options between boards.
- **Chips vanish on tap.** Google's suggestion links have no target, so the tap navigates inside the sandboxed frame; google.com refuses framing and the frame goes blank (`static/board_sheet.js:510`).

## 2. One board per goal

- **A mission makes at most one board.** The first `present` creates it and stores `board_id` on the mission. Every later `present` in the same mission (a later plan stage, or a retry) appends a round to that board. Each stage's `found` records the same board id. The board card is rewritten in place, and a new round posts one new card ("2 more looks"), as boards spec 6.4 already describes for rounds.
- **A follow-up on a board is a round on it.** A request for more or different options while a board is in focus, or named ("show me dresses", "find cheaper shoes"), goes to `board_find_more(board, note)`, never to a new mission. The planner and router prompts say so in those words; the tool description names the case. Test: a scripted model turn with a focused board and "show me dress options" produces one round on that board and zero new boards.
- An unrelated new goal in the same project still makes a new board (boards spec 7.5 is unchanged there).
- **The same in every conversation** (owner, 2026-11-28: "What happens when I tell Argyle to find other options in the argyle chat though? That's the main point of contact, not in the project. It should behave the same either way."). The Argyle chat (phone DM, panel Argyle, voice) and the project's thread all resolve "this board" with one function, `boards.for_conversation(focus_key, viewer, hint)`, in this order:
  1. a board named by the person (title words);
  2. the board on the newest chat message in this conversation that carries a board card, a mission-done card naming a board, or a round card;
  3. the board of the thread in focus.

  It never depends on the conversation's focus alone: a board card arriving in the Argyle chat sets no focus, focus expires after 24 hours, and a settled thread drops it. Every board tool (`board_view`, `board_find_more`, `board_keep`, `board_combine`) and the `start_mission_for` check below use this function. Each turn, the router tells the model the newest board in the conversation (title, noun, option count) when one was shown in the last 7 days.
- **The guard on new missions.** When `boards.for_conversation` finds a board shown in this conversation within the last 7 days, `start_mission_for` without `new_goal=true` returns the board's title and points to `board_find_more`. The model either calls it or, for an unrelated goal, repeats the call with `new_goal=true`. Test: the same scripted "find other options" turn in the Argyle DM and in the project thread produces one round on the same board and no new mission.

Supersedes boards spec call 13.2 ("a mission presents once"): a planned mission may present per stage, and every present lands on the mission's one board.

## 3. Rounds keep the board's kind of option

- **The round's composed goal carries the board's shape:** the original ask, the layout, the slot roles in use, one line saying what an option is on this board ("each option is a complete outfit: every piece that goes together"), the kept items as locked, likes and drops as signals, and the typed note. "Dresses" therefore reads as outfits built around a dress.
- **Slots may grow across rounds.** A round's `present` may add slot roles (for example "Dress" beside "Top" and "Skirt"). Each option fills the slots it uses; the board's slots are the union. Keep stays one item per slot.
- **Deterministic check.** On a multi-slot board, a round option with a single item is refused with the note "Each option on this board is a full set; add the pieces that go with it." The refusal counts toward the existing three present attempts.

## 4. Combine boards

- **Who and where.** On a project with two or more boards of the same layout, the board sheet's menu offers "Combine with…" listing the other boards. Anyone who can keep on both boards may use it (boards spec 7.1). Different layouts are not offered (a control shows only if it can deliver). In-page `promptConfirm` names both boards before it runs.
- **What it does.** `boards.combine(into, source, actor)`: each round of the source board is appended to the target as a new round, round note "From <source title>". Source keeps fill the target's empty slots; where both hold a slot the target's keep stays, and the toast names what was not carried ("Kept the target's heels; the other board's heels are in its look 2"). Reactions, lookups, finds and image cache entries move with the options, so provenance holds. The source board is then removed and its card is rewritten to "Combined into <target title>" with an Open button to the target. Both writes are version-checked (409 on a stale version).
- **By voice or chat.** Agent tool `board_combine(board, into)` with the same checks. Every agent capability has its hand path; this one is the menu item above.
- Nothing a person could see is lost: every option, keep (or its note), reaction and link survives on the target.

## 5. Search suggestions footer

- **They must stay.** The Gemini API terms require grounded results to be shown with their Search Suggestions, unmodified (up to 5). The household's Gemini route therefore keeps the footer; Claude and OpenAI searches have none.
- **Tap fix.** The frame gets `sandbox="allow-popups allow-popups-to-escape-sandbox"` and the srcdoc is prefixed with `<base target="_blank">` (Google's markup is not altered). A tap opens Google's results in a new tab.
- **Compact.** One footer block under a small "Searched on Google" label, frames sized to their content, no extra margins. Never `allow-scripts`.
- **Known risk, no change (owner, 2026-11-28).** The terms also say grounded results go only to the end user who submitted the prompt and restrict caching. A household board shows them to the project's audience and keeps them with the board. Recorded here; revisit if Google tightens enforcement or the app reaches outside one household.

## 6. Counts come from the board

The owner's screenshots of the same run (2026-11-28) show three more faults:
- The dresses DM said "Found six black concert-appropriate dresses" over a card reading "3 dresses". The model wrote the summary and counted what search returned, not what the board kept.
- The outfit DM repeated "8 items found; 6 checked on the store page, 2 from search only." twice, one line per board (`missions._board_count_summary`), with nothing saying which board is which.
- The done card listed two boards whose titles truncate to the same "Band Concert Outfit, Tights, and S…".

Rules:
- **A summary never states a count the board does not show.** In a `present` summary, a sentence that gives a number (digits or number words) for the board's options or items, and disagrees with the board, is removed before the DM is sent. The server's count line carries the true numbers. A board is never refused for its prose. Tests: "Found six dresses" over a 3-option board loses that sentence; "Three looks from $108" over 3 options keeps it.
- **The count line names options first:** "4 looks · 8 pieces: 6 checked on the store page, 2 from search only." Single-slot boards keep "3 dresses: 2 checked on the store page, 1 from search only." The option noun is the board's own (from the present's `noun`, else "options").
- One board per mission (section 2) leaves one count line and one board row on the done card. Where a message must name more than one board (Combine's toast), each line starts with the board's title.

## 6a. Tap a photo

Owner (2026-11-28): "I also found myself wanting to tap on the images at the top of the board to either view the image larger or open the store page directly."

- Tapping a photo in an option's hero collage opens a full-screen photo viewer on that item: the photo at full sheet width, then the item title, store, price and its "page" or "search" mark, an "Open at <store>" button (the same link as the item row, new tab), and the Keep toggle.
- Swipe left and right moves through that option's photos; tap outside, the close button or Back (one history entry, as the sheet does) returns to the same option.
- The photo is the cached proxy image (boards spec 9) at its 800 px size; no second fetch and no hot-linking.
- The board card's hero in chat keeps opening the board, not the viewer.
- Demo shot `board_photo_viewer`.

## 7. Also in slice 2

- **Buy checklist** moves from boards slice 3 into slice 2 (the owner's slice 2 list). Book and contact stay in slice 3.
- **Demo shot** `board_search_only` (hub request chauffeur-board-from-search-shot-1): a board where at least one option is shown from search, with its "Couldn't open the page" note and a "Couldn't find" line visible. Seeded in `tools/demo_seed.py`, shot in `tools/demo_capture.py`.
- **Single-flight image fetch.** One upstream fetch per (board, lookup) even when the card hero and the sheet request an uncached image at the same moment (seen once in slice 1: 5 fetches for 4 photos).

## 8. Shipped separately

- v2.499.1018: the "Noted for the developer ... Tell the person plainly ..." reply. `report_gap` now returns a person-facing message and keeps the model's instruction in `next`. It was a router fallback (a tool's message becomes the reply when the model writes no closing line), not a boards fault.

## 9. Tests that must exist (beyond boards spec 12)

- The summary count rule and the count line wording from section 6, through a real `present` on a faked mission.

- A planned mission with two WORK stages that each `present`: one board, two rounds, one card rewritten plus one new-round card.
- A focused board plus "show me dress options" (scripted model): `board_find_more` called, the round's composed goal names the option shape and the kept items, one board.
- A multi-slot round option with one item is refused with the exact note; a third failure falls back to text as today.
- Combine: options, keeps (with the conflict rule), reactions, lookups and images move; the source board 404s afterwards; its card points to the target; a kid who can see both may combine; different layouts are refused by the server; stale version returns 409.
- `board_combine` tool through the real registry with the same refusals.
- A node run of the footer HTML: sandbox carries both popup tokens, never `allow-scripts`, srcdoc starts with the base target.
- Two concurrent image requests for one uncached lookup: one upstream fetch.

## 10. Calls made by Claude (owner did not decide these; check them)

- Combine is open to anyone who can keep on both boards, kids included, with an in-page confirm; it removes the source board after moving everything.
- Where both boards keep the same slot, the target's keep wins and the toast names the other.
- The single-item check applies only to rounds on multi-slot boards, not to a first present.
- A round may add slot roles; slots are never removed by a round.
- Tapping a collage photo opens a viewer with an "Open at <store>" button, rather than jumping straight to the store (it covers both of the owner's wishes; the store is one more tap away).
- A summary sentence with a wrong count is removed, not sent back to the model; the count line says "looks · pieces".
