"""
Dual-engine Bengali TTS backend:
1. Online Neural (edge-tts): Microsoft Azure Neural voices (Male & Female, natural).
2. Offline ONNX (piper_tts): Local bn_BD-google-medium ONNX model (no internet needed).

PyInstaller-safe: resolves bundled resources via sys._MEIPASS and writable app data
next to the executable. Uses Windows winmm.dll (mciSendStringW) for MP3/WAV playback.
"""

from __future__ import annotations

import asyncio
import ctypes
import os
import sys
import tempfile
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional


PIPER_MODEL_NAME = "bn_BD-google-medium.onnx"
PIPER_CONFIG_NAME = "bn_BD-google-medium.onnx.json"
PIPER_BASE_URL = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/bn/bn_BD/google/medium"
)


@dataclass(frozen=True)
class VoiceOption:
    id: str
    label: str
    engine: str  # "online" or "offline"
    speaker_id: Optional[int] = None


ONLINE_VOICES: list[VoiceOption] = [
    VoiceOption("bn-BD-NabanitaNeural", "Female — Nabanita (Bangladesh, Natural)", "online"),
    VoiceOption("bn-BD-PradeepNeural", "Male — Pradeep (Bangladesh, Natural)", "online"),
    VoiceOption("bn-IN-TanishaaNeural", "Female — Tanishaa (India, Natural)", "online"),
    VoiceOption("bn-IN-BashkarNeural", "Male — Bashkar (India, Natural)", "online"),
]

# Offline multi-speaker model has 16 speakers (0..15); curated Female/Male first
OFFLINE_VOICES: list[VoiceOption] = [
    VoiceOption("piper-spk-15", "Offline Female 1 (Speaker 15)", "offline", speaker_id=15),
    VoiceOption("piper-spk-12", "Offline Female 2 (Speaker 12)", "offline", speaker_id=12),
    VoiceOption("piper-spk-0", "Offline Male 1 (Speaker 0)", "offline", speaker_id=0),
    VoiceOption("piper-spk-9", "Offline Male 2 (Speaker 9)", "offline", speaker_id=9),
    *[
        VoiceOption(f"piper-spk-{i}", f"Offline Speaker {i}", "offline", speaker_id=i)
        for i in range(16)
        if i not in {0, 9, 12, 15}
    ],
]


def get_resource_dir() -> Path:
    """Read-only bundled resources (inside PyInstaller _MEIPASS or source dir)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def get_app_dir() -> Path:
    """Writable app directory (next to .exe when frozen, or project folder)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_offline_model_paths() -> Optional[tuple[Path, Path]]:
    """Return (onnx_path, json_path) from bundled resources or app_dir/models."""
    for root in (get_app_dir() / "models", get_resource_dir() / "models"):
        onnx_p = root / PIPER_MODEL_NAME
        json_p = root / PIPER_CONFIG_NAME
        if onnx_p.exists() and onnx_p.stat().st_size > 1_000_000 and json_p.exists():
            return onnx_p, json_p
    return None


