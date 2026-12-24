# Browser Broadcast Appliance
## Theory of Operation & Engineering Handoff
**Engineering baseline | December 24, 2026 | Revision 1.1**

The design record for the first integrated Windows x64 appliance, preserving the reasoning, interface contracts, test evidence and maintenance constraints behind the delivered package. Intended for both human engineers and future AI maintainers.

**Baseline status**
| Gate | Evidence |
|---|---|
| Integrated Windows build | PASS — GitHub Actions run 51676871680 |
| Local media + camera prototypes | PASS — completed Windows engineering tests |
| Integrated real-world broadcast | Initial pass — three viewers in sync, reported by operator |
| Overnight appliance endurance | PENDING — do not infer a completed test |
| Standalone V6.4 | Separate product; independent burn-in |

**The design shift:** The earlier Browser Share Tool accepted video and audio produced by a general-purpose browser's screen/tab recording API. The appliance owns the source browser, acquisition, timeline construction, encoder and handoff to the established distribution engine. It does not own or require a particular audience browser. This is a media-first appliance, not a universal replacement web browser.

A laptop running this package and a Wi-Fi router constitute the core system. A camera and microphone are optional source devices. With local media, internet service is not part of the distribution path.

**Preservation rule:** This record describes the exact build delivered on December 24. Do not amend historical pass/fail results when a future change lands. Add an evidence-backed revision or burn-in addendum. Do not modify the appliance or V6.4 package merely to update documentation.

Source baseline: 30a3f95cb64bb3ce13527b8bf52bd34ac2d9159f

Repository: Jim-dc95811/Browser-Share-Tool | branch: browser-appliance-integration

**Reader's guide:** 01–05 architecture and media path; 06–10 transport, synchronization, connected/offline operation and lifecycle; 11–14 build and test evidence; 15–18 design decisions, qualification and evidence index.

<!-- PAGE -->
# 01 | System architecture
## Own the source, preserve the audience contract

```
      Presenter source selection (explicit)
      Internet page | Local media | Camera/mic
                         |
               Dedicated CEF renderer
               BGRA pictures + stereo PCM
                         |
             Local timeline / bounded queues
                         |
             FFmpeg: VP8 + Opus, live WebM
                         |
          WebM ordering / decoder-safe indexing
                         |
            V6.4 RAM session + shared clock
                         |
             TCP 8834 | Private LAN router
                         |
        Laptop       Tablet        Phone
        Existing audience browsers (HTTP + MSE)
```

The native source browser is rendered off-screen; the presenter sees the same content in a scaled interactive preview. Navigation controls and the broadcaster are separate local UI. They are not part of the captured picture. The browser and broadcaster windows share one application lifecycle.

The LAN service is available before a source begins. It supplies the waiting lobby, QR destination, presentation clock and encoded stream to viewers. The engine encodes once per active source, then serves multiple independent connections from common rolling media history. No remote screen-control path is required or offered.

**Three independent synchronization problems**
- Source timing: assign pictures and audio samples to a common host-local timeline.
- Stream validity: emit a decoder-acceptable WebM initialization segment and ordered media blocks, with valid rejoin anchors.
- Audience agreement: establish a shared target media position, estimate server clock offset, and correct each viewer's playback locally.

These are distinct contracts. A healthy transport does not establish lip sync; a well-muxed stream does not establish agreement between screens. A room with several speakers can still have acoustic echo.

**Interfaces to keep stable:** native capture records → raw input streams → WebM segments → V6.4 session/index → HTTP viewer API → MSE playback. Changes belong behind these boundaries when possible. The integration is intended to constrain publisher variability without shifting that burden onto diverse receiver platforms.

<!-- PAGE -->
# 02 | Delivered package and identity
## The reproducible engineering baseline

```
Browser-Broadcast-Appliance-Windows-x64/
  Start Browser Broadcast Appliance.bat
  system/
    appliance.py, engine.py, camera_source.py, lan.py
    webm_mse.py
    receiver/     V6.4 server, clock, index, viewer, assets
    runtime/      Native CEF Windows application + resources
    python/       Bundled Python/Tk/Pillow runtime
    tools/        FFmpeg / ffprobe, associated notices
    ...           CEF credits, licenses, documentation
    runs/         Per-source engineering logs (created at run)
```

The single batch launcher is intentionally the only operator-facing entry point. The folder is a portable Windows engineering package, not a registered default browser or a signed installer. Extract it as a whole; the relative runtime paths matter. The package does not require the separately installed V6.3 or V6.4 broadcaster, installed Edge, Python or FFmpeg for normal operation.

| Build identity | Value |
|---|---|
| Build commit | 30a3f95cb64bb3ce13527b8bf52bd34ac2d9159f |
| Windows workflow run | 51676871680 |
| Build job | 159742465821 |
| Artifact ID | 17804344898 |
| ZIP size | 357,263,717 bytes |
| SHA-256 of ZIP | 9ff2b1175fe444914c7179f6c7919a2acb6eb0aa207364579d89ec3bf1d1739e |
| Artifact retention | 14 days; expires 2027-01-07 22:22:48 UTC |

Keep the original ZIP, checksum and exact build sources together. The GitHub CI artifact is temporary delivery infrastructure; it is not the permanent software archive. The operator can retain an independent copy alongside the pinned vendor inputs.

**Edition boundary.** Standalone Browser Share Tool V6.4 continues to operate with its selected conventional publishing browser (publisher 8823, audience 8824 by default). The appliance has its distinct native source and audience port 8834; it reuses the viewer-side code, not the ordinary browser publisher. Both products retain separate package identity. Connected and offline appliance deployments are operating profiles of the appliance edition, not additional software editions. Concurrent use on one machine is not a tested resource-capacity guarantee.

