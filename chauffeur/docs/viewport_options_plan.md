# Editor viewport plan

Design: `docs/viewport_options_design.md` (approved 2026-12-07).

| # | Task | Maker | Piece |
|---|---|---|---|
| 1 | Ortho views: camera API, framing, controls, numpad keys, View menu Camera row, side-view draw guard, tests | Codex | 1 |
| 2 | Piece 1: look check, review (Gemini), capabilities, version, land | EM | 1 |
| 3 | Contract: editor overlay layer + `view.setViewMode` / `setGameView` seams and their tests | EM | 2 |
| 4 | Game view: overlay objects on the editor layer, shell class for page overlays, G key, button, tests | Codex | 2 |
| 5 | View modes: Wireframe, Lit wireframe, Clay via override passes; Unlit moves to Mode; cost numbers and screenshots | Gemini | 2 |
| 6 | Piece 2: look check, review, demo shot, capabilities, version, land | EM | 2 |

## Task 1 interfaces (twin_view.js)
- `view.setOrtho(name)`: `name` is one of `top|front|back|left|right`. Switches to `orthographic`, sets `state.camera = 'ortho-' + name`, frames the selection bounds, else the focused floor or building, else the lot. Keeps the target and the world-units-per-pixel scale when already in an ortho view. It remembers the last perspective pose the first time it leaves perspective.
- `view.setPerspective()`: restores the remembered perspective pose (else `setCamera('front')`) and sets `state.camera` back to the remembered name.
- `view.orthoName()` returns the current ortho name or `null`. `cameraKind()` returns `'orthographic-<name>'`. The existing `'orthographic-top'` callers keep working (check `editor.js:1174` users).
- Axes: the street is three +z. Front looks along -z from +z; Back along +z; Right looks from +x; Left from -x; Top looks down -y with screen-up = three -z (street at the bottom, matching `setPlanCamera`). Set `camera.up` per view and restore `(0,1,0)` for perspective.
- Near/far planes: the camera sits outside the scene bounds' sphere along the view axis; near = 0.1, far = 2 × radius + margin.
- `setPlanCamera` and the 3D presets keep their behaviour.

## Task 1 controls (camera_controls.js / OrbitControls setup)
- In ortho: right-drag and middle-drag pan (screen-space). The wheel zooms toward the cursor (`controls.zoomToCursor = true` while ortho). Right-click without a 4 px drag still opens the context menu (existing pendingMenu path). The RMB+WASD fly keeps its existing ortho pan/zoom.
- Alt + left-drag in ortho: switch to perspective at the same target, at a distance that keeps the visible span, looking down the same axis (tilted 1° off-axis for top), then orbit as usual. `state.camera = 'orbit'`.
- Keys on window keydown, ignored when `blocked()`: Numpad7 top, Numpad1 front, Ctrl+Numpad1 back, Numpad3 right, Ctrl+Numpad3 left, Numpad5 toggles 3D and the last ortho view. Use `event.code`.
