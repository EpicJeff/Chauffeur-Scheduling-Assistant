# Presentation boards, search first: find the options, check the pages, say what could not be checked

Status: DRAFT for the owner's review, 2026-11-28. The direction is approved; this document is the detail. Branch `search-first`.
Owner rulings 2026-11-28: photos come only from pages we opened; `find_options` v1 does not use Brave or SerpApi (fine later for households whose research route is set to them, but no build time or quota spent on it now).
Extends: `docs/superpowers/specs/2026-11-27-presentation-boards-design.md` (the boards spec). Where this document and the boards spec disagree, this document wins; the sections it replaces are named in section 3.

## 1. Why

The owner's device run on 2026-11-28 ("find an outfit for a band concert") never reached a board. The look-up path worked as built. The build was the problem: a board could only show items whose store page we had opened and read, and the big stores do not let us read them.
- Target sends nothing our Chromium can read.
- Amazon serves a bot wall to a plain fetch, and its product pages have no JSON-LD or `og:` tags.

Every option needed a readable page, so the mission ended in text.

The owner then asked "Why can't the agent just search", and set the flow in their own words:

> "the agent searches and finds matching items. It tries to open the pages for those items ... to get images, price, available sizes, shipping times, etc. if it can't open the site or can't find all of that info, just be honest and say what couldn't be found. It can still show what it got from search with a link"

And the scope:

> "we are not designing solely for the shopping case ... need to be able to handle most/all types of requests"

## 2. Goals, non-goals, anti-goals

Goals
- **Search is how options are found.** One new planner action, `find_options`, runs a grounded web search for one kind of thing and returns candidates. Each candidate carries a link the search actually returned, and the facts the planner asked for.
- **Opening the page makes a candidate better, never decides whether it shows.** The server tries each candidate's page with no planner step. What the page proves (photo, price, sizes, dates, phone) replaces or adds to what search said.
- **Every fact says where it came from:** the page, or search. Whatever the planner asked for and nobody found is listed on the item: "Couldn't find: sizes, shipping."
- **Any kind of request.** The readers and the fact names cover products, events, camps and classes, local services, places to stay, recipes, and anything else through a generic reader.
- **Fewer pro-model calls.** One `find_options` replaces a planner step per page.

Non-goals
- Computed facts (distance from home, travel time). They are listed as a later reader in section 11.
- Price watching, promo codes, map and timeline layouts. These are unchanged from the boards spec.
- Retrying a blocked store from the board ("Check again"). A retry has no reason to succeed, so by the boards spec's own rule there is no button.
- Browsing to find options. `browse` stays for forms and booking (boards spec 7.6).

Anti-goals (failure even if it works)
- A link nobody returned. A candidate's link is always a URL the search provider cited or a page we fetched. A URL the model typed never becomes a link.
- A fact with no source. Facts are never typed by the planner. They come from a page reader or from a search citation, and the board shows which.
- A price or link hidden inside free text. The option note may not hold a money amount or a URL.
- Dropping an option because its store blocks us. That is the bug this document exists to fix.
- Pretending a search fact was checked. "From search" is drawn as plainly as "on the page".

## 3. What this replaces in the boards spec

- **6.1 (product look-up tool)** becomes the page check in 4.3. `look_up` stays as a planner action for a page the planner already has (a link the person sent, a page from a thread). It now reads any page, not only products, and the same readers run.
- **6.2 (provenance rule)** is replaced by 4.4 and 4.5. Links come from search citations or fetched pages. Images still come only from a page we fetched. Prices and facts come from a page or from search, tagged with the source.
- **6.3 (`present`)**: items still name records by id. `facts` changes from `{label, value}` pairs the model typed to **fact keys** the model picks from the record (4.5). An option no longer needs its items to have been read from a page.
- **Section 13, call 10** ("browse `LEARNED:` prices do not count as sourced") is unchanged. A browse finding is still not a source.

Everything else in the boards spec stands: the vocabulary, layouts, the card, the sheet, the audience rules, Keep and Find more (slice 2), commit (slice 3).

## 4. The flow

```
planner                      server (no planner steps in between)
-------                      ------------------------------------
find_options(what, facts) -> grounded search -> candidates attached to cited URLs
                             -> page check per candidate (parallel, bounded)
                             -> one record per candidate, each fact tagged page|search
                          <- compact list: record id, title, store, facts, missing, checked
(more find_options for other slots)
present(options -> record ids, fact keys) -> board
```

