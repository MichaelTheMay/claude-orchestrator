"""Desktop notifications + completion sound for session lifecycle events."""
from __future__ import annotations

import math
import shutil
import struct
import subprocess
import tempfile
import wave
from pathlib import Path


def _generate_tone(path: Path, freq: float, duration: float = 0.25, sample_rate: int = 22050) -> None:
    """Generate a short sine-wave WAV at the given frequency."""
    n_samples = int(duration * sample_rate)
    amplitude = 16000
    fade = min(0.02, duration / 4)
    fade_samples = int(fade * sample_rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            # Linear fade in/out to avoid clicks
            env = 1.0
            if i < fade_samples:
                env = i / fade_samples
            elif i > n_samples - fade_samples:
                env = (n_samples - i) / fade_samples
            sample = int(amplitude * env * math.sin(2 * math.pi * freq * i / sample_rate))
            frames += struct.pack("<h", sample)
        wf.writeframes(bytes(frames))


class Notifier:
    """Emits desktop notifications via notify-send and short tones via paplay/aplay."""

    def __init__(self, sound_enabled: bool = True):
        self.sound_enabled = sound_enabled
        self.notify_send = shutil.which("notify-send")
        self.paplay = shutil.which("paplay")
        self.aplay = shutil.which("aplay")

        # Prepare assets directory + tone files (lazy-generated, cached on disk)
        self._assets_dir = Path(tempfile.gettempdir()) / "conductor-sounds"
        self._assets_dir.mkdir(parents=True, exist_ok=True)
        self._sounds = {
            "done": self._assets_dir / "done.wav",
            "error": self._assets_dir / "error.wav",
        }
        try:
            if not self._sounds["done"].exists():
                _generate_tone(self._sounds["done"], freq=880.0, duration=0.25)
            if not self._sounds["error"].exists():
                _generate_tone(self._sounds["error"], freq=220.0, duration=0.35)
        except Exception:
            pass

    def notify(self, title: str, body: str, urgency: str = "normal") -> None:
        if not self.notify_send:
            return
        try:
            subprocess.Popen(
                [self.notify_send, "-u", urgency, title, body],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass

    def play_sound(self, kind: str = "done") -> None:
        if not self.sound_enabled:
            return
        path = self._sounds.get(kind)
        if not path or not path.exists():
            return
        player = self.paplay or self.aplay
        if not player:
            return
        try:
            subprocess.Popen(
                [player, str(path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass
