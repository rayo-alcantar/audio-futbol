"""Independent optional audio downloads from a fixed GitHub release."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import tempfile
from urllib.request import urlopen
from zipfile import ZIP_STORED, ZipFile

from audiofutbol.engine.updater import GITHUB_RELEASES_URL, safe_extract_zip

BASE_URL = f"{GITHUB_RELEASES_URL}/download/audios"
FOLDERS = {"cabina": "voces", "frases": "audios_generados"}
LABELS = {"cabina": "Voces de la cabina", "frases": "Frases pregrabadas del relator"}
LIMIT = 350_000_000
TRACKS_PER_PACK = 23
CROWD_FOLDERS = {f"tribunas-{n:02}": f"tribunas/{n:02}" for n in range(1, 13)}


def crowd_keys(count: int) -> list[str]:
    return list(CROWD_FOLDERS)[:count]


def crowd_names(key: str) -> list[str]:
    first = list(CROWD_FOLDERS).index(key) + 1
    return [f"track{first + i * len(CROWD_FOLDERS):02}.ogg" for i in range(TRACKS_PER_PACK)]


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def valid_path(key: str, name: str) -> bool:
    if not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)?", name):
        return False
    if any(part.endswith(".") or Path(part).is_reserved() for part in name.split("/")):
        return False
    if key in CROWD_FOLDERS:
        return name in crowd_names(key)
    if key == "cabina":
        return "/" not in name and name.endswith((".onnx", ".onnx.json", ".txt"))
    return name in {"indice.json", "indice.txt", "LEEME.txt"} or (
        "/" in name and name.endswith((".wav", ".ogg", ".mp3"))
    )


@dataclass(frozen=True)
class Pack:
    key: str
    version: int
    size: int
    sha256: str
    files: dict[str, str]

    def __post_init__(self) -> None:
        if (self.key not in (FOLDERS | CROWD_FOLDERS) or type(self.version) is not int or self.version < 1
                or type(self.size) is not int or not 0 < self.size <= LIMIT
                or not isinstance(self.files, dict) or not 0 < len(self.files) <= 2000
                or len({n.casefold() for n in self.files}) != len(self.files)
                or not all(valid_path(self.key, n) for n in self.files)
                or not all(re.fullmatch("[a-f0-9]{64}", h) for h in [self.sha256, *self.files.values()])):
            raise ValueError("Invalid audio manifest")
        if self.key in CROWD_FOLDERS and (
            self.size > 100_000_000 or set(self.files) != set(crowd_names(self.key))
        ):
            raise ValueError("Invalid crowd pack")

    @property
    def folder(self) -> str:
        return (FOLDERS | CROWD_FOLDERS)[self.key]

    def current(self, root: Path) -> bool:
        folder = root.resolve() / self.folder
        for name, checksum in self.files.items():
            path = folder / name
            if not path.is_file() or path.resolve() != path or digest(path) != checksum:
                return False
        return True


def pending(root: Path, enabled: list[str]) -> list[Pack]:
    if not enabled:
        return []
    catalog = "tribunas" if enabled[0] in CROWD_FOLDERS else "audios"
    with urlopen(f"{BASE_URL}/{catalog}.json", timeout=10) as response:
        data = json.loads(response.read(512_000))
    if data["schema"] != 1:
        raise ValueError("Unknown manifest format")
    packs = [Pack(key, **data["packs"][key]) for key in enabled]
    return [pack for pack in packs if not pack.current(root)]


def install(root: Path, pack: Pack, progress: Callable[[int], None] | None = None) -> Path | None:
    """Stage on the same volume. Retain replaced recordings and roll back failed writes."""
    with tempfile.TemporaryDirectory(dir=root, prefix=".audio-") as tmp:
        archive = Path(tmp) / "pack.zip"
        url = f"{BASE_URL}/audios-{pack.key}.zip"
        milestone = 25
        with urlopen(url, timeout=45) as response, archive.open("wb") as output:
            while block := response.read(256 * 1024):
                if output.tell() + len(block) > pack.size:
                    raise ValueError("Oversized download")
                output.write(block)
                if progress and milestone < 100 and output.tell() * 100 >= pack.size * milestone:
                    progress(milestone)
                    milestone += 25
        if archive.stat().st_size != pack.size or digest(archive) != pack.sha256:
            raise ValueError("Invalid audio download")
        expected = {f"{pack.folder}/{n}" for n in pack.files}
        with ZipFile(archive) as zf:
            if (len(zf.namelist()) != len(expected) or set(zf.namelist()) != expected
                    or sum(i.file_size for i in zf.infolist()) > LIMIT
                    or (pack.key in CROWD_FOLDERS and any(
                        i.file_size > 24_000_000 or i.compress_type != ZIP_STORED for i in zf.infolist()
                    ))):
                raise ValueError("Unexpected archive contents")
        stage = Path(tmp) / "stage"
        safe_extract_zip(archive, stage)
        if not pack.current(stage):
            raise ValueError("Invalid audio files")
        if pack.key in CROWD_FOLDERS:
            for name in pack.files:
                with (stage / pack.folder / name).open("rb") as stream:
                    header = stream.read(64)
                if not header.startswith(b"OggS") or header[28:35] != b"\x01vorbis":
                    raise ValueError("Invalid crowd recording")
        folder = root / pack.folder
        backup = None
        changes: list[tuple[Path, Path | None]] = []
        try:
            for name, checksum in pack.files.items():
                target = folder / name
                if target.resolve() != root.resolve() / pack.folder / name:
                    raise ValueError("Unexpected audio destination")
                previous = None
                if target.exists():
                    if not target.is_file():
                        raise ValueError("Invalid audio destination")
                    if digest(target) == checksum:
                        continue
                    if backup is None:
                        backup = Path(tempfile.mkdtemp(dir=root, prefix=f"respaldo-{pack.key}-"))
                    previous = backup / name
                    previous.parent.mkdir(parents=True, exist_ok=True)
                    target.replace(previous)
                changes.append((target, previous))
                target.parent.mkdir(parents=True, exist_ok=True)
                (stage / pack.folder / name).replace(target)
        except Exception:
            for target, previous in reversed(changes):
                if previous:
                    previous.replace(target)
                else:
                    target.unlink(missing_ok=True)
            raise
        return backup
