"""Every goal is shouted; the euphoric roar plays only for goals of your team at home."""

from __future__ import annotations

from pathlib import Path
import random
from unittest.mock import MagicMock

from audiofutbol.data.csv_loader import create_generic_team
from audiofutbol.domain.match.commentary import CommentaryContext
from audiofutbol.domain.match.engine import MatchEngine
from audiofutbol.domain.match.ports import HeadlessMatchIO, MatchSettings
from audiofutbol.engine.audio import AudioEngine, SOUND_ALIASES
from audiofutbol.engine.config import GameConfig
from audiofutbol.engine.paths import AppPaths


def _engine(**kwargs) -> tuple[MatchEngine, HeadlessMatchIO]:
    io = HeadlessMatchIO(rng=random.Random(3))
    engine = MatchEngine(
        create_generic_team("Argentina", 86),
        create_generic_team("Brasil", 85),
        io=io,
        settings=MatchSettings(var_enabled=False, crowd_volume=0.05),
        auto=False,
        rng=random.Random(3),
        **kwargs,
    )
    return engine, io


def _goal(engine: MatchEngine, team_idx: int) -> None:
    scorer = next(p for p in engine.state.xi[team_idx] if p.position == "DEL")
    engine.set_pieces.score_goal(team_idx, scorer)


# ------------------------------------------------------------------ match side
def test_home_goal_uses_the_euphoric_event() -> None:
    engine, io = _engine(commentary_context=CommentaryContext(home_index=0))
    _goal(engine, 0)
    assert "gol_local" in io.sfx_events and "gol" not in io.sfx_events


def test_away_neutral_and_unknown_goals_use_the_regular_event() -> None:
    for context in (CommentaryContext(home_index=1), CommentaryContext(home_index=None), None):
        engine, io = _engine(commentary_context=context)
        _goal(engine, 0)
        assert "gol" in io.sfx_events and "gol_local" not in io.sfx_events, context


def test_rival_goals_get_the_regular_roar_and_the_boos_but_never_the_euphoric_one() -> None:
    engine, io = _engine(commentary_context=CommentaryContext(home_index=0))
    _goal(engine, 1)
    assert "gol" in io.sfx_events and "gol_local" not in io.sfx_events
    assert "abucheo" in io.sfx_events


def test_two_leg_tie_uses_the_home_index_when_there_is_no_commentary_context() -> None:
    engine, io = _engine(first_leg=(0, 0), knockout=True, home_index=0)
    _goal(engine, 0)
    assert "gol_local" in io.sfx_events
    engine, io = _engine(first_leg=(0, 0), knockout=True, home_index=1)
    _goal(engine, 0)
    assert "gol" in io.sfx_events and "gol_local" not in io.sfx_events


def test_shootout_goals_follow_the_same_rule() -> None:
    engine, _io = _engine(commentary_context=CommentaryContext(home_index=0))
    assert engine.set_pieces._goal_sfx(0) == "gol_local"
    assert engine.set_pieces._goal_sfx(1) == "gol"
    away, _ = _engine(commentary_context=CommentaryContext(home_index=1))
    assert away.set_pieces._goal_sfx(0) == "gol"


# ------------------------------------------------------------------ audio side
def _audio(tmp_path: Path, files: list[str], sonidos_txt: str = "") -> AudioEngine:
    tmp_path.mkdir(parents=True, exist_ok=True)
    sounds = tmp_path / "sonidos"
    sounds.mkdir()
    for name in files:
        (sounds / name).write_bytes(b"")
    (tmp_path / "sonidos.txt").write_text(sonidos_txt, encoding="utf-8")
    return AudioEngine(AppPaths.detect(tmp_path), GameConfig(), init_mixer=False)


def _names(paths: list[Path]) -> list[str]:
    return sorted(p.stem for p in paths)


def test_regular_goal_never_picks_the_euphoric_file_but_local_goal_does(tmp_path: Path) -> None:
    # An old sonidos.txt that still lists both files under "gol" keeps working.
    audio = _audio(
        tmp_path,
        ["tribuna_gol.ogg", "tribuna_gol_euforia.ogg"],
        "gol = tribuna_gol\ngol = tribuna_gol_euforia\n",
    )
    assert _names(audio.sfx_candidates("gol")) == ["tribuna_gol"]
    assert _names(audio.sfx_candidates("gol_local")) == ["tribuna_gol_euforia"]


