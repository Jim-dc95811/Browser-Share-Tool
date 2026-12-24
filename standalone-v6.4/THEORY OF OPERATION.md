# Browser Share Tool V6.4 — Theory of Operation

## V6.4: media to audience

Authorized browser content (local files, web pages or Camera Viewer) → selected browser tab picture and audio → installed browser MediaRecorder (WebM VP8/VP9 + Opus) → localhost publisher service (8823) → bounded RAM history and keyframe/timestamp index → read-only LAN viewer service (8824) → each receiver’s browser MediaSource decoder and shared clock.

The router supplies the IP network, not the media transcoding or clock. Audience browsers initiate their own TCP/HTTP connections to the publisher IP and viewer port. Where a downstream router performs source NAT, the broadcaster may see several distinct TCP connections from the router's upstream address rather than individual downstream device addresses. A transparent Layer 2 bridge alone does not rewrite client IPs. The viewer address always identifies the broadcasting PC interface, not a receiver. A single media encode is shared, but viewer transfers are individual HTTP unicast sessions, so outbound bandwidth grows with receivers. A WAN/Internet connection is unnecessary for local files or camera sources.

V6.4 changes the initial mode to synchronized and promotes Camera Viewer to a button. A tab-focused capture request excludes monitor surfaces where supported; an explicitly reported monitor surface is rejected before a stream starts. Browser-supplied consent dialogs and indicators remain in place. The standalone edition still delegates media acquisition and encoding to the installed browser; the separate appliance project owns its capture engine.

## Inherited V6.3 features
The V6.2 transport core, shared clock, QR generator and browser launcher modules are unchanged byte for byte. The publisher requires VP8/Opus or VP9/Opus capture and rejects missing audio before starting an HTTP session. The receiver uses native volume/mute; blocked audible autoplay presents a gesture prompt instead of silently enabling mute. The viewer status panel overlays the picture without resizing it. While a decoded picture exists, routine buffer and clock holds show recovery information in this panel instead of obscuring the picture. The underlying pause/resume logic is unchanged; full MSE resets can clear the frame.

GET /camera is a fixed publisher-only HTML resource, with camera and microphone permission policy restricted to self and hashed inline JavaScript CSP. Other pages explicitly deny camera/mic access. Camera Viewer uses local getUserMedia, device selectors and a preview element with audio; explicit user activation, browser permissions and stop/pagehide cleanup are required. The camera stream is not uploaded by this page: the normal tab capture publisher records it. Do not confuse that with direct IP-camera support. Local monitor audio requires headphones or system speaker mute to avoid feedback. Actual camera and microphone capability depends on the installed browser, device drivers, and permission settings.

The following is the retained V6.2 clock and transport design.

## Architectural invariant
The publisher still sends the original MediaRecorder chunks. The default rolling server history is bounded by 120 seconds, 96 MiB and 4,096 chunks; the 10-second presentation delay is separate from storage retention. V6.1 validation, retry acknowledgement, byte-offset reads, rolling retention and keyframe rejoin remain. There is no new video encoder, remuxer, disk spool, music mixing, clock packet service, third-party runtime module, or relay thread per viewer beyond the inherited HTTP service.

## Shared media clock
The incremental WebM parser reads Info TimestampScale (default 1 ms), Cluster Timestamp and signed block-relative timestamp. It observes audio/video time but saves no extracted media. A bounded timestamp anchor deque is kept parallel to the inherited random-access byte anchor deque. It is evicted with the byte history and rolled back on a rejected chunk.

The server holds a single GroupClock for the session; the default is synchronized mode; optional independent mode does not use it. The publisher chooses mode and common delay (5/10/20). The server sets a monotonic launch time and a shared media position. When a group clock is first requested, it begins from available history with startup headroom; explicit resync schedules a common position about 2.5 seconds ahead in server time. New arrivals receive a keyframe near/before that target so their browser has a decoder-safe start. Playback target advances with the server's monotonic clock (not client Date.now), capped by accepted media. A stalled source pauses the clock and resumes after rebuilding headroom; the finished tail drains. If the earliest retained anchor overtakes the target, the clock resets on retained media rather than seeking unavailable data.

Each receiver measures approximate server time with request round-trip midpoint and low-RTT smoothing, polls about twice per second in group mode, and estimates target by advancing from the returned reference to local monotonic now. When a buffered target is available, large drift (>650 ms) seeks; smaller drift uses a bounded rate of 0.95–1.05; a small deadband (35 ms) returns to 1x. Stale clock data (>3.5 seconds) holds playback. The server does not need to know each receiver's exact position and does not force synchronization of audio-device hardware. The displayed drift is an estimate versus the common media timeline, not speaker-to-speaker measurement. Under high contention, a viewer may need to rebuffer, and a common restart may not be simultaneous. The server never pauses/restarts the encoder for group resync.

The same original 5/10/20-second independent buffering remains selectable. A group revision or mode/delay change reinitializes receiver MSE from a safe retained anchor. Group Resync All applies to active group viewers; it may rebuffer briefly and skip or repeat some material. It is intentionally explicit rather than automatically forcing a discontinuity on every small difference. User volume and browser autoplay constraints remain local.

## Inherited V6.2 HTTP surface
- GET /api/live?delay=10&viewer=<32 lowercase hex chars>: existing API with optional bounded viewer heartbeat and mode/delay/sync metadata. The live value can still be null. A viewer token is randomly generated per page; it is not an identity or security credential. Heartbeat state expires after 12 seconds, maximum 256.
- GET /api/presentation: state, group clock and recent viewer count. Readable from either side.
- POST /api/presentation: JSON exactly { "mode":"independent"|"synchronized", "delay":5|10|20, "resync":true|false }. Local publisher listener only; remote viewer POST remains rejected. Mode/resync state exists in RAM only. 
- GET /api/qr?ip=<local IPv4>: publisher-only QR image; accepts only a currently advertised local IPv4 address. Generates fixed-size QR locally, not a general URL relay.
- GET /filing-lady.webp: fixed bundled waiting image, display-only. No arbitrary filesystem serving.
- GET /api/info (publisher): existing IP and viewer port with added presentation state.

The additional fields do not alter byte stream semantics. Original protocol/hardening tests retained. CSS and script policies remain generated per page. LAN listener must be firewalled; these controls do not add authentication, encryption or a certified isolation boundary. The existing V6.1 idle-expiry and connection limits are unchanged.

## Runtime units
server.py: two bounded HTTP listeners and session controls.
webm_index.py: byte-preserving WebM indexing and media timestamp metadata.
sync_clock.py: shared monotonic playback reference.
join_qr.py: compact fixed QR (version 3-L, byte mode, mask 0), stdlib PNG encoder.
browser_launch.py: installed-browser lookup and process launch, no downloads.
recorder.html / viewer.html: browser capture, playback and controls.
camera.html: local camera/mic preview and device controls.
filing-lady.webp: small local graphic; the viewer uses CSS motion, not GIF or another video codec.
Start Recorder.bat: Python check and browser choice.

See the included regression tests and TEST RESULTS.txt. V6.3 passed extended field operation; new V6.4 hardware burn-in remains a separate verification step. True acoustic synchronization and sustained group scalability are not guaranteed by software clock measurements.
