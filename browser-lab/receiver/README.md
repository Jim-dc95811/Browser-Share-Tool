# Browser Broadcast Receiver — Windows x64

An optional, dedicated receiver for Browser Broadcast Appliance and Browser Share
Tool V6.4. Ordinary compatible browsers remain supported; no change to either
broadcaster or its HTTP / WebM / synchronized viewer protocol is necessary.

## Use
1. Extract the complete package. Double-click **Start Browser Broadcast Receiver.bat**.
2. On the same reachable LAN, paste the exact audience URL displayed by the
   broadcaster (including the port), or enter a private IPv4 address. The bare
   address defaults to the appliance's port 8834; use port 8824 for the
   standalone broadcaster when shown.
3. Click **Join** or press Enter. The existing viewer shows the waiting screen
   until a broadcast becomes available. Sound uses the receiver's normal audio
   output. Use the viewer's existing controls if playback needs user interaction.
4. **Fullscreen** or F11 enlarges the viewing area; Escape or F11 exits.
   **Disconnect** leaves the broadcast. The last address is remembered locally,
   but the receiver does not connect automatically on launch.

## Engineering choices
- CEF 158.0.7 / Chromium 158.0.8127.108 matches the appliance's pinned engine.
  Standard distribution hash is checked before building. Security updates still
  require rebuilding and regression testing; pinning is not a security guarantee.
- Native windowed CEF Views browser; no publisher, Python, FFmpeg, encoder,
  listener, device capture, system audio routing or general Internet browsing.
  No default-browser/profile changes. CEF sandbox remains enabled.
- No discovery or probing. Viewer initiates HTTP requests to the chosen LAN
  address; routed/bridged networks work if their existing routing permits access.
- Explicit RFC1918 IPv4 or loopback URL only, same-origin read-only viewer route
  allowlist, blocked popups/downloads/capture permissions. This is an application
  restriction, not a replacement for OS/network isolation or trusted LAN policy.
  HTTP is unencrypted; do not expose these listener ports to the Internet.
- Browser uses the publisher's real viewer page, not a new synchronization
  algorithm, codec negotiation or transport. A local-only address is retained in
  LOCALAPPDATA; temporary CEF session profile deleted on normal exit.
- One launcher at the top level; all runtime files and notices in system/.
  The receiver has no dependency on a separate installed broadcaster.

## Validation gates
- Portable canonical address / resource-policy unit tests.
- Windows Release build with the exact CEF SDK, sandbox enabled.
- Native Windows smoke against the integrated appliance's unmodified server and
  real viewer: waiting screen, silent VP8/Opus MSE playback with decoded video
  frames and progressing time, second/late join, fullscreen calls, clean exit.
  Test-only Python and FFmpeg are not included in the receiver package.
- Before production labeling: verify audible playback with authorized local
  media, fullscreen/keyboard behavior and reconnect on an actual Windows PC,
  standalone V6.4 compatibility, and extended multi-device synchronization.
  Smoke playback is a functional gate, not a measured long-duration sync test.
