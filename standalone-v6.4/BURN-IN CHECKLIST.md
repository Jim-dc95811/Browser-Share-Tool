# V6.4 burn-in — field test checklist

Preserve the field-tested V6.3 and appliance packages. Record browser/version, machine, network, viewer count, elapsed time and symptoms. Test on the separate machine; no public release yet.

## 1 — Basic presentation
- [ ] Launch Windows batch file; select Edge, verify Python check and publisher name.
- [ ] Join by QR from a phone and by address from two laptops. Verify filing lady and viewer count.
- [ ] Start 720p with audio. Check picture/audio on every receiver. If browser requires a gesture, click Play with sound once.
- [ ] Verify normal browser volume, mute, full screen; no separate app mute button.
- [ ] Open and close Controls & information; video rectangle must not shift or resize. Verify synchronized mode, 10-second shared delay, and disabled per-viewer delay. Check Rejoin live.
- [ ] Verify publisher rejects a selection with no audio and frees the capture. Retry with tab audio.
- [ ] Stop and restart capture; verify lobby and clean rejoin.

## 2 — Synchronization and retained picture
- [ ] Verify the first three receivers start in synchronized mode without changing a setting. Test a late join.
- [ ] Change tabs or start a fresh video; click Resync all on the publisher. Test independent mode only as a fallback, then return to synchronized.
- [ ] Pause source video and leave on a static page, resume; check that an ordinary low-buffer/clock hold retains the picture instead of a large rebuilding message. Open panel to check recovery status.
- [ ] Temporarily disconnect one viewer and reconnect. Check auto recovery, last frame where possible, resync, and lip sync. A real session restart/expired history may reset the player.
- [ ] Compare screen timing and audio across all clients. Native mute must stay as selected across ordinary rebuffering. Use one room speaker for presentation audio.
- [ ] Test prolonged operation with a low-power client, including idle and active video. Watch upload queue, RAM and audio/video synchronization. Record any anomalies with screenshot/time.

## 3 — Camera and audio
- [ ] Attach USB camera with mic, mute publisher physical speakers or use headphones, open Camera Viewer and grant permissions.
- [ ] Verify camera and microphone names and actual device selections. Start/stop and select an alternative device. Deny a permission once; retry and confirm clear error/recovery.
- [ ] Share Camera Viewer tab with audio. Speak and move in frame; verify both picture and voice on each receiver, local preview full screen, acceptable delay and no feedback.
- [ ] Stop stream; stop camera. Verify the camera and mic indicators extinguish. Restart to confirm reuse. Test closing camera tab during capture.
- [ ] Confirm 8824/camera returns 404 from a viewer machine; only intended local publisher has camera access.

## 4 — Compatibility and endurance
- [ ] Edge first, then Chrome capture with audio; Firefox only if actual screen/tab audio supported.
- [ ] Verify typical local content (WebM, MP4, PDF, images), with codec and capture constraints. Try offline LAN.
- [ ] Play a five-minute lip-sync reference. Repeat after overnight run and after pause/resume/late join.
- [ ] Document Windows and receiver results before updating public ZIP, manuals, or download site.
