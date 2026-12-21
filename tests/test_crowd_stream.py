"""Optional stadium streams, menu handover and incremental downloads."""

from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from audiofutbol.engine import audio_packs as packs
from audiofutbol.engine.audio import AudioEngine
from audiofutbol.engine.config import GameConfig
from audiofutbol.engine.crowd_stream import CrowdStream, recordings
from audiofutbol.engine.paths import AppPaths
from audiofutbol.scenes import updater_scene


def _catalog(count, data=b"OggS" + bytes(24) + b"\x01vorbis"):
    assets = {}
    entries = {}
    for key in packs.crowd_keys(count):
        blob = BytesIO()
        files = {}
        with ZipFile(blob, "w") as target:
            for name in packs.crowd_names(key):
                target.writestr(f"{packs.CROWD_FOLDERS[key]}/{name}", data)
                files[name] = sha256(data).hexdigest()
        content = blob.getvalue()
        assets[f"audios-{key}.zip"] = content
        entries[key] = dict(version=1, size=len(content), sha256=sha256(content).hexdigest(), files=files)
    assets["tribunas.json"] = json.dumps(dict(schema=1, packs=entries)).encode()
    return assets


def test_download_only_selected_and_retry_only_unfinished(monkeypatch, tmp_path):
    assets = _catalog(3)
    calls = []

    def fetch(url, timeout):
        name = url.split("/")[-1]
        calls.append(name)
        return BytesIO(assets[name])

    monkeypatch.setattr(packs, "urlopen", fetch)
    monkeypatch.setattr(updater_scene, "_run_in_background_preserving_window", lambda ctx, task, title: task())
    ctx = SimpleNamespace(paths=AppPaths.detect(tmp_path), config=GameConfig(), ui=Mock())
    updater_scene.check_audio_packs(ctx)
    assert not calls
    ctx.config.tribunas = 2
    ctx.ui.confirm.return_value = False
    updater_scene.check_audio_packs(ctx)
    assert calls == ["tribunas.json"]
    assert "2" in ctx.ui.confirm.call_args.args[0] and "MB" in ctx.ui.confirm.call_args.args[0]
    ctx.ui.confirm.return_value = True
    valid = assets["audios-tribunas-02.zip"]
    assets["audios-tribunas-02.zip"] = valid[:-10]
    updater_scene.check_audio_packs(ctx)
    assert len(recordings(tmp_path, 2)) == 23
    assets["audios-tribunas-02.zip"] = valid
    updater_scene.check_audio_packs(ctx)
    assert calls[-2:] == ["tribunas.json", "audios-tribunas-02.zip"]
    assert calls.count("audios-tribunas-01.zip") == 1
    assert "audios-tribunas-03.zip" not in calls
    assert len(recordings(tmp_path, 2)) == 46
    assert len(recordings(tmp_path, 1)) == 23
    assert not recordings(tmp_path, 0)
    updater_scene.check_audio_packs(ctx)
    assert calls[-1] == "tribunas.json"
    assert ctx.ui.confirm.call_count == 3


def test_reject_disguised_recordings_and_wrong_inventory(monkeypatch, tmp_path):
    assets = _catalog(1, b"not an ogg")
    monkeypatch.setattr(packs, "urlopen", lambda url, timeout: BytesIO(assets[url.split("/")[-1]]))
    pack = packs.pending(tmp_path, packs.crowd_keys(1))[0]
    with pytest.raises(ValueError, match="recording"):
        packs.install(tmp_path, pack)
    assert not (tmp_path / "tribunas").exists()
    for name in ["track02.ogg", "../track01.ogg", "track01.exe", "track01.ogg:alt"]:
        assert not packs.valid_path(pack.key, name)
    with pytest.raises(ValueError):
        packs.Pack(pack.key, 1, 1, pack.sha256, {"track01.ogg": pack.sha256})


