"""Keep the C heap from growing on the Brick (glibc). Each tape change makes and drops a few big pictures, many in
background threads; glibc kept what was freed in each thread's own pool, and Tape Deck grew by about 50 MB a change
until the Brick ran out of memory. Elsewhere these do nothing."""

import ctypes
import ctypes.util
import sys

M_ARENA_MAX = -8  # mallopt's setting for how many pools the threads share

_libc = None


def _c():
    global _libc
    if _libc is None:
        _libc = False
        if sys.platform.startswith("linux"):
            try:
                libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
                if hasattr(libc, "mallopt") and hasattr(libc, "malloc_trim"):
                    _libc = libc
            except OSError:
                pass
    return _libc


def tame():
    """At the start, before the threads: two pools for them all, not one each."""
    libc = _c()
    if libc:
        libc.mallopt(M_ARENA_MAX, 2)


def trim():
    """Give back to the system what has been freed (in a background thread: ctypes lets the frames go on)."""
    libc = _c()
    if libc:
        libc.malloc_trim(0)
