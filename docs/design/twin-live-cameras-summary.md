# Live camera video in the twin: summary

Full design: `docs/design/twin-live-cameras.md`

**Transport:**
- WebRTC through Home Assistant's built-in go2rtc. Chauffeur relays the connection setup and holds one HA websocket per viewer session.
- Each session keeps itself alive with a heartbeat, closes the moment you close the card or the tab hides, and is capped at 8 live sessions. Past the cap, a card shows a still with a badge saying why.
- Fallback ladder: WebRTC, then the existing MJPEG stream, then today's 2 s still.
- Every route passes the household camera grid first.

**Piece 1: live video in the camera card.**
- Tapping a camera shows live video in its ring card, with the still as the poster while it connects.
- **Expand** opens a full-screen view on the same connection.
- Once it lands: watch any camera live, full screen if wanted.

**Piece 2: live cards pinned in security mode.**
- One live card per camera, at its frustum with a leader line to the camera. Cards follow the view, push apart when they overlap, and stay clear of the ring and shelf.
- Off-screen cameras fade and pause after 5 s.
- Tapping a card opens the ring card on the same connection.
- On the Low tier (the Pi has no H.264 hardware decode), cards show stills marked `STILL · tap for live`.
- Once it lands: Security shows every camera live where it is, next to the lock and door markers.

**Cost:** no GPU cost (the video is DOM: no textures, draws or shaders). The browser runs one hardware decoder per live feed. Media goes from go2rtc straight to the browser.

**Out of scope:** video projected onto the house, audio (muted), PTZ, recordings, two-way talk.