The native preview controls are deliberately small: Back, Forward, Reload, URL + Go & broadcast, filtered Open file, Camera/mic, Stop, ON AIR state. The broadcaster owns adapter selection, address/QR, File Lady waiting lobby, progress and shared resync. This separation reflects the operator's actual workflow rather than duplicating general-purpose browser features.

<!-- PAGE -->
# 03 | Media acquisition and presenter privacy
## The browser is the source, not the entire PC

CEF (Chromium Embedded Framework) supplies a complete web engine embedded in a purpose-built host. The windowless renderer's native paint callback supplies the content surface. Its audio callback supplies source PCM independently of the Windows speaker mix. The application handles pointer, keyboard and scroll interactions against scaled preview coordinates, then maps those inputs to the renderer. The preview refreshes approximately ten times per second; capture and encoded output have their own timing.

| Source | How it enters the same path |
|---|---|
| Web page | Explicit URL; renderer navigates a permitted HTTP/HTTPS location |
| Local file | Presenter selects a particular file; renderer opens it; no wholesale directory sharing |
| Camera / microphone | Explicit consent; dedicated local source page opens default devices; native render/audio callbacks |

The local file chooser screens candidate extensions: WebM, MP4, OGV, OGG, Opus, WAV, MP3, PNG, JPEG, GIF, WebP, BMP, SVG, HTML, TXT and PDF. Extension recognition is not a codec or document-rendering guarantee. H.264/AAC availability, protected media, PDFs, interactive web apps, authentication flows and popup-dependent sites require real qualification on the packaged engine. DRM is not bypassed.

**Presenter privacy is architectural, not a checkbox.** The acquisition path contains only the dedicated renderer's content. It has no desktop framebuffer capture, external browser tab capture or system-audio loopback. The presenter can use a normal browser separately (including its own audio) without selecting it as this broadcast source. The host's normal playback speaker output is not used for the appliance source audio; source PCM is delivered to the encoder. If a microphone is active, it can of course pick up sound acoustically.

**Why native callbacks:** an external browser's recording output and sharing indicator are outside the application owner's control. CEF provides direct access to pictures and source audio, so we can choose when/how to encode and keep the OS desktop outside the pipeline. This gains control over the publishing contract; it does not eliminate website changes, device driver issues, or the need for browser engine security releases.

CEF navigates within its permission policy; popups are rejected. The allowed camera permission is restricted to the dedicated camera page and follows user consent. No ordinary browser profiles are imported. Per-source temporary CEF profiles are cleaned up best-effort at shutdown; do not promise anonymity or guaranteed cache erasure after an abnormal process termination.

<!-- PAGE -->
# 04 | Native capture and common timeline
## Deterministic media pacing

The C++ CEF host (probe_win.cc, live_socket.h) runs a source session and transfers picture/audio/control records across loopback to the Python orchestrator. The local message stream carries timestamps and type/size information. A per-session nonce identifies the intended native producer. This is an internal process interface; not an audience endpoint.

| Quantity | Baseline |
|---|---|
| Render surface | 1280 × 720 BGRA, 4 bytes per pixel |
| Raw frame | 3,686,400 bytes |
| Output cadence | 30 frames/s (nominal) |
| Raw video equivalent | 110.6 MB/s at full-frame 30 fps; local only |
| Audio input | Stereo 44,100 samples/s, float32 |
| Samples per output tick | 1,470 frames per channel (11,760 bytes total) |
| Initial scheduler headroom | 1.2 s |
| Audio epoch discontinuity threshold | 25 ms |

The first paint defines the origin of the media timeline, paired with the orchestrator's monotonic time. The scheduler emits successive frames at origin plus initial headroom plus index/30 seconds. At each tick it selects the latest native picture whose timestamp belongs at or before the due media position. If no repaint arrived, it repeats the last valid picture. This preserves a fixed frame cadence even on static pages or irregular compositor updates.

Audio is not addressed by arbitrary host wall-clock times nor by multiplying callback counts by a guessed duration. At the start of an audio epoch, the first native packet establishes a relationship between device PTS and producer monotonic receipt time. Subsequent spans are positioned by sample count. On stream-start/stop or a large PTS discontinuity, a new epoch is anchored. Sample overlaps at epoch transitions or already-emitted intervals are trimmed. Missing portions are filled with silence; existing source samples are preserved. Pre-first-paint samples are outside the defined timeline and counted as dropped. This is a bounded alignment strategy, not a universal clock-drift compensation guarantee.

The scheduler independently feeds fixed-size video and PCM to FFmpeg via two local streams. Independent feeder workers avoid coupling pipe backpressure between tracks. Encoding is paced by the scheduler, not by reading a local file as quickly as possible. A local file therefore behaves as a live presentation, with the same audience contract as a web page or camera.

**Maintenance invariant:** a source timestamp jump must not silently drag the group clock, and a late/missing paint must not cause the audio timeline to stop. Preserve source samples and explicitly report queue/discontinuity failures.

<!-- PAGE -->
# 05 | Encoding, bounded queues and WebM validity
## One stable wire contract

The Python engine invokes the bundled FFmpeg encoder using separate raw BGRA and float32 stereo inputs. It generates a VP8 video track (yuv420p, realtime libvpx, target 2.5 Mbps, GOP 60 frames, no lag) and Opus audio (48 kHz encoded, target 128 kbps, 20 ms packets). The live WebM mux has a 1-second cluster time target. Actual compressed throughput depends on source content, and the retained stream is not a finalized seekable recording.

