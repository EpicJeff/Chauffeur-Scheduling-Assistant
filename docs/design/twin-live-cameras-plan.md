# Live camera video in the twin: plan

Design: `docs/design/twin-live-cameras.md`. Paths below are under `chauffeur/`.

## Piece 1: live video in the camera card

### Task 1: WebRTC relay on the server (Codex)
- New `services/camera_webrtc.py`: session registry (`open_session(entity_id, offer) -> {session, answer}`, `keep(session)`, `close(session)`, `client_config(entity_id)`), one daemon thread per session holding a sync `websockets` connection to HA (reuse `ha_api._ws_url_and_token`, the auth handshake as `ha_api.ws_command` does). Constants `MAX_SESSIONS = 8`, `ANSWER_SECONDS = 8`, `CANDIDATE_FOLD_SECONDS = 1.5`, `KEEP_SECONDS = 30`. Candidates folded into the answer SDP as `a=candidate:` lines in the matching m-section (by `sdpMLineIndex`, else the first), plus `a=end-of-candidates`. HA `error` event or timeout: close the socket, raise.
- Routes in `main.py` next to `house_camera`: `GET /api/house/camera/{entity_id}/webrtc/config`, `POST /api/house/camera/{entity_id}/webrtc` (body `{offer}`), `POST .../webrtc/{session}/keep`, `DELETE .../webrtc/{session}`. Each validates `camera\.[a-z0-9_]+`, 404 when HA is unconfigured, `_camera_gate` first, then work. Errors: 429 (cap, detail copy "Too many live cameras open"), 504 (no answer), 502 (HA error), 404 (unknown session; a session is bound to its entity id).
- `services/auth.py`: four `WALL_OR_SERVICE` rules.
- Tests first: `tests/test_camera_webrtc.py`.

### Task 2: the feed in the camera card, plus Expand (Codex)
- New `static/twin/live/camera_feed.js`: `openFeed({entityId, host, still, onState}) -> {state, element, moveTo(host), stop()}`. Ladder: config → WebRTC (recvonly, muted, gathering cap 2 s, connect cap 6 s, keep every 10 s, DELETE on stop) → MJPEG `img` on `api/camera_proxy_stream/<id>` → the 2 s still loop (moved out of `controls/camera.js` into this module). `document` hidden stops the feed; visible reopens it. Identity headers as `controls/camera.js` `identity()` does today; the MJPEG img uses `window.chfAuthUrl` as other twin imgs do.
- `static/twin/live/controls/camera.js`: uses `openFeed`; badge `LIVE`/`STILL`; **Expand** button opens a full-viewport dialog (`.twin-camera-full`, Esc, close button, backdrop) and `moveTo`s the same feed. `stop()` closes all of it.
- CSS in `templates/house_twin.html`; run `python tools/build_tailwind.py` if any Tailwind class is used.
- Tests first: `tests/test_twin_camera_feed_js.py` (node); keep `tests/test_twin_controls_js.py` and `tests/test_twin_camera_route.py` green.

### Task 3: demo and look check (Claude, EM)
- Demo shot `twin-camera-live` (opt-in) with a fake camera in `tools/demo_seed.py`; screenshots of the ring card and the expanded view; version bump and capabilities entry; land piece 1.

## Piece 2: live cards pinned in security mode

### Task 4: pinned cards (Gemini)
- `static/twin/live/security.js` mounts `security_cards.js` (new): anchor 40% along the cone axis from `resolveConeSpec`, leader line, width 160-280 px by distance, screen-space relaxation (max 6 iterations), safe area as `ring.js`, off-screen fade + feed pause after 5 s, tap opens the ring with feed handover, mode leave stops all, Low tier stills with `STILL · tap for live`.
- Tests first: `tests/test_twin_security_cards_js.py` (node).

### Task 5: look check and land (Claude, EM)
- Default overview, building focus, close-up screenshots on High and Low; demo shot `twin-security-cameras`; bump, capabilities, land.
