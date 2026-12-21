"""Create independent, reproducible audio assets and a versioned manifest."""

from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from audiofutbol.engine.audio_packs import FOLDERS, Pack, digest, valid_path


def package(root: Path, output: Path, versions: dict[str, int]) -> None:
    output.mkdir(parents=True, exist_ok=False)
    packs = {}
    for key, folder in FOLDERS.items():
        archive = output / f"audios-{key}.zip"
        files = {}
        with ZipFile(archive, "w") as zf:
            for path in sorted((root / folder).rglob("*")):
                name = path.relative_to(root / folder).as_posix()
                if not path.is_file() or not valid_path(key, name):
                    continue
                files[name] = digest(path)
                zf.writestr(ZipInfo(f"{folder}/{name}"), path.read_bytes(), compress_type=ZIP_DEFLATED)
        if key == "cabina":
            for model in ("es_ES-davefx-medium", "es_ES-sharvard-medium"):
                for ext in (".onnx", ".onnx.json"):
                    if model + ext not in files:
                        raise ValueError(f"Missing {model}{ext}")
        elif not any(name.startswith("gol/") for name in files):
            raise ValueError("Missing goal recordings")
        pack = Pack(key, versions[key], archive.stat().st_size, digest(archive), files)
        packs[key] = asdict(pack)
        del packs[key]["key"]
    (output / "audios.json").write_text(
        json.dumps({"schema": 1, "packs": packs}, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("output", type=Path)
    for key in FOLDERS:
        parser.add_argument(f"--{key}", required=True, type=int)
    args = parser.parse_args()
    package(Path(__file__).resolve().parents[1], args.output, vars(args))
