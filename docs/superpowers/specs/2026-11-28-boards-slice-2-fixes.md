# Boards slice 2: fixes from the owner's second device run

Status: DRAFT for the owner. The scope was approved 2026-11-28 ("Go. You can raise it."); this text still needs the owner's OK. Amends `2026-11-27-presentation-boards-design.md`, `2026-11-28-boards-search-first-design.md` and `2026-11-28-boards-slice-2-amendments.md` (wins where they differ). Everything else in those documents stands.

## 1. What the owner saw (v2.499.1019, 2026-11-28 night)

> "I ran the outfit goal again. It took a long time (in my opinion) to get to the board stage. Then it told me it found 5 outfit options, 3 dresses and two shirt and skirt. The board shows 2 shirt and skirt options. Then it posted again and said it had two outfits. Same board. Also, one shirt is clearly a boys shirt."

> "The kept item slots are tiny on a phone in portrait. Also not sure exactly what I am supposed to do with them to proceed."

> "And that link at the bottom goes to an admin page from the PWA which is bad"

Causes, found in the code (the owner's mission record is not reachable from the dev shell: the add-on's `/data` is not on the Samba share and the dev token gets 401 from the Supervisor API):

| Seen | Cause |
|---|---|
| 3 dress looks missing | `boards.build_from_present` (`services/boards.py:711`) drops any option on a first board that does not fill every slot. A dress look has no skirt and no shirt. When 2 or more options survive, the `dropped` list is discarded, so nothing says so. Reproduced: a present of 3 dress looks and 2 skirt looks builds a 2-option board with no note. |
| Posted twice | A planned mission's work-stage `present` posts a board card (`services/missions.py:1976`); the plan's finish then posts the mission-done card naming the same board. |
| "Five ... options" survived | `boards.drop_wrong_counts` only matches a number followed within 3 words by the board noun, "options", "items" or "pieces". "five complete black band concert outfit options" has 5 words in between; "three knee-length dress looks" uses "looks". Verified with the owner's exact text. |
| A boys' shirt | Not traced (no record). Who the goal is for is never searched for or checked on the page. |
| Slow | The push loop in `main.py` runs one mission step, then sleeps 30 s behind all the loop's other work (`STEPS_PER_TICK = 1`). An outfit plan takes roughly 10 to 15 steps. Per-step timing is not measured yet. |
| Tiny kept tiles | `.chf-board-tray-tile` is `flex: 0 1 auto; min-width: 0`, so tiles shrink to fit the row instead of scrolling. |
| No next step from the tray | Tiles have no tap target. The tray only removes. A full kept set cannot be bought (Buy takes one board option). Find more was off. |
| Find more off, admin link | Every `find_options` call counts one question against the household's monthly research allowance (`find_search.py:291`, default 40). One outfit run spends 5 to 8. At the cap `boards.search_state` turns Find more off and links a parent to the admin settings page, also inside the PWA. |

## 2. An option holds the pieces it needs

- **Each option has its own shape**: the set of slots its items fill. A dress look (dress, tights, shoes) and a separates look (top, skirt, tights, shoes) sit on one board. The board's slots are the union of every option's slots, on the first board as on rounds (amendments section 3 already allows this for rounds).
- **The first-board rule** becomes: on an options board with more than one slot, every option has 2 or more items, each in a different slot. "Fills every slot" is gone. A single-item option keeps the existing refusal text.
- **Rounds may leave a covered slot out.** This settles the open slot call: a "dress options" round brings dress looks without a backup skirt. The round's composed goal says "each option is a complete outfit built from the pieces that go with it; an option does not need every slot on the board".
- **Nothing is dropped silently.** If any option fails (no record, no page URL, an invalid slot, a single item), the present is refused with every reason, as a failed present is today. The refusal counts toward the existing attempts. On the last allowed attempt the board is built from the options that pass, provided at least the minimum pass, and the person's message gains one server-written line: "Left off: 3 looks (no store page for 2 pieces, 1 piece without a slot)." The line is built from the drop reasons, never typed by the model.
- **The sheet** draws each option with its own items only. The compare table shows a slot row for an option only when that option uses the slot; a slot no option in view uses has no row.

## 3. Kept pieces and the tray

**What "complete" means.** Keep stays one item per slot. A kept set is complete when its slots exactly equal one option's shape on the board. The tray names the shape it is closest to: the shape with the most kept slots, ties broken toward the shape with fewer slots.