| Barrier | What the baseline does |
|---|---|
| Native callback backlog | Bounded native records; maximum 12 full frames and 256 records |
| Python pictures / PCM | 84-frame maximum; up to 4 seconds queued PCM |
| Encoder feeds | Bounded queues: 24 video items, 64 audio items |
| Scheduler late | Fail if maximum lateness reaches 1.5 seconds |
| Queued writes | Fail a stalled feed after the 3-second put timeout |
| Producer/encoder exit | Report error and release session resources |

At 720p, 84 raw frames alone can approach 310 MB decimal. Queue limits bound backlog, not total process memory. The application must not equate compressed stream size with source-pipeline RAM. This is why the overnight stability test should include memory and queue trends, not merely a still-playing screen.

**Why WebM required a dedicated adapter.** Initial Windows local playback showed "Waiting for shared clock" and a browser media parser or decoder error, despite a producer reporting bytes. Analysis found slight cross-track timestamp reversals in FFmpeg's live output. A Media Source Extensions (MSE) consumer can reject such a media segment. A clock tweak cannot fix malformed ordering.

webm_mse.py was introduced as an explicit format boundary. It buffers a complete cluster, stably orders its timestamped blocks while retaining per-track order and preserving block payloads. It emits bytes without re-encoding or inventing missing samples. The adapter records input/output byte totals, reordered cluster counts and measured cross-track reversals. The final indexing layer accepts initialization and identifies safe decoder rejoin anchors. Verify complete decoded media after any encoder/muxer update.

The parser expects an unknown-size live Segment with finite children (32 MiB element ceiling), rejects per-track timestamp regression, rejects CRC-protected clusters requiring reordering and validates full byte conservation. The adapter should not become an unlimited generic WebM repair utility: it is designed for the controlled native encoder output. The MSE parser and index must continue to agree about stream structure; failures must be observable. The earlier duration-less WebM issue was a separate source metadata problem, not this mux ordering problem.

<!-- PAGE -->
# 06 | RAM distribution and retained history
## Preserve the V6.4 receiver contract

The appliance imports the established receiver State, Session, Server and WebM index instead of creating a separate transport protocol. The encoder drain thread hands ordered WebM bytes directly to the in-process session with a monotonically increasing sequence number. There is no HTTP publisher at 8823 and no MediaRecorder on the appliance source. The receiver-side LAN server is started in viewer-only mode.

| Viewer-side limit | Default |
|---|---|
| Session history byte bound | 96 MiB |
| Session history time bound | 120 seconds |
| Chunk count bound | 4,096 |
| Shared presentation delay | 10 seconds |
| Idle session expiry | 300 seconds |
| Concurrent viewer TCP worker limit | 64 |
| Viewer heartbeat bookkeeping | Up to 256 entries; stale after 12 seconds |

The history is RAM bounded by the first applicable limit, not a permanent DVR. Retention rules preserve a viable decoder initialization/rejoin path; when a viewer falls too far behind it needs to rejoin from a retained anchor. The ten-second synchronized delay is a presentation policy, not the retained history size. A stopped stream may drain its buffered tail while the presenter returns to the waiting UI; session expiry frees inactive history. A replacement source initializes a new session, not a continuation of the old source's timestamps.

Viewer API contract (receiver/server.py, receiver/viewer.html):
- The lobby and viewer HTML/assets are served before, during and after a session as appropriate.
- /api/live exposes active-session state, /api/init supplies the initialization data, /api/read supplies sequenced media reads, and /api/presentation supplies shared clock/presentation information.
- Receiver HTML uses browser MSE and the negotiated VP8/Opus MIME type. It handles rejoin, byte sequence progress and decoder recovery, not screen capture.
- The viewer service does not accept the publisher's data/control writes. Local presenter controls operate the in-process state. QR addresses point to the selected LAN interface.

The published MB counter measures encoded media accepted into the shared session. It is not the sum of every audience transfer. The viewers count is a count of live heartbeat identities (browser pages/connections with expiring identities), not a cryptographically verified inventory of physical devices. The worker limit is not a public capacity rating. Keep these distinctions in dashboards and documentation.

<!-- PAGE -->
# 07 | Shared presentation clock
## Coordinated playback across independent receivers

The native broadcast sends one media timeline. A separate receiver GroupClock maintains the common intended media position using the host's monotonic clock. It does not require receivers to share the same OS clock. The server initially places the group near the latest retained media minus the configured delay, limited by the earliest available decoder anchor and startup buffering. It supplies a revision, media position, timing, running/holding state and interval limit.

During active publishing the group clock cannot proceed beyond the latest available media minus a 0.35-second safety margin. If data runs short or the retained start overtakes the current position, the clock holds or re-establishes the group position. A finished stream may consume its final retained tail. Resync All creates a new common position with a scheduled 2.5-second lead; it is not a command to rewind the physical source.

At the viewer, clock sampling estimates the relationship between server and local monotonic timing using request timing. The client evaluates the target position and available buffered range, rather than simply assigning its own offset from arrival time. It holds on stale clock data (3.5 seconds), seeks for large drift (over 0.65 s, or a smaller threshold when paused), and applies bounded playback-rate corrections (0.95–1.05) for smaller error. Within a 35 ms deadband it uses normal playback rate. It can rejoin when the current data no longer supports decoding.

| Measurement | Meaning |
|---|---|
| Group target vs viewer currentTime | Browser playback-timeline agreement |
| Lip movement vs sound event | Source audio/video alignment at a viewer |
| Sound from multiple loudspeakers | Acoustic arrival and hardware/OS latency |

