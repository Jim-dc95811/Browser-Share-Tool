param([ValidateSet('all','prepare','compile','smoke')][string]$Stage = 'all')
$ErrorActionPreference = 'Stop'
$version = '158.0.7+g8900448+chromium-158.0.8127.108'
$dist = "cef_binary_${version}_windows64"
$work = Join-Path $env:RUNNER_TEMP 'bst-windows'
$archive = Join-Path $work "$dist.tar.bz2"
$tar = Join-Path $work "$dist.tar"
$sdk = Join-Path $work $dist
$src = Join-Path $env:GITHUB_WORKSPACE 'browser-lab/appliance-integration'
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
    $runtime = "$work/build/Release"
    if (!(Test-Path "$runtime/bst_appliance.exe") -or !(Test-Path "$runtime/bst_appliance.dll")) {throw 'Missing runtime binary'}
    $package = Join-Path $env:RUNNER_TEMP 'Browser-Broadcast-Appliance-Screen-Region-Windows-x64'
    $system = Join-Path $package 'system'
    New-Item -ItemType Directory -Path $system -Force | Out-Null
    Copy-Item $runtime "$system/runtime" -Recurse
    Copy-Item "$sdk/LICENSE.txt" "$system/CEF-LICENSE.txt"
    Copy-Item "$sdk/CREDITS.html" "$system/CEF-CREDITS.html"
    Copy-Item "$src/Start Browser Broadcast Appliance.bat" $package
    foreach ($name in @('appliance.py','engine.py','camera_source.py','lan.py','webm_mse.py','README.md','smoke.py','gui_smoke.py','test_engine.py','region_source.py','region_ui.py','test_region.py','region_smoke.py')) { Copy-Item "$src/$name" $system }
    Copy-Item "$src/receiver" "$system/receiver" -Recurse
    [IO.File]::WriteAllBytes("$system/receiver/filing-lady.webp",[Convert]::FromBase64String((Get-Content "$system/receiver/filing-lady.webp.b64" -Raw)))
    Remove-Item "$system/receiver/filing-lady.webp.b64"
    Checkpoint 'Staging portable Python and Tk'
    $pythonRoot = (python -c "import sys; print(sys.base_prefix)").Trim()
    robocopy $pythonRoot "$system/python" /E /XD __pycache__ /XF '*.pyc' /NFL /NDL /NJH /NJS /NP
    if ($LASTEXITCODE -ge 8) {throw 'Python staging failed'}
    python -m pip install --disable-pip-version-check --target "$system/python/Lib/site-packages" Pillow==12.0.0
    if ($LASTEXITCODE) {throw 'Pillow installation failed'}
    & "$system/python/python.exe" -c "import sys, tkinter, PIL; print(sys.executable, PIL.__version__)"
    if ($LASTEXITCODE) {throw 'Bundled Python unavailable'}
    Checkpoint 'Staging actual FFmpeg executables, not PATH shims'
    $ffRoot=Join-Path $env:ChocolateyInstall 'lib/ffmpeg/tools'
    $ff = Get-ChildItem $ffRoot -Filter ffmpeg.exe -Recurse | Where-Object { $_.Length -gt 1000000 } | Select-Object -First 1
    $fp = Get-ChildItem $ffRoot -Filter ffprobe.exe -Recurse | Where-Object { $_.Length -gt 1000000 } | Select-Object -First 1
    if (!$ff -or !$fp) {throw 'Real bundled FFmpeg binaries missing'}
    New-Item -ItemType Directory "$system/tools" -Force | Out-Null
    Copy-Item $ff.FullName,$fp.FullName "$system/tools"
    Get-ChildItem $ffRoot -Recurse -File | Where-Object { $_.Name -match '^(LICENSE|COPYING|README)' } | ForEach-Object { Copy-Item $_.FullName "$system/tools" -Force }
    & "$system/tools/ffmpeg.exe" -version
    if ($LASTEXITCODE) {throw 'Bundled FFmpeg unavailable'}
    icacls "$system/runtime" /grant '*S-1-15-2-2:(OI)(CI)(RX)'
    if ($LASTEXITCODE) {throw 'Sandbox runtime ACL setup failed'}
    Checkpoint 'Validating packaged Python and lobby'
    & "$system/python/python.exe" "$system/test_engine.py"
    if ($LASTEXITCODE) {throw 'Local regression failed'}
    & "$system/python/python.exe" "$system/gui_smoke.py"
    if ($LASTEXITCODE) {throw 'Two-window GUI lobby failed'}
    & "$system/python/python.exe" "$system/test_region.py"
    if ($LASTEXITCODE) {throw 'Region validation regression failed'}
    Checkpoint 'Native Windows end-to-end integration' 
    python -m pip install --disable-pip-version-check playwright==1.62.0
    if ($LASTEXITCODE) {throw 'Playwright unavailable'}
    python "$system/smoke.py"
    $result=$LASTEXITCODE
    Get-ChildItem "$system/integration-smoke" -Recurse -Include '*.log','report.json' | ForEach-Object { Write-Host $_.FullName; Get-Content $_.FullName }
    if ($result) {throw 'Windows integration gate failed'}
    Checkpoint 'Actual Windows screen-region capture and encoded privacy gate'
    & "$system/python/python.exe" "$system/region_smoke.py"
    $result=$LASTEXITCODE
    Get-ChildItem "$system/integration-smoke/region" -Recurse -Include '*.log','report.json' | ForEach-Object { Write-Host $_.FullName; Get-Content $_.FullName }
    if ($result) {throw 'Windows region integration gate failed'}
    Remove-Item "$system/smoke.py","$system/gui_smoke.py","$system/test_engine.py","$system/test_region.py","$system/region_smoke.py"
    'WINDOWS_INTEGRATION_GATE=PASS: two-window lobby, native browser, two Edge receivers, local file, simulated camera, selected-region GDI capture, exclusion of surrounding pixels, and complete WebM decode.' | Set-Content "$system/WINDOWS_INTEGRATION_PASS.txt"
    Remove-Item "$system/integration-smoke" -Recurse -Force
    Checkpoint 'Staged appliance approved for physical three-device burn-in'
}
