# Editor viewport: orthographic views, view modes, Game view

Editor only. Every choice is a device preference (localStorage, like Lighting today); nothing touches the household's settings or the viewer.

## Piece 1: orthographic views
You can use it to: look straight on at Top, Front, Back, Left and Right, and select and edit there.

- View menu, Camera row: **3D · Top · Front · Back · Left · Right**. The current 3D presets (Top, Front, Back, Orbit angles) stay, listed under 3D as "3D angles". Nothing is removed.
- Front means the lot's street side (`site.front_bearing_deg`); Back, Left and Right follow from it. Top matches the plan view (street at the bottom).
- The views use the existing `orthographic` camera in twin_view.js. Entering one frames the selection, else the focused floor or building, else the lot. Moving between ortho views keeps the target and scale. **3D** restores the last perspective pose.
- Controls (owner choice A): right-drag or middle-drag pans; the wheel zooms toward the cursor; left click keeps select, move and edit; a right-click without a drag still opens the context menu; WASD while holding right pans and zooms (existing behaviour). Alt + left-drag orbits out of the ortho view into 3D from the same angle.
- Keys (numpad, Blender layout): 7 Top, 1 Front, Ctrl+1 Back, 3 Right, Ctrl+3 Left, 5 switches between 3D and the last ortho view. The keys are ignored while a field has focus.
- Editing: select, gizmo move/rotate/scale, handles, measure and delete work in every view. Tools that draw on the floor plane (wall, room, porch, path) work in Top and 3D. In a side view, the status line says "Draw from Top or 3D" with a one-tap Top button.
- Near and far planes fit the scene bounds so nothing clips. Rain, snow, clouds and planar reflections already branch on orthographic cameras: check each in side views and, where one misbehaves, skip it in ortho rather than patch it.
- Cost: zero extra draws. Switching views compiles no new shaders (checked after shaders settle).

## Piece 2: view modes and Game view
You can use it to: check wireframes, form and light the way you would in Unreal or Unity, and see the scene without editor clutter.

- View menu, Mode row: **Lit · Unlit · Wireframe · Lit wireframe · Clay**. Unlit moves here from Lighting (a saved "unlit" choice carries over). Lighting keeps Day, Night, Now and Live weather.
  - Wireframe: one unlit line material through `scene.overrideMaterial`, no post. Draws match Unlit.
  - Lit wireframe: the normal picture, then a depth-tested line overlay, hidden lines removed. Draws are about double, which is fine for an editor-only check.
  - Clay: one neutral grey standard material with the scene's real sun, sky and lights, plus AO. It shows no textures and no lightmap.
  - Particles, rain and snow are hidden in Wireframe and Clay. Water and glass take the mode's material.
- **Game view** (button and G): hides everything the editor draws: selection outlines and hover boxes, gizmo, handles, dimensions, flags, pins, ghosts, drag hints and editor-only markers. It shows the scene as the household sees it. Editor overlay objects move to one editor layer the camera turns off. The page overlays hide through one class on the shell. The panels and toolbar stay.
- Mode and Game view hold across views and reloads on this device.

## Checks
- Tests run the real code (node runs of the camera and mode modules, a TestClient render of the editor page), not source greps.
- Screenshots before and after for every view and every mode on the demo house: the default overview, a focused floor and a close-up. Draws, triangles and program counts are taken after shaders settle.
- A demo shot for the new View menu in `tools/demo_capture.py`.
- Out of scope: section cuts, split viewports (several panes at once), a lightmap density view (already a separate backlog item).
