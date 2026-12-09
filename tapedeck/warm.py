"""Make and keep the see-through shells' looks with no screen, then stop: for an install, with Tape Deck closed, so
that its first run has them all (made while it runs, they take about a minute on a Brick, and a tape that goes in
before its looks are made goes in plain)."""

import time

import pygame

from . import heap, pixels
from .cassette import Cassette
from .ui import H, SCALE, W


def premake(art, cache, say=print):
    """Make the looks not kept yet in cache. Returns 0, or 1 if any could not be made."""
    pixels.FRAME = pygame.Surface((W, H), pygame.SRCALPHA, 32)  # the GPU path's layout, as the app has it
    tape = Cassette(art, SCALE, cache)
    tape.idle = True  # nothing else is running: as quick as it can
    shells, sizes, tried = art / "shells", tape._sizes(0.0), set()
    began, made, failed = time.monotonic(), 0, 0
    while True:
        spec = tape._unkept(shells, sizes, tried)
        if spec is None:
            break
        tried.add(spec["name"])
        try:
            tape._stills_of(spec, 0.0, hold=False)
            made += 1
            say(f"premake: {spec['name']}")
        except Exception as e:  # made when it is wanted instead, where an error shows
            failed += 1
            say(f"premake: {spec['name']} failed: {e}")
        heap.trim()
    say(f"premake: {made} made, {failed} failed, in {time.monotonic() - began:.0f} s")
    return 1 if failed else 0
