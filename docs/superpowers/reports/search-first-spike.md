# Search-first spike (Task 0) — report

Date: 2026-11-28. Run by Claude against the paid Gemini key, model `gemini-3.8-flash` (first model of the default `heavy` pool), `google_search` tool, temperature 0.1. Local goals use Springfield, IL as a stand-in town, so the fixtures hold no household address.

## Verdict

**Proceed, with a revised link rule. Not two-pass.**

The spec's link rule as written attached 7 of 18 lines (39 percent) on the first three goals, which would have triggered the two-pass fallback. The failures were not extraction failures: every line was well formed and carried facts. They came from two link problems, and a second extraction pass would not fix either:

1. **Same-site multi-support.** Gemini supports a line with several pages of the *same* site (a Walmart product page plus a Walmart category page plus a reviews page; a plumber's water-heater page plus their contact page). The "exactly one distinct URL" rule dropped all of these.
2. **Redirect resolution followed the store's own redirects.** `web._resolve_url` uses `HEAD` with `allow_redirects=True`. Google's redirect points at the real product page, but Walmart then redirected our `HEAD` to its bot wall (`walmart.com/blocked?url=<base64 path>`), and that wall URL became the candidate's link.

With the revised rule (below), the same saved responses attach 23 of 24 lines (96 percent) at the default thinking level, and every goal yields at least 5 candidates. Category pages do not dominate (0 of 19 distinct pages at the default thinking level).

## Revised link rule (goes into spec 4.2 and plan Task 3)

- Resolve a grounding redirect by its **first hop only**: read the `Location` header with redirects off. Never follow the destination site's own redirects. In the spike, every chunk redirect in all six runs (93 chunks) resolved on the first `HEAD`.
- Group a line's supporting URLs by host (lowercase, no `www.`):
  - one host: use it;
  - several hosts: use the host whose name matches the line's store or title (alphanumerics only, the host's second-level label of 4 or more characters found in the store or title);
  - otherwise the host with strictly the most supporting chunks (a business's own pages beat one directory page);
  - otherwise (a tie) drop the line and count it.
- Within the chosen host, take the URL whose path shares the most words with the line's title; ties go to the earliest chunk.
- A named URL in the line still wins when it matches a cited URL.
- **Dedupe by (normalised URL, title), not by URL alone.** One camp page listed three separate sessions; deduping by URL would have collapsed 6 candidates to 2.
- Gemini's `groundingSupports[].segment.startIndex/endIndex` are **UTF-8 byte offsets** (verified: 36 of 36 segments matched byte slicing). The answer text contains non-ASCII characters (`–`, `’`), so character offsets would misalign.

## Measures

Six grounded calls. "Default" is the model's default thinking; "low" sets `thinkingConfig.thinkingLevel: low`.

| Run | Thinking | Lines | Attached (spec rule) | Attached (revised) | Candidates | Distinct pages | Search facts per line | Search time | Page checks | Tokens in / out / thought / total | Search queries |
|---|---|---|---|---|---|---|---|---|---|---|---|
| heels (prompt v1) | default | 6 | 1 | 6 | 6 | 6 | 3.0 | 56.6 s | 27.9 s | 2,224 / 471 / 3,591 / 6,286 | 14 |
| heels2 (prompt v2) | default | 6 | 3 | 5 | 5 | 5 | 2.5 | 93.5 s | 36.3 s | 4,707 / 474 / 5,204 / 10,385 | 14 |
| camp | default | 6 | 6 | 6 | 6 | 2 | 4.0 | 59.0 s | 8.2 s | 3,985 / 459 / 5,723 / 10,167 | 3 |
| plumber | default | 6 | 0 | 6 | 6 | 6 | 2.8 | 23.0 s | 23.7 s | 514 / 425 / 1,533 / 2,472 | 7 |
| heels3 | low | 6 | 2 | 6 | 6 | 6 | 2.3 | 18.9 s | 38.6 s | 184 / 483 / 0 / 667 | 9 |
| plumber3 | low | 6 | 0 | 4 | 4 | 4 | 3.5 | 9.6 s | 17.1 s | 179 / 430 / 0 / 609 | 7 |

Totals at the default thinking level: 24 lines, 10 attached under the spec rule (42 percent), 23 under the revised rule (96 percent). At low thinking: 12 lines, 10 attached (83 percent).

Prompt v2 added one sentence, "Spread the options across different stores or providers where the web allows." Prompt v1 returned 5 Walmart items out of 6; v2 returned six different stores (Walmart, SHEIN, Target, DSW, Avenue, J.Adams).

### Page types (judged by hand)

- heels (default): 11 distinct pages, all single product pages (Walmart `/ip/`, DSW `/product/`, Target `/p/`, Avenue, J.Adams).
- camp: 2 pages, each a provider's own list of sessions (Dayna's Dance Revolution full-day camps, Springfield Art Association grades 3 to 5). These are listing pages, which is right for camps: one page, several sessions.
- plumber: 6 business sites (service page or home page). No directories were chosen; Thumbtack and two directory pages appeared only as minority support.
- heels3 (low thinking): 2 of 6 links were category pages (Zappos "2 inch heels dress shoes", Famous Footwear "block heels").

### Page checks (existing `look_up_page`, Chromium one at a time)

29 checks across the six runs:

