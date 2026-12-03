"""Fetches the extra programs from the people who make them, when asked to.

Only these exact files are ever kept: each is checked against its fingerprint first.
"""

import hashlib
import http.client
import os
import platform
import queue
import ssl
import sys
import tarfile
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

BLOCK = 64 * 1024
WAIT = 20
HF = "https://huggingface.co/Cactus-Compute"
GH = "https://github.com"


@dataclass(frozen=True)
class File:
    to: str  # in the vendor folder
    url: str
    size: int
    sha256: str
    inside: tuple = ()  # for a .tar.gz: the (name, size, sha256) of the one file wanted from it

    @property
    def kept(self):
        """The size and fingerprint of what is kept."""
        return self.inside[1:] if self.inside else (self.size, self.sha256)


@dataclass(frozen=True)
class Extra:
    name: str
    what: str
    files: tuple

    @property
    def size(self):
        return sum(f.size for f in self.files)


EXTRAS = (
    Extra(
        "Music on the Brick",
        "Makes the Brick a speaker. Sendspin 1.0.1, Apache 2.0",
        (
            File(
                "sendspin-cli",
                f"{GH}/Sendspin/sendspin-cpp-cli/releases/download/v1.0.1/sendspin-cli-1.0.1-linux-arm64.tar.gz",
                1480517,
                "5d3c84394dd2af0b40bfdcf6473b08209747485cec602d34eedd46421da4a4f6",
                (
                    "sendspin-cli-1.0.1-linux-arm64/usr/local/bin/sendspin-cli",
                    3336664,
                    "b8070d85521fb975605201fe78f4baec1e2085baf560262e359f895e5601db2d",
                ),
            ),
        ),
    ),
    Extra(
        "Search by voice",
        "Works on the Brick itself. Cactus and Whistle, Apache 2.0",
        (
            File(
                "voice/cactus",
                f"{HF}/cactus/resolve/d5ad8824d2f5305114f9b2eceb1e7c682b4edfc1/releases/4.2.2/linux-arm64/cactus",
                1647680,
                "8091281af441f5c3b8dfa284a5b68df42ed92bb46628d14d2b5d5c6ba7352fee",
            ),
            File(
                "voice/whistle.cact",
                f"{HF}/whistle/resolve/88cb00eeb8928ddbcd410b491584f938ba030b07/whistle.cact",
                16919407,
                "b6e02f048568ac5d01a2042556c658061e699acbc0aa2a1439f52f3d461dffeb",
            ),
        ),
    ),
    Extra(
        "Away from home",
        "Needs your own tunnel. cloudflared 2026.11.2, Apache 2.0",
        (
            File(
                "cloudflared",
                f"{GH}/cloudflare/cloudflared/releases/download/2026.11.2/cloudflared-linux-arm64",
                37820665,
                "04a7b7f08bce85d56b26ffe1fdbfbb21a074495a363d16f0783c40e25b5c5281",
            ),
        ),
    ),
)


