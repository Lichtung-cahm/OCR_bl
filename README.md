# Bilibili Image Downloader

Windows desktop GUI for this workflow:

1. Import or drag in an image.
2. Choose the desired video quality for this task.
3. OCR extracts text clues from the image.
4. The app searches Bilibili, picks the top-ranked result, and downloads it with your saved login cookies.

The app only uses your own logged-in Bilibili session. It does not bypass paid content, DRM, region limits, membership gates, or platform permissions.

## Run From Source

Install Python 3.10+ first, then:

```powershell
.\run.ps1
```

Or run the steps manually:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m bilibili_image_downloader
```

The first download also needs `yt-dlp.exe` and `ffmpeg.exe`. Put them in:

```text
bin\yt-dlp.exe
bin\ffmpeg.exe
```

If `yt-dlp.exe` is not in `bin`, the app will also try PATH. `ffmpeg.exe` is required for merging video and audio streams and for audio-only extraction.

## Build Portable Package

```powershell
.\scripts\build_portable.ps1
```

The script creates a venv, installs dependencies, downloads the latest `yt-dlp.exe` into `bin`, and builds a PyInstaller folder package under `dist\BilibiliImageDownloader`.

Because ffmpeg redistribution depends on the build you choose, the script does not bundle ffmpeg automatically. Download a Windows ffmpeg build you trust and place `ffmpeg.exe` in `bin\` before packaging, or copy it into the final `dist\BilibiliImageDownloader\bin\` folder.

## Cookie Storage

Cookies are collected after Bilibili QR-code login and encrypted using Windows DPAPI. They can only be decrypted by the same Windows user account on the same machine.

Use `清除登录状态` in the app to remove saved cookies.

## Quality Behavior

The quality selection happens when importing the image. Supported choices:

- 最佳可用
- 1080P
- 720P
- 480P
- 仅音频

For fixed resolutions, the downloader asks `yt-dlp` for the best stream at or below the selected height. If that exact quality is unavailable, it falls back to the best lower/equal available quality.
