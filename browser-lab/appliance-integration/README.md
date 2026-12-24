# Browser Broadcast Appliance — Windows x64 engineering burn-in
Open **Start Browser Broadcast Appliance.bat** after extracting the entire ZIP.
No installed Python, FFmpeg, Edge or V6.3/V6.4 broadcaster is required.
The two windows launch together. Select the host LAN adapter if more than one is detected.
The broadcaster's QR code and Filing Lady waiting screen appear before any feed.
Use the dedicated browser address bar, its filtered file chooser, or the camera/microphone button.
Selecting a source begins broadcasting; the desktop and other browsers are not captured.
Use Stop broadcast to return to the waiting state. Resync All requests group synchronization.
The viewer URL uses TCP 8834 to coexist with standalone V6.4. Keep it on a trusted private LAN;
allow the Python runtime through the Windows firewall on that private network if needed.
The audience uses its existing browser. An internet connection is only needed for internet sources.
The capture pipeline produces VP8/Opus WebM, 720p30, with a 10-second synchronized viewer delay.
File extensions in the chooser are candidates; actual codecs, protected media, websites and
document rendering depend on the embedded Chromium build. DRM is not bypassed.
Camera/microphone access requires explicit presenter consent; stop releases those devices.
No whole-desktop or system-audio capture is included. Engineering diagnostic logs are in system/runs.
The build is for private engineering evaluation, not a claim of general website/codec compatibility.
The CEF sandbox remains enabled. The package contains CEF 158.0.7, Python, Pillow and FFmpeg 9.1.0.
See the respective included licenses and credits. Audit exact redistribution obligations and supply
corresponding source as required before public redistribution. Preserve the pinned runtime archives.
