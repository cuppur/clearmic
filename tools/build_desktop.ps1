[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$workspace = Split-Path -Parent $PSScriptRoot
$desktop = Join-Path $workspace 'desktop'
$python = Join-Path $workspace '.venv/Scripts/python.exe'
$build = Join-Path $desktop 'src-tauri/target/release/clearmic-desktop.exe'
$applicationDir = Join-Path $desktop 'local'
$application = Join-Path $applicationDir 'clearmic-desktop.exe'
$shortcutFile = Join-Path $workspace '启动 ClearMic.lnk'

if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Create the project Python environment before building. See README.md.'
}
foreach ($process in (Get-Process -Name 'clearmic-desktop' -ErrorAction SilentlyContinue)) {
    if ($process.Path -in @($application, $build)) {
        throw 'Exit ClearMic from its notification area menu before rebuilding.'
    }
}

$previousPath = $env:Path
$previousTargetDir = $env:CARGO_TARGET_DIR
Push-Location -LiteralPath $desktop
try {
    $cargoBin = Join-Path $env:USERPROFILE '.cargo/bin'
    $env:Path = "$cargoBin;$previousPath"
    $env:CARGO_TARGET_DIR = Join-Path $desktop 'src-tauri/target'
    if (!(Test-Path -LiteralPath 'node_modules/.bin/tauri.cmd' -PathType Leaf)) {
        npm.cmd ci
        if ($LASTEXITCODE -ne 0) { throw "npm ci failed ($LASTEXITCODE)." }
    }
    npm.cmd run tauri build -- --no-bundle
    if ($LASTEXITCODE -ne 0) { throw "Tauri build failed ($LASTEXITCODE)." }
} finally {
    Pop-Location
    $env:Path = $previousPath
    $env:CARGO_TARGET_DIR = $previousTargetDir
}

New-Item -ItemType Directory -Path $applicationDir -Force | Out-Null
$staged = Join-Path $applicationDir ("clearmic-desktop-{0}.tmp" -f [guid]::NewGuid())
try {
    [IO.File]::Copy($build, $staged)
    if ([IO.File]::Exists($application)) {
        [IO.File]::Replace($staged, $application, [NullString]::Value)
    } else {
        [IO.File]::Move($staged, $application)
    }
} finally {
    [IO.File]::Delete($staged)
}

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutFile)
$shortcut.TargetPath = $application
$shortcut.Arguments = ''
$shortcut.WorkingDirectory = $applicationDir
$shortcut.IconLocation = "$application,0"
$shortcut.Description = 'ClearMic desktop'
$shortcut.WindowStyle = 1
$shortcut.Save()
Write-Host "Desktop: $application"
Write-Host "Shortcut: $shortcutFile"
