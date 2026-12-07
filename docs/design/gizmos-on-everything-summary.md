# Gizmos on everything: summary

Full design: [gizmos-on-everything.md](gizmos-on-everything.md)

**The gizmo.** A real 3D gizmo drawn on top of the scene at a constant screen size, styled like Unreal or Maya:
X red, Y green, Z (up) blue. Move has arrows, plane squares and a centre ball for free ground moves. Rotate has rings:
yaw always, tilt rings only where the piece can tilt. Scale has cube-tipped axes plus a centre cube for uniform scale. Hover turns a handle yellow.
World/Local toggle. Axes a piece can't take are hidden. Snapping, Shift, typed values, Escape and undo work as today.
Ortho views show the two in-plane axes; Game view hides it.

**Cost.** Nothing while nothing is selected. With a selection: at most 16 draws, 0 texture units, no new shader programs.

**Coverage.** Placed things and structure (your call). Corner and edge handles stay for reshaping.
Lights, model lamps, line/area lights, effects, devices, items, yard pieces, buildings, rooms, porches, walls, openings, every roof, posts and stairs.
Each gets the axes its data holds, for example height for fixtures, base for buildings, sill for openings and plate for roofs.

**Pieces, in order**
1. **Placed things.** Any fixture, effect, device, item or yard piece can be moved, lifted, turned or scaled in the viewport.
   Model lamps also tilt and scale.
2. **Structure.** Move, lift and turn buildings, rooms, porches, walls, openings, roofs, posts and stairs with the same gizmo.
3. **Full tilt for models.** Items and yard models gain pitch and roll, so you can lay one on its side or lean it.