No packet capture or currentTime measurement proves acoustic phase alignment. Real device audio output, network jitter and browser decoding each add independent effects. Headphones or one shared room audio system remain sensible when several screens are close together.

**Design decision:** Keep viewer synchronization distinct from source capture work. The appliance uses the same group clock and viewer contract that were proven in standalone V6.3/V6.4. This does not mean all possible browser/device combinations are qualified; it minimizes the surface changed during integration. A 10-second shared delay is an engineering policy chosen to favor stable group playback rather than interactive low latency. Do not promise a live conversational return channel.

<!-- PAGE -->
# 08 | Network operation and deployment
## A single visible host and audience network

The host's Windows network adapter is selected from discovered, assigned private IPv4 interfaces. The appliance binds the audience listener to that specific address, not to an audience device's address or all network adapters by default. Multiple candidates require an operator choice; loopback is an explicit this-computer-only mode. The address and QR are generated from the actual listening service. The network selection is fixed while a source is active.

Audience devices initiate ordinary TCP connections to the host. In an example with a router between two subnets, a viewer on the downstream subnet connects to the broadcaster's reachable address on the upstream LAN. Where the downstream router performs source NAT, the broadcaster sees the router's upstream address and different source ports, even though multiple devices originated those sessions. A true transparent layer-2 bridge need not rewrite IP addresses. A shared remote address alone is not evidence of a transparent bridge, nor a limit of one viewer.

The December 24 short capture supports the routed/NAT explanation: three separate TCP connections to the same audience listener came from a shared upstream address and distinct client ports. The concurrently displayed broadcaster count was three. This is client-initiated HTTP unicast; "broadcast" is the application purpose, not a claim of IP multicast or Ethernet broadcast.

Internet content needs an upstream internet route. For local files/camera and the audience data path, the router provides the local connectivity without a cloud relay. Name resolution is only needed for named destinations; direct LAN IPv4 URLs avoid DNS. Routing across subnets depends on configured gateway paths and firewall rules. Use only networks and media the presenter is authorized to share.

**Capacity estimate, not certification:** 2.5 Mbps video plus 0.128 Mbps audio targets approximately 2.628 Mbps of encoded payload per viewer. At 3, 10 and 30 viewers, simple unicast payload estimates are 7.884, 26.28 and 78.84 Mbps. TCP/HTTP overhead, retries, buffer refills, variable content bitrate and Wi-Fi airtime change actual demand. Encoder work does not multiply by audience size, but outbound delivery does. Measure on a real router with representative mixed clients.

The LAN service is HTTP, without authenticated or encrypted audience access. Treat the network as an explicit trust boundary, not a public web service. Do not expose the port to the internet; permit only the intended trusted private network. No claim of isolation from other people already authorized to join that LAN.

<!-- PAGE -->
# 09 | Connected and disconnected operations
## Two deployment profiles, one media pipeline

The project explicitly supports two intended classes of broadcaster. The distinction is an operational configuration and content-supply policy, not a second encoder, transport or audience player. Both use the same dedicated appliance, LAN router, QR join flow, VP8/Opus WebM stream and synchronized receiver contract.

| Connected broadcaster | Frozen offline broadcaster |
|---|---|
| Internet access is permitted to obtain web content. | Internet access is prohibited; the appliance operates on an isolated local network. |
| Web pages and local files can be selected as sources. | Delivered WebM files are the primary playback source. |
| Browser and dependencies are maintained through qualified releases. | Exact approved runtime, OS configuration and application build are retained as a frozen baseline. |
| WAN availability matters for internet sources, not for local delivery. | No WAN, cloud media relay, internet account or remote service is required for local playback and audience delivery. |
| Test web-source compatibility after engine changes. | Validate transferred media against the frozen engine before distributing it. |

**Offline content supply chain:** prepare authorized content on a separate system, deliver the WebM file through the approved offline transfer process, then open it with the appliance's filtered file chooser. The content file, not a live external service, becomes the input. The renderer plays it; the native timeline and encoder generate the ongoing distribution stream. The audience joins the same local QR address and synchronized playback session. Optional local camera/microphone use remains independent of internet access, if permitted in the deployment.

```
Internet source (connected) --+
                              +--> CEF --> encode --> LAN --> viewers
Delivered WebM (offline) -----+
```

**Frozen means qualified and controlled, not abandoned.** Archive the exact appliance ZIP, checksum, compatible host configuration, runtime dependencies, licenses, and a representative tested media set. Verify the origin and integrity of each delivered file; do not assume that an offline system is immune to malformed or untrusted content. If maintenance becomes necessary, prepare and qualify an offline update as a deliberate new baseline rather than reconnecting the frozen appliance to the internet. Keep network isolation and transfer policy under the operator's control.

**ADR-17 — Connected versus permanently offline deployment.** Accepted: one software architecture with two operating profiles; offline WebM delivery replaces live internet acquisition. Rejected: require continuous internet reachability or separate receiver technology. Benefit: preserve long-lived installations and controlled content distribution. Cost: media preparation, transfer and version management become explicit operator tasks. Qualification: perform a complete disconnected startup, WebM playback and three-viewer endurance test with WAN absent. Prior local-media tests support the design, but final integrated offline deployment qualification remains pending. No new connectivity mode or enforcement feature is claimed to have been implemented.

<!-- PAGE -->
# 10 | Operating lifecycle and failure handling
## From waiting lobby to completed session

