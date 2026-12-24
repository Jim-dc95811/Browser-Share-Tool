# Browser Share Tool V6.4

**One source. Many screens. All Free & Open Source.**

December 24, 2026 — standalone edition, based on the field-tested V6.3.
This package uses your installed publishing browser. The dedicated Browser Broadcast Appliance is a separate project.

## Quick start

1. Extract this ZIP into its own folder on the test publishing Windows PC. Install a supported Python 3 release if needed (3.9+ required by the launcher; prefer a maintained version).
2. Double-click **Start Recorder.bat**. Choose Microsoft Edge (recommended), Chrome, Firefox (tab audio availability varies), or the default browser. Edge is selected after 12 seconds. The batch file checks for a working Python installation.
3. Choose the LAN IPv4 address for the audience network on the publisher page. Viewers connect to that LAN/Wi-Fi and scan the QR code or enter the displayed address in their browsers. The filing lady welcomes viewers before the presentation. Viewers do not need Python or an installed app.
4. Open your content in another tab of the publishing browser. Select **Start capture**, choose that tab, and enable **Share audio**. Audio sharing is required; a silent presentation is fine as long as the capture includes an audio track. Keep the publisher tab and Python console open.
5. The picture appears after the playback buffer fills. If autoplay is blocked, click **Play with sound** in the picture. The normal browser video controls provide volume, mute and full-screen viewing.
6. The viewer's narrow **Controls & information** strip opens an overlay containing buffer choice, Rejoin live, received data, capture quality, sync information and status. Closing it does not resize the video.
7. **Synchronized** mode and a 10-second shared playback delay are selected automatically. Use **Resync all** after changing the shared tab or starting new content to bring viewers back into alignment. Independent mode remains available as a compatibility fallback; select it and click **Apply settings** if needed.
8. **Stop stream** ends capture; existing viewers can finish their buffered tail. Close the Python console or press Ctrl+C to stop the service.

## Camera Viewer

1. Click **Camera Viewer** on the publisher. The local camera page opens in a separate tab.
2. Before starting, use headphones or mute the publisher's physical speakers at the system level to prevent microphone feedback. Do not mute the shared browser tab.
3. Select **Start camera** and grant the browser's camera/microphone permissions. Both a camera and a mic are required. Device names become available after permission. To pick a different camera or microphone, stop, select, and start again.
4. Choose **Full screen** for a full-size local camera preview if desired. Return to the publisher and use the usual Start capture / Camera Viewer tab / Share audio workflow. The tab publishes the camera picture and the microphone's audio through the normal browser capture path. Confirm the audience can see **and hear** you before a presentation.
5. Stop capture on the publisher and stop the camera when finished. Closing the camera page releases its tracks.

The camera feature uses browser-local camera and microphone APIs. The camera page is available only on the localhost publisher, not the read-only viewer service. It does not implement RTSP, ONVIF, remote camera control, or proprietary IP camera connectivity. A camera already viewable with audio in a browser tab can be shared using the original tab workflow. Test actual device permissions, audio routing and latency on Windows before relying on the feature.

## Content

Any authorized material that the publishing browser can display or play with the required capture audio track is a candidate: web pages, local HTML, PDFs, images, slides rendered in a browser, and locally opened audio/video files. Try WebM and MP4 media, WAV/MP3 audio, JPEG/PNG/GIF images, and PDF pages. File playback depends on the installed browser, codecs, OS and content protection; a file extension is not a guarantee. A local file can usually be opened by dragging it into another browser tab or using Ctrl+O. No external internet service is needed to share local content on the LAN.

## Presenter privacy

Share just the browser tab you intend the audience to see. The publisher asks the browser to exclude full-screen desktop sharing and rejects a full-monitor capture if the browser identifies it. Browser choice dialogs and their sharing indicators are under the browser's control; they cannot be removed or repositioned by the tool. Tab-only selection is the safest choice; a browser that does not report the capture surface cannot be independently verified by the tool. Do not select a window containing anything private. Personal browser tabs, notifications and the desktop should stay outside the selected tab. Camera and microphone sharing requires a separate deliberate start; a live microphone can still pick up room sound.

## Changes from V6.3

- Synchronized playback starts automatically, with a shared 10-second delay. Independent mode is retained as an optional fallback.
- Camera Viewer is a dedicated button beside capture controls.
- Release branding, clearer compatibility guidance and tab-focused capture.

## Retained features

- Final project name: Browser Share Tool.
- Viewer layout devotes the window to playback. A single slim pop-up control strip exposes all app-specific controls and telemetry.
- Removed the separate audio control and the video-only capture option. Native browser volume/mute remain. An audible-play prompt is shown only when required.
- An ordinary buffer rebuild, clock wait or shared-clock hold retains the last displayed picture after playback has begun, with the recovery message in the pop-up panel. Initial buffering, committed source changes, full reconnects, and fatal errors can still show a waiting or recovery screen.
- Publisher-local Camera Viewer with device selection, preview, audio, full screen, and explicit start/stop.
- No change to the encoded WebM stream transport, original timestamps, shared clock algorithm, index, retention, retries, QR or audience counting. No new runtime packages.

## Compatibility and security

Edge is the recommended publisher, based on V6.3 field experience. Chrome is an alternative; Firefox capture audio may be unavailable, and V6.4 requires an audio track. Compatible receivers need WebM/MediaSource playback. Test phone/tablet and browser combinations; autoplay policy may require a click.

Private trusted LAN only. Publisher listens on localhost:8823; read-only viewers use port 8824 on the network. No built-in TLS or viewer authentication. Do not directly expose either port to the internet. Limit the viewer port to the intended LAN with the host firewall; only share authorized content. A standalone Wi-Fi router can carry local content without Internet service. Respect IT policy and camera/mic consent.

No permanent media recording, external server, OBS, video re-encoding in Python, or pip runtime packages. A bounded RAM history and browser playback buffers are temporary. The default 10-second shared playback delay is not the server history limit: the server retains up to 120 seconds or 96 MiB, whichever boundary is reached first, with additional chunk-count limits. These are not DVR or recording controls. The inherited idle-expiry can expire a static capture that sends no accepted media for five minutes. Viewer count is the number of recent anonymous page heartbeats, not a precise device/person count. Shared clock alignment is not a guarantee of phase-aligned speakers; use one room speaker or headphones.

See BURN-IN CHECKLIST.md, THEORY OF OPERATION.md, and TEST RESULTS.txt. MIT license included.
