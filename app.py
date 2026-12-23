"""
Native Windows Desktop GUI (tkinter) for Dual-Engine Bengali TTS.
Supports Online Neural (edge-tts) and Offline ONNX (piper_tts) at runtime.
"""

from __future__ import annotations

import shutil
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from tts_engine import (
    OFFLINE_VOICES,
    ONLINE_VOICES,
    BanglaTTSEngine,
    VoiceOption,
    WinAudioPlayer,
    download_offline_model,
    find_offline_model_paths,
)

SAMPLE_TEXT = (
    "আসসালামু আলাইকুম! বাংলা টেক্সট-টু-স্পিচ অ্যাপে আপনাকে স্বাগতম। "
    "এখানে আপনি পুরুষ ও নারী উভয় কণ্ঠে প্রাকৃতিক বাংলা কথা তৈরি করতে পারবেন।"
)


class BanglaTTSApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Bangla TTS — Natural Male & Female Voice")
        self.root.geometry("760x600")
        self.root.minsize(660, 520)

        self.engine = BanglaTTSEngine()
        self.player = WinAudioPlayer()
        self.last_audio_path: Path | None = None
        self.busy = False

        self.engine_var = tk.StringVar(value="online")
        self.voice_var = tk.StringVar()
        self.speed_var = tk.DoubleVar(value=1.0)
        self.pitch_var = tk.IntVar(value=0)
        self.status_var = tk.StringVar(value="Ready.")
        self.offline_badge_var = tk.StringVar()

        self._voice_map: dict[str, VoiceOption] = {}

        self._build_ui()
        self._refresh_voices()
        self._refresh_offline_status()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass

        pad = {"padx": 14, "pady": 8}
        main = ttk.Frame(self.root, padding=14)
        main.pack(fill=tk.BOTH, expand=True)

        # Header
        hdr = ttk.Frame(main)
        hdr.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(
            hdr,
            text="Bangla Text-to-Speech",
            font=("Segoe UI", 16, "bold"),
        ).pack(side=tk.LEFT)
        ttk.Label(
            hdr,
            text="Online Neural + Offline ONNX",
            font=("Segoe UI", 9),
            foreground="#555555",
        ).pack(side=tk.RIGHT, pady=4)

        # Engine & Voice Frame
        cfg = ttk.LabelFrame(main, text="Engine & Voice", padding=12)
        cfg.pack(fill=tk.X, pady=(0, 10))

        # Engine radio buttons
        eng_row = ttk.Frame(cfg)
        eng_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(eng_row, text="Engine:", width=10).pack(side=tk.LEFT)
        ttk.Radiobutton(
            eng_row,
            text="Online Neural (edge-tts — Best Quality, Male/Female)",
            variable=self.engine_var,
            value="online",
            command=self._on_engine_change,
        ).pack(side=tk.LEFT, padx=(0, 14))
        ttk.Radiobutton(
            eng_row,
            text="Offline ONNX (Piper — No Internet)",
            variable=self.engine_var,
            value="offline",
            command=self._on_engine_change,
        ).pack(side=tk.LEFT)

        # Voice dropdown
        v_row = ttk.Frame(cfg)
        v_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(v_row, text="Voice:", width=10).pack(side=tk.LEFT)
        self.voice_combo = ttk.Combobox(
            v_row,
            textvariable=self.voice_var,
            state="readonly",
            width=48,
        )
        self.voice_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Offline model row
        off_row = ttk.Frame(cfg)
        off_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(off_row, text="Offline:", width=10).pack(side=tk.LEFT)
        ttk.Label(
            off_row,
            textvariable=self.offline_badge_var,
            font=("Segoe UI", 9),
        ).pack(side=tk.LEFT)
        self.dl_btn = ttk.Button(
            off_row,
            text="Download Offline Model (~73 MB)",
            command=self._on_download_offline,
        )
        self.dl_btn.pack(side=tk.RIGHT)

        # Speed & Pitch sliders
        ctrl_row = ttk.Frame(cfg)
        ctrl_row.pack(fill=tk.X)
        ttk.Label(ctrl_row, text="Speed:", width=10).pack(side=tk.LEFT)
        self.speed_lbl = ttk.Label(ctrl_row, text="1.00x", width=6)
        self.speed_scale = ttk.Scale(
            ctrl_row,
            from_=0.7,
            to=1.4,
            variable=self.speed_var,
            command=lambda _v: self.speed_lbl.config(text=f"{self.speed_var.get():.2f}x"),
        )
        self.speed_scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        self.speed_lbl.pack(side=tk.LEFT, padx=(0, 16))

        ttk.Label(ctrl_row, text="Pitch (Online):").pack(side=tk.LEFT)
        self.pitch_lbl = ttk.Label(ctrl_row, text="+0 Hz", width=7)
        self.pitch_scale = ttk.Scale(
            ctrl_row,
            from_=-30,
            to=30,
            variable=self.pitch_var,
            command=lambda _v: self.pitch_lbl.config(text=f"{int(self.pitch_var.get()):+d} Hz"),
        )
        self.pitch_scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 6))
        self.pitch_lbl.pack(side=tk.LEFT)

        # Text input frame
        txt_frame = ttk.LabelFrame(main, text="Bengali Text", padding=10)
        txt_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        txt_tools = ttk.Frame(txt_frame)
        txt_tools.pack(fill=tk.X, pady=(0, 6))
        ttk.Button(
            txt_tools,
            text="Insert Sample Bangla",
            command=self._insert_sample,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            txt_tools,
            text="Clear",
            command=lambda: self.text_box.delete("1.0", tk.END),
        ).pack(side=tk.LEFT)

        self.text_box = tk.Text(
            txt_frame,
            wrap=tk.WORD,
            font=("Nirmala UI", 12),
            height=8,
            undo=True,
        )
        self.text_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll = ttk.Scrollbar(txt_frame, orient=tk.VERTICAL, command=self.text_box.yview)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.text_box.configure(yscrollcommand=scroll.set)
        self.text_box.insert("1.0", SAMPLE_TEXT)

        # Action buttons
        btn_row = ttk.Frame(main)
        btn_row.pack(fill=tk.X, pady=(0, 6))

        self.speak_btn = ttk.Button(
            btn_row,
            text="Speak (Generate & Play)",
            command=self._on_speak,
        )
        self.speak_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.replay_btn = ttk.Button(
            btn_row,
            text="Replay",
            command=self._on_replay,
            state=tk.DISABLED,
        )
        self.replay_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.stop_btn = ttk.Button(
            btn_row,
            text="Stop",
            command=self._on_stop,
        )
        self.stop_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.save_btn = ttk.Button(
            btn_row,
            text="Save Audio...",
            command=self._on_save,
            state=tk.DISABLED,
        )
        self.save_btn.pack(side=tk.RIGHT)

        # Status bar
        status_bar = ttk.Frame(main)
        status_bar.pack(fill=tk.X)
        self.progress = ttk.Progressbar(status_bar, mode="indeterminate", length=140)
        self.progress.pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Label(
            status_bar,
            textvariable=self.status_var,
            font=("Segoe UI", 9),
            foreground="#333333",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        _ = pad

    def _refresh_voices(self) -> None:
        eng = self.engine_var.get()
        voices = ONLINE_VOICES if eng == "online" else OFFLINE_VOICES
        self._voice_map = {v.label: v for v in voices}
        labels = [v.label for v in voices]
        self.voice_combo["values"] = labels
        if labels:
            self.voice_var.set(labels[0])

        pitch_state = tk.NORMAL if eng == "online" else tk.DISABLED
        self.pitch_scale.configure(state=pitch_state)

    def _refresh_offline_status(self) -> None:
        paths = find_offline_model_paths()
        if paths is not None:
            self.offline_badge_var.set("Model Ready (bn_BD-google-medium)")
            self.dl_btn.configure(state=tk.DISABLED)
        else:
            self.offline_badge_var.set("Model not downloaded yet")
            self.dl_btn.configure(state=tk.NORMAL)

    def _on_engine_change(self) -> None:
        self._refresh_voices()

    def _insert_sample(self) -> None:
        self.text_box.delete("1.0", tk.END)
        self.text_box.insert("1.0", SAMPLE_TEXT)

    def _set_busy(self, busy: bool, msg: str) -> None:
        self.busy = busy
        self.status_var.set(msg)
        state = tk.DISABLED if busy else tk.NORMAL
        self.speak_btn.configure(state=state)
        if busy:
            self.progress.start(12)
        else:
            self.progress.stop()
            self._refresh_offline_status()

    def _on_download_offline(self) -> None:
        if self.busy:
            return
        self._set_busy(True, "Starting offline model download...")

        def worker() -> None:
            try:
                download_offline_model(
                    progress_cb=lambda m: self.root.after(0, self.status_var.set, m)
                )
                self.root.after(0, self._set_busy, False, "Offline model ready.")
            except Exception as exc:
                self.root.after(0, self._set_busy, False, "Download failed.")
                self.root.after(
                    0,
                    messagebox.showerror,
                    "Download Error",
                    f"Could not download offline model:\n{exc}",
                )

        threading.Thread(target=worker, daemon=True).start()

    def _on_speak(self) -> None:
        if self.busy:
            return
        text = self.text_box.get("1.0", tk.END).strip()
        if not text:
            messagebox.showwarning("Empty Text", "Please enter some Bengali text.")
            return

        voice = self._voice_map.get(self.voice_var.get())
        if voice is None:
            return

        if voice.engine == "offline" and find_offline_model_paths() is None:
            if messagebox.askyesno(
                "Offline Model Missing",
                "The offline Piper model (~73 MB) is not downloaded yet.\nDownload it now?",
            ):
                self._on_download_offline()
            return

        speed = float(self.speed_var.get())
        pitch_hz = int(self.pitch_var.get())
        self.player.stop()
        self._set_busy(True, f"Generating speech ({voice.engine})...")

        def worker() -> None:
            try:
                out_path = self.engine.synthesize(
                    text=text,
                    voice=voice,
                    speed=speed,
                    pitch_hz=pitch_hz,
                )
                self.root.after(0, self._on_synth_done, out_path)
            except Exception as exc:
                self.root.after(0, self._set_busy, False, "Generation failed.")
                self.root.after(
                    0,
                    messagebox.showerror,
                    "TTS Error",
                    f"Speech generation failed:\n{exc}",
                )

        threading.Thread(target=worker, daemon=True).start()

    def _on_synth_done(self, out_path: Path) -> None:
        self.last_audio_path = out_path
        self.replay_btn.configure(state=tk.NORMAL)
        self.save_btn.configure(state=tk.NORMAL)
        try:
            self.player.play(out_path)
            self._set_busy(False, f"Playing ({out_path.name}).")
        except Exception as exc:
            self._set_busy(False, f"Generated {out_path.name} (playback error).")
            messagebox.showwarning("Playback Warning", str(exc))

    def _on_replay(self) -> None:
        if self.last_audio_path and self.last_audio_path.exists():
            try:
                self.player.play(self.last_audio_path)
                self.status_var.set(f"Replaying ({self.last_audio_path.name}).")
            except Exception as exc:
                messagebox.showwarning("Playback Warning", str(exc))

    def _on_stop(self) -> None:
        self.player.stop()
        self.status_var.set("Stopped.")

    def _on_save(self) -> None:
        if not self.last_audio_path or not self.last_audio_path.exists():
            return
        ext = self.last_audio_path.suffix.lower()
        filetypes = (
            [("MP3 Audio", "*.mp3")] if ext == ".mp3" else [("WAV Audio", "*.wav")]
        )
        dest = filedialog.asksaveasfilename(
            title="Save Generated Speech",
            defaultextension=ext,
            filetypes=filetypes,
            initialfile=f"bangla_tts{ext}",
        )
        if dest:
            shutil.copy2(self.last_audio_path, dest)
            self.status_var.set(f"Saved to {Path(dest).name}")

    def _on_close(self) -> None:
        self.player.stop()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    BanglaTTSApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
