$ErrorActionPreference = "Stop"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.10+ is required. Install Python 3.10+ from python.org and reopen PowerShell."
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
.\.venv\Scripts\python.exe -m bilibili_image_downloader