def _remove(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


class Problem(Exception):
    pass


class Stopped(Exception):
    pass


class Extras:
    def __init__(self, folder, opener=urllib.request.urlopen, machine=platform.machine, extras=EXTRAS):
        self.folder = Path(folder) / "vendor"
        self.extras = extras
        self.possible = machine() in ("aarch64", "arm64")
        self._open = opener
        self._worker = None
        self._stop = threading.Event()
        self._going = None  # the extra on its way
        self._got = 0
        self._ended = queue.Queue()
        self._states = {}
        for old in self.folder.glob("**/*.part"):
            _remove(old)  # left by a hard stop
        self._look()

    def _look(self):
        """What is here already. Asked once, then after each download: the card is slow."""
        for e in self.extras:
            sizes = [self._size(f) for f in e.files]
            if all(s == f.kept[0] for s, f in zip(sizes, e.files)):
                self._states[e.name] = "Have it"
            else:
                self._states[e.name] = "Update" if all(s is not None for s in sizes) else ""

    def _size(self, file):
        try:
            return (self.folder / file.to).stat().st_size
        except OSError:
            return None

    def have(self):
        """How many are here."""
        return sum(bool(s) for s in self._states.values())

    def rows(self):
        """(name, state, what it is) for each."""
        out = []
        for e in self.extras:
            words = self._states[e.name] or f"Get {max(1, round(e.size / 1e6))} MB"
            if e is self._going:
                words = f"{min(99, self._got * 100 // e.size)}%"
            out.append((e.name, words, e.what))
        return out

    def can(self, n):
        """What A does on this one."""
        e = self.extras[n]
        return "Stop" if e is self._going else "" if self._going or self._states[e.name] == "Have it" else "Get"

    def press(self, n):
        """Get one, or stop getting it. Returns something to say, or None."""
        e = self.extras[n]
        if self._going is e:
            self._stop.set()
            return "Stopping."
        if self._going:
            return "One at a time."
        if self._states[e.name] == "Have it":
            return "You have this one."
        self._going, self._got, self._stop = e, 0, threading.Event()
        self._worker = threading.Thread(target=self._get, args=(e, self._stop), daemon=True)
        self._worker.start()
        return None

    def poll(self):
        """What to say about one that has ended, or None."""
        try:
            e, problem = self._ended.get_nowait()
        except queue.Empty:
            return None
        self._going = None
        self._look()
        return problem or f"{e.name} is ready."

    def close(self):
        self._stop.set()
        if self._worker:
            self._worker.join(2)

    # its own thread

    def _get(self, e, stop):
        problem = ""
        done = []
        try:
            for f in e.files:
                done.append((f, self._fetch(f, stop)))
            for f, part in done:  # all or nothing
                os.replace(part, self.folder / f.to)
        except Stopped:
            problem = "Stopped. Nothing was changed."
        except Problem as err:
            problem = str(err)
        except urllib.error.HTTPError:
            problem = "Its maker has moved it. Look for a newer Tape Deck."
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError):
            problem = "Could not download it. Check the wifi, then press A to try again."
            if isinstance(getattr(sys.exc_info()[1], "reason", None), ssl.SSLCertVerificationError):
                problem = "Could not be sure who it is from. Check the Brick's clock."
        except (OSError, tarfile.TarError, EOFError) as err:
            problem = f"Could not keep it: {getattr(err, 'strerror', None) or err}."
        except Exception as err:  # whatever it is, the others must still work
            problem = f"That did not work: {err}."
        for f in e.files:
            for end in (".part", ".tgz.part"):
                _remove(self.folder / (f.to + end))
        self._ended.put((e, problem))

    def _fetch(self, f, stop):
        part = self.folder / (f.to + ".part")
        part.parent.mkdir(parents=True, exist_ok=True)
        first = self.folder / (f.to + ".tgz.part") if f.inside else part
        request = urllib.request.Request(f.url, headers={"User-Agent": "TapeDeck"})
        with self._open(request, timeout=WAIT) as reply:
            self._copy(reply, first, f.size, f.sha256, stop, count=True)
        if f.inside:
            name, size, sha256 = f.inside
            with tarfile.open(first, "r:gz") as tar:
                try:
                    inner = tar.extractfile(name)
                except KeyError:
                    inner = None
                if inner is None:
                    raise Problem("It was not the file expected, so it was not kept.")
                with inner:
                    self._copy(inner, part, size, sha256, stop)
        part.chmod(0o755)
        return part

    def _copy(self, source, to, size, sha256, stop, count=False):
        """Copy exactly the bytes expected, or raise."""
        seen, total = hashlib.sha256(), 0
        with open(to, "wb") as out:
            while block := source.read(BLOCK):
                if stop.is_set():
                    raise Stopped
                total += len(block)
                if total > size:
                    break
                seen.update(block)
                out.write(block)
                if count:
                    self._got += len(block)
            out.flush()
            os.fsync(out.fileno())
        if total < size:
            raise Problem("The download was cut short. Press A to try again.")
        if total != size or seen.hexdigest() != sha256:
            raise Problem("It was not the file expected, so it was not kept.")
