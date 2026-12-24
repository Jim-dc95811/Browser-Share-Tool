# Phase 2A: native capture into the independent WebM encoder

This is an offline, bounded integration experiment on the `browser` branch.
The production V6.x package, server and receiver are not modified.

The previously qualified probe is still run against the visual and audible
fixtures. A separate run explicitly selects a newly generated *visual*
marker fixture using the existing original nonmusical Opus diagnostic audio.
The native probe records only raw BGRA paint bytes and actual PCM callback
bytes, plus receipt timestamps on the same monotonic clock and the CEF audio
PTS. It creates a new private capture directory; there is no network listener,
microphone access, arbitrary URL or automatic capture of other apps.

The offline conversion selects the newest observed paint at each 30 fps
deadline. It estimates the audio stream anchor from the median difference
between packet receipt time and relative PTS. This is a measurement-based
estimate, **not a claim that CEF's PTS shares the video clock epoch**. It
rejects a stream change, PCM timestamp discontinuity, invalid dimensions,
truncated data or unexpected size. The PCM bytes are unmodified; silence is
added only outside the captured audio interval, and the last known image is
held when a paint is unchanged. Initial silence introduced by late callback
start is reported and must be investigated in the live phase. There is no
attempt to reconstruct missing audio. The finite experiment accepts at most
640 720p paints (about 2.36 GB), 2000 PCM packets and 20 seconds of output.

FFmpeg encodes the reconstructed timeline with VP8/Opus, 720p/30 fps, 48 kHz
stereo and a two-second video keyframe interval. It checks packet continuity,
track end times and complete decode. Six visible flashes and matching audible
transients are measured from source and output independently. The first coarse
test requires <=180 ms absolute marker skew and <=150 ms skew spread, and the
checker must first accept the original and reject a deliberately delayed
300 ms audio control. These are experimental limits, not final lip-sync or
endurance criteria. The first second of audio is not covered by the marker
check.

The original raw input, generated timeline and temporary files stay on the
disposable Linux runner. Only the short re-encoded fixture and report (if
generated) are exported as test artifacts. These are not production builds.

## Next gates
- Continuously clock and encode from bounded queues instead of disk spools.
- Measure startup audio, still images, source transitions and long-run drift.
- Validate shared playback on ordinary receivers, then build/test Windows.
- Keep the engine sandbox, explicit source selection and standard WebM.

## Measurement revision: v2 confidence-checked template matching

The first native integration produced and completely decoded VP8/Opus,
but the v1 loudest-nearby-peak gate failed (430 ms estimated maximum skew).
This result remains recorded as a failure. The encoder and clock placement
are unchanged in v2. Rather than taking the largest peak in a broad window,
the revised checker matches a 680 ms local envelope pattern around each
video marker using RMS and first-difference energy on a 5 ms grid. A match
must have a correlation of at least 0.72 and a distinct alternative margin
of 0.045. Ambiguous or missing audio is a failure, not evidence of sync.
The same 180 ms absolute skew and 150 ms spread limits remain.

Controls check both +300 ms and -300 ms, resampling and volume changes,
silence, and the unmodified reference. The one-time prior-recording review
checks the artifact from run 51617067906 without changing its media.
A separate native-lab run generates a new recording for the same v2 tests.
Results are independent of alignment: the matcher never adjusts the output.
Release-grade lip sync, first-second capture and endurance remain future work.
