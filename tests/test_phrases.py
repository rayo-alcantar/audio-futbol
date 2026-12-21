"""Pre-recorded narrator phrases: categories, match integration and the player."""

from __future__ import annotations

from pathlib import Path
import random

from audiofutbol.data.csv_loader import create_generic_team
from audiofutbol.domain.match.commentary import CommentaryContext
from audiofutbol.domain.match.engine import MatchEngine
from audiofutbol.domain.match.phrases import goal_phrase, request_phrase
from audiofutbol.domain.match.ports import HeadlessMatchIO, MatchSettings
from audiofutbol.engine.config import GameConfig
from audiofutbol.engine.paths import AppPaths
from audiofutbol.engine.phrases import CATEGORY_COOLDOWN, GENERAL_GAP, PhraseLibrary

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class NoPhrasesIO(HeadlessMatchIO):
    """An adapter that has no phrase support at all."""

    play_phrase = None  # type: ignore[assignment]


class FakeAudio:
    def __init__(self) -> None:
        self.played: list[tuple[Path, bool]] = []
        self.busy_voice = False
        self.stopped = 0

    def play_phrase_file(self, path: Path, interrupt: bool = False) -> bool:
        self.played.append((path, interrupt))
        return True

    def voice_busy(self) -> bool:
        return self.busy_voice

    def stop_phrase(self) -> None:
        self.stopped += 1


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _library(tmp_path: Path, categories: dict[str, int], config: GameConfig | None = None):
    for name, count in categories.items():
        folder = tmp_path / "audios_generados" / name
        folder.mkdir(parents=True)
        for number in range(count):
            (folder / f"{name}_{number + 1:02d}.wav").write_bytes(b"x")
    audio, clock = FakeAudio(), FakeClock()
    library = PhraseLibrary(
        AppPaths.detect(tmp_path), audio, config or GameConfig(frases=True),  # type: ignore[arg-type]
        rng=random.Random(3), clock=clock,
    )
    return library, audio, clock


def _play_match(io: HeadlessMatchIO, seed: int, auto: bool = True) -> MatchEngine:
    rng = random.Random(seed)
    engine = MatchEngine(
        create_generic_team("Santos", 80),
        create_generic_team("Vasco da Gama", 74),
        io=io,
        rng=rng,
        auto=auto,
        prematch_menu=False,
        settings=MatchSettings(turn_seconds=120, booth_enabled=False),
        commentary_context=CommentaryContext(home_index=0, stadium="Estadio Azteca"),
    )
    engine.play()
    return engine


def test_goal_phrase_by_type() -> None:
    assert goal_phrase("de penal") == "gol_penal"
    assert goal_phrase("de tiro libre") == "gol_tiro_libre"
    assert goal_phrase("gol olímpico", True) == "gol_olimpico"
    assert goal_phrase("de cabeza") == "gol_cabeza"
    assert goal_phrase("de chilena", True) == "gol_chilena"
    assert goal_phrase(None, True) == "golazo"
    assert goal_phrase(None) == "gol"
    assert goal_phrase("de contrarremate") == "gol"


def test_request_phrase_is_safe_without_support_or_when_muted() -> None:
    io = HeadlessMatchIO()
    request_phrase(io, True, "gol")
    assert io.phrase_events == []
    request_phrase(io, False, "gol")
    assert io.phrase_events == ["gol"]
    request_phrase(object(), False, "gol")  # an adapter with no play_phrase is ignored
    request_phrase(NoPhrasesIO(), False, "gol")


def test_phrases_never_change_the_match() -> None:
    runs = []
    for io in (HeadlessMatchIO(rng=random.Random(5)), NoPhrasesIO(rng=random.Random(5))):
        engine = _play_match(io, seed=99, auto=False)
        state = engine.state
        runs.append((state.goals, state.fouls, state.shots, state.minute()))
    assert runs[0] == runs[1]


def test_a_full_match_asks_for_known_categories_only() -> None:
    known = {
        p.name for p in (PROJECT_ROOT / "audios_generados").iterdir() if p.is_dir()
    }
    seen: set[str] = set()
    for seed in range(1, 9):
        io = HeadlessMatchIO(rng=random.Random(seed))
        _play_match(io, seed=seed, auto=False)
        seen.update(io.phrase_events)
    assert seen, "a few matches should ask for some phrase"
    assert seen <= known, f"categories without recordings: {sorted(seen - known)}"


def test_shipped_phrase_file_and_recordings_agree() -> None:
    lines = [
        ln.split("|") for ln in
        (PROJECT_ROOT / "datos" / "frases_relator.txt").read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.lstrip().startswith("#")
    ]
    assert len(lines) >= 100
    assert all(len(parts) == 3 for parts in lines)
    for category in {parts[0].strip() for parts in lines}:
        folder = PROJECT_ROOT / "audios_generados" / category
        assert any(folder.glob("*.wav")), f"no recordings for {category}"


def test_library_scans_folders_and_skips_missing_ones(tmp_path: Path) -> None:
    library, audio, _ = _library(tmp_path, {"gol": 2, "palo": 1})
    assert library.available()
    assert sorted(library.categories) == ["gol", "palo"]
    assert library.play("no_existe") is False
    empty = PhraseLibrary(AppPaths.detect(tmp_path / "vacio"), audio, GameConfig())  # type: ignore[arg-type]
    assert not empty.available()
    assert empty.play("gol") is False


def test_library_respects_the_option(tmp_path: Path) -> None:
    config = GameConfig(frases=False)
    library, audio, _ = _library(tmp_path, {"gol": 1}, config)
    assert library.play("gol") is False and audio.played == []
    config.frases = True
    assert library.play("gol") is True


def test_goal_phrases_interrupt_and_do_not_repeat_the_same_file(tmp_path: Path) -> None:
    library, audio, clock = _library(tmp_path, {"gol": 3})
    previous = None
    for _ in range(6):
        assert library.play("gol")
        path, interrupt = audio.played[-1]
        assert interrupt is True
        assert path != previous
        previous = path
        clock.now += 1


def test_ordinary_phrases_wait_their_turn(tmp_path: Path) -> None:
    library, audio, clock = _library(tmp_path, {"tarjeta_roja": 1, "falta": 1, "penal": 1})
    assert library.play("falta") is True
    clock.now += 1
    assert library.play("falta") is False  # same category still cooling down
    assert library.play("tiro_esquina") is False
    clock.now += GENERAL_GAP
    assert library.play("falta") is False  # general gap passed, category cooldown has not
    clock.now += CATEGORY_COOLDOWN
    assert library.play("falta") is True
    audio.busy_voice = True
    clock.now += 100
    assert library.play("falta") is False  # the booth is talking
    assert library.play("tarjeta_roja") is True  # but a red card always sounds


def test_config_flag_is_safe_and_saved(tmp_path: Path) -> None:
    config = GameConfig()
    assert config.frases is False
    config.frases = "si"  # type: ignore[assignment]
    config.clamp()
    assert config.frases is False
    config.frases = True
    assert config.to_dict()["frases"] is True
    path = tmp_path / "config.json"
    assert config.save(path)
    assert GameConfig.load(path).frases is True