**The tray says where you are and what to do next.** One status line above the tiles:

| State | Status line | Action beside it |
|---|---|---|
| Nothing kept, Find more available | (no tray, as today; Find more alone) | Find more |
| Some kept, slots open | "Kept 2 of 4 pieces. Find more fills the rest." | Find more (its current label) |
| Kept from two shapes (for example a dress and a skirt) | "These pieces come from different looks. Remove one to finish a look." | none |
| Complete, parent viewing | "Your look: 4 pieces, about $113.39." | **Buy this look** |
| Complete, child viewing | "Your look: 4 pieces, about $113.39." | **Ask a parent to buy** |
| Find more cannot run (section 6) | the section 6 line | none |

The total uses the same rule as an option's total (search-sourced prices marked as today). With no prices: "Your look: 4 pieces."

**Tiles.** Fixed width (`flex: 0 0 auto`, 148 px on a phone), the row scrolls sideways with the next tile peeking. Thumbnail 40 px, role and title on two lines, each ellipsised. Tapping a tile opens the photo viewer (amendments 6a) on that item, with "Open at <store>" and Remove. The ✕ stays.

**Buy a kept look.** `boards.buy` also takes the kept set (`option_id` absent, `items` = the kept item ids, all from this board). It writes the same purchase checklist as Buy on an option (steps due today in Now, store links), and `board.purchase` records `{option_id: null, items, by, at}`. Buying stays the parent's decision.

**Ask a parent to buy.** A child's tap posts one card to the household's parents, "<name> wants to buy this look for <board title>" with the pieces and **Open**; a parent buys from the board. Repeated taps within 24 hours do not post again; the child's button reads "Asked a parent" meanwhile. This follows the owner's rule that a limit never just hides a control.