1. Extract the delivered folder. Start the single batch launcher. The bundled Python GUI starts both presenter windows. CEF is started for a selected source, not attached to an existing ordinary browser.
2. Select the broadcaster's assigned LAN interface if multiple are detected. The audience URL and QR appear with File Lady. Viewers may join the lobby before a feed exists.
3. Select a source: Go & broadcast with a URL, filtered local file chooser or camera/mic with the consent prompt. The source renderer initializes, the first paint anchors the timeline, and the encoder starts. The local preview and ON AIR state show actual publication progress.
4. During a stream, the common RAM session is published to receivers. The broadcaster displays time, encoded MB and viewer heartbeat count. Resync All repositions the group timeline. Existing receiver browsers remain separate from presenter controls.
5. Stop requests orderly shutdown: stop source, stop camera tracks when used, end feeder queues, drain encoder, mark session finished and allow retained playback tail. The console returns to File Lady/QR; receivers eventually return to their waiting state. Switching creates a separate source session after the old stream finishes.
6. Closing either application window closes both and requests graceful cleanup. On failure, log the cause and release resources rather than continuing a broken stream. Native and encoder subprocesses may be terminated if graceful shutdown fails.

The visible browser is source-only. A selected source is broadcast as it loads; it is not an off-air editing or staging monitor. Address controls are outside the picture, but content within the webpage itself can reveal personal information. Explicit selection, trusted content, and camera/mic consent remain operator responsibilities.

**Diagnostic artifacts:** system/runs/<timestamp>/producer.log, encoder.log, and report.json. The report is finalized on completion or error; a live session may not have it yet. Logs report capture counts, queue peaks, scheduler lateness, session bytes, decoder anchors and adapter ordering. Normal mode does not save a complete media recording. In CI, a synthetic stream is captured temporarily for full decode validation. Preserve only diagnostics needed for engineering; inspect logs for sensitive paths or URLs before sharing.

**Operational limitation:** the prototype has straightforward controls rather than complete browser chrome. No arbitrary desktop sharing, no browser replacement, no source mixing/switcher with gapless cuts, no promised live audio monitoring through host speakers. High-DPI/small-screen layout, accessibility, failure notifications and all file-type usability are still qualification work.

<!-- PAGE -->
# 11 | Build and maintenance map
## Locate the right component before changing it

| File (relative to browser-lab/appliance-integration) | Responsibility |
|---|---|
| appliance.py | GUI, local lifecycle, preview, input mapping, QR, metrics |
| lan.py | Assigned interface discovery and bind checks |
| probe_win.cc / live_socket.h | CEF render/audio callbacks, input controls, lifecycle |
| camera_source.py | Dedicated permission-controlled camera source |
| engine.py | Native session, timeline, encoder feeders, report, in-process server |
| webm_mse.py | Controlled WebM cluster ordering and byte accounting |
| receiver/server.py | RAM session, bounded audience service, viewer endpoints |
| receiver/webm_index.py | Initialization and decoder rejoin anchors |
| receiver/sync_clock.py | Group presentation clock |
| receiver/viewer.html | MSE player, buffer/rejoin, group timing |
| receiver/join_qr.py | Local QR generation |
| CMakeLists.txt / build.ps1 | Native build and portable runtime assembly |
| test_engine.py / smoke.py / gui_smoke.py | Timing, decode, live interaction and GUI checks |

Build workflow: .github/workflows/windows-appliance-integration.yml. It stages a vendor CEF 158.0.7 / Chromium 158.0.8127.108 Windows64 binary distribution, verifies the vendor checksum and pinned SHA-256, extracts the compressed archive in two stages, builds Release x64 with Visual Studio 2022/CMake, and uses the CEF sandbox-enabled bootstrap and native DLL. The Windows 2022 CI runner provisions Python 3.12.10, Tk, Pillow 12.0.0, FFmpeg 9.1.0 and ffprobe. The actual runtime binaries and resources are staged, rather than relying on runner shims or installed programs. Edge/Playwright 1.62.0 are CI test tools, not presenter runtime dependencies.

Vendor archive: cef_binary_158.0.7+g8900448+chromium-158.0.8127.108_windows64.tar.bz2

Pinned archive SHA-256: 8053a019ecee15f7c0bb45bdd5d9a9b2176409fec18b47ce5679181f0ef92e53

**Maintenance policy:** Keep the CEF sandbox enabled. Keep the runtime-specific read/execute permissions necessary for sandbox operation; do not solve an installation problem by disabling the sandbox. Preserve vendor archives, hashes, licenses, source/redistribution requirements and CI build recipe. Update pinned versions deliberately and rebuild/retest the appliance for engine security updates; it does not inherit Edge's automatic update mechanism. Before public redistribution, audit license notices, corresponding-source obligations and all bundled dependencies. Engineering package delivery does not establish completed redistribution compliance.

<!-- PAGE -->
# 12 | Engineering chronology: discovery and recovery
## The failures that shaped the successful design

| Observation | Decision / result |
|---|---|
| V6.3 long-running conventional publisher stable | Preserve as a known-good baseline; isolate browser investigation |
| CEF Linux SDK archive ~676 MiB, expands >3 GiB | Explore native callback APIs, then use matching Windows x64 distribution for deployment |
| Native off-screen rendering and audio callbacks | Select explicit acquisition contract rather than adapting another browser's MediaRecorder |
| WinError 10049 before serving | Receiver address was entered as bind address; switch to assigned host-adapter discovery |
| queue.Full before useful output | Detect FFmpeg version-specific input queue option support; use native defaults on newer build |
| Viewer 0 MB, clock waiting, parser rejects | Correct native WebM cross-track block ordering, not receiver clock heuristics |
| KeyError: duration on recorded WebM | Probe packet timeline when duration metadata absent; do not mutate recording |
| Real file duration derived 93.322 s | Confirm format metadata may be incomplete even for playable input |
| Long local-media prototype: three in sync | Retain proven viewer contract through new acquisition path |
| Real camera/mic prototype success | Camera belongs as another source of the same pipeline, not a separate transport |
| V6.4 assembled and operating separately | Carry viewer/clock/index into appliance, retain conventional publisher edition |

