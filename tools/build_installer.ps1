[CmdletBinding()]
param(
    [string]$InnoCompiler = "$env:LOCALAPPDATA/Programs/Inno Setup 6/ISCC.exe",
    [string]$DownloadCache = "$env:TEMP/ClearMic-installer-downloads"
)

$ErrorActionPreference = 'Stop'
$workspace = Split-Path -Parent $PSScriptRoot
$desktop = Join-Path $workspace 'desktop'
$installer = Join-Path $desktop 'installer'
$python = Join-Path $workspace '.venv/Scripts/python.exe'
$version = (Get-Content (Join-Path $desktop 'src-tauri/tauri.conf.json') -Raw | ConvertFrom-Json).version
$versionCheck = & $python -B -c 'from muter import __version__; print(__version__)'
if ($LASTEXITCODE -ne 0 -or $versionCheck -ne $version) {
    throw 'Python and Tauri versions must match. Run this script from the workspace root.'
}
if (!(Test-Path -LiteralPath $InnoCompiler -PathType Leaf)) {
    throw 'Install Inno Setup or pass -InnoCompiler.'
}

function Copy-MicrosoftInstaller($Name, $Url, $MinimumBytes, $Destination) {
    $cached = Join-Path $DownloadCache $Name
    if (!(Test-Path -LiteralPath $cached -PathType Leaf)) {
        curl.exe -fL --retry 2 --silent --show-error $Url --output "$cached.part"
        if ($LASTEXITCODE -ne 0) { throw "Download failed: $Name" }
        Move-Item -LiteralPath "$cached.part" -Destination $cached -Force
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $cached
    if ((Get-Item -LiteralPath $cached).Length -lt $MinimumBytes -or
        $signature.Status -ne 'Valid' -or $signature.SignerCertificate.GetNameInfo('SimpleName', $false) -ne 'Microsoft Corporation') {
        throw "Expected the Microsoft-signed offline installer: $cached"
    }
    Copy-Item -LiteralPath $cached -Destination $Destination
}

$stage = Join-Path $env:TEMP ("ClearMic-installer-" + [guid]::NewGuid())
$payload = Join-Path $stage 'payload'
$prerequisites = Join-Path $payload 'prerequisites'
$buildOutput = Join-Path $stage 'output'
New-Item -ItemType Directory -Path $prerequisites, $DownloadCache, $buildOutput -Force | Out-Null
$previousPath = $env:Path
$previousTarget = $env:CARGO_TARGET_DIR
try {
    Copy-MicrosoftInstaller 'WebView2-x64.exe' 'https://go.microsoft.com/fwlink/?linkid=2124701' 100MB $prerequisites
    Copy-MicrosoftInstaller 'VC-redist-x64.exe' 'https://aka.ms/vc14/vc_redist.x64.exe' 10MB $prerequisites

    Push-Location -LiteralPath $desktop
    try {
        $env:Path = "$env:USERPROFILE/.cargo/bin;$previousPath"
        $env:CARGO_TARGET_DIR = Join-Path $desktop 'src-tauri/target'
        if (!(Test-Path -LiteralPath 'node_modules/.bin/tauri.cmd')) {
            npm.cmd ci
            if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }
        }
        npm.cmd run tauri build -- --no-bundle
        if ($LASTEXITCODE -ne 0) { throw 'Tauri release build failed.' }
    } finally {
        Pop-Location
    }
    $ui = Join-Path $env:CARGO_TARGET_DIR 'release/clearmic-desktop.exe'
    Copy-Item -LiteralPath $ui -Destination (Join-Path $payload 'ClearMic.exe')

    & $python -B -m PyInstaller --noconfirm (Join-Path $installer 'ClearMicEngine.spec') --distpath $payload --workpath (Join-Path $stage 'pyinstaller')
    if ($LASTEXITCODE -ne 0) { throw 'Audio engine build failed.' }
    $engine = Join-Path $payload 'engine'
    Move-Item -LiteralPath (Join-Path $payload 'ClearMicEngine') -Destination $engine
    & $python -B (Join-Path $installer 'stage_release.py') $engine
    if ($LASTEXITCODE -ne 0) { throw 'Audio engine staging failed.' }
    $reportPath = Join-Path $stage 'self-check.json'
    $process = Start-Process -FilePath (Join-Path $engine 'ClearMicEngine.exe') -ArgumentList "--self-check `"$reportPath`"" -WindowStyle Hidden -PassThru -Wait
    if ($process.ExitCode -ne 0 -or !(Get-Content $reportPath -Raw | ConvertFrom-Json).ok) {
        throw 'Packaged audio engine model self-check failed.'
    }

    & $InnoCompiler /Qp "/DAppVersion=$version" "/DPayload=$payload" "/DReleaseDir=$buildOutput" (Join-Path $installer 'ClearMic.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compilation failed.' }
    $destination = Join-Path $workspace 'dist'
    New-Item -ItemType Directory -Path $destination -Force | Out-Null
    $name = "ClearMic-Setup-$version-x64.exe"
    Copy-Item -LiteralPath (Join-Path $buildOutput $name) -Destination (Join-Path $destination $name) -Force
    Get-Item -LiteralPath (Join-Path $destination $name)
} finally {
    $env:Path = $previousPath
    $env:CARGO_TARGET_DIR = $previousTarget
    $temp = (Resolve-Path -LiteralPath $env:TEMP).Path
    $staging = (Resolve-Path -LiteralPath $stage).Path
    if ((Split-Path -Parent $staging) -eq $temp -and (Split-Path -Leaf $staging) -like 'ClearMic-installer-*') {
        Remove-Item -LiteralPath $staging -Recurse -Force
    }
}
