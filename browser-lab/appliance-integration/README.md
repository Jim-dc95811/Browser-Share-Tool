# The Screen Transporter — Windows x64 Refinement Candidate

Windows x64. Branding-only release of the validated screen-region + optional audio package.
The native browser, audio acquisition, encoder, transport, shared-clock behavior,
and standalone V6.4 remain unchanged. The optional dedicated receiver remains compatible.
Do not run the old broadcaster and this one simultaneously on the same host and port (8834).

Extract the complete archive to a new folder. Double-click **Start The Screen Transporter.bat**.
The confirmation dialog auto-fits Windows scaling; the Cancel and Start buttons remain below the preview. The live Stop control adjusts to available screen space.
Both local windows open, and the broadcaster presents the audience URL and QR code.
Select the appropriate audience LAN adapter. Connect ordinary web receivers or the
dedicated receiver to that URL; no receiver update required.

## Windows Firewall preflight

For a selected audience adapter, the broadcaster performs a read-only inspection of the actual
bundled Python publisher path, active network profile and relevant application-specific inbound
rules before starting its listener. A firewall rule is not proof that a real receiver can connect.
The **Firewall…** control offers details and a recheck. If appropriate on a Private network,
review the explicit IPv4 audience scope and approve one application-specific inbound TCP 8834
rule through Windows administrator consent. The selected adapter/address and audience ranges
are scoped; Public profiles and managed restrictions are not changed. No existing rules are
removed or edited. No rule or elevation is required for local-only use. Verify access with a
real receiver. Never disable the firewall.

## Screen region and optional audio

1. Open your document, presentation or other authorized material in its normal application.
2. Click **Screen region** in the dedicated browser. Stop any existing broadcast
   if prompted. The broadcaster windows temporarily hide.
3. Drag a rectangle inside the primary display, leaving a narrow strip above or
   below the rectangle for the live Stop control. Esc cancels.
4. Inspect the local preview. Optionally select system audio (default output endpoint), microphone (default input), or both. System audio starts checked; uncheck it for a silent region. Microphone starts unchecked. Click **Start broadcast**. The local preview
   and selection overlay close; a red outline and Resync All / Stop controls sit outside the
   captured pixels. The usual synchronized WebM stream starts.
5. Use **Resync All** on the live strip to request the existing shared-clock resync without stopping the source. Click Stop to end the source and return to the normal broadcaster windows.
   Receivers can consume frames already buffered before Stop.

**Presenter privacy:** The source is the screen rectangle, not an application
window. Any other window or notification that overlaps it may appear. Keep
private content outside the region while live. System audio is selected by default; the confirmation preview gives you the option to uncheck it. No audio endpoint opens until the broadcast is explicitly confirmed. System audio is the entire Windows
default output-device mix, not an audio crop: unrelated application sounds,
notifications, and local receiver playback on that device can be audible.
Microphone uses the default input device. When both are selected their samples
are mixed with headroom. Use headphones or a remote receiver to avoid feedback.
There is no automatic fallback to another endpoint. If a chosen device is
unavailable or disconnects, the source stops. Stop the broadcast before changing
audio selection. Browser and camera audio retain their existing paths.
Changes to primary display dimensions stop capture; don't change monitor or
display arrangement while on air. Protected content may be black. On-air
capture never automatically expands to the full desktop. No screenshots or
broadcast media are stored during normal use. The Windows native capture path
uses a rectangle-sized GDI bitmap; it does not alter CEF or the encoder.

Local browser file selection is restricted to the 14 formats that passed the
Windows file matrix: WebM, OGG, OPUS, WAV, MP3, PNG, JPG, JPEG, GIF, WebP, BMP,
SVG, HTML and HTM. Use the native application plus screen region to present PDFs,
office documents and other unsupported formats. Format extensions alone do not
guarantee codec support.

## Test focus

On a trusted LAN: join multiple receivers, select a non-16:9 region, scroll
or switch slides, move a harmless window into and out of the rectangle,
confirm border/controls never appear in the feed, stop and restart normal
browser/camera sources, and confirm the audience remains synchronized. Check
the green/red preview gate and report before physical burn-in. Collect only
the run's producer.log, encoder.log and report.json; no private screen images.

Audio implementation: native Windows WASAPI shared-mode loopback or microphone, 44.1 kHz stereo float, timestamps aligned by QPC and mixed in bounded blocks before the existing Opus encoder. See WINDOWS_REGION_AUDIO_PASS.txt for the inherited automated Windows test status and WINDOWS_SCREEN_TRANSPORTER_PASS.txt for the release regression gate. Physical device and final endurance qualification remain separate.
