# Robot mower in the twin: summary for approval

Full design: [robot-mower-twin.md](robot-mower-twin.md)

Generic robot mower support on HA's `lawn_mower` domain, with a small per-integration
adapter (Mammotion first). Dock, position, zone and coverage parts are reusable by robot
vacuums and mops later (not in this build).

**Pieces, landed one at a time:**

1. **Live mower.** The mower and its dock are new twin objects, each with a Model slot
   from the model library (built-in low-poly defaults until you pick one). Link the mower
   to its HA device and its dock. The model
   moves while it mows, facing its direction of travel (derived from movement, held when
   stopped), and glides between GPS fixes. GPS is anchored on the dock (the docked reading
   pins it), with an optional second point to fix rotation. Tap for status, battery,
   progress, Start / Pause / Dock. *You can watch the Luba mow and send it out or home.*
2. **Mowing zones.** A new Mowing zone object drawn like a pad, linked to one of the
   mower's own areas. Zones show in a Mowing twin mode; select zones and tap Mow. If an
   integration can't start by area, Mow shows disabled with the reason. If an integration
   exposes area shapes, "Create zones from mower map" builds them. *You can start the Luba
   on chosen zones from the twin.*
3. **Mowed vs left.** The current job's path (from HA history, so mid-job opens are
   complete) painted at deck width (Luba about 0.40 m) as cut vs uncut on the chosen
   zones, with progress. *You can see what's cut and what's left.*

**Cost:** built-in mower and dock 1 draw each (picked models cost what they cost); zones 2 draws total (only in the Mowing mode); coverage 1 draw
per mower with its own 1-sampler program. Lawn and ground programs untouched.

**Later:** fade-over-days stripes on the lawn itself; vacuums/mops; an Argyle tool.
