"""Makes the deck's key sounds in art/sounds from Freesound previews:  python tools/make_sounds.py RAW

RAW is a folder of Freesound's public previews, each saved as <sound id>.mp3. The sounds,
their makers and their CC0 licence are in art/sounds/CREDITS.md. Needs ffmpeg and numpy;
the app itself needs neither.

Each clip is cut to just the sound, and they are levelled to sit evenly together: the
clicks by their loudest moment, the whirrs by their average. The whirrs loop, so each
ends with its own start faded in, and they repeat without a click.
"""

import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "art" / "sounds"
RATE = 22050  # small, and plenty for a click on the Brick's speaker
CLICK, WHIRR, PEAK = -15.0, -34.0, -1.0  # dBFS: a click's loudest 30 ms, a whirr's average (well under the clicks: it goes on), and never above

# name: (Freesound id, start, end or loop length in seconds, kind)
CLIPS = {
    "play": ("624637", 0.05, 0.50, "click"),
    "stop": ("132029", 6.10, 6.86, "click"),
    "eject": ("680833", 0.05, 0.95, "click"),
    "insert": ("680833", 4.30, 5.05, "click"),
    "ffwd": ("858323", 2.0, 1.5, "loop"),
    "rewind": ("858323", 7.5, 1.5, "loop"),
}


def load(path):
    made = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE), "-af", "highpass=f=50", "-f", "f32le", "-"],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(made.stdout, dtype=np.float32).astype(np.float64)


def click(x, start, end):
    """From just before it starts to its end, faded out."""
    y = x[int(start * RATE) : int(end * RATE)].copy()
    loud = np.abs(y)
    begin = max(0, int(np.argmax(loud > loud.max() * 10 ** (-30 / 20))) - int(0.008 * RATE))
    y = y[begin:]
    y[: int(0.003 * RATE)] *= np.linspace(0, 1, int(0.003 * RATE))
    tail = int(0.06 * RATE)
    y[-tail:] *= np.linspace(1, 0, tail) ** 2
    return y


def loop(x, start, length, overlap=0.25):
    """length seconds that repeat smoothly: the start is faded into the bit after the end."""
    s, n, o = int(start * RATE), int(length * RATE), int(overlap * RATE)
    y = x[s : s + n].copy()
    w = np.linspace(0, 1, o)
    y[:o] = y[:o] * np.sqrt(w) + x[s + n : s + n + o] * np.sqrt(1 - w)
    return y


def level(y, kind):
    y = y - y.mean()
    if kind == "click":
        win = int(0.03 * RATE)
        loudest = np.sqrt(np.convolve(y**2, np.ones(win) / win, "valid").max())
        y = y * 10 ** (CLICK / 20) / loudest
    else:
        y = y * 10 ** (WHIRR / 20) / np.sqrt((y**2).mean())
    peak = np.abs(y).max()
    return y * min(1.0, 10 ** (PEAK / 20) / peak)


def write(path, y):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(y, -1, 1) * 32767).round().astype("<i2").tobytes())


def main(raw):
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (sound, start, end, kind) in CLIPS.items():
        x = load(Path(raw) / f"{sound}.mp3")
        y = level(click(x, start, end) if kind == "click" else loop(x, start, end), kind)
        write(OUT / f"{name}.wav", y)
        win = int(0.03 * RATE)
        loud = 10 * np.log10(np.convolve(y**2, np.ones(win) / win, "valid").max())
        print(f"{name}.wav  {len(y) / RATE:.2f} s  peak {20 * np.log10(np.abs(y).max()):.1f}  loudest 30 ms {loud:.1f} dBFS")


if __name__ == "__main__":
    main(sys.argv[1])
