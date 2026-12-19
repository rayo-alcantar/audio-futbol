"""Build a no-console Windows portable executable for AudioFutbol using PyInstaller."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from audiofutbol.engine.config import GameConfig


def _write_clean_default_config(root: Path, dest: Path) -> None:
    """Write tracked default config.json (never leaking local runtime overrides)."""
    try:
        proc = subprocess.run(
            ["git", "show", "HEAD:config.json"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        data = json.loads(proc.stdout)
        dest.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return
    except Exception:
        pass
    dest.write_text(
        json.dumps(GameConfig().to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


# DLLs that extension modules load at runtime. Conda keeps them in Library/bin, which is
# only on PATH when the environment is activated; a missing ffi.dll breaks ctypes (NVDA).
REQUIRED_BUNDLED_DLLS: tuple[str, ...] = ("ffi", "python3")


def _conda_dll_dirs() -> list[str]:
    """Return the interpreter's DLL folders so PyInstaller resolves them without activation."""
    prefix = Path(sys.prefix)
    candidates = [
        prefix,
        prefix / "Library" / "mingw-w64" / "bin",
        prefix / "Library" / "usr" / "bin",
        prefix / "Library" / "bin",
        prefix / "Scripts",
        prefix / "bin",
        prefix / "DLLs",
    ]
    return [str(path) for path in candidates if path.is_dir()]


def _build_env() -> dict[str, str]:
    env = dict(os.environ)
    extra = _conda_dll_dirs()
    env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
    return env


def _verify_bundled_dlls(exe: Path, *, voices: bool = False) -> None:
    """Fail the build when a runtime DLL that the game needs was not bundled."""
    from PyInstaller.archive.readers import CArchiveReader

    names = [name.lower() for name in CArchiveReader(str(exe)).toc]
    missing = [
        stem
        for stem in REQUIRED_BUNDLED_DLLS
        if not any(Path(name).name.startswith(stem) and name.endswith(".dll") for name in names)
    ]
    if voices and not any(name.replace("\\", "/").endswith("/espeak-ng-data/phontab") for name in names):
        raise RuntimeError("Piper is missing the eSpeak pronunciation data (phontab).")
    if missing:
        raise RuntimeError(
            "The executable is missing required DLLs: "
            + ", ".join(missing)
            + ". Check that the Conda environment's Library/bin folder is reachable."
        )


def _voice_args() -> list[str]:
    """Bundle Piper (code, espeak data, onnxruntime) when it is installed."""
    try:
        import onnxruntime  # noqa: F401
        from piper import PiperVoice
    except Exception:
        return []
    return [
        "--hidden-import",
        "piper",
        "--hidden-import",
        "audiofutbol.engine.tts.piper_worker",
        # Newer releases keep piper as an alias and ship eSpeak under piper_tts.
        "--collect-all",
        PiperVoice.__module__.split(".")[0],
        "--collect-all",
        "onnxruntime",
    ]


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dist_dir = root / "dist"
    build_dir = root / "build"
    portable_dir = root / "AudioFutbol_Portable"

    for folder in (dist_dir, build_dir, portable_dir):
        if folder.exists():
            shutil.rmtree(folder)

    voice_args = _voice_args()
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "AudioFutbol",
        "--paths",
        str(root / "src"),
        "--hidden-import",
        "comtypes",
        "--hidden-import",
        "comtypes.client",
        *voice_args,
        str(root / "jugar.pyw"),
    ]
    subprocess.run(cmd, cwd=root, check=True, env=_build_env())

    exe = dist_dir / "AudioFutbol.exe"
    if not exe.is_file():
        raise FileNotFoundError(f"Expected executable was not created: {exe}")
    _verify_bundled_dlls(exe, voices=bool(voice_args))

    portable_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(exe, portable_dir / "AudioFutbol.exe")

    for folder_name in (
        "sonidos",
        "musica",
        "temas",
        "datos",
        "competiciones",
        "lib",
        "docs",
        "voces",
        "audios_generados",
    ):
        src = root / folder_name
        if src.is_dir():
            shutil.copytree(src, portable_dir / folder_name)

    for file_name in (
        "sonidos.txt",
        "README.md",
        "CHANGELOG.md",
        "COLABORAR.md",
    ):
        src = root / file_name
        if src.is_file():
            shutil.copy2(src, portable_dir / file_name)
    _write_clean_default_config(root, portable_dir / "config.json")

    zip_path = root / "AudioFutbol_Portable.zip"
    if zip_path.exists():
        zip_path.unlink()
    shutil.make_archive(str(root / "AudioFutbol_Portable"), "zip", portable_dir)
    sha256 = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    print(f"Portable build ready: {portable_dir} and {zip_path}")
    print(f"SHA-256: {sha256}")


if __name__ == "__main__":
    main()
