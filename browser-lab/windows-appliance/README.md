# Browser Broadcast Appliance — Camera Beta (Windows x64)

This separate engineering package tests the default physical webcam and microphone. It uses the same CEF sandboxed runtime, native picture/PCM callbacks, VP8/Opus encoder, WebM block ordering and V6.3 synchronized receiver as R2. No Edge capture, desktop capture, or system mixer recording. It does not modify the installed R2 or V6.3.

## Start a test
1. Extract the entire ZIP into a fresh folder.
2. Connect a webcam and microphone (Windows default devices; Windows privacy permissions must permit desktop apps).
3. Ensure Python, FFmpeg and ffprobe are available as with R2.
4. Run `Start Camera Test.bat`. Enter the path to your extracted V6.3 directory, select the broadcaster LAN interface, and select a duration (default 120 seconds, range 20–600).
5. Explicitly type START to authorize camera and microphone streaming. Open the displayed address from your audience devices on port 8835.
6. Move an object and clap near the camera to check lip/action sync. Keep nearby receiver audio muted or distant to avoid acoustic feedback.
7. Let the scheduled test finish or press Ctrl+C to stop. The camera page stops the tracks at the selected duration, and the encoder drains the buffered output before the test closes. The host will not play its captured microphone audio through its speakers.
8. Send report.json, producer.log and encoder.log from the new runs directory. No real camera video is saved.

The native process accepts media permissions only for this one loopback source page, initiated by the console consent. It cannot request desktop capture or permission for external websites. The audience can view the stream on the selected trusted LAN; do not expose this port to the internet.

## Scope
The automated Windows test uses Chromium's simulated camera/mic, then decodes and plays the exact output in Edge. This is not proof of physical camera compatibility or real-world A/V sync; that is the purpose of this beta. The first run uses Windows default capture devices (no custom device-selection UI). Tests are bounded; this is not the continuous operation release.
