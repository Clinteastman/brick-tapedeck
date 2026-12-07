"""brick-ui's native core: the looks' pixel work in C (_bui_native.c), loaded with ctypes. Optional.

Python keeps the logic and layout; the full-frame passes run in C when a library for this machine is here and
passes its self-check, and in the pygame code they replace when not. Apps never call this: the looks do.

- Which library: BRICK_UI_NATIVE, if set, is a path to one, or "none" for pure Python. Otherwise
  brick_ui/native/_bui_native-<machine>.so (.dll on Windows), <machine> one of aarch64, armv7hf, x86_64.
- `status()` says which path is in use ("C (aarch64)" or "pure Python (why)"); it is logged once, at INFO on the
  "brick_ui" logger, the first time a look asks.
- Threads: `threads()` is 1. While frames are late (the Pacer tells it: `late()`, 3 in a row) it is 2,
  back to 1 after ON_TIME frames on time. The Brick's 4 cores share one clock, so more threads cost battery:
  they are only for a frame that would miss its slot. 4 never paid on the Brick (measured Dec 2026).
- Each look checks its own C against its pygame code once (self-check) before using it, and goes on in Python
  if they do not agree.
"""

from __future__ import annotations

import ctypes
import logging
import os
import platform
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = 1  # the C's bn_version() this Python expects
ON_TIME = 60  # frames on time before going back to one thread
LATE_IN_A_ROW = 3  # late frames in a row before a second thread
LOG = logging.getLogger("brick_ui")

_lib = None
_why = None  # why there is no library (for status())
_tried = False
_logged = False
_threads = 1
_on_time = 0
_late = 0
_failed: set = set()  # kernels whose self-check failed
_checks: dict = {}  # kernel: its self-check passed (run once)


def machine() -> str:
    """This machine's name as the libraries are named: aarch64, armv7hf, x86_64 (or what platform says)."""
    m = platform.machine().lower()
    if m in ("aarch64", "arm64"):
        return "aarch64"
    if m.startswith("armv7") or m in ("armhf", "arm"):
        return "armv7hf"
    if m in ("x86_64", "amd64"):
        return "x86_64"
    return m


def library_path() -> Path:
    ext = ".dll" if sys.platform == "win32" else ".dylib" if sys.platform == "darwin" else ".so"
    return HERE / ("_bui_native-%s%s" % (machine(), ext))


def _signatures(lib) -> None:
    P, I = ctypes.c_void_p, ctypes.c_int
    lib.bn_version.restype = I
    lib.vfd_lit.argtypes = [P, I, P, I, P, I, P, I, I, I, I, I, I, I]
    lib.vfd_near.argtypes = [P, I, P, I, I, I, I, I]
    lib.vfd_far.argtypes = [P, I, P, I, I, I, I, I, I]
    lib.vfd_comb.argtypes = [P, I, P, I, I, I, P, I, P, I, I, I, I, I, I]
    lib.vfd_out.argtypes = [P, I, P, I, P, I, I, I, I, I, I, I, I, I, I, I, I]
    lib.vfd_whole.argtypes = [P, I, I, I, P, I, P, I, I, I, P, I, P, I, P, I, P, I, I, I, I, I, I, I, I]
    for name in ("vfd_lit", "vfd_near", "vfd_far", "vfd_comb", "vfd_out", "vfd_whole"):
        getattr(lib, name).restype = I


def lib():
    """The loaded library, or None (pure Python)."""
    global _lib, _why, _tried
    if _tried:
        return _lib
    _tried = True
    want = os.environ.get("BRICK_UI_NATIVE", "")
    if want.lower() == "none":
        _why = "BRICK_UI_NATIVE=none"
        return None
    path = Path(want) if want else library_path()
    if not path.is_file():
        _why = "no %s" % path.name
        return None
    try:
        got = ctypes.CDLL(str(path))
        _signatures(got)
        if got.bn_version() != VERSION:
            _why = "%s is version %d, not %d" % (path.name, got.bn_version(), VERSION)
            return None
    except (OSError, AttributeError) as e:
        _why = "%s did not load: %s" % (path.name, e)
        return None
    _lib = got
    return _lib


def status() -> str:
    """Which path the looks' pixel work takes: "C (aarch64)" or "pure Python (why)"."""
    if lib() is None:
        return "pure Python (%s)" % _why
    off = ", self-check failed: %s" % ", ".join(sorted(_failed)) if _failed else ""
    return "C (%s%s)" % (machine(), off)


def log_status() -> None:
    global _logged
    if not _logged:
        _logged = True
        LOG.info("brick-ui native: %s", status())


def usable(kernel: str) -> bool:
    """Whether the C for kernel (a look's name) may be used: the library is here and its self-check did not fail."""
    log_status()
    return lib() is not None and kernel not in _failed


def checked(kernel: str, check) -> bool:
    """Whether kernel's self-check passed: check() is run the first time only (it calls failed() to say why not)."""
    if kernel not in _checks:
        _checks[kernel] = False  # a check that raises counts as failed
        _checks[kernel] = bool(check()) and kernel not in _failed
    return _checks[kernel]


def failed(kernel: str, why: str) -> None:
    """A look's self-check found its C and its pygame code differ: use Python for it from now on."""
    _failed.add(kernel)
    LOG.warning("brick-ui native: %s self-check failed (%s); using pure Python for it", kernel, why)


def threads() -> int:
    return _threads


def late(is_late: bool) -> None:
    """Called once a moving frame: whether the last frame missed its slot. LATE_IN_A_ROW late frames: 2 threads;
    ON_TIME frames on time: back to 1. (One late frame is often the system, not the frame's own work.)"""
    global _threads, _on_time, _late
    if is_late:
        _late += 1
        _on_time = 0
        if _late >= LATE_IN_A_ROW:
            _threads = 2
        return
    _late = 0
    if _threads > 1:
        _on_time += 1
        if _on_time >= ON_TIME:
            _threads, _on_time = 1, 0


def reset(env: str | None = None) -> None:
    """Load again (tests): env sets BRICK_UI_NATIVE first ("none" for pure Python), None leaves it."""
    global _lib, _why, _tried, _logged, _threads, _on_time, _late
    if env is not None:
        os.environ["BRICK_UI_NATIVE"] = env
    _lib, _why, _tried, _logged, _threads, _on_time, _late = None, None, False, False, 1, 0, 0
    _failed.clear()
    _checks.clear()


def addr(surf) -> int:
    """The address of a surface's pixels (it must stay alive and unlocked-safe for the call: plain surfaces)."""
    return surf._pixels_address


def fits(surf) -> bool:
    """Whether a surface can be worked on in place: 32 bits a pixel, no per-pixel alpha."""
    import pygame

    return surf.get_bitsize() == 32 and not surf.get_flags() & pygame.SRCALPHA


def difference(a, b) -> tuple[int, float]:
    """(largest, mean) difference of two surfaces' RGB, for small self-check frames (no numpy needed)."""
    import pygame

    x, y = pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(b, "RGB")
    d = [abs(p - q) for p, q in zip(x, y)]
    return max(d), sum(d) / len(d)
