# Argyle answers with cards (addendum, pieces 3 and 4)

Addendum to `argyle-live-check.md`. The before run showed the gap plainly: on 17 of 19 asks the model read the right data (calendar, drives, chores, dinner, shopping, weather, places) and then answered in text only. It reached for `show_card` twice in 19 asks. The server already has a fallback card (`attached_cards.from_results`), but it fires only when one read returns exactly one record, so any answer with two or more rows gets nothing.

**Approach: the card follows the read, on the server.** We stop relying on the model to pick a card. When a phone turn ends with no card, no phone action, and nothing changed, the server picks the card from the read tools that ran. If the model did call `show_card` or `compose_card`, its card wins. It costs no extra model call.

## Piece 3: read answers bring their app card

**What you can do once it lands:** ask "what's on today", "what's happening Thursday", "show my drives Friday", "what chores are left", "what's for dinner", "show the shopping list" or "what needs me", and the answer comes with the app's own card for it, not just a sentence.

| Read that ran | Card shown |
|---|---|
| `get_calendar_events`, `get_days` (the asker or the whole house) | `day`, from the start date through the end date (14 days at most) |
| `get_drive_digest` | `plan_day` for that date |
| `list_chores` | `chores`: `check` for a parent with chores waiting on them, else `available`; a child gets `mine` |
| `get_tonights_plate`, `suggest_dinner` with any dishes | `meal` for that date (today it needs exactly one dish) |
| `get_shopping_list_items` | `lists`, opened on that list when there is one |
| `list_open_findings` | `needs_you` |

- **Rules.** Only one read may have produced data. Two different reads (calendar plus chores, say) get no card rather than a guess. A read for another person's day gets no card, because `day` and `plan_day` show the asker's view. An error or empty read gets no card. A one-record result keeps today's richer event, dish or board card.
- **Who.** These are the same people who may use `show_card` today, on the phone only. Voice, the panel and the house account are unchanged.
- **Prompt.** One line in the phone prompt: when the answer is a list, say it in a sentence and let the card carry the rows. This keeps the reply short beside the card.

## Piece 4: answer cards for weather, dinners, places, household

**What you can do once it lands:** "show the weather", "this week's dinners", "find a pizza place nearby" and "household status" come back as a drawn card (facts, times or a list), built by the server from the read's own result.

- **Parts.** Weather gives facts (now, high and low, rain chance). Week dinners give times, one row per night. Place search gives a list of up to 5 places with distance. Household status gives facts. These are existing built-card parts: no new phone renderer.
- **Who.** Parents and adults, the same as `compose_card` today. Other members get the text answer.

## Also fixed in piece 3

- **Empty week card.** "Show my week" drew a `day` card with a title and no rows in the before run. I'll find out whether the phone or the live check's capture causes it and fix whichever it is.
- **"Loading projects…"** stays on screen above a projects card that has already loaded. I'll clear it once the list arrives.
- **Live ask set.** The restaurant-board ask expected a write tool, but the model rightly chose web research, which check mode skips. Its expectation becomes "research_question chosen, nothing run". New expectations for the cards above are added.

## Proof and cost

The unit tests cover each row of the table and each refusal rule. The live check runs after each piece lands, and each asked-for card must flip from text-only to card on the live app. I'll post before and after pictures here. The card is picked from the results the turn already has: no extra model calls, no extra Mapbox calls, and nothing new in the 3D scene.
