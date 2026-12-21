# Appliance openings fit the model

## Problem

A Library appliance model only looks right when its proportions match the built-in appliance. The cabinet cuts a fixed opening (oven tower: 24 in to 72 in, or 84 in for a double oven) and then drops the model in at real size. A model shorter or narrower than that opening leaves a hole: the tower has no sides or back in the oven band, so you see the wall above and beside the model. A taller model is shrunk to the fixed opening. Real kitchens work the other way round: the cabinetmaker builds the opening to the appliance's cut-out size.

## Rule

The appliance sets the opening; the cabinet closes everything around it.

- The model is drawn at real size. It shrinks only when it cannot fit the element at all (width, or the tallest opening the element can give), with a fit note. Never scaled up, never stretched.
- The opening is the model's front outline. Width left over becomes face-frame stiles either side, flush with the cabinet front, in the door finish. Height left over becomes a trim rail (under 4 in) or a door (4 in or more).
- The carcass sides and back run through the appliance band, so nothing behind the model shows.
- Depth is unchanged: a deeper model stands proud, as now.
- Sizes come from the Library record, so the cabinet is right before the mesh loads. A model with no recorded size keeps today's fixed opening.

## Per slot

- **Oven tower.** The model sits on the lower cabinet (24 in top, as now). Above it: rail or doors up to the tower top or stacked split. A model too tall for that lowers the lower cabinet first, down to 12 in of drawer over the toe kick, and only then shrinks, with "Oven tower model is N in tall; shrunk to the M in opening." Both variants follow the model; the variant only matters without a model.
- **Wine column.** Same as the tower, model on the toe kick.
- **Microwave upper.** The opening is the model's height from the upper bottom; the cabinet above starts at the model top.
- **Panelled fridge.** The panels and the bridge door above follow the model top; narrower models get stiles inside the panels.
- **Bare fridge.** The bridge cabinet over it drops to the model top (rail or door).
- **Dishwasher, beverage fridge.** The model top sits under the counter (like levelling legs); the gap at the bottom is closed by the toe kick panel; narrower models get stiles.
- Range, cooktop, rangetop and sink keep their current fits.

## Fit notes

Card notes say what the cabinet did when it is not obvious: "Oven tower lower cabinet drops to 18 in for the oven model." and the existing "shrunk to" note when the model had to shrink. No note when the model simply fits.

## Cost

Stiles, rails and the extra carcass faces join the existing door and box batches. Measured on the invented appliance demo, the added closure costs 132 triangles Low / 252 High for the panelled fridge (including its two bridge doors), and 60 Low / 60 High each for the dishwasher and beverage fridge. These increments exclude the pre-existing side panels and counter. The complete demo is 1,472 triangles / 12 draws Low and 1,952 triangles / 13 draws High, with no draw increase. No new shaders or texture units. Houses with Library appliance models in runs rebake once (`+opening-fit-1` for the first piece, `+opening-fit-2` for the second); others keep their key.

## Pieces

1. **Oven tower, wine column and microwave.** Your oven/microwave combo model fits its tower with no gaps, whatever its proportions.
2. **Fridges, dishwasher and beverage fridge.** The same rule for the remaining appliance slots.

Demo: invented oven combo models, short and tall, in a tower (before/after), plus a narrow dishwasher for piece 2.