| Outcome | Count | Notes |
|---|---|---|
| Walmart bot wall **accepted as a page** | 8 | Title "Robot or human?", path `/blocked`. `_is_wall` misses both. **Live bug in v2.499.1016.** A look-up today stores "Robot or human?" as the product title. |
| DSW app shell accepted as a page | 2 | Plain and Chromium both return the site-wide title "Shoes: Women's, Men's & Kids Shoes from Top Brands", 56 characters of text and no product data. Today it is stored as if it were the product. |
| Refused (403, 429, 433, timeout) | 5 | Mike Williams (403, twice), Avenue (433), ASOS (read timeout); J.Adams 429 recovered through Chromium. |
| Read, page shows the item | 14 | Target (title only, no JSON-LD, around 1,300 to 1,600 characters of text), J.Adams (`Product` JSON-LD, price $57), Zappos category page (`Product` JSON-LD), both camp pages, every plumber site except Mike Williams. |

Chromium ran on 27 of 29 checks, because today's trigger is "no *product* data". Camp and plumber pages never have product data, so every one went through Chromium. With the spec's 3-renders-per-find bound, the trigger has to change (below).

Structured data actually present on the readable pages: `Product` (2 shopping pages), `OpeningHoursSpecification` / `GeoCircle` / `ContactPoint` / `Offer` (one plumber), `Organization` / `WebPage` / `Article` only (three plumbers), none (Target, camps, two plumbers). **Most facts will come from the generic reader or from search.** For large shopping sites (Walmart, DSW, Amazon, Target), expect most items to show "from search", with no photo.

### Calibration for the new page rules (plain fetch of every attached URL)

- **"Page shows this item" check.** Share of the candidate title's words of 4 or more letters (minus a short stop list: with, women, womens, black, shoes, shoe, that, this, from, your) found in the page title plus the whole page text: real item pages 1.0; Famous Footwear category 0.5; DSW shell 0.0 (both); Walmart wall 0.0. Over only the first 3,000 characters, the Springfield Art Association sessions scored 0.25 (the sessions sit deep in a long page), so the check reads the whole text. Threshold: at least 0.5.
- **Chromium trigger.** Plain text length: Walmart wall 227, DSW shell 56, Target 1,212 to 1,579, camps 1,745 and 19,495, plumbers 2,946 to 7,859. Pages with JSON-LD of a known type had at least 2,946 characters.

## Design changes this spike drives

These are written into the spec and plan in the same commit:

1. **Link rule:** as above (spec 4.2, plan Task 3).
2. **Walls:** add the title "robot or human" to `CHALLENGE_TITLES` and the path segment `blocked` to the wall path list (plan Task 2). It also fixes the live look-up bug.
3. **The page must show the item** (new, spec 4.3): after reading, if fewer than half of the candidate title's words appear in the page title or text, the page counts as not read. The item becomes `checked: 'search'` with `check_note` "The page did not show this item." That catches app shells (DSW) and most category pages. `page_facts.shows_item` (plan Task 2), used in Task 4.
4. **Chromium trigger** for `read_page`: a refusal status, a wall, or plain text under 1,000 characters with no JSON-LD of a type in the spec 4.3 table. "No product data" alone no longer triggers it.
5. **Search prompt:** adds the "spread across stores" sentence and keeps "one specific thing with its own page, never a category page, a search results page, or a list article". The exact text is in plan Task 3.
6. **Thinking level:** keep the model's default for the find search. Low thinking is 3 to 5 times faster and around 10 times cheaper in tokens, but it chose category pages for 2 of 6 heels and dropped 2 of 6 plumbers. Missions run in the background, so quality wins over latency.
7. **Time bounds:** the default-thinking search took 23 to 94 s. `find_check_seconds` (90) now bounds the page checks only, counted from the end of the search. The search call has its own 120-second timeout. The longest find measured would be 94 + 36 = 130 s.

## Cost notes

- Gemini 3 grounding is billed per search query executed, and one call ran 3 to 14 queries (median 8). Check this against Google's current price list before setting `mission_cap_finds` higher than 6.
- Tokens per call at the default thinking level: 2.5k to 10.4k total, most of it thought tokens.
- A page check is a plain fetch, plus at most one Chromium render (5 to 35 s each, serialised), plus at most one flash call when facts are missing.

## Fixtures committed

Under `chauffeur/tests/fixtures/find/`. These are the raw `generateContent` responses with the spike metadata removed (they never contained the key):

- `gemini_heels.json` (prompt v2, six stores; one line supported by three hosts with no plurality, so it drops; an en dash in a price tests byte offsets).
- `gemini_heels_one_store.json` (prompt v1; Walmart same-site multi-support, one plurality case).
- `gemini_camp.json` (one page, three sessions; dedupe by URL and title).
- `gemini_plumber.json` (store-host match beats a directory, plus two plurality cases).
- `*.resolved.json` beside each one: grounding redirect URI to first-hop URL, so tests resolve offline.

Expected attach results under the revised rule: heels 5 of 6, heels_one_store 6 of 6, camp 6 of 6 (6 candidates, 2 pages), plumber 6 of 6.

## Scripts (scratchpad, not committed)

`spike_find.py` (the grounded calls and the first analysis), `spike_v2.py` (the revised rule and page checks), `calib.py` (plain-fetch calibration), `save_fixtures.py`.

## Hub updates

- `--kind decided --title "Search first: link rule revised after spike" --note "Spike attached 96% of lines with a same-site link rule (39% with the original); proceeding single-pass, not two-pass."`
- `--kind idea` is not needed. The live Walmart wall bug ("Robot or human?" stored as a product title) is fixed in search-first Task 2. If the owner wants it sooner, it is a two-line hotfix on main.
