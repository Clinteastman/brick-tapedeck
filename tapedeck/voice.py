"""Search by voice, all on this machine: the sound never leaves it and is not kept.

The microphone is only open between a press and the end of what is said. Needs the
Whistle speech model and its small program in vendor/voice.
"""

import array
import json
import math
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

IDLE, LISTENING, THINKING = "idle", "listening", "thinking"
RATE, KEEP = 48000, 3  # the microphone's rate, and one sample in three is kept: 16 kHz
CHUNK = RATE // 10
SPEECH = -38.0  # louder than this is someone talking (dB)
QUIET_END = 10  # this many quiet tenths of a second after talking end it
NOTHING = 40  # tenths of a second to wait for someone to start
LONGEST = 80
STUCK = 12.0  # a microphone that gives nothing at all is closed after this
MOST_WORDS = 1000
PREFIX = "tapedeck-voice-"
RECORD = ("arecord", "-q", "-D", "hw:0,0", "-f", "S16_LE", "-r", str(RATE), "-c", "2", "-t", "raw")


def tidy(text):
    """A search from what was heard."""
    words = " ".join(text.split()).strip(" .,!?;:\"")
    return "".join(c for c in words if c.isprintable())[:40].strip()


def loudness(samples):
    """In dB, where 0 is the loudest there can be."""
    if not samples:
        return -96.0
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    return 20 * math.log10(max(rms, 0.5) / 32768)


class Voice:
    def __init__(self, folder, record=subprocess.Popen, think=None, found=shutil.which):
        here = Path(folder) / "vendor" / "voice"
        self.program, self.model = here / "cactus", here / "whistle.cact"
        self._record, self._think, self._found = record, think or self._ask, found
        self._worker = self._child = None
        for old in Path(tempfile.gettempdir()).glob(PREFIX + "*"):
            shutil.rmtree(old, ignore_errors=True)  # left by a hard stop
        self.state = IDLE
        self.level = 0.0
        self.words = []
        self._heard = queue.Queue()
        self._turn = 0
        self._lock = threading.Lock()
        self._end = threading.Event()

    @property
    def installed(self):
        return self.program.exists() and self.model.exists() and bool(self._found(RECORD[0]))

    def favour(self, names):
        """Names that are likely to be said."""
        out = dict.fromkeys(" ".join(n.split()) for n in names if isinstance(n, str) and n.strip())
        self.words = [n for n in out if len(n) <= 60][:MOST_WORDS]

    def start(self):
        if self.state != IDLE or (self._worker and self._worker.is_alive()):
            return
        self._turn += 1
        self.state, self.level, self._end = LISTENING, 0.0, threading.Event()
        self._worker = threading.Thread(target=self._work, args=(self._turn, self._end, list(self.words)), daemon=True)
        self._worker.start()

    def finish(self):
        """Said enough: work out what was heard so far."""
        self._end.set()

    def cancel(self):
        with self._lock:
            self._turn += 1
            self._end.set()
            self.state, self.level = IDLE, 0.0
            child = self._child
        if child:
            child.kill()

    def close(self):
        """For quitting: nothing is left running, and no sound is left behind."""
        self.cancel()
        if self._worker:
            self._worker.join(2)

    def _ask(self, command, timeout, **options):
        options.pop("capture_output")
        with self._lock:
            if self._end.is_set() and self.state == IDLE:
                raise OSError("cancelled")
            child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **options)
            self._child = child
        try:
            out, _ = child.communicate(timeout=timeout)
        finally:
            child.kill()
            child.wait()
            with self._lock:
                self._child = None
        return subprocess.CompletedProcess(command, child.returncode, stdout=out)

    def poll(self):
        """(text, problem) when there is an answer, else None. For the screen's thread."""
        while not self._heard.empty():
            turn, text, problem = self._heard.get()
            if turn == self._turn:
                self.state, self.level = IDLE, 0.0
                return text, problem
        return None

    def _work(self, turn, end, words):
        text, problem = "", ""
        try:
            sound, spoke = self._listen(turn, end)
            if turn != self._turn:
                return
            if not spoke:
                problem = "Did not hear anything."
            else:
                with self._lock:
                    if turn != self._turn:
                        return
                    self.state = THINKING
                text = tidy(self._understand(sound, words))
                problem = "" if text else "Could not make that out."
        except (OSError, ValueError, subprocess.SubprocessError):
            problem = "The microphone could not be used."
        finally:
            self._heard.put((turn, text, problem))

    def _listen(self, turn, end):
        sound, spoke, quiet = array.array("h"), False, 0
        mic = self._record(list(RECORD), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        watch = threading.Timer(STUCK, mic.kill)
        watch.daemon = True
        watch.start()
        try:
            for n in range(LONGEST):
                data = mic.stdout.read(CHUNK * 4)
                if turn != self._turn or end.is_set():
                    break
                if len(data) < CHUNK * 4:
                    raise OSError("no sound from the microphone")
                both = array.array("h")
                both.frombytes(data)
                left = both[::2]
                part = array.array("h", [(a + b + c) // KEEP for a, b, c in zip(left[::3], left[1::3], left[2::3])])
                sound += part
                db = loudness(part)
                self.level = min(1.0, max(0.0, (db + 60) / 50))
                if db > SPEECH:
                    spoke, quiet = True, 0
                else:
                    quiet += 1
                if (spoke and quiet >= QUIET_END) or (not spoke and n + 1 >= NOTHING):
                    break
        finally:
            watch.cancel()
            mic.kill()
            mic.stdout.close()
            mic.wait()
        return sound, spoke

    def _understand(self, sound, words):
        with tempfile.TemporaryDirectory(prefix=PREFIX, ignore_cleanup_errors=True) as folder:
            clip, favour = os.path.join(folder, "clip.wav"), os.path.join(folder, "words.txt")
            with wave.open(clip, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE // KEEP)
                w.writeframes(sound.tobytes())
            command = [str(self.program), "--model", str(self.model), "--audio", clip, "--audio-language", "en"]
            if words:
                Path(favour).write_text("\n".join(words) + "\n", encoding="utf-8")
                command += ["--audio-keywords", favour]
            done = self._think(
                command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=20
            )
        for line in reversed(done.stdout.splitlines()):
            if line.lstrip().startswith("{"):
                got = json.loads(line).get("text")
                return got if isinstance(got, str) else ""
        raise ValueError("no answer from the speech program")
