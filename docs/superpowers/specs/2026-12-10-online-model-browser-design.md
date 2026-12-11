# Browse models online: design

Date: 2026-12-10. Build 4aea7d. Owner chose Sketchfab plus Poly Haven models.

## Goal

Search an online catalogue from the house editor (and the Library page), and bring a model in as the right kind. A door becomes a Door, a window becomes a Window and a chair becomes Furniture. A door or window dropped on a wall becomes an opening, the same as a hand import today.

## What already exists (reused, not rebuilt)

- Import of glTF/GLB, Collada and KMZ. Edge lines are dropped, multi-piece files can be split, and LODs are built in the browser (`model_levels.js`). Upload is chunked (`services/twin_imports.py`).
- The kinds are furniture, decor, plant, door, window, car, lamp, mower, mower_dock and other. `suggestKind(size)` guesses door or window from size only.
- A door or window model dropped on a wall makes an opening with `model`, fitted to the opening.
- Online material sources (`services/twin_material_sources.py`): the server proxies search and thumbnails, downloads run as capped jobs on one worker with a host allowlist and a public-IP redirect guard, and `_urlopen` is faked in tests. The model sources follow the same pattern.

## Sources

| Source | Search | Download | Licence |
|---|---|---|---|
| Sketchfab (Data API v3) | `GET /v3/search?type=models&downloadable=true&q=&cursor=`, open | `GET /v3/models/{uid}/download` with `Authorization: Token <owner token>`. Returns a short-lived glb or glTF-zip URL. | CC licences, shown per model |
| Poly Haven models | `GET api.polyhaven.com/assets?t=models`, filtered locally | `files/{id}` glTF at 1k/2k | CC0 |

- **Sketchfab token:** a new setting `sketchfab_api_token` in `settings_registry.py`, treated as a secret. It is set inline in the browser panel ("Paste your Sketchfab API token", with a link to the token page). Without it, Sketchfab search still works, Add says a token is needed, and Poly Haven works fully.
- **Hosts:** search and download go through the server only. Requests and redirects are allowed only to the source's own API hosts and the media host its download answer names. The exact Sketchfab media host is confirmed with a live probe before the server task is briefed.
- **Paid and private models are never shown:** Sketchfab is queried with `downloadable=true`.

## Flow

1. **Search panel.** In the editor this is a new **Online** tab beside Materials and Items in the Library dock. The same component runs in the Library page Models tab. It has a query field, a source toggle (Sketchfab / Poly Haven / both) and quick chips (Doors, Windows, Furniture, Lamps, Plants). Result cards show the thumbnail, name, author, licence and triangle count, with a "Heavy" badge over 300k triangles. Results page in with "More" (a cursor for Sketchfab).
2. **Add.** The server starts a download job into staging (caps: the import size limit, 180 s deadline, zip entry and expanded-size checks, as for materials). The import card opens at once, with the name prefilled from the catalogue and the kind preselected (below), so you confirm while it downloads.
3. **Import.** The page fetches the staged files from the server and runs the **existing** import path (`File` objects into the same code a dropped file uses). Piece split, LODs, thumbnail and triangle budget behave exactly as for a hand import. An online model is imported whole by default. "Split into pieces" stays available in the Library afterwards.
4. **Record.** The confirming `PATCH /api/house/editor/imports/{id}` (`rename()`) takes an optional `online_job` id. The server copies `source` (site, id, page URL, author, licence) from its own finished job, never from the client, onto the model record. The Library model card shows "From Sketchfab, by X, CC BY 4.0" with a link.
5. **Drop straight in (piece 2).** Result cards drag into the 3D view like Items. The drop point is remembered. Download and import run with the card. When the model is added, the existing item or opening drop runs at that point: a door or window on a wall makes an opening there, and anything else is placed on the floor or ground under the cursor. A ghost box marks the spot while it works. Cancelling the card cancels the drop.

## Kind from the catalogue

The rules live in one shared function, `onlineKind({query, name, tags, categories, size})`, which is node-tested:

1. Name and tag words, first match wins: door/doorway/french door/barn door → door; window/casement/skylight → window; lamp/light/sconce/chandelier/pendant → lamp; plant/tree/shrub/flower/pot plant → plant; car/vehicle/truck/suv → car; lawn mower → mower.
2. Otherwise the category: Sketchfab `furniture-home` → furniture, `architecture` → by size. Poly Haven categories: furniture → furniture, plants → plant, decorative → decor.
3. Otherwise the search chip or query word.
4. Otherwise `suggestKind(size)` as today.

The card shows "Kind: Door (from tags)". You can still change it before adding.

## Size sanity

glTF is metres by spec, but catalogue models are often in centimetres or inches. After load, if the height is implausible for the kind (a door outside 5-9 ft, furniture over 15 ft or under 1 in), the card shows the size in feet and inches with one button: "Scale to 6 ft 8 in" (door), or ×0.01 or ×0.0254 for unit mistakes. Doors and windows are fitted to their opening anyway, so this matters most for furniture.

## Cost (design for performance)

No new render path. An online model is an ordinary import with the same LODs, budget, batching and texture handling. There are no new programs or texture units. Downloads run on the server worker one at a time. Search and thumbnails are cached for 10 minutes and thumbnails are resized to 256 px.

## Pieces

1. **Search and add.** The Online tab in the editor and the Library Models tab, Sketchfab plus Poly Haven, the token field, kind from the catalogue, size sanity and the source shown on the model. *Once it lands, you can find a door on Sketchfab, add it as a Door in two taps, and drag it from Items onto a wall.*
2. **Drop straight in.** Drag a search result onto a wall or floor, and it downloads, imports and places in one gesture. *Once it lands, you can furnish a room straight from search results.*

## Tests

- Server (plain script, `_urlopen` faked): search mapping for both sources, cursor paging, the missing-token refusal, the host allowlist and redirect guard, size caps, zip checks, staged file serving, `online_job` provenance copied server-side and refused for unknown or unfinished jobs, and route tiers in `auth.py`.
- Node: `onlineKind` table and size sanity rules.
- Browser proof (me): search with recorded upstream answers, add a door, check it lands as a Door, drop it on a wall, and check the opening. Pictures use demo data only.
- Demo shot `library-models-online` with fake results in `demo_seed.py`.

## Out of scope

3D Warehouse (no public API, mostly .skp). Paid Sketchfab Store models. Argyle searching models: there is a hand path now, and an agent tool can come later. Door leaf pivots and animation (existing backlog).
