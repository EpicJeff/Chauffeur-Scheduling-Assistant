# Robot vacuums and mops in the twin: approval summary

Full design: docs/design/robot-cleaners-twin.md

**What you get.** A Cleaning mode that tints each room *cleaned today*, *cleaning now* or
*not yet*. Tap rooms and **Clean next**, plus Pause and Dock. A card per robot with its
status, rooms done today, battery, bin and pad. The robots move across the floor along
today's path. Works for the s9 and the m6 on Roomba+ first.

**Generic by design.** Each need has a source that works for any brand, and a small
optional adapter only where that source is missing:
- **Clean a room.** HA's own `vacuum.clean_area`, aimed at the HA area each twin room
  already links to. Most brands need no code for this.
- **Rooms done today.** Chauffeur's own record of finished runs works for every brand.
  Where a brand reports per-room "last cleaned" times (Roomba+ does), those win.
- **Live position.** Any device entity with map coordinates in its attributes, found by
  a small lookup. The Roomba+ adapter names its `device_tracker` x/y pose.

A robot with no room or position support still shows parked on its dock with its controls.
A Clean button that can't work is greyed out with the reason, never hidden.

**Placing.** Robot vacuum, Robot mop and Cleaner dock objects, with the usual model slot
and a built-in default model. Mower and cleaners share one code path.

**Position.** The dock is the anchor. One **Fix position** tap (with the robot stopped
anywhere) sets the rotation; you can redo it.

**Cost.** 1 draw per robot and dock, 1 merged tint draw per level (only in Cleaning
mode), 1 path line per robot. No new shader programs or samplers.

**Pieces**
1. **Rooms and clean a room.** You can see what the s9 and m6 did today and send either
   one to chosen rooms from the twin.
2. **Live on the floor.** You can watch both robots move through the house as they clean.
