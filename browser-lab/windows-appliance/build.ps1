param([ValidateSet('all','prepare','compile','smoke')][string]$Stage = 'all')
$ErrorActionPreference = 'Stop'
$version = '158.0.7+g8900448+chromium-158.0.8127.108'
$dist = "cef_binary_${version}_windows64"
$work = Join-Path $env:RUNNER_TEMP 'bst-windows'
$archive = Join-Path $work "$dist.tar.bz2"
$tar = Join-Path $work "$dist.tar"
$sdk = Join-Path $work $dist
$src = Join-Path $env:GITHUB_WORKSPACE 'browser-lab/windows-appliance'
# Exact standard archive measured in run 51629152694 after vendor SHA1 verification.
$sha256 = '8053A019ECEE15F7C0BB45BDD5D9A9B2176409FEC18B47CE5679181F0EF92E53'
function Checkpoint([string]$message) {
    Write-Host "[$(Get-Date -Format o)] $message"
}
function Assert-Sdk {
    foreach ($file in @('include/cef_version.h','cmake/FindCEF.cmake','libcef_dll/CMakeLists.txt','Release/bootstrapc.exe','Release/libcef.dll','Release/libcef.lib','LICENSE.txt','CREDITS.html')) {
        if (!(Test-Path (Join-Path $sdk $file))) { throw "Missing extracted SDK file: $file" }
    }
    if (!(Select-String -Path "$sdk/include/cef_version.h" -SimpleMatch "#define CEF_VERSION `"$version`"")) { throw 'Unexpected CEF version' }
}
if ($Stage -in @('all','prepare')) {
    New-Item -ItemType Directory -Path $work -Force | Out-Null
    Checkpoint 'Downloading pinned CEF standard distribution'
    $url = "https://cef-builds.spotifycdn.com/$($dist.Replace('+','%2B')).tar.bz2"
    curl.exe --fail --location --proto '=https' --proto-redir '=https' --retry 2 --output "$archive.sha1" "$url.sha1"
    if ($LASTEXITCODE) { throw 'CEF integrity sidecar unavailable' }
    curl.exe --fail --location --proto '=https' --proto-redir '=https' --retry 2 --output "$archive" "$url"
    if ($LASTEXITCODE) { throw 'CEF download failed' }
    $expected = (Get-Content "$archive.sha1" -Raw).Trim()
    if ($expected -notmatch '^[0-9a-fA-F]{40}$' -or (Get-FileHash -Algorithm SHA1 $archive).Hash -ne $expected) { throw 'CEF vendor SHA1 mismatch' }
    if ((Get-FileHash -Algorithm SHA256 $archive).Hash -ne $sha256) { throw 'CEF pinned SHA256 mismatch' }
    Checkpoint 'CEF archive integrity verified'
    $seven = Get-Command 7z.exe -ErrorAction SilentlyContinue
    $sevenExe = if ($seven) { $seven.Source } else { Join-Path $env:ProgramFiles '7-Zip/7z.exe' }
    if (!(Test-Path $sevenExe)) { throw '7-Zip not found on Windows runner' }
    Checkpoint 'Stage 1: decompressing bzip2 to uncompressed tar using 7-Zip'
    & $sevenExe x "$archive" "-o$work" -y -bb0 -bsp1
    if ($LASTEXITCODE -ne 0 -or !(Test-Path $tar)) { throw 'Bzip2 decompression failed' }
    Checkpoint "Uncompressed tar: $((Get-Item $tar).Length) bytes"
    Checkpoint 'Stage 2: extracting tar to SDK directory using 7-Zip'
    & $sevenExe x "$tar" "-o$work" -y -bb0 -bsp1
    if ($LASTEXITCODE -ne 0) { throw 'Tar extraction failed' }
    Assert-Sdk
    Remove-Item -LiteralPath $tar -Force
    Checkpoint 'SDK successfully extracted and version verified'
}
if ($Stage -in @('all','compile')) {
    Assert-Sdk
    Checkpoint 'Configuring native Windows Release build'
    $sdkCmake = $sdk.Replace('\','/')
    cmake -S $src -B "$work/build" -G 'Visual Studio 17 2022' -A x64 "-DCEF_ROOT:PATH=$sdkCmake"
    if ($LASTEXITCODE) {throw 'CMake configure failed'}
    Checkpoint 'Compiling native Windows Release build'
    cmake --build "$work/build" --config Release --parallel 2
    if ($LASTEXITCODE) {throw 'Native Windows build failed'}
    Checkpoint 'Compilation completed'
}
if ($Stage -in @('all','smoke')) {
    Checkpoint 'Staging runtime and preparing diagnostic fixture'
    $runtime = "$work/build/Release"
    if (!(Test-Path "$runtime/bst_appliance.exe") -or !(Test-Path "$runtime/bst_appliance.dll")) {throw 'Missing runtime binary'}
    $package = Join-Path $env:RUNNER_TEMP 'bst-appliance-windows'
    New-Item -ItemType Directory -Path $package | Out-Null
    Copy-Item $runtime "$package/runtime" -Recurse
    Copy-Item "$sdk/LICENSE.txt" "$package/CEF-LICENSE.txt"
    Copy-Item "$sdk/CREDITS.html" "$package/CEF-CREDITS.html"
    Copy-Item "$src/burnin.py","$src/start.py","$src/Start Burn-In.bat","$src/README.md" $package
    Copy-Item "$env:GITHUB_WORKSPACE/browser-lab/cef_probe/ci/integrate_capture.py" $package
    Copy-Item "$env:GITHUB_WORKSPACE/browser-lab/mse-lab/webm_mse.py" $package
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
    # Regression for the uploaded recording's container/codec class. Use only
    # the existing non-private diagnostic source, not the user's recording.
    Checkpoint 'Preparing durationless VP9/VFR/mono Opus local recording surrogate'
    $regression = Join-Path $work 'durationless-vp9-vfr.webm'
    ffmpeg -hide_banner -loglevel error -nostdin -i "$package/markers.webm" -vf "scale=3816:1662:force_original_aspect_ratio=decrease,pad=3816:1662:(ow-iw)/2:(oh-ih)/2,select='not(mod(n,2))+not(mod(n,7))'" -fps_mode vfr -c:v libvpx-vp9 -deadline realtime -cpu-used 8 -row-mt 1 -threads 4 -b:v 3000k -c:a libopus -ac 1 -ar 48000 -frame_duration 60 -f webm -live 1 $regression
    if ($LASTEXITCODE) { throw 'Could not prepare durationless VP9 regression' }
    $meta = ffprobe -v error -show_entries format=duration -of json $regression | ConvertFrom-Json
    if ($LASTEXITCODE -or $meta.format.PSObject.Properties.Name -contains 'duration') { throw 'Regression input unexpectedly has a duration header' }
    python "$package/burnin.py" --native "$package/runtime/bst_appliance.exe" --source $regression --output "$package/durationless-smoke" --smoke
    $exitCode = $LASTEXITCODE
    if (Test-Path "$package/durationless-smoke/producer.log") { Get-Content "$package/durationless-smoke/producer.log" }
    if (Test-Path "$package/durationless-smoke/encoder.log") { Get-Content "$package/durationless-smoke/encoder.log" }
    if ($exitCode) { throw "Durationless VP9 Windows smoke test failed: $exitCode" }
    $regReport = Get-Content "$package/durationless-smoke/report.json" -Raw | ConvertFrom-Json
    if ($regReport.source_duration_method -ne 'packet timeline estimate' -or !$regReport.passed) { throw 'Durationless regression gate failed' }
    Checkpoint 'Durationless VP9/VFR/mono Opus Windows native gate passed'
    Checkpoint 'Testing native regression output in installed Microsoft Edge'
    python -m pip install --disable-pip-version-check playwright==1.62.0
    if ($LASTEXITCODE) { throw 'Browser playback test dependency unavailable' }
    Push-Location "$package/durationless-smoke"
    try {
        python "$env:GITHUB_WORKSPACE/browser-lab/mse-lab/probe.py" "$package/durationless-smoke/live.webm"
        if ($LASTEXITCODE) { throw 'Edge native regression playback failed' }
        $mseReport = Get-Content "mse-report.json" -Raw | ConvertFrom-Json
        if (!$mseReport.original.ok -or !$mseReport.ordered.ok) { throw 'Actual emitted WebM was rejected by Edge' }
    } finally { Pop-Location }
    Checkpoint 'Edge MSE accepted the exact native regression output'
    'WINDOWS_SMOKE_GATE=PASS' | Set-Content "$package/WINDOWS_SMOKE_PASS.txt"
    Get-ChildItem "$package/runtime" -Recurse -File | Measure-Object -Property Length -Sum
    Checkpoint 'Windows native smoke gate passed; engineering package ready'
}
