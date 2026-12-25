# Browser Broadcast Appliance — Screen Region Engineering Package (DPI repair)

Windows x64. Separate engineering branch and package; the baseline broadcaster,
receiver and standalone V6.4 remain unchanged.

Extract the complete archive to a new folder. Double-click **Start Browser Broadcast Appliance.bat**.
The confirmation dialog auto-fits Windows scaling; the Cancel and Start buttons remain below the preview. The live Stop control adjusts to available screen space.
Both local windows open, and the broadcaster presents the audience URL and QR code.
Select the appropriate audience LAN adapter. Connect ordinary web receivers or the
dedicated receiver to that URL; no receiver update required.

## Screen region (first scope: picture only)

1. Open your document, presentation or other authorized material in its normal application.
2. Click **Screen region** in the dedicated browser. Stop any existing broadcast
   if prompted. The broadcaster windows temporarily hide.
3. Drag a rectangle inside the primary display, leaving a narrow strip above or
   below the rectangle for the live Stop control. Esc cancels.
4. Inspect the local preview and click **Start broadcast**. The local preview
   and selection overlay close; a red outline and Stop control sit outside the
   captured pixels. The usual synchronized WebM stream starts.
5. Click Stop to end the source and return to the normal broadcaster windows.
   Receivers can consume frames already buffered before Stop.

**Presenter privacy:** The source is the screen rectangle, not an application
window. Any other window or notification that overlaps it may appear. Keep
private content outside the region while live. Screen region has **no microphone
or system audio in this first test build**, including a silent audio track for
receiver compatibility. Browser and camera audio retain their existing paths.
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
