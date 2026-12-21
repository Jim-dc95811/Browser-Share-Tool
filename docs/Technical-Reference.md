# Browser LAN Broadcaster — Technical Reference Manual

**V6 | 20 December 2026 | branding updated 21 December**

This manual documents the V6 implementation and the project's working Windows 11-to-Windows 10 LAN arrangement. It is a companion to the [theory of operation](Theory-of-Operation.md).

## 1. Software and equipment

| Component | Windows 11 publisher | Windows 10 viewer | Purpose |
|---|---|---|---|
| Windows | Windows 11, VM or physical | Windows 10 | Tested project arrangement |
| [Microsoft Edge](https://www.microsoft.com/edge) | Required for the documented workflow | Edge or compatible Chromium browser with WebM/MSE | Browser capture, encoding and viewing |
| [Python for Windows](https://www.python.org/downloads/windows/) | Required; 3.9 minimum, supported 64-bit 3.12+ recommended | Not required | Standard-library HTTP server and parser |
| Browser LAN Broadcaster V6 | Entire repository folder | No local installation | Capture page, media server and receiver page |
| [Oracle VirtualBox](https://www.virtualbox.org/) | Optional, for a VM deployment | Not required | Host virtualization |
| Windows Remote Desktop Connection | Optional VM control path | Optional built-in RDP client | Interactive operation, separate from video |
| [FFmpeg / FFprobe](https://ffmpeg.org/download.html) | Optional developer test tools | Not required | Synthetic WebM creation and decode verification |
| [Wireshark](https://www.wireshark.org/) | Optional | Optional | LAN protocol diagnosis |

**No pip dependencies.** Python's standard library supplies HTTP, threading, sockets, JSON, hashing and other runtime functions. The WebM parser is included. No OBS, MediaMTX, FFmpeg, VLC, browser extension, cloud account, pairing key, or web server installation is needed for normal V6 operation.

The Windows 11 system needs enough CPU, RAM and a working browser audio/capture session to decode the source and encode the selected tab. The older client needs enough resources to decode WebM. Each VM or separate broadcaster consumes its own resources. There is no validated minimum hardware specification or guaranteed number of simultaneous viewers.

## 2. Network and addressing

| Service | Default bind | TCP port | Who uses it |
|---|---|---:|---|
| Publisher | 127.0.0.1 | 8823 | Edge running on the server/VM |
| Viewer | 0.0.0.0 | 8824 | Client browsers on the LAN |

The publisher opens `http://localhost:8823/` **on Windows 11**. A Windows 10 client uses the server's actual IP, for example `http://192.168.2.104:8824/`. Do not substitute 127.0.0.1 on the remote client; that would refer to the client itself.

In Shield11, the bridge router already routes permitted LAN access to the VM while the clients have no intended Internet route. The client may be on a different subnet, and the VM may see the router's translated source address. V6 does not require a fixed viewer source address or IP match. If needed, allow inbound TCP 8824 in Windows Firewall on the intended server network. No WAN port forwarding is needed. The default wildcard bind should be restricted to the intended interface where appropriate. A reachable viewer can watch without authentication; the listener uses HTTP.

## 3. First installation and startup

1. Extract all repository files into one folder inside Windows 11 (inside the VM if using one).
2. Install a supported Python 3 release if absent. Use the official Python Windows installer and make the Python launcher or interpreter available to the account running V6.
3. Double-click `Start Recorder.bat`. It changes into its own directory, attempts `py -3` and then `python`, and verifies that the candidate runs and reports Python 3.9 or newer. If neither works, it prints the installation URL and waits for acknowledgement. It does not install Python itself. When successful it prints the version, launches `server.py --open`, and keeps the console open.
4. The launcher opens the recorder in the default browser. If that is not Edge, open `http://localhost:8823/` manually in Edge.
5. Open the intended source video in a separate Edge tab. From the recorder page choose a capture quality, click **Start capture**, select the source tab and enable tab audio. Check that the recorder displays **Publishing** and increasing published bytes.
6. On the physical Windows 11 computer, optionally test the actual server IP and port 8824 before testing a remote Windows 10 client. Then open the same viewer URL on Windows 10. Wait for the buffer to fill and enable sound when prompted.

Keep the recorder tab and console running, and keep the VM awake. Browser policies, capture eligibility and audio-device/session behavior can affect whether a tab can be captured, particularly in GUI-less or RDP sessions. Use the actual working session. Capture protected media may be restricted by the browser.

### Routine controls

- **Start capture:** create one continuous media session and choose a source.
- **Stop stream:** stop encoding, finish uploading outstanding bytes and mark the session finished.
- **Playback buffer:** select 5, 10 or 20 seconds; changing the selection rejoins the stream.
- **Rejoin live:** discard the old client playback position and join the currently available history.
- **Play with sound / fullscreen:** use the viewer's normal player controls.

To close V6, stop the publisher and let the viewer finish if desired; then close the Python console or press Ctrl+C in it. Closing a viewer alone has no effect on the source.

## 4. Capture and storage parameters

| Setting | Value |
|---|---|
| Low / 480p | 854 × 480, 1.0 Mb/s target video |
| Medium / 720p (default) | 1280 × 720, 2.5 Mb/s target video |
| High / 1080p | 1920 × 1080, 4.0 Mb/s target video |
| Video frame rate | Target/cap 30 fps |
| Audio | 128 kb/s target, Opus |
| Video codec | VP8 preferred; VP9 fallback |
| MediaRecorder timeslice | 1,000 ms requested, approximate |
| Keyframe interval | 2 s requested where supported |
| Maximum upload body | 16 MiB per media request |
| Publisher queue | 48 MiB limit |
| Retained payload | 96 MiB default, with 120 s default arrival-time history |
| Viewer buffer target | 10 s default; 5 or 20 s selectable |
| Rebuffer threshold | 0.7 s of playable media during active playback |
| Stale publisher replacement | After 60 s with no accepted media |
 
The presets are requests/limits, not measured output resolutions or constant bitrates. A 720p session at the nominal combined 2.628 Mb/s uses about 39 MB for 120 seconds of payload, before overhead. Memory use can differ from this estimate. The server evicts oldest chunks on new arrivals; no files are written for archival playback. Multiple viewers each consume LAN bandwidth and maintain their own playback buffers.

## 5. Command-line reference

Open a command prompt in the V6 folder. The normal equivalent of the batch file is:

```bat
py -3 server.py --open
```

If the installed interpreter is exposed as `python`, use `python server.py --open`.

| Argument | Default | Meaning |
|---|---|---|
| `--capture-port` | 8823 | Local publisher port (bind stays 127.0.0.1) |
| `--viewer-port` | 8824 | LAN viewer port |
| `--viewer-bind` | 0.0.0.0 | Viewer IPv4 bind address |
| `--buffer-mib` | 96 | Rolling media-byte cap, 32–1024 MiB |
| `--history-seconds` | 120 | Approximate arrival-time retention, 30–600 s |
| `--open` | off | Open the local capture page once ready |
| `--help` | — | Display arguments |

If changing ports, use the new addresses on both sides and adjust the LAN/firewall configuration accordingly. No configuration file is needed for default operation.

## 6. Source-file reference

| File | Function |
|---|---|
| `Start Recorder.bat` | Windows interpreter check and startup |
| `server.py` | HTTP publisher and reader listeners, session state, RAM store and retry handling |
| `webm_index.py` | Incremental EBML/WebM initialization and keyframe indexing |
| `recorder.html` | Edge capture, MIME selection, continuous encoding, ordered upload queue and status |
| `viewer.html` | Browser receiver, MSE append logic, buffering, recovery and controls |
| `test_v6.py` | Developer regression tests |
| `TEST RESULTS.txt` | Original automated-test report |

## 7. HTTP interface

This is an implementation reference, not a public Internet API. Both listeners serve their respective HTML pages at `/` and `/index.html`; the viewer can read metadata/media, the capture listener also supports writes.

| Method and path | Description |
|---|---|
| GET `/api/info` | Publisher only; enumerated server IPv4 addresses and viewer port |
| POST `/api/start` | Publisher only; JSON with sid, mime and quality; returns nextSequence |
| POST `/api/chunk?sid=…&seq=N` | Publisher only; complete raw WebM bytes; returns nextSequence |
| POST `/api/finish?sid=…&seq=N` | Publisher only; nonempty body (client sends JSON object); finishes after final acknowledged sequence |
| GET `/api/live?delay=10` | Live session metadata, including initReady, join, base, end, nextSequence, finished, error, retainedBytes and idleSeconds |
| GET `/api/init?sid=…` | Initialization bytes; 204 until ready |
| GET `/api/read?sid=…&offset=N` | Data from absolute offset; X-Next-Offset identifies the next read |

The session ID is generated internally and is not an authentication secret. Publisher uploads must arrive in order. A matching duplicate of the last accepted upload is acknowledged without duplicating bytes. The receiver fetches the preserved initialization segment and continues reading the same stream from a valid Cluster offset. Data is appended serially to its MSE SourceBuffer.

| HTTP status | Interpretation |
|---|---|
| 200 | Success; payload or JSON |
| 204 | No media bytes currently available at requested end, or initialization not ready |
| 400 | Invalid argument/request or incomplete upload |
| 403 | Publisher origin not allowed; use capture page on loopback |
| 404 | Missing or replaced session, or unknown endpoint |
| 405 | Attempt to write to read-only viewer port |
| 409 | Active publisher conflict or unexpected upload sequence |
| 410 | Requested byte offset aged out; rejoin |
| 413 | Invalid/oversized body |
| 416 | Offset beyond the current stream |
| 422 | Parser rejected WebM structure |
| 500 | Unexpected server error; check publisher console |

## 8. Troubleshooting

| Symptom | First check |
|---|---|
| Batch file says Python required | Install supported Python, or ensure `py -3` / `python` is executable under the current account. |
| Console closes or reports a startup error | Read the error retained by the batch file; verify the folder contains all V6 files. |
| Address already in use | Close the previous recorder/server using the same port, or configure another port. |
| Publisher has no audio | Select the Edge tab with tab audio sharing enabled; ensure the source has sound. |
| Waiting for playable keyframe | Confirm the publisher has growing acknowledged bytes; give the browser time to produce an initialization segment and keyframe. |
| Windows 11 viewer works but Windows 10 cannot open it | Check the actual remote VM IP and TCP 8824 route/firewall; do not use localhost on the client. |
| Viewer has sound muted | Click Play with sound or unmute the local player. |
| Intermittent playback | Inspect the Buffered ahead measurement; test a larger playback buffer. |
| Client continually cannot keep up | Test the 480p capture preset, especially on a low-powered client. |
| Reader paused for a long time | Click Rejoin live; its old offsets may have aged out. |
| Another recording is already active | Stop the original capture; if its tab crashed, wait for the 60-second stale threshold. |
| Source error or decode failure | Record the publisher and viewer status messages, chosen MIME and capture quality; check browser compatibility. |

## 9. Verification and field evidence

The original V6 automated suite passed five tests using generated media: VP8/Opus and VP9/Opus, fragmented EBML input, late-join decoding, unknown-sized Clusters, ordered HTTP delivery, duplicate retries, rejection of incomplete uploads, independent readers, session replacement and bounded retention. Python compilation and JavaScript syntax checks also passed. FFmpeg and FFprobe are test dependencies only.

Run from the repository folder with FFmpeg and FFprobe on PATH (including the VP8, VP9 and Opus encoders):

```bat
py -3 test_v6.py
```

The original test report describes the automated environment's limitations. The project owner subsequently reported successful real Windows LAN playback. A roughly 19.8-second field packet capture of a viewer connection showed 20 successful media reads, contiguous requested byte offsets and approximately 6.99 MB delivered (about 2.82 Mb/s). At the final metadata response, the active 720p VP8/Opus session reported approximately 81.6 MB received in total and 40.4 MB retained, without a reported session error. These observations support continuous transport in that sample; they do not establish universal latency, packet-loss, CPU or multi-client capacity figures.

The source streaming code in this repository is the same V6 version used for those tests. The revised Windows batch check has been reviewed but not executed on Windows by the document preparer. This is the next small field-validation item.

## 10. Scope and references

Browser LAN Broadcaster provides browser-tab audio/video delivery. It does not implement interactive control or file transfer, and the viewer does not load the original web page. Use the separate Shield11 design for LAN routing, VM operation and optional RDP. The LAN connection is not a literal physical air gap. The implementation has not undergone a formal security audit.

- [Theory of operation](Theory-of-Operation.md)
- [Shield11 / Windows 10 Refurbishing](https://github.com/Jim-dc95811/Windows10_Refurbishing)
- [MediaStream Recording specification](https://www.w3.org/TR/mediastream-recording/)
- [WebM byte stream format](https://www.w3.org/TR/mse-byte-stream-format-webm/)
- [MDN MediaSource](https://developer.mozilla.org/en-US/docs/Web/API/MediaSource)
- [MDN SourceBuffer.appendBuffer](https://developer.mozilla.org/en-US/docs/Web/API/SourceBuffer/appendBuffer)
