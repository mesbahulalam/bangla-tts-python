# Bangla TTS Desktop

A native Windows desktop Text-to-Speech (TTS) application for Bengali with natural **Male** and **Female** voices, supporting both **Online Neural** and **Offline ONNX** synthesis at runtime, and packaging into a single standalone `.exe` via PyInstaller.

## Features

- **Dual TTS Engines (Switchable at Runtime)**
  - **Online Neural (`edge-tts`)** — Natural Microsoft Azure Neural voices (requires internet):
    - `bn-BD-NabanitaNeural` — Female (Bangladesh)
    - `bn-BD-PradeepNeural` — Male (Bangladesh)
    - `bn-IN-TanishaaNeural` — Female (India)
    - `bn-IN-BashkarNeural` — Male (India)
  - **Offline ONNX (`piper_tts`)** — Works 100% offline using `bn_BD-google-medium` (16 speakers, with curated Female and Male presets at the top).
- **Controls & Playback**
  - Speed (`0.70x` – `1.40x`) and Pitch (`-30 Hz` – `+30 Hz`, Online mode)
  - Built-in Windows audio playback (`winmm.dll` MCI — no external player or FFmpeg required)
  - Save generated speech as `.mp3` (Online) or `.wav` (Offline)
  - One-click **Download Offline Model (~73 MB)** inside the app if the offline model is not bundled

---

## Requirements

- Windows 10 / 11 (64-bit)
- Python 3.10+ (for running from source or building the `.exe`)

---

## Run from Source

Double-click `run.bat`, or run in PowerShell / Command Prompt:

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

---

## Build Standalone `.exe`

Double-click `build_exe.bat`.

What `build_exe.bat` does:
1. Creates `.venv` (if it doesn't exist) and installs `requirements.txt` (`edge-tts`, `piper-tts`, `pyinstaller`).
2. Checks if `models\bn_BD-google-medium.onnx` and `models\bn_BD-google-medium.onnx.json` exist.
   - **If present:** bundles them inside `BanglaTTS.exe` (`--add-data models;models`) so the `.exe` works offline out of the box (~135 MB).
   - **If absent:** builds a smaller `.exe` (~55–65 MB); users can still click **Download Offline Model** inside the app later.
3. Runs PyInstaller with `--onefile --windowed --collect-all piper_tts` to bundle `espeak-ng-data` and `espeakbridge.pyd`.
4. Outputs the standalone executable to:
   ```
   dist\BanglaTTS.exe
   ```

> **Note for GitHub:** Do not commit `dist\BanglaTTS.exe` or `models\*.onnx` to the git repository (`dist/` and `models/` are ignored in `.gitignore`). Upload `BanglaTTS.exe` to **GitHub Releases** instead.
