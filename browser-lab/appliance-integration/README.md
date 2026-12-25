# The Screen Transporter — Windows x64, region-only candidate

Extract the complete ZIP into a new folder. Double-click **Start The Screen Transporter.bat**.
No separately installed Python, FFmpeg or broadcaster browser is required. Do not run two
broadcasters on port 8834 on the same host.

This branch replaces the two presenter windows with one compact control window and removes
the embedded CEF runtime. The existing region capture, WASAPI audio helper, WebM encoder,
viewer server, shared clock, receiver, firewall preflight and consent overlay remain unchanged.
There is no URL bar, file opener or dedicated camera source. Open content, including a camera
preview, in its ordinary application. The Screen Transporter transmits the selected pixels.

1. Select the audience network. Share the QR or copy the audience URL. Viewers can join before
   a broadcast; they see File Lady until the feed begins. The dashboard can be minimized.
2. Click **Screen region**. The control window hides so it cannot accidentally be included
   in the selection. Draw a rectangle on the primary display with room for the red live strip
   above or below. Esc cancels.
3. Confirm the preview and audio choices. System audio is checked by default; microphone
   is unchecked. Uncheck both for silent capture. Nothing is broadcast before confirmation.
4. Click **Start broadcast**. The dashboard automatically minimizes to the taskbar. The red
   rectangle and live strip remain outside the captured pixels. Use **Resync All** or
   **Stop** from the strip, or restore the dashboard from the taskbar to inspect statistics
   and use those same controls. Keep the restored dashboard outside the rectangle; any
   overlapping pixels can be seen by the audience. Minimize again without interrupting the feed.
   Stop restores the dashboard; the viewer may still play buffered content.
5. Viewers use their ordinary compatible browser or the unchanged dedicated receiver.

720p/30, VP8/Opus, 10-second shared delay. Normal operation does not save screen images or
media recordings. System audio is the entire default output endpoint mix, not restricted
to the selected pixels; unrelated application sound, notifications and local receivers may
be audible. Microphone captures the default input only when explicitly selected. Avoid
feedback. No selected audio endpoint is opened before confirmation; disconnected or
unavailable selected endpoints stop the source rather than silently picking another device.
Anything overlapping the rectangle may be visible, including notifications and private
windows. Protected content may appear black. A change to primary display dimensions stops
capture. There is no remote mouse/keyboard control or full-desktop fallback.

## Windows Firewall preflight

Preflight inspects the bundled Python publisher, selected local interface, active profile and
application-specific rules without changes. **Firewall…** offers review/recheck. Only after
explicit approval of a narrow Private-network inbound TCP 8834 rule, including allowed
private IPv4 audience ranges, may Windows request administrator consent. Public profiles,
existing rules and managed restrictions are not changed. Never disable the firewall.
A real receiver connection is the definitive reachability test.

## Verification and maintenance

The manifest records the exact tested base, every retained file hash, removed CEF payload
and newly staged files. The existing engine retains dormant compatibility code; the
region-only UI and source gate do not invoke it. No CEF runtime is packaged. Historical
test records describe earlier candidates, not additional supported sources here.
Physical WASAPI endpoints, actual LAN/firewall reachability and long endurance runs
remain field qualification. Collect only producer.log, encoder.log and report.json.