def test_shuffle_skips_broken_tracks_and_avoids_repeat(tmp_path):
    music = Mock()
    paths = [tmp_path / f"{i}.ogg" for i in range(4)]

    def load(name):
        if name == str(paths[0]):
            raise ValueError("bad ogg")

    music.load.side_effect = load
    stream = CrowdStream(music, 42, paths.copy(), 0.4)
    played = []
    for _ in range(12):
        assert stream.play_next()
        played.append(stream.current)
    assert all(set(played[i:i + 3]) == set(paths[1:]) for i in range(0, 12, 3))
    assert all(a != b for a, b in zip(played, played[1:]))
    music.set_volume.assert_called_with(0.4)
    stream.suspend()
    assert stream.current is None


def test_match_stream_resumes_after_music_and_stops_cleanly(tmp_path):
    folder = tmp_path / "tribunas" / "01"
    folder.mkdir(parents=True)
    for name in ("track01.ogg", "track13.ogg"):
        (folder / name).touch()
    audio = AudioEngine(AppPaths.detect(tmp_path), GameConfig(tribunas=1, musica=False), init_mixer=False)
    audio.ok = True
    audio._pygame = Mock()
    audio._pygame.event.custom_type.return_value = 42
    music = audio._pygame.mixer.music
    audio.start_crowd_ambience(0.75)
    assert not audio._cache
    assert music.play.call_count == 1
    music.get_busy.return_value = False
    audio.handle_audio_event(42)
    assert music.play.call_count == 2
    music.get_busy.return_value = True
    assert audio._start_music_file(tmp_path / "theme.ogg", 0, 0.5)
    audio.handle_audio_event(42)
    assert music.play.call_count == 3
    audio.stop_music()
    assert music.play.call_count == 4
    audio.stop_voice()
    audio.stop_phrase()
    assert audio._crowd_stream.current is not None
    audio.stop_crowd_ambience()
    audio.handle_audio_event(42)
    assert music.play.call_count == 4 and audio._crowd_stream is None


def test_missing_files_fall_back_and_invalid_settings_are_off(tmp_path):
    audio = AudioEngine(AppPaths.detect(tmp_path), GameConfig(tribunas=1), init_mixer=False)
    audio.ok = True
    audio._pygame = Mock()
    audio._start_standard_crowd = Mock()
    audio.start_crowd_ambience()
    audio._start_standard_crowd.assert_called_once_with(1.0)
    for value in [-1, 13, True, "12", None]:
        cfg = GameConfig(tribunas=value)
        cfg.clamp()
        assert cfg.tribunas == 0
    path = tmp_path / "config.json"
    assert GameConfig(tribunas=12).save(path)
    assert GameConfig.load(path).tribunas == 12


def test_low_disk_space_blocks_only_crowd_download(tmp_path, monkeypatch):
    assets = _catalog(1)
    fetch = Mock(side_effect=lambda url, timeout: BytesIO(assets[url.split("/")[-1]]))
    monkeypatch.setattr(packs, "urlopen", fetch)
    monkeypatch.setattr(updater_scene, "_run_in_background_preserving_window", lambda ctx, task, title: task())
    monkeypatch.setattr(updater_scene.shutil, "disk_usage", lambda path: SimpleNamespace(free=0))
    ctx = SimpleNamespace(paths=AppPaths.detect(tmp_path), config=GameConfig(tribunas=1), ui=Mock())
    updater_scene.check_audio_packs(ctx)
    assert fetch.call_count == 1
    ctx.ui.confirm.assert_not_called()
    assert "Espacio insuficiente" in ctx.ui.speak.call_args.args[0]


def test_invalid_crowd_file_uses_classic_ambience(tmp_path):
    folder = tmp_path / "tribunas" / "01"
    folder.mkdir(parents=True)
    (folder / "track01.ogg").write_bytes(b"bad")
    audio = AudioEngine(AppPaths.detect(tmp_path), GameConfig(tribunas=1), init_mixer=False)
    audio.ok = True
    audio._pygame = Mock()
    audio._pygame.mixer.music.load.side_effect = ValueError("corrupt file")
    audio._start_standard_crowd = Mock()
    audio.start_crowd_ambience(0.75)
    assert audio._crowd_stream is None
    audio._start_standard_crowd.assert_called_once_with(0.75)
