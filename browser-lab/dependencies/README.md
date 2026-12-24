# Appliance dependency preservation

Keep the original vendor archives, not just the extracted runtime files. Source code alone does not contain the CEF binary engine.

## Pinned known-good version

CEF 158.0.7+g8900448+chromium-158.0.8127.108; Chromium 158.0.8127.108. Linux live native gate: GitHub Actions run 51626838359. Windows engineering package: run 51629152694 (qualification pending when this was recorded). Do not silently substitute another engine version.

| File | Status |
|---|---|
| cef_binary_158.0.7+g8900448+chromium-158.0.8127.108_linux64.tar.bz2 | exact Linux test archive; SHA-256 aa7b76bc8cf7f326c79ae270cc34a3c5bae480ed698f0b8e4e899e6f91a322da |
| cef_binary_158.0.7+g8900448+chromium-158.0.8127.108_windows64.tar.bz2 | exact Windows standard SDK requested by build; verify vendor sidecar and record SHA-256 after the Windows build |
| Matching .sha1 files | save alongside each vendor archive |
| Matching CEF source distribution / exact source revision | g8900448, plus Chromium 158.0.8127.108 sources or revision identifiers |
| FFmpeg and ffprobe external dependency | identify exact working Windows redistributable, its configuration, hashes, license and source location after Windows verification |
| Python installer and build tooling | preserve versions for runtime/rebuild, including MSVC 2022 and CMake |
| V6.3 private package | freeze separately; do not publish private beta contents |
| Appliance package | retain accepted release zip, checksum, source commit, logs and CEF/Chromium licenses |

Upstream archive directory: https://cef-builds.spotifycdn.com/index.html . Each SDK archive filename is stable and the official downloads link to an accompanying .sha1.

Private preservation: keep two copies of the original bytes (offline local backup plus private cloud drive). Public redistribution is a separate decision; retain CEF and all third-party license and attribution files, and satisfy the particular FFmpeg build's licensing and source obligations. Ordinary Git is not intended for hundreds of megabytes of vendor binaries. A tagged release asset or independent storage can house approved artifacts. Do not rely on temporary GitHub Actions artifacts, which expire.

Builds currently retrieve the SDK from upstream and confirm the vendor checksum. Local archive override and an offline rebuild test are subsequent qualification tasks: this preservation manifest is not itself a backup or an offline build.

A pinned build is useful for reproducibility, not a promise of permanent security. Maintain frozen reference and separately tested current secure engine releases; do not browse untrusted sites with an outdated engine.