The initial Windows engineering package relied on the user's V6.3 receiver folder, on separate port 8834, to prove one boundary at a time. Iteration established that raw native acquisition, encode, format adaptation and existing audience playback can coexist. Once that was proven, runtime and receiver assets were assembled into a single self-contained folder. This avoids introducing a dependency on a user's existing working V6.3 installation.

Recorded browser WebM sources may not include a duration header. The engineering local-file harness measured packet timeline duration rather than requiring the container duration field. The integrated appliance is live-source driven instead: it continues pacing the current renderer until Stop, including a static image or final frame; it does not automatically advance a playlist based on the source duration.

These were not interchangeable errors. Address binding failed before any audience service; queue saturation reflected an encoder feeding issue; parser rejection reflected the stream contract; missing duration reflected source metadata. Diagnose the first broken boundary, not every symptom by changing the player. Preserve the preceding successful test as a regression case.

<!-- PAGE -->
# 13 | Integrated Windows build sequence
## Release gates that prevented shipping a broken folder

| Baseline | Outcome |
|---|---|
| 6d24f79… / run 51675308760 | Native build failed: ambiguous WindowOpenDisposition name from multiple handler bases (C2385) |
| d5d25c1… / run 51675927531 | Native build and GUI/file/web smoke succeeded; simulated camera shutdown failed its cleanup gate |
| 30a3f95… / run 51676871680 | Native build, portable runtime, GUI and three complete media-path smoke tests passed |

The compile correction qualified CefLifeSpanHandler::WindowOpenDisposition explicitly. This was a C++ integration error, not a Chromium API defect. A successful compile alone did not qualify the package for delivery.

The second integration build logged simulated camera acquisition (423 paint callbacks and 878 PCM packets) but did not produce the required camera-stopped evidence. Its browser shutdown raised an unexpected socket-close error. The gate rejected the build and retained diagnostic logs instead of releasing the failed package.

The final correction explicitly stops camera and microphone media tracks through the authorized camera page before closing CEF; it allows a short delayed close for the callbacks to complete. Only the specific expected socket-close event following explicit stop is treated as shutdown, and audio stop/camera cleanup evidence remains required. It is not a blanket exception suppression. Helpers also launch without unwanted console popups. The final test verified three clean source starts/stops and complete WebM decoding.

| Final CI source | Duration | Published bytes | Paints | PCM packets |
|---|---:|---:|---:|---:|
| Web interaction (synthetic page) | 10.8 s | 278,810 | 3 | 0 |
| Local media (silent fixture) | 20 s | 6,323,054 | 596 | 0 |
| Simulated camera/mic | 20 s | 2,071,817 | 427 | 959 |

Adapter reordered clusters: web 12/12, file 159/166, camera 60/64; maximum observed reversal one timecode tick in each run. Input/output byte counts agreed. Max scheduler lateness: 29.33, 36.33 and 18.33 ms respectively. Decoder anchors: 2, 10 and 8. The camera report records 982,016 captured source samples, zero clipped samples, 26 peak queued frames, 439,280 peak queued PCM bytes; it records camera ready and stopped. Source callbacks at start/stop can include samples beyond emitted media duration, so sample count is not proof of exact clocks. CI also verified native web interaction, two synchronized Edge viewer pages including late join/resync (timeline agreement under 0.8 s test tolerance), bundled Python/Tk/Pillow, both UI windows, QR and lobby. Simulated camera is not a physical camera qualification of the final folder.

<!-- PAGE -->
# 14 | Field evidence and present limits
## Record of December 24 tests

| Prior Windows engineering test | Output duration | Published bytes | Peak scheduler late |
|---|---:|---:|---:|
| Local synthetic source, ordered path | 306.03 s | 97,861,777 | 87.74 ms |
| Duration-less recorded source | 98.83 s | 31,713,178 | 7.87 ms |
| Extended real local file | 2,653.27 s | 876,719,802 | 113.08 ms |
| Physical camera/mic beta | 132 s | 40,741,293 total | 3.25 ms |

Source: operator-supplied prior engineering reports, all marked passed. The long file's estimated source duration was 2,647.778 seconds (approximately 44 minutes). The operator reported three receivers remained in sync for the full roughly 45-minute test; the camera beta picture and sound were reported good. These were pre-integration acquisition trials, not evidence of final integrated camera UI or overnight stability. The camera beta report explicitly identified fake_camera=false.

**Integrated appliance, initial real field result.** At about 3m23s the broadcaster screenshot showed 67.1 MB published, three viewers and "Broadcasting • Synchronized." The dedicated browser displayed the selected web-video source and ON AIR. The operator reported three receivers playing in sync. This establishes initial functional field success of the delivered source/encode/distribution path; the overnight run was still pending at this revision. A later interim screenshot showed 37m18s, 741.6 MB and three viewers, with the synchronized publishing status; the operator reported the run was going great. This is a checkpoint, not the final endurance outcome.

Short appliance LAN capture: 16.142 seconds, 16,540 captured packets and 34,592,477 captured frame bytes. Of the captured packets, 7,087 involved TCP 8834. There were three separate audience connections sharing one router-facing client address. Estimated captured outbound TCP payloads were 7.723, 7.637 and 7.561 MB (~22.921 MB total, ~11.36 Mbps across the sample); no TCP resets or zero-window indications were observed. Host large-segment offload affects captured packet sizes (including 567 outbound zero IPv4 length fields), so these are capture-derived estimates, not wire-certified goodput or a sustained encoder rate. The trace does not measure lip sync or speaker timing.