### 4.1 The `find_options` action

```
{"action":"find_options",
 "what":"black women's dress heels, 2 inch block heel, under $60",
 "facts":["price","sizes","shipping"],
 "count":6}
```

- `what` is one kind of thing in words. Bounds: up to 200 characters, local where the goal is local. The family context header already gives the planner the home location.
- `facts`: 1 to 6 short names of what matters for this choice. They steer the search prompt and the page readers, and they define what counts as missing. Known names map to structured readers (4.3). Any other name ("license", "pickup window") goes to the generic reader.
- `count`: wanted candidates, 3 to 8, default 6.
- The result reaches the planner whole, not clipped by `_compact` (as `look_up` results do today). For each candidate: `record`, `title`, `store`, `checked` (`page` or `search`), `facts` (key, value, source), `missing`, and `check_note` when the page could not be read ("store blocks automated readers"). Also returned: `dropped` (candidates with no citable link) and `queries` (what the provider searched).
- Planner rule (prompt): "To find things to choose among, use find_options, once per kind of thing (a multi-slot board needs one per slot). Name the facts that matter for the choice. Use research to answer a question, and look_up only for a page you already have."

### 4.2 Search and the link rule

Search is the main model's own grounded search, one adapter per provider (owner ruling 2026-11-28: no Brave or SerpApi in v1). When the household's research route is not `model` (it picked Brave or SerpApi for research), or the provider cannot search (Ollama), `find_options` is refused with a note naming the setting, and the planner falls back to `research` plus `look_up`. That keeps the `services/web.py` rule that research never wanders onto a route the household did not pick.

