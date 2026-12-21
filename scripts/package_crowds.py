"""Validate the original community ZIP and split its Vorbis streams into stable packs."""

from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZipInfo

from audiofutbol.engine.audio_packs import CROWD_FOLDERS, Pack, crowd_names, digest


def audio_only(data: bytes) -> bytes:
    if not data.startswith(b"OggS"):
        raise ValueError("Not an Ogg stream")
    # Demux from a pipe only. Drop video, attachments and source metadata without transcoding.
    command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "pipe",
               "-f", "ogg", "-i", "pipe:0", "-map", "0:a:0", "-map_metadata", "-1"]
    result = subprocess.run(
        [*command, "-c:a", "copy", "-bitexact", "-f", "ogg", "pipe:1"],
        input=data, stdout=subprocess.PIPE, timeout=60, check=True,
    ).stdout
    if result[28:35] != b"\x01vorbis":
        raise ValueError("Expected a Vorbis recording")
    subprocess.run([*command, "-f", "null", "-"], input=result, timeout=90, check=True)
    return result


def package(source: Path, output: Path, version: int) -> None:
    output.mkdir(parents=True, exist_ok=False)
    packs = {}
    with ZipFile(source) as original:
        expected = {f"tracks_mono/{n}" for key in CROWD_FOLDERS for n in crowd_names(key)}
        members = [i for i in original.infolist() if not i.is_dir()]
        if (len(members) != len(expected) or {i.filename for i in members} != expected
                or any(i.file_size > 24_000_000 for i in members)):
            raise ValueError("Unexpected source inventory")
        for key, folder in CROWD_FOLDERS.items():
            archive = output / f"audios-{key}.zip"
            files = {}
            with ZipFile(archive, "w") as target:
                for name in crowd_names(key):
                    data = audio_only(original.read(f"tracks_mono/{name}"))
                    files[name] = sha256(data).hexdigest()
                    target.writestr(ZipInfo(f"{folder}/{name}"), data)
            pack = Pack(key, version, archive.stat().st_size, digest(archive), files)
            packs[key] = asdict(pack)
            del packs[key]["key"]
            print(key, pack.size, flush=True)
    (output / "tribunas.json").write_text(
        json.dumps({"schema": 1, "packs": packs}, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--version", type=int, required=True)
    args = parser.parse_args()
    package(args.source, args.output, args.version)