Standalone V6.4 was also shown publishing 36m40s, 442.2 MB, upload queue 0.0 MB, prior to switching the operator's attention to the appliance. The operator described all three devices in sync. Keep its separate laptop burn-in in its own ToO/change record.

**Not yet claimed:** completed overnight endurance, final appliance camera on physical devices, all supported extensions, all websites, maximum receiver load, installer portability on clean Windows, or security/licensing audit completion.

<!-- PAGE -->
# 15 | Architecture decision register
## Product and capture decisions

Each decision includes the rejected assumption or alternative, rationale and maintenance cost. The intent is a traceable technical rationale, not a reconstruction of an engineer's private deliberations.

**ADR-01 — Dedicated publisher, open receiver.** Accepted: CEF-powered presenter and existing audience browsers. Rejected: force a custom app on every receiver or depend entirely on the user's default publisher. Benefit: control source output while minimizing adoption cost. Cost: own the embedded runtime's lifecycle and website compatibility. Evidence: three-viewer field start.

**ADR-02 — Keep standalone V6.4 separate.** Accepted: integrated package with no external publisher choice, plus independently maintained conventional edition. Avoid changes to the proven V6.3/6.4 environment. Cost: two product paths to regression-test; shared viewer module must retain contract compatibility. Evidence: separate 6.4 observation.

**ADR-03 — Native off-screen rendering, not desktop capture.** Accepted: source-surface BGRA only. Rejected: system desktop mirroring or adapting full-browser screen sharing. Benefit: presenter privacy, direct frame acquisition, no general browser share strip. Cost: CEF input/render integration and resource overhead. Evidence: interactive web smoke.

**ADR-04 — Native source PCM, not speaker loopback.** Accepted: renderer audio callback; explicit camera/mic source only. Benefit: decouple audience audio from unrelated host playback. Cost: audio epochs and sample alignment become our responsibility. Evidence: physical camera beta, source callback reports, final simulated camera test. Acoustic microphone pickup is outside isolation.

**ADR-05 — Common timeline.** Accepted: first paint origin, monotonic paced ticks, sample count audio positions, bounded headroom. Rejected: irregular callbacks as the entire output clock or independent wall-clock scheduling for two tracks. Benefit: predictable mux input. Cost: headroom, repeat frames, trim overlaps and monitor discontinuities. Evidence: long source run, decoder checks.

**ADR-06 — One software encoding path.** Accepted: VP8/Opus at 720p30. Rejected: per-device bespoke codecs or per-viewer transcoding. Benefit: predictable receiver contract; encode independently of viewer count. Cost: software CPU and content-dependent quality; Wi-Fi delivery still scales with viewers. Evidence: three source types.

**ADR-07 — Preserve present media, fill only missing intervals.** Accepted: explicit silence and repeated prior picture where no source data exists. Rejected: synthesizing replacement audio or dropping arbitrary queued samples to mask overload. Benefit: chronology is explicit. Cost: overflow/time failures are visible instead of hidden. Evidence: bounded queue, zero-clipped simulated camera report; long-term drift still needs testing.

**ADR-08 — File chooser filters candidates.** Accepted: show likely playable types and reject unsuitable extension inputs. Rejected: promise every file of that extension or expose the desktop. Benefit: easier use and privacy. Cost: verify actual codecs, document features and browser builds; maintain tested format matrix.

<!-- PAGE -->
# 16 | Architecture decision register
## Transport, reliability and delivery decisions

**ADR-09 — WebM format boundary.** Accepted: adapter for the known encoder's complete clusters, preserves payload and track order. Rejected: silence parser errors, alter synchronization to compensate, or transcode twice. Benefit: preserve existing viewer MSE compatibility. Cost: strict validation whenever mux inputs change. Evidence: repaired parser failure, order counters, full decode.

**ADR-10 — Reuse V6.4 viewer state and clock.** Accepted: direct in-process handoff to existing viewer server/index. Rejected: new transport and player at the same time as capture replacement. Benefit: isolate acquisition variables. Cost: retain existing MSE, polling and buffering constraints. Evidence: two-viewer CI and multi-device operator tests.

**ADR-11 — Group timeline, not per-client arrival clock.** Accepted: ten-second shared presentation policy, clock holds, drift correction and resync. Benefit: agreement across screens rather than minimum latency. Cost: deliberate delay and device-specific output timing. Evidence: browser-time checks and observed sync, not measured acoustic phase.

**ADR-12 — Bounded RAM rather than disk DVR.** Accepted: shared rolling retention, bounded queues and explicit failure. Benefit: lightweight ephemeral system. Cost: no arbitrary historical seeking; slow viewers rejoin. Evidence: RAM limits and report counters. Monitor memory and buffering in endurance.

**ADR-13 — Assigned LAN interface selection.** Accepted: discover host addresses, choose actual reachable LAN, create QR from listener. Rejected: asking for the audience IP or binding indiscriminately. Benefit: clear host/network boundary; coexistence on 8834. Cost: operator selects on multi-NIC systems, firewall/routing remain relevant. Evidence: WinError 10049 resolved; three remote connections.

**ADR-14 — Source lifecycle and explicit consent.** Accepted: one source session at a time, dedicated camera page and orderly media track stop. Rejected: all-site device permissions or treating every close error as success. Benefit: bounded device ownership and successful cleanup. Cost: source switches can interrupt briefly. Evidence: failed camera shutdown gate then pass after explicit release.

