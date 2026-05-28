$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$bin = Join-Path $root "bin"
New-Item -ItemType Directory -Force -Path $bin | Out-Null

$target = Join-Path $bin "yt-dlp.exe"
$url = "https://github.com/yt-dlp/yt-dlp-nightly-builds/releases/latest/download/yt-dlp.exe"

Write-Host "Downloading yt-dlp nightly..."
Invoke-WebRequest -Uri $url -OutFile $target
Write-Host "Saved to $target"