| Route | What search gives | How a candidate gets its link |
|---|---|---|
| Gemini grounding (`model`, Gemini) | answer text, `groundingChunks` (cited URLs, resolved from Google's redirect links), `groundingSupports` (text spans to chunks) | the chunk that supports the candidate's line |
| Claude web search (`model`, Anthropic) | text blocks with `citations` (url, cited_text) | the citation on the candidate's text block |
| OpenAI web search (`model`, OpenAI) | `output_text` with `url_citation` start/end spans | the citation span over the candidate's line |

The search prompt asks for one candidate per line in a fixed plain format: title, store, then `label: value` pairs for the named facts. It does not ask for JSON, because grounded answers carry their citations on text spans.

**Link rule** (revised by the Task 0 spike, `docs/superpowers/reports/search-first-spike.md`).
- A grounding redirect is resolved by its first hop only: the `Location` header, with redirects off. The destination site's own redirects are never followed, because Walmart sends an automated `HEAD` to its bot wall and that wall URL would become the link.
- A candidate's link comes from the cited URLs that support its line. Gemini usually supports one line with several pages of the same site (product page, category page, reviews page), so the URLs are grouped by host:
  - one host: that host;
  - several hosts: the host whose name matches the line's store or title;
  - otherwise the host with strictly the most supporting citations (a business's own pages beat one directory page);
  - otherwise the line is dropped and counted.
- Within the chosen host, the link is the URL whose path shares the most words with the line's title (ties: the earliest citation).
- When the model's line names a URL that equals a cited URL (after normalising scheme, `www.`, trailing slash and tracking parameters), that URL wins. A URL the model typed that matches no citation is ignored.
- A line with no support is dropped and counted in `dropped`.
- Candidates are deduplicated by normalised URL plus title, not by URL alone: one camp page can list three sessions, and each session is its own option.
- Gemini's support segment offsets are UTF-8 byte offsets; the answer text routinely holds non-ASCII characters (`–`, `’`).

The search prompt asks for one specific thing per line with its own page (never a category page, a search results page or a list article) and asks to spread the options across different stores or providers. In the spike, that one sentence turned five Walmart items out of six into six different stores. The find search uses the model's default thinking level: low thinking was three to five times faster but chose category pages for two of six heels.

**Search facts.** A `label: value` pair on a supported line becomes a fact with `source: search` and the cited URL. A value that names a different store's price ("$49 at Kohl's" on a Target line) is not caught by this check. Section 10 notes that.

Google requires grounded results to be shown with its Search Suggestions. `searchEntryPoint.renderedContent` is stored per round and drawn in the sheet footer inside a sandboxed `iframe srcdoc` (no scripts, popups allowed). The Claude and OpenAI routes have no such requirement and store nothing.

### 4.3 The page check

For each candidate, in parallel, with no planner step:
- Fetch through the existing `page_lookup.fetch` guards (public addresses only, every redirect hop checked, size cap, time cap).
- Chromium fallback on a refusal status, a wall, or a plain page with under 1,000 characters of text and no JSON-LD of a type in the table below. "No product data" alone does not trigger it any more: camp and plumber pages never carry product data, and in the spike that sent 27 of 29 pages through Chromium.
- Walls are detected as v2.499.1016 does, plus the title "Robot or human?" and the path segment `blocked` (Walmart). The spike found that wall stored as a product title by today's look-up.
- **The page must show the item.** When fewer than half of the candidate title's words of four or more letters (minus a short stop list) appear in the page's title or text, the page counts as not read: the item keeps its search facts with `check_note` "The page did not show this item." This catches app shells that serve a site-wide title to every reader (DSW) and most category pages.
- A wall is never read as content.

Then the readers run on whatever page arrived.

**Structured readers (no LLM).** These read schema.org JSON-LD, microdata where cheap, and `og:` and `product:` meta.

| schema.org type | Fact keys it fills |
|---|---|
| `Product`, `ProductGroup`, `Offer`, `AggregateOffer` | `price`, `availability`, `sizes` (variant `size`), `colors` (variant `color`), `shipping` (`shippingDetails`: rate, transit days), `rating` (`aggregateRating`), `brand` |
| `Event`, `EducationEvent`, `Course`, `CourseInstance` | `dates` (`startDate`/`endDate`), `times`, `location`, `price` (offers), `ages` (`typicalAgeRange`), `availability` |
| `LocalBusiness` and subtypes (`Plumber`, `HomeAndConstructionBusiness`, ...) | `phone`, `address`, `hours` (`openingHoursSpecification`), `rating`, `area` (`areaServed`), `price` (`priceRange`) |
| `LodgingBusiness`, `Hotel`, `VacationRental` | `address`, `rating`, `price`, `checkin`, `amenities` |
| `Recipe` | `time` (`totalTime`), `serves` (`recipeYield`), `rating`, `diet` (`suitableForDiet`) |
| any page | `title`, `store` (`og:site_name`, else host), `image` (`og:image` or the typed image), canonical URL |

The known fact names the planner may use are exactly the keys above. Synonyms map onto them: "cost" becomes `price`; "shipping time" and "delivery" become `shipping`; "sizes available" becomes `sizes`. The synonym table lives in `services/page_facts.py`.

**Generic reader (one cheap-model call, only when needed).**
- It runs when requested facts are still missing after the structured readers and the page has readable text.
- Input: the page text (`web.html_to_text`, up to 12,000 characters) and the missing fact names.
- Output: `{name: {value, quote}}`.
- A fact is kept only when two checks pass:
  - its `quote`, with whitespace and case normalised, appears in the page text;
  - for values with digits, every number in the value appears in the quote.
- Values are capped at 40 characters (the contract's fact limit). A failed check drops the fact; it does not retry.
- This is how a camp page with no schema still yields "Dates: July 7 to 11" and "Ages: 6 to 11", each with the sentence that says so.

**Merge.**
- A page fact replaces a search fact with the same key.
- A search fact stays only for keys the page did not give.
- `missing` = the requested keys with no fact from either source.
- `checked` = `page` when the page was read (whether or not it gave every fact), `search` when it was not.
- `check_note` says why the page was not read, in the words look-ups already use ("That store blocks automated readers.", "The page took too long to read.").

**Bounds.**
- Up to 4 plain fetches at once; Chromium one page at a time, at most 3 renders per `find_options`.
- The search call has its own 180-second timeout; the spike measured 23 to 94 seconds at the default thinking level.
- The page checks have a wall-clock limit of 90 seconds, counted from the end of the search. A page still pending at the limit keeps its search facts with `check_note` "Not checked in time."
- Each page check counts against `mission_cap_lookups` (default 30), as look-ups do today. Past the cap, candidates are returned search-only with `check_note` "This mission has used its page checks."

### 4.4 Records: one record per candidate, facts with sources

The lookup record (boards spec 6.1) grows, so slice-1 boards keep working:

```
record
  id ("lk_" + 10 hex), mission_id, origin ("search" | "page")
  url                 the cited URL (search) or the requested URL (look_up)
  final_url           after redirects, when the page was fetched; else null
  title, store
  image_url           only from a fetched page; else null
  price, currency     the price fact, duplicated for slice-1 readers and the image route
  price_source        "page" | "search" | null
  facts: [ {key, label, value, source: "page"|"search", url, quote?} ]
  requested: [keys]   what the planner asked for
  missing:   [keys]
  checked:   "page" | "search"
  check_note          null or the reason the page was not read
  find_id             groups records from one find_options call
  fetched_at
```

- `label` is the display name for the key ("Sizes", "Ships", "Ages").
- `quote` is kept for page facts from the generic reader. It is not shown on the board. It is there so a reviewer or a later "why does it say that" can point to the sentence.
- A `find` row stores the call: `{id, mission_id, what, facts, queries, provider, suggestions_html, dropped, at}`.
- Records and finds are deleted with their mission's project, as lookups are today (`boards.delete_for_project`).

### 4.5 `present`, revised

```
{"action":"present","title":"Concert outfit","layout":"options","noun":"looks",
 "slots":[{"role":"Dress or top"},{"role":"Tights"},{"role":"Heels"}],
 "options":[{"title":"Look 1","note":"Midi dress, opaque tights, block heel",
   "items":[{"slot":0,"record":"lk_1a2b3c4d5e","show":["price","sizes"]}, ...]}],
 "commit":"buy","summary":"Three looks from about $118.","next_action":"Pick or keep pieces"}
```

- `record` names a record from this mission, or from a kept item's earlier round (slice 2). `lookup` is accepted as an alias for one release.
- `show`: up to 4 fact keys to draw on the item, in order. The server fills the values from the record. A key with no fact on the record is not drawn; the item's missing line covers it. The planner never types a fact value. A `facts` list of `{label, value}` is refused, with a note saying to use `show`.
- `note` and `summary`: plain text. A money amount (`$`, `€`, `£`, or a number followed by a currency word or code) or a URL in an option note is refused with a note. A summary may say "about $118" only when that number is a board total the server computed; otherwise it is refused the same way.
- Validation otherwise as before: counts, slots, one refusal note, a second failure falls back to `finish`.
- **No item is dropped for being search-only.** Items are dropped only for naming a record that does not exist in this mission (an invented id), or for a bad slot.

### 4.6 What the board shows

All of it goes through the existing board sheet and card builders (section 7).

- **Item line**: title, store, price, link (always), photo or placeholder, then the shown facts.
- **Fact source.** A page fact is drawn plain. A search fact gets a small muted tag: "Sizes 6 to 10 · from search". A price from search reads "$49 · from search".
- **Missing line** under the facts, only when something is missing: "Couldn't find: sizes, shipping."
- **Unread page**: when `checked` is `search`, one line replaces the photo row's caption: "Couldn't open the page (store blocks automated readers). Shown from search." The link still opens the store. The photo slot shows the existing placeholder with the store's initial, never a stock image.
- **Totals.**
  - The option total sums the item prices when every item has a price in one currency, whatever the sources.
  - When any part came from search, the total reads "about $118" and the card line reads "3 looks · from about $118".
  - A missing price still makes the total `null`, as before.
- **Search footer**: the stored Google Search Suggestions for the board's rounds, in the sandboxed frame, at the end of the sheet.
- Boards from slice 1 have no sources on their facts and no `checked`. They render exactly as today: facts plain, no missing line.

### 4.7 Spoken form and the done message

- `boards.spoken` adds the check count when not everything was checked: "I found three looks for the concert outfit, from about 118 dollars. Two of the stores wouldn't let me check their pages, so those prices are from search. Open the board on your phone to pick."
- The finish DM and the thread line use the same counts: "6 heels found; 4 checked on the store page, 2 from search only."

## 5. Worked examples

### 5.1 The concert outfit (multi-slot, buy)

Goal, from the device run: "an outfit for a band concert: black dress, or black button-down and skirt, black tights, black 2-inch heels."

1. The planner calls `find_options` four times, one per kind of thing, each with `facts: ["price","sizes","shipping"]`: black dress; black button-down blouse with black skirt (two finds); black opaque tights; black 2-inch block heels.
2. Heels search: Gemini cites six product pages (Target, Amazon, Old Navy, DSW, Zappos, Payless). One line had no support and is dropped (`dropped: 1`), leaving five candidates.
   - Old Navy: page read. `Product` JSON-LD gives price $34.99 and in stock; `ProductGroup` variants give sizes 6 to 11. Shipping is not in the JSON-LD. The generic reader finds "Free shipping on orders $50+" in the page text. All three facts come from the page.
   - DSW: page read. Price and sizes from JSON-LD. Shipping is not on the page; search said "free shipping", so that one fact is tagged from search.
   - Zappos: page read through the Chromium fallback. Price, sizes, and `shippingDetails` give "free, 2 to 4 days".
   - Target: the page renders nothing. Search gave "$29.99" and "sizes 5 to 12". The item shows both tagged "from search", "Couldn't open the page (store blocks automated readers)", and "Couldn't find: shipping." The link opens Target. No photo.
   - Amazon: bot wall on plain fetch and in Chromium. Search gave a price and nothing else. The item reads "$38.00 · from search", then "Couldn't find: sizes, shipping."
3. Present: layout `options`, three looks, `show: ["price","sizes"]`, commit `buy`. The look containing the Target heels has a total of "about $112".
4. Card: "3 looks · from about $112".

Before this design the same run ended in text. Now it ends in a board with five heel options, three fully checked and two honest about what they are.

### 5.2 A summer camp (single slot, compare, book)

Goal: "Day camps for a 9-year-old near us, a week in July, under $400 a week."

1. `find_options(what: "day camps for age 9 in <town> July 2027 weekly", facts: ["dates","ages","price","hours"], count: 6)`.
2. Candidates come from camp sites, the city recreation department, and a YMCA page.
   - YMCA: an `Event` per session gives `dates`, `price` and `location`; `typicalAgeRange` gives `ages`. Hours are not structured, so the generic reader finds "Camp runs 9:00 am to 3:30 pm" and keeps it with that quote.
   - A small camp's own site: no schema. The generic reader finds dates, ages and price, each with its quote. It finds no hours, so the item reads "Couldn't find: hours."
   - City registration (ActiveNet): script-rendered and readable in Chromium. The generic reader finds dates and price; ages are only on a PDF, so ages are missing.
   - A review aggregator listing: bot wall. It shows the search facts (price "$350/wk · from search") and the open-page note.
3. Present: layout `compare` (columns are camps; rows are the shown facts: Dates, Ages, Price, Hours), commit `book`.
   - A missing cell reads "not found", and the column's footer carries "Couldn't find: ...".
   - A search cell carries the tag.
4. Book (slice 3) launches a booking mission for the chosen camp through the existing release asks and submit gate.

### 5.3 A plumber (single slot, local service, contact)

Goal: "A plumber for a leaking water heater, available this week."

1. `find_options(what: "plumber water heater repair near <town>", facts: ["phone","rating","hours","area"], count: 6)`.
2. Candidates: plumbers' own sites, a Yelp listing, an Angi listing.
   - A plumber's site with `Plumber` JSON-LD gives `telephone`, `openingHoursSpecification`, `areaServed`, and `aggregateRating` when present. The site says "24/7 emergency service". It is not a requested fact, so it is not extracted. The planner can name `emergency` in `facts` when the goal says urgent; that name goes to the generic reader.
   - Yelp: wall. Search gave "4.7 stars (212 reviews)" and the phone number. Both are tagged from search, and the link opens Yelp.
   - A plumber's site with no schema: the generic reader finds the phone and hours with quotes. The rating is missing (sites rarely state their own).
3. Present: layout `options`, single slot, `show: ["phone","rating","hours"]`, commit `contact`.
   - Contact proposes a thread for the chosen plumber (existing `create_thread` rail).
   - The phone is shown as text. Tap-to-call is an existing pattern that the UI half reuses for page-sourced phones only. A search-sourced phone is drawn as text with its tag, so a stale number from a directory is not one tap from dialing.
4. "Available this week" cannot be read from a page. The planner says so in the summary rather than inventing it: "Availability needs a call or a booking page; none of these list open slots." A browse of a booking page, when one exists, is a follow-up the person can ask for.

## 6. Cost and limits

| | Before (slice 1) | After |
|---|---|---|
| Planner (pro) calls to gather 6 options | about 6 to 8 (a look_up step each, plus research) | 1 per kind of thing (`find_options`) |
| Grounded searches | 1 or more `research` calls, whose results have no items | 1 per `find_options`, billed by Google per search query on the paid key; counts 1 against `web_research_cap` |
| Page fetches | 1 per look_up | up to `count` per find, parallel, no LLM |
| Cheap-model calls | 0 | at most 1 per page whose structured data lacks a requested fact (flash, around 4,000 input tokens) |
| Chromium renders | as needed, unbounded per mission except by look-ups | at most 3 per find, one at a time |

New settings, in `services/settings_registry.py` beside the mission caps:
- `mission_cap_finds`: find_options calls per mission, default 6.
- `find_check_seconds`: the wall-clock limit on a find's page checks, counted from the end of its search, default 90. The search call itself times out at 180 seconds.

`mission_cap_lookups` keeps counting page checks.

The look-development cost report (owner rule: cost before visuals) for the UI half covers:
- added DOM per item: one tag span per search fact, one missing line, one note line;
- the footer iframe: one per board, only on the Gemini route;
- no new images or requests.

## 7. Builder check

Same concept, same builder (`docs/ui_design_guide.md`):
- **Item, fact, price and placeholder** are all drawn by the existing board sheet item builder (`templates/components/board_sheet.html`, `.chf-board-fact`). The source tag is a modifier class on the existing fact chip (`.chf-board-fact.is-search`), not a new chip. The missing line and the open-page note reuse the sheet's existing muted note row.
- **The photo placeholder** is slice 1's 404 placeholder. The store initial goes into it; no new component.
- **The card** keeps its builder (`renderBoardCard`). Only `summary_line` text changes ("from about"), and the server computes that text.
- **The compare table** keeps its builder. A missing cell is a text value, and the source tag is the same modifier.
- **The search footer** is new markup, used in one place, in the sheet component, shared by phone and admin through that component.
- **No new surface.** The `board` demo shot is updated, not added: its seed gains one search-only item (invented store, "Couldn't open the page") and one missing line, so the hub can picture both.
- **Hand path.** `find_options` is an agent capability with a hand path. A person starts it by asking in chat or through Find more (slice 2). A person can open every link on the board. No agent-only control is added.

## 8. Tests that must exist (beyond unit tests)

- **Search adapters on recorded responses.** Each of the three providers, from fixtures captured during the spike (Gemini) or built from documented shapes (Claude, OpenAI); a non-`model` research route refuses `find_options`:
  - a supported line attaches to its cited URL;
  - an unsupported line is dropped and counted;
  - a URL the model typed with no citation is ignored;
  - a line supported by pages of one site attaches to the page that best matches its title; a store-named host beats a directory; a tie between hosts drops the line;
  - one page listing several sessions yields one candidate per session.
- **Page readers on saved pages.** `Product` with variants and `shippingDetails`; `Event` and `Course`; `Plumber`; `Hotel`; `Recipe`; a page with no schema.
- **Generic reader honesty.**
  - A fact whose quote is not in the page text is dropped.
  - A value whose number is not in its quote is dropped.
  - A page with walls is never read.
- **A mission run on the real registry with a faked web layer.** `find_options` (one candidate page readable, one walled, one slow past the limit), then `present`, then a board where:
  - all three items show;
  - the walled one is `checked: search` with its note;
  - the slow one says "Not checked in time";
  - the missing lines are right;
  - one pro-model step did what took three before.
- **Present rules.**
  - A `facts` list of label/value pairs is refused.
  - An option note with "$49" or a URL is refused.
  - An invented record id loses its item.
  - A search-only item is kept.
- **Totals.** A total with one search price reads "about"; one missing price gives `null`.
- **Node run of the sheet and card** on the v2 fixture:
  - the search tag, missing line and open-page note draw;
  - hostile strings in fact values and `check_note` render as text;
  - the footer frame has `sandbox` without `allow-scripts`.
- **Slice-1 boards.** A stored v1 board renders unchanged on the new code.
- **Audience.** Unchanged from the boards spec; the new footer and fields ride the same view.

## 9. Calls made by Claude (owner did not decide these; check them)

1. Page checks run inside `find_options` on the server, not as planner steps. This saves pro calls and keeps each check deterministic.
2. A candidate's link must be a URL the search cited. A typed URL that matches no citation is ignored, and a line with no citation is dropped (and counted), not shown.
3. Search facts show with a visible "from search" tag. Page facts show plain.
4. (Decided by the owner 2026-11-28.) Photos come only from pages we opened. A search-only item shows the store's initial. Grounded search returns no images, and Brave and SerpApi are not used in v1.
5. The planner picks which facts to show by key. It can no longer type fact values (this closes a slice-1 gap: facts were model-typed and unchecked).
6. Option notes may not hold prices or URLs.
7. A total with any search price reads "about".
8. A search-sourced phone is not tap-to-call. A page-sourced phone is.
9. Google Search Suggestions are drawn in a sandboxed frame in the sheet footer, as Google's grounding terms require.
10. This lands before slice 2 (Keep, Find more), because Find more rounds call `find_options` for the open slots.
11. (From the spike.) The link rule groups a line's citations by site instead of requiring exactly one URL, and resolves Google's redirect by its first hop only.
12. (From the spike.) A page that does not name the item counts as not read ("The page did not show this item.").
13. (From the spike.) The find search keeps the model's default thinking level: slower (up to about 95 s) but fewer category pages. Missions run in the background.

## 10. Risks and the spike that settles them

The design rests on one thing not yet measured on real queries: **how often a grounded answer's candidate lines carry a citation to a usable page.**

- Gemini's chunks are sometimes a store's category or listing page, not the product page.
- Support spans sometimes cover only part of a line.

Task 0 of the plan is a spike. Claude runs the three goals in section 5 against the paid key and saves the raw responses as test fixtures. It measures:
- lines per answer;
- lines attached to one citation;
- attached URLs that are a single product or listing page versus a category page;
- facts per attached line;
- the page-check read rate on the attached URLs.

Decision rule:
- **Proceed as designed** when at least 70 percent of lines attach and each goal yields at least 4 usable candidates.
- **Otherwise, switch to two passes inside `find_options`:**
  - a grounded prose pass;
  - a cheap structuring pass that may only use the cited URLs and the supported spans.

  This is the same link rule with a different extraction, and the plan's interfaces do not change.
- **If even that leaves category pages as most links,** Claude brings the numbers to the owner before building. Brave and SerpApi are not options for v1 (owner ruling); a category link still shows honestly, with its search facts.

Smaller risks, accepted for v1:
- A search fact can be right about a different store or an old price. The tag says "from search" for exactly this reason.
- The generic reader can quote the wrong sentence (a sale price for a different item on the same page). The quote check proves the words are on the page, not that they are about this item.

**Spike result (2026-11-28).** Verdict: proceed single-pass with the revised link rule in 4.2. Under the original rule, 10 of 24 lines attached (42 percent). The cause was the link rule, not extraction, so two passes would not have helped. The revised rule attached 23 of 24 lines (96 percent), and every goal yielded at least 5 candidates. Category pages: 0 of 19 at the default thinking level. Page reads: most large-store pages stay search-only (Walmart wall, DSW shell, Avenue 433). Target reads through Chromium with no JSON-LD; plumber and camp sites read in plain fetches and need the generic reader. Numbers and fixtures are in `docs/superpowers/reports/search-first-spike.md`.

## 11. Later

- **Brave and SerpApi adapters** for households whose research route is set to them (owner 2026-11-28: not opposed, not now). Each result is a candidate, and a cheap-model pass may only pick among results; facts come from the snippet. Tested on recorded responses only, so no quota is spent. Until then such a household gets the refusal note and the research plus look_up fallback.
- **Computed facts** (distance and drive time from home, from the item's address through the existing geocoding), tagged "Chauffeur" as a third source.
- **"Check again"** on an unread item, once some retry path has a real chance (for example the remote hand).
- **Price watching** re-checks records (boards spec section 10). Search-only records re-run their find.
