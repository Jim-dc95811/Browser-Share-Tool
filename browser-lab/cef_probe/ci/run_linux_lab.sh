#!/usr/bin/env bash
# Experimental workflow helper. Run only in a clean, non-root disposable
# Linux x64 build/test machine. No application server or external media.
set -euo pipefail
umask 022
if [[ "$(id -u)" == 0 ]]; then
    echo "Run as a regular user, with the Chromium sandbox enabled" >&2
    exit 2
fi
probe="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d "${RUNNER_TEMP:-/tmp}/bst-cef158.XXXXXXXX")"
version='158.0.7+g8900448+chromium-158.0.8127.108'
dist="cef_binary_${version}_linux64"
archive="$work/$dist.tar.bz2"
url="https://cef-builds.spotifycdn.com/${dist//+/%2B}.tar.bz2"
fetch() { curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 240 --retry 2 "$@"; }

echo "::group::Acquire exact CEF SDK"
# Same publisher-hosted integrity sidecar used by upstream CEF's sample project.
fetch --output "$archive.sha1" "$url.sha1"
expected="$(tr -d '[:space:]' < "$archive.sha1")"
[[ "$expected" =~ ^[[:xdigit:]]{40}$ ]] || { echo "Invalid checksum sidecar"; exit 2; }
fetch --output "$archive" "$url"
printf '%s  %s\n' "$expected" "$archive" | sha1sum --check -
sha256sum "$archive"
du -h "$archive"
tar -xjf "$archive" -C "$work" --no-same-owner --no-same-permissions
sdk="$work/$dist"
grep -F "#define CEF_VERSION \"$version\"" "$sdk/include/cef_version.h"
echo "::endgroup::"

echo "::group::Configure and link the actual probe"
cmake -S "$probe" -B "$work/out" -DCMAKE_BUILD_TYPE=Release -DCEF_ROOT="$sdk"
cmake --build "$work/out" --parallel 2
bin="$work/out/Release/bst_cef_probe"
test -x "$bin"
file "$bin"
ldd "$bin" | tee "$work/link.log"
if grep -q 'not found' "$work/link.log"; then
    echo "Unresolved library dependency"; exit 2
fi
echo "::endgroup::"

# Configure only the verified, vendor-provided sandbox helper on disposable
# GitHub-hosted CI. Never disable sandboxing, never run browser as root.
if [[ "${GITHUB_ACTIONS:-}" != true || "${RUNNER_ENVIRONMENT:-}" != github-hosted ]]; then
    echo "Not a GitHub-hosted runner. Configure CEF sandbox per its upstream docs before runtime tests."
    exit 2
fi
helper="$work/out/Release/chrome-sandbox"
test -f "$helper" && test ! -L "$helper"
sudo chown root:root "$helper"
sudo chmod 4755 "$helper"

echo "::group::Native visual callback test"
# timeout is a watchdog, not a claim about live broadcast latency.
timeout --kill-after=5s 75s xvfb-run -a -s '-screen 0 1280x720x24' "$bin" | tee "$work/visual.log"
grep -F 'callback_gate=PASS' "$work/visual.log"
echo "::endgroup::"

echo "::group::Local audiovisual test (silent Opus track)"
# Motion test + deliberate silence only: no protected media, speech or music.
# Probe verifies whether CEF actually delivers PCM samples; silence is valid.
ffmpeg -hide_banner -loglevel error -y -f lavfi -i 'testsrc2=size=640x360:rate=30' \
  -f lavfi -i 'anullsrc=r=48000:cl=stereo' -t 12 \
  -c:v libvpx -deadline realtime -b:v 600k -c:a libopus -b:a 32k "$work/fixture.webm"
ffprobe -v error -show_entries stream=codec_name,codec_type -of compact "$work/fixture.webm"
# User explicitly selects this local file with --media. No autoplay policy bypass.
timeout --kill-after=5s 75s xvfb-run -a -s '-screen 0 1280x720x24' \
  "$bin" "--media=$work/fixture.webm" | tee "$work/media.log"
grep -F 'callback_gate=PASS' "$work/media.log"
echo "::endgroup::"

echo 'Native picture and silent-PCM callback gates passed (not a lip-sync test).'
