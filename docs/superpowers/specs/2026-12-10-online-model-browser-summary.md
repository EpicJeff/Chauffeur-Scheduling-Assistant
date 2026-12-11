# Browse models online: approval summary

Full design: [2026-12-10-online-model-browser-design.md](2026-12-10-online-model-browser-design.md)

**Sources:** Sketchfab (search is open; downloads use your free API token, pasted once in the panel) plus Poly Haven models (CC0, no key). Everything goes through the server, which only talks to those sites, with the same download caps as the material browser.

**Where:** a new **Online** tab in the editor's Library dock, beside Materials and Items, and the same panel in the Library page Models tab. It has search, a source toggle, quick chips (Doors, Windows, Furniture, Lamps, Plants) and cards showing thumbnail, author, licence and triangles.

**Add:** the server downloads the model while the usual import card is open, with the name and kind prefilled. The model then goes through the existing import exactly as a dropped file does: LODs, budget, thumbnail. The author, licence and link are stored on the model and shown in the Library.

**Kind:** taken from the catalogue's tags and category plus your search word, with size as the fallback. "Door" results arrive as Door, "window" as Window, chairs as Furniture. You can change it on the card.

**Size check:** catalogue models are often in centimetres or inches. If the size is implausible for the kind, the card offers a one-tap fix (scale to 6 ft 8 in, or fix cm or inches).

**Cost:** no new render path, programs or texture units. An online model is an ordinary import.

**Pieces**
1. **Search and add.** Find a door on Sketchfab, add it as a Door in two taps, then drag it from Items onto a wall.
2. **Drop straight in.** Drag a search result onto a wall or floor, and it downloads, imports and places in one gesture.

**Out of scope:** 3D Warehouse (no API), paid Store models, Argyle model search, door leaf animation.