**Hand path and Argyle.** `board_keep` gains nothing; a new agent tool `board_buy(board, look)` where `look` is an option title or "kept", with the same checks (parent only; a child's request becomes the ask card). Every agent capability has its hand path; this one is the tray button.

## 4. One post per board per mission

- A work stage's `present` posts its board card only when the plan has a later work stage still pending, so the person can look while the rest runs. When the present is the plan's last work stage, it posts nothing; the plan's mission-done card carries the board.
- The done card always carries the board line and the count line (amendments section 6). Its prose is the finish summary, run through section 5.
- A non-planned mission is unchanged: one present, one done card with the board.

## 5. Counts come from the board, wider

`drop_wrong_counts` removes a sentence that states a count of anything on the board unless the count is right:
- **A count** is a number word (one to twenty) or a bare integer that is not part of a size, money, measure, date or time: not after "size", "sizes", "$", "#", a month name or "age"; not before a unit ("inch", "inches", "in", "cm", "mm", "oz", "%", "year", "years", "am", "pm", "ft") or a hyphen-joined unit ("2-inch").
- **Counted things** are the board noun and its singular, "options", "looks", "sets", "choices", "outfits", "items", "pieces", and every slot role on the board with its plural ("dress", "dresses"). Any number of words may sit between the count and the noun inside one sentence.
- **Right** means: pieces and items equal the board's distinct items; a slot role equals the number of options using that slot; anything else equals the board's options, or the round's options (the existing `allowed`).

Tests (both of the owner's texts verbatim):
- "Put together five complete black band concert outfit options for your daughter, including three knee-length dress looks and two knee-length skirt and button-down shirt looks, each paired with plain opaque black tights and closed-toe Mary Jane block heels around 2 inches in size 6 that can ship ahead of December 10." over a 2-option board: removed.
- "I assembled complete online band concert outfit options on your board for the December 10 concert, featuring black knee-length dress sets as well as knee-length pleated skirt and black button-down shirt combinations in girls size 14 and large, each paired with opaque black tights and closed-toe size 6 Mary Jane block heels around 2 inches." stays (no count; "10", "14", "6", "2" are a date, sizes and a measure).
- "Found 3 dresses" over a board with 3 dress options stays; over 2, removed.

## 6. Who it is for

- `find_options(what, facts, count)` gains `who`: a short phrase for whom the item is ("girl, 13, girls' size 14"). The planner fills it from the goal and earlier answers when the goal names a person; otherwise it is omitted. The search prompt includes it.
- The page reader adds a fact `fit_for` from the page: schema.org `audience` (`suggestedGender`, `suggestedMinAge`/`MaxAge`, `audienceType`), else department words in the title, breadcrumb or category ("Men's", "Boys'", "Women's", "Girls'", "Kids'", "Unisex"). Search-only candidates read the same words from the search title.
- **A clear mismatch is refused at present**, per item: "Option 2, slot 2 (Shirt): the page says Men's; this is for a girl." The match is a fixed table (girl: Girls', Women's, Kids', Unisex; boy: Boys', Men's, Kids', Unisex; woman; man; child; adult) with no model judgment. An unknown `fit_for` passes and is not shown.
- `fit_for` is shown on the item only when it is known and the board shows facts for that slot.

## 7. A mission runs without the 30-second wait

- Missions get their own loop, separate from the push loop. While a mission is runnable it steps back to back, with no sleep between steps. When none is runnable it waits on a wake event (a launch, an answer, a parent's approval, a browse result) or 30 s, whichever is first.
- One mission at a time, the step cap, the daily pro-call cap and every other gate are unchanged; the push loop no longer calls `missions.tick`.
- **Measured before and after.** Each mission step records its start and end (`started_at`, `ended_at` on the step). On a local run of the outfit goal with the real web and the paid key, Claude reports the time to the board and per step (model call, search, page checks, wait) before the change and after it.

## 8. Find more past the monthly research limit

- **The default monthly research allowance rises from 40 to 150** (owner, 2026-11-28: "You can raise it."). A household that saved its own value keeps it.
- **The monthly limit works like the daily one** (owner rule: a limit never just hides a control). At the monthly cap, `search.state` is `over_adult` for a parent ("Find more (over this month's research limit)", in-page confirm "This month's research allowance is used up. Run one more round?") and `over_child` for a child ("Ask a parent for more", parent approves from the card). A confirmed or approved round may exceed the monthly cap by that round's finds only (bounded by `mission_cap_finds`); nothing else does.
- **Find more stays off only when it cannot run**: Missions off, or no Paid Gemini key. The line says so plainly and holds no link in the PWA: "Find more is off. A parent can turn it on in Chauffeur's settings." On the admin pages it keeps the link to the setting.
- **No admin link outside admin.** The board view's `search.link` is drawn only when the sheet is open on an admin page. The PWA and the wall panel never draw it.

## 9. Tests that must exist

- Present: 3 dress looks + 2 skirt looks build one 5-option board with the union of slots; a 1-item option and an option with an unknown record refuse the present with every reason; on the last attempt the board builds from what passes and the message has the "Left off" line.
- Round: a "dress options" round with a kept skirt builds dress looks with no skirt.
- Shapes: keep complete for a dress shape; keep mixed (dress + skirt) gives the "different looks" state; the closest shape tie rule.
- Tray in the sheet (node run of the JS at 390 px): fixed tile width, scrolling, tap opens the viewer, each status line and button per state, parent vs child.
- Buy kept look: checklist written, `purchase.option_id` null with items; a child gets 403 from the buy route and the ask card instead; a repeat ask inside 24 hours posts nothing.
- Posts: planned mission with one work stage posts only the done card; with two work stages the first present posts a board card and the done card follows.
- Counts: the three section 5 cases verbatim, plus "size 6 shoes", "$40", "2-inch heels", "December 10".
- Who: a Men's page for a girl refuses the item with the section 6 note; Unisex passes; no audience passes.
- Missions loop: a runnable mission takes 3 steps with no sleep between them (fake clock); an idle loop wakes on launch within one second.
- Monthly cap: parent over cap gets `over_adult` and the confirmed round runs past the cap; child gets `over_child`; Missions off gives `off` with no link in a PWA view and the link in an admin view.
- Demo shots: `board_tray_partial`, `board_tray_complete` (parent), `board_tray_complete_child`, `board_search_over_month`, `board_mixed_shapes` (dress and separates looks on one board).

## 10. Calls made by Claude (check them)

- Complete = kept slots exactly equal one option's shape. Kept pieces from two shapes block Buy until one is removed, rather than guessing which look was meant.
- The last allowed present builds from what passes, with a server-written "Left off" line, instead of failing the board entirely.
- Ask a parent to buy is new: a child had no path toward buying a look.
- `fit_for` refuses only clear mismatches from a fixed table; unknown passes. The boys' shirt is untraced, so section 6 is checked against the next real-web run before landing.
- A round past the monthly cap is the only thing that may exceed it, and only by its own finds.
- Missions get their own loop rather than more steps per push-loop tick, so a long step cannot stall presence prompts or the Mind.