def download_offline_model(
    progress_cb: Optional[Callable[[str], None]] = None,
) -> tuple[Path, Path]:
    """Download bn_BD-google-medium ONNX + JSON into app_dir/models."""
    models_dir = get_app_dir() / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    onnx_p = models_dir / PIPER_MODEL_NAME
    json_p = models_dir / PIPER_CONFIG_NAME

    for name, target in ((PIPER_CONFIG_NAME, json_p), (PIPER_MODEL_NAME, onnx_p)):
        if target.exists() and (name.endswith(".json") or target.stat().st_size > 1_000_000):
            continue
        url = f"{PIPER_BASE_URL}/{name}"
        if progress_cb:
            progress_cb(f"Downloading {name}...")
        tmp = target.with_suffix(target.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": "BanglaTTS/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as f:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            while True:
                chunk = resp.read(1024 * 128)
                if not chunk:
                    break
                f.write(chunk)
                downloaded += len(chunk)
                if progress_cb and total > 0:
                    pct = int(downloaded * 100 / total)
                    mb = downloaded / (1024 * 1024)
                    tot_mb = total / (1024 * 1024)
                    progress_cb(f"Downloading {name}: {pct}% ({mb:.1f}/{tot_mb:.1f} MB)")
        os.replace(tmp, target)

    return onnx_p, json_p


class WinAudioPlayer:
    """Zero-dependency Windows audio player (MP3 & WAV) via winmm.dll MCI."""

    def __init__(self) -> None:
        self._alias = "bangla_tts_audio"
        self._mci = ctypes.windll.winmm.mciSendStringW

    def _send(self, cmd: str) -> int:
        buf = ctypes.create_unicode_buffer(256)
        return self._mci(cmd, buf, 255, 0)

    def stop(self) -> None:
        self._send(f"stop {self._alias}")
        self._send(f"close {self._alias}")

    def play(self, file_path: Path) -> None:
        self.stop()
        p = str(file_path.resolve())
        err = self._send(f'open "{p}" alias {self._alias}')
        if err != 0:
            raise RuntimeError(f"Failed to open audio file (MCI error {err}).")
        err = self._send(f"play {self._alias}")
        if err != 0:
            self._send(f"close {self._alias}")
            raise RuntimeError(f"Failed to play audio file (MCI error {err}).")


class BanglaTTSEngine:
    """Unified wrapper for Online (edge-tts) and Offline (piper_tts) synthesis."""

    def __init__(self) -> None:
        self._piper_voice = None
        self._piper_paths: Optional[tuple[Path, Path]] = None

    def _load_piper(self):
        paths = find_offline_model_paths()
        if paths is None:
            raise FileNotFoundError(
                "Offline Piper model not found. Click 'Download Offline Model' first."
            )
        if self._piper_voice is None or self._piper_paths != paths:
            from piper_tts.voice import PiperVoice

            self._piper_voice = PiperVoice.load(paths[0], paths[1])
            self._piper_paths = paths
        return self._piper_voice

    def synthesize_online(
        self,
        text: str,
        voice_id: str,
        out_path: Path,
        speed: float = 1.0,
        pitch_hz: int = 0,
    ) -> Path:
        import edge_tts

        rate_pct = int(round((speed - 1.0) * 100))
        rate_str = f"{rate_pct:+d}%"
        pitch_str = f"{int(pitch_hz):+d}Hz"

        async def _run() -> None:
            comm = edge_tts.Communicate(
                text=text,
                voice=voice_id,
                rate=rate_str,
                pitch=pitch_str,
            )
            await comm.save(str(out_path))

        asyncio.run(_run())
        if not out_path.exists() or out_path.stat().st_size == 0:
            raise RuntimeError("Online TTS returned empty audio.")
        return out_path

    def synthesize_offline(
        self,
        text: str,
        speaker_id: int,
        out_path: Path,
        speed: float = 1.0,
    ) -> Path:
        from piper_tts.config import SynthesisConfig

        voice = self._load_piper()
        length_scale = 1.0 / max(0.5, min(2.0, float(speed)))
        syn_cfg = SynthesisConfig(
            speaker_id=int(speaker_id),
            length_scale=length_scale,
        )
        with wave.open(str(out_path), "wb") as wf:
            voice.synthesize_wav(text, wf, syn_config=syn_cfg)
        if not out_path.exists() or out_path.stat().st_size <= 44:
            raise RuntimeError("Offline Piper TTS returned empty audio.")
        return out_path

    def synthesize(
        self,
        text: str,
        voice: VoiceOption,
        speed: float = 1.0,
        pitch_hz: int = 0,
        out_dir: Optional[Path] = None,
    ) -> Path:
        text = text.strip()
        if not text:
            raise ValueError("Please enter some Bengali text first.")

        target_dir = out_dir or Path(tempfile.gettempdir())
        target_dir.mkdir(parents=True, exist_ok=True)

        if voice.engine == "online":
            out_path = target_dir / "bangla_tts_preview.mp3"
            return self.synthesize_online(
                text=text,
                voice_id=voice.id,
                out_path=out_path,
                speed=speed,
                pitch_hz=pitch_hz,
            )
        else:
            out_path = target_dir / "bangla_tts_preview.wav"
            return self.synthesize_offline(
                text=text,
                speaker_id=voice.speaker_id or 0,
                out_path=out_path,
                speed=speed,
            )