def test_new_sonidos_txt_mapping_is_respected(tmp_path: Path) -> None:
    audio = _audio(
        tmp_path,
        ["tribuna_gol.ogg", "tribuna_gol_euforia.ogg", "otro.ogg"],
        "gol = tribuna_gol\ngol_local = tribuna_gol_euforia\n",
    )
    assert _names(audio.sfx_candidates("gol")) == ["tribuna_gol"]
    assert _names(audio.sfx_candidates("gol_local")) == ["tribuna_gol_euforia"]
    custom = _audio(
        tmp_path / "b",
        ["tribuna_gol.ogg", "otro.ogg"],
        "gol = tribuna_gol\ngol_local = otro\n",
    )
    assert _names(custom.sfx_candidates("gol_local")) == ["otro"]  # an explicit mapping wins


def test_goals_are_never_silent_without_a_euphoric_file(tmp_path: Path) -> None:
    audio = _audio(tmp_path, ["tribuna_gol.ogg"], "gol = tribuna_gol\n")
    assert _names(audio.sfx_candidates("gol_local")) == ["tribuna_gol"]
    assert _names(audio.sfx_candidates("gol")) == ["tribuna_gol"]

    only_euphoric = _audio(
        tmp_path / "c",
        ["tribuna_gol_euforia.ogg"],
        "gol = tribuna_gol_euforia\n",
    )
    assert _names(only_euphoric.sfx_candidates("gol")) == ["tribuna_gol_euforia"]


def test_other_events_are_not_touched(tmp_path: Path) -> None:
    audio = _audio(tmp_path, ["tribuna_aplausos.ogg"], "ovacion = tribuna_aplausos\n")
    assert _names(audio.sfx_candidates("ovacion")) == ["tribuna_aplausos"]


def test_local_goal_plays_like_a_goal_for_ducking_and_volume(tmp_path: Path) -> None:
    audio = _audio(
        tmp_path,
        ["tribuna_gol.ogg", "tribuna_gol_euforia.ogg"],
        "gol = tribuna_gol\ngol_local = tribuna_gol_euforia\n",
    )
    audio.ok = True
    audio._pygame = MagicMock()
    channel, sound = MagicMock(), MagicMock()
    sound.play.return_value = channel
    audio._load_sound = MagicMock(return_value=sound)  # type: ignore[method-assign]
    audio._duck_for_goal = MagicMock()  # type: ignore[method-assign]
    audio._loudness_gain = MagicMock(return_value=1.0)  # type: ignore[method-assign]

    audio.play_sfx("gol_local")
    assert audio._load_sound.call_args.args[0].stem == "tribuna_gol_euforia"
    audio._duck_for_goal.assert_called_once()
    left, right = channel.set_volume.call_args.args
    assert left == right and left > 0.015  # same effects-slider gain as a regular goal

    audio.play_sfx("gol")
    assert audio._load_sound.call_args.args[0].stem == "tribuna_gol"


def test_loudness_analysis_works_on_a_memoryview_without_copies(tmp_path: Path) -> None:
    import array

    audio = _audio(tmp_path, [], "")
    audio.ok = True
    audio._pygame = MagicMock()
    audio._pygame.mixer.get_init.return_value = (44100, -16, 2)
    sound = MagicMock()
    samples = array.array("h", [8000, -8000] * 4000)
    sound.get_raw.return_value = samples.tobytes()
    gain = audio._loudness_gain(tmp_path / "x.ogg", sound)
    assert 0.35 <= gain <= 4.0 and gain != 1.0


def test_gol_local_is_a_known_fallback_event() -> None:
    from audiofutbol.engine.audio import SOUND_FALLBACKS

    assert SOUND_FALLBACKS["gol_local"] == "gol"
    assert "gol_local" not in SOUND_ALIASES  # it is only ever chosen by the match, never by name
