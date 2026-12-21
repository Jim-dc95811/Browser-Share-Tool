# Browser LAN Broadcaster — Theory of Operation

**V6 | 20 December 2026 | branding updated 21 December**

## 1. Purpose

A powerful, Internet-connected Windows 11 computer (physical or virtual) performs the actual browsing and media encoding. A second computer, such as an older Windows 10 PC on a protected LAN, receives the resulting audio/video and plays it in its own browser. The client does not open the original Internet page.

The central engineering choice is to treat continuous WebM as an ordered byte stream, not as a succession of independent video recordings. A rolling RAM history and a playback buffer decouple the real-time source from temporary delivery or decoding delays. The intended use is smooth viewing rather than immediate remote control.

## 2. Signal flow

```mermaid
flowchart TD
    A[Internet content] --> B
    subgraph WIN11[Windows 11 server or VM]
        B[Microsoft Edge source tab] --> C[Tab video and audio capture]
        C --> D[MediaRecorder: VP8 or VP9 + Opus]
        D -->|Approx. 1-second data events| E[Publisher HTTP POST: localhost 8823]
        E --> F[Python: validate order and index WebM]
        F --> G[(Rolling RAM store)]
        G --> H[Read-only HTTP viewer: 8824]
    end
    H -->|LAN / existing router| I
    subgraph CLIENT[Windows 10 viewer]
        I[Browser HTTP reader] --> J[Media Source Extensions]
        J --> K[Playback buffer: 5 / 10 / 20 s]
        K --> L[Decoded video and sound]
    end
```

In the Shield11 arrangement the router separates the client LAN from the Internet-facing network. The Windows 10 client must reach the VM's actual LAN IP and viewer port. The project's dead-end gateway arrangement is an existing network function, not something the recorder configures. Remote Desktop, when used, is a separate path for operating Edge or other programs on the VM.

## 3. Capture and encoding

The local recorder page uses browser display-media capture. The operator selects an Edge tab with audio sharing enabled. The resulting video and audio tracks feed one MediaRecorder instance for the whole session.

The preferred format is WebM with VP8 video and Opus audio; VP9/Opus is a fallback. The default request is 720p, 30 frames per second, 2.5 Mb/s video and 128 kb/s audio. Edge determines actual capture and encoding parameters.

MediaRecorder is started with a 1,000 ms timeslice. It delivers blobs periodically, though their timing and sizes may vary. They are **not independent movies**: an emitted blob may split an EBML element or contain only part of a WebM Cluster. Starting and stopping the encoder for every blob would create multiple timelines and is deliberately avoided.

## 4. Transport to the server

The capture page sends each blob to the Python process via HTTP on loopback port 8823. Every upload has a session identifier and a monotonically increasing sequence number. The server reads the declared Content-Length completely before accepting the data. It rejects gaps in sequence and acknowledges a matching retry of the most recently accepted chunk without adding its bytes twice.

The publisher retains pending data while it waits for acknowledgements and retries temporary HTTP failures. Its queue is bounded (48 MiB); persistent failure is surfaced as an error rather than allowing unlimited accumulation.

## 5. WebM structure and rolling history

WebM uses EBML to describe its container structure. The incremental parser recognizes the initialization segment, Tracks, Clusters and video keyframe information, even when input arrives at arbitrary byte boundaries. It retains initialization bytes separately and indexes Cluster offsets suitable for random access.

The accepted bytes are kept in chronological order with absolute byte offsets. By default, the rolling payload history is capped at 96 MiB and trimmed to roughly 120 seconds of received data (on new arrivals), whichever bound is reached first. Parser/index and other process memory are additional. This is not a permanent recording.

No server-side transcoding, separately encoded mini-files, re-encoding or changing the original media timestamps is required.

## 6. LAN delivery and playback

The same Python process serves a second HTTP listener on port 8824. It supplies the viewer HTML, metadata, initialization bytes and media bytes. This listener accepts reads, not publisher uploads.

A viewer queries the current session metadata. It asks to start near a recent random-access Cluster, receives the initialization segment, then reads the original stream bytes beginning at that offset. Each response carries the next absolute offset.

The receiving browser uses Media Source Extensions (MSE) to append these bytes to a SourceBuffer in order. Appending waits for the preceding append to finish. MSE reconstructs the container sequence and the browser decodes the audio and video. Previously played media is trimmed to limit client-side memory use.

No installed receiver service or Python interpreter is needed on the viewing PC.

## 7. Why the deliberate playback buffer matters

The default ten-second startup buffer provides a reserve of already received and playable media. Five- and twenty-second targets are also available. The viewer measures actual buffered media time, not just bytes received.

```mermaid
flowchart LR
    A[Receive media] --> B[Buffer playable media]
    B --> C[Begin playback at target]
    C --> D{Buffer below 0.7 s?}
    D -->|No| C
    D -->|Yes| E[Pause and refill]
    E --> B
```

The reader fetches ahead when it can and limits excessive forward buffering. When the reserve becomes too small during an active stream, it attempts to pause and refill before resuming. This trades latency for continuity. If average delivery or decoding cannot keep pace with the source, a larger reserve cannot solve that sustained deficit.

The target buffer is not a guarantee of exact end-to-end latency; encoding, muxing, transport and client rendering also contribute.

## 8. Joining, stopping and reconnecting

A late viewer does not need the entire recording from its beginning. It receives the preserved initialization bytes and joins at an indexed video random-access point within the retained history. Long interruptions may cause requested bytes to age out; the viewer then rejoins live.

One recording session is active at a time. Multiple browsers can independently read the same rolling history. Their capacity depends on the server, LAN and client resources; no maximum viewer count has been measured.

Closing a viewing window stops that viewer only. Stopping capture finishes the session after queued chunks are acknowledged, and viewers can play the remaining data. A new recording replaces the old session. If the publisher vanishes, a new session can be started after 60 seconds without an accepted upload.

## 9. Architectural boundaries

- The Internet-facing source is rendered on Windows 11; the client receives encoded media and the local viewer page, not the original site's HTML, scripts or downloaded documents.
- The local capture API is loopback-bound. The LAN API is read-only and has no pairing key; it is intended for the trusted project LAN.
- This is network segmentation and remote rendering, not a physical air gap or a guarantee against compromise. RDP and optional file sharing are separate channels.
- The product is live viewing, not remote input, archival recording, or a general-purpose Internet streaming service.
- WebM, MediaRecorder and MSE are existing standards. The V6 implementation combines them in a purpose-built buffered LAN delivery design.

## 10. Further reading

- [Technical reference manual](Technical-Reference.md)
- [W3C MediaStream Recording](https://www.w3.org/TR/mediastream-recording/)
- [W3C WebM byte stream format for MSE](https://www.w3.org/TR/mse-byte-stream-format-webm/)
- [MDN SourceBuffer](https://developer.mozilla.org/en-US/docs/Web/API/SourceBuffer)
