# Phase 1A — native CEF callback probe

**Status (2026-12-23): source compiled to a Linux x86-64 relocatable object with
GCC 14.2 against the exact supplied CEF 158 headers. Not linked, not executed.**

## What the supplied archive established

The development-source subset includes headers, CMake configuration, wrapper
sources and the official examples. Its `include/cef_version.h` identifies:
`158.0.7+g8900448+chromium-158.0.8127.108`.

The relevant interfaces in this exact SDK are:

- `include/cef_render_handler.h`: `OnPaint` receives a complete BGRA pixel
  buffer and dirty rectangles. The callbacks occur on repaint, not on a
  guaranteed constant-rate output clock. The view can remain unchanged.
- `include/cef_audio_handler.h`: `OnAudioStreamPacket` receives planar
  floating-point PCM, sample-frame count, and a presentation timestamp in
  milliseconds since Unix epoch. `OnAudioStreamStarted` supplies the actual
  sampling parameters. CEF mutes its normal playback during capture; speaker
  monitoring would be our responsibility.
- `include/internal/cef_linux.h`: `SetAsWindowless` selects Alloy runtime
  style, the style supported by this audio handler.

These are independent of MediaRecorder. The API provides the information,
not a promise of drift-free timing; picture repaint arrival time is not the
same thing as a video presentation timestamp.

## Prototype

`probe.cc` starts an off-screen CEF browser with a requested 1280×720 view
and maximum 30 fps windowless frame rate, loads an embedded visual fixture,
and requests shutdown after 18 seconds. It reports frame dimensions,
paint count, changed sparse pixel signatures, longest paint gap, audio
sample parameters/count/peak, timestamp step deviations and reversals.
It logs no microphone, camera, or other application's content.

The embedded fixture moves for five seconds, holds still for five seconds,
then moves again. There is no audio in this fixture. A separate opt-in
local WebM mode requests playback of a user-selected existing file;
no autoplay restrictions are bypassed. Successful unmuted playback is
**unverified**. The probe reports a failed audio gate if no packet arrives
in that mode. Nothing is encoded, retained, broadcast, or served.
The sparse pixel signature is not a lossless frame copy or a synchronization
measurement. The reported audio epoch PTS is not compared directly to the
monotonic paint arrival clock.

## Reproduce the source check

From this directory, using the extracted development-source subset:

```sh
g++ -std=c++20 -Wall -Werror -Wno-missing-field-initializers \
    -Wno-unused-parameter -Wno-deprecated-declarations -Wsign-compare \
    -fno-exceptions -fno-rtti -fPIC -pthread -O2 \
    -I"/path/to/CEF_158_Development_Source" -c probe.cc -o probe.o
```

This produces an ELF relocatable object, not an executable. No CEF binary
or upstream SDK file is committed here.

## Next build gate (instructions prepared; not tested here)

Use a trusted complete matching Linux x64 CEF binary SDK, including
`Release/` and `Resources/`, CMake 3.21+, the native compiler and the CEF
runtime's OS dependencies. Verify the official package provenance and
checksum. The supplied development-source ZIP is not a full binary SDK.

```sh
cmake -S . -B out -DCMAKE_BUILD_TYPE=Release -DCEF_ROOT="/path/to/complete/cef-sdk"
cmake --build out --parallel 2
```

Run on a compatible regular-user Linux desktop/test machine with the
official CEF sandbox configuration. Do not disable sandboxing to get a
passing test. The CMake project deliberately does not change permissions
or ownership on any binary. The SDK may require a supported compositor
or virtual display even though the probe itself has no visible window.

```sh
./out/Release/bst_cef_probe
./out/Release/bst_cef_probe --media="/absolute/path/to/authorized-test.webm"
```

The visual sample must produce changing frames at the expected dimensions.
The optional file test must produce actual PCM as well as pictures.
Investigate any failures before proceeding. Run with a supported CEF build
and OS, and establish reliable process cleanup before unattended tests.

## After the callbacks work

1. Measure raw video and audio across motion, still frames, silence and
   actual media timeline transitions. Map both to a monotonic session clock.
2. Maintain the last good video frame and pace a controlled output timeline;
   preserve actual captured audio timestamps and account for gaps/real silence.
3. Connect the independent VP8/Opus/WebM encoder and verify decoded output
   using a user-authorized audiovisual synchronization fixture.
4. Repeat across long runs and source changes. Only then evaluate joining
   to the existing LAN publisher; no new features or server changes in V6.4.

The tiny application and a full Chromium runtime are different things.
A successful probe does not make the runtime small, prove Windows support,
or remove the need for Chromium security updates.
