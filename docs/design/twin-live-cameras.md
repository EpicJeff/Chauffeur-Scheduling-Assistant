# Live camera video in the twin

## Problem

A camera in the twin shows a still picture refreshed every 2 s (the device ring's camera card, `static/twin/live/controls/camera.js`). Security mode shows each camera as an occluded frustum cone and nothing else. Locks, doors and cameras are what security mode is for, and the picture from a camera is the part that matters.

## Decisions (settled with the owner, 2026-12-10)

- **Live video everywhere the twin shows a camera.** The still stays as the poster while the video connects and as the fallback.
- **Security mode pins a live video card at every camera** (owner chose option 1 of 3). The card sits at the camera's frustum, joined to the camera by a short leader line, and follows the view as you orbit. Tapping it opens the camera's ring card, which has an Expand button for a full-screen view.
- Projecting the video onto the twin's geometry is deferred. It needs a texture unit per camera on a 16-unit budget and shader work on every surface that receives it.

## Transport

**WebRTC through Home Assistant's built-in go2rtc first, with the existing MJPEG proxy as the fallback.**

- **Server relay.** A camera's WebRTC session lives only as long as the HA websocket subscription that opened it (HA closes the session on unsubscribe). Chauffeur therefore holds one HA websocket per viewer session, in a new `services/camera_webrtc.py`:
  - `POST /api/house/camera/{entity_id}/webrtc` takes `{offer}`. The browser gathers all its ICE candidates before sending (no trickle needed). The server opens the HA websocket, sends `camera/webrtc/offer` and waits up to 8 s for `answer`. It folds any `candidate` events that arrive in the first ~1.5 s into the answer SDP as `a=candidate` lines, then returns `{session, answer}`. The socket stays open.
  - `POST .../webrtc/{session}/keep` is a heartbeat the page sends every 10 s. A session with no heartbeat for 30 s is closed server-side.
  - `DELETE .../webrtc/{session}` closes the session at once (when the card or ring closes, the mode switches, or the tab hides).
  - `GET /api/house/camera/{entity_id}/webrtc/config` returns HA's `camera/webrtc/get_client_config` (ICE servers) together with the camera's `frontend_stream_types` from `camera/capabilities`.
  - Every route runs `_camera_gate` first (the household grid, C9) and is a `WALL_OR_SERVICE` rule in `services/auth.py`, the same as the existing still route.
  - Concurrent sessions are capped at 8 server-wide. A refused session gets a 429 with copy, and the page shows "Too many live cameras open · showing stills" on that card. No silent limit.
- **Browser** (`static/twin/live/camera_feed.js`, a new shared module used by the ring card and the pinned cards):
  - `openFeed({entity_id, video, onState})` reads the config. If the camera offers `web_rtc`, it creates an `RTCPeerConnection` (recvonly video and audio, muted), waits for ICE gathering to complete (2 s cap), posts the offer and applies the answer.
  - If the camera does not offer WebRTC, a step fails, or ICE does not connect within 6 s, it falls back to `<img src=…/api/camera_proxy_stream/…>` (MJPEG). That route already exists and is grid-gated.
  - If MJPEG fails too, it shows the 2 s still loop that runs today.
  - States: `connecting` / `live (webrtc)` / `live (mjpeg)` / `still` / `refused <copy>`. A small badge on the card shows `LIVE` or `STILL`.
  - `stop()` closes the peer connection, sends the DELETE and clears the img src. Every feed stops on `visibilitychange` hidden and resumes on visible.
- **Without HA**, the routes 404 as the still route does today, and the cards show "Camera unavailable".

## Piece 1: Live video in the camera card

The ring card's still becomes a live `<video>` (or MJPEG img) with the still as its poster, plus an **Expand** button. Expand opens a full-viewport dialog (Esc, the close button or tapping the backdrop closes it) with the same feed object moved across, so there is no second connection.

**What the owner can do once it lands:** tap any camera in the twin and watch it live with sub-second delay, full screen if wanted.

## Piece 2: Live cards pinned in security mode

`security.js` mounts a DOM layer, using the projection-positioned label pattern in `live.js` and `energy.js`.

- **Anchor.** One card per camera, at the point 40% along the frustum axis (resolved from the same spec the cone uses). A 1 px leader line runs to the camera marker.
- **Size and placement.**
  - Card width is clamped to 160-280 px from distance, 16:9, and cards never cover the ring or the shelf (the same safe area as `ring.js`).
  - Overlapping cards are pushed apart in screen space by a simple relaxation, at most 6 iterations per settle.
- **Visibility.**
  - Cameras behind the view or outside the screen fade out, and their feeds pause after 5 s off screen (the session closes; it reopens on return).
  - Positions update only when the view moves (the existing settle hook), not every frame.
- **Tap.** Tapping a card opens that camera's ring card. The feed hands over to the ring, so there is no second connection.
- **Leaving the mode.** All feeds stop when security mode is left.
- **Low tier (Pi panel).** The Pi 5 has no H.264 hardware decoder, so several software-decoded streams would sink the frame rate. On the Low quality tier, pinned cards show the 2 s still with a `STILL · tap for live` badge, and tapping goes live in the ring. High and Medium are live. The badge states this; nothing is hidden.

**What the owner can do once it lands:** switch on Security and see every camera's live picture where the camera is, alongside the lock and door markers.

## Cost

- Render cost is zero: the video lives in DOM, with no textures, draws, shaders or texture units, so the scene's program count is unchanged.
- Browser cost is one decoder per live feed (hardware H.264 on desktop and phones).
- Server cost is one held HA websocket per session (the sync `websockets` client in one daemon thread per session, the `ha_events.py` idiom; at most 8). Media flows from go2rtc to the browser directly and does not pass through Chauffeur. The MJPEG fallback does pass through Chauffeur, as it does today.

## Tests

- `tests/test_camera_webrtc.py`: the offer flow against a fake HA websocket (answer plus folded candidates; timeout gives 504; session cap gives 429; heartbeat expiry closes; DELETE closes); grid refusal gives 403 before any HA contact; no-HA gives 404; auth rules exist for every route.
- `tests/test_twin_camera_feed_js.py` (node): the fallback ladder (no web_rtc → MJPEG; ICE timeout → MJPEG; MJPEG error → still), `stop()` sends the DELETE, hidden tab stops the feed, refusal copy is shown.
- `tests/test_twin_security_cards_js.py` (node), piece 2: one card per camera, the anchor maths, off-screen pause, Low tier gives stills, leaving the mode stops all feeds.
- A browser check with a fake camera (demo seed): a canned MJPEG and a loopback WebRTC answer, screenshots of the ring card, the expanded view, and security mode in the default overview and focused views.
- A demo shot in `tools/demo_capture.py` / `demo_seed.py` for each new surface.

## Out of scope

- Projected video, audio playback (muted by default; unmute later), PTZ, recordings and timelines, two-way talk, HLS.