**ADR-15 — Portable bundled runtime.** Accepted: single launcher plus system tree, pinned CEF/Python/FFmpeg and licenses. Rejected: relying on installed browser/encoder changes or expecting the operator to manually assemble runtime pieces. Benefit: repeatable deployment. Cost: ~357 MB ZIP, security patch rebuild and license compliance. Evidence: Windows CI GUI/runtime gate.

**ADR-16 — Package only after regression gates.** Accepted: native compile, GUI startup, real player interaction, decode and source shutdown; retain failure diagnostics. Rejected: declaring "works" merely because a process produced bytes. Cost: CI time; hardware and long-duration checks still need operator evidence. Evidence: runs 51675308760, 51675927531, 51676871680.

<!-- PAGE -->
# 17 | Handoff rules and qualification plan
## Protect the validated baseline

Recreate failures with a known source and record the commit/hash. Isolate capture, timeline, mux/index, distribution or playback; make the smallest meaningful change and rerun prior successes. Stage a new package rather than modifying the working V6.4 or appliance in place.

| Next gate | Evidence needed |
|---|---|
| Overnight appliance burn-in | Elapsed time, final report/logs, actual viewers, interruptions, resync events and observed audio/video |
| Final integrated physical camera | Consent, real default camera/mic, speech lip sync, repeated stop/restart, handle release |
| Frozen offline deployment | WAN absent from startup through delivered-WebM playback, QR joins and three-viewer endurance; verify frozen build identity |
| Local source matrix | Recorded WebM without duration, silent video, audio-only, image, tested documents; actual format/codecs |
| Independent presenter usage | Play unrelated normal-browser video/audio during appliance broadcast, verify isolation by audience observation |
| Network recovery | Late join, disconnect/rejoin, intended routed/bridged topology; preserve private LAN trust boundary |
| Performance and long runs | Queue peaks, scheduler delays, CPU, private working set, RAM retention, encoder and TCP behavior |
| Clean Windows qualification | Launch from extracted folder without installed development tools; DPI and small-screen UI |
| Release readiness | Dependency pin/archive, verified licenses/source obligations, security updates, compatibility statements |

**Addendum template (do not pre-fill unobserved results)**
- Date/time and exact build ZIP SHA-256:
- Host OS/adapter/router, source category and playback duration:
- Viewer OS/browser/device count and network topology (anonymize as needed):
- Start/end evidence, any rejoin or resync, observed A/V sync:
- Total media bytes, max lateness, peak frames/PCM, errors, order statistics, final status:
- CPU/RAM/network samples and any measured source/receiver timing:
- Gate PASS / FAIL / INCONCLUSIVE, limitations and next action:
- Evidence paths and any additional diagnostic attachments:

An endurance pass applies to the tested host, source and audience only. Mark inconclusive if logs or playback observations are missing. Keep prototype and integrated-build results separate. Product claims must be evidence-based; scale, accessibility, internet source and security coverage require independent qualification for this free LAN appliance.

<!-- PAGE -->
# 18 | Evidence and reproducibility index
## Immutable links and source provenance

**Source code baseline** — commit 30a3f95cb64bb3ce13527b8bf52bd34ac2d9159f, browser-appliance-integration. All file references in this record are relative to browser-lab/appliance-integration unless specified. Use the commit rather than a moving branch when investigating this ZIP.

https://github.com/Jim-dc95811/Browser-Share-Tool/tree/30a3f95cb64bb3ce13527b8bf52bd34ac2d9159f/browser-lab/appliance-integration

**Windows CI evidence**
- Compile gate (failed): https://github.com/Jim-dc95811/Browser-Share-Tool/actions/runs/51675308760
- Cleanup gate (failed): https://github.com/Jim-dc95811/Browser-Share-Tool/actions/runs/51675927531
- Final build (passed): https://github.com/Jim-dc95811/Browser-Share-Tool/actions/runs/51676871680
- Final archive: https://github.com/Jim-dc95811/Browser-Share-Tool/actions/runs/51676871680/artifacts/17804344898 (temporary; archive independently)

**Project evidence used**
- Integrated source inspection: engine.py, appliance.py, lan.py, camera_source.py, native CEF host, WebM adapter, receiver server/index/clock/viewer, build and smoke test scripts at the baseline.
- Prior engineering reports: report.json and report(1) through report(4).json from the operator; producer and encoder logs. Prior report(3) is extended real media; report(4) is physical camera/microphone beta. These are developmental evidence, not final package certification.
- Operator-provided December 24 screenshots and narrative: V6.4 start and 36m40s run, integrated console at 3m23s and dedicated browser ON AIR, three receivers observed in sync.
- Operator-provided appliance.pcapng: short capture used for transport/topology observations and aggregate payload estimates. Raw captures, personal network addresses, local file paths and screenshots are not included in the repository record.
- Earlier reference: Browser Share Tool V6.4 Theory of Operation and Media First Theory and Technical Reference; the integrated architecture supplements, not silently replaces, these edition-specific documents.

**Upstream dependencies:** pinned CEF automated builds, Chromium, Python, Tcl/Tk, Pillow, FFmpeg/libvpx/libopus, included license and credit materials. https://cef-builds.spotifycdn.com/index.html

Revision 1.0 recorded the integrated build, 16 decisions and qualification plan. Revision 1.1 adds the connected/disconnected operating profiles and ADR-17, an offline qualification gate and the interim endurance checkpoint; it retains the same December 24, 2026 software baseline. This document is a source- and evidence-based record dated December 24, 2026. It does not confer distribution rights, certify every device or website, claim acoustic simultaneity or establish final endurance. Update the addendum after the overnight evidence is available. Keep the delivered archive intact.

**End of baseline record.**
