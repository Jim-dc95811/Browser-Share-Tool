$ErrorActionPreference = 'Stop'
$version = '158.0.7+g8900448+chromium-158.0.8127.108'
$dist = "cef_binary_${version}_windows64"
$work = Join-Path $env:RUNNER_TEMP 'bst-windows'
New-Item -ItemType Directory -Path $work | Out-Null
$archive = Join-Path $work "$dist.tar.bz2"
$url = "https://cef-builds.spotifycdn.com/$($dist.Replace('+','%2B')).tar.bz2"
curl.exe --fail --location --proto '=https' --proto-redir '=https' --retry 2 --output "$archive.sha1" "$url.sha1"
if ($LASTEXITCODE) { throw 'CEF integrity sidecar unavailable' }
curl.exe --fail --location --proto '=https' --proto-redir '=https' --retry 2 --output "$archive" "$url"
if ($LASTEXITCODE) { throw 'CEF download failed' }
$expected = (Get-Content "$archive.sha1" -Raw).Trim()
if ($expected -notmatch '^[0-9a-fA-F]{40}$' -or (Get-FileHash -Algorithm SHA1 $archive).Hash -ne $expected) {throw 'CEF archive checksum mismatch'}
Get-FileHash -Algorithm SHA256 $archive
tar.exe -xf $archive -C $work
if ($LASTEXITCODE) {throw 'CEF extraction failed'}
$sdk = Join-Path $work $dist
if (!(Select-String -Path "$sdk/include/cef_version.h" -SimpleMatch "#define CEF_VERSION `"$version`"")) {throw 'Unexpected CEF version'}
$src = Join-Path $env:GITHUB_WORKSPACE 'browser-lab/windows-appliance'
cmake -S $src -B "$work/build" -G 'Visual Studio 17 2022' -A x64 "-DCEF_ROOT=$sdk"
if ($LASTEXITCODE) {throw 'CMake configure failed'}
cmake --build "$work/build" --config Release --parallel 2
if ($LASTEXITCODE) {throw 'Native Windows build failed'}
$runtime = "$work/build/Release"
if (!(Test-Path "$runtime/bst_appliance.exe") -or !(Test-Path "$runtime/bst_appliance.dll")) {throw 'Missing runtime binary'}
$package = Join-Path $env:RUNNER_TEMP 'bst-appliance-windows'
New-Item -ItemType Directory -Path $package | Out-Null
Copy-Item $runtime "$package/runtime" -Recurse
Copy-Item "$sdk/LICENSE.txt" "$package/CEF-LICENSE.txt"
Copy-Item "$sdk/CREDITS.html" "$package/CEF-CREDITS.html"
Copy-Item "$src/burnin.py","$src/start.py","$src/Start Burn-In.bat","$src/README.md" $package
Copy-Item "$env:GITHUB_WORKSPACE/browser-lab/cef_probe/ci/integrate_capture.py" $package
$ff = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (!$ff) {throw 'No FFmpeg encoder on this Windows test runner; native build is not yet qualified'}
$audio = Join-Path $work 'audible-test.opus'
[IO.File]::WriteAllBytes($audio,[Convert]::FromBase64String((Get-Content "$env:GITHUB_WORKSPACE/browser-lab/fixtures/audible-test.opus.b64" -Raw)))
if ((Get-FileHash -Algorithm SHA256 $audio).Hash -ne 'db07e24cb9c70146d22b4c4ebd4ebe7d60992375d041e6f40607e2d0c4b82b15') {throw 'Original diagnostic fixture checksum mismatch'}
python "$package/integrate_capture.py" fixture $audio "$package/markers.webm"
if ($LASTEXITCODE) {throw 'Could not generate diagnostic fixture'}
ffmpeg -hide_banner -loglevel error -nostdin -stream_loop 24 -i "$package/markers.webm" -c copy "$package/burnin.webm"
if ($LASTEXITCODE) {throw 'Could not prepare 5-minute diagnostic fixture'}
icacls "$package/runtime" /grant '*S-1-15-2-2:(OI)(CI)(RX)'
if ($LASTEXITCODE) {throw 'Sandbox runtime ACL setup failed'}
python "$package/burnin.py" --native "$package/runtime/bst_appliance.exe" --source "$package/markers.webm" --output "$package/smoke" --smoke
$exitCode=$LASTEXITCODE
if (Test-Path "$package/smoke/producer.log") {Get-Content "$package/smoke/producer.log"}
if (Test-Path "$package/smoke/encoder.log") {Get-Content "$package/smoke/encoder.log"}
if ($exitCode) {throw "Windows smoke test failed: $exitCode"}
'WINDOWS_SMOKE_GATE=PASS' | Set-Content "$package/WINDOWS_SMOKE_PASS.txt"
Get-ChildItem "$package/runtime" -Recurse -File | Measure-Object -Property Length -Sum
