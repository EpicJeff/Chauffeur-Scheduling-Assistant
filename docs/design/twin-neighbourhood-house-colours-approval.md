# The colours of each house on the street

Full design: `twin-neighbourhood.md`, revision 10.

**What you get.** Tap any house on the street and give it the colours of the real one. It stays that way on every screen in the house.

## The card
- **Tap a house** in the 3D view. It gets an outline and a small card opens. Dragging to look around never opens it, and your own house, yard and devices always win the tap.
- **Parts:** Walls, Second wall colour, Trim, Shutters and details, Front door, Garage door, Roof. You only see the parts that house has.
- **Colour:** a row of common house colours for that part, and a full colour picker. The house changes as you pick.
- **Material** for walls and roof: siding, board and batten, shingles, brick, stone, stucco; and the roof types the street already uses. Red, brown and buff brick keep their own colour. Painted brick takes any colour.
- **Undo**, and **Back to automatic** for the whole house.
- It saves by itself. Only parents can change it; everyone sees it.

## How it behaves
- **The colour you pick is the colour used**, without the small random variation automatic houses get. Sun and shade still change how it looks, as on your own house.
- Anything you leave alone stays automatic.
- Your picks survive a map refresh, a shifted map and a changed style mix. If the map gives a house a new ID, it is matched by position. Houses the map only knows as an address are always matched by position, so those are less certain.
- If the style mix changes, a house can still get a different plan. Its colours stay.

## Cost
- A colour change needs no rebuild and adds no draw calls, on any quality level.
- A material change rebuilds only that house, and can add a draw call if no other house uses that material. That may pass the limit of 30 until the next load.
- Low and Baked show materials as flat colours, as they do now.
- No lighting changes.

## Pieces
One piece, **"House colours"**: tap, pick, saved, on every quality level.

## Not in this piece
- **Try another plan**, to swap one house for a closer match. It would go on the same card, and I suggest it next.
- **Edit in the editor.** The server part being built now is set aside until you want it.

## Checks
Chrome on demo data, on High, Low and Baked: pick, reload, and a second open screen updating. Tests that every visible part of all 42 plans is either on the card or listed as not offered, such as concrete, steps and glass.
