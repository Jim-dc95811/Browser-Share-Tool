# Browser Share Tool — independent browser research branch

**Status:** research / proof of concept, not a released publisher.
**Scope:** one presenter, one embedded browser source, one continuous audio/video output.

This directory deliberately has no dependency on the production Python server, its
viewer, or its transport. The Git branch is named `browser`; production stays on
`main`. Do not merge or ship the experiments with V6.4. Integration is a later
decision based on evidence, not a prerequisite for the experiments.

## The question

Can we make a broadcast appliance that uses a browser as a signal source, rather
than using a full browser as a recording appliance? The target is simple, reliable
operation with an explicitly selected set of functions, not another general-purpose
browser. Removing menus is not the same as removing engine dependencies or making
a browser secure; retain sandboxing, consent, accessibility, and supported security
updates.

Candidate target: 1280×720 / 30 fps, VP8 video, 48 kHz stereo Opus, streaming WebM,
with a roughly two-second maximum keyframe interval and bounded queues. These
are initial assumptions that match the existing product's common preset; they
are not requirements for every future use.

## Read this first: published precedents

| Reference | What we learn | Tradeoff |
|---|---|---|
| [CEF starter project](https://github.com/chromiumembedded/cef-project), [CEF tutorial](https://chromiumembedded.github.io/cef/tutorial), [general usage](https://github.com/chromiumembedded/cef/blob/master/docs/general_usage.md) | A prebuilt Chromium engine and a small native host; examples for minimal and off-screen rendering. No full Chromium build needed. | Native toolchain, sizable runtime and explicit security maintenance. |
| [OBS Browser](https://github.com/obsproject/obs-browser/blob/master/browser-client.cpp), [browser-client.hpp](https://github.com/obsproject/obs-browser/blob/master/browser-client.hpp) | Real production code using CEF render callbacks and timestamped PCM audio callbacks; study the interfaces rather than copying the OBS UI or program. | OBS is a full production system, much larger than this task. |
| [CEF audio handler reference](https://cef-builds.spotifycdn.com/docs/126.0/classCefAudioHandler.html) | Audio callback returns raw floating-point PCM, frame count and an epoch-based presentation timestamp. Compare with the API docs of the SDK version actually selected. | Audio timestamps and visual repaint timing must not simply be assumed to share a clock. |
| [gstcefsrc](https://github.com/centricular/gstcefsrc), [reported mux/timing stall](https://github.com/centricular/gstcefsrc/issues/59) | Existing off-screen browser capture and audio/video encoding pipelines; validates the decomposition. | Linux examples depend on tooling; documented pipeline stalls are a reason to test, not an assurance of current reliability. |
| [Electron session API](https://www.electronjs.org/docs/latest/api/session#sessetdisplaymediarequesthandlerhandler-opts), [security guide](https://www.electronjs.org/docs/latest/tutorial/security) | An embedded browser can provide both tracks from its own chosen WebContents using documented interfaces. A useful comparison if native capture is too complex. | MediaRecorder is still a browser-controlled output mechanism. Audit permissions and isolate remote content. |
| [puppeteer-stream](https://github.com/samuelscheit/puppeteer-stream) | Full Chromium can already produce combined audio/video WebM streams through MediaRecorder in a controlled environment. | Dependency on browser extension and encoder behavior; not the independence we seek. Keep as research reference, not as a route around user consent. |
| [GStreamer WebM muxer](https://gstreamer.freedesktop.org/documentation/matroska/webmmux.html), [FFmpeg formats](https://ffmpeg.org/ffmpeg-formats.html) | Mature independent WebM muxers can accept VP8 and Opus. Use existing codec/format implementation instead of reimplementing it. | Validate actual emitted cluster, timestamps, codec delay, and decoder random-access behavior. |

## Leading hypothesis

Test a small CEF host for raw source output and an independent existing encoder/muxer.
As a control case, test an embedded host using browser-provided MediaStream and
MediaRecorder, if needed. Do not decide the winner from architecture elegance
alone. The smaller *maintainable and measured* solution wins.

```text
CEF content renderer
    ├─ latest complete video image + capture time
    └─ timestamped PCM blocks
          ↓
appliance media timeline + bounded buffering
          ↓
existing VP8 + Opus encoders / WebM muxer
          ↓
local pipe or file sink (only)
```

The potentially useful simplification is a fixed media-output cadence, independent
of browser repaint cadence. A static page keeps its last completed frame; a silent
or disconnected source has a timed silent audio track. Active audio must retain
its actual timing and must not be replaced or reconstructed. Use a visible
waiting/error state on source loss rather than silently showing stale content.

### Clock rules to validate, not assumptions

- Establish a monotonic session time origin. Record the mapping to source
  presentation timestamps. CEF PCM presentation timestamps may use a different
  clock domain; use an explicit mapping and investigate clock jumps.
- Schedule video with an integer frame counter; audio with sample counts; compute
  timestamps rationally from those counts rather than adding rounded milliseconds.
- A static source frame can be reused by the scheduler; do not queue every paint
  notification. Paint arrival time alone is not a trustworthy media PTS.
- Preserve a bounded audio buffer; detect underruns, overruns and clock-rate
  mismatch. Measure whether resampling or video frame selection is needed.
- Do not hide drift by simply relabeling timestamps. Align visual and acoustic
  markers from an authorized test clip and verify the final presentation.
- When dimensions/codecs change or the renderer fails, signal a defined session
  boundary rather than splicing incompatible bitstreams.
- If the stand-alone FFmpeg process is used with separate raw inputs, explicitly
  define how source timing survives across IPC. A raw pipe carries samples/pixels,
  not source timestamps. A library-based muxer or timestamp-bearing IPC may be
  required. Avoid choosing a more complex design until this is measured.

## Experiments and exit gates

| Phase | Goal | Pass criterion |
|---|---|---|
| 0 — independent encoder | Synthetic 720p30 visual pattern, still interval, then motion; silent audio. Write live-format WebM to a local pipe. | One VP8 and one Opus track; complete decode; monotonic packet times; frame count; contiguous silent audio; interval between keyframes at most 2.05 s; less than 50 ms difference between coded track ends for the finite probe. |
| 1 — actual browser callbacks | Compile upstream CEF minimal sample with the selected SDK; use the local visual fixture; explicitly enable capture inside the lab. Inspect on-paint cadence and PCM callbacks, including silence and browser navigation. | Verified pages render with sandbox enabled; collect logs of callback timestamps, frame dimensions and sample counts; use an authorized audiovisual test file for active audio. |
| 2 — independent signal path | Feed actual browser callbacks into the chosen encoder/muxer. No audience, no network. | Reproduce Phase 0 results with a rendered local page; measure audiovisual marker offset/drift, correct source silence/still behavior, and bounded memory under load. |
| 3 — browser appliance | Introduce only address/file selection, source preview, explicit Start/Stop with visible source/active capture status, plus reliable failure recovery. | 5 min, 1 h, 12 h, 24 h local tests; measured A/V offset and CPU/RAM; controlled source changes; codec and browser security-update regression. |
| 4 — comparison and interface contract | Validate WebM initialization, tracks, cluster boundaries and random-access points against the expected consumer contract. | No integration changes until independently verified; compare to V6.3/V6.4 under identical conditions, including real viewer device/browser compatibility. |
| 5 — optional integration | If the independent appliance earns its place, decide how to connect it to the existing distribution layer. | Preserve the original lightweight product and maintain a fallback; no release until compatibility testing is complete. |

Track benchmarks: installer/runtime size; host CPU/GPU/RSS; first usable encoded
media; per-track packet timing and A/V marker offset; keyframes; output byte rate
during motion and silence; max queue depth; source interruptions; repeated source
switches; clean stop; restart and recovery. A successful finite output is not
proof of perpetual operation, frame-perfect playback, or an audio clock lock.

### Security and product boundaries

Start with a local offline fixture and user-authorized files. No remote control,
general browser automation, permission bypasses, shell bridges, unrestricted
debugging ports, camera or microphone access without permission, or hidden
capture of other applications. Keep the CEF sandbox on; prefer supported stable
releases, separate untrusted web content from host operations, and verify
dependencies and their distribution requirements. Capture is initiated by the
presenter and its active state and stop control remain visible.

## Phase 0: first working lab instrument

Run from this directory on a computer with Python 3, FFmpeg and FFprobe on PATH
and FFmpeg configured with libvpx and libopus:

```sh
python encoder_probe.py --seconds 15
```

The probe is local only, creates a unique run directory, and paces the encoder in
real time. The duration must be divisible by three (6–600 seconds). It generates
a test pattern, a flat still image, and another moving test pattern. The audio
is deliberate silence, not captured speech or music. Output is a local WebM file,
an encoder log and a JSON packet/decoder report. The probe stops on encode error,
timeout or byte-limit breach; it does not overwrite prior runs.

The stored tests in `evidence/` are short baseline measurements. The track-end
difference is **not** a lip-sync measurement; no real browser, LAN server,
microphone, camera, actual presentation or viewer is involved. Pipe reads are not
WebM cluster boundaries. Wall time and observed pipe-read gap depend on the
test machine and buffering; they do not represent viewer latency.

## Next dependency

For Phase 1 use the official [CEF automated builds](https://cef-builds.spotifycdn.com/index.html)
and the [CEF sample project](https://github.com/chromiumembedded/cef-project).
Choose the CEF version pinned by a verified sample-project revision, record the
archive digest and exact API version, and select the standard distribution for
the build platform (Linux x64 for the research workspace; Windows x64 for the
eventual presenter). Use CMake 3.21+ and the appropriate supported compiler per
the upstream README. Do not commit SDK binaries or generated recordings to this
repository. Check redistribution/license requirements before packaging.

Current research environment: Linux x64, Python, Node, GCC/G++, FFmpeg and
FFprobe available. The Chromium launcher points to an absent executable. A
user-supplied CEF 158.0.7 Linux x64 development-source subset has now been
inspected. The standard runtime binaries/resources and CMake are still absent.
Phase 0 runs without any browser dependency.

**Phase 1A — 2026-12-23:** the [native callback probe](cef_probe/README.md)
compiled to an x86-64 object using the supplied exact CEF headers. See the
[compile evidence](evidence/phase1a-compile.json). We have not linked or run it;
no raw browser picture or audio has been measured. The first native probe uses
its own embedded motion/still fixture and an optional explicitly selected local
WebM. `source_fixture.html` remains available for later browser tests.

## Phase 1B: hosted native build and callback check

The branch-only [CEF native lab workflow](../.github/workflows/cef-native-lab.yml)
uses a short-lived Ubuntu 24.04 GitHub-hosted runner. It fetches the exact
CEF 158 standard distribution from the official CEF host, checks the vendor
SHA-1 integrity sidecar over HTTPS and logs a SHA-256 for future independent
comparison. No production source is changed. The runtime uses the verified
CEF sandbox helper in the disposable runner; the browser runs as a non-root
user. No flags disable sandboxing or relax autoplay policy.

The first [run](https://github.com/Jim-dc95811/Browser-Share-Tool/actions/runs/51489229271)
completed on December 23, 2026. The vendor checksum, CMake configuration,
full native link and first render callback gate **passed**. The native CEF
process reported 360 paints at 1280×720, 158 changed sparse signatures and a
4.092-second longest repaint gap during its motion/still/motion fixture.
The second gate rendered 363 frames but reported no PCM callbacks and one
main-frame load error. The CI log confirms a missing default ALSA sound device;
that is the leading audio failure hypothesis, not a proven sole cause.
See [run 1 observations](evidence/phase1b-run1.json).

[Run 2](https://github.com/Jim-dc95811/Browser-Share-Tool/actions/runs/51490411034)
adds an isolated PulseAudio virtual sink and an ALSA default-output preflight
for the hosted runner's media test. The native probe and sandbox are unchanged.
The locally generated 12-second VP8/Opus test file has a silent audio track;
this can establish PCM-delivery behavior, not audible speech fidelity or measured
lip synchronization.

For the eventual Windows build, CEF's [sandbox setup notes](https://github.com/chromiumembedded/cef/blob/master/docs/sandbox_setup.md)
describe the modern Windows bootstrap/client DLL arrangement (M138 and newer).
Use the supported bootstrap and matching Windows SDK rather than assuming the
Linux executable or old Windows standalone sample is sufficient. Do not remove
the sandbox or normal browser permission controls to simplify packaging.

Update: run 2 completed. Its virtual sound-device preflight and native render
probe passed, while the fully silent media source again produced no PCM
callbacks. See [run 2 observations](evidence/phase1b-run2.json). CEF's supplied
`audio_output_unittest.cc` uses real audio content, and [CEF issue #3319](https://github.com/chromiumembedded/cef/issues/3319)
discusses capture starting on an audible state transition. Audibility is now a
hypothesis to test, not an established explanation for this SDK.

[Run 3](https://github.com/Jim-dc95811/Browser-Share-Tool/actions/runs/51492677428)
uses the same native code and virtual audio setup with an original nonmusical
sound effect generated for this diagnostic. The checked-in base64 fixture is
an Opus encoding of the level-adjusted six-second original audio, not an outside
recording or the private generation state. The locally prepared 12-second
WebM fixture measured -35.4 dBFS mean and -11.1 dBFS peak on the decoded audio.
Run 3 is in progress; no nonzero PCM has yet been captured from CEF.

## Independent timing model (preliminary Phase 2 groundwork)

[`timeline_model.py`](timeline_model.py) and [`test_timeline_model.py`](test_timeline_model.py)
provide a pure timing reference while Phase 1 runtime tests proceed. Run
`python -m unittest -v test_timeline_model` inside `browser-lab/`. Nine tests
passed locally, including exact integer-frame deadlines and sample counts at a
48-hour boundary (5,184,000 frames at 30 fps, 8,294,400,000 sample frames at
48 kHz), a fractional frame rate, a five-second still interval, explicit source
loss/recovery, no future-image use, audio PTS quantization and discontinuity
reporting. This is mathematical simulation, not a 48-hour CEF run or A/V sync
measurement. Actual timestamp correlation, real-time queues, encoding and
playback verification are still outstanding. The observer never repairs or
synthesizes missing audio.

**Nothing here changes the V6.4 production release.**
