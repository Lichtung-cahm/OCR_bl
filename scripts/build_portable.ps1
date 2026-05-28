$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.10+ is required to build the portable package."
}

python --version | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "The python command is not usable. Install Python 3.10+ from python.org and reopen PowerShell."
}

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\pip.exe install pyinstaller

.\scripts\update_ytdlp.ps1

.\.venv\Scripts\pyinstaller.exe `
    --noconfirm `
    --windowed `
    --name BilibiliImageDownloader `
    --add-data "bin;bin" `
    --collect-all PySide6 `
    --collect-all rapidocr_onnxruntime `
    --collect-all onnxruntime `
    bilibili_image_downloader\main.py

Write-Host "Portable package created under dist\BilibiliImageDownloader"
Write-Host "Copy ffmpeg.exe into dist\BilibiliImageDownloader\bin if it was not already in bin before packaging."
