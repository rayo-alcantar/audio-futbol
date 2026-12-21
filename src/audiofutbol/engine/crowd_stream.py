"""Stream one optional stadium recording at a time through SDL_mixer."""

from __future__ import annotations

import logging
from pathlib import Path
import random
from typing import Any

from audiofutbol.engine.audio_packs import CROWD_FOLDERS, crowd_keys, crowd_names


def recordings(root: Path, count: int) -> list[Path]:
    paths = []
    root = root.resolve()
    for key in crowd_keys(count):
        folder = root / CROWD_FOLDERS[key]
        for name in crowd_names(key):
            path = folder / name
            if path.is_file() and path.resolve() == path:
                paths.append(path)
    return paths


class CrowdStream:
    """Use a shuffle bag, without loading long recordings into the SFX cache."""

    def __init__(self, music: Any, event: int, paths: list[Path], volume: float) -> None:
        self.music = music
        self.event = event
        self.paths = paths
        self.volume = volume
        self.remaining: list[Path] = []
        self.last: Path | None = None
        self.current: Path | None = None

    def suspend(self) -> None:
        if self.current is not None:
            self.current = None
            try:
                self.music.set_endevent()
                self.music.stop()
                self.music.unload()
            except Exception:
                logging.getLogger("audiofutbol").warning("Could not close the crowd stream")

    def play_next(self) -> bool:
        self.suspend()
        while self.paths:
            if not self.remaining:
                self.remaining = self.paths.copy()
                random.shuffle(self.remaining)
                if len(self.remaining) > 1 and self.remaining[-1] == self.last:
                    self.remaining[0], self.remaining[-1] = self.remaining[-1], self.remaining[0]
            path = self.remaining.pop()
            try:
                self.music.load(str(path))
                self.current = path
                self.music.set_endevent(self.event)
                self.music.set_volume(self.volume)
                self.music.play()
                self.last = path
                return True
            except Exception:
                logging.getLogger("audiofutbol").warning("Skipping crowd track %s", path.name)
                self.suspend()
                self.paths.remove(path)
        return False
