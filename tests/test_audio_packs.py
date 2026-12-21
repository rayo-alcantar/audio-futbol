"""Offline audio pack validation, migration, rollback and consent checks."""

from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from audiofutbol.engine import audio_packs as packs
from audiofutbol.engine.config import GameConfig
from audiofutbol.engine.paths import AppPaths
from audiofutbol.scenes import updater_scene


@pytest.fixture
def server(monkeypatch):
    files = {"gol/a.wav": b"first", "gol/b.wav": b"second"}
    archive = BytesIO()
    with ZipFile(archive, "w") as zf:
        for name, content in files.items():
            zf.writestr("audios_generados/" + name, content)
    blob = archive.getvalue()
    info = dict(version=1, size=len(blob), sha256=sha256(blob).hexdigest(),
                files={k: sha256(v).hexdigest() for k, v in files.items()})
    data = {"audios.json": json.dumps({"schema": 1, "packs": {"frases": info}}).encode(),
            "audios-frases.zip": blob}
    opener = Mock(side_effect=lambda url, timeout: BytesIO(data[url.split("/")[-1]]))
    monkeypatch.setattr(packs, "urlopen", opener)
    return data, opener, packs.Pack("frases", **info)


def test_existing_install_and_user_files(tmp_path, server):
    data, opener, pack = server
    assert not packs.pending(tmp_path, [])
    opener.assert_not_called()
    assert packs.pending(tmp_path, ["frases"]) == [pack]
    folder = tmp_path / pack.folder / "gol"
    folder.mkdir(parents=True)
    (folder / "custom.wav").write_bytes(b"custom")
    (folder / "a.wav").write_bytes(b"old")
    backup = packs.install(tmp_path, pack)
    assert (backup / "gol/a.wav").read_bytes() == b"old"
    assert (folder / "custom.wav").read_bytes() == b"custom"
    assert not packs.pending(tmp_path, ["frases"])
    (folder / "b.wav").unlink()
    assert packs.pending(tmp_path, ["frases"]) == [pack]
    assert not (tmp_path / "voces").exists()


def test_failed_install_restores_original(tmp_path, server):
    data, _, pack = server
    folder = tmp_path / pack.folder / "gol"
    folder.mkdir(parents=True)
    (folder / "a.wav").write_bytes(b"old")
    (folder / "b.wav").mkdir()
    with pytest.raises(ValueError):
        packs.install(tmp_path, pack)
    assert (folder / "a.wav").read_bytes() == b"old"
    data["audios-frases.zip"] = b"x" * pack.size
    with pytest.raises(ValueError):
        packs.install(tmp_path, pack)
    assert (folder / "a.wav").read_bytes() == b"old"


@pytest.mark.parametrize("name", ["../config.json", "/x.wav", "gol/../x.wav", "gol/x.exe", "gol/CON.wav", "a:b.wav"])
def test_invalid_paths(server, name):
    with pytest.raises(ValueError):
        packs.Pack("frases", 1, 1, "a" * 64, {name: "a" * 64})


@pytest.mark.parametrize("accept", [True, False])
def test_consent_and_size(tmp_path, server, monkeypatch, accept):
    _, opener, pack = server
    ctx = SimpleNamespace(config=GameConfig(frases=True), paths=AppPaths.detect(tmp_path),
                          ui=Mock(), phrases=Mock(), voices=Mock())
    ctx.ui.confirm.return_value = accept
    monkeypatch.setattr(updater_scene, "_run_in_background_preserving_window", lambda ctx, fn, title: fn())
    updater_scene.check_audio_packs(ctx)
    assert "MB" in ctx.ui.confirm.call_args.args[0]
    assert opener.call_count == 1 + int(accept)
    assert pack.current(tmp_path) == accept
    assert any("25 por ciento" in call.args[0] for call in ctx.ui.speak.call_args_list) == accept
    assert ctx.phrases.reload.called == accept
    ctx.voices.close.assert_not_called()
